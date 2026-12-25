---
id: T-04
title: 主管批准或驳回申请
depends: T-03
requirements: R-004, R-005, R-021
pages: P-03
operations: getRequest, listPending, approveRequest, rejectRequest
tables: request, request_line, stock, stock_move
behaviors: B-021, B-022, B-023, B-024, B-025, B-029, B-030
files: lib/requests/approve.ts, app/requests/[id]/**, scripts/demo/requests.mjs, tests/api/approve.test.ts, tests/e2e/request-detail.spec.ts
risk: money, access
---

<!-- 整份都是例子。照着换成你的卡，删掉这行。 -->

## 结果
主管在申请详情里批准一张申请，库存被占住，仓库的待发货里出现它。库存不够时批不下去，并看到还差多少。驳回要写原因，员工看得到。

## 要读的
- `package/spec.md` 第 4 节“批准申请”
- `package/model.md` 第 2 节“申请”的状态表，第 4 节第 1、2 行
- `package/design/pages/P-03.md` 全部
- `package/design/architecture.md` 第 5、6 节；“共用的”里 `reserveStock`、`ReasonDialog` 两行，直接用
- `package/design/system.md` 的“组件”“招牌”；照着写的样板页 `app/items/[id]/page.tsx`

## 要改的文件
- 新建 `lib/requests/approve.ts`、`app/requests/[id]/approve-dialog.tsx`
- 改 `app/requests/[id]/page.tsx`；演示数据 `scripts/demo/requests.mjs`，加一张待审批、一张库存不够的
- 测试 `tests/api/approve.test.ts`、`tests/e2e/request-detail.spec.ts`

## 做的顺序
1. 接口和规则一组：B-021 批准，够就占库存，不够或不该他批的都拒绝；B-022 两人同时批；B-023 连点两次只占一次；B-024 驳回要写原因，员工看得到；B-025 “待我审批”只列自己部门的
2. 页面一组：B-030 从打开到批不下去，每个状态看原话、扫 axe；B-029 页面上批准，换仓库登录看到它

## 容易错的规则
- 可用 = 在库 − 占用。批准只加占用，不减在库；在库到发货时才减。
- 一张申请里有一种不够，整张都不批，已占用的一件都不留。
- 主管不能批自己提的申请：403。

## 要防什么
- 两位主管同时批准最后 5 包：一个 200、一个 409，占用是 5，不是 10（B-022）。
- 同一张连点两次批准：占用只加一次（B-023）。
- 别的部门的主管把网址里的编号换成这一张：403，不露出物品和事由，状态不变（B-021）。
- 批准的请求里多带 `"status":"shipped"` 或 `"quantity":1`：不认，占用照申请里的 5 包算（B-021）。
- 两种物品，A4 纸够、订书钉没货：整张不批，A4 纸的占用还是 0（B-021）。

## 不做的
- 发货（T-05）、发邮件（T-06）
