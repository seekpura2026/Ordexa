# Scenario tokens

Every scenario has a token: SC-0012 has `SC_0012` (see the task card). A test carries a token in one
of two ways:

```python
def test_sixth_loan_rejected__SC_0012():          # name ends with __SC_0012
    ...

@pytest.mark.sc("SC-0012")                      # or the marker
def test_sixth_loan_rejected():
    ...
```

The marker is registered by the Ordexa plugin; you do not need to declare it.

## Inventory (E07)

For `run red`, `run green`, `run refactor`, `submit` and `close`, the tool collects the tests and
checks, for every token of the task:

- exactly one test carries it (none, or two tests with one token, is E07);
- that test is not marked `skip`, `skipif` or `xfail`, and does not skip at run time;
- it actually executed.

Only the task's tests are run, by node ID. A test with a token that is not in the ledger is an
observation (O07): it is reported and not run. Parametrised tests count once per parameter, so
give a parametrised scenario test one token only if it has one case.

A test file that fails to import (for example the module under test does not exist yet) is read
with Python's `ast` module, so its tokens are still found; see `ordexa help failures`.

## Test identity

A test's identity is taken from the test pytest actually collected: its code object (without name
and docstring), defaults, parameters (also class-level) and markers; a parametrized test is one
test. Each scenario test file also gets a digest of its code outside those tests (helpers,
constants), so changing a helper is a test change too. Renaming a test or rewording its docstring
is not a change. Runs record the identities; the
next RED compares against them (`ordexa help rework`), and every passing close records those of all
DONE tasks so a later task cannot change them unnoticed.

## What the runner proves

Only this: each scenario has exactly one test, it ran, and it had the expected outcome (failed in
RED with an accepted class and its own assertion; passed in GREEN, every repeat). It does not
judge whether the test is strong. High-risk tasks need a review that checks test strength.
