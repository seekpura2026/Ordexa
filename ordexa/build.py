"""The construction loop (D-05, §5.5.2, §5.5.3): begin, run red|green|refactor, submit, close.

Task progress is derived from the run records on HEAD's history (``history.py``); nothing hand-editable changes
it. Refusals (state, overlays, E12, E08, E10, I02) write no Run and name a path that works now; results that do
not meet the bar (failed tests, E07, E09, E11, E23) are written as failed Runs.
TODO -> ACTIVE -> RED_OK -> GREEN_OK -> [REFACTOR_OK] -> L1_OK -> DONE (DONE@L1, self-verified); after the first
GREEN attempt a task can run red or green again at any time (rework, §5.5.2).
"""
import os
import shlex
import shutil
import tempfile

from ordexa import coord, evidence, plan, runner, statics, verify
from ordexa.classes import DEFAULT_CLASSES, TEST_SIDE, in_scope
from ordexa.errors import Finding, OrdexaError
from ordexa.history import IN_PROGRESS, all_histories, approval, last_close, triggers

RECORD_ONLY = ("pytest_addoption", "pytest_configure", "pytest_report_header", "pytest_terminal_summary",
               "pytest_unconfigure")

LEVEL = {"L0": "L0（自验证）", "L1": "L1（自验证）"}
ALLOWED = {"red": IN_PROGRESS, "green": ("RED_OK", "GREEN_OK", "REFACTOR_OK", "L1_OK"),
           "refactor": ("GREEN_OK", "REFACTOR_OK", "L1_OK")}
ACCEPTED = {"new": ("ASSERTION", "NOT_IMPLEMENTED"), "changed": ("ASSERTION",)}


def refuse(code, location, message, hint=None, findings=None):
    raise OrdexaError(code, location, message, findings=findings, hint=hint)


def _fail(findings, hint=None):
    raise OrdexaError(findings[0].code, findings[0].location, findings[0].message, findings=findings, hint=hint)


def expected(ctx, task, hist=None):
    """Scenario token -> effective repeat: max(given, 3 for a high-risk requirement else 1); a token that failed in
    an L1 or close run of the task runs 3x that, at least 3 (D-05, T51)."""
    found, failed = {}, hist.failed_tokens() if hist else set()
    for sid in task.get("scenarios", []):
        scenario = ctx.ledger.get("scenario", sid)
        if scenario:
            requirement = ctx.ledger.get("requirement", scenario.get("requirement")) or {}
            repeat = max(scenario.get("repeat") or 1, 3 if requirement.get("risk") == "high" else 1)
            found[scenario["token"]] = max(3, 3 * repeat) if scenario["token"] in failed else repeat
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
    return "git restore --source={} --staged --worktree -- {}".format(base, " ".join(shlex.quote(f) for f in files))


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


def _inside(path, folder):
    """True when ``path`` lies in ``folder``, compared with samefile on its ancestors (no string prefixes)."""
    current = os.path.dirname(os.path.abspath(path))
    while True:
        try:
            if os.path.samefile(current, folder):
                return True
        except OSError:
            pass
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def hook_entries(classifier, entries):
    """The plugin's findings that matter: hooks, conftest autouse fixtures, patched pytest functions, and
    write-scope functions replaced from the test side. Returns (kept, flagged)."""
    kept, flagged = [], []
    for entry in sorted(entries):
        kind, _sep, rest = entry.partition(":")
        name, _at, rel = rest.rpartition("@")
        if kind == "autouse" and not rel.endswith("conftest.py"):
            continue
        if kind == "replaced" and not (runner.module_in_scope(name.split(":")[0], classifier.scopes)
                                       and classifier.of(rel) in TEST_SIDE):
            continue
        kept.append(entry)
        if not (kind == "hook" and name in RECORD_ONLY):
            flagged.append(entry)
    return kept, flagged


def exercise(ctx, run, commit, tokens, scopes, classifier, repeats, test_side_from=None):
    """Run tests on a clean checkout of ``commit`` (D-05: the working tree is never evidence).

    Returns a dict: by_token, results, argvs, findings (inventory, execution, tree, import origin), unknown,
    env, collected identities of every scenario token, file digests, result-changing code (kept, flagged) and
    the own-assert check of each selected test.
    """
    with Checkout(ctx, run, commit, test_side_from, classifier) as checkout:
        frames = runner.project_frames(checkout.folder, classifier)
        items, report = runner.collect(run, checkout.folder, scopes, frames)
        known = {sc["token"] for sc in ctx.ledger.of("scenario")}
        by_token, found, unknown = runner.inventory(items, tokens, known)
        rounds, argvs, meta = runner.execute(run, checkout.folder, by_token, repeats)
        found += runner.outcome_findings(by_token, rounds)
        found += [Finding("E11", p, "checkout differs from the commit's tree") for p in checkout.mismatches]
        modules = dict(report.get("modules") or {}, **meta["modules"])
        foreign = sorted({name for name, path in modules.items() if path and runner.module_in_scope(
            name, scopes) and not _inside(path, checkout.folder)})
        found += [Finding("E11", name, "write-scope module {} was loaded from outside the checkout".format(name))
                  for name in foreign]
        own = {t: statics.find(checkout.folder, item["nodeid"]) for t, item in by_token.items()}
        kept, flagged = hook_entries(classifier, set(report.get("hooks") or []) | meta["hooks"])
        collected = {t: {"nodeid": item["nodeid"], "identity": item["identity"]}
                     for item in items for t in item["tokens"]}
    return {"by_token": by_token, "results": runner.summarize(by_token, rounds, scopes, frames), "argvs": argvs,
            "findings": found, "unknown": unknown, "env": meta.get("env") or report.get("env"), "own": own,
            "collected": collected, "files": report.get("files") or {}, "hooks": kept, "flagged": flagged,
            "foreign": foreign, "mismatched": list(checkout.mismatches)}


def new_hooks(hists, flagged):
    """Flagged hooks that the last passing close did not record: mandatory observations (D-05, T47)."""
    base = set((last_close(hists) or {}).get("hooks") or [])
    return {entry: "result-changing code from a project file" for entry in flagged if entry not in base}


def _beats(ctx, run, task, hist, classifier, against, required, prior, scopes):
    """token -> counterexamples that beat it: the new test fails with ASSERTION on the counterexample's src, and the
    old version (test side of the last ok RED) passes there. A counterexample whose write-scope modules load
    from outside its checkout beats nothing."""
    beaten, notes = {t: [] for t in required}, []
    last_red = hist.last("red", ok=True)
    for commit in against:
        new = exercise(ctx, run, commit, {t: 1 for t in required}, scopes, classifier, {})
        if new["foreign"]:
            notes.append("counterexample {} invalid: {} loaded from outside its checkout".format(
                commit[:12], ", ".join(new["foreign"])))
            continue
        winners = [t for t in required if new["results"].get(t, {}).get("outcome") == "failed"
                   and new["results"][t].get("class") == "ASSERTION"]
        olds = [t for t in winners if t in prior and last_red]
        passed_old = set()
        if olds:
            old = exercise(ctx, run, commit, {t: 1 for t in olds}, scopes, classifier, {}, last_red["commit"])
            if not old["foreign"]:
                passed_old = {t for t in olds if old["results"].get(t, {}).get("outcome") == "passed"}
        for token in winners:
            if token not in prior or token in passed_old:
                beaten[token].append(commit)
    return beaten, notes


def prior_identities(hist):
    """Identities at the last ok RED; tokens it could not collect (import errors) take the identity of the first
    ok GREEN/REFACTOR after it, which cannot have changed the tests (E10)."""
    last_red = hist.last("red", ok=True)
    if not last_red:
        return {}
    prior = {t: v.get("identity") for t, v in (last_red.get("collected") or {}).items()}
    prior.update({t: None for t in last_red.get("inventory") or {} if t not in prior})
    later = [r for r in hist.on if r["phase"] in ("green", "refactor") and r.get("ok") and r["seq"] > last_red["seq"]]
    for token in [t for t, v in prior.items() if v is None]:
        prior[token] = next(((r.get("collected") or {}).get(token, {}).get("identity") for r in later), None)
    return prior


def prior_files(hist):
    """Test-file digests at the last ok RED, filled in from the first ok GREEN/REFACTOR after it (as above)."""
    last_red = hist.last("red", ok=True)
    files = {}
    for record in [r for r in hist.on if r["phase"] in ("green", "refactor") and r.get("ok")
                   and last_red and r["seq"] > last_red["seq"]][:1] + ([last_red] if last_red else []):
        files.update(record.get("files") or {})
    return files


def _red_judgement(ctx, run, task, hist, classifier, result, against, unproven, scopes):
    """§5.5.3 RED rules 4-6: the required set, counterexamples, --unproven, test changes, static checks."""
    tokens = expected(ctx, task)
    by_token, results = result["by_token"], result["results"]
    found, observations = [], {}
    for token, item in sorted(by_token.items()):
        if result["own"].get(token) is None:
            observations["missing-test-function:" + token] = item["nodeid"]
        elif not result["own"][token]:
            found.append(Finding("E09", item["nodeid"], "test body has no assertion (assert, pytest.raises/warns, "
                                                       "self.assert*, an assertion helper or chain)"))
        if len(item["tokens"] & set(tokens)) > 1:
            observations["two-tokens:" + item["nodeid"]] = ", ".join(sorted(item["tokens"]))
    current = {t: (result["collected"].get(t) or {}).get("identity") for t in by_token}
    prior = prior_identities(hist)
    attempted = hist.green_attempted()
    changed = sorted(t for t in current if t in prior and (current[t] is None or current[t] != prior[t]))
    required = sorted(t for t in current if t not in prior) + changed
    kind = {t: "changed" if t in prior and attempted else "new" for t in required}
    pending = [t for t in required if t not in unproven and not (
        results.get(t, {}).get("outcome") in ("failed", "error") and results[t].get("class") in ACCEPTED[kind[t]])]
    beaten, notes = _beats(ctx, run, task, hist, classifier, against, pending, prior, scopes) if against and \
        pending else ({}, [])
    for token in [t for t in pending if not beaten.get(t) and t in by_token]:
        outcome = results.get(token, {})
        why = "passed on HEAD and no counterexample beat it (give one: run red --against <commit>)" \
            if outcome.get("outcome") == "passed" else "failed with {} ({} accepted for a {} test)".format(
                outcome.get("class"), " or ".join(ACCEPTED[kind[token]]), kind[token])
        if kind[token] == "changed":
            why += "; if the change cannot be proven stronger: run red --unproven " + token
        found.append(Finding("E09", by_token[token]["nodeid"], why))
    test_change, last_red = [], hist.last("red", ok=True)
    if attempted and last_red:
        test_change += ["accepted test {} changed".format(t) for t in changed]
        test_change += ["accepted test {} removed".format(t) for t in prior if t not in current]
        before = prior_files(hist)
        for rel, digest in result["files"].items():
            if before.get(rel, digest) != digest:
                test_change.append("code outside the tests changed in " + rel)
        for path in classifier.counted(evidence.changed_files(ctx.root, last_red["commit"], evidence.head(ctx.root))):
            if classifier.of(path) in ("test-support", "config"):
                test_change.append("{} changed: {}".format(classifier.of(path), path))
    return found, {"required": required, "changed": changed, "against": list(against),
                   "beaten": {t: c for t, c in beaten.items() if c}, "unproven": sorted(unproven),
                   "test_change": test_change, "observations": observations, "notes": notes}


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


def _record(ctx, phase, head, run, result, hists, classifier):
    """The fields every run record carries."""
    return {"phase": phase, "commit": head, "tree": evidence.tree_of(ctx.root, head), "argv": result["argvs"],
            "results": result["results"], "inventory": {t: i["nodeid"] for t, i in result["by_token"].items()},
            "unknown_tokens": result["unknown"], "collected": result["collected"], "files": result["files"],
            "hooks": result["hooks"], "observations": new_hooks(hists, result["flagged"]),
            "failure_class": {t: r["class"] for t, r in result["results"].items() if r["class"]},
            "dropped_env": run.dropped, "env": run.fingerprint(), "foreign_modules": result["foreign"],
            "mismatched": result["mismatched"],
            "plugins": (result["env"] or {}).get("plugins"),
            "counted_tree": evidence.counted_tree(ctx.root, head, classifier.counts)}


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
    prior = prior_identities(hist)
    for token in unproven:
        if token not in prior or not hist.green_attempted():
            refuse("I02", token, "--unproven is only for an accepted test changed after the first GREEN attempt; "
                   "before that a changed test counts as new", hint=["ordexa run red"])
    hist.remember_off()
    run_ = runner.Runner(ctx.root, ctx.config)
    ensure_canary(ctx, run_)
    scopes = [p for t in ctx.ledger.of("task") for p in t.get("write_scope", [])]
    tokens = expected(ctx, task, hist)
    result = exercise(ctx, run_, head, tokens, scopes, classifier, {} if phase == "red" else tokens)
    found = result["findings"]
    record = dict(_record(ctx, phase, head, run_, result, hists, classifier), level="L0")
    if phase == "red":
        more, extra = _red_judgement(ctx, run_, task, hist, classifier, result, against, set(unproven), scopes)
        found += more
        record["observations"].update(extra.pop("observations"))
        record.update(extra)
        for commit in against:
            evidence.pin(ctx.root, task["id"], commit)
    else:
        base = hist.last("red", ok=True)["commit"]
        record["src_changed"] = any(classifier.of(p) == "src" for p in classifier.counted(
            evidence.changed_files(ctx.root, base, head)))
        for token, outcome in sorted(result["results"].items()):
            if outcome["outcome"] != "passed":
                extra = "; it needs a module outside the write scope: widen the write scope (add, then plan)" \
                    if outcome["class"] == "MISSING_DEPENDENCY" else ""
                found.append(Finding("S03", result["by_token"][token]["nodeid"], "{}/{} runs passed: {}{}".format(
                    outcome["passed"], outcome["runs"], outcome["message"], extra)))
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
    hist.remember_off()
    tokens = expected(ctx, task, hist)
    result = exercise(ctx, run_, head, tokens, list(task["write_scope"]), classifier, tokens)
    found = [Finding("E11", f.location, "L1 rerun: " + f.message) if f.code != "E11" else f
             for f in result["findings"]]
    for token, outcome in sorted(final["results"].items()):
        again = result["results"].get(token, {})
        if (again.get("outcome"), again.get("passed") == again.get("runs")) != (outcome["outcome"], True):
            found.append(Finding("E11", token, "L1 rerun gave {} ({}/{} passed), {} gave {}".format(
                again.get("outcome"), again.get("passed"), again.get("runs"), final["phase"], outcome["outcome"])))
    record = dict(_record(ctx, "l1", head, run_, result, hists, classifier), level="L1", compared=final["seq"])
    record.update({"ok": not found, "findings": sorted({f.code for f in found})})
    evidence.write_run(ctx.root, ident, record)
    if found:
        _fail(found, hint=["ordexa next"])
    return record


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
    hist.remember_off()
    found_triggers = triggers(ctx, task, hist, hists)
    approved, missing = approval(ctx, task, hist, found_triggers)
    if not approved:
        refuse("E16", ident, "review needed", hint=["ordexa next"],
               findings=[Finding("E16", ident, "review trigger: " + t) for t in found_triggers]
               + [Finding("E16", ident, "missing: " + m) for m in missing])
    done = [t for t in ctx.ledger.of("task") if hists[t["id"]].state == "DONE"] + [task]
    tokens, owners = {}, {}
    for item in done:
        for token, repeat in expected(ctx, item, hists[item["id"]]).items():
            tokens[token], owners[token] = repeat, item["id"]
    scopes = [p for item in done for p in item["write_scope"]]
    run_ = runner.Runner(ctx.root, ctx.config)
    result = exercise(ctx, run_, head, tokens, scopes, classifier, tokens)
    found = [f if f.code == "E11" else Finding("E23", f.location, f.message) for f in result["findings"]]
    missing_tokens = sorted(t for t in tokens if t not in result["by_token"])
    failing = {}
    for token, outcome in sorted(result["results"].items()):
        if outcome["outcome"] != "passed":
            failing[token] = owners[token]
            found.append(Finding("E23", result["by_token"][token]["nodeid"], "regression in {} ({}): {}/{} runs "
                                 "passed: {}".format(owners[token], token, outcome["passed"], outcome["runs"],
                                                     outcome["message"])))
    record = dict(_record(ctx, "close", head, run_, result, hists, classifier), level="L1",
                  failing=failing, missing={t: owners[t] for t in missing_tokens},
                  foreign=sorted(t for t, o in failing.items() if o != ident))
    if not found:
        record["baseline"] = {t: v for t, v in result["collected"].items() if t in tokens}
    record.update({"ok": not found, "findings": sorted({f.code for f in found})})
    evidence.write_run(ctx.root, ident, record)
    if found:
        _fail(found, hint=["ordexa next"])
    return record
