"""哪块业务派哪几路评审，收口就评还是阶段末评；一定要试的；评过的块又改了。"""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import context  # noqa: F401
import plan
import review
import tries
from base import Project
from state import State
from support import GUARD, Case, behavior, card, three_starts, write


def page(ident, core="no"):
    return f"---\nid: {ident}\nroute: /{ident}\ntitle: 页 {ident}\nroles: 员工\ncore: {core}\nrequirements: R-001\noperations:\nstates: 默认\n---\n"


class Pack(unittest.TestCase):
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


class Who(Pack):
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

    def test_one_line_is_enough_for_speed(self):
        for risk, text, count in [("speed", "", 1), ("speed", "\n## 要防什么\n- 一万条，打开 1 秒以内\n", 0), ("speed, money", "\n## 要防什么\n- 一万条，打开 1 秒以内\n", 1)]:
            package = self.package({"T-01": (risk, "")}, [[["T-01"]]], building=False)
            path = package.dir / "tasks/T-01.md"
            path.write_text(path.read_text(encoding="utf-8").replace(GUARD, "") + text, encoding="utf-8")
            package.check_risk("T-01", package.tasks()["T-01"], "x")
            self.assertEqual(len(package.problems), count, risk + text)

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


MUST = {"id": "F1", "level": "must", "where": "src/app.py:2", "what": "会变负数", "repro": "take(9)", "expected": "拒绝"}


def mixed():
    """S-1 有三块：样板块 U-02 带页面，U-03 要快、有页面，U-04 碰钱。S-2 是最后一个，带核心页面，也要快。"""
    files = three_starts()
    files["acceptance.json"].append(behavior("B-006"))
    files["plan.json"]["starts"][1]["units"] += [{"id": "U-03", "title": "上限", "journeys": [], "tasks": ["T-03"]}, {"id": "U-04", "title": "下限", "journeys": [], "tasks": ["T-04"]}]
    files["plan.json"]["starts"][2]["units"] = [{"id": "U-05", "title": "上沿", "journeys": [], "tasks": ["T-05"]}]
    two = page("P-02", "yes").replace("roles: 员工", "roles: 员工, 主管")
    return {**files, "design/pages/P-01.md": page("P-01"), "design/pages/P-02.md": two,
            "tasks/T-02.md": card("T-02", "B-002, B-003", "T-01", pages="P-01"), "tasks/T-03.md": card("T-03", "B-004", "T-02", pages="P-01", risk="speed"),
            "tasks/T-04.md": card("T-04", "B-005", "T-03", risk="money"), "tasks/T-05.md": card("T-05", "B-006", "T-04", pages="P-02", risk="speed") + "\n## 要防什么\n- 灌一万条，打开 1 秒以内\n"}


class Flow(Case):
    def sent(self, subject, number=1):
        return sorted(p.name for p in (self.root / "construction" / ("audit" if subject == "audit" else f"reviews/{subject}")).glob(f"{number}-*") if p.is_dir())

    def sheet(self, folder):
        return (self.root / "construction" / folder / "CHECKLIST.md").read_text(encoding="utf-8")

    def test_from_the_sample_to_the_audit(self):
        self.load("closed", mixed())
        self.sample()
        self.card_three()
        self.ordexa("review", "U-03", ok=1, says=["收口就评的只有样板块和要 security 的", "跟 S-1 一起评（product、engineering、performance）", "review S-1"])
        self.assertIn("ordexa.py red T-04", self.ordexa("close", "U-03"), "阶段末才评，接着做")
        self.card_four()
        said = self.ordexa("close", "U-04")
        for text in ("它要马上评", "不用等，接着往下做", "ordexa.py review U-04"):
            self.assertIn(text, said)
        self.money()
        self.stage()
        self.last()

    def sample(self):
        """样板块第一轮有 must，改了，第二轮过。"""
        said = self.ordexa("review", "U-02")
        self.assertEqual(self.sent("U-02"), ["1-engineering", "1-product"])
        self.assertIn("ordexa.py rehearse", said, "写完请求接着往下做")
        said = self.ordexa("rehearse")
        self.assertIn("ordexa.py red T-03", said)
        self.assertIn("U-02 在等评审", said)
        self.assertEqual(self.sheet("reviews/U-02/1-product").splitlines()[2:], ["- A1 用“员工”登录一遍，从首页自己找路，走到 P-01", "- A2 旅程 J-01「走一遍」从头走到终态，每一步换成该做的角色"])
        self.assertIn("CHECKLIST.md`，2 条，编号 A1 到 A2。一开始就看", self.request("reviews/U-02/1-product"))
        self.assertNotIn("CHECKLIST", self.request("reviews/U-02/1-engineering"))
        self.answer(MUST, only="engineering")
        self.answer()
        self.ordexa("review", "U-02", ok=1, says=["会变负数", "reopen T-…"])
        self.assertIn("U-02 的评审要求修改", self.ordexa("next"))
        self.assertIn("第 2 轮", self.tidy("T-02", "F1 会变负数", {"src/app.py": self.T2[1]["src/app.py"] + "# 不会了\n"}))
        self.ordexa("review", "U-02", says="第 2 轮")
        self.assertEqual(self.sent("U-02", 2), ["2-engineering"])
        self.answer()
        self.assertIn("ordexa.py red T-03", self.ordexa("review", "U-02", says="评审过了"))

    def money(self):
        """要 security 的块：单子不写进请求；少一条、没试成却写 pass，都不收；没试成的下一轮只试它。"""
        self.ordexa("review", "U-04")
        self.assertEqual(self.sent("U-04"), ["1-engineering", "1-security"])
        request = self.request("reviews/U-04/1-security")
        for text in ("package/roles/reviewer-security.md", "3 条，编号 A1 到 A3。先看完代码", "（risk: money）"):
            self.assertIn(text, request)
        self.assertNotIn("库存只扣一次", request, "先看代码，单子里的话不能先露出来")
        self.assertIn("- A1 T-04「卡 T-04」：同一张单批两次：第二次拒绝，库存只扣一次\n- A2 T-04「卡 T-04」：员工批自己的单：403，单子不动", self.sheet("reviews/U-04/1-security"))
        self.ordexa("verify", ok=1)
        self.answer(only="engineering")
        rows = [{"what": "x", "command": "y", "result": "z"}] * 2
        some, every = [{**rows[0], "covers": ["A1", "A3"]}, *rows], [{**rows[0], "covers": ["A1", "A2", "A3"]}, *rows]
        cut = [{"item": "A2", "why": "没有主管的账号"}]
        for change, says in [({"checked": some}, "一定要试的少了 1 条：A2 T-04「卡 T-04」：员工批自己的单"), ({"checked": some, "not_tried": cut}, "有 1 条没试成（A2），却写了 pass"),
                             ({"checked": every, "not_tried": cut}, "却写了 pass"), ({"checked": some, "not_tried": [{"item": "A2"}]}, "没写全"), ({"checked": some, "not_tried": ["A2"]}, "not_tried 要是数组"),
                             ({"checked": [{**rows[0], "covers": ["A1", "A2", "A3", "A9"]}, *rows]}, "covers 里的 A9 请求里没有"), ({"checked": [{**rows[0], "covers": "A1"}, *rows]}, "covers 要是编号的数组"),
                             ({"checked": [*rows, rows[0], {"what": "只说试了", "covers": ["A1", "A2", "A3"]}]}, "一定要试的少了 3 条")]:
            with self.subTest(says):
                self.answer(**change)
                self.ordexa("review", "U-04", ok=1, says=["评审没过", says])
                (self.root / "construction/reviews/U-04/1-security/RESULT.json").unlink()
        self.answer({"id": "F1", "level": "should", "where": "src/app.py:1", "what": "名字可以更清楚"}, checked=some, not_tried=cut, verdict="changes")  # 只有建议，可有没试成的，照样没过
        self.ordexa("review", "U-04", ok=1, says=["还有没试成的：security 的 A2（没有主管的账号）", "review U-04"])
        self.assertIn("上一轮有没试成的", self.ordexa("next"))
        self.ordexa("close", "S-1", ok=1, says="U-04")
        self.ordexa("review", "U-04", says="第 2 轮")
        self.assertEqual(self.sent("U-04", 2), ["2-security"])
        self.assertEqual(self.sheet("reviews/U-04/2-security").splitlines()[2:], ["- A1 T-04「卡 T-04」：员工批自己的单：403，单子不动"])
        self.assertIn("只试上一轮没试成的", self.request("reviews/U-04/2-security"))
        self.answer()
        self.ordexa("review", "U-04", says="评审过了")

    def stage(self):
        """阶段末：没评过的照表派，评过的只列后来又改的，product 走整个 START。"""
        self.tidy("T-04", "名字不清楚", {"src/app.py": (self.root / "src/app.py").read_text(encoding="utf-8") + "# 清楚了\n"})
        self.assertIn("ordexa.py review S-1", self.ordexa("next"))
        self.ordexa("review", "S-1")
        self.assertEqual(self.sent("S-1"), ["1-engineering", "1-performance", "1-product"])
        engineering, product = self.request("reviews/S-1/1-engineering"), self.request("reviews/S-1/1-product")
        fresh, late = engineering.split("评审之后又改过的")
        for text in ("T-03.md", "里面夹着别的块的提交", "T-03 green"):
            self.assertIn(text, fresh)
        for text in ("T-02.md", "T-04.md", "T-04 "):
            self.assertNotIn(text, fresh)
        self.assertIn("S-1 › U-04 的 `package/tasks/T-04.md`：名字不清楚", late)
        self.assertNotIn("T-02", late, "第 2 轮看过了")
        self.assertIn("评什么：S-1「库存」", product)
        self.assertIn("旅程 J-01", self.sheet("reviews/S-1/1-product"))
        self.assertIn("- A1 T-03「卡 T-03」：资料没写数", self.sheet("reviews/S-1/1-performance"))
        self.answer()
        self.ordexa("review", "S-1", says="评审过了")
        self.assertIn("U-02 由 U-02 第 1 轮评审看，现在是第 2 轮，通过；U-03 由 S-1 第 1 轮评审看，通过；U-04 由 U-04 第 1 轮评审看，现在是第 2 轮，通过", self.ordexa("status"))
        self.ordexa("close", "S-1")

    def last(self):
        """最后一个 START 由终审看：有核心页面加 look，要快的加 performance，计划里有碰钱的，security 把整个系统再攻一次。"""
        code = (self.root / "src/app.py").read_text(encoding="utf-8")
        write(self.root, {"src/app.py": code + "high = 0\n"})
        self.card_done("T-05", {"tests/five.check": "B-006 上沿 | app.high == 7\n"}, {"src/app.py": code + "high = 7\n"})
        self.assertIn("ordexa.py verify", self.ordexa("close", "U-05"))
        self.ordexa("review", "U-05", ok=1, says="在最后一个 START，由终审看（product、look、engineering、performance）")
        self.ordexa("verify")
        self.ordexa("rehearse")
        self.ordexa("audit")
        self.assertEqual(self.sent("audit"), ["1-engineering", "1-final-auditor", "1-look", "1-performance", "1-product", "1-security"])
        self.assertIn("再攻一次", self.request("audit/1-security"))
        self.assertIn("做出这几页的卡：`package/tasks/T-05.md`\n", self.request("audit/1-look"))
        self.assertEqual([row[:10] for row in self.sheet("audit/1-security").splitlines()[2:]], ["- A1 T-04「", "- A2 T-04「", "- A3 T-04「"], "security 评过以后又改了，再攻一次；阶段末 engineering 看过不算")
        self.assertEqual(self.sheet("audit/1-performance").splitlines()[2:], ["- A1 T-05「卡 T-05」：灌一万条，打开 1 秒以内"])
        self.assertEqual(self.sheet("audit/1-product").splitlines()[2:], ["- A1 用“员工”登录一遍，从首页自己找路，走到 P-02", "- A2 用“主管”登录一遍，从首页自己找路，走到 P-02"])
        self.answer()
        self.assertIn("全部完成", self.ordexa("audit"))


class Audit(Pack):
    """终审 security 的单子：没攻过的、攻过又改了的、几块都写的表。"""

    def listed(self, new=(), work=(), asked=None):
        api = {"openapi": "3.1.0", "paths": {f"/{op}": {"post": {"operationId": op, "x-requirements": [], "x-caller": "worker", "x-tables": {"read": [], "write": writes}, "responses": {"200": {}}}} for op, writes in {"take": ["stock"], "receive": ["stock"], "count": ["stock", "log"], "note": ["memo", "log"], "edit": ["memo"]}.items()}}
        package = self.package({t: (risk, "") for t, risk in [("T-01", "none"), ("T-02", "none"), ("T-03", "money"), ("T-04", "none"), ("T-05", "none"), ("T-06", "access")]},
                               [[["T-01"]], [["T-02"], ["T-03"], ["T-04"]], [["T-05"], ["T-06"]]])
        plan_ = package.json("plan.json")
        for start in plan_["starts"]:
            for unit in start["units"]:
                unit["title"] = "块" + unit["id"][-1]
        ops = {"T-02": "take", "T-03": "receive", "T-04": "count, note", "T-05": "edit"}
        write(package.dir, {"plan.json": plan_, "design/api.json": api, "design/data.sql": "CREATE TABLE stock (id int);\nCREATE TABLE memo (id int);\n-- append: 都写\nCREATE TABLE log (id int);\n",
                            **{f"tasks/{t}.md": package.text(f"tasks/{t}.md").replace("operations: ", "operations: " + op) for t, op in ops.items()}})
        package = plan.Package(package.project)
        units = {u["id"]: u for s in package.plan() for u in s["units"]}
        asked = asked or [{"n": 1, "event": "review-asked", "task": "U-03", "roles": ["security"], "new": {"security": ["U-03"]}}]
        state = SimpleNamespace(package=package, plan=package.plan(), units=units, events=asked, answered={}, reviews={}, cards=lambda us: [t for u in us for t in units[u]["tasks"]],
                                tasks={t: SimpleNamespace(card=c) for t, c in package.tasks().items()}, work_of=lambda t: [{"n": n} for x, n in work if x == t])
        return list(tries.listed(state, "audit", "security", list(new), [], whole=True).values())

    def test_only_what_nobody_attacked(self):
        table = "表 stock：U-02「块2」、U-03「块3」、U-04「块4」都写。两块的动作同时来"
        rows = self.listed()
        self.assertEqual(len(rows), 1, "攻过的不再逐条列；memo 没有带风险的块写；log 谁都往里加")
        self.assertTrue(rows[0].startswith(table), rows[0])
        rows = self.listed(new=["U-06"], work=[("T-03", 5), ("T-02", 5)])
        self.assertEqual([r[:4] for r in rows], ["T-06"] * 3 + ["T-03"] * 3 + ["表 st"])
        first = {"n": 1, "event": "review-asked", "task": "U-03", "roles": ["security"], "new": {"security": ["U-03"]}}
        later = {"n": 7, "event": "review-asked", "task": "S-1", "roles": ["engineering"], "new": {"engineering": []}}
        self.assertEqual(len(self.listed(work=[("T-03", 5)], asked=[first, later])), 4, "阶段末只有 engineering 看过，不算")
        self.assertEqual(len(self.listed(work=[("T-03", 5)], asked=[first, {**first, "n": 7, "new": {"security": []}}])), 1, "第 2 轮 security 核对过")


class Words(unittest.TestCase):
    def test_speed(self):
        """写了几样的卡，只把说快慢的那几条给 performance；放在阶段末那一层的行为也算。"""
        dangers = ["同一张单批两次：只扣一次", "灌一万条，列表 800 ms 以内"]
        package = SimpleNamespace(tasks=lambda: {"T-01": {"title": "批准", "behaviors": ["B-001", "B-002"]}}, dangers=lambda t: dangers, risks=lambda: {"T-01": {"money", "speed"}},
                                  layers=lambda: {"unit": {}, "load": {"when": "stage"}},
                                  behaviors=lambda: {"B-001": {"title": "扣库存", "layer": "unit", "then": "对"}, "B-002": {"title": "打开列表", "layer": "load", "then": "95% 在 1 秒内"}})
        self.assertEqual(tries.speed(package, "T-01"), ["T-01「批准」：B-002 打开列表：95% 在 1 秒内", "T-01「批准」：灌一万条，列表 800 ms 以内"])

    def test_a_helper_unlike_the_one_in_the_package(self):
        with tempfile.TemporaryDirectory() as folder:
            root, home = Path(folder), "package/starter/tests/support/"
            write(root, {home + "axe.ts": "严", home + "page.ts": "严", "tests/support/axe.ts": "严", "tests/pages/check.ts": "松", "tests/pages/size.ts": "x"})
            state = SimpleNamespace(helpers=lambda: ["tests/support/axe.ts", "tests/pages/check.ts", "tests/pages/size.ts"],
                                    helpers_with=lambda name: ["tests/pages/check.ts"] if name == "checkState" else ["tests/support/axe.ts"])
            said = review.helper_lines(SimpleNamespace(root=root), state)
            self.assertEqual(said[-2:], ["- `git diff --no-index package/starter/tests/support/page.ts tests/pages/check.ts`", "- `tests/pages/size.ts`：助手引进来的，包里没有这一份，整份看"])
            self.assertIn("放松了什么", said[3])
            write(root, {"tests/pages/check.ts": "严"})
            state.helpers = lambda: ["tests/support/axe.ts", "tests/pages/check.ts"]
            self.assertEqual(review.helper_lines(SimpleNamespace(root=root), state), [])


if __name__ == "__main__":
    unittest.main()
