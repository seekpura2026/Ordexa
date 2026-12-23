# `.xls` test fixtures (OLE2/CFB + BIFF8)

These binary workbooks are committed so tests and CI never invoke LibreOffice. They are inputs
only; the importer never modifies them.

| File | Bytes | SHA-256 | Origin |
|---|---|---|---|
| `simple.xls` | 5,632 | `afaa96b2d4304e1182668de441e7ef00d262f838f63b3bd18ec11c06287179f4` | copied from `Ordexa/implementation/fixtures-xls/simple.xls` (LibreOffice ODS → `.xls`) |
| `multi.xls` | 6,656 | `c58422a12cd8f770bb2edec223d93fbd7dad28e150731f4993118d870634cbab` | copied from `Ordexa/implementation/fixtures-xls/multi.xls` (LibreOffice ODS → `.xls`) |
| `features.xls` | 20,992 | `0bfa22b4ea90cf44f4621b924084647cf84a64a1ecd7a0bebe1993064dba692a` | generated from `make_features.py` via LibreOffice XLSX → `.xls` |

## `simple.xls`

CFB v3, 512-byte sectors, mini stream (`Workbook` stream 1,962 bytes), BIFF8. One worksheet
`Loans` (header row 1, data rows 2–3):

| id | title | days | active |
|---|---|---|---|
| TC-001 | Book A | 3 | 1 |
| TC-002 | 图书 B | 5 | 0 |

The `active` column has `General` format and numeric RK values `1`/`0`: LibreOffice's MS Excel 97
export stores ODS booleans this way, so the importer preserves them as `"1"`/`"0"` (no style or
number-format interpretation). `TC-002`/`图书 B` are rich-text SST entries with two runs; `图书 B`
uses UTF-16LE (`中` etc. and high-byte runs).

## `multi.xls`

CFB v3, 512-byte sectors, mini stream (`Workbook` stream 2,644 bytes), BIFF8. Two worksheets:
`Loans` (same table as `simple.xls`) and `Notes` (header `code,note`; rows `N-1,first note` and
`N-2,第二条`). Exercises multiple `BOUNDSHEET` records, per-sheet headings, shared SST strings
(including UTF-16LE `第二条`) and row/sheet ordering.

## `features.xls`

CFB v3, 512-byte sectors, mini stream (`Workbook` stream 4,059 bytes), BIFF8, worksheet
`Features` with one header row and one data row:

| id | flag_t | flag_f | error | fstr | fnum | long_ascii | long_cjk | rich |
|---|---|---|---|---|---|---|---|---|
| F-1 | true | false | `#DIV/0!` | abcd | 42 | `"A" * 9000` | `"中" * 3000` | Rich text |

`flag_t`/`flag_f`/`error` are exported by LibreOffice as `FORMULA` records with cached boolean /
error results; `fstr`/`fnum` are cached formula results (`STRING` record `abcd`, numeric `42`).
The long strings force `SST` + four `CONTINUE` records, including UTF-16LE continuation option
bytes (`0x01`) and compressed continuation (`0x00`); `rich` keeps two inline rich-text runs.

Generation:

```sh
python3 tests/fixtures/xls/make_features.py /tmp/features.xlsx
soffice --headless --convert-to xls --outdir tests/fixtures/xls /tmp/features.xlsx
```

LibreOffice writes container timestamps, so regenerated files can differ byte-for-byte while
having the same cells. No fixture contains macros, VBA or external workbook links.
