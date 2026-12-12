"""Coordination: the loaded project context, derived states, BLOCKED propagation and ``next``.

Project state is derived, never stored:
INTAKE -> (plan --scope) SCOPE_PENDING -> (review scope confirmed) SCOPED -> (plan) PLANNED.
"""
from ordexa import intake, plan, verify
from ordexa.ledger import Ledger
from ordexa.project import load_config
from ordexa.util import paths

BATCH = ".ordexa/batch.jsonl"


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


def blockers(ledger, task):
    """Why a task is BLOCKED (D-07, PLAN 5.5); an empty list means it is not blocked."""
    scenarios = [ledger.get("scenario", sid) for sid in task.get("scenarios", [])]
    reqs = {sc.get("requirement") for sc in scenarios if sc} | set(task.get("constrained_by", []))
    confirmed, flipped = confirmed_assumptions(ledger), overturned(ledger)
    closers = verify.closing_decisions(ledger)
    reasons = []
    for item in ledger.of("open"):
        if not item.get("blocking", True) or item["id"] in closers or not reqs & set(item.get("on", [])):
            continue
        cover = [a for a in ledger.of("assumption")
                 if a.get("covers") == item["id"] and a["id"] in confirmed and a["id"] not in flipped]
        if not cover:
            reasons.append("{} is open and has no confirmed assumption".format(item["id"]))
    for aid, decision in sorted(flipped.items()):
        assumption = ledger.get("assumption", aid) or {}
        question = ledger.get("open", assumption.get("covers")) or {}
        if reqs & set(question.get("on", [])) and decision["id"] not in task.get("replanned_for", []):
            reasons.append("{} was overturned by {}; replan the task and list {} in replanned_for".format(
                aid, decision["id"], decision["id"]))
    return reasons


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
            return _action(current, "Cover the source: {} block(s) unreferenced, {} MUST without scenario.".format(
                blocks, musts), batch, add, "ledger",
                ["See the blocks: ordexa intake blocks --uncovered",
                 "Write requirements (blocks, source_ids, priority), scenario placeholders, OPEN items, exclusions."])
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
    ready = [t for t in tasks if not blockers(ctx.ledger, t) and not t.get("depends_on")]
    blocked = sum(1 for t in tasks if blockers(ctx.ledger, t))
    first = "First ready task: {} (plan/tasks/{}.md)".format(ready[0]["id"], ready[0]["id"]) if ready else \
        "No task is ready: answer the OPEN items or propose assumptions (ordexa verify lists O04)."
    return _action(current, "Planning is complete: {} task(s), {} BLOCKED.".format(len(tasks), blocked), "nothing",
                   "ordexa plan --check (keeps the views current)", "plan",
                   [first, "Building (begin, run, submit, close) arrives in P1b; it is not in this version."])
