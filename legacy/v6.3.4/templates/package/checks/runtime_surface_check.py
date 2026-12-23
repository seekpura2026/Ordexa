#!/usr/bin/env python3
"""Validate the live HTTP/API route surface from a project-provided command.

The command must inspect the actual running process. The skill never imports
the project app or treats a static schema as live evidence. The command emits:

  {"identity": {"build_commit": "...", "run_id": "...", "instance_id": "..."},
   "routes": [{"path": "/api/x", "methods": ["GET"]}],
   "openapi": {...}}                    # optional; or use openapi_path

Contract: EXECUTION/RUNTIME_SURFACE.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

CONTRACT = "EXECUTION/RUNTIME_SURFACE.json"
METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        raise ValueError(f"invalid JSON {path}: {exc}") from exc


def route_set(doc: dict, label: str) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    paths = doc.get("paths") if isinstance(doc, dict) else None
    if not isinstance(paths, dict):
        raise ValueError(f"{label} has no paths object")
    for path, methods in paths.items():
        if not isinstance(path, str) or not path.startswith("/"):
            raise ValueError(f"{label} invalid path {path!r}")
        if not isinstance(methods, dict):
            raise ValueError(f"{label} invalid methods for {path}")
        for method in methods:
            m = str(method).upper()
            if m not in METHODS:
                raise ValueError(f"{label} invalid method {method!r} for {path}")
            out.add((path, m))
    return out


def allowed_set(contract: dict) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for item in contract.get("allowed_non_business") or []:
        if not isinstance(item, dict):
            raise ValueError("allowed_non_business must contain objects")
        path = item.get("path")
        methods = item.get("methods")
        if not isinstance(path, str) or not path.startswith("/") or not isinstance(methods, list) or not methods:
            raise ValueError("invalid allowed_non_business entry")
        for method in methods:
            m = str(method).upper()
            if m not in METHODS:
                raise ValueError(f"invalid allowed method {method!r}")
            out.add((path, m))
    return out


def live_routes(payload: dict) -> set[tuple[str, str]]:
    routes = payload.get("routes")
    if not isinstance(routes, list) or not routes:
        raise ValueError("inventory has no routes")
    out: set[tuple[str, str]] = set()
    for item in routes:
        if not isinstance(item, dict):
            raise ValueError("route entry must be an object")
        path = item.get("path")
        methods = item.get("methods")
        if not isinstance(path, str) or not path.startswith("/"):
            raise ValueError(f"invalid route path {path!r}")
        if not isinstance(methods, list) or not methods:
            raise ValueError(f"route {path} has no methods")
        for method in methods:
            m = str(method).upper()
            if m not in METHODS:
                raise ValueError(f"invalid route method {method!r}")
            key = (path, m)
            if key in out:
                raise ValueError(f"duplicate route {m} {path}")
            out.add(key)
    return out


def verify(root: Path, commit: str = "", run_id: str = "",
           run_command: bool = True) -> list[str]:
    root = Path(root)
    contract_path = root / CONTRACT
    if not contract_path.is_file():
        return [f"{CONTRACT} missing"]
    try:
        contract = load(contract_path)
    except ValueError as exc:
        return [str(exc)]
    if contract.get("applicability") == "NOT_APPLICABLE":
        if not str(contract.get("reason") or "").strip():
            return ["NOT_APPLICABLE requires a factual reason"]
        return []
    if contract.get("applicability") != "REQUIRED":
        return ["applicability must be REQUIRED or NOT_APPLICABLE"]
    command = contract.get("inventory_command")
    if not isinstance(command, list) or not command or not all(isinstance(x, str) and x for x in command):
        return ["inventory_command must be a non-empty string list"]
    if not run_command:
        return ["RUNTIME_SURFACE_LIVE_CHECK_REQUIRES_OPT_IN: pass --run-live-checks "
                "to execute the package-declared inventory command"]
    try:
        proc = subprocess.run(command, cwd=root, text=True, capture_output=True,
                              timeout=int(contract.get("timeout_seconds") or 30))
    except (OSError, subprocess.SubprocessError) as exc:
        return [f"inventory command failed: {exc}"]
    if proc.returncode != 0:
        return [f"inventory command exit {proc.returncode}: {proc.stderr[-1000:]}"]
    try:
        payload = json.loads(proc.stdout)
    except Exception as exc:
        return [f"inventory output is not JSON: {exc}"]
    if not isinstance(payload, dict):
        return ["inventory output must be an object"]
    identity = payload.get("identity") if isinstance(payload.get("identity"), dict) else {}
    expected = {"commit": commit, "run_id": run_id}
    for field in contract.get("identity_fields") or []:
        if not str(identity.get(field) or "").strip():
            return [f"identity missing {field}"]
    if commit and str(identity.get("build_commit") or "") != commit:
        return ["inventory build_commit differs from current commit"]
    if run_id and str(identity.get("run_id") or "") != run_id:
        return ["inventory run_id differs from current run"]
    try:
        live = live_routes(payload)
        allowed = allowed_set(contract)
    except ValueError as exc:
        return [str(exc)]
    business = live - allowed
    declared = contract.get("declared_routes")
    if declared is not None:
        try:
            declared_set = {(str(p), str(m).upper()) for p, m in
                            ((row.get("path"), method) for row in declared for method in row.get("methods", []))}
        except Exception:
            return ["declared_routes invalid"]
        if declared_set != business:
            return ["live business routes differ from declared_routes"]
    openapi = payload.get("openapi")
    if openapi is None and contract.get("openapi_path"):
        try:
            openapi = load(root / str(contract["openapi_path"]))
        except (OSError, ValueError) as exc:
            return [str(exc)]
    if openapi is not None:
        try:
            schema = route_set(openapi, "openapi")
        except ValueError as exc:
            return [str(exc)]
        schema_business = schema - allowed
        if schema_business != business:
            return ["OpenAPI and live business routes differ"]
    elif declared is None:
        return ["REQUIRED runtime surface needs openapi_path or declared_routes"]
    return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["verify"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--commit", default="")
    ap.add_argument("--run-id", default="")
    args = ap.parse_args()
    errors = verify(Path(args.root), args.commit, args.run_id)
    print(json.dumps({"result": "PASS" if not errors else "FAIL", "errors": errors}, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
