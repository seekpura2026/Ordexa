# 评审请求：模型，第 3 轮（只核对第 2 轮发现是否真改好，以及这次改动过的行有没有带来新问题；第 2 轮结果在克隆的 construction/reviews/model-2/RESULT.json，改动用 git diff HEAD~1 看）

- role：package-auditor
- 审什么：模型（只用话术里“审模型时”那一段，不审整包）
- commit：8a246ea7e6d0b302d9a55640b9eb6c92bef21d86
- 干净克隆：/private/tmp/ordexa-d/review-model-3（已经在这个提交上；只在这里读，不改里面的文件）
- 原始资料：克隆里的 sources/
- 被审的文件：package/model.md；对照用：package/spec.md、package/requirements.json、package/decisions.json
- 只看上面这些；不看 /private/tmp/ordexa-d/ 下别的目录
- 结果写到：/private/tmp/ordexa-d/work/construction/reviews/model-3/RESULT.json
- 临时文件放：/private/tmp/ordexa-d/review-tmp/（不要写到 /tmp）
