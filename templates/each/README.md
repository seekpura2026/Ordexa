# 模板怎么放

除 `each/` 外，路径和 `package/` 里一一对应，`init` 原样复制过去。JSON 模板是能通过格式检查的空壳，填好的例子在对应步骤的说明里；Markdown 模板的例子写在 `<!-- 例子 -->` 注释里，填完删掉。选用 `starters/` 里现成的一套时，`commands.json` 和 `deploy.json` 用那套的。

`each/` 是填好的样子，不复制，用到哪份照哪份新建；用 `cp` 抄的，先改成可写（skill 可能是只读的）：

| 样子 | 存成 | 什么时候写 |
|---|---|---|
| `page.md` | `package/design/pages/P-xx.md` | 每页一份 |
| `task.md` | `package/tasks/T-xx.md` | 每张卡一份 |
| `examples/request.json` | `package/examples/<表名>.json` | 每张要有样例的表一份 |
| `modules.json` | `package/modules.json` | 只有大包 |
| `migration.md` | `package/design/migration.md` | 要从老系统搬数据 |
| `method.md` | `package/methods/<名字>.md` | 有需要专业判断的功能 |
