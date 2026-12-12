# Scope page and confirmation

`ordexa plan --scope` writes `plan/SCOPE.md`: sources, coverage, requirement counts by
priority, every requirement with its source IDs and priority, exclusions with reasons,
OPEN items, assumptions, external items, and SHOULD/COULD requirements without scenarios.

## Confirmation

Show SCOPE.md to the owner (or the owner proxy). Record their verdict and their exact words:

```
ordexa review scope --verdict confirmed --channel chat --quote "<their exact words>"
ordexa review scope --verdict rejected  --channel chat --quote "<their exact words>"
```

- Do not paraphrase, and never write a confirmation the owner did not give.
- A chat confirmation is recorded with `verified: false` and shown as "recorded, not verified".
- The review binds to the ledger digest and to the scope page the owner saw. If the page
  changes later (a requirement, exclusion, OPEN item, assumption or source changes), the
  confirmation no longer applies and the owner must confirm again.
- Confirming also confirms every assumption on the page (D-07).
- Confirmation needs full coverage (E05) and a scenario for every MUST (E06).
- After a rejection, `ordexa next` shows the owner's words: fix the ledger, then run
  `ordexa plan --scope` and ask again.
