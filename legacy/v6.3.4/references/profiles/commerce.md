# Profile: commerce / multi-party private commerce

Use when the source describes consumers, merchants, store managers/staff,
membership/Plus, points, commissions, settlement, supply, orders and external
providers.

## Required ledger roots

The planner must find or declare an owner for each root present in the PRD:

- `commission` / attribution / accrual
- `settlement` / merchant payable / management fee
- `points` / membership / entitlement / benefits
- `supply` / inventory / offer / SKU
- `consent` / relationship / messaging suppression
- `provider` / capability routing / usage ledger
- `order` / payment / refund / fulfillment
- `identity` / organization / permission scope

If the PRD uses different names, map them explicitly. Do not merge commission
with settlement or points with entitlement to make the count smaller.

## Required UX sources

- Experience/UXE chapters and the page/IA/component/state sections.
- Consumer mini-program, store-manager/staff mini-program and PC, merchant PC,
  platform PC: each surface has real routes/states.
- A11y/keyboard/touch/reflow/visual review for mobile and PC surfaces.

## Required production obligations

- Real payment/refund Provider receipts.
- Real logistics/fulfillment and cross-merchant parcels.
- Plus annual/period entitlement delivery.
- Provider callbacks, retries and unknown-result recovery.
- Privacy withdrawal, disaster recovery, operator audit and real user journeys
  (the PC-1249 class of MUSTs).

## Provider split

One external provider per Task when credentials, callbacks, rate limits,
sandbox or failure recovery are independent. Sharing a provider framework is
allowed only when the Task is one observable capability; "five providers in one
Task" is a P1.

## Release order

`LOCAL_FRESH → MIGRATION_RECOVERY → STAGING_FULL → RC_INDEPENDENT → RELEASE →
PRODUCTION_SMOKE`; the release record is produced once, consumed by production,
and production requires an independent authorization grant.
