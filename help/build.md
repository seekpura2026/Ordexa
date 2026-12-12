# Building a task

One task at a time. Status comes from run records in git (`refs/ordexa/runs/`), never from a file
you can edit. `ordexa next` always names the step.

```
TODO → ACTIVE → RED_OK → GREEN_OK → [REFACTOR_OK] → L1_OK → DONE@L1（自验证）
```

1. Scenario details: every scenario of the task needs `given`, `when`, `then`
   (`{"id":"SC-0001","given":"…","when":"…","then":"…"}` in `ordexa.batch.jsonl`, then
   `ordexa add --from ordexa.batch.jsonl` and `ordexa plan`).
2. `ordexa begin T-0001`: needs PLANNED, a ready task (not BLOCKED, dependencies DONE) and a clean
   tree (E12). Records the base commit.
3. Write one failing test per scenario token (see `ordexa help tokens`). Commit only test,
   test-support and config files (E08). `ordexa run red`: every test must fail with ASSERTION or
   NOT_IMPLEMENTED (E09), and the inventory must match (E07).
4. Implement. Commit only `src` inside the task's `write_scope` (E10). `ordexa run green`: every test
   passes; a scenario with `repeat: 3` must pass 3 times, each in a fresh process.
5. Optional: refactor `src`, commit, `ordexa run refactor` (same rules as green).
6. `ordexa submit T-0001`: L1, a rerun in a clean extract of the commit (`ordexa help evidence`).
7. High-risk task (`risk: high`): a review, ideally by a fresh session:
   `ordexa review task T-0001 --verdict approve --channel chat --by fresh-session --quote "<words>"`.
   Without an approving review close fails (E16). Reviews are recorded, not verified.
8. `ordexa close T-0001`: needs L1_OK (E16), a clean tree (E12), no commits after L1, then reruns the
   scenarios of every DONE task plus this one; any failure is E23.

## File classes (config `classes`)

| class | default patterns | may change in |
|---|---|---|
| test | `tests/**/test_*.py`, `**/*_test.py` | RED |
| test-support | other files under `tests/` | RED |
| config | `conftest.py`, `pytest.ini`, `pyproject.toml`, `setup.cfg`, `tox.ini`, `requirements*.txt`, lock files | RED |
| src | everything else | GREEN / REFACTOR, inside `write_scope` only |

`.ordexa/` and `plan/` are the tool's and are ignored by the protocol and by E12.

## Interpreter

The tool runs `<python> -m pytest` with its own plugin; `python` comes from config
(`ordexa init --python .venv/bin/python`). You never type the pytest command yourself.
A BLOCKED or waiting task cannot begin, run or close.
