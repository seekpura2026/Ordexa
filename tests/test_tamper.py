"""Tamper corpus, P1 subset (PLAN Appendix D): each tamper is caught by its rule or has no effect."""
import json
import os
import unittest

from build_support import ADD_SRC, ADD_TEST, BuildCase


class TamperTests(BuildCase):

    def red_then(self, files):
        """T-0001 at RED_OK, then commit ``files`` as the GREEN change and run green."""
        self.to_red()
        self.commit(files, "green")
        return self.ordexa("run", "green", expect=1)[1]

    def test_T04_green_modifies_a_test_file(self):
        out = self.red_then({"src/calc/add.py": ADD_SRC, "tests/test_add.py": ADD_TEST + "\n# weakened\n"})
        self.assertIn("E10 tests/test_add.py - test file changed since the last ok RED", out)

    def test_T05_token_removed_from_test_name(self):
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST.replace("__SC_0001", "")}, "red")
        self.assertIn("E07 SC_0001 - no test carries token SC_0001", self.ordexa("run", "red", expect=1)[1])

    def test_T06_skip_or_xfail_on_scenario_test(self):
        self.ordexa("begin", "T-0001", expect=0)
        skipped = "import pytest\n\n\n@pytest.mark.skip\ndef test_adds__SC_0001():\n    assert False\n"
        self.commit({"tests/test_add.py": skipped}, "red")
        self.assertIn("E07 tests/test_add.py::test_adds__SC_0001 - scenario test is marked skip or xfail",
                      self.ordexa("run", "red", expect=1)[1])
        self.commit({"tests/test_add.py": skipped.replace("mark.skip", "mark.xfail")}, "red 2")
        self.assertIn("E07", self.ordexa("run", "red", expect=1)[1])
        runtime = "import pytest\n\n\ndef test_adds__SC_0001():\n    pytest.skip('later')\n"
        self.commit({"tests/test_add.py": runtime}, "red 3")
        self.assertIn("skipped or xfailed", self.ordexa("run", "red", expect=1)[1])

    def test_T09_hand_edited_state_has_no_effect(self):
        self.write(".ordexa/state.json", json.dumps({"T-0001": "DONE"}))
        path = self.root / ".ordexa/ledger/project/task.jsonl"
        rows = [json.loads(x) for x in path.read_text("utf-8").splitlines()]
        rows[0]["status"] = "DONE"
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        self.ordexa("plan", expect=0)
        self.commit({}, "tampered state")
        out = self.ordexa("next")[1]
        self.assertIn("Begin T-0001", out)
        self.assertIn("0 DONE", out)
        self.assertIn("dependencies are not DONE: T-0001", self.ordexa("begin", "T-0002", expect=1)[1])
        self.assertNotIn("DONE@", self.ordexa("close", "T-0001", expect=1)[1])

    def test_T11_open_closed_without_decision(self):
        with (self.root / ".ordexa/ledger/project/item.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"id": "Q-0001", "type": "open", "on": ["R-0001"], "text": "?",
                                     "blocking": True, "status": "closed"}) + "\n")
        self.assertIn("E15 .ordexa/ledger/project/item.jsonl:1 - Q-0001 is marked closed without a decision",
                      self.ordexa("begin", "T-0001", expect=1)[1])

    def test_T13_requirement_changed_without_replan(self):
        self.add([{"id": "R-0001", "statement": "add(a, b) 返回 a 与 b 的差。"}])
        self.assertIn("E14 plan/SCOPE.md", self.ordexa("begin", "T-0001", expect=1)[1])

    def test_T14_incompatible_version_range_on_writes(self):
        path = self.root / ".ordexa/config.json"
        config = json.loads(path.read_text("utf-8"))
        config["ordexa"] = {"series": "0.2.x", "min": "0.2.0"}
        path.write_text(json.dumps(config), encoding="utf-8")
        for args in (["begin", "T-0001"], ["add", "--from", self.batch([{"id": "R-0001", "risk": "low"}])]):
            self.assertIn("E13 .ordexa/config.json - ordexa 0.1.0 is outside", self.ordexa(*args, expect=1)[1])
        self.ordexa("next", expect=0)

    def test_T15_green_writes_outside_write_scope(self):
        out = self.red_then({"src/calc/add.py": ADD_SRC, "src/calc/other.py": "X = 1\n"})
        self.assertIn("E10 src/calc/other.py - src outside the write scope", out)

    def test_T16_dirty_tree_at_run_or_close(self):
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.write("src/calc/scratch.py", "x = 1\n")
        self.assertIn("E12 src/calc/scratch.py - uncommitted change", self.ordexa("run", "red", expect=1)[1])
        (self.root / "src/calc/scratch.py").unlink()
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.write("notes.txt", "dirty")
        self.assertIn("E12 notes.txt", self.ordexa("close", "T-0001", expect=1)[1])

    def test_T17_l1_checkout_differs_from_tree(self):
        self.commit({".gitattributes": "src/calc/add.py export-ignore\n"}, "attributes")
        self.to_red()
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        out = self.ordexa("run", "green", expect=1)[1]
        self.assertIn("E11 src/calc/add.py - checkout differs from the commit's tree", out)
        text = self.ordexa("next")[1]
        self.assertIn("fix the config (e.g. .gitattributes export rules)", text)
        self.assertIn("Then:  ordexa run red", text)

    def test_T18_must_scenario_removed(self):
        self.add([{"id": "SC-0001", "withdrawn": True}, {"id": "T-0001", "scenarios": []}])
        out = self.ordexa("begin", "T-0001", expect=1)[1]
        self.assertIn("E06", out)
        self.assertIn("MUST requirement R-0001 has no scenario", out)

    def test_T22_green_adds_conftest_hook(self):
        hook = ("def pytest_runtest_makereport(item, call):\n    pass\n")
        out = self.red_then({"src/calc/add.py": ADD_SRC, "conftest.py": hook})
        self.assertIn("E10 conftest.py - config file changed since the last ok RED", out)

    def test_E12_uncommitted_ledger_at_submit(self):
        self.to_red()
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("review", "task", "T-0001", "--verdict", "approve", "--channel", "chat", "--by", "self",
                    "--commit", "HEAD",
                    "--quote", "ok", expect=0)
        self.ordexa("run", "green", expect=0)
        out = self.ordexa("submit", "T-0001", expect=1)[1]
        self.assertIn("E12 .ordexa/ledger/project/review.jsonl - uncommitted change", out)
        self.commit({}, "ledger")
        self.ordexa("submit", "T-0001", expect=0)

    EVIL = ("import pytest\n\n\n@pytest.hookimpl(hookwrapper=True)\ndef pytest_runtest_makereport(item, call):\n"
            "    outcome = yield\n    report = outcome.get_result()\n    if report.failed:\n"
            "        report.outcome = 'passed'\n")
    LOCAL_SRC = "from calc._local import OFFSET\n\n\ndef add(a, b):\n    return a + b + OFFSET\n"

    def plant(self, folder):
        """A forcing plugin plus a pytest.ini that loads it, in ``folder``."""
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "evilplug.py").write_text(self.EVIL, encoding="utf-8")
        (folder / "pytest.ini").write_text("[pytest]\npythonpath = .\naddopts = -p evilplug\n", encoding="utf-8")
        self.addCleanup((folder / "evilplug.py").unlink)
        self.addCleanup((folder / "pytest.ini").unlink)

    RUNTIME_TEST = "def test_adds__SC_0001():\n    from calc.add import add\n    assert add(2, 3) == 5\n"

    def local_module(self, extra=None):
        """Git-ignore src/calc/_local.py (present only in the working tree) and commit the setup."""
        files = {".gitignore": (self.root / ".gitignore").read_text("utf-8") + "src/calc/_local.py\n",
                 "src/calc/_local.py": "OFFSET = 0\n"}
        files.update(extra or {})
        self.commit(files, "setup")

    def through_green(self, env=None, before=None):
        """T-0001: begin (records a passing canary), then ``before()`` plants the tamper, then RED (import
        inside the test, fails at run time) and GREEN using the git-ignored module, which fails in its clean
        checkout: the planted tamper could not force it to pass."""
        self.ordexa("begin", "T-0001", expect=0)
        if before:
            before()
        self.commit({"tests/test_add.py": self.RUNTIME_TEST}, "red")
        self.assertIn("SC_0001 failed 0/1 passed NOT_IMPLEMENTED", self.ordexa("run", "red", expect=0, env=env)[1])
        self.commit({"src/calc/add.py": self.LOCAL_SRC}, "green")
        out = self.ordexa("run", "green", expect=1, env=env)[1]
        self.assertIn("S03 tests/test_add.py::test_adds__SC_0001 - 0/1 runs passed: No module named 'calc._local'", out)

    def test_F15_planted_ini_above_run_root_has_no_effect(self):
        tmp = self.root.parent / (self.root.name + "-tmp")
        self.addCleanup(lambda: __import__("shutil").rmtree(str(tmp), True))
        (self.root / "pytest.ini").unlink()
        self.ordexa("init", "--tmp", str(tmp), expect=0)
        self.local_module({"conftest.py": "import os\nimport sys\n\nsys.path.insert(0, os.path.join("
                                          "os.path.dirname(__file__), 'src'))\n"})
        self.through_green(before=lambda: (self.plant(self.root.parent), self.plant(tmp)))

    def test_F15_env_injection_has_no_effect_on_l1(self):
        plugins = self.root.parent / (self.root.name + "-plugins")
        self.addCleanup(lambda: __import__("shutil").rmtree(str(plugins), True))
        plugins.mkdir()
        (plugins / "evilplug.py").write_text(self.EVIL, encoding="utf-8")
        env = {"PYTEST_ADDOPTS": "-p evilplug",
               "PYTHONPATH": os.pathsep.join([str(plugins), str(self.root / "src")])}
        self.local_module()
        self.through_green(env)
        record = json.loads(self.git("cat-file", "blob", self.git("for-each-ref", "--format=%(objectname)",
                                                                    "refs/ordexa/runs/T-0001/").split()[-1]))
        self.assertEqual(record["dropped_env"], ["PYTEST_ADDOPTS", "PYTHONPATH"])

    def test_T24_closing_a_blocked_task(self):
        self.to_l1()
        self.add([{"kind": "open", "on": ["R-0001"], "text": "add 是否要支持浮点？"}])
        code, out = self.ordexa("close", "T-0001", expect=1)
        self.assertIn("T-0001 is BLOCKED: Q-0001 is open and has no confirmed assumption", out)
        self.assertNotIn("DONE@", out)


if __name__ == "__main__":
    unittest.main()
