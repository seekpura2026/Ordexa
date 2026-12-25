"""页面打分：每页十项，0 到 5。核心页面不够分就拦；其余的修两轮，还不过就记账。"""
from __future__ import annotations

import re

from surfaces import PHONE, narrowest

ITEMS = ("信息层级", "布局留白", "字", "颜色", "组件细节", "前后一致", "动线", "手机上", "文案", "整体气质")
FINE, GOOD = 3, 4   # 合格、良好
TRIES = 2           # 普通页面修几轮
WHO = ("product", "look")
PICTURES = (".jpg", ".jpeg", ".png", ".webp")
HEAVY = 1 << 20     # 评审自己截的一张图超过这么大，提醒一句


def short(scores, core):
    """不够分的那几项；够了就是空的。核心页面还要看平均。"""
    low = [i for i, n in zip(ITEMS, scores) if n < FINE]
    return low or ([i for i, n in zip(ITEMS, scores) if n < GOOD] if core and sum(scores) < GOOD * len(ITEMS) else [])


def told(row, core):
    """平均 3.7，颜色 2 分、字 2 分；最差的那屏 P-03/默认-390.jpg"""
    low = short(row["scores"], core)
    return f"平均 {sum(row['scores']) / len(ITEMS):.1f}，" + "、".join(f"{i} {n} 分" for i, n in zip(ITEMS, row["scores"]) if i in low) + f"；最差的那屏 {row['worst'] or '没写'}"


def about(page, finding):
    """这条发现说的是这一页的打分：what 用“P-03 颜色”开头。别的毛病不能跟着记账，所以认得严。"""
    return bool(re.match(rf"{re.escape(page)}\s+(?:{'|'.join(ITEMS)})(?![^\s\d、，,：:。；])", str(finding["what"]).strip()))


def merge(old, row, subject, number, role, ruling=False):
    """同一轮里两路都打了，每项取低的。请人裁过的，以裁的为准。"""
    new = {**row, "subject": subject, "round": number, "roles": [role]}
    if not old or ruling or (old["subject"], old["round"]) != (subject, number):
        return new
    worse = min((x for x in (old, new) if x["worst"]), key=lambda x: sum(x["scores"]), default=new)
    return {**new, "scores": [min(two) for two in zip(old["scores"], new["scores"])], "worst": worse["worst"], "fix": worse["fix"],
            "must": old["must"] or new["must"], "roles": old["roles"] + [role]}


def to_score(state, subject, role, units):
    """这一路这次要打分的页：这几块里的全部，加上它上一轮打过、还不够分的。look 只看核心页面。"""
    if role not in WHO:
        return []
    core, pages = state.package.core(), {p for t in state.cards(units) for p in state.tasks[t].card["pages"]}
    if subject in state.reviews and role in state.failed_roles(subject):
        for page, row in (state.answered[subject, role].get("pages") or {}).items():
            if not row.get("booked") and any(short(x["scores"], page in core) for x in (row, state.scores[page])):
                pages.add(page)
    return [p for p in state.package.seen_pages() if p in pages and (role != "look" or p in core)]


def worn(state, subject, page, number):
    """在这个对象里已经修过两轮了。"""
    low = {e["round"] for e in state.events if e["event"] == "review" and e["task"] == subject and e["round"] < number
           and page in (e.get("pages") or {}) and short(e["pages"][page]["scores"], False)}
    return len(low) >= TRIES and page not in state.package.core()


def lines(state, subject, number, pages, shots):
    """评审请求里的那一段。"""
    if not pages:
        return []
    core, titles = state.package.core(), state.package.pages()
    small = {p: narrowest(state.package.page_sizes(p)) for p in pages}
    first, wide = small[pages[0]].name, [p for p in pages if small[p].width > PHONE]
    tired = [p for p in pages if worn(state, subject, p, number)]
    return ["", "## 页面打分", "", f"- 要打分的页，一页不能少：" + "、".join(f"{p}「{titles[p]['title']}」" + ("（核心页面）" if p in core else "") for p in pages),
            f"- 每页十项，一项不能少，0 到 5 的整数，{FINE} 是合格，{GOOD} 是良好。`scores` 按这个顺序写：" + "、".join(ITEMS),
            f"- 最低的三页，和每个不够分的页，写上 `worst`（最差的那张截图，`{shots}` 里的写成 `{pages[0]}/默认-{first}.jpg` 这样；自己截的放在 `RESULT.json` 旁边，只写文件名；这一页没有截图，就写哪个状态、多宽）和 `fix`（具体怎么改）",
            f"- 核心页面平均不到 {GOOD}，或者有一项低于 {FINE}，不能写 pass；别的页有一项低于 {FINE}，也要写 must。这种 must 的 `what` 用页面编号和那一项开头，比如“{pages[0]} 颜色 2 分：……”",
            "- “手机上”看最窄的那种宽度：" + "、".join(dict.fromkeys(small[p].name for p in pages)) + (f"。{'、'.join(wide)} 不在手机上用，这一项看最窄时还好不好用" if wide else ""),
            *([f"- 已经修过两轮的：{'、'.join(tired)}。还低于 {FINE} 就照实打分，不用写 must，工具会记账"] if tired else [])]


def read(shots, folder, asked, core, rows):
    """核对 RESULT.json 的 pages，folder 是它在的目录，返回 ([(问题, 怎么改)], {页: 打的分})。请求里没列的页不看。"""
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return [("pages 要是数组，里面是对象", "照 REQUEST.md 里的格式重写")], {}
    bad, got = [], {}
    for row in rows:
        page, scores = str(row.get("page")), row.get("scores")
        if page not in asked:
            continue
        if page in got:
            bad.append((f"{page} 打了两次分", "只留一份"))
        got[page] = {"scores": scores, "worst": str(row.get("worst") or "").strip().split("construction/shots/")[-1], "fix": str(row.get("fix") or "").strip()}
        if not isinstance(scores, list) or len(scores) != len(ITEMS):
            bad.append((f"{page} 要打十项，写了 {len(scores) if isinstance(scores, list) else 0} 项", "按顺序写全：" + "、".join(ITEMS)))
            continue
        bad += [(f"{page} 的{i}写的是 {n!r}", "写 0 到 5 的整数") for i, n in zip(ITEMS, scores) if type(n) is not int or not 0 <= n <= 5]
    missing = [p for p in asked if p not in got]
    if missing:
        bad.append((f"少打了 {len(missing)} 页的分：{'、'.join(missing)}", "请求里列的每一页都打开用一遍，打十项"))
    if bad:
        return bad, {}
    order = sorted(got, key=lambda p: sum(got[p]["scores"]))
    full = [p for p in order if got[p]["worst"] and got[p]["fix"]]
    # 同分的写哪几页都行
    enough = [sum(got[p]["scores"]) for p in full[:3]] == [sum(got[p]["scores"]) for p in order[:3]]
    lack = [p for n, p in enumerate(order) if p not in full and ((n < 3 and not enough) or short(got[p]["scores"], p in core))]
    if lack:
        bad.append((f"{'、'.join(lack)} 没写全 worst 和 fix", "最低的三页，和每个不够分的页，都写最差的那张截图和具体怎么改"))
    for page in full:
        real = sorted(f"{page}/{p.name}" for p in (shots / page).glob("*.jpg"))
        own = [p.name for p in folder.iterdir() if p.suffix.lower() in PICTURES]  # 工具截的那几张里不一定有最差的那一刻
        if real and got[page]["worst"] not in real and got[page]["worst"].split("/")[-1] not in own:
            bad.append((f"{page} 的 worst 指的截图不存在：{got[page]['worst']}", "写真有的，比如 " + "、".join(real[:6]) + "；自己截的放在 RESULT.json 旁边"))
    return bad, got


def judge(state, subject, number, role, ruling, result):
    """够不够分。返回 [(问题, 怎么改)]；修过两轮的把那条 must 从 result 里拿掉，记进 result["booked"]。"""
    core, bad, result["booked"] = state.package.core(), [], []
    for page, row in result["pages"].items():
        main = page in core
        own, mine = short(row["scores"], main), [f for f in result["findings"] if f["level"] == "must" and about(page, f)]
        row["must"] = bool(mine)
        if own and worn(state, subject, page, number):
            row.update(must=False, booked=True)
            result["findings"] = [f for f in result["findings"] if f not in mine]
            result["booked"].append({"id": "打分", "where": page, "what": f"{told(row, main)}。{row['fix']}", "page": page})
            continue
        both = merge(state.scores.get(page), row, subject, number, role, ruling)
        low = own or short(both["scores"], main)
        if not low or row["must"] or (both["must"] and not own):
            continue
        what = f"核心页面 {page} 不够分，" + ("不收 pass" if result["verdict"] == "pass" else "又没有写成 must") if main else f"{page} 有低于 {FINE} 分的，没有写成 must"
        what += f"：{told(both, main)}" + ("（两份取低的以后）" if len(both["roles"]) > 1 else "")
        bad.append((what, f"verdict 写 changes，加一条 must，what 用“{page} {low[0]} {both['scores'][ITEMS.index(low[0])]} 分”开头，写清怎么改" + (f"。核心页面要平均 {GOOD} 分、每项至少 {FINE} 分" if main else "")))
    if result["booked"] and not result["not_tried"] and not [f for f in result["findings"] if f["level"] == "must"]:
        result["verdict"] = "pass"
    return bad


def booked_line(state):
    return "、".join(f"{p}（{'、'.join(short(r['scores'], False))}）" for p, r in state.scores.items() if r.get("booked"))


def table(state):
    """status 里的那一段。"""
    core = state.package.core()
    if not state.scores:
        return []
    rows = [f"| {p}{'（核心）' if p in core else ''} | {sum(r['scores']) / len(ITEMS):.1f} | {' | '.join(map(str, r['scores']))} | {r['subject']} 第 {r['round']} 轮 {'、'.join(r['roles'])} | {'记账' if r.get('booked') else '不够分，要改' if short(r['scores'], p in core) else ''} |"
            for p, r in sorted(state.scores.items())]
    return ["", "## 页面打分", "", "| 页 | 平均 | " + " | ".join(ITEMS) + " | 谁打的 | 还差什么 |", "|---" * (len(ITEMS) + 4) + "|", *rows]
