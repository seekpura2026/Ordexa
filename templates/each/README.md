# 模板怎么放

除 `each/` 外，路径和 `package/` 里一一对应，`init` 原样复制过去。JSON 模板是能通过格式检查的空壳，填好的例子在对应步骤的说明里；Markdown 模板的例子写在 `<!-- 例子 -->` 注释里，填完删掉。

`each/` 不复制。每页照 `each/page.md` 新建 `package/design/pages/P-xx.md`，每张卡照 `each/task.md` 新建 `package/tasks/T-xx.md`。
