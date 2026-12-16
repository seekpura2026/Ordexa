# Amendments: changing finished work

A DONE task, the scenarios it holds, its basis, the accepted tests of DONE tasks and the profile
change only through an amendment. TODO and in-progress tasks never need one: their `replan` lines
stay as in `ordexa help plan`. `add` refuses a batch that touches a DONE task and prints the line
to add.

## Propose, read, apply

Add one line to the batch, next to the edits:

```
{"kind":"amendment","reason":"owner: loans up to 10 (D-0009)"}
```

Optional fields: `reopen` (DONE tasks to reopen whatever changed), `tasks` (a reason per DONE
task: `{"T-0003":"its fixture asserts the old limit"}`), `tests` (E17 keys) and `profile`.
A `replan` line on a DONE task is refused: put its words in `tasks`.

`ordexa amend propose --from ordexa.batch.jsonl` checks the batch on a copy and prints what it
reopens, marks STALE, replans and should be checked (candidates), each with a reason. Read it, then
`ordexa amend apply` writes the batch and an Amendment record (AM-). A proposal lapses when the
ledger, any task's state or the batch file changes; to drop it, change or delete the batch file.

## REOPENED

A DONE task whose scenarios changed (requirement, given/when/then, negative, layer, env, repeat,
token, or a scenario moved in), or that an amendment lists in `reopen`, is REOPENED: not done, so
tasks depending on it wait. `ordexa begin` takes it back at RED_OK with the identities of its last
close. Before `submit` and `close`, one RED since the re-entry must prove every changed scenario:
its test fails on HEAD, a counterexample beats it, or `ordexa run red --unproven <token>` declares
it (a test change: a review). A RED passes when no test changed since the last close. Triggers
from the first life come back, so most re-closes need a review.

## STALE and the rerun

A DONE task whose description or basis changed, a begun task depending on a REOPENED one, and
the owners of revised tests are STALE: shown by `verify` (O04), never blocking. A close reruns
every DONE scenario; an amendment is covered once a passing close reran every task it reopened.
A milestone close reruns the whole suite and covers it; delivery needs every amendment covered (E19).

## Rejections and reverts

A DONE task a fresh session or the owner rejects stays DONE; `next` gives the amendment with
`reopen` and the rejection as its reason. The re-close needs an approval with `--answers`.
Reverting the changed fields with `add` (allowed while REOPENED) makes the task DONE again and
STALE until a close reruns it; an explicit `reopen` stays until the task closes again.

## The rules

- E19: a DONE task's basis changed without an amendment (`begin` refuses): one amendment line. A
  source edit under a DONE task ("R-0004 (source text: “old” → “new”)") goes in the coverage step's
  batch: the re-point lines and the amendment line, then `amend propose` and `amend apply`.
- E17: a later task changed accepted tests of DONE tasks, a shared fixture or test config: an
  amendment with `"tests":[<the keys E17 prints>]`, then a review.
- E21: the profile in config differs from the amendments: an amendment with `profile`; apply
  writes the config.

DEMO (only if the owner asks): `{"kind":"amendment","reason":"<why>","profile":"DEMO"}`. The scope page names the
profile, so the owner confirms it again. Switching back (`"profile":"DELIVERY"`) must list in `reopen` every task
closed under DEMO; the refusal prints the full line. Uncovered blocks (E05) must be covered first.

Limits: a hand-edited Amendment record or close record is not detected; a declared test key is not
bound to its content, so a second change to it stays visible only as a review trigger.
