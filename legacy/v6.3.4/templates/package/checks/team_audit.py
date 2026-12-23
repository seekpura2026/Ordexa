#!/usr/bin/env python3
"""Independent team audit for a generated one-pack.

The script prepares role packets, validates independent review receipts and
writes a machine gate. It does not run an LLM itself: the host agent launches
one fresh reviewer context per role, and each reviewer writes only its receipt.

Usage:
  python3 -I scripts/team_audit.py prepare --root .
  python3 -I scripts/team_audit.py verify  --root . --write
  python3 -I scripts/team_audit.py report  --root .
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import path_safety  # noqa: E402
import quality_rules  # noqa: E402

ROLE_ORDER = [
    "PRD_COVERAGE",
    "SOURCE_COVERAGE",
    "SOURCE_INTEGRITY",
    "DOMAIN_ARCH",
    "TEST_ACCEPTANCE",
    "EXECUTION_START",
    "SECURITY_RELEASE",
    "UX_DESIGN",
    "E2E_RELEASE",
]


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write(path: Path, data, root: Path | None = None) -> None:
    text = data if isinstance(data, str) else (
        json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    if root is not None:
        path_safety.write_text(root, path, text)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def effective(root: Path):
    doc = load(root / "construction/effective-plan.json", {}) or {}
    if isinstance(doc, dict) and doc.get("tasks"):
        return doc
    doc = load(root / "ONEPACK_PLAN.json", {}) or {}
    return doc if isinstance(doc, dict) else {}


def plan_digest(root: Path) -> str:
    eff = load(root / "construction/effective-plan.json", {}) or {}
    if isinstance(eff, dict) and eff.get("plan_digest"):
        return str(eff["plan_digest"])
    plan = load(root / "ONEPACK_PLAN.json", {}) or {}
    return digest(json.dumps(plan, ensure_ascii=False, sort_keys=True))


def decisions_digest(root: Path, plan: dict) -> str | None:
    rel = str(plan.get("plan_decisions_path") or "PLAN_DECISIONS.md")
    path = (root / rel).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return None
    if not path.is_file():
        return None
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _doc_path(doc: dict) -> str:
    if not isinstance(doc, dict):
        return ""
    if doc.get("source_path"):
        return str(doc.get("source_path") or "")
    meta = doc.get("prd") or doc.get("tech_design") or {}
    return str(meta.get("path") or "") if isinstance(meta, dict) else ""


def source_documents(root: Path):
    registry = load(root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
    mode = str(registry.get("mode") or "").upper() if isinstance(registry, dict) else ""
    if not mode:
        plan = effective(root)
        compiler = plan.get("compiler") if isinstance(plan.get("compiler"), dict) else {}
        mode = str(compiler.get("source_mode") or plan.get("source_mode") or "PRD_ONLY").upper()
    docs = []
    source_dir = root / "EXECUTION/SOURCE_INDEX"
    if source_dir.is_dir() and any(source_dir.glob("*.json")):
        for path in sorted(source_dir.glob("*.json")):
            doc = load(path, {}) or {}
            if not isinstance(doc, dict):
                continue
            source_key = str(doc.get("source_id") or path.stem)
            source_kind = str(doc.get("kind") or "PRD").upper()
            docs.append((source_key, source_kind, doc))
        return mode, docs
    if mode in {"PRD_ONLY", "DUAL"}:
        docs.append(("prd", "PRD", load(root / "EXECUTION/PRD_INDEX.json", {}) or {}))
    if mode in {"TECH_DESIGN_ONLY", "DUAL"}:
        docs.append(("tech_design", "TECH_DESIGN",
                     load(root / "EXECUTION/TECH_DESIGN_INDEX.json", {}) or {}))
    return mode, docs


def current(root: Path):
    plan = effective(root)
    starts = [s for s in (plan.get("starts") or []) if isinstance(s, dict)]
    tasks = [t for t in (plan.get("tasks") or []) if isinstance(t, dict)]
    mode, docs = source_documents(root)
    sections, statements, sources = [], [], []
    for source_key, source_kind, doc in docs:
        source_rows = [s for s in (doc.get("sections") or []) if isinstance(s, dict)]
        statement_rows = [s for s in (doc.get("statements") or []) if isinstance(s, dict)]
        for row in source_rows:
            tagged = dict(row)
            tagged["source_key"] = source_key
            tagged["source_kind"] = source_kind
            sections.append(tagged)
        for row in statement_rows:
            tagged = dict(row)
            tagged["source_key"] = source_key
            tagged["source_kind"] = source_kind
            statements.append(tagged)
        sources.append({"source_key": source_key, "source_kind": source_kind,
                        "path": _doc_path(doc),
                        "sections": len(source_rows), "statements": len(statement_rows)})
    acc = load(root / "EXECUTION/ACCEPTANCE.json", {}) or {}
    gates = [g for g in (acc.get("gates") or []) if isinstance(g, dict)]
    sys_start = str(plan.get("system_start_id") or "START_SYSTEM_VERIFY")
    domain_tasks = [t for t in tasks if str(t.get("verification_scope") or "").upper() != "SYSTEM"]
    domain_starts = [s for s in starts if str(s.get("start_id")) != sys_start]
    ui_tasks = [t for t in domain_tasks if quality_rules.is_ui_task(t)]
    journeys = [j for j in (plan.get("journey_registry") or []) if isinstance(j, dict)]
    deployment = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
    bindings_doc = load(root / "EXECUTION/COVERAGE_BINDINGS.json", {}) or {}
    bindings = [b for b in (bindings_doc.get("bindings") or []) if isinstance(b, dict)]
    source_bindings_doc = load(root / "EXECUTION/SOURCE_BINDINGS.json", {}) or {}
    source_bindings = [b for b in (source_bindings_doc.get("bindings") or [])
                       if isinstance(b, dict)]
    pages_doc = load(root / "MODEL/pages.json", {}) or {}
    providers_doc = load(root / "MODEL/providers.json", {}) or {}
    transactions_doc = load(root / "MODEL/transactions.json", {}) or {}
    return {
        "plan": plan, "starts": starts, "tasks": tasks,
        "sections": sections, "statements": statements, "gates": gates,
        "source_mode": mode, "sources": sources, "coverage_bindings": bindings,
        "source_bindings": source_bindings, "_root": root,
        "model_pages": [p for p in (pages_doc.get("pages") or []) if isinstance(p, dict)],
        "model_providers": [p for p in (providers_doc.get("providers") or []) if isinstance(p, dict)],
        "model_transactions": [p for p in (transactions_doc.get("transactions") or [])
                               if isinstance(p, dict)],
        "domain_tasks": domain_tasks, "domain_starts": domain_starts, "ui_tasks": ui_tasks,
        "journeys": journeys, "deployment": deployment,
        "digest": plan_digest(root),
        "decisions_digest": decisions_digest(root, plan),
    }


def ids(items, key: str):
    out = []
    for item in items:
        if isinstance(item, dict) and item.get(key):
            out.append(str(item[key]))
    return sorted(set(out))


def closure_ref_problem(root: Path, ref: str) -> str | None:
    """A CLOSED P0/P1 reference must point at real evidence, not a sentence."""
    value = str(ref or "").strip()
    if not value:
        return "missing"
    if value.startswith("git:"):
        return None if re.fullmatch(r"git:[0-9a-f]{7,64}", value) else "invalid git ref"
    if value.startswith("evidence:"):
        value = value.split(":", 1)[1]
        doc = load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
        ids = {str(r.get("evidence_id")) for r in doc.get("records") or [] if isinstance(r, dict)}
        return None if value in ids else "unknown evidence"
    path = root / value
    if "/" in value and path.is_file():
        return None
    doc = load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
    records = [r for r in doc.get("records") or [] if isinstance(r, dict)]
    if any(str(r.get("evidence_id")) == value or str(r.get("path")) == value for r in records):
        return None
    receipts = load(root / "EXECUTION/REVIEW_RECEIPTS.json", {}) or {}
    if any(str(r.get("receipt_id")) == value or str(r.get("run_id")) == value
           for r in receipts.get("receipts") or [] if isinstance(r, dict)):
        return None
    return "unresolved"


def semantic_facts(c: dict, role_names: set[str]) -> list[dict]:
    """Leaf facts with one owning role. Generated gates are derived, not leaves."""
    facts = []

    def add(fact_id: str, kind: str, owner: str, content) -> None:
        if owner not in role_names:
            owner = "DOMAIN_ARCH" if "DOMAIN_ARCH" in role_names else sorted(role_names)[0]
        facts.append({
            "fact_id": fact_id, "kind": kind, "owner_role": owner,
            "content_digest": digest(json.dumps(content, ensure_ascii=False, sort_keys=True)),
        })

    for st in c.get("statements") or []:
        sid = str(st.get("statement_id") or "")
        source_key = str(st.get("source_key") or "prd")
        source_kind = str(st.get("source_kind") or "").upper()
        if source_kind == "PRD" or (not source_kind and source_key == "prd"):
            owner = "PRD_COVERAGE"
        elif "SOURCE_INTEGRITY" in role_names:
            owner = "SOURCE_INTEGRITY"
        elif "SOURCE_COVERAGE" in role_names:
            owner = "SOURCE_COVERAGE"
        else:
            owner = "DOMAIN_ARCH"
        add(f"STATEMENT:{source_key}:{sid}", "SOURCE_STATEMENT", owner, {
            "source_key": source_key, "statement_id": sid,
            "class": st.get("class"), "section_id": st.get("section_id"),
            "text_sha256": st.get("text_sha256"), "task_id": st.get("task_id"),
            "case_ids": st.get("case_ids") or [],
        })
    for task in c.get("domain_tasks") or []:
        tid = str(task.get("task_id") or "")
        add(f"TASK:{tid}", "TASK", "DOMAIN_ARCH", {
            "task_id": tid, "start_id": task.get("start_id"),
            "transaction_id": task.get("transaction_id"),
            "business_object": task.get("business_object"),
            "observable_outcome": task.get("observable_outcome"),
            "write_paths": task.get("write_paths") or [],
            "test_paths": task.get("test_paths") or [],
            "acceptance_ids": task.get("acceptance_ids") or [],
            "depends_on": task.get("depends_on") or [],
            "provider_ids": task.get("provider_ids") or [],
            "page_ids": task.get("page_ids") or [],
            "journey_ids": task.get("journey_ids") or [],
            "permissions": task.get("permissions") or [],
            "quality_selection": task.get("quality_selection") or [],
            "capability_decision": task.get("capability_decision"),
            "specialist_review_plan": task.get("specialist_review_plan"),
            "slice_basis": task.get("slice_basis"),
            "impact_profile": task.get("impact_profile"),
            "e2e_binding": task.get("e2e_binding"),
            "route_ids": task.get("route_ids") or [],
            "ux_decisions": task.get("ux_decisions") or [],
            "form_friction_contract": task.get("form_friction_contract"),
            "rollback_or_recovery": task.get("rollback_or_recovery"),
            "reviewer_independence": task.get("reviewer_independence"),
            "formal_test_plan": task.get("formal_test_plan") or [],
        })
    for gate in c.get("gates") or []:
        gid = str(gate.get("gate_id") or gate.get("acceptance_id") or "")
        if not gid:
            continue
        # The acceptance contract is the semantic gate, not a hand-maintained
        # field whitelist. Exclude only execution-mutable fields; a change to
        # any business/UX/DB/browser/readback field must change the scope.
        volatile = {"status", "evidence_refs", "evidence_id", "run_id", "result",
                    "completed_at", "limitations", "generated_by"}
        add(f"ACCEPTANCE:{gid}", "ACCEPTANCE", "TEST_ACCEPTANCE", {
            key: value for key, value in gate.items() if key not in volatile
        })
    for binding in c.get("coverage_bindings") or []:
        sid = str(binding.get("statement_id") or "")
        key = str(binding.get("source_key") or "prd")
        binding_owner = ("SOURCE_INTEGRITY" if "SOURCE_INTEGRITY" in role_names
                         else ("SOURCE_COVERAGE" if "SOURCE_COVERAGE" in role_names
                               else "TEST_ACCEPTANCE"))
        volatile = {"status", "verified_at", "run_id", "result"}
        add(f"BINDING:{key}:{sid}", "COVERAGE_BINDING", binding_owner, {
            k: v for k, v in binding.items() if k not in volatile
        })
    finalize_steps = load(c.get("_root") / "EXECUTION/FINALIZE_STEPS.json", {}) if c.get("_root") else {}
    if isinstance(finalize_steps, dict) and finalize_steps.get("steps"):
        add("CONTRACT:finalize_steps", "CONTRACT", "EXECUTION_START", finalize_steps)
    for binding in c.get("source_bindings") or []:
        bid = str(binding.get("binding_id") or "")
        add(f"SOURCE_BINDING:{bid}", "SOURCE_BINDING",
            "SOURCE_INTEGRITY" if "SOURCE_INTEGRITY" in role_names else "DOMAIN_ARCH",
            binding)
    for start in c.get("starts") or []:
        sid = str(start.get("start_id") or "")
        add(f"START:{sid}", "START", "EXECUTION_START", {
            "start_id": sid, "task_ids": start.get("task_ids") or [],
            "depends_on": start.get("depends_on") or start.get("dependencies") or [],
            "integration_journeys": start.get("integration_journeys") or [],
            "stage_scope": start.get("stage_scope") or {},
            "integration_acceptance_id": start.get("integration_acceptance_id"),
            "regression_scope": start.get("regression_scope") or [],
        })
    journey_owner = "E2E_RELEASE" if "E2E_RELEASE" in role_names else "EXECUTION_START"
    for journey in c.get("journeys") or []:
        jid = str(journey.get("journey_id") or "")
        add(f"JOURNEY:{jid}", "JOURNEY", journey_owner, journey)
    page_owner = ("UX_DESIGN" if "UX_DESIGN" in role_names
                  else ("E2E_RELEASE" if "E2E_RELEASE" in role_names else "DOMAIN_ARCH"))
    for page in c.get("model_pages") or []:
        pid = str(page.get("page_id") or "")
        add(f"PAGE:{pid}", "PAGE", page_owner, page)
    for provider in c.get("model_providers") or []:
        pid = str(provider.get("provider_id") or "")
        add(f"PROVIDER:{pid}", "PROVIDER", "SECURITY_RELEASE", provider)
    for transaction in c.get("model_transactions") or []:
        tid = str(transaction.get("transaction_id") or "")
        if not tid:
            continue
        # The whole transaction, including failure_cases, recovery and denial
        # branches, is one domain fact: a change to a failure branch must reach
        # the domain-architecture review even when no Task field changes.
        add(f"MODEL_TRANSACTION:{tid}", "MODEL_TRANSACTION", "DOMAIN_ARCH", transaction)
    for name in ("release_contract", "deployment_contract", "provider_contract",
                 "capability_contract", "runtime_data_policy"):
        value = c["plan"].get(name)
        if value:
            add(f"CONTRACT:{name}", "CONTRACT", "SECURITY_RELEASE", value)
    if c["plan"].get("ux_design_contract"):
        owner = "UX_DESIGN" if "UX_DESIGN" in role_names else "SECURITY_RELEASE"
        add("CONTRACT:ux_design_contract", "CONTRACT", owner,
            c["plan"].get("ux_design_contract"))
    if c["plan"].get("e2e_harness"):
        owner = "E2E_RELEASE" if "E2E_RELEASE" in role_names else "DOMAIN_ARCH"
        add("CONTRACT:e2e_harness", "CONTRACT", owner, c["plan"].get("e2e_harness"))
    return sorted(facts, key=lambda f: f["fact_id"])


def machine_findings(root: Path) -> list[dict]:
    """Deterministic plan findings the independent roles must disposition.

    The audit is a semantic review, not a second verifier; but a plan-level
    defect that the deterministic verifier already found cannot be silently
    absent from every audit packet.
    """
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import onepack as onepack_mod
        payload = onepack_mod.OnePack(root).verify(pre_audit=True)
    except Exception as exc:  # noqa: BLE001
        return [{"severity": "P1", "code": "AUDIT_MACHINE_CHECK_UNAVAILABLE",
                 "where": "team_audit", "message": str(exc)[:300]}]
    out = []
    for finding in payload.get("findings") or []:
        if not isinstance(finding, dict):
            continue
        if str(finding.get("severity") or "").upper() not in {"P0", "P1"}:
            continue
        out.append({"severity": str(finding.get("severity")).upper(),
                    "code": str(finding.get("code") or ""),
                    "where": str(finding.get("path") or ""),
                    "message": str(finding.get("issue") or "")[:400]})
    return sorted(out, key=lambda f: (f["code"], f["where"]))


def role_wait_timeout(root: Path, max_seconds: int,
                      now: datetime | None = None) -> list[dict]:
    """Return roles that have not written a receipt within the policy window."""
    state = load(root / "EXECUTION/AUDIT_STATE.json", {}) or {}
    prepared = str(state.get("prepared_at") or "").strip()
    if not prepared:
        return []
    try:
        started = datetime.fromisoformat(prepared.replace("Z", "+00:00"))
    except Exception:
        return [{"code": "ROLE_WAIT_TIME_UNREADABLE", "roles": [],
                 "elapsed_seconds": 0, "max_seconds": int(max_seconds)}]
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    elapsed = (current - started).total_seconds()
    if elapsed <= int(max_seconds):
        return []
    plan = load(root / "EXECUTION/AUDIT_PLAN.json", {}) or {}
    missing = []
    for role in plan.get("roles") or []:
        if not isinstance(role, dict):
            continue
        receipt = str(role.get("receipt") or "")
        if receipt and not (root / receipt).is_file():
            missing.append(str(role.get("role") or ""))
    if not missing:
        return []
    return [{"code": "ROLE_TIMEOUT", "roles": sorted(missing),
             "elapsed_seconds": int(elapsed), "max_seconds": int(max_seconds)}]


def conflict_id(code: str, where: str) -> str:
    return "C-" + hashlib.sha256(
        f"{code}\0{where}".encode("utf-8")).hexdigest()[:12]


def detect_conflicts(dispositions: list[dict],
                     adjudications: dict[str, dict] | None = None) -> list[dict]:
    """Return cross-role CONFIRMED/REFUTED conflicts with their adjudication.

    `adjudications` is keyed by conflict_id. A conflict without a valid
    adjudicator/decision/reason stays OPEN and blocks the audit.
    """
    grouped: dict[tuple[str, str], dict[str, list[str]]] = {}
    for row in dispositions:
        if not isinstance(row, dict):
            continue
        decision = str(row.get("decision") or "").upper()
        if decision not in {"CONFIRMED", "REFUTED"}:
            continue
        key = (str(row.get("code") or ""), str(row.get("where") or ""))
        grouped.setdefault(key, {}).setdefault(decision, []).append(
            str(row.get("role") or ""))
    out = []
    for (code, where), by_decision in sorted(grouped.items()):
        if not (by_decision.get("CONFIRMED") and by_decision.get("REFUTED")):
            continue
        cid = conflict_id(code, where)
        adjudication = (adjudications or {}).get(cid) or {}
        adjudicator = str(adjudication.get("adjudicator") or "").strip()
        decision = str(adjudication.get("decision") or "").upper()
        reason = str(adjudication.get("reason") or "").strip()
        valid = bool(adjudicator and reason and decision in {"CONFIRMED", "REFUTED"})
        out.append({
            "conflict_id": cid, "code": code, "where": where,
            "roles": sorted({r for rows in by_decision.values() for r in rows if r}),
            "confirmed_by": sorted(by_decision.get("CONFIRMED") or []),
            "refuted_by": sorted(by_decision.get("REFUTED") or []),
            "adjudicator": adjudicator, "decision": decision,
            "reason": reason, "status": "RESOLVED" if valid else "OPEN",
        })
    return out


def scopes(root: Path):
    c = current(root)
    all_sections = ids(c["sections"], "section_id")
    all_statements = ids(c["statements"], "statement_id")
    all_tasks = ids(c["tasks"], "task_id")
    domain_tasks = ids(c["domain_tasks"], "task_id")
    all_starts = ids(c["starts"], "start_id")
    all_gates = ids(c["gates"], "gate_id")
    ui_tasks = ids(c["ui_tasks"], "task_id")
    journeys = c.get("journeys") or []
    mode = str(c.get("source_mode") or "PRD_ONLY").upper()
    def kind_of(row: dict) -> str:
        kind = str(row.get("source_kind") or "").upper()
        if kind:
            return kind
        return {"prd": "PRD", "tech_design": "TECH_DESIGN"}.get(
            str(row.get("source_key") or ""), "")

    prd_sections = ids([x for x in c["sections"] if kind_of(x) == "PRD"], "section_id")
    prd_statements = ids([x for x in c["statements"] if kind_of(x) == "PRD"], "statement_id")
    td_sections = ids([x for x in c["sections"] if kind_of(x) == "TECH_DESIGN"], "section_id")
    td_statements = ids([x for x in c["statements"] if kind_of(x) == "TECH_DESIGN"], "statement_id")
    other_sections = ids([x for x in c["sections"]
                          if kind_of(x) not in {"PRD", "TECH_DESIGN"}], "section_id")
    other_statements = ids([x for x in c["statements"]
                            if kind_of(x) not in {"PRD", "TECH_DESIGN"}], "statement_id")
    ux_present = any(kind_of(x) == "UX" for x in c["statements"])
    deployment_required = str(c.get("deployment", {}).get("applicability") or "").upper() == "REQUIRED"
    base = []
    if mode in {"PRD_ONLY", "DUAL"}:
        base.append({"role": "PRD_COVERAGE", "required": True,
                     "scope": {"sections": prd_sections, "statements": prd_statements},
                     "questions": [
                         "每个 PRD section 是否真的被读过，而不是只看标题/摘要？",
                         "每条 MUST 是否有 Task/case，是否存在被摘要掩盖的条件、例外、否定或表格列？",
                         "是否有 PRD 已写明但计划遗漏的跨领域义务（权限、数据、事件、Provider、发布、UX）？",
                     ]})
    if mode == "TECH_DESIGN_ONLY":
        base.append({"role": "SOURCE_COVERAGE", "required": True,
                     "scope": {"sections": sorted(set(td_sections + other_sections)),
                               "statements": sorted(set(td_statements + other_statements))},
                     "questions": [
                         "每个技术设计/技术补充源 section 是否真的被读过，而不是只看标题/摘要？",
                         "每条 MUST 是否有 Task/case，是否遗漏约束、失败路径、幂等/顺序/拒绝条件？",
                         "技术条款是否跨越数据、API、权限、运维、发布边界并被正确归属？",
                     ]})
    if mode == "DUAL":
        base.append({"role": "SOURCE_INTEGRITY", "required": True,
                     "scope": {"sections": td_sections, "statements": td_statements},
                     "questions": [
                         "每个 TECH_DESIGN 条款是否与 PRD 条款有明确绑定（CONTRACT/DERIVED/VERIFICATION/ENGINEERING_DECISION）？",
                         "是否存在未绑定的 MUST、未知条款、重复绑定或未关闭冲突？",
                         "绑定理由、xref、reviewer 是否真实可核，而不是同义改写或自动生成？",
                         "双源冲突是否记录并由有权限的角色裁决，而不是静默择一？",
                     ]})
    if mode == "MULTI_SOURCE":
        if prd_sections or prd_statements:
            base.append({"role": "PRD_COVERAGE", "required": True,
                         "scope": {"sections": prd_sections, "statements": prd_statements},
                         "questions": [
                             "每个 PRD section 是否真的被读过，而不是只看标题/摘要？",
                             "每条 MUST 是否有 Task/case，是否存在被摘要掩盖的条件、例外、否定或表格列？",
                             "是否有 PRD 已写明但计划遗漏的跨领域义务（权限、数据、事件、Provider、发布、UX）？",
                         ]})
        other_all = sorted(set(td_sections + other_sections))
        other_all_statements = sorted(set(td_statements + other_statements))
        if other_all or other_all_statements:
            base.append({"role": "SOURCE_COVERAGE", "required": True,
                         "scope": {"sections": other_all,
                                   "statements": other_all_statements},
                         "questions": [
                             "每个非 PRD 源 section 是否真的被读过，而不是只看标题/摘要？",
                             "每条非 PRD MUST 是否有 Task/case，是否遗漏约束、失败路径、幂等/顺序/拒绝条件？",
                             "不同源的条款是否按 source_key/source_kind 正确归属，没有被静默合并？",
                         ]})
        base.append({"role": "SOURCE_INTEGRITY", "required": True,
                     "scope": {"sections": all_sections, "statements": all_statements},
                     "questions": [
                         "不同源的条款、版本、权限与 supersedes 关系是否可核，而不是只保留最后一份？",
                         "同一事实在多个源冲突时，是否有 winner/resolution/owner/adjudicator？",
                         "是否存在未声明来源、未知 source_key、重复 active kind 或未关闭冲突？",
                     ]})
    base.extend([
        {"role": "DOMAIN_ARCH", "required": True,
         "scope": {"tasks": domain_tasks},
         "questions": [
             "每个 Task 是否真的只有一个可观察结果，slice_basis 是否成立？",
             "逐条从旅程终态追到业务对象、权威读回和 focused case。同一端内可分别成功或失败的结果分别由谁负责？",
             "Task 依赖、写集、事务边界、共享 Schema/迁移/Provider 是否冲突？",
             "合同/消费者/跨 Task 集成是否有唯一责任归属？",
             "运行时数据是否真实，provider_ids 是否有真实 client/fail-closed，mock/demo 是否只在测试？",
         ]},
        {"role": "TEST_ACCEPTANCE", "required": True,
         "scope": {"tasks": domain_tasks, "gates": all_gates},
         "questions": [
             "每个 acceptance gate 的 oracle 是否可观察、可回查，不是 HTTP 200/弹窗？",
             "正例、负例、恢复、权限、并发/幂等是否有具体断言？",
             "START 的集成 journey 是否覆盖跨 Task 真实交互？",
             "无凭据的 Provider 是否有配置错误/不返回假成功的测试，live 是否保持 NOT_RUN？",
         ]},
        {"role": "EXECUTION_START", "required": True,
         "scope": {"starts": all_starts, "tasks": domain_tasks},
         "questions": [
             "只看 START/Task 上下文能否施工，而不必读整份 PRD？",
             "命令、路径、依赖、环境、STOP 边界、下一合法动作是否可解析？",
             "若页面集中在后续 START，前序 START 关闭时能演示哪项结果？核对延后目标、依赖和验收命令。",
             "核对单独交付客户端的源文是否确实要求分期，服务验收能否在页面尚不存在时独立证明其承诺。",
             "START 是否过大/过碎，能否独立闭合与 handoff？",
         ]},
        {"role": "SECURITY_RELEASE", "required": True,
         "scope": {"tasks": all_tasks, "starts": all_starts},
         "questions": [
             "写范围是否触碰保护路径/密钥/生产配置？",
             "权限、越权、敏感数据、不可逆迁移、发布/回滚是否有独立门禁？",
             "有无把生产发布/真实交易伪装成普通 Task 完成项？",
             "runtime_data_policy/provider_contract 是否禁止 mock/demo fallback，密钥是否隔离，LIVE 是否有真实回执？",
         ]},
    ])
    if mode in {"PRD_ONLY", "DUAL", "MULTI_SOURCE"} or ui_tasks or ux_present:
        base.append({"role": "UX_DESIGN", "required": True,
                     "scope": {"tasks": ui_tasks},
                     "questions": [
                         "关键旅程、状态、错误/空/加载/未知态是否有具体 UX case？",
                         "a11y、键盘/触控、布局几何、视觉评审是否绑定真实页面？",
                         "设计基线/Token/组件复用是否有来源，不是执行时临时编造？",
                         "ux_design_contract 是否真正吸收 PRD/设计系统/Token，缺失状态/响应式/a11y 是否有补充记录？",
                         "外部 UI Skill 是否按采用链记录; 安装/读取是否被误写成 VERIFIED_IN_RUNTIME？",
                     ]})
    if mode in {"PRD_ONLY", "DUAL", "MULTI_SOURCE"} or ui_tasks or journeys or deployment_required:
        base.append({"role": "E2E_RELEASE", "required": True,
                     "scope": {"tasks": domain_tasks, "starts": all_starts,
                               "gates": all_gates, "journeys": ids(journeys, "journey_id")},
                     "questions": [
                         "每个 Task 的 E2E 是 REQUIRED_FOCUSED / DEFERRED_TO_SURFACE / NOT_APPLICABLE / 发布模式？owner 是否真实存在？",
                         "deferred 是否落到真实 surface Task，且该 Task 有可执行 case/浏览器/断言？",
                         "浏览器 E2E 是否有唯一共享 harness（真实 Task/runner/config/fixture namespace/browsers），而不是每个 Task 私有浏览器？",
                         "每个 journey 是否真的被某个 Task 或部署阶段执行？Staging/RC 是否覆盖全部 P0 journey，例外是否有 reason/reviewer/evidence？",
                         "P0 Journey 是否有 focused/full/independent/smoke owner，浏览器矩阵是否完整？",
                         "Fresh/Staging/RC/Release/Production 是否同制品、同授权、有 inventory/provider/rollback 证据？",
                         "RC receipt 是否绑定同一 artifact，并带 P0 journey×browser 的 first-run PASS 矩阵，而不是一条记录字符串？",
                         "是否把 CONFIG_READY / 模拟 / 静态 gate 当成 LIVE 或 PASS？",
                         "无凭据时是否 fail-closed，而不是用 mock/demo 数据演示成功？",
                     ]})
    for role in base:
        role["packet"] = f"EXECUTION/AUDIT_PACKETS/{role['role']}.md"
        role["receipt"] = f"EXECUTION/AUDIT_RECEIPTS/{role['role']}.json"
    role_names = {str(r.get("role")) for r in base}
    facts = semantic_facts(c, role_names)
    by_role: dict[str, list] = {}
    for fact in facts:
        by_role.setdefault(fact["owner_role"], []).append(fact)
    for role in base:
        owned = by_role.get(str(role.get("role")), [])
        role["fact_ids"] = [f["fact_id"] for f in owned]
        role["scope_digest"] = digest(json.dumps(owned, ensure_ascii=False, sort_keys=True))
    c["semantic_facts"] = facts
    c["plan_semantic_digest"] = digest(
        json.dumps(facts, ensure_ascii=False, sort_keys=True))
    return c, base


def prepare(root: Path, mode: str = "full") -> int:
    c, roles = scopes(root)
    machine = machine_findings(root)
    previous = load(root / "EXECUTION/AUDIT_PLAN.json", {}) or {}
    previous_roles = {str(r.get("role")): r for r in (previous.get("roles") or [])
                      if isinstance(r, dict)}
    audit = {
        "schema_version": "2.0",
        "audit_schema_version": "2.0",
        "kind": "TEAM_AUDIT_PLAN",
        "plan_digest": c["digest"],
        "plan_semantic_digest": c["plan_semantic_digest"],
        "leaf_facts": len(c["semantic_facts"]),
        "plan_decisions_digest": c.get("decisions_digest"),
        "builder_context": str(c["plan"].get("builder_context") or "planner"),
        "source_mode": c.get("source_mode"),
        "sources": c.get("sources"),
        "checker_sha256": "sha256:" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "machine_findings": machine,
        "roles": roles,
        "coverage": {
            "sections": len(c["sections"]), "statements": len(c["statements"]),
            "tasks": len(c["domain_tasks"]), "starts": len(c["domain_starts"]),
            "gates": len(c["gates"]), "journeys": len(c.get("journeys") or []),
            "coverage_bindings": len(c.get("coverage_bindings") or []),
        },
    }
    write(root / "EXECUTION/AUDIT_PLAN.json", audit, root)
    write(root / "EXECUTION/AUDIT_SCOPE_MAP.json", {
        "schema_version": "2.0",
        "plan_semantic_digest": c["plan_semantic_digest"],
        "roles": {str(r.get("role")): {"scope_digest": r.get("scope_digest"),
                                       "fact_ids": r.get("fact_ids") or []}
                  for r in roles},
        "facts": c["semantic_facts"],
    }, root)
    delta_mode = str(mode or "full").lower() == "delta"
    role_state = {}
    for role in roles:
        name = str(role.get("role"))
        old = previous_roles.get(name) or {}
        changed = (not delta_mode
                   or str(old.get("scope_digest") or "") != str(role.get("scope_digest") or ""))
        role_state[name] = {"scope_digest": role.get("scope_digest"),
                            "facts": len(role.get("fact_ids") or []),
                            "state": "CHANGED" if changed else "UNCHANGED"}
    write(root / "EXECUTION/AUDIT_STATE.json", {
        "schema_version": "2.0", "status": "PREPARED",
        "plan_digest": c["digest"],
        "plan_semantic_digest": c["plan_semantic_digest"],
        "previous_plan_semantic_digest": previous.get("plan_semantic_digest"),
        "mode": "DELTA" if delta_mode else "FULL",
        "prepared_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "roles": role_state,
    }, root)
    for role in roles:
        scope = role["scope"]
        lines = [
            f"# Independent audit packet — {role['role']}", "",
            "你是独立审计上下文。不要修改包内其他文件，只写自己的 receipt。",
            "读取：`ONEPACK_PLAN.json` / `construction/effective-plan.json`、源台账",
            f"（`{', '.join(s['source_key'] for s in c.get('sources') or []) or 'PRD_INDEX'}`）、",
            "`EXECUTION/STARTS.json`、`EXECUTION/TASKS.json`、`EXECUTION/ACCEPTANCE.json`、",
            "`EXECUTION/COVERAGE.json`、`EXECUTION/COVERAGE_BINDINGS.json`。",
            "", f"- plan_digest: `{c['digest']}`",
            f"- 必须覆盖的 sections：{len(scope.get('sections', []))}",
            f"- 必须覆盖的 statements：{len(scope.get('statements', []))}",
            f"- 必须覆盖的 Tasks：{len(scope.get('tasks', []))}",
            f"- 必须覆盖的 STARTs：{len(scope.get('starts', []))}",
            f"- 必须覆盖的 gates：{len(scope.get('gates', []))}",
            f"- role_scope_digest: `{role.get('scope_digest')}`",
            f"- 必须复核的叶子事实：{len(role.get('fact_ids') or [])}（清单见 `EXECUTION/AUDIT_SCOPE_MAP.json`）",
            "", "完整 ID 清单在 `EXECUTION/AUDIT_PLAN.json` 的该 role scope 中；receipt 必须逐项列出已复核 ID 与 fact IDs。",
            "", "## 审计问题", "",
        ]
        lines += [f"- {q}" for q in role.get("questions") or []]
        lines += ["", "## 机器发现（必须逐条 disposition）", ""]
        if machine:
            lines += [f"- [{f['severity']}] `{f['code']}` at `{f['where']}`: {f['message']}"
                      for f in machine]
        else:
            lines += ["- 无：确定性计划检查未发现 P0/P1。"]
        lines += [
            "", "每条机器发现必须在 receipt 的 `dispositions` 中记录 "
            "`{code, decision: CONFIRMED|REFUTED, reason}`；"
            "确认的 P0/P1 会阻断审计，反驳必须给出理由。",
            "", "## Receipt", "",
            f"写到 `{role['receipt']}`：", "",
            "```json",
            "{",
            f'  "schema_version": "2.0", "role": "{role["role"]}",',
            '  "reviewer_context": "audit-<role>-<unique>", "principal_id": "audit-<role>-principal",',
            '  "host_call_ref": "<host agent_call/run id>", "reviewed_at": "ISO-8601",',
            f'  "plan_digest": "{c["digest"]}",',
            f'  "plan_semantic_digest": "{c["plan_semantic_digest"]}",',
            f'  "role_scope_digest": "{role.get("scope_digest")}",',
            '  "reviewed_fact_ids": [],',
            '  "reviewed_sections": [], "reviewed_statements": [], "reviewed_tasks": [],',
            '  "reviewed_starts": [], "reviewed_gates": [], "reviewed_journeys": [],',
            '  "findings": [{"severity": "P0|P1|P2|P3", "code": "...", "ref": "...", "issue": "...", "fix": "...", "owner": "<role>", "due": "YYYY-MM-DD"}],',
            '  "dispositions": [{"code": "<machine finding code>", "decision": "CONFIRMED|REFUTED", "reason": "..."}],',
            '  "verdict": "PASS|PASS_WITH_LIMITATIONS|REJECT", "limitations": []',
            "}",
            "```", "",
            "1.0 receipt 在 2.0 包中直接 P0；必须由当前独立上下文重新出具 2.0 receipt。",
            "P0/P1 必须给出可定位的 ref 与修复建议；P2/P3 必须给 owner 与 due 才能进入 backlog。"
            "不要用摘要代替原文核对；不要伪造已读 ID 或 fact ID。",
            "完成后只写 receipt；主 Agent 会运行 `team_audit.py verify`。",
        ]
        write(root / role["packet"], "\n".join(lines) + "\n", root)
    print(json.dumps({"result": "PASS", "roles": [r["role"] for r in roles],
                      "plan_digest": c["digest"], "audit_plan": "EXECUTION/AUDIT_PLAN.json"},
                     ensure_ascii=False, indent=2))
    return 0


def verify(root: Path, write_report: bool, resume: bool = False,
           round_id: str | None = None) -> int:
    audit = load(root / "EXECUTION/AUDIT_PLAN.json", {})
    if not isinstance(audit, dict):
        print(json.dumps({"result": "FAIL", "errors": ["AUDIT_PLAN_MISSING"]}, ensure_ascii=False, indent=2))
        return 1
    c, scope_roles = scopes(root)
    if resume:
        gate = load(root / "EXECUTION/TEAM_AUDIT_GATE.json", {}) or {}
        expected_scope = {str(r.get("role")): r.get("scope_digest")
                          for r in scope_roles if isinstance(r, dict)}
        stored_receipts = gate.get("receipt_digests") if isinstance(
            gate.get("receipt_digests"), dict) else {}
        def receipt_digest(role: dict) -> str:
            path = root / str(role.get("receipt") or "")
            if not path.is_file():
                return ""
            return digest(json.dumps(load(path, {}), ensure_ascii=False, sort_keys=True))
        audit_roles = [role for role in (audit.get("roles") or []) if isinstance(role, dict)]
        receipts_current = bool(audit_roles) and bool(stored_receipts) and all(
            receipt_digest(role) == str(stored_receipts.get(str(role.get("role"))))
            for role in audit_roles)
        audit_plan_current = (not gate.get("audit_plan_sha256")
                              or str(gate.get("audit_plan_sha256"))
                              == digest(json.dumps(audit, ensure_ascii=False, sort_keys=True)))
        if (audit_plan_current and gate.get("result") in {"PASS", "PASS_WITH_LIMITATIONS"}
                and str(gate.get("plan_digest") or "") == c["digest"]
                and str(gate.get("plan_semantic_digest") or "") == c["plan_semantic_digest"]
                and gate.get("plan_decisions_digest") == c.get("decisions_digest")
                and (not expected_scope
                     or gate.get("scope_digests") == expected_scope)
                and receipts_current):
            print(json.dumps({**gate, "resumed": True}, ensure_ascii=False, indent=2))
            return 0
    errors, warnings, missing, stale = [], [], [], []
    effective_plan = effective(root)
    new_schema = (str(audit.get("schema_version")) == "2.0"
                  or str(effective_plan.get("audit_schema_version") or "") == "2.0")
    if new_schema and str(audit.get("schema_version")) != "2.0":
        errors.append("AUDIT_PLAN_LEGACY_SCHEMA: a 2.0 package requires a 2.0 audit plan")
    if str(audit.get("plan_digest")) != c["digest"]:
        stale.append("AUDIT_PLAN")
    if str(audit.get("plan_decisions_digest")) != str(c.get("decisions_digest")):
        stale.append("AUDIT_PLAN_DECISIONS")
    if new_schema and str(audit.get("plan_semantic_digest")) != c["plan_semantic_digest"]:
        stale.append("AUDIT_SEMANTIC")
    roles = [r for r in (audit.get("roles") or []) if isinstance(r, dict)]
    expected_roles = {str(r.get("role")): r for r in scope_roles if isinstance(r, dict)}
    audit_roles = {str(r.get("role")): r for r in roles if r.get("role")}
    for name in sorted(set(expected_roles) - set(audit_roles)):
        errors.append(f"{name}: required role missing from AUDIT_PLAN")
    for name in sorted(set(audit_roles) - set(expected_roles)):
        errors.append(f"{name}: unexpected role in AUDIT_PLAN")
    for name in sorted(set(expected_roles) & set(audit_roles)):
        if audit_roles[name].get("required") is not True:
            errors.append(f"{name}: required role is not marked required")
        if audit_roles[name].get("scope") != expected_roles[name].get("scope"):
            errors.append(f"{name}: scope is stale; rerun team_audit.py prepare")
        if new_schema:
            if (str(audit_roles[name].get("scope_digest") or "")
                    != str(expected_roles[name].get("scope_digest") or "")):
                errors.append(f"{name}: role_scope_digest is stale; rerun team_audit.py prepare")
            if (sorted(str(x) for x in (audit_roles[name].get("fact_ids") or []))
                    != sorted(str(x) for x in (expected_roles[name].get("fact_ids") or []))):
                errors.append(f"{name}: fact scope is stale; rerun team_audit.py prepare")
    if not roles:
        errors.append("AUDIT_PLAN_NO_ROLES")
    builder = str(audit.get("builder_context") or "planner")
    contexts = {}
    host_refs = {}
    principals = {}
    receipts = []
    receipt_digests = {}
    receipt_schemas = set()
    dispositions: list[dict] = []
    required = [r for r in roles if r.get("required")]
    for role in required:
        name = str(role.get("role"))
        path = root / str(role.get("receipt") or f"EXECUTION/AUDIT_RECEIPTS/{name}.json")
        doc = load(path, {})
        if not isinstance(doc, dict) or not doc:
            missing.append(name)
            continue
        if str(doc.get("role")) != name:
            errors.append(f"{name}: receipt role mismatch")
        receipt_schemas.add(str(doc.get("schema_version") or "1.0"))
        if new_schema:
            if str(doc.get("schema_version")) != "2.0":
                errors.append(f"{name}: RECEIPT_LEGACY_SCHEMA (2.0 package)")
            expected_digest = str((expected_roles.get(name) or {}).get("scope_digest") or "")
            if str(doc.get("role_scope_digest") or "") != expected_digest:
                errors.append(f"{name}: role_scope_digest does not match the current leaf scope")
            expected_facts = set(str(x) for x in (role.get("fact_ids") or []))
            got_facts = set(str(x) for x in (doc.get("reviewed_fact_ids") or []))
            unknown_facts = sorted(got_facts - expected_facts)
            absent_facts = sorted(expected_facts - got_facts)
            if unknown_facts:
                errors.append(f"{name}: reviewed_fact_ids has unknown IDs: {', '.join(unknown_facts[:8])}")
            if absent_facts:
                errors.append(f"{name}: reviewed_fact_ids missing {len(absent_facts)} ID(s): {', '.join(absent_facts[:8])}")
        ctx = str(doc.get("reviewer_context") or "").strip()
        if not ctx:
            errors.append(f"{name}: reviewer_context missing")
        elif ctx == builder:
            errors.append(f"{name}: reviewer_context equals builder_context")
        elif ctx in contexts:
            errors.append(f"{name}: reviewer_context shared with {contexts[ctx]}")
        else:
            contexts[ctx] = name
        principal = str(doc.get("principal_id") or "").strip()
        host_ref = str(doc.get("host_call_ref") or doc.get("agent_run_id") or "").strip()
        if not principal:
            errors.append(f"{name}: principal_id missing")
        elif principal == builder:
            errors.append(f"{name}: principal_id equals builder_context")
        elif principal in principals:
            errors.append(f"{name}: principal_id reused by {principals[principal]}")
        else:
            principals[principal] = name
        if not host_ref:
            errors.append(f"{name}: host_call_ref/agent_run_id missing")
        elif host_ref in host_refs:
            errors.append(f"{name}: host_call_ref/agent_run_id reused by {host_refs[host_ref]}")
        else:
            host_refs[host_ref] = name
        if not doc.get("reviewed_at"):
            errors.append(f"{name}: reviewed_at missing")
        if str(doc.get("plan_digest") or "") != c["digest"]:
            stale.append(name)
        verdict = str(doc.get("verdict") or "").upper()
        if verdict not in {"PASS", "PASS_WITH_LIMITATIONS"}:
            errors.append(f"{name}: verdict={verdict or 'MISSING'}")
        findings = [f for f in (doc.get("findings") or []) if isinstance(f, dict)]
        for f in findings:
            sev = str(f.get("severity") or "").upper()
            if sev not in {"P0", "P1", "P2", "P3"}:
                errors.append(f"{name}: invalid finding severity {sev!r}")
            if sev in {"P0", "P1"} and not f.get("ref"):
                errors.append(f"{name}: {sev} finding lacks ref")
        for disposition in (doc.get("dispositions") or []):
            if not isinstance(disposition, dict):
                continue
            code = str(disposition.get("code") or "")
            decision = str(disposition.get("decision") or "").upper()
            reason = str(disposition.get("reason") or "").strip()
            if not code or decision not in {"CONFIRMED", "REFUTED"}:
                continue
            if decision == "REFUTED" and not reason:
                errors.append(f"{name}: REFUTED disposition {code} lacks reason")
                continue
            dispositions.append({"code": code, "where": str(disposition.get("where") or ""),
                                 "decision": decision, "role": name})
        for key, required_key in [("sections", "reviewed_sections"), ("statements", "reviewed_statements"),
                                  ("tasks", "reviewed_tasks"), ("starts", "reviewed_starts"),
                                  ("gates", "reviewed_gates"), ("journeys", "reviewed_journeys")]:
            expected = set(str(x) for x in (role.get("scope") or {}).get(key, []) or [])
            if not expected:
                continue
            got = set(str(x) for x in (doc.get(required_key) or []) or [])
            unknown = sorted(got - expected)
            absent = sorted(expected - got)
            if unknown:
                errors.append(f"{name}: {required_key} has unknown IDs: {', '.join(unknown[:8])}")
            if absent:
                errors.append(f"{name}: {required_key} missing {len(absent)} ID(s): {', '.join(absent[:8])}")
        receipts.append({"role": name, "reviewer_context": ctx, "verdict": verdict,
                         "findings": len(findings)})
        receipt_digests[name] = digest(json.dumps(doc, ensure_ascii=False, sort_keys=True))
    if len(receipt_schemas) > 1:
        errors.append(f"RECEIPT_SCHEMA_MIXED: {sorted(receipt_schemas)}")
    adjudication_doc = load(root / "EXECUTION/AUDIT_ADJUDICATIONS.json", {}) or {}
    adjudications: dict[str, dict] = {}
    if isinstance(adjudication_doc, dict) and adjudication_doc.get("adjudications"):
        if str(adjudication_doc.get("plan_semantic_digest") or "") != \
                str(c["plan_semantic_digest"]):
            errors.append("AUDIT_ADJUDICATION_STALE: plan_semantic_digest changed")
        for row in adjudication_doc.get("adjudications") or []:
            if isinstance(row, dict) and str(row.get("conflict_id") or ""):
                adjudications[str(row["conflict_id"])] = row
    conflicts = detect_conflicts(dispositions, adjudications)
    for conflict in conflicts:
        if conflict["status"] != "RESOLVED":
            errors.append(f"AUDIT_CONFLICT_UNRESOLVED: {conflict['conflict_id']} "
                          f"({conflict['code']} @ {conflict['where'] or '-'})")
        elif conflict["decision"] == "CONFIRMED":
            errors.append(f"AUDIT_CONFLICT_CONFIRMED: {conflict['conflict_id']} "
                          f"({conflict['code']} @ {conflict['where'] or '-'})")
    refuted_conflicts = {conflict["conflict_id"] for conflict in conflicts
                         if conflict["status"] == "RESOLVED"
                         and conflict["decision"] == "REFUTED"}
    machine = [f for f in (audit.get("machine_findings") or []) if isinstance(f, dict)]
    code_counts: dict[str, int] = {}
    for finding in machine:
        code_counts[str(finding.get("code") or "")] = code_counts.get(
            str(finding.get("code") or ""), 0) + 1
    for finding in machine:
        code = str(finding.get("code") or "")
        where = str(finding.get("where") or "")
        if not code:
            continue
        matching = [d for d in dispositions if d["code"] == code
                    and (d["where"] == where or (not d["where"] and code_counts.get(code) == 1))]
        if not matching:
            errors.append(f"AUDIT_MACHINE_FINDING_UNDISPOSITIONED: {code} @ {where or '-'}")
            continue
        if (any(d["decision"] == "CONFIRMED" for d in matching)
                and conflict_id(code, where) not in refuted_conflicts):
            errors.append(f"AUDIT_MACHINE_FINDING_CONFIRMED: {code} @ {where or '-'}")
    if stale:
        errors.append(f"stale audit plan: {', '.join(stale)}; rerun team_audit.py prepare")
    counts = {"P0": 0, "P1": 0, "P2": 0, "P3": 0}
    finding_records = []
    for role in roles:
        name = str(role.get("role"))
        doc = load(root / str(role.get("receipt") or ""), {}) or {}
        for index, f in enumerate((doc.get("findings") or []) if isinstance(doc, dict) else []):
            if not isinstance(f, dict):
                continue
            sev = str(f.get("severity") or "").upper()
            status = str(f.get("status") or "OPEN").upper()
            if status not in {"OPEN", "CLOSED", "WAIVED"}:
                errors.append(f"{name}: FINDING_STATUS_INVALID: {f.get('code') or index}")
                status = "OPEN"
            if sev in {"P0", "P1"} and status == "WAIVED":
                errors.append(f"{name}: {sev}_FINDING_CANNOT_BE_WAIVED: "
                              f"{f.get('code') or index}")
            if sev in {"P0", "P1"} and status == "CLOSED":
                # A P0/P1 cannot be closed by assertion. It needs the fix it
                # points at and the recheck that verified the fix.
                fix_ref = str(f.get("fix_ref") or "").strip()
                recheck_ref = str(f.get("recheck_ref") or "").strip()
                if not fix_ref:
                    errors.append(f"{name}: {sev}_FINDING_CLOSED_WITHOUT_FIX: "
                                  f"{f.get('code') or index}")
                elif closure_ref_problem(root, fix_ref):
                    errors.append(f"{name}: {sev}_FINDING_CLOSED_FIX_UNRESOLVED: "
                                  f"{f.get('code') or index}:{fix_ref}")
                if not recheck_ref:
                    errors.append(f"{name}: {sev}_FINDING_CLOSED_WITHOUT_RECHECK: "
                                  f"{f.get('code') or index}")
                elif closure_ref_problem(root, recheck_ref):
                    errors.append(f"{name}: {sev}_FINDING_CLOSED_RECHECK_UNRESOLVED: "
                                  f"{f.get('code') or index}:{recheck_ref}")
            if sev in counts and status == "OPEN":
                counts[sev] += 1
            finding_records.append({
                "role": name, "finding_id": str(f.get("finding_id") or
                                                 f"{name}-F{index + 1:03d}"),
                "severity": sev, "code": str(f.get("code") or ""),
                "status": status, "owner": str(f.get("owner") or ""),
                "fix_ref": str(f.get("fix_ref") or ""),
                "recheck_ref": str(f.get("recheck_ref") or ""),
                "reviewer_context": str(f.get("reviewer_context") or
                                        doc.get("reviewer_context") or ""),
            })
    backlog = []
    release_blockers = []
    for role in roles:
        name = str(role.get("role"))
        doc = load(root / str(role.get("receipt") or ""), {}) or {}
        for index, finding in enumerate(doc.get("findings") or []):
            if not isinstance(finding, dict):
                continue
            sev = str(finding.get("severity") or "").upper()
            if sev not in {"P2", "P3"}:
                continue
            status = str(finding.get("status") or "OPEN").upper()
            if status in {"CLOSED", "WAIVED"}:
                continue
            owner = str(finding.get("owner") or "").strip()
            due = str(finding.get("due") or finding.get("due_at") or "").strip()
            if new_schema and (not owner or not due):
                errors.append(f"{name}: P2_BACKLOG_INCOMPLETE: {finding.get('code') or index} needs owner and due")
            rid = f"BL-{name}-{index + 1}"
            code = str(finding.get("code") or "")
            release_blocking = (name in {"SECURITY_RELEASE", "E2E_RELEASE"}
                                or code.startswith(("SECURITY_", "RELEASE_", "PROVIDER_", "PAGE_")))
            item = {"backlog_id": rid, "severity": sev, "role": name,
                    "code": code, "ref": finding.get("ref"), "issue": finding.get("issue"),
                    "fix": finding.get("fix"), "owner": owner or "UNASSIGNED",
                    "due": due, "status": "OPEN", "release_blocking": release_blocking}
            backlog.append(item)
            if release_blocking:
                release_blockers.append(rid)
    result = "FAIL" if (missing or stale or errors or counts["P0"] or counts["P1"]
                        or release_blockers) else (
        "PASS_WITH_LIMITATIONS" if counts["P2"] or counts["P3"] else "PASS")
    gate = {
        "schema_version": "2.0" if new_schema else "1.0",
        "audit_schema_version": "2.0" if new_schema else "1.0",
        "kind": "TEAM_AUDIT_GATE",
        "result": result, "plan_digest": c["digest"],
        "plan_semantic_digest": c["plan_semantic_digest"] if new_schema else None,
        "leaf_facts": len(c["semantic_facts"]) if new_schema else 0,
        "machine_findings": len(machine),
        "scope_digests": ({str(r.get("role")): r.get("scope_digest") for r in expected_roles.values()}
                          if new_schema else {}),
        "plan_decisions_digest": c.get("decisions_digest"),
        "audit_plan_sha256": digest(json.dumps(audit, ensure_ascii=False, sort_keys=True)),
        "roles": receipts, "finding_counts": counts,
        "finding_records": finding_records,
        "conflicts": conflicts,
        "receipt_digests": receipt_digests,
        "missing_roles": missing, "errors": errors,
        "backlog": backlog, "release_blockers": release_blockers,
        "release_blocked": bool(release_blockers),
        "coverage": audit.get("coverage") or {},
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "limitations": ["Static semantic review by independent contexts; it does not run the product or prove business correctness."],
    }
    if write_report:
        write(root / "EXECUTION/TEAM_AUDIT_GATE.json", gate, root)
        round_state = load(root / "EXECUTION/ROUND_STATE.json", {}) or {}
        audit_round = str(round_id or round_state.get("round_id") or "").strip()
        if not audit_round:
            existing = sorted((root / "EXECUTION/AUDIT_ROUNDS").glob("*.json")) \
                if (root / "EXECUTION/AUDIT_ROUNDS").is_dir() else []
            audit_round = f"A{len(existing) + 1}"
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", audit_round) \
                or ".." in audit_round:
            print(json.dumps({"result": "FAIL", "error": "AUDIT_ROUND_ID_INVALID",
                              "round_id": audit_round,
                              "fix": "Use a round id without path separators or '..'."},
                             ensure_ascii=False, indent=2))
            return 1
        write(root / f"EXECUTION/AUDIT_ROUNDS/{audit_round}.json", gate, root)
        archive_dir = root / "EXECUTION/AUDIT_RECEIPTS/archive" / audit_round
        archived = []
        for role in roles:
            rel = str(role.get("receipt") or "")
            source = root / rel
            if rel and source.is_file():
                target = archive_dir / Path(rel).name
                path_safety.write_bytes(root, target, source.read_bytes())
                archived.append(target.relative_to(root).as_posix())
        gate["receipt_archive"] = archived
        write(root / f"EXECUTION/AUDIT_ROUNDS/{audit_round}.json", gate, root)
        write(root / "EXECUTION/AUDIT_BACKLOG.json", {
            "schema_version": "2.0" if new_schema else "1.0",
            "plan_semantic_digest": c["plan_semantic_digest"] if new_schema else None,
            "items": backlog, "release_blockers": release_blockers,
            "status": "OPEN" if backlog else "NONE",
        }, root)
        state = load(root / "EXECUTION/AUDIT_STATE.json", {}) or {}
        state.update({
            "schema_version": "2.0" if new_schema else "1.0",
            "status": result, "plan_digest": c["digest"],
            "plan_semantic_digest": c["plan_semantic_digest"] if new_schema else None,
            "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "errors": errors, "missing_roles": missing, "stale": stale,
        })
        write(root / "EXECUTION/AUDIT_STATE.json", state, root)
        lines = [
            "# Independent Team Audit", "",
            f"- Result: `{result}`",
            f"- Plan digest: `{c['digest']}`",
            f"- Findings: P0={counts['P0']} P1={counts['P1']} P2={counts['P2']} P3={counts['P3']}",
            f"- Missing roles: {', '.join(missing) or '-'}", "",
            "| Role | Context | Verdict | Findings |", "|---|---|---|---:|",
        ]
        for r in receipts:
            lines.append(f"| {r['role']} | `{r['reviewer_context']}` | {r['verdict']} | {r['findings']} |")
        if errors:
            lines += ["", "## Errors", ""] + [f"- {e}" for e in errors]
        write(root / "EXECUTION/TEAM_AUDIT_REPORT.md", "\n".join(lines) + "\n", root)
    print(json.dumps(gate, ensure_ascii=False, indent=2))
    return 0 if result in {"PASS", "PASS_WITH_LIMITATIONS"} else 1


def adjudicate(root: Path, conflict: str, adjudicator: str, decision: str,
               reason: str) -> int:
    conflict = str(conflict or "").strip()
    adjudicator = str(adjudicator or "").strip()
    decision = str(decision or "").upper()
    reason = str(reason or "").strip()
    if not conflict:
        print(json.dumps({"result": "FAIL", "error": "CONFLICT_ID_REQUIRED"}, ensure_ascii=False))
        return 1
    if not adjudicator or not reason:
        print(json.dumps({"result": "FAIL", "error": "ADJUDICATOR_AND_REASON_REQUIRED"},
                         ensure_ascii=False))
        return 1
    if decision not in {"CONFIRMED", "REFUTED"}:
        print(json.dumps({"result": "FAIL", "error": "ADJUDICATION_DECISION_INVALID"},
                         ensure_ascii=False))
        return 1
    c, _roles = scopes(root)
    path = root / "EXECUTION/AUDIT_ADJUDICATIONS.json"
    doc = load(path, {}) or {}
    if str(doc.get("plan_semantic_digest") or "") != str(c["plan_semantic_digest"]):
        doc = {"schema_version": "1.0", "kind": "AUDIT_ADJUDICATIONS",
               "plan_semantic_digest": c["plan_semantic_digest"], "adjudications": []}
    rows = [row for row in (doc.get("adjudications") or [])
            if isinstance(row, dict) and str(row.get("conflict_id") or "") != conflict]
    rows.append({"conflict_id": conflict, "adjudicator": adjudicator,
                 "decision": decision, "reason": reason, "at": datetime.now(
                     timezone.utc).isoformat(timespec="seconds")})
    doc["adjudications"] = rows
    write(path, doc)
    print(json.dumps({"result": "WRITTEN", "conflict_id": conflict,
                      "path": "EXECUTION/AUDIT_ADJUDICATIONS.json"}, ensure_ascii=False))
    return 0


def status(root: Path) -> int:
    state = load(root / "EXECUTION/AUDIT_STATE.json", {}) or {}
    gate = load(root / "EXECUTION/TEAM_AUDIT_GATE.json", {}) or {}
    print(json.dumps({"state": state, "gate_result": gate.get("result"),
                      "plan_semantic_digest": gate.get("plan_semantic_digest"),
                      "roles": gate.get("roles")}, ensure_ascii=False, indent=2))
    return 0 if gate.get("result") in {"PASS", "PASS_WITH_LIMITATIONS"} else 1


def archive_stale(root: Path, migrate_only: bool = False) -> int:
    import shutil
    c, roles = scopes(root)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive = root / "EXECUTION/AUDIT_RECEIPTS/archive" / stamp
    archived = []
    for role in roles:
        name = str(role.get("role"))
        path = root / str(role.get("receipt") or "")
        doc = load(path, {}) if path.is_file() else {}
        if not isinstance(doc, dict) or not doc:
            continue
        legacy = str(doc.get("schema_version") or "1.0") != "2.0"
        stale_scope = str(doc.get("role_scope_digest") or "") != str(role.get("scope_digest") or "")
        stale_plan = str(doc.get("plan_digest") or "") != str(plan_digest(root))
        if legacy or stale_scope or stale_plan:
            archive.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(archive / path.name))
            archived.append({"role": name, "legacy": legacy,
                             "stale_scope": stale_scope, "stale_plan": stale_plan})
    state = load(root / "EXECUTION/AUDIT_STATE.json", {}) or {}
    state.update({"schema_version": "2.0", "status": "STALE_ARCHIVED",
                  "archived": archived, "archived_at": stamp,
                  "plan_semantic_digest": c["plan_semantic_digest"]})
    write(root / "EXECUTION/AUDIT_STATE.json", state, root)
    result = {"result": "PASS", "archived": archived, "archive": str(archive.relative_to(root))}
    if migrate_only and archived:
        result["result"] = "REVIEW_REQUIRED"
        result["errors"] = ["RECEIPT_MIGRATION_REQUIRES_REVIEW: archived receipts must be re-issued by independent contexts"]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["result"] == "PASS" else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("command", choices=["prepare", "verify", "report", "status",
                                        "adjudicate", "wait", "archive-stale", "migrate-receipts"])
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--max-seconds", type=int)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--delta", action="store_true")
    ap.add_argument("--conflict-id")
    ap.add_argument("--adjudicator")
    ap.add_argument("--decision")
    ap.add_argument("--reason")
    ap.add_argument("--resume", action="store_true",
                    help="verify: continue from the persisted audit state")
    ap.add_argument("--round", dest="round_id",
                    help="verify: archive the gate under this construction round")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if args.command == "prepare":
        if args.full and args.delta:
            print(json.dumps({"result": "FAIL", "error": "FULL_DELTA_CONFLICT"}, ensure_ascii=False))
            return 1
        return prepare(root, "delta" if args.delta else "full")
    if args.command == "verify":
        return verify(root, write_report=args.write, resume=args.resume,
                      round_id=args.round_id)
    if args.command == "adjudicate":
        return adjudicate(root, args.conflict_id, args.adjudicator,
                          args.decision, args.reason)
    if args.command == "wait":
        try:
            policy = json.loads((root / "construction/ROUND_POLICY.json").read_text(
                encoding="utf-8")) if (root / "construction/ROUND_POLICY.json").is_file() else {}
        except Exception:
            policy = {}
        limit = args.max_seconds if args.max_seconds is not None else int(
            policy.get("max_role_wait_seconds") or 300)
        rows = role_wait_timeout(root, limit)
        print(json.dumps({"result": "FAIL" if rows else "PASS", "timeouts": rows},
                         ensure_ascii=False, indent=2))
        return 0 if not rows else 1
    if args.command == "status":
        return status(root)
    if args.command == "archive-stale":
        return archive_stale(root)
    if args.command == "migrate-receipts":
        return archive_stale(root, migrate_only=True)
    gate = load(root / "EXECUTION/TEAM_AUDIT_GATE.json", {})
    print(json.dumps(gate, ensure_ascii=False, indent=2))
    return 0 if gate.get("result") in {"PASS", "PASS_WITH_LIMITATIONS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
