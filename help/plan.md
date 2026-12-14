# Tasks, plan and checks

After the scope is confirmed, group scenarios into tasks. Every scenario belongs to exactly
one task (E04); dependencies must not form a cycle (E03).

```
{"kind":"task","as":"t1","outcome":"Librarians register books","scenarios":["SC-0001"],"write_scope":["src/catalog/"]}
{"kind":"task","outcome":"Readers borrow books within the limit","scenarios":["SC-0002"],"write_scope":["src/loans/"],"depends_on":["@t1"]}
```

- `outcome`: what works when the task is done, in user terms.
- `write_scope`: project-relative paths the task may change (no `..`).
- `test_support`: fixtures and helpers the task's tests may add.
- `risk` is derived: the highest risk of the requirements whose scenarios the task holds
  (`constrained_by` does not count). A high-risk task needs a fresh-session review (E16);
  a high-risk requirement's scenarios run at least 3 times. The task's own `risk` may only raise it (lower is I02).

`ordexa plan` checks E01-E06 and E15, then writes `plan/SCOPE.md` and one card per task,
`plan/tasks/T-xxxx.md`, in dependency order. A card shows order, dependencies, write scope,
scenarios with tokens and their effective layer, env and repeat (（默认） when defaulted), the
requirements it serves, the OPEN items, conflicts, references, assumptions and decisions that
affect it, and why it is BLOCKED or WAITING when the ledger says so. Cards never show progress:
`ordexa next` does.

`ordexa plan --check` recomputes every view and reports E14 for any difference: the ledger,
config or a source changed since the last plan, or a view was edited by hand. Fix by running
`ordexa plan` again (or `ordexa intake add` first for a changed source).

## Replanning

The tool writes each task's **basis** when the task is created and at each replan: its requirements
(statement, deferral), its scenarios (titles), the assumptions on those requirements' items (text,
overturned or not) and the scope decisions on them, with their corrections. When an element changes
or a new decision touches it, the task is BLOCKED (needs replan) and the reason names what changed.
Replan with a note on what changed, or why nothing needs to:

```
{"id":"T-0002","replan":"loans now need a librarian's approval; added SC-0007"}
```

`replan` is accepted only while the basis is stale; the card then shows the note and the basis
before and after. A batch that edits a stale task (or changes its basis and edits it) needs `replan`
on that line (I02). A task's own changes (its scenarios, constraints, write scope) update only those
elements. Tasks written after a change are not blocked by it. Nobody reviews an ordinary replan in P1.

## Withdrawing and retiring

Withdraw a task that is not DONE with `{"id":"T-0003","withdrawn":true,"withdrawn_reason":"…"}`; it
cannot be undone, and a WITHDRAWN task refuses every command. Give its scenarios to a new task: the
old task's non-self rejections and test changes go with them. When a requirement is withdrawn or
deferred, withdraw its scenarios in the same batch and add a `replan` line for every task that is not
DONE and holds them (DONE tasks take none). A withdrawn requirement also needs exclusions for its blocks
(E05), and its OPEN items, conflicts and references, with the assumptions covering them, withdrawn or
pointed at another requirement, in the same batch; a deferred one keeps its blocks and needs no
exclusion. Withdrawn scenarios cannot be restored. Their tokens retire: not inventoried, not run, and a
DONE task stays DONE. A task left without a live scenario cannot begin; `next` asks to withdraw it.

An open rejection or test change freezes a task's scenarios and write scope until a counting
approval answers it; meanwhile edit, add, or withdraw or defer one with its requirement. To split
it, withdraw the whole task.

A DONE task and the scenarios it holds are read-only (I02). To change its behaviour, withdraw its old
scenarios, then write new scenarios and a new task. A task's risk never drops below its risk at begin,
or the begin risk of a task it took over (the card says 开工时).

When the project is PLANNED, `ordexa next` names the first ready task; see `ordexa help build`.
