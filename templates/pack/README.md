# {{PROJECT}} · 完整开发包（{{PACK_NAME}}）

> 模板：复制为实际开发包后，替换全部 `{{...}}` 占位符并删除本说明。本目录只是模板，
> 不含项目业务内容，也没有任何已运行或已通过的验证结果；未实际运行的事实不得写成结果。

- 打包日期：{{DATE}}
- 最终交付仓库 HEAD：`{{HEAD}}`（{{HEAD_SUBJECT}}）
- 代码 / L1 全量重跑点：`{{CODE_COMMIT}}`（{{WHY_THIS_COMMIT}}；{{TEST_COUNT}} tests；{{TIMING_NOTES}}）
- 交付等级：**{{DELIVERY_LEVEL}}**（{{L2_SUMMARY}}；未配置 L2 时如实写“仅 L1，无 L2 结论”）
- Ordexa 状态：`State: {{STATE}} (profile {{PROFILE}})`，`{{DELIVERABLE_STATE}}`，最低等级 {{LOWEST_LEVEL}}
- 最终全量测试：`{{TEST_RESULT_LINE}}`（`evidence/{{FINAL_TEST_FILE}}`：{{CAPTURE_NOTES}}）
- 测试与评审摘要：{{REVIEW_SUMMARY}}

## 目录结构

```
{{PACK_NAME}}/
  README.md                        本文件
  input/                           {{INPUT_NOTE}}（PRD 与资料副本）
  export/                          {{EXPORT_NOTE}}（交付 zip / git bundle）
  docs/
    README.md                      文档索引、基线、证据位置与已知局限
    UI-UX规格.md                   角色/终端、设计 token、逐页面规格、页面覆盖双向验算
    架构与工程合同.md              模块/数据模型/状态机/权限/接口/非功能/部署/追踪矩阵
    独立审计报告.md                独立只读审计：正向核对、反向发现、复验与残余风险
    整改与复验报告.md              审计发现 → 整改提交 → 测试/评审/L2 复验 → 残余项
  e2e/                             真实浏览器核心旅程与运行说明
  evidence/
    README.md                      证据索引与关键值
    {{SCREENSHOTS_GLOB}}           真实浏览器步骤截图（PNG）
    {{AXE_JSON_NAME}}              axe-core 扫描 JSON（serious / critical = 0）
    {{JOURNEY_REPORT_NAME}}        旅程报告（步骤、断言、状态轨迹、错误）
    {{FINAL_TEST_FILE}}            最终全量测试输出
    l2/                            L2 已签结果 JSON + .sig、验证命令与 VERIFY.md
  VERIFY.md                        若 L2 结论不在 evidence/l2/VERIFY.md，则可放这里
```

## L2 结论与命令

- L2 结论：{{L2_CONCLUSION}}
- 已签结果与签名：`evidence/l2/{{L2_RESULT_JSON}}`、`evidence/l2/{{L2_RESULT_SIG}}`
- 验证者公钥 / allowed_signers / 指纹：`{{VERIFIER_KEY_PATH}}`、`{{ALLOWED_SIGNERS_PATH}}`、`{{KEY_FINGERPRINT}}`
- 复验命令（占位符替换为真实命令后才可声称结果）：

```sh
{{L2_VERIFY_COMMAND}}
```

- 任务级历史失败与 superseded 说明：{{TASK_LEVEL_HISTORY}}

## 如何复核（复核命令）

```sh
# 1) Ordexa 状态
{{ORDEXA_STATUS_COMMAND}}

# 2) 全量测试（项目声明的 Python 环境与依赖）
{{FULL_TEST_COMMAND}}

# 3) 真实浏览器核心旅程
{{E2E_COMMAND}}

# 4) L2 签名复验
{{L2_VERIFY_COMMAND}}

# 5) 解压交付导出
{{EXPORT_UNZIP_COMMAND}}

# 6) 完整开发包结构自检
python3 tools/check_pack.py {{PACK_DIR}}
```

## 已知残余与外部待验证项

- 残余整改项：{{OPEN_REMEDIATION_ITEMS}}
- 外部依赖 / 未在本地验证的环境：{{EXTERNAL_UNVERIFIED}}
- L2 与可信边界限制：{{TRUST_LIMITS}}
- 证据与提交的绑定说明：{{EVIDENCE_BASELINE_NOTE}}
