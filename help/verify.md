# Verify: blocking rules and observations

`ordexa verify` runs every blocking rule that applies and prints observations.
`ordexa verify --quick` checks only the ledger. At most 30 findings per code show; `--all` shows all.
Exit code 1 means at least one blocking finding.

## Blocking rules in this version

| Code | Checks |
|---|---|
| E01 | every reference exists and has the right kind (decisions may name withdrawn entries) |
| E02 | IDs and scenario tokens are unique |
| E03 | task dependencies have no cycle |
| E04 | once tasks exist, each scenario is in exactly one task |
| E05 | each source block is cited (requirement, reference, OPEN, conflict) or excluded; no citation is stale |
| E06 | each requirement has a scenario, or is a deferred SHOULD/COULD without one |
| E14 | plan views match their recomputation; sources match intake |
| E15 | a closed OPEN or conflict has a closing decision |
| E18 | no review or confirmation carries `verified: true` |
| E19 | a DONE task's basis changed outside an amendment (`begin` refuses too); once all tasks are DONE, an amendment no full rerun covers |
| E21 | the profile and verifier are the ones amendments set (or init) |

Building rules, checked by `begin`, `run`, `submit` and `close` (`ordexa help build`):
E07 inventory, E08 RED only tests/config, E09 RED proves a failure, E10 GREEN only src in scope,
E11 L1 reproduction, E12 clean tree where required (also sources at review scope), E13 version range, E16 level and reviews at close, E17 DONE tests changed without a test revision,
E23 regression at close, E22 the milestone rerun (`close <M>`), E20 the export. Last line: the delivery status.

## Observations (not blocking)

O01 requirement counts by priority; O03 every exclusion with its reason; O04 BLOCKED, REOPENED and STALE tasks and
why; O05 requirements citing changed blocks (re-anchored, moved, deleted or heading renamed); O06 tasks WAITING on a blocked dependency; O08
rewritten statements; O10 a common omission possibly missing with no disposition, or a lapsed one,
plus lines for `na` counts, `covered_by` without a source, `na` on a question the sources now
mention, and entries whose question left the list (`ordexa help omissions`); O11 a priority or risk set by the owner (`priority_source` or `risk_source`
owner) with no scope decision `on` that requirement. The last lines summarise "N blocked, M waiting on blocked".
O09 (in `verify`, `next` and the review package): mandatory observations of a BUILDING task, each
with a key for `review task --dispose <key>=<disposition>`:
`hook:<hook>@<origin>` (project file, outside file, or code without a file such as `<string>`; the
real stdlib and site-packages do not count), `autouse:<fixture>@<origin>` (from a conftest or plugin;
autouse fixtures in test modules and classes count like `setUp`),
`patched:<module>:<name>@<file>` (a pytest function replaced from a project file),
`replaced:<module>:<name>@<file>` (a function or class a write-scope module defines now refers to
something else: another file's function, a builtin, a partial; class members too, with staticmethods,
classmethods, properties and nested classes; its own decorators, reassignments and imports do
not count). Limit (T47): a method of a module-level instance or a function in a registry dict, replaced
from a conftest before the first GREEN attempt, is not seen; after it, that code is a test change (E16),
`missing-test-function:<token>` and `two-tokens:<test>`. Hooks are found at run time and
compared with the last passing close; hooks that cannot change results (`pytest_addoption`,
`pytest_configure`, `pytest_report_header`, `pytest_terminal_summary`, `pytest_unconfigure`) are
only recorded. Quote keys with spaces in the shell.
Reviewers go through observations; they never stop a command.

## Other codes

I01 invalid JSON line; I02 invalid field or value; I03 invalid command line;
P01 path outside the project or through a symlink; S01 command not available in this state;
S02 project lock held (`.ordexa/lock`); S03 GREEN/REFACTOR tests failed; D01 runner canary failed;
D02 pytest could not run. O07: a test carries a token that is not in the ledger (printed by run).
