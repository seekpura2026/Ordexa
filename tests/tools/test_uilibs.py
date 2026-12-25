"""装组件库：照 starters/README.md 里“装组件库”那一节的代码块，从模板副本装起，正式构建、正式启动，开页面查。

代码块上面写着文件名，这里直接拿来用，所以说明写错了测试就红。要 node、pnpm、装好的 Chromium、Docker 和网络（见 tests/README.md）。
"""
import re
import unittest
from pathlib import Path

import test_starters
from support import REPO, write

CASES = Path(__file__).resolve().parent / "cases/uilibs"
FILE = re.compile(r"^`([^`\n]+)`\n\n```\w+\n(.*?)^```", re.S | re.M)
MORE = re.compile(r"加在 `([^`\n]+)` 末尾[^\n]*\n\n```\w+\n(.*?)^```", re.S | re.M)
SHELL = re.compile(r"^```sh\n(.*?)^```", re.S | re.M)
PAGE, COLOR = "tests/e2e/uilibs.spec.ts", "tests/e2e/color.spec.ts"
FIRST = "export default function Page() {\n  return <main><h1>办公用品申领</h1><p>还没有申领。</p></main>\n}\n"
SKELETON = """import { checkState, expect, test } from '../support/page'

test('骨架', async ({ page }, testInfo) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '办公用品申领' })).toBeVisible()
  await checkState(page, testInfo, '骨架')
})
"""


class Libraries(test_starters.Starter):
    def install(self, starter, title, case):
        self.prepare(starter, [CASES / "both", CASES / case])
        write(self.root, {"package/tool/page_rules.js": (REPO / "tool/page_rules.js").read_text(encoding="utf-8")})
        text = (REPO / "starters/README.md").read_text(encoding="utf-8")
        part = re.split(r"^##+ ", text.split(f"\n### {title}\n", 1)[1], flags=re.M)[0]
        files, more, commands = dict(FILE.findall(part)), MORE.findall(part), SHELL.findall(part)
        self.assertTrue(files and more and commands, part)
        write(self.root, files)
        for name, extra in more:
            self.swap(name, None, extra)
        for command in commands:
            self.sh(command)
        self.sh("pnpm typecheck && pnpm lint")

    def swap(self, name, old, new):
        """换掉一处；old 是 None 就加在末尾。返回换回去的函数。"""
        path = self.root / name
        text = path.read_text(encoding="utf-8")
        if old is not None:
            self.assertIn(old, text)
        path.write_text(text + "\n" + new if old is None else text.replace(old, new), encoding="utf-8")
        return lambda: path.write_text(text, encoding="utf-8")

    def passes(self, *files, count):
        report, code, _ = self.layer("e2e", *files)
        self.assertEqual(([t["status"] for t in report.tests], code, report.problems), (["passed"] * count, 0, []), report.tests)

    def works(self, *which):
        self.install(*which)
        self.passes(PAGE, COLOR, count=4)
        self.swap("app/tokens.css", "--color-primary: #1f6f43", "--color-primary: #7a3e9d")  # 只改一个变量
        self.passes(COLOR, count=1)

    def test_antd(self):
        self.works("node-next", "Ant Design", "antd")

    def test_shadcn(self):
        self.works("node-fastify-next", "shadcn/ui", "shadcn")


class Spoiled(Libraries):
    """改坏一处就红，说的正是那一处。"""
    test_antd = test_shadcn = None

    def red(self, says):
        report, code, _ = self.layer("e2e", PAGE)
        told = "\n".join(t["message"] for t in report.tests if t["status"].startswith("failed"))
        self.assertNotEqual(code, 0)
        self.assertRegex(told, says)

    def test_policy(self):
        self.install("node-next", "Ant Design", "antd")
        with self.subTest("样式的随机数去掉"):
            back = self.swap("proxy.ts", "style-src-elem 'self' 'nonce-${nonce}'", "style-src-elem 'self'")
            self.red("violates the following Content Security Policy directive")
            back()
        with self.subTest("脚本放开"):  # 有随机数时浏览器不理 unsafe-inline，页面上看不出来，只能看响应头
            self.swap("proxy.ts", "'strict-dynamic'", "'strict-dynamic' 'unsafe-inline'")
            self.red(r"script-src 'self' 'nonce' 'strict-dynamic' 'unsafe-inline'")


class Skeleton(test_starters.Starter):
    """什么都没装、tokens.css 也没有：放上标题和一段话，就过 axe 和页面规则。空的 <main /> 不行，axe 要一级标题。"""

    def test_first_open(self):
        self.prepare("node-next", [])
        write(self.root, {"app/page.tsx": FIRST, "tests/e2e/skeleton.spec.ts": SKELETON, "package/tool/page_rules.js": (REPO / "tool/page_rules.js").read_text(encoding="utf-8")})
        report, code, _ = self.layer("e2e", "tests/e2e/skeleton.spec.ts")
        self.assertEqual(([t["status"] for t in report.tests], code), (["passed"], 0), report.tests)


if __name__ == "__main__":
    unittest.main()
