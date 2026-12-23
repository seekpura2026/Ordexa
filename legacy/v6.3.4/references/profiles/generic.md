# Profile: generic

Default when no domain profile is declared. The same five semantic artifacts
are required; only the vocabulary is derived from the PRD.

## Ledger roots

Declare one owner per canonical write root that appears in the plan. Typical
roots: identity, configuration, domain aggregate, ledger/accounting, event
outbox, provider/integration, migration.

If the PRD has money/state/entitlement semantics, treat them as ledgers even if
the words differ.

## UX sources

Use the PRD's page/IA/component/state chapters. If the PRD has no page model,
record a factual N/A per surface; do not invent routes.

## Production obligations

Bind MUSTs that explicitly require production (real users, real money, real
providers, disaster recovery) to a production gate. If the PRD does not define
production, record the limitation; do not claim production.

## Release

Use the same order as commerce when release/deployment is in scope. If release
is not in scope, record a factual N/A and do not add release gates.
