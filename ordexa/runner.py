"""Test runners (D-05, P3-3): the pytest adapter builds every command, reads the plugin's JSON report and
classifies failures; the generic JUnit adapter runs one configured argv per round and reads a fresh JUnit XML
report (docs/design/P3-adapters.md). Both check inventory and tokens, run repeats in fresh processes and prove
with a canary that the runner can report a failure.
"""
import hashlib
import json
import math
import os
import posixpath
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from ordexa import junit, secrets
from ordexa.errors import Finding, OrdexaError
from ordexa.classes import TEST_SIDE, in_scope
from ordexa.statics import static_tests
from ordexa.project import TOOL_ROOT, sha

PLUGIN_DIR = TOOL_ROOT / "ordexa_runtime"
TOKEN_NAME = re.compile(r"__(SC_\d+)$")
SKIP_MARKS = {"skip", "skipif", "xfail"}


DROPPED_ENV = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH")
DROPPED_ENV_JUNIT = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "NODE_OPTIONS", "NODE_PATH",
                     "ORDEXA_REPORT")
RESERVED_REPORT_ENV = {"PATH", "HOME", "TMPDIR", "PYTHONPATH", "NODE_OPTIONS", "NODE_PATH", "LD_PRELOAD",
                       "LD_LIBRARY_PATH", "ORDEXA_REPORT"}
JUNIT_KEYS = {"command", "filter", "report_env", "token_pattern", "timeout", "canary"}
REPORT_ENV = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MAX_BYTES = junit.DEFAULT_MAX_BYTES
INI_ORDER = (("pytest.ini", None), (".pytest.ini", None), ("pyproject.toml", "[tool.pytest.ini_options]"),
             ("tox.ini", "[pytest]"), ("setup.cfg", "[tool:pytest]"))


def interpreter(root, config):
    """The project's Python (config ``python``); a relative path with a separator is taken from the root."""
    python = config.get("python", "python3")
    if ("/" in python or "\\" in python) and not os.path.isabs(python):
        python = str(Path(root) / python)
    return python


def adapter(config):
    """The configured test adapter: ``pytest`` (default) or ``junit`` (docs/design/P3-adapters.md §1)."""
    value = config.get("runner", "pytest") if isinstance(config, dict) else "pytest"
    if value not in ("pytest", "junit"):
        raise OrdexaError("I02", ".ordexa/config.json", "runner must be \"pytest\" or \"junit\", not {!r}".format(
            value), hint=["ordexa doctor"])
    return value


def _bad_junit(message):
    raise OrdexaError("I02", ".ordexa/config.json", message, hint=["ordexa doctor"])


def _junit_argv(value, key):
    if not isinstance(value, list) or not value or not all(isinstance(x, str) and x.strip() for x in value):
        _bad_junit("{} must be a non-empty list of non-empty strings".format(key))
    if any("\x00" in x for x in value):
        _bad_junit("{} must not contain NUL characters".format(key))
    return list(value)


def validate_junit(value, where="junit"):
    """Validate one ``junit`` config object (§1.1); return it unchanged, raising I02 on schema errors."""
    if not isinstance(value, dict):
        _bad_junit("{} must be an object with a command list".format(where))
    extra = sorted(set(value) - JUNIT_KEYS)
    if extra:
        _bad_junit("unknown {} key(s): {} (allowed: {})".format(where, ", ".join(extra), ", ".join(
            sorted(JUNIT_KEYS))))
    if "command" not in value:
        _bad_junit("{}.command is required".format(where))
    _junit_argv(value["command"], where + ".command")
    if value.get("filter") is not None:
        argv = _junit_argv(value["filter"], where + ".filter")
        if not any("{pattern}" in part for part in argv):
            _bad_junit("{}.filter must contain at least one {{pattern}} placeholder".format(where))
    if value.get("report_env") is not None:
        name = value["report_env"]
        if not isinstance(name, str) or not REPORT_ENV.match(name):
            _bad_junit("{}.report_env must match ^[A-Za-z_][A-Za-z0-9_]*$".format(where))
        if name in RESERVED_REPORT_ENV:
            _bad_junit("{}.report_env may not be the reserved name {}".format(where, name))
    if value.get("token_pattern") is not None:
        pattern = value["token_pattern"]
        if isinstance(pattern, str):
            try:
                re.compile(pattern)
            except re.error as exc:
                _bad_junit("{}.token_pattern is not a valid regular expression: {}".format(where, exc))
        elif not isinstance(pattern, re.Pattern):
            _bad_junit("{}.token_pattern must be a regular expression string".format(where))
    if "timeout" in value:
        timeout = value["timeout"]
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) \
                or timeout <= 0:
            _bad_junit("{}.timeout must be a positive number".format(where))
    canary = value.get("canary")
    if canary is not None:
        if not isinstance(canary, dict) or set(canary) != {"command"}:
            _bad_junit("{}.canary must be an object with only \"command\"".format(where))
        _junit_argv(canary["command"], where + ".canary.command")
    return value


def junit_config(config):
    """The validated, normalized junit config (§1.1); raises I02 when ``config`` is not a valid junit project."""
    if not isinstance(config, dict) or adapter(config) != "junit":
        _bad_junit("runner is not junit")
    value = config.get("junit")
    if value is None:
        _bad_junit("runner is junit but the junit config object is missing")
    validate_junit(value)
    pattern = value.get("token_pattern")
    if isinstance(pattern, re.Pattern):
        token_re, source = pattern, pattern.pattern
    elif isinstance(pattern, str):
        token_re, source = re.compile(pattern), pattern
    else:
        token_re, source = None, junit.DEFAULT_TOKEN_RE
    canary = value.get("canary") or {}
    filt = value.get("filter")
    return {"command": list(value["command"]), "filter": list(filt) if filt is not None else None,
            "report_env": value.get("report_env"), "token_re": token_re,
            "pattern": source, "timeout": value.get("timeout", 1800),
            "canary": {"command": list(canary["command"])} if canary.get("command") else None}


def node_modules_dir(root):
    """The dependency directory to expose as ``node_modules``: $ORDEXA_NODE_MODULES when it is a directory (the L2
    project image sets ``/app/node_modules``), else ``<root>/node_modules`` when that is one; None otherwise."""
    for candidate in (os.environ.get("ORDEXA_NODE_MODULES"), os.path.join(str(root), "node_modules")):
        if candidate and os.path.isdir(candidate):
            return os.path.realpath(candidate)
    return None


def link_node_modules(root, target):
    """Symlink ``target/node_modules`` to ``node_modules_dir(root)`` when the target has none; return the link path
    or None (source missing, target present or symlink failure: the command then fails naturally, not hidden)."""
    dest = os.path.join(str(target), "node_modules")
    if os.path.lexists(dest):
        return None
    source = node_modules_dir(root)
    if source is None:
        return None
    try:
        os.symlink(source, dest)
    except OSError:
        return None
    return dest


def resolve_executable(root, name):
    """argv[0] resolved to an absolute executable: a path in ``root`` (with a separator) or on PATH; else None.
    A relative ``node_modules/...`` path may resolve through the checkout's symlink into the dependency directory
    ($ORDEXA_NODE_MODULES or ``root/node_modules``); ``..`` escapes are refused and pnpm/npm bin symlinks are
    accepted only when their real target lies in the checkout or that dependency directory."""
    if not isinstance(name, str) or not name:
        return None
    if ("/" in name or "\\" in name) and not os.path.isabs(name):
        base = os.path.realpath(str(root))
        rel = posixpath.normpath(name.replace("\\", "/"))
        if rel == ".." or rel.startswith("../"):
            return None
        deps = node_modules_dir(root)
        candidates = []
        if deps and (rel == "node_modules" or rel.startswith("node_modules/")):
            candidates.append(os.path.join(deps, *rel.split("/")[1:]))
        candidates.append(os.path.join(base, name))
        allowed = [base] + ([deps] if deps else [])
        for candidate in candidates:
            path = os.path.realpath(candidate)
            if any(path.startswith(area + os.sep) for area in allowed) and os.path.isfile(path) and os.access(
                    path, os.X_OK):
                return path
        return None
    return shutil.which(name)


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

    adapter = "pytest"

    def __init__(self, root, config):
        self.python = interpreter(root, config)
        self.tmp = temp_root(root, config)
        self.dropped = sorted(name for name in DROPPED_ENV if name in os.environ)
        self.label = self.python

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
                text = (done.stderr or "") + (done.stdout or "")
                report = conftest_failure(run_root, text) or ended(report_path, done.returncode) or config_failure(
                    run_root, text)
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


def create(root, config):
    """The runner for ``config``: ``Runner`` for pytest, ``JunitRunner`` for junit."""
    return JunitRunner(root, config) if adapter(config) == "junit" else Runner(root, config)


def label(root, config):
    """A short runner label for messages (the pytest interpreter, or the junit executable)."""
    if adapter(config) == "junit":
        cfg = junit_config(config)
        return resolve_executable(root, cfg["command"][0]) or cfg["command"][0]
    return interpreter(root, config)


def _case_label(case):
    return "{}::{}".format(case["classname"], case["name"]) if case.get("classname") else case["name"]


class JunitRunner:
    """Runs one configured JUnit command per round in an isolated checkout copy (docs/design/P3-adapters.md §1.2).

    No shell is used; every invocation gets a fresh temp report path, the child environment drops the runner
    variables, and the report must be a regular non-symlink file within the parser's byte limit.
    """

    adapter = "junit"

    def __init__(self, root, config):
        self.root = str(root)
        self.cfg = junit_config(config)
        self.command = self.cfg["command"]
        self.filter = self.cfg["filter"]
        self.report_env = self.cfg["report_env"]
        self.token_re = self.cfg["token_re"]
        self.pattern = self.cfg["pattern"]
        self.timeout = self.cfg["timeout"]
        self.canary_command = (self.cfg["canary"] or {}).get("command")
        self.tmp = temp_root(root, config)
        names = list(DROPPED_ENV_JUNIT) + ([self.report_env] if self.report_env else [])
        self.dropped = sorted({name for name in names if name in os.environ})

    @property
    def executable(self):
        return resolve_executable(self.root, self.command[0])

    @property
    def label(self):
        return self.executable or self.command[0]

    def fingerprint(self):
        """Environment fingerprint (§3.4): command template, filter, token pattern, report env, executable."""
        return {"runner": "junit", "command": list(self.command),
                "filter": list(self.filter) if self.filter is not None else None, "token_pattern": self.pattern,
                "report_env": self.report_env, "executable": self.executable}

    @staticmethod
    def _tail(done):
        text = done.stderr or done.stdout or ""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return secrets.redact(lines[-1] if lines else "")[:300]

    def _report_error(self, reason, done):
        tail = self._tail(done)
        message = "{} (exit {})".format(secrets.redact(reason)[:400], done.returncode)
        if tail:
            message += ": " + tail
        return OrdexaError("D02", self.label, message, hint=["ordexa doctor"])

    def _read_report(self, path):
        try:
            before = os.lstat(path)
        except FileNotFoundError:
            raise ValueError("junit command wrote no report")
        except OSError as exc:
            raise ValueError("junit report cannot be read: {}".format(exc))
        if stat.S_ISLNK(before.st_mode):
            raise ValueError("junit report is a symlink")
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("junit report is not a regular file")
        if before.st_size > MAX_BYTES:
            raise ValueError("junit report is over the {} byte limit".format(MAX_BYTES))
        try:
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        except OSError as exc:
            raise ValueError("junit report cannot be opened: {}".format(exc))
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("junit report is not a regular file")
            if info.st_size > MAX_BYTES:
                raise ValueError("junit report is over the {} byte limit".format(MAX_BYTES))
            chunks, size = [], 0
            while True:
                chunk = os.read(fd, 1 << 16)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ValueError("junit report is over the {} byte limit".format(MAX_BYTES))
                chunks.append(chunk)
            return b"".join(chunks)
        finally:
            os.close(fd)

    def invoke(self, run_root):
        """Run the configured command in ``run_root``; return ``(report, argv, raw, returncode)``."""
        return self._invoke(run_root, str(run_root), str(run_root))

    def invoke_filtered(self, run_root, names):
        """Run ``command + filter`` with ``{pattern}`` replaced by the OR-joined escaped testcase names (§8)."""
        pattern = "|".join(re.escape(name) for name in names)
        template = list(self.command) + [part.replace("{pattern}", pattern) for part in (self.filter or [])]
        return self._invoke(run_root, str(run_root), str(run_root), template)

    def _invoke(self, run_root, cwd, exe_root, command=None):
        link_node_modules(self.root, cwd)
        scratch = tempfile.mkdtemp(prefix="ordexa-run-", dir=self.tmp)
        report_path = os.path.join(scratch, "report.xml")
        try:
            template = [part.replace("{report}", report_path) for part in (command or self.command)]
            exe = resolve_executable(exe_root, template[0])
            if exe is None:
                raise OrdexaError("D02", self.label, "junit command executable not found: {}".format(
                    template[0]), hint=["ordexa doctor"])
            argv = [exe] + template[1:]
            drop = set(DROPPED_ENV_JUNIT) | ({self.report_env} if self.report_env else set())
            env = {key: value for key, value in os.environ.items() if key not in drop}
            env.update({"ORDEXA_REPORT": report_path, "PYTHONDONTWRITEBYTECODE": "1"})
            if self.report_env:
                env[self.report_env] = report_path
            try:
                done = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True,
                                      timeout=self.timeout)
            except subprocess.TimeoutExpired:
                raise OrdexaError("D02", self.label, "junit command timed out after {}s".format(self.timeout),
                                  hint=["ordexa doctor"])
            except (OSError, subprocess.SubprocessError) as exc:
                raise OrdexaError("D02", self.label, "cannot run junit command: {}".format(exc),
                                  hint=["ordexa doctor"])
            try:
                raw = self._read_report(report_path)
            except ValueError as exc:
                raise self._report_error(str(exc), done)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        try:
            report = junit.parse_report(raw, token_re=self.token_re)
        except junit.JunitError as exc:
            raise self._report_error("junit report rejected: {}".format(exc), done)
        return report, argv, raw, done.returncode

    def _parser_canary(self):
        xml = ('<testsuite name="ordexa-canary">'
               '<testcase classname="canary" name="pass [SC-9001]"/>'
               '<testcase classname="canary" name="fail [SC-9002]"><failure message="expected" '
               'type="AssertionError"/></testcase>'
               '<testcase classname="canary" name="error [SC-9003]"><error message="environment" '
               'type="RuntimeError"/></testcase>'
               '<testcase classname="canary" name="skip [SC-9004]"><skipped message="skip"/></testcase>'
               '</testsuite>')
        try:
            report = junit.parse_report(xml, token_re=self.token_re)
            statuses = [case["status"] for case in report["cases"]]
            counts = report["counts"]
            if statuses != ["passed", "failed", "error", "skipped"] or (
                    counts["total"], counts["passed"], counts["failed"], counts["error"],
                    counts["skipped"]) != (4, 1, 1, 1, 1):
                return "parser self-test gave unexpected statuses or counts"
        except ValueError as exc:
            return "parser self-test failed: {}".format(exc)
        try:
            junit.parse_report("<!DOCTYPE testsuite>" + xml, token_re=self.token_re)
            return "parser self-test accepted a DOCTYPE report"
        except junit.JunitError as exc:
            if "DOCTYPE" not in str(exc):
                return "parser self-test failed: {}".format(exc)
        return None

    def _canary_command(self):
        """Relative file arguments under the project root become absolute (canary cwd is an empty temp folder)."""
        base, out = os.path.realpath(self.root), []
        for part in self.canary_command:
            if part and not part.startswith("-") and "{report}" not in part and not os.path.isabs(part):
                candidate = os.path.realpath(os.path.join(base, part))
                if candidate.startswith(base + os.sep) and os.path.isfile(candidate):
                    part = candidate
            out.append(part)
        return out

    def canary(self):
        """Parser self-test and, when configured, a command canary: D01 when either cannot report a failure."""
        env = self.fingerprint()
        if not self.executable:
            return {"runner": "junit", "ok": False, "detail": "command executable not found: {}".format(
                self.command[0]), "env": env}
        problem = self._parser_canary()
        if problem:
            return {"runner": "junit", "ok": False, "detail": problem, "env": env}
        if not self.canary_command:
            return {"runner": "junit", "ok": True, "detail": "parser-only canary: passed", "env": env}
        folder = tempfile.mkdtemp(prefix="ordexa-junit-canary-", dir=self.tmp)
        try:
            report, _argv, _raw, _code = self._invoke(folder, folder, self.root, self._canary_command())
        except OrdexaError as exc:
            return {"runner": "junit", "ok": False, "detail": exc.findings[0].message, "env": env}
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        counts = report["counts"]
        if counts["failed"] + counts["error"] >= 1:
            return {"runner": "junit", "ok": True, "detail": "parser and command canary reported failure",
                    "env": env}
        return {"runner": "junit", "ok": False,
                "detail": "the canary command reported no failed or error case ({})".format(counts), "env": env}

    @staticmethod
    def _pairs(report):
        seen, pairs = {}, []
        for case in report["cases"]:
            base = "junit::" + (case["classname"] + "::" if case["classname"] else "") + case["name"]
            number = seen.get(base, 0) + 1
            seen[base] = number
            pairs.append((case, base if number == 1 else "{}#{}".format(base, number)))
        return pairs

    @staticmethod
    def _detail(case, nodeid, missing=None):
        if case is None:
            message = missing or "token missing from JUnit report"
            return {"outcome": "error", "ran": False, "xfail": False, "type": None, "message": message,
                    "first": message, "where": nodeid}
        status = case["status"]
        if status == "passed":
            return {"outcome": "passed", "ran": True, "xfail": False}
        if status == "skipped":
            return {"outcome": "skipped", "ran": False, "xfail": False}
        message = case.get("message")
        if message is None and case.get("text"):
            lines = [line for line in str(case["text"]).splitlines() if line.strip()]
            message = lines[0] if lines else None
        message = _rel(message or "")[:200]
        kind = case.get("type")
        first = "{}: {}".format(kind, message) if kind and message else (kind or message)
        return {"outcome": status, "ran": True, "xfail": False, "type": kind, "message": message,
                "first": first, "where": case.get("classname") or nodeid}

    def execute_junit(self, run_root, tokens, repeats, known, everything=False, choose=None, ordered=False,
                      single=()):
        """Run the first round unfiltered, then map reports (§3.1-3.2). With ``junit.filter`` configured, later
        rounds run only their selected testcases and, when ``ordered``, first-round failures rerun alone twice
        (docs/design/P3-adapters.md §8)."""
        expected = set(tokens)
        rounds_count = max([1] + [int(value) for value in (repeats or {}).values()])

        def repeat_of(token):
            return max(1, int((repeats or {}).get(token, 1)))

        invocations, argvs, raws, selected, filtered_reports = [], [], [], [], {}
        report, argv, raw, _code = self.invoke(run_root)
        invocations.append(report)
        argvs.append(argv)
        raws.append(raw)
        selected.append(None)
        if self.filter:
            for number in range(2, rounds_count + 1):
                chosen = [t for t in sorted(expected) if t in report["by_token"] and repeat_of(t) >= number]
                if not chosen:
                    continue
                rep, argv, raw, _code = self.invoke_filtered(
                    run_root, [report["by_token"][t]["name"] for t in chosen])
                invocations.append(rep)
                argvs.append(argv)
                raws.append(raw)
                selected.append(set(chosen))
                filtered_reports[number] = rep
        else:
            for _ in range(rounds_count - 1):
                rep, argv, raw, _code = self.invoke(run_root)
                invocations.append(rep)
                argvs.append(argv)
                raws.append(raw)
                selected.append(None)
        first = invocations[0]
        pairs0 = self._pairs(first)
        items = [{"nodeid": nodeid, "nodeids": [nodeid],
                  "tokens": {case["token"]} if case["token"] else set(),
                  "skip": case["status"] == "skipped", "error": None, "identity": None, "around": []}
                 for case, nodeid in pairs0]
        report_meta = {"deselected": [], "selection": ""}
        by_token, found, unknown = inventory(items, expected, known, report_meta)
        listed = {}
        if everything:
            if choose is not None:
                by_token, listed = choose(items, by_token)
            else:
                for item in items:
                    if not item["tokens"] and not item["error"]:
                        by_token[item["nodeid"]] = item
        found = list(found)
        report_pairs = [self._pairs(rep) for rep in invocations]
        node_of = [{id(case): nodeid for case, nodeid in pairs} for pairs in report_pairs]
        seen = set()
        for token in expected:
            if token not in first["by_token"] and token not in first.get("duplicates", {}):
                seen.add((token, "missing"))
        for token in first.get("duplicates", {}):
            seen.add((token, "duplicate"))
        for token in first.get("skipped_tokens", []):
            if token in expected:
                seen.add((token, "skipped"))
        for index, rep in enumerate(invocations):
            allowed = expected if selected[index] is None else selected[index]
            if not junit.validate(rep, allowed):
                continue
            scoped = selected[index]
            nodes = node_of[index]
            for token, cases in sorted(rep.get("duplicates", {}).items()):
                if scoped is not None and token not in scoped:
                    continue
                if (token, "duplicate") in seen:
                    continue
                seen.add((token, "duplicate"))
                names = [nodes.get(id(case), _case_label(case)) for case in cases]
                found.append(Finding("E07", token, "token {} is on {} tests: {}".format(
                    token, len(cases), ", ".join(names))))
            for token in rep.get("skipped_tokens", []):
                if scoped is not None and token not in scoped:
                    continue
                if (token, "skipped") in seen:
                    continue
                seen.add((token, "skipped"))
                if token in expected and token in by_token:
                    continue
                case = rep["by_token"][token]
                found.append(Finding("E07", nodes.get(id(case), _case_label(case)),
                                     "scenario test is marked skip or xfail"))
            for token in sorted(allowed):
                if token in rep["by_token"] or token in rep.get("duplicates", {}):
                    continue
                if (token, "missing") in seen or token in by_token:
                    seen.add((token, "missing"))
                    continue
                seen.add((token, "missing"))
                found.append(Finding("E07", token, "no test carries token {}".format(token)))

        def detail_for(rep, key, item):
            case = rep["by_token"].get(key)
            if case is None:
                why = ("token appears on multiple testcases in this round"
                       if key in rep.get("duplicates", {}) else "token missing from JUnit report")
                return self._detail(None, item["nodeid"], why)
            return self._detail(case, item["nodeid"])

        rounds, details = {}, {}
        for key, item in sorted(by_token.items()):
            if key in expected:
                repeat = repeat_of(key)
                if self.filter:
                    reps = [first] + [filtered_reports[number] for number in range(2, repeat + 1)]
                else:
                    reps = [invocations[min(index, len(invocations) - 1)] for index in range(repeat)]
                rlist, dlist = [], []
                for rep in reps:
                    detail = detail_for(rep, key, item)
                    rlist.append({name: detail[name] for name in ("outcome", "ran", "xfail")})
                    dlist.append(detail)
                rounds[key], details[key] = rlist, dlist
            else:
                case = next((case for case, nodeid in pairs0 if nodeid == key), None)
                detail = self._detail(case, key)
                rounds[key] = [{name: detail[name] for name in ("outcome", "ran", "xfail")}]
                details[key] = [detail]
        alone_reports = []
        if self.filter and ordered:
            live = set(single or ())
            alone = [key for key in sorted(expected) if key in by_token and key in first["by_token"]
                     and key not in live and first["by_token"][key]["status"] == "failed"]
            for key in alone:
                name = first["by_token"][key]["name"]
                for _again in range(2):
                    rep, argv, raw, _code = self.invoke_filtered(run_root, [name])
                    alone_reports.append(rep)
                    argvs.append(argv)
                    raws.append(raw)
                    detail = detail_for(rep, key, by_token[key])
                    rounds[key].append({name: detail[name] for name in ("outcome", "ran", "xfail")})
                    details[key].append(detail)
        counts = {}
        for rep in invocations + alone_reports:
            for name, value in rep["counts"].items():
                counts[name] = counts.get(name, 0) + value
        raw = b"".join(raws)
        native = {"format": "junit", "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()[:16],
                  "counts": counts}
        return {"items": items, "report": report_meta, "by_token": by_token, "findings": found,
                "unknown": unknown, "listed": listed, "rounds": rounds, "details": details,
                "results": _summarize_junit(by_token, details), "argvs": argvs,
                "meta": {"env": None, "modules": {}, "hooks": set(), "real": []}, "native_report": native}


def ended(report_path, code):
    """A pytest process that ended without a report (``os._exit``, a crash, a kill) after it started a test or a
    file: a report naming the last one (P2c-1c item 2); None when nothing had started."""
    try:
        started = Path(report_path + ".started").read_text("utf-8").splitlines()
    except OSError:
        return None
    if not started:
        return None
    kind, _sep, node = started[-1].partition(" ")
    return {"items": [], "results": {}, "errors": [], "path": [], "ended": {"kind": kind, "node": node, "exc": {
        "type": "ProcessExit", "message": "the test process ended (exit code {}) while {} ran".format(
            code, "this test" if kind == "item" else "this file was imported"), "module": None, "paths": [
                node.partition("::")[0]] if kind == "collect" else [], "lines": []}}}


def config_failure(root, text):
    """pytest refused to start because of the project's test config (an unknown option in ``addopts``, a bad ini
    value): a failure of the config file with pytest's first error line (P2c-2 carried item 4); or None."""
    found = re.search(r"(?:^|: )error: (.+)$", text, re.M) or re.search(r"^ERROR: (.+)$", text, re.M)
    line, ini = found.group(1).strip() if found else None, root_ini(root)
    if not line or not ini:
        return None
    rel = os.path.relpath(ini, str(root)).replace(os.sep, "/")
    return {"items": [], "results": {}, "path": [], "config_error": "{}: {}".format(rel, line), "errors": [{
        "nodeid": rel, "path": ini, "exc": {"type": "ConfigError", "message": line, "module": None, "paths": [ini],
                                             "lines": []}}]}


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
    if exc.get("escaped"):  # missing code escaping a raises block is still missing code (P2c-1c item 9)
        missing = kind == "NotImplementedError" or kind in ("ImportError", "ModuleNotFoundError") and exc.get(
            "module") and scope.missing(exc["module"])
        return "NOT_IMPLEMENTED" if missing else "ASSERTION"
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
    ignored, gone = [], []
    for _attempt in range(20):  # a file that ends the process at import is a failure of its own (P2c-1c item 2)
        report, _argv = run.pytest(root, ["--collect-only"] + ["--ignore=" + p for p in ignored])
        end = report.get("ended")
        if not end or end["kind"] != "collect" or end["node"] in ignored:
            break
        ignored.append(end["node"])
        gone.append({"nodeid": end["node"], "path": end["node"], "exc": end["exc"]})
    report["errors"] = list(report.get("errors") or []) + gone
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
        failure = {"path": rel, "exc": error["exc"], "class": classify(error["exc"], scope, frame_class),
                   "first": line or "{}: {}".format(exc.get("type"), _first(exc.get("message"))),
                   "origin": origin(exc, frame_class, root) or inner or rel}
        report.setdefault("failures", []).append(failure)
        below = os.path.dirname(os.path.join(str(root), rel))
        files = [rel] if not rel.endswith("conftest.py") else sorted(os.path.relpath(os.path.join(d, f), str(
            root)).replace(os.sep, "/") for d, _s, fs in os.walk(below) for f in fs if looks_like_test(f))
        for path, (name, marks, scs, _check) in [(f, t) for f in files for t in static_tests(root, f)]:
            items.append({"nodeid": "{}::{}".format(path, name), "nodeids": [], "tokens": tokens_of(name, scs),
                          "skip": bool(SKIP_MARKS & marks), "error": failure, "identity": None})
    return items, report, scope


def _first(message):
    return (_rel(message or "").strip().splitlines() or [""])[0]


def origin(exc, frame_class, root=None):
    """The innermost project frame of a failure, "path:line" (P2c-1c item 1), or None."""
    lines = (exc or {}).get("lines") or [f[0] for f in (exc or {}).get("frames") or []]
    found = [(p, l) for p, l in zip((exc or {}).get("paths") or [], list(lines) + [None] * 99) if frame_class and (
        frame_class(p if os.path.isabs(p) or root is None else os.path.join(str(root), p)))]
    if not found:
        return None
    path, line = found[-1]
    return _rel(path).replace(os.sep, "/") + (":{}".format(line) if line else "")


def deselected(report):
    """[(node ID, tokens)] of the tests the project's test config deselects, and the setting as written."""
    return [(d["nodeid"], tokens_of(d["function"], d["sc"])) for d in report.get("deselected") or []], report.get(
        "selection") or "addopts"


def inventory(items, expected, known, report=None):
    """E07 inventory check. Returns (token -> item, findings, unknown tokens). A test the test config deselects is
    named so, with the setting, at every stage (P2c-2 carried item 1)."""
    found, by_token = [], {}
    dropped, setting = deselected(report or {})
    for token in sorted(expected):
        tests = [item for item in items if token in item["tokens"]]
        off = [n for n, carried in dropped if token in carried]
        if not tests and (report or {}).get("config_error"):
            found.append(Finding("E07", token, "the test run did not start ({}): fix the test config, commit, "
                                 "run again".format(report["config_error"])))
        elif not tests and off:
            found.append(Finding("E07", token, "{} is deselected by the test config ({}): remove that selection, "
                                 "commit, ordexa run red".format(off[0], setting)))
        elif not tests:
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
    failed = next((r for r in results if r.get("outcome") == "failed"), None) or next((  # P2c-1c item 3
        r for r in results if r.get("outcome") != "passed" or r.get("xfail")), None)
    return failed or {"outcome": "passed", "xfail": False, "exc": None, "ran": all(r.get("ran") for r in results)}


def execute(run, root, by_token, repeats, ordered=False, single=()):
    """Run the selected tests; tokens with ``repeat`` n run n times, each round in a fresh process. In an ordered
    run a first-round failure runs twice more alone unless it is in ``single`` (env=live tokens: P3-live v1).

    Returns (token -> list of result dicts, one per round; argvs; meta with the environment, the imported modules
    by name and the result-changing code found). Tests with collection errors are not run.
    """
    runnable = {token: item for token, item in by_token.items() if not item["error"]}
    rounds = {token: [] for token in by_token}
    argvs, meta = [], {"env": None, "modules": {}, "hooks": set()}
    order = list(runnable) if ordered else sorted(runnable)

    def one_round(chosen):
        results = _run(run, root, [n for t in chosen for n in runnable[t]["nodeids"]], argvs, meta)
        for token in chosen:
            rounds[token].append(_merge([results.get(n) for n in runnable[token]["nodeids"]]))

    alone = []
    for number in range(1, max([repeats.get(t, 1) for t in order] + [1]) + 1):
        chosen = [t for t in order if repeats.get(t, 1) >= number and t not in alone]
        if chosen:
            one_round(chosen)
        if ordered and number == 1:  # each full-order failure runs twice more in its own process (P2c-1c item 4)
            alone = [t for t in order if t not in single and rounds[t] and rounds[t][0] and rounds[t][0].get(
                "outcome") == "failed"]
    for token in alone:
        for _again in range(2):
            one_round([token])
    return rounds, argvs, meta


def _run(run, root, nodeids, argvs, meta):
    """Results of one round; a test that ends the process fails, and the tests after it run in a new one."""
    results, todo = {}, list(nodeids)
    while todo:
        report, argv = run.pytest(root, todo)
        argvs.append(argv)
        meta["env"], meta["real"] = report.get("env") or meta["env"], report.get("real") or meta.get("real")
        meta["modules"].update(report.get("modules") or {})
        meta["hooks"].update(report.get("hooks") or [])
        results.update(report.get("results") or {})
        end = report.get("ended")
        if not end or end["kind"] != "item" or end["node"] not in todo:
            break
        results[end["node"]] = {"outcome": "failed", "when": "call", "xfail": False, "ran": True, "exc": dict(
            end["exc"], paths=[os.path.join(str(root), end["node"].partition("::")[0])])}
        todo = [n for n in todo if n not in results]
    return results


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


def _summarize_junit(by_token, details):
    """Per-token results of the JUnit adapter (§3.1): outcome, class, runs, passed and failure details."""
    results = {}
    for key, item in sorted(by_token.items()):
        if item.get("error"):
            error = item["error"]
            results[key] = {"outcome": "error", "class": error.get("class", "ERROR"), "runs": 0, "passed": 0,
                            "message": error.get("first", ""), "type": None, "where": error.get("path"),
                            "first": error.get("first", "")}
            continue
        found = list(details.get(key) or [])
        runs = len(found)
        passed = sum(1 for d in found if d.get("outcome") == "passed" and not d.get("xfail"))
        failed = next((d for d in found if d.get("outcome") == "failed"), None)
        errored = next((d for d in found if d.get("outcome") == "error"), None)
        skipped = next((d for d in found if d.get("outcome") == "skipped"), None)
        if failed is not None:
            outcome, cls, pick = "failed", "ASSERTION", failed
        elif errored is not None:
            outcome, cls, pick = "error", "ERROR", errored
        elif skipped is not None:
            outcome, cls, pick = "skipped", None, skipped
        elif runs and passed == runs:
            outcome, cls, pick = "passed", None, None
        else:
            outcome, cls, pick = "failed", None, None
        entry = {"outcome": outcome, "class": cls, "runs": runs, "passed": passed, "type": None,
                 "message": None}
        if pick is not None:
            entry.update(type=pick.get("type"), message=pick.get("message") or "", where=pick.get("where"),
                         first=pick.get("first") or "")
        results[key] = entry
    return results


def summarize(by_token, rounds, scope, frame_class=None, details=None):
    """Per-token results for the run record: outcome, class, rounds and passes."""
    if details is not None:
        return _summarize_junit(by_token, details)
    results = {}
    for token, item in sorted(by_token.items()):
        if item["error"]:
            results[token] = {"outcome": "error", "class": item["error"]["class"], "runs": 0, "passed": 0,
                              "message": _rel(item["error"]["exc"].get("message", ""))[:200], "own": False,
                              "error_type": item["error"]["exc"].get("type"), "where": item["error"]["path"],
                              "origin": item["error"].get("origin"), "first": item["error"].get("first")}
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
        if exc:  # where the failure comes from, and its first line (P2c-1c item 1)
            results[token].update(origin=origin(exc, frame_class), first="{}: {}".format(exc.get("type"), _first(
                exc.get("message"))))
        if inner:  # the innermost project frame outside src: its line, and whether it is the test's own (§1.7)
            results[token].update(inner="{}:{}".format(_rel(inner[0][0]), inner[0][1][0]), own=inner[0][1][1])
    return results
