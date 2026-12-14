"""Shared helpers: drive the real CLI through subprocesses on temporary projects.

Temporary projects are created with ``tempfile`` and therefore honour ``TMPDIR``.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LAUNCHER = REPO / "bin" / "ordexa"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
MEETING_PRD = REPO / "examples" / "meeting-room" / "PRD.md"

SMALL_PRD = """# Notes PRD

## 1. Background
People lose notes.

## 2. Requirements
- MUST N1: Users can create a note with a title.
- SHOULD N2: Users can tag notes.

| ID | Rule |
|---|---|
| N3 | MUST: titles are at most 80 characters |

```json
{"limit": 80}
```

## 3. Open
- OPEN: Do notes sync across devices?
"""


GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_NOSYSTEM": "1"}


class ProjectCase(unittest.TestCase):
    """A test case with a fresh temporary project per test."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ordexa-test-"))
        self.addCleanup(shutil.rmtree, str(self.root), True)

    def ordexa(self, *args, expect=None, env=None):
        """Run ``python3 -I bin/ordexa <args>`` in the project; return (exit code, output)."""
        done = subprocess.run([sys.executable, "-I", str(LAUNCHER)] + list(args), cwd=str(self.root),
                              capture_output=True, text=True, encoding="utf-8", timeout=300,
                              env=dict(os.environ, **(env or {})))
        output = done.stdout + done.stderr
        if expect is not None:
            self.assertEqual(done.returncode, expect, output)
        return done.returncode, output

    def git(self, *args):
        env = dict(os.environ, **GIT_ENV)
        done = subprocess.run(["git"] + list(args), cwd=str(self.root), env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def commit(self, files, message="change"):
        """Write files ({path: text}) and commit everything (git init on first use)."""
        for rel, text in files.items():
            self.write(rel, text)
        if not (self.root / ".git").exists():
            self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return rel

    def batch(self, rows, name="ordexa.batch.jsonl"):
        """Write a batch file from dicts (or raw strings) and return its relative path."""
        lines = [row if isinstance(row, str) else json.dumps(row, ensure_ascii=False) for row in rows]
        return self.write(name, "\n".join(lines) + "\n")

    def add(self, rows, expect=0):
        return self.ordexa("add", "--from", self.batch(rows), expect=expect)

    def start(self, prd_text=None):
        """init + intake of the given PRD (default: the meeting-room example)."""
        self.ordexa("init", expect=0)
        text = prd_text if prd_text is not None else MEETING_PRD.read_text(encoding="utf-8")
        self.write("docs/PRD.md", text)
        self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        self.commit({}, "source")

    def blocks(self):
        """Current blocks of the registered source 'prd'."""
        data = json.loads((self.root / ".ordexa" / "sources" / "prd.json").read_text(encoding="utf-8"))
        return data["blocks"]

    def heading(self, title):
        """Heading ID (``prd#hash``) of the heading with this title."""
        data = json.loads((self.root / ".ordexa" / "sources" / "prd.json").read_text(encoding="utf-8"))
        return "prd#" + next(h["heading"] for h in data["headings"] if h["title"] == title)

    def ledger(self, entity, module="project"):
        path = self.root / ".ordexa" / "ledger" / module / (entity + ".jsonl")
        return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]

    def fixture(self, name):
        return FIXTURES.joinpath(name).read_text(encoding="utf-8").splitlines()

    def meeting_scoped(self):
        """Meeting-room project, scope confirmed."""
        self.start()
        self.add(self.fixture("meeting_scope.jsonl"))
        self.ordexa("plan", "--scope", expect=0)
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "OK", expect=0)

    def meeting_planned(self):
        """Meeting-room project, planned."""
        self.meeting_scoped()
        self.add(self.fixture("meeting_tasks.jsonl"))
        self.ordexa("plan", expect=0)

    def state(self):
        return next(x for x in self.ordexa("next")[1].splitlines() if x.startswith("State:"))

    def small_covered(self):
        """Small PRD with every block covered; returns {line: block id}."""
        self.start(SMALL_PRD)
        ids = {b["line"]: b["id"] for b in self.blocks()}
        self.add([
            {"kind": "exclusion", "heading": self.heading("1. Background"), "reason": "background"},
            {"kind": "exclusion", "heading": self.heading("3. Open"), "reason": "tracked as Q item"},
            {"kind": "requirement", "as": "n1", "source_ids": ["N1"], "blocks": [ids[7]], "priority": "MUST",
             "statement": "Users can create a note with a title."},
            {"kind": "requirement", "as": "n2", "source_ids": ["N2"], "blocks": [ids[8]], "priority": "SHOULD",
             "statement": "Users can tag notes.", "deferred": "not in the first release"},
            {"kind": "requirement", "as": "n3", "source_ids": ["N3"], "blocks": [ids[12], ids[14]],
             "priority": "MUST", "statement": "titles are at most 80 characters"},
            {"kind": "scenario", "requirement": "@n1", "title": "create", "layer": "unit"},
            {"kind": "scenario", "requirement": "@n3", "title": "81 chars rejected", "negative": True, "layer": "unit"},
            {"kind": "open", "on": ["@n1"], "text": "sync?"},
        ])
        return ids
