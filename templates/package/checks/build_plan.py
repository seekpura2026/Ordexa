#!/usr/bin/env python3
"""Compile a reviewed MODEL + PRD ledger + mapping into ONEPACK_PLAN.json.

The compiler never invents a Task, path, command or oracle. It derives every
model-bound field from MODEL/transactions.json, binds PRD statements to the
mapped Task/case, and refuses to write a plan when a semantic input is missing.
The mapping is the reviewed place for paths, acceptance commands and quality
decisions.

Inputs:
  MODEL/*.json
  EXECUTION/PRD_INDEX.json
  construction/PLAN_MAPPING.json

Output: ONEPACK_PLAN.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_prd_index  # noqa: E402
import build_source_index  # noqa: E402
import derivation  # noqa: E402
import build_source_bindings  # noqa: E402
import model_check  # noqa: E402
import model_index  # noqa: E402
import quality_rules  # noqa: E402
import source_registry_v6  # noqa: E402
import source_conflicts  # noqa: E402
import build_drafts  # noqa: E402
import intake_rounds  # noqa: E402

CLASSES = {"MUST", "SHOULD", "COULD", "NON_GOAL", "OPEN", "UNCLASSIFIED",
           "ASSUMPTION", "DECISION", "REFERENCE"}
COMPILER_VERSION = "1.0"
PROTECTED_PREFIXES = ("EXECUTION/", "state/", "CURRENT_SPEC/", "contracts/",
                      "MANIFEST", "HANDOFF", "AGENTS.md", "CLAUDE.md", ".env",
                      "MODEL/COGNITION")
DERIVED_FIELDS = {"schema_version", "package", "profile", "hardening", "runtime_data_policy",
                  "starts", "tasks", "coverage", "acceptance", "discovery", "delta",
                  "derivation_required", "derivation_path", "generated_by", "compiler"}
PASSTHROUGH_FIELDS = {"provider_contract", "deployment_contract", "capability_contract",
                      "release_contract", "ux_design_contract", "ux_gates", "system_gates",
                      "journey_registry", "delivery_handoffs", "ledger_owners",
                      "plan_decisions_path", "shape", "system_objective", "stage_scope",
                      "form_friction_contract", "data_policy", "metadata", "notes",
                      "plan_migration", "per_must_gates", "local_gate_policy",
                      "ux_page_gates", "ux_page_gates_reason", "per_must_gates_reason",
                      "provider_negatives_required", "tdd_case_policy", "test_matrix",
                      "tdd_case_cap_exception", "tdd_merge_m_gates", "e2e_harness",
                      "journey_na", "page_na",
                      "semantic_owner_ledger_required", "semantic_owner_ledger_path",
                      "tdd_git_mode", "source_round", "units"}
FORBIDDEN_FIELDS = {"legacy", "_template", "quality_autofill", "semantic_planning",
                    "cognition_contract", "runner_contract", "plan_decisions",
                    "execution_profile", "claims_mode"}


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def as_list(value) -> list:
    return value if isinstance(value, list) else []


def model_rows(root: Path, name: str, key: str) -> list[dict]:
    doc = load(root / "MODEL" / name, {})
    if not isinstance(doc, dict):
        return []
    return [row for row in as_list(doc.get(key)) if isinstance(row, dict)]


def path_problem(root: Path, text: str) -> str | None:
    if re.match(r"^[A-Za-z]:[\\/]", text) or text.startswith("\\\\"):
        return "windows-absolute"
    rel = Path(text)
    if rel.is_absolute() or ".." in rel.parts:
        return "absolute-or-traversal"
    normalized = rel.as_posix()
    if any(normalized == p.rstrip("/") or normalized.startswith(p) for p in PROTECTED_PREFIXES):
        return "protected-path"
    try:
        (root / rel).resolve().relative_to(root)
    except ValueError:
        return "symlink-escape"
    return None


def ids(rows, key: str) -> set[str]:
    return {str(r.get(key)) for r in rows if isinstance(r, dict) and r.get(key)}


def duplicates(rows, key: str) -> list[str]:
    seen, dup = set(), []
    for row in rows:
        value = str(row.get(key) or "")
        if not value:
            continue
        if value in seen:
            dup.append(value)
        seen.add(value)
    return dup


def fail(errors: list[str], code: str, detail: str) -> None:
    errors.append(f"{code}: {detail}")


def task_reaches(graph: dict[str, set[str]], start: str, target: str) -> bool:
    stack, seen = [start], set()
    while stack:
        node = stack.pop()
        if node == target:
            return True
        if node in seen:
            continue
        seen.add(node)
        stack.extend(graph.get(node, set()))
    return False


def surface_stage_journeys(root, stages, tasks, journeys):
    """Group page delivery by stage and by the upstream owner of the page's data."""
    object_stage = {str(o.get("object_id")): tasks.get(str(o.get("owner_task")), {}).get("start_id")
                    for o in model_rows(root, "objects.json", "objects")}
    page_journeys = {}
    for jid, journey in journeys.items():
        for pid in as_list(journey.get("pages")):
            page_journeys.setdefault(str(pid), set()).add(jid)
    planned_stages = {}
    for task in tasks.values():
        for pid in as_list(task.get("page_ids")):
            planned_stages.setdefault(str(pid), set()).add(task.get("start_id"))
    owners = {}
    affected = {}
    for page in model_rows(root, "pages.json", "pages"):
        used_by = page_journeys.get(str(page.get("page_id")))
        surface = tasks.get(str(page.get("owner_task")), {}).get("start_id")
        assigned = planned_stages.get(str(page.get("page_id")), set())
        if not surface and len(assigned) == 1:
            surface = next(iter(assigned))
        source = object_stage.get(str(page.get("source_of_truth")))
        if used_by and source and surface and source != surface and task_reaches(stages, surface, source):
            owners.setdefault(surface, set()).add(source)
            affected.setdefault(surface, set()).update(used_by)
    return {s: affected[s] for s in owners if len(owners[s]) > 1}


def service_gate_matches(gate, owner, tx, source_cases):
    """The service owner's ordinary Task-close gate must stand on its own."""
    aid = gate.get("acceptance_id") or gate.get("gate_id")
    tid = owner["task_id"]
    members = as_list(gate.get("task_ids")) or [gate.get("task_id")]
    try:
        argv = shlex.split(str(gate.get("command") or ""))
    except ValueError:
        return False
    if not argv or argv[0] in {"echo", "printf", "true", ":"}:
        return False
    paths = [arg.split("::", 1)[0].removeprefix("./") for arg in argv]
    runs_owned_test = any(path == declared or (declared.endswith("/") and path.startswith(declared))
                          for declared in as_list(owner.get("test_paths")) if isinstance(declared, str) and declared
                          for path in paths)
    artifacts = as_list(gate.get("required_artifacts"))
    return (set(map(str, members)) == {tid}
            and (tid, aid) in source_cases
            and gate.get("layer") == "TASK_FOCUSED" and gate.get("first_run_due", "TASK") == "TASK"
            and tx.get("command") in as_list(gate.get("operation_ids"))
            and gate.get("readback") == tx.get("readback")
            and isinstance(gate.get("oracle"), str) and gate["oracle"].strip()
            and not gate.get("page_id") and not gate.get("browser_project")
            and any(name in artifacts for name in ("readback", "db_snapshot", "business_oracle"))
            and runs_owned_test)


def vertical_slice_findings(root: Path, plan: dict):
    """Validate authored outcome evidence where a UI or stage aggregates user journeys."""
    registry = {str(j.get("journey_id")): j for j in as_list(plan.get("journey_registry"))
                if isinstance(j, dict)}
    model_journeys = [j for j in model_rows(root, "journeys.json", "journeys")
                      if isinstance(j, dict) and j.get("pages")]
    if not model_journeys:
        # Plan-only registries (legacy or non-MODEL fixtures) keep their older
        # contract; this check compares model and registry journeys.
        return
    model_ids = {str(j.get("journey_id")) for j in model_journeys if j.get("journey_id")}
    journey_na = plan.get("journey_na") if isinstance(plan.get("journey_na"), dict) else {}
    # A model journey may be registered under another id. journey_na records
    # that the registered journey represents it; that approval must bind the
    # two ids explicitly (or by the single unmatched registry entry), not skip
    # the outcome check because the names differ.
    journey_binding: dict[str, str] = {}
    for row in model_journeys:
        jid = str(row.get("journey_id") or "")
        if not jid:
            continue
        if jid in registry:
            journey_binding[jid] = jid
            continue
        approval = journey_na.get(jid)
        if not isinstance(approval, dict):
            continue
        target = str(approval.get("registry_journey_id")
                     or approval.get("registry_id") or "")
        if not target:
            unmatched = [rid for rid in registry if rid not in model_ids]
            if len(unmatched) == 1:
                target = unmatched[0]
        if target and target in registry:
            journey_binding[jid] = target
        else:
            yield "SLICE_JOURNEY_BINDING", jid, (
                "journey_na approves this model journey but does not bind it to a "
                "registered journey; name registry_journey_id or leave one unmatched entry.")
    # A registered P0 journey may name a model journey under another id without
    # an explicit field. When exactly one model journey and one registry entry
    # remain unmatched, their pairing is unambiguous; otherwise a P0 registry
    # journey with no model counterpart fails closed rather than skipping the
    # outcome contract.
    unbound_registry = [rid for rid in registry
                        if rid not in journey_binding.values() and rid not in model_ids]
    unbound_models = [jid for jid in model_ids
                      if jid not in journey_binding and jid not in registry]
    if len(unbound_registry) == 1 and len(unbound_models) == 1:
        journey_binding[unbound_models[0]] = unbound_registry[0]
        unbound_registry = []
    # Two model journeys may not both claim one registry entry. Name the
    # registry id per model (or split the entry); an inferred pair is only
    # valid one-to-one.
    target_users: dict[str, list[str]] = {}
    for jid, rid in journey_binding.items():
        target_users.setdefault(rid, []).append(jid)
    for rid, users in sorted(target_users.items()):
        if len(users) > 1:
            for jid in users:
                yield "SLICE_JOURNEY_BINDING", jid, (
                    f"several model journeys ({sorted(users)}) bind the same registered "
                    f"journey {rid!r}; name registry_journey_id one-to-one.")
                journey_binding.pop(jid, None)
    for row in model_journeys:
        jid = str(row.get("journey_id") or "")
        if not jid or jid in journey_binding or jid in registry:
            continue
        if isinstance(journey_na.get(jid), dict):
            continue  # the binding error above already names the gap
        if row.get("result_transaction_id") or row.get("result_postcondition"):
            yield "SLICE_JOURNEY_UNREGISTERED", jid, (
                "This model journey declares a business result but has no registered "
                "journey; register it or record journey_na with registry_journey_id.")
    for rid in unbound_registry:
        priority = str(registry[rid].get("priority") or "").upper()
        if priority == "P0":
            yield "SLICE_JOURNEY_MODEL_MISSING", rid, (
                "This P0 registered journey has no model journey; add the model "
                "journey or state which one represents it.")
    journeys = {jid: row for jid, row in ((str(r.get("journey_id")), r)
                                          for r in model_journeys) if jid in journey_binding}
    if not journeys:
        return
    tasks = {str(t.get("task_id")): t for t in as_list(plan.get("tasks")) if isinstance(t, dict)}
    focus = {jid: set(map(str, as_list(registry[journey_binding[jid]].get("focused_tasks"))))
             for jid in journeys}
    reuse = {}
    for jid, tids in focus.items():
        for tid in tids:
            reuse.setdefault(tid, set()).add(jid)
    required = {jid for group in reuse.values() if len(group) > 1 for jid in group}
    stage_deps = {}
    for stage in as_list(plan.get("starts")):
        if isinstance(stage, dict):
            predecessors = stage.get("depends_on") or stage.get("dependencies") or stage.get("requires_start")
            stage_deps[str(stage.get("start_id"))] = set(map(str, as_list(predecessors)))
    stages = {str(s["start_id"]): s for s in as_list(plan.get("starts")) if isinstance(s, dict) and s.get("start_id")}
    result_tasks = {}
    for jid, candidates in focus.items():
        tid = str(registry[journey_binding[jid]].get("result_task")
                  or (next(iter(candidates)) if len(candidates) == 1 else ""))
        if tid in tasks and tid in candidates:
            result_tasks[jid] = tasks[tid]
    deferred_targets = set()
    for owner in tasks.values():
        binding = owner.get("e2e_binding")
        if isinstance(binding, dict) and binding.get("mode") == "DEFERRED_TO_SURFACE":
            deferred_targets.update(str(tid) for tid in as_list(binding.get("deferred_to"))
                                    if tasks.get(str(tid), {}).get("start_id") != owner.get("start_id"))
    required.update(jid for jid, tids in focus.items() if tids & deferred_targets)
    page_stages = {}
    for task in tasks.values():
        for pid in as_list(task.get("page_ids")):
            page_stages.setdefault(str(pid), set()).add(task.get("start_id"))
    for page in model_rows(root, "pages.json", "pages"):
        primary = tasks.get(str(page.get("owner_task")), {})
        if primary.get("start_id"):
            page_stages[str(page.get("page_id"))] = {primary["start_id"]}
    alias = {reg: jid for jid, reg in journey_binding.items()}
    for sid, stage in stages.items():
        for promised in map(str, as_list(stage.get("integration_journeys"))):
            jid = promised if promised in journeys else alias.get(promised, "")
            if jid not in journeys:
                continue
            unavailable = [str(pid) for pid in as_list(journeys[jid].get("pages"))
                           if page_stages.get(str(pid)) and not any(
                               task_reaches(stage_deps, sid, dep) for dep in page_stages[str(pid)])]
            if unavailable or (jid in result_tasks and not task_reaches(stage_deps, sid, result_tasks[jid].get("start_id"))):
                yield "SLICE_JOURNEY_NOT_READY", f"{sid}/{jid}", (
                    f"This START promises a UI journey before its focused result or pages {unavailable} are available.")
    for stage, group in surface_stage_journeys(root, stage_deps, tasks, journeys).items():
        required.update(group)
        missing = sorted(jid for jid in group if not journeys[jid].get("result_transaction_id"))
        if missing:
            yield "START_SURFACE_OUTCOMES", stage, (
                f"Pages from multiple upstream business stages converge here without result ownership for {missing}.")

    transactions = {str(tx.get("transaction_id")): tx
                    for tx in model_rows(root, "transactions.json", "transactions")}
    tx_owner = {str(t.get("transaction_id") or t.get("transaction_boundary")): t for t in tasks.values()}
    dependencies = {tid: set(map(str, as_list(t.get("depends_on")))) for tid, t in tasks.items()}
    # A stage dependency makes its predecessor's tasks available to all members.
    for tid, task in tasks.items():
        stage_id = str(task.get("start_id"))
        dependencies.setdefault(stage_id, set()).add(tid)
        dependencies[tid].update(stage_deps.get(stage_id, set()))
    # Compilers receive authored cases; generated packages store the projected cases in the execution ledger.
    acceptance = plan.get("acceptance")
    if acceptance is None:
        acceptance = (load(root / "EXECUTION/ACCEPTANCE.json", {}) or {}).get("gates")
    gates = {str(g.get("acceptance_id") or g.get("gate_id")): g for g in as_list(acceptance) if isinstance(g, dict)}
    statements = []
    if deferred_targets:
        # v6 has one source ledger: every deferred decision is read from the
        # canonical SOURCE_INDEX, never from the derived PRD/TECH_DESIGN view.
        for path in sorted((root / "EXECUTION/SOURCE_INDEX").glob("*.json")):
            doc = load(path, {}) or {}
            statements.extend(row for row in as_list(doc.get("statements")) if isinstance(row, dict)
                              and row.get("text") and row.get("class") in {"MUST", "SHOULD", "COULD", "DECISION"})
    source_cases = {(str(row.get("task_id")), aid) for row in statements for aid in map(str, as_list(row.get("case_ids")))}
    deferred_stages = {}
    checked_services = set()
    results_by_task = {}
    for jid, journey in journeys.items():
        txid = str(journey.get("result_transaction_id") or "")
        priority = str(registry.get(journey_binding[jid], {}).get("priority") or "").upper()
        # A promised P0 user journey needs a machine-checkable result even when
        # it is the only journey in its stage; a missing structured outcome is
        # not an implicit deferral.
        if not txid and jid not in required and priority != "P0":
            continue
        tx = transactions.get(txid, {})
        owner = tx_owner.get(txid, {})
        readback = tx.get("readback")
        if not owner or not isinstance(readback, str) or not readback.strip():
            yield "SLICE_JOURNEY_OUTCOME", jid, "Bind the journey result to a modeled transaction with an owning Task and authoritative readback."
            continue
        obj = journey.get("result_object_id")
        postcondition = journey.get("result_postcondition")
        operation_objects = {str(op["business_object"]) for op in as_list(tx.get("operations"))
                             if isinstance(op, dict) and op.get("operation_id") == readback and op.get("business_object")}
        bound_objects = operation_objects or {str(owner.get("business_object") or "")}
        if not (isinstance(obj, str) and obj in as_list(journey.get("objects"))
                and obj in as_list(tx.get("objects")) and obj in bound_objects
                and isinstance(postcondition, str) and postcondition.strip()):
            yield "SLICE_JOURNEY_OUTCOME", jid, f"Bind the result object and postcondition to {txid}'s authoritative readback {readback!r}."
            continue
        task = result_tasks.get(jid, {})
        result_task = str(task.get("task_id") or "")
        binding = task.get("e2e_binding") or {}
        if not result_task or not isinstance(binding, dict) or binding.get("mode") != "REQUIRED_FOCUSED":
            yield "SLICE_RESULT_CASE", jid, "Identify the focused Task responsible for proving this journey outcome."
            continue
        results_by_task.setdefault(result_task, set()).add(txid)
        cases = [c for c in as_list(binding.get("cases")) if isinstance(c, dict)
                 and c.get("journey_id") == jid and c.get("technique") == "E2E_BEHAVIOR"
                 and c.get("case_id") and c.get("test_path") and c.get("command") and c.get("browser_project")]
        if not any(isinstance(c.get("expected"), dict) and c["expected"].get("readback") == readback
                   and c["expected"].get("postcondition") == postcondition
                   for c in cases):
            yield "SLICE_RESULT_CASE", jid, f"{result_task} needs a focused case asserting {readback!r} and the observable postcondition."
        if task.get("start_id") != owner.get("start_id"):
            handoff = owner.get("e2e_binding") or {}
            if not (isinstance(handoff, dict) and handoff.get("mode") == "DEFERRED_TO_SURFACE"
                    and result_task in as_list(handoff.get("deferred_to"))
                    and task_reaches(dependencies, result_task, str(owner.get("task_id")))):
                yield "SLICE_RESULT_HANDOFF", jid, f"Close the outcome in {owner.get('start_id')} or bind its owner to the dependent surface Task {result_task}."
                continue
            sid = task.get("start_id")
            deferred_stages.setdefault(sid, set()).add(owner.get("start_id"))
            promised = {str(x) for x in as_list(stages.get(sid, {}).get("integration_journeys"))}
            if jid not in promised and journey_binding[jid] not in promised:
                yield "SLICE_DEFERRED_STAGE_COMMITMENT", jid, f"The receiving START {sid} must include this journey in its integration scope."
            if owner["task_id"] not in checked_services:
                checked_services.add(owner["task_id"])
                gate = gates.get(str(handoff.get("service_acceptance_id") or ""), {})
                if not service_gate_matches(gate, owner, tx, source_cases):
                    yield "SLICE_DEFERRED_SERVICE_GATE", owner["task_id"], "Bind an independently testable service result to a source-backed local Task gate before deferring its client."
    greenfield = str((plan.get("delta") or {}).get("mode") or "").upper() == "GREENFIELD"
    for sid, producers in deferred_stages.items():
        if not greenfield or len(producers) < 2:
            continue
        if any(t.get("start_id") != sid and task_reaches(stage_deps, sid, t.get("start_id"))
               and (t.get("e2e_binding") or {}).get("mode") == "REQUIRED_FOCUSED" for t in result_tasks.values()):
            continue
        stage = stages.get(sid, {})
        scope = stage.get("stage_scope") or {}
        decision = scope.get("separate_client_source_id") if isinstance(scope, dict) else ""
        aid = stage.get("integration_acceptance_id")
        gate = gates.get(str(aid), {})
        if not (gate.get("layer") == "START_INTEGRATION" and any(
                decision and row.get("class") == "DECISION" and row.get("statement_id") == decision
                and tasks.get(str(row.get("task_id")), {}).get("start_id") == sid
                and aid in as_list(row.get("case_ids")) for row in statements)):
            yield "START_SURFACE_FIRST_SLICE", sid, "Deliver a usable journey with an earlier business outcome, or link the separately staged client to its source decision and integration acceptance."
    for tid, txids in results_by_task.items():
        if len(txids) > 1:
            yield "SLICE_TASK_MULTIPLE_RESULTS", tid, f"One focused Task owns independent result transactions {sorted(txids)}. Assign a focused result owner to each slice."


PROMOTION_TARGETS = {
    "PRD_DERIVATION": {"construction/PRD_DERIVATION.json"},
    "PLAN_MAPPING": {"construction/PLAN_MAPPING.json"},
    "SEMANTIC_OWNERS": {"EXECUTION/SEMANTIC_OWNERS.json"},
    "PLAN_DECISIONS": {"PLAN_DECISIONS.md"},
}


def check_source_admission(root: Path, registry: dict, errors: list[str]) -> None:
    """A v6 plan compiles only from the current ADMITTED intake round."""
    round_id = str(registry.get("current_round") or "").strip()
    if not round_id or round_id == "R0":
        fail(errors, "SOURCE_ROUND_NOT_ADMITTED",
             "SOURCE_REGISTRY.current_round is missing or R0")
        return
    path = root / "EXECUTION/INTAKE_ROUNDS" / f"{round_id}.json"
    if not path.is_file():
        fail(errors, "SOURCE_ROUND_NOT_ADMITTED", f"round {round_id!r} has no round document")
        return
    doc = load(path, {})
    if str(doc.get("status") or "").upper() != "ADMITTED":
        fail(errors, "SOURCE_ROUND_NOT_ADMITTED",
             f"round {round_id!r} status={doc.get('status')!r}")
    for problem in intake_rounds.round_coverage_problems(root, doc, registry)[:12]:
        code = problem.split(":", 1)[0] if ":" in problem else "SOURCE_ROUND_INVALID"
        if code not in {"SOURCE_ROUND_COVERAGE_MISMATCH", "SOURCE_ROUND_SOURCE_DIGEST_MISMATCH"}:
            code = "SOURCE_ROUND_INVALID"
        fail(errors, code, problem)


def check_semantic_promotions(root: Path, errors: list[str]) -> None:
    """Every v6 plan is promoted from the five semantic drafts.

    The ledger must name every draft kind and its promoted targets. Target byte
    drift is reported by build_drafts when it is present; this gate proves the
    final plan/model/derivation were not written without a promotion record.
    """
    if not (root / "EXECUTION/SOURCE_INDEX").is_dir():
        return
    ledger = load(root / "EXECUTION/SEMANTIC_PROMOTIONS.json", {})
    rows = [row for row in (ledger.get("promotions") if isinstance(ledger, dict) else []) or []
            if isinstance(row, dict)]
    if not rows:
        fail(errors, "SEMANTIC_PROMOTIONS_MISSING",
             "EXECUTION/SEMANTIC_PROMOTIONS.json has no promoted drafts")
        return
    by_kind = {str(row.get("draft_kind") or ""): row for row in rows}
    mapping = load(root / "construction/PLAN_MAPPING.json", {}) or {}
    expected_targets = dict(PROMOTION_TARGETS)
    expected_targets["PRD_DERIVATION"] = {
        str(mapping.get("derivation_path") or "construction/PRD_DERIVATION.json")}
    expected_targets["PLAN_DECISIONS"] = {
        str(mapping.get("plan_decisions_path") or "PLAN_DECISIONS.md")}
    for kind in build_drafts.DRAFT_KINDS:
        row = by_kind.get(kind)
        if not row:
            fail(errors, "SEMANTIC_PROMOTION_MISSING", kind)
            continue
        targets = row.get("targets") if isinstance(row.get("targets"), dict) else {}
        if not targets:
            fail(errors, "SEMANTIC_PROMOTION_TARGETS", kind)
            continue
        if kind in expected_targets and set(targets) != expected_targets[kind]:
            fail(errors, "SEMANTIC_PROMOTION_TARGET_SET", f"{kind}:{sorted(targets)}")
        if kind == "MODEL":
            applicability = load(root / "MODEL/APPLICABILITY.json", {}) or {}
            model_na = (str((applicability or {}).get("model_decision") or "").upper()
                        == "NOT_APPLICABLE")
            expected_model = ({f"MODEL/{name}" for name in build_drafts.MODEL_FILES}
                              if not model_na else set(targets))
            if any(not str(rel).startswith("MODEL/") for rel in targets) \
                    or not expected_model <= set(targets):
                fail(errors, "SEMANTIC_PROMOTION_TARGET_SET",
                     f"MODEL:{sorted(targets)} expected>={sorted(expected_model)}")
        draft_digest = str(row.get("draft_digest") or "")
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", draft_digest):
            fail(errors, "SEMANTIC_PROMOTION_DIGEST", kind)
        review_ref = str(row.get("review_ref") or "")
        review_path = root / review_ref if review_ref else None
        if not review_ref or review_path is None or not review_path.is_file():
            fail(errors, "SEMANTIC_PROMOTION_REVIEW_MISSING", f"{kind}:{review_ref}")
        else:
            review = load(review_path, {}) or {}
            if str(review.get("content_digest") or "") != draft_digest:
                fail(errors, "SEMANTIC_PROMOTION_REVIEW_DRIFT", str(review_ref))
            if str(review.get("review_mode") or "").upper() not in {"HUMAN", "INDEPENDENT_AGENT"}:
                fail(errors, "SEMANTIC_PROMOTION_REVIEW_MODE", str(review_ref))
            if str(review.get("verdict") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}:
                fail(errors, "SEMANTIC_PROMOTION_REVIEW_VERDICT", str(review_ref))
        digests = row.get("target_digests") if isinstance(row.get("target_digests"), dict) else {}
        if set(digests) != set(targets):
            fail(errors, "SEMANTIC_PROMOTION_DIGESTS", kind)
            digests = {}
        for rel in targets:
            path = root / str(rel)
            if not path.is_file():
                fail(errors, "SEMANTIC_PROMOTION_TARGET_MISSING", str(rel))
                continue
            expected = str(digests.get(rel) or "")
            if expected != "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest():
                fail(errors, "SEMANTIC_PROMOTION_TARGET_DRIFT", str(rel))


def source_id(registry: dict, kind: str, default: str) -> str:
    row = next((s for s in registry.get("sources") or [] if isinstance(s, dict)
                and str(s.get("kind") or "").upper() == kind
                and str(s.get("status") or "").upper() == "PRESENT"), None)
    return str((row or {}).get("id") or default)


def load_source_index(root: Path, registry: dict, kind: str) -> tuple[str, dict | None]:
    """Resolve the canonical SOURCE_INDEX for a kind.

    v6 has no fallback: a plan is compiled from the canonical index or not at
    all. ``None`` means the caller must fail with SOURCE_INDEX_MISSING.
    """
    default = "tech_design" if kind == "TECH_DESIGN" else "prd"
    sid = source_id(registry, kind, default)
    path = build_source_index.index_path(root, sid)
    if not path.is_file():
        return sid, None
    return sid, build_source_index.resolve(root, sid)


def load_tech_design_ledger(root: Path, registry: dict,
                            errors: list[str], index: dict | None = None
                            ) -> tuple[list, list, list, str, str]:
    """Load and prove the TECH_DESIGN ledger against its frozen source.

    TECH_DESIGN_ONLY has no PRD. The technical design index is therefore a
    first-class ledger: its review, block accounting, source digest and
    processed ranges are proven here exactly as the PRD ledger is.
    """
    rows = [s for s in registry.get("sources") or [] if isinstance(s, dict)
            and str(s.get("kind") or "").upper() == "TECH_DESIGN"
            and str(s.get("status") or "").upper() == "PRESENT"]
    if not rows:
        fail(errors, "TECH_DESIGN_SOURCE_MISSING", "registry has no PRESENT TECH_DESIGN source")
        return [], [], [], "", ""
    source_row = rows[0]
    source_key = str(source_row.get("id") or "tech_design")
    if index is None:
        fail(errors, "TECH_DESIGN_INDEX_MISSING",
             f"EXECUTION/SOURCE_INDEX/{source_key}.json; build it with build_source_index.py")
        return [], [], [], "", ""
    if not isinstance(index, dict):
        fail(errors, "TECH_DESIGN_INDEX_MISSING",
             f"EXECUTION/SOURCE_INDEX/{source_key}.json is not an object")
        return [], [], [], "", ""
    if str(index.get("kind") or "") != "TECH_DESIGN_INDEX":
        fail(errors, "TECH_DESIGN_INDEX_KIND", f"kind={index.get('kind')!r}")
    review = index.get("review") if isinstance(index.get("review"), dict) else {}
    if str(review.get("verdict") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}:
        fail(errors, "TECH_DESIGN_REVIEW_PENDING", "TECH_DESIGN index has no PASS review")
    if not str(review.get("reviewer") or "").strip():
        fail(errors, "TECH_DESIGN_REVIEWER_MISSING", "TECH_DESIGN review has no reviewer")
    statements = [s for s in as_list(index.get("statements")) if isinstance(s, dict)]
    if not statements:
        fail(errors, "TECH_DESIGN_INDEX_NO_STATEMENTS", "reviewed TECH_DESIGN ledger is empty")
    for value in duplicates(statements, "statement_id"):
        fail(errors, "TECH_DESIGN_STATEMENT_DUPLICATE", value)
    for st in statements:
        sid = str(st.get("statement_id") or "")
        if not sid:
            fail(errors, "TECH_DESIGN_STATEMENT_ID_MISSING", "empty statement_id")
        cls = str(st.get("class") or "").upper()
        if cls not in CLASSES:
            fail(errors, "TECH_DESIGN_CLASS_INVALID", f"{st.get('statement_id')}:{cls}")
        if cls == "UNCLASSIFIED":
            fail(errors, "TECH_DESIGN_UNCLASSIFIED", str(st.get("statement_id")))
        if not isinstance(st.get("text"), str) or not st.get("text").strip():
            fail(errors, "TECH_DESIGN_STATEMENT_TEXT_EMPTY", str(st.get("statement_id")))
    meta = index.get("tech_design") if isinstance(index.get("tech_design"), dict) else {}
    rel = str(meta.get("path") or "")
    digest = str(meta.get("digest") or meta.get("sha256") or "")
    if not rel:
        fail(errors, "TECH_DESIGN_SOURCE_MISSING", "index does not name its source file")
        return statements, [], [], "", ""
    if rel != str(source_row.get("path") or ""):
        fail(errors, "TECH_DESIGN_SOURCE_MISMATCH",
             f"index={rel!r} registry={source_row.get('path')!r}")
    if digest != str(source_row.get("digest") or ""):
        fail(errors, "TECH_DESIGN_SOURCE_MISMATCH", "index digest differs from the registry")
    source = Path(rel) if Path(rel).is_absolute() else (root / rel)
    if not source.is_file():
        fail(errors, "TECH_DESIGN_SOURCE_MISSING", f"TECH_DESIGN source {rel!r} is missing")
        return statements, [], [], rel, digest
    source_text = source.read_text(encoding="utf-8-sig")
    actual = "sha256:" + hashlib.sha256(source_text.encode("utf-8")).hexdigest()
    if not digest or actual != digest:
        fail(errors, "TECH_DESIGN_SOURCE_DRIFT", "TECH_DESIGN source changed after the index was frozen")
    if isinstance(meta.get("lines"), int) and meta.get("lines") != len(source_text.splitlines()):
        fail(errors, "TECH_DESIGN_SOURCE_LINES", "TECH_DESIGN line count differs from the source")
    try:
        source.resolve().relative_to(root)
    except ValueError:
        fail(errors, "TECH_DESIGN_SOURCE_OUTSIDE", f"{rel!r} is outside the package root")
    blocks = index.get("blocks")
    sections_doc = [s for s in index.get("sections") or [] if isinstance(s, dict)]
    if not isinstance(blocks, list) or not blocks:
        fail(errors, "TECH_DESIGN_BLOCK_LEDGER_MISSING", "TECH_DESIGN block ledger is empty")
        blocks = []
    if str(index.get("block_parser") or "") != build_prd_index.BLOCK_PARSER:
        fail(errors, "TECH_DESIGN_BLOCK_PARSER",
             f"block_parser={index.get('block_parser')!r}; rebuild the canonical SOURCE_INDEX")
    statement_ids = {str(s.get("statement_id")) for s in statements}
    section_ids = {str(s.get("section_id")): s for s in sections_doc}
    total = len(source_text.splitlines())
    seen_blocks, statement_blocks = set(), set()
    statement_block_count = 0
    counts: dict[str, int] = {}
    excluded = 0
    for block in blocks:
        if not isinstance(block, dict):
            fail(errors, "TECH_DESIGN_BLOCK_INVALID", "non-object block")
            continue
        bid = str(block.get("block_id") or "")
        disposition = str(block.get("disposition") or "").upper()
        if not bid or disposition not in {"STATEMENT", "EXCLUDED"}:
            fail(errors, "TECH_DESIGN_BLOCK_INVALID", bid or "<missing>")
            continue
        if bid in seen_blocks:
            fail(errors, "TECH_DESIGN_BLOCK_DUPLICATE", bid)
        seen_blocks.add(bid)
        a, b = block.get("line_start"), block.get("line_end")
        if (not isinstance(a, int) or isinstance(a, bool)
                or not isinstance(b, int) or isinstance(b, bool)
                or a < 1 or a > b or b > total):
            fail(errors, "TECH_DESIGN_BLOCK_RANGE", bid)
        section = section_ids.get(str(block.get("section_id")))
        if not section:
            fail(errors, "TECH_DESIGN_BLOCK_UNKNOWN_SECTION", bid)
        if disposition == "STATEMENT":
            statement_block_count += 1
            sids = block.get("statement_ids")
            if not isinstance(sids, list) or not sids:
                sids = [block.get("statement_id")] if block.get("statement_id") else []
            if not sids:
                fail(errors, "TECH_DESIGN_BLOCK_STATEMENT_MISSING", f"{bid}:MISSING")
            for sid_raw in sids:
                sid = str(sid_raw)
                counts[sid] = counts.get(sid, 0) + 1
                if sid not in statement_ids:
                    fail(errors, "TECH_DESIGN_BLOCK_STATEMENT_MISSING", f"{bid}:{sid or 'MISSING'}")
                else:
                    statement_blocks.add(sid)
        else:
            excluded += 1
            if not str(block.get("exclude_reason") or "").strip():
                fail(errors, "TECH_DESIGN_BLOCK_EXCLUDE_NO_REASON", bid)
            if block.get("statement_id") or block.get("statement_ids") or block.get("class"):
                fail(errors, "TECH_DESIGN_BLOCK_EXCLUDED_LIVE", bid)
            if str(block.get("excluded_by") or "") == "REVIEW":
                for problem in build_prd_index.exclusion_fields_problems(block):
                    fail(errors, "TECH_DESIGN_BLOCK_EXCLUSION_INVALID", f"{bid}:{problem}")
    if statement_ids != statement_blocks:
        fail(errors, "TECH_DESIGN_BLOCK_ACCOUNTING",
             f"missing={sorted(statement_ids - statement_blocks)[:6]} "
             f"block-only={sorted(statement_blocks - statement_ids)[:6]}")
    for sid, count in sorted(counts.items()):
        if count != 1:
            fail(errors, "TECH_DESIGN_BLOCK_ONE_TO_ONE", f"{sid}:{count}")
    cov_decl = index.get("coverage") if isinstance(index.get("coverage"), dict) else {}
    for key, value in (("blocks_total", len(blocks)),
                       ("blocks_statements", statement_block_count),
                       ("blocks_excluded", excluded)):
        if key in cov_decl and cov_decl.get(key) != value:
            fail(errors, "TECH_DESIGN_COVERAGE_COUNT_MISMATCH",
                 f"coverage.{key}={cov_decl.get(key)!r} but ledger={value}")
    problems = build_prd_index.ledger_problems(
        source_text, rel, blocks, statements, str(index.get("schema_version") or ""))
    for problem in problems[:8]:
        fail(errors, "TECH_DESIGN_BLOCK_SOURCE_MISMATCH", problem)
    ranges = index.get("processed_ranges") if isinstance(index.get("processed_ranges"), list) else []
    for problem in build_prd_index.range_problems(source_text, sections_doc, ranges)[:6]:
        fail(errors, "TECH_DESIGN_PROCESSED_RANGE_MISMATCH", problem)
    for st in statements:
        st["source_key"] = source_key
        st["source_kind"] = "TECH_DESIGN"
    return statements, sections_doc, blocks, rel, digest


def load_extra_source_ledger(root: Path, errors: list[str], source_row: dict
                             ) -> tuple[list, list, list, str, str]:
    """Load any PRESENT source that is not PRD or TECH_DESIGN.

    MULTI_SOURCE is not a label that lets non-PRD/TD sources disappear: every
    reviewed SOURCE_INDEX enters the plan ledger with its own source_key, so its
    MUST statements must still own a task and a case.
    """
    source_key = str(source_row.get("id") or "")
    kind = str(source_row.get("kind") or "").upper()
    prefix = f"SOURCE_{kind or 'UNKNOWN'}"
    path = build_source_index.index_path(root, source_key)
    if not path.is_file():
        fail(errors, f"{prefix}_INDEX_MISSING",
             f"EXECUTION/SOURCE_INDEX/{source_key}.json")
        return [], [], [], "", ""
    try:
        index = build_source_index.resolve(root, source_key)
    except Exception as exc:  # noqa: BLE001
        fail(errors, f"{prefix}_INDEX_INVALID", f"{source_key}:{exc}")
        return [], [], [], "", ""
    if str(index.get("kind") or "").upper() != kind:
        fail(errors, f"{prefix}_INDEX_KIND",
             f"{source_key}:{index.get('kind')!r} != registry {kind!r}")
    for problem in build_source_index.review_problems(index):
        code = (f"{prefix}_REVIEW_DRIFT" if problem == "SOURCE_REVIEW_DRIFT"
                else problem if problem != "SOURCE_REVIEW_PENDING"
                else f"{prefix}_REVIEW_PENDING")
        fail(errors, code, f"{source_key}:{problem}")
    statements = [s for s in as_list(index.get("statements")) if isinstance(s, dict)]
    if not statements:
        fail(errors, f"{prefix}_INDEX_NO_STATEMENTS", f"{source_key} ledger is empty")
    for value in duplicates(statements, "statement_id"):
        fail(errors, f"{prefix}_STATEMENT_DUPLICATE", value)
    for st in statements:
        sid = str(st.get("statement_id") or "")
        if not sid:
            fail(errors, f"{prefix}_STATEMENT_ID_MISSING", "empty statement_id")
        cls = str(st.get("class") or "").upper()
        if cls not in CLASSES:
            fail(errors, f"{prefix}_CLASS_INVALID", f"{sid}:{cls}")
        if cls == "UNCLASSIFIED":
            fail(errors, f"{prefix}_UNCLASSIFIED", sid)
        if not isinstance(st.get("text"), str) or not st.get("text").strip():
            fail(errors, f"{prefix}_STATEMENT_TEXT_EMPTY", sid)
    rel = str(index.get("source_path") or "")
    digest = str(index.get("source_digest") or "")
    if not rel:
        fail(errors, f"{prefix}_SOURCE_MISSING", "index does not name its source file")
        return statements, [], [], "", ""
    if rel != str(source_row.get("path") or ""):
        fail(errors, f"{prefix}_SOURCE_MISMATCH",
             f"index={rel!r} registry={source_row.get('path')!r}")
    if digest != str(source_row.get("digest") or ""):
        fail(errors, f"{prefix}_SOURCE_MISMATCH", "index digest differs from the registry")
    source = Path(rel) if Path(rel).is_absolute() else (root / rel)
    if not source.is_file():
        fail(errors, f"{prefix}_SOURCE_MISSING", f"{rel!r} is missing")
        return statements, [], [], rel, digest
    try:
        source.resolve().relative_to(root)
    except ValueError:
        fail(errors, f"{prefix}_SOURCE_OUTSIDE", f"{rel!r} is outside the package root")
    source_text = source.read_text(encoding="utf-8-sig")
    actual = "sha256:" + hashlib.sha256(source_text.encode("utf-8")).hexdigest()
    if not digest or actual != digest:
        fail(errors, f"{prefix}_SOURCE_DRIFT", "source changed after the index was frozen")
    sections_doc = [s for s in index.get("sections") or [] if isinstance(s, dict)]
    blocks = index.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        fail(errors, f"{prefix}_BLOCK_LEDGER_MISSING", "block ledger is empty")
        blocks = []
    if str(index.get("block_parser") or "") != build_prd_index.BLOCK_PARSER:
        fail(errors, f"{prefix}_BLOCK_PARSER",
             f"block_parser={index.get('block_parser')!r}")
    statement_ids = {str(s.get("statement_id")) for s in statements}
    section_ids = {str(s.get("section_id")) for s in sections_doc}
    total = len(source_text.splitlines())
    seen_blocks, statement_blocks = set(), set()
    counts: dict[str, int] = {}
    for block in blocks:
        if not isinstance(block, dict):
            fail(errors, f"{prefix}_BLOCK_INVALID", "non-object block")
            continue
        bid = str(block.get("block_id") or "")
        disposition = str(block.get("disposition") or "").upper()
        if not bid or disposition not in {"STATEMENT", "EXCLUDED"}:
            fail(errors, f"{prefix}_BLOCK_INVALID", bid or "<missing>")
            continue
        if bid in seen_blocks:
            fail(errors, f"{prefix}_BLOCK_DUPLICATE", bid)
        seen_blocks.add(bid)
        a, b = block.get("line_start"), block.get("line_end")
        if (not isinstance(a, int) or isinstance(a, bool)
                or not isinstance(b, int) or isinstance(b, bool)
                or a < 1 or a > b or b > total):
            fail(errors, f"{prefix}_BLOCK_RANGE", bid)
        if str(block.get("section_id") or "") not in section_ids:
            fail(errors, f"{prefix}_BLOCK_UNKNOWN_SECTION", bid)
        if disposition == "STATEMENT":
            sids = block.get("statement_ids")
            if not isinstance(sids, list) or not sids:
                sids = [block.get("statement_id")] if block.get("statement_id") else []
            if not sids:
                fail(errors, f"{prefix}_BLOCK_STATEMENT_MISSING", f"{bid}:MISSING")
            for sid_raw in sids:
                sid = str(sid_raw)
                counts[sid] = counts.get(sid, 0) + 1
                if sid not in statement_ids:
                    fail(errors, f"{prefix}_BLOCK_STATEMENT_MISSING", f"{bid}:{sid}")
                else:
                    statement_blocks.add(sid)
        else:
            if not str(block.get("exclude_reason") or "").strip():
                fail(errors, f"{prefix}_BLOCK_EXCLUDE_NO_REASON", bid)
            if block.get("statement_id") or block.get("statement_ids") or block.get("class"):
                fail(errors, f"{prefix}_BLOCK_EXCLUDED_LIVE", bid)
    if statement_ids != statement_blocks:
        fail(errors, f"{prefix}_BLOCK_ACCOUNTING",
             f"missing={sorted(statement_ids - statement_blocks)[:6]} "
             f"block-only={sorted(statement_blocks - statement_ids)[:6]}")
    for sid, count in sorted(counts.items()):
        if count != 1:
            fail(errors, f"{prefix}_BLOCK_ONE_TO_ONE", f"{sid}:{count}")
    for problem in build_prd_index.ledger_problems(
            source_text, rel, blocks, statements,
            str(index.get("block_schema_version") or ""))[:8]:
        fail(errors, f"{prefix}_BLOCK_SOURCE_MISMATCH", problem)
    ranges = index.get("processed_ranges") if isinstance(index.get("processed_ranges"), list) else []
    for problem in build_prd_index.range_problems(source_text, sections_doc, ranges)[:6]:
        fail(errors, f"{prefix}_PROCESSED_RANGE_MISMATCH", problem)
    for st in statements:
        st["source_key"] = source_key
        st["source_kind"] = kind
    return statements, sections_doc, blocks, rel, digest


def build(root: Path) -> tuple[dict | None, list[str]]:
    root = root.resolve()
    errors: list[str] = []

    draft_dir = root / "construction/DRAFTS"
    if draft_dir.is_dir():
        for draft_path in sorted(draft_dir.rglob("*.json")):
            draft = load(draft_path, {})
            if isinstance(draft, dict) and str(draft.get("status") or "").upper() == "DRAFT":
                fail(errors, "PLAN_DRAFT_REJECTED", draft_path.relative_to(root).as_posix())
    mapped = load(root / "construction/PLAN_MAPPING.json", {})
    if isinstance(mapped, dict) and str(mapped.get("status") or "").upper() == "DRAFT":
        fail(errors, "PLAN_DRAFT_REJECTED", "construction/PLAN_MAPPING.json")

    applicability_path = root / "MODEL/APPLICABILITY.json"
    applicability = load(applicability_path) if applicability_path.is_file() else None
    app_decision = "REQUIRED"
    if isinstance(applicability, dict):
        app_decision = str(applicability.get("model_decision") or "").upper() or "REQUIRED"
    model_na = app_decision == "NOT_APPLICABLE"
    model_state = {"status": "NOT_APPLICABLE", "doc": {}}
    if not model_na:
        model_state = model_index.check(root)
        if model_state.get("status") != "ALIGNED":
            fail(errors, "MODEL_INDEX_NOT_ALIGNED", f"status={model_state.get('status')}")
    model_result = model_check.run(root)
    if model_result.get("result") not in {"PASS", "WARN"}:
        counts = model_result.get("finding_counts") or {}
        codes = [f.get("code") for f in model_result.get("findings") or []
                 if f.get("severity") in {"P0", "P1"}]
        fail(errors, "MODEL_GATE_FAILED", f"P1={counts.get('P1', '?')} codes={codes}")

    check_semantic_promotions(root, errors)

    # v6 has one source ledger: EXECUTION/SOURCE_INDEX/<source_id>.json.
    # PRD_INDEX/TECH_DESIGN_INDEX are derived views only; a package without the
    # canonical index is not compilable.
    registry_path = root / "EXECUTION/SOURCE_REGISTRY.json"
    source_index_dir = root / "EXECUTION/SOURCE_INDEX"
    has_source_index = source_index_dir.is_dir() and any(source_index_dir.glob("*.json"))
    if not has_source_index:
        errors.append("SOURCE_INDEX_REQUIRED: EXECUTION/SOURCE_INDEX/<source_id>.json "
                      "(build it with build_source_index.py)")
    if registry_path.is_file():
        registry = source_registry_v6.load(registry_path)
        if not isinstance(registry, dict):
            errors.append("SOURCE_REGISTRY_INVALID: EXECUTION/SOURCE_REGISTRY.json is not an object")
            registry = source_registry_v6.synthesize(root)
    elif has_source_index:
        registry = source_registry_v6.synthesize(root)
        errors.append("SOURCE_REGISTRY_MISSING: EXECUTION/SOURCE_REGISTRY.json")
    else:
        registry = source_registry_v6.synthesize(root)
    errors.extend(source_registry_v6.validate(root, registry))
    external_rows, conflict_error = source_conflicts.external_rows(root)
    if conflict_error:
        errors.append(f"{conflict_error}: EXECUTION/SOURCE_CONFLICTS.json")
    for row in external_rows:
        if str(row.get("status") or "OPEN").upper() == "OPEN":
            errors.append(f"SOURCE_CONFLICT_OPEN: {row.get('conflict_id') or '<conflict>'}")
    if has_source_index:
        check_source_admission(root, registry, errors)
    source_mode = str(registry.get("mode") or "").upper()
    package_scope = str(registry.get("package_scope") or "").upper()
    present_kinds = {str(s.get("kind") or "").upper()
                     for s in registry.get("sources") or []
                     if isinstance(s, dict)
                     and str(s.get("status") or "").upper() == "PRESENT"}
    if source_mode == "MULTI_SOURCE" and "PRD" not in present_kinds:
        fail(errors, "SOURCE_PRD_REQUIRED",
             "MULTI_SOURCE requires a PRESENT PRD source; use TECH_DESIGN_ONLY for a technical-only package.")
    prd_required = source_mode in {"PRD_ONLY", "DUAL", "MULTI_SOURCE"}
    td_required = (source_mode in {"TECH_DESIGN_ONLY", "DUAL"}
                   or (source_mode == "MULTI_SOURCE" and "TECH_DESIGN" in present_kinds))
    try:
        prd_source_id, prd_index_doc = (load_source_index(root, registry, "PRD")
                                        if prd_required else ("prd", None))
    except Exception as exc:  # noqa: BLE001
        fail(errors, "SOURCE_INDEX_INVALID", f"PRD:{exc}")
        return None, errors
    if prd_index_doc is not None:
        prd = build_source_index.plan_view(prd_index_doc, "PRD")
        for problem in build_source_index.review_problems(prd_index_doc):
            fail(errors, problem, f"{prd_source_id}:{problem}")
    else:
        prd = {}
        if prd_required:
            fail(errors, "SOURCE_INDEX_MISSING",
                 f"EXECUTION/SOURCE_INDEX/{prd_source_id}.json")
            return None, errors
    statements = []
    sections_doc = []
    blocks = []
    prd_rel = ""
    prd_digest = ""
    if prd_required:
        review = prd.get("review") if isinstance(prd.get("review"), dict) else {}
        if str(review.get("verdict") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}:
            fail(errors, "PRD_REVIEW_PENDING", "PRD index has no PASS review")
        statements = [s for s in as_list(prd.get("statements")) if isinstance(s, dict)]
        if not statements:
            fail(errors, "PRD_INDEX_NO_STATEMENTS", "reviewed PRD ledger is empty")
        early_mapping = load(root / "construction/PLAN_MAPPING.json", {})
        early_derivation = derivation.load(
            root, early_mapping if isinstance(early_mapping, dict) else {})
        derived_ids = {str(sid) for row in (early_derivation.get("obligations") or [])
                       if isinstance(row, dict)
                       for sid in (row.get("source_statement_ids") or [])}
        derived_ids |= {str(row.get("source_statement_id"))
                        for row in (early_derivation.get("exclusions") or [])
                        if isinstance(row, dict) and row.get("source_statement_id")}
        unclassified = [s for s in statements
                        if str(s.get("class") or "").upper() == "UNCLASSIFIED"
                        and str(s.get("statement_id")) not in derived_ids]
        if unclassified:
            fail(errors, "PRD_UNCLASSIFIED",
                 f"{len(unclassified)} statement(s) need review or a reviewed PRD derivation")
        for value in duplicates(statements, "statement_id"):
            fail(errors, "PRD_STATEMENT_DUPLICATE", value)
        blocks = prd.get("blocks")
        schema = str(prd.get("schema_version") or "")
        if schema not in {"1.0", "1.1", "1.2"}:
            fail(errors, "PRD_INDEX_VERSION", f"unsupported PRD index schema_version {schema!r}")
        strict_blocks = schema in {"1.1", "1.2"}
        sections_doc = [s for s in prd.get("sections") or [] if isinstance(s, dict)]
        # The schema string is part of the mutable ledger. A 1.0 label cannot
        # downgrade a ledger that still carries 1.1 evidence; the source
        # provenance below is unconditional so deleting the evidence does not
        # help either.
        downgraded = (schema == "1.0" and (
            blocks is not None or "block_parser" in prd
            or any(s.get("sha256") for s in sections_doc)))
        if downgraded:
            fail(errors, "PRD_INDEX_VERSION",
                 "schema 1.0 carries 1.1 ledger fields; rebuild EXECUTION/PRD_INDEX.json")
        if strict_blocks and str(prd.get("block_parser") or "") != build_prd_index.BLOCK_PARSER:
            fail(errors, "PRD_BLOCK_PARSER",
                 f"block_parser={prd.get('block_parser')!r}; rebuild with build_prd_index {build_prd_index.BLOCK_PARSER}")
        if blocks is None:
            if strict_blocks:
                fail(errors, "PRD_BLOCK_LEDGER_MISSING", "PRD index 1.1 has no block ledger")
        elif not isinstance(blocks, list) or not blocks:
            fail(errors, "PRD_BLOCK_LEDGER_MISSING", "PRD block ledger is empty or not a list")
        else:
            statement_ids = {str(s.get("statement_id")) for s in statements}
            statement_by_id = {str(s.get("statement_id")): s for s in statements}
            section_ids = {str(s.get("section_id")): s for s in prd.get("sections") or [] if isinstance(s, dict)}
            prd_lines = (prd.get("prd") or {}).get("lines") if isinstance(prd.get("prd"), dict) else None
            seen_blocks, statement_blocks = set(), set()
            statement_block_counts: dict[str, int] = {}
            statement_block_count = 0
            excluded_count = 0
            for block in blocks:
                if not isinstance(block, dict):
                    fail(errors, "PRD_BLOCK_INVALID", "non-object block")
                    continue
                bid = str(block.get("block_id") or "")
                disposition = str(block.get("disposition") or "").upper()
                if not bid or disposition not in {"STATEMENT", "EXCLUDED"}:
                    fail(errors, "PRD_BLOCK_INVALID", f"{bid or '<missing>'}:{disposition or 'MISSING'}")
                    continue
                if bid in seen_blocks:
                    fail(errors, "PRD_BLOCK_DUPLICATE", bid)
                seen_blocks.add(bid)
                a, b = block.get("line_start"), block.get("line_end")
                if (not isinstance(a, int) or isinstance(a, bool)
                        or not isinstance(b, int) or isinstance(b, bool)
                        or a < 1 or a > b or (isinstance(prd_lines, int) and b > prd_lines)):
                    fail(errors, "PRD_BLOCK_RANGE", bid)
                section = section_ids.get(str(block.get("section_id")))
                if not section:
                    fail(errors, "PRD_BLOCK_UNKNOWN_SECTION", bid)
                elif (isinstance(section.get("start_line"), int) and isinstance(section.get("end_line"), int)
                      and isinstance(a, int) and isinstance(b, int)
                      and (a < section["start_line"] or b > section["end_line"])):
                    fail(errors, "PRD_BLOCK_RANGE", bid)
                if disposition == "STATEMENT":
                    statement_block_count += 1
                    sids = block.get("statement_ids")
                    if not isinstance(sids, list) or not sids:
                        sids = [block.get("statement_id")] if block.get("statement_id") else []
                    if not sids:
                        fail(errors, "PRD_BLOCK_STATEMENT_MISSING", f"{bid}:MISSING")
                    classes = []
                    for sid_raw in sids:
                        sid = str(sid_raw)
                        statement_block_counts[sid] = statement_block_counts.get(sid, 0) + 1
                        if sid not in statement_ids:
                            fail(errors, "PRD_BLOCK_STATEMENT_MISSING", f"{bid}:{sid or 'MISSING'}")
                        else:
                            statement_blocks.add(sid)
                            classes.append(str((statement_by_id.get(sid) or {}).get("class") or "").upper())
                    if classes:
                        unique = sorted(set(classes))
                        aggregate = unique[0] if len(unique) == 1 else "MIXED"
                        if str(block.get("class") or "").upper() != aggregate:
                            fail(errors, "PRD_BLOCK_CLASS", f"{bid}:{aggregate}")
                        if block.get("classes") not in (None, classes):
                            fail(errors, "PRD_BLOCK_CLASSES", bid)
                else:
                    excluded_count += 1
                    if not str(block.get("exclude_reason") or "").strip():
                        fail(errors, "PRD_BLOCK_EXCLUDE_NO_REASON", bid)
                    if block.get("statement_id") or block.get("statement_ids") or block.get("class"):
                        fail(errors, "PRD_BLOCK_EXCLUDED_LIVE", bid)
                    if str(block.get("excluded_by") or "") == "REVIEW":
                        for problem in build_prd_index.exclusion_fields_problems(block):
                            fail(errors, "PRD_BLOCK_EXCLUSION_INVALID", f"{bid}:{problem}")
            if statement_ids != statement_blocks:
                fail(errors, "PRD_BLOCK_ACCOUNTING",
                     f"statement/block bijection missing={sorted(statement_ids - statement_blocks)[:6]} "
                     f"block-only={sorted(statement_blocks - statement_ids)[:6]}")
            for sid, count in sorted(statement_block_counts.items()):
                if count != 1:
                    fail(errors, "PRD_BLOCK_ONE_TO_ONE", f"{sid}:{count} statement blocks")
            cov_decl = prd.get("coverage") if isinstance(prd.get("coverage"), dict) else {}
            for key, actual in (("blocks_total", len(blocks)),
                                ("blocks_statements", statement_block_count),
                                ("blocks_excluded", excluded_count)):
                if key in cov_decl and cov_decl.get(key) != actual:
                    fail(errors, "PRD_COVERAGE_COUNT_MISMATCH",
                         f"coverage.{key}={cov_decl.get(key)!r} but ledger={actual}")
        prd_meta = prd.get("prd") if isinstance(prd.get("prd"), dict) else {}
        prd_rel = str(prd_meta.get("path") or "")
        prd_digest = str(prd_meta.get("digest") or prd_meta.get("sha256") or "")
        prd_sources = [s for s in registry.get("sources") or [] if isinstance(s, dict)
                       and str(s.get("kind") or "").upper() == "PRD"
                       and str(s.get("status") or "").upper() == "PRESENT"]
        if prd_rel and prd_sources:
            if not any(str(s.get("path") or "") == prd_rel for s in prd_sources):
                fail(errors, "SOURCE_REGISTRY_PRD_MISMATCH",
                     f"registry PRD {[str(s.get('path') or '') for s in prd_sources]} != {prd_rel!r}")
            elif prd_digest and not any(str(s.get("digest") or "") == prd_digest for s in prd_sources):
                fail(errors, "SOURCE_REGISTRY_PRD_MISMATCH",
                     "registry PRD digest differs from the frozen PRD index digest")
        block_rows = blocks if isinstance(blocks, list) else []
        if not prd_rel:
            fail(errors, "PRD_SOURCE_MISSING", "PRD index does not name its source file")
        else:
            source = Path(prd_rel) if Path(prd_rel).is_absolute() else (root / prd_rel)
            if not source.is_file():
                fail(errors, "PRD_SOURCE_MISSING", f"PRD source {prd_rel!r} is missing")
            else:
                source_text = source.read_text(encoding="utf-8-sig")
                actual = "sha256:" + hashlib.sha256(source_text.encode("utf-8")).hexdigest()
                if not prd_digest or actual != prd_digest:
                    fail(errors, "PRD_SOURCE_DRIFT", "PRD source changed after the index was frozen")
                if isinstance(prd_meta.get("lines"), int) and prd_meta.get("lines") != len(source_text.splitlines()):
                    fail(errors, "PRD_SOURCE_LINES", "PRD line count differs from the source")
                try:
                    source.resolve().relative_to(root)
                except ValueError:
                    fail(errors, "PRD_SOURCE_OUTSIDE",
                         f"{prd_rel!r} is outside the package root; the package PRD is the only executable source")
                problems = build_prd_index.ledger_problems(
                    source_text, prd_rel, block_rows, statements, schema)
                for problem in problems[:8]:
                    fail(errors, "PRD_BLOCK_SOURCE_MISMATCH", problem)
                if len(problems) > 8:
                    fail(errors, "PRD_BLOCK_SOURCE_MISMATCH",
                         f"... and {len(problems) - 8} more source/ledger differences")
                ranges = prd.get("processed_ranges") if isinstance(prd.get("processed_ranges"), list) else []
                range_issues = build_prd_index.range_problems(source_text, sections_doc, ranges)
                for problem in range_issues[:6]:
                    fail(errors, "PRD_PROCESSED_RANGE_MISMATCH", problem)
        for st in statements:
            if not str(st.get("statement_id") or ""):
                fail(errors, "PRD_STATEMENT_ID_MISSING", "empty statement_id")
            cls = str(st.get("class") or "").upper()
            if cls not in CLASSES:
                fail(errors, "PRD_CLASS_INVALID", f"{st.get('statement_id')}:{cls}")
            if not isinstance(st.get("text"), str) or not st.get("text").strip():
                fail(errors, "PRD_STATEMENT_TEXT_EMPTY", str(st.get("statement_id")))
            if schema == "1.2" and st.get("text_span") is None:
                fail(errors, "PRD_STATEMENT_SPAN_MISSING", str(st.get("statement_id")))

    if prd_required:
        for st in statements:
            st["source_key"] = prd_source_id
            st["source_kind"] = "PRD"
    prd_statements = statements if prd_required else []
    td_statements: list = []
    td_sections: list = []
    td_blocks: list = []
    td_rel = ""
    td_digest = ""
    try:
        td_source_id, td_index_doc = (load_source_index(root, registry, "TECH_DESIGN")
                                      if td_required else ("tech_design", None))
    except Exception as exc:  # noqa: BLE001
        fail(errors, "SOURCE_INDEX_INVALID", f"TECH_DESIGN:{exc}")
        return None, errors
    if td_required:
        if td_index_doc is not None:
            for problem in build_source_index.review_problems(td_index_doc):
                fail(errors, problem if problem != "SOURCE_REVIEW_DRIFT"
                     else "TECH_DESIGN_REVIEW_DRIFT", f"{td_source_id}:{problem}")
        td_view = (build_source_index.plan_view(td_index_doc, "TECH_DESIGN")
                   if td_index_doc is not None else None)
        td_statements, td_sections, td_blocks, td_rel, td_digest = load_tech_design_ledger(
            root, registry, errors, td_view)
        statements = statements + td_statements
        sections_doc = sections_doc + td_sections
        blocks = (blocks if isinstance(blocks, list) else []) + td_blocks
        for value in duplicates(statements, "statement_id"):
            fail(errors, "SOURCE_STATEMENT_DUPLICATE", value)

    # MULTI_SOURCE: every other PRESENT source keeps its own reviewed ledger.
    # Dropping API/UX/ADR statements here would silently delete their MUSTs from
    # coverage and acceptance, so all of them enter the same statement set.
    extra_sources = [s for s in registry.get("sources") or [] if isinstance(s, dict)
                     and str(s.get("status") or "").upper() == "PRESENT"
                     and str(s.get("kind") or "").upper() not in {"PRD", "TECH_DESIGN"}]
    for row in extra_sources:
        extra_statements, extra_sections, extra_blocks, _, _ = load_extra_source_ledger(
            root, errors, row)
        statements = statements + extra_statements
        sections_doc = sections_doc + extra_sections
        blocks = (blocks if isinstance(blocks, list) else []) + extra_blocks
    if extra_sources:
        for value in duplicates(statements, "statement_id"):
            fail(errors, "SOURCE_STATEMENT_DUPLICATE", value)

    bindings_required = source_registry_v6.requires_bindings(registry)
    bindings_doc: dict = {}
    if bindings_required:
        bindings_doc = build_source_bindings.build(
            root, source_mode, prd_statements, td_statements, required=True)
        errors.extend(bindings_doc.get("input_errors") or [])
    elif (root / "construction/SOURCE_BINDINGS.json").is_file():
        fail(errors, "SOURCE_BINDINGS_OUT_OF_SCOPE",
             "construction/SOURCE_BINDINGS.json exists but the registry has no PRD+TECH_DESIGN pair")

    mapping = load(root / "construction/PLAN_MAPPING.json", {})
    derivation_doc = derivation.load(root, mapping)
    derivation_required = mapping.get("derivation_required")
    if derivation_required is not None and not isinstance(derivation_required, bool):
        fail(errors, "DERIVATION_REQUIRED_INVALID",
             f"derivation_required must be true/false, got {derivation_required!r}")
        derivation_required = bool(derivation_required)
    if derivation_required is None:
        derivation_required = str(mapping.get("profile") or "").lower() == "commerce"
    if derivation_required is True and not derivation_doc:
        fail(errors, "PRD_DERIVATION_MISSING",
             "construction/PRD_DERIVATION.json (reviewed) is required for this plan")
    if not isinstance(mapping, dict):
        fail(errors, "PLAN_MAPPING_MISSING", "construction/PLAN_MAPPING.json")
        return None, errors
    package = mapping.get("package")
    if (not isinstance(package, dict) or not isinstance(package.get("name"), str)
            or not package.get("name").strip() or not isinstance(package.get("version"), str)
            or not package.get("version").strip()):
        fail(errors, "PLAN_PACKAGE_MISSING", "mapping.package.name/version must be non-empty strings")
    if not isinstance(mapping.get("profile"), str) or not mapping.get("profile").strip():
        fail(errors, "PLAN_PROFILE_MISSING", "mapping.profile must be a non-empty string")
    if not isinstance(applicability, dict):
        fail(errors, "MODEL_APPLICABILITY_MISSING",
             "MODEL/APPLICABILITY.json is required for a compiled plan")
    else:
        app_profile = str(applicability.get("profile") or "").strip().lower()
        plan_profile = str(mapping.get("profile") or "").strip().lower()
        if app_profile != plan_profile:
            fail(errors, "MODEL_APPLICABILITY_PROFILE",
                 f"applicability.profile={app_profile!r} != mapping.profile={plan_profile!r}")
    if not isinstance(mapping.get("hardening"), bool):
        fail(errors, "PLAN_HARDENING_INVALID", "mapping.hardening must be a boolean")
    for key in sorted(set(mapping) & FORBIDDEN_FIELDS):
        fail(errors, "PLAN_CONTROL_FIELD_FORBIDDEN", key)
    for key in sorted(set(mapping) - DERIVED_FIELDS - PASSTHROUGH_FIELDS - FORBIDDEN_FIELDS):
        fail(errors, "PLAN_UNKNOWN_FIELD", key)
    decisions_path = mapping.get("plan_decisions_path")
    if decisions_path is not None:
        if not isinstance(decisions_path, str) or not decisions_path.strip():
            fail(errors, "PLAN_DECISIONS_PATH_INVALID", "must be a string")
        else:
            problem = path_problem(root, decisions_path)
            if problem:
                fail(errors, "PLAN_DECISIONS_PATH_INVALID", f"{decisions_path}:{problem}")
            elif not (root / decisions_path).is_file():
                fail(errors, "PLAN_DECISIONS_FILE_MISSING", decisions_path)

    transactions = model_rows(root, "transactions.json", "transactions")
    tx_by_id = {str(t.get("transaction_id")): t for t in transactions}
    providers = model_rows(root, "providers.json", "providers")
    provider_ids = ids(providers, "provider_id")
    page_rows = model_rows(root, "pages.json", "pages")
    pages = ids(page_rows, "page_id")
    journeys = ids(model_rows(root, "journeys.json", "journeys"), "journey_id")

    starts = [s for s in as_list(mapping.get("starts")) if isinstance(s, dict)]
    tasks = [t for t in as_list(mapping.get("tasks")) if isinstance(t, dict)]
    acceptance = [a for a in as_list(mapping.get("acceptance")) if isinstance(a, dict)]
    derived_coverage: dict[str, list[str]] = {}
    derived_class: dict[str, str] = {}
    derived_tasks: dict[str, list[str]] = {}
    behaviors_by_task: dict[str, list[dict]] = {}
    if derivation_doc:
        derived_coverage, derived_class, derivation_errors = derivation.validate(
            root, derivation_doc, prd, prd_statements, tasks, acceptance)
        for problem in derivation_errors:
            code = problem.split(":", 1)[0]
            fail(errors, code if code.startswith("PRD_DERIVATION") else "PRD_DERIVATION_INVALID",
                 problem)
        by_gate: dict[str, list[str]] = {}
        for obligation in derivation_doc.get("obligations") or []:
            if not isinstance(obligation, dict):
                continue
            did = str(obligation.get("derivation_id") or "")
            for aid in obligation.get("acceptance_ids") or []:
                by_gate.setdefault(str(aid), []).append(did)
            for sid in obligation.get("source_statement_ids") or []:
                bucket = derived_tasks.setdefault(str(sid), [])
                for tid in obligation.get("task_ids") or []:
                    if str(tid) not in bucket:
                        bucket.append(str(tid))
            behavior = {
                "behavior_id": f"BEH-{did}",
                "derivation_id": did,
                "title": str(obligation.get("title") or did),
                "class": str(obligation.get("class") or ""),
                "type": str(obligation.get("type") or ""),
                "given": str(obligation.get("given") or ""),
                "when": str(obligation.get("when") or ""),
                "then": str(obligation.get("then") or obligation.get("outcome") or ""),
                "outcome": str(obligation.get("outcome") or ""),
                "readback": str(obligation.get("readback") or ""),
                "oracle": str(obligation.get("oracle") or ""),
                "negative_cases": [x for x in (obligation.get("negative_cases") or [])
                                   if isinstance(x, dict)],
                "acceptance_ids": [str(x) for x in (obligation.get("acceptance_ids") or []) if str(x)],
            }
            for tid in obligation.get("task_ids") or []:
                tid = str(tid)
                bucket = behaviors_by_task.setdefault(tid, [])
                if not any(x.get("behavior_id") == behavior["behavior_id"] for x in bucket):
                    bucket.append(dict(behavior))
        for row in acceptance:
            aid = str(row.get("acceptance_id") or row.get("gate_id") or "")
            if by_gate.get(aid):
                row["derivation_ids"] = list(dict.fromkeys(by_gate[aid]))
        for tid, rows in behaviors_by_task.items():
            seen_ids: set[str] = set()
            gate_owner: dict[str, str] = {}
            for behavior in rows:
                bid = str(behavior.get("behavior_id") or "")
                if not bid or bid in seen_ids:
                    fail(errors, "TDD_BEHAVIOR_DUPLICATE", f"{tid}:{bid or '<missing>'}")
                seen_ids.add(bid)
                covers = [str(x) for x in (behavior.get("acceptance_ids") or []) if str(x)]
                if not covers:
                    fail(errors, "TDD_BEHAVIOR_NO_CASE", f"{tid}:{bid}")
                for aid in covers:
                    owner = gate_owner.get(aid)
                    if owner and owner != bid:
                        fail(errors, "TDD_BEHAVIOR_SHARED_GATE",
                             f"{tid}:{aid}:{owner},{bid}; split the gate or merge the obligations")
                    gate_owner[aid] = bid
        for row in acceptance:
            aid = str(row.get("acceptance_id") or row.get("gate_id") or "")
            owners = {str(row.get("task_id"))} | {
                str(x) for x in as_list(row.get("task_ids"))}
            for did in row.get("derivation_ids") or []:
                covered = any(
                    str(b.get("derivation_id")) == str(did)
                    and str(b.get("task_id", tid)) in owners
                    for tid, rows in behaviors_by_task.items() for b in rows)
                if not covered:
                    fail(errors, "TDD_BEHAVIOR_NOT_BOUND",
                         f"{aid}:{did}; the obligation has no behavior on this Task")
    if not starts:
        fail(errors, "PLAN_STARTS_EMPTY", "mapping.starts")
    if not tasks:
        fail(errors, "PLAN_TASKS_EMPTY", "mapping.tasks")
    if not acceptance:
        fail(errors, "PLAN_ACCEPTANCE_EMPTY", "mapping.acceptance")

    for rows, key, code in ((starts, "start_id", "START_DUPLICATE"), (tasks, "task_id", "TASK_DUPLICATE"),
                            (acceptance, "acceptance_id", "CASE_DUPLICATE")):
        for value in duplicates(rows, key):
            fail(errors, code, value)
    start_ids = ids(starts, "start_id")
    task_ids = ids(tasks, "task_id")
    case_ids = ids(acceptance, "acceptance_id")
    seen_tx: dict[str, str] = {}
    for start in starts:
        sid = str(start.get("start_id"))
        if sid.upper() == "PACKAGE":
            fail(errors, "START_ID_RESERVED", sid)
        if not isinstance(start.get("title"), str) or not start.get("title").strip():
            fail(errors, "START_TITLE_MISSING", sid)
        members = [str(x) for x in as_list(start.get("task_ids"))]
        if not members:
            fail(errors, "START_NO_TASKS", sid)
        for tid in members:
            if tid not in task_ids:
                fail(errors, "START_UNKNOWN_TASK", f"{sid}:{tid}")
        for dep in as_list(start.get("depends_on")):
            if str(dep) not in start_ids:
                fail(errors, "START_UNKNOWN_DEP", f"{sid}:{dep}")
    membership: dict[str, list[str]] = {}
    for start in starts:
        for tid in as_list(start.get("task_ids")):
            membership.setdefault(str(tid), []).append(str(start.get("start_id")))
    for tid, owners in membership.items():
        if len(owners) > 1:
            fail(errors, "TASK_MULTI_START", f"{tid}:{','.join(owners)}")

    acceptance_by_task: dict[str, list[dict]] = {}
    for row in acceptance:
        aid = str(row.get("acceptance_id"))
        tid = str(row.get("task_id") or "")
        if tid not in task_ids:
            fail(errors, "CASE_UNKNOWN_TASK", f"{aid}:{tid}")
        for key in ("layer", "command", "oracle"):
            if not isinstance(row.get(key), str) or not row.get(key).strip():
                fail(errors, "CASE_FIELD_MISSING", f"{aid}:{key}")
        if "generated_by" in row:
            fail(errors, "CASE_FIELD_FORBIDDEN", f"{aid}:generated_by")
        if "expected" in row and (not isinstance(row.get("expected"), dict)
                                  or not row.get("expected")):
            fail(errors, "CASE_EXPECTED_INVALID", aid)
        if not as_list(row.get("required_artifacts")):
            fail(errors, "CASE_ARTIFACTS_MISSING", aid)
        if row.get("db_assertions") and "db_snapshot" not in as_list(row.get("required_artifacts")):
            # The plan is the contract; the snapshot requirement is written
            # here so ACCEPTANCE and the plan cannot drift apart.
            row["required_artifacts"] = as_list(row.get("required_artifacts")) + ["db_snapshot"]
        acceptance_by_task.setdefault(tid, []).append(row)

    for task in tasks:
        tid = str(task.get("task_id"))
        layer_problem = quality_rules.layer_list_problem(task)
        if layer_problem:
            fail(errors, "AFFECTED_LAYERS_INVALID", f"{tid}:{layer_problem}")
        permission_problem = quality_rules.permission_list_problem(task)
        if permission_problem:
            fail(errors, "TASK_PERMISSIONS_INVALID", f"{tid}:{permission_problem}")
        sid = str(task.get("start_id") or "")
        if sid not in start_ids:
            fail(errors, "TASK_UNKNOWN_START", f"{tid}:{sid}")
        elif tid not in {str(x) for x in as_list(next((s0.get("task_ids") for s0 in starts
                                                      if str(s0.get("start_id")) == sid), []))}:
            fail(errors, "TASK_START_MEMBERSHIP", f"{tid}:{sid}")
        if not model_na and not str(task.get("business_object") or "").strip():
            fail(errors, "TASK_BUSINESS_OBJECT_MISSING", tid)
        if not isinstance(task.get("depends_on"), list):
            fail(errors, "TASK_DEPENDS_ON_INVALID", tid)
        for dep in as_list(task.get("depends_on")):
            if str(dep) not in task_ids and str(dep) not in start_ids:
                fail(errors, "TASK_UNKNOWN_DEP", f"{tid}:{dep}")
        if "acceptance_ids" in task and not isinstance(task.get("acceptance_ids"), list):
            fail(errors, "TASK_ACCEPTANCE_IDS_INVALID", tid)
        own_cases = {str(a.get("acceptance_id")) for a in acceptance_by_task.get(tid, [])}
        for cid in as_list(task.get("acceptance_ids")):
            if str(cid) not in case_ids:
                fail(errors, "TASK_UNKNOWN_CASE", f"{tid}:{cid}")
            elif str(cid) not in own_cases:
                fail(errors, "TASK_CASE_OTHER_OWNER", f"{tid}:{cid}")
        for path_key in ("write_paths", "test_paths"):
            for rel in as_list(task.get(path_key)):
                if not isinstance(rel, str) or not rel.strip():
                    fail(errors, "TASK_PATH_INVALID", f"{tid}:{path_key}:{rel!r}")
                    continue
                problem = path_problem(root, rel)
                if problem:
                    fail(errors, "TASK_PATH_UNSAFE", f"{tid}:{path_key}:{rel}:{problem}")
        # A declared NOT_APPLICABLE model has no domain transactions; its Tasks
        # still owe paths, acceptance cases and filter boundaries. Only a Task
        # that actually names a transaction is bound to one.
        txid = str(task.get("transaction_id") or "")
        tx = tx_by_id.get(txid)
        if txid or not model_na:
            if not tx:
                fail(errors, "TASK_UNKNOWN_TRANSACTION", f"{tid}:{txid}")
            else:
                if txid in seen_tx:
                    fail(errors, "TRANSACTION_MULTI_OWNER", f"{txid}:{seen_tx[txid]},{tid}")
                seen_tx[txid] = tid
                if str(task.get("business_object") or "") and str(task.get("business_object")) not in {
                        str(x) for x in as_list(tx.get("objects"))}:
                    fail(errors, "TASK_BUSINESS_OBJECT_MISMATCH", f"{tid}:{task.get('business_object')}")
                if task.get("transaction_boundary") and str(task.get("transaction_boundary")) != txid:
                    fail(errors, "TASK_TRANSACTION_MISMATCH", f"{tid}:{task.get('transaction_boundary')}")
                derived_refs = [txid] + [str(x) for x in as_list(tx.get("objects"))]
                if task.get("model_refs") and {str(x) for x in as_list(task.get("model_refs"))} != set(derived_refs):
                    fail(errors, "TASK_MODEL_REFS_MISMATCH", f"{tid}:{task.get('model_refs')}!={derived_refs}")
        for key in ("write_paths", "test_paths"):
            if not as_list(task.get(key)):
                fail(errors, "TASK_PATH_MISSING", f"{tid}:{key}")
        if not acceptance_by_task.get(tid):
            fail(errors, "TASK_NO_CASE", tid)
        for pid in as_list(task.get("provider_ids")):
            if str(pid) not in provider_ids:
                fail(errors, "TASK_UNKNOWN_PROVIDER", f"{tid}:{pid}")
        for pid in as_list(task.get("page_ids")):
            if str(pid) not in pages:
                fail(errors, "TASK_UNKNOWN_PAGE", f"{tid}:{pid}")
        for jid in as_list(task.get("journey_ids")):
            if str(jid) not in journeys:
                fail(errors, "TASK_UNKNOWN_JOURNEY", f"{tid}:{jid}")
        for cid in as_list(task.get("case_ids")):
            if str(cid) not in case_ids:
                fail(errors, "TASK_UNKNOWN_CASE", f"{tid}:{cid}")

    for page in page_rows:
        pid = str(page.get("page_id") or "")
        gate = page.get("gate") if isinstance(page.get("gate"), dict) else {}
        gate_task = str(gate.get("task_id") or "")
        if gate_task and gate_task not in task_ids:
            fail(errors, "UX_PAGE_GATE_TASK_UNKNOWN", f"{pid}:{gate_task}")
        contract = page.get("state_contract") if isinstance(page.get("state_contract"), dict) else {}
        states = contract.get("states") if isinstance(contract.get("states"), dict) else {}
        for name, row in states.items():
            if not isinstance(row, dict):
                continue
            if str(row.get("applicability") or "").upper() in {"N/A", "NA", "NOT_APPLICABLE"}:
                continue
            case_id = str(row.get("case_id") or "")
            if case_id and case_id not in case_ids:
                fail(errors, "UX_STATE_CASE_UNKNOWN", f"{pid}:{name}:{case_id}")

    for code, where, issue in vertical_slice_findings(root, mapping):
        fail(errors, code, f"{where}: {issue}")

    for txid in tx_by_id:
        if txid not in seen_tx:
            fail(errors, "TRANSACTION_UNMAPPED", txid)
    graph = {str(t.get("task_id")): {
        str(x) for x in as_list(t.get("depends_on")) if str(x) in task_ids}
        for t in tasks}
    visiting: set[str] = set()
    visited: set[str] = set()

    def _visit(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for dep in graph.get(node, set()):
            if _visit(dep):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    cycle_nodes = sorted(node for node in graph if _visit(node))
    if cycle_nodes:
        fail(errors, "TASK_DEP_CYCLE", ",".join(cycle_nodes[:8]))
    object_by = {str(o.get("object_id")): o for o in model_rows(root, "objects.json", "objects")}
    for txid, task_id in seen_tx.items():
        tx = tx_by_id[txid]
        declared_owner = str(tx.get("owner_task") or "")
        if declared_owner and declared_owner != task_id:
            fail(errors, "WRITE_TASK_OWNER_MISMATCH",
                 f"{txid}: owner_task={declared_owner} but mapped Task={task_id}")
        for oid in as_list(tx.get("write_objects")) or as_list(tx.get("objects")):
            obj = object_by.get(str(oid)) or {}
            obj_owner = str(obj.get("owner_task") or "")
            if obj_owner and obj_owner not in task_ids:
                fail(errors, "WRITE_OBJECT_OWNER_UNKNOWN", f"{oid}:{obj_owner}")
            for writer in as_list(obj.get("writer_tasks")):
                if str(writer) not in task_ids:
                    fail(errors, "WRITE_WRITER_UNKNOWN", f"{oid}:{writer}")
            for route in as_list(obj.get("event_routes")):
                if not isinstance(route, dict):
                    continue
                from_task = str(route.get("from_task") or task_id)
                to_task = str(route.get("to_task") or "")
                if to_task not in task_ids:
                    fail(errors, "WRITE_EVENT_TO_UNKNOWN", f"{oid}:{to_task}")
                elif from_task in task_ids and not task_reaches(graph, to_task, from_task):
                    fail(errors, "WRITE_EVENT_NOT_DOWNSTREAM",
                         f"{oid}: {route.get('event')} {from_task}->{to_task}")
        for row in as_list(tx.get("deferred_writes")):
            if not isinstance(row, dict):
                continue
            by_task = str(row.get("by_task") or "")
            if by_task and by_task not in task_ids:
                fail(errors, "WRITE_DEFERRED_TASK_UNKNOWN",
                     f"{txid}:{row.get('object')}:{by_task}")
        trigger_map = tx.get("trigger_writes")
        trigger_rows = (list(trigger_map.values()) if isinstance(trigger_map, dict)
                        else as_list(trigger_map))
        for row in trigger_rows:
            if not isinstance(row, dict):
                continue
            executor = str(row.get("executor_task") or "")
            if executor and executor not in task_ids:
                fail(errors, "WRITE_TRIGGER_TASK_UNKNOWN", f"{txid}:{executor}")
    task_by_id = {str(t.get("task_id")): t for t in tasks}
    for provider in providers:
        pid = str(provider.get("provider_id"))
        impl = str(provider.get("implementation_task_id") or "")
        if impl and impl not in task_ids:
            fail(errors, "PROVIDER_IMPLEMENTATION_UNKNOWN", f"{pid}:{impl}")
        elif impl and pid not in {str(x) for x in as_list(task_by_id.get(impl, {}).get("provider_ids"))}:
            fail(errors, "PROVIDER_TASK_MISMATCH", f"{pid}:{impl} does not list it")
    for task in tasks:
        tid = str(task.get("task_id"))
        for pid in as_list(task.get("provider_ids")):
            owner = next((str(p.get("implementation_task_id") or "") for p in providers
                          if str(p.get("provider_id")) == str(pid)), "")
            if owner and owner != tid:
                fail(errors, "TASK_PROVIDER_OWNER_MISMATCH", f"{tid}:{pid}:{owner}")

    case_owner: dict[str, str] = {}
    per_must = mapping.get("per_must_gates") is True or (
        mapping.get("per_must_gates") is None and mapping.get("hardening") is True)
    owners_doc = load(root / "EXECUTION/SEMANTIC_OWNERS.json") or {}
    if not isinstance(owners_doc, dict) or not owners_doc:
        draft_owners = load(root / "construction/DRAFTS/semantic-owners.json") or {}
        if isinstance(draft_owners, dict):
            payload = draft_owners.get("payload")
            owners_doc = payload if isinstance(payload, dict) else draft_owners
    owner_entries = owners_doc.get("entries") if isinstance(owners_doc, dict) else []
    owner_map = {str(row.get("statement_id")): str(row.get("task_id") or "")
                 for row in (owner_entries or []) if isinstance(row, dict)}
    for st in statements:
        cls = str(st.get("class") or "").upper()
        sid = str(st.get("statement_id"))
        tid = str(st.get("task_id") or owner_map.get(sid) or "")
        cids = [str(c) for c in as_list(st.get("case_ids")) if str(c) and str(c) != "UNASSIGNED"]
        if len(cids) != len(set(cids)):
            fail(errors, "PRD_CASE_DUPLICATE_IN_STATEMENT", sid)
        if tid == "UNASSIGNED" or tid not in task_ids:
            fail(errors, "PRD_STATEMENT_TASK_INVALID", f"{sid}:{tid}")
        for cid in cids:
            if cid not in case_ids:
                fail(errors, "PRD_UNKNOWN_CASE", f"{sid}:{cid}")
                continue
            owner = next((str(a.get("task_id")) for a in acceptance
                          if str(a.get("acceptance_id")) == cid), "")
            if owner and tid and owner != tid:
                fail(errors, "PRD_CASE_OTHER_TASK", f"{sid}:{cid}:{owner}!={tid}")
            if cls == "MUST" and not cid.startswith("AC-"):
                if cid in case_owner and case_owner[cid] != sid:
                    fail(errors, "PRD_CASE_REUSED", f"{cid}:{case_owner[cid]},{sid}")
                case_owner[cid] = sid
        if not cids and cls in {"MUST", "SHOULD", "COULD"}:
            if not (per_must and cls == "MUST"):
                fail(errors, "PRD_STATEMENT_NO_CASE", sid)

    discovery = mapping.get("discovery")
    delta = mapping.get("delta")
    if not isinstance(discovery, dict):
        fail(errors, "DISCOVERY_MISSING", "mapping.discovery")
    else:
        product = discovery.get("product") if isinstance(discovery.get("product"), dict) else {}
        system = discovery.get("system") if isinstance(discovery.get("system"), dict) else {}
        product_source = product.get("source")
        system_source = system.get("source")
        if source_mode == "TECH_DESIGN_ONLY":
            if not system_source:
                fail(errors, "DISCOVERY_SOURCE_MISSING", "system")
            elif product_source and str(product_source) == str(system_source):
                fail(errors, "DISCOVERY_NOT_INDEPENDENT", "product and system share one source")
        elif not product_source or not system_source:
            fail(errors, "DISCOVERY_SOURCE_MISSING", "product/system")
        elif str(product_source) == str(system_source):
            fail(errors, "DISCOVERY_NOT_INDEPENDENT", "product and system share one source")
        if not as_list(discovery.get("merged")):
            fail(errors, "DISCOVERY_MERGED_EMPTY", "mapping.discovery.merged")
    if not isinstance(delta, dict):
        fail(errors, "DELTA_MISSING", "mapping.delta")
    elif str(delta.get("mode") or "").upper() not in {"GREENFIELD", "CHANGE"}:
        fail(errors, "DELTA_BAD_MODE", str(delta.get("mode")))
    if not isinstance(mapping.get("runtime_data_policy"), dict):
        fail(errors, "RUNTIME_POLICY_MISSING", "mapping.runtime_data_policy")
    contracts = root / "CURRENT_SPEC/contracts"
    if not contracts.is_dir() or not any(contracts.iterdir()):
        fail(errors, "PACKAGE_CONTRACTS_MISSING", "CURRENT_SPEC/contracts is empty")

    if errors:
        return None, errors

    coverage = []
    for st in statements:
        row = {
            "source_id": str(st.get("statement_id")),
            "statement": str(st.get("text") or ""),
            "text_sha256": str(st.get("text_sha256") or ""),
            "text_truncated": bool(st.get("text_truncated")),
            "class": (derived_class.get(str(st.get("statement_id")))
                      or str(st.get("class") or "UNCLASSIFIED")),
            "section_id": str(st.get("section_id") or ""),
            "source_locator": str(st.get("source_locator") or ""),
            "start_id": next((str(t.get("start_id")) for t in tasks
                              if str(t.get("task_id")) == str(st.get("task_id") or owner_map.get(str(st.get("statement_id"))) or "")), ""),
            "task_id": str(st.get("task_id") or owner_map.get(str(st.get("statement_id"))) or "UNASSIGNED"),
            "case_ids": [str(c) for c in as_list(st.get("case_ids"))],
        }
        if derived_coverage.get(str(st.get("statement_id"))):
            row["derivation_ids"] = list(dict.fromkeys(
                derived_coverage[str(st.get("statement_id"))]))
        if derived_tasks.get(str(st.get("statement_id"))):
            row["derivation_task_ids"] = list(derived_tasks[str(st.get("statement_id"))])
        if source_mode != "PRD_ONLY":
            row["source_key"] = str(st.get("source_key") or source_id(registry, "PRD", "prd"))
            row["source_kind"] = str(st.get("source_kind") or "PRD")
        coverage.append(row)

    out_tasks = []
    for task in tasks:
        tid = str(task.get("task_id"))
        tx = tx_by_id.get(str(task.get("transaction_id") or "")) or {}
        row = dict(task)
        if behaviors_by_task.get(tid):
            row["behaviors"] = [dict(x) for x in behaviors_by_task[tid]]
            row["derivation_ids"] = [str(x.get("derivation_id")) for x in behaviors_by_task[tid]
                                     if x.get("derivation_id")]
        row.setdefault("title", tx.get("title") or task.get("title") or tid)
        row.setdefault("objective", tx.get("responsibility") or row["title"])
        row.setdefault("status", "PLANNED")
        row.setdefault("observable_outcome", tx.get("readback") or row["objective"])
        if tx:
            row.setdefault("slice_basis", f"One transaction boundary: {tx.get('transaction_id')}; "
                                          f"responsibility: {tx.get('responsibility')}")
        row["business_object"] = str(task.get("business_object") or "")
        row["transaction_boundary"] = tx.get("transaction_id")
        row["observable_readback"] = tx.get("readback")
        row["model_refs"] = ([tx.get("transaction_id")]
                             + [str(x) for x in as_list(tx.get("objects"))]) if tx else []
        row["source_requirements"] = [
            str(st.get("statement_id")) for st in statements
            if str(st.get("task_id")) == tid
            or tid in derived_tasks.get(str(st.get("statement_id")), [])]
        row["acceptance_ids"] = [str(a.get("acceptance_id"))
                                 for a in acceptance_by_task.get(tid, [])
                                 if str(a.get("layer") or "").upper() != "START_INTEGRATION"]
        row["depends_on"] = as_list(task.get("depends_on"))
        row.setdefault("states", as_list(tx.get("states_after")))
        row.setdefault("permissions", as_list(tx.get("permissions")))
        row.setdefault("acceptance_invariants", as_list(tx.get("failure_cases")) + as_list(tx.get("events")))
        out_tasks.append(row)

    def index_digest(path: Path) -> str:
        return ("sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
                if path.is_file() else "")

    source_index_digests = {}
    for source_row in registry.get("sources") or []:
        if not isinstance(source_row, dict):
            continue
        if str(source_row.get("status") or "").upper() != "PRESENT":
            continue
        sid = str(source_row.get("id") or "")
        if not sid:
            continue
        source_index_digests[sid] = index_digest(build_source_index.index_path(root, sid))

    # G-SPEC hashes the materialized file bytes. build_onepack writes the same
    # dict with write_json (ensure_ascii=False, indent=2, trailing newline), so
    # the compiler must bind that exact serialization, not a compact/sorted
    # projection.
    bindings_digest = ("sha256:" + hashlib.sha256(
        (json.dumps(bindings_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    ).hexdigest() if bindings_required else "")

    tdd_policy = str(mapping.get("tdd_case_policy") or "ENFORCE").upper()
    if tdd_policy not in {"OFF", "DERIVED_V1", "ENFORCE", "EXPLICIT"}:
        fail(errors, "TDD_CASE_POLICY_INVALID", tdd_policy)
    # The reviewed semantic owner ledger is the planning receipt the gate asks
    # for. Mapping cannot author `semantic_planning` (it is a control field);
    # derive the receipt from the reviewed ledger instead of leaving every
    # generated package with an unsatisfiable P2.
    semantic_planning = None
    owners_doc = load(root / "EXECUTION/SEMANTIC_OWNERS.json", {})
    if isinstance(owners_doc, dict):
        owners_review = owners_doc.get("review") if isinstance(owners_doc.get("review"), dict) else {}
        owners_verdict = str(owners_review.get("verdict") or "").upper()
        owners_reviewer = str(owners_review.get("reviewer") or "").strip()
        if owners_verdict in {"PASS", "PASS_WITH_LIMITATIONS"} and owners_reviewer:
            semantic_planning = {
                "verdict": owners_verdict,
                "reviewer": owners_reviewer,
                "context": str(owners_review.get("context") or ""),
                "source": "EXECUTION/SEMANTIC_OWNERS.json#review",
            }
    plan = {k: v for k, v in mapping.items() if k in PASSTHROUGH_FIELDS}
    plan.update({
        "schema_version": "1.0",
        "package": package,
        "profile": mapping.get("profile"),
        "package_scope": package_scope,
        "source_mode": source_mode,
        "semantic_planning": semantic_planning,
        "hardening": mapping.get("hardening"),
        "per_must_gates": (mapping.get("per_must_gates")
                           if isinstance(mapping.get("per_must_gates"), bool)
                           else mapping.get("hardening") is True),
        "per_must_gates_source": ("MAPPING" if "per_must_gates" in mapping else "DEFAULT"),
        "runtime_data_policy": mapping.get("runtime_data_policy"),
        "starts": starts,
        "tasks": out_tasks,
        "coverage": coverage,
        "acceptance": acceptance,
        "discovery": discovery,
        "delta": delta,
        "tdd_case_policy": tdd_policy,
        "prd_derivation": ({
            "path": str(mapping.get("derivation_path") or derivation.DEFAULT_PATH),
            "sha256": derivation.digest(root, mapping),
            "status": derivation_doc.get("status"),
            "review": derivation_doc.get("review") or {},
            "obligations": len(derivation_doc.get("obligations") or []),
        } if derivation_doc else None),
        "generated_by": "build_plan.py",
        "compiler": {"scope": "PLAN_BINDING_ONLY",
                     "package_verify_required": True,
                     "generated_by": "build_plan.py",
                     "compiler_version": COMPILER_VERSION,
                     "tdd_default_policy": "ENFORCE",
                     "tdd_default_since": "5.25.6",
                     "source_mode": source_mode,
                     "package_scope": package_scope,
                     "source_digests": source_registry_v6.source_digests(registry),
                     "source_registry_sha256": source_registry_v6.registry_digest(root, registry),
                     "source_index_digests": source_index_digests,
                     "source_bindings_sha256": bindings_digest,
                     "derivation_required": bool(derivation_required),
                     "derivation_sha256": derivation.digest(root, mapping),
                     "model_decision": app_decision,
                     "model_applicability_digest": (
                         "sha256:" + hashlib.sha256(applicability_path.read_bytes()).hexdigest()
                         if applicability_path.is_file() else ""),
                     "model_index_digest": (model_state.get("doc") or {}).get("index_digest") or "",
                     "model_source_digest": (model_state.get("doc") or {}).get("source_digest") or "",
                     "prd_source_sha256": prd_digest,
                     "prd_index_sha256": source_index_digests.get(
                         source_id(registry, "PRD", "prd"), ""),
                     "mapping_digest": "sha256:" + hashlib.sha256(
                         (root / "construction/PLAN_MAPPING.json").read_bytes()).hexdigest()},
    })
    if bindings_required:
        plan["source_bindings"] = bindings_doc
    return plan, []


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.check and args.write:
        print(json.dumps({"result": "FAIL", "error": "CHECK_WRITE_CONFLICT"}, ensure_ascii=False, indent=2))
        return 1
    root = Path(args.root).resolve()
    plan, errors = build(root)
    if errors:
        print(json.dumps({"result": "FAIL", "error": "PLAN_COMPILE_FAILED", "errors": errors[:80],
                          "count": len(errors)}, ensure_ascii=False, indent=2))
        return 1
    text = json.dumps(plan, ensure_ascii=False, indent=2) + "\n"
    out = root / "ONEPACK_PLAN.json"
    if args.check:
        old = load(out)
        same = old == plan
        print(json.dumps({"result": "ALIGNED" if same else "STALE", "tasks": len(plan["tasks"]),
                          "starts": len(plan["starts"])}, ensure_ascii=False, indent=2))
        return 0 if same else 1
    if args.write:
        if out.is_symlink():
            print(json.dumps({"result": "FAIL", "error": "PLAN_OUTPUT_SYMLINK",
                              "path": "ONEPACK_PLAN.json"}, ensure_ascii=False, indent=2))
            return 1
        try:
            atomic_write(out, text)
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"result": "FAIL", "error": "PLAN_WRITE_FAILED",
                              "detail": str(exc)}, ensure_ascii=False, indent=2))
            return 1
    print(json.dumps({"result": "WRITTEN" if args.write else "PREVIEW",
                      "path": "ONEPACK_PLAN.json", "tasks": len(plan["tasks"]),
                      "starts": len(plan["starts"]), "executable": False,
                      "package_verify_required": True}, ensure_ascii=False, indent=2))
    return 0


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        # Minimal valid MODEL copied from the model_check fixture.
        model = root / "MODEL"
        model.mkdir()
        (model / "objects.json").write_text(json.dumps({"schema_version": "1.0", "objects": [
            {"object_id": "order", "title": "Order", "authority": "orders",
             "responsibility": "Own the order lifecycle", "relations": ["payment"],
             "fields": [{"name": "id", "type": "string"}], "states": ["DRAFT", "PAID"],
             "commands": ["order.confirm"], "events": ["order.confirmed"],
             "read_models": ["OrderView"], "consumers": ["payment"],
             "invariants": ["one seller per line"]},
            {"object_id": "payment", "title": "Payment", "authority": "payments",
             "responsibility": "Own captured funds", "relations": ["order"],
             "fields": [{"name": "id", "type": "string"}, {"name": "amount", "type": "integer"}],
             "states": ["AUTHORIZED", "CAPTURED"], "commands": ["payment.capture"],
             "events": ["payment.captured"], "read_models": ["PaymentView"],
             "consumers": ["order"], "invariants": ["captured once"]}]}), encoding="utf-8")
        (model / "transactions.json").write_text(json.dumps({"schema_version": "1.0", "transactions": [
            {"transaction_id": "capture", "title": "Capture payment",
             "responsibility": "Move an order from DRAFT to PAID", "owner_domain": "orders",
             "objects": ["order", "payment"], "command": "order.confirm", "readback": "order.get",
             "idempotency": "required", "states_before": ["DRAFT"], "states_after": ["PAID"],
             "events": ["order.confirmed"], "permissions": ["consumer"],
             "failure_cases": ["duplicate capture", "provider timeout"]}]}), encoding="utf-8")
        for name, payload in (("roles.json", {"roles": [{"role_id": "consumer", "title": "Consumer",
                                                         "scope": "own orders", "can": ["pay"],
                                                         "cannot": ["read others"]}]}),
                              ("journeys.json", {"journeys": [{"journey_id": "checkout_flow", "title": "Checkout",
                                                                "actor": "consumer", "goal": "pay",
                                                                "steps": ["pay"], "objects": ["order"],
                                                                "pages": ["checkout"], "acceptance": ["paid"]}]}),
                              ("pages.json", {"pages": [{"page_id": "checkout", "route": "/checkout",
                                                          "actors": ["consumer"], "objects": ["order"],
                                                          "task_goal": "pay", "entry": "cart",
                                                          "information_priority": ["total"], "primary_action": "pay",
                                                          "secondary_action": "cancel", "readback": "receipt",
                                                          "source_of_truth": "order", "visible_states": ["PAID"],
                                                          "empty_error": "empty", "resume": "retry",
                                                          "responsive": "all", "design_release": "approved",
                                                          "accessibility": "keyboard", "acceptance": ["paid"],
                                                          "surface": "web", "browsers": ["chromium"],
                                                          "viewports": ["desktop"], "start_state": "cart",
                                                          "locators": {"total": "[data-testid=total]"},
                                                          "expected_visible_state": "PAID",
                                                          "axe_scope": "#checkout",
                                                          "keyboard_sequence": ["Tab", "Enter"],
                                                          "touch_target_px": 44,
                                                          "visual_baseline": "baseline.png",
                                                          "component_refs": ["checkout-form"],
                                                          "viewport_px": {"desktop": "1280x800"},
                                                          "state_contract": {
                                                              "applicability": "REQUIRED",
                                                              "states": {s: {
                                                                  "trigger": "self-test trigger",
                                                                  "guard": "self-test guard",
                                                                  "visible_affordance": "self-test affordance",
                                                                  "recovery": "self-test recovery",
                                                                  "case_id": "A-T00-1"} for s in model_check.UX_STATES}},
                                                          "gate": {
                                                              "task_id": "T00", "command": "pnpm test checkout",
                                                              "oracle": "receipt visible",
                                                              "required_artifacts": ["axe_report", "keyboard_trace", "layout_metrics"],
                                                              "actor": "consumer", "viewport": "desktop",
                                                              "axe": True, "keyboard": True, "touch": True}}]}),
                              ("providers.json", {"providers": [{"provider_id": "pay", "capability": "card",
                                                                  "responsibility": "capture once",
                                                                  "consumers": ["order"], "operations": ["charge"],
                                                                  "real_client": True, "credential_source": "env",
                                                                  "fail_closed": True, "implementation_task_id": "T00",
                                                                  "contract_test": "tests/pay.spec.ts",
                                                                  "fallback": "queue"}]}),
                              ("ledger.json", {"accounts": ["cash"], "entry_types": ["capture"],
                                               "reversal": ["refund"], "reconciliation": ["daily"],
                                               "invariants": ["balanced"]}),
                              ("components.json", {"components": [{
                                  "component_id": "checkout-form", "kind": "form",
                                  "states": ["default"], "props": ["total"],
                                  "source_ref": "PRD#1"}]}),
                              ("tokens.json", {"tokens": {"fg": "#000000", "bg": "#ffffff"},
                                               "contrast_pairs": [{
                                                   "foreground": "fg", "background": "bg",
                                                   "usage": "text"}]})):
            (model / name).write_text(json.dumps({"schema_version": "1.0", **payload}), encoding="utf-8")
        applicability = {
            "schema_version": "1.0", "profile": "commerce", "model_decision": "REQUIRED",
            "sections": {name: {"decision": "REQUIRED", "reason": f"{name} is modeled",
                                "source_refs": ["PRD#1"]} for name in model_check.GATED_SECTIONS},
            "review": {"verdict": "PASS", "reviewer": "fixture-reviewer"}}
        (model / "APPLICABILITY.json").write_text(
            json.dumps(applicability, ensure_ascii=False), encoding="utf-8")
        applicability["review"]["content_digest"] = model_index.review_digest(root)
        (model / "APPLICABILITY.json").write_text(
            json.dumps(applicability, ensure_ascii=False), encoding="utf-8")
        import subprocess
        subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("model_index.py")),
                        "--root", str(root), "--write"], check=True, capture_output=True)
        (root / "EXECUTION").mkdir(exist_ok=True)
        (root / "docs/prd").mkdir(parents=True, exist_ok=True)
        base_source = "# P\n\ncapture once\n"
        (root / "docs/prd/PRD.md").write_text(base_source, encoding="utf-8")
        base_index = build_prd_index.build(root, root / "docs/prd/PRD.md")
        base_statements = base_index["statements"]
        base_blocks = base_index["blocks"]
        assert len(base_statements) == 1 and len(base_blocks) == 1, (base_statements, base_blocks)
        base_statements[0].update({"statement_id": "REQ-1", "class": "MUST",
                                   "task_id": "T00", "case_ids": ["A-T00-1"]})
        base_blocks[0].update({"statement_id": "REQ-1", "statement_ids": ["REQ-1"],
                               "class": "MUST", "classes": ["MUST"]})
        for section in base_index["sections"]:
            if section["section_id"] == base_blocks[0]["section_id"]:
                section["statement_ids"] = ["REQ-1"]
        base_index["review"] = {"verdict": "PASS", "reviewer": "fixture"}
        base_index["coverage"] = build_prd_index.coverage(
            base_statements, {s["section_id"] for s in base_index["sections"]}, base_blocks)
        base_index["summary"] = dict(base_index["coverage"])

        review = {"reviewer": "fixture-reviewer",
                  "review_mode": "INDEPENDENT_AGENT",
                  "verdict": "PASS",
                  "content_digest": "sha256:" + "b" * 64}

        def write_source(raw: dict) -> None:
            doc = build_source_index.from_ledger(
                raw, "prd", kind="PRD",
                review_ref="EXECUTION/INTAKE_REVIEWS/R1-prd.json", review=review)
            doc["review"]["content_digest"] = build_source_index.content_digest(doc)
            target = build_source_index.index_path(root, "prd")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

        write_source(base_index)
        (root / "CURRENT_SPEC/contracts").mkdir(parents=True)
        (root / "CURRENT_SPEC/contracts/project_truth.md").write_text("# truth\n", encoding="utf-8")
        (root / "construction").mkdir()
        (root / "construction/PLAN_MAPPING.json").write_text(json.dumps({
            "package": {"name": "fixture", "version": "v0.1"}, "profile": "commerce", "hardening": False,
            "derivation_required": False,  # derivation contract has its own regression probe
            "runtime_data_policy": {"mode": "REAL_ONLY", "runtime_mock": "FORBIDDEN",
                                    "demo_fallback": "FORBIDDEN", "final_commit": "NO_DEMO_RECORDS",
                                    "test_fixtures": "TESTS_ONLY_ISOLATED", "seed_data": "REFERENCE_ONLY",
                                    "external_unconfigured": "FAIL_CLOSED"},
            "starts": [{"start_id": "START_00", "title": "Pay", "task_ids": ["T00"], "depends_on": []}],
            "tasks": [{"task_id": "T00", "start_id": "START_00", "transaction_id": "capture",
                       "business_object": "order", "depends_on": [],
                       "write_paths": ["src/orders/"], "test_paths": ["tests/orders.spec.ts"],
                       "acceptance_ids": ["A-T00-1"],
                       "provider_ids": ["pay"], "page_ids": ["checkout"], "journey_ids": ["checkout_flow"]}],
            "acceptance": [{"acceptance_id": "A-T00-1", "task_id": "T00", "layer": "TASK_FOCUSED",
                            "command": "pnpm test orders", "oracle": "order reads PAID",
                            "required_artifacts": ["junit"]}],
            "discovery": {"product": {"source": "docs/prd/PRD.md"},
                          "system": {"source": "MODEL/COGNITION.json"},
                          "merged": [{"source_id": "REQ-1", "task_id": "T00", "case_ids": ["A-T00-1"]}]},
            "delta": {"mode": "GREENFIELD", "baseline": "ABSENT_GREENFIELD"},
        }), encoding="utf-8")
        (root / "EXECUTION/SEMANTIC_OWNERS.json").write_text(json.dumps({
            "schema_version": "1.0", "entries": [{
                "statement_id": "REQ-1", "task_id": "T00",
                "rationale": "self-test owner", "source_locator": "docs/prd/PRD.md#L1"}]}),
            encoding="utf-8")
        (root / "PLAN_DECISIONS.md").write_text(
            "# Plan decisions\n\n## DEC-001\n\n- Source: PRD L1\n- Decision: one owner.\n",
            encoding="utf-8")
        if not (root / "construction/PRD_DERIVATION.json").is_file():
            (root / "construction/PRD_DERIVATION.json").write_text("{}\n", encoding="utf-8")
        _promotion_rows = []
        for _kind, _rels in {
                "PRD_DERIVATION": ["construction/PRD_DERIVATION.json"],
                "PLAN_MAPPING": ["construction/PLAN_MAPPING.json"],
                "SEMANTIC_OWNERS": ["EXECUTION/SEMANTIC_OWNERS.json"],
                "PLAN_DECISIONS": ["PLAN_DECISIONS.md"],
                "MODEL": sorted(p.relative_to(root).as_posix()
                                for p in (root / "MODEL").glob("*.json")),
        }.items():
            _draft_id = _kind.lower().replace("_", "-")
            _digest = "sha256:" + hashlib.sha256(_kind.encode("utf-8")).hexdigest()
            _review_rel = f"EXECUTION/SEMANTIC_REVIEWS/{_draft_id}.json"
            (root / _review_rel).parent.mkdir(parents=True, exist_ok=True)
            (root / _review_rel).write_text(json.dumps({
                "review_id": _draft_id, "draft_id": _draft_id,
                "reviewer": "self-test-reviewer", "reviewer_context": "self-test-context",
                "review_mode": "INDEPENDENT_AGENT", "verdict": "PASS",
                "content_digest": _digest, "reviewed_at": "2026-01-01T00:00:00Z",
                "findings": []}), encoding="utf-8")
            _promotion_rows.append({
                "draft_id": _draft_id, "draft_kind": _kind,
                "draft_digest": _digest, "review_ref": _review_rel,
                "targets": {rel: "json" for rel in _rels},
                "target_digests": {
                    rel: "sha256:" + hashlib.sha256((root / rel).read_bytes()).hexdigest()
                    for rel in _rels if (root / rel).is_file()}})
        (root / "EXECUTION/SEMANTIC_PROMOTIONS.json").write_text(json.dumps(
            {"schema_version": "1.0", "promotions": _promotion_rows}), encoding="utf-8")
        def _admit() -> None:
            _registry = source_registry_v6.synthesize(root)
            (root / "EXECUTION/SOURCE_REGISTRY.json").write_text(
                json.dumps(_registry), encoding="utf-8")
            _used = [int(p.stem[1:]) for p in (root / "EXECUTION/INTAKE_ROUNDS").glob("R*.json")
                     if p.stem[1:].isdigit()]
            _round = f"R{max(_used or [0]) + 1}"
            try:
                for _source in _registry.get("sources") or []:
                    if isinstance(_source, dict) and _source.get("id"):
                        _review = intake_rounds.build_review(
                            root, _round, str(_source["id"]), reviewer="self-test-intake",
                            review_mode="INDEPENDENT_AGENT", verdict="PASS")
                        intake_rounds.write_review(root, _review)
                intake_rounds.write_round(root, intake_rounds.build_round(root, _round))
            except ValueError:
                # A negative probe deliberately makes a source invalid. Keep an
                # ADMITTED round shell so the plan reaches the intended check.
                _registry["current_round"] = "R1"
                (root / "EXECUTION/SOURCE_REGISTRY.json").write_text(
                    json.dumps(_registry), encoding="utf-8")
                (root / "EXECUTION/INTAKE_ROUNDS").mkdir(parents=True, exist_ok=True)
                (root / "EXECUTION/INTAKE_ROUNDS/R1.json").write_text(json.dumps({
                    "round_id": "R1", "status": "ADMITTED", "sources": [],
                    "source_digests": {}, "index_digests": {}, "review_refs": [],
                    "supersedes": None}), encoding="utf-8")

        _admit()
        plan, errors = build(root)
        assert not errors, errors
        assert plan["tasks"][0]["business_object"] == "order"
        assert plan["tasks"][0]["transaction_boundary"] == "capture"
        assert plan["coverage"][0]["task_id"] == "T00"
        base_map = json.loads((root / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
        base_prd = json.loads(json.dumps(base_index))

        def with_inputs(map_patch=None, prd_patch=None, owners_patch=None):
            mapping = json.loads(json.dumps(base_map))
            prd = json.loads(json.dumps(base_prd))
            if map_patch:
                map_patch(mapping)
            if prd_patch:
                prd_patch(prd)
            if owners_patch:
                owners_path = root / "EXECUTION/SEMANTIC_OWNERS.json"
                owners = json.loads(owners_path.read_text(encoding="utf-8"))
                owners_patch(owners)
                owners_path.write_text(json.dumps(owners), encoding="utf-8")
                prom_path = root / "EXECUTION/SEMANTIC_PROMOTIONS.json"
                prom = json.loads(prom_path.read_text(encoding="utf-8"))
                for row in prom.get("promotions") or []:
                    digests = row.get("target_digests") if isinstance(row, dict) else None
                    if isinstance(digests, dict) and "EXECUTION/SEMANTIC_OWNERS.json" in digests:
                        digests["EXECUTION/SEMANTIC_OWNERS.json"] = (
                            "sha256:" + hashlib.sha256(owners_path.read_bytes()).hexdigest())
                prom_path.write_text(json.dumps(prom), encoding="utf-8")
            (root / "construction/PLAN_MAPPING.json").write_text(json.dumps(mapping), encoding="utf-8")
            write_source(prd)
            _admit()
            return build(root)[1]

        errors = with_inputs(lambda m: m["tasks"][0].update({"transaction_id": "ghost"}))
        assert any("TASK_UNKNOWN_TRANSACTION" in e for e in errors)
        errors = with_inputs(lambda m: m.update({"hardening": "false"}))
        assert any("PLAN_HARDENING_INVALID" in e for e in errors)
        errors = with_inputs(lambda m: m["tasks"][0].update({"model_refs": ["ghost"]}))
        assert any("TASK_MODEL_REFS_MISMATCH" in e for e in errors)
        errors = with_inputs(lambda m: m["starts"].append(
            {"start_id": "START_01", "title": "Other", "task_ids": ["T00"], "depends_on": ["START_00"]}))
        assert any("TASK_MULTI_START" in e for e in errors)
        errors = with_inputs(lambda m: m["tasks"][0].update({"write_paths": ["EXECUTION/out/"]}))
        assert any("TASK_PATH_UNSAFE" in e for e in errors)
        errors = with_inputs(lambda m: m["tasks"][0].update({"write_paths": [{"a": 1}]}))
        assert any("TASK_PATH_INVALID" in e for e in errors)
        errors = with_inputs(lambda m: m["acceptance"][0].update({"command": {"a": 1}}))
        assert any("CASE_FIELD_MISSING" in e for e in errors)
        errors = with_inputs(lambda m: m["acceptance"][0].update({"generated_by": "package_hardening"}))
        assert any("CASE_FIELD_FORBIDDEN" in e for e in errors)
        errors = with_inputs(prd_patch=lambda p: p["statements"][0].update({"class": "FOO"}))
        assert any("PRD_CLASS_INVALID" in e for e in errors)
        errors = with_inputs(prd_patch=lambda p: p["statements"][0].update({"task_id": "UNASSIGNED"}),
                             owners_patch=lambda o: o.update({"entries": []}))
        assert any("PRD_STATEMENT_TASK_INVALID" in e for e in errors)
        errors = with_inputs(prd_patch=lambda p: p["statements"][0].update({"text": ""}))
        assert any("PRD_STATEMENT_TEXT_EMPTY" in e for e in errors)
        errors = with_inputs(prd_patch=lambda p: p["statements"].append(dict(p["statements"][0])))
        assert any("PRD_STATEMENT_DUPLICATE" in e for e in errors)
        errors = with_inputs(lambda m: m["starts"][0].update({"start_id": "PACKAGE"}))
        assert any("START_ID_RESERVED" in e for e in errors)
        errors = with_inputs(lambda m: m.update({"legacy": True}))
        assert any("PLAN_CONTROL_FIELD_FORBIDDEN" in e for e in errors)
        errors = with_inputs(lambda m: m.update({"quality_autofill": True}))
        assert any("PLAN_CONTROL_FIELD_FORBIDDEN" in e for e in errors)
        errors = with_inputs(lambda m: m.update({"semantic_planning": {"verdict": "PASS"}}))
        assert any("PLAN_CONTROL_FIELD_FORBIDDEN" in e for e in errors)
        errors = with_inputs(lambda m: m.update({"mystery": 1}))
        assert any("PLAN_UNKNOWN_FIELD" in e for e in errors)
        errors = with_inputs(lambda m: m.update({"plan_decisions_path": "/tmp/outside.md"}))
        assert any("PLAN_DECISIONS_PATH_INVALID" in e for e in errors)
        errors = with_inputs(prd_patch=lambda p: p["statements"][0].update({"case_ids": []}))
        assert any("PRD_STATEMENT_NO_CASE" in e for e in errors)
        errors = with_inputs(prd_patch=lambda p: p["statements"].append(
            dict(p["statements"][0], statement_id="REQ-2", text="second"))
            or p["statements"].append(dict(p["statements"][0], statement_id="REQ-3")))
        assert any("PRD_CASE_REUSED" in e for e in errors)
        # Schema 1.1 block ledger closure, derived from a real source so the
        # provenance check can re-parse it.
        (root / "docs/prd").mkdir(parents=True, exist_ok=True)
        source_text = "# P\n\ncapture once\n"
        (root / "docs/prd/PRD.md").write_text(source_text, encoding="utf-8")
        digest = "sha256:" + hashlib.sha256(source_text.encode("utf-8")).hexdigest()
        sections11, statements11, blocks11, lines11 = build_prd_index.parse(
            Path("docs/prd/PRD.md"), "docs/prd/PRD.md", source_text)
        assert len(statements11) == 1 and len(blocks11) == 1, (statements11, blocks11)
        statements11[0].update({"statement_id": "REQ-1", "class": "MUST",
                                "task_id": "T00", "case_ids": ["A-T00-1"]})
        blocks11[0].update({"statement_id": "REQ-1", "statement_ids": ["REQ-1"],
                            "class": "MUST", "classes": ["MUST"]})
        for section in sections11:
            if section["section_id"] == blocks11[0]["section_id"]:
                section["statement_ids"] = ["REQ-1"]
        block = dict(blocks11[0])
        ranges11 = [{"start_line": s["start_line"], "end_line": s["end_line"],
                     "section_ids": [s["section_id"]], "digest": s["sha256"]}
                    for s in sections11]
        prd11 = {"schema_version": "1.1", "block_parser": build_prd_index.BLOCK_PARSER,
                 "prd": {"path": "docs/prd/PRD.md", "digest": digest, "lines": lines11},
                 "sections": sections11,
                 "statements": statements11,
                 "blocks": [dict(block)],
                 "processed_ranges": ranges11,
                 "coverage": {"blocks_total": 1, "blocks_statements": 1, "blocks_excluded": 0}}
        errors = with_inputs(prd_patch=lambda p: p.update(prd11))
        assert not errors, errors
        outside_src = Path(tempfile.mkdtemp(prefix="plan-outside-")) / "outside-prd.md"
        outside_src.write_text(source_text, encoding="utf-8")

        def outside_path(p):
            p.update(prd11)
            p["prd"]["path"] = str(outside_src.resolve())
        errors = with_inputs(prd_patch=outside_path)
        assert any("PRD_SOURCE_OUTSIDE" in e for e in errors), errors

        def dup_block(p):
            p.update(prd11)
            p["blocks"].append(dict(block))
        errors = with_inputs(prd_patch=dup_block)
        assert any("PRD_BLOCK_DUPLICATE" in e for e in errors)

        def ghost_block(p):
            p.update(prd11)
            p["blocks"][0] = dict(block, statement_id="REQ-GHOST",
                                  statement_ids=["REQ-GHOST"])
        errors = with_inputs(prd_patch=ghost_block)
        assert any("PRD_BLOCK_STATEMENT_MISSING" in e or "PRD_BLOCK_ACCOUNTING" in e for e in errors)

        def two_blocks(p):
            p.update(prd11)
            extra = dict(block, block_id="BLOCK-EXTRA")
            p["blocks"].append(extra)
            p["coverage"]["blocks_total"] = 2
            p["coverage"]["blocks_statements"] = 2
        errors = with_inputs(prd_patch=two_blocks)
        assert any("PRD_BLOCK_ONE_TO_ONE" in e for e in errors)

        def pruned_block(p):
            p.update(prd11)
            p["blocks"] = []
            p["statements"] = []
            p["coverage"].update({"blocks_total": 0, "blocks_statements": 0})
        errors = with_inputs(prd_patch=pruned_block)
        assert any("PRD_BLOCK_LEDGER_MISSING" in e for e in errors)

        def missing_source_block(p):
            p.update(prd11)
            # Keep a valid-looking statement/coverage, but drop the source block
            # and replace it with a block id that never existed in the source.
            p["blocks"] = [dict(block, block_id="BLOCK-FORGED")]
        errors = with_inputs(prd_patch=missing_source_block)
        assert any("PRD_BLOCK_SOURCE_MISMATCH" in e for e in errors), errors
        # restore a good input for any later assertions
        with_inputs()

        # M1b: the canonical SOURCE_INDEX is the only source ledger. The plan
        # proves every block against the source bytes; there is no old-index
        # fallback path left to remove.
        write_source(base_index)
        plan, errors = build(root)
        assert not errors, errors
        assert plan["coverage"][0]["source_id"] == "REQ-1"
        assert plan["compiler"]["source_index_digests"]["prd"].startswith("sha256:")
    print("BUILD_PLAN SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
