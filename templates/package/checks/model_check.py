#!/usr/bin/env python3
"""Validate the MODEL/ business/technical model before any package generation.

The model is authored and reviewed by the agent; this checker only verifies
structure and cross-file references. It never invents a business object,
transaction, page, provider or ledger entry.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_index  # noqa: E402

MODEL_FILES = {
    "objects": "objects.json",
    "transactions": "transactions.json",
    "roles": "roles.json",
    "journeys": "journeys.json",
    "pages": "pages.json",
    "providers": "providers.json",
    "ledger": "ledger.json",
}
GATED_SECTIONS = ("objects", "transactions", "roles", "journeys", "pages", "providers", "ledger")
WRITE_CLASSES = {"DIRECT_OWNER", "ATOMIC_PARTICIPANT", "SYSTEM_SHARED",
                 "COMMAND_TO_OWNER", "EVENT_TO_OWNER", "SCHEMA_TRIGGER", "BOOTSTRAP"}
SYSTEM_SHARED_OBJECTS = {"outbox", "audit", "idempotency", "idempotency_key"}
UX_STATES = ("empty", "loading", "error", "partial", "conflict",
             "denied", "unknown", "success")
UX_PAGE_FIELDS = ("surface", "browsers", "viewports", "start_state", "locators",
                  "expected_visible_state", "axe_scope", "keyboard_sequence",
                  "touch_target_px", "visual_baseline", "component_refs")
PAGE_GATE_FIELDS = ("task_id", "command", "oracle", "required_artifacts",
                    "actor", "viewport", "axe", "keyboard", "touch")
PAGE_GATE_ARTIFACTS = {"axe_report", "keyboard_trace", "layout_metrics"}
VIEWPORT_PX = re.compile(r"^(\d{2,5})\s*[xX]\s*(\d{2,5})$")


def _viewport_px(value) -> str:
    if isinstance(value, dict):
        width, height = value.get("width"), value.get("height")
        if str(width or "").isdigit() and str(height or "").isdigit():
            return f"{int(width)}x{int(height)}"
        value = value.get("viewport") or value.get("px") or ""
    match = VIEWPORT_PX.match(str(value or "").strip())
    return f"{match.group(1)}x{match.group(2)}" if match else ""


def _hex_rgb(value: str):
    text = str(value or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6:
        return None
    try:
        return tuple(int(text[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return None


def contrast_ratio(foreground: str, background: str) -> float | None:
    fg, bg = _hex_rgb(foreground), _hex_rgb(background)
    if fg is None or bg is None:
        return None

    def luminance(rgb):
        values = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2]

    a, b = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def _text(value) -> str:
    return str(value or "").strip()


def validate_write_classes(objects: list, transactions: list) -> list[dict]:
    """D6 write-class gate: every write is direct, atomic, shared, routed or
    triggered. No transaction may reach another aggregate's table directly."""
    findings = []

    def add(code, path, issue, fix=""):
        findings.append({"severity": "P1", "code": code, "path": path,
                         "issue": issue, "fix": fix})

    by_object = {str(o.get("object_id")): o for o in objects if isinstance(o, dict)}
    for tx in transactions:
        if not isinstance(tx, dict):
            continue
        tid = str(tx.get("transaction_id") or "?")
        path = f"MODEL/transactions.json#{tid}"
        declared = tx.get("write_classes")
        write_objects = [_text(x) for x in as_list(tx.get("write_objects")) if _text(x)]
        tx_objects = [_text(x) for x in as_list(tx.get("objects")) if _text(x)]
        if declared is None:
            # Multiple aggregates in one atomic transaction are still the same
            # owner. Classification becomes mandatory only when the model
            # declares another writer, another object owner, or an event route.
            cross_owner = False
            owner = _text(tx.get("owner_task"))
            # Only written objects need a write class. Read objects may belong
            # to another owner without turning the transaction into a writer.
            for oid in (write_objects or tx_objects):
                obj = by_object.get(oid) or {}
                obj_owner = _text(obj.get("owner_task"))
                if obj_owner and not owner:
                    cross_owner = True
                elif obj_owner and owner and obj_owner != owner:
                    cross_owner = True
                writers = {_text(x) for x in as_list(obj.get("writer_tasks")) if _text(x)}
                if writers and (not owner or writers - {owner}):
                    cross_owner = True
                if as_list(obj.get("event_routes")):
                    cross_owner = True
            if cross_owner:
                add("WRITE_CLASS_MISSING", path,
                    "A cross-owner transaction has no write_classes.",
                    "Declare one class per write object; default deny.")
            continue
        if not isinstance(declared, dict) or not declared:
            add("WRITE_CLASS_INVALID", path, "write_classes must be a non-empty object.")
            continue
        if set(write_objects) != set(tx_objects):
            add("WRITE_OBJECTS_MISMATCH", path,
                f"write_objects={sorted(write_objects)} != objects={sorted(tx_objects)}.")
        if set(map(str, declared)) != set(write_objects):
            add("WRITE_CLASS_OBJECT_MISMATCH", path,
                f"write_classes keys={sorted(map(str, declared))} != write_objects={sorted(write_objects)}.")
        owner = _text(tx.get("owner_task"))
        if not owner:
            add("WRITE_OWNER_MISSING", path, "A classified transaction must declare owner_task.")
        deferred = {_text(x.get("object")) for x in as_list(tx.get("deferred_writes")) if isinstance(x, dict)}
        triggers = {_text(x.get("object")): x for x in as_list(tx.get("trigger_writes")) if isinstance(x, dict)}
        for oid, raw_class in declared.items():
            oid = _text(oid)
            cls = _text(raw_class).upper()
            obj = by_object.get(oid)
            if cls not in WRITE_CLASSES:
                add("WRITE_CLASS_UNKNOWN", path, f"{oid}: class={cls or 'MISSING'!r}.")
                continue
            if obj is None:
                add("WRITE_CLASS_UNKNOWN_OBJECT", path, f"{oid}: unknown object.")
                continue
            commands = {_text(x) for x in as_list(obj.get("commands")) if _text(x)}
            obj_owner = _text(obj.get("owner_task"))
            if cls == "DIRECT_OWNER":
                if not obj_owner:
                    add("WRITE_OBJECT_OWNER_MISSING", path, f"{oid}: direct write needs object owner_task.")
                elif obj_owner != owner:
                    add("WRITE_DIRECT_NOT_OWNER", path,
                        f"{oid}: direct writer {owner!r} != object owner {obj_owner!r}.")
                if oid in deferred or oid in triggers:
                    add("WRITE_CLASS_CONFLICT", path, f"{oid}: direct write also declared deferred/trigger.")
            elif cls == "ATOMIC_PARTICIPANT":
                if _text(tx.get("consistency")).upper() != "ATOMIC":
                    add("WRITE_ATOMIC_CONSISTENCY", path,
                        f"{oid}: ATOMIC_PARTICIPANT requires consistency=ATOMIC.")
                writers = {_text(x) for x in as_list(obj.get("writer_tasks")) if _text(x)}
                if not writers:
                    add("WRITE_WRITER_TASKS_MISSING", path, f"{oid}: atomic participant needs writer_tasks.")
                elif owner not in writers:
                    add("WRITE_ATOMIC_NOT_PARTICIPANT", path,
                        f"{oid}: {owner!r} is not declared in writer_tasks.")
            elif cls == "SYSTEM_SHARED":
                if oid.lower() not in SYSTEM_SHARED_OBJECTS and not any(
                        oid.lower().startswith(prefix) for prefix in SYSTEM_SHARED_OBJECTS):
                    add("WRITE_SYSTEM_SHARED_SCOPE", path,
                        f"{oid}: SYSTEM_SHARED is limited to outbox/audit/idempotency.")
                if tx.get("shared_authority") is not True:
                    add("WRITE_SHARED_AUTHORITY", path,
                        f"{oid}: SYSTEM_SHARED requires shared_authority=true.")
            elif cls == "COMMAND_TO_OWNER":
                contract = tx.get("owner_commands") if isinstance(tx.get("owner_commands"), dict) else {}
                row = contract.get(oid) if isinstance(contract.get(oid), dict) else {}
                target_owner = _text(row.get("owner_task"))
                handler = _text(row.get("target_handler") or row.get("handler"))
                if not target_owner or (obj_owner and target_owner != obj_owner):
                    add("WRITE_COMMAND_OWNER", path,
                        f"{oid}: owner_commands must target the object owner {obj_owner!r}.")
                if handler not in commands:
                    add("WRITE_COMMAND_HANDLER", path,
                        f"{oid}: target handler {handler!r} is not an object command.")
                for key in ("request_schema", "response_schema", "idempotency"):
                    if not _text(row.get(key)):
                        add("WRITE_COMMAND_CONTRACT", path, f"{oid}: {key} is missing.")
            elif cls == "EVENT_TO_OWNER":
                event_names = {_text(x) for x in as_list(tx.get("events")) if _text(x)}
                routes = [r for r in as_list(obj.get("event_routes")) if isinstance(r, dict)]
                route = next((r for r in routes if _text(r.get("event")) in event_names), None)
                if route is None:
                    add("WRITE_EVENT_ROUTE_MISSING", path,
                        f"{oid}: no event route matches this transaction's events.")
                    continue
                from_task = _text(route.get("from_task"))
                to_task = _text(route.get("to_task"))
                handler = _text(route.get("handler"))
                if from_task and owner and from_task != owner:
                    add("WRITE_EVENT_FROM_TASK", path,
                        f"{oid}: route from_task {from_task!r} != transaction owner {owner!r}.")
                if not to_task:
                    add("WRITE_EVENT_TO_TASK", path, f"{oid}: route needs to_task.")
                if handler not in commands:
                    add("WRITE_EVENT_HANDLER", path,
                        f"{oid}: handler {handler!r} is not an object command.")
                for key in ("payload", "idempotency", "ordering", "retry", "denial"):
                    if not route.get(key):
                        add("WRITE_EVENT_CONTRACT", path, f"{oid}: event route {key} is missing.")
            elif cls == "SCHEMA_TRIGGER":
                trigger = triggers.get(oid)
                if not trigger:
                    add("WRITE_TRIGGER_MISSING", path, f"{oid}: no trigger_writes entry.")
                else:
                    if not _text(trigger.get("trigger") or trigger.get("function")):
                        add("WRITE_TRIGGER_FUNCTION", path, f"{oid}: trigger/function is missing.")
                    if not _text(trigger.get("executor_task")):
                        add("WRITE_TRIGGER_EXECUTOR", path, f"{oid}: executor_task is missing.")
                    if (not trigger.get("non_lifecycle")
                            and not (_text(trigger.get("before")) or _text(trigger.get("after")))):
                        add("WRITE_TRIGGER_LIFECYCLE", path,
                            f"{oid}: before/after is required unless non_lifecycle is declared.")
                if oid in deferred:
                    add("WRITE_CLASS_CONFLICT", path, f"{oid}: trigger and deferred write cannot coexist.")
            elif cls == "BOOTSTRAP":
                if not (tx.get("bootstrap") is True
                        or _text(tx.get("mode")).upper() in {"SEED", "MIGRATION"}
                        or _text(tx.get("bootstrap_reason"))):
                    add("WRITE_BOOTSTRAP_UNDECLARED", path,
                        f"{oid}: BOOTSTRAP needs bootstrap=true, mode SEED/MIGRATION or a reason.")
        for row in as_list(tx.get("deferred_writes")):
            if not isinstance(row, dict):
                add("WRITE_DEFERRED_INVALID", path, "deferred_writes rows must be objects.")
                continue
            oid = _text(row.get("object"))
            if oid not in write_objects:
                add("WRITE_DEFERRED_UNKNOWN", path, f"deferred object {oid!r} is not a write object.")
            for key in ("by_task", "via"):
                if not _text(row.get(key)):
                    add("WRITE_DEFERRED_FIELD", path, f"deferred {oid}: {key} is missing.")
            if oid in triggers:
                add("WRITE_CLASS_CONFLICT", path, f"{oid}: deferred and trigger write cannot coexist.")
        for oid, row in triggers.items():
            if oid not in write_objects:
                add("WRITE_TRIGGER_UNKNOWN", path, f"trigger object {oid!r} is not a write object.")
    return findings


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def as_list(value) -> list:
    """A scalar where a list is expected is a model defect, not a checker crash."""
    return value if isinstance(value, list) else []


def run(root: Path) -> dict:
    findings = []

    def add(sev, code, path, issue, fix=""):
        findings.append({"severity": sev, "code": code, "path": path, "issue": issue, "fix": fix})

    plan = load(root / "construction/effective-plan.json") or {}
    declared = load(root / "construction/PLAN_MAPPING.json") or load(root / "ONEPACK_PLAN.json") or {}
    legacy = isinstance(plan, dict) and plan.get("legacy") is True
    if not isinstance(declared, dict) or not declared:
        declared = plan if isinstance(plan, dict) else {}
    # build_onepack promotes every non-legacy plan to hardening=true. Use the
    # same rule before effective-plan.json exists so build_plan -> build_onepack
    # -> build_plan is idempotent instead of flipping UX strictness mid-loop.
    hardening = bool(plan.get("hardening")) if isinstance(plan, dict) else False
    if not hardening and isinstance(declared, dict) and declared and declared.get("legacy") is not True:
        hardening = True
    page_gates_disabled = any(
        isinstance(doc, dict) and doc.get("ux_page_gates") is False
        for doc in (plan, declared))
    model = root / "MODEL"
    applicability_path = model / "APPLICABILITY.json"
    applicability = load(applicability_path)
    decisions = {name: "REQUIRED" for name in GATED_SECTIONS}
    model_decision = "REQUIRED"
    profile = ""
    if not applicability_path.is_file():
        add("P1", "MODEL_APPLICABILITY_MISSING", "MODEL/APPLICABILITY.json",
            "MODEL has no applicability declaration; every section is assumed REQUIRED.",
            "Declare REQUIRED/N/A per section with a reason, source_refs and an independent review.")
    elif not isinstance(applicability, dict):
        add("P1", "MODEL_APPLICABILITY_INVALID", "MODEL/APPLICABILITY.json",
            "APPLICABILITY.json is not a JSON object.")
        applicability = None
    else:
        profile = str(applicability.get("profile") or "")
        model_decision = str(applicability.get("model_decision") or "").upper()
        if model_decision not in {"REQUIRED", "NOT_APPLICABLE"}:
            add("P1", "MODEL_APPLICABILITY_INVALID", "MODEL/APPLICABILITY.json",
                f"model_decision={model_decision or 'MISSING'!r}; use REQUIRED or NOT_APPLICABLE.")
            model_decision = "REQUIRED"
        rows = applicability.get("sections") if isinstance(applicability.get("sections"), dict) else {}
        review = applicability.get("review") if isinstance(applicability.get("review"), dict) else {}
        extra_sections = sorted(set(rows) - set(GATED_SECTIONS))
        if extra_sections:
            add("P1", "MODEL_APPLICABILITY_SCHEMA", "MODEL/APPLICABILITY.json",
                f"Unknown sections: {extra_sections[:8]}.")
        extra_top = sorted(set(applicability) - {"schema_version", "profile", "model_decision",
                                                 "sections", "review"})
        if extra_top:
            add("P1", "MODEL_APPLICABILITY_SCHEMA", "MODEL/APPLICABILITY.json",
                f"Unexpected top-level keys: {extra_top[:8]}.")
        if str(applicability.get("schema_version") or "") != "1.0":
            add("P1", "MODEL_APPLICABILITY_SCHEMA", "MODEL/APPLICABILITY.json",
                "schema_version must be '1.0'.")
        if not str(applicability.get("profile") or "").strip():
            add("P1", "MODEL_APPLICABILITY_SCHEMA", "MODEL/APPLICABILITY.json",
                "profile must be a non-empty string.")
        for name, row in rows.items():
            if not isinstance(row, dict):
                add("P1", "MODEL_APPLICABILITY_SCHEMA", f"MODEL/APPLICABILITY.json#{name}",
                    "Section declaration must be an object.")
                continue
            extra = sorted(set(row) - {"decision", "reason", "source_refs"})
            if extra:
                add("P1", "MODEL_APPLICABILITY_SCHEMA", f"MODEL/APPLICABILITY.json#{name}",
                    f"Unexpected section keys: {extra[:8]}.")
        extra_review = sorted(set(review) - {"verdict", "reviewer", "reviewed_at", "content_digest"})
        if extra_review:
            add("P1", "MODEL_APPLICABILITY_SCHEMA", "MODEL/APPLICABILITY.json",
                f"Unexpected review keys: {extra_review[:8]}.")
        review_ok = (str(review.get("verdict") or "").upper() in {"PASS", "PASS_WITH_LIMITATIONS"}
                     and bool(str(review.get("reviewer") or "").strip()))
        if not review_ok:
            add("P1", "MODEL_APPLICABILITY_UNAPPROVED", "MODEL/APPLICABILITY.json",
                "APPLICABILITY.json needs an independent review PASS/PASS_WITH_LIMITATIONS and reviewer.")
        if model_decision == "REQUIRED":
            expected_review = model_index.review_digest(root)
            declared_review = str(review.get("content_digest") or "")
            if not declared_review:
                add("P2" if legacy else "P1",
                    "MODEL_REVIEW_UNBOUND_LEGACY" if legacy else "MODEL_REVIEW_UNBOUND",
                    "MODEL/APPLICABILITY.json",
                    "The applicability review is not bound to the reviewed MODEL content."
                    + (" Legacy plans keep the pre-v5.18 review as a warning." if legacy else ""))
            elif declared_review != expected_review:
                add("P2" if legacy else "P1",
                    "MODEL_REVIEW_STALE_LEGACY" if legacy else "MODEL_REVIEW_STALE",
                    "MODEL/APPLICABILITY.json",
                    "MODEL content changed after the applicability review."
                    + (" Legacy plans keep the pre-v5.18 digest as a warning." if legacy else ""))
        for name in GATED_SECTIONS:
            row = rows.get(name) if isinstance(rows.get(name), dict) else {}
            decision = str(row.get("decision") or "").upper()
            reason = str(row.get("reason") or "").strip()
            refs = row.get("source_refs")
            if decision not in {"REQUIRED", "N/A"}:
                add("P1", "MODEL_APPLICABILITY_INVALID", f"MODEL/APPLICABILITY.json#{name}",
                    f"{name} needs decision REQUIRED or N/A.")
                continue
            decisions[name] = decision
            if not reason:
                add("P1", "MODEL_APPLICABILITY_NO_REASON", f"MODEL/APPLICABILITY.json#{name}",
                    f"{name}={decision} needs a factual reason.")
            if decision == "N/A":
                if not isinstance(refs, list) or not [str(x) for x in refs if str(x).strip()]:
                    add("P1", "MODEL_APPLICABILITY_NO_SOURCE", f"MODEL/APPLICABILITY.json#{name}",
                        f"{name}=N/A needs source_refs back to the PRD.")
                if not review_ok:
                    add("P1", "MODEL_APPLICABILITY_UNAPPROVED", f"MODEL/APPLICABILITY.json#{name}",
                        f"{name}=N/A needs an independent review PASS/PASS_WITH_LIMITATIONS.")
        if model_decision == "REQUIRED" and (
                decisions["objects"] != "REQUIRED" or decisions["transactions"] != "REQUIRED"):
            add("P1", "MODEL_APPLICABILITY_INVALID", "MODEL/APPLICABILITY.json",
                "objects and transactions are always REQUIRED when a MODEL is declared.")
        if profile.lower() == "commerce" and model_decision == "REQUIRED":
            if decisions["roles"] != "REQUIRED" or decisions["ledger"] != "REQUIRED":
                add("P1", "MODEL_APPLICABILITY_COMMERCE", "MODEL/APPLICABILITY.json",
                    "A commerce model requires roles and ledger; a flag or N/A cannot exempt them.")
        if profile.lower() == "commerce" and model_decision == "NOT_APPLICABLE":
            add("P1", "MODEL_APPLICABILITY_COMMERCE", "MODEL/APPLICABILITY.json",
                "A commerce package cannot declare the MODEL not applicable.")
    docs = {}
    for key, name in MODEL_FILES.items():
        path = model / name
        if not path.is_file():
            if decisions[key] == "REQUIRED":
                add("P1", "MODEL_FILE_MISSING", f"MODEL/{name}", f"Required model file {name} is missing.")
            docs[key] = {}
            continue
        doc = load(path)
        if not isinstance(doc, dict):
            add("P1", "MODEL_JSON_INVALID", f"MODEL/{name}", "Model file is not a JSON object.")
            docs[key] = {}
        else:
            docs[key] = doc

    objects = [x for x in as_list(docs["objects"].get("objects")) if isinstance(x, dict)]
    transactions = [x for x in as_list(docs["transactions"].get("transactions")) if isinstance(x, dict)]
    roles = [x for x in as_list(docs["roles"].get("roles")) if isinstance(x, dict)]
    journeys = [x for x in as_list(docs["journeys"].get("journeys")) if isinstance(x, dict)]
    pages = [x for x in as_list(docs["pages"].get("pages")) if isinstance(x, dict)]
    providers = [x for x in as_list(docs["providers"].get("providers")) if isinstance(x, dict)]
    ledger = docs["ledger"] if isinstance(docs["ledger"], dict) else {}

    list_fields = {
        "objects": ("relations", "fields", "states", "commands", "events", "read_models", "consumers", "invariants"),
        "transactions": ("objects", "states_before", "states_after", "events", "permissions", "failure_cases"),
        "roles": ("can", "cannot"),
        "journeys": ("steps", "objects", "pages", "acceptance"),
        "pages": ("actors", "objects", "information_priority", "visible_states", "acceptance"),
        "providers": ("consumers", "operations"),
    }
    for kind, rows in (("objects", objects), ("transactions", transactions), ("roles", roles),
                       ("journeys", journeys), ("pages", pages), ("providers", providers)):
        for row in rows:
            rid = row.get("object_id") or row.get("transaction_id") or row.get("role_id") \
                or row.get("journey_id") or row.get("page_id") or row.get("provider_id") or "?"
            for field in list_fields[kind]:
                if field in row and row.get(field) is not None and not isinstance(row.get(field), list):
                    add("P1", "MODEL_FIELD_TYPE", f"MODEL/{kind}.json#{rid}",
                        f"{field} must be a list, got {type(row.get(field)).__name__}.")
    for field in ("accounts", "entry_types", "reversal", "reconciliation", "invariants"):
        if field in ledger and ledger.get(field) is not None and not isinstance(ledger.get(field), list):
            add("P1", "MODEL_FIELD_TYPE", f"MODEL/ledger.json#{field}",
                f"{field} must be a list, got {type(ledger.get(field)).__name__}.")

    object_ids = set()
    for obj in objects:
        oid = str(obj.get("object_id") or "")
        if not oid:
            add("P1", "MODEL_OBJECT_ID_MISSING", "MODEL/objects.json", "Object has no object_id.")
            continue
        if oid in object_ids:
            add("P1", "MODEL_OBJECT_DUPLICATE", f"MODEL/objects.json#{oid}", "Duplicate object_id.")
        object_ids.add(oid)
        for key in ("title", "authority", "responsibility", "relations", "fields", "states", "commands", "events", "read_models", "consumers", "invariants"):
            value = obj.get(key)
            if not value:
                add("P1", "MODEL_OBJECT_FIELD_MISSING", f"MODEL/objects.json#{oid}", f"Missing {key}.")
        fields = [f for f in as_list(obj.get("fields")) if isinstance(f, dict)]
        if fields and any(not f.get("name") or not f.get("type") for f in fields):
            add("P1", "MODEL_OBJECT_FIELD_INVALID", f"MODEL/objects.json#{oid}", "Every field needs name and type.")
        if obj.get("authority") and not str(obj.get("authority")).strip():
            add("P1", "MODEL_OBJECT_AUTHORITY_EMPTY", f"MODEL/objects.json#{oid}", "authority is empty.")

    # Template detection: more than half of the objects sharing one field set.
    if len(objects) > 4:
        sigs = {}
        for obj in objects:
            sig = tuple(str(f.get("name")) for f in as_list(obj.get("fields")) if isinstance(f, dict))
            sigs[sig] = sigs.get(sig, 0) + 1
        if sigs:
            sig, count = max(sigs.items(), key=lambda kv: kv[1])
            if count / len(objects) > 0.5:
                add("P1", "MODEL_OBJECT_TEMPLATE", "MODEL/objects.json",
                    f"{count}/{len(objects)} objects share the same field set {sig}.",
                    "Model each business object from its own fields, constraints and lifecycle.")

    transaction_ids = set()
    for tx in transactions:
        tid = str(tx.get("transaction_id") or "")
        if not tid:
            add("P1", "MODEL_TRANSACTION_ID_MISSING", "MODEL/transactions.json", "Transaction has no transaction_id.")
            continue
        if tid in transaction_ids:
            add("P1", "MODEL_TRANSACTION_DUPLICATE", f"MODEL/transactions.json#{tid}", "Duplicate transaction_id.")
        transaction_ids.add(tid)
        for key in ("title", "responsibility", "owner_domain", "objects", "command", "readback", "idempotency",
                    "states_before", "states_after", "events", "permissions", "failure_cases"):
            if not tx.get(key):
                add("P1", "MODEL_TRANSACTION_FIELD_MISSING", f"MODEL/transactions.json#{tid}", f"Missing {key}.")
        for oid in as_list(tx.get("objects")):
            if str(oid) not in object_ids:
                add("P1", "MODEL_TRANSACTION_UNKNOWN_OBJECT", f"MODEL/transactions.json#{tid}",
                    f"Unknown object {oid}.")

    findings.extend(validate_write_classes(objects, transactions))

    role_ids = set()
    for role in roles:
        rid = str(role.get("role_id") or "")
        if not rid:
            add("P1", "MODEL_ROLE_ID_MISSING", "MODEL/roles.json", "Role has no role_id.")
            continue
        if rid in role_ids:
            add("P1", "MODEL_ROLE_DUPLICATE", f"MODEL/roles.json#{rid}", "Duplicate role_id.")
        role_ids.add(rid)
        for key in ("title", "scope", "can", "cannot"):
            if not role.get(key):
                add("P1", "MODEL_ROLE_FIELD_MISSING", f"MODEL/roles.json#{rid}", f"Missing {key}.")

    journey_ids = set()
    page_ids = {str(p.get("page_id") or "") for p in pages if p.get("page_id")}
    for journey in journeys:
        jid = str(journey.get("journey_id") or "")
        if not jid:
            add("P1", "MODEL_JOURNEY_ID_MISSING", "MODEL/journeys.json", "Journey has no journey_id.")
            continue
        if jid in journey_ids:
            add("P1", "MODEL_JOURNEY_DUPLICATE", f"MODEL/journeys.json#{jid}", "Duplicate journey_id.")
        journey_ids.add(jid)
        for key in ("title", "actor", "goal", "steps", "objects", "pages", "acceptance"):
            if not journey.get(key):
                add("P1", "MODEL_JOURNEY_FIELD_MISSING", f"MODEL/journeys.json#{jid}", f"Missing {key}.")
        if str(journey.get("actor") or "") not in role_ids:
            add("P1", "MODEL_JOURNEY_UNKNOWN_ACTOR", f"MODEL/journeys.json#{jid}",
                f"Unknown actor {journey.get('actor')!r}.")
        for oid in as_list(journey.get("objects")):
            if str(oid) not in object_ids:
                add("P1", "MODEL_JOURNEY_UNKNOWN_OBJECT", f"MODEL/journeys.json#{jid}", f"Unknown object {oid}.")
        for pid in as_list(journey.get("pages")):
            if str(pid) not in page_ids:
                add("P1", "MODEL_JOURNEY_UNKNOWN_PAGE", f"MODEL/journeys.json#{jid}", f"Unknown page {pid}.")

    page_ids_seen = set()
    for page in pages:
        pid = str(page.get("page_id") or "")
        if not pid:
            add("P1", "MODEL_PAGE_ID_MISSING", "MODEL/pages.json", "Page has no page_id.")
            continue
        if pid in page_ids_seen:
            add("P1", "MODEL_PAGE_DUPLICATE", f"MODEL/pages.json#{pid}", "Duplicate page_id.")
        page_ids_seen.add(pid)
        for key in ("route", "actors", "objects", "task_goal", "entry", "information_priority", "primary_action",
                    "secondary_action", "readback", "source_of_truth", "visible_states", "empty_error", "resume",
                    "responsive", "design_release", "accessibility", "acceptance"):
            if not page.get(key):
                add("P1", "MODEL_PAGE_FIELD_MISSING", f"MODEL/pages.json#{pid}", f"Missing {key}.")
        route = str(page.get("route") or "")
        if route and not route.startswith("/"):
            add("P1", "MODEL_PAGE_ROUTE", f"MODEL/pages.json#{pid}", f"route={route!r} is not a real absolute route.")
        for role in as_list(page.get("actors")):
            if str(role) not in role_ids:
                add("P1", "MODEL_PAGE_UNKNOWN_ACTOR", f"MODEL/pages.json#{pid}", f"Unknown actor {role}.")
        ux_strict = hardening
        if ux_strict:
            for key in UX_PAGE_FIELDS:
                if key not in page or page.get(key) in (None, "", []):
                    add("P1", "UX_PAGE_FIELD_MISSING", f"MODEL/pages.json#{pid}", f"Missing {key}.")
        contract = page.get("state_contract")
        if contract is None:
            if ux_strict:
                add("P1", "UX_STATE_CONTRACT_MISSING", f"MODEL/pages.json#{pid}",
                    "Hardened page has no state_contract for the eight observable states.")
        elif not isinstance(contract, dict):
            add("P1", "UX_STATE_CONTRACT_INVALID", f"MODEL/pages.json#{pid}",
                "state_contract must be an object.")
        else:
            applicability = str(contract.get("applicability") or "").upper()
            if applicability not in {"REQUIRED", "CONDITIONAL", "NOT_APPLICABLE"}:
                add("P1", "UX_STATE_CONTRACT_APPLICABILITY", f"MODEL/pages.json#{pid}",
                    f"applicability={applicability or 'MISSING'!r}.")
            if applicability == "NOT_APPLICABLE" and not _text(contract.get("na_reason")):
                add("P1", "UX_STATE_CONTRACT_NA_REASON", f"MODEL/pages.json#{pid}",
                    "NOT_APPLICABLE needs a factual na_reason.")
            states = contract.get("states") if isinstance(contract.get("states"), dict) else {}
            missing_states = [s for s in UX_STATES if s not in states]
            unknown_states = sorted(set(states) - set(UX_STATES))
            if missing_states:
                add("P1", "UX_STATE_GAP", f"MODEL/pages.json#{pid}",
                    f"missing states {missing_states}.")
            if unknown_states:
                add("P1", "UX_STATE_UNKNOWN", f"MODEL/pages.json#{pid}",
                    f"unknown states {unknown_states}.")
            for name in UX_STATES:
                row = states.get(name)
                if not isinstance(row, dict):
                    add("P1", "UX_STATE_ROW_INVALID", f"MODEL/pages.json#{pid}#{name}",
                        "State row must be an object.")
                    continue
                state = str(row.get("applicability") or "").upper()
                if state in {"N/A", "NA", "NOT_APPLICABLE"}:
                    if not _text(row.get("na_reason")):
                        add("P1", "UX_STATE_NA_REASON", f"MODEL/pages.json#{pid}#{name}",
                            "N/A state needs a reason.")
                    continue
                for key in ("trigger", "guard", "visible_affordance", "recovery", "case_id"):
                    if not _text(row.get(key)):
                        add("P1", "UX_STATE_FIELD_MISSING", f"MODEL/pages.json#{pid}#{name}",
                            f"{key} is missing.")
        gate = page.get("gate")
        if gate is None:
            if ux_strict and not page_gates_disabled:
                add("P1", "UX_PAGE_GATE_MISSING", f"MODEL/pages.json#{pid}",
                    "Hardened page has no executable PAGE gate.")
        elif not isinstance(gate, dict):
            add("P1", "UX_PAGE_GATE_INVALID", f"MODEL/pages.json#{pid}",
                "page.gate must be an object.")
        else:
            for key in PAGE_GATE_FIELDS:
                if key not in gate or gate.get(key) in (None, "", []):
                    add("P1", "UX_PAGE_GATE_FIELD", f"MODEL/pages.json#{pid}", f"gate.{key} is missing.")
            if str(gate.get("actor") or "") not in {str(x) for x in as_list(page.get("actors"))}:
                add("P1", "UX_PAGE_GATE_ACTOR", f"MODEL/pages.json#{pid}",
                    f"gate actor {gate.get('actor')!r} is not a page actor.")
            viewports = {str(x) for x in as_list(page.get("viewports"))}
            mapping = page.get("viewport_px") if isinstance(page.get("viewport_px"), dict) else {}
            for label, value in mapping.items():
                if str(label) not in viewports:
                    add("P1", "UX_PAGE_VIEWPORT_PX", f"MODEL/pages.json#{pid}",
                        f"viewport_px label {label!r} is not in viewports.")
                if not _viewport_px(value):
                    add("P1", "UX_PAGE_VIEWPORT_PX", f"MODEL/pages.json#{pid}",
                        f"viewport_px[{label!r}] must be WIDTHxHEIGHT.")
            gate_mapping = (gate.get("viewport_px")
                            if isinstance(gate.get("viewport_px"), dict) else {})
            for label, value in gate_mapping.items():
                if label in mapping and str(value) != str(mapping[label]):
                    add("P1", "UX_PAGE_GATE_VIEWPORT_OVERRIDE", f"MODEL/pages.json#{pid}",
                        f"gate viewport_px[{label!r}]={value!r} overrides the page "
                        f"contract {mapping[label]!r}.")
            planned = str(gate.get("viewport") or "")
            planned_px = _viewport_px(planned) or _viewport_px(mapping.get(planned))
            declared_px = {_viewport_px(value) or _viewport_px(mapping.get(value))
                           for value in viewports}
            if planned not in viewports and planned_px not in declared_px:
                add("P1", "UX_PAGE_GATE_VIEWPORT", f"MODEL/pages.json#{pid}",
                    f"gate viewport {gate.get('viewport')!r} is not declared.")
            elif gate.get("axe") is True and planned and not planned_px:
                add("P1", "UX_PAGE_GATE_VIEWPORT", f"MODEL/pages.json#{pid}",
                    f"gate viewport {planned!r} has no viewport_px mapping; a labeled "
                    "viewport cannot be bound to a real browser size.")
            for key in ("axe", "keyboard", "touch"):
                if gate.get(key) is not True:
                    add("P1", "UX_PAGE_GATE_TECHNIQUE", f"MODEL/pages.json#{pid}",
                        f"gate.{key} must be true.")
            artifacts = {str(x) for x in as_list(gate.get("required_artifacts"))}
            if not PAGE_GATE_ARTIFACTS <= artifacts:
                add("P1", "UX_PAGE_GATE_ARTIFACTS", f"MODEL/pages.json#{pid}",
                    f"gate artifacts missing {sorted(PAGE_GATE_ARTIFACTS - artifacts)}.")

    provider_ids = set()
    for provider in providers:
        pid = str(provider.get("provider_id") or "")
        if not pid:
            add("P1", "MODEL_PROVIDER_ID_MISSING", "MODEL/providers.json", "Provider has no provider_id.")
            continue
        if pid in provider_ids:
            add("P1", "MODEL_PROVIDER_DUPLICATE", f"MODEL/providers.json#{pid}", "Duplicate provider_id.")
        provider_ids.add(pid)
        for key in ("capability", "responsibility", "consumers", "operations", "real_client",
                    "credential_source", "fail_closed", "implementation_task_id", "contract_test", "fallback"):
            if key not in provider:
                add("P1", "MODEL_PROVIDER_FIELD_MISSING", f"MODEL/providers.json#{pid}", f"Missing {key}.")
        if provider.get("fail_closed") is not True:
            add("P1", "MODEL_PROVIDER_NOT_FAIL_CLOSED", f"MODEL/providers.json#{pid}", "fail_closed must be true.")

    components_doc = load(model / "components.json")
    components = [c for c in (components_doc.get("components") or [])
                  if isinstance(c, dict)] if isinstance(components_doc, dict) else []
    tokens_doc = load(model / "tokens.json")
    tokens = tokens_doc.get("tokens") if isinstance(tokens_doc, dict) and isinstance(
        tokens_doc.get("tokens"), dict) else {}
    notifications_doc = load(model / "notifications.json")
    notifications = [n for n in (notifications_doc.get("notifications") or [])
                     if isinstance(n, dict)] if isinstance(notifications_doc, dict) else []
    ux_strict = hardening
    if ux_strict and pages:
        if not isinstance(components_doc, dict):
            add("P1", "UX_COMPONENTS_MISSING", "MODEL/components.json",
                "Hardened UI pages need a reviewed component catalog.")
        if not tokens:
            add("P1", "UX_TOKENS_MISSING", "MODEL/tokens.json",
                "Hardened UI pages need reviewed design tokens and contrast pairs.")
    component_ids = set()
    for comp in components:
        cid = _text(comp.get("component_id"))
        if not cid:
            add("P1", "UX_COMPONENT_ID_MISSING", "MODEL/components.json", "Component has no component_id.")
            continue
        if cid in component_ids:
            add("P1", "UX_COMPONENT_DUPLICATE", f"MODEL/components.json#{cid}", "Duplicate component_id.")
        component_ids.add(cid)
        for key in ("kind", "states", "props", "source_ref"):
            if not comp.get(key):
                add("P1", "UX_COMPONENT_FIELD", f"MODEL/components.json#{cid}", f"Missing {key}.")
    for page in pages:
        pid = _text(page.get("page_id"))
        refs = [_text(x) for x in as_list(page.get("component_refs")) if _text(x)]
        if len(refs) != len(set(refs)):
            add("P1", "UX_COMPONENT_REF_DUPLICATE", f"MODEL/pages.json#{pid}",
                "component_refs contains duplicates.")
        if components_doc is not None:
            for ref in refs:
                if ref not in component_ids:
                    add("P1", "UX_COMPONENT_UNKNOWN", f"MODEL/pages.json#{pid}",
                        f"component_ref {ref!r} is not in components.json.")
    pairs = tokens_doc.get("contrast_pairs") if isinstance(tokens_doc, dict) and isinstance(
        tokens_doc.get("contrast_pairs"), list) else []
    for index, pair in enumerate(pairs):
        if not isinstance(pair, dict):
            add("P1", "UX_CONTRAST_INVALID", "MODEL/tokens.json", f"pair {index} is not an object.")
            continue
        fg = tokens.get(str(pair.get("foreground") or ""))
        bg = tokens.get(str(pair.get("background") or ""))
        usage = str(pair.get("usage") or "text").lower()
        threshold = 3.0 if usage in {"control", "ui", "graphic"} else 4.5
        actual = contrast_ratio(str(fg or ""), str(bg or ""))
        if actual is None:
            add("P1", "UX_CONTRAST_INVALID", "MODEL/tokens.json",
                f"pair {index}: colours are not resolvable hex tokens.")
            continue
        if actual < threshold - 0.01:
            add("P1", "UX_CONTRAST_LOW", "MODEL/tokens.json",
                f"pair {index}: ratio={actual:.2f} < {threshold} for {usage}.")
        declared = pair.get("ratio")
        if isinstance(declared, (int, float)) and abs(float(declared) - actual) > 0.1:
            add("P1", "UX_CONTRAST_MISMATCH", "MODEL/tokens.json",
                f"pair {index}: declared {declared} but computed {actual:.2f}.")
    notification_ids = set()
    for note in notifications:
        nid = _text(note.get("notification_id"))
        if not nid:
            add("P1", "UX_NOTIFICATION_ID_MISSING", "MODEL/notifications.json",
                "Notification has no notification_id.")
            continue
        if nid in notification_ids:
            add("P1", "UX_NOTIFICATION_DUPLICATE", f"MODEL/notifications.json#{nid}",
                "Duplicate notification_id.")
        notification_ids.add(nid)
        for key in ("channel", "trigger", "template", "consent", "opt_out", "dedupe"):
            if not note.get(key):
                add("P1", "UX_NOTIFICATION_FIELD", f"MODEL/notifications.json#{nid}", f"Missing {key}.")

    if decisions["ledger"] == "REQUIRED":
        for key in ("accounts", "entry_types", "reversal", "reconciliation", "invariants"):
            if not ledger.get(key):
                add("P1", "MODEL_LEDGER_FIELD_MISSING", "MODEL/ledger.json", f"Missing {key}.")

    all_ids = list(object_ids) + list(transaction_ids) + list(role_ids) + list(journey_ids) \
        + list(page_ids_seen) + list(provider_ids) + (["ledger"] if ledger.get("accounts") else [])
    dupes = sorted({x for x in all_ids if all_ids.count(x) > 1})
    if dupes:
        add("P1", "MODEL_ID_DUPLICATE", "MODEL/",
            f"IDs are reused across model kinds: {dupes[:12]}.")

    empty_required = [name for name in ("objects", "transactions", "roles", "journeys", "pages", "providers")
                      if decisions[name] == "REQUIRED" and not docs[name].get(name)]
    if decisions["ledger"] == "REQUIRED" and not ledger.get("accounts"):
        empty_required.append("ledger")
    if empty_required:
        add("P1", "MODEL_EMPTY", "MODEL/",
            f"Required model sections are empty: {empty_required}; zero-content arrays are not a model.")
    for name in GATED_SECTIONS:
        if decisions[name] != "N/A":
            continue
        content = (ledger.get("accounts") or ledger.get("entry_types")) if name == "ledger" else docs[name].get(name)
        if content:
            add("P2", "MODEL_SECTION_UNEXPECTED", f"MODEL/{MODEL_FILES[name]}",
                f"{name} is declared N/A but contains data.")
    if model_decision == "NOT_APPLICABLE" and (objects or transactions):
        add("P1", "MODEL_APPLICABILITY_CONFLICT", "MODEL/APPLICABILITY.json",
            "model_decision=NOT_APPLICABLE but objects/transactions contain data.")

    # FRAS referential closure: model-authored relations/pages point at model
    # objects; consumers may be external domain names and are advisory.
    model_ids = object_ids | transaction_ids | page_ids_seen | provider_ids | role_ids | journey_ids | {"ledger"}
    for obj in objects:
        oid = str(obj.get("object_id"))
        for rel in as_list(obj.get("relations")):
            if str(rel) not in model_ids:
                add("P1", "MODEL_OBJECT_RELATION_UNKNOWN", f"MODEL/objects.json#{oid}",
                    f"relations references unknown model id {rel!r}.")
        for consumer in as_list(obj.get("consumers")):
            if str(consumer) not in model_ids:
                add("P2", "MODEL_OBJECT_CONSUMER_EXTERNAL", f"MODEL/objects.json#{oid}",
                    f"consumer {consumer!r} is not a model id; record it as an external domain if intended.")
    for page in pages:
        pid = str(page.get("page_id"))
        for oid in as_list(page.get("objects")):
            if str(oid) not in object_ids:
                add("P1", "MODEL_PAGE_UNKNOWN_OBJECT", f"MODEL/pages.json#{pid}",
                    f"unknown object {oid!r}.")
    for provider in providers:
        pid = str(provider.get("provider_id"))
        for consumer in as_list(provider.get("consumers")):
            if str(consumer) not in model_ids:
                add("P1", "MODEL_PROVIDER_CONSUMER_UNKNOWN", f"MODEL/providers.json#{pid}",
                    f"consumer {consumer!r} is not a model id.")
        for key in ("capability", "responsibility", "consumers", "operations",
                    "credential_source", "implementation_task_id", "contract_test", "fallback"):
            if not provider.get(key):
                add("P1", "MODEL_PROVIDER_FIELD_EMPTY", f"MODEL/providers.json#{pid}", f"{key} is empty.")
        if not isinstance(provider.get("real_client"), bool):
            add("P1", "MODEL_PROVIDER_REAL_CLIENT", f"MODEL/providers.json#{pid}", "real_client must be boolean.")

    # Cross-file coverage: every object is touched by at least one transaction,
    # every transaction command is declared by an object, every page has an actor.
    touched = {str(oid) for tx in transactions for oid in (as_list(tx.get("objects")))}
    for oid in sorted(object_ids - touched):
        add("P2", "MODEL_OBJECT_NO_TRANSACTION", f"MODEL/objects.json#{oid}",
            "Object is not referenced by any transaction.")
    declared_commands = {str(c) for obj in objects for c in as_list(obj.get("commands"))}
    for tx in transactions:
        cmd = str(tx.get("command") or "")
        if cmd and cmd not in declared_commands:
            add("P2", "MODEL_COMMAND_NOT_DECLARED", f"MODEL/transactions.json#{tx.get('transaction_id')}",
                f"command {cmd!r} is not declared by any object.")

    # Derived cognition index: MODEL is truth; COGNITION must cover every
    # object/transaction/page/provider and be current.
    if model_decision == "REQUIRED":
        idx_path = root / "MODEL/COGNITION.json"
        if not idx_path.is_file():
            add("P1", "MODEL_COGNITION_MISSING", "MODEL/COGNITION.json",
                "No derived FRAS index; run model_index.py --write after authoring MODEL.")
        else:
            state = model_index.check(root)
            if state.get("status") != "ALIGNED":
                add("P1", "MODEL_COGNITION_STALE", "MODEL/COGNITION.json",
                    f"Index status={state.get('status')}; regenerate it from the current MODEL.")
            doc = state.get("doc") or {}
            by_id = {str(e.get("entry_id")): e for e in as_list(doc.get("entries")) if isinstance(e, dict)}
            required = object_ids | transaction_ids | role_ids | journey_ids | page_ids_seen | provider_ids
            if ledger.get("accounts"):
                required.add("ledger")
            missing = sorted(required - set(by_id))
            if missing:
                add("P1", "MODEL_COGNITION_COVERAGE", "MODEL/COGNITION.json",
                    f"Missing entries: {missing[:12]}.")
            for eid, row in by_id.items():
                if not all(row.get(k) for k in ("F", "R", "A", "S")):
                    add("P1", "MODEL_COGNITION_FRAS", f"MODEL/COGNITION.json#{eid}",
                        "Entry lacks one of F/R/A/S.")

    counts = {"P0": 0, "P1": 0, "P2": 0, "P3": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    result = "FAIL" if counts["P0"] or counts["P1"] else ("WARN" if counts["P2"] else "PASS")
    return {
        "schema_version": "1.0", "kind": "MODEL_GATE", "evidence_level": "STATIC",
        "audit_class": "LINT_ONLY", "gate_eligible": False,
        "can_close_task": False, "can_close_start": False, "can_close_release": False,
        "result": result, "finding_counts": counts, "findings": findings,
        "counts": {"objects": len(objects), "transactions": len(transactions), "roles": len(roles),
                   "journeys": len(journeys), "pages": len(pages), "providers": len(providers)},
        "limitations": ["Checks structure/references only; it does not prove business semantics or runtime behavior."],
    }


def self_test() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        model = root / "MODEL"
        model.mkdir()
        objects = {"schema_version": "1.0", "objects": [
            {"object_id": "order", "title": "Order", "authority": "orders", "owner_task": "T00",
             "responsibility": "Own the order lifecycle", "relations": ["payment"], "fields": [{"name": "order_id", "type": "string"}, {"name": "amount_minor", "type": "integer"}],
             "states": ["DRAFT", "PAID"], "commands": ["order.confirm"], "events": ["order.confirmed"],
             "read_models": ["OrderSummary"], "consumers": ["consumer"], "invariants": ["one seller per line"]},
            {"object_id": "payment", "title": "Payment", "authority": "orders", "owner_task": "T00",
             "responsibility": "Own payment capture", "relations": ["order"], "fields": [{"name": "payment_id", "type": "string"}, {"name": "status", "type": "string"}],
             "states": ["PENDING", "CAPTURED"], "commands": ["payment.capture"], "events": ["payment.captured"],
             "read_models": ["PaymentView"], "consumers": ["ledger"], "invariants": ["one receipt per capture"]},
        ]}
        (model / "objects.json").write_text(json.dumps(objects), encoding="utf-8")
        (model / "transactions.json").write_text(json.dumps({"schema_version": "1.0", "transactions": [
            {"transaction_id": "capture", "title": "Capture", "responsibility": "Capture payment", "owner_domain": "orders",
             "owner_task": "T00", "write_objects": ["order", "payment"],
             "write_classes": {"order": "DIRECT_OWNER", "payment": "DIRECT_OWNER"},
             "objects": ["order", "payment"], "command": "payment.capture", "readback": "payment.get",
             "idempotency": "required", "states_before": ["PENDING"], "states_after": ["CAPTURED"],
             "events": ["payment.captured"], "permissions": ["consumer"],
             "failure_cases": ["provider timeout", "duplicate callback"]}]}), encoding="utf-8")
        (model / "roles.json").write_text(json.dumps({"schema_version": "1.0", "roles": [
            {"role_id": "consumer", "title": "Consumer", "scope": "own order", "can": ["pay"], "cannot": ["refund"]}]}), encoding="utf-8")
        (model / "journeys.json").write_text(json.dumps({"schema_version": "1.0", "journeys": [
            {"journey_id": "J1", "title": "Buy", "actor": "consumer", "goal": "pay",
             "steps": ["open", "pay"], "objects": ["order", "payment"], "pages": ["checkout"], "acceptance": ["A1"]}]}), encoding="utf-8")
        (model / "pages.json").write_text(json.dumps({"schema_version": "1.0", "pages": [
            {"page_id": "checkout", "route": "/checkout", "actors": ["consumer"], "objects": ["order", "payment"], "task_goal": "pay",
             "entry": "cart", "information_priority": ["total"], "primary_action": "pay",
             "secondary_action": "cancel", "readback": "order.get", "source_of_truth": "order", "visible_states": ["ready", "error"],
             "empty_error": "empty/error", "resume": "draft", "responsive": ["mobile", "pc"],
             "design_release": "DS-1", "accessibility": "AA", "acceptance": ["A1"]}]}), encoding="utf-8")
        (model / "providers.json").write_text(json.dumps({"schema_version": "1.0", "providers": [
            {"provider_id": "pay", "capability": "payment", "responsibility": "Capture payment", "consumers": ["order"],
             "operations": ["capture", "query"], "real_client": True, "credential_source": "HOST_ENV",
             "fail_closed": True, "implementation_task_id": "T1", "contract_test": "tests/pay.test.ts",
             "fallback": "FAIL_CLOSED"}]}), encoding="utf-8")
        (model / "ledger.json").write_text(json.dumps({"schema_version": "1.0", "accounts": ["cash"],
            "entry_types": ["payment"], "reversal": ["refund"], "reconciliation": ["daily"],
            "invariants": ["debits equal credits"]}), encoding="utf-8")
        applicability = {
            "schema_version": "1.0", "profile": "commerce", "model_decision": "REQUIRED",
            "sections": {name: {"decision": "REQUIRED", "reason": f"{name} is modeled",
                                "source_refs": ["PRD#1"]} for name in GATED_SECTIONS},
            "review": {"verdict": "PASS", "reviewer": "fixture-reviewer"}}
        (model / "APPLICABILITY.json").write_text(
            json.dumps(applicability, ensure_ascii=False), encoding="utf-8")
        applicability["review"]["content_digest"] = model_index.review_digest(root)
        (model / "APPLICABILITY.json").write_text(
            json.dumps(applicability, ensure_ascii=False), encoding="utf-8")
        cog = model_index.build(root)
        (model / "COGNITION.json").write_text(json.dumps(cog, ensure_ascii=False, indent=2), encoding="utf-8")
        out = run(root)
        assert out["result"] == "PASS", out
        # template mutation
        for n in range(3, 6):
            objects["objects"].append({
                "object_id": f"object_{n}", "title": f"Object {n}", "authority": "orders",
                "fields": [{"name": "id", "type": "string"}, {"name": "status", "type": "string"}],
                "states": ["ACTIVE"], "commands": [f"object{n}.update"], "events": [f"object{n}.updated"],
                "read_models": [f"Object{n}View"], "consumers": ["consumer"],
                "invariants": ["one writer"],
            })
        for obj in objects["objects"][:2]:
            obj["fields"] = [{"name": "id", "type": "string"}, {"name": "status", "type": "string"}]
        (model / "objects.json").write_text(json.dumps(objects), encoding="utf-8")
        out = run(root)
        assert out["result"] == "FAIL", out
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        model = root / "MODEL"
        model.mkdir()
        sections = {name: {"decision": "N/A", "reason": f"no {name} surface",
                           "source_refs": ["PRD#1"]} for name in GATED_SECTIONS}
        (model / "APPLICABILITY.json").write_text(json.dumps({
            "schema_version": "1.0", "profile": "generic", "model_decision": "NOT_APPLICABLE",
            "sections": sections,
            "review": {"verdict": "PASS", "reviewer": "fixture-reviewer"}}), encoding="utf-8")
        out = run(root)
        assert out["result"] == "PASS", out
        bad = json.loads((model / "APPLICABILITY.json").read_text(encoding="utf-8"))
        bad["review"] = {}
        (model / "APPLICABILITY.json").write_text(json.dumps(bad), encoding="utf-8")
        out = run(root)
        assert out["result"] == "FAIL" and any(
            f["code"] == "MODEL_APPLICABILITY_UNAPPROVED" for f in out["findings"]), out
        bad = json.loads((model / "APPLICABILITY.json").read_text(encoding="utf-8"))
        bad["profile"] = "commerce"
        bad["review"] = {"verdict": "PASS", "reviewer": "fixture-reviewer"}
        (model / "APPLICABILITY.json").write_text(json.dumps(bad), encoding="utf-8")
        out = run(root)
        assert out["result"] == "FAIL" and any(
            f["code"] == "MODEL_APPLICABILITY_COMMERCE" for f in out["findings"]), out
    print("MODEL_CHECK SELF-TEST PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    out = run(root)
    if args.write:
        target = root / "EXECUTION/MODEL_GATE.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["result"] in {"PASS", "WARN"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
