"""页面打分：格式、两份取低的、核心页面拦住、普通页面修两轮再记账。"""
import unittest

import context  # noqa: F401
import score
from support import Case, card, three_starts, write

LOW = [4, 4, 4, 2, 4, 4, 4, 4, 4, 4]    # 颜色 2 分，平均 3.8
SOSO = [3, 3, 4, 4, 4, 4, 4, 4, 4, 4]   # 没有低于 3 的，平均 3.8
FULL = [4] * 10


def page(ident, core="no"):
    return f"---\nid: {ident}\nroute: /{ident}\ntitle: 页 {ident}\nroles: x\ncore: {core}\nrequirements: R-001\noperations:\nstates: 默认\n---\n"


def files(core="yes"):
    """P-01 是核心页面，P-02 不是；都在 S-1。S-2 又动了 P-02。"""
    return {**three_starts(), "tasks/T-02.md": card("T-02", "B-002, B-003", "T-01", pages="P-01, P-02"), "tasks/T-03.md": card("T-03", "B-004", "T-02", pages="P-02"),
            "design/pages/P-01.md": page("P-01", core), "design/pages/P-02.md": page("P-02")}


def must(what, ident="F1"):
    return {"id": ident, "level": "must", "where": "src/app.py:1", "what": what, "repro": "打开看", "expected": "改"}


class Score(Case):
    def judged(self, *says, ok=1):
        return self.ordexa("review", "U-02", ok=ok, says=says)

    def redo(self, only):
        for path in (self.root / "construction/reviews/U-02").glob(f"*{only}*/RESULT.json"):
            path.unlink()

    def fixed(self, number):
        """照发现改过一次，写出下一轮请求。"""
        self.tidy("T-02", "照打分改", {"src/app.py": f"stock = 5\ndef take(n): return stock - n\n# {number}\n"})
        self.ordexa("review", "U-02", says=f"第 {number} 轮")

    def rounds(self, number):
        return sorted(p.name for p in (self.root / "construction/reviews/U-02").glob(f"{number}-*"))

    def test_who_and_what_the_request_says(self):
        self.load("asked", files())
        self.assertEqual(self.rounds(1), ["1-engineering", "1-look", "1-product"])
        product, look, engineering = (self.request(f"reviews/U-02/1-{r}") for r in ("product", "look", "engineering"))
        for text in ("P-01「页 P-01」（核心页面）、P-02「页 P-02」", "信息层级、布局留白、字、颜色、组件细节、前后一致、动线、手机上、文案、整体气质"):
            self.assertIn(text, product)
        self.assertIn("一页不能少：P-01「页 P-01」（核心页面）\n", look)
        for text in ("package/roles/reviewer-look.md", "只看核心页面 P-01"):
            self.assertIn(text, look)
        self.assertNotIn("git diff", look)
        self.assertNotIn("页面打分", engineering)
        self.assertNotIn('"pages"', engineering)

    def test_no_core_page_no_look(self):
        self.load("asked", files("no"))
        self.assertEqual(self.rounds(1), ["1-engineering", "1-product"])

    def test_scores_that_do_not_count(self):
        self.load("asked", files())
        write(self.root, {"construction/shots/P-01/默认-主管-390.jpg": "x"})
        self.answer(only="engineering")
        self.answer(only="look")
        one, two = ({"page": p, "scores": FULL, "worst": f"{p}/默认-主管-390.jpg", "fix": "大一号"} for p in ("P-01", "P-02"))
        for rows, says in [
            ([one], "少打了 1 页的分：P-02"), ([], "少打了 2 页的分：P-01、P-02"), (None, "pages 要是数组"), ([one, one, two], "P-01 打了两次分"),
            ([one, {**two, "scores": [4] * 9}], "P-02 要打十项，写了 9 项"), ([one, {**two, "scores": "4"}], "P-02 要打十项，写了 0 项"),
            ([one, {**two, "scores": [6] + [4] * 9}], "P-02 的信息层级写的是 6"), ([one, {**two, "scores": [4] * 9 + [3.5]}], "P-02 的整体气质写的是 3.5"),
            ([one, {**two, "scores": [-1] + [4] * 9}], "写的是 -1"), ([one, {**two, "scores": [True] + [4] * 9}], "写的是 True"),
            ([one, {**two, "fix": ""}], "P-02 没写全 worst 和 fix"), ([{**one, "worst": "P-01/没有-390.jpg"}, two], "截图不存在：P-01/没有-390.jpg"),
        ]:
            with self.subTest(says):
                self.answer(pages=rows)
                self.judged("评审没过", says)
                self.redo("product")
        write(self.root, {"construction/reviews/U-02/1-product/弹窗.png": "x"})
        self.answer(pages=[{**one, "worst": "弹窗.png"}, {**two, "scores": LOW}])
        self.judged("P-02 有低于 3 分的", "没有写成 must")  # 自己截的那张认了，只剩这一条
        self.redo("product")
        write(self.root, {"construction/reviews/U-02/1-product/长页.png": "x" * (1 << 20) + "x"})
        self.answer(pages=[{**one, "worst": f"{self.root}/construction/shots/P-01/默认-主管-390.jpg"}, two])
        self.judged("评审过了", "1-product/ 里的 长页.png 超过 1 MB", "存小一点的 jpg", ok=0)

    def test_core_page_blocks_until_it_is_good(self):
        self.load("asked", files())
        self.answer(only="engineering")
        for scores, says in [(LOW, ["核心页面 P-01 不够分，不收 pass", "平均 3.8，颜色 2 分", "最差的那屏 P-01/默认-390.jpg"]), (SOSO, ["不收 pass", "平均 3.8，信息层级 3 分、布局留白 3 分"])]:
            self.answer(only="look", scores={"P-01": scores})
            self.judged(*says)
            self.redo("look")
        self.answer(must("别的毛病"), only="look", scores={"P-01": LOW})
        self.judged("又没有写成 must", "“P-01 颜色 2 分”")
        self.redo("look")
        self.answer({**must("P-01 颜色 2 分：太灰"), "level": "should"}, only="look", scores={"P-01": LOW}, verdict="changes")
        self.assertNotIn("这一份算过", self.judged("又没有写成 must"))
        self.redo("look")
        self.answer(only="product")
        self.answer(must("P-01 颜色 2 分：太灰"), scores={"P-01": LOW})
        self.judged("F1 P-01 颜色 2 分：太灰")
        self.assertIn("| P-01（核心） | 3.8 | 4 | 4 | 4 | 2 |", self.ordexa("status"))
        for number in (2, 3, 4):  # 核心页面不记账，几轮都拦
            self.fixed(number)
            self.assertEqual(self.rounds(number), [f"{number}-look"])
            self.assertNotIn("不用写 must", self.request(f"reviews/U-02/{number}-look"))
            self.answer(scores={"P-01": LOW})
            self.judged("不收 pass")
            self.redo(f"{number}-look")
            self.answer(must("P-01 颜色 2 分：太灰"), scores={"P-01": LOW})
            self.judged("太灰")
        self.fixed(5)
        self.answer()
        self.judged("评审过了", ok=0)
        self.assertIn("| P-01（核心） | 4.0 |", self.ordexa("status"))

    def test_the_lower_of_the_two(self):
        self.load("asked", files())
        self.answer(only="engineering")
        self.answer(only="product", scores={"P-01": [3, 5] + [4] * 8})
        self.judged("还没交回结果")
        self.answer(only="look", scores={"P-01": [5, 3] + [4] * 8})
        self.judged("核心页面 P-01 不够分，不收 pass：平均 3.8，信息层级 3 分、布局留白 3 分", "两份取低的以后")
        self.redo("look")
        self.answer(must("P-01 布局留白 3 分：太挤"), only="look", scores={"P-01": [5, 3] + [4] * 8})
        self.judged("太挤")
        said = self.ordexa("status")
        self.assertIn("| P-01（核心） | 3.8 | 3 | 3 | 4 |", said)
        self.assertIn("U-02 第 1 轮 product、look", said)

    def test_other_pages_two_rounds_then_the_ledger(self):
        self.load("asked", files())
        self.answer(only="engineering")
        self.answer(only="look")
        self.answer(scores={"P-02": SOSO})
        self.redo("product")
        self.answer(scores={"P-02": LOW})
        self.judged("P-02 有低于 3 分的，没有写成 must", "颜色 2 分")
        self.redo("product")
        color = must("P-02 颜色 2 分：太灰")
        self.answer(color, scores={"P-02": LOW})
        self.judged("太灰")
        self.fixed(2)
        request = self.request("reviews/U-02/2-product")
        self.assertIn("一页不能少：P-02「页 P-02」\n", request)
        self.assertNotIn("不用写 must", request)
        self.answer(scores={"P-02": LOW})
        self.judged("没有写成 must")
        self.redo("2-product")
        self.answer(color, scores={"P-02": LOW})
        self.judged("太灰")
        self.fixed(3)
        self.assertIn("已经修过两轮的：P-02", self.request("reviews/U-02/3-product"))
        self.answer(color, must("P-02 字段填了会丢", "F2"), scores={"P-02": LOW})
        said = self.judged("P-02 修了两轮还不到 3 分，转成建议记账", "F2 P-02 字段填了会丢")
        self.assertNotIn("F1 P-02", said, "真的毛病照样拦，打分那条不拦")
        self.fixed(4)
        self.assertNotIn("页面打分", self.request("reviews/U-02/4-product"), "记了账的不再打")
        self.answer()
        self.judged("评审过了", ok=0)
        self.ledger()

    def ledger(self):
        said = self.ordexa("status")
        self.assertRegex(said, r"\| P-02 \| 3\.8 \|.*\| 记账 \|")
        self.assertIn("打分 P-02：平均 3.8，颜色 2 分；最差的那屏 P-02/默认-390.jpg。标题再大一号", said)
        self.assertNotIn("记着账", self.ordexa("next"), "最后的全量之前才提醒")
        self.ordexa("close", "S-1")
        self.card_three()
        self.card_four()
        self.ordexa("close", "U-03")
        said = self.ordexa("next")
        for text in ("记着账：P-02（颜色）", "一次清完", "ordexa.py verify"):
            self.assertIn(text, said)
        self.assertNotIn("条建议", said)
        self.ordexa("verify")
        self.ordexa("rehearse")
        self.ordexa("audit")
        self.assertEqual(sorted(p.name for p in (self.root / "construction/audit").iterdir()), ["1-engineering", "1-final-auditor", "1-product"], "最后这个 START 没有核心页面")
        self.answer()
        self.ordexa("audit")
        said = self.ordexa("status")
        self.assertIn("audit 第 1 轮 product", said)
        self.assertNotIn("记账", said, "重新打过，够了就销账")

    def test_all_that_is_left_is_the_ledger(self):
        """第三轮只剩打分那条：写了 changes 也算过。"""
        self.load("asked", files("no"))
        self.answer(only="engineering")
        for number in (1, 2):
            self.answer(must("P-02 颜色 2 分：太灰"), scores={"P-02": LOW})
            self.judged("太灰")
            self.fixed(number + 1)
        self.answer(must("P-02 颜色 2 分：太灰"), scores={"P-02": LOW})
        self.judged("转成建议记账", "评审过了", ok=0)

    def test_a_ruling_decides(self):
        self.load("asked", files())
        self.answer(must("P-01 颜色 2 分：太灰"), only="look", scores={"P-01": LOW})
        self.answer()
        self.judged("太灰")
        write(self.root, {"construction/reviews/U-02/1-look/DISPUTE.md": "公司就是这个灰"})
        self.judged("另一个新会话来裁", ok=0)
        self.assertIn("一页不能少：P-01", self.request("reviews/U-02/1-look-ruling"))
        self.answer(scores={"P-01": LOW})
        self.judged("不收 pass")
        self.redo("look-ruling")
        self.answer()
        self.judged("评审过了", ok=0)
        self.assertIn("| P-01（核心） | 4.0 |", self.ordexa("status"))


class Words(unittest.TestCase):
    def test_short(self):
        for scores, core, want in [(FULL, True, []), (SOSO, False, []), (SOSO, True, ["信息层级", "布局留白"]), (LOW, False, ["颜色"]), ([3, 5] + [4] * 8, True, []), ([5] * 9 + [2], True, ["整体气质"])]:
            self.assertEqual(score.short(scores, core), want)

    def test_about(self):
        for what, good in [("P-02 颜色 2 分：灰", True), ("P-02 字、颜色太小", True), ("P-02 字：小", True), ("P-02 字", True), ("P-02 字段会丢", False),
                           ("P-021 颜色 2 分", False), ("点 P-02 颜色 就崩", False), ("P-02 存不下来", False)]:
            self.assertEqual(score.about("P-02", {"what": what}), good, what)


if __name__ == "__main__":
    unittest.main()
