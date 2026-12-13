# Tasks, plan and checks

After the scope is confirmed, group scenarios into tasks. Every scenario belongs to exactly
one task (E04); dependencies must not form a cycle (E03).

```
{"kind":"task","as":"t1","outcome":"Librarians register books","scenarios":["SC-0001"],"write_scope":["src/catalog/"]}
{"kind":"task","outcome":"Readers borrow books within the limit","scenarios":["SC-0002"],"write_scope":["src/loans/"],"depends_on":["@t1"],"risk":"high"}
```

- `outcome`: what works when the task is done, in user terms.
- `write_scope`: project-relative paths the task may change (no `..`).
- `test_support`: fixtures and helpers the task's tests may add.
- `risk: high` marks tasks that need an approving review before close (E16).

`ordexa plan` checks E01-E06 and E15, then writes `plan/SCOPE.md` and one card per task,
`plan/tasks/T-xxxx.md`, in dependency order. A card shows order, dependencies, write scope,
scenarios with tokens and their effective layer, env and repeat (（默认） when defaulted), the
requirements it serves, the OPEN items, conflicts, references, assumptions and decisions that
affect it, and why it is BLOCKED or WAITING when the ledger says so. Cards never show progress:
`ordexa next` does.

`ordexa plan --check` recomputes every view and reports E14 for any difference: the ledger,
config or a source changed since the last plan, or a view was edited by hand. Fix by running
`ordexa plan` again (or `ordexa intake add` first for a changed source).

When the project is PLANNED, `ordexa next` names the first ready task; see `ordexa help build`.
