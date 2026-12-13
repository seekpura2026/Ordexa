# Building a task

One task at a time. Status comes from the run records in git (`refs/ordexa/runs/`) whose commit is
on HEAD's history, never from a file you can edit. `ordexa next` always names the step; every
refusal prints commands that work now. After GREEN you can go back at any time: `ordexa help rework`.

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
   test-support and config files: from the last run to HEAD there may be no src change (E08).
   `ordexa run red`: every new or changed test must fail with ASSERTION or NOT_IMPLEMENTED and
   contain its own assert (E09), and the inventory must match (E07). Tests committed before begin
   are fine: RED may run on the begin commit.
4. Implement. From the last ok RED to HEAD only write-scope src may change (E10). `ordexa run green`:
   every test passes; a scenario with `repeat: 3` must pass 3 times, each in a fresh process.
   Defaults: `repeat` is 3 for scenarios of high-risk requirements, otherwise 1; `env` is `fake`.
   Effective repeat = max(given, that default); lowering it or downgrading env/layer after begin
   is a review trigger. Cards mark defaulted values （默认）.
5. Optional: refactor `src`, commit, `ordexa run refactor` (same rules as green).
6. Commit everything, then `ordexa submit T-0001`: HEAD may differ from the last GREEN/REFACTOR only
   in files that do not count, in the same environment; L1 reruns on a clean checkout of HEAD
   (`ordexa help evidence`).
7. A task with a review trigger (`ordexa help rework`) needs a counting approval: `next` writes the
   review package and prints `ordexa review task T-0001 --verdict approve|reject --channel chat
   --by fresh-session --commit <L1 commit> --quote "<words>"`. `--by` is `self`, `fresh-session` or `owner`;
   all are self-reported in P1; self reviews never count. The reviewer judges test
   strength: the runner does not. Commit the ledger afterwards.
8. `ordexa close T-0001`: needs L1_OK and the approval (E16), a fully clean tree (E12), HEAD equal to
   L1 up to files that do not count; then reruns, in a clean checkout of HEAD, the scenarios of every
   DONE task plus this one (E23). `next` names the path for each E23 case.

## File classes (config `classes`)

Matched in this order; `begin` records them and the task is checked with what it recorded
(`ordexa init --classes <file.json>` with e.g. `{"test-support": ["tests/**", "data/**"]}` changes
them for tasks begun later).

| class | default patterns | may change in |
|---|---|---|
| config | `conftest.py`, `pytest.ini`, `pyproject.toml`, `setup.cfg`, `tox.ini`, `requirements*.txt`, lock files, `.gitignore`, `.gitattributes` | RED |
| test | `**/test_*.py`, `**/*_test.py` (also in packages) | RED |
| test-support | other files under any `tests/`, `fixtures/**`, `testdata/**`, `test_data/**` | RED |
| src | any task's write scope | GREEN / REFACTOR, own write scope only |
| src | everything else | GREEN / REFACTOR, inside `write_scope` only |

Files that do not count: tool files (`.ordexa/`, `plan/SCOPE.md`, `plan/tasks/`), and registered sources
(everything else counts, docs included). The commit protocol ignores them; `run` allows them uncommitted; `begin`, `submit` and
`close` need everything committed.

## Interpreter

The tool runs `<python> -m pytest` with its own plugin (config `python`; `ordexa doctor` checks it
and lists the options when pytest is missing). Set import paths with pytest's `pythonpath` ini
option, not PYTHONPATH. A BLOCKED or waiting task cannot begin, run, submit or close.
