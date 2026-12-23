"""P3-live v1 (docs/design/P3-live.md): env=live scenarios run once per stage and DELIVERY names their last pass."""
import json
import sys
import time
import unittest
from types import SimpleNamespace

from support import REPO, ProjectCase

sys.path.insert(0, str(REPO))

from ordexa import build, deliver, plan, runner  # noqa: E402
from ordexa.ledger import Ledger  # noqa: E402
from ordexa.verifier import builder, job  # noqa: E402
from ordexa.words import words  # noqa: E402


def entry(kind, ident, **fields):
    return dict({"id": ident, "_entity": kind}, **fields)


def sample_ledger():
    """One high-risk requirement, live/fake/sandbox scenarios with default, explicit and low repeats."""
    entries = [
        entry("requirement", "R-0001", priority="MUST", risk="high"),
        entry("requirement", "R-0002", priority="MUST", risk="normal"),
        entry("scenario", "SC-0001", token="SC_0001", requirement="R-0001", title="live high", layer="unit",
              env="live", repeat=3, defaulted=["repeat"]),
        entry("scenario", "SC-0002", token="SC_0002", requirement="R-0002", title="live five", layer="unit",
              env="live", repeat=5, defaulted=[]),
        entry("scenario", "SC-0003", token="SC_0003", requirement="R-0001", title="fake high", layer="unit",
              env="fake", repeat=3, defaulted=["env", "repeat"]),
        entry("scenario", "SC-0004", token="SC_0004", requirement="R-0002", title="sandbox five", layer="unit",
              env="sandbox", repeat=5, defaulted=[]),
        entry("scenario", "SC-0005", token="SC_0005", requirement="R-0002", title="fake one", layer="unit",
              env="fake", repeat=1, defaulted=["env"]),
        entry("task", "T-0001", scenarios=["SC-0001", "SC-0002", "SC-0003", "SC-0004", "SC-0005"]),
    ]
    return Ledger(entries, [])


class ExpectedTests(unittest.TestCase):

    def expected(self, failed=()):
        ledger = sample_ledger()
        hist = SimpleNamespace(failed_tokens=lambda: set(failed))
        return build.expected(SimpleNamespace(ledger=ledger), ledger.get("task", "T-0001"), hist)

    def test_live_is_one_and_non_live_is_unchanged(self):
        self.assertEqual(self.expected(), {"SC_0001": 1, "SC_0003": 3, "SC_0004": 5, "SC_0005": 1, "SC_0002": 1})
        # live stays 1 after a failure; non-live keeps D-05: max(3, 3 x effective repeat)
        self.assertEqual(self.expected({"SC_0001", "SC_0002", "SC_0003", "SC_0004", "SC_0005"}),
                         {"SC_0001": 1, "SC_0002": 1, "SC_0003": 9, "SC_0004": 15, "SC_0005": 3})


class L2HelperTests(unittest.TestCase):

    def test_job_and_builder_live_agree_with_ledger_runs(self):
        ledger = sample_ledger()
        expected = {"T-0001": {"SC_0001": 1, "SC_0002": 1, "SC_0003": 3, "SC_0004": 5, "SC_0005": 3}}
        self.assertEqual(job.live(ledger), expected)
        self.assertEqual(builder._live(ledger), expected)


class RunnerSingleTests(unittest.TestCase):

    class Run:
        def __init__(self):
            self.calls = []

        def pytest(self, root, nodeids):
            self.calls.append(tuple(nodeids))
            report = {"results": {n: {"outcome": "failed", "ran": True, "xfail": False} for n in nodeids}}
            return report, ["pytest"] + list(nodeids)

    def test_live_token_gets_no_extra_alone_reruns_but_others_do(self):
        run = self.Run()
        by_token = {"SC_0001": {"nodeids": ["t_live"], "error": None},
                    "SC_0002": {"nodeids": ["t_fake"], "error": None}}
        rounds, _argvs, _meta = runner.execute(run, ".", by_token, {"SC_0001": 1, "SC_0002": 1},
                                               ordered=True, single={"SC_0001"})
        self.assertEqual(run.calls, [("t_live", "t_fake"), ("t_fake",), ("t_fake",)])
        self.assertEqual((len(rounds["SC_0001"]), len(rounds["SC_0002"])), (1, 3))


class PlanRowTests(unittest.TestCase):

    def test_live_row_shows_one_and_non_live_row_is_unchanged(self):
        ledger, zh, en = sample_ledger(), words({"lang": "zh"}), words({"lang": "en"})
        self.assertIn("| live | 1（live 只跑一次） |", plan.scenario_row(ledger, "SC-0001", zh))
        self.assertIn("| live | 1 (live runs once) |", plan.scenario_row(ledger, "SC-0002", en))
        self.assertIn("| fake（默认） | 3（来自风险） |", plan.scenario_row(ledger, "SC-0003", zh))


class DeliveryRecordTests(unittest.TestCase):

    def test_close_and_milestone_records_only_and_latest_by_time_then_seq(self):
        ctx = SimpleNamespace(milestones={
            "M1": [
                {"phase": "milestone", "task": "M1", "time": 100, "seq": 1, "commit": "a" * 40, "_on": True,
                 "results": {"SC_0001": {"outcome": "passed", "passed": 1, "runs": 1}}},
                {"phase": "milestone", "task": "M1", "time": 300, "seq": 2, "commit": "d" * 40, "_on": False,
                 "results": {"SC_0001": {"outcome": "passed", "passed": 1, "runs": 1}}},
            ],
            "M2": [{"phase": "milestone", "task": "M2", "time": 150, "seq": 1, "commit": "e" * 40, "_on": True,
                    "results": {"SC_0001": {"outcome": "passed", "passed": 2, "runs": 2}}}],
        })
        hists = {
            "T-0001": SimpleNamespace(on=[
                {"phase": "red", "task": "T-0001", "time": 50, "seq": 1, "commit": "b" * 40,
                 "results": {"SC_0001": {"outcome": "passed", "passed": 1, "runs": 1},
                             "SC_0009": {"outcome": "passed", "passed": 1, "runs": 1}}},
                {"phase": "l1", "task": "T-0001", "time": 60, "seq": 2, "commit": "c" * 40,
                 "results": {"SC_0001": {"outcome": "passed", "passed": 1, "runs": 1},
                             "SC_0009": {"outcome": "passed", "passed": 1, "runs": 1}}},
                {"phase": "close", "task": "T-0001", "time": 100, "seq": 3, "ok": False, "commit": "1" * 40,
                 "results": {"SC_0001": {"outcome": "passed", "passed": 1, "runs": 1}}},
                {"phase": "close", "task": "T-0001", "time": 120, "seq": 4, "ok": True, "commit": "2" * 40,
                 "results": {"SC_0001": {"outcome": "passed", "passed": 1, "runs": 2}}},
                {"phase": "close", "task": "T-0001", "time": 110, "seq": 5, "ok": False, "commit": "3" * 40,
                 "results": {"SC_0001": {"outcome": "passed", "passed": 1, "runs": 1}}},
            ]),
            "T-0002": SimpleNamespace(on=[]),
        }
        records = deliver._passed_records(ctx, hists)
        self.assertEqual([r["phase"] for r in records], ["close", "close", "close", "milestone", "milestone"])
        self.assertEqual(sorted(r["commit"][:1] for r in records), ["1", "2", "3", "a", "e"])
        # latest by time is M2 (150); SC_0009 passed only in red/l1, never close/milestone
        self.assertEqual(deliver._last_passed(records, "SC_0001")["commit"], "e" * 40)
        self.assertIsNone(deliver._last_passed(records, "SC_0009"))
        self.assertIsNone(deliver._last_passed(records, "SC_0008"))
        # a failed record whose token passed still counts; passed == runs is required
        self.assertEqual(deliver._last_passed(records[:1], "SC_0001")["commit"], "1" * 40)
        self.assertIsNone(deliver._last_passed(records[1:2], "SC_0001"))  # only the 1 of 2 close
        # same time: higher seq wins
        same = [{"phase": "close", "task": "T-0001", "time": 200, "seq": 5, "commit": "f" * 40,
                 "results": {"SC_0001": {"outcome": "passed", "passed": 1, "runs": 1}}},
                {"phase": "milestone", "task": "M1", "time": 200, "seq": 1, "commit": "9" * 40,
                 "results": {"SC_0001": {"outcome": "passed", "passed": 1, "runs": 1}}}]
        self.assertEqual(deliver._last_passed(same, "SC_0001")["commit"], "f" * 40)


PRD = "# Calculator\n\n## 1. Requirements\n- MUST C1: add(a, b) returns a + b.\n"

SCRIPT = '''import os, sys
import xml.etree.ElementTree as ET

report = sys.argv[1]
sys.path.insert(0, os.path.join(os.getcwd(), "src"))
suite = ET.Element("testsuite", name="calc")
node = ET.SubElement(suite, "testcase", classname="calc", name="adds [SC-0001]")
try:
    from calc.add import add
    ok = add(2, 3) == 5
    message = "" if ok else "add(2, 3) returned %r" % (add(2, 3),)
except Exception as exc:
    ok, message = False, "%s: %s" % (type(exc).__name__, exc)
if not ok:
    child = ET.SubElement(node, "failure", message=message, type="AssertionError")
    child.text = message
ET.ElementTree(suite).write(report, encoding="utf-8", xml_declaration=True)
'''


class LiveCliTests(ProjectCase):

    def make_planned(self, lang="zh"):
        self.write(".ordexa/local/junit.json", json.dumps({
            "command": [sys.executable, "tests/junit_runner.py", "{report}"], "timeout": 30}))
        self.ordexa("init", "--lang", lang, "--runner", "junit", "--junit-config", ".ordexa/local/junit.json",
                    expect=0)
        self.write("PRD.md", PRD)
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        self.commit({}, "source")
        lines = {b["line"]: b["id"] for b in self.blocks()}
        self.add([
            {"kind": "requirement", "as": "c1", "source_ids": ["C1"], "blocks": [lines[4]], "priority": "MUST",
             "statement": "add(a, b) returns a + b.", "risk": "high"},
            {"kind": "scenario", "requirement": "@c1", "title": "add live", "layer": "unit", "env": "live",
             "given": "a=2, b=3", "when": "call add", "then": "returns 5"},
        ])
        self.ordexa("plan", "--scope", expect=0)
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "OK", expect=0)
        self.add([{"kind": "task", "as": "t1", "outcome": "add", "scenarios": ["SC-0001"],
                   "write_scope": ["src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({"tests/junit_runner.py": SCRIPT}, "project")

    def set_lang(self, lang):
        path = self.root / ".ordexa" / "config.json"
        config = json.loads(path.read_text("utf-8"))
        config["lang"] = lang
        path.write_text(json.dumps(config), encoding="utf-8")

    def doc(self, rel):
        return (self.root / rel).read_text("utf-8")

    def record(self, name, phase, milestone=False):
        prefix = "refs/ordexa/milestones/" if milestone else "refs/ordexa/runs/"
        for line in self.git("for-each-ref", prefix + name + "/").splitlines():
            record = json.loads(self.git("cat-file", "blob", line.split()[0]))
            if record["phase"] == phase:
                return record
        return None

    def test_live_runs_once_each_stage_and_delivery_names_last_pass(self):
        self.make_planned()
        scenario = self.ledger("scenario")[0]
        self.assertEqual((scenario["env"], scenario["repeat"]), ("live", 3))
        self.assertIn("| 1（live 只跑一次） |", self.doc("plan/tasks/T-0001.md"))
        self.ordexa("handoff", expect=0)
        self.assertIn("- 活环境场景最近一次通过：SC-0001 add live — 无（未在收尾或里程碑重跑中通过）",
                      self.doc("plan/DELIVERY.md"))
        self.set_lang("en")
        self.ordexa("handoff", expect=0)
        self.assertIn("- Live scenario last passed: SC-0001 add live — none (not passed in a task close or "
                      "milestone rerun)", self.doc("plan/DELIVERY.md"))
        self.set_lang("zh")
        self.ordexa("handoff", expect=0)
        self.commit({}, "handoff")
        self.ordexa("begin", "T-0001", expect=0)
        code, out = self.ordexa("run", "red", expect=0)
        self.assertIn("SC_0001 failed 0/1 passed ASSERTION", out)
        self.assertEqual(self.record("T-0001", "red")["results"]["SC_0001"]["runs"], 1)
        self.commit({"src/calc/add.py": "def add(a, b):\n    return a + b\n"}, "green")
        code, out = self.ordexa("run", "green", expect=0)
        self.assertIn("SC_0001 passed 1/1 passed", out)
        green = self.record("T-0001", "green")
        self.assertEqual((green["results"]["SC_0001"]["runs"], green["results"]["SC_0001"]["passed"]), (1, 1))
        self.ordexa("submit", "T-0001", expect=0)
        self.assertEqual(self.record("T-0001", "l1")["results"]["SC_0001"]["runs"], 1)
        self.ordexa("next", expect=0)
        self.ordexa("review", "task", "T-0001", "--verdict", "approve", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD", "--dispose",
                    "missing-test-function:SC_0001=no static own assertion under junit", "--quote", "ok", expect=0)
        self.commit({}, "review")
        self.ordexa("close", "T-0001", expect=0)
        close = self.record("T-0001", "close")
        self.assertEqual((close["results"]["SC_0001"]["outcome"], close["results"]["SC_0001"]["runs"],
                          close["results"]["SC_0001"]["passed"]), ("passed", 1, 1))
        self.ordexa("handoff", expect=0)
        close_line = "- 活环境场景最近一次通过：SC-0001 add live — `{}`（T-0001 收尾）".format(close["commit"][:12])
        self.assertIn(close_line, self.doc("plan/DELIVERY.md"))
        self.commit({}, "handoff after close")
        time.sleep(1.1)
        self.ordexa("close", "M1", expect=0)
        milestone = self.record("M1", "milestone", milestone=True)
        self.assertEqual((milestone["results"]["SC_0001"]["outcome"], milestone["results"]["SC_0001"]["runs"],
                          milestone["results"]["SC_0001"]["passed"]), ("passed", 1, 1))
        self.ordexa("handoff", expect=0)
        milestone_line = "- 活环境场景最近一次通过：SC-0001 add live — `{}`（M1 重跑）".format(
            milestone["commit"][:12])
        self.assertIn(milestone_line, self.doc("plan/DELIVERY.md"))
        self.set_lang("en")
        self.ordexa("handoff", expect=0)
        self.assertIn("- Live scenario last passed: SC-0001 add live — `{}` (M1 rerun)".format(
            milestone["commit"][:12]), self.doc("plan/DELIVERY.md"))


class NoLiveDeliveryTests(ProjectCase):

    def test_delivery_without_live_scenarios_has_no_live_lines(self):
        self.meeting_planned()
        self.ordexa("handoff", expect=0)
        text = (self.root / "plan" / "DELIVERY.md").read_text("utf-8")
        self.assertNotIn("活环境场景最近一次通过", text)
        self.assertIn("## 1 已验证项及其等级", text)
        self.assertIn("## 2 只在 fake / sandbox 下验证的项", text)
        card = (self.root / "plan" / "tasks" / "T-0001.md").read_text("utf-8")
        self.assertNotIn("live 只跑一次", card)


if __name__ == "__main__":
    unittest.main()
