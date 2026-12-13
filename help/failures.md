# Failure classes (RED)

The tool classifies every failure from the plugin's report (exception type and missing module),
never from pytest's text output.

| class | when | RED |
|---|---|---|
| ASSERTION | `AssertionError` (a plain `assert`, `pytest.raises` not raised, …) | accepted |
| NOT_IMPLEMENTED | `NotImplementedError`; or an `ImportError`, `ModuleNotFoundError` or module `AttributeError` whose missing module maps into the task's `write_scope` (also at collection time) | accepted |
| MISSING_DEPENDENCY | import error for a module outside the write scope (an uninstalled package) | rejected (E09) |
| ERROR | anything else: `TypeError`, fixture errors, syntax errors | rejected (E09) |

A test that passes in RED is also E09: it would not prove the new code. So is a test whose own
body has no `assert`, `pytest.raises`/`pytest.warns` or `self.assert*`/`self.fail`: one import
error would otherwise make an empty test "fail" for every token. Assertions in helpers do not
count. Test strength beyond that remains a reviewer's job.

A missing module `calc.add` maps to `calc/add.py`, `calc/add/__init__.py`, `src/calc/add.py` or
`src/calc/add/__init__.py`; a missing package (`calc`) counts when the write scope lies inside it.

## When GREEN fails

S03 lists the tests that did not pass and how many of their repeats passed. Fix the code inside
the write scope, commit, and run green again. Changing tests now is E10: tests change only in RED.

## Runner problems

- D01: no passing canary (a throwaway failing test) is recorded for config `python` on this
  machine, or it was not reported as failed. Run `ordexa doctor`. If an interpreter with pytest
  exists, `ordexa init --python <path>`; if installing is allowed, a venv with pytest; otherwise
  ask the owner. Never install what the owner has not allowed. `next` warns until this is fixed.
- D02: pytest did not run or wrote no report. Check `<python> -m pytest --version`.
