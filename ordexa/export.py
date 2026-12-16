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
from ordexa.classes import TEST_SIDE, Classifier
from ordexa.errors import Finding, OrdexaError


def _inside(path, folder):
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _blob_text(root, obj):
    return evidence.git(root, ["cat-file", "blob", obj]).decode("utf-8", "replace")


def scan(ctx, head, history_too):
    """(E20 findings, observation lines): HEAD's blobs, and unless ``--no-history`` every blob reachable from the
    refs the bundle carries. The match itself is never printed."""
    root, classifier, found, seen = ctx.root, Classifier(ctx), [], []
    current = evidence.blobs(root, head)
    for path, obj in sorted(current.items()):
        for name, _match in secrets.find(_blob_text(root, obj))[:1]:
            if name == "PEM private key" and classifier.of(path) in TEST_SIDE:
                seen.append("observation: {} holds a PEM private-key header (a test-side file: exported)".format(path))
            else:
                found.append(Finding("E20", path, "{} in HEAD: change the file and commit; rotate a real "
                                                  "secret".format(name)))
    with tempfile.TemporaryDirectory() as folder:
        found += [Finding("E20", path, "{}: the export would not restore it".format(why)) for path, why in
                  evidence.extract(root, head, folder) if "symlink" in why]
    if history_too:
        refs = _refs(root)
        listing = evidence.text(root, ["rev-list", "--objects"] + refs) or ""
        for line in listing.splitlines():
            obj, _sep, path = line.partition(" ")
            if not path or obj in current.values() or (evidence.text(root, ["cat-file", "-t", obj]) or "").strip(
                    ) != "blob":
                continue
            for name, _match in secrets.find(_blob_text(root, obj))[:1]:
                if name == "PEM private key" and classifier.of(path) in TEST_SIDE:
                    continue
                commit = (evidence.text(root, ["log", "--format=%H", "-1", "--find-object=" + obj] + refs) or "?")
                found.append(Finding("E20", path, "history: at {} ({}): export with --no-history; rotate a real "
                                     "secret; rewriting history is outside Ordexa (the run records would no longer "
                                     "match)".format(commit.strip()[:12], name)))
    return found, seen


def _refs(root):
    branch = evidence.branch(root)
    return ["HEAD"] + ([branch] if branch and branch != "HEAD" else []) + (
        evidence.text(root, ["for-each-ref", "--format=%(refname)", "refs/ordexa/"]) or "").split()


def run(ctx, folder, no_history):
    root = str(ctx.root)
    target = os.path.abspath(os.path.join(root, folder) if not os.path.isabs(folder) else folder)
    name = os.path.basename(os.path.realpath(root))
    gitdir = (evidence.text(root, ["rev-parse", "--absolute-git-dir"]) or "").strip()
    if _inside(target, root) or (gitdir and _inside(target, gitdir)):
        raise OrdexaError("E20", folder, "the export would be written inside the project",
                          hint=["ordexa handoff --export ../{}-export".format(name)])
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
        hint = [command + " --no-history"] if all("history:" in f.message for f in found) else ["ordexa next"]
        raise OrdexaError(found[0].code, found[0].location, found[0].message, findings=found, hint=hint)
    os.makedirs(target, exist_ok=True)
    stem = os.path.join(target, "{}-{}".format(name, head[:12]))
    with tempfile.TemporaryDirectory() as files:
        evidence.extract(root, head, files)
        archive = stem + ("-no-history" if no_history else "") + ".zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
            for top, _dirs, names in os.walk(files):
                for item in sorted(names):
                    full = os.path.join(top, item)
                    out.write(full, os.path.relpath(full, files).replace(os.sep, "/"))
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
