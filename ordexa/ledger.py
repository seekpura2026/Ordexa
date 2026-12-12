"""The specification ledger: ``.ordexa/ledger/<module>/<entity>.jsonl``, one entry per line.

``add --from <batch.jsonl>`` is the only write path for agents. A batch line is a JSON
object with a ``kind``. New entries get tool-assigned IDs; ``"as": "name"`` gives a local
alias that later lines of the same batch reference as ``"@name"``. A line with an existing
``"id"`` updates the given fields of that entry. Errors point to the batch line.
"""
import json
import re

from ordexa.errors import Finding, OrdexaError
from ordexa.project import DEFAULT_MODULE, canonical, sha
from ordexa.util import paths

LEDGER = ".ordexa/ledger"
ENTITIES = ("requirement", "scenario", "task", "item", "review", "exclusion")
ITEM_TYPES = ("open", "assumption", "decision", "conflict", "external")
PREFIX = {"requirement": "R", "scenario": "SC", "task": "T", "open": "Q", "assumption": "A",
          "decision": "D", "conflict": "C", "external": "X", "exclusion": "EX", "review": "RV"}
MODULE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")

# field -> (type, required, default). Types: str, bool, int, strs, paths, blocks,
# enum:<a,b>, ref:<kind>, refs:<kind>, heading, block.
SPEC = {
    "requirement": {"statement": ("str", True, None), "priority": ("enum:MUST,SHOULD,COULD", True, None),
                    "source_ids": ("strs", False, []), "blocks": ("blocks", False, []),
                    "risk": ("enum:low,normal,high", False, "normal")},
    "scenario": {"requirement": ("ref:requirement", True, None), "title": ("str", True, None),
                 "negative": ("bool", False, False), "layer": ("enum:unit,integration,e2e", False, "unit"),
                 "env": ("enum:fake,sandbox,live", False, "fake"), "repeat": ("int", False, None),
                 "token": ("str", False, None)},
    "task": {"outcome": ("str", True, None), "scenarios": ("refs:scenario", False, []),
             "write_scope": ("paths", True, None), "test_support": ("paths", False, []),
             "depends_on": ("refs:task", False, []), "risk": ("enum:low,normal,high", False, "normal"),
             "constrained_by": ("refs:requirement", False, []), "replanned_for": ("refs:decision", False, [])},
    "open": {"on": ("refs:requirement", True, None), "text": ("str", True, None),
             "blocking": ("bool", False, True), "status": ("enum:open,closed", False, "open")},
    "assumption": {"covers": ("ref:open", True, None), "text": ("str", True, None)},
    "decision": {"text": ("str", True, None), "channel": ("enum:chat,document", True, None),
                 "closes": ("ref:open", False, None), "overturns": ("refs:assumption", False, []),
                 "quote": ("str", False, None)},
    "conflict": {"on": ("refs:requirement", True, None), "text": ("str", True, None)},
    "external": {"text": ("str", True, None), "for": ("refs:requirement", False, []),
                 "status": ("enum:NOT_CONFIGURED,SANDBOX,LIVE_VERIFIED", False, "NOT_CONFIGURED")},
    "exclusion": {"heading": ("heading", False, None), "block": ("block", False, None),
                  "reason": ("str", True, None)},
}
COMMON = ("kind", "id", "as", "module")


def kind_of(entry):
    """Batch kind of a stored entry: the entity name, or the item type."""
    return entry.get("type") if entry["_entity"] == "item" else entry["_entity"]


def entity_of(kind):
    """Ledger entity (file name) for a batch kind."""
    return "item" if kind in ITEM_TYPES else kind


def public(entry):
    """The stored form of an entry (internal ``_`` keys removed)."""
    return {key: value for key, value in entry.items() if not key.startswith("_")}


class Ledger:
    """All ledger entries in memory, with their file locations."""

    def __init__(self, entries):
        self.entries = entries
        self.by_id = {}
        for entry in entries:
            self.by_id.setdefault(entry.get("id"), entry)

    @classmethod
    def load(cls, root):
        """Read every ``<module>/<entity>.jsonl`` file."""
        entries = []
        folder = paths.contained(root, LEDGER)
        if not folder.is_dir():
            return cls(entries)
        for module_dir in sorted(p for p in folder.iterdir() if p.is_dir()):
            for entity in ENTITIES:
                rel = "{}/{}/{}.jsonl".format(LEDGER, module_dir.name, entity)
                if not paths.contained(root, rel).is_file():
                    continue
                for number, line in enumerate(paths.read_text(root, rel).splitlines(), 1):
                    if not line.strip():
                        continue
                    location = "{}:{}".format(rel, number)
                    try:
                        entry = json.loads(line)
                    except ValueError as exc:
                        raise OrdexaError("I01", location, "ledger line is not valid JSON: {}".format(exc))
                    if not isinstance(entry, dict):
                        raise OrdexaError("I01", location, "ledger line is not a JSON object")
                    entry.update({"_module": module_dir.name, "_entity": entity, "_loc": location})
                    entries.append(entry)
        return cls(entries)

    def of(self, kind):
        """Entries of one batch kind, in file order."""
        return [entry for entry in self.entries if kind_of(entry) == kind]

    def get(self, kind, ident):
        """The entry with this ID if it has this kind, else None."""
        entry = self.by_id.get(ident)
        return entry if entry is not None and kind_of(entry) == kind else None

    def digest(self, with_reviews=True):
        """sha256 over all entries (optionally without reviews), independent of file order."""
        rows = sorted(canonical(public(e)) for e in self.entries if with_reviews or e["_entity"] != "review")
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

    if ftype in ("str", "heading", "block", "ref:requirement", "ref:open") and not isinstance(value, str):
        bad("a string")
    if ftype == "str" and not value.strip():
        bad("a non-empty string")
    if ftype == "bool" and not isinstance(value, bool):
        bad("true or false")
    if ftype == "int" and (not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 100):
        bad("an integer from 1 to 100")
    if ftype.startswith("enum:") and value not in ftype[5:].split(","):
        bad("one of " + ftype[5:])
    if ftype in ("strs", "paths", "blocks") or ftype.startswith("refs:"):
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
            raise OrdexaError("E01", location, "alias {} is not defined earlier in this batch".format(value))
        return aliases[value[1:]]
    return value


def apply_batch(ledger, config, batch_name, text):
    """Merge a batch into a copy of the ledger. Returns (new ledger, created, updated)."""
    entries = [dict(entry) for entry in ledger.entries]
    by_id = {entry.get("id"): entry for entry in entries}
    aliases, created, updated, taken = {}, [], [], set()
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        location = "{}:{}".format(batch_name, number)
        try:
            row = json.loads(line)
        except ValueError as exc:
            raise OrdexaError("I01", location, "line is not valid JSON: {}".format(exc))
        if not isinstance(row, dict) or row.get("kind") not in SPEC:
            raise OrdexaError("I02", location, "each line needs \"kind\": one of " + ", ".join(SPEC))
        unknown = sorted(set(row) - set(SPEC[row["kind"]]) - set(COMMON))
        if unknown:
            raise OrdexaError("I02", location, "unknown field(s) for {}: {}".format(row["kind"], ", ".join(unknown)))
        if "id" in row:
            target = by_id.get(row["id"])
            if target is None:
                raise OrdexaError("E01", location, "update of unknown ID " + str(row["id"]))
            if kind_of(target) != row["kind"]:
                message = "{} is a {}, not a {}".format(row["id"], kind_of(target), row["kind"])
                raise OrdexaError("I02", location, message)
        else:
            row["id"] = ledger.next_id(row["kind"], taken)
            taken.add(row["id"])
        if "as" in row:
            if not isinstance(row["as"], str) or row["as"] in aliases:
                raise OrdexaError("E02", location, "alias {} is defined twice in this batch".format(row["as"]))
            aliases[row["as"]] = row["id"]
        rows.append((location, row))
    for location, row in rows:
        kind = row["kind"]
        fields = {}
        for field, value in row.items():
            if field in SPEC[kind]:
                fields[field] = _check_value(kind, field, _resolve(value, aliases, location), location)
        if row["id"] in by_id:
            target = by_id[row["id"]]
            if row.get("module", target["_module"]) != target["_module"]:
                raise OrdexaError("I02", location, "the module of an entry cannot change")
            target.update(fields)
            target["_loc"] = location
            updated.append(row["id"])
            continue
        module = row.get("module") or (config.get("modules") or [DEFAULT_MODULE])[0]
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
        entry.update({"_module": module, "_entity": entity_of(kind), "_loc": location})
        entries.append(entry)
        by_id[entry["id"]] = entry
        created.append((row["id"], row.get("as")))
    _fill_scenario_defaults(entries, by_id)
    return Ledger(entries), created, updated


def _fill_scenario_defaults(entries, by_id):
    """Token ``SC_0001`` from the ID; ``repeat`` 3 for high-risk requirements, else 1 (D-03)."""
    for entry in entries:
        if entry["_entity"] != "scenario":
            continue
        entry.setdefault("token", entry["id"].replace("-", "_"))
        if entry.get("repeat") is None:
            requirement = by_id.get(entry.get("requirement"), {})
            entry["repeat"] = 3 if requirement.get("risk") == "high" else 1


def location_finding(code, entry, message):
    """A blocking finding located at an entry's ledger (or batch) line."""
    return Finding(code, entry["_loc"], message, entry=entry.get("id"))
