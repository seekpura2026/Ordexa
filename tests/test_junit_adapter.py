"""P3-3 stage B: generic JUnit adapter wiring (docs/design/P3-adapters.md §4-5). No network, no pytest needed."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from support import REPO, ProjectCase

sys.path.insert(0, str(REPO))

from ordexa import evidence, junit, runner  # noqa: E402
from ordexa.errors import OrdexaError  # noqa: E402
from ordexa.project import canonical  # noqa: E402
from ordexa.verifier import job as jobs, protocol  # noqa: E402
from ordexa.verifier import sign as l2sign  # noqa: E402

SECRET = "AKIA" + "ABCDEFGHIJKLMNOP"


def xml_suite(*cases, suite_name="suite"):
    return '<testsuite name="{}">{}</testsuite>'.format(suite_name, "".join(cases))


def xml_case(name, status="passed", cls="suite", message=None, text=None, kind=None):
    body = ""
    if status != "passed":
        tag = {"failed": "failure", "error": "error", "skipped": "skipped"}[status]
        attrs = ""
        if message is not None:
            attrs += ' message="{}"'.format(message.replace("&", "&amp;").replace('"', "&quot;"))
        if kind is not None:
            attrs += ' type="{}"'.format(kind)
        body = "<{tag}{attrs}>{content}</{tag}>".format(tag=tag, attrs=attrs, content=text or "")
    return '<testcase classname="{}" name="{}">{}</testcase>'.format(cls, name, body)


class BaseCase(unittest.TestCase):

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ordexa-junit-test-"))
        self.addCleanup(shutil.rmtree, str(self.root), True)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def cfg(self, command, **junit):
        junit["command"] = command
        junit.setdefault("timeout", 20)
        return {"runner": "junit", "junit": junit}

    def script(self, name, body):
        return str(self.write(name, body))

    def report_script(self, filename, xml, exits=0, stderr="", stdout=""):
        """A Python script that writes ``xml`` to argv[1] (or ORDEXA_REPORT) and exits."""
        code = ("import os, sys\n"
                "out = sys.argv[1] if len(sys.argv) > 1 else os.environ['ORDEXA_REPORT']\n"
                "open(out, 'w', encoding='utf-8').write({!r})\n".format(xml))
        if stdout:
            code += "print({!r})\n".format(stdout)
        if stderr:
            code += "print({!r}, file=sys.stderr)\n".format(stderr)
        code += "raise SystemExit({})\n".format(exits)
        return self.script(filename, code)


class ConfigTests(BaseCase):

    def test_adapter_and_defaults_and_validation(self):
        self.assertEqual(runner.adapter({}), "pytest")
        self.assertEqual(runner.adapter({"runner": "junit"}), "junit")
        with self.assertRaises(OrdexaError) as caught:
            runner.adapter({"runner": "other"})
        self.assertEqual(caught.exception.findings[0].code, "I02")
        with self.assertRaises(OrdexaError) as caught:
            runner.junit_config({"runner": "junit"})
        self.assertEqual(caught.exception.findings[0].code, "I02")
        cfg = runner.junit_config({"runner": "junit", "junit": {"command": ["tool", "{report}"]}})
        self.assertEqual(cfg["command"], ["tool", "{report}"])
        self.assertEqual(cfg["pattern"], junit.DEFAULT_TOKEN_RE)
        self.assertIsNone(cfg["token_re"])
        self.assertEqual(cfg["timeout"], 1800)
        self.assertIsNone(cfg["report_env"])
        self.assertIsNone(cfg["canary"])
        bad_values = [
            {"command": "tool"}, {"command": []}, {"command": ["tool", ""]}, {"command": ["tool\x00"]},
            {"command": ["tool"], "bogus": 1}, {"command": ["tool"], "report_env": "1BAD"},
            {"command": ["tool"], "report_env": "PATH"}, {"command": ["tool"], "report_env": "ORDEXA_REPORT"},
            {"command": ["tool"], "token_pattern": "[bad"}, {"command": ["tool"], "timeout": 0},
            {"command": ["tool"], "timeout": True}, {"command": ["tool"], "timeout": "5"},
            {"command": ["tool"], "canary": {"command": []}},
            {"command": ["tool"], "canary": {"command": ["x"], "extra": 1}},
        ]
        for value in bad_values:
            with self.assertRaises(OrdexaError, msg=repr(value)) as caught:
                runner.junit_config({"runner": "junit", "junit": value})
            self.assertEqual(caught.exception.findings[0].code, "I02", value)
        custom = runner.junit_config({"runner": "junit", "junit": {
            "command": ["tool"], "report_env": "MY_REPORT", "token_pattern": r"@req:(SC-\d+)", "timeout": 2.5,
            "canary": {"command": ["tool", "--canary", "{report}"]}}})
        self.assertEqual(custom["report_env"], "MY_REPORT")
        self.assertEqual(custom["pattern"], r"@req:(SC-\d+)")
        self.assertEqual(custom["timeout"], 2.5)
        self.assertEqual(custom["canary"]["command"], ["tool", "--canary", "{report}"])

    def test_runner_aware_key_of_preserves_old_keys(self):
        rows = [b"100644 blob " + b"1" * 40 + b"\tsrc/a.py",
                b"100644 blob " + b"2" * 40 + b"\t.ordexa/config.json"]
        raw = b"\0".join(rows) + b"\0"
        old = protocol.key_of(raw)
        self.assertEqual(protocol.key_of(raw, None), old)
        self.assertEqual(protocol.key_of(raw, {}), old)
        self.assertEqual(protocol.key_of(raw, {"runner": "pytest", "junit": {"command": ["x"]}}), old)
        self.assertEqual(protocol.key_of(raw, {"runner": "junit", "junit": {"command": []}}), old)
        self.assertEqual(protocol.key_of(raw, {"runner": "junit"}), old)
        junit = {"runner": "junit", "junit": {"command": ["tool", "{report}"], "timeout": 10}}
        key = protocol.key_of(raw, junit)
        self.assertNotEqual(key, old)
        self.assertEqual(protocol.key_of(raw, json.dumps(dict(junit, python="x", verifier={"k": "v"}))), key)
        self.assertNotEqual(key, protocol.key_of(raw, {"runner": "junit", "junit": {
            "command": ["tool", "{report}"], "timeout": 11}}))
        self.assertNotEqual(key, protocol.key_of(raw, {"runner": "junit", "junit": {
            "command": ["tool", "{report}"], "canary": {"command": ["c"]}}}))
        changed_rows = rows + [b"100644 blob " + b"3" * 40 + b"\tsrc/b.py"]
        self.assertNotEqual(key, protocol.key_of(b"\0".join(changed_rows) + b"\0", junit))

    def test_executable_resolution_and_left_out_config(self):
        exe = self.write("scripts/tool.sh", "#!/bin/sh\necho hi\n")
        os.chmod(str(exe), 0o755)
        self.assertEqual(runner.resolve_executable(self.root, "scripts/tool.sh"), os.path.realpath(str(exe)))
        self.assertIsNone(runner.resolve_executable(self.root, "../outside-tool"))
        self.assertIsNone(runner.resolve_executable(self.root, "scripts/missing.sh"))
        self.assertEqual(runner.resolve_executable(self.root, sys.executable), sys.executable)
        self.assertEqual(runner.resolve_executable(self.root, "no-such-exe-ordexa-xyz"), None)
        self.assertIsNotNone(runner.resolve_executable(self.root, "python3"))
        self.assertTrue(protocol.left_out(".ordexa/config.json"))
        self.assertTrue(protocol.left_out(".ordexa/ledger/project/task.jsonl"))
        self.assertTrue(protocol.left_out("HANDOFF.md"))
        self.assertFalse(protocol.left_out("src/a.py"))


class RunnerInvokeTests(BaseCase):

    def test_invoke_fresh_report_env_cwd_and_cleanup(self):
        run_root = self.root / "checkout"
        run_root.mkdir()
        info_path = str(self.root / "info.jsonl")
        script = self.script("writer.py", '''
import json, os, sys
info = {"cwd": os.getcwd(), "argv": sys.argv, "report": os.environ.get("ORDEXA_REPORT"),
        "mine": os.environ.get("MY_JUNIT_REPORT"),
        "dropped": {k: os.environ.get(k) for k in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH",
                                                    "NODE_OPTIONS", "NODE_PATH")},
        "bytecode": os.environ.get("PYTHONDONTWRITEBYTECODE")}
with open(%r, "a", encoding="utf-8") as handle:
    handle.write(json.dumps(info) + "\\n")
open(sys.argv[1], "w", encoding="utf-8").write(
    '<testsuite><testcase classname="c" name="ok [SC-0001]"/></testsuite>')
''' % info_path)
        env = {"PYTEST_ADDOPTS": "x", "PYTEST_PLUGINS": "x", "PYTHONPATH": "/x", "NODE_OPTIONS": "--x",
               "NODE_PATH": "/x", "MY_JUNIT_REPORT": "/old", "ORDEXA_REPORT": "/old-report"}
        with mock.patch.dict(os.environ, env, clear=False):
            run = runner.JunitRunner(self.root, self.cfg([sys.executable, script, "{report}"],
                                                         report_env="MY_JUNIT_REPORT"))
            self.assertIn("MY_JUNIT_REPORT", run.dropped)
            self.assertIn("ORDEXA_REPORT", run.dropped)
            first = run.invoke(str(run_root))
            second = run.invoke(str(run_root))
        self.assertEqual(first[0]["by_token"]["SC_0001"]["status"], "passed")
        rows = [json.loads(line) for line in Path(info_path).read_text("utf-8").splitlines()]
        self.assertEqual(len(rows), 2)
        paths = [row["argv"][1] for row in rows]
        self.assertEqual(len(set(paths)), 2)
        for row, report_path, result in zip(rows, paths, (first, second)):
            self.assertEqual(os.path.realpath(row["cwd"]), os.path.realpath(str(run_root)))
            self.assertEqual(row["report"], report_path)
            self.assertEqual(row["mine"], report_path)
            self.assertTrue(report_path.endswith("report.xml"))
            self.assertFalse(os.path.exists(os.path.dirname(report_path)))
            self.assertEqual(row["dropped"], {k: None for k in row["dropped"]})
            self.assertEqual(row["bytecode"], "1")
            self.assertEqual(row["argv"][1], report_path)
            self.assertEqual(result[3], 0)

    def test_missing_symlink_empty_doctype_oversize_and_old_report(self):
        run_root = self.root / "checkout"
        run_root.mkdir()
        old = self.write("old.xml", xml_suite(xml_case("old [SC-0001]")))
        (run_root / "report.xml").write_text(xml_suite(xml_case("old [SC-0001]")), "utf-8")
        writer = self.script("silent.py", "import sys\nprint('bad news', file=sys.stderr)\nraise SystemExit(7)\n")
        run = runner.JunitRunner(self.root, self.cfg([sys.executable, writer, "{report}"]))
        with self.assertRaises(OrdexaError) as caught:
            run.invoke(str(run_root))
        error = caught.exception
        self.assertEqual(error.findings[0].code, "D02")
        self.assertIn("wrote no report", error.findings[0].message)
        self.assertIn("(exit 7)", error.findings[0].message)
        self.assertIn("bad news", error.findings[0].message)
        secret = self.script("secret.py", "import sys\nprint({!r}, file=sys.stderr)\nraise SystemExit(2)\n".format(
            SECRET))
        with self.assertRaises(OrdexaError) as caught:
            runner.JunitRunner(self.root, self.cfg([sys.executable, secret, "{report}"])).invoke(str(run_root))
        self.assertNotIn(SECRET, caught.exception.findings[0].message)
        self.assertIn("<redacted>", caught.exception.findings[0].message)
        for label, script_text, word in [
            ("empty", "import sys\nopen(sys.argv[1], 'w').write('')\n", "invalid JUnit XML"),
            ("doctype", "import sys\nopen(sys.argv[1], 'w').write('<!DOCTYPE x>' + '{}')\n".format(
                xml_suite(xml_case("a [SC-0001]"))), "DOCTYPE"),
            ("parse", "import sys\nopen(sys.argv[1], 'w').write('<testsuite><testcase/></testsuite>')\n",
             "name attribute"),
        ]:
            script = self.script(label + ".py", script_text)
            with self.assertRaises(OrdexaError, msg=label) as caught:
                runner.JunitRunner(self.root, self.cfg([sys.executable, script, "{report}"])).invoke(
                    str(run_root))
            self.assertEqual(caught.exception.findings[0].code, "D02")
            self.assertIn(word, caught.exception.findings[0].message)
            self.assertIn("(exit 0)", caught.exception.findings[0].message)
        symlink = self.script("link.py", "import os, sys\nos.symlink(sys.argv[2], sys.argv[1])\n")
        with self.assertRaises(OrdexaError) as caught:
            runner.JunitRunner(self.root, self.cfg(
                [sys.executable, symlink, "{report}", str(old)])).invoke(str(run_root))
        self.assertIn("symlink", caught.exception.findings[0].message)
        directory = self.script("mkdir.py", "import os, sys\nos.mkdir(sys.argv[1])\n")
        with self.assertRaises(OrdexaError) as caught:
            runner.JunitRunner(self.root, self.cfg(
                [sys.executable, directory, "{report}"])).invoke(str(run_root))
        self.assertIn("not a regular file", caught.exception.findings[0].message)
        big_xml = xml_suite(xml_case("a [SC-0001]", "failed", text="x" * 100))
        big = self.report_script("big.py", big_xml)
        with mock.patch.object(runner, "MAX_BYTES", 50):
            with self.assertRaises(OrdexaError) as caught:
                runner.JunitRunner(self.root, self.cfg([sys.executable, big, "{report}"])).invoke(str(run_root))
        self.assertIn("byte limit", caught.exception.findings[0].message)

    def test_timeout_is_d02_not_a_failed_result(self):
        script = self.script("slow.py", "import time\ntime.sleep(5)\n")
        run = runner.JunitRunner(self.root, self.cfg([sys.executable, script, "{report}"], timeout=0.3))
        start = time.time()
        with self.assertRaises(OrdexaError) as caught:
            run.invoke(str(self.root))
        self.assertLess(time.time() - start, 4)
        self.assertEqual(caught.exception.findings[0].code, "D02")
        self.assertIn("timed out", caught.exception.findings[0].message)

    def test_canary_parser_only_missing_executable_and_commands(self):
        no_exe = runner.JunitRunner(self.root, self.cfg(["no-such-exe-ordexa-xyz", "{report}"]))
        result = no_exe.canary()
        self.assertFalse(result["ok"])
        self.assertIn("not found", result["detail"])
        self.assertEqual(result["env"]["runner"], "junit")
        ok_script = self.report_script("ok.py", xml_suite(xml_case("a [SC-0001]")))
        parser_only = runner.JunitRunner(self.root, self.cfg([sys.executable, ok_script, "{report}"]))
        result = parser_only.canary()
        self.assertTrue(result["ok"], result)
        self.assertIn("parser-only canary", result["detail"])
        self.assertEqual(result["env"], parser_only.fingerprint())
        failing = self.report_script("canary_fail.py", xml_suite(xml_case("c", "failed", message="boom")))
        command = runner.JunitRunner(self.root, self.cfg(
            [sys.executable, ok_script, "{report}"],
            canary={"command": [sys.executable, failing, "{report}"]}))
        result = command.canary()
        self.assertTrue(result["ok"], result)
        self.assertIn("reported failure", result["detail"])
        passing = self.report_script("canary_pass.py", xml_suite(xml_case("c", "passed")))
        always = runner.JunitRunner(self.root, self.cfg(
            [sys.executable, ok_script, "{report}"],
            canary={"command": [sys.executable, passing, "{report}"]}))
        result = always.canary()
        self.assertFalse(result["ok"])
        self.assertIn("no failed or error case", result["detail"])
        missing = runner.JunitRunner(self.root, self.cfg(
            [sys.executable, ok_script, "{report}"],
            canary={"command": [sys.executable, "no-such-canary.py", "{report}"]}))
        self.assertFalse(missing.canary()["ok"])
        # relative file arguments resolve from the project root even though the canary cwd is an empty temp dir
        probe = self.write("canary_dir.py", '''
import os, sys
empty = os.listdir(".") == []
body = '<failure message="empty cwd"/>' if empty else ""
open(sys.argv[1], "w", encoding="utf-8").write(
    '<testsuite><testcase classname="c" name="c">{}</testcase></testsuite>'.format(body))
''')
        relative = runner.JunitRunner(self.root, self.cfg(
            [sys.executable, ok_script, "{report}"],
            canary={"command": [sys.executable, "canary_dir.py", "{report}"]}))
        self.assertTrue(relative.canary()["ok"])


class ExecuteTests(BaseCase):

    def test_status_mapping_untracked_duplicates_missing_and_native_report(self):
        cases = [xml_case("ok [SC-0001]"), xml_case("bad [SC-0002]", "failed", message="bad value",
                                                    text="trace line", kind="AssertionError"),
                 xml_case("err [SC-0003]", "error", message="missing env", kind="ImportError"),
                 xml_case("errtext [SC-0006]", "error", text="RuntimeError: no env\nsecond line"),
                 xml_case("skip [SC-0004]", "skipped", message="later"),
                 xml_case("dup1 [SC-0005]"), xml_case("dup2 [SC-0005]"),
                 xml_case("extra", "failed", message="ignored", kind="AssertionError"),
                 xml_case("dupe", cls="suite"), xml_case("dupe", cls="suite")]
        xml = xml_suite(*cases)
        script = self.report_script("report.py", xml)
        run = runner.JunitRunner(self.root, self.cfg([sys.executable, script, "{report}"]))
        expected = {"SC_0001": 1, "SC_0002": 1, "SC_0003": 1, "SC_0004": 1, "SC_0005": 1, "SC_0006": 1,
                    "SC_0009": 1}
        known = set(expected) - {"SC_0005"}
        bundle = run.execute_junit(str(self.root), expected, expected, known, everything=False)
        self.assertEqual({f.code for f in bundle["findings"]}, {"E07"})
        messages = {(f.location, f.message) for f in bundle["findings"]}
        self.assertIn(("junit::suite::skip [SC-0004]", "scenario test is marked skip or xfail"), messages)
        self.assertIn(("SC_0009", "no test carries token SC_0009"), messages)
        duplicate = [f for f in bundle["findings"] if f.location == "SC_0005"]
        self.assertEqual(len(duplicate), 1)
        self.assertIn("token SC_0005 is on 2 tests:", duplicate[0].message)
        self.assertEqual(bundle["unknown"], ["SC_0005"])
        self.assertEqual(sorted(bundle["by_token"]), ["SC_0001", "SC_0002", "SC_0003", "SC_0006"])
        results = bundle["results"]
        self.assertEqual(results["SC_0001"], {"outcome": "passed", "class": None, "runs": 1, "passed": 1,
                                              "type": None, "message": None})
        self.assertEqual((results["SC_0002"]["outcome"], results["SC_0002"]["class"]), ("failed", "ASSERTION"))
        self.assertEqual((results["SC_0002"]["type"], results["SC_0002"]["message"]), ("AssertionError", "bad value"))
        self.assertEqual(results["SC_0002"]["first"], "AssertionError: bad value")
        self.assertEqual(results["SC_0002"]["where"], "suite")
        self.assertEqual((results["SC_0003"]["outcome"], results["SC_0003"]["class"]), ("error", "ERROR"))
        self.assertEqual(results["SC_0003"]["message"], "missing env")
        self.assertEqual((results["SC_0006"]["outcome"], results["SC_0006"]["class"]), ("error", "ERROR"))
        self.assertEqual(results["SC_0006"]["message"], "RuntimeError: no env")
        self.assertNotIn("SC_0004", results)
        self.assertNotIn("junit::suite::extra", results)
        for rounds in bundle["rounds"].values():
            for item in rounds:
                self.assertEqual(set(item), {"outcome", "ran", "xfail"})
        self.assertEqual(bundle["rounds"]["SC_0002"][0], {"outcome": "failed", "ran": True, "xfail": False})
        raw = xml.encode("utf-8")
        self.assertEqual(bundle["native_report"], {
            "format": "junit", "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()[:16],
            "counts": {"passed": 5, "failed": 2, "error": 2, "skipped": 1, "total": 10, "tokens": 6,
                       "untracked": 3, "duplicates": 1}})
        everything = run.execute_junit(str(self.root), expected, expected, known, everything=True)
        self.assertIn("junit::suite::extra", everything["by_token"])
        self.assertEqual(everything["results"]["junit::suite::extra"]["outcome"], "failed")
        self.assertIn("junit::suite::dupe", everything["by_token"])
        self.assertIn("junit::suite::dupe#2", everything["by_token"])
        self.assertEqual(everything["listed"], {})

    def test_repeats_and_missing_in_a_later_round(self):
        counter = self.root / "counter.txt"
        body = '''
import os, sys
path = __COUNTER__
try:
    number = int(open(path, encoding="utf-8").read())
except OSError:
    number = 0
number += 1
open(path, "w", encoding="utf-8").write(str(number))
statuses = {1: ["passed", "passed", "passed"], 2: ["failed", "error", None], 3: ["passed", "passed", "passed"]}
cases = []
states = statuses[number]
if states[0] != "passed":
    cases.append('<testcase classname="c" name="a [SC-0001]"><failure message="round %s" type="AssertionError"/>'
                 '</testcase>' % number)
else:
    cases.append('<testcase classname="c" name="a [SC-0001]"/>')
if states[1] == "error":
    cases.append('<testcase classname="c" name="b [SC-0002]"><error message="env broken" '
                 'type="RuntimeError"/></testcase>')
elif states[1] == "failed":
    cases.append('<testcase classname="c" name="b [SC-0002]"><failure message="boom" type="AssertionError"/>'
                 '</testcase>')
else:
    cases.append('<testcase classname="c" name="b [SC-0002]"/>')
if states[2] is not None:
    cases.append('<testcase classname="c" name="c [SC-0003]"/>')
open(sys.argv[1], "w", encoding="utf-8").write('<testsuite>' + ''.join(cases) + '</testsuite>')
'''
        script = str(self.write("rounds.py", body.replace("__COUNTER__", repr(str(counter)))))
        run = runner.JunitRunner(self.root, self.cfg([sys.executable, script, "{report}"]))
        expected = {"SC_0001": 3, "SC_0002": 3, "SC_0003": 3, "SC_0004": 1}
        bundle = run.execute_junit(str(self.root), expected, expected, set(expected))
        self.assertEqual(counter.read_text("utf-8"), "3")
        self.assertEqual([r["outcome"] for r in bundle["rounds"]["SC_0001"]], ["passed", "failed", "passed"])
        self.assertEqual([r["outcome"] for r in bundle["rounds"]["SC_0002"]], ["passed", "error", "passed"])
        self.assertEqual([r["outcome"] for r in bundle["rounds"]["SC_0003"]], ["passed", "error", "passed"])
        self.assertEqual(bundle["rounds"]["SC_0003"][1]["ran"], False)
        self.assertEqual((bundle["results"]["SC_0001"]["outcome"], bundle["results"]["SC_0001"]["runs"],
                          bundle["results"]["SC_0001"]["passed"]), ("failed", 3, 2))
        self.assertEqual(bundle["results"]["SC_0001"]["class"], "ASSERTION")
        self.assertIn("round 2", bundle["results"]["SC_0001"]["message"])
        self.assertEqual((bundle["results"]["SC_0002"]["outcome"], bundle["results"]["SC_0002"]["class"]),
                         ("error", "ERROR"))
        self.assertEqual(bundle["results"]["SC_0002"]["message"], "env broken")
        self.assertEqual((bundle["results"]["SC_0003"]["outcome"], bundle["results"]["SC_0003"]["class"]),
                         ("error", "ERROR"))
        self.assertIn("missing from JUnit report", bundle["results"]["SC_0003"]["message"])
        self.assertEqual(bundle["native_report"]["counts"]["total"], 8)
        self.assertIn("no test carries token SC_0004",
                      [f.message for f in bundle["findings"] if f.location == "SC_0004"][0])


PRD = "# Calculator\n\n## 1. Requirements\n- MUST C1: add(a, b) returns a + b.\n"

CLI_SCRIPT = '''import os, sys
import xml.etree.ElementTree as ET

report = sys.argv[1]
sys.path.insert(0, os.path.join(os.getcwd(), "src"))
suite = ET.Element("testsuite", name="calc")


def case(name, ok, message=""):
    node = ET.SubElement(suite, "testcase", classname="calc", name=name)
    if not ok:
        child = ET.SubElement(node, "failure", message=message, type="AssertionError")
        child.text = message
    return node


try:
    from calc.add import add
    value = add(2, 3)
    ok, message = value == 5, "" if value == 5 else "add(2, 3) returned %r" % (value,)
except Exception as exc:
    ok, message = False, "%s: %s" % (type(exc).__name__, exc)
case("adds [SC-0001]", ok, message)
case("extra failure", False, "untracked failure")
ET.ElementTree(suite).write(report, encoding="utf-8", xml_declaration=True)
'''


class CliJunitTests(ProjectCase):

    def junit_json(self, **extra):
        value = {"command": [sys.executable, "tests/junit_runner.py", "{report}"], "timeout": 30}
        value.update(extra)
        return value

    def make_planned(self, **junit):
        self.write(".ordexa/local/junit.json", json.dumps(junit or self.junit_json()))
        self.ordexa("init", "--runner", "junit", "--junit-config", ".ordexa/local/junit.json", expect=0)
        self.write("PRD.md", PRD)
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        self.commit({}, "source")
        lines = {b["line"]: b["id"] for b in self.blocks()}
        self.add([
            {"kind": "requirement", "as": "c1", "source_ids": ["C1"], "blocks": [lines[4]], "priority": "MUST",
             "statement": "add(a, b) returns a + b."},
            {"kind": "scenario", "requirement": "@c1", "title": "add", "layer": "unit", "given": "a=2, b=3",
             "when": "call add", "then": "returns 5"},
        ])
        self.ordexa("plan", "--scope", expect=0)
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "OK", expect=0)
        self.add([{"kind": "task", "as": "t1", "outcome": "add", "scenarios": ["SC-0001"],
                   "write_scope": ["src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({"tests/junit_runner.py": CLI_SCRIPT}, "project")

    def record(self, task, phase):
        out = self.git("for-each-ref", "refs/ordexa/runs/{}/".format(task)).splitlines()
        for line in out:
            record = json.loads(self.git("cat-file", "blob", line.split()[0]))
            if record["phase"] == phase:
                return record
        return None

    def test_init_doctor_next_and_bad_config_lines(self):
        self.write("junit.json", json.dumps(self.junit_json()))
        self.ordexa("init", "--runner", "junit", "--junit-config", "junit.json", expect=0)
        config = json.loads((self.root / ".ordexa" / "config.json").read_text("utf-8"))
        self.assertEqual(config["runner"], "junit")
        self.assertEqual(config["junit"]["command"], [sys.executable, "tests/junit_runner.py", "{report}"])
        code, out = self.ordexa("next", expect=0)
        self.assertIn("WARNING D01", out)
        self.assertIn(sys.executable, out)
        code, out = self.ordexa("doctor", expect=0)
        self.assertIn("runner  junit {} command: {} tests/junit_runner.py {{report}}".format(
            sys.executable, sys.executable), out)
        self.assertIn("canary  ok: parser-only canary", out)
        # reload preserves custom keys and runner/junit when init runs without flags
        path = self.root / ".ordexa" / "config.json"
        config["custom"] = {"keep": True}
        path.write_text(json.dumps(config), encoding="utf-8")
        self.ordexa("init", expect=0)
        again = json.loads(path.read_text("utf-8"))
        self.assertEqual(again["custom"], {"keep": True})
        self.assertEqual(again["runner"], "junit")
        self.assertEqual(again["junit"]["command"], config["junit"]["command"])
        # a new plain project init keeps the old config shape (no runner key)
        other = self.root.parent / (self.root.name + "-plain")
        other.mkdir()
        self.addCleanup(shutil.rmtree, str(other), True)
        done = subprocess.run([sys.executable, "-I", str(REPO / "bin" / "ordexa"), "init"], cwd=str(other),
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        plain = json.loads((other / ".ordexa" / "config.json").read_text("utf-8"))
        self.assertNotIn("runner", plain)
        self.assertNotIn("junit", plain)
        # init --runner junit without a command is refused with I03 and writes no config
        bare = self.root.parent / (self.root.name + "-bare")
        bare.mkdir()
        self.addCleanup(shutil.rmtree, str(bare), True)
        done = subprocess.run([sys.executable, "-I", str(REPO / "bin" / "ordexa"), "init", "--runner", "junit"],
                              cwd=str(bare), capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("I03", done.stdout + done.stderr)
        self.assertFalse((bare / ".ordexa" / "config.json").exists())
        # a bad junit config file is I02 naming the key
        self.write("bad-junit.json", json.dumps({"command": ["python3"], "bogus": 1}))
        code, out = self.ordexa("init", "--runner", "junit", "--junit-config", "bad-junit.json", expect=1)
        self.assertIn("I02", out)
        self.assertIn("bogus", out)
        # doctor reports schema errors and a missing executable as one failed line, exit non-zero
        config["junit"] = {"command": [sys.executable, "tests/junit_runner.py", "{report}"], "bogus": 1}
        path.write_text(json.dumps(config), encoding="utf-8")
        code, out = self.ordexa("doctor", expect=1)
        self.assertIn("runner  FAILED: I02 .ordexa/config.json", out)
        self.assertIn("bogus", out)
        config["junit"] = {"command": ["no-such-junit-exe-ordexa-xyz", "{report}"]}
        path.write_text(json.dumps(config), encoding="utf-8")
        code, out = self.ordexa("doctor", expect=1)
        self.assertIn("runner  junit MISSING command: no-such-junit-exe-ordexa-xyz", out)
        self.assertIn("canary  D01 FAILED:", out)
        self.assertNotIn("has no pytest", out)
        # an always-passing canary command fails D01; a failing one passes
        always = self.root / "canary_pass.py"
        always.write_text("import sys\nopen(sys.argv[1], 'w').write("
                          "'<testsuite><testcase classname=\"c\" name=\"c\"/></testsuite>')\n", encoding="utf-8")
        config["junit"] = {"command": [sys.executable, "tests/junit_runner.py", "{report}"],
                           "canary": {"command": [sys.executable, str(always), "{report}"]}}
        path.write_text(json.dumps(config), encoding="utf-8")
        code, out = self.ordexa("doctor", expect=1)
        self.assertIn("canary  D01 FAILED:", out)
        self.assertIn("no failed or error case", out)
        failing = self.root / "canary_fail.py"
        failing.write_text("import sys\nopen(sys.argv[1], 'w').write('<testsuite><testcase classname=\"c\" "
                           "name=\"c\"><failure message=\"x\"/></testcase></testsuite>')\n", encoding="utf-8")
        config["junit"]["canary"]["command"] = [sys.executable, str(failing), "{report}"]
        path.write_text(json.dumps(config), encoding="utf-8")
        code, out = self.ordexa("doctor")
        self.assertIn("runner  junit {} command:".format(sys.executable), out)
        # junit fixture uses the configured executable; doctor exit depends on repo, not pytest
        self.assertIn("canary  ok: parser and command canary reported failure", out)

    def test_full_cli_red_green_submit_close_config_change_and_milestone(self):
        self.make_planned()
        self.ordexa("begin", "T-0001", expect=0)
        begin = self.record("T-0001", "begin")
        self.assertEqual(begin["adapter"], "junit")
        self.assertEqual(begin["env"]["runner"], "junit")
        code, out = self.ordexa("run", "red", expect=0)
        self.assertIn("SC_0001 failed 0/1 passed ASSERTION", out)
        self.assertIn("O09 (mandatory observation) missing-test-function:SC_0001", out)
        red = self.record("T-0001", "red")
        self.assertEqual(red["adapter"], "junit")
        self.assertEqual(red["failure_class"], {"SC_0001": "ASSERTION"})
        self.assertEqual(red["inventory"], {"SC_0001": "junit::calc::adds [SC-0001]"})
        self.assertEqual(red["collected"]["SC_0001"]["identity"], None)
        self.assertEqual(red["collected"]["SC_0001"]["around"], [])
        self.assertEqual(red["native_report"]["format"], "junit")
        self.assertEqual(len(red["native_report"]["sha256"]), 16)
        self.assertEqual(red["native_report"]["counts"]["failed"], 2)
        self.assertTrue(all("report.xml" in argv[-1] for argv in red["argv"]))
        self.assertFalse(os.path.exists(red["argv"][0][-1]))
        self.commit({"src/calc/add.py": "def add(a, b):\n    return a + b\n"}, "green")
        code, out = self.ordexa("run", "green", expect=0)
        self.assertIn("SC_0001 passed 1/1 passed", out)
        # changing the configured command changes the fingerprint and requires a green rerun
        path = self.root / ".ordexa" / "config.json"
        config = json.loads(path.read_text("utf-8"))
        config["junit"]["command"] = [sys.executable, "tests/junit_runner.py", "{report}", "--changed"]
        path.write_text(json.dumps(config), encoding="utf-8")
        self.commit({}, "config")
        self.ordexa("plan", expect=0)
        self.commit({}, "views")
        code, out = self.ordexa("submit", "T-0001", expect=1)
        self.assertIn("S01 ", out)
        self.assertIn("the environment changed", out)
        self.assertNotIn("S01 python3", out)
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        l1 = self.record("T-0001", "l1")
        self.assertEqual(l1["adapter"], "junit")
        self.assertEqual(l1["level"], "L1")
        self.assertIn("SC_0001", l1["results"])
        self.assertIn("native_report", l1)
        self.ordexa("next", expect=0)
        self.ordexa("review", "task", "T-0001", "--verdict", "approve", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD", "--dispose", "missing-test-function:SC_0001=no static own assertion under "
                    "junit", "--quote", "ok", expect=0)
        self.commit({}, "review")
        self.ordexa("close", "T-0001", expect=0)
        close = self.record("T-0001", "close")
        self.assertEqual(close["adapter"], "junit")
        self.assertEqual(close["results"]["SC_0001"]["outcome"], "passed")
        # untracked failures are ignored in normal runs but included in the milestone's everything rerun
        code, out = self.ordexa("close", "M1", expect=1)
        self.assertIn("E22", out)
        self.assertIn("junit::calc::extra failure", out)


class VerifierJunitTests(ProjectCase):

    def job_files(self, command=None, canary=None):
        command = command or ["python3", "scripts/junit_tests.py", "{report}"]
        junit = {"command": command}
        if canary is not None:
            junit["canary"] = {"command": canary}
        files = {
            ".ordexa/config.json": json.dumps({"schema": "ordexa/config@1", "runner": "junit", "junit": junit}),
            ".ordexa/ledger/project/requirement.jsonl": '{"id":"R-0001","statement":"adds","priority":"MUST"}\n',
            ".ordexa/ledger/project/scenario.jsonl":
                '{"id":"SC-0001","token":"SC_0001","requirement":"R-0001"}\n',
            ".ordexa/ledger/project/task.jsonl":
                '{"id":"T-0001","scenarios":["SC-0001"],"write_scope":["src/"]}\n',
            "scripts/junit_tests.py": (
                "import sys\n"
                "open(sys.argv[1], 'w', encoding='utf-8').write("
                "'<testsuite><testcase classname=\"suite\" name=\"adds [SC-0001]\"/></testsuite>')\n"),
            "scripts/canary.py": (
                "import sys\n"
                "open(sys.argv[1], 'w', encoding='utf-8').write("
                "'<testsuite><testcase classname=\"suite\" name=\"canary\">"
                "<failure message=\"canary\" type=\"AssertionError\"/></testcase></testsuite>')\n"),
        }
        return files

    def run_job(self, files, kind="task", name="T-0001"):
        work = Path(tempfile.mkdtemp(prefix="ordexa-l2-work-"))
        self.addCleanup(shutil.rmtree, str(work), True)
        self.commit(files, "initial")
        head = evidence.head(self.root)
        request = protocol.request(str(self.root), kind, name, head, str(work))
        tools = {"git": shutil.which("git"), "python": sys.executable, "shadow": []}
        message = jobs.job(None, str(work), request, tools)
        return request, message

    def test_junit_job_passes_with_result_files_and_toolchain(self):
        files = self.job_files(canary=["python3", "scripts/canary.py", "{report}"])
        request, message = self.run_job(files)
        self.assertNotIn("error", message, message)
        self.assertTrue(message["canary"]["ok"], message["canary"])
        self.assertIn("reported failure", message["canary"]["detail"])
        self.assertEqual(message["env"]["runner"], "junit")
        for rel in (".ordexa/config.json", "scripts/junit_tests.py", "scripts/canary.py"):
            self.assertIn(rel, message["result_files"])
        self.assertEqual(message["report"]["SC_0001"]["runs"], ["passed", "passed", "passed"])
        self.assertEqual(message["report"]["SC_0001"]["nodes"], ["junit::suite::adds [SC-0001]"])
        self.assertEqual(message["others"], {})
        self.assertEqual(message["problems"], [])
        self.assertEqual(message["key"], request["key"])
        self.assertTrue(protocol.left_out(".ordexa/config.json"))

    def test_junit_job_unavailable_command_and_missing_report_are_errors(self):
        request, message = self.run_job(self.job_files(command=["no-such-l2-exe-ordexa-xyz", "{report}"]))
        self.assertFalse(message["canary"]["ok"])
        self.assertIn("executable not found", message["canary"]["detail"])
        statement = l2sign.decide({"id": request["id"], "request": request, "message": canonical(message),
                                   "exit": 0, "timed_out": False}, None)
        self.assertEqual(statement["outcome"], "error")
        self.assertIn("canary failed", statement["reasons"][0])
        no_report = ("import sys\nprint('no report written', file=sys.stderr)\nraise SystemExit(3)\n")
        files = self.job_files(command=["python3", "scripts/no_report.py", "{report}"])
        files["scripts/no_report.py"] = no_report
        request, message = self.run_job(files)
        self.assertNotIn("report", message)
        self.assertIn("error", message)
        self.assertIn("wrote no report", message["error"])
        self.assertIn("(exit 3)", message["error"])
        statement = l2sign.decide({"id": request["id"], "request": request, "message": canonical(message),
                                   "exit": 0, "timed_out": False}, None)
        self.assertEqual(statement["outcome"], "error")

    def test_pytest_content_key_unchanged_by_config_edits(self):
        files = {"src/a.py": "def add(a, b):\n    return a + b\n",
                 ".ordexa/config.json": json.dumps({"schema": "ordexa/config@1", "profile": "DELIVERY",
                                                     "python": "python3"})}
        self.commit(files, "base")
        git = protocol.Git(hardened=False)
        key_one = git.key(str(self.root), evidence.head(self.root))
        config = json.loads(files[".ordexa/config.json"])
        config.update({"runner": "pytest", "verifier": {"key": "SHA256:x", "dir": "/tmp/v"},
                       "classes": {"test": ["**/test_*.py"]}, "tmp": ".ordexa-tmp", "custom": {"a": 1}})
        self.commit({".ordexa/config.json": json.dumps(config)}, "config")
        key_two = git.key(str(self.root), evidence.head(self.root))
        self.assertEqual(key_one, key_two)
        config["verifier"] = None
        self.commit({".ordexa/config.json": json.dumps(config), ".ordexa/ledger/x.jsonl": "{}\n"}, "config2")
        self.assertEqual(key_one, git.key(str(self.root), evidence.head(self.root)))
        self.commit({"src/a.py": "def add(a, b):\n    return a - b\n"}, "src")
        self.assertNotEqual(key_one, git.key(str(self.root), evidence.head(self.root)))

    def test_junit_content_key_tracks_only_runner_fields(self):
        files = self.job_files()
        self.commit(files, "junit")
        git = protocol.Git(hardened=False)
        key_one = git.key(str(self.root), evidence.head(self.root))
        parsed = json.loads(files[".ordexa/config.json"])
        parsed.update({"python": "python3", "verifier": {"key": "SHA256:x", "dir": "/tmp/v"},
                       "classes": {"test": ["**/test_*.py"]}, "tmp": ".ordexa-tmp", "profile": "DEMO"})
        self.commit({".ordexa/config.json": json.dumps(parsed)}, "unrelated config")
        self.assertEqual(key_one, git.key(str(self.root), evidence.head(self.root)))
        parsed["junit"]["timeout"] = 31
        self.commit({".ordexa/config.json": json.dumps(parsed)}, "junit timeout")
        key_timeout = git.key(str(self.root), evidence.head(self.root))
        self.assertNotEqual(key_one, key_timeout)
        parsed["junit"]["command"].append("--different")
        self.commit({".ordexa/config.json": json.dumps(parsed)}, "junit command")
        self.assertNotEqual(key_timeout, git.key(str(self.root), evidence.head(self.root)))
        parsed["runner"] = "pytest"
        self.commit({".ordexa/config.json": json.dumps(parsed)}, "runner pytest")
        rows = git(str(self.root), "ls-tree", "-r", "-z", "--full-tree", evidence.head(self.root))
        self.assertEqual(git.key(str(self.root), evidence.head(self.root)), protocol.key_of(rows))
        self.assertNotEqual(key_one, protocol.key_of(rows))


if __name__ == "__main__":
    unittest.main()
