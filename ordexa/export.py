"""``ordexa handoff --export <folder> [--no-history]`` (P2c-2 §2.5): a git bundle (HEAD, its branch, every
``refs/ordexa/*``) and a zip of HEAD's files, after E20's scan for high-confidence secrets and symlinks leaving the
repository; then a self-check: a clone from the bundle, with the runs fetched, gives the same doctor result and
delivery status (PLAN v4.31)."""
import os
import shutil
import subprocess
import tempfile
import zipfile

from ordexa import deliver, evidence, history, secrets
from ordexa.classes import Classifier
from ordexa.errors import Finding, OrdexaError


def _inside(path, folder):
    """By file identity (P2c-2b item 7): any existing ancestor of ``path``, as written or with its links resolved, that
    is ``folder`` itself; so a case variant, a link to the project or a link into one of its folders counts (P2c-2c
    item 3)."""
    for start in (os.path.abspath(path), os.path.realpath(path)):
        probe = start
        while True:
            try:
                if os.path.exists(probe) and os.path.samefile(probe, folder):
                    return True
            except OSError:
                pass
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
    return False


def _blob_text(root, obj):
    return evidence.git(root, ["cat-file", "-p", obj]).decode("utf-8", "replace")


def _hit(ctx, path, name, place):
    """The E20 for one match, worded by whose file it is (P2c-2b item 2); the match itself is never printed."""
    from ordexa.classes import tool_file
    if place != "HEAD":
        return Finding("E20", path, "history: at {} ({}): export with --no-history; rotate a real secret; rewriting "
                       "history is outside Ordexa (the run records would no longer match)".format(place, name))
    if tool_file(path) or path.startswith("refs/ordexa/"):
        return Finding("E20", path, "{} in Ordexa's own file: Ordexa does not rewrite its records (a limit); rotate a "
                       "real secret".format(name))
    if path in {src["path"] for src in ctx.sources}:
        return Finding("E20", path, "{} in the registered source: change it with the owner, ordexa intake add {}, "
                       "commit, ordexa next (the scope is confirmed again); rotate a real secret".format(name, path))
    return Finding("E20", path, "{} in HEAD: change the file, commit, then ordexa next; rotate a real secret".format(
        name))


def _judge(ctx, path, text, place, found, seen, allowed=False):
    """Every pattern in a text (P2c-2b item 3). A PEM header is an observation only when ``allowed``: every path the
    blob had, in HEAD and in history, is a test or test-support file; a ref never is (P2c-2c item 2)."""
    for name in sorted({n for n, _m in secrets.find(text)}):
        if name == "PEM private key" and allowed:
            seen.append("observation: {} holds a PEM private-key header (a test-side file: exported)".format(path))
        else:
            found.append(_hit(ctx, path, name, place))


def _paths(root, refs):
    """blob -> {(path, commit)}: every path every file had in the bundled history, renamed ones included."""
    out, commit = {}, None
    for line in (evidence.text(root, ["log", "--no-renames", "--no-abbrev", "--raw", "--root", "-m", "--format=%H"] +
                               refs) or
                 "").splitlines():
        if line and not line.startswith(":"):
            commit = line.strip()
        elif line.startswith(":"):
            meta, _tab, path = line.partition("\t")
            blob = meta.split()[3]
            if set(blob) != {"0"}:
                out.setdefault(blob, set()).add((path, commit))
    return out


def scan(ctx, head, history_too):
    """(E20 findings, observation lines) over everything the bundle and zip carry, as they carry it (P2c-2b item 3,
    P2c-2c item 2): HEAD's blobs and path names, and unless ``--no-history`` every ref name, every object reachable
    from the bundled refs (blobs, commit and tag messages, nested tags too) and every path a file had."""
    root, classifier, found, seen = ctx.root, Classifier(ctx), [], []
    current = evidence.blobs(root, head)
    refs = _refs(root)
    had = _paths(root, refs) if history_too else {}
    side = ("test", "test-support")
    for path, obj in sorted(current.items()):
        allowed = classifier.of(path) in side and all(classifier.of(p) in side for p, _c in had.get(obj, ()))
        _judge(ctx, path, _blob_text(root, obj), "HEAD", found, seen, allowed)
        _judge(ctx, path, path, "HEAD", found, seen)
    with tempfile.TemporaryDirectory() as folder:
        found += [Finding("E20", path, "{}: the export would not restore it".format(why)) for path, why in
                  evidence.extract(root, head, folder) if "symlink" in why]
    if not history_too:
        return found, seen
    for ref in ["refs/heads/" + r if not r.startswith("refs/") else r for r in refs[1:]]:  # every ref name listed
        for name, _m in secrets.find(ref)[:1]:
            found.append(Finding("E20", "ref " + secrets.redact(ref), "{} in a ref name the bundle lists: {}; "
                                 "rotate a real secret".format(name, "rename the branch" if ref.startswith(
                                     "refs/heads/") else "delete the ref (it is not Ordexa's own)")))
    done = set(current.values())
    for path, commit in sorted({pc for pairs in had.values() for pc in pairs if pc[0] not in current}):
        _judge(ctx, path, path, commit[:12], found, seen)  # every name a file had (P2c-2c item 2)
    direct = [line.split(" ", 2) for line in (evidence.text(root, ["for-each-ref", "--format=%(objectname) "
                                                                    "%(objecttype) %(refname)", "refs/ordexa/"]) or
                                               "").splitlines()]
    for obj, kind, ref in direct:  # a blob or tag a ref points at directly: never a test-side file
        done.add(obj)
        if kind in ("blob", "tag"):
            _judge(ctx, ref, _blob_text(root, obj), "HEAD" if kind == "blob" else obj[:12], found, seen)
    listing = [line.partition(" ") for line in (evidence.text(root, ["rev-list", "--objects"] + refs) or "").split(
        "\n") if line]
    kinds = dict(zip([o for o, _s, _p in listing], (evidence.git(root, ["cat-file", "--batch-check=%(objecttype)"], (
        "\n".join(o for o, _s, _p in listing) + "\n").encode("ascii")).decode().split()) if listing else []))
    for obj, _sep, path in listing:
        kind = kinds.get(obj)
        if path and path not in current:
            _judge(ctx, path, path, _added(root, refs, obj), found, seen)
        if kind in ("commit", "tag"):  # nested tags too (P2c-2c item 2)
            _judge(ctx, "{} {}".format(kind, obj[:12]), _blob_text(root, obj), obj[:12], found, seen)
        elif kind == "blob" and obj not in done:
            done.add(obj)
            names = sorted(had.get(obj, ())) or [(path or obj[:12], None)]
            allowed = all(classifier.of(p) in side for p, _c in names) and bool(path)
            _judge(ctx, names[0][0], _blob_text(root, obj), _added(root, refs, obj), found, seen, allowed)
    unique = {(f.location, f.message): f for f in found}
    return list(unique.values()), sorted(set(seen))


def _added(root, refs, obj):
    """The commit that added an object (P2c-2b item 10): the oldest commit that changes its count."""
    out = (evidence.text(root, ["log", "--format=%H", "--reverse", "--find-object=" + obj] + refs) or "?").split()
    return (out or ["?"])[0][:12]


def _refs(root):
    branch = evidence.branch(root)
    return ["HEAD"] + ([branch] if branch and branch != "HEAD" else []) + (
        evidence.text(root, ["for-each-ref", "--format=%(refname)", "refs/ordexa/"]) or "").split()


def run(ctx, folder, no_history):
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"  # scan, zip and bundle read the same objects (P2c-2c item 2)
    root = str(ctx.root)
    target = os.path.abspath(os.path.join(root, folder) if not os.path.isabs(folder) else folder)
    name = os.path.basename(os.path.realpath(root))
    gitdir = (evidence.text(root, ["rev-parse", "--absolute-git-dir"]) or "").strip()
    if _inside(target, root) or (gitdir and _inside(target, gitdir)):
        raise OrdexaError("E20", folder, "the export would be written inside the project",
                          hint=["ordexa handoff --export ../{}-export".format(name)])
    if os.path.lexists(target) and not os.path.isdir(target):
        raise OrdexaError("I02", folder, "this is an existing file: give a new folder (P2c-2b item 7)")
    if os.path.isdir(target) and os.listdir(target):
        raise OrdexaError("I02", folder, "the folder is not empty: give a new one")
    pending = evidence.dirty(root)
    if pending:
        raise OrdexaError("E12", pending[0], "commit everything first ({} uncommitted)".format(len(pending)),
                          hint=["git add -A", "git commit -m handoff", "ordexa handoff --export " + folder])
    hists = history.all_histories(ctx)
    stale = deliver.stale(ctx, hists)
    command = "ordexa handoff --export " + folder + " --no-history" * bool(no_history)
    if stale:
        deliver.write(ctx, hists)
        raise OrdexaError("S01", stale[0], "the delivery documents were out of date and are written now: commit "
                          "them, then export", hint=["git add " + " ".join(stale), "git commit -m handoff", command])
    head = evidence.head(root)
    found, seen = scan(ctx, head, not no_history)
    if found:
        raise OrdexaError(found[0].code, found[0].location, found[0].message, findings=found, hint=_way_out(
            ctx, found, command))
    os.makedirs(target, exist_ok=True)
    stem = os.path.join(target, "{}-{}".format(name, head[:12]))
    with tempfile.TemporaryDirectory() as files:
        evidence.extract(root, head, files)
        archive = stem + ("-no-history" if no_history else "") + ".zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
            for top, dirs, names in os.walk(files):
                for item in sorted(names + [d for d in dirs if os.path.islink(os.path.join(top, d))]):
                    full = os.path.join(top, item)
                    rel = os.path.relpath(full, files).replace(os.sep, "/")
                    if os.path.islink(full):  # stored as a link, never followed (P2c-2b item 7)
                        info = zipfile.ZipInfo(rel)
                        info.create_system, info.external_attr = 3, 0o120777 << 16
                        out.writestr(info, os.readlink(full))
                    else:
                        out.write(full, rel)
    lines = seen + ["Wrote " + archive]
    if no_history:
        print("\n".join(lines + ["It holds HEAD's files only: no history and no evidence (run records)."]))
        return 0
    bundle = stem + ".bundle"
    evidence.git(root, ["bundle", "create", bundle] + _refs(root))
    lines += ["Wrote " + bundle, "Check it: git bundle verify " + bundle,
              "Restore: git clone {0} <dir>, then git -C <dir> fetch {0} '+refs/ordexa/*:refs/ordexa/*'".format(bundle)]
    print("\n".join(lines + [self_check(ctx, hists, bundle)]))
    return 0


def _way_out(ctx, found, command):
    """The printed path for the first E20 (P2c-2b item 2): --no-history for history and records, the source's
    re-registration, or the fix commit; Ordexa's own file in HEAD has none (a limit)."""
    first = found[0]
    if first.location.startswith("ref refs/heads/"):
        return ["git branch -m delivery", command]
    if first.location.startswith("ref refs/ordexa/"):
        prefix = first.location[4:].split(secrets.REDACTED)[0]
        prefix = prefix[:prefix.rfind("/") + 1]
        if prefix.count("/") > 2 and not prefix.startswith(("refs/ordexa/runs/", "refs/ordexa/milestones/",
                                                             "refs/ordexa/against/")):
            return ["git for-each-ref --format='delete %(refname)' {} | git update-ref --stdin".format(prefix),
                    command]
        return ["git for-each-ref refs/ordexa/", command]
    if all("history:" in f.message or f.location.startswith("refs/ordexa/") for f in found):
        return [command + " --no-history"]
    if "registered source" in first.message:
        return ["ordexa intake add " + first.location, "git commit -m 'source updated'", "ordexa next"]
    if "Ordexa's own file" in first.message:
        return ["ordexa help delivery"]
    return ["git commit -am 'remove the secret'", "ordexa next"]


def self_check(ctx, hists, bundle):
    """Clone from the bundle in a temp folder, fetch the runs, and compare doctor and the delivery status."""
    from ordexa import coord, doctor
    with tempfile.TemporaryDirectory() as scratch:
        clone = os.path.join(scratch, "clone")
        for args in (["clone", "-q", bundle, clone], ["-C", clone, "fetch", "-q", bundle,
                                                       "+refs/ordexa/*:refs/ordexa/*"]):
            done = subprocess.run(["git"] + args, capture_output=True, text=True)
            if done.returncode:
                raise OrdexaError("E20", bundle, "self-check: git {} failed: {}".format(args[0], (
                    done.stderr or "").strip()[:200]))
        local = os.path.join(str(ctx.root), ".ordexa", "local")
        if os.path.isdir(local):  # machine-local state (the canary) is not exported; doctor needs it
            shutil.copytree(local, os.path.join(clone, ".ordexa", "local"), dirs_exist_ok=True)
        other = coord.Context(clone)
        theirs = deliver.status(other, history.all_histories(other))
        ok = doctor.report(clone, canary=False)[1] == doctor.report(str(ctx.root), canary=False)[1]
        mine = deliver.status(ctx, hists)
        if theirs != mine or not ok:
            raise OrdexaError("E20", bundle, "self-check: the clone differs (delivery status “{}”, here “{}”; doctor "
                              "{})".format(theirs, mine, "same" if ok else "differs"))
    return "Self-check: a clone from the bundle, with the runs fetched, has the same doctor result and status."
