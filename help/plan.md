# Tasks, plan and checks

After the scope is confirmed, group scenarios into tasks. Every scenario belongs to exactly
one task (E04); dependencies must not form a cycle (E03).

```
{"kind":"task","as":"t1","outcome":"Admins manage rooms","scenarios":["SC-0001"],"write_scope":["src/rooms/"]}
{"kind":"task","outcome":"Booking","scenarios":["SC-0002"],"write_scope":["src/booking/"],"depends_on":["@t1"],"risk":"high"}
```

- `outcome`: what works when the task is done, in user terms.
- `write_scope`: project-relative paths the task may change (no `..`).
- `test_support`: fixtures and helpers the task's tests may add.
- `risk: high` marks tasks that need their own review (P1b).

`ordexa plan` checks E01-E06 and E15, then writes `plan/SCOPE.md` and one card per task,
`plan/tasks/T-xxxx.md`, in dependency order. A card shows status (TODO or BLOCKED and why),
order, dependencies, write scope, scenarios with tokens, the requirements it serves, and the OPEN
items, references and assumptions that affect it. Status is TODO, BLOCKED, or WAITING (a
dependency is blocked); the first ready task named by `ordexa next` is TODO with no dependencies.

`ordexa plan --check` recomputes every view and reports E14 for any difference: the ledger,
config or a source changed since the last plan, or a view was edited by hand. Fix by running
`ordexa plan` again (or `ordexa intake add` first for a changed source).

When the project is PLANNED, `ordexa next` names the first ready task. Building it
(`begin`, `run`, `submit`, `close`) arrives in P1b.
