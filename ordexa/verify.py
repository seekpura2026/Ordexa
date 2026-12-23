"""Rule engine: the ledger rules E01-E06 and E15 and the observation report (E14 lives in plan.py).

One rule checks one thing. Each check returns a list of ``Finding``.
"""
from ordexa import evidence, intake
from ordexa.errors import Finding
import re
import unicodedata

from ordexa.ledger import ALL, HISTORY, SPEC, as_list, corrected, location_finding, one_line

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
            history = (kind == "decision" and field in HISTORY) or kind in ("omission", "amendment") or (
                kind == "task" and (field in ("scenarios", "depends_on") or (field == "constrained_by" and (
                    ledger.done is None or entry.get("id") in ledger.done))))  # omission (D-16), amendment: history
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
                    if ledger.by_id.get(ref, {}).get("withdrawn") and field == "constrained_by":
                        message = "{} constrained_by refers to withdrawn {}; remove it from constrained_by".format(
                            entry.get("id"), ref)
                    elif ledger.by_id.get(ref, {}).get("withdrawn"):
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


CITERS = ("requirement", "reference", "open", "conflict")  # a conflict cites like an OPEN (G2)


def carried(ledger, ref):
    """The chain end of a cited block whose whole chain is ``exact`` (it carries coverage, P2b-2 §3.4), else None."""
    end, links = ledger.chain(ref)
    return end if links and all(link.get("how") == "exact" for link in links) else None


def _under(block, source, head):
    trail = head["trail"]
    return head["alias"] == source["alias"] and (block["trail"] == trail if not trail else block["trail"][
        :len(trail)] == trail)


def excluding(ledger, sources):
    """Current block ID -> the exclusion that covers it (a heading, or a block through an exact chain)."""
    index, found = intake.heading_index(sources), {}
    for item in ledger.of("exclusion"):
        if item.get("block"):
            for ref in (item["block"], carried(ledger, item["block"])):
                found.setdefault(ref, item)
        elif item.get("heading") in index:
            for source in sources:
                found.update({b["id"]: found.get(b["id"], item) for b in source["blocks"] if _under(
                    b, source, index[item["heading"]])})
    return found


def coverage(ledger, sources):
    """Account for every current block: cited by a requirement, a reference or an OPEN, or excluded.

    Returns (cited IDs, excluded IDs, uncovered (block, source) pairs, {citer kind: count, "carried": n}); a block
    counts once, in the first category of requirement, reference, OPEN; "carried" counts the blocks covered only
    through an exact chain (P2b-2 §3.4).
    """
    raw = {kind: {ref for item in ledger.of(kind) for ref in item.get("blocks", [])} for kind in CITERS}
    cited = {kind: raw[kind] | {carried(ledger, ref) for ref in raw[kind]} - {None} for kind in CITERS}
    referenced, direct = set().union(*cited.values()), set().union(*raw.values())
    excluder = excluding(ledger, sources)
    used, excluded, uncovered = set(), set(), []
    for source in sources:
        for block in source["blocks"]:
            if block["id"] in referenced:
                used.add(block["id"])
            elif block["id"] in excluder:
                excluded.add(block["id"])
            else:
                uncovered.append((block, source))
    split, seen = {}, set()
    for kind in CITERS:
        split[kind] = len((cited[kind] & used) - seen)
        seen |= cited[kind]
    split["open"] += split.pop("conflict")  # counted with the OPEN items
    split["carried"] = len(used - direct)
    return used, excluded, uncovered, split


def _where(record):
    return "{}:{}".format(record["id"].split("#")[0], record["line"])


def _one(text, width=60):
    return intake.preview(text, width)


def stale_citations(ledger, sources):
    """P2b-2 §3.4: every stale citation, as dicts {entry, ref, case, text, end}. ``end`` is the block (or the
    remaining copies) a re-point line puts in place of ``ref``; None: the owner decides."""
    index, excluder, found = intake.block_index(sources), excluding(ledger, sources), []
    for kind in CITERS + ("exclusion",):
        for item in ledger.of(kind):
            for ref in as_list(item.get("block" if kind == "exclusion" else "blocks")):
                end, links = ledger.chain(ref)
                if not links or all(link.get("how") == "exact" for link in links):
                    continue
                first, last = links[0], links[-1]
                head = "{} cites {}, ".format(item["id"], _where(first))
                row = {"entry": item, "ref": ref, "end": None}
                if end.startswith("gone:"):
                    ident = intake.texts(last)[4] or ""
                    why = "edited or deleted (in this save the IDs of {} were {})".format(re.sub(
                        r"[^A-Z].*", "", ident) or ident, last.get("ids") or "changed") if last.get(
                            "how") == "ids-changed" else "deleted"
                    near = index.get(last.get("closest"))
                    hint = "; closest: {} ({}) “{}”".format(_where(near[0]) if near else "", last.get("ratio"), _one(
                        near[0]["text"])) if near else ""
                    found.append(dict(row, case="gone", text=head + "{}: “{}”{}".format(why, _one(first["text"]),
                                                                                      hint)))
                    continue
                new = index[end][0]
                if kind != "exclusion" and end in excluder:
                    ex = excluder[end]
                    found.append(dict(row, case="excluded", text=head + "moved under “{}” ({}: {})".format(
                        new.get("title") or "-", ex["id"], one_line(ex.get("reason")))))
                    continue
                by = next((x["how"] for x in links if intake.edited(x["how"])), None)
                if by:
                    was, now = intake.texts(first)[3], intake.texts(new)[3]
                    how = "by ID " + by[3:] if by.startswith("id ") else "by its text without the keyword"
                    same = intake.texts(first)[2] == intake.texts(new)[2]
                    if same:  # the keyword alone changed (P2b-2b item 2)
                        text = "priority keyword changed ({}): {} → {}".format(how, was or "-", now or "-")
                    else:
                        text = "edited ({}): “{}” → “{}”{}".format(how, *intake.changed_parts(
                            first["text"], new["text"], 60), "; {} → {}".format(was or "-", now or "-") if was != now
                            else "")
                    priority = (was in intake.PRIORITIES, now in intake.PRIORITIES)  # WONT, OPEN, …: the owner decides
                    out = was != now and (not priority[1] if kind == "requirement" else priority[0] != priority[1])
                    found.append(dict(row, case="keyword-out" if out else "priority" if same else "edited",
                                      end=None if out else end,
                                      point=end, text=head + text, keyword=(was, now)))
                else:
                    found.append(dict(row, case="moved", end=end, text=head + "moved from {} to {}".format(
                        _place(index, first), _place(index, new))))
    return found + _under_heading(ledger, sources, index, excluder)


def _under_heading(ledger, sources, index, excluder):
    """A block under an excluded heading whose keyword changed between a priority and a non-priority, and that no
    citer or block exclusion covers yet: the owner decides (P2b-2d item 6)."""
    covered = {e for k in CITERS + ("exclusion",) for item in ledger.of(k) for ref in as_list(item.get(
        "block" if k == "exclusion" else "blocks")) for e in (ref, ledger.chain(ref)[0])}
    found = []
    for c in [c for s in sources for c in s.get("changed", []) if intake.edited(c.get("how", ""))]:
        new = index.get(c.get("successor"), (None,))[0]
        ex = excluder.get(new["id"]) if new else None
        was, now = intake.texts(c)[3], intake.texts(new)[3] if new else ""
        if ex and ex.get("heading") and new["id"] not in covered and (was in intake.PRIORITIES) != (
                now in intake.PRIORITIES):
            text = "{} excludes {} under its heading, priority keyword changed: {} → {}".format(
                ex["id"], _where(new), was or "-", now or "-")
            found.append({"entry": ex, "ref": c["id"], "end": None, "point": new["id"], "case": "keyword-out",
                          "keyword": (was, now), "text": text})
    return found


def _place(index, block):
    """“heading”, and “under “item” › “nested item”” for a nested item: the whole chain (P2b-2c item 4)."""
    chain, up = [], block.get("parent")
    while up in index and len(chain) < 6:
        chain.insert(0, "“{}”".format(_one(index[up][0]["text"], 30)))
        up = index[up][0].get("parent")
    return "“{}”{}".format(block.get("title") or "-", " under " + " › ".join(chain) if chain else "")


def repoint_lines(ledger, stale):
    """The pasteable re-point line of each citing entry with at least one mechanical fix (§3.4), {ID: line}."""
    lines = {}
    for row in [r for r in stale if r["end"]]:
        item = row["entry"]
        field = "block" if item["_entity"] == "exclusion" else "blocks"
        line = lines.setdefault(item["id"], {"id": item["id"], field: as_list(item.get(field))})
        if field == "block":
            line["block"] = row["end"][0] if isinstance(row["end"], list) else row["end"]
            continue
        ends = row["end"] if isinstance(row["end"], list) else [row["end"]]
        refs = [x for r in line["blocks"] for x in (ends if r == row["ref"] else [r])]
        line["blocks"] = [r for k, r in enumerate(refs) if r not in refs[:k]]
        now = (row.get("keyword") or ("", ""))[1]
        if now in ("MUST", "SHOULD", "COULD") and item.get("priority_source") == "prd" and now != item.get("priority"):
            line["priority"] = now
    return lines


def check_e05(ledger, sources):
    """E05 (DELIVERY): every current block is cited by a requirement, a reference, an OPEN or a conflict, or
    excluded; and no citation is stale (P2b-2 §3.4)."""
    return [Finding("E05", "{}:{}".format(source["path"], block["line"]), "{} not cited (requirement, reference, "
                    "OPEN, conflict) or excluded: \"{}\"".format(block["id"], intake.preview(block["text"])),
                    entry=block["id"])
            for block, source in coverage(ledger, sources)[2]] + [
        location_finding("E05", row["entry"], "stale citation: " + row["text"]) for row in stale_citations(
            ledger, sources)]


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


def check_e18(ledger, _sources):
    """E18: the tool never writes verified: true; a review or confirmation carrying it blocks."""
    return [location_finding("E18", review, "{} records verified: true; the tool never writes verified: true; undo the "
                            "edit that set it with git, do not edit the JSON by hand".format(review.get("id")))
            for review in ledger.of("review") if review.get("verified") is True]


PUNCT = str.maketrans({"。": ".", "、": ",", "“": '"', "”": '"', "‘": "'", "’": "'", "《": "<", "》": ">",
                       "–": "-", "—": "-", "‐": "-", "−": "-"})


def _plain(text):
    """Text for the rewrite comparison: NFKC (full-width forms), CJK punctuation unified, whitespace ignored."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).translate(PUNCT))


LABEL = re.compile(r"^(?:MUST|SHOULD|COULD|OPEN|NON_GOAL)?\s*(?:[A-Z]+\d+[\w.-]*)?\s*[：:]\s*")
SENTENCE = re.compile(r"(?<=[。！？；!?;])")
END = ".!?;。！？；"


JOIN = set(",;:!?、。|\"'“”‘’()[]{}「」『』《》〈〉【】")
DASH = str.maketrans("‐‑‒–—―−", "-------")
NUM = set("0123456789.%+-<>=/*×÷")


def _bare(text):
    """The text without whitespace, table pipes, joining punctuation, quotes and brackets; dashes unified. Decimal
    points, signs, comparison, percent and arithmetic signs and slashes stay (M2, N01)."""
    return "".join(c for c in unicodedata.normalize("NFKC", text).translate(DASH) if c not in JOIN and not c.isspace())


def _rewritten(statement, text):
    """True when the bare statement is not in the bare source, or every place it is starts or ends inside a number
    (N01), judged on the source text itself: a separator means nothing was cut, and a "." is a decimal point only
    between digits (P3)."""
    norm = unicodedata.normalize("NFKC", text).translate(DASH)
    keep = [i for i, c in enumerate(norm) if c not in JOIN and not c.isspace()]
    source = "".join(norm[i] for i in keep)

    def number(k):
        return 0 <= k < len(norm) and (norm[k] in NUM - {"."} or norm[k] == "." and 0 < k < len(norm) - 1 and
                                       norm[k - 1].isdigit() and norm[k + 1].isdigit())
    spots = [i for i in range(len(source)) if source.startswith(statement, i)]
    return all(number(keep[i] - 1) and statement[:1] in NUM or number(keep[i + len(statement) - 1] + 1) and
               statement[-1:] in NUM for i in spots) if statement else False


def _units(block):
    """The units of a block (D-02): table cells, or sentences of a paragraph or list item; leading labels such as
    "MUST R1：" or "OPEN Q1：" are taken off first."""
    if block.get("fields") is not None:
        return [intake.cell(name, value) for name, value in block["fields"]]
    parts = block["text"].strip().strip("|").split("|") if block.get("kind") == "row" else SENTENCE.split(block["text"])
    units = []
    for part in (p.strip() for p in parts):
        label = LABEL.match(part)
        units.append(part[label.end():] if label and label.group(0).strip(" ：:") else part)
    return [u for u in units if u]


def marks(ledger, sources):
    """[(requirement, mark, detail)] for statements that are not the cited text verbatim (D-02, marks only):
    改写 (not a substring), 节选 (starts or ends inside a sentence or cell), 另引 (a cited block contributes no whole
    unit)."""
    index, found = intake.block_index(sources), []
    for req in ledger.of("requirement"):
        ends = [ledger.chain(b)[0] for b in req.get("blocks", [])]
        cited = [index[e] for k, e in enumerate(ends) if e in index and e not in ends[:k]]  # chain ends (P2b-2 §3.6)
        if req.get("blocks") and not cited:  # every citation gone or unknown: E05 or E01 says so, no mark
            continue
        label = LABEL.match(req.get("statement", ""))
        raw = req.get("statement", "")[label.end():] if label and label.group(0).strip(" ：:") else \
            req.get("statement", "")
        statement = _plain(raw).rstrip(END)
        if not cited:
            found.append((req, "unsourced", "-"))
        units = [(_plain(u), u, block) for block, _source, _status in cited for u in _units(block)]
        joined, edges, at = "".join(p for p, _u, _b in units), {0}, 0
        for plain, _u, _b in units:
            edges.update({at + len(plain.rstrip(END)), at + len(plain)})
            at += len(plain)
        hits = [i for i in range(len(joined)) if joined.startswith(statement, i)]
        if cited and _rewritten(_bare(raw.strip().rstrip(END)), " ".join(b[0]["text"] for b in cited)):
            found.append((req, "rewritten", " ".join(b[0]["text"] for b in cited)))
        elif hits and not any(i in edges and i + len(statement) in edges for i in hits):
            spans, pos = [], 0
            for plain, unit, _b in units:
                if pos < hits[0] + len(statement) and pos + len(plain) > hits[0]:
                    spans.append(unit)
                pos += len(plain)
            found.append((req, "excerpt", " ".join(spans)))
        elif hits:
            extra = ["{}:{} “{}”".format(s["path"], b["line"], b["text"].strip()) for b, s, _st in cited if not any(
                p.rstrip(END) and not p.isdigit() and p.rstrip(END) in statement for p, _u, blk in units if blk is b)]
            if extra:
                found.append((req, "extra", "{} {}".format(len(extra), ", ".join(extra))))
    return found


CHECKS = {"E01": check_e01, "E02": check_e02, "E03": check_e03, "E04": check_e04,
          "E05": check_e05, "E06": check_e06, "E15": check_e15, "E18": check_e18}


def gating(config, codes):
    """The codes that refuse under the project's profile: under DEMO, E05 is an observation (P2c-2 §2.7)."""
    return tuple(c for c in codes if not (c == "E05" and (config or {}).get("profile") == "DEMO"))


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
    for req, mark, detail in marks(ledger, ctx.sources):
        found.append(Finding("O08", req["_loc"], "{} statement: {} ({})".format(req["id"], mark, detail), "observe"))
    void = corrected(ledger)
    for req in [r for r in ledger.of("requirement") if "owner" in (r.get("priority_source"), r.get("risk_source"))]:
        if not any(req["id"] in ledger.targets(d.get("on")) for d in ledger.of("decision") if d["id"] not in void
                   and d.get("class", "scope") == "scope"):
            found.append(Finding("O11", req["_loc"], "{}: {} set by the owner, but no scope decision is on it; record "
                                 "the owner's words as a decision on {}".format(req["id"], " and ".join(
                                     f for f in ("priority", "risk") if req.get(f + "_source") == "owner"), req["id"]),
                                 "observe"))
    guard = re.compile(r"权限|角色|仅(?!需)[^。；;\n]{0,20}(?<!即)(?:可|能)|不可|禁止|拒绝|访问控制|越权|仅限|管理员|授权|鉴权|"
                       r"\b(?:authoriz\w*|permission\w*|forbidden|den(?:y|ies|ied)|unauthori[sz]ed|"
                       r"access[\s_-]+control|roles?)\b", re.I)
    for req in ledger.of("requirement"):
        if req.get("deferred"):
            continue
        own = [sc for sc in ledger.of("scenario") if sc.get("requirement") == req["id"]]
        if own and not any(sc.get("negative") for sc in own) and guard.search(req.get("statement", "")):
            found.append(Finding("O12", req["_loc"], "{}: access control wording without a negative scenario: "
                                 "建议为权限/拒绝路径补负例场景（guard negative）".format(req["id"]), "observe"))
    for item in ledger.of("exclusion"):
        target = item.get("heading") or item.get("block")
        found.append(Finding("O03", item["_loc"], "{} excludes {}: {}".format(item["id"], target, item["reason"]),
                             "observe"))
    from ordexa import history

    hists = history.all_histories(ctx)
    done = {t for t, h in hists.items() if h.state == "DONE"}
    statuses = history.statuses(ctx, hists)
    for task in [t for t in ledger.of("task") if t["id"] in done]:
        gone = {s for s in task.get("scenarios", []) if ledger.get("scenario", s) is None}
        gone |= {(ledger.get("scenario", s, withdrawn=True) or {}).get("requirement") for s in set(gone)}
        retired = sorted(r for r in gone if r and r.startswith("R-") and any(
            (ledger.get("requirement", r, withdrawn=True) or {}).get(f) for f in ("withdrawn", "deferred")))
        found += [Finding("O04", task["_loc"], "{} is DONE; requirement {} withdrawn / deferred (需求已撤回 / 暂缓)"
                          .format(task["id"], r), "observe") for r in retired]
        found += [Finding("O04", task["_loc"], "{} is DONE; {} is new on its requirements (受新问题影响)".format(
            task["id"], i["id"]), "observe") for i in coord.blocking_items(ledger, task)]
    for task in ledger.of("task"):  # P2b-1 §2.5
        hist, close = hists[task["id"]], hists[task["id"]].last("close", ok=True)
        found += [Finding("O04", task["_loc"], "{} is REOPENED ({}): its L1 and close at {} no longer count".format(
            task["id"], why, close["commit"][:12]), "observe") for why in hist.reopened if hist.state ==
            "REOPENED"]  # one line per cause (P2b-1b item 12)
        found += [Finding("O04", task["_loc"], "{} is STALE {}".format(task["id"], w), "observe")
                  for w in hist.stale_why]
        found += [Finding("O04", task["_loc"], "{} is DONE, but the ledger in its close's tree cannot be read: whether "
                          "it is REOPENED is unknown".format(task["id"]), "observe")] * bool(hist.unknown)
    runs = evidence.read_runs(ctx.root) if evidence.is_repo(ctx.root) else {}
    for task in [t for t in ledger.entries if t["_entity"] == "task" and t.get("withdrawn") and runs.get(t["id"])]:
        found.append(Finding("O04", task["_loc"], "{} is WITHDRAWN and has runs ({}); they stay in the evidence"
                             .format(task["id"], task.get("withdrawn_reason")), "observe"))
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
        if hist.state == "DONE" and history.open_rejection(ctx, task["id"]):  # not one answered before close (S3)
            found.append(Finding("O09", task["_loc"], "{} is DONE but was rejected (已完成的任务被驳回): reopen it with "
                                 "an amendment".format(task["id"]), "observe"))
    from ordexa import omissions
    found += omissions.findings(ctx)
    index = intake.block_index(ctx.sources)
    for req in ledger.of("requirement"):
        for ref in req.get("blocks", []):
            if ref in index and index[ref][2] == "changed":
                found.append(Finding("O05", req["_loc"], "{} cites changed block {}{}".format(req["id"], ref, _o05(
                    ledger, ctx.sources, index, ref)), "observe"))
    return found


def _o05(ledger, sources, index, ref):
    """O05's ending (P2b-2 §3.6); "" for a block that changed before P2b-2."""
    end, links = ledger.chain(ref)
    if not links:
        return ""
    renumbered = any(link.get("how") == "ids-changed" for link in links) or (end in index and intake.texts(
        links[0])[4] != intake.texts(index[end][0])[4])
    tail = "; its source_ids may be out of date (the IDs changed)" if renumbered else ""
    if end.startswith("gone:"):
        near = index.get(links[-1].get("closest"))
        return ", deleted{}{}".format(" (closest {} {})".format(_where(near[0]), links[-1]["ratio"]) if near else "",
                                      tail)
    by = next((x["how"] for x in links if intake.edited(x["how"])), None)
    if by:
        return ", re-anchored to {} ({}){}".format(_where(index[end][0]), "by ID " + by[3:] if by != "keyword" else
                                                  "by its text without the keyword", tail)
    if any(link["how"] == "exact-moved" for link in links):
        return ", moved to {}{}".format(_where(index[end][0]), tail)
    names = {(r["old"], r["new"]): r for s in sources for r in s.get("renamed", [])}
    renames = [names[k] for k in names if any(link["heading"] == k[0] for link in links)]
    return (", heading renamed “{}” → “{}”".format(renames[-1]["old_title"], renames[-1]["new_title"]) if renames
            else ", carried to {}".format(_where(index[end][0]))) + tail
