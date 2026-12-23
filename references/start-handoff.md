# START Packet and Handoff

A START is dispatched as a fixed packet, not a paraphrase of the plan.

## Files

- `state/packets/<start>.json` — objective, task_ids, read_first, write_scope,
  test_scope, acceptance, evidence_commands, stop_boundary, cognition_receipt
  (runtime `PENDING` when no receipt) and `packet_digest`.
- `RUN_PROTOCOL.md` — human-readable projection of the same packet.
- `state/contexts/<start>.md` — START context; task contexts remain per Task.

`onepack dispatch <start> --write` requires authorization, cognition, legal and
G-SPEC admission; it writes the packet and protocol. `onepack start` refuses a
missing/stale G-SPEC (`GSPEC_MISSING/GSPEC_STALE/GSPEC_BYPASS`), missing replay
(`REPLAY_REQUIRED`) and any closed dependency. `export_package.py` includes
`state/packets/**/*.json` and `RUN_PROTOCOL.md` in the control plane, so a cold
unzip can generate START context without borrowing the skill directory.

See `references/cognition-gate.md`, `references/package-contract.md` and
`references/execution-contract.md`.

Cross-reference: Main plan §6 (M4-5) and §7; appendices K.2. (`docs/specs/engineering-delivery-v6-fusion-upgrade-plan.md`, `...-upgrade-appendices.md`).
