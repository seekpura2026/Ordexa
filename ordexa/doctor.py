"""``ordexa doctor``: Python, git, Ordexa version, project lock, interpreter and pytest, runner canary,
evidence refspecs."""
import os
import platform
import shutil
import sys

from ordexa import VERSION, evidence, runner
from ordexa.project import LOCK, TOOL_ROOT, compatible, git, load_config
from ordexa.util import paths


def report(cwd, canary=True):
    """Return (lines, ok). With ``canary``, run the runner canary and record it for this machine."""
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
    lock = config.get("ordexa") if isinstance(config.get("ordexa"), dict) else {}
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
    run = runner.Runner(root, config)
    lines.append("tmp     {} ({}; canary, run reports, L1 extracts; ordexa init --tmp <dir>)".format(run.tmp, (
        "config tmp" if config.get("tmp") and run.tmp == os.path.realpath(os.path.join(str(root), config["tmp"]))
        else "the system temp folder")))
    if canary:
        result = run.canary()
        evidence.write_canary(root, result)
        ok = ok and result["ok"]
        lines.append("runner  {} pytest {}".format(run.python, result.get("pytest") or "?"))
        lines.append("canary  " + ("ok: " if result["ok"] else "D01 FAILED: ") + result["detail"])
        if not runner.has_pytest(run.python):
            lines += fix_lines(root, run.python)
    return lines, ok


def candidates(root):
    """Interpreters that might already have pytest: project venvs, python3/python on PATH, then Ordexa's own."""
    found = []
    for folder in (".venv", "venv"):
        for rel in (("bin", "python"), ("Scripts", "python.exe")):
            path = os.path.join(str(root), folder, *rel)
            if os.path.isfile(path):
                found.append(path)
    found += [shutil.which(name) for name in ("python3", "python")]
    found.append(sys.executable)
    unique = []
    for path in found:
        if path and path not in unique:
            unique.append(path)
    return unique


def fix_lines(root, python):
    """What to do when the configured interpreter lacks pytest, in order of preference (F16)."""
    have = [path for path in candidates(root) if path != python and runner.has_pytest(path)]
    lines = ["fix     {} has no pytest. Choose the first option that applies:".format(python)]
    if have:
        lines.append("  1. An interpreter with pytest already exists: ordexa init --python {}".format(have[0]))
    else:
        venv_python = ".venv\\Scripts\\python.exe" if os.name == "nt" else ".venv/bin/python"
        lines += ["  1. None of these has pytest: {}.".format(", ".join([python] + [
                      p for p in candidates(root) if p != python]) or python),
                  "  2. If installing packages is allowed, in the project folder:",
                  "       {} -m venv .venv".format("py" if os.name == "nt" else "python3"),
                  "       {} -m pip install pytest".format(venv_python),
                  "       ordexa init --python {}   (.venv/ is git-ignored)".format(venv_python)]
    lines.append("  {}. Otherwise ask the owner which interpreter to use; never install what they have not "
                 "allowed.".format(2 if have else 3))
    return lines


def migrate(root):
    """``doctor --migrate`` (P2b-1 §2.8): move the lock of a project made with an older ordexa to this version; it
    holds the write lock, is idempotent, and refuses a project newer than the tool."""
    from ordexa.errors import OrdexaError
    from ordexa.project import WriteLock, compat_range, save_config
    with WriteLock(root):
        config = load_config(root)
        lock = config.get("ordexa") if isinstance(config.get("ordexa"), dict) else {}
        if compatible(config):
            return ["The project is already locked to ordexa {}: nothing to migrate.".format(lock.get("series"))]
        from ordexa.project import newer
        if newer(config):  # full versions, patch included (P2b-1b item 11)
            raise OrdexaError("I02", ".ordexa/config.json", "the project was made with ordexa {}, newer than {}: "
                              "install ordexa {}".format(lock.get("min"), VERSION, lock.get("series")))
        config["ordexa"] = compat_range()
        save_config(root, config)
    return ["Migrated .ordexa/config.json from ordexa {} to {}.".format(lock.get("series"), config["ordexa"]["series"]),
            "Commit .ordexa/, then ordexa plan (the views are out of date; the scope page body is unchanged).",
            "Upgrade effects:",
            "  1. DONE tasks whose basis changed under P1 (O04) now raise E19: one amendment line acknowledges them.",
            "  2. Tasks in progress whose later work changed DONE tests need an E17 test revision before close.",
            "  3. DONE tasks rejected under P1 (O09) get an amendment step in ordexa next; their state is unchanged."]
