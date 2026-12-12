"""``ordexa doctor`` (basic, P1a): Python, git, Ordexa version, project lock."""
import platform
import sys

from ordexa import VERSION
from ordexa.project import LOCK, TOOL_ROOT, compatible, git, load_config
from ordexa.util import paths


def report(cwd):
    """Return (lines, ok)."""
    ok = sys.version_info >= (3, 9)
    lines = ["python  {} {}".format(platform.python_version(), "ok" if ok else "TOO OLD (need 3.9+)")]
    git_version = git(cwd, "--version")
    lines.append("git     " + (git_version or "not found (needed from P1b on for evidence)"))
    lines.append("ordexa  {} ({})".format(VERSION, TOOL_ROOT))
    root = paths.find_root(cwd)
    if root is None:
        lines.append("project none here (run ordexa init)")
        return lines, ok
    config = load_config(root)
    lock = config.get("ordexa", {})
    fits = compatible(config)
    ok = ok and fits
    lines.append("project {} profile {}".format(root, config.get("profile")))
    lines.append("lock    ordexa {} >= {}: {}".format(lock.get("series"), lock.get("min"),
                                                     "compatible" if fits else "INCOMPATIBLE with " + VERSION))
    if paths.contained(root, LOCK).exists():
        ok = False
        lines.append("lock    {} exists: another command is running, or a crash left it (delete it)".format(LOCK))
    return lines, ok
