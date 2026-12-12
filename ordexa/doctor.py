"""``ordexa doctor``: Python, git, Ordexa version, project lock, interpreter and pytest, runner canary,
evidence refspecs."""
import os
import platform
import sys

from ordexa import VERSION, evidence, runner
from ordexa.project import LOCK, TOOL_ROOT, compatible, git, load_config
from ordexa.util import paths


def report(cwd, canary=True):
    """Return (lines, ok). With ``canary``, run the runner canary and record it when in a git repo."""
    ok = sys.version_info >= (3, 9)
    lines = ["python  {} {}".format(platform.python_version(), "ok" if ok else "TOO OLD (need 3.9+)")]
    git_version = git(cwd, "--version")
    lines.append("git     " + (git_version or "not found (needed for building and evidence)"))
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
    repo = evidence.is_repo(root)
    lines.append("repo    " + ("git repository" if repo else "no git repository with a commit (needed to build)"))
    for remote in evidence.remotes(root) if repo else []:
        if evidence.refspecs_missing(root, remote):
            lines.append("refspec WARNING remote {} lacks refs/ordexa/* fetch/push refspecs "
                         "(ordexa init adds them)".format(remote))
    if canary:
        python = runner.interpreter(root, config)
        result = runner.canary(python)
        if repo:
            evidence.write_canary(root, result)
        ok = ok and result["ok"]
        lines.append("runner  {} pytest {}".format(python, result.get("pytest") or "?"))
        lines.append("canary  " + ("ok: " if result["ok"] else "D01 FAILED: ") + result["detail"])
        if not runner.has_pytest(python):
            lines += ["fix     {} has no pytest. In the project folder run:".format(python)] + \
                     ["          " + step for step in venv_steps()]
    return lines, ok


def venv_steps():
    """The exact commands that give the project a venv with pytest and point Ordexa at it."""
    venv_python = ".venv\\Scripts\\python.exe" if os.name == "nt" else ".venv/bin/python"
    return [("py" if os.name == "nt" else "python3") + " -m venv .venv", venv_python + " -m pip install pytest",
            "ordexa init --python " + venv_python + "   (sets config python; .venv/ is git-ignored)"]
