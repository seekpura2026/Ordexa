# P3 detailed design: CSV / TSV, JSON table, OpenAPI 3.x, XLSX, XLS, ODS, HTML tables and Gherkin importers (v1)

- Base: `ordexa-p3-importers` from `aead313` (P2d-alt). P3-1 delivered CSV / TSV and JSON tables;
  P3-2 delivered the OpenAPI 3.x importer for YAML and JSON (§10); P3-importers2 delivered nested JSON
  flattening (§11) and a zero-dependency basic XLSX importer (§12); P3-final1 delivered Gherkin
  `.feature` test-spec importer (§13) and YAML anchors/aliases, merge keys, core tags and multiple
  documents (§10.2, §10.8). P3-tables delivered the zero-dependency ODS importer (§14) and HTML
  multi-table importer (§15) plus the shared sheet/table header-data builder in `importers.py`.
  P3-xls delivered the legacy `.xls` importer (OLE2/CFB + BIFF8, §16), completing the old-format
  spreadsheet task.
- Delivered: `ordexa/importers.py`, `ordexa/openapi.py`, `ordexa/xlsx.py`, `ordexa/xls.py`, `ordexa/ods.py`,
  `ordexa/html_tables.py`, `ordexa/gherkin.py`, `intake.py` dispatch, record/OpenAPI text readers and
  identity anchoring, `verify.py` units reader, `help/intake.md`, `tools/check_budgets.py`,
  `tests/test_p3_importers.py`, `tests/test_p3_openapi.py`, `tests/test_p3_xlsx.py`,
  `tests/test_p3_xls.py`, `tests/test_p3_ods.py`, `tests/test_p3_html.py`, `tests/test_p3_gherkin.py`,
  `tests/test_p3_yaml_features.py`, the copied benchmark fixture `tests/fixtures/notification-openapi.yaml`
  and the `.xls` fixtures in `tests/fixtures/xls/` (with README and generator).

## 0. Scope

One source file is one table; every data row or record is one citable block, like a Markdown
table row. The file on disk is never modified; `intake add <path> --kind prd|spec [--as alias]`
only registers it in `.ordexa/sources/<alias>.json`.

**Supported extensions** (case-insensitive, selected by extension; `.json` also by top-level shape, §10.1):

| Extension | Importer | Result |
|---|---|---|
| `.md`, `.markdown` | Markdown splitter (unchanged) | paragraphs, list items, table rows, code blocks |
| `.csv` | CSV table | one block per data row |
| `.tsv` | TSV table (tab delimiter, RFC 4180 quoting) | one block per data row |
| `.json` | JSON table, or OpenAPI 3.x object (§10.1) | one block per record, or per operation/schema |
| `.yaml`, `.yml` | OpenAPI 3.x (YAML subset, §10) | one block per operation and component schema |
| `.xlsx` | Basic XLSX workbook (ZIP/XML, stdlib only, §12) | one block per data row of each worksheet, under a per-sheet heading |
| `.xls` | Legacy Excel 97–2003 workbook (OLE2/CFB + BIFF8, stdlib only, §16); HTML tables saved as `.xls` fall back to §15 | one block per data row of each non-empty worksheet, under a per-sheet heading |
| `.ods` | Basic ODS spreadsheet (ZIP/XML, stdlib only, §14) | one block per data row of each sheet (hidden sheets included), under a per-sheet heading |
| `.html`, `.htm` | HTML tables (HTMLParser, stdlib only, §15) | one block per data row of each top-level table, under a caption/table heading |
| `.feature` | Gherkin test specification (§13) | one block per Scenario / Scenario Outline under a per-Feature heading |

Any other extension (including no extension, `.xlsm`) fails with I02:
`unsupported source format '<ext>'; supported: .md, .markdown, .csv, .tsv, .json, .yaml, .yml, .xlsx, .xls, .ods, .html, .htm, .feature`.
UTF-8 decoding is checked in `intake.register` as before; a non-UTF-8 file fails I02
`source is not UTF-8 text`. Markdown parsing, anchoring, IDs and errors are untouched; only
extension dispatch is new.

Out of scope (OpenAPI / YAML was delivered by P3-2 in §10 and extended in §10.8; nested JSON and
basic XLSX by §11/§12; Gherkin by §13; ODS and HTML tables by §14/§15; legacy BIFF8 `.xls` by §16):
XML Spreadsheet 2003 (`.xls` XML), macro `.xlsm`, BIFF5/7 and encrypted `.xls`, styles/dates/formula
evaluation, streaming parsers and non-table JSON; multiple tables remain unsupported in one CSV/JSON file.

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
- Records must be non-empty objects; keys must be non-empty strings. Nested objects flatten to
  dotted field names in source key order (`{"user": {"name": "A", "age": 3}}` → `user.name`,
  `user.age`); arrays are not split into rows/columns but render as compact JSON, empty objects and
  arrays remain leaves `{}`/`[]`, and collisions (`{"a.b": 1, "a": {"b": 2}}`) or nesting deeper
  than 32 objects fail I02 naming record, line and field (§11). Scalars follow the rules below.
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

- **Synthetic heading**: every CSV/TSV/JSON imported file has one heading `table` (trail `["table"]`,
  title `table`, line 1), hash `intake.hash8("table")`. An XLSX workbook has one heading per
  worksheet (title/trail = the redacted escaped sheet name, hash `intake.hash8("xlsx\n" + sheet name)`),
  so every sheet is an independent table (§12). Its text is fixed, so moving or renaming the file
  (`intake add new.csv --as old`) keeps all row IDs, and a heading exclusion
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
| Dotted-field collision after flattening | I02 naming record, line and conflicting field |
| Nested object deeper than 32 levels | I02 naming record, line and field |
| Empty nested object key | I02 naming record, line and field |
| `.xlsx` bad ZIP/XML/DOCTYPE/encryption/path traversal/limits | I02 with an actionable reason; registry untouched (§12.4) |
| `.xlsx` empty workbook/sheet, empty/duplicate header, header-only, extra column | I02 naming sheet/column/row (§12.4) |
| `.ods` bad ZIP/XML/DOCTYPE/encryption/path traversal/limits, empty/duplicate sheet, empty/duplicate header, header-only, extra column, bad repeats | I02 naming sheet/row/column and actionable reason (§14.4) |
| `.html`/`.htm` no/empty/nested table, empty/duplicate header, header-only, extra column, invalid/huge span, size/limits | I02 naming table/line/column/span (§15.3) |
| `.xls` bad CFB/BIFF/chains/encryption/Book-BIFF5/7/XML Spreadsheet/limits, empty/duplicate sheet, header/value/extra-column errors, SST/formula errors | I02 naming the sheet/record/offset and actionable reason (§16.5) |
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

- **XLSX is basic** (§12): no styles, date conversion, formula evaluation or shared-formula expansion;
  cached cell values only, numbers stay raw text, external links are ignored, and `.xlsm` is
  unsupported. **XLS is basic** (§16): BIFF8 (Excel 97–2003) only, no styles/date formatting, formula
  evaluation or VBA/macro execution; cached formula results only; hidden worksheets are imported and
  empty worksheets are skipped; HTML tables saved as `.xls` use the HTML importer; XML Spreadsheet 2003,
  `.xlsm`, BIFF5/7 and encrypted `.xls` are I02 unsupported. **ODS is basic** (§14): hidden sheets are included, repeated rows/cells and covered
  cells keep grid positions, typed values and formula caches stay raw text, no styles/date conversion/
  formula evaluation; `.ods` is read as bytes and limited like XLSX. **HTML tables are basic** (§15):
  all top-level tables are imported, captions name headings, entities decode, `colspan`/`rowspan`
  expand to empty spanned cells, nested tables fail I02, no CSS/layout engine. No multiple tables per
  CSV/JSON file, no delimiter sniffing, no CSV comment lines; blank CSV lines are skipped,
  whitespace-only lines are data.
- **Gherkin is a minimal English-keyword subset** (§13): one block per Scenario/Outline, no
  execution/expansion of Outline placeholders or Examples rows, Background steps are not copied into
  scenario blocks, free-form Feature/Rule descriptions are ignored, and only English keywords are
  recognized. Test specifications may still use Markdown, CSV, TSV or JSON. P3-2 OpenAPI and YAML
  limits are in §10.6/§10.8; `.yaml`/`.yml` is never a table source; anchors/aliases, merge keys,
  core tags and multiple documents are supported; explicit keys, `- -`, directives, inline `---`
  and multi-line scalars still fail I02.
- **JSON nested objects flatten to dotted names** (§11); arrays stay compact JSON strings, dotted
  collisions and >32 nesting fail I02, and a nested key containing `.` is ambiguous. JSON wrapper
  metadata keys are ignored (not rows); a wrapper needs exactly one array-of-objects field. JSON
  object key order is first appearance across records; reordering keys changes column order and
  therefore row text (and row IDs) when the newly first-seen order differs.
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
- **CSV/TSV/JSON heading is fixed `table`**; there is no per-file title or sub-headings generated
  from the filename or JSON wrapper key (XLSX/ODS/HTML use per-sheet/per-table headings, §12/§14/§15). Identical duplicate rows inherit the Markdown copy
  suffix behavior (any change under the heading renames all copies).
- **CSV line numbers are physical** (start/end); JSON line numbers come from the positional
  decoder and are accurate for top-level array/wrapper records; errors use decoder line/column.
  JSON numbers are displayed canonically (`1e+20`, `1.5`, `3`); no type conversion or value
  normalization beyond JSON decoding/escaping is promised. Large files are read whole.
- Markdown behavior is unchanged, including its existing limits and `.md`/`.markdown` only
  extension choice; existing registered Markdown files remain unchanged.

## 7. Implementation and tests

- `ordexa/importers.py`: `detect(rel)`, `parse(rel, text, alias, fmt=None)`; CSV/TSV reader;
  strict positional JSON scanner with nested-object flattening; basic XLSX and Gherkin dispatch;
  display escaping/redaction; field/keyword sanitization.
- `ordexa/xlsx.py`: standard-library ZIP/XML XLSX reader (limits, worksheets, shared strings, cell
  types, per-sheet headings); its validated ZIP/XML helpers accept a format label reused by ODS;
  `ordexa/util/paths.py` binary read; `intake.register` and `source_drift` hash XLSX/ODS bytes
  instead of UTF-8 text.
- `ordexa/ods.py`: standard-library ZIP/XML ODS reader (§14); `ordexa/html_tables.py`: standard-library
  HTMLParser multi-table reader (§15); `importers.table_heading`/`table_blocks` share sheet/table
  heading, header validation, field/identity building and I02 messages.
- `ordexa/gherkin.py`: Gherkin line parser (tags, Feature/Rule/Background/Scenario/Outline/Examples,
  steps, docstrings, tables), Feature headings, fields/text/ident blocks (§13).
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
14,500 cap with 2,061 lines left for the rest of P3. Measured after P3-2: core non-blank lines
**13,483** (+1,044: `ordexa/openapi.py` 1,016, `ordexa/intake.py` +21, `ordexa/importers.py` +7,
`ordexa/verify.py` unchanged) — then the P3 tasks (adapters, live, node) reached the 16,000 cap
without raising it. Measured after P3-importers2: **15,459** core non-blank lines (+380:
`ordexa/xlsx.py` 320, `ordexa/importers.py` +46, `ordexa/intake.py` +9, `ordexa/util/paths.py` +5),
within the P3 cap of 16,000 (fails above 16,200). Measured after P3-final1: **15,940** core
non-blank lines (+481: `ordexa/gherkin.py` 233, `ordexa/openapi.py` +229, `ordexa/verify.py` +11,
`ordexa/importers.py` +8), still ≤ 15,950 (the P3-final1 target, without raising the 16,000 cap).
Later P3 tasks reached 16,028 at the 16,500 cap (fails above 16,700; `docs/design/P3-adapters.md` §6/§8).
Measured after P3-tables: core non-blank lines **16,300** (+272: `ordexa/ods.py` 100,
`ordexa/html_tables.py` 120, `ordexa/importers.py` +50, `ordexa/xlsx.py` +2), within 16,500 and at the
16,300 target; the cap is unchanged. Measured after P3-xls: core non-blank lines **16,915** (+615:
`ordexa/xls.py` 612 for the full OLE2/CFB container + BIFF8 record/SST/cell parser, `ordexa/importers.py`
+3 for `.xls` dispatch/SUPPORTED; `ordexa/intake.py` unchanged line count with `.xls` added to the
byte-read/drift tuples). The legacy `.xls` task therefore raises the P3 core report cap to **18,000**
lines and the failure tolerance to **18,200** (same +200 tolerance), leaving 1,085 lines under the
report cap; the target was ≤ 17,500 (actual 16,915). The tolerance behavior and failure message format
are unchanged; the docstring in `tools/check_budgets.py` names this design. The stale
`tests/test_p2a1b.py` cap check was updated to read `LIMITS` dynamically because it still asserted the
older P2 11,000/11,200 pair.

## 9. Verification commands (P3-1 / P3-2)

- `ORDEXA_TEST_PYTHON=/tmp/ordexa-venv82/bin/python /tmp/ordexa-venv82/bin/python -m pytest -q tests/test_p3_importers.py tests/test_p3_openapi.py tests/test_p3_xlsx.py`
- P3-final1: `tests/test_p3_gherkin.py`, `tests/test_p3_yaml_features.py`,
  `tests/test_guards_observation.py` (O12).
- Existing intake/Markdown regression set: `tests/test_p1b1.py`, `tests/test_p2b2.py`,
  `tests/test_p2b2b.py`, `tests/test_p2b2c.py`, `tests/test_p2b2_flows.py`, `tests/test_flow.py`
  (plus the budget test in `tests/test_p2a1b.py`).
- P3-xls: `tests/test_p3_xls.py` plus regression `tests/test_p3_importers.py`,
  `tests/test_p3_xlsx.py`, `tests/test_p3_ods.py`, `tests/test_p3_html.py`, `tests/test_p3_openapi.py`.
- `python3 tools/check_budgets.py`, `python3 tools/build_rules.py --check`,
  `python3 tools/build_omissions.py --check`.

## 10. P3-2: OpenAPI 3.x importer (YAML / JSON)

### 10.1 Format detection and dispatch

- `.yaml` / `.yml` always use the OpenAPI 3.x importer (case-insensitive extension). A YAML subset
  document whose top level is not an OpenAPI 3.x mapping fails I02 with an actionable message
  (missing `openapi`, `info` or `paths`, invalid version, etc.); a `.yaml`/`.yml` file is never a
  table. A YAML file whose content is a JSON document (`{...}` or `[...]`) is accepted too: the
  positional JSON reader is tried first when the first non-space character is `{` or `[`, and the
  YAML subset parser handles the rest.
- `.json` keeps the P3-1 JSON table importer unless the strictly decoded top-level value is an
  object that has an `openapi` key, or has both `paths` and `info` keys. That is the deterministic
  detection rule:
  - top-level array -> JSON table (even if elements contain `openapi`);
  - top-level wrapper object (e.g. `{"items": [...]}`) without `openapi` and without both
    `paths` and `info` -> JSON table;
  - top-level object with `openapi` (even if malformed as OpenAPI) -> OpenAPI importer, so the
    error is the precise OpenAPI validation message;
  - top-level object with `paths` and `info` but no `openapi` -> OpenAPI importer -> I02 missing
    top-level `openapi`;
  - invalid JSON (syntax, duplicate key, NaN, trailing data) still reports the existing JSON table
    parser's `invalid JSON ...` I02 because it cannot be classified.
- No third-party library is used (no PyYAML): the YAML subset parser, positional JSON reader and
  OpenAPI model are standard library only.
- The source file is never modified; only `.ordexa/sources/<alias>.json` is written after parsing,
  redaction and anchoring succeed. Existing unsupported extensions report
  `unsupported source format ...; supported: .md, .markdown, .csv, .tsv, .json, .yaml, .yml`.

### 10.2 YAML subset parser

Supported syntax (block-oriented YAML, enough for OpenAPI 3.0/3.1):

- block mappings and nested mappings (`key: value`, `key:` + indented block, indentless sequences);
- block sequences (`- scalar`, `- key: value` compact mappings, nested sequences on following
  deeper-indented lines, scalar lists);
- plain scalars, single-quoted scalars (`''` escape), double-quoted scalars (`\n`, `\t`, `\"`,
  `\\`, `\uXXXX`, `\xNN`, etc.); YAML 1.2 booleans `true`/`false`, `null`/`~`, decimal integers
  and floats (finite only); other forms stay strings (`yes`/`no` included);
- single-line flow collections `[...]` and `{...}`, including nested flow collections and flow
  mappings with quoted keys (multi-line flow is rejected with an I02 naming the line);
- anchors `&name` and aliases `*name` on scalar/mapping/sequence values, block and flow collections
  (`key: &a value`, `key: &a` + indented block, `- &a ...`, `[...]`/`{...}`); `*name` deep-copies,
  duplicate anchors and unknown aliases fail I02 with line numbers; anchors scope to one document;
- merge keys `<<: *alias`, `<<: [*a, *b]` and mappings/mapping sequences (block or flow): explicit
  keys win, earlier aliases in the sequence win over later ones, duplicate explicit keys still fail
  I02, non-mapping merge values fail I02; merge expansion is a deep copy;
- core tags `!!str`/`!!int`/`!!float`/`!!bool`/`!!null`/`!!map`/`!!seq` with basic conversion and
  type validation (invalid type I02); unknown tags fail I02 as unsupported;
- comments `#` outside quotes (only at line start or after whitespace; `#` inside quoted strings
  and `a#b` stay in the scalar);
- block scalars `|`, `>` with `-`/`+` chomping and optional explicit indent digit; literal style
  keeps line breaks, folded style folds adjacent normal lines with a space, blank lines become
  newlines and more-indented lines keep their breaks; chomping matches clip/strip/keep;
- one optional `---` document start, repeated `---` document separators and optional `...`
  document end per document; `yaml_load_all` returns the list of documents and `yaml_load` returns
  one document (multiple documents fail I02 there); empty/comment-only input yields `[]`; an empty
  document (between markers or after a trailing `---`) fails I02; blank lines and trailing comments.

Explicitly unsupported and reported as I02 `unsupported YAML feature at line N: ...` (or
`invalid YAML at line N: ...` with a physical line number and actionable text):

| Feature / error | Behaviour |
|---|---|
| Duplicate key (any map, flow map too) | I02 `duplicate key 'k' (first at line M)` / flow wording |
| Indentation error / tab in indentation | I02 `unexpected indentation ...` / `tab character in indentation; use spaces` |
| Unclosed single/double quote, unclosed flow collection | I02 with line; quotes and flow must be on one line |
| Unknown anchor alias, duplicate anchor (same document), invalid alias syntax | I02 naming alias/anchor and lines (`unknown alias`, `duplicate anchor ... first at line M`) |
| Unknown tag (`!!foo`, `!custom`) or wrong tag target type | I02 unsupported unknown tag / actionable tag type error |
| Merge key `<<` with scalar/list item that is not a mapping, duplicate `<<` in one mapping | I02 naming merge key/line; non-mapping value error |
| Empty document (`---` followed by `---`/`...`/EOF), content after `...` without `---` | I02 empty YAML document / content after the document end marker |
| YAML directives (`%YAML`), explicit `?` keys, `- -` same-line nested sequence, inline `--- {...}` | I02 unsupported feature (`inline documents are not supported` for `--- {...}`) |
| Unquoted plain scalar containing `: ` or an invalid block scalar header | I02 actionable; quote the value or use `|`/`>` |
| Block scalar line indented less than its header/content | I02 with line |

Limitations: multi-line plain/quoted scalars, multi-line flow collections, complex/explicit keys
(`?`), `- -` same-line nested sequences, directives, inline `--- {...}`, YAML 1.1 boolean forms
(`yes`/`no`/`on`/`off` stay strings) and unknown tags are not supported; large files are read whole.
Anchors/aliases, merge keys, core tags and multiple documents are supported (§10.8).

### 10.3 Minimal OpenAPI validation

- Top level must be a mapping with:
  - `openapi`: a string matching `3.<n>` or `3.<n>.<n>` (OpenAPI 3.x). Missing, non-string or other
    versions (e.g. `2.0`, `4.0`) fail I02 with the expected form.
  - `info`: a mapping (presence only; title/version are not enforced beyond that).
  - `paths`: a mapping (path keys must be strings starting with `/`; `x-` extension keys are
    ignored). Path item must be a mapping; keys may be HTTP methods `get`, `put`, `post`, `delete`,
    `options`, `head`, `patch`, `trace` plus `$ref`, `summary`, `description`, `servers`,
    `parameters` and `x-*` extensions. Any other key (including uppercase `GET` or `connect`) is
    I02 naming the path, key, line and allowed methods.
- An operation value may be empty (`get:` / `get: {}` / `null` in JSON) or a mapping; other values
  are I02. `operationId`, when present, must be a string; duplicated operationIds are allowed and
  do not fail validation (they lose their identity role, §10.5). `parameters` and `responses` are
  validated as lists/mappings when present; parameter items and response values may be `$ref`
  mappings and are rendered as strings.
- `components` is optional; when present it must be a mapping; `components.schemas` must be a
  mapping of schema names to schema mappings (non-mapping schema values fail I02). Other
  component sections (`parameters`, `responses`, `securitySchemes`, etc.) are not turned into
  blocks in v1.
- `$ref` is preserved as text wherever it appears (`schema`, `requestBody`, parameter/response,
  schema properties, items, etc.); internal/external `$ref` values are not resolved. A path item
  with only `$ref` contributes no operation; if no operation exists under `paths` (empty `paths`,
  only `$ref` paths, only non-method keys), I02 `no operations found under 'paths' ...` is raised.
- Empty document / non-OpenAPI YAML (`a: 1`) fails I02 with missing `openapi` (or empty-document)
  guidance.

### 10.4 Block model

- One fixed synthetic heading per file: `heading` hash of `openapi`, `trail`/`title` `openapi`,
  line 1. Moving/renaming the file with `intake add new --as old` keeps IDs. Heading exclusion
  covers all blocks of the document.
- One block per **operation** (path x method), kind `operation`; one block per named schema under
  `components.schemas`, kind `schema`, in document order after the operations. `info`, `servers`
  (top-level) and `securitySchemes` are not separate blocks; effective `security` and `servers`
  are included in each operation block (operation value over path-item/document value), and
  `info`/other non-operation content is deliberately not duplicated into blocks.
- Every block has the existing shape plus `fields` in the P3-1 record style (one field per logical
  item), `text = " | ".join(cell(name, value))`, `ident` (stable identity, §10.5),
  `ident_kind` (`operation` or `schema`), and accurate physical `line`/`end` from the YAML parser
  or positional JSON reader. Values are display-escaped with the P3-1 escaping (`\\`, `\|`, `\n`,
  `\r`, `\t`, control `\xNN`) and `secrets.redact` is applied to labels, values, ident and paths
  before escaping; no secret-shaped match is stored. No value is truncated.
- Operation fields include, when present: `method` (uppercase), `path`, `operationId`, `summary`,
  `description`, `tags`, `deprecated`, effective `security`, effective `servers`, path-level
  `pathRef`/`pathSummary`/`pathDescription`, one `parameter` field per merged parameter (path-item
  plus operation parameters, operation wins by `name`+`in`) with name/in/required/schema (type,
  format, constraints) and description, `requestBody` (required, media type, schema/$ref,
  description and other fields), one `response <code>` field per response with description,
  headers, content media type/schema/$ref and other fields, `callbacks`, `externalDocs`, and any
  remaining/extension operation fields. JSON/YAML structures render as readable `{key: value}`
  and `[a, b]` text.
- Schema fields include `name` then each schema keyword in source order; `properties` is expanded
  to one `property <name>` field per property (type/format/enum/items/description/constraints),
  `required`/`enum` lists render all items, `items`/`additionalProperties`/`not`/`allOf`/`oneOf`/
  `anyOf`/`example` and constraints are rendered complete, and a `$ref` schema displays its `$ref`.
- `verify._units` already returns `fields` cells (`label: value`) for imported blocks, so a
  requirement statement quoting a whole field matches as-is and a partial field statement gets
  the existing `节选` (excerpt) observation rather than `改写`; no `verify.py` change was needed
  (covered in `tests/test_p3_openapi.py`).
- `intake blocks` lists the synthetic heading `[alias#hash] openapi (line 1)` and each operation/
  schema with `path:line` and a 100-char preview (stored text and fields are complete); `SCOPE.md`,
  review packages and `plan.py` use `line`/`end` ranges; E05 coverage, exclusions by block or
  heading and `omissions.py` treat these blocks like any other block.

### 10.5 Stable identity and re-registration

- **Operation identity**: `operationId` when it is a non-empty string unique among the document's
  operations; otherwise `METHOD path` (uppercase method + space + path, e.g. `GET /pets/{id}`).
  If an operationId is duplicated, each duplicate falls back to its `METHOD path`; the
  `operationId` field still displays in both blocks.
- **Schema identity**: the schema name under `components.schemas` (names are unique map keys).
- Each block stores `ident` (the identity, redacted) and `ident_kind` (`operation`/`schema`).
  `intake.texts` returns the normalized full block text for pass-1/2/hashed and the ident for
  rule-2 messages (`_openapi_texts`).
- On re-registration, `intake._anchor` calls `_identity` before rules 1-2: a gone block is carried
  to the single new block with the same `(ident_kind, ident)` when that key occurs exactly once in
  each version. That carries changed summaries/descriptions/parameters/responses/schema bodies
  and reports `how: "id <ident>"`, `successor: <new block ID>`, `at: <sha256>` exactly like an
  ID-anchored Markdown/CSV edit. Unchanged text keeps the same content hash/ID and `since`;
  added/removed operations/schemas are reported as `new`/`changed` with `anchored`/`lost` counts
  in the normal `intake add` summary. Identity matching does not use the letter-prefix rule, so
  deleting one operation/schema never blocks anchoring another.
- **Limits**: changing an operation's identity (adding/removing/altering a unique `operationId`,
  or changing `METHOD path` when there is no unique operationId) or renaming a schema changes
  the identity, so the old block becomes `deleted` and the new one is added (closest suggestion
  still applies); renaming a schema without changing its name's key is impossible by definition.
  Editor changes to the same identity anchor reliably; duplicate operationIds fall back to
  METHOD path. Restored deleted text is not re-anchored (existing P2 rule).

### 10.6 Errors, limits and edge cases

| Case | Behaviour |
|---|---|
| `.yaml`/`.yml` non-OpenAPI YAML (`a: 1`) | I02 missing top-level `openapi` (or `info`/`paths`) |
| Unsupported YAML feature / malformed YAML | I02 `unsupported YAML feature at line N ...` / `invalid YAML at line N ...` |
| `openapi` missing / not 3.x / non-string | I02 naming expected `3.x` form |
| Empty `paths` or no operations | I02 `no operations found under 'paths'; add at least one path with an HTTP method (...)` |
| Invalid path key or method, non-mapping path item/operation | I02 naming path, method/key, line and allowed methods |
| Non-mapping `components`/`schemas`/schema, non-string `operationId`, bad `parameters`/`responses` shapes | I02 actionable OpenAPI message |
| Invalid JSON in `.json` OpenAPI/table or duplicate JSON key | I02 `invalid JSON ...` (existing JSON rules; no partial write) |
| OpenAPI `.json` top-level with `openapi`/`paths`+`info` | OpenAPI importer; top-level array/wrapper remains JSON table |
| Bad file replacing an existing alias | Registry file left byte-for-byte unchanged |
| Secrets in source | Redacted before block fields/text/ident; registry never holds secret matches |
| `info`/`servers`/`components` other than schemas | Not blocks in v1; effective security/servers appear in operations; `$ref` not resolved |
| Empty operation (`get:`, `get: {}`) | Valid operation block with `method`/`path` only (and any fields present) |
| YAML/JSON line numbers | YAML physical lines; JSON positional reader lines (start/end for nested operation/schema objects) |
| Multiple YAML documents | `yaml_load_all` returns all; `openapi.parse` requires every document to be a mapping, merges top-level keys in order, and fails I02 on duplicate top-level keys (naming both documents/lines), non-mapping documents, or empty documents; anchors reset per document |
| Out of scope | Non-Gherkin test-spec formats beyond Markdown/CSV/TSV/JSON, streaming/large-file optimization, external `$ref` resolution |

### 10.7 Implementation and tests

- `ordexa/openapi.py`: standard-library YAML subset parser (`yaml_load`), positional JSON reader
  (`json_is_openapi`, `_json_load`), OpenAPI validation/rendering (`_blocks`, `_operation_fields`,
  `_schema_fields`), field escaping/redaction and block construction.
- `ordexa/importers.py`: `.yaml`/`.yml` -> `openapi`; `.json` detection dispatch to OpenAPI when
  `json_is_openapi` is true, otherwise unchanged P3-1 JSON table; supported extension message.
- `ordexa/intake.py`: `_openapi_texts`, `_identity` identity carry in `_anchor`.
- `tests/test_p3_openapi.py`: YAML subset success/error cases with line numbers, copied reference
  fixture `tests/fixtures/notification-openapi.yaml` block model/lines/fields/redaction/units,
  custom OpenAPI features, validation/JSON detection errors, registration identity/edit/delete/
  add/bad-update tests, real CLI flows (YAML reference end-to-end with coverage/scope/O08 marks,
  JSON OpenAPI re-registration and table dispatch, heading exclusion, Markdown/CSV regression,
  bad files never writing registry). `tests/test_p3_importers.py` updated only for the new
  `.yaml` support expectations (detect and bad-file case). `tests/test_p3_yaml_features.py` covers
  anchors/aliases (deep copy, errors), merge single/list/flow/order/explicit override, core tags
  and type errors, multi-document loading/merge/errors, per-document anchor scope, retained
  unsupported features and OpenAPI integration.

### 10.8 P3-final1: YAML anchors, merge keys, core tags and multiple documents

- **Anchors/aliases**: `&name` prefixes any value (plain/quoted/block scalar, block mapping or
  sequence, compact/flow values); `&name` alone before an indented block anchors that block;
  `*name` resolves to a deep copy (mutating one alias copy never changes the anchor or another
  copy). Anchors and aliases work in block and flow collections. Duplicate anchor names in one
  document fail I02 naming both lines; unknown aliases fail I02 naming the line; anchors reset per
  document so an alias never crosses a `---` boundary. Anchor/tag prefixes may combine in either
  order (`&a !!str v` or `!!str &a v`).
- **Merge keys**: `<<: *alias`, `<<: [*a, *b]`, `<<: {inline: map}` and block mapping sequences all
  expand into the containing mapping. Explicit keys (before or after `<<`) always win over merged
  keys. In a sequence of mappings, earlier aliases take precedence over later ones (YAML merge
  semantics). Merged values are deep-copied. A `<<` value that is not a mapping or mapping sequence
  fails I02 naming the line; duplicate `<<` in one mapping fails I02; duplicate explicit keys in the
  final mapping still fail I02 as before. Flow mappings support `<<` too.
- **Core tags**: `!!str` (scalar to string: null→`null`, bool→`true`/`false`, number→decimal text),
  `!!int` (integer values or quoted integer strings), `!!float` (finite int/float/quoted numeric),
  `!!bool` (`true`/`false` case variants or quoted), `!!null` (`~`/`null` variants or quoted),
  `!!map` (mapping only) and `!!seq` (sequence only). Wrong target types fail I02 with the tag and
  found kind; unknown tags (`!!foo`, `!custom`) remain unsupported I02.
- **Multiple documents**: `yaml_load_all(rel, text)` returns the ordered list of document values
  (`[]` for empty/comment-only input); `yaml_load` keeps single-document behavior and fails I02 if
  more than one document is present. Document markers `---`/`...`; a `---` with no content after it
  (immediately followed by another marker or EOF) is an empty document and fails I02 with the line.
  `openapi.parse` with multiple YAML documents requires every document to be a mapping, merges
  top-level keys in document order, and fails I02 on duplicate top-level keys (naming the document
  and both lines), non-mapping documents (naming document and line), and empty documents. Single
  documents keep the existing behavior; JSON paths (`json_is_openapi`, JSON OpenAPI) are unchanged.
- **Still unsupported (I02)**: explicit `?` keys, `- -` same-line nested sequences, `%` directives,
  inline `--- {...}`, multi-line plain/quoted/flow scalars, unknown tags.

## 11. P3-importers2: nested JSON flattening

- Each JSON table record is flattened before columns are computed. A nested object recurses in
  source key order and prefixes keys with `.` (`{"user": {"name": "A", "age": 3}}` →
  `user.name` = `A`, `user.age` = `3`). Column order remains first appearance of flattened field
  names across records; a record renders its own present flattened fields in that order.
- Arrays are never split into rows or columns: they become one field whose raw display text is
  compact JSON (`json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)`),
  e.g. `["x","y"]` or `[{"a":1}]`. Empty objects and arrays are leaves displayed as `{}` and `[]`.
  `null`/booleans/numbers keep the existing scalar rules (`null`, `true`/`false`, `json.dumps`).
- All flattened field names and values go through `secrets.redact` then `_escape`; `secrets.find`
  finds nothing in block fields/text or the registry. Non-finite numbers anywhere (including inside
  arrays), non-string/unpaired surrogates and duplicate raw object keys anywhere still fail I02.
- A flattened name collision in one record (`{"a.b": 1, "a": {"b": 2}}`, either key order) fails
  I02 naming the record number, line and field. Empty keys at any depth fail I02. Nesting deeper
  than 32 nested non-empty objects (per field path) fails I02 naming record, line and field.
- Row identity is unchanged: the first flattened column can be an ID/row-number header, an exact
  first-value source ID or a leading `R4：...` label; `fields`/`verify._units`/`intake.texts` and
  E05 work on the flattened names (`user.name: A`). Keys containing literal dots are allowed but
  share the dotted namespace.

## 12. P3-importers2: basic XLSX importer (stdlib only)

### 12.1 Detection and inputs

- Extension `.xlsx` (case-insensitive) selects importer `"xlsx"`; `SUPPORTED` adds `.xlsx`.
  `.xls` (legacy binary), `.xlsm` (macros) and other extensions remain I02 unsupported format.
  `.md/.markdown/.csv/.tsv/.json/.yaml/.yml` behavior is unchanged.
- The file is read as bytes (never modified); the registry `sha256` is the SHA-256 of the bytes and
  `source_drift` hashes bytes for `.xlsx` so unchanged workbooks do not report E14. Parsing uses only
  `zipfile` and `xml.etree.ElementTree`.

### 12.2 Workbook and cell parsing

- `xl/workbook.xml` + `xl/_rels/workbook.xml.rels` give worksheets in workbook sheet order. Each
  worksheet part's rows are read in document order; Excel row numbers (`r`) are used for `line`/`end`
  (1-based, inferred sequentially when absent).
- `xl/sharedStrings.xml` supplies `t="s"` strings; rich runs (`<r><t>…</t></r>`) are concatenated and
  phonetic `<rPh>` runs are ignored. Cell types: `t="s"` shared string, `t="inlineStr"` inline string
  (`<is>`, including rich runs), `t="str"` cached formula string, `t="b"` boolean (`1`/`0` →
  `true`/`false`), `t="e"` error text (`#DIV/0!` etc. kept), numbers (no `t`, `t="n"`, `t="d"` and
  unknown) keep raw `<v>` text with no date, number-format or style conversion; formulas are not
  evaluated (cached `<v>` only); empty cells and cells without a cached `<v>` are `""`.
- Cell references (`A1`, `B3`) map column letters to positions (A=0 … XFD=16383) so sparse rows keep
  their columns; cells without a reference follow the previous column. Missing cells in a row are
  empty strings. Rows whose cells are all empty/whitespace-only are ignored (before the header and
  between data rows).
- The first non-empty row of each sheet is the header: names are trimmed; every column from `A` to
  the last header cell must have a non-empty unique trimmed name (otherwise I02 names the sheet,
  row, column letter/number and duplicate columns). Data cells are not trimmed. A non-blank cell
  beyond the header width fails I02 naming the sheet, row and column; a header with no data rows
  fails I02. An empty sheet or a workbook with no worksheets fails I02.

### 12.3 Blocks and identity

- Each worksheet becomes one independent synthetic heading (level 1, line 1): title/trail are the
  redacted escaped sheet name; heading hash is `intake.hash8("xlsx\n" + sheet name)`, so moving or
  renaming the file keeps IDs, sheet order is deterministic, and identical rows on different sheets
  get distinct IDs. `assign_ids` handles all sheets' blocks together.
- Each data row becomes a block `kind:"row"` with `fields` `[[header, escaped value], …]`, text
  `field: value | ...`, accurate Excel row `line`/`end`, and the existing CSV identity rules:
  first header in `_ID_HEADS` → `keycol: 0` and ID from the first value; row-number headers set
  `rownum: true`; otherwise `_leading_ident` reads a first-cell source ID or leading `R4：…` label.
- Headers, sheet names, values and `ident` are redacted with `secrets.redact` and display-escaped
  with `_escape`; no secret-shaped match is stored. `fields` powers `intake.texts`, `verify._units`,
  E05 coverage and heading/block exclusions like CSV/JSON rows.

### 12.4 Errors, security and limits

| Limit / case | Behaviour |
|---|---|
| Input file size | ≤ 32 MiB; larger fails I02 |
| Single ZIP entry | ≤ 16 MiB (declared and actual bytes read); larger fails I02 |
| Total uncompressed | ≤ 64 MiB; larger fails I02 |
| ZIP entries | ≤ 512; more fail I02 |
| Encrypted ZIP entry | `flag_bits` bit 0 set → I02 |
| Path traversal / absolute entry | `../` segment or leading `/`/`\`/drive letter in any entry name → I02 |
| Relationship target traversal | `..` segment or escape outside package → I02; missing part → I02 |
| DOCTYPE / ENTITY in any XML part read | Rejected by byte scan before `ElementTree` parsing → I02 |
| Bad ZIP / malformed XML / missing workbook or rels | I02 `not a valid XLSX workbook ...` / actionable part message |
| Empty workbook, empty sheet, header-only sheet, bad header, extra column | I02 naming sheet/row/column |
| External link parts / unrelated parts | Ignored (not read); external worksheet relationship is I02 |
| Source file | Never modified; any failure writes no registry file (existing alias untouched) |


## 13. P3-final1: Gherkin `.feature` test-spec importer

### 13.1 Detection and inputs

- Extension `.feature` (case-insensitive) selects importer `"testspec"`; `SUPPORTED` adds `.feature`.
  `intake.register` reads UTF-8 text (BOM ignored); a bad file fails I02 before any registry write,
  and an existing alias's registry file stays byte-for-byte unchanged. The source file is never
  modified. Other extensions remain I02 unsupported format.
- Minimal but real English-keyword Gherkin is parsed: `Feature:`, optional `Rule:`, `Background:`,
  `Scenario:`/`Example:`, `Scenario Outline:`/`Scenario Template:`, `Examples:`/`Scenarios:`, step
  keywords `Given`/`When`/`Then`/`And`/`But`/`*`, tag lines `@tag ...` (multiple tags/lines),
  docstrings delimited by `"""` or triple backticks, step argument tables `| ... |`. Blank lines and
  `#` comment lines are ignored (outside docstrings); free-form Feature/Rule description lines are
  ignored. Physical 1-based line numbers are preserved.

### 13.2 Blocks, headings and identity

- Each Feature with at least one Scenario contributes one synthetic heading: title/trail are the
  redacted Feature title, heading hash is `intake.hash8("testspec\n" + title)`, so moving/renaming
  the file under the same alias keeps all IDs (no path or line in the hash). Features with no
  Scenario are ignored; a document with no Scenario at all fails I02.
- Each Scenario / Scenario Outline becomes one block in document order under its Feature heading:
  `kind: "paragraph"`, `text` is the redacted original source slice from the tag line (if any)
  through the last content line of the scenario (steps, docstring, tables, Examples and its table),
  `line`/`end` are the physical start/end lines. `fields` are `[[title, ...], [tags, ...],
  [rule, ...], [steps, ...]]` (present items only), display-escaped with `_escape` after
  `secrets.redact`. `verify._units` cites field cells; `intake.texts` works; E05/coverage and
  exclusions treat the block like any imported block.
- A leading source ID in the Scenario name (e.g. `R4：…`, `R1 User…`, `SC-0001`) or a tag
  (`@R1`, `@T-9`) becomes `ident` with `ident_kind: "scenario"`, so `intake._anchor`/`_identity`
  anchors an edited scenario by ID (`how: "id <ident>"`) even when its steps change; moving or
  renaming the file under the same alias keeps exact IDs. Redaction applies to block text, fields,
  heading title and ident; no secret-shaped match is stored in the registry.
- Background steps are accepted and ignored (they are not copied into scenario blocks). Scenario
  Outline requires exactly one Examples block with a header row and at least one data row; Example
  rows must have the same column count as the header. Outline placeholders (`<x>`) are preserved
  as text, not expanded.

### 13.3 Errors (all I02 with physical line; registry untouched)

| Case | Behaviour |
|---|---|
| Empty file/whitespace | I02 `Gherkin source is empty; add a Feature with at least one Scenario` |
| No Feature / no Scenario in the document | I02 `no Feature found ...` / `no Scenario found ...` (line 1) |
| Step before Scenario (or before Feature), Scenario/Rule/Background before Feature | I02 naming the line and the ordering rule |
| Unclosed docstring / docstring or table not after a step / table before Scenario | I02 naming the opening or offending line |
| Scenario Outline without Examples, duplicate Examples, Examples outside an Outline | I02 naming the line/outline |
| Examples table missing header/data row or ragged row width | I02 naming the line and expected/actual column count |
| Malformed table row (`|` missing at either end), unexpected line in Scenario/Background | I02 naming the line |
| Dangling or misplaced tag line | I02 naming the tag line |

### 13.4 Limitations

- English keywords only; Outline placeholder expansion/Examples row generation is not performed;
  Background steps are not merged into scenario blocks; free-form descriptions are ignored.
- A feature may contain multiple Features; duplicate Feature titles get a numeric title suffix so
  headings/IDs stay distinct. Tables in steps are preserved in `text` only (not validated for
  column consistency); only Examples tables are validated.
- Tests: `tests/test_p3_gherkin.py` (pure parsing, tags/docstring/table/outline, ident and
  anchoring, redaction, bad-input I02 lines, detect/SUPPORTED), plus CLI smoke (intake add →
  blocks listing → verify/E05 → exclusion/scope → edit by ident → bad file leaves registry
  byte-for-byte unchanged).

## 14. P3-tables: basic ODS importer (stdlib only)

### 14.1 Detection and inputs

- Extension `.ods` (case-insensitive) selects importer `"ods"`; `SUPPORTED` adds `.ods`.
  `.xlsm` and other extensions remain I02 unsupported format (legacy BIFF8 `.xls` is the separate
  §16 importer). `.md/.markdown/.csv/.tsv/.json/.yaml/.yml/.xlsx/.html/.htm/.feature` behavior is unchanged.
- The file is read as bytes (never modified); the registry `sha256` is the SHA-256 of the bytes and
  `source_drift` hashes bytes for `.ods` so unchanged spreadsheets do not report E14. `parse`
  requires bytes; a non-bytes input fails I02. Errors are I02 and leave an existing alias's registry
  file byte-for-byte unchanged.
- Only `zipfile` and `xml.etree.ElementTree` are used. ODS reuses the XLSX validated archive/XML
  helpers with an `"ODS"` label: file ≤32 MiB, ≤512 ZIP entries, single entry declared/actual
  ≤16 MiB, total uncompressed ≤64 MiB, encrypted entries (`flag_bits` bit 0), path traversal or
  absolute entry paths and XML DOCTYPE/ENTITY declarations are rejected before parsing.

### 14.2 Spreadsheet and cell parsing

- `content.xml` is required (missing → I02) and must be valid XML with an `office:spreadsheet`
  element (otherwise I02). Its direct `table:table` children are processed in document order; a
  workbook with no tables fails I02. `table:name` is required, non-empty and unique (raw name;
  duplicates/empty names I02). Hidden sheets (`table:display="false"`) are included, not skipped.
- Rows are `table:table-row` children of the table or of `table:table-header-rows`,
  `table:table-row-group` / `table:table-rows` wrappers, in document order.
  `table:number-rows-repeated` defaults to 1 and must be an integer in 1..1,048,576 (else I02).
  A virtual 1-based row cursor includes skipped rows: rows whose cells are all empty/whitespace
  are ignored, and a huge repeated empty row (for example LibreOffice's trailing
  `number-rows-repeated="1048576"`) advances the cursor without materializing blocks. Repeated
  non-empty rows expand into consecutive rows with their virtual row numbers; a non-empty row
  beyond 1,048,576, more than 100,000 expanded rows, or more than 500,000 cells fails I02.
- Cells are `table:table-cell` and `table:covered-table-cell`; `table:number-columns-repeated`
  defaults to 1 and must be 1..1,048,576. A covered cell is empty but consumes its repeated
  columns. A repeated non-empty cell stores its value in each consecutive column (any non-empty
  column beyond 16,384 fails I02); repeated empty cells advance the column cursor without storage.
  Sparse missing cells and covered cells render as empty strings.
- Cell values follow `office:value-type` (no formula evaluation or styles):
  - `string`: `office:string-value` when present (covers cached formula strings), otherwise all
    `text:p`/`text:h` descendants of the cell joined by newline. Rich-text spans contribute their
    text (`itertext`); `office:annotation` and nested table text are ignored. A multi-paragraph
    cell therefore stores newlines (display-escaped as `\n`).
  - `float`, `percentage`, `currency`: `office:value` (or legacy `office:float-value`) raw text.
  - `boolean`: `office:boolean-value` `true`/`1` → `true`, `false`/`0` → `false` (else raw).
  - `date`, `time`: `office:date-value` / `office:time-value` raw text.
  - Other/missing types use `office:string-value` if present else paragraph text. Empty cells are
    `""`; no number/date normalization or formatting is applied.
- The first non-empty row of each sheet is the header: names are trimmed, and every column from
  `A` to the rightmost non-empty header cell must have a non-empty unique trimmed name (otherwise
  I02 naming sheet, row, column letter/number and duplicate columns). A non-blank data cell beyond
  the header width fails I02 naming sheet, row and column; missing cells are empty. A sheet with
  no non-empty rows or only a header fails I02.

### 14.3 Blocks and identity

- Each sheet becomes one synthetic heading (level 1, line 1): title/trail are the redacted escaped
  sheet name, hash is `intake.hash8("ods\n" + raw sheet name)`, so moving/renaming the file or
  reordering sheets keeps row IDs and identical rows on different sheets get distinct IDs.
- Each data row becomes a `kind:"row"` block via the shared `importers.table_blocks` builder:
  `fields` `[[header, escaped value], …]`, text `field: value | ...`, `line`/`end` equal to the
  virtual sheet row number, and the CSV/XLSX identity rules (first header `_ID_HEADS` →
  `keycol: 0` + first-value ID; `_ROWNUM_HEADS` → `rownum: true`; otherwise `_leading_ident` reads
  an exact first-cell source ID or leading `R4：…` label).
- Sheet names, headers, values and `ident` are redacted with `secrets.redact` and display-escaped
  with `importers._escape`; no secret-shaped match is stored. `fields` powers `intake.texts`,
  `verify._units`, E05 coverage and block/heading exclusions like CSV/XLSX rows.

### 14.4 Errors, security and limits (all I02; registry untouched)

| Limit / case | Behaviour |
|---|---|
| Input file size / ZIP entry / total / entries | >32 MiB / >16 MiB / >64 MiB / >512 → I02 actionable limit message |
| Encrypted entry, traversal/absolute path, DOCTYPE/ENTITY | Rejected by the shared ZIP/XML guard |
| Bad ZIP, missing `content.xml`, malformed XML, no `office:spreadsheet`, no tables | I02 naming the missing/invalid part |
| Sheet name empty or duplicate | I02 naming the sheet |
| Empty sheet, whitespace-only sheet, header-only sheet | I02 (`sheet '…' is empty` / `has a header row but no data rows`) |
| Empty/duplicate header cell, extra non-blank column beyond header | I02 naming sheet, row, column letter/number |
| Row/column repetition invalid, non-positive or >1,048,576 | I02 naming sheet, row and repetition kind |
| Non-empty column beyond 16,384 | I02 out of range |
| Expanded non-empty row beyond 1,048,576, >100,000 expanded rows, or >500,000 cells | I02 naming sheet/row and limits |
| Source file | Never modified; parsing failures write no registry file (existing alias unchanged) |

### 14.5 Limitations and tests

- No style, date/number-format conversion, formula evaluation, external reference or spreadsheet
  layout semantics; values stay raw text. Hidden sheets are imported. Very large empty trailing
  repetitions are skipped efficiently; non-empty expansion is capped by the documented limits.
  Single ODS file may hold many sheets; legacy `.xls` is covered by §16.
- `tests/test_p3_ods.py`: stdlib ODS ZIP fixture builder; multi-sheet types (strings, rich text,
  multi-paragraph, float/percentage/currency, boolean, date/time, formula caches, empty/sparse),
  hidden sheets, repeated rows/columns, covered cells, whitespace, identity/rownum/leading IDs,
  redaction/escaping, header/value errors, bad ZIP/missing content/DOCTYPE/traversal/encryption/
  size/entry/repeat/cell limits, detect/SUPPORTED, plus real CLI flow (register/hash, blocks, E05,
  edit-by-ID anchoring, move stability, source drift, bad files leave registry untouched, secrets).

## 15. P3-tables: HTML multi-table importer (stdlib only)

### 15.1 Detection and inputs

- Extensions `.html` and `.htm` (case-insensitive) select importer `"html"`; `SUPPORTED` adds
  `.html, .htm`. The file is read as UTF-8 text by `intake.register` (non-UTF-8 → I02 `source is
  not UTF-8 text`); `parse` requires text and rejects UTF-8 bytes over 8 MiB. Files are never
  modified; all errors are I02 and leave existing alias registries byte-for-byte unchanged.
- Parsing uses `html.parser.HTMLParser` (`convert_charrefs=True`, case-insensitive tags/attributes,
  tolerant of unclosed tags). The document may contain multiple top-level `<table>` elements in
  document order. Content inside `script`, `style`, `template` and `noscript` is ignored (including
  tables inside them). A `<table>` nested inside another table fails I02 naming the line.
  Comments and text outside tables/cells are ignored.

### 15.2 Table rows, spans, headings and blocks

- Rows are `<tr>` elements anywhere inside a table (`thead`, `tbody`, `tfoot` or direct children);
  `<th>` and `<td>` are both cells. A first non-empty `<caption>` child provides the table title
  and is never a cell. Entities (`&amp;`, numeric/hex references, `&nbsp;` etc.) decode
  automatically. Within a cell, descendant text is concatenated (tags ignored); ASCII whitespace
  runs collapse to one space and outer whitespace is trimmed; `<br>` becomes a newline. Unclosed
  cells/rows/tables are closed at the next `td`/`th`/`tr`, `</table>`, or EOF.
- `colspan` and `rowspan` default to 1 and must be integers in 1..1000 (invalid/zero/huge → I02
  naming line and attribute). The grid fills the origin cell with its text and all other spanned
  positions with empty strings; `rowspan` reserves positions in later rows so following cells skip
  them. Grid limits: 100,000 rows, 16,384 columns and 500,000 cell placements (exceed → I02).
  Missing trailing cells are empty strings.
- Rows whose cells are all empty/whitespace are ignored (before the header and between data rows).
  The first non-empty row is the header: names are trimmed; every column up to the rightmost
  non-empty header cell must have a non-empty unique trimmed name (else I02 naming table/line/
  column letter/number/duplicate). A data row with a non-blank cell beyond the header width fails
  I02 naming table, source line and column. `line`/`end` are the `<tr>` start source line from
  `HTMLParser.getpos()`.
- Titles and headings: with one table and no caption the title is `table`; with multiple tables,
  captionless tables use `table 1`, `table 2`, … (1-based document table order); a caption is used
  as-is. Duplicate raw titles get ` (2)`, ` (3)`, … appended until unique. Each table's synthetic
  heading is level 1, line 1, redacted/escaped title/trail, hash `intake.hash8("html\n" + title)`;
  moving or renaming the file keeps IDs when tables keep captions/order, and all tables are
  assigned IDs together.
- Data rows become `kind:"row"` blocks via the shared `importers.table_blocks`: same `fields`,
  text escaping, redaction, first-column ID/`_ROWNUM_HEADS`/`_leading_ident`, E05 coverage and
  heading/block exclusion rules as CSV/XLSX/ODS. Markup in cells is not interpreted.

### 15.3 Errors (all I02 with actionable message; registry untouched)

| Case | Behaviour |
|---|---|
| Input not text / >8 MiB UTF-8 | I02 `must be read as UTF-8 text` / `HTML file is too large` |
| No table in document | I02 `HTML source has no <table> elements ...` |
| Empty table / only whitespace rows | I02 `HTML table '…' is empty ...` |
| Header row but no data rows | I02 `has a header row but no data rows` |
| Empty header cell / duplicate header name | I02 naming table, source line, column letter/number(s) |
| Non-blank cell beyond header width | I02 naming table, source line and column |
| Nested `<table>` inside a table | I02 naming line (`nested table ... not supported; flatten it`) |
| Invalid/zero/>1000 `colspan`/`rowspan` | I02 naming line, attribute and allowed range |
| Span/grid exceeds rows, columns or cell limit | I02 naming table/row and limits |
| Source file | Never modified; parsing failures write no registry file (existing alias unchanged) |

### 15.4 Limitations and tests

- No CSS/layout engine, row/column visual widths, header-cell merging or rowspan hierarchy: header
  colspan slots beyond the rightmost non-empty header are empty/ignored, while data under them
  counts as an extra column (I02). Nested tables are rejected rather than flattened. Whitespace
  is collapsed (except `<br>` newlines and non-breaking spaces) and cells lose inline markup;
  scripts/styles/templates/noscript are ignored. One page may contain many tables; source line
  numbers refer to `<tr>` starts; large files are read whole.
- `tests/test_p3_html.py`: single/multi-table parsing, captions/duplicate titles/captionless table
  names, thead/tbody/th/td, entities, ignored script/style/template/noscript, colspan/rowspan and
  missing cells, whitespace/`<br>`, unclosed tags, header/value/nested/span/limit errors, >8 MiB,
  detect/SUPPORTED, redaction/escaping, and real CLI flow (register/blocks/E05, edit-by-ID anchor,
  move stability, drift, bad/non-UTF-8 files leave registry untouched, secret redaction).

## 16. P3-xls: legacy `.xls` importer (OLE2/CFB + BIFF8, stdlib only)

### 16.1 Detection, inputs and HTML fallback

- Extension `.xls` (case-insensitive) selects importer `"xls"`; `FORMATS`/`SUPPORTED` add `.xls`
  (`... .xlsx, .xls, .ods, .html, .htm, .feature`). `.xlsm`, XML Spreadsheet 2003 and other
  extensions remain I02 unsupported. `intake.register` reads `.xls` as bytes (like `.xlsx`/`.ods`),
  hashes the bytes with SHA-256 and `source_drift` hashes bytes for `.xls`; `parse` requires bytes
  (text input I02 `must be read as binary`). Files are never modified; errors are I02 and leave an
  existing alias registry byte-for-byte unchanged.
- Files larger than 32 MiB fail I02 before signature checks. The 8-byte signature must be
  `D0 CF 11 E0 A1 B1 1A E1`. Without it:
  - XML Spreadsheet 2003 (UTF-8/UTF-16 `urn:schemas-microsoft-com:office:spreadsheet` or an XML
    `<Workbook`) fails I02 with an explicit unsupported message;
  - content containing `<table` (case-insensitive) is decoded as UTF-8 (non-UTF-8 → I02 naming the
    HTML problem) and delegated to `html_tables.parse` (§15); its headings, blocks, IDs and errors
    are exactly the HTML importer's, and its registry hash is the `.xls` bytes' SHA-256;
  - anything else fails I02 `missing signature` with the supported alternatives.
- Only the standard library `struct` is used. No macro/VBA statement or external workbook link is
  ever executed; only the `Workbook` stream is read.

### 16.2 OLE2/CFB container (MS-CFB)

- Header: major version 3 or 4 with sector shift 9 (512 bytes) or 12 (4096 bytes) respectively
  (any other shift/version I02), byte order `0xFFFE`, mini sector shift 6 (64-byte mini sectors),
  mini stream cutoff 4096, FAT sector count ≥ 1 and ≤ file sectors, first directory sector,
  first mini FAT sector/count, first DIFAT sector/count, 109 header DIFAT slots. Sector count is
  derived from the file size; sectors are addressed by `(n + 1) * sector_size`.
- FAT sectors come from the 109 header DIFAT slots plus any DIFAT sector chain (each DIFAT sector
  holds `sector_size / 4 - 1` FAT sector numbers then the next DIFAT sector). DIFAT loops,
  out-of-range sectors, invalid marks, duplicate FAT sectors, missing chains and count mismatches
  are I02. The FAT is built from the listed FAT sectors; missing/too-large counts are I02.
- The directory is read through the FAT chain from the first directory sector (loops, free/invalid
  marks, out-of-range sectors and chain-length overflow are I02). Directory entries are 128 bytes:
  name length 2..64 even with a UTF-16LE null-terminated name, object type 0 unused / 1 storage /
  2 stream / 5 root (other types I02), start sector and 64-bit stream size. In v3 the high 32 bits
  of the stream size must be zero; stream size ≤ 32 MiB. Limits: ≤4,096 directory entries,
  ≤2,048 streams, exactly one root entry.
- The `Workbook` stream is matched case-insensitively; duplicate matches are I02. A container with
  no `Workbook` but a `Book` stream fails I02 explaining BIFF5/7 (`Book`) is unsupported and only
  BIFF8 (Excel 97–2003) is supported; any other container without `Workbook` fails I02 (macros and
  other storages are ignored). Streams ≥4,096 bytes are read through the FAT chain; streams <4,096
  bytes use the root entry's mini stream (read by its FAT chain) and the mini FAT chain. All chains
  reject self-loops, init/endless loops, free/invalid marks, out-of-range sectors and over-declared
  size; the final sector is truncated to the declared stream size.

### 16.3 BIFF8 Workbook stream

- The stream is a sequence of 4-byte record headers `<HH` (record id, body length) with body-size,
  truncation and boundary checks and a limit of 1,000,000 records. It must start with BOF `0x0809`
  whose version is `0x0600` and substream type is `0x0005` (workbook globals); other versions
  I02 (including BIFF5/7). The global substream ends at its EOF `0x000A` (missing EOF I02).
- `FILEPASS` `0x002F` anywhere in globals or a worksheet fails I02: encrypted `.xls` is not
  supported. `BOUNDSHEET` `0x0085` supplies sheet stream offset, visibility and sheet type; only
  worksheet type `0x00` is imported and charts/macro/VB sheets are skipped. Hidden and very-hidden
  worksheets are imported (like ODS). Names are BIFF8 short Unicode strings (compressed 8-bit or
  UTF-16LE with bit-0 flag); empty/whitespace or duplicate worksheet names are I02. Each offset
  must point to a BOF record boundary with substream type `0x0010` (worksheet).
- `SST` `0x00FC` plus immediately following `CONTINUE` `0x003C` records hold shared strings:
  cstTotal/cstUnique header (unique ≤500,000), then XLUnicodeRichExtendedString items
  (`cch` ≤32,767; flags bit 0 UTF-16LE vs 8-bit latin-1; bits 2/3 optional extension/rich runs;
  reserved bits I02). Rich-text runs `cRun * 4` and extension `cbExtRst` (≤1 MiB) bytes are skipped.
  When character data crosses a `CONTINUE` boundary, the continuation starts with a 1-byte option
  grbit whose bit 0 sets UTF-16LE vs compressed for the remaining characters; splits in headers,
  runs or extension data have no option byte. Truncated/malformed/bad-flag/trailing SST bytes I02;
  `LABELSST` without an SST or with an out-of-range index I02.
- Worksheet SubstRecs are processed until EOF `0x000A` (missing EOF or an unexpected nested BOF
  I02):
  - `LABELSST` `0x00FD` (row, col, xf, SST index); `LABEL` `0x0204` / `RSTRING` `0x00D6` inline
    XLUnicodeString (compressed/UTF-16, optional rich/ext; `CONTINUE` supported); `NUMBER` `0x0203`
    IEEE double; `RK` `0x027E` and `MULRK` `0x00BD` full RK decode (30-bit signed integer or
    high-half IEEE double, `/100` flag, MULRK contiguous column range validated).
  - `BOOLERR` `0x0205`: flag 0 boolean 0/1 → `false`/`true`; flag 1 error code 0x00, 0x07, 0x0F,
    0x17, 0x1D, 0x24, 0x2A → `#NULL!`, `#DIV/0!`, `#VALUE!`, `#REF!`, `#NAME?`, `#NUM!`, `#N/A`,
    other codes `#ERROR(0xNN)` (upper-case hex); invalid flag/value I02.
  - `FORMULA` `0x0006`: cached result only. Cached numeric IEEE double, special result kinds 0
    string (followed by `STRING` `0x0207`, optional `CONTINUE`; missing STRING I02), 1 boolean,
    2 error (same code map) and 3 empty (ignored). Formula tokens are ignored, never evaluated;
    non-finite numeric results I02.
  - `BLANK` `0x0201`, `MULBLANK` `0x00BE`, `ROW`, `DIMENSIONS`, `COLINFO` and unknown records are
    ignored. Date/time serials and styles are not converted; numbers stay numeric text.
  - Coordinates: row 0..1,048,575, column 0..16,383 (out-of-range I02; negative impossible in the
    16-bit fields). Empty string cell values are ignored. Repeated records for the same coordinate
    use **last record wins** (documented and tested); blank/whitespace-only rows are skipped.
    Limits: ≤500,000 non-empty cells per workbook.
  - Number display: `0` for any zero (including -0); integral values within ±2^53 as integer text
    without `.0`; otherwise Python's shortest round-trip float representation (e.g. `0.1`, `1e+20`).

### 16.4 Sheets, blocks and identity

- Worksheet streams with no non-empty rows are skipped; a workbook with no non-empty worksheet
  fails I02 (`no non-empty worksheets`) and one with no worksheet sheets fails I02 (`no worksheets`).
- Each non-empty worksheet becomes one synthetic heading via `importers.table_heading("xls", raw
  sheet name)`: level 1, line 1, redacted/escaped title/trail, hash `intake.hash8("xls\n" + raw
  sheet name)`. Moving/renaming the file or reordering sheets keeps row IDs; equally named rows on
  different sheets get distinct IDs.
- Rows are sorted by Excel row number; `line`/`end` are the 1-based Excel row number (not record
  index). The first non-empty row is the header; later non-empty rows become `kind:"row"` blocks via
  the shared `importers.table_blocks` (`XLS sheet` kind in errors): trimmed unique non-empty header
  names, no non-blank value beyond the header width, header-only / empty-header / duplicate-header
  errors naming sheet, row and column; sparse columns filled with empty strings. `fields` are
  `[[header, escaped value], ...]`, text is `field: value | ...` (`intake.cell`, so an empty value
  renders `field:`), values are redacted/escaped, and identity uses the shared rules: first header
  in `_ID_HEADS` → `keycol: 0` + first-value ID; `_ROWNUM_HEADS` → `rownum: true`; otherwise
  `_leading_ident` (exact first-cell ID or leading `R4：...`). E05 coverage/units/exclusions match
  CSV/XLSX/ODS rows.

### 16.5 Errors, security and limits (all I02; registry untouched)

| Case | Behaviour |
|---|---|
| File >32 MiB, short file, non-OLE2 bytes, XML Spreadsheet 2003, truncated header | I02 actionable message; XML/HTML fallback per §16.1 |
| Bad CFB version/shift/byte-order/cutoff/FAT count, DIFAT invalid/loop/out-of-range/count mismatch | I02 naming the header field/chain |
| Directory chain loop/out-of-range/too long, invalid entry type/name, v3 high size bits, oversized stream | I02 naming entry/chain |
| Missing/duplicate `Workbook`, `Book`-only BIFF5/7, empty stream | I02 explaining supported BIFF8 Workbook stream |
| FAT/miniFAT/mini-stream chain loop, out-of-range, invalid mark, too long/short, stream size mismatch | I02 naming chain/stream and declared size |
| BIFF record truncated/too many, bad BOF version/type, missing EOF, bad BOUNDSHEET offset/name/duplicate/empty | I02 naming offset/record/sheet |
| `FILEPASS`, malformed/truncated/bad-flag/oversized SST or CONTINUE, missing/out-of-range shared string | I02 (encrypted/unsupported or SST reason) |
| Bad/truncated cell record, bad RK/MULRK range, invalid BOOLERR flag/value, bad formula cached kind/result, missing STRING, non-finite number, row/col out of range | I02 naming worksheet/cell/record |
| Empty/duplicate/header-only sheet, empty/duplicate header, extra column beyond header, no non-empty worksheets | I02 naming sheet/row/column |
| HTML disguised `.xls` bad markup/nested table/non-UTF-8/empty | I02 from `html_tables.parse` (§15) |
| Source file | Never modified; parsing failures write no registry file (existing alias unchanged) |

### 16.6 Limitations, fixtures and tests

- BIFF8 (Excel 97–2003) OLE2/CFB only. BIFF5/7 (`Book` stream), encrypted workbooks, XML
  Spreadsheet 2003 (`.xls` XML), `.xlsm`, macros/VBA and external workbook links are not imported
  (explicit I02 where detected; macros/external storages ignored and never executed). No style or
  date/number-format conversion, no formula evaluation or shared-formula expansion: cached
  formula results only; numbers stay numeric text. Hidden worksheets are imported; empty ones are
  skipped. A lone HTML table saved as `.xls` uses the HTML importer. Duplicate coordinates use last
  record wins.
- Committed real fixtures and a generator are in `tests/fixtures/xls/` with a README:
  `simple.xls` (CFB mini stream, `Loans`, Chinese rich-text SST), `multi.xls` (`Loans` + `Notes`),
  and `features.xls` (cached formula string/numeric/boolean/error, long ASCII and CJK strings
  forcing SST `CONTINUE` with `0x00`/`0x01` option bytes, rich text). The active column of the
  first two stores LibreOffice's numeric `1`/`0` for ODS booleans (no style conversion), while
  `features.xls` and synthetic `BOOLERR` tests cover real `true`/`false`.
- `tests/test_p3_xls.py`: synthetic CFB v3/v4 builder (mini stream, FAT chain, DIFAT chain >109
  FAT sectors) and BIFF8 builder; fixture assertions (values, Chinese, rich text, formula/error/
  bool, long CONTINUE strings, headings/IDs/lines/keycol/ident/E05/units); cell types, RK/MULRK,
  BOOLERR all codes, FORMULA cached kinds, STRING CONTINUE, duplicate-coordinate last-wins,
  blank/empty/whitespace rows, hidden/chart/macro sheets, SST rich/ext/CONTINUE header+character
  splits, malformed SST/cells/records/headers, every CFB corruption above, HTML fallback/XML
  Spreadsheet detection, detect/SUPPORTED; CLI flow (binary registration hash, blocks listing,
  E05, ID anchoring, move stability, drift, bad files leave registry untouched, secret redaction,
  HTML disguised `.xls` registration, real multi-sheet fixture).
