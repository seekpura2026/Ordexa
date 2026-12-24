# 第 2 步：双轴探索

写：`package/explore/product.md`、`technical.md`、`compare.json`；更新 `requirements.json`、`decisions.json`。

目的是找出资料没想到的事。所以两个会话只看原始资料，不看你第 1 步的结果，也不看对方的结果。看过就会顺着写，查不出漏。

## 做

1. **隔开两份工作区。**

   ```bash
   mkdir -p /tmp/explore-product /tmp/explore-tech
   cp -R <工作目录>/sources /tmp/explore-product/
   cp -R <工作目录>/sources /tmp/explore-tech/
   ```

2. **派两个新会话**，话术是 `<skill>/roles/product-explorer.md` 和 `<skill>/roles/tech-explorer.md`，可以同时跑。话术规定每条发现带编号：产品的是 `产01`，技术的是 `技01`。
3. **原样收回**：两份结果复制成 `package/explore/product.md` 和 `technical.md`，不改字。太空泛（没有具体对象、动作、数值）就换一个新会话重做，不要自己补。看看结果末尾“打开过的文件”，读了资料目录以外的项目文件也要重做。
4. **逐条比**，写进 `compare.json`。两份里的每个编号至少出现一次，写在 `what` 的开头。两边说同一件事的合成一条，`found_by: "both"`；说同一个主题的几条做法也可以合成一条，编号都列上。然后问四个问题，答不上来的就是新发现：
   - 每项业务要求，技术那份有没有实现的路？
   - 每项技术能力，给谁用、为了什么？
   - 每个业务对象，谁建、谁看、谁改、什么时候结束？
   - 每个动作失败之后，谁知道、怎么收场？
5. **定归类和去处：**

   | class | 意思 | 去处 |
   |---|---|---|
   | `must` | 没有它，资料里的目标走不通 | 进范围：已有的 R，或新增 R |
   | `base` | 支撑别的功能的技术能力 | 进范围：同上 |
   | `configurable` | 已有功能加个配置就行 | 进范围，只做配置项 |
   | `enhance` | 有更好，没有也能用 | 默认新增 R，`scope: "later"` |
   | `future` | 以后的方向 | `goes_to: []`，写明为什么不是现在 |
   | `unrelated` | 和这个产品关系不大 | `goes_to: []` |

   - 只是做法的（加约束、建索引、轮转日志）归 `base`，指向它服务的已有 R，不新增 R；细节留在 `technical.md`，第 6 步再用。
   - 靠人做、不进系统的（每季盘点、断网时用纸单）归 `base`，指向相关的 R，`why` 写“人工做法”，第 3 步写进规格的“运营和维护”。
6. **新增的 R** 写 `origin: "added"`、`source: []`，`note` 里写 `X-…` 编号。你替资料补的前提写 `origin: "assumed"`，`note` 里写 `D-…` 编号。
7. **一条发现会加一整块业务，或推翻写明的规则**时，写一条 `ask: true` 的决定，`compare.json` 的 `decided` 指向它；没答复前按不加做。
8. 探索推翻了你第 1 步自己定的 `proposed`，直接改那一条；负责人答复过的不改，另写一条。
9. 探索建议合并、重做或换掉已有的方案，也走 `decisions.json`，写清好处、代价和影响到的 R。

## 好的样子

```json
[{"id":"X-01","found_by":"both","what":"产03 技05：两个主管同时批准，库存会被批超","class":"must",
  "goes_to":["R-021"],"decided":"D-07","why":"资料要求库存不为负；批准时占住库存才能做到"},
 {"id":"X-02","found_by":"product","what":"产08：员工离职后，待审批的申请没人处理","class":"must",
  "goes_to":["R-022"],"why":"不处理会一直挂着；停用账号时自动撤回"},
 {"id":"X-03","found_by":"product","what":"产11：向供应商自动下采购单","class":"future",
  "goes_to":[],"why":"是另一块业务，资料只管申领"}]
```

## AI 常犯的错

- **两份几乎一样，或都在复述 PRD。** 多半是没隔开。查两个会话读过哪些文件，重做。
- **只登记两边都同意的。** 只有一边提到的最值钱，逐条给说法。
- **顺手扩大产品。** 新增的 `in` 逐条问：去掉它，资料里哪个目标会失败？答不出就改成 `later`。
- **全归进 `future`。** 离职、撤回、并发、误操作这类不处理就出错的，是 `must`。

## 做完时

- 两份里的每个编号都在 `compare.json`，每条有归类和理由；进范围的都指到一条 R。
- 如果两份不是由独立会话做的，已经写进 `DECISIONS.md` 的“做法说明”。
- `check 2` 过。
