# Domain packs

One pack per START/domain, under `CURRENT_SPEC/domains/<domain>/`.

Minimum shape:

```text
README.md / acceptance.md / manifest.json / read_models.json
openapi.yaml (+ entities.json, events.ts, permissions.yaml)   # API/backend pack
routes.yaml (+ components.yaml, states.yaml, content.json, tokens.json)  # UI pack
verification.yaml / release.yaml (+ entities/events/permissions/read_models)  # release/verification pack
REVIEW_A.md / REVIEW_B.md       # human-readable independent review
REVIEW_A.json / REVIEW_B.json   # machine findings; gate input
FIX_MAP.json                    # P0/P1 -> change -> recheck
RECHECK_A.json / RECHECK_B.json # focused recheck after fixes
acceptance.json                 # case -> statement -> positive/negative/readback
```

Rules:

- Builder writes only its own directory; Integrator updates registry/traceability.
- Every write command has idempotency, owner, permission, errors and a read-back.
- Every pack declares its tasks/statements; the union across packs must be exactly the Task set and PRD statement set, with no duplicates.
- `REVIEW_A` is product/business/UX; `REVIEW_B` is engineering/security/data; Builder never self-reviews.
- Each P0/P1 finding must be `CLOSED` with `fix_ref` + `recheck_ref`; prose-only review is `legacy_bootstrap` (migration only).
- New packages run `audit_domains.py --no-legacy` and strict lint; `OWNERSHIP.json` declares one writer per fact and write operations carry `x-write-authority`.
- `DRAFT`/`REVIEWED` is not `CURRENT`/`IMPLEMENTED`; no runtime evidence means no implementation claim.
- L3.6 machine gate: `python3 -I checks/audit_domains.py --root . --write`; only `PASS/WARN` with no P0/P1 may proceed. The output is `EXECUTION/DOMAIN_GATE.json`.
