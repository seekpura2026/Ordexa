# Intake: sources and blocks

```
ordexa intake add <path> --kind prd|spec [--as <alias>]
ordexa intake blocks [--uncovered] [--source <alias>]
```

UTF-8 in-project (no symlinks): `.md`/`.markdown`, `.csv`/`.tsv`, `.json`, `.yaml`/`.yml`, `.xlsx`, `.ods`, `.html`/`.htm`, `.feature`; else I02.

## Blocks

Markdown: paragraphs, list items, table rows, code blocks; headers/separators/comments/rules
aren't blocks. Cite rows; a table without lead-in takes it from heading or a cell.

Tables: one row per block, heading `table`, text `column: value | ...`. CSV/TSV: unique
non-empty header names, RFC 4180. JSON: object array or one array-of-objects field (other keys
ignored); nested objects flatten, arrays compact JSON. Bad rows/JSON or empty/duplicate
columns: I02; registry untouched; files unchanged.

OpenAPI 3 (`.yaml`/`.yml`; `.json` with `openapi` or `paths`+`info`): operations (operationId
or `METHOD path`) and schemas (name) under heading `openapi`; `$ref` kept; no operations I02;
YAML adds anchors/aliases, merge `<<`, core tags, multi-doc merge.
`.feature`: one block per Gherkin Scenario/Outline under Feature heading. `.ods`: content.xml sheets (hidden kept, repeats expanded); `.html`/`.htm`: tables (captions, spans; nested I02).

Block ID: `<alias>#<heading>@<content>`.
- `<heading>`: heading path without section numbers ("3.2 ", "一、"); renumbering keeps IDs; first-level
  title left out.
- `<content>`: block text. Copies under a heading get `-<i>of<n>.<section>`: any change under
  it renames all.

`ordexa intake blocks` lists headings and blocks (path:line, multiline); `--uncovered`
lists uncited/unexcluded blocks.

## When a source changes

Re-run `intake add` (moved: add `<new path> --as <alias>`). Each gone block anchors
to at most one new block:
1. same text (ignore whitespace, emphasis, links, item ID, keyword cell, key/row-number column
   `#`/`No.`/`序号`): `exact` under same heading (or rename) and enclosing items, else moved.
   Copies match by place (edited copy reads deleted); `~~struck~~` deleted; code keeps
   indentation;
2. same source ID, unique each version (`MUST R4：…`, `R4.`, `[R4]`, an ID cell, CSV/JSON first
   key column `id`/`编号`/`ticket_no`/`No.`/`#`, or a cell starting `R4：…`): edited, unless
   that prefix was renumbered (numeric IDs share the empty prefix). Unchanged rows keep IDs;
   added new, removed gone;
3. else no anchor; closest new block is only a suggestion.

An all-`exact` chain stays current; any other citation is stale (E05). `ordexa next` prints one batch: re-point lines for edits/moves (`priority` on keyword
change; to/from WONT/OPEN/MAY the owner decides) and refused `add` lines. Update
statement/scenarios if meaning changed. Under exclusion/deletion the owner retires, narrows it,
or re-points by hand. A renamed excluded heading gets an E01 re-point, then confirm
scope.

Limits: per-source anchoring; restored deleted text not re-anchored; unread: item-end/bare-space-
after IDs; Markdown headers aren't blocks; key column first only; JSON columns first-appearance;
Gherkin drops Background; NFKC folds forms. Indented code
in a list item, after comment/fence/`---` under an item, or mixed spaces/tabs reads as text;
code moved out and re-indented in one save reads unchanged (two saves). Unseen: moves between
parents differing only in IDs/markup; paragraphs indented into items. Deleted: a repeated line
moved with its item, or not after a kept line in an overlong heading (re-point via batch).
Renumbered ID: a new line can pair by number—check edit lines.
Re-pointing `blocks` at a registered copy restores the hash without amendment; editing
without `intake add` makes views stale (E14).

## Coverage (E05)

Every block is cited by requirement/reference/OPEN/conflict (`"blocks"`) or excluded:
`{"kind":"exclusion","heading":"prd#2d0e6b51","reason":"背景"}` (heading + all under it) or
`"block"`; a table's heading covers all rows. SCOPE.md lists exclusions; external text
("详见第…节"): `ordexa help references`.

## Commit the source

`review scope` refuses (E12) while a registered source is uncommitted: `git add docs/PRD.md .ordexa plan`;
`git commit`.
