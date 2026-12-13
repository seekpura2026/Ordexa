"""Static reading of test files (D-05): test functions, their tokens and markers, and whether each test's own
body holds an assertion. Test identity and result-changing hooks come from the plugin at run time instead.
Nothing here imports or runs project code.
"""
import ast
from pathlib import Path

TEST_SIDE_PREFIXES = ("tests", "test", "conftest")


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


def helpers(tree):
    """Names that call project test-side code: functions defined in the file, names imported from test-side
    modules (tests.*, conftest, relative imports) and aliases of such modules."""
    found = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.add(node.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level or (node.module or "").split(".")[0] in TEST_SIDE_PREFIXES:
                found.update(alias.asname or alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            found.update((alias.asname or alias.name).split(".")[0] for alias in node.names
                         if alias.name.split(".")[0] in TEST_SIDE_PREFIXES)
    return found


def checks(function, local=()):
    """True when the test's own body can fail on its own: assert, pytest.raises/warns, self.assert*/self.fail, a
    call named assert*, a call to project test-side code (an assertion helper), or a fluent chain such as
    expect(x).to_be(y)."""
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
            if (owner is None and name in local) or (owner in local and owner != "self"):
                return True
            if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Call):
                return True
    return False


def static_tests(root, rel):
    """Tests in a file: [(qualified name, marker names, sc args, has its own check)]. When a name is defined
    twice, the last definition wins, as in Python."""
    tree = _parse(root, rel)
    found = {}
    local = helpers(tree) if tree else set()
    for node in tree.body if tree else ():
        members = [(node.name + "::", c) for c in node.body] if isinstance(node, ast.ClassDef) else [("", node)]
        for prefix, child in members:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name.startswith("test"):
                names, scs = marks(child.decorator_list)
                found[prefix + child.name] = (prefix + child.name, names, scs, checks(child, local))
    return list(found.values())


def find(root, nodeid):
    """Whether the test a node ID names has its own check, or None when it cannot be found statically."""
    rel, _sep, name = nodeid.partition("::")
    name = name.split("[")[0]
    return next((check for qual, _m, _s, check in static_tests(root, rel) if qual == name), None)
