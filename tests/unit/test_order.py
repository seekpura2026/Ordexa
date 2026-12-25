"""施工的顺序：样板块收口就评，阶段末评一次，评审在跑就接着做，最后一个由终审评。"""
import json
import unittest

import context  # noqa: F401
from support import Case, behavior, card, git, package_files, three_starts, write

MUST = {"id": "F1", "level": "must", "where": "src/app.py:2", "what": "会变负数", "repro": "take(9)", "expected": "拒绝"}
SHOULD = {**MUST, "id": "F2", "level": "should", "what": "名字可以更清楚"}


def pages(files):
    """让 T-02、T-03 带上页面，这样就有 product 一路。"""
    files.update({"tasks/T-02.md": card("T-02", "B-002, B-003", "T-01", pages="P-01"), "tasks/T-03.md": card("T-03", "B-004", "T-02", pages="P-01"),
                  "design/pages/P-01.md": "---\nid: P-01\nroute: /\ntitle: x\nroles: x\nrequirements: R-001\noperations:\nstates: 默认\n---\n"})
    return files


class Order(Case):
    def test_two_starts_from_first_red_to_the_end(self):
        self.build(exam=False)
        self.assertIn("ordexa.py exam", self.ordexa("next"))
        self.ordexa("exam")
        self.assertIn("ordexa.py red T-01", self.ordexa("next"))
        self.assertIn("ordexa.py close U-01", self.card_done("T-01", *self.T1))
        self.assertIn("ordexa.py close S-0", self.ordexa("close", "U-01"))
        self.assertIn("ordexa.py red T-02", self.ordexa("close", "S-0"), "S-0 不评审")
        self.assertEqual(git(self.root, "tag").split(), ["S-0"])
        self.card_two()
        self.assertIn("ordexa.py review U-02", self.ordexa("close", "U-02"), "样板块收口就评，在最后一个 START 也一样")
        self.ordexa("verify", ok=1, says="U-02 还没有评审")
        self.ordexa("review", "U-02", says="等评审")
        request = self.request("reviews/U-02/1-engineering")
        first = git(self.root, "log", "--format=%H", "--reverse").split()[0]
        for text in ("U-01", "T-01", "U-02", "T-02", "旅程 J-01", f"git diff {first[:12]}"):
            self.assertIn(text, request)
        self.answer()
        self.assertIn("ordexa.py verify", self.ordexa("review", "U-02"), "最后一个 START 不另评，也不单独收口")
        self.ordexa("review", "S-1", ok=1, says="终审就是它的评审")
        self.ordexa("close", "S-1", ok=1, says="由 verify 收口")
        self.assertIn("ordexa.py rehearse", self.ordexa("verify", says="S-1 也收口了"))
        self.assertEqual(git(self.root, "tag").split(), ["S-0", "S-1"])
        self.assertIn("ordexa.py audit", self.ordexa("rehearse"))
        self.ordexa("audit")
        self.assertFalse((self.root / "construction/audit/1-product").exists(), "没有页面")
        request = self.request("audit/1-final-auditor")
        self.assertIn("依次对照 `package/sources/`（负责人的原话）、`package/spec.md`、`package/acceptance.json`", request)
        self.assertNotIn("要看的块和卡", self.request("audit/1-engineering"), "都评过了，只看后来改的")
        self.answer()
        self.assertIn("全部完成", self.ordexa("audit"))
        self.assertEqual(git(self.root, "status", "--porcelain"), "")
        subjects = git(self.root, "log", "--format=%s", "--reverse")
        self.assertLess(subjects.index("T-02 red"), subjects.index("T-02 green"))

    def test_only_one_start(self):
        plan = package_files()["plan.json"]
        plan["starts"][0]["units"] += plan["starts"].pop()["units"]
        self.build({"plan.json": plan})
        self.card_done("T-01", *self.T1)
        self.ordexa("close", "U-01")
        self.card_two()
        self.assertIn("ordexa.py verify", self.ordexa("close", "U-02"))
        self.ordexa("verify")
        self.ordexa("rehearse", says=["没有上一版", "如实列出"])

    def test_verify_waits_for_every_start(self):
        self.load("asked")
        self.ordexa("verify", ok=1, says=["没通过", "S-1"])
        self.answer()
        self.ordexa("review", "U-02")
        self.ordexa("close", "S-1")
        self.ordexa("verify", ok=1, says=["没通过", "U-03"])


class Stage(Case):
    """中间的 START：S-1 做完、评过才能收口。"""

    def test_what_can_be_reviewed(self):
        self.load("ready", three_starts())
        self.ordexa("review", "T-02", ok=1, says=["不单独评一张卡", "它在 U-02"])
        for ident in ("S-0", "U-01"):
            self.ordexa("review", ident, ok=1, says=["不单独评", "跟样板块 U-02 一起评", "review U-02"])
        self.ordexa("review", "U-03", ok=1, says=["不单独评", "在最后一个 START，由终审看"])
        self.ordexa("review", "S-9", ok=1, says="计划里没有 S-9")
        self.ordexa("review", "U-02", ok=1, says="还没收口：U-02")
        self.ordexa("review", "S-1", ok=1, says="还有没收口的块：U-02")
        self.ordexa("done", "T-02")
        self.assertIn("ordexa.py review U-02", self.ordexa("close", "U-02"))
        write(self.root, {"随手.txt": "x"})
        self.ordexa("review", "U-02", ok=1, says="没提交")

    def test_first_review_covers_the_skeleton_too(self):
        self.load("closed")
        self.ordexa("close", "S-1", ok=1, says=["评审没过", "还没有评审"])
        self.ordexa("review", "U-02")
        request = self.request("reviews/U-02/1-engineering")
        first = git(self.root, "log", "--format=%H", "--reverse").split()[0]
        for text in ("S-0", "U-01", "T-01", "S-1", "U-02", "T-02", "旅程 J-01", f"git diff {first[:12]}"):
            self.assertIn(text, request)
        self.assertNotIn("T-03", request)
        self.answer()
        self.assertIn("ordexa.py rehearse", self.ordexa("review", "U-02", says="评审过了"), "样板块收口就做第一次部署演练")
        self.assertIn("ordexa.py close S-1", self.ordexa("rehearse"))
        self.ordexa("review", "S-1", ok=1, says=["每块都评过了，后来也没改", "close S-1"])
        self.ordexa("close", "S-1")

    def test_next_review_starts_where_the_last_one_did(self):
        more = three_starts()
        more["plan.json"]["starts"].append({"id": "S-3", "title": "下限", "goal": "g", "units": [{"id": "U-04", "title": "下限", "journeys": [], "tasks": ["T-04"]}]})
        more["plan.json"]["starts"][2]["units"][0]["tasks"] = ["T-03"]
        self.load("closed", more)
        self.passed("U-02")
        self.ordexa("close", "S-1")
        self.card_three()
        self.ordexa("close", "U-03")
        self.ordexa("review", "S-2")
        request = self.request("reviews/S-2/1-engineering")
        self.assertIn(f"git diff {self.log_rows('review-asked')[0]['commit'][:12]}", request)
        self.assertNotIn("T-01", request)
        self.assertNotIn("T-02.md", request)

    def test_goes_on_while_the_review_runs(self):
        self.load("closed")
        self.assertIn("ordexa.py rehearse", self.ordexa("review", "U-02"))
        said = self.ordexa("rehearse")
        for text in ("ordexa.py red T-03", "U-02 在等评审", "construction/reviews/U-02/1-engineering/REQUEST.md", "review U-02"):
            self.assertIn(text, said)
        write(self.root, {**self.T3[0], "src/app.py": self.T2[1]["src/app.py"] + "limit = 0\n"})
        self.ordexa("red", "T-03")
        self.assertNotIn("交回来了", self.ordexa("next"))
        self.answer(MUST)
        said = self.ordexa("next")
        self.assertIn("ordexa.py green T-03", said, "手上这张卡先做完")
        self.assertIn("U-02 的评审交回来了，这张关了就处理", said)
        write(self.root, self.T3[1])
        self.ordexa("green", "T-03")
        self.ordexa("refactor", "T-03")
        said = self.ordexa("done", "T-03")
        self.assertIn("ordexa.py review U-02", said, "先处理评审，再做 T-04")
        self.assertNotIn("T-04", said)
        self.ordexa("review", "U-02", ok=1, says="会变负数")
        self.assertIn("reopen T-…", self.ordexa("next"))

    def test_nothing_left_but_waiting(self):
        self.load("asked")
        self.card_three()
        self.card_four()
        said = self.ordexa("close", "U-03")
        self.assertIn("等评审", said)
        self.assertIn("reviews/U-02/1-engineering/REQUEST.md", said)
        self.assertNotIn("ordexa.py verify", said)

    def test_half_done_card_comes_before_a_reopened_one(self):
        self.load("asked")
        write(self.root, {**self.T3[0], "src/app.py": self.T2[1]["src/app.py"] + "limit = 0\n"})
        self.ordexa("red", "T-03")
        self.ordexa("reopen", "T-01", "想起来有个毛病", "--tidy")
        self.assertIn("ordexa.py green T-03", self.ordexa("next"))

    def test_second_round_only_for_the_one_with_a_must(self):
        self.load("closed", pages(three_starts()))
        self.ordexa("review", "U-02")
        self.answer({**MUST, "what": "看不到库存"}, only="1-product")
        self.answer(SHOULD, only="1-engineering")
        self.ordexa("review", "U-02", ok=1, says="看不到库存")
        self.ordexa("review", "U-02", ok=1, says=["还有没解决的 must", "看不到库存"])
        self.ordexa("close", "S-1", ok=1, says="看不到库存")
        write(self.root, {"src/more.py": "x = 1\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "没有重开卡就改了")
        self.ordexa("review", "U-02", ok=1, says="看不到库存")
        said = self.tidy("T-02", "F1 看不到库存", {"src/app.py": self.T2[1]["src/app.py"] + "# 看得到了\n"})
        self.assertIn("ordexa.py review U-02", said)
        self.assertIn("第 2 轮", said)
        self.ordexa("close", "S-1", ok=1, says="改过之后还没有再评")
        self.ordexa("review", "U-02", says="第 2 轮")
        folder = self.root / "construction/reviews/U-02"
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["1-engineering", "1-product", "2-product"])
        request = self.request("reviews/U-02/2-product")
        for text in ("只核对", "看不到库存", "丢数据、越权、算错、用不了", "T-02 refactor", "没有重开卡就改了", "1-product/RESULT.json"):
            self.assertIn(text, request)
        self.assertNotIn("1-engineering/RESULT.json", request)
        self.answer()
        self.ordexa("review", "U-02", says="第 2 轮评审过了")
        self.ordexa("close", "S-1")

    def test_other_starts_stay_out_of_the_second_round(self):
        self.load("asked")
        self.card_three()
        self.answer(MUST)
        self.ordexa("review", "U-02", ok=1)
        self.tidy("T-02", "F1 会变负数", {"src/app.py": self.T3[1]["src/app.py"] + "# 不会了\n"})
        self.ordexa("review", "U-02", says="第 2 轮")
        request = self.request("reviews/U-02/2-engineering")
        self.assertIn("T-02 refactor", request)
        self.assertNotIn("T-03", request)
        self.assertNotIn("three.check", request.split("## 怎么把项目跑起来")[0])

    def test_passed_is_passed(self):
        self.load("asked")
        self.answer()
        self.ordexa("review", "U-02")
        self.ordexa("rehearse")
        said = self.tidy("T-02", "名字不清楚", {"src/app.py": self.T2[1]["src/app.py"] + "# 清楚了\n"})
        self.ordexa("review", "U-02", says="已经过了")
        self.assertIn("ordexa.py review S-1", said, "块不用再评，改过的留到阶段末看")
        self.ordexa("review", "S-1")
        request = self.request("reviews/S-1/1-engineering")
        for text in ("S-1 › U-02 的 `package/tasks/T-02.md`：名字不清楚。文件：`src/app.py`", "git show"):
            self.assertIn(text, request)
        self.assertNotIn("要看的块和卡", request)
        self.answer()
        self.ordexa("review", "S-1")
        self.tidy("T-02", "名字还不清楚", {"src/app.py": self.T2[1]["src/app.py"] + "# 清楚了吧\n"})
        self.assertIn("ordexa.py red T-03", self.ordexa("close", "S-1"), "阶段末也过了，改过不用再评")
        said = self.tidy("T-01", "再改一处", {"src/app.py": self.T2[1]["src/app.py"] + "# 更清楚了\n"})
        self.assertIn("ordexa.py red T-03", said, "块再收口一次，START 不用")
        self.ordexa("review", "U-02", says="已经过了")

    def test_dispute(self):
        self.load("asked")
        self.answer(MUST)
        self.ordexa("review", "U-02", ok=1)
        write(self.root, {"construction/reviews/U-02/1-engineering/DISPUTE.md": "规格没要求拦"})
        self.ordexa("review", "U-02", says="1-engineering-ruling")
        self.assertIn("ruling/REQUEST.md", self.ordexa("next"))
        self.answer()
        self.ordexa("review", "U-02", says="评审过了")
        self.ordexa("close", "S-1")


class Suggestions(Case):
    """只有建议的，写了 changes 也算过；过没过照内容算，不看写的那个字。"""

    def rewrite(self, **change):
        """把最近那条评审日志改成旧工具写下的样子。"""
        path = self.root / "construction/log.jsonl"
        rows = path.read_text(encoding="utf-8").splitlines()
        at = max(i for i, line in enumerate(rows) if json.loads(line)["event"] == "review")
        rows[at] = json.dumps({**json.loads(rows[at]), "verdict": "changes", "ok": False, **change}, ensure_ascii=False)
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        git(self.root, "commit", "-qam", "旧工具写的日志")

    def test_changes_with_nothing_but_suggestions(self):
        self.load("asked")
        self.answer({**SHOULD, "id": "F1", "what": "少一句注释"}, SHOULD, verdict="changes")
        said = self.ordexa("review", "U-02", says=["建议改（不拦）：F1 少一句注释；F2 名字可以更清楚", "engineering：F1、F2 都是建议，没有 must，这一份算过", "第 1 轮评审过了"])
        self.assertNotIn("第 2 轮", said)
        row = self.log_rows("review")[-1]
        self.assertEqual((row["verdict"], [x["id"] for x in row["should"]]), ("pass", ["F1", "F2"]))
        self.assertNotIn("review U-02", self.ordexa("next"))
        self.assertIn("名字可以更清楚", self.ordexa("status").split("## 评审的建议")[1])
        self.ordexa("review", "U-02", says="已经过了")
        self.ordexa("close", "S-1")

    def test_one_must_and_one_suggestion(self):
        self.load("closed", pages(three_starts()))
        self.ordexa("review", "U-02")
        self.answer(MUST, only="1-product")
        self.answer(SHOULD, only="1-engineering", verdict="changes")
        self.ordexa("review", "U-02", ok=1, says=["会变负数", "这一份算过"])
        said = self.ordexa("review", "U-02", ok=1, says="会变负数")
        self.assertNotIn("1-engineering", said)
        self.tidy("T-02", "F1 会变负数", {"src/app.py": self.T2[1]["src/app.py"] + "# 不会了\n"})
        self.ordexa("review", "U-02", says="第 2 轮")
        self.assertEqual([p.name for p in (self.root / "construction/reviews/U-02").glob("2-*")], ["2-product"])

    def test_audit(self):
        self.load("audit")
        self.ordexa("audit")
        self.answer(SHOULD, verdict="changes")
        self.assertIn("全部完成", self.ordexa("audit", says="这一份算过"))

    def test_audit_with_one_must(self):
        self.load("audit")
        self.ordexa("audit")
        self.answer(MUST, only="1-engineering")
        self.answer(SHOULD, only="1-final", verdict="changes")
        self.ordexa("audit", ok=1, says="会变负数")
        self.tidy("T-03", "F1 会变负数", {"src/app.py": self.T3[1]["src/app.py"] + "low = 1\n# 不会了\n"})
        self.ordexa("verify")
        self.ordexa("rehearse")
        self.ordexa("audit", says="第 2 轮")
        self.assertEqual([p.name for p in (self.root / "construction/audit").glob("2-*")], ["2-engineering"])

    def test_a_ruling(self):
        self.load("asked")
        self.answer(MUST)
        self.ordexa("review", "U-02", ok=1)
        write(self.root, {"construction/reviews/U-02/1-engineering/DISPUTE.md": "规格没要求拦"})
        self.ordexa("review", "U-02", says="1-engineering-ruling")
        self.answer(SHOULD, verdict="changes")
        self.ordexa("review", "U-02", says=["这一份算过", "评审过了"])

    def test_old_log(self):
        """旧工具照字面记成 changes 的：没有 must 就算过，不用再送一轮；有没试成的还是没过。"""
        self.load("asked")
        self.answer(SHOULD)
        self.ordexa("review", "U-02")
        self.rewrite(not_tried=[{"item": "A1", "why": "没有账号"}])
        self.assertIn("review U-02", self.ordexa("next"))
        self.ordexa("close", "S-1", ok=1, says="U-02")
        self.rewrite(not_tried=[])
        self.assertNotIn("review U-02", self.ordexa("next"))
        self.ordexa("review", "U-02", says="已经过了")
        self.ordexa("close", "S-1")


class Previous(Case):
    def test_as_it_was_when_sent_to_review(self):
        """S-1 等评审时 S-2 全做完了：S-1 收口时的代码和现在一样，上一版用它送评审时的，不退到只有骨架的 S-0。"""
        self.load("asked")
        self.card_three()
        self.card_four()
        self.ordexa("close", "U-03")
        self.answer()
        self.ordexa("review", "U-02")
        self.ordexa("close", "S-1")
        self.ordexa("verify")
        self.ordexa("rehearse", says="上一版：U-02 第 1 轮送评审时的提交")
        self.assertEqual(self.log_rows("rehearse")[-1]["previous"], self.log_rows("review-asked")[-1]["commit"])
        self.ordexa("audit")
        self.assertIn("上一版：U-02 第 1 轮送评审时的提交", self.request("audit/1-final-auditor"))


class Audit(Case):
    """终审三路一起；评审之后又改过的，终审一起看。"""

    def ready(self):
        self.ordexa("verify")
        self.ordexa("rehearse")

    def test_three_at_once_and_what_changed_after_the_review(self):
        self.load("audit", pages(three_starts()))
        self.tidy("T-02", "名字不清楚", {"src/app.py": self.T3[1]["src/app.py"] + "low = 1  # 清楚了\n"})
        self.ordexa("audit", ok=1, says="verify 和 rehearse")
        self.ready()
        self.ordexa("audit")
        for role in ("product", "engineering", "final-auditor"):
            request = self.request(f"audit/1-{role}")
            later = request.split("评审之后又改过的")[1]
            for text in ("T-02", "名字不清楚", "src/app.py"):
                self.assertIn(text, later)
        own = self.request("audit/1-product").split("评审之后又改过的")[0]
        self.assertIn("T-03.md", own)
        self.assertNotIn("T-02.md", own, "S-1 评过了，只在后面列改动")
        clones = {self.request(f"audit/1-{r}").split("干净克隆在 `")[1].split("`")[0] for r in ("product", "engineering", "final-auditor")}
        self.assertEqual(len(clones), 3)
        said = self.ordexa("next")
        for role in ("product", "engineering", "final-auditor"):
            self.assertIn(f"audit/1-{role}/REQUEST.md", said)

    def test_second_round_and_change_after_passing(self):
        self.load("audit")
        self.ordexa("audit")
        self.answer(MUST, only="1-engineering")
        self.answer(only="1-final")
        self.ordexa("audit", ok=1, says="会变负数")
        self.ordexa("audit", ok=1, says=["重开那张卡来改", "加进最相关的卡", "真是一块新东西才开新卡"])
        self.ordexa("next", says=["终审查出了问题", "ordexa.py reopen T-…", "加进最相关的卡"])
        self.ordexa("rehearse")
        self.ordexa("audit", ok=1, says="会变负数")
        code = self.T3[1]["src/app.py"] + "low = 1\n"
        self.assertIn("ordexa.py verify", self.tidy("T-03", "F1 会变负数", {"src/app.py": code + "# 不会了\n"}))
        self.ready()
        self.ordexa("audit", says="第 2 轮")
        self.assertEqual(sorted(p.name for p in (self.root / "construction/audit").glob("2-*")), ["2-engineering"])
        self.assertIn("只核对", self.request("audit/2-engineering"))
        self.answer()
        self.assertIn("全部完成", self.ordexa("audit"))
        self.assertIn("ordexa.py verify", self.tidy("T-03", "再改一处", {"src/app.py": code + "# 又改了\n"}))
        self.ready()
        self.assertIn("ordexa.py audit", self.ordexa("next"))
        self.ordexa("audit", says="第 3 轮")
        self.assertEqual(sorted(p.name for p in (self.root / "construction/audit").glob("3-*")), ["3-final-auditor"])
        request = self.request("audit/3-final-auditor")
        self.assertIn("只看改动", request)
        self.assertIn("F1 会变负数", request, "它上次看的是第 1 轮，第 2 轮的改动它也没看过")
        self.answer()
        self.assertIn("全部完成", self.ordexa("audit"))

    def test_suggestions_are_listed(self):
        self.load("asked")
        self.answer(SHOULD)
        self.ordexa("review", "U-02")
        said = self.ordexa("status").split("## 评审的建议")[1]
        for text in ("F2", "src/app.py:2", "名字可以更清楚", "U-02 第 1 轮 engineering"):
            self.assertIn(text, said)
        self.ordexa("close", "S-1")
        self.card_three()
        self.assertNotIn("1 条建议", self.ordexa("next"))
        self.card_four()
        self.ordexa("close", "U-03")
        said = self.ordexa("next")
        for text in ("1 条建议", "已知问题", "ordexa.py verify"):
            self.assertIn(text, said)


class AfterAudit(Case):
    """终审以后又加的：整个 START 要有工程评审看过，一两张卡照旧。"""

    ready = Audit.ready

    def test_starts_added_after_the_audit_are_not_reviewed_alone(self):
        self.load("all")
        self.ordexa("rehearse")
        self.ordexa("audit")
        self.answer(MUST, only="1-final")
        self.answer(only="1-engineering")
        self.ordexa("audit", ok=1)

        def add(package):
            for name, content in three_starts().items():
                write(package, {name: content})
            plan = json.loads((package / "plan.json").read_text(encoding="utf-8"))
            tasks = plan["starts"][2]["units"][0].pop("tasks")
            plan["starts"][2]["units"][0]["tasks"] = tasks[:1]
            plan["starts"].append({"id": "S-3", "title": "下限", "goal": "g", "units": [{"id": "U-04", "title": "下限", "journeys": [], "tasks": tasks[1:]}]})
            write(package, {"plan.json": plan})
        self.assertIn("red T-03", self.change("终审的发现", add))
        self.card_three()
        self.assertIn("ordexa.py close S-2", self.ordexa("close", "U-03"))
        self.ordexa("close", "S-2")
        self.card_four()
        self.assertIn("ordexa.py verify", self.ordexa("close", "U-04"))
        self.ordexa("verify", says="S-3 也收口了")
        self.ordexa("rehearse", says="上一版：S-2")
        self.ordexa("audit", says="第 2 轮")
        self.assertEqual(self.round(2), ["2-engineering", "2-final-auditor"])
        self.assertIn("T-04", self.request("audit/2-final-auditor"))
        for text in ("S-2「", "S-3「", "T-03.md", "T-04.md"):
            self.assertIn(text, self.request("audit/2-engineering"))

    def round(self, number):
        return sorted(p.name for p in (self.root / "construction/audit").glob(f"{number}-*"))

    def add_card_five(self, start, page=""):
        """终审以后加一张卡：放进新的 START，或者塞进已经评过的。"""
        def add(package):
            for name, edit in (("acceptance.json", lambda d: d.append(behavior("B-006"))), ("plan.json", lambda d: self.place(d, start))):
                data = json.loads((package / name).read_text(encoding="utf-8"))
                edit(data)
                write(package, {name: data})
            write(package, {"tasks/T-05.md": card("T-05", "B-006", "T-04", pages=page)})
        if page:  # 测试用的假页面过不了查漏，直接摆好
            add(self.root / "package")
            self.stamp()
            git(self.root, "add", "-A")
            git(self.root, "commit", "-qm", "change: 再要一期")
        else:
            self.change("再要一期", add)
        code = (self.root / "src/app.py").read_text(encoding="utf-8")
        write(self.root, {"src/app.py": code + "high = 0\n"})
        self.card_done("T-05", {"tests/five.check": "B-006 上沿 | app.high == 7\n"}, {"src/app.py": code + "high = 7\n"})
        self.ordexa("close", "U-04" if start == "S-3" else "U-03")
        self.ready()

    def place(self, plan, start):
        if start == "S-3":
            plan["starts"].append({"id": "S-3", "title": "上沿", "goal": "g", "units": [{"id": "U-04", "title": "上沿", "journeys": [], "tasks": ["T-05"]}]})
        else:
            plan["starts"][2]["units"][0]["tasks"].append("T-05")

    def test_a_whole_start_added_after_passing_is_reviewed(self):
        self.load("audit")
        self.ordexa("audit")
        self.answer()
        self.ordexa("audit")
        first = self.log_rows("review-asked")[-1]["commit"]
        self.add_card_five("S-3")
        self.ordexa("audit", says="第 2 轮")
        self.assertEqual(self.round(2), ["2-engineering", "2-final-auditor"])
        request = self.request("audit/2-engineering")
        for text in ("S-3「上沿」", "U-04", "T-05.md", f"git diff {first[:12]}", "five.check"):
            self.assertIn(text, request)
        for text in ("T-01.md", "T-02.md", "T-03.md", "three.check", "只核对", "只看改动"):
            self.assertNotIn(text, request.split("## 怎么把项目跑起来")[0], "早评过的不再列")
        self.assertIn("只看改动", self.request("audit/2-final-auditor"))
        self.answer()
        self.assertIn("全部完成", self.ordexa("audit"))
        status = self.ordexa("status")
        self.assertIn("由 audit 第 2 轮评审看，通过", status.split("## S-3")[1])
        self.assertIn("由 audit 第 1 轮评审看，现在是第 2 轮，通过", status.split("## S-2")[1].split("## S-3")[0])
        code = (self.root / "src/app.py").read_text(encoding="utf-8")
        self.tidy("T-05", "名字不清楚", {"src/app.py": code + "# 清楚了\n"})
        self.ready()
        self.ordexa("audit", says="第 3 轮")
        self.assertEqual(self.round(3), ["3-final-auditor"], "S-3 看过了")

    def test_one_more_card_in_a_reviewed_start(self):
        self.load("audit")
        self.ordexa("audit")
        self.answer()
        self.ordexa("audit")
        self.add_card_five("S-2")
        self.ordexa("audit", says="第 2 轮")
        self.assertEqual(self.round(2), ["2-final-auditor"])

    def test_a_must_and_a_new_start_in_one_request(self):
        self.load("audit", pages(three_starts()))
        self.ordexa("audit")
        self.answer(MUST, only="1-product")
        self.answer()
        self.ordexa("audit", ok=1)
        first = self.log_rows("review-asked")[-1]["commit"]
        self.tidy("T-03", "F1 会变负数", {"src/app.py": (self.root / "src/app.py").read_text(encoding="utf-8") + "# 不会了\n"})
        self.add_card_five("S-3", page="P-01")
        self.ordexa("audit", says="第 2 轮")
        self.assertEqual(self.round(2), ["2-engineering", "2-product"])
        both, new = self.request("audit/2-product"), self.request("audit/2-engineering")
        check, _, added = both.partition("后来加的，")
        for text in ("只核对上一轮的 must", "F1 会变负数", "T-03 refactor"):
            self.assertIn(text, check)
        self.assertNotIn("T-05 green", check, "新 START 的改动只在它那一段里")
        for text in ("U-04", "T-05.md", first[:12]):
            self.assertIn(text, added)
            self.assertIn(text, new)
        self.assertNotIn("只核对", new)


if __name__ == "__main__":
    unittest.main()
