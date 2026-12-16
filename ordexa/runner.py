"""pytest runner (D-05): the tool builds every command, reads the plugin's JSON report,
classifies failures, checks the inventory against the task's scenario tokens, runs repeats
in fresh processes, and proves with a canary that the runner can report a failure.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from ordexa.errors import Finding, OrdexaError
from ordexa.classes import TEST_SIDE, in_scope
from ordexa.statics import static_tests
from ordexa.project import TOOL_ROOT, sha

PLUGIN_DIR = TOOL_ROOT / "ordexa_runtime"
TOKEN_NAME = re.compile(r"__(SC_\d+)$")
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
    """The folder for every tool temp file, resolved (no symlink in its path, PF-01): config ``tmp`` (relative to the
    project root) when it exists or can be created here, else TMPDIR or the system temp folder (PF-02)."""
    try:
        folder = Path(root) / config["tmp"]  # an absolute tmp replaces the root
        folder.mkdir(parents=True, exist_ok=True)
    except (KeyError, TypeError, OSError):
        folder = Path(tempfile.gettempdir())
    return os.path.realpath(str(folder))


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
                report = conftest_failure(run_root, (done.stderr or "") + (done.stdout or ""))
                tail = (done.stderr or done.stdout or "").strip().splitlines()
                if report is None:
                    raise OrdexaError("D02", self.python, "pytest wrote no report ({})".format(
                        tail[-1] if tail else "no output"))
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        return report, argv

    def fingerprint(self):
        """Environment fingerprint: real interpreter path and version, pytest version (None when it cannot run)."""
        if not hasattr(self, "_fingerprint"):
            code = ("import json, platform, sys\ntry:\n    import pytest\n    v = pytest.__version__\n"
                    "except Exception:\n    v = None\n"
                    "print(json.dumps([sys.executable, platform.python_version(), v]))")
            try:
                done = subprocess.run([self.python, "-c", code], capture_output=True, text=True, timeout=120)
                path, version, pytest_version = json.loads(done.stdout)
                self._fingerprint = {"python": os.path.realpath(path), "version": version, "pytest": pytest_version}
            except (OSError, ValueError, subprocess.SubprocessError):
                self._fingerprint = None
        return self._fingerprint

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
            return {"python": self.python, "pytest": report.get("pytest"), "ok": ok, "env": self.fingerprint(),
                    "detail": "failure reported" if ok else "the failing canary was reported as {}, not failed".format(
                        sorted((k, v.get("outcome")) for k, v in report["results"].items()) or "no result")}
        finally:
            shutil.rmtree(folder, ignore_errors=True)


def conftest_failure(root, text):
    """A conftest, or a plugin it loads with ``pytest_plugins``, that cannot be imported: a collection error of every
    test below it (NF1, HF-04), mapped with the configured ``pythonpath``; or None. A plugin that raises anything
    while it loads counts too, and the innermost project frame is kept for ``collect`` (H2-11)."""
    broken = re.search(r"while loading conftest '([^']+)'", text)
    plugin = re.search(r"Error importing plugin \"([\w.]+)\": (.*)", text)
    raised = re.findall(r"^(\w[\w.]*): (.*)$", text, re.M) if "in import_plugin" in text else []
    if not broken and not plugin and not raised:
        return None
    frames = [os.path.join(str(root), a or b) for a, b in re.findall(
        r'^(\S+\.py):\d+: in |File "([^"]+\.py)", line \d+', text, re.M)]
    frames = [f for f in frames if os.path.realpath(f).startswith(os.path.realpath(str(root)) + os.sep) and
              "site-packages" not in f]
    line = next((x[4:].strip() for x in text.splitlines() if x.startswith("E   ")), "the conftest failed")
    line = "ImportError: " + plugin.group(2) if plugin else line if broken else ": ".join(raised[-1])
    named = re.search(r"No module named '([\w.]+)'|cannot import name '(\w+)' from '([\w.]+)'", line)
    module = (named.group(1) or "{}.{}".format(named.group(3), named.group(2))) if named else None
    path = broken.group(1) if broken else os.path.join(str(root), "conftest.py")
    rel = os.path.relpath(path, str(root)).replace(os.sep, "/") if broken else "plugin " + (
        plugin.group(1) if plugin else _rel(frames[0]) if frames else "?")
    message = "{}: {} (import it inside the fixture, or fix the test side, commit, run red)".format(rel, line)
    ini = Path(root_ini(root) or os.path.join(str(root), "pytest.ini"))
    extra = re.findall(r"^\s*pythonpath\s*=\s*\[?([^\]\n]*)", ini.read_text("utf-8") if ini.is_file() else "", re.M)
    entries = [str(root)] + [os.path.join(str(root), p.strip("'\", ")) for e in extra for p in e.split()]
    inner = os.path.relpath(os.path.realpath(frames[-1]), os.path.realpath(str(root))).replace(os.sep, "/") \
        if frames else None
    return {"items": [], "results": {}, "path": entries, "errors": [{"nodeid": rel, "path": path, "exc": {
        "type": line.partition(":")[0], "message": message, "module": module, "paths": frames or [path],
        "inner": inner, "line": line}}]}


def import_home(text, scope, root, guess=False, folder=False):
    """The project file where the module or name an ImportError misses lives or would live, from the message
    (D-05 v4.6); None when it does not map into an existing project package, unless ``guess`` (then the first import
    root that exists). ``folder``: the import continues below it, so it is a package folder (H4-04)."""
    named = re.search(r"cannot import name '\w+' from '[\w.]+' \(([^()]+\.py)\)", text)
    if named:
        path = os.path.relpath(named.group(1), str(root)) if os.path.isabs(named.group(1)) else named.group(1)
        return None if path.startswith("..") else path.replace(os.sep, "/")
    module = (re.findall(r"No module named '([\w.]+)'", text) or [""])[0]
    parent = module.rpartition(".")[0].replace(".", "/")
    base = next((b for b in scope.roots if parent and os.path.isdir(os.path.join(str(root), *(b + parent).split(
        "/")))), None) if module else None
    base = base if base is not None or not (guess and module) else next(
        (b for b in scope.roots if b and "test" not in b and os.path.isdir(os.path.join(str(root), b))), "")
    return None if base is None else base + module.replace(".", "/") + ("/" if folder else ".py")


def looks_like_test(path):
    return bool(re.match(r"(test_.*|.*_test)\.py$", path.rpartition("/")[2]))


def has_pytest(python):
    """True when ``<python> -c "import pytest"`` succeeds."""
    try:
        done = subprocess.run([python, "-c", "import pytest"], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


class Scope:
    """Write-scope paths and the import roots that map module names to files (D-05): the run's ``sys.path``
    entries inside the run root, then '' and 'src/'. ``src/``, ``lib/`` and root layouts work alike."""

    def __init__(self, paths, roots=()):
        self.paths = list(paths)
        self.roots = list(dict.fromkeys(list(roots) + ["", "src/"]))

    def candidates(self, module):
        rel = module.replace(".", "/")
        return [base + rel + end for base in self.roots for end in (".py", "/__init__.py")]

    def missing(self, module):
        """A missing module is in scope when its file would fall inside a write scope (or it is a package of one)."""
        rel = module.replace(".", "/") + "/"
        return any(in_scope(c, self.paths) for c in self.candidates(module)) or any(
            entry.startswith(base + rel) for base in self.roots for entry in self.paths)

    def files(self, module, folder):
        """The write-scope files a loaded module must come from, as they exist in the checkout ``folder``."""
        return [c for c in self.candidates(module) if in_scope(c, self.paths) and os.path.isfile(
            os.path.join(folder, *c.split("/")))]


def import_roots(report, root):
    """The report's ``sys.path`` entries inside ``root``, relative with a trailing slash ('' for the root)."""
    base, found = os.path.realpath(str(root)), []
    for entry in report.get("path") or []:
        rel = os.path.relpath(entry, base)
        if rel == ".":
            found.append("")
        elif rel != ".." and not rel.startswith(".." + os.sep) and not os.path.isabs(rel):
            found.append(rel.replace(os.sep, "/") + "/")
    return found


BASES = []


def _rel(text):
    """Text with the checkout folder taken out, so paths read as repository paths (S03, E09, E11)."""
    for base in BASES:
        text = text.replace(base + os.sep, "")
    return text


def project_frames(run_root, classifier):
    """A function: absolute frame path -> file class, or None for frames outside the checkout."""
    base = os.path.realpath(str(run_root))
    BASES[:] = [base, str(run_root)]

    def frame_class(path):
        if not os.path.isabs(path):
            return None
        full = os.path.realpath(path)
        if not full.startswith(base + os.sep):
            return None
        return classifier.of(os.path.relpath(full, base).replace(os.sep, "/"))
    return frame_class


def classify(exc, scope, frame_class=None):
    """Failure class of an exception record (D-05).

    ASSERTION: AssertionError or pytest's Failed (pytest.raises/warns not raised, pytest.fail), when the innermost
    frame from a project file is not in a src file, or any exception of the wrong type escaping a raises/warns or
    assertRaises block; an AssertionError raised in src is ERROR.
    """
    if not exc:
        return "ERROR"
    kind = exc.get("type")
    if exc.get("escaped"):
        return "ASSERTION"
    if kind in ("AssertionError", "Failed"):
        classes = [c for c in (frame_class(p) for p in exc.get("paths", [])) if c] if frame_class else []
        return "ERROR" if classes and classes[-1] == "src" else "ASSERTION"
    if kind == "NotImplementedError":
        return "NOT_IMPLEMENTED"
    if kind in ("ImportError", "ModuleNotFoundError", "AttributeError") and exc.get("module"):
        if scope.missing(exc["module"]):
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


def collect(run, root, paths, frame_class=None):
    """Collect the project's tests, one item per test function (parametrized cases are one test, F16).

    Returns (items, report, scope): items carry tokens, all node IDs, a combined identity and any collection error;
    the report carries the file digests and the result-changing code the plugin found; the scope maps modules.
    """
    report, _argv = run.pytest(root, ["--collect-only"])
    scope = Scope(paths, import_roots(report, root))
    functions = {}
    for item in report["items"]:
        base = item["nodeid"].split("[")[0]
        entry = functions.setdefault(base, {"nodeid": base, "nodeids": [], "tokens": set(), "skip": False,
                                            "error": None, "parts": [], "around": []})
        entry["nodeids"].append(item["nodeid"])
        entry["tokens"] |= tokens_of(item["function"], item["sc"])
        entry["skip"] = entry["skip"] or bool(SKIP_MARKS & set(item["markers"]))
        entry["parts"].append(item.get("identity") or "")
        entry["around"] = sorted(set(entry["around"]) | set(item.get("around") or []))
    items = []
    for entry in functions.values():
        entry["identity"] = sha("".join(sorted(entry.pop("parts"))))[:16]
        items.append(entry)
    for error in report["errors"]:
        exc, line = error["exc"], error["exc"].pop("line", None)  # a conftest or plugin did not load
        inner, home = exc.pop("inner", None), import_home(line or "", scope, root)
        if line and home and (in_scope(home, scope.paths) or not frame_class or frame_class(os.path.join(
                str(root), home)) not in TEST_SIDE):  # judged by where the missing name lives (V03, H3-01)
            exc["message"] = "{}: {}".format(home, line)
        elif line and not home and inner and in_scope(inner, scope.paths):  # other errors: the innermost frame
            exc["message"] = "{}: {}: fix the code in the write scope".format(inner, line)
        rel = os.path.relpath(error["path"], str(root)).replace(os.sep, "/") if error["path"] else error["nodeid"]
        failure = {"path": rel, "exc": error["exc"], "class": classify(error["exc"], scope, frame_class)}
        report.setdefault("failures", []).append(failure)
        below = os.path.dirname(os.path.join(str(root), rel))
        files = [rel] if not rel.endswith("conftest.py") else sorted(os.path.relpath(os.path.join(d, f), str(
            root)).replace(os.sep, "/") for d, _s, fs in os.walk(below) for f in fs if looks_like_test(f))
        for path, (name, marks, scs, _check) in [(f, t) for f in files for t in static_tests(root, f)]:
            items.append({"nodeid": "{}::{}".format(path, name), "nodeids": [], "tokens": tokens_of(name, scs),
                          "skip": bool(SKIP_MARKS & marks), "error": failure, "identity": None})
    return items, report, scope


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


def _merge(results):
    """One result for a test function from its parametrized cases: the first failure, else a pass."""
    if any(r is None for r in results) or not results:
        return None
    failed = next((r for r in results if r.get("outcome") != "passed" or r.get("xfail")), None)
    return failed or {"outcome": "passed", "xfail": False, "exc": None, "ran": all(r.get("ran") for r in results)}


def execute(run, root, by_token, repeats, ordered=False):
    """Run the selected tests; tokens with ``repeat`` n run n times, each round in a fresh process.

    Returns (token -> list of result dicts, one per round; argvs; meta with the environment, the imported modules
    by name and the result-changing code found). Tests with collection errors are not run.
    """
    runnable = {token: item for token, item in by_token.items() if not item["error"]}
    rounds = {token: [] for token in by_token}
    argvs, meta, repeats, number = [], {"env": None, "modules": {}, "hooks": set()}, dict(repeats), 0
    while True:
        number += 1
        if ordered and number == 2:  # the full-order round's failures run twice more, alone (P2c-1b item 4)
            repeats.update({t: 3 for t in runnable if (rounds[t][:1] or [None])[0] and rounds[t][0].get(
                "outcome") == "failed"})
        chosen = [t for t in (runnable if ordered else sorted(runnable)) if repeats.get(t, 1) >= number]
        if not chosen:
            break
        report, argv = run.pytest(root, [n for t in chosen for n in runnable[t]["nodeids"]])
        argvs.append(argv)
        meta["env"], meta["real"] = report.get("env"), report.get("real")
        meta["modules"].update(report.get("modules") or {})
        meta["hooks"].update(report.get("hooks") or [])
        for token in chosen:
            rounds[token].append(_merge([report["results"].get(n) for n in runnable[token]["nodeids"]]))
    return rounds, argvs, meta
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


def summarize(by_token, rounds, scope, frame_class=None):
    """Per-token results for the run record: outcome, class, rounds and passes."""
    results = {}
    for token, item in sorted(by_token.items()):
        if item["error"]:
            results[token] = {"outcome": "error", "class": item["error"]["class"], "runs": 0, "passed": 0,
                              "message": _rel(item["error"]["exc"].get("message", ""))[:200], "own": False,
                              "error_type": item["error"]["exc"].get("type"), "where": item["error"]["path"]}
            continue
        runs = [r for r in rounds[token] if r]
        passed = sum(1 for r in runs if r.get("outcome") == "passed" and not r.get("xfail"))
        exc = (next((r for r in runs if r.get("outcome") == "failed"), None) or {}).get("exc")
        at = [p for p in (exc or {}).get("paths", []) if frame_class and frame_class(p)]
        frames = list(zip((exc or {}).get("paths", []), (exc or {}).get("frames") or []))
        inner = [(p, f) for p, f in frames if frame_class and frame_class(p) not in (None, "src")][-1:]
        results[token] = {"outcome": "passed" if runs and passed == len(runs) else "failed",
                          "class": classify(exc, scope, frame_class) if exc else None, "runs": len(runs),
                          "passed": passed, "type": (exc or {}).get("type"), "at": _rel(at[-1]) if at else None,
                          "message": _rel((exc or {}).get("message", ""))[:200]}
        if inner:  # the innermost project frame outside src: its line, and whether it is the test's own (§1.7)
            results[token].update(inner="{}:{}".format(_rel(inner[0][0]), inner[0][1][0]), own=inner[0][1][1])
    return results
