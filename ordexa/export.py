"""``ordexa handoff --export <folder> [--no-history]`` (P2c-2 §2.5): a git bundle (HEAD, its branch, every
``refs/ordexa/*``) and a zip of HEAD's files, after E20's scan for high-confidence secrets and symlinks leaving the
repository; then a self-check: a clone from the bundle, with the runs fetched, gives the same doctor result and
delivery status (PLAN v4.31)."""
import json
import os
import shlex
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


def _glob(ref):
    """A for-each-ref pattern that matches the ref without printing its match: the match after its first four
    characters becomes ?, and glob characters elsewhere are escaped."""
    import re
    match = secrets.find(ref)[0][1]
    head, _sep, tail = ref.partition(match)
    escape = (lambda t: re.sub(r"([*?\[])", r"\\\1", t))
    return escape(head) + escape(match[:4]) + "?" * (len(match) - 4) + escape(tail)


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
    kind = {src["path"]: src.get("kind") or "prd" for src in ctx.sources}.get(path)
    if kind:  # P2d-0 item 5: the printed re-registration names its kind
        return Finding("E20", path, "{} in the registered source: change it with the owner, ordexa intake add {} "
                       "--kind {}, commit, ordexa next (the scope is confirmed again); rotate a real secret".format(
                           name, shlex.quote(path), kind))
    owners = (getattr(ctx, "accepted", None) or {}).get(path)
    if owners:  # P2d-0 item 6: an accepted test of a DONE task changes through the amendment that reopens it
        return Finding("E20", path, "{} in an accepted test of {}: change it through the amendment that reopens {} "
                       "(the rules require it), then ordexa next; rotate a real secret".format(
                           name, ", ".join(owners), ", ".join(owners)), entry=owners)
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


def _tree(root, obj, recursive=False):
    """[(mode, type, object, name)] of a tree or commit, from plumbing (no user config takes part)."""
    out = evidence.git(root, ["ls-tree", "-z"] + ["--full-tree", "-r"] * bool(recursive) + [obj], check=False) or b""
    rows = []
    for item in out.decode("utf-8", "replace").split("\0"):
        if item:
            meta, _tab, name = item.partition("\t")
            rows.append(tuple(meta.split()) + (name,))
    return rows


def _history(root, refs):
    """(listing, kinds, blob -> {(path, commit)}, objects hung on a ref without a commit): what the bundle carries,
    read from the objects themselves (P2d-0 item 3)."""
    listing = [line.partition(" ") for line in (evidence.text(root, ["rev-list", "--objects"] + refs) or "").split(
        "\n") if line]
    kinds = dict(zip([o for o, _s, _p in listing], (evidence.git(root, ["cat-file", "--batch-check=%(objecttype)"], (
        "\n".join(o for o, _s, _p in listing) + "\n").encode("ascii")).decode().split()) if listing else []))
    had = {}
    for commit in [o for o, _s, _p in listing if kinds.get(o) == "commit"]:
        for _mode, kind, obj, path in _tree(root, commit, recursive=True):
            if kind == "blob":
                had.setdefault(obj, set()).add((path, commit))
    hung = [ref for obj, kind, ref in (line.split(" ", 2) for line in (evidence.text(root, [
        "for-each-ref", "--format=%(objectname) %(objecttype) %(refname)"] + refs) or "").splitlines()) if kind != (
        "commit")]
    reached = {o for o, _s, _p in [line.partition(" ") for line in (evidence.text(root, ["rev-list", "--objects"] +
                                                                                    hung) or "").split("\n")]
               if o} if hung else set()
    return listing, kinds, had, reached


def scan(ctx, head, history_too):
    """(E20 findings, observation lines) over everything the bundle and zip carry, as they carry it (P2c-2b item 3,
    P2c-2c item 2, P2d-0 item 3): HEAD's blobs and path names, and unless ``--no-history`` every ref name, every
    object reachable from the bundled refs (blobs, commit and tag messages, nested tags), and every entry name of
    every tree. A PEM header is an observation only for a blob reached through commits alone, at test-side paths."""
    root, classifier, found, seen = ctx.root, Classifier(ctx), [], []
    current = evidence.blobs(root, head)
    refs = _refs(root)
    listing, kinds, had, hung = _history(root, refs) if history_too else ([], {}, {}, set())
    side = ("test", "test-support")

    def allowed(obj, paths):
        return bool(paths) and obj not in hung and all(classifier.of(p) in side for p in paths)

    for path, obj in sorted(current.items()):
        _judge(ctx, path, _blob_text(root, obj), "HEAD", found, seen, allowed(obj, {path} | {
            p for p, _c in had.get(obj, ())}))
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
                                     "refs/heads/") else "delete the ref (it is not Ordexa's own)"), entry=_glob(
                                         ref)))
    done = set(current.values())
    direct = [line.split(" ", 2) for line in (evidence.text(root, ["for-each-ref", "--format=%(objectname) "
                                                                    "%(objecttype) %(refname)", "refs/ordexa/"]) or
                                               "").splitlines()]
    for obj, kind, ref in direct:  # a blob or tag a ref points at directly: never a test-side file
        done.add(obj)
        if kind in ("blob", "tag"):
            _judge(ctx, ref, _blob_text(root, obj), "HEAD" if kind == "blob" else obj[:12], found, seen)
    for obj, _sep, path in listing:
        kind = kinds.get(obj)
        if kind == "tree":  # every entry name of every tree, gitlinks included (P2d-0 item 3)
            for _mode, _kind, _obj, name in _tree(root, obj):
                full = "{}/{}".format(path, name) if path else name
                if full not in current:
                    _judge(ctx, full, name, _added(root, refs, obj), found, seen)
        elif kind in ("commit", "tag"):  # nested tags too (P2c-2c item 2)
            _judge(ctx, "{} {}".format(kind, obj[:12]), _blob_text(root, obj), obj[:12], found, seen)
        elif kind == "blob" and obj not in done:
            done.add(obj)
            names = sorted(p for p, _c in had.get(obj, ())) or [path or obj[:12]]
            _judge(ctx, names[0], _blob_text(root, obj), _added(root, refs, obj), found, seen, allowed(
                obj, {p for p, _c in had.get(obj, ())}))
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
    command = "ordexa handoff --export " + shlex.quote(folder) + " --no-history" * bool(no_history)
    if stale:
        deliver.write(ctx, hists)
        raise OrdexaError("S01", stale[0], "the delivery documents were out of date and are written now: commit "
                          "them, then export", hint=["git add " + " ".join(stale), "git commit -m handoff", command])
    head = evidence.head(root)
    from ordexa.build import accepted_tests
    ctx.accepted = accepted_tests(ctx, hists)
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
    if first.location.startswith("ref refs/heads/"):  # a name that does not exist yet (P2d-0 item 4)
        taken = set((evidence.text(ctx.root, ["for-each-ref", "--format=%(refname:short)", "refs/heads/"]) or
                     "").split())
        return ["git branch -m " + next(n for n in ["delivery"] + ["delivery-{}".format(i) for i in range(2, 99)]
                                        if n not in taken), command]
    if first.location.startswith("ref refs/ordexa/"):  # only that ref, never through a symbolic ref, quoted
        return ["git for-each-ref --format='delete %(refname)' {} | git update-ref --no-deref --stdin".format(
            shlex.quote(first.entry)), command]
    if first.entry and "accepted test of" in first.message:
        line = json.dumps({"kind": "amendment", "reason": "remove a secret-shaped value from an accepted test",
                           "reopen": first.entry}, separators=(",", ":"))
        return ["printf '%s\\n' {} > ordexa.batch.jsonl".format(shlex.quote(line)),
                "ordexa amend propose --from ordexa.batch.jsonl", "ordexa amend apply", "ordexa next"]
    if all("history:" in f.message or f.location.startswith("refs/ordexa/") for f in found):
        return [command + " --no-history"]
    if "registered source" in first.message:
        kind = {src["path"]: src.get("kind") or "prd" for src in ctx.sources}.get(first.location, "prd")
        return ["ordexa intake add {} --kind {}".format(shlex.quote(first.location), kind), "git add -A",
                "git commit -m 'source updated' -- {} .ordexa".format(shlex.quote(first.location)), "ordexa next"]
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
