"""Basic zero-dependency XLSX importer (docs/design/P3-importers.md §12).

Reads a ZIP workbook with the standard library: ``xl/workbook.xml`` and its relationships choose worksheets
in workbook order, ``xl/sharedStrings.xml`` supplies shared (rich) strings, and each worksheet's rows become
row blocks with a synthetic heading named after the sheet. Cell types are decoded without styles or dates;
numbers stay raw text. All failures are I02 with an actionable message and the input file is never changed.
"""
import io
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET

from ordexa import importers, intake, secrets
from ordexa.errors import OrdexaError

MAX_FILE = 32 * 1024 * 1024
MAX_ENTRY = 16 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
MAX_ENTRIES = 512
MAX_COLUMNS = 16384
MAX_ROWS = 1048576
CELL_REF = re.compile(r"^([A-Za-z]+)([0-9]+)$")


def _fail(rel, message):
    raise OrdexaError("I02", rel, message)


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _attr(element, name):
    for key, value in element.attrib.items():
        if _local(key) == name:
            return value
    return None


def _children(element, name):
    return [child for child in element if _local(child.tag) == name]


def _child(element, name):
    return next((child for child in element if _local(child.tag) == name), None)


class _Archive:
    """Validated ZIP view: entry limits, encryption and unsafe paths are refused before any part is read."""

    def __init__(self, rel, archive, label="XLSX"):
        self.rel, self.archive, self.infos, self.read, self.label = rel, archive, {}, 0, label
        entries = archive.infolist()
        if not entries:
            _fail(rel, "{} workbook ZIP archive is empty".format(self.label))
        if len(entries) > MAX_ENTRIES:
            _fail(rel, "{} workbook ZIP has {} entries; the limit is {}".format(
                self.label, len(entries), MAX_ENTRIES))
        total = 0
        for info in entries:
            name = info.filename
            parts = name.replace("\\", "/").split("/")
            if name.startswith(("/", "\\")) or (len(name) > 1 and name[1] == ":") or ".." in parts:
                _fail(rel, "{} ZIP entry '{}' is not allowed (path traversal or absolute path)".format(
                    self.label, secrets.redact(name)))
            if info.flag_bits & 0x1:
                _fail(rel, "{} encrypted ZIP entries are not supported (entry '{}')".format(
                    self.label, secrets.redact(name)))
            if info.file_size > MAX_ENTRY:
                _fail(rel, "{} ZIP entry '{}' is too large ({} bytes; limit {} MiB)".format(
                    self.label, secrets.redact(name), info.file_size, MAX_ENTRY >> 20))
            total += info.file_size
            if total > MAX_TOTAL:
                _fail(rel, "{} uncompressed size exceeds the limit of {} MiB".format(self.label, MAX_TOTAL >> 20))
            self.infos[name] = info

    def get(self, name):
        info = self.infos.get(name)
        if info is None:
            return None
        try:
            with self.archive.open(info) as handle:
                data = handle.read(MAX_ENTRY + 1)
        except OrdexaError:
            raise
        except Exception as exc:
            _fail(self.rel, "cannot read {} ZIP entry '{}': {}".format(self.label, secrets.redact(name), exc))
        if len(data) > MAX_ENTRY:
            _fail(self.rel, "{} ZIP entry '{}' is too large (limit {} MiB)".format(
                self.label, secrets.redact(name), MAX_ENTRY >> 20))
        self.read += len(data)
        if self.read > MAX_TOTAL:
            _fail(self.rel, "{} uncompressed size exceeds the limit of {} MiB".format(self.label, MAX_TOTAL >> 20))
        return data


def _xml(rel, name, data, label="XLSX"):
    low = data.lower()
    text = data.decode("utf-16", "ignore").lower() if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ""
    if b"<!doctype" in low or b"<!entity" in low or "<!doctype" in text or "<!entity" in text:
        _fail(rel, "{} part '{}' contains a DOCTYPE/ENTITY declaration; DTDs and entities are not allowed".format(
            label, name))
    try:
        return ET.fromstring(data)
    except Exception as exc:
        _fail(rel, "{} part '{}' is not valid XML: {}".format(label, name, exc))


def _rich(element):
    """Text of a shared/inline string item: all ``<t>`` runs joined, phonetic ``<rPh>`` runs ignored."""
    parts = []

    def walk(node):
        tag = _local(node.tag)
        if tag == "rPh":
            return
        if tag == "t":
            parts.append(node.text or "")
            return
        for child in node:
            walk(child)

    walk(element)
    return "".join(parts)


def _resolve(rel, target, sheet):
    text = (target or "").replace("\\", "/")
    if not text:
        _fail(rel, "XLSX worksheet '{}' has an empty relationship target".format(sheet))
    if ".." in text.split("/"):
        _fail(rel, "XLSX worksheet '{}' relationship target '{}' uses path traversal".format(
            sheet, secrets.redact(target)))
    if text.startswith("/"):
        path = posixpath.normpath(text.lstrip("/"))
    elif text.startswith("xl/"):
        path = posixpath.normpath(text)
    else:
        path = posixpath.normpath("xl/" + text)
    if path.startswith("../") or path == ".." or path.startswith("/"):
        _fail(rel, "XLSX worksheet '{}' relationship target '{}' escapes the package".format(
            sheet, secrets.redact(target)))
    return path


def _worksheets(rel, book):
    raw = book.get("xl/workbook.xml")
    if raw is None:
        _fail(rel, "missing xl/workbook.xml; the file is not a valid XLSX workbook")
    root = _xml(rel, "xl/workbook.xml", raw)
    if _local(root.tag) != "workbook":
        _fail(rel, "xl/workbook.xml is not a workbook part")
    sheets_el = _child(root, "sheets")
    sheets = _children(sheets_el, "sheet") if sheets_el is not None else []
    if not sheets:
        _fail(rel, "XLSX workbook has no worksheets; add at least one worksheet with a header row and data")
    rel_raw = book.get("xl/_rels/workbook.xml.rels")
    if rel_raw is None:
        _fail(rel, "missing xl/_rels/workbook.xml.rels; the workbook has no worksheet relationships")
    rels = {}
    for item in _children(_xml(rel, "xl/_rels/workbook.xml.rels", rel_raw), "Relationship"):
        rid = _attr(item, "Id")
        if rid:
            rels[rid] = (_attr(item, "Target"), _attr(item, "TargetMode"), _attr(item, "Type"))
    out, seen = [], set()
    for sheet in sheets:
        name = _attr(sheet, "name")
        shown = secrets.redact(name or "")
        if not name or not name.strip():
            _fail(rel, "XLSX workbook has a worksheet with an empty name")
        if name in seen:
            _fail(rel, "XLSX workbook has duplicate worksheet name '{}'".format(shown))
        seen.add(name)
        rid = _attr(sheet, "id")
        if not rid or rid not in rels:
            _fail(rel, "XLSX worksheet '{}' has no matching relationship in xl/_rels/workbook.xml.rels".format(shown))
        target, mode, kind = rels[rid]
        if (mode or "").lower() == "external":
            _fail(rel, "XLSX worksheet '{}' is an external relationship; external worksheets are not supported".format(
                shown))
        if kind and not kind.rsplit("/", 1)[-1].endswith("worksheet"):
            _fail(rel, "XLSX worksheet '{}' relationship is not a worksheet part ({})".format(
                shown, secrets.redact(kind.rsplit("/", 1)[-1])))
        path = _resolve(rel, target, shown)
        if path not in book.infos:
            _fail(rel, "XLSX worksheet '{}' references missing part '{}'".format(shown, secrets.redact(path)))
        out.append((name, path))
    return out


def _shared_strings(rel, book):
    raw = book.get("xl/sharedStrings.xml")
    if raw is None:
        return None
    root = _xml(rel, "xl/sharedStrings.xml", raw)
    if _local(root.tag) != "sst":
        _fail(rel, "xl/sharedStrings.xml is not a shared string table")
    return [_rich(si) for si in _children(root, "si")]


def _col_index(letters):
    value = 0
    for char in letters.upper():
        value = value * 26 + ord(char) - 64
        if value > MAX_COLUMNS:
            break
    return value - 1


def _col_name(index):
    out, index = "", index + 1
    while index:
        index, rem = divmod(index - 1, 26)
        out = chr(65 + rem) + out
    return out


def _cell_text(rel, sheet, label, cell, strings):
    kind = cell.get("t")
    v = _child(cell, "v")
    value = "".join(v.itertext()) if v is not None else None
    if kind == "s":
        if value is None:
            return ""
        if strings is None:
            _fail(rel, "XLSX sheet '{}' cell {} uses a shared string but xl/sharedStrings.xml is missing".format(
                sheet, label))
        try:
            index = int(value.strip())
        except ValueError:
            index = -1
        if index < 0 or index >= len(strings):
            _fail(rel, "XLSX sheet '{}' cell {} references shared string '{}' out of range ({} available)".format(
                sheet, label, secrets.redact(value), len(strings)))
        return strings[index]
    if kind == "inlineStr":
        node = _child(cell, "is")
        return _rich(node) if node is not None else ""
    if kind == "b":
        raw = (value or "").strip().lower()
        if raw in ("1", "true"):
            return "true"
        if raw in ("0", "false"):
            return "false"
        return raw
    return value or ""


def _heading(sheet):
    shown = importers._escape(secrets.redact(sheet))
    return {"heading": intake.hash8("xlsx\n" + sheet), "trail": [shown], "title": shown, "line": 1, "level": 1}


def _parse_sheet(rel, sheet, part, raw, strings):
    shown = secrets.redact(sheet)
    root = _xml(rel, part, raw)
    if _local(root.tag) != "worksheet":
        _fail(rel, "XLSX sheet '{}' part '{}' is not a worksheet".format(shown, part))
    data = _child(root, "sheetData")
    rows, prev_row = [], 0
    if data is not None:
        for row_el in _children(data, "row"):
            r_attr = row_el.get("r")
            if r_attr is None:
                row_no = prev_row + 1
            else:
                try:
                    row_no = int(r_attr)
                except ValueError:
                    _fail(rel, "XLSX sheet '{}' has an invalid row number '{}'".format(shown, secrets.redact(r_attr)))
            if row_no < 1 or row_no > MAX_ROWS:
                _fail(rel, "XLSX sheet '{}' row number {} is out of range (1..{})".format(shown, row_no, MAX_ROWS))
            prev_row = row_no
            cells, prev_col = {}, -1
            for cell in _children(row_el, "c"):
                ref = cell.get("r")
                if ref:
                    match = CELL_REF.match(ref)
                    if not match:
                        _fail(rel, "XLSX sheet '{}' has an invalid cell reference '{}'".format(
                            shown, secrets.redact(ref)))
                    col = _col_index(match.group(1))
                else:
                    col = prev_col + 1
                if col < 0 or col >= MAX_COLUMNS:
                    _fail(rel, "XLSX sheet '{}' cell column is out of range (1..{})".format(
                        shown, _col_name(MAX_COLUMNS - 1)))
                prev_col = col
                label = secrets.redact(ref) if ref else "{}{}".format(_col_name(col), row_no)
                cells[col] = _cell_text(rel, shown, label, cell, strings)
            rows.append((row_no, cells))
    used = [(row_no, cells) for row_no, cells in rows if any(value.strip() for value in cells.values())]
    if not used:
        _fail(rel, "XLSX sheet '{}' is empty; add a header row and at least one data row".format(shown))
    head_no, head_cells = used[0]
    width = max(head_cells) + 1
    names, seen_names, shown_names = [], {}, []
    for col in range(width):
        name = head_cells.get(col, "").strip()
        letter = _col_name(col)
        if not name:
            _fail(rel, "XLSX sheet '{}' header row {} column {} has an empty header name (column {}); give every "
                  "column a name".format(shown, head_no, letter, col + 1))
        if name in seen_names:
            _fail(rel, "XLSX sheet '{}' header has duplicate column name '{}' (columns {} and {}; columns {} "
                  "and {})".format(shown, secrets.redact(name), _col_name(seen_names[name]), letter,
                                   seen_names[name] + 1, col + 1))
        seen_names[name] = col
        names.append(name)
        shown_names.append(importers._escape(secrets.redact(name)))
    data_rows = used[1:]
    if not data_rows:
        _fail(rel, "XLSX sheet '{}' has a header row but no data rows".format(shown))
    head_norm = importers._head(names[0])
    keycol = 0 if head_norm in importers._ID_HEADS else None
    rownum = head_norm in importers._ROWNUM_HEADS
    heading, blocks = _heading(sheet), []
    for row_no, cells in data_rows:
        extra = [col for col, value in cells.items() if col >= width and value.strip()]
        if extra:
            _fail(rel, "XLSX sheet '{}' row {} has a value in column {} (column {}) beyond the header (columns "
                  "A..{}); add the column header or remove the value".format(
                      shown, row_no, _col_name(min(extra)), min(extra) + 1, _col_name(width - 1)))
        raw_values = [secrets.redact(cells.get(col, "")) for col in range(width)]
        fields = [[shown_names[i], importers._escape(raw_values[i])] for i in range(width)]
        if keycol is not None:
            ident, block_key = importers._id_value(raw_values[0]), 0
        else:
            ident, block_key = importers._leading_ident(raw_values[0])
        blocks.append(importers._block(fields, ident, block_key, rownum, row_no, row_no, heading))
    return heading, blocks


def parse(rel, data, alias):
    """Parse XLSX bytes into (headings, blocks); every malformed or unsafe workbook raises I02."""
    if not isinstance(data, (bytes, bytearray)):
        _fail(rel, "XLSX source must be read as binary")
    data = bytes(data)
    if len(data) > MAX_FILE:
        _fail(rel, "XLSX file is too large ({} bytes; limit {} MiB)".format(len(data), MAX_FILE >> 20))
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except Exception as exc:
        _fail(rel, "not a valid XLSX workbook (bad ZIP archive): {}".format(exc))
    try:
        with archive:
            book = _Archive(rel, archive)
            sheets, strings = _worksheets(rel, book), _shared_strings(rel, book)
            headings, blocks = [], []
            for name, part in sheets:
                raw = book.get(part)
                if raw is None:
                    _fail(rel, "XLSX worksheet '{}' references missing part '{}'".format(
                        secrets.redact(name), secrets.redact(part)))
                heading, sheet_blocks = _parse_sheet(rel, name, part, raw, strings)
                headings.append(heading)
                blocks.extend(sheet_blocks)
    except OrdexaError:
        raise
    except Exception as exc:
        _fail(rel, "invalid XLSX workbook: {}".format(exc))
    return headings, intake.assign_ids(alias, blocks)
