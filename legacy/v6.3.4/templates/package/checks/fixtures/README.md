# Fixtures

`run_fixtures.py` now contains only the shipped v6 helper probes: postcondition
readback, DB assertions, a11y URL matching, views, evidence history, close
receipt and `SOURCE_INDEX_REQUIRED`. The 19 legacy `audit_package.py` negative
cases were removed with the clean cut; historical packages are read-only and
are not a second execution model.

`test_source_v6.py`, `test_remediation_v6.py` and `verify_skill.py` cover the
v6 source/draft/G-SPEC/round/audit/execution chain.
