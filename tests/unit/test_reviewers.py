"""哪块业务派哪几路评审，收口就评还是阶段末评；一定要试的；评过的块又改了。"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import context  # noqa: F401
import plan
from support import GUARD, card, write


def page(ident, core="no"):
    return f"---\nid: {ident}\nroute: /{ident}\ntitle: 页 {ident}\nroles: 员工\ncore: {core}\nrequirements: R-001\noperations:\nstates: 默认\n---\n"


class Who(unittest.TestCase):
    """只读包，不跑命令。"""

    def package(self, cards, starts, building=True):
        """cards：{卡: (risk, pages)}；starts：[[块里的卡, …], …]，块从 U-01 编起。P-02 是核心页面。"""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        number, rows = 0, []
        for index, units in enumerate(starts):
            row = {"id": f"S-{index}", "units": []}
            for tasks in units:
                number += 1
                row["units"].append({"id": f"U-{number:02}", "tasks": tasks})
            rows.append(row)
        write(folder.name, {"plan.json": {"starts": rows}, "design/pages/P-01.md": page("P-01"), "design/pages/P-02.md": page("P-02", "yes"),
                            **{f"tasks/{t}.md": card(t, "B-001", risk=risk, pages=pages) for t, (risk, pages) in cards.items()}})
        return plan.Package(SimpleNamespace(package=Path(folder.name), root=Path(folder.name), building=building, remind=self.said.append, rel=str))

    def setUp(self):
        self.said = []

    def test_risks(self):
        package = self.package({"T-01": ("none", ""), "T-02": ("money, access", ""), "T-03": ("speed", ""), "T-04": ("high", ""), "T-05": ("normal", "")}, [[["T-01"]]])
        self.assertEqual(package.risks(), {"T-01": set(), "T-02": {"money", "access"}, "T-03": {"speed"}, "T-04": {"money", "access", "data", "outside"}, "T-05": set()})
        self.assertEqual(package.sample(), "", "只有 S-0")

    def test_blocks_of_one_start(self):
        """样板块之后，同一个 START 里有页面没风险、有风险没页面、两样都有、都没有、要快的、核心页面。"""
        package = self.package({"T-01": ("none", ""), "T-02": ("none", "P-02"), "T-03": ("none", "P-01"), "T-04": ("outside", ""), "T-05": ("money", "P-01"), "T-06": ("none", ""),
                                "T-07": ("speed", ""), "T-08": ("access, speed", "P-02")},
                               [[["T-01"]], [["T-02"], ["T-03"], ["T-04"], ["T-05"], ["T-06"], ["T-07"], ["T-08"]]])
        self.assertEqual(package.sample(), "U-02")
        now, stage = "now", "stage"
        for unit, roles in {
            "U-01": {}, "U-02": {"product": now, "look": now, "engineering": now}, "U-03": {"product": stage, "engineering": stage},
            "U-04": {"engineering": now, "security": now}, "U-05": {"product": now, "engineering": now, "security": now}, "U-06": {"engineering": stage},
            "U-07": {"engineering": stage, "performance": stage}, "U-08": {"product": now, "look": stage, "engineering": now, "security": now, "performance": stage},
        }.items():
            self.assertEqual(package.reviewers(unit), roles, unit)

    def test_the_sample_answers_for_the_skeleton(self):
        package = self.package({"T-01": ("access", "P-01"), "T-02": ("none", ""), "T-03": ("none", "")}, [[["T-01"]], [["T-02"]], [["T-03"]]])
        self.assertEqual(package.reviewers("U-01"), {})
        self.assertEqual(package.reviewers("U-02"), {"product": "now", "engineering": "now", "security": "now"})
        self.assertEqual(package.reviewers("U-03"), {"engineering": "stage"})

    def test_old_packages_only_get_a_reminder(self):
        for building in (True, False):
            package = self.package({"T-01": ("normal", ""), "T-02": ("high", "")}, [[["T-01"]], [["T-02"]]], building)
            path = package.dir / "tasks/T-02.md"
            path.write_text(path.read_text(encoding="utf-8").replace(GUARD, ""), encoding="utf-8")
            for ident, head in package.tasks().items():
                package.check_risk(ident, head, "x")
            self.assertEqual([len(package.problems), len(self.said)], [0, 1] if building else [2, 0])
            self.said.clear()

    def test_bullets(self):
        text = """## 要防什么（照着攻）
<!-- - 例子不算 -->
先说一句。
- 同一张单批两次：第二次拒绝，
  库存只扣一次
  - 小的也归它
1. 越权：403
2、负数

不算这一段。
### 迁移
* 重跑一遍：1.5 倍的数据也一样
1.5 倍不是编号
## 不做的
- 发货
"""
        self.assertEqual(plan.bullets(text, "要防什么"), ["同一张单批两次：第二次拒绝， 库存只扣一次 - 小的也归它", "越权：403", "负数", "重跑一遍：1.5 倍的数据也一样 1.5 倍不是编号"])
        self.assertEqual(plan.bullets("## 不做的\n- 发货\n", "要防什么"), [])


if __name__ == "__main__":
    unittest.main()
