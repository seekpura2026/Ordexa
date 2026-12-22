# UI/UX 规格（{{PROJECT}}）

> 基线提交：`{{HEAD}}`（{{BASELINE_NOTE}}）。本文件描述实际交付的界面；复制模板后，
> 按项目实际页面填写并删除未使用的提示，不得把未实现或未验证的页面写成已完成。

## 角色、终端与入口

| 角色 | 终端（桌面/移动/响应式断点） | 登录与入口 URL | 主要能力 | 权限边界 |
| --- | --- | --- | --- | --- |
| {{ROLE_1}} | {{TERMINAL_1}} | `{{ENTRY_URL_1}}` | {{CAPABILITIES_1}} | {{PERMISSIONS_1}} |
| {{ROLE_2}} | {{TERMINAL_2}} | `{{ENTRY_URL_2}}` | {{CAPABILITIES_2}} | {{PERMISSIONS_2}} |

## 设计 Token 与公共组件

- 颜色 / 间距 / 字号 / 圆角 / 阴影 / 动效：来源 `{{TOKEN_SOURCE_FILE}}`，列出实际 token（{{TOKEN_LIST}}）。
- 对比度目标：{{CONTRAST_TARGET}}；减少动效偏好处理：{{REDUCED_MOTION}}。
- 公共组件：{{COMPONENT_LIST}}（来源 `{{COMPONENT_FILES}}`）；哪些页面复用、哪些是局部实现：{{COMPONENT_USAGE}}。
- 样式收敛情况：{{STYLE_NOTES}}。

## 逐页面规格

> 对每个已实现页面复制下面的小节；所有状态都必须写明实际行为，而不是只写“正常/异常”。

### {{PAGE_NAME}}（`{{ROUTE}}`）

- 目的：{{PURPOSE}}
- URL / 方法：`{{METHOD}} {{ROUTE}}`（查询参数：{{QUERY_PARAMS}}）
- 权限：可见角色 {{VISIBLE_ROLES}}；操作角色 {{ACTION_ROLES}}；被拒绝时的表现（HTTP 状态、页面提示、审计）：{{DENIAL_BEHAVIOR}}
- 字段与校验：{{FIELDS_AND_VALIDATION}}（必填、格式、长度、范围、跨字段、服务端校验与错误展示位置）
- 动作与结果：{{ACTIONS_AND_RESULTS}}（提交、取消、确认、不可逆操作的保护、重复提交/并发）
- 全状态：
  - 默认：{{STATE_DEFAULT}}
  - 加载：{{STATE_LOADING}}
  - 空：{{STATE_EMPTY}}
  - 错误（依赖/网络/服务端）：{{STATE_ERROR}}
  - 校验错误：{{STATE_VALIDATION}}
  - 成功：{{STATE_SUCCESS}}
- 键盘与 ARIA：{{KEYBOARD_ARIA}}（焦点顺序、可见焦点、aria-live、对话框/确认、标签关联）
- axe / 可访问性扫描：{{AXE_NOTE}}（对应 `evidence/{{AXE_JSON_NAME}}` 中的扫描标签）
- 响应式：{{RESPONSIVE_BEHAVIOR}}（断点、换行、溢出、触控目标、缩放）
- 模板与测试：模板 `{{TEMPLATE_PATH}}`；测试节点 `{{TEST_NODE_IDS}}`；证据 `{{EVIDENCE_FILES}}`

## 页面覆盖双向验算

> 正向：已实现页面/路由 → 本文条目；反向：本文条目 → 已实现路由与测试。两边都必须对得上。

- 已实现页面/路由清单来源与命令：`{{ROUTE_DISCOVERY_COMMAND}}` → 共 {{ROUTE_COUNT}} 项。
- 正向核对结果（每个已实现路由在本文有独立小节）：{{FORWARD_CHECK}}
- 反向核对结果（本文每个条目都指向实际路由且存在测试/证据）：{{REVERSE_CHECK}}
- 验算命令与输出位置：`{{COVERAGE_COMMAND}}`；记录 `{{COVERAGE_OUTPUT}}`。
- 未覆盖 / 仅部分覆盖的页面或状态：{{COVERAGE_GAPS}}

## 缺口清单

- 尚未实现的界面或状态：{{UI_GAPS}}
- 已知可访问性 / 响应式 / 浏览器差异缺口：{{A11Y_GAPS}}
- 有意不做、需要负责人确认的范围外项：{{OUT_OF_SCOPE}}
