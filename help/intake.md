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
- `<content>` hashes the block text, so the ID changes when the text changes. The same text twice
  under one heading gets `-2`.

`ordexa intake blocks` prints each heading as `[prd#5b1c0a2e] 3.2 借阅规则 (line 17)` followed by its
blocks with ID, file:line and a preview. Use block IDs in requirements, and heading IDs in exclusions.

## When a source changes

Run `ordexa intake add` again with the same path. Changed text gives new blocks; the old
ones are kept as "changed". New blocks must be covered again (E05), requirements that
cite changed blocks are reported (O05), and the scope must be confirmed again.
If you edit a source without re-running intake, views are stale (E14).

## Coverage (E05)

Every block must be cited by a requirement, a reference, an OPEN item or a conflict (`"blocks": [...]`), or
excluded with a reason: `{"kind":"exclusion","heading":"prd#2d0e6b51","reason":"背景"}` covers a
heading and everything under it; `{"kind":"exclusion","block":"prd#2d0e6b51@8c1f9a07","reason":"..."}`
covers one block. All exclusions appear on SCOPE.md for the owner.
Text that points outside the sources ("详见第…节"): see `ordexa help references`.

## Commit the source

`review scope` refuses (E12) while a registered source is untracked or differs from HEAD.
Commit the source with the next ledger commit: `git add docs/PRD.md .ordexa plan`, `git commit`.
