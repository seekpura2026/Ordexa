# Migration to v6

v6 is a clean cut, not an in-place upgrade.

## Historical packages

- Packages produced by v5.x or earlier are **read-only evidence**. Do not edit,
  regenerate, patch in place or use them as v6 acceptance input.
- v6 does not migrate `PRD_INDEX`/`TECH_DESIGN_INDEX`, old `RUNTIME_CONTRACT`
  branches, `PLAN_MIGRATION` v1 records or legacy state shapes.
- A new delivery starts from a fresh package root and the v6 chain in
  `references/source-bundle.md`.

## What replaces what

| Old | v6 |
|---|---|
| `PRD_INDEX` / `TECH_DESIGN_INDEX` write paths | `EXECUTION/SOURCE_INDEX/<source>.json` |
| `source` registry v2/v3 | `SOURCE_REGISTRY` v6 with `current_round` |
| hand-written plan | DRAFT → independent semantic review → promote |
| finalize/state as the only ledger | `ROUND_LEDGER` + task/run state owned by tools |
| EVIDENCE-only TDD | `tdd_git_mode=DIFF_GUARD` (baseline optional) |
| fixture/local evidence in release | `evidence_origin=PRODUCT` only |
| dispatch context prose | `state/packets/<start>.json` + `RUN_PROTOCOL.md` |

## Rollback

v6 has no `round_controller` or `release_certifications` switch; round and
release gates are always on. `tdd_git_mode=PHASE_CHAIN` is not implemented in
v6 (DIFF_GUARD is the shipped mode). Do not restore LEGACY formats; revert the
v6 commit instead.
