# Source of truth

Priority:
1. Current user authorization
2. Confirmed PRD / business truth
3. Confirmed decisions
4. Current chain plan
5. Task capsule
6. Derived views

`EXECUTION/STATE.json` is the only mutable state source. `PACKAGE_STATUS.json`, `STARTS.md`, `EXECUTION/RUN_STATE.json`, and `docs/states/*` are views generated from it. A conflict is written to `CONFLICTS.md` and stops work.
