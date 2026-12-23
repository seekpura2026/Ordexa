# L2 验证说明（{{PROJECT}}）

> 模板：填写实际验证结论；可在包顶层 `VERIFY.md` 或 `evidence/l2/VERIFY.md` 交付（二者之一非空即可）。
> 未实际发生的验证不得写入；签名必须来自验证者，不得手写或伪造。

## 验证对象与基线

- 验证提交（HEAD / 代码重跑点）：`{{COMMIT}}`
- 验证者来源 / 版本 / 公钥指纹：`{{VERIFIER_VERSION}}` / `{{PUBLIC_KEY_FINGERPRINT}}`
- 被验证的已签结果：`evidence/l2/{{L2_RESULT_JSON}}`、`{{L2_RESULT_SIG}}`
- allowed_signers：`{{ALLOWED_SIGNERS_PATH}}`；验证者公钥：`{{VERIFIER_PUB_PATH}}`

## 验证命令

```sh
{{VERIFY_COMMAND}}
```

- 期望输出 / 结果：{{VERIFY_OUTPUT_SUMMARY}}
- 结果摘要（suite/task/audit 的 outcome、verdict、通过/失败/缺失令牌）：{{VERIFY_RESULT_SUMMARY}}

## 历史与任务级失败说明

- 任务级历史失败及 superseded 处理：{{TASK_LEVEL_HISTORY}}
- 结论时效性：本结论只对上述提交与内容键有效；HEAD 变化后需重新验证。{{STALENESS_NOTE}}

## 限制与未核实项

- 信任边界（单用户 sudo、无外部强锚等）：{{TRUST_LIMITS}}
- 未验证的环境 / 外部服务 / 流程：{{UNVERIFIED_ITEMS}}
- 与最终交付提交的差异：{{HEAD_DIFF_NOTE}}
