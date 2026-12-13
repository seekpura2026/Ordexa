"""pytest plugin loaded by Ordexa with ``-p ordexa_pytest_plugin`` (on the child's PYTHONPATH only).

It writes a JSON report to the path in ``ORDEXA_REPORT``: collected items with markers,
per-test outcomes with exception type, message, missing module and traceback paths,
collection errors, the environment (interpreter, versions, loaded plugins) and the file of every
imported module. Ordexa reads this report; it never parses pytest's human output.
Python 3.9+, standard library and pytest only.
"""
import importlib.util
import json
import os
import platform
import re
import sys

import pytest

REPORT = {"items": [], "results": {}, "errors": [], "pytest": pytest.__version__}
MODULE_ATTR = re.compile(r"module '([\w.]+)' has no attribute")


def describe(error, traceback_entries=()):
    """Exception facts: type, message, missing module (import or module-attribute errors), paths."""
    info = {"type": type(error).__name__, "message": str(error)[:500], "module": None,
            "paths": [str(path) for path in traceback_entries]}
    if isinstance(error, ImportError):
        info["module"] = error.name
    elif isinstance(error, AttributeError):
        match = MODULE_ATTR.search(str(error))
        info["module"] = match.group(1) if match else None
    return info


def pytest_configure(config):
    config.addinivalue_line("markers", "sc(id): Ordexa scenario token, e.g. sc('SC-0012')")


def pytest_collection_finish(session):
    for item in session.items:
        function = getattr(item, "originalname", None) or item.name.split("[")[0]
        REPORT["items"].append({
            "nodeid": item.nodeid, "name": item.name, "function": function,
            "path": str(item.fspath), "markers": sorted({mark.name for mark in item.iter_markers()}),
            "sc": [str(mark.args[0]) for mark in item.iter_markers("sc") if mark.args]})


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
    REPORT["env"] = {"python": sys.executable, "version": platform.python_version(), "pytest": pytest.__version__,
                     "plugins": sorted(str(name) for name, _p in session.config.pluginmanager.list_name_plugin())}
    REPORT["modules"] = sorted({getattr(module, "__file__", None) or "" for module in list(sys.modules.values())}
                               - {""})
    target = os.environ.get("ORDEXA_REPORT")
    if target:
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(REPORT, handle)
