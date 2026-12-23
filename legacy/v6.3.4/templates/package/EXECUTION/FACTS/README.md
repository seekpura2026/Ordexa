# EXECUTION/FACTS/

Each file is one structured observation for a case/task. The schema is
`SCHEMAS/execution-fact.schema.json`; the checker is `checks/fact_check.py`.

```bash
python3 -I checks/fact_check.py validate --root . --fact EXECUTION/FACTS/<run>.json
python3 -I checks/fact_check.py validate --root .          # all facts
```

Rules:

- `factRefs` point at real archived logs/artifacts inside `evidence/` or
  `EXECUTION/`, and their SHA-256 must match.
- `expected` is the original expectation; never overwrite it with the observed
  value.
- `reviewMode=SELF_REVIEW` is a local self-check. `INDEPENDENT_AGENT`, `HUMAN`
  and `CI` require a real `reviewer` and an external review/CI receipt.
- A fact is evidence, not a verdict; real native tests, independent review and
  business acceptance remain required.
- Never store credentials or production PII in a fact or its artifacts.
