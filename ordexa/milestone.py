"""Milestones (P2c-1, docs/design/P2c.md Part 1): members, the rerun key K, the states, the milestone review's
binding, RED proof kinds and signals, and the delivery status.

K decides every READY sub-state and "nothing to rerun"; it is computed in ``key`` and compared only through ``same``.
"""
import re

from ordexa import evidence
from ordexa.classes import Classifier, in_scope
from ordexa.history import COUNTING
from ordexa.project import canonical, sha

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
TASKLIKE = re.compile(r"^[Tt]-[0-9]+$")  # P2c-1b item 7
DEFAULT = "M1"


def name(task):
    """A task's effective milestone (P1: ``M1`` when the owner names none)."""
    return task.get("milestone") or DEFAULT


def names(ledger):
    """The milestones that exist: those with a live member, by name."""
    return sorted({name(t) for t in ledger.of("task")})


def members(ledger, milestone):
    return sorted(t["id"] for t in ledger.of("task") if name(t) == milestone)


def records(ctx, milestone):
    """M's records, oldest first (``all_histories`` read them into ``ctx.milestones``)."""
    return (getattr(ctx, "milestones", None) or {}).get(milestone, [])


def counted_digest(ctx, commit):
    """A digest of the counted files of a commit, with the project's classes."""
    classifier = Classifier(ctx)
    return sha(canonical({p: b for p, b in evidence.blobs(ctx.root, commit).items() if classifier.counts(p)}))


def key(ctx, milestone, hists, run=None):
    """The rerun key K now (§1.3): HEAD's counted tree, the members, the newest ok close of every DONE task, the
    applied amendments and the runner fingerprint."""
    if run is None:
        from ordexa import runner
        run = runner.create(ctx.root, ctx.config)
    head = evidence.head(ctx.root)
    return {"tree": counted_digest(ctx, head), "members": members(ctx.ledger, milestone),
            "closes": {t: h.last("close", ok=True)["seq"] for t, h in sorted(hists.items()) if h.state == "DONE"},
            "amendments": sorted(a["id"] for a in ctx.ledger.of("amendment")), "env": run.fingerprint()}


def same(stored, now):
    """The one comparison of two keys."""
    return canonical(stored or {}) == canonical(now or {})


def newest(ctx, milestone, ok=None):
    """M's newest record on HEAD's history (optionally only ok ones)."""
    return next((r for r in reversed(records(ctx, milestone)) if r["_on"] and (ok is None or bool(r.get("ok")) == ok)),
                None)


def current_rerun(ctx, milestone, hists):
    """M's newest ok record on history whose members are M's members and whose closes agree with now for every
    member (§1.3)."""
    now = members(ctx.ledger, milestone)
    for record in reversed(records(ctx, milestone)):
        k = record.get("key") or {}
        if record.get("ok") and record["_on"] and k.get("members") == now and all(
                hists[t].state == "DONE" and k.get("closes", {}).get(t) == hists[t].last("close", ok=True)["seq"]
                for t in now):
            return record
    return None


def reviews(ledger, milestone):
    return [r for r in ledger.of("review") if r.get("scope") == "milestone" and r.get("milestone") == milestone]


def last_rejection(ledger, milestone):
    """M's last non-self rejection, answered or not: every later approval answers it (P2c-1b item 3)."""
    return ([r for r in reviews(ledger, milestone) if r.get("verdict") == "reject" and r.get("by") != "self"] or [
        None])[-1]


def answers(ledger, milestone):
    """`` --answers RV-…`` for a printed approval command, or empty."""
    last = last_rejection(ledger, milestone)
    return " --answers " + last["id"] if last else ""


def open_rejection(ledger, milestone):
    """M's last non-self rejection, unless a later counting approval answers it (from the ledger alone)."""
    found = reviews(ledger, milestone)
    rejections = [r for r in found if r.get("verdict") == "reject" and r.get("by") != "self"]
    if not rejections:
        return None
    later = found[found.index(rejections[-1]) + 1:]
    answered = any(r.get("verdict") == "approve" and r.get("by") in COUNTING and r.get("answers") == rejections[-1][
        "id"] for r in later)
    return None if answered else rejections[-1]


def approval(ctx, milestone, rerun):
    """The approval for a rerun (§1.3): counting, the same members and closes, no counted file changed between the
    commit it saw and the rerun's, and answering the last non-self rejection recorded before it."""
    if not rerun:
        return None
    found, classifier = reviews(ctx.ledger, milestone), Classifier(ctx)
    k = rerun.get("key") or {}
    for review in reversed(found):
        saw = review.get("rerun") or {}
        if review.get("verdict") != "approve" or review.get("by") not in COUNTING or saw.get("members") != k.get(
                "members") or saw.get("closes") != {t: k.get("closes", {}).get(t) for t in k.get("members", [])}:
            continue
        before = [r for r in found[:found.index(review)] if r.get("verdict") == "reject" and r.get("by") != "self"]
        if before and review.get("answers") != before[-1]["id"]:
            continue
        diff = evidence.changed_files(ctx.root, saw.get("commit") or "?", rerun["commit"], check=False)
        if diff is None or classifier.counted(diff):
            continue
        return review
    return None


def state(ctx, milestone, hists, now=None):
    """(state, detail): OPEN, CLOSED, or a READY sub-state R.fail, R.rej, R.unrev or R.norun (§1.3). ``now`` is K,
    computed when READY needs it."""
    tasks = members(ctx.ledger, milestone)
    if any(hists[t].state != "DONE" for t in tasks):
        return "OPEN", None
    rerun = current_rerun(ctx, milestone, hists)
    if rerun and ctx.config.get("profile") == "DEMO" and not open_rejection(ctx.ledger, milestone):
        return "CLOSED", rerun  # DEMO: a green current rerun closes it, unless a rejection is open (P2c-2 §2.7)
    granted = approval(ctx, milestone, rerun)
    if granted and not any(r.get("verdict") == "reject" and r.get("by") != "self" for r in reviews(
            ctx.ledger, milestone)[reviews(ctx.ledger, milestone).index(granted) + 1:]):
        return "CLOSED", rerun
    now = now or key(ctx, milestone, hists)
    last, ok = newest(ctx, milestone), newest(ctx, milestone, ok=True)
    rejection = open_rejection(ctx.ledger, milestone)
    if last and not last.get("ok") and same(last.get("key"), now):
        return "R.fail", last
    if rejection and same(rejection.get("key"), now):
        return "R.rej", ok if ok and same(ok.get("key"), now) else None
    if ok and same(ok.get("key"), now) and not approval(ctx, milestone, ok):
        return "R.unrev", ok
    return "R.norun", None


def uncovered(ctx):
    """Applied amendments no passing task close or milestone rerun covers (``history.derive`` marks them)."""
    return [a for a in ctx.ledger.of("amendment") if not a.get("_covered")]


def demo_closed(ctx, hists):
    """Under DELIVERY, the DONE tasks whose newest ok close is a DEMO close."""
    if ctx.config.get("profile") == "DEMO":
        return []
    return sorted(t for t, h in hists.items() if h.state == "DONE" and (h.last("close", ok=True) or {}).get(
        "profile") == "DEMO")


def deliverable(ctx, hists):
    """(rerun, milestone): the newest approved current rerun of a live milestone, never merely the newest ok record
    (P2c-1b item 2); (None, None) when no milestone is CLOSED."""
    found = [(rerun, m) for m in names(ctx.ledger) for sub, rerun in [state(ctx, m, hists)] if sub == "CLOSED"]
    return max(found, key=lambda p: p[0].get("time", 0)) if found else (None, None)


def delivery(ctx, hists, l2=True):
    """The delivery status line (§1.9): the first row that holds; with a configured L2 verifier the final
    DELIVERABLE row also needs the signed delivery verdict at HEAD (l2=False: the L1 row alone)."""
    from ordexa import coord
    current = coord.state(ctx)
    if current != "PLANNED":  # the pending step, by whom (P2d-0 item 8)
        return {"SCOPE_PENDING": "scope page waiting for the owner's confirmation", "SCOPED": "plan not built "
                "(ordexa plan)"}.get(current, "scope not ready: the ledger does not cover the sources yet")
    open_ = [t for t in sorted(hists) if hists[t].state != "DONE"]
    if open_:
        return "{} task(s) not DONE ({})".format(len(open_), ", ".join(open_))
    demo = demo_closed(ctx, hists)
    if demo:  # nothing closed under DEMO counts under DELIVERY (P2c-2c item 1)
        return "{} closed under DEMO only: an amendment reopens it".format(", ".join(demo))
    for milestone in names(ctx.ledger):
        if state(ctx, milestone, hists)[0] != "CLOSED":
            return "milestone {} not closed".format(milestone)
    for amendment in uncovered(ctx):
        return "{} not covered by a full rerun (E19)".format(amendment["id"])
    rerun, where = deliverable(ctx, hists)
    head = evidence.head(ctx.root)
    if rerun is None or (rerun.get("key") or {}).get("tree") != counted_digest(ctx, head):
        files = Classifier(ctx).counted(evidence.changed_files(ctx.root, rerun["commit"], head)) if rerun else []
        return "counted files changed since the full rerun at {}: {}".format(
            rerun["commit"][:12] if rerun else "-", ", ".join(files[:5]) or "-")
    if ctx.config.get("profile") == "DEMO":  # the one status function: DEMO makes no claim (P2c-2b item 1)
        return DEMO_ROW[ctx.config.get("lang", "zh") == "zh"]
    base = "DELIVERABLE: full rerun at {} ({}); only files that do not count changed since then".format(
        rerun["commit"][:12], where)
    if l2:
        from ordexa.verifier import builder
        if builder.active(ctx):
            return builder.delivery_status(ctx, hists, base)
    return base


DEMO_ROW = {True: "DEMO：不做交付声明", False: "DEMO: no delivery claim"}


def finished(status):
    """True when the status is the last row: DELIVERABLE, or under DEMO its no-claim row."""
    return status.startswith("DELIVERABLE") or status in DEMO_ROW.values()


def proofs(hist):
    """Scenario token -> proof kind of its newest passing RED that required it (derived only, §1.7)."""
    found = {}
    for red in [r for r in hist.on if r["phase"] == "red" and r.get("ok")]:
        for token in red.get("required") or []:
            result = (red.get("results") or {}).get(token) or {}
            kind = "unproven" if token in (red.get("unproven") or []) else "counterexample ({})".format(", ".join(
                c[:12] for c in red["beaten"][token])) if token in (red.get("beaten") or {}) else {
                    "ASSERTION": "assertion", "NOT_IMPLEMENTED": "not-implemented"}.get(result.get("class"), "-")
            if kind == "not-implemented":
                later = next((r for r in hist.on if r["seq"] > red["seq"] and ((r.get("results") or {}).get(
                    token) or {}).get("class") == "ASSERTION"), None)
                if later:
                    kind = "not-implemented, then assertion ({} {})".format(later["phase"], later["commit"][:12])
            found[token] = (kind, result, red)
    return found


def signals(hist, token, found=None):
    """The display-only signals of a token (§1.7): (a1) the proving RED's assertion outside the test function, and
    (a2) the task went green with no src change."""
    kind, result, _red = (found or proofs(hist)).get(token, (None, {}, None))
    out = []
    if kind == "assertion" and "own" not in result:
        out.append("assertion (frame not recorded)")
    elif kind == "assertion" and not result.get("own"):
        out.append("assertion outside the test function ({})".format(result.get("inner") or result.get("at") or "-"))
    close = hist.last("close", ok=True)
    if close and not any(r["phase"] == "green" and r.get("src_changed") for r in hist.on if r["seq"] < close["seq"]):
        out.append("went green with no src change")
    return out


def weak_proof(kind, flags):
    """Weak: the kind ``not-implemented`` exactly, or (a1) or (a2); "then assertion" is not (P2c-1b item 8)."""
    return kind == "not-implemented" or any(not f.startswith("assertion (frame") for f in flags)


def _source(text, nodeid):
    """The source of a test function named by a node ID, from its file's text (empty when not found)."""
    import ast
    want = nodeid.partition("::")[2].split("[")[0].split("::")
    try:
        nodes = ast.parse(text or "").body
    except SyntaxError:
        return ""
    for part in want:
        node = next((n for n in nodes if getattr(n, "name", None) == part), None)
        if node is None:
            return ""
        nodes = getattr(node, "body", [])
    import textwrap
    return textwrap.dedent(ast.get_source_segment(text, node, padded=True) or "")  # methods too (P2c-1c item 10)


QUESTIONS = ("does the test check the `then` value, a value and not only a type or \"no error\"?",
             "which tests would a common mistake pass: off by one, a missing branch or validation, a constant "
             "return? Reject naming those scenarios.")


def approved_reruns(ctx):
    """(record, milestone) of every ok milestone rerun on HEAD's history that a counting approval binds."""
    return [(r, m) for m in sorted(getattr(ctx, "milestones", None) or {}) for r in records(ctx, m)
            if r.get("ok") and r["_on"] and approval(ctx, m, r)]


EMPTY = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git's empty tree


def _commits(ctx, new, old, merges=True):
    return (evidence.text(ctx.root, ["rev-list", "--reverse"] + ["--no-merges"] * (not merges) + [new] + [
        "^" + old] * (old != EMPTY)) or "").split()


def base(ctx, tasks, hists):
    """The package's counted-diff base (P2c-1b item 2): the newest approved milestone rerun that is an ancestor of
    the members' earliest first begin, else that begin."""
    firsts = [r["commit"] for r in (next((x for x in hists[t].on if x["phase"] == "begin" and x.get("ok")), None)
                                    for t in tasks) if r]
    begin = next((c for c in firsts if all(evidence.is_ancestor(ctx.root, c, b) for b in firsts)), None)
    if begin is None:  # never the rerun commit (P2c-1c item 6): their common ancestor, else the empty tree
        return ((evidence.text(ctx.root, ["merge-base", "--octopus"] + firsts) or "").strip() or EMPTY) if firsts \
            else None
    earlier = [r for r, _m in approved_reruns(ctx) if evidence.is_ancestor(ctx.root, r["commit"], begin)]
    return max(earlier, key=lambda r: r.get("time", 0))["commit"] if earlier else begin


def outside(ctx, old, new, hists, classifier):
    """(commit, counted files) of the commits from ``old`` to ``new`` in no task's window: from the first ok begin, and
    from every re-entry (a record carrying ``reopen``), to the next ok close (P2c-1c item 5). Merges are not listed:
    their content is in the counted diff."""
    inside, recorded = set(), set()
    for hist in hists.values():
        begin = None
        for run in hist.on:
            recorded.add(run["commit"])
            if run["phase"] == "begin" and run.get("ok") or run.get("reopen"):
                begin = begin or run["commit"]
            elif begin and run["phase"] == "close" and run.get("ok"):
                inside.update(_commits(ctx, run["commit"], begin))
                begin = None
        if begin:
            inside.update(_commits(ctx, hist.on[-1]["commit"], begin))
    patches = {_patch(ctx, c) for c in inside}  # a rewritten commit with the same trees stays inside (carried 5)
    found = []
    for commit in _commits(ctx, new, old, merges=False):
        files = [] if commit in inside or _patch(ctx, commit) in patches else classifier.counted(
            evidence.changed_files(ctx.root, commit + "^", commit, check=False) or [])
        if files:
            found.append((commit, files))
    head = evidence.head(ctx.root)
    return found, sorted(c for c in recorded if not evidence.is_ancestor(ctx.root, c, head))


def _patch(ctx, commit):
    """(parent tree, tree) of a commit: equal for a commit rewritten without a content change."""
    return tuple((evidence.text(ctx.root, ["rev-parse", "{}^{{tree}}".format(c)]) or "").strip() for c in (
        commit + "^", commit))


def unit_only(ledger, tasks):
    """The tasks' MUST requirements whose live scenarios are all ``unit`` layer (P2c-1b item 14)."""
    held = {s for t in ledger.of("task") for s in t.get("scenarios", [])}  # live scenarios only (P2c-1c item 10)
    return sorted({r for t in tasks for r in ledger.live_requirements(t) if (ledger.get("requirement", r) or {}).get(
        "priority") == "MUST" and all((sc.get("layer") or "unit") == "unit" for sc in ledger.of("scenario")
                                      if sc.get("requirement") == r and sc["id"] in held)})


def edges(ctx, current, tasks):
    """The dependency edges between members and to earlier milestones, each with the downstream task's integration
    or e2e scenarios as handoff candidates; an observation when no edge has one (PLAN v4.32; display only)."""
    out, covered = [], False
    for task in tasks:
        for up in [ctx.ledger.get("task", d) for d in task.get("depends_on", [])]:
            if not up:
                continue
            where = "" if name(up) == current else " (milestone {})".format(name(up))
            found = [ctx.ledger.get("scenario", s) for s in task.get("scenarios", [])]
            found = [sc for sc in found if sc and sc.get("layer") in ("integration", "e2e")]
            covered = covered or bool(found)
            out += ["- {}{} -> {}".format(up["id"], where, task["id"])] + ["  - {} ({}): {}".format(
                sc.get("token"), sc.get("layer"), one(sc.get("title"))) for sc in found] + [
                "  - no integration or e2e scenario"] * (not found)
    if out and not covered:
        out.append("- observation: no edge has an integration or e2e scenario; judge whether the connection is "
                   "tested")
    return out or ["- none"]


def environment(env):
    """"python 3.9.6, pytest 8.4.2" (P2c-1b item 12), or the junit runner command."""
    env = env if isinstance(env, dict) else {}
    if env.get("runner") == "junit":
        return "junit {}, command {}".format(env.get("executable") or "-",
                                             " ".join(env.get("command") or []) or "-")
    return "python {}, pytest {}".format(env.get("version") or "-", env.get("pytest") or "-")


def write_package(ctx, name, hists, rerun, now, rejection):
    """``.ordexa/local/review/<M>.md`` and ``.json`` (§1.2.4, §1.8), bound to the rerun, K and the open rejection."""
    from ordexa import plan
    from ordexa.build import RECORD_ONLY
    from ordexa.coach import REVIEW_DIR, _diff
    from ordexa.history import lost, open_rejection as task_rejection
    from ordexa.util import paths
    from ordexa.classes import TEST_SIDE
    tasks = [ctx.ledger.get("task", t) for t in members(ctx.ledger, name)]
    commit, classifier = rerun["commit"], Classifier(ctx)
    command = "ordexa review milestone {} --verdict approve|reject --channel chat --by fresh-session --quote " \
              "\"<their words>\"{}".format(name, answers(ctx.ledger, name))
    out = ["# Milestone review package: {}".format(name), "", "Rerun {} at {} ({}); L1（自验证，未独立重跑）".format(
        rerun["seq"], commit, environment(rerun.get("env"))), "", "Record: " + command, "", "## What to check", "",
        "- Does src hold placeholders, hard-coded answers, or mocks standing in for real behaviour?", ""]
    weak, rows, owned, tests, code = [], [], [], {}, []
    for task in tasks:
        hist = hists[task["id"]]
        found = proofs(hist)
        close = hist.last("close", ok=True) or {}
        own = close.get("review") not in (None, "none")
        dispose = (ctx.ledger.get("review", close.get("review")) or {}).get("dispose") or {} if own else {}
        code += ["- {} ({}): {}".format(e, task["id"], dispose.get(e) or "no disposition") for e in close.get(
            "hooks") or [] if not (e.startswith("hook:") and e[5:].rpartition("@")[0] in RECORD_ONLY)]
        counts = {}
        for token, (kind, _result, _red) in sorted(found.items()):
            counts[kind.split(" (")[0]] = counts.get(kind.split(" (")[0], 0) + 1
            nodeid = (rerun.get("inventory") or {}).get(token) or ""
            tests.setdefault(nodeid.partition("::")[0], None)
            flags = signals(hist, token, found)
            if weak_proof(kind, flags):
                text = evidence.text(ctx.root, ["show", "{}:{}".format(commit, nodeid.partition("::")[0])])
                weak += ["- {} ({}): {}".format(token, task["id"], "; ".join([kind] + flags)), "", "```python",
                         _source(text, nodeid), "```"]
            if not own:
                owned += ["- {} ({}): {}".format(token, task["id"], q) for q in QUESTIONS]
        rows.append("| {} | {} | {} | {} | {} |".format(task["id"], one(task["outcome"]), ctx.ledger.risk(task)[0],
                                                         close.get("review") or "none", ", ".join(
                                                             "{} {}".format(k, v) for k, v in sorted(counts.items()))))
    start = base(ctx, [t["id"] for t in tasks], hists) or commit
    counted = classifier.counted(evidence.changed_files(ctx.root, start, commit))
    away, rewritten = outside(ctx, start, commit, hists, classifier)
    scope = {p: t["id"] for t in ctx.ledger.of("task") if hists[t["id"]].state == "DONE" for p in t["write_scope"]}
    gone = [p for p in counted if classifier.of(p) in TEST_SIDE and lost(ctx, start, commit, p)]
    unit = unit_only(ctx.ledger, tasks)
    out += ["- MUST requirements whose scenarios are all `unit` layer (each module right, the whole flow wrong?): "
            + (", ".join(unit) or "none"), ""]
    out += ["### Weak RED proofs", "", "Check: would this test fail on a wrong implementation of its scenario?",
            ""] + (weak or ["- none"])
    out += ["", "### Members without their own review", ""] + (owned or ["- none"])
    out += ["", "### New result-changing code (approving counts as having seen it)", ""] + [
        "- " + c for c in rerun.get("new_code") or []] + ["- none"] * (not rerun.get("new_code"))
    out += ["", "### Result-changing code on the members' closes, with the task review's disposition", ""] + (
        code or ["- none"])
    out += ["", "### Accepted tests changed outside an amendment", ""] + ["- E17 key " + k for k in rerun.get(
        "e17") or []] + ["- none"] * (not rerun.get("e17"))
    out += ["", "### Counted change outside any task", ""] + ["- {}: {}".format(c[:12], ", ".join(
        f + next((" ({}'s write scope, outside an amendment)".format(t) for p, t in sorted(scope.items()) if in_scope(
            f, [p])), "") for f in files)) for c, files in away] + ["- none"] * (not away) + [
        "- History was rewritten after the tasks recorded their runs: {} recorded commit(s) are not on HEAD's history; "
        "commits with the same trees count as the tasks' own".format(len(rewritten))] * bool(rewritten)
    out += ["", "### Untokenized test code lost since the milestone base", ""] + ["- " + g for g in gone] + [
        "- none"] * (not gone)
    out += ["", "### Listed, not run or not collected", ""] + ["- {}: {}".format(k, v) for k, v in sorted((
        rerun.get("listed") or {}).items())] + ["- none"] * (not rerun.get("listed"))
    out += ["", "### Replans", ""] + ["- {}: {}".format(t["id"], one(t["replan"])) for t in tasks if t.get(
        "replan")] + ["- none"] * (not any(t.get("replan") for t in tasks))
    out += ["", "### Handoff candidates (dependency edges)", ""] + edges(ctx, name, tasks)
    out += ["", "## Members", "", "| Task | Outcome | Risk | Own review | Proofs |", "|---|---|---|---|---|"] + rows
    out += ["", "## Counted diff from the milestone base {}".format(start[:12]), "", "```diff",
            _diff(ctx, start, commit, counted), "```"]
    for path in sorted(p for p in tests if p):
        out += ["", "## Test file {} at {}".format(path, commit[:12]), "", "```python", evidence.text(
            ctx.root, ["show", "{}:{}".format(commit, path)]) or "", "```"]
    for task in tasks:
        out += ["", "## {} {}".format(task["id"], one(task["outcome"])), ""] + plan.requirement_groups(ctx, task)
        out += ["- {}: {}".format(t, "; ".join([k] + signals(hists[task["id"]], t))) for t, (k, _r, _x) in sorted(
            proofs(hists[task["id"]]).items())]
        if task.get("replan"):
            out += ["", "Replanning: " + one(task["replan"])]
        rejected = task_rejection(ctx, task["id"])
        out += ["Open task rejection: {}".format(rejected["id"])] if rejected else []
    previous = [r for r in records(ctx, name) if r.get("ok") and r["seq"] < rerun["seq"]]
    since = set((previous[-1] if previous else {}).get("amendments") or [])
    out += ["", "## Amendments since the previous green rerun", ""] + [
        "- {}: {} (candidates: {})".format(a["id"], one(a["reason"]), ", ".join(a.get("candidates") or []) or "-")
        for a in ctx.ledger.of("amendment") if a["id"] not in since] + [
        "- STALE: {} {}".format(t["id"], "; ".join(hists[t["id"]].stale_why)) for t in tasks if hists[
            t["id"]].stale_why]
    failed = [r for r in records(ctx, name) if not r.get("ok")]
    out += ["", "## Earlier failed reruns of {}".format(name), ""] + ["- {} at {}: {} ({})".format(
        r["seq"], r["commit"][:12], ", ".join(sorted(r.get("failing") or {})) or "-", r.get("env")) for r in
        failed] + ["- none"] * (not failed)
    out += ["", "## Open rejection", ""] + (["“{}” ({})".format(rejection.get("quote"), rejection["id"])]
                                            if rejection else ["none"])
    rel = "{}/{}.md".format(REVIEW_DIR, name)
    paths.write_text(ctx.root, rel, "\n".join(out) + "\n")
    paths.write_text(ctx.root, rel[:-3] + ".json", canonical({"rerun": {
        "seq": rerun["seq"], "commit": commit, "members": (rerun.get("key") or {}).get("members"), "closes": {
            t: (rerun.get("key") or {}).get("closes", {}).get(t) for t in (rerun.get("key") or {}).get(
                "members", [])}}, "key": now, "rejection": (rejection or {}).get("id")}) + "\n")
    return rel


def one(text):
    return " ".join(str(text or "").split())
