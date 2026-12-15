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
        self.items = []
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
            if fence:
                if stripped.startswith(fence):
                    self.add(fence_start, number, "code", "\n".join(fence_body) or "[empty code block]")
                    fence = None
                else:
                    fence_body.append(line.rstrip())
                continue
            if in_comment:
                in_comment = "-->" not in stripped
                continue
            if stripped.startswith("<!--"):
                self.flush(number - 1)
                in_comment = "-->" not in stripped[4:]
                continue
            if stripped.startswith("```") or stripped.startswith("~~~"):
                self.flush(number - 1)
                fence, fence_start, fence_body = stripped[:3], number, []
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
            if stripped.startswith("|"):
                self.flush(number - 1)
                if _is_separator(following):  # the header decides the row-number column for the whole table
                    self.numbered = _cells(stripped)[0].strip("*` ").lower() in ROWNUM_HEADS
                elif not _is_separator(stripped):
                    self.add(number, number, "row", stripped)
                    if self.numbered:
                        self.blocks[-1]["rownum"] = True
                continue
            self.numbered = False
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


def _content(block):
    """The text a block ID hashes: whitespace collapsed, but a code block keeps each line's indentation and its line
    breaks (P2b-2b item 6)."""
    if block["kind"] == "code":
        return "\n".join(line.rstrip() for line in block["text"].splitlines())
    return " ".join(block["text"].split())


def parse(text, alias):
    """Split Markdown text into headings and blocks with IDs. A nested list item's ID includes its parent item's
    (P2b-2b item 7). Identical copies under one heading are ``-<i>of<n>``, so a change in their number gives every
    copy a new ID and no citation moves to another copy unseen (P2b-2b item 4)."""
    headings, blocks = _Splitter(text.splitlines()).run()
    if headings and headings[0]["level"] == 1 and sum(1 for h in headings if h["level"] == 1) == 1:
        headings, blocks = _Splitter(text.splitlines(), skip_title=True).run()
    bases = []
    for block in blocks:
        parent = bases[block["parent"]] if block.get("parent") is not None else ""
        bases.append("{}#{}@{}".format(alias, block["heading"], hash8(_content(block) + (
            "\x1f" + parent if parent else ""))))
    total, seen = {b: bases.count(b) for b in set(bases)}, {}
    for block, base in zip(blocks, bases):
        seen[base] = seen.get(base, 0) + 1
        block["id"] = base if total[base] == 1 else "{}-{}of{}".format(base, seen[base], total[base])
    for block in [b for b in blocks if b.get("parent") is not None]:
        block["parent"] = blocks[block["parent"]]["id"]
    return headings, blocks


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


def norm(text, kind):
    """Text as rules 1-2 and the hash compare it (§2.3): NFKC, struck-through text removed with its content (it is
    deleted text, P2b-2b item 3), inline markup removed, links reduced to their text, whitespace removed. A code block
    keeps its indentation and line breaks; only trailing whitespace is ignored (P2b-2b item 6)."""
    text = unicodedata.normalize("NFKC", text)
    if kind == "code":
        return "\n".join(line.rstrip() for line in text.splitlines())
    text = re.sub(r"~~.*?~~", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_`]", "", text)
    return re.sub(r"\s+", "", text)


def texts(block):
    """(pass-1 text, pass-2 text, hashed text, keyword, ID) of a block (§2.3): pass 2 drops the span (and the
    row-number cell), the hashed text also the keyword."""
    kind, text = block["kind"], block["text"]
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


def _rule1(gone, appeared, t, carried, equiv, keyword):
    """Identical text (§3.2 rule 1), both passes: a unique pair, or k copies under one heading (or its rename) in
    order. Returns the prefixes that pass 2 found renumbered. A third pass on the hashed text pairs blocks that differ
    only in their keyword (P2b-2b item 2: a table or a label without an ID); those go into ``keyword``."""
    renumbered = set()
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
                if not here and len({x["heading"] for x in twins}) == 1 == len({n["heading"] for n in same}):
                    here = same  # all copies left one heading and landed under one other
                pick = here[peers.index(g)] if here and len(here) == len(peers) else None
            if pick:
                carried[g["id"]] = pick["id"]
                was, now = t[g["id"]][4], t[pick["id"]][4]
                if npass == 1 and was and now and was != now:
                    renumbered.add(re.match(r"[A-Z]+", was).group(0))
                if npass == 2:
                    keyword.add(g["id"])
    return renumbered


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
    off = {}
    for g in [g for g in gone if g["id"] not in carried and t[g["id"]][4]]:
        ident = t[g["id"]][4]
        prefix = re.match(r"[A-Z]+", ident).group(0)
        ids = lambda found: {i for i in found if i and re.match(r"[A-Z]+", i).group(0) == prefix}  # noqa: E731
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
    carried, flip, keyword = {}, _flip(old["headings"], headings), set()
    renumbered = _rule1(gone, appeared, t, carried, {}, keyword)
    renames = _renames(old["headings"], headings, carried, old["blocks"], news, flip)
    renumbered |= _rule1(gone, appeared, t, carried, renames, keyword)  # k copies under a renamed heading
    exact = set(carried) - keyword
    off = _rule2(old["blocks"], blocks, gone, appeared, t, carried, renumbered)
    renames = _renames(old["headings"], headings, carried, old["blocks"], news, flip)
    ends = set(carried.values()) | {c.get("successor") for c in old.get("changed", [])}
    changed = []
    for g in gone:
        record = dict(g, successor=carried.get(g["id"]), at=sha)
        new = news.get(carried.get(g["id"]), {})
        if g["id"] in exact:  # a parent that changed itself (no anchor, a block that appeared) is no move
            was = g.get("parent") if g.get("parent") in news else carried.get(g.get("parent"))
            fresh = was is None and g.get("parent") and new.get("parent") in {b["id"] for b in appeared} - set(
                carried.values())
            moved = renames.get(g["heading"], g["heading"]) != new["heading"] or ("parent" in g and "parent" in new
                                                                                 and was != new["parent"] and not fresh)
            record["how"] = "exact-moved" if moved else "exact"  # a new parent item is a move (P2b-2b item 7)
        elif g["id"] in carried:
            record["how"] = "id " + t[g["id"]][4] if t[g["id"]][4] else "keyword"
        else:
            record["how"] = "ids-changed" if g["id"] in off else "deleted"
            if off.get(g["id"]):
                record["ids"] = off[g["id"]]
            ratio, closest = _closest(g, [n for n in appeared if n["kind"] == g["kind"] and n["id"] not in ends], t)
            if ratio >= FLOOR:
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
    headings, blocks = parse(text, alias)  # a moved file (its recorded path gone) re-registers its alias (§3.9)
    ids, sha = {block["id"] for block in blocks}, hashlib.sha256(text.encode("utf-8")).hexdigest()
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
            text = paths.read_text(root, source["path"])
        except (OSError, UnicodeDecodeError):
            drift.append((source["path"], "missing or unreadable"))
            continue
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != source["sha256"]:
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
