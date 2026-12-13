"""Rule engine: the ledger rules E01-E06 and E15 and the observation report (E14 lives in plan.py).

One rule checks one thing. Each check returns a list of ``Finding``.
"""
from ordexa import intake
from ordexa.errors import Finding
import re
import unicodedata

from ordexa.ledger import ALL, HISTORY, SPEC, as_list, corrected, location_finding

INTEGRITY = ("E01", "E02", "E03", "E15")


def check_e01(ledger, sources):
    """E01: every reference points to an existing entry of the right kind (or block/heading).

    Decision fields closes/overturns/amends/on are history: they may name withdrawn entries; so do a task's
    scenarios and dependencies (retired scenarios, withdrawn tasks: P1 cannot tell DONE tasks apart here).
    Every other reference must name an active entry.
    """
    blocks = intake.block_index(sources)
    headings = intake.heading_index(sources)
    modules = ledger.modules()
    found = []
    for entry in ledger.active:
        kind = entry.get("type") if entry["_entity"] == "item" else entry["_entity"]
        for field, (ftype, _req, _default) in SPEC.get(kind, {}).items():
            history = (kind == "decision" and field in HISTORY) or (kind == "task" and field in (
                "scenarios", "depends_on"))
            for ref in as_list(entry.get(field)):
                if ftype.startswith("ref"):
                    ok = ledger.get(ftype.split(":")[1], ref, withdrawn=history) is not None
                elif ftype == "targets":
                    ok = ref == ALL or ref in modules or ledger.get("requirement", ref, withdrawn=history) is not None
                elif ftype in ("blocks", "block"):
                    ok = ref in blocks
                elif ftype == "heading":
                    ok = ref in headings
                else:
                    continue
                if not ok:
                    target = ftype.split(":")[-1] if ":" in ftype else ftype.rstrip("s")
                    message = "{} {}.{} refers to unknown {} {}".format(entry.get("id"), kind, field, target, ref)
                    if ledger.by_id.get(ref, {}).get("withdrawn"):
                        message = "{} {}.{} refers to withdrawn {}; withdraw {} too or move it to another {}".format(
                            entry.get("id"), kind, field, ref, entry.get("id"), target.split("|")[0])
                    found.append(location_finding("E01", entry, message))
    return found


def check_e02(ledger, _sources):
    """E02: IDs are unique; scenario tokens are unique."""
    found, seen = [], set()
    for entry in ledger.entries:
        token = entry.get("token") if entry["_entity"] == "scenario" else None
        for key, label in ((entry.get("id"), "ID"), (token and "token " + token, "scenario")):
            if key and key in seen:
                found.append(location_finding("E02", entry, "duplicate {} {}".format(label, key)))
            seen.add(key)
    return found


def check_e03(ledger, _sources):
    """E03: task dependencies form no cycle."""
    graph = {task["id"]: task.get("depends_on", []) for task in ledger.of("task")}
    found, state = [], {}

    def visit(node, trail):
        state[node] = "active"
        for nxt in graph.get(node, []):
            if state.get(nxt) == "active":
                cycle = trail[trail.index(nxt):] + [nxt]
                found.append(location_finding("E03", ledger.by_id[node], "cycle " + " -> ".join(cycle)))
            elif nxt in graph and nxt not in state:
                visit(nxt, trail + [nxt])
        state[node] = "done"

    for node in sorted(graph):
        if node not in state:
            visit(node, [node])
    return found


def check_e04(ledger, _sources):
    """E04: once tasks exist, every scenario belongs to exactly one task."""
    tasks, found = ledger.of("task"), []
    for scenario in ledger.of("scenario") if tasks else []:
        owners = [task["id"] for task in tasks if scenario["id"] in task.get("scenarios", [])]
        if len(owners) != 1:
            found.append(location_finding("E04", scenario, "{} belongs to {}".format(
                scenario["id"], "no task" if not owners else "several tasks: " + ", ".join(owners))))
    return found


CITERS = ("requirement", "reference", "open")


def coverage(ledger, sources):
    """Account for every current block: cited by a requirement, a reference or an OPEN, or excluded.

    Returns (cited IDs, excluded IDs, uncovered (block, source) pairs, {citer kind: count}); a block
    counts once, in the first category of requirement, reference, OPEN.
    """
    cited = {kind: {ref for item in ledger.of(kind) for ref in item.get("blocks", [])} for kind in CITERS}
    referenced = set().union(*cited.values())
    index = intake.heading_index(sources)
    heads = [index[x["heading"]] for x in ledger.of("exclusion") if x.get("heading") in index]
    single = {x["block"] for x in ledger.of("exclusion") if x.get("block")}
    used, excluded, uncovered = set(), set(), []

    def under(block, source, head):
        trail = head["trail"]
        same = head["alias"] == source["alias"]
        return same and (block["trail"] == trail if not trail else block["trail"][:len(trail)] == trail)

    for source in sources:
        for block in source["blocks"]:
            if block["id"] in referenced:
                used.add(block["id"])
            elif block["id"] in single or any(under(block, source, head) for head in heads):
                excluded.add(block["id"])
            else:
                uncovered.append((block, source))
    split, seen = {}, set()
    for kind in CITERS:
        split[kind] = len((cited[kind] & used) - seen)
        seen |= cited[kind]
    return used, excluded, uncovered, split


def check_e05(ledger, sources):
    """E05 (DELIVERY): every current block is cited by a requirement, a reference or an OPEN, or excluded."""
    return [Finding("E05", "{}:{}".format(source["path"], block["line"]), "{} not cited (requirement, reference, "
                    "OPEN) or excluded: \"{}\"".format(block["id"], intake.preview(block["text"])), entry=block["id"])
            for block, source in coverage(ledger, sources)[2]]


def check_e06(ledger, _sources):
    """E06: each requirement's scope is explicit: it has a scenario, unless it is a deferred SHOULD/COULD,
    and a deferred requirement has none."""
    counts = {}
    for scenario in ledger.of("scenario"):
        counts[scenario.get("requirement")] = counts.get(scenario.get("requirement"), 0) + 1
    found = []
    for req in ledger.of("requirement"):
        deferred = req.get("deferred") and req.get("priority") in ("SHOULD", "COULD")
        if deferred and counts.get(req["id"]):
            found.append(location_finding("E06", req, "{} is deferred but has {} scenario(s)".format(
                req["id"], counts[req["id"]])))
        elif not deferred and not counts.get(req["id"]):
            found.append(location_finding("E06", req, "{} requirement {} has no scenario and is not deferred".format(
                req.get("priority"), req["id"])))
    return found


def closing_decisions(ledger):
    """Map OPEN or conflict ID -> the decision that closes it."""
    void = corrected(ledger)
    return {d["closes"]: d for d in ledger.of("decision") if d.get("closes") and d.get("channel")
            and d["id"] not in void}


def check_e15(ledger, _sources):
    """E15: an OPEN or conflict marked closed has a decision record that closes it."""
    closers = closing_decisions(ledger)
    return [location_finding("E15", item, "{} is marked closed without a decision".format(item["id"]))
            for kind in ("open", "conflict") for item in ledger.of(kind)
            if item.get("status") == "closed" and item["id"] not in closers]


PUNCT = str.maketrans({"。": ".", "、": ",", "“": '"', "”": '"', "‘": "'", "’": "'", "《": "<", "》": ">"})


def _plain(text):
    """Text for the rewrite comparison: NFKC (full-width forms), CJK punctuation unified, whitespace ignored."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).translate(PUNCT))


def rewritten(ledger, sources):
    """Requirements whose statement is not a substring of the text of the blocks they cite (F11)."""
    index = intake.block_index(sources)
    cited = [(req, [index[b][0]["text"] for b in req.get("blocks", []) if b in index]) for req in ledger.of(
        "requirement")]
    return [(req, texts) for req, texts in cited if texts and _plain(req.get("statement", "")) not in _plain(
        " ".join(texts))]


CHECKS = {"E01": check_e01, "E02": check_e02, "E03": check_e03, "E04": check_e04,
          "E05": check_e05, "E06": check_e06, "E15": check_e15}


def run(ledger, sources, codes):
    """Run the named ledger rules and return all findings, sorted."""
    return sorted((f for code in codes for f in CHECKS[code](ledger, sources)), key=lambda f: f.key())


def observations(ctx):
    """Non-blocking report: priority counts, exclusions, blocked and waiting tasks, changed blocks, rewrites."""
    from ordexa import coord

    ledger, found = ctx.ledger, []
    counts = {p: 0 for p in ("MUST", "SHOULD", "COULD")}
    for req in ledger.of("requirement"):
        counts[req.get("priority")] = counts.get(req.get("priority"), 0) + 1
    summary = ", ".join("{} {}".format(k, v) for k, v in counts.items())
    found.append(Finding("O01", "ledger", "requirements by priority: " + summary, "observe"))
    for req, _texts in rewritten(ledger, ctx.sources):
        message = "{} statement is rewritten (not the cited source text verbatim)".format(req["id"])
        found.append(Finding("O08", req["_loc"], message, "observe"))
    for item in ledger.of("exclusion"):
        target = item.get("heading") or item.get("block")
        found.append(Finding("O03", item["_loc"], "{} excludes {}: {}".format(item["id"], target, item["reason"]),
                             "observe"))
    from ordexa import history

    hists = history.all_histories(ctx)
    done = {t for t, h in hists.items() if h.state == "DONE"}
    statuses = coord.task_statuses(ledger, done=done)
    found += [Finding("O04", t["_loc"], "{} is DONE; its basis changed since ({}): new behaviour needs new scenarios "
                      "and a new task".format(t["id"], ", ".join(ledger.stale(t))), "observe")
              for t in ledger.of("task") if t["id"] in done and ledger.stale(t)]
    for task in [t for t in ledger.of("task") if t["id"] not in done]:
        for reason in coord.blockers(ledger, task):
            found.append(Finding("O04", task["_loc"], "{} is BLOCKED: {}".format(task["id"], reason), "observe"))
        if statuses[task["id"]][0] == "WAITING":
            found.append(Finding("O06", task["_loc"], "{} is waiting: {}".format(task["id"], statuses[task["id"]][1]),
                                 "observe"))
    for task in ledger.of("task"):
        hist = hists[task["id"]]
        for trigger in history.triggers(ctx, task, hist, hists) if hist.state in history.IN_PROGRESS else []:
            if not trigger.startswith("high risk"):
                found.append(Finding("O09", task["_loc"], "{} review trigger: {}".format(task["id"], trigger),
                                     "observe"))
        if hist.state == "DONE" and any(r.get("verdict") == "reject" and r.get("by") != "self"
                                        for r in history.task_reviews(ctx, task["id"])):
            found.append(Finding("O09", task["_loc"], "{} is DONE but was rejected (已完成的任务被驳回)".format(
                task["id"]), "observe"))
    index = intake.block_index(ctx.sources)
    for req in ledger.of("requirement"):
        for ref in req.get("blocks", []):
            if ref in index and index[ref][2] == "changed":
                found.append(Finding("O05", req["_loc"], "{} cites changed block {}".format(req["id"], ref), "observe"))
    return found
