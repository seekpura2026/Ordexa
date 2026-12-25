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

    def passes(self, name, count, **more):
        self.kind = "playwright"
        report = self.layer(name, **more)
        self.assertEqual([t["title"] + "\n" + t["message"] for t in report.tests if t["status"] != "passed"] + report.problems, [])
        self.assertEqual(len(report.tests), count)

    def test_rules(self):
        self.passes("tests/pages/rules.spec.ts", len(list((CASES / "pages/rules").glob("*.html"))))

    def test_whole_page_and_speed(self):
        self.passes("tests/pages/whole.spec.ts", 1)
        self.passes("tests/pages/speed.spec.ts", 1)

    def test_helper(self):
        self.passes("tests/pages/helper.spec.ts", 9)

    def test_scrolled_into_view(self):
        """滚到才浮现的内容：每种宽度先从头滚到底再回来，毛病查得到。"""
        self.passes("tests/pages/scroll.spec.ts", 2)

    def test_meant_to_be_404_and_hash_routes(self):
        self.passes("tests/pages/meant.spec.ts", 2)

    def test_failure_reads_as_an_assertion(self):
        self.kind = "playwright"
        report = self.expect("tests/pages/told.spec.ts", {"B-401": "failed:assertion"})
        self.assertIn("- [raw-id] 390、768、1280 宽 p#who“申领人：undefined”", report.tests[0]["message"])

    def test_starters_share_the_helper(self):
        """每套模板的 page.ts、axe.ts 是同一份：尺寸从 ORDEXA_SIZES 读，默认的写在各自的 playwright.config.ts 里，package/ 自己往上找。"""
        for name in ("page.ts", "axe.ts"):
            found = {p.parts[-4]: p.read_bytes() for p in (REPO / "starters").glob(f"*/tests/support/{name}")}
            self.assertEqual(len(found), 4)
            self.assertEqual({n for n, data in found.items() if data != found["node-next"]}, set())

    def test_sizes_and_place(self):
        """尺寸由工具给：小程序那几种、放大到 200%；package/ 在上一层也找得到；主内容在不在第一屏，看最窄和最宽。"""
        self.passes("tests/pages/sizes.spec.ts", 2, env={"ORDEXA_SIZES": "320,900x640,900x640@2"})


if __name__ == "__main__":
    unittest.main()
