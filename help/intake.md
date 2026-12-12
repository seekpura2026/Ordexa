# Intake: sources and blocks

```
ordexa intake add docs/PRD.md --kind prd     # or --kind spec; optional --as <alias>
ordexa intake blocks [--uncovered] [--source <alias>]
```

The source must be a UTF-8 Markdown file inside the project (no symlinks).

## Blocks

A source is split into blocks: one per paragraph, list item, table row and code fence.
Table header and separator rows, HTML comments and horizontal rules are not blocks.

Block ID: `<alias>#<heading path>@<hash>`, for example `prd#1.3.2@3db8bf3a`.
- The heading path is positional: `1.3.2` is the 2nd level-3 heading under the 3rd
  level-2 heading under the 1st level-1 heading. `0` is text before any heading.
- The hash covers the block text, so the ID changes when the text changes.

`ordexa intake blocks` prints each heading as `[prd#1.3.2] <title>` followed by its blocks
with ID, file:line and a preview. Use these IDs in requirements and exclusions.

## When a source changes

Run `ordexa intake add` again with the same path. Changed text gives new blocks; the old
ones are kept as "changed". New blocks must be covered again (E05), requirements that
cite changed blocks are reported (O05), and the scope must be confirmed again.
If you edit a source without re-running intake, views are stale (E14).

## Coverage (E05)

Every block must be cited by a requirement (`"blocks": [...]`) or excluded with a reason:
`{"kind":"exclusion","heading":"prd#1.1","reason":"Background"}` covers a heading and
everything under it; `{"kind":"exclusion","block":"prd#1.3@ab12cd34","reason":"..."}`
covers one block. All exclusions appear on SCOPE.md for the owner.
