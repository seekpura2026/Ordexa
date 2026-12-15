"""P2b-2b regressions (PLAN v4.25 §8 "P2b-2b 细则", items 1-11): row numbers by header, keywords the reader
missed, struck-through text, identical copies, refused batches, code indentation, nested items, rule 2 when IDs are
only added, keywords that are not priorities, suggestions without the label, assumptions on omission questions.
Items 4-9 are walked through ``next``. Every PRD text is our own."""
import hashlib
import json
import sys

from support import REPO
from test_p2b2 import Ledger, block, change, entry, intake, registry, verify
from test_p2b2_flows import C1, C2, SourceCase

sys.path.insert(0, str(REPO))

TABLE = "## 规则\n\n| {} | ID | 需求 |\n|---|---|---|\n| 1 | C1 | 加法 |\n| 2 | C3 | 乘法 |\n| 3 | C2 | 除法 |\n"


def hashed(record, needle, ledger_entries=()):
    return Ledger(list(ledger_entries), [record]).src_hash({"blocks": [block(record, needle)["id"]]})[0]


class RowNumbers(unittest_case := __import__("unittest").TestCase):
    """Item 1: the header decides, the same way for both versions of a table."""

    def test_item1_deleting_a_row_keeps_the_hash_of_unchanged_rows(self):
        for head in ("#", "No.", "序号"):
            old = registry(TABLE.format(head))
            new = registry(TABLE.format(head), TABLE.format(head).replace("| 2 | C3 | 乘法 |\n", ""))
            self.assertTrue(all(b.get("rownum") for b in new["blocks"]), head)
            self.assertEqual(hashed(new, "除法"), hashed(old, "除法"), head)
            self.assertEqual(block(new, "加法")["id"], block(old, "加法")["id"])

    def test_item1_a_data_column_that_reads_1_to_n_is_data(self):
        table = "## 精度\n\n| 等级 | 小数位 |\n|---|---|\n| 1 | 0 位 |\n| 2 | 2 位 |\n| 3 | 4 位 |\n"
        new = registry(table, table.replace("0 位", "2 位").replace("| 2 | 2 位 |", "| 2 | 4 位 |").replace(
            "| 3 | 4 位 |", "| 3 | 6 位 |"))
        self.assertFalse(any(b.get("rownum") for b in new["blocks"]))
        self.assertNotIn("exact", [c["how"] for c in new["changed"] if "2 位" in c["text"]])
        self.assertIsNone(change(new, "| 2 | 2 位 |")["successor"])

    def test_item1_an_unchanged_row_keeps_the_decision_its_hash_was_taken_with(self):
        """An older registry has no flags: re-registering after an unrelated edit must not change a row's hash."""
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".ordexa" / "sources").mkdir(parents=True)
            (root / "p.md").write_text(TABLE.format("#"), encoding="utf-8")
            intake.register(root, root / "p.md", "prd", "p")
            path = root / ".ordexa/sources/p.json"
            data = json.loads(path.read_text("utf-8"))
            for b in data["blocks"]:
                b.pop("rownum", None)  # as P2b-1 left it
            path.write_text(json.dumps(data), encoding="utf-8")
            before = Ledger([], [data]).src_hash({"blocks": [block(data, "除法")["id"]]})[0]
            (root / "p.md").write_text(TABLE.format("#") + "\n另起一段。\n", encoding="utf-8")
            intake.register(root, root / "p.md", "prd", "p")
            after = json.loads(path.read_text("utf-8"))
            self.assertEqual(Ledger([], [after]).src_hash({"blocks": [block(data, "除法")["id"]]})[0], before)


class Keywords(unittest_case):
    """Item 2: a keyword in a cell of its own (any column), bold or in brackets; the hash leaves it out."""

    def test_item2_the_reader(self):
        for text, kind, want in (("| C1 | 加法 | MUST |", "row", "MUST"), ("| MUST | C1 | 加法 |", "row", "MUST"),
                                 ("| C1 | **SHOULD** | 加法 |", "row", "SHOULD"), ("| `C1` | 加法 | [COULD] |", "row",
                                                                                     "COULD"),
                                 ("**MUST** C1：加法", "item", "MUST"), ("[MUST] C1: 加法", "item", "MUST"),
                                 ("MUST：没有编号的条目", "item", "MUST")):
            self.assertEqual(intake.texts({"kind": kind, "text": text})[3], want, text)
        self.assertEqual(intake.texts({"kind": "row", "text": "| C1 | 加法 | MUST |"})[2],
                         intake.texts({"kind": "row", "text": "| C1 | 加法 | SHOULD |"})[2])
        self.assertEqual(intake.texts({"kind": "row", "text": "| `C1` | 加法 |"})[4], "C1")

    def test_item2_a_keyword_only_change_keeps_the_hash_and_reads_as_a_priority_change(self):
        for old_text, new_text in (("| C1 | 加法 | MUST |", "| C1 | 加法 | SHOULD |"),
                                   ("- **MUST** C1：加法", "- **SHOULD** C1：加法"),
                                   ("- MUST：没有编号的加法", "- SHOULD：没有编号的加法")):
            text = "## 需求\n\n| ID | 需求 | 优先级 |\n|---|---|---|\n" if old_text.startswith("|") else "## 需求\n\n"
            old, new = registry(text + old_text + "\n"), registry(text + old_text + "\n", text + new_text + "\n")
            req = entry("requirement", "R-0001", blocks=[old["blocks"][0]["id"]], priority="MUST",
                        priority_source="prd")
            self.assertEqual(hashed(new, "加法"), hashed(old, "加法"), old_text)
            rows = verify.stale_citations(Ledger([req], [new]), [new])
            self.assertIn("priority keyword changed", rows[0]["text"], old_text)
            self.assertEqual(verify.repoint_lines(Ledger([req], [new]), rows)["R-0001"]["priority"], "SHOULD")


class Markup(unittest_case):
    """Items 3 and 6: struck text is deleted text; a code block keeps its indentation."""

    def test_item3_struck_text_is_deleted(self):
        text = "## 除法\n\n" + C2 + "\n"
        new = registry(text, text.replace("；b 为 0 时抛出 ValueError", "~~；b 为 0 时抛出 ValueError~~"))
        self.assertEqual(change(new, "C2")["how"], "id C2")
        self.assertNotEqual(hashed(new, "C2"), hashed(registry(text), "C2"))
        self.assertEqual(intake.texts({"kind": "item", "text": "a ~~b~~ c"})[0], "ac")

    def test_item6_reindenting_code_is_an_edit(self):
        code = "## 配置\n\n```yaml\nquota:\n  daily: 10\nmonthly: 100\n```\n"
        old, new = registry(code), registry(code, code.replace("\nmonthly", "\n  monthly"))
        self.assertNotEqual(block(new, "monthly")["id"], block(old, "monthly")["id"])
        self.assertIsNone(change(new, "monthly")["successor"])            # no ID: no anchor, a suggestion
        self.assertGreaterEqual(change(new, "monthly")["ratio"], intake.FLOOR)
        self.assertNotEqual(hashed(new, "monthly"), hashed(old, "monthly"))
        trailing = registry(code, code.replace("daily: 10\n", "daily: 10   \n"))
        self.assertEqual(trailing["changed"], [])                           # trailing whitespace is ignored

    def test_item6_an_older_registry_anchors_its_code_blocks_by_identical_text(self):
        code = "## 配置\n\n```yaml\nquota:\n  daily: 10\n```\n\n- MUST C1：配置生效。\n"
        old = registry(code)
        legacy = old["blocks"][0]
        legacy["id"] = "prd#{}@{}".format(legacy["heading"], intake.hash8(" ".join(legacy["text"].split())))
        ledger = Ledger([], [old])
        before = ledger.src_hash({"blocks": [legacy["id"]]})[0]
        sha = hashlib.sha256(code.encode("utf-8")).hexdigest()
        headings, blocks = intake.parse(code, "prd")
        fresh, _renamed = intake._anchor(old, headings, blocks, sha)
        record = dict(old, blocks=blocks, changed=fresh)
        self.assertEqual([c["how"] for c in fresh], ["exact"])
        after = Ledger([entry("requirement", "R-0001", blocks=[legacy["id"]])], [record])
        self.assertEqual(after.src_hash({"blocks": [legacy["id"]]})[0], before)
        self.assertEqual(verify.stale_citations(after, [record]), [])


class Anchoring(unittest_case):
    """Items 4, 7, 8 and 10 as units."""

    def test_item4_a_change_in_the_number_of_copies_renames_every_copy(self):
        text = "## 日志\n\n- 结果写入日志。\n- 结果写入日志。\n"
        old = registry(text)
        new = registry(text, text.replace("- 结果写入日志。\n- ", "- 结果写入审计日志。\n- "))
        first = old["blocks"][0]["id"]
        self.assertTrue(first.endswith("-1of2"))
        self.assertNotIn(first, {b["id"] for b in new["blocks"]})          # never a silent move to the other copy
        ledger = Ledger([entry("requirement", "R-0001", blocks=[first])], [new])
        rows = verify.stale_citations(ledger, [new])
        self.assertIn("the number of identical copies", rows[0]["text"])
        line = verify.repoint_lines(ledger, rows)["R-0001"]
        fixed = Ledger([entry("requirement", "R-0001", blocks=line["blocks"])], [new])
        self.assertEqual(verify.stale_citations(fixed, [new]), [])          # current once written

    def test_item7_a_new_parent_item_is_a_move(self):
        text = "## 权限\n\n- 管理员可以：\n  - 删除用户。\n- 普通用户可以：\n  - 查看列表。\n"
        moved = text.replace("  - 删除用户。\n", "").replace("  - 查看列表。\n", "  - 查看列表。\n  - 删除用户。\n")
        new = registry(text, moved)
        self.assertEqual(change(new, "删除用户")["how"], "exact-moved")
        same = registry(text, text.replace("管理员可以：", "管理员可以做："))  # a parent edited, not left
        self.assertNotEqual(change(same, "删除用户")["how"], "exact-moved")

    def test_item8_rule2_stays_on_when_ids_are_only_added(self):
        text = "## 1. 加法\n\n" + C1 + "\n\n## 2. 除法\n\n" + C2 + "\n"
        new = registry(text, text.replace("ValueError。", "ZeroDivisionError。") + "\n## 3. 乘法\n\n- MUST C3：乘法。\n")
        self.assertEqual(change(new, "C2")["how"], "id C2")
        gone = registry(text, text.replace(C1 + "\n", "").replace("ValueError。", "ZeroDivisionError。"))
        self.assertEqual(change(gone, "C2")["ids"], "deleted C1")             # it says what happened

    def test_item10_suggestions_compare_the_text_without_the_label(self):
        text = "## 需求\n\n- MUST C1：员工可以预订会议室\n- MUST C2：管理员可以导出月报\n"
        new = registry(text, text.replace("- MUST C2：管理员可以导出月报\n", "- MUST C3：系统记录日志\n").replace(
            "- MUST C1：", "- MUST C1：x"))
        self.assertNotIn("closest", change(new, "C2"))                     # the shared "MUST Cn：" no longer counts


class Docs(unittest_case):
    """Item 11: assumptions on omission questions, one per question, never on "*"."""

    def test_item11_help_allows_assumptions_on_omission_questions(self):
        omissions = (REPO / "help/omissions.md").read_text("utf-8")
        self.assertNotIn("add no assumption", omissions)
        self.assertIn("covered by one assumption: one per question", omissions)
        self.assertIn('"list the questions as assumptions"', (REPO / "help/open.md").read_text("utf-8"))


class Walks(SourceCase):
    """Items 4-9 walked through next from a planned project with T-0002 TODO."""

    def extend(self, section, needle, extra=None):
        """Append a section, cite its block from a new R-0003 held by T-0002, and reach PLANNED again."""
        self.use("TODO")
        self.prd(C2, C2 + "\n\n" + section)
        rows = [{"kind": "requirement", "as": "r", "source_ids": [], "blocks": [self.block_of(needle)["id"]],
                 "priority": "MUST", "statement": needle},
                {"kind": "scenario", "as": "s", "requirement": "@r", "title": needle, "layer": "unit"},
                {"id": "T-0002", "scenarios": ["SC-0002", "@s"], "replan": "加上 R-0003"}] + (extra or [])
        uncovered = [b for b in self.blocks() if b["id"] not in {rows[0]["blocks"][0]} and b["line"] > 5]
        rows += [{"kind": "exclusion", "block": b["id"], "reason": "示例"} for b in uncovered]
        self.add(rows)
        self.reconfirm()
        self.commit({}, "extended")

    def test_item4_walk_copies(self):
        self.extend("## 2. 日志\n\n- 结果写入日志。\n- 结果写入日志。", "结果写入日志")
        self.prd("- 结果写入日志。\n- 结果", "- 结果写入审计日志。\n- 结果")
        out = self.ordexa("next")[1]
        self.assertIn("R-0003 cites prd:9, the number of identical copies of “结果写入日志。” changed (now 1)", out)
        self.walk(out)
        self.assertNotIn("stale citation:", self.ordexa("verify")[1])
        self.assertEqual(self.req("R-0003")["blocks"], [self.block_of("结果写入日志")["id"]])

    def test_item5_walk_a_line_add_would_refuse_is_the_owner_s_choice(self):
        self.extend("## 2. 乘法\n\n- COULD C3：mul(a, b) 返回积。", "mul(a, b)")
        self.add([{"id": "R-0003", "priority": "COULD", "deferred": "以后再做"}, {"id": "SC-0003", "withdrawn": True},
                  {"id": "T-0002", "scenarios": ["SC-0002"], "replan": "暂缓 R-0003"}])
        self.reconfirm()
        self.prd("COULD C3", "MUST C3")
        out = self.ordexa("next")[1]
        self.assertIn("R-0003: not printed as a line, add would refuse", out)
        self.assertIn("cannot be deferred", out)
        self.assertIsNone(self.batch_lines(out)[0])                          # nothing pasteable that add refuses
        self.assertEqual(self.walk(out), "wait")

    def test_item6_walk_a_reindented_code_block(self):
        self.extend("## 2. 配置\n\n```yaml\nquota:\n  daily: 10\nmonthly: 100\n```", "monthly")
        self.prd("\nmonthly: 100", "\n  monthly: 100")
        out = self.ordexa("next")[1]
        self.assertIn("R-0003 cites prd:9, deleted", out)
        self.assertIn("closest: prd:9", out)
        self.add([{"id": "R-0003", "blocks": [self.block_of("monthly")["id"]]}])  # re-pointed by hand, as offered
        out = self.reconfirm()
        self.assertNotIn("stale citation:", self.ordexa("verify")[1])
        text = (self.root / "plan/tasks/T-0002.md").read_text("utf-8")
        self.assertIn("R-0003 (source text:", text)                          # the basis changed: a replan

    def test_item7_walk_a_nested_item_moved_to_another_parent(self):
        self.extend("## 2. 权限\n\n- 管理员可以：\n  - 删除用户。\n- 普通用户可以：\n  - 查看列表。", "删除用户")
        self.prd("  - 删除用户。\n- 普通用户可以：\n  - 查看列表。", "- 普通用户可以：\n  - 查看列表。\n  - 删除用户。")
        out = self.ordexa("next")[1]
        self.assertIn("moved from “2. 权限” under “管理员可以：” to “2. 权限” under “普通用户可以：”", out)
        self.assertEqual(self.walk(out), "ok")
        self.assertNotIn("stale citation:", self.ordexa("verify")[1])

    def test_item8_walk_an_edit_with_a_new_ID_elsewhere(self):
        self.use("TODO")
        self.prd(C2, C2.replace("ValueError。", "ZeroDivisionError。") + "\n\n## 2. 乘法\n\n- MUST C3：乘法。")
        out = self.ordexa("next")[1]
        self.assertIn("R-0002 cites prd:5, edited (by ID C2)", out)
        objects, _commands = self.printed(out)
        self.assertEqual(objects[0]["blocks"], [self.block_of("ZeroDivisionError")["id"]])
        self.assertIn(self.walk(out), ("ok", "wait"))                        # then C3 waits for its requirement
        self.assertEqual(self.req("R-0002")["blocks"], [self.block_of("ZeroDivisionError")["id"]])
        self.assertNotIn("stale citation:", self.ordexa("verify")[1])
        self.assertIn("1 block(s) unreferenced, 0 MUST", self.ordexa("next")[1])

    def test_item9_walk_MUST_to_WONT_is_the_owner_s_choice(self):
        self.use("TODO")
        self.prd("MUST C1", "WONT C1")
        out = self.ordexa("next")[1]
        self.assertIn("priority keyword changed (by ID C1): MUST → WONT", out)
        self.assertIn("The owner decides: retire it, exclude it, or keep it.", out)
        self.assertIsNone(self.batch_lines(out)[0])
        choice = next(x for x in out.splitlines() if "To exclude it:" in x).split("To exclude it: ")[1]
        self.assertEqual(self.walk("Write: " + choice.replace(", then ", "\nThen:  ")), "ok")  # the owner excludes
        self.assertTrue(self.req("R-0001").get("withdrawn"))
        self.assertNotIn("stale citation:", self.ordexa("verify")[1])
