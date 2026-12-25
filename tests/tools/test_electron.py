"""桌面起步模板 starters/electron：从空目录装起，类型、单测、页面测试都过；打好的包也过同一套；故意弄坏的每样都红，说得出是什么。

要 node、pnpm、装好的 Chromium（见 tests/README.md）和 macOS。会真的开 Electron，一次一个，窗口不露面；第一次要下载 128 MB。
"""
import json
import os
import shutil
import subprocess
import unittest

import test_page_rules
from support import REPO, Case, behavior, card, face, git, write
from test_real_tools import Project, Recorder, run_layer

STARTER = REPO / "starters/electron"
COMMANDS = json.loads((STARTER / "commands.json").read_text(encoding="utf-8"))
E2E, UNIT = "tests/e2e/request.spec.ts", "tests/unit/store.test.ts"


class Electron(Case):
    def setUp(self):
        super().setUp()
        shutil.copytree(str(STARTER), str(self.root), ignore=shutil.ignore_patterns("node_modules", "dist"))
        write(self.root, {"package/tool/page_rules.js": (REPO / "tool/page_rules.js").read_text(encoding="utf-8"), "package/design/rules.json": {"rules": []}})
        git(self.root, "init", "-q")
        git(self.root, "commit", "-q", "--allow-empty", "-m", "x")
        self.project = Project(self.root)
        self.sh(COMMANDS["install"])

    def sh(self, command, code=0):
        done = subprocess.run(command, shell=True, cwd=str(self.root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=self.one())
        self.assertEqual(done.returncode, code, done.stdout)
        return done.stdout

    def one(self):
        """只开一个 Electron。"""
        return {**os.environ, "ORDEXA_WORKERS": "1", "GIT_CEILING_DIRECTORIES": str(self.box)}

    def layer(self, name, file, grep=""):
        layer = {**COMMANDS["test"][name]}
        layer["run"] = "ORDEXA_WORKERS=1 " + layer["run"] + (f" {'-t' if name == 'unit' else '-g'} {grep}" if grep else "")
        return run_layer(Recorder(self.project, self.project.new_dir("runs", "x")), name, layer, [file])[0]

    def good(self, report, count):
        self.assertEqual([t["title"] + "\n" + t["message"] for t in report.tests if t["status"] != "passed"] + report.problems, [])
        self.assertEqual(len(report.tests), count)

    def spoil(self, file, old, new):
        path = self.root / file
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        self.addCleanup(path.write_text, text, encoding="utf-8")
        return lambda: path.write_text(text, encoding="utf-8")

    def red(self, says, name, file, grep, *changes):
        with self.subTest(says):
            back = [self.spoil(*one) for one in changes]
            report = self.layer(name, file, grep)
            for undo in reversed(back):
                undo()
            bad = [t for t in report.tests if t["status"].startswith("failed")]
            self.assertTrue(bad, "弄坏了，测试还是过")
            told = " ".join("\n".join(t["message"] for t in bad).split())
            self.assertIn(says, told)
            at = told.index(says)
            print(f"\n弄坏：{changes[0][0]}\n  红在：{bad[0]['title']}\n  说的：{told[max(0, at - 60):at + 200]}")

    def test_good(self):
        self.sh(COMMANDS["check"])
        self.good(self.layer("unit", UNIT), 6)
        self.good(self.layer("e2e", E2E), 8)

    def test_spoiled(self):
        self.red("color-contrast", "e2e", E2E, "几个状态", ("src/tokens.css", "--color-text: #1d2521", "--color-text: #a9b0ac"))
        self.red("contextIsolation 关了", "e2e", E2E, "页面碰不到系统", ("src/main.js", "contextIsolation: true", "contextIsolation: false"))
        broken = ("src/store.js", "CHECK (received IN (0, 1))' }", "CHECK (received IN (0, 1)); SELECT 写到一半 FROM request' }")
        self.red("UPGRADE_FAILED：第 2 步没做成，Error: no such column: 写到一半", "unit", UNIT, "升得上来", broken)
        self.red("整个升级要放在一个事务里", "unit", UNIT, "升到一半", ("src/store.js", "db.exec('BEGIN EXCLUSIVE')", ""), ("src/store.js", "; COMMIT`", "`"))
        self.red("旧版打开了更新的版本写的数据", "unit", UNIT, "更新的版本写的", ("src/store.js", "throw new Refusal('NEWER_DATA')", "console.log('照开')"))
        unknown = ("src/app.js", "call('request-receive'", "call('request-remove'")
        self.red("没登记的调用 /ipc/request-remove", "e2e", E2E, "只用键盘", unknown)
        back = self.spoil(*unknown)
        self.assertIn("'\"request-remove\"' is not assignable", self.sh("pnpm typecheck", code=2))
        back()

    def test_package(self):
        self.assertIn("6 passed", self.sh(COMMANDS["build"]))
        self.spoil("electron-builder.js", "enableNodeCliInspectArguments: false", "enableNodeCliInspectArguments: true")
        self.sh("pnpm pack:dir")
        self.assertIn("正式包的调试开关没关", self.sh("pnpm test:packed -g 只用键盘", code=1))


class Exam(Case):
    def test_exam(self):
        """照说明放进一个项目，`exam` 真的开 Electron：四个小测试、坏掉的 axe 和 checkState 都考得出来。"""
        self.env = {**self.env, "HOME": os.environ["HOME"], "ORDEXA_WORKERS": "1"}  # 下载好的 Electron 在 HOME 里
        shutil.copytree(str(STARTER), str(self.root), ignore=shutil.ignore_patterns("node_modules", "dist"))
        ignored = (self.root / ".gitignore").read_text(encoding="utf-8")
        self.build({
            "design/pages/P-01.md": "---\nid: P-01\nroute: /index.html\ntitle: 申领\nroles: 员工\nrequirements: R-001\noperations:\nstates: 默认\n---\n",
            "surfaces.json": [face("desk", sizes=["640x480", "900x640", "900x640@2"])], "commands.json": {k: v for k, v in COMMANDS.items() if k != "starter"},
            "acceptance.json": [behavior("B-001", layer="e2e", page="P-01", states=["默认"], journey="J-01")], "design/rules.json": {"rules": []},
            "tasks/T-01.md": card("T-01", "B-001", pages="P-01"),
            "plan.json": {"lines": 1, "starts": [{"id": "S-0", "title": "x", "goal": "g", "units": [{"id": "U-01", "title": "x", "journeys": ["J-01"], "tasks": ["T-01"]}]}]}}, exam=False)
        write(self.root, {".gitignore": ignored})
        done = subprocess.run(COMMANDS["install"], shell=True, cwd=str(self.root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        said = self.ordexa("exam", says=["e2e", "读得对"])
        self.assertNotIn("没有考", said)


class SharedHelper(test_page_rules.PageRules):
    def test_web_sizes_by_default(self):
        """没设 ORDEXA_SIZES，checkState 还是网页的三种宽度，网页那两套也能用这一份。"""
        for name in ("page.ts", "axe.ts"):
            shutil.copyfile(str(STARTER / "tests/support" / name), str(self.root / "tests/support" / name))
        self.passes("tests/pages/helper.spec.ts", 9)
        report = self.expect("tests/pages/told.spec.ts", {"B-401": "failed:assertion"})
        self.assertIn("- [raw-id] 390、768、1280 宽 p#who“申领人：undefined”", report.tests[0]["message"])


if __name__ == "__main__":
    unittest.main()
