"""Coordination: the loaded project context, derived states, BLOCKED propagation and ``next``.

Project state is derived, never stored:
INTAKE -> (plan --scope) SCOPE_PENDING -> (review scope confirmed) SCOPED -> (plan) PLANNED.
"""
from ordexa import intake, plan, verify
from ordexa.ledger import Ledger, as_list
from ordexa.project import load_config
from ordexa.util import paths

BATCH = "ordexa.batch.jsonl"


class Context:
    """Everything a command reads: root, config, sources, ledger."""

    def __init__(self, root):
        self.root = root
        self.config = load_config(root)
        self.sources = intake.load_sources(root)
        self.ledger = Ledger.load(root)


def scope_reviews(ledger):
    """Scope reviews in the order they were recorded."""
    return [r for r in ledger.of("review") if r.get("scope") == "scope"]


def confirmed_assumptions(ledger):
    """Assumptions listed by any confirmed scope review (recorded, not verified)."""
    return {a for r in scope_reviews(ledger) if r.get("verdict") == "confirmed" for a in r.get("covers", [])}


def overturned(ledger):
    """Map assumption ID -> the decision that overturned it."""
    return {a: d for d in ledger.of("decision") for a in d.get("overturns", [])}


def uncovered_optional(ledger):
    """SHOULD / COULD requirements without any scenario."""
    covered = {sc.get("requirement") for sc in ledger.of("scenario")}
    return [r for r in ledger.of("requirement") if r.get("priority") in ("SHOULD", "COULD") and r["id"] not in covered]


def task_requirements(ledger, task):
    """Requirements a task serves (through its scenarios) or is constrained by."""
    scenarios = [ledger.get("scenario", sid) for sid in task.get("scenarios", [])]
    return {sc.get("requirement") for sc in scenarios if sc} | set(task.get("constrained_by", []))


def affecting(ledger, task):
    """OPEN items, references and assumptions whose targets meet the task's requirements."""
    reqs = task_requirements(ledger, task)
    items = [i for kind in ("open", "reference") for i in ledger.of(kind) if ledger.targets(i.get("on")) & reqs]
    asked = {item["id"] for item in items}
    return items + [a for a in ledger.of("assumption") if asked & set(as_list(a.get("covers")))]


def blockers(ledger, task):
    """Why a task is BLOCKED (D-07, PLAN 5.5); an empty list means it is not blocked."""
    reqs = task_requirements(ledger, task)
    confirmed, flipped = confirmed_assumptions(ledger), overturned(ledger)
    closers = verify.closing_decisions(ledger)
    reasons = []
    for item in ledger.of("open"):
        if not item.get("blocking", True) or item["id"] in closers or not reqs & ledger.targets(item.get("on")):
            continue
        cover = [a for a in ledger.of("assumption")
                 if item["id"] in as_list(a.get("covers")) and a["id"] in confirmed and a["id"] not in flipped]
        if not cover:
            reasons.append("{} is open and has no confirmed assumption".format(item["id"]))
    for item in ledger.of("reference"):
        if item.get("blocking") and item.get("status") == "MISSING" and reqs & ledger.targets(item.get("on")):
            reasons.append("{} points to missing content: {}".format(item["id"], item["target"]))
    for aid, decision in sorted(flipped.items()):
        assumption = ledger.get("assumption", aid) or {}
        questions = [ledger.get("open", q) or {} for q in as_list(assumption.get("covers"))]
        hit = any(reqs & ledger.targets(q.get("on")) for q in questions)
        if hit and decision["id"] not in task.get("replanned_for", []):
            reasons.append("{} was overturned by {}; replan the task and list {} in replanned_for".format(
                aid, decision["id"], decision["id"]))
    return reasons


def task_statuses(ledger):
    """Map task ID -> (TODO | BLOCKED | WAITING, reason). WAITING: a dependency is blocked, maybe transitively."""
    tasks = {task["id"]: task for task in ledger.of("task")}
    result = {}

    def status(ident, trail):
        if ident in result:
            return result[ident]
        reasons = blockers(ledger, tasks[ident])
        result[ident] = ("BLOCKED", "; ".join(reasons)) if reasons else ("TODO", "")
        if not reasons:
            for dep in tasks[ident].get("depends_on", []):
                if dep in tasks and dep not in trail and status(dep, trail | {dep})[0] != "TODO":
                    result[ident] = ("WAITING", "depends on {} ({})".format(dep, result[dep][0]))
                    break
        return result[ident]

    for ident in sorted(tasks):
        status(ident, {ident})
    return result


def summary(ledger):
    """'N blocked, M waiting on blocked'."""
    values = [state for state, _reason in task_statuses(ledger).values()]
    return "{} blocked, {} waiting on blocked".format(values.count("BLOCKED"), values.count("WAITING"))


def latest_scope_review(ctx, body):
    """The last scope review bound to this SCOPE.md body hash, or None."""
    bound = [r for r in scope_reviews(ctx.ledger) if r.get("bound", {}).get("scope") == body]
    return bound[-1] if bound else None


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


def _action(current, do, write, then, topic, details=()):
    lines = ["State: {} (profile DELIVERY)".format(current), "Do:    " + do]
    lines += ["       " + line for line in details]
    lines += ["Write: " + write, "Then:  " + then, "Help:  ordexa help " + topic]
    return lines


def next_action(ctx):
    """Exactly one next action as printable lines."""
    current = state(ctx)
    batch = "{} (one JSON object per line)".format(BATCH)
    add = "ordexa add --from " + BATCH
    drift = intake.source_drift(ctx.root, ctx.sources)
    if drift:
        source = next(s for s in ctx.sources if s["path"] == drift[0][0])
        return _action(current, "Source {} {}; register it again.".format(*drift[0]), "nothing",
                       "ordexa intake add {} --kind {}".format(source["path"], source["kind"]), "intake")
    broken = verify.run(ctx.ledger, ctx.sources, verify.INTEGRITY)
    if broken:
        first = broken[0]
        detail = "{} {} {}".format(first.code, first.location, first.message)
        return _action(current, "Fix {} ledger error(s), starting with:".format(len(broken)),
                       batch + " with \"id\" updates", add + ", then ordexa verify", first.code, [detail])
    if current == "INTAKE" and not ctx.sources:
        return _action(current, "Register the requirements source (PRD).", "nothing",
                       "ordexa intake add <path> --kind prd", "intake")
    review = latest_scope_review(ctx, plan.render_scope(ctx)[1]) if current == "SCOPE_PENDING" else None
    if review and review.get("verdict") == "rejected":
        return _action(current, "The owner rejected the scope. Revise the ledger to answer:", batch,
                       add + ", then ordexa plan --scope", "scope", ["\"{}\"".format(review.get("quote", ""))])
    if current in ("INTAKE", "SCOPE_PENDING"):
        open_rules = verify.run(ctx.ledger, ctx.sources, ("E05", "E06"))
        if open_rules:
            blocks = sum(1 for f in open_rules if f.code == "E05")
            musts = len(open_rules) - blocks
            details = ["See the blocks: ordexa intake blocks --uncovered",
                       "Write requirements (blocks, source_ids, priority), scenario placeholders, OPEN items, "
                       "exclusions."]
            if any(intake.POINTER.search(b["text"]) for s in ctx.sources for b in s["blocks"]):
                details.append("Some blocks point outside the sources (见第…节, 详见…): see ordexa help references")
            return _action(current, "Cover the source: {} block(s) unreferenced, {} MUST without scenario.".format(
                blocks, musts), batch, add, "ledger", details)
    if current == "INTAKE":
        return _action(current, "Generate the scope page for the owner.", "nothing (the tool writes plan/SCOPE.md)",
                       "ordexa plan --scope", "scope")
    if current == "SCOPE_PENDING":
        return _action(current, "Show plan/SCOPE.md to the owner; ask them to confirm or reject it.", "nothing",
                       "ordexa review scope --verdict confirmed|rejected --channel chat --quote \"<their words>\"",
                       "scope", ["Record their words verbatim; do not paraphrase."])
    if current == "SCOPED":
        unassigned = verify.run(ctx.ledger, ctx.sources, ("E04",))
        if not ctx.ledger.of("task") or unassigned:
            count = len(unassigned) if ctx.ledger.of("task") else len(ctx.ledger.of("scenario"))
            return _action(current, "Group scenarios into tasks ({} not in exactly one task).".format(count), batch,
                           add + ", then ordexa plan", "plan",
                           ["Task fields: outcome, scenarios, write_scope, depends_on (see help)."])
        return _action(current, "Build the task plan and task cards.", "nothing (the tool writes plan/tasks/)",
                       "ordexa plan", "plan")
    tasks = plan.topo_order(ctx.ledger)
    statuses = task_statuses(ctx.ledger)
    ready = [t for t in tasks if statuses[t["id"]][0] == "TODO" and not t.get("depends_on")]
    first = "First ready task: {} (plan/tasks/{}.md)".format(ready[0]["id"], ready[0]["id"]) if ready else \
        "No task is ready: answer the OPEN items or propose assumptions (ordexa verify lists O04)."
    return _action(current, "Planning is complete: {} task(s), {}.".format(len(tasks), summary(ctx.ledger)), "nothing",
                   "ordexa plan --check (keeps the views current)", "plan",
                   [first, "Building (begin, run, submit, close) arrives in P1b; it is not in this version."])
