"""pytest plugin loaded by Ordexa with ``-p ordexa_pytest_plugin`` (on the child's PYTHONPATH only).

It writes a JSON report to the path in ``ORDEXA_REPORT``: collected items with markers and a test identity,
a digest of each scenario test file outside its scenario test functions, per-test outcomes with exception
facts, collection errors, the environment, the file of every imported module, and the result-changing code
that came from project files (hook implementations, autouse fixtures, replaced pytest or project functions).
Ordexa reads this report; it never parses pytest's human output. Python 3.9+, standard library and pytest only.
"""
import hashlib
import importlib.util
import inspect
import json
import os
import platform
import re
import sys
import types

import pytest

REPORT = {"items": [], "results": {}, "errors": [], "pytest": pytest.__version__, "hooks": [], "files": {}}
MODULE_ATTR = re.compile(r"module '([\w.]+)' has no attribute")
TOKEN = re.compile(r"__SC_\d+$")
ADDRESS = re.compile(r"0x[0-9a-fA-F]+")
HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = []


def _project(path):
    """The path relative to the run root, or None for files outside it (stdlib, site-packages, this plugin)."""
    if not ROOT or not path or not os.path.isabs(path):
        return None
    full = os.path.realpath(path)
    if not full.startswith(ROOT[0] + os.sep) or "site-packages" in full or full.startswith(HERE):
        return None
    return os.path.relpath(full, ROOT[0]).replace(os.sep, "/")


def describe(error, traceback_entries=()):
    """Exception facts: type, message, missing module, paths, and whether it escaped a raises/warns block."""
    info = {"type": type(error).__name__, "message": str(error)[:500], "module": None,
            "paths": [str(path) for path in traceback_entries],
            "escaped": bool(getattr(error, "_ordexa_escaped", False))}
    if isinstance(error, ImportError):
        info["module"] = error.name
    elif isinstance(error, AttributeError):
        match = MODULE_ATTR.search(str(error))
        info["module"] = match.group(1) if match else None
    return info


def _mark_escapes(cls):
    """An exception of the wrong type escaping a pytest.raises/warns or assertRaises block is the test's own
    assertion failing: mark it so Ordexa classifies it as ASSERTION."""
    original = cls.__exit__

    def __exit__(self, exc_type, exc_val, exc_tb):
        result = original(self, exc_type, exc_val, exc_tb)
        if exc_val is not None and not result:
            try:
                exc_val._ordexa_escaped = True
            except Exception:  # noqa: B902 - some exceptions take no attributes; they stay unmarked
                pass
        return result
    cls.__exit__ = __exit__


def _install_marks():
    for module_name, class_name in (("_pytest.raises", "RaisesExc"), ("_pytest.python_api", "RaisesContext"),
                                    ("_pytest.recwarn", "WarningsChecker"), ("unittest.case", "_AssertRaisesContext"),
                                    ("unittest.case", "_AssertWarnsContext")):
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        if hasattr(module, class_name):
            _mark_escapes(getattr(module, class_name))


def _const(value):
    if isinstance(value, types.CodeType):
        return _code(value)
    if isinstance(value, frozenset):
        return "frozenset" + repr(sorted(repr(v) for v in value))
    return repr(value)


def _code(code, skip=0):
    return "|".join([code.co_code.hex(), repr(code.co_names)] + [_const(c) for c in code.co_consts[skip:]])


def identity(item):
    """Hash of the test as collected: code object (without name and docstring), defaults, params, markers."""
    function = getattr(getattr(item, "obj", None), "__func__", getattr(item, "obj", None))
    code = getattr(function, "__code__", None)
    if code is None:
        return None
    doc = function.__doc__
    skip = 1 if doc is not None and code.co_consts and code.co_consts[0] == doc else 0
    callspec = getattr(item, "callspec", None)
    marks = sorted((m.name, repr(m.args), repr(sorted(m.kwargs.items()))) for m in item.iter_markers())
    text = "\n".join([_code(code, skip), repr(function.__defaults__), repr(function.__kwdefaults__),
                      repr(sorted((callspec.params if callspec else {}).items())), repr(marks)])
    return hashlib.sha256(ADDRESS.sub("0x", text).encode("utf-8")).hexdigest()[:16]


def _file_digests(scenario):
    """For each scenario test file: a digest of its source outside the collected scenario test functions."""
    ranges = {}
    for function in scenario:
        try:
            lines, start = inspect.getsourcelines(function)
            path = inspect.getsourcefile(function)
        except (OSError, TypeError):
            continue
        ranges.setdefault(path, set()).update(range(start, start + len(lines)))
    for path, skip in ranges.items():
        rel = _project(path)
        if rel is None:
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            kept = [line for number, line in enumerate(handle, 1) if number not in skip]
        REPORT["files"][rel] = hashlib.sha256("".join(kept).encode("utf-8")).hexdigest()[:16]


def _code_file(value):
    value = getattr(value, "__func__", value)
    if isinstance(value, type):
        return None
    code = getattr(value, "__code__", None)
    return code.co_filename if isinstance(code, types.CodeType) else None


def _scan(session):
    """Result-changing code from project files: hook implementations, conftest autouse fixtures, replaced pytest
    functions and replaced functions of project modules (each reported as kind:name@file)."""
    found = set(REPORT["hooks"])
    hook = session.config.pluginmanager.hook
    for name in dir(hook):
        caller = getattr(hook, name)
        for impl in getattr(caller, "get_hookimpls", lambda: [])():
            rel = _project(_code_file(impl.function))
            if rel:
                found.add("hook:{}@{}".format(name, rel))
    manager = getattr(session, "_fixturemanager", None)
    for names in getattr(manager, "_nodeid_autousenames", {}).values():
        for fixture in names:
            for definition in getattr(manager, "_arg2fixturedefs", {}).get(fixture, ()):
                rel = _project(_code_file(definition.func))
                if rel:
                    found.add("autouse:{}@{}".format(fixture, rel))
    for module_name, module in list(sys.modules.items()):
        top = module_name.split(".")[0]
        own = _project(getattr(module, "__file__", None))
        if top not in ("_pytest", "pytest", "pluggy") and own is None:
            continue
        for attr, value in list(vars(module).items()):
            members = [(attr, value)]
            if isinstance(value, type) and value.__module__ == module_name:
                members += [("{}.{}".format(attr, k), v) for k, v in list(vars(value).items())]
            for label, member in members:
                rel = _project(_code_file(member))
                if rel and own is None:
                    found.add("patched:{}:{}@{}".format(module_name, label, rel))
                elif rel and own and rel != own:
                    found.add("replaced:{}:{}@{}".format(module_name, label, rel))
    REPORT["hooks"] = sorted(found)


def pytest_configure(config):
    config.addinivalue_line("markers", "sc(id): Ordexa scenario token, e.g. sc('SC-0012')")
    ROOT[:] = [os.path.realpath(str(config.rootpath))]
    _install_marks()


def pytest_collection_finish(session):
    scenario = []
    for item in session.items:
        function = getattr(item, "originalname", None) or item.name.split("[")[0]
        sc = [str(mark.args[0]) for mark in item.iter_markers("sc") if mark.args]
        REPORT["items"].append({
            "nodeid": item.nodeid, "name": item.name, "function": function, "path": str(item.fspath),
            "markers": sorted({mark.name for mark in item.iter_markers()}), "sc": sc, "identity": identity(item)})
        if sc or TOKEN.search(function):
            scenario.append(getattr(getattr(item, "obj", None), "__func__", getattr(item, "obj", None)))
    _file_digests([f for f in scenario if f is not None])
    _scan(session)


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    outcome = yield
    report = outcome.get_result()
    if not report.failed:
        return
    path = str(getattr(collector, "fspath", ""))
    info = {"type": "CollectError", "message": str(report.longrepr)[-500:], "module": None, "paths": [path]}
    if path.endswith(".py"):
        try:
            spec = importlib.util.spec_from_file_location("_ordexa_probe", path)
            spec.loader.exec_module(importlib.util.module_from_spec(spec))
        except BaseException as error:  # noqa: B902 - any import-time failure is the fact we report
            frames = []
            trace = error.__traceback__
            while trace is not None:
                frames.append(trace.tb_frame.f_code.co_filename)
                trace = trace.tb_next
            info = describe(error, frames)
    REPORT["errors"].append({"nodeid": report.nodeid, "path": path, "exc": info})


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    entry = REPORT["results"].setdefault(item.nodeid, {"outcome": "passed", "when": "call", "xfail": False,
                                                        "exc": None, "ran": False})
    if report.when == "call":
        entry["ran"] = True
    if hasattr(report, "wasxfail"):
        entry["xfail"] = True
    if entry["outcome"] != "passed":
        return
    if report.failed or report.skipped:
        entry["outcome"] = "failed" if report.failed else "skipped"
        entry["when"] = report.when
        if report.failed and call.excinfo is not None:
            entry["exc"] = describe(call.excinfo.value, [frame.path for frame in call.excinfo.traceback])


def pytest_sessionfinish(session):
    _scan(session)
    REPORT["env"] = {"python": os.path.realpath(sys.executable), "version": platform.python_version(),
                     "pytest": pytest.__version__,
                     "plugins": sorted(str(name) for name, _p in session.config.pluginmanager.list_name_plugin())}
    REPORT["modules"] = {name: getattr(module, "__file__", None) for name, module in list(sys.modules.items())
                         if getattr(module, "__file__", None)}
    target = os.environ.get("ORDEXA_REPORT")
    if target:
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(REPORT, handle)
