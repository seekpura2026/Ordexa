"""The specification ledger: ``.ordexa/ledger/<module>/<entity>.jsonl``, one entry per line.

``add --from <batch.jsonl>`` is the only write path for agents. A batch line is a JSON
object with a ``kind``. New entries get tool-assigned IDs; ``"as": "name"`` gives a local
alias that later lines of the same batch reference as ``"@name"``. A line with an existing
``"id"`` updates the given fields of that entry (the kind follows from the ID), and
``"withdrawn": true`` withdraws it. The whole batch is validated; every error names its
batch line, and nothing is written unless the batch is clean.
"""
import json
import re

from ordexa import intake
from ordexa.classes import in_scope
from ordexa import secrets
from ordexa.errors import Finding, OrdexaError
from ordexa.project import DEFAULT_MODULE, canonical, sha
from ordexa.util import paths

LEDGER = ".ordexa/ledger"
ENTITIES = ("requirement", "scenario", "task", "item", "review", "exclusion", "amendment")
ITEM_TYPES = ("open", "assumption", "decision", "conflict", "external", "reference", "omission")
PREFIX = {"requirement": "R", "scenario": "SC", "task": "T", "open": "Q", "assumption": "A",
          "decision": "D", "conflict": "C", "external": "X", "reference": "RF", "exclusion": "EX", "review": "RV",
          "omission": "M", "amendment": "AM"}
MODULE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
ALL = "*"

# field -> (type, required, default). Types: str, bool, int, strs, paths, blocks, enum:<a,b>,
# ref:<kind>, refs:<kind> (a single string is accepted as a one-item list), targets
# (requirement IDs, module names or "*"), heading, block.
SPEC = {
    "requirement": {"statement": ("str", True, None), "priority": ("enum:MUST,SHOULD,COULD", True, None),
                    "priority_source": ("enum:prd,assumed,owner", False, "prd"),
                    "source_ids": ("strs", False, []), "blocks": ("blocks", False, []),
                    "risk": ("enum:low,normal,high", False, "normal"),
                    "risk_source": ("enum:agent,owner", False, "agent"), "deferred": ("str", False, None)},
    "scenario": {"requirement": ("ref:requirement", True, None), "title": ("str", True, None),
                 "negative": ("bool", False, False), "layer": ("enum:unit,integration,e2e", False, None),
                 "env": ("enum:fake,sandbox,live", False, "fake"), "repeat": ("int", False, None),
                 "token": ("str", False, None), "given": ("str", False, None), "when": ("str", False, None),
                 "then": ("str", False, None)},
    "task": {"outcome": ("str", True, None), "scenarios": ("refs:scenario", False, []),
             "write_scope": ("paths", True, None), "test_support": ("paths", False, []),
             "depends_on": ("refs:task", False, []), "risk": ("enum:low,normal,high", False, None),
             "constrained_by": ("refs:requirement", False, []), "replan": ("str", False, None),
             "withdrawn_reason": ("str", False, None), "milestone": ("str", False, None)},
    "open": {"on": ("targets", True, None), "text": ("str", True, None), "blocks": ("blocks", False, []),
             "blocking": ("bool", False, True), "status": ("enum:open,closed", False, "open")},
    "assumption": {"covers": ("refs:open|conflict|reference", True, None), "text": ("str", True, None)},
    "decision": {"text": ("str", True, None), "channel": ("enum:chat,document", True, None),
                 "quote": ("str", True, None), "closes": ("ref:open|conflict", False, None),
                 "overturns": ("refs:assumption", False, []), "amends": ("refs:assumption", False, []),
                 "on": ("targets", False, []), "class": ("enum:scope,process", False, "scope"),
                 "task": ("ref:task", False, None), "hold": ("bool", False, None),
                 "corrects": ("ref:decision", False, None)},
    "conflict": {"on": ("targets", True, None), "text": ("str", True, None), "blocks": ("blocks", False, []),
                 "blocking": ("bool", False, True), "status": ("enum:open,closed", False, "open")},
    "external": {"text": ("str", True, None), "for": ("refs:requirement", False, []),
                 "status": ("enum:NOT_CONFIGURED,SANDBOX,LIVE_VERIFIED", False, "NOT_CONFIGURED"),
                 "deferred": ("str", False, None)},
    "reference": {"text": ("str", True, None), "target": ("str", True, None), "on": ("targets", False, []),
                  "blocks": ("blocks", False, []),
                  "blocking": ("bool", False, False), "status": ("enum:MISSING,PROVIDED", False, "MISSING")},
    "omission": {"check": ("str", True, None), "covered_by": ("refs:requirement|reference", False, []),
                 "open": ("ref:open", False, None), "na": ("str", False, None)},  # D-16: history for E01
    "amendment": {"reason": ("str", True, None), "tasks": ("map:task", False, {}), "reopen": ("refs:task", False, []),
                  "tests": ("strs", False, []), "profile": ("enum:DELIVERY,DEMO", False, None),
                  "verifier": ("verifier", False, None)},  # P2b-1: amend only
    "exclusion": {"heading": ("heading", False, None), "block": ("block", False, None),
                  "reason": ("str", True, None)},
}
COMMON = ("kind", "id", "as", "module", "withdrawn")
HISTORY = ("closes", "overturns", "amends", "on", "corrects", "task")  # decision fields: records (history)
SCOPE_ONLY = ("closes", "overturns", "amends", "on")
DEFAULTED = ("layer", "env", "repeat")
BEHAVIOUR = ("requirement", "given", "when", "then", "negative", "layer", "env", "repeat", "token")  # P2b-1 §3.1
DESCRIPTION = ("outcome", "write_scope", "test_support", "depends_on", "constrained_by", "risk")
AMEND_LINE = '{"kind":"amendment","reason":"<why>"}'
LIST_TYPES = ("strs", "paths", "blocks", "targets")
RISKS = ("low", "normal", "high")


def one_line(text):
    """Recorded words as command output shows them: line breaks and runs of whitespace become one space (P2a-1b)."""
    return " ".join(str(text).split())


def corrected(ledger):
    """Decision ID -> the decision that corrects it (a corrected decision's closes, overturns, on and hold are void)."""
    return {d["corrects"]: d for d in ledger.of("decision") if d.get("corrects")}


def effective_repeat(scenario, requirement):
    """A scenario's repeat as runs use it: the given one, at least 3 for a high-risk requirement (D-05)."""
    return max(scenario.get("repeat") or 1, 3 if (requirement or {}).get("risk") == "high" else 1)


def scenario_runs(scenario, requirement, failed=False):
    """Runs one scenario token gets in a task's own stages (P3-live v1): 1 for an env=live scenario, never
    repeated or amplified even after a failure; otherwise the effective repeat, tripled (at least 3) after a
    token that failed in an L1 or close run (D-05, T51)."""
    if scenario.get("env") == "live":
        return 1
    repeat = effective_repeat(scenario, requirement)
    return max(3, 3 * repeat) if failed else repeat


def l2_runs(scenario, requirement):
    """Runs the L2 verifier asks of one scenario token: 1 for env=live (P3-live v1), else max(3, its repeat)."""
    return 1 if scenario.get("env") == "live" else max(3, effective_repeat(scenario, requirement))


def holds(ledger):
    """Task ID (or "*" for the project) -> the process decision that holds it, directly (D-07, S2-U8 v4.6)."""
    void = corrected(ledger)
    return {d.get("task") or ALL: d for d in ledger.of("decision") if d.get("hold") and d["id"] not in void}


LABELED = re.compile(r"^(?:MUST|SHOULD|COULD)?\s*(?:[A-Z]+\d+[\w.-]*)?\s*[：:]\s*")


def work_of(req):
    """What the tool records of a requirement for "the same work" (D-11 v4.6): its blocks and its statement without
    the label, whitespace and punctuation."""
    text = req.get("statement") or ""
    label = LABELED.match(text)
    text = text[label.end():] if label and label.group(0).strip(" ：:") else text
    return {"blocks": req.get("blocks", []), "statement": re.sub(r"[\W_]+", "", text)}

def kind_of(entry):
    """Batch kind of a stored entry: the entity name, or the item type."""
    return entry.get("type") if entry["_entity"] == "item" else entry["_entity"]


def entity_of(kind):
    """Ledger entity (file name) for a batch kind."""
    return "item" if kind in ITEM_TYPES else kind


def public(entry):
    """The stored form of an entry (internal ``_`` keys removed)."""
    return {key: value for key, value in entry.items() if not key.startswith("_")}


def as_list(value):
    """A stored reference field as a list (older entries may hold a single string)."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


class Ledger:
    """All ledger entries in memory, with their file locations. Withdrawn entries are kept but inactive."""

    def __init__(self, entries, sources):
        self.entries, self.sources = entries, sources  # the source registry (P2b-2 §2.2): no default
        self._chains, self._hashes = None, {}
        self.done = None  # DONE task IDs, when a caller knows the run records (E01 history, §5.5.4)
        self.active = [entry for entry in entries if not entry.get("withdrawn")]
        self.by_id = {}
        for entry in entries:
            self.by_id.setdefault(entry.get("id"), entry)

    @classmethod
    def load(cls, root, sources):
        """Read every ``<module>/<entity>.jsonl`` file."""
        entries = []
        folder = paths.contained(root, LEDGER)
        if not folder.is_dir():
            return cls(entries, sources)
        files = [("{}/{}/{}.jsonl".format(LEDGER, d.name, e), d.name, e)
                 for d in sorted(p for p in folder.iterdir() if p.is_dir()) for e in ENTITIES]
        for rel, module, entity in [f for f in files if paths.contained(root, f[0]).is_file()]:
            for number, line in [(n, x) for n, x in enumerate(paths.read_text(root, rel).splitlines(), 1) if x.strip()]:
                location = "{}:{}".format(rel, number)
                try:
                    entry = json.loads(line)
                except ValueError as exc:
                    raise OrdexaError("I01", location, "ledger line is not valid JSON: {}".format(exc))
                if not isinstance(entry, dict):
                    raise OrdexaError("I01", location, "ledger line is not a JSON object")
                entries.append(dict(entry, _module=module, _entity=entity, _loc=location))
        return cls(entries, sources)

    def chain(self, block_id):
        """(end, links) of a cited block (P2b-2 §2.1, §2.4): end is a current block ID, the ID itself for a P1-era
        changed block (no ``how``), ``gone:<ID>`` or ``unknown:<ID>``; links are the changed records followed."""
        if self._chains is None:
            self._chains = ({b["id"]: b for s in self.sources for b in s["blocks"]},
                            {b["id"]: b for s in self.sources for b in s.get("changed", [])})
        current, changed = self._chains
        here, links, seen = block_id, [], set()
        while here not in current:
            record = changed.get(here)
            if record is None or here in seen:  # hand-edited loops stop at an already-visited ID
                return ("unknown:" + block_id if not links else "gone:" + block_id), links
            seen.add(here)
            if "how" not in record:
                return here, links
            links.append(record)
            if not record.get("successor"):
                return "gone:" + block_id, links
            here = record["successor"]
        return here, links

    def block(self, key):
        """The registry record of a chain end (current, or a P1-era changed block), or None for gone/unknown."""
        self.chain(key)
        return self._chains[0].get(key) or self._chains[1].get(key)

    def with_ends(self, refs):
        """Block IDs plus their chain ends (P2b-2 §3.6); gone and unknown markers are never members."""
        return set(refs) | {e for e in (self.chain(r)[0] for r in refs) if ":" not in e.split("#")[0]}

    def key_text(self, key):
        """The registry text of a resolved block key."""
        block = self.block(key)
        return block["text"] if block else "(deleted)" if key.startswith("gone:") else "(unknown block)"

    def named(self, task, keys):
        """Basis keys as messages name them (P2b-2 §3.5): a requirement whose source text alone changed reads
        "R-0004 (source text: “old” → “new”)", the old text from the stored ``basis_src``."""
        before, now, found = task.get("basis") or {}, self.basis(task), []
        for key in keys:
            was, new = str(before.get(key, "")), str(now.get(key, ""))
            if key.startswith("R-") and was != new and was.rsplit(" | src ", 1)[0] == new.rsplit(" | src ", 1)[0]:
                old = " ".join(self.key_text(k) for k in (task.get("basis_src") or {}).get(key, []))
                key += " (source text: “{}” → “{}”)".format(*intake.changed_parts(old, " ".join(
                    self.key_text(k) for k in self.basis_src(task).get(key, []))))
            found.append(key)
        return found

    def shown(self, task, field):
        """A task's ``basis`` or ``basis_before`` with each source hash shown as the text it stands for (§3.5)."""
        src = task.get("basis_src_before" if field == "basis_before" else "basis_src") or {}

        def text(key):
            return " | “{}”".format(intake.preview(" ".join(self.key_text(x) for x in src[key]), 60)) if src.get(
                key) else ""
        return {k: re.sub(r" \| src (?:[0-9a-f]{8}|-)$", lambda _m: text(k), v) if isinstance(v, str) else v
                for k, v in (task.get(field) or {}).items()}

    def src_hash(self, req):
        """sha8 over the sorted hashed texts of a requirement's resolved blocks (P2b-2 §2.4), or "-" without blocks."""
        key = tuple(req.get("blocks") or ())
        if key not in self._hashes:
            found = {}
            for ref in key:  # an all-exact chain keeps the cited block's own text (equal by rule 1, P2b-2c item 3)
                end, links = self.chain(ref)
                cited = links[0] if links and all(x.get("how") == "exact" for x in links) else self.block(end)
                found.setdefault(end, intake.texts(cited)[2] if cited else end)
            self._hashes[key] = (sha("\x1f".join(sorted(found.values())))[:8] if key else "-", sorted(found))
        return self._hashes[key]

    def basis_src(self, task):
        """{requirement ID: [resolved block keys]} for the requirements in a task's basis (S6)."""
        return {r: self.src_hash(self.by_id[r])[1] for r in sorted(self.requirements_of(task)) if r in self.by_id}

    def of(self, kind):
        """Active entries of one batch kind, in file order."""
        return [entry for entry in self.active if kind_of(entry) == kind]

    def get(self, kind, ident, withdrawn=False):
        """The entry with this ID if it has one of the kinds (``a|b``); withdrawn entries only on request."""
        entry = self.by_id.get(ident)
        if entry is None or (entry.get("withdrawn") and not withdrawn) or kind_of(entry) not in kind.split("|"):
            return None
        return entry

    def modules(self):
        """Module names that hold entries."""
        return {entry["_module"] for entry in self.entries}

    def targets(self, values):
        """Requirement IDs named by a ``targets`` field: IDs, module names or "*"."""
        found = set()
        for value in as_list(values):
            for req in self.of("requirement"):
                if value in (ALL, req["_module"], req["id"]):
                    found.add(req["id"])
        return found

    def requirements_of(self, task):
        """Requirements a task serves (through its scenarios) or is constrained by."""
        scenarios = [self.get("scenario", sid) for sid in task.get("scenarios", [])]
        return {sc.get("requirement") for sc in scenarios if sc} | set(task.get("constrained_by", []))

    def live_requirements(self, task):
        return {(self.get("scenario", s) or {}).get("requirement") for s in task.get("scenarios", [])} - {None}

    def basis(self, task):
        """What a task was planned on (§5.5.4), per element: its requirements (statement, deferral), its scenarios
        (title), assumptions on those requirements' items (text, overturned), and the scope decisions on those
        requirements or items with the decisions correcting them."""
        reqs = self.requirements_of(task)
        found = {r: "{} | {} | src {}".format(self.by_id[r].get("statement"), self.by_id[r].get("deferred") or "",
                                               self.src_hash(self.by_id[r])[0]) for r in reqs if r in self.by_id}
        found.update({s: (self.get("scenario", s) or {}).get("title") for s in task.get("scenarios", [])})
        items = {i["id"] for kind in ("open", "conflict", "reference") for i in self.of(kind)
                 if self.targets(i.get("on")) & reqs}
        flipped = {a for d in self.of("decision") for a in as_list(d.get("overturns"))}
        for item in self.of("assumption"):
            if items & set(as_list(item.get("covers"))):
                found[item["id"]] = item["text"] + (" | overturned" if item["id"] in flipped else "")
        touched = items | {k for k in found if k.startswith("A-")}
        decisions = {d["id"] for d in self.of("decision") if d.get("class", "scope") == "scope" and (
            self.targets(d.get("on")) & reqs or touched & set(as_list(d.get("closes")) + as_list(
                d.get("overturns")) + as_list(d.get("amends"))))}
        found.update({d["id"]: d["text"] for d in self.of("decision") if d["id"] in decisions
                      or d.get("corrects") in decisions})
        return found

    def risk(self, task):
        """(risk, source): the task's risk derived from the requirements of its scenarios (D-11), never below the risk
        it had at begin (``risk_floor``, source "begin", v4.5); ``risk`` on the task may only raise it (source None)."""
        found = [((self.get("requirement", r) or {}).get("risk", "normal"), r) for r in sorted(self.live_requirements(
            task))] or [("normal", None)]
        found = max(found + ([(task["risk_floor"], "begin " + task.get("risk_floor_from", task["id"]))] if task.get(
            "risk_floor") else []),
                    key=lambda p: RISKS.index(p[0]))
        return (task["risk"], None) if RISKS.index(task.get("risk") or "low") > RISKS.index(found[0]) else found

    def same_work(self, req_id, work):
        """True when a requirement is the same work as a recorded one ({ID: work_of}): the same ID, or it cites one
        of its blocks and one statement contains the other (D-11 v4.6)."""
        mine = work_of(self.by_id.get(req_id) or {})
        return req_id in work or any(self.with_ends(mine["blocks"]) & self.with_ends(w["blocks"]) and mine[
            "statement"] and w["statement"]
                                     and (mine["statement"] in w["statement"] or w["statement"] in mine["statement"])
                                     for w in work.values())

    def successors(self, gone):
        """The tasks that took over a withdrawn task (D-11 v4.6): created after its withdrawal, or got after it, a
        live scenario that is the same work as what it held (a scenario it held, or a same-work requirement)."""
        scope = gone.get("withdrawn_scope") or {"requirements": [], "others": {}}
        reqs = set(scope["requirements"]) or {(self.get("scenario", s, withdrawn=True) or {}).get("requirement")
                                              for s in gone.get("scenarios", [])}
        work = scope.get("work") or {r: work_of(self.by_id.get(r) or {}) for r in reqs}
        held, found = set(scope.get("scenarios") or gone.get("scenarios", [])), []
        for task in self.of("task"):
            live = {s for s in task.get("scenarios", []) if self.get("scenario", s) and (
                s in held or self.same_work(self.get("scenario", s).get("requirement"), work))}
            if live and (task["id"] not in scope["others"] or live - set(scope["others"][task["id"]])):
                found.append(task["id"])
        return found

    def predecessors(self, task):
        """Withdrawn tasks this task took over."""
        return [t for t in self.entries if t["_entity"] == "task" and t.get("withdrawn")
                and task["id"] in self.successors(t)]

    def drift(self, task):
        """``stale`` without retired elements (P2b-1 §3.1): a requirement itself withdrawn or deferred, one the task no
        longer holds a live scenario of and is not constrained by, and a withdrawn scenario."""
        live, bound = self.live_requirements(task), set(task.get("constrained_by", []))
        return [k for k in self.stale(task) if not (
            k.startswith("R-") and ((self.by_id.get(k) or {}).get("withdrawn") or (self.by_id.get(k) or {}).get(
                "deferred") or k not in live | bound) or k.startswith("SC-") and (self.by_id.get(k) or {}).get(
                    "withdrawn"))]

    def stale(self, task):
        """Basis elements that changed since the task was created or last replanned (S2-U3): a changed or removed
        element, or a new decision touching it (a newly proposed assumption is no change); [] when current."""
        before, now = task.get("basis"), self.basis(task)
        return [] if before is None else sorted(k for k in set(before) | {k for k in now if k.startswith("D-")}
                                                if before.get(k) != now.get(k))

    def digest(self, with_reviews=True):
        """sha256 over all entries (optionally without reviews), independent of file order."""
        rows = sorted(canonical(public(e)) for e in self.entries if with_reviews or e["_entity"] not in (
            "review", "amendment"))  # amendments are off the views (P2b-1 §2.2)
        return sha("\n".join(rows))

    def next_id(self, kind, taken):
        """Next free ID for a kind: highest existing number plus one."""
        prefix = PREFIX[kind] + "-"
        numbers = [int(i[len(prefix):]) for i in list(self.by_id) + list(taken)
                   if isinstance(i, str) and i.startswith(prefix) and i[len(prefix):].isdigit()]
        return "{}{:04d}".format(prefix, max(numbers + [0]) + 1)

    def save(self, root):
        """Rewrite every ledger file that has entries (atomic per file)."""
        files = {}
        for entry in self.entries:
            rel = "{}/{}/{}.jsonl".format(LEDGER, entry["_module"], entry["_entity"])
            files.setdefault(rel, []).append(canonical(public(entry)))
        for rel, rows in files.items():
            paths.write_text(root, rel, "\n".join(rows) + "\n")


def _check_value(kind, field, value, location):
    """Type-check one field; return the cleaned value or raise I02."""
    ftype = SPEC[kind][field][0]

    def bad(expect):
        raise OrdexaError("I02", location, "{}.{} must be {}".format(kind, field, expect))

    if (ftype.startswith("refs:") or ftype == "targets") and isinstance(value, str):
        value = [value]
    if ftype in ("str", "heading", "block") or ftype.startswith("ref:"):
        if not isinstance(value, str):
            bad("a string")
    if ftype == "str" and not value.strip():
        bad("a non-empty string")
    if ftype == "bool" and not isinstance(value, bool):
        bad("true or false")
    if ftype == "map:task" and (not isinstance(value, dict) or not all(
            isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in value.items())):
        bad("an object of task ID -> reason")
    if ftype == "verifier":
        if value is None:
            return None
        if not isinstance(value, dict) or set(value) - {"key", "dir"} or not isinstance(value.get("key"), str) or \
                not re.match(r"^SHA256:[A-Za-z0-9+/=]{8,}$", value["key"]) or (
                "dir" in value and (not isinstance(value["dir"], str) or not value["dir"].strip())):
            bad("null or an object with key (SHA256:…) and optional dir")
        return value
    if ftype == "int" and (not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 100):
        bad("an integer from 1 to 100")
    if ftype.startswith("enum:") and value not in ftype[5:].split(","):
        bad("one of " + ftype[5:])
    if ftype in LIST_TYPES or ftype.startswith("refs:"):
        if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
            bad("a list of strings")
    if ftype == "paths":
        for item in value:
            parts = item.replace("\\", "/").split("/")
            if item.startswith("/") or ":" in item or ".." in parts:
                bad("project-relative paths without '..' (got {})".format(item))
    return value


def _resolve(value, aliases, location):
    """Replace ``@alias`` references; unknown aliases are E01."""
    if isinstance(value, list):
        return [_resolve(item, aliases, location) for item in value]
    if isinstance(value, str) and value.startswith("@"):
        if value[1:] not in aliases:
            raise OrdexaError("E01", location, "alias {} is not defined in this batch".format(value))
        return aliases[value[1:]]
    return value


class _Batch:
    """Working state of one batch: a copy of the entries plus the errors found so far."""

    def __init__(self, ledger, config, name, done=(), begun=None, obliged=None):
        self.ledger, self.config, self.name, self.done, self.begun = ledger, config, name, set(done), begun or {}
        self.obliged = obliged or {}  # task ID -> its open rejection or test change (D-11 v4.7)
        self.entries = [dict(entry) for entry in ledger.entries]
        self.by_id = {entry.get("id"): entry for entry in self.entries}
        self.aliases, self.taken, self.errors, self.failed = {}, set(), [], set()
        self.created, self.updated = [], []
        self.amending, self.unfinished, self.deltas = False, set(), {}  # amend mode (P2b-1 §3.3)

    def first_pass(self, location, row):
        """Kind, ID and alias of one line (aliases are registered even if the line fails later)."""
        if not isinstance(row, dict):
            raise OrdexaError("I02", location, "each line must be a JSON object")
        target = self.by_id.get(row.get("id")) if "id" in row else None
        if "id" in row and target is None:
            raise OrdexaError("E01", location, "update of unknown ID {}".format(row["id"]))
        if target is not None:
            kind = kind_of(target)
            if row.setdefault("kind", kind) != kind:
                raise OrdexaError("I02", location, "{} is a {}, not a {}".format(row["id"], kind, row["kind"]))
            if kind == "review":
                raise OrdexaError("I02", location, "reviews are written only by ordexa review")
            if kind == "amendment":
                raise OrdexaError("I02", location, "amendments are written only by ordexa amend propose/apply")
        elif row.get("kind") not in SPEC:
            raise OrdexaError("I02", location, "a new entry needs \"kind\": one of " + ", ".join(SPEC))
        elif row["kind"] == "amendment":
            raise OrdexaError("I02", location, "amendments are written only by ordexa amend propose/apply: run "
                              "ordexa amend propose --from {}".format(self.name))
        else:
            row["id"] = self.ledger.next_id(row["kind"], self.taken)
            self.taken.add(row["id"])
            row["_new"] = True
        if "as" in row:
            if not isinstance(row["as"], str) or row["as"] in self.aliases:
                raise OrdexaError("E02", location, "alias {} is defined twice in this batch".format(row["as"]))
            self.aliases[row["as"]] = row["id"]
        unknown = sorted(set(row) - set(SPEC[row["kind"]]) - set(COMMON) - {"_new"})
        if unknown:
            raise OrdexaError("I02", location, "unknown field(s) for {}: {}".format(row["kind"], ", ".join(unknown)))

    def second_pass(self, location, row):
        """Validate fields and merge one line."""
        kind = row["kind"]
        fields, cleared = {}, []
        for field, value in row.items():
            if field in SPEC[kind] and value is None and not row.get("_new") and not SPEC[kind][field][1]:
                cleared.append(field)
            elif field in SPEC[kind]:
                fields[field] = _check_value(kind, field, _resolve(value, self.aliases, location), location)
        if "withdrawn" in row:
            if row.get("_new") or not isinstance(row["withdrawn"], bool):
                raise OrdexaError("I02", location, "\"withdrawn\": true is only valid in an update")
            if kind == "decision":
                raise OrdexaError("I02", location, "decisions are records and cannot be withdrawn; "
                                                   "record a new decision that corrects it")
            target = self.by_id.get(row["id"], {})
            if kind in ("task", "scenario") and target.get("withdrawn") and not row["withdrawn"]:
                raise OrdexaError("I02", location, "a withdrawn {} cannot be restored; add a new one".format(kind))
            if kind == "task" and row["withdrawn"] and not (row.get("withdrawn_reason") or target.get(
                    "withdrawn_reason")):
                raise OrdexaError("I02", location, "withdrawing a task needs \"withdrawn_reason\"")
            fields["withdrawn"] = row["withdrawn"]
        if kind == "decision" and not row.get("_new"):
            raise OrdexaError("I02", location, "decisions are append-only; record a new one with \"corrects\"")
        if kind == "decision":
            process, corrected = fields.get("class") == "process", self.ledger.by_id.get(fields.get("corrects"), {})
            if fields.get("corrects") and (not corrected or corrected.get("type") != "decision"):
                raise OrdexaError("I02", location, "corrects must name an earlier decision recorded before this batch")
            if process and any(fields.get(f) for f in SCOPE_ONLY):
                raise OrdexaError("I02", location, "a process decision cannot carry closes, overturns, amends or on")
            if corrected and corrected.get("class", "scope") != fields.get("class", "scope"):
                raise OrdexaError("I02", location, "corrects must name a decision of the same class")
            if not process and ("hold" in fields or "task" in fields):
                raise OrdexaError("I02", location, "hold and task belong to process decisions (\"class\": \"process\")")
        if kind == "task" and not row.get("_new"):
            self.task_guards(location, row["id"], fields)
        if kind == "requirement":  # P2a-1: who set the risk; null returns risk and risk_source to their defaults
            target, reset = self.by_id.get(row["id"], {}), "risk" in cleared
            fields.update({"risk": "normal"} if reset else {}, **{"risk_source": "agent"} if "risk_source" in cleared
                          else {})
            cleared = [f for f in cleared if f not in ("risk", "risk_source")]
            if fields.get("risk_source") == "owner" and ("risk" not in fields or reset) and (
                    row.get("_new") or reset or "risk" in target.get("defaulted", [])):
                raise OrdexaError("I02", location, "{}: risk_source owner needs the owner's risk: set \"risk\" in the "
                                  "same line".format(row["id"]))
            if "risk" in fields and "risk_source" not in fields and (reset or fields["risk"] != target.get("risk")):
                fields["risk_source"] = "agent"
        if not row.get("_new"):
            target = self.by_id[row["id"]]
            if row.get("module", target["_module"]) != target["_module"]:
                raise OrdexaError("I02", location, "the module of an entry cannot change")
            if "defaulted" in target:
                target["defaulted"] = [f for f in target["defaulted"] if f not in fields]
            target.update(fields)
            if kind == "requirement" and reset:
                target["defaulted"] = sorted(set(target.get("defaulted", [])) | {"risk"})
            for field in cleared:
                target.pop(field, None)
            target["_loc"] = location
            self.updated.append(row["id"])
            return
        module = row.get("module") or (self.config.get("modules") or [DEFAULT_MODULE])[0]
        if not isinstance(module, str) or not MODULE.match(module):
            raise OrdexaError("I02", location, "module must match [a-z0-9-], at most 32 characters")
        entry = {"id": row["id"]}
        if entity_of(kind) == "item":
            entry["type"] = kind
        for field, (_ftype, required, default) in SPEC[kind].items():
            if field in fields:
                entry[field] = fields[field]
            elif required:
                raise OrdexaError("I02", location, "{} needs the field \"{}\"".format(kind, field))
            elif default is not None:
                entry[field] = default
        if kind == "scenario":
            entry["defaulted"] = [f for f in DEFAULTED if f not in fields]
        elif kind == "requirement" and "risk" not in fields:
            entry["defaulted"] = ["risk"]  # the page tells a default from a judgement (PF-05)
        entry.update({"_module": module, "_entity": entity_of(kind), "_loc": location})
        self.entries.append(entry)
        self.by_id[entry["id"]] = entry
        self.created.append((row["id"], row.get("as")))

    def task_guards(self, location, ident, fields):
        """§5.5.4: DONE and withdrawn tasks are read-only; a withdrawal line sets only withdrawn and withdrawn_reason,
        needs no replan, and records what the task held (scenarios, requirements and their blocks)."""
        old = self.ledger.by_id.get(ident, {})
        if old.get("withdrawn"):  # DONE tasks: the redirect or the amendment's deltas (P2b-1 §3.1, done_deltas)
            raise OrdexaError("I02", location, "{} is withdrawn: read-only; new behaviour: withdraw its old scenarios, "
                              "then write new scenarios and a new task".format(ident))
        if fields.get("withdrawn"):
            if set(fields) - {"withdrawn", "withdrawn_reason"}:
                raise OrdexaError("I02", location, "a withdrawal line sets only withdrawn and withdrawn_reason")
            reqs = sorted(self.ledger.live_requirements(old))
            fields["withdrawn_scope"] = {"scenarios": old.get("scenarios", []), "requirements": reqs, "others": {
                t["id"]: t.get("scenarios", []) for t in self.ledger.of("task") if t["id"] != ident}, "work": {
                    r: work_of(self.ledger.by_id.get(r) or {}) for r in reqs}}

    def milestone_check(self, rows):
        """P2c-1 §1.2.1: a milestone name is letters, digits, ``_`` and ``-``; it differs from every task ID and from
        every other name in use beyond case; a task does not leave a milestone with an open non-self rejection."""
        from ordexa import milestone
        names = {milestone.name(t) for t in self.entries if t["_entity"] == "task" and not t.get("withdrawn")}
        ids = {str(t.get("id")).lower() for t in self.entries if t["_entity"] == "task"}
        for location, row in [(loc, r) for loc, r in rows if "milestone" in r and r.get("id") not in self.failed]:
            task, value = self.by_id.get(row["id"]), row["milestone"]
            if not task or task["_entity"] != "task":
                continue
            old = milestone.name(self.ledger.by_id.get(row["id"]) or {}) if row["id"] in self.ledger.by_id else None
            twin = sorted(n for n in names if n.lower() == str(value).lower() and n != value)
            why = None if value is None else "a milestone name is letters, digits, _ and - (up to 32), starting " \
                "with a letter or digit" if not milestone.NAME.match(str(value)) else "{} is shaped like a task ID " \
                "(T- and digits)".format(value) if milestone.TASKLIKE.match(str(value)) else "{} is a task ID".format(
                    value) if str(value).lower() in ids else "{} differs from the milestone {} only by case".format(
                        value, twin[0]) if twin else None  # C6 compares effective milestones (P2c-1b item 1)
            moved = old and old != milestone.name({"milestone": value})
            rejection = milestone.open_rejection(self.ledger, old) if moved else None
            if rejection:
                why = "{} has the open rejection {}: answer it first (ordexa next)".format(old, rejection["id"])
            if why:
                self.errors.append(Finding("I02", location, "{}: {}".format(row["id"], why)))
                self.failed.add(row["id"])

    def hold_check(self, rows):
        """S2-U8 v4.6, on the batch's result (a release in the same batch counts). A new hold records its scope
        (``held_scope``). A held task cannot be withdrawn, lose scenarios or narrow its write scope, and its scenarios
        change only by being withdrawn with their requirement; gaining scenarios is fine. No other unfinished task
        may come to hold a live scenario of the same work, unless it held that requirement when the hold was made.
        A project HOLD refuses withdrawals."""
        merged = Ledger(self.entries, self.ledger.sources)
        merged.done, held = self.done, holds(merged)
        created = {i for i, _a in self.created}
        for d in [d for d in merged.of("decision") if d["id"] in created and d.get("hold") and merged.get(
                "task", d.get("task"))]:
            reqs = merged.live_requirements(merged.get("task", d["task"]))
            d["held_scope"] = {"work": {r: work_of(merged.by_id[r]) for r in sorted(reqs)}, "others": {
                t["id"]: sorted(self.ledger.live_requirements(t)) for t in self.ledger.of("task")}}  # before (W03)
        gone = {r["id"] for _l, r in rows if r.get("kind") == "requirement" and (r.get("withdrawn") or r.get(
            "deferred"))}  # withdrawn or deferred, as in retire_check (H5-02)
        for ident, hold in [(k, v) for k, v in held.items() if k != ALL and v.get("held_scope")]:
            scope, task = hold["held_scope"], merged.by_id.get(ident, {})
            for location, row in [(loc, r) for loc, r in rows if r.get("kind") == "scenario" and not r.get("_new")
                                  and r["id"] in task.get("scenarios", [])]:
                if set(row) - {"id", "kind", "withdrawn"} or self.by_id[row["id"]].get("requirement") not in gone:
                    self.errors.append(Finding("I02", location, "{} is held by {} on HOLD by {} (“{}”): read-only, "
                                               "except withdrawing or deferring it with its requirement".format(
                                                   row["id"], ident, hold["id"], one_line(hold.get("quote")))))
            for other in [t for t in merged.of("task") if t["id"] not in (ident, *(self.done - self.unfinished))]:
                for sid in [s for s in other.get("scenarios", []) if merged.get("scenario", s)]:
                    req = merged.get("scenario", sid).get("requirement")
                    if req not in scope["others"].get(other["id"], []) and merged.same_work(req, scope["work"]):
                        self.errors.append(Finding("I02", self.name, "{} would hold {} ({}), the same work as {} "
                                                   "holds on HOLD by {} (“{}”): wait for the release, or give the "
                                                   "scenario to {}".format(other["id"], sid, req, ident, hold["id"],
                                                                           one_line(hold.get("quote")), ident)))
        frozen = {t: "is on HOLD by {} (“{}”)".format(h["id"], one_line(h.get("quote"))) for t, h in held.items()
                  if t != ALL}
        lift = "it lifts when a counting approval {}: finish the task to its review, `ordexa next`, then add the " \
               "same batch again"
        frozen.update({t: "has an open {} ({})".format(why, lift.format("answers " + why[10:] if why.startswith(
            "rejection ") else "covers it")) for t, why in self.obliged.items() if t not in frozen})
        keep = "it keeps its scenarios and write scope: edit scenarios in place, add scenarios, or withdraw or " \
               "defer a scenario together with its requirement"
        for location, row in [(loc, r) for loc, r in rows if not r.get("_new") and r["id"] in frozen or r.get(
                "withdrawn") and ALL in held and r.get("kind") == "task"]:
            old, new, why = self.ledger.by_id.get(row["id"], {}), self.by_id[row["id"]], frozen.get(row["id"])
            lost = [s for s in set(old.get("scenarios", [])) - set(new.get("scenarios", [])) if not (
                self.by_id[s].get("withdrawn") and self.by_id[s].get("requirement") in gone)]
            if row.get("withdrawn") and (ALL in held or row["id"] in held):
                hold = held.get(ALL) or held[row["id"]]
                self.errors.append(Finding("I02", location, "{} is on HOLD by {} (“{}”): it cannot be withdrawn; {}"
                                           .format("the project" if ALL in held else row["id"], hold["id"], one_line(
                                               hold.get("quote")), keep)))
            elif why and not row.get("withdrawn") and (lost or any(not in_scope(p, new.get("write_scope", []))
                                                                   for p in old.get("write_scope", []))):
                self.errors.append(Finding("I02", location, "{} {}: {}".format(row["id"], why, keep.replace(
                    "edit scenarios in place, ", "") if row["id"] in held else keep + ", or withdraw the whole task "
                    "(it goes to the successor)")))
        for location, row in [(loc, r) for loc, r in rows if r.get("kind") == "scenario" and r.get("withdrawn")
                              and self.by_id[r["id"]].get("requirement") not in gone]:
            for ident in [t for t in self.obliged if row["id"] in self.by_id.get(t, {}).get("scenarios", [])
                          and not self.by_id[t].get("withdrawn")]:
                self.errors.append(Finding("I02", location, "{} {}: {}, or withdraw the whole task".format(
                    ident, frozen[ident], keep)))

    def scenario_defaults(self, new_ids):
        """Token from the ID; ``repeat`` 3 for high-risk requirements; MUST scenarios need a layer (D-03)."""
        for entry in self.entries:
            if entry["_entity"] != "scenario":
                continue
            requirement = self.by_id.get(entry.get("requirement"), {})
            if entry.get("layer") is None:
                if requirement.get("priority") == "MUST" and entry["id"] in new_ids:
                    self.errors.append(Finding("I02", entry["_loc"], "a scenario of a MUST requirement needs "
                                                                     "\"layer\": unit, integration or e2e"))
                    self.failed.add(entry["id"])
                entry["layer"] = entry.get("layer") or "unit"
            entry.setdefault("token", entry["id"].replace("-", "_"))
            if entry.get("repeat") is None:
                entry["repeat"] = 3 if requirement.get("risk") == "high" else 1

    def bases(self, rows):
        """The tool writes each task's basis at creation and at replan; a task's own changes (its scenarios, its
        constraints) update only those elements. Editing a task whose basis changed needs ``replan`` (I02)."""
        ledger, created = Ledger(self.entries, self.ledger.sources), {ident for ident, _alias in self.created}
        for task in [t for t in ledger.of("task") if t["id"] not in self.done]:  # risk only rises after begin
            floors = [(self.begun.get(t["id"]) or "low", t["id"]) for t in [task] + ledger.predecessors(task)]
            floor, source = max(floors, key=lambda f: RISKS.index(f[0]))  # a successor's from its predecessors (V04)
            if RISKS.index(floor) > RISKS.index(ledger.risk(task)[0]):
                task.update({"risk_floor": floor, "risk_floor_from": source})
        closing = {d["id"] for d in ledger.of("decision") if d["id"] in created and d.get("closes") and not any(
            d.get(f) for f in ("overturns", "amends", "on", "corrects"))}
        for task in [t for t in ledger.of("task") if t.get("basis") is not None]:
            task["basis"].update({k: v for k, v in ledger.basis(task).items() if k in closing})  # S2-U2, in place
        for location, row in rows:
            task = self.by_id.get(row.get("id"))
            if row.get("kind") != "task" or task is None or task["id"] in self.failed | self.done or task.get(
                    "withdrawn"):  # a DONE task's basis is rewritten by amend apply (P2b-1 §3.4)
                continue
            derived = ledger.risk(dict(task, risk=None))[0]
            if "risk" in row and RISKS.index(row["risk"] or "low") < RISKS.index(derived):
                self.errors.append(Finding("I02", location, "{}: risk {} is below the {} its requirements give; a "
                                           "task's risk may only raise it".format(task["id"], row["risk"], derived)))
            before, now = task.get("basis"), ledger.basis(task)
            if task["id"] in created or before is None:
                task["basis"], task["basis_src"] = now, ledger.basis_src(task)
            elif "replan" in row and now == before:
                self.errors.append(Finding("I02", location, "{}: replan is accepted only when its basis changed; "
                                           "nothing changed".format(task["id"])))
            elif "replan" in row:
                task["basis_before"], task["basis"], task["basis_src"] = before, now, ledger.basis_src(task)
                task["basis_src_before"] = (self.ledger.by_id.get(task["id"]) or {}).get("basis_src") or {}
            else:
                old = self.ledger.by_id.get(task["id"], {})
                fields = ("scenarios", "constrained_by")
                added = {f: sorted(set(task.get(f, [])) - set(old.get(f, []))) for f in fields}
                removed = {f: sorted(set(old.get(f, [])) - set(task.get(f, []))) for f in fields}
                fresh, tied = ledger.basis(added), set(self.ledger.basis(removed)) - set(now)
                task["basis"] = dict({k: v for k, v in before.items() if k not in tied},
                                     **{k: v for k, v in fresh.items() if k not in before})
                src = dict(task.get("basis_src") or {}, **{k: v for k, v in ledger.basis_src(task).items() if k not in (
                    task.get("basis_src") or {})})
                task["basis_src"] = {k: v for k, v in src.items() if k in task["basis"]}
                if ledger.stale(task):
                    self.errors.append(Finding("I02", location, "{}: its basis changed ({}); add \"replan\": "
                                               "\"<what changed, or why nothing needs to>\" to this line".format(
                                                   task["id"], ", ".join(ledger.stale(task)))))

    def retire_check(self, rows):
        """S2-U5: a requirement withdrawn or deferred in this batch takes its scenarios with it, in the same batch,
        and every task that holds them gets a ``replan`` line."""
        gone = {r["id"] for _loc, r in rows if r.get("kind") == "requirement" and (r.get("withdrawn") or r.get(
            "deferred"))}
        replanned = {r["id"] for _loc, r in rows if r.get("kind") == "task" and ("replan" in r or r.get("withdrawn"))}
        for location, row in [(loc, r) for loc, r in rows if r["id"] in gone]:
            items = [i["id"] for k in ("open", "conflict", "reference") for i in self.ledger.of(k) if row.get(
                "withdrawn") and row["id"] in as_list(self.by_id[i["id"]].get("on")) and not self.by_id[i["id"]].get(
                "withdrawn")]  # read from the batch's result: an item pointed elsewhere is done (H4-05)
            items += [a["id"] for a in self.ledger.of("assumption") if set(items) & set(as_list(self.by_id[a["id"]].get(
                "covers"))) and not self.by_id[a["id"]].get("withdrawn")]  # one round for all of them (H2-09)
            retiring = {s["id"] for s in self.ledger.of("scenario") if s.get("requirement") == row["id"]}
            live = sorted(s for s in retiring if not self.by_id[s].get("withdrawn"))
            holders = sorted({t["id"] for t in self.ledger.of("task") if set(t.get("scenarios", [])) & retiring}
                             - replanned - self.done)
            for what, ids in (("withdraw its scenarios", live), ("add a replan line for", holders), (
                    "withdraw (or point elsewhere) its open items, conflicts, references and assumptions", items)):
                if ids:
                    self.errors.append(Finding("I02", location, "{} leaves scope: in the same batch, {} {}".format(
                        row["id"], what, ", ".join(ids))))

    def done_deltas(self, rows, with_basis):
        """P2b-1 §3.1: for each DONE task, what this batch changes. {T: {"loc", "behaviour", "description", "basis",
        "drift", "replan", "withdrawn", "lines"}}; ``lines`` are the rows that edit its entry or a scenario it holds;
        only real changes count: a line that re-sends values, or touches only retired scenarios, is no change
        (P2b-1b item 3)."""
        before, after, found = self.ledger, Ledger(self.entries, self.ledger.sources), {}
        for ident in sorted(self.done):
            old, new = before.get("task", ident) or {}, after.get("task", ident) or {}
            if self.by_id.get(ident, {}).get("withdrawn"):  # P2b-1b item 5: never through add or an amendment
                found[ident] = {"behaviour": [], "description": [], "basis": [], "drift": [], "replan": None,
                                "withdrawn": True, "lines": [], "loc": next((loc for loc, r in rows if r.get(
                                    "id") == ident), self.name)}
                continue
            olive = [s for s in old.get("scenarios", []) if before.get("scenario", s)]
            nlive = [s for s in new.get("scenarios", []) if after.get("scenario", s)]
            delta = {"behaviour": ["{} new".format(s) for s in nlive if s not in olive], "replan": None,
                     "description": [f for f in DESCRIPTION if old.get(f) != new.get(f)] + [
                         "{} left".format(s) for s in olive if s not in new.get("scenarios", [])],
                     "lines": [loc for loc, r in rows if r.get("id") == ident or r.get("id") in old.get(
                         "scenarios", []) and set(r) - {"id", "kind", "withdrawn"}]}
            for sid in [s for s in nlive if s in olive]:
                a, b = before.get("scenario", sid), after.get("scenario", sid)
                delta["behaviour"] += ["{} {}".format(sid, f) for f in BEHAVIOUR if a.get(f) != b.get(f)]
                delta["description"] += ["{} title".format(sid)] * (a.get("title") != b.get("title"))
            delta["replan"] = next((loc for loc, r in rows if r.get("id") == ident and "replan" in r and r[
                "replan"] != old.get("replan")), None)
            delta["withdrawn"] = False
            if with_basis:
                delta["drift"] = before.drift(old)
                delta["basis"] = sorted(set(after.drift(new)) - set(delta["drift"]))
            delta["lines"] = delta["lines"] if any(delta.get(k) for k in ("behaviour", "description", "replan")) else []
            delta["loc"] = (delta["lines"] or [self.name])[0]
            found[ident] = delta
        return found

    def redirects(self, rows):
        """``add`` (P2b-1 §3.2): any line that edits a DONE task or a scenario it holds, and any basis change of a
        DONE task, is refused with the one amendment line to add; the replan lines owed by other tasks are listed."""
        found, touched = [], []
        for ident, d in self.deltas.items():
            if d["withdrawn"]:
                found.append(Finding("I02", d["loc"], withdraw_done(ident)))
            elif d["lines"] or d["basis"]:
                what = ", ".join(d["behaviour"] + d["description"] + (["replan"] if d["replan"] else [])) or (
                    "basis: " + ", ".join(d["basis"]) if d["basis"] else "its entry")
                touched.append(ident)
                found.append(Finding("I02", d["loc"], "{} is DONE and this batch changes it ({}); a DONE task changes "
                                     "only through an amendment: add the line {} to this batch, then run ordexa amend "
                                     "propose --from {}".format(ident, what, AMEND_LINE, self.name)))
        if found:
            found += self.owed_replans(rows)
        return found

    def owed_replans(self, rows, mark=False):
        """TODO and in-progress tasks whose basis this batch changes and that carry no replan line in it."""
        after, lines = Ledger(self.entries, self.ledger.sources), {r.get("id") for _l, r in rows if "replan" in r}
        owed = [t for t in after.of("task") if t["id"] not in self.done | lines and set(after.stale(t)) - set(
            self.ledger.stale(self.ledger.get("task", t["id"]) or t))]
        if mark or not owed:
            return owed
        return [Finding("I02", self.name, "this batch also changes the basis of {}: add {} to it; without them they "
                        "become BLOCKED until you do".format(", ".join("{} ({})".format(t["id"], "in progress" if t[
                            "id"] in self.begun else "TODO") for t in owed), " and ".join(json.dumps(
                                {"id": t["id"], "replan": "<what changed, or why nothing needs to>"},
                                ensure_ascii=False, separators=(",", ":")) for t in owed)))]

    def deferral_check(self):
        """``deferred`` is allowed only on SHOULD/COULD requirements (a MUST changes priority first)."""
        for entry in self.entries:
            if entry["_entity"] == "requirement" and not entry.get("withdrawn") and entry.get("deferred") \
                    and entry.get("priority") == "MUST" and entry["_loc"].startswith(self.name + ":"):
                self.errors.append(Finding("I02", entry["_loc"], "{} is MUST and cannot be deferred; the owner "
                                           "changes its priority first (priority_source owner + a decision)".format(
                                               entry["id"])))
                self.failed.add(entry["id"])


def withdraw_done(ident):
    """The refusal for withdrawing a DONE task (P2b-1b item 5)."""
    return "{} is DONE and cannot be withdrawn: reopen it first with an amendment ({}), then withdraw it or let a " \
           "new task take it over".format(ident, json.dumps({"kind": "amendment", "reason": "<why>", "reopen": [ident]},
                                                         ensure_ascii=False, separators=(",", ":")))


def apply_batch(ledger, config, batch_name, text, done=(), begun=None, obliged=None, amending=False, reopen=()):
    """Merge a batch into a copy of the ledger. Returns (new ledger, created, updated, errors, failed IDs).
    ``done``: the DONE task IDs (from the run records), which are read-only (§5.5.4); ``begun``: task ID -> its risk
    at begin, the floor of its risk (D-11 trigger 1 v4.5)."""
    batch = _Batch(ledger, config, batch_name, done, begun, obliged)
    batch.amending = amending
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        location = "{}:{}".format(batch_name, number)
        try:
            row = json.loads(line)
            secrets.check(location, row)  # every decoded string (P2c-2 §2.6, P2c-2b item 2)
            batch.first_pass(location, row)
            rows.append((location, row))
        except ValueError as exc:
            batch.errors.append(Finding("I01", location, "line is not valid JSON: {}".format(exc)))
        except OrdexaError as error:
            batch.errors.extend(error.findings)
            if isinstance(row, dict) and row.get("_new"):
                batch.failed.add(row["id"])
    for location, row in rows:
        try:
            batch.second_pass(location, row)
        except OrdexaError as error:
            batch.errors.extend(error.findings)
            batch.failed.add(row["id"])
    batch.scenario_defaults({ident for ident, _alias in batch.created})
    batch.deferral_check()
    batch.retire_check(rows)
    batch.deltas = batch.done_deltas(rows, False)
    batch.unfinished = {t for t, d in batch.deltas.items() if d["behaviour"]} | set(reopen) if amending else set()
    batch.hold_check(rows)
    batch.milestone_check(rows)
    batch.bases(rows)
    batch.deltas = batch.done_deltas(rows, True)
    batch.errors += [] if amending else batch.redirects(rows)
    from ordexa import omissions
    refused = omissions.batch_errors(batch.entries, batch.by_id, [(loc, r) for loc, r in rows if r[
        "id"] not in batch.failed])
    batch.errors += refused
    batch.failed |= {r["id"] for loc, r in rows if any(f.location == loc for f in refused)}  # no E01 on top
    merged = Ledger(batch.entries, ledger.sources)
    merged.deltas, merged.replanned = batch.deltas, {r.get("id") for _l, r in rows if "replan" in r}
    return merged, batch.created, batch.updated, batch.errors, batch.failed


def location_finding(code, entry, message):
    """A blocking finding located at an entry's ledger (or batch) line."""
    return Finding(code, entry["_loc"], message, entry=entry.get("id"))
