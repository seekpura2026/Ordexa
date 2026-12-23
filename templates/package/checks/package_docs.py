#!/usr/bin/env python3
"""Build and check the package document graph.

The one-pack is not coherent because a set of files exists; it is coherent
when every obligation has a source locator, a Task, an acceptance gate and a
resume path, and when every document pointer resolves inside the package.
This module renders the human indexes and the machine graph used by
``onepack verify``.
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_source_index  # noqa: E402

SCHEMA_VERSION = "1.0"
GRAPH_KIND = "DOCUMENT_GRAPH"
SOURCE_ANCHOR = re.compile(r"^(?P<path>.+?)#L(?P<start>\d+)(?:-L(?P<end>\d+))?(?:#clause-\d+)?$")
PATH_TOKEN = re.compile(r"`([^`\n]+)`")
COMMAND_PREFIX = ("python", "python3", "node", "pnpm", "npx", "pytest", "git ")


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _ledger(root: Path, kind: str, rel: str) -> dict:
    """Read the canonical SOURCE_INDEX when present, else the derived view."""
    folder = root / "EXECUTION/SOURCE_INDEX"
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            doc = _load(path, {})
            if (isinstance(doc, dict)
                    and str(doc.get("kind") or "PRD").upper() == kind):
                return build_source_index.plan_view(doc, kind)
    return _load(root / rel, {}) or {}


def _sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _rel_link(from_rel: str, to_rel: str, anchor: str = "") -> str:
    start = posixpath.dirname(from_rel) or "."
    target = posixpath.relpath(to_rel, start)
    return target + (("#" + anchor) if anchor else "")


def _md(text) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ")


def _cell(text) -> str:
    return _md(text)


def _gate_ids(acceptance: list[dict]) -> set[str]:
    return {str(g.get("gate_id") or g.get("acceptance_id") or "") for g in acceptance
            if isinstance(g, dict)}


def _statement_gate_map(acceptance: list[dict], statements: list[dict]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    known = {str(s.get("statement_id")) for s in statements}
    gate_ids = _gate_ids(acceptance)
    for gate in acceptance:
        if not isinstance(gate, dict):
            continue
        gid = str(gate.get("gate_id") or gate.get("acceptance_id") or "")
        ids = [str(x) for x in (gate.get("statement_ids") or []) if str(x)]
        if gate.get("statement_id"):
            ids.append(str(gate.get("statement_id")))
        for sid in ids:
            if sid in known:
                out.setdefault(sid, []).append(gid)
    for statement in statements:
        sid = str(statement.get("statement_id") or "")
        for case_id in (statement.get("case_ids") or []):
            if str(case_id) in gate_ids and str(case_id) not in out.get(sid, []):
                out.setdefault(sid, []).append(str(case_id))
    return out


def render_prd_index_md(root: Path, index: dict, plan: dict,
                        acceptance: list[dict]) -> str:
    source_rel = str((index.get("prd") or {}).get("path") or "")
    source_sha = str((index.get("prd") or {}).get("sha256") or "")
    statements = [s for s in (index.get("statements") or []) if isinstance(s, dict)]
    sections = [s for s in (index.get("sections") or []) if isinstance(s, dict)]
    coverage = index.get("coverage") if isinstance(index.get("coverage"), dict) else {}
    gate_map = _statement_gate_map(acceptance, statements)
    der_doc = _load(root / "EXECUTION/PRD_DERIVATION.json", {}) or {}
    der_map: dict[str, list[str]] = {}
    for row in (der_doc.get("obligations") or []) if isinstance(der_doc, dict) else []:
        if not isinstance(row, dict):
            continue
        did = str(row.get("derivation_id") or "")
        for sid in row.get("source_statement_ids") or []:
            if did:
                der_map.setdefault(str(sid), []).append(did)
    task_ids = {str(t.get("task_id")) for t in (plan.get("tasks") or []) if isinstance(t, dict)}
    doc_rel = "CURRENT_SPEC/PRD_INDEX.md"
    lines = [
        "# PRD trace index",
        "",
        f"> Generated from the canonical `EXECUTION/SOURCE_INDEX`; source `{source_rel or '-'}` "
        f"({source_sha or 'no digest'}). Do not edit by hand.",
        "",
        "## Coverage",
        "",
        f"- statements: {len(statements)}；MUST {coverage.get('must_total', 0)} / "
        f"assigned {coverage.get('must_assigned', 0)} / cases {coverage.get('must_with_case', 0)}",
        f"- blocks: {coverage.get('blocks_total', 0)}；unclassified {coverage.get('unclassified', 0)}；"
        f"orphan {coverage.get('orphan', 0)}；unreviewed {coverage.get('blocks_unreviewed', 0)}",
        f"- Tasks in plan: {len(task_ids)}",
        "",
    ]
    if not statements:
        lines += ["No PRD statement was indexed.", ""]
        return "\n".join(lines)
    by_section: dict[str, list[dict]] = {}
    for statement in statements:
        by_section.setdefault(str(statement.get("section_id") or ""), []).append(statement)
    section_by_id = {str(s.get("section_id")): s for s in sections}
    for sid, rows in by_section.items():
        section = section_by_id.get(sid) or {}
        title = str(section.get("title") or sid or "(no section)")
        lines += [f"## {sid or 'UNSECTIONED'} — {title}", ""]
        for statement in rows:
            req = str(statement.get("statement_id") or "")
            cls = str(statement.get("class") or "UNCLASSIFIED")
            locator = str(statement.get("source_locator") or "")
            link = ""
            match = SOURCE_ANCHOR.match(locator)
            if match and source_rel and Path(match.group("path")).as_posix() == Path(source_rel).as_posix():
                anchor = f"L{match.group('start')}"
                if match.group("end"):
                    anchor += f"-L{match.group('end')}"
                link = f"[{Path(source_rel).name}#L{match.group('start')}-L{match.group('end') or match.group('start')}]" \
                       f"({_rel_link(doc_rel, source_rel, anchor)})"
            task = str(statement.get("task_id") or "")
            task_link = (f"[{task}]({_rel_link(doc_rel, f'construction/tasks/{task}.md')})"
                         if task in task_ids else (task or "-"))
            gates = gate_map.get(req, [])
            cases = ", ".join(str(x) for x in (statement.get("case_ids") or [])) or "-"
            derivations = ", ".join(der_map.get(req, [])) or "-"
            flags = []
            if str(statement.get("classification") or "") != "AUTO_CONFIDENT":
                flags.append(str(statement.get("classification") or "REVIEW"))
            if statement.get("text_truncated"):
                flags.append("TRUNCATED")
            lines += [
                f"### {req} — {cls}",
                "",
                f"- text: {_md(statement.get('text'))}",
                f"- source: {link or locator or '-'}",
                f"- task: {task_link}",
                f"- cases: {cases}",
                f"- gates: {', '.join(gates) or '-'}",
                f"- derivations: {derivations}",
                f"- flags: {', '.join(flags) or '-'}",
                "",
            ]
    return "\n".join(lines)


def render_td_index_md(root: Path, index: dict, plan: dict,
                       acceptance: list[dict]) -> str | None:
    meta = index.get("tech_design") if isinstance(index.get("tech_design"), dict) else {}
    source_rel = str(meta.get("path") or "")
    statements = [s for s in (index.get("statements") or []) if isinstance(s, dict)]
    if not statements:
        return None
    gate_map = _statement_gate_map(acceptance, statements)
    doc_rel = "CURRENT_SPEC/TECH_DESIGN_INDEX.md"
    lines = [
        "# TECH_DESIGN trace index",
        "",
        f"> Generated from the canonical `EXECUTION/SOURCE_INDEX`; source `{source_rel or '-'}`.",
        "",
        "| statement | class | text | source | task | gates |",
        "|---|---|---|---|---|---|",
    ]
    for statement in statements:
        req = str(statement.get("statement_id") or "")
        locator = str(statement.get("source_locator") or "")
        match = SOURCE_ANCHOR.match(locator)
        link = ""
        if match and source_rel:
            anchor = f"L{match.group('start')}"
            if match.group("end"):
                anchor += f"-L{match.group('end')}"
            link = f"[{Path(source_rel).name}#L{match.group('start')}]({_rel_link(doc_rel, source_rel, anchor)})"
        task = str(statement.get("task_id") or "")
        lines.append("| " + " | ".join([
            f"`{req}`", _cell(statement.get("class") or "-"),
            _cell(statement.get("text") or "-"), link or "-",
            (f"[{task}]({_rel_link(doc_rel, f'construction/tasks/{task}.md')})"
             if task else "-"),
            ", ".join(gate_map.get(req, [])) or "-",
        ]) + " |")
    return "\n".join(lines) + "\n"


def render_package_index_md(root: Path, plan: dict, state: dict,
                            acceptance: list[dict]) -> str:
    doc_rel = "PACKAGE_INDEX.md"
    package = plan.get("package") if isinstance(plan.get("package"), dict) else {}
    starts = [s for s in (plan.get("starts") or []) if isinstance(s, dict)]
    tasks = [t for t in (plan.get("tasks") or []) if isinstance(t, dict)]
    current_start = str(state.get("current_start") or "")
    current_task = str(state.get("current_task") or "")
    handoff = _load(root / "HANDOFF.json", {}) or {}
    current = handoff.get("current") if isinstance(handoff.get("current"), dict) else {}
    current_start = str(current.get("start_id") or current_start)
    current_task = str(current.get("task_id") or current_task)
    gate_by = {str(g.get("gate_id") or g.get("acceptance_id")): g for g in acceptance}
    gate_by_task: dict[str, list[str]] = {}
    for gate in acceptance:
        ids = [str(x) for x in (gate.get("task_ids") or [])]
        if gate.get("task_id"):
            ids.append(str(gate.get("task_id")))
        for tid in ids:
            gate_by_task.setdefault(tid, []).append(str(gate.get("gate_id") or gate.get("acceptance_id")))
    prd_source = str((_ledger(root, "PRD", "EXECUTION/PRD_INDEX.json")
                      .get("prd") or {}).get("path") or "")
    lines = [
        f"# {package.get('name') or 'OnePack'} — package index",
        "",
        "> Generated from the plan and ledgers. This is the reading path; "
        "`DOCUMENT_GRAPH.json` is the machine version.",
        "",
        "## Read in this order",
        "",
    ]
    read = [
        (prd_source, "PRD source") if prd_source else None,
        ("CURRENT_SPEC/PRD_INDEX.md", "PRD trace index"),
    ]
    if (root / "CURRENT_SPEC/TECH_DESIGN_INDEX.md").is_file():
        read.append(("CURRENT_SPEC/TECH_DESIGN_INDEX.md", "TECH_DESIGN trace index"))
    read += [
        ("ONEPACK_PLAN.json", "compiled plan"),
        ("PACKAGE_STATUS.json", "package status"),
        ("PACKAGE_INDEX.md", "this index"),
        ("START_HERE.md", "entry page"),
        ("HANDOFF.md", "current handoff"),
    ]
    for row in [r for r in read if r]:
        rel, label = row
        lines.append(f"- [{label}]({_rel_link(doc_rel, rel)}) — `{rel}`")
    lines += [
        "",
        "## Current pointer",
        "",
        f"- START: {current_start or '-'}"
        + (f" — [context]({_rel_link(doc_rel, f'construction/starts/{current_start}.md')})"
           if current_start else ""),
        f"- Task: {current_task or '-'}"
        + (f" — [context]({_rel_link(doc_rel, f'construction/tasks/{current_task}.md')})"
           if current_task else ""),
        f"- state: [state/STATE.json]({_rel_link(doc_rel, 'state/STATE.json')})",
        f"- handoff: [HANDOFF.md]({_rel_link(doc_rel, 'HANDOFF.md')})",
        "",
        "## STARTs",
        "",
        "| START | objective | tasks | integration gate | stop boundary | context |",
        "|---|---|---|---|---|---|",
    ]
    for start in starts:
        sid = str(start.get("start_id") or "")
        tids = [str(x) for x in (start.get("task_ids") or [])]
        task_links = ", ".join(
            f"[{tid}]({_rel_link(doc_rel, f'construction/tasks/{tid}.md')})" for tid in tids) or "-"
        int_id = str(start.get("integration_acceptance_id") or "")
        lines.append("| " + " | ".join([
            f"`{sid}`", _cell(start.get("objective") or start.get("title") or "-"),
            task_links, int_id or "-", _cell(start.get("stop_boundary") or "-"),
            f"[{sid}.md]({_rel_link(doc_rel, f'construction/starts/{sid}.md')})",
        ]) + " |")
    lines += [
        "",
        "## Tasks",
        "",
        "| Task | START | observable outcome | source requirements | gates | context |",
        "|---|---|---|---|---|---|",
    ]
    for task in tasks:
        tid = str(task.get("task_id") or "")
        reqs = ", ".join(str(x) for x in (task.get("source_requirements") or [])) or "-"
        gates = ", ".join(gate_by_task.get(tid, [])) or "-"
        lines.append("| " + " | ".join([
            f"`{tid}`", str(task.get("start_id") or "-"),
            _cell(task.get("observable_outcome") or "-"), reqs, gates,
            f"[{tid}.md]({_rel_link(doc_rel, f'construction/tasks/{tid}.md')})",
        ]) + " |")
    lines += [
        "",
        "## Contracts and evidence",
        "",
        f"- [ONEPACK_PLAN.json]({_rel_link(doc_rel, 'ONEPACK_PLAN.json')})",
        f"- [EXECUTION/ACCEPTANCE.json]({_rel_link(doc_rel, 'EXECUTION/ACCEPTANCE.json')})",
        f"- [EXECUTION/COVERAGE.json]({_rel_link(doc_rel, 'EXECUTION/COVERAGE.json')})",
    ]
    for rel, label in (
            ("EXECUTION/EVIDENCE_INDEX.json", "EXECUTION/EVIDENCE_INDEX.json"),
            ("EXECUTION/START_HANDOFFS.json", "EXECUTION/START_HANDOFFS.json"),
            ("CURRENT_SPEC/PRD_DERIVATION.md", "CURRENT_SPEC/PRD_DERIVATION.md"),
            ("EXECUTION/PRD_DERIVATION.json", "EXECUTION/PRD_DERIVATION.json")):
        if (root / rel).is_file():
            lines.append(f"- [{label}]({_rel_link(doc_rel, rel)})")
    lines += [
        f"- [DOCUMENT_GRAPH.json]({_rel_link(doc_rel, 'DOCUMENT_GRAPH.json')})",
        "",
    ]
    return "\n".join(lines)


def render_start_here(root: Path, plan: dict, state: dict) -> str:
    package = plan.get("package") if isinstance(plan.get("package"), dict) else {}
    if (root / "CURRENT_SPEC/PRD_INDEX.md").is_file():
        trace_path = "CURRENT_SPEC/PRD_INDEX.md"
    elif (root / "CURRENT_SPEC/TECH_DESIGN_INDEX.md").is_file():
        trace_path = "CURRENT_SPEC/TECH_DESIGN_INDEX.md"
    else:
        trace_path = "PACKAGE_INDEX.md"
    starts = [s for s in (plan.get("starts") or []) if isinstance(s, dict)]
    tasks = [t for t in (plan.get("tasks") or []) if isinstance(t, dict)]
    acceptance = plan.get("acceptance") or []
    handoff = _load(root / "HANDOFF.json", {}) or {}
    current = handoff.get("current") if isinstance(handoff.get("current"), dict) else {}
    cur_start = str(current.get("start_id") or state.get("current_start") or "")
    cur_task = str(current.get("task_id") or state.get("current_task") or "")
    audit_gate = _load(root / "EXECUTION/TEAM_AUDIT_GATE.json", {}) or {}
    audit_status = str((audit_gate or {}).get("result") or "NOT_GENERATED").upper()
    return f"""# {package.get('name') or 'OnePack'} — 施工包

- 状态：`PREPARED_NOT_EXECUTED`（scaffold；L6 未达成）
- 业务代码：`NOT_IMPLEMENTED`
- START：{len(starts)}；Task：{len(tasks)}；Acceptance：{len(acceptance)}（全部 `NOT_RUN`）
- 入口：`python3 -I scripts/onepack.py status --root .`；`start` 前先对该 START 跑 `cognition brief → challenge → attest`，回执为 `RELIABLE` 才放行
- 完整阅读路径：`PACKAGE_INDEX.md`（PRD/技术设计原文 → 追溯索引 → 计划 → START/Task → 验收 → 证据 → handoff）
- 机器文档图：`DOCUMENT_GRAPH.json`；追溯索引：`{trace_path}`
- 当前指针：START `{cur_start or '-'}` / Task `{cur_task or '-'}`；handoff：`HANDOFF.md`
- 认知门：`EXECUTION/COGNITION_CONTRACT.json` + `EXECUTION/COGNITION_RECEIPTS.json`；brief 是派生投影，计划/Task/合同才是真源
- Task E2E：每个 Task 的 `e2e_binding` + `EXECUTION/JOURNEYS.json`；部署：`EXECUTION/DEPLOYMENT_CONTRACT.json` + `EXECUTION/DEPLOYMENT_INVENTORY.json`；均只到合同/证据槽，不宣称已运行。
- 独立审计：gate `{audit_status}`；审计计划与角色 packet 由 finalize build 的 `team-audit-prepare` 生成，receipt 在 `EXECUTION/` 下；每个角色写自己的 receipt 后运行 `scripts/team_audit.py verify --root . --write`。`start` 要求审计 gate 为 PASS 或 PASS_WITH_LIMITATIONS。

这不是已实现应用。按 START 逐个执行；每个 START 完成后 STOP + handoff。
"""


def render_starts_md(root: Path, starts_override=None) -> str:
    state = _load(root / "state/STATE.json", {}) or {}
    starts_doc = _load(root / "EXECUTION/STARTS.json", {}) or {}
    starts = ([s for s in starts_override if isinstance(s, dict)]
              if starts_override is not None else
              [s for s in (starts_doc.get("starts") or []) if isinstance(s, dict)])
    lines = [
        "# STARTS (view)",
        "",
        f"> Generated from `EXECUTION/STARTS.json` + `state/STATE.json`; "
        f"as_of: `{state.get('as_of') or ''}`. Do not edit by hand.",
        "",
        "| START | objective | tasks | status | depends_on | context |",
        "|---|---|---|---|---|---|",
    ]
    ledger = {str(row.get("start_id")): row
              for row in (starts_doc.get("starts") or []) if isinstance(row, dict)}
    for start in starts:
        sid = str(start.get("start_id") or "")
        disk = ledger.get(sid) or {}
        lines.append("| " + " | ".join([
            f"`{sid}`", _cell(start.get("objective") or start.get("title") or "-"),
            ", ".join(str(t) for t in (start.get("task_ids") or [])) or "-",
            _cell(disk.get("start_status") or disk.get("status")
                  or start.get("start_status") or start.get("status") or "PLANNED"),
            ", ".join(str(d) for d in (start.get("depends_on") or [])) or "-",
            f"[{sid}.md](construction/starts/{sid}.md)",
        ]) + " |")
    if not starts:
        lines.append("| - | - | - | - | - | - |")
    return "\n".join(lines) + "\n"


def _doc_node(root: Path, nodes: dict, rel: str, stable: bool = True) -> None:
    path = root / rel
    nodes.setdefault("doc:" + rel, {
        "id": "doc:" + rel, "kind": "document", "path": rel,
        "sha256": _sha(path) if (stable and path.is_file()) else "",
    })


def build_graph(root: Path, plan: dict, index: dict, acceptance: list[dict]) -> dict:
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    statements = [s for s in (index.get("statements") or []) if isinstance(s, dict)]
    known_statement_ids = {str(s.get("statement_id")) for s in statements}
    all_statements = list(statements)
    source_dir = root / "EXECUTION/SOURCE_INDEX"
    if source_dir.is_dir():
        for source_path in sorted(source_dir.glob("*.json")):
            source_doc = _load(source_path, {})
            if isinstance(source_doc, dict):
                rows = [s for s in source_doc.get("statements") or []
                        if isinstance(s, dict)]
                known_statement_ids |= {str(s.get("statement_id")) for s in rows}
                all_statements.extend(rows)
    gates = [g for g in acceptance if isinstance(g, dict)]
    gate_ids = _gate_ids(gates)
    starts = [s for s in (plan.get("starts") or []) if isinstance(s, dict)]
    tasks = [t for t in (plan.get("tasks") or []) if isinstance(t, dict)]
    task_ids = {str(t.get("task_id")) for t in tasks}
    start_ids = {str(s.get("start_id")) for s in starts}
    source_rel = str((index.get("prd") or {}).get("path") or "")
    if source_rel:
        _doc_node(root, nodes, source_rel)
    for rel in (
        "ONEPACK_PLAN.json", "construction/effective-plan.json",
        "EXECUTION/ACCEPTANCE.json", "EXECUTION/COVERAGE.json",
        "EXECUTION/COVERAGE_BINDINGS.json", "EXECUTION/STARTS.json",
        "EXECUTION/TASKS.json", "EXECUTION/START_HANDOFFS.json",
        "START_HERE.md", "PACKAGE_INDEX.md", "PACKAGE_STATUS.json",
        "STARTS.md", "HANDOFF.md", "HANDOFF.json", "AGENTS.md", "CLAUDE.md",
        "SPEC_POINTER.json", "DOCUMENT_GRAPH.json",
    ):
        _doc_node(root, nodes, rel, stable=rel not in {
            "START_HERE.md", "STARTS.md", "EXECUTION/STARTS.json",
            "EXECUTION/TASKS.json", "PACKAGE_STATUS.json",
            "EXECUTION/COVERAGE.json", "EXECUTION/COVERAGE_BINDINGS.json",
            "construction/effective-plan.json", "AGENTS.md",
            "CLAUDE.md", "PLAN_DECISIONS.md", "CURRENT_SPEC/PRD_INDEX.md",
            "CURRENT_SPEC/TECH_DESIGN_INDEX.md", "PACKAGE_INDEX.md",
            "PACKAGE_STATUS.json", "DOCUMENT_GRAPH.json",
            "EXECUTION/ACCEPTANCE.json",
        })
    if (root / "EXECUTION/PRD_INDEX.json").is_file():
        _doc_node(root, nodes, "EXECUTION/PRD_INDEX.json")
    source_dir = root / "EXECUTION/SOURCE_INDEX"
    if source_dir.is_dir():
        for index_path in sorted(source_dir.glob("*.json")):
            source_doc = _load(index_path, {})
            if not isinstance(source_doc, dict):
                continue
            index_rel = index_path.relative_to(root).as_posix()
            _doc_node(root, nodes, index_rel)
            source_key = str(source_doc.get("source_id") or index_path.stem)
            source_kind = str(source_doc.get("kind") or "PRD").upper()
            source_path = str(source_doc.get("source_path") or "")
            source_version = str(source_doc.get("version") or source_doc.get("source_version") or "")
            source_supersedes = source_doc.get("supersedes")
            if source_path:
                _doc_node(root, nodes, source_path)
                edges.append({"from": "doc:" + index_rel, "to": "doc:" + source_path,
                              "relation": "indexes_source", "source_key": source_key})
            for statement in source_doc.get("statements") or []:
                if not isinstance(statement, dict):
                    continue
                sid = str(statement.get("statement_id") or "")
                if not sid:
                    continue
                node_id = f"source_statement:{source_key}:{sid}"
                nodes[node_id] = {
                    "id": node_id, "kind": "source_statement",
                    "source_key": source_key, "source_kind": source_kind,
                    "statement_id": sid, "class": statement.get("class"),
                    "source_locator": statement.get("source_locator"),
                    "source_version": source_version,
                    "source_supersedes": source_supersedes,
                }
                edges.append({"from": node_id, "to": "doc:" + index_rel,
                              "relation": "from_index"})
                if source_path:
                    edges.append({"from": node_id, "to": "doc:" + source_path,
                                  "relation": "source_locator"})
    if isinstance(index, dict) and index.get("statements"):
        _doc_node(root, nodes, "CURRENT_SPEC/PRD_INDEX.md")
    der_doc = _load(root / "EXECUTION/PRD_DERIVATION.json", {}) or {}
    if isinstance(der_doc, dict) and der_doc:
        _doc_node(root, nodes, "EXECUTION/PRD_DERIVATION.json")
        _doc_node(root, nodes, "CURRENT_SPEC/PRD_DERIVATION.md")
        for row in der_doc.get("obligations") or []:
            if not isinstance(row, dict):
                continue
            did = str(row.get("derivation_id") or "")
            if not did:
                continue
            nodes["derivation:" + did] = {"id": "derivation:" + did,
                                          "kind": "prd_derivation",
                                          "derivation_id": did,
                                          "class": row.get("class")}
    if (root / "PLAN_DECISIONS.md").is_file():
        _doc_node(root, nodes, "PLAN_DECISIONS.md", stable=False)
    if (root / "CURRENT_SPEC/TECH_DESIGN_INDEX.md").is_file():
        _doc_node(root, nodes, "CURRENT_SPEC/TECH_DESIGN_INDEX.md")
    if (root / "EXECUTION/EVIDENCE_INDEX.json").is_file():
        _doc_node(root, nodes, "EXECUTION/EVIDENCE_INDEX.json", stable=False)
    for start in starts:
        sid = str(start.get("start_id") or "")
        nodes["start:" + sid] = {"id": "start:" + sid, "kind": "start", "start_id": sid}
        rel = f"construction/starts/{sid}.md"
        _doc_node(root, nodes, rel)
        if (root / rel).is_file():
            edges.append({"from": "start:" + sid, "to": "doc:" + rel,
                          "relation": "context_document"})
        for tid in (start.get("task_ids") or []):
            if str(tid) in task_ids:
                edges.append({"from": "start:" + sid, "to": "task:" + str(tid),
                              "relation": "includes_task"})
        int_id = str(start.get("integration_acceptance_id") or "")
        if int_id and int_id in gate_ids:
            edges.append({"from": "start:" + sid, "to": "gate:" + int_id,
                          "relation": "integration_gate"})
    for task in tasks:
        tid = str(task.get("task_id") or "")
        nodes["task:" + tid] = {"id": "task:" + tid, "kind": "task", "task_id": tid}
        rel = f"construction/tasks/{tid}.md"
        _doc_node(root, nodes, rel)
        if (root / rel).is_file():
            edges.append({"from": "task:" + tid, "to": "doc:" + rel,
                          "relation": "context_document"})
        sid = str(task.get("start_id") or "")
        if sid in start_ids:
            edges.append({"from": "task:" + tid, "to": "start:" + sid,
                          "relation": "member_of"})
        for req in (task.get("source_requirements") or []):
            if str(req) in known_statement_ids:
                edges.append({"from": "statement:" + str(req), "to": "task:" + tid,
                              "relation": "assigned_to"})
        for aid in (task.get("acceptance_ids") or []):
            if str(aid) in gate_ids:
                edges.append({"from": "task:" + tid, "to": "gate:" + str(aid),
                              "relation": "verified_by"})
    gate_statement = _statement_gate_map(gates, statements)
    for gate in gates:
        gid = str(gate.get("gate_id") or gate.get("acceptance_id") or "")
        nodes["gate:" + gid] = {"id": "gate:" + gid, "kind": "acceptance_gate",
                                "gate_id": gid}
        for sid in (gate.get("statement_ids") or []):
            if str(sid) in known_statement_ids:
                edges.append({"from": "statement:" + str(sid), "to": "gate:" + gid,
                              "relation": "accepted_by"})
        if gate.get("statement_id"):
            edges.append({"from": "statement:" + str(gate.get("statement_id")),
                          "to": "gate:" + gid, "relation": "accepted_by"})
        if (root / "EXECUTION/EVIDENCE_INDEX.json").is_file():
            edges.append({"from": "gate:" + gid, "to": "doc:EXECUTION/EVIDENCE_INDEX.json",
                          "relation": "proven_by"})
    seen_statements = set()
    for statement in all_statements:
        sid = str(statement.get("statement_id") or "")
        if not sid or sid in seen_statements:
            continue
        seen_statements.add(sid)
        nodes["statement:" + sid] = {"id": "statement:" + sid, "kind": "prd_statement",
                                     "statement_id": sid,
                                     "class": statement.get("class"),
                                     "source_locator": statement.get("source_locator")}
        locator = str(statement.get("source_locator") or "")
        match = SOURCE_ANCHOR.match(locator)
        if match:
            path = match.group("path")
            if path in nodes or (root / path).is_file():
                edges.append({"from": "statement:" + sid, "to": "doc:" + path,
                              "relation": "source_locator",
                              "locator": locator})
        tid = str(statement.get("task_id") or "")
        if tid in task_ids:
            edges.append({"from": "statement:" + sid, "to": "task:" + tid,
                          "relation": "assigned_to"})
    if isinstance(der_doc, dict) and der_doc:
        for row in der_doc.get("obligations") or []:
            if not isinstance(row, dict):
                continue
            did = str(row.get("derivation_id") or "")
            if not did or "derivation:" + did not in nodes:
                continue
            for sid in row.get("source_statement_ids") or []:
                if "statement:" + str(sid) in nodes:
                    edges.append({"from": "statement:" + str(sid),
                                  "to": "derivation:" + did,
                                  "relation": "derived_into"})
            for tid in row.get("task_ids") or []:
                if "task:" + str(tid) in nodes:
                    edges.append({"from": "derivation:" + did,
                                  "to": "task:" + str(tid),
                                  "relation": "implemented_by"})
            for aid in row.get("acceptance_ids") or []:
                if "gate:" + str(aid) in nodes:
                    edges.append({"from": "derivation:" + did,
                                  "to": "gate:" + str(aid),
                                  "relation": "accepted_by"})
    expected_docs = {"PACKAGE_INDEX.md", "ONEPACK_PLAN.json",
                     "EXECUTION/ACCEPTANCE.json", "HANDOFF.md", "START_HERE.md"}
    if (root / "CURRENT_SPEC/PRD_INDEX.md").is_file():
        expected_docs.add("CURRENT_SPEC/PRD_INDEX.md")
    if (root / "CURRENT_SPEC/TECH_DESIGN_INDEX.md").is_file():
        expected_docs.add("CURRENT_SPEC/TECH_DESIGN_INDEX.md")
    for rel in ("START_HERE.md", "PACKAGE_INDEX.md", "AGENTS.md"):
        if (root / rel).is_file() or rel in expected_docs:
            for target in ("PACKAGE_INDEX.md", "CURRENT_SPEC/PRD_INDEX.md",
                           "CURRENT_SPEC/TECH_DESIGN_INDEX.md", "ONEPACK_PLAN.json",
                           "EXECUTION/ACCEPTANCE.json", "HANDOFF.md"):
                if target in expected_docs or (root / target).is_file():
                    edges.append({"from": "doc:" + rel, "to": "doc:" + target,
                                  "relation": "links_to"})
    registry = _load(root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
    registry_sources = {str(row.get("id")): row for row in registry.get("sources") or []
                        if isinstance(row, dict)} if isinstance(registry, dict) else {}
    versions = {}
    if (root / "EXECUTION/SOURCE_INDEX").is_dir():
        for path in sorted((root / "EXECUTION/SOURCE_INDEX").glob("*.json")):
            doc = _load(path, {})
            if not isinstance(doc, dict):
                continue
            sid = str(doc.get("source_id") or path.stem)
            source_row = registry_sources.get(sid) or {}
            versions[sid] = {
                "version": str(doc.get("version") or doc.get("source_version")
                               or source_row.get("version") or ""),
                "supersedes": doc.get("supersedes", source_row.get("supersedes")),
            }
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": GRAPH_KIND,
        "package": str((plan.get("package") or {}).get("name") or "OnePack"),
        "plan_digest": str(plan.get("plan_digest") or ((
            _load(root / "construction/effective-plan.json", {}) or {}).get("plan_digest")) or ""),
        "source_versions": versions,
        "prd_index_sha256": _sha(root / "EXECUTION/PRD_INDEX.json")
        if (root / "EXECUTION/PRD_INDEX.json").is_file() else "",
        "acceptance_sha256": _sha(root / "EXECUTION/ACCEPTANCE.json")
        if (root / "EXECUTION/ACCEPTANCE.json").is_file() else "",
        "nodes": list(nodes.values()),
        "edges": edges,
        "counts": {
            "documents": sum(1 for n in nodes.values() if n["kind"] == "document"),
            "statements": len(statements),
            "starts": len(starts),
            "tasks": len(tasks),
            "gates": len(gates),
            "edges": len(edges),
        },
    }


def _entry_pointers(root: Path, findings: list[tuple]) -> None:
    for rel in ("AGENTS.md", "START_HERE.md", "CLAUDE.md"):
        path = root / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for token in PATH_TOKEN.findall(text):
            value = token.strip()
            if not value or " " in value:
                continue
            if value.startswith(COMMAND_PREFIX):
                continue
            allowed_prefix = ("EXECUTION/", "construction/", "CURRENT_SPEC/", "state/",
                              "scripts/", "docs/", "MODEL/", "SCHEMAS/", "vendor/")
            if not (value.startswith(allowed_prefix)
                    or value.endswith((".md", ".json", ".py", ".yaml", ".yml"))):
                continue
            if value.startswith(("http://", "https://", "file://")):
                continue
            if not (root / value).exists():
                findings.append(("P1", "DOC_ENTRY_POINTER_BROKEN", rel,
                                 f"entry document points to missing `{value}`",
                                 "Fix the pointer or generate the target document."))


def _locator_problem(root: Path, locator: str) -> str | None:
    match = SOURCE_ANCHOR.match(locator or "")
    if not match:
        return "source locator is not path#Lx[-Ly]"
    rel = match.group("path")
    if Path(rel).is_absolute():
        return "source locator is an absolute path outside the package"
    path = (root / rel).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return "source locator escapes the package"
    if not path.is_file():
        return f"source file is missing: {rel}"
    try:
        total = len(path.read_text(encoding="utf-8-sig").splitlines())
    except Exception:
        return f"source file is unreadable: {rel}"
    start = int(match.group("start"))
    end = int(match.group("end") or start)
    if start < 1 or end < start or end > total:
        return f"source line range L{start}-L{end} is outside {rel} ({total} lines)"
    return None


def check_document_graph(root: Path) -> list[tuple]:
    findings: list[tuple] = []

    def add(sev, code, path, issue, fix):
        findings.append((sev, code, path, issue, fix))

    plan = _load(root / "construction/effective-plan.json", {}) or {}
    if not isinstance(plan, dict) or not plan:
        plan = _load(root / "ONEPACK_PLAN.json", {}) or {}
    if not isinstance(plan, dict):
        plan = {}
    index = _ledger(root, "PRD", "EXECUTION/PRD_INDEX.json")
    acceptance_doc = _load(root / "EXECUTION/ACCEPTANCE.json", {}) or {}
    acceptance = acceptance_doc.get("gates") if isinstance(acceptance_doc, dict) else []
    acceptance = [g for g in (acceptance or []) if isinstance(g, dict)]
    if not acceptance:
        acceptance = [g for g in (plan.get("acceptance") or []) if isinstance(g, dict)]
    statements = [s for s in (index.get("statements") or []) if isinstance(s, dict)]
    known_statement_ids = {str(s.get("statement_id")) for s in statements}
    all_statements = list(statements)
    source_dir = root / "EXECUTION/SOURCE_INDEX"
    if source_dir.is_dir():
        for source_path in sorted(source_dir.glob("*.json")):
            source_doc = _load(source_path, {})
            if isinstance(source_doc, dict):
                rows = [s for s in source_doc.get("statements") or []
                        if isinstance(s, dict)]
                known_statement_ids |= {str(s.get("statement_id")) for s in rows}
                all_statements.extend(rows)
    tasks = [t for t in (plan.get("tasks") or []) if isinstance(t, dict)]
    starts = [s for s in (plan.get("starts") or []) if isinstance(s, dict)]
    task_ids = {str(t.get("task_id")) for t in tasks}
    gate_ids = _gate_ids(acceptance)

    graph_path = root / "DOCUMENT_GRAPH.json"
    graph = _load(graph_path, None)
    if not isinstance(graph, dict):
        add("P1", "DOC_GRAPH_MISSING", "DOCUMENT_GRAPH.json",
            "Generated package has no resolvable document graph.",
            "Rebuild with build_onepack.py.")
    else:
        nodes = {str(n.get("id")): n for n in graph.get("nodes") or []
                 if isinstance(n, dict) and n.get("id")}
        for node_id, node in nodes.items():
            rel = str(node.get("path") or "")
            if rel and not (root / rel).is_file():
                add("P1", "DOC_NODE_MISSING", rel,
                    f"document graph node {node_id!r} points to a missing file.",
                    "Regenerate the graph after the package is complete.")
            declared = str(node.get("sha256") or "")
            if rel and declared and (root / rel).is_file():
                if _sha(root / rel) != declared:
                    add("P2", "DOC_NODE_STALE", rel,
                        f"document graph digest for {rel!r} is stale.",
                        "Regenerate the graph from the current document.")
        for edge in graph.get("edges") or []:
            if not isinstance(edge, dict):
                continue
            if str(edge.get("from")) not in nodes or str(edge.get("to")) not in nodes:
                add("P1", "DOC_EDGE_UNRESOLVED", "DOCUMENT_GRAPH.json",
                    f"edge {edge.get('from')!r} -> {edge.get('to')!r} has a missing endpoint.",
                    "Regenerate the graph; do not hand-edit it.")

    for statement in statements:
        sid = str(statement.get("statement_id") or "")
        locator = str(statement.get("source_locator") or "")
        problem = _locator_problem(root, locator)
        if problem:
            add("P1", "DOC_SOURCE_UNRESOLVED", "EXECUTION/PRD_INDEX.json",
                f"{sid}: {problem}", "Rebuild the PRD index from a packaged source.")
        if str(statement.get("class") or "").upper() == "REFERENCE":
            continue
        tid = str(statement.get("task_id") or "")
        if tid not in task_ids:
            add("P1", "DOC_STATEMENT_UNTASKED", "EXECUTION/PRD_INDEX.json",
                f"{sid}: task {tid!r} is not in the plan.",
                "Assign every indexed statement to a real Task.")
        gates = _statement_gate_map(acceptance, statements).get(sid, [])
        if not gates:
            add("P1", "DOC_STATEMENT_UNACCEPTED", "EXECUTION/ACCEPTANCE.json",
                f"{sid}: no acceptance gate carries this statement.",
                "Bind a gate via statement_id/statement_ids.")
    for task in tasks:
        tid = str(task.get("task_id") or "")
        rel = f"construction/tasks/{tid}.md"
        if not (root / rel).is_file():
            add("P1", "DOC_CONTEXT_MISSING", rel,
                f"Task {tid} has no context document.", "Rebuild the package.")
        for req in (task.get("source_requirements") or []):
            value = str(req)
            if known_statement_ids and value.startswith("REQ-") and value not in known_statement_ids:
                add("P1", "DOC_TASK_SOURCE_UNKNOWN", rel,
                    f"Task {tid} cites unknown statement {req!r}.",
                    "Point source_requirements at indexed statements.")
        for aid in (task.get("acceptance_ids") or []):
            if str(aid) not in gate_ids:
                add("P1", "DOC_ACCEPTANCE_UNKNOWN", rel,
                    f"Task {tid} cites acceptance {aid!r} that is not in ACCEPTANCE.json.",
                    "Bind the Task to a real gate.")
    for start in starts:
        sid = str(start.get("start_id") or "")
        rel = f"construction/starts/{sid}.md"
        if not (root / rel).is_file():
            add("P1", "DOC_CONTEXT_MISSING", rel,
                f"START {sid} has no context document.", "Rebuild the package.")
        int_id = str(start.get("integration_acceptance_id") or "")
        if int_id and int_id not in gate_ids:
            add("P1", "DOC_ACCEPTANCE_UNKNOWN", rel,
                f"START {sid} cites integration gate {int_id!r} that is not in ACCEPTANCE.json.",
                "Bind the START to a real integration gate.")
    required_docs = ["PACKAGE_INDEX.md", "START_HERE.md", "STARTS.md",
                     "PACKAGE_STATUS.json"]
    if _ledger(root, "PRD", "EXECUTION/PRD_INDEX.json").get("statements"):
        required_docs.append("CURRENT_SPEC/PRD_INDEX.md")
    if _ledger(root, "TECH_DESIGN", "EXECUTION/TECH_DESIGN_INDEX.json").get("statements"):
        required_docs.append("CURRENT_SPEC/TECH_DESIGN_INDEX.md")
    if (root / "EXECUTION/PRD_DERIVATION.json").is_file():
        required_docs.append("CURRENT_SPEC/PRD_DERIVATION.md")
    for rel in required_docs:
        if not (root / rel).is_file():
            add("P1", "DOC_HUMAN_INDEX_MISSING", rel,
                f"Generated package has no {rel}.", "Rebuild with build_onepack.py.")
    _entry_pointers(root, findings)
    return findings


def refresh(root: Path) -> list[str]:
    """Regenerate the state-dependent document projections in place."""
    plan = _load(root / "construction/effective-plan.json", {}) or _load(
        root / "ONEPACK_PLAN.json", {}) or {}
    acc_doc = _load(root / "EXECUTION/ACCEPTANCE.json", {}) or {}
    acceptance = [g for g in (acc_doc.get("gates") or []) if isinstance(g, dict)]
    if not acceptance:
        acceptance = [g for g in (plan.get("acceptance") or []) if isinstance(g, dict)]
    index = _ledger(root, "PRD", "EXECUTION/PRD_INDEX.json")
    state = _load(root / "state/STATE.json", {}) or _load(root / "EXECUTION/STATE.json", {}) or {}
    paths = []
    package_index = render_package_index_md(root, plan, state, acceptance)
    (root / "PACKAGE_INDEX.md").write_text(package_index, encoding="utf-8")
    paths.append("PACKAGE_INDEX.md")
    graph = build_graph(root, plan, index, acceptance)
    (root / "DOCUMENT_GRAPH.json").write_text(
        json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    paths.append("DOCUMENT_GRAPH.json")
    return paths


def build_outputs(root: Path, plan: dict, acceptance: list[dict]) -> dict:
    """Documents that build_onepack writes alongside the machine ledgers."""
    state = _load(root / "state/STATE.json", {}) or _load(root / "EXECUTION/STATE.json", {}) or {}
    index = _ledger(root, "PRD", "EXECUTION/PRD_INDEX.json")
    outputs: dict[str, object] = {}
    if isinstance(index, dict) and index.get("statements"):
        outputs["CURRENT_SPEC/PRD_INDEX.md"] = render_prd_index_md(root, index, plan, acceptance)
    td = _ledger(root, "TECH_DESIGN", "EXECUTION/TECH_DESIGN_INDEX.json")
    if isinstance(td, dict) and td.get("statements"):
        rendered = render_td_index_md(root, td, plan, acceptance)
        if rendered:
            outputs["CURRENT_SPEC/TECH_DESIGN_INDEX.md"] = rendered
    outputs["PACKAGE_INDEX.md"] = render_package_index_md(root, plan, state, acceptance)
    outputs["START_HERE.md"] = render_start_here(root, plan, state)
    outputs["STARTS.md"] = render_starts_md(root, plan.get("starts") or [])
    outputs["DOCUMENT_GRAPH.json"] = build_graph(root, plan, index, acceptance)
    package = plan.get("package") if isinstance(plan.get("package"), dict) else {}
    outputs["PACKAGE_STATUS.json"] = {
        "schema_version": "1.0",
        "generated_from": "state/STATE.json",
        "package": package.get("name"),
        "version": package.get("version"),
        "phase": "PREPARED_NOT_EXECUTED",
        "plan_digest": str(plan.get("plan_digest") or state.get("plan_digest") or ""),
        "counts": {
            "starts": len(plan.get("starts") or []),
            "tasks": len(plan.get("tasks") or []),
            "acceptance": len(acceptance),
        },
        "product_code": "NOT_IMPLEMENTED",
        "acceptance": "NOT_RUN",
        "current_start": state.get("current_start"),
        "current_task": state.get("current_task"),
        "next_legal_action": (state.get("next_legal_action")
                              if isinstance(state.get("next_legal_action"), dict) else {}),
        "documents": {
            "package_index": "PACKAGE_INDEX.md",
            "prd_index": "CURRENT_SPEC/PRD_INDEX.md",
            "document_graph": "DOCUMENT_GRAPH.json",
            "start_here": "START_HERE.md",
        },
        "_note": "View generated from the plan and state; do not edit independently.",
    }
    readme = root / "CURRENT_SPEC/README.md"
    if not readme.is_file() or readme.stat().st_size < 40:
        outputs["CURRENT_SPEC/README.md"] = (
            "# Contracts\n\n"
            "This directory holds the project contracts and the trace indexes.\n\n"
            "- `PRD_INDEX.md`: PRD clauses indexed to Tasks and gates.\n"
            "- `TECH_DESIGN_INDEX.md`: technical-design clauses (when present).\n"
            "- `contracts/`: project contract files.\n\n"
            "The machine ledgers remain `EXECUTION/PRD_INDEX.json` and "
            "`EXECUTION/ACCEPTANCE.json`; these markdown files are generated views.\n")
    return outputs


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if args.refresh:
        paths = refresh(root)
        print(json.dumps({"status": "UPDATED", "paths": paths}, ensure_ascii=False, indent=2))
        return 0
    findings = check_document_graph(root)
    print(json.dumps({"status": "FAIL" if any(f[0] == "P1" for f in findings) else "PASS",
                      "findings": [{"severity": s, "code": c, "path": p,
                                    "issue": i, "fix": x} for s, c, p, i, x in findings]},
                     ensure_ascii=False, indent=2))
    return 1 if any(f[0] == "P1" for f in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
