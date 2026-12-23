#!/usr/bin/env python3
"""Deep domain lints (G2A): ownership, permissions, state/events.

This is deliberately separate from audit_domains.py: it reports semantic-class
findings but does not replace REVIEW_A/B and does not yet block L3.6. G4 decides
which findings become gate-blocking after triage.

Usage:
  python3 -I checks/lint_domains.py --root . --check all
  python3 -I checks/lint_domains.py --root . --check permissions --write
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
from pathlib import Path

try:
    import yaml
except Exception:  # pragma: no cover
    yaml = None

try:
    from jsonschema import Draft202012Validator
except Exception:  # pragma: no cover
    Draft202012Validator = None

REQUIRED_FACTS = {"fact_id", "description", "authority_domain", "write_authority",
                  "projections", "consumers", "conformance_cases", "invariants", "status"}
SENSITIVE_FIELDS = {"accountId", "activeRole", "organizationId", "membershipGrantIds",
                    "operatorGradeAssignmentRevision", "orgAssignmentRevision",
                    "sellerOfRecordId", "productKind"}
SENSITIVE_ACTIONS = ("permission.evaluate", "decision.resolve", "decision.assertZeroCommission",
                     "security.")
SUCCESS_TARGETS = {"PAID", "SUCCEEDED", "COMPLETED", "APPROVED", "FULFILLED", "ACTIVE"}


def as_set(value):
    if isinstance(value, (list, tuple, set)):
        return set(value)
    if isinstance(value, str) and value:
        return {value}
    return set()


def sha(p: Path) -> str:
    return "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()


def checked_digest(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if not p.is_file() or ".git" in p.parts or "__pycache__" in p.parts:
            continue
        rel = p.relative_to(root).as_posix()
        if rel == "MANIFEST.sha256" or rel.startswith("evidence/"):
            continue
        if rel in {"PACKAGE_STATUS.json", "STARTS.md", "START_HERE.md", "HANDOFF.md",
                   "CONFLICTS.md"}:
            continue
        if rel.startswith("EXECUTION/") or rel.startswith("state/") or rel.startswith("docs/states/"):
            continue
        h.update(rel.encode())
        h.update(b"\0")
        h.update(p.read_bytes())
    return "sha256:" + h.hexdigest()


def load_json(p: Path, findings, required=True):
    if not p.is_file():
        if required:
            findings.append({"severity": "P1", "code": "LINT_FILE_MISSING", "path": str(p),
                             "issue": "Required file is missing.", "fix": ""})
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        findings.append({"severity": "P1", "code": "LINT_JSON_INVALID", "path": str(p),
                         "issue": str(exc), "fix": ""})
        return None


def load_yaml(p: Path, findings):
    if yaml is None or not p.is_file():
        return None
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        findings.append({"severity": "P1", "code": "LINT_YAML_INVALID", "path": str(p),
                         "issue": str(exc), "fix": ""})
        return None


def packs(root: Path):
    out = []
    for mp in sorted((root / "CURRENT_SPEC/domains").glob("*/manifest.json")):
        d = load_json(mp, [])
        if isinstance(d, dict):
            out.append((mp.parent, d))
    return out


def operations(pack_dir: Path, findings):
    ops = []
    p = pack_dir / "openapi.yaml"
    if not p.is_file():
        return ops
    doc = load_yaml(p, findings)
    if not isinstance(doc, dict):
        return ops
    for path, item in (doc.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        for method, op in item.items():
            if method not in {"get", "post", "put", "patch", "delete"} or not isinstance(op, dict):
                continue
            ops.append({"path": path, "method": method, "op": op,
                        "id": op.get("operationId"), "file": str(p)})
    return ops


def action_index(pack_dir: Path, findings):
    p = pack_dir / "permissions.yaml"
    if not p.is_file():
        return {}
    doc = load_yaml(p, findings)
    if not isinstance(doc, dict):
        return {}
    actions = {}
    for key in ("actions", "permissions"):
        value = doc.get(key)
        if isinstance(value, dict):
            for k, v in value.items():
                if isinstance(v, dict):
                    actions[k] = v
    return actions


def prop_names(schema, seen=None):
    if seen is None:
        seen = set()
    if id(schema) in seen or not isinstance(schema, dict):
        return set()
    seen.add(id(schema))
    out = set()
    props = schema.get("properties")
    if isinstance(props, dict):
        out |= set(props)
        for v in props.values():
            out |= prop_names(v, seen)
    for key in ("allOf", "oneOf", "anyOf"):
        for v in schema.get(key) or []:
            out |= prop_names(v, seen)
    if isinstance(schema.get("items"), dict):
        out |= prop_names(schema["items"], seen)
    return out


def lint_ownership(root: Path, findings, strict: bool = False):
    p = root / "EXECUTION/OWNERSHIP.json"
    doc = load_json(p, findings)
    if not isinstance(doc, dict):
        return
    facts = doc.get("facts") or []
    by = {}
    for f in facts:
        if not isinstance(f, dict) or not REQUIRED_FACTS <= set(f):
            findings.append({"severity": "P1", "code": "OWNERSHIP_FACT_INCOMPLETE",
                             "path": str(p), "issue": f"Incomplete fact {f!r}", "fix": ""})
            continue
        fid = f["fact_id"]
        if fid in by:
            findings.append({"severity": "P1", "code": "OWNERSHIP_DUPLICATE_FACT",
                             "path": str(p), "issue": f"Duplicate fact {fid}", "fix": ""})
        by[fid] = f
        if len(f["write_authority"]) != 1:
            findings.append({"severity": "P1", "code": "OWNERSHIP_MULTI_WRITER",
                             "path": f"{p}#{fid}",
                             "issue": f"write_authority={f['write_authority']}; exactly one writer is required.",
                             "fix": "Choose one authority; projections must not write."})
        if f["authority_domain"] not in f["write_authority"]:
            findings.append({"severity": "P1", "code": "OWNERSHIP_AUTHORITY_NOT_WRITER",
                             "path": f"{p}#{fid}",
                             "issue": "authority_domain is not in write_authority.", "fix": ""})
        if f["status"] == "ACTIVE" and not f["conformance_cases"]:
            findings.append({"severity": "P1", "code": "OWNERSHIP_NO_CONFORMANCE",
                             "path": f"{p}#{fid}",
                             "issue": "ACTIVE fact has no conformance case.", "fix": ""})
        if f["status"] == "MIGRATION_PENDING":
            findings.append({"severity": "P2", "code": "OWNERSHIP_MIGRATION_PENDING",
                             "path": f"{p}#{fid}",
                             "issue": "Ownership fact is not yet backed by x-write-authority.",
                             "fix": "Declare x-write-authority on the owning operations."})

    all_cases = set()
    for pack_dir, _ in packs(root):
        acc = pack_dir / "acceptance.md"
        if acc.is_file():
            all_cases |= set(re.findall(r"A-[A-Za-z0-9-]+", acc.read_text(encoding="utf-8", errors="replace")))
        aj = pack_dir / "acceptance.json"
        if aj.is_file():
            d = load_json(aj, findings, required=False) or {}
            for c in d.get("cases") or []:
                if isinstance(c, dict) and c.get("case_id"):
                    all_cases.add(c["case_id"])
    for fid, fact in by.items():
        if fact.get("status") == "ACTIVE":
            missing = [c for c in fact.get("conformance_cases") or [] if c not in all_cases]
            if missing:
                findings.append({"severity": "P1", "code": "OWNERSHIP_CONFORMANCE_MISSING",
                                 "path": f"{p}#{fid}",
                                 "issue": f"conformance cases not found in any pack acceptance: {missing}",
                                 "fix": "Add the conformance case or correct the id."})

    all_ops = {}
    for pack_dir, _ in packs(root):
        dom = pack_dir.name
        for o in operations(pack_dir, findings):
            if o["id"]:
                all_ops[(dom, o["id"])] = o
    for (dom, oid), o in all_ops.items():
        op = o["op"]
        wa = op.get("x-write-authority")
        if wa in {"DELEGATED_OR_PROJECTION_ONLY", "PROJECTION_ONLY", "NONE", None}:
            wa = None
        delegate = op.get("x-delegates-to")
        if delegate:
            text = str(delegate)
            if "PENDING_" in text:
                findings.append({"severity": "P2", "code": "OWNERSHIP_PENDING_REF",
                                 "path": f"{o['file']}#{oid}",
                                 "issue": f"x-delegates-to still contains a PENDING_ reference: {text}",
                                 "fix": "Replace with the now-existing operation or remove."})
            m = re.search(r"([A-Za-z0-9_-]+)\s*/\s*(?:T-[A-Za-z0-9]+\s+)?([A-Za-z][A-Za-z0-9_.]*)", text)
            if m:
                target_dom, target_op = m.group(1), m.group(2)
                if (target_dom, target_op) not in all_ops:
                    findings.append({"severity": "P1", "code": "OWNERSHIP_DELEGATE_TARGET_MISSING",
                                     "path": f"{o['file']}#{oid}",
                                     "issue": f"x-delegates-to targets {target_dom}/{target_op}, which does not exist.",
                                     "fix": "Point to an existing domain/operationId."})
            else:
                hits = [opid for (dom2, opid) in all_ops if opid and opid in text]
                if not hits:
                    findings.append({"severity": "P1" if strict else "P2", "code": "OWNERSHIP_DELEGATE_PROSE",
                                     "path": f"{o['file']}#{oid}",
                                     "issue": f"x-delegates-to={delegate!r} contains no '<domain>/<operationId>' target.",
                                     "fix": "Use '<domain>/<operationId>'."})
        if wa:
            if wa not in by:
                findings.append({"severity": "P1", "code": "OWNERSHIP_UNKNOWN_FACT",
                                 "path": f"{o['file']}#{oid}",
                                 "issue": f"x-write-authority={wa!r} is not in OWNERSHIP.json.",
                                 "fix": ""})
            elif dom not in by[wa]["write_authority"]:
                findings.append({"severity": "P1", "code": "OWNERSHIP_PROJECTION_WRITES",
                                 "path": f"{o['file']}#{oid}",
                                 "issue": f"{dom} writes fact {wa} but is not its authority.",
                                 "fix": "Declare a projection or delegate to the authority."})
        elif o["method"] != "get" and op.get("x-effect") != "READ":
            findings.append({"severity": "P1" if strict else "P2", "code": "OWNERSHIP_DECLARATION_MISSING",
                             "path": f"{o['file']}#{oid}",
                             "issue": "Write operation has no x-write-authority (migration debt).",
                             "fix": "Declare the fact it writes."})


def lint_permissions(root: Path, findings, strict: bool = False):
    for pack_dir, _ in packs(root):
        dom = pack_dir.name
        acts = action_index(pack_dir, findings)
        rm_doc = load_json(pack_dir / "read_models.json", findings, required=False) or {}
        models = {m.get("read_model_id") or m.get("id"): m for m in (rm_doc.get("read_models") or []) if isinstance(m, dict)}
        route_doc = load_yaml(pack_dir / "routes.yaml", findings) if (pack_dir / "routes.yaml").is_file() else None
        action_defs = {}
        for key in ("action_catalog", "action_contracts", "actions"):
            for a in ((route_doc or {}).get(key) or []):
                if isinstance(a, dict) and (a.get("action_id") or a.get("id")):
                    action_defs[a.get("action_id") or a.get("id")] = a
        route_roles_by_action = {}
        for r in ((route_doc or {}).get("routes") or []):
            if isinstance(r, dict):
                for aid in r.get("actions") or []:
                    route_roles_by_action.setdefault(aid, set()).update(r.get("roles") or [])
        for o in operations(pack_dir, findings):
            op = o["op"]
            perm = op.get("x-permission")
            action = perm.get("action") if isinstance(perm, dict) else perm
            if not action:
                continue
            cfg = acts.get(action)
            if not cfg:
                findings.append({"severity": "P1", "code": "PERMISSION_ACTION_MISSING",
                                 "path": f"{o['file']}#{o['id']}",
                                 "issue": f"action {action!r} is not defined in permissions.yaml.",
                                 "fix": ""})
                continue
            is_read = o["method"] == "get" or op.get("x-effect") == "READ"
            conds = set(cfg.get("conditions") or [])
            risky = cfg.get("high_risk") is True or cfg.get("dual_control") is True or bool(
                conds & {"dual_control", "independent_approval", "separation_of_duties"})
            if is_read and risky:
                findings.append({"severity": "P1", "code": "PERMISSION_READ_DUAL_CONTROL",
                                 "path": f"{o['file']}#{o['id']}",
                                 "issue": f"READ action {action!r} requires dual control/approval.",
                                 "fix": "Split read from publish/manage; reads must not require dual control."})
            body = op.get("requestBody") or {}
            content = body.get("content") or {}
            req_schema = (content.get("application/json") or {}).get("schema") or {}
            props = prop_names(req_schema)
            if (action.startswith(SENSITIVE_ACTIONS) or (o["id"] or "").startswith(SENSITIVE_ACTIONS)) and (props & SENSITIVE_FIELDS) and not (
                    op.get("x-authority-resolved") or op.get("x-subject-from-session")):
                findings.append({"severity": "P1", "code": "PERMISSION_CALLER_AUTHORITY",
                                 "path": f"{o['file']}#{o['id']}",
                                 "issue": f"Request accepts caller-supplied authority facts {sorted(props & SENSITIVE_FIELDS)}.",
                                 "fix": "Resolve from session/authority and record source; reject caller values."})
            if re.search(r"\.(create|request|submit)$", action) and any(
                    re.search(r"_(approved|active|verified|passed|published|complete|valid)$", c) for c in conds):
                findings.append({"severity": "P1" if strict else "P2", "code": "PERMISSION_POST_STATE_REVIEW",
                                 "path": f"{o['file']}#{o['id']}",
                                 "issue": f"create-like action {action!r} has post-state conditions {sorted(conds)}.",
                                 "fix": "Split create from approve/activate/verify if the state cannot exist yet."})
            allowed = as_set(cfg.get("allowed_roles"))
            for ref_key in ("x-read-model", "x-read-back"):
                rm_id = op.get(ref_key)
                if isinstance(rm_id, str):
                    rm = models.get(rm_id)
                    if rm:
                        audience = as_set(rm.get("allowed_roles") or rm.get("audience"))
                        if audience and allowed - audience:
                            findings.append({"severity": "P1", "code": "PERMISSION_READ_MODEL_ROLE_MISMATCH",
                                             "path": f"{o['file']}#{o['id']}",
                                             "issue": f"action roles {sorted(allowed - audience)} are not in read model {rm_id} audience.",
                                             "fix": "Narrow action roles or widen the read model audience."})
            for aid, adef in action_defs.items():
                perm_name = adef.get("permission") or adef.get("permission_action")
                refs = adef.get("command_refs") or ([adef.get("command")] if adef.get("command") else [])
                if perm_name:
                    if perm_name != action:
                        continue
                elif action not in refs:
                    continue
                route_roles = route_roles_by_action.get(aid) or as_set(adef.get("allowed_roles"))
                if route_roles and allowed and route_roles - allowed:
                    findings.append({"severity": "P1", "code": "PERMISSION_ROUTE_ROLE_ELEVATION",
                                     "path": f"{pack_dir / 'routes.yaml'}#{aid}",
                                     "issue": f"UI action roles {sorted(route_roles - allowed)} exceed permission action {action!r}.",
                                     "fix": "Align route/action roles to the owning permission."})


def lint_state_events(root: Path, findings, strict: bool = False):
    for pack_dir, _ in packs(root):
        dom = pack_dir.name
        ep = pack_dir / "entities.json"
        ent = load_json(ep, findings, required=False)
        machines = ent.get("state_machines") if isinstance(ent, dict) else None
        ops = {o["id"] for o in operations(pack_dir, findings) if o["id"]}
        evp = pack_dir / "events.ts"
        evtext = evp.read_text(encoding="utf-8") if evp.is_file() else ""
        if isinstance(machines, dict):
            for name, m in machines.items():
                if not isinstance(m, dict):
                    continue
                states = m.get("states")
                if isinstance(states, dict):
                    state_set = set(states)
                elif isinstance(states, list):
                    state_set = set(states)
                else:
                    state_set = set()
                trans = m.get("transitions") or []
                if not isinstance(trans, list):
                    continue
                for t in trans:
                    if not isinstance(t, dict):
                        continue
                    def states_of(value):
                        if value is None:
                            return []
                        return [x for x in re.split(r"[|,+\s]+", str(value)) if x and x != "ALL"]

                    for fr in states_of(t.get("from")):
                        if state_set and fr not in state_set:
                            findings.append({"severity": "P1" if strict else "P2", "code": "STATE_UNKNOWN_STATE",
                                             "path": f"{ep}#{name}", "issue": f"from state {fr!r} is not declared.",
                                             "fix": "Confirm the pipe-separated state group or add the state."})
                    for to in states_of(t.get("to")):
                        if state_set and to not in state_set:
                            findings.append({"severity": "P1" if strict else "P2", "code": "STATE_UNKNOWN_STATE",
                                             "path": f"{ep}#{name}", "issue": f"to state {to!r} is not declared.",
                                             "fix": "Confirm the pipe-separated state group or add the state."})
                    ev = str(t.get("event") or t.get("emit") or "")
                    if str(fr) == "UNKNOWN" and str(to) in SUCCESS_TARGETS and re.search(
                            r"(paid|succeed|complete|approv|fulfil|activ)", ev, re.I):
                        findings.append({"severity": "P1", "code": "EVENT_SUCCESS_FROM_UNKNOWN",
                                         "path": f"{ep}#{name}",
                                         "issue": f"UNKNOWN -> {to} emits success-like event {ev!r}.",
                                         "fix": "Emit a distinct unknown/reconciled event; never a paid/success fact."})
                    cmd = t.get("command") or t.get("operation")
                    if cmd and ops and str(cmd) not in ops and "/" not in str(cmd):
                        findings.append({"severity": "P1" if strict else "P2", "code": "STATE_TRANSITION_COMMAND_MISSING",
                                         "path": f"{ep}#{name}",
                                         "issue": f"transition command {cmd!r} is not an operationId.",
                                         "fix": ""})
                    if ev and ev not in evtext:
                        findings.append({"severity": "P1", "code": "STATE_EVENT_UNDEFINED",
                                         "path": f"{ep}#{name}",
                                         "issue": f"transition event {ev!r} is not declared in events.ts.",
                                         "fix": "Declare the event or correct the transition."})
                # reachability: only when an initial state is declared
                initials = m.get("initial") or m.get("initial_states") or m.get("initial_state")
                if isinstance(initials, str):
                    initials = [initials]
                if state_set and isinstance(initials, list) and initials:
                    reachable = set(initials)
                    changed = True
                    while changed:
                        changed = False
                        for t in trans:
                            if not isinstance(t, dict):
                                continue
                            frs = states_of(t.get("from"))
                            tos = states_of(t.get("to"))
                            if any(x in reachable for x in frs):
                                for x in tos:
                                    if x not in reachable:
                                        reachable.add(x); changed = True
                    for st in sorted(state_set - reachable):
                        findings.append({"severity": "P1" if strict else "P2", "code": "STATE_UNREACHABLE",
                                         "path": f"{ep}#{name}", "issue": f"state {st!r} is unreachable from {initials}.",
                                         "fix": "Add a transition or remove the state."})
        # x-event strings must exist in events.ts
        evp = pack_dir / "events.ts"
        evtext = evp.read_text(encoding="utf-8") if evp.is_file() else ""
        for o in operations(pack_dir, findings):
            ev = o["op"].get("x-event")
            if ev and isinstance(ev, str) and ev not in evtext:
                findings.append({"severity": "P1", "code": "EVENT_X_EVENT_MISSING",
                                 "path": f"{o['file']}#{o['id']}",
                                 "issue": f"x-event {ev!r} not found in events.ts.", "fix": ""})


def _write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _minimal_lint_root(root: Path):
    pack = root / "CURRENT_SPEC/domains/D1"
    _write(pack / "manifest.json", json.dumps({"domain_id": "D1", "status": "DRAFT", "tasks": [{"task_id": "T1"}]}))
    _write(pack / "events.ts", "export type E = { type: string };\n")
    _write(pack / "permissions.yaml", "actions:\n  d1.read:\n    conditions: []\n  d1.write:\n    conditions: []\n")
    _write(pack / "entities.json", json.dumps({"state_machines": {}}))
    _write(pack / "openapi.yaml", "openapi: 3.1.0\ninfo: {title: D1, version: '1'}\npaths: {}\n")
    _write(pack / "acceptance.md", "# acceptance\nA-T1-1\n")
    _write(pack / "acceptance.json", json.dumps({"schema_version": "1.0", "domain_id": "D1", "cases": [{
        "case_id": "A-T1-1", "task_id": "T1", "statement_ids": ["S1"],
        "positive": ["p"], "negative": ["n"], "readback": ["r"], "test_owner": "D1"}]}))
    _write(pack / "routes.yaml", "action_catalog: []\n")
    _write(root / "EXECUTION/TASK_MAP.json", json.dumps({"cases": [{"case_id": "A-T1-1", "task_id": "T1"}]}))
    _write(root / "EXECUTION/PRD_INDEX.json", json.dumps({"statements": [
        {"statement_id": "S1", "task_id": "T1"}, {"statement_id": "S2", "task_id": "T1"}]}))
    _write(root / "EXECUTION/OWNERSHIP.json", json.dumps({"schema_version": "1.0", "facts": [
        {"fact_id": "f1", "description": "x", "authority_domain": "D1", "write_authority": ["D1"],
         "projections": [], "consumers": [], "conformance_cases": ["C1"],
         "invariants": ["one"], "status": "ACTIVE"}]}))


def self_test():
    cases = []

    def run_case(name, mutate, check, expect, strict_ownership=False, strict_acceptance=False, strict_state=False):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _minimal_lint_root(root)
            mutate(root)
            findings = []
            if check == "ownership":
                lint_ownership(root, findings, strict=strict_ownership)
            elif check == "permissions":
                lint_permissions(root, findings)
            elif check == "state_events":
                lint_state_events(root, findings, strict=strict_state)
            elif check == "schema_entities":
                lint_schema_entities(root, findings)
            elif check == "acceptance":
                lint_acceptance(root, findings, strict=strict_acceptance)
            else:
                lint_ui(root, findings)
            codes = [f["code"] for f in findings]
            ok = expect in codes
            cases.append((name, ok, expect, codes))

    def multi_writer(root):
        p = root / "EXECUTION/OWNERSHIP.json"
        d = json.loads(p.read_text()); d["facts"][0]["write_authority"] = ["D1", "D2"]
        p.write_text(json.dumps(d))

    def read_dual(root):
        p = root / "CURRENT_SPEC/domains/D1/openapi.yaml"
        p.write_text("""openapi: 3.1.0
info: {title: D1, version: '1'}
paths:
  /x:
    get:
      operationId: d1.read
      x-permission: d1.read
      responses: {'200': {description: ok}}
""")
        q = root / "CURRENT_SPEC/domains/D1/permissions.yaml"
        q.write_text("actions:\n  d1.read:\n    dual_control: true\n    conditions: [dual_control]\n")

    def caller_authority(root):
        p = root / "CURRENT_SPEC/domains/D1/openapi.yaml"
        p.write_text("""openapi: 3.1.0
info: {title: D1, version: '1'}
paths:
  /x:
    post:
      operationId: permission.evaluate
      x-permission: d1.write
      requestBody:
        content:
          application/json:
            schema:
              type: object
              properties:
                accountId: {type: string}
      responses: {'200': {description: ok}}
""")

    def unknown_paid(root):
        p = root / "CURRENT_SPEC/domains/D1/entities.json"
        p.write_text(json.dumps({"state_machines": {"order": {
            "states": ["PAID", "UNKNOWN"],
            "transitions": [{"from": "UNKNOWN", "to": "PAID", "event": "order.paid"}]}}}))
        q = root / "CURRENT_SPEC/domains/D1/events.ts"
        q.write_text("export type E = { type: 'order.paid' };\n")

    def xevent_missing(root):
        p = root / "CURRENT_SPEC/domains/D1/openapi.yaml"
        p.write_text("""openapi: 3.1.0
info: {title: D1, version: '1'}
paths:
  /x:
    post:
      operationId: d1.write
      x-permission: d1.write
      x-event: missing.event
      responses: {'200': {description: ok}}
""")

    run_case("ownership_multi_writer", multi_writer, "ownership", "OWNERSHIP_MULTI_WRITER")
    run_case("permission_read_dual", read_dual, "permissions", "PERMISSION_READ_DUAL_CONTROL")
    run_case("permission_caller_authority", caller_authority, "permissions", "PERMISSION_CALLER_AUTHORITY")
    run_case("state_unknown_paid", unknown_paid, "state_events", "EVENT_SUCCESS_FROM_UNKNOWN")
    run_case("xevent_missing", xevent_missing, "state_events", "EVENT_X_EVENT_MISSING")

    def schema_allof(root):
        p = root / "CURRENT_SPEC/domains/D1/openapi.yaml"
        p.write_text("""openapi: 3.1.0
info: {title: D1, version: '1'}
paths: {}
components:
  schemas:
    X:
      allOf:
        - type: object
          properties: {a: {type: string}}
        - type: object
          additionalProperties: false
          properties: {b: {type: string}}
""")

    def entity_append(root):
        p = root / "CURRENT_SPEC/domains/D1/entities.json"
        p.write_text(json.dumps({"entities": [{"name": "E", "table": "e", "primary_key": "id",
            "fields": {"id": "uuid", "status": "text"}, "append_only": True}]}))

    def acceptance_missing(root):
        p = root / "CURRENT_SPEC/domains/D1/acceptance.md"
        p.write_text("# empty\n")

    def ui_write_no_command(root):
        p = root / "CURRENT_SPEC/domains/D1/routes.yaml"
        p.write_text("action_catalog:\n  - action_id: ACT-X\n    writes: true\n    command_refs: []\n")

    def ui_readback_same(root):
        p = root / "CURRENT_SPEC/domains/D1/routes.yaml"
        p.write_text("action_catalog:\n  - action_id: ACT-X\n    writes: true\n    command_refs: [x.write]\n    readback_query: x.write\n")

    run_case("schema_allof", schema_allof, "schema_entities", "SCHEMA_ALLOF_REJECTS_VALID")
    run_case("entity_append", entity_append, "schema_entities", "ENTITY_APPEND_ONLY_NO_MUTABLE")
    run_case("acceptance_missing", acceptance_missing, "acceptance", "ACCEPTANCE_CASE_MISSING")
    run_case("ui_write_no_command", ui_write_no_command, "ui", "UI_WRITE_WITHOUT_COMMAND")
    run_case("ui_readback_same", ui_readback_same, "ui", "UI_READBACK_NOT_INDEPENDENT")

    def no_write_authority(root):
        p = root / "CURRENT_SPEC/domains/D1/openapi.yaml"
        p.write_text("""openapi: 3.1.0
info: {title: D1, version: '1'}
paths:
  /x:
    post:
      operationId: d1.write
      x-permission: d1.write
      x-idempotency: {required: true}
      responses: {'200': {description: ok}}
""")

    def prose_delegate(root):
        p = root / "CURRENT_SPEC/domains/D1/openapi.yaml"
        p.write_text("""openapi: 3.1.0
info: {title: D1, version: '1'}
paths:
  /x:
    post:
      operationId: d1.write
      x-permission: d1.write
      x-write-authority: f1
      x-delegates-to: "some prose without target"
      x-idempotency: {required: true}
      responses: {'200': {description: ok}}
""")

    def wrong_domain_delegate(root):
        p = root / "CURRENT_SPEC/domains/D1/openapi.yaml"
        p.write_text("""openapi: 3.1.0
info: {title: D1, version: '1'}
paths:
  /x:
    post:
      operationId: shared.op
      x-permission: d1.write
      x-write-authority: f1
      x-delegates-to: WRONG/shared.op
      x-idempotency: {required: true}
      responses: {'200': {description: ok}}
""")

    def no_acceptance_json(root):
        (root / "CURRENT_SPEC/domains/D1/acceptance.json").unlink()

    run_case("strict_ownership", no_write_authority, "ownership", "OWNERSHIP_DECLARATION_MISSING", strict_ownership=True)
    run_case("strict_delegate", prose_delegate, "ownership", "OWNERSHIP_DELEGATE_PROSE", strict_ownership=True)
    run_case("wrong_domain_delegate", wrong_domain_delegate, "ownership", "OWNERSHIP_DELEGATE_TARGET_MISSING", strict_ownership=True)
    run_case("strict_acceptance", no_acceptance_json, "acceptance", "ACCEPTANCE_JSON_MISSING", strict_acceptance=True)

    def perm_role_elevation(root):
        p = root / "CURRENT_SPEC/domains/D1/openapi.yaml"
        p.write_text("""openapi: 3.1.0
info: {title: D1, version: '1'}
paths:
  /x:
    get:
      operationId: d1.read
      x-permission: d1.read
      x-read-model: RM1
      responses: {'200': {description: ok}}
""")
        q = root / "CURRENT_SPEC/domains/D1/permissions.yaml"
        q.write_text("actions:\n  d1.read:\n    allowed_roles: [A]\n    conditions: []\n")
        r = root / "CURRENT_SPEC/domains/D1/read_models.json"
        r.write_text(json.dumps({"read_models": [{"read_model_id": "RM1", "allowed_roles": []}]}))
        t = root / "CURRENT_SPEC/domains/D1/routes.yaml"
        t.write_text("action_catalog:\n  - action_id: ACT-1\n    command_refs: [d1.read]\n    allowed_roles: [A, B]\n")

    def state_unreachable(root):
        p = root / "CURRENT_SPEC/domains/D1/entities.json"
        p.write_text(json.dumps({"state_machines": {"m": {
            "states": ["A", "B", "C"], "initial": "A",
            "transitions": [{"from": "A", "to": "B", "event": "e.go"}]}}}))
        q = root / "CURRENT_SPEC/domains/D1/events.ts"
        q.write_text("export type E = { type: 'e.go' };\n")

    def state_event_undefined(root):
        p = root / "CURRENT_SPEC/domains/D1/entities.json"
        p.write_text(json.dumps({"state_machines": {"m": {
            "states": ["A", "B"], "initial": "A",
            "transitions": [{"from": "A", "to": "B", "event": "e.missing"}]}}}))
        q = root / "CURRENT_SPEC/domains/D1/events.ts"
        q.write_text("export type E = { type: 'e.other' };\n")

    def schema_required_missing(root):
        p = root / "CURRENT_SPEC/domains/D1/openapi.yaml"
        p.write_text("""openapi: 3.1.0
info: {title: D1, version: '1'}
paths: {}
components:
  schemas:
    X:
      type: object
      required: [b]
      properties: {a: {type: string}}
""")

    def entity_relation_missing(root):
        p = root / "CURRENT_SPEC/domains/D1/entities.json"
        p.write_text(json.dumps({"entities": [{"name": "E", "table": "e", "primary_key": "id",
            "fields": {"id": "uuid"}, "relations": [{"to": "Other", "field": "other_id"}]}]}))

    def acceptance_statement_gap(root):
        p = root / "CURRENT_SPEC/domains/D1/acceptance.json"
        p.write_text(json.dumps({"schema_version": "1.0", "domain_id": "D1", "cases": [{
            "case_id": "A-T1-1", "task_id": "T1", "statement_ids": ["S1"],
            "positive": ["p"], "negative": ["n"], "readback": ["r"], "test_owner": "D1"}]}))

    def ui_route_elevation(root):
        p = root / "CURRENT_SPEC/domains/D1/routes.yaml"
        p.write_text("""action_catalog:
  - action_id: ACT-1
    command_refs: [d1.write]
    allowed_roles: [A]
routes:
  - route_id: R1
    roles: [A, B]
    actions: [ACT-1]
""")

    run_case("perm_role_elevation", perm_role_elevation, "permissions", "PERMISSION_ROUTE_ROLE_ELEVATION")
    run_case("state_unreachable", state_unreachable, "state_events", "STATE_UNREACHABLE", strict_state=True)
    run_case("state_event_undefined", state_event_undefined, "state_events", "STATE_EVENT_UNDEFINED")
    run_case("schema_required_missing", schema_required_missing, "schema_entities", "SCHEMA_REQUIRED_NOT_DEFINED")
    run_case("entity_relation_missing", entity_relation_missing, "schema_entities", "ENTITY_RELATION_FIELD_MISSING")
    run_case("acceptance_statement_gap", acceptance_statement_gap, "acceptance", "ACCEPTANCE_STATEMENT_GAP")
    run_case("ui_route_elevation", ui_route_elevation, "ui", "UI_ROUTE_ROLE_ELEVATION")
    failed = [c for c in cases if not c[1]]
    for name, ok, expect, codes in cases:
        print(f"{'PASS' if ok else 'FAIL'} {name}: expected={expect} got={codes}")
    print(f"{len(cases)-len(failed)}/{len(cases)} domain-lint self-tests passed")
    return 0 if not failed else 1


def _walk_schema(node, path=""):
    if isinstance(node, dict):
        yield path, node
        for k, v in node.items():
            yield from _walk_schema(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk_schema(v, f"{path}/{i}")


def lint_schema_entities(root: Path, findings):
    for pack_dir, _ in packs(root):
        op = pack_dir / "openapi.yaml"
        doc = load_yaml(op, findings) if op.is_file() else None
        schemas = ((doc or {}).get("components") or {}).get("schemas") or {}
        if isinstance(schemas, dict):
            graph = {}
            for name, schema in schemas.items():
                refs = []
                for _, node in _walk_schema(schema):
                    if node.get("format", object()) is None:
                        findings.append({"severity": "P1", "code": "SCHEMA_BAD_FORMAT",
                                         "path": f"{op}#{name}", "issue": "format: null is not a valid type.",
                                         "fix": "Remove the format or use a real format."})
                    ref = node.get("$ref")
                    if isinstance(ref, str) and ref.endswith("/" + name):
                        refs.append(name)
                    if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
                        refs.append(ref.rsplit("/", 1)[-1])
                graph[name] = refs
                if isinstance(schema, dict) and not schema.get("allOf"):
                    req = schema.get("required") or []
                    props = schema.get("properties") or {}
                    missing = [r for r in req if r not in props]
                    if missing:
                        findings.append({"severity": "P1", "code": "SCHEMA_REQUIRED_NOT_DEFINED",
                                         "path": f"{op}#{name}",
                                         "issue": f"required fields not defined in properties: {missing}",
                                         "fix": "Define the field or remove it from required."})
                allof = schema.get("allOf") if isinstance(schema, dict) else None
                if isinstance(allof, list) and len(allof) > 1:
                    prop_branches = [x for x in allof if isinstance(x, dict) and x.get("properties")]
                    strict = [x for x in prop_branches if x.get("additionalProperties") is False]
                    if strict and len(prop_branches) > 1:
                        findings.append({"severity": "P1", "code": "SCHEMA_ALLOF_REJECTS_VALID",
                                         "path": f"{op}#{name}",
                                         "issue": "allOf branch with additionalProperties:false can reject sibling branch fields.",
                                         "fix": "Use unevaluatedProperties at the composition top or flatten the schema."})
            for name, refs in graph.items():
                if name in refs:
                    findings.append({"severity": "P1", "code": "SCHEMA_SELF_REFERENCE",
                                     "path": f"{op}#{name}", "issue": "Schema references itself.",
                                     "fix": "Reference the base schema explicitly, not the wrapper."})

        ep = pack_dir / "entities.json"
        ent = load_json(ep, findings, required=False)
        entities = ent.get("entities") if isinstance(ent, dict) else None
        if isinstance(entities, list):
            for e in entities:
                if not isinstance(e, dict):
                    continue
                fields = e.get("fields") or {}
                pk = e.get("primary_key")
                pks = pk if isinstance(pk, list) else ([pk] if pk else [])
                for pkey in pks:
                    if isinstance(fields, dict) and pkey not in fields:
                        findings.append({"severity": "P1", "code": "ENTITY_PK_MISSING",
                                         "path": f"{ep}#{e.get('name')}", "issue": f"PK {pkey!r} is not in fields.",
                                         "fix": ""})
                for rel in e.get("relations") or []:
                    if isinstance(rel, dict):
                        rfield = rel.get("field")
                        if rfield and isinstance(fields, dict) and rfield not in fields:
                            findings.append({"severity": "P1", "code": "ENTITY_RELATION_FIELD_MISSING",
                                             "path": f"{ep}#{e.get('name')}",
                                             "issue": f"relation field {rfield!r} is not in fields.", "fix": ""})
                if isinstance(fields, dict):
                    for fname, ftype in fields.items():
                        if re.search(r"(amount|price|fee|cost|balance)", str(fname), re.I) and isinstance(ftype, str):
                            if re.search(r"(float|number|decimal)", ftype, re.I) and not re.search(r"(minor|integer)", ftype, re.I):
                                findings.append({"severity": "P2", "code": "ENTITY_MONEY_NOT_MINOR",
                                                 "path": f"{ep}#{e.get('name')}",
                                                 "issue": f"money field {fname!r} type {ftype!r} is not minor-unit.",
                                                 "fix": "Use integer minor units."})
                for uniq in e.get("unique") or []:
                    for col in uniq:
                        if isinstance(fields, dict) and col not in fields:
                            findings.append({"severity": "P1", "code": "ENTITY_UNIQUE_FIELD_MISSING",
                                             "path": f"{ep}#{e.get('name')}", "issue": f"unique field {col!r} is not in fields.",
                                             "fix": ""})
                if e.get("append_only") is True:
                    lifecycle = {"status", "completed_at", "updated_at", "reprocessed_at", "reprocessed_by"}
                    if isinstance(fields, dict) and (set(fields) & lifecycle) and not e.get("mutable_fields"):
                        findings.append({"severity": "P1", "code": "ENTITY_APPEND_ONLY_NO_MUTABLE",
                                         "path": f"{ep}#{e.get('name')}",
                                         "issue": "append_only entity has lifecycle fields but no mutable_fields.",
                                         "fix": "Declare mutable_fields or split state into append-only rows."})


def lint_acceptance(root: Path, findings, strict: bool = False):
    tm = load_json(root / "EXECUTION/TASK_MAP.json", findings, required=False) or {}
    prd = load_json(root / "EXECUTION/PRD_INDEX.json", findings, required=False) or {}
    stmts_by_task = {}
    for st in prd.get("statements") or []:
        if st.get("task_id") and st.get("statement_id"):
            stmts_by_task.setdefault(st["task_id"], set()).add(st["statement_id"])
    cases_by_task = {}
    for c in tm.get("cases") or []:
        if isinstance(c, dict) and c.get("task_id") and c.get("case_id"):
            cases_by_task.setdefault(c["task_id"], []).append(c["case_id"])
    for pack_dir, manifest in packs(root):
        acc = pack_dir / "acceptance.md"
        text = acc.read_text(encoding="utf-8", errors="replace") if acc.is_file() else ""
        cov = manifest.get("coverage") or {}
        raw = cov.get("per_task") or cov.get("tasks") or manifest.get("tasks") or []
        tasks = []
        if isinstance(raw, dict):
            tasks = list(raw)
        elif isinstance(raw, list):
            for t in raw:
                if isinstance(t, str):
                    tasks.append(t)
                elif isinstance(t, dict):
                    tasks.append(t.get("task_id") or t.get("id"))
        for t in tasks:
            if not t:
                continue
            for cid in cases_by_task.get(t, []):
                if cid not in text:
                    findings.append({"severity": "P1", "code": "ACCEPTANCE_CASE_MISSING",
                                     "path": str(acc), "issue": f"{cid} is not present in acceptance.md.",
                                     "fix": ""})
        acc_json = pack_dir / "acceptance.json"
        if not acc_json.is_file():
            findings.append({"severity": "P1" if strict else "P2", "code": "ACCEPTANCE_JSON_MISSING",
                             "path": str(acc_json),
                             "issue": "No machine-readable acceptance.json; oracle coverage is prose-only.",
                             "fix": "Add acceptance.json; prose-only acceptance is not a machine gate."})
        else:
            data = load_json(acc_json, findings, required=False)
            if isinstance(data, dict):
                required = {"case_id", "task_id", "statement_ids", "positive", "negative", "readback", "test_owner"}
                for c in data.get("cases") or []:
                    if not isinstance(c, dict) or not required <= set(c):
                        findings.append({"severity": "P1", "code": "ACCEPTANCE_JSON_INCOMPLETE",
                                         "path": str(acc_json), "issue": f"Incomplete case {c!r}",
                                         "fix": "Add positive/negative/readback/test_owner."})
                    elif not c.get("negative"):
                        findings.append({"severity": "P1", "code": "ACCEPTANCE_NO_NEGATIVE",
                                         "path": f"{acc_json}#{c.get('case_id')}",
                                         "issue": "Case has no negative oracle.", "fix": ""})
            if Draft202012Validator:
                schema_path = Path(__file__).resolve().parents[1] / "SCHEMAS/acceptance.schema.json"
                if schema_path.is_file():
                    schema = json.loads(schema_path.read_text(encoding="utf-8"))
                    for err in Draft202012Validator(schema).iter_errors(data):
                        findings.append({"severity": "P1", "code": "ACCEPTANCE_SCHEMA_INVALID",
                                         "path": str(acc_json), "issue": err.message, "fix": ""})
            if isinstance(data, dict):
                covered = set()
                for c in data.get("cases") or []:
                    covered.update(c.get("statement_ids") or [])
                    for ef in c.get("external_facts") or []:
                        if isinstance(ef, dict):
                            if ef.get("owner_domain") == pack_dir.name:
                                findings.append({"severity": "P1", "code": "ACCEPTANCE_EXTERNAL_FACT_OWNER",
                                                 "path": f"{acc_json}#{c.get('case_id')}",
                                                 "issue": "external fact is owned by the same pack.", "fix": ""})
                            if not ef.get("blocked_by"):
                                findings.append({"severity": "P1", "code": "ACCEPTANCE_EXTERNAL_FACT_BLOCKER",
                                                 "path": f"{acc_json}#{c.get('case_id')}",
                                                 "issue": "external fact has no blocked_by marker.", "fix": ""})
                    if c.get("test_owner") and c["test_owner"] != pack_dir.name and not c.get("external_facts"):
                        findings.append({"severity": "P2", "code": "ACCEPTANCE_TEST_OWNER",
                                         "path": f"{acc_json}#{c.get('case_id')}",
                                         "issue": f"test_owner={c['test_owner']!r} is external but no external_facts.",
                                         "fix": "Declare the external fact/owner."})
                expected = set()
                for t in tasks:
                    expected |= stmts_by_task.get(t, set())
                missing = sorted(expected - covered)
                if missing:
                    findings.append({"severity": "P1", "code": "ACCEPTANCE_STATEMENT_GAP",
                                     "path": str(acc_json),
                                     "issue": f"statements not referenced by any case: {missing[:20]}",
                                     "fix": "Add cases/assertions or mark external delegation."})


def lint_ui(root: Path, findings):
    for pack_dir, _ in packs(root):
        rp = pack_dir / "routes.yaml"
        if not rp.is_file():
            continue
        doc = load_yaml(rp, findings)
        if not isinstance(doc, dict):
            continue
        actions = doc.get("action_catalog") or doc.get("action_contracts") or []
        by_id = {a.get("action_id") or a.get("id"): a for a in actions if isinstance(a, dict)}
        for a in actions:
            if not isinstance(a, dict):
                continue
            aid = a.get("action_id") or a.get("id") or "?"
            refs = a.get("command_refs") or ([a["command"]] if a.get("command") else [])
            writes = a.get("writes")
            if writes is None:
                writes = a.get("idempotency") == "REQUIRED" or a.get("kind") == "WRITE"
            if writes and not refs:
                findings.append({"severity": "P1", "code": "UI_WRITE_WITHOUT_COMMAND",
                                 "path": f"{rp}#{aid}", "issue": "writes:true but command_refs is empty.",
                                 "fix": "Add a real backend command or set writes:false + gap."})
            rb = a.get("readback_query")
            if writes and rb and refs and rb in refs:
                findings.append({"severity": "P1", "code": "UI_READBACK_NOT_INDEPENDENT",
                                 "path": f"{rp}#{aid}", "issue": "readback_query equals the write command.",
                                 "fix": "Use a distinct query/read model."})
            if "publish" in aid.lower() and isinstance(rb, str) and "preview" in rb.lower():
                findings.append({"severity": "P1", "code": "UI_PUBLISH_READBACK_PREVIEW",
                                 "path": f"{rp}#{aid}",
                                 "issue": "publish action uses a preview query as readback.",
                                 "fix": "Read back the publication/consumer-visible state, not preview."})
            text = f"{aid} {a.get('label_key','')}".lower()
            if any(k in text for k in ("publish", "preview", "build", "screenshot")) and not (
                    a.get("design_identity_ref") or a.get("design_identity")):
                findings.append({"severity": "P2", "code": "UI_DESIGN_IDENTITY_MISSING",
                                 "path": f"{rp}#{aid}",
                                 "issue": "publish/preview/build/screenshot action lacks design identity.",
                                 "fix": "Add design_identity_ref and BLOCKED_IF_UNSELECTED."})
        for r in doc.get("routes") or []:
            if not isinstance(r, dict):
                continue
            route_roles = as_set(r.get("roles"))
            for aid in r.get("actions") or []:
                adef = by_id.get(aid)
                if not adef:
                    continue
                allowed = as_set(adef.get("allowed_roles"))
                if route_roles and allowed and route_roles - allowed:
                    findings.append({"severity": "P1", "code": "UI_ROUTE_ROLE_ELEVATION",
                                     "path": f"{rp}#{r.get('route_id') or r.get('path')}",
                                     "issue": f"route roles {sorted(route_roles - allowed)} exceed action {aid} roles.",
                                     "fix": "Narrow route roles or align the action permission."})
        gaps = doc.get("backend_gap_register") or []
        if gaps:
            findings.append({"severity": "P2", "code": "UI_BACKEND_GAPS",
                             "path": str(rp), "issue": f"{len(gaps)} backend gaps registered.",
                             "fix": "Keep gap routes writes:false/UNKNOWN; close before ADMITTED."})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--check", choices=["all", "ownership", "permissions", "state_events",
                                        "schema_entities", "acceptance", "ui"], default="all")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--strict-ownership", action="store_true")
    ap.add_argument("--strict-acceptance", action="store_true")
    ap.add_argument("--strict-permissions", action="store_true")
    ap.add_argument("--strict-state", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        raise SystemExit(self_test())
    root = Path(args.root).resolve()
    findings = []
    if args.check in {"all", "ownership"}:
        lint_ownership(root, findings, strict=args.strict_ownership)
    if args.check in {"all", "permissions"}:
        lint_permissions(root, findings, strict=args.strict_permissions)
    if args.check in {"all", "state_events"}:
        lint_state_events(root, findings, strict=args.strict_state)
    if args.check in {"all", "schema_entities"}:
        lint_schema_entities(root, findings)
    if args.check in {"all", "acceptance"}:
        lint_acceptance(root, findings, strict=args.strict_acceptance)
    if args.check in {"all", "ui"}:
        lint_ui(root, findings)
    counts = {"P1": 0, "P2": 0, "P3": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    result = "FAIL" if counts["P1"] else ("WARN" if counts["P2"] else "PASS")
    out = {
        "schema_version": "1.0",
        "kind": "DOMAIN_LINT",
        "check": args.check,
        "evidence_level": "STATIC",
        "audit_class": "LINT_ONLY",
        "result": result,
        "checked_digest": checked_digest(root),
        "finding_counts": counts,
        "findings": findings,
        "can_close_task": False,
        "can_close_start": False,
        "can_close_release": False,
        "limitations": [
            "Heuristic semantic lint; not a substitute for REVIEW_A/B.",
            "Missing x-write-authority / legacy prose reviews are reported as migration debt (P2/P1).",
        ],
    }
    if args.write:
        (root / "EXECUTION/DOMAIN_LINT.json").write_text(
            json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    counts = out.get("finding_counts") if isinstance(out.get("finding_counts"), dict) else {}
    raise SystemExit(1 if out.get("result") == "FAIL" or counts.get("P1") else 0)


if __name__ == "__main__":
    main()
