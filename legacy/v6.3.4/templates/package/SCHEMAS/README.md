# SCHEMAS/

本模板实际提供：

- `evidence.schema.json`
- `state.schema.json`
- `authorization.schema.json`
- `task.schema.json`
- `receipt.schema.json`
- `release.schema.json`
- `blocker.schema.json`
- `handoff.schema.json`
- `ux_gates.schema.json`
- `prd_index.schema.json`
- `review.schema.json` — `REVIEW_A/B.json` finding 级评审
- `recheck.schema.json` — `RECHECK_A/B.json` 聚焦复审
- `fix-map.schema.json` — P1 → change → recheck
- `domain-gate.schema.json` — `EXECUTION/DOMAIN_GATE.json`
- `ownership.schema.json` — `EXECUTION/OWNERSHIP.json` 单一写主
- `acceptance.schema.json` — 域包 `acceptance.json` 的 case/oracle 映射

`EXECUTION/HANDOFF.json` 是机读 handoff；`HANDOFF.md` 是视图。

规则：
- Schema 只校验结构/枚举/必填，不证明运行或业务正确。
- `checks/audit_package.py` 在 `jsonschema` 可用时实际加载这些 schema；不可用时输出 `SCHEMA_VALIDATION_NOT_RUN`。
- Schema 通过仍是 `STATIC`，不能关闭 Task/START/Release。
- Schema 与模板 JSON 同步更新；字段变更需记录 impact。
