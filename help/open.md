# OPEN items, conflicts, assumptions and owner answers (D-07)

- An OPEN (`"kind":"open"`) or conflict (`"kind":"conflict"`) hangs on requirements (`on`: IDs, a
  module name, or `"*"`, shown as 全部需求). Cite the source text that raises it with `blocks`.
  A source's open-questions section becomes one OPEN per question, each citing its block.
- A blocking OPEN or conflict (the default) blocks every task with a scenario of those
  requirements, or that lists one of them in `constrained_by`.
- To move on without an answer, propose an assumption that `covers` it (an OPEN, a conflict or a
  reference). It is listed on SCOPE.md; when the owner confirms the page it is confirmed and stops
  blocking. Never set an OPEN's status yourself (E15).

## Owner answers: always a decision with the owner's words

| The owner says… | Write |
|---|---|
| a full answer to Q-0001 | decision `closes: "Q-0001"`, `quote`, `text` |
| a partial answer | decision closing Q-0001, plus a new OPEN for what is still open |
| your assumption A-0001 is wrong | decision `overturns: ["A-0001"]`; affected tasks need a replan (`ordexa help plan`), DONE ones an amendment |
| A-0001 is nearly right | update A-0001's text, and a decision `amends: ["A-0001"]` (shown 按 D-xxxx 修改) |
| an extra detail for R-0002 | decision `on: ["R-0002"]` plus scenarios for it; the statement keeps the source text |
| "R-0003 is MUST" / "R-0003 is high risk" | update `priority` and `priority_source: "owner"` (clear `deferred` with null), or `risk` with `risk_source: "owner"`; plus a decision `on` it |
| "skip R-0004 for now" / "do it after all" / "drop it" | SHOULD/COULD: set or clear `deferred`; dropping (any priority): withdraw it (`ordexa help plan`); plus a decision `on` it |
| an interim answer for missing content | decision `on` the requirements; if the content is still missing, an assumption covering the reference |

Write an answer, an overturn or a correction (`amends`) in the same batch as the `replan` lines of the tasks it
affects and any new scenarios it asks for: then the owner confirms the scope once. A decision that
only `closes` an item needs no replan (with `on` it does). An assumption that covered the item is then
shown 已由 D-… 回答 beside the answer; when the answer differs from it, write `overturns` instead.
Withdrawing a requirement: see `ordexa help plan` (DONE holders take no `replan` line).

`quote` is required: the owner's exact words. Never record the owner's facts as your assumption.
Decisions are records, never withdrawn or edited; they may name entries withdrawn later. They are
recorded, not verified; SCOPE.md lists them under 负责人的决定.

```
{"kind":"decision","closes":"Q-0001","channel":"chat","quote":"教师可以借 10 本","text":"教师上限 10 本"}
```

## Two classes, append-only

A decision is `class: scope` (the default: it changes what is built, so it is on SCOPE.md and needs a
new confirmation) or `class: process` (how or when to work: "use SQLite", "stop here"). A process
decision has `task: "T-…"` or applies to the whole project, never `closes`, `overturns`, `amends`
or `on`, and stays off SCOPE.md. With `hold: true` it puts the task or project on HOLD: begin,
run, submit and close are refused and `next` shows the owner's words; add, plan and review still
work. A held task may gain scenarios, but cannot be withdrawn, lose scenarios or narrow its write
scope; its scenarios change only by withdrawal with their requirement. No other task may take a
scenario of the held work unless it already held that requirement (a release in the batch counts).
A later decision of the same class with `corrects: "D-…"` replaces one (its closes, overturns, on
and hold become void; marked 已被 D-… 更正). Release a HOLD with a process decision that `corrects` it and has `hold: false`.
To fix the wording of an OPEN item, update its `text`; to undo an answer, correct the decision.

```
{"kind":"decision","class":"process","task":"T-0003","hold":true,"channel":"chat","quote":"先停一下","text":"pause T-0003"}
```

BLOCKED is automatic: `ordexa verify` lists blocked tasks (O04) and waiting ones (O06).
