# Intake: sources and blocks

```
ordexa intake add docs/PRD.md --kind prd     # or --kind spec; optional --as <alias>
ordexa intake blocks [--uncovered] [--source <alias>]
```

The source must be a UTF-8 Markdown file inside the project (no symlinks).

## Blocks

A source is split into blocks: one per paragraph, list item, table row and code fence.
Table header and separator rows, HTML comments and horizontal rules are not blocks. For a table
with no lead-in sentence, cite its rows as the requirement's `blocks` and take the statement from the
heading or a cell; the scope page marks how the statement differs from the rows.

Block ID: `<alias>#<heading>@<content>`, for example `prd#5b1c0a2e@9f3d4c21`.
- `<heading>` hashes the heading texts from the top down to the block's heading, with leading
  section numbers ("3.2 ", "04 ", "一、") removed. Inserting or renumbering sections does not
  change other blocks' IDs. A single first-level title heading is left out (it often has a version).
- `<content>` hashes the block text, so the ID changes when the text changes. Identical copies
  under one heading get `-<i>of<n>.<section>`: any change under that heading renames them all.

`ordexa intake blocks` prints each heading as `[prd#5b1c0a2e] 3.2 借阅规则 (line 17)` followed by its
blocks with ID, file:line and a preview. Use block IDs in requirements, and heading IDs in exclusions.

## When a source changes

Run `ordexa intake add` again with the same path; `intake add <new path> --as <alias>` re-registers a moved
file. Each block that disappeared is anchored to at most one new block, in this order:
- the same text (ignoring whitespace, emphasis, links, the item's ID and a row-number column, which a
  header such as `#`, `No.` or `序号` marks): `exact` under the same heading (or its rename) and the same
  enclosing items, else moved. Identical copies are matched by their place among the heading's blocks, so
  an edited copy reads deleted. `~~struck~~` text is deleted; code keeps its relative indentation;
- the same source ID, once in each version (`MUST R4：…`, `R4.`, `[R4]`, an ID cell): edited, unless the
  save renumbered that prefix;
- otherwise none: the closest new block is only a suggestion.

A citation of a block whose chain is all `exact` stays current. Every other citation is stale (E05 on the
citing entry): edited, moved, under an exclusion or deleted. `ordexa next` prints one batch with a re-point line for each edit or move (with `priority` when the
keyword changed; to or from WONT, OPEN or MAY it is the owner's choice); so is a line `add` would
refuse, with the reason. If the meaning changed, update the statement and scenarios in the same batch. Under an
exclusion, or deleted, the owner decides: retire the requirement, narrow the exclusion, or re-point by hand.
A renamed heading that an exclusion names gets an E01 re-point line. Then confirm the scope again.

Limits: anchoring is per source; text deleted and later restored is not anchored again; an ID at the end
of an item or followed by a bare space is not read; table headers are not blocks (a new column makes
every row an edit); NFKC folds some forms (superscripts, full-width digits); indented code inside a list
item is read as text; re-pointing `blocks` at a
registered copy of the old text restores the stored hash without an amendment, visible only on the
confirmed page. If you edit a source without re-running intake, views are stale (E14).

## Coverage (E05)

Every block must be cited by a requirement, a reference, an OPEN item or a conflict (`"blocks": [...]`), or
excluded with a reason: `{"kind":"exclusion","heading":"prd#2d0e6b51","reason":"背景"}` covers a
heading and everything under it; `{"kind":"exclusion","block":"prd#2d0e6b51@8c1f9a07","reason":"..."}`
covers one block. All exclusions appear on SCOPE.md for the owner.
Text that points outside the sources ("详见第…节"): see `ordexa help references`.

## Commit the source

`review scope` refuses (E12) while a registered source is untracked or differs from HEAD.
Commit the source with the next ledger commit: `git add docs/PRD.md .ordexa plan`, `git commit`.
