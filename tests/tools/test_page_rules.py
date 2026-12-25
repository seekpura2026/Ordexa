"""页面规则和起步模板里的 checkState：每条规则的坏样子抓得住，长得像、其实没问题的不报。

要 node、pnpm 和装好的 Chromium（见 tests/README.md）。小页面在 cases/pages/，网站用 page.route 冒充，不开端口。
"""
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_real_tools import CASES, STARTER, RealTools  # noqa: E402
from support import REPO, write  # noqa: E402

CONFIG = """import { defineConfig } from '@playwright/test'
export default defineConfig({ testDir: 'tests', workers: 2, fullyParallel: true })
"""


class PageRules(RealTools):
    kind, command = "pages", "pnpm exec playwright test"

    def setUp(self):
        super().setUp()
        for source, target in ((CASES / "pages", "tests/pages"), (CASES / "pages/design", "package/design"), (STARTER / "tests/support", "tests/support")):
            shutil.copytree(str(source), str(self.root / target))
        (self.root / "package/tool").mkdir()
        shutil.copyfile(str(REPO / "tool/page_rules.js"), str(self.root / "package/tool/page_rules.js"))
        write(self.root, {"playwright.config.ts": CONFIG})

    def passes(self, name, count):
        self.kind = "playwright"
        report = self.layer(name)
        self.assertEqual([t["title"] + "\n" + t["message"] for t in report.tests if t["status"] != "passed"] + report.problems, [])
        self.assertEqual(len(report.tests), count)

    def test_rules(self):
        self.passes("tests/pages/rules.spec.ts", len(list((CASES / "pages/rules").glob("*.html"))))

    def test_whole_page_and_speed(self):
        self.passes("tests/pages/whole.spec.ts", 1)
        self.passes("tests/pages/speed.spec.ts", 1)

    def test_helper(self):
        self.passes("tests/pages/helper.spec.ts", 9)

    def test_failure_reads_as_an_assertion(self):
        self.kind = "playwright"
        report = self.expect("tests/pages/told.spec.ts", {"B-401": "failed:assertion"})
        self.assertIn("- [raw-id] 390、768、1280 宽 p#who“申领人：undefined”", report.tests[0]["message"])

    def test_both_starters_share_the_helper(self):
        for name in ("page.ts", "axe.ts"):
            self.assertEqual((REPO / "starters/node-next/tests/support" / name).read_bytes(), (REPO / "starters/node-fastify-next/tests/support" / name).read_bytes())


if __name__ == "__main__":
    unittest.main()
