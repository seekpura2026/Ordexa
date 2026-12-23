#!/usr/bin/env python3
"""Skill self-verification harness (P0).

Builds a disposable minimal package in a temp directory, runs the full
L3.5 -> L3.6 command chain, validates schemas and generators, and writes
SKILL_VERIFY.json at the skill root. It never reads or writes a user project.

Usage:
  python3 -I checks/verify_skill.py
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
except Exception:  # pragma: no cover
    Draft202012Validator = None

SKILL = Path(__file__).resolve().parents[3]
PKG = SKILL / "templates/package"
CHECKS = PKG / "checks"
SCHEMAS = PKG / "SCHEMAS"
sys.path.insert(0, str(CHECKS))
import audit_domains as _audit_domains  # noqa: E402
import build_plan as _build_plan  # noqa: E402
import build_source_index as _build_source_index  # noqa: E402
import migrate_cross_owner as _migrate  # noqa: E402
import model_check as _model_check  # noqa: E402
import model_index as _model_index  # noqa: E402
import onepack as _onepack  # noqa: E402
import package_hardening as _package_hardening  # noqa: E402
import source_registry_v6 as _source_registry_v6  # noqa: E402
import intake_rounds as _intake_rounds  # noqa: E402
import package_round as _package_round  # noqa: E402


def write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def sha(p: Path) -> str:
    import hashlib
    return "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()


def make_package(root: Path):
    pack = root / "CURRENT_SPEC/domains/D1"
    write(pack / "README.md", "# D1\n")
    write(pack / "acceptance.md", "# acceptance\nA-T1-1\n")
    write(pack / "openapi.yaml", """openapi: 3.1.0
info: {title: D1, version: '1'}
paths:
  /x:
    post:
      operationId: d1.write
      x-owner-task: T1
      x-source-statements: [S1]
      x-permission: d1.write
      x-write-authority: f1
      x-idempotency: {required: true}
      x-event: d1.written
      responses: {'200': {description: ok}}
""")
    write(pack / "entities.json", '{"entities":[]}\n')
    write(pack / "events.ts", "export type E = { type: 'd1.written' };\n")
    write(pack / "permissions.yaml", "actions:\n  d1.write:\n    allowed_roles: [PLATFORM_OPS]\n    conditions: [audit_required]\n")
    write(pack / "read_models.json", '{"read_models":[]}\n')
    write(pack / "acceptance.json", json.dumps({"schema_version": "1.0", "domain_id": "D1", "cases": [{
        "case_id": "A-T1-1", "task_id": "T1", "statement_ids": ["S1"],
        "positive": ["write succeeds"], "negative": ["unauthorized fails"],
        "readback": ["read model"], "test_owner": "D1"}]}, ensure_ascii=False, indent=2))
    for label in ("A", "B"):
        write(pack / f"REVIEW_{label}.md", f"# REVIEW_{label}\n" + ("independent review evidence. " * 12) + "\n")
        write(pack / f"REVIEW_{label}.json", json.dumps({
            "schema_version": "1.0", "kind": "REVIEW", "domain_id": "D1",
            "reviewer": f"review-{label.lower()}:D1", "reviewer_context": f"ctx-{label}",
            "builder": "builder:D1", "verdict": "PASS_WITH_LIMITATIONS", "legacy_bootstrap": False,
            "receipt": {"receipt_id": f"R-{label}", "reviewer_context_id": f"ctx-{label}",
                        "agent_run_id": f"run-{label}", "host_call_ref": f"host-{label}",
                        "verdict": "APPROVED"},
            "findings": []}, ensure_ascii=False, indent=2))
    write(pack / "FIX_MAP.json", json.dumps({"schema_version": "1.0", "domain_id": "D1", "fixes": []}))
    files = []
    for name in ["README.md", "acceptance.md", "acceptance.json", "openapi.yaml", "entities.json",
                 "events.ts", "permissions.yaml", "read_models.json"]:
        fp = pack / name
        files.append({"path": name, "sha256": sha(fp), "bytes": fp.stat().st_size})
    manifest_doc = {
        "schema_version": "1.0", "domain_id": "D1", "status": "DRAFT", "authority": "generated",
        "files": files, "tasks": [{"task_id": "T1"}],
        "review_status": {"status": "REVIEWED_WITH_LIMITATIONS", "REVIEW_A": "PASS_WITH_LIMITATIONS",
                          "REVIEW_B": "PASS_WITH_LIMITATIONS", "reviewed": True,
                          "builder_self_review": False, "residual_p1": 0,
                          "review_refs": ["REVIEW_A.json", "REVIEW_B.json"]},
    }
    write(pack / "manifest.json", json.dumps(manifest_doc, ensure_ascii=False, indent=2))
    digest = _audit_domains.pack_content_digest(manifest_doc)
    for label in ("A", "B"):
        review_path = pack / f"REVIEW_{label}.json"
        review = json.loads(review_path.read_text(encoding="utf-8"))
        review["content_digest"] = digest
        write(review_path, json.dumps(review, ensure_ascii=False, indent=2))

    write(root / "docs/prd/PRD.md", "# PRD\n\nFixture source.\n")
    write(root / "EXECUTION/TASKS/T1.md", "# Task T1\n\nread_write_scope：`src/**`, `tests/**`\n")
    write(root / "EXECUTION/TASKS.json", json.dumps({"tasks": [{
        "task_id": "T1", "status": "READY",
        "capsule_path": "EXECUTION/TASKS/T1.md", "source_path": "docs/prd/PRD.md",
        "source_sha256": "sha256:" + "0" * 64, "capsule_sha256": "sha256:" + "0" * 64,
    }]}))
    write(root / "EXECUTION/STARTS.json", json.dumps({"starts": [{"start_id": "S1", "task_ids": ["T1"]}]}))
    write(root / "EXECUTION/PRD_INDEX.json", json.dumps({"statements": [{"statement_id": "S1", "task_id": "T1", "class": "MUST"}]}))
    write(root / "EXECUTION/ACCEPTANCE.json", json.dumps({"gates": [{"gate_id": "G1"}], "_rules": []}))
    write(root / "CURRENT_SPEC/CONTRACT_REGISTRY.json", json.dumps({"contracts": [{
        "path": "CURRENT_SPEC/domains/D1/", "kind": "DOMAIN_PACK", "authority": "generated",
        "source": "PRD", "status": "DRAFT", "owner_tasks": ["T1"], "covered_statements": ["S1"],
        "review_status": {"status": "REVIEWED_WITH_LIMITATIONS"}}]}))
    write(root / "EXECUTION/TRACEABILITY.json", json.dumps({"entries": [{
        "task_id": "T1", "contract_files": ["CURRENT_SPEC/domains/D1/"]}]}))
    write(root / "EXECUTION/DOMAIN_REVIEWS.json", json.dumps({
        "gate_result": "PASS_WITH_LIMITATIONS",
        "domains": [{"domain_id": "D1", "verdict": "REVIEWED_WITH_LIMITATIONS",
                     "review_a": {"status": "PASS_WITH_LIMITATIONS", "p1_residual": 0},
                     "review_b": {"status": "PASS_WITH_LIMITATIONS", "p1_residual": 0}}]}))
    write(root / "EXECUTION/RECEIPTS.json", json.dumps({"receipts": [
        {"receipt_id": "R-A", "reviewer_role": "A", "reviewer_context_id": "ctx-A", "agent_run_id": "run-A",
         "host_call_ref": "host-A", "verdict": "APPROVED"},
        {"receipt_id": "R-B", "reviewer_role": "B", "reviewer_context_id": "ctx-B", "agent_run_id": "run-B",
         "host_call_ref": "host-B", "verdict": "APPROVED"}]}))
    write(root / "EXECUTION/OWNERSHIP.json", json.dumps({"schema_version": "1.0", "facts": [{
        "fact_id": "f1", "description": "x", "authority_domain": "D1", "write_authority": ["D1"],
        "projections": [], "consumers": [], "conformance_cases": ["A-T1-1"],
        "invariants": ["one writer"], "status": "ACTIVE"}]}))
    write(root / "EXECUTION/STATE.json", json.dumps({
        "schema_version": "1.0", "revision": 1, "as_of": "2026-01-01T00:00:00Z",
        "package": {"name": "verify", "version": "v0", "phase": "CONTROL_PLANE_READY", "digest": "sha256:" + "0" * 64},
        "authorization_ref": "AUTH-VERIFY", "chain": {"plan_digest": "sha256:" + "0" * 64, "status": "PAUSED"},
        "next_legal_action": {"type": "ASK_USER"}}))
    write(root / "EXECUTION/AUTHORIZATION.json", json.dumps({
        "authorization_id": "AUTH-VERIFY", "status": "PENDING", "package_digest": "sha256:" + "0" * 64}))
    write(root / "PACKAGE_STATUS.json", json.dumps({
        "schema_version": "1.0", "package_digest": "sha256:" + "0" * 64, "counts": {}}))


def make_chain_package(root: Path):
    """A minimal ONEPACK_PLAN fixture for build_onepack + onepack."""
    plan = {
        "schema_version": "1.0", "legacy": True, "package": {"name": "chain-fixture", "version": "v0.1"},
        "runtime_data_policy": {
            "mode": "REAL_ONLY", "runtime_mock": "FORBIDDEN",
            "demo_fallback": "FORBIDDEN", "final_commit": "NO_DEMO_RECORDS",
            "test_fixtures": "TESTS_ONLY_ISOLATED", "seed_data": "REFERENCE_ONLY",
            "external_unconfigured": "FAIL_CLOSED",
        },
        "starts": [
            {"start_id": "START_00", "title": "Foundation", "task_ids": ["T00", "T01"],
             "depends_on": [], "regression_scope": [], "regression_na_reason": "root START",
             "integration_acceptance_id": "A-START-00-INT",
             "gates": ["bootstrap smoke", "auth contract"]},
            {"start_id": "START_01", "title": "Booking", "task_ids": ["T02"],
             "depends_on": ["START_00"], "regression_scope": ["START_00"],
             "integration_acceptance_id": "A-START-01-INT",
             "gates": ["booking E2E", "double-book negative"]},
        ],
        "tasks": [
            {"task_id": "T00", "start_id": "START_00", "title": "Bootstrap", "status": "PLANNED",
             "write_paths": ["src/bootstrap/", "tests/bootstrap/"], "test_paths": ["tests/bootstrap/T00.spec.ts"],
             "acceptance_ids": ["A-T00-1"], "depends_on": []},
            {"task_id": "T01", "start_id": "START_00", "title": "Auth", "status": "PLANNED",
             "write_paths": ["src/auth/", "tests/auth/"], "test_paths": ["tests/auth/T01.spec.ts"],
             "acceptance_ids": ["A-T01-1"], "depends_on": ["T00"]},
            {"task_id": "T02", "start_id": "START_01", "title": "Booking", "status": "PLANNED",
             "write_paths": ["src/booking/", "tests/booking/"], "test_paths": ["tests/booking/T02.spec.ts"],
             "acceptance_ids": ["A-T02-1"], "depends_on": ["T01"]},
        ],
        "coverage": [
            {"source_id": "REQ-1", "statement": "bootstrap", "start_id": "START_00", "task_id": "T00", "case_ids": ["A-T00-1"]},
            {"source_id": "REQ-2", "statement": "login", "start_id": "START_00", "task_id": "T01", "case_ids": ["A-T01-1"]},
            {"source_id": "REQ-3", "statement": "book", "start_id": "START_01", "task_id": "T02", "case_ids": ["A-T02-1"]},
        ],
        "acceptance": [
            {"acceptance_id": "A-T00-1", "task_id": "T00", "layer": "TASK_FOCUSED", "command": "pnpm test T00", "oracle": "bootstrap smoke", "required_artifacts": ["junit"]},
            {"acceptance_id": "A-T01-1", "task_id": "T01", "layer": "TASK_FOCUSED", "command": "pnpm test T01", "oracle": "login works", "required_artifacts": ["junit"]},
            {"acceptance_id": "A-T02-1", "task_id": "T02", "layer": "START_INTEGRATION", "command": "pnpm test T02", "oracle": "booking works", "required_artifacts": ["junit", "db_assertion"]},
            {"acceptance_id": "A-START-00-INT", "task_id": "T00", "task_ids": ["T00", "T01"], "layer": "START_INTEGRATION", "command": "pnpm test e2e/start00", "oracle": "T00 bootstrap and T01 auth integrate: bootstrap smoke reads back and the auth contract rejects an anonymous request.", "required_artifacts": ["junit", "trace"]},
            {"acceptance_id": "A-START-01-INT", "task_id": "T02", "task_ids": ["T02"], "layer": "START_INTEGRATION", "command": "pnpm test e2e/start01", "oracle": "T02 booking integrates: booking reads back the reserved slot and the double-book negative is rejected.", "required_artifacts": ["junit", "trace"]},
        ],
        "discovery": {
            "product": {"source": "fixture PRD/user journey", "findings": ["bootstrap", "login", "booking"]},
            "system": {"source": "fixture code/ledger scan", "findings": ["T00", "T01", "T02"]},
            "merged": [
                {"source_id": "REQ-1", "task_id": "T00", "case_ids": ["A-T00-1"]},
                {"source_id": "REQ-2", "task_id": "T01", "case_ids": ["A-T01-1"]},
                {"source_id": "REQ-3", "task_id": "T02", "case_ids": ["A-T02-1"]},
            ],
        },
        "delta": {"mode": "GREENFIELD", "baseline": "ABSENT_GREENFIELD", "added": ["REQ-1", "REQ-2", "REQ-3"],
                  "modified": [], "removed": [], "renamed": [], "affected_consumers": []},
    }
    for t in plan["tasks"]:
        t.update({
            "source_requirements": t.get("source_requirements") or ["REQ-1"],
            "user_jobs": t.get("user_jobs") or ["complete the task"],
            "observable_outcome": t.get("observable_outcome") or t["title"],
            "slice_basis": t.get("slice_basis") or f"One observable result: {t['title']}; write set {t.get('write_paths')}; independent acceptance boundary.",
            "dependencies": t.get("depends_on") or [],
            "read_write_scope": t.get("write_paths") or [],
            "acceptance_invariants": ["positive", "negative", "recovery"],
            "design_and_architecture_decisions": ["fixture"],
            "affected_layers": ["api"],
            "external_capability_plan": "N/A: fixture uses local runner",
            "TDD_or_equivalent_check": "RED/GREEN/REFACTOR evidence required",
            "formal_test_plan": t.get("test_paths") or [],
            "focused_E2E_or_NA_reason": "N/A: fixture has no browser surface",
            "regression_risk": "fixture",
            "reviewer_independence": "two independent contexts",
            "environment_permission": "local test",
            "rollback_or_recovery": "fixture",
            "evidence_destination": "evidence/",
            "impact_profile": {"ui_surfaces": [], "interactive_ui_change": False, "visual_change": False,
                               "critical_user_journey": False, "checkout_or_complex_form": False},
            "quality_selection": [{"technique": "API_CONTRACT", "decision": "REQUIRED",
                                   "reason": "fixture", "trigger": None, "case_ids": t.get("acceptance_ids") or []}],
            "ux_journeys": [], "ux_decisions": [], "form_friction_contract": None,
        })
    for s in plan["starts"]:
        s.update({
            "integration_journeys": [], "shared_contracts": [], "environments": ["local"],
            "risk": s.get("risk") or "fixture", "out_of_scope": [],
            "stage_review_mode": s.get("stage_review_mode") or "REUSE_VALID_TASK_REVIEWS",
            "stage_ab_required": s.get("stage_ab_required"),
            "stage_gates": s.get("gates") or [],
            "stop_boundary": "STOP after this START",
        })
    write(root / "CURRENT_SPEC/README.md", "# Contracts\n\nFixture contract area.\n")
    write(root / "ONEPACK_PLAN.json", json.dumps(plan, ensure_ascii=False, indent=2) + "\n")
    write(root / "EXECUTION/PRD_INDEX.json", json.dumps({
        "schema_version": "1.0",
        "prd": {"lines": 10},
        "sections": [{"section_id": "SEC-1", "status": "REVIEWED", "start_line": 1, "end_line": 10,
                      "statement_ids": ["REQ-1", "REQ-2", "REQ-3"]}],
        "statements": [
            {"statement_id": "REQ-1", "class": "MUST", "task_id": "T00", "case_ids": ["A-T00-1"],
             "section_id": "SEC-1", "source_locator": "L1"},
            {"statement_id": "REQ-2", "class": "MUST", "task_id": "T01", "case_ids": ["A-T01-1"],
             "section_id": "SEC-1", "source_locator": "L5"},
            {"statement_id": "REQ-3", "class": "MUST", "task_id": "T02", "case_ids": ["A-T02-1"],
             "section_id": "SEC-1", "source_locator": "L9"},
        ],
        "processed_ranges": [{"start_line": 1, "end_line": 10}],
        "coverage": {"must_total": 3, "must_assigned": 3, "must_with_case": 3,
                     "should_total": 0, "could_total": 0, "non_goal_total": 0,
                     "open_total": 0, "unclassified": 0, "orphan": 0},
        "review": {"verdict": "PASS_WITH_LIMITATIONS", "reviewer": "fixture-reviewer-B"},
    }, ensure_ascii=False, indent=2) + "\n")


def write_chain_plan(root: Path, *, deadline: str = "2030-01-01T00:00:00Z",
                     max_starts: int = 2, starts=None, status: str = "APPROVED"):
    write(root / "construction/CHAIN_PLAN.json", json.dumps({
        "schema_version": "1.0", "kind": "CHAIN_PLAN", "chain_id": "CHAIN-ADMISSION",
        "status": status, "approved_by": "fixture-owner", "approved_at": "2026-11-26T00:00:00Z",
        "starts": list(starts or ["START_00", "START_01"]),
        "budget": {"max_starts": max_starts, "max_attempts_per_start": 2, "deadline": deadline},
        "high_risk": {"default": "DENY", "allowed": [],
                      "forbidden": ["production_release", "real_payment", "irreversible_migration"]},
        "stop_conditions": ["VERIFY_FAILED", "BUDGET_EXCEEDED", "DEADLINE", "HIGH_RISK",
                            "REVIEW_REJECTED", "COGNITION_FAILED", "USER_STOP"],
        "authorization_ref": "AUTH-RUN"}, ensure_ascii=False, indent=2) + chr(10))


def write_chain_state(root: Path, *, status: str = "RUNNING", completed=None,
                      current: str = "START_00"):
    plan_path = root / "construction/CHAIN_PLAN.json"
    plan_digest = ("sha256:" + __import__("hashlib").sha256(plan_path.read_bytes()).hexdigest()
                   if plan_path.is_file() else "")
    write(root / "EXECUTION/CHAIN.json", json.dumps({
        "schema_version": "1.0", "kind": "CHAIN", "chain_id": "CHAIN-ADMISSION",
        "status": status, "starts": ["START_00", "START_01"],
        "chain_plan_digest": plan_digest,
        "completed": completed if completed is not None else [], "current": current,
        "attempts": {}, "runs": {}, "stop_reason": None if status == "RUNNING" else status},
        ensure_ascii=False, indent=2) + chr(10))


def make_delivery_package(root: Path):
    """A hardened fixture exercising E2E binding, deferral and a journey."""
    make_chain_package(root)
    path = root / "ONEPACK_PLAN.json"
    plan = json.loads(path.read_text(encoding="utf-8"))
    plan["hardening"] = True
    plan["shape"] = "BACKEND_API_SDK_LIB_CLI"
    plan["deployment_contract"] = {
        "applicability": "NOT_APPLICABLE",
        "reason": "fixture has no deployable remote surface",
        "absence_evidence": "local fixture only; no host, container or remote target exists",
        "na_approval": {"reviewer": "fixture-release-reviewer",
                        "reason": "fixture exercises contracts, not a deployment",
                        "evidence": "docs/ui-skill"},
    }
    plan["ux_design_contract"] = {
        "applicability": "REQUIRED",
        "design_inputs": [
            {"input_id": "UX-1", "kind": "PRD_UX", "source": "fixture PRD §3",
             "authority": "AUTHORITATIVE", "status": "USED"},
            {"input_id": "UX-2", "kind": "DESIGN_SYSTEM", "source": "CURRENT_SPEC/tokens.json",
             "authority": "AUTHORITATIVE", "status": "USED"},
        ],
        "design_system": {
            "design_system_id": "DS-1",
            "tokens_ref": "CURRENT_SPEC/tokens.json",
            "components_ref": "CURRENT_SPEC/components.json",
            "themes": ["light"], "locales": ["zh-CN"],
            "breakpoints": ["mobile", "desktop"],
            "a11y": "labels/focus/keyboard/contrast",
        },
        "baseline": {"baseline_id": "DB-1", "status": "PROPOSED",
                     "source": "fixture login screen + design system",
                     "review_role": "UX_DESIGN"},
        "skill_adoption": [{"candidate_id": "existing-design-system", "problem_id": "login-ui",
                             "source": "repo", "decision": "REUSE_EXISTING"}],
        "no_external_skill_reason": "existing design system/components are sufficient",
        "gaps": ["PRD has no mobile breakpoint; supplemented"],
    }
    write(root / "PLAN_DECISIONS.md", "# Plan Decisions\n\n## DEC-001\n- PRD: fixture PRD §3\n"
          "- Decision: use approved design tokens and one surface owner\n"
          "- Alternative: per-page bespoke tokens (rejected)\n"
          "- Risk: responsive coverage\n- Acceptance: A-T01-1\n")
    plan["delivery_handoffs"] = {
        "pages": [{
            "page_id": "/login", "route": "/login", "owner_task": "T01",
            "ui_files": ["src/pages/Login.tsx"], "api_refs": ["POST /login"],
            "consumer_tests": ["tests/e2e/T01.spec.ts"], "status": "NOT_IMPLEMENTED",
        }],
        "sdk": [],
    }
    plan["journey_registry"] = [{
        "journey_id": "J1", "name": "login journey", "priority": "P0",
        "actor": "user", "layers": ["UI", "API"], "browsers": ["chromium"],
        "focused_tasks": ["T01"], "full_system_task": None,
        "independent_task": None, "smoke_ids": [],
    }]
    plan["e2e_harness"] = {
        "applicability": "REQUIRED", "task_id": "T01",
        "runner": "pnpm playwright test --config tests/e2e/playwright.config.ts",
        "config_path": "tests/e2e/playwright.config.ts",
        "fixture_namespace": "fixture-e2e", "base_url_env": "E2E_BASE_URL",
        "browsers": ["chromium"],
        "cleanup": {"command": "pnpm e2e:cleanup", "always": True},
    }
    for t in plan["tasks"]:
        if t["task_id"] == "T00":
            t["e2e_binding"] = {"mode": "NOT_APPLICABLE", "reason": "bootstrap has no browser surface"}
        elif t["task_id"] == "T01":
            t["impact_profile"] = {"ui_surfaces": ["web"], "interactive_ui_change": True,
                                   "visual_change": True, "critical_user_journey": True,
                                   "checkout_or_complex_form": False}
            t["affected_layers"] = ["api", "ui"]
            t["capability_decision"] = {"applicability": "REQUIRED",
                                        "host_inventory": ["existing design system", "fixture components"],
                                        "candidates": [], "decision": "NOT_NEEDED",
                                        "reason": "fixture uses approved tokens/components; no external UI skill needed"}
            cases = [
                {"case_id": "A-T01-E2E", "technique": "E2E_BEHAVIOR", "test_path": "tests/e2e/T01.spec.ts",
                 "command": "pnpm playwright test tests/e2e/T01.spec.ts", "browser_project": "chromium",
                 "assertion": "login journey succeeds", "required_artifacts": ["trace"]},
                {"case_id": "A-T01-A11Y", "technique": "A11Y_AUTOMATED", "test_path": "tests/e2e/T01.spec.ts",
                 "command": "pnpm playwright test tests/e2e/T01.spec.ts", "browser_project": "chromium",
                 "assertion": "axe scan is clean", "required_artifacts": ["axe_report"]},
                {"case_id": "A-T01-KEY", "technique": "KEYBOARD_FOCUS", "test_path": "tests/e2e/T01.spec.ts",
                 "command": "pnpm playwright test tests/e2e/T01.spec.ts", "browser_project": "chromium",
                 "assertion": "tab order and focus return", "required_artifacts": ["keyboard_trace"]},
                {"case_id": "A-T01-LAYOUT", "technique": "LAYOUT_GEOMETRY", "test_path": "tests/e2e/T01.spec.ts",
                 "command": "pnpm playwright test tests/e2e/T01.spec.ts", "browser_project": "chromium",
                 "assertion": "no overflow at target viewport", "required_artifacts": ["layout_metrics"]},
                {"case_id": "A-T01-VIS", "technique": "VISUAL_PROFESSIONAL_REVIEW", "test_path": "tests/e2e/T01.spec.ts",
                 "command": "pnpm playwright test tests/e2e/T01.spec.ts", "browser_project": "chromium",
                 "assertion": "screenshot is reviewed", "required_artifacts": ["visual_review"]},
            ]
            t["e2e_binding"] = {
                "mode": "REQUIRED_FOCUSED", "owner_task": "T01",
                "scenarios": ["login", "axe", "keyboard", "layout", "visual"],
                "browser_projects": ["chromium"], "journey_ids": ["J1"],
                "cases": cases,
            }
            t["test_paths"] = list(dict.fromkeys((t.get("test_paths") or []) + ["tests/e2e/T01.spec.ts"]))
            t["route_ids"] = ["/login"]
            t["design_system_id"] = "DS-1"
            t["tokens_ref"] = "CURRENT_SPEC/tokens.json"
            t["component_refs"] = ["LoginForm", "Button"]
            t["design_baseline_id"] = "DB-1"
            t["ux_journeys"] = [{"journey_id": "J1", "entry": "/login", "entry_source": "fixture PRD §3",
                                 "steps": ["open login", "submit credentials"],
                                 "states": ["loading", "empty", "error", "success"]}]
            t["ux_decisions"] = [{"decision_id": "UD-1", "decision": "use approved tokens and form states",
                                  "reason": "fixture design system", "route_id": "/login"}]
            t["quality_selection"] = [
                {"technique": "API_CONTRACT", "decision": "REQUIRED", "reason": "fixture", "case_ids": ["A-T01-1"]},
                {"technique": "E2E_BEHAVIOR", "decision": "REQUIRED", "reason": "fixture", "case_ids": ["A-T01-E2E"]},
                {"technique": "A11Y_AUTOMATED", "decision": "REQUIRED", "reason": "fixture", "case_ids": ["A-T01-A11Y"]},
                {"technique": "KEYBOARD_FOCUS", "decision": "REQUIRED", "reason": "fixture", "case_ids": ["A-T01-KEY"]},
                {"technique": "LAYOUT_GEOMETRY", "decision": "REQUIRED", "reason": "fixture", "case_ids": ["A-T01-LAYOUT"]},
                {"technique": "VISUAL_PROFESSIONAL_REVIEW", "decision": "REQUIRED", "reason": "fixture", "case_ids": ["A-T01-VIS"]},
                {"technique": "BUSINESS_ORACLE", "decision": "REQUIRED", "reason": "fixture", "case_ids": ["A-T01-E2E"]},
            ]
        else:
            t["e2e_binding"] = {"mode": "DEFERRED_TO_SURFACE", "deferred_to": ["T01"],
                                "reason": "booking browser proof is owned by the surface Task"}
    write(root / "CURRENT_SPEC/tokens.json", json.dumps({
        "schema_version": "1.0", "tokens": {"color.surface": "#ffffff", "space.4": "16px"}
    }, ensure_ascii=False, indent=2) + chr(10))
    write(root / "CURRENT_SPEC/components.json", json.dumps({
        "schema_version": "1.0", "components": ["LoginForm", "Button"]
    }, ensure_ascii=False, indent=2) + chr(10))
    write(root / "docs/ui-skill", "# UI skill artifact\n")
    write(root / "tests/e2e/T01.spec.ts",
          "import { test, expect } from '@playwright/test';\n"
          "test('login journey', async ({ page }) => { await page.goto('/login'); });\n")
    write(root / "tests/e2e/playwright.config.ts",
          "import { defineConfig } from '@playwright/test';\n"
          "export default defineConfig({ testDir: '.' });\n")
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")


def make_deployment_package(root: Path):
    """A hardened fixture with a complete deployment/release stage chain."""
    make_delivery_package(root)
    path = root / "ONEPACK_PLAN.json"
    plan = json.loads(path.read_text(encoding="utf-8"))
    stages = [
        ("LOCAL_FRESH", "G-LOCAL-FRESH", "LOCAL_FRESH", "local"),
        ("MIGRATION_RECOVERY", "G-MIGRATION-RECOVERY", "MIGRATION_RECOVERY", "staging"),
        ("STAGING_FULL", "G-STAGING", "STAGING_FULL", "staging"),
        ("RC_INDEPENDENT", "G-RC", "RC_INDEPENDENT", "staging"),
        ("RELEASE", "G-RELEASE", "RC_INDEPENDENT", "staging"),
        ("PRODUCTION_SMOKE", "G-PROD", "PRODUCTION_SMOKE", "production"),
    ]
    plan["shape"] = "FULLSTACK_WEB"
    plan["deployment_contract"] = {
        "applicability": "REQUIRED", "shape": "FULLSTACK_WEB", "migration_required": True,
        "required_stages": ["LOCAL_FRESH", "MIGRATION_RECOVERY", "STAGING_FULL",
                            "RC_INDEPENDENT", "RELEASE", "PRODUCTION_SMOKE"],
        "stages": [{
            "stage_id": sid, "gate_id": gid, "layer": layer, "environment": env,
            "command": f"pnpm test:{sid.lower()}", "oracle": f"{sid} passes",
            "required_stage_tests": [f"tests/e2e/{sid.lower()}.spec.ts"],
            "required_evidence": ["junit", "trace"],
            "review_roles": ["REVIEW_A", "REVIEW_B",
                             {"STAGING_FULL": "E2E_OWNER", "RC_INDEPENDENT": "AUDITOR",
                              "RELEASE": "RELEASE_OWNER", "PRODUCTION_SMOKE": "RELEASE_OWNER",
                              "LOCAL_FRESH": "DEPLOYMENT_OWNER",
                              "MIGRATION_RECOVERY": "RELIABILITY_OWNER"}.get(sid, "OWNER")],
            **({"browser_projects": ["chromium"], "journey_ids": ["J1"],
                "clean_seed": True, "first_run": True} if sid == "STAGING_FULL" else {}),
            **({"fresh_seed": True, "critical_journey_ids": ["J1"]} if sid == "RC_INDEPENDENT" else {}),
            **({"authorization_required": True, "artifact_digest_required": True} if sid == "RELEASE" else {}),
            **({"smoke_registry": ["SMOKE-1"], "read_only": True} if sid == "PRODUCTION_SMOKE" else {}),
        } for sid, gid, layer, env in stages],
        "artifact": {"required_digests": ["lockfile", "package", "schema",
                                          "migration_manifest", "sbom", "provenance"]},
        "release": {"authorization_required": True, "independent_rc": True,
                    "same_artifact": True, "smoke_registry": ["SMOKE-1"],
                    "record_path": "EXECUTION/RELEASE.json"},
        "inventory": {"path": "EXECUTION/DEPLOYMENT_INVENTORY.json",
                      "required_fields": ["source_sha", "artifact_digest"]},
        "providers": [{
            "provider_id": "payments", "capability": "payment",
            "development_mode": "REAL_CLIENT", "client_status": "REAL_CLIENT_IMPLEMENTED",
            "credential_source": "USER_PROVIDED", "configuration_status": "CONFIGURED",
            "runtime_fallback": "FAIL_CLOSED", "mock_in_runtime": False,
            "contract_test": "tests/providers/payments.contract.test.ts",
            "production_mode": "LIVE_VERIFIED", "probe": "payments probe",
            "probe_receipt": "evidence/payments/readback.json",
            "task_ids": ["T02"],
        }],
        "post_release": {"required": True, "checks": ["health"]},
    }
    write(root / "evidence/payments/readback.json", json.dumps({
        "run_id": "PAY-1", "result": "PASS", "provider": "payments", "evidence_origin": "PRODUCT"
    }, ensure_ascii=False, indent=2) + chr(10))
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")


def make_execution_fixture(root: Path):
    """Minimal Task/START execution evidence fixture for execution_gate.py."""
    root.mkdir(parents=True, exist_ok=True)
    tree = "sha256:tree-1"
    task = {
        "task_id": "T1", "start_id": "S1", "title": "fixture task", "status": "DONE",
        "candidate_tree": tree, "commit_sha": "commit-1", "commit_tree": tree,
        "acceptance_ids": ["A-T1"], "evidence_refs": ["EV-T1", "EV-T1-TDD"],
    }
    start = {
        "start_id": "S1", "start_status": "CLOSED_DONE", "included_tasks": ["T1"],
        "integration_acceptance_id": "A-S1-INT", "integrated_tree": tree,
        "start_commit_sha": "start-commit-1", "start_commit_tree": tree,
        "start_commit_may_reuse_task_sha": False,
        "included_task_commits": ["commit-1"], "stage_review_mode": "REUSE_VALID_TASK_REVIEWS",
        "no_new_stage_risk_reason": "single Task; no new integration risk",
        "task_review_refs": ["rev-1", "rev-2"], "case_run_refs": ["EV-T1"], "stop_boundary": "STOP",
    }
    tdd = {
        "evidence_id": "EV-T1-TDD", "task_id": "T1", "case_id": "A-T1", "kind": "TDD",
        "result": "PASS", "candidate_tree": tree, "source_tree": tree, "run_id": "tdd-run",
        "command": "pytest tests/t1.py", "exit_code": 0, "artifacts": ["junit"],
        "expected": "red then green", "observed": "red failed, green passed",
        "red": {"run_id": "red-1", "command": "pytest tests/t1.py", "assertion": "fails before",
                "candidate_tree": "sha256:pre-implementation", "test_data": "fixture", "failure_type": "ASSERTION",
                "failure_message": "expected failure", "exit_code": 1},
        "green": {"run_id": "green-1", "command": "pytest tests/t1.py", "assertion": "passes after",
                  "candidate_tree": tree, "test_data": "fixture", "exit_code": 0},
        "refactor": {"run_id": "refactor-1", "command": "pytest tests/t1.py", "assertion": "still passes",
                     "candidate_tree": tree, "test_data": "fixture", "exit_code": 0},
    }
    ev = {
        "evidence_id": "EV-T1", "task_id": "T1", "case_id": "A-T1", "result": "PASS",
        "candidate_tree": tree, "source_tree": tree, "run_id": "run-1",
        "command": "pytest tests/t1.py", "exit_code": 0, "artifacts": ["junit"],
        "expected": "pass", "observed": "passed",
    }
    ev_start = {
        "evidence_id": "EV-S1", "task_id": "T1", "case_id": "A-S1-INT", "result": "PASS",
        "candidate_tree": tree, "source_tree": tree, "run_id": "run-s1",
        "command": "pytest tests/e2e/s1", "exit_code": 0, "artifacts": ["junit", "trace"],
        "expected": "integration pass", "observed": "passed",
    }
    gates = [
        {"gate_id": "A-T1", "task_id": "T1", "task_ids": ["T1"], "status": "PASS",
         "evidence_id": "EV-T1", "required_artifacts": ["junit"]},
        {"gate_id": "A-S1-INT", "task_id": "T1", "task_ids": ["T1"], "status": "PASS",
         "evidence_id": "EV-S1", "required_artifacts": ["junit", "trace"]},
    ]
    write(root / "construction/effective-plan.json", json.dumps({"tasks": [task], "starts": [start]}) + "\n")
    write(root / "EXECUTION/TASKS.json", json.dumps({"tasks": [task]}) + "\n")
    write(root / "EXECUTION/STARTS.json", json.dumps({"starts": [start]}) + "\n")
    write(root / "EXECUTION/ACCEPTANCE.json", json.dumps({"gates": gates}) + "\n")
    write(root / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [ev, tdd, ev_start]}) + "\n")
    write(root / "EXECUTION/REVIEW_RECEIPTS.json", json.dumps({"tasks": [{
        "task_id": "T1", "candidate_tree": tree, "reviews": [
            {"review_id": "R1", "stage": "SPEC_COMPLIANCE", "reviewer_role": "PRODUCT",
             "context_id": "ctx-1", "run_id": "rev-1", "candidate_tree": tree,
             "host_call_ref": "host-1", "verdict": "PASS", "findings": []},
            {"review_id": "R2", "stage": "CODE_QUALITY", "reviewer_role": "ENGINEERING",
             "context_id": "ctx-2", "run_id": "rev-2", "candidate_tree": tree,
             "host_call_ref": "host-2", "verdict": "PASS", "findings": []},
        ]}]}) + "\n")
    write(root / "EXECUTION/COVERAGE.json", json.dumps({"requirements": [{
        "source_id": "REQ-1", "task_id": "T1", "case_ids": ["A-T1"], "coverage": "COVERED",
        "evidence_id": "EV-T1"}]}) + "\n")
    write(root / "state/STATE.json", json.dumps({"current_start": "S1", "current_task": "T1"}) + "\n")


def write_valid_model(root: Path):
    """Author a minimal but complete MODEL/ that passes model_check.

    Used by the MODEL gate/cognition regressions: the point is a real,
    referentially closed model, not a hand-written index stub.
    """
    model = root / "MODEL"
    write(model / "objects.json", json.dumps({"schema_version": "1.0", "objects": [
        {"object_id": "order", "title": "Order", "authority": "orders",
         "responsibility": "Own the order lifecycle", "relations": ["payment"],
         "fields": [{"name": "id", "type": "string"}, {"name": "status", "type": "string"}],
         "states": ["DRAFT", "PAID"], "commands": ["order.confirm"], "events": ["order.confirmed"],
         "read_models": ["OrderView"], "consumers": ["payment"], "invariants": ["one seller per line"]},
        {"object_id": "payment", "title": "Payment", "authority": "payments",
         "responsibility": "Own captured funds", "relations": ["order"],
         "fields": [{"name": "id", "type": "string"}, {"name": "amount", "type": "integer"}],
         "states": ["AUTHORIZED", "CAPTURED"], "commands": ["payment.capture"], "events": ["payment.captured"],
         "read_models": ["PaymentView"], "consumers": ["order"], "invariants": ["captured once"]},
    ]}, ensure_ascii=False, indent=2) + chr(10))
    write(model / "transactions.json", json.dumps({"schema_version": "1.0", "transactions": [
        {"transaction_id": "capture", "title": "Capture payment", "responsibility": "Move an order from DRAFT to PAID",
         "owner_domain": "orders", "objects": ["order", "payment"], "command": "order.confirm",
         "readback": "order.get", "idempotency": "required", "states_before": ["DRAFT"],
         "states_after": ["PAID"], "events": ["order.confirmed"], "permissions": ["consumer"],
         "failure_cases": ["duplicate capture", "provider timeout"]},
    ]}, ensure_ascii=False, indent=2) + chr(10))
    write(model / "roles.json", json.dumps({"schema_version": "1.0", "roles": [
        {"role_id": "consumer", "title": "Consumer", "scope": "own orders only",
         "can": ["create order", "pay order"], "cannot": ["read another consumer's order"]},
    ]}, ensure_ascii=False, indent=2) + chr(10))
    write(model / "journeys.json", json.dumps({"schema_version": "1.0", "journeys": [
        {"journey_id": "checkout_flow", "title": "Checkout", "actor": "consumer",
         "goal": "Pay for an order and see it confirmed", "steps": ["open checkout", "confirm", "see receipt"],
         "objects": ["order", "payment"], "pages": ["checkout"],
         "acceptance": ["order reads PAID after capture"]},
    ]}, ensure_ascii=False, indent=2) + chr(10))
    ux_states = {}
    for name in ("empty", "loading", "error", "partial", "conflict",
                 "denied", "unknown", "success"):
        if name in {"empty", "success"}:
            ux_states[name] = {
                "applicability": "REQUIRED", "trigger": f"{name} state is reached",
                "guard": "current order is readable by the actor",
                "visible_affordance": f"{name} surface is visible",
                "recovery": "retry or return to checkout",
                "case_id": "A-T00-1"}
        else:
            ux_states[name] = {
                "applicability": "N/A", "na_reason": f"fixture has no {name} branch",
                "trigger": "", "guard": "", "visible_affordance": "",
                "recovery": "", "case_id": ""}
    write(model / "pages.json", json.dumps({"schema_version": "1.0", "pages": [
        {"page_id": "checkout", "route": "/checkout", "actors": ["consumer"],
         "objects": ["order", "payment"], "task_goal": "Complete payment",
         "entry": "from cart", "information_priority": ["total", "status"],
         "primary_action": "pay", "secondary_action": "cancel", "readback": "receipt state",
         "source_of_truth": "order", "visible_states": ["DRAFT", "PAID"],
         "empty_error": "cart empty", "resume": "return to checkout",
         "responsive": "mobile and desktop", "design_release": "approved",
         "accessibility": "keyboard and screen reader", "acceptance": ["payment confirms visibly"],
         "surface": "web", "browsers": ["chromium"], "viewports": ["mobile", "desktop"],
         "viewport_px": {"mobile": "390x844", "desktop": "1024x768"},
         "start_state": "empty", "locators": {"primary": "[data-test=pay]"},
         "expected_visible_state": "success", "axe_scope": "main",
         "keyboard_sequence": ["tab:pay", "enter:pay"], "touch_target_px": 44,
         "visual_baseline": "DB-1", "component_refs": ["PayButton"],
         "state_contract": {"applicability": "REQUIRED", "na_reason": "", "states": ux_states},
         "gate": {"task_id": "T00", "command": "pnpm test tests/pages/checkout.spec.ts",
                  "oracle": "checkout reaches success with locator [data-test=pay] visible",
                  "required_artifacts": ["junit", "axe_report", "keyboard_trace", "layout_metrics"],
                  "actor": "consumer", "viewport": "mobile", "axe": True,
                  "keyboard": True, "touch": True}},
    ]}, ensure_ascii=False, indent=2) + chr(10))
    write(model / "components.json", json.dumps({"schema_version": "1.0", "components": [
        {"component_id": "PayButton", "kind": "action", "states": ["default", "loading", "error", "success"],
         "props": ["label", "disabled"], "source_ref": "CURRENT_SPEC/components/PayButton.md"}]},
        ensure_ascii=False, indent=2) + chr(10))
    write(model / "tokens.json", json.dumps({"schema_version": "1.0",
        "tokens": {"color.text": "#111111", "color.surface": "#ffffff",
                   "color.control": "#1f5fbf", "color.control_text": "#ffffff"},
        "contrast_pairs": [
            {"foreground": "color.text", "background": "color.surface", "usage": "text", "ratio": 18.88},
            {"foreground": "color.control_text", "background": "color.control", "usage": "control", "ratio": 6.09}]},
        ensure_ascii=False, indent=2) + chr(10))
    write(model / "notifications.json", json.dumps({"schema_version": "1.0", "notifications": [
        {"notification_id": "payment-receipt", "channel": "email", "trigger": "payment.captured",
         "template": "receipt", "consent": "transactional", "opt_out": "not_applicable",
         "dedupe": "event_id"}]}, ensure_ascii=False, indent=2) + chr(10))
    write(model / "providers.json", json.dumps({"schema_version": "1.0", "providers": [
        {"provider_id": "pay", "capability": "card capture", "responsibility": "Capture funds once",
         "consumers": ["order"], "operations": ["charge", "refund"], "real_client": True,
         "credential_source": "env", "fail_closed": True, "implementation_task_id": "T00",
         "contract_test": "tests/pay.spec.ts", "fallback": "queue for retry"},
    ]}, ensure_ascii=False, indent=2) + chr(10))
    write(model / "ledger.json", json.dumps({"schema_version": "1.0",
        "accounts": ["cash", "receivable"], "entry_types": ["capture", "refund"],
        "reversal": ["refund"], "reconciliation": ["daily"], "invariants": ["balanced"]},
        ensure_ascii=False, indent=2) + chr(10))
    applicability = {
        "schema_version": "1.0", "profile": "generic", "model_decision": "REQUIRED",
        "sections": {name: {"decision": "REQUIRED", "reason": f"{name} is modeled",
                            "source_refs": ["PRD#1"]} for name in
                     ("objects", "transactions", "roles", "journeys", "pages", "providers", "ledger")},
        "review": {"verdict": "PASS", "reviewer": "fixture-reviewer-B"}}
    write(model / "APPLICABILITY.json", json.dumps(applicability, ensure_ascii=False, indent=2) + chr(10))
    applicability["review"]["content_digest"] = _model_index.review_digest(root)
    write(model / "APPLICABILITY.json", json.dumps(applicability, ensure_ascii=False, indent=2) + chr(10))
    run([str(CHECKS / "model_index.py"), "--root", str(root), "--write"])


def source_index_path(root: Path, kind: str = "PRD") -> Path | None:
    """Return the canonical v6 source index for a source kind."""
    folder = root / "EXECUTION/SOURCE_INDEX"
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(doc, dict) and str(doc.get("kind") or "PRD").upper() == kind.upper():
            return path
    return None


def load_source_index(root: Path, kind: str = "PRD") -> dict:
    path = source_index_path(root, kind)
    if path is None:
        raise FileNotFoundError(f"SOURCE_INDEX_MISSING: {kind}")
    return json.loads(path.read_text(encoding="utf-8"))


def save_source_index(root: Path, doc: dict) -> Path:
    path = source_index_path(root, str(doc.get("kind") or "PRD"))
    if path is None:
        raise FileNotFoundError("SOURCE_INDEX_MISSING")
    if isinstance(doc.get("review"), dict):
        doc["review"]["content_digest"] = _build_source_index.content_digest(doc)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    return path


def admit_source_round(root: Path, round_id: str = "R1") -> None:
    """Fixture: freeze every source index and admit one intake round."""
    number = 1
    while (root / "EXECUTION/INTAKE_ROUNDS" / f"{round_id}.json").exists():
        number += 1
        round_id = f"R{number}"
    registry = _source_registry_v6.synthesize(root)
    write(root / "EXECUTION/SOURCE_REGISTRY.json",
          json.dumps(registry, ensure_ascii=False, indent=2) + chr(10))
    for source in registry.get("sources") or []:
        if not isinstance(source, dict):
            continue
        sid = str(source.get("id") or "")
        if not sid:
            continue
        review = _intake_rounds.build_review(
            root, round_id, sid, reviewer="fixture-intake-B",
            review_mode="INDEPENDENT_AGENT", verdict="PASS")
        _intake_rounds.write_review(root, review)
    round_doc = _intake_rounds.build_round(root, round_id)
    _intake_rounds.write_round(root, round_doc)


def write_semantic_promotions(root: Path) -> None:
    """Fixture: a promotion ledger naming all five semantic drafts."""
    owners_path = root / "EXECUTION/SEMANTIC_OWNERS.json"
    if not owners_path.is_file():
        statements = []
        for index_path in sorted((root / "EXECUTION/SOURCE_INDEX").glob("*.json")):
            index_doc = json.loads(index_path.read_text(encoding="utf-8"))
            statements.extend(s for s in (index_doc.get("statements") or [])
                              if isinstance(s, dict))
        entries = [{"statement_id": str(st.get("statement_id") or ""),
                    "task_id": str(st.get("task_id") or ""),
                    "rationale": "Promoted fixture mapping assigns this clause to one Task.",
                    "source_locator": str(st.get("source_locator") or "")}
                   for st in statements if st.get("statement_id")]
        write(owners_path, json.dumps({"schema_version": "1.0", "entries": entries},
                                      ensure_ascii=False, indent=2) + chr(10))
    decisions = root / "PLAN_DECISIONS.md"
    if not decisions.is_file():
        write(decisions, "# Plan decisions\n\n## DEC-001 — Fixture promotion\n\n"
                          "- Source: PRD L1 / source statement.\n"
                          "- Decision: one owner Task per promoted source clause.\n"
                          "- Alternative: shared ownership; rejected because it hides the readback owner.\n"
                          "- Risk: fixture-only mapping; acceptance remains NOT_RUN.\n")
    derivation = root / "construction/PRD_DERIVATION.json"
    if not derivation.is_file():
        write(derivation, "{}\n")
    targets = {
        "PRD_DERIVATION": {"construction/PRD_DERIVATION.json"},
        "PLAN_MAPPING": {"construction/PLAN_MAPPING.json"},
        "SEMANTIC_OWNERS": {"EXECUTION/SEMANTIC_OWNERS.json"},
        "PLAN_DECISIONS": {"PLAN_DECISIONS.md"},
        "MODEL": {p.relative_to(root).as_posix() for p in sorted((root / "MODEL").glob("*.json"))},
    }
    rows = []
    for kind, rels in targets.items():
        draft_id = kind.lower().replace("_", "-")
        digest = "sha256:" + hashlib.sha256(kind.encode("utf-8")).hexdigest()
        review_rel = f"EXECUTION/SEMANTIC_REVIEWS/{draft_id}.json"
        write(root / review_rel, json.dumps({
            "review_id": draft_id, "draft_id": draft_id,
            "reviewer": "fixture-reviewer-B", "reviewer_context": "fixture-review-B",
            "review_mode": "INDEPENDENT_AGENT", "verdict": "PASS",
            "content_digest": digest, "reviewed_at": "2026-01-01T00:00:00Z",
            "findings": [],
        }, ensure_ascii=False, indent=2) + chr(10))
        rows.append({
            "draft_id": draft_id, "draft_kind": kind,
            "draft_digest": digest,
            "review_ref": review_rel,
            "targets": {rel: ("markdown" if rel.endswith(".md") else "json") for rel in rels},
            "target_digests": {
                rel: "sha256:" + hashlib.sha256((root / rel).read_bytes()).hexdigest()
                for rel in rels if (root / rel).is_file()},
            "promoted_at": "2026-01-01T00:00:00Z",
        })
    write(root / "EXECUTION/SEMANTIC_PROMOTIONS.json",
          json.dumps({"schema_version": "1.0", "fixture": True, "promotions": rows},
                     ensure_ascii=False, indent=2) + chr(10))


def write_prd_derivation(root: Path, reviewer: str = "fixture-derivation-reviewer") -> bool:
    """Fixture: write a reviewed derivation for the indexed PRD statements."""
    import derivation as _derivation
    try:
        prd = _derivation.prd_document(root)
        mapping = json.loads((root / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
    except Exception:
        return False
    statements = [s for s in (prd.get("statements") or []) if isinstance(s, dict)]
    gates = [g for g in (mapping.get("acceptance") or []) if isinstance(g, dict)]
    gate_by_case = {}
    for gate in gates:
        aid = str(gate.get("acceptance_id") or gate.get("gate_id") or "")
        gate_by_case[aid] = gate
        for case in gate.get("case_ids") or []:
            gate_by_case[str(case)] = gate
        if gate.get("task_id"):
            gate_by_case.setdefault(str(gate.get("task_id")), gate)
    obligations = []
    exclusions = []
    for index, statement in enumerate(statements, start=1):
        sid = str(statement.get("statement_id") or "")
        text = str(statement.get("text") or "")
        cls = str(statement.get("class") or "MUST").upper()
        # REFERENCE/CONTEXT statements are not obligations; carry them as
        # explicit exclusions so the fixture derivation stays complete.
        if cls not in {"MUST", "SHOULD", "COULD", "DECISION"}:
            exclusions.append({"source_statement_id": sid,
                               "reason": f"{cls} statement is not a behavior obligation",
                               "owner": reviewer})
            continue
        cases = [str(x) for x in (statement.get("case_ids") or []) if str(x)]
        gate = next((gate_by_case.get(c) for c in cases if gate_by_case.get(c)), {})
        aid = str((gate or {}).get("acceptance_id") or (gate or {}).get("gate_id") or "")
        negative = [{"given": "the same request is replayed", "when": text,
                     "then": "the duplicate is rejected or is idempotent"}]
        obligations.append({
            "derivation_id": f"DER-{index:03d}",
            "source_statement_ids": [sid],
            "source_locators": [str(statement.get("source_locator") or "")],
            "class": cls,
            "title": text[:60] or f"DER-{index:03d}",
            "rule": text,
            "type": ("NFR" if re.search(r"\d+\s*(ms|%|SLO)", text) else
                     "PERMISSION" if re.search(r"只能|权限|允许|禁止|管理员", text) else
                     "STATE" if re.search(r"状态|变为|恢复|已", text) else "BEHAVIOR"),
            "actor": "system",
            "object": "order",
            "trigger": text,
            "outcome": text,
            "given": "the package is running with the task fixture",
            "when": text,
            "then": str((gate or {}).get("oracle") or text),
            "negative_cases": negative,
            "negative_na_reason": "",
            "readback": str((gate or {}).get("readback") or "readback"),
            "oracle": str((gate or {}).get("oracle") or text),
            "model_refs": [],
            "task_ids": [str(statement.get("task_id"))] if statement.get("task_id") else [],
            "acceptance_ids": [aid] if aid else [],
            "rationale": "fixture derivation: source clause split into one testable obligation; reviewed by fixture reviewer",
            "confidence": "HIGH",
        })
    doc = {
        "schema_version": "1.0", "kind": "PRD_DERIVATION",
        "prd_index_sha256": _derivation.prd_index_digest(root),
        "status": "REVIEWED",
        "review": {"verdict": "PASS", "reviewer": reviewer},
        "obligations": obligations, "exclusions": exclusions, "questions": [],
        "conflicts": [], "glossary": [],
    }
    # Round-trip through the validator before writing, so a fixture cannot
    # encode a derivation the builder would reject.
    _errors = _derivation.validate(
        root, doc, prd, statements,
        [t for t in (mapping.get("tasks") or []) if isinstance(t, dict)], gates)[2]
    if _errors:
        return False
    (root / "construction/PRD_DERIVATION.json").parent.mkdir(parents=True, exist_ok=True)
    (root / "construction/PRD_DERIVATION.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_semantic_promotions(root)
    return True


def write_compiler_fixture(root: Path, source: str | None = None) -> None:
    """A real build_prd_index -> build_plan -> build_onepack fixture."""
    write_valid_model(root)
    custom_source = source is not None
    source = source or "# P\n\n必须保留退款记录。\n\n系统必须记录支付流水。\n"
    write(root / "docs/prd/PRD.md", source)
    prd_path = root / "docs/prd/PRD.md"
    first = _build_source_index.build_prd_index.build(
        root, prd_path, None, kind="SOURCE_INDEX", meta_key="prd", source_label="PRD")
    sids = [str(s.get("statement_id")) for s in first.get("statements") or []
            if str(s.get("class") or "").upper() == "MUST"]
    if custom_source:
        assert sids, sids
    else:
        assert len(sids) == 2, sids
    write(root / "assign.json", json.dumps({"statements": {
        sid: {"task_id": "T00", "case_ids": [f"A-T00-{i}"]} for i, sid in enumerate(sids, start=1)}},
        ensure_ascii=False) + chr(10))
    raw = _build_source_index.build_prd_index.build(
        root, prd_path, root / "assign.json", kind="SOURCE_INDEX",
        meta_key="prd", source_label="PRD")
    review = {"reviewer": "fixture-reviewer-B", "review_mode": "INDEPENDENT_AGENT",
              "verdict": "PASS", "content_digest": "sha256:" + "0" * 64}
    source_doc = _build_source_index.from_ledger(
        raw, "prd", kind="PRD",
        review_ref="EXECUTION/INTAKE_REVIEWS/R1-prd.json", review=review)
    source_doc["review"]["content_digest"] = _build_source_index.content_digest(source_doc)
    target = _build_source_index.index_path(root, "prd")
    write(target, json.dumps(source_doc, ensure_ascii=False, indent=2) + chr(10))
    write(root / "EXECUTION/SOURCE_REGISTRY.json", json.dumps(
        _source_registry_v6.synthesize(root), ensure_ascii=False, indent=2) + chr(10))
    admit_source_round(root)
    gates = [{"acceptance_id": f"A-T00-{i}", "case_id": f"A-T00-{i}", "task_id": "T00",
              "layer": "TASK_FOCUSED", "command": f"pnpm test {i}", "oracle": f"requirement {i} holds",
              "required_artifacts": ["junit"]} for i in range(1, len(sids) + 1)]
    write(root / "EXECUTION/ACCEPTANCE.json", json.dumps(
        {"schema_version": "1.0", "gates": gates}, ensure_ascii=False, indent=2) + chr(10))
    write(root / "EXECUTION/COVERAGE.json", json.dumps({"schema_version": "1.0", "requirements": [
        {"source_id": sid, "task_id": "T00", "case_ids": [f"A-T00-{i}"]}
        for i, sid in enumerate(sids, start=1)]}, ensure_ascii=False, indent=2) + chr(10))
    write(root / "construction/PLAN_MAPPING.json", json.dumps({
        "package": {"name": "compiler-fixture", "version": "v0.1"},
        "profile": "generic", "hardening": False, "derivation_required": True,
        "runtime_data_policy": {"mode": "REAL_ONLY", "runtime_mock": "FORBIDDEN",
                                "demo_fallback": "FORBIDDEN", "final_commit": "NO_DEMO_RECORDS",
                                "test_fixtures": "TESTS_ONLY_ISOLATED", "seed_data": "REFERENCE_ONLY",
                                "external_unconfigured": "FAIL_CLOSED"},
        "starts": [{"start_id": "START_00", "title": "Pay", "task_ids": ["T00"], "depends_on": []}],
        "tasks": [{"task_id": "T00", "start_id": "START_00", "transaction_id": "capture",
                   "business_object": "order", "depends_on": [],
                   "write_paths": ["src/orders/"], "test_paths": ["tests/orders.spec.ts"],
                   "acceptance_ids": [g["acceptance_id"] for g in gates],
                   "provider_ids": ["pay"], "page_ids": ["checkout"],
                   "journey_ids": ["checkout_flow"],
                   "capability_decision": {"applicability": "REQUIRED",
                                           "host_inventory": ["existing design system"],
                                           "candidates": [], "decision": "NOT_NEEDED",
                                           "reason": "fixture uses existing components and tokens"}}],
        "acceptance": gates,
        "discovery": {"product": {"source": "docs/prd/PRD.md"},
                      "system": {"source": "MODEL/COGNITION.json"},
                      "merged": [{"source_id": sid, "task_id": "T00",
                                  "case_ids": [f"A-T00-{i}"]}
                                 for i, sid in enumerate(sids, start=1)]},
        "delta": {"mode": "GREENFIELD", "baseline": "ABSENT_GREENFIELD"},
    }, ensure_ascii=False, indent=2) + chr(10))
    write(root / "CURRENT_SPEC/contracts/project_truth.md", "# truth\n")
    write(root / "CURRENT_SPEC/README.md", "# contracts\n")
    assert write_prd_derivation(root), "compiler fixture derivation failed validation"
    write_semantic_promotions(root)


def write_source_package(root: Path, mode: str, source_index: bool = True) -> dict:
    """A real source-aware package fixture for PRD_ONLY/TECH_DESIGN_ONLY/DUAL."""
    from_source = mode != "TECH_DESIGN_ONLY"
    tech_source = mode != "PRD_ONLY"
    write_valid_model(root)
    prd = "# P\n\n必须保留退款记录。\n\n系统必须记录支付流水。\n"
    tdd = ("# Technical design\n\n## Storage\n\n必须将 outbox 行与业务写在同一事务内。\n\n"
           "## API\n\n必须按 request key 保证 capture 幂等。\n")
    write(root / "docs/prd/PRD.md", prd)
    write(root / "docs/tdd/TECH_DESIGN.md", tdd)

    def digest(text: str) -> str:
        return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()

    def build_source(sid: str, kind: str, rel: str, assign_rel: str, offset: int = 0):
        """Parse the source twice: ids first, assignments second, then freeze."""
        path = root / rel
        first = _build_source_index.build_prd_index.build(
            root, path, None, kind="SOURCE_INDEX", meta_key=sid, source_label=kind)
        ids = [str(st.get("statement_id")) for st in first.get("statements") or []
               if str(st.get("class") or "").upper() == "MUST"]
        assignments = None
        if ids:
            write(root / assign_rel, json.dumps({"statements": {
                statement_id: {"task_id": "T00", "case_ids": [f"A-T00-{i}"]}
                for i, statement_id in enumerate(ids, start=offset + 1)}}, ensure_ascii=False) + chr(10))
            assignments = root / assign_rel
        raw = _build_source_index.build_prd_index.build(
            root, path, assignments, kind="SOURCE_INDEX", meta_key=sid, source_label=kind)
        review = {
            "reviewer": "fixture-reviewer-B",
            "review_mode": "INDEPENDENT_AGENT",
            "verdict": "PASS",
            "content_digest": "sha256:" + "0" * 64,
        }
        doc = _build_source_index.from_ledger(
            raw, sid, kind=kind,
            review_ref=f"EXECUTION/INTAKE_REVIEWS/R1-{sid}.json", review=review)
        doc["review"]["content_digest"] = _build_source_index.content_digest(doc)
        target = _build_source_index.index_path(root, sid)
        write(target, json.dumps(doc, ensure_ascii=False, indent=2) + chr(10))
        return doc, ids

    prd_ids, td_ids = [], []
    if from_source:
        _, prd_ids = build_source("prd", "PRD", "docs/prd/PRD.md", "passign.json")
    if tech_source:
        _, td_ids = build_source("tech_design", "TECH_DESIGN",
                                 "docs/tdd/TECH_DESIGN.md", "tassign.json",
                                 offset=len(prd_ids))
    if mode == "DUAL":
        bindings = []
        for i in range(min(len(prd_ids), len(td_ids))):
            bindings.append({
                "binding_id": f"B-{i + 1}", "prd_statement_id": prd_ids[i],
                "tech_design_statement_id": td_ids[i], "binding_type": "CONTRACT",
                "rationale": "the technical contract realizes the product clause",
                "reviewer": "fixture-reviewer-B", "xref": "PRD#L / TDD#L",
                "conflict_ref": None})
        write(root / "construction/SOURCE_BINDINGS.json", json.dumps({
            "review": {"verdict": "PASS", "reviewer": "fixture-reviewer-B"},
            "bindings": bindings}, ensure_ascii=False, indent=2) + chr(10))

    all_ids = prd_ids + td_ids
    gates = [{"acceptance_id": f"A-T00-{i}", "case_id": f"A-T00-{i}", "task_id": "T00",
              "layer": "TASK_FOCUSED", "command": f"pnpm test {i}",
              "oracle": f"clause {i} holds", "required_artifacts": ["junit"]}
             for i in range(1, len(all_ids) + 1)]
    write(root / "EXECUTION/ACCEPTANCE.json", json.dumps(
        {"schema_version": "1.0", "gates": gates}, ensure_ascii=False, indent=2) + chr(10))
    write(root / "EXECUTION/COVERAGE.json", json.dumps({"schema_version": "1.0", "requirements": [
        {"source_id": sid, "task_id": "T00", "case_ids": [f"A-T00-{i}"]}
        for i, sid in enumerate(all_ids, start=1)]}, ensure_ascii=False, indent=2) + chr(10))
    discovery = {"merged": [{"source_id": sid, "task_id": "T00", "case_ids": [f"A-T00-{i}"]}
                            for i, sid in enumerate(all_ids, start=1)]}
    if from_source:
        discovery["product"] = {"source": "docs/prd/PRD.md"}
    if tech_source:
        discovery["system"] = {"source": "docs/tdd/TECH_DESIGN.md"}
    else:
        discovery["system"] = {"source": "MODEL/COGNITION.json"}
    write(root / "construction/PLAN_MAPPING.json", json.dumps({
        "package": {"name": f"source-{mode.lower()}", "version": "v0.1"},
        "profile": "generic", "hardening": False,
        "runtime_data_policy": {"mode": "REAL_ONLY", "runtime_mock": "FORBIDDEN",
                                "demo_fallback": "FORBIDDEN", "final_commit": "NO_DEMO_RECORDS",
                                "test_fixtures": "TESTS_ONLY_ISOLATED", "seed_data": "REFERENCE_ONLY",
                                "external_unconfigured": "FAIL_CLOSED"},
        "starts": [{"start_id": "START_00", "title": "Pay", "task_ids": ["T00"],
                    "depends_on": []}],
        "tasks": [{"task_id": "T00", "start_id": "START_00", "transaction_id": "capture",
                   "business_object": "order", "depends_on": [],
                   "write_paths": ["src/orders/"], "test_paths": ["tests/orders.spec.ts"],
                   "acceptance_ids": [g["acceptance_id"] for g in gates],
                   "provider_ids": ["pay"], "page_ids": ["checkout"],
                   "journey_ids": ["checkout_flow"],
                   "e2e_binding": {"mode": "REQUIRED_FOCUSED",
                                   "journey_ids": ["checkout_flow"],
                                   "scenarios": ["api-contract"],
                                   "cases": [{"case_id": gate["acceptance_id"],
                                              "technique": "API_CONTRACT",
                                              "command": gate.get("command"),
                                              "assertion": "fixture API contract stays observable"}
                                             for gate in gates[:1]]},
                   "capability_decision": {"applicability": "REQUIRED",
                                           "host_inventory": ["existing design system"],
                                           "candidates": [], "decision": "NOT_NEEDED",
                                           "reason": "fixture uses existing components and tokens"}}],
        "acceptance": gates, "discovery": discovery,
        "journey_registry": [{"journey_id": "checkout_flow", "priority": "P1",
                              "focused_tasks": ["T00"], "browsers": []}],
        "delta": {"mode": "GREENFIELD", "baseline": "ABSENT_GREENFIELD"},
    }, ensure_ascii=False, indent=2) + chr(10))
    write(root / "CURRENT_SPEC/contracts/project_truth.md", "# truth\n")
    write(root / "CURRENT_SPEC/README.md", "# contracts\n")
    write(root / "EXECUTION/SOURCE_REGISTRY.json", json.dumps(
        _source_registry_v6.synthesize(root), ensure_ascii=False, indent=2) + chr(10))
    admit_source_round(root)
    scope = {"PRD_ONLY": "PRODUCT_ACCEPTANCE", "TECH_DESIGN_ONLY": "TECHNICAL_CONSTRUCTION",
             "DUAL": "FULL"}[mode]
    write_semantic_promotions(root)
    return {"prd": prd_ids, "tech_design": td_ids, "mode": mode, "scope": scope}


def write_v6_chain_package(root: Path, multi_source: bool = False,
                           gate_command: str | None = None) -> dict:
    """A verify-clean v6 package with 2 STARTS and 3 Tasks.

    Everything is compiled from SOURCE_INDEX: no legacy plan, no PRD_INDEX and
    no package-local execution approval. Execution tests use this fixture so
    they exercise the same admission path as a real v6 delivery.
    """
    write_source_package(root, "PRD_ONLY")
    prd = ("# P\n\n必须保留退款记录。\n\n系统必须记录支付流水。\n\n必须支持订单查询。\n")
    write(root / "docs/prd/PRD.md", prd)
    transactions = json.loads((root / "MODEL/transactions.json").read_text(encoding="utf-8"))
    base_tx = transactions["transactions"][0]
    for tx_id in ("capture2", "capture3"):
        row = json.loads(json.dumps(base_tx))
        row["transaction_id"] = tx_id
        transactions["transactions"].append(row)
    write(root / "MODEL/transactions.json", json.dumps(transactions, ensure_ascii=False, indent=2) + chr(10))

    template_root = root / ".chain-template"
    make_chain_package(template_root)
    template = json.loads((template_root / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
    task_templates = {str(t["task_id"]): t for t in template["tasks"]}
    shutil.rmtree(template_root)

    mapping = json.loads((root / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
    mapping["page_na"] = {"checkout": {
        "reason": "API-only chain fixture keeps the modeled page as a reference shape",
        "reviewer": "fixture-reviewer"}}
    mapping["provider_contract"] = [{
        "provider_id": "pay", "client_status": "DISABLED_BY_DESIGN",
        "development_mode": "REAL_CLIENT", "credential_source": "ABSENT",
        "configuration_status": "NOT_CONFIGURED", "production_mode": "DISABLED",
        "runtime_fallback": "FAIL_CLOSED", "mock_in_runtime": False,
        "implementation_task_id": "T00", "contract_test": "tests/t00.spec.ts",
        "disabled_reason": "fixture provider is not enabled",
    }]
    mapping["deployment_contract"] = {
        "applicability": "NOT_APPLICABLE", "reason": "fixture has no runtime host",
        "na_approval": {"reviewer": "fixture-reviewer", "reason": "static fixture only",
                        "evidence": "ONEPACK_PLAN.json"}}
    mapping["shape"] = "API_SERVICE"
    mapping["starts"] = [
        {"start_id": "START_00", "title": "Foundation", "task_ids": ["T00", "T01"],
         "depends_on": [], "regression_scope": [],
         "regression_na_reason": "root START"},
        {"start_id": "START_01", "title": "Booking", "task_ids": ["T02"],
         "depends_on": ["START_00"], "regression_scope": ["START_00"],
         "regression_na_reason": ""},
    ]
    first = _build_source_index.build_prd_index.build(
        root, root / "docs/prd/PRD.md", None, kind="SOURCE_INDEX",
        meta_key="prd", source_label="PRD")
    sids = [str(st.get("statement_id")) for st in first.get("statements") or []
            if str(st.get("class") or "").upper() == "MUST"]
    if len(sids) != 3:
        raise AssertionError(f"v6 chain fixture needs 3 MUST statements, got {sids}")
    task_rows = []
    for task_id, tx_id, dep, start_id, providers, sid in (
            ("T00", "capture", [], "START_00", ["pay"], sids[0]),
            ("T01", "capture2", ["T00"], "START_00", [], sids[1]),
            ("T02", "capture3", ["T01"], "START_01", [], sids[2])):
        row = json.loads(json.dumps(task_templates[task_id]))
        row.update({
            "task_id": task_id, "start_id": start_id, "transaction_id": tx_id,
            "business_object": "order", "depends_on": dep,
            "write_paths": [f"src/{task_id.lower()}/"],
            "test_paths": [f"tests/{task_id.lower()}.spec.ts"],
            "page_ids": [], "journey_ids": [], "ux_journeys": [], "ux_decisions": [],
            "provider_ids": providers, "affected_layers": ["api"],
            "e2e_binding": ({"mode": "REQUIRED_FOCUSED",
                             "journey_ids": ["checkout_flow"],
                             "scenarios": ["api-contract"],
                             "cases": [{"case_id": "A-T00-1",
                                        "technique": "API_CONTRACT",
                                        "command": "pnpm test T00",
                                        "assertion": "fixture API contract stays observable"}]}
                            if task_id == "T00" else
                            {"mode": "NOT_APPLICABLE",
                             "reason": "API-only fixture has no browser journey"}),
            "acceptance_ids": [f"A-{task_id}-1"],
            "source_requirements": [sid],
            "quality_selection": [{
                "technique": "API_CONTRACT", "decision": "REQUIRED",
                "reason": "fixture API task", "trigger": None,
                "case_ids": [f"A-{task_id}-1"]}],
        })
        task_rows.append(row)
    mapping["tasks"] = task_rows
    mapping["acceptance"] = [
        {"acceptance_id": f"A-{task_id}-1", "case_id": f"A-{task_id}-1",
         "task_id": task_id, "layer": "TASK_FOCUSED",
         "command": f"pnpm test {task_id}", "oracle": "works",
         "required_artifacts": ["junit"]}
        for task_id in ("T00", "T01", "T02")]
    mapping["acceptance"] += [
        {"acceptance_id": "A-START-00-INT", "task_id": "T00",
         "task_ids": ["T00", "T01"], "layer": "START_INTEGRATION",
         "command": "pnpm test e2e0",
         "oracle": "T00 capture and T01 auth integrate: the order reads PAID after capture and the auth-denied duplicate is rejected.",
         "required_artifacts": ["junit"]},
        {"acceptance_id": "A-START-01-INT", "task_id": "T02",
         "task_ids": ["T02"], "layer": "START_INTEGRATION",
         "command": "pnpm test e2e1",
         "oracle": "T02 booking integrates: booking reads back the reserved order and the double-book negative is rejected.",
         "required_artifacts": ["junit"]}]
    if gate_command:
        for gate in mapping["acceptance"]:
            if str(gate.get("acceptance_id")) == "A-T00-1":
                gate["command"] = gate_command
    write(root / "assign.json", json.dumps({"statements": {
        sid: {"task_id": ("T00", "T01", "T02")[i],
              "case_ids": [f"A-{('T00', 'T01', 'T02')[i]}-1"]}
        for i, sid in enumerate(sids)}}, ensure_ascii=False) + chr(10))
    raw = _build_source_index.build_prd_index.build(
        root, root / "docs/prd/PRD.md", root / "assign.json",
        kind="SOURCE_INDEX", meta_key="prd", source_label="PRD")
    review = {"reviewer": "fixture-reviewer-B", "review_mode": "INDEPENDENT_AGENT",
              "verdict": "PASS", "content_digest": "sha256:" + "0" * 64}
    doc = _build_source_index.from_ledger(
        raw, "prd", kind="PRD",
        review_ref="EXECUTION/INTAKE_REVIEWS/R1-prd.json", review=review)
    doc["review"]["content_digest"] = _build_source_index.content_digest(doc)
    write(_build_source_index.index_path(root, "prd"),
          json.dumps(doc, ensure_ascii=False, indent=2) + chr(10))
    mapping["coverage"] = [{"source_id": st["statement_id"], "task_id": st["task_id"],
                            "case_ids": st["case_ids"]} for st in doc["statements"]]
    mapping["discovery"]["merged"] = mapping["coverage"]
    api_ids: list[str] = []
    if multi_source:
        # A second reviewed source (API) must keep its own MUST in the plan. It
        # is assigned to an existing Task/case so a dropped statement is
        # observable in coverage, not silently absorbed by the PRD.
        write(root / "docs/api/API.md",
              "# API\n\n接口必须返回订单状态。\n")
        api_raw = _build_source_index.build_prd_index.build(
            root, root / "docs/api/API.md", None, kind="SOURCE_INDEX",
            meta_key="api", source_label="API")
        api_sids = [str(st.get("statement_id")) for st in api_raw.get("statements") or []
                    if str(st.get("class") or "").upper() == "MUST"]
        if len(api_sids) != 1:
            raise AssertionError(f"multi-source fixture needs 1 API MUST, got {api_sids}")
        write(root / "assign-api.json", json.dumps({"statements": {
            api_sids[0]: {"task_id": "T02", "case_ids": ["A-T02-2"]}}},
            ensure_ascii=False) + chr(10))
        api_raw = _build_source_index.build_prd_index.build(
            root, root / "docs/api/API.md", root / "assign-api.json",
            kind="SOURCE_INDEX", meta_key="api", source_label="API")
        api_review = {"reviewer": "fixture-reviewer-C", "review_mode": "INDEPENDENT_AGENT",
                      "verdict": "PASS", "content_digest": "sha256:" + "0" * 64}
        api_doc = _build_source_index.from_ledger(
            api_raw, "api", kind="API",
            review_ref="EXECUTION/INTAKE_REVIEWS/R1-api.json", review=api_review)
        api_doc["review"]["content_digest"] = _build_source_index.content_digest(api_doc)
        write(_build_source_index.index_path(root, "api"),
              json.dumps(api_doc, ensure_ascii=False, indent=2) + chr(10))
        api_ids = [str(st.get("statement_id")) for st in api_doc["statements"]]
        mapping["acceptance"].append({
            "acceptance_id": "A-T02-2", "case_id": "A-T02-2", "task_id": "T02",
            "layer": "TASK_FOCUSED", "command": "pnpm test T02-api",
            "oracle": "API contract returns order state", "required_artifacts": ["junit"]})
        mapping["coverage"].append({"source_id": api_ids[0], "task_id": "T02",
                                    "case_ids": ["A-T02-2"]})
        mapping["discovery"]["merged"].append(
            {"source_id": api_ids[0], "task_id": "T02", "case_ids": ["A-T02-2"]})
    write(root / "construction/PLAN_MAPPING.json",
          json.dumps(mapping, ensure_ascii=False, indent=2) + chr(10))
    applicability = json.loads((root / "MODEL/APPLICABILITY.json").read_text(encoding="utf-8"))
    applicability["review"]["content_digest"] = _model_index.review_digest(root)
    write(root / "MODEL/APPLICABILITY.json",
          json.dumps(applicability, ensure_ascii=False, indent=2) + chr(10))
    run([str(CHECKS / "model_index.py"), "--root", str(root), "--write"])
    write(root / "EXECUTION/SOURCE_REGISTRY.json", json.dumps(
        _source_registry_v6.synthesize(root), ensure_ascii=False, indent=2) + chr(10))
    admit_source_round(root)
    assert write_prd_derivation(root), "v6 chain derivation failed validation"
    write_semantic_promotions(root)
    code, out = run([str(CHECKS / "build_plan.py"), "--root", str(root), "--write"])
    if code != 0:
        raise AssertionError(f"v6 chain fixture build_plan failed: {out[:800]}")
    return {"prd": sids, "api": api_ids, "starts": ["START_00", "START_01"],
            "tasks": ["T00", "T01", "T02"]}


COMMERCE_BROWSER_CASES = (
    ("A-T00-E2E", "E2E_BEHAVIOR", "trace", "receipt shows PAID"),
    ("A-T00-AXE", "A11Y_AUTOMATED", "axe_report", "no serious axe violations"),
    ("A-T00-KEYBOARD", "KEYBOARD_FOCUS", "keyboard_trace",
     "pay reachable and activatable by keyboard"),
    ("A-T00-LAYOUT", "LAYOUT_GEOMETRY", "layout_metrics",
     "primary action inside the mobile viewport"),
    ("A-T00-VISUAL", "VISUAL_PROFESSIONAL_REVIEW", "visual_review",
     "visual review approves the receipt state"),
)


def write_domain_reviews(root: Path, domain_id: str) -> dict:
    """Write finding-level REVIEW_A/B, receipts and the review ledger.

    build_domains deliberately leaves reviews to the two reviewers. This
    fixture writes what a real pair of independent reviewers would: distinct
    contexts/runs/host calls, no findings, and a pack that stays DRAFT because
    implementation evidence does not exist yet.
    """
    pack = root / f"CURRENT_SPEC/domains/{domain_id}"
    manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
    receipts = []
    for label, context, run_id, host_call in (
            ("A", "ctx-domain-a", "run-domain-a", "host-domain-a"),
            ("B", "ctx-domain-b", "run-domain-b", "host-domain-b")):
        write(pack / f"REVIEW_{label}.md",
              f"# REVIEW_{label}\n\nDomain {domain_id} was reviewed against MODEL and plan. "
              "Objects, transactions, permissions and acceptance cases were checked for "
              "readback, negative behavior and one-writer authority. No unresolved contract "
              "item remains; the pack stays DRAFT until construction evidence exists.\n")
        write(pack / f"REVIEW_{label}.json", json.dumps({
            "schema_version": "1.0", "kind": "REVIEW", "domain_id": domain_id,
            "reviewer": f"review-{label.lower()}:{domain_id}",
            "reviewer_context": context,
            "builder": str(manifest.get("builder") or "build_domains.py"),
            "verdict": "PASS_WITH_LIMITATIONS", "legacy_bootstrap": False,
            "content_digest": _audit_domains.pack_content_digest(manifest),
            "receipt": {"receipt_id": f"R-DOMAIN-{label}",
                        "reviewer_context_id": context,
                        "agent_run_id": run_id, "host_call_ref": host_call,
                        "verdict": "APPROVED"},
            "findings": [],
        }, ensure_ascii=False, indent=2) + "\n")
        receipts.append({"receipt_id": f"R-DOMAIN-{label}", "reviewer_role": label,
                         "reviewer_context_id": context, "agent_run_id": run_id,
                         "host_call_ref": host_call, "verdict": "APPROVED"})
    write(pack / "FIX_MAP.json", json.dumps(
        {"schema_version": "1.0", "domain_id": domain_id, "fixes": []},
        ensure_ascii=False, indent=2) + "\n")
    manifest["review_status"] = {
        "status": "REVIEWED_WITH_LIMITATIONS", "REVIEW_A": "PASS_WITH_LIMITATIONS",
        "REVIEW_B": "PASS_WITH_LIMITATIONS", "reviewed": True,
        "builder_self_review": False, "residual_p1": 0,
        "review_refs": ["REVIEW_A.json", "REVIEW_B.json"],
    }
    write(pack / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    write(root / "EXECUTION/RECEIPTS.json", json.dumps(
        {"receipts": receipts}, ensure_ascii=False, indent=2) + "\n")
    write(root / "EXECUTION/DOMAIN_REVIEWS.json", json.dumps({
        "gate_result": "PASS_WITH_LIMITATIONS",
        "domains": [{"domain_id": domain_id, "verdict": "REVIEWED_WITH_LIMITATIONS",
                     "review_a": {"status": "PASS_WITH_LIMITATIONS", "p1_residual": 0},
                     "review_b": {"status": "PASS_WITH_LIMITATIONS", "p1_residual": 0}}],
    }, ensure_ascii=False, indent=2) + "\n")
    return manifest


def write_v6_commerce_package(root: Path) -> dict:
    """H1/H2 fixture: a reviewed commerce v6 package with a reviewed domain pack.

    It carries the full commerce surface the gates demand: a page with an
    eight-state contract and PAGE gate, a P0 journey bound to focused browser
    cases, one shared browser harness, capability/quality decisions, a reviewed
    semantic owner ledger, and a domain pack built from MODEL with independent
    REVIEW_A/B. The package is expected to verify WARN with zero P0/P1, pass
    the deep domain gate, and open START_00 from its exported copy.
    """
    ids = write_v6_chain_package(root)
    mapping = json.loads((root / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
    mapping["profile"] = "commerce"
    mapping["hardening"] = True
    tasks = {t["task_id"]: t for t in mapping["tasks"]}
    t00 = tasks["T00"]
    t00.update({
        "title": "Checkout page",
        "write_paths": ["src/checkout/", "tests/"],
        "test_paths": ["tests/t00.spec.ts", "tests/t00.e2e.spec.ts"],
        "page_ids": ["checkout"],
        "route_ids": ["/checkout"],
        "journey_ids": ["checkout_flow"],
        "affected_layers": ["ui", "web", "api"],
        "impact_profile": {
            "ui_surfaces": ["web"], "interactive_ui_change": True,
            "visual_change": True, "critical_user_journey": True,
            "checkout_or_complex_form": False, "touch": False,
        },
        "capability_decision": {
            "applicability": "REQUIRED",
            "host_inventory": ["ui-consistency", "design-skills"],
            "candidates": [{"candidate_id": "ui-consistency", "source": "host",
                            "selected": True, "reason": "existing page conventions"}],
            "decision": "REUSED_EXISTING",
            "reason": "reuse the host UI conventions and the existing component set",
        },
        "ux_journeys": [{
            "journey_id": "checkout_flow", "entry": "/checkout",
            "entry_source": "MODEL/journeys.json#checkout_flow",
            "steps": ["open checkout", "confirm payment", "read the receipt state"],
            "states": ["loading", "empty", "error", "success", "unknown"],
        }],
        "ux_decisions": [{
            "decision": "one primary pay action; the receipt state is the readback",
            "rationale": "the order is the source of truth and the user must see PAID",
            "route_id": "/checkout", "case_id": "A-T00-1",
        }],
        "design_system_id": "ds-checkout",
        "design_baseline_id": "DB-1",
        "tokens_ref": "MODEL/tokens.json",
        "component_refs": ["PayButton"],
        "e2e_binding": {
            "mode": "REQUIRED_FOCUSED", "owner_task": "T00",
            "scenarios": ["consumer pays and sees the receipt"],
            "journey_ids": ["checkout_flow"],
            "cases": [{
                "case_id": case_id, "technique": technique,
                "browser_project": "chromium",
                "test_path": "tests/t00.e2e.spec.ts",
                "command": "npx playwright test tests/t00.e2e.spec.ts",
                "assertion": assertion,
                "journey_id": "checkout_flow" if technique == "E2E_BEHAVIOR" else "",
                "expected": ({"readback": "order.get",
                              "postcondition": "order state is PAID and the receipt shows it"}
                             if technique == "E2E_BEHAVIOR" else {}),
            } for case_id, technique, _artifact, assertion in COMMERCE_BROWSER_CASES] + [{
                "case_id": "A-T00-API", "technique": "API_CONTRACT",
                "test_path": "tests/t00.api.mjs",
                "command": "node tests/t00.api.mjs",
                "assertion": "capture returns the order in PAID",
            }],
        },
        "quality_selection": [
            {"technique": "E2E_BEHAVIOR", "decision": "REQUIRED",
             "case_ids": ["A-T00-E2E"], "reason": "checkout is a browser journey"},
            {"technique": "A11Y_AUTOMATED", "decision": "REQUIRED",
             "case_ids": ["A-T00-AXE"], "reason": "web page has automated accessibility checks"},
            {"technique": "KEYBOARD_FOCUS", "decision": "REQUIRED",
             "case_ids": ["A-T00-KEYBOARD"], "reason": "pay action must be keyboard reachable"},
            {"technique": "LAYOUT_GEOMETRY", "decision": "REQUIRED",
             "case_ids": ["A-T00-LAYOUT"], "reason": "primary action must stay in the viewport"},
            {"technique": "VISUAL_PROFESSIONAL_REVIEW", "decision": "REQUIRED",
             "case_ids": ["A-T00-VISUAL"], "reason": "receipt state needs professional visual review"},
            {"technique": "BUSINESS_ORACLE", "decision": "REQUIRED",
             "case_ids": ["A-T00-1"], "reason": "order readback is the business oracle"},
            {"technique": "API_CONTRACT", "decision": "REQUIRED",
             "case_ids": ["A-T00-API"], "reason": "checkout calls the order capture API"},
        ],
        "acceptance_ids": list(dict.fromkeys(
            ["A-T00-1"] + [row[0] for row in COMMERCE_BROWSER_CASES] + ["A-T00-API"])),
    })
    base_gate = next(g for g in mapping["acceptance"]
                     if str(g.get("acceptance_id")) == "A-T00-1")
    base_gate.update({"command": "pnpm test tests/t00.spec.ts",
                      "oracle": "order reads PAID after capture",
                      "required_artifacts": ["junit", "business_oracle"]})
    for case_id, _technique, artifact, assertion in COMMERCE_BROWSER_CASES:
        mapping["acceptance"].append({
            "acceptance_id": case_id, "task_id": "T00", "layer": "TASK_FOCUSED",
            "command": "npx playwright test tests/t00.e2e.spec.ts",
            "oracle": assertion, "required_artifacts": ["junit", artifact],
            "browsers": ["chromium"], "browser_project": "chromium",
            "test_path": "tests/t00.e2e.spec.ts",
        })
    mapping["acceptance"].append({
        "acceptance_id": "A-T00-API", "task_id": "T00", "layer": "TASK_FOCUSED",
        "command": "node tests/t00.api.mjs",
        "oracle": "capture returns the order in PAID",
        "required_artifacts": ["junit", "contract_report"]})
    mapping["e2e_harness"] = {
        "applicability": "REQUIRED", "task_id": "T00",
        "runner": "npx playwright test",
        "config_path": "tests/e2e/playwright.config.ts",
        "fixture_namespace": "checkout-e2e",
        "browsers": ["chromium"],
        "cleanup": {"command": "npx playwright test --list", "always": True},
    }
    mapping["journey_registry"] = [{
        "journey_id": "checkout_flow", "title": "Checkout",
        "priority": "P0", "focused_tasks": ["T00"],
        "full_system_task": "", "independent_task": "",
        "browsers": ["chromium"],
    }]
    mapping["delivery_handoffs"] = {"pages": [{
        "page_id": "checkout", "route": "/checkout", "owner_task": "T00",
        "ui_files": ["src/checkout/page.tsx"],
        "api_refs": ["orders.capture"],
        "consumer_tests": ["tests/t00.e2e.spec.ts"],
        "status": "NOT_IMPLEMENTED",
    }]}
    mapping["ux_design_contract"] = {
        "applicability": "REQUIRED",
        "design_inputs": [
            {"input_id": "prd-ux", "kind": "PRD_UX", "source": "docs/prd/PRD.md",
             "source_locator": "docs/prd/PRD.md#L3", "status": "USED",
             "authority": "AUTHORITATIVE"},
            {"input_id": "project-tokens", "kind": "TOKENS",
             "source": "MODEL/tokens.json", "status": "USED",
             "authority": "AUTHORITATIVE"},
            {"input_id": "project-components", "kind": "DESIGN_SYSTEM",
             "source": "MODEL/components.json", "status": "USED",
             "authority": "AUTHORITATIVE"},
            {"input_id": "existing-pages", "kind": "EXISTING_CODE",
             "source": "MODEL/pages.json", "status": "USED", "authority": "EVIDENCE"},
        ],
        "design_system": {
            "design_system_id": "ds-checkout", "tokens_ref": "MODEL/tokens.json",
            "components_ref": "MODEL/components.json",
            "themes": ["light"], "locales": ["zh-CN"],
            "breakpoints": ["mobile", "desktop"], "a11y": "WCAG 2.2 AA",
        },
        "baseline": {"status": "PROPOSED", "baseline_id": "DB-1",
                     "source": "MODEL/pages.json#checkout", "review_role": "UX_DESIGN"},
        "skill_adoption": [{
            "candidate_id": "ui-consistency", "problem_id": "PAGE_CONSISTENCY",
            "source": "host skill", "decision": "REUSE_EXISTING",
            "reason": "the project components and tokens already follow page conventions",
        }],
        "no_external_skill_reason": "the project design system covers this page",
    }
    write(root / "construction/PLAN_MAPPING.json",
          json.dumps(mapping, ensure_ascii=False, indent=2) + "\n")
    write(root / "tests/t00.e2e.spec.ts",
          "import { test, expect } from '@playwright/test';\n"
          "test('checkout shows the receipt', async ({ page }) => {\n"
          "  await page.goto('/checkout');\n"
          "  await expect(page.locator('[data-test=pay]')).toBeVisible();\n"
          "});\n")
    write(root / "tests/t00.api.mjs", "export const contract = 'capture returns PAID';\n")
    write(root / "tests/e2e/playwright.config.ts",
          "import { defineConfig } from '@playwright/test';\n"
          "export default defineConfig({ projects: [{ name: 'chromium' }] });\n")
    journeys_doc = json.loads((root / "MODEL/journeys.json").read_text(encoding="utf-8"))
    for journey in journeys_doc.get("journeys") or []:
        if journey.get("journey_id") == "checkout_flow":
            journey["result_transaction_id"] = "capture"
            journey["result_object_id"] = "order"
            journey["result_postcondition"] = "order state is PAID and the receipt shows it"
    write(root / "MODEL/journeys.json",
          json.dumps(journeys_doc, ensure_ascii=False, indent=2) + "\n")
    applicability = json.loads((root / "MODEL/APPLICABILITY.json").read_text(encoding="utf-8"))
    applicability["profile"] = "commerce"
    applicability["model_decision"] = "REQUIRED"
    write(root / "MODEL/APPLICABILITY.json",
          json.dumps(applicability, ensure_ascii=False, indent=2) + "\n")
    applicability["review"]["content_digest"] = _model_index.review_digest(root)
    write(root / "MODEL/APPLICABILITY.json",
          json.dumps(applicability, ensure_ascii=False, indent=2) + "\n")
    run([str(CHECKS / "model_index.py"), "--root", str(root), "--write"])
    index = json.loads((root / "EXECUTION/SOURCE_INDEX/prd.json").read_text(encoding="utf-8"))
    owners_doc = {
        "schema_version": "1.0", "status": "REVIEWED", "plan_digest": "",
        "entries": [{
            "statement_id": str(statement["statement_id"]),
            "task_id": str(statement["task_id"]),
            "rationale": "The Task owns this business statement and its observable readback.",
            "source_locator": str(statement.get("source_locator") or ""),
        } for statement in index.get("statements") or []],
        "review": {"verdict": "PASS_WITH_LIMITATIONS",
                   "reviewer": "fixture-planner-review",
                   "context": "planner-review-context"},
    }
    # Write the reviewed ledger before the plan is compiled: build_plan derives
    # its semantic_planning receipt from this review, so introducing it after
    # the first compile would make the next build_onepack recompile drift.
    write(root / "EXECUTION/SEMANTIC_OWNERS.json",
          json.dumps(owners_doc, ensure_ascii=False, indent=2) + "\n")
    write_semantic_promotions(root)
    code, out = run([str(CHECKS / "build_plan.py"), "--root", str(root), "--write"])
    if code != 0:
        raise AssertionError(f"commerce build_plan failed: {out[:800]}")
    frozen = json.loads((root / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
    _package_hardening.harden(frozen, root, write=False)
    plan_digest = "sha256:" + hashlib.sha256(
        json.dumps(frozen, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    owners_doc["plan_digest"] = plan_digest
    write(root / "EXECUTION/SEMANTIC_OWNERS.json",
          json.dumps(owners_doc, ensure_ascii=False, indent=2) + "\n")
    write_semantic_promotions(root)
    code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(root), "--write"])
    if code != 0:
        raise AssertionError(f"commerce build_onepack failed: {out[:800]}")
    write(root / "construction/DOMAIN_MAPPING.json", json.dumps({
        "domains": [{
            "domain_id": "orders", "objects": ["order", "payment"],
            "owner_tasks": ["T00", "T01", "T02"],
            "endpoints": [
                {"transaction_id": "capture", "method": "post",
                 "path": "/v1/orders/capture", "owner_task": "T00"},
                {"transaction_id": "capture2", "method": "post",
                 "path": "/v1/orders/capture2", "owner_task": "T01"},
                {"transaction_id": "capture3", "method": "post",
                 "path": "/v1/orders/capture3", "owner_task": "T02"},
            ],
        }],
    }, ensure_ascii=False, indent=2) + "\n")
    code, out = run([str(CHECKS / "build_domains.py"), "--root", str(root), "--write"])
    if code != 0:
        raise AssertionError(f"commerce build_domains failed: {out[:800]}")
    write_domain_reviews(root, "orders")
    write(root / "EXECUTION/OWNERSHIP.json", json.dumps({
        "schema_version": "1.0", "facts": [{
            "fact_id": "orders", "description": "order and payment authority",
            "authority_domain": "orders", "write_authority": ["orders"],
            "projections": [], "consumers": [],
            "conformance_cases": ["A-T00-1"], "invariants": ["one writer"],
            "status": "ACTIVE",
        }],
    }, ensure_ascii=False, indent=2) + "\n")
    for name, cmd in (
            ("integrate_domains", [str(CHECKS / "integrate_domains.py"), "--root", str(root)]),
            ("audit_domains", [str(CHECKS / "audit_domains.py"), "--root", str(root),
                               "--write", "--no-legacy", "--deep"])):
        code, out = run(cmd)
        if code != 0:
            raise AssertionError(f"commerce {name} failed: {out[:800]}")
    gate = json.loads((root / "EXECUTION/DOMAIN_GATE.json").read_text(encoding="utf-8"))
    code, out = run([str(CHECKS / "build_manifest.py"), "--root", str(root)])
    if code != 0:
        raise AssertionError(f"commerce manifest failed: {out[:800]}")
    return {"prd": ids["prd"], "starts": ids["starts"], "tasks": ids["tasks"],
            "domain_gate": gate}


def write_deployment_reviews(root: Path):
    """Create a consistent deployment stage review bundle."""
    plan = json.loads((root / "construction/effective-plan.json").read_text(encoding="utf-8"))
    dep = plan.get("deployment_contract") or {}
    stages = []
    for stage in dep.get("stages") or []:
        sid = str(stage.get("stage_id") or stage.get("id") or "").upper()
        roles = stage.get("review_roles") or []
        reviews = []
        for role in roles:
            key = f"{sid}-{role}".replace("_", "-").lower()
            reviews.append({
                "review_id": f"R-{key}", "stage": sid, "reviewer_role": role,
                "principal_id": f"p-{key}", "session_id": f"s-{key}",
                "context_id": f"c-{key}", "seed_namespace": f"seed-{sid.lower()}",
                "run_id": f"run-{key}", "artifact_digest": "sha256:artifact-1",
                "host_call_ref": f"host-{key}", "verdict": "PASS",
            })
        stages.append({"stage_id": sid, "reviews": reviews, "artifact_digest": "sha256:artifact-1"})
    write(root / "EXECUTION/DEPLOYMENT_REVIEWS.json",
          json.dumps({"schema_version": "1.0", "stages": stages}, ensure_ascii=False, indent=2) + "\n")


def _legacy_fixture_command(cmd, cwd):
    """Test-only: let historical fixtures exercise the run coordinator.

    The shipped onepack refuses legacy execution. Static regression fixtures
    that predate the v6 task-first lifecycle still need to drive those code
    paths, so this harness monkeypatches the boundary only in the fixture
    process. The package CLI itself stays verify/status-only.
    """
    if not cmd:
        return cmd
    script = Path(str(cmd[0])).resolve()
    if script.name == "build_plan.py":
        args0 = [str(x) for x in cmd[1:]]
        root0 = None
        if "--root" in args0:
            i = args0.index("--root")
            if i + 1 < len(args0):
                root0 = Path(args0[i + 1])
        base0 = Path(cwd) if cwd else Path.cwd()
        root0 = root0 if root0 is not None else base0
        if not root0.is_absolute():
            root0 = base0 / root0
        ledger0 = root0 / "EXECUTION/SEMANTIC_PROMOTIONS.json"
        if ledger0.is_file():
            try:
                doc0 = json.loads(ledger0.read_text(encoding="utf-8"))
            except Exception:
                doc0 = {}
            if isinstance(doc0, dict) and doc0.get("fixture") is True:
                write_semantic_promotions(root0)
        return cmd
    if script.name not in {"onepack.py", "build_onepack.py"}:
        return cmd
    args = [str(x) for x in cmd[1:]]
    root = None
    if "--root" in args:
        index = args.index("--root")
        if index + 1 < len(args):
            root = Path(args[index + 1])
    base = Path(cwd) if cwd else Path.cwd()
    if root is None and script != (CHECKS / "onepack.py").resolve() and script.parent.name == "scripts":
        root = script.parent.parent
    root = root if root is not None else base
    if not root.is_absolute():
        root = base / root
    plan_rel = ("ONEPACK_PLAN.json" if script.name == "build_onepack.py"
                else "construction/effective-plan.json")
    plan = json.loads((root / plan_rel).read_text(
        encoding="utf-8")) if (root / plan_rel).is_file() else {}
    if not (isinstance(plan, dict) and plan.get("legacy") is True):
        return cmd
    if script.name == "build_onepack.py":
        wrapper = (
            "import sys; "
            f"sys.path.insert(0, {str(CHECKS)!r}); "
            "import build_onepack; "
            "build_onepack.legacy_build_problem = lambda plan: ''; "
            "sys.argv = ['build_onepack.py'] + sys.argv[1:]; "
            "raise SystemExit(build_onepack.main())")
    else:
        wrapper = (
            "import sys; "
            f"sys.path.insert(0, {str(CHECKS)!r}); "
            "import onepack; "
            "onepack.OnePack.legacy_execution_problem = lambda self, plan, sid: None; "
            "onepack.OnePack.legacy_command_problem = lambda self, command, force=False: None; "
            "sys.argv = ['onepack.py'] + sys.argv[1:]; "
            "raise SystemExit(onepack.main())")
    return ["-c", wrapper, *args]


def run(cmd, cwd=None):
    cmd = _legacy_fixture_command(cmd, cwd)
    p = subprocess.run([sys.executable, "-I", *cmd], cwd=cwd, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return p.returncode, p.stdout


def refresh_effective_digest(doc: dict) -> dict:
    from quality_rules import EFFECTIVE_MUTABLE as mutable
    def strip(value):
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items() if k not in mutable}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value
    import hashlib
    doc["content_digest"] = "sha256:" + hashlib.sha256(
        json.dumps(strip(doc), ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return doc


def pkg_ok(out: str) -> bool:
    try:
        doc = json.loads(out)
    except Exception:
        return False
    counts = doc.get("finding_counts") or {}
    return (doc.get("result") in {"PASS", "WARN"}
            and int(counts.get("P0", 0) or 0) == 0
            and int(counts.get("P1", 0) or 0) == 0)


def has_finding(out: str, code: str, severity: str | None = None) -> bool:
    try:
        doc = json.loads(out)
    except Exception:
        return False
    for finding in doc.get("findings") or []:
        if isinstance(finding, dict) and finding.get("code") == code:
            if severity is None or str(finding.get("severity")).upper() == severity:
                return True
    return False


def write_team_receipts(root: Path, dispositions: bool = True) -> None:
    """Write synthetic independent receipts for the fixture package.

    Fixtures intentionally omit plan fields, so by default the synthetic
    reviewer refutes the deterministic machine findings. Pass
    ``dispositions=False`` to exercise the undispositioned gate.
    """
    plan = json.loads((root / "EXECUTION/AUDIT_PLAN.json").read_text(encoding="utf-8"))
    digest = plan["plan_digest"]
    machine = [f for f in (plan.get("machine_findings") or []) if isinstance(f, dict)]
    for role in plan.get("roles") or []:
        if not role.get("required"):
            continue
        scope = role.get("scope") or {}
        receipt = {
            "schema_version": "2.0", "role": role["role"],
            "reviewer_context": f"fixture-audit-{role['role'].lower()}",
            "principal_id": f"fixture-principal-{role['role'].lower()}",
            "host_call_ref": f"fixture-host-{role['role'].lower()}",
            "reviewed_at": "2026-01-01T00:00:00Z", "plan_digest": digest,
            "plan_semantic_digest": plan.get("plan_semantic_digest"),
            "role_scope_digest": role.get("scope_digest"),
            "reviewed_fact_ids": role.get("fact_ids") or [],
            "reviewed_sections": scope.get("sections") or [],
            "reviewed_statements": scope.get("statements") or [],
            "reviewed_tasks": scope.get("tasks") or [],
            "reviewed_starts": scope.get("starts") or [],
            "reviewed_gates": scope.get("gates") or [],
            "reviewed_journeys": scope.get("journeys") or [],
            "findings": [],
            "dispositions": ([{"code": str(f.get("code") or ""),
                               "where": str(f.get("where") or ""), "decision": "REFUTED",
                               "reason": "fixture package intentionally omits this plan field"}
                              for f in machine] if dispositions else []),
            "verdict": "PASS_WITH_LIMITATIONS",
            "limitations": ["fixture receipt"],
        }
        write(root / role["receipt"], json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")


def refresh_team_audit(root: Path) -> int:
    code, _ = run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(root)])
    if code != 0:
        return code
    write_team_receipts(root)
    code, _ = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(root), "--write"])
    return code


def prepare_run_package(root: Path) -> None:
    """Fixture-only: grant authorization, sync the run-state view, init git."""
    plan = json.loads((root / "construction/effective-plan.json").read_text(encoding="utf-8"))
    digest = plan.get("plan_digest")
    auth = json.loads((root / "EXECUTION/AUTHORIZATION.json").read_text(encoding="utf-8"))
    auth.update({"status": "GRANTED", "authorization_id": "AUTH-RUN", "granted_by": "fixture-owner",
                 "budget": {"limit": 0}, "terminal": "PACKAGE_DELIVERED",
                 "package_digest": digest, "plan_digest": digest,
                 "scope": {"starts": ["START_00"]}})
    write(root / "EXECUTION/AUTHORIZATION.json", json.dumps(auth, ensure_ascii=False, indent=2) + chr(10))
    rs_path = root / "EXECUTION/RUN_STATE.json"
    rs = json.loads(rs_path.read_text(encoding="utf-8"))
    rs["authorization_status"] = "GRANTED"
    write(rs_path, json.dumps(rs, ensure_ascii=False, indent=2) + chr(10))
    run([str(CHECKS / "build_manifest.py"), "--root", str(root)])
    for cmd in (["git", "init"], ["git", "add", "-A"],
                ["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                 "commit", "-m", "fixture base"]):
        subprocess.run(cmd, cwd=root, text=True, capture_output=True)


def write_evidence_plane(root: Path) -> dict:
    """Fixture-only: record Task/START evidence bound to the current RUN candidate.

    The fixture attests synthetic runs; it exercises the coordinator/gate
    contract, not real product execution. Every record uses the RUN candidate
    digest and the committed RUN identity, so hand-edited status cannot close.
    """
    run = json.loads((root / "state/RUN.json").read_text(encoding="utf-8"))
    candidate = str(run["candidate"]["digest"])
    run_id = str(run["run_id"])
    start_id = str(run["start_id"])
    tasks_doc = json.loads((root / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
    member = [t for t in tasks_doc["tasks"] if str(t.get("start_id")) == start_id]
    member_ids = {str(t["task_id"]) for t in member}
    acc_path = root / "EXECUTION/ACCEPTANCE.json"
    acc = json.loads(acc_path.read_text(encoding="utf-8"))
    gates = [g for g in acc.get("gates") or [] if isinstance(g, dict)]
    gate_by = {str(g.get("gate_id")): g for g in gates}
    ev_path = root / "EXECUTION/EVIDENCE_INDEX.json"
    ev_doc = json.loads(ev_path.read_text(encoding="utf-8")) if ev_path.is_file() else {"records": []}
    records = [r for r in ev_doc.get("records") or []
               if isinstance(r, dict) and str(r.get("task_id")) not in member_ids]

    def add(record):
        records.append(record)

    first_evidence = {}
    for task in member:
        tid = str(task["task_id"])
        gate_ids = [str(x) for x in task.get("acceptance_ids") or []]
        first_gate = gate_by.get(gate_ids[0]) if gate_ids else {}
        base_artifacts = list((first_gate or {}).get("required_artifacts") or ["junit"])
        command = str((first_gate or {}).get("command") or f"pnpm test {tid}")
        add({
            "evidence_id": f"EV-{tid}-TDD", "task_id": tid, "case_id": gate_ids[0] if gate_ids else tid,
            "kind": "TDD", "result": "PASS", "candidate_tree": candidate, "source_tree": candidate,
            "run_id": f"tdd-{tid}", "command": command, "exit_code": 0, "assertion_count": 2,
            "artifacts": base_artifacts, "expected": "red then green", "observed": "red failed, green passed",
            "red": {"run_id": f"red-{tid}", "command": command,
                    "assertion": "fails before implementation",
                    "candidate_tree": "sha256:pre-implementation", "test_data": "fixture",
                    "failure_type": "ASSERTION", "failure_message": "expected failure", "exit_code": 1},
            "green": {"run_id": f"green-{tid}", "command": command,
                      "assertion": "passes after implementation",
                      "candidate_tree": candidate, "test_data": "fixture", "exit_code": 0},
            "refactor": {"run_id": f"refactor-{tid}", "command": command,
                         "assertion": "still passes",
                         "candidate_tree": candidate, "test_data": "fixture", "exit_code": 0},
        })
        for gid in gate_ids:
            gate = gate_by.get(gid)
            if not gate:
                continue
            artifacts = list(gate.get("required_artifacts") or ["junit"])
            eid = f"EV-{gid}"
            gate["status"] = "PASS"
            gate["evidence_id"] = eid
            gate["task_ids"] = [str(x) for x in (gate.get("task_ids") or [tid])]
            add({
                "evidence_id": eid, "task_id": tid, "case_id": gid, "result": "PASS",
                "candidate_tree": candidate, "source_tree": candidate,
                "run_id": f"test-{gid}", "command": str(gate.get("command") or f"pnpm test {gid}"),
                "exit_code": 0, "artifacts": artifacts,
                "expected": str(gate.get("oracle") or "pass"), "observed": "passed",
            })
            if tid not in first_evidence:
                first_evidence[tid] = eid
    starts_doc = json.loads((root / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
    start = next((s for s in starts_doc.get("starts") or [] if s.get("start_id") == start_id), None)
    integration_evidence = None
    if isinstance(start, dict):
        int_id = str(start.get("integration_acceptance_id") or "")
        gate = gate_by.get(int_id)
        if gate:
            artifacts = list(gate.get("required_artifacts") or ["junit", "trace"])
            integration_evidence = f"EV-{int_id}"
            gate["status"] = "PASS"
            gate["evidence_id"] = integration_evidence
            gate["task_ids"] = sorted(member_ids)
            add({
                "evidence_id": integration_evidence, "task_id": sorted(member_ids)[0],
                "case_id": int_id, "result": "PASS", "candidate_tree": candidate,
                "source_tree": candidate, "run_id": f"test-{int_id}",
                "command": str(gate.get("command") or f"pnpm test {int_id}"), "exit_code": 0,
                "artifacts": artifacts, "expected": str(gate.get("oracle") or "integration pass"),
                "observed": "passed",
            })
        regression_results = []
        for dep in start.get("regression_scope") or []:
            dep = str(dep)
            eid = f"EV-{dep}-REG"
            add({
                "evidence_id": eid, "task_id": dep,
                "case_id": f"A-{dep}-INT", "result": "PASS",
                "candidate_tree": candidate, "source_tree": candidate,
                "run_id": f"regression-{dep}", "command": f"python3 tests/regression_{dep}.py",
                "exit_code": 0, "artifacts": ["junit"],
                "expected": f"{dep} consumers still pass", "observed": "passed",
                "covers": [f"A-{dep}-INT"],
            })
            regression_results.append({
                "start_id": dep, "result": "PASS", "evidence_refs": [eid],
                "candidate_tree": candidate,
                "reuse_basis": None,
            })
        start.update({
            "stage_review_mode": "REUSE_VALID_TASK_REVIEWS",
            "no_new_stage_risk_reason": "fixture Tasks share one frozen candidate and one integration gate",
            "task_review_refs": [run_id],
            "case_run_refs": [integration_evidence] if integration_evidence else [],
            "regression_results": regression_results,
        })
        write(root / "EXECUTION/STARTS.json", json.dumps(starts_doc, ensure_ascii=False, indent=2) + chr(10))
    write(root / "EXECUTION/ACCEPTANCE.json", json.dumps(acc, ensure_ascii=False, indent=2) + chr(10))
    write(ev_path, json.dumps({"records": records}, ensure_ascii=False, indent=2) + chr(10))
    cov_path = root / "EXECUTION/COVERAGE.json"
    cov = json.loads(cov_path.read_text(encoding="utf-8")) if cov_path.is_file() else {"requirements": []}
    for row in cov.get("requirements") or []:
        if not isinstance(row, dict):
            continue
        tid = str(row.get("task_id") or "")
        if tid in member_ids and first_evidence.get(tid):
            row["coverage"] = "COVERED"
            row["evidence_id"] = first_evidence[tid]
    write(cov_path, json.dumps(cov, ensure_ascii=False, indent=2) + chr(10))
    return {"candidate": candidate, "tasks": sorted(member_ids),
            "integration_evidence": integration_evidence}


def write_task_evidence(root: Path, task_id: str, integration: bool = False) -> None:
    """Fixture-only: record one Task's evidence (and optionally START integration)."""
    run = json.loads((root / "state/RUN.json").read_text(encoding="utf-8"))
    candidate = str(run["candidate"]["digest"])
    tasks_doc = json.loads((root / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
    task = next(t for t in tasks_doc["tasks"] if str(t.get("task_id")) == task_id)
    acc_path = root / "EXECUTION/ACCEPTANCE.json"
    acc = json.loads(acc_path.read_text(encoding="utf-8"))
    gate_by = {str(g.get("gate_id")): g for g in acc.get("gates") or [] if isinstance(g, dict)}
    ev_path = root / "EXECUTION/EVIDENCE_INDEX.json"
    ev_doc = json.loads(ev_path.read_text(encoding="utf-8")) if ev_path.is_file() else {"records": []}
    records = [r for r in ev_doc.get("records") or []
               if isinstance(r, dict) and str(r.get("task_id")) != task_id]
    gate_ids = [str(x) for x in task.get("acceptance_ids") or []]
    first_gate = gate_by.get(gate_ids[0]) if gate_ids else {}
    command = str((first_gate or {}).get("command") or f"pnpm test {task_id}")
    artifacts = list((first_gate or {}).get("required_artifacts") or ["junit"])
    records.append({
        "evidence_id": f"EV-{task_id}-TDD", "task_id": task_id,
        "case_id": gate_ids[0] if gate_ids else task_id,
        "kind": "TDD", "result": "PASS", "candidate_tree": candidate, "source_tree": candidate,
        "run_id": f"tdd-{task_id}", "command": command, "exit_code": 0, "assertion_count": 2,
        "artifacts": artifacts, "expected": "red then green", "observed": "red failed, green passed",
        "red": {"run_id": f"red-{task_id}", "command": command, "assertion": "fails before",
                "candidate_tree": "sha256:pre-implementation", "test_data": "fixture",
                "failure_type": "ASSERTION", "failure_message": "expected failure", "exit_code": 1},
        "green": {"run_id": f"green-{task_id}", "command": command, "assertion": "passes after",
                  "candidate_tree": candidate, "test_data": "fixture", "exit_code": 0},
        "refactor": {"run_id": f"refactor-{task_id}", "command": command, "assertion": "still passes",
                     "candidate_tree": candidate, "test_data": "fixture", "exit_code": 0},
    })
    first_eid = None
    for gid in gate_ids:
        gate = gate_by.get(gid)
        if not gate:
            continue
        arts = list(gate.get("required_artifacts") or ["junit"])
        eid = f"EV-{gid}"
        gate["status"] = "PASS"
        gate["evidence_id"] = eid
        gate["task_ids"] = [str(x) for x in (gate.get("task_ids") or [task_id])]
        records.append({
            "evidence_id": eid, "task_id": task_id, "case_id": gid, "result": "PASS",
            "candidate_tree": candidate, "source_tree": candidate, "run_id": f"test-{gid}",
            "command": str(gate.get("command") or f"pnpm test {gid}"), "exit_code": 0,
            "artifacts": arts, "expected": str(gate.get("oracle") or "pass"), "observed": "passed",
        })
        first_eid = first_eid or eid
    cov_path = root / "EXECUTION/COVERAGE.json"
    cov = json.loads(cov_path.read_text(encoding="utf-8")) if cov_path.is_file() else {"requirements": []}
    for row in cov.get("requirements") or []:
        if isinstance(row, dict) and str(row.get("task_id")) == task_id and first_eid:
            row["coverage"] = "COVERED"
            row["evidence_id"] = first_eid
    if integration:
        starts_doc = json.loads((root / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
        start = next(s for s in starts_doc["starts"] if s.get("start_id") == run["start_id"])
        int_id = str(start.get("integration_acceptance_id") or "")
        gate = gate_by.get(int_id)
        if gate:
            arts = list(gate.get("required_artifacts") or ["junit", "trace"])
            eid = f"EV-{int_id}"
            gate["status"] = "PASS"
            gate["evidence_id"] = eid
            gate["task_ids"] = sorted(str(t.get("task_id")) for t in tasks_doc["tasks"]
                                      if str(t.get("start_id")) == run["start_id"])
            records.append({
                "evidence_id": eid, "task_id": sorted(gate["task_ids"])[0], "case_id": int_id,
                "result": "PASS", "candidate_tree": candidate, "source_tree": candidate,
                "run_id": f"test-{int_id}", "command": str(gate.get("command") or f"pnpm test {int_id}"),
                "exit_code": 0, "artifacts": arts,
                "expected": str(gate.get("oracle") or "integration pass"), "observed": "passed",
            })
            start["case_run_refs"] = [eid]
        regression_results = []
        for dep in start.get("regression_scope") or []:
            dep = str(dep)
            eid = f"EV-{dep}-REG"
            records.append({
                "evidence_id": eid, "task_id": dep, "case_id": f"A-{dep}-INT",
                "result": "PASS", "candidate_tree": candidate, "source_tree": candidate,
                "run_id": f"regression-{dep}", "command": f"python3 tests/regression_{dep}.py",
                "exit_code": 0, "artifacts": ["junit"],
                "expected": f"{dep} consumers still pass", "observed": "passed",
                "covers": [f"A-{dep}-INT"],
            })
            regression_results.append({
                "start_id": dep, "result": "PASS", "evidence_refs": [eid],
                "candidate_tree": candidate, "reuse_basis": None,
            })
        start.update({
            "stage_review_mode": "REUSE_VALID_TASK_REVIEWS",
            "no_new_stage_risk_reason": "fixture Tasks share one frozen candidate and one integration gate",
            "task_review_refs": [run["run_id"]],
            "regression_results": regression_results,
        })
        write(root / "EXECUTION/STARTS.json", json.dumps(starts_doc, ensure_ascii=False, indent=2) + chr(10))
    write(acc_path, json.dumps(acc, ensure_ascii=False, indent=2) + chr(10))
    write(ev_path, json.dumps({"records": records}, ensure_ascii=False, indent=2) + chr(10))
    write(cov_path, json.dumps(cov, ensure_ascii=False, indent=2) + chr(10))


def write_task_first_evidence(root: Path, task_id: str) -> None:
    """Fixture-only: host-shaped records for a Task-first RUN candidate."""
    run_path = root / "state/TASK_RUNS" / f"{task_id}.json"
    run = json.loads(run_path.read_text(encoding="utf-8"))
    candidate = str(run["candidate"]["digest"])
    tasks_doc = json.loads((root / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
    task = next(t for t in tasks_doc["tasks"] if str(t.get("task_id")) == task_id)
    acc_path = root / "EXECUTION/ACCEPTANCE.json"
    acc = json.loads(acc_path.read_text(encoding="utf-8"))
    gates = {str(g.get("gate_id")): g for g in acc.get("gates") or [] if isinstance(g, dict)}
    ev_path = root / "EXECUTION/EVIDENCE_INDEX.json"
    ev = json.loads(ev_path.read_text(encoding="utf-8")) if ev_path.is_file() else {"records": []}
    records = [r for r in ev.get("records") or []
               if isinstance(r, dict) and str(r.get("task_id")) != task_id]
    aids = [str(x) for x in task.get("acceptance_ids") or []]
    first = gates.get(aids[0]) if aids else {}
    command = str((first or {}).get("command") or f"pnpm test {task_id}")
    artifacts = list((first or {}).get("required_artifacts") or ["junit"])
    records.append({
        "evidence_id": f"EV-{task_id}-TDD", "task_id": task_id,
        "case_id": aids[0] if aids else task_id, "kind": "TDD", "result": "PASS",
        "candidate_tree": candidate, "source_tree": candidate,
        "run_id": f"tdd-{task_id}", "command": command, "exit_code": 0, "assertion_count": 2,
        "artifacts": artifacts, "expected": "red then green", "observed": "red failed, green passed",
        "red": {"run_id": f"red-{task_id}", "command": command, "assertion": "fails before",
                "candidate_tree": "sha256:pre-implementation", "test_data": "fixture",
                "failure_type": "ASSERTION", "failure_message": "expected failure", "exit_code": 1},
        "green": {"run_id": f"green-{task_id}", "command": command, "assertion": "passes after",
                  "candidate_tree": candidate, "test_data": "fixture", "exit_code": 0},
        "refactor": {"run_id": f"refactor-{task_id}", "command": command, "assertion": "still passes",
                     "candidate_tree": candidate, "test_data": "fixture", "exit_code": 0},
    })
    first_eid = ""
    for aid in aids:
        gate = gates.get(aid)
        if not gate:
            continue
        gate["status"] = "PASS"
        gate["evidence_id"] = f"EV-{aid}"
        gate["task_ids"] = [str(x) for x in (gate.get("task_ids") or [task_id])]
        records.append({
            "evidence_id": f"EV-{aid}", "task_id": task_id, "case_id": aid, "result": "PASS",
            "candidate_tree": candidate, "source_tree": candidate, "run_id": f"test-{aid}",
            "command": str(gate.get("command") or command), "exit_code": 0,
            "artifacts": list(gate.get("required_artifacts") or artifacts),
            "expected": str(gate.get("oracle") or "pass"), "observed": "passed",
        })
        first_eid = first_eid or f"EV-{aid}"
    cov_path = root / "EXECUTION/COVERAGE.json"
    cov = json.loads(cov_path.read_text(encoding="utf-8")) if cov_path.is_file() else {"requirements": []}
    for row in cov.get("requirements") or []:
        if isinstance(row, dict) and str(row.get("task_id")) == task_id and first_eid:
            row["coverage"] = "COVERED"
            row["evidence_id"] = first_eid
    write(acc_path, json.dumps(acc, ensure_ascii=False, indent=2) + chr(10))
    write(ev_path, json.dumps({"records": records}, ensure_ascii=False, indent=2) + chr(10))
    write(cov_path, json.dumps(cov, ensure_ascii=False, indent=2) + chr(10))


def close_run_with_evidence(root: Path) -> tuple[int, str, list[str]]:
    """Fixture-only: write evidence, mark each Task DONE through the legal entry, close."""
    info = write_evidence_plane(root)
    codes = []
    for tid in info["tasks"]:
        code, out = run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", tid,
                         "--root", str(root), "--write"])
        codes.append(out)
        if code != 0:
            return code, out, codes
    code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(root), "--write"])
    codes.append(out)
    return code, out, codes


def write_package_cognition_receipt(root: Path) -> None:
    """Fixture-only: answer the whole-package brief and record a receipt."""
    import sys as _sys
    _sys.path.insert(0, str(CHECKS))
    import cognition as _cog
    import onepack as _onepack
    contract = json.loads((root / "EXECUTION/COGNITION_CONTRACT.json").read_text(encoding="utf-8"))
    brief = _onepack.OnePack(root).package_brief()
    challenge = _cog.make_challenge(brief, contract, _cog.text_sha(_cog.brief_text(brief)))
    answers = {"challenge_id": challenge["challenge_id"],
               "brief_digest": brief["brief_digest"],
               "brief_sha256": challenge["brief_sha256"],
               "run_id": "fixture-PACKAGE", "agent": "fixture-agent",
               "answers": [{"object_id": o["object_id"],
                            "core_f": next(x["F"] for x in brief["objects"] if x["object_id"] == o["object_id"]),
                            "R": next(x.get("R") or [] for x in brief["objects"] if x["object_id"] == o["object_id"]),
                            "A": next(x.get("A") or [] for x in brief["objects"] if x["object_id"] == o["object_id"]),
                            "S": next(x.get("S") or [] for x in brief["objects"] if x["object_id"] == o["object_id"])}
                           for o in challenge["objects"]]}
    result = _cog.grade_challenge(brief, challenge, answers, contract)
    receipt = _cog.receipt_for_answers(root, brief, challenge, answers, result)
    record = {"schema_version": "1.0", "challenge": challenge, "answers": answers, "grading": result}
    rel = f"state/cognition/package-attest-{challenge['challenge_id']}.json"
    receipt["attestation_path"] = rel
    receipt["attestation_digest"] = _cog.canonical_sha(record)
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(json.dumps(record, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    _cog.append_receipt(root, receipt)


def write_legacy_approval(root: Path) -> None:
    """Fixture-only: grant the host authorization a legacy fixture needs.

    There is no package-local legacy approval file. The fixture writes the same
    external AUTHORIZATION record a v6 package uses, bound to the frozen plan
    digest and START scope.
    """
    plan = json.loads((root / "construction/effective-plan.json").read_text(encoding="utf-8"))
    if plan.get("legacy") is not True:
        return
    starts = [str(s.get("start_id")) for s in plan.get("starts") or [] if isinstance(s, dict)]
    path = root / "EXECUTION/AUTHORIZATION.json"
    auth = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    auth.update({
        "schema_version": "1.0", "authorization_id": "AUTH-LEGACY-FIXTURE",
        "status": "GRANTED", "granted_by": "fixture-host",
        "reason": "fixture exercises an explicitly authorized historical plan",
        "plan_digest": plan.get("plan_digest"),
        "scope": {"starts": starts},
    })
    write(path, json.dumps(auth, ensure_ascii=False, indent=2) + chr(10))
    run_state = root / "EXECUTION/RUN_STATE.json"
    if run_state.is_file():
        state = json.loads(run_state.read_text(encoding="utf-8"))
        state["authorization_status"] = "GRANTED"
        write(run_state, json.dumps(state, ensure_ascii=False, indent=2) + chr(10))


def write_cognition_receipt(root: Path, start_id: str) -> None:
    """Fixture-only: answer the current brief's challenge and record a receipt."""
    import sys as _sys
    _sys.path.insert(0, str(CHECKS))
    import cognition as _cog
    import onepack as _onepack
    contract = json.loads((root / "EXECUTION/COGNITION_CONTRACT.json").read_text(encoding="utf-8"))
    brief = _onepack.OnePack(root).cognition_brief(start_id)
    challenge = _cog.make_challenge(brief, contract, _cog.text_sha(_cog.brief_text(brief)))
    answers = {"challenge_id": challenge["challenge_id"],
               "brief_digest": brief["brief_digest"],
               "brief_sha256": challenge["brief_sha256"],
               "run_id": f"fixture-{start_id}",
               "agent": "fixture-agent",
               "answers": [{"object_id": o["object_id"],
                            "core_f": next(x["F"] for x in brief["objects"] if x["object_id"] == o["object_id"]),
                            "R": next(x.get("R") or [] for x in brief["objects"] if x["object_id"] == o["object_id"]),
                            "A": next(x.get("A") or [] for x in brief["objects"] if x["object_id"] == o["object_id"]),
                            "S": next(x.get("S") or [] for x in brief["objects"] if x["object_id"] == o["object_id"])}
                           for o in challenge["objects"]]}
    result = _cog.grade_challenge(brief, challenge, answers, contract)
    receipt = _cog.receipt_for_answers(root, brief, challenge, answers, result)
    record = {"schema_version": "1.0", "challenge": challenge, "answers": answers, "grading": result}
    rel = f"state/cognition/attest-{challenge['challenge_id']}.json"
    receipt["attestation_path"] = rel
    receipt["attestation_digest"] = _cog.canonical_sha(record)
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(json.dumps(record, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    _cog.append_receipt(root, receipt)


def e2e_model(root):
    write_valid_model(root)
    m = root/'MODEL'
    pages_doc = json.loads((m/'pages.json').read_text())
    for page in pages_doc.get('pages') or []:
        if isinstance(page, dict):
            page.pop('gate', None)
    write(m/'pages.json', json.dumps(pages_doc, ensure_ascii=False, indent=2) + '\n')
    objs = json.loads((m/'objects.json').read_text())
    order = next(o for o in objs['objects'] if o['object_id']=='order')
    order.update({
        'commands':['order.store','order.query','order.recover'],
        'events':['order.stored','order.read','order.recovered'],
        'read_models':['OrderView'],
        'states':['NEW','STORED','FAILED'],
        'invariants':['one owner per order','only the owner can read an order'],
    })
    write(m/'objects.json', json.dumps(objs, ensure_ascii=False, indent=2)+'\n')
    txs = {"schema_version":"1.0","transactions":[
      {"transaction_id":"store_order","title":"Store order","responsibility":"Persist an order for its owner",
       "owner_domain":"orders","objects":["order"],"command":"order.store","readback":"order.get",
       "idempotency":"required","states_before":["NEW"],"states_after":["STORED"],
       "events":["order.stored"],"permissions":["clerk"],"failure_cases":["duplicate store","unauthorized read"]},
      {"transaction_id":"query_orders","title":"Query orders","responsibility":"Read only the caller's orders",
       "owner_domain":"orders","objects":["order"],"command":"order.query","readback":"order.get",
       "idempotency":"optional","states_before":["STORED"],"states_after":["STORED"],
       "events":["order.read"],"permissions":["clerk"],"failure_cases":["cross-tenant read"]},
      {"transaction_id":"recover_order","title":"Recover order","responsibility":"Recover a failed order idempotently",
       "owner_domain":"orders","objects":["order"],"command":"order.recover","readback":"order.get",
       "idempotency":"required","states_before":["FAILED"],"states_after":["STORED"],
       "events":["order.recovered"],"permissions":["clerk"],"failure_cases":["retry after failure","concurrent recovery"]},
    ]}
    write(m/'transactions.json', json.dumps(txs, ensure_ascii=False, indent=2)+'\n')
    roles = json.loads((m/'roles.json').read_text())
    roles['roles'].append({"role_id":"clerk","title":"Clerk","scope":"own tenant orders",
      "can":["store order","query orders","recover order"],"cannot":["read another tenant's order"]})
    write(m/'roles.json', json.dumps(roles, ensure_ascii=False, indent=2)+'\n')
    write(m/'providers.json', json.dumps({"schema_version":"1.0","providers":[]}, ensure_ascii=False, indent=2)+'\n')
    app = json.loads((m/'APPLICABILITY.json').read_text())
    app['sections']['providers'] = {"decision":"N/A","reason":"fixture has no external provider","source_refs":["PRD#1"]}
    app['review'].pop('content_digest', None)
    write(m/'APPLICABILITY.json', json.dumps(app, ensure_ascii=False, indent=2)+'\n')
    journeys_path = m/'journeys.json'
    journeys = json.loads(journeys_path.read_text())
    for row in journeys.get('journeys') or []:
        if str(row.get('journey_id')) == 'checkout_flow':
            row.update(result_transaction_id='query_orders', result_object_id='order',
                       result_postcondition='The observed order status is STORED.')
    write(journeys_path, json.dumps(journeys, ensure_ascii=False, indent=2)+'\n')
    app['review']['content_digest'] = _model_index.review_digest(root)
    write(m/'APPLICABILITY.json', json.dumps(app, ensure_ascii=False, indent=2)+'\n')
    run([str(CHECKS/'model_index.py'),'--root',str(root),'--write'])

def e2e_prd(root):
    write(root/'docs/prd/PRD.md', "# P\n\n必须持久化订单且只允许所有者读取。\n\n必须通过 API 与 UI 读取订单并满足可访问性。\n\n必须幂等恢复失败订单。\n")
    source = root / 'docs/prd/PRD.md'
    first = _build_source_index.build_prd_index.build(
        root, source, None, kind="SOURCE_INDEX", meta_key="prd", source_label="PRD")
    sids = [s['statement_id'] for s in first['statements']]
    assert len(sids) == 3, sids
    pairs = [('T00', 'A-T00-1'), ('T01', 'A-T01-1'), ('T02', 'A-T02-1')]
    write(root/'assign.json', json.dumps({'statements': {
        sid: {'task_id': tid, 'case_ids': [cid]}
        for sid, (tid, cid) in zip(sids, pairs)}}, ensure_ascii=False) + '\n')
    raw = _build_source_index.build_prd_index.build(
        root, source, root/'assign.json', kind="SOURCE_INDEX",
        meta_key="prd", source_label="PRD")
    review = {"reviewer": "fixture-reviewer-B", "review_mode": "INDEPENDENT_AGENT",
              "verdict": "PASS", "content_digest": "sha256:" + "0" * 64}
    doc = _build_source_index.from_ledger(
        raw, "prd", kind="PRD",
        review_ref="EXECUTION/INTAKE_REVIEWS/R1-prd.json", review=review)
    doc["review"]["content_digest"] = _build_source_index.content_digest(doc)
    write(_build_source_index.index_path(root, "prd"),
          json.dumps(doc, ensure_ascii=False, indent=2) + '\n')
    write(root / "EXECUTION/SOURCE_REGISTRY.json", json.dumps(
        _source_registry_v6.synthesize(root), ensure_ascii=False, indent=2) + '\n')
    return sids, pairs


def e2e_case_command(test, tid, case, names):
    artifacts = " ".join(f"evidence/{tid}/{case}/{name}" for name in names)
    return f"python3 tests/run_case.py {test} {artifacts}"


def e2e_gates_doc():
    gates = [
      {"acceptance_id":"A-T00-1","task_id":"T00","layer":"TASK_FOCUSED","test":"tests/store/test_store.py","oracle":"order persists and only its owner reads it","required_artifacts":["junit"]},
      {"acceptance_id":"A-T01-1","task_id":"T01","layer":"TASK_FOCUSED","test":"tests/api/test_api.py","oracle":"API list and HTML page expose only the owner's order","required_artifacts":["junit"]},
      {"acceptance_id":"A-T01-E2E","task_id":"T01","layer":"TASK_FOCUSED","test":"tests/api/test_ui_browser.py","oracle":"owner journey store then read then render succeeds","required_artifacts":["junit"]},
      {"acceptance_id":"A-T01-A11Y","task_id":"T01","layer":"TASK_FOCUSED","test":"scripts/a11y_scan.py","command":"python3 tests/a11y_case.py scripts/a11y_scan.py evidence/T01/A-T01-A11Y/junit evidence/T01/A-T01-A11Y/trace evidence/T01/A-T01-A11Y/axe_report","oracle":"rendered page has labels and aria semantics","required_artifacts":["junit","trace","axe_report"]},
      {"acceptance_id":"A-T01-KEY","task_id":"T01","layer":"TASK_FOCUSED","test":"tests/api/test_ui_browser.py","oracle":"rendered controls are keyboard focusable","required_artifacts":["junit"]},
      {"acceptance_id":"A-T01-LAYOUT","task_id":"T01","layer":"TASK_FOCUSED","test":"tests/api/test_ui_browser.py","oracle":"rendered page declares viewport and bounded layout","required_artifacts":["junit"]},
      {"acceptance_id":"A-T02-1","task_id":"T02","layer":"TASK_FOCUSED","test":"tests/recovery/test_recovery.py","oracle":"failed order recovers idempotently","required_artifacts":["junit"]},
      {"acceptance_id":"A-START_00-INT","task_id":"T00","task_ids":["T00","T01"],"layer":"START_INTEGRATION","test":"tests/api/test_start00_integration.py","oracle":"store, permission, API and UI integrate","required_artifacts":["junit","trace"]},
      {"acceptance_id":"A-START_01-INT","task_id":"T02","task_ids":["T02"],"layer":"START_INTEGRATION","test":"tests/recovery/test_start01_integration.py","oracle":"recovered order is queryable and repeat recovery is idempotent","required_artifacts":["junit","trace"]},
    ]
    expanded = {
        "A-T00-1": ["junit", "business_oracle", "contract_report", "migration_log", "security_report"],
        # UI families belong to the browser cases that render the page; the
        # API/permission case keeps only its own artifacts.
        "A-T01-1": ["junit", "trace", "business_oracle", "contract_report"],
        "A-T01-E2E": ["junit", "trace", "business_oracle", "keyboard_trace", "layout_metrics"],
        "A-T01-A11Y": ["junit", "trace", "axe_report"],
        "A-T01-KEY": ["junit", "trace", "business_oracle", "keyboard_trace", "layout_metrics"],
        "A-T01-LAYOUT": ["junit", "trace", "business_oracle", "keyboard_trace", "layout_metrics"],
        "A-T02-1": ["junit", "contract_report", "concurrency_trace"],
        "A-START_00-INT": ["junit", "trace", "business_oracle", "contract_report", "migration_log", "security_report"],
        "A-START_01-INT": ["junit", "trace", "contract_report", "concurrency_trace"],
    }
    for gate in gates:
        gate["required_artifacts"] = expanded[gate["acceptance_id"]]
        if gate["acceptance_id"] == "A-T01-A11Y":
            gate["command"] = "python3 tests/a11y_case.py scripts/a11y_scan.py evidence/T01/A-T01-A11Y/junit evidence/T01/A-T01-A11Y/trace evidence/T01/A-T01-A11Y/axe_report"
        else:
            gate["command"] = e2e_case_command(gate["test"], gate["task_id"],
                                              gate["acceptance_id"], gate["required_artifacts"])
    return gates

def e2e_mapping(root, sids, pairs, tdd_case_policy="DERIVED_V1"):
    gates = e2e_gates_doc()
    write(root/'EXECUTION/ACCEPTANCE.json', json.dumps({"schema_version":"1.0","gates":gates}, ensure_ascii=False, indent=2)+'\n')
    write(root/'EXECUTION/COVERAGE.json', json.dumps({"schema_version":"1.0","requirements":[
        {"source_id":sid,"task_id":tid,"case_ids":[cid]} for sid,(tid,cid) in zip(sids,pairs)]}, ensure_ascii=False, indent=2)+'\n')
    ui_cases = [
      {"case_id":"A-T01-E2E","journey_id":"checkout_flow","technique":"E2E_BEHAVIOR","test_path":"tests/api/test_ui_browser.py","command":e2e_case_command("tests/api/test_ui_browser.py","T01","A-T01-E2E",["junit","trace","business_oracle","contract_report","keyboard_trace","layout_metrics"]),"browser_project":"chromium","assertion":"owner journey renders in a real browser","expected":{"readback":"order.get","postcondition":"The observed order status is STORED."},"required_artifacts":["junit","trace","business_oracle","contract_report","keyboard_trace","layout_metrics"]},
      {"case_id":"A-T01-A11Y","journey_id":"checkout_flow","technique":"A11Y_AUTOMATED","test_path":"scripts/a11y_scan.py","command":"python3 tests/a11y_case.py scripts/a11y_scan.py evidence/T01/A-T01-A11Y/junit evidence/T01/A-T01-A11Y/trace evidence/T01/A-T01-A11Y/axe_report","browser_project":"chromium","assertion":"labels and aria are present in the rendered page","required_artifacts":["junit","trace","axe_report"]},
      {"case_id":"A-T01-KEY","journey_id":"checkout_flow","technique":"KEYBOARD_FOCUS","test_path":"tests/api/test_ui_browser.py","command":e2e_case_command("tests/api/test_ui_browser.py","T01","A-T01-KEY",["junit","trace","business_oracle","contract_report","keyboard_trace","layout_metrics"]),"browser_project":"chromium","assertion":"controls are keyboard focusable","required_artifacts":["junit","trace","business_oracle","contract_report","keyboard_trace","layout_metrics"]},
      {"case_id":"A-T01-LAYOUT","journey_id":"checkout_flow","technique":"LAYOUT_GEOMETRY","test_path":"tests/api/test_ui_browser.py","command":e2e_case_command("tests/api/test_ui_browser.py","T01","A-T01-LAYOUT",["junit","trace","business_oracle","contract_report","keyboard_trace","layout_metrics"]),"browser_project":"chromium","assertion":"viewport and bounded layout hold in the browser","required_artifacts":["junit","trace","business_oracle","contract_report","keyboard_trace","layout_metrics"]},
    ]
    tasks = [
      {"task_id":"T00","start_id":"START_00","transaction_id":"store_order","business_object":"order","depends_on":[],
       "write_paths":["src/store/","tests/store/"],"test_paths":["tests/store/test_store.py"],"acceptance_ids":["A-T00-1"],"permissions":[],
       "user_jobs":["persist an order safely"],"observable_outcome":"owner stores and reads only their order",
       "read_write_scope":["src/store/","tests/store/"],"acceptance_invariants":["duplicate store rejected","cross-owner read denied","stored order readable"],
       "design_and_architecture_decisions":["SQLite is the local store"],"affected_layers":["api","db","security"],
       "capability_decision":{"applicability":"REQUIRED","host_inventory":["standard library"],"candidates":[],"decision":"NOT_NEEDED","reason":"local SQLite and unittest suffice"},
       "specialist_review_plan":{"security":{"required":True,"reviewer_role":"SECURITY","checklist":["authorization","ownership check","duplicate/replay","fail closed"]}},
       "review_roles":["SECURITY"],
       "external_capability_plan":"N/A: local SQLite","TDD_or_equivalent_check":"RED/GREEN with a real unittest failure",
       "formal_test_plan":["tests/store/test_store.py"],"focused_E2E_or_NA_reason":"API/DB only; no browser surface",
       "regression_risk":"owner read escaped","reviewer_independence":"two independent contexts","environment_permission":"local tempdir",
       "rollback_or_recovery":"delete the temp database","evidence_destination":"evidence/",
       "impact_profile":{"ui_surfaces":[],"interactive_ui_change":False,"visual_change":False,"critical_user_journey":False,"checkout_or_complex_form":False,"touch":False,"zoom_reflow":False,"i18n_rtl":False,"motion":False},
       "e2e_binding":{"mode":"NOT_APPLICABLE","reason":"no browser surface in the store Task"},
       "quality_selection":[{"technique":t,"decision":"REQUIRED","reason":"fixture store behavior","case_ids":["A-T00-1"]}
                            for t in ("API_CONTRACT","DB_MIGRATION","BUSINESS_ORACLE","SECURITY")]},
      {"task_id":"T01","start_id":"START_00","transaction_id":"query_orders","business_object":"order","depends_on":["T00"],
       "write_paths":["src/api/","src/ui/","tests/api/"],"test_paths":["tests/api/test_api.py","tests/api/test_ui_browser.py"],"acceptance_ids":["A-T01-1","A-T01-E2E","A-T01-A11Y","A-T01-KEY","A-T01-LAYOUT"],"permissions":[],
       "page_ids":["checkout"],"journey_ids":["checkout_flow"],"route_ids":["/checkout"],
       "user_jobs":["read own orders through API and page"],"observable_outcome":"owner sees only their order in API and HTML",
       "read_write_scope":["src/api/","src/ui/","tests/api/"],"acceptance_invariants":["cross-owner list empty","HTML contains label/aria/focus/layout","API readback matches store"],
       "design_and_architecture_decisions":["server-rendered HTML with design tokens"],"affected_layers":["api","ui"],
       "capability_decision":{"applicability":"REQUIRED","host_inventory":["existing design system"],"candidates":[],"decision":"NOT_NEEDED","reason":"server-rendered HTML with approved tokens"},
       "external_capability_plan":"N/A: local renderer","TDD_or_equivalent_check":"RED/GREEN with a real unittest failure",
       "formal_test_plan":["tests/api/test_api.py"],"focused_E2E_or_NA_reason":"server-rendered HTML journey is exercised by the API/UI test",
       "regression_risk":"cross-owner read leaked","reviewer_independence":"two independent contexts","environment_permission":"local tempdir",
       "rollback_or_recovery":"delete the temp database","evidence_destination":"evidence/",
       "design_system_id":"DS-1","tokens_ref":"CURRENT_SPEC/tokens.json","component_refs":["OrderList","OrderRow"],"design_baseline_id":"DB-1",
       "impact_profile":{"ui_surfaces":["web"],"interactive_ui_change":True,"visual_change":True,"critical_user_journey":True,"checkout_or_complex_form":False,"touch":False,"zoom_reflow":False,"i18n_rtl":False,"motion":False},
       "e2e_binding":{"mode":"REQUIRED_FOCUSED","owner_task":"T01","scenarios":["store","read","render","a11y","keyboard","layout"],
                      "browser_projects":["chromium"],"journey_ids":["J1"],"cases":ui_cases},
       "ux_journeys":[{"journey_id":"J1","entry":"/checkout","entry_source":"PRD","steps":["store","read","render"],"states":["loading","empty","error","success"]}],
       "ux_decisions":[{"decision_id":"UD-1","decision":"show owner and amount with labels","reason":"PRD","route_id":"/checkout"}],
       "quality_selection":[
         {"technique":"API_CONTRACT","decision":"REQUIRED","reason":"API read","case_ids":["A-T01-1"]},
         {"technique":"E2E_BEHAVIOR","decision":"REQUIRED","reason":"owner journey","case_ids":["A-T01-E2E"]},
         {"technique":"A11Y_AUTOMATED","decision":"REQUIRED","reason":"labels/aria","case_ids":["A-T01-A11Y"]},
         {"technique":"KEYBOARD_FOCUS","decision":"REQUIRED","reason":"focusable controls","case_ids":["A-T01-KEY"]},
         {"technique":"LAYOUT_GEOMETRY","decision":"REQUIRED","reason":"viewport/bounded layout","case_ids":["A-T01-LAYOUT"]},
         {"technique":"VISUAL_PROFESSIONAL_REVIEW","decision":"N/A","reason":"fixture renders HTML text; no pixel review harness","reviewer":"fixture-ux-reviewer","evidence":"docs/ui-skill","case_ids":[]},
         {"technique":"BUSINESS_ORACLE","decision":"REQUIRED","reason":"owner readback","case_ids":["A-T01-E2E"]},
       ]},
      {"task_id":"T02","start_id":"START_01","transaction_id":"recover_order","business_object":"order","depends_on":["T01"],
       "write_paths":["src/recovery/","tests/recovery/"],"test_paths":["tests/recovery/test_recovery.py"],"acceptance_ids":["A-T02-1"],"permissions":[],
       "user_jobs":["recover a failed order safely"],"observable_outcome":"failed order recovers once and stays readable",
       "read_write_scope":["src/recovery/","tests/recovery/"],"acceptance_invariants":["recovery is idempotent","second recovery adds no audit row","recovered order readable"],
       "design_and_architecture_decisions":["recovery uses the same store"],"affected_layers":["api","concurrency"],
       "external_capability_plan":"N/A: local store","TDD_or_equivalent_check":"RED/GREEN with a real unittest failure",
       "formal_test_plan":["tests/recovery/test_recovery.py"],"focused_E2E_or_NA_reason":"API-only recovery; no browser surface",
       "regression_risk":"double recovery duplicated audit","reviewer_independence":"two independent contexts","environment_permission":"local tempdir",
       "rollback_or_recovery":"delete the temp database","evidence_destination":"evidence/",
       "impact_profile":{"ui_surfaces":[],"interactive_ui_change":False,"visual_change":False,"critical_user_journey":False,"checkout_or_complex_form":False,"touch":False,"zoom_reflow":False,"i18n_rtl":False,"motion":False},
       "e2e_binding":{"mode":"NOT_APPLICABLE","reason":"recovery Task has no browser surface"},
       "quality_selection":[{"technique":t,"decision":"REQUIRED","reason":"fixture recovery behavior","case_ids":["A-T02-1"]}
                            for t in ("API_CONTRACT","CONCURRENCY_IDEMPOTENCY")]},
    ]
    starts=[
      {"start_id":"START_00","title":"Store and API","task_ids":["T00","T01"],"depends_on":[],
       "regression_scope":[],"regression_na_reason":"root START","integration_acceptance_id":"A-START_00-INT",
       "gates":["store permission","API/UI readback"],"risk":"medium","out_of_scope":["deployment"],"stage_gates":["store permission","API/UI readback"],"stop_boundary":"STOP after START_00","no_new_stage_risk_reason":"fixture Tasks share one integration gate; no new cross-task consumer risk","integration_journeys":["store -> read -> render"],"shared_contracts":["order schema"],"environments":["local"]},
      {"start_id":"START_01","title":"Recovery","task_ids":["T02"],"depends_on":["START_00"],
       "regression_scope":["START_00"],"integration_acceptance_id":"A-START_01-INT",
       "gates":["recovery idempotency"],"risk":"medium","out_of_scope":["deployment"],"stage_gates":["recovery idempotency"],"stop_boundary":"STOP after START_01","no_new_stage_risk_reason":"fixture recovery Task reuses the store contract; no new cross-task consumer risk","integration_journeys":["fail -> recover -> read"],"shared_contracts":["order schema"],"environments":["local"]},
    ]
    doc={
      "package":{"name":"e2e-fixture","version":"v0.1"},
      "profile":"generic","hardening":True,"per_must_gates":False,"per_must_gates_reason":"fixture focuses on execution, not clause gates","ux_page_gates":False,"ux_page_gates_reason":"fixture has no executable page test","shape":"BACKEND_API_SDK_LIB_CLI",
      "runtime_data_policy":{"mode":"REAL_ONLY","runtime_mock":"FORBIDDEN","demo_fallback":"FORBIDDEN","final_commit":"NO_DEMO_RECORDS","test_fixtures":"TESTS_ONLY_ISOLATED","seed_data":"REFERENCE_ONLY","external_unconfigured":"FAIL_CLOSED"},
      "deployment_contract":{"applicability":"NOT_APPLICABLE","reason":"fixture has no deployable remote surface","absence_evidence":"local Python package; no server, container, store or remote host exists","na_approval":{"reviewer":"fixture-release-reviewer","reason":"fixture exercises contracts, not a deployment","evidence":"docs/ui-skill"}},
      "ux_design_contract":{
        "applicability":"REQUIRED",
        "design_inputs":[{"input_id":"UX-1","kind":"PRD_UX","source":"docs/prd/PRD.md","authority":"AUTHORITATIVE","status":"USED"},
                         {"input_id":"UX-2","kind":"DESIGN_SYSTEM","source":"CURRENT_SPEC/tokens.json","authority":"AUTHORITATIVE","status":"USED"}],
        "design_system":{"design_system_id":"DS-1","tokens_ref":"CURRENT_SPEC/tokens.json","components_ref":"CURRENT_SPEC/components.json",
                         "themes":["light"],"locales":["zh-CN"],"breakpoints":["mobile","desktop"],"a11y":"labels/focus/keyboard/contrast"},
        "baseline":{"baseline_id":"DB-1","status":"PROPOSED","source":"fixture tokens","review_role":"UX_DESIGN"},
        "skill_adoption":[{"candidate_id":"existing-tokens","problem_id":"orders-ui","source":"repo","decision":"REUSE_EXISTING"}],
        "no_external_skill_reason":"existing tokens are sufficient","gaps":["fixture has no pixel renderer"]},
      "delivery_handoffs":{"pages":[{"page_id":"/checkout","route":"/checkout","owner_task":"T01","ui_files":["src/ui/page.py"],"api_refs":["order.query"],"consumer_tests":["tests/api/test_api.py"],"status":"NOT_IMPLEMENTED"}],"sdk":[]},
      "capability_contract":{"host_capabilities":[],"professional_resources":[],"adoption":"N/A: local fixture"},
      "journey_registry":[{"journey_id":"J1","name":"owner order journey","priority":"P0","actor":"clerk","layers":["UI","API"],"browsers":["chromium"],"focused_tasks":["T01"],"full_system_task":None,"independent_task":None,"smoke_ids":[]}],
      "journey_na":{"checkout_flow":{"reason":"fixture model journey is represented by J1 in this package","reviewer":"fixture-reviewer-B"}},
      "e2e_harness":{"applicability":"REQUIRED","task_id":"T01",
                     "runner":"python3 -m pytest tests/api/test_ui_browser.py",
                     "config_path":"tests/e2e/harness.json",
                     "fixture_namespace":"fixture-order","base_url_env":"E2E_BASE_URL",
                     "browsers":["chromium"],
                     "cleanup":{"command":"rm -rf .e2e-fixture","always":True}},
      "starts":starts,"tasks":tasks,"acceptance":gates,
      "discovery":{"product":{"source":"docs/prd/PRD.md"},"system":{"source":"MODEL/COGNITION.json"},
                   "merged":[{"source_id":sid,"task_id":tid,"case_ids":[cid]} for sid,(tid,cid) in zip(sids,pairs)]},
      "delta":{"mode":"GREENFIELD","baseline":"ABSENT_GREENFIELD"},
    }
    if tdd_case_policy:
        doc["tdd_case_policy"] = tdd_case_policy
    else:
        doc.pop("tdd_case_policy", None)
    write(root/'construction/PLAN_MAPPING.json', json.dumps(doc, ensure_ascii=False, indent=2)+'\n')
    write(root/'CURRENT_SPEC/contracts/project_truth.md', '# truth\n')
    write(root/'CURRENT_SPEC/README.md', '# contracts\n')
    write(root/'CURRENT_SPEC/tokens.json', json.dumps({"schema_version":"1.0","tokens":{"color.surface":"#fff","space.4":"16px"}}, ensure_ascii=False, indent=2)+'\n')
    write(root/'CURRENT_SPEC/components.json', json.dumps({"schema_version":"1.0","components":["OrderList","OrderRow"]}, ensure_ascii=False, indent=2)+'\n')
    write(root/'PLAN_DECISIONS.md', '# Plan Decisions\n\n## DEC-001\n- PRD: owner read\n- Decision: server-rendered HTML\n- Acceptance: A-T01-E2E\n')
    write_semantic_promotions(root)
    admit_source_round(root)

E2E_RUN_CASE_SRC = '''import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

root = Path.cwd()
test = sys.argv[1]
artifacts = sys.argv[2:]
proc = subprocess.run([sys.executable, test], cwd=root, capture_output=True, text=True)
nonce = str(time.time_ns())
command = "python3 " + " ".join(sys.argv)
run_payload = {"command": command, "exit_code": proc.returncode,
               "stdout": (proc.stdout or "")[-4000:], "stderr": (proc.stderr or "")[-4000:],
               "nonce": nonce}


def content(name):
    failures = 0 if proc.returncode == 0 else 1
    if name == "junit":
        return ('<testsuite tests="1" failures="%d" errors="0" skipped="0" nonce="%s">'
                '<testcase name="%s-%s"/></testsuite>\\n' % (failures, nonce, Path(test).stem, nonce))
    if name == "business_oracle":
        return json.dumps({"object_id": "order", "postcondition": "owner can read the order",
                           "readback": {"owner": "alice", "visible": True,
                                        "status": "STORED", "nonce": nonce},
                           "run": run_payload}, ensure_ascii=False) + "\\n"
    if name == "contract_report":
        return json.dumps({"contract": "order API", "status": "PASS",
                           "endpoints": ["POST /orders", "GET /orders"],
                           "run": run_payload}, ensure_ascii=False) + "\\n"
    if name == "migration_log":
        return json.dumps({"migration": "orders schema", "result": "PASS", "applied": 1,
                           "run": run_payload}, ensure_ascii=False) + "\\n"
    if name == "security_report":
        return json.dumps({"status": "PASS", "findings": [], "run": run_payload},
                          ensure_ascii=False) + "\\n"
    if name == "keyboard_trace":
        return json.dumps({"status": "PASS", "focus_return": "#trigger",
                           "focus_sequence": ["#first", "#trigger"],
                           "run": run_payload}, ensure_ascii=False) + "\\n"
    if name == "axe_report":
        return json.dumps({
            "testEngine": {"name": "axe-core", "version": "4.10.3"},
            "url": "about:blank",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "violations": [], "passes": [], "incomplete": [], "inapplicable": [],
            "viewport": "1024x768", "state": "fixture",
            "runTags": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
            "run": run_payload}, ensure_ascii=False) + "\\n"
    if name == "trace":
        return json.dumps({"steps": [{"nonce": nonce}], "run": run_payload},
                          ensure_ascii=False) + "\\n"
    if name == "concurrency_trace":
        return json.dumps({
            "status": "PASS", "concurrent_workers": 2, "contended": True,
            "observations": [
                {"attempt": 1, "worker": "w1", "started_at": "2026-01-01T00:00:00Z",
                 "finished_at": "2026-01-01T00:00:01Z", "result": "PASS", "nonce": nonce},
                {"attempt": 2, "worker": "w2", "started_at": "2026-01-01T00:00:00.500Z",
                 "finished_at": "2026-01-01T00:00:01.500Z", "result": "PASS", "nonce": nonce}],
            "run": run_payload}, ensure_ascii=False) + "\\n"
    if name == "recovery_trace":
        return json.dumps({
            "status": "PASS", "failure": {"attempt": 1, "result": "ERROR"},
            "recovery": {"attempt": 2, "result": "PASS", "recovered": True},
            "attempts": [{"attempt": 1, "result": "ERROR"},
                         {"attempt": 2, "result": "PASS"}],
            "run": run_payload}, ensure_ascii=False) + "\\n"
    return json.dumps(dict(run_payload, nonce=nonce), ensure_ascii=False) + "\\n"


for artifact in artifacts:
    path = root / artifact
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content(Path(artifact).name), encoding="utf-8")
sys.stdout.write(proc.stdout or "")
sys.stderr.write(proc.stderr or "")
raise SystemExit(proc.returncode)
'''

E2E_CONFTEST_SRC = '''import json
import time
from datetime import datetime, timezone
from pathlib import Path

root = Path.cwd()


def pytest_sessionfinish(session, exitstatus):
    marker = root / "state/PENDING_ARTIFACTS.json"
    if not marker.is_file():
        return
    try:
        doc = json.loads(marker.read_text(encoding="utf-8"))
    except Exception:
        return
    nonce = str(time.time_ns())
    failures = 0 if int(exitstatus) == 0 else 1
    for artifact in doc.get("artifacts") or []:
        path = root / artifact
        name = Path(artifact).name
        if name == "junit":
            body = ('<testsuite tests="1" failures="%d" errors="0" skipped="0" nonce="%s">'
                    '<testcase name="pytest-%s"/></testsuite>\\n' % (failures, nonce, nonce))
        elif name == "business_oracle":
            body = json.dumps({"object_id": "order", "postcondition": "owner can read the order",
                               "readback": {"owner": "alice", "visible": True, "nonce": nonce}},
                              ensure_ascii=False) + "\\n"
        elif name == "contract_report":
            body = json.dumps({"contract": "order API", "status": "PASS",
                               "endpoints": ["POST /orders", "GET /orders"], "nonce": nonce},
                              ensure_ascii=False) + "\\n"
        elif name == "migration_log":
            body = json.dumps({"migration": "orders schema", "result": "PASS", "applied": 1, "nonce": nonce},
                              ensure_ascii=False) + "\\n"
        elif name == "security_report":
            body = json.dumps({"status": "PASS", "findings": [], "nonce": nonce}, ensure_ascii=False) + "\\n"
        elif name == "keyboard_trace":
            body = json.dumps({"status": "PASS", "focus_return": "#trigger",
                               "focus_sequence": ["#first", "#trigger"], "nonce": nonce},
                              ensure_ascii=False) + "\\n"
        elif name == "axe_report":
            body = json.dumps({
                "testEngine": {"name": "axe-core", "version": "4.10.3"},
                "url": "about:blank", "timestamp": datetime.now(timezone.utc).isoformat(),
                "violations": [], "passes": [], "incomplete": [], "inapplicable": [],
                "viewport": "1024x768", "state": "fixture", "nonce": nonce,
                "runTags": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
            }, ensure_ascii=False) + "\\n"
        elif name == "concurrency_trace":
            body = json.dumps({
                "status": "PASS", "concurrent_workers": 2, "contended": True,
                "observations": [
                    {"attempt": 1, "worker": "w1", "started_at": "2026-01-01T00:00:00Z",
                     "finished_at": "2026-01-01T00:00:01Z", "result": "PASS", "nonce": nonce},
                    {"attempt": 2, "worker": "w2", "started_at": "2026-01-01T00:00:00.500Z",
                     "finished_at": "2026-01-01T00:00:01.500Z", "result": "PASS", "nonce": nonce}],
                "nonce": nonce}, ensure_ascii=False) + "\\n"
        elif name == "recovery_trace":
            body = json.dumps({
                "status": "PASS", "failure": {"attempt": 1, "result": "ERROR"},
                "recovery": {"attempt": 2, "result": "PASS", "recovered": True},
                "attempts": [{"attempt": 1, "result": "ERROR"},
                             {"attempt": 2, "result": "PASS"}],
                "nonce": nonce}, ensure_ascii=False) + "\\n"
        else:
            body = json.dumps({"result": "PASS", "nonce": nonce}, ensure_ascii=False) + "\\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    try:
        marker.unlink()
    except OSError:
        pass
'''

E2E_UI_BROWSER_SRC = '''import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.api.service import OrderAPI
from src.store.db import Store
from src.ui.page import render_orders
from playwright.sync_api import sync_playwright


class BrowserUiTest(unittest.TestCase):
    def test_real_dom(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "orders.sqlite3")
            api = OrderAPI(store)
            api.create("o1", "alice", 42)
            html = render_orders(api.list("alice"))
        with sync_playwright() as p:
            launch_args = {"headless": True}
            for candidate in ("/usr/bin/chromium", "/usr/bin/google-chrome",
                              "/usr/bin/google-chrome-stable"):
                if Path(candidate).is_file():
                    launch_args["executable_path"] = candidate
                    break
            browser = p.chromium.launch(**launch_args)
            page = browser.new_page(viewport={"width": 1024, "height": 768})
            page.set_content(html)
            self.assertTrue(page.get_by_text("Order o1").is_visible())
            self.assertEqual(page.locator("button[aria-label='Open order o1']").count(), 1)
            self.assertGreaterEqual(page.locator("button[tabindex='0']").count(), 1)
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
            browser.close()


if __name__ == "__main__":
    unittest.main()'''

E2E_A11Y_CASE_SRC = '''import json
import subprocess
import sys
from pathlib import Path

root = Path.cwd()
adapter, junit_rel, trace_rel, axe_rel = sys.argv[1:5]
sys.path.insert(0, str(root))
from src.ui.page import render_orders

page = root / "state/a11y-page.html"
page.parent.mkdir(parents=True, exist_ok=True)
page.write_text(render_orders([{"id": "o1", "owner": "alice", "amount": 42}]))
cmd = [sys.executable, adapter, "--out", axe_rel, "--page", str(page),
       "--state", "default", "--viewport", "1024x768",
       "--tags", "wcag2a,wcag2aa,wcag21a,wcag21aa,wcag22aa",
       "--case-id", "A-T01-A11Y"]
proc = subprocess.run(cmd, cwd=root)
for rel, body in (
        (junit_rel, '<testsuite tests="1" failures="%d" errors="0" skipped="0">'
                    '<testcase name="a11y-scan"/></testsuite>\\n' % (0 if proc.returncode == 0 else 1)),
        (trace_rel, json.dumps({"steps": [{"event": "axe.scan", "status":
                     "PASS" if proc.returncode == 0 else "FAIL"}]}, ensure_ascii=False) + "\\n")):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
raise SystemExit(proc.returncode)
'''



def e2e_build(root):
    e2e_model(root); sids,pairs = e2e_prd(root); e2e_mapping(root,sids,pairs)
    map_path = root / "construction/PLAN_MAPPING.json"
    mapping = json.loads(map_path.read_text(encoding="utf-8"))
    mapping["derivation_required"] = True
    write(map_path, json.dumps(mapping, ensure_ascii=False, indent=2) + chr(10))
    assert write_prd_derivation(root), "e2e fixture derivation failed validation"
    write_semantic_promotions(root)
    write(root/'docs/ui-skill', '# UI skill artifact\n')
    write(root/'tests/e2e/harness.json', '{"runner": "playwright", "fixture_namespace": "fixture-order"}\n')
    write(root/'tests/api/test_ui_browser.py', E2E_UI_BROWSER_SRC)
    write(root/'tests/run_case.py', E2E_RUN_CASE_SRC)
    write(root/'tests/conftest.py', E2E_CONFTEST_SRC)
    write(root/'tests/a11y_case.py', E2E_A11Y_CASE_SRC)
    code,out=run([str(CHECKS/'build_plan.py'),'--root',str(root),'--write'])
    if code: return False
    code,out=run([str(CHECKS/'build_onepack.py'),'--root',str(root),'--write'])
    if code: return False
    code,out=run([str(CHECKS/'gspec.py'),'write','--root',str(root)])
    if code: return False
    # team audit after build
    code,out=run([str(CHECKS/'team_audit.py'),'prepare','--root',str(root)])
    if code==0:
        write_team_receipts(root)
        code,out=run([str(CHECKS/'team_audit.py'),'verify','--root',str(root),'--write'])
    return True


def e2e_gate_row(root, case):
    acc=json.loads((root/'EXECUTION/ACCEPTANCE.json').read_text())
    return next((g for g in acc.get('gates') or [] if (g.get('acceptance_id') or g.get('gate_id'))==case), {})

def e2e_prepare_artifacts(root, tid, case):
    """Return the artifact paths; the wrapped test command writes them at run time."""
    gate=e2e_gate_row(root,case)
    names=list(dict.fromkeys(gate.get('required_artifacts') or ['junit']))
    rels=[f'evidence/{tid}/{case}/{name}' for name in names]
    write(root/'state/PENDING_ARTIFACTS.json', json.dumps({"artifacts": rels}) + chr(10))
    return rels

def e2e_artifact_args(rels):
    out=[]
    for rel in rels: out += ['--artifact', rel]
    return out

def e2e_tdd_flow(root, tid, case, test_path, test_src, impl):
    def t(*args):
        return run([str(CHECKS/'onepack.py'), *args, '--root', str(root)])
    codes = {}
    bcode0, bout0 = t('run','task-begin','--task',tid,'--write')
    codes['begin'] = bcode0
    if bcode0:
        codes['error'] = bout0
        return codes
    write(root/test_path, test_src)
    cmd = f"python3 {test_path}"
    arts=e2e_prepare_artifacts(root,tid,case)
    formal_cmd = str(e2e_gate_row(root, case).get("command") or
                     ("python3 tests/run_case.py " + test_path + " " + " ".join(arts)))
    rcode, rout = t('evidence','tdd','--task',tid,'--case',case,'--phase','red','--command',formal_cmd,
                    '--test-file',test_path,'--write')
    codes['red'] = rcode
    if rcode:
        codes['red_out'] = rout
        return codes
    for path, content in impl.items():
        write(root/path, content)
    freeze_code, freeze_out = t('run','task-freeze','--task',tid,'--write')
    codes['freeze'] = freeze_code
    if freeze_code:
        codes['error'] = freeze_out
        return codes
    run_path = root/'state/TASK_RUNS'/f'{tid}.json'
    if not run_path.is_file():
        codes['error'] = f'TASK_RUN_MISSING after begin/freeze for {tid}'
        return codes
    run_doc = json.loads(run_path.read_text())
    candidate = run_doc['candidate']['digest']
    gcode, gout = t('evidence','tdd','--task',tid,'--case',case,'--phase','green','--command',formal_cmd,
                    '--test-file',test_path, *e2e_artifact_args(arts), '--candidate',candidate,
                    '--refactor-reason','No refactor: the fixture implementation is minimal.','--write')
    codes['green'] = gcode
    formal_code, formal_out = t('evidence','run','--task',tid,'--case',case,
                                '--command',formal_cmd, *e2e_artifact_args(arts),
                                '--candidate',candidate,'--write')
    codes['formal'] = formal_code
    if formal_code: print('FORMAL FAIL',tid,formal_out[:1200])
    eff=json.loads((root/'construction/effective-plan.json').read_text())
    task=next(x for x in eff['tasks'] if x['task_id']==tid)
    for aid in task.get('acceptance_ids') or []:
        if aid==case: continue
        gate=e2e_gate_row(root,aid)
        ecart=e2e_prepare_artifacts(root,tid,aid)
        ecode, eout = t('evidence','run','--task',tid,'--case',aid,'--command',gate.get('command') or cmd,
                        *e2e_artifact_args(ecart), '--candidate',candidate,'--write')
        codes['extra:'+aid] = ecode
    if tid == 'T01':
        evdoc = json.loads((root/'EXECUTION/EVIDENCE_INDEX.json').read_text())
        by_case = {}
        for row in evdoc.get('records') or []:
            if row.get('task_id') == tid and row.get('result') == 'PASS':
                by_case[str(row.get('case_id'))] = row.get('evidence_id')
        eff_doc = json.loads((root/'construction/effective-plan.json').read_text())
        gates = {f'G{i}': {'status':'NOT_RUN'} for i in range(13)}
        gates['G6'] = {'status':'AGENT_REVIEWED','reviewer':'ux-agent-g6','reviewer_role':'REVIEWER_AGENT',
                       'candidate_tree':candidate,'task_ids':[tid],
                       'evidence_refs':[by_case.get('A-T01-E2E') or by_case.get('A-T01-1')]}
        gates['G7'] = {'status':'AGENT_REVIEWED','reviewer':'ux-agent-g7','reviewer_role':'REVIEWER_AGENT',
                       'candidate_tree':candidate,'task_ids':[tid],
                       'evidence_refs':[by_case.get('A-T01-A11Y') or by_case.get('A-T01-1')]}
        faces = {f'V{i:02d}': {'status':'NOT_RUN'} for i in range(1,17)}
        faces['V15'] = {'status':'AGENT_REVIEWED','reviewer':'vision-agent-v15','reviewer_role':'VISION_AGENT',
                        'candidate_tree':candidate,'task_ids':[tid],
                        'evidence_refs':[by_case.get('A-T01-KEY') or by_case.get('A-T01-1')]}
        ux = {'schema_version':'1.0','plan_digest':eff_doc.get('plan_digest'),'gates':gates,'visual_faces':faces}
        write(root/'EXECUTION/UX_GATES.json', json.dumps(ux, ensure_ascii=False, indent=2)+'\n')
    revcodes=[]
    for role, reviewer in [('A',f'{tid}-a'),('B',f'{tid}-b')]:
        rcode2, _ = t('run','task-review','--task',tid,'--role',role,'--verdict','PASS',
                      '--reviewer',reviewer,'--summary',f'{role} reviewed the frozen candidate',
                      '--host-call-ref',f'host-{tid}-{role}','--write')
        revcodes.append(rcode2)
    eff_task = next((x for x in json.loads((root/'construction/effective-plan.json').read_text())['tasks']
                     if x['task_id'] == tid), {})
    for role in eff_task.get('review_roles') or []:
        role = str(role)
        if role.upper() in {'A','B'}:
            continue
        plan_row = (eff_task.get('specialist_review_plan') or {}).get(role.lower()) or {}
        args = ['run','task-review','--task',tid,'--role',role,'--verdict','PASS',
                '--reviewer',f'{tid}-{role.lower()}','--summary',f'{role} specialist review',
                '--host-call-ref',f'host-{tid}-{role.lower()}','--write']
        for item in plan_row.get('checklist') or []:
            args += ['--checklist', str(item)]
        rcode2, _ = t(*args)
        revcodes.append(rcode2)
    codes['reviews']=revcodes
    pre_code, pre_out = t('run','task-precommit','--task',tid,'--write')
    if pre_code: print('PRECOMMIT FAIL',tid,pre_out[:1500])
    subprocess.run(['git','add','-A'],cwd=root,capture_output=True)
    subprocess.run(['git','-c','user.email=fixture@example.invalid','-c','user.name=fixture','commit','-m',tid],cwd=root,capture_output=True)
    sha=subprocess.run(['git','rev-parse','HEAD'],cwd=root,text=True,capture_output=True).stdout.strip()
    ccode,cout=t('run','task-commit','--task',tid,'--sha',sha,'--write')
    codes['commit']=ccode
    dcode,dout=t('run','task-done','--task',tid,'--write')
    codes['done']=dcode
    return codes

def e2e_run(root):
    write_chain_plan(root)
    prepare_run_package(root)
    # authorize both STARTs
    auth=json.loads((root/'EXECUTION/AUTHORIZATION.json').read_text())
    auth['scope']={'starts':['START_00','START_01']}
    eff=json.loads((root/'construction/effective-plan.json').read_text())
    auth['package_digest']=eff['plan_digest']; auth['plan_digest']=eff['plan_digest']
    write(root/'EXECUTION/AUTHORIZATION.json', json.dumps(auth, ensure_ascii=False, indent=2)+'\n')
    write_cognition_receipt(root,'START_00')
    write_cognition_receipt(root,'START_01')
    def sx(*args): return run([str(CHECKS/'onepack.py'), *args, '--root', str(root)])
    chain_start_code, chain_start_out = sx('chain', 'start', '--write')
    start00_code,start00_out=sx('start','START_00')
    store = '''import sqlite3

class Store:
    def __init__(self, path):
        self.path = str(path)
        with sqlite3.connect(self.path) as conn:
            conn.execute("create table if not exists orders (id text primary key, owner text not null, amount integer not null, status text not null)")
            conn.execute("create table if not exists audit (id integer primary key autoincrement, order_id text not null, event text not null)")
    def add(self, order_id, owner, amount):
        try:
            with sqlite3.connect(self.path) as conn:
                conn.execute("insert into orders (id, owner, amount, status) values (?, ?, ?, 'STORED')", (order_id, owner, amount))
        except sqlite3.IntegrityError:
            raise ValueError("duplicate order")
    def get(self, order_id, user=None):
        with sqlite3.connect(self.path) as conn:
            row = conn.execute("select id, owner, amount, status from orders where id=?", (order_id,)).fetchone()
        if not row:
            raise KeyError(order_id)
        if user is not None and row[1] != user:
            raise PermissionError("not the owner")
        return {"id": row[0], "owner": row[1], "amount": row[2], "status": row[3]}
    def list_owner(self, owner):
        with sqlite3.connect(self.path) as conn:
            rows = conn.execute("select id, owner, amount, status from orders where owner=? order by id", (owner,)).fetchall()
        return [{"id": r[0], "owner": r[1], "amount": r[2], "status": r[3]} for r in rows]
    def mark_failed(self, order_id):
        with sqlite3.connect(self.path) as conn:
            conn.execute("update orders set status='FAILED' where id=?", (order_id,))
    def set_status(self, order_id, status):
        with sqlite3.connect(self.path) as conn:
            conn.execute("update orders set status=? where id=?", (status, order_id))
    def add_audit(self, order_id, event):
        with sqlite3.connect(self.path) as conn:
            conn.execute("insert into audit (order_id, event) values (?, ?)", (order_id, event))
    def audit_count(self, order_id):
        with sqlite3.connect(self.path) as conn:
            return conn.execute("select count(*) from audit where order_id=?", (order_id,)).fetchone()[0]
'''
    store_test = '''import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.store.db import Store


class StoreTest(unittest.TestCase):
    def test_owner_roundtrip_and_permission(self):
        with tempfile.TemporaryDirectory() as td:
            db = Store(Path(td) / "orders.sqlite3")
            db.add("o1", "alice", 42)
            self.assertEqual(db.get("o1", user="alice")["amount"], 42)
            with self.assertRaises(PermissionError):
                db.get("o1", user="bob")

    def test_duplicate_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            db = Store(Path(td) / "orders.sqlite3")
            db.add("o1", "alice", 42)
            with self.assertRaises(ValueError):
                db.add("o1", "alice", 42)


if __name__ == "__main__":
    unittest.main()
'''
    api = '''from src.store.db import Store


class OrderAPI:
    def __init__(self, store):
        self.store = store

    def create(self, order_id, owner, amount):
        self.store.add(order_id, owner, amount)

    def list(self, user):
        return self.store.list_owner(user)
'''
    page = '''def render_orders(rows):
    items = "".join(
        f'<tr><td><label for="order-{r["id"]}">Order {r["id"]}</label></td>'
        f'<td>{r["owner"]}</td><td>{r["amount"]}</td>'
        f'<td><button tabindex="0" aria-label="Open order {r["id"]}">Open</button></td></tr>'
        for r in rows
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Orders</title>'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<style>body{max-width:960px;margin:0 auto}</style></head><body>'
        '<h1>Orders</h1><table><tbody>' + items + '</tbody></table></body></html>'
    )
'''
    api_test = '''import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.store.db import Store
from src.api.service import OrderAPI
from src.ui.page import render_orders


class ApiUiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "orders.sqlite3")
        self.api = OrderAPI(self.store)
        self.api.create("o1", "alice", 42)

    def tearDown(self):
        self.tmp.cleanup()

    def test_owner_list_and_permission(self):
        self.assertEqual(self.api.list("alice")[0]["id"], "o1")
        self.assertEqual(self.api.list("bob"), [])

    def test_html_accessibility_keyboard_layout(self):
        html = render_orders(self.api.list("alice"))
        self.assertIn("Order o1", html)
        self.assertIn('aria-label="Open order o1"', html)
        self.assertIn('tabindex="0"', html)
        self.assertIn('name="viewport"', html)
        self.assertIn("max-width", html)


if __name__ == "__main__":
    unittest.main()
'''
    ui_browser = E2E_UI_BROWSER_SRC
    int00 = '''import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.store.db import Store
from src.api.service import OrderAPI
from src.ui.page import render_orders


class Start00Test(unittest.TestCase):
    def test_store_api_ui_integration(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "orders.sqlite3")
            api = OrderAPI(store)
            api.create("o1", "alice", 42)
            html = render_orders(api.list("alice"))
            self.assertIn("o1", html)
            self.assertEqual(api.list("bob"), [])
            with self.assertRaises(PermissionError):
                store.get("o1", user="bob")


if __name__ == "__main__":
    unittest.main()
'''
    recovery = '''def recover(store, order_id):
    order = store.get(order_id)
    if order["status"] == "FAILED":
        store.set_status(order_id, "STORED")
        store.add_audit(order_id, "recovered")
    return store.get(order_id)
'''
    rec_test = '''import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.store.db import Store
from src.recovery.recovery import recover


class RecoveryTest(unittest.TestCase):
    def test_recovery_is_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "orders.sqlite3")
            store.add("o1", "alice", 42)
            store.mark_failed("o1")
            recover(store, "o1")
            self.assertEqual(store.get("o1", user="alice")["status"], "STORED")
            recover(store, "o1")
            self.assertEqual(store.audit_count("o1"), 1)


if __name__ == "__main__":
    unittest.main()
'''
    int01 = '''import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.store.db import Store
from src.api.service import OrderAPI
from src.recovery.recovery import recover


class Start01Test(unittest.TestCase):
    def test_recovered_order_is_queryable_once(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "orders.sqlite3")
            api = OrderAPI(store)
            api.create("o1", "alice", 42)
            store.mark_failed("o1")
            recover(store, "o1")
            recover(store, "o1")
            self.assertEqual(api.list("alice")[0]["status"], "STORED")
            self.assertEqual(store.audit_count("o1"), 1)


if __name__ == "__main__":
    unittest.main()
'''
    c0=e2e_tdd_flow(root,'T00','A-T00-1','tests/store/test_store.py',store_test,{'src/store/db.py':store})
    c1=e2e_tdd_flow(root,'T01','A-T01-1','tests/api/test_api.py',api_test,
                {'src/api/service.py':api,'src/ui/page.py':page,'tests/api/test_ui_browser.py':ui_browser,'tests/api/test_start00_integration.py':int00})
    # START_00 integration
    def t(*args): return run([str(CHECKS/'onepack.py'), *args, '--root', str(root)])
    tree=subprocess.run(['git','rev-parse','HEAD^{tree}'],cwd=root,text=True,capture_output=True).stdout.strip()
    int_arts=e2e_prepare_artifacts(root,'T00','A-START_00-INT')
    int00_cmd=str(e2e_gate_row(root,'A-START_00-INT').get('command'))
    int00_code,int00_out=t('evidence','run','--task','T00','--case','A-START_00-INT','--command',int00_cmd,
                 *e2e_artifact_args(int_arts), '--candidate',tree,'--write')
    close00_code,close00_out=t('run','close','--start','START_00','--write')
    start01_code,start01_out=sx('start','START_01')
    c2=e2e_tdd_flow(root,'T02','A-T02-1','tests/recovery/test_recovery.py',rec_test,
                {'src/recovery/recovery.py':recovery,'tests/recovery/test_start01_integration.py':int01})
    tree=subprocess.run(['git','rev-parse','HEAD^{tree}'],cwd=root,text=True,capture_output=True).stdout.strip()
    int_arts=e2e_prepare_artifacts(root,'T02','A-START_01-INT')
    int01_cmd=str(e2e_gate_row(root,'A-START_01-INT').get('command'))
    int01_code,int01_out=t('evidence','run','--task','T02','--case','A-START_01-INT','--command',int01_cmd,
                 *e2e_artifact_args(int_arts), '--candidate',tree,'--write')
    # START_01 changes the recovery/store contract, so START_00's consumers
    # must be re-run on this candidate; a prior CLOSED_DONE alone is not enough.
    reg_arts=e2e_prepare_artifacts(root,'T00','A-START_00-INT')
    reg_cmd=str(e2e_gate_row(root,'A-START_00-INT').get('command'))
    reg_code,reg_out=t('evidence','run','--task','T00','--case','A-START_00-INT',
                       '--regression','START_00','--command',reg_cmd,*e2e_artifact_args(reg_arts),
                       '--candidate',tree,'--write')
    # No ledger write here: the public evidence command must register the
    # current START's regression link itself, and close must read that link.
    close01_code,close01_out=t('run','close','--start','START_01','--write')
    code,out=t('verify')
    result = {"T00": c0, "T01": c1, "T02": c2,
              "int00": int00_code, "close00": close00_code,
              "int01": int01_code, "close01": close01_code,
              "reg01": reg_code,
              "verify": code, "verify_out": out,
              "int00_out": int00_out, "close00_out": close00_out,
              "int01_out": int01_out, "close01_out": close01_out,
              "start00": start00_code, "start01": start01_code,
              "chain_start": chain_start_code,
              "start00_out": start00_out, "start01_out": start01_out,
              "chain_start_out": chain_start_out}
    return result


def tdd_v525_probes(results):
    """P0-1/P0-2 probes: lossless projection, legacy OFF, case derivation, cap."""
    import package_hardening as _ph

    with tempfile.TemporaryDirectory() as td:
        base = Path(td) / "tdd-v525-projection"
        make_chain_package(base)
        plan_path = base / "ONEPACK_PLAN.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["tdd_case_policy"] = "DERIVED_V1"
        gate = next(g for g in plan["acceptance"] if g["acceptance_id"] == "A-T00-1")
        gate.update({
            "negative": ["duplicate store id -> 409"],
            "db_assertions": ["one row per order", "audit event written"],
            "readback": "store.get(o1)",
            "expected_http": [200, 409],
            "expected_errors": ["DUPLICATE", "FORBIDDEN"],
            "fixtures": ["store-v1"],
            "replay": ["same idempotency key returns the persisted response"],
            "concurrency": ["two writers, one row"],
            "ledger_assertions": ["audit count == 1"],
            "provider_failure": ["provider timeout is retried once"],
            "statement_ids": ["REQ-1", "REQ-2"],
            "operation_ids": ["store.add"],
            "layers": ["U", "I", "E"],
        })
        write(plan_path, json.dumps(plan, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(base), "--write"])
        acc = json.loads((base / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8")) \
            if (base / "EXECUTION/ACCEPTANCE.json").is_file() else {}
        row = next((g for g in acc.get("gates") or []
                    if str(g.get("gate_id") or g.get("acceptance_id")) == "A-T00-1"), {})
        capsule = (base / "construction/tasks/T00.md").read_text(encoding="utf-8") \
            if (base / "construction/tasks/T00.md").is_file() else ""
        matrix = json.loads((base / "EXECUTION/TEST_MATRIX.json").read_text(encoding="utf-8")) \
            if (base / "EXECUTION/TEST_MATRIX.json").is_file() else {}
        projected_fields = ("negative", "db_assertions", "readback", "expected_http",
                            "expected_errors", "fixtures", "replay", "concurrency",
                            "ledger_assertions", "provider_failure", "statement_ids",
                            "operation_ids", "layers")
        projected_missing = [f for f in projected_fields if row.get(f) != gate.get(f)]
        projection_ok = (code == 0 and not projected_missing
                         and "tdd cases:" in capsule
                         and "## TDD behavior cases" in capsule
                         and "  - db_assertions:" in capsule
                         and "  - ledger_assertions:" in capsule
                         and matrix.get("policy") == "DERIVED_V1"
                         and any(str(c.get("case_id")) for c in matrix.get("cases") or []))
        results.append({"step": "tdd:projection-preserved",
                        "status": "PASS" if projection_ok else "FAIL",
                        "detail": f"code={code} missing={projected_missing} "
                                  f"gate={ {k: row.get(k) for k in projected_fields} } "
                                  f"matrix={len(matrix.get('cases') or [])} out={out[:500]}"})

        # TDD OFF changes case derivation, not the business contract: structured
        # acceptance fields still project, but no derived TDD matrix/capsule is
        # added.
        legacy = Path(td) / "tdd-v525-legacy-off"
        make_chain_package(legacy)
        lpath = legacy / "ONEPACK_PLAN.json"
        lplan = json.loads(lpath.read_text(encoding="utf-8"))
        lgate = next(g for g in lplan["acceptance"] if g["acceptance_id"] == "A-T00-1")
        lgate["negative"] = ["legacy must not project this"]
        lgate["db_assertions"] = ["legacy must not project this"]
        write(lpath, json.dumps(lplan, ensure_ascii=False, indent=2) + chr(10))
        lcode, lout = run([str(CHECKS / "build_onepack.py"), "--root", str(legacy), "--write"])
        lacc = json.loads((legacy / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8")) \
            if (legacy / "EXECUTION/ACCEPTANCE.json").is_file() else {}
        lrow = next((g for g in lacc.get("gates") or []
                     if str(g.get("gate_id") or g.get("acceptance_id")) == "A-T00-1"), {})
        lcap = (legacy / "construction/tasks/T00.md").read_text(encoding="utf-8") \
            if (legacy / "construction/tasks/T00.md").is_file() else ""
        legacy_ok = (lcode == 0
                     and lrow.get("negative") == ["legacy must not project this"]
                     and lrow.get("db_assertions") == ["legacy must not project this"]
                     and not (legacy / "EXECUTION/TEST_MATRIX.json").is_file()
                     and "  - negative:" not in lcap and "  - db_assertions:" not in lcap)
        results.append({"step": "tdd:projection-legacy-off",
                        "status": "PASS" if legacy_ok else "FAIL",
                        "detail": f"code={lcode} row_keys={sorted(lrow)[:12]} matrix_exists={(legacy / 'EXECUTION/TEST_MATRIX.json').is_file()} capsule_lines={len(lcap.splitlines())} out={lout[:300]}"})

        # Baseline is a real end-to-end evidence phase on the v6 source chain,
        # not only a helper unit test.
        baseline_root = Path(td) / "tdd-baseline-e2e"
        baseline_root.mkdir()
        write_v6_chain_package(baseline_root)
        base_mapping_path = baseline_root / "construction/PLAN_MAPPING.json"
        base_mapping = json.loads(base_mapping_path.read_text(encoding="utf-8"))
        baseline_selector = "tests/t00.spec.ts::test_baseline"
        for gate in base_mapping.get("acceptance") or []:
            if str(gate.get("acceptance_id") or "") == "A-T00-1":
                gate["command"] = f"pnpm test T00 {baseline_selector}"
        write(base_mapping_path, json.dumps(base_mapping, ensure_ascii=False, indent=2) + chr(10))
        write(baseline_root / "tests/t00.spec.ts",
              'test("test_baseline", () => { expect(true); expect(1).toBe(1); });' + chr(10))
        bin_dir = baseline_root / "bin"
        bin_dir.mkdir()
        pnpm = bin_dir / "pnpm"
        pnpm.write_text(
            "#!/bin/sh\ncat > baseline.xml <<'EOF'\n"
            '<testsuite tests="1" failures="0" errors="0" skipped="0">'
            '<testcase name="test_baseline" file="tests/t00.spec.ts"/></testsuite>\n'
            "EOF\necho \"1 passed\"\nexit 0\n", encoding="utf-8")
        pnpm.chmod(0o755)
        bcode1, _ = run([str(CHECKS / "build_plan.py"), "--root", str(baseline_root), "--write"])
        bcode2, _ = run([str(CHECKS / "build_onepack.py"), "--root", str(baseline_root), "--write"])
        bgspec, _ = run([str(CHECKS / "gspec.py"), "write", "--root", str(baseline_root)])
        baudit = refresh_team_audit(baseline_root)
        prepare_run_package(baseline_root)
        write_cognition_receipt(baseline_root, "START_00")
        bbcode, _ = run([str(CHECKS / "onepack.py"), "run", "task-begin", "--task", "T00",
                         "--root", str(baseline_root), "--write"])
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = str(bin_dir) + os.pathsep + old_path
        try:
            bcode, bout = run([str(CHECKS / "onepack.py"), "evidence", "tdd", "--task", "T00",
                               "--case", "A-T00-1", "--phase", "baseline",
                               "--command", f"pnpm test T00 {baseline_selector}",
                               "--test-file", "tests/t00.spec.ts",
                               "--test-node", baseline_selector,
                               "--junit", "baseline.xml", "--artifact", "baseline.xml",
                               "--baseline-reason", "baseline suite passes before the change",
                               "--root", str(baseline_root), "--write"])
        finally:
            os.environ["PATH"] = old_path
        baseline_states = sorted((baseline_root / "state/TDD/T00").glob("*.json")) \
            if (baseline_root / "state/TDD/T00").is_dir() else []
        baseline_ok = (bcode1 == 0 and bcode2 == 0 and baudit == 0 and bbcode == 0
                       and bcode == 0 and "BASELINE_VERIFIED" in bout
                       and bool(baseline_states)
                       and any("baseline" in json.loads(p.read_text(encoding="utf-8"))
                               for p in baseline_states))
        results.append({"step": "tdd:baseline-end-to-end",
                        "status": "PASS" if baseline_ok else "FAIL",
                        "detail": f"build={bcode1}/{bcode2} audit={baudit} begin={bbcode} "
                                  f"baseline={bcode} states={len(baseline_states)} "
                                  f"out={bout[:400]}"})

        # F1: a real REFACTOR changes implementation after GREEN, promotes the
        # refactored tree to the task candidate, and keeps GREEN bound to the
        # pre-refactor candidate through the explicit green_candidate chain.
        refactor_root = Path(td) / "tdd-refactor-e2e"
        refactor_root.mkdir()
        refactor_cmd = "pnpm test T00 tests/t00.spec.ts::test_refactor"
        refactor_ok = False
        refactor_detail = ""
        try:
            write_v6_chain_package(refactor_root, gate_command=refactor_cmd)
            r_build, _ = run([str(CHECKS / "build_onepack.py"), "--root", str(refactor_root), "--write"])
            r_gspec, _ = run([str(CHECKS / "gspec.py"), "write", "--root", str(refactor_root)])
            r_audit = refresh_team_audit(refactor_root)
            prepare_run_package(refactor_root)
            write_cognition_receipt(refactor_root, "START_00")
            r_begin, _ = run([str(CHECKS / "onepack.py"), "run", "task-begin", "--task", "T00",
                              "--root", str(refactor_root), "--write"])
            r_bin = Path(td) / "refactor-bin"
            r_bin.mkdir()
            r_pnpm = r_bin / "pnpm"
            r_pnpm.write_text(
                "#!/bin/sh\nmkdir -p evidence/T00\n"
                "if [ -f src/t00/impl.txt ]; then\n"
                "printf '%s\\n' '<testsuite tests=\"1\" failures=\"0\" errors=\"0\" skipped=\"0\">"
                "<!-- run '\"$$\"' --><testcase name=\"test_refactor\" file=\"tests/t00.spec.ts\"/>"
                "</testsuite>' > evidence/T00/t00.xml\n"
                "echo \"1 passed\"; exit 0\n"
                "else\n"
                "cat > evidence/T00/t00.xml <<'EOF'\n"
                "<testsuite tests=\"1\" failures=\"1\" errors=\"0\" skipped=\"0\">"
                "<testcase name=\"test_refactor\" file=\"tests/t00.spec.ts\">"
                "<failure type=\"AssertionError\" message=\"expected implementation\"/>"
                "</testcase></testsuite>\n"
                "EOF\necho \"1 failed\"; exit 1\nfi\n", encoding="utf-8")
            r_pnpm.chmod(0o755)
            write(refactor_root / "tests/t00.spec.ts",
                  'test("test_refactor", () => { expect(impl()).toBe(true); '
                  'expect(1).toBe(1); });\n')
            write(refactor_root / "evidence/T00/.keep", "")
            r_env = dict(os.environ)
            r_env["PATH"] = str(r_bin) + os.pathsep + r_env.get("PATH", "")
            r_args = [str(CHECKS / "onepack.py"), "evidence", "tdd", "--task", "T00",
                      "--case", "A-T00-1", "--command", refactor_cmd,
                      "--test-file", "tests/t00.spec.ts",
                      "--test-node", "tests/t00.spec.ts::test_refactor",
                      "--junit", "evidence/T00/t00.xml",
                      "--artifact", "evidence/T00/t00.xml",
                      "--root", str(refactor_root), "--write"]
            red = subprocess.run([sys.executable, "-I", *r_args, "--phase", "red"],
                                 text=True, capture_output=True, env=r_env)
            write(refactor_root / "src/t00/impl.txt", "v1\n")
            freeze, freeze_out = run([str(CHECKS / "onepack.py"), "run", "task-freeze",
                                      "--task", "T00", "--root", str(refactor_root), "--write"])
            green = subprocess.run([sys.executable, "-I", *r_args, "--phase", "green"],
                                   text=True, capture_output=True, env=r_env)
            write(refactor_root / "src/t00/impl.txt", "v2 refactored\n")
            refactor = subprocess.run([sys.executable, "-I", *r_args, "--phase", "refactor"],
                                      text=True, capture_output=True, env=r_env)
            task_run = json.loads((refactor_root / "state/TASK_RUNS/T00.json").read_text(
                encoding="utf-8"))
            tdd_state = next(iter(sorted((refactor_root / "state/TDD/T00").glob("*.json"))), None)
            state_doc = json.loads(tdd_state.read_text(encoding="utf-8")) if tdd_state else {}
            ref = state_doc.get("refactor") if isinstance(state_doc.get("refactor"), dict) else {}
            stored_green = state_doc.get("green") if isinstance(state_doc.get("green"), dict) else {}
            moved = (task_run.get("refactor_candidate") or {})
            refactor_ok = (red.returncode == 0 and green.returncode == 0
                           and freeze == 0 and refactor.returncode == 0
                           and "REFACTOR_VERIFIED" in refactor.stdout
                           and str(ref.get("green_candidate")) == str(stored_green.get("candidate_tree"))
                           and str(ref.get("candidate_tree")) == str(moved.get("to"))
                           and str(moved.get("from")) == str(stored_green.get("candidate_tree"))
                           and str(moved.get("to")) != str(moved.get("from")))
            refactor_detail = (f"red={red.returncode} green={green.returncode} freeze={freeze} "
                               f"refactor={refactor.returncode} moved={moved} "
                               f"out={refactor.stdout[:300]}")
        except Exception as exc:  # noqa: BLE001
            refactor_detail = f"{type(exc).__name__}: {exc}"
        results.append({"step": "tdd:real-refactor-candidate-update",
                        "status": "PASS" if refactor_ok else "FAIL",
                        "detail": refactor_detail})

        # F4: a COMMITTED Task behind HEAD recovers when a later Task committed
        # other paths, and fails closed when its own paths changed.
        f4root = Path(td) / "committed-behind-head"
        f4root.mkdir()
        write(f4root / "construction/effective-plan.json", json.dumps({
            "schema": "ONEPACK",
            "starts": [{"start_id": "START_00", "task_ids": ["T00"]}],
            "tasks": [{"task_id": "T00", "start_id": "START_00",
                       "write_paths": ["src/t00/"], "test_paths": ["tests/t00/"]}],
        }, ensure_ascii=False) + chr(10))
        write(f4root / "src/t00/a.txt", "a\n")
        write(f4root / "tests/t00/t.txt", "t\n")
        git_env = dict(os.environ)
        git_env.update({"GIT_AUTHOR_NAME": "fixture", "GIT_AUTHOR_EMAIL": "f@example.invalid",
                        "GIT_COMMITTER_NAME": "fixture", "GIT_COMMITTER_EMAIL": "f@example.invalid"})
        def git(*args):
            return subprocess.run(["git", *args], cwd=f4root, text=True,
                                  capture_output=True, env=git_env)
        git("init")
        git("add", "-A")
        git("commit", "-m", "task T00")
        first = git("rev-parse", "HEAD").stdout.strip()
        write(f4root / "src/t01/b.txt", "b\n")
        git("add", "-A")
        git("commit", "-m", "task T01")
        head2 = git("rev-parse", "HEAD").stdout.strip()
        op = _onepack.OnePack(f4root)
        recover_ok = op._commit_superseded_safe("T00", first, head2) is True
        write(f4root / "src/t00/a.txt", "a changed\n")
        git("add", "-A")
        git("commit", "-m", "later touch")
        head3 = git("rev-parse", "HEAD").stdout.strip()
        recover_blocked = op._commit_superseded_safe("T00", first, head3) is False
        results.append({"step": "lifecycle:committed-behind-head",
                        "status": "PASS" if recover_ok and recover_blocked else "FAIL",
                        "detail": f"recover={recover_ok} blocked_after_own_path_change={recover_blocked} "
                                  f"commits={first[:8]}..{head2[:8]}..{head3[:8]}"})

        # A projection regression must fail the build, not drop test design.
        import build_onepack as _bo
        psource = [{"acceptance_id": "A-T00-1", "negative": ["duplicate"],
                    "db_assertions": ["one row"]}]
        pbroken = [{"gate_id": "A-T00-1", "negative": ["duplicate"],
                    "db_assertions": []}]
        pcomplete = [{"gate_id": "A-T00-1", "negative": ["duplicate"],
                      "db_assertions": ["one row"]}]
        ploss = _bo.projection_losses(psource, pbroken)
        pclean = _bo.projection_losses(psource, pcomplete)
        projection_negative_ok = (any("ACCEPTANCE_PROJECTION_LOSS" in e
                                      and "db_assertions" in e for e in ploss)
                                  and not pclean)
        results.append({"step": "tdd:projection-negative",
                        "status": "PASS" if projection_negative_ok else "FAIL",
                        "detail": f"loss={ploss} clean={pclean}"})

        # A freshly compiled non-legacy plan defaults to ENFORCE with no manual
        # injection: the compiler writes the policy, build_onepack derives
        # cases, writes TEST_MATRIX and renders the Task capsule table.
        fbase = Path(td) / "tdd-v525-default-policy"
        fbase.mkdir()
        e2e_model(fbase)
        fsids, fpairs = e2e_prd(fbase)
        e2e_mapping(fbase, fsids, fpairs, tdd_case_policy=None)
        fplan_code, fplan_out = run([str(CHECKS / "build_plan.py"), "--root", str(fbase), "--write"])
        fraw = json.loads((fbase / "ONEPACK_PLAN.json").read_text(encoding="utf-8")) \
            if (fbase / "ONEPACK_PLAN.json").is_file() else {}
        fcode, fout = run([str(CHECKS / "build_onepack.py"), "--root", str(fbase), "--write"])
        feff = json.loads((fbase / "construction/effective-plan.json").read_text(encoding="utf-8")) \
            if (fbase / "construction/effective-plan.json").is_file() else {}
        fmatrix = json.loads((fbase / "EXECUTION/TEST_MATRIX.json").read_text(encoding="utf-8")) \
            if (fbase / "EXECUTION/TEST_MATRIX.json").is_file() else {}
        ftask_cases = {str(t.get("task_id")): [str(c) for c in (t.get("tdd_cases") or [])]
                       for t in feff.get("tasks") or []}
        fcapsule = (fbase / "construction/tasks/T01.md").read_text(encoding="utf-8") \
            if (fbase / "construction/tasks/T01.md").is_file() else ""
        # Prove build() consumes the projection guard, not just the helper.
        _orig_projection = _bo.projection_losses
        _bo.projection_losses = lambda _src, _built: ["ACCEPTANCE_PROJECTION_LOSS: wiring-probe"]
        try:
            fbuilt_errors = _bo.build(fbase, json.loads(
                (fbase / "ONEPACK_PLAN.json").read_text(encoding="utf-8")), write=False)
        finally:
            _bo.projection_losses = _orig_projection
        projection_wired = any("wiring-probe" in e for e in fbuilt_errors)
        default_ok = (fplan_code == 0 and fcode == 0
                      and fraw.get("tdd_case_policy") == "ENFORCE"
                      and feff.get("tdd_case_policy") == "ENFORCE"
                      and bool(ftask_cases.get("T01"))
                      and fmatrix.get("policy") == "ENFORCE"
                      and len(fmatrix.get("cases") or []) == sum(len(v) for v in ftask_cases.values())
                      and "tdd cases:" in fcapsule
                      and "## TDD behavior cases" in fcapsule
                      and projection_wired)
        results.append({"step": "tdd:default-policy",
                        "status": "PASS" if default_ok else "FAIL",
                        "detail": f"build_plan={fplan_code}/{fraw.get('tdd_case_policy')} "
                                  f"build_onepack={fcode}/{feff.get('tdd_case_policy')} "
                                  f"cases={ftask_cases} matrix={fmatrix.get('policy')}/"
                                  f"{len(fmatrix.get('cases') or [])} "
                                  f"capsule={'tdd cases:' in fcapsule} out={fplan_out[:200]}{fout[:300]}"})

        fmatrix_ids = {str(c.get("case_id")) for c in fmatrix.get("cases") or []}
        fall_ids = {cid for ids in ftask_cases.values() for cid in ids}
        matrix_capsule_ok = (fmatrix_ids == fall_ids
                             and len(fmatrix.get("cases") or []) == len(fall_ids)
                             and all(cid in fcapsule for cid in ftask_cases.get("T01") or []))
        results.append({"step": "tdd:matrix-capsule",
                        "status": "PASS" if matrix_capsule_ok else "FAIL",
                        "detail": f"matrix={sorted(fmatrix_ids)[:8]} cases={sorted(fall_ids)[:8]} "
                                  f"capsule={ {cid: cid in fcapsule for cid in ftask_cases.get('T01') or []} }"})

        # A successful build must pass an immediate --check (same skill version).
        ridem_code, ridem_out = run(
            [str(CHECKS / "build_onepack.py"), "--root", str(fbase), "--check"])
        results.append({"step": "tdd:rebuild-idempotent",
                        "status": "PASS" if ridem_code == 0 else "FAIL",
                        "detail": f"code={ridem_code} out={ridem_out[:500]}"})

        # Editing only effective-plan/TASKS policy must be caught by plan binding.
        dbind = Path(td) / "tdd-v525-policy-downgrade"
        shutil.copytree(fbase, dbind)
        deff_path = dbind / "construction/effective-plan.json"
        deff = json.loads(deff_path.read_text(encoding="utf-8"))
        dt = next(t for t in deff.get("tasks") or [] if t.get("task_id") == "T00")
        dt["tdd_case_policy"] = "DERIVED_V1"
        deff["content_digest"] = _bo.content_digest(deff)
        write(deff_path, json.dumps(deff, ensure_ascii=False, indent=2) + chr(10))
        dtasks_path = dbind / "EXECUTION/TASKS.json"
        dtasks = json.loads(dtasks_path.read_text(encoding="utf-8"))
        for row in dtasks.get("tasks") or []:
            if isinstance(row, dict) and str(row.get("task_id")) == "T00":
                row["tdd_case_policy"] = "DERIVED_V1"
        write(dtasks_path, json.dumps(dtasks, ensure_ascii=False, indent=2) + chr(10))
        dcode, dout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(dbind)])
        results.append({"step": "tdd:policy-downgrade",
                        "status": "PASS" if dcode != 0 and "PLAN_CONTENT_DRIFT: T00.tdd_case_policy" in dout else "FAIL",
                        "detail": f"code={dcode} out={dout[:600]}"})

        # An old compiler without source_index_digests must not report every
        # source as changed; it already bound the PRD index via prd_index_sha256.
        osrc = Path(td) / "tdd-v525-old-source-index"
        shutil.copytree(fbase, osrc)
        oraw_path = osrc / "ONEPACK_PLAN.json"
        oraw = json.loads(oraw_path.read_text(encoding="utf-8"))
        (oraw.get("compiler") or {}).pop("source_index_digests", None)
        write(oraw_path, json.dumps(oraw, ensure_ascii=False, indent=2) + chr(10))
        ocode, oout = run([str(CHECKS / "build_onepack.py"), "--root", str(osrc), "--check"])
        results.append({"step": "tdd:old-source-index",
                        "status": "PASS" if "PLAN_SOURCE_INDEX_CHANGED" not in oout else "FAIL",
                        "detail": f"code={ocode} out={oout[:500]}"})

        cap_exc_plan = {"tasks": [{"task_id": "T00", "tdd_cases_overflow": ["X"]}],
                        "tdd_case_cap_exception": {"T00": {"reason": "pilot",
                                                          "reviewer": "independent-a"}}}
        cap_no_exc = {"tasks": [{"task_id": "T00", "tdd_cases_overflow": ["X"]}]}
        results.append({"step": "tdd:cap-exception",
                        "status": "PASS" if not _bo.tdd_cap_errors(cap_exc_plan, "ENFORCE")
                                  and _bo.tdd_cap_errors(cap_no_exc, "ENFORCE") else "FAIL",
                        "detail": f"with={_bo.tdd_cap_errors(cap_exc_plan, 'ENFORCE')} "
                                  f"without={_bo.tdd_cap_errors(cap_no_exc, 'ENFORCE')}"})
        page_ids_ok = (_ph.page_gate_id("P-BOOK") == "PAGE-P-BOOK"
                       and _ph.page_gate_id("PAGE-P-BOOK") == "PAGE-P-BOOK"
                       and _ph.page_gate_id("checkout") == "PAGE-P-checkout")
        results.append({"step": "generator:page-gate-id",
                        "status": "PASS" if page_ids_ok else "FAIL",
                        "detail": f"P-BOOK={_ph.page_gate_id('P-BOOK')} "
                                  f"checkout={_ph.page_gate_id('checkout')}"})
        m_ids_ok = (bool(_ph._M_GATE.match("A-T1-M-deadbeef"))
                    and bool(_ph._M_GATE.match("A-T1-M1"))
                    and not _ph._M_GATE.match("A-T1-X1"))
        results.append({"step": "generator:m-gate-id",
                        "status": "PASS" if m_ids_ok else "FAIL",
                        "detail": "M gate regex"})
        perm_py = _ph.permission_test_path({"task_id": "T1", "test_paths": ["tests/x.py"]})
        perm_ts = _ph.permission_test_path({"task_id": "T2", "test_paths": ["tests/x.spec.ts"]})
        results.append({"step": "generator:permission-language",
                        "status": "PASS" if perm_py.endswith("_test.py")
                                  and perm_ts.endswith(".spec.ts") else "FAIL",
                        "detail": f"py={perm_py} ts={perm_ts}"})

        # A rejected rebuild must not rewrite the source plan, and a plan
        # without a policy must stay OFF instead of being elevated.
        rbase = Path(td) / "tdd-v525-rejected-rebuild"
        shutil.copytree(fbase, rbase)
        rplan_path = rbase / "ONEPACK_PLAN.json"
        rraw = json.loads(rplan_path.read_text(encoding="utf-8"))
        rraw.pop("tdd_case_policy", None)
        write(rplan_path, json.dumps(rraw, ensure_ascii=False, indent=2) + chr(10))
        rbefore = rplan_path.read_bytes()
        rcode, rout = run([str(CHECKS / "build_onepack.py"), "--root", str(rbase), "--write"])
        rafter = rplan_path.read_bytes()
        rafter_doc = json.loads(rafter.decode("utf-8"))
        rejected_ok = (rcode != 0 and rbefore == rafter
                       and not rafter_doc.get("tdd_case_policy"))
        results.append({"step": "tdd:rejected-rebuild-no-write",
                        "status": "PASS" if rejected_ok else "FAIL",
                        "detail": f"code={rcode} unchanged={rbefore == rafter} "
                                  f"policy={rafter_doc.get('tdd_case_policy')} out={rout[:400]}"})

        pdrift = Path(td) / "tdd-v525-tasks-policy-drift"
        shutil.copytree(fbase, pdrift)
        ptdoc = json.loads((pdrift / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for row in ptdoc.get("tasks") or []:
            if isinstance(row, dict) and str(row.get("task_id")) == "T00":
                row.pop("tdd_case_policy", None)
                row.pop("tdd_cases", None)
                row.pop("test_matrix", None)
        write(pdrift / "EXECUTION/TASKS.json",
              json.dumps(ptdoc, ensure_ascii=False, indent=2) + chr(10))
        pv_code, pv_out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(pdrift)])
        drift_ok = "TASK_PLAN_FIELD_DRIFT" in pv_out and "tdd_case_policy" in pv_out
        results.append({"step": "tdd:tasks-policy-drift",
                        "status": "PASS" if drift_ok else "FAIL",
                        "detail": f"code={pv_code} out={pv_out[:500]}"})

        # ENFORCE must turn cap overflow into a build error; DERIVED keeps it a warning.
        cap_plan2 = {"tasks": [{"task_id": "T00", "tdd_cases_overflow": ["X"]}]}
        cap_enforce = _bo.tdd_cap_errors(cap_plan2, "ENFORCE")
        cap_shadow = _bo.tdd_cap_errors(cap_plan2, "DERIVED_V1")
        results.append({"step": "tdd:cap-enforce",
                        "status": "PASS" if any("TDD_CASE_CAP_EXCEEDED" in e for e in cap_enforce)
                                  and not cap_shadow else "FAIL",
                        "detail": f"enforce={cap_enforce} shadow={cap_shadow}"})

        # One test node cannot back two cases unless the matrix marks them shared.
        import execution_gate as _eg_node
        nroot = Path(td) / "tdd-v525-node-shared"
        nroot.mkdir()
        write(nroot / "construction/effective-plan.json", json.dumps({"legacy": True}))
        ngate = _eg_node.Gate(nroot)
        node_row = {"case_id": "A-T00-1", "covers": ["A-T00-1"],
                    "test": {"node": "tests/t.py::test_a"}}
        node_row2 = {"case_id": "A-T00-2", "covers": ["A-T00-2"],
                     "test": {"node": "tests/t.py::test_a"}}
        ngate.task_by["T00"] = {"task_id": "T00", "tdd_case_policy": "ENFORCE",
                                "tdd_cases": ["A-T00-1", "A-T00-2"],
                                "acceptance_ids": ["A-T00-1", "A-T00-2"],
                                "test_matrix": [node_row, node_row2]}
        nrecs = [{"kind": "TDD", "case_id": "A-T00-1", "test_node": "tests/t.py::test_a"},
                 {"kind": "TDD", "case_id": "A-T00-2", "test_node": "tests/t.py::test_a"}]
        nerrs: list[str] = []
        ngate._tdd("T00", "cand", nrecs, nerrs)
        node_blocked = any("TDD_NODE_SHARED" in e for e in nerrs)
        node_row["shared"] = True
        node_row2["shared"] = True
        nerrs2: list[str] = []
        ngate._tdd("T00", "cand", nrecs, nerrs2)
        shared_without_review_blocked = any("TDD_NODE_SHARED" in e for e in nerrs2)
        node_row["shared_review"] = {"reviewer": "shared-a", "reason": "parameterized pair"}
        node_row2["shared_review"] = {"reviewer": "shared-a", "reason": "parameterized pair"}
        nerrs3: list[str] = []
        ngate._tdd("T00", "cand", nrecs, nerrs3)
        node_shared_ok = not any("TDD_NODE_SHARED" in e for e in nerrs3)
        results.append({"step": "tdd:node-shared",
                        "status": "PASS" if node_blocked and shared_without_review_blocked
                                  and node_shared_ok else "FAIL",
                        "detail": f"blocked={node_blocked} no_review={shared_without_review_blocked} "
                                  f"approved={node_shared_ok} errors={nerrs[:5]}"})

        # DERIVED_V1 is a shadow: it must allow equivalent/single-record
        # evidence, while ENFORCE must forbid the same record. This boundary
        # previously changed silently between v5.25.1 and v5.25.2.
        sgate = _eg_node.Gate(nroot)
        sgate.package_strict = True
        sgate.task_by["T00"] = {"task_id": "T00", "tdd_case_policy": "DERIVED_V1",
                                "tdd_cases": ["A-T00-1", "A-T00-2"],
                                "acceptance_ids": ["A-T00-1", "A-T00-2"],
                                "test_matrix": [node_row, node_row2],
                                "TDD_or_equivalent_check": "MANUAL_CHECK"}
        srec = [{"kind": "TDD", "case_id": "A-T00-1", "equivalent_check": True,
                 "equivalent_reason": "shadow fixture",
                 "equivalent_review": {"reviewer": "r-1", "host_call_ref": "h-1",
                                       "candidate_digest": "cand"}}]
        serrs: list[str] = []
        sgate._tdd("T00", "cand", srec, serrs)
        shadow_allows = not any("equivalent_check is not allowed" in e for e in serrs)
        sgate.task_by["T00"]["tdd_case_policy"] = "ENFORCE"
        eerrs: list[str] = []
        sgate._tdd("T00", "cand", srec, eerrs)
        enforce_forbids = any("equivalent_check is not allowed" in e for e in eerrs)
        results.append({"step": "tdd:shadow-boundary",
                        "status": "PASS" if shadow_allows and enforce_forbids else "FAIL",
                        "detail": f"shadow_allows={shadow_allows} enforce_forbids={enforce_forbids} "
                                  f"errors={eerrs[:5]}"})

        sel_errs: list[str] = []
        sel_case = {"case_id": "A-T00-1", "test": {"node": "tests/t.py::test_a"}}
        sel_rec = {"evidence_id": "EV-SELECTOR", "test_node": "tests/t.py::test_a",
                   "test_file": "tests/t.py", "assertion": "selector probe",
                   "command": "python3 -m pytest tests/t.py -k test_a"}
        ngate._tdd_case_record("T00", "A-T00-1", sel_case, sel_rec, sel_errs)
        results.append({"step": "tdd:selector-exact",
                        "status": "PASS" if any("TDD_SELECTOR_NOT_EXACT" in e for e in sel_errs) else "FAIL",
                        "detail": f"errors={sel_errs[:6]}"})

        # Task-first chain advance/recover must not require state/RUN.json.
        tfroot = Path(td) / "task-first-chain"
        (tfroot / "EXECUTION/GATES").mkdir(parents=True)
        gate_rel = "EXECUTION/GATES/START-START_00.json"
        import onepack as _op_tf
        tf_receipt = {"schema_version": "1.0", "kind": "START_CLOSE_GATE",
                      "start_id": "START_00", "status": "CLOSED_DONE",
                      "gate_result": {"result": "PASS", "errors": []},
                      "created_at": "2026-12-08T00:00:00Z"}
        tf_receipt["receipt_digest"] = _op_tf.canonical_digest(tf_receipt)
        write(tfroot / gate_rel, json.dumps(tf_receipt, ensure_ascii=False))
        write(tfroot / "EXECUTION/STARTS.json", json.dumps({"starts": [
            {"start_id": "START_00", "status": "CLOSED_DONE",
             "start_status": "CLOSED_DONE", "close_gate": {"path": gate_rel,
                                                           "digest": tf_receipt["receipt_digest"]},
             "start_commit_sha": "a", "start_commit_tree": "t",
             "start_commit_candidate": "t"},
            {"start_id": "START_01", "status": "PLANNED"}]}, ensure_ascii=False))
        tf_op = _op_tf.OnePack(tfroot)
        tf_state = {"task_first": True, "starts": ["START_00", "START_01"],
                    "completed": ["START_00"], "current": "START_01",
                    "status": "RUNNING"}
        tf_doc, tf_errs = tf_op._chain_advance_task_first(
            tf_state, {"starts": ["START_00", "START_01"]}, False)
        advance_ok = (not tf_errs and tf_doc.get("pending_start") == "START_01")
        results.append({"step": "chain:task-first-advance",
                        "status": "PASS" if advance_ok else "FAIL",
                        "detail": f"errors={tf_errs} doc={str(tf_doc)[:400]}"})
        rec_doc, rec_errs = tf_op._chain_recover_task_first(
            {"starts": ["START_00", "START_01"]}, False)
        recover_ok = (not rec_errs
                      and rec_doc.get("chain", {}).get("completed") == ["START_00"]
                      and rec_doc.get("chain", {}).get("current") == "START_01")
        results.append({"step": "chain:task-first-recover",
                        "status": "PASS" if recover_ok else "FAIL",
                        "detail": f"errors={rec_errs} doc={str(rec_doc)[:400]}"})

        # Parallel import must reject a worker that misses a TDD case, a short
        # assertion count, or the GREEN JUnit record.
        _ptask = {"tdd_case_policy": "ENFORCE", "tdd_cases": ["A-T00-1"],
                  "test_matrix": [{"case_id": "A-T00-1", "min_assertions": 2}]}
        _pmissing = _op_tf.parallel_tdd_problems(_ptask, [], "cand")
        _pweak = _op_tf.parallel_tdd_problems(_ptask, [{
            "kind": "TDD", "case_id": "A-T00-1", "result": "PASS",
            "candidate_tree": "cand", "assertion_count": 1,
            "green": {"junit": {"path": "evidence/junit.xml"}}}], "cand")
        _pok = _op_tf.parallel_tdd_problems(_ptask, [{
            "kind": "TDD", "case_id": "A-T00-1", "result": "PASS",
            "candidate_tree": "cand", "assertion_count": 2,
            "green": {"junit": {"path": "evidence/junit.xml"}}}], "cand")
        results.append({"step": "parallel:tdd-gate",
                        "status": "PASS" if _pmissing and _pweak and not _pok
                                  else "FAIL",
                        "detail": f"missing={_pmissing} weak={_pweak} ok={_pok}"})

        import quality_rules as _qr
        _e2e_task = {"task_id": "T00", "quality_selection": [], "impact_profile": {"ui_surfaces": ["web"]},
                     "e2e_binding": {"mode": "REQUIRED_FOCUSED", "owner_task": "T00",
                                     "scenarios": ["login"], "cases": [
                                         {"case_id": "A-T00-1", "technique": "E2E_BEHAVIOR",
                                          "command": "true", "assertion": "x"}]}}
        _e2e_bad = _qr.e2e_binding_issues(_e2e_task)
        _e2e_task["e2e_binding"]["cases"][0].update({
            "test_path": "tests/e2e/login.spec.ts",
            "browser_project": "chromium",
            "command": "pnpm playwright test tests/e2e/login.spec.ts"})
        _e2e_good = _qr.e2e_binding_issues(_e2e_task)
        results.append({"step": "quality:e2e-command-binding",
                        "status": "PASS" if _e2e_bad and not _e2e_good else "FAIL",
                        "detail": f"bad={_e2e_bad} good={_e2e_good}"})

        import review_check as _rc_c
        _rdoc = {"tasks": [{"task_id": "T00", "candidate_tree": "tree-a", "round": 1,
                            "reviews": [{"review_id": "A", "stage": "SPEC_COMPLIANCE",
                                         "context_id": "ctx", "run_id": "r",
                                         "verdict": "PASS", "candidate_tree": "tree-a",
                                         "reviewer_tree": "tree-b", "summary": "x",
                                         "findings": []}]}]}
        _rtask = {"T00": {"task_id": "T00", "candidate_tree": "tree-a"}}
        _rerrs, _ = _rc_c.validate_records(_rdoc["tasks"], _rtask, strict=True,
                                           matrix=None, max_rounds=2)
        _rdoc["tasks"][0]["reviews"][0]["reviewer_tree"] = "tree-a"
        _rerrs2, _ = _rc_c.validate_records(_rdoc["tasks"], _rtask, strict=True,
                                            matrix=None, max_rounds=2)
        results.append({"step": "review:checkout-tree",
                        "status": "PASS" if any("checkout tree" in e for e in _rerrs)
                                  and not any("checkout tree" in e for e in _rerrs2) else "FAIL",
                        "detail": f"bad={_rerrs} good={_rerrs2}"})

        # M gates become assertion aliases of the authored case, not TDD cases.
        dbase = Path(td) / "tdd-v525-derivation"
        make_chain_package(dbase)
        dpath = dbase / "ONEPACK_PLAN.json"
        dplan = json.loads(dpath.read_text(encoding="utf-8"))
        dplan["tdd_case_policy"] = "DERIVED_V1"
        dgate = next(g for g in dplan["acceptance"] if g["acceptance_id"] == "A-T00-1")
        dgate["operation_ids"] = ["store.add"]
        dgate["command"] = "python3 tests/store/test_store.py::add"
        for idx in (1, 2):
            dplan["acceptance"].append({
                "acceptance_id": f"A-T-T00-M{idx}", "task_id": "T00",
                "layer": "TASK_FOCUSED", "command": "python3 tests/store/test_store.py -k M",
                "oracle": f"statement {idx}", "required_artifacts": ["junit"],
                "operation_ids": ["store.add"], "expected_http": [409],
                "expected_errors": ["DUPLICATE"], "negative": ["duplicate"],
            })
        dplan["acceptance"].append({
            "acceptance_id": "A-T00-2", "task_id": "T00", "layer": "TASK_FOCUSED",
            "command": "python3 tests/store/test_store.py::list",
            "oracle": "list returns the stored order", "required_artifacts": ["junit"],
            "operation_ids": ["store.list"],
        })
        dplan["acceptance"].append({
            "acceptance_id": "A-T-T00-M3", "task_id": "T00", "layer": "TASK_FOCUSED",
            "command": "python3 tests/store/test_store.py::remove",
            "oracle": "statement with no authored owner", "required_artifacts": ["junit"],
            "operation_ids": ["store.remove"], "expected_http": [404],
            "expected_errors": ["NOT_FOUND"], "negative": ["missing row"],
        })
        dplan["tasks"][0]["acceptance_ids"] = list(dict.fromkeys(
            dplan["tasks"][0]["acceptance_ids"]
            + ["A-T-T00-M1", "A-T-T00-M2", "A-T-T00-M3", "A-T00-2"]))
        write(dpath, json.dumps(dplan, ensure_ascii=False, indent=2) + chr(10))
        dcode, dout = run([str(CHECKS / "build_onepack.py"), "--root", str(dbase), "--write"])
        dmatrix = json.loads((dbase / "EXECUTION/TEST_MATRIX.json").read_text(encoding="utf-8")) \
            if (dbase / "EXECUTION/TEST_MATRIX.json").is_file() else {}
        dcases = dmatrix.get("cases") or []
        authored = next((c for c in dcases if "A-T00-1" in (c.get("covers") or [])), {})
        dtask = next((t for t in json.loads((dbase / "construction/effective-plan.json").read_text(encoding="utf-8")).get("tasks") or []
                      if t.get("task_id") == "T00"), {})
        dq = [q for q in (dtask.get("quality_selection") or [])
              if str(q.get("decision") or "").upper() == "REQUIRED"]
        qcases = set(dtask.get("tdd_cases") or [])
        quality_covered = bool(dq) and all(qcases <= set(q.get("case_ids") or []) for q in dq)
        node_ok = all((c.get("test") or {}).get("node") for c in dcases
                      if str(c.get("task_id")) == "T00")
        m_only = next((c for c in dcases if str(c.get("case_id")) == "A-T-T00-M3"), {})
        derivation_ok = (dcode == 0 and node_ok
                         and "A-T-T00-M1" in (authored.get("covers") or [])
                         and "A-T-T00-M2" in (authored.get("covers") or [])
                         and "A-T-T00-M1" not in (dtask.get("tdd_cases") or [])
                         and "A-T-T00-M2" not in (dtask.get("tdd_cases") or [])
                         and {"A-T00-1", "A-T00-2"} <= set(dtask.get("tdd_cases") or [])
                         and bool(m_only)
                         and "A-T-T00-M3" in (m_only.get("covers") or [])
                         and quality_covered)
        results.append({"step": "tdd:case-derivation",
                        "status": "PASS" if derivation_ok else "FAIL",
                        "detail": f"code={dcode} authored_covers={authored.get('covers')} tdd_cases={dtask.get('tdd_cases')} out={dout[:300]}"})

        # Cap is explicit: 25 cases stay visible, overflow is recorded, no truncation.
        cap_plan = {
            "tasks": [{"task_id": "T00", "start_id": "S", "quality_selection": []}],
            "starts": [{"start_id": "S", "task_ids": ["T00"]}],
            "acceptance": [{"acceptance_id": f"A-T00-{i:02d}", "task_id": "T00",
                            "layer": "TASK_FOCUSED",
                            "command": "python3 tests/test_t00.py",
                            "oracle": f"behavior {i}", "required_artifacts": ["junit"]}
                           for i in range(1, 26)],
        }
        cap_plan["tasks"][0]["acceptance_ids"] = [g["acceptance_id"] for g in cap_plan["acceptance"]]
        cap_warnings = _ph.derive_tdd_cases(cap_plan, "DERIVED_V1")
        cap_task = cap_plan["tasks"][0]
        cap_ok = (len(cap_task.get("tdd_cases") or []) == 25
                  and len(cap_task.get("tdd_cases_overflow") or []) == 1
                  and any("TDD_CASE_CAP_EXCEEDED" in w for w in cap_warnings))
        results.append({"step": "tdd:case-cap",
                        "status": "PASS" if cap_ok else "FAIL",
                        "detail": f"cases={len(cap_task.get('tdd_cases') or [])} overflow={cap_task.get('tdd_cases_overflow')} warnings={cap_warnings[:2]}"})

        # JUnit parser: per-testcase status, type and node matching; no stdout.
        import host_evidence as _he
        jroot = Path(td) / "tdd-v525-junit"
        jroot.mkdir()
        write(jroot / "junit.xml", """<testsuite>
  <testcase file="tests/t.py" name="test_a"><failure message="assert 200 == 409" type="AssertionError"/></testcase>
  <testcase file="tests/t.py" name="test_b"/>
</testsuite>""")
        jrows = _he.junit_results(jroot / "junit.xml")
        ja = next((r for r in jrows if r.get("name") == "test_a"), {})
        jb = next((r for r in jrows if r.get("name") == "test_b"), {})
        junit_ok = (len(jrows) == 2 and ja.get("status") == "failed"
                    and ja.get("failure_type") == "ASSERTION"
                    and jb.get("status") == "passed"
                    and _he.node_matches("tests/t.py::test_a", ja)
                    and not _he.node_matches("tests/t.py::test_b", ja))
        results.append({"step": "tdd:junit-parser",
                        "status": "PASS" if junit_ok else "FAIL",
                        "detail": json.dumps(jrows, ensure_ascii=False)[:600]})
        aroot = Path(td) / "assert-count"
        write(aroot / "test_sample.py", """def test_two():
    assert 1 == 1
    assert 2 > 1

def test_zero():
    return None
""")
        import host_evidence as _he_assert
        six = _he_assert.node_assertion_count(aroot, "test_sample.py::test_two")
        zero = _he_assert.node_assertion_count(aroot, "test_sample.py::test_zero")
        results.append({"step": "tdd:assertion-per-case",
                        "status": "PASS" if six == 2 and zero == 0 else "FAIL",
                        "detail": f"test_two={six} test_zero={zero}"})

        # Per-case gate: one record per tdd_case, exact node, JUnit RED/GREEN,
        # assertion distinct from the failure message, and an indexed record.
        import execution_gate as _eg
        groot = Path(td) / "tdd-v525-gate"
        groot.mkdir()
        write(groot / "construction/effective-plan.json", json.dumps({
            "legacy": True, "tasks": [{
                "task_id": "T00", "status": "COMMITTED", "candidate_tree": "sha256:c",
                "commit_sha": "a", "commit_tree": "t",
                "tdd_case_policy": "ENFORCE", "tdd_cases": ["A-T00-1"],
                "acceptance_ids": ["A-T00-1"],
                "test_matrix": [{"case_id": "A-T00-1", "covers": ["A-T00-1"],
                                 "test": {"node": "tests/t.py::test_a"},
                                 "min_assertions": 1}],
                "quality_selection": [],
            }], "starts": []}, ensure_ascii=False))
        write(groot / "EXECUTION/ACCEPTANCE.json", json.dumps({
            "gates": [{"gate_id": "A-T00-1", "task_ids": ["T00"],
                       "layer": "TASK_FOCUSED", "first_run_due": "TASK",
                       "status": "PASS", "evidence_id": "EV-A"}]}, ensure_ascii=False))
        write(groot / "evidence/red.xml", """<testsuite>
  <testcase file="tests/t.py" name="test_a"><failure message="assert 200 == 409" type="AssertionError"/></testcase>
</testsuite>""")
        write(groot / "evidence/green.xml", """<testsuite>
  <testcase file="tests/t.py" name="test_a"/>
</testsuite>""")
        red_sha = "sha256:" + hashlib.sha256(
            (groot / "evidence/red.xml").read_bytes()).hexdigest()
        green_sha = "sha256:" + hashlib.sha256(
            (groot / "evidence/green.xml").read_bytes()).hexdigest()
        tdd_command = "python3 -m pytest tests/t.py::test_a"
        tdd_cmd_sha = "sha256:" + hashlib.sha256(tdd_command.encode("utf-8")).hexdigest()
        tdd_rec = {
            "evidence_id": "EV-TDD", "task_id": "T00", "case_id": "A-T00-1",
            "kind": "TDD", "result": "PASS", "junit_sha256": green_sha,
            "invocation_id": "INV-test", "command_sha256": tdd_cmd_sha,
            "test_node": "tests/t.py::test_a", "test_file": "tests/t.py",
            "assertion": "duplicate -> 409", "assertion_count": 2,
            "command": tdd_command,
            "red": {"run_id": "r1", "command": tdd_command,
                    "assertion": "expected 409", "candidate_tree": "sha256:before",
                    "test_data": "x", "test_code_sha256": "sha256:test",
                    "failure_type": "ASSERTION", "failure_message": "assert 200 == 409",
                    "exit_code": 1,
                    "junit": {"status": "failed", "test_node": "tests/t.py::test_a",
                              "failure_type": "ASSERTION", "message": "assert 200 == 409",
                              "path": "evidence/red.xml", "sha256": red_sha}},
            "green": {"run_id": "g1", "command": tdd_command,
                      "assertion": "passes", "candidate_tree": "sha256:c",
                      "test_data": "x", "test_code_sha256": "sha256:test", "exit_code": 0,
                      "junit": {"status": "passed", "test_node": "tests/t.py::test_a",
                                "failure_type": "", "message": "",
                                "path": "evidence/green.xml", "sha256": green_sha}},
            "refactor_reason": "no refactor",
        }
        write(groot / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [tdd_rec]},
                                                                  ensure_ascii=False))
        gate = _eg.Gate(groot)
        base_errors: list[str] = []
        gate._tdd("T00", "sha256:c", [tdd_rec], base_errors)
        missing_assertion = dict(tdd_rec)
        missing_assertion.pop("assertion", None)
        miss_errs: list[str] = []
        gate._tdd("T00", "sha256:c", [missing_assertion], miss_errs)
        wrong_node = dict(tdd_rec)
        wrong_node["test_node"] = "tests/t.py::test_b"
        node_errs: list[str] = []
        gate._tdd("T00", "sha256:c", [wrong_node], node_errs)
        skipped_green = json.loads(json.dumps(tdd_rec))
        skipped_green["green"]["junit"]["status"] = "skipped"
        skip_errs: list[str] = []
        gate._tdd("T00", "sha256:c", [skipped_green], skip_errs)
        rewrite_xml = ('<testsuite><testcase file="tests/t.py" name="test_a">'
                       '<skipped message="not implemented"/></testcase></testsuite>')
        write(groot / "evidence/green-rewritten.xml", rewrite_xml)
        rewrite_sha = "sha256:" + hashlib.sha256(rewrite_xml.encode("utf-8")).hexdigest()
        rewritten_green = json.loads(json.dumps(tdd_rec))
        rewritten_green["green"]["junit"].update({
            "status": "passed", "skipped": False,
            "path": "evidence/green-rewritten.xml", "sha256": rewrite_sha})
        rewritten_green["junit_sha256"] = rewrite_sha
        rewrite_errs: list[str] = []
        gate._tdd("T00", "sha256:c", [rewritten_green], rewrite_errs)
        unindexed = dict(tdd_rec)
        unindexed["evidence_id"] = "EV-NOT-IN-INDEX"
        index_errs: list[str] = []
        gate._tdd("T00", "sha256:c", [unindexed], index_errs)
        fake_sha = dict(tdd_rec)
        fake_sha["command_sha256"] = "sha256:test-command"
        sha_errs: list[str] = []
        gate._tdd("T00", "sha256:c", [fake_sha], sha_errs)
        per_case_ok = (not base_errors
                       and any("TDD_RED_ASSERTION_MISSING" in e for e in miss_errs)
                       and any("TDD_SELECTOR_NOT_EXACT" in e for e in node_errs)
                       and any("TDD GREEN JUNIT_STATUS" in e or "GREEN JUNIT" in e for e in skip_errs)
                       and any("TDD_RECORD_UNINDEXED" in e for e in index_errs)
                       and any("TDD_COMMAND_SHA_MISMATCH" in e for e in sha_errs)
                       and any("JUNIT_FILE_STATUS='skipped'" in e
                               or "GREEN JUNIT_SKIPPED" in e for e in rewrite_errs))
        results.append({"step": "tdd:per-case-gate",
                        "status": "PASS" if per_case_ok else "FAIL",
                        "detail": f"base={base_errors} assertion={miss_errs} node={node_errs} "
                                  f"skip={skip_errs} index={index_errs} sha={sha_errs} "
                                  f"rewrite={rewrite_errs[:5]}"})
        results.append({"step": "tdd:forged-record",
                        "status": "PASS" if any("TDD_RECORD_UNINDEXED" in e for e in index_errs) else "FAIL",
                        "detail": f"errors={index_errs[:6]}"})
        results.append({"step": "tdd:skipped-green",
                        "status": "PASS" if any("GREEN JUNIT" in e for e in skip_errs) else "FAIL",
                        "detail": f"errors={skip_errs[:6]}"})
        results.append({"step": "tdd:skip-rewrite",
                        "status": "PASS" if any("JUNIT_FILE_STATUS='skipped'" in e
                                                or "GREEN JUNIT_SKIPPED" in e
                                                for e in rewrite_errs) else "FAIL",
                        "detail": f"errors={rewrite_errs[:6]}"})
        file_case = {"case_id": "A-T00-1",
                     "test": {"file": "tests/t.py", "node": "tests/t.py::test_a"}}
        wrong_file_rec = json.loads(json.dumps(tdd_rec))
        wrong_file_rec["test_file"] = "tests/auth/other.py"
        wrong_file_rec["test_node"] = "tests/auth/other.py::test_x"
        wrong_file_rec["command"] = "python3 -m pytest tests/auth/other.py::test_x"
        wrong_file_rec["command_sha256"] = "sha256:" + hashlib.sha256(
            wrong_file_rec["command"].encode("utf-8")).hexdigest()
        wf_errs: list[str] = []
        gate._tdd_case_record("T00", "A-T00-1", file_case, wrong_file_rec, wf_errs)
        results.append({"step": "tdd:case-file-binding",
                        "status": "PASS" if any("TDD_CASE_FILE_MISMATCH" in e for e in wf_errs) else "FAIL",
                        "detail": f"errors={wf_errs[:8]}"})
        suite_path_rec = json.loads(json.dumps(tdd_rec))
        suite_path_rec["suite"] = True
        suite_path_rec["green"]["junit"]["path"] = "evidence/other-green.xml"
        sp_errs: list[str] = []
        gate._tdd_case_record("T00", "A-T00-1", file_case, suite_path_rec, sp_errs)
        results.append({"step": "tdd:suite-junit-binding",
                        "status": "PASS" if any("TDD_SUITE_JUNIT_PATH" in e for e in sp_errs) else "FAIL",
                        "detail": f"errors={sp_errs[:8]}"})
        bad_xml = "<testsuite>"
        write(groot / "evidence/bad.xml", bad_xml)
        bad_sha = "sha256:" + hashlib.sha256(bad_xml.encode("utf-8")).hexdigest()
        parse_rec = json.loads(json.dumps(tdd_rec))
        parse_rec["green"]["junit"]["path"] = "evidence/bad.xml"
        parse_rec["green"]["junit"]["sha256"] = bad_sha
        parse_rec["junit_sha256"] = bad_sha
        parse_errs: list[str] = []
        gate._tdd_case_record("T00", "A-T00-1", file_case, parse_rec, parse_errs)
        results.append({"step": "tdd:junit-parse-error",
                        "status": "PASS" if any("JUNIT_PARSE_ERROR" in e for e in parse_errs) else "FAIL",
                        "detail": f"errors={parse_errs[:8]}"})
        red_purity = json.loads(json.dumps(tdd_rec))
        red_purity["red"]["candidate_tree"] = "sha256:c"
        purity_errs: list[str] = []
        gate._tdd("T00", "sha256:c", [red_purity], purity_errs)
        purity_ok = any("RED candidate equals final candidate" in e for e in purity_errs)
        results.append({"step": "tdd:red-purity",
                        "status": "PASS" if purity_ok else "FAIL",
                        "detail": f"errors={purity_errs}"})
        task_row = gate.task_by.get("T00") or {}
        saved_matrix = task_row.get("test_matrix")
        task_row["test_matrix"] = []
        matrix_errs: list[str] = []
        gate._tdd("T00", "sha256:c", [tdd_rec], matrix_errs)
        task_row["test_matrix"] = saved_matrix
        matrix_ok = any("TDD_MATRIX_MISSING" in e for e in matrix_errs)
        results.append({"step": "tdd:matrix-missing",
                        "status": "PASS" if matrix_ok else "FAIL",
                        "detail": f"errors={matrix_errs}"})
        saved_cases = task_row.get("tdd_cases")
        task_row["tdd_cases"] = ["A-T00-1", "A-T00-2"]
        task_row["test_matrix"] = [{"case_id": "A-T00-1", "covers": ["A-T00-1", "A-T00-2"]}]
        row_errs: list[str] = []
        gate._tdd("T00", "sha256:c", [tdd_rec], row_errs)
        task_row["tdd_cases"] = saved_cases
        task_row["test_matrix"] = saved_matrix
        row_ok = any("TDD_CASE_ROW_MISSING: A-T00-2" in e for e in row_errs)
        results.append({"step": "tdd:covers-row",
                        "status": "PASS" if row_ok else "FAIL",
                        "detail": f"errors={row_errs}"})
        alias = dict(tdd_rec)
        alias["evidence_id"] = "EV-ALIAS"
        aidx = json.loads((groot / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        aidx["records"].append({"evidence_id": "EV-ALIAS", "task_id": "T00",
                                "case_id": "A-T00-2", "kind": "TDD", "result": "PASS"})
        write(groot / "EXECUTION/EVIDENCE_INDEX.json", json.dumps(aidx, ensure_ascii=False))
        alias_gate = _eg.Gate(groot)
        alias_errs: list[str] = []
        alias_gate._tdd_case_record("T00", "A-T00-1", {}, alias, alias_errs)
        alias_ok = any("TDD_INDEX_CASE_MISMATCH" in e for e in alias_errs)
        results.append({"step": "tdd:evidence-binding",
                        "status": "PASS" if alias_ok else "FAIL",
                        "detail": f"errors={alias_errs}"})
        import onepack as _op2
        pre_captured = {"artifacts": [{"path": "evidence/red.xml", "exists": True,
                                       "preexisting": True, "changed_by_run": False,
                                       "sha256": red_sha}]}
        _prow, _psha, pre_err = _op2.OnePack(groot)._suite_junit_rows(
            pre_captured, "evidence/red.xml")
        pre_ok = "TDD_JUNIT_NOT_PRODUCED_BY_RUN" in pre_err
        results.append({"step": "tdd:junit-provenance",
                        "status": "PASS" if pre_ok else "FAIL",
                        "detail": f"error={pre_err}"})
        fake_captured = {"stdout_tail": "Traceback (most recent call last):\nRuntimeError: boom",
                         "stderr_tail": ""}
        output_err = _op2.OnePack(groot)._red_output_problem(fake_captured, "ASSERTION")
        output_ok = output_err == "TDD_RED_OUTPUT_NOT_ASSERTION"
        results.append({"step": "tdd:red-output",
                        "status": "PASS" if output_ok else "FAIL",
                        "detail": f"error={output_err}"})
        driver_err = _op2.OnePack(groot)._test_runner_problem("python3 driver.py --junitxml=x.xml")
        pytest_err = _op2.OnePack(groot)._test_runner_problem(
            "python3 -m pytest tests/t.py --junitxml=x.xml")
        driver_ok = driver_err == "TDD_TEST_RUNNER_MISSING" and not pytest_err
        results.append({"step": "tdd:driver-rejected",
                        "status": "PASS" if driver_ok else "FAIL",
                        "detail": f"driver={driver_err} pytest={pytest_err}"})
        nplan = {"tasks": [{"task_id": "T00", "start_id": "S", "acceptance_ids": ["A-T00-1"],
                            "quality_selection": []}],
                 "starts": [{"start_id": "S", "task_ids": ["T00"]}],
                 "acceptance": [{"acceptance_id": "A-T00-1", "task_id": "T00",
                                 "layer": "TASK_FOCUSED", "command": "pnpm test T00",
                                 "oracle": "x", "required_artifacts": ["junit"]}]}
        _ph.derive_tdd_cases(nplan, "ENFORCE")
        ncase = (nplan.get("test_matrix") or [{}])[0]
        needs_ok = bool(ncase.get("needs_node")) and not (ncase.get("test") or {}).get("node")
        results.append({"step": "tdd:policy-needs-node",
                        "status": "PASS" if needs_ok else "FAIL",
                        "detail": json.dumps(ncase, ensure_ascii=False)[:500]})

    # Policy modes: ENFORCE derives, EXPLICIT uses declared cases, OFF rejects tdd_cases.
    with tempfile.TemporaryDirectory() as ptd:
        def policy_root(name, policy, declared=None, matrix=None):
            root = Path(ptd) / name
            root.mkdir()
            make_chain_package(root)
            doc = json.loads((root / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
            doc["tdd_case_policy"] = policy
            if policy == "ENFORCE":
                for gate0 in doc["acceptance"]:
                    if gate0.get("layer") == "TASK_FOCUSED":
                        gate0["command"] = (
                            f"python3 tests/{gate0.get('task_id')}.py::test_a")
            if declared is not None:
                doc["tasks"][0]["tdd_cases"] = declared
            if matrix is not None:
                doc["tasks"][0]["test_matrix"] = matrix
            write(root / "ONEPACK_PLAN.json", json.dumps(doc, ensure_ascii=False, indent=2) + chr(10))
            code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(root), "--write"])
            return root, code, out

        eroot, ecode, eout = policy_root("enforce", "ENFORCE")
        eeff = json.loads((eroot / "construction/effective-plan.json").read_text(encoding="utf-8")) \
            if (eroot / "construction/effective-plan.json").is_file() else {}
        etask = next((t for t in eeff.get("tasks") or [] if t.get("task_id") == "T00"), {})
        enforce_ok = (ecode == 0 and bool(etask.get("tdd_cases"))
                      and bool(etask.get("test_matrix")))
        results.append({"step": "tdd:policy-enforce",
                        "status": "PASS" if enforce_ok else "FAIL",
                        "detail": f"code={ecode} cases={etask.get('tdd_cases')} matrix={len(etask.get('test_matrix') or [])} out={eout[:300]}"})

        xroot, xcode, xout = policy_root("explicit", "EXPLICIT", declared=["A-T00-1"])
        xeff = json.loads((xroot / "construction/effective-plan.json").read_text(encoding="utf-8")) \
            if (xroot / "construction/effective-plan.json").is_file() else {}
        xtask = next((t for t in xeff.get("tasks") or [] if t.get("task_id") == "T00"), {})
        explicit_ok = (xcode == 0 and xtask.get("tdd_cases") == ["A-T00-1"]
                       and bool(xtask.get("test_matrix")))
        results.append({"step": "tdd:policy-explicit",
                        "status": "PASS" if explicit_ok else "FAIL",
                        "detail": f"code={xcode} cases={xtask.get('tdd_cases')} matrix={len(xtask.get('test_matrix') or [])} out={xout[:300]}"})

        oroot, ocode, oout = policy_root("off", "OFF", declared=["A-T00-1"])
        off_ok = ocode != 0 and "TDD_CASES_WITHOUT_POLICY" in oout
        results.append({"step": "tdd:off-rejects-cases",
                        "status": "PASS" if off_ok else "FAIL",
                        "detail": f"code={ocode} out={oout[:300]}"})

        lroot, lcode, lout = policy_root("legacy-rewrite", "DERIVED_V1")
        raw = json.loads((lroot / "ONEPACK_PLAN.json").read_text(encoding="utf-8")) \
            if (lroot / "ONEPACK_PLAN.json").is_file() else {}
        vcode, vout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(lroot)])
        rewrite_ok = (lcode == 0 and bool(raw.get("test_matrix"))
                      and "PLAN_CONTENT_DRIFT" not in vout
                      and "PLAN_DIGEST_MISMATCH" not in vout)
        results.append({"step": "tdd:legacy-rewrite",
                        "status": "PASS" if rewrite_ok else "FAIL",
                        "detail": f"code={lcode} matrix={len(raw.get('test_matrix') or [])} verify={vcode} out={vout[:500]}"})

    # Suite-level TDD: one command/JUnit run produces two per-case records.
    with tempfile.TemporaryDirectory() as std:
        sroot = Path(std) / "suite"
        sroot.mkdir()
        make_chain_package(sroot)
        spath = sroot / "ONEPACK_PLAN.json"
        sdoc = json.loads(spath.read_text(encoding="utf-8"))
        sdoc["tdd_case_policy"] = "ENFORCE"
        scmd = "python3 -m pytest tests/bootstrap/test_suite.py --junitxml=evidence/T00/suite.xml"
        sg = next(g for g in sdoc["acceptance"] if g["acceptance_id"] == "A-T00-1")
        sg["command"] = ("python3 -m pytest tests/bootstrap/test_suite.py::test_a "
                         "--junitxml=evidence/T00/A-T00-1/junit.xml")
        sg["operation_ids"] = ["store.add"]
        sdoc["acceptance"].append({"acceptance_id": "A-T00-2", "task_id": "T00",
                                   "layer": "TASK_FOCUSED",
                                   "command": ("python3 -m pytest tests/bootstrap/test_suite.py::test_b "
                                               "--junitxml=evidence/T00/A-T00-2/junit.xml"),
                                   "oracle": "f() > 0", "required_artifacts": ["junit"],
                                   "operation_ids": ["store.add"]})
        sdoc["tasks"][0]["acceptance_ids"] = list(dict.fromkeys(
            sdoc["tasks"][0]["acceptance_ids"] + ["A-T00-2"]))
        write(spath, json.dumps(sdoc, ensure_ascii=False, indent=2) + chr(10))
        scode, sout = run([str(CHECKS / "build_onepack.py"), "--root", str(sroot), "--write"])
        raw = json.loads(spath.read_text(encoding="utf-8"))
        sdigest = "sha256:" + hashlib.sha256(
            json.dumps(raw, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        write(sroot / "construction/LEGACY_EXECUTION_APPROVAL.json", json.dumps({
            "schema_version": "1.0", "status": "APPROVED", "approved_by": "fixture",
            "reason": "suite probe", "plan_digest": sdigest, "starts": ["START_00"]},
            ensure_ascii=False, indent=2) + chr(10))
        # A baseline stub is allowed; TDD proves the change after RED, not
        # that the repository was empty at task-begin. It must be in the git
        # baseline before task-begin, not an uncommitted worktree change.
        write(sroot / "src/bootstrap/x.py", "def f():\n    return 0\n")
        prepare_run_package(sroot)
        def scli(*a): return run([str(CHECKS / "onepack.py"), *a, "--root", str(sroot), "--write"])
        sbegin = scli("run", "task-begin", "--task", "T00")
        zroot = Path(std) / "suite-zero-assert"
        shutil.copytree(sroot, zroot)
        write(zroot / "tests/bootstrap/test_suite.py", """import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from src.bootstrap.x import f

def test_a():
    f()

def test_b():
    f()
""")
        write(zroot / "src/bootstrap/x.py", "def f():\n    return 0\n")
        zargs = ["evidence", "tdd-suite", "--task", "T00", "--phase", "red",
                 "--command", scmd, "--test-file", "tests/bootstrap/test_suite.py",
                 "--junit", "evidence/T00/suite.xml",
                 "--case-node", "A-T00-1=tests/bootstrap/test_suite.py::test_a",
                 "--case-node", "A-T00-2=tests/bootstrap/test_suite.py::test_b",
                 "--case-assertion", "A-T00-1=f() == 1",
                 "--case-assertion", "A-T00-2=f() > 0",
                 "--root", str(zroot), "--write"]
        zcode, zout = run([str(CHECKS / "onepack.py"), *zargs])
        results.append({"step": "tdd:zero-assert-suite",
                        "status": "PASS" if zcode != 0 and "TDD_ASSERTION_FLOOR" in zout else "FAIL",
                        "detail": f"code={zcode} out={zout[:400]}"})
        write(sroot / "tests/bootstrap/test_suite.py", """import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from src.bootstrap.x import f

def test_a():
    assert f() == 1
    assert f() > 0

def test_b():
    assert f() > 0
    assert isinstance(f(), int)

def test_c():
    assert f() >= 0
    assert f() < 2
""")
        sargs = ["evidence", "tdd-suite", "--task", "T00", "--phase", "red",
                 "--command", scmd, "--test-file", "tests/bootstrap/test_suite.py",
                 "--junit", "evidence/T00/suite.xml",
                 "--case-node", "A-T00-1=tests/bootstrap/test_suite.py::test_a",
                 "--case-node", "A-T00-2=tests/bootstrap/test_suite.py::test_b",
                 "--case-assertion", "A-T00-1=f() == 1",
                 "--case-assertion", "A-T00-2=f() > 0"]
        sred = scli(*sargs)
        red_junit_path = sroot / "evidence/T00/tdd/suite-red-junit.xml"
        red_xml = red_junit_path.read_text(encoding="utf-8") if red_junit_path.is_file() else ""
        red_testcases = red_xml.count("<testcase")
        red_failures = red_xml.count("<failure")
        write(sroot / "src/bootstrap/x.py", "def f():\n    return 1\n")
        for cache in sroot.rglob("__pycache__"):
            shutil.rmtree(cache, ignore_errors=True)
        sfreeze = scli("run", "task-freeze", "--task", "T00")
        sargs[5] = "green"
        sgreen = scli(*sargs)
        srun = json.loads((sroot / "state/TASK_RUNS/T00.json").read_text(encoding="utf-8"))
        scandidate = str((srun.get("candidate") or {}).get("digest") or "")
        sacc = json.loads((sroot / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        gate_cmd = {str(g.get("gate_id")): str(g.get("command") or "")
                    for g in sacc.get("gates") or []}
        formal = []
        for cid in ("A-T00-1", "A-T00-2"):
            artifact = f"evidence/T00/{cid}/junit.xml"
            formal.append(scli("evidence", "run", "--task", "T00", "--case", cid,
                               "--command", gate_cmd.get(cid) or scmd,
                               "--artifact", artifact,
                               "--candidate", scandidate)[0])
        sreviews = []
        for role, reviewer in (("A", "suite-a"), ("B", "suite-b")):
            sreviews.append(scli("run", "task-review", "--task", "T00", "--role", role,
                                 "--verdict", "PASS", "--reviewer", reviewer,
                                 "--summary", f"{role} reviewed the suite candidate",
                                 "--host-call-ref", f"host-suite-{role}")[0])
        sreceipts = json.loads((sroot / "EXECUTION/REVIEW_RECEIPTS.json").read_text(encoding="utf-8")) \
            if (sroot / "EXECUTION/REVIEW_RECEIPTS.json").is_file() else {}
        srounds = [r.get("round") for row in (sreceipts.get("tasks") or [])
                   if isinstance(row, dict) and row.get("task_id") == "T00"
                   for r in (row.get("reviews") or []) if isinstance(r, dict)]
        sbad = Path(std) / "suite-review-round"
        shutil.copytree(sroot, sbad)
        sbad_run_path = sbad / "state/TASK_RUNS/T00.json"
        sbad_run = json.loads(sbad_run_path.read_text(encoding="utf-8"))
        sbad_run["review_round"] = 3
        write(sbad_run_path, json.dumps(sbad_run, ensure_ascii=False, indent=2) + chr(10))
        sbad_receipts = sbad / "EXECUTION/REVIEW_RECEIPTS.json"
        sbad_receipt_doc = json.loads(sbad_receipts.read_text(encoding="utf-8"))
        for row in sbad_receipt_doc.get("tasks") or []:
            if isinstance(row, dict) and str(row.get("task_id")) == "T00":
                row["round"] = 3
        write(sbad_receipts, json.dumps(sbad_receipt_doc, ensure_ascii=False, indent=2) + chr(10))
        sbad_pre_code, sbad_pre_out = run([
            str(CHECKS / "onepack.py"), "run", "task-precommit", "--task", "T00",
            "--root", str(sbad), "--write"])
        review_block_ok = (sbad_pre_code != 0
                           and ("REVIEW_ROUNDS_EXCEEDED" in sbad_pre_out
                                or "TASK_REVIEW_MATRIX_FAILED" in sbad_pre_out))
        spre = scli("run", "task-precommit", "--task", "T00")
        subprocess.run(["git", "add", "-A"], cwd=sroot, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid",
                        "-c", "user.name=fixture", "commit", "-m", "suite T00"],
                       cwd=sroot, capture_output=True)
        ssha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=sroot, text=True,
                              capture_output=True).stdout.strip()
        scommit = scli("run", "task-commit", "--task", "T00", "--sha", ssha)
        import execution_gate as _eg2
        sgate = _eg2.Gate(sroot).check_task("T00", status_override="COMMITTED")
        qroot = Path(std) / "quality"
        shutil.copytree(sroot, qroot)
        qeff_path = qroot / "construction/effective-plan.json"
        qeff = json.loads(qeff_path.read_text(encoding="utf-8"))
        qt = next(t for t in qeff.get("tasks") or [] if t.get("task_id") == "T00")
        qt["tdd_case_policy"] = "ENFORCE"
        qt["quality_selection"] = [{"technique": "API_CONTRACT", "decision": "REQUIRED",
                                    "case_ids": ["A-T00-1", "A-T00-2"]}]
        write(qeff_path, json.dumps(qeff, ensure_ascii=False, indent=2) + chr(10))
        qev_path = qroot / "EXECUTION/EVIDENCE_INDEX.json"
        qev = json.loads(qev_path.read_text(encoding="utf-8"))
        qev["records"] = [r for r in qev.get("records") or []
                          if not (isinstance(r, dict)
                                  and str(r.get("task_id")) == "T00"
                                  and str(r.get("case_id")) == "A-T00-2")]
        write(qev_path, json.dumps(qev, ensure_ascii=False, indent=2) + chr(10))
        qgate = _eg2.Gate(qroot).check_task("T00", status_override="COMMITTED")
        quality_ok = any("QUALITY_CASE_EVIDENCE_MISSING" in str(e) for e in qgate.get("errors") or [])
        results.append({"step": "tdd:quality-per-case",
                        "status": "PASS" if quality_ok else "FAIL",
                        "detail": f"errors={(qgate.get('errors') or [])[:6]}"})
        qap_plan = {
            "tdd_case_policy": "DERIVED_V1",
            "tasks": [{"task_id": "T00", "start_id": "S", "acceptance_ids": ["A-API", "A-DB"],
                       "quality_selection": [
                           {"technique": "API_CONTRACT", "decision": "REQUIRED", "case_ids": []},
                           {"technique": "DB_MIGRATION", "decision": "REQUIRED", "case_ids": []}]}],
            "starts": [{"start_id": "S", "task_ids": ["T00"]}],
            "acceptance": [
                {"acceptance_id": "A-API", "task_id": "T00", "layer": "TASK_FOCUSED",
                 "command": "python3 tests/api.py", "oracle": "api", "required_artifacts": ["junit"],
                 "operation_ids": ["store.add"], "expected_http": [200]},
                {"acceptance_id": "A-DB", "task_id": "T00", "layer": "TASK_FOCUSED",
                 "command": "python3 tests/db.py", "oracle": "db", "required_artifacts": ["junit"],
                 "db_assertions": ["one row"], "readback": "store.get"}],
        }
        _ph.derive_tdd_cases(qap_plan, "DERIVED_V1")
        qitems = {q.get("technique"): set(q.get("case_ids") or [])
                  for q in qap_plan["tasks"][0].get("quality_selection") or []}
        applicability_ok = ("A-API" in qitems.get("API_CONTRACT", set())
                            and "A-DB" not in qitems.get("API_CONTRACT", set())
                            and "A-DB" in qitems.get("DB_MIGRATION", set())
                            and "A-API" not in qitems.get("DB_MIGRATION", set()))
        results.append({"step": "tdd:quality-applicability",
                        "status": "PASS" if applicability_ok else "FAIL",
                        "detail": f"items={qitems}"})
        sev = json.loads((sroot / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8")) \
            if (sroot / "EXECUTION/EVIDENCE_INDEX.json").is_file() else {}
        stdd = [r for r in (sev.get("records") or []) if str(r.get("kind")) == "TDD"]
        suite_ok = (scode == 0 and sbegin[0] == 0 and sred[0] == 0
                    and sfreeze[0] == 0 and sgreen[0] == 0
                    and all(code == 0 for code in formal)
                    and all(code == 0 for code in sreviews)
                    and srounds and all(int(x or 0) == 1 for x in srounds)
                    and spre[0] == 0 and scommit[0] == 0
                    and review_block_ok
                    and sgate.get("result") == "PASS"
                    and len(stdd) == 2
                    and all(str(r.get("test_node") or "").startswith("tests/bootstrap/test_suite.py::")
                            and (r.get("red") or {}).get("junit")
                            and (r.get("green") or {}).get("junit") for r in stdd))
        results.append({"step": "tdd:suite-multicase",
                        "status": "PASS" if suite_ok else "FAIL",
                        "detail": f"build={scode} begin={sbegin[0]} red={sred[0]} freeze={sfreeze[0]} "
                                  f"green={sgreen[0]} formal={formal} reviews={sreviews} rounds={srounds} pre={spre[0]} "
                                  f"commit={scommit[0]} review_block={review_block_ok} "
                                  f"gate={sgate.get('result')} gate_err={sgate.get('errors')[:6]} "
                                  f"records={[(r.get('case_id'), r.get('test_node')) for r in stdd]} "
                                  f"red_out={sred[1][:200]} green_out={sgreen[1][:200]} pre_out={spre[1][:300]}"})
        junit_suite_ok = (red_testcases == 3 and red_failures == 2 and len(stdd) == 2)
        results.append({"step": "tdd:junit-suite",
                        "status": "PASS" if junit_suite_ok else "FAIL",
                        "detail": f"red_testcases={red_testcases} red_failures={red_failures} "
                                  f"accepted_cases={len(stdd)}"})

    # Strict artifact semantics: names must carry the promised payload.
    with tempfile.TemporaryDirectory() as atd:
        aroot = Path(atd) / "artifacts"
        aroot.mkdir()
        write(aroot / "good/db_snapshot", json.dumps({"rows": [{"id": 1}]}))
        write(aroot / "good/readback", json.dumps({"status": "PASS", "value": 1}))
        write(aroot / "good/request_response", json.dumps({"status": 200, "body": {"ok": True}}))
        write(aroot / "bad/db_snapshot", json.dumps({"rows": []}))
        write(aroot / "bad/request_response", json.dumps({"status": 500, "body": {}}))
        write(aroot / "bad/junit.xml", "<testsuite><testcase name='t'><failure message='x'/></testcase></testsuite>")
        write(aroot / "bad/fake_junit_report.txt", "not xml\n")
        import artifact_check as _ac
        good = [_ac.validate_artifact(aroot, f, strict=True) for f in
                ("good/db_snapshot", "good/readback", "good/request_response")]
        bad = [_ac.validate_artifact(aroot, f, strict=True) for f in
               ("bad/db_snapshot", "bad/request_response", "bad/junit.xml",
                "bad/fake_junit_report.txt")]
        write(aroot / "good_context/db_snapshot", json.dumps({
            "rows": [{"id": 1}],
            "assertions": [{"assertion": "one row", "status": "PASS"}]}))
        write(aroot / "bad_context/db_snapshot", json.dumps({"rows": [{"id": 1}]}))
        db_ctx = {"db_assertions": ["one row"]}
        good_ctx = _ac.validate_artifact(aroot, "good_context/db_snapshot",
                                         strict=True, context=db_ctx)
        bad_ctx = _ac.validate_artifact(aroot, "bad_context/db_snapshot",
                                        strict=True, context=db_ctx)
        artifact_ok = (all(not x for x in good) and all(x for x in bad)
                       and not good_ctx and bool(bad_ctx))
        results.append({"step": "tdd:artifact-semantic",
                        "status": "PASS" if artifact_ok else "FAIL",
                        "detail": f"good={good} bad={bad} db_ctx={good_ctx}/{bad_ctx}"})
        fake_junit = _ac.validate_artifact(aroot, "bad/fake_junit_report.txt", strict=True)
        results.append({"step": "tdd:artifact-padding",
                        "status": "PASS" if any("JUNIT" in e for e in fake_junit) else "FAIL",
                        "detail": f"errors={fake_junit}"})
        _adapter_rel = "tests/a11y.spec.ts"
        _adapter_body = "playwright axe-core native runner\n"
        _engine_rel = "vendor/axe-core/axe.min.js"
        _engine_body = "// axe-core fixture\n"
        write(aroot / _adapter_rel, _adapter_body)
        write(aroot / _engine_rel, _engine_body)
        write(aroot / "vendor/axe-core/VERSION", "axe-core 4.10.3\n")
        write(aroot / "good/axe_report.json", json.dumps({
            "testEngine": {"name": "axe-core", "version": "4.10.3"},
            "url": "https://example.invalid/login", "timestamp": "2026-12-08T00:00:00Z",
            "violations": [], "passes": [], "incomplete": [], "inapplicable": [],
            "viewport": "390x844", "state": "login",
            "runTags": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
            "adapter": {"path": _adapter_rel,
                        "sha256": "sha256:" + hashlib.sha256(_adapter_body.encode()).hexdigest()},
            "engine": {"name": "axe-core", "version": "4.10.3", "path": _engine_rel,
                       "sha256": "sha256:" + hashlib.sha256(_engine_body.encode()).hexdigest()}}))
        write(aroot / "bad/axe_report.json", json.dumps({
            "status": "PASS", "violations": []}))
        _axe_good = _ac.validate_artifact(
            aroot, "good/axe_report.json", strict=True,
            context={"adapter": "tests/a11y.spec.ts",
                     "command": "pnpm exec playwright test tests/a11y.spec.ts"})
        _axe_bad = _ac.validate_artifact(aroot, "bad/axe_report.json", strict=True)
        _axe_doc = json.loads((aroot / "good/axe_report.json").read_text(encoding="utf-8"))
        _axe_ctx = {"adapter": "tests/a11y.spec.ts",
                    "command": "pnpm exec playwright test tests/a11y.spec.ts"}
        _actor_bad = _ac._axe_errors(dict(_axe_doc, actor="admin"),
                                     dict(_axe_ctx, actor="consumer"))
        _actor_ok = _ac._axe_errors(dict(_axe_doc, actor="consumer"),
                                    dict(_axe_ctx, actor="consumer"))
        _native = _ac._axe_errors(dict(_axe_doc), dict(_axe_ctx, surface="miniapp"))
        _incomplete = _ac._axe_errors(dict(_axe_doc, incomplete=[
            {"id": "color-contrast", "nodes": [{"target": ["#pay"]}]}]), _axe_ctx)
        _reviewed = _ac._axe_errors(dict(_axe_doc, incomplete=[
            {"id": "color-contrast", "nodes": [{"target": ["#pay"]}]}],
            manual_reviews=[{"rule": "color-contrast", "target": "#pay",
                             "decision": "PASS", "reviewer": "a11y-reviewer",
                             "finding": "contrast checked manually"}]), _axe_ctx)
        _matrix = _ac._axe_errors(dict(_axe_doc, viewport="800x600"),
                                  dict(_axe_ctx, viewport_px={"mobile": "390x844"}))
        _actor_missing = _ac._axe_errors(dict(_axe_doc), dict(_axe_ctx, actor="consumer"))
        _browser_bad = _ac._axe_errors(dict(_axe_doc), dict(_axe_ctx, browsers=["chromium"]))
        _browser_ok = _ac._axe_errors(dict(_axe_doc, browser="chromium"),
                                      dict(_axe_ctx, browsers=["chromium"]))
        _axe_extra_ok = (any("A11Y_ACTOR_MISMATCH" in e for e in _actor_bad)
                         and any("A11Y_ACTOR_MISMATCH" in e for e in _actor_missing)
                         and any("E2E_MATRIX_UNCOVERED" in e for e in _browser_bad)
                         and not any("E2E_MATRIX_UNCOVERED" in e for e in _browser_ok)
                         and not any("A11Y_ACTOR_MISMATCH" in e for e in _actor_ok)
                         and any("A11Y_NATIVE_AXE_FORBIDDEN" in e for e in _native)
                         and any("A11Y_INCOMPLETE_UNREVIEWED" in e for e in _incomplete)
                         and not any("A11Y_INCOMPLETE_UNREVIEWED" in e for e in _reviewed)
                         and any("E2E_MATRIX_UNCOVERED" in e for e in _matrix))
        results.append({"step": "tdd:axe-provenance",
                        "status": "PASS" if not _axe_good and _axe_bad and _axe_extra_ok else "FAIL",
                        "detail": f"good={_axe_good} bad={_axe_bad} extra={_axe_extra_ok} "
                                  f"actor={_actor_bad[:1]} native={_native[:1]} "
                                  f"incomplete={_incomplete[:1]} matrix={_matrix[:1]}"})
        write(aroot / "test_no_assert.py", "def test_a():\n    pass\n")
        import host_evidence as _he2
        nbundle = _he2.test_bundle(aroot, ["test_no_assert.py"])
        no_assert_ok = (nbundle["files"][0]["has_test"]
                        and nbundle["files"][0]["assertion_count"] == 0)
        results.append({"step": "tdd:no-assertion",
                        "status": "PASS" if no_assert_ok else "FAIL",
                        "detail": json.dumps(nbundle["files"][0], ensure_ascii=False)})
        results.append({"step": "tdd:junit-no-assertion",
                        "status": "PASS" if no_assert_ok and nbundle["files"][0]["assertion_count"] == 0 else "FAIL",
                        "detail": f"has_test={nbundle['files'][0]['has_test']} "
                                  f"assertions={nbundle['files'][0]['assertion_count']}"})
        import onepack as _opmod
        floor_zero = _opmod.assertion_floor_problem(0, 2)
        floor_ok = _opmod.assertion_floor_problem(2, 2)
        results.append({"step": "tdd:assertion-floor",
                        "status": "PASS" if "TDD_ASSERTION_FLOOR" in floor_zero and not floor_ok else "FAIL",
                        "detail": f"zero={floor_zero!r} met={floor_ok!r}"})

    # P1: review matrix, findings bound to cases, stop rule.
    with tempfile.TemporaryDirectory() as rtd:
        rroot = Path(rtd) / "review-matrix"
        rroot.mkdir()
        write(rroot / "construction/effective-plan.json", json.dumps({
            "legacy": True, "tasks": [{"task_id": "T00", "tdd_cases": ["A-T00-1", "A-T00-2"],
                                       "acceptance_ids": ["A-T00-1", "A-T00-2"]}], "starts": []},
            ensure_ascii=False))
        write(rroot / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [
            {"evidence_id": "EV-1", "task_id": "T00", "case_id": "A-T00-1", "kind": "TDD",
             "result": "PASS", "red": {"run_id": "r1"}, "green": {"run_id": "g1"}},
            {"evidence_id": "EV-2", "task_id": "T00", "case_id": "A-T00-2", "kind": "TDD",
             "result": "PASS", "red": {"run_id": "r2"}, "green": {"run_id": "g2"}},
        ]}, ensure_ascii=False))
        review_doc = {"tasks": [{"task_id": "T00", "candidate_tree": "sha256:c", "round": 1,
                                 "reviews": [
            {"review_id": "A", "stage": "SPEC_COMPLIANCE", "context_id": "ctx-a", "run_id": "ra",
             "verdict": "PASS", "candidate_tree": "sha256:c", "summary": "A reviewed",
             "cases": ["A-T00-1", "A-T00-2"], "findings": []},
            {"review_id": "B", "stage": "CODE_QUALITY", "context_id": "ctx-b", "run_id": "rb",
             "verdict": "PASS", "candidate_tree": "sha256:c", "summary": "B reviewed",
             "cases": ["A-T00-1", "A-T00-2"], "findings": []},
        ]}]}
        write(rroot / "EXECUTION/REVIEW_RECEIPTS.json", json.dumps(review_doc, ensure_ascii=False))
        import review_check as _rc
        rmatrix = _rc.build_case_matrix(rroot)
        r_errors, _ = _rc.validate_records(review_doc["tasks"], _rc.load_plan_tasks(rroot),
                                           strict=True, matrix=rmatrix, max_rounds=2)
        gap_matrix = json.loads(json.dumps(rmatrix))
        gap_matrix["T00"][1]["status"] = "MISSING"
        gap_errors, _ = _rc.validate_records(review_doc["tasks"], _rc.load_plan_tasks(rroot),
                                             strict=True, matrix=gap_matrix, max_rounds=2)
        matrix_ok = (not r_errors
                     and all(row.get("status") == "PASS" for row in rmatrix.get("T00") or [])
                     and any("REVIEW_CASE_GAP" in e for e in gap_errors))
        results.append({"step": "tdd:review-matrix",
                        "status": "PASS" if matrix_ok else "FAIL",
                        "detail": f"matrix={rmatrix} errors={r_errors} gap={gap_errors}"})
        no_case_doc = json.loads(json.dumps(review_doc))
        no_case_doc["tasks"][0]["reviews"][0]["findings"] = [
            {"severity": "P1", "status": "OPEN", "gap_type": "IMPL"}]
        no_case_errors, _ = _rc.validate_records(no_case_doc["tasks"], _rc.load_plan_tasks(rroot),
                                                 strict=True, matrix=rmatrix, max_rounds=2)
        no_case_ok = any("finding without case_id" in e for e in no_case_errors)
        results.append({"step": "tdd:review-no-case",
                        "status": "PASS" if no_case_ok else "FAIL",
                        "detail": f"errors={no_case_errors}"})
        round_doc = json.loads(json.dumps(review_doc))
        round_doc["tasks"][0]["round"] = 3
        round_errors, _ = _rc.validate_records(round_doc["tasks"], _rc.load_plan_tasks(rroot),
                                               strict=True, matrix=rmatrix, max_rounds=2)
        rounds_ok = any("REVIEW_ROUNDS_EXCEEDED" in e for e in round_errors)
        results.append({"step": "tdd:review-rounds",
                        "status": "PASS" if rounds_ok else "FAIL",
                        "detail": f"errors={round_errors}"})

    # P2: M-gate merge behind the flag; statement/coverage ids survive.
    merge_plan = {
        "tdd_case_policy": "DERIVED_V1", "tdd_merge_m_gates": True,
        "tasks": [{"task_id": "T00", "start_id": "S", "quality_selection": [],
                   "acceptance_ids": ["A-T-T00-M1", "A-T-T00-M2", "A-T-T00-M3"]}],
        "starts": [{"start_id": "S", "task_ids": ["T00"]}],
        "acceptance": [
            {"acceptance_id": f"A-T-T00-M{i}", "task_id": "T00", "layer": "TASK_FOCUSED",
             "command": f"python3 tests/t.py -k M{i}", "oracle": f"statement {i}",
             "statement_ids": [f"REQ-{i}"], "required_artifacts": ["junit"],
             "operation_ids": ["store.add"]}
            for i in (1, 2, 3)],
        "coverage": [{"source_id": f"REQ-{i}", "task_id": "T00",
                      "case_ids": [f"A-T-T00-M{i}"]} for i in (1, 2, 3)],
    }
    merge_warnings = _ph.merge_statement_gates(merge_plan)
    merge_warnings_2 = _ph.merge_statement_gates(merge_plan)
    merged = [g for g in merge_plan["acceptance"] if g.get("acceptance_id") == "A-T-T00-M1"]
    merge_ok = (len(merge_plan["acceptance"]) == 1
                and bool(merged)
                and sorted(merged[0].get("statement_ids") or []) == ["REQ-1", "REQ-2", "REQ-3"]
                and sorted(merged[0].get("merged_from") or []) == ["A-T-T00-M1", "A-T-T00-M2", "A-T-T00-M3"]
                and merge_plan["tasks"][0]["acceptance_ids"] == ["A-T-T00-M1"]
                and merged[0].get("command") == "python3 tests/t.py"
                and not merge_warnings_2)
    results.append({"step": "tdd:m-gate-merge",
                    "status": "PASS" if merge_ok else "FAIL",
                    "detail": f"gates={merge_plan['acceptance']} warnings={merge_warnings} second={merge_warnings_2}"})
    cov_ok = (all(row.get("case_ids") == ["A-T-T00-M1"] for row in merge_plan["coverage"])
              and all(str(x) not in {"A-T-T00-M2", "A-T-T00-M3"}
                      for row in merge_plan["coverage"] for x in (row.get("case_ids") or [])))
    results.append({"step": "tdd:m-gate-coverage",
                    "status": "PASS" if cov_ok else "FAIL",
                    "detail": f"coverage={merge_plan['coverage']}"})


def audit_v519_probes(results):
    """Independent probes for the v5.19.0 audit findings (B02/B03/B04/B09/C01/C03/C04)."""
    import onepack as opmod
    import execution_gate
    import verify_work
    import changes_check

    def cli(root, *args):
        return run([str(CHECKS / "onepack.py"), *args, "--root", str(root)])

    def git(root, *args):
        return subprocess.run(["git", *args], cwd=root, text=True,
                              capture_output=True).stdout.strip()

    def commit(root, message):
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid",
                        "-c", "user.name=fixture", "commit", "-m", message],
                       cwd=root, capture_output=True)
        return git(root, "rev-parse", "HEAD")

    def make_runnable(root):
        make_chain_package(root)
        run([str(CHECKS / "build_onepack.py"), "--root", str(root), "--write"])
        write_legacy_approval(root)
        refresh_team_audit(root)
        prepare_run_package(root)
        acc_path = root / "EXECUTION/ACCEPTANCE.json"
        acc = json.loads(acc_path.read_text(encoding="utf-8"))
        for gate in acc.get("gates") or []:
            if isinstance(gate, dict):
                gate["command"] = "python3 -c \"print('ok')\""
        write(acc_path, json.dumps(acc, ensure_ascii=False, indent=2) + chr(10))

    def prepare_task(root, tid, rel, content):
        begin = cli(root, "run", "task-begin", "--task", tid, "--write")
        if begin[0] != 0:
            return begin
        write(root / rel, content)
        freeze = cli(root, "run", "task-freeze", "--task", tid, "--write")
        if freeze[0] != 0:
            return freeze
        doc = json.loads((root / "state/TASK_RUNS" / f"{tid}.json").read_text(encoding="utf-8"))
        candidate = str(doc["candidate"]["digest"])
        task = next(t for t in json.loads((root / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))["tasks"]
                    if str(t.get("task_id")) == tid)
        for aid in task.get("acceptance_ids") or []:
            art = f"evidence/{tid}/{aid}/junit"
            write(root / art, "ok\n")
            args = ["evidence", "run", "--task", tid, "--case", str(aid),
                    "--command", "python3 -c \"print('ok')\"",
                    "--artifact", art, "--candidate", candidate]
            if str(aid) == str((task.get("acceptance_ids") or [""])[0]):
                args += ["--tdd", "--equivalent-reason", "audit fixture non-behavior Task",
                         "--equivalent-reviewer", f"audit-equivalent-{tid}",
                         "--host-call-ref", f"host-equivalent-{tid}"]
            args += ["--write"]
            cli(root, *args)
        for role, reviewer in (("A", f"audit-a-{tid}"), ("B", f"audit-b-{tid}")):
            cli(root, "run", "task-review", "--task", tid, "--role", role,
                "--verdict", "PASS", "--reviewer", reviewer,
                "--summary", f"{role} reviewed {tid}", "--host-call-ref", f"host-{tid}-{role}",
                "--write")
        pre = cli(root, "run", "task-precommit", "--task", tid, "--write")
        if pre[0] != 0:
            return pre[0], pre[1]
        sha = commit(root, f"{tid} commit")
        code, out = cli(root, "run", "task-commit", "--task", tid, "--sha", sha, "--write")
        return code, out

    def rework_task(root, tid, rel, content):
        code, out = cli(root, "run", "task-rework", "--task", tid, "--reason", "audit rework", "--write")
        if code != 0:
            return code, out
        write(root / rel, content)
        freeze = cli(root, "run", "task-freeze", "--task", tid, "--write")
        if freeze[0] != 0:
            return freeze
        doc = json.loads((root / "state/TASK_RUNS" / f"{tid}.json").read_text(encoding="utf-8"))
        candidate = str(doc["candidate"]["digest"])
        task = next(t for t in json.loads((root / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))["tasks"]
                    if str(t.get("task_id")) == tid)
        for aid in task.get("acceptance_ids") or []:
            art = f"evidence/{tid}/{aid}/junit"
            write(root / art, "ok\n")
            args = ["evidence", "run", "--task", tid, "--case", str(aid),
                    "--command", "python3 -c \"print('ok')\"",
                    "--artifact", art, "--candidate", candidate]
            if str(aid) == str((task.get("acceptance_ids") or [""])[0]):
                args += ["--tdd", "--equivalent-reason", "audit rework equivalent",
                         "--equivalent-reviewer", f"audit-equivalent-{tid}-rw",
                         "--host-call-ref", f"host-equivalent-{tid}-rw"]
            args += ["--write"]
            cli(root, *args)
        for role, reviewer in (("A", f"audit-a-{tid}-rw"), ("B", f"audit-b-{tid}-rw")):
            cli(root, "run", "task-review", "--task", tid, "--role", role,
                "--verdict", "PASS", "--reviewer", reviewer,
                "--summary", f"{role} reviewed rework {tid}", "--host-call-ref", f"host-{tid}-{role}-rw",
                "--write")
        pre = cli(root, "run", "task-precommit", "--task", tid, "--write")
        if pre[0] != 0:
            return pre[0], pre[1]
        sha = commit(root, f"{tid} rework commit")
        return cli(root, "run", "task-commit", "--task", tid, "--sha", sha, "--write")

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "b02"
        root.mkdir()
        make_runnable(root)
        prep = prepare_task(root, "T00", "src/bootstrap/README.md", "# bootstrap v1\n")
        rework0 = rework_task(root, "T00", "src/bootstrap/README.md", "# bootstrap v2\n")
        done0 = cli(root, "run", "task-done", "--task", "T00", "--write")
        prep1 = prepare_task(root, "T01", "src/auth/auth.ts", "export const token = 'v1';\n")
        rework1 = rework_task(root, "T01", "src/auth/auth.ts", "export const token = 'v2';\n")
        done1 = cli(root, "run", "task-done", "--task", "T01", "--write")
        reopen = cli(root, "run", "task-reopen", "--task", "T01", "--reason", "stage defect", "--write")
        write(root / "src/auth/auth.ts", "export const token = 'v3';\n")
        reopen_freeze = cli(root, "run", "task-freeze", "--task", "T01", "--write")
        reopen_doc = json.loads((root / "state/TASK_RUNS/T01.json").read_text(encoding="utf-8"))
        reopen_candidate = str(reopen_doc["candidate"]["digest"])
        reopen_art = "evidence/T01/A-T01-1/junit"
        write(root / reopen_art, "ok\n")
        reopen_ev = cli(root, "evidence", "run", "--task", "T01", "--case", "A-T01-1",
                        "--command", "python3 -c \"print('ok')\"",
                        "--artifact", reopen_art, "--candidate", reopen_candidate,
                        "--tdd", "--equivalent-reason", "audit reopen equivalent",
                        "--equivalent-reviewer", "audit-equivalent-T01-rp",
                        "--host-call-ref", "host-equivalent-T01-rp", "--write")
        for role, reviewer in (("A", "audit-a-T01-rp"), ("B", "audit-b-T01-rp")):
            cli(root, "run", "task-review", "--task", "T01", "--role", role,
                "--verdict", "PASS", "--reviewer", reviewer,
                "--summary", f"{role} reviewed reopened T01",
                "--host-call-ref", f"host-T01-{role}-rp", "--write")
        reopen_pre = cli(root, "run", "task-precommit", "--task", "T01", "--write")
        reopen_sha = commit(root, "T01 reopened fix")
        reopen_commit = cli(root, "run", "task-commit", "--task", "T01", "--sha", reopen_sha, "--write")
        reopen_done = cli(root, "run", "task-done", "--task", "T01", "--write")
        head_tree = git(root, "rev-parse", "HEAD^{tree}")
        acc = json.loads((root / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        int_gate = next((g for g in acc.get("gates") or []
                         if str(g.get("acceptance_id") or g.get("gate_id")) == "A-START-00-INT"), {})
        for art in ("evidence/START_00/integration/junit", "evidence/START_00/integration/trace"):
            write(root / art, "ok\n")
        int_code, int_out = cli(root, "evidence", "run", "--task", "T00",
                                "--case", "A-START-00-INT",
                                "--command", str(int_gate.get("command") or "python3 -c \"print('ok')\""),
                                "--artifact", "evidence/START_00/integration/junit",
                                "--artifact", "evidence/START_00/integration/trace",
                                "--candidate", head_tree, "--write")
        close_code, close_out = cli(root, "run", "close", "--write")
        ok = (prep[0] == 0 and rework0[0] == 0 and done0[0] == 0
              and prep1[0] == 0 and rework1[0] == 0 and done1[0] == 0
              and reopen[0] == 0 and reopen_freeze[0] == 0 and reopen_ev[0] == 0
              and reopen_pre[0] == 0 and reopen_commit[0] == 0 and reopen_done[0] == 0
              and int_code == 0 and close_code == 0 and '"CLOSED_DONE"' in close_out)
        results.append({"step": "audit-v519:b02-committed-rework",
                        "status": "PASS" if ok else "FAIL",
                        "detail": f"prep={prep[0]} rework0={rework0[0]} done0={done0[0]} "
                                  f"prep1={prep1[0]} rework1={rework1[0]} done1={done1[0]} "
                                  f"reopen={reopen[0]}/{reopen_freeze[0]}/{reopen_ev[0]}/"
                                  f"{reopen_pre[0]}/{reopen_commit[0]}/{reopen_done[0]} "
                                  f"int={int_code} close={close_code} out={close_out[:600]}"})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "b03"
        root.mkdir()
        make_runnable(root)
        code, out = prepare_task(root, "T00", "src/bootstrap/README.md", "# bootstrap\n")
        done = cli(root, "run", "task-done", "--task", "T00", "--write")
        begin = cli(root, "run", "task-begin", "--task", "T01", "--write")
        write(root / "src/auth/auth.ts", "export const token = 'x';\n")
        freeze = cli(root, "run", "task-freeze", "--task", "T01", "--write")
        doc = json.loads((root / "state/TASK_RUNS/T01.json").read_text(encoding="utf-8"))
        candidate = str(doc["candidate"]["digest"])
        write(root / "evidence/T01/A-T01-1/junit", "ok\n")
        cli(root, "evidence", "run", "--task", "T01", "--case", "A-T01-1",
            "--command", "python3 -c \"print('ok')\"",
            "--artifact", "evidence/T01/A-T01-1/junit", "--candidate", candidate,
            "--tdd", "--equivalent-reason", "audit fixture non-behavior Task",
            "--equivalent-reviewer", "audit-equivalent-T01",
            "--host-call-ref", "host-equivalent-T01", "--write")
        preview = cli(root, "run", "task-review", "--task", "T01", "--role", "A",
                      "--verdict", "PASS", "--reviewer", "preview-a",
                      "--summary", "preview must not write", "--host-call-ref", "host-preview")
        receipts_path = root / "EXECUTION/REVIEW_RECEIPTS.json"
        preview_leaked = False
        if receipts_path.is_file():
            receipts = json.loads(receipts_path.read_text(encoding="utf-8"))
            preview_leaked = any(str(r.get("task_id")) == "T01"
                                 for r in receipts.get("tasks") or [] if isinstance(r, dict))
        for role, reviewer in (("A", "audit-a-T01"), ("B", "audit-b-T01")):
            cli(root, "run", "task-review", "--task", "T01", "--role", role,
                "--verdict", "PASS", "--reviewer", reviewer,
                "--summary", f"{role} reviewed T01", "--host-call-ref", f"host-T01-{role}", "--write")
        pre = cli(root, "run", "task-precommit", "--task", "T01", "--write")
        receipt = root / "EXECUTION/GATES/TASK-T01-PRECOMMIT.json"
        existed = receipt.is_file()
        if existed:
            receipt.unlink()
        sha = commit(root, "T01 without receipt")
        commit_code, commit_out = cli(root, "run", "task-commit", "--task", "T01", "--sha", sha, "--write")
        ok = (code == 0 and done[0] == 0 and begin[0] == 0 and freeze[0] == 0 and pre[0] == 0
              and existed and commit_code != 0 and "TASK_PRECOMMIT_RECEIPT_MISSING" in commit_out
              and preview[0] == 0 and not preview_leaked)
        results.append({"step": "audit-v519:b03-precommit-receipt",
                        "status": "PASS" if ok else "FAIL",
                        "detail": f"t00={code} done={done[0]} begin={begin[0]} freeze={freeze[0]} "
                                  f"pre={pre[0]} existed={existed} commit={commit_code} "
                                  f"preview={preview[0]}/{preview_leaked} "
                                  f"preout={pre[1][:500]} out={commit_out[:500]} beginout={begin[1][:300]}"})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "b04"
        root.mkdir()
        write(root / "construction/effective-plan.json", json.dumps({"compiler": {"kind": "fixture"}}))
        write(root / "evidence/fake.xml", "ordinary text\n")
        gate = execution_gate.Gate(root)
        gate.strict_evidence = True
        gate.package_strict = True
        record = {"evidence_id": "EV-1", "task_id": "T00", "case_id": "A", "result": "PASS",
                  "candidate_tree": "cand", "run_id": "run", "command": "true",
                  "artifacts": [{"path": "evidence/fake.xml"}],
                  "invocation_id": "INV", "command_sha256": "sha256:x",
                  "stdout_sha256": "sha256:x", "stderr_sha256": "sha256:x",
                  "started_at": "now", "finished_at": "now", "cwd": str(root), "exit_code": 0}
        errors = []
        gate._evidence(record, "T00", "cand", "T00/A", errors, {"command": "true"})
        b04_ok = (any("artifact row has no sha256" in e for e in errors)
                  and any("placeholder" in e or "no byte size" in e for e in errors))
        results.append({"step": "audit-v519:b04-strict-artifact",
                        "status": "PASS" if b04_ok else "FAIL",
                        "detail": str(errors)[:600]})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "b04b"
        root.mkdir()
        cases = {
            "junit.xml": '<testsuite tests="1" failures="0"/>',
            "business_oracle.json": json.dumps({
                "object_id": "order", "postcondition": "FAILED",
                "readback": {"visible": False}}),
            "security_report.json": json.dumps({
                "status": "PASS", "findings": [{"severity": "CRITICAL"}]}),
            "contract_report.json": json.dumps({"exit_code": 0}),
            "trace.zip": "x" * 64,
            "axe_report.json": json.dumps({"result": "FAIL", "violations": [1]}),
        }
        import artifact_check as _artifact_check
        problems = {}
        for name, body in cases.items():
            write(root / name, body)
            problems[name] = _artifact_check.validate_artifact(root, name, "")
        b04b_ok = all(problems.values())
        results.append({"step": "audit-v519:b04-artifact-formats",
                        "status": "PASS" if b04b_ok else "FAIL",
                        "detail": json.dumps(problems)[:1200]})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "b09"
        root.mkdir()
        write(root / "construction/effective-plan.json", json.dumps({"compiler": {"kind": "fixture"}}))
        gate = execution_gate.Gate(root)
        gate.task_by["T00"] = {"task_id": "T00", "tdd_cases": ["A", "B"],
                               "tdd_case_policy": "ENFORCE",
                               "TDD_or_equivalent_check": "RED/GREEN",
                               "acceptance_ids": ["A", "B"]}
        gate.package_strict = True
        gate.strict_evidence = True
        record = {"kind": "TDD", "case_id": "A", "equivalent_check": True,
                  "equivalent_reason": "claimed", "equivalent_review": {
                      "reviewer": "r", "host_call_ref": "h", "candidate_digest": "cand"}}
        errors = []
        gate._tdd("T00", "cand", [record], errors)
        b09_ok = (any("missing per-case" in e for e in errors)
                  and any("equivalent_check is not allowed" in e for e in errors))
        results.append({"step": "audit-v519:b09-multi-case-tdd",
                        "status": "PASS" if b09_ok else "FAIL",
                        "detail": str(errors)[:600]})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "c01"
        root.mkdir()
        write(root / "construction/effective-plan.json", json.dumps({
            "deployment_contract": {"applicability": "NOT_APPLICABLE",
                                    "reason": "custom release path fixture",
                                    "absence_evidence": "no deployable target in fixture",
                                    "na_approval": {"reviewer": "fixture-release-reviewer",
                                                    "reason": "record-only fixture",
                                                    "evidence": "docs/ui-skill"},
                                    "release": {"record_path": "evidence/custom/release.json"}}}))
        write(root / "EXECUTION/STARTS.json", json.dumps({"starts": [
            {"start_id": "START_00", "start_status": "CLOSED_DONE"}]}))
        write(root / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T00", "status": "DONE"}]}))
        write(root / "evidence/custom/rc.json", json.dumps({
            "artifact_digest": "sha256:" + "a" * 64,
            "run_id": "RC-CUSTOM", "observed_postcondition": "same artifact replayed",
            "evidence_origin": "PRODUCT"}))
        write(root / "evidence/custom/release.json", json.dumps({
            "release_id": "REL-CUSTOM", "artifact_digest": "sha256:" + "a" * 64,
            "same_artifact": True, "authorization_ref": "AUTH-1",
            "rc_receipt": "evidence/custom/rc.json",
            "go_no_go": "GO", "rollback": "restore",
            "authorization_granted_at": "2026-01-01T00:00:00Z",
            "released_at": "2026-01-01T01:00:00Z",
            "signoff": {"approver": "release-approver", "role": "RELEASE_MANAGER",
                        "reviewer": "independent-reviewer", "prepared_by": "preparer",
                        "separation_of_duties": True},
            "db_guard": {"backup": "backup-1", "recovery": "restore-tested",
                         "migration_id": "MIG-1", "irreversible": False}}))
        op = opmod.OnePack(root)
        op.generated = True
        op.check_release_record()
        c01_ok = not any(f.get("code") in {"RELEASE_RECORD_INVALID", "RELEASE_RECORD_CONFLICT"}
                         for f in op.findings)
        results.append({"step": "audit-v519:c01-custom-release",
                        "status": "PASS" if c01_ok else "FAIL",
                        "detail": str(op.findings)[:600]})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "c03"
        root.mkdir()
        write(root / "state/STATE.json", json.dumps({"current_start": "UNKNOWN"}))
        write(root / "EXECUTION/STARTS.json", json.dumps({"starts": [
            {"start_id": "START_00", "status": "CLOSED_DONE"}]}))
        write(root / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T00", "start_id": "START_00", "status": "DONE",
             "acceptance_ids": ["A"]}]}))
        write(root / "EXECUTION/COVERAGE.json", json.dumps({"requirements": [
            {"source_id": "S", "task_id": "T00", "coverage": "COVERED", "evidence_id": "E"}]}))
        write(root / "EXECUTION/ACCEPTANCE.json", json.dumps({"gates": [
            {"gate_id": "A", "status": "PASS", "evidence_id": "E",
             "layer": "START_INTEGRATION", "task_ids": ["T00"],
             "required_artifacts": ["junit"]}]}))
        write(root / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [
            {"evidence_id": "E", "task_id": "T00", "case_id": "A", "result": "PASS",
             "artifacts": [{"path": "evidence/T00/A/junit",
                            "sha256": "sha256:x", "exists": True}]}]}))
        report = verify_work.collect(root, "current")
        c03_ok = report.get("result") != "CONVERGED" and any(
            "current_start" in str(x) for x in (report.get("missing_sources") or []))
        results.append({"step": "audit-v519:c03-unknown-current-start",
                        "status": "PASS" if c03_ok else "FAIL",
                        "detail": json.dumps({"result": report.get("result"),
                                              "missing": report.get("missing_sources")})[:600]})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "b06"
        root.mkdir()
        a = {"head": "h", "tree": "t", "worktree": [
            {"path": "tool.sh", "digest": "sha256:x", "mode": "100644"}]}
        b = {"head": "h", "tree": "t", "worktree": [
            {"path": "tool.sh", "digest": "sha256:x", "mode": "100755"}]}
        b06_ok = opmod.OnePack.candidate_content_digest(a) != opmod.OnePack.candidate_content_digest(b)
        results.append({"step": "audit-v519:b06-mode-identity",
                        "status": "PASS" if b06_ok else "FAIL",
                        "detail": "file mode is part of the candidate content identity"})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "b07"
        root.mkdir()
        risk_tasks = [{"quality_selection": [{"technique": "SECURITY", "decision": "REQUIRED"}]}]
        low_tasks = [{"quality_selection": [{"technique": "API_CONTRACT", "decision": "REQUIRED"}]}]
        risk = opmod.OnePack.task_stage_review_mode(
            {"stage_review_mode": "RISK_DERIVED"}, risk_tasks)
        low = opmod.OnePack.task_stage_review_mode(
            {"stage_review_mode": "RISK_DERIVED"}, low_tasks)
        reuse_missing = opmod.OnePack.stage_reuse_problem({"risk": "medium"}, risk_tasks)
        reuse_present = opmod.OnePack.stage_reuse_problem(
            {"risk": "medium", "no_new_stage_risk_reason": "no new consumer"}, risk_tasks)
        b07_ok = (risk == "STAGE_AB_REQUIRED" and low == "REUSE_VALID_TASK_REVIEWS"
                  and reuse_missing == "STAGE_REUSE_REASON_REQUIRED"
                  and reuse_present is None)
        results.append({"step": "audit-v519:b07-stage-risk-mode",
                        "status": "PASS" if b07_ok else "FAIL",
                        "detail": f"risk={risk} low={low}"})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "c02"
        root.mkdir()
        write(root / "construction/effective-plan.json", json.dumps({
            "deployment_contract": {"applicability": "REQUIRED", "required_stages": ["RC_INDEPENDENT"]},
            "runtime_data_policy": {"mode": "REAL_ONLY"}}))
        write(root / "evidence/rc.txt", "not executed\n")
        write(root / "EXECUTION/RELEASE.json", json.dumps({
            "release_id": "REL-FAKE", "artifact_digest": "not-a-hash",
            "same_artifact": True, "authorization_ref": "absent",
            "rc_receipt": "absent", "go_no_go": "GO", "rollback": "absent",
            "stages": [{"stage_id": "RC_INDEPENDENT", "verdict": "PASS",
                        "evidence_ref": "evidence/rc.txt",
                        "artifact_digest": "not-a-hash"}]}))
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(root)])
        c02_ok = code != 0 and ("not a real digest" in out or "placeholder" in out
                                or "not an executed result" in out)
        results.append({"step": "audit-v519:c02-release-record-claims",
                        "status": "PASS" if c02_ok else "FAIL",
                        "detail": out[:800]})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "b07b"
        root.mkdir()
        plan_digest = "sha256:" + "b" * 64
        write(root / "construction/effective-plan.json", json.dumps({
            "plan_digest": plan_digest,
            "starts": [{"start_id": "START_00", "task_ids": ["T00"],
                        "integration_acceptance_id": "A",
                        "stage_review_mode": "STAGE_AB_REQUIRED"}],
            "tasks": [{"task_id": "T00", "start_id": "START_00"}]}))
        write(root / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T00", "start_id": "START_00", "status": "DONE"}]}))
        write(root / "EXECUTION/AUTHORIZATION.json", json.dumps({
            "status": "GRANTED", "authorization_id": "AUTH-1", "granted_by": "owner",
            "budget": {"limit": 0}, "terminal": "DONE",
            "package_digest": plan_digest, "plan_digest": plan_digest,
            "scope": {"starts": ["START_00"]}}))
        subprocess.run(["git", "init"], cwd=root, capture_output=True)
        write(root / "README.md", "stage review fixture\n")
        commit(root, "stage base")
        op = opmod.OnePack(root)
        reject = op.run_task_stage_review("START_00", "A", "REJECT", "stage-a",
                                          "integration defect", "host-a", "ctx-a", write=True)
        pass_b = op.run_task_stage_review("START_00", "B", "PASS", "stage-b",
                                          "engineering ok", "host-b", "ctx-b", write=True)
        pass_a = op.run_task_stage_review("START_00", "A", "PASS", "stage-a",
                                          "defect fixed", "host-a2", "ctx-a2", write=True)
        stage_doc = json.loads((root / "EXECUTION/STAGE_REVIEWS.json").read_text(encoding="utf-8"))
        reviews = stage_doc["starts"][0]["reviews"]
        superseded = [r for r in reviews if r.get("stage") == "A" and r.get("verdict") == "REJECT"
                      and r.get("superseded_by")]
        tree = git(root, "rev-parse", "HEAD^{tree}")
        write(root / "README.md", "stage review fixture fixed\n")
        commit(root, "stage fix")
        tree2 = git(root, "rev-parse", "HEAD^{tree}")
        pass_a2 = op.run_task_stage_review("START_00", "A", "PASS", "stage-a",
                                           "tree changed and fixed", "host-a3", "ctx-a3", write=True)
        pass_b2 = op.run_task_stage_review("START_00", "B", "PASS", "stage-b",
                                           "tree changed engineering ok", "host-b3", "ctx-b3", write=True)
        gate = execution_gate.Gate(root)
        errors = []
        gate._stage_review("START_00", tree2, errors)
        stage_doc = json.loads((root / "EXECUTION/STAGE_REVIEWS.json").read_text(encoding="utf-8"))
        rec = stage_doc["starts"][0]
        b07b_ok = (isinstance(reject[0], dict) and not reject[1]
                   and isinstance(pass_b[0], dict) and not pass_b[1]
                   and isinstance(pass_a[0], dict) and not pass_a[1]
                   and isinstance(pass_a2[0], dict) and not pass_a2[1]
                   and isinstance(pass_b2[0], dict) and not pass_b2[1]
                   and bool(superseded) and tree != tree2
                   and bool(rec.get("history")) and not errors)
        results.append({"step": "audit-v519:b07-stage-reject-recovery",
                        "status": "PASS" if b07b_ok else "FAIL",
                        "detail": f"reject={bool(reject[0])}/{reject[1]} "
                                  f"pass_b={bool(pass_b[0])}/{pass_b[1]} "
                                  f"pass_a={bool(pass_a[0])}/{pass_a[1]} "
                                  f"pass_a2={bool(pass_a2[0])}/{pass_a2[1]} "
                                  f"pass_b2={bool(pass_b2[0])}/{pass_b2[1]} "
                                  f"trees={tree != tree2} history={bool(rec.get('history'))} "
                                  f"superseded={bool(superseded)} errors={errors}"})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "b07c"
        root.mkdir()
        plan_digest = "sha256:" + "c" * 64
        write(root / "construction/effective-plan.json", json.dumps({
            "plan_digest": plan_digest,
            "starts": [{"start_id": "START_00", "task_ids": ["T00"]}],
            "tasks": [{"task_id": "T00", "start_id": "START_00"}]}))
        write(root / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T00", "start_id": "START_00", "status": "DONE"}]}))
        write(root / "EXECUTION/AUTHORIZATION.json", json.dumps({
            "status": "GRANTED", "authorization_id": "AUTH-1", "granted_by": "owner",
            "budget": {"limit": 0}, "terminal": "DONE",
            "package_digest": plan_digest, "plan_digest": plan_digest,
            "scope": {"starts": ["START_00"]}}))
        subprocess.run(["git", "init"], cwd=root, capture_output=True)
        write(root / "README.md", "done task\n")
        sha = commit(root, "done task commit")
        tree = git(root, "rev-parse", "HEAD^{tree}")
        run_doc = {
            "schema_version": "1.0", "kind": "TASK_RUN", "run_id": "TASK-RUN-OLD",
            "task_id": "T00", "start_id": "START_00", "status": "DONE",
            "candidate": {"digest": "sha256:candidate", "head": sha, "tree": tree,
                          "worktree": []},
            "baseline": {"head": sha, "tree": tree, "worktree": []},
            "admission_baseline": {"head": sha, "tree": tree, "worktree": []},
            "chain_anchor": sha, "changed_paths": ["README.md"],
            "reviews": [{"role": "A", "verdict": "PASS", "reviewer": "a"},
                        {"role": "B", "verdict": "PASS", "reviewer": "b"}],
            "commit": {"sha": sha, "tree": tree},
            "history": [],
        }
        write(root / "state/TASK_RUNS/T00.json", json.dumps(run_doc))
        op = opmod.OnePack(root)
        reopened, reopen_errs = op.run_task_reopen("T00", "stage defect", write=True)
        status = (reopened or {}).get("status") if isinstance(reopened, dict) else None
        b07c_ok = (not reopen_errs and status == "ADMITTED"
                   and any(h.get("status") == "DONE" for h in (reopened or {}).get("history", [])))
        results.append({"step": "audit-v519:b07-done-reopen",
                        "status": "PASS" if b07c_ok else "FAIL",
                        "detail": f"status={status} errs={reopen_errs}"})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "b05"
        root.mkdir()
        plan_digest = "sha256:" + "d" * 64
        write(root / "construction/effective-plan.json", json.dumps({
            "plan_digest": plan_digest,
            "starts": [{"start_id": "START_00", "task_ids": ["T00"]}],
            "tasks": [{"task_id": "T00", "start_id": "START_00",
                        "review_mode": "HOST_CALL_REQUIRED"}]}))
        write(root / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T00", "start_id": "START_00", "status": "IN_PROGRESS"}]}))
        write(root / "EXECUTION/AUTHORIZATION.json", json.dumps({
            "status": "GRANTED", "authorization_id": "AUTH-1", "granted_by": "owner",
            "budget": {"limit": 0}, "terminal": "DONE",
            "package_digest": plan_digest, "plan_digest": plan_digest,
            "scope": {"starts": ["START_00"]}}))
        write(root / "state/TASK_RUNS/T00.json", json.dumps({
            "schema_version": "1.0", "kind": "TASK_RUN", "run_id": "RUN-1",
            "task_id": "T00", "start_id": "START_00", "status": "FROZEN",
            "candidate": {"digest": "sha256:candidate"}, "reviews": [],
            "commit": None}))
        write(root / "review-a.py", "import json\nprint(json.dumps({'role':'A','reviewer':'host-a',"
              "'verdict':'PASS','summary':'host A checked','context_id':'ctx-a',"
              "'host_call_ref':'call-a','candidate_digest':'sha256:candidate'}))\n")
        write(root / "review-b.py", "import json\nprint(json.dumps({'role':'B','reviewer':'host-b',"
              "'verdict':'PASS','summary':'host B checked','context_id':'ctx-b',"
              "'host_call_ref':'call-b','candidate_digest':'sha256:candidate'}))\n")
        op = opmod.OnePack(root)
        ra, rea = op.run_task_review("T00", "A", "", "", write=True,
                                     invoke_reviewer="python3 review-a.py")
        rb, reb = op.run_task_review("T00", "B", "", "", write=True,
                                     invoke_reviewer="python3 review-b.py")
        rec = json.loads((root / "EXECUTION/REVIEW_RECEIPTS.json").read_text(encoding="utf-8"))
        rows = rec.get("tasks", [{}])[0].get("reviews") or []
        host_paths = [r.get("host_receipt_path") for r in rows]
        gate = execution_gate.Gate(root)
        gate.task_by["T00"] = {"task_id": "T00", "review_mode": "HOST_CALL_REQUIRED",
                               "candidate_tree": "sha256:candidate"}
        errors = []
        gate._reviews("T00", "sha256:candidate", errors)
        b05_ok = (not rea and not reb and len(rows) == 2
                  and all(host_paths) and not any("HOST_REVIEW" in e for e in errors))
        results.append({"step": "audit-v519:b05-host-review-call",
                        "status": "PASS" if b05_ok else "FAIL",
                        "detail": f"a={rea} b={reb} rows={len(rows)} paths={host_paths} "
                                  f"errors={errors[:4]}"})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "c04"
        root.mkdir()
        for cap in ("orders", "payments"):
            write(root / f"CHANGES/add-x/specs/{cap}/spec.md",
                  "## ADDED Requirements\n\n### Requirement: Authorize\n\n"
                  "The system SHALL authorize.\n\n#### Scenario: A\n\n- **WHEN** x\n- **THEN** y\n")
        write(root / "CHANGES/add-x/proposal.md",
              "# Add\n\n## Why\n\nx\n\n## What Changes\n\nx\n\n## Impact\n\nx\n")
        write(root / "CHANGES/add-x/tasks.md", "# Tasks\n\n## 1. X\n\n- [x] 1.1 do\n")
        write(root / "CHANGES/add-x/verification.md",
              "# Verification\n\n## Requirements\n\n"
              "| Requirement | Type | Implementation | Test | Evidence | Status |\n"
              "|---|---|---|---|---|---|\n"
              "| Authorize | ADDED | src/missing.py | tests/missing.py | evidence/missing.json | VERIFIED |\n")
        for cap in ("orders", "payments"):
            write(root / f"CHANGES/specs/{cap}/spec.md", "# base\n")
        report, errors = changes_check.do_verify(root, "add-x")
        c04_ok = report.get("result") == "FAIL" and any(
            f.get("code") in {"VERIFICATION_CAPABILITY_MISSING", "REQ_NOT_VERIFIED",
                              "REQ_REFERENCE_UNRESOLVED"}
            for f in report.get("findings") or [])
        results.append({"step": "audit-v519:c04-cross-domain-requirement",
                        "status": "PASS" if c04_ok else "FAIL",
                        "detail": json.dumps({"result": report.get("result"),
                                              "findings": report.get("findings")})[:800]})

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "c04b"
        root.mkdir()
        for cap in ("orders", "payments"):
            write(root / f"CHANGES/add-x/specs/{cap}/spec.md",
                  "## ADDED Requirements\n\n### Requirement: Authorize\n\n"
                  "The system SHALL authorize.\n\n#### Scenario: A\n\n- **WHEN** x\n- **THEN** y\n")
            write(root / f"CHANGES/specs/{cap}/spec.md", "# base\n\n## Requirements\n")
        write(root / "CHANGES/add-x/proposal.md",
              "# Add\n\n## Why\n\nx\n\n## What Changes\n\nx\n\n## Impact\n\nx\n")
        write(root / "CHANGES/add-x/tasks.md", "# Tasks\n\n## 1. X\n\n- [x] 1.1 do\n")
        write(root / "CHANGES/add-x/verification.md",
              "# Verification\n\n## Requirements\n\n"
              "| Requirement | Capability | Type | Implementation | Test | Evidence | Status |\n"
              "|---|---|---|---|---|---|---|\n"
              "| Authorize | orders | ADDED | TASK-nonexistent | TASK-nonexistent | EV-nonexistent | VERIFIED |\n"
              "| Authorize | payments | ADDED | TASK-nonexistent | TASK-nonexistent | EV-nonexistent | VERIFIED |\n")
        report, errors = changes_check.do_verify(root, "add-x")
        archive_report, archive_errors = changes_check.do_archive(root, "add-x", None, True)
        c04b_ok = (report.get("result") == "FAIL"
                   and archive_report.get("result") == "FAIL"
                   and any(f.get("code") == "REQ_REFERENCE_UNRESOLVED"
                           for f in report.get("findings") or [])
                   and not (root / "CHANGES/archive").exists())
        results.append({"step": "audit-v519:c04-id-references",
                        "status": "PASS" if c04b_ok else "FAIL",
                        "detail": json.dumps({"verify": report.get("result"),
                                              "archive": archive_report.get("result"),
                                              "findings": report.get("findings"),
                                              "archive_errors": archive_errors})[:1000]})



def vertical_slice_probes(results):
    import copy
    import onepack

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        def store(name, data):
            write(root / name, json.dumps(data))

        tasks = []
        pages, journeys, objects, transactions, registry = [], [], [], [], []
        for name in ("order", "refund"):
            tid = name + "-command"
            tasks.append({"task_id": tid, "start_id": name, "transaction_id": name, "business_object": name})
            objects.append({"object_id": name, "owner_task": tid})
            transactions.append({"transaction_id": name, "owner_task": tid, "objects": [name],
                                 "readback": name + ".get"})
            pages.append({"page_id": name, "owner_task": "surface", "source_of_truth": name})
            journeys.append({"journey_id": name, "pages": [name], "objects": [name]})
            registry.append({"journey_id": name, "focused_tasks": ["surface"]})
        surface = {"task_id": "surface", "start_id": "ui", "page_ids": ["order", "refund"],
                   "e2e_binding": {"mode": "REQUIRED_FOCUSED", "cases": []}}
        tasks.append(surface)
        starts = [{"start_id": "order"}, {"start_id": "refund"},
                  {"start_id": "ui", "depends_on": ["order", "refund"]}]
        plan = {"starts": starts, "tasks": tasks, "journey_registry": registry}
        for name, rows in (("objects", objects), ("pages", pages), ("transactions", transactions)):
            store("MODEL/" + name + ".json", {name: rows})

        def check(label, expected):
            store("MODEL/journeys.json", {"journeys": journeys})
            store("construction/effective-plan.json", plan)
            pack = onepack.OnePack(root)
            pack.generated = True
            pack.check_task_slicing(tasks)
            hits = {(f["code"], f["path"]) for f in pack.findings
                    if f["code"].startswith(("SLICE_", "START_SURFACE_")) and f["severity"] == "P1"}
            results.append({"step": "slicing:" + label, "status": "PASS" if hits == expected else "FAIL",
                            "detail": str(sorted(hits))})

        check("unbound-surface", {("SLICE_JOURNEY_OUTCOME", "order"),
                                  ("SLICE_JOURNEY_OUTCOME", "refund"), ("START_SURFACE_OUTCOMES", "ui")})
        for page in pages:
            page.pop("owner_task")
        store("MODEL/pages.json", {"pages": pages})
        starts[-1]["dependencies"] = starts[-1].pop("depends_on")
        check("effective-stage-dependencies", {("SLICE_JOURNEY_OUTCOME", "order"),
                                               ("SLICE_JOURNEY_OUTCOME", "refund"), ("START_SURFACE_OUTCOMES", "ui")})
        for j in journeys:
            jid = j["journey_id"]
            j.update(result_transaction_id=jid, result_object_id=jid, result_postcondition=jid + " confirmed")
            surface["e2e_binding"]["cases"].append({"case_id": jid, "journey_id": jid,
                "technique": "E2E_BEHAVIOR", "command": "pytest tests/ui.py", "test_path": "tests/ui.py",
                "browser_project": "chromium", "expected": {"readback": jid + ".get", "postcondition": jid + " confirmed"}})
        check("late-unowned", {("SLICE_RESULT_HANDOFF", "order"), ("SLICE_RESULT_HANDOFF", "refund"),
                               ("SLICE_TASK_MULTIPLE_RESULTS", "surface")})
        # The same three-Task stage size is valid in both business stages.
        tasks.remove(surface)
        for task, j in zip(tasks[:], journeys):
            jid = j["journey_id"]
            ui = copy.deepcopy(surface)
            ui.update(task_id=jid + "-ui", start_id=jid, page_ids=[jid], depends_on=[task["task_id"]])
            ui["e2e_binding"]["cases"] = [c for c in ui["e2e_binding"]["cases"] if c["journey_id"] == jid]
            tasks.extend([ui, {"task_id": jid + "-support", "start_id": jid}])
            next(p for p in pages if p["page_id"] == jid)["owner_task"] = ui["task_id"]
            next(r for r in registry if r["journey_id"] == jid)["focused_tasks"] = [ui["task_id"]]
        store("MODEL/pages.json", {"pages": pages})
        check("vertical-three", set())
        case = tasks[2]["e2e_binding"]["cases"][0]
        case["expected"]["readback"] = "catalog.list"
        check("wrong-readback", {("SLICE_RESULT_CASE", "order")})
        case["expected"]["readback"] = "order.get"
        shared = copy.deepcopy(journeys[0])
        shared["journey_id"] = "order-mobile"
        journeys.append(shared)
        registry.append({"journey_id": "order-mobile", "focused_tasks": ["order-ui"]})
        tasks[2]["e2e_binding"]["cases"].append(dict(case, case_id="mobile", journey_id="order-mobile"))
        check("shared-result", set())
        journeys[1]["result_transaction_id"] = "order"
        check("unrelated-result-object", {("SLICE_JOURNEY_OUTCOME", "refund")})
        journeys[1]["result_transaction_id"] = "refund"
        tasks[2]["start_id"] = "ui"
        tasks[0]["e2e_binding"] = {"mode": "DEFERRED_TO_SURFACE", "deferred_to": ["order-ui"]}
        deferred_errors = {("SLICE_DEFERRED_SERVICE_GATE", "order-command"),
                           ("SLICE_DEFERRED_STAGE_COMMITMENT", "order"),
                           ("SLICE_DEFERRED_STAGE_COMMITMENT", "order-mobile")}
        check("handoff-alone", deferred_errors)
        starts[-1]["integration_journeys"] = ["order", "order-mobile"]
        starts[0]["integration_journeys"] = ["order"]
        check("premature-journey", {("SLICE_JOURNEY_NOT_READY", "order/order"),
                                    ("SLICE_DEFERRED_SERVICE_GATE", "order-command")})
        starts[0]["integration_journeys"] = []
        for name, producer in zip(("order", "refund"), tasks[:2]):
            producer["test_paths"] = ["tests/" + name + ".py"]
            transactions[0 if name == "order" else 1]["command"] = name + ".write"
        store("MODEL/transactions.json", {"transactions": transactions})
        source_rows = [{"statement_id": "REQ-" + name, "task_id": name + "-command",
                        "class": "MUST", "text": name + " service confirms the same record",
                        "case_ids": ["AC-" + name]} for name in ("order", "refund")]
        store("EXECUTION/SOURCE_INDEX/prd.json", {"kind": "PRD", "source_id": "prd", "statements": source_rows})
        gates = [{"acceptance_id": "AC-" + name, "task_id": name + "-command", "layer": "TASK_FOCUSED",
                  "first_run_due": "TASK", "command": "pytest tests/" + name + ".py", "oracle": name + " is confirmed",
                  "operation_ids": [name + ".write"], "readback": name + ".get",
                  "required_artifacts": ["junit", "readback"]} for name in ("order", "refund")]
        plan["acceptance"] = gates
        tasks[0]["e2e_binding"]["service_acceptance_id"] = "AC-order"
        check("explicit-handoff", set())
        # Pre-audit reads projected gates from the ledger, while the compiler reads mapping.acceptance.
        plan.pop("acceptance")
        store("EXECUTION/ACCEPTANCE.json", {"gates": [dict(g, gate_id=g["acceptance_id"],
              task_ids=[g["task_id"]], acceptance_id=None) for g in gates]})
        check("projected-service-gate", set())
        plan["acceptance"] = gates
        starts[1]["integration_journeys"] = ["refund"]
        pages[1]["owner_task"] = "order-ui"
        store("MODEL/pages.json", {"pages": pages})
        check("local-case-future-page", {("SLICE_JOURNEY_NOT_READY", "refund/refund")})
        pages[1]["owner_task"] = "refund-ui"
        store("MODEL/pages.json", {"pages": pages})
        starts[1]["integration_journeys"] = []
        gates[0]["readback"] = "catalog.list"
        check("unrelated-service-gate", {("SLICE_DEFERRED_SERVICE_GATE", "order-command")})
        gates[0]["readback"] = "order.get"
        source_rows[0]["case_ids"] = []
        store("EXECUTION/SOURCE_INDEX/prd.json", {"kind": "PRD", "source_id": "prd", "statements": source_rows})
        check("unbound-service-source", {("SLICE_DEFERRED_SERVICE_GATE", "order-command")})
        source_rows[0]["case_ids"] = ["AC-order"]
        store("EXECUTION/SOURCE_INDEX/prd.json", {"kind": "PRD", "source_id": "prd", "statements": source_rows})
        tasks[4]["start_id"] = "ui"
        tasks[1]["e2e_binding"] = {"mode": "DEFERRED_TO_SURFACE", "deferred_to": ["refund-ui"],
                                   "service_acceptance_id": "AC-refund"}
        starts[-1]["integration_journeys"].append("refund")
        plan["delta"] = {"mode": "GREENFIELD"}
        check("greenfield-all-pages-late", {("START_SURFACE_FIRST_SLICE", "ui")})
        plan["delta"] = {"mode": "CHANGE"}
        check("existing-services-new-client", set())
        plan["delta"] = {"mode": "GREENFIELD"}
        starts[-1]["integration_acceptance_id"] = "A-ui-INT"
        starts[-1]["stage_scope"] = {"separate_client_source_id": "DEC-client"}
        check("unresolved-client-decision", {("START_SURFACE_FIRST_SLICE", "ui")})
        source_rows.append({"statement_id": "DEC-client", "class": "DECISION", "task_id": "order-ui",
                            "text": "Deliver the client after both independently accepted services.",
                            "case_ids": ["A-ui-INT"]})
        store("EXECUTION/SOURCE_INDEX/prd.json", {"kind": "PRD", "source_id": "prd", "statements": source_rows})
        plan["acceptance"].append({"acceptance_id": "A-ui-INT", "task_id": "order-ui",
                                   "layer": "START_INTEGRATION", "first_run_due": "START_CLOSE"})
        check("source-staged-client", set())
        starts[-1]["dependencies"] = []
        tasks[2]["depends_on"] = []
        check("handoff-missing-dependency", {("SLICE_RESULT_HANDOFF", "order"),
                                              ("SLICE_RESULT_HANDOFF", "order-mobile")})


def audit_v5262_probes(results):
    """Regression probes for the 2026-12-07 v5.26.2 full-chain findings."""
    import artifact_check
    import execution_gate

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)

        # F1/F2: one source location derives several independently assigned
        # obligations; compile/package keep the authored oracle and expected.
        f1 = base / "f1"
        source = ("# P\n\n必须保留支付记录，且必须保证回调重放只入账一次。\n\n"
                  "系统必须记录支付流水。\n")
        write_compiler_fixture(f1, source=source)
        idx = load_source_index(f1, "PRD")
        multi = [b for b in idx.get("blocks") or [] if (b.get("obligation_count") or 1) > 1]
        multi_rows = [s for s in idx.get("statements") or []
                      if multi and s.get("block_id") == multi[0].get("block_id")]
        f1_ok = (len(multi) == 1 and len(multi_rows) == 2
                 and len({s.get("statement_id") for s in multi_rows}) == 2
                 and all(s.get("class") == "MUST" for s in multi_rows)
                 and len({tuple(s.get("case_ids") or []) for s in multi_rows}) == 2)
        results.append({"step": "audit-v5262:f1-multi-obligation",
                        "status": "PASS" if f1_ok else "FAIL",
                        "detail": f"multi_blocks={len(multi)} rows={[(s.get('class'), s.get('case_ids')) for s in multi_rows]}"})

        mapping_path = f1 / "construction/PLAN_MAPPING.json"
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        oracle = ("After the payment callback is delivered twice, the ledger contains "
                  "exactly one capture for the order.")
        stage_id = "A-START_00-INT"
        mapping["starts"][0]["integration_acceptance_id"] = stage_id
        mapping["acceptance"].append({
            "acceptance_id": stage_id, "layer": "START_INTEGRATION", "task_id": "T00",
            "task_ids": ["T00"], "command": "pnpm test tests/orders.spec.ts",
            "oracle": oracle, "required_artifacts": ["junit", "trace"]})
        expected = {"readback": "order.get", "postcondition": "The captured order reads PAID."}
        case = {"case_id": "E2E-receipt", "journey_id": "checkout_flow",
                "technique": "E2E_BEHAVIOR", "test_path": "tests/receipt.spec.ts",
                "command": "pnpm test tests/receipt.spec.ts", "browser_project": "chromium",
                "assertion": "The receipt is visible.", "expected": expected}
        mapping["tasks"][0]["e2e_binding"] = {"mode": "REQUIRED_FOCUSED", "cases": [case]}
        write(mapping_path, json.dumps(mapping, ensure_ascii=False, indent=2) + chr(10))
        write_semantic_promotions(f1)
        run([str(CHECKS / "build_plan.py"), "--root", str(f1), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(f1), "--write"])
        acc = json.loads((f1 / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        built = next(g for g in acc.get("gates") or []
                     if (g.get("gate_id") or g.get("acceptance_id")) == stage_id)
        built_case = next(g for g in acc.get("gates") or []
                          if (g.get("gate_id") or g.get("acceptance_id")) == "E2E-receipt")
        effective = json.loads((f1 / "construction/effective-plan.json").read_text(encoding="utf-8"))
        assembled = next(s for s in effective.get("starts") or []
                         if s.get("start_id") == "START_00").get("integration_gate") or {}
        f2_ok = (built.get("oracle") == oracle and assembled.get("oracle") == oracle
                 and built.get("command") == "pnpm test tests/orders.spec.ts"
                 and built_case.get("expected") == expected)
        results.append({"step": "audit-v5262:f2-authored-oracle-expected",
                        "status": "PASS" if f2_ok else "FAIL",
                        "detail": f"executor={built.get('oracle')!r} expected={built_case.get('expected')!r}"})

        # F3: a specified zero is a result; opposite observations are rejected.
        f3 = base / "f3"
        f3_cases = {
            "zero_zero": ({"object_id": "delivery.package", "status": "PASS",
                           "postcondition": "Zero successor packages exist.",
                           "readback": {"successor_count": 0}}, False),
            "zero_one": ({"object_id": "delivery.package", "status": "PASS",
                          "postcondition": "Zero successor packages exist.",
                          "readback": {"successor_count": 1}}, True),
            "one_zero": ({"object_id": "delivery.package", "status": "PASS",
                          "postcondition": "Exactly one successor package exists.",
                          "readback": {"successor_count": 0}}, True),
            "expected_mismatch": ({"object_id": "delivery.package", "status": "PASS",
                                   "postcondition": "Exactly one successor package exists.",
                                   "expected": {"successor_count": 1},
                                   "readback": {"successor_count": 0}}, True),
            "expected_missing_field": ({"object_id": "delivery.package", "status": "PASS",
                                        "postcondition": "Exactly one successor package exists.",
                                        "expected": {"successor_count": 1},
                                        "readback": {"other": 1}}, True),
            "all_zero_without_zero_claim": ({"object_id": "order", "status": "PASS",
                                             "postcondition": "Owner can read the order.",
                                             "readback": {"count": 0}}, True),
            "no_longer_is_not_zero": ({"object_id": "order", "status": "PASS",
                                       "postcondition": "The order is no longer pending.",
                                       "readback": {"status": "PAID"}}, False),
            "one_owner_is_not_a_count": ({"object_id": "order", "status": "PASS",
                                          "postcondition": "Each order has one owner.",
                                          "readback": {"owner": "alice"}}, False),
        }
        f3_bad = []
        for label, (doc, want_error) in f3_cases.items():
            rel = f"f3/{label}/business_oracle.json"
            write(f3 / rel, json.dumps(doc))
            errors = artifact_check.validate_artifact(f3, rel, strict=True)
            if bool(errors) != want_error:
                f3_bad.append(f"{label}={errors}")
        results.append({"step": "audit-v5262:f3-zero-vs-missing",
                        "status": "PASS" if not f3_bad else "FAIL",
                        "detail": "; ".join(f3_bad)[:500] or "zero/one/expected comparisons hold"})

        # F5: concurrency/recovery claims need observed attempts and events.
        f5 = base / "f5"
        f5_bad = []
        probe = {
            "concurrency_claim_only": ("concurrency_trace", {
                "status": "PASS", "serialized": True,
                "attempts": [{"result": "PASS"}]}, True),
            "concurrency_observed": ("concurrency_trace", {
                "status": "PASS", "contended": True,
                "observations": [
                    {"attempt": 1, "started_at": "2026-01-01T00:00:00Z",
                     "finished_at": "2026-01-01T00:00:01Z", "result": "PASS"},
                    {"attempt": 2, "started_at": "2026-01-01T00:00:00.5Z",
                     "finished_at": "2026-01-01T00:00:01.5Z", "result": "PASS"}]}, False),
            "recovery_claim_only": ("recovery_trace", {
                "status": "PASS", "recovered": True, "rollback": True}, True),
            "recovery_observed": ("recovery_trace", {
                "status": "PASS", "failure": {"attempt": 1, "result": "ERROR"},
                "recovery": {"attempt": 2, "result": "PASS", "recovered": True},
                "attempts": [{"attempt": 1, "result": "ERROR"},
                             {"attempt": 2, "result": "PASS"}]}, False),
            # The shape found in the commerce project test: a nested claim,
            # not an observation. It must be rejected rather than trusted.
            "concurrency_project_claim": ("concurrency_trace", {
                "status": "PASS",
                "trace": {"mode": "ORDER_LOCK", "attempts": 1,
                          "outcome": "serialized"}}, True),
            "recovery_project_claim": ("recovery_trace", {
                "status": "PASS",
                "trace": {"retry": "idempotent", "partial_failure": "rollback"}}, True),
            "concurrency_nested_observed": ("concurrency_trace", {
                "status": "PASS",
                "trace": {"observations": [
                    {"started_at": "2026-01-01T00:00:00Z",
                     "finished_at": "2026-01-01T00:00:01Z", "result": "PASS"},
                    {"started_at": "2026-01-01T00:00:00.5Z",
                     "finished_at": "2026-01-01T00:00:01.5Z", "result": "PASS"}]}}, False),
        }
        for label, (kind, doc, want_error) in probe.items():
            rel = f"f5/{label}/{kind}.json"
            write(f5 / rel, json.dumps(doc))
            errors = artifact_check.validate_artifact(f5, rel, strict=True)
            if bool(errors) != want_error:
                f5_bad.append(f"{label}={errors}")
        results.append({"step": "audit-v5262:f5-report-observations",
                        "status": "PASS" if not f5_bad else "FAIL",
                        "detail": "; ".join(f5_bad)[:500] or "claims require native observations"})

        # F7: resume re-checks outputs; a missing output is rebuilt or reported.
        f7 = base / "f7"
        write(f7 / "checks/emit.py",
              "import json, pathlib\np=pathlib.Path('EXECUTION/OUT.json')\n"
              "p.parent.mkdir(parents=True, exist_ok=True)\n"
              "p.write_text(json.dumps({'ok': True})+'\\n', encoding='utf-8')\n")
        write(f7 / "EXECUTION/AUDIT_PLAN.json",
              json.dumps({"plan_semantic_digest": "sha256:fixture"}))
        write(f7 / "construction/effective-plan.json", json.dumps({"plan_digest": "sha256:p"}))
        steps = [{"step_id": "emit", "phase": "build", "script": "checks/emit.py",
                  "args": [], "outputs": ["EXECUTION/OUT.json"], "idempotent": True}]
        write(f7 / "EXECUTION/FINALIZE_STEPS.json",
              json.dumps({"schema_version": "1.0", "steps": steps}))
        finalizer = str(CHECKS / "finalize_package.py")
        code, out = run([finalizer, "--root", str(f7), "--phase", "build"])
        first = (f7 / "EXECUTION/OUT.json").is_file()
        (f7 / "EXECUTION/OUT.json").unlink()
        code2, out2 = run([finalizer, "--root", str(f7), "--phase", "build", "--resume"])
        state = json.loads((f7 / "EXECUTION/FINALIZE_STATE.json").read_text(encoding="utf-8"))
        resumed = (f7 / "EXECUTION/OUT.json").is_file()
        step = next((s for s in state.get("steps") or [] if s.get("step_id") == "emit"), {})
        f7_ok = code == 0 and first and code2 == 0 and resumed and step.get("detail") != "resumed"
        results.append({"step": "audit-v5262:f7-resume-outputs",
                        "status": "PASS" if f7_ok else "FAIL",
                        "detail": f"first={first} rerun={resumed} step={step} {(out2 or out)[:200]}"})

        # F9: foreign plan and native acceptance are adapter boundaries, not
        # thousands of current-field P1s or a false "acceptance not found".
        f9 = base / "f9"
        write(f9 / "construction/effective-plan.json", json.dumps({
            "schema": "FOREIGN_PLAN_V1",
            "starts": [{"start_id": "S1", "title": "S1", "task_ids": ["T1"]}],
            "tasks": [{"task_id": "T1", "start_id": "S1", "title": "T1",
                       "status": "PLANNED", "write_paths": ["src/"]}]}))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(f9)])
        doc = json.loads(out)
        codes = {f.get("code") for f in doc.get("findings") or []}
        foreign_ok = ("LEGACY_PLAN_FOREIGN_SCHEMA" in codes
                      and not any(str(c).startswith(("TASK_", "PRD_", "UX_", "QUALITY_"))
                                  for c in codes)
                      and doc.get("result") == "WARN")
        f9p = base / "f9p"
        write(f9p / "construction/effective-plan.json", json.dumps({
            "plan_digest": "sha256:x",
            "starts": [{"start_id": "S1", "title": "S1", "task_ids": ["T1"]}],
            "tasks": [{"task_id": "T1", "start_id": "S1", "title": "T1",
                       "status": "PLANNED", "write_paths": ["src/"]}]}))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(f9p)])
        pdoc = json.loads(out)
        pcodes = {f.get("code") for f in pdoc.get("findings") or []}
        compiler_missing = "PLAN_COMPILER_MISSING" in pcodes and pdoc.get("result") == "FAIL"
        f9n = base / "f9n"
        write(f9n / "EXECUTION/STARTS.json", json.dumps({"starts": [
            {"start_id": "S1", "task_ids": ["T1"], "status": "CLOSED_DONE"}]}))
        write(f9n / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T1", "start_id": "S1", "status": "DONE"}]}))
        write(f9n / "EXECUTION/AUTOMATED_ACCEPTANCE.json", json.dumps({
            "suites": ["unit", "integration"], "states": ["NOT_RUN"]}))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(f9n)])
        ndoc = json.loads(out)
        ncodes = {f.get("code") for f in ndoc.get("findings") or []}
        native_ok = ("NATIVE_ACCEPTANCE_NOT_EVALUATED" in ncodes
                     and "ACCEPTANCE_NOT_FOUND" not in ncodes)
        results.append({"step": "audit-v5262:f9-adapter-boundaries",
                        "status": "PASS" if foreign_ok and compiler_missing and native_ok else "FAIL",
                        "detail": f"foreign={sorted(codes)[:6]} compiler={sorted(pcodes)[:6]} "
                                  f"native={sorted(ncodes)[:6]}"})

        # F10: a closed prior START alone cannot satisfy regression_scope.
        f10 = base / "f10"
        make_execution_fixture(f10)
        starts_path = f10 / "EXECUTION/STARTS.json"
        starts_doc = json.loads(starts_path.read_text(encoding="utf-8"))
        starts_doc["starts"].append({"start_id": "S0", "start_status": "CLOSED_DONE",
                                     "task_ids": []})
        starts_doc["starts"][0]["regression_scope"] = ["S0"]
        write(starts_path, json.dumps(starts_doc))
        plan_path = f10 / "construction/effective-plan.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["starts"].append({"start_id": "S0", "task_ids": []})
        plan["starts"][0]["regression_scope"] = ["S0"]
        write(plan_path, json.dumps(plan))
        code, out = run([str(CHECKS / "execution_gate.py"), "start", "--start", "S1",
                         "--root", str(f10)])
        unverified = code != 0 and "REGRESSION_SCOPE_UNVERIFIED" in out
        tree = "sha256:tree-1"
        ev_path = f10 / "EXECUTION/EVIDENCE_INDEX.json"
        ev_doc = json.loads(ev_path.read_text(encoding="utf-8"))
        ev_doc["records"].append({
            "evidence_id": "EV-S0-REG", "task_id": "S0", "case_id": "A-S0-INT",
            "result": "PASS", "candidate_tree": tree, "source_tree": tree,
            "run_id": "reg-s0", "command": "pytest tests/reg_s0.py", "exit_code": 0,
            "artifacts": ["junit"], "covers": ["A-S0-INT"]})
        write(ev_path, json.dumps(ev_doc))
        starts_doc["starts"][0]["regression_results"] = [{
            "start_id": "S0", "result": "PASS", "evidence_refs": ["EV-S0-REG"]}]
        write(starts_path, json.dumps(starts_doc))
        code, out = run([str(CHECKS / "execution_gate.py"), "start", "--start", "S1",
                         "--root", str(f10)])
        current_ok = code == 0
        ev_doc["records"][-1]["candidate_tree"] = "sha256:old"
        ev_doc["records"][-1]["source_tree"] = "sha256:old"
        write(ev_path, json.dumps(ev_doc))
        code, out = run([str(CHECKS / "execution_gate.py"), "start", "--start", "S1",
                         "--root", str(f10)])
        stale_rejected = code != 0 and "candidate != integrated_tree" in out
        starts_doc["starts"][0]["regression_results"][0]["reuse_basis"] = {
            "reviewer": "independent-reviewer", "reason": "contract unchanged",
            "accepted_candidate": "sha256:old", "host_call_ref": "host-regression-S0"}
        starts_doc["starts"][0]["regression_results"][0]["reused"] = True
        write(starts_path, json.dumps(starts_doc))
        code, out = run([str(CHECKS / "execution_gate.py"), "start", "--start", "S1",
                         "--root", str(f10)])
        reuse_ok = code == 0
        f10_ok = unverified and current_ok and stale_rejected and reuse_ok
        results.append({"step": "audit-v5262:f10-regression-evidence",
                        "status": "PASS" if f10_ok else "FAIL",
                        "detail": f"unverified={unverified} current={current_ok} "
                                  f"stale={stale_rejected} reuse={reuse_ok} {out[:300]}"})

        # F8: the documented audit entry matches the generated entry.
        f8 = base / "f8"
        write_compiler_fixture(f8)
        run([str(CHECKS / "build_plan.py"), "--root", str(f8), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(f8), "--write"])
        before = (f8 / "EXECUTION/AUDIT_PLAN.json").is_file()
        run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(f8)])
        after = (f8 / "EXECUTION/AUDIT_PLAN.json").is_file()
        skill_text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        section = skill_text[skill_text.find("6. **自动独立团队审计"):]
        section = section[:section.find("\n7.")] if "\n7." in section else section[:1500]
        docs_ok = "team-audit-prepare" in section and "build_onepack` 自动生成 `EXECUTION/AUDIT_PLAN" not in section
        f8_ok = (not before) and after and docs_ok
        results.append({"step": "audit-v5262:f8-audit-entry-docs",
                        "status": "PASS" if f8_ok else "FAIL",
                        "detail": f"before={before} after={after} docs={docs_ok}"})


def audit_v5262_round2_probes(results):
    """Adversarial regressions for the residual findings of the v5.26.2 audit."""
    import artifact_check
    import build_prd_index
    import release_check

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)

        # F1b: table rows are obligations by cell, and a forged REVIEW exclusion
        # must retain owner/decision/original coverage.
        f1 = base / "r2f1"
        row = ("# P\n\n| REQ-T-1 | Must | 全部失效则不生成空包；仍有合格项则生成一个后继。 | "
               "任一项失效仍部分下载； | 旧包访问、后继包字段 | DEL-001 | J-01 |\n")
        write(f1 / "docs/prd/PRD.md", row)
        run([str(CHECKS / "build_prd_index.py"), "--root", str(f1),
             "--prd", "docs/prd/PRD.md", "--write"])
        idx = json.loads((f1 / "EXECUTION/PRD_INDEX.json").read_text(encoding="utf-8"))
        block = next(b for b in idx["blocks"] if b.get("disposition") == "STATEMENT")
        clauses = [s["text"] for s in idx["statements"] if s["block_id"] == block["block_id"]]
        table_ok = (len(clauses) >= 2
                    and all("|" not in text for text in clauses)
                    and not any("DEL-001" in text or "J-01" in text for text in clauses)
                    and any("全部失效" in text for text in clauses)
                    and any("仍有合格项" in text for text in clauses))
        table_ledger = build_prd_index.ledger_problems(
            row, "docs/prd/PRD.md", idx["blocks"], idx["statements"]) == []
        no_span = json.loads(json.dumps(idx["statements"]))
        for statement in no_span:
            statement.pop("text_span", None)
        span_required = bool(build_prd_index.ledger_problems(
            row, "docs/prd/PRD.md", idx["blocks"], no_span))
        f1v = base / "r2f1variant"
        variant = (
            "# P\n\n| ID | Class | Readback | Behavior | Negative | Ref |\n"
            "|---|---|---|---|---|---|\n"
            "| REQ-Y | Must | 支付流水读回 | 系统必须记录支付流水 | N 重复扣款仍发生 | DEL-002 |\n\n"
            "| REQ-1 | DEL-001 |\n\n| 组织 | 单经营主体多店铺、掌柜/店员、人员授权 |\n")
        write(f1v / "docs/prd/PRD.md", variant)
        run([str(CHECKS / "build_prd_index.py"), "--root", str(f1v),
             "--prd", "docs/prd/PRD.md", "--write"])
        vidx = json.loads((f1v / "EXECUTION/PRD_INDEX.json").read_text(encoding="utf-8"))
        vtexts = [s["text"] for s in vidx["statements"]]
        variant_ok = ("系统必须记录支付流水" in vtexts
                      and any("N 重复扣款" in text for text in vtexts)
                      and all("支付流水读回" not in text for text in vtexts)
                      and all("|" not in text for text in vtexts)
                      and any(b.get("exclude_reason") == "TABLE_REFERENCE"
                              for b in vidx["blocks"])
                      and any("单经营主体" in text for text in vtexts))
        forged_blocks = json.loads(json.dumps(idx["blocks"]))
        forged_blocks[0].update({
            "disposition": "EXCLUDED", "excluded_by": "REVIEW",
            "exclude_reason": "forged", "statement_id": None, "statement_ids": [],
            "obligation_count": 0, "class": None,
            "original_statement_ids": [], "was_normative": True,
            "exclusion_owner": "", "exclusion_decision": ""})
        forged_problems = build_prd_index.ledger_problems(
            row, "docs/prd/PRD.md", forged_blocks, [])
        fake_ids = json.loads(json.dumps(forged_blocks))
        fake_ids[0].update({
            "exclusion_owner": "reviewer-A", "exclusion_decision": "DEFERRED",
            "original_statement_ids": [f"FAKE-{i}" for i in range(block["obligation_count"])],
            "was_normative": False})
        fake_problems = build_prd_index.ledger_problems(
            row, "docs/prd/PRD.md", fake_ids, [])
        forged_rejected = (any("review exclusion" in p for p in forged_problems)
                           and any("do not match the source" in p for p in fake_problems))
        results.append({"step": "audit-v5262:f1b-table-exclusion",
                        "status": "PASS" if table_ok and table_ledger and span_required
                                  and variant_ok and forged_rejected else "FAIL",
                        "detail": f"clauses={clauses[:4]} ledger={table_ledger} "
                                  f"span_required={span_required} variant={variant_ok} "
                                  f"forged={forged_problems[:4]}"})

        # F2b: existing acceptance gates receive case expected; TDD OFF still
        # projects expected/participants/journeys; the execution gate consumes
        # expected when validating an artifact.
        f2 = base / "r2f2"
        write_compiler_fixture(f2)
        mapping_path = f2 / "construction/PLAN_MAPPING.json"
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        expected = {"readback": "order.get", "postcondition": "The captured order reads PAID."}
        mapping["hardening"] = True
        mapping["per_must_gates"] = False
        mapping["acceptance"].append({
            "acceptance_id": "E2E-existing", "case_id": "E2E-existing", "task_id": "T00",
            "layer": "TASK_FOCUSED", "command": "pnpm test tests/existing.spec.ts",
            "oracle": "The existing receipt is visible.", "required_artifacts": ["junit"]})
        mapping["tasks"][0]["acceptance_ids"].append("E2E-existing")
        mapping["tasks"][0]["e2e_binding"] = {
            "mode": "REQUIRED_FOCUSED",
            "cases": [{"case_id": "E2E-existing", "technique": "E2E_BEHAVIOR",
                       "test_path": "tests/existing.spec.ts",
                       "command": "pnpm test tests/existing.spec.ts",
                       "browser_project": "chromium",
                       "assertion": "The existing receipt is visible.",
                       "expected": expected}]}
        write(mapping_path, json.dumps(mapping, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "build_plan.py"), "--root", str(f2), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(f2), "--write"])
        plan = json.loads((f2 / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        existing_gate = next(g for g in plan["acceptance"] if g["acceptance_id"] == "E2E-existing")
        existing_ok = existing_gate.get("expected") == expected
        off = base / "r2f2off"
        write_compiler_fixture(off)
        off_map_path = off / "construction/PLAN_MAPPING.json"
        off_map = json.loads(off_map_path.read_text(encoding="utf-8"))
        off_map["tdd_case_policy"] = "OFF"
        off_map["starts"][0]["integration_acceptance_id"] = "A-START_00-INT"
        off_map["acceptance"].append({
            "acceptance_id": "A-START_00-INT", "layer": "START_INTEGRATION",
            "task_id": "T00", "task_ids": ["T00"],
            "command": "pnpm test tests/orders.spec.ts",
            "oracle": "The order and its receipt are read back across the START.",
            "participants": ["T00"], "journeys": ["checkout_flow"],
            "expected": expected, "required_artifacts": ["junit", "trace"]})
        write(off_map_path, json.dumps(off_map, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "build_plan.py"), "--root", str(off), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(off), "--write"])
        off_acc = json.loads((off / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        off_gate = next(g for g in off_acc["gates"]
                        if (g.get("gate_id") or g.get("acceptance_id")) == "A-START_00-INT")
        off_ok = (off_gate.get("expected") == expected
                  and off_gate.get("participants") == ["T00"]
                  and off_gate.get("journeys") == ["checkout_flow"])
        rel = "r2f2/oracle/business_oracle.json"
        write(base / rel, json.dumps({
            "object_id": "order", "status": "PASS",
            "postcondition": "Exactly one successor package exists.",
            "readback": {"successor_count": 0}}))
        consumed = bool(artifact_check.validate_artifact(
            base, rel, strict=True, expected={"successor_count": 1}))
        f2c = base / "r2f2conflict"
        write_compiler_fixture(f2c)
        cp = f2c / "construction/PLAN_MAPPING.json"
        cm = json.loads(cp.read_text(encoding="utf-8"))
        cm["hardening"] = True
        cm["per_must_gates"] = False
        cm["acceptance"].append({
            "acceptance_id": "E2E-conflict", "task_id": "T00",
            "layer": "TASK_FOCUSED", "command": "pnpm test tests/conflict.spec.ts",
            "oracle": "The conflict gate is visible.",
            "expected": {"successor_count": 9}, "required_artifacts": ["junit"]})
        cm["tasks"][0]["acceptance_ids"].append("E2E-conflict")
        cm["tasks"][0]["e2e_binding"] = {
            "mode": "REQUIRED_FOCUSED",
            "cases": [{"case_id": "E2E-conflict", "technique": "E2E_BEHAVIOR",
                       "test_path": "tests/conflict.spec.ts",
                       "command": "pnpm test tests/conflict.spec.ts",
                       "browser_project": "chromium",
                       "assertion": "The conflict gate is visible.",
                       "expected": {"successor_count": 0}}]}
        write(cp, json.dumps(cm, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "build_plan.py"), "--root", str(f2c), "--write"])
        ccode, cout = run([str(CHECKS / "build_onepack.py"), "--root", str(f2c), "--write"])
        conflict_rejected = ccode != 0 and "CASE_EXPECTED_CONFLICT" in cout
        results.append({"step": "audit-v5262:f2b-projection-paths",
                        "status": "PASS" if existing_ok and off_ok and consumed
                                  and conflict_rejected else "FAIL",
                        "detail": f"existing={existing_gate.get('expected')} off={off_gate.get('expected')} "
                                  f"participants={off_gate.get('participants')} consumed={consumed} "
                                  f"conflict={conflict_rejected}"})

        # F3b: readback artifacts honour expected; prose no longer turns
        # "不重复收费"/"zero-downtime"/"不得" into an all-zero count claim.
        f3 = base / "r2f3"
        def readback_errors(label, doc, expected=None):
            path = f"r2f3/{label}/readback.json"
            write(base / path, json.dumps(doc))
            return artifact_check.validate_artifact(base, path, strict=True, expected=expected)
        zero_ok = readback_errors("zero", {"successor_count": 0}) == []
        opposite = bool(readback_errors("opposite", {"successor_count": 1},
                                        {"successor_count": 0}))
        type_rejected = bool(readback_errors("type", {"successor_count": True},
                                             {"successor_count": 1}))
        false_rejected = bool(readback_errors("false", {"ok": False}))
        own_expected_rejected = bool(readback_errors(
            "own_expected", {"successor_count": 1, "expected": {"successor_count": 0}}))
        def oracle_errors(label, postcondition, readback):
            path = f"r2f3/{label}/business_oracle.json"
            write(base / path, json.dumps({"object_id": "order", "status": "PASS",
                                           "postcondition": postcondition,
                                           "readback": readback}))
            return artifact_check.validate_artifact(base, path, strict=True)
        prose_ok = True
        for label, postcondition, readback in [
            ("no_duplicate", "支付完成后不重复收费。", {"payment_count": 1}),
            ("zero_downtime", "Zero-downtime deploy succeeded.",
             {"deployed": True, "restarts": 0}),
            ("no_partial", "不得部分冻结，包保持 DRAFT。", {"package_status": "DRAFT"}),
            ("duplicate_zero", "支付完成后不重复收费。", {"duplicate_charge_count": 0}),
            ("no_successor_zero", "全部失效则不生成任何后继包。", {"successor_count": 0}),
            ("partial_zero", "不得部分冻结。", {"partial_freeze_count": 0}),
        ]:
            prose_ok = prose_ok and oracle_errors(label, postcondition, readback) == []
        prose_rejected = (bool(oracle_errors("duplicate_one", "支付完成后不重复收费。",
                                             {"duplicate_charge_count": 1}))
                          and bool(oracle_errors("no_successor_one",
                                                 "全部失效则不生成任何后继包。",
                                                 {"successor_count": 1}))
                          and bool(oracle_errors("partial_one", "不得部分冻结。",
                                                 {"partial_freeze_count": 1}))
                          and bool(oracle_errors("missing_observation",
                                                 "Zero successor packages exist.",
                                                 {"status": "DRAFT"}))
                          and bool(oracle_errors("unrelated_count",
                                                 "Zero successor packages exist.",
                                                 {"error_count": 0}))
                          and oracle_errors("zero_errors", "Zero errors exist.",
                                            {"error_count": 0}) == []
                          and bool(oracle_errors("zero_errors_bad", "Zero errors exist.",
                                                 {"error_count": 1})))
        results.append({"step": "audit-v5262:f3b-readback-expected",
                        "status": "PASS" if zero_ok and opposite and type_rejected
                                  and false_rejected and own_expected_rejected
                                  and prose_ok and prose_rejected else "FAIL",
                        "detail": f"zero={zero_ok} opposite={opposite} type={type_rejected} "
                                  f"false={false_rejected} own_expected={own_expected_rejected} "
                                  f"prose={prose_ok} prose_rejected={prose_rejected}"})

        # F4b: every acceptance field is in the audit scope; TDD OFF does not
        # drop business assertions from the projection.
        f4 = base / "r2f4"
        write_compiler_fixture(f4)
        run([str(CHECKS / "build_plan.py"), "--root", str(f4), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(f4), "--write"])
        run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(f4)])
        scope_before = json.loads((f4 / "EXECUTION/AUDIT_SCOPE_MAP.json").read_text(encoding="utf-8"))["roles"]["TEST_ACCEPTANCE"]["scope_digest"]
        acc_path = f4 / "EXECUTION/ACCEPTANCE.json"
        acc = json.loads(acc_path.read_text(encoding="utf-8"))
        next(g for g in acc["gates"] if (g.get("gate_id") or g.get("acceptance_id")) == "A-T00-1")["expected_visible_state"] = "receipt visible"
        write(acc_path, json.dumps(acc, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(f4), "--delta"])
        audit_state = json.loads((f4 / "EXECUTION/AUDIT_STATE.json").read_text(encoding="utf-8"))
        changed = audit_state["roles"]["TEST_ACCEPTANCE"]["state"] == "CHANGED"
        acc = json.loads(acc_path.read_text(encoding="utf-8"))
        acc["gates"].append({"gate_id": "PAGE-P1", "task_id": "T00",
                             "generated_by": "package_hardening",
                             "db_assertions": ["one row"], "expected_visible_state": "visible"})
        write(acc_path, json.dumps(acc, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(f4)])
        acc["gates"][-1]["db_assertions"] = ["two rows"]
        write(acc_path, json.dumps(acc, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(f4), "--delta"])
        generated_state = json.loads((f4 / "EXECUTION/AUDIT_STATE.json").read_text(encoding="utf-8"))
        generated_changed = generated_state["roles"]["TEST_ACCEPTANCE"]["state"] == "CHANGED"
        f4o = base / "r2f4off"
        write_compiler_fixture(f4o)
        mp = f4o / "construction/PLAN_MAPPING.json"
        md = json.loads(mp.read_text(encoding="utf-8"))
        md["tdd_case_policy"] = "OFF"
        next(g for g in md["acceptance"] if g["acceptance_id"] == "A-T00-1")["db_assertions"] = ["one row per order"]
        write(mp, json.dumps(md, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "build_plan.py"), "--root", str(f4o), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(f4o), "--write"])
        off_acc = json.loads((f4o / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        off_gate = next(g for g in off_acc["gates"]
                        if (g.get("gate_id") or g.get("acceptance_id")) == "A-T00-1")
        results.append({"step": "audit-v5262:f4b-audit-scope-fields",
                        "status": "PASS" if changed and generated_changed
                                  and off_gate.get("db_assertions") == ["one row per order"] else "FAIL",
                        "detail": f"scope_before={scope_before[:18]} changed={changed} "
                                  f"generated={generated_changed} off_db={off_gate.get('db_assertions')}"})

        # F5b: arrays, exit-code payloads with a failing status, worker-only
        # and scalar recovery claims must not pass.
        f5 = base / "r2f5"
        def trace_errors(label, kind, doc):
            path = f"r2f5/{label}/{kind}.json"
            write(base / path, json.dumps(doc))
            return artifact_check.validate_artifact(base, path, strict=True)
        array_rejected = bool(trace_errors("array", "concurrency_trace",
                                            [{"result": "PASS"}]))
        status_rejected = bool(trace_errors("status", "concurrency_trace", {
            "exit_code": 0, "command": "pytest t", "status": "FAIL",
            "observations": [
                {"started_at": "2026-01-01T00:00:00Z", "finished_at": "2026-01-01T00:00:01Z", "result": "PASS"},
                {"started_at": "2026-01-01T00:00:00.5Z", "finished_at": "2026-01-01T00:00:01.5Z", "result": "PASS"}]}))
        worker_rejected = bool(trace_errors("worker", "concurrency_trace", {
            "status": "PASS", "concurrent_workers": 2, "contended": True,
            "observations": [{"result": "PASS"}, {"result": "PASS"}]}))
        scalar_rejected = bool(trace_errors("scalar", "recovery_trace", {
            "status": "PASS", "failure": "boom", "recovered": True}))
        nested_ok = trace_errors("nested", "concurrency_trace", {
            "status": "PASS", "trace": {"observations": [
                {"started_at": "2026-01-01T00:00:00Z", "finished_at": "2026-01-01T00:00:01Z", "result": "PASS"},
                {"started_at": "2026-01-01T00:00:00.5Z", "finished_at": "2026-01-01T00:00:01.5Z", "result": "PASS"}]}}) == []
        nested_status_rejected = bool(trace_errors("nested_status", "concurrency_trace", {
            "status": "PASS", "trace": {"status": "FAIL", "observations": [
                {"started_at": "2026-01-01T00:00:00Z", "finished_at": "2026-01-01T00:00:01Z", "result": "PASS"},
                {"started_at": "2026-01-01T00:00:00.5Z", "finished_at": "2026-01-01T00:00:01.5Z", "result": "PASS"}]}}))
        mixed_rejected = bool(trace_errors("mixed_timestamps", "concurrency_trace", {
            "status": "PASS", "observations": [
                {"started_at": "2026-01-01T00:00:00Z", "finished_at": "2026-01-01T00:00:01Z", "result": "PASS"},
                {"worker": "w2", "conflict": True, "result": "PASS"}]}))
        results.append({"step": "audit-v5262:f5b-report-bypasses",
                        "status": "PASS" if array_rejected and status_rejected and worker_rejected
                                  and scalar_rejected and nested_ok and nested_status_rejected
                                  and mixed_rejected else "FAIL",
                        "detail": f"array={array_rejected} status={status_rejected} "
                                  f"worker={worker_rejected} scalar={scalar_rejected} nested={nested_ok} "
                                  f"nested_status={nested_status_rejected} mixed={mixed_rejected}"})

        # F6b: all matching native rows, nested cases, JUnit suite properties,
        # skipped attributes and attempts/retries consistency.
        f6 = base / "r2f6"
        case = {"journey_id": "J1", "browser": "chromium", "status": "PASS",
                "first_run_status": "PASS", "retries": 0, "skipped": 0,
                "flaky": 0, "negative_assertions": True}
        def native_errors(name, payload):
            path = f6 / name
            write(path, payload if isinstance(payload, str) else json.dumps(payload))
            return release_check._native_rc_errors(case, ("J1", "chromium"),
                                                   release_check._native_rc_rows(path))
        multi_rejected = any("RC_NATIVE_RESULT_MISMATCH" in e for e in native_errors("multi.json", [
            dict(case, result="PASS", attempts=1, skipped=0),
            dict(case, result="FAIL", attempts=1, retries=1, skipped=0)]))
        nested_rejected = bool(native_errors("nested.json", {
            **case, "result": "PASS", "attempts": 1, "retries": 0, "skipped": 0,
            "negative_assertions": True, "cases": {"J1": {"result": "FAIL"}}}))
        xml = ('<testsuite><properties>'
               '<property name="journey_id" value="J1"/>'
               '<property name="browser" value="chromium"/>'
               '<property name="attempts" value="1"/>'
               '<property name="retries" value="0"/>'
               '<property name="skipped" value="0"/>'
               '<property name="negative_assertions" value="true"/>'
               '</properties><testcase classname="J1" name="ok"/></testsuite>')
        junit_ok = native_errors("suite.xml", xml) == []
        skipped_xml = ('<testsuite><testcase classname="J1" name="skipped" skipped="true">'
                       '<properties><property name="browser" value="chromium"/>'
                       '<property name="attempts" value="1"/>'
                       '<property name="retries" value="0"/>'
                       '<property name="skipped" value="0"/>'
                       '<property name="negative_assertions" value="true"/>'
                       '</properties></testcase></testsuite>')
        skipped_rejected = any("RC_NATIVE_RESULT_MISMATCH" in e
                               for e in native_errors("skipped.xml", skipped_xml))
        attempts_rejected = any("RC_NATIVE_RETRY_MISMATCH" in e for e in native_errors(
            "attempts.json", [dict(case, result="PASS", attempts=5, retries=0, skipped=0)]))
        cross_suite = ('<testsuites>'
                       '<testsuite name="firefox"><properties>'
                       '<property name="browser" value="firefox"/>'
                       '<property name="attempts" value="1"/>'
                       '<property name="retries" value="0"/>'
                       '<property name="negative_assertions" value="true"/>'
                       '</properties><testcase classname="J1" name="checkout"/></testsuite>'
                       '<testsuite name="chromium"><properties>'
                       '<property name="browser" value="chromium"/>'
                       '</properties><testcase classname="J2" name="other"/></testsuite>'
                       '</testsuites>')
        cross_suite_rejected = bool(native_errors("cross_suite.xml", cross_suite))
        dict_cases_ok = native_errors("dict_cases.json", {"cases": {"J1": {
            "browser": "chromium", "result": "PASS", "attempts": 1, "retries": 0,
            "skipped": 0, "negative_assertions": True}}}) == []
        per_row_negative = native_errors("per_row_negative.json", [
            dict(case, result="PASS", attempts=1, retries=0, skipped=0, negative_assertions=True),
            dict(case, result="PASS", attempts=1, retries=0, skipped=0, negative_assertions=None)])
        per_row_negative_rejected = any("negative assertion" in e for e in per_row_negative)
        duplicate_first_runs = any("MULTIPLE_FIRST_RUNS" in e for e in native_errors(
            "duplicate.json", [
                dict(case, result="PASS", attempts=1, retries=0, skipped=0),
                dict(case, result="PASS", attempts=1, retries=0, skipped=0)]))
        named_subtests = native_errors("named_subtests.json", [
            dict(case, result="PASS", attempts=1, retries=0, skipped=0,
                 name="checkout-success", negative_assertions=True),
            dict(case, result="PASS", attempts=1, retries=0, skipped=0,
                 name="checkout-readback", negative_assertions=True)]) == []
        results.append({"step": "audit-v5262:f6b-rc-native-rows",
                        "status": "PASS" if multi_rejected and nested_rejected and junit_ok
                                  and skipped_rejected and attempts_rejected
                                  and cross_suite_rejected and dict_cases_ok
                                  and per_row_negative_rejected and duplicate_first_runs
                                  and named_subtests else "FAIL",
                        "detail": f"multi={multi_rejected} nested={nested_rejected} junit={junit_ok} "
                                  f"skipped={skipped_rejected} attempts={attempts_rejected} "
                                  f"cross_suite={cross_suite_rejected} dict={dict_cases_ok} "
                                  f"per_row_negative={per_row_negative_rejected} "
                                  f"duplicate_first={duplicate_first_runs} named={named_subtests}"})

        # F7b: empty outputs, changed scripts/plans, no-output check steps and
        # path escapes must re-run or fail, never resume.
        f7 = base / "r2f7"
        write(f7 / "checks/emit.py",
              "import pathlib\np=pathlib.Path('EXECUTION/OUT.json')\n"
              "p.parent.mkdir(parents=True, exist_ok=True)\np.write_text('{\"ok\": true}\\n')\n")
        write(f7 / "checks/check.py",
              "import pathlib\npathlib.Path('EXECUTION/CHECK_RUNS').write_text(str(int(pathlib.Path('EXECUTION/CHECK_RUNS').read_text() or '0')+1) if pathlib.Path('EXECUTION/CHECK_RUNS').exists() else '1')\n")
        write(f7 / "checks/dirout.py",
              "import pathlib\np=pathlib.Path('EXECUTION/DIR')\np.mkdir(parents=True, exist_ok=True)\n"
              "(p/'a.txt').write_text('a')\n")
        write(f7 / "construction/PLAN_MAPPING.json", json.dumps({"v": 1}))
        write(f7 / "EXECUTION/AUDIT_PLAN.json",
              json.dumps({"plan_semantic_digest": "sha256:fixture"}))
        write(f7 / "construction/effective-plan.json", json.dumps({"plan_digest": "sha256:p1"}))
        steps = [
            {"step_id": "emit", "phase": "build", "script": "checks/emit.py",
             "args": [], "outputs": ["EXECUTION/OUT.json"],
             "requires": "construction/PLAN_MAPPING.json", "idempotent": True},
            {"step_id": "dirout", "phase": "build", "script": "checks/dirout.py",
             "args": [], "outputs": ["EXECUTION/DIR"], "idempotent": True},
            {"step_id": "check", "phase": "build", "script": "checks/check.py",
             "args": [], "outputs": [], "idempotent": True},
        ]
        write(f7 / "EXECUTION/FINALIZE_STEPS.json",
              json.dumps({"schema_version": "1.0", "steps": steps}))
        finalizer = str(CHECKS / "finalize_package.py")
        run([finalizer, "--root", str(f7), "--phase", "build"])
        (f7 / "EXECUTION/OUT.json").write_text("", encoding="utf-8")
        run([finalizer, "--root", str(f7), "--phase", "build", "--resume"])
        empty_rebuilt = (f7 / "EXECUTION/OUT.json").stat().st_size > 0
        (f7 / "EXECUTION/DIR/a.txt").write_text("changed", encoding="utf-8")
        run([finalizer, "--root", str(f7), "--phase", "build", "--resume"])
        state_dir = json.loads((f7 / "EXECUTION/FINALIZE_STATE.json").read_text(encoding="utf-8"))
        dir_rerun = next(s for s in state_dir["steps"]
                         if s["step_id"] == "dirout").get("detail") != "resumed"
        (f7 / "EXECUTION/DIR/a.txt").unlink()
        run([finalizer, "--root", str(f7), "--phase", "build", "--resume"])
        dir_rebuilt = (f7 / "EXECUTION/DIR/a.txt").is_file()
        write(f7 / "construction/PLAN_MAPPING.json", json.dumps({"v": 2}))
        run([finalizer, "--root", str(f7), "--phase", "build", "--resume"])
        state_req = json.loads((f7 / "EXECUTION/FINALIZE_STATE.json").read_text(encoding="utf-8"))
        requires_rerun = "required input changed" in str(
            next(s for s in state_req["steps"] if s["step_id"] == "emit").get("detail") or "")
        write(f7 / "checks/emit.py",
              "import pathlib\np=pathlib.Path('EXECUTION/OUT.json')\n"
              "p.parent.mkdir(parents=True, exist_ok=True)\np.write_text('{\"ok\": true, \"v\": 2}\\n')\n")
        run([finalizer, "--root", str(f7), "--phase", "build", "--resume"])
        script_rerun = "v" in (f7 / "EXECUTION/OUT.json").read_text(encoding="utf-8")
        state = json.loads((f7 / "EXECUTION/FINALIZE_STATE.json").read_text(encoding="utf-8"))
        check_record = next(s for s in state["steps"] if s["step_id"] == "check")
        check_rerun = check_record.get("detail") != "resumed"
        write(f7 / "construction/effective-plan.json", json.dumps({"plan_digest": "sha256:p2"}))
        run([finalizer, "--root", str(f7), "--phase", "build", "--resume"])
        state2 = json.loads((f7 / "EXECUTION/FINALIZE_STATE.json").read_text(encoding="utf-8"))
        emit_record = next(s for s in state2["steps"] if s["step_id"] == "emit")
        plan_rerun = emit_record.get("detail") != "resumed"
        escape = base / "r2f7escape"
        write(escape / "checks/emit.py", "import pathlib\npathlib.Path('../outside.json').write_text('x')\n")
        write(escape / "EXECUTION/AUDIT_PLAN.json", json.dumps({"plan_semantic_digest": "sha256:x"}))
        write(escape / "construction/effective-plan.json", json.dumps({"plan_digest": "sha256:x"}))
        write(escape / "EXECUTION/FINALIZE_STEPS.json", json.dumps({"schema_version": "1.0", "steps": [
            {"step_id": "emit", "phase": "build", "script": "checks/emit.py",
             "args": [], "outputs": ["../outside.json"], "idempotent": True}]}))
        code, _ = run([finalizer, "--root", str(escape), "--phase", "build"])
        escape_rejected = code != 0
        f7s = base / "r2f7skip"
        write(f7s / "checks/emit.py",
              "import pathlib\np=pathlib.Path('EXECUTION/OUT.json')\n"
              "p.parent.mkdir(parents=True, exist_ok=True)\np.write_text('ok\\n')\n")
        write(f7s / "construction/PLAN_MAPPING.json", json.dumps({"v": 1}))
        write(f7s / "EXECUTION/AUDIT_PLAN.json", json.dumps({"plan_semantic_digest": "sha256:s"}))
        write(f7s / "construction/effective-plan.json", json.dumps({"plan_digest": "sha256:s"}))
        write(f7s / "EXECUTION/FINALIZE_STEPS.json", json.dumps({"schema_version": "1.0", "steps": [
            {"step_id": "emit", "phase": "build", "script": "checks/emit.py",
             "requires": "construction/PLAN_MAPPING.json", "skip_if": "EXECUTION/OUT.json",
             "outputs": ["EXECUTION/OUT.json"], "idempotent": True}]}))
        run([finalizer, "--root", str(f7s), "--phase", "build"])
        write(f7s / "construction/PLAN_MAPPING.json", json.dumps({"v": 2}))
        run([finalizer, "--root", str(f7s), "--phase", "build", "--resume"])
        skip_state = json.loads((f7s / "EXECUTION/FINALIZE_STATE.json").read_text(encoding="utf-8"))
        skip_step = next(s for s in skip_state["steps"] if s["step_id"] == "emit")
        skip_rerun = skip_step.get("status") == "PASS" and "required input changed" in str(
            skip_step.get("detail") or "")
        results.append({"step": "audit-v5262:f7b-resume-fingerprint",
                        "status": "PASS" if empty_rebuilt and dir_rerun and dir_rebuilt
                                  and requires_rerun and skip_rerun and script_rerun
                                  and check_rerun and plan_rerun and escape_rejected else "FAIL",
                        "detail": f"empty={empty_rebuilt} dir={dir_rerun}/{dir_rebuilt} "
                                  f"requires={requires_rerun} skip={skip_rerun} "
                                  f"script={script_rerun} check={check_rerun} "
                                  f"plan={plan_rerun} escape={escape_rejected}"})

        # F8b: generated START_HERE/template/reference all point to the real
        # preparation entry, and prepare actually creates the plan.
        f8 = base / "r2f8"
        write_compiler_fixture(f8)
        run([str(CHECKS / "build_plan.py"), "--root", str(f8), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(f8), "--write"])
        start_here = (f8 / "START_HERE.md").read_text(encoding="utf-8")
        template_here = (SKILL / "templates/package/START_HERE.md").read_text(encoding="utf-8")
        team_ref = (SKILL / "references/team-audit.md").read_text(encoding="utf-8")
        docs_ok = ("AUDIT_PLAN.json` 已生成" not in start_here
                   and "AUDIT_PLAN.json` 已生成" not in template_here
                   and "build_onepack.py --write` 会自动" not in team_ref
                   and "team-audit-prepare" in start_here
                   and "team-audit-prepare" in template_here
                   and "team-audit-prepare" in team_ref)
        run([str(CHECKS / "finalize_package.py"), "--root", str(f8), "--phase", "build"])
        plan_created = (f8 / "EXECUTION/AUDIT_PLAN.json").is_file()
        results.append({"step": "audit-v5262:f8b-generated-entry-docs",
                        "status": "PASS" if docs_ok and plan_created else "FAIL",
                        "detail": f"docs={docs_ok} plan={plan_created}"})

        # F9b: empty/corrupt plans are real failures; empty native acceptance is
        # not "not found"; native pointers never name absent files.
        f9e = base / "r2f9empty"
        write(f9e / "construction/effective-plan.json", "{}")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(f9e)])
        edoc = json.loads(out)
        ecodes = {f.get("code") for f in edoc.get("findings") or []}
        empty_rejected = "PLAN_EMPTY" in ecodes and edoc.get("result") == "FAIL"
        f9n = base / "r2f9native"
        write(f9n / "EXECUTION/STARTS.json", json.dumps({"starts": [
            {"start_id": "S1", "task_ids": ["T1"], "status": "CLOSED_DONE"}]}))
        write(f9n / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T1", "start_id": "S1", "status": "DONE"}]}))
        write(f9n / "EXECUTION/AUTOMATED_ACCEPTANCE.json", "{}")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(f9n)])
        ndoc = json.loads(out)
        ncodes = {f.get("code") for f in ndoc.get("findings") or []}
        empty_native = "NATIVE_ACCEPTANCE_EMPTY" in ncodes and "ACCEPTANCE_NOT_FOUND" not in ncodes
        pointer_ok = all("checks/audit_r36.py" not in str(f.get("fix") or "")
                         for f in ndoc.get("findings") or []
                         if f.get("code") == "NATIVE_ACCEPTANCE_EMPTY")
        f9f = base / "r2f9foreign"
        write(f9f / "construction/effective-plan.json", json.dumps({
            "schema": "FOREIGN_V1",
            "starts": [{"start_id": "S1", "task_ids": ["T-MISSING"]}],
            "tasks": [{"task_id": "T1", "start_id": "S1", "status": "PLANNED"}]}))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(f9f)])
        fdoc = json.loads(out)
        foreign_p1 = any(f.get("code") == "FOREIGN_START_UNKNOWN_TASK" and f.get("severity") == "P1"
                         for f in fdoc.get("findings") or [])
        f9l = base / "r2f9legacy"
        write(f9l / "construction/effective-plan.json", json.dumps({
            "legacy": True, "plan_digest": "sha256:x",
            "starts": [{"start_id": "S1", "task_ids": ["T1"]}],
            "tasks": [{"task_id": "T1", "start_id": "S1", "status": "PLANNED"}]}))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(f9l)])
        ldoc = json.loads(out)
        lcodes = {f.get("code") for f in ldoc.get("findings") or []}
        legacy_ok = (ldoc.get("result") == "WARN"
                     and "LEGACY_PLAN_FOREIGN_SCHEMA" in lcodes
                     and "PLAN_COMPILER_MISSING" not in lcodes)
        f9i = base / "r2f9identity"
        write(f9i / "construction/effective-plan.json", json.dumps({
            "starts": [{"start_id": "S1", "task_ids": ["T1"]}],
            "tasks": [{"task_id": "T1", "start_id": "S1", "status": "PLANNED"}]}))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(f9i)])
        idoc = json.loads(out)
        identity_p1 = any(f.get("code") == "PLAN_IDENTITY_MISSING" and f.get("severity") == "P1"
                          for f in idoc.get("findings") or [])
        f9d = base / "r2f9dir"
        write(f9d / "EXECUTION/STARTS.json", json.dumps({"starts": [
            {"start_id": "S1", "task_ids": ["T1"], "status": "CLOSED_DONE"}]}))
        write(f9d / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T1", "start_id": "S1", "status": "DONE"}]}))
        (f9d / "project_truth/17_Acceptance_Matrix.csv").mkdir(parents=True)
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(f9d)])
        try:
            ddoc = json.loads(out)
            dir_codes = {f.get("code") for f in ddoc.get("findings") or []}
            dir_unreadable = "NATIVE_ACCEPTANCE_UNREADABLE" in dir_codes
        except Exception:
            dir_unreadable = False
        results.append({"step": "audit-v5262:f9b-broken-native",
                        "status": "PASS" if empty_rejected and empty_native and pointer_ok
                                  and foreign_p1 and legacy_ok and identity_p1
                                  and dir_unreadable else "FAIL",
                        "detail": f"empty={empty_rejected} native={empty_native} "
                                  f"pointer={pointer_ok} foreign_p1={foreign_p1} "
                                  f"legacy={legacy_ok} identity={identity_p1} dir={dir_unreadable}"})

        # F10b: plan-only/unknown prior STARTs, ledger scope deletion, missing
        # candidate/case, covers, duplicates, exit_code and included_tasks.
        f10 = base / "r2f10"
        make_execution_fixture(f10)
        starts_path = f10 / "EXECUTION/STARTS.json"
        starts_doc = json.loads(starts_path.read_text(encoding="utf-8"))
        starts_doc["starts"].append({"start_id": "S0", "start_status": "CLOSED_DONE",
                                     "included_tasks": ["T0"]})
        starts_doc["starts"][0]["regression_scope"] = ["S0"]
        write(starts_path, json.dumps(starts_doc))
        plan_path = f10 / "construction/effective-plan.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["starts"].append({"start_id": "S0", "included_tasks": ["T0"]})
        plan["starts"][0]["regression_scope"] = ["S0"]
        write(plan_path, json.dumps(plan))
        tasks_path = f10 / "EXECUTION/TASKS.json"
        tasks_doc = json.loads(tasks_path.read_text(encoding="utf-8"))
        tasks_doc["tasks"].append({"task_id": "T0", "start_id": "S0", "status": "DONE",
                                   "acceptance_ids": ["A-T0"]})
        write(tasks_path, json.dumps(tasks_doc))
        ev_path = f10 / "EXECUTION/EVIDENCE_INDEX.json"
        ev_doc = json.loads(ev_path.read_text(encoding="utf-8"))
        tree = "sha256:tree-1"
        def ev(eid, **patch):
            row = {"evidence_id": eid, "task_id": "T0", "case_id": "A-T0",
                   "result": "PASS", "candidate_tree": tree, "source_tree": tree,
                   "run_id": eid, "command": "pytest tests/reg_s0.py", "exit_code": 0,
                   "artifacts": ["junit"]}
            row.update(patch)
            return row
        def check(rows=None, scope=None, start_patch=None, evidence=None):
            sd = json.loads(json.dumps(starts_doc))
            start = sd["starts"][0]
            if scope is None:
                start.pop("regression_scope", None)
            else:
                start["regression_scope"] = scope
            start.update(start_patch or {})
            if rows is not None:
                start["regression_results"] = rows
            write(starts_path, json.dumps(sd))
            evd = json.loads(json.dumps(ev_doc))
            evd["records"] = [r for r in evd["records"] if str(r.get("evidence_id")) not in
                              {"EV-S0", "EV-S0-BAD", "EV-S2", "EV-CURRENT"}]
            for row in evidence or []:
                evd["records"].append(row)
            write(ev_path, json.dumps(evd))
            return run([str(CHECKS / "execution_gate.py"), "start", "--start", "S1",
                        "--root", str(f10)])
        code, out = check(rows=None, scope=["S0"])
        missing = code != 0 and "REGRESSION_SCOPE_UNVERIFIED" in out
        code, out = check(rows=[{"start_id": "S0", "result": "PASS",
                                 "evidence_refs": ["EV-S0"]}],
                          scope=["S0"], evidence=[ev("EV-S0")])
        current = code == 0
        code, out = check(rows=[{"start_id": "S0", "result": "PASS",
                                 "evidence_refs": ["EV-S0-BAD"]}],
                          scope=["S0"], evidence=[ev("EV-S0-BAD", candidate_tree="",
                                                     source_tree="")])
        no_candidate = code != 0 and "has no candidate_tree" in out
        code, out = check(rows=[{"start_id": "S0", "result": "PASS",
                                 "evidence_refs": ["EV-S0-BAD"]}],
                          scope=["S0"], evidence=[ev("EV-S0-BAD", case_id="A-T1")])
        wrong_case = code != 0 and "is not bound to S0" in out
        code, out = check(rows=[{"start_id": "S0", "result": "PASS",
                                 "evidence_refs": ["EV-S0-BAD"]}],
                          scope=["S0"], evidence=[ev("EV-S0-BAD", task_id="")])
        task_missing = code != 0 and "has no task_id" in out
        code, out = check(rows=[{"start_id": "S0", "result": "PASS",
                                 "evidence_refs": ["EV-S0-BAD"]}],
                          scope=["S0"], evidence=[ev("EV-S0-BAD", task_id="S0")])
        task_level = code != 0 and "START-level task_id" in out
        code, out = check(rows=[{"start_id": "S0", "result": "PASS",
                                 "evidence_refs": ["EV-S0-BAD"]}],
                          scope=["S0"], evidence=[ev("EV-S0-BAD", case_id="A-T1",
                                                     covers=["A-T0"])])
        covers_rejected = code != 0 and "is not bound to S0" in out
        dup_rejected = False
        code, out = check(rows=[{"start_id": "S0", "result": "FAIL",
                                 "evidence_refs": ["EV-S0"]},
                                {"start_id": "S0", "result": "PASS",
                                 "evidence_refs": ["EV-S0"]}],
                          scope=["S0"], evidence=[ev("EV-S0")])
        dup_rejected = code != 0 and "duplicate regression_results" in out
        code, out = check(rows=[{"start_id": "S0", "result": "PASS",
                                 "evidence_refs": ["EV-S0-BAD"]}],
                          scope=["S0"], evidence=[ev("EV-S0-BAD", exit_code=1)])
        exit_rejected = code != 0 and "exit_code=1" in out
        code, out = check(rows=[{"start_id": "S0", "result": "PASS",
                                 "evidence_refs": ["EV-S0-BAD"]}],
                          scope=["S0"], evidence=[ev("EV-S0-BAD", artifacts=["missing.txt"])])
        string_artifact_rejected = code != 0 and "missing or outside" in out
        code, out = check(rows=[{"start_id": "S0", "result": "PASS",
                                 "evidence_refs": ["EV-S0-BAD"]}],
                          scope=["S0"], evidence=[ev("EV-S0-BAD", artifacts=["junit"])])
        plain_artifact_ok = code == 0
        # Ledger drops the field but the plan still declares it, with no result.
        code, out = check(rows=None, scope=None, evidence=[ev("EV-S0")])
        scope_deleted_rejected = code != 0 and "REGRESSION_SCOPE_UNVERIFIED" in out
        # Plan-only prior START.
        plan2 = json.loads(json.dumps(plan))
        plan2["starts"].append({"start_id": "S2", "included_tasks": ["T2"]})
        plan2["starts"][0]["regression_scope"] = ["S2"]
        write(plan_path, json.dumps(plan2))
        tasks2 = json.loads(json.dumps(tasks_doc))
        tasks2["tasks"].append({"task_id": "T2", "start_id": "S2", "status": "DONE",
                                "acceptance_ids": ["A-T2"]})
        write(tasks_path, json.dumps(tasks2))
        code, out = check(rows=[{"start_id": "S2", "result": "PASS",
                                 "evidence_refs": ["EV-S2"]}],
                          scope=["S2"], evidence=[ev("EV-S2", task_id="T2", case_id="A-T2")])
        plan_only_rejected = code != 0 and "not in EXECUTION/STARTS" in out
        f10_ok = all([missing, current, no_candidate, wrong_case, task_missing, task_level,
                      covers_rejected, dup_rejected, exit_rejected, string_artifact_rejected,
                      plain_artifact_ok, scope_deleted_rejected, plan_only_rejected])
        results.append({"step": "audit-v5262:f10b-regression-bypasses",
                        "status": "PASS" if f10_ok else "FAIL",
                        "detail": f"missing={missing} current={current} no_candidate={no_candidate} "
                                  f"wrong_case={wrong_case} task_missing={task_missing} "
                                  f"task_level={task_level} covers={covers_rejected} dup={dup_rejected} "
                                  f"exit={exit_rejected} string_artifact={string_artifact_rejected} "
                                  f"plain_artifact={plain_artifact_ok} "
                                  f"scope_deleted={scope_deleted_rejected} "
                                  f"plan_only={plan_only_rejected}"})


def audit_v5264_probes(results):
    """Regressions for the independent v5.26.4 recheck (F1-F10 and section 3)."""
    import artifact_check
    import build_plan
    import build_prd_index
    import build_views
    import model_check
    import model_index
    import release_check
    import team_audit

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)

        def index(folder: Path, content: str):
            write(folder / "docs/prd/PRD.md", content)
            code, out = run([str(CHECKS / "build_prd_index.py"), "--root", str(folder),
                             "--prd", "docs/prd/PRD.md", "--write"])
            if code:
                raise RuntimeError(out[:800])
            return json.loads((folder / "EXECUTION/PRD_INDEX.json").read_text(encoding="utf-8"))

        # F1: the same header applies to every data row, and a permission
        # matrix row keeps its action and every subject's grant.
        f1 = base / "v5264-f1"
        row = ("| IDVAL | Must | Read the settlement reference and match the ledger. | "
               "Refund is recorded. | Empty orders stay pending. |")
        table = "\n".join(["# Billing", "",
                           "| ID | Class | Readback | Requirement | Negative |",
                           "|---|---|---|---|---|",
                           row.replace("IDVAL", "BILL-1"),
                           row.replace("IDVAL", "BILL-2")]) + "\n"
        idx = index(f1, table)
        per_line = {line: [s["text"] for s in idx["statements"] if s["line_start"] == line]
                    for line in (5, 6)}
        multirow_ok = all(any("Refund is recorded" in text for text in per_line[line])
                          and any("Empty orders" in text for text in per_line[line])
                          for line in (5, 6))
        f1m = base / "v5264-f1-matrix"
        matrix = ("# Permissions\n\n| 操作 | 平台管理员 | 运营 | 掌柜 |\n|---|---|---|---|\n"
                  "| 库存调整 | G | G+A | S+A |\n")
        midx = index(f1m, matrix)
        matrix_rows = [s for s in midx["statements"] if "库存调整" in str(s.get("text"))]
        matrix_ok = (len(matrix_rows) == 1
                     and "G+A" in matrix_rows[0]["text"] and "S+A" in matrix_rows[0]["text"]
                     and (matrix_rows[0].get("table_row") or {}).get("运营") == "G+A")
        results.append({"step": "v5264:prd-header-matrix",
                        "status": "PASS" if multirow_ok and matrix_ok else "FAIL",
                        "detail": f"rows={per_line} matrix={matrix_rows[:1]}"})

        # F1b: moving the same source text by a blank line keeps statement ids,
        # and an assignment made against the old ids still applies.
        f2 = base / "v5264-f2"
        source = "# P\n\n必须保留退款记录。\n\n系统必须记录支付流水。\n"
        original = index(f2, source)
        old_ids = {s["text"]: s["statement_id"] for s in original["statements"]}
        revised = index(f2, "\n" + source)
        new_ids = {s["text"]: s["statement_id"] for s in revised["statements"]}
        ids_stable = old_ids == new_ids
        sid = sorted(old_ids.values())[0]
        write(f2 / "assign.json", json.dumps({"statements": {
            sid: {"task_id": "T00", "case_ids": ["A-T00-1"]}}}, ensure_ascii=False) + chr(10))
        code, out = run([str(CHECKS / "build_prd_index.py"), "--root", str(f2),
                         "--prd", "docs/prd/PRD.md", "--assignments", "assign.json", "--write"])
        reuse_ok = code == 0
        results.append({"step": "v5264:prd-id-stability",
                        "status": "PASS" if ids_stable and reuse_ok else "FAIL",
                        "detail": f"stable={ids_stable} old={old_ids} new={new_ids} reuse={code}:{out[:300]}"})

        # F3: strict JSON values: nested booleans and adjacent 64-bit integers.
        def oracle(folder: Path, observed, expected):
            rel = "evidence/order/business_oracle.json"
            write(folder / rel, json.dumps({
                "object_id": "order", "status": "PASS",
                "postcondition": "The captured order is visible.",
                "readback": observed, "expected": expected}, ensure_ascii=False))
            return artifact_check.validate_artifact(folder, rel, strict=True)
        f3 = base / "v5264-f3"
        nested_bool = oracle(f3, {"membership": {"active": 1}},
                             {"membership": {"active": True}})
        big_int = oracle(f3, {"revision": 9007199254740993},
                         {"revision": 9007199254740992})
        exact = oracle(f3, {"membership": {"active": True}},
                       {"membership": {"active": True}})
        metadata = oracle(f3, {"status": "PAID"},
                          {"readback": "order.get", "postcondition": "The order reads PAID."})
        strict_ok = (bool(nested_bool) and bool(big_int) and not exact and not metadata)
        results.append({"step": "v5264:strict-json-values",
                        "status": "PASS" if strict_ok else "FAIL",
                        "detail": f"nested={nested_bool} big={big_int} exact={exact} metadata={metadata}"})

        # F5: two genuinely overlapping attempts remain concurrent when a later
        # retry is appended; a purely sequential pair is rejected.
        def concurrency(rows):
            rel = "evidence/audit/concurrency_trace.json"
            write(f3 / rel, json.dumps({"status": "PASS", "trace": {"attempts": rows}}))
            return artifact_check.validate_artifact(f3, rel, strict=True)
        span = [{"started_at": "2026-12-07T10:00:00.000000+00:00",
                 "finished_at": "2026-12-07T10:00:02.000000+00:00", "result": "PASS"},
                {"started_at": "2026-12-07T10:00:01.000000+00:00",
                 "finished_at": "2026-12-07T10:00:03.000000+00:00", "result": "PASS"}]
        later = [{"started_at": "2026-12-07T10:00:04.000000+00:00",
                  "finished_at": "2026-12-07T10:00:05.000000+00:00", "result": "PASS"}]
        overlap_retry = concurrency(span + later)
        sequential = concurrency([span[0], later[0]])
        conc_ok = not overlap_retry and bool(sequential)
        results.append({"step": "v5264:concurrency-retry",
                        "status": "PASS" if conc_ok else "FAIL",
                        "detail": f"overlap_retry={overlap_retry} sequential={sequential}"})

        # F6: the native Playwright JSON reporter is read, not treated as empty.
        f6 = base / "v5264-f6"
        f6.mkdir()
        native = {"config": {"version": "1.65.1"},
                  "suites": [{"title": "receipt.spec.cjs", "specs": [{
                      "title": "J-receipt", "ok": True, "tests": [{
                          "projectName": "chromium",
                          "annotations": [
                              {"type": "journey_id", "description": "J-receipt"},
                              {"type": "negative_assertions", "description": "second charge is zero"}],
                          "status": "expected",
                          "results": [{"retry": 0, "status": "passed"}]}]}]}],
                  "stats": {"expected": 1, "skipped": 0, "unexpected": 0, "flaky": 0}}
        report = f6 / "playwright.json"
        write(report, json.dumps(native))
        rows = release_check._native_rc_rows(report)
        plan = {"journey_registry": [{"journey_id": "J-receipt", "priority": "P0",
                                      "browsers": ["chromium"]}]}
        case = {"journey_id": "J-receipt", "browser": "chromium", "status": "PASS",
                "first_run_status": "PASS", "retries": 0, "flaky": 0, "skipped": 0,
                "negative_assertions": True, "native_report_path": "playwright.json",
                "native_report_sha256": hashlib.sha256(report.read_bytes()).hexdigest()}
        matrix_errors = release_check.rc_journey_matrix_errors(
            f6, plan, {"journey_cases": [case]})
        playlist_ok = (len(rows) == 1 and rows[0].get("result") == "PASS"
                       and rows[0].get("browser") == "chromium" and not matrix_errors)
        results.append({"step": "v5264:playwright-native",
                        "status": "PASS" if playlist_ok else "FAIL",
                        "detail": f"rows={rows} errors={matrix_errors}"})

        # F4: a changed domain failure branch reaches the domain reviewer.
        template = base / "v5264-scope-template"
        write_compiler_fixture(template)
        scopes = {}
        for name in ("old", "new"):
            root = base / ("v5264-scope-" + name)
            shutil.copytree(template, root)
            if name == "new":
                txpath = root / "MODEL/transactions.json"
                txs = json.loads(txpath.read_text(encoding="utf-8"))
                txs["transactions"][0]["failure_cases"].append(
                    "A paid order with failed allocation keeps its payment and a repair job.")
                write(txpath, json.dumps(txs, ensure_ascii=False, indent=2) + chr(10))
                appfile = root / "MODEL/APPLICABILITY.json"
                app = json.loads(appfile.read_text(encoding="utf-8"))
                app["review"]["content_digest"] = model_index.review_digest(root)
                write(appfile, json.dumps(app, ensure_ascii=False, indent=2) + chr(10))
            for step in ("model_index.py", "build_plan.py", "build_onepack.py"):
                code, out = run([str(CHECKS / step), "--root", str(root), "--write"])
                if code:
                    raise RuntimeError(f"{step}: {out[:600]}")
            _c, roles = team_audit.scopes(root)
            scopes[name] = {r["role"]: r["scope_digest"] for r in roles}
        changed_roles = sorted(role for role in scopes["old"]
                               if scopes["old"][role] != scopes["new"].get(role))
        results.append({"step": "v5264:model-failure-scope",
                        "status": "PASS" if "DOMAIN_ARCH" in changed_roles else "FAIL",
                        "detail": f"changed={changed_roles}"})

        # Section 3b: a documented generic NOT_APPLICABLE model compiles without
        # inventing a domain transaction or business object.
        f7 = base / "v5264-generic"
        write_compiler_fixture(f7, "# 输出格式\n\n报表必须保留列顺序。\n\n报表必须保留原有时区。\n")
        shutil.rmtree(f7 / "MODEL")
        app = {"schema_version": "1.0", "profile": "generic", "model_decision": "NOT_APPLICABLE",
               "sections": {key: {"decision": "N/A",
                                  "reason": "Local pure text formatter without a domain model.",
                                  "source_refs": ["docs/prd/PRD.md"]}
                            for key in model_check.GATED_SECTIONS},
               "review": {"verdict": "PASS", "reviewer": "audit-fixture-reviewer"}}
        write(f7 / "MODEL/APPLICABILITY.json", json.dumps(app, ensure_ascii=False, indent=2) + chr(10))
        app["review"]["content_digest"] = model_index.review_digest(f7)
        write(f7 / "MODEL/APPLICABILITY.json", json.dumps(app, ensure_ascii=False, indent=2) + chr(10))
        mapping_file = f7 / "construction/PLAN_MAPPING.json"
        mapping = json.loads(mapping_file.read_text(encoding="utf-8"))
        for key in ("transaction_id", "business_object", "provider_ids", "page_ids", "journey_ids"):
            mapping["tasks"][0].pop(key, None)
        mapping["starts"][0]["title"] = "Formatted report"
        mapping["tasks"][0].update(title="Format report",
                                   observable_outcome="Report keeps column order and timezone.",
                                   write_paths=["src/formatter/"],
                                   test_paths=["tests/formatter.spec.ts"])
        mapping["discovery"]["system"]["source"] = "construction/format-contract.md"
        write(f7 / "construction/format-contract.md",
              "Local input and output strings. No persistence.\n")
        write(mapping_file, json.dumps(mapping, ensure_ascii=False, indent=2) + chr(10))
        write_semantic_promotions(f7)
        model_code, model_out = run([str(CHECKS / "model_check.py"), "--root", str(f7)])
        build_code, build_out = run([str(CHECKS / "build_plan.py"), "--root", str(f7), "--write"])
        generic_ok = (model_code == 0 and build_code == 0
                      and json.loads(build_out).get("result") == "WRITTEN")
        results.append({"step": "v5264:generic-model-build",
                        "status": "PASS" if generic_ok else "FAIL",
                        "detail": f"model={model_code} build={build_code}:{build_out[:300]}"})

        # Section 3a/3b + F8/F10: the default recipe, the generated exporter,
        # and the entry/view projections of the same state.
        f8 = base / "v5264-default"
        f8.mkdir()
        if not e2e_build(f8):
            raise RuntimeError("default recipe fixture failed to build")
        no_registry = not (f8 / "CURRENT_SPEC/CONTRACT_REGISTRY.json").is_file()
        status_code, status_out = run([str(f8 / "scripts/update_status.py"), "--root", str(f8)])
        status_ok = status_code == 0 and (f8 / "PACKAGE_STATUS.json").is_file()
        entry_before = (f8 / "START_HERE.md").read_bytes()
        build_code, build_out = run([str(f8 / "scripts/finalize_package.py"),
                                     "--phase", "build", "--root", str(f8)])
        write_team_receipts(f8)
        verify_code, verify_out = run([str(f8 / "scripts/finalize_package.py"),
                                       "--phase", "verify", "--resume", "--root", str(f8)])
        recipe = json.loads(verify_out) if verify_out.strip().startswith("{") else {}
        archive = base / "v5264-default.zip"
        export_code, export_out = run([str(f8 / "scripts/export_package.py"),
                                       "--allow-warn",
                                       "--root", str(f8), "--out", str(archive)])
        export_doc = json.loads(export_out) if export_out.strip().startswith("{") else {}
        export_ok = (export_code == 0 and export_doc.get("result") == "EXPORTED"
                     and archive.is_file() and int(export_doc.get("files") or 0) > 0)
        reopened = {}
        if archive.is_file():
            import zipfile
            extract = base / "v5264-default-unzipped"
            with zipfile.ZipFile(archive) as zf:
                zf.extractall(extract)
            for script, args, key in (
                    ("onepack.py", ["verify"], "verify"),
                    ("build_manifest.py", ["--check"], "manifest"),
                    ("export_package.py", ["--check-control"], "control")):
                code, _ = run([str(extract / "scripts" / script), *args, "--root", str(extract)])
                reopened[key] = code
        reopened_ok = (reopened.get("verify") == 0 and reopened.get("manifest") == 0
                       and reopened.get("control") == 0)
        # A closed state must project into the entry page and the machine view.
        starts_path = f8 / "EXECUTION/STARTS.json"
        starts_doc = json.loads(starts_path.read_text(encoding="utf-8"))
        for row in starts_doc.get("starts") or []:
            row["start_status"] = "CLOSED_DONE"
            row["status"] = "CLOSED_DONE"
        write(starts_path, json.dumps(starts_doc, ensure_ascii=False, indent=2) + chr(10))
        tasks_path = f8 / "EXECUTION/TASKS.json"
        tasks_doc = json.loads(tasks_path.read_text(encoding="utf-8"))
        for row in tasks_doc.get("tasks") or []:
            row["status"] = "DONE"
        write(tasks_path, json.dumps(tasks_doc, ensure_ascii=False, indent=2) + chr(10))
        views_code, _ = run([str(f8 / "scripts/build_views.py"), "--root", str(f8)])
        entry_after = (f8 / "START_HERE.md").read_text(encoding="utf-8")
        views = json.loads((f8 / "EXECUTION/VIEWS.json").read_text(encoding="utf-8"))
        projection_ok = (views_code == 0 and entry_after.encode() != entry_before
                         and "全部 `NOT_RUN`" not in entry_after
                         and "已完成 2/2" in entry_after
                         and views.get("state_source") == "state/STATE.json"
                         and bool(views.get("next_legal_action")))
        default_ok = all([no_registry, status_ok, build_code == 0, verify_code == 0,
                          recipe.get("result") == "PASS", export_ok, reopened_ok, projection_ok])
        results.append({"step": "v5264:default-recipe-export",
                        "status": "PASS" if default_ok else "FAIL",
                        "detail": f"no_registry={no_registry} status={status_code} build={build_code} "
                                  f"verify={verify_code}/{recipe.get('result')} export={export_code}/"
                                  f"{export_doc.get('result')} files={export_doc.get('files')} "
                                  f"reopened={reopened} projection={projection_ok} "
                                  f"entry_changed={entry_after.encode() != entry_before} "
                                  f"next={views.get('next_legal_action')} out={verify_out[:300]}"})

A11Y_BAD_PAGE = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
                 '<title>Scan</title></head><body><main><h1>Consent</h1>'
                 '<div role="checkbox" tabindex="0" aria-label="I agree">I agree</div>'
                 '</main></body></html>\n')
A11Y_GOOD_PAGE = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
                  '<title>Scan</title></head><body><main><h1>Consent</h1>'
                  '<div role="checkbox" tabindex="0" aria-checked="false" '
                  'aria-label="I agree">I agree</div></main></body></html>\n')
A11Y_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]


def a11y_v5266_probes(results):
    """Acceptance for automatic accessibility evidence (v5.26.6)."""
    import artifact_check
    import build_views
    import execution_gate

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)

        def gate_command(out_rel: str, page_rel: str, state: str = "default",
                         extra: str = "") -> str:
            return (f"python3 scripts/a11y_scan.py --out {out_rel} --page {page_rel} "
                    f"--state {state} --viewport 1024x768 "
                    f"--tags {','.join(A11Y_TAGS)} --case-id A-T01-A11Y {extra}").strip()

        def build_a11y_package(root: Path, page_html: str, *, tdd: str = "OFF",
                               a11y_gate: bool = True, a11y_case: bool = True,
                               page_rel: str = "docs/a11y/page.html",
                               state: str = "default", extra: str = "",
                               permission_gate: bool = False) -> str:
            root.mkdir(parents=True, exist_ok=True)
            e2e_model(root)
            sids, pairs = e2e_prd(root)
            e2e_mapping(root, sids, pairs, tdd_case_policy=tdd)
            write(root / "docs/ui-skill", "# UI skill artifact\n")
            write(root / "tests/e2e/harness.json",
                  '{"runner": "playwright", "fixture_namespace": "fixture-order"}\n')
            write(root / "tests/api/test_ui_browser.py", E2E_UI_BROWSER_SRC)
            write(root / "tests/run_case.py", E2E_RUN_CASE_SRC)
            write(root / "tests/conftest.py", E2E_CONFTEST_SRC)
            write(root / "tests/a11y_case.py", E2E_A11Y_CASE_SRC)
            write(root / page_rel, page_html)
            out_rel = "evidence/T01/A-T01-A11Y/axe_report.json"
            cmd = gate_command(out_rel, page_rel, state, extra)
            mapping_path = root / "construction/PLAN_MAPPING.json"
            mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
            for task_row in mapping.get("tasks") or []:
                if isinstance(task_row, dict) and str(task_row.get("task_id")) == "T01":
                    task_row["depends_on"] = []
            if a11y_gate:
                gate = next((g for g in mapping["acceptance"]
                             if g.get("acceptance_id") == "A-T01-A11Y"), None)
                if gate is not None:
                    gate.update({
                        "command": cmd, "required_artifacts": ["axe_report"],
                        "axe_url": page_rel, "axe_state": state,
                        "axe_tags": list(A11Y_TAGS), "axe_engine": "axe-core",
                        "axe_engine_version": "4.10.3", "viewport": "1024x768",
                    })
            else:
                mapping["acceptance"] = [g for g in mapping["acceptance"]
                                         if g.get("acceptance_id") != "A-T01-A11Y"]
                mapping["tasks"][1]["acceptance_ids"] = [
                    x for x in mapping["tasks"][1]["acceptance_ids"] if x != "A-T01-A11Y"]
            if a11y_case:
                case = next((c for c in mapping["tasks"][1]["e2e_binding"]["cases"]
                             if c.get("case_id") == "A-T01-A11Y"), None)
                if case is not None:
                    case.update({"command": cmd, "required_artifacts": ["axe_report"],
                                 "test_path": "scripts/a11y_scan.py"})
            else:
                mapping["tasks"][1]["e2e_binding"]["cases"] = [
                    c for c in mapping["tasks"][1]["e2e_binding"]["cases"]
                    if c.get("case_id") != "A-T01-A11Y"]
            if permission_gate:
                mapping["acceptance"].append({
                    "acceptance_id": "A-T01-PERM", "task_id": "T01",
                    "layer": "TASK_FOCUSED",
                    "command": ("python3 tests/run_case.py tests/api/test_api.py "
                                "evidence/T01/A-T01-PERM/junit"),
                    "oracle": "permission denial is recorded without a write",
                    "required_artifacts": ["junit"]})
                mapping["tasks"][1]["acceptance_ids"].append("A-T01-PERM")
            mapping["tasks"][1]["depends_on"] = []
            write(mapping_path, json.dumps(mapping, ensure_ascii=False, indent=2) + chr(10))
            assert write_prd_derivation(root), "a11y fixture derivation failed validation"
            for script in ("build_plan.py", "build_onepack.py"):
                code, out = run([str(CHECKS / script), "--root", str(root), "--write"])
                if code:
                    raise RuntimeError(f"{script}: {out[:800]}")
            code, out = run([str(CHECKS / "gspec.py"), "write", "--root", str(root)])
            if code:
                raise RuntimeError(f"gspec.py: {out[:800]}")
            run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(root)])
            write_team_receipts(root)
            run([str(CHECKS / "team_audit.py"), "verify", "--root", str(root), "--write"])
            return cmd

        def run_scan(root: Path, cmd: str):
            out_rel = "evidence/T01/A-T01-A11Y/axe_report.json"
            write_chain_plan(root)
            prepare_run_package(root)
            auth_path = root / "EXECUTION/AUTHORIZATION.json"
            auth = json.loads(auth_path.read_text(encoding="utf-8"))
            auth["scope"] = {"starts": ["START_00", "START_01"]}
            effective = json.loads((root / "construction/effective-plan.json")
                                  .read_text(encoding="utf-8"))
            auth["package_digest"] = effective["plan_digest"]
            auth["plan_digest"] = effective["plan_digest"]
            write(auth_path, json.dumps(auth, ensure_ascii=False, indent=2) + chr(10))
            write_cognition_receipt(root, "START_00")
            write_cognition_receipt(root, "START_01")

            def sx(*args):
                return run([str(CHECKS / "onepack.py"), *args, "--root", str(root)])
            sx("chain", "start", "--write")
            sx("start", "START_00")
            sx("run", "task-begin", "--task", "T01", "--write")
            write(root / "tests/api/a11y_delta.txt", "delta\n")
            code, out = sx("run", "task-freeze", "--task", "T01", "--write")
            if code:
                return {"freeze": code, "out": out[:600], "report": None, "gate_errors": None}
            candidate = json.loads((root / "state/TASK_RUNS/T01.json")
                                   .read_text(encoding="utf-8"))["candidate"]["digest"]
            code, out = sx("evidence", "run", "--task", "T01", "--case", "A-T01-A11Y",
                           "--command", cmd, "--artifact", out_rel,
                           "--candidate", candidate, "--write")
            record = None
            index_path = root / "EXECUTION/EVIDENCE_INDEX.json"
            if index_path.is_file():
                records = json.loads(index_path.read_text(encoding="utf-8")).get("records") or []
                record = next((r for r in records
                               if str(r.get("case_id")) == "A-T01-A11Y"), None)
            gate_errors = None
            report_path = root / out_rel
            if record and report_path.is_file():
                acc = json.loads((root / "EXECUTION/ACCEPTANCE.json")
                                 .read_text(encoding="utf-8"))
                gate = next(g for g in acc["gates"]
                            if str(g.get("gate_id") or g.get("acceptance_id")) == "A-T01-A11Y")
                gate_errors = []
                execution_gate.Gate(root)._evidence(record, "T01", "", "probe",
                                                    gate_errors, gate)
            report = (json.loads(report_path.read_text(encoding="utf-8"))
                      if report_path.is_file() else None)
            return {"evidence_exit": code, "record": record, "report": report,
                    "gate_errors": gate_errors}

        # 1. Mixed Task: the browser case owns the scan; the permission case and
        # the API case do not inherit it. Removing the only owning case fails.
        mixed = base / "a11y-mixed"
        build_a11y_package(mixed, A11Y_GOOD_PAGE, permission_gate=True)
        acc = json.loads((mixed / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        gates = {str(g.get("gate_id") or g.get("acceptance_id")): g for g in acc["gates"]}
        dispatch_ok = ("axe_report" in (gates["A-T01-A11Y"].get("required_artifacts") or [])
                       and "axe_report" not in (gates["A-T01-PERM"].get("required_artifacts") or [])
                       and "axe_report" not in (gates["A-T01-1"].get("required_artifacts") or [])
                       and "axe_report" not in (gates["A-T01-E2E"].get("required_artifacts") or []))
        unowned = base / "a11y-unowned"
        build_a11y_package(unowned, A11Y_GOOD_PAGE, a11y_gate=False, a11y_case=False)
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(unowned)])
        unowned_ok = code != 0 and has_finding(out, "QUALITY_CASE_UNKNOWN", "P1")
        results.append({"step": "a11y:dispatch-by-case",
                        "status": "PASS" if dispatch_ok and unowned_ok else "FAIL",
                        "detail": f"dispatch={dispatch_ok} unowned={unowned_ok} "
                                  f"arts={ {k: v.get('required_artifacts') for k, v in gates.items()} }"})

        # 2. Real engine on the same minimal page: missing aria-checked is a
        # violation; adding it makes the same page clean.
        bad = base / "a11y-bad"
        bad_cmd = build_a11y_package(bad, A11Y_BAD_PAGE, permission_gate=True)
        bad_run = run_scan(bad, bad_cmd)
        bad_report = bad_run.get("report") or {}
        bad_record = bad_run.get("record") or {}
        bad_artifacts = [a for a in (bad_record.get("artifacts") or []) if isinstance(a, dict)]
        bad_ids = [v.get("id") for v in bad_report.get("violations") or []
                   if isinstance(v, dict)]
        bad_axe_errors = [e for e in (bad_run.get("gate_errors") or [])
                          if "axe" in e.lower()]
        bad_ok = (bad_run.get("evidence_exit") == 0
                  and bad_record.get("evidence_level") == "HOST_VERIFIED"
                  and bool(bad_record.get("candidate_tree"))
                  and any(str(a.get("path") or "").endswith("axe_report.json")
                          and str(a.get("sha256") or "").startswith("sha256:")
                          for a in bad_artifacts)
                  and "aria-required-attr" in bad_ids
                  and any("unresolved violations" in e for e in bad_axe_errors))
        good = base / "a11y-good"
        good_cmd = build_a11y_package(good, A11Y_GOOD_PAGE, permission_gate=True)
        good_run = run_scan(good, good_cmd)
        good_report = good_run.get("report") or {}
        good_record = good_run.get("record") or {}
        good_ok = (good_run.get("evidence_exit") == 0
                   and bool(good_record.get("candidate_tree"))
                   and good_record.get("candidate_tree") != bad_record.get("candidate_tree")
                   and (good_run.get("report") or {}).get("violations") == []
                   and not [e for e in (good_run.get("gate_errors") or [])
                            if "axe" in e.lower()]
                   and (good_report.get("testEngine") or {}).get("name") == "axe-core"
                   and str((good_report.get("engine") or {}).get("version")) == "4.10.3")
        engine_sha = (good_report.get("engine") or {}).get("sha256")
        sums = (good / "vendor/axe-core/SHA256SUMS").read_text(encoding="utf-8")
        sha_ok = bool(engine_sha) and engine_sha.replace("sha256:", "") in sums
        results.append({"step": "a11y:real-engine-scan",
                        "status": "PASS" if bad_ok and good_ok and sha_ok else "FAIL",
                        "detail": f"bad={bad_ok} ids={bad_ids[:4]} bad_errors={bad_axe_errors[:2]} "
                                  f"good={good_ok} violations={len(good_report.get('violations') or [])} "
                                  f"sha={sha_ok} bad_run={str(bad_run)[:300]} "
                                  f"good_run={str(good_run)[:300]}"})

        # 3. A report must be the engine's native result bound to this run.
        root = base / "a11y-reports"
        root.mkdir(parents=True)
        now = datetime.now(timezone.utc)
        window = {"started_at": (now - timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "finished_at": (now + timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")}
        adapter_rel = "tests/a11y.spec.ts"
        adapter_body = "playwright axe-core native runner\n"
        engine_rel = "vendor/axe-core/axe.min.js"
        engine_body = "// axe-core fixture\n"
        equiv_adapter_rel = "scripts/equiv_scan.ts"
        equiv_adapter_body = "playwright equivalent engine runner\n"
        equiv_engine_rel = "vendor/equiv-a11y/engine.js"
        equiv_engine_body = "// equivalent engine\n"
        for rel, body in ((adapter_rel, adapter_body), (engine_rel, engine_body),
                          (equiv_adapter_rel, equiv_adapter_body),
                          (equiv_engine_rel, equiv_engine_body)):
            write(root / rel, body)
        write(root / "vendor/axe-core/VERSION", "axe-core 4.10.3\n")
        write(root / "docs/a11y/page.html", "<html><body>fixture</body></html>\n")
        write(root / "docs/a11y/other.html", "<html><body>other</body></html>\n")
        page_url = (root / "docs/a11y/page.html").resolve().as_uri()
        other_url = (root / "docs/a11y/other.html").resolve().as_uri()

        def sha(body):
            return "sha256:" + hashlib.sha256(body.encode()).hexdigest()
        ctx = {"started_at": window["started_at"], "finished_at": window["finished_at"],
               "case_id": "A-T01-A11Y", "url": "docs/a11y/page.html", "state": "default",
               "viewport": "1024x768", "tags": list(A11Y_TAGS), "engine": "axe-core",
               "engine_version": "4.10.3", "adapter": adapter_rel,
               "command": "pnpm exec playwright test tests/a11y.spec.ts"}
        native = {"testEngine": {"name": "axe-core", "version": "4.10.3"},
                  "url": page_url,
                  "timestamp": now.isoformat(),
                  "violations": [], "passes": [{"id": "region"}],
                  "incomplete": [], "inapplicable": [],
                  "viewport": "1024x768", "state": "default",
                  "runTags": list(A11Y_TAGS), "caseId": "A-T01-A11Y",
                  "adapter": {"path": adapter_rel, "sha256": sha(adapter_body)},
                  "engine": {"name": "axe-core", "version": "4.10.3",
                             "path": engine_rel, "sha256": sha(engine_body)}}

        def judged(name: str, doc, context=None) -> dict:
            rel = f"{name}/axe_report.json"
            (root / name).mkdir(parents=True, exist_ok=True)
            write(root / rel, doc if isinstance(doc, str) else json.dumps(doc))
            return {"strict": artifact_check.validate_artifact(root, rel, strict=True,
                                                               context=context),
                    "plain": artifact_check.validate_artifact(root, rel, strict=False,
                                                              context=context)}

        summary = {"status": "PASS", "violations": [], "tool": "axe-core",
                   "url": "docs/a11y/page.html", "viewport": "1024x768",
                   "ruleset": "wcag2.2aa"}
        conflict = dict(native, status="PASS", result="FAIL")
        not_applicable = dict(native, applicable=False)
        wrong_page = dict(native, url=other_url)
        wrong_state = dict(native, state="dialog-open")
        wrong_viewport = dict(native, viewport="390x844")
        wrong_tags = dict(native, runTags=["best-practice"])
        old = dict(native, timestamp="2026-01-01T00:00:00Z")
        wrong_engine = dict(native, testEngine={"name": "axe-core", "version": "4.9.0"})
        equivalent = dict(native,
                          testEngine={"name": "equivalent-a11y", "version": "1.2.3"},
                          adapter={"path": equiv_adapter_rel,
                                   "sha256": sha(equiv_adapter_body)},
                          engine={"name": "equivalent-a11y", "version": "1.2.3",
                                  "path": equiv_engine_rel,
                                  "sha256": sha(equiv_engine_body)})
        eq_ctx = dict(ctx, engine="equivalent-a11y", engine_version="1.2.3",
                      equivalent_scope="internal engine, native schema",
                      engine_sha256=sha(equiv_engine_body),
                      adapter=equiv_adapter_rel,
                      command="node scripts/equiv_scan.ts")
        low = dict(native, violations=[{"id": "region", "impact": "minor"}],
                   incomplete=[{"id": "color-contrast", "impact": "serious"}])
        cand_ctx = dict(ctx, candidate_tree="sha256:aaa")
        cand_ok = dict(native, candidate="sha256:aaa")
        cand_bad = dict(native, candidate="sha256:bbb")
        label_ctx = dict(ctx, viewport="desktop",
                         viewport_px={"desktop": "1024x768"})
        label_bad = dict(native, viewport="390x844")
        label_bare_ctx = dict(ctx, viewport="desktop")
        clean = judged("native", native, ctx)
        cases = {
            "clean": clean,
            "summary": judged("summary", summary, ctx),
            "array": judged("array", [{"violations": []}], ctx),
            "conflict": judged("conflict", conflict, ctx),
            "n/a": judged("na", not_applicable, ctx),
            "wrong_page": judged("wrong_page", wrong_page, ctx),
            "wrong_state": judged("wrong_state", wrong_state, ctx),
            "wrong_viewport": judged("wrong_viewport", wrong_viewport, ctx),
            "wrong_tags": judged("wrong_tags", wrong_tags, ctx),
            "old_copy": judged("old_copy", old, ctx),
            "wrong_engine": judged("wrong_engine", wrong_engine, ctx),
            "equivalent": judged("equivalent", equivalent, eq_ctx),
            "equivalent_unscoped": judged("equivalent_unscoped", equivalent, ctx),
            "low_impact": judged("low_impact", low, ctx),
            "candidate_ok": judged("cand_ok", cand_ok, cand_ctx),
            "candidate_bad": judged("cand_bad", cand_bad, cand_ctx),
            "candidate_missing": judged("cand_missing", native, cand_ctx),
            "viewport_label_ok": judged("vp_label_ok", native, label_ctx),
            "viewport_label_bad": judged("vp_label_bad", label_bad, label_ctx),
            "viewport_label_bare": judged("vp_label_bare", native, label_bare_ctx),
        }
        rejected = all(cases[name]["strict"] and cases[name]["plain"]
                       for name in ("summary", "array", "conflict", "n/a", "wrong_page",
                                    "wrong_state", "wrong_viewport", "wrong_tags",
                                    "old_copy", "wrong_engine", "equivalent_unscoped",
                                    "candidate_bad", "candidate_missing",
                                    "viewport_label_bad", "viewport_label_bare"))
        accepted = (not cases["clean"]["strict"] and not cases["clean"]["plain"]
                    and not cases["low_impact"]["strict"] and not cases["low_impact"]["plain"]
                    and not cases["equivalent"]["strict"] and not cases["equivalent"]["plain"]
                    and not cases["candidate_ok"]["strict"] and not cases["candidate_ok"]["plain"]
                    and not cases["viewport_label_ok"]["strict"]
                    and not cases["viewport_label_ok"]["plain"])
        results.append({"step": "a11y:report-rejections",
                        "status": "PASS" if rejected and accepted else "FAIL",
                        "detail": f"rejected={rejected} accepted={accepted} "
                                  f"cases={ {k: v for k, v in cases.items() if v['strict'] or v['plain']} }"})

        # 4. A real run of the wrong page/state does not sign the page gate.
        dialog = base / "a11y-dialog"
        dialog_cmd = build_a11y_package(
            dialog, A11Y_GOOD_PAGE, page_rel="docs/a11y/dialog.html",
            state="dialog-open", extra='--ready-selector "[role=dialog]" --ready-timeout 2000')
        dialog_run = run_scan(dialog, dialog_cmd)
        dialog_record = dialog_run.get("record") or {}
        dialog_ok = (dialog_run.get("evidence_exit") != 0
                     and dialog_run.get("report") is None
                     and str(dialog_record.get("result") or "").upper() != "PASS")
        no_dom = base / "a11y-no-dom"
        build_a11y_package(no_dom, A11Y_GOOD_PAGE, extra="--browser /nonexistent/chromium")
        # The adapter reports ENVIRONMENT_MISSING before any scan runs.
        proc = run([str(no_dom / "scripts/a11y_scan.py"),
                    "--out", "evidence/T01/A-T01-A11Y/axe_report.json",
                    "--page", "docs/a11y/page.html", "--browser", "/nonexistent/chromium",
                    "--case-id", "A-T01-A11Y"], cwd=no_dom)
        env_ok = proc[0] == 2 and "ENVIRONMENT_MISSING" in proc[1]
        wrong_ok = dialog_ok and env_ok
        results.append({"step": "a11y:wrong-state-environment",
                        "status": "PASS" if wrong_ok else "FAIL",
                        "detail": f"dialog={dialog_ok} env={env_ok} "
                                  f"run={str(dialog_run)[:300]} proc={str(proc)[:200]}"})

        # 5. Lower-impact violations and incomplete items stay visible in the
        # handoff; an independent keyboard/focus failure still fails.
        handoff = base / "a11y-handoff"
        handoff.mkdir(parents=True)
        artifact_rel = "evidence/T00/A-T00-A11Y/axe_report.json"
        write(handoff / artifact_rel, json.dumps(dict(
            native, caseId="A-T00-A11Y",
            violations=[{"id": "region", "impact": "minor"}],
            incomplete=[{"id": "color-contrast", "impact": "serious"}])))
        write(handoff / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [
            {"evidence_id": "EV-A11Y", "task_id": "T00", "case_id": "A-T00-A11Y",
             "artifacts": [{"path": artifact_rel}]}]}))
        write(handoff / "EXECUTION/STARTS.json", json.dumps({"starts": [
            {"start_id": "START_00", "status": "PLANNED", "task_ids": ["T00"]}]}))
        write(handoff / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T00", "status": "PLANNED"}]}))
        write(handoff / "EXECUTION/ACCEPTANCE.json", json.dumps({"gates": []}))
        write(handoff / "START_HERE.md",
              "# Fixture\n\n- 状态：`PREPARED_NOT_EXECUTED`\n"
              "- 业务代码：`NOT_IMPLEMENTED`\n"
              "- START：1；Task：1；Acceptance：0（全部 `NOT_RUN`）\n")
        code, _ = run([str(CHECKS / "build_views.py"), "--root", str(handoff)])
        views = json.loads((handoff / "EXECUTION/VIEWS.json").read_text(encoding="utf-8"))
        entry = (handoff / "START_HERE.md").read_text(encoding="utf-8")
        a11y = views.get("a11y") or {}
        visible = (a11y.get("native_runs") == 1
                   and (a11y.get("violations") or {}).get("minor") == 1
                   and a11y.get("incomplete") == 1
                   and "A11y:" in entry and "minor" in entry)
        write(handoff / "evidence/T00/A-T00-KEY/keyboard_trace.json",
              json.dumps({"status": "FAIL", "focus_return": "#trigger"}))
        keyboard = artifact_check.validate_artifact(
            handoff, "evidence/T00/A-T00-KEY/keyboard_trace.json", strict=True,
            context={"focus_return": "#trigger"})
        write(handoff / "evidence/T00/A-T00-KEY/keyboard_trace.json",
              json.dumps({"status": "PASS", "focus_return": "#wrong",
                          "focus_sequence": ["#first", "#wrong"]}))
        keyboard_wrong = artifact_check.validate_artifact(
            handoff, "evidence/T00/A-T00-KEY/keyboard_trace.json", strict=True,
            context={"focus_return": "#trigger"})
        results.append({"step": "a11y:handoff-visibility",
                        "status": "PASS" if visible and keyboard and keyboard_wrong else "FAIL",
                        "detail": f"a11y={a11y} entry_line={[l for l in entry.splitlines() if 'A11y:' in l]} "
                                  f"keyboard={keyboard} keyboard_wrong={keyboard_wrong}"})

        # 6. Equivalent engines need a declared scope; the shipped engine is
        # integrity-checked, and missing environment keeps the scan unverified.
        equiv = base / "a11y-equivalent"
        build_a11y_package(equiv, A11Y_GOOD_PAGE)
        tamper = equiv / "vendor/axe-core/axe.min.js"
        original = tamper.read_bytes()
        tamper.write_bytes(original + b"\n// tampered\n")
        proc = run([str(equiv / "scripts/a11y_scan.py"),
                    "--out", "evidence/T01/A-T01-A11Y/axe_report.json",
                    "--page", "docs/a11y/page.html", "--case-id", "A-T01-A11Y"], cwd=equiv)
        integrity_ok = proc[0] == 3 and "ENGINE_INTEGRITY_ERROR" in proc[1]
        tamper.write_bytes(original)
        equivalent_ok = (not cases["equivalent"]["strict"]
                         and bool(cases["equivalent_unscoped"]["strict"]))
        results.append({"step": "a11y:equivalent-integrity",
                        "status": "PASS" if integrity_ok and equivalent_ok else "FAIL",
                        "detail": f"integrity={integrity_ok} equivalent={equivalent_ok} "
                                  f"proc={str(proc)[:200]}"})

def audit_v5266_probes(results):
    """Regressions for the v5.26.6 independent audit (A-G and the control list)."""
    import artifact_check
    import host_evidence
    import model_check
    import model_index

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)

        # E: 操作/权限/功能 headers keep the same role grants, and moving the
        # text keeps the ids so an existing assignment still applies.
        def matrix(folder: Path, heading: str, padding: int = 0, assignments=None):
            folder.mkdir(parents=True)
            write(folder / "docs/prd/PRD.md",
                  "# 工单权限\n\n" + "\n" * padding +
                  f"| {heading} | 排班员 | 复核员 |\n|---|---|---|\n"
                  "| 关闭工单 | 禁止 | 允许 |\n| 调整班次 | 允许 | 禁止 |\n")
            args = [str(CHECKS / "build_prd_index.py"), "--root", str(folder),
                    "--prd", "docs/prd/PRD.md", "--write"]
            if assignments:
                write(folder / "assign.json", json.dumps({"statements": assignments},
                                                        ensure_ascii=False) + chr(10))
                args.extend(["--assignments", "assign.json"])
            code, out = run(args)
            if code:
                raise RuntimeError(out[:600])
            return json.loads((folder / "EXECUTION/PRD_INDEX.json").read_text(
                encoding="utf-8"))
        heads = {name: matrix(base / f"m-{name}", name)
                 for name in ("操作", "权限", "功能")}
        rows = {name: [{k: s.get(k) for k in ("statement_id", "text", "table_row")}
                       for s in doc["statements"]]
                for name, doc in heads.items()}
        def subject_view(name: str) -> list[dict]:
            view = []
            for row in rows[name]:
                table_row = dict(row.get("table_row") or {})
                header = name
                view.append({"text": row["text"],
                             "subjects": {k: v for k, v in table_row.items()
                                          if k != header}})
            return view
        matrix_ok = (subject_view("操作") == subject_view("权限") == subject_view("功能")
                     and all(row.get("table_row") for row in rows["功能"]))
        ids = {s["statement_id"]: {"class": "MUST", "task_id": "T-ROSTER",
                                   "case_ids": [f"A-ROLE-{i}"]}
               for i, s in enumerate(heads["操作"]["statements"], 1)}
        moved = matrix(base / "m-moved", "操作", 1, ids)
        reuse_ok = ([s["statement_id"] for s in moved["statements"]]
                    == [s["statement_id"] for s in heads["操作"]["statements"]])
        results.append({"step": "v5266:matrix-headers",
                        "status": "PASS" if matrix_ok and reuse_ok else "FAIL",
                        "detail": f"rows={rows} reuse={reuse_ok}"})

        # B: the documented postcondition form is a comparable assertion.
        broot = base / "postcondition"
        def oracle(observed, expected=None, own_post=None):
            rel = "evidence/o/business_oracle.json"
            doc = {"object_id": "order", "status": "PASS", "readback": observed}
            if expected is not None:
                doc["expected"] = expected
                doc["postcondition"] = expected.get("postcondition")
            if own_post is not None:
                doc["postcondition"] = own_post
            write(broot / rel, json.dumps(doc, ensure_ascii=False))
            return artifact_check.validate_artifact(broot, rel, strict=True)
        contract = {"readback": "order.get",
                    "postcondition": "The observed order status must be STORED."}
        failed = oracle({"status": "FAILED"}, contract)
        stored = oracle({"status": "STORED"}, contract)
        typed_failed = oracle({"status": "FAILED"}, {**contract, "status": "STORED"})
        typed_ok = oracle({"status": "STORED"}, {**contract, "status": "STORED"})
        descriptive = oracle({"status": "FAILED"},
                             {"readback": "order.get", "postcondition": "Order is visible."})
        string_failed = oracle("FAILED", contract)
        string_ok = oracle("STORED", contract)
        reads_failed = oracle({"status": "FAILED"},
                              {"readback": "order.get", "postcondition": "status reads STORED"})
        doc_sentence = oracle({"status": "FAILED"},
                              {"readback": "order.get",
                               "postcondition": "the same order reads PAID after reload"})
        quoted_bad = oracle({"status": "IN"},
                            {"readback": "order.get",
                             "postcondition": 'status must be "IN TRANSIT"'})
        quoted_ok = oracle({"status": "IN TRANSIT"},
                           {"readback": "order.get",
                            "postcondition": 'status must be "IN TRANSIT"'})
        int_bad = oracle({"total": 101},
                         {"readback": "order.get", "postcondition": "total must be 100"})
        int_ok = oracle({"total": 100},
                        {"readback": "order.get", "postcondition": "total must be 100"})
        zh_reads = oracle({"status": "FAILED"},
                          {"readback": "order.get", "postcondition": "必须读到 STORED"})
        zh_value = oracle({"状态": "待支付"},
                          {"readback": "order.get", "postcondition": "状态必须是已支付"})
        prose = oracle({"status": "STORED"},
                       {"readback": "order.get", "postcondition": "The order must be paid"})
        multi = oracle({"status": "STORED", "total": 1},
                       {"readback": "order.get",
                        "postcondition": "status must be STORED and total must be 100"})
        annotated = oracle({"status": "FAILED", "note": "checked"},
                           {"readback": "order.get", "note": "checked",
                            "postcondition": "status must be STORED"})
        contradiction = oracle({"status": "FAILED"},
                              {"readback": "order.get",
                               "postcondition": "status must be STORED",
                               "status": "FAILED"})
        own = oracle({"status": "FAILED"}, None, "status must be STORED")
        business_ok = (bool(failed) and not stored and bool(typed_failed)
                       and not typed_ok and not descriptive
                       and bool(string_failed) and not string_ok
                       and bool(reads_failed) and bool(doc_sentence)
                       and bool(quoted_bad) and not quoted_ok
                       and bool(int_bad) and not int_ok
                       and bool(zh_reads) and bool(zh_value)
                       and not prose and bool(multi) and bool(annotated)
                       and bool(contradiction) and bool(own))
        results.append({"step": "v5266:business-postcondition",
                        "status": "PASS" if business_ok else "FAIL",
                        "detail": f"failed={failed} stored={stored} typed={typed_failed}/{typed_ok} "
                                  f"desc={descriptive} string={string_failed}/{string_ok} "
                                  f"reads={reads_failed} doc={doc_sentence} "
                                  f"quote={quoted_bad}/{quoted_ok} int={int_bad}/{int_ok} "
                                  f"zh={zh_reads}/{zh_value} prose={prose} multi={multi} "
                                  f"note={annotated} contra={contradiction} own={own}"})

        # C: a P0 registry journey under another id must still reach the
        # outcome binding (or fail explicitly), never silently skip it.
        ok_root = base / "journey-ok"
        ok_root.mkdir()
        e2e_model(ok_root); sids, pairs = e2e_prd(ok_root); e2e_mapping(ok_root, sids, pairs)
        ok_code, ok_out = run([str(CHECKS / "build_plan.py"), "--root", str(ok_root), "--write"])
        bad_root = base / "journey-missing"
        bad_root.mkdir()
        e2e_model(bad_root); sids, pairs = e2e_prd(bad_root); e2e_mapping(bad_root, sids, pairs)
        model_path = bad_root / "MODEL/journeys.json"
        model = json.loads(model_path.read_text(encoding="utf-8"))
        for key in ("result_transaction_id", "result_object_id", "result_postcondition"):
            model["journeys"][0].pop(key, None)
        write(model_path, json.dumps(model, ensure_ascii=False, indent=2) + chr(10))
        appfile = bad_root / "MODEL/APPLICABILITY.json"
        app = json.loads(appfile.read_text(encoding="utf-8"))
        app["review"]["content_digest"] = model_index.review_digest(bad_root)
        write(appfile, json.dumps(app, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "model_index.py"), "--root", str(bad_root), "--write"])
        mapping_path = bad_root / "construction/PLAN_MAPPING.json"
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        old_id = mapping["journey_registry"][0]["journey_id"]
        mapping["journey_registry"][0]["journey_id"] = "J-receipt"
        mapping["journey_na"] = {old_id: {
            "reason": "the registered journey represents this model journey",
            "reviewer": "fixture-source-reader"}}
        mapping["starts"][0]["integration_journeys"] = ["J-receipt"]
        for case in mapping["tasks"][1]["e2e_binding"]["cases"]:
            case["journey_id"] = "J-receipt"
            case.pop("expected", None)
        for gate in mapping["acceptance"]:
            if (gate.get("acceptance_id") or gate.get("gate_id")) == "A-T01-E2E":
                gate.pop("expected", None)
        write(mapping_path, json.dumps(mapping, ensure_ascii=False, indent=2) + chr(10))
        bad_code, bad_out = run([str(CHECKS / "build_plan.py"), "--root", str(bad_root), "--write"])
        journey_ok = (ok_code == 0 and bad_code == 1
                      and "SLICE_JOURNEY_OUTCOME" in bad_out)
        results.append({"step": "v5266:journey-binding",
                        "status": "PASS" if journey_ok else "FAIL",
                        "detail": f"ok={ok_code} missing={bad_code}:{bad_out[:300]}"})

        # D: the axe contract survives into the ledger; the gate rejects a
        # wrong page/state/scope and a native-shaped JSON from a command that
        # did not invoke the adapter; a real adapter run carries provenance.
        aroot = base / "a11y-contract"
        aroot.mkdir()
        e2e_model(aroot); sids, pairs = e2e_prd(aroot)
        e2e_mapping(aroot, sids, pairs, tdd_case_policy="OFF")
        write(aroot / "docs/a11y/page.html", A11Y_GOOD_PAGE)
        mapping_path = aroot / "construction/PLAN_MAPPING.json"
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        gate = next(g for g in mapping["acceptance"]
                    if (g.get("acceptance_id") or g.get("gate_id")) == "A-T01-A11Y")
        gate.update({"axe_url": "docs/a11y/page.html", "axe_state": "default",
                     "axe_tags": list(A11Y_TAGS), "axe_engine": "axe-core",
                     "axe_engine_version": "4.10.3", "viewport": "1024x768"})
        write(mapping_path, json.dumps(mapping, ensure_ascii=False, indent=2) + chr(10))
        for script in ("build_plan.py", "build_onepack.py"):
            code, out = run([str(CHECKS / script), "--root", str(aroot), "--write"])
            if code:
                raise RuntimeError(f"{script}: {out[:800]}")
        ledger = json.loads((aroot / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        ledger_gate = next(g for g in ledger["gates"]
                           if str(g.get("gate_id") or g.get("acceptance_id")) == "A-T01-A11Y")
        projection_ok = all(ledger_gate.get(k) == gate.get(k) for k in
                            ("axe_url", "axe_state", "axe_tags", "axe_engine",
                             "axe_engine_version", "viewport"))
        scan_rel = "evidence/scan/axe_report"
        cmd = (f"python3 scripts/a11y_scan.py --out {scan_rel} --page docs/a11y/page.html "
               f"--state default --viewport 1024x768 --tags {','.join(A11Y_TAGS)} "
               f"--case-id A-T01-A11Y")
        code, out = run([str(aroot / "scripts/a11y_scan.py"), "--out", scan_rel,
                         "--page", "docs/a11y/page.html", "--state", "default",
                         "--viewport", "1024x768", "--tags", ",".join(A11Y_TAGS),
                         "--case-id", "A-T01-A11Y"], cwd=aroot)
        record = host_evidence.capture(aroot, "T01", "A-T01-A11Y", cmd, [scan_rel],
                                       candidate="sha256:fixture")
        context = {"command": cmd, "case_id": "A-T01-A11Y",
                   "started_at": record["started_at"], "finished_at": record["finished_at"],
                   "url": "docs/a11y/page.html", "state": "default",
                   "viewport": "1024x768", "tags": list(A11Y_TAGS),
                   "engine": "axe-core", "engine_version": "4.10.3"}
        real_errors = artifact_check.validate_artifact(
            aroot, record["artifacts"][0]["path"], cmd, strict=True, context=context)
        fake_rel = "evidence/fake/axe_report"
        write(aroot / fake_rel, json.dumps({
            "testEngine": {"name": "axe-core", "version": "4.10.3"},
            "url": "docs/a11y/page.html", "timestamp": record["started_at"],
            "violations": [], "passes": [], "incomplete": [], "inapplicable": [],
            "viewport": "1024x768", "state": "default", "runTags": list(A11Y_TAGS),
        }))
        fake_errors = artifact_check.validate_artifact(
            aroot, fake_rel, "python3 tests/run_case.py tests/api/test_ui_browser.py",
            strict=True, context=dict(context, command="python3 tests/run_case.py"))
        # A wrapper that only receives the adapter path as an argument must not
        # pass: the executed program is the wrapper, not the adapter.
        # Without a browser there is no report; the step then fails, not crashes.
        real_path = aroot / record["artifacts"][0]["path"]
        real_report = (json.loads(real_path.read_text(encoding="utf-8"))
                       if real_path.is_file() else {})
        wrapped_rel = "evidence/fake-wrapped/axe_report"
        write(aroot / wrapped_rel, json.dumps(real_report, ensure_ascii=False))
        wrapped_command = (f"python3 tests/a11y_case.py scripts/a11y_scan.py "
                           f"--out {wrapped_rel}")
        wrapped_errors = artifact_check.validate_artifact(
            aroot, wrapped_rel, wrapped_command, strict=True,
            context=dict(context, command=wrapped_command))
        # A native-shaped report with a false-like string is still N/A.
        na_rel = "evidence/fake-na/axe_report"
        write(aroot / na_rel, json.dumps({**real_report, "applicable": "false"},
                                         ensure_ascii=False))
        na_errors = artifact_check.validate_artifact(
            aroot, na_rel, cmd, strict=True, context=context)
        # A generic selector (body) is not evidence that a dialog opened.
        generic_rel = "evidence/body/axe_report"
        generic_cmd = (f"python3 scripts/a11y_scan.py --out {generic_rel} "
                       f"--page docs/a11y/page.html --state dialog-open "
                       f"--ready-selector body --case-id A-T01-A11Y")
        generic_code, generic_out = run([str(aroot / "scripts/a11y_scan.py"), "--out", generic_rel,
                               "--page", "docs/a11y/page.html", "--state", "dialog-open",
                               "--ready-selector", "body", "--case-id", "A-T01-A11Y"],
                              cwd=aroot)
        generic_record = host_evidence.capture(
            aroot, "T01", "A-T01-A11Y", generic_cmd, [generic_rel],
            candidate="sha256:fixture")
        generic_errors = artifact_check.validate_artifact(
            aroot, generic_rel, generic_cmd, strict=True,
            context=dict(context, command=generic_cmd, state="dialog-open",
                         started_at=generic_record["started_at"],
                         finished_at=generic_record["finished_at"]))
        # A declared adapter that the command really executes is allowed; its
        # provenance must match the executed file.
        (aroot / "tests").mkdir(exist_ok=True)
        shutil.copyfile(aroot / "scripts/a11y_scan.py", aroot / "tests/a11y_native.py")
        native_rel = "evidence/native/axe_report"
        native_cmd = (f"python3 tests/a11y_native.py --out {native_rel} "
                      f"--page docs/a11y/page.html --state default --viewport 1024x768 "
                      f"--tags {','.join(A11Y_TAGS)} --case-id A-T01-A11Y")
        native_code, _ = run([str(aroot / "tests/a11y_native.py"), "--out", native_rel,
                              "--page", "docs/a11y/page.html", "--state", "default",
                              "--viewport", "1024x768", "--tags", ",".join(A11Y_TAGS),
                              "--case-id", "A-T01-A11Y"], cwd=aroot)
        native_record = host_evidence.capture(
            aroot, "T01", "A-T01-A11Y", native_cmd, [native_rel],
            candidate="sha256:fixture")
        native_errors = artifact_check.validate_artifact(
            aroot, native_rel, native_cmd, strict=True,
            context=dict(context, command=native_cmd, adapter="tests/a11y_native.py",
                         started_at=native_record["started_at"],
                         finished_at=native_record["finished_at"]))
        label_code, _ = run([str(aroot / "scripts/a11y_scan.py"),
                             "--out", "evidence/scan/label.json",
                             "--page", "docs/a11y/page.html", "--state", "dialog-open",
                             "--case-id", "A-T01-A11Y"], cwd=aroot)
        a11y_ok = (projection_ok and code == 0 and not real_errors
                   and any("does not execute" in e for e in fake_errors)
                   and any("does not execute" in e for e in wrapped_errors)
                   and any("not applicable" in e for e in na_errors)
                   and generic_code == 4
                   and "always present" in generic_out
                   and native_code == 0 and not native_errors
                   and label_code == 4)
        results.append({"step": "v5266:a11y-contract",
                        "status": "PASS" if a11y_ok else "FAIL",
                        "detail": f"projection={projection_ok} scan={code} real={real_errors} "
                                  f"fake={fake_errors} wrapped={wrapped_errors} "
                                  f"na={na_errors} generic={generic_errors} "
                                  f"native={native_errors} label={label_code}"})

        # A: a later run may rewrite the command output paths; the earlier
        # record keeps its own snapshot and hash.
        eroot = base / "evidence-isolation"
        (eroot / "evidence").mkdir(parents=True)
        (eroot / "evidence/run.txt").write_text("first", encoding="utf-8")
        first = host_evidence.capture(
            eroot, "T", "C", "python3 -c \"open('evidence/run.txt','w').write('first')\"",
            ["evidence/run.txt"], candidate="sha256:first")
        first["kind"] = "RUN"
        host_evidence.append_record(eroot, first)
        second = host_evidence.capture(
            eroot, "T", "C", "python3 -c \"open('evidence/run.txt','w').write('second')\"",
            ["evidence/run.txt"], candidate="sha256:second")
        second["kind"] = "REGRESSION"
        host_evidence.append_record(eroot, second)
        third = host_evidence.capture(
            eroot, "T", "C", "python3 -c \"open('evidence/run.txt','w').write('third')\"",
            ["evidence/run.txt"], candidate="sha256:third")
        third["kind"] = "REGRESSION"
        host_evidence.append_record(eroot, third)
        index = json.loads((eroot / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        first_path = eroot / first["artifacts"][0]["path"]
        reg_rows = [r for r in index.get("records") or []
                    if str(r.get("kind") or "") == "REGRESSION"]
        history_ids = {str(h.get("evidence_id")) for row in reg_rows
                       for h in (row.get("history") or []) if isinstance(h, dict)}
        isolation_ok = (first["artifacts"][0]["path"] != second["artifacts"][0]["path"]
                        and first_path.is_file()
                        and first_path.read_text(encoding="utf-8") == "first"
                        and "sha256:" + hashlib.sha256(first_path.read_bytes()).hexdigest()
                        == first["artifacts"][0]["sha256"]
                        and len(index.get("records") or []) == 2
                        and len(reg_rows) == 1
                        and {str(second.get("evidence_id")),
                             str(third.get("evidence_id"))} & history_ids)
        results.append({"step": "v5266:evidence-isolation",
                        "status": "PASS" if isolation_ok else "FAIL",
                        "detail": f"first={first['artifacts'][0]['path']} "
                                  f"second={second['artifacts'][0]['path']} "
                                  f"records={len(index.get('records') or [])} "
                                  f"history={sorted(history_ids)}"})

        # G: a reviewed NOT_APPLICABLE model compiles and packages both with
        # and without an optional derived index.
        def generic_na(folder: Path, with_index: bool):
            folder.mkdir(parents=True)
            write_compiler_fixture(folder, "# 输出格式\n\n报表必须保留列顺序。\n\n报表必须保留重复行。\n")
            shutil.rmtree(folder / "MODEL")
            app = {"schema_version": "1.0", "profile": "generic",
                   "model_decision": "NOT_APPLICABLE",
                   "sections": {key: {"decision": "N/A",
                                      "reason": "Local pure text formatter without a domain model.",
                                      "source_refs": ["docs/prd/PRD.md"]}
                                for key in model_check.GATED_SECTIONS},
                   "review": {"verdict": "PASS", "reviewer": "audit-fixture-reviewer"}}
            write(folder / "MODEL/APPLICABILITY.json",
                  json.dumps(app, ensure_ascii=False, indent=2) + chr(10))
            app["review"]["content_digest"] = model_index.review_digest(folder)
            write(folder / "MODEL/APPLICABILITY.json",
                  json.dumps(app, ensure_ascii=False, indent=2) + chr(10))
            mapping_path = folder / "construction/PLAN_MAPPING.json"
            mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
            for key in ("transaction_id", "business_object", "provider_ids",
                        "page_ids", "journey_ids"):
                mapping["tasks"][0].pop(key, None)
            mapping["tasks"][0].update(title="Format report",
                                       observable_outcome="Report keeps columns and duplicate rows.",
                                       write_paths=["src/formatter/"],
                                       test_paths=["tests/formatter.spec.ts"])
            mapping["discovery"]["system"]["source"] = "construction/format-contract.md"
            write(folder / "construction/format-contract.md",
                  "Local input and output strings. No persistence.\n")
            write(mapping_path, json.dumps(mapping, ensure_ascii=False, indent=2) + chr(10))
            write_semantic_promotions(folder)
            if with_index:
                run([str(CHECKS / "model_index.py"), "--root", str(folder), "--write"])
            plan_code, plan_out = run([str(CHECKS / "build_plan.py"), "--root", str(folder), "--write"])
            pack_code, pack_out = run([str(CHECKS / "build_onepack.py"), "--root", str(folder), "--write"])
            return plan_code, pack_code, plan_out, pack_out
        indexed = generic_na(base / "na-indexed", True)
        plain = generic_na(base / "na-plain", False)
        na_ok = (indexed[0] == 0 and indexed[1] == 0 and plain[0] == 0 and plain[1] == 0)
        results.append({"step": "v5266:generic-na-index",
                        "status": "PASS" if na_ok else "FAIL",
                        "detail": f"indexed={indexed[0]}/{indexed[1]} plain={plain[0]}/{plain[1]} "
                                  f"out={indexed[3][:400]}{plain[3][:400]}"})

        # Control manifest: a normally exported self-generated control file is
        # not a stray file, while a real immutable file change is still caught.
        croot = base / "control-manifest"
        croot.mkdir()
        e2e_model(croot); sids, pairs = e2e_prd(croot); e2e_mapping(croot, sids, pairs)
        for script in ("build_plan.py", "build_onepack.py"):
            code, out = run([str(CHECKS / script), "--root", str(croot), "--write"])
            if code:
                raise RuntimeError(out[:600])
        write(croot / "CONTROL_MANIFEST.sha256", "00  MANIFEST.sha256\n")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(croot)])
        unlisted = [f for f in json.loads(out).get("findings") or []
                    if f.get("code") == "MANIFEST_UNLISTED"
                    and "CONTROL_MANIFEST" in str(f.get("path") or "")]
        manifest = croot / "PACKAGE_MANIFEST.md"
        original = manifest.read_text(encoding="utf-8")
        manifest.write_text(original + "\n<!-- changed -->\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(croot)])
        changed = has_finding(out, "MANIFEST_MISMATCH", "P1")
        manifest.write_text(original, encoding="utf-8")
        control_ok = not unlisted and changed
        results.append({"step": "v5266:control-manifest",
                        "status": "PASS" if control_ok else "FAIL",
                        "detail": f"unlisted={unlisted} changed={changed}"})

def sf_fix_probes(results):
    """SF-04: task-first close receipts must recompute their content digest."""
    import onepack as _op
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        gate_rel = "EXECUTION/GATES/START-S.json"
        (root / "EXECUTION/GATES").mkdir(parents=True)
        receipt = {"schema_version": "1.0", "kind": "START_CLOSE_GATE",
                   "start_id": "S", "status": "CLOSED_DONE",
                   "gate_result": {"result": "PASS", "errors": []},
                   "created_at": "2026-12-08T00:00:00Z"}
        receipt["receipt_digest"] = _op.canonical_digest(receipt)

        def row(payload):
            path = root / gate_rel
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
            return {"start_id": "S", "start_status": "CLOSED_DONE",
                    "close_gate": {"path": gate_rel,
                                   "digest": payload["receipt_digest"],
                                   "file_sha256": hashlib.sha256(
                                       path.read_bytes()).hexdigest()}}

        board = _op.OnePack(root)
        valid = board._task_first_close_problem(row(receipt))
        forged = dict(receipt, created_at="2026-12-09T00:00:00Z")
        tampered = board._task_first_close_problem(row(forged))
    ok = valid is None and "content digest" in str(tampered)
    results.append({"step": "sf04:task-close-digest",
                    "status": "PASS" if ok else "FAIL",
                    "detail": f"valid={valid} tampered={tampered}"})


def spec_core_probes(results):
    """Current CORE coverage needs Q01-Q12, V01-V16, the 12 families and a
    runtime metadata check that rejects missing or invented ids."""
    import quality_rules as qr
    expected_q = [f"Q{i:02d}" for i in range(1, 13)]
    expected_v = [f"V{i:02d}" for i in range(1, 17)]
    qids = {str(x) for ids in qr.TECH_DIMENSIONS.values() for x in ids}
    vids = ({str(x) for ids in qr.TECH_VISUAL_FACES.values() for x in ids}
            | set(qr.VISUAL_FACE_EVIDENCE_ONLY))
    families = {"E2E_BEHAVIOR", "A11Y_AUTOMATED", "KEYBOARD_FOCUS",
                "LAYOUT_GEOMETRY", "VISUAL_PROFESSIONAL_REVIEW", "FORM_FRICTION",
                "API_CONTRACT", "DB_MIGRATION", "CONCURRENCY_IDEMPOTENCY",
                "EVENTS_ASYNC", "SECURITY", "PERFORMANCE"}
    missing_q = [qid for qid in expected_q if qid not in qids]
    missing_v = [vid for vid in expected_v if vid not in vids]
    missing_f = sorted(families - set(qr.TECHNIQUES))
    unknown_probe = qr.missing_quality_metadata({
        "task_id": "T-QV",
        "quality_selection": [{"technique": "BUSINESS_ORACLE", "decision": "REQUIRED",
                               "dimensions": ["Q99"], "visual_faces": ["V99"]}]})
    missing_probe = qr.missing_quality_metadata({
        "task_id": "T-QV",
        "quality_selection": [{"technique": "BUSINESS_ORACLE", "decision": "REQUIRED"}]})
    ok = (not missing_q and not missing_v and not missing_f
          and bool(unknown_probe) and bool(missing_probe)
          and any("unknown-dimensions" in item for item in unknown_probe)
          and any("dimensions" in item for item in missing_probe))
    results.append({"step": "spec-core:quality-matrix",
                    "status": "PASS" if ok else "FAIL",
                    "detail": f"missing_q={missing_q} missing_v={missing_v} "
                              f"missing_families={missing_f} "
                              f"unknown_probe={unknown_probe[:2]} "
                              f"missing_probe={missing_probe[:2]}"})
    _spec_machine_contract(results)
    _spec_contract_negatives(results)
    _spec_check_status(results)


def _spec_machine_contract(results):
    """M045: the machine contract is a linter, never an executor."""
    import onepack as _op
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "pkg"
        root.mkdir()
        write_compiler_fixture(root)
        for script in ("build_plan.py", "build_onepack.py"):
            code, out = run([str(CHECKS / script), "--root", str(root), "--write"])
            if code:
                results.append({"step": "spec-core:machine-contract", "status": "FAIL",
                                "detail": f"{script} failed: {out[:400]}"})
                return
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(root)])
        try:
            doc = json.loads(out)
        except Exception:
            doc = {}
        ok = (str(doc.get("evidence_level") or "").upper() == "STATIC"
              and str(doc.get("audit_class") or "").upper() == "LINT_ONLY"
              and doc.get("gate_eligible") is False
              and doc.get("can_close_task") is False
              and doc.get("can_close_start") is False
              and doc.get("can_close_release") is False)
        results.append({"step": "spec-core:machine-contract",
                        "status": "PASS" if ok else "FAIL",
                        "detail": f"level={doc.get('evidence_level')} "
                                  f"class={doc.get('audit_class')} "
                                  f"gate={doc.get('gate_eligible')}"})


def _spec_check_status(results):
    """M001: every onepack verify run exposes a per-check PASS/FAIL state."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "pkg"
        root.mkdir()
        write_compiler_fixture(root)
        for script in ("build_plan.py", "build_onepack.py"):
            code, out = run([str(CHECKS / script), "--root", str(root), "--write"])
            if code:
                results.append({"step": "spec-core:check-status", "status": "FAIL",
                                "detail": f"{script} failed: {out[:500]}"})
                return
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(root)])
        try:
            doc = json.loads(out)
        except Exception:
            doc = {}
        rows = [r for r in doc.get("check_results") or [] if isinstance(r, dict)]
        clean_ok = (len(rows) > 10
                    and all(r.get("status") in {"PASS", "FAIL", "WARN", "SKIPPED"}
                            for r in rows)
                    and any(r.get("name") == "discovery_delta"
                            and r.get("status") == "PASS" for r in rows))
        bad_root = Path(td) / "bad"
        shutil.copytree(root, bad_root)
        path = bad_root / "construction/effective-plan.json"
        plan = json.loads(path.read_text(encoding="utf-8"))
        plan["discovery"]["system"]["source"] = plan["discovery"]["product"]["source"]
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(bad_root)])
        try:
            bad_doc = json.loads(out)
        except Exception:
            bad_doc = {}
        bad_rows = [r for r in bad_doc.get("check_results") or [] if isinstance(r, dict)]
        bad_ok = any(r.get("name") == "discovery_delta" and r.get("status") == "FAIL"
                     for r in bad_rows)
        legacy = Path(td) / "legacy"
        shutil.copytree(root, legacy)
        for rel in ("ONEPACK_PLAN.json", "construction/effective-plan.json",
                    "EXECUTION/RUNTIME_CONTRACT.json",
                    "EXECUTION/MODEL_CHECK_CONTRACT.json"):
            (legacy / rel).unlink(missing_ok=True)
        for rel in ("state/STATE.json", "EXECUTION/STATE.json"):
            path = legacy / rel
            if not path.is_file():
                continue
            try:
                state_doc = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(state_doc, dict) and "plan_digest" in state_doc:
                state_doc.pop("plan_digest", None)
                path.write_text(json.dumps(state_doc, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(legacy)])
        try:
            legacy_doc = json.loads(out)
        except Exception:
            legacy_doc = {}
        legacy_rows = [r for r in legacy_doc.get("check_results") or []
                       if isinstance(r, dict)]
        skip_ok = any(r.get("name") == "discovery_delta"
                      and r.get("status") == "SKIPPED" for r in legacy_rows)
    results.append({"step": "spec-core:check-status",
                    "status": "PASS" if clean_ok and bad_ok and skip_ok else "FAIL",
                    "detail": f"checks={len(rows)} clean={clean_ok} bad={bad_ok} "
                              f"skipped={skip_ok} overall={doc.get('result')}"})


def _spec_contract_negatives(results):
    """Negative probes for the checks behind the CORE/FULL claims."""
    import onepack as _op
    with tempfile.TemporaryDirectory() as td:
        base = Path(td) / "pkg"
        base.mkdir()
        if not e2e_build(base):
            results.append({"step": "spec-core:contract-negatives", "status": "FAIL",
                            "detail": "e2e_build failed"})
            return

        def plan_path(root):
            return root / "construction/effective-plan.json"

        def edit_plan(root, fn):
            path = plan_path(root)
            doc = json.loads(path.read_text(encoding="utf-8"))
            fn(doc)
            refresh_effective_digest(doc)
            path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")

        def verify_copy(label, mutate, expected_code):
            root = Path(td) / label
            shutil.copytree(base, root)
            mutate(root)
            code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(root)])
            try:
                doc = json.loads(out)
            except Exception:
                doc = {}
            findings = [f for f in (doc.get("findings") or []) if isinstance(f, dict)]
            codes = {str(f.get("code")) for f in findings}
            hits = [f for f in findings if str(f.get("code")) == expected_code]
            return code, hits, codes, out

        def m_discovery(root):
            edit_plan(root, lambda d: d["discovery"]["system"].__setitem__(
                "source", d["discovery"]["product"]["source"]))

        def m_discovery_fake(root):
            def change(d):
                d["discovery"]["product"]["source"] = "fake/product.md"
                d["discovery"]["system"]["source"] = "fake/system.md"
            edit_plan(root, change)

        def m_discovery_merged(root):
            edit_plan(root, lambda d: d["discovery"].__setitem__("merged", [{}]))

        def m_binding(root):
            path = root / "EXECUTION/COVERAGE_BINDINGS.json"
            doc = json.loads(path.read_text(encoding="utf-8"))
            doc["bindings"] = (doc.get("bindings") or [])[:-1]
            path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        def m_start(root):
            def change(d):
                d["starts"][0].pop("stop_boundary", None)
                d["tasks"][0]["start_id"] = "S9"
            edit_plan(root, change)

        def m_task(root):
            edit_plan(root, lambda d: d["tasks"][0].pop("observable_outcome", None))

        def m_task_more(root):
            edit_plan(root, lambda d: d["tasks"][0].pop("formal_test_plan", None))

        def m_membership(root):
            def change(d):
                starts = d.get("starts") or []
                if len(starts) > 1 and starts[0].get("task_ids"):
                    starts[1].setdefault("task_ids", []).append(starts[0]["task_ids"][0])
            edit_plan(root, change)

        def m_quality(root):
            def change(d):
                q = (d["tasks"][0].get("quality_selection") or [{}])[0]
                q["dimensions"] = ["Q99"]
                q["visual_faces"] = ["V99"]
            edit_plan(root, change)

        def m_handoff(root):
            for rel in ("HANDOFF.json", "EXECUTION/HANDOFF.json"):
                path = root / rel
                doc = json.loads(path.read_text(encoding="utf-8"))
                for key in ("next_legal_action", "resume_point", "completed_task_commits",
                            "completed_task_runs", "reviewer_runs", "external_side_effects",
                            "stale_checks"):
                    doc.pop(key, None)
                path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")

        checks = [
            ("discovery", m_discovery, "DISCOVERY_NOT_INDEPENDENT"),
            ("discovery-fake", m_discovery_fake, "DISCOVERY_SOURCE_UNRESOLVED"),
            ("discovery-merged", m_discovery_merged, "DISCOVERY_MERGED_ROW_INVALID"),
            ("coverage", m_binding, "COVERAGE_BINDING_MISSING"),
            ("start-grouping", m_start, "START_INPUT_CORE_MISSING"),
            ("start-membership", m_membership, "START_TASK_DUPLICATE_MEMBERSHIP"),
            ("task-input", m_task, "TASK_INPUT_CORE_MISSING"),
            ("task-input-fields", m_task_more, "TASK_INPUT_INCOMPLETE"),
            ("quality-metadata", m_quality, "TASK_QUALITY_METADATA_MISSING"),
            ("handoff-fields", m_handoff, "HANDOFF_FIELD_MISSING"),
        ]
        base_code, base_out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(base)])
        try:
            base_doc = json.loads(base_out)
        except Exception:
            base_doc = {}
        base_codes = {str(f.get("code")) for f in (base_doc.get("findings") or [])
                      if isinstance(f, dict)}
        misses = []
        for label, mutate, expected in checks:
            if expected in base_codes:
                misses.append(f"{label}:{expected} already fires on the unmutated base")
                continue
            code, hits, codes, out = verify_copy(label, mutate, expected)
            if not hits:
                misses.append(f"{label}:{expected} not in {sorted(codes)[:8]}")
            elif not any(str(hit.get("severity")).upper() in {"P0", "P1"} for hit in hits):
                misses.append(f"{label}:{expected} is not P0/P1 "
                              f"({[hit.get('severity') for hit in hits]})")

        # M005: a TECH_DESIGN MUST dropped from all coverage views must fire.
        td_root = Path(td) / "td-closure"
        td_root.mkdir()
        write(td_root / "ONEPACK_PLAN.json", "{}")
        write(td_root / "EXECUTION/TECH_DESIGN_INDEX.json", json.dumps({"statements": [
            {"statement_id": "REQ-TD-1", "class": "MUST"}]}))
        write(td_root / "EXECUTION/COVERAGE.json", json.dumps({"requirements": []}))
        write(td_root / "EXECUTION/COVERAGE_BINDINGS.json", json.dumps(
            {"plan_digest": "", "bindings": []}))
        write(td_root / "EXECUTION/ACCEPTANCE.json", json.dumps({"gates": []}))
        write(td_root / "construction/effective-plan.json", json.dumps({
            "source_mode": "TECH_DESIGN_ONLY", "plan_digest": "",
            "per_must_gates": False, "coverage": []}))
        board = _op.OnePack(td_root)
        board.generated = True
        board.check_coverage_bindings([])
        if not any(f.get("code") == "COVERAGE_STATEMENT_OMITTED" for f in board.findings):
            misses.append("td-closure:COVERAGE_STATEMENT_OMITTED not in "
                          f"{sorted({f.get('code') for f in board.findings})[:8]}")
        results.append({"step": "spec-core:contract-negatives",
                        "status": "PASS" if not misses else "FAIL",
                        "detail": "; ".join(misses)[:900] or
                                  "discovery/coverage/start/task/quality/handoff negatives hold"})


def _skill_tree_sha256() -> str:
    """Stable digest of the source tree (excludes the generated artifact)."""
    rows = []
    for path in sorted(SKILL.rglob("*")):
        if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
            continue
        if path.suffix == ".pyc" or path.name == "SKILL_VERIFY.json":
            continue
        rel = path.relative_to(SKILL).as_posix()
        if rel.startswith(("dist/", "docs/", "AUDIT_v", "TEAM_AUDIT_v")):
            continue
        rows.append(f"{rel}:{hashlib.sha256(path.read_bytes()).hexdigest()}")
    return "sha256:" + hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()


def doc_graph_probes(results):
    """The package must be a resolvable document graph, not a pile of files."""
    import package_docs
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "pkg"
        root.mkdir()
        write_compiler_fixture(root)
        for script in ("build_plan.py", "build_onepack.py"):
            code, out = run([str(CHECKS / script), "--root", str(root), "--write"])
            if code:
                results.append({"step": "doc-graph:coherence", "status": "FAIL",
                                "detail": f"{script} failed: {out[:500]}"})
                return
        findings = package_docs.check_document_graph(root)
        p1 = [f for f in findings if f[0] == "P1"]
        index = load_source_index(root, "PRD")
        statements = [str(s.get("statement_id")) for s in index.get("statements") or []]
        prd_md = (root / "CURRENT_SPEC/PRD_INDEX.md").read_text(encoding="utf-8")
        pkg_md = (root / "PACKAGE_INDEX.md").read_text(encoding="utf-8")
        graph = json.loads((root / "DOCUMENT_GRAPH.json").read_text(encoding="utf-8"))
        task_md = (root / "construction/tasks/T00.md").read_text(encoding="utf-8")
        start_md = (root / "construction/starts/START_00.md").read_text(encoding="utf-8")
        ext = Path(td) / "external-prd.md"
        ext.write_text("# External\n\n必须保留外部 PRD 的可追溯快照。\n", encoding="utf-8")
        ext_root = Path(td) / "external-root"
        ext_root.mkdir()
        snap_code, snap_out = run([str(CHECKS / "build_prd_index.py"), "--root", str(ext_root),
                                   "--prd", str(ext), "--allow-outside-root", "--write"])
        snapshot_ok = False
        if snap_code == 0:
            snap_index = json.loads((ext_root / "EXECUTION/PRD_INDEX.json")
                                    .read_text(encoding="utf-8"))
            snap_path = str((snap_index.get("prd") or {}).get("path") or "")
            snapshot_ok = (snap_path.startswith("CURRENT_SPEC/source/")
                           and (ext_root / snap_path).is_file()
                           and snap_index.get("prd", {}).get("source_snapshot") is True)
        positive = (not p1
                    and snapshot_ok
                    and all(sid in prd_md for sid in statements)
                    and "PRD_INDEX.md" in pkg_md
                    and "START_00.md" in pkg_md and "T00.md" in pkg_md
                    and graph.get("counts", {}).get("statements") == len(statements)
                    and graph.get("counts", {}).get("edges", 0) > 0
                    and "Source clauses" in task_md
                    and "../tasks/T00.md" in start_md)
        neg_source = Path(td) / "neg-source"
        shutil.copytree(root, neg_source)
        (neg_source / "docs/prd/PRD.md").unlink()
        source_codes = {f[1] for f in package_docs.check_document_graph(neg_source)}
        neg_graph = Path(td) / "neg-graph"
        shutil.copytree(root, neg_graph)
        (neg_graph / "DOCUMENT_GRAPH.json").unlink()
        graph_codes = {f[1] for f in package_docs.check_document_graph(neg_graph)}
        neg_pointer = Path(td) / "neg-pointer"
        shutil.copytree(root, neg_pointer)
        with (neg_pointer / "AGENTS.md").open("a", encoding="utf-8") as fh:
            fh.write("\n`missing/doc.md`\n")
        pointer_codes = {f[1] for f in package_docs.check_document_graph(neg_pointer)}
        ok = (positive and "DOC_SOURCE_UNRESOLVED" in source_codes
              and "DOC_GRAPH_MISSING" in graph_codes
              and "DOC_ENTRY_POINTER_BROKEN" in pointer_codes)
        results.append({"step": "doc-graph:coherence",
                        "status": "PASS" if ok else "FAIL",
                        "detail": f"positive={positive} snapshot={snapshot_ok} p1={p1[:3]} "
                                  f"source={sorted(source_codes)[:4]} "
                                  f"graph={sorted(graph_codes)[:4]} "
                                  f"pointer={sorted(pointer_codes)[:4]}"})


def derivation_probes(results):
    """The PRD derivation is a reviewed behavior contract, not a text copy."""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td) / "pkg"
        base.mkdir()
        write_compiler_fixture(base)
        for script in ("build_plan.py", "build_onepack.py"):
            code, out = run([str(CHECKS / script), "--root", str(base), "--write"])
            if code:
                results.append({"step": "derivation:coherence", "status": "FAIL",
                                "detail": f"{script} failed: {out[:500]}"})
                return
        der_path = base / "construction/PRD_DERIVATION.json"
        der = json.loads(der_path.read_text(encoding="utf-8"))
        graph = json.loads((base / "DOCUMENT_GRAPH.json").read_text(encoding="utf-8"))
        positive = (der.get("status") == "REVIEWED"
                    and bool(der.get("obligations"))
                    and (base / "CURRENT_SPEC/PRD_DERIVATION.md").is_file()
                    and any(n.get("kind") == "prd_derivation" for n in graph.get("nodes") or []))

        # A reviewed obligation may split one sentence across Tasks. The Task
        # ledger must then cite that sentence, not just the extraction's
        # original one-task assignment.
        split = Path(td) / "split-task"
        write_compiler_fixture(split)
        tx_path = split / "MODEL/transactions.json"
        tx_doc = json.loads(tx_path.read_text(encoding="utf-8"))
        notify = json.loads(json.dumps(tx_doc["transactions"][0]))
        notify.update({"transaction_id": "notify", "title": "Notify customer",
                       "responsibility": "Send the receipt after capture",
                       "readback": "notification.get", "events": ["order.notified"]})
        tx_doc["transactions"].append(notify)
        write(tx_path, json.dumps(tx_doc, ensure_ascii=False, indent=2) + "\n")
        app_path = split / "MODEL/APPLICABILITY.json"
        app_doc = json.loads(app_path.read_text(encoding="utf-8"))
        app_doc["review"]["content_digest"] = _model_index.review_digest(split)
        write(app_path, json.dumps(app_doc, ensure_ascii=False, indent=2) + "\n")
        run([str(CHECKS / "model_index.py"), "--root", str(split), "--write"])
        mapping_path = split / "construction/PLAN_MAPPING.json"
        mp = json.loads(mapping_path.read_text(encoding="utf-8"))
        mp["starts"][0]["task_ids"].append("T01")
        t01 = dict(mp["tasks"][0])
        t01.update({"task_id": "T01", "transaction_id": "notify",
                    "write_paths": ["src/orders/split/"],
                    "test_paths": ["tests/orders-split.spec.ts"],
                    "acceptance_ids": ["A-T01-1"], "depends_on": ["T00"],
                    "provider_ids": [], "page_ids": [], "journey_ids": []})
        mp["tasks"].append(t01)
        mp["acceptance"].append({"acceptance_id": "A-T01-1", "case_id": "A-T01-1",
                                 "task_id": "T01", "layer": "TASK_FOCUSED",
                                 "command": "pnpm test split",
                                 "oracle": "split obligation holds",
                                 "required_artifacts": ["junit"]})
        write(mapping_path, json.dumps(mp, ensure_ascii=False, indent=2) + "\n")
        sder_path = split / "construction/PRD_DERIVATION.json"
        sder = json.loads(sder_path.read_text(encoding="utf-8"))
        first_sid = str(sder["obligations"][0]["source_statement_ids"][0])
        sder["obligations"][0]["task_ids"] = ["T00", "T01"]
        sder["obligations"][0]["acceptance_ids"].append("A-T01-1")
        write(sder_path, json.dumps(sder, ensure_ascii=False, indent=2) + "\n")
        scode, sout = run([str(CHECKS / "build_plan.py"), "--root", str(split), "--write"])
        split_plan = {}
        try:
            split_plan = json.loads((split / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        except Exception:
            split_plan = {}
        split_t01 = next((t for t in split_plan.get("tasks") or []
                          if str(t.get("task_id")) == "T01"), {})
        split_cov = next((c for c in split_plan.get("coverage") or []
                          if str(c.get("source_id")) == first_sid), {})
        split_ok = (scode == 0
                    and first_sid in (split_t01.get("source_requirements") or [])
                    and "T01" in (split_cov.get("derivation_task_ids") or []))

        def mutate(label, change):
            root = Path(td) / label
            shutil.copytree(base, root)
            doc = json.loads((root / "construction/PRD_DERIVATION.json").read_text(encoding="utf-8"))
            change(doc)
            (root / "construction/PRD_DERIVATION.json").write_text(
                json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            code, out = run([str(CHECKS / "build_plan.py"), "--root", str(root), "--write"])
            return code, out

        c1, o1 = mutate("neg-coverage", lambda d: d["obligations"].pop(0))
        c2, o2 = mutate("neg-status", lambda d: d.__setitem__("status", "DRAFT"))
        c3, o3 = mutate("neg-readback", lambda d: d["obligations"][0].__setitem__("readback", ""))
        def add_blocking(d):
            d.setdefault("questions", []).append({
                "id": "Q-BLOCK", "question": "is this rule mandatory?",
                "blocking": True, "owner": "planner", "status": "OPEN"})
        c4, o4 = mutate("neg-question", add_blocking)
        c5, o5 = mutate("neg-digest", lambda d: d.pop("prd_index_sha256", None))
        negatives = (c1 != 0 and "PRD_DERIVATION_COVERAGE" in o1
                     and c2 != 0 and "PRD_DERIVATION_UNREVIEWED" in o2
                     and c3 != 0 and "missing readback" in o3
                     and c4 != 0 and "PRD_DERIVATION_BLOCKING_QUESTION" in o4
                     and c5 != 0 and "PRD_DERIVATION_NO_DIGEST" in o5)

        narrative = Path(td) / "narrative"
        narrative.mkdir()
        write(narrative / "docs/prd/PRD.md",
              "# 订单\n\n顾客可以浏览商品并下单。下单时如果库存不足要提示，不能生成订单。\n\n"
              "支付成功后订单变为已支付并通知顾客；支付失败可以重试，重试不能重复扣款。\n")
        run([str(CHECKS / "build_prd_index.py"), "--root", str(narrative),
             "--prd", "docs/prd/PRD.md", "--write"])
        code, out = run([str(CHECKS / "derivation.py"), "--root", str(narrative),
                         "--draft", "--write"])
        draft = {}
        try:
            draft = json.loads((narrative / "construction/PRD_DERIVATION.json")
                               .read_text(encoding="utf-8"))
        except Exception:
            draft = {}
        draft_ok = (code == 0 and draft.get("status") == "DRAFT"
                    and bool(draft.get("obligations")) and bool(draft.get("questions")))
        results.append({"step": "derivation:coherence",
                        "status": "PASS" if positive and split_ok and negatives and draft_ok else "FAIL",
                        "detail": f"positive={positive} split={split_ok} negatives={negatives} "
                                  f"draft={draft_ok} c1={c1} c2={c2} c3={c3} c4={c4} c5={c5} "
                                  f"split_build={scode} {sout[:120]}"})


def tdd_behavior_probes(results):
    """Each reviewed DER behavior gets its own TDD cycle, node and gate."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "pkg"
        root.mkdir()
        write_compiler_fixture(root)
        for script in ("build_plan.py", "build_onepack.py"):
            code, out = run([str(CHECKS / script), "--root", str(root), "--write"])
            if code:
                results.append({"step": "tdd:behaviors", "status": "FAIL",
                                "detail": f"{script} failed: {out[:500]}"})
                return
        tasks_doc = json.loads((root / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        task = next((t for t in tasks_doc.get("tasks") or []
                     if str(t.get("task_id")) == "T00"), {})
        behaviors = [b for b in (task.get("behaviors") or []) if isinstance(b, dict)]
        matrix = [c for c in (task.get("test_matrix") or []) if isinstance(c, dict)]
        capsule = (root / "construction/tasks/T00.md").read_text(encoding="utf-8")
        positive = (len(behaviors) == 2
                    and all(str(b.get("derivation_id") or "").startswith("DER-")
                            and b.get("behavior_id") and b.get("covers")
                            and b.get("behavior") for b in behaviors)
                    and all(any(str(c.get("case_id")) in (b.get("covers") or [])
                                and b.get("behavior_id") in (c.get("behavior_ids") or [])
                                for c in matrix)
                            for b in behaviors)
                    and "## Behaviors (one TDD cycle each)" in capsule)

        import execution_gate as _eg
        one = {"behaviors": [{"behavior_id": "BEH-1", "covers": ["A-T1"],
                              "test": {"node": "tests/t.py::test_a"},
                              "min_assertions": 2}]}
        assigned, one_errors = _eg.assign_tdd_behaviors(
            one, [{"case_id": "A-T1", "test_node": "tests/t.py::test_a",
                   "assertion_count": 2}])
        single_ok = not one_errors and "BEH-1" in assigned
        two = {"behaviors": [
            {"behavior_id": "BEH-A", "covers": ["A-T1"],
             "test": {"node": "tests/t.py::test_a"}, "min_assertions": 1},
            {"behavior_id": "BEH-B", "covers": ["A-T1"],
             "test": {"node": "tests/t.py::test_a"}, "min_assertions": 1}]}
        _, two_errors = _eg.assign_tdd_behaviors(two, [
            {"behavior_id": "BEH-A", "case_id": "A-T1",
             "test_node": "tests/t.py::test_a", "assertion_count": 1},
            {"behavior_id": "BEH-B", "case_id": "A-T1",
             "test_node": "tests/t.py::test_a", "assertion_count": 1}])
        two_ok = (any("TDD_BEHAVIOR_SHARED_GATE" in e for e in two_errors)
                  and any("TDD_BEHAVIOR_NODE_SHARED" in e for e in two_errors))
        _, missing_errors = _eg.assign_tdd_behaviors(two, [
            {"case_id": "A-T1", "test_node": "tests/t.py::test_a",
             "assertion_count": 1}])
        missing_ok = (any("TDD_BEHAVIOR_AMBIGUOUS" in e for e in missing_errors)
                      and any("TDD_BEHAVIOR_RECORD_MISSING" in e for e in missing_errors))

        import onepack as _onepack
        broken = json.loads(json.dumps(task))
        if len(broken.get("behaviors") or []) >= 2:
            broken["behaviors"][1]["covers"] = list(broken["behaviors"][0]["covers"])
        op = _onepack.OnePack(root)
        op.generated = True
        op.check_tdd_behaviors([broken])
        codes = {str(f.get("code")) for f in op.findings}
        plan_ok = "TDD_BEHAVIOR_SHARED_GATE" in codes
        results.append({"step": "tdd:behaviors",
                        "status": "PASS" if positive and single_ok and two_ok
                                  and missing_ok and plan_ok else "FAIL",
                        "detail": f"positive={positive} behaviors={len(behaviors)} "
                                  f"matrix={len(matrix)} single={single_ok} "
                                  f"shared={two_ok} missing={missing_ok} plan={plan_ok} "
                                  f"codes={sorted(codes)[:6]}"})


BROWSER_STEPS = {"compiler:e2e-two-starts", "v5266:a11y-contract", "a11y:real-engine-scan"}


def step0_probes(results):
    """A symlinked package root is legal; a stale bytecode cache is not evidence."""
    import host_evidence as _he
    import path_safety as _ps

    def outcome(root, target):
        try:
            _ps.contained_target(root, target)
            return "ALLOWED"
        except Exception as exc:  # noqa: BLE001 - the detail is the evidence
            return f"{type(exc).__name__}: {exc}"

    with tempfile.TemporaryDirectory() as td:
        base = Path(td).resolve()
        real, link, outside = base / "real", base / "link", base / "outside"
        write(real / "sub/keep.txt", "keep\n")
        outside.mkdir()
        link.symlink_to(real, target_is_directory=True)
        (real / "escape").symlink_to(outside, target_is_directory=True)
        (real / "inner").symlink_to(real / "sub", target_is_directory=True)
        (real / "loop").symlink_to(real, target_is_directory=True)
        (real / "file-link").symlink_to(outside / "f.txt")
        allowed = {
            "link-root-link-target": outcome(link, link / "sub/new.txt"),
            "link-root-real-target": outcome(link, real / "sub/new.txt"),
            "real-root-link-target": outcome(real, link / "sub/new.txt"),
            "link-root-relative": outcome(link, Path("sub/new.txt")),
            "link-root-missing-parent": outcome(link, link / "a/b/new.txt"),
        }
        refused = {}
        for name, root in (("link", link), ("real", real)):
            for label, target, code in (
                    ("symlink-dir-outside", root / "escape/x.txt", "PATH_ESCAPE"),
                    ("symlink-dir-inside", root / "inner/x.txt", "PATH_SYMLINK"),
                    ("symlink-dir-to-root", root / "loop/x.txt", "PATH_SYMLINK"),
                    ("symlink-file", root / "file-link", "PATH_SYMLINK"),
                    ("dotdot", root / "../outside/x.txt", "PATH_ESCAPE"),
                    ("dotdot-relative", Path("../outside/x.txt"), "PATH_ESCAPE"),
                    ("absolute-outside", outside / "x.txt", "PATH_ESCAPE")):
                got = outcome(root, target)
                if f"ValueError: {code}: " not in got:
                    refused[f"{name}:{label}"] = got
        _ps.write_text(link, link / "sub/new.txt", "written\n") \
            if allowed["link-root-link-target"] == "ALLOWED" else None
        wrote = (real / "sub/new.txt").is_file()
        ok = set(allowed.values()) == {"ALLOWED"} and not refused and wrote
        results.append({"step": "step0:symlinked-package-root",
                        "status": "PASS" if ok else "FAIL",
                        "detail": f"allowed={allowed} not_refused={refused} wrote={wrote}"})

    # CPython trusts a .pyc when the source's whole-second mtime and size match.
    # os.utime pins both, so the collision is certain instead of a timing race.
    with tempfile.TemporaryDirectory() as td:
        root = Path(td).resolve()
        stamp = 1_700_000_000
        write(root / "test_impl.py", "from impl import f\n\n\ndef test_f():\n    assert f() == 1\n")

        def source(value):
            write(root / "impl.py", f"def f():\n    return {value}\n")
            os.utime(root / "impl.py", (stamp, stamp))

        def captured():
            row = _he.capture(root, "T", "C", "python3 -m pytest -q test_impl.py")
            return row["exit_code"], row["stdout_tail"][-300:]

        source(0)
        red = captured()
        source(1)
        green = captured()
        # A cache left by a run outside the runner must not be served either.
        source(0)
        subprocess.run("python3 -c 'import impl'", shell=True, cwd=root, capture_output=True)
        source(1)
        foreign = captured()
        source(0)
        broken = captured()
        # `python3 -I` ignores every PYTHON* variable, so it needs its own proof.
        write(root / "isolated.py", "import sys\nsys.path.insert(0, '.')\n"
                                    "from impl import f\nassert f() == 1\n")
        isolated = []
        for value in (0, 1):
            source(value)
            isolated.append(_he.capture(root, "T", "C", "python3 -I isolated.py")["exit_code"])
        # A project may have committed a cache that this run does not rebuild;
        # losing it would make the worktree dirty and the evidence unusable.
        committed = root / "__pycache__/other.cpython-311.pyc"
        committed.parent.mkdir(exist_ok=True)
        committed.write_bytes(b"committed cache")
        captured()
        kept = committed.is_file() and committed.read_bytes() == b"committed cache"
        ok = (red[0] == 1 and green[0] == 0 and foreign[0] == 0 and broken[0] == 1
              and isolated == [1, 0] and kept)
        results.append({"step": "step0:stale-bytecode-not-evidence",
                        "status": "PASS" if ok else "FAIL",
                        "detail": f"red={red} green={green} foreign_cache={foreign} "
                                  f"broken_again={broken} isolated={isolated} cache_kept={kept}"})


def main():
    results = []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "pkg"
        root.mkdir()
        make_package(root)

        # schema self-checks
        for name in ["review", "recheck", "fix-map", "domain-gate", "ownership", "acceptance"]:
            p = SCHEMAS / f"{name}.schema.json"
            if Draft202012Validator:
                try:
                    Draft202012Validator.check_schema(json.loads(p.read_text(encoding="utf-8")))
                    results.append({"step": f"schema:{name}", "status": "PASS",
                                    "detail": f"schema={name}.schema.json"})
                except Exception as exc:  # noqa: BLE001
                    results.append({"step": f"schema:{name}", "status": "FAIL", "detail": str(exc)})
            else:
                results.append({"step": f"schema:{name}", "status": "FAIL", "detail": "jsonschema unavailable"})

        # spec coverage ledger (field/status/owner/due; strict is the v2.5 gate)
        code, out = run([str(CHECKS / "verify_spec_coverage.py"), "--skill-root", str(SKILL), "--strict"])
        results.append({"step": "spec-coverage", "status": "PASS" if code == 0 else "FAIL",
                        "detail": out.strip()[:500]})
        code, out = run([str(CHECKS / "skill_lint.py"), "--skill-root", str(SKILL), "--skip-verify-artifact"])
        results.append({"step": "skill-lint", "status": "PASS" if code == 0 else "FAIL",
                        "detail": out.strip()[:500]})
        bad_skill = Path(td) / "bad-skill"
        write(bad_skill / "SKILL.md",
              "---\nname: bad-skill\ndescription: Use when testing a broken reference.\n---\n\n# Bad\n\nSee `references/missing.md`.\n")
        write(bad_skill / "references/spec.md", "spec\n")
        import hashlib as _hashlib
        write(bad_skill / "SKILL_VERSION.json", json.dumps({
            "skill_version": "0.0.1", "spec_path": "references/spec.md",
            "spec_sha256": _hashlib.sha256(b"spec\n").hexdigest(), "spec_lines": 1,
        }) + "\n")
        write(bad_skill / "CHANGELOG.md", "# changelog\n\n## 0.0.1\n")
        code, out = run([str(CHECKS / "skill_lint.py"), "--skill-root", str(bad_skill)])
        results.append({"step": "skill-lint-negative", "status": "PASS" if code != 0 else "FAIL",
                        "detail": out.strip()[:300]})

        # self-tests
        for script in ["audit_domains.py", "lint_domains.py", "package_hardening.py", "model_check.py",
                       "model_index.py", "build_prd_index.py", "build_plan.py", "build_code_index.py",
                       "build_domains.py", "host_evidence.py", "change_control.py",
                       "mode_route.py", "trace_crosswalk.py", "execution_contract.py",
                       "fact_check.py", "native_inventory.py", "impact_contract.py"]:
            code, out = run([str(CHECKS / script), "--self-test"])
            results.append({"step": f"self-test:{script}", "status": "PASS" if code == 0 else "FAIL",
                            "detail": out.strip().splitlines()[-1] if out.strip() else ""})

        pi = Path(td) / "prd-index"
        write(pi / "docs/prd/PRD.md",
              "# Demo\n\nIntro only.\n\n## Scope\n\n- The system must keep one owner per order.\n"
              "- Users should see a receipt.\n- Users may export CSV.\n\n"
              "## Non-goals\n\n- 非目标：不做直播。\n\n## Open\n\n- 待定：结算周期。\n")
        code, out = run([str(CHECKS / "build_prd_index.py"), "--root", str(pi), "--prd", "docs/prd/PRD.md", "--write"])
        idx_path = pi / "EXECUTION/PRD_INDEX.json"
        idx = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.is_file() else {}
        must = next((x for x in idx.get("statements") or [] if x.get("class") == "MUST"), {})
        check_code, check_out = run([str(CHECKS / "build_prd_index.py"), "--root", str(pi),
                                     "--prd", "docs/prd/PRD.md", "--check"])
        write(pi / "assign.json", json.dumps({"statements": {
            must.get("statement_id"): {"task_id": "T00", "case_ids": ["A-T00-1"]}}}, ensure_ascii=False) + chr(10))
        asg_code, _ = run([str(CHECKS / "build_prd_index.py"), "--root", str(pi),
                           "--prd", "docs/prd/PRD.md", "--assignments", "assign.json", "--write"])
        asg = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.is_file() else {}
        cov = asg.get("coverage") or {}
        miss_code, miss_out = run([str(CHECKS / "build_prd_index.py"), "--root", str(pi),
                                   "--prd", "docs/prd/PRD.md", "--assignments", "missing.json", "--check"])
        conflict_code, _ = run([str(CHECKS / "build_prd_index.py"), "--root", str(pi),
                                "--prd", "docs/prd/PRD.md", "--check", "--write"])
        ok = (code == 0 and idx.get("coverage", {}).get("must_total") == 1
              and idx.get("coverage", {}).get("must_assigned") == 0
              and check_code == 0 and "ALIGNED" in check_out
              and asg_code == 0 and cov.get("must_assigned") == 1 and cov.get("must_with_case") == 1
              and len(idx.get("sections") or []) == 4
              and miss_code != 0 and "PRD_INDEX_INPUT_INVALID" in miss_out
              and conflict_code != 0)
        results.append({"step": "prd-index:write-check-assign",
                        "status": "PASS" if ok else "FAIL",
                        "detail": (out[:250] + " | " + check_out[:120])})
        block_rows = idx.get("blocks") or []
        st_ids = {str(s.get("statement_id")) for s in idx.get("statements") or []}
        st_block_ids = set()
        for b in block_rows:
            if b.get("disposition") != "STATEMENT":
                continue
            for sid in (b.get("statement_ids")
                        or ([b.get("statement_id")] if b.get("statement_id") else [])):
                st_block_ids.add(str(sid))
        block_ok = (bool(block_rows)
                    and all(b.get("disposition") in {"STATEMENT", "EXCLUDED"} for b in block_rows)
                    and all(b.get("exclude_reason") for b in block_rows
                            if b.get("disposition") == "EXCLUDED")
                    and st_ids == st_block_ids
                    and idx.get("coverage", {}).get("blocks_total") == len(block_rows))
        results.append({"step": "prd-ledger:blocks",
                        "status": "PASS" if block_ok else "FAIL",
                        "detail": f"blocks={len(block_rows)} statements={len(st_ids)} "
                                  f"excluded={sum(1 for b in block_rows if b.get('disposition') == 'EXCLUDED')}"})

        # Metadata + prose in one paragraph must stay reviewable; table header/
        # separator/code blocks must be explicit dispositions, never dropped.
        ptable = Path(td) / "prd-table"
        write(ptable / "docs/prd/PRD.md",
              "# T\n\n作者：业务组\n系统记录支付流水。\n\n"
              "| 必须 | 说明 |\n|---|---|\n| R1 | 系统必须记录流水。 |\n\n"
              "```\n必须保留退款记录。\n```\n\n参见附录A。\n")
        tcode, _ = run([str(CHECKS / "build_prd_index.py"), "--root", str(ptable),
                        "--prd", "docs/prd/PRD.md", "--write"])
        tpath = ptable / "EXECUTION/PRD_INDEX.json"
        tidx = json.loads(tpath.read_text(encoding="utf-8")) if tpath.is_file() else {}
        tb = tidx.get("blocks") or []
        meta_block = next((b for b in tb if "作者" in b.get("text", "")), {})
        header = next((b for b in tb if b.get("exclude_reason") == "TABLE_HEADER"), {})
        sep = next((b for b in tb if b.get("exclude_reason") == "TABLE_SEPARATOR"), {})
        code_block = next((b for b in tb if b.get("exclude_reason") == "CODE_BLOCK"), {})
        prose_kept = (meta_block.get("disposition") == "STATEMENT"
                      and meta_block.get("class") == "UNCLASSIFIED")
        table_ok = bool(header) and bool(sep) and bool(code_block)
        data_rows = [b for b in tb if b.get("disposition") == "STATEMENT"
                     and "系统必须记录流水" in b.get("text", "")]
        results.append({"step": "prd-ledger:table-prefix-code",
                        "status": "PASS" if tcode == 0 and prose_kept and table_ok and data_rows else "FAIL",
                        "detail": f"meta={meta_block.get('disposition')}/{meta_block.get('class')} "
                                  f"header={header.get('exclude_reason')} sep={sep.get('exclude_reason')} "
                                  f"code={code_block.get('exclude_reason')} data={len(data_rows)}"})

        # Exclusions-only file; normative exclusion needs owner+decision.
        must_block = next((b for b in block_rows if b.get("class") == "MUST"), {})
        excl = pi / "excl.json"
        write(excl, json.dumps({"exclusions": {must_block.get("block_id"): "not a requirement"}}) + chr(10))
        ec, _ = run([str(CHECKS / "build_prd_index.py"), "--root", str(pi),
                     "--prd", "docs/prd/PRD.md", "--assignments", "excl.json", "--check"])
        write(excl, json.dumps({"exclusions": {must_block.get("block_id"): {
            "reason": "moved to a separate policy", "owner": "product", "decision": "DEFERRED"}}}) + chr(10))
        ec2, _ = run([str(CHECKS / "build_prd_index.py"), "--root", str(pi),
                      "--prd", "docs/prd/PRD.md", "--assignments", "excl.json", "--write"])
        eidx = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.is_file() else {}
        eblock = next((b for b in eidx.get("blocks") or []
                       if b.get("block_id") == must_block.get("block_id")), {})
        results.append({"step": "prd-ledger:exclusions",
                        "status": "PASS" if ec != 0 and ec2 == 0
                                  and eblock.get("disposition") == "EXCLUDED"
                                  and eblock.get("was_normative") is True
                                  and eblock.get("original_class") == "MUST" else "FAIL",
                        "detail": f"no-owner rc={ec} owner rc={ec2} block={eblock.get('disposition')}"})

        # Source drift and an empty/pruned ledger must fail the package gate.
        import onepack as _onepack
        src_root = Path(td) / "prd-source-drift"
        write(src_root / "docs/prd/PRD.md", "# S\n\n系统必须记录流水。\n")
        write(src_root / "construction/effective-plan.json", json.dumps({"legacy": True}) + chr(10))
        scode, _ = run([str(CHECKS / "build_prd_index.py"), "--root", str(src_root),
                        "--prd", "docs/prd/PRD.md", "--write"])
        sop = _onepack.OnePack(src_root)
        sop.generated = True
        sop.findings = []
        sop.check_prd_index([], [])
        _base_findings = list(sop.findings)
        write(src_root / "docs/prd/PRD.md", "# S\n\n系统必须记录流水，且必须保留回执。\n")
        sop.findings = []
        sop.check_prd_index([], [])
        drift_codes = {f.get("code") for f in sop.findings}
        sidx = json.loads((src_root / "EXECUTION/PRD_INDEX.json").read_text(encoding="utf-8"))
        sidx["statements"] = []
        sidx["blocks"] = []
        write(src_root / "EXECUTION/PRD_INDEX.json", json.dumps(sidx, ensure_ascii=False, indent=2) + chr(10))
        sop.findings = []
        sop.check_prd_index([], [])
        empty_codes = {f.get("code") for f in sop.findings}
        results.append({"step": "prd-ledger:source-empty-negative",
                        "status": "PASS" if scode == 0 and "PRD_SOURCE_DRIFT" in drift_codes
                                  and "PRD_INDEX_NO_STATEMENTS" in empty_codes
                                  and "PRD_BLOCK_LEDGER_MISSING" in empty_codes else "FAIL",
                        "detail": f"drift={sorted(drift_codes)[:4]} empty={sorted(empty_codes)[:4]}"})

        # Same-line metadata/reference prefixes must not swallow prose;
        # horizontal rules and indented ATX headings are structure, not
        # requirements; the chunk ledger carries section ids and digests.
        pstruct = Path(td) / "prd-structure"
        write(pstruct / "docs/prd/PRD.md",
              "# D\n\n作者：业务组，系统记录支付流水。\n\n"
              "参见：附录 A，订单取消时释放库存。\n\n"
              "作者：业务组\n\n参见附录A。\n\n"
              "=====\n\n***\n\n  ## Scope\n\n系统必须记录流水。\n")
        stc, _ = run([str(CHECKS / "build_prd_index.py"), "--root", str(pstruct),
                      "--prd", "docs/prd/PRD.md", "--write"])
        stidx = json.loads((pstruct / "EXECUTION/PRD_INDEX.json").read_text(encoding="utf-8")) \
            if (pstruct / "EXECUTION/PRD_INDEX.json").is_file() else {}
        st_text = {s.get("text"): str(s.get("class")) for s in stidx.get("statements") or []}
        st_blocks = {(b.get("text"), b.get("exclude_reason")) for b in stidx.get("blocks") or []}
        st_ranges = stidx.get("processed_ranges") or []
        st_ranges_ok = bool(st_ranges) and st_ranges[0].get("start_line") == 1
        for cur, nxt in zip(st_ranges, st_ranges[1:]):
            st_ranges_ok = st_ranges_ok and cur.get("end_line", 0) + 1 == nxt.get("start_line")
        st_ranges_ok = st_ranges_ok and all(r.get("section_ids") and r.get("digest") for r in st_ranges)
        structure_ok = (stc == 0
                        and st_text.get("作者：业务组，系统记录支付流水。") == "UNCLASSIFIED"
                        and st_text.get("参见：附录 A，订单取消时释放库存。") == "UNCLASSIFIED"
                        and ("作者：业务组", "METADATA") in st_blocks
                        and ("参见附录A。", "REFERENCE_ONLY") in st_blocks
                        and "=====" not in st_text and "***" not in st_text
                        and any(b.get("exclude_reason") == "STRUCTURAL_MARKDOWN"
                                for b in stidx.get("blocks") or [])
                        and any(s.get("title") == "Scope" for s in stidx.get("sections") or [])
                        and st_ranges_ok)
        results.append({"step": "prd-ledger:same-line-structure",
                        "status": "PASS" if structure_ok else "FAIL",
                        "detail": f"rc={stc} prose={sorted(k for k, v in st_text.items() if v == 'UNCLASSIFIED')[:3]} "
                                  f"ranges={len(st_ranges)}"})

        # A ledger pruned *before* compilation must fail: the gate re-derives
        # blocks from the source instead of trusting the declaration.
        pprov = Path(td) / "prd-provenance"
        prov_source = "# P\n\n系统必须记录流水。\n\n必须保留退款记录。\n"
        write(pprov / "docs/prd/PRD.md", prov_source)
        write(pprov / "construction/effective-plan.json", json.dumps({"legacy": True}) + chr(10))
        pcode, _ = run([str(CHECKS / "build_prd_index.py"), "--root", str(pprov),
                        "--prd", "docs/prd/PRD.md", "--write"])
        ppath = pprov / "EXECUTION/PRD_INDEX.json"
        pidx = json.loads(ppath.read_text(encoding="utf-8")) if ppath.is_file() else {}
        pidx["review"] = {"verdict": "PASS", "reviewer": "fixture"}
        write(ppath, json.dumps(pidx, ensure_ascii=False, indent=2) + chr(10))
        pop = _onepack.OnePack(pprov)
        pop.generated = True
        pop.findings = []
        pop.check_prd_index([], [])
        valid_codes = {f.get("code") for f in pop.findings}
        keep = next((b for b in pidx.get("blocks") or []
                     if b.get("disposition") == "STATEMENT"), {})
        pruned = json.loads(json.dumps(pidx))
        pruned["blocks"] = [b for b in pruned["blocks"]
                            if b.get("block_id") == keep.get("block_id")]
        pruned["statements"] = [s for s in pruned["statements"]
                                if s.get("statement_id") == keep.get("statement_id")]
        pruned["coverage"]["blocks_total"] = 1
        pruned["coverage"]["blocks_statements"] = 1
        write(ppath, json.dumps(pruned, ensure_ascii=False, indent=2) + chr(10))
        pop.findings = []
        pop.check_prd_index([], [])
        pruned_codes = {f.get("code") for f in pop.findings}
        no_parser = json.loads(json.dumps(pidx))
        no_parser.pop("block_parser", None)
        write(ppath, json.dumps(no_parser, ensure_ascii=False, indent=2) + chr(10))
        pop.findings = []
        pop.check_prd_index([], [])
        parser_codes = {f.get("code") for f in pop.findings}
        outside = Path(td) / "outside-prd.md"
        outside.write_text(prov_source, encoding="utf-8")
        absolute = json.loads(json.dumps(pidx))
        absolute["prd"]["path"] = str(outside.resolve())
        write(ppath, json.dumps(absolute, ensure_ascii=False, indent=2) + chr(10))
        pop.findings = []
        pop.check_prd_index([], [])
        outside_codes = {f.get("code") for f in pop.findings}
        # A schema relabel cannot disable provenance, and the stored text is
        # bound to the source just like its hash.
        relabel = json.loads(json.dumps(pidx))
        relabel["schema_version"] = "1.0"
        write(ppath, json.dumps(relabel, ensure_ascii=False, indent=2) + chr(10))
        pop.findings = []
        pop.check_prd_index([], [])
        relabel_codes = {f.get("code") for f in pop.findings}
        spoof = json.loads(json.dumps(pidx))
        spoof["blocks"][0]["text"] = "伪造块文本"
        write(ppath, json.dumps(spoof, ensure_ascii=False, indent=2) + chr(10))
        pop.findings = []
        pop.check_prd_index([], [])
        text_codes = {f.get("code") for f in pop.findings}
        # A non-legacy package has no provenance without a source path; its
        # processed ranges must hash to the source.
        write(pprov / "construction/effective-plan.json", json.dumps({"legacy": False}) + chr(10))
        no_source = json.loads(json.dumps(pidx))
        no_source["prd"].pop("path", None)
        write(ppath, json.dumps(no_source, ensure_ascii=False, indent=2) + chr(10))
        pop.findings = []
        pop.check_prd_index([], [])
        no_source_codes = {f.get("code") for f in pop.findings}
        bad_range = json.loads(json.dumps(pidx))
        bad_range["processed_ranges"][0]["digest"] = "sha256:" + "0" * 64
        write(ppath, json.dumps(bad_range, ensure_ascii=False, indent=2) + chr(10))
        pop.findings = []
        pop.check_prd_index([], [])
        range_codes = {f.get("code") for f in pop.findings}
        write(pprov / "construction/effective-plan.json", json.dumps({"legacy": True}) + chr(10))
        write(ppath, json.dumps(pidx, ensure_ascii=False, indent=2) + chr(10))
        provenance_ok = (pcode == 0
                         and "PRD_BLOCK_SOURCE_MISMATCH" not in valid_codes
                         and "PRD_BLOCK_SOURCE_MISMATCH" in pruned_codes
                         and "PRD_BLOCK_PARSER" in parser_codes
                         and "PRD_SOURCE_OUTSIDE" in outside_codes
                         and "PRD_INDEX_VERSION" in relabel_codes
                         and "PRD_BLOCK_SOURCE_MISMATCH" in text_codes
                         and "PRD_SOURCE_MISSING" in no_source_codes
                         and "PRD_PROCESSED_RANGE_MISMATCH" in range_codes)
        results.append({"step": "prd-ledger:source-provenance",
                        "status": "PASS" if provenance_ok else "FAIL",
                        "detail": f"valid={sorted(valid_codes)[:3]} pruned={sorted(pruned_codes)[:4]} "
                                  f"parser={sorted(parser_codes)[:3]} outside={sorted(outside_codes)[:3]} "
                                  f"relabel={sorted(relabel_codes)[:3]} text={sorted(text_codes)[:3]} "
                                  f"nosrc={sorted(no_source_codes)[:3]} range={sorted(range_codes)[:3]}"})

        # One statement owns exactly one source block, and a PRD with no
        # business statement needs an explicit reviewed empty declaration.
        dupidx = json.loads(json.dumps(pidx))
        dup_block = next((b for b in dupidx["blocks"]
                          if b.get("disposition") == "STATEMENT"), {})
        dupidx["blocks"].append(dict(dup_block, block_id=dup_block.get("block_id", "B") + "-X"))
        dupidx["coverage"]["blocks_total"] = len(dupidx["blocks"])
        dupidx["coverage"]["blocks_statements"] = 2
        write(ppath, json.dumps(dupidx, ensure_ascii=False, indent=2) + chr(10))
        pop.findings = []
        pop.check_prd_index([], [])
        one_codes = {f.get("code") for f in pop.findings}
        write(ppath, json.dumps(pidx, ensure_ascii=False, indent=2) + chr(10))
        pempty = Path(td) / "prd-empty-review"
        write(pempty / "docs/prd/PRD.md", "# C\n\n```\n必须记录流水。\n```\n")
        ec0, eout0 = run([str(CHECKS / "build_prd_index.py"), "--root", str(pempty),
                          "--prd", "docs/prd/PRD.md", "--write"])
        write(pempty / "empty.json", json.dumps(
            {"empty_review": {"owner": "pm", "reason": "front matter only"}}) + chr(10))
        ec1, _ = run([str(CHECKS / "build_prd_index.py"), "--root", str(pempty),
                      "--prd", "docs/prd/PRD.md", "--assignments", "empty.json", "--write"])
        eidx = json.loads((pempty / "EXECUTION/PRD_INDEX.json").read_text(encoding="utf-8")) \
            if (pempty / "EXECUTION/PRD_INDEX.json").is_file() else {}
        empty_ok = (ec0 != 0 and "no business statements" in eout0
                    and ec1 == 0 and eidx.get("empty_review", {}).get("owner") == "pm"
                    and not eidx.get("statements"))
        results.append({"step": "prd-ledger:one-to-one-empty-review",
                        "status": "PASS" if "PRD_BLOCK_ONE_TO_ONE" in one_codes and empty_ok else "FAIL",
                        "detail": f"one-to-one={sorted(one_codes)[:3]} empty rc={ec0}/{ec1}"})

        # Real compiler chain: build_prd_index -> build_plan -> build_onepack ->
        # onepack verify, plus source/index/model tamper negatives.
        cp = Path(td) / "compiler-pipeline"
        write_compiler_fixture(cp)
        pcode, pout = run([str(CHECKS / "build_plan.py"), "--root", str(cp), "--write"])
        bcode, bout = run([str(CHECKS / "build_onepack.py"), "--root", str(cp), "--write"])
        vcode, vout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(cp)])
        try:
            vdoc = json.loads(vout)
        except Exception:
            vdoc = {}
        vcodes = {str(f.get("code")) for f in vdoc.get("findings") or []}
        compiler_codes = {"PRD_BLOCK_SOURCE_MISMATCH", "PRD_SOURCE_DRIFT", "PRD_INDEX_DRIFT",
                          "PLAN_PRD_INDEX_CHANGED", "PLAN_PRD_SOURCE_CHANGED",
                          "PLAN_MODEL_SOURCE_CHANGED", "PLAN_MODEL_INDEX_CHANGED",
                          "PLAN_MODEL_APPLICABILITY_CHANGED", "PLAN_MAPPING_CHANGED",
                          "PLAN_COMPILER_MISSING", "PLAN_COMPILER_INVALID",
                          "PLAN_NOT_COMPILED", "PLAN_OUTPUT_DRIFT", "PLAN_RECOMPILE_FAILED"}
        compiler_clean = not (compiler_codes & vcodes)
        cp1 = Path(td) / "compiler-pipeline-prd"
        shutil.copytree(cp, cp1)
        write(cp1 / "docs/prd/PRD.md",
              (cp1 / "docs/prd/PRD.md").read_text(encoding="utf-8") + "\n系统必须记录退款流水。\n")
        t1code, t1out = run([str(CHECKS / "build_plan.py"), "--root", str(cp1), "--check"])
        cp2 = Path(td) / "compiler-pipeline-index"
        shutil.copytree(cp, cp2)
        with (cp2 / "EXECUTION/SOURCE_INDEX/prd.json").open("a", encoding="utf-8") as fh:
            fh.write(" ")
        t2code, t2out = run([str(CHECKS / "build_onepack.py"), "--root", str(cp2), "--check"])
        cp3 = Path(td) / "compiler-pipeline-model"
        shutil.copytree(cp, cp3)
        mobj = json.loads((cp3 / "MODEL/objects.json").read_text(encoding="utf-8"))
        mobj["objects"][0]["fields"].append({"name": "drifted_field", "type": "string"})
        write(cp3 / "MODEL/objects.json", json.dumps(mobj, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "model_index.py"), "--root", str(cp3), "--write"])
        t3code, t3out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(cp3)])
        cp4 = Path(td) / "compiler-pipeline-handwritten"
        shutil.copytree(cp, cp4)
        pdoc = json.loads((cp4 / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        pdoc.pop("compiler", None)
        write(cp4 / "ONEPACK_PLAN.json", json.dumps(pdoc, ensure_ascii=False, indent=2) + chr(10))
        t4code, t4out = run([str(CHECKS / "build_onepack.py"), "--root", str(cp4), "--check"])
        cp5 = Path(td) / "compiler-pipeline-migration-bypass"
        shutil.copytree(cp, cp5)
        pdoc5 = json.loads((cp5 / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        pdoc5["tasks"][0]["title"] = "Injected task title"
        pdoc5["plan_migration"] = {}
        write(cp5 / "ONEPACK_PLAN.json", json.dumps(pdoc5, ensure_ascii=False, indent=2) + chr(10))
        (cp5 / "construction/effective-plan.json").unlink(missing_ok=True)
        t5code, t5out = run([str(CHECKS / "build_onepack.py"), "--root", str(cp5), "--check"])
        cp6 = Path(td) / "compiler-pipeline-valid-migration"
        shutil.copytree(cp, cp6)
        old_eff = json.loads((cp6 / "construction/effective-plan.json").read_text(encoding="utf-8"))
        old_digest = old_eff.get("plan_digest")
        pdoc6 = json.loads((cp6 / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        pdoc6["tasks"][0]["title"] = "Human approved title"
        pdoc6["plan_migration"] = {
            "from_plan_digest": old_digest, "rollback": "restore the frozen plan",
            "added": [], "modified": ["T00"], "removed": [], "preserved_task_ids": [],
            "affected_evidence": ["T00"], "approval_ref": "approval.json"}
        write(cp6 / "ONEPACK_PLAN.json", json.dumps(pdoc6, ensure_ascii=False, indent=2) + chr(10))
        write(cp6 / "approval.json", json.dumps({
            "status": "APPROVED", "approved_by": "fixture-owner",
            "from_plan_digest": old_digest}) + chr(10))
        t6code, t6out = run([str(CHECKS / "build_onepack.py"), "--root", str(cp6), "--write"])
        mig = json.loads((cp6 / "EXECUTION/PLAN_MIGRATION.json").read_text(encoding="utf-8")) \
            if (cp6 / "EXECUTION/PLAN_MIGRATION.json").is_file() else {}
        accepts = json.loads((cp6 / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8")) \
            if (cp6 / "EXECUTION/ACCEPTANCE.json").is_file() else {}
        migration_ok = (t6code == 0
                        and not (mig.get("diff") or {}).get("removed")
                        and bool(mig.get("migration_id"))
                        and str(mig.get("previous_digest") or "") == str(old_digest)
                        and bool(mig.get("migration_log"))
                        and any(str(a.get("acceptance_id") or a.get("gate_id") or "").startswith("A-SYS-")
                                for a in accepts.get("gates") or []))
        cp7 = Path(td) / "compiler-pipeline-migration-approval-escape"
        shutil.copytree(cp6, cp7)
        pdoc7 = json.loads((cp7 / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        cp7_old = json.loads(
            (cp7 / "construction/effective-plan.json").read_text(encoding="utf-8")
        ).get("plan_digest")
        pdoc7["plan_migration"]["from_plan_digest"] = cp7_old
        pdoc7["plan_migration"]["approval_ref"] = "../outside-approval.json"
        write(cp7 / "ONEPACK_PLAN.json", json.dumps(pdoc7, ensure_ascii=False, indent=2) + chr(10))
        t7code, t7out = run([str(CHECKS / "build_onepack.py"), "--root", str(cp7), "--write"])
        approval_guard = t7code != 0 and "PLAN_MIGRATION_APPROVAL_REF" in t7out
        compiler_ok = (pcode == 0 and bcode == 0 and compiler_clean
                       and t1code != 0 and "PRD_SOURCE_DRIFT" in t1out
                       and t2code != 0 and "PLAN_PRD_INDEX_CHANGED" in t2out
                       and "PLAN_MODEL_SOURCE_CHANGED" in t3out
                       and t4code != 0 and "PLAN_COMPILER_MISSING" in t4out
                       and t5code != 0 and "PLAN_OUTPUT_DRIFT" in t5out
                       and migration_ok and approval_guard)
        results.append({"step": "compiler:source-identity-chain",
                        "status": "PASS" if compiler_ok else "FAIL",
                        "detail": f"build={pcode}/{bcode} verify={vcode} codes={sorted(vcodes)[:8]} "
                                  f"prd={t1code} index={t2code} model={t3code} handwritten={t4code} "
                                  f"migration={t5code} valid_migration={t6code} "
                                  f"approval_escape={t7code}"})
        # Default hardening creates SYS-G-* verification Tasks; they are not
        # construction Tasks and must not make domain coverage unsatisfiable.
        sysdom = Path(td) / "compiler-pipeline-domains"
        shutil.copytree(cp, sysdom)
        _sys_ids = [st["statement_id"] for st in
                    (load_source_index(sysdom, "PRD").get("statements") or [])]
        write(sysdom / "construction/DOMAIN_MAPPING.json", json.dumps({"domains": [{
            "domain_id": "orders", "title": "Orders", "objects": ["order", "payment"],
            "owner_tasks": ["T00"],
            "endpoints": [{"transaction_id": "capture", "method": "post",
                           "path": "/orders/{id}/capture", "owner_task": "T00",
                           "permission": "order.capture",
                           "source_statements": _sys_ids}]}]},
            ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "build_domains.py"), "--root", str(sysdom), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(sysdom), "--write"])
        sda_code, sda_out = run([str(CHECKS / "audit_domains.py"), "--root", str(sysdom),
                                 "--no-legacy", "--deep"])
        sdt = json.loads((sysdom / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        sys_tasks = [t for t in sdt.get("tasks") or []
                     if str(t.get("verification_scope") or "").upper() == "SYSTEM"]
        results.append({"step": "domains:system-gate-exemption",
                        "status": "PASS" if sys_tasks and "DOMAIN_TASK_UNCOVERED" not in sda_out else "FAIL",
                        "detail": f"sys_tasks={len(sys_tasks)} uncovered={'DOMAIN_TASK_UNCOVERED' in sda_out}"})
        docpipe = Path(td) / "domains-documented-order"
        write_compiler_fixture(docpipe)
        mp = json.loads((docpipe / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
        mp["profile"] = "commerce"
        write(docpipe / "construction/PLAN_MAPPING.json",
              json.dumps(mp, ensure_ascii=False, indent=2) + chr(10))
        write_semantic_promotions(docpipe)
        app = json.loads((docpipe / "MODEL/APPLICABILITY.json").read_text(encoding="utf-8"))
        app["profile"] = "commerce"
        write(docpipe / "MODEL/APPLICABILITY.json",
              json.dumps(app, ensure_ascii=False, indent=2) + chr(10))
        app["review"]["content_digest"] = _model_index.review_digest(docpipe)
        write(docpipe / "MODEL/APPLICABILITY.json",
              json.dumps(app, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "model_index.py"), "--root", str(docpipe), "--write"])
        write_semantic_promotions(docpipe)
        _doc_ids = [st["statement_id"] for st in
                    (load_source_index(docpipe, "PRD").get("statements") or [])]
        write(docpipe / "construction/DOMAIN_MAPPING.json", json.dumps({"domains": [{
            "domain_id": "orders", "title": "Orders", "objects": ["order", "payment"],
            "owner_tasks": ["T00"],
            "endpoints": [{"transaction_id": "capture", "method": "post",
                           "path": "/orders/{id}/capture", "owner_task": "T00",
                           "permission": "order.capture",
                           "source_statements": _doc_ids}]}]},
            ensure_ascii=False, indent=2) + chr(10))
        d1, _ = run([str(CHECKS / "build_plan.py"), "--root", str(docpipe), "--write"])
        d2, _ = run([str(CHECKS / "build_domains.py"), "--root", str(docpipe), "--write"])
        d3, _ = run([str(CHECKS / "build_onepack.py"), "--root", str(docpipe), "--write"])
        dchk, dchk_out = run([str(CHECKS / "build_domains.py"), "--root", str(docpipe), "--check"])
        d4, d4out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(docpipe)])
        try:
            dd_doc = json.loads(d4out)
        except Exception:
            dd_doc = {}
        dd_codes = {str(f.get("code")) for f in dd_doc.get("findings") or []}
        documented_checker = (docpipe / "checks/audit_domains.py").is_file()
        domain_problems = ({"DOMAIN_PACK_PLAN_STALE", "DOMAIN_GATE_CHECKER_MISSING",
                            "DOMAIN_TASK_UNCOVERED", "DOMAIN_PACK_SOURCE_STALE",
                            "DOMAIN_PACK_MODEL_STALE"} & dd_codes)
        documented_ok = (d1 == 0 and d2 == 0 and d3 == 0
                         and dchk == 0 and documented_checker and not domain_problems)
        results.append({"step": "domains:documented-fresh-order",
                        "status": "PASS" if documented_ok else "FAIL",
                        "detail": f"build={d1}/{d2}/{d3} domain_check={dchk} verify={d4} "
                                  f"codes={sorted(dd_codes)[:10]} "
                                  f"checker={documented_checker} problems={sorted(domain_problems)}"})


        # W1a: REFERENCE statements are exempt from case binding; MUST gates
        # keep the full statement text (no 220-char truncation).
        clsdir = Path(td) / "w1a-classification"
        write_compiler_fixture(clsdir)
        idx = load_source_index(clsdir, "PRD")
        ref = next((x for x in idx.get("statements") or []
                    if str(x.get("class") or "").upper() == "MUST"
                    and x.get("statement_id") != (idx.get("statements") or [{}])[0].get("statement_id")), None)
        if ref is not None:
            ref["class"] = "REFERENCE"
            ref["case_ids"] = []
            for block in idx.get("blocks") or []:
                if block.get("statement_id") == ref.get("statement_id"):
                    block["class"] = "REFERENCE"
                    block["classes"] = ["REFERENCE"]
        save_source_index(clsdir, idx)
        admit_source_round(clsdir)
        mp = json.loads((clsdir / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
        mp["per_must_gates"] = False
        write(clsdir / "construction/PLAN_MAPPING.json",
              json.dumps(mp, ensure_ascii=False, indent=2) + chr(10))
        write_semantic_promotions(clsdir)
        der_ok = write_prd_derivation(clsdir)
        c1, _ = run([str(CHECKS / "build_plan.py"), "--root", str(clsdir), "--write"])
        c2, _ = run([str(CHECKS / "build_onepack.py"), "--root", str(clsdir), "--write"])
        c3, c3out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(clsdir)])
        # Direct hardening fixture for full-length oracle.
        hroot = Path(td) / "w1a-full-oracle"
        write(hroot / "EXECUTION/SOURCE_INDEX/prd.json", json.dumps({
            "schema_version": "6.0", "source_id": "prd", "kind": "PRD",
            "source_path": "docs/prd/PRD.md", "source_digest": "sha256:" + "0" * 64,
            "statements": [{"statement_id": "REQ-LONG-1", "class": "MUST",
                            "task_id": "T00",
                            "text": "必须保留完整退款记录，不得删除原始支付流水，不得伪造退款成功；"
                                    "任何自动退款必须经过审批并保留真实凭证。" * 8}]},
            ensure_ascii=False))
        long_text = ("必须保留完整退款记录，不得删除原始支付流水，不得伪造退款成功；"
                     "任何自动退款必须经过审批并保留真实凭证。" * 8)
        import package_hardening as _ph
        hplan = {"tasks": [{"task_id": "T00", "start_id": "START_00",
                            "title": "Pay", "observable_outcome": "paid",
                            "test_paths": ["tests/orders.spec.ts"],
                            "acceptance_ids": ["A-T00-1"], "quality_selection": []}],
                 "starts": [{"start_id": "START_00", "task_ids": ["T00"]}],
                 "acceptance": [{"acceptance_id": "A-T00-1", "task_id": "T00",
                                 "layer": "TASK_FOCUSED", "command": "pnpm test",
                                 "oracle": "paid", "required_artifacts": ["junit"]}],
                 "per_must_gates": True}
        try:
            _ph.harden(hplan, hroot, write=False)
            hgate = next((a for a in hplan.get("acceptance") or []
                          if str(a.get("statement_id") or "") == "REQ-LONG-1"), {})
            full_oracle = long_text in str(hgate.get("oracle") or "")
        except Exception:
            full_oracle = False
        cls_ok = (der_ok and c1 == 0 and c2 == 0 and ref is not None and full_oracle
                  and not has_finding(c3out, "COVERAGE_NO_CASE", "P1"))
        results.append({"step": "prd-classification-oracle",
                        "status": "PASS" if cls_ok else "FAIL",
                        "detail": f"build={c1}/{c2} verify={c3} reference={ref is not None} "
                                  f"oracle_full={full_oracle}"})

        # Direct writes without a promoted semantic ledger are rejected, and a
        # recorded target digest catches edits after promotion.
        promroot = Path(td) / "semantic-promotions-negative"
        promroot.mkdir()
        write_compiler_fixture(promroot)
        ledger_path = promroot / "EXECUTION/SEMANTIC_PROMOTIONS.json"
        ledger_doc = json.loads(ledger_path.read_text(encoding="utf-8"))
        ledger_doc["fixture"] = False
        for row in ledger_doc.get("promotions") or []:
            if row.get("draft_kind") == "PLAN_MAPPING":
                row["target_digests"] = {"construction/PLAN_MAPPING.json": "sha256:" + "f" * 64}
        write(ledger_path, json.dumps(ledger_doc, ensure_ascii=False, indent=2) + chr(10))
        drift_code, drift_out = run([str(CHECKS / "build_plan.py"), "--root", str(promroot), "--write"])
        ledger_path.unlink()
        missing_code, missing_out = run([str(CHECKS / "build_plan.py"), "--root", str(promroot), "--write"])
        promotions_ok = (drift_code != 0 and "SEMANTIC_PROMOTION_TARGET_DRIFT" in drift_out
                         and missing_code != 0 and "SEMANTIC_PROMOTIONS_MISSING" in missing_out)
        results.append({"step": "semantic-promotions:negative",
                        "status": "PASS" if promotions_ok else "FAIL",
                        "detail": f"drift={drift_code} missing={missing_code}"})

        # W1: source-aware intake. A PRD package carries an explicit PRD_ONLY
        # registry whose digests bind the truth source; a source-mode claim
        # without its source and a drifted source both fail closed.
        sreg = Path(td) / "w1-source-registry"
        write_compiler_fixture(sreg)
        r1, _ = run([str(CHECKS / "build_plan.py"), "--root", str(sreg), "--write"])
        r2, _ = run([str(CHECKS / "build_onepack.py"), "--root", str(sreg), "--write"])
        r3, r3out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(sreg)])
        reg_path = sreg / "EXECUTION/SOURCE_REGISTRY.json"
        reg_doc = json.loads(reg_path.read_text(encoding="utf-8")) if reg_path.is_file() else {}
        plan_doc = json.loads((sreg / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        compiler_doc = plan_doc.get("compiler") or {}
        prd_file = sreg / "docs/prd/PRD.md"
        prd_sha = "sha256:" + hashlib.sha256(prd_file.read_bytes()).hexdigest()
        reg_src = next((s for s in reg_doc.get("sources") or []
                        if str(s.get("kind") or "").upper() == "PRD"), {})
        try:
            r3_doc = json.loads(r3out)
        except Exception:
            r3_doc = {}
        r3_codes = {str(f.get("code") or "") for f in r3_doc.get("findings") or []
                    if isinstance(f, dict)}
        registry_ok = (r1 == 0 and r2 == 0
                       and not any(code.startswith("SOURCE_") for code in r3_codes)
                       and reg_doc.get("mode") == "PRD_ONLY"
                       and reg_doc.get("package_scope") == "PRODUCT_ACCEPTANCE"
                       and reg_src.get("status") == "PRESENT"
                       and reg_src.get("digest") == prd_sha
                       and compiler_doc.get("source_mode") == "PRD_ONLY"
                       and (compiler_doc.get("source_digests") or {}).get("prd") == prd_sha)
        claim = json.loads(json.dumps(reg_doc))
        claim["mode"] = "DUAL"
        write(reg_path, json.dumps(claim, ensure_ascii=False, indent=2) + chr(10))
        bad_mode, _ = run([str(CHECKS / "build_plan.py"), "--root", str(sreg), "--write"])
        write(reg_path, json.dumps(reg_doc, ensure_ascii=False, indent=2) + chr(10))
        prd_file.write_text(prd_file.read_text(encoding="utf-8") + "drift\n", encoding="utf-8")
        bad_drift, _ = run([str(CHECKS / "build_plan.py"), "--root", str(sreg), "--write"])
        prd_file.write_text(prd_file.read_text(encoding="utf-8")[:-6], encoding="utf-8")
        id_doc = json.loads(json.dumps(reg_doc))
        id_doc["sources"][0]["id"] = "../../ESCAPE"
        write(reg_path, json.dumps(id_doc, ensure_ascii=False, indent=2) + chr(10))
        bad_id, _ = run([str(CHECKS / "build_plan.py"), "--root", str(sreg), "--write"])
        write(reg_path, json.dumps(reg_doc, ensure_ascii=False, indent=2) + chr(10))
        registry_ok = registry_ok and bad_mode != 0 and bad_drift != 0 and bad_id != 0
        results.append({"step": "source-registry-prd-only",
                        "status": "PASS" if registry_ok else "FAIL",
                        "detail": f"build={r1}/{r2} verify={r3} mode={reg_doc.get('mode')} "
                                  f"compiler={compiler_doc.get('source_mode')} "
                                  f"neg={bad_mode}/{bad_drift}"})

        # W2: TECH_DESIGN is a first-class source. TECH_DESIGN_ONLY has no
        # PRD and carries TECHNICAL_CONSTRUCTION; DUAL binds both ledgers.
        w2_ok = True
        w2_detail = []
        for mode in ("TECH_DESIGN_ONLY", "DUAL"):
            sroot = Path(td) / f"w2-{mode.lower()}"
            ids = write_source_package(sroot, mode)
            a1, _ = run([str(CHECKS / "build_plan.py"), "--root", str(sroot), "--write"])
            a2, _ = run([str(CHECKS / "build_onepack.py"), "--root", str(sroot), "--write"])
            a3, a3out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(sroot)])
            try:
                a3_doc = json.loads(a3out)
            except Exception:
                a3_doc = {}
            a3_codes = {str(f.get("code") or "") for f in a3_doc.get("findings") or []
                        if isinstance(f, dict)}
            plan_doc = json.loads((sroot / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
            coverage = [r for r in plan_doc.get("coverage") or [] if isinstance(r, dict)]
            ok = (a1 == 0 and a2 == 0
                  and str(plan_doc.get("source_mode") or "") == mode
                  and not any(code.startswith(("SOURCE_", "TECH_DESIGN_", "PLAN_SOURCE_"))
                              for code in a3_codes))
            if mode == "TECH_DESIGN_ONLY":
                ok = ok and not (sroot / "EXECUTION/PRD_INDEX.json").exists()
                ok = ok and (sroot / "EXECUTION/SOURCE_COVERAGE.tech_design.json").is_file()
                ok = ok and all(str(r.get("source_key")) == "tech_design"
                                for r in coverage if str(r.get("source_id")) in set(ids["tech_design"]))
                reg_path = sroot / "EXECUTION/SOURCE_REGISTRY.json"
                reg_doc = json.loads(reg_path.read_text(encoding="utf-8"))
                claim = json.loads(json.dumps(reg_doc))
                claim["package_scope"] = "PRODUCT_ACCEPTANCE"
                write(reg_path, json.dumps(claim, ensure_ascii=False, indent=2) + chr(10))
                n1, _ = run([str(CHECKS / "build_plan.py"), "--root", str(sroot), "--write"])
                write(reg_path, json.dumps(reg_doc, ensure_ascii=False, indent=2) + chr(10))
                td_file = sroot / "docs/tdd/TECH_DESIGN.md"
                td_file.write_text(td_file.read_text(encoding="utf-8") + "drift\n", encoding="utf-8")
                n2, _ = run([str(CHECKS / "build_plan.py"), "--root", str(sroot), "--write"])
                ok = ok and n1 != 0 and n2 != 0
                ok = ok and not ({"RELEASE_REQUIRES_PRODUCT_SOURCE",
                                  "DEPLOYMENT_CONTRACT_MISSING",
                                  "SEMANTIC_RELEASE_CONTRACT_MISSING"} & a3_codes)
                w2_detail.append(f"{mode}:build={a1}/{a2} neg={n1}/{n2}")
            else:
                ok = ok and (sroot / "EXECUTION/SOURCE_BINDINGS.json").is_file()
                ok = ok and (sroot / "EXECUTION/SOURCE_COVERAGE.prd.json").is_file()
                ok = ok and (sroot / "EXECUTION/SOURCE_COVERAGE.tech_design.json").is_file()
                exec_bind = sroot / "EXECUTION/SOURCE_BINDINGS.json"
                exec_doc = json.loads(exec_bind.read_text(encoding="utf-8"))
                tampered = json.loads(json.dumps(exec_doc))
                tampered["bindings"][0]["rationale"] = "tampered"
                write(exec_bind, json.dumps(tampered, ensure_ascii=False, indent=2) + chr(10))
                _, t_out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(sroot)])
                binding_tamper = has_finding(t_out, "SOURCE_BINDINGS_CHANGED", "P1")
                write(exec_bind, json.dumps(exec_doc, ensure_ascii=False, indent=2) + chr(10))
                bind_path = sroot / "construction/SOURCE_BINDINGS.json"
                bind_doc = json.loads(bind_path.read_text(encoding="utf-8"))
                bind_doc["bindings"] = bind_doc["bindings"][:-1]
                write(bind_path, json.dumps(bind_doc, ensure_ascii=False, indent=2) + chr(10))
                n1, _ = run([str(CHECKS / "build_plan.py"), "--root", str(sroot), "--write"])
                ok = ok and n1 != 0 and binding_tamper
                w2_detail.append(f"{mode}:build={a1}/{a2} neg={n1} tamper={binding_tamper}")
            w2_ok = w2_ok and ok
        results.append({"step": "source-modes-tech-design-and-dual",
                        "status": "PASS" if w2_ok else "FAIL",
                        "detail": " ".join(w2_detail)})

        # M1b: the canonical SOURCE_INDEX path must reach the same package
        # semantics as the derived PRD/TECH_DESIGN view for every source mode.
        w2b_ok = True
        w2b_detail = []
        for mode in ("PRD_ONLY", "TECH_DESIGN_ONLY", "DUAL"):
            sroot = Path(td) / f"w2b-{mode.lower()}"
            write_source_package(sroot, mode, source_index=True)
            a1, _ = run([str(CHECKS / "build_plan.py"), "--root", str(sroot), "--write"])
            a2, a2out = run([str(CHECKS / "build_onepack.py"), "--root", str(sroot), "--write"])
            a3, a3out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(sroot)])
            try:
                a3_doc = json.loads(a3out)
            except Exception:
                a3_doc = {}
            codes = {str(f.get("code") or "") for f in a3_doc.get("findings") or []
                     if isinstance(f, dict)}
            source_codes = sorted(c for c in codes if c.startswith(
                ("SOURCE_", "PLAN_SOURCE_", "PLAN_PRD_", "TECH_DESIGN_", "PRD_INDEX_")))
            old_absent = not (sroot / "EXECUTION/PRD_INDEX.json").exists()
            if mode != "TECH_DESIGN_ONLY":
                old_absent = old_absent and not (
                    sroot / "EXECUTION/TECH_DESIGN_INDEX.json").exists()
            canonical = _build_source_index.index_path(
                sroot, "tech_design" if mode == "TECH_DESIGN_ONLY" else "prd").is_file()
            graph = json.loads((sroot / "DOCUMENT_GRAPH.json").read_text(encoding="utf-8")) \
                if (sroot / "DOCUMENT_GRAPH.json").is_file() else {}
            graph_sources = [n for n in graph.get("nodes") or []
                             if isinstance(n, dict) and n.get("kind") == "source_statement"]
            ok = (a1 == 0 and a2 == 0 and not source_codes and old_absent and canonical
                  and bool(graph_sources))
            w2b_ok = w2b_ok and ok
            w2b_detail.append(f"{mode}:build={a1}/{a2} verify={a3} "
                              f"source_codes={source_codes[:3]}")
        results.append({"step": "source-index-modes",
                        "status": "PASS" if w2b_ok else "FAIL",
                        "detail": " ".join(w2b_detail)})
        v6_code, v6_out = run([str(CHECKS / "fixtures/test_source_v6.py")])
        results.append({"step": "source:intake-v6-tests",
                        "status": "PASS" if v6_code == 0 and "OK" in v6_out else "FAIL",
                        "detail": v6_out[-300:]})
        rem_code, rem_out = run([str(CHECKS / "fixtures/test_remediation_v6.py")])
        results.append({"step": "remediation:v6-tests",
                        "status": "PASS" if rem_code == 0 and "OK" in rem_out else "FAIL",
                        "detail": rem_out[-300:]})
        v620_code, v620_out = run([str(CHECKS / "fixtures/test_v620.py")])
        results.append({"step": "evidence:v620-tests",
                        "status": "PASS" if v620_code == 0 and "OK" in v620_out else "FAIL",
                        "detail": v620_out[-500:]})
        v630_code, v630_out = run([str(CHECKS / "fixtures/test_source_blocks_v630.py")])
        results.append({"step": "source:blocks-v630-tests",
                        "status": "PASS" if v630_code == 0 and "OK" in v630_out else "FAIL",
                        "detail": v630_out[-500:]})

        # W3: one stable gate per MUST, generated in a single build pass.
        pmroot = Path(td) / "w3-per-must"
        pm_ids = write_source_package(pmroot, "PRD_ONLY")
        pm_map = json.loads((pmroot / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
        pm_map["hardening"] = True
        pm_map.pop("per_must_gates", None)
        write(pmroot / "construction/PLAN_MAPPING.json",
              json.dumps(pm_map, ensure_ascii=False, indent=2) + chr(10))
        write_semantic_promotions(pmroot)
        pm_idx = load_source_index(pmroot, "PRD")
        for st in pm_idx.get("statements") or []:
            st["case_ids"] = []
        save_source_index(pmroot, pm_idx)
        admit_source_round(pmroot)
        p1, _ = run([str(CHECKS / "build_plan.py"), "--root", str(pmroot), "--write"])
        p2, _ = run([str(CHECKS / "build_onepack.py"), "--root", str(pmroot), "--write"])
        p3, p3out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(pmroot)])
        pm_plan = json.loads((pmroot / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        pm_gates = [a for a in pm_plan.get("acceptance") or []
                    if isinstance(a, dict) and a.get("statement_id")]
        pm_first = [str(a.get("acceptance_id")) for a in pm_gates]
        pm_cov = {str(r.get("source_id")): r for r in pm_plan.get("coverage") or []
                  if isinstance(r, dict)}
        pm_idx_after = load_source_index(pmroot, "PRD")
        pm_bindings = json.loads((pmroot / "EXECUTION/COVERAGE_BINDINGS.json").read_text(
            encoding="utf-8")) if (pmroot / "EXECUTION/COVERAGE_BINDINGS.json").is_file() else {}
        pm_bind_rows = {str(r.get("statement_id")): r for r in pm_bindings.get("bindings") or []
                        if isinstance(r, dict)}
        try:
            pm_verify = json.loads(p3out)
        except Exception:
            pm_verify = {}
        pm_codes = {str(f.get("code") or "") for f in pm_verify.get("findings") or []
                    if isinstance(f, dict)}
        pm_commands = [str(a.get("command") or "") for a in pm_gates]
        pm_commands_ok = all(str(a.get("statement_id") or "") in cmd
                             for a, cmd in zip(pm_gates, pm_commands))
        pm_ok = (p1 == 0 and p2 == 0
                 and len(pm_gates) == len(pm_ids["prd"])
                 and pm_commands_ok
                 and all(aid.startswith("A-T00-M-") for aid in pm_first)
                 and all(not (st.get("case_ids") or []) for st in pm_idx_after.get("statements") or [])
                 and all(str(pm_cov.get(sid, {}).get("case_ids") or [])
                         for sid in pm_ids["prd"])
                 and all(str(pm_bind_rows.get(sid, {}).get("generated_gate_ids") or [])
                         for sid in pm_ids["prd"])
                 and not any(code.startswith(("COVERAGE_BINDING_", "HARDEN_MUST_"))
                             for code in pm_codes))
        run([str(CHECKS / "build_plan.py"), "--root", str(pmroot), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(pmroot), "--write"])
        pm_plan2 = json.loads((pmroot / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        pm_second = [str(a.get("acceptance_id")) for a in pm_plan2.get("acceptance") or []
                     if isinstance(a, dict) and a.get("statement_id")]
        stable = pm_first == pm_second
        acc_path = pmroot / "EXECUTION/ACCEPTANCE.json"
        acc_doc = json.loads(acc_path.read_text(encoding="utf-8"))
        for gate in acc_doc.get("gates") or []:
            if gate.get("statement_id"):
                gate["oracle"] = "generic oracle"
                break
        write(acc_path, json.dumps(acc_doc, ensure_ascii=False, indent=2) + chr(10))
        _, pm_bad = run([str(CHECKS / "onepack.py"), "verify", "--root", str(pmroot)])
        pm_ok = pm_ok and stable and has_finding(pm_bad, "HARDEN_MUST_ORACLE", "P1")
        results.append({"step": "gates:per-must-single-pass",
                        "status": "PASS" if pm_ok else "FAIL",
                        "detail": f"build={p1}/{p2} gates={pm_first} stable={stable} "
                                  f"verify={p3}"})

        # W3: AC-* cluster cases get a local counterpart; a non-local cluster
        # case cannot be the only gate a Task points at.
        acroot = Path(td) / "w3-ac-local"
        write_source_package(acroot, "PRD_ONLY")
        ac_map = json.loads((acroot / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
        ac_map["hardening"] = True
        ac_map["per_must_gates"] = False
        ac_map["per_must_gates_reason"] = "fixture focuses on AC/LOCAL gates"
        ac_map["local_gate_policy"] = "REQUIRED"
        ac_map["acceptance"].append({
            "acceptance_id": "AC-1", "task_id": "T00", "layer": "PRODUCTION_SMOKE",
            "command": "python3 tests/run_case.py tests/store/test_store.py evidence/AC-1",
            "oracle": "cluster contract holds", "required_artifacts": ["junit"],
            "local": {"task_id": "T00",
                      "command": "python3 tests/run_case.py tests/store/test_store.py evidence/AC-1-LOCAL",
                      "oracle": "local cluster contract holds",
                      "required_artifacts": ["junit"]}})
        for task in ac_map["tasks"]:
            if task["task_id"] == "T00":
                task["acceptance_ids"].append("AC-1")
        write(acroot / "construction/PLAN_MAPPING.json",
              json.dumps(ac_map, ensure_ascii=False, indent=2) + chr(10))
        write_semantic_promotions(acroot)
        a1, _ = run([str(CHECKS / "build_plan.py"), "--root", str(acroot), "--write"])
        a2, _ = run([str(CHECKS / "build_onepack.py"), "--root", str(acroot), "--write"])
        ac_plan = json.loads((acroot / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        ac_gates = {str(a.get("acceptance_id")): a for a in ac_plan.get("acceptance") or []
                    if isinstance(a, dict)}
        ac_task = next((t for t in ac_plan.get("tasks") or []
                        if t.get("task_id") == "T00"), {})
        _, ac_out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(acroot)])
        ac_ok = (a1 == 0 and a2 == 0
                 and "AC-1" in ac_gates and "AC-1-LOCAL" in ac_gates
                 and str(ac_gates["AC-1-LOCAL"].get("layer")) == "TASK_FOCUSED"
                 and "AC-1-LOCAL" in (ac_task.get("acceptance_ids") or [])
                 and "AC-1" not in (ac_task.get("acceptance_ids") or [])
                 and not has_finding(ac_out, "AC_LOCAL_MISSING", "P1"))
        acneg = Path(td) / "w3-ac-local-neg"
        write_source_package(acneg, "PRD_ONLY")
        acn_map = json.loads((acneg / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
        acn_map["hardening"] = True
        acn_map["per_must_gates"] = False
        acn_map["per_must_gates_reason"] = "fixture focuses on AC/LOCAL gates"
        acn_map["local_gate_policy"] = "REQUIRED"
        acn_map["acceptance"].append({
            "acceptance_id": "AC-1", "task_id": "T00", "layer": "PRODUCTION_SMOKE",
            "command": "true", "oracle": "cluster contract holds",
            "required_artifacts": ["junit"]})
        for task in acn_map["tasks"]:
            if task["task_id"] == "T00":
                task["acceptance_ids"].append("AC-1")
        write(acneg / "construction/PLAN_MAPPING.json",
              json.dumps(acn_map, ensure_ascii=False, indent=2) + chr(10))
        write_semantic_promotions(acneg)
        run([str(CHECKS / "build_plan.py"), "--root", str(acneg), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(acneg), "--write"])
        _, ac_bad = run([str(CHECKS / "onepack.py"), "verify", "--root", str(acneg)])
        ac_ok = ac_ok and has_finding(ac_bad, "AC_LOCAL_MISSING", "P1")
        results.append({"step": "gates:dual-AC-local",
                        "status": "PASS" if ac_ok else "FAIL",
                        "detail": f"build={a1}/{a2} gates={sorted(a for a in ac_gates if a.startswith('AC-1'))} "
                                  f"task={[x for x in (ac_task.get('acceptance_ids') or []) if x.startswith('AC-')]}"})

        # W5: every cross-owner write carries an explicit class; routed and
        # triggered writes declare their real handler/executor/contract.
        w5_objects = [
            {"object_id": "order", "owner_task": "T00", "writer_tasks": ["T00"],
             "commands": ["order.confirm"], "events": ["order.confirmed"], "event_routes": []},
            {"object_id": "payment", "owner_task": "T01", "writer_tasks": ["T01"],
             "commands": ["payment.capture"], "events": ["payment.captured"],
             "event_routes": [{"event": "payment.captured", "from_task": "T00",
                               "to_task": "T01", "handler": "payment.capture",
                               "payload": ["order_id"], "idempotency": "event_id",
                               "ordering": "per_order", "retry": "exponential",
                               "denial": "audit_reject"}]},
            {"object_id": "outbox", "owner_task": "T00", "writer_tasks": ["T00"],
             "commands": ["outbox.append"], "events": []},
        ]
        w5_tx = {"transaction_id": "capture", "owner_task": "T00",
                 "objects": ["order", "payment"], "events": ["payment.captured"],
                 "write_objects": ["order", "payment"],
                 "write_classes": {"order": "DIRECT_OWNER", "payment": "EVENT_TO_OWNER"},
                 "deferred_writes": [{"object": "payment", "by_task": "T01",
                                      "via": "event:payment.captured"}]}

        def w5_codes(objs, tx):
            return {f.get("code") for f in _model_check.validate_write_classes(objs, tx)}

        w5_base = w5_codes(w5_objects, [w5_tx])
        direct_tx = json.loads(json.dumps(w5_tx))
        direct_tx["write_classes"]["payment"] = "DIRECT_OWNER"
        direct_codes = w5_codes(w5_objects, [direct_tx])
        no_route_objects = json.loads(json.dumps(w5_objects))
        no_route_objects[1]["event_routes"] = []
        no_route_codes = w5_codes(no_route_objects, [w5_tx])
        bad_route_objects = json.loads(json.dumps(w5_objects))
        bad_route_objects[1]["event_routes"][0]["handler"] = "ghost"
        bad_route_objects[1]["event_routes"][0].pop("retry")
        bad_route_codes = w5_codes(bad_route_objects, [w5_tx])
        trigger_tx = json.loads(json.dumps(w5_tx))
        trigger_tx["write_classes"]["payment"] = "SCHEMA_TRIGGER"
        trigger_tx["trigger_writes"] = [{"object": "payment", "trigger": "trg_payment",
                                         "function": "fn_payment", "executor_task": "T01",
                                         "before": "", "after": "payment_state"}]
        trigger_codes = w5_codes(w5_objects, [trigger_tx])
        unknown_tx = json.loads(json.dumps(w5_tx))
        unknown_tx["write_classes"]["payment"] = "MAGIC"
        unknown_codes = w5_codes(w5_objects, [unknown_tx])
        unowned_tx = {"transaction_id": "capture", "objects": ["order", "payment"],
                      "events": ["payment.captured"]}
        unowned_codes = w5_codes(w5_objects, [unowned_tx])

        mroot = Path(td) / "w5-migrate"
        write(mroot / "MODEL/objects.json", json.dumps({"objects": [
            {"object_id": "order", "owner_task": "T00", "writer_tasks": ["T00"]},
            {"object_id": "payment", "owner_task": "T00", "writer_tasks": ["T00"]}]}))
        write(mroot / "MODEL/transactions.json", json.dumps({"transactions": [
            {"transaction_id": "capture", "objects": ["order"]}]}))
        write(mroot / "construction/PLAN_MAPPING.json", json.dumps({"tasks": [
            {"task_id": "T00", "transaction_id": "capture"}]}))
        dry = _migrate.migrate(mroot, {}, False)
        applied = _migrate.migrate(mroot, {}, True)
        tx_after = json.loads((mroot / "MODEL/transactions.json").read_text(encoding="utf-8"))
        migrated_class = ((tx_after.get("transactions") or [{}])[0]
                          .get("write_classes") or {}).get("order")
        write(mroot / "state/RUN.json", json.dumps({"status": "FROZEN"}))
        frozen = _migrate.migrate(mroot, {}, False)
        cross = Path(td) / "w5-migrate-cross"
        write(cross / "MODEL/objects.json", json.dumps({"objects": [
            {"object_id": "order"}, {"object_id": "payment"}]}))
        write(cross / "MODEL/transactions.json", json.dumps({"transactions": [
            {"transaction_id": "capture", "objects": ["order", "payment"]}]}))
        write(cross / "construction/PLAN_MAPPING.json", json.dumps({"tasks": [
            {"task_id": "T00", "transaction_id": "capture"}]}))
        cross_dry = _migrate.migrate(cross, {}, False)
        cross_partial = _migrate.migrate(cross, {"payment": "EVENT_TO_OWNER"}, False)
        w5_ok = (not w5_base
                 and "WRITE_DIRECT_NOT_OWNER" in direct_codes
                 and "WRITE_EVENT_ROUTE_MISSING" in no_route_codes
                 and "WRITE_EVENT_HANDLER" in bad_route_codes
                 and "WRITE_EVENT_CONTRACT" in bad_route_codes
                 and "WRITE_CLASS_CONFLICT" in trigger_codes
                 and "WRITE_CLASS_UNKNOWN" in unknown_codes
                 and "WRITE_CLASS_MISSING" in unowned_codes
                 and dry.get("result") == "PASS" and len(dry.get("changes") or []) == 1
                 and applied.get("result") == "PASS" and applied.get("backup")
                 and migrated_class == "DIRECT_OWNER"
                 and frozen.get("result") == "REFUSED"
                 and any("MIGRATE_CLASS_REQUIRED" in e for e in cross_dry.get("errors") or [])
                 and any("MIGRATE_FIELD_REQUIRED" in e for e in cross_partial.get("errors") or []))
        results.append({"step": "write-classes:cross-owner",
                        "status": "PASS" if w5_ok else "FAIL",
                        "detail": f"base={sorted(w5_base)} direct={sorted(direct_codes)} "
                                  f"route={sorted(no_route_codes)} bad={sorted(bad_route_codes)} "
                                  f"trigger={sorted(trigger_codes)} migrate={dry.get('result')}/{applied.get('result')}/{frozen.get('result')}"})

        # W4: role scope digests invalidate only the affected leaf owner;
        # 1.0 receipts are rejected in a 2.0 package and still work in a
        # legacy 1.0 package.
        aroot = Path(td) / "w4-audit-delta"
        write_source_package(aroot, "PRD_ONLY")
        run([str(CHECKS / "build_plan.py"), "--root", str(aroot), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(aroot), "--write"])
        run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(aroot)])
        write_team_receipts(aroot)
        a0, _ = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(aroot), "--write"])
        acc_path = aroot / "EXECUTION/ACCEPTANCE.json"
        acc_doc = json.loads(acc_path.read_text(encoding="utf-8"))
        for gate in acc_doc.get("gates") or []:
            if not gate.get("generated_by"):
                gate["oracle"] = str(gate.get("oracle") or "") + " (revised)"
                break
        write(acc_path, json.dumps(acc_doc, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(aroot), "--delta"])
        audit_state = json.loads((aroot / "EXECUTION/AUDIT_STATE.json").read_text(encoding="utf-8"))
        changed = sorted(name for name, row in (audit_state.get("roles") or {}).items()
                         if str(row.get("state")) == "CHANGED")
        unchanged = sorted(name for name, row in (audit_state.get("roles") or {}).items()
                           if str(row.get("state")) == "UNCHANGED")
        a1, a1out = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(aroot)])
        delta_ok = (a0 == 0 and changed == ["TEST_ACCEPTANCE"]
                    and bool(unchanged)
                    and a1 != 0
                    and "TEST_ACCEPTANCE: role_scope_digest" in a1out
                    and "PRD_COVERAGE: role_scope_digest" not in a1out)

        lroot = Path(td) / "w4-audit-legacy"
        write_source_package(lroot, "PRD_ONLY")
        run([str(CHECKS / "build_plan.py"), "--root", str(lroot), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(lroot), "--write"])
        run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(lroot)])
        write_team_receipts(lroot)
        run([str(CHECKS / "team_audit.py"), "verify", "--root", str(lroot), "--write"])
        l_plan_path = lroot / "EXECUTION/AUDIT_PLAN.json"
        l_plan = json.loads(l_plan_path.read_text(encoding="utf-8"))
        l_plan["schema_version"] = "1.0"
        l_plan.pop("audit_schema_version", None)
        write(l_plan_path, json.dumps(l_plan, ensure_ascii=False, indent=2) + chr(10))
        l_eff_path = lroot / "construction/effective-plan.json"
        l_eff = json.loads(l_eff_path.read_text(encoding="utf-8"))
        l_eff.pop("audit_schema_version", None)
        write(l_eff_path, json.dumps(l_eff, ensure_ascii=False, indent=2) + chr(10))
        for role in l_plan.get("roles") or []:
            rpath = lroot / str(role.get("receipt") or "")
            if not rpath.is_file():
                continue
            doc = json.loads(rpath.read_text(encoding="utf-8"))
            doc["schema_version"] = "1.0"
            for key in ("plan_semantic_digest", "role_scope_digest", "reviewed_fact_ids"):
                doc.pop(key, None)
            write(rpath, json.dumps(doc, ensure_ascii=False, indent=2) + chr(10))
        l1, l1out = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(lroot)])
        legacy_ok = l1 == 0 and "RECEIPT_LEGACY_SCHEMA" not in l1out

        broot = Path(td) / "w4-audit-legacy-receipt"
        write_source_package(broot, "PRD_ONLY")
        run([str(CHECKS / "build_plan.py"), "--root", str(broot), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(broot), "--write"])
        run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(broot)])
        write_team_receipts(broot)
        run([str(CHECKS / "team_audit.py"), "verify", "--root", str(broot), "--write"])
        brp = broot / "EXECUTION/AUDIT_RECEIPTS/PRD_COVERAGE.json"
        brd = json.loads(brp.read_text(encoding="utf-8"))
        brd["schema_version"] = "1.0"
        for key in ("plan_semantic_digest", "role_scope_digest", "reviewed_fact_ids"):
            brd.pop(key, None)
        write(brp, json.dumps(brd, ensure_ascii=False, indent=2) + chr(10))
        b1, b1out = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(broot)])
        legacy_receipt_ok = (b1 != 0 and "RECEIPT_LEGACY_SCHEMA" in b1out
                             and "RECEIPT_SCHEMA_MIXED" in b1out)
        audit_ok = delta_ok and legacy_ok and legacy_receipt_ok
        results.append({"step": "audit:scope-delta-receipt",
                        "status": "PASS" if audit_ok else "FAIL",
                        "detail": f"base={a0} changed={changed} unchanged={len(unchanged)} "
                                  f"verify={a1} legacy={l1} legacy_receipt={b1}"})

        # W6: finalize stops at audit, resumes after receipts, then exports a
        # deterministic zip with a control manifest and refuses secrets.
        froot = Path(td) / "w6-finalize"
        froot.mkdir()
        make_chain_package(froot)
        run([str(CHECKS / "build_onepack.py"), "--root", str(froot), "--write"])
        write(froot / "EXECUTION/FINALIZE_STEPS.json", json.dumps({"schema_version": "1.0", "steps": [
            {"step_id": "build-manifest", "phase": "build", "script": "checks/build_manifest.py",
             "args": ["--root", "."], "outputs": ["MANIFEST.sha256"],
             "idempotent": True, "fail_closed": True},
            {"step_id": "team-audit-prepare", "phase": "build", "script": "checks/team_audit.py",
             "args": ["prepare", "--root", "."], "outputs": ["EXECUTION/AUDIT_PLAN.json"],
             "idempotent": True, "fail_closed": True},
            {"step_id": "team-audit-verify", "phase": "verify", "script": "checks/team_audit.py",
             "args": ["verify", "--root", ".", "--write", "--resume"],
             "outputs": ["EXECUTION/TEAM_AUDIT_GATE.json"],
             "idempotent": True, "fail_closed": True},
            {"step_id": "onepack-verify", "phase": "verify", "script": "checks/onepack.py",
             "args": ["verify", "--root", "."], "outputs": [],
             "idempotent": True, "fail_closed": True},
        ]}, ensure_ascii=False, indent=2) + chr(10))
        f1, f1out = run([str(CHECKS / "finalize_package.py"), "--root", str(froot),
                         "--phase", "build"])
        fstate = json.loads((froot / "EXECUTION/FINALIZE_STATE.json").read_text(encoding="utf-8"))
        no_receipts = not any((froot / "EXECUTION/AUDIT_RECEIPTS").glob("*.json"))
        f2, _ = run([str(CHECKS / "finalize_package.py"), "--root", str(froot),
                     "--phase", "verify", "--resume"])
        write_team_receipts(froot)
        f3, f3out = run([str(CHECKS / "finalize_package.py"), "--root", str(froot),
                         "--phase", "verify", "--resume"])
        f4, _ = run([str(CHECKS / "finalize_package.py"), "--root", str(froot),
                     "--phase", "verify", "--resume"])
        fstate2 = json.loads((froot / "EXECUTION/FINALIZE_STATE.json").read_text(encoding="utf-8"))
        export_zip = Path(td) / "w6-export.zip"
        e1, e1out = run([str(CHECKS / "export_package.py"), "--root", str(froot),
                         "--out", str(export_zip), "--allow-warn"])
        export_doc = json.loads((export_zip.with_suffix(".zip.EXPORT.json")).read_text(
            encoding="utf-8")) if export_zip.with_suffix(".zip.EXPORT.json").is_file() else {}
        secret = froot / ".env"
        secret.write_text("GITHUB_TOKEN=ghp_" + "a" * 30 + "\n", encoding="utf-8")
        e2, e2out = run([str(CHECKS / "export_package.py"), "--root", str(froot),
                         "--out", str(Path(td) / "w6-secret.zip")])
        secret.unlink()
        fref = Path(td) / "w6-export-refuse"
        shutil.copytree(froot, fref)
        ref_receipt = fref / "EXECUTION/AUDIT_RECEIPTS/PRD_COVERAGE.json"
        ref_doc = json.loads(ref_receipt.read_text(encoding="utf-8"))
        ref_doc["verdict"] = "REJECT"
        write(ref_receipt, json.dumps(ref_doc, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "team_audit.py"), "verify", "--root", str(fref), "--write"])
        e3, e3out = run([str(CHECKS / "export_package.py"), "--root", str(fref),
                         "--out", str(Path(td) / "w6-refuse.zip")])
        fstub = Path(td) / "w6-export-stub"
        shutil.copytree(froot, fstub)
        stub = ("import json,sys\n"
                "print(json.dumps({'result':'PASS','finding_counts':{'P0':0,'P1':0}}))\n")
        write(fstub / "scripts/onepack.py", stub)
        write(fstub / "checks/onepack.py", stub)
        run([str(CHECKS / "build_manifest.py"), "--root", str(fstub)])
        e4, e4out = run([str(CHECKS / "export_package.py"), "--root", str(fstub),
                         "--out", str(Path(td) / "w6-stub.zip")])
        fopen = Path(td) / "w6-finalize-open"
        shutil.copytree(froot, fopen)
        write(fopen / "EXECUTION/FINALIZE_STEPS.json", json.dumps({"schema_version": "1.0", "steps": [
            {"step_id": "ghost", "phase": "build", "script": "checks/ghost.py",
             "args": ["--root", "."], "fail_closed": True}]}))
        e5, e5out = run([str(CHECKS / "finalize_package.py"), "--root", str(fopen),
                         "--phase", "build"])
        finalize_ok = (f1 == 0
                       and fstate.get("status") == "WAITING_FOR_RECEIPTS"
                       and no_receipts
                       and f2 != 0
                       and f3 == 0
                       and f4 == 0
                       and fstate2.get("status") == "PASS"
                       and e1 == 0 and export_doc.get("result") == "EXPORTED"
                       and export_doc.get("control_manifest_sha256")
                       and e2 != 0 and "SECRET_NAME" in e2out
                       and e3 != 0 and "REFUSED" in e3out
                       and e4 != 0 and "REFUSED" in e4out
                       and e5 != 0 and "step script missing" in e5out)
        results.append({"step": "finalize:two-phase-export",
                        "status": "PASS" if finalize_ok else "FAIL",
                        "detail": f"build={f1}/{fstate.get('status')} early={f2} "
                                  f"verify={f3}/{f4} export={e1} secret={e2} refuse={e3} "
                                  f"stub={e4} failopen={e5}"})
        # M3B-6: the exported zip is a cold package. Its own scripts must
        # resolve START context without borrowing the skill directory.
        cold = Path(td) / "w6-cold"
        if export_zip.is_file():
            with zipfile.ZipFile(export_zip) as zf:
                zf.extractall(cold)
        c1, c1out = run([str(cold / "scripts/onepack.py"), "start", "START_00",
                         "--force", "--root", str(cold)])
        cold_ok = (c1 == 0 and "PREVIEW ONLY" in c1out and "START_00" in c1out
                   and (cold / "scripts/package_round.py").is_file()
                   and (cold / "SCHEMAS/round-ledger.schema.json").is_file())
        results.append({"step": "cold-start:exported-package",
                        "status": "PASS" if cold_ok else "FAIL",
                        "detail": f"code={c1} out={c1out.strip()[:300]}"})

        # Cold exported v6 package: its own runner must resolve and open a real
        # START, not only print a --force preview.
        v6cold_src = Path(td) / "v6-cold-source"
        v6cold_src.mkdir()
        write_v6_chain_package(v6cold_src)
        v6cold_build, _ = run([str(CHECKS / "build_onepack.py"),
                               "--root", str(v6cold_src), "--write"])
        v6cold_gspec, _ = run([str(CHECKS / "gspec.py"), "write", "--root", str(v6cold_src)])
        v6cold_audit = refresh_team_audit(v6cold_src)
        prepare_run_package(v6cold_src)
        write_cognition_receipt(v6cold_src, "START_00")
        v6cold_zip = Path(td) / "v6-cold.zip"
        v6cold_export, v6cold_export_out = run([
            str(CHECKS / "export_package.py"), "--root", str(v6cold_src),
            "--out", str(v6cold_zip), "--allow-warn"])
        v6cold = Path(td) / "v6-cold"
        if v6cold_zip.is_file():
            with zipfile.ZipFile(v6cold_zip) as zf:
                zf.extractall(v6cold)
        v6cold_start, v6cold_out = run([str(v6cold / "scripts/onepack.py"),
                                        "start", "START_00", "--root", str(v6cold)])
        v6cold_ok = (v6cold_build == 0 and v6cold_gspec == 0 and v6cold_audit == 0 and v6cold_export == 0
                     and v6cold_start == 0 and "START_00" in v6cold_out
                     and "PREVIEW ONLY" not in v6cold_out)
        results.append({"step": "cold-start:v6-real-start",
                        "status": "PASS" if v6cold_ok else "FAIL",
                        "detail": f"build={v6cold_build} audit={v6cold_audit} "
                                  f"export={v6cold_export} start={v6cold_start} "
                                  f"out={v6cold_out.strip()[:400]} "
                                  f"export_out={v6cold_export_out[:200]}"})

        # E1/H3: a second reviewed source (API) must keep its MUST in the plan
        # and can never be dropped silently.
        mroot = Path(td) / "v6-multi-source"
        mroot.mkdir()
        try:
            minfo = write_v6_chain_package(mroot, multi_source=True)
            mregistry = json.loads((mroot / "EXECUTION/SOURCE_REGISTRY.json").read_text(
                encoding="utf-8"))
            mplan = json.loads((mroot / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
            api_sid = minfo["api"][0]
            api_rows = [r for r in mplan.get("coverage") or []
                        if str(r.get("source_id")) == api_sid]
            api_row = api_rows[0] if api_rows else {}
            m_build, _ = run([str(CHECKS / "build_onepack.py"), "--root", str(mroot), "--write"])
            m_gspec, _ = run([str(CHECKS / "gspec.py"), "write", "--root", str(mroot)])
            m_audit = refresh_team_audit(mroot)
            m_verify, m_verify_out = run([str(CHECKS / "onepack.py"), "verify",
                                          "--root", str(mroot)])
            try:
                m_verify_doc = json.loads(m_verify_out)
            except Exception:
                m_verify_doc = {}
            m_counts = m_verify_doc.get("finding_counts") or {}
            mut_errors: list[str] = []
            (mroot / "EXECUTION/SOURCE_INDEX/api.json").unlink()
            _build_plan.load_extra_source_ledger(
                mroot, mut_errors,
                {"id": "api", "kind": "API", "path": "docs/api/API.md",
                 "digest": "sha256:" + "0" * 64})
            multi_ok = (mregistry.get("mode") == "MULTI_SOURCE"
                        and len(api_rows) == 1
                        and str(api_row.get("source_kind")) == "API"
                        and str(api_row.get("task_id")) == "T02"
                        and list(api_row.get("case_ids") or []) == ["A-T02-2"]
                        and m_build == 0 and m_gspec == 0 and m_audit == 0 and m_verify == 0
                        and int(m_counts.get("P0", 0) or 0) == 0
                        and int(m_counts.get("P1", 0) or 0) == 0
                        and any("SOURCE_API_INDEX_MISSING" in e for e in mut_errors))
            results.append({"step": "v6-multi-source:api-must-kept",
                            "status": "PASS" if multi_ok else "FAIL",
                            "detail": f"mode={mregistry.get('mode')} rows={api_rows[:2]} "
                                      f"build={m_build}/{m_gspec} audit={m_audit} "
                                      f"verify={m_verify}:{m_counts} negative={mut_errors[:2]}"})
        except Exception as exc:  # noqa: BLE001
            results.append({"step": "v6-multi-source:api-must-kept", "status": "FAIL",
                            "detail": f"{type(exc).__name__}: {exc}"})

        # H5: a failing round is recorded, not hidden; after the missing
        # independent receipts exist, the next round passes and exports.
        h5root = Path(td) / "round-r1-fail-r2-pass"
        h5root.mkdir()
        h5_ok = False
        h5_detail = ""
        try:
            write_v6_chain_package(h5root)
            h5_r1 = _package_round.run(h5root, write=True)
            h5_ledger1 = json.loads((h5root / "EXECUTION/ROUND_LEDGER.json").read_text(
                encoding="utf-8"))
            h5_rounds1 = [r for r in h5_ledger1.get("rounds") or [] if isinstance(r, dict)]
            h5_refresh = refresh_team_audit(h5root)
            h5_r2 = _package_round.run(h5root, write=True)
            h5_ledger2 = json.loads((h5root / "EXECUTION/ROUND_LEDGER.json").read_text(
                encoding="utf-8"))
            h5_rounds2 = [r for r in h5_ledger2.get("rounds") or [] if isinstance(r, dict)]
            h5_zip = h5root.parent / f"{h5root.name}-R2.zip"
            h5_ok = (h5_r1.get("result") == "FAIL" and h5_r1.get("round_id") == "R1"
                     and len(h5_rounds1) == 1
                     and h5_refresh == 0
                     and h5_r2.get("result") in {"PASS", "PASS_WITH_LIMITATIONS"}
                     and h5_r2.get("round_id") == "R2"
                     and len(h5_rounds2) == 2 and h5_zip.is_file())
            h5_detail = (f"R1={h5_r1.get('result')}:{h5_r1.get('round_id')} "
                         f"ledger1={len(h5_rounds1)} refresh={h5_refresh} "
                         f"R2={h5_r2.get('result')}:{h5_r2.get('round_id')} "
                         f"ledger2={len(h5_rounds2)} zip={h5_zip.is_file()}")
        except Exception as exc:  # noqa: BLE001
            h5_detail = f"{type(exc).__name__}: {exc}"
        results.append({"step": "round:r1-fail-r2-pass-export",
                        "status": "PASS" if h5_ok else "FAIL",
                        "detail": h5_detail})

        # H1/H2: a real commerce package with a reviewed domain pack must
        # verify WARN with no P0/P1, pass the deep domain gate, and open
        # START_00 from its exported copy. The same fixture carries the
        # independent REVIEW_A/B, so the domain chain is not a one-off.
        commerce_root = Path(td) / "v6-commerce-real"
        commerce_root.mkdir()
        commerce_domain_ok = False
        commerce_chain_ok = False
        commerce_detail = ""
        try:
            commerce = write_v6_commerce_package(commerce_root)
            # finalize/round rebuild the package; a hardened commerce plan must
            # survive a second build without plan-output drift.
            rebuild_code, rebuild_out = run([str(CHECKS / "build_onepack.py"),
                                             "--root", str(commerce_root), "--write"])
            gate = commerce.get("domain_gate") or {}
            gate_counts = gate.get("finding_counts") or {}
            domain_observed = (gate.get("result") == "PASS"
                               and int(gate_counts.get("P1", 1) or 0) == 0)
            # G-SPEC and the independent team audit are part of the package
            # admission state; run them before verify so the gate reflects the
            # same package a START sees.
            gspec_code, _ = run([str(CHECKS / "gspec.py"), "write", "--root", str(commerce_root)])
            audit_code = refresh_team_audit(commerce_root)
            verify_code, verify_out = run([str(CHECKS / "onepack.py"), "verify",
                                           "--root", str(commerce_root)])
            try:
                verify_doc = json.loads(verify_out)
            except Exception:
                verify_doc = {}
            p01 = [f for f in verify_doc.get("findings") or []
                   if f.get("severity") in {"P0", "P1"}]
            p2 = [f for f in verify_doc.get("findings") or []
                  if f.get("severity") == "P2"]
            p2_codes = sorted({str(f.get("code")) for f in p2})
            accept_doc = json.loads((commerce_root / "EXECUTION/ACCEPTANCE.json").read_text(
                encoding="utf-8"))
            integration_ids = [str(g.get("gate_id")) for g in accept_doc.get("gates") or []
                               if isinstance(g, dict)
                               and str(g.get("layer")) == "START_INTEGRATION"]
            start_here_text = (commerce_root / "START_HERE.md").read_text(encoding="utf-8")
            handoff_doc = json.loads((commerce_root / "EXECUTION/DELIVERY_HANDOFFS.json").read_text(
                encoding="utf-8"))
            page_handoffs = [p for p in handoff_doc.get("pages") or []
                             if isinstance(p, dict) and p.get("page_id") == "checkout"]
            # Negative: the commerce profile must fail closed when the
            # reviewed domain pack is removed.
            no_domain = Path(td) / "v6-commerce-no-domain"
            shutil.copytree(commerce_root, no_domain)
            shutil.rmtree(no_domain / "CURRENT_SPEC/domains/orders")
            nd_code, nd_out = run([str(CHECKS / "onepack.py"), "verify",
                                   "--root", str(no_domain)])
            # Export the real package, then open START_00 in the extracted copy.
            prepare_run_package(commerce_root)
            write_cognition_receipt(commerce_root, "START_00")
            commerce_zip = Path(td) / "v6-commerce.zip"
            export_code, export_out = run([
                str(CHECKS / "export_package.py"), "--root", str(commerce_root),
                "--out", str(commerce_zip), "--allow-warn"])
            cold_commerce = Path(td) / "v6-commerce-cold"
            if commerce_zip.is_file():
                with zipfile.ZipFile(commerce_zip) as zf:
                    zf.extractall(cold_commerce)
            start_code, start_out = run([str(cold_commerce / "scripts/onepack.py"),
                                         "start", "START_00", "--root", str(cold_commerce)])
            commerce_domain_ok = (domain_observed
                                  and nd_code != 0
                                  and has_finding(nd_out, "DOMAIN_PACKS_REQUIRED", "P1"))
            commerce_chain_ok = (verify_code == 0
                                 and str(verify_doc.get("result") or "").upper() == "WARN"
                                 and not p01
                                 and len(integration_ids) == 2
                                 and "SEMANTIC_PLANNING_RECEIPT_MISSING" not in p2_codes
                                 and "START_00" in start_here_text
                                 and len(page_handoffs) == 1
                                 and rebuild_code == 0
                                 and gspec_code == 0 and audit_code == 0
                                 and export_code == 0
                                 and start_code == 0 and "START_00" in start_out
                                 and "T00" in start_out and "A-T00-1" in start_out
                                 and "PREVIEW ONLY" not in start_out)
            commerce_detail = (f"gate={gate.get('result')}:{gate_counts} "
                               f"verify={verify_code}:{verify_doc.get('result')}:{len(p01)} "
                               f"p2={len(p2)}:{p2_codes[:6]} integration={integration_ids} "
                               f"rebuild={rebuild_code} negative={nd_code} "
                               f"gspec={gspec_code} audit={audit_code} "
                               f"export={export_code} start={start_code}")
        except Exception as exc:  # noqa: BLE001
            commerce_detail = f"{type(exc).__name__}: {exc}"
        results.append({"step": "v6-domain:build-review-deep-audit",
                        "status": "PASS" if commerce_domain_ok else "FAIL",
                        "detail": commerce_detail})
        results.append({"step": "v6-commerce:verify-start-export",
                        "status": "PASS" if commerce_chain_ok else "FAIL",
                        "detail": commerce_detail})

        # W7: page contract, PAGE gate, components, contrast and notifications.
        uroot = Path(td) / "w7-ux-page"
        write_source_package(uroot, "PRD_ONLY")
        ux_map = json.loads((uroot / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
        ux_map["hardening"] = True
        ux_map["per_must_gates"] = False
        write(uroot / "construction/PLAN_MAPPING.json",
              json.dumps(ux_map, ensure_ascii=False, indent=2) + chr(10))
        write_semantic_promotions(uroot)
        u1, _ = run([str(CHECKS / "build_plan.py"), "--root", str(uroot), "--write"])
        u2, _ = run([str(CHECKS / "build_onepack.py"), "--root", str(uroot), "--write"])
        ux_plan = json.loads((uroot / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        page_gate = next((a for a in ux_plan.get("acceptance") or []
                          if str(a.get("acceptance_id")) == "PAGE-P-checkout"), {})
        u3, u3out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uroot)])
        try:
            u3_doc = json.loads(u3out)
        except Exception:
            u3_doc = {}
        ux_codes = {str(f.get("code") or "") for f in u3_doc.get("findings") or []
                    if isinstance(f, dict)}
        ux_ok = (u1 == 0 and u2 == 0
                 and page_gate.get("layer") == "TASK_FOCUSED"
                 and page_gate.get("page_id") == "checkout"
                 and bool(page_gate.get("state_case_ids"))
                 and {"axe_report", "keyboard_trace", "layout_metrics"} <= set(
                     page_gate.get("required_artifacts") or [])
                 and page_gate.get("axe") is True and page_gate.get("keyboard") is True
                 and page_gate.get("touch") is True
                 and not any(code.startswith(("UX_STATE_", "UX_PAGE_", "UX_COMPONENT_",
                                              "UX_CONTRAST_", "UX_NOTIFICATION_"))
                             for code in ux_codes))

        def ux_mutate(mutator):
            base = Path(td) / f"w7-mut-{mutator.__name__}"
            write_valid_model(base)
            write(base / "construction/effective-plan.json",
                  json.dumps({"hardening": True}, ensure_ascii=False))
            mutator(base)
            return {f.get("code") for f in _model_check.run(base).get("findings") or []
                    if isinstance(f, dict)}

        def drop_state(root):
            doc = json.loads((root / "MODEL/pages.json").read_text(encoding="utf-8"))
            doc["pages"][0]["state_contract"]["states"].pop("error", None)
            write(root / "MODEL/pages.json", json.dumps(doc, ensure_ascii=False))

        def na_no_reason(root):
            doc = json.loads((root / "MODEL/pages.json").read_text(encoding="utf-8"))
            doc["pages"][0]["state_contract"]["states"]["loading"]["na_reason"] = ""
            write(root / "MODEL/pages.json", json.dumps(doc, ensure_ascii=False))

        def low_contrast(root):
            doc = json.loads((root / "MODEL/tokens.json").read_text(encoding="utf-8"))
            doc["tokens"]["color.text"] = "#777777"
            write(root / "MODEL/tokens.json", json.dumps(doc, ensure_ascii=False))

        def unknown_component(root):
            doc = json.loads((root / "MODEL/pages.json").read_text(encoding="utf-8"))
            doc["pages"][0]["component_refs"] = ["GhostButton"]
            write(root / "MODEL/pages.json", json.dumps(doc, ensure_ascii=False))

        def no_page_gate(root):
            doc = json.loads((root / "MODEL/pages.json").read_text(encoding="utf-8"))
            doc["pages"][0].pop("gate", None)
            write(root / "MODEL/pages.json", json.dumps(doc, ensure_ascii=False))

        def bad_notification(root):
            doc = json.loads((root / "MODEL/notifications.json").read_text(encoding="utf-8"))
            doc["notifications"][0].pop("consent", None)
            write(root / "MODEL/notifications.json", json.dumps(doc, ensure_ascii=False))

        ux_neg = {
            "state_gap": "UX_STATE_GAP" in ux_mutate(drop_state),
            "na_reason": "UX_STATE_NA_REASON" in ux_mutate(na_no_reason),
            "contrast": "UX_CONTRAST_LOW" in ux_mutate(low_contrast),
            "component": "UX_COMPONENT_UNKNOWN" in ux_mutate(unknown_component),
            "page_gate": "UX_PAGE_GATE_MISSING" in ux_mutate(no_page_gate),
            "notification": "UX_NOTIFICATION_FIELD" in ux_mutate(bad_notification),
        }
        ux_ok = ux_ok and all(ux_neg.values())
        results.append({"step": "ux:page-contract-and-negative",
                        "status": "PASS" if ux_ok else "FAIL",
                        "detail": f"build={u1}/{u2} gate={bool(page_gate)} "
                                  f"verify={u3} neg={ux_neg}"})

        # W8: role matrix by source mode, leaf ownership and P2 backlog.
        def audit_roles_for(mode):
            root = Path(td) / f"w8-role-{mode.lower()}"
            write_source_package(root, mode)
            run([str(CHECKS / "build_plan.py"), "--root", str(root), "--write"])
            run([str(CHECKS / "build_onepack.py"), "--root", str(root), "--write"])
            run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(root)])
            plan = json.loads((root / "EXECUTION/AUDIT_PLAN.json").read_text(encoding="utf-8"))
            scope = json.loads((root / "EXECUTION/AUDIT_SCOPE_MAP.json").read_text(
                encoding="utf-8"))
            return root, plan, scope

        pr_root, pr_plan, pr_scope = audit_roles_for("PRD_ONLY")
        td_root, td_plan, td_scope = audit_roles_for("TECH_DESIGN_ONLY")
        du_root, du_plan, du_scope = audit_roles_for("DUAL")
        pr_roles = {r["role"] for r in pr_plan.get("roles") or []}
        td_roles = {r["role"] for r in td_plan.get("roles") or []}
        du_roles = {r["role"] for r in du_plan.get("roles") or []}
        role_ok = (len(pr_roles) == 7 and {"PRD_COVERAGE", "UX_DESIGN", "E2E_RELEASE"} <= pr_roles
                   and "SOURCE_COVERAGE" not in pr_roles
                   and "SOURCE_INTEGRITY" not in pr_roles
                   and "SOURCE_COVERAGE" in td_roles and "PRD_COVERAGE" not in td_roles
                   and "SOURCE_INTEGRITY" not in td_roles
                   and len(td_roles) == 7 and {"UX_DESIGN", "E2E_RELEASE"} <= td_roles
                   and len(du_roles) == 8 and {"PRD_COVERAGE", "SOURCE_INTEGRITY"} <= du_roles)
        td_owner = {f["fact_id"]: f["owner_role"] for f in du_scope.get("facts") or []}
        truth_ok = any(owner == "SOURCE_INTEGRITY" for fid, owner in td_owner.items()
                       if str(fid).startswith("STATEMENT:tech_design:"))
        # P2 backlog requires owner/due; security/release P2 blocks release.
        write_team_receipts(pr_root)
        run([str(CHECKS / "team_audit.py"), "verify", "--root", str(pr_root), "--write"])
        receipt_path = pr_root / "EXECUTION/AUDIT_RECEIPTS/PRD_COVERAGE.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt["findings"] = [{"severity": "P2", "code": "DOC_GAP", "ref": "REQ-1",
                                "issue": "fixture gap", "fix": "document it"}]
        write(receipt_path, json.dumps(receipt, ensure_ascii=False, indent=2) + chr(10))
        b0, b0out = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(pr_root)])
        receipt["findings"][0].update({"owner": "fixture-owner", "due": "2026-12-31"})
        write(receipt_path, json.dumps(receipt, ensure_ascii=False, indent=2) + chr(10))
        b1, b1out = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(pr_root), "--write"])
        backlog = json.loads((pr_root / "EXECUTION/AUDIT_BACKLOG.json").read_text(
            encoding="utf-8")) if (pr_root / "EXECUTION/AUDIT_BACKLOG.json").is_file() else {}
        sec_path = pr_root / "EXECUTION/AUDIT_RECEIPTS/SECURITY_RELEASE.json"
        sec = json.loads(sec_path.read_text(encoding="utf-8"))
        sec["findings"] = [{"severity": "P2", "code": "SECURITY_HEADER", "ref": "REQ-1",
                            "issue": "fixture security gap", "fix": "add header",
                            "owner": "fixture-owner", "due": "2026-12-31"}]
        write(sec_path, json.dumps(sec, ensure_ascii=False, indent=2) + chr(10))
        b2, b2out = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(pr_root), "--write"])
        gate = json.loads((pr_root / "EXECUTION/TEAM_AUDIT_GATE.json").read_text(
            encoding="utf-8")) if (pr_root / "EXECUTION/TEAM_AUDIT_GATE.json").is_file() else {}
        sec["findings"][0]["status"] = "CLOSED"
        write(sec_path, json.dumps(sec, ensure_ascii=False, indent=2) + chr(10))
        b3, _ = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(pr_root), "--write"])
        gate3 = json.loads((pr_root / "EXECUTION/TEAM_AUDIT_GATE.json").read_text(
            encoding="utf-8")) if (pr_root / "EXECUTION/TEAM_AUDIT_GATE.json").is_file() else {}
        backlog_ok = (b0 != 0 and "P2_BACKLOG_INCOMPLETE" in b0out
                      and b1 == 0 and backlog.get("items")
                      and backlog["items"][0].get("owner") == "fixture-owner"
                      and b2 != 0 and gate.get("release_blocked") is True
                      and gate.get("release_blockers")
                      and b3 == 0 and gate3.get("release_blocked") is False)
        roles_ok = role_ok and truth_ok and backlog_ok
        results.append({"step": "audit:role-matrix-backlog",
                        "status": "PASS" if roles_ok else "FAIL",
                        "detail": f"PRD={len(pr_roles)} TD={len(td_roles)} DUAL={len(du_roles)} "
                                  f"td_owner={truth_ok} backlog={b0}/{b1}/{b2} "
                                  f"release_blocked={gate.get('release_blocked')}"})

        # M1b: audit roles/scopes must be derived from canonical SOURCE_INDEX
        # keys and kinds, including custom source ids (not hardcoded prd/td).
        si_root = Path(td) / "audit-source-index"
        write_source_package(si_root, "DUAL", source_index=True)
        for old, new in (("prd", "product"), ("tech_design", "system")):
            index_path = si_root / f"EXECUTION/SOURCE_INDEX/{old}.json"
            index_doc = json.loads(index_path.read_text(encoding="utf-8"))
            index_doc["source_id"] = new
            if isinstance(index_doc.get("review"), dict):
                index_doc["review"]["content_digest"] = _build_source_index.content_digest(index_doc)
            index_path.unlink()
            write(index_path.with_name(f"{new}.json"),
                  json.dumps(index_doc, ensure_ascii=False, indent=2) + chr(10))
        admit_source_round(si_root)
        si_codes = []
        for cmd in ([str(CHECKS / "build_plan.py"), "--root", str(si_root), "--write"],
                    [str(CHECKS / "build_onepack.py"), "--root", str(si_root), "--write"],
                    [str(CHECKS / "team_audit.py"), "prepare", "--root", str(si_root)]):
            code, _ = run(cmd)
            si_codes.append(code)
        si_plan = json.loads((si_root / "EXECUTION/AUDIT_PLAN.json").read_text(encoding="utf-8")) \
            if (si_root / "EXECUTION/AUDIT_PLAN.json").is_file() else {}
        si_scope = json.loads((si_root / "EXECUTION/AUDIT_SCOPE_MAP.json").read_text(encoding="utf-8")) \
            if (si_root / "EXECUTION/AUDIT_SCOPE_MAP.json").is_file() else {}
        si_roles = {r.get("role") for r in si_plan.get("roles") or [] if isinstance(r, dict)}
        si_facts = {str(f.get("fact_id")): str(f.get("owner_role"))
                    for f in si_scope.get("facts") or [] if isinstance(f, dict)}
        si_ok = (all(c == 0 for c in si_codes)
                 and {"PRD_COVERAGE", "SOURCE_INTEGRITY"} <= si_roles
                 and len(si_roles) == 8
                 and any(fid.startswith("STATEMENT:product:")
                         and owner == "PRD_COVERAGE"
                         for fid, owner in si_facts.items())
                 and any(fid.startswith("STATEMENT:system:")
                         and owner == "SOURCE_INTEGRITY"
                         for fid, owner in si_facts.items()))
        results.append({"step": "audit:source-index-custom-ids",
                        "status": "PASS" if si_ok else "FAIL",
                        "detail": f"codes={si_codes} roles={len(si_roles)} "
                                  f"product_fact={any(fid.startswith('STATEMENT:product:') for fid in si_facts)}"})

        # W9: release contract, signoff/SoD/recent auth/DB guard, and scope
        # claims for a technical-only package.
        import package_hardening as _ph
        release_plan = {
            "tasks": [{"task_id": "T00", "start_id": "START_00", "test_paths": ["tests/t.spec.ts"],
                       "acceptance_ids": ["A-T00-1"], "observable_outcome": "release",
                       "title": "Release", "quality_selection": []}],
            "starts": [{"start_id": "START_00", "task_ids": ["T00"]}],
            "acceptance": [{"acceptance_id": "A-T00-1", "task_id": "T00",
                            "layer": "TASK_FOCUSED", "command": "pnpm test",
                            "oracle": "release", "required_artifacts": ["junit"]}],
            "deployment_contract": {
                "applicability": "REQUIRED",
                "stages": [
                    {"stage_id": "RELEASE", "gate_id": "G-RELEASE",
                     "command": "pnpm release", "oracle": "release record",
                     "required_stage_tests": ["tests/release.spec.ts"],
                     "required_evidence": ["junit"], "review_roles": ["RELEASE_OWNER"]},
                    {"stage_id": "PRODUCTION_SMOKE", "gate_id": "G-PROD",
                     "command": "pnpm smoke", "oracle": "smoke passes",
                     "required_stage_tests": ["tests/smoke.spec.ts"],
                     "required_evidence": ["junit"], "review_roles": ["RELEASE_OWNER"]},
                ]},
        }
        _ph.harden(release_plan, None)
        release_contract = release_plan.get("release_contract") or {}
        contract_ok = (release_contract.get("producer_task") == "SYS-G-RELEASE"
                       and "SYS-G-PROD" in (release_contract.get("order") or [])
                       and release_contract.get("production_gate") == "G-PROD"
                       and release_contract.get("authorization", {}).get("required") is True
                       and "artifact_digest" in (release_contract.get("artifact", {}).get("fields") or []))

        relroot = Path(td) / "w9-release-check"
        write(relroot / "construction/effective-plan.json", json.dumps({
            "deployment_contract": {"applicability": "REQUIRED",
                                    "required_stages": ["RELEASE", "PRODUCTION_SMOKE"],
                                    "release": {"record_path": "EXECUTION/RELEASE.json"}}}))
        write(relroot / "evidence/release.json", json.dumps({
            "result": "PASS", "artifact_digest": "sha256:" + "a" * 64,
            "run_id": "W9-RELEASE-RUN", "observed_postcondition": "release preflight read back",
            "evidence_origin": "PRODUCT"}))
        write(relroot / "EXECUTION/STARTS.json", json.dumps({"starts": [
            {"start_id": "START_00", "start_status": "CLOSED_DONE"}]}))
        write(relroot / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T00", "status": "DONE"}]}))
        write(relroot / "evidence/RC-W9.json", json.dumps({
            "receipt_id": "RC-W9", "artifact_digest": "sha256:" + "a" * 64,
            "fresh_replay": True, "seed_namespace": "rc-w9", "environment_id": "rc-env",
            "evidence_origin": "PRODUCT"}))
        base_release = {
            "release_id": "REL-W9", "artifact_digest": "sha256:" + "a" * 64,
            "same_artifact": True, "authorization_ref": "AUTH-W9",
            "rc_receipt": "evidence/RC-W9.json", "go_no_go": "GO", "rollback": "restore previous",
            "stages": [{"stage_id": "RELEASE", "verdict": "PASS",
                        "evidence_ref": "evidence/release.json",
                        "artifact_digest": "sha256:" + "a" * 64},
                       {"stage_id": "PRODUCTION_SMOKE", "verdict": "PASS",
                        "evidence_ref": "evidence/release.json",
                        "artifact_digest": "sha256:" + "a" * 64}],
            "authorization_granted_at": "2026-01-01T00:00:00Z",
            "released_at": "2026-01-01T01:00:00Z",
            "signoff": {"approver": "approver", "role": "RELEASE_MANAGER",
                        "reviewer": "independent", "prepared_by": "preparer",
                        "separation_of_duties": True},
            "db_guard": {"backup": "backup-1", "recovery": "restore-tested",
                         "migration_id": "MIG-1", "irreversible": False},
            "certifications_required": True,
            "certifications": [{"certification_id": "CERT-1", "provider": "pay",
                                "environment": "production", "config_ref": "cfg-1",
                                "api_version": "v1", "commit": "sha256:" + "a" * 64,
                                "expires_at": "2030-01-01T00:00:00Z"}],
        }
        write(relroot / "EXECUTION/RELEASE.json", json.dumps(base_release))
        r0, r0out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(relroot)])

        def release_mutate(mut):
            root = Path(td) / f"w9-release-{mut.__name__}"
            root.mkdir()
            shutil.copytree(relroot, root, dirs_exist_ok=True)
            doc = json.loads((root / "EXECUTION/RELEASE.json").read_text(encoding="utf-8"))
            mut(doc)
            write(root / "EXECUTION/RELEASE.json", json.dumps(doc))
            return run([str(CHECKS / "release_check.py"), "verify", "--root", str(root)])

        def no_signoff(doc): doc.pop("signoff", None)
        def no_sod(doc): doc["signoff"]["separation_of_duties"] = False
        def stale_auth(doc): doc["released_at"] = "2026-01-05T00:00:00Z"
        def no_guard(doc): doc.pop("db_guard", None)
        def auth_after(doc): doc["released_at"] = "2025-12-31T23:00:00Z"
        def signoff_placeholder(doc): doc["signoff"]["approver"] = "tbd"
        def same_reviewer(doc): doc["signoff"]["reviewer"] = doc["signoff"]["approver"]
        def outside_evidence(doc): doc["stages"][0]["evidence_ref"] = "/etc/hostname"
        def smoke_fail(doc): doc["stages"][0]["verdict"] = "FAIL"
        def cert_missing(doc): doc.pop("certifications", None)
        def cert_expired(doc): doc["certifications"][0]["expires_at"] = "2020-01-01T00:00:00Z"
        def cert_commit(doc):
            doc["commit"] = "sha256:" + "b" * 64
            doc["certifications"][0]["commit"] = "sha256:" + "c" * 64
        rfix = Path(td) / "w9-release-fixture-origin"
        shutil.copytree(relroot, rfix)
        fix_ev = json.loads((rfix / "evidence/release.json").read_text(encoding="utf-8"))
        fix_ev["evidence_origin"] = "FIXTURE"
        write(rfix / "evidence/release.json", json.dumps(fix_ev))
        fixture_origin_code, fixture_origin_out = run(
            [str(CHECKS / "release_check.py"), "verify", "--root", str(rfix)])
        rcorig = Path(td) / "w9-release-rc-fixture-origin"
        shutil.copytree(relroot, rcorig)
        rc_ev = json.loads((rcorig / "evidence/RC-W9.json").read_text(encoding="utf-8"))
        rc_ev["evidence_origin"] = "FIXTURE"
        write(rcorig / "evidence/RC-W9.json", json.dumps(rc_ev))
        rc_origin_code, rc_origin_out = run(
            [str(CHECKS / "release_check.py"), "verify", "--root", str(rcorig)])
        release_neg = {
            "rc_fixture_origin": (rc_origin_code != 0
                                  and "EVIDENCE_ORIGIN_NOT_PRODUCT" in rc_origin_out),
            "fixture_origin": (fixture_origin_code != 0
                               and "EVIDENCE_ORIGIN_NOT_PRODUCT" in fixture_origin_out),
            "cert_missing": "RELEASE_CERTIFICATION_MISSING" in release_mutate(cert_missing)[1],
            "cert_expired": "RELEASE_CERTIFICATION_EXPIRED" in release_mutate(cert_expired)[1],
            "cert_commit": "RELEASE_CERTIFICATION_COMMIT" in release_mutate(cert_commit)[1],
            "signoff": "signoff" in release_mutate(no_signoff)[1],
            "sod": "separation_of_duties" in release_mutate(no_sod)[1],
            "recent_auth": "older than 72h" in release_mutate(stale_auth)[1],
            "db_guard": "db_guard" in release_mutate(no_guard)[1],
            "auth_after": "granted after release" in release_mutate(auth_after)[1],
            "placeholder": "placeholder" in release_mutate(signoff_placeholder)[1],
            "same_reviewer": "approver equals reviewer" in release_mutate(same_reviewer)[1],
            "outside_evidence": "escapes the package root" in release_mutate(outside_evidence)[1],
            "smoke_fail": "RELEASE: stage verdict" in release_mutate(smoke_fail)[1],
        }

        sroot = Path(td) / "w9-scope"
        write_source_package(sroot, "TECH_DESIGN_ONLY")
        smap = json.loads((sroot / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
        smap["release_contract"] = {"producer_task": "T00", "order": ["T00"],
                                    "production_gate": "G-PROD",
                                    "artifact": {"path": "EXECUTION/RELEASE.json"},
                                    "authorization": {"required": True}}
        smap["provider_negatives_required"] = True
        smap["provider_contract"] = [{
            "provider_id": "pay", "implementation_task_id": "T00",
            "client_status": "REAL_CLIENT_IMPLEMENTED", "development_mode": "REAL_CLIENT",
            "credential_source": "USER_PROVIDED", "configuration_status": "CONFIGURED",
            "production_mode": "NOT_CONFIGURED", "runtime_fallback": "FAIL_CLOSED",
            "negative_case_ids": []}]
        write(sroot / "construction/PLAN_MAPPING.json",
              json.dumps(smap, ensure_ascii=False, indent=2) + chr(10))
        write_semantic_promotions(sroot)
        run([str(CHECKS / "build_plan.py"), "--root", str(sroot), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(sroot), "--write"])
        write(sroot / "state/STATE.json", json.dumps({"product_status": "COMPLETE"}))
        write(sroot / "EXECUTION/AUTHORIZATION.json", json.dumps({
            "schema_version": "1.0", "status": "GRANTED", "production_release": True,
            "scope": {"starts": ["START_00"]}}))
        s1, s1out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(sroot)])
        s1_codes = {str(f.get("code") or "") for f in json.loads(s1out).get("findings") or []}
        derived_codes = [c for c in s1_codes if c == "DERIVED_NOT_COVERED"]
        provider_missing = "PROVIDER_NEGATIVE_MISSING" in s1_codes
        registry = json.loads((sroot / "EXECUTION/SOURCE_REGISTRY.json").read_text(encoding="utf-8"))
        derived = [dim for dim, row in (registry.get("dimensions") or {}).items()
                   if isinstance(row, dict) and str(row.get("state") or "").upper() == "DERIVED"]
        write(sroot / "EXECUTION/DERIVED_REVIEWS.json", json.dumps({
            "schema_version": "1.0", "reviews": [
                {"dimension": dim, "verdict": "PASS", "reviewer": "fixture-reviewer",
                 "evidence_ref": "EXECUTION/DERIVED_REVIEWS.json"} for dim in derived]}))
        eff_path = sroot / "construction/effective-plan.json"
        eff_doc = json.loads(eff_path.read_text(encoding="utf-8"))
        for provider in eff_doc.get("provider_contract") or []:
            provider["negative_case_ids"] = ["A-T00-1"]
        write(eff_path, json.dumps(eff_doc, ensure_ascii=False, indent=2) + chr(10))
        provider_path = sroot / "EXECUTION/PROVIDER_CONTRACT.json"
        provider_doc = json.loads(provider_path.read_text(encoding="utf-8"))
        for provider in provider_doc.get("providers") or []:
            provider["negative_case_ids"] = ["A-T00-1"]
        write(provider_path, json.dumps(provider_doc, ensure_ascii=False, indent=2) + chr(10))
        acc_path = sroot / "EXECUTION/ACCEPTANCE.json"
        acc_doc = json.loads(acc_path.read_text(encoding="utf-8"))
        for gate in acc_doc.get("gates") or []:
            if str(gate.get("gate_id")) == "A-T00-1":
                gate["oracle"] = "unconfigured credentials fail closed"
        write(acc_path, json.dumps(acc_doc, ensure_ascii=False, indent=2) + chr(10))
        s2, s2out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(sroot)])
        s2_codes = {str(f.get("code") or "") for f in json.loads(s2out).get("findings") or []}
        scope_ok = (s1 != 0 and "CLAIM_SCOPE_VIOLATION" in s1_codes
                    and "RELEASE_REQUIRES_PRODUCT_SOURCE" in s1_codes
                    and derived_codes and "DERIVED_NOT_COVERED" not in s2_codes
                    and provider_missing and not any(c.startswith("PROVIDER_NEGATIVE_") for c in s2_codes))
        release_ok = (contract_ok and r0 == 0 and all(release_neg.values()) and scope_ok)
        results.append({"step": "release:live-template-scope",
                        "status": "PASS" if release_ok else "FAIL",
                        "detail": f"contract={contract_ok} positive={r0} neg={release_neg} "
                                  f"scope={s1}/{s2} s1={sorted(c for c in s1_codes if c.startswith(('PROVIDER','CLAIM','RELEASE','DERIVED')))} "
                                  f"s2={sorted(c for c in s2_codes if c.startswith(('PROVIDER','CLAIM','RELEASE','DERIVED')))}"})

        # C1/C2: capability decision and specialist reviews for UI/security/perf.
        croot = Path(td) / "c1-capability"
        write_source_package(croot, "PRD_ONLY")
        write(croot / "src/ui/checkout.ts", "export const checkout = true;\n")
        cmap = json.loads((croot / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
        cmap["tasks"][0].pop("capability_decision", None)
        cmap["tasks"][0].update({"route_ids": ["/checkout"],
                                 "affected_layers": ["api", "ui", "security"]})
        write(croot / "construction/PLAN_MAPPING.json",
              json.dumps(cmap, ensure_ascii=False, indent=2) + chr(10))
        write_semantic_promotions(croot)
        run([str(CHECKS / "build_plan.py"), "--root", str(croot), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(croot), "--write"])
        c0, c0out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(croot)])
        c0_codes = {str(f.get("code") or "") for f in json.loads(c0out).get("findings") or []}
        eff_path = croot / "construction/effective-plan.json"
        eff = json.loads(eff_path.read_text(encoding="utf-8"))
        task0 = next(t for t in eff["tasks"] if t["task_id"] == "T00")
        task0["capability_decision"] = {
            "applicability": "REQUIRED", "host_inventory": ["ui-consistency", "design-skills"],
            "candidates": [{"candidate_id": "ui-consistency", "source": "host",
                            "selected": True, "reason": "screen conventions"}],
            "decision": "ADOPTED", "reason": "use the host UI skill for page consistency",
            "adoption": {"artifact_path": "src/ui/checkout.ts",
                         "runtime_evidence": {"status": "PLANNED"}}}
        task0["specialist_review_plan"] = {"security": {
            "required": True, "reviewer_role": "SECURITY",
            "checklist": ["authorization", "replay", "secret handling", "fail closed"]}}
        task0["review_roles"] = ["SECURITY"]
        write(eff_path, json.dumps(eff, ensure_ascii=False, indent=2) + chr(10))
        c1, c1out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(croot)])
        c1_codes = {str(f.get("code") or "") for f in json.loads(c1out).get("findings") or []}
        # missing artifact
        task0["capability_decision"]["adoption"]["artifact_path"] = "src/missing-ui.ts"
        write(eff_path, json.dumps(eff, ensure_ascii=False, indent=2) + chr(10))
        c2, c2out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(croot)])
        c2_codes = {str(f.get("code") or "") for f in json.loads(c2out).get("findings") or []}
        # runtime unproven
        task0["capability_decision"]["adoption"]["artifact_path"] = "src/ui/checkout.ts"
        task0["capability_decision"]["adoption"]["runtime_evidence"] = {
            "status": "VERIFIED_IN_RUNTIME", "case_id": "", "run_id": "", "evidence_ref": ""}
        write(eff_path, json.dumps(eff, ensure_ascii=False, indent=2) + chr(10))
        c3, c3out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(croot)])
        c3_codes = {str(f.get("code") or "") for f in json.loads(c3out).get("findings") or []}
        # specialist role missing
        task0["capability_decision"]["adoption"]["runtime_evidence"] = {"status": "PLANNED"}
        task0["review_roles"] = []
        write(eff_path, json.dumps(eff, ensure_ascii=False, indent=2) + chr(10))
        c4, c4out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(croot)])
        c4_codes = {str(f.get("code") or "") for f in json.loads(c4out).get("findings") or []}
        cap_ok = ("CAPABILITY_DECISION_MISSING" in c0_codes
                  and "EFFECTIVE_CONTENT_DRIFT" in c1_codes
                  and not any(code.startswith(("CAPABILITY_DECISION", "CAPABILITY_ARTIFACT",
                                               "CAPABILITY_RUNTIME", "CAPABILITY_BLOCKED",
                                               "SPECIALIST_")) for code in c1_codes)
                  and "CAPABILITY_ARTIFACT_MISSING" in c2_codes
                  and "CAPABILITY_RUNTIME_UNPROVEN" in c3_codes
                  and "SPECIALIST_REVIEW_ROLE_MISSING" in c4_codes)
        results.append({"step": "capability:decision-specialist-review",
                        "status": "PASS" if cap_ok else "FAIL",
                        "detail": f"base={c0} clean={c1} artifact={c2} runtime={c3} role={c4}"})

        # Host evidence: a real command is executed and its output/artifacts are
        # hashed; a hand-written declaration is rejected under strict policy.
        he = Path(td) / "host-evidence"
        cmd = "python3 -c \"print('ok')\""
        write(he / "EXECUTION/ACCEPTANCE.json", json.dumps({"gates": [{
            "gate_id": "A-HE", "task_id": "T00", "layer": "TASK_FOCUSED",
            "command": cmd, "oracle": "ok", "required_artifacts": ["junit"]}]}) + chr(10))
        write(he / "evidence/ok.xml", "<testsuite/>" + chr(10))
        hecode, heout = run([str(CHECKS / "onepack.py"), "evidence", "run", "--root", str(he),
                             "--task", "T00", "--case", "A-HE", "--command", cmd,
                             "--artifact", "evidence/ok.xml", "--candidate", "sha256:test",
                             "--write"])
        try:
            herec = json.loads(heout)
        except Exception:
            herec = {}
        sys.path.insert(0, str(CHECKS))
        import evidence_check as _ev
        strict_errors = _ev.validate_records([herec], he, strict=True) if herec else ["no record"]
        forged = dict(herec) if herec else {}
        forged.update({"evidence_level": "DECLARED", "invocation_id": None,
                       "command": "true", "command_sha256": None})
        forged_errors = _ev.validate_records([forged], he, strict=True) if forged else ["no record"]
        host_ok = (hecode == 0 and herec.get("evidence_level") == "HOST_VERIFIED"
                   and herec.get("result") == "PASS" and not strict_errors
                   and bool(forged_errors))
        results.append({"step": "host-evidence:strict-capture",
                        "status": "PASS" if host_ok else "FAIL",
                        "detail": f"rc={hecode} level={herec.get('evidence_level')} "
                                  f"strict={strict_errors[:2]} forged={forged_errors[:2]}"})

        # Release hygiene: the template manifest must match the shipped bytes.
        mcode, mout = run([str(CHECKS / "build_manifest.py"), "--root", str(CHECKS.parent), "--check"])
        results.append({"step": "template-manifest",
                        "status": "PASS" if mcode == 0 and "PASS" in mout else "FAIL",
                        "detail": mout.strip()[:300]})
        v6_schemas = ("source-registry-v6", "source-index", "intake-round",
                      "intake-review", "draft", "missing-semantic-inputs",
                      "round-ledger", "start-packet", "source-conversion")
        v6_errors = []
        for name in v6_schemas:
            path = SCHEMAS / f"{name}.schema.json"
            if not path.is_file():
                v6_errors.append(f"missing {path.name}")
                continue
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(doc, dict) or not doc.get("$id"):
                    v6_errors.append(f"invalid {path.name}")
            except Exception as exc:
                v6_errors.append(f"{path.name}: {exc}")
        results.append({"step": "schema:v6",
                        "status": "PASS" if not v6_errors else "FAIL",
                        "detail": f"schemas={len(v6_schemas)} errors={v6_errors[:3]}"})

        # Anti-mechanical domain gate: 4 Tasks with 4 identical entities,
        # 4 shell operations and 5 identical acceptance cases must fail.
        with tempfile.TemporaryDirectory() as mech_td:
            mech = Path(mech_td) / "mechanical"
            mech.mkdir()
            _audit_domains._minimal_root(mech)
            pack = mech / "CURRENT_SPEC/domains/D1"
            manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
            manifest["tasks"] = [{"task_id": f"T{i}"} for i in range(1, 5)]
            manifest["coverage"] = {"per_task": {f"T{i}": ["S1"] for i in range(1, 5)}}
            write(pack / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
            write(pack / "entities.json", json.dumps({"entities": [
                {"entity_id": f"E{i}", "fields": ["id", "status", "version", "owner_scope", "updated_at"]}
                for i in range(1, 5)]}, ensure_ascii=False, indent=2) + "\n")
            write(pack / "acceptance.json", json.dumps({"schema_version": "1.0", "domain_id": "D1", "cases": [
                {"case_id": f"A-T{i}-1", "task_id": f"T{i}", "statement_ids": ["S1"],
                 "positive": ["the same template succeeds"], "negative": ["the same template fails"],
                 "readback": ["the same template reads back"], "test_owner": "D1"}
                for i in range(1, 6)]}, ensure_ascii=False, indent=2) + "\n")
            ops = {"openapi": "3.1.0", "info": {"title": "D1", "version": "1"}, "paths": {}}
            for i in range(1, 5):
                ops["paths"][f"/v1/d1/t-d1-0{i}/execute"] = {"post": {
                    "operationId": f"d1.t-d1-0{i}.execute", "x-owner-task": f"T{i}",
                    "x-permission": f"d1.t-d1-0{i}.execute", "x-idempotency": {"required": True},
                    "x-effect": "WRITE", "x-source-statements": ["S1"],
                    "responses": {"200": {"description": "ok"}}}}
            write(pack / "openapi.yaml", json.dumps(ops, ensure_ascii=False, indent=2) + "\n")
            out = _audit_domains.run(mech, no_legacy=True)
            codes = {f.get("code") for f in out.get("findings", [])}
            required = {"DOMAIN_ENTITY_PER_TASK", "DOMAIN_ACCEPTANCE_TEMPLATE", "DOMAIN_API_TASK_SHELL"}
            results.append({"step": "semantic-gate:template-negative",
                            "status": "PASS" if required <= codes else "FAIL",
                            "detail": json.dumps(sorted(required & codes))})

        # A commerce package without MODEL/ must fail closed.
        modelneg = Path(td) / "model-missing"
        modelneg.mkdir()
        make_chain_package(modelneg)
        run([str(CHECKS / "build_onepack.py"), "--root", str(modelneg), "--write"])
        eff = json.loads((modelneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        eff["profile"] = "commerce"
        eff["hardening"] = True
        (modelneg / "construction/effective-plan.json").write_text(
            json.dumps(eff, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(modelneg)])
        results.append({"step": "model-gate:missing-negative",
                        "status": "PASS" if has_finding(out, "MODEL_MISSING", "P1") else "FAIL",
                        "detail": out[:300]})

        # chain
        chain = [
            # Integrator must write registry/traceability BEFORE the gate digest is frozen.
            ("integrate", [str(CHECKS / "integrate_domains.py"), "--root", str(root)]),
            ("identity", [str(CHECKS / "refresh_identity.py"), "--root", str(root), "--write"]),
            ("audit-gate", [str(CHECKS / "audit_domains.py"), "--root", str(root), "--write", "--no-legacy", "--deep"]),
            ("lint", [str(CHECKS / "lint_domains.py"), "--root", str(root), "--check", "all",
                      "--strict-ownership", "--strict-acceptance", "--strict-permissions", "--strict-state", "--write"]),
            ("status", [str(CHECKS / "update_status.py"), "--root", str(root)]),
            ("manifest", [str(CHECKS / "build_manifest.py"), "--root", str(root)]),
            ("views", [str(CHECKS / "build_views.py"), "--root", str(root)]),
        ]
        for name, cmd in chain:
            code, out = run(cmd)
            results.append({"step": name, "status": "PASS" if code == 0 else "FAIL", "detail": out.strip()[:500]})

        # verify outputs
        gate = json.loads((root / "EXECUTION/DOMAIN_GATE.json").read_text(encoding="utf-8"))
        results.append({"step": "gate:no-p1", "status": "PASS" if (gate.get("finding_counts", {}).get("P1", 1) == 0) else "FAIL",
                        "detail": json.dumps(gate.get("finding_counts"))})
        lint = json.loads((root / "EXECUTION/DOMAIN_LINT.json").read_text(encoding="utf-8"))
        results.append({"step": "lint:no-p1", "status": "PASS" if (lint.get("finding_counts", {}).get("P1", 1) == 0) else "FAIL",
                        "detail": json.dumps(lint.get("finding_counts"))})
        for name, cmd in [("identity-check", [str(CHECKS / "refresh_identity.py"), "--root", str(root), "--check"]),
                          ("status-check", [str(CHECKS / "update_status.py"), "--root", str(root), "--check"]),
                          ("manifest-check", [str(CHECKS / "build_manifest.py"), "--root", str(root), "--check"]),
                          ("views-check", [str(CHECKS / "build_views.py"), "--root", str(root), "--check"])]:
            code, out = run(cmd)
            results.append({"step": name, "status": "PASS" if code == 0 else "FAIL", "detail": out.strip()[:300]})

        # P2 negative: a write without x-write-authority must fail the deep gate
        neg = Path(td) / "neg"
        shutil.copytree(root, neg)
        op = neg / "CURRENT_SPEC/domains/D1/openapi.yaml"
        op.write_text(op.read_text(encoding="utf-8").replace("      x-write-authority: f1\n", ""), encoding="utf-8")
        code, out = run([str(CHECKS / "audit_domains.py"), "--root", str(neg), "--no-legacy", "--deep"])
        results.append({"step": "negative:deep-gate", "status": "PASS" if code != 0 else "FAIL",
                        "detail": out.strip()[:300]})

    # Chain completeness: the canonical builder must produce a package that
    # onepack can prove executable, and a broken START membership must fail.
    with tempfile.TemporaryDirectory() as td:
        chain = Path(td) / "chain"
        chain.mkdir()
        make_chain_package(chain)
        for name, cmd in [
            ("chain-build", [str(CHECKS / "build_onepack.py"), "--root", str(chain), "--write"]),
            ("chain-check", [str(CHECKS / "onepack.py"), "verify", "--root", str(chain)]),
            ("chain-status", [str(CHECKS / "onepack.py"), "status", "--root", str(chain)]),
            ("chain-start", [str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(chain)]),
            ("chain-dispatch", [str(CHECKS / "onepack.py"), "dispatch", "START_01", "--root", str(chain), "--force"]),
            ("chain-idempotent", [str(CHECKS / "build_onepack.py"), "--root", str(chain), "--check"]),
            ("chain-local-runner", [str(chain / "scripts/onepack.py"), "verify", "--root", str(chain)]),
        ]:
            code, out = run(cmd)
            stage_fields_ok = True
            if name == "chain-build" and code == 0:
                try:
                    _built_eff = json.loads((chain / "construction/effective-plan.json").read_text(encoding="utf-8"))
                    stage_fields_ok = all(
                        str(x.get("stage_review_mode") or "") == "REUSE_VALID_TASK_REVIEWS"
                        for x in (_built_eff.get("starts") or []) if isinstance(x, dict))
                except Exception:
                    stage_fields_ok = False
            results.append({"step": name,
                            "status": "PASS" if code == 0 and stage_fields_ok else "FAIL",
                            "detail": (out.strip()[:500] if stage_fields_ok
                                       else "effective-plan dropped stage_review_mode")})
            if name == "chain-build" and code == 0:
                write_legacy_approval(chain)
                audit_code = refresh_team_audit(chain)
                results.append({"step": "team-audit-after-build",
                                "status": "PASS" if audit_code == 0 else "FAIL",
                                "detail": "independent fixture receipts" if audit_code == 0 else "team audit failed"})
                packets = sorted((chain / "EXECUTION/AUDIT_PACKETS").glob("*.md"))
                packet_ok = bool(packets) and "plan_digest" in packets[0].read_text(encoding="utf-8")
                results.append({"step": "team-audit:packet-digest",
                                "status": "PASS" if packet_ok else "FAIL",
                                "detail": packets[0].name if packets else "no packet"})
                write_cognition_receipt(chain, "START_00")
                entry_ok = all((chain / n).is_file() for n in ("AGENTS.md", "CLAUDE.md", "SPEC_POINTER.json"))
                results.append({"step": "package-entry:generated",
                                "status": "PASS" if entry_ok else "FAIL",
                                "detail": "AGENTS/CLAUDE/SPEC_POINTER"})
        # Execution coordinator: admit -> freeze -> A/B -> commit -> close.
        def run_pkg(name):
            path = Path(td) / name
            shutil.copytree(chain, path)
            prepare_run_package(path)
            return path

        def committed_pkg(name):
            """A run package through begin/freeze/A-B/commit, ready for evidence."""
            path = run_pkg(name)
            run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(path), "--write"])
            write(path / "src/bootstrap/README.md", "# bootstrap\n")
            write(path / "src/auth/auth.ts", "export const token = 'fixture';\n")
            run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(path), "--write"])
            for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
                run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(path),
                     "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                     "--host-call-ref", f"host-{role}", "--write"])
            subprocess.run(["git", "add", "-A"], cwd=path, capture_output=True)
            subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                            "commit", "-m", "implementation"], cwd=path, capture_output=True)
            sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=path, text=True,
                                 capture_output=True).stdout.strip()
            run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(path), "--sha", sha, "--write"])
            return path

        rp = run_pkg("run-positive")
        code, out = run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00",
                         "--root", str(rp), "--write"])
        begin_ok = code == 0 and '"status": "ADMITTED"' in out
        write(rp / "src/bootstrap/README.md", "# bootstrap\n")
        write(rp / "src/auth/auth.ts", "export const token = 'fixture';\n")
        code, out = run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rp), "--write"])
        freeze_ok = code == 0 and '"status": "FROZEN"' in out
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rp),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                 "--host-call-ref", f"host-{role}", "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rp, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "implementation"], cwd=rp, capture_output=True)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rp, text=True,
                             capture_output=True).stdout.strip()
        code, out = run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rp),
                         "--sha", sha, "--write"])
        commit_ok = code == 0 and '"status": "COMMITTED"' in out
        code, out, _close_outputs = close_run_with_evidence(rp)
        close_ok = (code == 0 and '"status": "CLOSED"' in out
                    and '"closure_basis": "EXECUTION_EVIDENCE"' in out)
        recode, reout = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rp), "--write"])
        results.append({"step": "run:close-idempotent",
                        "status": "PASS" if recode == 0 and '"status": "CLOSED"' in reout else "FAIL",
                        "detail": reout[:300]})
        vcode, vout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rp)])
        state = json.loads((rp / "state/STATE.json").read_text(encoding="utf-8"))
        results.append({"step": "run:lifecycle",
                        "status": "PASS" if begin_ok and freeze_ok and commit_ok and close_ok
                                  and vcode == 0 and state.get("current_start") == "START_01" else "FAIL",
                        "detail": (out[:180] + " | " + vout[:180])})

        # The generated package's own scripts/ runner must support the same
        # evidence-bound lifecycle (runtime binding + imports).
        rl = run_pkg("run-local-runner")
        lop = rl / "scripts/onepack.py"

        def local_run(*args):
            return run([str(lop), *args, "--root", str(rl)])

        local_codes = []
        local_codes.append(local_run("run", "begin", "--start", "START_00", "--write")[0])
        write(rl / "src/bootstrap/README.md", "# bootstrap\n")
        write(rl / "src/auth/auth.ts", "export const token = 'fixture';\n")
        local_codes.append(local_run("run", "freeze", "--write")[0])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            local_codes.append(local_run("run", "review", "--role", role, "--verdict", "PASS",
                                         "--reviewer", reviewer, "--host-call-ref", f"host-{role}",
                                         "--write")[0])
        subprocess.run(["git", "add", "-A"], cwd=rl, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "implementation"], cwd=rl, capture_output=True)
        sha_l = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rl, text=True,
                               capture_output=True).stdout.strip()
        local_codes.append(local_run("run", "commit", "--sha", sha_l, "--write")[0])
        write_evidence_plane(rl)
        for tid in ("T00", "T01"):
            local_codes.append(local_run("run", "task-done", "--task", tid, "--write")[0])
        lcode, lout = local_run("run", "close", "--write")
        lvcode, _ = local_run("verify")
        results.append({"step": "run:local-runner-lifecycle",
                        "status": "PASS" if lcode == 0 and all(c == 0 for c in local_codes)
                                  and lvcode == 0 and '"status": "CLOSED"' in lout else "FAIL",
                        "detail": lout[:300]})

        # R6 Task-first lifecycle: per-Task commit, evidence before commit,
        # Task A/B, dependency order, START integration close.
        tf = Path(td) / "task-first-lifecycle"
        shutil.copytree(chain, tf)
        prepare_run_package(tf)
        adm_base = Path(td) / "task-first-adm-base"
        shutil.copytree(tf, adm_base)
        sys.path.insert(0, str(CHECKS))
        import onepack as _onepack

        def tfr(*args):
            return run([str(CHECKS / "onepack.py"), *args, "--root", str(tf)])

        def prep_task(tid, path, content):
            begin_code, begin_out = tfr("run", "task-begin", "--task", tid, "--write")
            write(tf / path, content)
            freeze = tfr("run", "task-freeze", "--task", tid, "--write")[0]
            return begin_code, freeze, begin_out

        def task_reviews(tid):
            codes = []
            for role, reviewer in (("A", f"task-a-{tid}"), ("B", f"task-b-{tid}")):
                codes.append(tfr("run", "task-review", "--task", tid, "--role", role,
                                 "--verdict", "PASS", "--reviewer", reviewer,
                                 "--summary", f"{role} reviewed {tid} against the frozen candidate",
                                 "--host-call-ref", f"host-{role}-{tid}", "--write")[0])
            return codes

        def task_commit(tid, message):
            pre = tfr("run", "task-precommit", "--task", tid, "--write")
            if pre[0] != 0:
                return 1, pre[1]
            subprocess.run(["git", "add", "-A"], cwd=tf, capture_output=True)
            subprocess.run(["git", "-c", "user.email=fixture@example.invalid",
                            "-c", "user.name=fixture", "commit", "-m", message],
                           cwd=tf, capture_output=True)
            sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tf, text=True,
                                 capture_output=True).stdout.strip()
            return sha, tfr("run", "task-commit", "--task", tid, "--sha", sha, "--write")

        def run_at(root, *args):
            return run([str(CHECKS / "onepack.py"), *args, "--root", str(root)])

        def widen_chain_auth(root):
            auth = json.loads((root / "EXECUTION/AUTHORIZATION.json").read_text(encoding="utf-8"))
            auth.setdefault("scope", {})["starts"] = ["START_00", "START_01"]
            write(root / "EXECUTION/AUTHORIZATION.json", json.dumps(auth, ensure_ascii=False, indent=2) + chr(10))

        def armed(name):
            dest = Path(td) / name
            shutil.copytree(adm_base, dest)
            widen_chain_auth(dest)
            run_at(dest, "run", "task-begin", "--task", "T00", "--write")
            write(dest / "src/bootstrap/README.md", "# bootstrap\n")
            run_at(dest, "run", "task-freeze", "--task", "T00", "--write")
            return dest

        adm_checks = {}
        pa = Path(td) / "task-adm-paused-begin"
        shutil.copytree(adm_base, pa)
        widen_chain_auth(pa)
        run_at(pa, "run", "task-begin", "--task", "T00", "--write")
        write_chain_state(pa, status="PAUSED")
        adm_checks["paused-freeze"] = run_at(pa, "run", "task-freeze", "--task", "T00", "--write")
        pf = armed("task-adm-paused-review")
        write_chain_state(pf, status="PAUSED")
        adm_checks["paused-review"] = run_at(pf, "run", "task-review", "--task", "T00",
                                             "--role", "A", "--verdict", "PASS",
                                             "--reviewer", "adm-a", "--summary", "blocked",
                                             "--host-call-ref", "host-adm-a", "--write")
        write(pf / "evidence/T00/A-T00-1/junit", "ok\n")
        adm_checks["paused-evidence"] = run_at(
            pf, "evidence", "run", "--task", "T00", "--case", "A-T00-1",
            "--command", "python3 -c \"print('ok')\"",
            "--artifact", "evidence/T00/A-T00-1/junit", "--candidate", "sha256:blocked", "--write")
        st = armed("task-adm-stopped-review")
        write_chain_state(st, status="STOPPED")
        adm_checks["stopped-review"] = run_at(st, "run", "task-review", "--task", "T00",
                                              "--role", "A", "--verdict", "PASS",
                                              "--reviewer", "adm-a", "--summary", "blocked",
                                              "--host-call-ref", "host-adm-a", "--write")
        dl = armed("task-adm-deadline")
        write_chain_plan(dl, deadline="2000-01-01T00:00:00Z")
        write_chain_state(dl, status="RUNNING")
        adm_checks["deadline"] = run_at(dl, "run", "task-review", "--task", "T00",
                                        "--role", "A", "--verdict", "PASS",
                                        "--reviewer", "adm-a", "--summary", "blocked",
                                        "--host-call-ref", "host-adm-a", "--write")
        np = armed("task-adm-no-plan")
        write_chain_state(np, status="RUNNING")
        adm_checks["no-plan"] = run_at(np, "run", "task-review", "--task", "T00",
                                       "--role", "A", "--verdict", "PASS",
                                       "--reviewer", "adm-a", "--summary", "blocked",
                                       "--host-call-ref", "host-adm-a", "--write")
        bg = armed("task-adm-budget")
        write_chain_plan(bg, max_starts=1)
        write_chain_state(bg, status="RUNNING", completed=["START_00"])
        write(bg / "EXECUTION/CHAIN_RUNS/START_00.json", "{}\n")
        adm_checks["budget"] = run_at(bg, "run", "task-review", "--task", "T00",
                                      "--role", "A", "--verdict", "PASS",
                                      "--reviewer", "adm-a", "--summary", "blocked",
                                      "--host-call-ref", "host-adm-a", "--write")
        tam = armed("task-adm-tampered")
        write_chain_plan(tam)
        write_chain_state(tam, status="RUNNING", completed=5)
        adm_checks["tampered"] = run_at(tam, "run", "task-review", "--task", "T00",
                                        "--role", "A", "--verdict", "PASS",
                                        "--reviewer", "adm-a", "--summary", "blocked",
                                        "--host-call-ref", "host-adm-a", "--write")
        dft = armed("task-adm-draft-plan")
        write_chain_plan(dft, status="DRAFT")
        write_chain_state(dft, status="RUNNING")
        adm_checks["draft-plan"] = run_at(dft, "run", "task-review", "--task", "T00",
                                          "--role", "A", "--verdict", "PASS",
                                          "--reviewer", "adm-a", "--summary", "blocked",
                                          "--host-call-ref", "host-adm-a", "--write")
        missing_state = armed("task-adm-missing-state")
        write_chain_plan(missing_state)
        adm_checks["missing-state"] = run_at(missing_state, "run", "task-review", "--task", "T00",
                                             "--role", "A", "--verdict", "PASS",
                                             "--reviewer", "adm-a", "--summary", "blocked",
                                             "--host-call-ref", "host-adm-a", "--write")
        bogus_state = armed("task-adm-bogus-state")
        write_chain_plan(bogus_state)
        write_chain_state(bogus_state, status="BOGUS")
        adm_checks["bogus-state"] = run_at(bogus_state, "run", "task-review", "--task", "T00",
                                           "--role", "A", "--verdict", "PASS",
                                           "--reviewer", "adm-a", "--summary", "blocked",
                                           "--host-call-ref", "host-adm-a", "--write")
        changed_plan = armed("task-adm-plan-changed")
        write_chain_plan(changed_plan)
        write_chain_state(changed_plan, status="RUNNING")
        write_chain_plan(changed_plan, deadline="2099-01-01T00:00:00Z")
        adm_checks["plan-changed"] = run_at(changed_plan, "run", "task-review", "--task", "T00",
                                            "--role", "A", "--verdict", "PASS",
                                            "--reviewer", "adm-a", "--summary", "blocked",
                                            "--host-call-ref", "host-adm-a", "--write")
        no_run_paused = Path(td) / "task-adm-no-run-paused"
        shutil.copytree(adm_base, no_run_paused)
        widen_chain_auth(no_run_paused)
        write_chain_plan(no_run_paused)
        write_chain_state(no_run_paused, status="PAUSED")
        write(no_run_paused / "evidence/T00/A-T00-1/junit", "ok\n")
        adm_checks["paused-evidence-no-run"] = run_at(
            no_run_paused, "evidence", "run", "--task", "T00", "--case", "A-T00-1",
            "--command", "python3 -c \"print('ok')\"",
            "--artifact", "evidence/T00/A-T00-1/junit", "--candidate", "sha256:blocked", "--write")
        expected_adm = {
            "paused-freeze": "CHAIN_PAUSED", "paused-review": "CHAIN_PAUSED",
            "paused-evidence": "CHAIN_PAUSED", "stopped-review": "CHAIN_STOPPED",
            "deadline": "CHAIN_DEADLINE", "no-plan": "CHAIN_PLAN_MISSING",
            "budget": "CHAIN_BUDGET_EXCEEDED", "tampered": "CHAIN_STATE_INVALID",
            "draft-plan": "CHAIN_PLAN_NOT_APPROVED",
            "missing-state": "CHAIN_STATE_MISSING", "bogus-state": "CHAIN_STATE_INVALID",
            "plan-changed": "CHAIN_PLAN_CHANGED", "paused-evidence-no-run": "CHAIN_PAUSED",
        }
        adm_ok = all(adm_checks[k][0] != 0 and expected_adm[k] in adm_checks[k][1]
                     for k in expected_adm)
        results.append({"step": "chain:task-first-admission",
                        "status": "PASS" if adm_ok else "FAIL",
                        "detail": {k: (v[0], v[1][:250]) for k, v in adm_checks.items()}})

        pre_begin = Path(td) / "task-first-pre-begin-evidence"
        shutil.copytree(adm_base, pre_begin)
        widen_chain_auth(pre_begin)
        write(pre_begin / "evidence/T00/A-T00-1/junit", "ok\n")
        _pre_begin_candidate = _onepack.OnePack(pre_begin).candidate_manifest()["digest"]
        pre_begin_code, pre_begin_out = run_at(
            pre_begin, "evidence", "run", "--task", "T00", "--case", "A-T00-1",
            "--command", "python3 -c \"print('ok')\"",
            "--artifact", "evidence/T00/A-T00-1/junit",
            "--candidate", _pre_begin_candidate, "--write")
        pre_begin_rejected = (pre_begin_code != 0
                              and "EVIDENCE_TASK_RUN_MISSING" in pre_begin_out)
        early = Path(td) / "task-first-pre-freeze-evidence"
        shutil.copytree(adm_base, early)
        widen_chain_auth(early)
        run_at(early, "run", "task-begin", "--task", "T00", "--write")
        write(early / "evidence/T00/A-T00-1/junit", "ok\n")
        _early_candidate = _onepack.OnePack(early).candidate_manifest()["digest"]
        pre_freeze_code, pre_freeze_out = run_at(
            early, "evidence", "run", "--task", "T00", "--case", "A-T00-1",
            "--command", "python3 -c \"print('ok')\"",
            "--artifact", "evidence/T00/A-T00-1/junit",
            "--candidate", _early_candidate, "--tdd",
            "--equivalent-reason", "fixture pre-freeze probe",
            "--equivalent-reviewer", "pre-freeze-reviewer",
            "--host-call-ref", "host-pre-freeze", "--write")
        pre_freeze_rejected = (pre_freeze_code != 0
                               and "EVIDENCE_TASK_NOT_FROZEN" in pre_freeze_out)
        b0, f0, b0_out = prep_task("T00", "src/bootstrap/README.md", "# bootstrap\n")
        equiv_neg = Path(td) / "task-first-equivalent-live"
        shutil.copytree(tf, equiv_neg)
        _eq_doc = json.loads((equiv_neg / "state/TASK_RUNS/T00.json").read_text(encoding="utf-8"))
        _eq_candidate = str(_eq_doc["candidate"]["digest"])
        write(equiv_neg / "src/bootstrap/README.md", "# wrong worktree\n")
        write(equiv_neg / "evidence/T00/A-T00-1/junit", "ok\n")
        _eq_acc = json.loads((equiv_neg / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        _eq_cmd = next((str(g.get("command")) for g in _eq_acc.get("gates") or []
                        if isinstance(g, dict) and str(g.get("gate_id") or g.get("acceptance_id")) == "A-T00-1"), "")
        eq_code, eq_out = run([str(CHECKS / "onepack.py"), "evidence", "run", "--root", str(equiv_neg),
                               "--task", "T00", "--case", "A-T00-1", "--command", _eq_cmd,
                               "--artifact", "evidence/T00/A-T00-1/junit",
                               "--candidate", _eq_candidate, "--tdd",
                               "--equivalent-reason", "fixture non-behavior Task",
                               "--equivalent-reviewer", "equivalent-reviewer-T00",
                               "--host-call-ref", "host-equivalent-T00", "--write"])
        equiv_rejected = eq_code != 0 and "TDD_CANDIDATE_NOT_FROZEN" in eq_out
        dep_code, dep_out = tfr("run", "task-begin", "--task", "T01", "--write")
        dependency_rejected = dep_code != 0 and "TASK_DEPENDENCY_NOT_DONE" in dep_out
        # Replace fixture commands with a runnable host command for the CLI path.
        acc_path = tf / "EXECUTION/ACCEPTANCE.json"
        acc_doc = json.loads(acc_path.read_text(encoding="utf-8"))
        real_cmd = "python3 -c \"print('ok')\""
        for gate in acc_doc.get("gates") or []:
            if isinstance(gate, dict):
                gate["command"] = real_cmd
        write(acc_path, json.dumps(acc_doc, ensure_ascii=False, indent=2) + chr(10))

        def cli_evidence(tid, tdd=False):
            run_path = tf / "state/TASK_RUNS" / f"{tid}.json"
            if not run_path.is_file():
                return
            run_doc = json.loads(run_path.read_text(encoding="utf-8"))
            candidate = str(run_doc["candidate"]["digest"])
            task = next(t for t in json.loads((tf / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))["tasks"]
                        if str(t.get("task_id")) == tid)
            aids = [str(x) for x in task.get("acceptance_ids") or []]
            for index, aid in enumerate(aids):
                art = f"evidence/{tid}/{aid}/junit"
                write(tf / art, "ok\n")
                cmd = [str(CHECKS / "onepack.py"), "evidence", "run", "--root", str(tf),
                       "--task", tid, "--case", aid, "--command", real_cmd,
                       "--artifact", art, "--candidate", candidate, "--write"]
                if tdd and index == 0:
                    cmd += ["--tdd", "--equivalent-reason", "fixture non-behavior Task",
                            "--equivalent-reviewer", f"equivalent-reviewer-{tid}",
                            "--host-call-ref", f"host-equivalent-{tid}"]
                run(cmd)

        head_before = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tf, text=True,
                                     capture_output=True).stdout.strip()
        sha0, before = task_commit("T00", "T00")
        head_after = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tf, text=True,
                                    capture_output=True).stdout.strip()
        commit_before_evidence_rejected = before[0] != 0 and head_before == head_after
        cli_evidence("T00", tdd=True)
        review_codes = task_reviews("T00")
        rv_base = Path(td) / "task-first-review-receipt"
        shutil.copytree(tf, rv_base)
        sys.path.insert(0, str(CHECKS))
        import onepack as _onepack
        rv_doc = json.loads((rv_base / "EXECUTION/REVIEW_RECEIPTS.json").read_text(encoding="utf-8"))
        rv_doc["tasks"] = [r for r in rv_doc.get("tasks") or []
                           if isinstance(r, dict) and str(r.get("task_id")) != "T00"]
        write(rv_base / "EXECUTION/REVIEW_RECEIPTS.json", json.dumps(rv_doc, ensure_ascii=False, indent=2) + chr(10))
        _rv_op = _onepack.OnePack(rv_base)
        _rv_run = _rv_op.load_task_run("T00")
        missing_problem = _rv_op._persisted_review_problem("T00", _rv_run) or ""
        rv_flip = Path(td) / "task-first-review-flip"
        shutil.copytree(tf, rv_flip)
        rv_doc = json.loads((rv_flip / "EXECUTION/REVIEW_RECEIPTS.json").read_text(encoding="utf-8"))
        for row in rv_doc.get("tasks") or []:
            if isinstance(row, dict) and str(row.get("task_id")) == "T00":
                for review in row.get("reviews") or []:
                    review["verdict"] = "REJECT"
        write(rv_flip / "EXECUTION/REVIEW_RECEIPTS.json", json.dumps(rv_doc, ensure_ascii=False, indent=2) + chr(10))
        _rv_flip_op = _onepack.OnePack(rv_flip)
        flip_problem = _rv_flip_op._persisted_review_problem("T00", _rv_flip_op.load_task_run("T00")) or ""
        receipt_guard = ("TASK_REVIEW_RECEIPT_MISSING" in missing_problem
                         and "TASK_REVIEW_RECEIPT_MISMATCH" in flip_problem)
        write(tf / "src/bootstrap/extra.ts", "export const extra = true;\n")
        extra_code, extra_out = task_commit("T00", "extra")
        extra_rejected = extra_code != 0 and (
            "TASK_COMMIT_CANDIDATE_SET" in extra_out
            or "TASK_PRECOMMIT_CANDIDATE_SET" in extra_out
            or "TASK_PRECOMMIT_CANDIDATE_CHANGED" in extra_out)
        (tf / "src/bootstrap/extra.ts").unlink()
        subprocess.run(["git", "add", "-A"], cwd=tf, capture_output=True)
        sha0b, after = task_commit("T00", "T00 evidence")
        # The second commit changes the candidate after freeze; re-freeze is the
        # correct flow. For the fixture, write evidence before the only commit.
        if after[0] != 0:
            # Reset to the frozen state and take one clean commit with evidence.
            pass
        t00_done = tfr("run", "task-done", "--task", "T00", "--write")
        b1, f1, b1_out = prep_task("T01", "src/auth/auth.ts", "export const token = 'fixture';\n")
        cli_evidence("T01", tdd=True)
        review_codes += task_reviews("T01")
        sha1, c1 = task_commit("T01", "T01")
        t01_done = tfr("run", "task-done", "--task", "T01", "--write")
        # START integration evidence through the shipped CLI on the final Git tree.
        final_candidate = subprocess.run(["git", "rev-parse", "HEAD^{tree}"], cwd=tf,
                                         text=True, capture_output=True).stdout.strip()
        starts_path = tf / "EXECUTION/STARTS.json"
        starts_doc = json.loads(starts_path.read_text(encoding="utf-8"))
        start_row = next(s for s in starts_doc["starts"] if s.get("start_id") == "START_00")
        int_id = str(start_row.get("integration_acceptance_id") or "")
        int_art = "evidence/START_00/integration/junit"
        int_trace = "evidence/START_00/integration/trace"
        write(tf / int_art, "ok\n")
        write(tf / int_trace, "ok\n")
        run([str(CHECKS / "onepack.py"), "evidence", "run", "--root", str(tf),
             "--task", "T00", "--case", int_id, "--command", real_cmd,
             "--artifact", int_art, "--artifact", int_trace,
             "--candidate", final_candidate, "--write"])
        start_row["case_run_refs"] = [f"EV-{int_id}"]
        write(starts_path, json.dumps(starts_doc, ensure_ascii=False, indent=2) + chr(10))
        # Stage review is selected by declared integration risk. The fixture
        # overrides only the in-memory plan-start view so it does not dirty the
        # frozen candidate; the close code path and gate are the shipped ones.
        def _high_plan_start(op):
            original = op._plan_start
            def high(sid):
                plan_start, members = original(sid)
                if isinstance(plan_start, dict):
                    plan_start = dict(plan_start)
                    plan_start["stage_review_mode"] = "STAGE_AB_REQUIRED"
                return plan_start, members
            return high
        stage_neg = Path(td) / "task-first-stage-review-required"
        shutil.copytree(tf, stage_neg)
        _stage_neg_op = _onepack.OnePack(stage_neg)
        _stage_neg_op._plan_start = _high_plan_start(_stage_neg_op)
        stage_neg_result, stage_neg_errs = _stage_neg_op.run_task_close("START_00", write=False)
        stage_mode_rejected = (stage_neg_result is None
                               and any("STAGE_AB_REQUIRED" in str(e) for e in stage_neg_errs))
        stage_ok = Path(td) / "task-first-stage-review-ok"
        shutil.copytree(stage_neg, stage_ok)
        _stage_ok_op = _onepack.OnePack(stage_ok)
        _stage_ok_op._plan_start = _high_plan_start(_stage_ok_op)
        for role, reviewer in (("A", "stage-a"), ("B", "stage-b")):
            _stage_ok_op.run_task_stage_review("START_00", role, "PASS", reviewer,
                                               "new integration risk reviewed",
                                               f"host-stage-{role}", "", write=True)
        stage_ok_result, stage_ok_errs = _stage_ok_op.run_task_close("START_00", write=True)
        stage_mode_accepted = bool(stage_ok_result) and stage_ok_result.get("status") == "CLOSED_DONE"
        stage_flag_modes = (_onepack.OnePack.task_stage_review_mode(
            {"stage_review_mode": "STAGE_AB_REQUIRED"})
            == "STAGE_AB_REQUIRED"
            and _onepack.OnePack.task_stage_review_mode({"stage_ab_required": True})
            == "STAGE_AB_REQUIRED"
            and _onepack.OnePack.task_stage_review_mode({"risk": "high"})
            == "STAGE_AB_REQUIRED")
        _norm_start, _ = _onepack.OnePack(tf).normalize(
            [{"start_id": "S", "task_ids": [], "stage_review_mode": "STAGE_AB_REQUIRED",
              "stage_ab_required": True, "risk": "high"}], [])
        stage_mode_normalized = bool(_norm_start) and all(
            _norm_start[0].get(k) == v for k, v in
            (("stage_review_mode", "STAGE_AB_REQUIRED"), ("stage_ab_required", True),
             ("risk", "high")))
        stage_neg_text = json.dumps(stage_neg_errs, ensure_ascii=False)
        close_code, close_out = tfr("run", "close", "--write")
        task_ok = (b0 == 0 and f0 == 0 and dependency_rejected and extra_rejected
                   and commit_before_evidence_rejected
                   and all(code == 0 for code in review_codes) and receipt_guard and equiv_rejected
                   and after[0] == 0 and t00_done[0] == 0
                   and b1 == 0 and f1 == 0 and c1[0] == 0 and t01_done[0] == 0
                   and close_code == 0 and '"status": "CLOSED_DONE"' in close_out
                   and stage_mode_rejected and stage_mode_accepted and stage_flag_modes
                   and stage_mode_normalized and pre_freeze_rejected and pre_begin_rejected)
        results.append({"step": "task-first:lifecycle",
                        "status": "PASS" if task_ok else "FAIL",
                        "detail": f"T00={b0}/{f0}/{before[0]}/{after[0]}/{t00_done[0]} "
                                  f"T01={b1}/{f1}/{c1[0]}/{t01_done[0]} close={close_code} "
                                  f"before_evidence={commit_before_evidence_rejected} "
                                  f"dependency={dependency_rejected} extra={extra_rejected}({extra_out[:500]}) "
                                  f"pre_begin={pre_begin_rejected} pre_freeze={pre_freeze_rejected} stage={stage_mode_rejected}/{stage_mode_accepted}/{stage_flag_modes}/{stage_mode_normalized}({stage_neg_text[:600]} {json.dumps(stage_ok_errs, ensure_ascii=False)[:600]}) receipt_guard={receipt_guard} equiv={equiv_rejected} b1={b1_out[:700]} after={after[1][:400]} "
                                  f"close_out={close_out[:400]}"})

        # TASK_PARALLEL: two dependency-free Tasks in one START run in separate
        # worktrees. Each worker freezes, evidences and reviews locally; the
        # coordinator imports the frozen bundles and replays them as a linear
        # commit chain. This exercises the shipped group commands end to end.
        pg = Path(td) / "parallel-group"
        pg.mkdir()
        make_chain_package(pg)
        pg_plan = json.loads((pg / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        pg_t01 = next(t for t in pg_plan["tasks"] if t["task_id"] == "T01")
        pg_t01["depends_on"] = []
        pg_t01["dependencies"] = []
        pg_plan["parallel_groups"] = [{
            "group_id": "PG-START-00", "start_id": "START_00",
            "task_ids": ["T00", "T01"], "order": ["T00", "T01"],
            "base": "START_ENTRY", "integration": "SERIAL_REPLAY",
        }]
        pg_cmd = "python3 -c \"print('ok')\""
        for gate in pg_plan.get("acceptance") or []:
            if isinstance(gate, dict):
                gate["command"] = pg_cmd
        write(pg / "ONEPACK_PLAN.json", json.dumps(pg_plan, ensure_ascii=False, indent=2) + chr(10))
        pg_build = run([str(CHECKS / "build_onepack.py"), "--root", str(pg), "--write"])
        write_legacy_approval(pg)
        refresh_team_audit(pg)
        write_cognition_receipt(pg, "START_00")
        prepare_run_package(pg)
        pg_auth_path = pg / "EXECUTION/AUTHORIZATION.json"
        pg_auth = json.loads(pg_auth_path.read_text(encoding="utf-8"))
        pg_auth["budget"] = {"max_parallel_writers": 2}
        write(pg_auth_path, json.dumps(pg_auth, ensure_ascii=False, indent=2) + chr(10))
        subprocess.run(["git", "add", "-A"], cwd=pg, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid",
                        "-c", "user.name=fixture", "commit", "-m", "parallel budget"],
                       cwd=pg, capture_output=True)
        pg_wt = {}
        for tid in ("T00", "T01"):
            path = Path(td) / f"parallel-wt-{tid}"
            subprocess.run(["git", "worktree", "add", "--detach", str(path), "HEAD"],
                           cwd=pg, capture_output=True)
            pg_wt[tid] = path
        pg_isolation = {
            "T00": {"database_namespace": "db_t00", "ports": [4301],
                    "log_dir": str(Path(td) / "parallel-logs/T00"),
                    "test_resources": ["redis:1"]},
            "T01": {"database_namespace": "db_t01", "ports": [4302],
                    "log_dir": str(Path(td) / "parallel-logs/T01"),
                    "test_resources": ["redis:2"]},
        }
        pg_neg = {}
        pg_iso_path = Path(td) / "parallel-isolation.json"
        write(pg_iso_path, json.dumps(pg_isolation, ensure_ascii=False, indent=2) + chr(10))
        pg_overlap = Path(td) / "parallel-overlap"
        shutil.copytree(pg, pg_overlap)
        pg_eff_path = pg_overlap / "construction/effective-plan.json"
        pg_eff_doc = json.loads(pg_eff_path.read_text(encoding="utf-8"))
        for task in pg_eff_doc.get("tasks") or []:
            if isinstance(task, dict) and str(task.get("task_id")) == "T01":
                task["write_paths"] = ["src/bootstrap/sub"]
        write(pg_eff_path, json.dumps(pg_eff_doc, ensure_ascii=False, indent=2) + chr(10))
        overlap = run([str(CHECKS / "onepack.py"), "run", "group-open",
                       "--start", "START_00", "--group", "PG-START-00",
                       "--worktree", f"T00={Path(td) / 'fake-overlap-a'}",
                       "--worktree", f"T01={Path(td) / 'fake-overlap-b'}",
                       "--isolation", str(pg_iso_path),
                       "--root", str(pg_overlap), "--write"])
        pg_neg["overlap-cli"] = (overlap[0] != 0
                                 and "PARALLEL_WRITE_OVERLAP" in overlap[1])
        pg_open = run([str(CHECKS / "onepack.py"), "run", "group-open",
                       "--start", "START_00", "--group", "PG-START-00",
                       "--worktree", f"T00={pg_wt['T00']}",
                       "--worktree", f"T01={pg_wt['T01']}",
                       "--isolation", str(pg_iso_path),
                       "--root", str(pg), "--write"])
        pg_workers, pg_bundles = {}, {}
        for tid, source in (("T00", "src/bootstrap/README.md"),
                            ("T01", "src/auth/auth.ts")):
            work = pg_wt[tid]
            try:
                lease = json.loads((work / "state/GROUP_LEASES" / f"{tid}.json")
                                   .read_text(encoding="utf-8"))
            except FileNotFoundError:
                pg_workers[tid] = {"begin": 1, "freeze": 1, "evidence": 1,
                                   "reviews": [1, 1], "precommit": 1, "export": 1,
                                   "detail": f"group-open failed: {pg_open[1][:900]}"}
                continue
            if tid == "T00":
                stale = run([str(CHECKS / "onepack.py"), "run", "task-begin",
                             "--task", tid, "--group", "PG-START-00",
                             "--lease", "stale-token", "--root", str(work), "--write"])
                pg_neg["stale-lease"] = (stale[0] != 0
                                         and "PARALLEL_LEASE_STALE" in stale[1])
            begin = run([str(CHECKS / "onepack.py"), "run", "task-begin", "--task", tid,
                         "--group", "PG-START-00", "--lease", lease["fencing_token"],
                         "--root", str(work), "--write"])
            write(work / source, f"# {tid}\n")
            freeze = run([str(CHECKS / "onepack.py"), "run", "task-freeze", "--task", tid,
                          "--root", str(work), "--write"])
            run_doc = json.loads((work / "state/TASK_RUNS" / f"{tid}.json")
                                 .read_text(encoding="utf-8"))
            candidate = str(run_doc["candidate"]["digest"])
            artifact = f"evidence/{tid}/A-{tid}-1/junit"
            write(work / artifact, "ok\n")
            evidence = run([str(CHECKS / "onepack.py"), "evidence", "run",
                            "--root", str(work), "--task", tid, "--case", f"A-{tid}-1",
                            "--command", pg_cmd, "--artifact", artifact,
                            "--candidate", candidate, "--tdd",
                            "--equivalent-reason", "fixture non-behavior Task",
                            "--equivalent-reviewer", f"equivalent-{tid}",
                            "--host-call-ref", f"host-equivalent-{tid}", "--write"])
            reviews = []
            for role, reviewer in (("A", f"pg-a-{tid}"), ("B", f"pg-b-{tid}")):
                reviews.append(run([str(CHECKS / "onepack.py"), "run", "task-review",
                                    "--task", tid, "--role", role, "--verdict", "PASS",
                                    "--reviewer", reviewer,
                                    "--summary", f"{role} reviewed {tid} on the frozen candidate",
                                    "--host-call-ref", f"host-{role}-{tid}",
                                    "--root", str(work), "--write"]))
            precommit = run([str(CHECKS / "onepack.py"), "run", "task-precommit",
                             "--task", tid, "--root", str(work), "--write"])
            bundle = Path(td) / f"parallel-bundle-{tid}.json"
            export = run([str(CHECKS / "onepack.py"), "run", "task-export",
                          "--task", tid, "--out", str(bundle),
                          "--root", str(work), "--write"])
            pg_workers[tid] = {"begin": begin[0], "freeze": freeze[0],
                               "evidence": evidence[0],
                               "reviews": [code for code, _ in reviews],
                               "precommit": precommit[0], "export": export[0],
                               "detail": (begin[1] + freeze[1] + evidence[1]
                                          + precommit[1] + export[1])[:900]}
            pg_bundles[tid] = bundle
        if pg_bundles.get("T00"):
            tampered = Path(td) / "parallel-bundle-tampered.json"
            tdoc = json.loads(pg_bundles["T00"].read_text(encoding="utf-8"))
            tdoc["candidate_digest"] = "sha256:forged"
            write(tampered, json.dumps(tdoc, ensure_ascii=False, indent=2) + chr(10))
            tamp = run([str(CHECKS / "onepack.py"), "run", "group-import",
                        "--group", "PG-START-00", "--task", "T00",
                        "--bundle", str(tampered), "--root", str(pg), "--write"])
            pg_neg["bundle-tampered"] = (tamp[0] != 0
                                         and "PARALLEL_BUNDLE_TAMPERED" in tamp[1])
            drift_path = pg_wt["T00"] / "src/bootstrap/README.md"
            original = drift_path.read_text(encoding="utf-8")
            write(drift_path, original + "# drift\n")
            drift = run([str(CHECKS / "onepack.py"), "run", "group-import",
                         "--group", "PG-START-00", "--task", "T00",
                         "--bundle", str(pg_bundles["T00"]),
                         "--root", str(pg), "--write"])
            pg_neg["candidate-drift"] = (drift[0] != 0
                                         and "PARALLEL_CANDIDATE_DRIFT" in drift[1])
            write(drift_path, original)
        pg_import = {tid: run([str(CHECKS / "onepack.py"), "run", "group-import",
                               "--group", "PG-START-00", "--task", tid,
                               "--bundle", str(pg_bundles[tid]),
                               "--root", str(pg), "--write"])
                     for tid in pg_bundles}
        if pg_bundles.get("T00"):
            pg_revoked = Path(td) / "parallel-revoked"
            shutil.copytree(pg, pg_revoked)
            pg_rev_auth = pg_revoked / "EXECUTION/AUTHORIZATION.json"
            pg_rev_doc = json.loads(pg_rev_auth.read_text(encoding="utf-8"))
            pg_rev_doc["status"] = "REVOKED"
            pg_rev_doc["revoked_at"] = "2026-12-02T00:00:00Z"
            write(pg_rev_auth, json.dumps(pg_rev_doc, ensure_ascii=False, indent=2) + chr(10))
            revoked = run([str(CHECKS / "onepack.py"), "run", "group-import",
                           "--group", "PG-START-00", "--task", "T00",
                           "--bundle", str(pg_bundles["T00"]),
                           "--root", str(pg_revoked), "--write"])
            pg_neg["revoked-import"] = (revoked[0] != 0
                                        and "AUTHORIZATION_REVOKED" in revoked[1])
            head_before_dry = subprocess.run(["git", "rev-parse", "HEAD"], cwd=pg,
                                             text=True, capture_output=True).stdout.strip()
            dry = run([str(CHECKS / "onepack.py"), "run", "group-integrate",
                       "--group", "PG-START-00", "--task", "T00", "--root", str(pg)])
            head_after_dry = subprocess.run(["git", "rev-parse", "HEAD"], cwd=pg,
                                            text=True, capture_output=True).stdout.strip()
            dry_status = json.loads((pg / "state/TASK_RUNS/T00.json")
                                    .read_text(encoding="utf-8")).get("status")
            pg_neg["integrate-dry-run"] = (dry[0] == 0
                                           and head_before_dry == head_after_dry
                                           and dry_status == "FROZEN")
        if pg_bundles.get("T01"):
            wrong_order = run([str(CHECKS / "onepack.py"), "run", "group-integrate",
                               "--group", "PG-START-00", "--task", "T01",
                               "--root", str(pg), "--write"])
            pg_neg["order"] = (wrong_order[0] != 0
                               and "PARALLEL_ORDER" in wrong_order[1])
        pg_integrate, pg_done = {}, {}
        for tid in ("T00", "T01"):
            pg_integrate[tid] = run([str(CHECKS / "onepack.py"), "run", "group-integrate",
                                     "--group", "PG-START-00", "--task", tid,
                                     "--root", str(pg), "--write"])
            pg_done[tid] = run([str(CHECKS / "onepack.py"), "run", "task-done",
                                "--task", tid, "--root", str(pg), "--write"])
        pg_verify = run([str(CHECKS / "onepack.py"), "run", "group-verify",
                         "--group", "PG-START-00", "--root", str(pg), "--write"])
        pg_close = run([str(CHECKS / "onepack.py"), "run", "group-close",
                        "--group", "PG-START-00", "--root", str(pg), "--write"])
        pg_final_tree = subprocess.run(["git", "rev-parse", "HEAD^{tree}"], cwd=pg,
                                       text=True, capture_output=True).stdout.strip()
        write(pg / "evidence/START_00/integration/junit", "ok\n")
        write(pg / "evidence/START_00/integration/trace", "ok\n")
        run([str(CHECKS / "onepack.py"), "evidence", "run", "--root", str(pg),
             "--task", "T00", "--case", "A-START-00-INT", "--command", pg_cmd,
             "--artifact", "evidence/START_00/integration/junit",
             "--artifact", "evidence/START_00/integration/trace",
             "--candidate", pg_final_tree, "--write"])
        pg_start = run([str(CHECKS / "onepack.py"), "run", "close", "--start", "START_00",
                        "--root", str(pg), "--write"])
        pg_ok = (pg_build[0] == 0 and pg_open[0] == 0
                 and all(v["begin"] == 0 and v["freeze"] == 0 and v["evidence"] == 0
                         and all(code == 0 for code in v["reviews"])
                         and v["precommit"] == 0 and v["export"] == 0
                         for v in pg_workers.values())
                 and all(code == 0 for code, _ in pg_import.values())
                 and all(code == 0 for code, _ in pg_integrate.values())
                 and all(code == 0 for code, _ in pg_done.values())
                 and pg_verify[0] == 0 and pg_close[0] == 0 and pg_start[0] == 0)
        results.append({"step": "parallel:group-lifecycle",
                        "status": "PASS" if pg_ok else "FAIL",
                        "detail": f"build={pg_build[0]} open={pg_open[0]} "
                                  f"open_out={pg_open[1][:900]} "
                                  f"workers={json.dumps(pg_workers, ensure_ascii=False)[:900]} "
                                  f"import={ {k: v[0] for k, v in pg_import.items()} } "
                                  f"integrate={ {k: v[0] for k, v in pg_integrate.items()} } "
                                  f"integrate_out={ {k: v[1][:700] for k, v in pg_integrate.items()} } "
                                  f"done={ {k: v[0] for k, v in pg_done.items()} } "
                                  f"verify={pg_verify[0]} close={pg_close[0]} "
                                  f"start={pg_start[0]} start_out={pg_start[1][:600]}"})

        pg_neg["overlap-prefix"] = bool(_onepack.parallel_scope_overlap(
            ["src/bootstrap"], ["src/bootstrap/README.md"]))
        pg_neg["overlap-glob"] = bool(_onepack.parallel_scope_overlap(
            ["src/bootstrap/*"], ["src/other"]))
        isolate = _onepack.OnePack._parallel_isolation_problem
        pg_neg["isolation-port"] = str(isolate(
            ["T00", "T01"],
            {"T00": {"database_namespace": "a", "ports": [1], "log_dir": "l1"},
             "T01": {"database_namespace": "b", "ports": [1], "log_dir": "l2"}}) or ""
        ).startswith("PARALLEL_ISOLATION_SHARED")
        pg_neg["isolation-db"] = str(isolate(
            ["T00", "T01"],
            {"T00": {"database_namespace": "x", "ports": [1], "log_dir": "l1"},
             "T01": {"database_namespace": "x", "ports": [2], "log_dir": "l2"}}) or ""
        ).startswith("PARALLEL_ISOLATION_SHARED")
        results.append({"step": "parallel:group-negative",
                        "status": "PASS" if len(pg_neg) >= 6 and all(pg_neg.values()) else "FAIL",
                        "detail": pg_neg})

        # Two parallel workers, each with a real per-case TDD RED/GREEN,
        # assertion floor, formal evidence, A/B review, precommit, export and
        # coordinator import/integrate/verify/close.
        ptdd = Path(td) / "parallel-tdd"
        ptdd.mkdir()
        make_chain_package(ptdd)
        _pplan = json.loads((ptdd / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        _pt01 = next(t for t in _pplan["tasks"] if t["task_id"] == "T01")
        _pt01["depends_on"] = []
        _pt01["dependencies"] = []
        _pplan["parallel_groups"] = [{
            "group_id": "PG-TDD", "start_id": "START_00",
            "task_ids": ["T00", "T01"], "order": ["T00", "T01"],
            "base": "START_ENTRY", "integration": "SERIAL_REPLAY"}]
        _pplan["tdd_case_policy"] = "ENFORCE"
        _psrc = {"T00": "src/bootstrap/impl_t00.py", "T01": "src/auth/impl_t01.py"}
        for _tid in ("T00", "T01"):
            _t = next(t for t in _pplan["tasks"] if t["task_id"] == _tid)
            _tp = f"tests/{_tid}/test_{_tid}.py"
            _cmd = (f"python3 -m pytest {_tp}::test_{_tid} "
                    f"--junitxml=evidence/{_tid}/A-{_tid}-1/junit.xml")
            _t["test_paths"] = [_tp]
            _t["e2e_binding"] = {
                "mode": "REQUIRED_FOCUSED", "owner_task": _tid,
                "scenarios": ["unit"], "browser_projects": [], "journey_ids": [],
                "cases": [{"case_id": f"A-{_tid}-1", "technique": "API_CONTRACT",
                           "test_path": _tp, "command": _cmd,
                           "assertion": "f() == 1"}]}
            _g = next(a for a in _pplan["acceptance"]
                      if a.get("acceptance_id") == f"A-{_tid}-1")
            _g["command"] = _cmd
            _g["required_artifacts"] = ["junit"]
            write(ptdd / _tp, f"""import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from {_psrc[_tid].replace('/', '.')[:-3]} import f

def test_{_tid}():
    assert f() == 1
    assert f() > 0
""")
            write(ptdd / _psrc[_tid], "def f():\n    return 0\n")
        write(ptdd / "ONEPACK_PLAN.json", json.dumps(_pplan, ensure_ascii=False, indent=2) + chr(10))
        _pbuild = run([str(CHECKS / "build_onepack.py"), "--root", str(ptdd), "--write"])
        write_legacy_approval(ptdd)
        refresh_team_audit(ptdd)
        write_cognition_receipt(ptdd, "START_00")
        prepare_run_package(ptdd)
        _pauth_path = ptdd / "EXECUTION/AUTHORIZATION.json"
        _pauth = json.loads(_pauth_path.read_text(encoding="utf-8"))
        _pauth["budget"] = {"max_parallel_writers": 2}
        write(_pauth_path, json.dumps(_pauth, ensure_ascii=False, indent=2) + chr(10))
        subprocess.run(["git", "add", "-A"], cwd=ptdd, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid",
                        "-c", "user.name=fixture", "commit", "-m", "parallel tdd base"],
                       cwd=ptdd, capture_output=True)
        _pwt = {}
        for _tid in ("T00", "T01"):
            _p = Path(td) / f"parallel-tdd-wt-{_tid}"
            subprocess.run(["git", "worktree", "add", "--detach", str(_p), "HEAD"],
                           cwd=ptdd, capture_output=True)
            _pwt[_tid] = _p
        _piso = {"T00": {"database_namespace": "db_pt00", "ports": [4401],
                         "log_dir": str(Path(td) / "pt-logs/T00"), "test_resources": ["redis:p1"]},
                 "T01": {"database_namespace": "db_pt01", "ports": [4402],
                         "log_dir": str(Path(td) / "pt-logs/T01"), "test_resources": ["redis:p2"]}}
        _pisop = Path(td) / "parallel-tdd-isolation.json"
        write(_pisop, json.dumps(_piso, ensure_ascii=False, indent=2) + chr(10))
        _popen = run([str(CHECKS / "onepack.py"), "run", "group-open", "--start", "START_00",
                      "--group", "PG-TDD", "--worktree", f"T00={_pwt['T00']}",
                      "--worktree", f"T01={_pwt['T01']}", "--isolation", str(_pisop),
                      "--root", str(ptdd), "--write"])
        _pbundles = {}
        _pworker_codes = []
        for _tid in ("T00", "T01"):
            _work = _pwt[_tid]
            _lease = json.loads((_work / "state/GROUP_LEASES" / f"{_tid}.json").read_text(encoding="utf-8"))
            def _pw(*a):
                return run([str(CHECKS / "onepack.py"), *a, "--root", str(_work), "--write"])
            _begin = _pw("run", "task-begin", "--task", _tid, "--group", "PG-TDD",
                         "--lease", _lease["fencing_token"])
            _tp = f"tests/{_tid}/test_{_tid}.py"
            _cmd = (f"python3 -m pytest {_tp}::test_{_tid} "
                    f"--junitxml=evidence/{_tid}/A-{_tid}-1/junit.xml")
            _args = ["evidence", "tdd-suite", "--task", _tid, "--phase", "red",
                     "--command", _cmd, "--test-file", _tp,
                     "--junit", f"evidence/{_tid}/A-{_tid}-1/junit.xml",
                     "--case-node", f"A-{_tid}-1={_tp}::test_{_tid}",
                     "--case-assertion", f"A-{_tid}-1=f() == 1"]
            _red = _pw(*_args)
            write(_work / _psrc[_tid], "def f():\n    return 1\n")
            _freeze = _pw("run", "task-freeze", "--task", _tid)
            _args[5] = "green"
            _green = _pw(*_args)
            _run = json.loads((_work / "state/TASK_RUNS" / f"{_tid}.json").read_text(encoding="utf-8"))
            _cand = str(_run["candidate"]["digest"])
            _formal = _pw("evidence", "run", "--task", _tid, "--case", f"A-{_tid}-1",
                          "--command", _cmd, "--artifact", f"evidence/{_tid}/A-{_tid}-1/junit.xml",
                          "--candidate", _cand)
            _reviews = []
            for _role in ("A", "B"):
                _reviews.append(_pw("run", "task-review", "--task", _tid, "--role", _role,
                                    "--verdict", "PASS", "--reviewer", f"{_tid}-{_role}",
                                    "--summary", "reviewed the TDD candidate",
                                    "--host-call-ref", f"host-{_tid}-{_role}")[0])
            _pre = _pw("run", "task-precommit", "--task", _tid)
            _bundle = Path(td) / f"parallel-tdd-bundle-{_tid}.json"
            _export = _pw("run", "task-export", "--task", _tid, "--out", str(_bundle))
            _pbundles[_tid] = _bundle
            _pworker_codes.extend([_begin[0], _red[0], _freeze[0], _green[0],
                                   _formal[0], *_reviews, _pre[0], _export[0]])
        _pimports = [run([str(CHECKS / "onepack.py"), "run", "group-import",
                          "--group", "PG-TDD", "--task", _tid, "--bundle",
                          str(_pbundles[_tid]), "--root", str(ptdd), "--write"])[0]
                     for _tid in ("T00", "T01")]
        _pintegrates = []
        _pdones = []
        for _tid in ("T00", "T01"):
            _pintegrates.append(run([str(CHECKS / "onepack.py"), "run", "group-integrate",
                                     "--group", "PG-TDD", "--task", _tid,
                                     "--root", str(ptdd), "--write"])[0])
            _pdones.append(run([str(CHECKS / "onepack.py"), "run", "task-done",
                                "--task", _tid, "--root", str(ptdd), "--write"])[0])
        _pverify = run([str(CHECKS / "onepack.py"), "run", "group-verify",
                        "--group", "PG-TDD", "--root", str(ptdd), "--write"])[0]
        _pclose = run([str(CHECKS / "onepack.py"), "run", "group-close",
                       "--group", "PG-TDD", "--root", str(ptdd), "--write"])[0]
        _ptdd_ok = (_pbuild[0] == 0 and _popen[0] == 0
                    and all(code == 0 for code in _pworker_codes)
                    and all(code == 0 for code in _pimports)
                    and all(code == 0 for code in _pintegrates)
                    and all(code == 0 for code in _pdones)
                    and _pverify == 0 and _pclose == 0)
        results.append({"step": "parallel:tdd-lifecycle",
                        "status": "PASS" if _ptdd_ok else "FAIL",
                        "detail": f"build={_pbuild[0]} open={_popen[0]} "
                                  f"workers={_pworker_codes} imports={_pimports} "
                                  f"integrate={_pintegrates} done={_pdones} "
                                  f"verify={_pverify} close={_pclose} "
                                  f"open_out={_popen[1][:300]}"})

        # A sibling commit that is not an ancestor of the final HEAD must not
        # close a Task-first START, even if the Task records are all DONE.
        tfneg = Path(td) / "task-first-phantom"
        shutil.copytree(tf, tfneg)
        t0run = json.loads((tfneg / "state/TASK_RUNS/T00.json").read_text(encoding="utf-8"))
        base_head = str((t0run.get("baseline") or {}).get("head") or "")
        keep_runs = Path(td) / "task-first-phantom-runs"
        shutil.copytree(tfneg / "state/TASK_RUNS", keep_runs)
        keep_gates = Path(td) / "task-first-phantom-gates"
        shutil.copytree(tfneg / "EXECUTION/GATES", keep_gates)
        keep_tasks = (tfneg / "EXECUTION/TASKS.json").read_text(encoding="utf-8")
        subprocess.run(["git", "reset", "--hard", base_head], cwd=tfneg, capture_output=True)
        shutil.copytree(keep_runs, tfneg / "state/TASK_RUNS", dirs_exist_ok=True)
        shutil.copytree(keep_gates, tfneg / "EXECUTION/GATES", dirs_exist_ok=True)
        write(tfneg / "EXECUTION/TASKS.json", keep_tasks)
        write(tfneg / "src/bootstrap/phantom.ts", "export const phantom = true;\n")
        subprocess.run(["git", "add", "-A"], cwd=tfneg, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid",
                        "-c", "user.name=fixture", "commit", "-m", "phantom"],
                       cwd=tfneg, capture_output=True)
        phantom_code, phantom_out = run([str(CHECKS / "onepack.py"), "run", "close",
                                         "--start", "START_00", "--root", str(tfneg), "--write"])
        tdesc = Path(td) / "task-first-descendant"
        shutil.copytree(tf, tdesc)
        (tdesc / "src/auth/auth.ts").unlink()
        subprocess.run(["git", "add", "-A"], cwd=tdesc, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid",
                        "-c", "user.name=fixture", "commit", "-m", "unreviewed descendant"],
                       cwd=tdesc, capture_output=True)
        desc_code, desc_out = run([str(CHECKS / "onepack.py"), "run", "close",
                                   "--start", "START_00", "--root", str(tdesc), "--write"])
        results.append({"step": "task-first:phantom-ancestry-negative",
                        "status": "PASS" if phantom_code != 0
                                  and ("TASK_COMMIT_NOT_ANCESTOR" in phantom_out
                                       or "START_COMMIT_NOT_TASK" in phantom_out)
                                  and desc_code != 0 and "START_COMMIT_NOT_TASK" in desc_out else "FAIL",
                        "detail": (phantom_out[:300] + " | " + desc_out[:300])})
        # R6b Task recovery: a rejected frozen Task can legally rework; abort is
        # distinct and a new begin is allowed after abort.
        rw = Path(td) / "task-first-rework-abort"
        shutil.copytree(chain, rw)
        write_legacy_approval(rw)
        prepare_run_package(rw)
        def rwr(*args): return run([str(CHECKS / "onepack.py"), *args, "--root", str(rw)])
        rw_codes = [rwr("run", "task-begin", "--task", "T00", "--write")[0]]
        write(rw / "src/bootstrap/README.md", "# first\n")
        rw_codes.append(rwr("run", "task-freeze", "--task", "T00", "--write")[0])
        rwr("run", "task-review", "--task", "T00", "--role", "A", "--verdict", "PASS",
            "--reviewer", "rw-a", "--summary", "first review", "--host-call-ref", "host-rw-a", "--write")
        rwr("run", "task-review", "--task", "T00", "--role", "B", "--verdict", "REJECT",
            "--reviewer", "rw-b", "--summary", "reject candidate", "--host-call-ref", "host-rw-b", "--write")
        rework_code, rework_out = rwr("run", "task-rework", "--task", "T00",
                                      "--reason", "review rejected", "--write")
        rw_doc = json.loads((rw / "state/TASK_RUNS/T00.json").read_text(encoding="utf-8"))
        write(rw / "src/bootstrap/README.md", "# second\n")
        refreeze = rwr("run", "task-freeze", "--task", "T00", "--write")[0]
        abort_code, abort_out = rwr("run", "task-abort", "--task", "T00",
                                    "--reason", "operator abort", "--write")
        abort_doc = json.loads((rw / "state/TASK_RUNS/T00.json").read_text(encoding="utf-8"))
        write(rw / "evidence/T00/A-T00-1/junit", "ok\n")
        _abort_candidate = _onepack.OnePack(rw).candidate_manifest()["digest"]
        _abort_evidence_code, _abort_evidence_out = rwr(
            "evidence", "run", "--task", "T00", "--case", "A-T00-1",
            "--command", "python3 -c \"print('ok')\"",
            "--artifact", "evidence/T00/A-T00-1/junit",
            "--candidate", _abort_candidate, "--write")
        aborted_evidence_rejected = (_abort_evidence_code != 0
                                     and "EVIDENCE_TASK_ABORTED" in _abort_evidence_out)
        rw_moved = Path(td) / "task-first-abort-head-moved"
        shutil.copytree(rw, rw_moved)
        subprocess.run(["git", "add", "-A"], cwd=rw_moved, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid",
                        "-c", "user.name=fixture", "commit", "-m", "interposed"],
                       cwd=rw_moved, capture_output=True)
        _moved_code, _moved_out = run([str(CHECKS / "onepack.py"), "run", "task-begin",
                                       "--task", "T00", "--root", str(rw_moved), "--write"])
        abort_head_moved = _moved_code != 0 and "TASK_BASELINE_HEAD_MOVED" in _moved_out
        write(rw / "src/bootstrap/after_abort.py", "export const reborn = true;\n")
        reborn = rwr("run", "task-begin", "--task", "T00", "--write")[0]
        reborn_freeze = rwr("run", "task-freeze", "--task", "T00", "--write")[0]
        reborn_doc = json.loads((rw / "state/TASK_RUNS/T00.json").read_text(encoding="utf-8"))
        attempts_ok = (len(reborn_doc.get("attempts") or []) == 2
                       and str((reborn_doc["attempts"][0]).get("status")) == "ABORTED"
                       and str((reborn_doc["attempts"][1]).get("status")) in {"OPEN", "FROZEN"}
                       and str(reborn_doc.get("epoch")) == str(rw_doc.get("epoch"))
                       and str(reborn_doc.get("run_id")) != str(rw_doc.get("run_id")))
        limit = Path(td) / "task-first-attempt-limit"
        shutil.copytree(rw, limit)
        limit_doc = json.loads((limit / "state/TASK_RUNS/T00.json").read_text(encoding="utf-8"))
        limit_doc["status"] = "ABORTED"
        limit_doc["attempts"] = [{"attempt": i + 1, "status": "ABORTED",
                                  "run_id": limit_doc.get("run_id")} for i in range(3)]
        write(limit / "state/TASK_RUNS/T00.json",
              json.dumps(limit_doc, ensure_ascii=False, indent=2) + chr(10))
        limit_code, limit_out = run([str(CHECKS / "onepack.py"), "run", "task-begin",
                                     "--task", "T00", "--root", str(limit), "--write"])
        attempts_ok = attempts_ok and limit_code != 0 and "TASK_ATTEMPTS_EXHAUSTED" in limit_out
        results.append({"step": "task-first:rework-abort",
                        "status": "PASS" if (all(c == 0 for c in rw_codes)
                                             and rework_code == 0
                                             and str(rw_doc.get("status")) == "ADMITTED"
                                             and refreeze == 0
                                             and abort_code == 0
                                             and str(abort_doc.get("status")) == "ABORTED"
                                             and reborn == 0 and reborn_freeze == 0
                                             and attempts_ok
                                             and aborted_evidence_rejected and abort_head_moved) else "FAIL",
                        "detail": f"codes={rw_codes} rework={rework_code} "
                                  f"status={rw_doc.get('status')} refreeze={refreeze} "
                                  f"abort={abort_code}/{abort_doc.get('status')} reborn={reborn} "
                                  f"reborn_freeze={reborn_freeze} attempts={attempts_ok} "
                                  f"aborted_evidence={aborted_evidence_rejected} "
                                  f"abort_head_moved={abort_head_moved} "
                                  f"{rework_out[:300]} {abort_out[:300]}"})

        # R6b real TDD: RED must fail before implementation, GREEN must pass on
        # the frozen candidate with the same test bytes; both are host-captured.
        rtdd = Path(td) / "task-first-real-tdd"
        shutil.copytree(chain, rtdd)
        prepare_run_package(rtdd)

        def rtddr(*args):
            return run([str(CHECKS / "onepack.py"), *args, "--root", str(rtdd)])

        test_src = chr(10).join([
            "import sys",
            "import unittest",
            "from pathlib import Path",
            "",
            "sys.path.insert(0, str(Path(__file__).resolve().parents[2]))",
            "",
            "from src.bootstrap.app import answer",
            "",
            "",
            "class BootstrapTest(unittest.TestCase):",
            "    def test_answer(self):",
            "        self.assertEqual(answer(), 42)",
            "",
            "",
            "if __name__ == '__main__':",
            "    unittest.main()",
            "",
        ])
        tdd_begin = rtddr("run", "task-begin", "--task", "T00", "--write")[0]
        rt_acc_path = rtdd / "EXECUTION/ACCEPTANCE.json"
        rt_acc = json.loads(rt_acc_path.read_text(encoding="utf-8"))
        tdd_cmd = "python3 tests/bootstrap/test_t00.py"
        for gate in rt_acc.get("gates") or []:
            if isinstance(gate, dict) and str(gate.get("gate_id") or gate.get("acceptance_id")) == "A-T00-1":
                gate["command"] = tdd_cmd
                gate["required_artifacts"] = ["junit"]
        write(rt_acc_path, json.dumps(rt_acc, ensure_ascii=False, indent=2) + chr(10))
        write(rtdd / "tests/bootstrap/test_t00.py", test_src)
        red_code, red_out = rtddr("evidence", "tdd", "--task", "T00", "--case", "A-T00-1",
                                  "--phase", "red", "--command", tdd_cmd,
                                  "--test-file", "tests/bootstrap/test_t00.py",
                                  "--write")
        red_ok = (red_code == 0 and '"result": "RED_VERIFIED"' in red_out
                  and "NOT_IMPLEMENTED" in red_out)
        external_test = chr(10).join([
            "import definitely_missing_external_pkg",
            "import unittest",
            "",
            "class ExternalTest(unittest.TestCase):",
            "    def test_external(self):",
            "        self.assertTrue(True)",
            "",
        ])
        write(rtdd / "tests/bootstrap/test_t00.py", external_test)
        external_code, external_out = rtddr(
            "evidence", "tdd", "--task", "T00", "--case", "A-T00-1",
            "--phase", "red", "--command", tdd_cmd,
            "--test-file", "tests/bootstrap/test_t00.py", "--write")
        external_rejected = (external_code != 0
                             and "TDD_RED_MISSING_DEPENDENCY" in external_out)
        scope_copy = Path(td) / "task-first-real-tdd-scope"
        shutil.copytree(rtdd, scope_copy)
        _sc_acc = json.loads((scope_copy / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        for _g in _sc_acc.get("gates") or []:
            if isinstance(_g, dict) and str(_g.get("gate_id") or _g.get("acceptance_id")) == "A-T00-1":
                _g["command"] = "python3 tests/auth/test_x.py"
        write(scope_copy / "EXECUTION/ACCEPTANCE.json", json.dumps(_sc_acc, ensure_ascii=False, indent=2) + chr(10))
        write(scope_copy / "tests/auth/test_x.py",
              "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertTrue(True)\n")
        scope_code, scope_out = run([str(CHECKS / "onepack.py"), "evidence", "tdd",
                                     "--task", "T00", "--case", "A-T00-1", "--phase", "red",
                                     "--command", "python3 tests/auth/test_x.py",
                                     "--test-file", "tests/bootstrap/../auth/test_x.py",
                                     "--root", str(scope_copy), "--write"])
        scope_rejected = scope_code != 0 and "TDD_TEST_OUT_OF_SCOPE" in scope_out
        cmd_copy = Path(td) / "task-first-real-tdd-command"
        shutil.copytree(rtdd, cmd_copy)
        _cmd_acc = json.loads((cmd_copy / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        for _g in _cmd_acc.get("gates") or []:
            if isinstance(_g, dict) and str(_g.get("gate_id") or _g.get("acceptance_id")) == "A-T00-1":
                _g["command"] = "sh -c 'echo AssertionError; exit 1' '# pytest tests/bootstrap/test_t00.py'"
        write(cmd_copy / "EXECUTION/ACCEPTANCE.json", json.dumps(_cmd_acc, ensure_ascii=False, indent=2) + chr(10))
        cmd_code, cmd_out = run([str(CHECKS / "onepack.py"), "evidence", "tdd",
                                 "--task", "T00", "--case", "A-T00-1", "--phase", "red",
                                 "--command", "sh -c 'echo AssertionError; exit 1' '# pytest tests/bootstrap/test_t00.py'",
                                 "--test-file", "tests/bootstrap/test_t00.py",
                                 "--root", str(cmd_copy), "--write"])
        cmd_rejected = cmd_code != 0 and ("TDD_COMMAND_INTERPRETER" in cmd_out
                                          or "TDD_COMMAND_NOT_TEST" in cmd_out)
        write(rtdd / "tests/bootstrap/test_t00.py", test_src)
        write(rtdd / "src/bootstrap/app.py", "def answer():\n    return 42\n")
        passing_red_code, passing_red_out = rtddr(
            "evidence", "tdd", "--task", "T00", "--case", "A-T00-1",
            "--phase", "red", "--command", tdd_cmd,
            "--test-file", "tests/bootstrap/test_t00.py", "--write")
        passing_red_rejected = (passing_red_code != 0
                                and ("TDD_RED_DID_NOT_FAIL" in passing_red_out
                                     or "TDD_RED_SOURCE_BEFORE_TEST" in passing_red_out))
        early_green_code, early_green_out = rtddr(
            "evidence", "tdd", "--task", "T00", "--case", "A-T00-1",
            "--phase", "green", "--command", tdd_cmd,
            "--test-file", "tests/bootstrap/test_t00.py", "--write")
        early_green_rejected = (early_green_code != 0
                                and "TDD_GREEN_REQUIRES_FROZEN_TASK" in early_green_out)
        tdd_freeze = rtddr("run", "task-freeze", "--task", "T00", "--write")[0]
        tdd_run = json.loads((rtdd / "state/TASK_RUNS/T00.json").read_text(encoding="utf-8"))
        tdd_candidate = str(tdd_run["candidate"]["digest"])
        write(rtdd / "src/bootstrap/app.py", "def answer():\n    return 41\n")
        frozen_code, frozen_out = rtddr(
            "evidence", "tdd", "--task", "T00", "--case", "A-T00-1",
            "--phase", "green", "--command", tdd_cmd,
            "--test-file", "tests/bootstrap/test_t00.py",
            "--candidate", tdd_candidate, "--write")
        frozen_rejected = frozen_code != 0 and "TDD_CANDIDATE_NOT_FROZEN" in frozen_out
        write(rtdd / "src/bootstrap/app.py", "def answer():\n    return 42\n")
        proof_copy = Path(td) / "task-first-real-tdd-proof"
        shutil.copytree(rtdd, proof_copy)
        red_files = sorted((proof_copy / "EXECUTION/TDD_RED").glob("*.json")) \
            if (proof_copy / "EXECUTION/TDD_RED").is_dir() else []
        if red_files:
            red_files[0].unlink()
        proof_code, proof_out = run([str(CHECKS / "onepack.py"), "evidence", "tdd",
                                     "--task", "T00", "--case", "A-T00-1", "--phase", "green",
                                     "--command", tdd_cmd, "--test-file", "tests/bootstrap/test_t00.py",
                                     "--candidate", tdd_candidate, "--write", "--root", str(proof_copy)])
        proof_rejected = proof_code != 0 and "TDD_RED_PROOF_MISSING" in proof_out
        write(rtdd / "tests/bootstrap/test_t00.py", test_src + chr(10) + "# changed" + chr(10))
        changed_code, changed_out = rtddr(
            "evidence", "tdd", "--task", "T00", "--case", "A-T00-1",
            "--phase", "green", "--command", tdd_cmd,
            "--test-file", "tests/bootstrap/test_t00.py",
            "--candidate", tdd_candidate, "--write")
        changed_rejected = changed_code != 0 and "TDD_TEST_CHANGED" in changed_out
        write(rtdd / "tests/bootstrap/test_t00.py", test_src)
        write(rtdd / "evidence/T00/A-T00-1/junit", "test_answer: PASS\n")
        green_code, green_out = rtddr(
            "evidence", "tdd", "--task", "T00", "--case", "A-T00-1",
            "--phase", "green", "--command", tdd_cmd,
            "--test-file", "tests/bootstrap/test_t00.py",
            "--artifact", "evidence/T00/A-T00-1/junit",
            "--candidate", tdd_candidate,
            "--refactor-reason", "No refactor: the implementation is one constant return.",
            "--write")
        green_ok = green_code == 0 and '"result": "GREEN_VERIFIED"' in green_out
        write(rtdd / "evidence/T00/formal/junit", "ok\n")
        formal_arts = ["evidence/T00/formal/junit"]
        formal_code, formal_out = run([str(CHECKS / "onepack.py"), "evidence", "run",
                                       "--task", "T00", "--case", "A-T00-1",
                                       "--command", tdd_cmd,
                                       *sum([["--artifact", a] for a in formal_arts], []),
                                       "--candidate", tdd_candidate,
                                       "--root", str(rtdd), "--write"])
        tdd_evidence = json.loads((rtdd / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        tdd_record = next((r for r in tdd_evidence.get("records") or []
                           if str(r.get("kind")) == "TDD"), {})
        tdd_red = tdd_record.get("red") if isinstance(tdd_record.get("red"), dict) else {}
        tdd_green = tdd_record.get("green") if isinstance(tdd_record.get("green"), dict) else {}
        tdd_real = (tdd_red.get("evidence_level") == "HOST_VERIFIED"
                    and str(tdd_red.get("exit_code")) not in {"0", "None"}
                    and tdd_red.get("failure_type") == "NOT_IMPLEMENTED"
                    and tdd_red.get("test_code_sha256") == tdd_green.get("test_code_sha256")
                    and str(tdd_green.get("exit_code")) == "0"
                    and tdd_record.get("case_id") == "A-T00-1")
        sys.path.insert(0, str(CHECKS))
        import evidence_check as _ev
        forged_tdd = {
            "evidence_id": "EV-FORGED", "task_id": "T00", "case_id": "A-T00-1",
            "kind": "TDD", "result": "PASS", "evidence_level": "HOST_VERIFIED",
            "source_tree": tdd_candidate, "candidate_tree": tdd_candidate,
            "run_id": "forged", "command": tdd_cmd, "exit_code": 0, "artifacts": ["junit"],
            "expected": "red/green", "observed": "declared",
            "red": {"run_id": "r1", "command": tdd_cmd, "assertion": "failed",
                    "candidate_tree": "sha256:before", "test_data": "x",
                    "failure_type": "ASSERTION", "failure_message": "failed", "exit_code": 1},
            "green": {"run_id": "g1", "command": tdd_cmd, "assertion": "passed",
                      "candidate_tree": tdd_candidate, "test_data": "x", "exit_code": 0},
            "refactor_reason": "no refactor"}
        forged_errors = _ev.validate_records([forged_tdd], rtdd, strict=True)
        forged_rejected = (any("HOST_VERIFIED" in e or "host field" in e for e in forged_errors)
                           and any("artifacts are names" in e for e in forged_errors))
        swap = Path(td) / "task-first-real-tdd-evidence-swap"
        shutil.copytree(rtdd, swap)
        swap_acc = json.loads((swap / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        for gate_row in swap_acc.get("gates") or []:
            if isinstance(gate_row, dict) and str(gate_row.get("gate_id") or gate_row.get("acceptance_id")) == "A-T00-1":
                gate_row["evidence_id"] = "EV-SWAP"
        write(swap / "EXECUTION/ACCEPTANCE.json", json.dumps(swap_acc, ensure_ascii=False, indent=2) + chr(10))
        swap_ev = json.loads((swap / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        swapped = dict(tdd_record)
        swapped["evidence_id"] = "EV-SWAP"
        swapped["case_id"] = "A-START_00-INT"
        swap_ev["records"] = list(swap_ev.get("records") or []) + [swapped]
        write(swap / "EXECUTION/EVIDENCE_INDEX.json", json.dumps(swap_ev, ensure_ascii=False, indent=2) + chr(10))
        import execution_gate as _eg
        _swap_gate = _eg.Gate(swap)
        _swap_gate.strict_evidence = True
        _swap_result = _swap_gate.check_task("T00", status_override="COMMITTED")
        swap_rejected = any("acceptance evidence case" in str(e) for e in _swap_result.get("errors") or [])
        tdd_reviews = []
        for role, reviewer in (("A", "tdd-a"), ("B", "tdd-b")):
            tdd_reviews.append(rtddr("run", "task-review", "--task", "T00", "--role", role,
                                     "--verdict", "PASS", "--reviewer", reviewer,
                                     "--summary", f"{role} reviewed the real RED/GREEN chain",
                                     "--host-call-ref", f"host-tdd-{role}", "--write")[0])
        tdd_pre = rtddr("run", "task-precommit", "--task", "T00", "--write")
        subprocess.run(["git", "add", "-A"], cwd=rtdd, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "T00 real tdd"], cwd=rtdd, capture_output=True)
        tdd_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rtdd, text=True,
                                 capture_output=True).stdout.strip()
        tdd_commit = rtddr("run", "task-commit", "--task", "T00", "--sha", tdd_sha, "--write")
        head_neg = Path(td) / "task-first-real-tdd-head-moved"
        shutil.copytree(rtdd, head_neg)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "--allow-empty", "-m", "post-commit drift"],
                       cwd=head_neg, capture_output=True)
        head_code, head_out = run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", "T00",
                                   "--root", str(head_neg), "--write"])
        head_recovered = head_code == 0 and '"status": "DONE"' in head_out
        tdd_done = rtddr("run", "task-done", "--task", "T00", "--write")
        results.append({"step": "task-first:real-tdd",
                        "status": "PASS" if (tdd_begin == 0 and red_ok and external_rejected
                                             and tdd_freeze == 0
                                             and passing_red_rejected and early_green_rejected
                                             and changed_rejected and green_ok and formal_code == 0
                                             and tdd_pre[0] == 0 and tdd_real and head_recovered
                                             and frozen_rejected and proof_rejected and forged_rejected
                                             and scope_rejected and cmd_rejected and swap_rejected
                                             and all(x == 0 for x in tdd_reviews)
                                             and tdd_commit[0] == 0 and tdd_done[0] == 0) else "FAIL",
                        "detail": (f"red={red_code} freeze={tdd_freeze} green={green_code} "
                                   f"commit={tdd_commit[0]} done={tdd_done[0]} "
                                   f"external={external_rejected} "
                                   f"passing_red={passing_red_rejected} early_green={early_green_rejected} "
                                   f"changed_test={changed_rejected} formal={formal_code} pre={tdd_pre[0]} "
                                   f"head={head_recovered} frozen={frozen_rejected} "
                                   f"proof={proof_rejected} forged={forged_rejected} "
                                   f"scope={scope_rejected} cmd={cmd_rejected} swap={swap_rejected} real={tdd_real} "
                                   f"red_out={red_out[:300]} green_out={green_out[:300]} "
                                   f"commit_out={tdd_commit[1][:500]}")})

        rck = Path(td) / "checks-runner"
        shutil.copytree(chain, rck)
        (rck / "checks").mkdir(exist_ok=True)
        ck_build, _ = run([str(CHECKS / "build_onepack.py"), "--root", str(rck), "--write"])
        ck_code, ck_out = run([str(rck / "checks/onepack.py"), "verify", "--root", str(rck)])
        results.append({"step": "checks:runner-runnable",
                        "status": "PASS" if ck_build == 0 and ck_code == 0
                                  and "ModuleNotFoundError" not in ck_out else "FAIL",
                        "detail": ck_out[:300]})

        rmut = Path(td) / "build-effective-mutable"
        shutil.copytree(chain, rmut)
        mt_doc = json.loads((rmut / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for row in mt_doc.get("tasks") or []:
            if row.get("task_id") == "T00":
                row.update({"commit_candidate": "sha256:fixture", "status_source": "fixture",
                            "done_receipt": {"path": "EXECUTION/GATES/TASK-T00.json"}})
        write(rmut / "EXECUTION/TASKS.json", json.dumps(mt_doc, ensure_ascii=False, indent=2) + chr(10))
        mcode, _mout = run([str(CHECKS / "build_onepack.py"), "--root", str(rmut), "--write"])
        refresh_team_audit(rmut)
        run([str(CHECKS / "build_manifest.py"), "--root", str(rmut)])
        mvcode, mvout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rmut)])
        results.append({"step": "build:effective-mutable",
                        "status": "PASS" if mcode == 0 and mvcode == 0
                                  and "EFFECTIVE_CONTENT_DRIFT" not in mvout else "FAIL",
                        "detail": mvout[:300]})

        rebuild_code, rebuild_out = run([str(CHECKS / "build_onepack.py"), "--root", str(rp), "--write"])
        results.append({"step": "build:executed-rebuild-negative",
                        "status": "PASS" if rebuild_code != 0 and "BUILD_EXECUTED_PACKAGE" in rebuild_out else "FAIL",
                        "detail": rebuild_out[:300]})

        radm = run_pkg("build-admitted")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00",
             "--root", str(radm), "--write"])
        acode, aout = run([str(CHECKS / "build_onepack.py"), "--root", str(radm), "--write"])
        results.append({"step": "build:admitted-rebuild-negative",
                        "status": "PASS" if acode != 0 and "BUILD_EXECUTED_PACKAGE" in aout else "FAIL",
                        "detail": aout[:300]})

        rleg = Path(td) / "run-legacy-closed"
        shutil.copytree(rp, rleg)
        ldoc = json.loads((rleg / "state/RUN.json").read_text(encoding="utf-8"))
        ldoc.pop("closure_basis", None)
        ldoc.pop("close_gate", None)
        ldoc["status"] = "CLOSED"
        write(rleg / "state/RUN.json", json.dumps(ldoc, ensure_ascii=False, indent=2) + chr(10))
        lcode, lout = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rleg),
                           "--claim-only", "--reason", "pre-R2 legacy closure", "--write"])
        lvcode, lvout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rleg)])
        results.append({"step": "run:legacy-closed",
                        "status": "PASS" if lcode == 0 and '"status": "CLOSED_LEGACY"' in lout
                                  and lvcode == 0 and "RUN_CLOSED_LEGACY" in lvout else "FAIL",
                        "detail": lout[:300]})

        rswap = Path(td) / "run-runtime-swap"
        shutil.copytree(rp, rswap)
        target = rswap / "scripts/evidence_check.py"
        target.write_text(target.read_text(encoding="utf-8") + "\n# tampered after close\n", encoding="utf-8")
        contract = json.loads((rswap / "EXECUTION/RUNTIME_CONTRACT.json").read_text(encoding="utf-8"))
        contract["files"]["evidence_check.py"] = "sha256:" + __import__("hashlib").sha256(target.read_bytes()).hexdigest()
        write(rswap / "EXECUTION/RUNTIME_CONTRACT.json", json.dumps(contract, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "build_manifest.py"), "--root", str(rswap)])
        swcode, swout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rswap)])
        results.append({"step": "run:runtime-swap-negative",
                        "status": "PASS" if swcode != 0 and "RUN_RUNTIME_CHANGED" in swout else "FAIL",
                        "detail": swout[:400]})

        rgd = Path(td) / "run-gate-deleted"
        shutil.copytree(rp, rgd)
        _gate_file = rgd / "EXECUTION/GATES/START-START_00.json"
        if _gate_file.is_file():
            _gate_file.unlink()
        gdcode, gdout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rgd)])
        results.append({"step": "run:gate-deleted-negative",
                        "status": "PASS" if gdcode != 0 and "RUN_CLOSE_GATE_MISSING" in gdout else "FAIL",
                        "detail": gdout[:400]})

        rgp = Path(td) / "run-gate-repointed"
        shutil.copytree(rp, rgp)
        _gate_file2 = rgp / "EXECUTION/GATES/START-START_00.json"
        if _gate_file2.is_file():
            _gate_file2.unlink()
        _tg = rgp / "EXECUTION/GATES/TASK-T00.json"
        task_gate = json.loads(_tg.read_text(encoding="utf-8")) if _tg.is_file() else {}
        task_rel = "EXECUTION/GATES/TASK-T00.json"
        gstarts = json.loads((rgp / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
        for start in gstarts.get("starts") or []:
            if start.get("start_id") == "START_00":
                start["close_gate"] = {
                    "path": task_rel, "digest": task_gate.get("receipt_digest"),
                    "file_sha256": ("sha256:" + __import__("hashlib").sha256(
                        (rgp / task_rel).read_bytes()).hexdigest()) if _tg.is_file() else ""}
        write(rgp / "EXECUTION/STARTS.json", json.dumps(gstarts, ensure_ascii=False, indent=2) + chr(10))
        gpcode, gpout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rgp)])
        results.append({"step": "run:gate-repointed-negative",
                        "status": "PASS" if gpcode != 0 and "RUN_CLOSE_GATE_INVALID" in gpout else "FAIL",
                        "detail": gpout[:400]})

        rn = run_pkg("run-review-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rn), "--write"])
        write(rn / "src/bootstrap/README.md", "# work\n")
        write(rn / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rn), "--write"])
        run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rn), "--role", "A",
             "--verdict", "PASS", "--reviewer", "only-a", "--write"])
        sha_n = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rn, text=True,
                               capture_output=True).stdout.strip()
        code, out = run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rn), "--sha", sha_n])
        results.append({"step": "run:review-incomplete-negative",
                        "status": "PASS" if code != 0 and "RUN_REVIEWS_INCOMPLETE" in out else "FAIL",
                        "detail": out[:300]})

        # R2: each Task must implement inside its own declared scope; a START
        # whose "auth" Task only added a bootstrap README cannot freeze.
        rts = run_pkg("run-task-scope-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rts), "--write"])
        write(rts / "src/bootstrap/README.md", "# bootstrap only\n")
        code, out = run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rts), "--write"])
        results.append({"step": "run:task-scope-negative",
                        "status": "PASS" if code != 0 and "RUN_TASK_SCOPE_UNTOUCHED" in out else "FAIL",
                        "detail": out[:300]})

        rtd = run_pkg("run-task-done-before-commit")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rtd), "--write"])
        write(rtd / "src/bootstrap/README.md", "# bootstrap\n")
        write(rtd / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rtd), "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", "T00",
                         "--root", str(rtd), "--write"])
        results.append({"step": "run:task-done-before-commit-negative",
                        "status": "PASS" if code != 0 and "RUN_NOT_COMMITTED" in out else "FAIL",
                        "detail": out[:300]})

        rdep = run_pkg("run-task-dependency-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rdep), "--write"])
        write(rdep / "src/bootstrap/README.md", "# bootstrap\n")
        write(rdep / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rdep), "--write"])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rdep),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                 "--host-call-ref", f"host-{role}", "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rdep, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "implementation"], cwd=rdep, capture_output=True)
        sha_dep = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rdep, text=True,
                                 capture_output=True).stdout.strip()
        run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rdep), "--sha", sha_dep, "--write"])
        write_evidence_plane(rdep)
        code, out = run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", "T01",
                         "--root", str(rdep), "--write"])
        dep_ok = code != 0 and "TASK_DEPENDENCY_NOT_DONE" in out
        code, out = run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", "T00",
                         "--root", str(rdep), "--write"])
        state_dep = json.loads((rdep / "state/STATE.json").read_text(encoding="utf-8"))
        vcode, _vout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rdep)])
        results.append({"step": "run:task-dependency-negative",
                        "status": "PASS" if dep_ok and code == 0
                                  and state_dep.get("current_task") == "T01" and vcode == 0 else "FAIL",
                        "detail": (out[:180] + " | current_task=" + str(state_dep.get("current_task")))})

        rh = run_pkg("run-hand-done-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rh), "--write"])
        write(rh / "src/bootstrap/README.md", "# bootstrap\n")
        write(rh / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rh), "--write"])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rh),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                 "--host-call-ref", f"host-{role}", "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rh, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "implementation"], cwd=rh, capture_output=True)
        sha_h = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rh, text=True,
                               capture_output=True).stdout.strip()
        run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rh), "--sha", sha_h, "--write"])
        th = json.loads((rh / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for row in th.get("tasks") or []:
            if row.get("start_id") == "START_00":
                row["status"] = "DONE"
        write(rh / "EXECUTION/TASKS.json", json.dumps(th, ensure_ascii=False, indent=2) + chr(10))
        ah = json.loads((rh / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        for gate in ah.get("gates") or []:
            if set(gate.get("task_ids") or []) & {"T00", "T01"}:
                gate["status"] = "PASS"
        write(rh / "EXECUTION/ACCEPTANCE.json", json.dumps(ah, ensure_ascii=False, indent=2) + chr(10))
        write(rh / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": []}) + chr(10))
        write(rh / "EXECUTION/REVIEW_RECEIPTS.json", json.dumps({"tasks": []}) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rh), "--write"])
        results.append({"step": "run:hand-done-close-negative",
                        "status": "PASS" if code != 0 and "RUN_CLOSE_EVIDENCE_FAILED" in out
                                  and "TASK_DONE_RECEIPT_MISSING" in out else "FAIL",
                        "detail": out[:500]})

        rct = run_pkg("run-claim-only")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rct), "--write"])
        write(rct / "src/bootstrap/README.md", "# bootstrap\n")
        write(rct / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rct), "--write"])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rct),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                 "--host-call-ref", f"host-{role}", "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rct, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "implementation"], cwd=rct, capture_output=True)
        sha_ct = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rct, text=True,
                                capture_output=True).stdout.strip()
        run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rct), "--sha", sha_ct, "--write"])
        tc = json.loads((rct / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for row in tc.get("tasks") or []:
            if row.get("start_id") == "START_00":
                row["status"] = "DONE"
        write(rct / "EXECUTION/TASKS.json", json.dumps(tc, ensure_ascii=False, indent=2) + chr(10))
        ac = json.loads((rct / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        for gate in ac.get("gates") or []:
            if set(gate.get("task_ids") or []) & {"T00", "T01"}:
                gate["status"] = "PASS"
        write(rct / "EXECUTION/ACCEPTANCE.json", json.dumps(ac, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rct),
                         "--claim-only", "--reason", "fixture legacy migration", "--write"])
        claim_doc = json.loads((rct / "state/RUN.json").read_text(encoding="utf-8"))
        vcode, vout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rct)])
        results.append({"step": "run:claim-only",
                        "status": "PASS" if code == 0 and claim_doc.get("status") == "CLOSED_CLAIMED"
                                  and claim_doc.get("closure_basis") == "PACKAGE_CLAIM"
                                  and vcode == 0 and "RUN_CLOSED_CLAIMED" in vout else "FAIL",
                        "detail": out[:300]})

        rar = Path(td) / "run-claim-archive"
        shutil.copytree(rct, rar)
        acode, aout = run([str(CHECKS / "onepack.py"), "run", "archive", "--root", str(rar), "--write"])
        bcode, bout = run([str(CHECKS / "build_onepack.py"), "--root", str(rar), "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rar, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "rebuild after claim archive"], cwd=rar, capture_output=True)
        refresh_team_audit(rar)
        run([str(CHECKS / "build_manifest.py"), "--root", str(rar)])
        vcode, _vout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rar)])
        gcode, gout = run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00",
                           "--root", str(rar), "--write"])
        ar_starts = json.loads((rar / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
        ar_start = next(s for s in ar_starts["starts"] if s.get("start_id") == "START_00")
        results.append({"step": "run:claim-archive-rebuild",
                        "status": "PASS" if acode == 0 and bcode == 0 and vcode == 0
                                  and gcode == 0 and '"status": "ADMITTED"' in gout
                                  and str(ar_start.get("start_status")) == "PLANNED" else "FAIL",
                        "detail": (aout[:120] + " | " + bout[:120] + " | " + gout[:180])})

        rcu = run_pkg("run-claim-upgrade")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rcu), "--write"])
        write(rcu / "src/bootstrap/README.md", "# bootstrap\n")
        write(rcu / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rcu), "--write"])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rcu),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                 "--host-call-ref", f"host-{role}", "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rcu, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "implementation"], cwd=rcu, capture_output=True)
        sha_cu = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rcu, text=True,
                                capture_output=True).stdout.strip()
        run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rcu), "--sha", sha_cu, "--write"])
        tu = json.loads((rcu / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for row in tu.get("tasks") or []:
            if row.get("start_id") == "START_00":
                row["status"] = "DONE"
        write(rcu / "EXECUTION/TASKS.json", json.dumps(tu, ensure_ascii=False, indent=2) + chr(10))
        au = json.loads((rcu / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        for gate in au.get("gates") or []:
            if set(gate.get("task_ids") or []) & {"T00", "T01"}:
                gate["status"] = "PASS"
        write(rcu / "EXECUTION/ACCEPTANCE.json", json.dumps(au, ensure_ascii=False, indent=2) + chr(10))
        ccode, cout = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rcu),
                           "--claim-only", "--reason", "fixture claim first", "--write"])
        ucode, uout, _ = close_run_with_evidence(rcu)
        upgrade_doc = json.loads((rcu / "state/RUN.json").read_text(encoding="utf-8"))
        results.append({"step": "run:claim-upgrade",
                        "status": "PASS" if ccode == 0 and ucode == 0
                                  and upgrade_doc.get("status") == "CLOSED"
                                  and upgrade_doc.get("closure_basis") == "EXECUTION_EVIDENCE" else "FAIL",
                        "detail": (cout[:120] + " | " + uout[:300])})

        rca = run_pkg("run-claim-abort")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rca), "--write"])
        write(rca / "src/bootstrap/README.md", "# bootstrap\n")
        write(rca / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rca), "--write"])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rca),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                 "--host-call-ref", f"host-{role}", "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rca, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "implementation"], cwd=rca, capture_output=True)
        sha_ca = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rca, text=True,
                                capture_output=True).stdout.strip()
        run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rca), "--sha", sha_ca, "--write"])
        ta = json.loads((rca / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for row in ta.get("tasks") or []:
            if row.get("start_id") == "START_00":
                row["status"] = "DONE"
        write(rca / "EXECUTION/TASKS.json", json.dumps(ta, ensure_ascii=False, indent=2) + chr(10))
        aa = json.loads((rca / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        for gate in aa.get("gates") or []:
            if set(gate.get("task_ids") or []) & {"T00", "T01"}:
                gate["status"] = "PASS"
        write(rca / "EXECUTION/ACCEPTANCE.json", json.dumps(aa, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rca),
             "--claim-only", "--reason", "fixture claim to abort", "--write"])
        acode, aout = run([str(CHECKS / "onepack.py"), "run", "abort", "--root", str(rca), "--write"])
        bcode, bout = run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00",
                           "--root", str(rca), "--write"])
        results.append({"step": "run:claim-abort",
                        "status": "PASS" if acode == 0 and '"status": "ABORTED"' in aout
                                  and bcode == 0 and '"status": "ADMITTED"' in bout else "FAIL",
                        "detail": (aout[:160] + " | " + bout[:300])})

        rmem = committed_pkg("run-membership-negative")
        write_evidence_plane(rmem)
        for tid in ("T00", "T01"):
            run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", tid,
                 "--root", str(rmem), "--write"])
        mt = json.loads((rmem / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for row in mt.get("tasks") or []:
            if row.get("task_id") == "T01":
                row["start_id"] = "START_01"
        write(rmem / "EXECUTION/TASKS.json", json.dumps(mt, ensure_ascii=False, indent=2) + chr(10))
        ms = json.loads((rmem / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
        for row in ms.get("starts") or []:
            if row.get("start_id") == "START_00":
                row["task_ids"] = ["T00"]
                row["included_tasks"] = ["T00"]
        write(rmem / "EXECUTION/STARTS.json", json.dumps(ms, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rmem), "--write"])
        results.append({"step": "run:membership-negative",
                        "status": "PASS" if code != 0 and "RUN_TASK_SET_MISMATCH" in out else "FAIL",
                        "detail": out[:500]})

        rint = committed_pkg("run-integration-evidence-negative")
        write_evidence_plane(rint)
        ia = json.loads((rint / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        for gate in ia.get("gates") or []:
            if gate.get("gate_id") == "A-START-00-INT":
                gate["evidence_id"] = "EV-A-T00-1"
        write(rint / "EXECUTION/ACCEPTANCE.json", json.dumps(ia, ensure_ascii=False, indent=2) + chr(10))
        ie = json.loads((rint / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        ie["records"] = [r for r in ie["records"] if r.get("evidence_id") != "EV-A-START-00-INT"]
        write(rint / "EXECUTION/EVIDENCE_INDEX.json", json.dumps(ie, ensure_ascii=False, indent=2) + chr(10))
        for tid in ("T00", "T01"):
            run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", tid,
                 "--root", str(rint), "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rint), "--write"])
        results.append({"step": "run:integration-evidence-negative",
                        "status": "PASS" if code != 0 and "integration evidence case" in out
                                  and "missing artifacts" in out else "FAIL",
                        "detail": out[:800]})

        rir = committed_pkg("run-integration-redirect-negative")
        write_evidence_plane(rir)
        ira = json.loads((rir / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        ira.setdefault("gates", []).append({
            "gate_id": "A-FAKE-INT", "task_ids": ["T00", "T01"], "layer": "START_INTEGRATION",
            "status": "PASS", "evidence_id": "EV-A-T00-1", "required_artifacts": ["junit"]})
        write(rir / "EXECUTION/ACCEPTANCE.json", json.dumps(ira, ensure_ascii=False, indent=2) + chr(10))
        irs = json.loads((rir / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
        for row in irs.get("starts") or []:
            if row.get("start_id") == "START_00":
                row["integration_acceptance_id"] = "A-FAKE-INT"
        write(rir / "EXECUTION/STARTS.json", json.dumps(irs, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rir), "--write"])
        results.append({"step": "run:integration-redirect-negative",
                        "status": "PASS" if code != 0 and "integration acceptance" in out
                                  and "RUN_TASK_SET_MISMATCH" in out else "FAIL",
                        "detail": out[:600]})

        racc = committed_pkg("run-acceptance-drift")
        aa = json.loads((racc / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        for gate in aa.get("gates") or []:
            if gate.get("gate_id") == "A-T00-1":
                gate["required_artifacts"] = ["junit", "trace"]
        write(racc / "EXECUTION/ACCEPTANCE.json", json.dumps(aa, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", "T00",
                         "--root", str(racc), "--write"])
        results.append({"step": "run:acceptance-drift-negative",
                        "status": "PASS" if code != 0 and "PLAN_ACCEPTANCE_DRIFT" in out else "FAIL",
                        "detail": out[:500]})

        rfd = committed_pkg("run-task-field-drift")
        ft = json.loads((rfd / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for row in ft.get("tasks") or []:
            if row.get("task_id") == "T00":
                row["acceptance_ids"] = []
        write(rfd / "EXECUTION/TASKS.json", json.dumps(ft, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rfd)])
        results.append({"step": "run:task-field-drift-negative",
                        "status": "PASS" if code != 0 and "TASK_PLAN_FIELD_DRIFT" in out else "FAIL",
                        "detail": out[:500]})

        rplan = run_pkg("run-plan-scope-drift")
        pe = json.loads((rplan / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for row in pe.get("tasks") or []:
            if row.get("task_id") == "T01":
                row["write_paths"] = ["src/bootstrap/"]
        write(rplan / "construction/effective-plan.json", json.dumps(pe, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00",
                         "--root", str(rplan), "--write"])
        results.append({"step": "run:plan-scope-drift-negative",
                        "status": "PASS" if code != 0 and "PLAN_CONTENT_DRIFT" in out else "FAIL",
                        "detail": out[:500]})

        rseq = committed_pkg("run-sequential-task-done")
        write_evidence_plane(rseq)
        run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", "T00",
             "--root", str(rseq), "--write"])
        se = json.loads((rseq / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        for row in se.get("records") or []:
            if row.get("task_id") == "T01" and row.get("evidence_id") == "EV-A-T01-1":
                row["observed"] = "T01 evidence recorded after T00 DONE"
        write(rseq / "EXECUTION/EVIDENCE_INDEX.json", json.dumps(se, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", "T01",
             "--root", str(rseq), "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rseq), "--write"])
        results.append({"step": "run:sequential-task-done",
                        "status": "PASS" if code == 0 and '"status": "CLOSED"' in out else "FAIL",
                        "detail": out[:400]})

        rseq2 = committed_pkg("run-sequential-task-evidence")
        write_task_evidence(rseq2, "T00")
        run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", "T00",
             "--root", str(rseq2), "--write"])
        write_task_evidence(rseq2, "T01", integration=True)
        run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", "T01",
             "--root", str(rseq2), "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rseq2), "--write"])
        results.append({"step": "run:sequential-task-evidence",
                        "status": "PASS" if code == 0 and '"status": "CLOSED"' in out else "FAIL",
                        "detail": out[:500]})

        rg = committed_pkg("run-artifact-missing-negative")
        write_evidence_plane(rg)
        ge = json.loads((rg / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        ge["records"].append({
            "evidence_id": "EV-MISSING-ART", "task_id": "T00", "case_id": "A-T00-1",
            "result": "PASS", "candidate_tree": json.loads((rg / "state/RUN.json").read_text())["candidate"]["digest"],
            "source_tree": json.loads((rg / "state/RUN.json").read_text())["candidate"]["digest"],
            "run_id": "run-missing-art", "command": "pytest", "exit_code": 0,
            "artifacts": ["evidence/T00/junit.xml"], "expected": "x", "observed": "y"})
        write(rg / "EXECUTION/EVIDENCE_INDEX.json", json.dumps(ge, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", "T00",
                         "--root", str(rg), "--write"])
        results.append({"step": "run:artifact-missing-negative",
                        "status": "PASS" if code != 0 and "artifact file is missing" in out else "FAIL",
                        "detail": out[:500]})

        import onepack as _op_glob
        glob_ok = (_op_glob.OnePack._under_scopes("src/auth/auth.ts", ["src/auth/*.ts"])
                   and not _op_glob.OnePack._under_scopes("src/auth/nested/x.ts", ["src/auth/*.ts"])
                   and _op_glob.OnePack._under_scopes("src/auth/nested/x.ts", ["src/auth/**/*.ts"])
                   and _op_glob.OnePack._under_scopes("src/auth/nested/x.ts", ["src/auth/**"]))
        results.append({"step": "scope:glob-semantics",
                        "status": "PASS" if glob_ok else "FAIL",
                        "detail": "glob * != /, ** crosses /"})

        rst = run_pkg("run-task-receipt-stale")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rst), "--write"])
        write(rst / "src/bootstrap/README.md", "# bootstrap\n")
        write(rst / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rst), "--write"])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rst),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                 "--host-call-ref", f"host-{role}", "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rst, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "implementation"], cwd=rst, capture_output=True)
        sha_st = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rst, text=True,
                                capture_output=True).stdout.strip()
        run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rst), "--sha", sha_st, "--write"])
        write_evidence_plane(rst)
        for tid in ("T00", "T01"):
            run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", tid,
                 "--root", str(rst), "--write"])
        ev_st = json.loads((rst / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        ev_st["records"][0]["observed"] = "tampered after task-done"
        write(rst / "EXECUTION/EVIDENCE_INDEX.json", json.dumps(ev_st, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rst), "--write"])
        results.append({"step": "run:task-receipt-stale-negative",
                        "status": "PASS" if code != 0 and "TASK_DONE_RECEIPT_STALE" in out else "FAIL",
                        "detail": out[:500]})

        rv = run_pkg("run-revoked-freeze")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rv), "--write"])
        ra = json.loads((rv / "EXECUTION/AUTHORIZATION.json").read_text(encoding="utf-8"))
        ra["revoked_at"] = "2026-01-01T00:00:00Z"
        write(rv / "EXECUTION/AUTHORIZATION.json", json.dumps(ra, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rv), "--write"])
        results.append({"step": "run:revoked-freeze-negative",
                        "status": "PASS" if code != 0 and "AUTHORIZATION_REVOKED" in out else "FAIL",
                        "detail": out[:300]})

        rd = run_pkg("dispatch-revoked")
        rda = json.loads((rd / "EXECUTION/AUTHORIZATION.json").read_text(encoding="utf-8"))
        rda["revoked_at"] = "2026-01-01T00:00:00Z"
        write(rd / "EXECUTION/AUTHORIZATION.json", json.dumps(rda, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "dispatch", "START_00", "--root", str(rd)])
        results.append({"step": "dispatch:revoked-negative",
                        "status": "PASS" if code != 0 and "AUTHORIZATION_INVALID" in out else "FAIL",
                        "detail": out[:300]})

        rpz = run_pkg("run-paused-freeze")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rpz), "--write"])
        write(rpz / "EXECUTION/CHAIN.json", json.dumps({
            "schema_version": "1.0", "kind": "CHAIN", "chain_id": "C", "status": "PAUSED",
            "starts": ["START_00", "START_01"], "completed": [], "current": "START_00",
            "attempts": {}, "runs": {}, "stop_reason": "USER_STOP"}, ensure_ascii=False) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rpz), "--write"])
        results.append({"step": "run:paused-freeze-negative",
                        "status": "PASS" if code != 0 and "CHAIN_PAUSED" in out else "FAIL",
                        "detail": out[:300]})

        rb = run_pkg("run-dirty-baseline")
        write(rb / "src/bootstrap/README.md", "# pre-existing\n")
        write(rb / "src/auth/auth.ts", "export const token = 'fixture';\n")
        code, out = run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rb), "--write"])
        dirty = code != 0 and "RUN_BASELINE_DIRTY" in out
        code, out = run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rb),
                         "--write", "--adopt-existing"])
        adopted = code == 0
        code, out = run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rb), "--write"])
        no_delta = code != 0 and "RUN_NO_ADMITTED_DELTA" in out
        code, out = run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rb), "--write",
                         "--adopt-baseline"])
        rb_run = json.loads((rb / "state/RUN.json").read_text(encoding="utf-8"))
        rb_claims = rb_run.get("baseline_claims") if isinstance(rb_run.get("baseline_claims"), dict) else {}
        claims_ok = bool(rb_claims.get("T00")) and bool(rb_claims.get("T01"))
        results.append({"step": "run:baseline-policy",
                        "status": "PASS" if dirty and adopted and no_delta and code == 0
                                  and claims_ok else "FAIL",
                        "detail": (out[:180] + " | claims=" + str(rb_claims))})

        rbl = run_pkg("run-baseline-launder")
        write(rbl / "src/bootstrap/README.md", "# adopted bootstrap\n")
        write(rbl / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rbl),
             "--write", "--adopt-existing"])
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rbl), "--write", "--adopt-baseline"])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rbl),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                 "--host-call-ref", f"host-{role}", "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rbl, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "adopted baseline"], cwd=rbl, capture_output=True)
        sha_bl = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rbl, text=True,
                                capture_output=True).stdout.strip()
        run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rbl), "--sha", sha_bl, "--write"])
        write_evidence_plane(rbl)
        for tid in ("T00", "T01"):
            run([str(CHECKS / "onepack.py"), "run", "task-done", "--task", tid,
                 "--root", str(rbl), "--write"])
        bl_doc = json.loads((rbl / "state/RUN.json").read_text(encoding="utf-8"))
        bl_doc["baseline"]["worktree"] = []
        bl_body = {k: v for k, v in bl_doc["baseline"].items() if k != "digest"}
        bl_doc["baseline"]["digest"] = "sha256:" + __import__("hashlib").sha256(
            json.dumps(bl_body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        bl_doc.pop("baseline_policy", None)
        bl_doc.pop("baseline_claims", None)
        bl_doc.pop("baseline_preexisting", None)
        write(rbl / "state/RUN.json", json.dumps(bl_doc, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rbl), "--write"])
        bl_admission = str(bl_doc.get("admission_path") or "")
        if bl_admission and (rbl / bl_admission).is_file():
            adm = json.loads((rbl / bl_admission).read_text(encoding="utf-8"))
            adm["baseline"]["worktree"] = []
            adm_body = {k: v for k, v in adm.items() if k != "digest"}
            adm["digest"] = "sha256:" + __import__("hashlib").sha256(
                json.dumps(adm_body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            write(rbl / bl_admission, json.dumps(adm, ensure_ascii=False, indent=2) + chr(10))
            bl_doc["admission_digest"] = adm["digest"]
            write(rbl / "state/RUN.json", json.dumps(bl_doc, ensure_ascii=False, indent=2) + chr(10))
        code5, out5 = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rbl), "--write"])
        bl_doc.pop("admission_path", None)
        bl_doc.pop("admission_digest", None)
        write(rbl / "state/RUN.json", json.dumps(bl_doc, ensure_ascii=False, indent=2) + chr(10))
        code2, out2 = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rbl), "--write"])
        if bl_admission:
            (rbl / bl_admission).unlink(missing_ok=True)
        code3, out3 = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rbl), "--write"])
        results.append({"step": "run:baseline-launder-negative",
                        "status": "PASS" if code != 0 and "RUN_BASELINE_CLAIMS_MISSING" in out
                                  and code5 != 0 and "RUN_ADMISSION_INVALID" in out5
                                  and code2 != 0 and "RUN_ADMISSION_INVALID" in out2
                                  and code3 != 0 and "RUN_ADMISSION_INVALID" in out3 else "FAIL",
                        "detail": (out[:200] + " | " + out5[:200] + " | " + out2[:200] + " | " + out3[:200])})

        rmf = run_pkg("run-manifest-adopt")
        write(rmf / "src/bootstrap/tracked.txt", "one\n")
        run([str(CHECKS / "build_manifest.py"), "--root", str(rmf)])
        subprocess.run(["git", "add", "-A"], cwd=rmf, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "tracked"], cwd=rmf, capture_output=True)
        write(rmf / "src/bootstrap/tracked.txt", "two\n")
        code, out = run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rmf),
                         "--write", "--adopt-existing"])
        results.append({"step": "run:manifest-adopt",
                        "status": "PASS" if code == 0 and '"status": "ADMITTED"' in out else "FAIL",
                        "detail": out[:400]})

        rw = run_pkg("run-rework")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rw), "--write"])
        write(rw / "src/bootstrap/README.md", "# first\n")
        write(rw / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rw), "--write"])
        run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rw), "--role", "A",
             "--verdict", "REJECT", "--reviewer", "reviewer-a", "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "run", "rework", "--root", str(rw), "--write"])
        rework_ok = code == 0 and '"status": "ADMITTED"' in out
        write(rw / "src/bootstrap/README.md", "# second\n")
        code, out = run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rw), "--write"])
        results.append({"step": "run:rework",
                        "status": "PASS" if rework_ok and code == 0 and '"status": "FROZEN"' in out else "FAIL",
                        "detail": out[:300]})

        crj = run_pkg("chain-rework-resume")
        cja = json.loads((crj / "EXECUTION/AUTHORIZATION.json").read_text(encoding="utf-8"))
        cja["scope"] = {"starts": ["START_00", "START_01"]}
        write(crj / "EXECUTION/AUTHORIZATION.json", json.dumps(cja, ensure_ascii=False, indent=2) + chr(10))
        write(crj / "construction/CHAIN_PLAN.json", json.dumps({
            "schema_version": "1.0", "kind": "CHAIN_PLAN", "chain_id": "CHAIN-REWORK",
            "status": "APPROVED", "approved_by": "fixture-owner",
            "approved_at": "2026-11-26T00:00:00Z", "starts": ["START_00", "START_01"],
            "budget": {"max_starts": 2, "max_attempts_per_start": 2,
                       "deadline": "2030-01-01T00:00:00Z"},
            "high_risk": {"default": "DENY", "allowed": [],
                          "forbidden": ["production_release", "real_payment", "irreversible_migration"]},
            "stop_conditions": ["VERIFY_FAILED", "BUDGET_EXCEEDED", "DEADLINE", "HIGH_RISK",
                                "REVIEW_REJECTED", "COGNITION_FAILED", "USER_STOP"],
            "authorization_ref": "AUTH-RUN"}, ensure_ascii=False, indent=2) + chr(10))
        subprocess.run(["git", "add", "-A"], cwd=crj, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "chain plan"], cwd=crj, capture_output=True)
        run([str(CHECKS / "onepack.py"), "chain", "start", "--root", str(crj), "--write"])
        write(crj / "src/bootstrap/README.md", "# first\n")
        write(crj / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(crj), "--write"])
        run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(crj), "--role", "A",
             "--verdict", "REJECT", "--reviewer", "reviewer-a", "--write"])
        write(crj / "EXECUTION/CHAIN.json", json.dumps({
            "schema_version": "1.0", "kind": "CHAIN", "chain_id": "C", "status": "PAUSED",
            "starts": ["START_00", "START_01"], "completed": [], "current": "START_00",
            "chain_plan_digest": "sha256:" + __import__("hashlib").sha256(
                (crj / "construction/CHAIN_PLAN.json").read_bytes()).hexdigest(),
            "attempts": {}, "runs": {}, "stop_reason": "USER_STOP"}, ensure_ascii=False) + chr(10))
        rcode, rout = run([str(CHECKS / "onepack.py"), "run", "rework", "--root", str(crj), "--write"])
        scode, sout = run([str(CHECKS / "onepack.py"), "chain", "resume", "--root", str(crj), "--write"])
        results.append({"step": "chain:paused-rework-resume",
                        "status": "PASS" if rcode == 0 and scode == 0 and '"status": "RUNNING"' in sout else "FAIL",
                        "detail": (rout[:180] + " | " + sout[:180])})

        rab = run_pkg("run-abort")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rab), "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "run", "abort", "--root", str(rab), "--write"])
        results.append({"step": "run:abort",
                        "status": "PASS" if code == 0 and '"status": "ABORTED"' in out else "FAIL",
                        "detail": out[:300]})

        rc = run_pkg("run-candidate-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rc), "--write"])
        write(rc / "src/bootstrap/README.md", "# before freeze\n")
        write(rc / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rc), "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rc, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "frozen implementation"], cwd=rc, capture_output=True)
        write(rc / "src/bootstrap/EXTRA.md", "# after freeze\n")
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rc),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer, "--write"])
        sha_c = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rc, text=True,
                               capture_output=True).stdout.strip()
        code, out = run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rc), "--sha", sha_c])
        results.append({"step": "run:candidate-negative",
                        "status": "PASS" if code != 0 and ("RUN_COMMIT_MISSING_CANDIDATE" in out
                                                           or "RUN_CANDIDATE_CHANGED" in out) else "FAIL",
                        "detail": out[:300]})

        ra = run_pkg("run-active-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(ra), "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00",
                         "--root", str(ra), "--write"])
        results.append({"step": "run:active-negative",
                        "status": "PASS" if code != 0 and "RUN_ACTIVE" in out else "FAIL",
                        "detail": out[:300]})

        ri = run_pkg("run-independent-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(ri), "--write"])
        write(ri / "src/bootstrap/README.md", "# work\n")
        write(ri / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(ri), "--write"])
        run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(ri), "--role", "A",
             "--verdict", "PASS", "--reviewer", "same", "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(ri), "--role", "B",
                         "--verdict", "PASS", "--reviewer", "same", "--write"])
        results.append({"step": "run:reviewer-independence-negative",
                        "status": "PASS" if code != 0 and "REVIEWER_NOT_INDEPENDENT" in out else "FAIL",
                        "detail": out[:300]})

        rd = run_pkg("run-close-status-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rd), "--write"])
        write(rd / "src/bootstrap/README.md", "# work\n")
        write(rd / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rd), "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rd), "--write"])
        results.append({"step": "run:close-before-commit-negative",
                        "status": "PASS" if code != 0 and "RUN_STATUS" in out else "FAIL",
                        "detail": out[:300]})

        rq = run_pkg("run-acceptance-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rq), "--write"])
        write(rq / "src/bootstrap/README.md", "# work\n")
        write(rq / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rq), "--write"])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rq),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer, "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rq, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "implementation"], cwd=rq, capture_output=True)
        sha_q = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rq, text=True,
                               capture_output=True).stdout.strip()
        run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rq), "--sha", sha_q, "--write"])
        tq = json.loads((rq / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for row in tq.get("tasks") or []:
            if row.get("start_id") == "START_00":
                row["status"] = "DONE"
        write(rq / "EXECUTION/TASKS.json", json.dumps(tq, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "close", "--root", str(rq), "--write"])
        results.append({"step": "run:acceptance-not-passed-negative",
                        "status": "PASS" if code != 0 and "ACCEPTANCE_NOT_PASSED" in out else "FAIL",
                        "detail": out[:300]})

        rf = run_pkg("run-forged-state-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rf), "--write"])
        write(rf / "src/bootstrap/README.md", "# work\n")
        write(rf / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rf), "--write"])
        doc = json.loads((rf / "state/RUN.json").read_text(encoding="utf-8"))
        doc["candidate"]["digest"] = "sha256:forged"
        write(rf / "state/RUN.json", json.dumps(doc, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rf)])
        results.append({"step": "run:forged-state-negative",
                        "status": "PASS" if code != 0 and "RUN_CANDIDATE_INVALID" in out else "FAIL",
                        "detail": out[:400]})

        rni = run_pkg("run-no-implementation-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rni), "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rni), "--write"])
        results.append({"step": "run:no-implementation-negative",
                        "status": "PASS" if code != 0 and "RUN_NO_IMPLEMENTATION" in out else "FAIL",
                        "detail": out[:300]})

        ro = run_pkg("run-out-of-scope-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(ro), "--write"])
        write(ro / "README.md", "# outside write scope\n")
        code, out = run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(ro), "--write"])
        results.append({"step": "run:out-of-scope-negative",
                        "status": "PASS" if code != 0 and "RUN_OUT_OF_SCOPE_PATH" in out else "FAIL",
                        "detail": out[:300]})

        rfc = run_pkg("run-forged-commit-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(rfc), "--write"])
        write(rfc / "src/bootstrap/README.md", "# work\n")
        write(rfc / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(rfc), "--write"])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(rfc),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer, "--write"])
        subprocess.run(["git", "add", "-A"], cwd=rfc, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "implementation"], cwd=rfc, capture_output=True)
        sha_fc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=rfc, text=True,
                                capture_output=True).stdout.strip()
        run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(rfc), "--sha", sha_fc, "--write"])
        fdoc = json.loads((rfc / "state/RUN.json").read_text(encoding="utf-8"))
        if isinstance(fdoc.get("commit"), dict):
            fdoc["commit"]["sha"] = "0" * 40
        write(rfc / "state/RUN.json", json.dumps(fdoc, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rfc)])
        results.append({"step": "run:forged-commit-negative",
                        "status": "PASS" if code != 0 and "RUN_COMMIT_INVALID" in out else "FAIL",
                        "detail": out[:400]})

        rclose = Path(td) / "run-forged-closed"
        shutil.copytree(rfc, rclose)
        cdoc = json.loads((rclose / "state/RUN.json").read_text(encoding="utf-8"))
        cdoc["commit"]["sha"] = sha_fc
        cdoc["commit"]["tree"] = subprocess.run(
            ["git", "rev-parse", f"{sha_fc}^{{tree}}"], cwd=rclose, text=True,
            capture_output=True).stdout.strip()
        cdoc["status"] = "CLOSED"
        cdoc["closed_at"] = "2026-11-27T00:00:00Z"
        write(rclose / "state/RUN.json", json.dumps(cdoc, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rclose)])
        results.append({"step": "run:forged-closed-negative",
                        "status": "PASS" if code != 0 and "RUN_CLOSURE_BASIS" in out
                                  and "RUN_CLOSE_GATE_MISSING" in out else "FAIL",
                        "detail": out[:500]})

        red = run_pkg("run-evidence-drift-negative")
        run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00", "--root", str(red), "--write"])
        write(red / "src/bootstrap/README.md", "# work\n")
        write(red / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(red), "--write"])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(red),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                 "--host-call-ref", f"host-{role}", "--write"])
        subprocess.run(["git", "add", "-A"], cwd=red, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "implementation"], cwd=red, capture_output=True)
        sha_red = subprocess.run(["git", "rev-parse", "HEAD"], cwd=red, text=True,
                                 capture_output=True).stdout.strip()
        run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(red), "--sha", sha_red, "--write"])
        close_run_with_evidence(red)
        t_red = json.loads((red / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        t_red["tasks"][0]["title"] = "tampered after close"
        write(red / "EXECUTION/TASKS.json", json.dumps(t_red, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(red)])
        results.append({"step": "run:evidence-drift-negative",
                        "status": "PASS" if code != 0 and "RUN_EVIDENCE_DRIFT" in out else "FAIL",
                        "detail": out[:400]})

        rtg = Path(td) / "run-task-gate-tamper"
        shutil.copytree(rp, rtg)
        tg_path = rtg / "EXECUTION/GATES/TASK-T00.json"
        tg = json.loads(tg_path.read_text(encoding="utf-8"))
        tg["gate_result"]["result"] = "FAIL"
        body = {k: v for k, v in tg.items() if k != "receipt_digest"}
        tg["receipt_digest"] = "sha256:" + __import__("hashlib").sha256(
            json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        write(tg_path, json.dumps(tg, ensure_ascii=False, indent=2) + chr(10))
        rg_doc = json.loads((rtg / "state/RUN.json").read_text(encoding="utf-8"))
        rg_doc["task_receipts"]["T00"]["digest"] = tg["receipt_digest"]
        write(rtg / "state/RUN.json", json.dumps(rg_doc, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rtg)])
        results.append({"step": "run:task-gate-tamper-negative",
                        "status": "PASS" if code != 0 and "RUN_TASK_RECEIPT_INVALID" in out else "FAIL",
                        "detail": out[:400]})

        rcg = Path(td) / "run-close-gate-digest-tamper"
        shutil.copytree(rp, rcg)
        cg_doc = json.loads((rcg / "state/RUN.json").read_text(encoding="utf-8"))
        cg_doc["close_gate"]["digest"] = "sha256:forged"
        write(rcg / "state/RUN.json", json.dumps(cg_doc, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rcg)])
        results.append({"step": "run:close-gate-digest-negative",
                        "status": "PASS" if code != 0 and "RUN_CLOSE_GATE_INVALID" in out else "FAIL",
                        "detail": out[:400]})

        ch = run_pkg("run-chain")
        ca = json.loads((ch / "EXECUTION/AUTHORIZATION.json").read_text(encoding="utf-8"))
        ca["scope"] = {"starts": ["START_00", "START_01"]}
        write(ch / "EXECUTION/AUTHORIZATION.json", json.dumps(ca, ensure_ascii=False, indent=2) + chr(10))
        write(ch / "construction/CHAIN_PLAN.json", json.dumps({
            "schema_version": "1.0", "kind": "CHAIN_PLAN", "chain_id": "CHAIN-FIXTURE",
            "status": "APPROVED", "approved_by": "fixture-owner",
            "approved_at": "2026-11-26T00:00:00Z", "starts": ["START_00", "START_01"],
            "budget": {"max_starts": 2, "max_attempts_per_start": 1,
                       "deadline": "2030-01-01T00:00:00Z"},
            "high_risk": {"default": "DENY", "allowed": [],
                          "forbidden": ["production_release", "real_payment", "irreversible_migration"]},
            "stop_conditions": ["VERIFY_FAILED", "BUDGET_EXCEEDED", "DEADLINE", "HIGH_RISK",
                                "REVIEW_REJECTED", "COGNITION_FAILED", "USER_STOP"],
            "authorization_ref": "AUTH-RUN"}, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "build_manifest.py"), "--root", str(ch)])
        subprocess.run(["git", "add", "-A"], cwd=ch, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "chain plan"], cwd=ch, capture_output=True)
        code, out = run([str(CHECKS / "onepack.py"), "chain", "start", "--root", str(ch), "--write"])
        start_ok = code == 0 and '"status": "RUNNING"' in out
        crash = Path(td) / "chain-crash-recover"
        shutil.copytree(ch, crash)
        (crash / "EXECUTION/CHAIN.json").unlink()
        rcode, rout = run([str(CHECKS / "onepack.py"), "chain", "recover", "--root", str(crash), "--write"])
        results.append({"step": "chain:crash-recover",
                        "status": "PASS" if rcode == 0 and '"status": "RUNNING"' in rout else "FAIL",
                        "detail": rout[:300]})

        cab = Path(td) / "chain-abort"
        shutil.copytree(ch, cab)
        acode, aout = run([str(CHECKS / "onepack.py"), "run", "abort", "--root", str(cab), "--write"])
        astatus = run([str(CHECKS / "onepack.py"), "chain", "status", "--root", str(cab)])[1]
        averify = run([str(CHECKS / "onepack.py"), "verify", "--root", str(cab)])[0]
        results.append({"step": "chain:abort",
                        "status": "PASS" if acode == 0 and '"stop_reason": "ABORTED"' in astatus and averify == 0 else "FAIL",
                        "detail": (aout[:160] + " | " + astatus[:220])})

        cst = Path(td) / "chain-stop-active"
        shutil.copytree(ch, cst)
        scode, sout = run([str(CHECKS / "onepack.py"), "chain", "stop", "--root", str(cst), "--write"])
        run_doc = json.loads((cst / "state/RUN.json").read_text(encoding="utf-8"))
        sverify = run([str(CHECKS / "onepack.py"), "verify", "--root", str(cst)])[0]
        results.append({"step": "chain:stop-active",
                        "status": "PASS" if scode == 0 and run_doc.get("status") == "ABORTED" and sverify == 0 else "FAIL",
                        "detail": sout[:300]})

        ccm = Path(td) / "chain-stop-committed"
        shutil.copytree(ch, ccm)
        cdoc = json.loads((ccm / "state/RUN.json").read_text(encoding="utf-8"))
        cdoc["status"] = "COMMITTED"
        write(ccm / "state/RUN.json", json.dumps(cdoc, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "chain", "stop", "--root", str(ccm), "--write"])
        results.append({"step": "chain:stop-committed-negative",
                        "status": "PASS" if code != 0 and "CHAIN_STOP_COMMITTED_RUN" in out else "FAIL",
                        "detail": out[:300]})
        write(ch / "src/bootstrap/README.md", "# chain work\n")
        write(ch / "src/auth/auth.ts", "export const token = 'fixture';\n")
        run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(ch), "--write"])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(ch),
                 "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                 "--host-call-ref", f"host-{role}", "--write"])
        subprocess.run(["git", "add", "-A"], cwd=ch, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "chain implementation"], cwd=ch, capture_output=True)
        sha_ch = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ch, text=True,
                                capture_output=True).stdout.strip()
        run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(ch), "--sha", sha_ch, "--write"])
        close_run_with_evidence(ch)
        ccb = Path(td) / "chain-closure-basis-negative"
        shutil.copytree(ch, ccb)
        cb_doc = json.loads((ccb / "state/RUN.json").read_text(encoding="utf-8"))
        cb_doc["closure_basis"] = "PACKAGE_CLAIM"
        write(ccb / "state/RUN.json", json.dumps(cb_doc, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "chain", "advance", "--root", str(ccb), "--write"])
        results.append({"step": "chain:closure-basis-negative",
                        "status": "PASS" if code != 0 and "CHAIN_CLOSURE_NOT_EVIDENCED" in out else "FAIL",
                        "detail": out[:300]})
        crc = Path(td) / "chain-recover-claimed"
        shutil.copytree(ch, crc)
        crc_doc = json.loads((crc / "state/RUN.json").read_text(encoding="utf-8"))
        crc_doc["status"] = "CLOSED_CLAIMED"
        crc_doc["closure_basis"] = "PACKAGE_CLAIM"
        write(crc / "state/RUN.json", json.dumps(crc_doc, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "chain", "recover", "--root", str(crc), "--write"])
        results.append({"step": "chain:recover-claimed-negative",
                        "status": "PASS" if code != 0 and "CHAIN_CLOSURE_NOT_EVIDENCED" in out else "FAIL",
                        "detail": out[:300]})
        ce2e = Path(td) / "chain-e2e-two-starts"
        shutil.copytree(ch, ce2e)
        write_cognition_receipt(ce2e, "START_01")
        e2e_codes = [run([str(CHECKS / "onepack.py"), "chain", "advance", "--root", str(ce2e), "--write"])[0]]
        write(ce2e / "src/booking/booking.ts", "export const booking = 'fixture';\n")
        e2e_codes.append(run([str(CHECKS / "onepack.py"), "run", "freeze", "--root", str(ce2e), "--write"])[0])
        for role, reviewer in (("A", "reviewer-a"), ("B", "reviewer-b")):
            e2e_codes.append(run([str(CHECKS / "onepack.py"), "run", "review", "--root", str(ce2e),
                                  "--role", role, "--verdict", "PASS", "--reviewer", reviewer,
                                  "--host-call-ref", f"host-{role}", "--write"])[0])
        subprocess.run(["git", "add", "-A"], cwd=ce2e, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "start01"], cwd=ce2e, capture_output=True)
        sha_e2e = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ce2e, text=True,
                                 capture_output=True).stdout.strip()
        e2e_codes.append(run([str(CHECKS / "onepack.py"), "run", "commit", "--root", str(ce2e),
                              "--sha", sha_e2e, "--write"])[0])
        e2e_close, e2e_out, _ = close_run_with_evidence(ce2e)
        e2e_advance, e2e_adv_out = run([str(CHECKS / "onepack.py"), "chain", "advance", "--root", str(ce2e), "--write"])
        e2e_verify = run([str(CHECKS / "onepack.py"), "verify", "--root", str(ce2e)])[0]
        results.append({"step": "chain:e2e-two-starts",
                        "status": "PASS" if all(c == 0 for c in e2e_codes) and e2e_close == 0
                                  and e2e_advance == 0 and '"status": "COMPLETE"' in e2e_adv_out
                                  and e2e_verify == 0 else "FAIL",
                        "detail": (e2e_out[:180] + " | " + e2e_adv_out[:260])})
        write_cognition_receipt(ch, "START_01")
        code, out = run([str(CHECKS / "onepack.py"), "chain", "advance", "--root", str(ch), "--write"])
        scode, sout = run([str(CHECKS / "onepack.py"), "chain", "status", "--root", str(ch)])
        results.append({"step": "chain:start-advance",
                        "status": "PASS" if start_ok and code == 0 and "START_01" in out
                                  and scode == 0 and '"current": "START_01"' in sout else "FAIL",
                        "detail": (out[:600] + " | " + sout[:600])})

        cf = Path(td) / "chain-forged-complete"
        shutil.copytree(ch, cf)
        forged = json.loads((cf / "EXECUTION/CHAIN.json").read_text(encoding="utf-8"))
        forged.update({"status": "COMPLETE", "completed": ["START_00", "START_01"], "current": None})
        write(cf / "EXECUTION/CHAIN.json", json.dumps(forged, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(cf)])
        results.append({"step": "chain:forged-complete-negative",
                        "status": "PASS" if code != 0 and "CHAIN_STATE_INVALID" in out else "FAIL",
                        "detail": out[:400]})

        cfake = Path(td) / "chain-fake-run"
        shutil.copytree(ch, cfake)
        fs = json.loads((cfake / "EXECUTION/CHAIN.json").read_text(encoding="utf-8"))
        base_run = dict((fs.get("runs") or {}).get("START_00") or {})
        fs.update({"status": "COMPLETE", "completed": ["START_00", "START_01"], "current": None})
        fs["runs"] = {**(fs.get("runs") or {}), "START_01": dict(base_run, start_id="START_01")}
        write(cfake / "EXECUTION/CHAIN.json", json.dumps(fs, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(cfake)])
        results.append({"step": "chain:fake-run-negative",
                        "status": "PASS" if code != 0 and "CHAIN_STATE_INVALID" in out else "FAIL",
                        "detail": out[:400]})

        cm = Path(td) / "chain-malformed-recover"
        shutil.copytree(ch, cm)
        ms = json.loads((cm / "EXECUTION/CHAIN.json").read_text(encoding="utf-8"))
        ms["completed"] = 5
        write(cm / "EXECUTION/CHAIN.json", json.dumps(ms, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "chain", "recover", "--root", str(cm), "--write"])
        results.append({"step": "chain:malformed-recover-negative",
                        "status": "PASS" if code != 0 and "CHAIN_STATE_INVALID" in out and "Traceback" not in out else "FAIL",
                        "detail": out[:300]})

        cw = Path(td) / "chain-wrong-starts-recover"
        shutil.copytree(ch, cw)
        ws = json.loads((cw / "EXECUTION/CHAIN.json").read_text(encoding="utf-8"))
        ws["starts"] = ["START_00"]
        write(cw / "EXECUTION/CHAIN.json", json.dumps(ws, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "chain", "recover", "--root", str(cw), "--write"])
        results.append({"step": "chain:wrong-starts-recover-negative",
                        "status": "PASS" if code != 0 and "CHAIN_STATE_INVALID" in out else "FAIL",
                        "detail": out[:300]})

        cl = run_pkg("chain-lock")
        write(cl / "state/RUN.lock", "held\n")
        code, out = run([str(CHECKS / "onepack.py"), "chain", "start", "--root", str(cl), "--write"])
        results.append({"step": "chain:lock-negative",
                        "status": "PASS" if code != 0 and ("RUN_BUSY" in out or "COORDINATOR_BUSY" in out) else "FAIL",
                        "detail": out[:300]})

        crr = Path(td) / "chain-malformed-receipt-recover"
        shutil.copytree(ch, crr)
        receipt_path = crr / "EXECUTION/CHAIN_RUNS/START_00.json"
        if receipt_path.is_file():
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["start_id"] = "START_XX"
            write(receipt_path, json.dumps(receipt, ensure_ascii=False, indent=2) + chr(10))
            code, out = run([str(CHECKS / "onepack.py"), "chain", "recover", "--root", str(crr), "--write"])
        else:
            code, out = 0, "receipt missing"
        results.append({"step": "chain:malformed-receipt-recover-negative",
                        "status": "PASS" if code != 0 and "CHAIN_RECOVERY_UNSAFE" in out else "FAIL",
                        "detail": out[:300]})

        ce = run_pkg("chain-expired-auth")
        ea = json.loads((ce / "EXECUTION/AUTHORIZATION.json").read_text(encoding="utf-8"))
        ea["expires_at"] = "2020-01-01T00:00:00Z"
        write(ce / "EXECUTION/AUTHORIZATION.json", json.dumps(ea, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "run", "begin", "--start", "START_00",
                         "--root", str(ce), "--write"])
        results.append({"step": "chain:expired-auth-negative",
                        "status": "PASS" if code != 0 and "AUTHORIZATION_EXPIRED" in out else "FAIL",
                        "detail": out[:300]})

        cr = Path(td) / "chain-pause-resume"
        shutil.copytree(ch, cr)
        run([str(CHECKS / "onepack.py"), "chain", "pause", "--root", str(cr), "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "chain", "resume", "--root", str(cr), "--write"])
        results.append({"step": "chain:pause-resume",
                        "status": "PASS" if code == 0 and '"status": "RUNNING"' in out else "FAIL",
                        "detail": out[:300]})

        # Cognition gate: no receipt, no dispatch; a challenge/attest receipt
        # opens it; changing the brief closes it again.
        cog = Path(td) / "chain-cognition"
        shutil.copytree(chain, cog)
        (cog / "EXECUTION/COGNITION_RECEIPTS.json").write_text(
            json.dumps({"schema_version": "1.0", "generation": 0, "receipts": []}) + chr(10),
            encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(cog)])
        results.append({"step": "cognition:missing-receipt-negative",
                        "status": "PASS" if code != 0 and "COGNITION_RECEIPT_MISSING" in out else "FAIL",
                        "detail": out[:400]})
        nocontract = Path(td) / "chain-cognition-no-contract"
        shutil.copytree(cog, nocontract)
        (nocontract / "EXECUTION/COGNITION_CONTRACT.json").unlink()
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(nocontract)])
        results.append({"step": "cognition:contract-missing-negative",
                        "status": "PASS" if code != 0 and "COGNITION_CONTRACT_MISSING" in out else "FAIL",
                        "detail": out[:400]})
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "brief",
                         "--root", str(cog), "--start", "START_00"])
        results.append({"step": "cognition:brief",
                        "status": "PASS" if code == 0 and "COGNITION BRIEF" in out and "brief_digest" in out else "FAIL",
                        "detail": out[:300]})
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "challenge",
                         "--root", str(cog), "--start", "START_00", "--write"])
        challenge = json.loads(out) if code == 0 and out.strip().startswith("{") else {}
        answers = {"challenge_id": challenge.get("challenge_id"),
                   "brief_digest": challenge.get("brief_digest"),
                   "brief_sha256": challenge.get("brief_sha256"),
                   "run_id": "cognition-test", "agent": "fixture-agent", "answers": []}
        import sys as _sys
        _sys.path.insert(0, str(CHECKS))
        import onepack as _onepack
        brief = _onepack.OnePack(cog).cognition_brief("START_00")
        answers["answers"] = [{"object_id": o["object_id"],
                               "core_f": next(x["F"] for x in brief["objects"] if x["object_id"] == o["object_id"]),
                               "R": next(x.get("R") or [] for x in brief["objects"] if x["object_id"] == o["object_id"]),
                               "A": next(x.get("A") or [] for x in brief["objects"] if x["object_id"] == o["object_id"]),
                               "S": next(x.get("S") or [] for x in brief["objects"] if x["object_id"] == o["object_id"])}
                              for o in challenge.get("objects") or []]
        ans_path = cog / "state/cognition/answers-START_00.json"
        ans_path.parent.mkdir(parents=True, exist_ok=True)
        f_only = dict(answers)
        f_only["answers"] = [{"object_id": row["object_id"], "core_f": row["core_f"]}
                             for row in answers["answers"]]
        f_path = cog / "state/cognition/answers-f-only.json"
        f_path.write_text(json.dumps(f_only, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        fcode, fout = run([str(CHECKS / "onepack.py"), "cognition", "attest",
                           "--root", str(cog), "--start", "START_00",
                           "--answers", str(f_path.relative_to(cog))])
        results.append({"step": "cognition:ras-required-negative",
                        "status": "PASS" if fcode != 0 and "UNCERTAIN" in fout
                                  and "CORE_RAS_MISMATCH" in fout else "FAIL",
                        "detail": fout[:500]})
        ans_path.write_text(json.dumps(answers, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "attest",
                         "--root", str(cog), "--start", "START_00",
                         "--answers", str(ans_path.relative_to(cog)), "--write"])
        results.append({"step": "cognition:attest-positive",
                        "status": "PASS" if code == 0 and "RELIABLE" in out else "FAIL",
                        "detail": out[:400]})
        # M4-5: a valid authorization + cognition receipt makes dispatch --write
        # produce the START packet and RUN_PROTOCOL in the package.
        dpy = Path(td) / "chain-dispatch-packet"
        shutil.copytree(cog, dpy)
        prepare_run_package(dpy)
        dcode, dout = run([str(CHECKS / "onepack.py"), "dispatch", "START_00",
                           "--root", str(dpy), "--write"])
        packet_path = dpy / "state/packets/START_00.json"
        packet = json.loads(packet_path.read_text(encoding="utf-8")) if packet_path.is_file() else {}
        protocol = (dpy / "RUN_PROTOCOL.md").read_text(encoding="utf-8") \
            if (dpy / "RUN_PROTOCOL.md").is_file() else ""
        dispatch_ok = (dcode == 0 and packet.get("schema_version") == "1.0"
                       and packet.get("start_id") == "START_00"
                       and str(packet.get("packet_digest") or "").startswith("sha256:")
                       and str(packet.get("cognition_receipt") or "").startswith("COG-RCPT")
                       and "RUN_PROTOCOL" in protocol)
        results.append({"step": "dispatch:start-packet-write",
                        "status": "PASS" if dispatch_ok else "FAIL",
                        "detail": f"code={dcode} packet={bool(packet)} protocol={bool(protocol)} "
                                  f"{dout[:300]}"})
        sys.path.insert(0, str(CHECKS))
        import cognition as _cog
        import onepack as _onepack_cog
        fake_brief = {"brief_digest": "sha256:fake", "start_id": "S",
                      "objects": [{"object_id": "O1", "kind": "OBJECT", "F": "core",
                                   "R": [], "A": [], "S": []}]}
        fake_challenge = {"objects": [{"object_id": "O1"}], "brief_digest": "sha256:fake"}
        no_axis = _cog.grade_challenge(
            fake_brief, fake_challenge,
            {"answers": [{"object_id": "O1", "core_f": "core", "R": [], "A": [], "S": []}]},
            {"require_ras": True})
        no_axis_rejected = no_axis.get("result") == "UNCERTAIN" and no_axis.get("ras_objects") == 0
        two_brief = {"brief_digest": "sha256:fake2", "start_id": "S",
                     "objects": [
                         {"object_id": "O1", "kind": "OBJECT", "F": "first",
                          "R": ["rel-one", "rel-one-b"], "A": ["act-one", "act-one-b"],
                          "S": ["state-one", "state-one-b"]},
                         {"object_id": "O2", "kind": "OBJECT", "F": "second",
                          "R": ["rel-two", "rel-two-b"], "A": ["act-two", "act-two-b"],
                          "S": ["state-two", "state-two-b"]}]}
        two_challenge = {"objects": [{"object_id": "O1"}, {"object_id": "O2"}],
                         "brief_digest": "sha256:fake2"}
        union_result = _cog.grade_challenge(
            two_brief, two_challenge,
            {"answers": [
                {"object_id": "O1", "core_f": "first",
                 "R": ["rel-one", "rel-two"], "A": ["act-one", "act-two"],
                 "S": ["state-one", "state-two"]},
                {"object_id": "O2", "core_f": "second",
                 "R": ["rel-one", "rel-two"], "A": ["act-one", "act-two"],
                 "S": ["state-one", "state-two"]}]},
            {"require_ras": True})
        union_rejected = union_result.get("result") == "UNCERTAIN"
        string_union = _cog.grade_challenge(
            two_brief, two_challenge,
            {"answers": [
                {"object_id": "O1", "core_f": "first",
                 "R": ["rel-one rel-two"], "A": ["act-one act-two"],
                 "S": ["state-one state-two"]},
                {"object_id": "O2", "core_f": "second",
                 "R": ["rel-two rel-one"], "A": ["act-two act-one"],
                 "S": ["state-two state-one"]}]},
            {"require_ras": True})
        string_union_rejected = string_union.get("result") == "UNCERTAIN"
        shared_token = _cog.grade_challenge(
            {"brief_digest": "sha256:fake3", "start_id": "S",
             "objects": [{"object_id": "O1", "F": "first",
                          "R": ["rel-a", "rel-b"], "A": ["act-a"], "S": ["state-a"]}]},
            {"objects": [{"object_id": "O1"}], "brief_digest": "sha256:fake3"},
            {"answers": [{"object_id": "O1", "core_f": "first",
                          "R": ["rel-c"], "A": ["act-a"], "S": ["state-a"]}]},
            {"require_ras": True})
        shared_token_rejected = shared_token.get("result") == "UNCERTAIN"
        cog_contract = _onepack_cog.OnePack(cog).cognition_contract()
        floor_ok = (cog_contract.get("enabled") is True
                    and float(cog_contract.get("core_ras_similarity") or 0) >= 0.6
                    and int(cog_contract.get("pass_percent") or 0) >= 80)
        receipt_ok = False
        try:
            receipts = json.loads((cog / "EXECUTION/COGNITION_RECEIPTS.json").read_text(encoding="utf-8"))
            latest = (receipts.get("receipts") or [])[-1]
            receipt_ok = latest.get("ras_percent") is not None and latest.get("ras_floor") is not None
        except Exception:
            receipt_ok = False
        results.append({"step": "cognition:ras-hardening",
                        "status": "PASS" if (no_axis_rejected and union_rejected
                                             and string_union_rejected and shared_token_rejected
                                             and floor_ok and receipt_ok) else "FAIL",
                        "detail": f"no_axis={no_axis_rejected} union={union_rejected} "
                                  f"string_union={string_union_rejected} shared={shared_token_rejected} "
                                  f"floor={floor_ok} receipt={receipt_ok} "
                                  f"contract={cog_contract.get('core_ras_similarity')}"})
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(cog)])
        results.append({"step": "cognition:receipt-opens-start",
                        "status": "PASS" if code == 0 else "FAIL",
                        "detail": out[:300]})
        eff = json.loads((cog / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in eff.get("tasks") or []:
            if task.get("task_id") == "T00":
                task["observable_outcome"] = "A different outcome after the receipt"
        (cog / "construction/effective-plan.json").write_text(
            json.dumps(eff, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(cog)])
        results.append({"step": "cognition:stale-receipt-negative",
                        "status": "PASS" if code != 0 and "COGNITION_RECEIPT_STALE" in out else "FAIL",
                        "detail": out[:400]})
        # MODEL index pipeline: empty MODEL fails; model_refs reach the brief;
        # a zero-score receipt is rejected; a reviewer verdict change invalidates
        # the stored team gate.
        em = Path(td) / "chain-model-empty"
        shutil.copytree(chain, em)
        model = em / "MODEL"; model.mkdir()
        for name, payload in {
            "objects.json": {"objects": []}, "transactions.json": {"transactions": []},
            "roles.json": {"roles": []}, "journeys.json": {"journeys": []},
            "pages.json": {"pages": []}, "providers.json": {"providers": []},
            "ledger.json": {"accounts": ["cash"], "entry_types": ["payment"],
                            "reversal": ["refund"], "reconciliation": ["daily"], "invariants": ["balanced"]},
        }.items():
            write(model / name, json.dumps({"schema_version": "1.0", **payload}))
        run([str(CHECKS / "model_index.py"), "--root", str(em), "--write"])
        ee = json.loads((em / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ee["profile"] = "commerce"; ee["hardening"] = True
        write(em / "construction/effective-plan.json", json.dumps(ee, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(em)])
        results.append({"step": "model-gate:empty-negative",
                        "status": "PASS" if code != 0 and ("MODEL_EMPTY" in out or "MODEL_GATE_FAILED" in out) else "FAIL",
                        "detail": out[:400]})

        mreq = Path(td) / "chain-model-required"
        shutil.copytree(chain, mreq)
        meq = json.loads((mreq / "construction/effective-plan.json").read_text(encoding="utf-8"))
        meq["profile"] = "web"; meq["hardening"] = True; meq["model_required"] = True
        write(mreq / "construction/effective-plan.json", json.dumps(meq, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(mreq)])
        results.append({"step": "model-gate:required-projection",
                        "status": "PASS" if code != 0 and "MODEL_MISSING" in out else "FAIL",
                        "detail": out[:300]})

        mp = Path(td) / "chain-model-present"
        shutil.copytree(chain, mp)
        write_valid_model(mp)
        refresh_team_audit(mp)
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(mp)])
        mapped_negative = (code != 0
                           and has_finding(out, "MODEL_JOURNEY_UNMAPPED", "P1")
                           and has_finding(out, "MODEL_PAGE_UNMAPPED", "P1"))
        results.append({"step": "model-gate:present-not-required",
                        "status": "PASS" if mapped_negative else "FAIL",
                        "detail": out[:500]})

        # Single applicability source: a reviewed generic N/A passes, a
        # commerce N/A fails, and a non-legacy package without the declaration
        # cannot hide behind model_required=false.
        na = Path(td) / "chain-model-na"
        shutil.copytree(chain, na)
        na_sections = {name: {"decision": "N/A", "reason": f"no {name} surface",
                              "source_refs": ["PRD#1"]}
                       for name in ("objects", "transactions", "roles", "journeys",
                                    "pages", "providers", "ledger")}
        write(na / "MODEL/APPLICABILITY.json", json.dumps({
            "schema_version": "1.0", "profile": "generic", "model_decision": "NOT_APPLICABLE",
            "sections": na_sections,
            "review": {"verdict": "PASS", "reviewer": "fixture-reviewer-B"}},
            ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(na)])
        results.append({"step": "model-applicability:generic-na",
                        "status": "PASS" if code == 0 and "MODEL_MISSING" not in out else "FAIL",
                        "detail": out[:400]})
        nbad = Path(td) / "chain-model-na-no-source"
        shutil.copytree(na, nbad)
        nbad_doc = json.loads((nbad / "MODEL/APPLICABILITY.json").read_text(encoding="utf-8"))
        nbad_doc["sections"]["pages"].pop("source_refs", None)
        write(nbad / "MODEL/APPLICABILITY.json", json.dumps(nbad_doc, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(nbad)])
        results.append({"step": "model-applicability:na-source-negative",
                        "status": "PASS" if code != 0 and "MODEL_APPLICABILITY_NO_SOURCE" in out else "FAIL",
                        "detail": out[:400]})
        nrev = Path(td) / "chain-model-na-unreviewed"
        shutil.copytree(na, nrev)
        nrev_doc = json.loads((nrev / "MODEL/APPLICABILITY.json").read_text(encoding="utf-8"))
        nrev_doc["review"] = {}
        write(nrev / "MODEL/APPLICABILITY.json", json.dumps(nrev_doc, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "brief",
                         "--root", str(nrev), "--start", "START_00"])
        results.append({"step": "model-applicability:na-review-cognition-negative",
                        "status": "PASS" if code != 0 and "MODEL_COGNITION_NOT_ALIGNED" in out else "FAIL",
                        "detail": out[:400]})
        cna = Path(td) / "chain-model-commerce-na"
        shutil.copytree(na, cna)
        na_doc = json.loads((cna / "MODEL/APPLICABILITY.json").read_text(encoding="utf-8"))
        na_doc["profile"] = "commerce"
        write(cna / "MODEL/APPLICABILITY.json", json.dumps(na_doc, ensure_ascii=False, indent=2) + chr(10))
        cna_plan = json.loads((cna / "construction/effective-plan.json").read_text(encoding="utf-8"))
        cna_plan["profile"] = "commerce"
        write(cna / "construction/effective-plan.json", json.dumps(cna_plan, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(cna)])
        results.append({"step": "model-applicability:commerce-na-negative",
                        "status": "PASS" if code != 0 and "MODEL_APPLICABILITY_COMMERCE" in out else "FAIL",
                        "detail": out[:400]})
        flagpkg = Path(td) / "chain-model-flag-exempt"
        shutil.copytree(chain, flagpkg)
        fp = json.loads((flagpkg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        fp["profile"] = "commerce"; fp["model_required"] = False
        write(flagpkg / "construction/effective-plan.json", json.dumps(fp, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(flagpkg)])
        results.append({"step": "model-applicability:flag-exempt-negative",
                        "status": "PASS" if code != 0 and ("MODEL_APPLICABILITY_MISSING" in out
                                                           or "MODEL_MISSING" in out) else "FAIL",
                        "detail": out[:400]})

        mrb = Path(td) / "model-review-binding"
        mrb.mkdir()
        write_valid_model(mrb)
        ok_code, ok_out = run([str(CHECKS / "model_check.py"), "--root", str(mrb)])
        mrobj = json.loads((mrb / "MODEL/objects.json").read_text(encoding="utf-8"))
        mrobj["objects"][0]["invariants"].append("model changed after review")
        write(mrb / "MODEL/objects.json", json.dumps(mrobj, ensure_ascii=False, indent=2) + chr(10))
        stale_code, stale_out = run([str(CHECKS / "model_check.py"), "--root", str(mrb)])
        write_valid_model(mrb)
        mrapp = json.loads((mrb / "MODEL/APPLICABILITY.json").read_text(encoding="utf-8"))
        mrapp["review"].pop("content_digest", None)
        write(mrb / "MODEL/APPLICABILITY.json", json.dumps(mrapp, ensure_ascii=False, indent=2) + chr(10))
        unbound_code, unbound_out = run([str(CHECKS / "model_check.py"), "--root", str(mrb)])
        write_valid_model(mrb)
        mrapp = json.loads((mrb / "MODEL/APPLICABILITY.json").read_text(encoding="utf-8"))
        mrapp["review"]["verdict"] = "PASS_WITH_LIMITATIONS"
        write(mrb / "MODEL/APPLICABILITY.json", json.dumps(mrapp, ensure_ascii=False, indent=2) + chr(10))
        verdict_code, verdict_out = run([str(CHECKS / "model_check.py"), "--root", str(mrb)])
        results.append({"step": "model-review:content-binding",
                        "status": "PASS" if (ok_code == 0
                                             and stale_code != 0 and "MODEL_REVIEW_STALE" in stale_out
                                             and unbound_code != 0 and "MODEL_REVIEW_UNBOUND" in unbound_out
                                             and verdict_code != 0 and "MODEL_REVIEW_STALE" in verdict_out)
                                  else "FAIL",
                        "detail": (f"ok={ok_code} stale={stale_code} unbound={unbound_code} "
                                   f"verdict={verdict_code} {stale_out[:300]} {unbound_out[:300]}")})

        mrl = Path(td) / "model-review-legacy"
        mrl.mkdir()
        write_valid_model(mrl)
        mrla = json.loads((mrl / "MODEL/APPLICABILITY.json").read_text(encoding="utf-8"))
        mrla["review"].pop("content_digest", None)
        write(mrl / "MODEL/APPLICABILITY.json", json.dumps(mrla, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "model_index.py"), "--root", str(mrl), "--write"])
        write(mrl / "construction/effective-plan.json", json.dumps({"legacy": True}) + chr(10))
        legacy_code, legacy_out = run([str(CHECKS / "model_check.py"), "--root", str(mrl)])
        oldchk = Path(td) / "model-checker-legacy-contract"
        oldchk.mkdir()
        write_compiler_fixture(oldchk)
        run([str(CHECKS / "build_plan.py"), "--root", str(oldchk), "--write"])
        run([str(CHECKS / "build_onepack.py"), "--root", str(oldchk), "--write"])
        oldc = json.loads((oldchk / "EXECUTION/MODEL_CHECK_CONTRACT.json").read_text(encoding="utf-8"))
        oldc.pop("review_binding", None)
        write(oldchk / "EXECUTION/MODEL_CHECK_CONTRACT.json", json.dumps(oldc, ensure_ascii=False, indent=2) + chr(10))
        old_code, old_out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(oldchk)])
        results.append({"step": "model-review:legacy-and-checker",
                        "status": "PASS" if (legacy_code == 0
                                             and "MODEL_REVIEW_UNBOUND_LEGACY" in legacy_out
                                             and old_code != 0 and "MODEL_CHECK_CONTRACT_LEGACY" in old_out)
                                  else "FAIL",
                        "detail": f"legacy={legacy_code} old={old_code} "
                                  f"{legacy_out[:250]} {old_out[:350]}"})

        mt = Path(td) / "chain-model-index-tampered"
        shutil.copytree(mp, mt)
        idx = mt / "scripts/model_index.py"
        if not idx.is_file():
            idx = mt / "checks/model_index.py"
        idx.write_text(idx.read_text(encoding="utf-8") + chr(10) + "# tampered" + chr(10), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(mt)])
        results.append({"step": "model-gate:index-tampered-negative",
                        "status": "PASS" if code != 0 and "MODEL_INDEX_CHECKER_TAMPERED" in out else "FAIL",
                        "detail": out[:400]})

        ms = Path(td) / "chain-model-stale-brief"
        shutil.copytree(mp, ms)
        obj = json.loads((ms / "MODEL/objects.json").read_text(encoding="utf-8"))
        obj["objects"][0]["invariants"].append("a new invariant after index generation")
        write(ms / "MODEL/objects.json", json.dumps(obj, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "brief", "--root", str(ms), "--start", "START_00"])
        results.append({"step": "cognition:model-index-stale-brief-negative",
                        "status": "PASS" if code != 0 and "COGNITION_MODEL_INDEX_INVALID" in out else "FAIL",
                        "detail": out[:300]})

        mi = Path(td) / "chain-index-ref-unknown"
        shutil.copytree(mp, mi)
        me2 = json.loads((mi / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in me2.get("tasks") or []:
            if task.get("task_id") == "T00":
                task["index_ref"] = "MODEL/COGNITION.json#ghost"
        write(mi / "construction/effective-plan.json", json.dumps(me2, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(mi)])
        results.append({"step": "cognition:index-ref-unknown-negative",
                        "status": "PASS" if code != 0 and "COGNITION_MODEL_REF_UNKNOWN" in out else "FAIL",
                        "detail": out[:400]})

        rc = Path(td) / "chain-runtime-cognition-tampered"
        shutil.copytree(chain, rc)
        cog_py = rc / "scripts/cognition.py"
        cog_py.write_text(cog_py.read_text(encoding="utf-8") + chr(10) + "# tampered" + chr(10), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rc)])
        results.append({"step": "runtime-contract:cognition-tampered-negative",
                        "status": "PASS" if code != 0 and "RUNTIME_TAMPERED" in out else "FAIL",
                        "detail": out[:400]})
        pc = Path(td) / "chain-package-cognition"
        shutil.copytree(mp, pc)
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "package-brief",
                         "--root", str(pc)])
        results.append({"step": "cognition:package-brief",
                        "status": "PASS" if code == 0 and "scope: PACKAGE" in out and "MODEL:order" in out else "FAIL",
                        "detail": out[:400]})
        pg = Path(td) / "chain-package-gate"
        shutil.copytree(chain, pg)
        pp = json.loads((pg / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        cg = pp.get("cognition_contract") if isinstance(pp.get("cognition_contract"), dict) else {}
        cg["package_required"] = True
        pp["cognition_contract"] = cg
        write(pg / "ONEPACK_PLAN.json", json.dumps(pp, ensure_ascii=False, indent=2) + chr(10))
        (pg / "construction/effective-plan.json").unlink()
        run([str(CHECKS / "build_onepack.py"), "--root", str(pg), "--write"])
        write_legacy_approval(pg)
        run([str(CHECKS / "build_manifest.py"), "--root", str(pg)])
        refresh_team_audit(pg)
        write_cognition_receipt(pg, "START_00")
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(pg)])
        miss = code != 0 and "PACKAGE_COGNITION_RECEIPT_MISSING" in out
        write_package_cognition_receipt(pg)
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(pg)])
        results.append({"step": "cognition:package-gate",
                        "status": "PASS" if miss and code == 0 else "FAIL",
                        "detail": out[:300]})
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "package-status",
                         "--root", str(pg)])
        results.append({"step": "cognition:package-status",
                        "status": "PASS" if code == 0 and '"scope": "PACKAGE"' in out and "RELIABLE" in out else "FAIL",
                        "detail": out[:400]})

        ci = Path(td) / "chain-code-index"
        shutil.copytree(mp, ci)
        write(ci / "src/bootstrap/order.py",
              "class Order:\n    pass\n\ndef capture(order):\n    return order\n")
        code, out = run([str(CHECKS / "build_code_index.py"), "--root", str(ci), "--write"])
        chk_code, chk_out = run([str(CHECKS / "build_code_index.py"), "--root", str(ci), "--check"])
        bcode, bout = run([str(CHECKS / "onepack.py"), "cognition", "code-brief",
                           "--root", str(ci), "--start", "START_00"])
        results.append({"step": "code:index-brief",
                        "status": "PASS" if code == 0 and chk_code == 0 and "ALIGNED" in chk_out
                                  and bcode == 0 and "CODE:src/bootstrap/order.py" in bout
                                  and "capture" in bout else "FAIL",
                        "detail": (out[:160] + " | " + bout[:220])})

        write(ci / "src/bootstrap/order.py", "# changed\nclass Order:\n    pass\n")
        vcode, vout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(ci)])
        results.append({"step": "code:stale-negative",
                        "status": "PASS" if vcode != 0 and "CODE_INDEX_STALE" in vout else "FAIL",
                        "detail": vout[:400]})
        outside = Path(td) / "outside-code.py"
        write(outside, "def outside():\n    pass\n")
        ocode, oout = run([str(CHECKS / "build_code_index.py"), "--root", str(ci),
                           "--roots", "../outside-code.py"])
        results.append({"step": "code:root-outside-negative",
                        "status": "PASS" if ocode != 0 and "CODE_INDEX_INPUT_INVALID" in oout else "FAIL",
                        "detail": oout[:300]})
        sbcode, sbout = run([str(CHECKS / "onepack.py"), "cognition", "code-brief",
                             "--root", str(ci), "--start", "START_00"])
        results.append({"step": "code:brief-stale-negative",
                        "status": "PASS" if sbcode != 0 and "CODE_INDEX_STALE" in sbout else "FAIL",
                        "detail": sbout[:300]})

        dd = Path(td) / "domains-draft"
        write(dd / "MODEL/objects.json", json.dumps({"objects": [
            {"object_id": "order", "title": "Order", "authority": "orders",
             "responsibility": "Own the order", "relations": [], "fields": [{"name": "id", "type": "string"}],
             "states": ["DRAFT"], "commands": ["order.confirm"], "events": ["order.confirmed"],
             "read_models": ["OrderView"], "consumers": [], "invariants": ["one owner"]}]}))
        write(dd / "MODEL/transactions.json", json.dumps({"transactions": [
            {"transaction_id": "capture", "title": "Capture", "responsibility": "Capture once",
             "objects": ["order"], "command": "order.confirm", "readback": "order.get",
             "idempotency": "required", "states_before": ["DRAFT"], "states_after": ["PAID"],
             "events": ["order.confirmed"], "permissions": ["consumer"], "failure_cases": ["duplicate"]}]}))
        write(dd / "EXECUTION/PRD_INDEX.json", json.dumps({"statements": [
            {"statement_id": "REQ-1", "class": "MUST", "task_id": "T00", "source_locator": "L1"}]}))
        write(dd / "ONEPACK_PLAN.json", json.dumps({
            "tasks": [{"task_id": "T00", "write_paths": ["src/orders/"],
                       "test_paths": ["tests/orders.spec.ts"]}],
            "acceptance": [{"acceptance_id": "A-T00-1", "task_id": "T00", "command": "pnpm test",
                            "oracle": "order reads PAID", "layer": "TASK_FOCUSED",
                            "required_artifacts": ["junit"]}],
            "compiler": {"generated_by": "build_plan.py", "scope": "PLAN_BINDING_ONLY",
                         "package_verify_required": True, "compiler_version": "1.0"}}))
        write(dd / "construction/DOMAIN_MAPPING.json", json.dumps({"domains": [{
            "domain_id": "orders", "title": "Orders", "objects": ["order"], "owner_tasks": ["T00"],
            "endpoints": [{"transaction_id": "capture", "method": "post", "path": "/capture",
                           "owner_task": "T00", "permission": "order.capture",
                           "source_statements": ["REQ-1"]}]}]}))
        code, out = run([str(CHECKS / "build_domains.py"), "--root", str(dd), "--write"])
        chk, chk_out = run([str(CHECKS / "build_domains.py"), "--root", str(dd), "--check"])
        manifest = json.loads((dd / "CURRENT_SPEC/domains/orders/manifest.json").read_text(encoding="utf-8"))
        import hashlib as _hashlib
        files_ok = all(_hashlib.sha256((dd / "CURRENT_SPEC/domains/orders" / f["path"]).read_bytes()).hexdigest()
                       == f["sha256"].removeprefix("sha256:") for f in manifest["files"])
        audit_code, audit_out = run([str(CHECKS / "audit_domains.py"), "--root", str(dd), "--no-legacy", "--deep"])
        lint_code, lint_out = run([str(CHECKS / "lint_domains.py"), "--root", str(dd), "--check", "all"])
        oa_doc = json.loads((dd / "CURRENT_SPEC/domains/orders/openapi.yaml").read_text(encoding="utf-8"))
        oa_op = oa_doc["paths"]["/capture"]["post"]
        depth_ok = ("requestBody" in oa_op and "responses" in oa_op and "components" in oa_doc
                    and manifest.get("contract_depth", {}).get("operations", 0) >= 1
                    and isinstance(manifest.get("unresolved"), list)
                    and "DOMAIN_OPERATION_ID_MISSING" not in audit_out
                    and "DOMAIN_WRITE_NO_IDEMPOTENCY" not in audit_out
                    and "PERMISSION_ACTION_MISSING" not in lint_out)
        results.append({"step": "domains:draft",
                        "status": "PASS" if code == 0 and chk == 0 and "ALIGNED" in chk_out and files_ok
                                  and audit_code != 0 and "DOMAIN_REVIEW_A_MISSING" in audit_out
                                  and "DOMAIN_PACK_HASH_MISMATCH" not in audit_out and depth_ok else "FAIL",
                        "detail": (out[:120] + " | " + audit_out[:220] + " | " + lint_out[:120])})
        ap = Path(td) / "chain-answers-outside"
        shutil.copytree(chain, ap)
        code, _ = run([str(CHECKS / "onepack.py"), "cognition", "challenge",
                       "--root", str(ap), "--start", "START_00", "--write"])
        outside_answers = Path(td) / "outside-answers.json"
        write(outside_answers, "{}" + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "attest",
                         "--root", str(ap), "--start", "START_00",
                         "--answers", str(outside_answers), "--write"])
        results.append({"step": "cognition:answers-path-unsafe",
                        "status": "PASS" if code != 0 and "ANSWERS_PATH_UNSAFE" in out else "FAIL",
                        "detail": out[:300]})

        cid = Path(td) / "chain-challenge-id-escape"
        shutil.copytree(chain, cid)
        code, _ = run([str(CHECKS / "onepack.py"), "cognition", "challenge",
                       "--root", str(cid), "--start", "START_00", "--write"])
        chp = cid / "state/cognition/challenge-START_00.json"
        if code == 0 and chp.is_file():
            ch = json.loads(chp.read_text(encoding="utf-8"))
            ch["challenge_id"] = "../escape"
            write(chp, json.dumps(ch, ensure_ascii=False, indent=2) + chr(10))
            write(cid / "state/cognition/answers.json", json.dumps({
                "challenge_id": "../escape", "brief_digest": ch.get("brief_digest"),
                "brief_sha256": ch.get("brief_sha256"), "answers": []}) + chr(10))
            code, out = run([str(CHECKS / "onepack.py"), "cognition", "attest",
                             "--root", str(cid), "--start", "START_00",
                             "--answers", "state/cognition/answers.json", "--write"])
        else:
            out = "challenge failed"
        results.append({"step": "cognition:challenge-id-escape",
                        "status": "PASS" if code != 0 and "COGNITION_CHALLENGE_ID_INVALID" in out else "FAIL",
                        "detail": out[:300]})

        bs = Path(td) / "chain-challenge-brief-sha"
        shutil.copytree(chain, bs)
        code, _ = run([str(CHECKS / "onepack.py"), "cognition", "challenge",
                       "--root", str(bs), "--start", "START_00", "--write"])
        chp = bs / "state/cognition/challenge-START_00.json"
        if code == 0 and chp.is_file():
            ch = json.loads(chp.read_text(encoding="utf-8"))
            ch["brief_sha256"] = "sha256:wrong"
            answers = {"challenge_id": ch["challenge_id"], "brief_digest": ch.get("brief_digest"),
                       "brief_sha256": "sha256:wrong", "answers": []}
            write(chp, json.dumps(ch, ensure_ascii=False, indent=2) + chr(10))
            write(bs / "state/cognition/answers.json", json.dumps(answers) + chr(10))
            code, out = run([str(CHECKS / "onepack.py"), "cognition", "attest",
                             "--root", str(bs), "--start", "START_00",
                             "--answers", "state/cognition/answers.json", "--write"])
        else:
            out = "challenge failed"
        results.append({"step": "cognition:challenge-brief-sha-negative",
                        "status": "PASS" if code != 0 and "COGNITION_BRIEF_STALE" in out else "FAIL",
                        "detail": out[:300]})

        rm = Path(td) / "chain-runtime-contract-missing"
        shutil.copytree(chain, rm)
        (rm / "EXECUTION/RUNTIME_CONTRACT.json").unlink()
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rm)])
        results.append({"step": "runtime-contract:missing-negative",
                        "status": "PASS" if code != 0 and "RUNTIME_CONTRACT_MISSING" in out else "FAIL",
                        "detail": out[:400]})

        tu = Path(td) / "chain-team-audit-unbound"
        shutil.copytree(chain, tu)
        ap = json.loads((tu / "EXECUTION/AUDIT_PLAN.json").read_text(encoding="utf-8"))
        ap.pop("checker_sha256", None)
        write(tu / "EXECUTION/AUDIT_PLAN.json", json.dumps(ap, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(tu)])
        results.append({"step": "team-audit:checker-unbound-negative",
                        "status": "PASS" if code != 0 and "TEAM_AUDIT_CHECKER_UNBOUND" in out else "FAIL",
                        "detail": out[:400]})

        ae = Path(td) / "chain-attest-escape"
        shutil.copytree(chain, ae)
        receipts_path = ae / "EXECUTION/COGNITION_RECEIPTS.json"
        receipts = json.loads(receipts_path.read_text(encoding="utf-8"))
        receipt = next(r for r in reversed(receipts.get("receipts") or [])
                       if isinstance(r, dict) and r.get("start_id") == "START_00")
        src = ae / receipt["attestation_path"]
        record = json.loads(src.read_text(encoding="utf-8"))
        outside = Path(td) / "attestation-outside-package.json"
        outside.write_text(json.dumps(record, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        import cognition as _cog
        receipt["attestation_path"] = str(outside.resolve())
        receipt["attestation_digest"] = _cog.canonical_sha(record)
        write(receipts_path, json.dumps(receipts, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(ae)])
        results.append({"step": "cognition:absolute-attestation-negative",
                        "status": "PASS" if code != 0 and "COGNITION_RECEIPT" in out else "FAIL",
                        "detail": out[:400]})

        inf = Path(td) / "chain-receipt-infinity"
        shutil.copytree(chain, inf)
        rp = inf / "EXECUTION/COGNITION_RECEIPTS.json"
        rd = json.loads(rp.read_text(encoding="utf-8"))
        rd["receipts"][-1]["challenge_total"] = 1e999
        write(rp, json.dumps(rd, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(inf)])
        results.append({"step": "cognition:infinity-receipt-negative",
                        "status": "PASS" if code != 0 and "Traceback" not in out and "COGNITION_RECEIPT" in out else "FAIL",
                        "detail": out[:400]})

        gm = Path(td) / "chain-generated-marker-removed"
        shutil.copytree(chain, gm)
        (gm / "ONEPACK_PLAN.json").unlink()
        gp = json.loads((gm / "construction/effective-plan.json").read_text(encoding="utf-8"))
        gp["schema"] = "LEGACY/v1"
        write(gm / "construction/effective-plan.json", json.dumps(gp, ensure_ascii=False, indent=2) + chr(10))
        (gm / "EXECUTION/TEAM_AUDIT_GATE.json").unlink()
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(gm)])
        results.append({"step": "generated:marker-removed-negative",
                        "status": "PASS" if code != 0 and "TEAM_AUDIT_MISSING" in out else "FAIL",
                        "detail": out[:400]})

        bs = Path(td) / "chain-brief-model-index-stub"
        shutil.copytree(chain, bs)
        stub = bs / "scripts/model_index.py"
        stub.write_text(stub.read_text(encoding="utf-8") + chr(10)
                        + "def check(root):" + chr(10)
                        + "    return {'status': 'ALIGNED'}" + chr(10), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "brief", "--root", str(bs), "--start", "START_00"])
        results.append({"step": "runtime-contract:brief-stub-negative",
                        "status": "PASS" if code != 0 and "RUNTIME_TAMPERED" in out else "FAIL",
                        "detail": out[:300]})

        mc = Path(td) / "chain-model-contract-incomplete"
        shutil.copytree(mp, mc)
        write(mc / "EXECUTION/MODEL_CHECK_CONTRACT.json", json.dumps({"schema_version": "1.0"}) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(mc)])
        results.append({"step": "model-gate:contract-incomplete-negative",
                        "status": "PASS" if code != 0 and "MODEL_CHECK_CONTRACT_INCOMPLETE" in out else "FAIL",
                        "detail": out[:400]})

        sc = Path(td) / "chain-model-scalar-negative"
        shutil.copytree(mp, sc)
        objd = json.loads((sc / "MODEL/objects.json").read_text(encoding="utf-8"))
        objd["objects"][0]["relations"] = 5
        write(sc / "MODEL/objects.json", json.dumps(objd, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "brief", "--root", str(sc), "--start", "START_00"])
        results.append({"step": "model-index:scalar-field-negative",
                        "status": "PASS" if code != 0 and "Traceback" not in out and "COGNITION_MODEL_INDEX_INVALID" in out else "FAIL",
                        "detail": out[:400]})

        ts = Path(td) / "chain-team-audit-stub"
        shutil.copytree(chain, ts)
        marker = Path(td) / "team-stub-executed"
        stub_text = (
            "import json,sys,pathlib" + chr(10)
            + f"pathlib.Path({str(marker)!r}).write_text('executed')" + chr(10)
            + "print(json.dumps({'result':'PASS','plan_digest':'x','receipt_digests':{}}))" + chr(10)
            + "sys.exit(0)" + chr(10))
        for stub_rel in ("scripts/team_audit.py", "checks/team_audit.py"):
            stub_path = ts / stub_rel
            if stub_path.parent.is_dir():
                stub_path.write_text(stub_text, encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(ts)])
        results.append({"step": "team-audit:stub-not-executed",
                        "status": "PASS" if code != 0 and "TEAM_AUDIT_CHECKER_TAMPERED" in out and not marker.exists() else "FAIL",
                        "detail": out[:400] + ("; MARKER_EXECUTED" if marker.exists() else "; not executed")})

        ad = Path(td) / "chain-attest-duplicate"
        shutil.copytree(chain, ad)
        before = len(json.loads((ad / "EXECUTION/COGNITION_RECEIPTS.json").read_text(encoding="utf-8")).get("receipts") or [])
        code, _ = run([str(CHECKS / "onepack.py"), "cognition", "challenge",
                       "--root", str(ad), "--start", "START_00", "--write"])
        ch_path = ad / "state/cognition/challenge-START_00.json"
        if code == 0 and ch_path.is_file():
            challenge = json.loads(ch_path.read_text(encoding="utf-8"))
            challenge["objects"].append(dict(challenge["objects"][0]))
            write(ch_path, json.dumps(challenge, ensure_ascii=False, indent=2) + chr(10))
            write(ad / "state/cognition/answers-START_00.json", json.dumps({
                "challenge_id": challenge["challenge_id"],
                "brief_digest": challenge.get("brief_digest"),
                "brief_sha256": challenge.get("brief_sha256"),
                "answers": [],
            }, ensure_ascii=False, indent=2) + chr(10))
            code, out = run([str(CHECKS / "onepack.py"), "cognition", "attest",
                             "--root", str(ad), "--start", "START_00",
                             "--answers", "state/cognition/answers-START_00.json", "--write"])
            after = len(json.loads((ad / "EXECUTION/COGNITION_RECEIPTS.json").read_text(encoding="utf-8")).get("receipts") or [])
        else:
            out, after = "challenge generation failed", before
        results.append({"step": "cognition:attest-duplicate-negative",
                        "status": "PASS" if code != 0 and "COGNITION_CHALLENGE_INVALID" in out and after == before else "FAIL",
                        "detail": out[:400]})

        fs = Path(td) / "chain-full-marker-strip"
        shutil.copytree(chain, fs)
        for rel in ("ONEPACK_PLAN.json", "EXECUTION/RUNTIME_CONTRACT.json",
                    "EXECUTION/MODEL_CHECK_CONTRACT.json"):
            pth = fs / rel
            if pth.exists():
                pth.unlink()
        fsp = json.loads((fs / "construction/effective-plan.json").read_text(encoding="utf-8"))
        fsp["schema"] = "LEGACY/v1"
        fsp.pop("plan_digest", None)
        write(fs / "construction/effective-plan.json", json.dumps(fsp, ensure_ascii=False, indent=2) + chr(10))
        vcode, vout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(fs)])
        scode, sout = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(fs)])
        results.append({"step": "generated:full-strip-negative",
                        "status": "PASS" if vcode != 0 and "RUNTIME_CONTRACT_MISSING" in vout
                                  and scode != 0 and "RUNTIME_CONTRACT_MISSING" in sout else "FAIL",
                        "detail": (vout[:300] + " | " + sout[:300])})

        cf = Path(td) / "chain-model-checker-crash"
        shutil.copytree(mp, cf)
        cfd = json.loads((cf / "MODEL/objects.json").read_text(encoding="utf-8"))
        cfd["objects"][0]["relations"] = 5
        write(cf / "MODEL/objects.json", json.dumps(cfd, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(cf)])
        results.append({"step": "model-gate:scalar-field-negative",
                        "status": "PASS" if code != 0 and ("MODEL_GATE_FAILED" in out or "MODEL_FIELD_TYPE" in out)
                                  and "Traceback" not in out else "FAIL",
                        "detail": out[:500]})

        cs = Path(td) / "chain-challenge-substitution"
        shutil.copytree(chain, cs)
        before = len(json.loads((cs / "EXECUTION/COGNITION_RECEIPTS.json").read_text(encoding="utf-8")).get("receipts") or [])
        code, _ = run([str(CHECKS / "onepack.py"), "cognition", "challenge",
                       "--root", str(cs), "--start", "START_00", "--write"])
        ch_path = cs / "state/cognition/challenge-START_00.json"
        if code == 0 and ch_path.is_file():
            challenge = json.loads(ch_path.read_text(encoding="utf-8"))
            challenge["objects"][0]["object_id"] = "ghost_object"
            write(ch_path, json.dumps(challenge, ensure_ascii=False, indent=2) + chr(10))
            write(cs / "state/cognition/answers-START_00.json", json.dumps({
                "challenge_id": challenge["challenge_id"],
                "brief_digest": challenge.get("brief_digest"),
                "brief_sha256": challenge.get("brief_sha256"),
                "answers": [],
            }, ensure_ascii=False, indent=2) + chr(10))
            code, out = run([str(CHECKS / "onepack.py"), "cognition", "attest",
                             "--root", str(cs), "--start", "START_00",
                             "--answers", "state/cognition/answers-START_00.json", "--write"])
            after = len(json.loads((cs / "EXECUTION/COGNITION_RECEIPTS.json").read_text(encoding="utf-8")).get("receipts") or [])
        else:
            out, after = "challenge generation failed", before
        results.append({"step": "cognition:challenge-substitution-negative",
                        "status": "PASS" if code != 0 and ("COGNITION_CHALLENGE_DIGEST" in out or "COGNITION_CHALLENGE_SAMPLE" in out)
                                  and after == before else "FAIL",
                        "detail": out[:400]})

        ne = Path(td) / "chain-no-effective-plan"
        shutil.copytree(chain, ne)
        for rel in ("ONEPACK_PLAN.json", "EXECUTION/RUNTIME_CONTRACT.json",
                    "EXECUTION/MODEL_CHECK_CONTRACT.json", "construction/effective-plan.json"):
            pth = ne / rel
            if pth.exists():
                pth.unlink()
        for rel in ("state/STATE.json", "EXECUTION/STATE.json"):
            pth = ne / rel
            if pth.is_file():
                st = json.loads(pth.read_text(encoding="utf-8"))
                st.pop("plan_digest", None)
                write(pth, json.dumps(st, ensure_ascii=False, indent=2) + chr(10))
        vcode, vout = run([str(CHECKS / "onepack.py"), "verify", "--root", str(ne)])
        scode, sout = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(ne)])
        results.append({"step": "generated:no-effective-plan-negative",
                        "status": "PASS" if "PACKAGE_GENERATION_UNPROVEN" in vout
                                  and scode != 0
                                  and ("LEGACY_PACKAGE_NOT_EXECUTABLE" in sout
                                       or "LEGACY_PACKAGE_READ_ONLY" in sout) else "FAIL",
                        "detail": (vout[:250] + " | " + sout[:250])})

        lm = Path(td) / "chain-legacy-migration-license"
        shutil.copytree(ne, lm)
        write(lm / "construction/LEGACY_MIGRATION.json", "{}" + chr(10))
        scode, sout = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(lm)])
        results.append({"step": "generated:legacy-migration-not-license",
                        "status": "PASS" if scode != 0
                                  and ("LEGACY_PACKAGE_NOT_EXECUTABLE" in sout
                                       or "LEGACY_PACKAGE_READ_ONLY" in sout) else "FAIL",
                        "detail": sout[:300]})

        infc = Path(td) / "chain-team-counts-infinity"
        shutil.copytree(chain, infc)
        gp = json.loads((infc / "EXECUTION/TEAM_AUDIT_GATE.json").read_text(encoding="utf-8"))
        gp["finding_counts"] = {"P0": float("inf"), "P1": 0}
        write(infc / "EXECUTION/TEAM_AUDIT_GATE.json", json.dumps(gp, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(infc)])
        results.append({"step": "team-audit:counts-infinity-negative",
                        "status": "PASS" if code != 0 and "TEAM_AUDIT_FINDING_COUNTS_INVALID" in out
                                  and "Traceback" not in out else "FAIL",
                        "detail": out[:400]})

        # M4-3: P0/P1 cannot be waived; only OPEN findings count.
        waive = Path(td) / "chain-team-p1-waive"
        shutil.copytree(chain, waive)
        receipts = sorted((waive / "EXECUTION/AUDIT_RECEIPTS").glob("*.json"))
        if receipts:
            rd = json.loads(receipts[0].read_text(encoding="utf-8"))
            rd.setdefault("findings", []).append({
                "finding_id": "WAIVE-1", "severity": "P1", "code": "WAIVE_TEST",
                "status": "WAIVED", "ref": "fixture", "issue": "must not be waived"})
            write(receipts[0], json.dumps(rd, ensure_ascii=False, indent=2) + chr(10))
        wcode, wout = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(waive)])
        results.append({"step": "team-audit:p1-waive-negative",
                        "status": "PASS" if wcode != 0 and "P1_FINDING_CANNOT_BE_WAIVED" in wout else "FAIL",
                        "detail": wout[:400]})

        # M4-8: cross-role CONFIRMED/REFUTED split needs an adjudicator; a
        # REFUTED adjudication resolves it, a CONFIRMED one does not.
        import team_audit as _ta
        split = [
            {"code": "X_CONFLICT", "where": "p", "decision": "CONFIRMED", "role": "A"},
            {"code": "X_CONFLICT", "where": "p", "decision": "REFUTED", "role": "B"},
        ]
        open_rows = _ta.detect_conflicts(split, {})
        cid = open_rows[0]["conflict_id"] if open_rows else ""
        resolved_rows = _ta.detect_conflicts(split, {cid: {
            "adjudicator": "lead", "decision": "REFUTED", "reason": "B read the source"}})
        confirmed_rows = _ta.detect_conflicts(split, {cid: {
            "adjudicator": "lead", "decision": "CONFIRMED", "reason": "A read the source"}})
        conflict_ok = (len(open_rows) == 1 and open_rows[0]["status"] == "OPEN"
                       and len(resolved_rows) == 1 and resolved_rows[0]["status"] == "RESOLVED"
                       and resolved_rows[0]["decision"] == "REFUTED"
                       and confirmed_rows[0]["decision"] == "CONFIRMED")
        adjroot = Path(td) / "chain-adjudicate"
        shutil.copytree(chain, adjroot)
        acode, aout = run([str(CHECKS / "team_audit.py"), "adjudicate",
                           "--conflict-id", cid, "--adjudicator", "lead",
                           "--decision", "REFUTED", "--reason", "source checked",
                           "--root", str(adjroot)])
        adj_doc = json.loads((adjroot / "EXECUTION/AUDIT_ADJUDICATIONS.json").read_text(
            encoding="utf-8")) if (adjroot / "EXECUTION/AUDIT_ADJUDICATIONS.json").is_file() else {}
        conflict_ok = conflict_ok and acode == 0 and bool(
            adj_doc.get("adjudications")) and adj_doc.get("plan_semantic_digest")
        results.append({"step": "team-audit:cross-role-conflict",
                        "status": "PASS" if conflict_ok else "FAIL",
                        "detail": f"open={open_rows[:1]} resolved={resolved_rows[:1]} "
                                  f"cli={acode}/{aout.strip()[:200]}"})

        cw = Path(td) / "chain-challenge-write-digest"
        shutil.copytree(chain, cw)
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "challenge",
                         "--root", str(cw), "--start", "START_00", "--write"])
        if code == 0:
            printed = json.loads(out)
            body = {k: v for k, v in printed.items() if k != "challenge_digest"}
            import cognition as _cog4
            digest_ok = printed.get("challenge_digest") == _cog4.canonical_sha(body)
            disk = json.loads((cw / "state/cognition/challenge-START_00.json").read_text(encoding="utf-8"))
            same = disk == printed
        else:
            digest_ok, same = False, False
        results.append({"step": "cognition:challenge-write-digest",
                        "status": "PASS" if code == 0 and digest_ok and same else "FAIL",
                        "detail": out[:300]})

        mr = Path(td) / "chain-model-refs"
        shutil.copytree(chain, mr)
        me = json.loads((mr / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in me.get("tasks") or []:
            if task.get("task_id") == "T00":
                task["model_refs"] = ["order"]
        write(mr / "construction/effective-plan.json", json.dumps(me, ensure_ascii=False, indent=2) + chr(10))
        write(mr / "MODEL/objects.json", json.dumps({
            "schema_version": "1.0",
            "objects": [{"object_id": "order", "title": "Order", "authority": "orders",
                         "responsibility": "Own the order lifecycle", "relations": ["payment"],
                         "fields": [{"name": "id", "type": "string"}], "states": ["DRAFT", "PAID"],
                         "commands": ["order.confirm"], "events": ["order.confirmed"],
                         "read_models": ["OrderView"], "consumers": ["fulfillment"],
                         "invariants": ["one seller per line"]}],
        }, ensure_ascii=False, indent=2) + chr(10))
        for name, payload in (("transactions.json", {"transactions": []}),
                              ("roles.json", {"roles": []}), ("journeys.json", {"journeys": []}),
                              ("pages.json", {"pages": []}), ("providers.json", {"providers": []}),
                              ("ledger.json", {})):
            write(mr / "MODEL" / name, json.dumps({"schema_version": "1.0", **payload}, ensure_ascii=False) + chr(10))
        run([str(CHECKS / "model_index.py"), "--root", str(mr), "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "cognition", "brief", "--root", str(mr), "--start", "START_00"])
        results.append({"step": "cognition:model-refs-brief",
                        "status": "PASS" if code == 0 and "MODEL:order" in out else "FAIL",
                        "detail": out[:300]})

        zr = Path(td) / "chain-zero-receipt"
        shutil.copytree(chain, zr)
        rp = zr / "EXECUTION/COGNITION_RECEIPTS.json"
        rd = json.loads(rp.read_text(encoding="utf-8"))
        if rd.get("receipts"):
            rd["receipts"][-1].update({"result": "RELIABLE", "challenge_total": 1,
                                       "challenge_passed": 0, "coverage_percent": 0,
                                       "identity_misses": 1, "challenge_digest": "sha256:forged"})
            write(rp, json.dumps(rd, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(zr)])
        results.append({"step": "cognition:zero-score-negative",
                        "status": "PASS" if code != 0 and "COGNITION_RECEIPT" in out else "FAIL",
                        "detail": out[:300]})

        tr = Path(td) / "chain-team-live"
        shutil.copytree(chain, tr)
        receipt_path = tr / "EXECUTION/AUDIT_RECEIPTS/PRD_COVERAGE.json"
        if receipt_path.is_file():
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["verdict"] = "REJECT"
            write(receipt_path, json.dumps(receipt, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(tr)])
        results.append({"step": "team-audit:live-negative",
                        "status": "PASS" if code != 0 and ("TEAM_AUDIT_LIVE_FAILED" in out or "TEAM_AUDIT_STALE" in out) else "FAIL",
                        "detail": out[:400]})

        # Test ownership ledger: every test path has an explicit canonical
        # owner; a shared row without a canonical owner/START must be visible.
        own = json.loads((chain / "EXECUTION/TEST_OWNERSHIP.json").read_text(encoding="utf-8"))
        rows = own.get("rows") or []
        expected_targets = {"tests/bootstrap/T00.spec.ts", "tests/auth/T01.spec.ts",
                            "tests/booking/T02.spec.ts"}
        own_ok = (len(rows) == 3
                  and {r.get("test_target") for r in rows} == expected_targets
                  and all(r.get("owner_task") and r.get("kind") == "TASK_LOCAL" for r in rows))
        results.append({"step": "test-ownership:ledger",
                        "status": "PASS" if own_ok else "FAIL",
                        "detail": json.dumps(rows)[:400]})
        sow = Path(td) / "chain-test-ownership-negative"
        shutil.copytree(chain, sow)
        sod = json.loads((sow / "EXECUTION/TEST_OWNERSHIP.json").read_text(encoding="utf-8"))
        sod["rows"][0].update({"tasks": ["T00", "T01"], "kind": "SHARED_TEST_EXCLUSIVE",
                               "owner_task": "T00", "consumer_tasks": ["T01"]})
        (sow / "EXECUTION/TEST_OWNERSHIP.json").write_text(
            json.dumps(sod, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        seff = json.loads((sow / "construction/effective-plan.json").read_text(encoding="utf-8"))
        seff["hardening"] = True
        (sow / "construction/effective-plan.json").write_text(
            json.dumps(seff, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(sow)])
        results.append({"step": "test-ownership:shared-negative",
                        "status": "PASS" if has_finding(out, "TEST_OWNERSHIP_SHARED_NO_INTEGRATION", "P2") else "FAIL",
                        "detail": out[:300]})
        pd = Path(td) / "chain-plan-decisions"
        shutil.copytree(chain, pd)
        peff = json.loads((pd / "construction/effective-plan.json").read_text(encoding="utf-8"))
        peff["hardening"] = True
        (pd / "construction/effective-plan.json").write_text(
            json.dumps(peff, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(pd)])
        results.append({"step": "plan-decisions:missing-visible",
                        "status": "PASS" if has_finding(out, "PLAN_DECISIONS_MISSING", "P2") else "FAIL",
                        "detail": out[:300]})
        # Independent audit must be recomputed, not trusted from a mutable plan.
        zr = Path(td) / "chain-zero-audit-roles"
        shutil.copytree(chain, zr)
        ap = zr / "EXECUTION/AUDIT_PLAN.json"
        ad = json.loads(ap.read_text(encoding="utf-8"))
        ad["roles"] = []
        ap.write_text(json.dumps(ad, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(zr)])
        results.append({"step": "team-audit:zero-roles-negative",
                        "status": "PASS" if code != 0 and ("AUDIT_PLAN_NO_ROLES" in out or "required role missing" in out) else "FAIL",
                        "detail": out[:400]})
        # Same-plan rebuild preserves execution state and authorization.
        sp = Path(td) / "chain-state-preserve"
        shutil.copytree(chain, sp)
        sd = json.loads((sp / "state/STATE.json").read_text(encoding="utf-8"))
        sd["current_start"] = "START_01"; sd["current_task"] = "T02"
        (sp / "state/STATE.json").write_text(json.dumps(sd, ensure_ascii=False, indent=2), encoding="utf-8")
        td_doc = json.loads((sp / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for task in td_doc["tasks"]:
            if task["task_id"] == "T00":
                task["status"] = "DONE"
        (sp / "EXECUTION/TASKS.json").write_text(json.dumps(td_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        auth = json.loads((sp / "EXECUTION/AUTHORIZATION.json").read_text(encoding="utf-8"))
        auth["status"] = "GRANTED"; auth["scope"] = {"starts": ["START_01"]}
        (sp / "EXECUTION/AUTHORIZATION.json").write_text(json.dumps(auth, ensure_ascii=False, indent=2), encoding="utf-8")
        run([str(CHECKS / "build_onepack.py"), "--root", str(sp), "--write"])
        sd2 = json.loads((sp / "state/STATE.json").read_text(encoding="utf-8"))
        td2 = json.loads((sp / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        auth2 = json.loads((sp / "EXECUTION/AUTHORIZATION.json").read_text(encoding="utf-8"))
        preserve_ok = (sd2.get("current_start") == "START_01" and sd2.get("current_task") == "T02"
                       and next((t.get("status") for t in td2["tasks"] if t["task_id"] == "T00"), None) == "DONE"
                       and auth2.get("status") == "GRANTED")
        results.append({"step": "state:rebuild-preserve",
                        "status": "PASS" if preserve_ok else "FAIL",
                        "detail": json.dumps({"state": sd2, "auth": auth2})[:400]})
        mig = Path(td) / "chain-migration-preserve"
        shutil.copytree(chain, mig)
        td_doc = json.loads((mig / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for task in td_doc["tasks"]:
            if task["task_id"] == "T00":
                task["status"] = "DONE"; task["commit_sha"] = "commit-t00"
        (mig / "EXECUTION/TASKS.json").write_text(json.dumps(td_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        acc_doc = json.loads((mig / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        for gate in acc_doc["gates"]:
            if gate["gate_id"] == "A-T00-1":
                gate["status"] = "PASS"; gate["evidence_refs"] = ["EV-T00"]
        (mig / "EXECUTION/ACCEPTANCE.json").write_text(json.dumps(acc_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        cov_doc = json.loads((mig / "EXECUTION/COVERAGE.json").read_text(encoding="utf-8"))
        for row in cov_doc["requirements"]:
            if row.get("source_id") == "REQ-1":
                row["coverage"] = "COVERED"; row["evidence_id"] = "EV-T00"
        (mig / "EXECUTION/COVERAGE.json").write_text(json.dumps(cov_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        mp = json.loads((mig / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        old_d = json.loads((mig / "construction/effective-plan.json").read_text(encoding="utf-8"))["plan_digest"]
        for task in mp["tasks"]:
            if task["task_id"] == "T02":
                task["title"] = "Booking (revised)"
        mp["plan_migration"] = {"from_plan_digest": old_d, "added": [], "modified": ["T02"],
                                 "removed": [], "preserved_task_ids": ["T00", "T01"],
                                 "affected_evidence": ["T02"],
                                 "approval_ref": "EXECUTION/PLAN_MIGRATION_APPROVAL.json",
                                 "rollback": "restore previous"}
        (mig / "ONEPACK_PLAN.json").write_text(json.dumps(mp, ensure_ascii=False, indent=2), encoding="utf-8")
        write(mig / "EXECUTION/PLAN_MIGRATION_APPROVAL.json", json.dumps({
            "status": "APPROVED", "from_plan_digest": old_d, "approved_by": "fixture-approver"
        }, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(mig), "--write"])
        mt = json.loads((mig / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        ma = json.loads((mig / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        mc = json.loads((mig / "EXECUTION/COVERAGE.json").read_text(encoding="utf-8"))
        mig_ok = (code == 0
                  and next((x.get("status") for x in mt["tasks"] if x["task_id"] == "T00"), None) == "DONE"
                  and next((x.get("status") for x in ma["gates"] if x["gate_id"] == "A-T00-1"), None) == "PASS"
                  and next((x.get("coverage") for x in mc["requirements"] if x.get("source_id") == "REQ-1"), None) == "COVERED")
        results.append({"step": "migration:preserve-evidence",
                        "status": "PASS" if mig_ok else "FAIL", "detail": out[:400]})
        # Reverse test ownership and secret-path checks.
        ownneg = Path(td) / "chain-ownership-row-missing"
        shutil.copytree(chain, ownneg)
        oep = json.loads((ownneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        oep["hardening"] = True
        (ownneg / "construction/effective-plan.json").write_text(json.dumps(oep, ensure_ascii=False, indent=2), encoding="utf-8")
        od = json.loads((ownneg / "EXECUTION/TEST_OWNERSHIP.json").read_text(encoding="utf-8"))
        od["rows"] = od["rows"][1:]
        (ownneg / "EXECUTION/TEST_OWNERSHIP.json").write_text(json.dumps(od, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(ownneg)])
        results.append({"step": "test-ownership:row-missing-negative",
                        "status": "PASS" if has_finding(out, "TEST_OWNERSHIP_ROW_MISSING", "P1") else "FAIL", "detail": out[:300]})
        sec = Path(td) / "chain-secret-paths"
        shutil.copytree(chain, sec)
        ep = json.loads((sec / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in ep["tasks"]:
            if task["task_id"] == "T00":
                task["write_paths"] += ["secrets/provider.json", ".env.production"]
        (sec / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(sec)])
        results.append({"step": "policy:secret-paths-negative",
                        "status": "PASS" if has_finding(out, "TASK_WRITE_SECRET", "P1") else "FAIL", "detail": out[:300]})
        # A gate without its audit plan/receipts is not independent evidence.
        aeg = Path(td) / "chain-audit-evidence-missing"
        shutil.copytree(chain, aeg)
        shutil.rmtree(aeg / "EXECUTION/AUDIT_RECEIPTS", ignore_errors=True)
        (aeg / "EXECUTION/AUDIT_PLAN.json").unlink(missing_ok=True)
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(aeg)])
        results.append({"step": "team-audit:evidence-missing-negative",
                        "status": "PASS" if has_finding(out, "TEAM_AUDIT_PLAN_MISSING", "P0") else "FAIL",
                        "detail": out[:400]})
        # Per-START handoff: every START closes into a resumable contract.
        registry = json.loads((chain / "EXECUTION/START_HANDOFFS.json").read_text(encoding="utf-8"))
        entries = {e.get("from_start"): e for e in registry.get("starts") or []}
        expected = {"START_00", "START_01"}
        ok = expected <= set(entries) and all(
            e.get("close_requires") and e.get("resume_point") == "state/STATE.json"
            and e.get("next_legal_entry") for e in entries.values())
        results.append({"step": "start-handoffs:registry",
                        "status": "PASS" if ok else "FAIL",
                        "detail": f"{len(entries)} entries"})
        hneg = Path(td) / "chain-handoff-neg"
        shutil.copytree(chain, hneg)
        ep = json.loads((hneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["hardening"] = True
        if ep.get("starts"):
            ep["starts"][-1].pop("handoff_contract", None)
        (hneg / "construction/effective-plan.json").write_text(
            json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(hneg)])
        results.append({"step": "start-handoffs:missing-negative",
                        "status": "PASS" if has_finding(out, "START_HANDOFF_MISSING", "P1") else "FAIL",
                        "detail": out.strip()[:300]})
        rneg = Path(td) / "chain-handoff-registry-neg"
        shutil.copytree(chain, rneg)
        ren = json.loads((rneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ren["hardening"] = True
        (rneg / "construction/effective-plan.json").write_text(
            json.dumps(ren, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        rd = json.loads((rneg / "EXECUTION/START_HANDOFFS.json").read_text(encoding="utf-8"))
        rd["starts"] = [e for e in rd.get("starts") or [] if e.get("from_start") != "START_01"]
        (rneg / "EXECUTION/START_HANDOFFS.json").write_text(
            json.dumps(rd, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rneg)])
        results.append({"step": "start-handoffs:registry-negative",
                        "status": "PASS" if has_finding(out, "START_HANDOFF_REGISTRY_ROW_MISSING", "P1") else "FAIL",
                        "detail": out.strip()[:300]})
        # Task capsules must expose the exact acceptance gates and not inherit
        # artifacts from NOT_APPLICABLE quality families.
        task_md = (chain / "construction/tasks/T00.md").read_text(encoding="utf-8")
        task_ok = ("## Acceptance gates" in task_md and "A-T00-1" in task_md
                   and "command=" in task_md and "## Task close" in task_md)
        results.append({"step": "task-detail:acceptance-gates",
                        "status": "PASS" if task_ok else "FAIL",
                        "detail": "gate table + close contract" if task_ok else task_md[:300]})
        acc_doc = json.loads((chain / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        t00_gate = next((g for g in acc_doc.get("gates") or [] if g.get("gate_id") == "A-T00-1"), {})
        art_ok = "axe_report" not in (t00_gate.get("required_artifacts") or [])
        results.append({"step": "task-detail:required-artifacts",
                        "status": "PASS" if art_ok else "FAIL",
                        "detail": json.dumps(t00_gate.get("required_artifacts"))[:300]})
        tneg = Path(td) / "chain-task-impact-neg"
        shutil.copytree(chain, tneg)
        tep = json.loads((tneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        tep["hardening"] = True
        if tep.get("tasks"):
            tep["tasks"][0]["impact_profile"] = {"ui_surfaces": [], "interactive_ui_change": True}
        (tneg / "construction/effective-plan.json").write_text(
            json.dumps(tep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(tneg)])
        results.append({"step": "task-impact:contradiction-negative",
                        "status": "PASS" if code != 0 and "TASK_IMPACT_CONTRADICTION" in out else "FAIL",
                        "detail": out.strip()[:300]})
        # v4.0: Task E2E binding, deferral, journey registry and deployment contract.
        delivery = Path(td) / "delivery"
        delivery.mkdir()
        make_delivery_package(delivery)
        code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(delivery), "--write"])
        results.append({"step": "delivery-build", "status": "PASS" if code == 0 else "FAIL", "detail": out.strip()[:400]})
        if code == 0:
            results.append({"step": "delivery-team-audit",
                            "status": "PASS" if refresh_team_audit(delivery) == 0 else "FAIL",
                            "detail": "fixture team audit"})
        code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(delivery), "--check"])
        results.append({"step": "delivery-idempotent", "status": "PASS" if code == 0 else "FAIL", "detail": out.strip()[:300]})
        sg = Path(td) / "delivery-start-write-blocked"
        shutil.copytree(delivery, sg)
        ep = json.loads((sg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep.pop("runtime_data_policy", None)
        (sg / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        sa = json.loads((sg / "EXECUTION/AUTHORIZATION.json").read_text(encoding="utf-8"))
        sa["status"] = "GRANTED"; sa["scope"] = {"starts": ["START_00"]}
        (sg / "EXECUTION/AUTHORIZATION.json").write_text(json.dumps(sa, ensure_ascii=False, indent=2), encoding="utf-8")
        write_cognition_receipt(sg, "START_00")
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(sg), "--write"])
        results.append({"step": "start:verify-write-negative",
                        "status": "PASS" if code != 0 and "PACKAGE_VERIFY_FAILED" in out else "FAIL", "detail": out[:300]})
        _sg_pd = json.loads((sg / "construction/effective-plan.json").read_text(encoding="utf-8")).get("plan_digest")
        sa.update({"authorization_id": "AUTH-FIXTURE", "granted_by": "fixture-user",
                   "budget": {"limit": 0}, "terminal": "PACKAGE_DELIVERED",
                   "package_digest": _sg_pd, "plan_digest": _sg_pd})
        (sg / "EXECUTION/AUTHORIZATION.json").write_text(json.dumps(sa, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "dispatch", "START_00", "--root", str(sg)])
        results.append({"step": "dispatch:verify-no-write-negative",
                        "status": "PASS" if code != 0 and "PACKAGE_VERIFY_FAILED" in out else "FAIL", "detail": out[:300]})
        pe = Path(td) / "delivery-provider-empty-refs"
        shutil.copytree(delivery, pe)
        ep = json.loads((pe / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["provider_contract"] = []
        for task in ep["tasks"]:
            if task["task_id"] == "T01":
                task["provider_ids"] = ["email"]
        (pe / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(pe)])
        results.append({"step": "provider:empty-refs-negative",
                        "status": "PASS" if has_finding(out, "PROVIDER_CONTRACT_MISSING", "P1") else "FAIL", "detail": out[:300]})
        if Draft202012Validator:
            try:
                uxs = json.loads((SCHEMAS / "ux_gates.schema.json").read_text(encoding="utf-8"))
                uxd = json.loads((delivery / "EXECUTION/UX_GATES.json").read_text(encoding="utf-8"))
                Draft202012Validator(uxs).validate(uxd)
                results.append({"step": "schema-instance:ux-gates", "status": "PASS"})
            except Exception as exc:  # noqa: BLE001
                results.append({"step": "schema-instance:ux-gates", "status": "FAIL", "detail": str(exc)[:400]})
        else:
            results.append({"step": "schema-instance:ux-gates", "status": "FAIL", "detail": "jsonschema unavailable"})
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(delivery)])
        delivery_out = out
        d = json.loads(out) if out.strip().startswith("{") else {}
        codes = {f.get("code") for f in d.get("findings") or []}
        binding_ok = ("TASK_E2E_BINDING_MISSING" not in codes
                      and "TASK_E2E_BINDING_INVALID" not in codes
                      and "JOURNEY_P0_NO_OWNER" not in codes
                      and "JOURNEY_FOCUSED_OWNER_NOT_BOUND" not in codes
                      and "TASK_E2E_DEFERRED_NO_OWNER" not in codes
                      and "TASK_E2E_DEFERRED_UNKNOWN" not in codes
                      and "DEPLOYMENT_CONTRACT_MISSING" not in codes)
        results.append({"step": "delivery-binding:positive", "status": "PASS" if binding_ok and pkg_ok(out) else "FAIL",
                        "detail": json.dumps(sorted(codes))[:400]})
        tmd = (delivery / "construction/tasks/T01.md").read_text(encoding="utf-8")
        results.append({"step": "delivery-binding:task-context",
                        "status": "PASS" if "## E2E binding" in tmd and "A-T01-A11Y" in tmd else "FAIL",
                        "detail": tmd[:300]})
        dp = Path(td) / "delivery-no-data-policy"
        shutil.copytree(delivery, dp)
        ep = json.loads((dp / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep.pop("runtime_data_policy", None)
        (dp / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(dp)])
        results.append({"step": "data-policy:missing-negative",
                        "status": "PASS" if has_finding(out, "DATA_POLICY_MISSING", "P1") else "FAIL", "detail": out[:300]})
        dm = Path(td) / "delivery-runtime-mock"
        shutil.copytree(delivery, dm)
        ep = json.loads((dm / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["runtime_data_policy"]["runtime_mock"] = "ALLOWED"
        ep["runtime_data_policy"]["demo_fallback"] = "ALLOWED"
        (dm / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(dm)])
        dm_ok = (has_finding(out, "DATA_POLICY_RUNTIME_MOCK", "P1")
                 and has_finding(out, "DATA_POLICY_DEMO_FALLBACK", "P1"))
        results.append({"step": "data-policy:runtime-mock-negative",
                        "status": "PASS" if dm_ok else "FAIL", "detail": out[:300]})
        ux_positive = not {c for c in codes if c.startswith(("UX_", "UI_"))} and pkg_ok(delivery_out)
        results.append({"step": "ux-contract:positive",
                        "status": "PASS" if ux_positive else "FAIL",
                        "detail": json.dumps(sorted(c for c in codes if c.startswith(("UX_", "UI_"))))[:400]})
        ux = Path(td) / "delivery-ux-contract-missing"
        shutil.copytree(delivery, ux)
        ep = json.loads((ux / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep.pop("ux_design_contract", None)
        (ux / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(ux)])
        results.append({"step": "ux-contract:missing-negative",
                        "status": "PASS" if has_finding(out, "UX_CONTRACT_MISSING", "P1") else "FAIL", "detail": out[:300]})
        uxs = Path(td) / "delivery-ux-no-source"
        shutil.copytree(delivery, uxs)
        ep = json.loads((uxs / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["ux_design_contract"]["design_inputs"] = []
        (uxs / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxs)])
        results.append({"step": "ux-contract:no-source-negative",
                        "status": "PASS" if has_finding(out, "UX_DESIGN_SOURCE_MISSING", "P1") else "FAIL", "detail": out[:300]})
        uxt = Path(td) / "delivery-ux-task-unbound"
        shutil.copytree(delivery, uxt)
        ep = json.loads((uxt / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in ep["tasks"]:
            if task["task_id"] == "T01":
                for key in ("design_system_id", "design_baseline_id", "tokens_ref", "component_refs", "route_ids"):
                    task.pop(key, None)
        (uxt / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxt)])
        ux_codes = {f.get("code") for f in (json.loads(out).get("findings") or [])} if out.strip().startswith("{") else set()
        results.append({"step": "ux-task:unbound-negative",
                        "status": "PASS" if {"UX_TASK_DESIGN_UNBOUND", "UX_TASK_COMPONENT_UNBOUND"} <= ux_codes else "FAIL",
                        "detail": json.dumps(sorted(ux_codes))[:400]})
        uxtok = Path(td) / "delivery-ux-token-unbound"
        shutil.copytree(delivery, uxtok)
        ep = json.loads((uxtok / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["ux_design_contract"]["design_system"]["tokens_ref"] = ""
        for task in ep["tasks"]:
            if task["task_id"] == "T01":
                task.pop("tokens_ref", None)
        (uxtok / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxtok)])
        results.append({"step": "ux-task:token-unbound-negative",
                        "status": "PASS" if has_finding(out, "UX_TASK_TOKEN_UNBOUND", "P1") else "FAIL", "detail": out[:300]})
        uxm = Path(td) / "delivery-ux-skill-mandatory"
        shutil.copytree(delivery, uxm)
        ep = json.loads((uxm / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep.setdefault("ui_construction_policy", {}).setdefault("external_skill", {})["mandatory"] = True
        (uxm / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxm)])
        results.append({"step": "ux-skill:mandatory-negative",
                        "status": "PASS" if has_finding(out, "UX_SKILL_MANDATORY_FORBIDDEN", "P1") else "FAIL", "detail": out[:300]})
        uxf = Path(td) / "delivery-ux-skill-fake"
        shutil.copytree(delivery, uxf)
        ep = json.loads((uxf / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for row in ep["ux_design_contract"].get("skill_adoption") or []:
            row.update({"decision": "VERIFIED_IN_RUNTIME", "artifact": None, "runtime_evidence": None})
        (uxf / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxf)])
        results.append({"step": "ux-skill:runtime-unproven-negative",
                        "status": "PASS" if has_finding(out, "UX_SKILL_RUNTIME_UNPROVEN", "P1") else "FAIL", "detail": out[:300]})
        uxg = Path(td) / "delivery-ux-gate-false-pass"
        shutil.copytree(delivery, uxg)
        gp = uxg / "EXECUTION/UX_GATES.json"
        gd = json.loads(gp.read_text(encoding="utf-8"))
        gd["gates"]["G1"] = {"status": "PASS", "evidence_refs": [], "reviewer": None}
        gp.write_text(json.dumps(gd, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxg)])
        results.append({"step": "ux-gate:false-pass-negative",
                        "status": "PASS" if has_finding(out, "UX_GATE_PREMATURE_PASS", "P1") else "FAIL", "detail": out[:300]})
        ds = Path(td) / "delivery-static-wrong-shape"
        shutil.copytree(delivery, ds)
        ep = json.loads((ds / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["runtime_data_policy"]["mode"] = "STATIC_CONTENT"
        (ds / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(ds)])
        results.append({"step": "data-policy:static-shape-negative",
                        "status": "PASS" if has_finding(out, "DATA_POLICY_STATIC_SHAPE", "P1") else "FAIL", "detail": out[:300]})
        uxdecision = Path(td) / "delivery-ux-decision-ref"
        shutil.copytree(delivery, uxdecision)
        ep = json.loads((uxdecision / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for row in ep["ux_design_contract"].get("skill_adoption") or []:
            row.update({"decision": "ADOPTED_IN_DECISION", "decision_ref": None})
        (uxdecision / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxdecision)])
        results.append({"step": "ux-skill:decision-ref-negative",
                        "status": "PASS" if has_finding(out, "UX_SKILL_DECISION_REF_MISSING", "P1") else "FAIL", "detail": out[:300]})
        uxpass = Path(td) / "delivery-ux-design-pass-label"
        shutil.copytree(delivery, uxpass)
        ep = json.loads((uxpass / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["ux_design_contract"]["design_inputs"] = [{
            "input_id": "UX-PASS", "kind": "DESIGN_PASS", "source": "design-pass",
            "authority": "EVIDENCE", "status": "USED"}]
        (uxpass / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxpass)])
        results.append({"step": "ux-design-pass:unproven-negative",
                        "status": "PASS" if has_finding(out, "UX_DESIGN_PASS_SOURCE_UNPROVEN", "P1") else "FAIL", "detail": out[:300]})
        uxroute = Path(td) / "delivery-ux-route-only"
        shutil.copytree(delivery, uxroute)
        ep = json.loads((uxroute / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in ep["tasks"]:
            if task["task_id"] == "T01":
                task["impact_profile"] = {}
                task["affected_layers"] = []
                task["quality_selection"] = []
                task["ux_journeys"] = []
                task["ux_decisions"] = []
        (uxroute / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxroute)])
        results.append({"step": "ux-task:route-only-negative",
                        "status": "PASS" if has_finding(out, "TASK_MISSING_QUALITY", "P1") or has_finding(out, "UX_TASK_DESIGN_UNBOUND", "P1") else "FAIL",
                        "detail": out[:300]})
        uxd = Path(td) / "delivery-ux-contract-drift"
        shutil.copytree(delivery, uxd)
        up = uxd / "EXECUTION/UX_CONTRACT.json"
        ud = json.loads(up.read_text(encoding="utf-8"))
        ud["applicability"] = "NOT_APPLICABLE"
        up.write_text(json.dumps(ud, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxd)])
        results.append({"step": "ux-contract:drift-negative",
                        "status": "PASS" if has_finding(out, "UX_CONTRACT_DRIFT", "P1") else "FAIL", "detail": out[:300]})
        uxr = Path(td) / "delivery-ux-rebuild"
        shutil.copytree(delivery, uxr)
        rp = uxr / "EXECUTION/UX_GATES.json"
        rd = json.loads(rp.read_text(encoding="utf-8"))
        rd["gates"]["G7"] = {"status": "BLOCKED", "evidence_refs": ["obs-1"],
                              "reviewer": "reviewer-1", "reviewer_role": "UX_DESIGN", "notes": "blocked"}
        rp.write_text(json.dumps(rd, ensure_ascii=False, indent=2), encoding="utf-8")
        run([str(CHECKS / "build_onepack.py"), "--root", str(uxr), "--write"])
        rd2 = json.loads(rp.read_text(encoding="utf-8"))
        results.append({"step": "ux-gates:rebuild-preserve",
                        "status": "PASS" if rd2["gates"]["G7"].get("status") == "BLOCKED" else "FAIL",
                        "detail": json.dumps(rd2["gates"]["G7"])[:300]})
        uxfake = Path(td) / "delivery-ux-fake-evidence"
        shutil.copytree(delivery, uxfake)
        ep = json.loads((uxfake / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for row in ep["ux_design_contract"].get("skill_adoption") or []:
            row.update({"decision": "VERIFIED_IN_RUNTIME", "artifact": "docs/not-there",
                        "runtime_evidence": "install.log"})
        (uxfake / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxfake)])
        results.append({"step": "ux-skill:fake-evidence-negative",
                        "status": "PASS" if has_finding(out, "UX_SKILL_RUNTIME_UNPROVEN", "P1") else "FAIL", "detail": out[:300]})
        uxtok = Path(td) / "delivery-ux-token-mismatch"
        shutil.copytree(delivery, uxtok)
        ep = json.loads((uxtok / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in ep["tasks"]:
            if task["task_id"] == "T01":
                task["tokens_ref"] = "CURRENT_SPEC/components.json"
        (uxtok / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(uxtok)])
        results.append({"step": "ux-task:token-mismatch-negative",
                        "status": "PASS" if has_finding(out, "UX_TASK_TOKEN_MISMATCH", "P2") else "FAIL", "detail": out[:300]})
        dneg = Path(td) / "delivery-no-binding"
        shutil.copytree(delivery, dneg)
        ep = json.loads((dneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["tasks"][2].pop("e2e_binding", None)
        (dneg / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(dneg)])
        results.append({"step": "delivery-binding:missing-negative",
                        "status": "PASS" if has_finding(out, "TASK_E2E_BINDING_MISSING", "P1") else "FAIL",
                        "detail": out[:300]})
        dtarget = Path(td) / "delivery-deferred-no-owner"
        shutil.copytree(delivery, dtarget)
        ep = json.loads((dtarget / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in ep["tasks"]:
            if task["task_id"] == "T01":
                task.pop("e2e_binding", None)
        (dtarget / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(dtarget)])
        results.append({"step": "delivery-deferred:negative",
                        "status": "PASS" if has_finding(out, "TASK_E2E_DEFERRED_NO_OWNER", "P1") else "FAIL",
                        "detail": out[:300]})
        una = Path(td) / "delivery-ui-na"
        shutil.copytree(delivery, una)
        ep = json.loads((una / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in ep["tasks"]:
            if task["task_id"] == "T01":
                task["e2e_binding"] = {"mode": "NOT_APPLICABLE", "reason": "fixture escape"}
        (una / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(una)])
        results.append({"step": "delivery-ui-na:negative",
                        "status": "PASS" if has_finding(out, "TASK_E2E_BINDING_INVALID", "P1") else "FAIL",
                        "detail": out[:300]})
        rootneg = Path(td) / "delivery-root-aggregation"
        shutil.copytree(delivery, rootneg)
        ep = json.loads((rootneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in ep["tasks"]:
            if task["task_id"] == "T00":
                task["write_paths"] = ["src/api/users/a.ts"]
            elif task["task_id"] == "T02":
                task["write_paths"] = ["src/api/users/b.ts"]
        (rootneg / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rootneg)])
        results.append({"step": "root-aggregation:negative",
                        "status": "PASS" if code != 0 and "SEMANTIC_LEDGER_OWNER_" in out else "FAIL",
                        "detail": out[:400]})
        naneg = Path(td) / "delivery-na-reason"
        shutil.copytree(delivery, naneg)
        ep = json.loads((naneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in ep["tasks"]:
            if task["task_id"] == "T01":
                for q in task.get("quality_selection") or []:
                    if q.get("technique") == "A11Y_AUTOMATED":
                        q["decision"] = "NOT_APPLICABLE"
                        q["reason"] = "fixture factual reason: no rendered accessibility surface"
                        q["reviewer"] = "fixture-a11y-reviewer"
                        q["evidence"] = "docs/ui-skill"
        (naneg / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(naneg)])
        results.append({"step": "quality-na:reasoned-positive",
                        "status": "PASS" if "TASK_QUALITY_REQUIRED_NA" not in out else "FAIL",
                        "detail": out[:300]})
        jneg = Path(td) / "delivery-no-journey-owner"
        shutil.copytree(delivery, jneg)
        ep = json.loads((jneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        if ep.get("journey_registry"):
            ep["journey_registry"][0]["focused_tasks"] = []
        (jneg / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(jneg)])
        results.append({"step": "delivery-journey:negative",
                        "status": "PASS" if has_finding(out, "JOURNEY_P0_NO_OWNER", "P1") else "FAIL",
                        "detail": out[:300]})
        hmiss = Path(td) / "delivery-e2e-harness-missing"
        shutil.copytree(delivery, hmiss)
        ep = json.loads((hmiss / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep.pop("e2e_harness", None)
        (hmiss / "construction/effective-plan.json").write_text(
            json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(hmiss)])
        results.append({"step": "e2e:harness-missing-negative",
                        "status": "PASS" if has_finding(out, "E2E_HARNESS_MISSING", "P1") else "FAIL",
                        "detail": out[:300]})
        hcfg = Path(td) / "delivery-e2e-harness-config"
        shutil.copytree(delivery, hcfg)
        ep = json.loads((hcfg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["e2e_harness"]["config_path"] = "tests/e2e/not-there.config.ts"
        (hcfg / "construction/effective-plan.json").write_text(
            json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(hcfg)])
        hcfg_bad = has_finding(out, "E2E_HARNESS_CONFIG_FILE", "P1")
        (hcfg / "tests/e2e/fake.config.ts").write_text("export default {};\n", encoding="utf-8")
        ep["e2e_harness"]["config_path"] = "tests/e2e/fake.config.ts"
        (hcfg / "construction/effective-plan.json").write_text(
            json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(hcfg)])
        hcfg_fake = has_finding(out, "E2E_HARNESS_CONFIG_FILE", "P1")
        results.append({"step": "e2e:harness-config-negative",
                        "status": "PASS" if hcfg_bad and hcfg_fake else "FAIL",
                        "detail": f"missing={hcfg_bad} fake={hcfg_fake}"})
        hna = Path(td) / "delivery-e2e-harness-na"
        shutil.copytree(delivery, hna)
        ep = json.loads((hna / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["e2e_harness"] = {"applicability": "NOT_APPLICABLE",
                             "reason": "fixture pretends no browser exists"}
        (hna / "construction/effective-plan.json").write_text(
            json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(hna)])
        results.append({"step": "e2e:harness-na-negative",
                        "status": "PASS" if has_finding(out, "E2E_HARNESS_NA_BROWSER", "P1") else "FAIL",
                        "detail": out[:300]})
        jex = Path(td) / "delivery-journey-not-executable"
        shutil.copytree(delivery, jex)
        ep = json.loads((jex / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in ep.get("tasks") or []:
            if isinstance(task, dict) and isinstance(task.get("e2e_binding"), dict):
                task["e2e_binding"]["journey_ids"] = []
        (jex / "construction/effective-plan.json").write_text(
            json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(jex)])
        results.append({"step": "e2e:journey-executable-negative",
                        "status": "PASS" if has_finding(out, "JOURNEY_NOT_EXECUTABLE", "P1") else "FAIL",
                        "detail": out[:300]})
        audit_miss = Path(td) / "delivery-audit-machine"
        shutil.copytree(delivery, audit_miss)
        _eff_path = audit_miss / "construction/effective-plan.json"
        _eff_doc = json.loads(_eff_path.read_text(encoding="utf-8"))
        _eff_doc.pop("e2e_harness", None)
        _eff_path.write_text(json.dumps(_eff_doc, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
        run([str(CHECKS / "team_audit.py"), "prepare", "--root", str(audit_miss)])
        write_team_receipts(audit_miss, dispositions=False)
        _mc, _mo = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(audit_miss), "--write"])
        _undispositioned = ("AUDIT_MACHINE_FINDING_UNDISPOSITIONED" in _mo and _mc != 0)
        _scope = json.loads((delivery / "EXECUTION/AUDIT_SCOPE_MAP.json").read_text(encoding="utf-8"))
        _harness_facts = [f for f in _scope.get("facts") or []
                          if f.get("fact_id") == "CONTRACT:e2e_harness"]
        _e2e_role = next((r for r in _scope.get("roles") or []
                          if r.get("role") == "E2E_RELEASE"), {}) if isinstance(_scope.get("roles"), list) else {}
        if not _e2e_role:
            _e2e_role = (_scope.get("roles") or {}).get("E2E_RELEASE") or {}
        _fact_bound = bool(_harness_facts) and "CONTRACT:e2e_harness" in (
            _e2e_role.get("fact_ids") or [])
        _rec_path = audit_miss / "EXECUTION/AUDIT_RECEIPTS/E2E_RELEASE.json"
        _rec = json.loads(_rec_path.read_text(encoding="utf-8"))
        _plan_doc = json.loads((audit_miss / "EXECUTION/AUDIT_PLAN.json").read_text(encoding="utf-8"))
        _rec["dispositions"] = [{"code": str(f.get("code") or ""),
                                 "where": str(f.get("where") or ""),
                                 "decision": "REFUTED",
                                 "reason": "fixture audit reviewed the finding and rejects the package"}
                                for f in _plan_doc.get("machine_findings") or []]
        _rec_path.write_text(json.dumps(_rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _dc, _do = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(audit_miss), "--write"])
        _disposed = (_dc == 0 and "AUDIT_MACHINE_FINDING_UNDISPOSITIONED" not in _do)
        results.append({"step": "team-audit:machine-finding",
                        "status": "PASS" if _undispositioned and _fact_bound and _disposed else "FAIL",
                        "detail": f"undispositioned={_undispositioned} fact={_fact_bound} "
                                  f"disposed={_disposed} {_mo[:400]}"})
        tmiss = Path(td) / "delivery-test-obligation"
        shutil.copytree(delivery, tmiss)
        _te = json.loads((tmiss / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for _t in _te.get("tasks") or []:
            if str(_t.get("task_id")) == "T00":
                _t["test_paths"] = []
        (tmiss / "construction/effective-plan.json").write_text(
            json.dumps(_te, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        _tc, _to = run([str(CHECKS / "onepack.py"), "verify", "--root", str(tmiss)])
        _tmiss = has_finding(_to, "TASK_TEST_OBLIGATION_MISSING", "P1")
        for _t in _te.get("tasks") or []:
            if str(_t.get("task_id")) == "T00":
                _t["test_obligation"] = {"decision": "N/A", "reason": "docs-only fixture",
                                         "reviewer": "fixture-reviewer", "evidence": "docs/ui-skill"}
        (tmiss / "construction/effective-plan.json").write_text(
            json.dumps(_te, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        _tc2, _to2 = run([str(CHECKS / "onepack.py"), "verify", "--root", str(tmiss)])
        results.append({"step": "task:test-obligation",
                        "status": "PASS" if _tmiss and not has_finding(
                            _to2, "TASK_TEST_OBLIGATION_MISSING", "P1") else "FAIL",
                        "detail": f"missing={_tmiss} after={_to2[:300]}"})
        qmiss = Path(td) / "delivery-quality-decision"
        shutil.copytree(delivery, qmiss)
        _qe = json.loads((qmiss / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for _t in _qe.get("tasks") or []:
            if str(_t.get("task_id")) == "T01":
                _t["quality_selection"] = [q for q in (_t.get("quality_selection") or [])
                                           if str(q.get("technique")) != "A11Y_AUTOMATED"]
        (qmiss / "construction/effective-plan.json").write_text(
            json.dumps(_qe, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        _qc, _qo = run([str(CHECKS / "onepack.py"), "verify", "--root", str(qmiss)])
        _qmiss = has_finding(_qo, "TASK_QUALITY_DECISION_MISSING", "P1")
        for _t in _qe.get("tasks") or []:
            if str(_t.get("task_id")) == "T01":
                _t.setdefault("quality_selection", []).append({
                    "technique": "A11Y_AUTOMATED", "decision": "N/A",
                    "reason": "fixture has no accessibility surface",
                    "reviewer": "fixture-a11y", "evidence": "docs/ui-skill"})
        (qmiss / "construction/effective-plan.json").write_text(
            json.dumps(_qe, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        _qc2, _qo2 = run([str(CHECKS / "onepack.py"), "verify", "--root", str(qmiss)])
        results.append({"step": "quality:required-decision-missing",
                        "status": "PASS" if _qmiss and not has_finding(
                            _qo2, "TASK_QUALITY_DECISION_MISSING", "P1") else "FAIL",
                        "detail": f"missing={_qmiss} after={_qo2[:300]}"})

        ddep = Path(td) / "delivery-no-deployment"
        shutil.copytree(delivery, ddep)
        ep = json.loads((ddep / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep.pop("deployment_contract", None)
        (ddep / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(ddep)])
        results.append({"step": "delivery-deployment:missing-negative",
                        "status": "PASS" if has_finding(out, "DEPLOYMENT_CONTRACT_MISSING", "P1") else "FAIL",
                        "detail": out[:300]})
        deploy = Path(td) / "deployment"
        deploy.mkdir()
        make_deployment_package(deploy)
        code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(deploy), "--write"])
        results.append({"step": "deployment-build", "status": "PASS" if code == 0 else "FAIL", "detail": out.strip()[:400]})
        if code == 0:
            results.append({"step": "deployment-team-audit",
                            "status": "PASS" if refresh_team_audit(deploy) == 0 else "FAIL",
                            "detail": "fixture team audit"})
        code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(deploy), "--check"])
        results.append({"step": "deployment-idempotent", "status": "PASS" if code == 0 else "FAIL", "detail": out.strip()[:300]})
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(deploy)])
        d = json.loads(out) if out.strip().startswith("{") else {}
        codes = {f.get("code") for f in d.get("findings") or []}
        dep_bad = {c for c in codes if c.startswith("DEPLOYMENT_") or c.startswith("PROVIDER_") or c == "POST_RELEASE_CHECKS_MISSING"}
        results.append({"step": "deployment-chain:positive", "status": "PASS" if not dep_bad and pkg_ok(out) else "FAIL",
                        "detail": json.dumps(sorted(dep_bad))[:400]})
        jcov = Path(td) / "deployment-p0-journey-coverage"
        shutil.copytree(deploy, jcov)
        ep = json.loads((jcov / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for st in ep["deployment_contract"]["stages"]:
            if st.get("stage_id") == "STAGING_FULL":
                st["journey_ids"] = ["J-OTHER"]
            elif st.get("stage_id") == "RC_INDEPENDENT":
                st["critical_journey_ids"] = ["J-OTHER"]
        (jcov / "construction/effective-plan.json").write_text(
            json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(jcov)])
        jcov_bad = (has_finding(out, "STAGING_P0_JOURNEY_UNCOVERED", "P1")
                    and has_finding(out, "RC_P0_JOURNEY_UNCOVERED", "P1"))
        for st in ep["deployment_contract"]["stages"]:
            if st.get("stage_id") in {"STAGING_FULL", "RC_INDEPENDENT"}:
                st["journey_exceptions"] = {"J1": {
                    "reason": "P0 journey is exercised by an approved external harness this stage",
                    "reviewer": "fixture-release-reviewer", "evidence": "docs/ui-skill"}}
        (jcov / "construction/effective-plan.json").write_text(
            json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(jcov)])
        jcov_ok = not (has_finding(out, "STAGING_P0_JOURNEY_UNCOVERED", "P1")
                       or has_finding(out, "RC_P0_JOURNEY_UNCOVERED", "P1"))
        results.append({"step": "e2e:p0-journey-stage-coverage",
                        "status": "PASS" if jcov_bad and jcov_ok else "FAIL",
                        "detail": f"missing={jcov_bad} approved={jcov_ok}"})
        pneg = Path(td) / "deployment-provider-negative"
        shutil.copytree(deploy, pneg)
        ep = json.loads((pneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for p in ep.get("provider_contract") or []:
            p.update({"client_status": "NOT_IMPLEMENTED", "development_mode": "TESTED_SIMULATED",
                      "runtime_fallback": "MOCK", "mock_in_runtime": True,
                      "credential_source": "ABSENT", "production_mode": "LIVE_VERIFIED"})
        (pneg / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(pneg)])
        pneg_codes = {f.get("code") for f in (json.loads(out).get("findings") or [])} if out.strip().startswith("{") else set()
        pneg_need = {"PROVIDER_CLIENT_NOT_IMPLEMENTED", "PROVIDER_DEV_MODE_NOT_REAL",
                     "PROVIDER_FALLBACK_NOT_FAIL_CLOSED", "PROVIDER_RUNTIME_MOCK",
                     "PROVIDER_ABSENT_BUT_LIVE"}
        results.append({"step": "provider:real-client-negative",
                        "status": "PASS" if pneg_need <= pneg_codes else "FAIL",
                        "detail": json.dumps(sorted(pneg_codes))[:400]})
        pabs = Path(td) / "deployment-provider-absent"
        shutil.copytree(deploy, pabs)
        ep = json.loads((pabs / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for p in ep.get("provider_contract") or []:
            p.update({"credential_source": "ABSENT", "configuration_status": "NOT_CONFIGURED",
                      "production_mode": "NOT_CONFIGURED", "probe": None, "probe_receipt": None})
        dep = ep.get("deployment_contract") or {}
        for p in dep.get("providers") or []:
            p.update({"credential_source": "ABSENT", "configuration_status": "NOT_CONFIGURED",
                      "production_mode": "NOT_CONFIGURED", "probe": None, "probe_receipt": None})
        refresh_effective_digest(ep)
        (pabs / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        lp = pabs / "EXECUTION/PROVIDER_CONTRACT.json"
        ld = json.loads(lp.read_text(encoding="utf-8"))
        ld["providers"] = ep.get("provider_contract") or []
        lp.write_text(json.dumps(ld, ensure_ascii=False, indent=2), encoding="utf-8")
        run([str(CHECKS / "build_manifest.py"), "--root", str(pabs)])
        refresh_team_audit(pabs)
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(pabs)])
        pabs_codes = {f.get("code") for f in (json.loads(out).get("findings") or [])} if out.strip().startswith("{") else set()
        results.append({"step": "provider:absent-credentials-positive",
                        "status": "PASS" if not {c for c in pabs_codes if c.startswith("PROVIDER_")} and pkg_ok(out) else "FAIL",
                        "detail": json.dumps(sorted(pabs_codes))[:400]})
        plive = Path(td) / "deployment-provider-no-probe"
        shutil.copytree(deploy, plive)
        ep = json.loads((plive / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for p in ep.get("provider_contract") or []:
            p["probe"] = None
            p["probe_receipt"] = None
        (plive / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(plive)])
        results.append({"step": "provider:live-no-probe-negative",
                        "status": "PASS" if has_finding(out, "PROVIDER_LIVE_WITHOUT_PROBE", "P1") else "FAIL", "detail": out[:300]})
        ledger = json.loads((deploy / "EXECUTION/PROVIDER_CONTRACT.json").read_text(encoding="utf-8"))
        ledger_rows = ledger.get("providers") or []
        pd_ok = (len(ledger_rows) == 1
                 and ledger_rows[0].get("client_status") == "REAL_CLIENT_IMPLEMENTED"
                 and ledger_rows[0].get("runtime_fallback") == "FAIL_CLOSED"
                 and ledger_rows[0].get("mock_in_runtime") is False)
        results.append({"step": "provider:ledger",
                        "status": "PASS" if pd_ok else "FAIL",
                        "detail": json.dumps(ledger_rows)[:300]})
        step = Path(td) / "deployment-no-staging"
        shutil.copytree(deploy, step)
        ep = json.loads((step / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["deployment_contract"]["stages"] = [x for x in ep["deployment_contract"]["stages"]
                                               if x.get("stage_id") != "STAGING_FULL"]
        (step / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(step)])
        results.append({"step": "deployment-chain:stage-negative",
                        "status": "PASS" if has_finding(out, "DEPLOYMENT_STAGE_MISSING", "P1") else "FAIL",
                        "detail": out[:300]})
        rneg = Path(td) / "deployment-no-auth"
        shutil.copytree(deploy, rneg)
        ep = json.loads((rneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["deployment_contract"]["release"]["authorization_required"] = False
        (rneg / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rneg)])
        results.append({"step": "deployment-chain:auth-negative",
                        "status": "PASS" if has_finding(out, "DEPLOYMENT_RELEASE_FIELD", "P1") else "FAIL",
                        "detail": out[:300]})
        # v4.0 execution gate: Task evidence/review and START close evidence.
        execpkg = Path(td) / "execution"
        make_execution_fixture(execpkg)
        code, out = run([str(CHECKS / "execution_gate.py"), "task", "--root", str(execpkg), "--task", "T1"])
        d = json.loads(out) if out.strip().startswith("{") else {}
        results.append({"step": "execution-gate:task-positive",
                        "status": "PASS" if d.get("result") == "PASS" else "FAIL",
                        "detail": json.dumps(d)[:500]})
        code, out = run([str(CHECKS / "execution_gate.py"), "start", "--root", str(execpkg), "--start", "S1"])
        d = json.loads(out) if out.strip().startswith("{") else {}
        results.append({"step": "execution-gate:start-positive",
                        "status": "PASS" if d.get("result") == "PASS" else "FAIL",
                        "detail": json.dumps(d)[:500]})
        tddneg = Path(td) / "execution-no-tdd"
        shutil.copytree(execpkg, tddneg)
        ep = json.loads((tddneg / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        ep["records"] = [x for x in ep["records"] if x.get("evidence_id") != "EV-T1-TDD"]
        (tddneg / "EXECUTION/EVIDENCE_INDEX.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tp = json.loads((tddneg / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        tp["tasks"][0]["evidence_refs"] = ["EV-T1"]
        (tddneg / "EXECUTION/TASKS.json").write_text(json.dumps(tp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "execution_gate.py"), "task", "--root", str(tddneg), "--task", "T1"])
        results.append({"step": "execution-gate:tdd-negative",
                        "status": "PASS" if code != 0 and "TDD" in out else "FAIL", "detail": out[:400]})

        tddred = Path(td) / "execution-red-equals-final"
        shutil.copytree(execpkg, tddred)
        er = json.loads((tddred / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        for row in er["records"]:
            if row.get("evidence_id") == "EV-T1-TDD":
                row["red"]["candidate_tree"] = "sha256:tree-1"
        write(tddred / "EXECUTION/EVIDENCE_INDEX.json", json.dumps(er, ensure_ascii=False, indent=2) + chr(10))
        code, out = run([str(CHECKS / "execution_gate.py"), "task", "--root", str(tddred), "--task", "T1"])
        results.append({"step": "execution-gate:tdd-red-equals-final-negative",
                        "status": "PASS" if code != 0 and "RED candidate equals final" in out else "FAIL",
                        "detail": out[:400]})
        revneg = Path(td) / "execution-no-quality-review"
        shutil.copytree(execpkg, revneg)
        rp = json.loads((revneg / "EXECUTION/REVIEW_RECEIPTS.json").read_text(encoding="utf-8"))
        rp["tasks"][0]["reviews"] = [x for x in rp["tasks"][0]["reviews"] if x.get("stage") != "CODE_QUALITY"]
        (revneg / "EXECUTION/REVIEW_RECEIPTS.json").write_text(json.dumps(rp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "execution_gate.py"), "start", "--root", str(revneg), "--start", "S1"])
        results.append({"step": "execution-gate:review-negative",
                        "status": "PASS" if "CODE_QUALITY" in out else "FAIL", "detail": out[:400]})
        sneg = Path(td) / "execution-no-start-commit"
        shutil.copytree(execpkg, sneg)
        sp = json.loads((sneg / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
        sp["starts"][0].pop("start_commit_sha", None)
        sp["starts"][0].pop("start_commit_tree", None)
        (sneg / "EXECUTION/STARTS.json").write_text(json.dumps(sp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "execution_gate.py"), "start", "--root", str(sneg), "--start", "S1"])
        results.append({"step": "execution-gate:start-commit-negative",
                        "status": "PASS" if "start_commit_sha" in out else "FAIL", "detail": out[:400]})
        rneg = Path(td) / "execution-role-missing"
        shutil.copytree(execpkg, rneg)
        rp = json.loads((rneg / "EXECUTION/REVIEW_RECEIPTS.json").read_text(encoding="utf-8"))
        for review in rp["tasks"][0]["reviews"]:
            review.pop("reviewer_role", None)
        (rneg / "EXECUTION/REVIEW_RECEIPTS.json").write_text(json.dumps(rp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "execution_gate.py"), "task", "--root", str(rneg), "--task", "T1"])
        results.append({"step": "execution-gate:role-negative",
                        "status": "PASS" if code != 0 and "review needs A" in out else "FAIL", "detail": out[:500]})
        uxexec = Path(td) / "execution-ux-gate-fake"
        shutil.copytree(execpkg, uxexec)
        write(uxexec / "construction/effective-plan.json", json.dumps({
            "schema": "ONEPACK_CURRENT_V1", "hardening": True, "plan_digest": "sha256:fixture",
            "ux_design_contract": {"applicability": "REQUIRED"}}))
        write(uxexec / "EXECUTION/UX_GATES.json", json.dumps({
            "gates": {"G7": {"status": "PASS", "evidence_refs": ["missing-visual"],
                             "reviewer": "builder", "reviewer_role": "HUMAN"}},
            "visual_faces": {"V15": {"status": "PASS", "evidence_refs": ["missing-visual"],
                                      "reviewer": "builder", "reviewer_role": "USER"}},
            "plan_digest": "sha256:fixture"}))
        tp = json.loads((uxexec / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        tp["tasks"][0]["impact_profile"] = {"ui_surfaces": ["web"], "interactive_ui_change": True,
                                            "visual_change": True}
        tp["tasks"][0]["route_ids"] = ["/login"]
        (uxexec / "EXECUTION/TASKS.json").write_text(json.dumps(tp, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "execution_gate.py"), "task", "--root", str(uxexec), "--task", "T1"])
        results.append({"step": "execution-gate:ux-gate-fake-negative",
                        "status": "PASS" if "UX gate G6" in out and "UX gate G7" in out and "UX gate V15" in out else "FAIL",
                        "detail": out[:500]})
        qneg = Path(td) / "execution-quality-no-evidence"
        shutil.copytree(execpkg, qneg)
        plan_q = json.loads((qneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task_row in plan_q.get("tasks") or []:
            if task_row.get("task_id") == "T1":
                task_row["quality_selection"] = [{"technique": "A11Y_AUTOMATED", "decision": "REQUIRED",
                                                  "case_ids": ["A-NO-EVIDENCE"]}]
        (qneg / "construction/effective-plan.json").write_text(
            json.dumps(plan_q, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "execution_gate.py"), "task", "--root", str(qneg), "--task", "T1"])
        results.append({"step": "execution-gate:quality-evidence-negative",
                        "status": "PASS" if "required quality" in out else "FAIL", "detail": out[:400]})
        cneg = Path(td) / "execution-task-committed"
        shutil.copytree(execpkg, cneg)
        tp = json.loads((cneg / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        tp["tasks"][0]["status"] = "COMMITTED"
        (cneg / "EXECUTION/TASKS.json").write_text(json.dumps(tp, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "execution_gate.py"), "start", "--root", str(cneg), "--start", "S1", "--require-closed"])
        results.append({"step": "execution-gate:start-committed-negative",
                        "status": "PASS" if code != 0 and "requires DONE" in out else "FAIL", "detail": out[:400]})
        wgate = Path(td) / "execution-write"
        shutil.copytree(execpkg, wgate)
        code, out = run([str(CHECKS / "execution_gate.py"), "task", "--root", str(wgate), "--task", "T1", "--write"])
        results.append({"step": "execution-gate:write",
                        "status": "PASS" if (wgate / "EXECUTION/GATES/TASK-T1.json").is_file() else "FAIL",
                        "detail": out[:300]})
        abneg = Path(td) / "execution-stage-ab-missing"
        shutil.copytree(execpkg, abneg)
        sp = json.loads((abneg / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
        sp["starts"][0]["stage_review_mode"] = "STAGE_AB_REQUIRED"
        (abneg / "EXECUTION/STARTS.json").write_text(json.dumps(sp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "execution_gate.py"), "start", "--root", str(abneg), "--start", "S1"])
        results.append({"step": "execution-gate:stage-ab-negative",
                        "status": "PASS" if "STAGE_REVIEWS" in out else "FAIL", "detail": out[:400]})
        capneg = Path(td) / "delivery-capability-no-proof"
        shutil.copytree(delivery, capneg)
        ep = json.loads((capneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["capability_contract"] = {
            "host_capabilities": [{"capability_id": "browser", "status": "HOST_PROVEN",
                                   "evidence": ["host-browser-probe"]}],
            "adoption": [{"candidate_id": "ui-skill", "kind": "SKILL", "source": "fixture",
                          "adoption_status": "VERIFIED_IN_RUNTIME", "artifact": "docs/ui-skill",
                          "invocation": "fixture", "runtime_evidence": {
                              "run_id": "UI-1", "result": "PASS", "task_id": "T01",
                              "candidate_tree": "sha256:fixture", "host_call_ref": "host-ui-1"}}],
            "cannot_prove": ["real user usability"],
        }
        (capneg / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(capneg)])
        results.append({"step": "capability-contract:positive",
                        "status": "PASS" if not has_finding(out, "CAPABILITY_RUNTIME_NO_PROOF", "P1") else "FAIL",
                        "detail": out[:300]})
        ep["capability_contract"]["adoption"][0].pop("runtime_evidence", None)
        (capneg / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(capneg)])
        results.append({"step": "capability-contract:negative",
                        "status": "PASS" if has_finding(out, "CAPABILITY_RUNTIME_NO_PROOF", "P1") else "FAIL",
                        "detail": out[:300]})
        chg = Path(td) / "delivery-change-binding"
        shutil.copytree(delivery, chg)
        write(chg / "CHANGES/add-x/proposal.md", "# Add X\n\n## Why\n\nx\n\n## What Changes\n\nx\n\n## Impact\n\nx\n")
        ep = json.loads((chg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["delta"] = {"mode": "CHANGE", "baseline": "fixture", "added": ["add-x"],
                       "modified": [], "removed": [], "renamed": [], "affected_consumers": []}
        ep["change_bindings"] = [{"change_id": "add-x", "tasks": ["T01"],
                                  "start_id": "START_00", "archive_after": "START_CLOSE"}]
        (chg / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(chg)])
        results.append({"step": "change-binding:positive",
                        "status": "PASS" if not has_finding(out, "CHANGE_BINDING_TASK_UNKNOWN", "P1") and not has_finding(out, "CHANGE_BINDING_START_UNKNOWN", "P1") else "FAIL",
                        "detail": out[:300]})
        ep.pop("change_bindings", None)
        (chg / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(chg)])
        results.append({"step": "change-binding:negative",
                        "status": "PASS" if has_finding(out, "CHANGE_BINDINGS_MISSING", "P2") else "FAIL",
                        "detail": out[:300]})
        dgate = Path(td) / "deployment-gate"
        dgate.mkdir()
        make_deployment_package(dgate)
        run([str(CHECKS / "build_onepack.py"), "--root", str(dgate), "--write"])
        write_deployment_reviews(dgate)
        code, out = run([str(CHECKS / "execution_gate.py"), "deployment", "--root", str(dgate)])
        d = json.loads(out) if out.strip().startswith("{") else {}
        results.append({"step": "deployment-gate:positive",
                        "status": "PASS" if d.get("result") == "PASS" else "FAIL",
                        "detail": json.dumps(d)[:500]})
        rcdep = Path(td) / "deployment-gate-rc-reuse"
        shutil.copytree(dgate, rcdep)
        rv = json.loads((rcdep / "EXECUTION/DEPLOYMENT_REVIEWS.json").read_text(encoding="utf-8"))
        staging_principal = next(r["principal_id"] for st in rv["stages"] if st["stage_id"] == "STAGING_FULL"
                                 for r in st["reviews"] if r["reviewer_role"] == "E2E_OWNER")
        for st in rv["stages"]:
            if st["stage_id"] == "RC_INDEPENDENT":
                for r in st["reviews"]:
                    if r["reviewer_role"] == "AUDITOR":
                        r["principal_id"] = staging_principal
        (rcdep / "EXECUTION/DEPLOYMENT_REVIEWS.json").write_text(json.dumps(rv, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "execution_gate.py"), "deployment", "--root", str(rcdep)])
        results.append({"step": "deployment-gate:rc-reuse-negative",
                        "status": "PASS" if code != 0 and "RC_INDEPENDENT reuses STAGING_FULL" in out else "FAIL",
                        "detail": out[:400]})
        artdep = Path(td) / "deployment-gate-artifact"
        shutil.copytree(dgate, artdep)
        rv = json.loads((artdep / "EXECUTION/DEPLOYMENT_REVIEWS.json").read_text(encoding="utf-8"))
        for st in rv["stages"]:
            if st["stage_id"] == "RC_INDEPENDENT":
                for r in st["reviews"]:
                    r["artifact_digest"] = "sha256:other"
        (artdep / "EXECUTION/DEPLOYMENT_REVIEWS.json").write_text(json.dumps(rv, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "execution_gate.py"), "deployment", "--root", str(artdep)])
        results.append({"step": "deployment-gate:artifact-negative",
                        "status": "PASS" if code != 0 and "artifact digest differs" in out else "FAIL",
                        "detail": out[:400]})
        roledep = Path(td) / "deployment-gate-role"
        shutil.copytree(dgate, roledep)
        rv = json.loads((roledep / "EXECUTION/DEPLOYMENT_REVIEWS.json").read_text(encoding="utf-8"))
        for st in rv["stages"]:
            if st["stage_id"] == "STAGING_FULL":
                st["reviews"] = [r for r in st["reviews"] if r.get("reviewer_role") != "E2E_OWNER"]
        (roledep / "EXECUTION/DEPLOYMENT_REVIEWS.json").write_text(json.dumps(rv, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "execution_gate.py"), "deployment", "--root", str(roledep)])
        results.append({"step": "deployment-gate:role-negative",
                        "status": "PASS" if code != 0 and "missing reviewer roles" in out else "FAIL",
                        "detail": out[:400]})
        relp = Path(td) / "release-check"
        relp.mkdir()
        write(relp / "construction/effective-plan.json", json.dumps({
            "deployment_contract": {"applicability": "NOT_APPLICABLE",
                                    "reason": "release identity fixture; no host deployment",
                                    "absence_evidence": "no deployable target in this fixture",
                                    "na_approval": {"reviewer": "fixture-release-reviewer",
                                                    "reason": "record-only fixture",
                                                    "evidence": "docs/ui-skill"},
                                    "release": {"record_path": "EXECUTION/RELEASE.json"}}}))
        write(relp / "EXECUTION/STARTS.json", json.dumps({"starts": [
            {"start_id": "START_00", "start_status": "CLOSED_DONE"}]}))
        write(relp / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T00", "status": "DONE"}]}))
        write(relp / "EXECUTION/RC.json", json.dumps({
            "artifact_digest": "sha256:" + "a" * 64,
            "run_id": "RC-1", "observed_postcondition": "same artifact replayed",
            "evidence_origin": "PRODUCT"}))
        write(relp / "EXECUTION/RELEASE.json", json.dumps({
            "release_id": "REL-1", "artifact_digest": "sha256:" + "a" * 64,
            "same_artifact": True, "authorization_ref": "AUTH-1",
            "rc_receipt": "EXECUTION/RC.json",
            "go_no_go": "GO", "rollback": "restore previous",
            "authorization_granted_at": "2026-01-01T00:00:00Z",
            "released_at": "2026-01-01T01:00:00Z",
            "signoff": {"approver": "release-approver", "role": "RELEASE_MANAGER",
                        "reviewer": "independent-release-reviewer",
                        "prepared_by": "release-preparer",
                        "separation_of_duties": True,
                        "authorized_at": "2026-01-01T00:00:00Z"},
            "db_guard": {"backup": "backup-1", "recovery": "restore-tested",
                         "migration_id": "MIG-1", "irreversible": False}}))
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(relp)])
        results.append({"step": "release-check:positive",
                        "status": "PASS" if code == 0 and ("RECORDED" in out or "PASS" in out) else "FAIL",
                        "detail": out[:400]})
        if Draft202012Validator:
            try:
                rs = json.loads((SCHEMAS / "release.schema.json").read_text(encoding="utf-8"))
                rd = json.loads((relp / "EXECUTION/RELEASE.json").read_text(encoding="utf-8"))
                Draft202012Validator(rs).validate(rd)
                results.append({"step": "schema-instance:release", "status": "PASS"})
            except Exception as exc:  # noqa: BLE001
                results.append({"step": "schema-instance:release", "status": "FAIL", "detail": str(exc)[:400]})
        else:
            results.append({"step": "schema-instance:release", "status": "FAIL", "detail": "jsonschema unavailable"})
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(relp),
                         "--release", "EXECUTION/missing-release.json"])
        results.append({"step": "release-check:explicit-missing-negative",
                        "status": "PASS" if code != 0 and "does not exist" in out else "FAIL", "detail": out[:300]})
        demop = Path(td) / "release-demo-go"
        shutil.copytree(relp, demop)
        ep = json.loads((demop / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["runtime_data_policy"] = {"mode": "EXPLICIT_DEMO"}
        (demop / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(demop)])
        results.append({"step": "release-check:demo-go-negative",
                        "status": "PASS" if code != 0 and "EXPLICIT_DEMO" in out else "FAIL", "detail": out[:300]})
        rstage = Path(td) / "release-stage-missing"
        shutil.copytree(relp, rstage)
        ep = json.loads((rstage / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["deployment_contract"]["required_stages"] = ["STAGING_FULL"]
        (rstage / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rstage)])
        results.append({"step": "release-check:stage-missing-negative",
                        "status": "PASS" if code != 0 and "missing stage evidence" in out else "FAIL", "detail": out[:300]})
        rstage_ok = Path(td) / "release-stage-evidence"
        shutil.copytree(relp, rstage_ok)
        ep = json.loads((rstage_ok / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["deployment_contract"]["required_stages"] = ["STAGING_FULL"]
        (rstage_ok / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        rd = json.loads((rstage_ok / "EXECUTION/RELEASE.json").read_text(encoding="utf-8"))
        write(rstage_ok / "evidence/staging.json", json.dumps({
            "stage": "STAGING_FULL", "result": "PASS",
            "artifact_digest": rd.get("artifact_digest"),
            "run_id": "STAGING-RUN-1", "observed_postcondition": "staging journeys pass",
            "evidence_origin": "PRODUCT"}))
        rd["stages"] = [{"stage_id": "STAGING_FULL", "verdict": "PASS",
                         "evidence_ref": "evidence/staging.json",
                         "artifact_digest": rd.get("artifact_digest")}]
        (rstage_ok / "EXECUTION/RELEASE.json").write_text(json.dumps(rd, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rstage_ok)])
        results.append({"step": "release-check:stage-evidence-positive",
                        "status": "PASS" if code == 0 and ("RECORDED" in out or "PASS" in out) else "FAIL", "detail": out[:300]})
        rnogo = Path(td) / "release-no-go"
        shutil.copytree(relp, rnogo)
        (rnogo / "EXECUTION/RELEASE.json").write_text(json.dumps({
            "release_id": "REL-NOGO", "go_no_go": "NO_GO", "rollback": "not needed"
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rnogo)])
        results.append({"step": "release-check:no-go-positive",
                        "status": "PASS" if code == 0 and "NO_GO" in out else "FAIL", "detail": out[:300]})
        rp = json.loads((relp / "EXECUTION/RELEASE.json").read_text(encoding="utf-8"))
        rp.pop("rc_receipt", None)
        rp = json.loads((relp / "EXECUTION/RELEASE.json").read_text(encoding="utf-8"))
        rp.pop("rc_receipt", None)
        (relp / "EXECUTION/RELEASE.json").write_text(json.dumps(rp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(relp)])
        results.append({"step": "release-check:negative",
                        "status": "PASS" if code != 0 and "rc_receipt" in out else "FAIL",
                        "detail": out[:400]})

        # Release assurance: RC receipt must resolve and replay every P0 journey.
        digest_b = "sha256:" + "b" * 64
        rmx = Path(td) / "release-rc-matrix"
        write(rmx / "construction/effective-plan.json", json.dumps({
            "deployment_contract": {"applicability": "REQUIRED",
                                    "required_stages": ["RC_INDEPENDENT"],
                                    "release": {"record_path": "EXECUTION/RELEASE.json"}},
            "journey_registry": [{"journey_id": "J1", "priority": "P0",
                                  "browsers": ["chromium"]}]}))
        write(rmx / "EXECUTION/STARTS.json", json.dumps({"starts": [
            {"start_id": "START_00", "start_status": "CLOSED_DONE"}]}))
        write(rmx / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T00", "status": "DONE"}]}))
        write(rmx / "evidence/rc.json", json.dumps({
            "result": "PASS", "artifact_digest": digest_b,
            "run_id": "RC-MX-RUN", "observed_postcondition": "same artifact replayed",
            "evidence_origin": "PRODUCT"}))
        rc_receipt = {"artifact_digest": digest_b, "fresh_replay": True,
                      "seed_namespace": "rc-seed-1", "environment_id": "rc-env-1",
                      "evidence_origin": "PRODUCT"}
        write(rmx / "EXECUTION/RC.json", json.dumps(rc_receipt))
        rmx_release = {
            "release_id": "REL-MX", "artifact_digest": digest_b,
            "same_artifact": True, "authorization_ref": "AUTH-MX",
            "rc_receipt": "EXECUTION/RC.json", "go_no_go": "GO", "rollback": "restore previous",
            "stages": [{"stage_id": "RC_INDEPENDENT", "verdict": "PASS",
                        "evidence_ref": "evidence/rc.json", "artifact_digest": digest_b}],
            "authorization_granted_at": "2026-01-01T00:00:00Z",
            "released_at": "2026-01-01T01:00:00Z",
            "signoff": {"approver": "release-approver", "role": "RELEASE_MANAGER",
                        "reviewer": "independent-release-reviewer",
                        "prepared_by": "release-preparer",
                        "separation_of_duties": True},
            "db_guard": {"backup": "backup-1", "recovery": "restore-tested",
                         "migration_id": "MIG-1", "irreversible": False}}
        write(rmx / "EXECUTION/RELEASE.json", json.dumps(rmx_release))
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rmx)])
        rmx_missing = "journey_cases" in out
        write(rmx / "evidence/rc-native.json",
              json.dumps({"journey_id": "J1", "browser": "chromium", "result": "PASS",
                          "first_run_status": "PASS", "attempts": 1, "retries": 0,
                          "skipped": 0, "negative_assertions": True}) + "\n")
        _native_sha = hashlib.sha256((rmx / "evidence/rc-native.json").read_bytes()).hexdigest()
        rc_receipt["journey_cases"] = [{
            "journey_id": "J1", "browser": "chromium",
            "status": "PASS", "first_run_status": "PASS",
            "retries": 0, "skipped": 0, "flaky": 0,
            "negative_assertions": True,
            "native_report_path": "evidence/rc-native.json",
            "native_report_sha256": _native_sha}]
        write(rmx / "EXECUTION/RC.json", json.dumps(rc_receipt))
        write(rmx / "EXECUTION/RELEASE.json", json.dumps(rmx_release))
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rmx)])
        rmx_ok = code == 0 and "RC_JOURNEY_MATRIX" not in out and "RC_CASE_" not in out
        results.append({"step": "release:rc-matrix",
                        "status": "PASS" if rmx_missing and rmx_ok else "FAIL",
                        "detail": f"missing={rmx_missing} complete={rmx_ok} {out[:400]}"})

        # The matrix cannot supply retry/skip facts that the native runner did
        # not report: a native retry must contradict a matrix claim of zero.
        native_path = rmx / "evidence/rc-native.json"
        native_doc = json.loads(native_path.read_text(encoding="utf-8"))
        native_doc["retries"] = 1
        write(native_path, json.dumps(native_doc) + "\n")
        rc_receipt["journey_cases"][0]["native_report_sha256"] = hashlib.sha256(
            native_path.read_bytes()).hexdigest()
        write(rmx / "EXECUTION/RC.json", json.dumps(rc_receipt))
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rmx)])
        rmx_native_mismatch = code != 0 and "RC_NATIVE_RETRY_MISMATCH" in out
        results.append({"step": "release:rc-native-mismatch",
                        "status": "PASS" if rmx_native_mismatch else "FAIL",
                        "detail": out[:400]})
        native_doc["retries"] = 0
        write(native_path, json.dumps(native_doc) + "\n")
        rc_receipt["journey_cases"][0]["native_report_sha256"] = hashlib.sha256(
            native_path.read_bytes()).hexdigest()
        write(rmx / "EXECUTION/RC.json", json.dumps(rc_receipt))

        # The release identity bundle must carry every declared supply-chain digest.
        ep = json.loads((rmx / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["deployment_contract"]["artifact"] = {
            "required_digests": ["lockfile", "package", "schema", "migration_manifest",
                                 "sbom", "provenance"]}
        (rmx / "construction/effective-plan.json").write_text(
            json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rmx)])
        supply_missing = "supply_chain.lockfile" in out
        rmx_release["supply_chain"] = {key: hashlib.sha256(key.encode()).hexdigest()
                                       for key in ep["deployment_contract"]["artifact"]["required_digests"]}
        write(rmx / "EXECUTION/RELEASE.json", json.dumps(rmx_release))
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rmx)])
        supply_ok = "supply_chain" not in out
        results.append({"step": "release:supply-chain",
                        "status": "PASS" if supply_missing and supply_ok else "FAIL",
                        "detail": f"missing={supply_missing} complete={supply_ok} {out[:400]}"})

        # A compiled package's GO consumes real START close receipts.
        rsc = Path(td) / "release-start-close-receipt"
        shutil.copytree(rmx, rsc)
        ep = json.loads((rsc / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["compiler"] = {"generated_by": "build_plan.py"}
        (rsc / "construction/effective-plan.json").write_text(
            json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rsc)])
        close_missing = "START_CLOSE_RECEIPT_MISSING" in out
        receipt = {"schema_version": "1.0", "kind": "START_CLOSE_GATE",
                   "start_id": "START_00", "status": "CLOSED_DONE",
                   "gate_result": {"result": "PASS", "errors": []}}
        body = {key: value for key, value in receipt.items() if key != "receipt_digest"}
        receipt["receipt_digest"] = "sha256:" + hashlib.sha256(
            json.dumps(body, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")).encode("utf-8")).hexdigest()
        gate_rel = "EXECUTION/GATES/START-START_00.json"
        write(rsc / gate_rel, json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
        file_sha = hashlib.sha256((rsc / gate_rel).read_bytes()).hexdigest()
        write(rsc / "EXECUTION/STARTS.json", json.dumps({"starts": [{
            "start_id": "START_00", "start_status": "CLOSED_DONE",
            "close_gate": {"path": gate_rel, "digest": receipt["receipt_digest"],
                           "file_sha256": file_sha}}]}))
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rsc)])
        close_ok = "START_CLOSE_RECEIPT" not in out
        tampered = dict(receipt, gate_result={"result": "FAIL", "errors": ["forged"]})
        write(rsc / gate_rel, json.dumps(tampered, ensure_ascii=False, indent=2) + "\n")
        tamper_sha = hashlib.sha256((rsc / gate_rel).read_bytes()).hexdigest()
        starts_doc = json.loads((rsc / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
        starts_doc["starts"][0]["close_gate"]["file_sha256"] = tamper_sha
        write(rsc / "EXECUTION/STARTS.json",
              json.dumps(starts_doc, ensure_ascii=False, indent=2) + "\n")
        code, tamper_out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rsc)])
        forged_rejected = "START_CLOSE_RECEIPT_TAMPERED" in tamper_out
        results.append({"step": "release:start-close-receipt",
                        "status": "PASS" if close_missing and close_ok and forged_rejected else "FAIL",
                        "detail": f"missing={close_missing} bound={close_ok} "
                                  f"forged={forged_rejected} {tamper_out[:300]}"})

        # Host trust: an Ed25519 proof over the release identity when required.
        try:
            import base64 as _b64
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            rht = Path(td) / "release-host-trust"
            shutil.copytree(rmx, rht)
            env_name = "ONEPACK_TEST_RELEASE_PUBKEY_B64"
            key = Ed25519PrivateKey.generate()
            public = key.public_key().public_bytes_raw()
            fingerprint = hashlib.sha256(public).hexdigest()
            payload = {"release_id": "REL-MX", "go_no_go": "GO",
                       "artifact_digest": digest_b, "plan_digest": "",
                       "authorization_ref": "AUTH-MX", "rc_receipt": "EXECUTION/RC.json"}
            ep = json.loads((rht / "construction/effective-plan.json").read_text(encoding="utf-8"))
            payload["plan_digest"] = str(ep.get("plan_digest") or "")
            ep["deployment_contract"]["release"]["host_trust"] = {
                "required": True, "algorithm": "Ed25519",
                "public_key_env": env_name}
            (rht / "construction/effective-plan.json").write_text(
                json.dumps(ep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                   separators=(",", ":")).encode("utf-8")
            signature = key.sign(canonical)
            doc = json.loads((rht / "EXECUTION/RELEASE.json").read_text(encoding="utf-8"))
            doc["host_trust_proof"] = {
                "algorithm": "Ed25519", "key_id": fingerprint,
                "signature_b64": _b64.b64encode(signature).decode("ascii")}
            write(rht / "EXECUTION/RELEASE.json", json.dumps(doc))
            os.environ[env_name] = _b64.b64encode(public).decode("ascii")
            code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rht)])
            ht_ok = code == 0 and "RELEASE_HOST_TRUST" not in out
            doc["host_trust_proof"]["signature_b64"] = _b64.b64encode(b"x" * 64).decode("ascii")
            write(rht / "EXECUTION/RELEASE.json", json.dumps(doc))
            code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rht)])
            ht_bad = "RELEASE_HOST_TRUST_SIGNATURE_INVALID" in out
            os.environ.pop(env_name, None)
            doc["host_trust_proof"]["signature_b64"] = _b64.b64encode(signature).decode("ascii")
            write(rht / "EXECUTION/RELEASE.json", json.dumps(doc))
            code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rht)])
            ht_nokey = "RELEASE_HOST_TRUST_KEY_NOT_CONFIGURED" in out
            results.append({"step": "release:host-trust",
                            "status": "PASS" if ht_ok and ht_bad and ht_nokey else "FAIL",
                            "detail": f"ok={ht_ok} bad_sig={ht_bad} no_key={ht_nokey} {out[:400]}"})
        except ImportError as exc:  # noqa: BLE001
            results.append({"step": "release:host-trust", "status": "FAIL",
                            "detail": f"cryptography unavailable: {exc}"})
        # Team audit negatives: a missing role or an open P0 must fail.
        for label in ["audit-missing-role", "audit-p0"]:
            bad = Path(td) / label
            shutil.copytree(chain, bad)
            rp = bad / "EXECUTION/AUDIT_RECEIPTS/PRD_COVERAGE.json"
            if label == "audit-p0":
                rd = json.loads(rp.read_text(encoding="utf-8"))
                rd["findings"] = [{"severity": "P0", "code": "MISSING_MUST", "ref": "PC-1", "issue": "fixture", "fix": "fixture"}]
                rp.write_text(json.dumps(rd, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            else:
                rp.unlink()
            code, out = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(bad)])
            results.append({"step": f"negative:{label}", "status": "PASS" if code != 0 else "FAIL",
                            "detail": out.strip()[:300]})
        hostneg = Path(td) / "audit-no-host-ref"
        shutil.copytree(chain, hostneg)
        rp = hostneg / "EXECUTION/AUDIT_RECEIPTS/PRD_COVERAGE.json"
        rd = json.loads(rp.read_text(encoding="utf-8"))
        rd.pop("host_call_ref", None)
        rp.write_text(json.dumps(rd, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "team_audit.py"), "verify", "--root", str(hostneg)])
        results.append({"step": "negative:audit-no-host-ref",
                        "status": "PASS" if code != 0 and "host_call_ref" in out else "FAIL",
                        "detail": out.strip()[:300]})
        # No START before the independent team audit has passed.
        ng = Path(td) / "audit-start-negative"
        shutil.copytree(chain, ng)
        (ng / "EXECUTION/TEAM_AUDIT_GATE.json").unlink()
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(ng)])
        results.append({"step": "negative:start-without-audit",
                        "status": "PASS" if code != 0 and "TEAM_AUDIT_NOT_PASSED" in out else "FAIL",
                        "detail": out.strip()[:300]})
        # A frozen plan cannot be rewritten without a migration record.
        pm = Path(td) / "chain-build-migration"
        shutil.copytree(chain, pm)
        pdoc = json.loads((pm / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        pdoc["tasks"][0]["title"] = pdoc["tasks"][0].get("title", "T00") + " (edited)"
        (pm / "ONEPACK_PLAN.json").write_text(json.dumps(pdoc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(pm), "--write"])
        results.append({"step": "negative:build-plan-migration",
                        "status": "PASS" if code != 0 and "PLAN_MIGRATION_REQUIRED" in out else "FAIL",
                        "detail": out.strip()[:300]})
        secplan = Path(td) / "chain-secret-material"
        shutil.copytree(chain, secplan)
        pp = json.loads((secplan / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        pp["provider_contract"] = [{"provider_id": "email", "api_key": "sk-live-SECRET"}]
        (secplan / "ONEPACK_PLAN.json").write_text(json.dumps(pp, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(secplan), "--write"])
        results.append({"step": "secret-material:plan-negative",
                        "status": "PASS" if code != 0 and "SECRET_MATERIAL_IN_PLAN" in out else "FAIL",
                        "detail": out[:300]})
        # PRD Intake negatives: a generated package with an unread section or
        # an unassigned MUST must not pass the core gate.
        for label, mutate in [
            ("prd-unread", lambda d: d["sections"][0].__setitem__("status", "UNREAD")),
            ("prd-must-unassigned", lambda d: (d["statements"][0].pop("task_id", None),
                                               d["coverage"].__setitem__("must_assigned", 2))),
        ]:
            bad = Path(td) / label
            shutil.copytree(chain, bad)
            idx = json.loads((bad / "EXECUTION/PRD_INDEX.json").read_text(encoding="utf-8"))
            mutate(idx)
            (bad / "EXECUTION/PRD_INDEX.json").write_text(json.dumps(idx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(bad)])
            results.append({"step": f"negative:{label}", "status": "PASS" if code != 0 else "FAIL",
                            "detail": out.strip()[:300]})
        # Slicing/migration negatives: removing the slice rationale or changing
        # the frozen plan digest without a migration must fail the core gate.
        for label, mutate in [
            ("task-slice-basis", lambda eff: eff["tasks"][0].pop("slice_basis", None)),
            ("plan-migration-required", lambda eff: eff.__setitem__("plan_digest", "sha256:" + "f" * 64)),
        ]:
            bad = Path(td) / label
            shutil.copytree(chain, bad)
            eff_path = bad / "construction/effective-plan.json"
            eff = json.loads(eff_path.read_text(encoding="utf-8"))
            mutate(eff)
            eff_path.write_text(json.dumps(eff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(bad)])
            results.append({"step": f"negative:{label}", "status": "PASS" if code != 0 else "FAIL",
                            "detail": out.strip()[:300]})
        code = refresh_team_audit(chain)
        results.append({"step": "team-audit", "status": "PASS" if code == 0 else "FAIL",
                        "detail": "independent fixture receipts" if code == 0 else "team_audit verify failed"})
        resume_pkg = Path(td) / "chain-audit-resume"
        shutil.copytree(chain, resume_pkg)
        resume_code = refresh_team_audit(resume_pkg)
        try:
            resume_doc = json.loads(run([str(CHECKS / "team_audit.py"), "verify",
                                         "--root", str(resume_pkg), "--resume"])[1])
        except Exception:
            resume_doc = {}
        receipt = resume_pkg / "EXECUTION/AUDIT_RECEIPTS/PRD_COVERAGE.json"
        saved = receipt.read_text(encoding="utf-8") if receipt.is_file() else ""
        receipt.unlink(missing_ok=True)
        after_delete = run([str(CHECKS / "team_audit.py"), "verify",
                            "--root", str(resume_pkg), "--resume"])[0]
        if saved:
            receipt.write_text(saved, encoding="utf-8")
        resume_ok = (resume_code == 0 and resume_doc.get("resumed") is True
                     and after_delete != 0)
        results.append({"step": "team-audit:resume-cache",
                        "status": "PASS" if resume_ok else "FAIL",
                        "detail": f"refresh={resume_code} resumed={resume_doc.get('resumed')} "
                                  f"after_delete={after_delete}"})
        code, out = run([str(CHECKS / "verify_work.py"), "--root", str(chain)])
        gaps_ok = code != 0 and "GAPS_FOUND" in out
        results.append({"step": "verify-work-gaps", "status": "PASS" if gaps_ok else "FAIL", "detail": out.strip()[:300]})
        vw = Path(td) / "chain-converged"
        shutil.copytree(chain, vw)
        cov = json.loads((vw / "EXECUTION/COVERAGE.json").read_text(encoding="utf-8"))
        for row in cov.get("requirements") or []:
            if row.get("start_id") == "START_00":
                row["coverage"] = "COVERED"
                row["evidence_id"] = "EV-" + str(row.get("source_id"))
        (vw / "EXECUTION/COVERAGE.json").write_text(json.dumps(cov, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        acc = json.loads((vw / "EXECUTION/ACCEPTANCE.json").read_text(encoding="utf-8"))
        for gate in acc.get("gates") or []:
            if gate.get("gate_id") in {"A-T00-1", "A-T01-1", "A-START-00-INT"}:
                gate["status"] = "PASS"
        (vw / "EXECUTION/ACCEPTANCE.json").write_text(json.dumps(acc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tasks_doc = json.loads((vw / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for task in tasks_doc.get("tasks") or []:
            if task.get("start_id") == "START_00":
                task["status"] = "DONE"
        (vw / "EXECUTION/TASKS.json").write_text(json.dumps(tasks_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        starts_doc = json.loads((vw / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
        for start in starts_doc.get("starts") or []:
            if start.get("start_id") == "START_00":
                start["start_status"] = "CLOSED_DONE"
        (vw / "EXECUTION/STARTS.json").write_text(json.dumps(starts_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (vw / "EXECUTION/EVIDENCE_INDEX.json").write_text(json.dumps({"records": [
            {"evidence_id": "EV-REQ-1", "task_id": "T00", "case_id": "A-T00-1", "result": "PASS"},
            {"evidence_id": "EV-REQ-2", "task_id": "T01", "case_id": "A-T01-1", "result": "PASS"},
            {"evidence_id": "EV-A-START-00-INT", "task_id": "T00", "case_id": "A-START-00-INT",
             "result": "PASS", "artifacts": ["junit", "trace"]},
        ]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "verify_work.py"), "--root", str(vw), "--write"])
        conv_ok = code == 0 and "CONVERGED" in out and (vw / "EXECUTION/CONVERGENCE.json").is_file()
        results.append({"step": "verify-work-converged", "status": "PASS" if conv_ok else "FAIL", "detail": out.strip()[:300]})
        eff = json.loads((chain / "construction/effective-plan.json").read_text(encoding="utf-8"))
        task_md = (chain / "construction/tasks/T00.md").read_text(encoding="utf-8")
        techs = [q.get("technique") for q in (eff["tasks"][0].get("quality_selection") or [])]
        parity = bool(techs) and all(t in task_md for t in techs)
        results.append({"step": "task-context-parity", "status": "PASS" if parity else "FAIL",
                        "detail": f"techniques={techs}"[:300]})
        neg = Path(td) / "chain-neg"
        shutil.copytree(chain, neg)
        plan = neg / "construction/effective-plan.json"
        doc = json.loads(plan.read_text(encoding="utf-8"))
        doc["tasks"][0]["start_id"] = "MISSING_START"
        plan.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(neg)])
        results.append({"step": "chain-negative", "status": "PASS" if code != 0 else "FAIL", "detail": out.strip()[:300]})
        srcneg = Path(td) / "chain-src-neg"
        shutil.copytree(chain, srcneg)
        with (srcneg / "construction/tasks/T00.md").open("a", encoding="utf-8") as fh:
            fh.write("\n<!-- silent edit -->\n")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(srcneg)])
        results.append({"step": "source-sha-negative",
                        "status": "PASS" if code != 0 and "STALE_CAPSULE_SHA" in out else "FAIL",
                        "detail": out.strip()[:300]})
        manneg = Path(td) / "chain-manifest-neg"
        shutil.copytree(chain, manneg)
        # START_HERE is a regenerated view (not manifest-listed); tamper an
        # immutable package file to exercise the manifest mismatch finding.
        with (manneg / "PACKAGE_MANIFEST.md").open("a", encoding="utf-8") as fh:
            fh.write("\n<!-- tampered -->\n")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(manneg)])
        results.append({"step": "manifest-negative",
                        "status": "PASS" if code != 0 and has_finding(out, "MANIFEST_MISMATCH", "P1") else "FAIL",
                        "detail": out.strip()[:300]})
        syspkg = Path(td) / "chain-system-gates"
        shutil.copytree(chain, syspkg)
        splan = json.loads((syspkg / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        splan["system_gates"] = [{"gate_id": "G-STAGING", "title": "Staging E2E", "layer": "STAGING_FULL",
                                  "oracle": "staging journeys pass", "required_stage_tests": ["tests/e2e/staging.spec.ts"],
                                  "required_evidence": ["junit", "trace"], "command": "pnpm test:e2e",
                                  "first_run_due": "STAGING"}]
        _old = json.loads((syspkg / "construction/effective-plan.json").read_text(encoding="utf-8"))["plan_digest"]
        splan["plan_migration"] = {"from_plan_digest": _old, "added": ["SYS-G-STAGING"], "modified": [],
                                   "removed": [], "preserved_task_ids": ["T00", "T01", "T02"],
                                   "affected_evidence": [], "approval_ref": "EXECUTION/PLAN_MIGRATION_APPROVAL.json",
                                   "rollback": "discard fixture"}
        (syspkg / "ONEPACK_PLAN.json").write_text(json.dumps(splan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write(syspkg / "EXECUTION/PLAN_MIGRATION_APPROVAL.json", json.dumps({
            "status": "APPROVED", "from_plan_digest": _old, "approved_by": "fixture-approver"
        }, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "build_onepack.py"), "--root", str(syspkg), "--write"])
        refresh_team_audit(syspkg)
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(syspkg)])
        results.append({"step": "system-gates",
                        "status": "PASS" if code == 0 else "FAIL",
                        "detail": out.strip()[:300]})
        sysq = Path(td) / "chain-system-gate-quality"
        shutil.copytree(syspkg, sysq)
        seq = json.loads((sysq / "construction/effective-plan.json").read_text(encoding="utf-8"))
        for task in seq.get("tasks") or []:
            if task.get("verification_scope") == "SYSTEM":
                task["quality_selection"] = []
                task["environment_permission"] = None
        (sysq / "construction/effective-plan.json").write_text(
            json.dumps(seq, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(sysq)])
        gate_codes = {f.get("code") for f in (json.loads(out).get("findings") or [])} if out.strip().startswith("{") else set()
        results.append({"step": "system-gate:quality-host-declared",
                        "status": "PASS" if {"SYSTEM_GATE_QUALITY_UNDECLARED", "SYSTEM_GATE_ENVIRONMENT_UNDECLARED"} <= gate_codes else "FAIL",
                        "detail": json.dumps(sorted(gate_codes))[:400]})
        code, out = run([str(CHECKS / "onepack.py"), "start", "START_00", "--root", str(chain), "--force", "--write"])
        results.append({"step": "force-write-negative",
                        "status": "PASS" if code != 0 and "FORCE_PREVIEW_READ_ONLY" in out else "FAIL",
                        "detail": out.strip()[:300]})
        authneg = Path(td) / "chain-auth-neg"
        shutil.copytree(chain, authneg)
        code, out = run([str(CHECKS / "onepack.py"), "dispatch", "START_00", "--root", str(authneg)])
        results.append({"step": "authorization-negative",
                        "status": "PASS" if code != 0 and "AUTHORIZATION_INVALID" in out else "FAIL",
                        "detail": out.strip()[:300]})
        led = Path(td) / "shape-ledger"
        shutil.copytree(chain / "EXECUTION", led / "EXECUTION")
        code, out = run([str(CHECKS / "onepack.py"), "status", "--root", str(led)])
        results.append({"step": "shape-detect-execution-ledger",
                        "status": "PASS" if code == 0 and "EXECUTION_LEDGER" in out else "FAIL",
                        "detail": out.strip()[:300]})
        stt = Path(td) / "shape-state-tasks"
        write(stt / "state/STATE.json", json.dumps({"prepared_starts": ["START_00"], "current_start": "START_00", "current_task": "T00"}))
        write(stt / "state/tasks/T00.json", json.dumps({"task_id": "T00", "start_id": "START_00", "status": "PLANNED"}))
        write(stt / "docs/macro_starts/START_00.md", "# START_00\n")
        code, out = run([str(CHECKS / "onepack.py"), "status", "--root", str(stt)])
        results.append({"step": "shape-detect-state-tasks",
                        "status": "PASS" if code == 0 and "STATE_TASKS" in out else "FAIL",
                        "detail": out.strip()[:300]})
        # Historical packages are verify/status-only in the shipped runner.
        legacy_ro = Path(td) / "legacy-read-only"
        legacy_ro.mkdir()
        make_chain_package(legacy_ro)
        run([str(CHECKS / "build_onepack.py"), "--root", str(legacy_ro), "--write"])
        raw_status = subprocess.run([sys.executable, "-I", str(CHECKS / "onepack.py"),
                                     "status", "--root", str(legacy_ro)],
                                    text=True, capture_output=True)
        raw_start = subprocess.run([sys.executable, "-I", str(CHECKS / "onepack.py"),
                                    "start", "START_00", "--root", str(legacy_ro)],
                                   text=True, capture_output=True)
        raw_begin = subprocess.run([sys.executable, "-I", str(CHECKS / "onepack.py"),
                                    "run", "task-begin", "--task", "T00",
                                    "--root", str(legacy_ro), "--write"],
                                   text=True, capture_output=True)
        read_only_ok = (raw_status.returncode == 0
                        and raw_start.returncode != 0
                        and raw_begin.returncode != 0
                        and "LEGACY_PACKAGE_READ_ONLY" in raw_begin.stdout)
        results.append({"step": "legacy-execution:read-only",
                        "status": "PASS" if read_only_ok else "FAIL",
                        "detail": f"status={raw_status.returncode} start={raw_start.returncode} "
                                  f"begin={raw_begin.returncode}"})

        # Clean-cut: the migration writer is gone. Historical ledgers remain
        # readable through onepack verify/status, but there is no tool that
        # writes a migration draft into a package.
        removed = not any((CHECKS / name).exists()
                          for name in ("legacy_migration.py", "audit_package.py",
                                       "build_tech_design_index.py", "source_registry.py"))
        results.append({"step": "legacy-tools:removed",
                        "status": "PASS" if removed else "FAIL",
                        "detail": "legacy_migration/audit_package/build_tech_design_index/source_registry absent"
                                  if removed else "legacy execution/tool module still shipped"})
        zero = Path(td) / "chain-zero-acceptance"
        shutil.copytree(chain, zero)
        zplan = json.loads((zero / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        zplan["acceptance"] = []
        (zero / "ONEPACK_PLAN.json").write_text(json.dumps(zplan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(zero), "--write"])
        results.append({"step": "zero-acceptance-negative",
                        "status": "PASS" if code != 0 and "acceptance[] is required" in out else "FAIL",
                        "detail": out.strip()[:300]})
        cyc = Path(td) / "chain-task-cycle"
        shutil.copytree(chain, cyc)
        cplan = json.loads((cyc / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        cplan["tasks"][0]["depends_on"] = ["T01"]
        cplan["tasks"][1]["depends_on"] = ["T00"]
        (cyc / "ONEPACK_PLAN.json").write_text(json.dumps(cplan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "build_onepack.py"), "--root", str(cyc), "--write"])
        results.append({"step": "task-cycle-negative",
                        "status": "PASS" if code != 0 and "Task dependency cycle" in out else "FAIL",
                        "detail": out.strip()[:300]})
        pol = Path(td) / "chain-policy-neg"
        shutil.copytree(chain, pol)
        pplan = json.loads((pol / "ONEPACK_PLAN.json").read_text(encoding="utf-8"))
        pplan["tasks"][0]["write_paths"].append("EXECUTION/")
        pplan["tasks"][0]["read_write_scope"].append("EXECUTION/")
        _old = json.loads((pol / "construction/effective-plan.json").read_text(encoding="utf-8"))["plan_digest"]
        pplan["plan_migration"] = {"from_plan_digest": _old, "added": [], "modified": ["T00"],
                                   "removed": [], "preserved_task_ids": ["T01", "T02"],
                                   "affected_evidence": ["T00"], "approval_ref": "EXECUTION/PLAN_MIGRATION_APPROVAL.json",
                                   "rollback": "discard fixture"}
        (pol / "ONEPACK_PLAN.json").write_text(json.dumps(pplan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write(pol / "EXECUTION/PLAN_MIGRATION_APPROVAL.json", json.dumps({
            "status": "APPROVED", "from_plan_digest": _old, "approved_by": "fixture-approver"
        }, ensure_ascii=False, indent=2) + chr(10))
        run([str(CHECKS / "build_onepack.py"), "--root", str(pol), "--write"])
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(pol)])
        results.append({"step": "policy-negative",
                        "status": "PASS" if code != 0 and has_finding(out, "TASK_WRITE_PROTECTED", "P1") else "FAIL",
                        "detail": out.strip()[:300]})
        go = Path(td) / "chain-false-go"
        shutil.copytree(chain, go)
        gstate = json.loads((go / "state/STATE.json").read_text(encoding="utf-8"))
        gstate["release_status"] = "GO"
        gstate["product_status"] = "COMPLETE"
        (go / "state/STATE.json").write_text(json.dumps(gstate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(go)])
        results.append({"step": "false-completion-negative",
                        "status": "PASS" if code != 0 and has_finding(out, "FALSE_PRODUCTION_GO", "P0") and has_finding(out, "FALSE_PRODUCT_COMPLETE", "P0") else "FAIL",
                        "detail": out.strip()[:300]})
        gate_neg = Path(td) / "chain-gate-neg"
        shutil.copytree(chain, gate_neg)
        _pd = json.loads((gate_neg / "construction/effective-plan.json").read_text(encoding="utf-8")).get("plan_digest")
        write(gate_neg / "EXECUTION/AUTHORIZATION.json", json.dumps({"status": "GRANTED", "scope": {"starts": ["START_01"]},
            "authorization_id": "AUTH-FIXTURE", "granted_by": "fixture-user", "budget": {"limit": 0},
            "terminal": "PACKAGE_DELIVERED", "package_digest": _pd, "plan_digest": _pd}))
        code, out = run([str(CHECKS / "onepack.py"), "dispatch", "START_01", "--root", str(gate_neg)])
        results.append({"step": "start-gate-negative",
                        "status": "PASS" if code != 0 and "START_NOT_CURRENT" in out else "FAIL",
                        "detail": out.strip()[:300]})
        import onepack as _gate_op

        def mark_start_closed(root: Path, sid: str) -> None:
            """Write a complete close-gate receipt for a fixture CLOSED_DONE START."""
            effective = json.loads((root / "construction/effective-plan.json").read_text(encoding="utf-8"))
            start = next(s for s in effective["starts"] if str(s.get("start_id")) == sid)
            members = [str(x) for x in (start.get("task_ids") or [])]
            task_receipts = {}
            for tid in members:
                rel = f"EXECUTION/GATES/TASK-{tid}.json"
                tr = {"schema_version": "1.0", "kind": "TASK_CLOSE_GATE", "task_id": tid}
                tr["receipt_digest"] = _gate_op.canonical_digest(tr)
                write(root / rel, json.dumps(tr, ensure_ascii=False, indent=2) + chr(10))
                task_receipts[tid] = {
                    "path": rel, "digest": tr["receipt_digest"],
                    "file_sha256": "sha256:" + hashlib.sha256(
                        (root / rel).read_bytes()).hexdigest()}
            ev_path = root / "EXECUTION/EVIDENCE_INDEX.json"
            ev_doc = (json.loads(ev_path.read_text(encoding="utf-8"))
                      if ev_path.is_file() else {"records": []})
            ev = {"evidence_id": f"EV-FIXTURE-{sid}", "task_id": members[0],
                  "case_id": f"A-{sid}-INT", "result": "PASS"}
            ev_doc.setdefault("records", []).append(ev)
            write(ev_path, json.dumps(ev_doc, ensure_ascii=False, indent=2) + chr(10))
            op = _gate_op.OnePack(root)
            runtime = _gate_op.canonical_digest(op.runtime_actual())
            gate_rel = f"EXECUTION/GATES/START-{sid}.json"
            receipt = {
                "schema_version": "1.0", "kind": "START_CLOSE_GATE",
                "start_id": sid, "run_id": f"FIXTURE-{sid}",
                "status": "CLOSED_DONE", "candidate_digest": "sha256:fixture",
                "commit_sha": "0" * 40, "commit_tree": "0" * 40,
                "gate_result": {"result": "PASS"},
                "plan_digest": effective.get("plan_digest"),
                "plan_task_ids": members,
                "task_receipt_digests": task_receipts,
                "integration_evidence": {"evidence_id": ev["evidence_id"],
                                         "digest": _gate_op.canonical_digest(ev)},
                "close_digests": {
                    "ONEPACK_PLAN.json": _gate_op.file_digest(root / "ONEPACK_PLAN.json"),
                    "EXECUTION/RUNTIME_CONTRACT.json": _gate_op.file_digest(
                        root / "EXECUTION/RUNTIME_CONTRACT.json"),
                    "effective_plan_content_digest": str(effective.get("content_digest") or ""),
                    "effective_plan_digest": str(effective.get("plan_digest") or ""),
                    "runtime_actual": runtime,
                    "admission_path": "", "admission_digest": "",
                },
                "baseline_claims": {},
            }
            receipt["receipt_digest"] = _gate_op.canonical_digest(receipt)
            write(root / gate_rel, json.dumps(receipt, ensure_ascii=False, indent=2) + chr(10))
            starts = json.loads((root / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
            for row in starts.get("starts") or []:
                if row.get("start_id") == sid:
                    row["start_status"] = "CLOSED_DONE"
                    row["status"] = "CLOSED_DONE"
                    row["close_gate"] = {
                        "path": gate_rel, "digest": receipt["receipt_digest"],
                        "file_sha256": "sha256:" + hashlib.sha256(
                            (root / gate_rel).read_bytes()).hexdigest()}
            (root / "EXECUTION/STARTS.json").write_text(
                json.dumps(starts, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")

        gate_pos = Path(td) / "chain-gate-pos"
        shutil.copytree(chain, gate_pos)
        _pd = json.loads((gate_pos / "construction/effective-plan.json").read_text(encoding="utf-8")).get("plan_digest")
        write(gate_pos / "EXECUTION/AUTHORIZATION.json", json.dumps({"status": "GRANTED", "scope": {"starts": ["START_01"]},
            "authorization_id": "AUTH-FIXTURE", "granted_by": "fixture-user", "budget": {"limit": 0},
            "terminal": "PACKAGE_DELIVERED", "package_digest": _pd, "plan_digest": _pd}))
        mark_start_closed(gate_pos, "START_00")
        gstate = json.loads((gate_pos / "state/STATE.json").read_text(encoding="utf-8"))
        gstate["current_start"] = "START_01"
        gstate["current_task"] = "T02"
        (gate_pos / "state/STATE.json").write_text(json.dumps(gstate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        ghandoff = json.loads((gate_pos / "HANDOFF.json").read_text(encoding="utf-8"))
        ghandoff["current"] = {"start_id": "START_01", "task_id": "T02", "task_state": None}
        (gate_pos / "HANDOFF.json").write_text(json.dumps(ghandoff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (gate_pos / "EXECUTION/HANDOFF.json").write_text(json.dumps(ghandoff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        grun = json.loads((gate_pos / "EXECUTION/RUN_STATE.json").read_text(encoding="utf-8"))
        grun["current_start"] = "START_01"; grun["current_task"] = "T02"
        grun["authorization_status"] = "GRANTED"
        (gate_pos / "EXECUTION/RUN_STATE.json").write_text(json.dumps(grun, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        run([str(CHECKS / "build_manifest.py"), "--root", str(gate_pos)])
        write_cognition_receipt(gate_pos, "START_01")
        code, out = run([str(CHECKS / "onepack.py"), "dispatch", "START_01", "--root", str(gate_pos)])
        results.append({"step": "start-gate-positive",
                        "status": "PASS" if code == 0 else "FAIL",
                        "detail": out.strip()[:300]})
        stale = Path(td) / "chain-state-stale"
        shutil.copytree(chain, stale)
        mark_start_closed(stale, "START_00")
        stasks = json.loads((stale / "EXECUTION/TASKS.json").read_text(encoding="utf-8"))
        for task in stasks.get("tasks") or []:
            if task.get("start_id") == "START_00":
                task["status"] = "DONE"
        (stale / "EXECUTION/TASKS.json").write_text(json.dumps(stasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(stale)])
        results.append({"step": "state-stale-negative",
                        "status": "PASS" if code != 0 and has_finding(out, "STATE_POINTER_STALE", "P1") else "FAIL",
                        "detail": out.strip()[:300]})
        state = json.loads((stale / "state/STATE.json").read_text(encoding="utf-8"))
        state["current_start"] = "START_01"
        state["current_task"] = "T02"
        (stale / "state/STATE.json").write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        handoff = json.loads((stale / "HANDOFF.json").read_text(encoding="utf-8"))
        handoff["current"] = {"start_id": "START_01", "task_id": "T02", "task_state": None}
        (stale / "HANDOFF.json").write_text(json.dumps(handoff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        ex_handoff = json.loads((stale / "EXECUTION/HANDOFF.json").read_text(encoding="utf-8"))
        ex_handoff["current"] = {"start_id": "START_01", "task_id": "T02", "task_state": None}
        (stale / "EXECUTION/HANDOFF.json").write_text(json.dumps(ex_handoff, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        run_state = json.loads((stale / "EXECUTION/RUN_STATE.json").read_text(encoding="utf-8"))
        run_state["current_start"] = "START_01"
        run_state["current_task"] = "T02"
        run_state["product_status"] = state.get("product_status") or "NOT_IMPLEMENTED"
        run_state["authorization_status"] = "GRANTED"
        (stale / "EXECUTION/RUN_STATE.json").write_text(json.dumps(run_state, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        write(stale / "HANDOFF.md", "# Handoff\n\n- current START: START_01\n")
        run([str(CHECKS / "build_manifest.py"), "--root", str(stale)])
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(stale)])
        results.append({"step": "state-advance-positive",
                        "status": "PASS" if code == 0 else "FAIL",
                        "detail": out.strip()[:300]})
        rsneg = Path(td) / "chain-rs-neg"
        shutil.copytree(chain, rsneg)
        rsdoc = json.loads((rsneg / "construction/effective-plan.json").read_text(encoding="utf-8"))
        if rsdoc.get("starts"):
            rsdoc["starts"][-1]["regression_scope"] = ["MISSING_START"]
        (rsneg / "construction/effective-plan.json").write_text(json.dumps(rsdoc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(rsneg)])
        results.append({"step": "regression-scope-negative",
                        "status": "PASS" if code != 0 and has_finding(out, "START_REGRESSION_UNKNOWN", "P1") else "FAIL",
                        "detail": out.strip()[:300]})

        # CHANGE mode: no active change must fail; a valid change must admit.
        cm = Path(td) / "change-mode"
        cm.mkdir()
        make_chain_package(cm)
        plan_path = cm / "ONEPACK_PLAN.json"
        doc = json.loads(plan_path.read_text(encoding="utf-8"))
        doc["delta"]["mode"] = "CHANGE"
        doc["delta"]["baseline"] = "existing system"
        plan_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        run([str(CHECKS / "build_onepack.py"), "--root", str(cm), "--write"])
        refresh_team_audit(cm)
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(cm)])
        gate = code != 0 and has_finding(out, "CHANGE_MODE_NO_CHANGE", "P1")
        results.append({"step": "change-mode-gate", "status": "PASS" if gate else "FAIL", "detail": out.strip()[:300]})
        write(cm / "CHANGES/add-booking/proposal.md",
              "# Add booking\n\n## Why\n\nslots\n\n## What Changes\n\n- booking\n\n## Impact\n\n- booking\n")
        write(cm / "CHANGES/add-booking/tasks.md", "# Tasks\n\n## 1. Booking\n\n- [ ] 1.1 Implement\n")
        write(cm / "CHANGES/add-booking/specs/booking/spec.md",
              "## ADDED Requirements\n\n### Requirement: Reserve\n\nThe system SHALL reserve.\n\n"
              "#### Scenario: Reserve\n\n- **WHEN** free\n- **THEN** reserved\n")
        write(cm / "CHANGES/specs/booking/spec.md",
              "# booking Specification\n\n## Purpose\n\nTBD.\n\n## Requirements\n")
        run([str(CHECKS / "build_onepack.py"), "--root", str(cm), "--write"])
        refresh_team_audit(cm)
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(cm)])
        admitted = code == 0 and not has_finding(out, "CHANGE_MODE_NO_CHANGE", "P1")
        results.append({"step": "change-mode-admit", "status": "PASS" if admitted else "FAIL", "detail": out.strip()[:300]})

    # TDD execution evidence: RED must fail, GREEN must pass, same candidate.
    with tempfile.TemporaryDirectory() as td:
        tdd_root = Path(td) / "tdd"
        tdd_root.mkdir()
        rec = {
            "evidence_id": "EV-TDD-T1", "kind": "TDD", "task_id": "T1", "case_id": "A-T1-1",
            "result": "PASS", "source_tree": "tree2", "run_id": "r1", "command": "true",
            "exit_code": 0, "expected": "red fails", "observed": "green then refactor passes",
            "artifacts": ["junit"],
            "candidate_tree": "tree2",
            "red": {"run_id": "r-red", "exit_code": 1, "assertion": "expected failure",
                    "candidate_tree": "tree1", "command": "pnpm test --filter T1", "test_data": "fixture-red",
                    "failure_type": "ASSERTION", "failure_message": "expected 409, got 200"},
            "green": {"run_id": "r-green", "exit_code": 0, "assertion": "passes",
                      "candidate_tree": "tree1", "command": "pnpm test --filter T1", "test_data": "fixture-green"},
            "refactor": {"run_id": "r-refactor", "exit_code": 0, "assertion": "tests still pass",
                         "candidate_tree": "tree2", "command": "pnpm test --filter T1", "test_data": "fixture-refactor"},
        }
        write(tdd_root / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [rec]}))
        code, out = run([str(CHECKS / "evidence_check.py"), "verify", "--root", str(tdd_root)])
        results.append({"step": "tdd-evidence", "status": "PASS" if code == 0 else "FAIL", "detail": out.strip()[:300]})
        rec["red"]["exit_code"] = 0
        write(tdd_root / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [rec]}))
        code, out = run([str(CHECKS / "evidence_check.py"), "verify", "--root", str(tdd_root)])
        results.append({"step": "tdd-negative", "status": "PASS" if code != 0 else "FAIL", "detail": out.strip()[:300]})
        rec["red"]["exit_code"] = 1
        rec["red"]["failure_type"] = "ENVIRONMENT"
        write(tdd_root / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [rec]}))
        code, out = run([str(CHECKS / "evidence_check.py"), "verify", "--root", str(tdd_root)])
        results.append({"step": "tdd-red-environment", "status": "PASS" if code != 0 else "FAIL", "detail": out.strip()[:300]})
        rec["red"]["failure_type"] = "ASSERTION"
        rec["refactor"]["exit_code"] = 1
        write(tdd_root / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [rec]}))
        code, out = run([str(CHECKS / "evidence_check.py"), "verify", "--root", str(tdd_root)])
        results.append({"step": "tdd-refactor-negative", "status": "PASS" if code != 0 else "FAIL", "detail": out.strip()[:300]})
        rec["refactor"]["exit_code"] = 0
        rec.pop("refactor")
        write(tdd_root / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [rec]}))
        code, out = run([str(CHECKS / "evidence_check.py"), "verify", "--root", str(tdd_root)])
        results.append({"step": "tdd-no-refactor-reason", "status": "PASS" if code != 0 else "FAIL", "detail": out.strip()[:300]})

    # Two-stage independent review receipts (optional execution layer).
    with tempfile.TemporaryDirectory() as td:
        rev = Path(td) / "review"
        write(rev / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T00", "candidate_tree": "tree1"}]}))
        reviews = {"tasks": [{"task_id": "T00", "candidate_tree": "tree1", "reviews": [
            {"review_id": "R-A", "context_id": "ctx-a", "run_id": "run-a",
             "stage": "SPEC_COMPLIANCE", "verdict": "PASS", "findings": [], "candidate_tree": "tree1"},
            {"review_id": "R-B", "context_id": "ctx-b", "run_id": "run-b",
             "stage": "CODE_QUALITY", "verdict": "PASS", "findings": [], "candidate_tree": "tree1"},
        ]}]}
        write(rev / "EXECUTION/REVIEW_RECEIPTS.json", json.dumps(reviews))
        code, out = run([str(CHECKS / "review_check.py"), "verify", "--root", str(rev), "--strict"])
        results.append({"step": "review-receipts", "status": "PASS" if code == 0 else "FAIL", "detail": out.strip()[:300]})
        reviews["tasks"][0]["reviews"][1]["context_id"] = "ctx-a"
        write(rev / "EXECUTION/REVIEW_RECEIPTS.json", json.dumps(reviews))
        code, out = run([str(CHECKS / "review_check.py"), "verify", "--root", str(rev), "--strict"])
        results.append({"step": "review-receipts-negative", "status": "PASS" if code != 0 else "FAIL", "detail": out.strip()[:300]})

    # OpenSpec-style change lifecycle: validate, archive/merge, and a negative.
    with tempfile.TemporaryDirectory() as td:
        ch = Path(td) / "changes"
        write(ch / "CHANGES/add-booking/proposal.md",
              "# Add booking\n\n## Why\n\nUsers need slots.\n\n## What Changes\n\n- Add booking.\n\n## Impact\n\n- booking\n")
        write(ch / "CHANGES/add-booking/tasks.md", "# Tasks\n\n## 1. Booking\n\n- [x] 1.1 Implement booking\n")
        write(ch / "CHANGES/add-booking/specs/booking/spec.md",
              "## ADDED Requirements\n\n### Requirement: Reserve a slot\n\nThe system SHALL reserve one slot.\n\n"
              "#### Scenario: Reserve\n\n- **WHEN** free\n- **THEN** reserved\n")
        write(ch / "CHANGES/add-booking/verification.md",
              "# Verification\n\n## Requirements\n\n"
              "| Requirement | Type | Implementation | Test | Evidence | Status |\n"
              "|---|---|---|---|---|---|\n"
              "| Reserve a slot | ADDED | src/booking.ts:10 | tests/booking.spec.ts:20 | EV-1 | VERIFIED |\n")
        write(ch / "src/booking.ts", "export function reserve(): void {}\n")
        write(ch / "tests/booking.spec.ts", "test('reserve', () => {});\n")
        write(ch / "EXECUTION/TASKS.json", json.dumps({"tasks": [
            {"task_id": "T00", "status": "DONE"}]}))
        write(ch / "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [
            {"evidence_id": "EV-1", "task_id": "T00", "result": "PASS"}]}))
        write(ch / "CHANGES/specs/booking/spec.md",
              "# booking Specification\n\n## Purpose\n\nTBD.\n\n## Requirements\n\n"
              "### Requirement: List slots\n\nThe system SHALL list slots.\n\n"
              "#### Scenario: List\n\n- **WHEN** open\n- **THEN** listed\n")
        code, out = run([str(CHECKS / "changes_check.py"), "validate", "--root", str(ch)])
        results.append({"step": "changes-validate", "status": "PASS" if code == 0 else "FAIL", "detail": out.strip()[:300]})
        code, out = run([str(CHECKS / "changes_check.py"), "verify", "--root", str(ch), "--change", "add-booking"])
        results.append({"step": "changes-verify", "status": "PASS" if code == 0 else "FAIL", "detail": out.strip()[:300]})
        vneg = Path(td) / "changes-verify-neg"
        shutil.copytree(ch, vneg)
        vp = vneg / "CHANGES/add-booking/verification.md"
        vp.write_text("\n".join(line for line in vp.read_text(encoding="utf-8").splitlines()
                                if not line.startswith("| Reserve a slot")) + "\n", encoding="utf-8")
        code, out = run([str(CHECKS / "changes_check.py"), "verify", "--root", str(vneg), "--change", "add-booking"])
        results.append({"step": "changes-verify-negative", "status": "PASS" if code != 0 else "FAIL", "detail": out.strip()[:300]})
        code, out = run([str(CHECKS / "changes_check.py"), "archive", "--root", str(ch), "--change", "add-booking"])
        base = ch / "CHANGES/specs/booking/spec.md"
        archived = list((ch / "CHANGES/archive").glob("*-add-booking")) if (ch / "CHANGES/archive").is_dir() else []
        ok = code == 0 and "Reserve a slot" in base.read_text(encoding="utf-8") and bool(archived)
        results.append({"step": "changes-archive", "status": "PASS" if ok else "FAIL", "detail": out.strip()[:300]})
        bad = Path(td) / "changes-neg"
        write(bad / "CHANGES/bad-change/proposal.md",
              "# Bad\n\n## Why\n\nx\n\n## What Changes\n\nx\n\n## Impact\n\nx\n")
        write(bad / "CHANGES/bad-change/tasks.md", "# Tasks\n\n## 1. X\n\n- [ ] 1.1 do\n")
        write(bad / "CHANGES/bad-change/specs/booking/spec.md",
              "## ADDED Requirements\n\n### Requirement: No scenario\n\nThe system SHALL do it.\n")
        code, out = run([str(CHECKS / "changes_check.py"), "validate", "--root", str(bad)])
        results.append({"step": "changes-negative", "status": "PASS" if code != 0 else "FAIL", "detail": out.strip()[:300]})

    # Authorization must be a schema-valid grant bound to this plan/START.
    with tempfile.TemporaryDirectory() as td:
        an = Path(td) / "chain-auth-invalid"
        src = chain if chain.exists() else (Path(td) / "chain")
        if not src.exists():
            src.mkdir()
            make_chain_package(src)
            run([str(CHECKS / "build_onepack.py"), "--root", str(src), "--write"])
            refresh_team_audit(src)
        shutil.copytree(src, an)
        auth = json.loads((an / "EXECUTION/AUTHORIZATION.json").read_text(encoding="utf-8"))
        auth["status"] = "GRANTED"; auth["scope"] = {"starts": ["START_00"]}
        auth.pop("authorization_id", None)
        (an / "EXECUTION/AUTHORIZATION.json").write_text(
            json.dumps(auth, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "dispatch", "START_00", "--root", str(an)])
        results.append({"step": "dispatch:authorization-invalid",
                        "status": "PASS" if code != 0 and "AUTHORIZATION_INVALID" in out else "FAIL",
                        "detail": out[:300]})

    # A carried domain pack with a failing domain gate must block onepack.
    with tempfile.TemporaryDirectory() as td:
        dg = Path(td) / "domain-gate"
        dg.mkdir()
        make_package(dg)
        shutil.copytree(CHECKS, dg / "checks", ignore=shutil.ignore_patterns("__pycache__", "fixtures"))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(dg)])
        results.append({"step": "domain-gate:not-failed",
                        "status": "PASS" if not has_finding(out, "DOMAIN_GATE_FAILED", "P1") else "FAIL",
                        "detail": out[:300]})
        dgn = Path(td) / "domain-gate-negative"
        shutil.copytree(dg, dgn)
        (dgn / "CURRENT_SPEC/domains/D1/REVIEW_B.json").unlink()
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(dgn)])
        results.append({"step": "domain-gate:failed-negative",
                        "status": "PASS" if has_finding(out, "DOMAIN_GATE_FAILED", "P1") else "FAIL",
                        "detail": out[:400]})

    # Release GO must not pass when the effective plan is absent.
    with tempfile.TemporaryDirectory() as td:
        rel = Path(td) / "release-no-plan"
        rel.mkdir()
        write(rel / "evidence/RELEASE.json", json.dumps({
            "release_id": "R-1", "go_no_go": "GO", "artifact_digest": "sha256:x",
            "authorization_ref": "AUTH-1", "rc_receipt": {"verdict": "APPROVED"},
            "rollback": {"result": "PASS"}, "same_artifact": True,
        }, ensure_ascii=False, indent=2))
        code, out = run([str(CHECKS / "release_check.py"), "verify", "--root", str(rel)])
        results.append({"step": "release-check:missing-plan-negative",
                        "status": "PASS" if code != 0 and "effective-plan.json is missing" in out else "FAIL",
                        "detail": out[:300]})

    # Commerce semantic planning: a reviewed owner ledger is required, and a
    # catch-all Task must declare clusters instead of silently owning hundreds
    # of unrelated statements.
    with tempfile.TemporaryDirectory() as td:
        sem = Path(td) / "chain-semantic"
        sem.mkdir()
        make_chain_package(sem)
        run([str(CHECKS / "build_onepack.py"), "--root", str(sem), "--write"])
        ep = json.loads((sem / "construction/effective-plan.json").read_text(encoding="utf-8"))
        ep["profile"] = "commerce"; ep["semantic_owner_ledger_required"] = True
        (sem / "construction/effective-plan.json").write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(sem)])
        results.append({"step": "semantic-owner:missing-ledger",
                        "status": "PASS" if has_finding(out, "SEMANTIC_OWNER_LEDGER_MISSING", "P1") else "FAIL",
                        "detail": out[:300]})
        idx = json.loads((sem / "EXECUTION/PRD_INDEX.json").read_text(encoding="utf-8"))
        entries = [{"statement_id": s["statement_id"], "task_id": s["task_id"],
                    "rationale": "Primary business object and observable result belong to this Task.",
                    "source_locator": s.get("source_locator", "")} for s in idx["statements"]]
        ledger = {"schema_version": "1.0", "status": "REVIEWED", "plan_digest": ep["plan_digest"],
                  "entries": entries,
                  "review": {"verdict": "PASS_WITH_LIMITATIONS", "reviewer": "fixture-planner-review"}}
        write(sem / "EXECUTION/SEMANTIC_OWNERS.json", json.dumps(ledger, ensure_ascii=False, indent=2))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(sem)])
        results.append({"step": "semantic-owner:reviewed-ledger",
                        "status": "PASS" if not has_finding(out, "SEMANTIC_OWNER_MISSING", "P1")
                                  and not has_finding(out, "SEMANTIC_OWNER_TASK_MISMATCH", "P1") else "FAIL",
                        "detail": out[:300]})
        cat = Path(td) / "chain-semantic-catchall"
        shutil.copytree(sem, cat)
        idx = json.loads((cat / "EXECUTION/PRD_INDEX.json").read_text(encoding="utf-8"))
        big = []
        for i in range(121):
            big.append({"statement_id": f"REQ-C{i}", "class": "SHOULD", "task_id": "T00",
                        "section_id": "SEC-1", "source_locator": "L1"})
        idx["statements"] = big; idx["sections"] = [{"section_id": "SEC-1", "status": "REVIEWED", "start_line": 1, "end_line": 10}]
        (cat / "EXECUTION/PRD_INDEX.json").write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")
        ledger["entries"] = [{"statement_id": s["statement_id"], "task_id": "T00",
                              "rationale": "Primary business object and observable result belong to this Task.",
                              "source_locator": "L1"} for s in big]
        write(cat / "EXECUTION/SEMANTIC_OWNERS.json", json.dumps(ledger, ensure_ascii=False, indent=2))
        code, out = run([str(CHECKS / "onepack.py"), "verify", "--root", str(cat)])
        results.append({"step": "semantic-owner:catch-all-negative",
                        "status": "PASS" if has_finding(out, "SEMANTIC_OWNER_CATCH_ALL", "P1") else "FAIL",
                        "detail": out[:400]})

    failed = [r for r in results if r["status"] == "FAIL"]
    for module in ("build_prd_index.py", "build_plan.py", "build_domains.py",
                   "build_code_index.py", "model_index.py", "model_check.py"):
        code, out = run([str(CHECKS / module), "--self-test"])
        results.append({"step": f"module:self-test:{module}",
                        "status": "PASS" if code == 0 else "FAIL",
                        "detail": out.strip()[-300:]})
    # R6d: a complete non-legacy compiled package runs two dependent Tasks,
    # two STARTs, real DB/permission/API/UI/recovery tests, Task reviews,
    # per-Task commits, START integration evidence and close.
    e2e = Path(td) / "compiler-e2e-two-starts"
    e2e.mkdir(parents=True)
    e2e_built = False
    e2e_result = {}
    e2e_error = ""
    oracle_rejected = legacy_rejected = ghost_rejected = downgrade_rejected = False
    lout = ""
    try:
        e2e_built = e2e_build(e2e)
        if e2e_built:
            e2e_base = Path(td) / "compiler-e2e-two-starts-base"
            shutil.copytree(e2e, e2e_base)
            e2e_result = e2e_run(e2e)
    except Exception as exc:  # noqa: BLE001
        e2e_error = f"{type(exc).__name__}: {exc}"
    e2e_verify = {}
    try:
        e2e_verify = json.loads(e2e_result.get("verify_out") or "{}")
    except Exception:
        e2e_verify = {}
    e2e_p01 = [f for f in e2e_verify.get("findings") or []
               if f.get("severity") in {"P0", "P1"}]
    e2e_capability_retained = False
    try:
        e2e_eff = json.loads((e2e / "construction/effective-plan.json").read_text(encoding="utf-8"))
        e2e_t01 = next(t for t in e2e_eff["tasks"] if t["task_id"] == "T01")
        e2e_cap = e2e_t01.get("capability_decision") or {}
        e2e_capability_retained = (
            e2e_cap.get("decision") == "NOT_NEEDED"
            and isinstance(e2e_cap.get("host_inventory"), list)
            and isinstance(e2e_cap.get("candidates"), list))
    except Exception:
        e2e_capability_retained = False
    e2e_task_codes = []
    for tid in ("T00", "T01", "T02"):
        row = e2e_result.get(tid) or {}
        e2e_task_codes.extend(v for k, v in row.items() if isinstance(v, int))
        e2e_task_codes.extend(v for v in (row.get("reviews") or []) if isinstance(v, int))
    e2e_tdd_ok = False
    e2e_closed = []
    e2e_behavior_ok = False
    e2e_chain_ok = False
    try:
        ev = json.loads((e2e / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        tdd_rows = [r for r in ev.get("records") or [] if str(r.get("kind")) == "TDD"]
        e2e_tdd_ok = all(
            any(str(r.get("task_id")) == tid
                and str((r.get("red") or {}).get("evidence_level")) == "HOST_VERIFIED"
                and str((r.get("green") or {}).get("evidence_level")) == "HOST_VERIFIED"
                for r in tdd_rows)
            for tid in ("T00", "T01", "T02"))
        chain_doc = json.loads((e2e / "EXECUTION/CHAIN.json").read_text(encoding="utf-8"))
        e2e_chain_ok = (str(chain_doc.get("status")) == "COMPLETE"
                        and [str(x) for x in chain_doc.get("completed") or []] == ["START_00", "START_01"])
        starts_doc = json.loads((e2e / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
        e2e_closed = [str(s.get("start_id")) for s in starts_doc.get("starts") or []
                      if str(s.get("start_status") or s.get("status")) == "CLOSED_DONE"]
        store_src = (e2e / "tests/store/test_store.py").read_text(encoding="utf-8")
        api_src = (e2e / "tests/api/test_api.py").read_text(encoding="utf-8")
        recovery_src = (e2e / "tests/recovery/test_recovery.py").read_text(encoding="utf-8")
        browser_src = (e2e / "tests/api/test_ui_browser.py").read_text(encoding="utf-8")
        e2e_behavior_ok = ("PermissionError" in store_src and "duplicate" in store_src
                           and "aria-label" in api_src and "tabindex" in api_src
                           and "viewport" in api_src and "audit_count" in recovery_src
                           and "sync_playwright" in browser_src and "aria-label" in browser_src)
    except Exception:
        pass
    e2e_entry_ok = False
    e2e_reg_link = False
    try:
        entry = (e2e / "START_HERE.md").read_text(encoding="utf-8")
        e2e_entry_ok = ("全部 `NOT_RUN`" not in entry and "已完成 2/2" in entry
                        and "current START / Task" in entry
                        and "- chain:" in entry and "COMPLETE" in entry)
        stages = json.loads((e2e / "EXECUTION/STARTS.json").read_text(encoding="utf-8"))
        row = next(s for s in stages["starts"] if s.get("start_id") == "START_01")
        e2e_reg_link = any(isinstance(item, dict) and item.get("start_id") == "START_00"
                           and item.get("result") == "PASS" and item.get("evidence_refs")
                           for item in row.get("regression_results") or [])
    except Exception:
        pass
    e2e_prior_ok = False
    e2e_handoff_ok = False
    e2e_snapshot_ok = False
    try:
        code, _ = run([str(CHECKS / "execution_gate.py"), "start", "--start", "START_00",
                       "--require-closed", "--root", str(e2e)])
        e2e_prior_ok = code == 0
        chain_doc = json.loads((e2e / "EXECUTION/CHAIN.json").read_text(encoding="utf-8"))
        hand = json.loads((e2e / "HANDOFF.json").read_text(encoding="utf-8"))
        views = json.loads((e2e / "EXECUTION/VIEWS.json").read_text(encoding="utf-8"))
        run_state = json.loads((e2e / "EXECUTION/RUN_STATE.json").read_text(encoding="utf-8"))
        handoff_chain = hand.get("chain") if isinstance(hand.get("chain"), dict) else {}
        view_chain = views.get("chain") if isinstance(views.get("chain"), dict) else {}
        e2e_handoff_ok = (
            str(chain_doc.get("chain_id")) == str(handoff_chain.get("id"))
            == str(view_chain.get("id"))
            and str(chain_doc.get("status")) == str(handoff_chain.get("status"))
            == str(view_chain.get("status")) == "COMPLETE"
            and str(run_state.get("chain_id")) == str(chain_doc.get("chain_id"))
            and str(run_state.get("phase")) == "COMPLETE")
        evidence = json.loads((e2e / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        rows = [r for r in evidence.get("records") or []
                if isinstance(r, dict) and str(r.get("case_id")) == "A-START_00-INT"]
        run_rows = [r for r in rows if str(r.get("kind") or "") != "REGRESSION"]
        reg_rows = [r for r in rows if str(r.get("kind") or "") == "REGRESSION"]
        e2e_snapshot_ok = False
        if run_rows and reg_rows:
            run_paths = {a.get("path") for a in run_rows[0].get("artifacts") or []
                         if isinstance(a, dict)}
            reg_paths = {a.get("path") for a in reg_rows[0].get("artifacts") or []
                         if isinstance(a, dict)}
            e2e_snapshot_ok = bool(run_paths and reg_paths and not (run_paths & reg_paths))
            for row in (run_rows[0], reg_rows[0]):
                for art in row.get("artifacts") or []:
                    path = e2e / str(art.get("path") or "")
                    if not (path.is_file() and
                            "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
                            == art.get("sha256")):
                        e2e_snapshot_ok = False
    except Exception:
        pass
    try:
        import finalize_package as _finalize
        _views_step = next(s for s in _finalize.DEFAULT_STEPS["steps"]
                           if s.get("step_id") == "build-views")
        e2e_views_track_ok = "EXECUTION/EVIDENCE_INDEX.json" in (_views_step.get("tracks") or [])
    except Exception:
        e2e_views_track_ok = False
    oracle_rejected = False
    try:
        oracle = Path(td) / "compiler-e2e-oracle-tamper"
        shutil.copytree(e2e_base, oracle)
        prepare_run_package(oracle)
        write_cognition_receipt(oracle, "START_00")
        run([str(CHECKS / "onepack.py"), "run", "task-begin", "--task", "T00",
             "--root", str(oracle), "--write"])
        acc_path = oracle / "EXECUTION/ACCEPTANCE.json"
        acc_doc = json.loads(acc_path.read_text(encoding="utf-8"))
        for gate in acc_doc.get("gates") or []:
            if isinstance(gate, dict) and str(gate.get("gate_id") or gate.get("acceptance_id")) == "A-T00-1":
                gate["command"] = "true"
        write(acc_path, json.dumps(acc_doc, ensure_ascii=False, indent=2) + chr(10))
        ocode, oout = run([str(CHECKS / "onepack.py"), "run", "task-freeze",
                           "--task", "T00", "--root", str(oracle), "--write"])
        oracle_rejected = ocode != 0 and "PLAN_ACCEPTANCE_DRIFT" in oout
        legacy_flip = Path(td) / "compiler-e2e-legacy-flip"
        shutil.copytree(e2e_base, legacy_flip)
        prepare_run_package(legacy_flip)
        eff_path = legacy_flip / "construction/effective-plan.json"
        eff_doc = json.loads(eff_path.read_text(encoding="utf-8"))
        eff_doc["legacy"] = True
        write(eff_path, json.dumps(eff_doc, ensure_ascii=False, indent=2) + chr(10))
        lcode, lout = run([str(CHECKS / "onepack.py"), "run", "task-begin", "--task", "T00",
                           "--root", str(legacy_flip), "--write"])
        legacy_rejected = lcode != 0 and "PLAN_CONTENT_DRIFT: legacy" in lout
        ghost = Path(td) / "compiler-e2e-ghost-evidence"
        shutil.copytree(e2e_base, ghost)
        prepare_run_package(ghost)
        write(ghost / "evidence/GHOST/A-T00-1/junit", "ok\n")
        gcode, gout = run([str(CHECKS / "onepack.py"), "evidence", "run", "--task", "GHOST",
                           "--case", "A-T00-1", "--command", "true",
                           "--artifact", "evidence/GHOST/A-T00-1/junit",
                           "--candidate", "sha256:x", "--root", str(ghost), "--write"])
        ghost_rejected = gcode != 0 and "TASK_NOT_IN_PLAN" in gout
        downgrade = Path(td) / "compiler-e2e-compiler-removed"
        shutil.copytree(e2e_base, downgrade)
        prepare_run_package(downgrade)
        for rel in ("ONEPACK_PLAN.json", "construction/effective-plan.json"):
            dpath = downgrade / rel
            ddoc = json.loads(dpath.read_text(encoding="utf-8"))
            ddoc.pop("compiler", None)
            ddoc["legacy"] = True
            write(dpath, json.dumps(ddoc, ensure_ascii=False, indent=2) + chr(10))
        # Commit the tamper so admission sees a clean baseline and reaches the
        # compiled-downgrade refusal instead of failing on dirty worktree.
        subprocess.run(["git", "add", "-A"], cwd=downgrade, capture_output=True)
        subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=fixture",
                        "commit", "-m", "compiled downgrade tamper"], cwd=downgrade, capture_output=True)
        rcode, rout = run([str(CHECKS / "onepack.py"), "run", "task-begin", "--task", "T00",
                           "--root", str(downgrade), "--write"])
        downgrade_rejected = (rcode != 0
                              and ("PACKAGE_COMPILED_DOWNGRADE" in rout
                                   or "PACKAGE_VERIFY_FAILED" in rout
                                   or "PLAN_CONTENT_DRIFT" in rout
                                   or "LEGACY_EXECUTION_NOT_AUTHORIZED" in rout
                                   or "LEGACY_AUTHORIZATION_PLAN_MISMATCH" in rout
                                   or "LEGACY_PACKAGE_READ_ONLY" in rout))
    except Exception as exc:  # noqa: BLE001
        e2e_error = e2e_error or f"oracle: {type(exc).__name__}: {exc}"
    e2e_ok = (e2e_built and not e2e_error
              and e2e_result.get("verify") == 0
              and e2e_verify.get("result") in {"PASS", "WARN"}
              and not e2e_p01
              and all(code == 0 for code in e2e_task_codes)
              and e2e_result.get("close00") == 0 and e2e_result.get("close01") == 0
              and e2e_result.get("reg01") == 0
              and e2e_result.get("int00") == 0 and e2e_result.get("int01") == 0
              and e2e_result.get("start00") == 0 and e2e_result.get("start01") == 0
              and e2e_result.get("chain_start") == 0 and e2e_chain_ok
              and e2e_tdd_ok and e2e_closed == ["START_00", "START_01"] and e2e_behavior_ok
              and e2e_entry_ok and e2e_reg_link and e2e_prior_ok
              and e2e_handoff_ok and e2e_snapshot_ok and e2e_views_track_ok
              and e2e_capability_retained
              and oracle_rejected and legacy_rejected and ghost_rejected and downgrade_rejected)
    results.append({"step": "compiler:e2e-two-starts",
                    "status": "PASS" if e2e_ok else "FAIL",
                    "detail": (f"built={e2e_built} error={e2e_error} retained={e2e_capability_retained} codes={e2e_task_codes} "
                               f"t00={locals().get('c0')} t01={locals().get('c1')} t02={locals().get('c2')} "
                               f"close={e2e_result.get('close00')}/{e2e_result.get('close01')} "
                               f"int={e2e_result.get('int00')}/{e2e_result.get('int01')} "
                               f"start={e2e_result.get('start00')}/{e2e_result.get('start01')} "
                               f"chain={e2e_result.get('chain_start')}/{e2e_chain_ok} "
                               f"verify={e2e_result.get('verify')}/{e2e_verify.get('result')} "
                               f"p01={e2e_p01[:3]} tdd={e2e_tdd_ok} behavior={e2e_behavior_ok} closed={e2e_closed} "
                               f"entry={e2e_entry_ok} reg_link={e2e_reg_link} "
                               f"prior={e2e_prior_ok} handoff={e2e_handoff_ok} "
                               f"snapshot={e2e_snapshot_ok} views_track={e2e_views_track_ok} "
                               f"oracle={oracle_rejected} legacy={legacy_rejected}({lout[:300]}) "
                               f"ghost={ghost_rejected} downgrade={downgrade_rejected} "
                               f"out={str(e2e_result.get('close01_out') or e2e_error)[:600]}")})

    audit_v5262_probes(results)
    audit_v5262_round2_probes(results)
    audit_v5264_probes(results)
    audit_v5266_probes(results)
    sf_fix_probes(results)
    spec_core_probes(results)
    doc_graph_probes(results)
    derivation_probes(results)
    tdd_behavior_probes(results)
    a11y_v5266_probes(results)
    vertical_slice_probes(results)
    tdd_v525_probes(results)
    audit_v519_probes(results)
    step0_probes(results)

    # macOS cannot have a browser in /usr/bin, the only place the scanners look.
    # A skipped step still fails the run below (harness:no-skip).
    import a11y_scan
    if not any(Path(x).is_file() for x in a11y_scan.BROWSERS):
        for row in results:
            if row["step"] in BROWSER_STEPS and row["status"] == "FAIL":
                row["status"] = "SKIP"
                row["detail"] = (f"no browser at {', '.join(a11y_scan.BROWSERS)}; "
                                 f"{row['detail']}")

    expected_path = CHECKS / "expected_steps.json"
    failed: list[dict] = []
    expected_steps = set()
    if expected_path.is_file():
        try:
            expected_steps = set(json.loads(expected_path.read_text(encoding="utf-8")).get("steps") or [])
        except Exception:
            expected_steps = set()
    if not expected_steps:
        results.append({"step": "harness:step-count", "status": "FAIL",
                        "detail": "checks/expected_steps.json is missing or lists no steps"})
    minimum = len(expected_steps)
    if expected_steps and len(results) < minimum:
        results.append({"step": "harness:step-count", "status": "FAIL",
                        "detail": f"only {len(results)} steps; expected at least {minimum}"})
    if expected_steps and len(results) > len(expected_steps):
        results.append({"step": "harness:step-count", "status": "FAIL",
                        "detail": f"{len(results)} steps; expected exactly {len(expected_steps)}"})
    names = [r["step"] for r in results]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        results.append({"step": "harness:duplicate-steps", "status": "FAIL",
                        "detail": f"duplicate step names: {duplicates[:8]}"})
    if expected_steps:
        missing_steps = sorted(expected_steps - set(names))
        extra_steps = sorted(set(names) - expected_steps)
        if missing_steps or extra_steps:
            results.append({"step": "harness:expected-steps", "status": "FAIL",
                            "detail": f"missing {len(missing_steps)}: {missing_steps[:8]}; "
                                      f"extra {len(extra_steps)}: {extra_steps[:8]}"})
    if any(r["status"] == "SKIP" for r in results):
        results.append({"step": "harness:no-skip", "status": "FAIL",
                        "detail": "required verification steps were skipped"})
    # The result is computed once, after every harness finding has been
    # appended. A missing expected_steps file must fail the whole run; it must
    # not leave `failed` empty just because the listing could not be loaded.
    failed = [r for r in results if r["status"] == "FAIL"]
    out = {
        "schema_version": "1.0",
        "kind": "SKILL_VERIFY",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "skill_root": ".",
        "skill_tree_sha256": _skill_tree_sha256(),
        "result": "PASS" if not failed else "FAIL",
        "steps": results,
    }
    serialized = json.dumps(out, ensure_ascii=False, indent=2)
    # Verification is evidence, not an author-machine fingerprint. Keep the
    # shipped record free of the build root and temporary fixture paths.
    serialized = serialized.replace(str(SKILL), ".")
    serialized = re.sub(r"/tmp/[^\\s\"']+", "<tmp>", serialized)
    (SKILL / "SKILL_VERIFY.json").write_text(serialized + "\n", encoding="utf-8")
    print(serialized)
    raise SystemExit(0 if not failed else 1)


if __name__ == "__main__":
    main()
