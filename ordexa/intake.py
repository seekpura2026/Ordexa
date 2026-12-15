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
the document title (it often carries a version) and is left out of the paths. The same text twice under one heading gets
``-2``, ``-3``. When a source changes, new text gives new IDs; blocks that disappeared are
kept as ``changed`` (P1: no similarity re-anchoring).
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

    def flush(self, end):
        text = " ".join(part.strip() for part in self.buf).strip()
        if text:
            self.add(self.buf_start, end, self.buf_kind, text)
        self.buf = []

    def add(self, start, end, kind, text):
        self.blocks.append({"heading": self.heading_hash, "trail": self.trail, "title": self.title, "line": start,
                            "end": end, "kind": kind, "text": text})

    def heading(self, number, level, title):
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
                if not _is_separator(stripped) and not _is_separator(following):
                    self.add(number, number, "row", stripped)
                continue
            if BULLET.match(line):
                self.flush(number - 1)
                self.buf, self.buf_start, self.buf_kind = [BULLET.sub("", line)], number, "item"
                continue
            if not self.buf:
                self.buf_start, self.buf_kind = number, "para"
            self.buf.append(line)
        self.flush(len(lines))
        if fence:
            self.add(fence_start, len(lines), "code", "\n".join(fence_body) or "[unclosed code block]")
        return self.headings, self.blocks


def parse(text, alias):
    """Split Markdown text into headings and blocks with IDs (duplicates get a ``-n`` suffix)."""
    headings, blocks = _Splitter(text.splitlines()).run()
    if headings and headings[0]["level"] == 1 and sum(1 for h in headings if h["level"] == 1) == 1:
        headings, blocks = _Splitter(text.splitlines(), skip_title=True).run()
    seen = {}
    for block in blocks:
        base = "{}#{}@{}".format(alias, block["heading"], hash8(" ".join(block["text"].split())))
        seen[base] = seen.get(base, 0) + 1
        block["id"] = base if seen[base] == 1 else "{}-{}".format(base, seen[base])
    _rownums(blocks)
    return headings, blocks


def _cells(text):
    return [c.strip() for c in text.strip().strip("|").split("|")]


def _rownums(blocks):
    """Mark the rows of a table whose first column reads 1, 2, ..., n in that table (P2b-2 §2.1, M5)."""
    tables, last = [], None
    for block in [b for b in blocks if b["kind"] == "row"]:
        if last is None or block["line"] > last + 2 or block["heading"] != tables[-1][-1]["heading"]:
            tables.append([])
        tables[-1].append(block)
        last = block["line"]
    for rows in tables:
        body = rows[1:] if rows and not _cells(rows[0]["text"])[0].isdigit() else rows
        if len(body) > 1 and [_cells(b["text"])[0] for b in body] == [str(i) for i in range(1, len(body) + 1)]:
            for block in body:
                block["rownum"] = True


# The item reader (P2b-2 §2.3): a label is an optional keyword, then an ID token and its separator. IDs are 1-5
# capital letters (an optional "-"), digits, and optional ".digits" parts; a token that reads like a priority,
# a quarter or a version (P0, Q3, V2, H5) counts only after a keyword. A separator is "：", ":", "、", "." (not
# before a digit), "）" after "（keyword）", "]" or "**"; a bare space is none (limit 6).
KEYWORDS = r"(?:MUST|SHOULD|COULD|WONT|WON'T|MAY|OPEN|NON_GOAL|NON-GOAL)"
LABEL = re.compile(r"^\s*(?:\*\*)?(?:(?P<kw>" + KEYWORDS + r")\s*[:：]?\s+)?(?:\*\*|\[)?"
                   r"(?P<id>[A-Z]{1,5}-?\d+(?:\.\d+)*)"
                   r"(?:\*\*|\])?(?:[（(](?P<kw2>" + KEYWORDS + r")[)）])?(?P<sep>\*\*|[:：、]|\.(?!\d)|(?<=[\]*）]))"
                   r"\s*(?:\*\*)?")
CELL_ID = re.compile(r"^(?:\*\*)?\[?([A-Z]{1,5}-?\d+(?:\.\d+)*)\]?(?:\*\*)?$")
LOOKALIKE = re.compile(r"^(?:P\d|Q[1-4]|V\d+|H5)$")
KEYWORD_AT = re.compile(r"(^|\|)\s*" + KEYWORDS + r"\s*[:：]?\s*")


def item_id(text, kind, rownum=False):
    """(keyword, ID, label end) of a block's item label, or None. In a table row the ID is the first cell (the second
    after a row-number cell), and the label end is the end of that cell."""
    if kind == "row":
        cells = _cells(text)
        match = CELL_ID.match(cells[1 if rownum else 0]) if len(cells) > (1 if rownum else 0) else None
        if not match or LOOKALIKE.match(match.group(1)):
            return None
        kw = re.match(KEYWORDS, cells[(2 if rownum else 1)] if len(cells) > (2 if rownum else 1) else "")
        return (kw.group(0) if kw else "", match.group(1), None)
    match = LABEL.match(text)
    if not match or (LOOKALIKE.match(match.group("id")) and not match.group("kw")):
        return None
    return (match.group("kw") or match.group("kw2") or "", match.group("id"), match.end())


def norm(text, kind):
    """Text as rules 1-2 and the hash compare it (§2.3): NFKC, inline markup removed, links reduced to their text, and
    whitespace removed (a code block keeps its line structure)."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"~~|[*_`]", "", text)
    if kind == "code":
        return "\n".join(re.sub(r"\s+", "", line) for line in text.splitlines())
    return re.sub(r"\s+", "", text)


def texts(block):
    """(pass-1 text, pass-2 text, hashed text, keyword, ID) of a block (§2.3)."""
    kind, text = block["kind"], block["text"]
    found = item_id(text, kind, block.get("rownum"))
    kw, ident = (found[0], found[1]) if found else ("", None)
    if kind == "row":
        cells = _cells(text)
        rest = cells[(2 if block.get("rownum") else 1) if found else (1 if block.get("rownum") else 0):]
        second = "|".join(rest)
    else:
        second = kw + " " + text[found[2]:] if found else text
    hashed = KEYWORD_AT.sub(lambda m: m.group(1), second) if kw else second
    return norm(text, kind), norm(second, kind), norm(hashed, kind), kw, ident


FLOOR = 0.5  # rule 3: no suggestion below this similarity (measured: see the P2b-2 report)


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


def _rule1(gone, appeared, t, carried, equiv):
    """Identical text (§3.2 rule 1), both passes: a unique pair, or k copies under one heading (or its rename) in
    order. Returns the prefixes that pass 2 found renumbered."""
    renumbered = set()
    for npass in (0, 1):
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
                if npass and was and now and was != now:
                    renumbered.add(re.match(r"[A-Z]+", was).group(0))
    return renumbered


def _rule2(old_blocks, blocks, gone, appeared, t, carried, renumbered):
    """Same source ID (§3.2 rule 2). Returns the old IDs for which the rule was off."""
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
    off = set()
    for g in [g for g in gone if g["id"] not in carried and t[g["id"]][4]]:
        ident = t[g["id"]][4]
        prefix = re.match(r"[A-Z]+", ident).group(0)
        if prefix in renumbered:  # off for the whole prefix
            off.add(g["id"])
            continue
        n = next((n for n in appeared if n["id"] not in carried.values() and t[n["id"]][4] == ident), None)
        if not n or old_n.get(ident) != 1 or new_n.get(ident) != 1:
            continue
        ids = lambda found: {i for i in found if i and re.match(r"[A-Z]+", i).group(0) == prefix}  # noqa: E731
        before, after = side(old_blocks, g), side(blocks, n)
        neighbours = any(before) and all(mapped.get(o) == w for o, w in zip(before, after))
        if ids(old_n) == ids(new_n) or neighbours:
            carried[g["id"]] = n["id"]
        else:
            off.add(g["id"])
    return off


def _closest(g, pool, t):
    """(ratio, block ID) of the most similar block in the pool (code line by line), or (0, None)."""
    def seq(block):
        text = t[block["id"]][0]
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
    carried, flip = {}, _flip(old["headings"], headings)
    renumbered = _rule1(gone, appeared, t, carried, {})
    renames = _renames(old["headings"], headings, carried, old["blocks"], news, flip)
    renumbered |= _rule1(gone, appeared, t, carried, renames)  # k copies under a renamed heading
    exact = set(carried)
    off = _rule2(old["blocks"], blocks, gone, appeared, t, carried, renumbered)
    renames = _renames(old["headings"], headings, carried, old["blocks"], news, flip)
    ends = set(carried.values()) | {c.get("successor") for c in old.get("changed", [])}
    changed = []
    for g in gone:
        record = dict(g, successor=carried.get(g["id"]), at=sha)
        if g["id"] in exact:
            moved = renames.get(g["heading"], g["heading"]) != news[carried[g["id"]]]["heading"]
            record["how"] = "exact-moved" if moved else "exact"
        elif g["id"] in carried:
            record["how"] = "id " + t[g["id"]][4]
        else:
            record["how"] = "ids-changed" if g["id"] in off else "deleted"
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
    since = {b["id"]: b.get("since") for b in (old or {}).get("blocks", [])}
    for block in blocks:
        block["since"] = since.get(block["id"]) if block["id"] in since else sha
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
