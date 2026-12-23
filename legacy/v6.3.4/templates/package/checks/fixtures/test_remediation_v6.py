#!/usr/bin/env python3
"""Focused regressions for the v6.0.0 audit remediation (A1-A8).

These tests are intentionally separate from the historical fixture suite; the
old packages remain read-only and are not used as acceptance input.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CHECKS))

import artifact_check  # noqa: E402
import build_drafts  # noqa: E402
import build_plan  # noqa: E402
import build_source_index  # noqa: E402
import export_package  # noqa: E402
import gspec  # noqa: E402
import intake_rounds  # noqa: E402
import onepack  # noqa: E402
import package_round  # noqa: E402
import source_registry_v6  # noqa: E402


class RemediationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="v6-remediation-")
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a1_round_controller_calls_audit_and_export(self):
        (self.root / "ONEPACK_PLAN.json").write_text(json.dumps({"plan_digest": "sha256:plan"}))
        (self.root / "EXECUTION/SOURCE_INDEX").mkdir(parents=True)
        (self.root / "EXECUTION/INTAKE_ROUNDS").mkdir(parents=True)
        (self.root / "EXECUTION/INTAKE_ROUNDS/R1.json").write_text(json.dumps({
            "round_id": "R1", "status": "ADMITTED"}))
        (self.root / "EXECUTION/TEAM_AUDIT_GATE.json").write_text(json.dumps({
            "result": "PASS", "errors": [], "backlog": []}))
        old_run = package_round._run
        old_wait = package_round.team_audit.role_wait_timeout
        package_round._run = lambda root, script, *args: (0, '{"findings": []}')
        package_round.team_audit.role_wait_timeout = lambda root, seconds: []
        try:
            result = package_round.run(self.root, write=True)
        finally:
            package_round._run = old_run
            package_round.team_audit.role_wait_timeout = old_wait
        state = json.loads((self.root / "EXECUTION/ROUND_STATE.json").read_text())
        scripts = [(row.get("script"), row.get("args")) for row in state["commands"]]
        self.assertTrue(any(script == "team_audit.py"
                            and args[:2] == ["verify", "--write"]
                            for script, args in scripts), scripts)
        self.assertIn(("export_package.py", ["--out", str(self.root.parent / f"{self.root.name}-R1.zip"), "--allow-warn"]), scripts)
        self.assertTrue(result["round_id"])

    def test_a1b_round_fails_when_a_command_fails(self):
        (self.root / "ONEPACK_PLAN.json").write_text(json.dumps({"plan_digest": "sha256:plan"}))
        (self.root / "EXECUTION/SOURCE_INDEX").mkdir(parents=True)
        (self.root / "EXECUTION/INTAKE_ROUNDS").mkdir(parents=True)
        (self.root / "EXECUTION/INTAKE_ROUNDS/R1.json").write_text(json.dumps({
            "round_id": "R1", "status": "ADMITTED"}))
        old_run = package_round._run
        package_round._run = lambda root, script, *args: (1, '{"findings": []}')
        try:
            result = package_round.run(self.root, write=True)
        finally:
            package_round._run = old_run
        self.assertEqual(result["result"], "FAIL")
        self.assertFalse((self.root.parent / f"{self.root.name}-R1.zip").exists())

    def test_a2_host_inventory_is_produced_and_bound(self):
        digest = package_round._inventory(self.root)
        self.assertTrue(digest.startswith("sha256:"))
        doc = json.loads((self.root / "EXECUTION/HOST_INVENTORY.json").read_text())
        self.assertEqual(doc["kind"], "HOST_INVENTORY")
        self.assertIn("python3", doc["tools"])

    def test_a3_gspec_stale_when_plan_digest_changes(self):
        (self.root / "EXECUTION/INTAKE_ROUNDS").mkdir(parents=True)
        (self.root / "EXECUTION/GATES").mkdir(parents=True)
        (self.root / "EXECUTION/SOURCE_REGISTRY.json").write_text(json.dumps({
            "schema_version": "2.0", "current_round": "R1"}))
        (self.root / "EXECUTION/INTAKE_ROUNDS/R1.json").write_text(json.dumps({
            "round_id": "R1"}))
        (self.root / "EXECUTION/GATES/SPEC.json").write_text(json.dumps({
            "gate_id": "G-SPEC", "status": "PASS",
            "spec_digest": "sha256:spec", "plan_digest": "sha256:old"}))
        old_build = gspec.build
        gspec.build = lambda root: {"spec_digest": "sha256:spec",
                                    "plan_digest": "sha256:new", "status": "PASS"}
        try:
            self.assertEqual(gspec.legal_problem(self.root), "GSPEC_STALE")
        finally:
            gspec.build = old_build

    def test_a4_diff_guard_is_default(self):
        (self.root / "construction").mkdir()
        (self.root / "construction/effective-plan.json").write_text("{}")
        op = onepack.OnePack(self.root)
        op.candidate_manifest = lambda: {"head": "H", "worktree": [
            {"path": "src/a.py", "digest": "sha256:a"}]}
        self.assertEqual(
            op._tdd_diff_problem({"baseline": {"head": "H", "worktree": []}},
                                 "red", {"write_paths": ["src/"], "test_paths": ["tests/"]},
                                 ["tests/t.py"]),
            "TDD_RED_SOURCE_BEFORE_TEST: src/a.py")

    def test_b1_non_object_ux_rows_are_findings_not_tracebacks(self):
        (self.root / "construction").mkdir()
        (self.root / "construction/effective-plan.json").write_text(json.dumps({
            "hardening": True, "profile": "generic",
            "runner_contract": {"python": "python3"},
        }), encoding="utf-8")
        op = onepack.OnePack(self.root)
        op.generated = True
        op.checked = []
        op.findings = []
        op.check_semantic_quality([], [{
            "task_id": "T00",
            "ux_journeys": ["checkout_flow"],
            "ux_decisions": ["decision"],
        }])
        codes = {f["code"] for f in op.findings}
        self.assertIn("SEMANTIC_UX_JOURNEY_INVALID", codes)
        self.assertIn("SEMANTIC_UX_DECISION_INVALID", codes)

    def test_a5_actor_and_browser_are_required(self):
        doc = {"testEngine": {"name": "axe-core", "version": "4.10.3"}}
        errors = artifact_check._axe_errors(doc, {"actor": "consumer", "browsers": ["chromium"]})
        self.assertTrue(any("A11Y_ACTOR_MISMATCH" in e for e in errors))
        self.assertTrue(any("E2E_MATRIX_UNCOVERED" in e for e in errors))

    def test_a6_replay_requires_confirmation_and_archives_evidence(self):
        (self.root / "construction").mkdir()
        (self.root / "EXECUTION/GATES").mkdir(parents=True)
        (self.root / "construction/effective-plan.json").write_text(json.dumps({
            "schema": "ONEPACK", "compiler": {"generated_by": "build_plan.py"},
            "plan_digest": "sha256:plan", "starts": [{"start_id": "START_01"}]}))
        (self.root / "EXECUTION/GATES/SPEC.json").write_text(json.dumps({"spec_digest": "sha256:spec"}))
        (self.root / "EXECUTION/PLAN_MIGRATION.json").write_text(json.dumps({
            "replay_required": True, "rewind_to_start": "START_01",
            "spec_change_ref": "docs/prd/PRD.md#L10"}))
        (self.root / "EXECUTION/EVIDENCE_INDEX.json").write_text(json.dumps({"records": [{"evidence_id": "EV-1"}]}))
        base = [sys.executable, "-I", str(CHECKS / "onepack.py"), "replay",
                "--root", str(self.root), "--write"]
        blocked = subprocess.run(base, text=True, capture_output=True)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("REPLAY_CONFIRMATION_REQUIRED", blocked.stdout)
        done = subprocess.run(base + ["--confirm-rewind"], text=True, capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        receipt = json.loads((self.root / "EXECUTION/REPLAY.json").read_text())
        self.assertTrue((self.root / receipt["evidence_archive"]).is_file())

    def test_a8_legacy_builder_write_is_read_only_on_v6(self):
        (self.root / "EXECUTION/SOURCE_INDEX").mkdir(parents=True)
        proc = subprocess.run([sys.executable, "-I", str(CHECKS / "build_prd_index.py"),
                               "--root", str(self.root), "--write"],
                              text=True, capture_output=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("LEGACY_BUILDER_READ_ONLY", proc.stdout)

    @staticmethod
    def _index_doc(sid: str, kind: str, rel: str, digest: str) -> dict:
        doc = {
            "schema_version": "6.0", "source_id": sid, "kind": kind,
            "source_path": rel, "source_digest": digest,
            "statements": [], "sections": [], "blocks": [],
        }
        doc["review"] = {"verdict": "PASS", "reviewer": "fixture-reviewer",
                         "content_digest": build_source_index.content_digest(doc)}
        return doc

    def test_registry_write_preserves_admission_and_rejects_lost_source(self):
        prd = self.root / "docs/prd/PRD.md"
        prd.parent.mkdir(parents=True)
        prd.write_text("# P\n\n必须保留记录。\n", encoding="utf-8")
        digest = "sha256:" + hashlib.sha256(
            prd.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
        aux = self.root / "docs/ux/UX.md"
        aux.parent.mkdir(parents=True, exist_ok=True)
        aux.write_text("# UX\n\n必须保留辅助界面记录。\n", encoding="utf-8")
        aux_digest = "sha256:" + hashlib.sha256(
            aux.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
        index_dir = self.root / "EXECUTION/SOURCE_INDEX"
        index_dir.mkdir(parents=True)
        (index_dir / "prd.json").write_text(json.dumps(
            self._index_doc("prd", "PRD", "docs/prd/PRD.md", digest)),
            encoding="utf-8")
        (index_dir / "ux_aux.json").write_text(json.dumps(
            self._index_doc("ux_aux", "UX", "docs/ux/UX.md", aux_digest)),
            encoding="utf-8")
        first = subprocess.run([sys.executable, "-I", str(CHECKS / "source_registry_v6.py"),
                                "--root", str(self.root), "--write"],
                               text=True, capture_output=True)
        self.assertEqual(first.returncode, 0, first.stdout)
        registry_path = self.root / "EXECUTION/SOURCE_REGISTRY.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        registry["current_round"] = "R1"
        registry["round_refs"] = ["R1"]
        registry["conflicts"] = [{
            "conflict_id": "C1", "sources": ["prd", "ux_aux"], "winner": "prd",
            "resolution": "keep", "owner": "owner",
            "adjudicator": "adjudicator", "status": "RESOLVED"}]
        registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
        second = subprocess.run([sys.executable, "-I", str(CHECKS / "source_registry_v6.py"),
                                 "--root", str(self.root), "--write"],
                                text=True, capture_output=True)
        self.assertEqual(second.returncode, 0, second.stdout)
        kept = json.loads(registry_path.read_text(encoding="utf-8"))
        self.assertEqual(kept["current_round"], "R1")
        self.assertEqual(kept["round_refs"], ["R1"])
        self.assertEqual(len(kept["conflicts"]), 1)
        prd.unlink()
        lost = subprocess.run([sys.executable, "-I", str(CHECKS / "source_registry_v6.py"),
                               "--root", str(self.root), "--write"],
                              text=True, capture_output=True)
        self.assertNotEqual(lost.returncode, 0)
        self.assertIn("SOURCE_PRESENT_BUT_MISSING", lost.stdout)

    def _write_source(self, sid: str, kind: str, rel: str, body: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
        index = self.root / "EXECUTION/SOURCE_INDEX" / f"{sid}.json"
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(json.dumps(
            self._index_doc(sid, kind, rel, digest)), encoding="utf-8")

    def test_round_must_cover_every_present_source(self):
        self._write_source("prd", "PRD", "docs/prd/PRD.md", "# P\n\n必须做A。\n")
        registry = source_registry_v6.synthesize(self.root)
        (self.root / "EXECUTION/SOURCE_REGISTRY.json").write_text(
            json.dumps(registry), encoding="utf-8")
        review = intake_rounds.build_review(
            self.root, "R1", "prd", reviewer="r",
            review_mode="INDEPENDENT_AGENT", verdict="PASS")
        intake_rounds.write_review(self.root, review)
        intake_rounds.write_round(self.root, intake_rounds.build_round(self.root, "R1"))
        self._write_source("api", "API", "docs/api/API.md", "# API\n\n必须返回200。\n")
        written = subprocess.run(
            [sys.executable, "-I", str(CHECKS / "source_registry_v6.py"),
             "--root", str(self.root), "--write"], text=True, capture_output=True)
        self.assertEqual(written.returncode, 0, written.stdout)
        registry = json.loads(
            (self.root / "EXECUTION/SOURCE_REGISTRY.json").read_text(encoding="utf-8"))
        round_doc = json.loads(
            (self.root / "EXECUTION/INTAKE_ROUNDS/R1.json").read_text(encoding="utf-8"))
        problems = intake_rounds.round_coverage_problems(self.root, round_doc, registry)
        self.assertTrue(any("SOURCE_ROUND_COVERAGE_MISMATCH" in p for p in problems), problems)

    def test_intake_pass_cannot_hide_open_p0(self):
        self._write_source("prd", "PRD", "docs/prd/PRD.md", "# P\n\n必须做A。\n")
        with self.assertRaises(ValueError) as ctx:
            intake_rounds.build_review(
                self.root, "R1", "prd", reviewer="r",
                review_mode="INDEPENDENT_AGENT", verdict="PASS",
                findings=[{"finding_id": "F1", "severity": "P0", "code": "BAD",
                           "owner": "o", "status": "OPEN"}])
        self.assertIn("INTAKE_REVIEW_BLOCKING_FINDING_OPEN", str(ctx.exception))

    def test_mode_is_derived_not_declared(self):
        self._write_source("prd", "PRD", "docs/prd/PRD.md", "# P\n\n必须做A。\n")
        self._write_source("td", "TECH_DESIGN", "docs/td/TD.md", "# T\n\n必须实现A。\n")
        registry = source_registry_v6.synthesize(self.root)
        self.assertEqual(registry["mode"], "DUAL")
        registry["mode"] = "MULTI_SOURCE"
        errors = source_registry_v6.validate(self.root, registry)
        self.assertTrue(any("SOURCE_MODE_SOURCE_MISMATCH" in e for e in errors), errors)
        (self.root / "EXECUTION/SOURCE_INDEX/prd.json").unlink()
        td_api = source_registry_v6.synthesize(self.root)
        self.assertEqual(td_api["mode"], "TECH_DESIGN_ONLY")

    def test_registry_write_rejects_malformed_index(self):
        self._write_source("prd", "PRD", "docs/prd/PRD.md", "# P\n\n必须做A。\n")
        bad = self.root / "EXECUTION/SOURCE_INDEX/api.json"
        bad.write_text(json.dumps({
            "schema_version": "6.0", "source_id": "api", "kind": "API",
            "source_path": "docs/api/API.md", "source_digest": "not-a-digest",
            "statements": [], "sections": [], "blocks": [],
        }), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-I", str(CHECKS / "source_registry_v6.py"),
             "--root", str(self.root), "--write"], text=True, capture_output=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("SOURCE_INDEX_INVALID", proc.stdout)

    def test_source_review_digest_is_content_bound(self):
        self._write_source("prd", "PRD", "docs/prd/PRD.md", "# P\n\n必须做A。\n")
        doc = json.loads(
            (self.root / "EXECUTION/SOURCE_INDEX/prd.json").read_text(encoding="utf-8"))
        doc["review"] = {"reviewer": "r", "review_mode": "INDEPENDENT_AGENT",
                         "verdict": "PASS", "content_digest": "sha256:" + "0" * 64}
        problems = build_source_index.review_problems(doc)
        self.assertIn("SOURCE_REVIEW_DRIFT", problems)
        doc["review"]["content_digest"] = build_source_index.content_digest(doc)
        self.assertEqual(build_source_index.review_problems(doc), [])

    def test_conflict_winner_must_be_a_present_source(self):
        self._write_source("prd", "PRD", "docs/prd/PRD.md", "# P\n\n必须做A。\n")
        registry = source_registry_v6.synthesize(self.root)
        registry["conflicts"] = [{
            "conflict_id": "C1", "sources": ["ghost"], "topic": "t",
            "winner": "nobody", "resolution": "x", "owner": "o",
            "adjudicator": "a", "status": "RESOLVED"}]
        errors = source_registry_v6.validate(self.root, registry)
        self.assertTrue(any("SOURCE_CONFLICT_UNKNOWN_SOURCE" in e for e in errors), errors)
        self.assertTrue(any("SOURCE_CONFLICT_WINNER" in e for e in errors), errors)

    def test_export_rejects_newer_failed_round_even_if_state_is_pass(self):
        (self.root / "EXECUTION").mkdir(parents=True)
        (self.root / "construction").mkdir()
        (self.root / "construction/effective-plan.json").write_text(
            json.dumps({"plan_digest": "sha256:plan"}), encoding="utf-8")
        (self.root / "EXECUTION/ROUND_STATE.json").write_text(json.dumps({
            "round_id": "R1", "result": "PASS"}), encoding="utf-8")
        (self.root / "EXECUTION/ROUND_LEDGER.json").write_text(json.dumps({
            "rounds": [{"round_id": "R1", "result": "PASS",
                        "epoch": {"plan_digest": "sha256:plan"}},
                       {"round_id": "R2", "result": "FAIL"}]}), encoding="utf-8")
        self.assertIn("ROUND_NOT_PASSED", export_package.round_problem(self.root))

    def test_round_requires_write(self):
        with self.assertRaises(ValueError) as ctx:
            package_round.run(self.root, write=False)
        self.assertIn("ROUND_WRITE_REQUIRED", str(ctx.exception))

    def test_ledger_limitations_cannot_hide_open_p1(self):
        ledger = {"schema_version": "1.0",
                  "policy": {"max_rounds": 3, "max_attempts_per_finding": 2,
                             "max_role_wait_seconds": 300},
                  "rounds": [{"round_id": "R1", "result": "PASS_WITH_LIMITATIONS",
                              "epoch": {"plan_digest": "p", "source_round_digest": "s",
                                        "host_inventory_digest": "h"},
                              "findings": [{"finding_id": "F1", "severity": "P1",
                                            "code": "X", "status": "OPEN"}]}]}
        errors = package_round.validate_ledger(ledger)
        self.assertTrue(any("ROUND_LIMITATION_OPEN_BLOCKING" in e for e in errors), errors)

    def test_semantic_review_context_must_differ_from_builder(self):
        draft = {"draft_id": "d1", "builder_context": "builder-ctx"}
        review = {"draft_id": "d1", "reviewer": "same-agent",
                  "reviewer_context": "builder-ctx",
                  "review_mode": "INDEPENDENT_AGENT", "verdict": "PASS",
                  "content_digest": "sha256:" + "0" * 64}
        errors = build_drafts._review_errors(self.root, draft, review)
        self.assertIn("SEMANTIC_REVIEW_SELF_FORBIDDEN", errors)


if __name__ == "__main__":
    unittest.main()
