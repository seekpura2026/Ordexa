"""对着原文查：每一段都有去处，数没丢。只认位置和数字，不判断写得对不对。"""
from __future__ import annotations

import bisect
import collections
import csv
import html
import itertools
import re
import unicodedata

MOST = 20
TEXT = {".md", ".markdown", ".mdx", ".txt", ".text", ".rst", ".adoc", ".org", ".csv", ".tsv"}
PLAIN = {".txt", ".text"}


def tell(pack, name, rows, fix):
    """rows：[(哪里不行, 在哪)]。同一类超过 20 条合成一条，写总数和前 20 个位置。"""
    if len(rows) > MOST:
        pack.bad(name, f"{rows[0][0]}……同一类共 {len(rows)} 处，这里列前 {MOST} 处", "".join(f"\n  {where}：{what}" for what, where in rows[:MOST]), fix)
        return
    for what, where in rows:
        pack.bad(name, what, where, fix)


def listed(rows):
    """提醒里的一串，太长就只写前 20 个。"""
    rows = list(dict.fromkeys(rows))
    return "、".join(rows[:MOST]) + (f"……共 {len(rows)} 处" if len(rows) > MOST else "")


# ---- 原始资料 ----

def decode(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    for code in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(code)
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8-sig", "replace")


def lines_of(text):
    """和编辑器、grep -n 数的行号一样：只认换行，不认分页符、U+2028 这些。"""
    rows = text.split("\n") if "\n" in text else text.split("\r")
    if rows and not rows[-1].strip("\r"):
        rows.pop()
    return [row[:-1] if row.endswith("\r") else row for row in rows]


def entry(value):
    """"PRD.md:12-14" → ("PRD.md", 12, 14)。写法不对返回 None。"""
    found = re.fullmatch(r"(.+):(\d+)(?:-(\d+))?", str(value).strip())
    return (found.group(1), int(found.group(2)), int(found.group(3) or found.group(2))) if found else None


def plain_name(name):
    return unicodedata.normalize("NFC", re.sub(r"^(\./)+", "", name))


class Sources:
    """sources/ 里的文件，读一次就记住。"""

    def __init__(self, folder):
        self.folder, self.there, self._lines = folder, folder.is_dir(), {}
        self.files = {}
        for path in sorted(folder.rglob("*")) if self.there else []:
            name = path.relative_to(folder).as_posix()
            if path.is_file() and not any(part.startswith(".") for part in name.split("/")):
                self.files[plain_name(name)] = path

    def size(self):
        """文字资料一共多少字。"""
        return sum(len(line) for n, p in self.files.items() if p.suffix.lower() in TEXT for line in self.lines(n))

    def lines(self, name):
        name = plain_name(name)
        if name not in self._lines:
            self._lines[name] = lines_of(decode(self.files[name].read_bytes())) if name in self.files else []
        return self._lines[name]

    def wrong(self, name, first, last):
        """这个出处哪里不对；对就返回空。"""
        lines = self.lines(name)
        return "文件不存在" if plain_name(name) not in self.files else "行号超出了文件" if not 1 <= first <= last <= len(lines) \
            else "那几行是空的" if not "".join(lines[first - 1:last]).strip() else ""


# ---- 拆成一段一段 ----

class Passage:
    """kind：text、item、row、code，和不用有去处的 title。spans：里面一句一句占的行。

    title 的 indent 是第几级；bare：下面没有正文，标题本身可能就是要求。"""

    def __init__(self, kind, first, last, text, indent=0, spans=()):
        self.kind, self.first, self.last, self.text, self.indent = kind, first, last, text, indent
        self.spans = list(spans) or [(first, last)]
        self.bare = False

    def __repr__(self):
        return f"{self.kind}:{self.first}-{self.last}:{self.text}"


def clean(text):
    """去掉标记，只留人看见的字。"""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)|</?[A-Za-z][^<>]*>", " ", text)
    text = html.unescape(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text))
    text = re.sub(r"(?<=\d)\*(?=\d)", " × ", text)  # 3*4 是乘
    return re.sub(r"~~+|[*`\u200b-\u200d\ufeff]|(?<!\w)_+|_+(?!\w)", "", text).replace("\xa0", " ").strip()


def says(text):
    return re.search(r"\w", clean(text).replace("_", "")) is not None


PICTURE = re.compile(r"!\[[^\]]*\]\(|<img\b", re.I)
FENCE = re.compile(r"\s*(`{3,}|~{3,})")
HEADING = re.compile(r"\s{0,3}(#{1,6}(\s|$)|#{2,6}(?=[^#\s])|#(?=[^#\s\d!]))")
RULE = re.compile(r"\s*([-*_=])(\s*\1){2,}\s*")
SEPARATOR = re.compile(r"\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*")
ITEM = re.compile(r"(\s*)((?:[-*+•·●○■◆]|\d{1,3}[.)])(?:\s+(?=\S)|$)|[•●○■◆]|\d{1,3}(?:[.)](?=[^\s\d.)])|[、）]\s*)|[（(]\d{1,3}[)）]\s*|[a-zA-Z][.)]\s+|[①-⑳]\s*)(\[[ xX]\]\s+)?")
CONTENTS = re.compile(r"\s*(\[[^\]]*\]\(#[^)]*\)|\[TOC\]|\[\[toc\]\])\s*", re.I)
NUMBERED = [(1, r"第\s*[一二三四五六七八九十百\d]+\s*[章节篇部][分]?"), (2, r"[一二三四五六七八九十]+、"), (3, r"[（(][一二三四五六七八九十]+[)）]"), (4, r"\d+(?:\.\d+)+[.、]?(?=\s|[^\d%])")]
CLAUSE = re.compile(r"\s*(?:\d+(?:\.\d+)+[.、]?\s+(?!元|倍|折|万|亿|天|年|月|小时|分钟|[a-zA-Z%])|第\s*[一二三四五六七八九十百\d]+\s*条\s*)(?=\S)")  # 3.2.1 xxx、第十条 xxx：一条一段
END = re.compile(r"[。；！？;!?…][”’」）)\"']*\s*$|(<br\s*/?>|\\|\s{2})$", re.I)


def level(line, plain):
    """没有 # 的编号标题是第几级，如“第三章 订单”“3.2 审批”。不像标题返回 0。标题里不会有标点和别的数字，有的话当正文。"""
    text = clean(line)
    for number, pattern in NUMBERED + ([(3.5, r"\d+[.、](?!\d)")] if plain else []):
        found = re.match(pattern, text)
        if found:
            rest = text[found.end():].strip()
            deep = found.group().count(".") if number == 4 else 0
            return number + deep if len(rest) <= 30 and not re.search(r"[\d。；！？，：:;,!?|]|^([元倍折万亿天年月周件个米克]|小时|分钟)", rest) else 0
    bold = re.fullmatch(r"\s*(\*\*|__)(.+?)\1\s*[:：]?\s*", line)
    return 9 if bold and len(bold.group(2)) <= 30 and not re.search(r"[\d。；！？，：:;,!?]", bold.group(2)) else 0


def cells(line):
    """表格的一行切成格。反引号里的和 \\| 不算分隔。"""
    body = re.sub(r"`[^`]*`", lambda m: m.group().replace("|", "\0"), line.strip()).replace("\\|", "\0")
    return [c.strip().replace("\0", "|") for c in re.sub(r"^\||\|$", "", body).split("|")]


def without_comments(lines):
    """HTML 注释换成空的，行数不变；代码块里的不动。"""
    out, fence, inside = [], "", False
    for line in lines:
        mark = FENCE.match(line) if not inside else None
        if fence:
            fence = "" if mark and mark.group(1).startswith(fence) and not line[mark.end():].strip() else fence
        elif mark:
            fence = mark.group(1)
        else:
            text, at = "", 0
            while at < len(line):
                end = line.find("-->" if inside else "<!--", at)
                text += "" if inside else line[at:end if end >= 0 else None]
                if end < 0:
                    break
                at, inside = end + (3 if inside else 4), not inside
            line = text
        out.append(line)
    return out


def passages(lines, plain=False):
    """Markdown 或纯文本 → ([Passage], 只有图片的行号, {行: 去掉编号以后的字})。行号从 1 数。"""
    rows = [line if FENCE.match(line) else re.sub(r"^\s{0,3}(?:>\s?)+", "", line) for line in without_comments(lines)]
    out, images, texts, i, n = [], [], {}, 0, len(rows)

    def add(kind, first, last, text="", indent=0, spans=()):
        text = text or " ".join(rows[first - 1:last])
        if says(text):
            out.append(Passage(kind, first, last, clean(text), indent, spans))

    def after(at):
        """下一行有字的。"""
        return next((k for k in range(at, n) if rows[k].strip()), n)

    def starts(at):
        """这一行自己开了头，不接在上一段后面。"""
        row = rows[at]
        return not says(row) or FENCE.match(row) or HEADING.match(row) or RULE.fullmatch(row) or ITEM.match(row) or CLAUSE.match(row) or heading_at(at) or table_at(at) or re.match(r"\s*<table\b", row, re.I)

    def table_at(at):
        return "|" in rows[at] and at + 1 < n and "|" in rows[at + 1] and SEPARATOR.fullmatch(rows[at + 1]) is not None

    def heading_at(at):
        """编号标题下面要有正文才算标题；下面紧跟着同级的，它自己就是内容。"""
        mine, below = level(rows[at], plain), after(at + 1)
        if not mine or below == n:
            return False
        if HEADING.match(rows[below]) and not FENCE.match(rows[below]):
            return False
        other = level(rows[below], plain)
        return not other or other > mine

    if n and rows[0].strip() == "---":  # 文件开头的表头
        close = next((k for k in range(1, min(n, 60)) if rows[k].strip() in ("---", "...")), 0)
        if close and all(re.match(r"\s*(#|-\s|[\w-]+\s*:|$)", r) for r in rows[1:close]):
            add("text", 2, close, " ".join(rows[1:close]))
            i = close + 1
    while i < n:
        row, line = rows[i], i + 1
        fence = FENCE.match(row)
        if fence:
            close = next((k for k in range(i + 1, n) if (m := FENCE.match(rows[k])) and m.group(1).startswith(fence.group(1)) and not rows[k][m.end():].strip()), 0)
            if close:
                add("code", line, close + 1, "\n".join(rows[i + 1:close]))
                i = close + 1
            else:
                i += 1  # 没有收尾的，后面照正文看
            continue
        if not says(row) and not re.match(r"\s*<table\b", row, re.I):
            images += [line] if PICTURE.search(row) else []
            i += 1
        elif HEADING.match(row) or heading_at(i):
            texts[line] = re.sub(r"^[#\s]*(?:\d+(?:\.\d+)*[.、]?(?![\d%])|第\s*\d+\s*[章节篇部条])?", "", clean(row))
            out.append(Passage("title", line, line, clean(row), row.count("#", 0, len(row) - len(row.lstrip(" #"))) if HEADING.match(row) else 10 + level(row, plain)))
            i += 1
        elif RULE.fullmatch(row) or CONTENTS.fullmatch(ITEM.sub("", row, 1)):
            i += 1
        elif table_at(i):
            ordinal = re.fullmatch(r"序号|编号|#|no\.?|id|", clean(cells(row)[0]), re.I)
            i += 2
            while i < n and "|" in rows[i] and rows[i].strip():
                got = cells(rows[i])
                texts[i + 1] = " ".join(got[1:] if ordinal and re.fullmatch(r"\d+(\.\d+)*", clean(got[0])) else got)
                add("row", i + 1, i + 1, " | ".join(got))
                i += 1
        elif re.match(r"\s*<table\b", row, re.I):
            close = next((k for k in range(i, n) if re.search(r"</table>", rows[k], re.I)), i)
            body, first = "\n".join(rows[i:close + 1]), True
            for found in re.finditer(r"<tr\b.*?(?:</tr>|(?=<tr\b)|\Z)", body, re.S | re.I):
                head = not re.search(r"<td\b", found.group(), re.I) or (first and not re.search(r"<th\b", body, re.I))
                begin = line + body.count("\n", 0, found.start())
                if not head:
                    add("row", begin, begin + found.group().rstrip().count("\n"), found.group())
                first = False
            i = close + 1
        else:
            item, begin = ITEM.match(row), i
            indent = len((item.group(1) if item else re.match(r"\s*", row).group()).expandtabs(4))
            if item:
                texts[line] = row[item.end():]
            elif CLAUSE.match(row):
                texts[line] = CLAUSE.sub("", row, 1)
            i += 1
            while i < n and not starts(i) and not (plain and not item and (END.search(rows[i - 1]) or len(rows[i - 1]) < 35)):
                i += 1
            if not item and i == begin + 1 and i < n and re.fullmatch(r"\s{0,3}(=+|-{2,})\s*", rows[i]) and len(clean(row)) <= 40 and not re.search(r"[。；！？，：]", row):
                out.append(Passage("title", line, line, clean(row), 1 if "=" in rows[i] else 2))
                i += 1
                continue
            spans, head = [], begin
            for k in range(begin, i):
                if k == i - 1 or END.search(rows[k]):
                    spans.append((head + 1, k + 1))
                    head = k + 1
            text = rows[begin][item.end():] if item else rows[begin]
            add("item" if item else "text", begin + 1, i, " ".join([text, *rows[begin + 1:i]]), indent, spans)
    titles = [p for p in out if p.kind == "title"]
    for at, p in enumerate(titles):
        below = titles[at + 1] if at + 1 < len(titles) else None
        p.bare = not (below and below.indent > p.indent) and not any(says(row) or PICTURE.search(row) for row in rows[p.last:below.first - 1 if below else n])
    return out, images, texts


def table_file(lines, tab):
    """csv、tsv：第一行是表头，一格里有换行的算一段。"""
    out, reader, last = [], csv.reader((line + "\n" for line in lines), delimiter="\t" if tab else ","), 0
    try:
        for row in reader:
            if last and says(" ".join(row)):
                out.append(Passage("row", last + 1, reader.line_num, clean(" | ".join(row))))
            last = reader.line_num
    except csv.Error:
        return [Passage("row", k, k, clean(line)) for k, line in enumerate(lines, 1) if k > 1 and says(line)]
    return out


# ---- 每一段都有去处 ----

def check(pack):
    """第 1 步。登记和出处的格式在 check_sources 里查。"""
    sources = pack.sources()
    if pack.project.building:
        return  # 只在出包时查
    texts = [n for n, p in sources.files.items() if p.suffix.lower() in TEXT and sources.lines(n)]
    other = [n for n in sources.files if n not in texts and sources.files[n].suffix.lower() not in TEXT]
    if not pack.has("requirements.json"):
        pack.project.remind("还没有 requirements.json，没查原文每一段有没有去处")
        return
    rows = [*pack.requirements(need=False), *pack.decisions(need=False)]
    cited = {n: [] for n in texts}  # 文件 → [(起, 止, 第几条 R 或 D)]
    for index, row in enumerate(rows):
        for value in row.get("source") or []:
            found = entry(value)
            if found and plain_name(found[0]) in cited and not sources.wrong(*found):
                cited[plain_name(found[0])].append((found[1], found[2], index))
    background = read_background(pack, sources)
    split = {n: (table_file(sources.lines(n), n.lower().endswith(".tsv")), [], {}) if re.search(r"\.[ct]sv$", n, re.I)
             else passages(sources.lines(n), sources.files[n].suffix.lower() in PLAIN) for n in texts}
    check_files(pack, sources, other, rows, split, background)
    check_places(pack, split, cited, background)
    check_width(pack, rows, split, cited)
    check_numbers(pack, sources, rows, split, cited, background)


def read_background(pack, sources):
    """{文件: [(起, 止)]}。at 写整个文件、整个目录或几行都行。"""
    out, wrong = {}, []
    if not (pack.dir / "explore/background.json").is_file():
        return out
    for number, row in enumerate(pack.json("explore/background.json", need=False), 1):
        at, spot = row.get("at", ""), f"package/explore/background.json 的第 {number} 条"
        if not at or not row.get("why", "").strip():
            pack.bad("格式不对", f"第 {number} 条缺 " + "、".join(k for k in ("at", "why") if not row.get(k, "").strip()), spot, '写成 {"at": "PRD.md:1-20", "why": "目录"}')
            continue
        whole = [n for n in sources.files if n == plain_name(at) or (at.endswith("/") and n.startswith(plain_name(at)))]
        found = entry(at)
        if whole:
            for name in whole:
                out.setdefault(name, []).append((1, max(len(sources.lines(name)), 1)))
        elif found and not sources.wrong(*found):
            out.setdefault(plain_name(found[0]), []).append(found[1:])
        else:
            wrong.append((f"背景 {at!r} " + (sources.wrong(*found) if found else "这个文件不存在，或写法不对"), spot))
    tell(pack, "出处不对", wrong, "写 PRD.md:1-20、PRD.md（整个文件）或 旧文档/（整个目录）")
    return out


def opaque(path):
    """网页、图片、Word、PDF 这类：点到一行，不等于看过全部。"""
    data = path.read_bytes()
    return path.suffix.lower() in (".html", ".htm") or data[:4] == b"%PDF" or (b"\0" in data and data[:2] not in (b"\xff\xfe", b"\xfe\xff"))


def check_files(pack, sources, other, rows, split, background):
    """不是文字资料的，每一份也要有人读过。接口、库表、代码有 R 或 D 点到就行；别的要有文字版，或者整份写进背景。"""
    pointed = {}
    for row in rows:
        for value in row.get("source") or []:
            if (found := entry(value)) and not sources.wrong(*found):
                pointed.setdefault(plain_name(found[0]), []).append(found[1:])
    turned = {n for n, (parts, _, _) in split.items() if any(p.kind != "title" for p in parts)}
    lost = []
    for name in other:
        shut = opaque(sources.files[name])
        whole = (1, max(len(sources.lines(name)), 1)) in background.get(name, [])
        if not (f"{name}.md" in turned or whole or (not shut and (name in pointed or name in background))):
            lost.append(f"\n  sources/{name}")
    part = []
    for name in other:
        if name in pointed and sources.files[name].suffix.lower() in (".json", ".yaml", ".yml"):
            lines = sources.lines(name)
            marks = covered_lines(len(lines), pointed[name] + background.get(name, []))
            wanted = [k for k, line in enumerate(lines, 1) if says(line)]
            hit = sum(marks[k] for k in wanted)
            if hit < len(wanted):
                part.append(f"{name} 点到 {hit} 行、共 {len(wanted)} 行")
    if part:
        pack.project.remind(f"JSON、YAML 点到几行就算读过了，没点到的看看有没有漏：{listed(part)}")
    if lost:  # 合成一条，不把后面没去处的段落挤掉
        pack.bad("没去处", f"{len(lost)} 份资料没人读过", "".join(lost[:MOST]) + (f"\n  ……共 {len(lost)} 份" if lost[MOST:] else ""), "打开看完。Word、PDF、表格、图片、原型：转成文字，存成同一目录的“原名.md”（原型.html → 原型.html.md），按它登记；接口、库表、代码：出处直接写 openapi.yaml:12；"
                 '真用不上的写进 explore/background.json，说明为什么：{"at": "旧代码/", "why": "…"}')


def covered_lines(count, ranges):
    """每一行有没有被指着。"""
    marks = [0] * (count + 2)
    for first, last in ranges:
        marks[first] += 1
        marks[min(last, count) + 1] -= 1
    total, out = 0, [False]
    for mark in marks[1:count + 1]:
        total += mark
        out.append(total > 0)
    return out


def check_places(pack, split, cited, background):
    lost, half, bare = [], [], []
    for name, (parts, images, _) in split.items():
        count = max([p.last for p in parts], default=0)
        ranges = [(a, b) for a, b, _ in cited[name]] + background.get(name, [])
        marks = covered_lines(count, [(a, b) for a, b in ranges if a <= count])
        bare += [f"{name}:{p.first}" for p in parts if p.bare and not marks[p.first]]
        hit = [p.kind == "title" or any(marks[p.first:p.last + 1]) for p in parts]
        for at, p in enumerate(parts):
            spot = f"sources/{name}:{p.first}" + (f"-{p.last}" if p.last > p.first else "")
            if not hit[at] and not leads(parts, at):
                lost.append((f"这一段没有去处：“{p.text[:40]}”", spot))
            elif p.kind in ("text", "item") and len(p.spans) > 1 and any(marks[p.first:p.last + 1]):
                half += [f"{name}:{a}" for a, b in p.spans if not any(marks[a:b + 1])]
        images[:] = [k for k in images if k > count or not marks[k]]
        if images:
            pack.project.remind(f"原文里有图片，图上的要求工具读不到，自己打开看一遍再登记：{listed(f'{name}:{k}' for k in images)}")
    tell(pack, "没去处", lost, '在说它的那条 R 或 D 的 source 里写上这几行；漏登记的补一条；纯背景写进 explore/background.json：{"at": "PRD.md:1-20", "why": "目录"}')
    if bare:
        pack.project.remind(f"这几个标题下面没有正文，标题本身可能就是要求：{listed(bare)}。是要求就登记，只是分节就不用管")
    if half:
        pack.project.remind(f"同一段里别的行有出处，这几行没有，看看是不是漏了：{listed(half)}")


def leads(parts, at):
    """“支持以下几种：”这样的引子，跟着下面的列表、表格或代码算：下面的有去处，它就有。"""
    p = parts[at]
    if not re.search(r"[:：]$", p.text) or len(p.text) > 30 or re.search(r"\d", p.text) or p.kind not in ("text", "item"):
        return False
    q = parts[at + 1] if at + 1 < len(parts) else p
    return q.kind in ("item", "row", "code") and (p.kind != "item" or q.kind != "item" or q.indent > p.indent)


def check_width(pack, rows, split, cited):
    """一条出处指着一大片，等于没指。"""
    wide = []
    for name, ranges in cited.items():
        firsts = [p.first for p in split[name][0] if p.kind != "title"]
        for first, last, index in ranges:
            many = bisect.bisect_right(firsts, last) - bisect.bisect_left(firsts, first)
            if many > MOST:
                wide.append(f"{rows[index]['id']} 的 {name}:{first}-{last}（{many} 段）")
    if wide:
        pack.project.remind(f"出处指得太宽，看不出说的是哪一句，也就查不出漏：{listed(wide)}。拆成几条，各指各的那几行")


# ---- 数没丢 ----

DIGITS = {c: i for i, c in enumerate("零一二三四五六七八九")}
DIGITS.update({"〇": 0, "两": 2})
UNITS = {"十": 10, "百": 100, "千": 1000}
BIG = {"万": 10_000, "亿": 100_000_000}
NOISE = re.compile(r"https?://\S+|第\s*[\d.]+\s*(?:[章节篇部条款页版期]|部分)|(?:见|参见|参考|详见|如)\s*(?:附录\s*)?\d+(?:\.\d+)+(?:\s*节)?|\[\^?\d+\]")
DATE = re.compile(r"(?<!\d)(?:(\d{4})\s*(?:[-/.]|年)\s*)?(\d{1,2})\s*(?:[-/.]|月)\s*(\d{1,2})(?:\s*日|\s*号|(?![\d.%]))")
NUMBER = re.compile(r"(?<![A-Za-z\d.])(?<![A-Za-z][-_])\d+(?:[,，]\d{3})*(?:\.\d+)?(?!\d)\s*([%％‰]|[万亿千百十](?!分))?")


ORDINAL = re.compile(r"(?<![\d.])\b\d{1,2}\)(?=\s*\S)")


def without_ordinals(text):
    """去掉“1) 登录；2) 导出”这种编号。前面有没配对的左括号的，是括号里的数，留着。"""
    def swap(m):
        depth = 0
        for c in text[:m.start()]:
            depth = depth + 1 if c == "(" else max(depth - 1, 0) if c == ")" else depth
        return m.group() if depth else " "
    return ORDINAL.sub(swap, text)


def plain_number(text):
    whole, _, rest = text.replace(",", "").replace("，", "").partition(".")
    rest = rest.rstrip("0")
    return (whole.lstrip("0") or "0") + ("." + rest if rest else "")


def dates(text):
    """[(位置, 写法, 年月日)]。没写年的，要有“月”字才算，免得把 1-20、3.5 当成日期。"""
    out = []
    for m in DATE.finditer(text):
        year, month, day = m.group(1), int(m.group(2)), int(m.group(3))
        if 1 <= month <= 12 and 1 <= day <= 31 and (year or "月" in m.group()):
            out.append((m.span(), m.group().strip(), (year, month, day)))
    return out


def numbers(text):
    """[(写法, 可以怎么对上)]：5 万 对得上 50000，也对得上 5。"""
    text, out = NOISE.sub(" ", without_ordinals(unicodedata.normalize("NFKC", re.sub("[①-⑳]", " ", clean(text))))), []
    for (first, last), shown, value in reversed(dates(text)):
        out.append((shown, {value}))
        text = text[:first] + " " * (last - first) + text[last:]
    for m in NUMBER.finditer(text):
        sign = m.group(1) or ""
        value = plain_number(re.sub(r"[^\d.,，]", "", m.group()))
        ways = {value + sign} if sign in ("%", "‰") else {value}
        size = UNITS.get(sign) or BIG.get(sign)
        if size:
            ways.add(plain_number(f"{float(value) * size:.4f}"))
        out.append((m.group().strip(), ways))
    return out


def chinese(text):
    """“三天”“一百二十”“两万”“百分之五”里的数。"""
    out = set()
    for whole in re.findall(r"(?:百分之)?[〇零一二两三四五六七八九十百千万亿]+", text):
        percent, body = whole.startswith("百分之"), whole.replace("百分之", "")
        if len(body) > 1 and all(c in DIGITS for c in body):
            out.add(plain_number("".join(str(DIGITS[c]) for c in body)))
            continue
        total = part = digit = 0
        for c in body:
            if c in DIGITS:
                digit = DIGITS[c]
            elif c in UNITS:
                part, digit = part + (digit or 1) * UNITS[c], 0
            else:
                total, part, digit = (total + part + digit or 1) * BIG[c], 0, 0
        out.add(str(total + part + digit) + ("%" if percent else ""))
    return out


def known(row):
    """一条 R 或 D 里写了哪些数。"""
    text = " ".join(str(row.get(k) or "") for k in ("text", "note", "topic", "choice", "reason", "alternative", "answer"))
    out = chinese(text)
    for _, ways in numbers(text):
        out |= ways
    for value in list(out):
        if isinstance(value, tuple):
            out |= {(None, *value[1:]), str(value[1]), str(value[2]), str(value[0])}
    return out


def check_numbers(pack, sources, rows, split, cited, background):
    lost, cache = [], {}
    for name, ranges in cited.items():
        lines, titles = sources.lines(name), split[name][2]
        wanted, at = {}, sorted({k for first, last, _ in ranges for k in range(first, last + 1)} if ranges else ())
        for k in at:
            found = numbers(titles.get(k, lines[k - 1]))
            if found:
                wanted[k] = found
        apart = covered_lines(len(lines), background.get(name, []))
        order, by, grids = sorted(k for k in wanted if not apart[k]), {}, tables(split[name][0])
        for first, last, index in ranges:
            for k in order[bisect.bisect_left(order, first):bisect.bisect_right(order, last)]:
                by.setdefault(k, set()).add(index)
        for k in order:
            for index in by[k]:
                if index not in cache:
                    cache[index] = known(rows[index])
            has = set().union(*(cache[index] for index in by[k]))
            miss = [shown for shown, ways in wanted[k] if not ways & has]
            if miss:
                lost.append((name, k, grids[k], list(dict.fromkeys(miss))))
    if lost:
        pack.project.remind(f"原文这几行的数，指着它的 R 和 D 里都没写：{listed(by_table(lost))}。漏了就补进 text；没用的数不用管")


def tables(parts):
    """{行: 第几张表}。中间隔着别的段落，或者又有一行表头（至少隔两行），就是另一张。"""
    out, number, last = {}, 0, None
    for p in parts:
        if p.kind == "row":
            number += last is None or p.first - last > 2
            out.update(dict.fromkeys(range(p.first, p.last + 1), number))
        last = p.last if p.kind == "row" else None
    return collections.defaultdict(int, out)


def by_table(lost):
    """同一张表里的合成一处说。"""
    out = []
    for (name, grid), rows in itertools.groupby(lost, key=lambda x: (x[0], x[2] or -x[1])):
        rows = list(rows)
        missing = list(dict.fromkeys(m for _, _, _, miss in rows for m in miss))
        where = f"{name}:{rows[0][1]}" + (f"-{rows[-1][1]} 这张表里 {len(rows)} 行" if rows[1:] else "")
        out.append(f"{where} 的 {'，'.join(missing[:MOST])}" + ("……" if missing[MOST:] else ""))
    return out
