# Intake: sources and blocks

```
ordexa intake add docs/PRD.md --kind prd     # or --kind spec; optional --as <alias>
ordexa intake blocks [--uncovered] [--source <alias>]
```

The source must be a UTF-8 Markdown file inside the project (no symlinks).

## Blocks

A source is split into blocks: one per paragraph, list item, table row and code block. Table headers,
separators, HTML comments and rules are not blocks. For a table
with no lead-in sentence, cite its rows and take the statement from the heading or a cell.

Block ID: `<alias>#<heading>@<content>`, for example `prd#5b1c0a2e@9f3d4c21`.
- `<heading>` hashes the heading path without section numbers ("3.2 ", "一、"), so renumbering sections
  keeps IDs; a single first-level title is left out.
- `<content>` hashes the block text. Identical copies under one heading get `-<i>of<n>.<section>`:
  any change under that heading renames them all.

`ordexa intake blocks` lists each heading (`[prd#5b1c0a2e] 3.2 借阅规则 (line 17)`) and its blocks. Use
block IDs in requirements, heading IDs in exclusions.

## When a source changes

Run `ordexa intake add` again (a moved file: `intake add <new path> --as <alias>`). Each block that
disappeared is anchored to at most one new block, in this order:
- the same text (ignoring whitespace, emphasis, links, the item's ID and a row-number column, which a
  header such as `#`, `No.` or `序号` marks): `exact` under the same heading (or its rename) and the same
  enclosing items, else moved. Identical copies are matched by their place among the heading's blocks, so
  an edited copy reads deleted. `~~struck~~` text is deleted; code keeps its relative indentation;
- the same source ID, once in each version (`MUST R4：…`, `R4.`, `[R4]`, an ID cell): edited, unless the
  save renumbered that prefix;
- otherwise none: the closest new block is only a suggestion.

A citation whose chain is all `exact` stays current; any other is stale (E05): edited, moved, under an
exclusion or deleted. `ordexa next` prints one batch with a re-point line for each edit or move (with
`priority` when the keyword changed; to or from WONT, OPEN or MAY it is the owner's choice); so is a line
`add` would refuse, with the reason. If the meaning changed, update the statement and scenarios too. Under an
exclusion, or deleted: retire the requirement, narrow the exclusion, or re-point by hand.
An excluded heading that was renamed gets an E01 re-point line. Then confirm the scope again.

Limits: anchoring is per source; text deleted and later restored is not anchored again; an ID at the end
of an item or followed by a bare space is not read; table headers are not blocks (a new column makes
every row an edit); NFKC folds some forms; indented code inside a list item, or after a comment, fence or
`---` written right under an item, or indented with spaces and a tab, is read as text, and code moved out of
an item and re-indented in one save reads unchanged (do it in two saves); an item moved between
two parents whose texts differ at most in IDs or markup, or a paragraph indented into an item, is not seen;
a repeated line moved with its item to another heading, or not right after a line that kept its text in a
heading too long to align, reads deleted (re-point it to its new ID in the batch with `next`'s amendment);
an item inserted onto a renumbered item's ID can pair by number: check every "edited (by ID …)" line;
re-pointing `blocks` at a registered copy of the old text restores the stored hash without an amendment,
visible only on the confirmed page. A source edited without `intake add` makes the views stale (E14).

## Coverage (E05)

Every block is cited by a requirement, reference, OPEN item or conflict (`"blocks"`), or excluded with a
reason: `{"kind":"exclusion","heading":"prd#2d0e6b51","reason":"背景"}` covers a heading and all under it,
`"block"` one block. SCOPE.md lists every exclusion.
Text that points outside the sources ("详见第…节"): see `ordexa help references`.

## Commit the source

`review scope` refuses (E12) while a registered source is uncommitted: commit it with the ledger
(`git add docs/PRD.md .ordexa plan`, `git commit`).
