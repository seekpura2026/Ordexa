"""Generated views: ``plan/SCOPE.md`` and ``plan/tasks/T-xxxx.md``.

Views are read-only output. Every view ends with a stamp of the inputs digest (config,
source registry, ledger without reviews), so ``plan --check`` can recompute the views
and report any difference as E14. The scope confirmation binds to the hash of the
SCOPE.md body without that stamp: the confirmation stays valid while the page the
owner confirmed stays the same.
"""
from ordexa import coord, intake, verify
from ordexa.errors import Finding, OrdexaError
from ordexa.project import canonical, sha
from ordexa.util import paths

SCOPE = "plan/SCOPE.md"
TASKS = "plan/tasks"
STAMP = "<!-- ordexa:inputs "


def inputs_digest(ctx):
    """sha256 of everything a view is computed from."""
    sources = [{"alias": s["alias"], "path": s["path"], "kind": s["kind"], "sha256": s["sha256"],
                "blocks": [b["id"] for b in s["blocks"]], "changed": [b["id"] for b in s.get("changed", [])]}
               for s in ctx.sources]
    return sha(canonical({"config": ctx.config, "sources": sources, "ledger": ctx.ledger.digest(False)}))


def body_hash(text):
    """Hash of a view without its inputs stamp."""
    return sha("\n".join(line for line in text.splitlines() if not line.startswith(STAMP)))


def _cell(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def _stamp(ctx):
    return "{}sha256:{} -->\n".format(STAMP, inputs_digest(ctx))


def render_scope(ctx):
    """SCOPE.md text and its body hash."""
    ledger = ctx.ledger
    used, excluded, uncovered = verify.coverage(ledger, ctx.sources)
    total = sum(len(s["blocks"]) for s in ctx.sources)
    requirements = ledger.of("requirement")
    closers = verify.closing_decisions(ledger)
    overturned = coord.overturned(ledger)
    out = ["# Scope", "",
           "Profile DELIVERY. The owner confirms this page with `ordexa review scope`; "
           "a chat confirmation is recorded, not verified.", "", "## Sources", ""]
    for source in ctx.sources:
        out.append("- {} = `{}` ({}, sha256:{}, {} blocks)".format(
            source["alias"], source["path"], source["kind"], source["sha256"][:12], len(source["blocks"])))
    out += ["", "Coverage: {} blocks: {} referenced by requirements, {} excluded, {} uncovered.".format(
        total, len(used), len(excluded), len(uncovered)), "", "## Requirements by priority", "",
        "| Priority | Count |", "|---|---|"]
    for priority in ("MUST", "SHOULD", "COULD"):
        out.append("| {} | {} |".format(priority, sum(1 for r in requirements if r.get("priority") == priority)))
    out += ["", "## Requirements", "", "| ID | Source IDs | Priority | Risk | Statement |", "|---|---|---|---|---|"]
    for req in requirements:
        out.append("| {} | {} | {} | {} | {} |".format(req["id"], _cell(", ".join(req.get("source_ids", [])) or "-"),
                                                     req.get("priority"), req.get("risk"), _cell(req.get("statement"))))
    out += ["", "## Exclusions (not requirements)", ""]
    titles = intake.heading_index(ctx.sources)
    for item in ledger.of("exclusion"):
        target = item.get("heading") or item.get("block")
        label = " ({})".format(titles[target]) if target in titles else ""
        out.append("- {} `{}`{}: {}".format(item["id"], target, label, _cell(item["reason"])))
    out += ["", "## Open items", ""]
    for item in ledger.of("open"):
        state = "closed by {} ({}, recorded, not verified)".format(
            closers[item["id"]]["id"], closers[item["id"]]["channel"]) if item["id"] in closers else "open"
        kind = "blocking" if item.get("blocking", True) else "non-blocking"
        out.append("- {} [{}, {}] on {}: {}".format(item["id"], kind, state, ", ".join(item["on"]),
                                                    _cell(item["text"])))
    for item in ledger.of("conflict"):
        out.append("- {} [conflict] on {}: {}".format(item["id"], ", ".join(item["on"]), _cell(item["text"])))
    out += ["", "## Assumptions (confirming this page confirms them)", ""]
    for item in ledger.of("assumption"):
        note = " (overturned by {})".format(overturned[item["id"]]["id"]) if item["id"] in overturned else ""
        out.append("- {} for {}{}: {}".format(item["id"], item["covers"], note, _cell(item["text"])))
    out += ["", "## External items", ""]
    for item in ledger.of("external"):
        out.append("- {} [{}] for {}: {}".format(item["id"], item["status"], ", ".join(item.get("for", [])) or "-",
                                                 _cell(item["text"])))
    out += ["", "## SHOULD / COULD without scenarios (not covered)", ""]
    for req in coord.uncovered_optional(ledger):
        out.append("- {} ({})".format(req["id"], req["priority"]))
    body = "\n".join(out) + "\n"
    return body + _stamp(ctx), body_hash(body)


def topo_order(ledger):
    """Tasks in dependency order; ties broken by ID."""
    tasks = {task["id"]: task for task in ledger.of("task")}
    done, order = set(), []
    while len(order) < len(tasks):
        ready = sorted(t for t in tasks if t not in done and all(
            d in done or d not in tasks for d in tasks[t].get("depends_on", [])))
        if not ready:
            ready = sorted(t for t in tasks if t not in done)[:1]
        done.add(ready[0])
        order.append(tasks[ready[0]])
    return order


def render_card(ctx, task, position, total):
    """One task card."""
    ledger = ctx.ledger
    reasons = coord.blockers(ledger, task)
    out = ["# {} {}".format(task["id"], _cell(task["outcome"])), "",
           "- Status: " + ("BLOCKED: " + "; ".join(reasons) if reasons else "TODO"),
           "- Order: {} of {}".format(position, total),
           "- Depends on: " + (", ".join(task.get("depends_on", [])) or "none"),
           "- Risk: " + task.get("risk", "normal"),
           "- Write scope: " + ", ".join("`{}`".format(p) for p in task["write_scope"]),
           "- Test support: " + (", ".join("`{}`".format(p) for p in task.get("test_support", [])) or "none")]
    if task.get("constrained_by"):
        out.append("- Constrained by: " + ", ".join(task["constrained_by"]))
    out += ["", "## Scenarios", "", "| ID | Token | Requirement | Title | Negative | Layer | Env | Repeat |",
            "|---|---|---|---|---|---|---|---|"]
    requirement_ids = []
    for sid in task.get("scenarios", []):
        sc = ledger.get("scenario", sid) or {}
        requirement_ids.append(sc.get("requirement"))
        out.append("| {} | {} | {} | {} | {} | {} | {} | {} |".format(
            sid, sc.get("token"), sc.get("requirement"), _cell(sc.get("title", "")),
            "yes" if sc.get("negative") else "no",
            sc.get("layer"), sc.get("env"), sc.get("repeat")))
    out += ["", "## Requirements", ""]
    for rid in sorted(set(r for r in requirement_ids + task.get("constrained_by", []) if r)):
        req = ledger.get("requirement", rid) or {}
        out.append("- {} ({}, {}): {}".format(rid, ", ".join(req.get("source_ids", [])) or "-", req.get("priority"),
                                              _cell(req.get("statement", ""))))
    out += ["", "## Next", "", "Building this task (`ordexa begin {}`) arrives in P1b.".format(task["id"]), ""]
    return "\n".join(out) + _stamp(ctx)


def render_all(ctx, with_cards):
    """Every view this project should have: {relative path: text}."""
    views = {SCOPE: render_scope(ctx)[0]}
    if with_cards:
        order = topo_order(ctx.ledger)
        for position, task in enumerate(order, 1):
            views["{}/{}.md".format(TASKS, task["id"])] = render_card(ctx, task, position, len(order))
    return views


def has_cards(ctx):
    """True once ``plan`` has written task cards."""
    folder = paths.contained(ctx.root, TASKS)
    return folder.is_dir() and any(folder.glob("T-*.md"))


def check(ctx):
    """E14 findings: sources changed since intake, or a view differs from its recomputation."""
    found = [Finding("E14", path, "source {}".format(why)) for path, why in intake.source_drift(ctx.root, ctx.sources)]
    if not paths.contained(ctx.root, SCOPE).is_file():
        return found
    expected = render_all(ctx, has_cards(ctx))
    for rel, text in sorted(expected.items()):
        target = paths.contained(ctx.root, rel)
        if not target.is_file():
            found.append(Finding("E14", rel, "view is missing"))
        elif paths.read_text(ctx.root, rel) != text:
            found.append(Finding("E14", rel, "view is out of date: ledger, config or sources changed since plan"))
    folder = paths.contained(ctx.root, TASKS)
    if folder.is_dir():
        for card in sorted(folder.glob("T-*.md")):
            rel = "{}/{}".format(TASKS, card.name)
            if rel not in expected:
                found.append(Finding("E14", rel, "card for a task that is no longer in the ledger"))
    return found


def _gate(ctx, codes):
    found = verify.run(ctx.ledger, ctx.sources, codes)
    if found:
        raise OrdexaError(found[0].code, found[0].location, found[0].message, findings=found)


def write_scope(ctx):
    """``plan --scope``: ledger integrity must hold; writes SCOPE.md."""
    _gate(ctx, verify.INTEGRITY)
    text, _body = render_scope(ctx)
    paths.write_text(ctx.root, SCOPE, text)
    return SCOPE


def write_plan(ctx):
    """``plan``: needs a confirmed scope and a clean ledger; writes SCOPE.md and all task cards."""
    if coord.state(ctx) not in ("SCOPED", "PLANNED"):
        raise OrdexaError("S01", SCOPE, "the scope is not confirmed for the current ledger")
    if not ctx.ledger.of("task"):
        raise OrdexaError("S01", "ledger", "there are no tasks to plan yet")
    _gate(ctx, ("E01", "E02", "E03", "E04", "E05", "E06", "E15"))
    views = render_all(ctx, True)
    folder = paths.contained(ctx.root, TASKS)
    if folder.is_dir():
        for card in folder.glob("T-*.md"):
            if "{}/{}".format(TASKS, card.name) not in views:
                paths.remove(ctx.root, "{}/{}".format(TASKS, card.name))
    for rel, text in views.items():
        paths.write_text(ctx.root, rel, text)
    return sorted(views)
