"""P2a-2 regressions (PLAN v4.15 §8 P2 "P2a-2 细则", D-16): the omission check, first version."""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from state_support import StateCase
from support import MEETING_PRD, REPO, SMALL_PRD, ProjectCase

sys.path.insert(0, str(REPO))
from ordexa import intake, omissions  # noqa: E402
from ordexa.ledger import Ledger  # noqa: E402

NOTE = "common omission(s) possibly missing have no disposition"


def judged(text, kind="prd"):
    """{item ID: mentioned?} and page applicability for a Markdown text (no ledger)."""
    headings, blocks = intake.parse(text, "prd")
    rows = omissions.status(Ledger([], []), [{"alias": "prd", "kind": kind, "headings": headings, "blocks": blocks}])
    return {r["id"]: bool(r["hits"]) for r in rows}, rows


def deleted(only_r7=False):
    """The meeting-room PRD with the fixed deletion set (PLAN P2a-2 item 10), or with R7 alone deleted."""
    lines = MEETING_PRD.read_text("utf-8").split("\n")
    edits = {7: ("、取消", ""), 8: ("，可代取消任何预订", ""), 19: ("并发提交时也必须保证不重叠。", ""),
             22: ("、被管理员取消时", "")}
    for number, (old, new) in ({} if only_r7 else edits).items():
        assert old in lines[number - 1], (number, old)
        lines[number - 1] = lines[number - 1].replace(old, new, 1)
    assert lines[20].startswith("- MUST R7：")
    return "\n".join(lines[:20] + lines[21:])


class MatchingTests(ProjectCase):
    """Item 4: boundaries, headings, the not-counted phrases, the page precondition; item 10: the deletion set."""

    def test_word_boundaries(self):
        for word, text in (("app", "App端"), ("h5", "H5页面"), ("email", "email通知"), ("web", "Web系统"),
                           ("app", "ＡＰＰ端")):
            self.assertTrue(omissions.found(word, unicodedata.normalize("NFKC", text)), text)
        for word, text in (("app", "app_id"), ("log", "login"), ("ui", "build"), ("up to", "setup to")):
            self.assertFalse(omissions.found(word, text), text)

    def test_headings_count_and_excluded_blocks_are_marked(self):
        found, rows = judged("# T\n\n## 审计\n普通的一段话。\n\n## 其他\n- 删除帐号后保留 30 天。\n")
        self.assertTrue(found["OM-ACT-AUDIT"], "a heading mentions it")
        self.assertEqual(next(r for r in rows if r["id"] == "OM-ACT-AUDIT")["hits"][0][1], "prd:3")
        self.start("# T\n\n## 1. 需求\n- MUST R1：用户可以建笔记。\n\n## 2. 背景\n用户删除笔记以后可以撤销。\n")
        ids = {b["line"]: b["id"] for b in self.blocks()}
        self.add([{"kind": "requirement", "source_ids": ["R1"], "blocks": [ids[4]], "priority": "MUST",
                   "statement": "用户可以建笔记。"},
                  {"kind": "scenario", "requirement": "R-0001", "title": "建笔记", "layer": "unit"},
                  {"kind": "exclusion", "heading": self.heading("2. 背景"), "reason": "背景"}])
        self.ordexa("plan", "--scope", expect=0)
        page = (self.root / "plan/SCOPE.md").read_text("utf-8")
        self.assertIn("- OM-ACT-UNDO 能否撤销、取消、退款：已提到 “撤销” prd:7（排除项里）", page)
        self.assertIn("- OM-PAGE-*：源文件里没有页面词，页面类各项整类不适用。", page)
        self.assertNotIn("- OM-PAGE-STATES", page)

    def test_not_counted_phrases(self):
        cases = {"OM-PAGE-WIDTH": ("请输入手机号和手机验证码。", "手机上也能用。"),
                 "OM-ACT-AUDIT": ("文档变更记录见附录；修订记录同上。", "保留操作日志。"),
                 "OM-DATA-DELETE": ("可以注销登录、清除筛选、清除缓存。", "可以删除笔记。"),
                 "OM-ACT-NOTIFY": ("填写邮件地址或邮箱地址。", "发邮件给他。"),
                 "OM-DATA-PRIVACY": ("过滤敏感词。", "注意隐私。"),
                 "OM-PAGE-STATES": ("列表底部有加载更多。", "加载中显示转圈。")}
        for item, (no, yes) in cases.items():
            self.assertFalse(judged("# T\n\n## 页面\n" + no + "\n")[0][item], no)
            self.assertTrue(judged("# T\n\n## 页面\n" + yes + "\n")[0][item], yes)
        self.assertFalse(judged("# T\n\n## A\n管理员登录后有角色。\n")[0]["OM-ACT-WHO"], "roles alone are no restriction")
        self.assertTrue(judged("# T\n\n## A\n仅限管理员操作。\n")[0]["OM-ACT-WHO"])
        self.assertTrue(judged("# T\n\n## A\nAt most 5 items; it may raise an exception.\n")[0]["OM-ACT-LIMIT"])

    def test_page_words_only_count_in_prd_sources(self):
        rows = judged("# T\n\n## A\n界面要好看。\n", kind="spec")[1]
        self.assertFalse(any(r["applies"] for r in rows if r["id"].startswith("OM-PAGE-")))
        rows = judged("# T\n\n## A\n界面要好看。\n")[1]
        self.assertTrue(all(r["applies"] for r in rows if r["id"].startswith("OM-PAGE-")))
        self.assertFalse(judged("# T\n\n## A\nThe web page and its pages.\n")[1][-1]["applies"], "no bare web/page")

    def test_meeting_room_deletion_set_flips_undo_and_concurrency_only(self):
        before = judged(MEETING_PRD.read_text("utf-8"))[0]
        after = judged(deleted())[0]
        self.assertTrue(before["OM-ACT-UNDO"] and before["OM-ACT-CONC"])
        self.assertFalse(after["OM-ACT-UNDO"] or after["OM-ACT-CONC"])
        self.assertEqual({k: v for k, v in before.items() if k not in ("OM-ACT-UNDO", "OM-ACT-CONC")},
                         {k: v for k, v in after.items() if k not in ("OM-ACT-UNDO", "OM-ACT-CONC")})
        self.assertEqual(sorted(k for k, v in before.items() if not v), [
            "OM-ACT-AUDIT", "OM-DATA-DELETE", "OM-DATA-RETAIN", "OM-PAGE-DENIED", "OM-PAGE-STATES"])

    def test_meeting_room_shadow_deleting_R7_alone_leaves_undo_mentioned(self):
        found, rows = judged(deleted(only_r7=True))
        self.assertTrue(found["OM-ACT-UNDO"], "the first version judges the whole project (its limit)")
        self.assertEqual([h[1] for h in next(r for r in rows if r["id"] == "OM-ACT-UNDO")["hits"]],
                         ["prd:7", "prd:8", "prd:21"])

    def test_the_list_is_checked(self):
        spec = importlib.util.spec_from_file_location("build_omissions", str(REPO / "tools" / "build_omissions.py"))
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        doc = tool.build()
        self.assertEqual(tool.problems(doc), [])
        self.assertEqual(json.loads((REPO / "omissions.json").read_text("utf-8")), doc, "omissions.json is current")
        broken = json.loads(json.dumps(doc))
        broken["items"][0]["words"].append("失败")
        broken["items"][1]["words"].append("撤销记录")
        broken["items"][2]["category"] = "page"
        broken["items"][3]["words"] = []
        broken["items"].append(dict(broken["items"][4]))
        found = "\n".join(tool.problems(broken))
        for text in ("'失败' is in OM-ACT-WHO and OM-ACT-FAIL", "'撤销记录' (OM-ACT-FAIL) contains '撤销'",
                     "OM-ACT-UNDO: unknown category page", "OM-ACT-CONC: no mention words",
                     "duplicate ID OM-ACT-LIMIT"):
            self.assertIn(text, found)
        out = subprocess.run([sys.executable, "-I", str(REPO / "tools" / "check_budgets.py")], capture_output=True,
                             text=True).stdout
        self.assertIn("omissions.json {} (valid, current)".format(doc["version"]), out)


class OmissionPathTests(ProjectCase):
    """Items 5-7 and 10: dispositions, verify, next and the page, walked through the hints."""

    follow = StateCase.follow
    state_line = StateCase.state_line

    def page(self):
        return (self.root / "plan/SCOPE.md").read_text("utf-8")

    def o10(self):
        return [x for x in self.ordexa("verify")[1].splitlines() if x.startswith("O10 ")]

    def covered(self):
        self.small_covered()
        self.add([{"id": "Q-0001", "on": ["*"], "blocking": False}])

    def test_intake_to_scoped_with_a_wrong_check_fixed_through_its_hint(self):
        self.covered()
        text = self.ordexa("next")[1]
        missing = [x.split()[3] for x in self.o10()]
        self.assertEqual(missing, ["OM-ACT-WHO", "OM-ACT-FAIL", "OM-ACT-UNDO", "OM-ACT-CONC", "OM-ACT-AUDIT",
                                   "OM-ACT-NOTIFY", "OM-DATA-RETAIN", "OM-DATA-DELETE", "OM-DATA-PRIVACY"])
        self.assertIn("Do:    Generate the scope page", text)
        self.assertIn("       9 " + NOTE + ": ordexa verify lists them; ordexa help omissions", text)
        out = self.add([{"kind": "omission", "check": "OM-ACT-UNDOO", "covered_by": ["R-0001"]}], expect=1)[1]
        self.assertIn("check OM-ACT-UNDOO is not in the omission list (did you mean OM-ACT-UNDO?)", out)
        self.assertIn("fix every listed line, then run add again", out, "a batch-line I02 keeps the batch fix")
        self.assertIn(self.follow(out), ("ok", "wait"))
        fixed = re.search(r"did you mean (OM-[A-Z-]+)\?", out).group(1)
        rows = [{"kind": "omission", "check": fixed, "covered_by": ["R-0001"]}]
        rows += [{"kind": "omission", "check": x.split()[3], "open": "Q-0001"} for x in self.o10()
                 if x.split()[3] != fixed]
        self.add(rows)
        self.assertEqual(self.o10(), [])
        self.assertNotIn(NOTE, self.ordexa("next")[1])
        self.assertIn(self.follow(""), ("ok", "wait"))
        self.assertIn("State: SCOPE_PENDING", self.ordexa("next")[1])
        self.assertIn("去向：提问：Q-0001", self.page())
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.assertIn("State: SCOPED", self.ordexa("next")[1])
        self.assertIn("OM-ACT-WHO", self.ordexa("add", "--list", "omission")[1])

    def test_withdrawing_a_covering_requirement_lapses_the_disposition(self):
        self.covered()
        untreated = [x.split()[3] for x in self.o10()]
        self.add([{"kind": "omission", "check": untreated[0], "covered_by": ["R-0001"]}] + [
            {"kind": "omission", "check": c, "open": "Q-0001"} for c in untreated[1:]])
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "scope")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        block = next(b["id"] for b in self.blocks() if b["line"] == 7)
        out = self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                        {"id": "Q-0001", "on": ["R-0003"]},
                        {"kind": "exclusion", "block": block, "reason": "负责人去掉"}])[1]
        self.assertNotIn("E01", self.ordexa("verify")[1], "a disposition is history, never E01")
        self.assertIn("1 " + NOTE, self.ordexa("next")[1])
        self.assertIn(self.follow(out), ("ok", "wait"))
        verify = self.ordexa("verify")
        self.assertEqual(verify[0], 0, verify[1])
        self.assertIn("0 blocking finding(s).", verify[1])
        lapsed = [x for x in self.o10() if "disposition lapsed" in x]
        self.assertEqual(len(lapsed), 1, self.o10())
        self.assertIn("{} ".format(untreated[0]), lapsed[0])
        self.assertIn("disposition lapsed: R-0001 withdrawn; update it: {\"id\":\"M-0001\",\"covered_by\":null,"
                      "\"open\":\"Q-…\"} or {\"id\":\"M-0001\",\"covered_by\":[\"R-…\"]}", lapsed[0])
        self.assertIn("去向：已写在：R-0001（已撤回）", self.page())
        self.assertIn("去向失效：R-0001 withdrawn；未处理", self.page())
        self.add([{"id": "M-0001", "covered_by": None, "open": "Q-0001"}])
        self.assertEqual(self.o10(), [])

    def test_a_source_edit_changes_the_judgement_and_the_disposition_shown(self):
        self.covered()
        self.add([{"kind": "omission", "check": "OM-ACT-UNDO", "na": "笔记不能撤销"}])
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("- OM-ACT-UNDO 能否撤销、取消、退款：可能遗漏；去向：不适用：笔记不能撤销", self.page())
        self.assertFalse([x for x in self.o10() if "now mention" in x])
        self.write("docs/PRD.md", SMALL_PRD.replace("- SHOULD N2:", "- SHOULD N2: Users can undo a change.\n"
                                                                    "- SHOULD N2b:"))
        self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        found = [x for x in self.o10() if "now mention" in x]
        self.assertEqual(len(found), 1)
        self.assertIn("M-0001 is na, but the sources now mention OM-ACT-UNDO (prd:8): review it", found[0])
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("- OM-ACT-UNDO 能否撤销、取消、退款：已提到 “undo” prd:8；去向：不适用：笔记不能撤销", self.page())
        text = self.ordexa("next")[1]
        self.assertIn(self.follow(text), ("ok", "wait"))

    def test_O10_lines_positive_and_negative(self):
        self.covered()
        self.assertTrue(self.o10())
        self.assertFalse([x for x in self.o10() if "answered na" in x or "cites no source" in x])
        self.add([{"kind": "requirement", "statement": "Notes are kept.", "priority": "SHOULD",
                   "deferred": "later"},
                  {"kind": "omission", "check": "OM-DATA-RETAIN", "covered_by": ["R-0004"]},
                  {"kind": "omission", "check": "OM-ACT-*", "na": "a single-user tool"},
                  {"kind": "omission", "check": "OM-ACT-LIMIT", "na": "no limits"}])
        lines = self.o10()
        self.assertIn("O10 omissions - 7 question(s) answered na: OM-ACT-WHO, OM-ACT-FAIL, OM-ACT-UNDO, OM-ACT-CONC, "
                      "OM-ACT-LIMIT, OM-ACT-AUDIT, OM-ACT-NOTIFY", lines)
        self.assertTrue([x for x in lines if "M-0001 covered_by R-0004: it cites no source block" in x])
        self.assertTrue([x for x in lines if "M-0003 is na, but the sources now mention OM-ACT-LIMIT" in x])
        self.assertFalse([x for x in lines if "OM-ACT-FAIL" in x and "possibly missing" in x], "the wildcard")
        self.add([{"kind": "decision", "on": ["R-0004"], "channel": "chat", "quote": "保留", "text": "笔记保留"}])
        self.assertFalse([x for x in self.o10() if "cites no source" in x], "an owner decision on it is a source")

    def test_next_shows_its_detail_only_at_the_generate_step(self):
        self.start(SMALL_PRD)
        self.assertNotIn(NOTE, self.ordexa("next")[1], "not while the coverage is open")
        self.covered_again()
        self.assertIn(NOTE, self.ordexa("next")[1])
        self.ordexa("plan", "--scope", expect=0)
        self.assertNotIn(NOTE, self.ordexa("next")[1], "not once the page is written")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        marked = [x for x in self.o10() if "(untreated on the confirmed page)" in x]
        self.assertEqual(len(marked), len(self.o10()))
        self.assertNotIn(NOTE, self.ordexa("next")[1])

    def covered_again(self):
        ids = {b["line"]: b["id"] for b in self.blocks()}
        self.add([
            {"kind": "exclusion", "heading": self.heading("1. Background"), "reason": "background"},
            {"kind": "exclusion", "heading": self.heading("3. Open"), "reason": "tracked as Q item"},
            {"kind": "requirement", "as": "n1", "source_ids": ["N1"], "blocks": [ids[7]], "priority": "MUST",
             "statement": "Users can create a note with a title."},
            {"kind": "requirement", "source_ids": ["N2"], "blocks": [ids[8]], "priority": "SHOULD",
             "statement": "Users can tag notes.", "deferred": "later"},
            {"kind": "requirement", "as": "n3", "source_ids": ["N3"], "blocks": [ids[12], ids[14]],
             "priority": "MUST", "statement": "titles are at most 80 characters"},
            {"kind": "scenario", "requirement": "@n1", "title": "create", "layer": "unit"},
            {"kind": "scenario", "requirement": "@n3", "title": "81 chars", "negative": True, "layer": "unit"}])

    def test_batch_refusals_name_a_line_that_works(self):
        self.covered()
        cases = [({"kind": "omission", "check": "OM-ACT-UNDO", "covered_by": ["R-0001"], "open": "Q-0001"},
                  r'this line keeps exactly one way: covered_by, open or na \(it has covered_by, open\), '
                  r'e\.g\. (\{.*?\})\n'),
                 ({"kind": "omission", "check": "OM-ACT-*", "open": "Q-0001"}, None),
                 ({"kind": "omission", "check": "OM-ACT-UNDO", "covered_by": ["R-0099"]}, None)]
        out = self.add([cases[0][0]], expect=1)[1]
        fix = json.loads(re.search(cases[0][1], out).group(1))
        self.assertEqual(fix, {"kind": "omission", "check": "OM-ACT-UNDO", "covered_by": ["R-0001"]})  # P2a-2b
        self.assertIn(self.follow(out), ("ok", "wait"))
        self.assertIn("OM-ACT-* takes only na; name one question (e.g. OM-ACT-WHO)",
                      self.add([cases[1][0]], expect=1)[1])
        self.assertIn("points to R-0099, which is missing", self.add([cases[2][0]], expect=1)[1])
        self.add([{"kind": "omission", "check": "OM-ACT-UNDO", "covered_by": ["R-0001"]}])
        out = self.add([{"kind": "omission", "check": "OM-ACT-UNDO", "open": "Q-0001"}], expect=1)[1]
        line = json.loads(re.search(r"change M-0001 instead, e\.g\. (\{.*?\})", out).group(1))
        self.assertEqual(line, {"id": "M-0001", "covered_by": None, "open": "Q-0001"})
        self.add([line])
        self.assertEqual(self.ledger("item")[-1]["open"], "Q-0001")
        self.assertIn(self.follow(out), ("ok", "wait"))

    def test_a_collecting_open_answered_by_closes_leaves_every_basis(self):
        self.covered()
        self.add([{"kind": "task", "outcome": "create", "scenarios": ["SC-0001"], "write_scope": ["src/a.py"]},
                  {"kind": "task", "outcome": "limit", "scenarios": ["SC-0002"], "write_scope": ["src/b.py"]},
                  {"kind": "omission", "check": "OM-ACT-UNDO", "open": "Q-0001"}])
        self.add([{"kind": "decision", "closes": "Q-0001", "channel": "chat", "quote": "不用撤销，也不同步",
                   "text": "不撤销、不同步"}])
        self.assertNotIn("needs replan", self.ordexa("verify")[1], "no task needs a replan")
        self.assertIn("（D-0001：不撤销、不同步）", (self.ordexa("plan", "--scope", expect=0), self.page())[1])
        self.add([{"kind": "open", "as": "q", "on": ["*"], "text": "撤销？", "blocking": False},
                  {"kind": "assumption", "covers": "@q", "text": "不撤销"}])
        self.add([{"kind": "decision", "overturns": ["A-0001"], "channel": "chat", "quote": "要撤销", "text": "要撤销"}])
        self.assertEqual(self.ordexa("verify")[1].count("needs replan"), 2, "an assumption on \"*\": every task")


class ListChangeTests(StateCase):
    """Item 9 (S0 cell) and the entries whose question left the list, with a changed copy of the tool."""

    def tool_copy(self, change):
        folder = Path(tempfile.mkdtemp(prefix="ordexa-tool-"))
        self.addCleanup(shutil.rmtree, str(folder), True)
        for name in ("ordexa", "bin", "help"):
            shutil.copytree(str(REPO / name), str(folder / name))
        for name in ("rules.json", "omissions.json"):
            shutil.copy(str(REPO / name), str(folder / name))
        listed = json.loads((folder / "omissions.json").read_text("utf-8"))
        change(listed)
        (folder / "omissions.json").write_text(json.dumps(listed, ensure_ascii=False), encoding="utf-8")
        return folder / "bin" / "ordexa"

    def run_with(self, launcher, *args):
        done = subprocess.run([sys.executable, "-I", str(launcher)] + list(args), cwd=str(self.root),
                              capture_output=True, text=True, encoding="utf-8")
        return done.returncode, done.stdout + done.stderr

    def test_S0_P8_the_omission_list_changed(self):
        self.use("TODO")
        self.assertTrue(self.state_line().startswith("State: PLANNED"))

        def bump(listed):
            listed["version"], listed["digest"] = "1.0.1", "f" * 64
            listed["items"][2]["words"].append("作废")
        launcher = self.tool_copy(bump)
        self.assertIn("State: INTAKE", self.run_with(launcher, "next")[1], "the confirmation lapsed")
        self.assertIn("E14", self.run_with(launcher, "begin", "T-0001")[1])
        self.assertEqual(self.run_with(launcher, "plan", "--scope")[0], 0)
        page = (self.root / "plan/SCOPE.md").read_text("utf-8")
        self.assertIn("遗漏清单 v1.0.1 ffffffff", page)
        self.assertIn("- 遗漏清单从 {} 变为 v1.0.1 ffffffff。".format(omissions.stamp()), page)
        self.commit({}, "page")
        self.assertEqual(self.run_with(launcher, "review", "scope", "--verdict", "confirmed", "--channel", "chat",
                                       "--quote", "确认")[0], 0)
        self.assertEqual(self.run_with(launcher, "plan")[0], 0)
        self.commit({}, "plan")
        self.assertIn("ordexa begin T-0001", self.run_with(launcher, "next")[1])

    def test_an_entry_whose_question_left_the_list(self):
        self.use("TODO")
        self.add([{"kind": "omission", "check": "OM-DATA-RETAIN", "na": "nothing is stored"}])
        self.assertFalse([x for x in self.ordexa("verify")[1].splitlines() if "no longer in the omission list" in x])

        def drop(listed):
            listed["items"] = [i for i in listed["items"] if i["id"] != "OM-DATA-RETAIN"]
        launcher = self.tool_copy(drop)
        code, out = self.run_with(launcher, "verify")
        self.assertIn("M-0001 names OM-DATA-RETAIN, which is no longer in the omission list", out)
        self.assertNotIn("E01", out)
        self.run_with(launcher, "plan", "--scope")
        self.assertIn("清单里已没有的项：M-0001 (OM-DATA-RETAIN)", (self.root / "plan/SCOPE.md").read_text("utf-8"))

    def test_an_older_review_without_the_section(self):
        self.use("TODO")
        path = self.root / ".ordexa/ledger/project/review.jsonl"
        rows = [json.loads(x) for x in path.read_text("utf-8").splitlines()]
        rows[-1].pop("omissions", None)
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("- 常见遗漏一节：上次评审时还没有这一节。", (self.root / "plan/SCOPE.md").read_text("utf-8"))
