#!/usr/bin/env python3
"""Render DRAFT domain packs from a reviewed MODEL and plan.

The compiler derives entities, events, read models, permissions, acceptance and
OpenAPI operations from MODEL/transactions.json and ONEPACK_PLAN.json. It never
writes independent reviews: REVIEW_A/B and review_status are left for the two
reviewers, so a generated pack cannot masquerade as a reviewed one.

Mapping: construction/DOMAIN_MAPPING.json
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_hardening  # noqa: E402
import build_source_index  # noqa: E402
import path_safety  # noqa: E402

DOMAINS = "CURRENT_SPEC/domains"


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def as_list(value) -> list:
    return value if isinstance(value, list) else []

def prd_ledger(root: Path) -> dict:
    """The canonical reviewed PRD ledger: SOURCE_INDEX first, never a second model."""
    folder = root / "EXECUTION/SOURCE_INDEX"
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            doc = load(path, {})
            if isinstance(doc, dict) and str(doc.get("kind") or "PRD").upper() == "PRD":
                return build_source_index.plan_view(doc, "PRD")
    return load(root / "EXECUTION/PRD_INDEX.json", {}) or {}




def sha_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def atomic_write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def slug(value: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z_.-]+", "-", value).strip("-").lower()
    return cleaned or "domain"


def yaml_quote(value) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def schema_type(value) -> dict:
    kind = str(value or "").lower()
    if kind in {"integer", "int", "int32", "int64", "long"}:
        return {"type": "integer"}
    if kind in {"number", "decimal", "float", "double", "money"}:
        return {"type": "number"}
    if kind in {"boolean", "bool"}:
        return {"type": "boolean"}
    if kind in {"array", "list", "set"}:
        return {"type": "array", "items": {}}
    if kind in {"object", "map", "json"}:
        return {"type": "object"}
    return {"type": "string"}


def ts_type(value) -> str:
    kind = str(value or "").lower()
    if kind in {"integer", "int", "int32", "int64", "long", "number", "decimal", "float", "double", "money"}:
        return "number"
    if kind in {"boolean", "bool"}:
        return "boolean"
    if kind in {"array", "list", "set"}:
        return "unknown[]"
    if kind in {"object", "map", "json"}:
        return "Record<string, unknown>"
    return "string"


def object_fields(objects: dict, object_ids: list[str]) -> dict:
    fields: dict[str, dict] = {}
    for oid in object_ids:
        for field in as_list((objects.get(oid) or {}).get("fields")):
            if isinstance(field, dict) and field.get("name"):
                fields.setdefault(str(field["name"]), field)
    return fields


def render_openapi(domain: dict, endpoints: list[dict], objects: dict) -> str:
    """Render a DRAFT OpenAPI 3.1 document with real models and explicit gaps.

    JSON is valid YAML, so the document stays parseable by the YAML readers
    used by the domain gate. Every heuristic or missing model fact is listed in
    ``x-unresolved`` instead of being disguised as a safe default.
    """
    schemas: dict[str, dict] = {}
    used_objects = sorted({str(oid) for e in endpoints for oid in as_list(e["transaction"].get("objects"))})
    for oid in used_objects:
        obj = objects.get(oid) or {}
        props = {}
        required = []
        for field in as_list(obj.get("fields")):
            if not isinstance(field, dict) or not field.get("name"):
                continue
            props[str(field["name"])] = schema_type(field.get("type"))
            if field.get("required") is True:
                required.append(str(field["name"]))
        schemas[f"{oid}Read"] = {"type": "object", "properties": props,
                                 "required": required,
                                 "x-source": f"MODEL/objects.json#{oid}"}
        schemas[f"{oid}Write"] = {"type": "object", "properties": props,
                                  "additionalProperties": True,
                                  "x-source": f"MODEL/objects.json#{oid}",
                                  "x-unresolved": ([] if required else ["required request fields are not declared"])}
        if obj.get("states"):
            schemas[f"{oid}State"] = {"type": "string", "enum": list(obj.get("states") or [])}
    schemas["Error"] = {"type": "object", "required": ["error"],
                        "properties": {"error": {"type": "object", "required": ["code", "message"],
                                                  "properties": {"code": {"type": "string"},
                                                                 "message": {"type": "string"},
                                                                 "details": {}}}}}
    paths: dict[str, dict] = {}
    for endpoint in endpoints:
        tx = endpoint["transaction"]
        method = endpoint["method"]
        path = endpoint["path"]
        unresolved = []
        params = []
        for name in re.findall(r"\{([^}]+)\}", path):
            field = next((f for f in as_list((objects.get(str(endpoint["business_object"])) or {}).get("fields"))
                          if isinstance(f, dict) and str(f.get("name")) == name), None)
            if field is None:
                unresolved.append(f"path parameter {name} is not a declared object field")
                params.append({"name": name, "in": "path", "required": True,
                               "schema": {"type": "string"}})
            else:
                params.append({"name": name, "in": "path", "required": True,
                               "schema": schema_type(field.get("type"))})
        contracts = tx.get("action_contracts") if isinstance(tx.get("action_contracts"), dict) else {}
        main_contract = contracts.get(str(tx.get("command") or "")) if isinstance(contracts.get(str(tx.get("command") or "")), dict) else {}
        operation = {
            "operationId": endpoint["transaction_id"],
            "summary": str(tx.get("title") or endpoint["transaction_id"]),
            "description": str(tx.get("responsibility") or ""),
            "tags": [str(domain.get("id") or domain.get("title") or "domain")],
            "x-owner-task": endpoint["owner_task"],
            "x-source-statements": endpoint["source_statements"],
            "x-permission": endpoint["permission"],
            "x-business-object": endpoint["business_object"],
            "x-transaction": endpoint["transaction_id"],
            "x-write-authority": endpoint["write_authority"],
            "x-idempotency": tx.get("idempotency") if tx.get("idempotency") is not None else "UNRESOLVED",
            "x-state-transition": {"before": as_list(tx.get("states_before")),
                                   "after": as_list(tx.get("states_after"))},
            "x-failure-cases": as_list(tx.get("failure_cases")),
            "x-atomic-group": tx.get("atomic_group"),
        }
        if main_contract:
            if main_contract.get("description"):
                operation["description"] = str(main_contract["description"])
            if main_contract.get("business_object"):
                operation["x-business-object"] = str(main_contract["business_object"])
            if main_contract.get("permission"):
                operation["x-permission"] = str(main_contract["permission"])
                operation["x-action-permission"] = str(main_contract["permission"])
            if "state_before" in main_contract or "state_after" in main_contract:
                operation["x-state-transition"] = {
                    "before": as_list(main_contract.get("state_before")),
                    "after": as_list(main_contract.get("state_after")),
                }
        if tx.get("idempotency") is None:
            unresolved.append("idempotency is not declared")
        if params:
            operation["parameters"] = params
        write_body = method != "get"
        if write_body:
            request_schema = main_contract.get("request_schema") or f"{endpoint['business_object']}Write"
            operation["requestBody"] = {"required": True, "content": {"application/json": {
                "schema": {"$ref": f"#/components/schemas/{request_schema}"}}}}
        success = {"get": "200", "post": "201", "put": "200", "patch": "200", "delete": "204"}.get(method, "200")
        responses: dict[str, dict] = {}
        if success == "204":
            responses["204"] = {"description": "No content"}
        else:
            response_schema = main_contract.get("response_schema") or f"{endpoint['business_object']}Read"
            responses[success] = {"description": "Success", "content": {"application/json": {
                "schema": {"$ref": f"#/components/schemas/{response_schema}"}}}}
        if params:
            responses.setdefault("404", {"description": "Not found", "content": {"application/json": {
                "schema": {"$ref": "#/components/schemas/Error"}}}})
        if endpoint["permission"] or as_list(tx.get("permissions")):
            for code, label in (("401", "Unauthenticated"), ("403", "Forbidden")):
                responses.setdefault(code, {"description": label, "content": {"application/json": {
                    "schema": {"$ref": "#/components/schemas/Error"}}}})
        if as_list(tx.get("states_before")) or str(tx.get("idempotency") or "").lower() == "required":
            responses.setdefault("409", {"description": "State or idempotency conflict",
                                         "content": {"application/json": {
                                             "schema": {"$ref": "#/components/schemas/Error"}}}})
        if write_body:
            responses.setdefault("400", {"description": "Invalid request", "content": {"application/json": {
                "schema": {"$ref": "#/components/schemas/Error"}}}})
            responses.setdefault("422", {"description": "Semantic validation failed",
                                         "content": {"application/json": {
                                             "schema": {"$ref": "#/components/schemas/Error"}}}})
        failure_status: dict[str, str] = {}
        for case in as_list(tx.get("failure_cases")):
            text = str(case).lower()
            if any(word in text for word in ("duplicate", "conflict", "already", "twice")):
                code = "409"
            elif any(word in text for word in ("timeout", "unavailable", "provider", "network")):
                code = "503"
            elif any(word in text for word in ("invalid", "missing", "required", "malformed")):
                code = "422"
            else:
                code = "400"
            failure_status[str(case)] = code
            unresolved.append(f"failure case {case!r} mapped to HTTP {code} heuristically")
            responses.setdefault(code, {"description": f"Failure: {case}", "content": {"application/json": {
                "schema": {"$ref": "#/components/schemas/Error"}}}})
        if failure_status:
            operation["x-failure-status"] = failure_status
        if unresolved:
            operation["x-unresolved"] = sorted(set(unresolved))
        operation["responses"] = responses
        paths.setdefault(path, {})[method] = operation
        # Named command surfaces inside one transaction boundary (e.g.
        # requestRefund / verifyRefundCallback / postRefundLedger) become real
        # operations instead of object-local command strings.
        for action in as_list(tx.get("actions")):
            action = str(action or "")
            if not action or action == str(tx.get("command") or ""):
                continue
            action_path = path.rstrip("/") + "/" + action
            if action_path in paths:
                continue
            contract = contracts.get(action) if isinstance(contracts.get(action), dict) else {}
            extra_op = copy.deepcopy(operation)
            extra_op["operationId"] = f"{endpoint['transaction_id']}:{action}"
            extra_op["summary"] = str(contract.get("description") or f"{tx.get('title')} / {action}")
            extra_op["x-command"] = action
            if contract.get("owner_task"):
                extra_op["x-owner-task"] = str(contract["owner_task"])
            if contract.get("write_authority"):
                extra_op["x-write-authority"] = str(contract["write_authority"])
            if contract.get("permission"):
                extra_op["x-permission"] = str(contract["permission"])
                extra_op["x-action-permission"] = str(contract["permission"])
            if contract.get("business_object"):
                extra_op["x-business-object"] = str(contract["business_object"])
            if "state_before" in contract or "state_after" in contract:
                extra_op["x-state-transition"] = {
                    "before": as_list(contract.get("state_before")),
                    "after": as_list(contract.get("state_after")),
                }
            action_method = str(contract.get("method") or method).lower()
            request_schema = contract.get("request_schema")
            response_schema = contract.get("response_schema")
            if contract.get("parameters"):
                extra_op["parameters"] = copy.deepcopy(contract["parameters"])
            if action_method == "get":
                extra_op.pop("requestBody", None)
                if not contract.get("parameters"):
                    extra_op.pop("parameters", None)
            elif request_schema:
                extra_op["requestBody"] = {"required": True, "content": {"application/json": {
                    "schema": {"$ref": f"#/components/schemas/{request_schema}"}}}}
            if response_schema:
                success_code = "200" if action_method == "get" else "201"
                responses = extra_op.get("responses") if isinstance(extra_op.get("responses"), dict) else {}
                responses = {k: v for k, v in responses.items() if k in {"400", "401", "403", "409", "422", "503", "404"}}
                responses[success_code] = {"description": "Success", "content": {"application/json": {
                    "schema": {"$ref": f"#/components/schemas/{response_schema}"}}}}
                extra_op["responses"] = responses
            paths.setdefault(action_path, {})[action_method] = extra_op
    doc = {
        "openapi": "3.1.0",
        "info": {"title": str(domain.get("title") or "Domain"), "version": "0.1",
                 "x-status": "DRAFT", "x-domain": str(domain.get("id") or "")},
        "servers": [{"url": "/"}],
        "paths": paths,
        "components": {"schemas": schemas,
                       "securitySchemes": {"bearerAuth": {"type": "http", "scheme": "bearer"}}},
    }
    if any(e["permission"] or as_list(e["transaction"].get("permissions")) for e in endpoints):
        doc["security"] = [{"bearerAuth": []}]
    return json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n"



def pascal(value: str) -> str:
    parts = re.findall(r"[A-Za-z0-9]+", value)
    return "".join(part[:1].upper() + part[1:] for part in parts) or "Event"


def render_events(all_tx: list[dict], objects: dict) -> tuple[str, list[str]]:
    events = sorted({str(ev) for e in all_tx for ev in as_list(e["transaction"].get("events")) if str(ev)})
    lines: list[str] = []
    unresolved: list[str] = []
    for event in events:
        emitters = [e for e in all_tx if event in as_list(e["transaction"].get("events"))]
        object_ids = sorted({str(oid) for e in emitters for oid in as_list(e["transaction"].get("objects"))})
        fields = object_fields(objects, object_ids)
        name = pascal(event)
        if fields:
            lines.append(f"export interface {name}Payload {{")
            for field_name, field in fields.items():
                lines.append(f"  {field_name}: {ts_type(field.get('type'))};")
            lines.append("}")
        else:
            lines.append(f"export type {name}Payload = Record<string, unknown>;")
            unresolved.append(f"event {event}: payload fields are not declared")
        versions = [e["transaction"].get("event_version") for e in emitters
                    if isinstance(e["transaction"].get("event_version"), int)]
        if not versions:
            versions = [1]
            unresolved.append(f"event {event}: version is not declared; DRAFT uses 1")
        lines.append(f"export interface {name}Event {{")
        lines.append(f"  type: {json.dumps(event, ensure_ascii=False)};")
        lines.append(f"  version: {max(versions)};")
        lines.append("  key: string;")
        lines.append("  occurred_at: string;")
        lines.append(f"  payload: {name}Payload;")
        lines.append("}")
    if events:
        lines.append("export type DomainEvent = " + " | ".join(f"{pascal(e)}Event" for e in events) + ";")
    else:
        lines.append("export type DomainEvent = never;")
    lines.append("export const EVENT_UNRESOLVED: string[] = " +
                 json.dumps(sorted(set(unresolved)), ensure_ascii=False) + ";")
    return "\n".join(lines) + "\n", unresolved


def render_read_models(objs: list[dict], all_tx: list[dict]) -> tuple[str, list[str]]:
    rows, unresolved = [], []
    for obj in objs:
        oid = str(obj.get("object_id"))
        fields = [str(f.get("name")) for f in as_list(obj.get("fields")) if isinstance(f, dict) and f.get("name")]
        readbacks = [str(e["transaction"].get("readback")) for e in all_tx
                     if oid in as_list(e["transaction"].get("objects")) and e["transaction"].get("readback")]
        for name in as_list(obj.get("read_models")):
            row = {"read_model": str(name), "object_id": oid, "fields": fields,
                   "projection_source": f"MODEL/objects.json#{oid}",
                   "consistency": "UNRESOLVED",
                   "readback": readbacks[0] if readbacks else "",
                   "unresolved": []}
            if not fields:
                row["unresolved"].append("read model fields are not declared")
                unresolved.append(f"read model {name}: fields are not declared")
            if not readbacks:
                row["unresolved"].append("readback operation is not declared")
                unresolved.append(f"read model {name}: readback is not declared")
            unresolved.append(f"read model {name}: consistency level is not declared")
            rows.append(row)
    return json.dumps({"read_models": rows}, ensure_ascii=False, indent=2) + "\n", unresolved


def render_entities(objs: list[dict], all_tx: list[dict]) -> tuple[str, list[str]]:
    rows, unresolved = [], []
    for obj in objs:
        oid = str(obj.get("object_id"))
        fields = [f for f in as_list(obj.get("fields")) if isinstance(f, dict) and f.get("name")]
        names = [str(f.get("name")) for f in fields]
        primary = next((n for n in names if n in {"id", f"{oid}_id"}), names[0] if names else "")
        indexes = ([{"name": f"pk_{oid}", "fields": [primary], "unique": True}] if primary else [])
        if not primary:
            unresolved.append(f"entity {oid}: no primary field")
        constraints = []
        for field in fields:
            if field.get("constraints"):
                constraints.append({"field": field.get("name"), "constraints": field.get("constraints")})
        if not constraints:
            unresolved.append(f"entity {oid}: field constraints are not declared")
        boundaries = sorted({str(e["transaction_id"]) for e in all_tx
                             if oid in as_list(e["transaction"].get("objects"))})
        rows.append({"object_id": oid, "title": obj.get("title"), "authority": obj.get("authority"),
                     "fields": fields, "states": as_list(obj.get("states")),
                     "relations": as_list(obj.get("relations")), "indexes": indexes,
                     "unique": [primary] if primary else [],
                     "transaction_boundaries": boundaries,
                     "invariants": as_list(obj.get("invariants")), "constraints": constraints})
    return json.dumps({"entities": rows}, ensure_ascii=False, indent=2) + "\n", unresolved


def render_permissions(roles: list[dict], all_tx: list[dict]) -> tuple[str, list[str]]:
    role_ids = {str(r.get("role_id")) for r in roles if r.get("role_id")}
    role_by_id = {str(r.get("role_id")): r for r in roles if r.get("role_id")}
    actions: dict[str, dict] = {}
    unresolved: list[str] = []
    for e in all_tx:
        tx = e["transaction"]
        action = str(e.get("permission") or tx.get("command") or "")
        if not action or action in role_ids:
            continue
        declared = [str(p) for p in as_list(tx.get("permissions"))]
        allowed = sorted({p for p in declared if p in role_ids}
                         | {rid for rid, role in role_by_id.items() if action in as_list(role.get("can"))})
        overrides = tx.get("permission_conditions") if isinstance(tx.get("permission_conditions"), dict) else {}
        action_override = str(overrides.get(action) or overrides.get("*") or "").strip()
        conditions = []
        if action_override:
            conditions.append(action_override)
        else:
            for rid in allowed:
                scope = str(role_by_id[rid].get("scope") or "")
                scope_condition = str(role_by_id[rid].get("scope_condition") or "").strip()
                if scope_condition:
                    conditions.append(f"{scope_condition} (role {rid})")
                elif "own" in scope.lower():
                    conditions.append(f"actor owns the resource for role {rid}")
                else:
                    conditions.append(f"UNRESOLVED: role {rid} scope condition")
                    unresolved.append(f"permission {action}: role {rid} scope condition is not machine-readable")
        if allowed and not conditions:
            unresolved.append(f"permission {action}: no machine-readable condition")
        for p in declared:
            if p not in role_ids:
                unresolved.append(f"permission {action}: {p!r} is neither a role nor a declared condition")
        high_risk = tx.get("high_risk") if isinstance(tx.get("high_risk"), bool) else None
        if high_risk is None:
            unresolved.append(f"permission {action}: high_risk is not declared")
        actions[action] = {
            "allowed_roles": allowed,
            "conditions": sorted(set(conditions)),
            "high_risk": high_risk,
            "source_transaction": e["transaction_id"],
            "unresolved": [x for x in unresolved if action in x] or
                          (["high_risk is not declared"] if high_risk is None else []),
        }
    doc = {"roles": {rid: {"scope": role.get("scope"), "can": as_list(role.get("can")),
                           "cannot": as_list(role.get("cannot"))}
                     for rid, role in role_by_id.items()},
           "actions": actions}
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n", unresolved


def render_acceptance(gates: list[dict], endpoints: list[dict], internal: list[dict],
                      statements: dict) -> tuple[list[dict], list[str]]:
    cases, unresolved = [], []
    for gate in gates:
        if not gate.get("acceptance_id"):
            continue
        task_id = str(gate.get("task_id") or "")
        owned = [e for e in endpoints + internal if str(e.get("owner_task")) == task_id]
        statement_ids = sorted({str(x) for e in owned for x in e.get("source_statements") or []}
                               | {str(x) for x in as_list(gate.get("source_requirements"))
                                  + as_list(gate.get("source_statements"))})
        negatives = sorted({str(x) for e in owned for x in as_list(e["transaction"].get("failure_cases"))})
        readbacks = sorted({str(e["transaction"].get("readback")) for e in owned
                            if e["transaction"].get("readback")})
        positive = [str(gate.get("oracle") or gate.get("command") or "")]
        positive = [x for x in positive if x]
        case = {"case_id": str(gate.get("acceptance_id")), "task_id": task_id,
                "statement_ids": statement_ids, "positive": positive,
                "negative": negatives, "readback": readbacks, "test_owner": task_id}
        missing = []
        if not positive:
            missing.append("positive assertion is not declared")
        if not negatives:
            missing.append("negative cases are not declared in the transaction")
        if not readbacks:
            missing.append("readback is not declared in the transaction")
        if not statement_ids:
            missing.append("statement_ids are not derived from the endpoint")
        if missing:
            unresolved.extend(f"acceptance {case['case_id']}: {m}" for m in missing)
            continue
        cases.append(case)
    return cases, unresolved


def build(root: Path, mapping_path: Path, force: bool = False) -> tuple[dict | None, list[str]]:
    root = root.resolve()
    errors: list[str] = []
    for rel in ("EXECUTION", "CURRENT_SPEC"):
        base = root / rel
        if base.is_symlink():
            return None, [f"{rel}_ROOT_SYMLINK"]
        try:
            base.resolve().relative_to(root)
        except ValueError:
            return None, [f"{rel}_ROOT_OUTSIDE"]
    dom_root = root / DOMAINS
    if dom_root.is_symlink():
        return None, ["DOMAIN_ROOT_SYMLINK"]
    try:
        dom_root.resolve().relative_to(root)
    except ValueError:
        return None, ["DOMAIN_ROOT_OUTSIDE"]
    objects_doc = load(root / "MODEL/objects.json", {})
    tx_doc = load(root / "MODEL/transactions.json", {})
    if not isinstance(objects_doc, dict) or not isinstance(tx_doc, dict):
        return None, ["MODEL_OBJECTS_OR_TRANSACTIONS_MISSING"]
    objects = {}
    for o in as_list(objects_doc.get("objects")):
        if not isinstance(o, dict) or not o.get("object_id"):
            continue
        oid = str(o["object_id"])
        if oid in objects:
            return None, [f"MODEL_OBJECT_DUPLICATE: {oid}"]
        objects[oid] = o
    transactions = {}
    for t in as_list(tx_doc.get("transactions")):
        if not isinstance(t, dict) or not t.get("transaction_id"):
            continue
        txid = str(t["transaction_id"])
        if txid in transactions:
            return None, [f"MODEL_TRANSACTION_DUPLICATE: {txid}"]
        transactions[txid] = t
    plan = load(root / "ONEPACK_PLAN.json", {})
    if not isinstance(plan, dict):
        plan = load(root / "construction/effective-plan.json", {})
    plan = plan if isinstance(plan, dict) else {}
    compiler = plan.get("compiler") if isinstance(plan.get("compiler"), dict) else {}
    if plan.get("legacy") is not True and not compiler:
        return None, ["DOMAIN_PLAN_NOT_COMPILED: non-legacy plan has no compiler source digests"]
    if compiler:
        marker_bad = []
        if str(compiler.get("generated_by") or "") != "build_plan.py":
            marker_bad.append("generated_by")
        if str(compiler.get("scope") or "") != "PLAN_BINDING_ONLY":
            marker_bad.append("scope")
        if compiler.get("package_verify_required") is not True:
            marker_bad.append("package_verify_required")
        if not str(compiler.get("compiler_version") or ""):
            marker_bad.append("compiler_version")
        if marker_bad:
            return None, [f"DOMAIN_PLAN_COMPILER_INVALID: {marker_bad}"]
    prd_doc = prd_ledger(root)
    prd_meta = prd_doc.get("prd") if isinstance(prd_doc.get("prd"), dict) else {}
    prd_digest = str(prd_meta.get("digest") or prd_meta.get("sha256") or "")
    cognition_doc = load(root / "MODEL/COGNITION.json", {}) or {}
    # The plan digest is the semantic hardened projection, so build order
    # (build_plan -> build_domains -> build_onepack) does not stale the pack.
    plan_for_digest = copy.deepcopy(plan)
    if plan_for_digest.get("hardening") is not True and plan_for_digest.get("legacy") is not True:
        plan_for_digest["hardening"] = True
    try:
        package_hardening.harden(plan_for_digest, root, write=False)
    except Exception:
        pass
    effective = load(root / "construction/effective-plan.json", {}) or {}
    plan_digest = str((effective.get("plan_digest") if isinstance(effective, dict) else "")
                      or plan.get("plan_digest") or "")
    if not plan_digest and plan_for_digest:
        plan_digest = ("sha256:" + hashlib.sha256(
            json.dumps(plan_for_digest, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest())
    model_source_digest = str(compiler.get("model_source_digest")
                              or (cognition_doc.get("source_digest") if isinstance(cognition_doc, dict) else "")
                              or "")
    model_index_digest = str(compiler.get("model_index_digest")
                             or (cognition_doc.get("index_digest") if isinstance(cognition_doc, dict) else "")
                             or "")
    compiler_version = str(compiler.get("compiler_version") or "")
    tasks = {}
    for t in as_list(plan.get("tasks")):
        if not isinstance(t, dict) or not t.get("task_id"):
            continue
        tid = str(t["task_id"])
        if tid in tasks:
            return None, [f"PLAN_TASK_DUPLICATE: {tid}"]
        tasks[tid] = t
    statements = {str(s.get("statement_id")): s for s in as_list(prd_doc.get("statements"))
                  if isinstance(s, dict) and s.get("statement_id")}
    mapping = load(mapping_path, {})
    if not isinstance(mapping, dict):
        return None, [f"DOMAIN_MAPPING_MISSING: {mapping_path}"]
    domains = [d for d in as_list(mapping.get("domains")) if isinstance(d, dict)]
    if not domains:
        return None, ["DOMAIN_MAPPING_EMPTY"]
    non_domain_tasks = {str(x) for x in as_list(mapping.get("non_domain_tasks"))}
    non_domain_statements = {str(x) for x in as_list(mapping.get("non_domain_statements"))}
    exec_tasks = load(root / "EXECUTION/TASKS.json", {}) or {}
    system_task_ids = {str(t.get("task_id")) for t in as_list(exec_tasks.get("tasks"))
                       if isinstance(t, dict) and t.get("task_id")
                       and (str(t.get("verification_scope") or "").upper() == "SYSTEM"
                            or str(t.get("start_id") or "") == "START_SYSTEM_VERIFY")}
    for tid in sorted(non_domain_tasks):
        if tid not in tasks and tid not in system_task_ids:
            errors.append(f"NON_DOMAIN_TASK_UNKNOWN: {tid}")
    for sid in sorted(non_domain_statements):
        if sid not in statements:
            errors.append(f"NON_DOMAIN_STATEMENT_UNKNOWN: {sid}")

    ids = set()
    object_owner: dict[str, str] = {}
    task_owner: dict[str, str] = {}
    endpoint_tx: dict[str, str] = {}
    prepared = []
    for domain in domains:
        raw_id = str(domain.get("domain_id") or "")
        did = slug(raw_id)
        if raw_id in {".", ".."} or not re.match(r"^[a-z0-9][a-z0-9_.-]{0,63}$", did):
            errors.append(f"DOMAIN_ID_INVALID: {raw_id!r}")
        if did in ids:
            errors.append(f"DOMAIN_ID_DUPLICATE: {did}")
        ids.add(did)
        objs = [str(x) for x in as_list(domain.get("objects"))]
        owner_tasks = [str(x) for x in as_list(domain.get("owner_tasks"))]
        if not objs:
            errors.append(f"DOMAIN_OBJECTS_EMPTY: {did}")
        for oid in objs:
            if oid not in objects:
                errors.append(f"DOMAIN_UNKNOWN_OBJECT: {did}:{oid}")
            elif oid in object_owner:
                errors.append(f"DOMAIN_OBJECT_MULTI: {oid}:{object_owner[oid]},{did}")
            else:
                object_owner[oid] = did
        for tid in owner_tasks:
            if tid not in tasks:
                errors.append(f"DOMAIN_UNKNOWN_TASK: {did}:{tid}")
            elif tid in task_owner:
                errors.append(f"DOMAIN_TASK_MULTI: {tid}:{task_owner[tid]},{did}")
            elif tid in non_domain_tasks:
                errors.append(f"DOMAIN_TASK_CONFLICT: {tid}")
            else:
                task_owner[tid] = did
        if len(set(owner_tasks)) != len(owner_tasks):
            errors.append(f"DOMAIN_TASK_DUPLICATE: {did}")
        endpoints = []
        endpoint_keys = set()
        for raw in as_list(domain.get("endpoints")):
            if not isinstance(raw, dict):
                errors.append(f"DOMAIN_ENDPOINT_INVALID: {did}")
                continue
            txid = str(raw.get("transaction_id") or "")
            tx = transactions.get(txid)
            if not tx:
                errors.append(f"DOMAIN_UNKNOWN_TRANSACTION: {did}:{txid}")
                continue
            if txid in endpoint_tx:
                errors.append(f"DOMAIN_TRANSACTION_MULTI: {txid}:{endpoint_tx[txid]},{did}")
            endpoint_tx[txid] = did
            method = str(raw.get("method") or "post").lower()
            path = str(raw.get("path") or "")
            if not path.startswith("/"):
                errors.append(f"DOMAIN_ENDPOINT_PATH: {did}:{txid}:{path}")
            owner = str(raw.get("owner_task") or (owner_tasks[0] if owner_tasks else ""))
            if owner not in tasks or owner not in owner_tasks:
                errors.append(f"DOMAIN_ENDPOINT_TASK: {did}:{txid}:{owner}")
            src = [str(x) for x in as_list(raw.get("source_statements"))]
            if not src:
                src = sorted(str(s.get("statement_id")) for s in statements.values()
                             if str(s.get("task_id")) == owner)
            if not src:
                errors.append(f"DOMAIN_ENDPOINT_NO_SOURCE: {did}:{txid}")
            for sid in src:
                st = statements.get(sid)
                if not st:
                    errors.append(f"DOMAIN_ENDPOINT_UNKNOWN_STATEMENT: {did}:{txid}:{sid}")
                elif str(st.get("task_id")) != owner:
                    errors.append(f"DOMAIN_ENDPOINT_STATEMENT_OWNER: {did}:{txid}:{sid}:{st.get('task_id')}")
            obj = str(raw.get("business_object") or (as_list(tx.get("objects")) or [""])[0])
            if obj and obj not in objects:
                errors.append(f"DOMAIN_ENDPOINT_OBJECT: {did}:{txid}:{obj}")
            elif obj and obj not in objs:
                errors.append(f"DOMAIN_ENDPOINT_CROSS_DOMAIN_OBJECT: {did}:{txid}:{obj}")
            if method not in {"get", "post", "put", "patch", "delete"}:
                errors.append(f"DOMAIN_ENDPOINT_METHOD: {did}:{txid}:{method}")
            if not re.match(r"^/[A-Za-z0-9_{}./:-]*$", path):
                errors.append(f"DOMAIN_ENDPOINT_PATH_CHARS: {did}:{txid}:{path}")
            if not re.match(r"^[A-Za-z0-9_.:-]+$", str(raw.get("permission") or tx.get("command") or "")):
                errors.append(f"DOMAIN_PERMISSION_INVALID: {did}:{txid}")
            for perm in as_list(tx.get("permissions")):
                if not re.match(r"^[A-Za-z0-9_.:-]+$", str(perm)):
                    errors.append(f"DOMAIN_PERMISSION_INVALID: {did}:{txid}:{perm!r}")
            key = (method, path)
            if key in endpoint_keys:
                errors.append(f"DOMAIN_ENDPOINT_METHOD_PATH_DUPLICATE: {did}:{method}:{path}")
            endpoint_keys.add(key)
            endpoints.append({
                "transaction_id": txid, "transaction": tx, "method": method, "path": path,
                "owner_task": owner, "source_statements": src,
                "permission": str(raw.get("permission") or tx.get("command") or f"{did}.{txid}"),
                "write_authority": str(raw.get("write_authority") or did),
                "business_object": obj,
            })
        internal = []
        for raw in as_list(domain.get("internal_transactions")):
            txid = str(raw.get("transaction_id") if isinstance(raw, dict) else raw)
            tx = transactions.get(txid)
            if not tx:
                errors.append(f"DOMAIN_INTERNAL_UNKNOWN_TRANSACTION: {did}:{txid}")
                continue
            if txid in endpoint_tx:
                errors.append(f"DOMAIN_TRANSACTION_MULTI: {txid}:{endpoint_tx[txid]},{did}")
            endpoint_tx[txid] = did
            owner = str((raw.get("owner_task") if isinstance(raw, dict) else "") or (owner_tasks[0] if owner_tasks else ""))
            if owner not in owner_tasks:
                errors.append(f"DOMAIN_INTERNAL_TASK: {did}:{txid}:{owner}")
            src = [str(x) for x in as_list(raw.get("source_statements") if isinstance(raw, dict) else [])]
            if not src:
                src = sorted(str(s.get("statement_id")) for s in statements.values()
                             if str(s.get("task_id")) == owner)
            for sid in src:
                st = statements.get(sid)
                if not st or str(st.get("task_id")) != owner:
                    errors.append(f"DOMAIN_INTERNAL_STATEMENT: {did}:{txid}:{sid}")
            for perm in as_list(tx.get("permissions")):
                if not re.match(r"^[A-Za-z0-9_.:-]+$", str(perm)):
                    errors.append(f"DOMAIN_PERMISSION_INVALID: {did}:{txid}:{perm!r}")
            internal.append({"transaction_id": txid, "transaction": tx, "owner_task": owner,
                             "source_statements": src})
        prepared.append({"domain": domain, "id": did, "objects": objs,
                         "owner_tasks": owner_tasks, "endpoints": endpoints, "internal": internal})

    for oid in sorted(set(objects) - set(object_owner)):
        errors.append(f"DOMAIN_OBJECT_UNASSIGNED: {oid}")
    for txid in sorted(set(transactions) - set(endpoint_tx)):
        errors.append(f"DOMAIN_TRANSACTION_UNASSIGNED: {txid}")
    covered_all = {sid for item in prepared
                   for e in item["endpoints"] + (item.get("internal") or [])
                   for sid in e["source_statements"]}
    for tid in sorted(set(tasks) - set(task_owner) - non_domain_tasks):
        errors.append(f"DOMAIN_TASK_UNASSIGNED: {tid}")
    for sid, st in sorted(statements.items()):
        tid = str(st.get("task_id") or "")
        if tid not in tasks:
            errors.append(f"DOMAIN_STATEMENT_UNKNOWN_TASK: {sid}:{tid}")
        elif tid in task_owner and sid not in covered_all:
            errors.append(f"DOMAIN_STATEMENT_UNCOVERED: {tid}:{sid}")
        elif tid in non_domain_tasks and sid not in non_domain_statements:
            errors.append(f"DOMAIN_NON_DOMAIN_STATEMENT_UNDECLARED: {tid}:{sid}")
    if errors:
        return None, errors

    outputs: dict[str, str] = {}
    packs = []
    skipped: list[dict] = []
    ownership_facts: dict[str, dict] = {}
    registry_path = root / "CURRENT_SPEC/CONTRACT_REGISTRY.json"
    registry = load(registry_path, {})
    registry = registry if isinstance(registry, dict) else {}
    generated_paths = {f"{DOMAINS}/{item['id']}/" for item in prepared}
    registry["contracts"] = [c for c in as_list(registry.get("contracts"))
                             if not (isinstance(c, dict) and c.get("kind") == "DOMAIN_PACK"
                                     and str(c.get("path")) in generated_paths)]
    trace_path = root / "EXECUTION/TRACEABILITY.json"
    trace = load(trace_path, {})
    trace = trace if isinstance(trace, dict) else {}
    entries = [e for e in as_list(trace.get("entries")) if isinstance(e, dict)]
    ledger_path = root / "EXECUTION/DOMAIN_REVIEWS.json"
    ledger = load(ledger_path, {})
    ledger = ledger if isinstance(ledger, dict) else {}
    ledger_domains = [d for d in as_list(ledger.get("domains")) if isinstance(d, dict)]
    ledger_by_id = {str(d.get("domain_id")): d for d in ledger_domains}

    for item in prepared:
        did = item["id"]
        pack_rel = f"{DOMAINS}/{did}"
        pack_dir = root / pack_rel
        if pack_dir.is_symlink():
            return None, [f"DOMAIN_PACK_SYMLINK: {pack_rel}"]
        try:
            pack_dir.resolve().relative_to((root / DOMAINS).resolve())
        except ValueError:
            return None, [f"DOMAIN_PACK_OUTSIDE: {pack_rel}"]
        if pack_dir.is_dir() and not force:
            existing = sorted(p.name for p in pack_dir.iterdir()
                              if p.name.startswith(("REVIEW_", "RECHECK_", "BOUNDARY_")))
            if existing:
                # Preserve reviewed packs; finalize/repair runs must not fail
                # merely because a domain already has REVIEW_/RECHECK_ files.
                skipped.append({"domain": did, "path": pack_rel, "reason": "REVIEWS_EXIST",
                                "files": existing})
                generated_paths.discard(f"{pack_rel}/")
                continue
        objs = [objects[o] for o in item["objects"]]
        endpoints = item["endpoints"]
        covered = sorted({sid for e in endpoints for sid in e["source_statements"]}
                         | {sid for e in item.get("internal") or [] for sid in e["source_statements"]})
        title = str(item["domain"].get("title") or did)
        readme = [f"# {title}", "", f"> Generated DRAFT from MODEL/transactions.json; domain `{did}`.", ""]
        for obj in objs:
            readme.append(f"## {obj.get('object_id')}")
            readme.append(str(obj.get("responsibility") or ""))
            readme.append("")
        outputs[f"{pack_rel}/README.md"] = "\n".join(readme).rstrip() + "\n"
        gates = [g for g in as_list(plan.get("acceptance"))
                 if isinstance(g, dict) and str(g.get("task_id")) in set(item["owner_tasks"])
                 and not g.get("generated_by")]
        all_tx = endpoints + (item.get("internal") or [])
        cases, acceptance_unresolved = render_acceptance(gates, endpoints,
                                                         item.get("internal") or [], statements)
        acc = [f"# Acceptance — {title}", ""]
        for e in endpoints:
            acc.append(f"- `{e['transaction_id']}`: {e['transaction'].get('responsibility') or e['transaction_id']} "
                       f"(readback `{e['transaction'].get('readback')}`)")
        for gate in gates:
            if not str(gate.get("oracle") or "").strip() or not str(gate.get("command") or "").strip():
                errors.append(f"DOMAIN_ACCEPTANCE_ORACLE_MISSING: {did}:{gate.get('acceptance_id')}")
            acc.append(f"- `{gate.get('acceptance_id')}`: {gate.get('oracle') or gate.get('command')}")
        for case in cases:
            if case.get("unresolved"):
                acc.append(f"  - unresolved `{case['case_id']}`: {', '.join(case['unresolved'])}")
        outputs[f"{pack_rel}/acceptance.md"] = "\n".join(acc).rstrip() + "\n"
        outputs[f"{pack_rel}/acceptance.json"] = json.dumps({
            "schema_version": "1.0", "domain_id": did, "cases": cases},
            ensure_ascii=False, indent=2) + "\n"
        entities_text, entity_unresolved = render_entities(objs, all_tx)
        outputs[f"{pack_rel}/entities.json"] = entities_text
        read_text, read_unresolved = render_read_models(objs, all_tx)
        outputs[f"{pack_rel}/read_models.json"] = read_text
        events_text, event_unresolved = render_events(all_tx, objects)
        outputs[f"{pack_rel}/events.ts"] = events_text
        permissions_text, permission_unresolved = render_permissions(
            [r for r in as_list(load(root / "MODEL/roles.json", {}).get("roles")) if isinstance(r, dict)],
            all_tx)
        outputs[f"{pack_rel}/permissions.yaml"] = permissions_text
        openapi_text = render_openapi({"title": title, "id": did}, endpoints, objects)
        outputs[f"{pack_rel}/openapi.yaml"] = openapi_text
        openapi_doc = json.loads(openapi_text)
        unresolved_rows = []
        for issue in acceptance_unresolved + event_unresolved + read_unresolved + entity_unresolved + permission_unresolved:
            unresolved_rows.append({"path": pack_rel, "issue": issue})
        for path, operations in (openapi_doc.get("paths") or {}).items():
            for method, operation in operations.items():
                for issue in operation.get("x-unresolved") or []:
                    unresolved_rows.append({"path": f"{pack_rel}/openapi.yaml",
                                            "issue": f"{method.upper()} {path}: {issue}"})
        for name, schema in ((openapi_doc.get("components") or {}).get("schemas") or {}).items():
            for issue in schema.get("x-unresolved") or []:
                unresolved_rows.append({"path": f"{pack_rel}/openapi.yaml",
                                        "issue": f"schema {name}: {issue}"})
        files = []
        for rel in sorted(k for k in outputs if k.startswith(pack_rel + "/")):
            name = rel[len(pack_rel) + 1:]
            data = outputs[rel].encode("utf-8")
            files.append({"path": name, "sha256": sha_bytes(data), "bytes": len(data)})
        manifest = {
            "schema_version": "1.0", "domain_id": did, "status": "DRAFT",
            "authority": "generated", "files": files,
            "source_digest": prd_digest,
            "model_source_digest": model_source_digest,
            "model_index_digest": model_index_digest,
            "plan_digest": plan_digest,
            "compiler_version": compiler_version,
            "model_basis": "MODEL/objects.json#" + ",".join(sorted(str(o.get("object_id")) for o in objs)),
            "unresolved": unresolved_rows,
            "contract_depth": {
                "operations": len(endpoints),
                "events": len({str(ev) for e in all_tx for ev in as_list(e["transaction"].get("events"))}),
                "read_models": sum(len(as_list(o.get("read_models"))) for o in objs),
                "actions": len((json.loads(permissions_text).get("actions") or {})),
                "unresolved": len(unresolved_rows),
            },
            "tasks": [{"task_id": t} for t in item["owner_tasks"]],
            "review_status": {"status": "NOT_REVIEWED", "REVIEW_A": None, "REVIEW_B": None,
                              "reviewed": False, "builder_self_review": False, "residual_p1": 0,
                              "review_refs": []},
            "coverage": {"per_task": {
                t: sorted({sid for e in endpoints + (item.get("internal") or []) if e["owner_task"] == t
                           for sid in e["source_statements"]}
                          or {str(st.get("statement_id")) for st in statements.values()
                              if str(st.get("task_id")) == t})
                for t in item["owner_tasks"]}},
        }
        outputs[f"{pack_rel}/manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        packs.append({"path": pack_rel + "/", "owner_tasks": item["owner_tasks"],
                      "covered_statements": covered, "kind": "DOMAIN_PACK", "status": "DRAFT"})
        for tid in item["owner_tasks"]:
            entry = next((e for e in entries if str(e.get("task_id")) == tid), None)
            if entry is None:
                entry = {"task_id": tid, "contract_files": []}
                entries.append(entry)
            refs = [str(x) for x in as_list(entry.get("contract_files"))]
            pack_ref = pack_rel + "/"
            if pack_ref not in refs:
                refs.append(pack_ref)
            entry["contract_files"] = sorted(refs)
        ledger_by_id[did] = {"domain_id": did, "verdict": "NOT_REVIEWED",
                             "review_a": {"status": "NOT_REVIEWED", "p1_residual": 0},
                             "review_b": {"status": "NOT_REVIEWED", "p1_residual": 0}}
        case_ids = [str(c.get("case_id")) for c in cases if c.get("case_id")]
        authorities = {str(e.get("write_authority") or did)
                       for e in endpoints + (item.get("internal") or [])}
        for authority in sorted(authorities or {did}):
            fact = ownership_facts.get(authority)
            if fact is None:
                ownership_facts[authority] = {
                    "fact_id": authority,
                    "description": f"Write authority for domain {did}.",
                    "authority_domain": did,
                    "write_authority": [did],
                    "projections": [],
                    "consumers": [],
                    "conformance_cases": case_ids,
                    "invariants": [],
                    "status": "ACTIVE" if case_ids else "MIGRATION_PENDING",
                }
            else:
                fact["conformance_cases"] = sorted(set(fact["conformance_cases"]) | set(case_ids))
                if case_ids:
                    fact["status"] = "ACTIVE"
    ownership_doc = load(root / "EXECUTION/OWNERSHIP.json", {})
    ownership_doc = ownership_doc if isinstance(ownership_doc, dict) else {}
    facts = [f for f in as_list(ownership_doc.get("facts")) if isinstance(f, dict)]
    fact_by_id = {str(f.get("fact_id")): f for f in facts}
    for fid, generated in ownership_facts.items():
        existing = fact_by_id.get(fid)
        if isinstance(existing, dict):
            for key, value in generated.items():
                existing.setdefault(key, value)
        else:
            facts.append(generated)
            fact_by_id[fid] = generated
    ownership_doc["schema_version"] = str(ownership_doc.get("schema_version") or "1.0")
    ownership_doc["facts"] = facts
    outputs["EXECUTION/OWNERSHIP.json"] = json.dumps(
        ownership_doc, ensure_ascii=False, indent=2) + "\n"
    registry["contracts"].extend(packs)
    trace["entries"] = sorted(entries, key=lambda e: str(e.get("task_id")))
    ledger["gate_result"] = "NOT_REVIEWED"
    ledger["domains"] = sorted(ledger_by_id.values(), key=lambda d: str(d.get("domain_id")))
    outputs["CURRENT_SPEC/CONTRACT_REGISTRY.json"] = json.dumps(registry, ensure_ascii=False, indent=2) + "\n"
    outputs["EXECUTION/TRACEABILITY.json"] = json.dumps(trace, ensure_ascii=False, indent=2) + "\n"
    outputs["EXECUTION/DOMAIN_REVIEWS.json"] = json.dumps(ledger, ensure_ascii=False, indent=2) + "\n"
    if errors:
        return None, errors
    return {"outputs": outputs, "domains": [p["path"] for p in packs],
            "skipped": skipped}, []


def write_transactional(root: Path, outputs: dict[str, str]) -> None:
    snapshot = {}
    try:
        for rel, text in outputs.items():
            path = path_safety.contained_target(root, root / rel)
            snapshot[rel] = path.read_bytes() if path.is_file() else None
            atomic_write(path, text)
    except Exception:
        for rel, data in snapshot.items():
            path = root / rel
            if data is None:
                if path.is_file():
                    path.unlink()
            else:
                handle, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
                with os.fdopen(handle, "wb") as fh:
                    fh.write(data)
                os.replace(tmp, path)
        raise


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--mapping", default="construction/DOMAIN_MAPPING.json")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.check and args.write:
        print(json.dumps({"result": "FAIL", "error": "CHECK_WRITE_CONFLICT"}, indent=2))
        return 1
    root = Path(args.root).resolve()
    mapping = Path(args.mapping)
    if not mapping.is_absolute():
        mapping = root / mapping
    result, errors = build(root, mapping, args.force)
    if errors and args.check and all("DOMAIN_PACK_REVIEWS_EXIST" in e for e in errors):
        print(json.dumps({"result": "STALE", "reason": "reviewed packs require --force to regenerate",
                          "errors": errors}, ensure_ascii=False, indent=2))
        return 1
    if errors:
        print(json.dumps({"result": "FAIL", "error": "DOMAIN_COMPILE_FAILED", "errors": errors[:80]},
                         ensure_ascii=False, indent=2))
        return 1
    if args.check:
        bad = []
        for rel, text in result["outputs"].items():
            path = root / rel
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                bad.append(rel)
        print(json.dumps({"result": "ALIGNED" if not bad else "STALE", "stale": bad[:20],
                          "domains": result["domains"]}, ensure_ascii=False, indent=2))
        return 0 if not bad else 1
    if args.write:
        try:
            write_transactional(root, result["outputs"])
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"result": "FAIL", "error": "DOMAIN_WRITE_FAILED",
                              "detail": str(exc)}, ensure_ascii=False, indent=2))
            return 1
    print(json.dumps({"result": "WRITTEN" if args.write else "PREVIEW",
                      "domains": result["domains"]}, ensure_ascii=False, indent=2))
    return 0


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "MODEL").mkdir()
        (root / "EXECUTION").mkdir()
        (root / "construction").mkdir()
        (root / "MODEL/objects.json").write_text(json.dumps({"objects": [
            {"object_id": "order", "title": "Order", "authority": "orders",
             "responsibility": "Own the order", "relations": ["payment"],
             "fields": [{"name": "id", "type": "string"}], "states": ["DRAFT", "PAID"],
             "commands": ["order.confirm"], "events": ["order.confirmed"],
             "read_models": ["OrderView"], "consumers": ["payment"], "invariants": ["one owner"]},
            {"object_id": "payment", "title": "Payment", "authority": "payments",
             "responsibility": "Own funds", "relations": ["order"],
             "fields": [{"name": "id", "type": "string"}], "states": ["CAPTURED"],
             "commands": ["payment.capture"], "events": ["payment.captured"],
             "read_models": ["PaymentView"], "consumers": ["order"], "invariants": ["once"]}]}), encoding="utf-8")
        (root / "MODEL/transactions.json").write_text(json.dumps({"transactions": [
            {"transaction_id": "capture", "title": "Capture", "responsibility": "Capture once",
             "objects": ["order", "payment"], "command": "order.confirm", "readback": "order.get",
             "idempotency": "required", "states_before": ["DRAFT"], "states_after": ["PAID"],
             "events": ["order.confirmed"], "permissions": ["consumer"],
             "failure_cases": ["duplicate"]}]}), encoding="utf-8")
        (root / "MODEL/roles.json").write_text(json.dumps({"roles": [
            {"role_id": "consumer", "title": "Consumer", "scope": "own orders",
             "can": ["order.capture"], "cannot": ["refund"]}]}), encoding="utf-8")
        (root / "EXECUTION/PRD_INDEX.json").write_text(json.dumps({
            "prd": {"path": "docs/prd/PRD.md", "digest": "sha256:" + "a" * 64,
                    "sha256": "sha256:" + "a" * 64, "lines": 1},
            "statements": [{"statement_id": "REQ-1", "class": "MUST", "task_id": "T00",
                            "source_locator": "PRD#L1"}]}), encoding="utf-8")
        (root / "ONEPACK_PLAN.json").write_text(json.dumps({
            "tasks": [{"task_id": "T00", "write_paths": ["src/orders/"],
                       "test_paths": ["tests/orders.spec.ts"]}],
            "acceptance": [{"acceptance_id": "A-T00-1", "task_id": "T00",
                            "layer": "TASK_FOCUSED", "command": "pytest tests/orders.spec.ts",
                            "oracle": "capture once and read PAID"}],
            "compiler": {"generated_by": "build_plan.py", "scope": "PLAN_BINDING_ONLY",
                         "package_verify_required": True, "compiler_version": "1.0",
                         "prd_source_sha256": "sha256:" + "a" * 64,
                         "prd_index_sha256": "sha256:" + "b" * 64,
                         "mapping_digest": "sha256:" + "c" * 64,
                         "model_index_digest": "sha256:" + "d" * 64,
                         "model_source_digest": "sha256:" + "e" * 64}}), encoding="utf-8")
        mapping = root / "construction/DOMAIN_MAPPING.json"
        mapping.write_text(json.dumps({"domains": [{
            "domain_id": "orders", "title": "Orders", "objects": ["order", "payment"],
            "owner_tasks": ["T00"],
            "endpoints": [{"transaction_id": "capture", "method": "post",
                           "path": "/orders/{id}/capture", "owner_task": "T00",
                           "permission": "order.capture", "source_statements": ["REQ-1"]}],
        }]}), encoding="utf-8")
        result, errors = build(root, mapping)
        assert not errors, errors
        assert "CURRENT_SPEC/domains/orders/openapi.yaml" in result["outputs"]
        oa = json.loads(result["outputs"]["CURRENT_SPEC/domains/orders/openapi.yaml"])
        op = oa["paths"]["/orders/{id}/capture"]["post"]
        assert op["x-owner-task"] == "T00"
        assert op["parameters"][0]["name"] == "id"
        assert "requestBody" in op and "409" in op["responses"] and "components" in oa
        assert "schemas" in oa["components"] and "orderRead" in oa["components"]["schemas"]
        assert "payload" in result["outputs"]["CURRENT_SPEC/domains/orders/events.ts"]
        rm = json.loads(result["outputs"]["CURRENT_SPEC/domains/orders/read_models.json"])["read_models"][0]
        assert rm["fields"] and rm["projection_source"].startswith("MODEL/objects.json#")
        ent = json.loads(result["outputs"]["CURRENT_SPEC/domains/orders/entities.json"])["entities"][0]
        assert ent["relations"] and ent["indexes"] and ent["transaction_boundaries"]
        perms = json.loads(result["outputs"]["CURRENT_SPEC/domains/orders/permissions.yaml"])
        assert "consumer" in perms["actions"]["order.capture"]["allowed_roles"]
        acc = json.loads(result["outputs"]["CURRENT_SPEC/domains/orders/acceptance.json"])["cases"][0]
        assert acc["negative"] and acc["readback"] and acc["statement_ids"] == ["REQ-1"]
        man = json.loads(result["outputs"]["CURRENT_SPEC/domains/orders/manifest.json"])
        assert man["source_digest"].startswith("sha256:") and "unresolved" in man
        for rel, text in result["outputs"].items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        again, errors = build(root, mapping)
        assert not errors and again["outputs"] == result["outputs"]
        plan_doc = json.loads((root / "ONEPACK_PLAN.json").read_text())
        plan_doc["acceptance"] = [{"acceptance_id": "A-EMPTY", "task_id": "T00",
                                   "command": "test", "oracle": "",
                                   "required_artifacts": ["junit"]}]
        (root / "ONEPACK_PLAN.json").write_text(json.dumps(plan_doc))
        _result, errors = build(root, mapping, force=True)
        assert any("DOMAIN_ACCEPTANCE_ORACLE_MISSING" in e for e in errors)
        plan_doc.pop("acceptance")
        (root / "ONEPACK_PLAN.json").write_text(json.dumps(plan_doc))
        bad = json.loads(mapping.read_text()); bad["domains"][0]["objects"] = ["ghost"]
        mapping.write_text(json.dumps(bad), encoding="utf-8")
        _result, errors = build(root, mapping, force=True)
        assert any("DOMAIN_UNKNOWN_OBJECT" in e for e in errors)
        bad = json.loads(mapping.read_text())
        bad["domains"][0]["domain_id"] = ".."
        bad["domains"][0]["objects"] = ["order", "payment"]
        mapping.write_text(json.dumps(bad), encoding="utf-8")
        _result, errors = build(root, mapping, force=True)
        assert any("DOMAIN_ID_INVALID" in e for e in errors)
        bad = json.loads(mapping.read_text()); bad["domains"][0]["domain_id"] = "orders"
        bad["domains"][0]["endpoints"].append(dict(bad["domains"][0]["endpoints"][0],
                                                   transaction_id="capture"))
        mapping.write_text(json.dumps(bad), encoding="utf-8")
        _result, errors = build(root, mapping, force=True)
        assert any("DOMAIN_ENDPOINT_METHOD_PATH_DUPLICATE" in e for e in errors)
        # internal transaction + trace trailing slash
        bad = json.loads(mapping.read_text())
        bad["domains"][0].pop("endpoints")
        bad["domains"][0]["internal_transactions"] = [{"transaction_id": "capture", "owner_task": "T00"}]
        mapping.write_text(json.dumps(bad), encoding="utf-8")
        result, errors = build(root, mapping, force=True)
        assert not errors, errors
        trace = json.loads(result["outputs"]["EXECUTION/TRACEABILITY.json"])
        assert trace["entries"][0]["contract_files"] == ["CURRENT_SPEC/domains/orders/"]
    print("BUILD_DOMAINS SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
