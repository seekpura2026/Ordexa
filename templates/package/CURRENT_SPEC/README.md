# CURRENT_SPEC

Add only the contracts required by `EXECUTION/SHAPE.json` (OpenAPI, entities, status machines, permissions, routes, components, tokens, states, content, prototype_refs, ai, device, data, domain, cli/sdk, sql). Each file records `authoritative|generated|design_evidence`, `source`, and `source_digest`. `prototype_refs` is design evidence only; if the source is not retained, use `INPUTS.retention=NOT_RETAINED` + `EXTERNAL_EPHEMERAL`, not a fake local contract. Do not use `sql/reference` as a migration input.
