# 从这里开始：〔产品名〕

这是一份施工包。照着它，从空目录做到能部署的系统。你不需要别的背景。

**产品**：〔一两句话：谁用，做成什么事〕
**从哪进来用**：〔`surfaces.json` 里每个面一句：谁，怎么打开〕
**技术**：〔框架、组件库、数据库、版本；没有的不写〕
**本机要有**：git、Python 3.9 以上、〔用得到的：Node 版本、包管理器、Docker、Playwright 浏览器〕

## 开始，或接着做

在本文件所在的目录运行：

```bash
python3 package/tool/ordexa.py next
```

它说现在在哪、下一步做什么、读哪一节、做完运行什么。照做，再运行 `next`，直到它说完成。中途断了，重新运行 `next` 就接得上。

## 怎么分工

- **你是总管。** `S-0` 和它后面的样板块，你自己从头做到尾；要开几路的，等它的评审没有 `must`、第一次部署演练过了再开。这份计划有〔24〕张卡，后面〔开 3 路：`next` 会说开哪几块，每块派一个新会话，派工单全文发给它；谁先合完，接着开下一块。有路开着时，你只管开、合、派评审、改包，不写业务代码。怎么开见 `package/guide/7-lines.md`，排班在 `package/LINES.md` ／ 不开路：你自己一张接一张做，上下文快满了才把一块业务派给新会话，话术 `package/roles/implementer.md`〕。
- **评审和终审**：必须是没参与过的新会话，做的人不评自己。`review`、`audit` 写出几份请求就派几个，话术由请求点名。能放后台就放后台跑，你照 `next` 接着做下一张卡，不干等。
- 派活时只填话术里 `〔 〕` 的路径，其余原样发出。
- 开不了新会话时，不开路，自己一张一张做，评审也分开做，并在 `README.md` 里写明“评审不是独立会话做的”。

## 规矩

1. 没有先失败的测试，不写业务代码。
2. `package/` 是合同。要改就走 `package/guide/6-change.md`，不直接动。
3. `construction/log.jsonl` 和运行记录由工具写，不手改。工具拦人时改内容，不改工具。
4. 没跑就写没跑，模拟的就写模拟。
5. 过了就做下一步，不停下来问“要不要继续”。

只有三种情况找负责人：缺只有负责人才能给的东西；一个决定会改变产品范围；要上线、花钱、做收不回来的事。遇到了也先做不受影响的部分。

## 包里有什么

| 要找 | 看 |
|---|---|
| 负责人的原话 | `package/sources/` |
| 谁从哪进来用、在哪几种宽度看、哪些没跑 | `package/surfaces.json` |
| 产品怎么用、每条规则的数值 | `package/spec.md` |
| 状态、权限、旅程 | `package/model.md` |
| 每页长什么样 | `package/design/pages/`、`package/demo/index.html` |
| 样板页的代码和图、招牌，照它做（没有页面就删掉这行） | `package/design/look/` |
| 原型的图，样板没做到的页照它（没有原型就删掉这行） | `package/design/proto/` |
| 颜色、组件 | `package/design/system.md`、`tokens.css` |
| 架构、库表、接口、外部服务 | `package/design/architecture.md`、`data.sql`、`api.json`、`external.md` |
| 要做的卡、要证明的行为 | `package/plan.json`、`package/tasks/`、`package/acceptance.json` |
| 谁等谁、哪几块能同时做、每块的派工单 | `package/LINES.md`、`package/lines/` |
| 一张卡或一块业务的全部行为、接口、库表 | 运行 `python3 package/tool/ordexa.py show T-05`（或 `show U-02`） |
| 为什么这样定，还有什么等答复 | `package/DECISIONS.md`、`package/decisions.json` |

几处说法不一样时：数值以 `spec.md` 为准，条件、状态、权限以 `model.md` 为准，界面上的字以页面文件为准，接口以 `api.json` 为准；然后走 `6-change.md` 改成一致。

**特别注意**：〔这个项目最容易做错的一两件事，带数值；没有就删掉这行〕
