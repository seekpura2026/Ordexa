"""Skill package: tools/package_skill.py builds a self-contained zip (layout, exclusions, runtime)."""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "package_skill.py"


def load_module():
    spec = importlib.util.spec_from_file_location("package_skill", str(SCRIPT))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PackageSkillTests(unittest.TestCase):

    def run_script(self, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPT)] + list(args),
                              capture_output=True, text=True, encoding="utf-8", timeout=120)

    def test_zip_layout_exclusions_and_extracted_launcher(self):
        with tempfile.TemporaryDirectory(prefix="ordexa-skill-test-") as tmp:
            out = Path(tmp) / "dist" / "ordexa-skill-test.zip"
            done = self.run_script("--out", str(out))
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("skill package: " + str(out), done.stdout)
            self.assertRegex(done.stdout, r"files: \d+ \(new\)")
            self.assertRegex(done.stdout, r"size: \d+ bytes")
            with zipfile.ZipFile(str(out)) as archive:
                self.assertIsNone(archive.testzip())
                names = set(archive.namelist())
                archive.extractall(str(Path(tmp) / "unpacked"))
            self.assertTrue(all(name.startswith("ordexa-skill/") for name in names))
            for rel in ("SKILL.md", "README.md", "bin/ordexa", "bin/ordexa-verifier",
                        "bin/ordexa-verifier-linux", "rules.json", "omissions.json",
                        "help/start.md", "help/pack.md", "help/verifier.md",
                        "ordexa/cli.py", "ordexa/verifier/builder.py", "ordexa/verifier/container.py",
                        "ordexa_runtime/ordexa_pytest_plugin.py", "docs/PLAN.md",
                        "docs/design/P2d-alt.md", "docs/design/P3-importers.md",
                        "tools/check_pack.py", "templates/pack/README.md",
                        "templates/pack/VERIFY.md", "templates/pack/docs/README.md",
                        "templates/pack/docs/UI-UX规格.md", "templates/pack/docs/架构与工程合同.md",
                        "templates/pack/docs/独立审计报告.md", "templates/pack/docs/整改与复验报告.md",
                        "templates/pack/e2e/README.md", "templates/pack/e2e/test_core_journey.py",
                        "templates/pack/evidence/README.md",
                        "templates/adapters/README.md", "templates/adapters/junit_check.py"):
                self.assertIn("ordexa-skill/" + rel, names)
            for name in names:
                parts = name.split("/")
                for bad in ("tests", "examples", ".git", ".pytest_cache", "__pycache__"):
                    self.assertNotIn(bad, parts, name)
                if "tools" in parts:
                    self.assertEqual(name, "ordexa-skill/tools/check_pack.py")
                self.assertFalse(name.endswith((".pyc", ".pyo", ".pem", ".key")), name)
            roots = {name.split("/")[1] for name in names if len(name.split("/")) > 1}
            self.assertTrue(roots <= {"SKILL.md", "README.md", "rules.json", "omissions.json",
                                      "bin", "ordexa", "ordexa_runtime", "help", "docs",
                                      "templates", "tools"})
            launcher = Path(tmp) / "unpacked" / "ordexa-skill" / "bin" / "ordexa"
            for args, expected in ((["help", "pack"], "Complete development pack"), (["help", "E21"], "E21")):
                done = subprocess.run([sys.executable, "-I", str(launcher)] + args, cwd=tmp,
                                      capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn(expected, done.stdout)
            checker = Path(tmp) / "unpacked" / "ordexa-skill" / "tools" / "check_pack.py"
            done = subprocess.run([sys.executable, "-I", str(checker), "--help"], cwd=tmp,
                                  capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("check_pack", done.stdout)

    def test_directory_output_and_overwrite(self):
        version = load_module().version(REPO)
        with tempfile.TemporaryDirectory(prefix="ordexa-skill-dir-") as tmp:
            outdir = Path(tmp) / "dist"
            first = self.run_script("--out", str(outdir))
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            zips = sorted(outdir.glob("ordexa-skill-*.zip"))
            self.assertEqual(len(zips), 1)
            self.assertEqual(zips[0].name, "ordexa-skill-{}.zip".format(version))
            before = zips[0].read_bytes()
            second = self.run_script("--out", str(outdir))
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            self.assertIn("replaced existing output", second.stdout)
            self.assertEqual(len(list(outdir.glob("ordexa-skill-*.zip"))), 1)
            self.assertEqual(zips[0].read_bytes(), before, "the deterministic archive is identical")

    def test_validate_rejects_forbidden_and_missing_entries(self):
        module = load_module()
        files = module.collect(REPO)
        self.assertEqual(module.validate(files, REPO), [])
        problems = module.validate(files + ["tests/test_x.py", "tools/x.py", "__pycache__/a.pyc"], REPO)
        self.assertTrue(any("forbidden path" in item for item in problems), problems)
        self.assertIn("forbidden path: tools/x.py (tools)", problems)
        problems = module.validate([rel for rel in files if rel != "bin/ordexa"], REPO)
        self.assertIn("missing required file: bin/ordexa", problems)
        for missing in ("tools/check_pack.py", "templates/pack/README.md",
                        "templates/pack/docs/UI-UX规格.md", "templates/adapters/junit_check.py",
                        "templates/adapters/README.md"):
            problems = module.validate([rel for rel in files if rel != missing], REPO)
            self.assertIn("missing required file: " + missing, problems)
        self.assertFalse(any("__pycache__" in rel for rel in files))
        self.assertIn("ordexa-skill-1.2.3.zip", str(module.resolve_out("/tmp", "1.2.3")))


if __name__ == "__main__":
    unittest.main()
