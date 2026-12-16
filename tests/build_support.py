"""Helpers for building tests: a small product project (tests/fixtures/calc) driven through the CLI.

Needs a Python with pytest in ``ORDEXA_TEST_PYTHON`` (for example a venv); without it these tests skip.
A planned template project is built once per test class and copied for each test.
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from support import FIXTURES, ProjectCase

PYTHON = os.environ.get("ORDEXA_TEST_PYTHON")
CALC = FIXTURES / "calc"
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
        cls.addClassCleanup(shutil.rmtree, str(folder), True)
        cls.template = folder / "calc"
        maker = cls("run")
        maker.root = cls.template
        shutil.copytree(str(CALC), str(cls.template))
        maker.make_planned()

    def setUp(self):
        super().setUp()
        shutil.rmtree(str(self.root))
        shutil.copytree(str(self.template), str(self.root), symlinks=True)

    def make_planned(self):
        self.ordexa("init", "--python", PYTHON, expect=0)
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        self.commit({}, "source")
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

    def finish_milestones(self, limit=8):
        """P2c-1: once every task is DONE, next asks for each milestone's rerun and review (as it prints them)."""
        out = self.ordexa("next")[1]
        for _ in range(limit):
            if "Everything is done" in out:
                break
            then = next(x for x in out.splitlines() if x.startswith("Then:"))[6:].strip()
            if then.startswith("git add -A"):
                self.git("add", "-A")
                self.git("commit", "-q", "-m", "ledger")
            elif then.startswith("ordexa close M") or then == "ordexa handoff":
                self.ordexa(*then.split()[1:])
            elif then.startswith("ordexa review milestone"):
                self.ordexa("review", "milestone", then.split()[3], "--verdict", "approve", "--channel", "chat",
                            "--by", "fresh-session", "--quote", "看过了，可以", *(
                                ("--answers", then.split("--answers ")[1].split()[0]) if "--answers" in then else ()))
            out = self.ordexa("next")[1]
        return out

    def done_first(self):
        """T-0001 DONE@L1."""
        self.to_l1()
        self.ordexa("close", "T-0001", expect=0)
