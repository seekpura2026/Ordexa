#!/usr/bin/env python3
"""Capture host-verified execution evidence.

This is the trusted boundary the package runner uses for non-legacy execution:
the command is actually executed, its real exit code/output/artifacts are
recorded, and a declaration that was not produced here is `DECLARED`, never
`HOST_VERIFIED`. It does not decide business correctness; it makes the raw
execution facts checkable instead of self-reported.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

TAIL = 2000

TEST_MARKERS = re.compile(
    r"(\bdef\s+test_|\bclass\s+Test|unittest\.TestCase|@Test\b|\bit\s*\(|"
    r"\btest\s*\(|\bdescribe\s*\(|#\[test\]|\bfn\s+test_|\bfunc\s+Test)")


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def evidence_origin(root: Path, command: str) -> str:
    """Classify provenance from the package/host context, not test input."""
    effective = _load_json(Path(root) / "construction/effective-plan.json", {}) or {}
    package = str((effective.get("package") or {}).get("name") or "") \
        if isinstance(effective.get("package"), dict) else ""
    text = f"{root} {package}".lower()
    lowered = str(command or "").lower()
    if "verify_skill" in lowered or "/fixtures/" in lowered or "spec_check" in lowered:
        return "SPEC_CHECK"
    if "reference" in lowered:
        return "REFERENCE"
    if "fixture" in text or str(root).startswith("/tmp/"):
        return "FIXTURE"
    return "PRODUCT"


def sha_text(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha_bytes(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def _inside(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def artifact_rows(root: Path, artifacts: list[str] | None,
                  before: dict[str, str | None] | None = None) -> list[dict]:
    rows = []
    for value in artifacts or []:
        raw = str(value or "").strip()
        if not raw:
            continue
        path = (root / raw).resolve()
        row = {"path": raw, "exists": False}
        if not _inside(root, path):
            row["error"] = "ARTIFACT_OUTSIDE_ROOT"
            rows.append(row)
            continue
        if not path.is_file():
            row["error"] = "ARTIFACT_MISSING"
            rows.append(row)
            continue
        data = path.read_bytes()
        digest = sha_bytes(data)
        previous = (before or {}).get(raw)
        row.update({"exists": True, "sha256": digest, "bytes": len(data),
                    "preexisting": previous is not None,
                    "changed_by_run": previous is not None and previous != digest})
        if previous is not None:
            row["previous_sha256"] = previous
        rows.append(row)
    return rows


def artifact_before(root: Path, artifacts: list[str] | None) -> dict[str, str | None]:
    before: dict[str, str | None] = {}
    for value in artifacts or []:
        raw = str(value or "").strip()
        if not raw:
            continue
        path = (root / raw).resolve()
        if _inside(root, path) and path.is_file():
            before[raw] = sha_bytes(path.read_bytes())
    return before


def _assertion_count(path: Path, text: str) -> int:
    """A language-light assertion floor; zero means the test asserts nothing."""
    if path.suffix.lower() == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return 0
        count = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                count += 1
            elif isinstance(node, ast.Call):
                func = node.func
                name = getattr(func, "attr", None) or getattr(func, "id", None) or ""
                if str(name).startswith("assert") or str(name) in {"raises", "fail"}:
                    count += 1
        return count
    patterns = (r"\bexpect\s*\(", r"\bassert\s*[.(]", r"\.should\s*\(",
                r"\bassert\w*\s*\(", r"\bassert_eq!\s*\(", r"\brequire\.")
    return sum(len(re.findall(p, text)) for p in patterns)


def test_bundle(root: Path, files: list[str], nodes: list[str] | None = None) -> dict:
    """Hash the test sources a RED/GREEN run is allowed to claim.

    The bundle is the test identity: RED, GREEN and REFACTOR must hash the same
    bytes, so a failing test cannot be rewritten to make GREEN pass.
    """
    root = Path(root).resolve()
    rows = []
    for value in files or []:
        raw = str(value or "").strip()
        if not raw:
            continue
        path = (root / raw).resolve()
        if not _inside(root, path):
            raise ValueError(f"TEST_FILE_OUTSIDE_ROOT: {raw}")
        if not path.is_file():
            raise ValueError(f"TEST_FILE_MISSING: {raw}")
        canonical_path = path.relative_to(root).as_posix()
        data = path.read_bytes()
        text = data.decode("utf-8", "replace")
        rows.append({"path": canonical_path, "sha256": sha_bytes(data), "bytes": len(data),
                     "has_test": bool(TEST_MARKERS.search(text)),
                     "assertion_count": _assertion_count(path, text)})
    if not rows:
        raise ValueError("TEST_FILE_REQUIRED")
    if not any(row["has_test"] for row in rows):
        raise ValueError("TEST_FILE_HAS_NO_TEST")
    rows.sort(key=lambda row: row["path"])
    return {"files": rows, "nodes": [str(x) for x in (nodes or []) if str(x)],
            "digest": sha_text(canonical(rows))}


def junit_results(path: Path) -> list[dict]:
    """Parse JUnit XML into per-testcase facts; no stdout heuristics."""
    tree = ET.parse(path)
    rows = []
    for case in tree.iter("testcase"):
        failure = case.find("failure")
        error = case.find("error")
        skipped = case.find("skipped")
        node = case.get("file") or ""
        name = case.get("name") or ""
        classname = case.get("classname") or ""
        if node and name and "::" not in node:
            node = f"{node}::{name}"
        elif name and classname and not node:
            dotted = classname.replace(".", "/")
            node = f"{dotted}::{name}"
        message = ""
        failure_type = ""
        if failure is not None or error is not None:
            item = failure if failure is not None else error
            message = (item.get("message") or (item.text or ""))[:500]
            raw_type = (item.get("type") or "") + " " + message
            low = raw_type.lower()
            if "assert" in low:
                failure_type = "ASSERTION"
            elif "notimplemented" in low:
                failure_type = "NOT_IMPLEMENTED"
            elif ("modulenotfound" in low or "importerror" in low
                  or "cannot find module" in low or "no module named" in low):
                failure_type = "MISSING_MODULE"
            elif "xfail" in low or "expected failure" in low:
                failure_type = "EXPECTED_FAILURE"
            status = "failed"
        elif skipped is not None:
            status = "skipped"
        else:
            status = "passed"
        rows.append({"node": node, "name": name, "classname": classname,
                     "file": case.get("file") or "", "status": status,
                     "failure_type": failure_type, "message": message})
    return rows


def node_assertion_count(root: Path, node: str) -> int | None:
    """Count assertions inside the declared test function, not the whole file."""
    rel, _, name = str(node or "").partition("::")
    path = (root / rel).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return None
    if not path.is_file() or not name:
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    if rel.endswith(".py"):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return 0
        for item in ast.walk(tree):
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == name:
                count = 0
                for sub in ast.walk(item):
                    if isinstance(sub, ast.Assert):
                        count += 1
                    elif isinstance(sub, ast.Call):
                        func = sub.func
                        if isinstance(func, ast.Attribute) and func.attr.startswith("assert"):
                            count += 1
                return count
        return 0
    match = re.search(r"(?:test|it)\s*\(\s*['\"`]" + re.escape(name) + r"['\"`]\s*,", text)
    if not match:
        return 0
    window = text[match.start():match.start() + 4000]
    return len(re.findall(r"\bexpect\s*\(|\bassert\.", window))

def node_matches(node: str, row: dict) -> bool:
    parts = str(node or "").split("::")
    if len(parts) < 2:
        return False
    file_part, name = parts[0], parts[-1]
    if str(row.get("name") or "") != name:
        if not str(row.get("name") or "").startswith(name + "["):
            return False
    row_file = str(row.get("file") or "").replace("\\", "/")
    if row_file:
        return row_file == file_part or row_file.endswith("/" + file_part)
    classname = str(row.get("classname") or "")
    dotted = file_part.rsplit(".", 1)[0].replace("/", ".")
    return classname == dotted or classname.endswith("." + dotted)


def failure_of(record: dict) -> tuple[str, str]:
    """Classify a RED run from the captured output tails.

    Only a behavioral failure proves RED. A missing dependency counts as
    NOT_IMPLEMENTED; a syntax/collection error does not count as TDD.
    """
    text = (str(record.get("stdout_tail") or "") + "\n" + str(record.get("stderr_tail") or ""))
    low = text.lower()
    if "assertionerror" in low or re.search(r"(^|\n)\s*assert\b", text):
        kind = "ASSERTION"
    elif "notimplementederror" in low:
        kind = "NOT_IMPLEMENTED"
    elif ("modulenotfounderror" in low or "importerror" in low
          or "cannot find module" in low or "no module named" in low):
        kind = "MISSING_MODULE"
    elif "xfail" in low or "expected failure" in low:
        kind = "EXPECTED_FAILURE"
    else:
        kind = ""
    message = ""
    for line in reversed([x.strip() for x in text.splitlines() if x.strip()]):
        if re.search(r"(Error|error|assert|FAILED|failed|Exception)", line):
            message = line[:500]
            break
    if not message:
        lines = [x.strip() for x in text.splitlines() if x.strip()]
        message = lines[-1][:500] if lines else ""
    return kind, message


def missing_module(record: dict) -> str:
    """Extract the module an import failure names, for local-vs-external triage."""
    text = (str(record.get("stdout_tail") or "") + "\n" + str(record.get("stderr_tail") or ""))
    patterns = [
        r"No module named ['\"]([^'\"]+)",
        r"Cannot find module ['\"]([^'\"]+)",
        r"cannot import name ['\"][^'\"]+['\"] from ['\"]([^'\"]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).strip()
    return ""


def set_aside_bytecode(root: Path) -> dict[str, bytes]:
    """Remove the project's cached .pyc files and return them for restoring.

    CPython reuses a .pyc when the source's whole-second mtime and size match,
    so a RED -> GREEN rewrite within one second can execute the old code. The
    fresh PYTHONPYCACHEPREFIX in ``capture`` covers caches kept elsewhere (Apple's
    Python uses ~/Library/Caches); ``python3 -I`` ignores it and reads the
    project's own caches, which is what this covers. The caller puts the files
    back, because a project may have committed them and a
    missing one would make the worktree dirty. Installed dependencies are not
    rewritten between phases and keep their cache.
    """
    saved: dict[str, bytes] = {}
    for folder, dirs, files in os.walk(root):
        if "pyvenv.cfg" in files:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d not in {".git", "node_modules", "site-packages"}]
        if os.path.basename(folder) != "__pycache__":
            continue
        for name in files:
            path = os.path.join(folder, name)
            if name.endswith(".pyc") and not os.path.islink(path):
                try:
                    data = Path(path).read_bytes()
                    os.unlink(path)
                except OSError:
                    continue
                saved[path] = data
    return saved


def restore_bytecode(saved: dict[str, bytes]) -> None:
    for path, data in saved.items():
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            Path(path).write_bytes(data)
        except OSError:
            pass


def capture(root: Path, task_id: str, case_id: str, command: str,
            artifacts: list[str] | None = None, expected: str = "",
            candidate: str = "", timeout: int = 600, raw: bool = False) -> dict:
    root = Path(root).resolve()
    command = str(command or "").strip()
    if not command:
        raise ValueError("EVIDENCE_COMMAND_MISSING")
    started = now()
    artifact_state = artifact_before(root, artifacts)
    t0 = time.monotonic()
    timed_out = False
    bytecode = set_aside_bytecode(root)
    pycache = tempfile.mkdtemp(prefix="evidence-pycache-")
    try:
        proc = subprocess.run(command, shell=True, cwd=root, capture_output=True,
                              text=True, timeout=max(1, int(timeout)),
                              env=dict(os.environ, PYTHONPYCACHEPREFIX=pycache))
        exit_code = proc.returncode
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        exit_code = 124
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
    except Exception as exc:  # noqa: BLE001
        timed_out = False
        exit_code = 125
        stdout = ""
        stderr = f"{type(exc).__name__}: {exc}"
    finally:
        restore_bytecode(bytecode)
        shutil.rmtree(pycache, ignore_errors=True)
    finished = now()
    duration_ms = int((time.monotonic() - t0) * 1000)
    arts = artifact_rows(root, artifacts, artifact_state)
    # Each host run owns an immutable copy. Later regressions legitimately
    # rewrite the command's output paths; the closed START's receipt must keep
    # pointing at its own bytes, not at whatever the next run wrote.
    invocation = "INV-" + uuid.uuid4().hex
    run_dir = root / "evidence" / "runs" / invocation
    for row in arts:
        if not row.get("exists"):
            continue
        source_rel = str(row.get("path") or "")
        snapshot = run_dir / source_rel
        try:
            snapshot.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / source_rel, snapshot)
        except OSError:
            row["exists"] = False
            row["error"] = "EVIDENCE_SNAPSHOT_FAILED"
            continue
        row["source_path"] = source_rel
        row["path"] = snapshot.relative_to(root).as_posix()
    git_tree = ""
    worktree_clean = False
    worktree_dirty = []
    try:
        proc = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD^{tree}"],
                              capture_output=True, text=True)
        if proc.returncode == 0:
            git_tree = proc.stdout.strip()
        status = subprocess.run(["git", "-C", str(root), "status", "--porcelain=v1", "-z",
                                 "--untracked-files=all"], capture_output=True, text=True)
        prefix_proc = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-prefix"],
                                     capture_output=True, text=True)
        prefix = prefix_proc.stdout.strip() if prefix_proc.returncode == 0 else ""
        if status.returncode == 0:
            parts = status.stdout.split("\0")
            i = 0
            while i < len(parts):
                item = parts[i]
                i += 1
                if not item:
                    continue
                path = item[3:] if len(item) > 3 else item
                if item[:1] in {"R", "C"} and i < len(parts):
                    i += 1
                if prefix:
                    if not path.startswith(prefix):
                        continue
                    path = path[len(prefix):]
                if path.startswith(("state/", "EXECUTION/", "evidence/", "MANIFEST.sha256",
                                    "HANDOFF", "PACKAGE_STATUS.json", "STARTS.md",
                                    "START_HERE.md")):
                    continue
                worktree_dirty.append(path)
            worktree_clean = not worktree_dirty
    except Exception:
        pass
    result = "PASS" if exit_code == 0 and not timed_out and all(
        a.get("exists") for a in arts) else "FAIL"
    record = {
        "evidence_id": "EV-" + hashlib.sha256(
            f"{invocation}\n{task_id}\n{case_id}\n{command}".encode("utf-8")).hexdigest()[:16],
        "invocation_id": invocation,
        "run_id": invocation,
        "task_id": str(task_id or ""),
        "case_id": str(case_id or ""),
        "result": result,
        "evidence_level": "HOST_VERIFIED",
        "host": "onepack evidence run",
        "command": command,
        "command_sha256": sha_text(command),
        "cwd": str(root),
        "started_at": started,
        "finished_at": finished,
        "duration_ms": duration_ms,
        "timed_out": timed_out,
        "exit_code": exit_code,
        "stdout_sha256": sha_text(stdout),
        "stderr_sha256": sha_text(stderr),
        "stdout_tail": stdout[-TAIL:],
        "stderr_tail": stderr[-TAIL:],
        "artifacts": arts,
        "expected": str(expected or ""),
        "observed": f"exit={exit_code}; stdout_tail={stdout[-200:]!r}; stderr_tail={stderr[-200:]!r}",
        "candidate_tree": str(candidate or ""),
        "source_tree": str(candidate or ""),
        "git_tree": git_tree,
        "worktree_clean": worktree_clean,
        "worktree_dirty_paths": sorted(worktree_dirty),
        "plan_digest": str((_load_json(root / "construction/effective-plan.json", {}) or {}).get(
            "plan_digest") or ""),
        "spec_digest": str((_load_json(root / "EXECUTION/GATES/SPEC.json", {}) or {}).get(
            "spec_digest") or ""),
        "evidence_origin": evidence_origin(root, command),
    }
    if raw:
        record["raw_stdout"] = stdout
        record["raw_stderr"] = stderr
    return record


def append_record(root: Path, record: dict) -> Path:
    root = Path(root).resolve()
    path = root / "EXECUTION/EVIDENCE_INDEX.json"
    doc = {"schema_version": "1.0", "records": []}
    if path.is_file():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(old, dict):
                doc = old
        except Exception:
            pass
    rows = [r for r in (doc.get("records") or []) if isinstance(r, dict)]
    # One current record per (task, case, kind): a rerun of the same evidence
    # kind replaces the previous run, while TDD proof and acceptance evidence
    # for the same case remain separately inspectable.
    same_key = lambda r: (str(r.get("task_id")) == str(record.get("task_id"))  # noqa: E731
                          and str(r.get("case_id")) == str(record.get("case_id"))
                          and str(r.get("kind") or "") == str(record.get("kind") or ""))
    replaced = [r for r in rows if same_key(r)]
    rows = [r for r in rows if not same_key(r)]
    history: list[dict] = []
    for old in replaced:
        if isinstance(old.get("history"), list):
            history.extend(item for item in old["history"] if isinstance(item, dict))
        history.append({key: value for key, value in old.items() if key != "history"})
    if history:
        # A rerun replaces the current record but keeps every previous
        # evidence_id and its per-run snapshot resolvable.
        record = dict(record)
        record["history"] = history
    rows.append(record)
    doc["records"] = rows
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def self_test() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "evidence/T00").mkdir(parents=True)
        (root / "evidence/T00/junit.xml").write_text("<testsuite/>\n", encoding="utf-8")
        ok = capture(root, "T00", "A-T00-1", "python3 -c \"print('ok')\"",
                     ["evidence/T00/junit.xml"], candidate="sha256:c")
        assert ok["result"] == "PASS" and ok["evidence_level"] == "HOST_VERIFIED"
        assert ok["exit_code"] == 0 and ok["invocation_id"].startswith("INV-")
        assert ok["artifacts"][0]["exists"] and ok["artifacts"][0]["sha256"].startswith("sha256:")
        bad = capture(root, "T00", "A-T00-2", "python3 -c \"raise SystemExit(3)\"")
        assert bad["result"] == "FAIL" and bad["exit_code"] == 3
        missing = capture(root, "T00", "A-T00-3", "python3 -c \"pass\"", ["missing.xml"])
        assert missing["result"] == "FAIL" and missing["artifacts"][0]["error"] == "ARTIFACT_MISSING"
        path = append_record(root, ok)
        doc = json.loads(path.read_text(encoding="utf-8"))
        assert len(doc["records"]) == 1
        append_record(root, dict(ok, result="PASS", evidence_id="EV-2"))
        doc = json.loads(path.read_text(encoding="utf-8"))
        assert len(doc["records"]) == 1
        tests = root / "tests"
        tests.mkdir()
        (tests / "test_ok.py").write_text(
            "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
            encoding="utf-8")
        bundle = test_bundle(root, ["tests/test_ok.py"])
        assert bundle["digest"].startswith("sha256:") and bundle["files"][0]["has_test"]
        (tests / "empty.py").write_text("print('no test')\n", encoding="utf-8")
        try:
            test_bundle(root, ["tests/empty.py"])
            raise AssertionError("expected TEST_FILE_HAS_NO_TEST")
        except ValueError as exc:
            assert "TEST_FILE_HAS_NO_TEST" in str(exc)
        try:
            test_bundle(root, ["tests/missing.py"])
            raise AssertionError("expected TEST_FILE_MISSING")
        except ValueError as exc:
            assert "TEST_FILE_MISSING" in str(exc)
        assert failure_of({"stderr_tail": "AssertionError: 1 != 2"})[0] == "ASSERTION"
        assert failure_of({"stderr_tail": "NotImplementedError: later"})[0] == "NOT_IMPLEMENTED"
        missing = {"stderr_tail": "ModuleNotFoundError: No module named 'x'"}
        assert failure_of(missing)[0] == "MISSING_MODULE" and missing_module(missing) == "x"
        assert failure_of({"stdout_tail": "syntax error"})[0] == ""
    print("HOST_EVIDENCE SELF-TEST PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--root", default=".")
    ap.add_argument("--task")
    ap.add_argument("--case")
    ap.add_argument("--command")
    ap.add_argument("--artifact", action="append", default=[])
    ap.add_argument("--expected", default="")
    ap.add_argument("--candidate", default="")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    try:
        record = capture(root, args.task, args.case, args.command, args.artifact,
                         args.expected, args.candidate, args.timeout)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    if args.write:
        append_record(root, record)
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0 if record["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
