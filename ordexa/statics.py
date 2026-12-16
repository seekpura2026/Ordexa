"""Static reading of test files (D-05): test functions, their tokens and markers, and whether each test's own
body holds an assertion. Test identity and result-changing hooks come from the plugin at run time instead.
Nothing here imports or runs project code.
"""
import ast
import subprocess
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
            if call.attr == "parametrize" and isinstance(node, ast.Call):  # a case's marks (P2c-2 carried item 3)
                names |= {m.attr for k in ast.walk(node) if isinstance(k, ast.keyword) and k.arg == "marks"
                          for m in ast.walk(k.value) if isinstance(m, ast.Attribute) and m.attr in (
                              "skip", "skipif", "xfail")}
    return names, scs


def own_nodes(function):
    """AST nodes of a function body, not descending into nested functions, lambdas or classes."""
    stack = list(function.body)
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            stack.extend(ast.iter_child_nodes(node))


def _module_file(root, rel, node):
    """The test-side file an import names (tests.*, test.*, conftest, or a relative import), or None."""
    name = node.module if isinstance(node, ast.ImportFrom) else node
    level = getattr(node, "level", 0)
    if level:
        parts = rel.split("/")[:-1]
        parts = parts[:len(parts) - (level - 1)] + (name.split(".") if name else [])
    elif (name or "").split(".")[0] in TEST_SIDE_PREFIXES:
        parts = name.split(".")
    else:
        return None
    return next((c for c in ("/".join(parts) + ".py", "/".join(parts + ["__init__.py"])) if Path(root, c).is_file()),
                None)


def _call(node):
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    return name, getattr(func.value, "id", None) if isinstance(func, ast.Attribute) else None


def _library_check(name, owner):
    return (name in ("raises", "warns") and owner in ("pytest", None)) or (name == "fail" and owner in (
        "pytest", "self")) or name.startswith(("assert", "expect"))


def _asserts(function):
    """The function's own body holds an assertion (one level: assert, pytest.raises/warns/fail, assert*/expect*)."""
    return any(isinstance(n, ast.Assert) or (isinstance(n, ast.Call) and _library_check(*_call(n)))
               for n in own_nodes(function))


def project_code(root, rel, tree):
    """(names, asserting, imported classes): functions and methods defined in the file or in the test-side modules
    it imports from, the ones among them whose own body holds an assertion, and imported class name -> tree."""
    names, asserting, files, aliases, classes = set(), set(), [tree], {}, {}
    for node in tree.body:
        if isinstance(node, (ast.ImportFrom, ast.Import)):
            for alias in node.names:
                target = _module_file(root, rel, node if isinstance(node, ast.ImportFrom) else alias.name)
                other = _parse(root, target) if target else None
                if other is not None:
                    local = alias.asname or alias.name.split(".")[0]
                    names.add(local)
                    aliases[local] = alias.name
                    files.append(other)
                    classes.update({local: c for c in other.body
                                    if isinstance(c, ast.ClassDef) and c.name == alias.name})
    for other in files:
        for node in ast.walk(other):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
                if _asserts(node):
                    asserting.add(node.name)
    asserting |= {local for local, original in aliases.items() if original in asserting}
    return names, asserting, classes


def checks(function, names=(), asserting=()):
    """True when the test's own body can fail on its own (RED 5): assert, pytest.raises/warns/fail, self.assert*,
    a library call named assert*/expect* (assert_that, expect(x).to_be(y)), or a call to project code that itself
    holds an assertion (static, one level deep)."""
    for node in own_nodes(function):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            name, owner = _call(node)
            if name in names or (owner in names and owner != "self"):
                if name in asserting:
                    return True
            elif _library_check(name, owner):
                return True
    return False


def static_tests(root, rel):
    """Tests in a file: [(qualified name, marker names, sc args, has its own check)]. When a name is defined
    twice, the last definition wins, as in Python. Test methods a class inherits from a class in this file or in
    an imported test-side file are listed with check None (not checked statically: an observation)."""
    tree = _parse(root, rel)
    found = {}
    names, asserting, imported = project_code(root, rel, tree) if tree else (set(), set(), {})
    local = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)} if tree else {}
    for node in tree.body if tree else ():
        members = [(node.name + "::", c, True) for c in node.body] if isinstance(node, ast.ClassDef) else [
            ("", node, True)]
        if isinstance(node, ast.ClassDef):
            for base in [b.id for b in node.bases if isinstance(b, ast.Name)]:
                parent = local.get(base) or imported.get(base)
                members = [(node.name + "::", c, False) for c in (parent.body if parent else [])] + members
        for prefix, child, own in members:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name.startswith("test"):
                tags, scs = marks(child.decorator_list)
                found[prefix + child.name] = (prefix + child.name, tags, scs,
                                              checks(child, names, asserting) if own else None)
    return list(found.values())


def edited(root, commit, nodeid):
    """For a test that cannot be collected now: whether its own definition differs from the one at ``commit``
    (ast.dump without positions; a sibling or an import change alone is no edit, RED 6)."""
    rel, _sep, qual = nodeid.partition("::")
    found = []
    for args in (["show", "{}:{}".format(commit, rel)], ["show", "HEAD:" + rel]):
        done = subprocess.run(["git"] + args, cwd=str(root), capture_output=True, text=True)
        try:
            tree = ast.parse(done.stdout if done.returncode == 0 else "")
        except SyntaxError:
            tree = ast.parse("")
        nodes = [n for c in tree.body for n in ([c] + (c.body if isinstance(c, ast.ClassDef) else []))]
        found.append([ast.dump(n) for n in nodes if getattr(n, "name", None) == qual.split("::")[-1]][-1:])
    return found[0] != found[1]


def find(root, nodeid):
    """Whether the test a node ID names has its own check, or None when it cannot be checked statically."""
    rel, _sep, name = nodeid.partition("::")
    name = name.split("[")[0]
    return next((check for qual, _m, _s, check in static_tests(root, rel) if qual == name), None)
