"""Evidence in git (D-09): run records as blobs under ``refs/ordexa/runs/<task>/<seq>``.

Nothing is written to the working tree. Records are JSON objects written by the tool only;
task status is derived from them. Also: clean checkouts written from a commit's raw blobs, and git blob hashes
computed in Python to check the checkout against the tree.
"""
import hashlib
import json
import os
import subprocess
import time

from ordexa import VERSION
from ordexa.errors import OrdexaError
from ordexa.project import canonical
from ordexa.util import paths

RUNS = "refs/ordexa/runs/"
CANARY = ".ordexa/local/canary.json"
LOCAL = (".ordexa/lock", ".ordexa/local/")


def git(root, args, data=None, check=True):
    """Run git with list arguments; return stdout bytes. Raises S01 when git fails and ``check`` is set."""
    try:
        done = subprocess.run(["git"] + list(args), cwd=str(root), input=data, capture_output=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OrdexaError("S01", "git", "git is not available: {}".format(exc))
    if check and done.returncode != 0:
        message = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise OrdexaError("S01", "git " + args[0], message[-1] if message else "git failed")
    return done.stdout if done.returncode == 0 else None


def text(root, args):
    """git output as stripped text, or None on failure."""
    out = git(root, args, check=False)
    return out.decode("utf-8", "replace").strip() if out is not None else None


def is_repo(root):
    """True when ``root`` is the top of a git work tree with at least one commit.

    A project nested inside another repository is not treated as a repository: evidence and
    cleanliness would otherwise bind to the outer repository.
    """
    top = text(root, ["rev-parse", "--show-toplevel"])
    if not top or os.path.realpath(top) != os.path.realpath(str(root)):
        return False
    return text(root, ["rev-parse", "--verify", "HEAD"]) is not None


def head(root):
    """Commit ID of HEAD."""
    return text(root, ["rev-parse", "HEAD"])


def tree_of(root, commit):
    """Tree ID of a commit."""
    return text(root, ["rev-parse", commit + "^{tree}"])


def dirty(root, ignored=()):
    """Changed or untracked paths except ``ignored`` prefixes. The lock file and ``.ordexa/local/`` never count."""
    out = git(root, ["status", "--porcelain", "-z", "--untracked-files=all"]).decode("utf-8", "replace")
    found = []
    for item in out.split("\0"):
        path = item[3:]
        if item and not path.startswith(LOCAL) and not any(path.startswith(prefix) for prefix in ignored):
            found.append(path)
    return found


def changed_files(root, old, new, check=True):
    """Paths that differ between two commits (renames as delete + add); None when ``check`` is off and git fails."""
    out = git(root, ["diff", "--name-only", "--no-renames", "-z", old, new], check=check)
    if out is None:
        return None
    return [path for path in out.decode("utf-8", "replace").split("\0") if path]


def is_ancestor(root, commit, head):
    """True when ``commit`` is on ``head``'s history. Replace refs are ignored; grafts are not (git still honours
    ``info/grafts``), so ``grafted`` reports them as an observation."""
    try:
        done = subprocess.run(["git", "--no-replace-objects", "merge-base", "--is-ancestor", commit, head],
                              cwd=str(root), capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def branch(root):
    """The current branch name, or None when HEAD is detached."""
    return text(root, ["symbolic-ref", "--quiet", "--short", "HEAD"])


def pinned(root, task):
    """Counterexample commits pinned for a task under refs/ordexa/against/<task>/."""
    out = text(root, ["for-each-ref", "--format=%(objectname)", "refs/ordexa/against/{}/".format(task)]) or ""
    return set(out.split())


def grafted(root):
    """True when ``.git/info/grafts`` exists or replace refs are present (RED 8: an observation)."""
    grafts = text(root, ["rev-parse", "--git-path", "info/grafts"])
    return bool((grafts and os.path.isfile(os.path.join(str(root), grafts)))
                or text(root, ["for-each-ref", "--count=1", "refs/replace/"]))


def trees_on(root, head):
    """Tree IDs of every commit on ``head``'s history (D-09: records are recognized again by tree)."""
    return set((text(root, ["--no-replace-objects", "log", "--format=%T", head]) or "").split())


def blobs(root, commit):
    """path -> blob ID of every file in a commit."""
    return {path: obj for _mode, kind, obj, path in entries(root, commit) if kind == "blob"}


def pin(root, task, commit):
    """Keep a counterexample commit reachable under refs/ordexa/against/ so gc never drops it."""
    git(root, ["update-ref", "refs/ordexa/against/{}/{}".format(task, commit), commit])


def read_runs(root):
    """Map task ID -> list of run records in sequence order."""
    out = text(root, ["for-each-ref", "--format=%(refname) %(objectname)", RUNS]) or ""
    runs = {}
    for line in sorted(out.splitlines()):
        name, obj = line.split(" ", 1)
        task = name[len(RUNS):].split("/")[0]
        record = json.loads(git(root, ["cat-file", "blob", obj]).decode("utf-8"))
        record["_ref"] = name
        runs.setdefault(task, []).append(record)
    return runs


def write_run(root, task, record):
    """Store a run record as a blob and point the next ``refs/ordexa/runs/<task>/<seq>`` at it."""
    seq = len(read_runs(root).get(task, [])) + 1
    record = dict(record, task=task, seq=seq, runner="ordexa " + VERSION, time=int(time.time()))
    obj = git(root, ["hash-object", "-w", "--stdin"], canonical(record).encode("utf-8")).decode().strip()
    git(root, ["update-ref", "{}{}/{:04d}".format(RUNS, task, seq), obj])
    return record


def read_canary(root):
    """The canary result recorded on this machine (``.ordexa/local/canary.json``, git-ignored), or None."""
    path = paths.contained(root, CANARY)
    return json.loads(paths.read_text(root, CANARY)) if path.is_file() else None


def write_canary(root, record):
    """Record the canary result for this machine; it is local and never committed."""
    paths.write_text(root, CANARY, json.dumps(record, ensure_ascii=False) + "\n")


def blob_hash(data):
    """git's blob ID of some bytes."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def entries(root, commit):
    """(mode, type, object, path) of every entry in a commit's tree."""
    out = git(root, ["ls-tree", "-r", "-z", commit]).decode("utf-8", "replace")
    return [tuple(item.split("\t", 1)[0].split()) + (item.split("\t", 1)[1],) for item in out.split("\0") if item]


def extract(root, commit, target):
    """Write the commit's raw blobs into ``target`` with their modes (no git archive: eol, export rules and filters
    of .gitattributes do not apply). Returns [(path, reason)] for what P1 cannot check out: git submodules and
    symlinks that leave the checkout."""
    base, problems = os.path.realpath(str(target)), []
    rows = entries(root, commit)
    blobs_ = [row for row in rows if row[1] == "blob"]
    problems += [(row[3], "a git submodule") for row in rows if row[1] == "commit"]
    data = git(root, ["cat-file", "--batch"], "".join(row[2] + "\n" for row in blobs_).encode("ascii"))
    at = 0
    for mode, _kind, _obj, path in blobs_:
        header_end = data.index(b"\n", at)
        size = int(data[at:header_end].split()[2])
        content, at = data[header_end + 1:header_end + 1 + size], header_end + 2 + size
        full = os.path.join(base, *path.split("/"))
        if not os.path.realpath(full).startswith(base + os.sep):
            problems.append((path, "a path through a symlink"))
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if mode == "120000":
            link = os.path.realpath(os.path.join(os.path.dirname(full), content.decode("utf-8", "replace")))
            if not link.startswith(base + os.sep):
                problems.append((path, "a symlink pointing outside the repository"))
                continue
            os.symlink(content.decode("utf-8", "replace"), full)
            continue
        with open(full, "wb") as handle:
            handle.write(content)
        if mode == "100755":
            os.chmod(full, 0o755)
    return problems


def tree_mismatches(root, commit, target, skip=()):
    """Paths where the checkout differs from the commit's blobs (missing, extra or changed), e.g. file names that
    differ only in case on a case-insensitive file system."""
    expected = {path: obj for _mode, kind, obj, path in entries(root, commit) if kind == "blob" and path not in skip}
    found = set()
    for folder, _dirs, files in os.walk(str(target)):
        for name in files:
            found.add(os.path.relpath(os.path.join(folder, name), str(target)).replace(os.sep, "/"))
    problems = sorted(found - set(expected)) + sorted(set(expected) - found)
    for path in sorted(found & set(expected)):
        full = os.path.join(str(target), *path.split("/"))
        if os.path.islink(full):
            data = os.readlink(full).encode("utf-8")
        else:
            with open(full, "rb") as handle:
                data = handle.read()
        if blob_hash(data) != expected[path]:
            problems.append(path)
    return problems


def remotes(root):
    """Names of the configured git remotes."""
    return (text(root, ["remote"]) or "").split()


def refspecs_missing(root, remote):
    """True when the remote lacks fetch or push refspecs for refs/ordexa/*."""
    fetch = text(root, ["config", "--get-all", "remote.{}.fetch".format(remote)]) or ""
    push = text(root, ["config", "--get-all", "remote.{}.push".format(remote)]) or ""
    return "refs/ordexa/" not in fetch or "refs/ordexa/" not in push


def add_refspecs(root):
    """Add fetch and push refspecs for refs/ordexa/* to every remote that lacks them.

    A remote without push refspecs pushes the current branch by default; once a push refspec
    exists that default is gone, so ``HEAD`` is added first to keep plain ``git push`` working.
    """
    for remote in remotes(root):
        if not refspecs_missing(root, remote):
            continue
        key = "remote.{}.".format(remote)
        if "refs/ordexa/" not in (text(root, ["config", "--get-all", key + "fetch"]) or ""):
            git(root, ["config", "--add", key + "fetch", "+refs/ordexa/*:refs/ordexa/*"])
        pushes = text(root, ["config", "--get-all", key + "push"]) or ""
        if "refs/ordexa/" not in pushes:
            if not pushes:
                git(root, ["config", "--add", key + "push", "HEAD"])
            git(root, ["config", "--add", key + "push", "refs/ordexa/*:refs/ordexa/*"])
