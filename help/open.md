# OPEN items, assumptions and decisions (D-07)

- An OPEN (`"kind":"open"`) hangs on requirements (`on`: IDs, a module name, or `"*"` for the
  whole project; SCOPE.md shows `"*"` as 全部需求). A blocking OPEN (the default)
  blocks every task that owns a scenario of those requirements, or lists one of them in
  `constrained_by` (use that for cross-cutting requirements such as "all endpoints need login").
- To move on without an answer, propose an assumption: `{"kind":"assumption","covers":"Q-0001","text":"..."}`
  (`covers` may be a list when one assumption answers several OPEN items).
  It appears on SCOPE.md; when the owner confirms the scope, the assumption is confirmed
  and the tasks are no longer blocked.
- To close an OPEN, write a decision: `{"kind":"decision","closes":"Q-0001","channel":"chat",
  "text":"...","quote":"<owner's words>"}`. Do not set an OPEN's status yourself (E15).
  Chat decisions are recorded, not verified.
- If the answer contradicts an assumption, add `"overturns":["A-0001"]` to the decision.
  The affected tasks become BLOCKED. Replan them (update scenarios or tasks as needed), then
  update each task with `"replanned_for":["D-0002"]`.
- BLOCKED is automatic: `ordexa verify` lists blocked tasks (O04) and task cards show why.
  A task whose dependency is blocked (directly or further up) is WAITING (O06).
- A blocking `reference` with status MISSING blocks like an OPEN (see `ordexa help references`).
- Non-blocking OPEN items (`"blocking": false`) are listed but block nothing.
