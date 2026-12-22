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
        from ordexa.verifier import builder
        line, _vok = builder.doctor_line(None, {})
        lines.append(line)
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
    from ordexa import deliver
    from ordexa import coord
    from ordexa.errors import OrdexaError
    try:
        ctx = coord.Context(root) if repo else None
        gap = deliver.relay_gap(ctx) if ctx else []
    except OrdexaError as error:  # the report stays; the check that cannot run is one FAILED line (P2d-0b item 3)
        ok, gap, ctx = False, [], None
        first = error.findings[0]
        lines.append("runs    FAILED: the relay check cannot read the project: {} {} - {}".format(
            first.code, first.location, first.message))
    if gap:  # a relay without its runs (P2c-2b item 4, P2d-0 item 1): the same step as next
        ok = False
        do, then, _details = deliver.fetch_step(ctx, gap)
        lines.append("runs    FAILED: {} Then: {}".format(do, ", then ".join(then)))
    from ordexa.errors import OrdexaError
    try:
        run = runner.create(root, config)
    except OrdexaError as error:
        ok, run = False, None
        first = error.findings[0]
        lines.append("runner  FAILED: {} {} - {}".format(first.code, first.location, first.message))
    if run is not None:
        lines.append("tmp     {} ({}; canary, run reports, L1 extracts; ordexa init --tmp <dir>)".format(run.tmp, (
            "config tmp" if config.get("tmp") and run.tmp == os.path.realpath(os.path.join(str(root), config["tmp"]))
            else "the system temp folder")))
        if canary:
            result = run.canary()
            evidence.write_canary(root, result)
            ok = ok and result["ok"]
            if run.adapter == "junit":
                lines.append("runner  junit {} command: {}".format(run.executable or "MISSING",
                                                                   " ".join(run.command)))
                lines.append("canary  " + ("ok: " if result["ok"] else "D01 FAILED: ") + result["detail"])
            else:
                lines.append("runner  {} pytest {}".format(run.python, result.get("pytest") or "?"))
                lines.append("canary  " + ("ok: " if result["ok"] else "D01 FAILED: ") + result["detail"])
                if not runner.has_pytest(run.python):
                    lines += fix_lines(root, run.python)
    from ordexa.verifier import builder
    vline, vok = builder.doctor_line(root, config)
    lines.append(vline)
    ok = ok and vok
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


def src_step(root):
    """Migration step 2 (P2b-2 §4): append " | src <hash now>" to every task's requirement basis elements that lack
    it, in ``basis`` and ``basis_before``, and write ``basis_src``; keys whose requirement is gone are skipped. The
    registry is not touched. Idempotent."""
    import re
    from ordexa.intake import load_sources
    from ordexa.ledger import Ledger
    ledger = Ledger.load(root, load_sources(root))
    done = re.compile(r" \| src (?:[0-9a-f]{8}|-)$")
    for task in [e for e in ledger.entries if e["_entity"] == "task"]:
        for field in ("basis", "basis_before"):
            for key, value in sorted((task.get(field) or {}).items()):
                if key.startswith("R-") and key in ledger.by_id and isinstance(value, str) and not done.search(value):
                    task[field][key] = value + " | src " + ledger.src_hash(ledger.by_id[key])[0]
        if task.get("basis") is not None and "basis_src" not in task:
            task["basis_src"] = {k: v for k, v in ledger.basis_src(task).items() if k in task["basis"]}
    ledger.save(root)


def migrate(root):
    """``doctor --migrate`` (P2b-1 §2.8, P2b-2 §4): move a project made with an older ordexa to this version, step by
    step (each idempotent, the ledger written before the lock); it holds the write lock and refuses a newer
    project. Step 1 (the lock series) runs for 0.1.x, step 2 (the source hash in the basis) for 0.1.x and 0.2.x,
    step 3 (milestones; the lock only, P2c-1 §1.2.6) for 0.1.x to 0.3.x; a lock that is no version runs every step."""
    from ordexa.errors import OrdexaError
    from ordexa.project import WriteLock, compat_range, save_config, version_tuple
    with WriteLock(root):
        config = load_config(root)
        lock = config.get("ordexa") if isinstance(config.get("ordexa"), dict) else {}
        if compatible(config):
            return ["The project is already locked to ordexa {}: nothing to migrate.".format(lock.get("series"))]
        from ordexa.project import newer
        if newer(config):  # full versions, patch included (P2b-1b item 11)
            raise OrdexaError("I02", ".ordexa/config.json", "the project was made with ordexa {}, newer than {}: "
                              "install ordexa {}".format(lock.get("min"), VERSION, lock.get("series")))
        least = version_tuple(lock.get("min"))
        steps = [n for n, below in ((1, (0, 2)), (2, (0, 3)), (3, (0, 4))) if least is None or least[:2] < below]
        if 2 in steps:
            src_step(root)
        config["ordexa"] = compat_range()
        save_config(root, config)
    one = ["DONE tasks whose basis changed under P1 (O04) now raise E19: one amendment line acknowledges them.",
           "Tasks in progress whose later work changed DONE tests need an E17 test revision before close.",
           "DONE tasks rejected under P1 (O09) get an amendment step in ordexa next; their state is unchanged."]
    two = ["Pending review packages go stale once (the package digest changed): ordexa next asks for them again.",
           "A pending amendment proposal lapses: propose it again."]
    three = ["Tasks carry a milestone (M1 unless named): once its tasks are DONE, ordexa close M1 reruns every "
             "collected test, then ordexa review milestone M1."]
    effects = (one if 1 in steps else []) + (two if 2 in steps else []) + (three if 3 in steps else [])
    return ["Migrated .ordexa/ from ordexa {} to {}.".format(lock.get("series"), config["ordexa"]["series"]),
            "Commit .ordexa/, then ordexa plan (the views are out of date; the scope page body is unchanged).",
            "Upgrade effects:"] + ["  {}. {}".format(n, e) for n, e in enumerate(effects, 1)]
