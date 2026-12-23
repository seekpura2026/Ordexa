# 证据索引（{{PROJECT}}）

> 模板说明：本文件只定义证据清单与格式要求；模板目录中没有任何已完成的结果、截图或签名。
> 所有证据必须由实际运行产生并绑定提交 `{{HEAD}}`；不得伪造、改写或补造证据。

## 必需证据

| 证据类型 | 文件约定 | 要求 | 生成方式 |
| --- | --- | --- | --- |
| 浏览器步骤截图 | `evidence/*.png`（至少 1 张，建议 `step-NN-*.png`） | 非空；来自真实 Chromium 运行 | `{{SCREENSHOT_COMMAND}}` |
| axe-core 扫描 | `evidence/axe-results.json`（或 `axe*.json`） | 可解析 JSON；serious = 0 且 critical = 0；可用 `summary.serious` / `summary.critical`，或逐扫描 `counts` / `violations` | `{{AXE_COMMAND}}` |
| 旅程报告 | `evidence/{{JOURNEY_REPORT_NAME}}` | 步骤、断言、状态轨迹、错误、耗时 | `{{E2E_COMMAND}}` |
| 最终测试输出 | 文件名含 `pytest` 或 `test` 的 `.txt`/`.log`，如 `evidence/final-pytest.txt` | 非空；来自最终全量测试实际输出 | `{{FULL_TEST_COMMAND}}` |
| L2 已签结果 | `evidence/l2/*.json` + 配对 `*.sig`（如 `suite-result.json.sig`） | JSON 与签名文件均非空；签名由验证者产生 | 验证者 `serve` 签名 / 复制已签结果 |
| L2 验证说明 | `evidence/l2/VERIFY.md` 或包顶层 `VERIFY.md` | 非空；写明验证命令、指纹、结果、历史与限制 | 按 `VERIFY.md` 模板填写 |

## 建议证据

| 证据 | 约定位置 | 说明 |
| --- | --- | --- |
| 文档索引 | `evidence/README.md` | 本文件（按实际文件更新） |
| 部署/宿主机冒烟 | `evidence/compose-smoke.md` | 仅宿主发布证据；L2 离线容器不能运行需 Docker/外网的冒烟 |
| 导出样例 | `evidence/*.csv` 等 | 真实下载/导出文件；说明数据区间 |
| L2 历史与日志 | `evidence/l2/results.log.line`、`allowed_signers`、`verifier.pub` | 说明验签方式与来源 |

## axe 结果字段约定

- 推荐汇总结构：`summary.serious` 与 `summary.critical` 为数字（必须为 0）。
- 也可直接使用逐扫描的 `counts.serious` / `counts.critical`，或 `violations` 列表中
  `impact` 为 `serious` / `critical` 的条目数（必须为 0）。
- 多文件 `axe*.json` 中任何一个出现 serious/critical > 0 或不可解析，都会被 `check_pack.py` 报 FAIL。

## L2 结果字段约定

- 结果 JSON 应包含 `kind`（`suite` / `task` / `audit`）、`outcome`、`commit`、`key` 等由验证者
  实际签名的字段；`check_pack.py` 只检查可解析性与 outcome 是否合理（异常会给出 WARN），
  不验证签名真实性或与 HEAD 的绑定。
- 配对的 `.sig` 命名可为 `<name>.json.sig` 或 `<name>.sig`；必须非空。

## 重跑与复核

```sh
{{EVIDENCE_REGEN_COMMAND}}
```

- 证据绑定说明：{{EVIDENCE_BASELINE_NOTE}}
- 未采集 / 未核实的证据：{{EVIDENCE_GAPS}}
