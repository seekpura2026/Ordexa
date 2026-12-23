"""Zero-dependency ODS importer (docs/design/P3-importers.md §14): content.xml sheets -> row blocks."""
import io
import zipfile

from ordexa import importers, intake, secrets, xlsx
from ordexa.errors import OrdexaError

MAX_FILE = 32 * 1024 * 1024
MAX_ROWS, MAX_COLUMNS, MAX_CELLS, MAX_USED_ROWS, MAX_REPEAT = 1048576, 16384, 500000, 100000, 1048576
_fail, _local, _attr = xlsx._fail, xlsx._local, xlsx._attr


def _repeat(rel, shown, row_no, raw, what):
    if raw is None: return 1
    raw = raw.strip()
    if not raw.isdigit() or not 1 <= int(raw) <= MAX_REPEAT:
        _fail(rel, "ODS sheet '{}' row {} has an invalid {} repetition '{}' (1..{})".format(
            shown, row_no, what, secrets.redact(raw), MAX_REPEAT))
    return int(raw)


def _rows(element):
    for child in element:
        tag = _local(child.tag)
        if tag == "table-row": yield child
        elif tag in ("table-header-rows", "table-row-group", "table-rows"): yield from _rows(child)


def _paras(el):
    out, stack = [], list(el)
    while stack:
        node = stack.pop(0)
        tag = _local(node.tag)
        if tag in ("p", "h"): out.append("".join(node.itertext()))
        elif tag not in ("annotation", "table"): stack[0:0] = list(node)
    return "\n".join(out)


def _value(el):
    kind = (_attr(el, "value-type") or "").lower(); raw = None
    if kind in ("float", "percentage", "currency"):
        raw = _attr(el, "value"); raw = _attr(el, "float-value") if raw is None else raw
    elif kind == "boolean":
        raw = _attr(el, "boolean-value")
        if raw is not None:
            low = raw.strip().lower()
            return "true" if low in ("true", "1") else "false" if low in ("false", "0") else raw
    elif kind in ("date", "time"):
        raw = _attr(el, kind + "-value")
    if raw is not None: return raw
    raw = _attr(el, "string-value")
    return raw if raw is not None else _paras(el)


def _sheet(rel, sheet, table):
    shown = secrets.redact(sheet)
    used, cursor, total = [], 0, 0
    for row_el in _rows(table):
        row_no = cursor + 1
        rep = _repeat(rel, shown, row_no, _attr(row_el, "number-rows-repeated"), "row")
        cells, col = {}, 0
        for cell in row_el:
            tag = _local(cell.tag)
            if tag not in ("table-cell", "covered-table-cell"): continue
            crep = _repeat(rel, shown, row_no, _attr(cell, "number-columns-repeated"), "column")
            value = "" if tag == "covered-table-cell" else _value(cell)
            if value:
                if col + crep > MAX_COLUMNS:
                    _fail(rel, "ODS sheet '{}' row {} column {} is out of range (1..{})".format(
                        shown, row_no, col + crep, MAX_COLUMNS))
                for k in range(crep): cells[col + k] = value
            col += crep
        if not cells or not any(value.strip() for value in cells.values()): cursor += rep; continue
        added = rep * len(cells)
        if row_no + rep - 1 > MAX_ROWS or len(used) + rep > MAX_USED_ROWS or total + added > MAX_CELLS:
            _fail(rel, "ODS sheet '{}' row {} exceeds limits ({} rows, {} used, {} cells)".format(
                shown, row_no, MAX_ROWS, MAX_USED_ROWS, MAX_CELLS))
        total += added; used.extend((row_no + k, cells) for k in range(rep)); cursor += rep
    heading = importers.table_heading("ods", sheet)
    return heading, importers.table_blocks(rel, "ODS sheet", shown, heading, used)


def parse(rel, data, alias):
    """Parse ODS bytes into (headings, blocks); every malformed or unsafe spreadsheet raises I02."""
    if not isinstance(data, (bytes, bytearray)): _fail(rel, "ODS source must be read as binary")
    data = bytes(data)
    if len(data) > MAX_FILE: _fail(rel, "ODS file too large ({} bytes; limit {} MiB)".format(len(data), MAX_FILE >> 20))
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except Exception as exc:
        _fail(rel, "not a valid ODS spreadsheet (bad ZIP archive): {}".format(exc))
    try:
        with archive:
            book = xlsx._Archive(rel, archive, "ODS")
            raw = book.get("content.xml")
            if raw is None: _fail(rel, "missing content.xml; the file is not a valid ODS spreadsheet")
            root = xlsx._xml(rel, "content.xml", raw, "ODS")
            spread = next((node for node in root.iter() if _local(node.tag) == "spreadsheet"), None)
            if spread is None: _fail(rel, "ODS content.xml has no office:spreadsheet; add a sheet and data")
            tables = [child for child in spread if _local(child.tag) == "table"]
            if not tables: _fail(rel, "ODS workbook has no sheets; add at least one sheet with a header row and data")
            headings, blocks, seen = [], [], set()
            for table in tables:
                name = _attr(table, "name")
                if not name or not name.strip(): _fail(rel, "ODS workbook has a sheet with an empty name")
                if name in seen: _fail(rel, "ODS workbook has duplicate sheet name '{}'".format(secrets.redact(name)))
                seen.add(name)
                heading, sheet_blocks = _sheet(rel, name, table)
                headings.append(heading); blocks.extend(sheet_blocks)
    except OrdexaError:
        raise
    except Exception as exc:
        _fail(rel, "invalid ODS spreadsheet: {}".format(exc))
    return headings, intake.assign_ids(alias, blocks)
