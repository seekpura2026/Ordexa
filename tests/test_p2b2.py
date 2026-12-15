"""P2b-2 units (PLAN v4.24 §8 "P2b-2 细则", design §6): the item reader and normalisation, the re-anchoring rules,
heading renames, the source hash, the ledger plumbing and the stale-citation cases. Every PRD text is our own."""
import hashlib
import sys
import time
import unittest

from support import REPO

sys.path.insert(0, str(REPO))
from ordexa import intake, verify  # noqa: E402
from ordexa.ledger import Ledger  # noqa: E402

OMISSIONS_PY = "36906e34"  # sha256 of ordexa/omissions.py at main 012ff24: P2b-2 leaves it untouched
PRD = ("# 会议室 PRD\n\n## 3. 预订\n\n- MUST R4：员工可以预订会议室\n- MUST R5：员工可以取消自己的预订\n"
       "- SHOULD R6：管理员可以导出月报\n\n## 4. 其他\n\n- R7：系统记录操作日志\n")


def registry(*texts, alias="prd"):
    """Register the texts in order, as intake.register does, without files: the last source record."""
    record = None
    for text in texts:
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        headings, blocks = intake.parse(text, alias)
        fresh, renamed = intake._anchor(record, headings, blocks, sha) if record else ([], [])
        since = {b["id"]: b.get("since") for b in (record or {}).get("blocks", [])}
        for block in blocks:
            block["since"] = since[block["id"]] if block["id"] in since else sha
        ids = {b["id"] for b in blocks}
        changed = [c for c in (record or {}).get("changed", []) if c["id"] not in ids and c["id"] not in {
            f["id"] for f in fresh}] + fresh
        record = {"alias": alias, "path": alias + ".md", "kind": "prd", "sha256": sha, "headings": headings,
                  "blocks": blocks, "changed": changed, "renamed": (record or {}).get("renamed", []) + renamed}
    return record


def block(record, needle):
    return next(b for b in record["blocks"] + record["changed"] if needle in b["text"])


def change(record, needle):
    return next(c for c in record["changed"] if needle in c["text"])


def entry(kind, ident, **fields):
    item = kind in ("open", "conflict", "reference", "assumption")
    return dict(fields, id=ident, _entity="item" if item else kind, _module="m", _loc="m/{}.jsonl:1".format(kind),
                **({"type": kind} if item else {}))


class Reader(unittest.TestCase):
    """§2.3: the must-read and must-not-read rows, the ambiguities, normalisation, row-number columns."""

    def read(self, text, kind="item"):
        found = intake.item_id(text, kind)
        return found[:2] if found else None

    def test_must_read(self):
        for text, want in (("MUST R4：员工可以预订", ("MUST", "R4")), ("OPEN Q1：是否同步？", ("OPEN", "Q1")),
                           ("**R4**：员工可以预订", ("", "R4")), ("R4. Users book rooms", ("", "R4")),
                           ("R4、员工可以预订", ("", "R4")), ("R4（MUST）：员工可以预订", ("MUST", "R4")),
                           ("[R4] 员工可以预订", ("", "R4")), ("MUST N1: Users can create", ("MUST", "N1")),
                           ("LIB-07：借阅上限", ("", "LIB-07")), ("R4.1：子条目", ("", "R4.1"))):
            self.assertEqual(self.read(text), want, text)
        self.assertEqual(self.read("| N3 | MUST: titles are short |", "row"), ("MUST", "N3"))
        self.assertEqual(intake.item_id("| 2 | R9 | 文本 |", "row", rownum=True)[1], "R9")

    def test_must_not_read(self):
        for text in ("H5 页面需要适配手机", "P95 延迟低于 300 ms", "Python3 环境", "OAuth2 登录", "V2 接口兼容",
                     "Q3 上线", "P0：最高优先级", "P1：其次", "R4 员工可以预订", "R4员工可以预订", "| ID | Rule |"):
            self.assertIsNone(self.read(text, "row" if text.startswith("|") else "item"), text)

    def test_ambiguities(self):
        self.assertEqual(self.read("R4. 文本"), ("", "R4"))
        self.assertIsNone(self.read("R4.1 文本"))                           # no separator after R4.1
        self.assertEqual(self.read("| R4 | R5 | 文本 |", "row"), ("", "R4"))  # the first ID-like cell wins
        self.assertEqual(self.read("MUST P0：文本"), ("MUST", "P0"))        # a look-alike after a keyword

    def test_a_CJK_label_does_not_swallow_text(self):
        text = "MUST R4：员工可以预订"
        found = intake.item_id(text, "item")
        self.assertEqual(text[found[2]:], "员工可以预订")
        self.assertEqual(intake.texts({"kind": "item", "text": text})[2], "员工可以预订")  # keyword and span gone

    def test_normalisation_emphasis_and_links(self):
        a = {"kind": "item", "text": "MUST R4：员工可以 **预订** [会议室](rooms.md)"}
        b = {"kind": "item", "text": "MUST  R4：员工可以预订`会议室`"}
        self.assertEqual(intake.texts(a)[:3], intake.texts(b)[:3])
        code = {"kind": "code", "text": "a = 1\nb = 2"}
        self.assertEqual(intake.texts(code)[0], "a = 1\nb = 2")             # code keeps its lines and spaces

    def test_row_numbers_an_inserted_row_keeps_the_hashes_below(self):
        table = "## 规则\n\n| # | 规则 |\n|---|---|\n| 1 | 甲 |\n| 2 | 乙 |\n| 3 | 丙 |\n"
        before = {b["text"]: intake.texts(b)[2] for b in intake.parse(table, "p")[1] if b.get("rownum")}
        after = intake.parse(table.replace("| 2 | 乙 |\n| 3 | 丙 |", "| 2 | 新 |\n| 3 | 乙 |\n| 4 | 丙 |"), "p")[1]
        self.assertEqual(intake.texts(next(b for b in after if "乙" in b["text"]))[2], before["| 2 | 乙 |"])
        self.assertEqual(intake.texts(next(b for b in after if "丙" in b["text"]))[2], before["| 3 | 丙 |"])

    def test_row_numbers_an_edited_numeric_data_column_goes_stale(self):
        table = "## 限额\n\n| 次数 | 说明 |\n|---|---|\n| 1 | 每日 |\n| 2 | 每周 |\n"
        old = registry(table)
        new = registry(table, table.replace("| 2 | 每周 |", "| 5 | 每周 |"))
        self.assertFalse(any(b.get("rownum") for b in old["blocks"] + new["blocks"]))  # "次数" is data
        self.assertIsNone(change(new, "每周")["successor"])                 # so the edited row is no anchor


class Rules(unittest.TestCase):
    """§3.2 rules 1-3 and §3.3 renames."""

    def test_rule1_a_heading_rename_is_exact_and_recorded(self):
        new = registry(PRD, PRD.replace("## 3. 预订", "## 3. 预约"))
        self.assertEqual({c["how"] for c in new["changed"]}, {"exact"})
        self.assertEqual([(r["old_title"], r["new_title"]) for r in new["renamed"]], [("3. 预订", "3. 预约")])

    def test_rule1_a_parent_rename_where_the_parent_has_no_blocks(self):
        text = "## 3. 功能\n\n### 3.1 预订\n\n- MUST R4：员工可以预订\n\n### 3.2 取消\n\n- MUST R5：员工可以取消\n"
        new = registry(text, text.replace("## 3. 功能", "## 3. 功能需求"))
        self.assertEqual({c["how"] for c in new["changed"]}, {"exact"})
        self.assertEqual([r["new_title"] for r in new["renamed"]], ["3. 功能需求"])  # path-only renames: no label

    def test_rule1_the_title_flip_both_ways(self):
        two = PRD + "\n# 附录\n\n- 术语表\n"
        for old, new in ((PRD, two), (two, PRD)):
            record = registry(old, new)
            hows = {c["text"]: c["how"] for c in record["changed"]}
            self.assertEqual(hows.get("MUST R4：员工可以预订会议室"), "exact", (old == PRD, hows))
            self.assertEqual(record["renamed"], [])                         # the titles are the same

    def test_rule1_a_rename_plus_an_edit_a_deletion_and_a_reorder(self):
        text = PRD.replace("## 3. 预订", "## 3. 预约").replace("取消自己的预订", "取消自己的预订和别人的")
        text = text.replace("- SHOULD R6：管理员可以导出月报\n", "").replace(
            "- MUST R4：员工可以预订会议室\n- MUST R5：员工可以取消自己的预订和别人的\n",
            "- MUST R5：员工可以取消自己的预订和别人的\n- MUST R4：员工可以预订会议室\n")
        new = registry(PRD, text)
        self.assertEqual(change(new, "R4")["how"], "exact")
        self.assertEqual(len(new["renamed"]), 1)
        self.assertIsNone(change(new, "R6")["successor"])
        self.assertEqual(change(new, "R5")["how"], "ids-changed")  # R6 left and R5's neighbours moved: rule 2 off

    def test_rule1_same_heading_reformatting(self):
        new = registry(PRD, PRD.replace("MUST R4：员工可以预订会议室", "**MUST R4**：员工可以预订**会议室**"))
        self.assertEqual(change(new, "R4")["how"], "exact")

    def test_rule1_identical_text_in_another_section_is_exact_moved(self):
        text = PRD.replace("- MUST R5：员工可以取消自己的预订\n", "") + "- MUST R5：员工可以取消自己的预订\n"
        self.assertEqual(change(registry(PRD, text), "R5")["how"], "exact-moved")

    def test_duplicates_pair_in_order_and_a_count_change_loses_one(self):
        text = "## 甲\n\n- 同一句\n- 同一句\n\n## 乙\n\n- 同一句\n"
        renamed = registry(text, text.replace("## 甲", "## 甲方"))
        self.assertEqual([c["how"] for c in renamed["changed"]], ["exact", "exact"])
        fewer = registry(text, text.replace("- 同一句\n- 同一句\n", "- 同一句\n"))
        self.assertEqual(sorted(c["successor"] is not None for c in fewer["changed"]), [False, True])  # P2b-2c

    def test_rule2_an_edit(self):
        self.assertEqual(change(registry(PRD, PRD.replace("导出月报", "导出周报")), "R6")["how"], "id R6")

    def test_rule2_an_edit_plus_an_appended_item_neighbours_agree(self):
        text = PRD.replace("导出月报", "导出周报").replace("- R7：系统记录操作日志\n", "- R7：系统记录操作日志\n- R8：新条目\n")
        self.assertEqual(change(registry(PRD, text), "R6")["how"], "id R6")

    def test_rule2_off_after_delete_renumber_and_edit(self):
        text = PRD.replace("- MUST R4：员工可以预订会议室\n", "").replace("R5", "R4").replace("R6：管理员可以导出月报",
                                                                                         "R5：管理员可以导出周报")
        new = registry(PRD, text)
        self.assertEqual(change(new, "R5：员工")["how"], "exact")           # pass 2 saw R5 -> R4: renumbered
        self.assertEqual(change(new, "导出月报")["how"], "ids-changed")
        self.assertIsNone(change(new, "导出月报")["successor"])

    def test_one_side_without_an_ID_is_no_renumbering(self):
        new = registry(PRD, PRD.replace("R7：系统记录操作日志", "系统记录操作日志"))
        self.assertEqual(change(new, "R7")["how"], "exact")

    def test_keyword_change_is_rule2_and_keeps_the_hash(self):
        new = registry(PRD, PRD.replace("MUST R5", "COULD R5"))
        self.assertEqual(change(new, "R5")["how"], "id R5")
        old_ledger = Ledger([], [registry(PRD)])
        req = {"blocks": [block(registry(PRD), "R5")["id"]]}
        self.assertEqual(Ledger([], [new]).src_hash(req)[0], old_ledger.src_hash(req)[0])

    def test_rule3_a_suggestion_skips_blocks_that_already_end_a_chain(self):
        text = PRD.replace("- R7：系统记录操作日志\n", "- R8：系统记录全部操作日志\n")
        record = registry(PRD, text)
        self.assertEqual(change(record, "R7")["closest"], block(record, "R8")["id"])
        self.assertGreaterEqual(change(record, "R7")["ratio"], intake.FLOOR)
        text = PRD.replace("预订会议室", "预订会议室，系统记录操作日志").replace("- R7：系统记录操作日志\n", "")
        record = registry(PRD, text)                                         # R4's new block ends R4's chain
        self.assertEqual(change(record, "R4")["how"], "id R4")
        self.assertNotIn("closest", change(record, "R7"))

    def test_over_time_chains_and_reverts(self):
        one, two = PRD.replace("导出月报", "导出周报"), PRD.replace("导出月报", "导出周报").replace("## 4. 其他", "## 4. 杂项")
        record = registry(PRD, one, two)
        ledger = Ledger([], [record])
        end, links = ledger.chain(block(registry(PRD), "R6")["id"])
        self.assertEqual(end, block(record, "导出周报")["id"])
        self.assertEqual([x["how"] for x in links], ["id R6"])
        back = registry(PRD, one, PRD)
        self.assertNotIn(block(registry(PRD), "R6")["id"], {c["id"] for c in back["changed"]})  # it reappeared
        self.assertEqual(Ledger([], [back]).chain(block(registry(PRD), "R6")["id"]), (block(back, "R6")["id"], []))

    def test_hash_multi_block_citations_keep_it_under_a_rename_and_a_reformat(self):
        refs = [block(registry(PRD), "R4")["id"], block(registry(PRD), "R6")["id"]]
        text = PRD.replace("## 3. 预订", "## 3. 预约").replace("导出月报", "导出 **月报**")
        before = Ledger([], [registry(PRD)]).src_hash({"blocks": refs})[0]
        self.assertEqual(Ledger([], [registry(PRD, text)]).src_hash({"blocks": refs})[0], before)
        self.assertEqual(Ledger([], [registry(PRD)]).src_hash({"blocks": refs[::-1]})[0], before)  # sorted texts
        edited = registry(PRD, PRD.replace("导出月报", "导出周报"))
        self.assertNotEqual(Ledger([], [edited]).src_hash({"blocks": refs})[0], before)

    def test_speed_400_blocks_40_changed_under_a_second(self):
        def doc(edit):
            out = ["# 规格"]
            for s in range(20):
                out.append("\n## {}. 节 {}\n".format(s + 1, s))
                for i in range(19):
                    n = s * 19 + i
                    text = "第 {} 条：用户在第 {} 步可以完成操作 {}".format(n, s, n * 7)
                    out.append("- " + (text + "，并收到通知" if edit and n % 10 == 0 else text))
                code = "\n".join("value_{} = compute({}, {})".format(k, k, s) for k in range(200))
                out.append("\n```\n" + (code.replace("value_3 ", "value_3b ") if edit and s % 5 == 0 else code)
                           + "\n```\n")
            return "\n".join(out)
        old, new = doc(False), doc(True)
        self.assertEqual(len(intake.parse(old, "p")[1]), 400)
        started = time.perf_counter()
        record = registry(old, new)
        self.assertLess(time.perf_counter() - started, 1.0)
        self.assertGreaterEqual(len(record["changed"]), 40)


class Plumbing(unittest.TestCase):
    """§2.2: the ledger needs the registry; the cache; same work through chain ends."""

    def test_a_ledger_without_sources_fails(self):
        with self.assertRaises(TypeError):
            Ledger([])  # pylint: disable=no-value-for-parameter

    def test_the_cache(self):
        ledger = Ledger([], [registry(PRD)])
        req = {"blocks": [block(registry(PRD), "R4")["id"]]}
        self.assertIs(ledger.src_hash(req), ledger.src_hash(req))
        self.assertEqual(Ledger([], []).src_hash({})[0], "-")

    def test_same_work_after_a_rename_and_an_ID_anchored_edit(self):
        old = block(registry(PRD), "R5")["id"]
        work = {"R-0001": {"blocks": [old], "statement": "员工可以取消自己的预订"}}
        for text in (PRD.replace("## 3. 预订", "## 3. 预约"), PRD.replace("取消自己的预订", "取消自己的预订（会前）")):
            record = registry(PRD, text)
            now = block(record, "R5")["id"]
            ledger = Ledger([entry("requirement", "R-0002", blocks=[now], statement="员工可以取消自己的预订")], [record])
            self.assertTrue(ledger.same_work("R-0002", work), text)
        gone = registry(PRD, PRD.replace("- MUST R5：员工可以取消自己的预订\n", ""))
        self.assertEqual(Ledger([], [gone]).with_ends([old]), {old})        # a gone marker is never a member


class Omissions(unittest.TestCase):
    """The frozen list and matching are untouched; units() gets P1's excluded set on the same registry."""

    def test_the_list_digest_is_unchanged(self):
        import json
        stamp = json.loads((REPO / "omissions.json").read_text("utf-8"))
        self.assertTrue(str(stamp.get("digest", "")).startswith("b44aab52"), stamp.get("digest"))
        self.assertEqual(hashlib.sha256((REPO / "ordexa/omissions.py").read_bytes()).hexdigest()[:8], OMISSIONS_PY)

    def test_units_get_P1_s_excluded_set(self):
        from ordexa import omissions
        text = PRD + "\n## 5. 背景\n\n- 历史说明\n- 另一段\n"
        record = registry(text)
        entries = [entry("requirement", "R-0001", blocks=[block(record, "R4")["id"]]),
                   entry("exclusion", "EX-0001", heading="prd#" + intake.hash8("背景"), reason="背景"),
                   entry("exclusion", "EX-0002", block=block(record, "R7")["id"], reason="日志不做")]
        ledger = Ledger(entries, [record])
        p1 = {b["id"] for b in record["blocks"] if b["trail"] == ["背景"] or "R7" in b["text"]}
        self.assertEqual(verify.coverage(ledger, [record])[1], p1)
        self.assertEqual({u[2] for u in omissions.units(ledger, [record]) if u[3]},
                         {"历史说明", "另一段", "R7:系统记录操作日志", "5. 背景"})  # NFKC


class Citations(unittest.TestCase):
    """§3.4: each citer kind, each case, its message and its line."""

    def stale(self, entries, *texts):
        record = registry(*texts)
        ledger = Ledger(entries, [record])
        rows = verify.stale_citations(ledger, [record])
        return rows, verify.repoint_lines(ledger, rows), record

    def test_an_edited_excluded_row_an_OPEN_and_a_reference_give_re_point_lines(self):
        table = PRD + "\n## 5. 非目标\n\n| ID | 说明 |\n|---|---|\n| X1 | 不做移动端 |\n"
        old = registry(table)
        entries = [entry("exclusion", "EX-0001", block=block(old, "X1")["id"], reason="非目标"),
                   entry("open", "Q-0001", blocks=[block(old, "R4")["id"]], text="?", on=["R-0001"]),
                   entry("reference", "REF-0001", blocks=[block(old, "R7")["id"]], text="日志", on=["R-0001"])]
        text = table.replace("不做移动端", "不做移动端和平板").replace("预订会议室", "预订会议室和工位").replace(
            "记录操作日志", "记录全部操作日志")
        rows, lines, new = self.stale(entries, table, text)
        self.assertEqual(sorted(r["case"] for r in rows), ["edited"] * 3)
        self.assertEqual(lines["EX-0001"], {"id": "EX-0001", "block": block(new, "不做移动端和平板")["id"]})
        self.assertEqual(lines["Q-0001"]["blocks"], [block(new, "和工位")["id"]])
        self.assertEqual(lines["REF-0001"]["blocks"], [block(new, "全部操作日志")["id"]])

    def test_messages_edited_with_keyword_moved_under_an_exclusion_deleted(self):
        old = registry(PRD)
        refs = {k: block(old, k)["id"] for k in ("R4", "R5", "R6", "R7")}
        entries = [entry("requirement", "R-000" + k[1], blocks=[refs[k]], priority="MUST", priority_source="prd")
                   for k in refs]
        text = PRD.replace("MUST R4：员工可以预订会议室", "COULD R4：员工可以预订会议室和工位")
        text = text.replace("- MUST R5：员工可以取消自己的预订\n", "").replace("- SHOULD R6：管理员可以导出月报\n", "")
        text += "- MUST R5：员工可以取消自己的预订\n\n## 9. 非目标\n\n- SHOULD R6：管理员可以导出月报\n"
        entries.append(entry("exclusion", "EX-0001", heading="prd#" + intake.hash8("非目标"), reason="以后再做"))
        rows, lines, _new = self.stale(entries, PRD, text)
        gone = self.stale(entries, PRD, PRD.replace("- R7：系统记录操作日志\n", ""))
        said = {r["entry"]["id"]: (r["case"], r["text"]) for r in rows + gone[0]}
        self.assertEqual(said["R-0004"][0], "edited")
        self.assertIn("edited (by ID R4)", said["R-0004"][1])
        self.assertIn("MUST → COULD", said["R-0004"][1])
        self.assertEqual(lines["R-0004"]["priority"], "COULD")
        self.assertIn("moved from “3. 预订” to “4. 其他”", said["R-0005"][1])
        self.assertEqual(said["R-0006"][0], "excluded")
        self.assertIn("(EX-0001: 以后再做)", said["R-0006"][1])
        self.assertNotIn("R-0006", lines)                                    # the owner decides
        self.assertIn("deleted", said["R-0007"][1])
        self.assertNotIn("R-0007", lines)
        self.assertNotIn("R-0007", gone[1])

    def test_one_of_n_identical_copies_removed(self):
        text = "## 甲\n\n- 同一句\n- 同一句\n"
        old = registry(text)
        rows, lines, new = self.stale([entry("requirement", "R-000" + str(k + 1), blocks=[b["id"]]) for k, b in
                                       enumerate(old["blocks"])], text, "## 甲\n\n- 同一句\n")
        self.assertEqual(len(rows), 1)                                       # one copy carried, one deleted
        self.assertIn("deleted", rows[0]["text"])
        self.assertEqual(lines, {})                                          # P2b-2c item 1: no line to a copy

    def test_current_citations_through_exact_chains_carry_coverage(self):
        old = registry(PRD)
        entries = [entry("requirement", "R-000" + k[1], blocks=[block(old, k)["id"]]) for k in ("R4", "R5", "R6",
                                                                                                "R7")]
        record = registry(PRD, PRD.replace("## 3. 预订", "## 3. 预约"))
        ledger = Ledger(entries, [record])
        used, excluded, uncovered, split = verify.coverage(ledger, [record])
        self.assertEqual((len(used), uncovered, split["carried"]), (4, [], 3))
        self.assertEqual(verify.stale_citations(ledger, [record]), [])
        self.assertEqual(verify.coverage(Ledger(entries, [old]), [old])[3]["carried"], 0)


if __name__ == "__main__":
    unittest.main()
