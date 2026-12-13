"""pytest runner (D-05): the tool builds every command, reads the plugin's JSON report,
classifies failures, checks the inventory against the task's scenario tokens, runs repeats
in fresh processes, and proves with a canary that the runner can report a failure.
"""
import ast
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from ordexa.errors import Finding, OrdexaError
from ordexa.project import TOOL_ROOT, sha

PLUGIN_DIR = TOOL_ROOT / "ordexa_runtime"
TOKEN_NAME = re.compile(r"__(SC_\d+)$")
ACCEPTED_RED = ("ASSERTION", "NOT_IMPLEMENTED")
SKIP_MARKS = {"skip", "skipif", "xfail"}


DROPPED_ENV = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH")
INI_ORDER = (("pytest.ini", None), (".pytest.ini", None), ("pyproject.toml", "[tool.pytest.ini_options]"),
             ("tox.ini", "[pytest]"), ("setup.cfg", "[tool:pytest]"))


def interpreter(root, config):
    """The project's Python (config ``python``); a relative path with a separator is taken from the root."""
    python = config.get("python", "python3")
    if ("/" in python or "\\" in python) and not os.path.isabs(python):
        python = str(Path(root) / python)
    return python


def temp_root(root, config):
    """The folder for every tool temp file (config ``tmp``; relative to the project root; default system temp)."""
    folder = config.get("tmp") or tempfile.gettempdir()
    folder = Path(folder) if os.path.isabs(folder) else Path(root) / folder
    folder.mkdir(parents=True, exist_ok=True)
    return str(folder)


def root_ini(run_root):
    """The run root's own pytest config file, in pytest's order, or None."""
    for name, section in INI_ORDER:
        path = Path(run_root) / name
        if path.is_file() and (section is None or section in path.read_text(encoding="utf-8", errors="replace")):
            return str(path)
    return None


class Runner:
    """Runs ``<python> -m pytest`` isolated to one run root.

    Every run passes ``--rootdir``, ``--confcutdir`` and ``-c`` (the run root's own config file, or an
    empty one in the temp folder), so no config, conftest or plugin above the run root can take part.
    The child drops PYTEST_ADDOPTS, PYTEST_PLUGINS and any inherited PYTHONPATH; PYTHONPATH holds only
    the Ordexa plugin. Import paths for the project belong in pytest's ``pythonpath`` ini option.
    """

    def __init__(self, root, config):
        self.python = interpreter(root, config)
        self.tmp = temp_root(root, config)
        self.dropped = sorted(name for name in DROPPED_ENV if name in os.environ)

    def pytest(self, run_root, args):
        """Run pytest in ``run_root``; return (report, argv)."""
        scratch = tempfile.mkdtemp(prefix="ordexa-run-", dir=self.tmp)
        report_path = os.path.join(scratch, "report.json")
        ini = root_ini(run_root)
        if ini is None:
            ini = os.path.join(scratch, "pytest.ini")
            Path(ini).write_text("[pytest]\n", encoding="utf-8")
        env = {key: value for key, value in os.environ.items() if key not in DROPPED_ENV}
        env.update({"PYTHONPATH": str(PLUGIN_DIR), "PYTHONDONTWRITEBYTECODE": "1", "ORDEXA_REPORT": report_path})
        argv = [self.python, "-m", "pytest", "-p", "ordexa_pytest_plugin", "-p", "no:cacheprovider", "-q",
                "--color=no", "--rootdir", str(run_root), "--confcutdir", str(run_root), "-c", ini] + list(args)
        try:
            try:
                done = subprocess.run(argv, cwd=str(run_root), env=env, capture_output=True, text=True,
                                      timeout=1800)
            except (OSError, subprocess.SubprocessError) as exc:
                raise OrdexaError("D02", self.python, "cannot run pytest: {}".format(exc))
            try:
                with open(report_path, encoding="utf-8") as stream:
                    report = json.load(stream)
            except (OSError, ValueError):
                tail = (done.stderr or done.stdout or "").strip().splitlines()
                raise OrdexaError("D02", self.python, "pytest wrote no report ({})".format(
                    tail[-1] if tail else "no output"))
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        return report, argv

    def canary(self):
        """Run a throwaway failing test; the runner is usable only if it reports an assertion failure."""
        folder = tempfile.mkdtemp(prefix="ordexa-canary-", dir=self.tmp)
        try:
            Path(folder, "test_canary.py").write_text("def test_canary():\n    assert 1 == 2\n", encoding="utf-8")
            try:
                report, _argv = self.pytest(folder, ["test_canary.py"])
            except OrdexaError as error:
                return {"python": self.python, "ok": False, "detail": error.findings[0].message}
            result = report["results"].get("test_canary.py::test_canary", {})
            ok = result.get("outcome") == "failed" and (result.get("exc") or {}).get("type") == "AssertionError"
            return {"python": self.python, "pytest": report.get("pytest"), "ok": ok,
                    "detail": "failure reported" if ok else "the failing canary was not reported as failed"}
        finally:
            shutil.rmtree(folder, ignore_errors=True)


def has_pytest(python):
    """True when ``<python> -c "import pytest"`` succeeds."""
    try:
        done = subprocess.run([python, "-c", "import pytest"], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def in_scope(path, scope):
    """True when ``path`` lies inside one of the write-scope entries."""
    for entry in scope:
        if entry.endswith("/") and path.startswith(entry):
            return True
        if path == entry or path.startswith(entry.rstrip("/") + "/"):
            return True
    return False


def module_in_scope(module, scope):
    """True when a missing module maps to a path inside the write scope (or is a package of one)."""
    rel = module.replace(".", "/")
    for base in ("", "src/"):
        for candidate in (base + rel + ".py", base + rel + "/__init__.py"):
            if in_scope(candidate, scope):
                return True
        if any(entry.startswith(base + rel + "/") for entry in scope):
            return True
    return False


def classify(exc, scope):
    """Failure class of an exception record (D-05)."""
    if not exc:
        return "ERROR"
    kind = exc.get("type")
    if kind == "AssertionError":
        return "ASSERTION"
    if kind == "NotImplementedError":
        return "NOT_IMPLEMENTED"
    if kind in ("ImportError", "ModuleNotFoundError", "AttributeError") and exc.get("module"):
        if module_in_scope(exc["module"], scope):
            return "NOT_IMPLEMENTED"
        return "MISSING_DEPENDENCY" if kind != "AttributeError" else "ERROR"
    return "ERROR"


def tokens_of(name, sc_marks):
    """Scenario tokens carried by a test: name suffix ``__SC_0012`` or ``@pytest.mark.sc("SC-0012")``."""
    found = {mark.replace("-", "_") for mark in sc_marks}
    match = TOKEN_NAME.search(name.split("[")[0])
    if match:
        found.add(match.group(1))
    return found


def _marks(decorators):
    """Marker names and sc() arguments from decorator AST nodes."""
    names, scs = set(), []
    for node in decorators:
        call = node.func if isinstance(node, ast.Call) else node
        if isinstance(call, ast.Attribute):
            names.add(call.attr)
            if call.attr == "sc" and isinstance(node, ast.Call) and node.args:
                if isinstance(node.args[0], ast.Constant):
                    scs.append(str(node.args[0].value))
    return names, scs


def _own_nodes(function):
    """AST nodes of a function body, not descending into nested functions, lambdas or classes."""
    stack = list(function.body)
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            stack.extend(ast.iter_child_nodes(node))


def checks(function):
    """True when the test's own body can fail on its own: assert, pytest.raises/warns, self.assert*/self.fail."""
    for node in _own_nodes(function):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            owner = getattr(func.value, "id", None) if isinstance(func, ast.Attribute) else None
            if name in ("raises", "warns") and owner in ("pytest", None):
                return True
            if owner == "self" and (name.startswith("assert") or name == "fail"):
                return True
    return False


def static_tests(root, rel):
    """Tests found by reading a file's AST: [(qualified name, marker names, sc args, ast hash, has a check)]."""
    try:
        tree = ast.parse(Path(root, rel).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return []
    found = []
    for node in tree.body:
        members = [(node.name + "::", child) for child in node.body] if isinstance(node, ast.ClassDef) else [("", node)]
        for prefix, child in members:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name.startswith("test"):
                names, scs = _marks(child.decorator_list)
                found.append((prefix + child.name, names, scs, sha(ast.dump(child))[:16], checks(child)))
    return found


def collect(run, root, scope):
    """Collect the project's tests. Returns (items, errors): items carry tokens; errors carry a class."""
    report, _argv = run.pytest(root, ["--collect-only"])
    items = []
    for item in report["items"]:
        items.append({"nodeid": item["nodeid"], "tokens": tokens_of(item["function"], item["sc"]),
                      "skip": bool(SKIP_MARKS & set(item["markers"])), "error": None})
    errors = []
    for error in report["errors"]:
        rel = os.path.relpath(error["path"], str(root)).replace(os.sep, "/") if error["path"] else error["nodeid"]
        errors.append({"path": rel, "exc": error["exc"], "class": classify(error["exc"], scope)})
        for name, marks, scs, _digest, _check in static_tests(root, rel):
            items.append({"nodeid": "{}::{}".format(rel, name), "tokens": tokens_of(name, scs),
                          "skip": bool(SKIP_MARKS & marks), "error": errors[-1]})
    return items, errors


def inventory(items, expected, known):
    """E07 inventory check. Returns (token -> item, findings, unknown tokens)."""
    found, by_token = [], {}
    for token in sorted(expected):
        tests = [item for item in items if token in item["tokens"]]
        if not tests:
            found.append(Finding("E07", token, "no test carries token {}".format(token)))
        elif len(tests) > 1:
            names = ", ".join(t["nodeid"] for t in tests)
            found.append(Finding("E07", token, "token {} is on {} tests: {}".format(token, len(tests), names)))
        elif tests[0]["skip"]:
            found.append(Finding("E07", tests[0]["nodeid"], "scenario test is marked skip or xfail"))
        else:
            by_token[token] = tests[0]
    unknown = sorted({t for item in items for t in item["tokens"]} - set(known))
    return by_token, found, unknown


def execute(run, root, by_token, repeats):
    """Run the selected tests; tokens with ``repeat`` n run n times, each round in a fresh process.

    Returns token -> list of result dicts (one per round). Tests with collection errors are not run.
    """
    runnable = {token: item for token, item in by_token.items() if not item["error"]}
    rounds = {token: [] for token in by_token}
    argvs = []
    for number in range(1, max([repeats.get(t, 1) for t in runnable] + [1]) + 1):
        chosen = sorted(t for t in runnable if repeats.get(t, 1) >= number)
        if not chosen:
            continue
        report, argv = run.pytest(root, [runnable[t]["nodeid"] for t in chosen])
        argvs.append(argv)
        for token in chosen:
            rounds[token].append(report["results"].get(runnable[token]["nodeid"]))
    return rounds, argvs


def outcome_findings(by_token, rounds):
    """E07 for tests that did not execute, or were skipped or xfailed at run time."""
    found = []
    for token, item in sorted(by_token.items()):
        if item["error"]:
            continue
        for result in rounds[token]:
            if result is None or (not result.get("ran") and result.get("outcome") != "failed"):
                found.append(Finding("E07", item["nodeid"], "scenario test did not execute"))
                break
            if result.get("outcome") == "skipped" or result.get("xfail"):
                found.append(Finding("E07", item["nodeid"], "scenario test was skipped or xfailed"))
                break
    return found


def summarize(by_token, rounds, scope):
    """Per-token results for the run record: outcome, class, rounds and passes."""
    results = {}
    for token, item in sorted(by_token.items()):
        if item["error"]:
            results[token] = {"outcome": "error", "class": item["error"]["class"], "runs": 0, "passed": 0,
                              "message": item["error"]["exc"].get("message", "")[:200]}
            continue
        runs = [r for r in rounds[token] if r]
        passed = sum(1 for r in runs if r.get("outcome") == "passed" and not r.get("xfail"))
        failed = next((r for r in runs if r.get("outcome") == "failed"), None)
        results[token] = {"outcome": "passed" if runs and passed == len(runs) else "failed",
                          "class": classify(failed.get("exc"), scope) if failed else None,
                          "runs": len(runs), "passed": passed,
                          "message": ((failed or {}).get("exc") or {}).get("message", "")[:200]}
    return results
