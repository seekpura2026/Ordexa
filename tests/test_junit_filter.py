"""P3-final3: optional `junit.filter` node filtering and ordered `alone` reruns (docs/design/P3-final3.md).

No network. A generated helper script answers `--grep PATTERN` with JUnit XML filtered by testcase name,
logs every invocation and can vary case outcomes per invocation number.
"""
import hashlib
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from support import REPO

sys.path.insert(0, str(REPO))

from ordexa import runner  # noqa: E402
from ordexa.errors import OrdexaError  # noqa: E402

SCRIPT = '''import json, os, re, sys
config_path, log_path, report = sys.argv[1], sys.argv[2], sys.argv[3]
extra = sys.argv[4:]
pattern = None
for index, arg in enumerate(extra):
    if arg == "--grep" and index + 1 < len(extra):
        pattern = extra[index + 1]
    elif arg.startswith("--grep="):
        pattern = arg.split("=", 1)[1]
lines = 0
if os.path.exists(log_path):
    lines = sum(1 for line in open(log_path, encoding="utf-8") if line.strip())
number = lines + 1
config = json.loads(open(config_path, encoding="utf-8").read())


def esc(value):
    return value.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


pieces = []
for spec in config["cases"]:
    if pattern is not None and not re.search(pattern, spec["name"]):
        continue
    outcomes = spec.get("outcomes")
    if isinstance(outcomes, dict):
        status = outcomes.get(str(number), outcomes.get("default", "passed"))
    else:
        status = outcomes[min(number - 1, len(outcomes) - 1)] if outcomes else "passed"
    if status == "missing":
        continue
    count = spec.get("counts", {}).get(str(number), 1)
    for _ in range(count):
        body = ""
        if status == "failed":
            body = '<failure message="failed in call %d" type="AssertionError"/>' % number
        elif status == "error":
            body = '<error message="error in call %d" type="RuntimeError"/>' % number
        elif status == "skipped":
            body = '<skipped message="skip in call %d"/>' % number
        pieces.append('<testcase classname="%s" name="%s">%s</testcase>' % (
            esc(spec.get("classname", "suite")), esc(spec["name"]), body))
if not pieces:
    pieces.append('<testcase classname="harness" name="harness (untracked)"/>')
xml = '<testsuite name="suite">' + "".join(pieces) + '</testsuite>'
open(report, "w", encoding="utf-8").write(xml)
with open(log_path, "a", encoding="utf-8") as handle:
    handle.write(json.dumps({"argv": sys.argv, "pattern": pattern, "raw": xml}) + "\\n")
'''


class FilterCase(unittest.TestCase):

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ordexa-junit-filter-"))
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

    def setup_runner(self, cases, **extra_config):
        config = {"cases": cases}
        config.update(extra_config)
        cfg_path = self.write("config.json", json.dumps(config))
        log = self.root / "calls.jsonl"
        if log.exists():
            log.unlink()
        script = self.write("filter_runner.py", SCRIPT)
        command = [sys.executable, str(script), str(cfg_path), str(log), "{report}"]
        return command, log

    @staticmethod
    def calls(log):
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text("utf-8").splitlines() if line.strip()]

    @staticmethod
    def native(rows, counts):
        raw = "".join(row["raw"] for row in rows).encode("utf-8")
        return {"format": "junit", "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()[:16],
                "counts": counts}


class FilterSchemaTests(FilterCase):

    def test_filter_schema_validation_and_normalization(self):
        base = runner.junit_config({"runner": "junit", "junit": {"command": ["tool", "{report}"]}})
        self.assertIsNone(base["filter"])
        for good in (["--grep", "{pattern}"], ["--grep={pattern}"], ["--grep", "{pattern}", "--x"]):
            cfg = runner.junit_config({"runner": "junit", "junit": {"command": ["tool"], "filter": good}})
            self.assertEqual(cfg["filter"], good)
            runner.validate_junit({"command": ["tool"], "filter": good})
        bad = [
            {"command": ["tool"], "filter": "--grep {pattern}"},
            {"command": ["tool"], "filter": []},
            {"command": ["tool"], "filter": [""]},
            {"command": ["tool"], "filter": ["--grep", " "]},
            {"command": ["tool"], "filter": ["--grep", "fixed"]},
            {"command": ["tool"], "filter": ["--grep", "{pattern}\x00"]},
            {"command": ["tool"], "filter": ["--grep", "{pattern}", 3]},
        ]
        for value in bad:
            with self.assertRaises(OrdexaError, msg=repr(value)) as caught:
                runner.junit_config({"runner": "junit", "junit": value})
            finding = caught.exception.findings[0]
            self.assertEqual(finding.code, "I02", value)
            self.assertEqual(finding.location, ".ordexa/config.json")
            self.assertIn("filter", finding.message)

    def test_fingerprint_changes_with_filter(self):
        command = ["tool", "{report}"]
        def fp(**extra):
            return runner.JunitRunner(self.root, self.cfg(command, **extra)).fingerprint()
        plain = fp()
        self.assertIn("filter", plain)
        self.assertIsNone(plain["filter"])
        one = fp(filter=["--grep", "{pattern}"])
        two = fp(filter=["--grep={pattern}"])
        self.assertEqual(one["filter"], ["--grep", "{pattern}"])
        self.assertNotEqual(plain, one)
        self.assertNotEqual(one, two)
        self.assertEqual(fp(filter=["--grep", "{pattern}"]), one)


class FilterRoundsTests(FilterCase):

    def test_repeats_run_filtered_rounds_with_exact_argv_and_native_summary(self):
        a, b, c = "adds [SC-0001]", "multiplies [SC-0002]", "subtracts [SC-0003]"
        command, log = self.setup_runner([
            {"name": a, "outcomes": ["passed", "passed", "failed"]},
            {"name": b},
            {"name": c},
        ])
        run = runner.JunitRunner(self.root, self.cfg(command, filter=["--grep", "{pattern}"]))
        repeats = {"SC_0001": 3, "SC_0002": 1, "SC_0003": 3}
        bundle = run.execute_junit(str(self.root), repeats, repeats, set(repeats))
        rows = self.calls(log)
        self.assertEqual(len(rows), 3)
        self.assertIsNone(rows[0]["pattern"])
        expected_pattern = "|".join(re.escape(name) for name in (a, c))
        self.assertEqual(rows[1]["pattern"], expected_pattern)
        self.assertEqual(rows[2]["pattern"], expected_pattern)
        self.assertEqual(len(bundle["argvs"]), 3)
        base = command[:-1]
        self.assertEqual(bundle["argvs"][0][:len(base)], base)
        self.assertNotIn("--grep", bundle["argvs"][0])
        for argv in bundle["argvs"][1:]:
            self.assertEqual(argv[-2:], ["--grep", expected_pattern])
            self.assertEqual(len(argv), len(command) + 2)
        self.assertEqual(len(bundle["rounds"]["SC_0001"]), 3)
        self.assertEqual([r["outcome"] for r in bundle["rounds"]["SC_0001"]], ["passed", "passed", "failed"])
        self.assertEqual(len(bundle["rounds"]["SC_0002"]), 1)
        self.assertEqual(len(bundle["rounds"]["SC_0003"]), 3)
        self.assertEqual(bundle["results"]["SC_0001"]["runs"], 3)
        self.assertEqual(bundle["results"]["SC_0001"]["passed"], 2)
        self.assertEqual(bundle["results"]["SC_0001"]["outcome"], "failed")
        self.assertEqual(bundle["results"]["SC_0002"]["runs"], 1)
        self.assertEqual(bundle["results"]["SC_0002"]["passed"], 1)
        self.assertEqual(bundle["results"]["SC_0002"]["outcome"], "passed")
        self.assertEqual(bundle["results"]["SC_0003"]["runs"], 3)
        self.assertEqual(bundle["findings"], [])
        counts = {"passed": 6, "failed": 1, "error": 0, "skipped": 0, "total": 7, "tokens": 7,
                  "untracked": 0, "duplicates": 0}
        self.assertEqual(bundle["native_report"], self.native(rows, counts))

    def test_filter_escapes_names_and_keeps_one_argv_element(self):
        a, b = "adds (a+b) [SC-0001]", "x.y* [SC-0002]"
        command, log = self.setup_runner([{"name": a}, {"name": b}])
        run = runner.JunitRunner(self.root, self.cfg(command, filter=["-t", "{pattern}"]))
        repeats = {"SC_0001": 2, "SC_0002": 2}
        bundle = run.execute_junit(str(self.root), repeats, repeats, set(repeats))
        pattern = "|".join(re.escape(name) for name in (a, b))
        self.assertEqual(bundle["argvs"][1][-1], pattern)
        self.assertEqual(bundle["argvs"][1][-2], "-t")
        self.assertEqual(len(bundle["argvs"][1]), len(command) + 2)
        self.assertEqual(len(self.calls(log)), 2)
        self.assertEqual([r["outcome"] for r in bundle["rounds"]["SC_0001"]], ["passed", "passed"])

    def test_missing_token_in_filtered_round_is_error_detail_not_first_round_e07(self):
        a, b = "adds [SC-0001]", "multiplies [SC-0002]"
        command, log = self.setup_runner([
            {"name": a, "outcomes": ["passed", "missing"]},
            {"name": b},
        ])
        run = runner.JunitRunner(self.root, self.cfg(command, filter=["--grep", "{pattern}"]))
        repeats = {"SC_0001": 2, "SC_0002": 1}
        bundle = run.execute_junit(str(self.root), repeats, repeats, set(repeats))
        self.assertEqual(len(self.calls(log)), 2)
        detail = bundle["details"]["SC_0001"][1]
        self.assertEqual(detail["outcome"], "error")
        self.assertFalse(detail["ran"])
        self.assertIn("missing from JUnit report", detail["message"])
        self.assertEqual(bundle["rounds"]["SC_0001"][1], {"outcome": "error", "ran": False, "xfail": False})
        self.assertEqual(bundle["results"]["SC_0001"]["runs"], 2)
        self.assertEqual(bundle["results"]["SC_0001"]["passed"], 1)
        self.assertEqual(bundle["results"]["SC_0001"]["outcome"], "error")
        self.assertEqual(len(bundle["rounds"]["SC_0002"]), 1)
        self.assertEqual(bundle["findings"], [])

    def test_skipped_and_duplicate_in_filtered_round_follow_existing_semantics(self):
        a, b = "adds [SC-0001]", "multiplies [SC-0002]"
        command, log = self.setup_runner([
            {"name": a, "outcomes": ["passed", "skipped"]},
            {"name": b, "outcomes": ["passed", "passed", "passed"], "counts": {"3": 2}},
        ])
        run = runner.JunitRunner(self.root, self.cfg(command, filter=["--grep", "{pattern}"]))
        repeats = {"SC_0001": 2, "SC_0002": 3}
        bundle = run.execute_junit(str(self.root), repeats, repeats, set(repeats))
        self.assertEqual(len(self.calls(log)), 3)
        self.assertEqual(bundle["details"]["SC_0001"][1]["outcome"], "skipped")
        self.assertEqual(bundle["results"]["SC_0001"]["outcome"], "skipped")
        self.assertEqual(bundle["details"]["SC_0002"][2]["outcome"], "error")
        self.assertIn("multiple testcases in this round", bundle["details"]["SC_0002"][2]["message"])
        dup = [f for f in bundle["findings"] if f.location == "SC_0002"]
        self.assertEqual(len(dup), 1)
        self.assertIn("token SC_0002 is on 2 tests", dup[0].message)

    def test_empty_filtered_selection_skips_invocation(self):
        command, log = self.setup_runner([{"name": "adds [SC-0001]"}])
        run = runner.JunitRunner(self.root, self.cfg(command, filter=["--grep", "{pattern}"]))
        repeats = {"SC_0001": 1, "SC_0009": 3}
        bundle = run.execute_junit(str(self.root), repeats, repeats, {"SC_0001", "SC_0009"})
        self.assertEqual(len(self.calls(log)), 1)
        self.assertEqual(len(bundle["argvs"]), 1)
        self.assertEqual(len(bundle["rounds"]["SC_0001"]), 1)
        self.assertEqual([f.location for f in bundle["findings"]], ["SC_0009"])
        self.assertIn("no test carries token SC_0009", bundle["findings"][0].message)


class AloneTests(FilterCase):

    def test_ordered_alone_reruns_first_round_failed_token_twice_with_filter(self):
        a, b, e = "adds [SC-0001]", "multiplies [SC-0002]", "errors [SC-0003]"
        command, log = self.setup_runner([
            {"name": a, "outcomes": ["failed", "passed", "passed"]},
            {"name": b},
            {"name": e, "outcomes": ["error"]},
        ])
        run = runner.JunitRunner(self.root, self.cfg(command, filter=["--grep", "{pattern}"]))
        repeats = {"SC_0001": 1, "SC_0002": 1, "SC_0003": 1}
        bundle = run.execute_junit(str(self.root), repeats, repeats, set(repeats), ordered=True)
        rows = self.calls(log)
        self.assertEqual(len(rows), 3)
        self.assertIsNone(rows[0]["pattern"])
        self.assertEqual(rows[1]["pattern"], re.escape(a))
        self.assertEqual(rows[2]["pattern"], re.escape(a))
        self.assertEqual(len(bundle["argvs"]), 3)
        for argv in bundle["argvs"][1:]:
            self.assertEqual(argv[-2:], ["--grep", re.escape(a)])
        self.assertEqual([r["outcome"] for r in bundle["rounds"]["SC_0001"]],
                         ["failed", "passed", "passed"])
        self.assertEqual(len(bundle["details"]["SC_0001"]), 3)
        self.assertEqual(bundle["results"]["SC_0001"]["runs"], 3)
        self.assertEqual(bundle["results"]["SC_0001"]["passed"], 2)
        self.assertEqual(bundle["results"]["SC_0001"]["outcome"], "failed")
        self.assertEqual(bundle["results"]["SC_0001"]["class"], "ASSERTION")
        self.assertEqual(bundle["results"]["SC_0001"]["message"], "failed in call 1")
        self.assertEqual(len(bundle["rounds"]["SC_0002"]), 1)
        self.assertEqual(len(bundle["rounds"]["SC_0003"]), 1)
        self.assertEqual(bundle["rounds"]["SC_0003"][0]["outcome"], "error")

    def test_alone_requires_ordered_filter_and_respects_single(self):
        a = "adds [SC-0001]"
        cases = [{"name": a, "outcomes": ["failed", "passed", "passed"]}]
        repeats = {"SC_0001": 1}
        command, log = self.setup_runner(cases)
        run = runner.JunitRunner(self.root, self.cfg(command, filter=["--grep", "{pattern}"]))
        bundle = run.execute_junit(str(self.root), repeats, repeats, set(repeats), ordered=False)
        self.assertEqual(len(self.calls(log)), 1)
        self.assertEqual(len(bundle["rounds"]["SC_0001"]), 1)
        log.unlink()
        bundle = run.execute_junit(str(self.root), repeats, repeats, set(repeats), ordered=True,
                                   single={"SC_0001"})
        self.assertEqual(len(self.calls(log)), 1)
        self.assertEqual(len(bundle["rounds"]["SC_0001"]), 1)
        log.unlink()
        bundle = run.execute_junit(str(self.root), repeats, repeats, set(repeats), ordered=True)
        self.assertEqual(len(self.calls(log)), 3)
        self.assertEqual(bundle["results"]["SC_0001"]["runs"], 3)

    def test_without_filter_no_alone_and_every_round_is_full_command(self):
        a = "adds [SC-0001]"
        cases = [{"name": a, "outcomes": ["failed", "failed", "failed"]}]
        repeats = {"SC_0001": 3}
        command, log = self.setup_runner(cases)
        run = runner.JunitRunner(self.root, self.cfg(command))
        bundle = run.execute_junit(str(self.root), repeats, repeats, set(repeats), ordered=True)
        rows = self.calls(log)
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(row["pattern"] is None for row in rows))
        self.assertTrue(all("--grep" not in row["argv"] for row in rows))
        self.assertEqual(len(bundle["rounds"]["SC_0001"]), 3)
        self.assertEqual(bundle["results"]["SC_0001"]["runs"], 3)
        self.assertEqual(bundle["results"]["SC_0001"]["passed"], 0)

    def test_alone_missing_or_skipped_in_solo_report_details(self):
        a = "adds [SC-0001]"
        command, log = self.setup_runner([
            {"name": a, "outcomes": ["failed", "missing", "skipped"]},
        ])
        run = runner.JunitRunner(self.root, self.cfg(command, filter=["--grep", "{pattern}"]))
        repeats = {"SC_0001": 1}
        bundle = run.execute_junit(str(self.root), repeats, repeats, set(repeats), ordered=True)
        self.assertEqual(len(self.calls(log)), 3)
        details = bundle["details"]["SC_0001"]
        self.assertEqual(len(details), 3)
        self.assertEqual(details[1]["outcome"], "error")
        self.assertFalse(details[1]["ran"])
        self.assertIn("missing from JUnit report", details[1]["message"])
        self.assertEqual(details[2]["outcome"], "skipped")
        self.assertEqual([r["outcome"] for r in bundle["rounds"]["SC_0001"]],
                         ["failed", "error", "skipped"])
        self.assertEqual(bundle["results"]["SC_0001"]["runs"], 3)
        self.assertEqual(bundle["results"]["SC_0001"]["passed"], 0)
        self.assertEqual(bundle["results"]["SC_0001"]["outcome"], "failed")
        self.assertEqual(bundle["native_report"]["counts"]["total"], 3)

    def test_ordered_alone_counts_in_argvs_and_native_report(self):
        a = "adds [SC-0001]"
        command, log = self.setup_runner([
            {"name": a, "outcomes": ["failed", "passed", "failed"]},
        ])
        run = runner.JunitRunner(self.root, self.cfg(command, filter=["--grep={pattern}"]))
        repeats = {"SC_0001": 1}
        bundle = run.execute_junit(str(self.root), repeats, repeats, set(repeats), ordered=True)
        rows = self.calls(log)
        self.assertEqual(len(rows), 3)
        self.assertEqual([row["pattern"] for row in rows], [None, re.escape(a), re.escape(a)])
        self.assertEqual(len(bundle["argvs"]), 3)
        self.assertEqual(bundle["argvs"][1][-1], "--grep=" + re.escape(a))
        counts = {"passed": 1, "failed": 2, "error": 0, "skipped": 0, "total": 3, "tokens": 3,
                  "untracked": 0, "duplicates": 0}
        self.assertEqual(bundle["native_report"], self.native(rows, counts))
        self.assertEqual(bundle["results"]["SC_0001"]["runs"], 3)
        self.assertEqual(bundle["results"]["SC_0001"]["passed"], 1)


class JobAndProfileTests(FilterCase):

    def test_junit_files_scans_filter_and_config(self):
        from ordexa.verifier import job as jobs

        class Tree:
            blobs = {".ordexa/config.json", "scripts/filter_tests.py", "scripts/canary.py"}

        config = {"runner": "junit", "junit": {
            "command": ["python3", "scripts/filter_tests.py", "{report}"],
            "filter": ["--grep", "{pattern}", "--helper=scripts/canary.py"],
            "canary": {"command": ["python3", "scripts/canary.py", "{report}"]}}}
        self.assertEqual(jobs.junit_files(Tree(), config),
                         {".ordexa/config.json", "scripts/filter_tests.py", "scripts/canary.py"})


if __name__ == "__main__":
    unittest.main()
