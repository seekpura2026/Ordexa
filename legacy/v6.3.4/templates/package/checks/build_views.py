#!/usr/bin/env python3
"""Generate a canonical machine-readable view of package state.

Prose views (START_HERE, DESK_REVIEW) may add narrative, but counts/status/
gate references must come from this view and must not be hand-maintained.
`state/STATE.json` is the execution source; older packages write
`EXECUTION/STATE.json`, and both shapes are read.

Usage:
  python3 -I checks/build_views.py --root .
  python3 -I checks/build_views.py --root . --check
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

CLOSED_START = {"CLOSED_DONE", "CLOSED", "COMPLETED", "DONE"}
DONE_TASK = {"DONE", "COMMITTED", "CLOSED_DONE"}
PASSED_GATE = {"PASS", "PASSED", "DONE", "COMPLETE", "CLOSED_DONE"}
GENERATED_BEGIN = "<!-- generated:current-state -->"
GENERATED_END = "<!-- /generated:current-state -->"


def load(p: Path, default=None):
    if not p.is_file():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def state_path(root: Path) -> Path | None:
    for rel in ("state/STATE.json", "EXECUTION/STATE.json"):
        if (root / rel).is_file():
            return root / rel
    return None


def state_doc(root: Path) -> tuple[dict, str]:
    path = state_path(root)
    if path is None:
        return {}, ""
    doc = load(path, {}) or {}
    return (doc if isinstance(doc, dict) else {}), path.relative_to(root).as_posix()


def handoff_doc(root: Path) -> dict:
    for rel in ("HANDOFF.json", "EXECUTION/HANDOFF.json"):
        doc = load(root / rel, {})
        if isinstance(doc, dict) and doc:
            return doc
    return {}


def a11y_summary(root: Path) -> dict:
    """Expose scan coverage, lower-impact violations and incomplete items.

    The handoff must not lose what a passing automated scan did not cover:
    ``impact`` sorts violations, it does not hide them, and ``incomplete``
    items stay visible for review.
    """
    index = load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
    runs = 0
    legacy = 0
    violations: dict[str, int] = {}
    incomplete = 0
    engines: set[str] = set()
    seen: set[str] = set()
    for record in index.get("records") or []:
        if not isinstance(record, dict):
            continue
        artifacts = record.get("artifacts")
        rows = artifacts if isinstance(artifacts, list) else []
        for row in rows:
            rel = str(row.get("path") or "") if isinstance(row, dict) else str(row or "")
            if not rel or "axe" not in rel.lower().split("/")[-1].lower():
                continue
            if rel in seen:
                continue
            seen.add(rel)
            path = (root / rel).resolve()
            try:
                path.relative_to(root.resolve())
            except ValueError:
                continue
            if not path.is_file():
                continue
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(doc, dict):
                continue
            engine = doc.get("testEngine") if isinstance(doc.get("testEngine"), dict) else {}
            if not engine.get("name"):
                legacy += 1
                continue
            runs += 1
            engines.add(f"{engine.get('name')}@{engine.get('version') or '?'}")
            for violation in doc.get("violations") or []:
                if not isinstance(violation, dict):
                    violations["UNKNOWN"] = violations.get("UNKNOWN", 0) + 1
                    continue
                impact = str(violation.get("impact") or "unknown").lower()
                violations[impact] = violations.get(impact, 0) + 1
            incomplete += len(doc.get("incomplete") or [])
    return {"native_runs": runs, "legacy_summaries": legacy,
            "violations": dict(sorted(violations.items())),
            "incomplete": incomplete, "engines": sorted(engines)}


def _next_action(handoff: dict, state: dict):
    action = handoff.get("next_legal_action")
    if isinstance(action, dict):
        return action
    if isinstance(action, str) and action.strip():
        return {"type": action, "target": "", "owner": ""}
    raw = state.get("next_legal_action")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        return {"type": raw, "target": "", "owner": ""}
    return {}


def build(root: Path):
    state, state_rel = state_doc(root)
    handoff = handoff_doc(root)
    pkg = load(root / "PACKAGE_STATUS.json", {}) or {}
    gate = load(root / "EXECUTION/DOMAIN_GATE.json", {}) or {}
    lint = load(root / "EXECUTION/DOMAIN_LINT.json", {}) or {}
    blockers = load(root / "EXECUTION/BLOCKERS.json", {}) or {}
    package = state.get("package") if isinstance(state.get("package"), dict) else {}
    if not package:
        package = {key: state.get(key) for key in
                   ("package_version", "plan_digest", "product_status") if state.get(key)}
    chain_doc = load(root / "EXECUTION/CHAIN.json", {}) or {}
    chain = handoff.get("chain") if isinstance(handoff.get("chain"), dict) else {}
    if isinstance(chain_doc, dict) and chain_doc.get("chain_id"):
        chain = {"id": chain_doc.get("chain_id"),
                 "status": chain_doc.get("status") or chain.get("status") or "PAUSED",
                 "plan_digest": (chain.get("plan_digest")
                                 or state.get("plan_digest"))}
    if not chain:
        chain = {"plan_digest": state.get("plan_digest"),
                 "status": state.get("chain_status") or state.get("release_status")}
    blocker_ids = [str(b.get("id")) for b in blockers.get("blockers") or []
                   if isinstance(b, dict) and str(b.get("status") or "").upper() == "OPEN"]
    for row in handoff.get("blockers") or []:
        code = str(row.get("code") if isinstance(row, dict) else row)
        if code and code not in blocker_ids:
            blocker_ids.append(code)
    return {
        "schema_version": "1.0",
        "kind": "PACKAGE_VIEW",
        "as_of": state.get("as_of") or handoff.get("as_of"),
        "state_source": state_rel,
        "package": package,
        "authorization": {"ref": state.get("authorization_ref") or "EXECUTION/AUTHORIZATION.json",
                          "status": (load(root / "EXECUTION/AUTHORIZATION.json", {}) or {}).get("status")},
        "chain": chain,
        "counts": pkg.get("counts", {}),
        "domain_gate": {"result": gate.get("result"), "gate_result": gate.get("gate_result"),
                        "packs": gate.get("pack_count"), "tasks": gate.get("task_count"),
                        "statements": gate.get("statement_count"),
                        "finding_counts": gate.get("finding_counts")},
        "domain_lint": {"result": lint.get("result"), "finding_counts": lint.get("finding_counts")},
        "blockers": blocker_ids,
        "next_legal_action": _next_action(handoff, state),
        "a11y": a11y_summary(root),
    }


def build_starts_md(root: Path) -> str:
    try:
        import package_docs
        return package_docs.render_starts_md(root)
    except Exception:
        pass
    state = (load(root / "state/STATE.json", {}) or load(root / "EXECUTION/STATE.json", {})) or {}
    starts_doc = load(root / "EXECUTION/STARTS.json", {}) or {}
    starts = [s for s in (starts_doc.get("starts") or []) if isinstance(s, dict)]
    as_of = state.get("as_of") or ""
    lines = [
        "# STARTS (view)",
        "",
        f"> Generated from `EXECUTION/STARTS.json` + `state/STATE.json`; as_of: `{as_of}`. Do not edit by hand.",
        "",
        "| START | objective | tasks | status | depends_on | entry gate | exit gate |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in starts:
        tasks = ", ".join(str(t) for t in (s.get("task_ids") or []))
        deps = ", ".join(str(d) for d in (s.get("depends_on") or [])) or "-"
        entry = (s.get("entry_gate") or {}).get("result") or "NOT_RUN"
        exit_gate = s.get("exit_gate") or []
        if isinstance(exit_gate, list):
            exit_text = ", ".join(str(x) for x in exit_gate) or "-"
        else:
            exit_text = str(exit_gate)
        row = [str(s.get("start_id") or ""), str(s.get("objective") or ""), tasks,
               str(s.get("status") or ""), deps, str(entry), exit_text]
        row = [cell.replace("|", "\\|").replace("\n", " ") for cell in row]
        lines.append("| " + " | ".join(row) + " |")
    if not starts:
        lines.append("| - | - | - | - | - | - | - |")
    return "\n".join(lines) + "\n"


def _passed_gate(row: dict) -> bool:
    value = str(row.get("status") or row.get("result") or "").upper()
    return value in PASSED_GATE


def build_start_here(root: Path) -> str | None:
    """Rewrite the entry page's state lines from the current ledgers.

    START_HERE is a projection, not a frozen claim: after a close it must not
    still say every acceptance row is NOT_RUN. Narrative stays; only the three
    state lines and the generated block are replaced.
    """
    path = root / "START_HERE.md"
    if not path.is_file():
        return None
    state, state_rel = state_doc(root)
    handoff = handoff_doc(root)
    starts_doc = load(root / "EXECUTION/STARTS.json", {}) or {}
    tasks_doc = load(root / "EXECUTION/TASKS.json", {}) or {}
    acc_doc = load(root / "EXECUTION/ACCEPTANCE.json", {}) or {}
    starts = [s for s in (starts_doc.get("starts") or []) if isinstance(s, dict)]
    tasks = [t for t in (tasks_doc.get("tasks") or []) if isinstance(t, dict)]
    gates = [g for g in (acc_doc.get("gates") or []) if isinstance(g, dict)]
    closed = sum(1 for s in starts
                 if str(s.get("start_status") or s.get("status") or "").upper() in CLOSED_START)
    done_tasks = sum(1 for t in tasks if str(t.get("status") or "").upper() in DONE_TASK)
    passed = sum(1 for g in gates if _passed_gate(g))
    chain_doc = load(root / "EXECUTION/CHAIN.json", {}) or {}
    chain_doc = chain_doc if isinstance(chain_doc, dict) else {}
    chain_id = str(chain_doc.get("chain_id") or "")
    chain_live = str(chain_doc.get("status") or "").upper()
    if chain_live:
        chain_status = "CLOSED_DONE" if chain_live == "COMPLETE" else chain_live
    elif starts and closed == len(starts):
        chain_status = "CLOSED_DONE"
    elif closed or done_tasks or passed:
        chain_status = "EXECUTING"
    else:
        chain_status = ""
    current = handoff.get("current") if isinstance(handoff.get("current"), dict) else {}
    cur_start = current.get("start_id") or state.get("current_start")
    cur_task = current.get("task_id") or state.get("current_task")
    action = _next_action(handoff, state)
    lines = path.read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    skipping = False
    for line in lines:
        if line.startswith(GENERATED_BEGIN):
            skipping = True
            continue
        if line.startswith(GENERATED_END):
            skipping = False
            continue
        if skipping:
            continue
        if line.startswith("- 状态：") and chain_status:
            out.append(f"- 状态：`{chain_status}`（由 `{state_rel or 'state/STATE.json'}` 与 "
                       f"`EXECUTION/STARTS.json` 生成）")
            continue
        if line.startswith("- 业务代码：") and done_tasks:
            out.append(f"- 业务代码：`{done_tasks}/{len(tasks)} Task 已提交或完成`")
            continue
        if line.startswith("- 独立审计："):
            gate = load(root / "EXECUTION/TEAM_AUDIT_GATE.json", {}) or {}
            gate_status = str((gate or {}).get("result") or "NOT_GENERATED").upper()
            out.append(f"- 独立审计：gate `{gate_status}`；审计计划与角色 packet 由 finalize build 的 "
                       "`team-audit-prepare` 生成，receipt 在 `EXECUTION/` 下；"
                       "`start` 要求 gate 为 PASS 或 PASS_WITH_LIMITATIONS。")
            continue
        if starts and line.startswith("- START："):
            unfinished = len(gates) - passed
            tail = "）" if not unfinished else f"，其余 {unfinished} 项未通过）"
            out.append(f"- START：{len(starts)}（已完成 {closed}/{len(starts)}）；"
                       f"Task：{len(tasks)}（已完成 {done_tasks}/{len(tasks)}）；"
                       f"Acceptance：{len(gates)}（已通过 {passed}{tail}")
            continue
        out.append(line)
    if not starts:
        return "\n".join(out) + "\n"
    block = [
        GENERATED_BEGIN,
        "## 当前阶段（由状态账本生成，勿手改）",
        "",
        f"- state_source: `{state_rel or 'state/STATE.json'}`",
        f"- chain: {chain_id or '-'} / {chain_live or '-'}",
        f"- current START / Task: {cur_start or '-'} / {cur_task or '-'}",
        f"- 已完成 START: {closed}/{len(starts)}；已通过 Acceptance: {passed}/{len(gates)}",
        f"- next_legal_action: {action.get('type') or '-'} — {action.get('target') or '-'}",
        "",
    ]
    a11y = a11y_summary(root)
    if a11y["native_runs"] or a11y["legacy_summaries"]:
        block.append(f"- A11y: {a11y['native_runs']} native run(s)；"
                     f"violations: {a11y['violations'] or 'none'}；"
                     f"incomplete: {a11y['incomplete']}；"
                     f"legacy summaries: {a11y['legacy_summaries']}")
        block.append("")
    block += [
        "| START | status | tasks |",
        "|---|---|---|",
    ]
    for row in starts:
        tasks_text = ", ".join(str(t) for t in (row.get("task_ids") or [])) or "-"
        block.append(f"| {row.get('start_id') or ''} | "
                     f"{row.get('start_status') or row.get('status') or ''} | {tasks_text} |")
    block.append(GENERATED_END)
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out + [""] + block) + "\n"


def write_views(root: Path) -> list[str]:
    """Regenerate every derived view from the current ledgers."""
    out = build(root)
    p = root / "EXECUTION/VIEWS.json"
    sp = root / "STARTS.md"
    hp = root / "START_HERE.md"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sp.write_text(build_starts_md(root), encoding="utf-8")
    paths = ["EXECUTION/VIEWS.json", "STARTS.md"]
    start_here_text = build_start_here(root)
    if start_here_text is not None:
        hp.write_text(start_here_text, encoding="utf-8")
        paths.append("START_HERE.md")
    return paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if args.check:
        out = build(root)
        starts_text = build_starts_md(root)
        start_here_text = build_start_here(root)
        p = root / "EXECUTION/VIEWS.json"
        sp = root / "STARTS.md"
        hp = root / "START_HERE.md"
        current = load(p)
        current_starts = sp.read_text(encoding="utf-8") if sp.is_file() else None
        current_entry = hp.read_text(encoding="utf-8") if hp.is_file() else None
        entry_ok = start_here_text is None or current_entry == start_here_text
        ok = current == out and current_starts == starts_text and entry_ok
        print(json.dumps({"status": "PASS" if ok else "FAIL",
                          "paths": ["EXECUTION/VIEWS.json", "STARTS.md", "START_HERE.md"],
                          "views_match": current == out,
                          "starts_match": current_starts == starts_text,
                          "entry_match": entry_ok},
                         ensure_ascii=False, indent=2))
        raise SystemExit(0 if ok else 1)
    paths = write_views(root)
    print(json.dumps({"status": "UPDATED", "paths": paths,
                      "counts": build(root)["counts"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
