# Failure classes (RED)

The tool classifies every failure from the plugin's report (exception type and missing module),
never from pytest's text output.

| class | when | RED |
|---|---|---|
| ASSERTION | `AssertionError` or pytest's `Failed` (`assert`, `pytest.raises`/`warns` not raised, `pytest.fail`, unittest `self.assert*`, assertion helpers and libraries), when the innermost frame from a project file is not in a src file (stdlib and site-packages frames are skipped); also an exception of the wrong type escaping `pytest.raises`/`warns` or `assertRaises` | accepted |
| NOT_IMPLEMENTED | `NotImplementedError`; or an `ImportError`, `ModuleNotFoundError` or module `AttributeError` whose missing module maps into the task's `write_scope` (also at collection time) | accepted |
| MISSING_DEPENDENCY | import error for a module outside the write scope (an uninstalled package) | rejected (E09) |
| ERROR | anything else: `TypeError`, other exceptions in fixtures, syntax errors, and an AssertionError raised in src (an assertion failing in a fixture or helper counts as ASSERTION) | rejected (E09) |

A changed accepted test accepts only ASSERTION (importing a new name proves nothing). A required
test that passes in RED is E09 unless a counterexample beats it or it is a changed test declared
`--unproven` (`ordexa help rework`). Each scenario test's own body also needs an assertion: `assert`,
`pytest.raises`/`pytest.warns`/`pytest.fail`, `self.fail`, a library call named `assert*` or
`expect*` (`self.assertEqual`, `assert_that(x)`, `expect(x).to_be(5)`), or a call to a project helper
(in the test file or a test-side module) whose own body holds one of these (`check_sum(...)`); otherwise one import error would make an empty test "fail".
A test function the tool cannot find statically (inherited, generated) is not blocked: it becomes
a mandatory observation for the reviewer. Test strength beyond that remains a reviewer's job.
The milestone review (`ordexa help milestone`) shows two signals that refuse nothing: an ASSERTION that failed
outside the test function (fixture, teardown, import, helper), and a task that went green with no src change. A
test whose own function asserts too little, on a task that changed src, carries no signal; any src change, even a
comment, silences the second one.

A missing module `calc.add` maps to `calc/add.py`, `calc/add/__init__.py`, `src/calc/add.py` or
`src/calc/add/__init__.py`; a missing package (`calc`) counts when the write scope lies inside it.

## When GREEN fails

S03 lists the tests that did not pass and how many of their repeats passed. Fix the code inside
the write scope, commit, and run green again; if the code needs a new module outside the write
scope, widen the scope with an `add` line that lists the whole new scope, then `ordexa plan`:
`{"id":"T-0001","write_scope":["src/app/cart.py","src/app/tax/"]}` (a package folder ends in `/`).
A missing module that is a package to install is the owner's call (S2-U7): never install it yourself.
If the test itself is wrong: change the test, commit, run red (needs a review); tests change only in RED (E10).

## Runner problems

- D01: no passing canary (a throwaway failing test) is recorded for config `python` on this
  machine, or it was not reported as failed. Run `ordexa doctor`. If an interpreter with pytest
  exists, `ordexa init --python <path>`; if installing is allowed, a venv with pytest; otherwise
  ask the owner. Never install what the owner has not allowed. `next` warns until this is fixed.
  A canary reported as `::test_canary` points to a temp folder pytest cannot map: set
  `ordexa init --tmp <a folder in or beside the project>`.
- D02: pytest did not run or wrote no report. Check `<python> -m pytest --version`.
