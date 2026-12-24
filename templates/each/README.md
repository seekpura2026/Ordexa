# 模板怎么放

除 `each/` 外，路径和 `package/` 里一一对应，`init` 原样复制过去。JSON 模板是能通过格式检查的空壳，填好的例子在对应步骤的说明里；Markdown 模板的例子写在 `<!-- 例子 -->` 注释里，填完删掉。

选用 `starters/` 里现成的一套时，`commands.json` 和 `deploy.json` 用那套的，不用这里的。

`each/` 不复制。每页照 `each/page.md` 新建 `package/design/pages/P-xx.md`，每张卡照 `each/task.md` 新建 `package/tasks/T-xx.md`。`each/request.md` 是没有工具时手写评审请求用的。
