"""P2d-1c: the three fixes of the P2d-1b review (docs/design/P2d.md v5 §10.2). One regression and one control per
item; end-to-end cases use the single-user harness of test_p2d1 and need ``ORDEXA_TEST_PYTHON``."""
import errno
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from test_p2d1 import NEEDS, Rig

from ordexa.verifier import job as jobs, protocol

SEPARATORS = ["\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]


class OneFile:
    """The minimal tree ``jobs.ini`` reads: one blob with the given text."""

    def __init__(self, name, text):
        self.blobs = {name: "x"}
        self.text = text

    def read(self, _path):
        return self.text


def ini(name, text):
    return jobs.ini_check(*jobs.ini(OneFile(name, text)))


class Item1Ini(unittest.TestCase):
    """VB-01, X40: the ini check splits lines as pytest does (str.splitlines), not only at newline."""

    def test_every_separator_shows_the_escape_and_the_plugin_pytest_reads(self):
        for sep in SEPARATORS:
            text = "[pytest]" + sep + "pythonpath = ../outside" + sep + "addopts = -p evil.plug" + sep
            hits, plugins = ini("pytest.ini", text)
            self.assertTrue(any("pythonpath" in h and "leaves the checkout" in h for h in hits), (sep, hits))
            self.assertEqual(plugins, ["evil.plug"], repr(sep))

    def test_tox_ini_and_setup_cfg_split_the_same_way(self):
        hits, plugins = ini("tox.ini", "[pytest]\rpythonpath = ../out\raddopts = -p toxplug\r")
        self.assertTrue(any("pythonpath" in h for h in hits), hits)
        self.assertEqual(plugins, ["toxplug"])
        hits, plugins = ini("setup.cfg", "[tool:pytest]\x0bpythonpath = ../out\x0baddopts = -p cfgplug\x0b")
        self.assertTrue(any("pythonpath" in h for h in hits), hits)
        self.assertEqual(plugins, ["cfgplug"])

    def test_a_file_pytest_cannot_parse_is_a_hit(self):
        hits, plugins = ini("pytest.ini", "[pytest]\naddopts = -q\naddopts = -p x\n")
        self.assertTrue(hits and hits[0].startswith("pytest.ini: cannot be read:"), hits)
        self.assertEqual(plugins, [])

    def test_a_config_that_cannot_be_read_is_a_hit(self):
        class Broken(OneFile):
            def read(self, _path):
                raise OSError("unreadable")

        hits, plugins = jobs.ini_check(*jobs.ini(Broken("pytest.ini", "")))
        self.assertTrue(hits and hits[0].startswith("pytest.ini: cannot be read:"), hits)
        self.assertEqual(plugins, [])

    def test_control_plain_newline_config_parses(self):
        hits, plugins = ini("pytest.ini", "[pytest]\npythonpath = src lib/./x\naddopts = -q -p myplugin\n")
        self.assertEqual((hits, plugins), ([], ["myplugin"]))
        self.assertEqual(ini("setup.cfg", "[metadata]\nname = x\naddopts = -o x\n"), ([], []))


@NEEDS
class Item1Jobs(Rig):
    def test_abnormal_separator_ini_is_a_fail_not_a_pass(self):
        self.project(files={"pytest.ini": "[pytest]\rpythonpath = src ../outside\raddopts = -p evil.plug\r"})
        found = self.run_one("task", "T-0001")
        self.assertEqual(found["outcome"], "fail")
        self.assertTrue(any("pythonpath" in r for r in found["reasons"]), found["reasons"])
        self.assertIn("pytest.ini: addopts -p evil.plug", found["result_files"])

    def test_control_newline_ini_with_local_plugin_passes(self):
        self.project(files={"pytest.ini": "[pytest]\npythonpath = src\naddopts = -p myplug\n", "myplug.py": ""})
        found = self.run_one("task", "T-0001")
        self.assertEqual(found["outcome"], "pass", found["reasons"])
        self.assertIn("pytest.ini: addopts -p myplug", found["result_files"])


class Item2Runs(unittest.TestCase):
    """VB-05: a run whose test call never executed is error (L1's E07 rule); skipped/xfail stay as they were."""

    def test_word_a_run_without_a_call_is_error(self):
        self.assertEqual(jobs.word({"outcome": "passed", "ran": False}), "error")
        self.assertEqual(jobs.word({"outcome": "passed"}), "error")
        self.assertEqual(jobs.word(None), "error")

    def test_control_executed_failed_skipped_and_xfail_unchanged(self):
        self.assertEqual(jobs.word({"outcome": "passed", "ran": True}), "passed")
        self.assertEqual(jobs.word({"outcome": "failed", "ran": True}), "failed")
        self.assertEqual(jobs.word({"outcome": "failed", "ran": False}), "failed")
        self.assertEqual(jobs.word({"outcome": "skipped", "ran": True}), "skipped")
        self.assertEqual(jobs.word({"outcome": "skipped", "ran": False}), "skipped")
        self.assertEqual(jobs.word({"outcome": "skipped", "xfail": True, "ran": True}), "xfailed")
        self.assertEqual(jobs.word({"outcome": "passed", "xfail": True, "ran": True}), "xpassed")
        self.assertEqual(jobs.word({"outcome": "bogus", "ran": True}), "error")

    def report(self, token_runs, others=()):
        result = {
            "by_token": {"SC_0001": {"nodeid": "tests/test_a.py::test_a", "nodeids": [], "error": None}},
            "results": {"SC_0001": {"first": ""}},
            "rounds": {"SC_0001": list(token_runs)}, "collected": {}, "findings": []}
        for key, runs, outcome in others:
            result["results"][key] = {"outcome": outcome}
            result["rounds"][key] = list(runs)
        return jobs.report(result, {"SC_0001": 1})

    def test_report_tokenized_and_others_without_a_call_are_error(self):
        run = {"outcome": "passed", "ran": False, "xfail": False, "exc": None}
        out, others = self.report([run], [("tests/test_u.py::test_u", [run], "passed")])
        self.assertEqual(out["SC_0001"]["runs"], ["error"])
        self.assertEqual(others, {"tests/test_u.py::test_u": "error"})

    def test_control_report_executed_passed_and_skipped_untokenized(self):
        done = {"outcome": "passed", "ran": True, "xfail": False, "exc": None}
        skip = {"outcome": "skipped", "ran": False, "xfail": False, "exc": None}
        out, others = self.report([done], [("tests/test_u.py::test_u", [done], "passed"),
                                           ("tests/test_v.py::test_v", [skip], "passed")])
        self.assertEqual(out["SC_0001"]["runs"], ["passed"])
        self.assertEqual(others, {"tests/test_u.py::test_u": "passed", "tests/test_v.py::test_v": "passed"})


@NEEDS
class Item2Jobs(Rig):
    def test_setup_only_does_not_pass_task_or_suite(self):
        head = self.project(files={"pytest.ini": "[pytest]\npythonpath = src\naddopts = --setup-only\n",
                                   "tests/test_misc.py": "def test_plain():\n    pass\n"})
        task = self.run_one("task", "T-0001")
        self.assertEqual(task["outcome"], "fail")
        self.assertEqual(task["tokens"]["SC_0001"]["result"], "failed")
        self.assertEqual(task["tokens"]["SC_0001"]["runs"], ["error"] * 3)
        suite = self.run_one("suite")
        self.assertEqual(suite["outcome"], "ran")
        self.assertFalse(suite["others_ok"])
        self.assertEqual(suite["tokens"]["SC_0001"]["runs"], ["error"] * 3)
        self.assertEqual(suite["tokens"]["SC_0002"]["runs"], ["error"] * 3)
        self.assertTrue(any("untokenized tests/test_misc.py::test_plain: error" in r for r in suite["reasons"]),
                        suite["reasons"])
        audit = self.run_one("audit", "-", head)
        self.assertEqual((audit["tasks"]["T-0001"]["verdict"], audit["delivery"]["verdict"]), ("fail", "fail"))

    def test_setup_plan_and_args_file_do_not_pass(self):
        self.project(files={"pytest.ini": "[pytest]\npythonpath = src\naddopts = --setup-plan\n"})
        found = self.run_one("task", "T-0001")
        self.assertEqual(found["outcome"], "fail")
        self.assertEqual(found["tokens"]["SC_0001"]["runs"], ["error"] * 3)
        self.commit({"pytest.ini": "[pytest]\npythonpath = src\naddopts = @setup.args\n",
                     "setup.args": "--setup-only\n"})
        found = self.run_one("task", "T-0001")
        self.assertEqual(found["outcome"], "fail")
        self.assertEqual(found["tokens"]["SC_0001"]["runs"], ["error"] * 3)

    def test_control_without_setup_options_passes(self):
        self.project()
        found = self.run_one("task", "T-0001")
        self.assertEqual(found["outcome"], "pass")
        self.assertEqual(found["tokens"]["SC_0001"]["runs"], ["passed"] * 3)


class Item3Put(unittest.TestCase):
    """VB-04: the planted-file hint only when the name already exists (EEXIST)."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="ordexa-put-"))
        self.addCleanup(shutil.rmtree, str(self.folder), True)

    def test_missing_directory_reports_only_the_create_failure(self):
        missing = self.folder / "absent"
        with self.assertRaises(OSError) as caught:
            protocol.put(str(missing), "x.json", b"{}")
        exc = caught.exception
        self.assertEqual(exc.errno, errno.ENOENT)
        self.assertIsInstance(exc, FileNotFoundError)
        self.assertIn("cannot create", str(exc))
        for phrase in ("file or link", "may already be there", "nothing was written through it"):
            self.assertNotIn(phrase, str(exc))
        self.assertFalse(missing.exists())

    def test_existing_part_file_or_link_keeps_the_hint(self):
        (self.folder / "a.json.part").write_text("THERE\n", "utf-8")
        victim = self.folder / "victim"
        victim.write_text("ORIGINAL\n", "utf-8")
        os.symlink(str(victim), str(self.folder / "b.json.part"))
        for name in ("a.json", "b.json"):
            with self.assertRaises(OSError) as caught:
                protocol.put(str(self.folder), name, b"{}")
            self.assertEqual(caught.exception.errno, errno.EEXIST)
            self.assertIn("a file or link of that name may already be there", str(caught.exception))
            self.assertIn("nothing was written through it", str(caught.exception))
        self.assertEqual((self.folder / "a.json.part").read_text("utf-8"), "THERE\n")
        self.assertEqual(victim.read_text("utf-8"), "ORIGINAL\n")
        self.assertFalse((self.folder / "a.json").exists() or (self.folder / "b.json").exists())


if __name__ == "__main__":
    unittest.main()
