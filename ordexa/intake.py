"""Source registry: split Markdown sources into blocks with stable IDs and line locators.

The block segmentation is adapted from engineering-delivery v6.3.5 (commit e842420),
``templates/package/checks/build_prd_index.py`` (``split_blocks`` and ``headings_of``).
Kept: paragraph, list-item and table-row segmentation, code fences, HTML comments and
setext/ATX headings. Dropped: comma/semicolon clause splitting, keyword classification,
metadata and reference heuristics. New: heading-text paths and content-hash IDs.

A block ID is ``<alias>#<heading hash>@<content hash>`` (8 hex each). The heading hash covers
the path of heading texts from the top down to the block's heading, each normalised (leading
section numbers such as "3.2 ", "04 ", "一、" stripped, whitespace collapsed), so inserting or
renumbering sections leaves other IDs unchanged. A single level-1 heading that comes first is
the document title (it often carries a version) and is left out of the paths. n identical copies under one
heading get ``-1of<n>`` … ``-<n>of<n>``. When a source changes, new text gives new IDs; blocks that disappeared
are kept as ``changed`` and re-anchored (P2b-2).
"""
import difflib
import hashlib
import json
import re
import textwrap
import time
import unicodedata

from ordexa.errors import OrdexaError
from ordexa.util import paths

SOURCES = ".ordexa/sources"
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$")
SETEXT = re.compile(r"^\s*(=+|-+)\s*$")
RULE_LINE = re.compile(r"^(?:[=\-_*]\s*){3,}$")
BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
SEPARATOR = re.compile(r"^\|?[\s:|-]+\|?$")
ALIAS = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
NUMBERING = re.compile(r"^(?:第[0-9一二三四五六七八九十百]+[章节部分篇]\s*|[0-9]+(?:\.[0-9]+)*[.)、．]?\s+"
                       r"|[0-9]+(?:\.[0-9]+)+[.)、．]?|[一二三四五六七八九十百]+[、.．]\s*|[(（][0-9一二三四五六七八九十]+[)）]\s*)")
POINTER = re.compile(r"见第|详见|参见|参考第|[Ss]ee (?:section|chapter|§)|[Rr]efer to")


def hash8(text):
    """First 8 hex digits of sha256."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def normalise_heading(title):
    """Heading text without leading section numbering, whitespace collapsed."""
    return " ".join(NUMBERING.sub("", title.strip(), count=1).split()) or " ".join(title.split())


def _is_separator(line):
    stripped = line.strip()
    return bool(SEPARATOR.match(stripped)) and "-" in stripped


class _Splitter:
    """One pass over the lines; collects headings and blocks."""

    def __init__(self, lines, skip_title=False):
        self.lines = lines
        self.skip_title = skip_title
        self.stack = []
        self.heading_hash = hash8("")
        self.trail = []
        self.title = ""
        self.headings = []
        self.blocks = []
        self.buf = []
        self.buf_start = 0
        self.buf_kind = "para"
        self.items = []  # (indent, block index) of the open list items: a nested item's parent (P2b-2b item 7)
        self.parent = None
        self.numbered = False  # the current table's header marks a row-number column (P2b-2b item 1)

    def flush(self, end):
        text = " ".join(part.strip() for part in self.buf).strip()
        if text:
            self.add(self.buf_start, end, self.buf_kind, text)
            if self.buf_kind == "item":
                self.items.append((self.buf_indent, len(self.blocks) - 1))
        self.buf = []

    def add(self, start, end, kind, text):
        self.blocks.append({"heading": self.heading_hash, "trail": self.trail, "title": self.title, "line": start,
                            "end": end, "kind": kind, "text": text})
        if kind == "item":
            self.blocks[-1]["parent"] = self.parent

    def heading(self, number, level, title):
        self.items, self.numbered = [], False
        self.title = re.sub(r"\s+#+\s*$", "", title).strip()
        if self.skip_title and not self.headings:
            self.headings.append({"heading": self.heading_hash, "trail": [], "title": self.title,
                                  "line": number, "level": level})
            return
        while self.stack and self.stack[-1][0] >= level:
            self.stack.pop()
        self.stack.append((level, normalise_heading(self.title)))
        self.trail = [text for _level, text in self.stack]
        self.heading_hash = hash8("\n".join(self.trail))
        self.headings.append({"heading": self.heading_hash, "trail": self.trail, "title": self.title,
                              "line": number, "level": level})

    def run(self):
        lines = self.lines
        number = 0
        fence, fence_start, fence_body, in_comment = None, 0, [], False
        while number < len(lines):
            number += 1
            line = lines[number - 1]
            stripped = line.strip()
            following = lines[number] if number < len(lines) else ""
            if not stripped.startswith("|"):
                self.numbered = False  # the row-number column ends with its table (P2b-2c item 7)
            if fence:  # closed only by the same character, at least as long (CommonMark; P2b-2d item 1)
                if re.fullmatch(re.escape(fence[0]) + "{" + str(len(fence)) + ",}", stripped):
                    self.add(fence_start, number, "code", "\n".join(fence_body) or "[empty code block]")
                    fence = None
                else:
                    fence_body.append(line.rstrip())
                continue
            if in_comment:
                in_comment = "-->" not in stripped
                continue
            if stripped and not line[0].isspace() and (stripped.startswith(("<!--", "|", "```", "~~~")) or (
                    RULE_LINE.match(stripped) and not self.buf)):
                self.items = []  # a margin comment, table, fence or thematic break ends a list (P2b-2d item 1)
            if stripped.startswith("<!--"):
                self.flush(number - 1)
                in_comment = "-->" not in stripped[4:]
                continue
            if stripped.startswith("```") or stripped.startswith("~~~"):
                self.flush(number - 1)
                fence, fence_start, fence_body = re.match(r"`+|~+", stripped).group(0), number, []
                continue
            match = HEADING.match(line)
            if match:
                self.flush(number - 1)
                self.heading(number, len(match.group(1)), match.group(2))
                continue
            if (stripped and not self.buf and SETEXT.match(following) and not BULLET.match(line)
                    and not stripped.startswith("|")):
                self.heading(number, 1 if following.strip().startswith("=") else 2, stripped)
                number += 1
                continue
            if not stripped or RULE_LINE.match(stripped):
                self.flush(number - 1)
                continue
            if not self.buf and not self.items and line.startswith(INDENTED) and stripped:
                end = number  # an indented code block: after a blank line, outside a list (P2b-2c item 3)
                while end < len(lines) and (lines[end].startswith(INDENTED) or not lines[end].strip() and (
                        end + 1 < len(lines) and lines[end + 1].startswith(INDENTED))):
                    end += 1
                self.add(number, end, "code", "\n".join(x.rstrip() for x in lines[number - 1:end]))
                number = end
                continue
            if stripped.startswith("|"):
                self.flush(number - 1)
                if _is_separator(following):  # the header decides the row-number column for the whole table
                    self.numbered = _cells(stripped)[0].strip("*` ").lower() in ROWNUM_HEADS
                elif not _is_separator(stripped):
                    self.add(number, number, "row", stripped)
                    if self.numbered:
                        self.blocks[-1]["rownum"] = True
                continue
            if BULLET.match(line):
                self.flush(number - 1)
                indent = len(line) - len(line.lstrip())
                while self.items and self.items[-1][0] >= indent:
                    self.items.pop()
                self.parent = self.items[-1][1] if self.items else None
                self.buf, self.buf_start, self.buf_kind, self.buf_indent = [BULLET.sub("", line)], number, "item", \
                    indent
                continue
            if not self.buf:
                if not line.startswith((" ", "\t")):
                    self.items = []  # a paragraph at the margin ends the list
                self.buf_start, self.buf_kind = number, "para"
            self.buf.append(line)
        self.flush(len(lines))
        if fence:
            self.add(fence_start, len(lines), "code", "\n".join(fence_body) or "[unclosed code block]")
        return self.headings, self.blocks


INDENTED = ("    ", "\t")


def _code(text):
    """A code block's lines as rendered: trailing whitespace and the lines' common indentation removed (the list or
    fence around it is no part of the code, P2b-2c item 3), tabs in the indentation first expanded to 4-column stops
    (P2b-2d item 1); its relative indentation and line breaks are kept."""
    return textwrap.dedent("\n".join(re.sub(r"^[ \t]+", lambda m: m.group(0).expandtabs(4), line.rstrip())
                                     for line in text.splitlines()))


def _content(block):
    """The text a block ID hashes: whitespace collapsed; a code block as ``_code`` (P2b-2b item 6)."""
    return _code(block["text"]) if block["kind"] == "code" else " ".join(block["text"].split())


def parse(text, alias):
    """Split Markdown text into headings and blocks with IDs. A nested list item's ID includes its parent item's
    (P2b-2b item 7). Identical copies under one heading are ``-<i>of<n>.<section>``, where ``<section>`` hashes
    every block under that heading: any change there gives every copy a new ID, so a copy's ID never names another
    copy in a later version (P2b-2c item 1); the old copies are carried by aligning the heading's blocks."""
    headings, blocks = _Splitter(text.splitlines()).run()
    if headings and headings[0]["level"] == 1 and sum(1 for h in headings if h["level"] == 1) == 1:
        headings, blocks = _Splitter(text.splitlines(), skip_title=True).run()
    return headings, assign_ids(alias, blocks)


def assign_ids(alias, blocks):
    """Give parsed blocks their IDs and resolve parent links (Markdown and imported table rows alike)."""
    bases, chains = [], []
    for block in blocks:
        up = block.get("parent")
        parent = bases[up] if up is not None else ""
        bases.append("{}#{}@{}".format(alias, block["heading"], hash8(_content(block) + (
            "\x1f" + parent if parent else ""))))
        chains.append(hash8(texts(blocks[up])[1] + "\x1f" + (chains[up] or "")) if up is not None else None)
        block["up"] = chains[-1]  # the enclosing items' compared text, all levels, not the heading (P2b-2d item 3)
    total, seen = {b: bases.count(b) for b in set(bases)}, {}
    section = {h: hash8("\n".join(b for b, x in zip(bases, blocks) if x["heading"] == h)) for h in {
        x["heading"] for x in blocks}}
    for block, base in zip(blocks, bases):
        seen[base] = seen.get(base, 0) + 1
        block["id"] = base if total[base] == 1 else "{}-{}of{}.{}".format(base, seen[base], total[base], section[
            block["heading"]])
    for block in [b for b in blocks if b.get("parent") is not None]:
        block["parent"] = blocks[block["parent"]]["id"]
    return blocks


def is_copy(ident):
    """An ID of one of several identical copies under a heading (any suffix after the content hash)."""
    return len(ident.rsplit("@", 1)[-1]) > 8


def _cells(text):
    return [c.strip() for c in text.strip().strip("|").split("|")]


# A table's first column holds row numbers when its header says so (P2b-2b item 1): "#", "No.", "Nº", "序号",
# "行号" and the like, the forms in the tester's report and common PRD templates. The header is not edited when rows
# are, so both versions of a table decide the same; a column without such a header is data.
ROWNUM_HEADS = {"#", "no", "no.", "nº", "№", "nr", "nr.", "n°", "s/n", "sn", "sl. no.", "row", "序号", "行号", "序"}


# The item reader (P2b-2 §2.3, P2b-2b item 2): a label is an optional keyword, then an ID token and its separator.
# IDs are 1-5 capital letters (an optional "-"), digits, and optional ".digits" parts; a token that reads like a
# priority, a quarter or a version (P0, Q3, V2, H5) counts only after a keyword. A separator is "：", ":", "、", "."
# (not before a digit), "）" after "（keyword）", "]" or "**"; a bare space is none (limit 6). The keyword may be bold
# or in brackets ("**MUST** C1：", "[MUST] C1:"), or stand alone before a separator ("MUST：…"); in a table it is
# the cell that holds only a keyword, in any column, or the start of the cell after the ID ("MUST: …").
KEYWORDS = r"(?:MUST|SHOULD|COULD|WONT|WON'T|MAY|OPEN|NON_GOAL|NON-GOAL)"
PRIORITIES = ("MUST", "SHOULD", "COULD")
LABEL = re.compile(r"^\s*(?:\*\*)?(?:(?:\*\*|\[)?(?P<kw>" + KEYWORDS + r")(?:\*\*|\])?\s*[:：]?\s+)?(?:\*\*|\[)?"
                   r"(?P<id>[A-Z]{1,5}-?\d+(?:\.\d+)*)"
                   r"(?:\*\*|\])?(?:[（(](?P<kw2>" + KEYWORDS + r")[)）])?(?P<sep>\*\*|[:：、]|\.(?!\d)|(?<=[\]*）]))"
                   r"\s*(?:\*\*)?")
KW_ONLY = re.compile(r"^\s*(?:\*\*|\[)?(?P<kw>" + KEYWORDS + r")(?:(?:\*\*|\])\s*[:：]?|\s*[:：])\s*")
CELL_ID = re.compile(r"^(?:\*\*|`)?\[?([A-Z]{1,5}-?\d+(?:\.\d+)*)\]?(?:\*\*|`)?$")
LOOKALIKE = re.compile(r"^(?:P\d|Q[1-4]|V\d+|H5)$")
KEYWORD_AT = re.compile(r"^\s*" + KEYWORDS + r"\s*[:：]?\s*")


def _cell_keyword(cell):
    """The keyword a table cell holds alone (bold, bracketed or in backticks too), or None."""
    bare = re.sub(r"[*`\[\]\s]", "", cell)
    return bare if re.fullmatch(KEYWORDS, bare) else None


def _row(text, rownum=False):
    """(keyword, ID, cells after the ID cell, those cells without the keyword) of a table row."""
    cells = _cells(text)
    at = 1 if rownum else 0
    match = CELL_ID.match(cells[at]) if len(cells) > at else None
    ident = match.group(1) if match and not LOOKALIKE.match(match.group(1)) else None
    rest = cells[at + 1:] if ident else cells[at:]
    kw = next((k for k in map(_cell_keyword, rest) if k), None)
    lead = KEYWORD_AT.match(rest[0]) if ident and rest and not kw else None
    kw = kw or (lead.group(0).strip(" :：") if lead else "")
    bare = [c for c in rest if not _cell_keyword(c)]
    return kw, ident, rest, [KEYWORD_AT.sub("", c) if k == 0 and lead else c for k, c in enumerate(bare)]


def item_id(text, kind, rownum=False):
    """(keyword, ID, label end) of a block's item label, or None. In a table row the ID is the first cell (the second
    after a row-number cell), and the label end is None."""
    if kind == "row":
        kw, ident, _rest, _bare = _row(text, rownum)
        return (kw, ident, None) if ident else None
    match = LABEL.match(text)
    if not match or (LOOKALIKE.match(match.group("id")) and not match.group("kw")):
        return None
    return (match.group("kw") or match.group("kw2") or "", match.group("id"), match.end())


CODE_SPAN = re.compile(r"(`+)(.+?)\1", re.S)


def _pieces(text):
    """[(is a code span, text)] in order; a code span is literal (P2b-2c item 2)."""
    out, at = [], 0
    for match in CODE_SPAN.finditer(text):
        out += [(False, text[at:match.start()]), (True, match.group(0))]
        at = match.end()
    return out + [(False, text[at:])]


def unstrike(text):
    """The text with struck-through parts removed with their content (deleted text, P2b-2b item 3); a strike never
    spans a code span. Labels, keywords, cells and the compared text are all read from this (P2b-2c item 2)."""
    return "".join(piece if code else re.sub(r"~~.*?~~", "", piece, flags=re.S) for code, piece in _pieces(text))


def norm(text, kind):
    """Text as rules 1-2 and the hash compare it (§2.3): NFKC, struck text removed, inline markup removed outside
    code spans, links reduced to their text, whitespace removed. A code block as rendered (``_code``)."""
    text = unicodedata.normalize("NFKC", text)
    if kind == "code":
        return _code(text)
    text = "".join(CODE_SPAN.match(piece).group(2) if code else re.sub(r"[*_`]", "", re.sub(
        r"\[([^\]]*)\]\([^)]*\)", r"\1", piece)) for code, piece in _pieces(unstrike(text)))
    return re.sub(r"\s+", "", text)


def cell(name, value):
    """One field of an imported table row as shown in its block text (P3 importers)."""
    return "{}: {}".format(name, value) if value != "" else "{}:".format(name)


def _rnorm(text):
    """Comparison text of an imported row: NFKC and no whitespace; values are literal, not Markdown markup."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def _record_texts(block):
    """(pass-1, pass-2, hashed, keyword, ID) of an imported table row: its key column is left out of the compared
    and hashed text like a table row's ID cell, and a keyword-valued cell is left out of the hash."""
    fields, key = block.get("fields") or [], block.get("keycol")
    rest, bare, keyword = [], [], ""
    for index, (name, value) in enumerate(fields):
        if index == key:
            continue
        shown = cell(name, value)
        rest.append(shown)
        found = _cell_keyword(value)
        if not found:
            bare.append(shown)
        elif not keyword:
            keyword = found
    return _rnorm(block["text"]), _rnorm("|".join(rest)), _rnorm("|".join(bare)), keyword, block.get("ident")


def _openapi_texts(block):
    """Comparison text of an OpenAPI block: the whole block text; its stable identity is the ident."""
    text = _rnorm(block["text"])
    return text, text, text, "", block.get("ident")


def texts(block):
    """(pass-1 text, pass-2 text, hashed text, keyword, ID) of a block (§2.3): pass 2 drops the span (and the
    row-number cell), the hashed text also the keyword."""
    if block.get("fields") is not None:
        return _openapi_texts(block) if block.get("ident_kind") else _record_texts(block)
    kind, text = block["kind"], block["text"] if block["kind"] == "code" else unstrike(block["text"])
    if kind == "row":
        kw, ident, rest, bare = _row(text, block.get("rownum"))
        return norm(text, kind), norm("|".join(rest), kind), norm("|".join(bare), kind), kw, ident
    found = item_id(text, kind) if kind != "code" else None
    if found:
        kw, ident, rest = found[0], found[1], text[found[2]:]
    else:
        alone = KW_ONLY.match(text) if kind != "code" else None
        kw, ident, rest = (alone.group("kw"), None, text[alone.end():]) if alone else ("", None, text)
    return norm(text, kind), norm(kw + " " + rest if kw else rest, kind), norm(rest, kind), kw, ident


def ident_prefix(ident):
    """The letter prefix of a source ID; empty for a numeric ID."""
    return re.match(r"[A-Z]*", ident or "").group(0)


FLOOR = 0.6  # rule 3: no suggestion below this similarity, on the text without its label (see the P2b-2b report)


def _parent(heading):
    return hash8("\n".join(heading["trail"][:-1]))


def _renames(old_heads, new_heads, carried, olds, news, flip):
    """Heading hash -> new heading hash for gone headings (§3.3): same level, same parent or the parent's rename, and
    every block of its subtree that rules 1-2 carried lands in the new heading's subtree (at least one)."""
    new_ids = {h["heading"] for h in new_heads}
    gone = sorted((h for h in old_heads if h["heading"] not in new_ids), key=lambda h: len(h["trail"]))
    fresh = [h for h in new_heads if h["heading"] not in {x["heading"] for x in old_heads}]
    mapping = dict(flip)
    for head in gone:
        under = [b for b in olds if b["trail"][:len(head["trail"])] == head["trail"] and b["id"] in carried]
        for cand in fresh:
            if cand["level"] != head["level"] or mapping.get(_parent(head), _parent(head)) != _parent(cand):
                continue
            if under and all(news[carried[b["id"]]]["trail"][:len(cand["trail"])] == cand["trail"] for b in under):
                mapping[head["heading"]] = cand["heading"]
                break
    return mapping


def _flip(old_heads, new_heads):
    """The title flip (§3.3): {old root or old title heading: new title heading or new root}, or {}."""
    titled = lambda hs: bool(hs) and hs[0]["trail"] == []  # noqa: E731 (a skipped title has an empty trail)
    if titled(old_heads) == titled(new_heads):
        return {}
    if titled(old_heads):
        return {hash8(""): next(h["heading"] for h in new_heads if h["level"] == 1)}
    return {next(h["heading"] for h in old_heads if h["level"] == 1): hash8("")}


def _copies(blocks, t):
    """IDs of blocks whose text appears more than once under their heading in that version (P2b-2c item 1)."""
    seen = {}
    for b in blocks:
        seen[(b["heading"], t[b["id"]][0])] = seen.get((b["heading"], t[b["id"]][0]), 0) + 1
    return {b["id"] for b in blocks if seen[(b["heading"], t[b["id"]][0])] > 1}


def _gap(a, b, similar, copied=frozenset()):
    """[(i, j, same)] for one gap between anchors: an edit distance where a substitution costs 2 × (1 - similarity)
    and an insertion or a deletion 1, so an edited block pairs with its own edit; on a tie the earlier blocks keep
    their matches. A gap too big for that pairs only text that occurs once in each side of it (P2b-2d item 2), and
    never text with copies under the heading: those read deleted (the review's W1)."""
    if len(a) * len(b) > 2500:
        return [(i, b.index(x), True) for i, x in enumerate(a) if a.count(x) == 1 and b.count(x) == 1 and x not in
                copied]
    memo = {}

    def sub(x, y):
        if (x, y) not in memo:
            memo[x, y] = 0 if a[x] == b[y] else 2 * (1 - similar(x, y))
        return memo[x, y]
    cost = [[i + j if not i or not j else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost[i][j] = min(cost[i - 1][j - 1] + sub(i - 1, j - 1), cost[i - 1][j] + 1, cost[i][j - 1] + 1)
    out, i, j = [], len(a), len(b)
    while i and j:
        if cost[i][j] == cost[i][j - 1] + 1:
            j -= 1
        elif cost[i][j] == cost[i - 1][j] + 1:
            i -= 1
        else:
            out.append((i - 1, j - 1, a[i - 1] == b[j - 1]))
            i, j = i - 1, j - 1
    return out


def _diff(a, b, similar):
    """[(i, j, same)]: anchors first (text that occurs once in each version, in order), then ``_gap`` between them
    (P2b-2d item 2), so an edited copy is never matched to an identical copy elsewhere, under a heading of any size."""
    both = [(i, b.index(x)) for i, x in enumerate(a) if a.count(x) == 1 and b.count(x) == 1]
    chains = []  # the longest run of anchors in the same order in both versions
    for i, j in both:
        best = max((c for c in chains if c[-1][1] < j), key=len, default=[])
        chains.append(best + [(i, j)])
    anchors = max(chains, key=len, default=[])
    out, last, copied = [], (-1, -1), {x for x in a + b if a.count(x) > 1 or b.count(x) > 1}
    for i, j in anchors + [(len(a), len(b))]:
        out += [(last[0] + 1 + x, last[1] + 1 + y, same) for x, y, same in _gap(
            a[last[0] + 1:i], b[last[1] + 1:j], lambda x, y, o=last: similar(o[0] + 1 + x, o[1] + 1 + y), copied)]
        out += [(i, j, True)] if i < len(a) else []
        last = (i, j)
    return out


def _align(old_blocks, blocks, t, carried, equiv, replaced, copies):
    """Carry blocks by aligning each heading's old and new block sequences (P2b-2c item 1): a gone block aligned to
    an identical appeared block is ``exact``; a block that replaced a gone one is noted in ``replaced`` (its only
    suggestion). An old paragraph aligned to code with the same text is the same block (an indented code block that
    an older version read as a paragraph, P2b-2c item 3)."""
    news = {b["id"] for b in blocks}
    for head in {b["heading"] for b in old_blocks}:
        a = [b for b in old_blocks if b["heading"] == head]
        b = [x for x in blocks if x["heading"] == equiv.get(head, head)]
        if not {x["id"] for x in a + b} & copies and not ({x["kind"] for x in a} >= {"para"} and {
                x["kind"] for x in b} >= {"code"}):
            continue  # only where copies (or a paragraph that is now code) need it: the rest is rule 1
        similar = lambda i, j: difflib.SequenceMatcher(  # noqa: E731
            None, t[a[i]["id"]][2], t[b[j]["id"]][2], autojunk=False).ratio()
        for i, j, same in _diff([t[x["id"]][0] for x in a], [t[x["id"]][0] for x in b], similar):
            g, n = a[i], b[j]
            if g["id"] in news or g["id"] in carried or n["id"] in carried.values() or n["id"] in {
                    x["id"] for x in old_blocks}:
                continue
            legacy = g["kind"] == "para" and n["kind"] == "code" and " ".join(n["text"].split()) == " ".join(
                g["text"].split())  # the raw texts identical, markup included (P2b-2d item 1)
            if same or legacy:
                carried[g["id"]] = n["id"]
            else:
                replaced.setdefault(g["id"], n["id"])
        where = {x["id"]: k for k, x in enumerate(b)}
        for i, g in [(i, g) for i, g in enumerate(a) if i and g["id"] in copies and g["id"] not in news and g[
                "id"] not in carried]:  # a copy follows the block before it when that block moved (P2b-2d item 5)
            k = where.get(a[i - 1]["id"] if a[i - 1]["id"] in news else carried.get(a[i - 1]["id"]), -2) + 1
            if 0 < k < len(b) and t[b[k]["id"]][0] == t[g["id"]][0] and b[k]["id"] not in carried.values() and b[k][
                    "id"] not in {x["id"] for x in old_blocks}:
                carried[g["id"]] = b[k]["id"]


def _rule1(gone, appeared, t, carried, equiv, keyword, copies=frozenset()):
    """Identical text (§3.2 rule 1), both passes: a unique pair, or one block per heading under one heading (or its
    rename). Copies are never paired here (P2b-2c item 1). Returns the prefixes that pass 2 found renumbered. A third
    pass on the hashed text pairs blocks that differ only in their keyword (P2b-2b item 2); those go into
    ``keyword``."""
    renumbered = set()
    gone, appeared = [g for g in gone if g["id"] not in copies], [n for n in appeared if n["id"] not in copies]
    for npass in (0, 1, 2):
        for g in [g for g in gone if g["id"] not in carried]:
            key = t[g["id"]][npass]
            same = [n for n in appeared if n["id"] not in carried.values() and t[n["id"]][npass] == key]
            twins = [x for x in gone if x["id"] not in carried and t[x["id"]][npass] == key]
            pick = same[0] if len(same) == 1 and len(twins) == 1 else None
            if not pick:
                head = equiv.get(g["heading"], g["heading"])
                here = [n for n in same if n["heading"] == head]
                peers = [x for x in twins if x["heading"] == g["heading"]]
                pick = here[0] if len(here) == 1 == len(peers) else None
            if pick:
                carried[g["id"]] = pick["id"]
                was, now = t[g["id"]][4], t[pick["id"]][4]
                if npass == 1 and was and now and was != now:
                    renumbered.add(ident_prefix(was))
                if npass == 2:
                    keyword.add(g["id"])
    return renumbered


def _identity(old_blocks, blocks, t, carried):
    """Carry gone OpenAPI blocks to the one new block with the same (ident_kind, ident), unique in both versions."""
    def keys(items):
        found = {}
        for block in items:
            kind, ident = block.get("ident_kind"), t[block["id"]][4]
            if kind and ident:
                found.setdefault((kind, ident), []).append(block["id"])
        return found

    old_keys, new_keys, matched = keys(old_blocks), keys(blocks), set()
    for key, old_ids in old_keys.items():
        new_ids = new_keys.get(key, [])
        if len(old_ids) == 1 and len(new_ids) == 1 and old_ids[0] not in carried and new_ids[0] not in carried.values():
            carried[old_ids[0]] = new_ids[0]
            matched.add(old_ids[0])
    return matched


def _rule2(old_blocks, blocks, gone, appeared, t, carried, renumbered):
    """Same source ID (§3.2 rule 2): on unless the prefix was renumbered, and then when none of the prefix's old IDs
    disappeared (P2b-2b item 8) or the neighbours agree. Returns {old block ID: what happened to the prefix's IDs}
    for the blocks it was off for."""
    def count(bs):
        found = {}
        for b in bs:
            found[t[b["id"]][4]] = found.get(t[b["id"]][4], 0) + 1
        return found

    def side(bs, block):
        sib = [b["id"] for b in bs if b["heading"] == block["heading"]]
        k = sib.index(block["id"])
        return (sib[k - 1] if k else None, sib[k + 1] if k + 1 < len(sib) else None)
    old_n, new_n = count(old_blocks), count(blocks)
    mapped = dict({b["id"]: b["id"] for b in blocks}, **carried)
    was = {t[b["id"]][4]: t[b["id"]][0] for b in old_blocks if t[b["id"]][4]}
    for g in [g for g in gone if g["id"] not in carried and t[g["id"]][4]]:  # the similarity veto (P2b-2c item 5)
        n = next((n for n in appeared if n["id"] not in carried.values() and t[n["id"]][4] == t[g["id"]][4]), None)
        others = [x for x in appeared if x is not n and x["kind"] == g["kind"] and x["id"] not in carried.values()
                  and was.get(t[x["id"]][4], t[x["id"]][0]) != t[x["id"]][0]]  # only a reused ID (P2b-2d item 4)
        best = _closest(g, others, t)[0] if n else 0
        if best >= FLOOR and best > _closest(g, [n], t)[0]:
            renumbered.add(ident_prefix(t[g["id"]][4]))
    off = {}
    for g in [g for g in gone if g["id"] not in carried and t[g["id"]][4]]:
        ident = t[g["id"]][4]
        prefix = ident_prefix(ident)
        ids = lambda found: {i for i in found if i and ident_prefix(i) == prefix}  # noqa: E731
        lost, added = sorted(ids(old_n) - ids(new_n)), sorted(ids(new_n) - ids(old_n))
        note = "renumbered" if prefix in renumbered else "; ".join(x for x in (
            "deleted " + ", ".join(lost) if lost else "", "added " + ", ".join(added) if added else "") if x)
        if prefix in renumbered:  # off for the whole prefix
            off[g["id"]] = note
            continue
        n = next((n for n in appeared if n["id"] not in carried.values() and t[n["id"]][4] == ident), None)
        if not n or old_n.get(ident) != 1 or new_n.get(ident) != 1:
            continue
        before, after = side(old_blocks, g), side(blocks, n)
        neighbours = any(before) and all(mapped.get(o) == w for o, w in zip(before, after))
        if not lost or neighbours:
            carried[g["id"]] = n["id"]
        else:
            off[g["id"]] = note
    return off


def _closest(g, pool, t):
    """(ratio, block ID) of the most similar block in the pool (code line by line), or (0, None)."""
    def seq(block):
        text = t[block["id"]][2]  # without the label and the keyword (P2b-2b item 10)
        return text.splitlines() if g["kind"] == "code" else text
    best = (0, None)
    for n in pool:
        matcher = difflib.SequenceMatcher(None, seq(g), seq(n), autojunk=False)
        if matcher.real_quick_ratio() > best[0] and matcher.quick_ratio() > best[0]:
            best = max(best, (matcher.ratio(), n["id"]))
    return best


def _anchor(old, headings, blocks, sha):
    """Rules 1-3 (§3.2) for the blocks that disappeared at this registration: (changed records, renamed headings)."""
    olds, news = {b["id"]: b for b in old["blocks"]}, {b["id"]: b for b in blocks}
    gone = [b for b in old["blocks"] if b["id"] not in news]
    appeared = [b for b in blocks if b["id"] not in olds]
    t = {b["id"]: texts(b) for b in old["blocks"] + blocks}
    carried, flip, keyword, replaced = {}, _flip(old["headings"], headings), set(), {}
    copies = _copies(old["blocks"], t) | _copies(blocks, t)
    _align(old["blocks"], blocks, t, carried, {}, replaced, copies)
    identity = _identity(old["blocks"], blocks, t, carried)
    renumbered = _rule1(gone, appeared, t, carried, {}, keyword, copies)
    evidence, kept = dict(carried), {h["heading"] for h in headings}
    for head in [h for h in old["headings"] if h["heading"] not in kept]:  # copies are evidence of a rename too
        for cand in [h for h in headings if h["level"] == head["level"] and h["heading"] not in {
                x["heading"] for x in old["headings"]}]:
            trial = dict(evidence)
            _align(old["blocks"], blocks, t, trial, {head["heading"]: cand["heading"]}, {}, copies)
            if len(trial) > len(evidence):
                evidence = trial
                break
    renames = _renames(old["headings"], headings, evidence, old["blocks"], news, flip)
    _align(old["blocks"], blocks, t, carried, renames, replaced, copies)  # copies under a renamed heading
    renumbered |= _rule1(gone, appeared, t, carried, renames, keyword, copies)
    exact = set(carried) - keyword - identity
    off = _rule2(old["blocks"], blocks, gone, appeared, t, carried, renumbered)
    renames = _renames(old["headings"], headings, carried, old["blocks"], news, flip)
    ends = set(carried.values()) | {c.get("successor") for c in old.get("changed", [])}
    changed = []
    for g in gone:
        record = dict(g, successor=carried.get(g["id"]), at=sha)
        new = news.get(carried.get(g["id"]), {})
        if g["id"] in exact:  # any change in the chain of enclosing items is a move (P2b-2c item 4)
            moved = renames.get(g["heading"], g["heading"]) != new["heading"] or (
                "up" in g and "up" in new and g["up"] != new["up"])
            record["how"] = "exact-moved" if moved else "exact"
        elif g["id"] in carried:
            record["how"] = "id " + t[g["id"]][4] if t[g["id"]][4] else "keyword"
        else:
            record["how"] = "ids-changed" if g["id"] in off else "deleted"
            if off.get(g["id"]):
                record["ids"] = off[g["id"]]
            pool = [n for n in appeared if n["kind"] == g["kind"] and n["id"] not in ends and t[n["id"]][0] != t[
                g["id"]][0]]  # never another identical copy
            ratio, closest = _closest(g, [news[replaced[g["id"]]]] if g["id"] in replaced else pool, t)
            if closest and (ratio >= FLOOR or g["id"] in replaced):
                record.update(closest=closest, ratio=round(ratio, 2))
        changed.append(record)
    titles = {h["heading"]: h["title"] for h in old["headings"] + headings}
    renamed = [{"old": o, "new": n, "old_title": titles[o], "new_title": titles[n], "at": sha}
               for o, n in renames.items() if o in titles and n in titles and titles[o] != titles[n]]
    return changed, renamed


def default_alias(rel_path):
    """Alias from the file name: lower case, letters and digits, dashes elsewhere."""
    stem = rel_path.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
    alias = re.sub(r"[^a-z0-9]+", "-", stem).strip("-")[:32]
    return alias or "src"


def load_sources(root):
    """All registered sources, sorted by alias."""
    folder = paths.contained(root, SOURCES)
    if not folder.is_dir():
        return []
    found = []
    for item in sorted(folder.glob("*.json")):
        found.append(json.loads(paths.read_text(root, item)))
    return found


def register(root, target, kind, alias=None):
    """Register (or re-register) a source and return a summary dict."""
    started = time.perf_counter()
    rel = paths.display(root, target)
    if not paths.contained(root, rel).is_file():
        raise OrdexaError("I02", rel, "source file not found")
    from ordexa import importers
    fmt = importers.detect(rel)
    if fmt in ("xlsx", "xls", "ods"):
        raw = paths.read_bytes(root, rel)
    else:
        try:
            text = paths.read_text(root, rel)
        except UnicodeDecodeError:
            raise OrdexaError("I02", rel, "source is not UTF-8 text")
    existing = {source["alias"]: source for source in load_sources(root)}
    by_path = {source["path"]: source for source in existing.values()}
    if alias is None:
        alias = by_path[rel]["alias"] if rel in by_path else default_alias(rel)
    if not ALIAS.match(alias):
        raise OrdexaError("I02", rel, "alias must match [a-z0-9-], at most 32 characters: " + alias)
    old = existing.get(alias)
    if old and old["path"] != rel and paths.contained(root, old["path"]).exists():
        raise OrdexaError("I02", rel, "alias '{}' is already used by {}; pass --as".format(alias, old["path"]))
    from ordexa import secrets  # the registry never holds a secret-shaped match (P2c-2b item 2)
    if fmt == "markdown":
        headings, blocks = parse(secrets.redact(text), alias)  # moved file re-registers (§3.9)
    elif fmt in ("xlsx", "xls", "ods"):
        headings, blocks = importers.parse(rel, raw, alias, fmt)
    else:
        headings, blocks = importers.parse(rel, text, alias, fmt)
    ids = {block["id"] for block in blocks}
    sha = hashlib.sha256(raw if fmt in ("xlsx", "xls", "ods") else text.encode("utf-8")).hexdigest()
    fresh, renamed = _anchor(old, headings, blocks, sha) if old else ([], [])
    kept = {b["id"]: b for b in (old or {}).get("blocks", [])}
    for block in blocks:
        block["since"] = kept[block["id"]].get("since") if block["id"] in kept else sha
        if block["id"] in kept:  # an unchanged row keeps the decision its hash was taken with (P2b-2b item 1)
            block.pop("rownum", None)
            block.update({"rownum": True} if kept[block["id"]].get("rownum") else {})
    changed = [c for c in (old or {}).get("changed", []) if c["id"] not in ids and c["id"] not in {
        f["id"] for f in fresh}] + fresh
    record = {"alias": alias, "path": rel, "kind": kind, "sha256": sha, "headings": headings, "blocks": blocks,
              "changed": changed, "renamed": (old or {}).get("renamed", []) + renamed,
              "registrations": [x for x in ((old or {}).get("registrations") or [(old or {}).get("sha256")]) if x and x
                                != sha] + [sha]}  # in order, so a page can list what came after a confirmation
    paths.write_text(root, "{}/{}.json".format(SOURCES, alias), json.dumps(record, ensure_ascii=False, indent=1) + "\n")
    old_ids = {block["id"] for block in old["blocks"]} if old else set()
    return {"alias": alias, "path": rel, "blocks": len(blocks), "new": len(ids - old_ids),
            "changed": len(fresh), "anchored": sum(
                1 for c in fresh if c["successor"] and c["how"] != "exact-moved"), "moved": sum(
                1 for c in fresh if c["how"] == "exact-moved"), "lost": sum(1 for c in fresh if not c["successor"]),
            "renamed": ["“{}” → “{}”".format(r["old_title"], r["new_title"]) for r in renamed],
            "under_headings": sum(1 for b in blocks if b["trail"]),
            "seconds": time.perf_counter() - started}


def source_drift(root, sources):
    """Sources whose file content no longer matches the registry: list of (path, reason)."""
    drift = []
    for source in sources:
        try:
            if source["path"].lower().endswith((".xlsx", ".xls", ".ods")):
                data = paths.read_bytes(root, source["path"])
            else:
                data = paths.read_text(root, source["path"]).encode("utf-8")
        except (OSError, UnicodeDecodeError):
            drift.append((source["path"], "missing or unreadable"))
            continue
        if hashlib.sha256(data).hexdigest() != source["sha256"]:
            drift.append((source["path"], "changed since intake"))
    return drift


def block_index(sources):
    """Map block ID -> (block, source, status) for current and changed blocks."""
    index = {}
    for source in sources:
        for block in source.get("changed", []):
            index[block["id"]] = (block, source, "changed")
        for block in source["blocks"]:
            index[block["id"]] = (block, source, "current")
    return index


def heading_key(source, item):
    """``alias#hash`` of a heading or of a block's heading."""
    return "{}#{}".format(source["alias"], item["heading"])


def heading_index(sources):
    """Map ``alias#heading hash`` -> heading record (title, trail, line); includes the text before any heading."""
    index = {}
    for source in sources:
        top = {"heading": hash8(""), "trail": [], "title": "(before the first heading)", "line": 1}
        for heading in [top] + source["headings"]:
            index.setdefault(heading_key(source, heading), dict(heading, alias=source["alias"]))
    return index


def edited(how):
    """True for a link that anchored changed text: by ID, or by the text without its keyword (P2b-2b item 2)."""
    return how.startswith("id ") or how == "keyword"


def appeared(source, shas):
    """Blocks new at the registrations ``shas``: not the successor of a block that changed there (M2)."""
    ends = {c.get("successor") for c in source.get("changed", []) if c.get("at") in shas}
    return [b for b in source["blocks"] if b.get("since") in shas and b["id"] not in ends]


def changed_parts(old, new, width=40, context=12):
    """(old, new) one-line previews around the part that differs: the common head and tail trimmed to ``context``
    characters, so an edit late in a long block stays visible."""
    old, new = " ".join(old.split()), " ".join(new.split())
    head = next((k for k, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
    tail = next((k for k, (a, b) in enumerate(zip(old[head:][::-1], new[head:][::-1])) if a != b), min(
        len(old), len(new)) - head)
    cut = max(0, head - context)

    def part(text):
        middle = text[cut:len(text) - max(0, tail - context)]
        return ("…" if cut else "") + preview(middle, width) + ("…" if tail > context else "")
    return part(old), part(new)


def preview(text, width=72):
    """One-line preview of a block."""
    flat = " ".join(text.split())
    return flat if len(flat) <= width else flat[:width - 1] + "…"
