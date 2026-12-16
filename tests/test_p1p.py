"""P1p regressions: the small fixes of the path-probe period (PLAN v4.8): C1, C2, H5-01, H5-02, H5-03."""
import os
import unittest

from state_support import ADD_SRC, ADD_TEST, Path, StateCase

MODULE = "import pytest\nfrom calc.add import add\n\nTOL = 1e-9\n\n\ndef test_adds__SC_0001():\n" \
         "    assert abs(add(2, 3) - 5) < TOL\n"
PATCH = "\n\nfrom unittest import mock\n\n_p = mock.patch.dict(globals(), {'TOL': 10})\n"


class P1pTests(StateCase):

    def rescope(self):
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "scope change")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def test_C1_code_outside_the_project_is_kept_by_name(self):
        for mode, added in (("xunit", PATCH + "setup_module = _p.start\nteardown_module = _p.stop\n"),
                            ("autouse", PATCH + "loosen = pytest.fixture(autouse=True)(_p.start)\n")):
            self.use("ACTIVE")
            self.commit({"tests/test_add.py": MODULE}, "red")
            self.ordexa("run", "red", expect=0)
            self.commit({"src/calc/add.py": ADD_SRC}, "green")
            self.ordexa("run", "green", expect=0)
            self.commit({"tests/test_add.py": MODULE + added}, "rework")
            code, out = self.ordexa("run", "red")
            self.assertEqual(code, 1, mode)
            self.assertIn("now runs", out, mode)
            self.assertIn(self.follow(out), ("ok", "wait"), mode)

    def test_C2_both_ways_out_when_the_guessed_home_is_in_scope(self):
        self.use("TODO")
        self.add([{"id": "T-0001", "write_scope": ["src/"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "a wide scope")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": "import yaml\n" + ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        out = self.ordexa("run", "green", expect=1)[1]
        self.assertIn("if yaml is project code to write, implement it in src/yaml.py, commit, run green", out)
        self.assertIn("if it is a package to install, it is not installed in", out)
        text = self.ordexa("next")[1]
        self.assertIn("or wait for the owner (a package to install)", text)
        self.assertEqual(self.follow(text), "wait")
        self.commit({"src/yaml.py": "X = 1\n"}, "the settings mode: the module is project code")
        self.assertIn("GREEN_OK", self.ordexa("run", "green", expect=0)[1])

    def rejected(self):
        self.use("TODO")
        self.ordexa("review", "task", "T-0001", "--verdict", "reject", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD", "--quote", "负数没测", expect=0)
        self.commit({}, "rejected")

    def test_H5_01_the_freeze_says_how_it_lifts(self):
        self.rejected()
        out = self.add([{"id": "T-0001", "scenarios": []}], expect=1)[1]
        self.assertIn("it lifts when a counting approval answers RV-0002: finish the task to its review, "
                      "`ordexa next`, then add the same batch again", out)
        self.assertIn("fix: A frozen task (an open review obligation, or a hold) keeps its scenarios", out)
        self.assertIn(self.follow(out), ("ok", "wait"))
        self.assertIn("An open rejection or test change freezes", self.ordexa("help", "plan")[1])

    def should_scenario(self):
        """A SHOULD requirement R-0003 with SC-0003, held by T-0001."""
        self.write("PRD.md", (self.root / "PRD.md").read_text("utf-8") + "- SHOULD C3：add 也接受小数。\n")
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        block = next(b["id"] for b in self.blocks() if "小数" in b["text"])
        self.add([{"kind": "requirement", "as": "r", "priority": "SHOULD", "blocks": [block],
                   "statement": "add 也接受小数。"},
                  {"kind": "scenario", "as": "s", "requirement": "@r", "title": "小数相加", "layer": "unit",
                   "given": "a=0.5, b=0.5", "when": "add", "then": "1.0"},
                  {"id": "T-0001", "scenarios": ["SC-0001", "@s"]}])
        self.rescope()

    def defer(self):
        return [{"kind": "decision", "on": ["R-0003"], "channel": "chat", "quote": "小数这期先不做", "text": "暂缓"},
                {"id": "R-0003", "deferred": "负责人：暂缓"}, {"id": "SC-0003", "withdrawn": True},
                {"id": "T-0001", "scenarios": ["SC-0001"], "replan": "小数暂缓"}]

    def test_H5_02_a_deferral_counts_like_a_withdrawal(self):
        self.use("TODO")
        self.should_scenario()
        self.ordexa("review", "task", "T-0001", "--verdict", "reject", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD", "--quote", "负数没测", expect=0)
        self.commit({}, "rejected")
        self.add(self.defer())  # (a) under a freeze
        self.use("TODO")
        self.should_scenario()
        self.add([{"kind": "decision", "class": "process", "task": "T-0001", "hold": True, "channel": "chat",
                   "text": "pause", "quote": "先停一下"}])
        self.add(self.defer())  # under a hold
        out = self.add([{"id": "SC-0001", "withdrawn": True}], expect=1)[1]
        self.assertIn("except withdrawing or deferring it with its requirement", out, "a scenario alone: still I02")

    def test_H5_03_help_rework(self):
        self.use("TODO")
        text = self.ordexa("help", "rework")[1]
        self.assertIn("Moving a fixture unchanged into conftest.py changes what its tests resolve to", text)
        self.assertNotIn("never pulled into the set", text)

    # Path probes, batch 1

    def test_PF01_PF02_a_symlinked_temp_folder_and_config_tmp(self):
        self.use("TODO")
        import tempfile
        base = Path(tempfile.mkdtemp(prefix="pf01-", dir=str(self.root.parent)))  # unique: no leftover can block it
        real, link = base / "real-tmp", base / "link-tmp"
        real.mkdir()
        os.symlink(str(real), str(link))
        out = self.ordexa("doctor", env={"TMPDIR": str(link)})[1]  # PF-01: no config tmp, a symlinked TMPDIR
        self.assertIn("tmp     {} (the system temp folder".format(os.path.realpath(str(link))), out)
        self.assertIn("canary  ok", out)
        self.ordexa("init", "--tmp", str(link), expect=0)
        self.commit({}, "config tmp")
        out = self.ordexa("doctor", env={"TMPDIR": str(self.root.parent)})[1]  # PF-02: config tmp wins over TMPDIR
        self.assertIn("tmp     {} (config tmp".format(os.path.realpath(str(link))), out)
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("DONE", self.ordexa("close", "T-0001", expect=0)[1])

    def test_PF03_to_PF07_small(self):
        self.use("TODO")
        self.assertIn("A canary reported as `::test_canary`", self.ordexa("help", "failures")[1])
        self.assertIn("risk (low/normal/high)", self.ordexa("help", "ledger")[1])
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数？"},
                  {"kind": "assumption", "covers": "Q-0001", "text": "照常相加"}])
        self.rescope()
        page = (self.root / "plan/SCOPE.md").read_text("utf-8")
        self.assertIn("| R-0001 | C1 | MUST | normal（默认） |", page, "PF-05: a default is marked")
        self.assertIn("| R-0002 | C2 | MUST | high |", page, "a judgement is not")
        card = (self.root / "plan/tasks/T-0001.md").read_text("utf-8")
        self.assertRegex(card, r"A-0001（RV-\d+ 已确认）: 照常相加", "PF-07")

    # Path probes, batch 2

    def test_F2_the_package_holds_tests_committed_before_begin(self):
        self.use("TODO")
        self.add([{"id": "R-0001", "risk": "high"}])
        self.rescope()
        self.commit({"tests/test_add.py": ADD_TEST}, "tests before begin")
        self.ordexa("begin", "T-0001", expect=0)
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("needs a review", self.ordexa("next")[1])
        package = (self.root / ".ordexa/local/review/T-0001.md").read_text("utf-8")
        self.assertIn("## Test file tests/test_add.py at the L1 commit (not in the diff)", package)
        self.assertIn("def test_adds__SC_0001", package)

    def test_F1_F3_F4_K1_help(self):
        self.use("TODO")
        self.assertIn("scenarios added, withdrawn or retitled", self.ordexa("help", "start")[1])
        scope = self.ordexa("help", "scope")[1]
        self.assertIn("a scenario added, withdrawn or retitled", scope)
        self.assertIn("also correct your own wording that their decision makes wrong", scope)
        self.assertIn("Scenarios a reviewer asks for need", self.ordexa("help", "rework")[1])
        self.assertIn("dropping (any priority): withdraw it", self.ordexa("help", "open")[1])
        self.assertIn("::test_canary: the temp folder is the cause", self.ordexa("help", "D01")[1])


if __name__ == "__main__":
    unittest.main()
