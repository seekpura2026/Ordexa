# Ledger and batches

Write a batch file (one JSON object per line), then `ordexa add --from <file>`.
Suggested file: `.ordexa/batch.jsonl` (inside the project). The batch is all-or-nothing;
errors name the batch line.

- `"kind"` is required. The tool assigns IDs; do not invent them.
- `"as": "name"` gives an entry a local alias; later lines use `"@name"` as a reference.
- `"id": "R-0003"` instead of a new entry updates the listed fields of that entry.
- `"module": "booking"` files the entry under `.ordexa/ledger/booking/` (default: first module).

## Kinds and fields (* = required)

| kind | ID | fields |
|---|---|---|
| requirement | R- | statement*, priority* (MUST/SHOULD/COULD), source_ids (the PRD's own numbers, e.g. ["R5"]), blocks (block IDs), risk (low/normal/high) |
| scenario | SC- | requirement*, title*, negative (bool), layer (unit/integration/e2e), env (fake/sandbox/live), repeat (default 1; 3 for high-risk) |
| task | T- | outcome*, write_scope* (paths), scenarios, depends_on, test_support, risk, constrained_by (requirements), replanned_for (decisions) |
| open | Q- | on* (requirements), text*, blocking (default true) |
| assumption | A- | covers* (an OPEN), text* |
| decision | D- | text*, channel* (chat/document), closes (an OPEN), overturns (assumptions), quote |
| conflict | C- | on*, text* |
| external | X- | text*, for (requirements), status (NOT_CONFIGURED/SANDBOX/LIVE_VERIFIED) |
| exclusion | EX- | reason*, and heading (`prd#1.1`) or block |

Scenario tokens (`SC_0012`) are assigned from the ID. Reviews are written only by
`ordexa review`.

## Example

```
{"kind":"requirement","as":"r5","source_ids":["R5"],"blocks":["prd#1.3.2@3db8bf3a"],"priority":"MUST","risk":"high","statement":"No overlapping bookings per room"}
{"kind":"scenario","requirement":"@r5","title":"Overlapping booking is rejected","negative":true,"layer":"integration"}
{"kind":"open","as":"q1","on":["@r5"],"text":"Are recurring bookings in scope?"}
{"kind":"assumption","covers":"@q1","text":"No recurring bookings in v1"}
```

Cover every block (E05); every MUST needs a scenario (E06). Keep the PRD's wording and
priority: SCOPE.md shows the owner every requirement with its priority.
