#!/usr/bin/env python3
"""Evidence-based Task gate and START close gate.

This is an execution-layer consistency gate. It verifies that the recorded
candidate, acceptance evidence, TDD record, A/B review receipts, START
integration evidence and stage-review decision agree with each other. It does
not run product tests, prove reviewer identity, or replace a trusted Runner;
the host must still attest the actual process/Git/Provider facts.

Usage:
  python3 -I checks/execution_gate.py task  --root . --task T-S1-001
  python3 -I checks/execution_gate.py start --root . --start S1
  python3 -I checks/execution_gate.py start --root . --start S1 --require-closed
  python3 -I checks/execution_gate.py deployment --root .
  # A START records start_commit_sha/start_commit_tree (Git) and optionally
  # start_commit_candidate (content identity). commit_scope=START means one
  # commit covers all member Tasks; other packages may set
  # start_commit_may_reuse_task_sha only with an explicit, reviewed exception.
  python3 -I checks/execution_gate.py verify --root . --scope current
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import artifact_check  # noqa: E402
KNOWN_ARTIFACT_NAMES = set(artifact_check.ARTIFACT_KINDS)
import host_evidence  # noqa: E402
import quality_rules  # noqa: E402


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def as_list(value):
    return value if isinstance(value, list) else []


def norm(value):
    return "" if value is None else str(value).strip()


def _shared_review_ok(behavior: dict) -> bool:
    review = behavior.get("shared_review") if isinstance(behavior.get("shared_review"), dict) else {}
    return bool(norm(review.get("reviewer")) and norm(review.get("reason")))


def assign_tdd_behaviors(task: dict, records: list[dict]) -> tuple[dict[str, dict], list[str]]:
    """Bind TDD records to reviewed behaviors: one cycle per behavior.

    A record without ``behavior_id`` is accepted only when its case maps to
    exactly one behavior. This keeps single-behavior packages compatible while
    forcing an explicit choice when a gate covers more than one behavior.
    """
    behaviors = [b for b in (task.get("behaviors") or []) if isinstance(b, dict)]
    errors: list[str] = []
    if not behaviors:
        return {}, errors
    by_id: dict[str, dict] = {}
    for behavior in behaviors:
        bid = norm(behavior.get("behavior_id"))
        if not bid or bid in by_id:
            errors.append(f"TDD_BEHAVIOR_DUPLICATE: {bid or '<empty>'}")
            continue
        by_id[bid] = behavior
    by_case: dict[str, list[dict]] = {}
    by_gate: dict[str, str] = {}
    for bid, behavior in by_id.items():
        covers = [norm(x) for x in (behavior.get("covers") or []) if norm(x)]
        if not covers:
            errors.append(f"TDD_BEHAVIOR_NO_CASE: {bid}")
        for aid in covers:
            owner = by_gate.get(aid)
            if owner and owner != bid:
                errors.append(f"TDD_BEHAVIOR_SHARED_GATE: {aid}:{owner},{bid}")
            by_gate[aid] = bid
            by_case.setdefault(aid, []).append(behavior)
    assigned: dict[str, dict] = {}
    for record in records:
        bid = norm(record.get("behavior_id"))
        cid = norm(record.get("case_id") or record.get("gate_id"))
        if not bid:
            candidates = by_case.get(cid) or []
            if len(candidates) == 1:
                bid = norm(candidates[0].get("behavior_id"))
            elif len(candidates) > 1:
                errors.append(
                    f"TDD_BEHAVIOR_AMBIGUOUS: {cid} maps to {len(candidates)} behaviors; "
                    "record --behavior")
                continue
            else:
                continue
        behavior = by_id.get(bid)
        if behavior is None:
            errors.append(f"TDD_BEHAVIOR_UNKNOWN: {bid}")
            continue
        if cid and cid not in [norm(x) for x in (behavior.get("covers") or [])]:
            errors.append(f"TDD_BEHAVIOR_CASE_MISMATCH: {bid}:{cid}")
        if bid in assigned:
            errors.append(f"TDD_BEHAVIOR_RECORD_DUPLICATE: {bid}")
            continue
        assigned[bid] = record
    missing = sorted(set(by_id) - set(assigned))
    if missing:
        errors.append(f"TDD_BEHAVIOR_RECORD_MISSING: {missing[:8]}")
    by_node: dict[str, list[str]] = {}
    for bid, behavior in by_id.items():
        record = assigned.get(bid)
        if record is None:
            continue
        test = behavior.get("test") if isinstance(behavior.get("test"), dict) else {}
        planned = norm(test.get("node"))
        actual = norm(record.get("test_node"))
        if planned and actual and planned != actual:
            errors.append(f"TDD_BEHAVIOR_NODE_MISMATCH: {bid}:{planned}!={actual}")
        node = planned or actual
        if not node:
            errors.append(f"TDD_BEHAVIOR_TEST_NODE_MISSING: {bid}")
        else:
            by_node.setdefault(node, []).append(bid)
        floor = int(behavior.get("min_assertions") or 1)
        count = record.get("assertion_count")
        if count is None:
            errors.append(f"TDD_BEHAVIOR_ASSERTION_COUNT_MISSING: {bid}")
        elif int(count) < floor:
            errors.append(f"TDD_BEHAVIOR_ASSERTION_FLOOR: {bid}:{count}<{floor}")
    for node, bids in by_node.items():
        if len(bids) < 2:
            continue
        if not all(_shared_review_ok(by_id[bid]) for bid in bids):
            errors.append(f"TDD_BEHAVIOR_NODE_SHARED: {node}:{sorted(bids)[:4]}")
    return assigned, errors


A_ROLES = {"PRODUCT", "PRODUCT_UX", "UX", "USER", "BUSINESS", "A", "REVIEW_A"}
B_ROLES = {"ENGINEERING", "ENGINEER", "SECURITY", "QUALITY", "CODE", "B", "REVIEW_B"}
REVIEW_DIGEST_FIELDS = ("role_class", "stage", "reviewer", "reviewer_role", "context_id",
                        "run_id", "candidate_tree", "verdict", "summary", "findings",
                        "evidence_digest", "host_call_ref", "agent_run_id",
                        "principal_id", "session_id", "host_receipt_path",
                        "host_receipt_digest", "invocation_id")
# Fields added after v5.23.2 are digested only when the receipt carries them.
# This keeps persisted v5.23.2 digests valid while binding new rows.
REVIEW_DIGEST_OPTIONAL_FIELDS = ("role", "checklist")


def review_content_digest(row: dict) -> str:
    """Content identity of one review receipt.

    A receipt edited after the fact no longer matches its digest, and the
    review is bound to the candidate and evidence set it actually read.
    """
    payload = {key: row.get(key) for key in REVIEW_DIGEST_FIELDS}
    for key in REVIEW_DIGEST_OPTIONAL_FIELDS:
        if key in row:
            payload[key] = row.get(key)
    return "sha256:" + hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8")).hexdigest()


EXEC_FIELDS = ("status", "candidate_tree", "commit_sha", "commit", "commit_tree",
               "commit_candidate", "evidence_refs", "evidence_id", "run_id", "result",
               "completed_at", "reviewed_at", "review_refs", "done_receipt",
               "status_source", "verified_at", "builder_id", "builder_session_id", "builder")


def records(doc, *keys):
    if isinstance(doc, dict):
        for key in keys:
            value = doc.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
    return []


class Gate:
    def __init__(self, root: Path):
        self.root = root
        self.effective = load(root / "construction/effective-plan.json", {}) or {}
        self.strict_evidence = (isinstance(self.effective, dict)
                                and isinstance(self.effective.get("compiler"), dict)
                                and self.effective.get("legacy") is not True)
        self.package_strict = self.strict_evidence
        tasks_doc = load(root / "EXECUTION/TASKS.json", {}) or {}
        starts_doc = load(root / "EXECUTION/STARTS.json", {}) or {}
        self.tasks = records(tasks_doc, "tasks") or records(self.effective, "tasks")
        self.starts = records(starts_doc, "starts") or records(self.effective, "starts")
        self.task_by = {str(t.get("task_id")): t for t in self.tasks if t.get("task_id")}
        self.start_by = {str(s.get("start_id")): s for s in self.starts if s.get("start_id")}
        # The compiled plan is the source of per-Task requirements; the
        # execution ledger only contributes mutable execution facts.
        plan_tasks = records(self.effective, "tasks")
        plan_by = {str(t.get("task_id")): t for t in plan_tasks if t.get("task_id")}
        if plan_by:
            merged = {}
            for tid, plan_task in plan_by.items():
                row = dict(plan_task)
                ledger = self.task_by.get(tid) or {}
                for key in EXEC_FIELDS:
                    if key in ledger:
                        row[key] = ledger[key]
                merged[tid] = row
            for tid, row in self.task_by.items():
                merged.setdefault(tid, row)
            self.task_by = merged
        self.plan_start_by = {
            str(s.get("start_id")): s for s in records(self.effective, "starts") if s.get("start_id")
        }
        acc = load(root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        self.gates = records(acc, "gates", "acceptance")
        self.gate_by = {str(g.get("gate_id") or g.get("acceptance_id")): g for g in self.gates}
        ev = load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
        self.evidence = records(ev, "records")
        tm = load(root / "EXECUTION/TEST_MATRIX.json", {}) or {}
        self.matrix_by = {str(c.get("case_id")): c for c in (tm.get("cases") or [])
                          if isinstance(c, dict) and c.get("case_id")}
        self.evidence_by = {}
        self.current_evidence_by = {}
        for record in self.evidence:
            if record.get("evidence_id"):
                self.evidence_by[str(record.get("evidence_id"))] = record
                self.current_evidence_by[str(record.get("evidence_id"))] = record
            for old in record.get("history") or []:
                if isinstance(old, dict) and old.get("evidence_id"):
                    self.evidence_by.setdefault(str(old.get("evidence_id")), old)
        rv = load(root / "EXECUTION/REVIEW_RECEIPTS.json", {}) or {}
        self.review_records = records(rv, "tasks", "records")
        st = load(root / "EXECUTION/STAGE_REVIEWS.json", {}) or {}
        self.stage_reviews = records(st, "starts", "records")
        dr = load(root / "EXECUTION/DEPLOYMENT_REVIEWS.json", {}) or {}
        self.deployment_reviews = records(dr, "stages", "records")
        self.deployment = self.effective.get("deployment_contract") if isinstance(self.effective.get("deployment_contract"), dict) else {}
        cov = load(root / "EXECUTION/COVERAGE.json", {}) or {}
        self.coverage = records(cov, "requirements")

    def evidence_for(self, gate: dict):
        eid = norm(gate.get("evidence_id"))
        if eid and eid in self.current_evidence_by:
            return self.current_evidence_by[eid]
        gid = norm(gate.get("gate_id") or gate.get("acceptance_id"))
        current = [e for e in self.evidence
                   if gid and gid in {norm(e.get("case_id")), norm(e.get("gate_id"))}]
        if current:
            # A rerun replaces the current record for (task, case, kind). The
            # current record is the truth, even when an older PASS is in history.
            return current[-1]
        if eid and eid in self.evidence_by:
            return self.evidence_by[eid]
        return None

    @staticmethod
    def _artifact_context(ev: dict, gate: dict | None, case_id: str) -> dict:
        """Bind a native scan to this run, case, page state and rule scope."""
        gate = gate or {}
        tags = gate.get("axe_tags")
        if not tags and isinstance(gate.get("axe_scope"), dict):
            tags = gate["axe_scope"].get("tags")
        return {
            "command": gate.get("command") or ev.get("command") or "",
            "started_at": ev.get("started_at"),
            "finished_at": ev.get("finished_at"),
            "candidate_tree": ev.get("candidate_tree") or ev.get("source_tree"),
            "case_id": case_id,
            "page_id": gate.get("page_id"),
            "actor": gate.get("page_actor") or gate.get("actor"),
            "surface": gate.get("surface") or gate.get("platform"),
            "browsers": gate.get("browsers") or [],
            "url": gate.get("axe_url") or gate.get("page_url") or gate.get("route"),
            "state": gate.get("axe_state"),
            "state_selector": gate.get("axe_state_selector"),
            "state_probe": gate.get("axe_state_probe"),
            "db_assertions": gate.get("db_assertions") or [],
            "viewport": gate.get("viewport"),
            "viewport_px": gate.get("viewport_px"),
            "tags": tags or [],
            "engine": gate.get("axe_engine"),
            "engine_version": gate.get("axe_engine_version"),
            "engine_sha256": gate.get("axe_engine_sha256"),
            "equivalent_scope": gate.get("axe_equivalent_scope"),
            "adapter": gate.get("axe_adapter"),
            "focus_return": gate.get("keyboard_return") or gate.get("focus_return"),
        }

    def _evidence(self, ev: dict, task_id: str, candidate: str, label: str,
                  errors: list[str], gate: dict | None = None):
        rid = norm(ev.get("evidence_id")) or label
        if self.strict_evidence:
            if norm(ev.get("evidence_level")).upper() != "HOST_VERIFIED":
                errors.append(f"{label}: evidence {rid} is not HOST_VERIFIED")
            for key in ("invocation_id", "command_sha256", "stdout_sha256",
                        "stderr_sha256", "started_at", "finished_at", "cwd"):
                if not ev.get(key):
                    errors.append(f"{label}: evidence {rid} missing host field {key}")
            if gate and norm(gate.get("command")):
                if norm(ev.get("command")) != norm(gate.get("command")):
                    errors.append(f"{label}: evidence {rid} command does not match acceptance")
            artifacts = ev.get("artifacts")
            if not isinstance(artifacts, list) or not artifacts:
                errors.append(f"{label}: evidence {rid} has no artifacts")
            elif not any(isinstance(x, dict) for x in artifacts):
                errors.append(f"{label}: evidence {rid} artifacts are names, not host path rows")
            if isinstance(artifacts, list) and any(isinstance(x, dict) for x in artifacts):
                for row in artifacts:
                    if not isinstance(row, dict):
                        errors.append(f"{label}: evidence {rid} artifact entry is not an object")
                        continue
                    artifact = str(row.get("path") or "")
                    path = (self.root / artifact).resolve()
                    try:
                        path.relative_to(self.root.resolve())
                    except ValueError:
                        errors.append(f"{label}: evidence {rid} artifact path escapes the package: {artifact}")
                        continue
                    if not path.is_file():
                        errors.append(f"{label}: evidence {rid} artifact file is missing: {artifact}")
                        continue
                    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
                    declared = str(row.get("sha256") or "")
                    if not declared:
                        if self.strict_evidence:
                            errors.append(f"{label}: evidence {rid} artifact row has no sha256: {artifact}")
                    elif declared != digest:
                        errors.append(f"{label}: evidence {rid} artifact hash mismatch: {artifact}")
                    if self.strict_evidence:
                        if row.get("exists") is not True:
                            errors.append(f"{label}: evidence {rid} artifact row is not marked exists=true: {artifact}")
                        try:
                            declared_bytes = int(row.get("bytes"))
                        except (TypeError, ValueError):
                            declared_bytes = None
                        if declared_bytes is None:
                            errors.append(f"{label}: evidence {rid} artifact row has no byte size: {artifact}")
                        elif declared_bytes != path.stat().st_size:
                            errors.append(f"{label}: evidence {rid} artifact size mismatch: {artifact}")
                        strict_artifacts = norm(
                            (self.task_by.get(task_id) or {}).get("tdd_case_policy")).upper() \
                            not in {"", "OFF"}
                        if self.package_strict or strict_artifacts:
                            if self.package_strict:
                                if "preexisting" not in row or "changed_by_run" not in row:
                                    errors.append(f"{label}: evidence {rid} artifact row lacks run provenance: {artifact}")
                                elif row.get("preexisting") is True and row.get("changed_by_run") is not True:
                                    errors.append(f"{label}: evidence {rid} artifact existed before the run and was not produced by it: {artifact}")
                            gate_expected = (gate or {}).get("expected")
                            for problem in artifact_check.validate_artifact(
                                    self.root, artifact, norm((gate or {}).get("command")),
                                    strict=strict_artifacts,
                                    expected=gate_expected,
                                    context=self._artifact_context(
                                        ev, gate, norm(ev.get("case_id") or ev.get("gate_id")))):
                                errors.append(f"{label}: evidence {rid} {problem}")
        case_id = norm(ev.get("case_id") or ev.get("gate_id"))
        matrix_case = self.matrix_by.get(case_id) if case_id else {}
        matrix_node = str(((matrix_case or {}).get("test") or {}).get("node") or "")
        policy = norm((self.task_by.get(task_id) or {}).get("tdd_case_policy")).upper()
        if matrix_node and policy in {"ENFORCE", "EXPLICIT"}:
            if norm(ev.get("test_node")) != matrix_node:
                errors.append(f"{label}: evidence {rid} is not bound to TDD node {matrix_node}")
            if norm(ev.get("test_file")) != matrix_node.split("::")[0]:
                errors.append(f"{label}: evidence {rid} is not bound to TDD test file")
        if norm(ev.get("task_id")) != task_id:
            errors.append(f"{label}: evidence {rid} task_id={ev.get('task_id')!r} != {task_id}")
        if norm(ev.get("result")).upper() != "PASS":
            errors.append(f"{label}: evidence {rid} result={ev.get('result')!r}")
        for key in ("run_id", "command", "artifacts"):
            if not ev.get(key):
                errors.append(f"{label}: evidence {rid} missing {key}")
        artifacts = ev.get("artifacts")
        names = (artifacts if isinstance(artifacts, list)
                 else list(artifacts.keys()) if isinstance(artifacts, dict) else [])
        for artifact in names:
            if not isinstance(artifact, str) or ("/" not in artifact and "." not in artifact):
                continue
            path = (self.root / artifact).resolve()
            try:
                path.relative_to(self.root.resolve())
            except ValueError:
                errors.append(f"{label}: evidence {rid} artifact path escapes the package: {artifact}")
                continue
            if not path.is_file():
                errors.append(f"{label}: evidence {rid} artifact file is missing: {artifact}")
        if norm(ev.get("exit_code")) not in {"0"}:
            errors.append(f"{label}: evidence {rid} exit_code={ev.get('exit_code')!r}")
        ev_candidate = norm(ev.get("candidate_tree") or ev.get("source_tree"))
        if not ev_candidate:
            errors.append(f"{label}: evidence {rid} missing candidate_tree/source_tree")
        elif candidate and ev_candidate != candidate:
            errors.append(f"{label}: evidence {rid} candidate {ev_candidate} != task {candidate}")
        if str(ev.get("oracle_type") or "").upper() == "BUSINESS_ORACLE":
            for key in ("object_id", "postcondition", "readback"):
                if not ev.get(key):
                    errors.append(f"{label}: business oracle {rid} missing {key}")

    def _tdd(self, task_id: str, candidate: str, task_evidence: list[dict], errors: list[str]):
        records = [ev for ev in task_evidence
                   if str(ev.get("kind") or "").upper() == "TDD"
                   or ev.get("red") or ev.get("green") or ev.get("equivalent_check")]
        if not records:
            errors.append(f"{task_id}: no TDD/equivalent evidence record")
            return
        for tdd in records:
            self._tdd_record(task_id, candidate, tdd, errors)
        task = self.task_by.get(task_id) or {}
        policy = norm(task.get("tdd_case_policy")).upper()
        # DERIVED_V1 is the compiler's shadow mode; per-case enforcement starts
        # at ENFORCE/EXPLICIT so existing packages keep the old gate until pilot.
        per_case = policy in {"ENFORCE", "EXPLICIT"}
        required = ([str(x) for x in (task.get("tdd_cases") or []) if str(x)]
                    if per_case else [])
        if per_case and not required:
            errors.append(f"{task_id}: TDD_CASES_MISSING: per-case policy requires tdd_cases")
        if required:
            seen = {norm(ev.get("case_id") or ev.get("gate_id")) for ev in records}
            missing = [case for case in required if case not in seen]
            if missing:
                errors.append(f"{task_id}: TDD evidence missing per-case records {missing[:8]}")
        if per_case:
            by_case: dict[str, dict] = {}
            for tdd in records:
                cid = norm(tdd.get("case_id") or tdd.get("gate_id"))
                if not cid:
                    errors.append(f"{task_id}: TDD_CASE_ID_MISSING")
                    continue
                if cid not in required:
                    errors.append(f"{task_id}: TDD_CASE_UNKNOWN: {cid}")
                    continue
                if cid in by_case:
                    errors.append(f"{task_id}: TDD_CASE_DUPLICATE: {cid}")
                    continue
                by_case[cid] = tdd
            matrix = {str(c.get("case_id")): c for c in (task.get("test_matrix") or [])
                      if isinstance(c, dict)}
            if not matrix:
                errors.append(f"{task_id}: TDD_MATRIX_MISSING")
            covers = set()
            for cid, case in matrix.items():
                if cid not in required:
                    errors.append(f"{task_id}: TDD_MATRIX_UNKNOWN_CASE: {cid}")
                covers |= {str(x) for x in (case.get("covers") or []) if str(x)}
            for cid in required:
                row = matrix.get(cid)
                if not row:
                    errors.append(f"{task_id}: TDD_CASE_ROW_MISSING: {cid}")
                elif cid not in {str(x) for x in (row.get("covers") or []) if str(x)}:
                    errors.append(f"{task_id}: TDD_CASE_SELF_COVER_MISSING: {cid}")
            expected = set()
            for aid in (task.get("acceptance_ids") or []):
                aid = str(aid)
                gate = self.gate_by.get(aid) or {}
                layer = norm(gate.get("layer")).upper()
                due = norm(gate.get("first_run_due")).upper()
                if layer in {"START_INTEGRATION", "RELEASE", "PRODUCTION_SMOKE"} or due == "RELEASE":
                    continue
                expected.add(aid)
            if expected - covers:
                errors.append(f"{task_id}: TDD_CASE_COVERAGE_GAP: {sorted(expected - covers)[:8]}")
            if covers - expected:
                errors.append(f"{task_id}: TDD_CASE_COVERS_UNKNOWN: {sorted(covers - expected)[:8]}")
            for cid in required:
                tdd = by_case.get(cid)
                if tdd is None:
                    continue
                self._tdd_case_record(task_id, cid, matrix.get(cid) or {}, tdd, errors)
            node_cases: dict[str, list[str]] = {}
            for cid in required:
                tdd = by_case.get(cid) or {}
                row = matrix.get(cid) or {}
                test = row.get("test") if isinstance(row.get("test"), dict) else {}
                node = norm(tdd.get("test_node") or test.get("node"))
                if node:
                    node_cases.setdefault(node, []).append(cid)
            def shared_approved(cid: str) -> bool:
                row = matrix.get(cid) or {}
                review = row.get("shared_review") if isinstance(row.get("shared_review"), dict) else {}
                return (row.get("shared") is True
                        and bool(str(review.get("reviewer") or "").strip())
                        and bool(str(review.get("reason") or "").strip()))
            for node, case_ids in node_cases.items():
                if len(case_ids) > 1 and not all(shared_approved(cid) for cid in case_ids):
                    errors.append(
                        f"{task_id}: TDD_NODE_SHARED: {node} reused by {sorted(case_ids)[:4]}")
            if any(ev.get("equivalent_check") for ev in records):
                errors.append(f"{task_id}: TDD_EQUIVALENT_FORBIDDEN: per-case policy")
            _assigned, behavior_errors = assign_tdd_behaviors(task, records)
            errors.extend(behavior_errors)
        if self.package_strict and any(ev.get("equivalent_check") for ev in records):
            declared = norm(task.get("TDD_or_equivalent_check")).upper()
            behavioral = (("RED" in declared and "GREEN" in declared)
                          or (per_case and bool(task.get("tdd_cases"))))
            if behavioral:
                errors.append(
                    f"{task_id}: equivalent_check is not allowed for a Task planned as RED/GREEN behavior")

    def _tdd_record(self, task_id: str, candidate: str, tdd: dict, errors: list[str]):
        if tdd.get("equivalent_check"):
            if not tdd.get("equivalent_reason"):
                errors.append(f"{task_id}: equivalent_check without reason")
            review = tdd.get("equivalent_review") if isinstance(tdd.get("equivalent_review"), dict) else {}
            if not norm(review.get("reviewer")):
                errors.append(f"{task_id}: equivalent_check without an independent reviewer")
            if not norm(review.get("host_call_ref")) and not norm(review.get("context_id")):
                errors.append(f"{task_id}: equivalent review has no host/context binding")
            declared = norm(review.get("candidate_digest"))
            if not declared:
                errors.append(f"{task_id}: equivalent review is not bound to the candidate")
            elif candidate and declared != candidate:
                errors.append(f"{task_id}: equivalent review candidate != task candidate")
            builder = norm(self.task_by.get(task_id, {}).get("builder_id")
                           or self.task_by.get(task_id, {}).get("builder_session_id")
                           or self.task_by.get(task_id, {}).get("builder"))
            if builder and norm(review.get("reviewer")) == builder:
                errors.append(f"{task_id}: equivalent check is self-reviewed")
            return
        baseline = tdd.get("baseline") if isinstance(tdd.get("baseline"), dict) else {}
        if baseline and not tdd.get("red"):
            if self.strict_evidence:
                for key in ("invocation_id", "command_sha256", "stdout_sha256",
                            "stderr_sha256", "started_at", "finished_at", "cwd",
                            "candidate_tree", "evidence_id", "test_code_sha256"):
                    if not baseline.get(key):
                        errors.append(f"{task_id}: BASELINE missing host field {key}")
                if norm(baseline.get("evidence_level")).upper() != "HOST_VERIFIED":
                    errors.append(f"{task_id}: BASELINE is not HOST_VERIFIED")
            if not norm(baseline.get("test_code_sha256")):
                errors.append(f"{task_id}: BASELINE missing test_code_sha256")
            if not norm(baseline.get("baseline_reason")):
                errors.append(f"{task_id}: BASELINE missing reason")
            if norm(baseline.get("exit_code")) != "0":
                errors.append(f"{task_id}: BASELINE did not pass")
            if candidate and norm(baseline.get("candidate_tree")) != candidate:
                errors.append(f"{task_id}: BASELINE candidate != task candidate")
            if norm(baseline.get("command")) != norm(tdd.get("command")):
                errors.append(f"{task_id}: BASELINE command != TDD record command")
            return
        red = tdd.get("red") if isinstance(tdd.get("red"), dict) else {}
        green = tdd.get("green") if isinstance(tdd.get("green"), dict) else {}
        refactor = tdd.get("refactor") if isinstance(tdd.get("refactor"), dict) else {}
        if self.strict_evidence:
            host_fields = ("invocation_id", "command_sha256", "stdout_sha256",
                           "stderr_sha256", "started_at", "finished_at", "cwd",
                           "candidate_tree", "evidence_id")
            for label, run in (("RED", red), ("GREEN", green), ("REFACTOR", refactor)):
                if not run:
                    continue
                if norm(run.get("evidence_level")).upper() != "HOST_VERIFIED":
                    errors.append(f"{task_id}: TDD {label} is not HOST_VERIFIED")
                for key in host_fields:
                    if not run.get(key):
                        errors.append(f"{task_id}: TDD {label} missing host field {key}")
                if not run.get("test_code_sha256"):
                    errors.append(f"{task_id}: TDD {label} missing test_code_sha256")
                if norm(run.get("command")) != norm(tdd.get("command")):
                    errors.append(f"{task_id}: TDD {label} command != TDD record command")
            if red.get("test_code_sha256") and green.get("test_code_sha256") \
                    and red.get("test_code_sha256") != green.get("test_code_sha256"):
                errors.append(f"{task_id}: TDD RED/GREEN test bytes differ")
        for label, run in (("RED", red), ("GREEN", green)):
            for key in ("run_id", "command", "assertion", "candidate_tree", "test_data"):
                if not run.get(key):
                    errors.append(f"{task_id}: TDD {label} missing {key}")
            if label == "RED":
                if candidate and norm(run.get("candidate_tree")) == candidate:
                    errors.append(f"{task_id}: TDD RED candidate equals final candidate (RED must be pre-implementation)")
            elif candidate and norm(run.get("candidate_tree")) != candidate:
                prior = norm(refactor.get("green_candidate"))
                if not (label == "GREEN" and prior
                        and norm(run.get("candidate_tree")) == prior):
                    errors.append(f"{task_id}: TDD GREEN candidate != task candidate")
        for label, run in (("RED", red), ("GREEN", green), ("REFACTOR", refactor)):
            if run.get("test_code_sha256") and red.get("test_code_sha256") and run.get("test_code_sha256") != red.get("test_code_sha256"):
                errors.append(f"{task_id}: TDD {label} test_code_sha256 != RED")
        if not red.get("failure_type") or not red.get("failure_message"):
            errors.append(f"{task_id}: TDD RED missing failure_type/failure_message")
        elif str(red.get("failure_type")).upper() not in {"ASSERTION", "EXPECTED_FAILURE", "NOT_IMPLEMENTED"}:
            errors.append(f"{task_id}: TDD RED failure_type={red.get('failure_type')!r} is not behavioral")
        if norm(red.get("exit_code")) in {"", "0"}:
            errors.append(f"{task_id}: TDD RED did not fail")
        if norm(green.get("exit_code")) != "0":
            errors.append(f"{task_id}: TDD GREEN did not pass")
        if red.get("run_id") and red.get("run_id") == green.get("run_id"):
            errors.append(f"{task_id}: TDD RED/GREEN share run_id")
        if refactor:
            for key in ("run_id", "command", "assertion", "candidate_tree", "test_data"):
                if not refactor.get(key):
                    errors.append(f"{task_id}: TDD REFACTOR missing {key}")
            if norm(refactor.get("exit_code")) != "0":
                errors.append(f"{task_id}: TDD REFACTOR did not keep tests green")
            if candidate and refactor.get("candidate_tree") and norm(refactor.get("candidate_tree")) != candidate:
                errors.append(f"{task_id}: TDD REFACTOR candidate != task candidate")
        elif not tdd.get("refactor_reason"):
            errors.append(f"{task_id}: TDD missing REFACTOR or refactor_reason")

    def _tdd_case_record(self, task_id: str, case_id: str, case: dict, tdd: dict,
                         errors: list[str]):
        node = norm(tdd.get("test_node"))
        test_file = norm(tdd.get("test_file"))
        if not node or "::" not in node:
            errors.append(f"{task_id}/{case_id}: TDD_TEST_NODE_MISSING")
        if not test_file:
            errors.append(f"{task_id}/{case_id}: TDD_TEST_FILE_MISSING")
        elif node and node.split("::")[0].replace("\\", "/") != test_file.replace("\\", "/"):
            errors.append(f"{task_id}/{case_id}: TDD_TEST_FILE_MISMATCH")
        case_file = norm((case.get("test") or {}).get("file"))
        if case_file and test_file and case_file.replace("\\", "/") != test_file.replace("\\", "/"):
            errors.append(f"{task_id}/{case_id}: TDD_CASE_FILE_MISMATCH")
        if node and node not in norm(tdd.get("command")) and not tdd.get("suite"):
            errors.append(f"{task_id}/{case_id}: TDD_SELECTOR_NOT_EXACT")
        if tdd.get("suite") and test_file and test_file not in norm(tdd.get("command")):
            errors.append(f"{task_id}/{case_id}: TDD_SUITE_FILE_NOT_IN_COMMAND")
        eid = norm(tdd.get("evidence_id"))
        if not eid:
            errors.append(f"{task_id}/{case_id}: TDD_EVIDENCE_ID_MISSING")
        else:
            indexed = self.evidence_by.get(eid)
            if not indexed:
                errors.append(f"{task_id}/{case_id}: TDD_RECORD_UNINDEXED: {eid}")
            else:
                if sum(1 for e in self.evidence if norm(e.get("evidence_id")) == eid) > 1:
                    errors.append(f"{task_id}/{case_id}: TDD_INDEX_DUPLICATE: {eid}")
                for key in ("invocation_id", "command_sha256"):
                    if not indexed.get(key):
                        errors.append(f"{task_id}/{case_id}: TDD_INDEX_{key.upper()}_MISSING")
                if norm(indexed.get("task_id")) != task_id:
                    errors.append(f"{task_id}/{case_id}: TDD_INDEX_TASK_MISMATCH")
                if norm(indexed.get("case_id") or indexed.get("gate_id")) != case_id:
                    errors.append(f"{task_id}/{case_id}: TDD_INDEX_CASE_MISMATCH")
                for key in ("invocation_id", "command_sha256"):
                    if tdd.get(key) and indexed.get(key) and norm(tdd.get(key)) != norm(indexed.get(key)):
                        errors.append(f"{task_id}/{case_id}: TDD_INDEX_{key.upper()}_MISMATCH")
        red = tdd.get("red") if isinstance(tdd.get("red"), dict) else {}
        green = tdd.get("green") if isinstance(tdd.get("green"), dict) else {}
        command = str(tdd.get("command") or "")
        command_sha = norm(tdd.get("command_sha256"))
        if command and command_sha:
            expected = "sha256:" + hashlib.sha256(command.encode("utf-8")).hexdigest()
            if command_sha != expected:
                errors.append(f"{task_id}/{case_id}: TDD_COMMAND_SHA_MISMATCH")
        elif command_sha and not command:
            errors.append(f"{task_id}/{case_id}: TDD_COMMAND_MISSING")
        assertion = str(tdd.get("assertion") or "").strip()
        recorded_count = tdd.get("assertion_count")
        floor = int(case.get("min_assertions") or 1) if isinstance(case, dict) else 1
        if recorded_count is None:
            errors.append(f"{task_id}/{case_id}: TDD_ASSERTION_COUNT_MISSING")
        elif int(recorded_count) < floor:
            errors.append(f"{task_id}/{case_id}: TDD_ASSERTION_FLOOR: {recorded_count} < {floor}")
        if not assertion:
            errors.append(f"{task_id}/{case_id}: TDD_RED_ASSERTION_MISSING")
        elif assertion == str(red.get("failure_message") or "").strip():
            errors.append(f"{task_id}/{case_id}: TDD_RED_ASSERTION_MISSING: identical to failure message")
        for label, run, want in (("RED", red, "failed"), ("GREEN", green, "passed")):
            junit = run.get("junit") if isinstance(run.get("junit"), dict) else {}
            if not junit:
                errors.append(f"{task_id}/{case_id}: TDD {label} JUNIT_MISSING")
                continue
            if norm(junit.get("status")) != want:
                errors.append(f"{task_id}/{case_id}: TDD {label} JUNIT_STATUS={junit.get('status')!r}")
            if node and norm(junit.get("test_node")) and norm(junit.get("test_node")) != node:
                errors.append(f"{task_id}/{case_id}: TDD {label} JUNIT_NODE_MISMATCH")
            if not junit.get("sha256"):
                errors.append(f"{task_id}/{case_id}: TDD {label} JUNIT_SHA_MISSING")
            rel = norm(junit.get("path"))
            parsed = None
            if not rel:
                errors.append(f"{task_id}/{case_id}: TDD {label} JUNIT_PATH_MISSING")
            else:
                if tdd.get("suite"):
                    expected_suite = (f"evidence/{task_id}/tdd/"
                                      f"suite-{label.lower()}-junit.xml")
                    if rel.replace("\\", "/") != expected_suite:
                        errors.append(f"{task_id}/{case_id}: TDD_SUITE_JUNIT_PATH")
                path = (self.root / rel).resolve()
                try:
                    path.relative_to(self.root.resolve())
                except ValueError:
                    errors.append(f"{task_id}/{case_id}: TDD {label} JUNIT_PATH_ESCAPE")
                else:
                    if not path.is_file():
                        errors.append(f"{task_id}/{case_id}: TDD {label} JUNIT_FILE_MISSING")
                    elif junit.get("sha256") and \
                            "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() != str(junit.get("sha256")):
                        errors.append(f"{task_id}/{case_id}: TDD {label} JUNIT_SHA_MISMATCH")
                    else:
                        try:
                            rows = host_evidence.junit_results(path)
                        except Exception as exc:  # malformed XML is a finding, not a crash
                            errors.append(f"{task_id}/{case_id}: TDD {label} JUNIT_PARSE_ERROR: "
                                          f"{type(exc).__name__}")
                            rows = []
                        parsed = next((r for r in rows
                                       if node and host_evidence.node_matches(node, r)), None)
            # The XML is authoritative. A record that relabels a skipped or
            # missing testcase as passed must fail even when its sha matches.
            if node and rel and parsed is None and (self.root / rel).resolve().is_file():
                errors.append(f"{task_id}/{case_id}: TDD {label} JUNIT_NODE_NOT_IN_FILE")
            if parsed is not None:
                parsed_status = norm(parsed.get("status"))
                if parsed_status != want:
                    errors.append(
                        f"{task_id}/{case_id}: TDD {label} JUNIT_FILE_STATUS={parsed_status!r}")
                if label == "GREEN" and parsed.get("skipped"):
                    errors.append(f"{task_id}/{case_id}: TDD GREEN JUNIT_SKIPPED")
                if label == "RED":
                    if norm(parsed.get("failure_type")) not in {"ASSERTION", "EXPECTED_FAILURE"}:
                        errors.append(f"{task_id}/{case_id}: TDD RED JUNIT_FILE_NOT_BEHAVIORAL")
            elif label == "RED" and norm(junit.get("failure_type")) not in {"ASSERTION", "EXPECTED_FAILURE"}:
                errors.append(f"{task_id}/{case_id}: TDD RED JUNIT_NOT_BEHAVIORAL")
            elif label == "GREEN" and junit.get("skipped"):
                errors.append(f"{task_id}/{case_id}: TDD GREEN JUNIT_SKIPPED")
        if red.get("test_code_sha256") and green.get("test_code_sha256") \
                and red.get("test_code_sha256") != green.get("test_code_sha256"):
            errors.append(f"{task_id}/{case_id}: TDD TEST_CODE_CHANGED")
        green_junit = green.get("junit") if isinstance(green.get("junit"), dict) else {}
        if tdd.get("junit_sha256") and green_junit.get("sha256") \
                and norm(tdd.get("junit_sha256")) != norm(green_junit.get("sha256")):
            errors.append(f"{task_id}/{case_id}: TDD_JUNIT_SHA_CHANGED")
        if case and case.get("test"):
            expected_node = norm((case.get("test") or {}).get("node"))
            if expected_node and node and expected_node != node:
                errors.append(f"{task_id}/{case_id}: TDD_CASE_NODE_MISMATCH")

    def _task_evidence_digest(self, task_id: str) -> str:
        integration_ids = {norm(s.get("integration_acceptance_id"))
                           for s in self.plan_start_by.values()
                           if norm(s.get("integration_acceptance_id"))}
        task = self.task_by.get(task_id) or {}
        task_gate_ids = {norm(x) for x in (task.get("acceptance_ids") or [])}
        gate_evidence = {norm(g.get("evidence_id")) for gid, g in self.gate_by.items()
                         if gid in task_gate_ids and norm(g.get("evidence_id"))}
        rows = [e for e in self.evidence
                if norm(e.get("task_id")) == task_id
                and (norm(e.get("case_id") or e.get("gate_id")) not in integration_ids
                     or norm(e.get("evidence_id")) in gate_evidence)]
        rows.sort(key=lambda e: norm(e.get("evidence_id")))
        return "sha256:" + hashlib.sha256(
            json.dumps(rows, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")).encode("utf-8")).hexdigest()

    def _host_review_problem(self, task_id: str, review: dict) -> str | None:
        task = self.task_by.get(task_id) or {}
        required = str(task.get("review_mode") or "").upper() == "HOST_CALL_REQUIRED"
        rel = norm(review.get("host_receipt_path"))
        if not rel:
            return "HOST_REVIEW_RECEIPT_MISSING" if required else None
        path = (self.root / rel).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError:
            return "HOST_REVIEW_RECEIPT_PATH_ESCAPE"
        if not path.is_file():
            return "HOST_REVIEW_RECEIPT_MISSING"
        if review.get("host_receipt_sha256") and \
                "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() != str(review.get("host_receipt_sha256")):
            return "HOST_REVIEW_RECEIPT_TAMPERED"
        doc = load(path, None)
        if not isinstance(doc, dict) or str(doc.get("kind")) != "HOST_REVIEW_CALL":
            return "HOST_REVIEW_RECEIPT_INVALID"
        declared = str(doc.get("receipt_digest") or "")
        actual = "sha256:" + hashlib.sha256(
            json.dumps({k: v for k, v in doc.items() if k != "receipt_digest"},
                       ensure_ascii=False, sort_keys=True, separators=(",", ":")
                       ).encode("utf-8")).hexdigest()
        if not declared or declared != actual:
            return "HOST_REVIEW_RECEIPT_TAMPERED"
        if declared != str(review.get("host_receipt_digest") or ""):
            return "HOST_REVIEW_RECEIPT_MISMATCH"
        role = norm(review.get("role_class") or review.get("stage"))
        if str(doc.get("task_id")) != task_id:
            return "HOST_REVIEW_RECEIPT_MISMATCH: task"
        if str(doc.get("role")) != role:
            return "HOST_REVIEW_RECEIPT_MISMATCH: role"
        if norm(doc.get("reviewer")) != norm(review.get("reviewer")):
            return "HOST_REVIEW_RECEIPT_MISMATCH: reviewer"
        if norm(doc.get("verdict")).upper() != norm(review.get("verdict")).upper():
            return "HOST_REVIEW_RECEIPT_MISMATCH: verdict"
        return None

    def _closure_ref_resolves(self, ref: str) -> bool:
        value = norm(ref)
        if not value:
            return False
        if re.fullmatch(r"git:[0-9a-f]{7,64}", value):
            return True
        if value.startswith("evidence:"):
            value = value.split(":", 1)[1]
        if "/" in value and (self.root / value).is_file():
            return True
        if any(str(r.get("evidence_id")) == value for r in self.evidence):
            return True
        if any(str(r.get("run_id")) == value
               for r in self.review_records if isinstance(r, dict)):
            return True
        return False

    def _reviews(self, task_id: str, candidate: str, errors: list[str]):
        rec = next((r for r in self.review_records if norm(r.get("task_id")) == task_id), None)
        if not rec:
            errors.append(f"{task_id}: no REVIEW_RECEIPTS record")
            return
        if norm(rec.get("candidate_tree")) != candidate:
            errors.append(f"{task_id}: review record candidate != task candidate")
        reviews = [r for r in (rec.get("reviews") or rec.get("receipts") or []) if isinstance(r, dict)]
        if not reviews:
            errors.append(f"{task_id}: no review receipts")
            return
        ids = [norm(r.get("review_id")) for r in reviews if norm(r.get("review_id"))]
        if len(set(ids)) < len(ids):
            errors.append(f"{task_id}: duplicate review_id")
        stages = {norm(r.get("stage")).upper() for r in reviews}
        for required in ("SPEC_COMPLIANCE", "CODE_QUALITY"):
            if required not in stages:
                errors.append(f"{task_id}: missing {required} review")
        contexts = [norm(r.get("context_id")) for r in reviews]
        runs = [norm(r.get("run_id")) for r in reviews]
        if any(not x for x in contexts + runs):
            errors.append(f"{task_id}: review missing context_id/run_id")
        if len(set(contexts)) < len(contexts) or len(set(runs)) < len(runs):
            errors.append(f"{task_id}: reviewers share context_id/run_id")

        def review_role(review: dict) -> str:
            return norm(review.get("role") or review.get("reviewer_role")).upper()

        known_roles = A_ROLES | B_ROLES
        for review in reviews:
            declared = norm(review.get("role")).upper()
            reviewer_role = norm(review.get("reviewer_role")).upper()
            if declared in known_roles and reviewer_role in known_roles:
                left = "A" if declared in A_ROLES else "B"
                right = "A" if reviewer_role in A_ROLES else "B"
                if left != right:
                    rid = norm(review.get("review_id")) or "review"
                    errors.append(f"{task_id}/{rid}: role={declared} conflicts with "
                                  f"reviewer_role={reviewer_role}")

        # A specialist row is an extra axis, not a substitute for A/B.
        specialty_rows = {
            id(r) for r in reviews
            if norm(r.get("role"))
            and norm(r.get("role_class")).upper() == norm(r.get("role")).upper()
            and norm(r.get("role")).upper() not in {"A", "B"}
        }
        classes = set()
        for r in reviews:
            if id(r) in specialty_rows:
                continue
            cls = norm(r.get("role_class") or r.get("review_axis") or r.get("axis")).upper()
            if cls in {"A", "PRODUCT", "UX", "BUSINESS"}:
                classes.add("A")
            elif cls in {"B", "ENGINEERING", "SECURITY", "QUALITY"}:
                classes.add("B")
        for r in reviews:
            if id(r) in specialty_rows:
                continue
            role = review_role(r)
            if role in A_ROLES:
                classes.add("A")
            elif role in B_ROLES:
                classes.add("B")
        if not {"A", "B"} <= classes:
            errors.append(f"{task_id}: review needs A=product/UX and B=engineering/security "
                          f"(or role_class/axis A/B with project-local role names)")
        task = self.task_by.get(task_id) or {}
        required_roles = {norm(x).upper() for x in (task.get("review_roles") or task.get("required_reviewers") or []) if norm(x)}
        plan = task.get("specialist_review_plan") if isinstance(task.get("specialist_review_plan"), dict) else {}
        plan_roles = {norm(row.get("reviewer_role") or axis).upper()
                      for axis, row in plan.items()
                      if isinstance(row, dict) and row.get("required") is True}
        required_specialty = {r for r in required_roles if r not in {"A", "B"}} | plan_roles
        if required_specialty:
            specialty_roles = {review_role(r) for r in reviews} - {"A", "B"}
            missing_roles = sorted(required_specialty - specialty_roles)
            if missing_roles:
                errors.append(f"{task_id}: missing specialist reviewer roles {missing_roles}")
            for axis, expected in (("SECURITY", "security"), ("PERFORMANCE", "performance")):
                row = plan.get(expected) if isinstance(plan.get(expected), dict) else {}
                if row.get("required") is not True:
                    continue
                axis_role = norm(row.get("reviewer_role") or axis).upper()
                required_checks = {norm(x).lower() for x in (row.get("checklist") or [])
                                   if isinstance(x, str) and norm(x)}
                review = next((r for r in reviews if review_role(r) == axis_role), {})
                got_checks = {norm(x).lower() for x in (review.get("checklist") or [])
                              if isinstance(x, str) and norm(x)}
                missing_checks = sorted(required_checks - got_checks)
                if missing_checks:
                    errors.append(f"{task_id}: {axis} review missing checklist items {missing_checks}")
            builder = norm(task.get("builder_id") or task.get("builder_session_id") or task.get("builder"))
            for review in reviews:
                role = review_role(review)
                if role in required_specialty:
                    principal = norm(review.get("principal_id") or review.get("session_id"))
                    if builder and principal and principal == builder:
                        errors.append(f"{task_id}/{role}: reviewer principal equals builder")
        current_evidence = self._task_evidence_digest(task_id)
        for review in reviews:
            rid = norm(review.get("review_id")) or "review"
            if not (review.get("host_call_ref") or review.get("agent_run_id")):
                errors.append(f"{task_id}/{rid}: no host_call_ref/agent_run_id")
            if norm(review.get("verdict")).upper() != "PASS":
                errors.append(f"{task_id}/{rid}: verdict={review.get('verdict')!r}")
            rc = norm(review.get("candidate_tree"))
            if rc and rc != candidate:
                errors.append(f"{task_id}/{rid}: review candidate != task candidate")
            if self.strict_evidence:
                if not norm(review.get("summary")):
                    errors.append(f"{task_id}/{rid}: review has no summary content")
                declared_review = norm(review.get("review_digest"))
                if not declared_review:
                    errors.append(f"{task_id}/{rid}: review digest is missing")
                elif review_content_digest(review) != declared_review:
                    errors.append(f"{task_id}/{rid}: review content changed after the review")
                declared_evidence = norm(review.get("evidence_digest"))
                if not declared_evidence:
                    errors.append(f"{task_id}/{rid}: review is not bound to an evidence set")
                elif declared_evidence != current_evidence:
                    errors.append(f"{task_id}/{rid}: evidence changed after the review")
            host_problem = self._host_review_problem(task_id, review)
            if host_problem:
                errors.append(f"{task_id}/{rid}: {host_problem}")
            for finding in review.get("findings") or []:
                if not isinstance(finding, dict):
                    continue
                severity = norm(finding.get("severity")).upper()
                if severity not in {"P0", "P1", "CRITICAL", "BLOCKER"}:
                    continue
                status = norm(finding.get("status") or "OPEN").upper()
                if status != "CLOSED":
                    errors.append(f"{task_id}/{rid}: unresolved {finding.get('severity')} finding")
                elif not norm(finding.get("fix_ref")) or not norm(finding.get("recheck_ref")):
                    errors.append(f"{task_id}/{rid}: closed {finding.get('severity')} finding "
                                  "lacks fix_ref/recheck_ref")
                elif (not self._closure_ref_resolves(str(finding.get("fix_ref")))
                      or not self._closure_ref_resolves(str(finding.get("recheck_ref")))):
                    errors.append(f"{task_id}/{rid}: closed {finding.get('severity')} finding "
                                  "fix_ref/recheck_ref do not resolve")

    def check_task(self, task_id: str, status_override: str | None = None):
        errors, warnings = [], []
        task = self.task_by.get(task_id)
        if not task:
            return {"task_id": task_id, "result": "FAIL", "errors": ["unknown Task"], "warnings": []}
        status = norm(status_override or task.get("status")).upper()
        if status not in {"DONE", "COMMITTED"}:
            errors.append(f"{task_id}: status={status or 'EMPTY'} (requires DONE/COMMITTED)")
        candidate = norm(task.get("candidate_tree"))
        if not candidate:
            errors.append(f"{task_id}: no candidate_tree")
        commit = norm(task.get("commit_sha") or task.get("commit"))
        if not commit:
            errors.append(f"{task_id}: no commit_sha")
        commit_tree = norm(task.get("commit_tree"))
        commit_candidate = norm(task.get("commit_candidate"))
        if commit_candidate:
            if candidate and commit_candidate != candidate:
                errors.append(f"{task_id}: commit_candidate != candidate_tree")
        elif commit_tree and candidate and commit_tree != candidate:
            errors.append(f"{task_id}: commit_tree != candidate_tree")
        integration_ids = {norm(s.get("integration_acceptance_id"))
                           for s in self.plan_start_by.values()
                           if norm(s.get("integration_acceptance_id"))}
        evidence_refs = [str(x) for x in (task.get("evidence_refs") or [])]
        task_evidence = [e for e in self.evidence if norm(e.get("task_id")) == task_id
                         and norm(e.get("case_id") or e.get("gate_id")) not in integration_ids]
        if not evidence_refs and not task_evidence:
            errors.append(f"{task_id}: no evidence records")
        for eid in evidence_refs:
            ev = self.evidence_by.get(eid)
            if not ev:
                errors.append(f"{task_id}: evidence_ref {eid} not in EVIDENCE_INDEX")
            else:
                # The ungated pass must still see the gate's adapter/engine
                # contract; otherwise a declared adapter or equivalent engine
                # is judged against defaults and blocked.
                gate = self.gate_by.get(norm(ev.get("case_id") or ev.get("gate_id")))
                self._evidence(ev, task_id, candidate, task_id, errors, gate)
        for ev in task_evidence:
            if norm(ev.get("kind")).upper() == "TDD" or ev.get("red") or ev.get("green"):
                continue
            if norm(ev.get("evidence_id")) not in evidence_refs:
                gate = self.gate_by.get(norm(ev.get("case_id") or ev.get("gate_id")))
                self._evidence(ev, task_id, candidate, task_id, errors, gate)
        self._tdd(task_id, candidate, task_evidence, errors)
        self._reviews(task_id, candidate, errors)
        if quality_rules.is_ui_task(task) and self.effective.get("ux_design_contract"):
            ux = load(self.root / "EXECUTION/UX_GATES.json", {}) or {}
            if str(ux.get("plan_digest") or "") and str(ux.get("plan_digest")) != str(self.effective.get("plan_digest")):
                errors.append(f"{task_id}: UX_GATES plan_digest is stale")
            for gid in ("G6", "G7", "V15"):
                gate = (ux.get("gates") or {}).get(gid) if gid.startswith("G") else (ux.get("visual_faces") or {}).get(gid)
                if not isinstance(gate, dict) or norm(gate.get("status")).upper() != "AGENT_REVIEWED":
                    errors.append(f"{task_id}: UX gate {gid} is not AGENT_REVIEWED")
                    continue
                role = norm(gate.get("reviewer_role") or gate.get("role")).upper()
                if role not in {"REVIEWER_AGENT", "VISION_AGENT"}:
                    errors.append(f"{task_id}: UX gate {gid} reviewer_role={role or 'MISSING'} (need REVIEWER_AGENT/VISION_AGENT)")
                builder = norm(task.get("builder_id") or task.get("builder_session_id") or task.get("builder"))
                if builder and norm(gate.get("reviewer")) == builder:
                    errors.append(f"{task_id}: UX gate {gid} is self-reviewed by builder")
                task_ids = {str(x) for x in (gate.get("task_ids") or [])}
                if task_ids and task_id not in task_ids:
                    errors.append(f"{task_id}: UX gate {gid} does not cover this Task")
                refs = [str(x) for x in (gate.get("evidence_refs") or []) if str(x)]
                if not refs:
                    errors.append(f"{task_id}: UX gate {gid} has no evidence_refs")
                for ref in refs:
                    ev = self.evidence_by.get(ref)
                    if not ev:
                        errors.append(f"{task_id}: UX gate {gid} evidence {ref} not in EVIDENCE_INDEX")
                        continue
                    if norm(ev.get("result")).upper() != "PASS":
                        errors.append(f"{task_id}: UX gate {gid} evidence {ref} result != PASS")
                    if not ev.get("artifacts"):
                        errors.append(f"{task_id}: UX gate {gid} evidence {ref} has no artifacts")
                gate_tree = norm(gate.get("candidate_tree"))
                if gate_tree and candidate and gate_tree != candidate:
                    errors.append(f"{task_id}: UX gate {gid} candidate_tree != task candidate")
        for q in task.get("quality_selection") or []:
            if not isinstance(q, dict):
                continue
            decision = norm(q.get("decision")).upper()
            if decision == "CONDITIONAL":
                trigger = norm(q.get("trigger_status") or q.get("triggered")).upper()
                if not trigger:
                    errors.append(f"{task_id}: conditional quality {q.get('technique')} has no trigger_status")
                    continue
                if trigger not in {"TRIGGERED", "TRUE", "YES"}:
                    continue
            elif decision != "REQUIRED":
                continue
            case_ids = {str(x) for x in (q.get("case_ids") or []) if str(x)}
            if not case_ids:
                errors.append(f"{task_id}: {decision.lower()} quality {q.get('technique')} has no case_ids")
                continue
            if norm(task.get("tdd_case_policy")).upper() in {"ENFORCE", "EXPLICIT"}:
                by_gate = {}
                for case_row in task.get("test_matrix") or []:
                    if not isinstance(case_row, dict):
                        continue
                    for covered in case_row.get("covers") or []:
                        by_gate[str(covered)] = str(case_row.get("case_id"))
                required_cases = {by_gate.get(str(case), str(case)) for case in case_ids}
                have = {norm(ev.get("case_id")) for ev in task_evidence
                        if str(ev.get("kind") or "").upper() == "TDD"
                        and norm(ev.get("result")).upper() == "PASS"
                        and isinstance(ev.get("green"), dict) and ev.get("green")}
                missing = sorted(case for case in required_cases if case not in have)
                if missing:
                    errors.append(
                        f"{task_id}: QUALITY_CASE_EVIDENCE_MISSING: "
                        f"{q.get('technique')} {missing[:6]}")
            elif not any(norm(ev.get("case_id")) in case_ids for ev in task_evidence):
                errors.append(f"{task_id}: {decision.lower()} quality {q.get('technique')} has no evidence for cases {sorted(case_ids)[:4]}")
        for aid in [str(x) for x in (task.get("acceptance_ids") or [])]:
            gate = self.gate_by.get(aid)
            if not gate:
                errors.append(f"{task_id}: acceptance {aid} not found")
                continue
            if norm(gate.get("status")).upper() != "PASS":
                errors.append(f"{task_id}: acceptance {aid} status={gate.get('status')!r}")
            ev = self.evidence_for(gate)
            if not ev:
                errors.append(f"{task_id}: acceptance {aid} has no resolvable evidence")
            else:
                ev_case = norm(ev.get("case_id") or ev.get("gate_id"))
                if ev_case and ev_case != str(aid):
                    errors.append(f"{task_id}/{aid}: acceptance evidence case {ev_case} != gate")
                self._evidence(ev, task_id, candidate, f"{task_id}/{aid}", errors, gate)
                required = [str(x) for x in (gate.get("required_artifacts") or [])]
                if gate.get("db_assertions") and "db_snapshot" not in required:
                    required.append("db_snapshot")
                artifacts = ev.get("artifacts")
                host_paths = [str(x.get("path") or "") for x in artifacts
                              if isinstance(artifacts, list) and isinstance(x, dict)] if isinstance(artifacts, list) else []
                strict_artifacts = norm(
                    (self.task_by.get(task_id) or {}).get("tdd_case_policy")).upper() not in {"", "OFF"}
                if host_paths:
                    names = set()
                    for artifact in host_paths:
                        names.add(Path(artifact).name)
                        names.add(Path(artifact).stem)
                    if strict_artifacts:
                        missing = [x for x in required if x not in names]
                    else:
                        missing = [x for x in required if x not in names
                                   and not any(x.lower() in a.lower() for a in host_paths)]
                else:
                    names = set(artifacts) if isinstance(artifacts, list) else set(artifacts.keys()) if isinstance(artifacts, dict) else set()
                    missing = [x for x in required if x not in names]
                if missing:
                    errors.append(f"{task_id}/{aid}: evidence missing artifacts {missing[:6]}")
        for row in self.coverage:
            if norm(row.get("task_id")) != task_id:
                continue
            if norm(row.get("coverage")).upper() != "COVERED":
                errors.append(f"{task_id}: coverage {row.get('source_id') or row.get('statement_id')} is not COVERED")
            eid = norm(row.get("evidence_id"))
            if not eid or eid not in self.evidence_by:
                errors.append(f"{task_id}: coverage has no valid evidence_id")
        result = "FAIL" if errors else ("PASS" if (task_evidence or evidence_refs) else "NOT_RUN")
        return {"task_id": task_id, "result": result, "errors": errors, "warnings": warnings}

    def _stage_review(self, start_id: str, tree: str, errors: list[str]):
        rec = next((r for r in self.stage_reviews if norm(r.get("start_id")) == start_id), None)
        if not rec:
            errors.append(f"{start_id}: STAGE_AB_REQUIRED but no STAGE_REVIEWS record")
            return
        if norm(rec.get("integrated_tree")) != tree:
            errors.append(f"{start_id}: stage review tree != integrated_tree")
        reviews = [r for r in (rec.get("reviews") or []) if isinstance(r, dict)
                   and not r.get("superseded_by")]
        stages = {norm(r.get("stage") or r.get("role")).upper() for r in reviews}
        if not ({"A", "B"} <= stages or {"STAGE_A", "STAGE_B"} <= stages):
            errors.append(f"{start_id}: stage review needs A and B receipts")
        contexts = [norm(r.get("context_id")) for r in reviews]
        runs = [norm(r.get("run_id")) for r in reviews]
        if len(set(contexts)) < len(contexts) or len(set(runs)) < len(runs):
            errors.append(f"{start_id}: stage reviewers share context/run")
        for r in reviews:
            if not (r.get("host_call_ref") or r.get("agent_run_id")):
                errors.append(f"{start_id}: stage review has no host_call_ref/agent_run_id")
            if norm(r.get("verdict")).upper() != "PASS":
                errors.append(f"{start_id}: stage review verdict={r.get('verdict')!r}")
            if norm(r.get("candidate_tree") or r.get("integrated_tree")) not in {"", tree}:
                errors.append(f"{start_id}: stage review candidate differs from integrated_tree")

    def _regression_errors(self, start: dict, tree: str, scope: list[str]) -> list[str]:
        """Each affected prior START needs a current result or a valid reuse basis.

        "The prior START is CLOSED_DONE" states what happened before this
        candidate. It cannot show that the consumers affected by the current
        change still work. The current START must name, per affected START,
        either evidence run on this integrated tree or a reviewed reuse record
        that resolves to the accepted evidence.
        """
        start_id = norm(start.get("start_id"))
        errors: list[str] = []
        rows = start.get("regression_results")
        by_dep: dict[str, dict] = {}
        duplicates: set[str] = set()
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict):
                    continue
                dep = norm(row.get("start_id"))
                if not dep:
                    continue
                if dep in by_dep:
                    duplicates.add(dep)
                by_dep[dep] = row
        elif isinstance(rows, dict):
            for dep, row in rows.items():
                if isinstance(row, dict):
                    by_dep[norm(dep)] = row
        for dep in sorted(duplicates):
            errors.append(f"{start_id}: regression {dep} has duplicate regression_results rows")
        for dep in scope:
            dep_start = self.start_by.get(dep)
            if dep_start is None:
                errors.append(
                    f"{start_id}: regression START {dep} is not in EXECUTION/STARTS; "
                    "a plan-only or unknown START cannot satisfy regression_scope")
                continue
            if norm(dep_start.get("start_status") or dep_start.get("status")).upper() != "CLOSED_DONE":
                errors.append(f"{start_id}: regression START {dep} is not CLOSED_DONE")
            row = by_dep.get(dep)
            if not isinstance(row, dict):
                errors.append(
                    f"{start_id}: REGRESSION_SCOPE_UNVERIFIED: {dep} has no regression_results entry; "
                    "a closed prior START alone does not prove its consumers still pass")
                continue
            verdict = norm(row.get("result") or row.get("status")).upper()
            if verdict not in {"PASS", "PASSED"}:
                errors.append(f"{start_id}: regression {dep} result={verdict or 'MISSING'}")
            refs = (row.get("evidence_refs") or row.get("case_run_refs")
                    or row.get("newly_executed_cases") or [])
            if isinstance(refs, str):
                refs = [refs]
            if not refs:
                errors.append(f"{start_id}: regression {dep} has no evidence_refs")
                continue
            reuse = row.get("reuse_basis") if isinstance(row.get("reuse_basis"), dict) else {}
            reused = row.get("reused") is True or bool(reuse)
            if reused:
                reviewer = norm(reuse.get("reviewer"))
                reason = norm(reuse.get("reason"))
                accepted = norm(reuse.get("accepted_candidate") or reuse.get("candidate_tree"))
                authority = norm(reuse.get("host_call_ref") or reuse.get("agent_run_id"))
                if not reviewer or not reason or not accepted or not authority:
                    errors.append(
                        f"{start_id}: regression {dep} reuse_basis needs reviewer, reason, "
                        "accepted_candidate and host_call_ref/agent_run_id")
            dep_tasks = [str(x) for x in
                         (dep_start.get("task_ids") or dep_start.get("included_tasks") or [])]
            allowed_cases = {dep, f"A-{dep}-INT"}
            for tid in dep_tasks:
                allowed_cases.update(str(x) for x in
                                     (self.task_by.get(tid) or {}).get("acceptance_ids") or [])
            for ref in refs:
                ref = norm(ref)
                ev = self.current_evidence_by.get(ref)
                if not ev:
                    errors.append(f"{start_id}: regression {dep} evidence_ref {ref} is not the current EVIDENCE_INDEX record")
                    continue
                if norm(ev.get("result")).upper() != "PASS":
                    errors.append(f"{start_id}: regression {dep} evidence {ref} result={ev.get('result')!r}")
                if "exit_code" not in ev:
                    errors.append(f"{start_id}: regression {dep} evidence {ref} has no exit_code")
                elif norm(ev.get("exit_code")) != "0":
                    errors.append(f"{start_id}: regression {dep} evidence {ref} exit_code={ev.get('exit_code')!r}")
                artifacts = ev.get("artifacts")
                if not isinstance(artifacts, list) or not artifacts:
                    errors.append(f"{start_id}: regression {dep} evidence {ref} has no artifact paths")
                else:
                    for artifact in artifacts:
                        if isinstance(artifact, dict):
                            rel = norm(artifact.get("path"))
                            path = (self.root / rel).resolve() if rel else None
                            try:
                                inside = path is not None and path.relative_to(self.root.resolve())
                            except ValueError:
                                inside = None
                            if path is None or inside is None or not path.is_file():
                                errors.append(
                                    f"{start_id}: regression {dep} evidence {ref} artifact {rel or '<missing>'} is missing or outside the package")
                        elif not str(artifact).strip():
                            errors.append(
                                f"{start_id}: regression {dep} evidence {ref} has an empty artifact")
                        elif "/" in str(artifact) or re.search(r"\.[A-Za-z0-9]{1,8}$",
                                                               str(artifact)):
                            text = str(artifact)
                            path = (self.root / text).resolve()
                            try:
                                inside = path.relative_to(self.root.resolve())
                            except ValueError:
                                inside = None
                            if inside is None or not path.is_file():
                                errors.append(
                                    f"{start_id}: regression {dep} evidence {ref} artifact "
                                    f"{text} is missing or outside the package")
                        elif str(artifact) not in KNOWN_ARTIFACT_NAMES:
                            errors.append(
                                f"{start_id}: regression {dep} evidence {ref} artifact "
                                f"{artifact!r} is an unknown artifact name")
                candidate = norm(ev.get("candidate_tree") or ev.get("source_tree"))
                if not candidate:
                    errors.append(f"{start_id}: regression {dep} evidence {ref} has no candidate_tree")
                elif tree and candidate != tree:
                    accepted = norm((reuse or {}).get("accepted_candidate") or (reuse or {}).get("candidate_tree"))
                    if not reused or accepted != candidate:
                        errors.append(
                            f"{start_id}: regression {dep} evidence {ref} candidate != integrated_tree "
                            "and no reuse_basis accepts it")
                case_id = norm(ev.get("case_id") or ev.get("gate_id"))
                if not case_id:
                    errors.append(f"{start_id}: regression {dep} evidence {ref} has no case_id/gate_id")
                elif case_id not in allowed_cases:
                    errors.append(
                        f"{start_id}: regression {dep} evidence {ref} case {case_id} is not bound to {dep}")
                task_id = norm(ev.get("task_id"))
                if not task_id:
                    errors.append(f"{start_id}: regression {dep} evidence {ref} has no task_id")
                elif task_id == dep:
                    if case_id != f"A-{dep}-INT":
                        errors.append(
                            f"{start_id}: regression {dep} evidence {ref} uses START-level task_id "
                            "for a non-integration case")
                elif task_id not in dep_tasks:
                    errors.append(
                        f"{start_id}: regression {dep} evidence {ref} task {task_id} is not in {dep}")
        return errors

    def check_start(self, start_id: str, require_closed: bool = False,
                    start_override: dict | None = None):
        errors, warnings = [], []
        start = start_override if isinstance(start_override, dict) else self.start_by.get(start_id)
        if not start:
            return {"start_id": start_id, "result": "FAIL", "errors": ["unknown START"], "warnings": []}
        status = norm(start.get("start_status") or start.get("status")).upper()
        if require_closed and status != "CLOSED_DONE":
            errors.append(f"{start_id}: status={status or 'EMPTY'} (requires CLOSED_DONE)")
        elif status == "CLOSED_BLOCKED":
            errors.append(f"{start_id}: CLOSED_BLOCKED cannot close")
        recorded_ids = [str(x) for x in (start.get("included_tasks") or start.get("task_ids") or [])]
        plan_start = self.plan_start_by.get(start_id)
        plan_ids = [str(x) for x in (plan_start.get("task_ids") or [])] if plan_start else []
        def _scope(value) -> list[str]:
            if isinstance(value, str):
                return [value] if value.strip() else []
            if isinstance(value, list):
                return [str(x) for x in value if str(x).strip()]
            return []
        ledger_scope = _scope(start.get("regression_scope"))
        plan_scope = _scope(plan_start.get("regression_scope")) if plan_start else []
        if plan_scope and start.get("regression_scope") is not None \
                and sorted(set(ledger_scope)) != sorted(set(plan_scope)):
            errors.append(
                f"{start_id}: REGRESSION_SCOPE_DRIFT: ledger {sorted(set(ledger_scope))} "
                f"!= plan {sorted(set(plan_scope))}")
        regression_scope = plan_scope or ledger_scope
        if plan_ids:
            if set(recorded_ids) != set(plan_ids):
                errors.append(f"{start_id}: START task set {sorted(set(recorded_ids))} "
                              f"!= plan {sorted(set(plan_ids))}")
            task_ids = plan_ids
        else:
            task_ids = recorded_ids
        if not task_ids:
            errors.append(f"{start_id}: no included tasks")
        task_results = []
        for tid in task_ids:
            task_status = norm((self.task_by.get(tid) or {}).get("status")).upper()
            if task_status != "DONE":
                errors.append(f"{start_id}: child Task {tid} status={task_status or 'EMPTY'} (START close requires DONE)")
            result = self.check_task(tid)
            task_results.append(result)
            errors.extend(result["errors"])
        tree = norm(start.get("integrated_tree") or start.get("candidate_tree"))
        if not tree:
            errors.append(f"{start_id}: no integrated_tree")
        start_commit = norm(start.get("start_commit_sha") or start.get("start_commit"))
        start_commit_tree = norm(start.get("start_commit_tree"))
        start_commit_candidate = norm(start.get("start_commit_candidate"))
        if not start_commit:
            errors.append(f"{start_id}: no start_commit_sha (START was not committed)")
        if not start_commit_tree:
            errors.append(f"{start_id}: no start_commit_tree")
        if start_commit and (self.root / ".git").exists():
            try:
                proc = subprocess.run(
                    ["git", "-C", str(self.root), "rev-parse", f"{start_commit}^{{tree}}"],
                    capture_output=True, text=True)
                if proc.returncode != 0:
                    errors.append(f"{start_id}: start_commit_sha is not a git commit")
                elif start_commit_tree and proc.stdout.strip() != start_commit_tree:
                    errors.append(f"{start_id}: start_commit_tree != git commit tree")
            except Exception as exc:
                errors.append(f"{start_id}: start commit unreadable: {exc}")
        elif start_commit_candidate and start_commit_tree:
            warnings.append(f"{start_id}: start_commit_tree is unverified without a git object")
        elif start_commit_candidate:
            # The content candidate (e.g. the RUN manifest digest) is the
            # identity shared by Task/START evidence; the git tree is checked
            # separately by the RUN coordinator.
            if tree and start_commit_candidate != tree:
                errors.append(f"{start_id}: start_commit_candidate != integrated_tree")
        elif tree and start_commit_tree != tree:
            errors.append(f"{start_id}: start_commit_tree != integrated_tree")
        commits = {norm(x) for x in (start.get("included_task_commits") or []) if norm(x)}
        commit_scope = norm(start.get("commit_scope")).upper()
        if start_commit and start_commit in commits and not start.get("start_commit_may_reuse_task_sha"):
            if commit_scope != "START":
                errors.append(f"{start_id}: start_commit_sha reuses a Task commit")
        if commit_scope == "START" and commits and commits != {start_commit}:
            errors.append(f"{start_id}: commit_scope=START but included_task_commits differ from start_commit")
        for tid in task_ids:
            commit = norm((self.task_by.get(tid) or {}).get("commit_sha") or (self.task_by.get(tid) or {}).get("commit"))
            if not commit:
                continue
            if commit not in commits:
                errors.append(f"{start_id}: included_task_commits missing {tid} commit {commit}")
        plan_start = self.plan_start_by.get(start_id)
        plan_aid = norm(plan_start.get("integration_acceptance_id")) if plan_start else ""
        recorded_aid = norm(start.get("integration_acceptance_id"))
        if plan_aid and recorded_aid and plan_aid != recorded_aid:
            errors.append(f"{start_id}: integration acceptance {recorded_aid} != plan {plan_aid}")
        aid = plan_aid or recorded_aid
        gate = self.gate_by.get(aid)
        task_acceptance_evidence = set()
        allowed_cases = {aid} if aid else set()
        for tid in task_ids:
            task = self.task_by.get(tid) or {}
            for taid in task.get("acceptance_ids") or []:
                allowed_cases.add(str(taid))
                tgate = self.gate_by.get(str(taid))
                tev = self.evidence_for(tgate) if tgate else None
                if tev and tev.get("evidence_id"):
                    task_acceptance_evidence.add(str(tev.get("evidence_id")))
        if not aid or not gate:
            errors.append(f"{start_id}: integration acceptance {aid or 'MISSING'} not found")
        else:
            if norm(gate.get("status")).upper() != "PASS":
                errors.append(f"{start_id}: integration gate {aid} status={gate.get('status')!r}")
            ids = {str(x) for x in (gate.get("task_ids") or ([gate.get("task_id")] if gate.get("task_id") else []))}
            missing = [x for x in task_ids if x not in ids]
            if missing:
                errors.append(f"{start_id}: integration gate does not include tasks {missing[:8]}")
            ev = self.evidence_for(gate)
            if not ev:
                errors.append(f"{start_id}: integration gate has no evidence")
            else:
                self._evidence(ev, gate.get("task_id") or (task_ids[0] if task_ids else start_id), tree, start_id, errors, gate)
                ev_case = norm(ev.get("case_id") or ev.get("gate_id"))
                if aid and ev_case and ev_case != aid:
                    errors.append(f"{start_id}: integration evidence case {ev_case} != {aid}")
                required = [str(x) for x in (gate.get("required_artifacts") or [])]
                unknown_required = sorted(set(required) - artifact_check.ARTIFACT_KINDS)
                if unknown_required:
                    errors.append(f"{start_id}: integration gate {aid} requires unknown artifact kinds {unknown_required}")
                artifacts = ev.get("artifacts")
                host_paths = [str(x.get("path") or "") for x in artifacts
                              if isinstance(artifacts, list) and isinstance(x, dict)] if isinstance(artifacts, list) else []
                if host_paths:
                    names = set()
                    for artifact in host_paths:
                        names.add(Path(artifact).name)
                        names.add(Path(artifact).stem)
                    missing_artifacts = [x for x in required if x not in names]
                else:
                    names = set(artifacts) if isinstance(artifacts, list) else set(artifacts.keys()) if isinstance(artifacts, dict) else set()
                    missing_artifacts = [x for x in required if x not in names]
                if missing_artifacts:
                    errors.append(f"{start_id}: integration evidence missing artifacts {missing_artifacts[:6]}")
                ev_id = norm(ev.get("evidence_id"))
                if ev_id and ev_id in task_acceptance_evidence and not start.get("integration_evidence_reuse_reason"):
                    errors.append(f"{start_id}: integration evidence {ev_id} is Task unit evidence "
                                  f"(record integration_evidence_reuse_reason to reuse it explicitly)")
        refs_raw = (start.get("case_run_refs") or start.get("newly_executed_cases")
                    or start.get("reused_evidence"))
        refs = ([str(x) for x in refs_raw] if isinstance(refs_raw, list)
                else ([str(refs_raw)] if refs_raw else []))
        if not refs:
            errors.append(f"{start_id}: no case_run_refs/newly_executed_cases/reused_evidence")
        else:
            for ref in refs:
                rev = self.current_evidence_by.get(ref)
                if not rev:
                    errors.append(f"{start_id}: case_run_ref {ref} is not the current EVIDENCE_INDEX record")
                    continue
                if norm(rev.get("result")).upper() != "PASS":
                    errors.append(f"{start_id}: case_run_ref {ref} result={rev.get('result')!r}")
                rcandidate = norm(rev.get("candidate_tree") or rev.get("source_tree"))
                if tree and rcandidate and rcandidate != tree:
                    errors.append(f"{start_id}: case_run_ref {ref} candidate != integrated_tree")
                rcase = norm(rev.get("case_id") or rev.get("gate_id"))
                if rcase and allowed_cases and rcase not in allowed_cases:
                    errors.append(f"{start_id}: case_run_ref {ref} case {rcase} is not an integration/Task case")
        mode = norm(start.get("stage_review_mode")).upper()
        mode = norm(start.get("stage_review_mode")).upper()
        if mode == "REUSE_VALID_TASK_REVIEWS":
            if not start.get("no_new_stage_risk_reason"):
                errors.append(f"{start_id}: reuse mode without no_new_stage_risk_reason")
            if not start.get("task_review_refs"):
                errors.append(f"{start_id}: reuse mode without task_review_refs")
            else:
                known_runs = set()
                for record in self.review_records:
                    if not isinstance(record, dict):
                        continue
                    for key in ("run_id", "review_id", "id"):
                        if norm(record.get(key)):
                            known_runs.add(norm(record.get(key)))
                    for review in record.get("reviews") or []:
                        if not isinstance(review, dict):
                            continue
                        for key in ("run_id", "review_id", "id"):
                            if norm(review.get(key)):
                                known_runs.add(norm(review.get(key)))
                def resolves(ref):
                    value = norm(ref)
                    return value in known_runs or any(
                        run.startswith(value + ":") for run in known_runs)
                unknown = [str(ref) for ref in start.get("task_review_refs") or []
                           if not resolves(ref)]
                if unknown:
                    errors.append(f"{start_id}: task_review_refs do not resolve to review receipts: {unknown[:6]}")
        elif mode == "STAGE_AB_REQUIRED":
            self._stage_review(start_id, tree, errors)
        else:
            errors.append(f"{start_id}: stage_review_mode={mode or 'MISSING'} is not reusable/required")
        if not start.get("stop_boundary"):
            warnings.append(f"{start_id}: no stop_boundary")
        errors.extend(self._regression_errors(start, tree, regression_scope))
        result = "FAIL" if errors else ("PASS" if status == "CLOSED_DONE" else "READY_TO_CLOSE")
        return {"start_id": start_id, "result": result, "errors": errors, "warnings": warnings,
                "tasks": task_results}

    def check_deployment(self):
        """Stage independence and project-declared reviewer roles."""
        errors, warnings = [], []
        dep = self.deployment
        if str(dep.get("applicability") or "").upper() != "REQUIRED":
            return {"result": "NOT_APPLICABLE", "errors": [], "warnings": ["deployment is not REQUIRED"]}
        stages = [x for x in (dep.get("stages") or []) if isinstance(x, dict)]
        if not stages:
            return {"result": "FAIL", "errors": ["deployment_contract has no stage details"], "warnings": []}
        required_stages = {norm(x).upper() for x in (dep.get("required_stages") or []) if norm(x)}
        declared_stages = {norm(x.get("stage_id") or x.get("id")).upper() for x in stages}
        if not required_stages:
            errors.append("deployment_contract.required_stages is empty")
        if required_stages - declared_stages:
            errors.append(f"required stages missing from deployment_contract.stages: "
                          f"{sorted(required_stages - declared_stages)}")
        rec_by = {norm(x.get("stage_id") or x.get("id")).upper(): x for x in self.deployment_reviews}
        artifact_by = {}
        for stage in stages:
            sid = norm(stage.get("stage_id") or stage.get("id")).upper()
            rec = rec_by.get(sid)
            if not rec:
                errors.append(f"{sid}: no DEPLOYMENT_REVIEWS stage record")
                continue
            required = {norm(x).upper() for x in (stage.get("review_roles") or []) if norm(x)}
            if not required:
                errors.append(f"{sid}: no review_roles declared")
            reviews = [r for r in (rec.get("reviews") or []) if isinstance(r, dict)]
            roles = {norm(r.get("reviewer_role") or r.get("role")).upper() for r in reviews}
            missing = sorted(required - roles)
            if missing:
                errors.append(f"{sid}: missing reviewer roles {missing}")
            if not reviews:
                errors.append(f"{sid}: no stage reviews")
                continue
            ids = set()
            for r in reviews:
                rid = norm(r.get("review_id")) or "review"
                if norm(r.get("verdict")).upper() != "PASS":
                    errors.append(f"{sid}/{rid}: verdict={r.get('verdict')!r}")
                for key in ("principal_id", "session_id", "seed_namespace", "run_id", "artifact_digest"):
                    if not norm(r.get(key)):
                        errors.append(f"{sid}/{rid}: missing {key}")
                if not (r.get("host_call_ref") or r.get("agent_run_id")):
                    errors.append(f"{sid}/{rid}: no host_call_ref/agent_run_id")
                artifact = norm(r.get("artifact_digest"))
                if artifact:
                    artifact_by.setdefault(sid, set()).add(artifact)
                if norm(r.get("principal_id")) and norm(r.get("principal_id")) in ids:
                    errors.append(f"{sid}/{rid}: duplicate principal in stage")
                ids.add(norm(r.get("principal_id")))
            if len({norm(r.get("context_id")) for r in reviews}) < len(reviews):
                errors.append(f"{sid}: stage reviewers share context_id")
            if len({norm(r.get("run_id")) for r in reviews}) < len(reviews):
                errors.append(f"{sid}: stage reviewers share run_id")
        arts = {a for s in artifact_by.values() for a in s}
        if len(arts) > 1:
            errors.append(f"artifact digest differs across stages: {sorted(arts)}")
        def ids_for(sid, key):
            rec = rec_by.get(sid) or {}
            return {norm(r.get(key)) for r in (rec.get("reviews") or []) if isinstance(r, dict) and norm(r.get(key))}
        rc_ids = {k: ids_for("RC_INDEPENDENT", k) for k in ("principal_id", "session_id", "seed_namespace", "run_id")}
        st_ids = {k: ids_for("STAGING_FULL", k) for k in ("principal_id", "session_id", "seed_namespace", "run_id")}
        for key in ("principal_id", "session_id", "seed_namespace", "run_id"):
            overlap = rc_ids[key] & st_ids[key]
            if overlap:
                errors.append(f"RC_INDEPENDENT reuses STAGING_FULL {key}: {sorted(overlap)}")
        for sid in ("RELEASE", "PRODUCTION_SMOKE"):
            for key in ("principal_id", "session_id", "seed_namespace", "run_id"):
                overlap = ids_for(sid, key) & rc_ids[key]
                if overlap:
                    errors.append(f"{sid} reuses RC_INDEPENDENT {key}: {sorted(overlap)}")
        result = "FAIL" if errors else "PASS"
        return {"result": result, "errors": errors, "warnings": warnings,
                "stages": sorted(rec_by), "artifact_digests": sorted(arts)}

    def current_start(self):
        state = load(self.root / "state/STATE.json", {}) or {}
        return norm(state.get("current_start"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["task", "start", "deployment", "verify"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--task")
    ap.add_argument("--start")
    ap.add_argument("--scope", choices=["current", "all"], default="current")
    ap.add_argument("--require-closed", action="store_true")
    ap.add_argument("--write", action="store_true", help="write the gate result under EXECUTION/GATES/")
    args = ap.parse_args()
    g = Gate(Path(args.root).resolve())
    if args.command == "task":
        if not args.task:
            print(json.dumps({"result": "FAIL", "errors": ["--task is required"]}, ensure_ascii=False, indent=2))
            return 1
        out = g.check_task(args.task)
        kind = "TASK_EXECUTION_GATE"
    elif args.command == "start":
        sid = args.start or g.current_start()
        if not sid:
            print(json.dumps({"result": "FAIL", "errors": ["--start is required"]}, ensure_ascii=False, indent=2))
            return 1
        out = g.check_start(sid, require_closed=args.require_closed)
        kind = "START_CLOSE_GATE"
    elif args.command == "deployment":
        out = g.check_deployment()
        kind = "DEPLOYMENT_GATE"
    else:
        sid = g.current_start()
        starts = [sid] if args.scope == "current" and sid else list(g.start_by)
        results = [g.check_start(s, require_closed=False) for s in starts]
        out = {"scope": args.scope, "starts": results,
               "result": "FAIL" if any(r["result"] == "FAIL" for r in results) else "PASS"}
        kind = "EXECUTION_GATE_VERIFY"
    if args.write:
        gate_dir = Path(args.root).resolve() / "EXECUTION/GATES"
        gate_dir.mkdir(parents=True, exist_ok=True)
        ident = args.task if args.command == "task" else (args.start or g.current_start() or "CURRENT")
        safe = "".join(c if c.isalnum() or c in "._-" else "-" for c in str(ident))
        prefix = {"task": "TASK", "start": "START", "deployment": "DEPLOYMENT"}.get(args.command, "GATE")
        target = gate_dir / f"{prefix}-{safe}.json"
        out["written_to"] = str(target.relative_to(Path(args.root).resolve()))
        target.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out.update({
        "schema_version": "1.0", "kind": kind,
        "evidence_level": "RECORDED", "audit_class": "EVIDENCE",
        "gate_eligible": False, "can_close_task": False, "can_close_start": False, "can_close_release": False,
        "limitations": ["Checks recorded evidence/receipts for consistency; it does not run product tests or prove runner/reviewer identity."],
    })
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("result") in {"PASS", "READY_TO_CLOSE", "NOT_RUN"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
