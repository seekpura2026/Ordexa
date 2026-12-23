"""P2d-1b: the six fixes of the P2d-1 review (docs/design/P2d.md v4 §10.1). One regression and one control per item;
end-to-end cases use the single-user harness of test_p2d1 and need ``ORDEXA_TEST_PYTHON``."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from test_p2d1 import NEEDS, Rig, git

from ordexa import evidence
from ordexa.verifier import install, job as jobs, protocol, status

ROW = "100644 blob {}\t{}"
R3 = ["passed"] * 3


class Item1Key(unittest.TestCase):
    """VT-01: a path holding a newline and a forged row no longer gives two trees one key."""

    def test_forged_row_in_a_path_changes_the_key(self):
        pad, real = "1" * 40, "2" * 40
        two = [ROW.format(pad, ".pad"), ROW.format(real, "tests/test_b.py")]
        one = [ROW.format(pad, ".pad\n" + ROW.format(real, "tests/test_b.py"))]
        encode = lambda rows: "".join(r + "\0" for r in rows).encode()  # noqa: E731
        self.assertNotEqual(protocol.key_of(encode(two)), protocol.key_of(encode(one)))

    def test_control_same_rows_same_key(self):
        rows = [ROW.format("1" * 40, "a.py"), ROW.format("2" * 40, "b\nc.py"), ROW.format("3" * 40, ".ordexa/x")]
        same = list(reversed(rows[:2])) + [ROW.format("4" * 40, "HANDOFF.md")]
        encode = lambda rows: "".join(r + "\0" for r in rows).encode()  # noqa: E731
        self.assertEqual(protocol.key_of(encode(rows)), protocol.key_of(encode(same)))


class Item2Checkout(unittest.TestCase):
    """VT-07: the L2 checkout leaves out what the key leaves out; L1's extraction keeps everything."""

    def test_extract_leave_out_and_l1_unchanged(self):
        repo = Path(tempfile.mkdtemp(prefix="ordexa-x-"))
        self.addCleanup(shutil.rmtree, str(repo), True)
        for rel in (".ordexa/t/test_x.py", ".ordexa/config.json", "HANDOFF.md", "plan/DELIVERY.md", "plan/other.md",
                    "src/a.py"):
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text("x\n", "utf-8")
        git(repo, "init", "-q")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "x")
        head = git(repo, "rev-parse", "HEAD")
        files = lambda top: sorted(os.path.relpath(os.path.join(d, f), top) for d, _s, fs in os.walk(top)  # noqa
                                   for f in fs)
        l1, l2 = (Path(tempfile.mkdtemp(prefix="ordexa-x-")) for _ in range(2))
        for folder in (l1, l2):
            self.addCleanup(shutil.rmtree, str(folder), True)
        evidence.extract(repo, head, l1)
        evidence.extract(repo, head, l2, protocol.left_out)
        self.assertEqual(files(str(l1)), [".ordexa/config.json", ".ordexa/t/test_x.py", "HANDOFF.md",
                                          "plan/DELIVERY.md", "plan/other.md", "src/a.py"],
                         "L1 keeps extracting everything")
        self.assertEqual(files(str(l2)), ["plan/other.md", "src/a.py"])


@NEEDS
class Item2Jobs(Rig):
    def test_tests_under_ordexa_and_handoff_are_not_in_the_run(self):
        self.project(files={"pytest.ini": "[pytest]\npythonpath = src\ntestpaths = tests .ordexa/t\n",
                            "tests/test_sample.py": "def test_fails__SC_0002():\n    pass\n",
                            ".ordexa/t/test_tok.py": "def test_adds__SC_0001():\n    pass\n"})
        found = self.run_one("task", "T-0001")
        self.assertEqual((found["outcome"], found["tokens"]["SC_0001"]["result"]), ("fail", "missing"))
        self.commit({"HANDOFF.md": "ok\n", "tests/test_sample.py": "import os\n\n\ndef test_adds__SC_0001():\n"
                     "    assert os.path.isfile('HANDOFF.md')\n"})
        self.assertEqual(self.run_one("task", "T-0001")["outcome"], "fail")

    def test_control_other_files_are_in_the_run(self):
        self.project(files={"data.txt": "ok\n", "tests/test_sample.py": "import os\n\n\ndef test_adds__SC_0001():\n"
                            "    assert open('data.txt').read() == 'ok\\n'\n"})
        self.assertEqual(self.run_one("task", "T-0001")["outcome"], "pass")


class Item3Runs(unittest.TestCase):
    """VT-04: passed for D needs D's required runs."""

    FACT = {"ancestor": True, "tree": "t", "position": 0}

    def st(self, runs, result="passed", kind="task"):
        return {"id": "s", "kind": kind, "name": "T-0001" if kind == "task" else "-", "commit": "c", "tree": "t",
                "key": "K", "outcome": "pass" if kind == "task" else "ran", "time": 1, "others_ok": True,
                "tokens": {"SC_0001": {"result": result, "runs": runs}}}

    def test_three_runs_do_not_pass_where_d_asks_for_25(self):
        task = status.task_verdict("T-0001", {"SC_0001": 25}, [self.st(R3)], {"s": self.FACT}, "K")
        self.assertEqual(task["verdict"], "pending")
        out = status.delivery_verdict({"SC_0001": 25}, [self.st(R3, kind="suite")], {"s": self.FACT}, "K")
        self.assertEqual((out["verdict"], out["missing"]), ("pending", ["SC_0001"]))

    def test_control_enough_runs_pass_and_fails_count_at_any_number(self):
        self.assertEqual(status.task_verdict("T-0001", {"SC_0001": 25}, [self.st(["passed"] * 25)],
                                             {"s": self.FACT}, "K")["verdict"], "pass")
        self.assertEqual(status.task_verdict("T-0001", {"SC_0001": 25}, [self.st(["failed"], "failed", "suite")],
                                             {"s": self.FACT}, "K")["verdict"], "fail")
        self.assertEqual(status.delivery_verdict({"SC_0001": 3}, [self.st(R3, kind="suite")], {"s": self.FACT},
                                                 "K")["verdict"], "pass")


@NEEDS
class Item3Jobs(Rig):
    def test_audit_uses_the_runs_d_requires(self):
        head = self.project()
        self.assertEqual(self.run_one("task", "T-0001", head)["outcome"], "pass")
        self.assertEqual(self.run_one("audit", "-", head)["tasks"]["T-0001"]["verdict"], "pass", "control")
        more = self.commit({".ordexa/ledger/project/scenario.jsonl":
                            '{"id":"SC-0001","token":"SC_0001","requirement":"R-0001","repeat":5}\n'
                            '{"id":"SC-0002","token":"SC_0002","requirement":"R-0001"}\n'})
        self.assertEqual(self.run_one("audit", "-", more)["tasks"]["T-0001"]["verdict"], "pending")
        rerun = self.run_one("task", "T-0001", more)
        self.assertEqual(rerun["tokens"]["SC_0001"]["runs"], ["passed"] * 5)
        self.assertEqual(self.run_one("audit", "-", more)["tasks"]["T-0001"]["verdict"], "pass")


@NEEDS
class Item4Drop(Rig):
    """X39, VT-05: drop by (kind, name, commit), not by key."""

    def test_a_ledger_only_change_and_a_none_do_not_lock_the_key(self):
        head = self.project(files={".ordexa/ledger/project/task.jsonl": '{"id":"T-0001","scenarios":[]}\n'})
        self.assertEqual(self.run_one("task", "T-0001", head)["outcome"], "none")
        back = self.commit({".ordexa/ledger/project/task.jsonl": '{"id":"T-0001","scenarios":["SC-0001"]}\n'})
        self.assertEqual(self.run_one("task", "T-0001", back)["outcome"], "pass")
        self.assertEqual(self.run_one("suite", "-", head)["outcome"], "none")
        self.assertEqual(self.run_one("suite", "-", back)["outcome"], "ran")

    def test_control_same_commit_is_dropped(self):
        head = self.project()
        self.run_one("task", "T-0001", head)
        again = self.queue("task", "T-0001", head)
        self.drain()
        self.assertFalse((self.p.results / (again + ".json")).exists())


class FakeTree:
    def __init__(self, modes):
        self.modes = modes


class Item5Ini(unittest.TestCase):
    """X37, VT-02: a case variant, a link or a non-regular entry with a config name is a hit."""

    def test_hidden_configs_are_found(self):
        modes = {"PYTEST.INI": "100644", "tox.ini": "120000", "setup.cfg": "160000", "Pyproject.toml/x": "100644",
                 "src/PYTEST.INI": "100644"}
        self.assertEqual(jobs.hidden_ini(FakeTree(modes)), ["PYTEST.INI", "Pyproject.toml/", "setup.cfg",
                                                            "tox.ini"])

    def test_control_exact_regular_configs_are_not(self):
        modes = {"pytest.ini": "100644", "tox.ini": "100755", "setup.cfg": "100644", "src/a.py": "100644"}
        self.assertEqual(jobs.hidden_ini(FakeTree(modes)), [])


@NEEDS
class Item5Jobs(Rig):
    def test_case_variant_ini_fails(self):
        install.sample(self.repo, browser=False)
        (self.repo / "pytest.ini").unlink()  # this disk ignores case: tell git the new name explicitly
        (self.repo / "PYTEST.INI").write_text("[pytest]\npythonpath = src\n", "utf-8")
        git(self.repo, "rm", "-q", "--cached", "pytest.ini")
        git(self.repo, "add", "PYTEST.INI")
        git(self.repo, "commit", "-q", "-m", "upper")
        found = self.run_one("task", "T-0001")
        self.assertEqual(found["outcome"], "fail")
        self.assertIn("PYTEST.INI", found["reasons"][0])
        self.assertIn("PYTEST.INI", found["result_files"])

    def test_linked_tox_ini_fails(self):
        install.sample(self.repo, browser=False)
        os.symlink("tox.real", str(self.repo / "tox.ini"))
        self.commit({"pytest.ini": None, "tox.real": "[pytest]\npythonpath = src\n"})
        found = self.run_one("task", "T-0001")
        self.assertEqual(found["outcome"], "fail")
        self.assertIn("tox.ini", found["result_files"])

    def test_control_exact_pytest_ini_passes(self):
        self.project()
        found = self.run_one("task", "T-0001")
        self.assertEqual((found["outcome"], found["result_files"]), ("pass", []))


class Item6Put(unittest.TestCase):
    """VT-06: put() creates <name>.part new, never through a link."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="ordexa-put-"))
        self.addCleanup(shutil.rmtree, str(self.folder), True)

    def test_a_planted_link_or_file_is_refused(self):
        victim = self.folder / "victim"
        victim.write_text("ORIGINAL\n", "utf-8")
        os.symlink(str(victim), str(self.folder / "x.json.part"))
        with self.assertRaises(OSError) as caught:
            protocol.put(str(self.folder), "x.json", b"{}")
        self.assertIn("nothing was written through it", str(caught.exception))
        (self.folder / "y.json.part").write_text("THERE\n", "utf-8")
        with self.assertRaises(OSError):
            protocol.put(str(self.folder), "y.json", b"{}")
        self.assertEqual((victim.read_text("utf-8"), (self.folder / "y.json.part").read_text("utf-8")),
                         ("ORIGINAL\n", "THERE\n"))
        self.assertFalse((self.folder / "x.json").exists() or (self.folder / "y.json").exists())

    def test_control_put_writes_and_renames(self):
        protocol.put(str(self.folder), "z.json", b'{"a":1}')
        self.assertEqual(sorted(os.listdir(str(self.folder))), ["z.json"])
        self.assertEqual((self.folder / "z.json").read_bytes(), b'{"a":1}')


if __name__ == "__main__":
    unittest.main()
