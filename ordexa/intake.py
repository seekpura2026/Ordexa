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
import hashlib
import json
import re
import time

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
    return headings, blocks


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
    if old and old["path"] != rel:
        raise OrdexaError("I02", rel, "alias '{}' is already used by {}; pass --as".format(alias, old["path"]))
    headings, blocks = parse(text, alias)
    ids = {block["id"] for block in blocks}
    changed = []
    if old:
        for block in old["blocks"] + old.get("changed", []):
            if block["id"] not in ids and block["id"] not in {item["id"] for item in changed}:
                changed.append(block)
    record = {"alias": alias, "path": rel, "kind": kind, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
              "headings": headings, "blocks": blocks, "changed": changed}
    paths.write_text(root, "{}/{}.json".format(SOURCES, alias), json.dumps(record, ensure_ascii=False, indent=1) + "\n")
    old_ids = {block["id"] for block in old["blocks"]} if old else set()
    return {"alias": alias, "path": rel, "blocks": len(blocks), "new": len(ids - old_ids),
            "changed": len(changed), "under_headings": sum(1 for b in blocks if b["trail"]),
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


def preview(text, width=72):
    """One-line preview of a block."""
    flat = " ".join(text.split())
    return flat if len(flat) <= width else flat[:width - 1] + "…"
