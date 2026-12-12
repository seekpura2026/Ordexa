# Scenario tokens

Every scenario has a token: SC-0012 has `SC_0012` (see the task card). A test carries a token in one
of two ways:

```python
def test_overlap_rejected__SC_0012():          # name ends with __SC_0012
    ...

@pytest.mark.sc("SC-0012")                      # or the marker
def test_overlap_rejected():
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
