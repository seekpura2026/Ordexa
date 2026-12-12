# Scope page and confirmation

`ordexa plan --scope` writes `plan/SCOPE.md` in the owner's language (config `lang`, default zh):
sources, coverage, counts by priority, every requirement with source IDs, priority (marked when
assumed), risk, cited block lines and scenario count; exclusions with reasons; OPEN items,
assumptions, references, external items; SHOULD/COULD without scenarios; an appendix of scenario
titles; and, below the meta line, the changes since the last review with its verdict and quote.

## Confirmation

Show SCOPE.md to the owner (or the owner proxy). Record their verdict and their exact words:

```
ordexa review scope --verdict confirmed --channel chat --quote "<their exact words>"
ordexa review scope --verdict rejected  --channel chat --quote "<their exact words>"
```

Use `--channel document` when the owner answered in a document (e.g. a signed-off copy).

- Do not paraphrase, and never write a confirmation the owner did not give.
- A chat or document confirmation is recorded with `verified: false` ("recorded, not verified").
- The review binds to the ledger digest and to the scope page the owner saw. If the page
  changes later (a requirement, exclusion, OPEN item, assumption or source changes), the
  confirmation no longer applies and the owner must confirm again.
- Confirming also confirms every assumption, assumed priority and risk judgement on the page.
- Confirmation needs full coverage (E05) and a scenario for every MUST (E06).
- After a rejection, `ordexa next` shows the owner's words: fix the ledger, then run
  `ordexa plan --scope` and ask again.
