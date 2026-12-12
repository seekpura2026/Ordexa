"""Generated views: ``plan/SCOPE.md`` and ``plan/tasks/T-xxxx.md``, in the owner's language.

Views are read-only output. Every view ends with a stamp of the inputs digest (config,
source registry, ledger without reviews), so ``plan --check`` can recompute the views
and report any difference as E14. The scope confirmation binds to the hash of the
SCOPE.md body: everything above the meta marker. Below the marker sit the change summary
since the last review and the stamp; they do not affect the confirmation.
"""
from ordexa import coord, intake, verify
from ordexa.errors import Finding, OrdexaError
from ordexa.ledger import ALL, as_list, public
from ordexa.project import canonical, sha
from ordexa.util import paths
from ordexa.words import words

SCOPE = "plan/SCOPE.md"
TASKS = "plan/tasks"
STAMP = "<!-- ordexa:inputs "
META = "<!-- ordexa:meta (not part of the confirmed page) -->"
SNAPSHOT_KINDS = ("requirement", "open", "assumption", "decision", "conflict", "external", "reference", "exclusion")
COUNT = "#scenarios:"


def inputs_digest(ctx):
    """sha256 of everything a view is computed from (config ``python`` is the environment, not a plan input)."""
    sources = [{"alias": s["alias"], "path": s["path"], "kind": s["kind"], "sha256": s["sha256"],
                "blocks": [b["id"] for b in s["blocks"]], "changed": [b["id"] for b in s.get("changed", [])]}
               for s in ctx.sources]
    config = {key: value for key, value in ctx.config.items() if key != "python"}
    return sha(canonical({"config": config, "sources": sources, "ledger": ctx.ledger.digest(False)}))


def body_hash(text):
    """Hash of the part of a view above the meta marker (without the inputs stamp)."""
    body = text.split(META, 1)[0]
    return sha("\n".join(line for line in body.splitlines() if not line.startswith(STAMP)).rstrip())


def snapshot(ledger):
    """ID -> short content hash of requirements, items and exclusions, plus scenario counts per requirement."""
    found = {e["id"]: sha(canonical(public(e)))[:12] for kind in SNAPSHOT_KINDS for e in ledger.of(kind)}
    for req in ledger.of("requirement"):
        found[COUNT + req["id"]] = str(sum(1 for sc in ledger.of("scenario") if sc.get("requirement") == req["id"]))
    return found


def _cell(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def _stamp(ctx):
    return "{}sha256:{} -->\n".format(STAMP, inputs_digest(ctx))


def _targets(w, values):
    """Display a ``targets`` list: "*" and module names in words."""
    shown = [w["all"] if v == ALL else (v if v[:2] in ("R-",) else w["module"].format(v)) for v in as_list(values)]
    return ", ".join(shown) or "-"


def _lines(ctx, block_ids, w):
    """Cited blocks as ``alias:line`` ranges."""
    index = intake.block_index(ctx.sources)
    parts = []
    for ref in block_ids:
        if ref not in index:
            parts.append(ref)
            continue
        block, source, status = index[ref]
        span = str(block["line"]) if block["end"] <= block["line"] else "{}-{}".format(block["line"], block["end"])
        parts.append("{}:{}{}".format(source["alias"], span, w["changed_block"] if status == "changed" else ""))
    return ", ".join(parts) or "-"


def _changes(ctx, w):
    """The change section: last verdict and quote, and entries added, removed or changed since."""
    reviews = coord.scope_reviews(ctx.ledger)
    out = ["## " + w["changes"], ""]
    if not reviews:
        return out + [w["no_review"]]
    last = reviews[-1]
    out.append(w["last"].format(last["id"], last["verdict"], last["channel"], _cell(last.get("quote", ""))))
    if "snapshot" not in last:
        return out + ["", w["no_snapshot"]]
    old, new = last["snapshot"], snapshot(ctx.ledger)
    keys = [k for k in set(old) | set(new) if not k.startswith(COUNT)]
    groups = [(w["added"], sorted(k for k in keys if k not in old)),
              (w["removed"], sorted(k for k in keys if k not in new)),
              (w["modified"], sorted(k for k in keys if k in old and k in new and new[k] != old[k]))]
    lines = ["- {}: {}".format(label, ", ".join(ids)) for label, ids in groups if ids]
    counts = ["{} {}→{}".format(k[len(COUNT):], old.get(k, "0"), new.get(k, "0"))
              for k in sorted(set(old) | set(new)) if k.startswith(COUNT) and old.get(k, "0") != new.get(k, "0")]
    if counts:
        lines.append("- {}: {}".format(w["count_changed"], ", ".join(counts)))
    return out + [""] + (lines or [w["no_change"]])


def render_scope(ctx):
    """SCOPE.md text and its body hash."""
    ledger, w = ctx.ledger, words(ctx.config)
    used, excluded, uncovered = verify.coverage(ledger, ctx.sources)
    total = sum(len(s["blocks"]) for s in ctx.sources)
    requirements = ledger.of("requirement")
    scenarios = ledger.of("scenario")
    closers = verify.closing_decisions(ledger)
    flipped = coord.overturned(ledger)
    out = ["# " + w["scope"], "", w["intro"], "", "## " + w["sources"], ""]
    for source in ctx.sources:
        out.append("- {} = `{}` ({}, sha256:{}, {} {})".format(source["alias"], source["path"], source["kind"],
                                                             source["sha256"][:12], len(source["blocks"]), w["blocks"]))
    out += ["", w["coverage"].format(total, len(used), len(excluded), len(uncovered)), "",
            "## " + w["by_priority"], "", "| {} | {} |".format(w["priority"], w["count"]), "|---|---|"]
    for priority in ("MUST", "SHOULD", "COULD"):
        out.append("| {} | {} |".format(priority, sum(1 for r in requirements if r.get("priority") == priority)))
    out += ["", "## " + w["requirements"], "", w["req_note"], "", w["req_head"], "|---|---|---|---|---|---|---|"]
    for req in requirements:
        marks = {"assumed": w["assumed"], "owner": w["owner_set"]}
        priority = req.get("priority") + marks.get(req.get("priority_source"), "")
        count = sum(1 for sc in scenarios if sc.get("requirement") == req["id"])
        out.append("| {} | {} | {} | {} | {} | {} | {} |".format(
            req["id"], _cell(", ".join(req.get("source_ids", [])) or "-"), priority, req.get("risk"),
            _lines(ctx, req.get("blocks", []), w), count, _cell(req.get("statement"))))
    out += ["", "## " + w["exclusions"], ""]
    headings = intake.heading_index(ctx.sources)
    for item in ledger.of("exclusion"):
        target = item.get("heading") or item.get("block")
        label = " ({})".format(headings[target]["title"]) if target in headings else ""
        out.append("- {} `{}`{}: {}".format(item["id"], target, label, _cell(item["reason"])))
    out += ["", "## " + w["opens"], ""]
    for item in ledger.of("open"):
        closer = closers.get(item["id"])
        state = w["closed"].format(closer["id"], closer["channel"]) if closer else w["open"]
        kind = w["blocking"] if item.get("blocking", True) else w["non_blocking"]
        out.append("- {} [{}, {}] {} {}: {}".format(item["id"], kind, state, w["on"], _targets(w, item["on"]),
                                                   _cell(item["text"])))
    for item in ledger.of("conflict"):
        out.append("- {} [{}] {} {}: {}".format(item["id"], w["conflict"], w["on"], _targets(w, item["on"]),
                                               _cell(item["text"])))
    out += ["", "## " + w["assumptions"], ""]
    for item in ledger.of("assumption"):
        note = w["overturned"].format(flipped[item["id"]]["id"]) if item["id"] in flipped else ""
        out.append("- {} {} {}{}: {}".format(item["id"], w["for"], ", ".join(as_list(item["covers"])), note,
                                            _cell(item["text"])))
    out += ["", "## " + w["references"], ""]
    for item in ledger.of("reference"):
        kind = w["blocking"] if item.get("blocking") else w["non_blocking"]
        covered = " ({} {})".format(w["covers_blocks"], _lines(ctx, item["blocks"], w)) if item.get("blocks") else ""
        out.append("- {} [{}, {}] {} {}; {} {}: “{}”{}".format(
            item["id"], item["status"], kind, w["points_to"], _cell(item["target"]), w["on"],
            _targets(w, item.get("on")), _cell(item["text"]), covered))
    out += ["", "## " + w["externals"], ""]
    for item in ledger.of("external"):
        out.append("- {} [{}] {} {}: {}".format(item["id"], item["status"], w["for"],
                                               ", ".join(item.get("for", [])) or "-", _cell(item["text"])))
    out += ["", "## " + w["uncovered"], ""]
    for req in coord.uncovered_optional(ledger):
        out.append("- {} ({})".format(req["id"], req["priority"]))
    out += ["", "## " + w["appendix"], ""]
    for req in requirements:
        titles = ["{} {}".format(sc["id"], _cell(sc["title"]))
                  for sc in scenarios if sc.get("requirement") == req["id"]]
        if titles:
            out.append("- {}: {}".format(req["id"], "; ".join(titles)))
    body = "\n".join(out) + "\n"
    text = body + "\n" + META + "\n\n" + "\n".join(_changes(ctx, w)) + "\n" + _stamp(ctx)
    return text, body_hash(body)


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


def render_card(ctx, task, position, total, statuses):
    """One task card."""
    ledger, w = ctx.ledger, words(ctx.config)
    state, reason = statuses[task["id"]]
    out = ["# {} {}".format(task["id"], _cell(task["outcome"])), "",
           "- {}: {}{}".format(w["status"], w[state], ": " + reason if reason else ""),
           "- {}: {} / {}".format(w["order"], position, total),
           "- {}: {}".format(w["depends"], ", ".join(task.get("depends_on", [])) or w["none"]),
           "- {}: {}".format(w["risk"], task.get("risk", "normal")),
           "- {}: {}".format(w["write_scope"], ", ".join("`{}`".format(p) for p in task["write_scope"])),
           "- {}: {}".format(w["test_support"],
                             ", ".join("`{}`".format(p) for p in task.get("test_support", [])) or w["none"])]
    if task.get("constrained_by"):
        out.append("- {}: {}".format(w["constrained"], ", ".join(task["constrained_by"])))
    out += ["", "## " + w["scenarios"], "", w["sc_head"], "|---|---|---|---|---|---|---|---|"]
    for sid in task.get("scenarios", []):
        sc = ledger.get("scenario", sid) or {}
        out.append("| {} | {} | {} | {} | {} | {} | {} | {} |".format(
            sid, sc.get("token"), sc.get("requirement"), _cell(sc.get("title", "")),
            w["yes"] if sc.get("negative") else w["no"], sc.get("layer"), sc.get("env"), sc.get("repeat")))
    details = [ledger.get("scenario", sid) or {} for sid in task.get("scenarios", [])]
    lines = ["- {}: {}".format(sc["id"], w["gwt"].format(_cell(sc["given"]), _cell(sc["when"]), _cell(sc["then"])))
             for sc in details if sc.get("given") and sc.get("when") and sc.get("then")]
    if lines:
        out += [""] + lines
    out += ["", "## " + w["requirements"], ""]
    for rid in sorted(coord.task_requirements(ledger, task)):
        req = ledger.get("requirement", rid) or {}
        out.append("- {} ({}, {}): {}".format(rid, ", ".join(req.get("source_ids", [])) or "-", req.get("priority"),
                                              _cell(req.get("statement", ""))))
    items = coord.affecting(ledger, task)
    if items:
        out += ["", "## " + w["affecting"], ""]
        out += ["- {}: {}".format(item["id"], _cell(item["text"])) for item in items]
    out += ["", "## " + w["next"], "", w["next_text"].format(task["id"]), ""]
    return "\n".join(out) + _stamp(ctx)


def render_all(ctx, with_cards):
    """Every view this project should have: {relative path: text}."""
    views = {SCOPE: render_scope(ctx)[0]}
    if with_cards:
        order = topo_order(ctx.ledger)
        statuses = coord.task_statuses(ctx.ledger, words(ctx.config))
        for position, task in enumerate(order, 1):
            views["{}/{}.md".format(TASKS, task["id"])] = render_card(ctx, task, position, len(order), statuses)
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
    paths.write_text(ctx.root, SCOPE, render_scope(ctx)[0])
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
