"""P2b-2d regressions (PLAN v4.27 §8 "P2b-2d 细则", items 1-6), each with its control: the nearby edit that must
stay quiet. Items 2, 3 and 6 are also walked through ``next``. Every PRD text is our own."""
import unittest

from test_p2b2 import Ledger, block, change, entry, intake, registry, verify
from test_p2b2_flows import C1, C2, SourceCase

CODE = "    def f(a, n):\n        if n:\n            return a * n\n        return a\n"
EDIT = CODE.replace("a * n", "a ** n")


def stale(old, new, needle):
    """The case of a requirement citing the block of ``old`` that holds ``needle``, read against ``new``."""
    ledger = Ledger([entry("requirement", "R-0001", blocks=[block(old, needle)["id"]], priority="MUST",
                           priority_source="prd")], [new])
    rows = verify.stale_citations(ledger, [new])
    return rows[0]["case"] if rows else None


class CommonMarkCode(unittest.TestCase):
    """Item 1: what CommonMark renders as code is compared as code."""

    def test_item1_a_list_ends_at_a_margin_break_comment_table_or_fence(self):
        for end in ("---", "<!-- 实现 -->", "| a | b |\n|---|---|\n| 1 | 2 |", "```\nx\n```"):
            text = "## 实现\n\n- MUST C1：乘方。\n\n" + end + "\n\n" + CODE
            old = registry(text)
            self.assertEqual(block(old, "def f")["kind"], "code", end)
            self.assertEqual(stale(old, registry(text, text.replace(CODE, EDIT)), "def f"), "gone", end)

    def test_item1_a_longer_fence_is_closed_only_by_a_fence_as_long(self):
        text = "## 实现\n\n````markdown\n```python\nx = a * n\n```\n````\n"
        old = registry(text)
        self.assertEqual([b["kind"] for b in old["blocks"]], ["code"])
        self.assertEqual(stale(old, registry(text, text.replace("a * n", "a ** n")), "x = a"), "gone")

    def test_item1_paragraph_to_code_pairs_only_on_identical_raw_text(self):
        text = "## 实现\n\n- MUST C1：乘方：\n\n      return a * n\n"
        now = "## 实现\n\n- MUST C1：乘方：\n\n实现如下：\n\n    return a ** n\n"
        old = registry(text)
        self.assertEqual(block(old, "return")["kind"], "para")              # inside the list item: text
        self.assertEqual(stale(old, registry(text, now), "return"), "gone")  # code now, and edited
        same = registry(text, now.replace("a ** n", "a * n"))
        self.assertEqual(stale(old, same, "return"), None)                  # code now, not edited

    def test_item1_tabs_expand_to_four_columns(self):
        text = "## 实现\n\n说明：\n\n\tdef f():\n\t    return 1\n"
        old = registry(text)
        new = registry(text, text.replace("\tdef", "    def").replace("\t    return", "        return"))
        self.assertEqual(stale(old, new, "def f"), None)

    def test_item1_control_a_margin_paragraph_still_ends_the_list(self):
        text = "## 实现\n\n- MUST C1：乘方。\n\n实现：\n\n" + CODE
        old = registry(text)
        self.assertEqual(block(old, "def f")["kind"], "code")
        self.assertEqual(stale(old, registry(text, text.replace("实现：", "实现如下：")), "def f"), None)


def big(filler, copy_edit=False):
    """C1, a copy, a sentence, C2, a copy and ``filler`` distinct items under one heading."""
    lines = ["- MUST C1：加法。", "- 结果写入日志。", "- 输入为整数。", "- MUST C2：除法。", "- 结果写入日志。"]
    lines += ["- 说明第 {} 条：与本例无关的填充内容。".format(k) for k in range(filler)]
    text = "## 2. 计算\n\n" + "\n".join(lines) + "\n"
    if copy_edit:
        text = text.replace("- 结果写入日志。", "- 结果不写入日志。", 1).replace(
            "- 输入为整数。", "- 输入为整数或小数。\n- MUST C3：乘法。\n- 结果写入日志。")
    return text


class BigHeading(unittest.TestCase):
    """Item 2: anchors first; no flat-cost pairing under any heading size."""

    def test_item2_an_edited_copy_is_stale_under_a_big_heading(self):
        for filler in (2, 48, 120):
            old = registry(big(filler))
            new = registry(big(filler), big(filler, True))
            first, second = [b for b in old["blocks"] if b["text"] == "结果写入日志。"]
            ledger = Ledger([entry("requirement", "R-0001", blocks=[first["id"]])], [new])
            self.assertEqual([r["case"] for r in verify.stale_citations(ledger, [new])], ["gone"], filler)
            ledger = Ledger([entry("requirement", "R-0002", blocks=[second["id"]])], [new])
            self.assertEqual(verify.stale_citations(ledger, [new]), [], filler)

    def test_item2_control_an_insertion_under_a_big_heading_keeps_the_copies(self):
        old = registry(big(120))
        new = registry(big(120), big(120).replace("- MUST C2", "- 备注。\n- MUST C2"))
        for copy in [b for b in old["blocks"] if b["text"] == "结果写入日志。"]:
            ledger = Ledger([entry("requirement", "R-0001", blocks=[copy["id"]])], [new])
            self.assertEqual(verify.stale_citations(ledger, [new]), [])


class Chain(unittest.TestCase):
    """Item 3: the enclosing items' text, at every level and for every block; not the heading."""

    def test_item3_a_paragraph_into_a_sublist_and_an_item_out_of_one(self):
        text = "## 权限\n\n- 访客可以：\n  - 浏览商品。\n\n下单前需要登录。\n"
        into = "## 权限\n\n- 访客可以：\n  - 浏览商品。\n  - 下单前需要登录。\n"
        self.assertEqual(stale(registry(text), registry(text, into), "下单前"), "moved")
        self.assertEqual(stale(registry(into), registry(into, text), "下单前"), "moved")

    def test_item3_a_heading_rename_moves_no_nested_item(self):
        text = "## 1. 需求\n\n- 管理员可以：\n  - 删除用户。\n"
        new = registry(text, text.replace("1. 需求", "1. 功能需求"))
        self.assertEqual(change(new, "删除用户")["how"], "exact")
        self.assertEqual(stale(registry(text), new, "删除用户"), None)

    def test_item3_control_a_sibling_reorder_moves_nothing(self):
        text = "## 权限\n\n- 管理员可以：\n  - 删除用户。\n  - 修改昵称。\n"
        new = registry(text, text.replace("  - 删除用户。\n  - 修改昵称。", "  - 修改昵称。\n  - 删除用户。"))
        self.assertEqual(stale(registry(text), new, "删除用户"), None)


class Veto(unittest.TestCase):
    """Item 4: only a reused ID is evidence of a renumbering."""

    BASE = "## 需求\n\n- MUST C1：add(a, b) 返回 a 与 b 的和。\n- MUST C2：div(a, b) 返回商。\n"

    def test_item4_an_honest_edit_next_to_a_similar_new_item(self):
        text = self.BASE.replace("的和。", "的和；溢出时抛出 OverflowError。") + "- MUST C3：mul(a, b) 返回 a 与 b 的积。\n"
        self.assertEqual(change(registry(self.BASE, text), "add")["how"], "id C1")

    def test_item4_control_U6_is_still_vetoed(self):
        text = ("## 需求\n\n- MUST C1：sqrt(x) 返回平方根。\n- MUST C2：add(a, b) 返回 a 与 b 之和。\n"
                "- MUST C3：div(a, b) 返回商，除数为 0 时报错。\n")
        self.assertEqual(change(registry(self.BASE, text), "add")["how"], "ids-changed")


class MovedGroup(unittest.TestCase):
    """Item 5: a copy follows the block before it when that block moved."""

    TEXT = "## 审计\n\n- MUST C1：加法。\n- 需要审计。\n- MUST C2：除法。\n- 需要审计。\n- MUST C3：乘法。\n- 需要审计。\n"

    def test_item5_a_moved_group_carries_its_copy(self):
        moved = self.TEXT.replace("- MUST C1：加法。\n- 需要审计。\n", "") + "- MUST C1：加法。\n- 需要审计。\n"
        old = registry(self.TEXT)
        self.assertEqual(stale(old, registry(self.TEXT, moved), "需要审计"), None)  # C1's copy (the first)

    def test_item5_control_an_edited_copy_in_the_group_is_still_stale(self):
        moved = self.TEXT.replace("- MUST C1：加法。\n- 需要审计。\n", "") + "- MUST C1：加法。\n- 需要人工审计。\n"
        self.assertEqual(stale(registry(self.TEXT), registry(self.TEXT, moved), "需要审计"), "gone")


class HeadingExclusion(unittest.TestCase):
    """Item 6 (a): a keyword change between priority and non-priority under an excluded heading."""

    TEXT = "## 1. 需求\n\n- MUST C1：加法。\n\n## 2. 不做\n\n- WONT C3：导出 PDF。\n"

    def rows(self, new_text, extra=()):
        old = registry(self.TEXT)
        new = registry(self.TEXT, new_text)
        ledger = Ledger([entry("exclusion", "EX-0001", heading="prd#" + intake.hash8("不做"), reason="WONT")] + [
            entry(*e[:2], **dict(e[2], **({"block": block(new, "PDF")["id"]} if e[0] == "exclusion" else {})))
            for e in extra], [new])
        return verify.stale_citations(ledger, [new]), old

    def test_item6_wont_to_must_under_an_excluded_heading(self):
        rows, _old = self.rows(self.TEXT.replace("WONT C3", "MUST C3"))
        self.assertEqual([r["case"] for r in rows], ["keyword-out"])
        kept, _old = self.rows(self.TEXT.replace("WONT C3", "MUST C3"), [("exclusion", "EX-0002", {"reason": "仍然不做"})])
        self.assertEqual(kept, [])                                           # the owner kept it: asked once

    def test_item6_control_an_edit_under_the_heading_is_no_choice(self):
        rows, _old = self.rows(self.TEXT.replace("导出 PDF", "导出 PDF 和 Word"))
        self.assertEqual(rows, [])


class ReviewFollowUp(unittest.TestCase):
    """The P2b-2d review: W4 a-c (the chain hashes the parent's compared text) and W1 (no copy pairs in a big gap)."""

    TREE = "## 1. 需求\n\n- MUST C1：管理员可以：\n  - 删除用户。\n  - 修改昵称。\n- MUST C2：访客可以浏览商品。\n"

    def test_review_W4_a_parent_reformatted_linked_or_renumbered_moves_no_child(self):
        for text in (self.TREE.replace("管理员可以", "**管理员**可以"), self.TREE.replace("管理员可以", "[管理员](#角色)可以"),
                     self.TREE.replace("- MUST C1：管理员", "- MUST C0：导出。\n- MUST C1：管理员", 1).replace(
                         "C1：管理员", "C9：管理员")):
            self.assertEqual(stale(registry(self.TREE), registry(self.TREE, text), "删除用户"), None, text)

    def test_review_W4_control_a_real_parent_edit_still_moves_the_children(self):
        text = self.TREE.replace("管理员可以", "超级管理员可以")
        self.assertEqual(stale(registry(self.TREE), registry(self.TREE, text), "删除用户"), "moved")

    @staticmethod
    def long_list(renumber=0, edit=False):
        items = ["- MUST C{}：功能 {}。".format(k + renumber, k) for k in range(1, 57)]
        items.insert(1, "- 结果写入日志。")
        if edit:
            items[1] = "- 结果不写入日志。"
            items.insert(31, "- 结果写入日志。")
        return "## 1. 功能\n\n" + "\n".join(items + ["- 附注：以上各项按编号排列。", "- 结果写入日志。"]) + "\n"

    def test_review_W1_a_big_gap_never_pairs_a_copy(self):
        old = registry(self.long_list())
        first = [b for b in old["blocks"] if b["text"] == "结果写入日志。"][0]
        new = registry(self.long_list(), "## 1. 功能\n\n- MUST C1：新功能。\n" + self.long_list(1, True)[len(
            "## 1. 功能\n\n"):])
        ledger = Ledger([entry("requirement", "R-0001", blocks=[first["id"]])], [new])
        self.assertEqual([r["case"] for r in verify.stale_citations(ledger, [new])], ["gone"])

    def test_review_W1_control_a_long_renumbering_alone_reports_nothing(self):
        old = registry(self.long_list())
        new = registry(self.long_list(), "## 1. 功能\n\n- MUST C1：新功能。\n" + self.long_list(1)[len(
            "## 1. 功能\n\n"):])
        for copy in [b for b in old["blocks"] if b["text"] == "结果写入日志。"]:
            ledger = Ledger([entry("requirement", "R-0001", blocks=[copy["id"]])], [new])
            self.assertEqual(verify.stale_citations(ledger, [new]), [])


class Walks(SourceCase):
    """Items 2, 3 and 6 through next."""

    def test_item2_walk_an_edited_copy_under_a_big_heading(self):
        self.extend(big(48).replace("## 2. 计算\n\n- MUST C1：加法。\n", "## 2. 计算\n\n"), "结果写入日志")
        self.prd("- 结果写入日志。\n- 输入为整数。", "- 结果不写入日志。\n- 输入为整数或小数。\n- MUST C3：乘法。\n- 结果写入日志。")
        out = self.ordexa("next")[1]
        self.assertIn("R-0003 cites prd:9, deleted", out)
        self.assertIsNone(self.batch_lines(out)[0])
        self.add([{"id": "R-0003", "blocks": [self.block_of("不写入")["id"]]}])  # the owner re-points by hand
        self.assertNotIn("stale citation: R-0003", self.ordexa("verify")[1])  # (the edited sentence's exclusion is)

    def test_item3_walk_a_paragraph_moved_into_a_sublist(self):
        self.extend("## 2. 权限\n\n- 访客可以：\n  - 浏览商品。\n\n下单前需要登录。", "下单前")
        self.prd("  - 浏览商品。\n\n下单前需要登录。", "  - 浏览商品。\n  - 下单前需要登录。")
        out = self.ordexa("next")[1]
        self.assertIn("moved from “2. 权限” to “2. 权限” under “访客可以：”", out)
        self.assertEqual(self.walk(out), "ok")
        self.assertNotIn("stale citation:", self.ordexa("verify")[1])

    def test_item6_walk_an_OPEN_item_covered_by_a_requirement(self):
        self.use("TODO")
        self.prd(C2, C2 + "\n\n## 2. 待定\n\n- OPEN C3：导出 PDF 报表？")
        self.add([{"kind": "open", "blocks": [self.block_of("PDF")["id"]], "text": "要不要 PDF？", "on": ["R-0001"],
                   "blocking": False}])
        self.reconfirm()
        self.commit({}, "open item")
        self.prd("OPEN C3", "MUST C3")
        out = self.ordexa("next")[1]
        self.assertIn("Q-0001 cites prd:9, priority keyword changed (by ID C3): OPEN → MUST", out)
        choice = next(x for x in out.splitlines() if "To cover it:" in x).split("To cover it: ")[1]
        self.assertIn('{"id":"Q-0001","withdrawn":true}', choice)
        self.walk("Write: " + choice.replace(", then ", "\nThen:  "))
        self.assertNotIn("stale citation:", self.ordexa("verify")[1])
        self.assertNotIn("Q-0001 cites", self.ordexa("next")[1])            # not asked a second time

    def test_item6_walk_keep_under_an_excluded_heading(self):
        self.use("TODO")
        self.prd(C2, C2 + "\n\n## 2. 不做\n\n- WONT C3：导出 PDF。")
        self.add([{"kind": "exclusion", "heading": "prd#" + intake.hash8("不做"), "reason": "WONT"}])
        self.reconfirm()
        self.commit({}, "excluded heading")
        self.prd("WONT C3", "MUST C3")
        out = self.ordexa("next")[1]
        self.assertIn("EX-0001 excludes prd:9 under its heading, priority keyword changed: WONT → MUST", out)
        choice = next(x for x in out.splitlines() if "To keep it:" in x).split("To keep it: ")[1]
        self.assertEqual(self.walk("Write: " + choice.replace(", then ", "\nThen:  ")), "ok")
        self.assertNotIn("stale citation:", self.ordexa("verify")[1])

    def test_review_W3_way_out_one_amendment(self):
        """W3 is a limit: a repeated line moved with its item to another heading reads deleted. The way out the
        limit gives: re-point it to the moved line in the batch with the amendment next prints; one amendment."""
        self.use("TODO")
        group = C1 + "\n- 需要审计。"
        self.prd(C1 + "\n" + C2, group + "\n" + C2 + "\n- 需要审计。\n\n## 2. 账号\n\n- MUST C4：登录。\n- 需要审计。")
        ids = [b["id"] for b in self.blocks()]
        self.add([{"id": "R-0001", "blocks": [ids[0], ids[1]]}, {"id": "T-0001", "replan": "加上审计"}] + [
            {"kind": "exclusion", "block": i, "reason": "示例"} for i in ids[3:]])
        self.reconfirm()
        self.commit({}, "scope")
        from state_support import ADD_SRC, ADD_TEST
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.close_t1()
        tail = C2 + "\n- 需要审计。\n\n## 2. 账号\n\n- MUST C4：登录。\n- 需要审计。"
        self.prd(group + "\n" + tail, tail + "\n" + group)                # one save moves the group
        out = self.ordexa("next")[1]
        self.assertIn("R-0001 cites prd:5, deleted", out)
        objects, commands = self.printed(out)
        self.assertEqual(commands, ["ordexa amend propose --from ordexa.batch.jsonl", "ordexa amend apply"])
        now = [b["id"] for b in self.blocks()]
        moved = now[now.index(self.block_of("add(a, b)")["id"]) + 1]   # the line right after the moved item
        line = next(o for o in objects if o.get("id") == "R-0001")
        line["blocks"] = [moved if b not in now else b for b in line["blocks"]]
        objects[-1]["reason"] = "PRD: C1 挪到账号一节"
        self.assertEqual([c for c, _o in self.run_batch(objects, commands)], [0, 0])
        verify_out = self.ordexa("verify")[1]
        self.assertNotIn("stale citation: R-0001", verify_out)
        self.assertNotIn("E19", verify_out)
        self.assertEqual(len(self.ledger("amendment")), 1)                  # no second amendment
