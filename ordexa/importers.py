"""Table importers for structured sources (P3-1, docs/design/P3-importers.md).

CSV (and TSV), JSON, XLSX/ODS, HTML table and Gherkin .feature sources become ordinary source blocks:
one block per data row or record (or Scenario), under a synthetic heading per table/worksheet/Feature.
A block's text is ``field: value | ...`` in the columns' order (escaped so one record stays one line), and its
fields are kept so ``intake.texts`` and ``verify._units`` can compare and cite each cell. Nested JSON objects
flatten to dotted field names; arrays stay compact JSON.
Block IDs are the Markdown ones (``<alias>#<heading>@<content>``); re-registration reuses ``intake._anchor``.
Input is never changed; errors are I02 and leave the registry untouched.
"""
import csv
import io
import json
import math
from pathlib import Path

from ordexa import intake, secrets
from ordexa.errors import OrdexaError

FORMATS = {".md": "markdown", ".markdown": "markdown", ".csv": "csv", ".tsv": "tsv", ".json": "json",
           ".yaml": "openapi", ".yml": "openapi", ".xlsx": "xlsx", ".xls": "xls", ".ods": "ods",
           ".html": "html", ".htm": "html", ".feature": "testspec"}
TABLE = "table"
SUPPORTED = ".md, .markdown, .csv, .tsv, .json, .yaml, .yml, .xlsx, .xls, .ods, .html, .htm, .feature"
MAX_NESTING = 32  # nested JSON objects flattened before I02


def _head(name):
    """A header normalised for the ID-column / row-number-header tables."""
    return "".join(name.strip().lower().replace("_", "").replace("-", "").split())


def _col_name(index):
    """Spreadsheet column letters (0 -> A)."""
    out, index = "", index + 1
    while index:
        index, rem = divmod(index - 1, 26)
        out = chr(65 + rem) + out
    return out


_ID_HEADS = {"id", "编号", "ticketno", "ticketid", "code", "编码", "key", "标识", "no", "no.", "#", "nr",
             "nr.", "nº", "№", "n°", "序号", "行号", "序", "sn", "s/n", "row", "sl.no."}
_ROWNUM_HEADS = {_head(name) for name in intake.ROWNUM_HEADS}


def detect(rel):
    """The importer name for a source path, or I02 for an unsupported extension."""
    suffix = Path(rel).suffix.lower()
    if suffix in FORMATS:
        return FORMATS[suffix]
    shown = repr(suffix) if suffix else "(no extension)"
    raise OrdexaError("I02", rel, "unsupported source format {}; supported: {}".format(shown, SUPPORTED))


def parse(rel, text, alias, fmt=None):
    """Parse a structured source into (headings, blocks); raises I02 for any malformed table."""
    fmt = fmt or detect(rel)
    if fmt in ("csv", "tsv"):
        blocks = _csv_blocks(rel, text, fmt)
    elif fmt == "json":
        from ordexa import openapi
        if openapi.json_is_openapi(text):
            return openapi.parse(rel, text, alias, "json")
        return _json_table(rel, text, alias)
    elif fmt == "openapi":
        from ordexa import openapi
        return openapi.parse(rel, text, alias, "yaml")
    elif fmt == "xlsx":
        from ordexa import xlsx
        return xlsx.parse(rel, text, alias)
    elif fmt == "xls":
        from ordexa import xls
        return xls.parse(rel, text, alias)
    elif fmt == "ods":
        from ordexa import ods
        return ods.parse(rel, text, alias)
    elif fmt == "html":
        from ordexa import html_tables
        return html_tables.parse(rel, text, alias)
    elif fmt == "testspec":
        from ordexa import gherkin
        return gherkin.parse(rel, text, alias)
    else:
        raise OrdexaError("I02", rel, "no table importer for format '{}'".format(fmt))
    return _headings(), intake.assign_ids(alias, blocks)


def _headings():
    """One synthetic heading for the file's table (fixed text, so moving or renaming the file keeps row IDs)."""
    return [{"heading": intake.hash8(TABLE), "trail": [TABLE], "title": TABLE, "line": 1, "level": 1}]


def _escape(text):
    """Display escaping: one record stays one line and ``|`` separates fields unambiguously."""
    out = []
    for char in text:
        if char == "\\":
            out.append("\\\\")
        elif char == "|":
            out.append("\\|")
        elif char == "\n":
            out.append("\\n")
        elif char == "\r":
            out.append("\\r")
        elif char == "\t":
            out.append("\\t")
        elif ord(char) < 32 or ord(char) == 127:
            out.append("\\x{:02x}".format(ord(char)))
        else:
            out.append(char)
    return "".join(out)


def _id_value(raw):
    """A source ID from an ID-column cell: non-empty, at most 64 chars, no whitespace, pipe or colon."""
    value = raw.strip()
    if not value or len(value) > 64 or any(c.isspace() or c in "|:：" for c in value):
        return None
    return value


def _leading_ident(raw):
    """(ID, key column override) for a row without an ID column header: an exact first-cell ID (like a Markdown
    table row), or a source-ID label at the start of the first cell's value (``R4：...``, ``MUST R4：...``)."""
    value = secrets.redact(raw).strip()
    match = intake.CELL_ID.match(value)
    if match and not intake.LOOKALIKE.match(match.group(1)):
        return match.group(1), 0
    found = intake.item_id(value, "item")
    return (found[1] if found else None), None


def _block(fields, ident, keycol, rownum, line, end, head=None):
    head = head or {"heading": intake.hash8(TABLE), "trail": [TABLE], "title": TABLE}
    text = " | ".join(intake.cell(name, value) for name, value in fields)
    block = {"heading": head["heading"], "trail": head["trail"], "title": head["title"], "line": line, "end": end,
             "kind": "row", "text": text, "fields": fields}
    if keycol is not None:
        block["keycol"] = keycol
    if ident:
        block["ident"] = ident
    if rownum:
        block["rownum"] = True
    return block


def table_heading(prefix, name):
    """Synthetic heading for a sheet/table: redacted escaped title/trail, hash from prefix and raw name."""
    shown = _escape(secrets.redact(name))
    return {"heading": intake.hash8(prefix + "\n" + name), "trail": [shown], "title": shown, "line": 1, "level": 1}


def table_blocks(rel, kind, name, heading, rows):
    """Validate rows [(line, {col: text})] (first row header) and build row blocks; I02 on bad grid."""
    if not rows:
        raise OrdexaError("I02", rel, "{} '{}' is empty; add a header row and at least one data row".format(kind, name))
    head_line, head_cells = rows[0]
    width = max(col for col, value in head_cells.items() if value.strip()) + 1
    names, seen, shown = [], {}, []
    for col in range(width):
        cell = head_cells.get(col, "").strip(); letter = _col_name(col)
        if not cell:
            raise OrdexaError("I02", rel, "{} '{}' header row {} column {} has an empty header name (column {}); "
                              "give every column a name".format(kind, name, head_line, letter, col + 1))
        if cell in seen:
            raise OrdexaError("I02", rel, "{} '{}' header has duplicate column name '{}' (columns {} and {}; "
                              "columns {} and {})".format(kind, name, secrets.redact(cell), _col_name(seen[cell]),
                                                          letter, seen[cell] + 1, col + 1))
        seen[cell] = col; names.append(cell); shown.append(_escape(secrets.redact(cell)))
    if len(rows) < 2:
        raise OrdexaError("I02", rel, "{} '{}' has a header row but no data rows".format(kind, name))
    norm = _head(names[0]); keycol = 0 if norm in _ID_HEADS else None; rownum = norm in _ROWNUM_HEADS
    blocks = []
    for line, cells in rows[1:]:
        extra = [col for col, value in cells.items() if col >= width and value.strip()]
        if extra:
            raise OrdexaError("I02", rel, "{} '{}' row {} has a value in column {} (column {}) beyond the header "
                              "(columns A..{}); add the column header or remove the value".format(
                                  kind, name, line, _col_name(min(extra)), min(extra) + 1, _col_name(width - 1)))
        raw = [secrets.redact(cells.get(col, "")) for col in range(width)]
        fields = [[shown[i], _escape(raw[i])] for i in range(width)]
        ident, key = (_id_value(raw[0]), 0) if keycol is not None else _leading_ident(raw[0])
        blocks.append(_block(fields, ident, key, rownum, line, line, heading))
    return blocks


def _csv_blocks(rel, text, fmt):
    """CSV/TSV rows as blocks (RFC 4180 quoting; a strict reader; physical line numbers from ``line_num``)."""
    label, delimiter = ("TSV", "\t") if fmt == "tsv" else ("CSV", ",")
    body = text[1:] if text.startswith("\ufeff") else text
    if not body.strip():
        raise OrdexaError("I02", rel, "{} source is empty; add a header row and at least one data row".format(label))
    reader = csv.reader(io.StringIO(body, newline=""), delimiter=delimiter, strict=True)
    try:
        header = next(reader)
    except StopIteration:
        raise OrdexaError("I02", rel, "{} source is empty".format(label))
    except csv.Error as exc:
        raise OrdexaError("I02", rel, "{} is malformed at line {}: {}; check quotes and quote fields that contain "
                          "the delimiter, quotes or line breaks".format(label, reader.line_num, exc))
    if not header or not any(cell.strip() for cell in header):
        raise OrdexaError("I02", rel, "{} header row is empty (line 1)".format(label))
    names = [cell.strip() for cell in header]
    seen = {}
    for index, name in enumerate(names):
        if not name:
            raise OrdexaError("I02", rel, "{} column {} has an empty header name; give every column a name".format(
                label, index + 1))
        if name in seen:
            raise OrdexaError("I02", rel, "{} header has duplicate column name '{}' (columns {} and {})".format(
                label, secrets.redact(name), seen[name] + 1, index + 1))
        seen[name] = index
    head_norm = _head(names[0])
    keycol = 0 if head_norm in _ID_HEADS else None
    rownum = head_norm in _ROWNUM_HEADS
    shown_names = [_escape(secrets.redact(name)) for name in names]
    blocks = []
    while True:
        before = reader.line_num
        try:
            row = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:
            raise OrdexaError("I02", rel, "{} is malformed at line {}: {}; check quotes and quote fields that "
                              "contain the delimiter, quotes or line breaks".format(label, reader.line_num, exc))
        end = reader.line_num
        if not row:
            continue
        if len(row) != len(names):
            raise OrdexaError("I02", rel, "{} row at line {} has {} field(s); the header has {}; quote fields that "
                              "contain the delimiter or a line break".format(label, before + 1, len(row), len(names)))
        raw_values = [secrets.redact(value) for value in row]
        fields = [[shown_names[i], _escape(raw_values[i])] for i in range(len(names))]
        if keycol is not None:
            ident, block_key = _id_value(raw_values[0]), 0
        else:
            ident, block_key = _leading_ident(raw_values[0])
        blocks.append(_block(fields, ident, block_key, rownum, before + 1, end))
    if not blocks:
        raise OrdexaError("I02", rel, "{} source has a header row but no data rows".format(label))
    return blocks


class _DuplicateKey(Exception):
    def __init__(self, key):
        super().__init__(key)
        self.key = key


def _pairs(pairs):
    found = {}
    for key, value in pairs:
        if key in found:
            raise _DuplicateKey(key)
        found[key] = value
    return found


def _bad_constant(name):
    raise ValueError("non-standard JSON constant {}".format(name))


def _skip(text, i):
    while i < len(text) and text[i] in " \t\r\n":
        i += 1
    return i


def _array_items(text, start, decoder):
    """Decode the array at ``start`` into [(value, start, end)] and the index after its ']' (positions kept)."""
    i = _skip(text, start + 1)
    items = []
    if i < len(text) and text[i] == "]":
        return items, i + 1
    while True:
        i = _skip(text, i)
        if i >= len(text):
            raise json.JSONDecodeError("Expecting value", text, i)
        item_start = i
        value, end = decoder.raw_decode(text, i)
        items.append((value, item_start, end))
        i = _skip(text, end)
        if i < len(text) and text[i] == ",":
            i += 1
            continue
        if i < len(text) and text[i] == "]":
            return items, i + 1
        raise json.JSONDecodeError("Expecting ',' or ']'", text, i)


def _object_items(text, start, decoder):
    """Decode the object at ``start`` into [(key, value, value start, value end)] and the index after its '}'."""
    i = _skip(text, start + 1)
    items, seen = [], set()
    if i < len(text) and text[i] == "}":
        return items, i + 1
    while True:
        i = _skip(text, i)
        if i >= len(text) or text[i] != '"':
            raise json.JSONDecodeError("Expecting property name enclosed in double quotes", text, i)
        key, end = decoder.raw_decode(text, i)
        if key in seen:
            raise _DuplicateKey(key)
        seen.add(key)
        i = _skip(text, end)
        if i >= len(text) or text[i] != ":":
            raise json.JSONDecodeError("Expecting ':' delimiter", text, i)
        i = _skip(text, i + 1)
        value_start = i
        value, end = decoder.raw_decode(text, i)
        items.append((key, value, value_start, end))
        i = _skip(text, end)
        if i < len(text) and text[i] == ",":
            i += 1
            continue
        if i < len(text) and text[i] == "}":
            return items, i + 1
        raise json.JSONDecodeError("Expecting ',' or '}'", text, i)


def _check_tail(text, end):
    tail = _skip(text, end)
    if tail < len(text):
        raise json.JSONDecodeError("Extra data", text, tail)


def _json_kind(value):
    if isinstance(value, dict):
        return "an object"
    if isinstance(value, list):
        return "an array"
    if isinstance(value, str):
        return "a string"
    if isinstance(value, bool):
        return "a boolean"
    if value is None:
        return "null"
    return "a number"


def _json_rows(rel, text, decoder):
    """[(record, line, end_line)] from a top-level array of objects or a wrapper with one array-of-objects field."""
    i = _skip(text, 0)
    if i >= len(text):
        raise OrdexaError("I02", rel, "JSON source is empty; add an array of objects")
    if text[i] == "[":
        items, end = _array_items(text, i, decoder)
        _check_tail(text, end)
        if not items:
            raise OrdexaError("I02", rel, "JSON table has no records: the array is empty")
        return _json_records(rel, text, items)
    if text[i] == "{":
        entries, end = _object_items(text, i, decoder)
        _check_tail(text, end)
        candidates, lists, empties = [], [], []
        for key, value, start, _stop in entries:
            if isinstance(value, list):
                items, _arr_end = _array_items(text, start, decoder)
                if not items:
                    empties.append(key)
                elif all(isinstance(v, dict) for v, _a, _b in items):
                    candidates.append((key, items))
                else:
                    lists.append((key, items))
        if len(candidates) > 1:
            raise OrdexaError("I02", rel, "ambiguous JSON wrapper: fields {} each hold an array of objects; keep "
                              "one".format(", ".join(repr(secrets.redact(key)) for key, _items in candidates)))
        if not candidates:
            if lists:
                if len(lists) == 1:
                    key, items = lists[0]
                    bad = next(item for item in items if not isinstance(item[0], dict))
                    line = text.count("\n", 0, bad[1]) + 1
                    raise OrdexaError("I02", rel, "JSON field '{}' is not an array of objects: the element at line "
                                      "{} is {}; JSON table rows must be objects".format(
                                          secrets.redact(key), line, _json_kind(bad[0])))
            elif len(empties) == 1:
                raise OrdexaError("I02", rel, "JSON field '{}' has no records".format(
                    secrets.redact(empties[0])))
            elif len(empties) > 1:
                raise OrdexaError("I02", rel, "ambiguous JSON wrapper: fields {} are empty arrays; keep one "
                                  "non-empty array of objects".format(
                                      ", ".join(repr(secrets.redact(key)) for key in empties)))
            keys = ", ".join(repr(secrets.redact(key)) for key, *_rest in entries) or "none"
            raise OrdexaError("I02", rel, "unsupported JSON top level: expected an array of objects, or an object "
                              "with one field holding an array of objects (items, rows, data, records); found "
                              "keys: " + keys)
        key, items = candidates[0]
        return _json_records(rel, text, items)
    value, end = decoder.raw_decode(text, i)
    _check_tail(text, end)
    raise OrdexaError("I02", rel, "JSON table must be an array of objects, or an object with one array-of-objects "
                      "field; found " + _json_kind(value))


def _json_records(rel, text, items):
    out = []
    for number, (value, start, end) in enumerate(items, 1):
        line = text.count("\n", 0, start) + 1
        end_line = line + text.count("\n", start, end)
        if not isinstance(value, dict):
            raise OrdexaError("I02", rel, "JSON record {} (line {}) is {}, not an object".format(
                number, line, _json_kind(value)))
        if not value:
            raise OrdexaError("I02", rel, "JSON record {} (line {}) has no fields".format(number, line))
        out.append((value, line, end_line))
    return out


def _utf8(rel, text, where):
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise OrdexaError("I02", rel, "{} contains an unpaired Unicode surrogate".format(where))


def _scalar_value(rel, number, line, key, value):
    """A JSON scalar as display text before escaping: strings raw, booleans lowercase, null literal."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        _utf8(rel, value, "JSON record {} field '{}'".format(number, secrets.redact(key)))
        return value
    if isinstance(value, float) and not math.isfinite(value):
        raise OrdexaError("I02", rel, "JSON record {} (line {}) field '{}' is not a finite number".format(
            number, line, secrets.redact(key)))
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _flatten_record(rel, number, line, record):
    """One JSON record as an ordered dict of dotted field names. Nested objects recurse in key order; empty
    objects/arrays stay as leaves; a dotted-name collision is I02 rather than a silent overwrite."""
    flat = {}

    def add(key, value):
        if key in flat:
            raise OrdexaError("I02", rel, "JSON record {} (line {}) field '{}' conflicts with another field after "
                              "flattening nested objects; rename one key".format(
                                  number, line, secrets.redact(key)))
        flat[key] = value

    def walk(prefix, value, depth):
        if isinstance(value, dict):
            if not value:
                add(prefix, value)
                return
            if depth >= MAX_NESTING:
                raise OrdexaError("I02", rel, "JSON record {} (line {}) field '{}' is nested deeper than {} "
                                  "objects; flatten it or encode it as a string".format(
                                      number, line, secrets.redact(prefix), MAX_NESTING))
            for key, child in value.items():
                if not key:
                    raise OrdexaError("I02", rel, "JSON record {} (line {}) field '{}' has an empty field "
                                      "name".format(number, line, secrets.redact(prefix)))
                walk(prefix + "." + key, child, depth + 1)
        else:
            add(prefix, value)

    for key, value in record.items():
        if not key:
            raise OrdexaError("I02", rel, "JSON record {} (line {}) has an empty field name".format(number, line))
        walk(key, value, 0)
    return flat


def _display_value(rel, number, line, key, value):
    """Display text of one flattened JSON value: scalars as before, arrays as compact JSON, {} empty object."""
    if isinstance(value, dict):
        return "{}"
    if isinstance(value, list):
        try:
            raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except ValueError:
            raise OrdexaError("I02", rel, "JSON record {} (line {}) field '{}' is not a finite number".format(
                number, line, secrets.redact(key)))
        _utf8(rel, raw, "JSON record {} field '{}'".format(number, secrets.redact(key)))
        return raw
    return _scalar_value(rel, number, line, key, value)


def _json_blocks(rel, rows):
    flat_rows = []
    for number, (record, line, end) in enumerate(rows, 1):
        flat_rows.append((_flatten_record(rel, number, line, record), line, end))
    columns, seen = [], set()
    for flat, _line, _end in flat_rows:
        for key in flat:
            if key not in seen:
                seen.add(key)
                columns.append(key)
    first = columns[0]
    head_norm = _head(first)
    id_header = head_norm in _ID_HEADS
    rownum = head_norm in _ROWNUM_HEADS
    blocks = []
    for number, (flat, line, end) in enumerate(flat_rows, 1):
        field_keys = [key for key in columns if key in flat]
        fields, raw_values = [], []
        for key in field_keys:
            _utf8(rel, key, "JSON record {} field name".format(number))
            raw = _display_value(rel, number, line, key, flat[key])
            raw_values.append(raw)
            name = _escape(secrets.redact(key))
            fields.append([name, _escape(secrets.redact(raw))])
        key_index = field_keys.index(first) if id_header and first in field_keys else None
        ident, block_key = None, key_index
        if id_header and key_index is not None:
            if flat[first] is not None:
                ident = _id_value(secrets.redact(raw_values[key_index]))
        elif not id_header and raw_values:
            ident, block_key = _leading_ident(raw_values[0])
        blocks.append(_block(fields, ident, block_key, rownum, line, end))
    return blocks


def _json_table(rel, text, alias):
    body = text[1:] if text.startswith("\ufeff") else text
    if not body.strip():
        raise OrdexaError("I02", rel, "JSON source is empty; add an array of objects")
    decoder = json.JSONDecoder(object_pairs_hook=_pairs, parse_constant=_bad_constant)
    try:
        rows = _json_rows(rel, body, decoder)
        blocks = _json_blocks(rel, rows)
        return _headings(), intake.assign_ids(alias, blocks)
    except _DuplicateKey as exc:
        raise OrdexaError("I02", rel, "invalid JSON: duplicate object key '{}'".format(secrets.redact(exc.key)))
    except json.JSONDecodeError as exc:
        raise OrdexaError("I02", rel, "invalid JSON at line {}, column {}: {}".format(
            exc.lineno, exc.colno, exc.msg))
    except ValueError as exc:
        raise OrdexaError("I02", rel, "invalid JSON: {}".format(exc))
