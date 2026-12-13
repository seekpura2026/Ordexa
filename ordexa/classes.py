"""File classes and the files that do not count (D-05).

Order: config -> test -> test-support -> any task's write scope (src) -> docs -> everything else (src).
Files that do not count: tool files (``.ordexa/``, ``plan/SCOPE.md``, ``plan/tasks/``), registered sources
and the docs class. The commit protocol and every "differs only in files that do not count" ignore them.
Each task is checked with the classes recorded in its begin run.
"""
import re

DEFAULT_CLASSES = {
    "config": ["**/conftest.py", "**/pytest.ini", "**/.pytest.ini", "**/pyproject.toml", "**/setup.cfg",
               "**/tox.ini", "**/requirements*.txt", "**/*.lock", "**/Pipfile.lock", "**/poetry.lock",
               "**/.gitignore", "**/.gitattributes"],
    "test": ["tests/**/test_*.py", "**/*_test.py"],
    "test-support": ["tests/**"],
    "docs": ["**/*.md", "docs/**", "LICENSE*"],
}
TEST_SIDE = ("test", "test-support", "config")
_CACHE = {}


def glob(pattern):
    """Compile a ``**`` glob to a regex over forward-slash paths."""
    if pattern not in _CACHE:
        out = ""
        for part in re.split(r"(\*\*/|\*\*|\*|\?)", pattern):
            out += {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part, re.escape(part))
        _CACHE[pattern] = re.compile("^" + out + "$")
    return _CACHE[pattern]


def in_scope(path, scope):
    """True when ``path`` lies inside one of the write-scope entries."""
    for entry in scope:
        if entry.endswith("/") and path.startswith(entry):
            return True
        if path == entry or path.startswith(entry.rstrip("/") + "/"):
            return True
    return False


def file_class(classes, scopes, path):
    """config, test, test-support, docs or src, for the given class patterns and all tasks' write scopes."""
    classes = classes or DEFAULT_CLASSES
    for name in TEST_SIDE:
        if any(glob(p).match(path) for p in classes.get(name, DEFAULT_CLASSES[name])):
            return name
    if in_scope(path, scopes):
        return "src"
    if any(glob(p).match(path) for p in classes.get("docs", DEFAULT_CLASSES["docs"])):
        return "docs"
    return "src"


def tool_file(path):
    """Ordexa's own files: the ledger, registry and local state, the scope page and the task cards."""
    return path.startswith(".ordexa/") or path == "plan/SCOPE.md" or path.startswith("plan/tasks/")


class Classifier:
    """File classes as recorded for one task, plus what counts for the commit protocol."""

    def __init__(self, ctx, classes=None):
        self.classes = classes or ctx.config.get("classes") or DEFAULT_CLASSES
        self.scopes = [p for t in ctx.ledger.of("task") for p in t.get("write_scope", [])]
        self.sources = {s["path"] for s in ctx.sources}

    def of(self, path):
        return file_class(self.classes, self.scopes, path)

    def counts(self, path):
        """False for tool files, registered sources and docs."""
        return not (tool_file(path) or path in self.sources or self.of(path) == "docs")

    def counted(self, paths):
        return [p for p in paths if self.counts(p)]
