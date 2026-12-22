# P3-1 detailed design: CSV / TSV and JSON table importers (v1)

- Base: `ordexa-p3-importers` from `aead313` (P2d-alt). P3 starts with P3-1 (CSV + JSON tables);
  OpenAPI and test-specification importers stay for P3-2.
- Delivered: `ordexa/importers.py`, `intake.py` dispatch and record text reader, `verify.py` units
  reader, `help/intake.md`, `tools/check_budgets.py`, `tests/test_p3_importers.py`.

## 0. Scope

One source file is one table; every data row or record is one citable block, like a Markdown
table row. The file on disk is never modified; `intake add <path> --kind prd|spec [--as alias]`
only registers it in `.ordexa/sources/<alias>.json`.

**Supported extensions** (case-insensitive, selected by extension; no content sniffing):

| Extension | Importer | Result |
|---|---|---|
| `.md`, `.markdown` | Markdown splitter (unchanged) | paragraphs, list items, table rows, code blocks |
| `.csv` | CSV table | one block per data row |
| `.tsv` | TSV table (tab delimiter, RFC 4180 quoting) | one block per data row |
| `.json` | JSON table | one block per object record |

Any other extension (including no extension), and `.yaml`/`.yml`, fails with I02:
`unsupported source format '<ext>'; supported: .md, .markdown, .csv, .tsv, .json`.
UTF-8 decoding is checked in `intake.register` as before; a non-UTF-8 file fails I02
`source is not UTF-8 text`. Markdown parsing, anchoring, IDs and errors are untouched; only
extension dispatch is new.

Out of scope for P3-1: OpenAPI / YAML (including a YAML parser), test specifications, Excel /
multi-sheet workbooks, multiple tables in one file, streaming parsers, and non-table JSON.

## 1. Input rules

### 1.1 CSV / TSV (RFC 4180)

- A leading UTF-8 BOM is ignored. CRLF and LF line endings are accepted.
- The first record is the header, stripped of surrounding whitespace. Names must be non-empty
  and unique after stripping; otherwise I02 names the column or the duplicate and both column
  numbers.
- At least one data row is required. An empty/whitespace-only file, an empty header row, or a
  header with no data rows is I02 with an actionable message.
- Quoting follows RFC 4180 via the standard library `csv.reader(..., strict=True)`:
  commas/delimiters, `""` escaped quotes, quoted fields containing delimiters and embedded line
  breaks. Malformed quoting is I02 with the physical line number. A backslash is an ordinary
  character, not an escape.
- Every non-blank row must have exactly as many fields as the header; otherwise I02 reports the
  row's starting line and both counts. Blank physical lines (`[]`) are skipped and are not data.
  Whitespace-only lines with the header's field count are data rows.
- Data cells keep their text (leading/trailing spaces are not stripped). Line numbers are
  physical: `line` is the row's first line and `end` its last line (`csv.reader.line_num`
  tracks consumed physical lines, including embedded newlines and skipped blank lines).
- Header names are escaped/redacted once for display; values likewise. Duplicate detection is on
  the unredacted stripped names.

### 1.2 JSON tables

- A leading BOM is ignored; otherwise input must be strict JSON (no comments, no trailing
  commas). `NaN`, `Infinity`, `-Infinity` and non-finite floats (`1e999`) are rejected. Duplicate
  object keys anywhere are rejected (`object_pairs_hook`); Python's last-key-wins silent drop
  never happens. Strings with unpaired UTF-16 surrogates are rejected (they cannot be written
  as UTF-8 in the registry).
- Top-level shape, in order:
  1. **Array of objects**: every element must be a JSON object; an empty array is I02
     `JSON table has no records`; non-object elements name the record number, line and type.
  2. **Wrapper object**: a top-level object is accepted when exactly one of its fields holds a
     **non-empty** list whose elements are all objects. That field is the table; other top-level
     keys (including empty arrays such as `warnings: []` and non-object arrays) are metadata and
     are ignored (documented, not rows). Two or more non-empty object arrays give
     `ambiguous JSON wrapper ...`. If no non-empty object array exists: one non-object list
     gives a field/line/element-type error; one empty list gives `JSON field '...' has no
     records`; several empty lists give an ambiguous-wrapper error; otherwise
     `unsupported JSON top level ... found keys: ...`.
  3. Any other top-level value is I02 `JSON table must be an array of objects ...; found ...`.
  4. Trailing data after the value is I02 `invalid JSON at line ..., column ...: Extra data`.
- Records must be non-empty objects; keys must be non-empty strings. Every value must be a
  scalar: string, number, `true`, `false`, `null`. Arrays and nested objects fail I02 naming
  the record, line, field and nested type (`an array` / `an object`).
- Columns are the union of keys in **first-appearance order across records**. A record renders
  only its own present keys, in that column order; a missing key is omitted, not filled with an
  empty cell. An empty string renders as `field:`; `null` renders as the literal `null`.
- JSON scalar display: strings as-is; numbers via `json.dumps(..., allow_nan=False)` (`3`,
  `1.5`); booleans `true`/`false`; `null` as `null`.
- Line numbers: a positional scanner built on `json.JSONDecoder.raw_decode` records each
  top-level array element's start/end offset (and wrapper array elements); `line`/`end` are the
  physical line span of that record, including multiline records. JSON syntax errors use the
  decoder's line/column.

## 2. Block model

Each row/record becomes one block with the existing Markdown block shape plus record metadata:

```json
{
  "kind": "row",
  "heading": "<hash8('table')>",
  "trail": ["table"],
  "title": "table",
  "line": 2, "end": 3,
  "text": "编号: SLA-01 | 分类: 打印机 | 响应时限: 4小时",
  "fields": [["编号", "SLA-01"], ["分类", "打印机"], ["响应时限", "4小时"]],
  "keycol": 0,
  "ident": "SLA-01"
}
```

- **Synthetic heading**: every imported file has one heading `table` (trail `["table"]`,
  title `table`, line 1), hash `intake.hash8("table")`. Its text is fixed, so moving or renaming
  the file (`intake add new.csv --as old`) keeps all row IDs, and a heading exclusion
  (`{"kind":"exclusion","heading":"sla#<hash>","reason":"..."}`) covers the whole table. The
  heading hash is not derived from the filename to preserve that property.
- **Text**: `field: value` pairs joined by ` | `, in column order, for every field of the row
  (CSV: every column, including empty cells as `field:`). No value is truncated or abbreviated.
  Display escaping keeps one record on one line and makes the separator unambiguous:
  `\` → `\\`, `|` → `\|`, newline → `\n`, CR → `\r`, tab → `\t`, other control chars →
  `\xNN`. The raw source remains the authority; unescaping is exact for these escapes.
- **Redaction**: `secrets.redact` is applied to every header/key and scalar value before
  escaping; block text, fields and `ident` never hold a secret-shaped match (P2c-2b rule). A
  redacted value can collapse column labels; duplicates are checked before redaction.
- **`fields`** is stored so `intake.texts` and `verify._units` do not have to re-parse escaped
  text. `verify._units` splits a record into its cells `field: value`, so a requirement
  statement can cite a whole cell (`响应时限: 4小时`) and receives the normal D-02 marks when it
  quotes only part of a cell or spans cells.
- **`keycol`** is the index (within that record's `fields`) of the designated key/ID column, if
  any. **`ident`** is its source ID (or a content-leading source ID). **`rownum`** is set true
  when the first header matches the existing row-number header set (for compatibility with the
  Markdown `rownum` metadata); record comparison itself uses `keycol`/`fields`.
- **Block ID** is unchanged: `<alias>#<heading hash>@<content hash>` (8 hex each), computed by
  the shared `intake.assign_ids`. Identical duplicate rows under the table heading get the
  existing `-<i>of<n>.<section>` suffix, with the same caveat that any change under the heading
  renames all copies. `intake add` prints the same summary text; `intake blocks` shows
  `[alias#<hash>] table (line 1)` then each row as `alias:path:line  preview` (multiline rows
  keep their accurate start line in this listing; `SCOPE.md`/review packages show `line-end`).

## 3. Re-registration, stable IDs and anchoring

Unchanged rows have identical text → identical content hash → same block ID; `since` is carried
from the old block. Changed/added rows get new IDs; removed rows move to `changed`. The summary
reports `new`, `changed` (`anchored`, `moved`, `without anchor`) exactly as for Markdown, and
the registry's `changed` records carry `successor`, `how`, `closest`/`ratio`, `at` as usual.

Records reuse `intake._anchor` through a record reader in `intake.texts`:

- `pass1` = NFKC, whitespace-stripped full block text (includes key column and keyword field).
- `pass2` = the same over the cells after removing the `keycol` cell (the ID/key column is
  left out of the compared text, like a Markdown row's ID cell).
- `hashed` = `pass2` with cells whose whole value is a keyword (`MUST`, `SHOULD`, `COULD`,
  `WONT`, `OPEN`, `NON_GOAL`, ... via the existing `_cell_keyword`) removed. A keyword-only
  change keeps the design-source hash and reads as a priority/edited-by-ID change.
- The comparison does not interpret Markdown markup in record values: `*`, `_`, `~~` and links
  in CSV/JSON cells are literal characters (only NFKC and whitespace folding apply).

**Source-ID column selection** (predictable, first column only):

1. Normalise the first header: lower case, remove spaces, `_` and `-`. If it is one of
   `id`, `编号`, `ticket_no`/`ticketno`, `ticketid`, `code`, `编码`, `key`, `标识`, `no`/`no.`,
   `#`, `nr`/`nr.`, `nº`, `№`, `n°`, `序号`, `行号`, `序`, `sn`, `s/n`, `row`, `sl.no.`, that
   column is the key column (`keycol`). Its cell, trimmed, is the source ID (`ident`) when
   non-empty, at most 64 chars, and contains no whitespace, `|`, `:` or `：`. Numeric values
   (`1`, `2`, ...) are accepted as IDs; their renumbering prefix is empty.
2. Without such a header, a first cell that is exactly an existing source-ID token
   (`CELL_ID`, not a look-alike such as `P0`/`Q3`/`V2`/`H5`) becomes the ID and that first
   field is used as `keycol` (same as a Markdown table row).
3. Otherwise, a first field whose value starts with the existing item label reader's source ID
   (`R4：...`, `MUST R4：...`, `[R4] ...`, etc., via `intake.item_id`) becomes the ID; the
   content field is not excluded from comparison.
4. Otherwise the row has no ID; it anchors only by identical text.

Rule 2 from P2b-2 then anchors an edited row with the same unique ID (`how: "id <ID>"`). The
existing prefix/neighbour rule still applies: if rows of the same letter prefix gain or lose
IDs in the same registration, rule 2 is off unless the row's neighbours map one-to-one (then
the change reads `edited or deleted (in this save the IDs of <prefix> were ...)` rather than a
silent pairing). Duplicate IDs in either version are not anchored by rule 2; they fall to
rule 3 suggestions. Numeric IDs share the empty prefix, so a save that adds/deletes numeric
rows also falls back to the neighbour check. These limits are intentional reuse of the
Markdown source-ID semantics rather than a new record-only reconciler.

## 4. Errors and edge cases (all I02; nothing is written on failure)

| Case | Behaviour |
|---|---|
| Unsupported extension / no extension | I02 `unsupported source format ...; supported: .md, .markdown, .csv, .tsv, .json` |
| Non-UTF-8 file | I02 `source is not UTF-8 text` (existing register check) |
| Empty / whitespace CSV or TSV | I02 `... source is empty; add a header row and at least one data row` |
| Header only (no data rows) | I02 `... source has a header row but no data rows` |
| Empty header row | I02 `... header row is empty (line 1)` |
| Empty header cell | I02 `... column N has an empty header name; give every column a name` |
| Duplicate header name | I02 `... header has duplicate column name 'x' (columns a and b)` |
| Row field count differs | I02 `... row at line N has k field(s); the header has m; quote fields ...` |
| Malformed quote/unclosed quote | I02 `... is malformed at line N: ...; check quotes ...` |
| Empty JSON file/whitespace | I02 `JSON source is empty; add an array of objects` |
| Invalid JSON / trailing data | I02 `invalid JSON at line L, column C: ...` |
| Duplicate JSON key (any depth) | I02 `invalid JSON: duplicate object key 'k'` |
| NaN/Infinity/non-finite number | I02 `invalid JSON: ...` / `... is not a finite number` |
| Unpaired surrogate | I02 `... contains an unpaired Unicode surrogate` |
| Empty array / empty wrapper array | I02 `JSON table has no records` / `JSON field 'items' has no records` |
| Top-level not array/object or no wrapper array | I02 `JSON table must be ...` / `unsupported JSON top level ...` |
| Two wrapper array-of-objects fields | I02 `ambiguous JSON wrapper: fields ...` |
| Wrapper list has non-object element | I02 `JSON field 'items' is not an array of objects: ...` |
| Record not object / empty object / empty key | I02 naming record number, line and type/field |
| Nested array/object value | I02 naming record, line, field and nested type; scalar values only |
| Bad file modifying an existing alias | Old `.ordexa/sources/<alias>.json` is left byte-for-byte unchanged |

The registry write happens only after parsing, redaction and anchoring succeed; all errors are
raised before `paths.write_text`.

## 5. Coverage, exclusions and downstream compatibility

- Every row is a normal current block with an ID; `verify.coverage` / E05 treat imported rows
  exactly like any block. Each row must be cited by a requirement, reference, OPEN or conflict
  (`"blocks"`) or excluded:
  - `{"kind":"exclusion","block":"<row block ID>","reason":"..."}` excludes one row;
  - `{"kind":"exclusion","heading":"<alias>#<table heading hash>","reason":"..."}` excludes
    the whole table (heading ID shown by `ordexa intake blocks`).
- `intake blocks --uncovered` lists rows neither cited nor excluded; `SCOPE.md` counts rows in
  the existing coverage line and lists exclusions with the synthetic heading title `table`.
- `verify.marks` sees `fields` cells via `verify._units`; `plan.py`/review packages print the
  full block text and `line`/`end`; `omissions.py` scans the row text; `intake.preview` (used by
  `intake blocks`/messages) keeps its existing 100-char display limit while the stored block
  text and fields are complete.
- E14 source drift uses the file's sha256 as before; editing a source file without re-running
  `intake add` still makes views stale.

## 6. Limitations (documented in `help/intake.md`)

- **No Excel / multi-sheet**, no multiple tables per CSV/JSON file, no delimiter sniffing, no
  CSV comment lines; blank CSV lines are skipped, whitespace-only lines are data.
- **No OpenAPI/YAML or test-specification importers** (P3-2); `.yaml`/`.yml` fails with I02.
- **JSON nested values are rejected**, not flattened; JSON wrapper metadata keys are ignored
  (not rows); a wrapper needs exactly one array-of-objects field. JSON object key order is
  first appearance across records; reordering keys changes column order and therefore row text
  (and row IDs) when the newly first-seen order differs.
- **Header edits edit rows**: field names are part of every row's text, so renaming/adding a
  column changes row text and makes citations stale; JSON missing keys are omitted rather
  than rendered as empty cells.
- **ID column is the first column only**; headers are matched by the fixed normalized list
  above (not arbitrary `*_id` suffixes). Empty/whitespace/colon/pipe values and values >64
  chars are not IDs. Duplicate IDs do not anchor by rule 2. Content-leading IDs are read only
  from the first field. Numeric IDs use the empty prefix; adding/deleting rows with numeric or
  same-prefix IDs triggers the existing neighbour rule; switching a row's ID alone changes its
  block ID and reads as an exact/edited change according to the existing text rules.
- **Display escaping** means block text shows `\\`, `\|`, `\n`, `\r`, `\t`, `\xNN` rather
  than raw control characters; unescape against the documented mapping. Redaction can make
  two different secret-shaped headers/values render identically.
- **Heading is fixed `table`**; there is no per-file/per-table title or sub-headings generated
  from the filename or JSON wrapper key. Identical duplicate rows inherit the Markdown copy
  suffix behavior (any change under the heading renames all copies).
- **CSV line numbers are physical** (start/end); JSON line numbers come from the positional
  decoder and are accurate for top-level array/wrapper records; errors use decoder line/column.
  JSON numbers are displayed canonically (`1e+20`, `1.5`, `3`); no type conversion or value
  normalization beyond JSON decoding/escaping is promised. Large files are read whole.
- Markdown behavior is unchanged, including its existing limits and `.md`/`.markdown` only
  extension choice; existing registered Markdown files remain unchanged.

## 7. Implementation and tests

- `ordexa/importers.py`: `detect(rel)`, `parse(rel, text, alias, fmt=None)`; CSV/TSV reader;
  strict positional JSON scanner; display escaping/redaction; field/keyword sanitization.
- `ordexa/intake.py`: format dispatch in `register`; shared `assign_ids` factored out of
  `parse`; `cell`, `_rnorm`, `_record_texts` record reader in `texts`; `ident_prefix` makes
  the existing rule-2 prefix logic safe for numeric IDs; `self-cli` command surface unchanged.
- `ordexa/verify.py`: `_units` returns record cells from `fields`; the numeric-ID ids-changed
  message falls back to the full ID when there is no letter prefix.
- `tests/test_p3_importers.py`: pure CSV/TSV/JSON parsing, escaping/redaction, error paths,
  ID/anchor units (CSV, JSON, numeric `No.`, content-leading IDs), real CLI flows (intake →
  blocks → ledger → verify/E05 coverage → scope/plan; CSV re-registration edit/add/delete;
  Markdown regression; bad files leave registry untouched; registry redaction).

## 8. Budget (P3 start)

`tools/check_budgets.py` now uses the P3 start cumulative cap:

| Limit | Before (P2) | Now (P3 start) | Basis |
|---|---|---|---|
| `report_loc` (reported above) | 13,000 | **14,500** | 200-line tolerance per PLAN §9.1 unchanged |
| `core_loc` (fails above) | 13,200 | **14,700** | `report_loc + 200` |

Measured after P3-1: core non-blank lines **12,439** (from 12,039 at the base commit; +400:
`ordexa/importers.py` 363, `ordexa/intake.py` +35, `ordexa/verify.py` +2) — within the
14,500 cap with 2,061 lines left for the rest of P3 (OpenAPI / test-spec importers, adapters,
build/smoke/P95, performance). The tolerance behavior and failure message format are
unchanged; the docstring in `tools/check_budgets.py` names this design. The stale
`tests/test_p2a1b.py` cap check was updated to read `LIMITS` dynamically because it still
asserted the older P2 11,000/11,200 pair.

## 9. Verification commands (P3-1)

- `ORDEXA_TEST_PYTHON=/tmp/ordexa-venv82/bin/python /tmp/ordexa-venv82/bin/python -m pytest -q tests/test_p3_importers.py`
- Existing intake/Markdown regression set: `tests/test_p1b1.py`, `tests/test_p2b2.py`,
  `tests/test_p2b2b.py`, `tests/test_p2b2c.py`, `tests/test_p2b2_flows.py`, `tests/test_flow.py`
  (plus the budget test in `tests/test_p2a1b.py`).
- `python3 tools/check_budgets.py`, `python3 tools/build_rules.py --check`,
  `python3 tools/build_omissions.py --check`.
