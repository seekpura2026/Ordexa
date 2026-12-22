# Intake: sources and blocks

```
ordexa intake add docs/PRD.md --kind prd     # or --kind spec; optional --as <alias>
ordexa intake blocks [--uncovered] [--source <alias>]
```

UTF-8 in-project (no symlinks): `.md`/`.markdown`, `.csv`/`.tsv`, `.json`; else I02.

## Blocks

Markdown splits into paragraphs, list items, table rows and code blocks; headers, separators,
comments, rules aren't blocks. Cite rows; a table with no lead-in takes its statement from the
heading or a cell.

Table sources: one block per row, fixed heading `table`, text `column: value | ...` (all
fields). CSV/TSV: header (unique non-empty names), RFC 4180. JSON: array of objects or an
object with one array-of-objects field (other keys ignored), keys as columns, scalar values
only (nested fails). Bad rows/JSON or duplicate/empty columns: I02 with line; registry
untouched; files unchanged.

Block ID: `<alias>#<heading>@<content>`, e.g. `prd#5b1c0a2e@9f3d4c21`.
- `<heading>`: heading path without section numbers ("3.2 ", "一、"); renumbering keeps IDs; one
  first-level title is left out.
- `<content>`: block text. Copies under a heading get `-<i>of<n>.<section>`: any change under
  it renames all.

`ordexa intake blocks` lists headings (`[prd#5b1c0a2e] 3.2 借阅规则 (line 17)`) and blocks
(path:line, multiline range); `--uncovered` lists neither cited nor excluded.

## When a source changes

Re-run `ordexa intake add` (moved: `intake add <new path> --as <alias>`). Each gone block anchors
to one new block at most:
1. same text (ignore whitespace, emphasis, links, item ID, keyword cell, row-number/key column
   marked `#`/`No.`/`序号` etc.): `exact` under same heading (or rename) and enclosing items,
   else moved. Copies match by place, so edited copy reads deleted; `~~struck~~` deleted; code
   keeps relative indentation;
2. same source ID, unique each version (`MUST R4：…`, `R4.`, `[R4]`, an ID cell, CSV/JSON first
   key column `id`/`编号`/`ticket_no`/`No.`/`#`, or a cell starting `R4：…`): edited, unless
   that prefix was renumbered (numeric IDs share the empty prefix). Unchanged rows keep IDs;
   added are new, removed gone;
3. else no anchor; the closest new block is only a suggestion.

An all-`exact` chain stays current; any other citation is stale (E05): edited, moved, excluded,
deleted. `ordexa next` prints one batch: re-point lines for edits/moves (with `priority` on
keyword change; to/from WONT/OPEN/MAY the owner decides) and refused `add` lines. Update
statement/scenarios if meaning changed. Under an exclusion or deletion the owner retires,
narrows the exclusion, or re-points by hand. A renamed excluded heading gets an E01 re-point, then
confirm scope.

Limits: anchoring is per source; restored deleted text isn't re-anchored; item-end IDs or IDs
after a bare space are unread; Markdown headers aren't blocks (new column edits all rows);
imported key column first only; JSON columns keep first-appearance order; no nested
JSON/Excel/OpenAPI/test specs; NFKC folds forms; indented code in a list item, after
comment/fence/`---` under an item, or mixed spaces/tabs reads as text, and code moved out of an
item and re-indented in one save reads unchanged (two saves); moves between parents differing
only in IDs/markup, or a paragraph indented into an item, are unseen; a repeated line moved with
its item, or not right after a kept line in an overlong heading, reads deleted (re-point via
batch); inserting onto a renumbered ID can pair by
number—check "edited (by ID …)" lines;
re-pointing `blocks` at a registered copy restores the hash without amendment (visible only on
the confirmed page); editing without `intake add` makes views stale (E14).

## Coverage (E05)

Every block is cited by a requirement, reference, OPEN or conflict (`"blocks"`), or excluded:
`{"kind":"exclusion","heading":"prd#2d0e6b51","reason":"背景"}` (heading and all under it) or
`"block"`; a table's heading covers all rows. SCOPE.md lists exclusions; external text
("详见第…节"): `ordexa help references`.

## Commit the source

`review scope` refuses (E12) while a registered source is uncommitted: `git add docs/PRD.md .ordexa plan`,
`git commit`.
