# 设计方向与视觉基线

- **project / route family**：
- **inputs**：`INPUTS.json` 中的 HTML/Figma/截图/设计系统/组件库/品牌/文案引用
- **design_direction_id**：
- **方向 A / B（必须实质不同：信息架构/交互机制/视觉语言）**：
- **真实预览证据**（可交互/截图/录屏）：
- **用户选择（如要求）**：
- **Review A 结论 / 日期**：
- **design_baseline_id**：
- **candidate_tree / build_digest**：
- **viewport / device / locale / theme**：
- **baseline screenshots（同候选真实截图）**：
- **diff_policy / allowed_changes**：
- **affected_components / retest_scope**：
- **stale_trigger**（源码/Token/组件/字体/主题变化）：

## 规则

- 首次正式设计必须先批准方向，再建立基线；当前实现截图不得自动成为黄金基线。
- 失败图不得自动替换 baseline；坏实现不能通过更新基线“通过”。
- 截图/录屏只能作观察证据；Figma/HTML 原型不是成品。
- 视觉回归只在已有批准基线时执行；固定像素百分比不是通用门槛。
- 无 UI 形态（纯 API/CLI/库）在此标 `N/A` + 事实理由，不生成假的视觉流程。
