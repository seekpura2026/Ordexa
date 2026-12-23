"""Coordination: the loaded project context, derived states, BLOCKED propagation and ``next``.

Project state is derived, never stored:
INTAKE -> (plan --scope) SCOPE_PENDING -> (review scope confirmed) SCOPED -> (plan) PLANNED.
"""
from ordexa import intake, plan, verify
import json

from ordexa.ledger import AMEND_LINE, Ledger, as_list, one_line
from ordexa.project import load_config
from ordexa.util import paths
from ordexa.words import WORDS

BATCH = "ordexa.batch.jsonl"


class Context:
    """Everything a command reads: root, config, sources, ledger."""

    def __init__(self, root):
        self.root = root
        self.config = load_config(root)
        self.sources = intake.load_sources(root)
        self.ledger = Ledger.load(root, self.sources)


def scope_reviews(ledger):
    """Scope reviews in the order they were recorded."""
    return [r for r in ledger.of("review") if r.get("scope") == "scope"]


def confirmed_assumptions(ledger):
    """Assumptions listed by any confirmed scope review (recorded, not verified)."""
    return {a for r in scope_reviews(ledger) if r.get("verdict") == "confirmed" for a in r.get("covers", [])}


def overturned(ledger):
    """Map assumption ID -> the decision that overturned it. Overturning is one-way (D-07): correcting that decision
    does not restore the assumption; a new assumption is written instead."""
    return {a: d for d in ledger.of("decision") for a in d.get("overturns", [])}


def answered(ledger):
    """Assumption in effect -> the decision that closed an item it covers (S2-U2 v4.5, N07)."""
    closers, flipped = verify.closing_decisions(ledger), overturned(ledger)
    return {a["id"]: closers[i] for a in ledger.of("assumption") if a["id"] not in flipped
            for i in as_list(a.get("covers")) if i in closers}


def affecting(ledger, task):
    """OPEN items, conflicts, references, assumptions and decisions that touch the task's requirements."""
    reqs = ledger.requirements_of(task)
    items = [i for kind in ("open", "conflict", "reference") for i in ledger.of(kind)
             if ledger.targets(i.get("on")) & reqs]
    asked = {item["id"] for item in items}
    assumptions = [a for a in ledger.of("assumption") if asked & set(as_list(a.get("covers")))]
    touched = asked | {a["id"] for a in assumptions}
    decisions = [d for d in ledger.of("decision") if ledger.targets(d.get("on")) & reqs or d.get("task") == task["id"]
                 or (d.get("class") == "process" and not d.get("task"))
                 or touched & set(as_list(d.get("closes")) + d.get("overturns", []) + d.get("amends", []))]
    return items + assumptions + decisions


def overturn_hint(ledger, created, done=()):
    """Output only (P2a-1): after a new decision that overturns or amends assumptions, the other assumptions in
    effect that may be affected: covering the same item, or an item named on the same requirement (by ID: an overlap
    only through "*" or a module name does not count), and the tasks planned on them."""
    out, flipped, new = [], overturned(ledger), {i for i, _a in created}  # not the ones written in this batch

    def named(items):
        return {v for i in items for v in as_list((ledger.by_id.get(i) or {}).get("on")) if ledger.get(
            "requirement", v, withdrawn=True)}
    for decision in [ledger.by_id[i] for i, _a in created if ledger.by_id[i].get("type") == "decision"]:
        mine = set(as_list(decision.get("overturns")) + as_list(decision.get("amends")))
        items = {i for a in mine for i in as_list((ledger.by_id.get(a) or {}).get("covers"))}
        found = [a for a in ledger.of("assumption") if a["id"] not in mine | new and a["id"] not in flipped and (
            items & set(as_list(a.get("covers"))) or named(items) & named(as_list(a.get("covers"))))] if mine else []
        if not found:
            continue
        tasks = sorted(t["id"] for t in ledger.of("task") if t["id"] not in done and set(ledger.basis(t)) & {
            a["id"] for a in found})
        out.append("{} changes {}; other assumptions that may be affected:".format(decision["id"], ", ".join(sorted(
            mine))))
        out += ["  {} (covers {}): {}".format(a["id"], ", ".join(as_list(a.get("covers"))), a["text"])
                for a in found[:5]] + ["  and {} more".format(len(found) - 5)] * (len(found) > 5)
        out.append("Check them in the next batch, before ordexa plan --scope; {}; and tell the owner.".format(
            "when you change their wording, add a replan line for {} in that same batch".format(", ".join(tasks))
            if tasks else "fix their wording if it is wrong (no task is planned on them yet)"))
    return out


def covered(ledger, ident):
    """True when a confirmed assumption that is in effect covers this OPEN, conflict or reference."""
    confirmed, flipped = confirmed_assumptions(ledger), overturned(ledger)
    return any(ident in as_list(a.get("covers")) and a["id"] in confirmed and a["id"] not in flipped
               for a in ledger.of("assumption"))


def blocking_items(ledger, task):
    """Open blocking OPEN items and conflicts, and blocking MISSING references, on the task's requirements that no
    confirmed assumption in effect covers."""
    reqs, closers = ledger.requirements_of(task), verify.closing_decisions(ledger)
    return [i for kind in ("open", "conflict", "reference") for i in ledger.of(kind)
            if reqs & ledger.targets(i.get("on")) and not covered(ledger, i["id"]) and (
                i.get("blocking") and i.get("status") == "MISSING" if kind == "reference"
                else i.get("blocking", True) and i["id"] not in closers)]


def blockers(ledger, task, w=None):
    """Why a task is BLOCKED (D-07, PLAN 5.5), worded by ``w``; an empty list means it is not blocked.

    Blocking: an open blocking OPEN or conflict, or a blocking MISSING reference, on the task's requirements,
    unless a confirmed assumption in effect covers it; and a basis that changed since the task was planned (S2-U3).
    """
    w = w or WORDS["en"]
    reasons = [w["r_ref"].format(i["id"], i["target"]) if i["type"] == "reference" else w["r_open"].format(i["id"])
               for i in blocking_items(ledger, task)]
    for gone in withdrawn_dependencies(ledger, task):
        reasons.append(w["r_gone"].format(gone["id"], ", ".join(ledger.successors(gone)) or "-"))
    if ledger.stale(task):
        reasons.append(w["r_replan"].format(", ".join(ledger.named(task, ledger.stale(task))), task["id"]))
    return reasons


def withdrawn_dependencies(ledger, task):
    return [t for t in (ledger.get("task", d, withdrawn=True) for d in task.get("depends_on", [])) if t and
            t.get("withdrawn")]


def task_statuses(ledger, w=None, done=(), begun=(), reopened=()):
    """Map task ID -> (TODO | BLOCKED | WAITING, reason). WAITING: a dependency that is not DONE is blocked, maybe
    transitively, or REOPENED; ``done`` (from the run records) are DONE tasks, which neither block nor wait (§5.5.2);
    a ``begun`` task is never WAITING (P2b-1 §2.4)."""
    w = w or WORDS["en"]
    tasks = {task["id"]: task for task in ledger.of("task")}
    result = {}

    def status(ident, trail):
        if ident in result:
            return result[ident]
        reasons = blockers(ledger, tasks[ident], w) if ident not in done else []
        result[ident] = ("BLOCKED", "; ".join(reasons)) if reasons else ("TODO", "")
        deps = [d for d in tasks[ident].get("depends_on", []) if not reasons and d in tasks and d not in done
                and d not in trail]
        waits = [w["r_wait"].format(d, w["short"][result[d][0]]) for d in deps if d not in reopened and status(
            d, trail | {d})[0] != "TODO"]
        ups, frontier = set(), list(tasks[ident].get("depends_on", []))
        while frontier:  # any task upstream, through DONE tasks too (P2b-1b item 7)
            d = frontier.pop()
            if d in tasks and d not in ups:
                ups.add(d)
                frontier += tasks[d].get("depends_on", [])
        waits += [w["r_wait"].format(d, "REOPENED") for d in sorted(ups & set(reopened))]
        if waits and ident not in begun:
            result[ident] = ("WAITING", "; ".join(waits))
        return result[ident]

    for ident in sorted(tasks):
        status(ident, {ident})
    return result


def summary(ledger, done=()):
    """'N blocked, M waiting on blocked'; DONE tasks are neither."""
    values = [state for t, (state, _reason) in task_statuses(ledger, done=done).items() if t not in done]
    return "{} blocked, {} waiting on blocked".format(values.count("BLOCKED"), values.count("WAITING"))


def latest_scope_review(ctx, body):
    """The latest scope review, if it is bound to this SCOPE.md body hash; else None. Only the latest review counts:
    going back to a page an earlier review confirmed needs a new confirmation (F03)."""
    reviews = scope_reviews(ctx.ledger)
    return reviews[-1] if reviews and reviews[-1].get("bound", {}).get("scope") == body else None


def state(ctx):
    """Derive the project state."""
    if not ctx.sources:
        return "INTAKE"
    _text, body = plan.render_scope(ctx)
    review = latest_scope_review(ctx, body)
    if review and review.get("verdict") == "confirmed":
        if ctx.ledger.of("task") and plan.has_cards(ctx) and not plan.check(ctx):
            return "PLANNED"
        return "SCOPED"
    target = paths.contained(ctx.root, plan.SCOPE)
    if target.is_file() and plan.body_hash(paths.read_text(ctx.root, plan.SCOPE)) == body:
        return "SCOPE_PENDING"
    return "INTAKE"


PROFILE = ["DELIVERY"]  # the state line's profile, set by next_action from the config (P2c-2 §2.7)


def action(current, do, write, then, topic, details=()):
    """``next``'s lines; every part stays on its own line, whatever recorded words it holds (P2a-1b)."""
    do, write, then, *details = (" ".join(str(x).splitlines()) for x in (do, write, then, *details))
    lines = ["State: {} (profile {})".format(current, PROFILE[0]), "Do:    " + do]
    lines += ["       " + line for line in details]
    lines += ["Write: " + write, "Then:  " + then, "Help:  ordexa help " + topic]
    return lines


def compact(line):
    return json.dumps(line, ensure_ascii=False, separators=(",", ":"))


def refusals(ctx, objects, amending):
    """Today's refusals of a batch the step would print (P2b-2b item 5): {line index or None: reason}, as ``add``
    or ``amend propose`` would refuse it."""
    from ordexa import build
    from ordexa.errors import OrdexaError
    from ordexa.ledger import apply_batch
    text, found = "\n".join(json.dumps(o, ensure_ascii=False) for o in objects), []
    if amending:
        from ordexa import amend
        try:
            amend.compute(ctx, BATCH, text)
        except OrdexaError as error:
            found = error.findings
    else:
        done = build.done_tasks(ctx)
        merged, _c, _u, errors, failed = apply_batch(ctx.ledger, ctx.config, BATCH, text, done, build.begun_risks(
            ctx), build.obligations(ctx))
        merged.done = done
        found = errors + [f for f in verify.run(merged, ctx.sources, verify.INTEGRITY) if not any(
            i in f.message for i in failed)]
        found += [] if errors else build.progress_checks(ctx, merged)
    where = {"{}:{}".format(BATCH, k + 1): k for k in range(len(objects))}
    out = {}
    for f in found:
        out.setdefault(where.get(f.location), one_line(f.message))
    return out


def checked(ctx, lines, amending):
    """The re-point lines that pass today's refusals, and {ID: (line, reason)} for those that do not."""
    lines, held = dict(lines), {}
    for _ in range(len(lines) + 1):
        objects = list(lines.values()) + ([json.loads(AMEND_LINE)] if amending and lines else [])
        refused = refusals(ctx, objects, amending and bool(lines)) if objects else {}
        if not refused:
            break
        keys = list(lines)
        bad = [keys[k] for k in refused if k is not None and k < len(keys)] or keys  # unplaced: all to the owner
        reason = refused.get(None) or next(iter(refused.values()))
        for ident in bad:
            held[ident] = (lines.pop(ident), refused.get(keys.index(ident), reason))
    return lines, held


def stale_step(ctx, current, stale, open_rules):
    """The coverage step with stale citations (P2b-2 §3.5): every re-point line in one batch, the amendment line only
    when a DONE holder's drift() holds a requirement in it, and the owner's choices where nothing is mechanical."""
    from ordexa import build
    from ordexa.ledger import holds
    ledger, details = ctx.ledger, []
    lines = verify.repoint_lines(ledger, stale)
    hists = build.all_histories(ctx)
    done = [t for t in ledger.of("task") if hists[t["id"]].state == "DONE"]
    amending = any(set(ledger.drift(t)) & set(lines) for t in done)
    lines, refused = checked(ctx, lines, amending)
    amending = amending and any(set(ledger.drift(t)) & set(lines) for t in done)
    held = holds(ledger)
    for row in stale:
        item = row["entry"]
        other = item["_entity"] == "exclusion" or item.get("type") in ("open", "conflict", "reference")
        details.append(row["text"] + ("; check that the reason still holds" if other else ""))
        if row["end"]:
            continue
        retire = "retire {}".format(item["id"]) if item["_entity"] == "requirement" else "withdraw {} or drop the " \
            "citation".format(item["id"])
        keep = verify.repoint_lines(ledger, [dict(row, end=row["point"], keyword=None)]).get(item["id"]) if row.get(
            "point") else None
        if row["case"] == "keyword-out" and item["_entity"] != "requirement":  # P2b-2c item 6, P2b-2d item 6
            rest = [b for b in as_list(item.get("blocks")) if b != row["ref"]]
            clear = [] if item.get("heading") else [{"id": item["id"], "withdrawn": True}] if (
                item["_entity"] == "exclusion" or not rest) else [{"id": item["id"], "blocks": rest}]
            keep = {"kind": "exclusion", "block": row["point"], "reason": "<why>"} if item.get("heading") else keep
            cover = clear + [
                {"kind": "requirement", "as": "new", "blocks": [row["point"]], "priority": row["keyword"][1],
                 "statement": "<the item>"}, {"kind": "scenario", "requirement": "@new", "title": "<title>",
                                              "layer": "unit"}] if row["keyword"][1] in intake.PRIORITIES else []
            details += ["  The owner decides: keep it{}.".format(", or cover the block with a requirement" + (
                " instead of the exclusion" if item["_entity"] == "exclusion" and not item.get("heading") else "")
                if cover else ""),
                        "  To keep it: {} with {}, then ordexa add --from {}".format(BATCH, compact(keep), BATCH)]
            details += ["  To cover it: {} with {}, then ordexa add --from {}".format(BATCH, " and ".join(
                compact(x) for x in cover), BATCH)] if cover else []
            continue
        if row["case"] == "keyword-out":  # WONT, NON_GOAL, OPEN, MAY: not a priority (P2b-2b item 9)
            done_ids = {t["id"] for t in done}
            details += ["  The owner decides: retire it, exclude it, or keep it.",
                        "  To retire it: " + retire_lines(ledger, item["id"], done_ids),
                        "  To exclude it: " + retire_lines(ledger, item["id"], done_ids, [
                            {"kind": "exclusion", "block": row["point"], "reason": "<why>"}]),
                        "  To keep it: {} with {}, then ordexa add --from {}".format(BATCH, compact(keep), BATCH)]
            continue
        if row["case"] == "excluded":
            details.append("  The owner decides: {}, or narrow the exclusion (block exclusions that leave this block "
                           "out).".format(retire))
        else:
            details.append("  The owner decides: {} if the PRD dropped the item, or compare with the closest block and "
                           "re-point by hand.".format(retire))
        if item["_entity"] == "requirement":
            details.append("  To retire it: " + retire_lines(ledger, item["id"], {t["id"] for t in done}))
            rest = [b for b in as_list(item.get("blocks")) if b != row["ref"]]
            if rest:
                details.append("  Or drop the deleted block: " + compact({"id": item["id"], "blocks": rest}))
    for ident, (line, reason) in sorted(refused.items()):  # P2b-2b item 5
        details.append("{}: not printed as a line, {} would refuse {}: {}. The owner decides.".format(
            ident, "amend propose" if amending else "add", compact(line), reason))
    if any(row["case"] == "edited" for row in stale):
        details.append("If the meaning changed, update the statement and the scenarios in the same batch.")
    for task in ledger.of("task"):
        hold = held.get(task["id"]) or held.get("*")
        if hold and ledger.requirements_of(task) & set(lines):
            details.append("{} is on HOLD ({}): its scenarios wait for the release.".format(task["id"], hold["id"]))
    batch = [compact(x) for x in lines.values()] + ([AMEND_LINE] if amending and lines else [])
    blocks = sum(1 for f in open_rules if f.code == "E05" and not f.message.startswith("stale citation"))
    musts = sum(1 for f in open_rules if f.code == "E06")
    write = "{} with {}".format(BATCH, " and ".join(batch)) if batch else BATCH + " with the owner's choice for each " \
        "citation above"
    return action(current, "Cover the source: {} block(s) unreferenced, {} stale citation(s), {} MUST without "
                  "scenario.".format(blocks, len(stale), musts), write,
                  "ordexa amend propose --from {}, then ordexa amend apply".format(BATCH) if amending and lines else
                  "ordexa add --from " + BATCH, "intake", details)


def retire_lines(ledger, ident, done, extra=()):
    """The S2-U5 lines that retire a requirement with its scenarios: a replan line for each unfinished holder, an
    amendment line when a DONE task holds one (then amend propose and apply)."""
    scenarios = [s["id"] for s in ledger.of("scenario") if s.get("requirement") == ident]
    holders = [t["id"] for t in ledger.of("task") if set(t.get("scenarios", [])) & set(scenarios)]
    lines = [{"id": ident, "withdrawn": True}] + [{"id": s, "withdrawn": True} for s in scenarios] + [
        {"id": t, "replan": "<why>"} for t in holders if t not in done] + list(extra)
    amending = any(t in done for t in holders)
    return "{} with {}, then {}".format(BATCH, " and ".join([compact(x) for x in lines] + [AMEND_LINE] * amending), (
        "ordexa amend propose --from {} and ordexa amend apply" if amending else "ordexa add --from {}").format(BATCH))


def heading_step(ctx, current, broken):
    """E01 on heading exclusions whose heading was renamed (P2b-2 §3.4, S4): one batch with every re-point line."""
    lines, details = [], []
    for source in ctx.sources:
        moves = {r["old"]: r for r in source.get("renamed", [])}
        for item in [x for x in ctx.ledger.of("exclusion") if str(x.get("heading", "")).startswith(
                source["alias"] + "#")]:
            here, seen, last = item["heading"].split("#", 1)[1], set(), None
            while here in moves and here not in seen:
                seen.add(here)
                last, here = moves[here], moves[here]["new"]
            key = "{}#{}".format(source["alias"], here)
            if last and key != item["heading"] and key in intake.heading_index(ctx.sources):
                lines.append(compact({"id": item["id"], "heading": key}))
                fresh = [b for b in intake.appeared(source, {source["sha256"]}) if b["heading"] == here]
                details.append("{}: “{}” → “{}”{}".format(item["id"], last["old_title"], last["new_title"], "; new "
                               "under it: " + ", ".join("{}:{} “{}”".format(source["alias"], b["line"], intake.preview(
                                   b["text"], 40)) for b in fresh) if fresh else ""))
    if not lines:
        return None
    return action(current, "Fix {} ledger error(s): excluded headings were renamed.".format(len(broken)),
                  "{} with {}".format(BATCH, " and ".join(lines)), "ordexa add --from {}, then ordexa verify".format(
                      BATCH), "E01", details)


def next_action(ctx):
    """Exactly one next action as printable lines, plus a detail naming a stale or hand-made DELIVERABLE claim in
    any state (P2c-2b item 6; step 16.2 already says it) and the configured verifier's L2 summary."""
    from ordexa import deliver
    from ordexa.errors import OrdexaError
    lines = _next_action(ctx)
    if not any("write the delivery documents" in x for x in lines[:2]):
        try:
            notes = deliver.false_claims(ctx)
        except OrdexaError:
            notes = []
        lines[2:2] = ["       " + note for note in notes]
    from ordexa.verifier import builder
    if builder.active(ctx):
        try:
            extra = builder.next_lines(ctx)
        except Exception as exc:  # a broken folder/config never crashes next; report it as an unavailable line
            extra = ["L2 unavailable: {}: {}".format(type(exc).__name__, str(exc)[:200])]
        if extra:
            at = next((i for i, line in enumerate(lines) if line.startswith("Write:")), len(lines))
            lines[at:at] = ["       " + line for line in extra]
    return lines


def _next_action(ctx):
    """Exactly one next action as printable lines."""
    from ordexa import VERSION, build
    from ordexa.project import compatible, newer
    PROFILE[0] = ctx.config.get("profile") or "DELIVERY"
    from ordexa import deliver
    gap = deliver.relay_gap(ctx)
    if gap:  # no Begin on finished work in a relay without its runs (P2c-2b item 4, P2d-0 item 1)
        do, then, details = deliver.fetch_step(ctx, gap, remember=not getattr(ctx, "read_only", False))
        return action("BUILDING", do, "nothing", ", then ".join(then), "delivery", details)
    if not compatible(ctx.config):  # P2b-1 §3.12 step 2; a lock that is no version migrates (P2b-1b item 11)
        lock = ctx.config.get("ordexa") if isinstance(ctx.config.get("ordexa"), dict) else {}
        return action("INCOMPATIBLE", "The project is locked to ordexa {}; this is {}.".format(one_line(lock.get(
            "series")), VERSION), "nothing", "wait: install ordexa " + one_line(lock.get("series")) if newer(
                ctx.config) else "ordexa doctor --migrate", "E13")
    current = state(ctx)
    batch = "{} (one JSON object per line)".format(BATCH)
    add = "ordexa add --from " + BATCH
    amend = "ordexa amend propose --from {}, then ordexa amend apply".format(BATCH)
    verified = verify.run(ctx.ledger, ctx.sources, ("E18",))
    if verified:
        first = verified[0]
        return action(current, "E18: " + first.message, "nothing", "git restore --source=HEAD -- .ordexa/ledger",
                      "E18", ["Undo the edit with git, then ordexa next."])
    drift = intake.source_drift(ctx.root, ctx.sources)
    if drift:
        source = next(s for s in ctx.sources if s["path"] == drift[0][0])
        moved = ["If it moved: ordexa intake add <new path> --kind {} --as {}".format(source["kind"], source[
            "alias"])] if drift[0][1] == "missing or unreadable" else []
        return action(current, "Source {} {}; register it again.".format(*drift[0]), "nothing",
                       "ordexa intake add {} --kind {}".format(source["path"], source["kind"]), "intake", moved)
    broken = verify.run(ctx.ledger, ctx.sources, verify.INTEGRITY)
    renamed = heading_step(ctx, current, broken) if any(f.code == "E01" and "unknown heading" in f.message
                                                        for f in broken) else None
    if renamed:
        return renamed
    if broken:
        first = broken[0]
        detail = "{} {} {}".format(first.code, first.location, first.message)
        return action(current, "Fix {} ledger error(s), starting with:".format(len(broken)),
                       batch + " with \"id\" updates", add + ", then ordexa verify", first.code, [detail])
    from ordexa import amend as amends
    proposal = amends.proposal(ctx) if paths.contained(ctx.root, amends.PROPOSAL).is_file() else None
    if proposal and proposal["current"]:
        return action(current, "Apply the proposed amendment {} (its impact was printed by amend propose).".format(
            proposal["id"]), "nothing", "ordexa amend apply", "amend",
            ["To drop it, change or delete {}.".format(proposal["batch"])])
    wrong = build.profile_drift(ctx)
    if wrong:
        want = next((a["profile"] for a in reversed(ctx.ledger.of("amendment")) if a.get("profile")), "DELIVERY")
        return action(current, "E21: the profile in config is {}, not {} as the amendments set.".format(
            ctx.config.get("profile"), want), "{} with only {}".format(BATCH, json.dumps({
                "kind": "amendment", "reason": "<why>", "profile": want}, separators=(",", ":"))), amend, "amend")
    vwrong = build.verifier_drift(ctx)
    if vwrong:
        expected, source = build.verifier_expected(ctx)
        line = json.dumps({"kind": "amendment", "reason": "<why>", "verifier": expected}, ensure_ascii=False,
                          separators=(",", ":"))
        return action(current, "E21: the verifier in config is {}, not {} as {}.".format(
            json.dumps(ctx.config.get("verifier"), ensure_ascii=False, separators=(",", ":")),
            json.dumps(expected, ensure_ascii=False, separators=(",", ":")), source),
            "{} with only {}".format(BATCH, line), amend, "amend")
    if current == "INTAKE" and not ctx.sources:
        return action(current, "Register the requirements source (PRD).", "nothing",
                       "ordexa intake add <path> --kind prd", "intake")
    review = latest_scope_review(ctx, plan.render_scope(ctx)[1]) if current == "SCOPE_PENDING" else None
    if review and review.get("verdict") == "rejected":
        return action(current, "The owner rejected the scope. Revise the ledger to answer:", batch,
                       add + ", then ordexa plan --scope", "scope", ["\"{}\"".format(one_line(review.get(
                           "quote", "")))])
    if current in ("INTAKE", "SCOPE_PENDING"):
        open_rules = verify.run(ctx.ledger, ctx.sources, verify.gating(ctx.config, ("E05", "E06")))
        stale = verify.stale_citations(ctx.ledger, ctx.sources) if open_rules else []
        if stale:
            return stale_step(ctx, current, stale, open_rules)
        if open_rules:
            blocks = sum(1 for f in open_rules if f.code == "E05")
            musts = len(open_rules) - blocks
            details = ["See the blocks: ordexa intake blocks --uncovered",
                       "Write requirements (blocks, source_ids, priority), scenario placeholders, OPEN items, "
                       "exclusions."]
            if any(intake.POINTER.search(b["text"]) for s in ctx.sources for b in s["blocks"]):
                details.append("Some blocks point outside the sources (见第…节, 详见…): see ordexa help references")
            return action(current, "Cover the source: {} block(s) unreferenced, {} MUST without scenario.".format(
                blocks, musts), batch, add, "ledger", details)
    hists = build.all_histories(ctx) if current == "INTAKE" else {}
    drifted = build.drifted(ctx, hists) if hists else {}
    if drifted:  # E19(a) (P2b-1 §3.12 step 9)
        first = sorted(drifted)[0]
        return action(current, "{} is DONE but its basis changed outside an amendment ({}).".format(first, ", ".join(
            drifted[first])), "{} with only {}".format(BATCH, AMEND_LINE), amend, "amend")
    if current == "INTAKE":
        from ordexa import omissions
        left = len(omissions.untreated(ctx.ledger, ctx.sources))
        w = WORDS["en"]  # the renames and the new blocks under excluded headings since the last confirmation (§3.6)
        moved = [x[2:] for x in plan.source_changes(ctx, w) if x[2:].startswith((w["src_renamed"][:8], w[
            "src_new_ex"][:8]))]
        return action(current, "Generate the scope page for the owner.", "nothing (the tool writes plan/SCOPE.md)",
                       "ordexa plan --scope", "scope", ["{} common omission(s) possibly missing have no disposition: "
                                                        "ordexa verify lists them; ordexa help omissions".format(left)]
                       * bool(left) + moved)
    if current == "SCOPE_PENDING":
        from ordexa import review as reviews

        pending = reviews.uncommitted_sources(ctx)
        if pending:
            return action(current, "Commit the registered sources first (E12); then ask the owner.", "nothing",
                          "git add {} .ordexa plan, git commit (git init first if needed)".format(" ".join(pending)),
                          "intake", ["review scope refuses while a source is uncommitted."])
        last = (scope_reviews(ctx.ledger) or [{}])[-1]
        note = ["The owner's latest review {} rejected the scope (“{}”); a page confirmed earlier does not count: "
                "this page needs a new confirmation.".format(last["id"], one_line(last.get("quote", "")))] \
            if last.get("verdict") == "rejected" else []
        return action(current, "Show plan/SCOPE.md to the owner; ask them to confirm or reject it.", "nothing",
                       "ordexa review scope --verdict confirmed|rejected --channel chat --quote \"<their words>\"",
                       "scope", ["Record their words verbatim; do not paraphrase."] + note)
    if current == "SCOPED":
        unassigned = verify.run(ctx.ledger, ctx.sources, ("E04",))
        if not ctx.ledger.of("task") or unassigned:
            count = len(unassigned) if ctx.ledger.of("task") else len(ctx.ledger.of("scenario"))
            return action(current, "Group scenarios into tasks ({} not in exactly one task).".format(count), batch,
                           add + ", then ordexa plan", "plan",
                           ["Task fields: outcome, scenarios, write_scope, depends_on (see help)."])
        return action(current, "Build the task plan and task cards.", "nothing (the tool writes plan/tasks/)",
                       "ordexa plan", "plan")
    from ordexa import coach

    return coach.next_action(ctx)
