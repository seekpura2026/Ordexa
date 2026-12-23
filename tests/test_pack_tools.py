"""tools/check_pack.py: structure and basic evidence checks on a complete development pack."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "check_pack.py"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def valid_pack_json():
    return {
        "schema": "ordexa/l2@1",
        "kind": "suite",
        "outcome": "ran",
        "others_ok": True,
        "tokens": {"SC_0001": {"result": "passed"}},
    }


def build_pack(root):
    """Create a minimal pack that satisfies every required check and optional recommendation."""
    write(root / "README.md", "\n".join([
        "# 示例项目 · 完整开发包",
        "",
        "- 状态：State: DONE (profile DELIVERY)",
        "- 最终 HEAD：`abc1234`",
        "- 测试与评审：12 passed；评审来源 RV-0001",
        "- L2 结论：L2 独立重跑通过（已验签）",
        "- 复核命令：`python3 -m pytest`",
        "- 已知残余与限制：无",
        "",
    ]))
    write(root / "docs" / "README.md", "# 文档索引与基线\n\n基线提交与证据位置。\n")
    write(root / "docs" / "UI-UX规格.md", "# UI/UX 规格\n\n角色、逐页面规格与覆盖验算。\n")
    write(root / "docs" / "架构与工程合同.md", "# 架构与工程合同\n\n模块、数据模型与追踪矩阵。\n")
    write(root / "docs" / "独立审计报告.md", "# 独立审计报告\n\n正向核对、反向发现与残余风险。\n")
    write(root / "docs" / "整改与复验报告.md", "# 整改与复验报告\n\n整改提交与 L2 复验。\n")
    (root / "evidence").mkdir(parents=True, exist_ok=True)
    (root / "evidence" / "step-01-home.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    write(root / "evidence" / "axe-results.json",
          json.dumps({"summary": {"serious": 0, "critical": 0}, "scans": []}))
    write(root / "evidence" / "final-pytest.txt", "12 passed in 0.10s\n")
    write(root / "evidence" / "l2" / "suite-result.json", json.dumps(valid_pack_json()))
    write(root / "evidence" / "l2" / "suite-result.json.sig", "test-envelope-not-a-real-signature\n")
    write(root / "evidence" / "l2" / "VERIFY.md", "# L2 验证说明\n\n验证命令与结果摘要。\n")
    write(root / "e2e" / "test_core_journey.py", "def test_core_journey():\n    assert True\n")
    write(root / "input" / "PRD.md", "# PRD\n\n示例输入。\n")
    write(root / "export" / "pack.zip", "PK\x03\x04demo")


class CheckPackTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="check-pack-test-")
        self.pack = Path(self.tmp.name) / "pack"
        build_pack(self.pack)

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPT)] + list(args),
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def assert_fails(self, *fragments):
        done = self.run_tool(str(self.pack))
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("FAIL", done.stdout)
        self.assertIn("RESULT: FAIL", done.stdout)
        for fragment in fragments:
            self.assertIn(fragment, done.stdout)
        return done

    def test_minimal_valid_pack_passes_and_json_is_parseable(self):
        done = self.run_tool(str(self.pack))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("PASS", done.stdout)
        self.assertIn("RESULT: PASS", done.stdout)
        self.assertIn("0 FAIL", done.stdout)
        self.assertNotIn("\nFAIL ", done.stdout)
        self.assertIn("boundary", done.stdout)
        as_json = self.run_tool(str(self.pack), "--json")
        self.assertEqual(as_json.returncode, 0, as_json.stderr)
        data = json.loads(as_json.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["counts"]["fail"], 0)
        self.assertEqual(data["counts"]["warn"], 0)
        self.assertIn("boundary", data)
        self.assertTrue(data["results"])

    def test_missing_optional_inputs_warn_but_exit_zero(self):
        shutil.rmtree(self.pack / "input")
        shutil.rmtree(self.pack / "export")
        shutil.rmtree(self.pack / "e2e")
        done = self.run_tool(str(self.pack))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("WARN input", done.stdout)
        self.assertIn("WARN export", done.stdout)
        self.assertIn("WARN e2e", done.stdout)
        self.assertIn("RESULT: PASS", done.stdout)

    def test_missing_core_docs_fail(self):
        (self.pack / "docs" / "独立审计报告.md").unlink()
        self.assert_fails("independent audit report")
        (self.pack / "docs" / "UI-UX规格.md").unlink()
        self.assert_fails("UI-UX spec")
        shutil.rmtree(self.pack / "docs")
        self.assert_fails("missing docs/ directory")

    def test_empty_readme_and_empty_doc_fail(self):
        write(self.pack / "docs" / "架构与工程合同.md", "")
        self.assert_fails("core document is empty")
        write(self.pack / "README.md", "")
        self.assert_fails("README.md is empty")

    def test_readme_without_required_sections_fails(self):
        write(self.pack / "README.md", "# 示例\n\n只有标题。\n")
        self.assert_fails("missing required section keyword")

    def test_missing_axe_json_fails(self):
        (self.pack / "evidence" / "axe-results.json").unlink()
        self.assert_fails("no axe*.json")

    def test_axe_serious_or_critical_nonzero_fails(self):
        write(self.pack / "evidence" / "axe-results.json",
              json.dumps({"summary": {"serious": 1, "critical": 0}}))
        self.assert_fails("serious=1", "must be 0")

    def test_invalid_axe_json_fails(self):
        write(self.pack / "evidence" / "axe-results.json", "{not valid json")
        self.assert_fails("invalid JSON", "axe-results.json")

    def test_axe_results_as_scan_list_and_alternate_sig_name_pass(self):
        write(self.pack / "evidence" / "axe-results.json",
              json.dumps([{"violations": [{"impact": "moderate"}]}]))
        old = self.pack / "evidence" / "l2" / "suite-result.json.sig"
        old.rename(self.pack / "evidence" / "l2" / "suite-result.sig")
        done = self.run_tool(str(self.pack))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("signed result pair", done.stdout)

    def test_missing_or_empty_png_fails(self):
        png = self.pack / "evidence" / "step-01-home.png"
        png.write_bytes(b"")
        self.assert_fails("empty")
        png.unlink()
        self.assert_fails("no *.png")

    def test_empty_test_output_fails(self):
        write(self.pack / "evidence" / "final-pytest.txt", "")
        self.assert_fails("test output")

    def test_missing_l2_sig_fails(self):
        (self.pack / "evidence" / "l2" / "suite-result.json.sig").unlink()
        self.assert_fails("sig")

    def test_empty_l2_sig_fails(self):
        write(self.pack / "evidence" / "l2" / "suite-result.json.sig", "")
        self.assert_fails("empty .sig")

    def test_invalid_l2_json_fails(self):
        write(self.pack / "evidence" / "l2" / "suite-result.json", "{broken")
        self.assert_fails("invalid JSON", "suite-result.json")

    def test_l2_exceptional_outcome_is_warning_only(self):
        write(self.pack / "evidence" / "l2" / "suite-result.json",
              json.dumps({"kind": "suite", "outcome": "error"}))
        done = self.run_tool(str(self.pack))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("WARN evidence-l2", done.stdout)
        self.assertIn("outcome is 'error'", done.stdout)

    def test_missing_verify_md_fails(self):
        (self.pack / "evidence" / "l2" / "VERIFY.md").unlink()
        self.assert_fails("VERIFY.md")

    def test_residual_placeholders_fail_but_jinja_is_ignored(self):
        write(self.pack / "docs" / "架构与工程合同.md",
              "# 架构\n\n模板示例 `<a href=\"{{ request.path }}\">x</a>` 不是占位符。\n")
        done = self.run_tool(str(self.pack))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        write(self.pack / "docs" / "架构与工程合同.md",
              "# 架构\n\n{{HEAD}}\nTODO: 填充\n")
        self.assert_fails("placeholder", "{{...}}", "TODO")
        write(self.pack / "docs" / "README.md", "# 索引\n\n<fill in baseline>\n")
        self.assert_fails("<fill")

    def test_missing_or_non_directory_path_is_a_clear_error(self):
        missing = Path(self.tmp.name) / "does-not-exist"
        done = self.run_tool(str(missing))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("not found", done.stderr)
        as_json = self.run_tool(str(missing), "--json")
        self.assertNotEqual(as_json.returncode, 0)
        self.assertFalse(json.loads(as_json.stdout)["ok"])
        not_dir = Path(self.tmp.name) / "file.txt"
        not_dir.write_text("x", encoding="utf-8")
        done = self.run_tool(str(not_dir))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("not a directory", done.stderr)

    def test_failure_json_report_is_parseable(self):
        (self.pack / "evidence" / "l2" / "suite-result.json.sig").unlink()
        done = self.run_tool(str(self.pack), "--json")
        self.assertEqual(done.returncode, 1, done.stderr)
        data = json.loads(done.stdout)
        self.assertFalse(data["ok"])
        self.assertGreaterEqual(data["counts"]["fail"], 1)
        self.assertTrue(any(item["level"] == "FAIL" for item in data["results"]))


if __name__ == "__main__":
    unittest.main()
