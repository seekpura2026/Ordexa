# Rework: after GREEN, when tests or code must change

There is no rework state or command. After the first GREEN attempt you may run red or green again
at any time until DONE; progress is the last passing run on HEAD's history. A passing run after L1
voids L1 (submit again); a failing run changes nothing, but its unrun changes block submit and close.

| You changed… | Run | Notes |
|---|---|---|
| src only | `ordexa run green` | E10 checks the interval from the last ok RED |
| tests, test-support or config | commit them, `ordexa run red` | a test change: the task needs a review |
| both, mixed | park one side (`git restore --source=<commit> --staged --worktree -- <files>`, commit), run the other, `git revert --no-edit HEAD`, run again | `next` and the error print the exact commands |

## What RED requires

The required set is every test that is new or changed since the last ok RED: its own AST (not its
name or docstring) and what runs around it (the fixtures it resolves to, setup/teardown, TestCase
overrides). Each must fail on HEAD (new: ASSERTION or NOT_IMPLEMENTED; changed: ASSERTION
only), or:

- **counterexample**: when the code already passes the stronger test, commit a wrong implementation
  on a side branch that changes only write-scope src (`git checkout -b cx`, edit, commit,
  `git checkout <your branch>`), then `ordexa run red --against <commit>` (repeatable). It counts when
  the new test fails with ASSERTION on it and the old test (the test side of the last ok RED)
  passes on it. A `pytest.raises` that is not raised is ASSERTION; an assert inside src is not.
  The commit is kept under `refs/ordexa/against/`. Whether it is the wrong implementation a reviewer
  meant, the tool cannot judge: counterexamples are a review trigger.
- **`--unproven <token>`**: for a changed accepted test that cannot be shown stronger (a tidy-up, a
  loosened over-strict assertion). It is listed for the reviewer. New tests cannot use it.

Moving a fixture unchanged into conftest.py changes what its tests resolve to: a proof or
`--unproven` and a review. New code used only by new tests is no change.

## Review triggers and the package

A task needs a counting approval before close when it has any of: high risk, a test change, a
counterexample, a mandatory observation (a result-changing hook new since the last close, test function not
found, one test with two tokens), a downgrade of env/layer/repeat after begin, a flaky L1 or close (复跑先败后过: an L1 that failed and
later passed, a close that failed on the task's own tests), a cross-task fix, a non-self rejection,
runs off HEAD's history, grafted history, or a DONE task's test or a shared test-side file
(test-support, conftest, pytest config, other tasks' tests) with code deleted or changed since the
last close (by AST; additions, `.gitignore` and dependency files do not count).
`next`, the package and `close` list the same triggers; new result-changing code that only the close
rerun shows stops close and becomes a trigger. An approval is refused when the triggers differ from
the package's (rerun `ordexa next` for a new package).

At that step `ordexa next` writes `.ordexa/local/review/<T>.md` (git-ignored): the L1 commit, its
diff against begin and the test files not in it, the triggers, test changes before and after, counterexample diffs, the
`--unproven` list, scenario details changed after begin, the open rejection and the flaky
records, and the DONE tests and shared test side since the last close. Scenarios a reviewer asks for need
the owner's confirmation. Record the reviewer's words:

```
ordexa review task T-0001 --verdict approve|reject --channel chat --by fresh-session \
  --commit <L1 commit> --quote "<their words>" [--answers RV-0007] [--dispose <observation>=<disposition>]
```

It counts when it is `--by fresh-session` or `--by owner`, `--commit` differs from the L1 commit only in files that
do not count, it answers the last non-self rejection (`--answers`), and every mandatory observation
has a `--dispose`. Self reviews never count; a self rejection creates no obligation. After a rejection
you may rework or ask for another review; both records stay.
