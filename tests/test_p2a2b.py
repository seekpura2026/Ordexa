"""P2a-2b regressions (PLAN v4.17 §8 P2 "P2a-2b 细则", items 1-12): fixes after the P2a-2 review."""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from state_support import StateCase
from support import REPO, ProjectCase

sys.path.insert(0, str(REPO))
from test_p2a2 import judged  # noqa: E402


def no_twins(pairs):
    keys = [k for k, _v in pairs]
    assert len(keys) == len(set(keys)), keys
    return dict(pairs)


def example(text, after):
    """The JSON object a message gives after ``after`` (duplicate keys fail)."""
    raw = re.search(re.escape(after) + r"\s*(\{.*?\})(?: or |$|\n)", text).group(1)
    return json.loads(raw, object_pairs_hook=no_twins)


class P2a2bTests(ProjectCase):

    follow = StateCase.follow
    state_line = StateCase.state_line

    def o10(self):
        return [x for x in self.ordexa("verify")[1].splitlines() if x.startswith("O10 ")]

    def covered(self):
        self.small_covered()
        self.add([{"id": "Q-0001", "on": ["*"], "blocking": False}])

    def walk(self, out):
        self.assertIn(self.follow(out), ("ok", "wait"))

    # 1, 2

    def test_1_a_new_line_with_two_ways_or_none_gets_a_line_that_works(self):
        self.covered()
        for row in ({"kind": "omission", "check": "OM-ACT-UNDO", "covered_by": ["R-0001"], "open": "Q-0001"},
                    {"kind": "omission", "check": "OM-ACT-UNDO"}):
            out = self.add([row], expect=1)[1]
            self.assertIn("this line keeps exactly one way: covered_by, open or na", out)
            self.assertNotIn("M-0001", out, "no ID of an entry that does not exist")
            self.walk(out)
            line = example(out, "e.g.")
            self.assertEqual(set(line) - {"kind", "check"}, {"covered_by"} if "covered_by" in row else {"open"})
            if "open" in line:
                line["open"] = "Q-0001"
            self.add([line])
            self.add([{"id": "M-0001", "withdrawn": True}])

    def test_2_two_lines_of_one_batch_for_the_same_check(self):
        self.covered()
        rows = [{"kind": "omission", "check": "OM-ACT-UNDO", "covered_by": ["R-0001"]},
                {"kind": "omission", "check": "OM-ACT-UNDO", "open": "Q-0001"}]
        out = self.add(rows, expect=1)[1]
        self.assertIn("two lines of this batch write OM-ACT-UNDO (ordexa.batch.jsonl:1 and ordexa.batch.jsonl:2): "
                      "keep one of them", out)
        self.assertNotIn("M-000", out)
        self.walk(out)
        self.add(rows[1:])

    # 3

    def test_3_changing_the_way_clears_the_old_one(self):
        self.covered()
        self.add([{"kind": "omission", "check": "OM-ACT-UNDO", "covered_by": ["R-0001"]}])
        out = self.add([{"id": "M-0001", "na": "笔记不能撤销"}], expect=1)[1]
        line = example(out, "e.g.")
        self.assertEqual(line, {"id": "M-0001", "covered_by": None, "na": "笔记不能撤销"})
        self.walk(out)
        self.add([line])
        self.add([{"kind": "omission", "check": "OM-ACT-FAIL", "covered_by": ["R-0003"]}])
        block = next(b["id"] for b in self.blocks() if b["line"] == 12)
        self.add([{"id": "R-0003", "withdrawn": True}, {"id": "SC-0002", "withdrawn": True},
                  {"kind": "exclusion", "block": block, "reason": "去掉"},
                  {"kind": "exclusion", "block": next(b["id"] for b in self.blocks() if b["line"] == 14),
                   "reason": "去掉"}])
        lapsed = next(x for x in self.o10() if "disposition lapsed" in x)
        fix = example(lapsed, "update it:")
        self.assertEqual(fix, {"id": "M-0002", "covered_by": None, "open": "Q-…"})
        fix["open"] = "Q-0001"
        self.add([fix])
        self.assertFalse([x for x in self.o10() if "disposition lapsed" in x])

    # 4

    def test_4_covered_by_takes_references_not_externals(self):
        self.covered()
        self.add([{"kind": "reference", "text": "错误码表见附件", "target": "errors.xlsx"},
                  {"kind": "external", "text": "短信网关"}])
        out = self.add([{"kind": "omission", "check": "OM-ACT-FAIL", "covered_by": ["X-0001"]}], expect=1)[1]
        self.assertIn("points to X-0001, which is missing, withdrawn or of the wrong kind (covered_by: requirements "
                      "or references, RF-", out)
        self.assertNotIn("E01", out)
        self.walk(out)
        self.add([{"kind": "omission", "check": "OM-ACT-FAIL", "covered_by": ["RF-0001"]}])
        self.assertTrue([x for x in self.o10() if "M-0001 covered_by RF-0001: it cites no source block" in x])
        self.assertIn("外部引用（RF-）", (self.ordexa("plan", "--scope", expect=0),
                                       (self.root / "plan/SCOPE.md").read_text("utf-8"))[1])
        self.assertIn("never at an\n  external (`X-`)", self.ordexa("help", "omissions")[1])

    # 5

    def test_5_a_wildcard_na_is_reviewed_when_the_sources_mention_one_of_its_questions(self):
        self.covered()
        self.add([{"kind": "omission", "check": "OM-DATA-*", "na": "不存数据"}])
        self.assertFalse([x for x in self.o10() if "review it" in x])
        self.write("docs/PRD.md", (self.root / "docs/PRD.md").read_text("utf-8") + "\n## 4. 数据\n- 用户可以删除笔记。\n")
        self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        self.assertTrue([x for x in self.o10() if "M-0001 is na, but the sources now mention OM-DATA-DELETE" in x])

    # 6, 7

    def test_6_not_counted_phrases_keep_the_word_boundary(self):
        self.assertTrue(judged("# T\n\n## A\nA log indicating the change is kept.\n")[0]["OM-ACT-AUDIT"])
        self.assertTrue(judged("# T\n\n## A\nAn email addressed to the user is sent.\n")[0]["OM-ACT-NOTIFY"])
        self.assertFalse(judged("# T\n\n## A\nUsers log in with an email address.\n")[0]["OM-ACT-NOTIFY"])

    def test_7_a_heading_exclusion_marks_its_own_source_only(self):
        self.start("# T\n\n## 1. 需求\n- MUST R1：用户可以建笔记。\n\n## 2. 附注\n普通的话。\n")
        self.write("docs/api.md", "# API\n\n## 2. 附注\n接口出错时返回错误码。\n")
        self.ordexa("intake", "add", "docs/api.md", "--kind", "spec", expect=0)
        prd = {b["line"]: b["id"] for b in self.blocks()}
        api = json.loads((self.root / ".ordexa/sources/api.json").read_text("utf-8"))
        head = next(h["heading"] for h in api["headings"] if h["title"] == "2. 附注")
        self.add([{"kind": "requirement", "source_ids": ["R1"], "blocks": [prd[4]], "priority": "MUST",
                   "statement": "用户可以建笔记。"},
                  {"kind": "scenario", "requirement": "R-0001", "title": "建", "layer": "unit"},
                  {"kind": "exclusion", "heading": self.heading("2. 附注"), "reason": "附注"},
                  {"kind": "exclusion", "block": api["blocks"][0]["id"], "reason": "接口"}])
        self.assertTrue(head)
        self.ordexa("plan", "--scope", expect=0)
        page = (self.root / "plan/SCOPE.md").read_text("utf-8")
        self.assertIn("“出错” api:4（排除项里）", page)
        self.assertNotIn("api:3（排除项里）", page)

    # 8, 9

    def test_8_a_corrected_decision_is_no_source(self):
        self.covered()
        self.add([{"kind": "requirement", "statement": "笔记保留一年。", "priority": "SHOULD", "deferred": "later"},
                  {"kind": "decision", "on": ["R-0004"], "channel": "chat", "quote": "保留一年", "text": "保留一年"},
                  {"kind": "omission", "check": "OM-DATA-RETAIN", "covered_by": ["R-0004"]}])
        self.assertFalse([x for x in self.o10() if "cites no source" in x])
        self.add([{"kind": "decision", "corrects": "D-0001", "channel": "chat", "quote": "说错了", "text": "作废"}])
        self.assertTrue([x for x in self.o10() if "M-0001 covered_by R-0004: it cites no source block" in x])

    def test_9_a_question_that_does_not_apply_is_never_untreated(self):
        self.covered()
        self.add([{"kind": "omission", "check": "OM-PAGE-STATES", "covered_by": ["R-0003"]}])
        self.add([{"id": "R-0003", "withdrawn": True}, {"id": "SC-0002", "withdrawn": True}] + [
            {"kind": "exclusion", "block": b["id"], "reason": "去掉"} for b in self.blocks() if b["line"] in (12, 14)])
        self.assertFalse([x for x in self.o10() if "OM-PAGE-STATES" in x])
        count = len([x for x in self.o10() if "possibly missing" in x or "lapsed" in x])
        self.assertIn("{} common omission(s)".format(count), self.ordexa("next")[1])

    # 10

    def test_10_during_building_an_untreated_question_waits_for_the_next_scope_change(self):
        self.covered()
        self.assertFalse([x for x in self.o10() if "next scope change" in x])
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "page")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.add([{"kind": "task", "outcome": "notes", "scenarios": ["SC-0001", "SC-0002"], "write_scope": ["src/"]}])
        self.ordexa("plan", expect=0)
        lines = self.o10()
        self.assertTrue(lines)
        self.assertTrue(all("handle it with the next scope change: a disposition added now changes the confirmed "
                            "page, and building stops until the owner confirms it again" in x for x in lines), lines)
        self.walk(lines[0])

    # 11

    def test_11_the_match_tag_follows_the_matching_code(self):
        folder = Path(tempfile.mkdtemp(prefix="ordexa-tag-"))
        self.addCleanup(shutil.rmtree, str(folder), True)
        for name in ("ordexa", "tools"):
            shutil.copytree(str(REPO / name), str(folder / name))
        shutil.copy(str(REPO / "omissions.json"), str(folder / "omissions.json"))
        tool = [sys.executable, "-I", str(folder / "tools" / "build_omissions.py"), "--check"]
        self.assertEqual(subprocess.run(tool, capture_output=True).returncode, 0)
        code = folder / "ordexa" / "omissions.py"
        code.write_text(code.read_text("utf-8").replace("re.I) is not None", "re.I) is not None  # changed"), "utf-8")
        done = subprocess.run(tool, capture_output=True, text=True)
        self.assertEqual(done.returncode, 1)
        self.assertIn("omissions.json is stale", done.stdout)
        spec = importlib.util.spec_from_file_location("build_omissions", str(REPO / "tools" / "build_omissions.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(json.loads((REPO / "omissions.json").read_text("utf-8"))["match"], mod.match_tag())

    # 12

    def test_12_mention_words_from_the_public_evidence(self):
        cases = {"OM-ACT-WHO": (["备注不得超过 200 字。", "The title must not be empty.", "支付成功后才能发货。"],
                                ["只有管理员可以删除用户。", "Only admins can delete users."]),
                 "OM-ACT-CONC": (["连续 5 次密码错误后锁定账号 15 分钟。", "The app supports a screen lock with a PIN."],
                                 ["Two clerks edit the same order simultaneously.",
                                  "Two clerks edit the same order at the same time."]),
                 "OM-DATA-RETAIN": (["提升新用户 7 日留存率到 40%。", "Improve user retention by 10%."],
                                    ["聊天记录保存 30 天，过期自动清理。", "Exported files are kept for 30 days.",
                                     "Orders are retained for seven years."]),
                 "OM-ACT-NOTIFY": (["Users sign in with email and password."],
                                   ["The requester is notified when the booking is approved."]),
                 "OM-ACT-AUDIT": (["Users are logged in for a day."], ["Every price change is logged."]),
                 "OM-ACT-LIMIT": (["The stock list is kept up to date."], ["Uploads are limited to 10 MB."]),
                 "OM-ACT-UNDO": ([], ["Cancelling a booking frees the room."]),
                 "OM-DATA-DELETE": (["联系人一栏可以清除字段值。", "表单里可以添加或删除行。"],
                                    ["An admin deletes a room.", "用户可以删除自己的记录。"]),
                 "OM-PAGE-WIDTH": (["填写联系人手机。", "按权限展示手机。", "On the sign-up screen users enter a mobile number.",
                                    "验证码通过手机短信发送。"], ["手机上也能用。", "界面支持桌面和手机浏览器。"]),
                 "OM-PAGE-STATES": ([], ["列表为空时显示“暂无记录”。", "Show a hint when the list is empty."])}
        for item, (no, yes) in cases.items():
            for text in no:
                self.assertFalse(judged("# T\n\n## 页面\n- " + text + "\n")[0][item], (item, text))
            for text in yes:
                self.assertTrue(judged("# T\n\n## 页面\n- " + text + "\n")[0][item], (item, text))
        self.assertFalse(judged("# T\n\n## 页面\n- 上传的图片保留 90 天。\n")[0]["OM-DATA-RETAIN"],
                         "a known miss: bare 保留 would light up the meeting-room R2 (see the report)")
