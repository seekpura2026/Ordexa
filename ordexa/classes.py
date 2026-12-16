"""File classes and the files that do not count (D-05).

Order: config -> test -> test-support -> everything else (src). Files that do not count: tool files
(``.ordexa/``, ``plan/SCOPE.md``, ``plan/tasks/``) and registered sources. The commit protocol and every "differs
only in files that do not count" ignore them. (PLAN v4.1 dropped the default docs class: tests can read docs.)
Each task is checked with the classes recorded in its begin run.
"""
import re

DEFAULT_CLASSES = {
    "config": ["**/conftest.py", "**/pytest.ini", "**/.pytest.ini", "**/pyproject.toml", "**/setup.cfg",
               "**/tox.ini", "**/requirements*.txt", "**/*.lock", "**/Pipfile.lock", "**/poetry.lock",
               "**/.gitignore", "**/.gitattributes"],
    "test": ["**/tests/**/test_*.py", "**/test_*.py", "**/*_test.py"],
    "test-support": ["**/tests/**", "fixtures/**", "testdata/**", "test_data/**"],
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


def file_class(classes, path):
    """config, test, test-support or src, for the given class patterns."""
    classes = classes or DEFAULT_CLASSES
    for name in TEST_SIDE:
        if any(glob(p).match(path) for p in classes.get(name, DEFAULT_CLASSES[name])):
            return name
    return "src"


def tool_file(path):
    """Ordexa's own files: the ledger, registry and local state, the scope page and the task cards."""
    return path.startswith(".ordexa/") or path in ("plan/SCOPE.md", "plan/DELIVERY.md", "HANDOFF.md") or \
        path.startswith("plan/tasks/")  # the delivery documents are tool files (P2c-2 §2.2)


class Classifier:
    """File classes as recorded for one task, plus what counts for the commit protocol."""

    def __init__(self, ctx, classes=None):
        self.classes = classes or ctx.config.get("classes") or DEFAULT_CLASSES
        self.scopes = [p for t in ctx.ledger.of("task") for p in t.get("write_scope", [])]
        self.sources = {s["path"] for s in ctx.sources}

    def of(self, path):
        return file_class(self.classes, path)

    def counts(self, path):
        """False for tool files and registered sources."""
        return not (tool_file(path) or path in self.sources)

    def counted(self, paths):
        return [p for p in paths if self.counts(p)]
