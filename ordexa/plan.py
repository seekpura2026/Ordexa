"""Generated views: ``plan/SCOPE.md`` and ``plan/tasks/T-xxxx.md``, in the owner's language.

Views are read-only output. Every view ends with a stamp of the inputs digest (config,
source registry, ledger without reviews), so ``plan --check`` can recompute the views
and report any difference as E14. The scope confirmation binds to the hash of the
SCOPE.md body: everything above the meta marker. Below the marker sit the change summary
since the last review and the stamp; they do not affect the confirmation.
"""
from ordexa import coord, intake, omissions, verify
from ordexa.errors import Finding, OrdexaError
from ordexa.ledger import ALL, as_list, corrected, effective_repeat, scenario_runs
from ordexa.project import canonical, sha
from ordexa.util import paths
from ordexa.words import words

SCOPE = "plan/SCOPE.md"
TASKS = "plan/tasks"
STAMP = "<!-- ordexa:inputs "
META = "<!-- ordexa:meta (not part of the confirmed page) -->"
VISIBLE = {  # owner-visible fields per kind: what the review snapshot keeps and the change list compares
    "requirement": ("statement", "priority", "priority_source", "risk", "risk_source", "source_ids", "blocks",
                    "deferred"),
    "scenario": ("requirement", "title"),
    "open": ("text", "on", "blocking", "blocks", "status"),
    "conflict": ("text", "on", "blocks", "blocking", "status"),
    "assumption": ("text", "covers"),
    "decision": ("text", "quote", "channel", "closes", "overturns", "amends", "on"),
    "external": ("text", "status", "for", "deferred"),
    "reference": ("text", "target", "on", "blocking", "status", "blocks"),
    "exclusion": ("heading", "block", "reason"),
    "omission": ("check", "covered_by", "open", "na"),
}
COUNT = "#scenarios:"
PRIORITIES = ("MUST", "SHOULD", "COULD")


def inputs_digest(ctx):
    """sha256 of everything a view is computed from (config ``python`` and ``tmp`` are environment, not inputs)."""
    sources = [{"alias": s["alias"], "path": s["path"], "kind": s["kind"], "sha256": s["sha256"],
                "blocks": [b["id"] for b in s["blocks"]], "changed": [b["id"] for b in s.get("changed", [])]}
               for s in ctx.sources]
    config = {key: value for key, value in ctx.config.items() if key not in ("python", "tmp")}
    return sha(canonical({"config": config, "sources": sources, "ledger": ctx.ledger.digest(False)}))


def body_hash(text):
    """Hash of the part of a view above the meta marker (without the inputs stamp)."""
    body = text.split(META, 1)[0]
    return sha("\n".join(line for line in body.splitlines() if not line.startswith(STAMP)).rstrip())


def snapshot(ledger):
    """ID -> owner-visible fields of every page entry, plus scenario counts per requirement (stored in reviews)."""
    found = {e["id"]: {f: e.get(f) for f in fields if e.get(f) not in (None, [])}
             for kind, fields in VISIBLE.items() for e in ledger.of(kind) if e.get("class") != "process"}
    found.update({i: dict(found.get(i, {}), closed_by=d["id"]) for i, d in verify.closing_decisions(ledger).items()})
    found.update({a: dict(found.get(a, {}), overturned_by=d["id"]) for a, d in coord.overturned(ledger).items()})
    for req in ledger.of("requirement"):
        found[COUNT + req["id"]] = str(sum(1 for sc in ledger.of("scenario") if sc.get("requirement") == req["id"]))
    return found


def _summary(fields):
    """The one-line text of a snapshot entry."""
    for key in ("statement", "title", "text", "reason", "check"):
        if fields.get(key):
            return _cell(fields[key])
    return ""


def _show(value):
    return _cell(", ".join(value) if isinstance(value, list) else value) if value not in (None, []) else "-"


def _value(ctx, w, field, value):
    """A changed field's value: cited blocks as source lines, everything else as text."""
    return _lines(ctx, as_list(value), w) if field in ("blocks", "block") and value else _show(value)


def _cell(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def _stamp(ctx):
    return "{}sha256:{} -->\n".format(STAMP, inputs_digest(ctx))


def _targets(w, values):
    """Display a ``targets`` list: "*" and module names in words."""
    shown = [w["all"] if v == ALL else (v if v[:2] in ("R-",) else w["module"].format(v)) for v in as_list(values)]
    return ", ".join(shown) or "-"


def _span(block, source):
    return "{}:{}".format(source["alias"], block["line"] if block["end"] <= block["line"] else "{}-{}".format(
        block["line"], block["end"]))


def _lines(ctx, block_ids, w):
    """Cited blocks as ``alias:line`` ranges; a changed block shows its successor's location, a heading renamed on its
    way, and a chain end under an exclusion (P2b-2 §3.6)."""
    index, excluder = intake.block_index(ctx.sources), verify.excluding(ctx.ledger, ctx.sources)
    names = {r["old"]: r for s in ctx.sources for r in s.get("renamed", [])}
    parts = []
    for ref in block_ids:
        if ref not in index:
            parts.append(ref)
            continue
        block, source, status = index[ref]
        end, links = ctx.ledger.chain(ref)
        mark = w["changed_block"] if status == "changed" and not links else w["changed_to"].format(
            _span(*index[end][:2]) if end in index else "-") if status == "changed" else ""
        mark += "".join(w["renamed_mark"].format(names[x["heading"]]["old_title"], names[x["heading"]]["new_title"])
                        for x in links[:1] if x["heading"] in names)
        mark += w["under_ex"].format(excluder[end]["id"]) if end in excluder and links else ""
        parts.append(_span(block, source) + mark)
    return ", ".join(parts) or "-"


def source_changes(ctx, w):
    """What was registered after the last confirmed page (P2b-2 §3.6): edited, moved and deleted blocks, renamed
    headings and new blocks under excluded headings; [] when nothing (or no confirmation stored the hashes)."""
    confirmed = [r for r in coord.scope_reviews(ctx.ledger) if r.get("verdict") == "confirmed"]
    seen = (confirmed[-1].get("bound") or {}).get("sources") if confirmed else None
    excluder, index, out = verify.excluding(ctx.ledger, ctx.sources), intake.block_index(ctx.sources), []
    for source in [s for s in ctx.sources if seen is not None and seen.get(s["alias"]) != s["sha256"]]:
        order = source.get("registrations") or [source["sha256"]]
        after = set(order[order.index(seen[source["alias"]]) + 1:] if seen.get(source["alias"]) in order else order)
        for c in [c for c in source.get("changed", []) if c.get("at") in after]:
            new = index.get(c.get("successor"), (None,))[0]
            if new and intake.edited(c["how"]):
                out.append(w["src_edited"].format(_span(c, source), _cell(intake.preview(c["text"], 60)), _cell(
                    intake.preview(new["text"], 60))))
            elif new and c["how"] == "exact-moved":
                out.append(w["src_moved"].format(_span(c, source), _span(new, source), _cell(intake.preview(
                    c["text"], 60))))
            elif not new:
                out.append(w["src_deleted"].format(_span(c, source), _cell(intake.preview(c["text"], 60))))
        out += [w["src_renamed"].format(_cell(r["old_title"]), _cell(r["new_title"])) for r in source.get(
            "renamed", []) if r.get("at") in after]
        out += [w["src_new_ex"].format(_span(b, source), _cell(intake.preview(b["text"], 60))) for b in
                intake.appeared(source, after) if b["id"] in excluder]
    return ["- " + x for x in out]


def _changes(ctx, w):
    """The change section: last verdict and quote, then every page entry added, removed or changed since."""
    reviews = coord.scope_reviews(ctx.ledger)
    out = ["## " + w["changes"], ""]
    if not reviews:
        return out + [w["no_review"]]
    last = reviews[-1]
    out.append(w["last"].format(last["id"], last["verdict"], last["channel"], _cell(last.get("quote", ""))))
    old, new = last.get("snapshot", {}), snapshot(ctx.ledger)
    if not old or any(isinstance(v, str) for k, v in old.items() if not k.startswith(COUNT)):
        return out + ["", w["no_snapshot"]]
    lines = []
    for key in sorted(k for k in set(old) | set(new) if not k.startswith(COUNT)):
        if key not in old:
            lines.append("- {} {}：{}".format(w["added"], key, _summary(new[key])))
        elif key not in new:
            lines.append("- {} {}：{}".format(w["removed"], key, _summary(old[key])))
        elif old[key] != new[key]:
            diffs = ["{}：{} → {}".format(w.get("fields", {}).get(f, f), _value(ctx, w, f, old[key].get(f)),
                                         _value(ctx, w, f, new[key].get(f)))
                     for f in sorted(set(old[key]) | set(new[key])) if old[key].get(f) != new[key].get(f)]
            lines.append("- {} {}：{}".format(w["modified"], key, "；".join(diffs)))
    counts = ["{} {}→{}".format(k[len(COUNT):], old.get(k, "0"), new.get(k, "0"))
              for k in sorted(set(old) | set(new)) if k.startswith(COUNT) and old.get(k, "0") != new.get(k, "0")]
    if counts:
        lines.append("- {}: {}".format(w["count_changed"], ", ".join(counts)))
    was = (last.get("omissions") or {}).get("list")
    lines += [] if was == omissions.stamp() else ["- " + (w["om_changed"].format(was, omissions.stamp()) if was else
                                                           w["om_new"])]
    return out + [""] + (lines or [w["no_change"]])


def _ref(ledger, ident, w):
    """An ID, marked when the entry is withdrawn."""
    return ident + (w["withdrawn"] if ledger.by_id.get(ident, {}).get("withdrawn") else "")


def _decision_line(ledger, decision, w):
    """One decision: channel, text, quote, and what it does."""
    effects = ["{} {}".format(w["d_" + field], ", ".join(_ref(ledger, i, w) for i in as_list(decision.get(field))))
               for field in ("closes", "overturns", "amends") if as_list(decision.get(field))]
    if decision.get("on"):
        effects.append("{} {}".format(w["d_on"], ", ".join(_ref(ledger, i, w) if i[:2] == "R-" else
                                                          _targets(w, [i]) for i in as_list(decision["on"]))))
    fixer = corrected(ledger).get(decision["id"])
    effects += [w["corrected"].format(fixer["id"])] if fixer else []
    if decision.get("hold") is not None:
        effects.append(w["releases"] if not decision["hold"] else w["released"] if fixer else w["holds"])
    return "- {} [{}]：{}；{}“{}”{}".format(decision["id"], decision["channel"], _cell(decision["text"]).rstrip("。"),
                                         w["quote_label"], _cell(decision["quote"]),
                                         "；" + "；".join(effects) if effects else "")


def risk_text(req, w):
    """A requirement's risk, marked （默认） when defaulted and （负责人定） when the owner set it (P2a-1)."""
    return "{}{}{}".format(req.get("risk"), w["default_mark"] if "risk" in req.get("defaulted", []) else "",
                           w["owner_set"] if req.get("risk_source") == "owner" else "")


def render_scope(ctx):
    """SCOPE.md text and its body hash."""
    ledger, w = ctx.ledger, words(ctx.config)
    used, excluded, uncovered, split = verify.coverage(ledger, ctx.sources)
    total = sum(len(s["blocks"]) for s in ctx.sources)
    requirements, scenarios = ledger.of("requirement"), ledger.of("scenario")
    closers, flipped = verify.closing_decisions(ledger), coord.overturned(ledger)
    amended = {a: d for d in ledger.of("decision") for a in d.get("amends", [])}
    marked = {req["id"]: (mark, detail) for req, mark, detail in verify.marks(ledger, ctx.sources)}
    out = ["# " + w["scope"], "", w["intro"]] + ["", w["demo"]] * (ctx.config.get("profile") == "DEMO") + [
        "", "## " + w["sources"], ""]  # a switch changes the page: the owner confirms again (P2c-2 §2.7)
    out += ["- {} = `{}` ({}, sha256:{}, {} {})".format(s["alias"], s["path"], s["kind"], s["sha256"][:12],
                                                       len(s["blocks"]), w["blocks"]) for s in ctx.sources]
    out += ["", w["coverage"].format(total, split["requirement"], split["reference"], split["open"], len(excluded),
                                     len(uncovered)) + (w["carried"].format(split["carried"]) if split["carried"]
                                                        else ""), "",
            "## " + w["by_priority"], "", "| {} | {} |".format(w["priority"], w["count"]), "|---|---|"]
    out += ["| {} | {} |".format(p, sum(1 for r in requirements if r.get("priority") == p)) for p in PRIORITIES]
    out += ["", "## " + w["requirements"], "", w["req_note"], "", w["req_head"], "|---|---|---|---|---|---|---|"]
    retired = [r for r in ledger.entries if r["_entity"] == "requirement" and r.get("withdrawn")]
    for req in requirements + retired:
        marks = {"assumed": w["assumed"], "owner": w["owner_set"]}
        priority = req.get("priority") + marks.get(req.get("priority_source"), "")
        count = w["deferred_cell"] if req.get("deferred") else \
            sum(1 for sc in scenarios if sc.get("requirement") == req["id"])
        statement = _cell(req.get("statement")) + (w[marked[req["id"]][0]] if req["id"] in marked else "") + (
            w["withdrawn"] if req.get("withdrawn") else "")
        out.append("| {} | {} | {} | {} | {} | {} | {} |".format(
            req["id"], _cell(", ".join(req.get("source_ids", [])) or "-"), priority, risk_text(req, w),
            _lines(ctx, req.get("blocks", []), w), count, statement))
    out += ["", "## " + w["deferrals"], ""] + ["- {} ({})：{}；{}：{}".format(
        item["id"], item.get("priority") or w["external_label"],
        _cell(item.get("statement") or item["text"]).rstrip("。"),
        w["reason"], _cell(item["deferred"])) for item in requirements + ledger.of("external") if item.get("deferred")]
    out += ["", "## " + w["exclusions"], ""]
    headings = intake.heading_index(ctx.sources)
    names = {r["old"]: r for s in ctx.sources for r in s.get("renamed", [])}
    for item, target in [(x, x.get("heading") or x.get("block")) for x in ledger.of("exclusion")]:
        links = ledger.chain(item["block"])[1][:1] if item.get("block") else []
        out.append("- {} `{}`{}{}: {}".format(item["id"], target, " ({})".format(headings[target]["title"]) if target
                                              in headings else "", "".join(w["renamed_mark"].format(
                                                  names[x["heading"]]["old_title"], names[x["heading"]]["new_title"])
                                                  for x in links if x["heading"] in names), _cell(item["reason"])))
    out += ["", "## " + w["opens"], ""]
    answers = coord.answered(ledger)
    for item in ledger.of("open") + ledger.of("conflict"):
        closer = closers.get(item["id"])
        state = w["closed"].format(closer["id"], _cell(closer["text"])) if closer else w["open"]
        tags = [w["conflict"]] if item["type"] == "conflict" else []
        tags += [] if closer else [w["blocking"] if item.get("blocking", True) else w["non_blocking"]]
        cited = " ({} {})".format(w["covers_blocks"], _lines(ctx, item["blocks"], w)) if item.get("blocks") else ""
        out.append("- {} [{}] {} {}: {}{}".format(item["id"], ", ".join(tags + [state]), w["on"],
                                                 _targets(w, item["on"]), _cell(item["text"]), cited))
        out += ["  - {}{}: {}".format(a["id"], w["answered"].format(answers[a["id"]]["id"]), _cell(a["text"]))
                for a in ledger.of("assumption") if a["id"] in answers and item["id"] in as_list(a.get("covers"))
                and closer]  # under the closed item only (P5)
    out += ["", "## " + w["assumptions"], ""]
    for item in ledger.of("assumption"):
        if item["id"] not in flipped and not (item["id"] in answers and set(as_list(item.get("covers"))) <= set(
                closers)):  # it stays while it still covers an open item (P5)
            note = w["amended"].format(amended[item["id"]]["id"]) if item["id"] in amended else ""
            out.append("- {} {} {}{}: {}".format(item["id"], w["for"], ", ".join(as_list(item["covers"])), note,
                                                _cell(item["text"])))
    out += ["", "## " + w["overturned_head"], ""] + ["- {}: {}；{}".format(item["id"], _cell(item["text"]), w[
        "overturned"].format(flipped[item["id"]]["id"], _cell(flipped[item["id"]]["text"])))
        for item in ledger.of("assumption") if item["id"] in flipped]
    out += ["", "## " + w["decisions"], ""]
    out += [_decision_line(ledger, d, w) for d in ledger.of("decision") if d.get("class") != "process"]
    out += ["", "## " + w["references"], ""]
    for item in ledger.of("reference"):
        kind = w["blocking"] if item.get("blocking") else w["non_blocking"]
        cited = " ({} {})".format(w["covers_blocks"], _lines(ctx, item["blocks"], w)) if item.get("blocks") else ""
        out.append("- {} [{}, {}] {} {}; {} {}: “{}”{}".format(
            item["id"], item["status"], kind, w["points_to"], _cell(item["target"]), w["on"],
            _targets(w, item.get("on")), _cell(item["text"]), cited))
    out += ["", "## " + w["externals"], ""] + ["- {} [{}] {} {}: {}".format(
        item["id"], item["status"] + (", " + w["deferred_cell"] if item.get("deferred") else ""), w["for"], ", ".join(
            item.get("for", [])) or "-", _cell(item["text"])) for item in ledger.of("external")]  # M5
    out += [""] + omissions.section(ledger, ctx.sources, w)
    titles = {req["id"]: ["{} {}".format(sc["id"], _cell(sc["title"])) for sc in scenarios
                          if sc.get("requirement") == req["id"]] for req in requirements}
    out += ["", "## " + w["appendix"], ""] + ["- {}: {}".format(r, "; ".join(t)) for r, t in titles.items() if t]
    out += ["", "## " + w["rewrites"], ""]
    for req in [r for r in requirements if r["id"] in marked]:
        mark, detail = marked[req["id"]]
        source = w["extra_note"].format(*detail.split(" ", 1)) if mark == "extra" else "{}“{}”".format(
            w["source_label"], _cell(detail))
        out.append("- {}{}：{}“{}”；{}".format(req["id"], w[mark], w["statement_label"], _cell(req["statement"]), source))
    from ordexa import secrets  # the page never quotes a secret-shaped match (P2c-2b item 2)
    body = secrets.redact("\n".join(out) + "\n")
    moved = source_changes(ctx, w)  # after the marker: a confirmation would empty it (P2b-2 §3.6)
    text = body + "\n" + META + "\n\n" + "\n".join(_changes(ctx, w) + (["", "## " + w["src_changes"], ""] + moved if
                                                                       moved else [])) + "\n" + _stamp(ctx)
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


def scenario_row(ledger, sid, w):
    """One scenario's table row, shared by cards and review packages: the runs per stage with their source (S1);
    an env=live scenario shows 1 (P3-live v1: never repeated or amplified)."""
    sc = ledger.get("scenario", sid, withdrawn=True) or {}
    marked = {f: "{}{}".format(sc.get(f), w["default_mark"] if f in sc.get("defaulted", []) else "")
              for f in ("layer", "env")}
    req = ledger.get("requirement", sc.get("requirement"), withdrawn=True) or {}
    if sc.get("env") == "live":
        marked["repeat"] = "{}{}".format(scenario_runs(sc, req), w["repeat_live"])
    else:
        marked["repeat"] = "{}{}".format(effective_repeat(sc, req), w["repeat_risk"] if req.get("risk") == "high" and (
            effective_repeat(sc, req) > (sc.get("repeat") or 1) or "repeat" in sc.get("defaulted", [])) else w[
                "default_mark"] if "repeat" in sc.get("defaulted", []) else w["repeat_set"])  # as runs use it (S1)
    return "| {} | {} | {} | {} | {} | {} | {} | {} |".format(
        sid, sc.get("token"), sc.get("requirement"), _cell(sc.get("title", "")) + (
            w["retired"] if sc.get("withdrawn") else ""),
        w["yes"] if sc.get("negative") else w["no"], marked["layer"], marked["env"], marked["repeat"])


def affecting_lines(ledger, items, w, labels=True):
    """Lines for OPEN items, conflicts, references, assumptions and decisions, shared by cards and review packages."""
    out, closers, flipped = [], verify.closing_decisions(ledger), coord.overturned(ledger)
    for item in items:
        if item["type"] == "decision":
            out.append(_decision_line(ledger, item, w))
            continue
        if item["id"] in closers:
            state = " ({})".format(w["closed"].format(closers[item["id"]]["id"], "").rstrip("：: "))
        elif item["id"] in flipped:
            state = " ({})".format(w["overturned"].format(flipped[item["id"]]["id"], "").rstrip("：: "))
        elif item["id"] in coord.answered(ledger) and set(as_list(item.get("covers"))) <= set(closers):
            state = w["answered"].format(coord.answered(ledger)[item["id"]]["id"])  # as the scope page (H4-07)
        else:  # an assumption confirmed with the page, by which review (PF-07); not in the package digest (P2a-1b)
            state = "" if not labels else next((w["confirmed_by"].format(r["id"]) for r in reversed(
                coord.scope_reviews(ledger)) if r.get("verdict") == "confirmed" and item["id"] in r.get("covers", [])),
                "")
        out.append("- {}{}: {}".format(item["id"], state, _cell(item["text"])))
    return out


def requirement_groups(ctx, task, labels=True, content=False):
    """The review package's requirement section (P2a-1): per requirement of the task's scenarios and constraints, the
    statement with marks, each cited block in full (once; its effective text, and for an edit the old text under
    it), the scope decisions and assumptions in effect on it, then its scenarios. The package's .json keeps its
    digest; review task compares it. ``content``: each block as its hashed text only (P2b-2 §3.7)."""
    ledger, w = ctx.ledger, words(ctx.config)
    index, marked = intake.block_index(ctx.sources), {r["id"]: m for r, m, _d in verify.marks(ledger, ctx.sources)}
    scenarios = [ledger.get("scenario", s, withdrawn=True) or {"id": s} for s in task.get("scenarios", [])]
    flipped, printed = coord.overturned(ledger), {}
    out = ["## Requirements, source text and scenarios", ""]
    for rid in sorted({s.get("requirement") for s in scenarios} - {None} | set(task.get("constrained_by", []))):
        req = ledger.get("requirement", rid, withdrawn=True) or {}
        out += ["### {} ({}, {}, risk {}){}".format(rid, _cell(", ".join(req.get("source_ids", [])) or "-"), req.get(
            "priority"), risk_text(req, w), w["withdrawn"] if req.get("withdrawn") else ""), "",
                "Statement: " + _cell(req.get("statement", "")) + (w[marked[rid]] if rid in marked else ""), ""]
        for ref in req.get("blocks", []):
            end, links = ledger.chain(ref)
            key = end if end in index else ref
            if key in printed or key not in index:
                out += ["- Block {}: {}".format("" if content else ref, "printed under {} above".format(printed[
                    key]) if key in printed else "not in the registered sources"), ""]
                continue
            block, source, status = index[key]
            printed[key] = rid
            if content:
                out += ["- " + intake.texts(block)[2], ""]
                continue
            out += ["- Block {} ({}:{}){}:".format(key, source["path"], block["line"] if block["end"] <= block[
                "line"] else "{}-{}".format(block["line"], block["end"]), w["changed_block"] if status == "changed"
                else ""), ""] + ["  > " + line for line in block["text"].splitlines()] + [""]
            if any(intake.edited(link["how"]) for link in links):
                out += ["  Old text ({}):".format(ref), ""] + ["  > " + x for x in links[0]["text"].splitlines()] + [""]
        items = [i for i in coord.affecting(ledger, {"id": "", "constrained_by": [rid]}) if i["type"] == "assumption"
                 and i["id"] not in flipped or i["type"] == "decision" and i.get("class", "scope") == "scope"]
        items += [d for d in ledger.of("decision") if req.get("withdrawn") and rid in as_list(d.get("on")) and d.get(
            "class", "scope") == "scope"]  # why a withdrawn requirement left (P2a-1b)
        out += ["Decisions and assumptions in effect:", ""] + (affecting_lines(ledger, items, w, labels) or [
            "- none"]) + [""]
        mine = [s for s in scenarios if s.get("requirement") == rid]
        rows = [scenario_row(ledger, s["id"], w) for s in mine] + [""] + ["- {}: {}".format(s["id"], w["gwt"].format(
            *(_cell(s.get(f) or "-") for f in ("given", "when", "then")))) for s in mine]
        out += [w["sc_head"], "|---|---|---|---|---|---|---|---|"] + rows + [""] if mine else [
            "(no scenarios of this task)", ""]
    return out


def package_digest(ctx, task):
    """sha256 of the package's requirement section without the confirmation labels (stored in the package .json)."""
    return sha("\n".join(requirement_groups(ctx, task, labels=False, content=True) + [
        a["id"] for a in ctx.ledger.of("amendment")]))  # and the amendments (P2b-1 §4.4)


def render_card(ctx, task, position, total, statuses):
    """One task card."""
    ledger, w = ctx.ledger, words(ctx.config)
    state, reason = statuses[task["id"]]
    out = ["# {} {}".format(task["id"], _cell(task["outcome"])), "", w["card_note"], ""]
    if state != "TODO":  # cards read the ledger only: a DONE task's lines are worded conditionally (H2-01, HF-07)
        reason = w["if_open"] + reason + w["if_done"] if state == "BLOCKED" and ledger.stale(task) else reason
        out.append("- {}: {}{}".format(w["card_" + state], reason, w["wait_done"] if state == "WAITING" else ""))
    risk, source = ledger.risk(task)
    source = (w["risk_begin"] if source == "begin " + task["id"] else w["risk_begin_of"].format(source[6:])) if (
        source or "").startswith("begin ") else w["risk_from"].format(source) + (w["owner_set"] if (ledger.get(
            "requirement", source) or {}).get("risk_source") == "owner" else "") if source else ""
    out += ["- {}: {} / {}".format(w["order"], position, total), "- {}: {}".format(w["milestone"], task.get(
        "milestone") or "M1"),
           "- {}: {}".format(w["depends"], ", ".join(task.get("depends_on", [])) or w["none"]),
           "- {}: {}{}".format(w["risk"], risk, source),
           "- {}: {}".format(w["write_scope"], ", ".join("`{}`".format(p) for p in task["write_scope"])),
           "- {}: {}".format(w["test_support"],
                             ", ".join("`{}`".format(p) for p in task.get("test_support", [])) or w["none"])]
    out += ["- {}: {}".format(w["constrained"], ", ".join(c)) for c in [task.get("constrained_by")] if c]
    out += ["", "## " + w["scenarios"], "", w["sc_head"], "|---|---|---|---|---|---|---|---|"]
    out += [scenario_row(ledger, sid, w) for sid in task.get("scenarios", [])]
    details = [ledger.get("scenario", sid) or {} for sid in task.get("scenarios", [])]
    lines = ["- {}: {}".format(sc["id"], w["gwt"].format(_cell(sc["given"]), _cell(sc["when"]), _cell(sc["then"])))
             for sc in details if sc.get("given") and sc.get("when") and sc.get("then")]
    if lines:
        out += [""] + lines
    out += ["", "## " + w["requirements"], "", "（{}）".format("; ".join("{} = {}".format(s["alias"], s["path"])
                                                                  for s in ctx.sources)), ""]
    for rid in sorted(ledger.requirements_of(task)):
        req = ledger.get("requirement", rid) or {}
        out.append("- {} ({}, {}): {} ({})".format(rid, ", ".join(req.get("source_ids", [])) or "-", req.get(
            "priority"), _cell(req.get("statement", "")), _lines(ctx, req.get("blocks", []), w)))
    if task.get("replan"):
        before, now = task.get("basis_before") or {}, task.get("basis") or {}
        was, new = ledger.shown(task, "basis_before"), ledger.shown(task, "basis")  # texts, not hashes (P2b-2 §3.5)
        out += ["", "## " + w["replan_head"], "", _cell(task["replan"]), "", w["basis_diff"] + ":"] + [
            "- {}: {} → {}".format(k, " ".join(str(was.get(k, "-")).split()), " ".join(str(new.get(k, "-")).split()))
            for k in sorted(set(before) | set(now)) if before.get(k) != now.get(k)]
    items = coord.affecting(ledger, task)
    if items:
        out += ["", "## " + w["affecting"], ""] + affecting_lines(ledger, items, w)
    for old in ledger.predecessors(task):  # what a successor inherits (H4-10)
        out += ["", "## " + w["inherited"].format(old["id"]), ""] + ["- {} ({}): “{}”".format(
            r["id"], r.get("by"), _cell(r.get("quote", ""))) for r in ledger.of("review") if r.get("task") == old[
                "id"] and r.get("verdict") == "reject" and r.get("by") != "self"] + [w["inherited_note"]]
    later = [t for t in ledger.of("task") if task["id"] in t.get("depends_on", [])]
    if later:
        out += ["", "## " + w["later_head"], ""] + ["- {}: {}".format(t["id"], _cell(t["outcome"])) for t in later]
    out += ["", "## " + w["next"], "", w["next_text"].format(task["id"]), ""]
    return "\n".join(out) + _stamp(ctx)


def render_all(ctx, with_cards):
    """Every view this project should have: {relative path: text}."""
    from ordexa import secrets  # views never hold a secret-shaped match (P2c-2b item 2)
    views = {SCOPE: secrets.redact(render_scope(ctx)[0])}
    if with_cards:
        order = topo_order(ctx.ledger)
        statuses = coord.task_statuses(ctx.ledger, words(ctx.config))
        for position, task in enumerate(order, 1):
            views["{}/{}.md".format(TASKS, task["id"])] = secrets.redact(render_card(ctx, task, position, len(order),
                                                                                    statuses))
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
    paths.write_text(ctx.root, SCOPE, render_all(ctx, False)[SCOPE])
    return SCOPE


def write_plan(ctx):
    """``plan``: needs a confirmed scope and a clean ledger; writes SCOPE.md and all task cards."""
    if coord.state(ctx) not in ("SCOPED", "PLANNED"):
        raise OrdexaError("S01", SCOPE, "the scope is not confirmed for the current ledger")
    if not ctx.ledger.of("task"):
        raise OrdexaError("S01", "ledger", "there are no tasks to plan yet")
    _gate(ctx, verify.gating(ctx.config, ("E01", "E02", "E03", "E04", "E05", "E06", "E15")))
    views = render_all(ctx, True)
    folder = paths.contained(ctx.root, TASKS)
    if folder.is_dir():
        for card in folder.glob("T-*.md"):
            if "{}/{}".format(TASKS, card.name) not in views:
                paths.remove(ctx.root, "{}/{}".format(TASKS, card.name))
    for rel, text in views.items():
        paths.write_text(ctx.root, rel, text)
    return sorted(views)
