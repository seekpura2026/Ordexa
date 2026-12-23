#!/usr/bin/env python3
"""M1-1/M1-2 RED/GREEN tests: source_registry v6 and SOURCE_INDEX.

Run from templates/package/checks:
  python3 -I -m unittest fixtures.test_source_v6 -v
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CHECKS))

import build_drafts  # noqa: E402
import build_plan  # noqa: E402
import build_source_bindings  # noqa: E402
import build_source_index  # noqa: E402
import derivation  # noqa: E402
import gspec  # noqa: E402
import intake_rounds  # noqa: E402
import source_conflicts  # noqa: E402
import source_conversion  # noqa: E402
import source_registry_v6  # noqa: E402


PRD = """# Demo PRD

## Orders
- The system MUST list orders for the signed-in customer.
- The system SHOULD show an empty state when there are no orders.
"""


class SourceV6Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="source-v6-")
        self.root = Path(self.tmp.name)
        (self.root / "docs/prd").mkdir(parents=True)
        (self.root / "docs/prd/PRD.md").write_text(PRD, encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def review(self) -> dict:
        return {
            "reviewer": "reviewer-a",
            "review_mode": "INDEPENDENT_AGENT",
            "verdict": "PASS",
            "content_digest": "sha256:" + "a" * 64,
        }

    def valid_review(self, source_id: str, path: Path, kind: str = "PRD") -> dict:
        probe = self.review()
        doc = build_source_index.build(
            self.root, source_id, path, kind=kind,
            review_ref="probe", review=probe, write=False)
        probe = dict(probe)
        probe["content_digest"] = build_source_index.content_digest(doc)
        return probe

    def test_build_source_index_creates_prd_index(self) -> None:
        doc = build_source_index.build(
            self.root,
            "prd",
            self.root / "docs/prd/PRD.md",
            kind="PRD",
            review_ref="EXECUTION/INTAKE_REVIEWS/R1-prd.json",
            review=self.review(),
            write=True,
        )
        self.assertEqual(doc["schema_version"], "6.0")
        self.assertEqual(doc["source_id"], "prd")
        self.assertGreaterEqual(len(doc["statements"]), 2)
        self.assertEqual(doc["review"]["review_mode"], "INDEPENDENT_AGENT")
        self.assertTrue((self.root / "EXECUTION/SOURCE_INDEX/prd.json").is_file())
        loaded = build_source_index.resolve(self.root, "prd")
        self.assertEqual(loaded["source_digest"], doc["source_digest"])

    def test_source_index_check_is_aligned_until_content_changes(self) -> None:
        build_source_index.build(
            self.root, "prd", self.root / "docs/prd/PRD.md", kind="PRD",
            review_ref="EXECUTION/INTAKE_REVIEWS/R1-prd.json",
            review=self.review(), write=True)
        self.assertEqual(build_source_index.check(
            self.root, "prd", self.root / "docs/prd/PRD.md"), [])
        self.root.joinpath("docs/prd/PRD.md").write_text(
            "# Demo PRD\n\n## Orders\n- The system MUST list all orders.\n",
            encoding="utf-8")
        errors = build_source_index.check(
            self.root, "prd", self.root / "docs/prd/PRD.md")
        self.assertTrue(any("SOURCE_INDEX_STALE" in e for e in errors), errors)

    def test_source_index_carries_the_full_plan_ledger(self) -> None:
        doc = build_source_index.build(
            self.root,
            "prd",
            self.root / "docs/prd/PRD.md",
            kind="PRD",
            review_ref="EXECUTION/INTAKE_REVIEWS/R1-prd.json",
            review=self.review(),
            write=True,
        )
        self.assertTrue(doc["source_path"].endswith("docs/prd/PRD.md"))
        self.assertGreater(doc["source_lines"], 0)
        self.assertTrue(doc["block_parser"])
        self.assertEqual(doc["kind"], "PRD")
        self.assertTrue(doc["blocks"])
        first = doc["blocks"][0]
        self.assertIsInstance(first["line_start"], int)
        self.assertIsInstance(first["line_end"], int)
        self.assertIn(first["disposition"], {"STATEMENT", "EXCLUDED"})
        self.assertTrue(doc["statements"][0]["text_span"])
        view = build_source_index.plan_view(doc)
        self.assertEqual(view["kind"], "PRD_INDEX")
        self.assertEqual(view["prd"]["path"], doc["source_path"])
        self.assertEqual(view["prd"]["digest"], doc["source_digest"])
        self.assertEqual(view["blocks"][0]["block_id"], doc["blocks"][0]["block_id"])
        self.assertEqual(view["blocks"][0]["text_sha256"], doc["blocks"][0]["digest"])
        self.assertEqual(view["statements"], doc["statements"])

    def test_build_source_index_rejects_missing_source(self) -> None:
        with self.assertRaises(ValueError):
            build_source_index.build(
                self.root,
                "prd",
                self.root / "docs/prd/MISSING.md",
                kind="PRD",
                review_ref="EXECUTION/INTAKE_REVIEWS/R1-prd.json",
                review=self.review(),
            )

    def test_source_registry_v6_synthesizes_from_source_index(self) -> None:
        build_source_index.build(
            self.root, "prd", self.root / "docs/prd/PRD.md", kind="PRD",
            review_ref="EXECUTION/INTAKE_REVIEWS/R1-prd.json",
            review=self.valid_review("prd", self.root / "docs/prd/PRD.md"), write=True,
        )
        registry = source_registry_v6.synthesize(self.root)
        self.assertEqual(registry["schema_version"], "6.0")
        self.assertEqual(registry["mode"], "PRD_ONLY")
        self.assertEqual(registry["sources"][0]["id"], "prd")
        self.assertEqual(source_registry_v6.validate(self.root, registry), [])

    def test_source_registry_v6_synthesizes_dual_from_two_indexes(self) -> None:
        (self.root / "docs/td").mkdir(parents=True)
        (self.root / "docs/td/TECH_DESIGN.md").write_text(
            "# Demo TD\n\n- The system MUST persist orders.\n", encoding="utf-8")
        build_source_index.build(
            self.root, "product", self.root / "docs/prd/PRD.md", kind="PRD",
            review_ref="EXECUTION/INTAKE_REVIEWS/R1-product.json",
            review=self.valid_review("product", self.root / "docs/prd/PRD.md"), write=True,
        )
        build_source_index.build(
            self.root, "system", self.root / "docs/td/TECH_DESIGN.md", kind="TECH_DESIGN",
            review_ref="EXECUTION/INTAKE_REVIEWS/R1-system.json",
            review=self.valid_review("system", self.root / "docs/td/TECH_DESIGN.md",
                                     "TECH_DESIGN"), write=True,
        )
        registry = source_registry_v6.synthesize(self.root)
        self.assertEqual(registry["mode"], "DUAL")
        self.assertEqual({s["kind"] for s in registry["sources"]}, {"PRD", "TECH_DESIGN"})
        self.assertEqual(registry["dimensions"]["product"]["source"], "product")
        self.assertEqual(registry["dimensions"]["system"]["source"], "system")
        self.assertEqual(source_registry_v6.validate(self.root, registry), [])

    def test_derivation_and_bindings_read_the_canonical_index(self) -> None:
        doc = build_source_index.build(
            self.root, "product", self.root / "docs/prd/PRD.md", kind="PRD",
            review_ref="EXECUTION/INTAKE_REVIEWS/R1-product.json",
            review=self.review(), write=True,
        )
        self.assertEqual(derivation.prd_index_digest(self.root),
                         "sha256:" + __import__("hashlib").sha256(
                             build_source_index.index_path(self.root, "product").read_bytes()
                         ).hexdigest())
        self.assertEqual(
            [s["statement_id"] for s in derivation.prd_document(self.root)["statements"]],
            [s["statement_id"] for s in doc["statements"]],
        )
        prd = build_source_bindings._ledger(
            self.root, "PRD", "EXECUTION/PRD_INDEX.json")
        self.assertEqual(len(prd["statements"]), len(doc["statements"]))

    def test_source_conversion_receipt_binds_original_and_output(self) -> None:
        original = self.root / "docs/prd/source.pdf"
        original.write_bytes(b"%PDF-1.7 fixture")
        output = self.root / "docs/prd/normalized.md"
        output.write_text("# Normalized\n\n- The system MUST list orders.\n", encoding="utf-8")
        doc = source_conversion.build(
            self.root, "prd", original, output,
            converter="host-doc-adapter", converter_version="1.0",
            locator_map=[{"normalized_line": 3, "original_page": 1,
                          "original_line": 12, "heading": "Orders"}],
        )
        self.assertEqual(source_conversion.validate(self.root, doc), [])
        target = source_conversion.write(self.root, doc)
        self.assertEqual(source_conversion.validate(
            self.root, json.loads(target.read_text(encoding="utf-8"))), [])
        output.write_text("# Changed\n", encoding="utf-8")
        errors = source_conversion.validate(
            self.root, json.loads(target.read_text(encoding="utf-8")))
        self.assertIn("SOURCE_CONVERSION_OUTPUT_DRIFT", errors)
        with self.assertRaises(ValueError):
            source_conversion.build(
                self.root, "prd", original, self.root / "docs/prd/direct.pdf",
                converter="host", converter_version="1", locator_map=[])
        with self.assertRaises(ValueError):
            build_source_index.build(
                self.root, "raw", original, kind="PRD",
                review_ref="R1-raw", review=self.review())

    def test_intake_round_is_admitted_only_with_matching_reviews(self) -> None:
        build_source_index.build(
            self.root, "prd", self.root / "docs/prd/PRD.md", kind="PRD",
            review_ref="EXECUTION/INTAKE_REVIEWS/R1-prd.json",
            review=self.valid_review("prd", self.root / "docs/prd/PRD.md"), write=True,
        )
        (self.root / "EXECUTION/SOURCE_REGISTRY.json").write_text(
            json.dumps(source_registry_v6.synthesize(self.root), ensure_ascii=False),
            encoding="utf-8")
        with self.assertRaises(ValueError):
            intake_rounds.build_review(
                self.root, "R1", "prd", reviewer="self", review_mode="SELF_REVIEW",
                verdict="PASS")
        review = intake_rounds.build_review(
            self.root, "R1", "prd", reviewer="reviewer-a",
            review_mode="INDEPENDENT_AGENT", verdict="PASS")
        self.assertEqual(intake_rounds.validate_review(self.root, review), [])
        intake_rounds.write_review(self.root, review)
        round_doc = intake_rounds.build_round(self.root, "R1")
        self.assertEqual(round_doc["status"], "ADMITTED")
        self.assertEqual(intake_rounds.validate_round(self.root, round_doc), [])
        intake_rounds.write_round(self.root, round_doc)
        registry = json.loads((self.root / "EXECUTION/SOURCE_REGISTRY.json").read_text())
        self.assertEqual(registry["current_round"], "R1")
        (self.root / "EXECUTION/SOURCE_INDEX/prd.json").write_text(
            "{}\n", encoding="utf-8")
        errors = intake_rounds.validate_round(self.root, round_doc)
        self.assertTrue(any("INTAKE_ROUND_STALE" in e or "INTAKE_SOURCE_INDEX" in e
                            for e in errors), errors)

    def test_source_conflict_requires_a_resolved_winner(self) -> None:
        (self.root / "docs/td").mkdir(parents=True)
        (self.root / "docs/td/TECH_DESIGN.md").write_text(
            "# TD\n\n- The system MUST persist orders.\n", encoding="utf-8")
        build_source_index.build(
            self.root, "product", self.root / "docs/prd/PRD.md", kind="PRD",
            review_ref="R1-product",
            review=self.valid_review("product", self.root / "docs/prd/PRD.md"),
            write=True)
        build_source_index.build(
            self.root, "system", self.root / "docs/td/TECH_DESIGN.md",
            kind="TECH_DESIGN", review_ref="R1-system",
            review=self.valid_review("system", self.root / "docs/td/TECH_DESIGN.md",
                                     "TECH_DESIGN"), write=True)
        (self.root / "EXECUTION/SOURCE_REGISTRY.json").write_text(
            json.dumps(source_registry_v6.synthesize(self.root), ensure_ascii=False),
            encoding="utf-8")
        opened = source_conflicts.add(
            self.root, "C1", ["product", "system"], "retention",
            winner="product", resolution="retain", owner="owner",
            adjudicator="adjudicator", status="OPEN")
        self.assertEqual(opened["status"], "OPEN")
        registry = json.loads((self.root / "EXECUTION/SOURCE_REGISTRY.json").read_text())
        self.assertTrue(any("SOURCE_CONFLICT_OPEN" in e
                            for e in source_registry_v6.validate(self.root, registry)))
        row = source_conflicts.resolve(
            self.root, "C1", winner="product", resolution="retain",
            owner="owner", adjudicator="adjudicator")
        self.assertEqual(row["status"], "RESOLVED")
        registry = json.loads((self.root / "EXECUTION/SOURCE_REGISTRY.json").read_text())
        self.assertEqual(source_registry_v6.validate(self.root, registry), [])

    def test_drafts_block_plan_and_require_review_before_promotion(self) -> None:
        build_source_index.build(
            self.root, "prd", self.root / "docs/prd/PRD.md", kind="PRD",
            review_ref="R1-prd", review=self.review(), write=True)
        self.assertEqual(build_drafts.init(self.root)["result"], "WRITTEN")
        self.assertTrue(any("PLAN_DRAFT_REJECTED" in e
                            for e in build_drafts.draft_errors(self.root)))
        _, errors = build_plan.build(self.root)
        self.assertTrue(any("PLAN_DRAFT_REJECTED" in e for e in errors), errors)
        draft_id = "plan-decisions"
        path = build_drafts.draft_path(self.root, draft_id)
        draft = json.loads(path.read_text(encoding="utf-8"))
        draft["placeholders"] = []
        draft["payload"]["markdown"] = "# Plan decisions\n\n- Use one queue.\n"
        path.write_text(json.dumps(draft), encoding="utf-8")
        missing = json.loads((self.root / draft["missing_inputs_ref"]).read_text())
        missing["missing"] = []
        missing["placeholders"] = []
        (self.root / draft["missing_inputs_ref"]).write_text(json.dumps(missing))
        with self.assertRaises(ValueError):
            build_drafts.promote(self.root, draft_id)
        review = build_drafts.review(
            self.root, draft_id, reviewer="reviewer-b",
            review_mode="INDEPENDENT_AGENT", verdict="PASS")
        build_drafts.write_review(self.root, review)
        promoted = build_drafts.promote(self.root, draft_id)
        self.assertEqual(promoted["result"], "PROMOTED")
        self.assertTrue((self.root / "PLAN_DECISIONS.md").is_file())
        draft["payload"]["markdown"] = "changed after review\n"
        path.write_text(json.dumps(draft), encoding="utf-8")
        with self.assertRaises(ValueError) as ctx:
            build_drafts.promote(self.root, draft_id)
        self.assertIn("SEMANTIC_REVIEW_STALE", str(ctx.exception))

    def test_full_chain_from_three_sources(self) -> None:
        import verify_skill as v
        root = Path(tempfile.mkdtemp(prefix="full-chain-")) / "pkg"
        v.write_source_package(root, "DUAL", source_index=True)
        (root / "docs/api").mkdir(parents=True)
        (root / "docs/api/API.md").write_text(
            "# API\n\n- The API MUST return orders.\n", encoding="utf-8")
        api_review = self.review()
        api_probe = build_source_index.build(
            root, "api", root / "docs/api/API.md", kind="API",
            review_ref="probe", review=api_review, write=False)
        api_review = dict(api_review)
        api_review["content_digest"] = build_source_index.content_digest(api_probe)
        build_source_index.build(
            root, "api", root / "docs/api/API.md", kind="API",
            review_ref="EXECUTION/INTAKE_REVIEWS/R1-api.json",
            review=api_review, write=True)
        api_index = build_source_index.index_path(root, "api")
        api_doc = json.loads(api_index.read_text(encoding="utf-8"))
        for api_statement in api_doc.get("statements") or []:
            api_statement.update({"task_id": "T00", "case_ids": ["AC-API-1"]})
        api_doc["review"]["content_digest"] = build_source_index.content_digest(api_doc)
        api_index.write_text(json.dumps(api_doc, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
        # PRD + TECH_DESIGN remain both PRESENT, so the reviewed binding ledger
        # stays required even when an API source makes the mode MULTI_SOURCE.
        (root / "EXECUTION/SOURCE_REGISTRY.json").write_text(
            json.dumps(source_registry_v6.synthesize(root), ensure_ascii=False),
            encoding="utf-8")
        v.admit_source_round(root)
        build_drafts.init(root)
        prd_doc = build_source_index.plan_view(
            build_source_index.resolve(root, "prd"), "PRD")
        mapping = json.loads((root / "construction/PLAN_MAPPING.json").read_text())
        mapping.update({"tdd_git_mode": "DIFF_GUARD", "source_round": 1,
                        "units": ["U-SMOKE"]})
        mapping.setdefault("acceptance", []).append({
            "acceptance_id": "AC-API-1", "case_id": "AC-API-1", "task_id": "T00",
            "layer": "TASK_FOCUSED", "command": "pnpm test api",
            "oracle": "API returns orders", "required_artifacts": ["junit"]})
        derivation_doc = derivation.draft(root, prd_doc, mapping)
        derivation_doc["status"] = "REVIEWED"
        derivation_doc["review"] = {"verdict": "PASS", "reviewer": "fixture-reviewer"}
        for index, row in enumerate(derivation_doc.get("obligations") or [], start=1):
            row.update({
                "rationale": "Reviewed source-backed obligation.",
                "actor": "customer", "object": "order",
                "readback": "orders visible", "oracle": "orders visible",
                "negative_na_reason": "fixture has no negative surface",
                "acceptance_ids": [f"A-T00-{index}"],
            })
        owners = []
        for source_path in sorted((root / "EXECUTION/SOURCE_INDEX").glob("*.json")):
            source_doc = json.loads(source_path.read_text())
            for statement in source_doc.get("statements") or []:
                owners.append({
                    "statement_id": statement.get("statement_id"),
                    "source_key": source_doc.get("source_id"),
                    "source_kind": source_doc.get("kind"),
                    "task_id": "T00", "rationale": "fixture owner decision",
                    "status": "REVIEWED",
                })
        payloads = {
            "model": {"files": {
                name: json.loads((root / "MODEL" / name).read_text())
                for name in build_drafts.MODEL_FILES}},
            "plan-mapping": mapping,
            "prd-derivation": derivation_doc,
            "semantic-owners": {
                "schema_version": "1.0", "status": "REVIEWED",
                "review": {"verdict": "PASS", "reviewer": "fixture-reviewer"},
                "plan_digest": "", "entries": owners},
            "plan-decisions": {"markdown": "# Plan decisions\n\n- Fixture decision.\n"},
        }
        for draft_id, payload in payloads.items():
            path = build_drafts.draft_path(root, draft_id)
            draft = json.loads(path.read_text())
            draft["payload"] = payload
            draft["placeholders"] = []
            path.write_text(json.dumps(draft), encoding="utf-8")
            missing = json.loads((root / draft["missing_inputs_ref"]).read_text())
            missing["missing"] = []
            missing["placeholders"] = []
            (root / draft["missing_inputs_ref"]).write_text(json.dumps(missing))
            review = build_drafts.review(
                root, draft_id, reviewer="fixture-reviewer",
                review_mode="INDEPENDENT_AGENT", verdict="PASS")
            build_drafts.write_review(root, review)
            build_drafts.promote(root, draft_id)
        self.assertEqual(build_drafts.draft_errors(root), [])
        plan_code, plan_out = v.run([str(v.CHECKS / "build_plan.py"), "--root", str(root), "--write"])
        pack_code, pack_out = v.run([str(v.CHECKS / "build_onepack.py"),
                                     "--root", str(root), "--write"])
        self.assertEqual((plan_code, pack_code), (0, 0), f"plan={plan_out}\npack={pack_out}")
        self.assertTrue((root / "EXECUTION/EVIDENCE_INDEX.json").is_file())
        state_doc = json.loads((root / "state/STATE.json").read_text())
        self.assertTrue(state_doc.get("next_legal_action"))
        pointer = json.loads((root / "SPEC_POINTER.json").read_text())
        self.assertTrue(pointer.get("spec_sha256"))
        verify_code, verify_out = v.run([str(v.CHECKS / "onepack.py"),
                                         "verify", "--root", str(root)])
        self.assertNotIn("PRD_MUST_NO_CASE", verify_out)
        self.assertNotIn("DOC_STATEMENT_UNACCEPTED", verify_out)
        effective = json.loads((root / "construction/effective-plan.json").read_text())
        self.assertEqual(effective.get("tdd_git_mode"), "DIFF_GUARD")
        self.assertEqual(effective.get("source_round"), 1)
        self.assertEqual(effective.get("units"), ["U-SMOKE"])
        gspec_code, gspec_out = v.run([str(v.CHECKS / "gspec.py"), "write", "--root", str(root)])
        self.assertEqual(gspec_code, 0, gspec_out)
        spec_gate = json.loads((root / "EXECUTION/GATES/SPEC.json").read_text())
        self.assertEqual(spec_gate.get("status"), "PASS")
        registry = source_registry_v6.load(root / "EXECUTION/SOURCE_REGISTRY.json", {})
        used = [int(p.stem[1:]) for p in (root / "EXECUTION/INTAKE_ROUNDS").glob("R*.json")
                if p.stem[1:].isdigit()]
        round_id = f"R{max(used or [0]) + 1}"
        for source in registry.get("sources") or []:
            if str(source.get("status") or "").upper() != "PRESENT":
                continue
            sid = str(source.get("id"))
            review = intake_rounds.build_review(
                root, round_id, sid, reviewer="fixture-reviewer",
                review_mode="INDEPENDENT_AGENT", verdict="PASS")
            intake_rounds.write_review(root, review)
        intake_rounds.write_round(root, intake_rounds.build_round(root, round_id))
        (root / "construction/effective-plan.json").unlink(missing_ok=True)
        plan_code, plan_out = v.run([str(v.CHECKS / "build_plan.py"), "--root", str(root), "--write"])
        pack_code, pack_out = v.run([str(v.CHECKS / "build_onepack.py"),
                                     "--root", str(root), "--write"])
        self.assertEqual((plan_code, pack_code), (0, 0), f"plan={plan_out}\npack={pack_out}")
        spec_gate = json.loads((root / "EXECUTION/GATES/SPEC.json").read_text())
        self.assertEqual(spec_gate.get("status"), "PASS", spec_gate)
        self.assertIsNone(gspec.legal_problem(root))
        import onepack
        spec_path = root / "EXECUTION/GATES/SPEC.json"
        spec_bytes = spec_path.read_bytes()
        spec_path.unlink()
        self.assertEqual(gspec.legal_problem(root), "GSPEC_MISSING")
        self.assertEqual(onepack.OnePack(root).legal_gate("START_00"), "GSPEC_MISSING")
        spec_path.write_bytes(spec_bytes)
        index_path = root / "EXECUTION/SOURCE_INDEX/prd.json"
        index_bytes = index_path.read_bytes()
        index_path.write_bytes(index_bytes + b"\n")
        self.assertEqual(gspec.legal_problem(root), "GSPEC_STALE")
        self.assertEqual(onepack.OnePack(root).legal_gate("START_00"), "GSPEC_STALE")
        index_path.write_bytes(index_bytes)
        self.assertIsNone(gspec.legal_problem(root))
        gate_doc = json.loads(spec_path.read_text())
        gate_doc["status"] = "SKIP"
        spec_path.write_text(json.dumps(gate_doc))
        self.assertEqual(gspec.legal_problem(root), "GSPEC_BYPASS")
        spec_path.write_bytes(spec_bytes)
        self.assertIsNone(gspec.legal_problem(root))
        graph = json.loads((root / "DOCUMENT_GRAPH.json").read_text())
        self.assertTrue(graph["source_versions"])
        self.assertTrue(all(row.get("version") for row in graph["source_versions"].values()))
        effective_path = root / "construction/effective-plan.json"
        effective_bytes = effective_path.read_bytes()
        effective_doc = json.loads(effective_bytes)
        effective_doc["plan_digest"] = "sha256:plan-changed"
        effective_path.write_text(json.dumps(effective_doc))
        self.assertEqual(gspec.legal_problem(root), "GSPEC_STALE")
        effective_path.write_bytes(effective_bytes)
        self.assertIsNone(gspec.legal_problem(root))
        current_round = json.loads(
            (root / "EXECUTION/SOURCE_REGISTRY.json").read_text()).get("current_round")
        round_path = root / "EXECUTION/INTAKE_ROUNDS" / f"{current_round}.json"
        round_bytes = round_path.read_bytes()
        round_doc = json.loads(round_bytes)
        round_doc["status"] = "REJECTED"
        round_path.write_bytes(json.dumps(round_doc).encode())
        self.assertIn("GSPEC_ROUND_NOT_ADMITTED",
                      {f["code"] for f in gspec.build(root)["findings"]})
        self.assertEqual(gspec.legal_problem(root), "GSPEC_STALE")
        round_path.write_bytes(round_bytes)
        index_path = root / "EXECUTION/SOURCE_INDEX/prd.json"
        index_bytes = index_path.read_bytes()
        index_doc = json.loads(index_bytes)
        index_doc["statements"][0]["classification"] = "UNREAD"
        index_path.write_bytes(json.dumps(index_doc).encode())
        self.assertIn("GSPEC_SOURCE_UNREAD",
                      {f["code"] for f in gspec.build(root)["findings"]})
        index_path.write_bytes(index_bytes)
        review_path = root / "EXECUTION/INTAKE_REVIEWS" / f"{current_round}-prd.json"
        review_bytes = review_path.read_bytes()
        review_doc = json.loads(review_bytes)
        review_doc["review_mode"] = "SELF_REVIEW"
        review_path.write_bytes(json.dumps(review_doc).encode())
        self.assertIn("GSPEC_SELF_REVIEW_FORBIDDEN",
                      {f["code"] for f in gspec.build(root)["findings"]})
        review_path.write_bytes(review_bytes)
        import evidence_check
        import host_evidence
        stale_record = {
            "evidence_id": "EV-STALE", "task_id": "T00", "case_id": "A-T00-1",
            "result": "FAIL", "source_tree": "tree", "run_id": "run",
            "command": "true", "expected": "", "observed": "", "artifacts": [],
            "plan_digest": "sha256:stale", "spec_digest": "sha256:stale",
            "evidence_origin": "BAD",
        }
        errors = evidence_check.validate_records([stale_record], root, strict=False)
        self.assertTrue(any("EVIDENCE_STALE plan_digest" in e for e in errors), errors)
        self.assertTrue(any("EVIDENCE_STALE spec_digest" in e for e in errors), errors)
        self.assertTrue(any("EVIDENCE_ORIGIN_INVALID" in e for e in errors), errors)
        captured = host_evidence.capture(root, "T00", "A-T00-1",
                                         "python3 -c \"print('ok')\"", [], "", "", 30)
        current_effective = json.loads((root / "construction/effective-plan.json").read_text())
        self.assertEqual(captured.get("plan_digest"), current_effective.get("plan_digest"))
        self.assertEqual(captured.get("spec_digest"), spec_gate.get("spec_digest"))
        self.assertIn(captured.get("evidence_origin"), {"FIXTURE", "SPEC_CHECK"})
        force_code, force_out = v.run([
            str(v.CHECKS / "finalize_package.py"), "--phase", "build",
            "--force-recompile", "--root", str(root)])
        self.assertEqual(force_code, 0, force_out)
        self.assertIn("WAITING_FOR_RECEIPTS", force_out)
        (root / "state").mkdir(exist_ok=True)
        (root / "state/RUN.json").write_text(
            json.dumps({"status": "ADMITTED"}), encoding="utf-8")
        blocked_code, blocked_out = v.run([
            str(v.CHECKS / "finalize_package.py"), "--phase", "build",
            "--force-recompile", "--root", str(root)])
        self.assertNotEqual(blocked_code, 0)
        self.assertIn("FORCE_RECOMPILE_EXECUTED", blocked_out)
        import onepack
        packet = onepack.OnePack(root).start_packet("START_00")
        status_code, status_out = v.run([str(v.CHECKS / "onepack.py"),
                                         "status", "--next", "--root", str(root)])
        self.assertEqual(status_code, 0)
        self.assertIn("next_legal_action", json.loads(status_out))
        self.assertEqual(packet["schema_version"], "1.0")
        self.assertEqual(packet["start_id"], "START_00")
        self.assertTrue(packet["task_ids"])
        self.assertTrue(packet["acceptance"])
        self.assertTrue(packet["packet_digest"].startswith("sha256:"))
        for schema in sorted((v.PKG / "SCHEMAS").glob("*.schema.json")):
            self.assertTrue((root / "SCHEMAS" / schema.name).is_file(), schema.name)
        import export_package
        export_package.write_control_manifest(root)
        self.assertEqual(export_package.check_control_manifest(root), [])
        manifest = (root / "CONTROL_MANIFEST.sha256").read_text()
        self.assertIn("EXECUTION/SOURCE_INDEX/api.json", manifest)
        self.assertIn("EXECUTION/SEMANTIC_OWNERS.json", manifest)
        verify_code, verify_out = v.run([str(v.CHECKS / "onepack.py"),
                                         "verify", "--root", str(root)])
        findings = json.loads(verify_out).get("findings") or []
        codes = {str(f.get("code") or "") for f in findings if isinstance(f, dict)}
        self.assertFalse(any(code.startswith((
            "PLAN_DRAFT", "SEMANTIC_REVIEW", "SEMANTIC_DRAFT",
            "PRD_DERIVATION", "PRD_INDEX", "SOURCE_", "PLAN_PRD",
            "TECH_DESIGN")) for code in codes), sorted(codes))
        self.assertEqual(verify_code, 1)  # fixture semantics still have product findings
        # M4: the round controller writes only its own ledger/state, records the
        # epoch, and refuses to exceed the declared round cap.
        (root / "state/RUN.json").unlink(missing_ok=True)
        import package_round
        first = package_round.run(root, write=True)
        self.assertEqual(first["round_id"], "R1")
        self.assertIn(first["result"], {"PASS", "PASS_WITH_LIMITATIONS", "FAIL"})
        ledger = json.loads((root / "EXECUTION/ROUND_LEDGER.json").read_text())
        self.assertEqual(package_round.validate_ledger(ledger), [])
        self.assertEqual(len(ledger["rounds"]), 1)
        self.assertTrue(ledger["rounds"][0]["epoch"]["plan_digest"])
        self.assertTrue(ledger["rounds"][0]["epoch"]["source_round_digest"])
        self.assertTrue(ledger["rounds"][0]["epoch"]["host_inventory_digest"].startswith("sha256:"))
        state = json.loads((root / "EXECUTION/ROUND_STATE.json").read_text())
        self.assertTrue(any(row.get("script") == "team_audit.py"
                            and "verify" in (row.get("args") or [])
                            for row in state.get("commands") or []))
        self.assertTrue((root / "EXECUTION/ROUND_STATE.json").is_file())
        round_files = sorted(p.name for p in (root / "EXECUTION").glob("*ROUND*.json"))
        self.assertEqual(round_files, ["ROUND_LEDGER.json", "ROUND_STATE.json"])
        import team_audit
        audit_state = json.loads((root / "EXECUTION/AUDIT_STATE.json").read_text())
        audit_state["prepared_at"] = "2000-01-01T00:00:00+00:00"
        (root / "EXECUTION/AUDIT_STATE.json").write_text(json.dumps(audit_state))
        timeouts = team_audit.role_wait_timeout(root, 1)
        self.assertTrue(any(t.get("code") == "ROLE_TIMEOUT" and t.get("roles")
                            for t in timeouts), timeouts)
        wait_code, wait_out = v.run([str(v.CHECKS / "team_audit.py"), "wait",
                                     "--max-seconds", "1", "--root", str(root)])
        self.assertNotEqual(wait_code, 0)
        self.assertIn("ROLE_TIMEOUT", wait_out)
        (root / "construction/ROUND_POLICY.json").write_text(
            json.dumps({"max_rounds": 1, "max_attempts_per_finding": 2,
                        "max_role_wait_seconds": 300}), encoding="utf-8")
        with self.assertRaises(ValueError):
            package_round.run(root, write=True)

    def test_round_ledger_rejects_duplicates_open_pass_and_bad_policy(self) -> None:
        import package_round
        epoch = {"plan_digest": "sha256:p", "source_round_digest": "sha256:s",
                 "host_inventory_digest": "UNKNOWN", "evidence_origin": "UNKNOWN"}
        base = {"round_id": "R1", "epoch": epoch, "inputs": {}, "outputs": {},
                "findings": [], "result": "PASS", "next_round": None}
        policy = {"max_rounds": 3, "max_attempts_per_finding": 2,
                  "max_role_wait_seconds": 300}
        self.assertEqual(package_round.validate_ledger(
            {"schema_version": "1.0", "policy": policy, "rounds": [base]}), [])
        duplicate = dict(base)
        self.assertTrue(any("ROUND_ID_INVALID" in e for e in package_round.validate_ledger(
            {"schema_version": "1.0", "policy": policy, "rounds": [base, duplicate]})))
        opened = dict(base, findings=[{"finding_id": "R1-F001", "severity": "P1",
                                        "code": "X", "owner": "package", "status": "OPEN"}])
        self.assertTrue(any("ROUND_PASS_OPEN_FINDING" in e for e in package_round.validate_ledger(
            {"schema_version": "1.0", "policy": policy, "rounds": [opened]})))
        bad_policy = dict(policy, max_rounds=0)
        self.assertTrue(any("ROUND_POLICY_INVALID" in e for e in package_round.validate_ledger(
            {"schema_version": "1.0", "policy": bad_policy, "rounds": [base]})))

    def test_replay_receipt_binds_plan_and_rewind(self) -> None:
        import onepack
        root = self.root
        (root / "construction").mkdir(parents=True, exist_ok=True)
        (root / "EXECUTION").mkdir(parents=True, exist_ok=True)
        (root / "construction/effective-plan.json").write_text(json.dumps({
            "schema": "ONEPACK", "compiler": {"generated_by": "build_plan.py"},
            "plan_digest": "sha256:plan",
            "starts": [{"start_id": "START_00"}, {"start_id": "START_01"}]}))
        (root / "EXECUTION/GATES").mkdir(parents=True, exist_ok=True)
        (root / "EXECUTION/GATES/SPEC.json").write_text(json.dumps({
            "spec_digest": "sha256:spec"}))
        (root / "EXECUTION/PLAN_MIGRATION.json").write_text(json.dumps({
            "replay_required": True, "rewind_to_start": "START_01",
            "spec_change_ref": "docs/prd/PRD.md#L10"}))
        op = onepack.OnePack(root)
        self.assertEqual(op.replay_problem(), "REPLAY_REQUIRED")
        replay_cmd = [sys.executable, "-I", str(CHECKS / "onepack.py"), "replay",
                      "--root", str(root), "--write"]
        self.assertNotEqual(subprocess.run(replay_cmd, text=True, capture_output=True).returncode, 0)
        self.assertIn("REPLAY_CONFIRMATION_REQUIRED",
                      subprocess.run(replay_cmd, text=True, capture_output=True).stdout)
        replay = {"status": "COMPLETED", "rewind_to_start": "START_01",
                  "plan_digest": "sha256:plan", "spec_digest": "sha256:spec"}
        (root / "EXECUTION/REPLAY.json").write_text(json.dumps(replay))
        self.assertIsNone(op.replay_problem())
        replay["rewind_to_start"] = "START_00"
        (root / "EXECUTION/REPLAY.json").write_text(json.dumps(replay))
        self.assertEqual(op.replay_problem(), "REWIND_INVALID")
        replay["rewind_to_start"] = "START_01"
        replay["plan_digest"] = "sha256:old"
        (root / "EXECUTION/REPLAY.json").write_text(json.dumps(replay))
        self.assertEqual(op.replay_problem(), "REPLAY_REQUIRED")
        (root / "EXECUTION/EVIDENCE_INDEX.json").write_text(json.dumps(
            {"records": [{"evidence_id": "EV-OLD", "case_id": "A-1"}]}))
        proc = subprocess.run([sys.executable, "-I", str(CHECKS / "onepack.py"), "replay",
                               "--root", str(root), "--write", "--confirm-rewind"],
                              text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        replay_doc = json.loads((root / "EXECUTION/REPLAY.json").read_text())
        self.assertTrue((root / replay_doc["evidence_archive"]).is_file())
        self.assertIsNone(op.replay_problem())

    def test_tdd_diff_guard_rejects_source_before_red_and_out_of_scope(self) -> None:
        import onepack
        root = self.root
        (root / "construction").mkdir(parents=True, exist_ok=True)
        (root / "construction/effective-plan.json").write_text(
            json.dumps({"tdd_git_mode": "DIFF_GUARD"}))
        op = onepack.OnePack(root)
        task_run = {"baseline": {"head": "H", "worktree": []}}
        plan_task = {"write_paths": ["src/"], "test_paths": ["tests/"]}
        manifest = {"head": "H", "worktree": [
            {"path": "src/a.py", "digest": "sha256:a"},
            {"path": "tests/t.py", "digest": "sha256:t"}]}
        op.candidate_manifest = lambda: manifest
        self.assertEqual(op._tdd_diff_problem(task_run, "red", plan_task, ["tests/t.py"]),
                         "TDD_RED_SOURCE_BEFORE_TEST: src/a.py")
        manifest = {"head": "H", "worktree": [
            {"path": "tests/t.py", "digest": "sha256:t"}]}
        self.assertIsNone(op._tdd_diff_problem(task_run, "red", plan_task, ["tests/t.py"]))
        manifest = {"head": "H", "worktree": [
            {"path": "src/a.py", "digest": "sha256:a"},
            {"path": "tests/t.py", "digest": "sha256:t"}]}
        self.assertIsNone(op._tdd_diff_problem(task_run, "green", plan_task, ["tests/t.py"]))
        manifest = {"head": "H", "worktree": [
            {"path": "other/a.py", "digest": "sha256:a"}]}
        self.assertEqual(op._tdd_diff_problem(task_run, "green", plan_task, ["tests/t.py"]),
                         "TDD_GREEN_OUT_OF_SCOPE: other/a.py")
        manifest = {"head": "H", "worktree": [
            {"path": "tests/t.py", "digest": "sha256:t"}]}
        self.assertEqual(op._tdd_diff_problem(task_run, "green", plan_task, ["tests/t.py"]),
                         "TDD_GREEN_NO_SOURCE_CHANGE")
        manifest = {"head": "H", "worktree": [
            {"path": "src/a.py", "digest": "sha256:a"}]}
        (root / "construction/effective-plan.json").write_text("{}")
        self.assertEqual(op._tdd_diff_problem(task_run, "red", plan_task, ["tests/t.py"]),
                         "TDD_RED_SOURCE_BEFORE_TEST: src/a.py")
        (root / "construction/effective-plan.json").write_text(
            json.dumps({"tdd_git_mode": "DIFF_GUARD"}))
        manifest = {"head": "H", "worktree": [
            {"path": "tests/t.py", "digest": "sha256:t"}]}
        self.assertIsNone(op._tdd_diff_problem(task_run, "baseline", plan_task, ["tests/t.py"]))
        manifest = {"head": "H", "worktree": [
            {"path": "src/a.py", "digest": "sha256:a"}]}
        self.assertEqual(op._tdd_diff_problem(task_run, "baseline", plan_task, ["tests/t.py"]),
                         "TDD_BASELINE_SOURCE_CHANGED: src/a.py")

    def test_legacy_builder_write_is_rejected_for_v6_source_index(self) -> None:
        root = self.root
        (root / "EXECUTION/SOURCE_INDEX").mkdir(parents=True, exist_ok=True)
        proc = subprocess.run([sys.executable, "-I", str(CHECKS / "build_prd_index.py"),
                               "--root", str(root), "--write"],
                              text=True, capture_output=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("LEGACY_BUILDER_READ_ONLY", proc.stdout)

    def test_claims_view_owns_and_binds_leaves(self) -> None:
        import onepack
        root = self.root
        (root / "construction").mkdir(parents=True, exist_ok=True)
        (root / "EXECUTION").mkdir(parents=True, exist_ok=True)
        gates = [
            {"acceptance_id": "A-T1-1", "task_id": "T1", "statement_id": "S1"},
            {"acceptance_id": "A-T1-2", "task_ids": ["T1"], "source_key": "prd"},
        ]
        plan_path = root / "construction/effective-plan.json"
        plan_path.write_text(json.dumps({"plan_digest": "sha256:plan", "acceptance": gates}))
        claims = onepack.OnePack(root).claims_view()
        self.assertEqual(claims["result"], "PASS", claims["findings"])
        self.assertEqual(sorted(row["gate_id"] for row in claims["claims"]),
                         ["A-T1-1", "A-T1-2"])
        for mutation, code in (
                (lambda g: g.append(dict(g[0])), "CLAIM_DUPLICATE"),
                (lambda g: g[0].pop("task_id"), "CLAIM_UNOWNED"),
                (lambda g: [row.pop(key, None) for row in g
                            for key in ("statement_id", "source_key", "covers",
                                        "behavior_id", "behaviors",
                                        "source_requirement_ids", "derivation_ids")],
                 "CLAIM_UNBOUND")):
            doc = json.loads(plan_path.read_text())
            mutation(doc["acceptance"])
            plan_path.write_text(json.dumps(doc))
            codes = {f["code"] for f in onepack.OnePack(root).claims_view()["findings"]}
            self.assertIn(code, codes)
        plan_path.write_text(json.dumps({"plan_digest": "sha256:plan", "acceptance": gates}))
        evidence = {"records": [
            {"evidence_id": "EV-1", "case_id": "A-T1-1", "plan_digest": "sha256:old"},
            {"evidence_id": "EV-2", "case_id": "A-T1-1", "plan_digest": "sha256:plan"},
            {"evidence_id": "EV-2", "case_id": "A-T1-2", "plan_digest": "sha256:plan"},
        ]}
        (root / "EXECUTION/EVIDENCE_INDEX.json").write_text(json.dumps(evidence))
        codes = {f["code"] for f in onepack.OnePack(root).claims_view()["findings"]}
        self.assertIn("CLAIM_STALE", codes)
        self.assertIn("CLAIM_EVIDENCE_REUSED", codes)
        proc = subprocess.run(
            [sys.executable, "-I", str(CHECKS / "onepack.py"), "status", "--claims",
             "--root", str(root)], text=True, capture_output=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("CLAIM_STALE", proc.stdout)

    def test_source_registry_v6_rejects_present_without_digest(self) -> None:
        registry = source_registry_v6.synthesize(self.root)
        registry["sources"][0]["digest"] = ""
        errors = source_registry_v6.validate(self.root, registry)
        self.assertTrue(any("SOURCE_DIGEST_INVALID" in e for e in errors), errors)

    def test_source_registry_v6_rejects_duplicate_active_kind(self) -> None:
        registry = source_registry_v6.synthesize(self.root)
        duplicate = dict(registry["sources"][0])
        duplicate["id"] = "prd2"
        duplicate["path"] = "docs/prd/PRD.md"
        duplicate["digest"] = registry["sources"][0]["digest"]
        registry["sources"].append(duplicate)
        errors = source_registry_v6.validate(self.root, registry)
        self.assertTrue(any("SOURCE_MULTI_ACTIVE" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
