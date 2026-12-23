# Semantic Drafts

Drafts separate extraction from interpretation. The machine can create a
skeleton; only an independent semantic review can promote it.

## Lifecycle

`construction/DRAFTS/<draft>.json` + `.missing.json` are written by
`build_drafts.py init`. Five drafts exist: `prd-derivation`, `model`,
`plan-mapping`, `semantic-owners`, `plan-decisions`. Each starts `DRAFT` and
carries placeholders and explicit missing inputs.

A review lives at `EXECUTION/SEMANTIC_REVIEWS/<draft>.json`, binds the draft
`content_digest`, and must be `INDEPENDENT_AGENT` or `HUMAN`; self-review is
rejected. `build_drafts.py promote` requires a passing review, matching digest,
no placeholders/missing inputs and no TBD/PLACEHOLDER/AUTO-DRAFT text. It writes
the formal plan path and archives the draft under `construction/DRAFT_ARCHIVE/`.

`build_plan.py` rejects any remaining DRAFT or `PLAN_MAPPING.status=DRAFT`
(`PLAN_DRAFT_REJECTED`). See `references/prd-derivation.md`,
`references/semantic-planning.md` and `references/package-model.md`.

Cross-reference: Main plan §5.4–5.5; appendices A.6 and B.1. (`docs/specs/engineering-delivery-v6-fusion-upgrade-plan.md`, `...-upgrade-appendices.md`).
