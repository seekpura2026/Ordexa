"""真的 Vitest、Playwright、axe：每种容易读错的情况都真跑一遍，看工具读成什么。

要 node、pnpm 和装好的 Chromium（见 tests/README.md）。
"""
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "unit"))
import context  # noqa: E402,F401
import work  # noqa: E402
from base import Project  # noqa: E402
from plan import Package  # noqa: E402
from runner import Recorder, free_port, run_layer  # noqa: E402
from support import Case, REPO, behavior, card, git, write  # noqa: E402

CASES = Path(__file__).resolve().parent / "cases"
STARTER = REPO / "starters/node-next"


def install(root):
    for name in ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml"):
        if (STARTER / name).is_file():
            shutil.copyfile(str(STARTER / name), str(root / name))
    done = subprocess.run(["pnpm", "install", "--frozen-lockfile"], cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    assert done.returncode == 0, done.stdout


class RealTools(Case):
    kind = ""

    def setUp(self):
        super().setUp()
        self.root.mkdir(parents=True)
        shutil.copytree(str(CASES / self.kind), str(self.root / "cases"))
        install(self.root)
        git(self.root, "init", "-q")
        git(self.root, "commit", "-q", "--allow-empty", "-m", "x")
        self.project = Project(self.root)

    def layer(self, name, env=None, **more):
        layer = {"kind": self.kind, "files": ["cases/*"], "run": self.command, **more}
        old = {k: os.environ.get(k) for k in env or {}}
        os.environ.update(env or {})
        try:
            return run_layer(Recorder(self.project, self.project.new_dir("runs", "x")), "x", layer, [name])[0]
        finally:
            for key, value in old.items():
                os.environ.pop(key) if value is None else os.environ.update({key: value})

    def expect(self, name, wanted, problem=None, **more):
        with self.subTest(name):
            report = self.layer(name, **more)
            got = {i: work.outcome(Package(self.project), report, i)[0] for i in wanted}
            self.assertEqual(got, wanted, [t["message"] for t in report.tests] + report.problems)
            if problem is None:
                self.assertEqual(report.problems, [])
            else:
                self.assertIn(problem, "\n".join(report.problems))
            return report


class Vitest(RealTools):
    kind, command = "vitest", "pnpm exec vitest run"

    def test_all(self):
        self.expect("cases/assertion.test.ts", {"B-101": "failed:assertion"})
        self.expect("cases/retry.test.ts", {"B-102": "flaky"})
        self.expect("cases/skip.test.ts", {"B-103": "skipped"})
        self.expect("cases/only.test.ts", {"B-104": "passed", "B-105": "skipped"})
        self.expect("cases/missing.test.ts", {"B-106": "missing"}, "Cannot find module")
        self.expect("cases/syntax.test.ts", {"B-107": "missing"}, "Transform failed")
        self.expect("cases/rejection.test.ts", {"B-108": "passed"}, "退出码是 1")
        self.expect("cases/describe.test.ts", {"B-109": "passed"})
        each = self.expect("cases/each.test.ts", {"B-110": "failed:assertion"})
        self.assertEqual(len(each.of("B-110")), 3)
        self.expect("cases/hook.test.ts", {"B-111": "failed:error"})
        self.expect("cases/throws.test.ts", {"B-112": "failed:error"})
        self.expect("cases/late.test.ts", {"B-116": "failed:assertion", "B-117": "failed:assertion", "B-118": "failed:assertion", "B-119": "failed:error"})


class Playwright(RealTools):
    kind, command = "playwright", "pnpm exec playwright test"

    def setUp(self):
        super().setUp()
        shutil.copyfile(str(self.root / "cases/playwright.config.ts"), str(self.root / "playwright.config.ts"))
        shutil.copyfile(str(self.root / "cases/server.mjs"), str(self.root / "server.mjs"))

    def test_statuses(self):
        self.expect("cases/assertion.spec.ts", dict.fromkeys(["B-201", "B-202", "B-203", "B-204", "B-205"], "failed:assertion"))
        self.expect("cases/retry.spec.ts", {"B-206": "flaky"})
        self.expect("cases/skip.spec.ts", {"B-207": "skipped", "B-208": "failed:error"})
        self.expect("cases/hook.spec.ts", {"B-211": "failed:error"})
        self.expect("cases/notfound.spec.ts", {"B-212": "failed:assertion"})
        shutil.copyfile(str(STARTER / "tests/support/axe.ts"), str(self.root / "cases/axe.ts"))
        report = self.expect("cases/helper404.spec.ts", {"B-213": "failed:assertion"})
        self.assertIn("没有正常打开", report.tests[0]["message"])

    def test_not_ready(self):
        self.expect("cases/noserver.spec.ts", {"B-209": "failed:error"}, env={"NO_SERVER": "1"})
        self.expect("cases/missing.spec.ts", {"B-210": "missing"}, "Cannot find module")

    def test_timeout_closes_the_site(self):
        write(self.root, {"cases/hang.spec.ts": "import { writeFileSync } from 'node:fs'\nimport { test } from '@playwright/test'\ntest('B-214 卡住', async ({ page }) => { test.setTimeout(0); await page.goto('/'); writeFileSync('opened', 'x'); await new Promise(() => {}) })\n"})
        for limit in (6, 45):  # 机器忙的时候网站可能还没开，时间放长再来一次
            begin = time.monotonic()
            report = self.layer("cases/hang.spec.ts", env={"ORDEXA_TIMEOUT": str(limit)})
            self.assertLess(time.monotonic() - begin, limit + 20)
            self.assertIn("秒没跑完，已停掉", "\n".join(report.problems))
            if (self.root / "opened").exists():
                break
        self.assertTrue((self.root / "opened").exists(), "网站一直没开起来，等于没测")
        port = json.loads(max(self.root.glob("construction/runs/*/record.json")).read_text(encoding="utf-8"))["commands"][0]["env"]["E2E_PORT"]
        with socket.socket() as probe:
            self.assertNotEqual(probe.connect_ex(("127.0.0.1", int(port))), 0, "网站还留在端口上")

    def test_old_server_on_the_port(self):
        class Old(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("content-type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write("<h1>首页</h1>".encode())

            def log_message(self, *_):
                pass
        port = free_port()
        old = http.server.ThreadingHTTPServer(("127.0.0.1", port), Old)
        threading.Thread(target=old.serve_forever, daemon=True).start()
        self.addCleanup(old.server_close)
        self.addCleanup(old.shutdown)
        fixed = (self.root / "playwright.config.ts").read_text(encoding="utf-8").replace("process.env.E2E_PORT", str(port))
        write(self.root, {"playwright.config.ts": fixed})
        self.expect("cases/noserver.spec.ts", {"B-209": "missing"}, "already used")
        self.expect("cases/noserver.spec.ts", {"B-209": "passed"}, "测到的可能是旧网站", env={"REUSE": "1"})


SPEC = """import { expect, test } from '@playwright/test'
import { expectNoA11yViolations } from '../support/axe'
import AxeBuilder from '@axe-core/playwright'
test('B-005 登录后的页没有违规', async ({ page }, testInfo) => {
  await page.goto('%s')
  await expect(page.locator('html')).toHaveAttribute('data-ready', 'yes')
  %s
})
"""
SEEN = "await testInfo.attach('page', { body: JSON.stringify({ url: page.url(), status: 200 }), contentType: 'application/json' }); "
RAW = SEEN + "const result = await new AxeBuilder({ page }).analyze(); await testInfo.attach('axe', { body: JSON.stringify(%s), contentType: 'application/json' })"


class AxeFlow(Case):
    """无障碍这一行：真的 red、真的 green。页面有严格的 CSP，要先登录。"""

    def test_axe(self):
        page = "---\nid: P-01\nroute: /private\ntitle: 我的\nroles: 员工\nrequirements: R-001\noperations:\nstates: 默认\n---\n"
        layers = {n: {"run": "pnpm exec playwright test", "kind": "playwright", "files": [f"tests/{n}/*.spec.ts"]} for n in ("e2e", "a11y")}
        commands = {"install": "true", "check": "true", "build": "true", "start": "true", "code": ["src/**"], "test": layers}
        self.build({"design/pages/P-01.md": page, "design/system.md": "x", "design/tokens.css": "x", "demo/index.html": "x", "commands.json": commands,
                    "acceptance.json": [behavior("B-005", layer="a11y", page="P-01", state="默认")], "tasks/T-01.md": card("T-01", "B-005", pages="P-01")}, exam=False)
        install(self.root)
        server = (CASES / "playwright/server.mjs").read_text(encoding="utf-8")
        server = "import fs from 'node:fs'\n" + server.replace('<html lang="zh">', '<html lang="zh" data-ready="${fs.readFileSync(\'src/ready.txt\', \'utf8\')}">')
        write(self.root, {"server.mjs": server, "playwright.config.ts": (CASES / "playwright/playwright.config.ts").read_text(encoding="utf-8"),
                          "tests/support/axe.ts": (STARTER / "tests/support/axe.ts").read_text(encoding="utf-8"), "src/ready.txt": "no"})
        self.ordexa("exam", says="e2e、a11y 各层")
        self.assertEqual(sorted(p.name for p in (self.root / "tests").iterdir()), ["a11y", "e2e", "support"])
        helper = "await expectNoA11yViolations(page, testInfo)"
        for path, body, says in [
            ("/login", "", "没有附上 axe 的原始结果"),
            ("/login", (RAW % "result").replace(SEEN, ""), "没有附上这一页的网址和状态码"),
            ("/", helper, "扫的不是这一页：应该是 /private"),
            ("/login", RAW % "{ ...result, passes: [] }", "axe 什么都没扫到"),
            ("/login", RAW % "{ ...result, testEngine: { name: 'mine' } }", "不是 axe-core"),
            ("/login", "await page.evaluate(() => document.querySelector('p')!.outerHTML); await page.locator('main').evaluate((m) => { const b = document.createElement('button'); m.append(b) }); " + RAW % "result", "有无障碍违规：button-name"),
            ("/login", helper, None),
        ]:
            with self.subTest(says or "通过"):
                write(self.root, {"src/ready.txt": "no", "tests/a11y/one.spec.ts": SPEC % (path, body)})
                self.ordexa("red", "T-01", "B-005")
                write(self.root, {"src/ready.txt": "yes"})
                if says:
                    self.ordexa("green", "T-01", ok=1, says=["（无障碍）", says])
                    git(self.root, "checkout", "-q", "src")
                else:
                    self.ordexa("green", "T-01")

    def test_page_answering_404_is_not_accepted(self):
        """助手自己会拦；工具也认得出 page 附件里的 404。"""
        import base64
        import json as js
        import reports

        def attach(name, value):
            return {"name": name, "body": base64.b64encode(js.dumps(value).encode()).decode()}
        axe = {"testEngine": {"name": "axe-core"}, "url": "http://127.0.0.1:1/private", "passes": [1], "violations": []}
        test = {"attachments": [attach("page", {"url": axe["url"], "status": 404}), attach("axe", axe)]}
        self.assertIn("返回 404", reports.axe_problem(test, "/private")[0])
        test["attachments"][0] = attach("page", {"url": axe["url"], "status": 200})
        self.assertEqual(reports.axe_problem(test, "/private"), ("", ""))


if __name__ == "__main__":
    unittest.main()
