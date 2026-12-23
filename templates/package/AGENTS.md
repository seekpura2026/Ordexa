# Agent entry

Read `START_HERE.md` and `PACKAGE_INDEX.md`, then `PACKAGE_STATUS.json`, `state/STATE.json`, `EXECUTION/AUTHORIZATION.json`, and the current Task/START context linked from `PACKAGE_INDEX.md`. The trace index linked from `PACKAGE_INDEX.md` maps source clauses to Tasks and gates; `DOCUMENT_GRAPH.json` is the machine graph. Follow the engineering-delivery skill and this package's `EXECUTION/POLICY.json`. No authorization, no construction. `SPEC_POINTER.json` binds the governing spec version and digest; the spec itself stays with the skill and is not copied into this package.

Before planning, read `EXECUTION/MODE.json`; if absent, run `scripts/mode_route.py route --write` with the project facts. The mode is a package-level lock, not a per-task choice; default to `START_GATED + IN_PACKAGE + DELIVERY` and never silently downgrade to `SINGLE_MAINLINE`/`DEMO`.

When a canonical test, tooling, design zone/composite page, or control-plane command must legitimately change, use `EXECUTION/CHANGE_CONTROL.json` and run `python3 -I scripts/change_control.py validate --root .` (the template skeleton keeps the same file under `checks/`); do not patch the control plane ad hoc or overwrite accepted evidence. Every apply/amend/revision command needs a fail-closed negative self-test; fixtures must not swallow unexpected exceptions.

Before `start`/`dispatch`, complete the cognition gate for that START: `cognition brief → challenge → attest`. The receipt must be `RELIABLE` and bound to the current `plan_digest + brief_digest`; without it, the runner refuses. After context compaction or a plan/Task change, reload the brief and re-attest; a summary or a copied receipt is not cognition. The brief is a derived projection — the plan, Task capsules and contracts remain the truth.
