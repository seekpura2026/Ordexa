"""P2b-2c regressions (PLAN v4.26 §8 "P2b-2c 细则", items 1-7), each with its control: the nearby edit that must
stay quiet. Items 1, 4, 5 and 6 are also walked through ``next``. Every PRD text is our own."""
import hashlib
import unittest

from test_p2b2 import Ledger, block, change, entry, intake, registry, verify
from test_p2b2_flows import C1, C2, SourceCase

LOG = "结果写入日志。"
COPIES = "## 日志\n\n- MUST C1：加法。\n- " + LOG + "\n- MUST C2：除法。\n- " + LOG + "\n"


def cites(record, ref):
    """(case or None, its line) for a requirement citing ``ref`` in ``record``."""
    ledger = Ledger([entry("requirement", "R-0001", blocks=[ref], priority="MUST", priority_source="prd")], [record])
    rows = verify.stale_citations(ledger, [record])
    return (rows[0]["case"] if rows else None), verify.repoint_lines(ledger, rows).get("R-0001")


def same_hash(old, new, ref):
    return Ledger([], [old]).src_hash({"blocks": [ref]})[0] == Ledger([], [new]).src_hash({"blocks": [ref]})[0]


class Copies(unittest.TestCase):
    """Item 1: copies are carried by alignment; an ID never names another copy later."""

    def test_item1_an_edited_copy_with_a_copy_added_elsewhere_is_stale(self):
        old = registry(COPIES)
        first, second = [b["id"] for b in old["blocks"] if b["text"] == LOG]
        text = COPIES.replace("- " + LOG, "- 加法的结果不写入日志。", 1) + "- MUST C3：乘法。\n- " + LOG + "\n"
        new = registry(COPIES, text)
        self.assertFalse({first, second} & {b["id"] for b in new["blocks"]})  # the edit tried: no ID survives
        self.assertEqual(cites(new, first), ("gone", None))                   # R-0001's copy was edited
        record = {c["id"]: c for c in new["changed"]}
        self.assertEqual(record[first]["closest"], block(new, "不写入")["id"])  # the block that replaced it
        self.assertEqual(cites(new, second)[0], None)                         # C2's copy is still C2's
        self.assertEqual(new["blocks"][3]["id"], record[second]["successor"])

    def test_item1_T5_editing_the_first_copy(self):
        text = "## 日志\n\n- " + LOG + "\n- " + LOG + "\n"
        old = registry(text)
        first, second = [b["id"] for b in old["blocks"]]
        new = registry(text, text.replace("- " + LOG, "- 结果写入审计日志。", 1))
        self.assertEqual(cites(new, first), ("gone", None))
        self.assertEqual(cites(new, second)[0], None)
        self.assertFalse(same_hash(old, new, first))

    def test_item1_control_an_edit_elsewhere_and_an_insertion_keep_every_copy_current(self):
        old = registry(COPIES)
        refs = [b["id"] for b in old["blocks"] if b["text"] == LOG]
        for text in (COPIES.replace("加法。", "加法！"), COPIES.replace("- MUST C2", "- 备注。\n- MUST C2")):
            new = registry(COPIES, text)
            self.assertNotIn(refs[0], {b["id"] for b in new["blocks"]})      # renamed with the section
            for ref in refs:
                self.assertEqual(cites(new, ref)[0], None, text)
                self.assertTrue(same_hash(old, new, ref))

    def test_item1_control_an_older_registry_s_copies(self):
        old = registry(COPIES)
        for k, b in enumerate([b for b in old["blocks"] if b["text"] == LOG]):  # the 0.2.x scheme: base, base-2
            b["id"] = b["id"].split("-")[0] + ("-2" if k else "")
        headings, blocks = intake.parse(COPIES.replace("加法。", "加法！"), "prd")
        fresh, _r = intake._anchor(old, headings, blocks, "s")
        self.assertEqual(sorted(c["how"] for c in fresh if LOG in c["text"]), ["exact", "exact"])


class Cleaning(unittest.TestCase):
    """Item 2: struck text and code spans are cleaned before any reading."""

    def test_item2_struck_keywords_and_ids(self):
        for old_text, new_text, how in (("- MUST C1：加法。", "- ~~MUST~~ SHOULD C1：加法。", "keyword"),
                                         ("| C1 | 加法 | MUST |", "| C1 | 加法 | ~~MUST~~ SHOULD |", "id C1"),
                                         ("- MUST C2：除法。", "- MUST ~~C2~~ C3：除法。", "exact")):
            head = "## 需求\n\n" + ("| ID | 需求 | 优先级 |\n|---|---|---|\n" if old_text[0] == "|" else "")
            old, new = registry(head + old_text + "\n"), registry(head + old_text + "\n", head + new_text + "\n")
            ref = old["blocks"][0]["id"]
            self.assertIn(change(new, old_text[-6:])["how"], (how, "id C1"), new_text)
            self.assertTrue(same_hash(old, new, ref), new_text)
            case, line = cites(new, ref)
            self.assertIn(case, (None, "priority"), new_text)                # never an edit
            if case == "priority":
                self.assertEqual(line["priority"], "SHOULD")

    def test_item2_code_spans_are_literal(self):
        for old_text, new_text in (("- 计算 `a * n`。", "- 计算 `a ** n`。"),
                                   ("- 支持 `~~`（LIKE）与 `!~~` 两个运算符。", "- 支持 `~~`（ILIKE）与 `!~~` 两个运算符。")):
            old, new = registry("## 规则\n\n" + old_text + "\n"), registry("## 规则\n\n" + old_text + "\n",
                                                                         "## 规则\n\n" + new_text + "\n")
            self.assertNotEqual(change(new, old_text[2:6])["how"], "exact", new_text)
            self.assertFalse(same_hash(old, new, old["blocks"][0]["id"]))

    def test_item2_control_emphasis_outside_code_is_still_formatting(self):
        new = registry("## 规则\n\n- 计算 `a * n` 的值。\n", "## 规则\n\n- 计算 `a * n` 的**值**。\n")
        self.assertEqual(new["changed"][0]["how"], "exact")


class Code(unittest.TestCase):
    """Item 3: code as rendered."""

    LIST = "## 配置\n\n- MUST C1：按配置：\n\n  ```yaml\n  calc:\n    precision: 2\n  ```\n"

    def test_item3_reindenting_a_list_around_code_keeps_it(self):
        old = registry(self.LIST)
        new = registry(self.LIST, self.LIST.replace("\n  ", "\n    "))
        ref = block(old, "precision")["id"]
        self.assertEqual(cites(new, ref)[0], None)
        self.assertTrue(same_hash(old, new, ref))

    def test_item3_control_relative_indentation_is_an_edit(self):
        old = registry(self.LIST)
        new = registry(self.LIST, self.LIST.replace("    precision", "  precision"))
        self.assertEqual(cites(new, block(old, "precision")["id"])[0], "gone")

    def test_item3_indented_code_blocks(self):
        text = "## 配置\n\n说明如下。\n\n    calc:\n      quota: 100\n"
        old = registry(text)
        self.assertEqual(block(old, "quota")["kind"], "code")
        moved = registry(text, text.replace("      quota", "    quota"))
        self.assertEqual(cites(moved, block(old, "quota")["id"])[0], "gone")  # the nesting changed
        listed = registry("## 配置\n\n- 条目\n\n      calc: 1\n")
        self.assertNotIn("code", {b["kind"] for b in listed["blocks"]})       # the stated limit: in a list, text

    def test_item3_an_older_registry_anchors_its_code_by_identical_text(self):
        """Before P2b-2c an indented code block was a paragraph, and fenced code kept the list's indentation."""
        text = "## 配置\n\n说明如下。\n\n    calc:\n      quota: 100\n" + self.LIST[len("## 配置\n"):]
        old = registry(text)
        legacy = block(old, "quota")
        legacy.update(kind="para", text=" ".join(legacy["text"].split()))
        legacy["id"] = "prd#{}@{}".format(legacy["heading"], intake.hash8(legacy["text"]))
        fenced = block(old, "precision")
        fenced["id"] = "prd#{}@{}".format(fenced["heading"], intake.hash8(fenced["text"]))
        refs = [legacy["id"], fenced["id"]]
        before = [Ledger([], [old]).src_hash({"blocks": [r]})[0] for r in refs]
        headings, blocks = intake.parse(text, "prd")
        fresh, _r = intake._anchor(old, headings, blocks, hashlib.sha256(text.encode()).hexdigest())
        record = dict(old, blocks=blocks, changed=fresh)
        self.assertEqual(sorted(c["how"] for c in fresh), ["exact", "exact"])
        self.assertEqual([Ledger([], [record]).src_hash({"blocks": [r]})[0] for r in refs], before)
        ledger = Ledger([entry("requirement", "R-0001", blocks=refs)], [record])
        self.assertEqual(verify.stale_citations(ledger, [record]), [])


class Nesting(unittest.TestCase):
    """Item 4: the whole chain of enclosing items."""

    TREE = "## 权限\n\n- 管理员可以：\n  - 管理用户：\n    - 删除用户。\n- 普通用户可以：\n  - 查看列表。\n"

    def test_item4_an_edited_parent_moves_its_children(self):
        new = registry(self.TREE, self.TREE.replace("管理员可以：", "所有用户都可以："))
        self.assertEqual(change(new, "删除用户")["how"], "exact-moved")
        old = registry(self.TREE)
        case, line = cites(new, block(old, "删除用户")["id"])
        self.assertEqual((case, line["blocks"]), ("moved", [block(new, "删除用户")["id"]]))
        rows = verify.stale_citations(Ledger([entry("requirement", "R-0001", blocks=[block(old, "删除用户")[
            "id"]])], [new]), [new])
        self.assertIn("under “管理员可以：” › “管理用户：” to “权限” under “所有用户都可以：” › “管理用户：”",
                      rows[0]["text"].replace("“权限” under", "“权限” under"))

    def test_item4_a_subtree_moved_reports_its_grandchildren(self):
        moved = self.TREE.replace("  - 管理用户：\n    - 删除用户。\n", "") + "  - 管理用户：\n    - 删除用户。\n"
        new = registry(self.TREE, moved)
        self.assertEqual(change(new, "删除用户")["how"], "exact-moved")
        self.assertEqual(change(new, "管理用户")["how"], "exact-moved")

    def test_item4_control_an_edit_elsewhere_and_a_new_sibling_keep_it_current(self):
        old = registry(self.TREE)
        ref = block(old, "删除用户")["id"]
        for text in (self.TREE.replace("查看列表", "查看全部列表"), self.TREE.replace("    - 删除用户。\n",
                                                                               "    - 删除用户。\n    - 停用用户。\n")):
            self.assertEqual(cites(registry(self.TREE, text), ref)[0], None, text)


class Rule2Veto(unittest.TestCase):
    """Item 5: similarity may veto a pairing by number, never create one."""

    BASE = "## 需求\n\n- MUST C1：add(a, b) 返回和。\n- MUST C2：div(a, b) 返回商；b 为 0 时抛出 ValueError。\n"

    def test_item5_U6_insert_renumber_and_edit(self):
        text = ("## 需求\n\n- MUST C1：sqrt(x) 返回平方根。\n- MUST C2：add(a, b) 返回两数之和。\n"
                "- MUST C3：div(a, b) 返回商；b 为 0 时抛出 ZeroDivisionError。\n")
        new = registry(self.BASE, text)
        self.assertEqual({change(new, k)["how"] for k in ("add", "div")}, {"ids-changed"})
        self.assertEqual(change(new, "add")["ids"], "renumbered")
        self.assertEqual(cites(new, block(registry(self.BASE), "add")["id"]), ("gone", None))  # no pasteable line

    def test_item5_control_T9_and_a_plain_insertion(self):
        t9 = self.BASE.replace("ValueError", "ZeroDivisionError") + "\n## 乘法\n\n- MUST C3：mul(a, b) 返回积。\n"
        self.assertEqual(change(registry(self.BASE, t9), "div")["how"], "id C2")
        inserted = self.BASE.replace("- MUST C2", "- 备注：两数都是整数。\n- MUST C2")
        self.assertEqual(registry(self.BASE, inserted)["changed"], [])


class OtherCiters(unittest.TestCase):
    """Item 6: a priority <-> non-priority keyword change on an exclusion is the owner's choice."""

    TEXT = "## 范围\n\n- MUST C1：加法。\n- WONT C3：导出 PDF。\n"

    def test_item6_wont_to_must_on_an_exclusion(self):
        old = registry(self.TEXT)
        new = registry(self.TEXT, self.TEXT.replace("WONT C3", "MUST C3"))
        ledger = Ledger([entry("exclusion", "EX-0001", block=block(old, "PDF")["id"], reason="WONT")], [new])
        rows = verify.stale_citations(ledger, [new])
        self.assertEqual(rows[0]["case"], "keyword-out")
        self.assertEqual(verify.repoint_lines(ledger, rows), {})

    def test_item6_control_an_edit_of_the_excluded_text_keeps_its_line(self):
        old = registry(self.TEXT)
        new = registry(self.TEXT, self.TEXT.replace("导出 PDF", "导出 PDF 和 Word"))
        ledger = Ledger([entry("exclusion", "EX-0001", block=block(old, "PDF")["id"], reason="WONT")], [new])
        self.assertEqual(verify.repoint_lines(ledger, verify.stale_citations(ledger, [new]))["EX-0001"]["block"],
                         block(new, "Word")["id"])


class TableEnds(unittest.TestCase):
    """Item 7: the row-number flag ends with its table; a heading ends it too."""

    def test_item7_rows_after_the_table_are_data(self):
        text = "## 一\n\n| # | 名称 |\n|---|---|\n| 1 | 加法 |\n\n## 二\n\n| 2 位 | 金额 |\n\n| 4 位 | 汇率 |\n"
        blocks = intake.parse(text, "p")[1]
        self.assertEqual([bool(b.get("rownum")) for b in blocks], [True, False, False])
        new = registry(text, text.replace("| 2 位 | 金额 |", "| 0 位 | 金额 |"))
        self.assertNotEqual(change(new, "金额")["how"], "exact")

    def test_item7_control_rows_of_the_table_keep_the_flag(self):
        text = "## 一\n\n| # | 名称 |\n|---|---|\n| 1 | 加法 |\n| 2 | 减法 |\n"
        self.assertTrue(all(b.get("rownum") for b in intake.parse(text, "p")[1]))


class Walks(SourceCase):
    """Items 1, 4, 5 and 6 through next."""

    def test_item1_walk_an_edited_copy(self):
        self.extend("## 2. 日志\n\n- " + LOG + "\n- 其他说明。\n- " + LOG, LOG)
        self.prd("- " + LOG + "\n- 其他说明。", "- 结果不写入日志。\n- 其他说明。\n- 新增说明。")
        out = self.ordexa("next")[1]
        self.assertIn("R-0003 cites prd:9, deleted", out)
        self.assertIn("closest: prd:9", out)                                 # the block that replaced it
        self.assertIsNone(self.batch_lines(out)[0])
        self.add([{"id": "R-0003", "blocks": [self.block_of("不写入")["id"]]}])  # re-pointed by hand
        self.assertNotIn("stale citation:", self.ordexa("verify")[1])

    def test_item4_walk_an_edited_parent(self):
        self.extend("## 2. 权限\n\n- 管理员可以：\n  - 删除用户。", "删除用户")
        self.prd("- 管理员可以：", "- 所有用户都可以：")
        out = self.ordexa("next")[1]
        self.assertIn("moved from “2. 权限” under “管理员可以：” to “2. 权限” under “所有用户都可以：”", out)
        self.assertIn('Write: ordexa.batch.jsonl with {"id":"R-0003"', out)
        self.walk(out)                                                       # then the edited parent's exclusion:
        self.add([{"id": "EX-0001", "block": self.block_of("所有用户")["id"]}])  # the owner re-points it by hand
        self.assertNotIn("stale citation:", self.ordexa("verify")[1])
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("挪动 prd:10 → prd:10：“删除用户。”", (self.root / "plan/SCOPE.md").read_text("utf-8"))

    def test_item5_walk_U6_is_the_owner_s_choice(self):
        self.use("TODO")
        self.prd(C1 + "\n" + C2, "- MUST C1：sqrt(x) 返回平方根。\n" + C1.replace("C1", "C2").replace("的和", "之和")
                 + "\n" + C2.replace("C2", "C3").replace("ValueError", "ZeroDivisionError"))
        out = self.ordexa("next")[1]
        self.assertIn("in this save the IDs of C were renumbered", out)
        self.assertIsNone(self.batch_lines(out)[0])                          # no cross-wired line
        self.assertEqual(self.walk(out), "wait")

    def test_item6_walk_wont_to_must_on_an_exclusion(self):
        self.extend("## 2. 乘法\n\n- MUST C3：mul(a, b) 返回积。\n- WONT C4：导出 PDF。", "mul(a, b)")
        self.prd("WONT C4", "MUST C4")
        out = self.ordexa("next")[1]
        self.assertIn("priority keyword changed (by ID C4): WONT → MUST", out)
        self.assertIn("The owner decides: keep it, or cover the block with a requirement instead of the exclusion.",
                      out)
        self.assertIsNone(self.batch_lines(out)[0])
        choice = next(x for x in out.splitlines() if "To cover it:" in x).split("To cover it: ")[1]
        self.assertIn(self.walk("Write: " + choice.replace(", then ", "\nThen:  ")), ("ok", "wait"))
        self.assertTrue(next(x for x in self.ledger("exclusion") if x["id"] == "EX-0001").get("withdrawn"))
        self.assertEqual(self.req("R-0004")["priority"], "MUST")
        self.assertNotIn("stale citation:", self.ordexa("verify")[1])
