# Ledger and batches

Write a batch file (one JSON object per line), then `ordexa add --from ordexa.batch.jsonl`.
The batch file sits at the project root; `init` puts it in `.gitignore`.
Never edit `.ordexa/` (except a quote file in `.ordexa/local/`) or `plan/` by hand. The batch is
all-or-nothing; every error is listed with its batch line (up to 50): fix them all, run `add` again.

- New entries need `"kind"`. The tool assigns IDs; do not invent them.
- `"as": "name"` gives an entry an alias that any other line of **the same batch file** (before or
  after it) uses as `"@name"`. Aliases do not survive the batch: later, use the IDs printed by `add` or
  `ordexa add --list <kind>`.
- `"id": "R-0003"` updates the listed fields; the kind follows from the ID. `null` clears an
  optional field (`{"id":"R-0003","deferred":null}`).
- `{"id": "R-0003", "withdrawn": true}` withdraws an entry (never a decision).
- `"module": "loans"` files the entry under `.ordexa/ledger/loans/` (default: first module).

## Kinds and fields (* = required)

| kind | ID | fields |
|---|---|---|
| requirement | R- | statement*, priority* (MUST/SHOULD/COULD), priority_source (prd/assumed/owner), source_ids, blocks, risk (low/normal/high), risk_source (agent/owner), deferred (reason; SHOULD/COULD only) |
| scenario | SC- | requirement*, title*, layer (unit/integration/e2e; required for MUST), negative, env (default fake), repeat (default 3 for a high-risk requirement, else 1), given, when, then, withdrawn |
| task | T- | outcome*, write_scope*, scenarios, depends_on, test_support, risk, constrained_by, replan, withdrawn, withdrawn_reason |
| open | Q- | on*, text*, blocks, blocking (default true) |
| conflict | C- | on*, text*, blocks, blocking (default true) |
| assumption | A- | covers* (OPEN, conflict or reference IDs), text* |
| decision | D- | text*, channel* (chat/document), quote* (owner's words), closes, overturns, amends, on, class (scope/process), task, hold, corrects |
| reference | RF- | text*, target*, on, blocks, blocking (default false), status (MISSING/PROVIDED) |
| external | X- | text*, for, status (NOT_CONFIGURED/SANDBOX/LIVE_VERIFIED), deferred |
| exclusion | EX- | reason*, and heading (ID from `intake blocks`) or block |

`on` takes requirement IDs, a module name, or `"*"` (the whole project). Defaults are shown on
the task cards, marked （默认）.

## Writing requirements

- `statement`: copy the source's words; never translate. It is compared with the cited
  blocks, without labels such as "MUST R1：" or "OPEN Q1：". Units are sentences
  (split at 。！？；!?;) of paragraphs and list items, and cells of table rows (number-only cells are
  optional). SCOPE.md marks a statement （节选） when it starts or ends inside a unit (the sentence is
  shown), （另引） when a cited block gives none of its units (the block is listed), and （改写） when it is
  not a substring at all (the original is shown). Marks never block.
- `source_ids`: the labels the source gives its requirements (`R5`, `LIB-07`). If it gives none,
  use the section number of the heading the text sits under (`3.2`). Never invent labels.
- `priority_source`: `prd` when the source states the priority, `assumed` when you chose one,
  `owner` when the owner set it in a review.
- Every requirement gets a scenario, unless it is a SHOULD/COULD the owner should defer: write
  `deferred` with a reason. The owner decides on the scope page.

## Example (library book loans)

```
{"kind":"requirement","as":"r1","source_ids":["L3"],"blocks":["prd#5b1c0a2e@9f3d4c21"],"priority":"MUST","statement":"每位读者最多同时借阅 5 本书。"}
{"kind":"scenario","requirement":"@r1","title":"借第 6 本时被拒绝","negative":true,"layer":"unit"}
{"kind":"requirement","source_ids":["L9"],"blocks":["prd#5b1c0a2e@0c7e11a8"],"priority":"COULD","statement":"读者可以导出借阅历史。","deferred":"第一期不做导出"}
{"kind":"open","as":"q1","on":["@r1"],"blocks":["prd#7a42d9e0@41b2f6c3"],"text":"教师读者的上限是否不同？"}
{"kind":"assumption","covers":"@q1","text":"第一期所有读者上限相同"}
```
