"""面：一种人（或程序）从一个地方进来用它，写在 surfaces.json 里。读它、查它、说出尺寸和没跑的。设计 3.9。"""
from __future__ import annotations

import json
import re
from collections import namedtuple

import globs
from base import TOOL, matches
from trace import listed

NAME = "surfaces.json"
USED = ("看", "敲", "调")
WEB = ("390", "768", "1280")   # 没写尺寸时用的三种
PICTURES = (".png", ".jpg", ".jpeg", ".webp")
NOD = "还差负责人对样板页的一句话"
NO_STYLE = "没参与的人还没把样板用过一遍：没有 construction/style/review.md"
PHONE = 480                    # 不超过它的才算手机
WORDS = ("小程序", "桌面", "安装包", "命令行", "App", "SDK", "开放接口")
KEPT = ("mark", "read", "restart", "backup", "wipe", "restore")   # 有一个面存东西就都要
NOTHING = re.compile(r"不存(?!\w)")  # 后面是标点或到头。“不存在本机，都在服务端”不是它
THEIRS = "存在用户自己那里"      # 手机、浏览器、他的电脑：我们备份不了，换版本不能弄丢
FREE = (*KEPT, "migrate")      # 部署步骤里，照事实可以写不需要的；别的任何项目都要

Size = namedtuple("Size", "text name width zoomed")   # 写的原文、截图和报告里的名字、页面真正有多宽、放大过没有


def size_of(value):
    """390、"900x640"、"900x640@2"（放大到 200%，页面能用的只剩一半）。看不懂的是 None。"""
    found = re.fullmatch(r"(\d+)" if type(value) is int else r"(\d+)x(\d+)(?:@(\d(?:\.\d+)?))?", str(value), re.ASCII)
    if not found or type(value) is bool:
        return None
    width, zoom = int(found.group(1)), found.group(3) if found.re.groups > 1 else None
    if width <= 0 or zoom and float(zoom) <= 0 or (found.re.groups > 1 and int(found.group(2)) <= 0):
        return None
    plain = not zoom or float(zoom) == 1
    return Size(str(value), str(width) if plain else f"{width}@{zoom}", width if plain else int(width / float(zoom)), not plain)


def told(sizes):
    """给人看：390、768、1280 三种宽度。"""
    return f"{'、'.join(s.name for s in sizes)} {'一两三四五六七八九'[len(sizes) - 1] if len(sizes) < 10 else len(sizes)}种宽度"


def narrowest(sizes):
    """最窄的那种，放大过的不算；都放大过就都算。"""
    return min([s for s in sizes if not s.zoomed] or sizes, key=lambda s: s.width)


def written(value):
    """真的写了：不是空的，也没留着模板里那句〔……〕。"""
    text, form = str(value or "").strip(), TOOL.parent / "templates" / NAME
    left = [x for x in re.findall(r"〔[^〕]*〕", form.read_text(encoding="utf-8")) if len(x) > 8] if form.is_file() else []
    return bool(text) and not (text.startswith("〔") and text.endswith("〕")) and not any(x in text for x in left)


class Surfaces:
    """给 Package 用的那一半。没有 surfaces.json 的旧包：有页面的当一个网页面，没有的当一个“调”的面，照旧规则。"""

    def has_surfaces(self):
        if "has surfaces" not in self._read:
            self._read["has surfaces"] = (self.dir / NAME).is_file()
        return self._read["has surfaces"]

    def surfaces(self):
        """能用的那几个面；没有这个文件就是空的。"""
        if "surfaces" not in self._read:
            rows = self.json(NAME, need=False) if self.has_surfaces() else []
            self._read["surfaces"] = list({r["id"]: r for r in reversed(rows) if r.get("id")}.values())[::-1]
        return self._read["surfaces"]

    def surface_of(self, page):
        """这一页归哪个面；说不出就是空的。只有一个面时不用写。"""
        rows, said = self.surfaces(), self.pages().get(page, {}).get("surface", "")
        return next((r for r in rows if r["id"] == said), {}) if said or len(rows) != 1 else rows[0]

    def by_browser(self, layer):
        return self.layers().get(layer, {}).get("kind") == "playwright"

    def walked(self, behavior, page):
        """这条行为在不在看这一页的那一层。旧包看它用什么跑，不看它叫什么。"""
        return behavior.get("layer") == self.surface_of(page).get("walk") if self.has_surfaces() else self.by_browser(behavior.get("layer"))

    def seen_pages(self):
        """人看的页，不算命令和函数的那几份。"""
        return {p: head for p, head in self.pages().items() if not self.has_surfaces() or self.surface_of(p).get("used") == "看"}

    def browser_pages(self):
        """浏览器里看的页：要扫 axe、查页面规则、截图。"""
        return {p: head for p, head in self.seen_pages().items() if not self.has_surfaces() or self.by_browser(self.surface_of(p).get("walk"))}

    def sizes(self, layer):
        """这一层在哪几种尺寸看。同一层只有一组。"""
        return [s for s in map(size_of, self.face_of(layer).get("sizes") or map(int, WEB)) if s]

    def face_of(self, layer):
        """这一层看的是哪个面：走一遍是它的，其次先做完是它的；哪个面都没提到就是空的。page.ts 的 said 也这么找。"""
        return next((r for field in ("walk", "first") for r in self.surfaces() if r.get(field) == layer), {})

    def page_sizes(self, page):
        return self.sizes(self.surface_of(page).get("walk"))

    def told_sizes(self, pages):
        """给评审、施工的人看：几个面的尺寸不一样，就分开说。"""
        groups = {}
        for page in pages:
            groups.setdefault(told(self.page_sizes(page)), []).append(page)
        return "；".join(f"{'、'.join(mine)} 是 {said}" if len(groups) > 1 else said for said, mine in groups.items())

    def sizes_for(self, layer):
        """交给测试的 ORDEXA_SIZES；旧包、哪个面都没提到的层不给，用助手自己的默认。"""
        return ",".join(s.text for s in self.sizes(layer)) if self.face_of(layer) else ""

    def not_run(self):
        """该做、这里没条件做的，一条一句。"""
        needs = {n["id"]: n for n in self.needs()}
        return [f"{r.get('title') or r['id']}：{x['what']}" + (f"（等 {x['needs']} {needs[x['needs']]['what']}）" if x.get("needs") in needs else "") for r in self.surfaces() for x in r.get("not_run") or [] if x.get("what")]

    def not_run_lines(self):
        """接在一句话后面，每条一行。工具不替它说过。"""
        return "".join(f"\n没跑：{x}" for x in self.not_run())

    def left_out(self):
        """没做的检查：[(DECISIONS.md 里要找得到的字, 整句)]，不适用的和没跑的。"""
        if not self.has_surfaces():
            return []
        rows = [((name, why), f"部署步骤 {name} 不适用：{why}") for name, why in (self.json("deploy.json").get("not_needed") or {}).items() if why]
        rows += [((r.get("title", ""),), f"{r.get('title')} 没有查无障碍：没人看") for r in self.surfaces() if r.get("a11y") == "没人看"]
        return rows + [((x["what"],), f"没跑：{r.get('title')}：{x['what']}") for r in self.surfaces() for x in r.get("not_run") or [] if x.get("what")]

    # ---- 查漏 ----
    def check_free(self, free):
        """写了不需要的部署步骤，照事实看能不能不要。旧包不查。"""
        if not self.has_surfaces():
            return
        spot, always = self.where("deploy.json", "not_needed"), [n for n in free if n not in FREE]
        if always:
            self.bad("格式不对", f"部署步骤 {'、'.join(always)} 写了不需要，可哪种项目都要", spot,
                     "在 steps 里写命令：build 打出成品，up 在干净地方装上，smoke 真用一次，stop、down 停掉、卸掉，upgrade、rollback 换一版再换回来。命令行、库、静态页也这样；真发布没条件做，写进 surfaces.json 的 not_run")
        if ("mark" in free) != ("read" in free):
            one, other = ("mark", "read") if "mark" in free else ("read", "mark")
            self.bad("格式不对", f"部署步骤 {other} 写了命令，{one} 却写不需要：只有一半，比不了数据", spot, "两样一起写命令：mark 从正式入口写进一条，read 把它读出来打印；真的什么都不存，两样一起写不需要")
        writes = next((n for n, op in self.operations().items() if op["writes"] and op["method"] != "get"), "")
        needs = [(KEPT, f"接口 {writes} 会写表")] if writes else []
        for row in self.surfaces():
            keeps = row.get("keeps", "").strip()
            if keeps.startswith(THEIRS):
                needs.append((KEPT[:3], f"面 {row['id']} 的东西存在用户自己那里：{keeps}"))
            elif keeps and not NOTHING.match(keeps):
                needs.append((KEPT, f"面 {row['id']} 存着东西：{keeps}"))
        for steps, why in needs:
            lost = [n for n in free if n in steps]
            if lost:
                self.bad("格式不对", f"部署步骤 {'、'.join(lost)} 写了不需要，可{why}", spot,
                         "在 steps 里写命令：写进一条（mark）、读出来（read），重启、备份、清空、恢复以后都还在。" + ("" if writes else f"存在用户的手机、浏览器、电脑里的，{NAME} 的 keeps 以“{THEIRS}”开头，备份那三步可以不要；什么都不存、或者丢了不要紧的，写“不存”，后面用标点隔开"))
                break

    def lacks(self, row, fields, step):
        missing = [f for f in fields if not written(row.get(f))]
        if missing:
            self.bad("格式不对", f"面 {row['id']} 缺 {'、'.join(missing)}", self.where(NAME, row["id"]), f"第 {step} 步补上；每样写到什么程度照模板")
        return missing

    def check_surfaces(self, step):
        """每一步只查那一步该写的。旧包没有这个文件，照旧规则，什么都不查。"""
        if not self.has_surfaces():
            if step == 1 and not self.project.building:
                self.bad("缺文件", f"缺 {NAME}：没写谁从哪进来用它", self.where(NAME), f"写出 package/{NAME}，一种人（或程序）从一个地方进来用它就是一个面，先写 id、title、used（看、敲、调）、who、enter。{self.example(NAME)}")
            elif step == 1 and self.project.building and NAME in (json.loads((self.dir / "MANIFEST.json").read_text(encoding="utf-8")).get("files") or {}):
                self.bad("缺文件", f"缺 {NAME}：收到的包里有它，现在没了", self.where(NAME), f"从 git 里还原：git checkout HEAD -- package/{NAME}；已经提交了删除，就从删掉它之前的那次提交里取。不要这个面了，就在文件里删那一个面")
            return
        getattr(self, f"surfaces_{step}", lambda: None)()

    def surfaces_1(self):
        from plan import SHAPES  # plan 引着这个文件，只能用到时再引
        rows, spot, seen, known = self.json(NAME), self.where(NAME), set(), SHAPES[NAME][0]
        self.text(NAME)
        if not rows:
            self.bad("格式不对", f"{NAME} 里一个面都没有", spot, "至少一个：命令行、接口、库也各是一个面")
        for number, row in enumerate(rows, 1):
            ident = row.get("id", "")
            if not re.fullmatch(r"[A-Za-z0-9_-]+", ident) or ident in seen:
                self.bad("格式不对", f"第 {number} 个面的 id {ident!r} " + ("用了两次" if ident in seen else "不对"), spot, "用英文小写起一个名字，比如 admin、weapp、cli，不重复；页面表头的 surface 写的就是它")
                continue
            seen.add(ident)
            odd = [k for k in row if k not in known] + [f"not_run 的 {k}" for x in row.get("not_run") or [] for k in x if k not in known["not_run"][0]]
            if odd:
                self.bad("格式不对", f"面 {ident} 里不认识 {'、'.join(dict.fromkeys(odd))}", self.where(NAME, ident), f"字段名只有 {'、'.join(known)}；not_run 里每条是 what 和 needs。写错了名字的，等于没写")
            self.lacks(row, ("title", "used", "who", "enter"), 1)
            if row.get("used") and row["used"] not in USED:
                self.bad("格式不对", f"面 {ident} 的 used 写的是“{row['used']}”", self.where(NAME, ident), "只能写 看（人看屏幕）、敲（人或脚本敲命令，定时任务也算）、调（别的程序来调）")
        said = " ".join(str(v) for row in rows for v in row.values())
        for word in () if self.project.building else WORDS:
            near = rf"(?<![A-Za-z]){word}(?![A-Za-z.])" if word.isascii() else word
            if not re.search(near, said, re.I if word == "SDK" else 0):
                found = self.mentioned(near)
                if found:
                    self.project.remind(f"资料里写着“{word}”（{found}），{NAME} 里没有哪个面提到它：是一个入口就加一个面，不做就在 DECISIONS.md 写一句")

    def mentioned(self, pattern):
        sources = self.sources()
        return next((f"sources/{name}:{n}" for name in sources.files if name.rsplit(".", 1)[-1].lower() in ("md", "txt", "csv", "json", "html") for n, line in enumerate(sources.lines(name), 1) if re.search(pattern, line)), "")

    def surfaces_5(self):
        rows, pages = self.surfaces(), self.pages()
        for row in rows:
            spot = self.where(NAME, row["id"])
            self.lacks(row, ("look",), 5)
            for value in row.get("sizes") or []:
                if not size_of(value):
                    self.bad("格式不对", f"面 {row['id']} 的 sizes 里 {value!r} 看不懂", spot, '写成宽度 390，或者 "900x640"，放大到 200% 写 "900x640@2"')
            names = [s.name for s in map(size_of, row.get("sizes") or []) if s]
            twice = sorted({n for n in names if names.count(n) > 1})
            if twice:
                self.bad("格式不对", f"面 {row['id']} 的 sizes 里有两种都叫 {'、'.join(twice)}，截图会互相盖掉", spot, "一种宽度只留一种高度")
            if row.get("used") == "看" and not any(self.surface_of(p) is row for p in pages):
                self.bad("没覆盖", f"面 {row['id']}「{row.get('title', '')}」是给人看的，可没有一页归它", spot, f"在 design/pages/ 写它的页面" + (f"，表头加一行 surface: {row['id']}" if rows[1:] else ""))
        for ident, page in pages.items():
            if not self.surface_of(ident):
                said = page.get("surface")
                self.bad("断链", f"{ident} 的 surface 写的是“{said}”，没有这个面" if said else f"有 {len(rows)} 个面，{ident} 没写归哪一个", self.where(f"design/pages/{ident}.md"), f"表头写 surface: {'、'.join(r['id'] for r in rows)} 里的一个")

        self.check_nod()
        if self.seen_faces() and not self.project.building:
            self.check_look()

    def seen_faces(self):
        return [r for r in self.surfaces() if r.get("used") == "看"]

    def nods(self):
        """样板页那条决定：topic 以“样板页”开头，ask 是 true。"""
        return [d for d in self.decisions(need=False) if d.get("topic", "").startswith("样板页") and d.get("ask")]

    def lacks_nod(self):
        """给人看、又没有原型的面：样子要负责人点头。照原型的，look 这么写，design/proto/ 里还要真有它的图。"""
        return [r for r in self.seen_faces() if self.has_surfaces() and not (
            str(r.get("look") or "").startswith("照原型") and any(self.pictures("design/proto", p) for p in self.pages() if self.surface_of(p) is r))]

    def pictures(self, folder, page):
        """这一页在那个目录里的图，文件名以页面编号开头。"""
        return sorted(p.relative_to(self.dir).as_posix() for p in (self.dir / folder).rglob("*") if p.suffix.lower() in PICTURES and re.match(re.escape(page) + r"(?!\d)", p.name))

    def typed(self, cards):
        """这几张卡碰没碰给人看的页，和要看的敲、调的面。一页都没碰，就是全部；碰了，只算它们的行为走到的。"""
        rows, known = [r for r in self.surfaces() if r.get("used") != "看"], self.behaviors()
        if not set(self.seen_pages()) & {p for c in cards for p in c["pages"]}:
            return False, rows
        mine = [known[b] for c in cards for b in c["behaviors"] if b in known]
        return True, [r for r in rows if any(self.surface_of(b["page"]) is r if b.get("page") else b["layer"] == r.get("walk") for b in mine)]

    def unanswered(self):
        """还没有负责人一句话的那几条；都有原型、没有给人看的面，就不等。"""
        return [d for d in self.nods() if not d.get("answer", "").strip()] if self.lacks_nod() else []

    def check_nod(self):
        rows = self.lacks_nod() if not self.project.building and not self.nods() else []
        if rows:
            self.bad("没归属", f"面 {'、'.join(r['id'] for r in rows)} 是给人看的，又没有原型：样板页要请负责人点头，decisions.json 里没有这条", "package/decisions.json",
                     '加一条，topic 以“样板页”开头（“样板页：用哪个主意”），"ask": true；他回的话写进 answer。照原型做的不用：look 以“照原型”开头，图放进 design/proto/，文件名以页面编号开头（P-01-默认-1280.png）')

    # ---- 长相：样板页、招牌 ----
    def style_seen(self):
        path = self.project.construction / "style/review.md"
        return path.is_file() and bool(path.read_bytes().strip())

    def check_look(self):
        """给人看的面都要有样板页，有原型的也要。写得好不好不归工具。"""
        look, spot = [p for p in (self.dir / "design/look").rglob("*") if p.is_file()], "package/design/look/"
        names, ends = {p.name for p in look}, {p.suffix.lower() for p in look}
        for row in self.seen_faces():
            pages = [p for p in self.pages() if self.surface_of(p) is row]
            widths = [s.name for s in map(size_of, row.get("sizes") or map(int, WEB)) if s and not s.zoomed]
            if not widths:  # 尺寸看不懂的，别处已经报了；只有放大过的，不要定稿图
                continue
            lost = {p: [f"{p}-{w}.png" for w in widths if f"{p}-{w}.png" not in names] for p in pages}
            need = sorted((p for p in pages if len(lost[p]) < len(widths)), key=lambda p: len(lost[p]))[:min(3, len(pages))]
            files, more = [f for p in need for f in lost[p]], min(3, len(pages)) - len(need)
            if files or more:
                self.bad("缺文件", f"面 {row['id']}「{row.get('title', '')}」的样板页不够：" + "，".join(filter(None, (f"缺 {'、'.join(files)}" if files else "", f"还差 {more} 页，每页 {'、'.join(widths)} 宽各一张" if more else ""))), spot,
                         "至少三页，不到三页的有几页做几页；每页每种宽度一张定稿图，叫 P-03-1280.png")
        if ".html" not in ends:
            self.bad("缺文件", "design/look/ 里没有能打开的网页", spot, "样板页的代码放进来，至少一个 .html，双击能开")
        if ends & {".woff", ".woff2", ".ttf", ".otf", ".jpg", ".jpeg", ".webp", ".avif"} and "LICENSES.md" not in names:
            self.project.remind("package/design/look/ 里有字体或照片，没有 LICENSES.md：写上每样的网址和许可")
        if not self.has_mark():
            self.bad("缺文件", "design/system.md 没有写“招牌”这一节", self.where("design/system.md"), "写上这个系统里别处找不到的那一样东西：在哪几页、什么样子、不许出现在哪")
        if not self.style_seen():
            self.project.remind(NO_STYLE + "。成包之前要有")

    def has_mark(self):
        """“招牌”那一节写了模板以外的话。几个面的，一个面写一小节，也算在里面。"""
        def rows(text):
            text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
            heads = re.finditer(r"^(#+)[ \t]*[\d一二三四五六七八九十.、（）()*_ \t]*(?:[^\n]{1,20}的)?[*_]*招牌.*$", text, re.M)
            return [x.strip() for head in heads for x in re.split(rf"^#{{1,{len(head.group(1))}}}[ \t]", text[head.end():], flags=re.M)[0].splitlines() if x.strip()]
        form = TOOL.parent / "templates/design/system.md"
        given = rows(form.read_text(encoding="utf-8")) if form.is_file() else []
        return any(x not in given for x in rows(self.text("design/system.md", need=False)))

    def surfaces_6(self):
        layers, groups = self.layers(), {}
        self.check_exams()
        for row in self.surfaces():
            ident, spot = row["id"], self.where(NAME, row["id"])
            missing = self.lacks(row, ("first", "walk", "a11y", "look", "keeps", "ship"), 6)
            for field in ("first", "walk"):
                if field not in missing:
                    self.link(row[field], layers, f"面 {ident} 的 {field}：commands.json 的 test 里", spot)
            if row.get("sizes") or row.get("used") == "看":
                groups.setdefault(row.get("walk"), []).append((ident, [str(s) for s in row.get("sizes") or WEB]))
            how = row.get("a11y")
            if how == "没人看" and row.get("used") == "看":
                self.bad("无障碍", f"面 {ident} 是给人看的，a11y 却写着“没人看”", spot, "浏览器内核跑得了的写 axe；跑不了的写一条真行为的编号 B-…，说清查什么")
            elif how == "axe" and row.get("walk") in layers and not self.by_browser(row["walk"]):
                self.bad("无障碍", f"面 {ident} 的 a11y 写 axe，可它的 walk 层 {row['walk']} 不是 playwright", spot, "axe 只能在浏览器里扫：walk 换成 playwright 的那一层，或者 a11y 写一条真行为的编号 B-…")
            elif how and how not in ("axe", "没人看") and not re.fullmatch(r"B-\d{2,}", how):
                self.bad("格式不对", f"面 {ident} 的 a11y 写的是“{how}”", spot, "只能写 axe、一条行为的编号 B-…，或者“没人看”")
            for x in row.get("not_run") or []:
                if not written(x.get("what")) or not written(x.get("needs")):
                    self.bad("格式不对", f"面 {ident} 的 not_run 有一条没写全 what 和 needs", spot, "what 写没跑什么，needs 写 plan.json 里要负责人给的那条的编号 N-…")
        shown = [n for n in layers if self.by_browser(n)]
        for one, two in [(a, b) for i, a in enumerate(shown) for b in shown[i + 1:] if self.sizes_for(a) != self.sizes_for(b)]:
            both = [(x, y) for x in layers[one]["files"] for y in layers[two]["files"] if globs.overlap(x, y)]
            if both:
                self.bad("格式不对", f"test.{one} 和 test.{two} 的 files 盖到同一批文件（{both[0][0]} 和 {both[0][1]}），尺寸却不一样：同一个测试会照两组尺寸各跑一遍", self.where("commands.json", two), f"分到不重叠的目录，比如 tests/{one}/** 和 tests/{two}/**")
        for walk, mine in groups.items():
            if walk in layers and len({tuple(sorted(sizes)) for _, sizes in mine}) > 1:
                self.bad("格式不对", f"{'、'.join(i for i, _ in mine)} 都在 {walk} 层走，sizes 却不一样：" + "；".join(f"{i} 是 {'、'.join(s)}" for i, s in mine), self.where(NAME), "一层只有一组尺寸：写成一样的，或者在 commands.json 里分成两层，各写各的 walk")

    def check_exams(self):
        """工具不会写的语言，小测试由 S-0 的第一张卡写；它有会失败的，不能混进平时要跑的文件里。"""
        for name, layer in self.layers().items():
            path, spot, place = layer.get("exam", ""), self.where("commands.json", name), layer.get("in", "")
            if layer["kind"] != "junit":
                if path:
                    self.bad("格式不对", f"test.{name} 写了 exam，可 {layer['kind']} 的小测试工具自己会写", spot, "去掉 exam；它只给 junit 的层用")
            elif not path and not layer["files"][0].endswith(".py"):
                self.bad("格式不对", f"test.{name} 用 junit，这种语言的小测试工具不会写，又没写 exam：读得对不对没人考过", spot, f'加上 "exam": "{place + "/" if place else ""}…"：一个文件，里面是会过、会失败、跳过、崩掉四个小测试，由 S-0 的第一张卡写')
            elif path and (path != path.strip("/") or ".." in path.split("/") or place and not path.startswith(place + "/") or matches(path, [f for x in self.layers().values() for f in x["files"]])):
                self.bad("格式不对", f"test.{name} 的 exam 写的是 {path}", spot, "写一个文件，从仓库根写起" + (f"，在 {place}/ 下面" if place else "") + "；里面有会失败的测试，不能落在哪一层的 files 里，不然平时也会跑到它")

    def surfaces_7(self):
        behaviors, needs = self.behaviors(), {n["id"] for n in self.needs()}
        for row in self.surfaces():
            ident, spot = row["id"], self.where(NAME, row["id"])
            if re.fullmatch(r"B-\d{2,}", row.get("a11y", "")):
                self.link(row["a11y"], behaviors, f"面 {ident} 的 a11y：行为", spot)
            for x in row.get("not_run") or []:
                if x.get("needs") and x["needs"] not in needs:
                    self.bad("断链", f"面 {ident} 的 not_run“{x.get('what', '')}”等 {x['needs']}，plan.json 的 needs 里没有它", spot, "在 plan.json 的 needs 加上要负责人给的那一条，或者改成真有的编号")
        for walk in dict.fromkeys(r.get("walk") for r in self.surfaces() if r.get("walk") in self.layers()):
            trips = [b for b in behaviors.values() if b.get("journey") and b.get("layer") == walk]
            alone = [r for r in self.surfaces() if r.get("walk") == walk and not any(b.get("page") and self.surface_of(b["page"]) is r for b in trips)]
            loose = [b for b in trips if not b.get("page")]  # 没写 page 的，一条只抵一个面
            if len(loose) >= len(alone):
                continue
            if loose:
                self.bad("没覆盖", f"{'、'.join(r['id'] + '「' + r.get('title', '') + '」' for r in alone)} 都在 {walk} 层走，没写 page 的旅程只有 {len(loose)} 条，抵不了 {len(alone)} 个面", self.place("acceptance.json"),
                         f'一个面至少一条 "layer":"{walk}","journey":"J-…" 的行为，用做好的成品从头走到尾。给 ' + "、".join(f"「{r.get('title', '')}」" for r in alone[len(loose):] or alone) + " 另写一条从它的入口（" + "；".join(f"“{r.get('enter', '')}”" for r in alone[len(loose):] or alone) + "）进来的旅程，不是把原来那条拆开。有页面的写上 page，就认得出是哪个面的")
                continue
            for row in alone:
                self.bad("没覆盖", f"面 {row['id']}「{row.get('title', '')}」没有一条旅程在 {walk} 层从头走到尾", self.place("acceptance.json"),
                         f'给「{row.get("title", "")}」另写一条从它的入口进来的旅程："layer":"{walk}","journey":"J-…"，用做好的成品，从“{row.get("enter", "")}”进去；写在别的层、直接调内部函数的不算')

    def surfaces_8(self):
        rows = self.left_out()
        found = re.search(r"^(#+)[^\n]*没有做的检查[^\n]*\n(.*?)(?=^#|\Z)", self.text("DECISIONS.md", need=False), re.M | re.S)
        lost = [said for keys, said in rows if not found or not any(k and k in found.group(2) for k in keys)]
        if lost:
            self.project.remind(f"DECISIONS.md 的“这个包没有做的检查”里没写：{listed(lost)}")
