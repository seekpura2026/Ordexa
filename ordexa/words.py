"""Owner-facing wording for generated views, by config ``lang`` (``zh`` default, ``en``)."""

WORDS = {
    "zh": {
        "scope": "范围确认页",
        "intro": "Profile DELIVERY。负责人用 `ordexa review scope` 确认本页；聊天或文档中的确认只记录、未验证。"
                 "确认本页即同时确认：其中的假设、标为“假定”的优先级，以及风险判断。",
        "sources": "来源", "blocks": "个块",
        "coverage": "覆盖：共 {} 个块，{} 个被需求或外部引用引用，{} 个排除，{} 个未覆盖。",
        "by_priority": "按优先级统计", "priority": "优先级", "count": "数量",
        "requirements": "需求",
        "req_head": "| ID | 源编号 | 优先级 | 风险 | 引用块（行） | 场景数 | 陈述 |",
        "assumed": "（假定）", "owner_set": "（负责人定）", "changed_block": "（已变化）",
        "req_note": "“假定”表示源文档没有给出优先级，由 agent 选定；“负责人定”表示负责人在评审中设定或修改；"
                    "风险一栏是 agent 的判断。",
        "exclusions": "排除（非需求）",
        "opens": "待定问题（OPEN）", "blocking": "阻塞", "non_blocking": "不阻塞", "open": "未关闭",
        "closed": "已由 {} 关闭（{}，已记录、未验证）", "conflict": "冲突", "on": "涉及",
        "assumptions": "假设（确认本页即确认这些假设）", "overturned": "（已被 {} 推翻）", "for": "针对",
        "references": "外部引用（不是需求；只有它引用的块计入覆盖）", "points_to": "指向", "covers_blocks": "覆盖块",
        "externals": "外部依赖",
        "uncovered": "没有场景的 SHOULD / COULD（未覆盖）",
        "appendix": "附录：各需求的场景",
        "changes": "自上次评审以来的变化",
        "no_review": "还没有评审记录。",
        "last": "上次评审：{} 结论 {}（{}），原话：“{}”",
        "added": "新增", "removed": "移除", "modified": "变化", "no_change": "没有变化。", "count_changed": "场景数变化",
        "no_snapshot": "上次评审没有保存快照，无法比较。",
        "all": "全部需求", "module": "模块 {} 的全部需求",
        "status": "状态", "order": "顺序", "depends": "依赖", "risk": "风险", "write_scope": "写范围",
        "test_support": "测试支持", "constrained": "受约束于", "none": "无", "scenarios": "场景",
        "sc_head": "| ID | 令牌 | 需求 | 标题 | 负例 | 层级 | 环境 | 重复 |", "yes": "是", "no": "否",
        "affecting": "相关的问题、引用与假设", "next": "下一步", "gwt": "假如 {}；当 {}；那么 {}",
        "next_text": "开工：`ordexa begin {}`（先运行 `ordexa next` 确认它已就绪）。",
        "TODO": "待办", "BLOCKED": "阻塞", "WAITING": "等待（依赖被阻塞）",
        "short": {"BLOCKED": "阻塞", "WAITING": "等待"},
        "r_open": "{} 未关闭，且没有已确认的假设", "r_ref": "{} 指向缺失的内容：{}",
        "r_flip": "{} 已被 {} 推翻；请重新规划该任务，并在 replanned_for 中列出 {}", "r_wait": "依赖 {}（{}）",
    },
    "en": {
        "scope": "Scope",
        "intro": "Profile DELIVERY. The owner confirms this page with `ordexa review scope`; a chat or document "
                 "confirmation is recorded, not verified. Confirming the page also confirms its assumptions, "
                 "the priorities marked assumed, and the risk judgements.",
        "sources": "Sources", "blocks": "blocks",
        "coverage": "Coverage: {} blocks: {} cited by requirements or references, {} excluded, {} uncovered.",
        "by_priority": "Requirements by priority", "priority": "Priority", "count": "Count",
        "requirements": "Requirements",
        "req_head": "| ID | Source IDs | Priority | Risk | Cited blocks (lines) | Scenarios | Statement |",
        "assumed": " (assumed)", "owner_set": " (set by owner)", "changed_block": " (changed)",
        "req_note": "\"Assumed\" means the source gives no priority and the agent chose one; \"set by owner\" "
                    "means the owner set or changed it in a review; risk is the agent's judgement.",
        "exclusions": "Exclusions (not requirements)",
        "opens": "Open items", "blocking": "blocking", "non_blocking": "non-blocking", "open": "open",
        "closed": "closed by {} ({}, recorded, not verified)", "conflict": "conflict", "on": "on",
        "assumptions": "Assumptions (confirming this page confirms them)", "overturned": " (overturned by {})",
        "for": "for", "references": "External references (not requirements; only the blocks they cite count)",
        "covers_blocks": "covers blocks",
        "points_to": "points to", "externals": "External items",
        "uncovered": "SHOULD / COULD without scenarios (not covered)",
        "appendix": "Appendix: scenarios per requirement",
        "changes": "Changes since the last review",
        "no_review": "No review yet.", "last": "Last review: {} verdict {} ({}), quote: \"{}\"",
        "added": "added", "removed": "removed", "modified": "changed", "no_change": "No changes.",
        "count_changed": "scenario count changed",
        "no_snapshot": "The last review has no snapshot; changes are unknown.",
        "all": "all requirements", "module": "all requirements of module {}",
        "status": "Status", "order": "Order", "depends": "Depends on", "risk": "Risk", "write_scope": "Write scope",
        "test_support": "Test support", "constrained": "Constrained by", "none": "none", "scenarios": "Scenarios",
        "sc_head": "| ID | Token | Requirement | Title | Negative | Layer | Env | Repeat |", "yes": "yes", "no": "no",
        "affecting": "Open items, references and assumptions", "next": "Next", "gwt": "Given {}; when {}; then {}",
        "next_text": "Start with `ordexa begin {}` (run `ordexa next` first to check it is ready).",
        "TODO": "TODO", "BLOCKED": "BLOCKED", "WAITING": "WAITING (a dependency is blocked)",
        "short": {"BLOCKED": "BLOCKED", "WAITING": "WAITING"},
        "r_open": "{} is open and has no confirmed assumption", "r_ref": "{} points to missing content: {}",
        "r_flip": "{} was overturned by {}; replan the task and list {} in replanned_for",
        "r_wait": "depends on {} ({})",
    },
}


def words(config):
    """The wording table for the project's ``lang``."""
    return WORDS.get(config.get("lang", "zh"), WORDS["zh"])
