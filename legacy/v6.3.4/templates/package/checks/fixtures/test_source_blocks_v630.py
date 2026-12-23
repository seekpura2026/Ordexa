#!/usr/bin/env python3
"""Regression tests for source-block fidelity and registry mode changes."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
CHECKS = HERE.parents[1]
sys.path.insert(0, str(CHECKS))
import build_prd_index
import build_source_index
import intake_rounds
import path_safety
import source_registry_v6

PRD = """# 课程预约 PRD

状态：AUDIT_FIXTURE

## 角色

| 角色 | 职责 | 约束 |
|---|---|---|
| Member | 查看课表 | 只能操作自己的预约 |
| Coach | 查看名单 | 只能操作自己的课程 |

## 规则

- MUST-01 会员只能预约未来开课。
- MUST-02 同一会员不能重复预约。

```text
code fence is not a requirement
```

<!-- html comment is not a requirement -->

---

参见附录 A。
"""


def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


class BlockFidelityTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        write(self.root, "docs/PRD.md", PRD)

    def test_excluded_blocks_keep_parser_semantics(self):
        doc = build_prd_index.build(self.root, self.root / "docs/PRD.md")
        blocks = [build_source_index._block_view(b) for b in doc["blocks"]]
        excluded = [b for b in blocks if b["disposition"] == "EXCLUDED"]
        self.assertTrue(excluded)
        for block in excluded:
            self.assertNotIn("class", block)
            self.assertNotIn("obligation_count", block)
        problems = build_prd_index.ledger_problems(
            PRD, "docs/PRD.md", blocks, doc["statements"], doc.get("schema_version"))
        self.assertEqual(problems, [])

    def test_role_table_keeps_subject_column(self):
        doc = build_prd_index.build(self.root, self.root / "docs/PRD.md")
        texts = [str(s.get("text") or "") for s in doc["statements"]]
        self.assertTrue(any("Member" in t and "查看课表" in t for t in texts), texts)
        self.assertTrue(any("Coach" in t and "查看名单" in t for t in texts), texts)

    def test_two_column_role_table_keeps_subject(self):
        text = ("# 预约\n\n| 角色 | 职责 |\n|---|---|\n"
                "| 会员 | 必须能预约课程。 |\n| 教练 | 必须能查看名单。 |\n")
        path = write(self.root, "docs/PRD2.md", text)
        doc = build_prd_index.build(self.root, path)
        texts = [str(s.get("text") or "") for s in doc["statements"]]
        self.assertTrue(any("会员" in t and "必须能预约课程" in t for t in texts), texts)
        self.assertTrue(any("教练" in t and "必须能查看名单" in t for t in texts), texts)

    def test_three_column_subject_table_keeps_subject(self):
        text = ("# 积分\n\n| 成员 | 级别 | 需求 |\n|---|---|---|\n"
                "| 会员 | 金卡 | 必须能查看积分。 |\n")
        path = write(self.root, "docs/PRD3.md", text)
        doc = build_prd_index.build(self.root, path)
        texts = [str(s.get("text") or "") for s in doc["statements"]]
        self.assertTrue(any("会员" in t and "金卡" in t and "必须能查看积分" in t
                            for t in texts), texts)

    def test_numeric_business_table_is_not_reference_only(self):
        text = ("# 价格\n\n| 等级 | 价格 |\n|---|---|\n| 1 | 100 |\n| 2 | 200 |\n")
        path = write(self.root, "docs/PRD4.md", text)
        doc = build_prd_index.build(self.root, path)
        texts = [str(s.get("text") or "") for s in doc["statements"]]
        self.assertTrue(any("1" in t and "100" in t for t in texts), texts)
        self.assertTrue(any("2" in t and "200" in t for t in texts), texts)

    def test_table_cells_keep_escaped_and_code_pipes(self):
        text = ("# 语法\n\n| 规则 | 值 |\n|---|---|\n"
                "| 必须支持 | a\\|b 语法。 |\n| 必须支持 | `a|b` 语法。 |\n")
        path = write(self.root, "docs/PRD5.md", text)
        doc = build_prd_index.build(self.root, path)
        texts = [str(s.get("text") or "") for s in doc["statements"]]
        self.assertTrue(any("a\\|b" in t and "语法" in t for t in texts), texts)
        self.assertTrue(any("`a|b`" in t and "语法" in t for t in texts), texts)


class SafetyRegressionTests(unittest.TestCase):
    def test_symlink_output_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "pkg"
            root.mkdir()
            victim = Path(td) / "victim.txt"
            victim.write_text("safe\n", encoding="utf-8")
            link = root / "EXECUTION/out.json"
            link.parent.mkdir()
            link.symlink_to(victim)
            with self.assertRaises(ValueError):
                path_safety.write_text(root, link, "pwned\n")
            self.assertEqual(victim.read_text(encoding="utf-8"), "safe\n")

    def test_must_downgrade_requires_a_reviewed_decision(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = root / "docs/PRD.md"
            path.parent.mkdir()
            path.write_text("# P\n\n必须保留记录。\n", encoding="utf-8")
            doc = build_prd_index.build(root, path)
            sid = str(doc["statements"][0]["statement_id"])
            errors = build_prd_index.apply_assignments(
                doc["statements"], {"statements": {sid: {"class": "REFERENCE"}}})
            self.assertTrue(any("MUST downgrade" in e for e in errors), errors)
            errors = build_prd_index.apply_assignments(
                doc["statements"], {"statements": {sid: {
                    "class": "REFERENCE", "reason": "background appendix",
                    "owner": "reviewer-a"}}})
            self.assertEqual(errors, [])
            self.assertEqual(doc["statements"][0]["original_class"], "MUST")
            self.assertEqual(doc["statements"][0]["class_decision"]["owner"], "reviewer-a")

    def test_round_id_reuse_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "EXECUTION/INTAKE_ROUNDS/R1.json"
            target.parent.mkdir(parents=True)
            target.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                intake_rounds.build_round(root, "R1")
            self.assertIn("INTAKE_ROUND_ID_REUSED", str(ctx.exception))


class RegistryModeTests(unittest.TestCase):
    def test_mode_change_keeps_new_sourced_dimensions(self):
        old = {
            "mode": "PRD_ONLY",
            "sources": [{"id": "prd", "kind": "PRD", "status": "PRESENT"}],
            "dimensions": {
                "product": {"state": "SOURCED", "source": "prd"},
                "system": {"state": "DERIVED", "source": "prd"},
                "ux": {"state": "DERIVED", "source": "prd"},
                "release": {"state": "ABSENT", "source": "none"},
            },
        }
        new = {
            "mode": "DUAL",
            "sources": [{"id": "prd", "kind": "PRD", "status": "PRESENT"},
                        {"id": "tech_design", "kind": "TECH_DESIGN", "status": "PRESENT"}],
            "dimensions": {
                "product": {"state": "SOURCED", "source": "prd"},
                "system": {"state": "SOURCED", "source": "tech_design"},
                "ux": {"state": "DERIVED", "source": "prd"},
                "release": {"state": "ABSENT", "source": "none"},
            },
        }
        merged = source_registry_v6.merge_admitted(new, old)
        self.assertEqual(merged["dimensions"]["system"]["state"], "SOURCED")
        self.assertEqual(merged["dimensions"]["system"]["source"], "tech_design")


class CliErgonomicsTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        write(self.root, "docs/PRD.md", PRD)

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", str(CHECKS / "build_source_index.py"),
             "--root", str(self.root), *args],
            text=True, capture_output=True)

    def test_missing_review_file_is_json_not_traceback(self):
        proc = self.cli("--source-id", "prd", "--path", "docs/PRD.md", "--kind", "PRD",
                        "--review-ref", "review", "--review", "missing.json", "--write")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("SOURCE_REVIEW_FILE_MISSING", proc.stdout)
        self.assertNotIn("Traceback", proc.stderr)

    def test_review_template_and_assignments_template(self):
        proc = self.cli("--source-id", "prd", "--path", "docs/PRD.md", "--kind", "PRD",
                        "--print-review-template")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        review = json.loads(proc.stdout)
        self.assertEqual(set(review), {"reviewer", "review_mode", "verdict", "content_digest"})
        proc = self.cli("--source-id", "prd", "--path", "docs/PRD.md", "--kind", "PRD",
                        "--print-assignments")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["statements"])


if __name__ == "__main__":
    unittest.main()
