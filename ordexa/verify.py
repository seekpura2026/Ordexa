"""Rule engine: blocking rules E01-E06, E14, E15 (P1a) and the observation report.

One rule checks one thing. Each check returns a list of ``Finding``.
"""
from ordexa import intake
from ordexa.errors import Finding
from ordexa.ledger import ALL, SPEC, as_list, location_finding

INTEGRITY = ("E01", "E02", "E03", "E15")


def check_e01(ledger, sources):
    """E01: every reference points to an existing entry of the right kind (or block/heading)."""
    blocks = intake.block_index(sources)
    headings = intake.heading_index(sources)
    modules = ledger.modules()
    found = []
    for entry in ledger.active:
        kind = entry.get("type") if entry["_entity"] == "item" else entry["_entity"]
        for field, (ftype, _req, _default) in SPEC.get(kind, {}).items():
            for ref in as_list(entry.get(field)):
                if ftype.startswith("ref"):
                    ok = ledger.get(ftype.split(":")[1], ref) is not None
                elif ftype == "targets":
                    ok = ref == ALL or ref in modules or ledger.get("requirement", ref) is not None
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
                            entry.get("id"), kind, field, ref, entry.get("id"), target)
                    found.append(location_finding("E01", entry, message))
    return found


def check_e02(ledger, _sources):
    """E02: IDs are unique; scenario tokens are unique."""
    found, seen_ids, seen_tokens = [], set(), set()
    for entry in ledger.entries:
        if entry.get("id") in seen_ids:
            found.append(location_finding("E02", entry, "duplicate ID {}".format(entry.get("id"))))
        seen_ids.add(entry.get("id"))
        token = entry.get("token") if entry["_entity"] == "scenario" else None
        if token in seen_tokens:
            found.append(location_finding("E02", entry, "duplicate scenario token {}".format(token)))
        if token:
            seen_tokens.add(token)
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
    tasks = ledger.of("task")
    if not tasks:
        return []
    found = []
    for scenario in ledger.of("scenario"):
        owners = [task["id"] for task in tasks if scenario["id"] in task.get("scenarios", [])]
        if len(owners) != 1:
            detail = "no task" if not owners else "several tasks: " + ", ".join(owners)
            found.append(location_finding("E04", scenario, "{} belongs to {}".format(scenario["id"], detail)))
    return found


def coverage(ledger, sources):
    """Split current blocks into (referenced IDs, excluded IDs, uncovered (block, source) pairs)."""
    referenced = {ref for kind in ("requirement", "reference") for item in ledger.of(kind)
                  for ref in item.get("blocks", [])}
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
    return used, excluded, uncovered


def check_e05(ledger, sources):
    """E05 (DELIVERY): every current source block is referenced by a requirement or excluded."""
    _used, _excluded, uncovered = coverage(ledger, sources)
    found = []
    for block, source in uncovered:
        location = "{}:{}".format(source["path"], block["line"])
        message = "{} not referenced or excluded: \"{}\"".format(block["id"], intake.preview(block["text"]))
        found.append(Finding("E05", location, message, entry=block["id"]))
    return found


def check_e06(ledger, _sources):
    """E06: every MUST requirement has at least one scenario placeholder."""
    covered = {scenario.get("requirement") for scenario in ledger.of("scenario")}
    return [location_finding("E06", req, "MUST requirement {} has no scenario".format(req["id"]))
            for req in ledger.of("requirement") if req.get("priority") == "MUST" and req["id"] not in covered]


def closing_decisions(ledger):
    """Map OPEN ID -> the decision that closes it (decisions must name a channel)."""
    return {d["closes"]: d for d in ledger.of("decision") if d.get("closes") and d.get("channel")}


def check_e15(ledger, _sources):
    """E15: an OPEN marked closed has a decision record that closes it."""
    closers = closing_decisions(ledger)
    return [location_finding("E15", item, "{} is marked closed without a decision".format(item["id"]))
            for item in ledger.of("open") if item.get("status") == "closed" and item["id"] not in closers]


CHECKS = {"E01": check_e01, "E02": check_e02, "E03": check_e03, "E04": check_e04,
          "E05": check_e05, "E06": check_e06, "E15": check_e15}


def run(ledger, sources, codes):
    """Run the named ledger rules and return all findings, sorted."""
    found = []
    for code in codes:
        found.extend(CHECKS[code](ledger, sources))
    return sorted(found, key=lambda f: f.key())


def observations(ctx):
    """Non-blocking report: priority counts, uncovered SHOULD/COULD, exclusions, blocked tasks."""
    from ordexa import coord

    ledger, found = ctx.ledger, []
    counts = {p: 0 for p in ("MUST", "SHOULD", "COULD")}
    for req in ledger.of("requirement"):
        counts[req.get("priority")] = counts.get(req.get("priority"), 0) + 1
    summary = ", ".join("{} {}".format(k, v) for k, v in counts.items())
    found.append(Finding("O01", "ledger", "requirements by priority: " + summary, "observe"))
    for req in coord.uncovered_optional(ledger):
        found.append(Finding("O02", req["_loc"], "{} {} has no scenario".format(req["priority"], req["id"]), "observe"))
    for item in ledger.of("exclusion"):
        target = item.get("heading") or item.get("block")
        found.append(Finding("O03", item["_loc"], "{} excludes {}: {}".format(item["id"], target, item["reason"]),
                             "observe"))
    statuses = coord.task_statuses(ledger)
    for task in ledger.of("task"):
        for reason in coord.blockers(ledger, task):
            found.append(Finding("O04", task["_loc"], "{} is BLOCKED: {}".format(task["id"], reason), "observe"))
        if statuses[task["id"]][0] == "WAITING":
            found.append(Finding("O06", task["_loc"], "{} is waiting: {}".format(task["id"], statuses[task["id"]][1]),
                                 "observe"))
    index = intake.block_index(ctx.sources)
    for req in ledger.of("requirement"):
        for ref in req.get("blocks", []):
            if ref in index and index[ref][2] == "changed":
                found.append(Finding("O05", req["_loc"], "{} cites changed block {}".format(req["id"], ref), "observe"))
    return found
