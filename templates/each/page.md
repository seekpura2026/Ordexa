---
id: P-03
route: /requests/:id
title: 申请详情
roles: 员工, 主管, 仓库
core: yes
requirements: R-004, R-005
operations: getRequest, approveRequest, rejectRequest
states: 默认, 对话框打开, 库存不够, 已被别人处理, 登录过期
---

<!-- 整份都是例子。照着换成你的页面，删掉这行。 -->

## 让人干什么，或看完记住什么
主管看清这张申请要什么、库存够不够，然后批准或驳回。从“待我审批”进来，处理完回到那里。

## 布局
- 照 P-02（样板，在 `package/design/look/`），戏份：常用。不同的只有：左边是物品表，右边多一块操作区，固定在视口里。
- 原型是 `package/design/proto/P-03-默认-1280.png`；390 原型没有，照下面补。（没有原型就删掉这行）
- 最窄（390）：上下排；“批准”“驳回”固定在底部，高 48px。
- 第一眼看到：要几件、还剩几件。不够的那行用 `--color-danger` 加“不够”两个字，不只靠颜色。

## 字段
| 显示 | 来自 | 格式和空值 |
|---|---|---|
| 物品 | `getRequest.lines[].itemName` | 超过两行截断，悬停看全 |
| 申请数 / 可用 | `getRequest.lines[].quantity`、`getRequest.lines[].available` | “5 / 3 包” |
| 事由 | `getRequest.reason` | 空时写“没有填” |

## 表单
| 填什么 | 提交到 | 要求 | 填错时 |
|---|---|---|---|
| 驳回原因 | `rejectRequest.reason` | 必填，2 到 200 字 | “请写明原因，至少 2 个字” |

## 动作
| 按钮 | 谁看得见 | 什么时候不能点 | 点了之后 | 失败时 |
|---|---|---|---|---|
| 批准 | 本部门主管，待审批时 | 提交中 | 打开对话框，写“批准后会占用 A4 纸 5 包”；确认后 `approveRequest`，回列表，提示“已批准李雷的申请” | 见状态 |
| 驳回 | 同上 | 原因不足 2 个字 | 用 `system.md` 的“写原因”弹窗，标题“驳回这张申请”；`rejectRequest`，回列表 | 见表单 |

去另一页、网址要编号的按钮，在“点了之后”写编号来自哪，例如“去 P-07 物品，编号是 `getRequest.lines[].itemId`”。

键盘：对话框打开时焦点在“取消”，Esc 关闭，关闭后焦点回到“批准”。

## 状态
没权限、服务出错、断网照 `system.md` 的“每页都一样的状态”。

| 状态 | 怎么会出现 | 用户看到什么 | 能做什么 |
|---|---|---|---|
| 默认 | 打开一张待审批的申请 | 上面的布局 | 批准、驳回 |
| 对话框打开 | 点批准 | 要占用的物品和数量 | [批准] [取消] |
| 库存不够 | 返回 409 OUT_OF_STOCK | 对话框里：“A4 纸只剩 3 包，这张申请要 5 包。可以请员工改数量，或等仓库补货。”名字和两个数来自 `approveRequest.details.items[].name`、`approveRequest.details.items[].left`、`approveRequest.details.items[].quantity` | [驳回] [关闭] |
| 已被别人处理 | 返回 409 ALREADY_HANDLED | “这张申请刚被王敏批准。”名字来自 `approveRequest.details.handledBy` | [看最新状态] |
| 登录过期 | 提交时返回 401 | “登录已过期，请重新登录。填的原因会留着。” | [去登录]，登录后回到这张申请，对话框开着，原因还在 |
