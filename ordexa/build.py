"""The construction loop (D-05, §5.5.2, §5.5.3): begin, run red|green|refactor, submit, close.

Task progress is derived from the run records on HEAD's history (``history.py``); nothing hand-editable changes
it. Refusals (state, overlays, E12, E08, E10, I02) write no Run and name a path that works now; results that do
not meet the bar (failed tests, E07, E09, E11, E23) are written as failed Runs.
TODO -> ACTIVE -> RED_OK -> GREEN_OK -> [REFACTOR_OK] -> L1_OK -> DONE (DONE@L1, self-verified); after the first
GREEN attempt a task can run red or green again at any time (rework, §5.5.2).
"""
import os
import shutil
import tempfile

from ordexa import coord, evidence, plan, runner, statics, verify
from ordexa.classes import DEFAULT_CLASSES, TEST_SIDE, in_scope
from ordexa.errors import Finding, OrdexaError
from ordexa.history import IN_PROGRESS, all_histories, approval, triggers

LEVEL = {"L0": "L0（自验证）", "L1": "L1（自验证）"}
ALLOWED = {"red": IN_PROGRESS, "green": ("RED_OK", "GREEN_OK", "REFACTOR_OK", "L1_OK"),
           "refactor": ("GREEN_OK", "REFACTOR_OK", "L1_OK")}
ACCEPTED = {"new": ("ASSERTION", "NOT_IMPLEMENTED"), "changed": ("ASSERTION",)}


def refuse(code, location, message, hint=None, findings=None):
    raise OrdexaError(code, location, message, findings=findings, hint=hint)


def _fail(findings, hint=None):
    raise OrdexaError(findings[0].code, findings[0].location, findings[0].message, findings=findings, hint=hint)


def expected(ctx, task):
    """Scenario token -> effective repeat: max(given, 3 for a high-risk requirement else 1) (D-05)."""
    found = {}
    for sid in task.get("scenarios", []):
        scenario = ctx.ledger.get("scenario", sid)
        if scenario:
            requirement = ctx.ledger.get("requirement", scenario.get("requirement")) or {}
            found[scenario["token"]] = max(scenario.get("repeat") or 1, 3 if requirement.get("risk") == "high" else 1)
    return found


def missing_details(ctx, task):
    """Scenario IDs of the task that lack given/when/then."""
    return [sid for sid in task.get("scenarios", [])
            if not all((ctx.ledger.get("scenario", sid) or {}).get(k) for k in ("given", "when", "then"))]


def overlays(ctx, task):
    """Repository, ledger integrity, BLOCKED/WAITING, ledger rules and views (checked before the tree)."""
    if not evidence.is_repo(ctx.root):
        refuse("S01", str(ctx.root), "building needs a git repository with at least one commit",
               hint=["git init", "git add -A", "git commit -m project"])
    broken = verify.run(ctx.ledger, ctx.sources, verify.INTEGRITY)
    if broken:
        _fail(broken)
    status, reason = coord.task_statuses(ctx.ledger)[task["id"]]
    if status != "TODO":
        refuse("S01", task["id"], "{} is {}: {} (blocked tasks cannot begin, run, submit or close)".format(
            task["id"], status, reason), hint=["ordexa verify"])
    found = verify.run(ctx.ledger, ctx.sources, ("E04", "E05", "E06")) + plan.check(ctx)
    if found:
        _fail(found, hint=["ordexa next"])
    if coord.state(ctx) != "PLANNED":
        refuse("S01", plan.SCOPE, "the project is not PLANNED (scope or plan changed); building waits",
               hint=["ordexa next"])


def clean(ctx, classifier, whole, then):
    """E12: begin/submit/close need everything committed; run allows files that do not count."""
    changed = evidence.dirty(ctx.root)
    if not whole:
        changed = classifier.counted(changed)
    if changed:
        _fail([Finding("E12", path, "uncommitted change") for path in changed],
              hint=["git add -A", "git commit -m wip", then])


def ensure_canary(ctx, run):
    """Run the canary once per environment fingerprint; refuse with D01 when it cannot report a failure."""
    if canary_ok(ctx, run):
        return
    result = run.canary()
    evidence.write_canary(ctx.root, result)
    if not result["ok"]:
        refuse("D01", run.python, "runner canary failed: {}".format(result["detail"]), hint=["ordexa doctor"])


def canary_ok(ctx, run=None):
    """True when a passing canary is recorded on this machine for the current environment fingerprint."""
    run = run or runner.Runner(ctx.root, ctx.config)
    recorded = evidence.read_canary(ctx.root)
    return bool(recorded and recorded.get("ok") and recorded.get("env") and recorded["env"] == run.fingerprint())


def active(ctx, hists):
    """The task in progress, or refuse."""
    tasks = [t for t in ctx.ledger.of("task") if hists[t["id"]].state in IN_PROGRESS]
    if not tasks:
        refuse("S01", "tasks", "no task is in progress", hint=["ordexa next"])
    return tasks[0]


def begin(ctx, ident):
    """``begin <T>``: S1 row A. Records the base commit, the file classes, the branch and the environment."""
    task = ctx.ledger.get("task", ident)
    if task is None:
        refuse("E01", ident, "no task " + ident, hint=["ordexa add --list task"])
    hists = all_histories(ctx)
    busy = [t for t, h in hists.items() if h.state in IN_PROGRESS]
    if busy:
        refuse("S01", busy[0], "{} is in progress; one task at a time".format(busy[0]), hint=["ordexa next"])
    if hists[ident].state != "TODO":
        refuse("S01", ident, "{} is already {}".format(ident, hists[ident].state), hint=["ordexa next"])
    overlays(ctx, task)
    waiting = [d for d in task.get("depends_on", []) if hists.get(d) and hists[d].state != "DONE"]
    if waiting:
        refuse("S01", ident, "dependencies are not DONE: " + ", ".join(waiting), hint=["ordexa next"])
    lacking = missing_details(ctx, task)
    if lacking:
        refuse("S01", ident, "scenarios need given/when/then first: " + ", ".join(lacking), hint=["ordexa next"])
    clean(ctx, hists[ident].classifier(), True, "ordexa begin " + ident)
    run = runner.Runner(ctx.root, ctx.config)
    ensure_canary(ctx, run)
    commit = evidence.head(ctx.root)
    return evidence.write_run(ctx.root, ident, {
        "phase": "begin", "ok": True, "commit": commit, "tree": evidence.tree_of(ctx.root, commit), "level": "L0",
        "classes": ctx.config.get("classes") or DEFAULT_CLASSES, "branch": evidence.branch(ctx.root),
        "env": run.fingerprint()})


def restore(base, files):
    """Set files (added ones included) back to how they were at ``base``."""
    return "git restore --source={} --staged --worktree -- {}".format(base, " ".join(files))


def _park_hint(base, files, first, last):
    """Set ``files`` back to ``base`` in a commit, run ``first``, revert that commit, run ``last`` (§5.5.3 RED 2)."""
    return [restore(base, files), "git commit -m 'park changes'",
            "ordexa run " + first, "git revert --no-edit HEAD"] + (["ordexa run " + last] if last else ["ordexa next"])


def interval_rules(ctx, task, hist, classifier, phase, head):
    """E08 (red: no src since the last written run) and E10 (green/refactor: only scope src since the last ok RED)."""
    last_red = hist.last("red", ok=True)
    if phase == "red":
        base = hist.last()["commit"]
        changed = classifier.counted(evidence.changed_files(ctx.root, base, head))
        srcs = [p for p in changed if classifier.of(p) == "src"]
        if not srcs:
            return
        tests = [p for p in changed if classifier.of(p) in TEST_SIDE]
        if not last_red:
            hint = _park_hint(base, srcs, "red", "green") if tests else \
                [restore(base, srcs), "git commit -m 'park changes'", "ordexa next"]
        elif tests:
            hint = _park_hint(last_red["commit"], tests, "green", "red")
        else:
            hint = ["ordexa run green"]
        _fail([Finding("E08", p, "src changed since the last run ({}); RED takes test-side changes only".format(
            base[:12])) for p in srcs], hint=hint)
    base = last_red["commit"]
    changed = classifier.counted(evidence.changed_files(ctx.root, base, head))
    bad = [p for p in changed if not (classifier.of(p) == "src" and in_scope(p, task["write_scope"]))]
    if not bad:
        return
    tests = [p for p in bad if classifier.of(p) in TEST_SIDE]
    outside = [p for p in bad if p not in tests]
    findings = [Finding("E10", p, "{} file changed since the last ok RED; test-side changes go through run red"
                        .format(classifier.of(p))) for p in tests]
    findings += [Finding("E10", p, "src outside the write scope {}; revert it, or widen the write scope (add, then "
                         "plan)".format(", ".join(task["write_scope"]))) for p in outside]
    srcs = [p for p in changed if p not in bad]
    if outside:
        hint = [restore(base, outside), "git commit -m 'revert out-of-scope changes'", "ordexa run " + phase]
    elif srcs:
        hint = _park_hint(base, tests, "green", "red")
    else:
        hint = ["ordexa run red"]
    _fail(findings, hint=hint)


def run_tests(ctx, run, cwd, tokens, scopes, frame_class, repeats):
    """Collect, check the inventory, execute. Returns (by_token, results, argvs, findings, unknown, meta)."""
    items, _errors = runner.collect(run, cwd, scopes, frame_class)
    known = {sc["token"] for sc in ctx.ledger.of("scenario")}
    by_token, found, unknown = runner.inventory(items, tokens, known)
    rounds, argvs, meta = runner.execute(run, cwd, by_token, repeats)
    found += runner.outcome_findings(by_token, rounds)
    return by_token, runner.summarize(by_token, rounds, scopes, frame_class), argvs, found, unknown, meta


def foreign_imports(ctx, meta, checkout, scopes):
    """Imported modules from the working tree (not the checkout) whose file lies in a write scope (C3)."""
    base, out = os.path.realpath(str(ctx.root)), os.path.realpath(str(checkout))
    found = []
    for path in meta.get("modules", ()):
        full = os.path.realpath(path)
        if full.startswith(out + os.sep) or not full.startswith(base + os.sep):
            continue
        rel = os.path.relpath(full, base).replace(os.sep, "/")
        if in_scope(rel, scopes):
            found.append(rel)
    return sorted(found)


class Checkout:
    """A clean extract of a commit in the temp folder, optionally with the test side of another commit."""

    def __init__(self, ctx, run, commit, test_side_from=None, classifier=None):
        self.folder = tempfile.mkdtemp(prefix="ordexa-co-", dir=run.tmp)
        evidence.extract(ctx.root, commit, self.folder)
        self.mismatches = evidence.tree_mismatches(ctx.root, commit, self.folder)
        if test_side_from:
            for path in evidence.changed_files(ctx.root, test_side_from, commit):
                if classifier.of(path) not in TEST_SIDE:
                    continue
                target = os.path.join(self.folder, *path.split("/"))
                data = evidence.git(ctx.root, ["show", "{}:{}".format(test_side_from, path)], check=False)
                if data is None:
                    if os.path.exists(target):
                        os.unlink(target)
                else:
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with open(target, "wb") as handle:
                        handle.write(data)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        shutil.rmtree(self.folder, ignore_errors=True)


def _static_checks(ctx, by_token, tokens):
    """E09 own-assert findings and the observations of a RED (test function not found, two tokens)."""
    found, observations = [], {}
    for token, item in sorted(by_token.items()):
        info = statics.find(ctx.root, item["nodeid"])
        if info is None:
            observations["missing-test-function:" + token] = item["nodeid"]
        elif not info[1]:
            found.append(Finding("E09", item["nodeid"], "test body has no assert, pytest.raises/warns or "
                                                       "self.assert*; it cannot fail on its own"))
        if len(item["tokens"] & set(tokens)) > 1:
            observations["two-tokens:" + item["nodeid"]] = ", ".join(sorted(item["tokens"]))
    return found, observations


def _identities(ctx, by_token):
    """token -> {nodeid, ast}, and test file -> hash of its code outside the test functions."""
    found, files = {}, {}
    for token, item in by_token.items():
        info = statics.find(ctx.root, item["nodeid"])
        found[token] = {"nodeid": item["nodeid"], "ast": info[0] if info else None}
        rel = item["nodeid"].partition("::")[0]
        files[rel] = statics.outside(ctx.root, rel)
    return found, files


def _beats(ctx, run, task, hist, classifier, against, required, prior, scopes):
    """token -> counterexamples that beat it: the new test fails with ASSERTION on the counterexample's src, and the
    old version (test side of the last ok RED) passes there. Invalid counterexamples (imports from the working
    tree) beat nothing."""
    beaten, notes = {t: [] for t in required}, []
    last_red = hist.last("red", ok=True)
    for commit in against:
        with Checkout(ctx, run, commit) as new:
            frames = runner.project_frames(new.folder, classifier)
            by, results, _a, _f, _u, meta = run_tests(ctx, run, new.folder, {t: 1 for t in required}, scopes,
                                                      frames, {})
            bad = foreign_imports(ctx, meta, new.folder, scopes)
        if bad:
            notes.append("counterexample {} invalid: imports {} from the working tree".format(commit[:12],
                                                                                          ", ".join(bad)))
            continue
        winners = [t for t in required if results.get(t, {}).get("outcome") == "failed"
                   and results[t].get("class") == "ASSERTION"]
        olds = [t for t in winners if t in prior and last_red]
        passed_old = set()
        if olds:
            with Checkout(ctx, run, commit, last_red["commit"], classifier) as old:
                frames = runner.project_frames(old.folder, classifier)
                _by, old_results, _a, _f, _u, meta = run_tests(ctx, run, old.folder, {t: 1 for t in olds}, scopes,
                                                               frames, {})
                if not foreign_imports(ctx, meta, old.folder, scopes):
                    passed_old = {t for t in olds if old_results.get(t, {}).get("outcome") == "passed"}
        for token in winners:
            if token not in prior or token in passed_old:
                beaten[token].append(commit)
    return beaten, notes


def _red_judgement(ctx, run, task, hist, classifier, by_token, results, against, unproven, scopes):
    """§5.5.3 RED rules 4-7: the required set, counterexamples, --unproven, test changes and hooks."""
    tokens = expected(ctx, task)
    found, observations = _static_checks(ctx, by_token, tokens)
    current, files = _identities(ctx, by_token)
    last_red = hist.last("red", ok=True)
    prior = (last_red or {}).get("identities") or {}
    changed = sorted(t for t in current if t in prior and current[t]["ast"] != prior[t]["ast"])
    required = sorted(t for t in current if t not in prior) + changed
    pending = [t for t in required if not (results.get(t, {}).get("outcome") in ("failed", "error") and
                                           results[t].get("class") in ACCEPTED["changed" if t in prior else "new"])]
    pending = [t for t in pending if t not in unproven]
    beaten, notes = _beats(ctx, run, task, hist, classifier, against, pending, prior, scopes) if against and \
        pending else ({}, [])
    for token in pending:
        if beaten.get(token):
            continue
        result, item = results.get(token, {}), by_token.get(token)
        if item is None:
            continue
        why = "passed on HEAD and no counterexample beat it (give one: run red --against <commit>)" \
            if result.get("outcome") == "passed" else "failed with {} ({} accepted for a {} test)".format(
                result.get("class"), " or ".join(ACCEPTED["changed" if token in prior else "new"]),
                "changed" if token in prior else "new")
        if token in prior:
            why += "; if the change cannot be proven stronger: run red --unproven " + token
        found.append(Finding("E09", item["nodeid"], why))
    head = evidence.head(ctx.root)
    test_change = []
    if hist.green_attempted() and last_red:
        test_change += ["accepted test {} changed".format(t) for t in changed]
        test_change += ["accepted test {} removed".format(t) for t in prior if t not in current]
        for rel, digest in files.items():
            if rel in (last_red.get("files") or {}) and last_red["files"][rel] != digest:
                test_change.append("code outside the tests changed in " + rel)
        for path in classifier.counted(evidence.changed_files(ctx.root, last_red["commit"], head)):
            if classifier.of(path) in ("test-support", "config"):
                test_change.append("{} changed: {}".format(classifier.of(path), path))
    for path in evidence.changed_files(ctx.root, hist.last()["commit"], head):
        if classifier.of(path) == "config" and os.path.exists(os.path.join(str(ctx.root), path)):
            for hook in statics.hooks(ctx.root, path):
                observations["hook:{}:{}".format(path, hook)] = "result-changing hook or plugin"
    return found, {"identities": current, "files": files, "required": required, "changed": changed,
                   "against": list(against), "beaten": {t: c for t, c in beaten.items() if c},
                   "unproven": sorted(unproven), "test_change": test_change, "observations": observations,
                   "notes": notes}


def _validate_against(ctx, task, classifier, against, head):
    """A counterexample differs from HEAD only in write-scope src (I02 otherwise); pin it under refs/ordexa/."""
    for commit in against:
        full = evidence.text(ctx.root, ["rev-parse", "--verify", "--quiet", commit + "^{commit}"])
        if not full or full == head:
            refuse("I02", commit, "--against needs a commit other than HEAD", hint=["git log --oneline --all"])
        diff = evidence.changed_files(ctx.root, head, full)
        bad = [p for p in diff if not (classifier.of(p) == "src" and in_scope(p, task["write_scope"]))]
        if bad or not diff:
            refuse("I02", commit, "a counterexample may differ from HEAD only in write-scope src; it differs in "
                   + (", ".join(bad) or "nothing"), hint=["git diff --stat HEAD " + commit])
    return [evidence.text(ctx.root, ["rev-parse", c + "^{commit}"]) for c in against]


def run(ctx, phase, against=(), unproven=()):
    """``run red|green|refactor`` on the task in progress (S1 columns 2-4)."""
    hists = all_histories(ctx)
    task = active(ctx, hists)
    hist = hists[task["id"]]
    if hist.state not in ALLOWED[phase]:
        first = "red" if phase in ("green", "refactor") and hist.state == "ACTIVE" else "green"
        refuse("S01", task["id"], "{} is {}; run {} is not possible yet (run {} first)".format(
            task["id"], hist.state, phase, first), hint=["ordexa run " + first])
    if (against or unproven) and phase != "red":
        refuse("I03", "--against/--unproven", "only run red takes --against or --unproven",
               hint=["ordexa run " + phase])
    overlays(ctx, task)
    classifier = hist.classifier()
    clean(ctx, classifier, False, "ordexa run " + phase)
    head = evidence.head(ctx.root)
    interval_rules(ctx, task, hist, classifier, phase, head)
    against = _validate_against(ctx, task, classifier, against, head)
    tokens = expected(ctx, task)
    prior = (hist.last("red", ok=True) or {}).get("identities") or {}
    for token in unproven:
        if token not in prior:
            refuse("I02", token, "--unproven is only for changed accepted tests; {} is not one".format(token),
                   hint=["ordexa run red"])
    run_ = runner.Runner(ctx.root, ctx.config)
    ensure_canary(ctx, run_)
    scopes = [p for t in ctx.ledger.of("task") for p in t.get("write_scope", [])]
    frames = runner.project_frames(ctx.root, classifier)
    by_token, results, argvs, found, unknown, meta = run_tests(
        ctx, run_, ctx.root, tokens, task["write_scope"], frames, {} if phase == "red" else tokens)
    record = {"phase": phase, "commit": head, "tree": evidence.tree_of(ctx.root, head), "argv": argvs,
              "level": "L0", "results": results, "inventory": {t: i["nodeid"] for t, i in by_token.items()},
              "unknown_tokens": unknown, "failure_class": {t: r["class"] for t, r in results.items() if r["class"]},
              "dropped_env": run_.dropped, "env": run_.fingerprint(),
              "plugins": (meta.get("env") or {}).get("plugins")}
    if phase == "red":
        more, extra = _red_judgement(ctx, run_, task, hist, classifier, by_token, results, against,
                                     set(unproven), scopes)
        found += more
        record.update(extra)
        for commit in against:
            evidence.pin(ctx.root, task["id"], commit)
    else:
        base = hist.last("red", ok=True)["commit"]
        record["src_changed"] = any(classifier.of(p) == "src" for p in classifier.counted(
            evidence.changed_files(ctx.root, base, head)))
        for token, result in sorted(results.items()):
            if result["outcome"] != "passed":
                found.append(Finding("S03", by_token[token]["nodeid"], "{}/{} runs passed: {}".format(
                    result["passed"], result["runs"], result["message"])))
    record.update({"ok": not found, "findings": sorted({f.code for f in found})})
    evidence.write_run(ctx.root, task["id"], record)
    if found:
        _fail(found, hint=["ordexa next"])
    return task, record


def _unrun(ctx, classifier, base, head):
    """Counted files that differ between base and HEAD, and the hint for them."""
    files = classifier.counted(evidence.changed_files(ctx.root, base, head))
    tests = [p for p in files if classifier.of(p) in TEST_SIDE]
    return files, (["ordexa run red"] if tests else ["ordexa run green"])


def submit(ctx, ident):
    """``submit <T>``: L1 on a clean checkout of HEAD (§5.5.3 submit, S1 column 5)."""
    task = ctx.ledger.get("task", ident)
    hists = all_histories(ctx)
    hist = hists.get(ident)
    if task is None or hist is None:
        refuse("E01", ident, "no task " + ident, hint=["ordexa add --list task"])
    head = evidence.head(ctx.root) if evidence.is_repo(ctx.root) else None
    classifier = hist.classifier()
    if hist.state == "L1_OK":
        files, hint = _unrun(ctx, classifier, hist.last("l1", ok=True)["commit"], head)
        if not files:
            return {"already": True, "commit": hist.last("l1", ok=True)["commit"]}
        refuse("S01", files[0], "HEAD has changes not run since L1: " + ", ".join(files), hint=hint)
    if hist.state not in ("GREEN_OK", "REFACTOR_OK"):
        refuse("S01", ident, "{} is {}; submit needs GREEN_OK or REFACTOR_OK".format(ident, hist.state),
               hint=["ordexa next"])
    overlays(ctx, task)
    clean(ctx, classifier, True, "ordexa submit " + ident)
    final = hist.last("green", "refactor", ok=True)
    files, hint = _unrun(ctx, classifier, final["commit"], head)
    if files:
        refuse("S01", files[0], "HEAD has changes not run since {}: {}".format(final["phase"], ", ".join(files)),
               hint=hint)
    run_ = runner.Runner(ctx.root, ctx.config)
    if run_.fingerprint() != final.get("env"):
        refuse("S01", run_.python, "the environment changed since {} ({} vs {}); run green in the new "
               "environment first".format(final["phase"], run_.fingerprint(), final.get("env")),
               hint=["ordexa run green"])
    scopes = list(task["write_scope"])
    tokens = expected(ctx, task)
    with Checkout(ctx, run_, head) as checkout:
        found = [Finding("E11", path, "checkout differs from the commit's tree") for path in checkout.mismatches]
        results = {}
        if not found:
            frames = runner.project_frames(checkout.folder, classifier)
            _by, results, _a, more, _u, meta = run_tests(ctx, run_, checkout.folder, tokens, scopes, frames, tokens)
            found += [Finding("E11", f.location, "L1 rerun: " + f.message) for f in more]
            found += [Finding("E11", p, "imported from the working tree, not the checkout")
                      for p in foreign_imports(ctx, meta, checkout.folder, scopes)]
            for token, result in sorted(final["results"].items()):
                again = results.get(token, {})
                if (again.get("outcome"), again.get("passed")) != (result["outcome"], result["passed"]):
                    found.append(Finding("E11", token, "L1 rerun gave {} ({}/{} passed), {} gave {}".format(
                        again.get("outcome"), again.get("passed"), again.get("runs"), final["phase"],
                        result["outcome"])))
    record = {"phase": "l1", "ok": not found, "commit": head, "tree": evidence.tree_of(ctx.root, head),
              "level": "L1", "results": results, "compared": final["seq"], "env": run_.fingerprint(),
              "counted_tree": evidence.counted_tree(ctx.root, head, classifier.counts),
              "dropped_env": run_.dropped, "findings": sorted({f.code for f in found})}
    evidence.write_run(ctx.root, ident, record)
    if found:
        _fail(found, hint=["ordexa next"])
    return record


def static_inventory(ctx, folder, classifier):
    """token -> {nodeid, ast} read statically from the test files of a folder (the close baseline)."""
    found = {}
    for path in evidence.text(ctx.root, ["ls-files"]).splitlines():
        if classifier.of(path) != "test" or not path.endswith(".py"):
            continue
        for qual, _m, scs, ident, _c in statics.static_tests(folder, path):
            for token in runner.tokens_of(qual.split("::")[-1], scs):
                found[token] = {"nodeid": "{}::{}".format(path, qual), "ast": ident}
    return found


def baseline_changes(ctx, hists, classifier):
    """Tests of DONE tasks whose identity differs from the last passing close's baseline (a test change)."""
    closes = [r for h in hists.values() for r in h.on if r["phase"] == "close" and r.get("ok")]
    if not closes:
        return []
    baseline = max(closes, key=lambda r: r.get("time", 0)).get("baseline") or {}
    now = static_inventory(ctx, ctx.root, classifier)
    return ["DONE test {} changed since the last close".format(t) for t, v in sorted(baseline.items())
            if now.get(t, {}).get("ast") != v.get("ast")]


def close(ctx, ident):
    """``close <T>``: S1 column 8 (§5.5.3 close)."""
    task = ctx.ledger.get("task", ident)
    if task is None:
        refuse("E01", ident, "no task " + ident, hint=["ordexa add --list task"])
    hists = all_histories(ctx)
    hist = hists[ident]
    if hist.state == "DONE":
        refuse("S01", ident, "{} is already DONE@L1".format(ident), hint=["ordexa next"])
    if hist.state == "TODO":
        refuse("S01", ident, "{} has not begun".format(ident), hint=["ordexa begin " + ident])
    if hist.state != "L1_OK":
        refuse("E16", ident, "{} is {}; DELIVERY needs L1 before close".format(ident, hist.state),
               hint=["ordexa next"])
    overlays(ctx, task)
    classifier = hist.classifier()
    clean(ctx, classifier, True, "ordexa close " + ident)
    head = evidence.head(ctx.root)
    files, hint = _unrun(ctx, classifier, hist.last("l1", ok=True)["commit"], head)
    if files:
        refuse("S01", files[0], "HEAD has changes not run since L1: " + ", ".join(files), hint=hint)
    changes = baseline_changes(ctx, hists, classifier)
    found_triggers = triggers(ctx, task, hist, [("test change", c) for c in changes])
    approved, missing = approval(ctx, task, hist, found_triggers)
    if not approved:
        refuse("E16", ident, "review needed: " + "; ".join("{}: {}".format(k, d) for k, d in found_triggers),
               hint=["ordexa next"], findings=[Finding("E16", ident, "review trigger: {}: {}".format(k, d))
                                               for k, d in found_triggers] + [Finding("E16", ident, "missing: " + m)
                                                                               for m in missing])
    done = [t for t in ctx.ledger.of("task") if hists[t["id"]].state == "DONE"] + [task]
    tokens, owners = {}, {}
    for item in done:
        for token, repeat in expected(ctx, item).items():
            tokens[token], owners[token] = repeat, item["id"]
    scopes = [p for item in done for p in item["write_scope"]]
    run_ = runner.Runner(ctx.root, ctx.config)
    with Checkout(ctx, run_, head) as checkout:
        frames = runner.project_frames(checkout.folder, classifier)
        by_token, results, argvs, found, _u, meta = run_tests(ctx, run_, checkout.folder, tokens, scopes, frames,
                                                               tokens)
        bad = foreign_imports(ctx, meta, checkout.folder, scopes)
    found = [Finding("E23", f.location, f.message) for f in found]
    found += [Finding("E11", p, "imported from the working tree, not the checkout") for p in bad]
    failing = {}
    for token, result in sorted(results.items()):
        if result["outcome"] != "passed":
            failing[token] = owners[token]
            message = "regression in {} ({}): {}/{} runs passed: {}".format(
                owners[token], token, result["passed"], result["runs"], result["message"])
            found.append(Finding("E23", by_token[token]["nodeid"], message))
    record = {"phase": "close", "ok": not found, "commit": head, "tree": evidence.tree_of(ctx.root, head),
              "level": "L1", "argv": argvs, "results": results, "env": run_.fingerprint(),
              "counted_tree": evidence.counted_tree(ctx.root, head, classifier.counts), "dropped_env": run_.dropped,
              "failing": failing, "foreign": sorted(t for t, o in failing.items() if o != ident),
              "test_change": changes, "findings": sorted({f.code for f in found})}
    if not found:
        record["baseline"] = {t: v for t, v in static_inventory(ctx, ctx.root, classifier).items() if t in tokens}
    evidence.write_run(ctx.root, ident, record)
    if found:
        _fail(found, hint=["ordexa next"])
    return record
