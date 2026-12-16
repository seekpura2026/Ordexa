"""pytest plugin loaded by Ordexa with ``-p ordexa_pytest_plugin`` (on the child's PYTHONPATH only).

It writes a JSON report to the path in ``ORDEXA_REPORT``: collected items with markers and a test identity,
an AST digest of each scenario test file outside its scenario test functions, per-test outcomes with exception
facts, collection errors, the environment, ``sys.path``, the file of every imported module, and result-changing
code not from the real stdlib or site-packages (hook implementations, autouse fixtures, replaced pytest
functions, and names of project modules that no longer refer to what the module's own source defines).
Ordexa reads this report; it never parses pytest's human output. Python 3.9+, standard library and pytest only.
"""
import ast
import functools
import hashlib
import importlib.machinery
import importlib.util
import inspect
import json
import os
import platform
import re
import site
import sys
import sysconfig
import types
import unittest

import pytest

REPORT = {"items": [], "results": {}, "errors": [], "pytest": pytest.__version__, "hooks": [], "files": {},
          "path": []}
MODULE_ATTR = re.compile(r"module '([\w.]+)' has no attribute")
TOKEN = re.compile(r"__SC_\d+$")
ADDRESS = re.compile(r"0x[0-9a-fA-F]+")
HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = []
REAL = sorted({os.path.realpath(p) for p in [HERE, site.getusersitepackages()] + list(
    getattr(site, "getsitepackages", lambda: [])()) + [sysconfig.get_paths()[k] for k in (
        "stdlib", "platstdlib", "purelib", "platlib")]})


def _under(full, folder):
    return full == folder or full.startswith(folder.rstrip(os.sep) + os.sep)


def _project(path):
    """The path relative to the run root, or None for files outside it and for the real stdlib/site-packages."""
    if not ROOT or not path or not os.path.isabs(path):
        return None
    full = os.path.realpath(path)
    if any(_under(full, real) for real in REAL) or not _under(full, ROOT[0]):
        return None
    return os.path.relpath(full, ROOT[0]).replace(os.sep, "/")


def _origin(path):
    """Where code comes from, for hooks and autouse fixtures: a project path, the path of a file outside the
    project, '<string>' style names of code without a file, or None for the real stdlib and site-packages."""
    if path is None:
        return None
    if not os.path.isabs(path) or not os.path.isfile(path):
        return path
    full = os.path.realpath(path)
    return None if any(_under(full, real) for real in REAL) else (_project(full) or full)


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


def _unwrapped(obj):
    function = getattr(obj, "__func__", obj)
    try:
        return inspect.unwrap(function)
    except ValueError:
        return function


def _cells(function):
    """Closure cell contents (functions by their code) and mock.patch patchings of every layer of a test."""
    out, layer = [], getattr(function, "__func__", function)
    for _depth in range(20):
        for cell in getattr(layer, "__closure__", None) or ():
            try:
                value = cell.cell_contents
            except ValueError:
                continue
            code = getattr(value, "__code__", None)
            out.append(_code(code) if isinstance(code, types.CodeType) else repr(value))
        for patch in getattr(layer, "patchings", None) or ():
            out.append(repr((getattr(patch, "attribute", None), getattr(patch, "new", None), _cells(
                getattr(patch, "getter", None)))))
        if not hasattr(layer, "__wrapped__"):
            break
        layer = layer.__wrapped__
    return out


XUNIT = {"module": ("setup_module", "teardown_module", "setUpModule", "tearDownModule", "setup_function",
                    "teardown_function"), "cls": ("setup_class", "teardown_class", "setup_method", "teardown_method")}


def _where(name, func):
    """name@file:qualname; code outside the project is kept by name (D-05 v4.8, C1)."""
    rel = _project(getattr(getattr(_unwrapped(func), "__code__", None), "co_filename", None))
    return "{}@{}:{}".format(name, rel or "-", getattr(_unwrapped(func), "__qualname__", repr(func)))


def around(item):
    """What pytest and unittest run around a test from project files (D-05 v4.7), as name@file:qualname: each fixture
    of its closure as it resolves, the module's and class's xunit functions, and every TestCase attribute the class or
    a project base overrides, in any form."""
    info, found = getattr(item, "_fixtureinfo", None), set()
    for name in getattr(item, "fixturenames", []):
        defs = (info.name2fixturedefs.get(name) if info else None) or []
        found.add(_where(name, defs[-1].func) if defs else None)
    for attr, names in XUNIT.items():
        owner = getattr(item, attr, None)
        found |= {_where(n, getattr(owner, n)) for n in names if owner is not None and getattr(owner, n, None)}
    cls = getattr(item, "cls", None)
    for name in set(dir(unittest.TestCase)) | {"asyncSetUp", "asyncTearDown"} if isinstance(cls, type) and issubclass(
            cls, unittest.TestCase) else ():
        owner = next((k for k in cls.__mro__ if name in vars(k)), None)
        rel = _project(getattr(sys.modules.get(getattr(owner, "__module__", "")), "__file__", None))
        found.add("{}@{}:{}".format(name, rel, owner.__qualname__) if rel else None)
    return sorted(f for f in found if f)


def identity(item):
    """Hash of the test as collected, unwrapped (functools.wraps, mock.patch): code object (without name and
    docstring), closure cells, patchings, defaults, params, markers, and what runs around it (``around``)."""
    obj = getattr(item, "obj", None)
    function = _unwrapped(obj)
    code = getattr(function, "__code__", None)
    if code is None:
        return None
    doc = function.__doc__
    skip = 1 if doc is not None and code.co_consts and code.co_consts[0] == doc else 0
    callspec = getattr(item, "callspec", None)
    marks = sorted((m.name, repr(m.args), repr(sorted(m.kwargs.items()))) for m in item.iter_markers())
    text = "\n".join([_code(code, skip), repr(_cells(obj)), repr(function.__defaults__),
                      repr(function.__kwdefaults__), repr(sorted((callspec.params if callspec else {}).items())),
                      repr(marks), repr(around(item))])
    return hashlib.sha256(ADDRESS.sub("0x", text).encode("utf-8")).hexdigest()[:16]


def _file_digests(scenario):
    """For each file that holds collected scenario tests: a digest of its AST without positions (comments and
    blank lines do not count), leaving out the definitions of those tests."""
    names = {}
    for path, name in scenario:
        names.setdefault(path, set()).add(name)
    for path, skip in names.items():
        rel = _project(path)
        try:
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
        except (OSError, SyntaxError, ValueError):
            continue
        for node in [tree] + [n for n in tree.body if isinstance(n, ast.ClassDef)]:
            node.body = [n for n in node.body if not (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                                                      and n.name in skip)]
        if rel:
            REPORT["files"][rel] = hashlib.sha256(ast.dump(tree).encode("utf-8")).hexdigest()[:16]


def _code_file(value):
    value = getattr(value, "__func__", value)
    if isinstance(value, type):
        return None
    code = getattr(value, "__code__", None)
    return code.co_filename if isinstance(code, types.CodeType) else None


SNAP = {}


def _own_classes(module):
    """(dotted name, class) for the classes a module defines, nested ones too (N03)."""
    name = module.__name__
    stack, seen = [(n, v) for n, v in vars(module).items() if isinstance(v, type) and v.__module__ == name], set()
    while stack:
        label, cls = stack.pop()
        if id(cls) not in seen:
            seen.add(id(cls))
            yield label, cls
            stack += [(label + "." + n, v) for n, v in vars(cls).items()
                      if isinstance(v, type) and v.__module__ == name]


def _runs(member):
    """The functions a class member runs: a staticmethod's or classmethod's __func__, a property's fget, fset and
    fdel, else the member itself (N03: these descriptors are not callable on 3.9)."""
    if isinstance(member, (staticmethod, classmethod)):
        return [member.__func__]
    return [f for f in (member.fget, member.fset, member.fdel) if f] if isinstance(member, property) else [member]


class _Snapshot:
    """Import hook installed when the plugin loads (before any conftest): after a source module's body has run, keep
    its top-level bindings, so a later replacement is told apart from the module's own decorators and imports."""

    def find_spec(self, name, path=None, target=None):
        for finder in sys.meta_path:
            spec = finder.find_spec(name, path, target) if finder is not self and hasattr(finder, "find_spec") \
                else None
            if spec is not None:
                break
        else:
            return None
        loader = spec.loader
        if isinstance(loader, importlib.machinery.SourceFileLoader) and spec.origin and not any(
                _under(os.path.realpath(spec.origin), real) for real in REAL):
            run = loader.exec_module

            def exec_module(module, run=run):
                run(module)
                SNAP[module.__name__] = dict(vars(module))
                SNAP.update({"{}:{}".format(module.__name__, n): dict(vars(v)) for n, v in _own_classes(module)})
            loader.exec_module = exec_module
        return spec


sys.meta_path.insert(0, _Snapshot())


def _defs(path):
    """Names a module file defines with an undecorated def or class at module level (also inside if/try/with
    blocks) and binds nowhere else: decorators, reassignments and imports are the module's own import-time
    bindings, not replacements (D-05)."""
    try:
        with open(path, encoding="utf-8") as handle:
            stack = list(ast.parse(handle.read()).body)
    except (OSError, SyntaxError, ValueError):
        return set()
    found, bound = set(), set()
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            (bound if node.decorator_list else found).add(node.name)
        elif isinstance(node, (ast.If, ast.Try, ast.With, ast.For, ast.While)):
            stack += [n for field in ("body", "orelse", "finalbody") for n in getattr(node, field, [])]
            stack += [n for handler in getattr(node, "handlers", []) for n in handler.body]
        else:
            bound.update(n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
            bound.update((a.asname or a.name).split(".")[0] for a in getattr(node, "names", []))
    return found - bound


def _defined_in(value, module_name, path, depth=0):
    """True when ``value`` is a class of the module, or a function whose (unwrapped) code is in ``path``; a
    decorator object (click, numba and the like) counts when its callback/func is such a function."""
    if isinstance(value, type):
        return value.__module__ == module_name
    code = getattr(_unwrapped(value), "__code__", None)
    if isinstance(code, types.CodeType):
        try:
            return os.path.samefile(code.co_filename, path)
        except OSError:
            return False
    return depth == 0 and not isinstance(value, (types.BuiltinFunctionType, functools.partial)) and any(
        _defined_in(getattr(value, a), module_name, path, 1) for a in ("callback", "func", "fn", "function")
        if hasattr(value, a))


def _scan(session):
    """Result-changing code, each reported as kind:name@origin: hook implementations and autouse fixtures not
    from the real stdlib/site-packages, pytest functions replaced from project files, and names a project
    module defines that now refer to anything else (another file's function, a builtin, a partial)."""
    found = set(REPORT["hooks"])
    hook = session.config.pluginmanager.hook
    for name in dir(hook):
        caller = getattr(hook, name)
        for impl in getattr(caller, "get_hookimpls", lambda: [])():
            origin = _origin(_code_file(impl.function))
            if origin:
                found.add("hook:{}@{}".format(name, origin))
    manager = getattr(session, "_fixturemanager", None)
    for names in getattr(manager, "_nodeid_autousenames", {}).values():
        for fixture in names:
            for definition in getattr(manager, "_arg2fixturedefs", {}).get(fixture, ()):
                origin = _origin(_code_file(definition.func))
                if origin and ".py" not in (getattr(definition, "baseid", "") or ""):
                    found.add("autouse:{}@{}".format(fixture, origin))
    for module_name, module in list(sys.modules.items()):
        path = getattr(module, "__file__", None)
        own = _project(path)
        if module_name.split(".")[0] in ("_pytest", "pytest", "pluggy"):
            for attr, value in list(vars(module).items()):
                members = [(attr, value)]
                if isinstance(value, type) and value.__module__ == module_name:
                    members += [("{}.{}".format(attr, k), v) for k, v in list(vars(value).items())]
                for label, member in members:
                    rel = _project(_code_file(member))
                    if rel:
                        found.add("patched:{}:{}@{}".format(module_name, label, rel))
        elif own and own.endswith(".py"):
            snap = SNAP.get(module_name)
            names = [n for n, v in vars(module).items() if n in snap and v is not snap[n] and callable(v)] \
                if snap else _defs(path)
            for name in names:
                if name in vars(module) and not _defined_in(vars(module)[name], module_name, path):
                    found.add("replaced:{}:{}@{}".format(module_name, name, own))
            for cls, value in list(_own_classes(module)):  # members of the module's own classes (F20, N03)
                members = SNAP.get("{}:{}".format(module_name, cls))
                for name, member in (list(vars(value).items()) if members else []):
                    if name in members and member is not members[name] and any(
                            callable(f) and not _defined_in(f, module_name, path) for f in _runs(member)):
                        found.add("replaced:{}:{}.{}@{}".format(module_name, cls, name, own))
    REPORT["hooks"] = sorted(found)


def pytest_configure(config):
    config.addinivalue_line("markers", "sc(id): Ordexa scenario token, e.g. sc('SC-0012')")
    ROOT[:] = [os.path.realpath(str(config.rootpath))]
    raw = getattr(config, "inicfg", {}).get("addopts") if hasattr(config, "inicfg") else None
    REPORT["selection"] = " ".join(str(raw).split()) if raw else " ".join(config.getini("addopts") or [])
    _install_marks()


def pytest_collection_finish(session):
    scenario = []
    REPORT["path"] = [os.path.realpath(entry or os.getcwd()) for entry in sys.path]
    for item in session.items:
        function = getattr(item, "originalname", None) or item.name.split("[")[0]
        sc = [str(mark.args[0]) for mark in item.iter_markers("sc") if mark.args]
        REPORT["items"].append({
            "nodeid": item.nodeid, "name": item.name, "function": function, "path": str(item.fspath),
            "markers": sorted({mark.name for mark in item.iter_markers()}), "sc": sc, "identity": identity(item),
            "around": around(item)})
        if sc or TOKEN.search(function):
            scenario.append((str(item.fspath), getattr(_unwrapped(getattr(item, "obj", None)), "__name__", "")))
            scenario.append((str(item.fspath), function))
    _file_digests(scenario)
    _scan(session)


def _cause(error):
    """The exception behind pytest's CollectError or ConftestImportFailure wrappers (P2c-1c item 1)."""
    while error is not None:
        inner = getattr(error, "cause", None) or error.__cause__
        if inner is None or not type(error).__name__ in ("CollectError", "ConftestImportFailure"):
            return error
        error = inner
    return None


def _frames(error):
    """(file, line) of every traceback frame of an exception; a SyntaxError adds its own place."""
    frames, trace = [], error.__traceback__
    while trace is not None:
        frames.append((trace.tb_frame.f_code.co_filename, trace.tb_lineno))
        trace = trace.tb_next
    if isinstance(error, SyntaxError) and error.filename:
        frames.append((error.filename, error.lineno or 0))
    return frames


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    outcome = yield
    report = outcome.get_result()
    if not report.failed:
        return
    path = str(getattr(collector, "fspath", ""))
    info = {"type": "CollectError", "message": str(report.longrepr)[-500:], "module": None, "paths": [path]}
    call = report.__dict__.get("call")
    error = _cause(getattr(getattr(call, "excinfo", None), "value", None))
    if error is not None and type(error).__name__ != "CollectError":
        frames = _frames(error)
        info = dict(describe(error, [f for f, _l in frames]), lines=[l for _f, l in frames])
    elif path.endswith(".py"):
        try:
            spec = importlib.util.spec_from_file_location("_ordexa_probe", path)
            spec.loader.exec_module(importlib.util.module_from_spec(spec))
        except BaseException as error:  # noqa: B902 - any import-time failure is the fact we report
            frames = _frames(error)
            info = dict(describe(error, [f for f, _l in frames]), lines=[l for _f, l in frames])
    REPORT["errors"].append({"nodeid": report.nodeid, "path": path, "exc": info})


def _started(kind, node):
    """Each test and file as it starts, so a run that ends without a report names it (P2c-1c item 2)."""
    target = os.environ.get("ORDEXA_REPORT")
    if target:
        with open(target + ".started", "a", encoding="utf-8") as handle:
            handle.write("{} {}\n".format(kind, node))


def pytest_collectstart(collector):
    if str(getattr(collector, "fspath", "")).endswith(".py"):
        _started("collect", str(collector.fspath))


def pytest_runtest_logstart(nodeid, location):
    _started("item", nodeid)


def pytest_deselected(items):
    """Tests the project's test config deselects (``-k``, ``-m``, ``--deselect``; P2c-1c item 8)."""
    for item in items:
        REPORT.setdefault("deselected", []).append({"nodeid": item.nodeid, "function": getattr(
            item, "originalname", None) or item.name.split("[")[0], "sc": [str(m.args[0]) for m in item.iter_markers(
                "sc") if m.args]})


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
            own = _own(item)  # P2c-1 §1.7 (a1)
            entry["exc"]["frames"] = [[frame.lineno + 1, own(getattr(frame.frame.code, "raw", None))]
                                      for frame in call.excinfo.traceback]


def _own(item):
    """(a1) The test's own frames (P2c-1b item 11): the test function's code, every code object defined inside it
    (closures), and a function of the test's name in the test's file (a decorator without functools.wraps)."""
    obj = _unwrapped(getattr(item, "obj", None))
    name = getattr(item, "originalname", None) or item.name.split("[")[0]
    roots, cells = [getattr(obj, "__code__", None)], list(getattr(obj, "__closure__", None) or ())
    for cell in cells:
        try:
            value = cell.cell_contents
        except ValueError:
            continue
        if getattr(value, "__name__", None) == name and hasattr(value, "__code__"):
            roots.append(value.__code__)
    codes, path = {}, os.path.realpath(str(getattr(item, "fspath", "") or ""))
    while roots:
        code = roots.pop()
        if isinstance(code, types.CodeType) and id(code) not in codes:
            codes[id(code)] = code  # by identity: equal code objects elsewhere are not the test's own
            roots += [c for c in code.co_consts if isinstance(c, types.CodeType)]
    return lambda code: id(code) in codes or (isinstance(code, types.CodeType) and code.co_name == name and (
        os.path.realpath(code.co_filename) == path))


def pytest_sessionfinish(session):
    _scan(session)
    REPORT["path"] = [os.path.realpath(entry or os.getcwd()) for entry in sys.path]
    REPORT["env"] = {"python": os.path.realpath(sys.executable), "version": platform.python_version(),
                     "pytest": pytest.__version__,
                     "plugins": sorted(str(name) for name, _p in session.config.pluginmanager.list_name_plugin())}
    REPORT["real"] = REAL
    REPORT["modules"] = {name: getattr(module, "__file__", None) for name, module in list(sys.modules.items())
                         if getattr(module, "__file__", None)}
    target = os.environ.get("ORDEXA_REPORT")
    if target:
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(REPORT, handle)
