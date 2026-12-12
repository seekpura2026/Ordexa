# Ledger and batches

Write a batch file (one JSON object per line), then `ordexa add --from ordexa.batch.jsonl`.
The batch file is yours: it sits at the project root and `init` puts it in `.gitignore`.
Never edit `.ordexa/` or `plan/` by hand. The batch is all-or-nothing; every error is listed
with its batch line (up to 50), so fix them all and run `add` again.

- New entries need `"kind"`. The tool assigns IDs; do not invent them.
- `"as": "name"` gives an entry a local alias; other lines use `"@name"` as a reference.
- `"id": "R-0003"` updates the listed fields of that entry; the kind follows from the ID.
- `{"id": "R-0003", "withdrawn": true}` withdraws an entry: it leaves coverage and views.
  After the scope is confirmed this changes the scope page and needs a new confirmation.
- `"module": "booking"` files the entry under `.ordexa/ledger/booking/` (default: first module).
- `ordexa add --list requirement` (or scenario, task, open, reference, external, …) prints IDs
  with a one-line summary. Use it instead of remembering IDs.

## Kinds and fields (* = required)

| kind | ID | fields |
|---|---|---|
| requirement | R- | statement*, priority* (MUST/SHOULD/COULD), priority_source (prd/assumed), source_ids, blocks, risk (low/normal/high) |
| scenario | SC- | requirement*, title*, layer (unit/integration/e2e; required for MUST), negative, env (fake/sandbox/live), repeat |
| task | T- | outcome*, write_scope*, scenarios, depends_on, test_support, risk, constrained_by, replanned_for |
| open | Q- | on*, text*, blocking (default true) |
| assumption | A- | covers* (one OPEN or a list), text* |
| decision | D- | text*, channel* (chat/document), closes, overturns, quote |
| reference | RF- | text*, target*, on, blocking (default false), status (MISSING/PROVIDED) |
| conflict | C- | on*, text* |
| external | X- | text*, for, status (NOT_CONFIGURED/SANDBOX/LIVE_VERIFIED) |
| exclusion | EX- | reason*, and heading (ID from `intake blocks`) or block |

`on` takes requirement IDs, a module name, or `"*"` (the whole project).

## Writing requirements

- Write `statement` in the source document's language. Copy the PRD's words; never translate.
- `source_ids`: the PRD's own numbers (e.g. `["R5"]`). `blocks`: the block IDs it comes from.
- `priority_source`: `prd` (default) when the source states the priority; `assumed` when it gives
  none and you chose one. Never present a chosen priority as the source's. `risk` is your
  judgement. SCOPE.md shows both to the owner.

## Example

```
{"kind":"requirement","as":"r5","source_ids":["R5"],"blocks":["prd#6e8f3aac@3db8bf3a"],"priority":"MUST","risk":"high","statement":"同一会议室的预订时间不能重叠"}
{"kind":"scenario","requirement":"@r5","title":"重叠预订被拒绝","negative":true,"layer":"integration"}
{"kind":"open","as":"q1","on":["@r5"],"text":"是否支持周期性预订？"}
{"kind":"assumption","covers":"@q1","text":"第一期不支持周期性预订"}
```
