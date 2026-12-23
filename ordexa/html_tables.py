"""Zero-dependency HTML table importer (docs/design/P3-importers.md §15): tables -> row blocks; I02 on bad input."""
import re
from html.parser import HTMLParser

from ordexa import importers, intake, secrets
from ordexa.errors import OrdexaError

MAX_FILE, MAX_ROWS, MAX_COLUMNS, MAX_CELLS, MAX_SPAN = 8 * 1024 * 1024, 100000, 16384, 500000, 1000
SKIP = {"script", "style", "template", "noscript"}
SPACES = re.compile(r"[ \t\r\n\f]+")


def _fail(rel, message):
    raise OrdexaError("I02", rel, message)


def _text(parts):
    return re.sub(r" *\n *", "\n", "".join("\n" if p is None else SPACES.sub(" ", p)
                                             for p in parts).strip())


class _Tables(HTMLParser):

    def __init__(self, rel):
        super().__init__(convert_charrefs=True)
        self.rel, self.tables, self.depth, self.skip = rel, [], 0, 0
        self.table = self.row = self.cell = self.cap = None; self.row_line = 0

    def _span(self, attrs, name, line):
        raw = (attrs.get(name) or "").strip()
        if not raw: return 1
        if not raw.isdigit() or not 1 <= int(raw) <= MAX_SPAN:
            _fail(self.rel, "table line {} invalid {} '{}' (1..{})".format(line, name, secrets.redact(raw), MAX_SPAN))
        return int(raw)

    def _end_cell(self):
        if self.cell is not None: self.row.append((_text(self.cell[0]), self.cell[1], self.cell[2])); self.cell = None

    def _end_row(self):
        if self.row is not None: self.table["rows"].append((self.row_line, self.row)); self.row = None

    def _end_cap(self):
        text = None if self.cap is None else _text(self.cap)
        if text and self.table["caption"] is None: self.table["caption"] = text
        self.cap = None

    def handle_starttag(self, tag, attrs):
        line = self.getpos()[0]
        if tag in SKIP: self.skip += 1; return
        if self.skip: return
        if tag == "table":
            if self.depth: _fail(self.rel, "HTML nested table at line {} is not supported; flatten it".format(line))
            self.depth, self.table = 1, {"rows": [], "caption": None}
            self.row = self.cell = self.cap = None
            return
        if not self.depth: return
        if tag == "caption":
            self._end_cell(); self._end_row()
            if self.cap is None and self.table["caption"] is None: self.cap = []
            return
        if self.cap is not None:
            if tag == "br": self.cap.append(None)
            return
        if tag == "tr":
            self._end_cell(); self._end_row(); self.row, self.row_line = [], line
        elif tag in ("td", "th"):
            self._end_cell()
            if self.row is None: self.row, self.row_line = [], line
            attrs = dict(attrs)
            self.cell = ([], self._span(attrs, "colspan", line), self._span(attrs, "rowspan", line))
        elif tag == "br" and self.cell is not None:
            self.cell[0].append(None)

    def handle_endtag(self, tag):
        if tag in SKIP: self.skip = max(0, self.skip - 1); return
        if self.skip or not self.depth: return
        if tag == "caption": self._end_cap()
        elif tag in ("td", "th"): self._end_cell()
        elif tag == "tr": self._end_cell(); self._end_row()
        elif tag == "table":
            self._end_cell(); self._end_row(); self._end_cap(); self.tables.append(self.table)
            self.table, self.depth = None, 0

    def handle_data(self, data):
        if self.skip or not self.depth: return
        if self.cap is not None: self.cap.append(data)
        elif self.cell is not None: self.cell[0].append(data)

    def eof(self):
        self._end_cell(); self._end_row(); self._end_cap()
        if self.table is not None: self.tables.append(self.table); self.table, self.depth = None, 0


def _titles(tables):
    out, used = [], set()
    for index, table in enumerate(tables, 1):
        base = (table["caption"] or "").strip() or ("table" if len(tables) == 1 else "table {}".format(index))
        title, n = base, 1
        while title in used: n += 1; title = "{} ({})".format(base, n)
        used.add(title); out.append(title)
    return out


def _expand(rel, title, table):
    grid, lines, total = [], [], 0
    for r, (line, cells) in enumerate(table["rows"]):
        while len(grid) <= r: grid.append({}); lines.append(0)
        lines[r] = lines[r] or line
        row, col = grid[r], 0
        for text, colspan, rowspan in cells:
            while any(col + dc in row for dc in range(colspan)): col += 1
            if col + colspan > MAX_COLUMNS or r + rowspan > MAX_ROWS or total + colspan * rowspan > MAX_CELLS:
                _fail(rel, "HTML table '{}' row {} exceeds limits ({} columns, {} rows, {} cells)".format(
                    title, r + 1, MAX_COLUMNS, MAX_ROWS, MAX_CELLS))
            total += colspan * rowspan
            for dr in range(rowspan):
                while len(grid) <= r + dr: grid.append({}); lines.append(0)
                for dc in range(colspan):
                    grid[r + dr].setdefault(col + dc, text if dr == 0 and dc == 0 else "")
            col += colspan
    return grid, lines


def parse(rel, text, alias):
    """Parse HTML text into (headings, blocks); malformed tables raise I02."""
    if not isinstance(text, str): _fail(rel, "HTML source must be read as UTF-8 text")
    if len(text.encode("utf-8")) > MAX_FILE: _fail(rel, "HTML file is too large (limit {} MiB)".format(MAX_FILE >> 20))
    parser = _Tables(rel)
    try:
        parser.feed(text); parser.close(); parser.eof()
    except OrdexaError:
        raise
    except Exception as exc:
        _fail(rel, "invalid HTML source: {}".format(exc))
    if not parser.tables: _fail(rel, "HTML source has no <table> elements; add a table with header and data")
    headings, blocks = [], []
    for title, table in zip(_titles(parser.tables), parser.tables):
        heading = importers.table_heading("html", title)
        grid, lines = _expand(rel, heading["title"], table)
        rows = [(lines[i] or 1, cells) for i, cells in enumerate(grid) if any(v.strip() for v in cells.values())]
        headings.append(heading)
        blocks.extend(importers.table_blocks(rel, "HTML table", heading["title"], heading, rows))
    return headings, intake.assign_ids(alias, blocks)
