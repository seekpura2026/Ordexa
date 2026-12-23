# Construction package template

This directory is a **skeleton**, not a completed package. Copy it to a project package root, then:

1. Put the PRD and related docs under `docs/prd/`, `docs/tech/`, `docs/api/` and register them with `checks/build_source_index.py` (PRD/TECH_DESIGN/API/ADR). Do not hand-write `ONEPACK_PLAN.json`; a non-legacy plan must be compiled by `checks/build_plan.py` with `compiler` source digests.
2. Build the source registry and admission round, then `checks/build_drafts.py init`; fill the five semantic drafts (PRD derivation, MODEL, PLAN_MAPPING, semantic owners, plan decisions) and promote them after independent review. `checks/build_plan.py --write` compiles the reviewed MODEL + `construction/PLAN_MAPPING.json` into `ONEPACK_PLAN.json` (`PLAN_BINDING_ONLY`).
3. Add shape-appropriate contracts (`CURRENT_SPEC/` or `contracts/current/` or docs contracts).
4. Generate the one-pack:

```bash
python3 -I checks/build_onepack.py --root . --write
python3 -I checks/onepack.py verify --root .
python3 -I checks/onepack.py status --root .
```

5. `onepack verify` must be `PASS` or `WARN` before handoff. All acceptance is `NOT_RUN` / `UNCOVERED`; that is the correct package-stage state, not a failure.
6. `python3 -I checks/onepack.py start START_00 --root .` generates the current START context. After the START, STOP and hand off. Declare `runtime_data_policy`, `provider_contract`, and (for UI) `ux_design_contract` before building; runtime mock/demo is forbidden, providers without credentials must fail closed, and UI needs design sources/tokens/components/baseline plus an optional-Skill decision.
7. Execution-layer checks (optional, not package gates): `scripts/mode_route.py` (mode lock), `scripts/evidence_check.py` (evidence/TDD), `scripts/verify_work.py` (convergence gaps), `scripts/review_check.py --strict` (two-stage independent review), `scripts/changes_check.py verify/archive` (change lifecycle), `scripts/change_control.py validate` (test/tooling/design revisions, as-built conformance, repair scopes, control-plane extensions), `scripts/execution_contract.py verify` (read-only case/branch projection), `scripts/trace_crosswalk.py validate` (imported-plan mapping), `scripts/impact_contract.py validate` (consumer impact vs schedule descendants), `scripts/fact_check.py validate` (execution facts), `scripts/native_inventory.py compare` (collection vs execution).

Optional/legacy:
- Historical packages are read-only: `onepack.py verify/status` can inspect old shapes, but there is no `audit_package.py` gate, no `legacy_migration.py` writer and no package-local legacy execution approval.
- The package gate is `onepack.py`; new packages compile from `EXECUTION/SOURCE_INDEX` through `build_plan.py` and `build_onepack.py`.

A template with placeholder values will not pass `onepack verify`. `PASS/WARN` is `LINT_ONLY` and never closes a Task/START/Release.
