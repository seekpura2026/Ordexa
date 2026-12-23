#!/usr/bin/env python3
"""Deterministic execution-mode router and checker.

The Agent must not choose a mode by feel. This tool turns project facts into
EXECUTION/MODE.json, or returns REJECTED/AMBIGUOUS with reasons. It is a
static, execution-layer check; it does not run the product.

Usage:
  python3 -I checks/mode_route.py route --request facts.json --write --root .
  python3 -I checks/mode_route.py check --root .
  python3 -I checks/mode_route.py --self-test
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import tempfile
from pathlib import Path

RIGOR_MODES = {"START_GATED", "SINGLE_MAINLINE"}
PACKAGE_MODES = {"IN_PACKAGE", "MOTHER_PACKAGE"}
PROFILES = {"DEMO", "DELIVERY", "REGULATED"}
REVIEW_MODES = {"INDEPENDENT_AGENT", "HUMAN", "CI"}
PRODUCT_DIRS = ("apps", "packages", "src")
MAX_SINGLE_MAINLINE_TASKS = 80


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def as_bool(facts: dict, key: str) -> bool:
    value = facts.get(key, False)
    return value is True


def as_int(facts: dict, key: str) -> int:
    value = facts.get(key, 0)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{key} must be a non-negative integer")
    return value


def route(facts: dict) -> dict:
    """Return a routing result. Never invent a fast mode without evidence."""
    if not isinstance(facts, dict):
        return {"kind": "MODE_ROUTE", "result": "REJECTED",
                "reasons": ["request must be a JSON object"], "mode": None}
    try:
        builder_count = as_int(facts, "builder_count")
        team_count = as_int(facts, "team_count")
        task_count = as_int(facts, "task_count")
    except ValueError as exc:
        return {"kind": "MODE_ROUTE", "result": "REJECTED", "reasons": [str(exc)], "mode": None}
    user_intent = str(facts.get("user_intent") or "").strip().lower()
    regulated = as_bool(facts, "regulated")
    external_audit = as_bool(facts, "external_audit")
    multi_instance = as_bool(facts, "multi_instance")
    ci_available = as_bool(facts, "ci_available")
    delivery_claim = as_bool(facts, "delivery_claim")
    demo_only = as_bool(facts, "demo_only") or user_intent in {"demo", "prototype", "pilot"}
    requested_rigor = facts.get("requested_rigor_mode")
    requested_package = facts.get("requested_package_mode")
    requested_profile = facts.get("requested_profile")
    confirmation = facts.get("user_confirmation") if isinstance(facts.get("user_confirmation"), dict) else {}
    confirmed = confirmation.get("confirmed") is True and bool(str(confirmation.get("ref") or "").strip())
    reasons: list[str] = []
    defaulted = False

    if requested_rigor is not None and requested_rigor not in RIGOR_MODES:
        reasons.append(f"requested_rigor_mode must be one of {sorted(RIGOR_MODES)}")
    if requested_package is not None and requested_package not in PACKAGE_MODES:
        reasons.append(f"requested_package_mode must be one of {sorted(PACKAGE_MODES)}")
    if requested_profile is not None and requested_profile not in PROFILES:
        reasons.append(f"requested_profile must be one of {sorted(PROFILES)}")
    if reasons:
        return {"kind": "MODE_ROUTE", "result": "REJECTED", "reasons": reasons, "mode": None}

    if requested_rigor == "SINGLE_MAINLINE":
        if builder_count > 1 or team_count > 1:
            reasons.append("SINGLE_MAINLINE requires builder_count<=1 and team_count<=1")
        if regulated or external_audit:
            reasons.append("SINGLE_MAINLINE is not allowed for regulated/external-audit delivery")
        if delivery_claim and not ci_available:
            reasons.append("SINGLE_MAINLINE with delivery_claim requires a trusted CI review receipt")
        if reasons:
            return {"kind": "MODE_ROUTE", "result": "REJECTED", "reasons": reasons, "mode": None}
        rigor = "SINGLE_MAINLINE"
    elif requested_rigor == "START_GATED":
        rigor = "START_GATED"
    elif demo_only and not delivery_claim:
        rigor = "SINGLE_MAINLINE"
    elif regulated:
        rigor = "START_GATED"
    elif delivery_claim or user_intent in {"delivery", "production", "regulated"}:
        rigor = "START_GATED"
    elif builder_count <= 1 and team_count <= 1 and not multi_instance and not external_audit and task_count <= 40:
        rigor = "SINGLE_MAINLINE"
    else:
        rigor = "START_GATED"
        defaulted = True

    package_mode = requested_package or ("MOTHER_PACKAGE" if multi_instance else "IN_PACKAGE")
    if requested_profile:
        profile = requested_profile
    elif regulated:
        profile = "REGULATED"
    elif demo_only and not delivery_claim:
        profile = "DEMO"
    else:
        profile = "DELIVERY"
    if profile == "DEMO" and delivery_claim:
        reasons.append("DEMO profile cannot carry a delivery_claim")
    if profile == "REGULATED" and not (regulated or external_audit):
        reasons.append("REGULATED profile requires regulated or external_audit fact")
    if reasons:
        return {"kind": "MODE_ROUTE", "result": "REJECTED", "reasons": reasons, "mode": None}

    needs_confirmation = rigor == "SINGLE_MAINLINE" and (task_count > MAX_SINGLE_MAINLINE_TASKS or delivery_claim)
    if needs_confirmation and not confirmed:
        return {"kind": "MODE_ROUTE", "result": "AMBIGUOUS",
                "reasons": ["SINGLE_MAINLINE needs explicit user confirmation for this scope/delivery claim"],
                "mode": None}
    if rigor == "SINGLE_MAINLINE" and delivery_claim and not ci_available:
        return {"kind": "MODE_ROUTE", "result": "REJECTED",
                "reasons": ["SINGLE_MAINLINE delivery requires ci_available=true"],
                "mode": None}

    mode = {
        "schema_version": "1.0",
        "rigor_mode": rigor,
        "package_mode": package_mode,
        "profile": profile,
        "decision_basis": {**facts, "defaulted": defaulted},
        "evidence": list(facts.get("evidence") or []),
        "user_confirmation": {
            "required": bool(needs_confirmation),
            "confirmed": bool(confirmed),
            "ref": confirmation.get("ref") if confirmed else None,
        },
        "allowed_transitions": (["SINGLE_MAINLINE->START_GATED"]
                                if rigor == "SINGLE_MAINLINE" else []),
        "locked_at": now(),
        "review": facts.get("review") if isinstance(facts.get("review"), dict) else None,
    }
    return {"kind": "MODE_ROUTE", "result": "DEFAULT_STRICT" if defaulted else "ROUTED",
            "reasons": [], "mode": mode}


def check_mode(root: Path) -> list[str]:
    path = root / "EXECUTION/MODE.json"
    if not path.is_file():
        return ["EXECUTION/MODE.json missing"]
    try:
        mode = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [f"EXECUTION/MODE.json invalid JSON: {exc}"]
    if not isinstance(mode, dict):
        return ["EXECUTION/MODE.json must be a JSON object"]
    errors: list[str] = []
    rigor = mode.get("rigor_mode")
    package_mode = mode.get("package_mode")
    profile = mode.get("profile")
    if rigor not in RIGOR_MODES:
        errors.append(f"invalid rigor_mode: {rigor!r}")
    if package_mode not in PACKAGE_MODES:
        errors.append(f"invalid package_mode: {package_mode!r}")
    if profile not in PROFILES:
        errors.append(f"invalid profile: {profile!r}")
    basis = mode.get("decision_basis")
    if not isinstance(basis, dict):
        errors.append("decision_basis must be an object")
        basis = {}
    if not isinstance(mode.get("locked_at"), str) or not mode["locked_at"].strip():
        errors.append("locked_at missing")
    confirmation = mode.get("user_confirmation") if isinstance(mode.get("user_confirmation"), dict) else {}
    if confirmation.get("required") is True:
        if confirmation.get("confirmed") is not True or not str(confirmation.get("ref") or "").strip():
            errors.append("required user_confirmation is not confirmed with a ref")
    if rigor == "SINGLE_MAINLINE" and basis.get("defaulted") is True:
        errors.append("defaulted mode cannot be SINGLE_MAINLINE")
    if profile == "DEMO":
        release = root / "EXECUTION/RELEASE.json"
        if release.is_file():
            try:
                doc = json.loads(release.read_text(encoding="utf-8"))
                if str(doc.get("status") or "").upper() in {"RELEASED", "DELIVERED", "PRODUCTION"}:
                    errors.append("DEMO profile cannot have a released/delivered RELEASE.json")
            except Exception:
                errors.append("EXECUTION/RELEASE.json is unreadable under DEMO profile")
        status = root / "PACKAGE_STATUS.json"
        if status.is_file():
            try:
                doc = json.loads(status.read_text(encoding="utf-8"))
                text = json.dumps(doc, ensure_ascii=False).upper()
                if "DELIVERED" in text or "RELEASED" in text:
                    errors.append("DEMO profile cannot claim delivered/released in PACKAGE_STATUS.json")
            except Exception:
                errors.append("PACKAGE_STATUS.json is unreadable under DEMO profile")
    if package_mode == "MOTHER_PACKAGE":
        for name in PRODUCT_DIRS:
            d = root / name
            if not d.is_dir():
                continue
            for p in d.rglob("*"):
                if p.is_file() and p.name.lower() != "readme.md":
                    errors.append(f"MOTHER_PACKAGE contains product code: {p.relative_to(root)}")
                    break
    if profile == "REGULATED":
        review = mode.get("review") if isinstance(mode.get("review"), dict) else {}
        ci = mode.get("ci_review") if isinstance(mode.get("ci_review"), dict) else {}
        independent = (review.get("decision") == "APPROVE"
                       and review.get("review_mode") in REVIEW_MODES
                       and str(review.get("reviewer") or "").strip()
                       and str(review.get("finding") or "").strip())
        receipt = bool(str(ci.get("receipt") or "").strip()) and bool(str(ci.get("issuer") or "").strip())
        if not independent and not receipt:
            errors.append("REGULATED profile needs an independent review or CI review receipt")
    if rigor == "START_GATED":
        starts = root / "EXECUTION/STARTS.json"
        if not starts.is_file():
            errors.append("START_GATED requires EXECUTION/STARTS.json")
    if rigor == "SINGLE_MAINLINE":
        starts = root / "EXECUTION/STARTS.json"
        if starts.is_file():
            try:
                doc = json.loads(starts.read_text(encoding="utf-8"))
                rows = doc.get("starts") if isinstance(doc, dict) else doc
                if isinstance(rows, list):
                    active = [x for x in rows if isinstance(x, dict)
                              and str(x.get("status") or "").upper() in {"IN_PROGRESS", "ACTIVE", "READY"}]
                    if len(active) > 1:
                        errors.append(f"SINGLE_MAINLINE has {len(active)} active STARTS; only one is allowed")
            except Exception:
                errors.append("EXECUTION/STARTS.json is unreadable under SINGLE_MAINLINE")
    return errors


def self_test() -> int:
    checks = 0

    def expect(label, result, want):
        nonlocal checks
        checks += 1
        if result.get("result") != want:
            print("SELF_TEST FAIL", label, json.dumps(result, ensure_ascii=False))
            return False
        return True

    ok = True
    ok &= expect("default strict", route({"builder_count": 3, "team_count": 2, "task_count": 120}),
                 "DEFAULT_STRICT")
    ok &= expect("demo single", route({"user_intent": "demo", "builder_count": 1, "team_count": 1, "task_count": 12}),
                 "ROUTED")
    ok &= expect("single delivery no ci",
                 route({"requested_rigor_mode": "SINGLE_MAINLINE", "builder_count": 1, "team_count": 1,
                        "task_count": 12, "delivery_claim": True, "ci_available": False}),
                 "REJECTED")
    ok &= expect("single large needs confirmation",
                 route({"requested_rigor_mode": "SINGLE_MAINLINE", "builder_count": 1, "team_count": 1,
                        "task_count": 90}),
                 "AMBIGUOUS")
    ok &= expect("regulated conflict",
                 route({"requested_rigor_mode": "SINGLE_MAINLINE", "regulated": True,
                        "builder_count": 1, "team_count": 1, "task_count": 10}),
                 "REJECTED")
    if not ok:
        return 1

    with tempfile.TemporaryDirectory(prefix="mode-route-") as td:
        root = Path(td)
        (root / "EXECUTION").mkdir()
        (root / "EXECUTION/STARTS.json").write_text(json.dumps({"starts": [{"start_id": "S1", "status": "PLANNED"}]}), encoding="utf-8")
        good = route({"builder_count": 3, "team_count": 2, "task_count": 100})["mode"]
        (root / "EXECUTION/MODE.json").write_text(json.dumps(good), encoding="utf-8")
        if check_mode(root):
            print("SELF_TEST FAIL valid mode", check_mode(root))
            return 1
        checks += 1
        (root / "EXECUTION/RELEASE.json").write_text(json.dumps({"status": "RELEASED"}), encoding="utf-8")
        demo = dict(good, profile="DEMO")
        (root / "EXECUTION/MODE.json").write_text(json.dumps(demo), encoding="utf-8")
        if not check_mode(root):
            print("SELF_TEST FAIL demo release not rejected")
            return 1
        checks += 1
        (root / "apps").mkdir()
        (root / "apps/app.ts").write_text("x", encoding="utf-8")
        mother = dict(good, package_mode="MOTHER_PACKAGE")
        (root / "EXECUTION/MODE.json").write_text(json.dumps(mother), encoding="utf-8")
        if not any("MOTHER_PACKAGE contains product code" in x for x in check_mode(root)):
            print("SELF_TEST FAIL mother package not rejected", check_mode(root))
            return 1
        checks += 1
        (root / "apps/app.ts").unlink()
        (root / "apps").rmdir()
        regulated = dict(good, profile="REGULATED")
        (root / "EXECUTION/MODE.json").write_text(json.dumps(regulated), encoding="utf-8")
        if not any("REGULATED profile" in x for x in check_mode(root)):
            print("SELF_TEST FAIL regulated no review", check_mode(root))
            return 1
        checks += 1
        single = dict(good, rigor_mode="SINGLE_MAINLINE")
        (root / "EXECUTION/STARTS.json").write_text(json.dumps({"starts": [
            {"start_id": "S1", "status": "IN_PROGRESS"}, {"start_id": "S2", "status": "READY"}]}), encoding="utf-8")
        (root / "EXECUTION/MODE.json").write_text(json.dumps(single), encoding="utf-8")
        if not any("active STARTS" in x for x in check_mode(root)):
            print("SELF_TEST FAIL single mainline two active", check_mode(root))
            return 1
        checks += 1
    print(f"SELF_TEST PASS {checks}/{checks}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", nargs="?", choices=["route", "check"], default="check")
    ap.add_argument("--root", default=".")
    ap.add_argument("--request", default="")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    if args.command == "route":
        if not args.request:
            print(json.dumps({"kind": "MODE_ROUTE", "result": "REJECTED", "reasons": ["--request required"]}, ensure_ascii=False))
            return 1
        try:
            facts = json.loads(Path(args.request).read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"kind": "MODE_ROUTE", "result": "REJECTED", "reasons": [f"invalid request JSON: {exc}"]}, ensure_ascii=False))
            return 1
        out = route(facts)
        if args.write and out.get("mode") is not None:
            target = root / "EXECUTION/MODE.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(out["mode"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("result") in {"ROUTED", "DEFAULT_STRICT"} else 1
    errors = check_mode(root)
    out = {"schema_version": "1.0", "kind": "MODE_CHECK", "result": "PASS" if not errors else "FAIL",
           "evidence_level": "STATIC", "audit_class": "LINT_ONLY", "errors": errors,
           "limitations": ["Checks mode consistency; does not run the product or prove review independence."]}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
