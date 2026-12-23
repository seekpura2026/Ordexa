# v6 Source Bundle

The source bundle is the only admission layer. `PRD_INDEX` and
`TECH_DESIGN_INDEX` are derived, in-memory views; the disk ledger is
`EXECUTION/SOURCE_INDEX/<source_id>.json`.

## Files

- `EXECUTION/SOURCE_INDEX/<source_id>.json` — one canonical index per source, with sections, blocks, statements, locators and statement class.
- `EXECUTION/SOURCE_REGISTRY.json` — schema v6: mode (`PRD_ONLY`, `TECH_DESIGN_ONLY`, `DUAL`, `MULTI_SOURCE`), package scope, per-source version/authority/supersedes/retention/index_ref/status/digest, `current_round`, conflicts.
- `EXECUTION/INTAKE_REVIEWS/<round>-<source>.json` — independent review receipt bound to the source index content digest.
- `EXECUTION/INTAKE_ROUNDS/<round>.json` — admitted/rejected round with source/index digests, review refs and conflicts.
- `EXECUTION/SOURCE_CONVERSIONS/<source>.json` — conversion receipt for PDF/DOC/DOCX/HTML/XLSX; direct reads are rejected.
- `EXECUTION/SOURCE_REGISTRY.json.conflicts` — winner/resolution/owner/adjudicator; OPEN conflicts never enter an admitted registry. `EXECUTION/SOURCE_CONFLICTS.json` is an optional mirror; any OPEN row there is a P1 at `onepack verify`.

## Order

1. `build_source_index.py --print-digest` / `--print-review-template` for every source; an independent reviewer writes the four-field review JSON; then `--write --review-ref <ref> --review <review.json>`. Descriptive TECH_DESIGN/API use `--print-assignments` and re-freeze with `--assignments`.
2. `source_registry_v6.py --write`.
3. Independent `intake_rounds.py` review + `--write`.
4. `build_drafts.py init` and semantic promotion.

## Admission invariants (v6.1.3)

- `mode` is derived from the PRESENT kind set, not declared: `{PRD}`=PRD_ONLY, `{TECH_DESIGN}`=TECH_DESIGN_ONLY, `{PRD,TECH_DESIGN}`=DUAL, PRD plus any other set=MULTI_SOURCE. A TD-only package may carry API/ADR supplements.
- The current ADMITTED round must cover exactly the registry's PRESENT sources. Adding/removing a source requires a new round; an old round is not evidence for the new set.
- A review file is bound to its `source_id`; replacing a review under another source fails.
- `SOURCE_INDEX.review.content_digest` must equal the index's canonical content digest. Use `build_source_index.py --print-digest`, have the reviewer sign that digest, then rebuild.
- `--write` preserves admitted source metadata/dimensions and rejects a malformed index instead of dropping it.
- PRD+TECH_DESIGN always needs `SOURCE_BINDINGS` (DUAL or MULTI), not only DUAL.

`build_plan.py` consumes only canonical `SOURCE_INDEX`; `build_source_index.plan_view()`
is the in-memory adapter for PRD/TECH_DESIGN gates. `gspec.py` binds the admitted
round, registry, indexes, reviews, derivation, bindings and plan bytes into
`EXECUTION/GATES/SPEC.json`. See `references/prd-intake.md` and
`references/spec-alignment.md`.

Cross-reference: Main plan §5.1–5.3; appendices A.5 and K.2. (`docs/specs/engineering-delivery-v6-fusion-upgrade-plan.md`, `...-upgrade-appendices.md`).
