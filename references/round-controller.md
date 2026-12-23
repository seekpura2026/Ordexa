# Round Controller

`package_round.py` is a thin orchestrator, not a second state machine. One run
calls `build_plan`, `build_onepack`, `finalize --phase build`,
`team_audit prepare` and `onepack verify`, then writes only:

- `EXECUTION/ROUND_LEDGER.json`
- `EXECUTION/ROUND_STATE.json`

## Epoch and policy

Each round binds `plan_digest`, the current `source_round_digest`,
`host_inventory_digest` and `evidence_origin`. `run` requires `--write`; without
it no command runs and nothing is exported. Role timeouts are collected before
the first export, so a timed-out round cannot publish a provisional zip. A
final FAIL deletes the zip, `.sha256` and `.EXPORT.json`.

`export_package.py` reads both `ROUND_STATE.json` and the latest
`ROUND_LEDGER.json`: a newer FAIL wins, equal-round disagreement is refused,
and a final round's `epoch.plan_digest` must match the current plan. Audit gates
are archived under the round controller's current `R<n>` via
`team_audit.py verify --round R<n>`, never under the previous round.

`construction/ROUND_POLICY.json`
sets `max_rounds`, `max_attempts_per_finding` and `max_role_wait_seconds`.
Findings carry stable IDs and `OPEN/CLOSED/WAIVED`; a round cannot PASS with an
open finding. `max_role_wait_seconds` produces `ROLE_TIMEOUT` when audit roles
have not written receipts in time.

Task runs carry `epoch` and ordered `attempts[]`; abort marks the open attempt
ABORTED, a following begin keeps the epoch, and reopen increments both attempt
and review round. Audit findings are archived per round under
`EXECUTION/AUDIT_ROUNDS/`. Cross-role CONFIRMED/REFUTED splits require an
independent adjudicator in `EXECUTION/AUDIT_ADJUDICATIONS.json`.

See `references/team-audit.md` and `references/execution-contract.md`.

Cross-reference: Main plan §6 (M4); appendices B.1 and C.1. (`docs/specs/engineering-delivery-v6-fusion-upgrade-plan.md`, `...-upgrade-appendices.md`).
