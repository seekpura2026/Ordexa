"""The construction loop (D-05, §5.5.2, §5.5.3): begin, run red|green|refactor, submit, close.

Task progress is derived from the run records on HEAD's history (``history.py``); nothing hand-editable changes
it. Refusals (state, overlays, E12, E08, E10, I02) write no Run and name a path that works now; results that do
not meet the bar (failed tests, E07, E09, E11, E23) are written as failed Runs.
TODO -> ACTIVE -> RED_OK -> GREEN_OK -> [REFACTOR_OK] -> L1_OK -> DONE (DONE@L1, self-verified); after the first
GREEN attempt a task can run red or green again at any time (rework, §5.5.2).
"""
import json
import os
import re
import shlex
import shutil
import tempfile

from ordexa import coord, evidence, history, plan, runner, statics, verify
from ordexa.classes import DEFAULT_CLASSES, TEST_SIDE, in_scope
from ordexa.errors import Finding, OrdexaError
from ordexa.ledger import ALL, as_list, holds, one_line, scenario_runs
from ordexa.history import IN_PROGRESS, all_histories, approval, last_close, lost, observations, triggers

looks_like_test = runner.looks_like_test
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
    """Scenario token -> runs per stage: 1 for an env=live scenario (P3-live v1: never repeated or amplified,
    even after a failure); otherwise max(given, 3 for a high-risk requirement else 1), tripled (at least 3)
    after a token that failed in an L1 or close run of the task (D-05, T51)."""
    found, failed = {}, hist.failed_tokens() if hist else set()
    for sid in task.get("scenarios", []):
        scenario = ctx.ledger.get("scenario", sid)
        if scenario:
            requirement = ctx.ledger.get("requirement", scenario.get("requirement")) or {}
            found[scenario["token"]] = scenario_runs(scenario, requirement, scenario["token"] in failed)
    return found


def done_tasks(ctx):
    """IDs of the DONE tasks, from the run records (empty without a repository)."""
    return {t for t, h in all_histories(ctx).items() if h.state == "DONE"} if evidence.is_repo(ctx.root) else set()


def begun_risks(ctx):
    """Task ID -> its derived risk at begin, the floor of its risk, withdrawn tasks too (D-11 trigger 1 v4.6)."""
    return {t: next((r.get("risk") for r in rs if r["phase"] == "begin"), None) for t, rs in evidence.read_runs(
        ctx.root).items()} if evidence.is_repo(ctx.root) else {}


def obligations(ctx):
    """Task ID -> its open obligation: a non-self rejection no counting approval answers, or a recorded test change
    or --unproven no counting approval covers (D-11 v4.7, W06)."""
    found = {}
    for ident, hist in (all_histories(ctx) if evidence.is_repo(ctx.root) else {}).items():
        rejection, reviews = history.open_rejection(ctx, ident), history.task_reviews(ctx, ident)
        changes = [c for r in hist.on if r["phase"] == "red" and r.get("ok") for c in (r.get("test_change") or []) + (
            r.get("unproven") or [])]
        if rejection or changes and not any(r.get("verdict") == "approve" and r.get("by") in history.COUNTING
                                            for r in reviews):
            found[ident] = "rejection " + rejection["id"] if rejection else "test change ({})".format(changes[0])
    return found


def withdraw_line(ctx, task):
    """The batch line that withdraws a task with no live scenario; the reason comes from the decision on the
    requirement that retired its scenarios, else a placeholder (JSON-escaped)."""
    reqs = {(ctx.ledger.get("scenario", s, withdrawn=True) or {}).get("requirement") for s in task.get("scenarios", [])}
    why = next((d["text"] for d in reversed(ctx.ledger.of("decision")) if reqs & set(as_list(d.get("on")))),
               "<reason>")
    return json.dumps({"id": task["id"], "withdrawn": True, "withdrawn_reason": why}, ensure_ascii=False,
                      separators=(",", ":"))


def missing_details(ctx, task):
    """Scenario IDs of the task that lack given/when/then."""
    return [sid for sid in task.get("scenarios", []) if ctx.ledger.get("scenario", sid) and not all(
        ctx.ledger.get("scenario", sid).get(k) for k in ("given", "when", "then"))]  # retired ones never (P2a-1b)


def profile_drift(ctx):
    """E21 (P2b-1 §3.9): the profile in config differs from the newest amendment that set one (else DELIVERY)."""
    want = next((a["profile"] for a in reversed(ctx.ledger.of("amendment")) if a.get("profile")), "DELIVERY")
    return None if ctx.config.get("profile") == want else Finding("E21", ".ordexa/config.json", "the profile is {} "
                                                                  "but the amendments set {}: {}".format(
        ctx.config.get("profile"), want, amend_line({"profile": want})))


def _same_verifier(expected, actual):
    """Compare config verifier values; an amendment that names only the key keeps the local dir."""
    if expected is None:
        return actual is None
    if not isinstance(expected, dict) or not isinstance(actual, dict):
        return False
    if expected.get("key") != actual.get("key"):
        return False
    return expected.get("dir") == actual.get("dir") if "dir" in expected else True


def verifier_expected(ctx):
    """(expected config verifier, where it comes from) for E21: newest amendment that set it, else the config as
    first added in git history; in a shallow or grafted repository only an amendment can set it."""
    for amendment in reversed(ctx.ledger.of("amendment")):
        if "verifier" in amendment:
            return amendment.get("verifier"), "amendment {}".format(amendment.get("id"))
    if not evidence.is_repo(ctx.root):
        return ctx.config.get("verifier"), "the config"
    shallow = evidence.text(ctx.root, ["rev-parse", "--is-shallow-repository"]) == "true"
    if shallow or evidence.grafted(ctx.root):
        return None, "a shallow or grafted repository (an amendment is required)"
    log = evidence.text(ctx.root, ["log", "--first-parent", "--diff-filter=A", "--format=%H", "--",
                                   ".ordexa/config.json"]) or ""
    commits = [c for c in log.split() if c]
    if not commits:
        return ctx.config.get("verifier"), "the config"
    base = commits[-1]
    raw = evidence.text(ctx.root, ["show", "{}:.ordexa/config.json".format(base)])
    try:
        config = json.loads(raw or "{}")
    except ValueError:
        config = {}
    return (config.get("verifier") if isinstance(config, dict) else None), "the config first added in " + base[:12]


def verifier_drift(ctx):
    """E21: config verifier differs from the newest amendment that set it (or the initial config value)."""
    actual = ctx.config.get("verifier")
    expected, source = verifier_expected(ctx)
    if _same_verifier(expected, actual):
        return None
    shown_actual = json.dumps(actual, ensure_ascii=False, separators=(",", ":"))
    shown_expected = json.dumps(expected, ensure_ascii=False, separators=(",", ":"))
    return Finding("E21", ".ordexa/config.json", "the verifier in config is {} but {} sets {}: {}".format(
        shown_actual, source, shown_expected, amend_line({"verifier": expected})))


def config_drift(ctx):
    """E21 findings for the profile and the verifier in config."""
    found = [profile_drift(ctx), verifier_drift(ctx)]
    return [f for f in found if f]


def amend_line(extra=None):
    """The one amendment step a refusal prints (P2b-1 §5)."""
    return "ordexa.batch.jsonl with only {}, then ordexa amend propose --from ordexa.batch.jsonl and ordexa amend " \
           "apply".format(json.dumps(dict({"kind": "amendment", "reason": "<why>"}, **(extra or {})),
                                     ensure_ascii=False, separators=(",", ":")))


def drifted(ctx, hists):
    """E19(a): DONE tasks whose basis changed outside an amendment, {T: keys as messages name them} (P2b-1 §5.3,
    P2b-2 §3.5)."""
    return {t["id"]: ctx.ledger.named(t, ctx.ledger.drift(t)) for t in ctx.ledger.of("task") if hists[
        t["id"]].state == "DONE" and ctx.ledger.drift(t)}


def overlays(ctx, task, phase="run"):
    """Repository, ledger integrity, BLOCKED/WAITING (WAITING only at begin, P2b-1 §2.4), E21, ledger rules and
    views (checked before the tree)."""
    if not evidence.is_repo(ctx.root):
        refuse("S01", str(ctx.root), "building needs a git repository with at least one commit",
               hint=["git init", "git add -A", "git commit -m project"])
    ctx.ledger.done = done = done_tasks(ctx)
    broken = verify.run(ctx.ledger, ctx.sources, verify.INTEGRITY)
    if broken:
        _fail(broken)
    held = holds(ctx.ledger)
    hold = held.get(ALL) or held.get(task["id"])
    if hold:
        refuse("S01", hold["id"], "{} is on HOLD by the owner's decision {}: “{}”; add, plan and review still work"
               .format("the project" if ALL in held else task["id"], hold["id"], one_line(hold["quote"])),
               hint=["ordexa next"])
    status, reason = history.statuses(ctx, all_histories(ctx))[task["id"]]
    if status == "BLOCKED" or status == "WAITING" and phase == "begin":
        refuse("S01", task["id"], "{} is {}: {} ({} tasks cannot {})".format(
            task["id"], status, reason, status.lower(), "begin, run, submit or close" if status == "BLOCKED" else
            "begin"), hint=["ordexa next"])
    if profile_drift(ctx) or verifier_drift(ctx):
        _fail(config_drift(ctx), hint=["ordexa next"])
    found = verify.run(ctx.ledger, ctx.sources, verify.gating(ctx.config, ("E04", "E05", "E06"))) + plan.check(ctx)
    if found:
        _fail(found, hint=["ordexa next"])
    if not expected(ctx, task):
        refuse("S01", task["id"], "{} has no live scenario (all retired): withdraw it with this batch line: {}".format(
            task["id"], withdraw_line(ctx, task)), hint=["ordexa add --from " + coord.BATCH])
    if coord.state(ctx) != "PLANNED":
        refuse("S01", plan.SCOPE, "the project is not PLANNED (scope or plan changed); building waits",
               hint=["ordexa next"])


def red_owed(hist):
    """After a re-entry: no real ok RED since, or changed scenarios no RED has proven (P2b-1 §3.6)."""
    return bool(hist.reentry() and (not hist.reds_since_reentry() or hist.pending()))


def reentry_guard(hist, ident, what):
    """S01 for submit and close while a RED is owed after re-entry (P2b-1 §5.6)."""
    if red_owed(hist):
        refuse("S01", ident, "{} came back: {} needs a RED since it did (it passes when no test changed since its "
               "last close){}".format(ident, what, "".join("; {} changed since then ({}): its test must fail on HEAD "
                                                           "or be declared".format(s, ", ".join(f))
                                                           for s, f in hist.pending().items())),
               hint=["ordexa run red"])


def accepted_tests(ctx, hists):
    """{test file: [DONE tasks]}: the files of each DONE task's own scenario tests at its newest passing close."""
    out = {}
    for task in [t for t in ctx.ledger.of("task") if hists.get(t["id"]) and hists[t["id"]].state == "DONE"]:
        own = {(ctx.ledger.get("scenario", s) or {}).get("token") for s in task.get("scenarios", [])}
        for token, node in ((hists[task["id"]].last("close", ok=True) or {}).get("inventory") or {}).items():
            if token in own:
                out.setdefault(node.partition("::")[0], []).append(task["id"])
    return out


def changed_accepted(ctx, hists):
    """{test file: [DONE tasks]} changed since the newest passing close while no task is in progress: the amendment
    reopening them comes before any other task begins (P2d-0 item 6)."""
    newest = history.last_close(hists)
    if not newest or any(h.state in IN_PROGRESS for h in hists.values()):
        return {}
    head = evidence.head(ctx.root)
    old, new = evidence.blobs(ctx.root, newest["commit"]), evidence.blobs(ctx.root, head)
    nodes = {}
    for task in [t for t in ctx.ledger.of("task") if hists.get(t["id"]) and hists[t["id"]].state == "DONE"]:
        own = {(ctx.ledger.get("scenario", s) or {}).get("token") for s in task.get("scenarios", [])}
        for token, node in ((hists[task["id"]].last("close", ok=True) or {}).get("inventory") or {}).items():
            if token in own:
                nodes.setdefault(node.partition("::")[0], []).append((task["id"], node))
    # what E17 counts (P2d-0b item 1): a DONE test's own definition edited, or the file lost or changed code;
    # additions (a new test, a comment, a constant) do not count
    return {p: sorted({t for t, _n in pairs}) for p, pairs in nodes.items() if old.get(p) != new.get(p) and (
        any(statics.edited(ctx.root, newest["commit"], n) for _t, n in pairs) or lost(ctx, newest["commit"], head, p))}


def reopen_line(tasks, reason):
    return json.dumps({"kind": "amendment", "reason": reason, "reopen": sorted(set(tasks))}, ensure_ascii=False,
                      separators=(",", ":"))


def e17_keys(ctx, task, hists):
    """E17 (P2b-1 §3.8): keys of accepted tests changed since the newest passing close that no amendment applied
    since then declares in ``tests``, as [(key, owners)]."""
    newest = history.last_close(hists) or {}
    declared = {k for a in ctx.ledger.of("amendment") if a["id"] not in newest.get("amendments", [])
                for k in a.get("tests", [])}
    return [(k, o) for k, o in history.baseline_changes(ctx, task, hists, keyed=True) if k not in declared]


def e17_finding(task, keys):
    return Finding("E17", task["id"], "accepted tests of other tasks changed without a test revision: {}; record it: "
                   "{}".format(", ".join("{} ({})".format(k, ", ".join(o)) if o else k for k, o in keys),
                               amend_line({"reason": "<why these accepted tests change>", "tests": [
                                   k for k, _o in keys]})))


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
        refuse("D01", run.label, "runner canary failed: {}".format(result["detail"]), hint=["ordexa doctor"])


def canary_ok(ctx, run=None):
    """True when a passing canary is recorded on this machine for the current environment fingerprint."""
    run = run or runner.create(ctx.root, ctx.config)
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
    from ordexa import deliver
    gap = deliver.relay_gap(ctx)
    if gap:  # never restart finished work in a relay without its runs (P2c-2b item 4, P2d-0 item 1)
        do, then, _details = deliver.fetch_step(ctx, gap)
        refuse("S01", ident, do, hint=then)
    task, hists, _hist = _task(ctx, ident)
    changed = changed_accepted(ctx, hists)
    if changed:  # never charged to the next task (P2d-0 item 6)
        path = sorted(changed)[0]
        line = reopen_line(changed[path], "accepted test {} changed outside an amendment".format(path))
        refuse("E17", path, "{}'s accepted test changed outside an amendment: the amendment reopening {} comes "
               "first".format(", ".join(changed[path]), ", ".join(changed[path])), hint=[
                   "printf '%s\\n' {} > {}".format(shlex.quote(line), coord.BATCH),
                   "ordexa amend propose --from " + coord.BATCH, "ordexa amend apply", "ordexa next"])
    busy = [t for t, h in hists.items() if h.state in IN_PROGRESS]
    if busy:
        refuse("S01", busy[0], "{} is in progress; one task at a time".format(busy[0]), hint=["ordexa next"])
    if hists[ident].state not in ("TODO", "REOPENED"):
        refuse("S01", ident, "{} is already {}{}".format(ident, hists[ident].state, "; to change a DONE task: an "
                                                       "amendment (ordexa help amend)" if hists[ident].state == "DONE"
                                                       else ""), hint=["ordexa next"])
    overlays(ctx, task, "begin")
    drift = drifted(ctx, hists)
    if drift:
        first = sorted(drift)[0]
        refuse("E19", first, "{} is DONE but its basis changed outside an amendment ({}): {}".format(
            first, ", ".join(drift[first]), amend_line()), hint=["ordexa next"])
    waiting = [d for d in task.get("depends_on", []) if hists.get(d) and hists[d].state != "DONE"]
    if waiting:
        refuse("S01", ident, "dependencies are not DONE: " + ", ".join(waiting), hint=["ordexa next"])
    lacking = missing_details(ctx, task)
    if lacking:
        refuse("S01", ident, "scenarios need given/when/then first: " + ", ".join(lacking), hint=["ordexa next"])
    clean(ctx, hists[ident].classifier(), True, "ordexa begin " + ident)
    run = runner.create(ctx.root, ctx.config)
    ensure_canary(ctx, run)
    commit = evidence.head(ctx.root)
    if hists[ident].state == "REOPENED":  # the re-entry record (P2b-1 §2.6): RED_OK on the identities of the last close
        close, held = hists[ident].last("close", ok=True), hists[ident].held_tokens()
        collected = {t: v for t, v in (close.get("baseline") or {}).items() if t in held}  # P2b-1b item 1
        return evidence.write_run(ctx.root, ident, {
            "phase": "red", "ok": True, "reopen": [a["id"] for a in ctx.ledger.of("amendment") if ident in set(
                a.get("reopen", [])) | set((a.get("impact") or {}).get("reopen", {}))], "commit": commit,
            "since": close.get("tree") or close["commit"], "since_commit": close["commit"],
            "identity_env": close.get("env"), "tree": evidence.tree_of(ctx.root, commit),
            "branch": evidence.branch(ctx.root), "env": run.fingerprint(), "level": "L0", "results": {},
            "adapter": run.adapter, "collected": collected,
            "inventory": {t: v["nodeid"] for t, v in collected.items()}})
    return evidence.write_run(ctx.root, ident, {
        "phase": "begin", "ok": True, "commit": commit, "tree": evidence.tree_of(ctx.root, commit), "level": "L0",
        "classes": ctx.config.get("classes") or DEFAULT_CLASSES, "branch": evidence.branch(ctx.root),
        "adapter": run.adapter, "env": run.fingerprint(), "risk": ctx.ledger.risk(task)[0]})


def progress_checks(ctx, merged):
    """S2-U6 for the task in progress: a new dependency must be DONE, and the write scope cannot shrink past files
    the task already changed (I02)."""
    hists, found = all_histories(ctx) if evidence.is_repo(ctx.root) else {}, []
    for ident, hist in hists.items():
        old, new = ctx.ledger.get("task", ident), merged.get("task", ident)
        if hist.state not in IN_PROGRESS or not new:
            continue
        found += [Finding("I02", new["_loc"], "{} is in progress: a new dependency {} must be DONE".format(ident, d))
                  for d in set(new.get("depends_on", [])) - set(old.get("depends_on", []))
                  if hists.get(d) is None or hists[d].state != "DONE"]
        changed = hist.classifier().counted(evidence.changed_files(ctx.root, hist.begin["commit"], "HEAD"))
        found += [Finding("I02", new["_loc"], "{} already changed {}, outside the new write scope".format(ident, p))
                  for p in changed if hist.classifier().of(p) == "src" and in_scope(p, old["write_scope"])
                  and not in_scope(p, new["write_scope"])]
    return found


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
        looks = [Finding("E08", p, "a test file the classes recorded at begin count as src; move it under tests/ "
                         "(ordexa init --classes applies to tasks begun later)") for p in srcs if looks_like_test(p)]
        if looks:
            _fail(looks, hint=["ordexa next"])
        if last_red:
            tests = [p for p in classifier.counted(evidence.changed_files(ctx.root, last_red["commit"], head))
                     if classifier.of(p) in TEST_SIDE]
        if red_owed(hist) and tests:  # a RED is owed after re-entry: red first (P2b-1 §3.6)
            hint = _park_hint(base, srcs, "red", "green")
        elif not last_red:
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
    since_last = classifier.counted(evidence.changed_files(ctx.root, hist.last()["commit"], head))
    if outside:
        hint = [restore(base, outside), "git commit -m 'revert out-of-scope changes'", "ordexa run " + phase]
    elif srcs and not all(classifier.of(p) in TEST_SIDE for p in since_last):
        hint = _park_hint(base, tests, "green", "red")
    else:
        hint = ["ordexa run red"]
    _fail(findings, hint=hint)


class Checkout:
    """A clean extract of a commit in the temp folder, optionally with the test side of another commit."""

    def __init__(self, ctx, run, commit, test_side_from=None, classifier=None, leave_out=None):
        self.folder = tempfile.mkdtemp(prefix="ordexa-co-", dir=run.tmp)
        self.problems = evidence.extract(ctx.root, commit, self.folder, leave_out)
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


def _same(path, other):
    try:
        return os.path.samefile(path, other)
    except OSError:
        return False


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
    """The plugin's findings that matter: hooks, autouse fixtures, patched pytest functions, and replaced names of
    write-scope modules. Returns (kept, flagged)."""
    kept, flagged = [], []
    for entry in sorted(entries):
        kind, _sep, rest = entry.partition(":")
        name, _at, rel = rest.rpartition("@")
        if kind == "replaced" and not in_scope(rel, classifier.scopes):
            continue
        kept.append(entry)
        if not (kind == "hook" and name in RECORD_ONLY):
            flagged.append(entry)
    return kept, flagged


def _everything(ctx, items, by_token, failures):
    """The milestone rerun's full inventory (P2c-1 §1.4): untokenized tests run too, in collection order; tests
    carrying only unknown tokens, a retired token or an unfinished task's token do not. Returns (ordered
    selection, listed {node ID: why})."""
    known = {sc.get("token") for sc in ctx.ledger.entries if sc["_entity"] == "scenario"}
    chosen, listed = {}, {}
    for item in items:
        token = next((t for t in sorted(item["tokens"]) if by_token.get(t) is item), None)
        if token:
            chosen[token] = item
        elif not item["tokens"] and not item["error"]:  # a file failing at collection is one key (P2c-1b 5b)
            chosen[item["nodeid"]] = item
        elif item["tokens"] and not item["tokens"] & known:
            listed[item["nodeid"]] = "carries only unknown tokens: not run (O07)"
    chosen.update({t: i for t, i in by_token.items() if t not in chosen})
    chosen.update({f["path"]: {"nodeid": f["path"], "nodeids": [], "tokens": set(), "skip": False, "identity": None,
                               "error": dict(f, **{"class": "ERROR"})} for f in failures})
    return chosen, listed


def _inventory_reasons(items, tokens, by_token, report):
    """{token: (reason, its tests)} for expected tokens the inventory could not use (P2c-1b item 5d); a test the
    project's test config deselects says so (P2c-1c item 8)."""
    found = {}
    dropped, setting = runner.deselected(report)
    for token in [t for t in sorted(tokens) if t not in by_token]:
        tests = [i["nodeid"] for i in items if token in i["tokens"]]
        off = [n for n, carried in dropped if token in carried]
        found[token] = ("deselected", off, setting) if off and not tests else (
            "no test" if not tests else "two tests" if len(tests) > 1 else "mark", tests, setting)
    return found, {n: "deselected by the test config ({}): not run".format(setting) for n, carried in dropped
                   if not carried}


def _uncollected(classifier, folder, items, failures):
    """Test files whose static parse finds tests but from which the rerun collected nothing, with no collection
    error (``collect_ignore``, ``--ignore`` …; P2c-1b item 6)."""
    seen = {i["nodeid"].partition("::")[0] for i in items} | {f["path"] for f in failures}
    found = {}
    for top, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
        for rel in (os.path.relpath(os.path.join(top, f), folder).replace(os.sep, "/") for f in files):
            if runner.looks_like_test(rel) and classifier.of(rel) == "test" and rel not in seen and \
                    statics.static_tests(folder, rel):
                found[rel] = "has tests but the rerun collected none (collect_ignore, --ignore or similar config)"
    return found


def exercise(ctx, run, commit, tokens, scopes, classifier, repeats, test_side_from=None, everything=False,
             leave_out=None):
    """Run tests on a clean checkout of ``commit`` (D-05: the working tree is never evidence).

    Returns a dict: by_token, results, argvs, findings (inventory, execution, tree, import origin), unknown,
    env, collected identities of every scenario token, file digests, result-changing code (kept, flagged) and
    the own-assert check of each selected test. ``leave_out`` (the L2 job only): a test of paths the checkout
    does not get.
    """
    with Checkout(ctx, run, commit, test_side_from, classifier, leave_out) as checkout:
        folder = checkout.folder
        frames = runner.project_frames(folder, classifier)
        known = {sc.get("token") for sc in ctx.ledger.entries if sc["_entity"] == "scenario"}
        live = {sc.get("token") for sc in ctx.ledger.entries if sc["_entity"] == "scenario"
                and not sc.get("withdrawn") and sc.get("env") == "live"}
        junit = getattr(run, "adapter", "pytest") == "junit"
        details, native = None, None
        if junit:
            bundle = run.execute_junit(
                folder, tokens, repeats, known, everything,
                choose=(lambda its, found: _everything(ctx, its, found, [])) if everything else None,
                ordered=everything, single=live)
            items, report, scope = bundle["items"], bundle["report"], runner.Scope(scopes)
            by_token, found, unknown = bundle["by_token"], list(bundle["findings"]), bundle["unknown"]
            listed, gaps = dict(bundle["listed"]), {}
            if everything:
                gaps, deselected = _inventory_reasons(items, tokens, by_token, report)
                listed.update(deselected)
            rounds, argvs, meta = bundle["rounds"], bundle["argvs"], bundle["meta"]
            details, native = bundle["details"], bundle["native_report"]
        else:
            items, report, scope = runner.collect(run, folder, scopes, frames)
            by_token, found, unknown = runner.inventory(items, tokens, known, report)
            listed, gaps = {}, {}
            if everything:
                failures = report.get("failures") or []
                by_token, listed = _everything(ctx, items, by_token, failures)
                listed.update(_uncollected(classifier, folder, items + [{"nodeid": n} for n, _t in
                                                                      runner.deselected(report)[0]],
                                           failures))  # a deselected test's file was collected (P2c-2 item 7)
                gaps, deselected = _inventory_reasons(items, tokens, by_token, report)
                listed.update(deselected)
            rounds, argvs, meta = runner.execute(run, folder, by_token, repeats, ordered=everything, single=live)
        late = runner.outcome_findings({t: i for t, i in by_token.items() if t in tokens}, rounds)
        found += late
        gaps.update({t: ("run time", [i["nodeid"]], "") for t, i in by_token.items() if everything and any(
            f.location == i["nodeid"] for f in late)})
        found += [Finding("E11", p, "P1 cannot run tests with {} (ordexa help evidence)".format(r))
                  for p, r in checkout.problems]
        foreign, real = {}, meta.get("real") or report.get("real") or []
        for name, path in sorted(dict(report.get("modules") or {}, **meta["modules"]).items()):
            files = scope.files(name, folder) if path else []
            if files and not any(_same(path, os.path.join(folder, *f.split("/"))) for f in files):
                foreign[name] = "outside the checkout" if not _inside(path, folder) else os.path.relpath(
                    path, folder).replace(os.sep, "/") + ", not " + files[0]
            elif path and not files and scope.missing(name) and not _inside(path, folder) and not any(
                    _inside(path, r) for r in real):
                foreign[name] = "outside the checkout"
        found += [Finding("E11", name, "write-scope module {} was loaded from {}".format(name, where))
                  for name, where in foreign.items()]
        missing = {e["exc"].get("module") for e in report.get("errors") or []} | {
            (r.get("exc") or {}).get("module") for rs in rounds.values() for r in rs if r}
        uncommitted = sorted({c for m in missing if m for c in scope.candidates(m) if os.path.isfile(
            os.path.join(str(ctx.root), *c.split("/"))) and not os.path.exists(os.path.join(folder, *c.split("/")))})
        own = {t: None for t in by_token} if junit else {
            t: statics.find(folder, item["nodeid"]) for t, item in by_token.items()}
        kept, flagged = hook_entries(classifier, set(report.get("hooks") or []) | meta["hooks"])
        files = report.get("files") or {}
        collected = {t: {"nodeid": item["nodeid"], "identity": item["identity"], "file": files.get(
            item["nodeid"].partition("::")[0]), "around": item.get("around")} for item in items for t in item["tokens"]}
    results = runner.summarize(by_token, rounds, scope, frames, details=details)
    for key in [k for k in results if k not in tokens and not by_token[k]["error"]]:  # untokenized: a run-time
        if all(r and (r.get("outcome") in ("passed", "skipped") or r.get("xfail")) for r in rounds[key]):
            results[key]["outcome"] = "passed"  # skip or xfail is no failure (P2c-1 §1.4)
    output = {"by_token": by_token, "results": results, "argvs": argvs, "listed": listed, "gaps": gaps,
              "findings": found, "unknown": unknown, "env": meta.get("env") or report.get("env"), "own": own,
              "collected": collected, "hooks": kept, "flagged": flagged, "foreign": sorted(foreign),
              "unsupported": ["{} ({})".format(p, r) for p, r in checkout.problems], "uncommitted": uncommitted,
              "scope": scope, "rounds": rounds}
    if native is not None:
        output["native_report"] = native
    return output


def _import_hint(ctx, task, result, classifier, message, then):
    """(hint, widen path) for an ImportError by where the missing module or name lives (D-05 v4.6, S2-U6); a module
    that maps into no project package gets both ways out: project code to write, or a package to install (W05)."""
    module = (re.findall(r"No module named '([\w.]+)'", message) or [""])[0]
    folder = bool(module and evidence.text(ctx.root, ["grep", "-lE", "(from|import) +{}\\.".format(
        re.escape(module)), "HEAD"]))
    mapped = runner.import_home(message, result["scope"], ctx.root, folder=folder)
    home = mapped or (runner.import_home(message, result["scope"], ctx.root, True, folder) if module else None)
    owner = "if it is a package to install, it is not installed in {}: the owner decides (S2-U7)".format(
        ctx.config.get("python"))
    if home and not mapped and in_scope(home, task["write_scope"]):  # both ways out, in scope too (C2)
        return "; if {} is project code to write, implement it in {}, commit, {}; {}".format(
            module, home, then, owner), None
    if not home or in_scope(home, task["write_scope"]):
        return ("; implement it in {}, commit, {}".format(home, then) if home and then.endswith("green") else ""), None
    if classifier.of(home) in TEST_SIDE:
        return "; the missing name is on the test side ({}): fix it, commit, run red".format(home), None
    line = json.dumps({"id": task["id"], "write_scope": task["write_scope"] + [home]}, separators=(",", ":"))
    widen = "widen it ({} with {}, add, plan), then {}".format(coord.BATCH, line, then)
    if not mapped:
        return "; if {} is project code to write, it goes in {}, outside the write scope: {}; {}".format(
            module, home, widen, owner), home
    return "; {} is outside the write scope: {}".format(home, widen), home


def new_hooks(hists, flagged):
    """Flagged hooks that the last passing close did not record: mandatory observations (D-05, T47)."""
    base = set((last_close(hists) or {}).get("hooks") or [])
    return {entry: "result-changing code from a project file" for entry in flagged if entry not in base}


OLD_WHY = {"new": "new test, no old version", "class": "not run: the new test did not fail with ASSERTION",
           "head": "not run: it already failed on HEAD", "unproven": "not run: --unproven",
           "foreign": "not run: loaded from outside the checkout"}


def _pair(token, commit, new, old, why, reason):
    """One token x counterexample result (P2a-1), as the Run record stores it."""
    return {"token": token, "commit": commit, "new": (new or {}).get("outcome"), "class": (new or {}).get("class"),
            "old": old, "old_why": None if old else OLD_WHY[why], "counts": reason == "beats", "reason": reason}


def pair_line(pair):
    """The printed line of a stored pair; run red and the review package show the same text."""
    return "counterexample {} {}: new {}{}, old {} -> {}".format(
        pair["commit"][:12], pair["token"], pair["new"] or "not run", " " + pair["class"] if pair["class"] else "",
        pair["old"] or "- ({})".format(pair["old_why"]), "counts" if pair["counts"] else "does not count: " + pair[
            "reason"])


def _beats(ctx, run, task, hist, classifier, against, required, prior, scopes):
    """(token -> counterexamples that beat it, notes, pairs): the new test fails with ASSERTION on the
    counterexample's src, and the old version (test side of the last ok RED) passes there. A counterexample whose
    write-scope modules load from outside its checkout beats nothing."""
    beaten, notes, pairs = {t: [] for t in required}, [], []
    last_red = hist.last("red", ok=True)
    for commit in against:
        new = exercise(ctx, run, commit, {t: 1 for t in required}, scopes, classifier, {})
        if new["foreign"]:
            notes.append("counterexample {} invalid: {} loaded from outside its checkout".format(
                commit[:12], ", ".join(new["foreign"])))
            pairs += [_pair(t, commit, new["results"].get(t), None, "foreign", "foreign") for t in required]
            continue
        winners = [t for t in required if new["results"].get(t, {}).get("outcome") == "failed"
                   and new["results"][t].get("class") == "ASSERTION"]
        olds = [t for t in winners if t in prior and last_red]
        old = exercise(ctx, run, commit, {t: 1 for t in olds}, scopes, classifier, {}, last_red.get(
            "since") or last_red["commit"]) if olds \
            else {"foreign": [], "results": {}}
        for token in required:
            result, was = new["results"].get(token), old["results"].get(token, {}).get("outcome")
            if token not in winners:
                pairs.append(_pair(token, commit, result, None, "class" if token in prior else "new", "new-passed" if (
                    result or {}).get("outcome") == "passed" else "wrong-class"))
            elif token not in prior:
                pairs.append(_pair(token, commit, result, None, "new", "beats"))
            elif old["foreign"]:
                pairs.append(_pair(token, commit, result, None, "foreign", "foreign"))
            else:
                pairs.append(_pair(token, commit, result, was, None, "beats" if was == "passed" else "old-failed"))
            if pairs[-1]["counts"]:
                beaten[token].append(commit)
    return beaten, notes, pairs


def retired_tests(ctx, result):
    """(token, node ID) of collected tests whose scenario was withdrawn (retired tokens are not run)."""
    retired = {e.get("token") for e in ctx.ledger.entries if e["_entity"] == "scenario" and e.get("withdrawn")}
    return [(t, v["nodeid"]) for t, v in result["collected"].items() if t in retired]


def _around_diff(before, now):
    """What now runs around a changed test, and what no longer does (D-05 v4.7, H4-02)."""
    was, new = set((before or {}).get("around") or []), set((now or {}).get("around") or [])
    was, new = ({a for a in s if not a.startswith(("_xunit_", "_unittest_"))} or s for s in (was, new))  # N1
    parts = ["now runs " + ", ".join(sorted(new - was))] * bool(new - was) + [
        "no longer runs " + ", ".join(sorted(was - new))] * bool(was - new)
    return " ({})".format("; ".join(parts)) if parts else ""


def prior_identities(hist, tokens):
    """token -> {identity, file digest, node ID} at the last ok RED, for this task's tokens; what it could not collect
    (import errors) comes from the first later non-RED run that collected it, ok or not, whose tests cannot differ
    (E10). Still unknown is the baseline for this run: no change (RED 6)."""
    last_red = hist.last("red", ok=True)
    if not last_red:
        return {}
    later = [r for r in hist.records if r["phase"] != "red" and r["seq"] > last_red["seq"]]
    prior = {}
    for token in tokens:
        if token in (last_red.get("collected") or {}) or token in (last_red.get("inventory") or {}):
            infos = [(r.get("collected") or {}).get(token) or {} for r in [last_red] + later]
            prior[token] = {k: next((i.get(k) for i in infos if i.get(k)), None)
                            for k in ("identity", "file", "nodeid", "around")}
    return prior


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
    prior = prior_identities(hist, tokens)
    attempted = hist.green_attempted()
    last_red = hist.last("red", ok=True)
    since = (last_red or {}).get("since") or (last_red or {}).get("commit")  # a re-entry's close tree (P2b-1 §2.6)
    across = last_red and (last_red.get("identity_env") or last_red.get("env")) != run.fingerprint()  # §2.7
    changed = sorted(t for t in current if t in prior and (statics.edited(ctx.root, since, by_token[t]["nodeid"]) or (
        across and sorted(prior[t].get("around") or []) != sorted((result["collected"].get(t) or {}).get(
            "around") or [])) if current[t] is None or across else None not in (
                current[t], prior[t]["identity"]) and current[t] != prior[t]["identity"]))
    pend = {(ctx.ledger.get("scenario", s) or {}).get("token"): (s, f) for s, f in hist.pending().items()}
    required = sorted(t for t in current if t not in prior) + changed
    required += sorted(t for t in pend if t in current and t not in required)  # changed scenarios (P2b-1 §2.6)
    kind = {t: "changed" if t in prior and attempted else "new" for t in required}
    pending = [t for t in required if t not in unproven and not (
        results.get(t, {}).get("outcome") in ("failed", "error") and results[t].get("class") in ACCEPTED[kind[t]])]
    beaten, notes, pairs = _beats(ctx, run, task, hist, classifier, against, pending, prior, scopes) if against and \
        pending else ({}, [], [])
    pairs += [_pair(t, c, None, None, "unproven" if t in unproven else "head", "not-run") for c in against
              for t in required if t not in pending]
    pairs.sort(key=lambda p: (against.index(p["commit"]), p["token"]))
    widen, install = [], False
    offers = {}
    for token in [t for t in pending if not beaten.get(t) and t in by_token]:
        outcome = results.get(token, {})
        why = "passed on HEAD and no counterexample beat it (give one: run red --against <commit>)" \
            if outcome.get("outcome") == "passed" else "failed with {} ({}{}; {} accepted for a {} test)".format(
                outcome.get("class"), outcome.get("type") or outcome.get("message"), " at " + outcome["at"] if
                outcome.get("at") else "",
                " or ".join(ACCEPTED[kind[token]]), kind[token])
        source = evidence.text(ctx.root, ["show", "HEAD:" + by_token[token]["nodeid"].partition("::")[0]]) or ""
        if outcome.get("class") == "ERROR" and re.search(r"raises|Raises|expect\w*(error|raise)", source, re.I):
            why += "; a negative test: use pytest.raises or assertRaises (a wrong exception type is ASSERTION)"
        if kind[token] == "changed" and outcome.get("class") in ("ERROR", "NOT_IMPLEMENTED"):
            why += "; it needs a new interface: revert the test change, run green to build it, then bring the " \
                   "test back and run red"
        offers[token] = ["against"]  # the ways out this E09 gives; next prints the same (P2b-1b item 2)
        if token in pend and token not in changed and outcome.get("outcome") == "passed":
            offers[token] = ["unproven"]  # an unchanged test: a counterexample cannot tell the versions apart
            why = "{} changed since {}'s last close ({}) and its test is unchanged since then: change it so it " \
                  "fails on HEAD, or declare it: ordexa run red --unproven {}".format(
                      pend[token][0], task["id"], ", ".join(pend[token][1]), token)
        elif kind[token] == "changed":
            offers[token] = ["against", "unproven"]
            why += "{}; if the change cannot be proven stronger: run red --unproven {}".format(_around_diff(
                prior[token], result["collected"].get(token)), token)
        hint, home = _import_hint(ctx, task, result, classifier, outcome.get("message") or "", "run red")
        widen += [home] if home else []
        install = install or "a package to install" in hint
        found.append(Finding("E09", by_token[token]["nodeid"], why + hint))
    for t in [t for t in required if t not in offers and t in by_token]:  # P2b-1d item 1: what the next RED needs,
        outcome = results.get(t, {})                                       # also for tokens a flag got through
        if not (outcome.get("outcome") in ("failed", "error") and outcome.get("class") in ACCEPTED[kind[t]]):
            offers[t] = ["unproven"] if t in unproven or t in pend and t not in changed else [
                "against", "unproven"] if kind[t] == "changed" else ["against"]
    test_change = ["scenario {} changed since the last close ({}); its test was declared --unproven".format(
        pend[t][0], ", ".join(pend[t][1])) for t in sorted(pend) if t in unproven and t in required]  # MF-5
    if attempted and last_red:
        test_change += ["accepted test {} changed{}".format(t, _around_diff(prior[t], result["collected"].get(t)))
                        for t in changed]
        test_change += ["accepted test {} removed".format(t) for t in prior if t not in current]
        head, red = evidence.head(ctx.root), since
        for token in sorted(current):
            now, before = result["collected"][token], prior.get(token, {})
            path = now["nodeid"].partition("::")[0]
            retired = [n.partition("::")[2].replace("::", ".") for t, n in retired_tests(ctx, result)
                       if n.startswith(path + "::")]
            if (not now.get("file") or (before.get("file") and now["file"] != before["file"])) and lost(
                    ctx, red, head, (before.get("nodeid") or path).partition("::")[0], path, retired):
                test_change.append("code outside the tests changed in " + path)
        for path in classifier.counted(evidence.changed_files(ctx.root, red, head)):
            new = evidence.text(ctx.root, ["show", "{}:{}".format(red, path)]) is None
            if (classifier.of(path) in ("test-support", "config") or new and classifier.of(path) == "test") and lost(
                    ctx, red, head, path, fresh=True):
                test_change.append("{} {}: {} code that is not a pure addition".format(
                    classifier.of(path), path, "new file with" if new else "changed or lost"))
    return found, {"required": required, "changed": changed, "against": list(against),
                   "beaten": {t: c for t, c in beaten.items() if c}, "unproven": sorted(unproven),
                   "test_change": test_change, "observations": observations, "notes": notes, "pairs": pairs,
                   "widen": sorted(set(widen)), "install": install, "offers": offers, "proven": {
                       s: history.red_digest(ctx.ledger.get("scenario", s)) for s in hist.changed() if (
                           ctx.ledger.get("scenario", s) or {}).get("token") in required} if hist.reentry() else {}}


def against_diff(ctx, task, classifier, full, head):
    """What a counterexample commit differs in that it may not: anything but write-scope src (empty: valid)."""
    diff = evidence.changed_files(ctx.root, head, full, check=False)
    if diff is None:
        return ["an unreadable commit"]
    return [p for p in diff if not (classifier.of(p) == "src" and in_scope(p, task["write_scope"]))] if diff else [
        "nothing"]


def _validate_against(ctx, task, classifier, against, head):
    """A counterexample differs from HEAD only in write-scope src (I02 otherwise); pin it under refs/ordexa/."""
    for commit in against:
        full = evidence.text(ctx.root, ["rev-parse", "--verify", "--quiet", commit + "^{commit}"])
        if not full or full == head:
            refuse("I02", commit, "--against needs a commit other than HEAD", hint=["git log --oneline --all"])
        bad = against_diff(ctx, task, classifier, full, head)
        if bad:
            refuse("I02", commit, "a counterexample may differ from HEAD only in write-scope src; it differs in "
                   + ", ".join(bad), hint=["git diff --stat HEAD " + commit])
    return list(dict.fromkeys(evidence.text(ctx.root, ["rev-parse", c + "^{commit}"]) for c in against))  # once each


def _record(ctx, phase, head, run, result, hists, classifier):
    """The fields every run record carries."""
    record = {"phase": phase, "commit": head, "tree": evidence.tree_of(ctx.root, head), "argv": result["argvs"],
              "results": result["results"], "inventory": {t: i["nodeid"] for t, i in result["by_token"].items()},
              "unknown_tokens": result["unknown"], "collected": result["collected"],
              "hooks": result["hooks"], "observations": new_hooks(hists, result["flagged"]),
              "failure_class": {t: r["class"] for t, r in result["results"].items() if r["class"]},
              "dropped_env": run.dropped, "env": run.fingerprint(), "foreign_modules": result["foreign"],
              "unsupported": result["unsupported"], "adapter": getattr(run, "adapter", "pytest"),
              "uncommitted": result["uncommitted"], "plugins": (result["env"] or {}).get("plugins"),
              "branch": evidence.branch(ctx.root)}
    if result.get("native_report") is not None:
        record["native_report"] = result["native_report"]
    return record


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
    prior = prior_identities(hist, expected(ctx, task))
    for token in unproven:
        if token not in prior or not hist.green_attempted():
            refuse("I03", "--unproven " + token, "--unproven is only for an accepted test changed after the first "
                   "GREEN attempt; before that a changed test counts as new, so drop --unproven",
                   hint=["ordexa next"])
    hist.remember_off()
    run_ = runner.create(ctx.root, ctx.config)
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
        for pair in record["pairs"]:  # printed for passing and failing REDs alike (P2a-1)
            print(pair_line(pair))
    else:
        base = hist.last("red", ok=True)["commit"]
        record["src_changed"] = any(classifier.of(p) == "src" for p in classifier.counted(
            evidence.changed_files(ctx.root, base, head)))
        for token, outcome in sorted(result["results"].items()):
            if outcome["outcome"] != "passed":
                extra, home = _import_hint(ctx, task, result, classifier, outcome["message"], "run green")
                extra = extra or ("; commit, run green" if outcome["message"].endswith("in the write scope") else "")
                record["widen"] = sorted(set(record.get("widen", []) + [home] * bool(home)))
                record["install"] = record.get("install") or "a package to install" in extra
                gone = re.findall(r"No such file or directory: '([^']+)'", outcome["message"])
                if gone and os.path.exists(os.path.join(str(ctx.root), gone[0])):
                    extra = "; {} is in the working tree but not committed (git-ignored?): git add -f it, commit, " \
                            "run red".format(gone[0])
                    record["uncommitted"].append(gone[0])
                if "on the test side" in extra:
                    record["test_side_missing"] = re.findall(r"test side \(([^()]+)\)", extra)
                if any(n.startswith(result["by_token"][token]["nodeid"].partition("::")[0] + "::")
                       for _t, n in retired_tests(ctx, result)) and outcome.get("type") is None:
                    extra += "; the file holds retired tests: delete the imports only they used (not a test change)"
                found.append(Finding("S03", result["by_token"][token]["nodeid"], "{}/{} runs passed: {}{}".format(
                    outcome["passed"], outcome["runs"], outcome["message"], extra)))
    _write(ctx, task["id"], record, found)
    return task, record


def _write(ctx, ident, record, found):
    record.update({"ok": not found, "findings": sorted({f.code for f in found})})
    evidence.write_run(ctx.root, ident, record)
    if found:
        _fail(found, hint=["ordexa next"])


def _unrun(ctx, classifier, record, head):
    """Counted files that differ between a run's commit and HEAD are refused (S01, with the run to take)."""
    files = classifier.counted(evidence.changed_files(ctx.root, record["commit"], head))
    if files:
        refuse("S01", files[0], "HEAD has changes not run since {}: {}".format(
            record["phase"].replace("l1", "L1"), ", ".join(files)),
            hint=["ordexa run red" if any(classifier.of(p) in TEST_SIDE for p in files) else "ordexa run green"])


def _task(ctx, ident, what=None):
    task, hists = ctx.ledger.get("task", ident), all_histories(ctx)
    if what and task and hists[ident].state == "REOPENED":  # S1-I5, I8 (P2b-1 §4.2)
        refuse("S01", ident, "{} is REOPENED ({}); {} needs it begun again first".format(
            ident, "; ".join(hists[ident].reopened), what), hint=["ordexa next"])
    gone = ctx.ledger.get("task", ident, withdrawn=True)
    if task is None and gone:
        refuse("S01", ident, "{} is WITHDRAWN ({}); that cannot be undone: add a new task, which takes over its "
               "scenarios".format(ident, gone.get("withdrawn_reason")), hint=["ordexa next"])
    if task is None or ident not in hists:
        refuse("E01", ident, "no task " + ident, hint=["ordexa add --list task"])
    return task, hists, hists[ident]


def submit(ctx, ident):
    """``submit <T>``: L1 on a clean checkout of HEAD (§5.5.3 submit, S1 column 5)."""
    task, hists, hist = _task(ctx, ident, "submit")
    head = evidence.head(ctx.root) if evidence.is_repo(ctx.root) else None
    classifier = hist.classifier()
    if hist.state == "L1_OK":
        _unrun(ctx, classifier, hist.last("l1", ok=True), head)
        return {"already": True, "commit": hist.last("l1", ok=True)["commit"]}
    if hist.state not in ("GREEN_OK", "REFACTOR_OK"):
        refuse("S01", ident, "{} is {}; submit needs GREEN_OK or REFACTOR_OK".format(ident, hist.state),
               hint=["ordexa next"])
    overlays(ctx, task)
    reentry_guard(hist, ident, "submit")
    clean(ctx, classifier, True, "ordexa submit " + ident)
    final = hist.last("green", "refactor", ok=True)
    untested = sorted(set(expected(ctx, task)) - set(final.get("inventory") or {}))
    if untested:
        refuse("E07", untested[0], "scenario tokens without a test: {}; write a failing test, commit, run red".format(
            ", ".join(untested)), hint=["ordexa next"])
    _unrun(ctx, classifier, final, head)
    run_ = runner.create(ctx.root, ctx.config)
    if run_.fingerprint() != final.get("env"):
        refuse("S01", run_.label, "the environment changed since {} ({} vs {}); run green in the new "
               "environment first".format(final["phase"], run_.fingerprint(), final.get("env")),
               hint=["ordexa run green"])
    hist.remember_off()
    tokens = expected(ctx, task, hist)
    result = exercise(ctx, run_, head, tokens, list(task["write_scope"]), classifier, tokens)
    found = [Finding("E11", f.location, "L1 rerun: " + f.message) if f.code != "E11" else f
             for f in result["findings"]]
    for token, outcome in sorted((t, o) for t, o in final["results"].items() if t in tokens):  # held now (P2b-1c 3)
        again = result["results"].get(token, {})
        if (again.get("outcome"), again.get("passed") == again.get("runs")) != (outcome["outcome"], True):
            found.append(Finding("E11", token, "L1 rerun gave {} ({}/{} passed), {} gave {}: {}".format(
                again.get("outcome"), again.get("passed"), again.get("runs"), final["phase"], outcome["outcome"],
                again.get("message") or "no failure message")))
    record = dict(_record(ctx, "l1", head, run_, result, hists, classifier), level="L1", compared=final["seq"])
    _write(ctx, ident, record, found)
    return record


def close(ctx, ident):
    """``close <T>``: S1 column 8 (§5.5.3 close); ``close <M>``: a milestone's full rerun (P2c-1 §1.4)."""
    from ordexa import milestone
    verified = verify.run(ctx.ledger, ctx.sources, ("E18",))
    if verified:
        _fail(verified, hint=["ordexa next"])
    if ctx.ledger.get("task", ident, withdrawn=True) is None:
        if ident in milestone.names(ctx.ledger):
            return close_milestone(ctx, ident)
        refuse("E01", ident, "no task or milestone " + ident, hint=["ordexa next"])
    task, hists, hist = _task(ctx, ident, "close")
    if hist.state == "DONE":
        refuse("S01", ident, "{} is already DONE@L1; to change a DONE task: an amendment (ordexa help amend)".format(
            ident), hint=["ordexa next"])
    if hist.state == "TODO":
        refuse("S01", ident, "{} has not begun".format(ident), hint=["ordexa begin " + ident])
    demo = ctx.config.get("profile") == "DEMO"  # DEMO closes from GREEN_OK at L0, reviews optional (P2c-2 §2.7)
    if hist.state != "L1_OK" and not (demo and hist.state in ("GREEN_OK", "REFACTOR_OK")):
        refuse("E16", ident, "{} is {}; DELIVERY needs L1 before close".format(ident, hist.state),
               hint=["ordexa next"])
    overlays(ctx, task)
    reentry_guard(hist, ident, "close")
    classifier = hist.classifier()
    clean(ctx, classifier, True, "ordexa close " + ident)
    head = evidence.head(ctx.root)
    _unrun(ctx, classifier, hist.last("l1", ok=True) if not demo else hist.last("green", "refactor", "l1", ok=True),
           head)
    keys = e17_keys(ctx, task, hists)
    if keys:
        _fail([e17_finding(task, keys)], hint=["ordexa next"])
    hist.remember_off()
    found_triggers = triggers(ctx, task, hist, hists)
    approved, missing = approval(ctx, task, hist, found_triggers) if not demo else (True, [])
    review = approved["id"] if isinstance(approved, dict) else "none"  # the approval that let it pass (§1.2.5)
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
    run_ = runner.create(ctx.root, ctx.config)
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
    record = dict(_record(ctx, "close", head, run_, result, hists, classifier), level="L0" if demo else "L1",
                  review=review, profile=ctx.config.get("profile") or "DELIVERY",
                  failing=failing, missing={t: owners[t] for t in missing_tokens},
                  foreign=sorted(t for t, o in failing.items() if o != ident),
                  amendments=[a["id"] for a in ctx.ledger.of("amendment")])  # P2b-1 §2.5
    found += [Finding("E16", key, "the close rerun found result-changing code no review has seen: a review "
                      "trigger now") for key in sorted(record["observations"]) if key not in observations(hist)
              and not demo]
    if not found:
        record["baseline"] = {t: v for t, v in result["collected"].items() if t in tokens}
        record.update(definition=history.define(ctx.ledger, task), done=[item["id"] for item in done])
    _write(ctx, ident, record, found)
    from ordexa.verifier import builder
    request = builder.request_for_close(ctx, ident, record)
    if request is not None:
        record["l2_request"] = request
    return record


def project_overlays(ctx):
    """The project half of ``overlays`` (a milestone close: P2c-1 §1.4 step 2): repository, integrity, the project
    HOLD, E21, E04-E06 and the views, PLANNED."""
    if not evidence.is_repo(ctx.root):
        refuse("S01", str(ctx.root), "building needs a git repository with at least one commit",
               hint=["git init", "git add -A", "git commit -m project"])
    ctx.ledger.done = done_tasks(ctx)
    broken = verify.run(ctx.ledger, ctx.sources, verify.INTEGRITY)
    if broken:
        _fail(broken)
    hold = holds(ctx.ledger).get(ALL)
    if hold:
        refuse("S01", hold["id"], "the project is on HOLD by the owner's decision {}: “{}”".format(
            hold["id"], one_line(hold["quote"])), hint=["ordexa next"])
    if profile_drift(ctx) or verifier_drift(ctx):
        _fail(config_drift(ctx), hint=["ordexa next"])
    found = verify.run(ctx.ledger, ctx.sources, verify.gating(ctx.config, ("E04", "E05", "E06"))) + plan.check(ctx)
    if found:
        _fail(found, hint=["ordexa next"])
    if coord.state(ctx) != "PLANNED":
        refuse("S01", plan.SCOPE, "the project is not PLANNED (scope or plan changed); building waits",
               hint=["ordexa next"])


def milestone_e17(ctx, hists, result, run):
    """E17 keys at a milestone rerun (no task in progress): DONE tests whose identity changed since the close that ran
    them last, not declared by an amendment since the newest close."""
    closes = sorted((r for h in hists.values() for r in h.on if r["phase"] == "close" and r.get("ok")),
                    key=lambda r: r.get("time", 0))
    newest = closes[-1] if closes else {}
    declared = {k for a in ctx.ledger.of("amendment") if a["id"] not in newest.get("amendments", [])
                for k in a.get("tests", [])}
    latest = {"collected": result["collected"], "env": run.fingerprint()}
    return sorted(t for t in result["results"] if "::" not in t and t not in declared and any(
        t in c.get("baseline", {}) for c in closes) and history._differs(ctx, next(
            c for c in reversed(closes) if t in c.get("baseline", {})), latest, t))


def close_milestone(ctx, name):
    """``close <M>`` (P2c-1 §1.4): the seven steps. A refusal writes no record."""
    from ordexa import milestone
    from ordexa.classes import Classifier
    verified = verify.run(ctx.ledger, ctx.sources, ("E18",))
    if verified:
        _fail(verified, hint=["ordexa next"])
    hists = all_histories(ctx)
    busy = sorted(t for t, h in hists.items() if h.state in history.IN_PROGRESS)
    if busy:
        refuse("S01", busy[0], "{} is in progress; a milestone closes when no task is".format(busy[0]),
               hint=["ordexa next"])
    project_overlays(ctx)
    drift = drifted(ctx, hists)
    if drift:
        first = sorted(drift)[0]
        refuse("E19", first, "{} is DONE but its basis changed outside an amendment ({}): {}".format(
            first, ", ".join(drift[first]), amend_line()), hint=["ordexa next"])
    classifier = Classifier(ctx)
    clean(ctx, classifier, True, "ordexa close " + name)
    members = milestone.members(ctx.ledger, name)
    open_ = ["{} ({})".format(t, hists[t].state) for t in members if hists[t].state != "DONE"]
    if open_:
        refuse("E22", name, "members not DONE: " + ", ".join(open_), hint=["ordexa next"])
    run_ = runner.create(ctx.root, ctx.config)
    k = milestone.key(ctx, name, hists, run_)
    last = milestone.newest(ctx, name, ok=True)
    if last and milestone.same(last.get("key"), k):
        closed = milestone.state(ctx, name, hists, k)[0] == "CLOSED"
        return {"already": "{} is CLOSED at {}".format(name, last["commit"][:12]) if closed else
                "{} was rerun green at {}: nothing to rerun".format(name, last["commit"][:12])}
    ensure_canary(ctx, run_)
    head = evidence.head(ctx.root)
    done = [t for t in ctx.ledger.of("task") if hists[t["id"]].state == "DONE"]
    tokens, owners = {}, {}
    for item in done:
        for token, repeat in expected(ctx, item, hists[item["id"]]).items():
            tokens[token], owners[token] = repeat, item["id"]
    failed = {k for m in sorted(ctx.milestones or {}) for r in milestone.records(ctx, m) if not r.get("ok")
              for k in r.get("failing") or {}}  # any milestone's failed rerun (P2c-1b item 12)
    scopes = [p for t in ctx.ledger.of("task") for p in t["write_scope"]]
    repeats = {k: 3 for k in failed}
    repeats.update(tokens)  # tokens' 1 for env=live scenarios wins over a failed token's 3x (P3-live v1)
    result = exercise(ctx, run_, head, tokens, scopes, classifier, repeats, everything=True)
    unfinished = sorted(t for t, h in hists.items() if h.state != "DONE")
    found = [f for f in result["findings"] if f.code == "E11"] + [Finding(
        "E11", p, "exists only in the working tree; the rerun uses committed files only")
        for p in result["uncommitted"]]
    missing = {t: {"owner": owners[t], "why": why, "tests": tests, "setting": setting} for t, (why, tests, setting)
               in sorted(result["gaps"].items()) if t in owners}  # its own step, never the reopen (P2c-1b item 5d)
    tested = {i["nodeid"].partition("::")[0]: owners[t] for t, i in result["by_token"].items() if t in owners}
    found += [Finding("E22", t, "{} ({}): {}".format(t, m["owner"], inventory_reason(t, m))) for t, m in sorted(
        missing.items())]
    failing, listed = {}, dict(result["listed"])
    extra = {"partial": [], "collection": {}, "absent": {}, "origins": {}}
    blobs = evidence.blobs(ctx.root, head)
    for key, outcome in result["results"].items():
        if outcome["outcome"] == "passed" or key in missing:
            continue
        if key not in tokens and unfinished:
            listed[key] = "fails while {} is not DONE".format(", ".join(unfinished))
            continue
        failing[key] = owners.get(key)
        if outcome["outcome"] == "error" and key not in tokens and "::" not in key:  # collection (P2c-1b 5b, 5c)
            extra["collection"][key] = {"type": outcome.get("error_type"), "config": classifier.of(
                key) == "config" or key.rpartition("/")[2] == "conftest.py"}
        place = outcome.get("origin") or outcome.get("where") or key.partition("::")[0]  # P2c-1c item 1
        home = place.rsplit(":", 1)[0] if re.search(r":\d+$", place) else place
        extra["origins"][key] = {"place": place, "first": outcome.get("first") or "", "owner": owners[key] if (
            key in owners and outcome.get("class") == "ASSERTION") else tested.get(home) or next((t["id"] for t in done
                                                                                            if in_scope(home, t[
                                                                                                "write_scope"])), None)}
        if 0 < outcome["passed"] < outcome["runs"]:  # passes alone or only sometimes (P2c-1b item 4)
            extra["partial"].append(key)
        path = (re.findall(r"No such file or directory: '([^']+)'", outcome.get("message") or "") or [""])[0]
        if outcome.get("type") == "FileNotFoundError" and path and not os.path.isabs(path) and os.path.exists(
                os.path.join(str(ctx.root), path)) and not any(b == path or b.startswith(path.rstrip("/") + "/")
                                                               for b in blobs):  # P2c-1b item 5e
            extra["absent"][key] = path
        found.append(Finding("E22", result["by_token"][key]["nodeid"], "{} failed ({}/{} runs passed){}: {}{}".format(
            key, outcome["passed"], outcome["runs"], " ({})".format(owners[key]) if key in owners else "",
            failure_detail(outcome), "; passes alone or only sometimes" * (key in extra["partial"]))))
    record = dict(_record(ctx, "milestone", head, run_, result, hists, classifier), level="L1", key=k,
                  done=[t["id"] for t in done], amendments=[a["id"] for a in ctx.ledger.of("amendment")],
                  failing=failing, missing=missing, listed=listed, new_code=sorted(record_new(hists, result)),
                  e17=milestone_e17(ctx, hists, result, run_), **extra)
    record.update({"ok": not found, "findings": sorted({f.code for f in found})})
    evidence.write_run(ctx.root, name, record, evidence.MILESTONES)
    if found:
        _fail(found, hint=["ordexa next"])
    from ordexa.verifier import builder
    request = builder.request_for_close(ctx, name, record)
    if request is not None:
        record["l2_request"] = request
    return record


INVENTORY = {"deselected": "{} is deselected by the test config ({}): remove that selection",
             "no test": "no test carries it: restore the token in its test file",
             "two tests": "it is on two tests ({}): keep one",
             "mark": "{} has a skip or xfail mark: remove the mark",
             "run time": "{} was skipped or did not execute at run time: make it run"}


def inventory_reason(token, entry):
    """The printed reason and step of a DONE token's inventory problem (P2c-1b item 5d)."""
    tests = entry.get("tests") or ["-"]
    return INVENTORY[entry["why"]].format(" and ".join(tests) if entry["why"] == "two tests" else tests[0], entry.get(
        "setting") or "addopts")


def failure_detail(outcome, message=True):
    """"<type>: <first message line> at <path:line>", the innermost project frame (P2c-1b 5a, P2c-1c item 1);
    without the message for next's details."""
    first = outcome.get("first") or ("{}: {}".format(outcome["type"], (outcome.get("message") or "").strip(
        ).splitlines()[0]) if outcome.get("type") and outcome.get("message") else outcome.get("type") or "")
    place = outcome.get("origin") or outcome.get("inner") or outcome.get("at") or outcome.get("where")
    if not first and not place:
        return "did not run (a collection failure or an ended process stopped it)"
    return "{} at {}".format((first if message else first.partition(":")[0]) or "-", place or "-")


def record_new(hists, result):
    """Flagged result-changing code the newest passing task close does not hold (§1.2.2 ``new_code``)."""
    return new_hooks(hists, result["flagged"])

