"""真的 Vitest、Playwright、axe：每种容易读错的情况都真跑一遍，看工具读成什么。

要 node、pnpm 和装好的 Chromium（见 tests/README.md）。
"""
import gzip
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
from support import Case, REPO, behavior, card, face, git, nodded, package_files, write  # noqa: E402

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


class TwoPlaces(Case):
    """两个面、两个目录、两组宽度，真的 Playwright、真的助手：从 exam 走到 verify。"""
    HTML = '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{0}</title><link rel="icon" href="data:,"></head><body style="background:#fff;color:#111"><main data-main><h1>{1}</h1></main></body></html>'
    SPEC = "import {{ checkState, expect, test }} from '../support/page'\ntest('{0} 看得到', async ({{ page }}, testInfo) => {{\n  await page.goto('{1}')\n  await expect(page.getByRole('heading', {{ name: '{2}' }})).toBeVisible()\n  await checkState(page, testInfo, '默认')\n}})\n"
    PAGE = "---\nid: {0}\nroute: {1}\ntitle: 页\nroles: 员工\nrequirements: R-001\noperations:\nstates: 默认\nsurface: {2}\n---\n"

    def test_to_verify(self):
        self.env = {**self.env, "HOME": os.environ["HOME"], "ORDEXA_WORKERS": "2"}
        run, one, files = "pnpm exec playwright test", "pnpm install --frozen-lockfile --prefer-offline", nodded(package_files())
        files["surfaces.json"] = [face("admin", sizes=[390, 1280], first="e2e"), face("phone", "phone", sizes=[320, 375, 430], first="phone", keeps="不存")]
        files["commands.json"] = {"install": f"{one} && cd phone && {one}", "check": "true", "build": "node scripts/build.mjs", "start": "true", "open": "true", "code": ["site/**", "phone/site/**"],
                                  "test": {"e2e": {"run": run, "kind": "playwright", "files": ["tests/e2e/*.spec.ts"]}, "phone": {"run": run, "kind": "playwright", "files": ["phone/tests/e2e/*.spec.ts"], "in": "phone"}}}
        files["design/pages/P-01.md"], files["design/pages/P-02.md"] = self.PAGE.format("P-01", "/", "admin"), self.PAGE.format("P-02", "/menu", "phone")
        files["model.md"] = "模型\n### J-01 看\n### J-02 扫码\n"
        files["acceptance.json"] = [behavior("B-001", layer="e2e", page="P-01", states=["默认"], journey="J-01"), behavior("B-002", layer="phone", page="P-02", states=["默认"], journey="J-02")]
        files["plan.json"] = {"lines": 1, "starts": [{"id": "S-0", "title": "x", "goal": "g", "units": [{"id": "U-01", "title": "x", "journeys": ["J-01", "J-02"], "tasks": ["T-01"]}]}]}
        files["tasks/T-01.md"] = card("T-01", "B-001, B-002", pages="P-01, P-02", files="**")
        self.build(files, exam=False)
        shutil.rmtree(str(self.root / "src"))
        (self.root / "runner.py").unlink()
        (self.root / "package/tasks/T-02.md").unlink()
        for place, name, title in (("", "index", "后台"), ("phone", "menu", "点单")):
            at = self.root / place
            shutil.copytree(str(REPO / "tests/walk/samples/works/t01-skeleton"), str(at), dirs_exist_ok=True)
            shutil.copytree(str(STARTER / "tests/support"), str(at / "tests/support"), dirs_exist_ok=True)
            for extra in ("package.json", "pnpm-lock.yaml"):
                shutil.copyfile(str(STARTER / extra), str(at / extra))
            write(at, {f"site/{one}.html": self.HTML.format(title, "还没做") for one in {name, "index"}})
        write(self.root, {".gitignore": "node_modules/\ndist/\ntest-results/\n"})
        self.stamp()
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "骨架")
        done = subprocess.run(files["commands.json"]["install"], shell=True, cwd=str(self.root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.ordexa("exam", says=["e2e、phone"])
        write(self.root, {"tests/e2e/a.spec.ts": self.SPEC.format("B-001", "/", "后台"), "phone/tests/e2e/a.spec.ts": self.SPEC.format("B-002", "/menu", "点单")})
        self.ordexa("red", "T-01")
        write(self.root, {"site/index.html": self.HTML.format("后台", "后台"), "phone/site/menu.html": self.HTML.format("点单", "点单")})
        for step in (("green", "T-01"), ("refactor", "T-01", "--none", "短"), ("done", "T-01"), ("close", "U-01"), ("verify",)):
            self.ordexa(*step)
        shots = self.root / "construction/shots"
        self.assertEqual({p.relative_to(shots).as_posix() for p in shots.rglob("*.jpg")}, {*(f"P-01/默认-{w}.jpg" for w in (390, 1280)), *(f"P-02/默认-{w}.jpg" for w in (320, 375, 430))})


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


SUPPORT = {f"tests/support/{n}": (STARTER / "tests/support" / n).read_text(encoding="utf-8") for n in ("axe.ts", "page.ts")}
SPEC = """import { checkState, expect, test } from '../support/page'
import { expectNoA11yViolations } from '../support/axe'
import AxeBuilder from '@axe-core/playwright'
test('B-005 登录后能看到自己的申请，走到出错也没有违规', async ({ page }, testInfo) => {
  // 自己写的助手：能改状态名、改结果，好看看工具拦不拦
  const raw = async (state: string, change = {}, status = 200, leave = '') => {
    const result = await new AxeBuilder({ page }).analyze()
    if (leave !== 'page') await testInfo.attach('page', { body: JSON.stringify({ state, url: page.url(), status }), contentType: 'application/json' })
    if (leave !== 'axe') await testInfo.attach('axe', { body: JSON.stringify({ state, ...result, ...change }), contentType: 'application/json' })
  }
  const scan = (state: string) => expectNoA11yViolations(page, testInfo, state)
  const spoil = () => page.locator('main').evaluate((m) => { m.append(document.createElement('button')) })
  const clean = { stop: [], note: [] }
  const rules = (state: string, change = {}) => testInfo.attach('rules', { body: JSON.stringify({ state, role: '', url: page.url(), page: 'P-01', widths: { 390: clean, 768: clean, 1280: clean }, ...clean, ...change }), contentType: 'application/json' })
  const both = async (state: string, change = {}) => { await scan(state); await rules(state, change) }
  const check = (state: string) => checkState(page, testInfo, state, { role: '员工' })
  const leak = () => page.locator('main').evaluate((m) => { m.append(Object.assign(document.createElement('p'), { id: 'who', textContent: '申领人：undefined' })) })
  void [raw, spoil, clean, both, check, leak]
  await page.goto('%s')
  await expect(page.locator('html')).toHaveAttribute('data-ready', 'yes')
  %s
})
"""


def one_page(root, behaviors):
    """一页、两层 playwright、一层冒充的 unit。层不叫 e2e 也一样核对。"""
    page = "---\nid: P-01\nroute: /private\ntitle: 我的\nroles: 员工\nrequirements: R-001\noperations:\nstates: 默认, 出错\n---\n"
    layers = {n: {"run": "pnpm exec playwright test", "kind": "playwright", "files": [f"tests/{n}/*.spec.ts"]} for n in ("e2e", "pages")}
    layers["unit"] = {"run": f"{sys.executable} runner.py", "kind": "junit", "report": "report.xml", "files": ["tests/**/*.check"]}
    commands = {"install": f"ln -s '{root}/node_modules' node_modules", "check": "true", "build": "true", "start": "true", "code": ["src/**"], "test": layers}
    return {"design/pages/P-01.md": page, "design/system.md": "x", "design/tokens.css": "x", "demo/index.html": "x", "commands.json": commands,
            "acceptance.json": [behavior("B-005", layer="pages", page="P-01", states=["默认", "出错"]), behavior("B-006"), behavior("B-002"), behavior("B-003")],
            "tasks/T-01.md": card("T-01", behaviors, pages="P-01")}


HELPER = """import AxeBuilder from '@axe-core/playwright'
import { expect } from '@playwright/test'
async function scan(page: any, info: any, state: string) {
  await info.attach('page', { body: JSON.stringify({ state, url: page.url(), status: 200 }), contentType: 'application/json' })
  const result = await new AxeBuilder({ page })%s.analyze()
  %s
  await info.attach('axe', { body: JSON.stringify({ state, ...result }), contentType: 'application/json' })
  %s
}
export { scan as expectNoA11yViolations }
"""
STRICT = "expect(result.violations.map((v: any) => v.id)).toEqual([])"


class AxeHelper(Case):
    """exam 考项目自己的 axe 助手：几种坏助手一起放进去，一个一个报。"""

    def site(self):
        self.build(one_page(self.root, "B-005, B-006"), exam=False)
        install(self.root)
        write(self.root, {"server.mjs": (CASES / "playwright/server.mjs").read_text(encoding="utf-8"),
                          "playwright.config.ts": (CASES / "playwright/playwright.config.ts").read_text(encoding="utf-8")})

    def test_bad_helpers(self):
        self.site()
        self.ordexa("exam", ok=1, says=["没有哪个文件导出 expectNoA11yViolations", "tests/support/axe.ts"])
        bad = {
            "swallow": ("", "", f"try {{ {STRICT} }} catch {{ console.log('有违规') }}", "测试却没有因为断言失败（通过了）"),
            "off": (".disableRules(['button-name'])", "", STRICT, "少查了 1 条规则：button-name"),
            "contrast": (".disableRules(['color-contrast'])", "", STRICT, "少查了 1 条规则：color-contrast"),
            "tags": (".withTags(['wcag2a'])", "", STRICT, "条规则"),
            "around": (".exclude('button')", "", STRICT, "没有 button-name"),
            "edited": ("", "const all = [...result.violations]; result.violations = []", "expect(all).toEqual([])", "没有 button-name"),
            "always": ("", "", "expect(1).toBe(2)", "没毛病的一页也没过"),
            "other": ("", "", "if (result.violations.length) throw new Error('坏了')", "测试却没有因为断言失败"),
        }
        write(self.root, {f"tests/support/{n}.ts": HELPER % (a, b, c) for n, (a, b, c, _) in bad.items()})
        write(self.root, SUPPORT)
        said = self.ordexa("exam", ok=1)
        for name, (*_, says) in bad.items():
            with self.subTest(name):
                self.assertRegex(said, f"不行：tests/support/{name}.ts：.*{says}")
        self.assertNotIn("support/axe.ts：", said, "好的那个不该报")
        self.assertIn("exam", self.ordexa("next"))
        for name in bad:
            (self.root / f"tests/support/{name}.ts").unlink()
        self.ordexa("exam", says=["axe 助手也考过了：tests/support/axe.ts。", "checkState 也考过了：tests/support/page.ts。"])
        self.assertEqual([str(p) for p in (self.root / "tests").rglob("*exam*")], [], "小测试要删干净")

    def test_bad_check_state(self):
        """checkState 也一样考：吞掉失败、少查一种宽度、删掉查到的、不截图、见什么都不过。"""
        self.site()
        write(self.root, {"tests/support/axe.ts": SUPPORT["tests/support/axe.ts"]})
        self.ordexa("exam", ok=1, says=["没有哪个文件导出 checkState", "tests/support/page.ts"])
        good = SUPPORT["tests/support/page.ts"]
        last = "  expect([...axe, ...told].length"
        bad = {
            "swallow": (last, "  if (told.length) return console.log('有要改的')\n" + last, "露出了 undefined，checkState 却没有因为断言失败（通过了）"),
            "thrown": (last, "  if (told.length) throw new Error('坏了')\n" + last, "露出了 undefined，checkState 却没有因为断言失败"),
            "narrow": ("'390,768,1280'", "'390,1280'", "少查了宽度 768"),
            "edited": ("      widths[size.name] = forgive(", "      if (size.name === '390') result.stop = []\n      widths[size.name] = forgive(", "rules 里 390 宽却没有这一条"),
            "blind": ("await testInfo.attach(`shot-", "if (!size) await testInfo.attach(`shot-", "没有附上 390、768、1280 宽的截图"),
            "always": (last, "  expect(1).toBe(2)\n" + last, "没毛病的一页也没过"),
        }
        for name, (old, new, _) in bad.items():
            self.assertEqual(good.count(old), 1, name)
            write(self.root, {f"tests/support/{name}.ts": good.replace(old, new)})
        write(self.root, SUPPORT)
        said = self.ordexa("exam", ok=1)
        for name, (*_, says) in bad.items():
            with self.subTest(name):
                self.assertRegex(said, f"不行：tests/support/{name}.ts：.*{says}.*（页面没过）")
        self.assertNotIn("support/page.ts：", said, "好的那个不该报")
        self.assertFalse((self.root / "construction/shots").exists(), "考试的图不留")
        for name in bad:
            (self.root / f"tests/support/{name}.ts").unlink()
        # 转手导出 checkState、自己另有 test 的（桌面那套就是）：考在用的那一份，用它的 test，给它的时间不改小
        write(self.root, {"tests/support/desk.ts": "import { test as base } from './page'\nexport { checkState, expect } from './page'\n"
                          "export const test = base.extend({ page: async ({ page }, use, info) => { console.log('用的是 desk'); await use(page); if (info.title.includes('checkState') && info.timeout < 90_000) throw new Error('时间改小了') } })\n",
                          "playwright.config.ts": (self.root / "playwright.config.ts").read_text(encoding="utf-8").replace("timeout: 4000", "timeout: 90_000", 1)})
        self.ordexa("exam", says="checkState 也考过了：tests/support/desk.ts。")
        self.assertIn("用的是 desk", max((self.root / "construction/runs").glob("*-exam/e2e.output.txt")).read_text(encoding="utf-8") + gzip.decompress(max((self.root / "construction/runs").glob("*-exam/e2e.report.json.gz")).read_bytes()).decode())

    def test_no_pages_no_axe(self):
        layers = {"e2e": {"run": "pnpm exec playwright test", "kind": "playwright", "files": ["tests/e2e/*.spec.ts"]}}
        self.build({"commands.json": {"install": "true", "check": "true", "build": "true", "start": "true", "code": ["src/**"], "test": layers}}, exam=False)
        install(self.root)
        write(self.root, {"server.mjs": (CASES / "playwright/server.mjs").read_text(encoding="utf-8"),
                          "playwright.config.ts": (CASES / "playwright/playwright.config.ts").read_text(encoding="utf-8")})
        self.assertNotIn("axe", self.ordexa("exam", says="重试都读得对"))


class AxeFlow(Case):
    """无障碍、页面没过这两行：真的 red、真的 green。页面有严格的 CSP，要先登录。一条行为走过两个状态，逐个扫。"""

    def site(self):
        self.build(one_page(self.root, "B-005, B-006"), exam=False)
        install(self.root)
        server = (CASES / "playwright/server.mjs").read_text(encoding="utf-8")
        server = "import fs from 'node:fs'\n" + server.replace('<html lang="zh">', '<html lang="zh" data-ready="${fs.readFileSync(\'src/ready.txt\', \'utf8\')}">')
        write(self.root, {"server.mjs": server, "playwright.config.ts": (CASES / "playwright/playwright.config.ts").read_text(encoding="utf-8"), **SUPPORT, "src/ready.txt": "no"})
        self.ordexa("exam", says=["e2e、pages 各层的通过、失败、跳过、重试都读得对", "unit 层没有考"])
        self.assertEqual(sorted(p.name for p in (self.root / "tests").iterdir()), ["e2e", "pages", "support"])

    def judge(self, path, body, says, name):
        """看着失败，再看着过；says 不空就是要被拦。"""
        with self.subTest(says or "通过"):
            write(self.root, {"src/ready.txt": "no", "tests/pages/one.spec.ts": SPEC % (path, body)})
            self.ordexa("red", "T-01", "B-005")
            write(self.root, {"src/ready.txt": "yes"})
            if says:
                self.assertRegex(self.ordexa("green", "T-01", "B-005", ok=1, says=says), f"（{name}）|断言失败")
                git(self.root, "checkout", "-q", "src")
            else:
                self.ordexa("green", "T-01")

    def test_rules(self):
        """页面没过这一行：少一个状态、少一种宽度、别的页、有要改的却让测试过了，都拦。"""
        self.site()
        self.assertEqual((self.root / ".gitignore").read_text(encoding="utf-8").splitlines()[-1], "construction/shots/")
        for body, says in [
            ("await scan('默认'); await scan('出错')", "状态“默认”没有查页面规则：没有附上它的 rules"),
            ("await both('默认'); await scan('出错')", "状态“出错”没有查页面规则：没有附上它的 rules，附上的是 默认"),
            ("await both('默认'); await both('出错', { widths: { 390: clean, 1280: clean } })", "状态“出错”少查了宽度 768"),
            ("await both('默认'); await both('出错', { url: 'http://x/' })", "状态“出错”查的不是这一页：应该是 /private，实际是 http://x/"),
            ("await both('默认'); await both('出错', { stop: [{ rule: 'console', element: '控制台', text: 'x', why: '控制台报错' }] })", "状态“出错”有 1 处要改：[console] 控制台“x”：控制台报错"),
            ("await both('默认'); await both('出错', { widths: { 390: {}, 768: clean, 1280: clean } })", "rules 附件读不出来"),
        ]:
            self.judge("/login", body, says, "页面没过")
        good = SUPPORT["tests/support/page.ts"]
        self.loosen("tests/support/page.ts", good.replace("      widths[size.name] = forgive(", "      result.stop = []\n      widths[size.name] = forgive("))
        self.judge("/login", "await check('默认'); await leak(); await check('出错')", "断言失败", "页面没过")
        self.judge("/login", "await check('默认'); await check('出错')", None, "")
        self.shots_and_notes()

    def loosen(self, name, text):
        """考过以后把助手改松：红灯已经有了，green 也不认；next 说去考。还原了就接着做，再考一次也行。"""
        good = (self.root / name).read_text(encoding="utf-8")
        self.assertNotEqual(text, good)
        write(self.root, {"src/ready.txt": "no", "tests/pages/one.spec.ts": SPEC % ("/login", "await check('默认'); await check('出错')")})
        self.ordexa("red", "T-01", "B-005")
        write(self.root, {"src/ready.txt": "yes", name: text})
        for command in (("green", "T-01"), ("red", "T-01", "B-006"), ("verify",)):
            self.ordexa(*command, ok=1, says=["页面助手改过了，再考一次", f"在哪：{name}\n", "ordexa.py exam"])
        said = self.ordexa("next")
        for part in (f"页面助手改过了：{name}", "再考一次", "ordexa.py exam"):
            self.assertIn(part, said)
        write(self.root, {name: good})
        self.assertIn("ordexa.py green T-01", self.ordexa("next"), "还原了就不用再考")
        write(self.root, {name: good + "// 别人合进来的\n"})
        self.ordexa("green", "T-01", ok=1, says="再考一次")
        self.ordexa("exam")
        self.ordexa("green", "T-01")
        git(self.root, "checkout", "-q", "src")

    def shots_and_notes(self):
        folder = self.root / "construction/shots/P-01"
        names = [f"{s}-员工-{w}.jpg" for s in ("出错", "默认") for w in ("1280", "390", "768")]
        self.assertEqual(sorted(p.name for p in folder.iterdir()), names)
        self.assertTrue(all(p.read_bytes()[:2] == b"\xff\xd8" for p in folder.iterdir()))
        self.assertEqual(git(self.root, "ls-files", "construction/shots"), "")
        self.assertEqual(git(self.root, "status", "--porcelain", "--", ".", ":(exclude)construction"), "")
        write(self.root, {"src/app.py": "stock = 0\n", "tests/one.check": "B-006 库存 | app.stock == 5\n"})
        self.ordexa("red", "T-01", "B-006")
        write(self.root, {"src/app.py": "stock = 5\n"})
        self.ordexa("green", "T-01")
        line = "页面规则查了 1 页 2 个状态，三种宽度，要改的 0，提醒 1 条"  # 小网站没标 data-main
        self.ordexa("refactor", "T-01", says=line)
        rules = self.log_rows("refactor")[-1]["rules"]
        self.assertEqual({k: rules[k] for k in ("pages", "states", "stop", "notes", "checked")}, {"pages": 1, "states": 2, "stop": 0, "notes": 1, "checked": [["P-01", "出错"], ["P-01", "默认"]]})
        self.assertEqual([(r["page"], r["state"], r["rule"], r["count"]) for r in rules["rows"]], [("P-01", "默认", "first-screen", 1), ("P-01", "出错", "first-screen", 1)])
        self.ordexa("done", "T-01")
        self.ordexa("close", "U-01")
        write(folder, {"改了名的-390.jpg": "旧的"})
        self.ordexa("close", "S-0", says=line)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), names, "跑全部的时候，旧状态的图要清掉")
        self.ordexa("status", says=line)
        saved = [json.loads(gzip.decompress(p.read_bytes())) for p in (self.root / "construction/runs").rglob("*report.json.gz")]
        found = [a["name"] for one in saved for a in self.attachments(one)]
        self.assertIn("rules", found)
        self.assertEqual([n for n in found if n.startswith("shot-")], [])

    def attachments(self, suite):
        for spec in suite.get("specs") or []:
            yield from (a for t in spec["tests"] for r in t["results"] for a in r["attachments"])
        for child in suite.get("suites") or []:
            yield from self.attachments(child)

    def test_loose_axe(self):
        self.site()
        good = SUPPORT["tests/support/axe.ts"]
        self.loosen("tests/support/axe.ts", good.replace("await testInfo.attach('axe'", "result.violations.length = 0\n  await testInfo.attach('axe'"))

    def test_axe(self):
        self.site()
        for path, body, says in [
            ("/login", "", "状态“默认”没有扫"),
            ("/login", "await scan('默认')", "状态“出错”没有扫：没有附上它的 axe 原始结果，附上的是 默认"),
            ("/login", "await scan('默认'); await scan('出错了')", "状态“出错”没有扫：没有附上它的 axe 原始结果，附上的是 默认、出错了"),
            ("/login", "await scan('默认'); await raw('出错', {}, 200, 'page')", "状态“出错”没有附上这一页的网址和状态码"),
            ("/login", "await scan('默认'); await page.goto('/'); await scan('出错')", "状态“出错”扫的不是这一页：应该是 /private"),
            ("/login", "await scan('默认'); await raw('出错', {}, 404)", "状态“出错”扫的页面返回 404"),
            ("/login", "await scan('默认'); await raw('出错', { passes: [] })", "状态“出错”axe 什么都没扫到"),
            ("/login", "await scan('默认'); await raw('出错', { testEngine: { name: 'mine' } })", "状态“出错”附上的不是 axe-core"),
            ("/login", "await scan('默认'); await spoil(); await raw('出错')", "状态“出错”有无障碍违规：button-name"),
            ("/login", "await scan('默认'); await spoil(); await scan('出错')", "“出错”有无障碍违规"),
            # 同一个状态扫两次（原来的宽度和 390）：第二次才有的违规也要拦
            ("/login", "await scan('默认'); await scan('出错'); await spoil(); await raw('出错')", "状态“出错”有无障碍违规：button-name"),
            ("/login", "await check('默认'); await check('出错')", None),
        ]:
            self.judge(path, body, says, "无障碍")
        self.done_takes_the_browser_results_from_refactor()

    def done_takes_the_browser_results_from_refactor(self):
        write(self.root, {"src/app.py": "stock = 0\n", "tests/one.check": "B-006 库存 | app.stock == 5\n"})
        self.ordexa("red", "T-01", "B-006")
        write(self.root, {"src/app.py": "stock = 5\n"})
        self.ordexa("green", "T-01")
        self.ordexa("refactor", "T-01")
        write(self.root, {"src/ready.txt": "yes "})
        git(self.root, "commit", "-qam", "改了一个字")
        self.ordexa("done", "T-01", ok=1, says="在最近一次 refactor 之后又变了")
        git(self.root, "revert", "--no-edit", "HEAD")
        said = self.ordexa("done", "T-01")
        run = self.log_rows("refactor")[-1]["run"]
        self.assertIn(f"1 条浏览器的结果引用 construction/{run}", said)
        done = self.log_rows("done")[-1]
        self.assertEqual((done["browser_from"], done["behaviors"]), (run, {"B-005": "passed", "B-006": "passed"}))
        ran = json.loads((self.root / "construction" / done["run"] / "record.json").read_text(encoding="utf-8"))["commands"]
        self.assertEqual([row["name"] for row in ran if row.get("report")], ["unit"], "浏览器没有再跑")
        self.ordexa("close", "U-01")
        line = "axe 扫了 1 页 2 个状态，违规 0"
        self.ordexa("close", "S-0", says=line)
        self.assertEqual(self.log_rows("close")[-1]["axe"], {"pages": 1, "states": 2, "violations": 0})
        self.ordexa("status", says=line)


if __name__ == "__main__":
    unittest.main()
