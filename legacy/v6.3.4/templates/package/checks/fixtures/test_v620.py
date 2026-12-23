#!/usr/bin/env python3
"""Executable v6.2 evidence primitives; no product runtime claim."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
CHECKS = HERE.parents[1]
sys.path.insert(0, str(CHECKS))
import build_receipt
import execution_journal
import ownership_check
import runtime_surface_check
import test_history_check


def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


class JournalTests(unittest.TestCase):
    def test_append_verify_and_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            execution_journal.append(root, "TASK_BEGIN", task_id="T1", start_id="S1")
            execution_journal.append(root, "TASK_DONE", task_id="T1", start_id="S1")
            self.assertEqual(execution_journal.verify(root), [])
            p = root / execution_journal.JOURNAL
            lines = p.read_text().splitlines()
            lines[0] = lines[0].replace('"TASK_BEGIN"', '"TASK_RED"')
            p.write_text("\n".join(lines) + "\n")
            self.assertTrue(execution_journal.verify(root))

    def test_torn_tail_recovery(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            execution_journal.append(root, "TASK_BEGIN", task_id="T1")
            p = root / execution_journal.JOURNAL
            p.write_bytes(p.read_bytes() + b'{"schema_version":"1.0"')
            self.assertTrue(execution_journal.verify(root))
            result = execution_journal.recover(root)
            self.assertEqual(result["status"], "RECOVERED")
            self.assertEqual(execution_journal.verify(root), [])

    def test_state_head_projection(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write(root, "state/RUN.json", json.dumps({"schema_version": "1.0", "run_id": "R1"}))
            execution_journal.append(root, "TASK_BEGIN", task_id="T1", run_id="R1")
            state = json.loads((root / "state/RUN.json").read_text())
            self.assertEqual(state["journal_seq"], 1)
            self.assertEqual(state["journal_head"], execution_journal.read_events(root)[-1]["event_digest"])
            self.assertEqual(execution_journal.verify(root), [])
            state["journal_head"] = "sha256:" + "0" * 64
            write(root, "state/RUN.json", json.dumps(state))
            self.assertTrue(any("journal_head" in e for e in execution_journal.verify(root)))


class TestHistoryTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.name", "fixture")
        git(self.root, "config", "user.email", "fixture@example.test")
        write(self.root, "tests/x.py", "def test_a():\n    assert 1 == 1\n")
        write(self.root, "tests/fixtures/f.json", "{}")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "base")
        self.commit = git(self.root, "rev-parse", "HEAD")

    def test_exact_and_fixture_change(self):
        test_history_check.write(self.root, test_path="tests/x.py", runner="pytest",
                                 nodes=["tests/x.py::test_a"], owner_task="T1",
                                 run_id="R1", commit=self.commit,
                                 fixtures=["tests/fixtures/f.json"], helpers=[])
        self.assertEqual(test_history_check.verify(self.root), [])
        write(self.root, "tests/fixtures/f.json", '{"x":1}')
        self.assertTrue(any("fixture changed" in e for e in test_history_check.verify(self.root)))

    def test_append_only_preserves_old_test(self):
        test_history_check.write(self.root, test_path="tests/x.py", runner="pytest",
                                 nodes=["tests/x.py::test_a"], owner_task="T1",
                                 run_id="R1", commit=self.commit, fixtures=[], helpers=[],
                                 mode="APPEND_ONLY")
        write(self.root, "tests/x.py",
              "def test_a():\n    assert 1 == 1\n\ndef test_b():\n    assert 2 == 2\n")
        self.assertEqual(test_history_check.verify(self.root), [])
        write(self.root, "tests/x.py", "def test_a():\n    assert 1 == 2\n")
        self.assertTrue(any("append-only" in e for e in test_history_check.verify(self.root)))

    def test_history_record_tamper_rejected(self):
        test_history_check.write(self.root, test_path="tests/x.py", runner="pytest",
                                 nodes=["tests/x.py::test_a"], owner_task="T1",
                                 run_id="R1", commit=self.commit, fixtures=[], helpers=[])
        doc = json.loads((self.root / test_history_check.FILE).read_text())
        doc["records"][0]["owner_task"] = "T2"
        write(self.root, test_history_check.FILE, json.dumps(doc))
        self.assertTrue(any("digest mismatch" in e
                            for e in test_history_check.verify(self.root)))

    def test_untracked_fixture_rejected(self):
        write(self.root, "tests/fixtures/loose.json", "{}")
        with self.assertRaises(ValueError):
            test_history_check.write(self.root, test_path="tests/x.py", runner="pytest",
                                     nodes=["tests/x.py::test_a"], owner_task="T1",
                                     run_id="R1", commit=self.commit,
                                     fixtures=["tests/fixtures/loose.json"], helpers=[])


class RuntimeSurfaceTests(unittest.TestCase):
    def test_live_inventory_and_hidden_route(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            script = write(root, "inventory.py", """import json
print(json.dumps({'identity':{'build_commit':'a'*40,'run_id':'b'*32,'instance_id':'c'*32},
 'routes':[{'path':'/api/v1/x','methods':['GET']},{'path':'/health/ready','methods':['GET']}],
 'openapi':{'paths':{'/api/v1/x':{'get':{}}}}}))
""")
            write(root, "EXECUTION/RUNTIME_SURFACE.json", json.dumps({
                "schema_version": "1.0", "applicability": "REQUIRED",
                "inventory_command": [sys.executable, str(script)],
                "identity_fields": ["build_commit", "run_id"],
                "allowed_non_business": [{"path": "/health/ready", "methods": ["GET"]}],
            }))
            self.assertEqual(runtime_surface_check.verify(root, "a" * 40, "b" * 32), [])
            self.assertTrue(any("build_commit" in e for e in
                                runtime_surface_check.verify(root, "c" * 40, "b" * 32)))
            self.assertTrue(any("run_id" in e for e in
                                runtime_surface_check.verify(root, "a" * 40, "d" * 32)))
            script.write_text(script.read_text().replace("'/api/v1/x','methods':['GET']",
                                                          "'/hidden','methods':['POST']"))
            self.assertTrue(runtime_surface_check.verify(root, "a" * 40, "b" * 32))

    def test_duplicate_and_empty_methods(self):
        with self.assertRaises(ValueError):
            runtime_surface_check.live_routes({"routes": [
                {"path": "/a", "methods": ["GET"]},
                {"path": "/a", "methods": ["GET"]}]})
        with self.assertRaises(ValueError):
            runtime_surface_check.live_routes({"routes": [{"path": "/a", "methods": []}]})

    def test_openapi_drift(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            script = write(root, "inventory.py", """import json
print(json.dumps({'identity':{'build_commit':'a'*40,'run_id':'b'*32},
 'routes':[{'path':'/api/v1/x','methods':['GET']}],
 'openapi':{'paths':{'/api/v1/y':{'get':{}}}}}))
""")
            write(root, "EXECUTION/RUNTIME_SURFACE.json", json.dumps({
                "schema_version": "1.0", "applicability": "REQUIRED",
                "inventory_command": [sys.executable, str(script)],
                "identity_fields": ["build_commit", "run_id"],
            }))
            self.assertTrue(any("OpenAPI" in e for e in
                                runtime_surface_check.verify(root, "a" * 40, "b" * 32)))


class ReceiptAndOwnershipTests(unittest.TestCase):
    def test_build_receipt_commit_and_ownership(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            git(root, "init", "-q")
            git(root, "config", "user.name", "fixture")
            git(root, "config", "user.email", "fixture@example.test")
            write(root, "src/app.txt", "x")
            git(root, "add", ".")
            git(root, "commit", "-qm", "base")
            proc = subprocess.run([sys.executable, "-I", str(CHECKS / "build_receipt.py"),
                                   "--root", str(root), "--out", "EXECUTION/BUILD_RECEIPT.json",
                                   "--command", f"{sys.executable} -c \"open('src/app.txt','w').write('y')\"",
                                   "--artifact", "src/app.txt"], text=True, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            receipt = json.loads((root / "EXECUTION/BUILD_RECEIPT.json").read_text())
            self.assertEqual(receipt["commit"], git(root, "rev-parse", "HEAD"))
            write(root, "ONEPACK_PLAN.json", json.dumps({"tasks": [{"task_id": "T1"}]}))
            write(root, "EXECUTION/ACCEPTANCE.json", json.dumps({"gates": [{"gate_id": "A1"}]}))
            write(root, "EXECUTION/OWNERSHIP_MATRIX.json", json.dumps({
                "schema_version": "1.0",
                "surfaces": [{"kind": "API", "id": "GET /x", "owner_task": "T1", "acceptance_id": "A1"}],
            }))
            self.assertEqual(ownership_check.verify(root, require=True), [])
            write(root, "EXECUTION/OWNERSHIP_MATRIX.json", json.dumps({
                "schema_version": "1.0",
                "surfaces": [{"kind": "API", "id": "GET /x", "owner_task": "T9",
                              "acceptance_id": "A1"}],
            }))
            self.assertTrue(any("owner task" in e for e in ownership_check.verify(root)))
            write(root, "EXECUTION/OWNERSHIP_MATRIX.json", json.dumps({
                "schema_version": "1.0", "surfaces": []}))
            self.assertTrue(any("no surfaces" in e
                                for e in ownership_check.verify(root, require=True)))


if __name__ == "__main__":
    unittest.main()
