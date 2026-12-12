# Verify: blocking rules and observations

`ordexa verify` runs every blocking rule that applies and prints observations.
`ordexa verify --quick` checks only the ledger (no sources, no views, no observations).
At most 30 findings per code are shown; `ordexa verify --all` shows every finding.
Exit code 1 means at least one blocking finding.

## Blocking rules in this version

| Code | Checks |
|---|---|
| E01 | every reference exists and has the right kind |
| E02 | IDs and scenario tokens are unique |
| E03 | task dependencies have no cycle |
| E04 | once tasks exist, each scenario is in exactly one task |
| E05 | each source block is cited by a requirement or excluded |
| E06 | each MUST requirement has a scenario |
| E14 | plan views match their recomputation; sources match intake |
| E15 | a closed OPEN has a closing decision |

E07-E13 and E16 are listed by `ordexa help` and arrive with building in P1b.

## Observations (not blocking)

O01 requirement counts by priority; O02 SHOULD/COULD without scenarios; O03 every
exclusion with its reason; O04 BLOCKED tasks and why; O05 requirements citing changed blocks;
O06 tasks WAITING on a blocked dependency. The last lines summarise "N blocked, M waiting on blocked".
Reviewers go through observations; they never stop a command.

## Other codes

I01 invalid JSON line; I02 invalid field or value; I03 invalid command line;
P01 path outside the project or through a symlink; S01 command not available in this state;
S02 project lock held (`.ordexa/lock`).
