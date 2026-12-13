# Building a task

One task at a time. Status comes from run records in git (`refs/ordexa/runs/`), never from a file
you can edit. `ordexa next` always names the step.

```
TODO → ACTIVE → RED_OK → GREEN_OK → [REFACTOR_OK] → L1_OK → DONE@L1（自验证）
```

1. Scenario details: every scenario of the task needs `given`, `when`, `then`
   (`{"id":"SC-0001","given":"…","when":"…","then":"…"}` in `ordexa.batch.jsonl`, then
   `ordexa add --from ordexa.batch.jsonl` and `ordexa plan`).
2. `ordexa begin T-0001`: needs PLANNED, a ready task (not BLOCKED, dependencies DONE), a fully
   clean tree, ledger and views included (E12), and a passing runner canary for config `python`
   (it runs one if none is recorded; D01 otherwise). Records the base commit.
3. Write one failing test per scenario token (see `ordexa help tokens`). Commit only test,
   test-support and config files (E08). `ordexa run red`: every test must fail with ASSERTION or
   NOT_IMPLEMENTED and contain its own assert (E09), and the inventory must match (E07).
4. Implement. Commit only `src` inside the task's `write_scope` (E10). `ordexa run green`: every test
   passes; a scenario with `repeat: 3` must pass 3 times, each in a fresh process.
   Defaults: `repeat` is 3 for scenarios of high-risk requirements, otherwise 1; `env` is `fake`.
   Cards show the effective values, marked （默认） when defaulted.
5. Optional: refactor `src`, commit, `ordexa run refactor` (same rules as green).
6. Commit the ledger and views (`git add .ordexa plan`, `git commit`), then `ordexa submit T-0001`:
   L1, a rerun in a clean extract of the commit (`ordexa help evidence`).
7. High-risk task (`risk: high`): a review, ideally by a fresh session:
   `ordexa review task T-0001 --verdict approve --channel chat --by fresh-session --quote "<words>"`.
   `--by` is `self` or `fresh-session`; P1 stores both as self-reported (recorded, not verified).
   The review should check test strength: the runner does not judge it. Without an approving review
   close fails (E16). Commit the ledger afterwards (the review is written to `.ordexa/`).
8. `ordexa close T-0001`: needs L1_OK (E16), a fully clean tree (E12), no code commits after L1, then
   reruns the scenarios of every DONE task plus this one; any failure is E23.

## File classes (config `classes`)

| class | default patterns | may change in |
|---|---|---|
| test | `tests/**/test_*.py`, `**/*_test.py` | RED |
| test-support | other files under `tests/` | RED |
| config | `conftest.py`, `pytest.ini`, `pyproject.toml`, `setup.cfg`, `tox.ini`, `requirements*.txt`, lock files | RED |
| src | everything else | GREEN / REFACTOR, inside `write_scope` only |

`.ordexa/` and `plan/` are the tool's: the commit protocol ignores them. E12 allows them to be
uncommitted during `run`, but `begin`, `submit` and `close` need them committed.

## Interpreter

The tool runs `<python> -m pytest` with its own plugin; `python` comes from config
(`ordexa init --python <path>`). `ordexa doctor` checks it; when pytest is missing it lists the
options in order: an existing interpreter with pytest, a venv (only if installing is allowed),
or asking the owner. Each run is isolated to its run root (`ordexa help evidence`): set import
paths with pytest's `pythonpath` ini option, not PYTHONPATH. You never type the pytest command.
A BLOCKED or waiting task cannot begin, run or close.
