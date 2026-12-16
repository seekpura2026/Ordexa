"""The construction loop end to end on the calc fixture: begin, red, green, submit, review, close, next."""
import json
import os
import unittest

from build_support import ADD_SRC, ADD_TEST, DIV_SRC, DIV_TEST, BuildCase


class BuildTests(BuildCase):

    def test_D05_full_loop_two_tasks(self):
        self.assertIn("Begin T-0001", self.ordexa("next")[1])
        self.ordexa("begin", "T-0001", expect=0)
        self.assertIn("one failing test per scenario token: SC_0001", self.ordexa("next")[1])
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        code, out = self.ordexa("run", "red", expect=0)
        self.assertIn("SC_0001 error 0/0 passed NOT_IMPLEMENTED", out)
        self.assertIn("ordexa run green", self.ordexa("next")[1])
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.assertIn("SC_0001 passed 1/1 passed", self.ordexa("run", "green", expect=0)[1])
        self.assertIn("ordexa submit T-0001", self.ordexa("next")[1])
        self.assertIn("L1（自验证）", self.ordexa("submit", "T-0001", expect=0)[1])
        self.assertIn("ordexa close T-0001", self.ordexa("next")[1])
        self.assertIn("DONE@L1（自验证）", self.ordexa("close", "T-0001", expect=0)[1])
        self.assertIn("Begin T-0002", self.ordexa("next")[1])
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red 2")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.assertIn("SC_0002 passed 3/3 passed", self.ordexa("run", "green", expect=0)[1], "repeat 3 (high risk)")
        self.ordexa("submit", "T-0002", expect=0)
        self.assertIn("ordexa review task T-0002", self.ordexa("next")[1])
        self.ordexa("review", "task", "T-0002", "--verdict", "approve", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD",
                    "--quote", "看过了，可以", expect=0)
        self.assertIn("Commit everything first (E12), then: ordexa close T-0002", self.ordexa("next")[1])
        self.assertIn("E12 .ordexa/ledger/project/review.jsonl", self.ordexa("close", "T-0002", expect=1)[1])
        self.commit({}, "review")
        self.ordexa("close", "T-0002", expect=0)
        self.assertIn("Rerun M1: every collected test", self.ordexa("next")[1])  # P2c-1: the milestone first
        out = self.finish_milestones()
        self.assertIn("State: DONE", out)
        self.assertIn("Everything is done (delivery documents arrive in P2c-2)", out)
        outside = [x for x in self.git("status", "--porcelain").splitlines() if not x[3:].startswith(".ordexa/")]
        self.assertEqual(outside, [], "evidence never touches the worktree")
        refs = self.git("for-each-ref", "refs/ordexa/runs/T-0001/").splitlines()
        self.assertEqual(len(refs), 5)
        record = json.loads(self.git("cat-file", "blob", refs[1].split()[0]))
        self.assertEqual(record["phase"], "red")
        self.assertIn("SC_0001", record["collected"])
        review = [json.loads(x) for x in (self.root / ".ordexa/ledger/project/review.jsonl").read_text("utf-8")
                  .splitlines()][-1]
        self.assertEqual((review["source"], review["verified"]), ("fresh-session (self-reported)", False))

    def test_D05_red_assertion_failure_accepted(self):
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": "def test_adds__SC_0001():\n    assert 2 + 3 == 6\n"}, "red")
        self.assertIn("SC_0001 failed 0/1 passed ASSERTION", self.ordexa("run", "red", expect=0)[1])

    def test_F13_red_test_without_assertion_rejected(self):
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": "from calc.add import add\n\n\ndef test_adds__SC_0001():\n    add\n"}, "red")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("E09 tests/test_add.py::test_adds__SC_0001 - test body has no assert", out)
        helper = ("import pytest\nfrom calc.add import add\n\n\ndef check(x):\n    assert x\n\n\n"
                  "def test_adds__SC_0001():\n    with pytest.raises(TypeError):\n        add()\n")
        self.commit({"tests/test_add.py": helper}, "red 2")
        self.ordexa("run", "red", expect=0)

    def test_F15_tmp_folder_from_config(self):
        self.ordexa("init", "--tmp", ".ordexa-tmp", expect=0)
        self.assertIn(".ordexa-tmp/", (self.root / ".gitignore").read_text("utf-8"))
        self.assertIn("tmp     {}".format(self.root / ".ordexa-tmp"), self.ordexa("doctor", expect=0)[1])
        self.ordexa("plan", "--check", expect=0)
        self.commit({}, "tmp")
        self.to_red()
        self.assertEqual(list((self.root / ".ordexa-tmp").iterdir()), [], "temp files are cleaned up")
        self.assertIn("evidence", self.ordexa("help", "evidence")[1])
        self.assertIn("--rootdir", self.ordexa("help", "evidence")[1])

    def test_E08_red_commit_with_src(self):
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST, "src/calc/add.py": "def add(a, b):\n    return 0\n"}, "red")
        self.assertIn("E08 src/calc/add.py - src changed since the last run", self.ordexa("run", "red", expect=1)[1])

    def test_D05_missing_dependency_red_rejected(self):
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": "import not_installed_pkg_xyz\n\n\ndef test_adds__SC_0001():\n"
                                          "    assert False\n"}, "red")
        code, out = self.ordexa("run", "red", expect=1)
        self.assertIn("E09", out)
        self.assertIn("MISSING_DEPENDENCY", out)
        self.assertIn("Last red failed: E09", self.ordexa("next")[1])

    def test_D05_red_passing_test_rejected(self):
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": "def test_adds__SC_0001():\n    assert True\n"}, "red")
        self.assertIn("passed on HEAD and no counterexample beat it", self.ordexa("run", "red", expect=1)[1])

    def test_D05_marker_token_and_unknown_token(self):
        self.ordexa("begin", "T-0001", expect=0)
        text = ("import pytest\nfrom calc.add import add\n\n\n@pytest.mark.sc('SC-0001')\ndef test_adds():\n"
                "    assert add(1, 1) == 2\n\n\ndef test_other__SC_0999():\n    assert False\n")
        self.commit({"tests/test_add.py": text}, "red")
        self.ordexa("run", "red", expect=0)
        refs = self.git("for-each-ref", "refs/ordexa/runs/T-0001/").splitlines()
        record = json.loads(self.git("cat-file", "blob", refs[-1].split()[0]))
        self.assertEqual(record["unknown_tokens"], ["SC_0999"])

    def test_D05_canary_failure_refuses_run(self):
        if os.name == "nt":
            self.skipTest("the fake interpreter is a POSIX shell script")
        fake = self.root.parent / (self.root.name + "-fakepy")
        fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake.chmod(0o755)
        self.addCleanup(fake.unlink)
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        path = self.root / ".ordexa" / "config.json"
        config = json.loads(path.read_text("utf-8"))
        config["python"] = str(fake)
        path.write_text(json.dumps(config), encoding="utf-8")
        self.ordexa("plan", expect=0)
        code, out = self.ordexa("run", "red", expect=1)
        self.assertIn("D01", out)
        code, out = self.ordexa("doctor", expect=1)
        self.assertIn("canary  D01 FAILED", out)

    def test_E16_high_risk_close_needs_approving_review(self):
        self.done_first()
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        code, out = self.ordexa("close", "T-0002", expect=1)
        self.assertIn("E16", out)
        self.ordexa("submit", "T-0002", expect=0)
        self.assertIn("missing: an approval with --by fresh-session", self.ordexa("close", "T-0002", expect=1)[1])
        self.ordexa("review", "task", "T-0002", "--verdict", "reject", "--channel", "chat", "--by", "self",
                    "--commit", "HEAD",
                    "--quote", "不行", expect=0)
        self.commit({}, "review")
        self.assertIn("E16", self.ordexa("close", "T-0002", expect=1)[1])
        self.ordexa("next")
        self.ordexa("review", "task", "T-0002", "--verdict", "approve", "--channel", "document",
                    "--by", "fresh-session", "--commit", "HEAD",
                    "--quote", "可以", expect=0)
        self.commit({}, "review")
        self.ordexa("close", "T-0002", expect=0)

    def test_E23_close_reruns_done_scenarios(self):
        self.done_first()
        self.add([{"id": "T-0002", "write_scope": ["src/calc/"]}])
        self.ordexa("plan", expect=0)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "ledger")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC, "src/calc/add.py": "def add(a, b):\n    return a - b\n"}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.ordexa("next")
        self.ordexa("review", "task", "T-0002", "--verdict", "approve", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD",
                    "--quote", "ok", expect=0)
        self.commit({}, "review")
        code, out = self.ordexa("close", "T-0002", expect=1)
        self.assertIn("E23 tests/test_add.py::test_adds__SC_0001 - regression", out)

    def test_D04_one_task_at_a_time_and_dependencies(self):
        code, out = self.ordexa("begin", "T-0002", expect=1)
        self.assertIn("dependencies are not DONE: T-0001", out)
        self.ordexa("begin", "T-0001", expect=0)
        self.assertIn("in progress", self.ordexa("begin", "T-0002", expect=1)[1])

    def test_D09_init_adds_refspecs_and_doctor_warns(self):
        self.git("remote", "add", "origin", str(self.root.parent / "nowhere.git"))
        self.assertIn("refspec WARNING remote origin", self.ordexa("doctor")[1])
        self.ordexa("init", expect=0)
        self.assertIn("refs/ordexa/*", self.git("config", "--get-all", "remote.origin.push"))
        self.assertIn("HEAD", self.git("config", "--get-all", "remote.origin.push"))
        self.assertIn("+refs/ordexa/*:refs/ordexa/*", self.git("config", "--get-all", "remote.origin.fetch"))
        self.assertNotIn("refspec WARNING", self.ordexa("doctor")[1])


if __name__ == "__main__":
    unittest.main()
