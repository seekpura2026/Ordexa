# MODEL templates

Copy these schemas into a package `MODEL/` directory and fill them from the reviewed business/technical model. Use `checks/model_check.py` to validate; do not generate objects/transactions from Task IDs. See `references/model-first-construction.md`.

- `APPLICABILITY.json` (schema `applicability.schema.json`) is the single REQUIRED/N/A decision per section (`objects`, `transactions`, `roles`, `journeys`, `pages`, `providers`, `ledger`). Every N/A needs a factual reason, `source_refs`, and an independent review. `objects`/`transactions` are always REQUIRED when the model is REQUIRED; a commerce model also requires `roles` and `ledger`; commerce cannot be NOT_APPLICABLE.
- The remaining `*.json` files are the normative model sources. `MODEL/COGNITION.json` is derived by `model_index.py`; never edit it by hand.
- `model_check.py` consumes `APPLICABILITY.json`; `build_plan.py`, `build_onepack.py` and `onepack verify` consume the same decision.
- A hardened `pages.json` page also carries the 11 UX fields in `UX_PAGE_FIELDS` (`surface` … `component_refs`), an eight-state `state_contract`, and a `gate` with `task_id/command/oracle/required_artifacts/actor/viewport/axe/keyboard/touch` plus the three page artifacts. UI models also need `MODEL/components.json` and `MODEL/tokens.json`.
