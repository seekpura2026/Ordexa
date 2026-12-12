"""Helpers for building tests: a small product project (tests/fixtures/calc) driven through the CLI.

Needs a Python with pytest in ``ORDEXA_TEST_PYTHON`` (for example a venv); without it these tests skip.
A planned template project is built once per test class and copied for each test.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import FIXTURES, ProjectCase

PYTHON = os.environ.get("ORDEXA_TEST_PYTHON")
CALC = FIXTURES / "calc"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_NOSYSTEM": "1"}
ADD_TEST = "from calc.add import add\n\n\ndef test_adds__SC_0001():\n    assert add(2, 3) == 5\n"
ADD_SRC = "def add(a, b):\n    return a + b\n"
DIV_TEST = ("import pytest\nfrom calc.div import div\n\n\ndef test_div_by_zero__SC_0002():\n"
            "    with pytest.raises(ValueError):\n        div(1, 0)\n")
DIV_SRC = "def div(a, b):\n    if b == 0:\n        raise ValueError('b is 0')\n    return a / b\n"


@unittest.skipUnless(PYTHON, "set ORDEXA_TEST_PYTHON to a Python with pytest to run the building tests")
class BuildCase(ProjectCase):
    """Each test starts from a copy of a PLANNED, committed calc project."""

    template = None

    @classmethod
    def setUpClass(cls):
        folder = Path(tempfile.mkdtemp(prefix="ordexa-template-"))
        cls.template = folder / "calc"
        maker = cls("run")
        maker.root = cls.template
        shutil.copytree(str(CALC), str(cls.template))
        maker.make_planned()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(str(cls.template.parent), True)

    def setUp(self):
        super().setUp()
        shutil.rmtree(str(self.root))
        shutil.copytree(str(self.template), str(self.root), symlinks=True)

    def git(self, *args):
        env = dict(os.environ, **GIT_ENV)
        done = subprocess.run(["git"] + list(args), cwd=str(self.root), env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def commit(self, files, message="change"):
        """Write files ({path: text}) and commit them."""
        for rel, text in files.items():
            self.write(rel, text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def make_planned(self):
        self.ordexa("init", "--python", PYTHON, expect=0)
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        lines = {b["line"]: b["id"] for b in self.blocks()}
        self.add([{"kind": "requirement", "as": "c1", "source_ids": ["C1"], "blocks": [lines[4]], "priority": "MUST",
                   "statement": "add(a, b) 返回 a 与 b 的和。"},
                  {"kind": "requirement", "as": "c2", "source_ids": ["C2"], "blocks": [lines[5]], "priority": "MUST",
                   "risk": "high", "statement": "div(a, b) 返回 a 除以 b 的商；b 为 0 时抛出 ValueError。"},
                  {"kind": "scenario", "requirement": "@c1", "title": "两数相加", "layer": "unit",
                   "given": "a=2, b=3", "when": "调用 add", "then": "返回 5"},
                  {"kind": "scenario", "requirement": "@c2", "title": "除以零抛出 ValueError", "negative": True,
                   "layer": "unit", "given": "b=0", "when": "调用 div(1, 0)", "then": "抛出 ValueError"}])
        self.ordexa("plan", "--scope", expect=0)
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.add([{"kind": "task", "as": "t1", "outcome": "加法", "scenarios": ["SC-0001"],
                   "write_scope": ["src/calc/add.py"]},
                  {"kind": "task", "outcome": "除法", "scenarios": ["SC-0002"], "write_scope": ["src/calc/div.py"],
                   "depends_on": ["@t1"], "risk": "high"}])
        self.ordexa("plan", expect=0)
        self.git("init", "-q")
        self.commit({}, "project")

    def to_red(self):
        """T-0001 begun, failing test committed, run red passed."""
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)

    def to_l1(self):
        """T-0001 through green and submit."""
        self.to_red()
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)

    def done_first(self):
        """T-0001 DONE@L1."""
        self.to_l1()
        self.ordexa("close", "T-0001", expect=0)
