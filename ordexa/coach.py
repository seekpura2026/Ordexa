"""``next`` while building (§5.5.3) and the review package (D-11, E3).

``next`` reads the task's history and HEAD and names the one step to take: rework paths after GREEN, the three
E23 paths, the counterexample-branch warning, and the review step with its package and command.
"""
import json
import re
import shlex

from ordexa import coord, evidence, history, plan
from ordexa.build import LEVEL, against_diff, amend_line, drifted, e17_keys, expected, looks_like_test, \
    missing_details, pair_line, red_owed, restore, withdraw_line
from ordexa.classes import TEST_SIDE, in_scope
from ordexa.ledger import ALL, AMEND_LINE, effective_repeat, holds, one_line
from ordexa.history import IN_PROGRESS, all_histories, approval, begin_scenarios, flaky, last_close, \
    observations, open_rejection, rejection_reviews, triggers
from ordexa.util import paths

REVIEW_DIR = ".ordexa/local/review"
WIDEN = "{} with {{\"id\":\"{}\",\"write_scope\":[...]}}"
WIDEN_THEN = "ordexa add --from {}, then ordexa plan, then ordexa run green".format(coord.BATCH)


def next_action(ctx):
    """``next`` once PLANNED: the one step of the construction loop to take now."""
    act = coord.action
    hists = all_histories(ctx)
    tasks = plan.topo_order(ctx.ledger)
    statuses = history.statuses(ctx, hists)
    label = "BUILDING" if any(h.records for h in hists.values()) else "PLANNED"
    done = sum(1 for t in tasks if hists[t["id"]].state == "DONE")
    ready = [t for t in tasks if hists[t["id"]].state == "REOPENED" and statuses[t["id"]][0] == "TODO" and all(
        hists[d].state == "DONE" for d in t.get("depends_on", []) if d in hists)]  # REOPENED first (P2b-1 §3.12)
    ready += [t for t in tasks if hists[t["id"]].state == "TODO" and statuses[t["id"]][0] == "TODO"
              and all(hists[d].state == "DONE" for d in t.get("depends_on", []) if d in hists)]
    counts = "{} task(s): {} DONE, {}.".format(len(tasks), done, coord.summary(
        ctx.ledger, {t for t, h in hists.items() if h.state == "DONE"}))
    first = "First ready task: {} (plan/tasks/{}.md)".format(ready[0]["id"], ready[0]["id"]) if ready else \
        "No task is ready: answer the OPEN items or propose assumptions (ordexa verify lists O04)."
    if not evidence.is_repo(ctx.root):
        return act(label, "Planning is complete. Building needs git: commit the project first.", "nothing",
                   "git init, then git add -A and git commit", "build", [counts, first])
    current = [t for t in tasks if hists[t["id"]].state in IN_PROGRESS]
    held = holds(ctx.ledger)
    waiting_on = [t for t in ready if t["id"] in held]
    ready = [t for t in ready if t["id"] not in held]

    def wait(hold):
        stops = [] if hold.get("task") is None or not current else [
            "{} is in progress, so the whole project stops (one task at a time) until the hold is released.".format(
                hold["task"])]
        return act("HOLD", "{} is on HOLD by {}: “{}”.".format(hold.get("task") or "The project", hold["id"], one_line(
            hold["quote"])), "nothing", "wait for the owner: a "
                   "process decision with corrects {} and hold false releases it".format(hold["id"]), "open",
                   [counts] + stops)
    if ALL in held or current and current[0]["id"] in held:
        fix = None if ALL in held else blocked_step(ctx, current[0], label, [counts], waits=False)
        return fix or wait(held.get(ALL) or held[current[0]["id"]])
    counts += "".join(" {} is on HOLD (“{}”).".format(t["id"], one_line(held[t["id"]]["quote"])) for t in waiting_on)
    if current:
        return in_progress(ctx, current[0], hists[current[0]["id"]], label)
    amend = "ordexa amend propose --from {}, then ordexa amend apply".format(coord.BATCH)
    drift = drifted(ctx, hists)
    if drift:  # E19(a) (P2b-1 §3.12 step 14)
        first = sorted(drift)[0]
        return act(label, "{} is DONE but its basis changed outside an amendment ({}).".format(first, ", ".join(
            drift[first])), "{} with only {}".format(coord.BATCH, AMEND_LINE), amend, "amend", [counts])
    from ordexa import milestone
    demo = milestone.demo_closed(ctx, hists)
    if demo:  # a DEMO close never counts under DELIVERY (P2c-2c item 1)
        return act(label, "{} closed under DEMO only: reopen with an amendment so it closes under DELIVERY.".format(
            ", ".join(demo)), "{} with only {}".format(coord.BATCH, json.dumps(
                {"kind": "amendment", "reason": "closed under DEMO only", "reopen": demo}, ensure_ascii=False,
                separators=(",", ":"))), amend, "amend", [counts])
    for task in [t for t in tasks if hists[t["id"]].state == "DONE" and open_rejection(ctx, t["id"])]:  # §3.11
        rejection = open_rejection(ctx, task["id"])
        quote = one_line(rejection.get("quote", ""))
        return act(label, "{} is DONE but {} rejected it (“{}”): reopen it with an amendment.".format(
            task["id"], rejection["id"], quote), "{} with only {}".format(coord.BATCH, json.dumps(
                {"kind": "amendment", "reason": "{}: {}".format(rejection["id"], quote), "reopen": [task["id"]]},
                ensure_ascii=False, separators=(",", ":"))), amend, "amend", [counts])
    from ordexa import milestone
    if not any(hists[t["id"]].state == "REOPENED" for t in tasks):  # 15r, then 15a: READY milestones (P2c-1 §1.10)
        for name in milestone.names(ctx.ledger):
            sub, detail = milestone.state(ctx, name, hists)
            if sub.startswith("R."):
                return milestone_step(ctx, name, sub, detail, hists, label, [counts])
    if done == len(tasks):  # 16
        base = milestone.delivery(ctx, hists, l2=False)
        status = milestone.delivery(ctx, hists)
        from ordexa.verifier import builder
        l2 = builder.status(ctx, hists) if builder.active(ctx) else None
        l2_pass = False
        if not milestone.finished(base):
            name = milestone.deliverable(ctx, hists)[1] or milestone.names(ctx.ledger)[0]
            now = milestone.key(ctx, name, hists)
            ok, last = milestone.newest(ctx, name, ok=True), milestone.newest(ctx, name)
            sub = "R.fail" if last and not last.get("ok") and milestone.same(last.get("key"), now) else \
                "R.unrev" if ok and milestone.same(ok.get("key"), now) and not milestone.approval(ctx, name, ok) \
                else "R.norun"  # a failed re-close is R.fail; State is not DONE while a rerun is owed (carried 8)
            return milestone_step(ctx, name, sub, last if sub == "R.fail" else ok, hists, "BUILDING", [
                counts, "The delivery is not current: " + base])
        if l2 and l2.get("state") == "ok" and l2.get("mode") == "verified":
            dv = l2.get("delivery") or {}
            verdict = dv.get("verdict")
            if verdict != "pass":
                from ordexa import deliver as deliver_mod
                report = builder.report_lines(l2)
                tokens = builder.delivery_tokens(dv)
                details = "; ".join(dv.get("details") or [])
                if verdict == "fail":
                    do = "L2 failed" + (": tokens " + ", ".join(tokens) if tokens else "")
                    if details:
                        do += " (" + details + ")"
                    return act("DONE", do + "; the delivery is not independently verified.", "nothing",
                               "wait for the owner: fix the code with an amendment, or ask the owner about the "
                               "verifier", "delivery", [counts, status] + report)
                stale = deliver_mod.stale(ctx, hists)
                if stale:
                    return step(ctx, "DONE", "The delivery waits for the L2 verifier; write the delivery documents "
                               "({}).".format(", ".join(stale)), "ordexa handoff", "delivery", [counts, status] +
                               report)
                requested = builder.maybe_request_suite(ctx, hists) if not getattr(
                    ctx, "read_only", False) else None
                if requested and requested.get("requested"):
                    do = "L2 pending: the delivery is current; L2 suite requested (queue position {}).".format(
                        requested.get("position"))
                    return act("DONE", do, "nothing", "wait for the verifier; ordexa verify shows the L2 state",
                               "delivery", [counts, status] + report)
                if dv.get("error"):
                    return act("DONE", "L2 error: {}; the owner looks.".format(dv["error"]), "nothing",
                               "wait for the owner; ordexa verify shows the L2 state", "delivery",
                               [counts, status] + report)
                return act("DONE", "L2 pending: the delivery is current; waiting for the verifier.", "nothing",
                           "wait for the verifier; ordexa verify shows the L2 state", "delivery",
                           [counts, status] + report)
            l2_pass = True
        from ordexa import deliver  # 16.2 and 16.3 (P2c-2 §2.8), through step(): documents are committed first
        stale = deliver.stale(ctx, hists)
        if stale:
            return step(ctx, "DONE", "Everything is done; write the delivery documents ({}).".format(", ".join(
                stale)), "ordexa handoff",
                        "delivery", [counts, status])
        if deliver.demo(ctx):
            return step(ctx, "DONE", "Everything is done (DEMO: no delivery claim).", "ordexa next" if evidence.dirty(
                ctx.root) else "nothing", "delivery", [counts])
        unpushed = deliver.unpushed(ctx.root)  # the Then is the fix when a remote lacks the refspecs (P2d-0 item 7)
        if l2_pass:
            done_text = "Everything is done: DELIVERABLE at L2 (independent rerun) (plan/DELIVERY.md and HANDOFF.md " \
                        "are current)."
        elif l2 and l2.get("state") == "failed":
            done_text = "Everything is done: DELIVERABLE at L1 (self-verified); L2 unavailable: {} (plan/DELIVERY.md " \
                        "and HANDOFF.md are current).".format(l2.get("reason"))
        elif l2 and l2.get("mode") != "verified":
            done_text = "Everything is done: DELIVERABLE at L1 (self-verified); L2 unverified ({}), not counted as " \
                        "L2 (plan/DELIVERY.md and HANDOFF.md are current).".format(l2.get("reason"))
        else:
            done_text = "Everything is done: DELIVERABLE (plan/DELIVERY.md and HANDOFF.md are current)."
        return step(ctx, "DONE", done_text,
                    "ordexa next" if evidence.dirty(ctx.root) else "ordexa init, then git push" if unpushed
                    else "nothing (ordexa verify shows the observations)", "delivery", [
                        counts, status, "To ship it: ordexa handoff --export <folder> (ordexa help delivery)"] +
                    deliver.unpushed(ctx.root))
    from ordexa.build import changed_accepted, reopen_line
    changed = changed_accepted(ctx, hists)
    if changed:  # an accepted test changed outside an amendment: its owner reopens first (P2d-0 item 6)
        path = sorted(changed)[0]
        return act(label, "{}'s accepted test {} changed outside an amendment: reopen {} with an amendment.".format(
            ", ".join(changed[path]), path, ", ".join(changed[path])), "{} with only {}".format(
                coord.BATCH, reopen_line(changed[path], "accepted test {} changed outside an amendment".format(path))),
            amend, "amend", [counts])
    candidates = ready or [t for t in tasks if hists[t["id"]].state in ("TODO", "REOPENED")]
    for waits in (False, True):  # steps the agent can take come before waits (O2, H2-10)
        for task in candidates:
            blocked = blocked_step(ctx, task, label, [counts], waits)
            if blocked:
                return blocked
        if waiting_on and not ready:
            return wait(held[waiting_on[0]["id"]])
    if not ready:
        return act(label, counts, coord.BATCH + " (answers, assumptions)", "ordexa verify (O04/O06 say why)", "open",
                   [first])
    task = ready[0]
    lacking = missing_details(ctx, task)
    if lacking:
        return act(label, "{} is next; add given/when/then to {}.".format(task["id"], ", ".join(lacking)),
                   coord.BATCH + ' with {"id":"SC-…","given":"…","when":"…","then":"…"} per scenario',
                   "ordexa add --from {}, then ordexa plan".format(coord.BATCH), "build", [counts])
    again = hists[task["id"]].reopened
    return step(ctx, label, "Begin {}{}: {}".format(task["id"], " again" if again else "", "reopened ({})".format(
        "; ".join(again)) if again else task["outcome"]), "ordexa begin " + task["id"], "build", [
            counts, "Card: plan/tasks/{}.md".format(task["id"])])


def blocked_step(ctx, task, label, details, waits=True):
    """``next`` for a task that cannot move, by cause (§5.5.2): steps the agent can take first (withdraw a task with
    no live scenario, fix a withdrawn dependency, replan a stale basis), then a blocking item (a designed wait, only
    with ``waits``). A hold or an open item on the task is named beside the step (N12, O2). None: not blocked."""
    act, ident, batch = coord.action, task["id"], "ordexa add --from {}, then ordexa plan".format(coord.BATCH)
    items, hold = coord.blocking_items(ctx.ledger, task), holds(ctx.ledger).get(ident)
    notes = details + ["{} is on HOLD by {} (“{}”).".format(ident, hold["id"], one_line(hold.get("quote"))) for _ in [
        hold] if hold] + ["{} is also blocked by {}: “{}”.".format(ident, i["id"], i["text"]) for i in items[:1]]
    if not expected(ctx, task) and not hold:
        return act(label, "{} has no live scenario (all retired); withdraw it.".format(ident), "{} with {}".format(
            coord.BATCH, withdraw_line(ctx, task)), batch, "plan", notes)
    gone = coord.withdrawn_dependencies(ctx.ledger, task)
    if gone:
        after, frontier = set(), [ident]  # never itself or a task that depends on it (N06)
        while frontier:
            x = frontier.pop()
            frontier += [t["id"] for t in ctx.ledger.of("task") if x in t.get("depends_on", [])
                         and t["id"] not in after]
            after |= {t["id"] for t in ctx.ledger.of("task") if x in t.get("depends_on", [])}
        deps = [d for d in task.get("depends_on", []) if d not in {g["id"] for g in gone}]
        deps += [s for g in gone for s in ctx.ledger.successors(g) if s != ident and s not in after]
        line = json.dumps({"id": ident, "depends_on": deps}, separators=(",", ":"))
        return act(label, "{} depends on withdrawn {}.".format(ident, ", ".join(g["id"] for g in gone)),
                   "{} with {}".format(coord.BATCH, line), batch, "plan", notes)
    if ctx.ledger.stale(task):
        named = ctx.ledger.named(task, ctx.ledger.stale(task))
        return act(label, "{} needs replan: its basis changed ({}).".format(ident, ", ".join(named)),
                   "{} with {{\"id\":\"{}\",\"replan\":\"<what changed, or why nothing needs to>\"}}".format(
                       coord.BATCH, ident), batch, "plan", notes)
    if items and waits:
        return act(label, "{} is blocked by {}: “{}”. The owner answers it, or an assumption the owner confirms "
                   "covers it.".format(ident, items[0]["id"], items[0]["text"]), "nothing", "wait for the owner, "
                   "then record the answer (ordexa help open)", "open", details)
    return None


def milestone_step(ctx, name, sub, detail, hists, label, details):
    """``next`` for a READY milestone (P2c-1 §1.10): R.fail, R.rej, R.norun or R.unrev."""
    from ordexa import milestone
    act, close = coord.action, "ordexa close " + name
    amend = "ordexa amend propose --from {}, then ordexa amend apply".format(coord.BATCH)
    rejection = milestone.open_rejection(ctx.ledger, name)
    review = "ordexa review milestone {} --verdict approve|reject --channel chat --by fresh-session --quote " \
             "\"<their words>\"{}".format(name, milestone.answers(ctx.ledger, name))
    if sub == "R.rej" and detail is None:
        return step(ctx, label, "Rerun {}: every collected test.".format(name), close, "milestone", details + [
            "{} rejected it: after the rerun, rework or have it reviewed again.".format(rejection["id"])])
    if sub in ("R.rej", "R.unrev") and evidence.dirty(ctx.root):
        return step(ctx, label, "", "ordexa next", "milestone", details)
    if sub == "R.rej":
        milestone.write_package(ctx, name, hists, detail, milestone.key(ctx, name, hists), rejection)
        closes = {t: hists[t].last("close", ok=True) for t in milestone.members(ctx.ledger, name)}
        last = max(closes, key=lambda t: (closes[t].get("time", 0), int(evidence.text(ctx.root, [
            "rev-list", "--count", closes[t]["commit"]]) or 0)))  # the last close by time (P2c-1b item 9)
        line = {"kind": "amendment", "reason": rejection["id"], "reopen": [last]}
        return act(label, "{} rejected {} (“{}”): rework, or have it reviewed again.".format(
            rejection["id"], name, one_line(rejection.get("quote", ""))), _amendment(ctx, line), amend, "milestone",
            details + [
            "Members: " + ", ".join(milestone.members(ctx.ledger, name)),
            "Change reopen to the tasks the review names.",
            "Or, if the review names something outside the tasks (docs, config): fix it, commit, {}, then approve "
            "with --answers {}.".format(close, rejection["id"]),
            "If nothing needs to change: " + review.replace("approve|reject", "approve"),
            "Package: {}/{}.md".format(REVIEW_DIR, name)])
    if sub == "R.unrev":
        milestone.write_package(ctx, name, hists, detail, milestone.key(ctx, name, hists), rejection)
        return act(label, "{} was rerun green: have it reviewed (package {}/{}.md).".format(name, REVIEW_DIR, name),
                   "nothing", review, "milestone", details + ["Record the reviewer's words verbatim."])
    if sub == "R.norun":
        return step(ctx, label, "Rerun {}: every collected test.".format(name), close, "milestone", details)
    return _milestone_failed(ctx, name, detail, label, details, close, amend)


def _milestone_failed(ctx, name, record, label, details, close, amend):
    """R.fail: the step from the failed record, the first branch that applies (P2c-1 §1.10, C2, C3; P2c-1b items
    4 and 5). Every failure is routed by where it comes from (P2c-1c item 1): code in a DONE task's write scope or
    that task's test reopens it; code in no task (a shared helper, a conftest, a package ``__init__``, config) is
    fixed and the milestone closed again; tokens that did not run because of it are consequences."""
    from ordexa.build import failure_detail, inventory_reason
    act, failing, partial = coord.action, record.get("failing") or {}, set(record.get("partial") or [])
    origins = record.get("origins") or {}
    owner = {k: (origins.get(k) or {"owner": o}).get("owner") for k, o in failing.items()}
    details = details + ["{}: {}".format(k, failure_detail((record.get("results") or {}).get(k) or {}, False))
                         for k in sorted(failing)]
    if record.get("foreign_modules"):
        return act(label, "{}: the rerun loaded {} from outside the checkout; fix the test config.".format(
            name, ", ".join(record["foreign_modules"])), "the config fix, committed", close, "evidence", details)
    for key, write in (("unsupported", "the files themselves, committed"),
                       ("uncommitted", "those files committed (git add -f if git-ignored)")):
        if record.get(key):
            return act(label, "{}: the rerun could not use {}.".format(name, ", ".join(record[key])), write, close,
                       "evidence", details)
    absent = record.get("absent") or {}
    if absent:
        path = sorted(absent.values())[0]
        return act(label, "{} exists only in the working tree (uncommitted or git-ignored): commit it (git add -f) "
                   "or have the test create it.".format(path), "the file committed, or the test fixed", close,
                   "milestone", details)
    shared = sorted(k for k in failing if k not in partial and not owner[k] and (
        k in (record.get("collection") or {}) or (origins.get(k) or {}).get("place", k).split(":")[0] != k.partition(
            "::")[0] or not ((record.get("results") or {}).get(k) or {}).get("runs")))
    if shared:  # code in no task: fix it there, never a reopen (P2c-1c item 1)
        where = origins.get(shared[0]) or {"place": shared[0], "first": ""}
        return act(label, "Fix {} ({}), commit, {}.".format(where["place"], where["first"].partition(":")[0] or
                                                           "ERROR", close), "the fix, committed", close, "milestone",
                   details)
    missing = {t: m for t, m in (record.get("missing") or {}).items() if not (
        record.get("collection") and isinstance(m, dict) and m.get("why") == "run time")}  # consequences
    if missing:
        first = sorted(missing)[0]
        entry = missing[first] if isinstance(missing[first], dict) else {"owner": missing[first], "why": "no test"}
        return act(label, "{}: {} ({}): {}.".format(name, first, entry["owner"], inventory_reason(first, entry)),
                   "the test file, committed", close, "tokens", details + [
                       "Also: {} ({})".format(t, inventory_reason(t, m)) for t, m in sorted(missing.items())[1:]
                       if isinstance(m, dict)])
    reopen = sorted(k for k in failing if k not in partial and owner[k])
    if reopen:
        line = {"kind": "amendment", "reason": "{} rerun failed: {}".format(name, ", ".join(reopen)),
                "reopen": sorted({owner[k] for k in reopen})}
        return act(label, "{}: the rerun failed on {}: reopen the tasks that own them.".format(name, ", ".join(
            "{} ({})".format(k, owner[k]) for k in reopen)), _amendment(ctx, line), amend, "milestone", details)
    untokenized = sorted(k for k in failing if k not in partial)
    if untokenized:
        files = {k.partition("::")[0] for k in untokenized}
        guess = sorted({sc_owner for sc_owner, node in _token_files(ctx, record) if node in files} | {
            t["id"] for t in ctx.ledger.of("task") if t["id"] in (record.get("done") or []) for p in t[
                "write_scope"] if p.endswith(".py") and any(re.search(
                r"\b{}\b".format(re.escape(p[4 * p.startswith("src/"):-3].replace("/", "."))), evidence.text(
                    ctx.root, ["show", "HEAD:" + f]) or "") for f in files)})  # the DONE code it imports (carried 6)
        line = {"kind": "amendment", "reason": "{} rerun failed: {}".format(name, untokenized[0]), "reopen": guess}
        return act(label, "Fix {} (the code or the test), commit, then {}.".format(", ".join(untokenized), close),
                   "the fix, committed", close, "milestone", details + [
                       "If the fix is in a DONE task's write scope ({}), reopen it with the amendment instead: {}; "
                       "only a change to the test or to files outside the tasks is fixed directly".format(
                           ", ".join(guess), json.dumps(line, separators=(",", ":")))] * bool(guess))
    if partial:
        return act(label, "{} passes alone or only sometimes: a test that runs before it may leave state behind, or "
                   "the test is flaky: fix it (the test or the code), commit, {}.".format(", ".join(sorted(
                       partial)), close), "the fix, committed", close, "milestone", details)
    return act(label, "{}: the rerun failed with no failing test: it may be the environment.".format(name),
               "nothing", "ordexa doctor, then " + close, "evidence", details)


def _amendment(ctx, line):
    """The Write of a printed amendment line, checked against ``amend propose`` first (P2c-1 §1.10)."""
    refused = coord.refusals(ctx, [line], True)
    text = "{} with only {}".format(coord.BATCH, json.dumps(line, ensure_ascii=False, separators=(",", ":")))
    return text if not refused else text + " (amend propose would refuse it: {}; the owner decides)".format(
        "; ".join(sorted(set(refused.values()))))


def _token_files(ctx, record):
    """(task, test file) for every DONE token the rerun ran."""
    owner = {sc["token"]: t["id"] for t in ctx.ledger.of("task") for sc in (ctx.ledger.get("scenario", s) for s in
                                                                           t.get("scenarios", [])) if sc}
    return [(owner[t], n.partition("::")[0]) for t, n in (record.get("inventory") or {}).items() if t in owner]


def step(ctx, label, do, then, topic, details):
    """An action for begin/submit/close, preceded by a commit when anything is uncommitted (E12)."""
    pending = evidence.dirty(ctx.root)
    if pending:
        shown = ", ".join(pending[:3]) + (" …" if len(pending) > 3 else "")
        return coord.action(label, "Commit everything first (E12), then: " + then, "nothing",
                            "git add -A, git commit -m ledger, then " + then, "build",
                            details + ["Uncommitted: " + shown])
    return coord.action(label, do, "nothing", then, topic, details)


def _regression(ctx, task, hist, record, label, details):
    """The E23 paths (§5.5.3 close 4): this task's tokens, another DONE task's tokens, a lost token, or the
    environment."""
    act, failing, missing = coord.action, record.get("failing") or {}, record.get("missing") or {}
    if missing:
        names = ", ".join("{} ({})".format(t, o) for t, o in sorted(missing.items()))
        return act(label, "close found no test for {}: restore the token in its test file.".format(names),
                   "the test file with the token restored (a test change on this task if it is a DONE test)",
                   "ordexa run red, then ordexa run green, submit and close", "tokens", details)
    own = sorted(t for t, owner in failing.items() if owner == task["id"])
    foreign = sorted("{} ({})".format(t, owner) for t, owner in failing.items() if owner != task["id"])
    if own:
        return act(label, "close failed on this task's own tests {}: fix and rerun.".format(", ".join(own)),
                   "the fix: src in the write scope, or the tests", "ordexa run green (src fix) or ordexa run red "
                   "(test fix), then submit and close", "rework", details + [
                       "If they fail only sometimes (flaky), close needs a review first: ordexa close {} "
                       "lists the triggers (复跑先败后过).".format(task["id"])])
    red, classifier = hist.last("red", ok=True), hist.classifier()
    tests = [p for p in classifier.counted(evidence.changed_files(ctx.root, red["commit"], evidence.head(
        ctx.root)) if red else []) if classifier.of(p) in TEST_SIDE]
    if foreign and tests:  # the fix is on the test side (H2-04)
        return act(label, "close broke DONE tests {}; the test-side fix is committed: run RED (a cross-task fix, needs "
                   "a review).".format(", ".join(foreign)), "nothing", "ordexa run red", "rework", details)
    if foreign and all(in_scope(p, task["write_scope"]) for o in set(failing.values()) - {task["id"]}
                       for p in (ctx.ledger.get("task", o) or {}).get("write_scope", ["?"])):
        return act(label, "close broke DONE tests {}: a cross-task fix inside this write scope (needs a review)."
                   .format(", ".join(foreign)), "the fix, committed", "ordexa run green", "rework", details)
    if foreign:
        return act(label, "close broke DONE tests {}: a cross-task fix, done here (needs a review).".format(
            ", ".join(foreign)), ("widen {}'s write_scope to the files involved (" + WIDEN + "), fix them").format(
                task["id"], coord.BATCH, task["id"]), WIDEN_THEN, "rework",
            details + ["If nothing in the code explains it, it may be the environment: run ordexa doctor."] + [
                "Or reopen {} with an amendment ({}).".format(o, amend_line({"reopen": [o]})) for o in sorted(
                    set(failing.values()) - {task["id"]})][:1])
    return act(label, "close failed although no test failed: it may be the environment.", "nothing",
               "ordexa doctor, then ordexa close " + task["id"], "evidence", details)


def in_progress(ctx, task, hist, label):
    """``next`` for the task in progress."""
    act, ident = coord.action, task["id"]
    head = evidence.head(ctx.root)
    classifier = hist.classifier()
    details = ["Card: plan/tasks/{}.md (scenarios, write scope)".format(ident)]
    hists = all_histories(ctx)  # design §3.12 step 13: details only
    details += ["{} is DONE but its basis changed outside an amendment ({}): after this task, ordexa next gives its "
                "amendment line.".format(t, ", ".join(k)) for t, k in sorted(drifted(ctx, hists).items())][:1]
    up = history.reopened_upstream(ctx.ledger, hists, task)
    if up and hist.last() and not hist.last().get("ok"):
        details.append("It depends on REOPENED {}: widen the write scope, or withdraw this task.".format(
            ", ".join(up)))
    blocked = blocked_step(ctx, task, label, details)
    if blocked:
        return blocked
    begin, last = hist.begin, hist.last()
    here, latest = evidence.branch(ctx.root), hist.records[-1] if hist.records else {}
    there = latest.get("branch", (begin or {}).get("branch"))
    if latest and here != there and not any(r.get("branch", "?") == here for r in hist.records):
        diff = classifier.counted(evidence.changed_files(ctx.root, latest["commit"], head, check=False) or [])
        if diff and all(classifier.of(p) == "src" and in_scope(p, task["write_scope"]) for p in diff):
            details.append("If this is a counterexample: git switch {}, then ordexa run red --against {}. If this is "
                           "a working branch: the step above.".format(there, head[:12]))
    remembered = {s for m in hist.markers for s in m.get("off", [])}
    for seen, text in ((True, "Runs off HEAD's history are ignored and need a review: "), (False, (
            "If you run run/submit/close now, these runs are off HEAD's history and need a review (git merge their "
            "branch first to avoid that): "))):
        runs = [r for r in hist.off_seen() if (r["seq"] in remembered) == seen]
        if runs:
            details.append(text + ", ".join("{} {}".format(r["phase"], r["commit"][:12]) for r in runs))
    if last and not last.get("ok"):
        codes = last.get("findings") or ["S03"]
        details.append("Last {} failed: {} (ordexa help {})".format(last["phase"], ", ".join(codes), codes[0]))
        if last["phase"] == "close" and "E16" not in codes:
            return _regression(ctx, task, hist, last, label, details)
        details += ["The checkout has no .git: P1 does not run tests that need git metadata (ordexa help evidence)."
                    for r in (last.get("results") or {}).values() if "not a git repository" in (
                        r.get("message") or "") or ("git" in (r.get("message") or "") and "128" in (
                            r.get("message") or ""))][:1]
    files = classifier.counted(evidence.changed_files(ctx.root, last["commit"], head)) if last else []
    if last and not last.get("ok") and last.get("foreign_modules") and not files:
        return act(label, "{}: {} loaded {} from outside the checkout; fix the test config (e.g. pythonpath).".format(
            ident, last["phase"], ", ".join(last["foreign_modules"])), "the config fix, committed", "ordexa run red",
            "evidence", details)
    for key, do, write in (
            ("unsupported", "P1 cannot check out {} (ordexa help evidence)", "the files themselves, committed (vendor "
             "a submodule's code, replace a symlink that leaves the repository with the data)"),
            ("uncommitted", "{} exist only in the working tree; runs use committed files only", "those files "
             "committed (git add -f if git-ignored; widen the write scope first if they are src outside it), or a "
             "committed conftest that generates them")):
        if last and not last.get("ok") and last.get(key) and not files:
            return act(label, "{}: {}.".format(ident, do.format(", ".join(last[key]))), write,
                       "ordexa run red (test side) or ordexa run green (src)", "evidence", details)
    last_red = hist.last("red", ok=True)
    since_red = classifier.counted(evidence.changed_files(ctx.root, last_red["commit"], head)) \
        if last_red and files else files
    tests = [p for p in since_red if classifier.of(p) in TEST_SIDE]
    srcs = [p for p in files if classifier.of(p) == "src"]
    owed = red_owed(hist)  # a RED is owed after re-entry: red first (P2b-1 §3.6)
    if srcs and (tests or not last_red):  # src alone after a re-entry goes to run green (W3)
        park, base = (tests, last_red["commit"]) if last_red and not owed else (srcs, last["commit"])
        first, then = ("green", "red") if last_red and not owed else ("red", "green")
        steps = [restore(base, park), "git commit -m 'park changes'", "ordexa run " + first,
                 "git revert --no-edit HEAD", "ordexa run " + then]
        misfiled = [p for p in park if looks_like_test(p) and classifier.of(p) == "src"]
        if misfiled:
            return act(label, "{}: {} look like tests but count as src under the classes recorded at begin."
                       .format(ident, ", ".join(misfiled)), "nothing", "move them under "
                       "tests/ (commit), or fix the classes with ordexa init --classes before the next task",
                       "tokens", details)
        if not tests:
            steps = steps[:2] + ["ordexa next"]
            details.append("After RED passes, bring the src back (git revert --no-edit <park commit>), then run green.")
        return act(label, "HEAD has src changes that RED cannot take: park them, run {}, then bring them back."
                   .format(first), "nothing", steps[0] + ", then the $ lines", "rework",
                   details + ["$ " + line for line in steps])
    broken = [r["message"] for r in (last or {}).get("results", {}).values() if "import it inside the fixture" in (
        r.get("message") or "")]
    if last and not last.get("ok") and broken and not files:
        return act(label, "{}: {}".format(ident, broken[0]), "the conftest or plugin fixed (or the import moved "
                   "into the fixture), committed", "ordexa run red", "tokens", details)
    if last and not last.get("ok") and last.get("widen") and not files:  # S2-U6, at RED and GREEN alike (V03)
        line = json.dumps({"id": ident, "write_scope": task["write_scope"] + [p for p in last["widen"] if not in_scope(
            p, task["write_scope"])]}, separators=(",", ":"))
        install = last.get("install")
        return act(label, "{}: the code needs {} outside the write scope; widen the scope{}.".format(
            ident, ", ".join(last["widen"]), " if it is project code to write; if it is a package to install, the "
            "owner decides (S2-U7)" if install else ""), "{} with {}".format(coord.BATCH, line),
            "ordexa add --from {}, then ordexa plan, then ordexa run {}{}".format(coord.BATCH, "red" if hist.state ==
                                                                               "ACTIVE" else "green", (
                ", or wait for the owner" if install else "")), "rework", details)
    offers = last.get("offers") if last and not last.get("ok") and last["phase"] == "red" and not files else None
    if offers and all(o == ["unproven"] for o in offers.values()):  # P2b-1b item 2: no futile --against
        return act(label, "{}: the last RED failed ({}): {} {} --unproven (a changed scenario whose test did not "
                   "change, or a test already declared); or change the test so it fails on HEAD.".format(
                       ident, ", ".join(last.get("findings") or []), ", ".join(sorted(offers)), "takes" if len(
                           offers) == 1 else "take"), "nothing (or the "
                   "changed test, "
                   "committed)", "ordexa run red " + " ".join("--unproven " + t for t in sorted(offers)), "rework",
                   details)
    if offers:  # every printed command covers every failing token (P2b-1c item 1)
        only_u, only_a = (sorted(t for t, o in offers.items() if o == [w]) for w in ("unproven", "against"))
        either = sorted(t for t, o in offers.items() if len(o) > 1)
        ok = {c for cs in (last.get("beaten") or {}).values() for c in cs if c != head and not against_diff(
            ctx, task, classifier, c, head)}  # still a valid counterexample for HEAD (P2b-1e item 1)
        flags = "".join(" --unproven " + t for t in only_u)
        beaten = {t: [c for c in cs if c in ok] for t, cs in (last.get("beaten") or {}).items()}

        def against(tokens):  # commits that beat a token already, then <commit> for any still unbeaten (P2b-1d)
            known = sorted({c for t in tokens for c in beaten.get(t, [])})
            return "".join(" --against " + c for c in known) + " --against <commit>" * any(
                not beaten.get(t) for t in tokens)
        first = "ordexa run red" + against(only_a + either) + flags
        last_ = "ordexa run red" + against(only_a) + flags + "".join(" --unproven " + t for t in either)
        why = ["{} is a new test that passes on HEAD: a counterexample commit must beat it".format(t) for t in only_a]
        why += ["{} takes --unproven (its scenario changed but its test did not, or it is declared)".format(t)
                for t in only_u]
        why += ["{} is a changed test: a counterexample, or --unproven if it is not provably stronger".format(t)
                for t in either]
        return act(label, "{}: the last RED failed ({}): {}.".format(ident, ", ".join(last.get("findings") or []),
                                                                     "; ".join(why)),
                   "a counterexample commit on a side branch (only write-scope src changed), or tests that fail on "
                   "HEAD", first + (", or " + last_ if either else ""), "rework", details)
    if last and not last.get("ok") and last["phase"] == "red" and not files:
        return act(label, "{}: the last RED failed ({}); change the tests, or show they can fail.".format(
            ident, ", ".join(last.get("findings") or [])), "a test that fails on HEAD, or a counterexample commit "
            "on a side branch (only write-scope src changed)", "ordexa run red --against <commit>" + (
                ", or for a changed test that is not provably stronger: ordexa run red --unproven <token>"
                if last.get("changed") and hist.green_attempted() else ""), "rework", details)
    if tests:
        return act(label, "{}: test-side changes are committed; run RED.".format(ident), "nothing", "ordexa run red",
                   "rework" if hist.green_attempted() else "tokens", details)
    outside = [p for p in srcs if not in_scope(p, task["write_scope"])]
    if outside:
        return act(label, "{}: src outside the write scope: {} (E10); widen the scope, or revert it.".format(
            ident, ", ".join(outside)), "{} with {} (or: {}, commit)".format(coord.BATCH, json.dumps({
                "id": ident, "write_scope": task["write_scope"] + outside}, separators=(",", ":")), restore(
                (last_red or last)["commit"], outside)), WIDEN_THEN, "rework", details)
    if srcs:
        return step(ctx, label, "{}: src changes are committed; run GREEN.".format(ident), "ordexa run green",
                    "build", details)
    if last and last["phase"] != "red" and not last.get("ok") and last.get("test_side_missing"):
        return act(label, "{}: {} on the test side is missing a name; fix the test side.".format(
            ident, ", ".join(last["test_side_missing"])), "the test-side fix, committed", "ordexa run red",
            "rework", details)
    tokens = sorted(expected(ctx, task))
    final = hist.last("red", "green", "refactor", ok=True)
    untested = [t for t in tokens if not final or t not in (final.get("inventory") or {})]
    if hist.reentry() and untested:  # new to the task at re-entry (P2b-1 §3.6, W14)
        return act(label, "{} is new to {}: its test must fail on HEAD, or, if the code already passes it, be beaten "
                   "by a counterexample: ordexa run red --against <commit>.".format(", ".join(untested), ident),
                   "a test per token (names ending __{}), committed".format(untested[0]), "ordexa run red", "tokens",
                   details)
    pending = hist.pending()
    if hist.reentry() and hist.state == "RED_OK" and not hist.reds_since_reentry():  # re-entry guidance (§3.6)
        token = {s: (ctx.ledger.get("scenario", s) or {}).get("token") for s in pending}
        if pending:
            s = sorted(pending)[0]
            return act(label, "{} changed since {}'s last close ({}): change its test, commit, ordexa run red; if its "
                       "test needs no change: ordexa run red --unproven {}.".format(token[s], ident, ", ".join(
                           pending[s]), token[s]), "the changed test, committed", "ordexa run red", "rework", details)
        return act(label, "{} came back: change tests (run red) or src (run green); before submit, one RED (it passes "
                   "when no test changed since the last close).".format(ident), "nothing", "ordexa run red",
                   "rework", details)
    if hist.state == "ACTIVE" or (final and untested):
        return act(label, "{}: write one failing test per scenario token: {}.".format(ident, ", ".join(
            untested)), "tests/test_*.py, names ending __{} (or @pytest.mark.sc(\"{}\")); commit tests "
            "only".format(untested[0], untested[0].replace("_", "-")), "ordexa run red", "tokens", details)
    if hist.state == "RED_OK" and (hist.last("red", ok=True) or {}).get("beaten"):
        return act(label, "{}: a counterexample beat the tests and the code already passes them: run green.".format(
            ident), "nothing", "ordexa run green", "build", details)
    if hist.state == "RED_OK" and last and not last.get("ok") and last["phase"] == "green" and "E07" in (
            last.get("findings") or []):  # an inventory problem is on the test side (P2c-2 carried item 2)
        return act(label, "{}: the last green was refused by E07 (the test, its marks or the test config): fix the "
                   "test side, commit, ordexa run red.".format(ident), "the test or config fix, committed",
                   "ordexa run red", "tokens", details)
    if hist.state == "RED_OK":
        return act(label, "{}: implement until the tests pass, inside the write scope only.".format(ident),
                   "src in {}; commit src only".format(", ".join(task["write_scope"])), "ordexa run green" + (
                       ", or wait for the owner (a package to install)" if (last or {}).get("install") else ""),
                   "build", details)
    if last and not last.get("ok") and last["phase"] in ("green", "refactor", "l1"):
        return act(label, "{}: the last {} failed; fix it in the write scope and rerun.".format(ident, last["phase"]),
                   "the fix (src in {}), committed".format(", ".join(task["write_scope"])),
                   "ordexa run green" + (", or wait for the owner (a package to install)" if last.get(
                       "install") else "") if last["phase"] != "l1" else "ordexa run green, then ordexa submit " +
                   ident,
                   "rework", details + (["A flaky L1 may also pass on a retry: ordexa submit {} (flagged 复跑先败后过, "
                                         "needs a review)".format(ident)] if last["phase"] == "l1" else []))
    rejection = open_rejection(ctx, ident)
    if rejection:
        details.append("Rejected by {} ({}): “{}”".format(rejection.get("by"), rejection["id"],
                                                         one_line(rejection.get("quote", ""))))
    if hist.state in ("GREEN_OK", "REFACTOR_OK") and owed:
        return act(label, "{} came back: run red once before submit{}.".format(ident, "".join(
            "; {} changed since its last close ({})".format(s, ", ".join(f)) for s, f in pending.items())),
            "nothing" if not pending else "nothing (or the changed tests, committed)", "ordexa run red", "rework",
            details)
    if hist.state in ("GREEN_OK", "REFACTOR_OK") and ctx.config.get("profile") == "DEMO":  # P2c-2 §2.7
        return step(ctx, label, "{}: optionally refactor; then close it (DEMO: L1 optional).".format(ident),
                    "ordexa close " + ident, "delivery", details)
    if hist.state in ("GREEN_OK", "REFACTOR_OK"):
        do = "{}: optionally refactor (commit src, ordexa run refactor); then submit for L1.".format(ident)
        return step(ctx, label, do, "ordexa submit " + ident, "evidence", details)
    if owed:  # L1_OK (MF-4)
        return act(label, "{} changed after L1: run red (L1 is voided), then run green and submit again.".format(
            ", ".join(sorted(pending)) or ident), "nothing (or the changed tests, committed)", "ordexa run red",
            "rework", details)
    keys = e17_keys(ctx, task, all_histories(ctx))
    if keys:  # E17 at L1_OK, before the review (P2b-1 §3.8)
        return act(label, "E17: accepted tests of other tasks changed without a test revision: {}.".format(", ".join(
            k for k, _o in keys)), "{} with only {}".format(coord.BATCH, json.dumps({
                "kind": "amendment", "reason": "<why these accepted tests change>", "tests": [k for k, _o in keys]},
                ensure_ascii=False, separators=(",", ":"))), "ordexa amend propose --from {}, then ordexa amend "
            "apply".format(coord.BATCH), "amend", details)
    found = triggers(ctx, task, hist) if ctx.config.get("profile") != "DEMO" else []  # no review step under DEMO
    approved, missing = approval(ctx, task, hist, found)
    if found and not approved and getattr(ctx, "read_only", False):
        return act(label, "{} needs a review: run ordexa next to write the review package.".format(ident), "nothing",
                   "ordexa next", "rework", details)
    if found and not approved:
        package = write_package(ctx, task, hist, found)
        l1 = hist.last("l1", ok=True)["commit"]
        command = "ordexa review task {} --verdict approve|reject --channel chat --by fresh-session --commit {} " \
                  "--quote \"<their words>\"".format(ident, l1[:12])
        rejections = rejection_reviews(ctx, ident)[1]  # answered or not: approval() checks the last (P2b-1 §5.7)
        if rejections:
            command += " --answers " + rejections[-1]["id"]
        command += "".join(" --dispose " + shlex.quote(k + "=<disposition>") for k in sorted(observations(hist)))
        return act(label, "{} needs a review ({}). Give {} to a fresh session; record its exact words.".format(
            ident, ", ".join(sorted({t.split(":")[0] for t in found})), package), "nothing", command, "rework",
            details + ["Or rework: commit test changes and run red, or src changes and run green."])
    return step(ctx, label, "{} is L1_OK ({}); close it (reruns every DONE scenario).".format(ident, LEVEL["L1"]),
                "ordexa close " + ident, "build", details)


def _diff(ctx, old, new, files=None):
    if files is not None and not files:
        return "(no counted changes)"
    return evidence.text(ctx.root, ["diff", old, new, "--"] + list(files or [])) or "(no differences)"


def write_package(ctx, task, hist, found):
    """Write ``.ordexa/local/review/<T>.md`` (git-ignored, not a view) and return its path."""
    begin, l1 = hist.reentry() or hist.begin, hist.last("l1", ok=True)  # the re-entry commit is the base (P2b-1)
    classifier = hist.classifier()
    counted = classifier.counted(evidence.changed_files(ctx.root, begin["commit"], l1["commit"]))
    out = ["# Review package: {} {}".format(task["id"], task["outcome"]), "",
           "L1 commit: {} (record --commit {})".format(l1["commit"], l1["commit"][:12]), "", "## Triggers", ""]
    out += ["- " + trigger for trigger in found]
    out += ["", "## Diff against the begin commit {}".format(begin["commit"][:12]), "", "```diff",
            _diff(ctx, begin["commit"], l1["commit"], counted), "```"]
    for path in sorted({c["nodeid"].partition("::")[0] for t, c in (l1.get("collected") or {}).items() if t in
                        expected(ctx, task)} - set(counted)):  # tests committed before begin (F2, PLAN v4.9 §5.5.3)
        out += ["", "## Test file {} at the L1 commit (not in the diff)".format(path), "", "```python", evidence.text(
            ctx.root, ["show", "{}:{}".format(l1["commit"], path)]) or "", "```"]
    reds = [r for r in hist.on if r["phase"] == "red" and r.get("ok")]
    for red in reds:
        for commit in dict.fromkeys(red.get("against") or []):
            lines = [pair_line(p) for p in red["pairs"] if p["commit"] == commit] if "pairs" in red else [
                "not recorded (older run)"]
            out += ["", "## Counterexample {}".format(commit[:12]), "", "Per-pair results, L0 自跑（自验证）:", "",
                    "```text"] + lines + ["```", "", "```diff", _diff(ctx, red["commit"], commit), "```"]
    for before, after in zip(reds, reds[1:]):
        if after.get("test_change") or after.get("changed"):
            base = before.get("since") or before["commit"]  # a re-entry: from its close's tree (P2b-1 §2.6)
            sides = [p for p in classifier.counted(evidence.changed_files(ctx.root, base, after["commit"]))
                     if classifier.of(p) in TEST_SIDE]
            out += ["", "## Test change at RED {} (before → after)".format(after["commit"][:12]), "",
                    "\n".join("- " + c for c in after.get("test_change") or []), "", "```diff",
                    _diff(ctx, base, after["commit"], sides), "```"]
    unproven = sorted({t for r in reds for t in r.get("unproven") or []})
    out += ["", "## --unproven", ""] + (["- " + t for t in unproven] or ["- none"])
    from ordexa import milestone  # one line of proof kinds and signals (P2c-1 §1.7)
    proven = milestone.proofs(hist)
    out += ["", "RED proofs: " + "; ".join("{} {}".format(t, ", ".join([k] + milestone.signals(hist, t, proven)))
                                         for t, (k, _r, _x) in sorted(proven.items())) or "RED proofs: none"]
    before = begin_scenarios(ctx, begin["commit"])
    out += ["", "## Scenario details changed after begin", ""]
    for sid in task.get("scenarios", []):
        old, new = before.get(sid, {}), ctx.ledger.get("scenario", sid) or {}
        if sid not in before:
            out.append("- {}: added after begin ({}, {}, layer {}, env {})".format(sid, new.get("title"), new.get(
                "then"), new.get("layer"), new.get("env")))
            continue
        req = ctx.ledger.get("requirement", new.get("requirement"))  # both under today's risk: a raise is no change
        old, new = dict(old, repeat=effective_repeat(old, req)), dict(new, repeat=effective_repeat(new, req))  # S1
        for field in ("given", "when", "then", "layer", "env", "repeat"):
            if old.get(field) != new.get(field):
                out.append("- {} {}: {} → {}".format(sid, field, old.get(field), new.get(field)))
    if task.get("replan"):
        was, now = task.get("basis_before") or {}, task.get("basis") or {}
        old, new = ctx.ledger.shown(task, "basis_before"), ctx.ledger.shown(task, "basis")
        out += ["", "## Replanning", "", task["replan"], ""] + ["- {}: {} → {}".format(k, old.get(k, "-"), new.get(
            k, "-")) for k in sorted(set(was) | set(now)) if was.get(k) != now.get(k)]
    rejections = [r for r in [open_rejection(ctx, task["id"])] if r]
    out += ["", "## Open rejection", ""] + (["“{}” ({} by {}{})".format(r.get("quote"), r["id"], r.get("by"), (
        "" if r.get("task") == task["id"] else ", on withdrawn " + r.get("task"))) for r in rejections] or ["none"])
    out += ["", "## 复跑先败后过", ""] + (["- " + f for f in flaky(hist)] or ["- none"])
    base = last_close(all_histories(ctx))
    shared = [t.split(": ", 1)[1].split(" changed")[0].replace("shared test side ", "").replace("DONE test ", "")
              for t in found if t.startswith(("test change: DONE", "shared test side"))]
    if base and shared:
        files = sorted({p for p in classifier.counted(evidence.changed_files(ctx.root, base["commit"], l1["commit"]))
                        if classifier.of(p) in TEST_SIDE})
        out += ["", "## DONE tests and shared test side since the last close {} (before → after)".format(
            base["commit"][:12]), "", "\n".join("- " + s for s in shared), "", "```diff",
            _diff(ctx, base["commit"], l1["commit"], files), "```"]
    groups = plan.requirement_groups(ctx, task)
    if hist.reentry():  # P2b-1 §3.6 step 8
        out += ["", "## Amendment " + ", ".join(hist.reentry()["reopen"] or ["(none)"]), ""] + [
            "- {}: {}".format(a["id"], one_line(a["reason"])) for a in ctx.ledger.of("amendment")
            if a["id"] in hist.reentry()["reopen"]]
        out += ["", "## Changed since the last close", ""] + ["- {}: {}".format(s, ", ".join(f)) for s, f in sorted(
            hist.changed().items())] + ["- none"] * (not hist.changed())
    newest = last_close(all_histories(ctx)) or {}  # since the last close only (P2b-1b item 12)
    revised = [k for a in ctx.ledger.of("amendment") if a["id"] not in newest.get("amendments", [])
               for k in a.get("tests", [])]
    out += ["", "## Test revisions", ""] + ["- " + k for k in revised] + ["- none"] * (not revised)
    rel = "{}/{}.md".format(REVIEW_DIR, task["id"])
    paths.write_text(ctx.root, rel, "\n".join(out[:out.index("## Triggers")] + groups + out[out.index(
        "## Triggers"):]) + "\n")
    paths.write_text(ctx.root, rel[:-3] + ".json", json.dumps({"triggers": found, "requirements": plan.package_digest(
        ctx, task)}) + "\n")
    return rel

