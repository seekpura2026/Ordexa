"""Static reading of test files (D-05): test functions and their tokens, own assertions, test identities,
the code around them, and result-changing pytest hooks. Nothing here imports or runs project code.
"""
import ast
import re
from pathlib import Path

from ordexa.project import sha

HOOKS = ("pytest_runtest_makereport", "pytest_collection_modifyitems", "pytest_runtest_call",
         "pytest_pyfunc_call", "pytest_report_teststatus", "pytest_runtest_protocol", "pytest_runtest_setup",
         "pytest_runtest_teardown", "pytest_collect_file", "pytest_pycollect_makeitem", "pytest_configure",
         "pytest_sessionfinish", "pytest_terminal_summary")
ADDOPTS_PLUGIN = re.compile(r"^\s*addopts\s*=.*(?:^|\s)-p\s*\S+", re.M)


def _parse(root, rel):
    try:
        return ast.parse(Path(root, rel).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
        return None


def marks(decorators):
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


def own_nodes(function):
    """AST nodes of a function body, not descending into nested functions, lambdas or classes."""
    stack = list(function.body)
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            stack.extend(ast.iter_child_nodes(node))


def checks(function):
    """True when the test's own body can fail on its own: assert, pytest.raises/warns, self.assert*/self.fail, or
    a call named assert* (an assertion library or helper, e.g. assert_that)."""
    for node in own_nodes(function):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            owner = getattr(func.value, "id", None) if isinstance(func, ast.Attribute) else None
            if name in ("raises", "warns") and owner in ("pytest", None):
                return True
            if (owner == "self" and name == "fail") or name.startswith("assert"):
                return True
    return False


def identity(function):
    """The test's own AST, without its name and docstring (renaming or re-documenting is not a change)."""
    body = list(function.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    return sha(ast.dump(ast.Module(body=body, type_ignores=[])) + ast.dump(ast.arguments(
        posonlyargs=[], args=function.args.args, vararg=None, kwonlyargs=[], kw_defaults=[], kwarg=None,
        defaults=function.args.defaults)) + "".join(ast.dump(d) for d in function.decorator_list))[:16]


def _members(tree):
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            for child in node.body:
                yield node.name + "::", child
        else:
            yield "", node


def static_tests(root, rel):
    """Tests in a file: [(qualified name, marker names, sc args, identity, has its own check)]."""
    tree = _parse(root, rel)
    found = []
    for prefix, child in (_members(tree) if tree else ()):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name.startswith("test"):
            names, scs = marks(child.decorator_list)
            found.append((prefix + child.name, names, scs, identity(child), checks(child)))
    return found


def outside(root, rel):
    """Hash of a test file without its test functions: imports, module code, helpers, classes' other members."""
    tree = _parse(root, rel)
    if tree is None:
        return None
    kept = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            continue
        if isinstance(node, ast.ClassDef):
            node = ast.ClassDef(name=node.name, bases=node.bases, keywords=node.keywords, decorator_list=[],
                                body=[c for c in node.body if not (isinstance(c, (ast.FunctionDef,
                                      ast.AsyncFunctionDef)) and c.name.startswith("test"))])
        kept.append(node)
    return sha("".join(ast.dump(n) for n in kept))[:16]


def find(root, nodeid):
    """(identity, has own check) of the test a node ID names, or None when it cannot be found statically."""
    rel, _sep, name = nodeid.partition("::")
    name = name.split("[")[0]
    return next(((ident, check) for qual, _m, _s, ident, check in static_tests(root, rel) if qual == name), None)


def hooks(root, rel):
    """Result-changing hooks and autouse fixtures in a conftest, or ``-p`` in a config file's addopts."""
    if rel.endswith(".py"):
        tree = _parse(root, rel)
        found = []
        for node in ast.walk(tree) if tree else ():
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in HOOKS:
                    found.append(node.name)
                for deco in node.decorator_list:
                    if isinstance(deco, ast.Call) and any(k.arg == "autouse" and getattr(k.value, "value", None)
                                                          for k in deco.keywords):
                        found.append("autouse:" + node.name)
        return found
    try:
        text = Path(root, rel).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return ["addopts -p"] if ADDOPTS_PLUGIN.search(text) else []
