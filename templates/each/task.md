---
id: T-04
title: 主管批准申请，占用库存
depends: T-03
requirements: R-004, R-005, R-021
pages: P-03
operations: getRequest, approveRequest
tables: request, request_line, stock, stock_move
behaviors: B-020, B-021, B-022, B-029, B-030
risk: high
---

<!-- 整份都是例子。照着换成你的卡，删掉这行。 -->

## 结果
主管在申请详情里批准一张申请，库存被占住，仓库的待发货里出现它。库存不够时批不下去，并看到还差多少。

## 要读的
- `package/spec.md` 第 4 节“批准申请”
- `package/model.md` 第 2 节“申请”的状态表，第 4 节第 1、2 行
- `package/design/pages/P-03.md` 全部
- `package/design/api.json` 的 `approveRequest`；`package/design/data.sql` 的 `stock`、`stock_move`
- `package/design/architecture.md` 第 5、6 节

## 要改的文件
- 新建 `src/requests/approve.ts`、`app/requests/[id]/approve-dialog.tsx`
- 改 `app/requests/[id]/page.tsx`
- 测试 `tests/api/approve.test.ts`、`tests/e2e/approve.spec.ts`、`tests/a11y/request-detail.spec.ts`

## 做的顺序
1. B-020 批准成功，占用库存
2. B-021 库存不够被拒；B-022 两人同时批
3. B-029 页面上批准，换仓库登录看到它；B-030 对话框打开时的无障碍

## 容易错的规则
- 可用 = 在库 − 占用。批准只加占用，不减在库；在库到发货时才减。
- 一张申请里有一种不够，整张都不批，已占用的一件都不留。
- 主管不能批自己提的申请：403。

## 不做的
- 驳回（T-05）、发货（T-06）、发邮件（T-09）
