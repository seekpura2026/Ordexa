# 文档索引与基线（{{PROJECT}}）

> 模板：填写项目实际文档、提交基线与证据位置；不得把模板占位符带入交付包。

## 文档索引

| 文档 | 用途 | 描述基线 | 维护/复核来源 |
| --- | --- | --- | --- |
| `README.md`（包顶层） | 状态、HEAD、验证结果、目录结构、复核命令与残余项 | `{{HEAD}}` | {{OWNER_README}} |
| `docs/README.md` | 本索引、基线与证据位置 | `{{HEAD}}` | {{OWNER_INDEX}} |
| `docs/UI-UX规格.md` | 角色/终端、设计 token、逐页面规格与覆盖双向验算 | `{{DOC_BASELINE_UI}}` | {{OWNER_UI}} |
| `docs/架构与工程合同.md` | 模块、数据模型、状态机、权限、接口、非功能、部署与追踪矩阵 | `{{DOC_BASELINE_ARCH}}` | {{OWNER_ARCH}} |
| `docs/独立审计报告.md` | 独立只读审计的正向核对、反向发现、结论与未核实项 | `{{DOC_BASELINE_AUDIT}}` | {{AUDITOR}} |
| `docs/整改与复验报告.md` | 发现 → 整改提交 → 测试/评审/L2 复验 → 残余项 | `{{DOC_BASELINE_REMEDIATION}}` | {{OWNER_REMEDIATION}} |

## 基线

- 最终 HEAD：`{{HEAD}}`（{{HEAD_SUBJECT}}）
- 代码与 L1 全量重跑点：`{{CODE_COMMIT}}`
- 最终全量测试：{{FINAL_TEST_SUMMARY}}
- 最终 L2 已签结论：{{FINAL_L2_SUMMARY}}
- 文档与代码差异：{{DOC_DRIFT_NOTE}}（哪些文档描述的是较早基线、原因与是否有意）

## 证据位置

| 证据 | 位置 | 说明 |
| --- | --- | --- |
| 真实浏览器旅程说明与测试 | `e2e/` | {{E2E_NOTE}} |
| 步骤截图 | `evidence/{{SCREENSHOT_GLOB}}` | {{SCREENSHOT_NOTE}} |
| axe-core 扫描结果 | `evidence/{{AXE_JSON_NAME}}` | serious / critical 必须为 0；{{AXE_NOTE}} |
| 最终测试输出 | `evidence/{{FINAL_TEST_FILE}}` | {{TEST_OUTPUT_NOTE}} |
| 旅程报告 | `evidence/{{JOURNEY_REPORT_NAME}}` | {{JOURNEY_NOTE}} |
| L2 已签结果与签名 | `evidence/l2/{{L2_JSON_NAME}}`、`{{L2_SIG_NAME}}` | {{L2_EVIDENCE_NOTE}} |
| L2 验证说明 | `VERIFY.md`（或 `evidence/l2/VERIFY.md`） | {{VERIFY_NOTE}} |
| 输入与导出 | `input/`、`export/` | {{INPUT_EXPORT_NOTE}} |

## 已知局限

- 环境与信任边界：{{ENV_LIMITS}}
- 未接入的外部系统或未验证的真实环境：{{UNVERIFIED_EXTERNAL}}
- 未覆盖的页面/状态/需求：{{UNCOVERED}}
- 其他遗留项：{{OTHER_LIMITS}}
