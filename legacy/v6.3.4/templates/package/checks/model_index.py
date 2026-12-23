#!/usr/bin/env python3
"""Render the derived FRAS cognition index for MODEL/.

MODEL/*.json is the normative source. COGNITION.json/.md is a deterministic
projection: it adds no business meaning, carries a source digest, and is marked
STALE whenever the model changes without regeneration.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

MODEL_FILES = ["APPLICABILITY.json", "objects.json", "transactions.json", "roles.json",
               "journeys.json", "pages.json", "providers.json", "ledger.json"]


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def doc_of(data):
    """MODEL files are JSON objects; a valid JSON array/scalar is not a model."""
    return data if isinstance(data, dict) else {}


def as_list(value) -> list:
    """A scalar where a list is expected is a model defect, not a crash."""
    return value if isinstance(value, list) else []


def canonical(data) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def source_digest(root: Path) -> str:
    rows = []
    model = root / "MODEL"
    for name in MODEL_FILES:
        path = model / name
        rows.append({"path": name, "sha256": sha(path.read_text(encoding="utf-8")) if path.is_file() else "MISSING"})
    return sha(canonical(rows))


def review_digest(root: Path) -> str:
    """Content identity of the reviewed MODEL plus the applicability decision.

    The review must bind what the reviewer actually read: every MODEL file and
    the APPLICABILITY declaration (section decisions, profile, reviewer and
    verdict), excluding only its own ``review.content_digest`` field so the
    digest is not self-referential.
    """
    rows = []
    model = root / "MODEL"
    for name in MODEL_FILES:
        path = model / name
        if name == "APPLICABILITY.json":
            data = doc_of(load(path))
            if data:
                review = data.get("review") if isinstance(data.get("review"), dict) else {}
                review = {k: v for k, v in review.items() if k != "content_digest"}
                data = dict(data)
                data["review"] = review
            digest = sha(canonical(data)) if path.is_file() else "MISSING"
        else:
            digest = sha(path.read_text(encoding="utf-8")) if path.is_file() else "MISSING"
        rows.append({"path": name, "sha256": digest})
    return sha(canonical(rows))


def entries(root: Path) -> list[dict]:
    model = root / "MODEL"
    out = []
    for obj in (doc_of(load(model / "objects.json")).get("objects") or []):
        if not isinstance(obj, dict) or not obj.get("object_id"):
            continue
        out.append({
            "entry_id": str(obj["object_id"]), "kind": "OBJECT", "title": obj.get("title") or "",
            "F": obj.get("responsibility") or "",
            "R": as_list(obj.get("relations")),
            "A": as_list(obj.get("commands")) + as_list(obj.get("read_models")),
            "S": as_list(obj.get("invariants")),
            "source_ref": "MODEL/objects.json",
        })
    for tx in (doc_of(load(model / "transactions.json")).get("transactions") or []):
        if not isinstance(tx, dict) or not tx.get("transaction_id"):
            continue
        out.append({
            "entry_id": str(tx["transaction_id"]), "kind": "TRANSACTION", "title": tx.get("title") or "",
            "F": tx.get("responsibility") or tx.get("title") or "",
            "R": as_list(tx.get("objects")),
            "A": [x for x in [tx.get("command"), tx.get("readback")] if x],
            "S": [x for x in [tx.get("idempotency")] if x] + as_list(tx.get("failure_cases"))
                 + as_list(tx.get("permissions")),
            "source_ref": "MODEL/transactions.json",
        })
    for page in (doc_of(load(model / "pages.json")).get("pages") or []):
        if not isinstance(page, dict) or not page.get("page_id"):
            continue
        out.append({
            "entry_id": str(page["page_id"]), "kind": "PAGE", "title": page.get("route") or "",
            "F": page.get("task_goal") or "",
            "R": as_list(page.get("actors")) + as_list(page.get("objects")),
            "A": [x for x in [page.get("primary_action"), page.get("secondary_action"), page.get("readback")] if x],
            "S": as_list(page.get("visible_states")) + [x for x in [page.get("accessibility"), page.get("design_release")] if x],
            "source_ref": "MODEL/pages.json",
        })
    for provider in (doc_of(load(model / "providers.json")).get("providers") or []):
        if not isinstance(provider, dict) or not provider.get("provider_id"):
            continue
        out.append({
            "entry_id": str(provider["provider_id"]), "kind": "PROVIDER", "title": provider.get("capability") or "",
            "F": provider.get("responsibility") or provider.get("capability") or "",
            "R": as_list(provider.get("consumers")),
            "A": as_list(provider.get("operations")),
            "S": [x for x in [provider.get("fail_closed"), provider.get("credential_source"), provider.get("fallback")] if x is not None],
            "source_ref": "MODEL/providers.json",
        })
    for role in (doc_of(load(model / "roles.json")).get("roles") or []):
        if not isinstance(role, dict) or not role.get("role_id"):
            continue
        out.append({
            "entry_id": str(role["role_id"]), "kind": "ROLE", "title": role.get("title") or "",
            "F": str(role.get("scope") or role.get("title") or ""),
            "R": [str(role.get("scope"))] if role.get("scope") else [],
            "A": as_list(role.get("can")),
            "S": as_list(role.get("cannot")),
            "source_ref": "MODEL/roles.json",
        })
    for journey in (doc_of(load(model / "journeys.json")).get("journeys") or []):
        if not isinstance(journey, dict) or not journey.get("journey_id"):
            continue
        out.append({
            "entry_id": str(journey["journey_id"]), "kind": "JOURNEY", "title": journey.get("title") or "",
            "F": str(journey.get("goal") or journey.get("title") or ""),
            "R": as_list(journey.get("objects")) + as_list(journey.get("pages")) + ([journey.get("actor")] if journey.get("actor") else []),
            "A": [str(journey.get("actor"))] if journey.get("actor") else [],
            "S": as_list(journey.get("acceptance")),
            "source_ref": "MODEL/journeys.json",
        })
    ledger = doc_of(load(model / "ledger.json"))
    if isinstance(ledger, dict) and ledger.get("accounts"):
        out.append({
            "entry_id": "ledger", "kind": "LEDGER", "title": "Double-entry ledger",
            "F": "Post balanced entries and preserve reversal/reconciliation history",
            "R": as_list(ledger.get("accounts")),
            "A": as_list(ledger.get("entry_types")),
            "S": as_list(ledger.get("invariants")) + as_list(ledger.get("reversal")) + as_list(ledger.get("reconciliation")),
            "source_ref": "MODEL/ledger.json",
        })
    return sorted(out, key=lambda x: (x["kind"], x["entry_id"]))


def build(root: Path) -> dict:
    rows = entries(root)
    payload = {"schema_version": "1.0", "source_digest": source_digest(root),
               "entries": rows}
    payload["index_digest"] = sha(canonical(rows))
    payload["counts"] = {k: sum(1 for r in rows if r["kind"] == k) for k in ("OBJECT", "TRANSACTION", "ROLE", "JOURNEY", "PAGE", "PROVIDER", "LEDGER")}
    payload["status"] = "ALIGNED"
    return payload


def render_md(doc: dict) -> str:
    lines = ["# MODEL COGNITION", "", f"source_digest: {doc['source_digest']}",
             f"index_digest: {doc['index_digest']}", f"counts: {doc['counts']}", ""]
    for row in doc["entries"]:
        lines.append(f"## {row['entry_id']} [{row['kind']}] {row['title']}".rstrip())
        lines.append("F: " + str(row["F"] or "-"))
        lines.append("R: " + ("; ".join(str(x) for x in row["R"]) or "-"))
        lines.append("A: " + ("; ".join(str(x) for x in row["A"]) or "-"))
        lines.append("S: " + ("; ".join(str(x) for x in row["S"]) or "-"))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def check(root: Path) -> dict:
    doc = build(root)
    path = root / "MODEL/COGNITION.json"
    if not path.is_file():
        return {"status": "MISSING", "doc": doc}
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"status": "INVALID", "doc": doc}
    if not isinstance(old, dict) or not isinstance(old.get("entries"), list):
        return {"status": "INVALID", "doc": doc}
    if old.get("source_digest") != doc["source_digest"]:
        return {"status": "STALE", "doc": doc}
    if not all(isinstance(row, dict) for row in old["entries"]):
        return {"status": "INVALID", "doc": doc}
    if old.get("index_digest") != sha(canonical(old["entries"])):
        return {"status": "INVALID", "doc": doc}
    if old.get("index_digest") != doc["index_digest"]:
        return {"status": "STALE", "doc": doc}
    return {"status": "ALIGNED", "doc": doc}


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        model = root / "MODEL"
        model.mkdir()
        (model / "objects.json").write_text(json.dumps({"schema_version": "1.0", "objects": [
            {"object_id": "order", "title": "Order", "authority": "orders", "responsibility": "Own the order lifecycle",
             "relations": ["payment"], "fields": [{"name": "id", "type": "string"}],
             "states": ["DRAFT", "PAID"], "commands": ["order.confirm"], "events": ["order.confirmed"],
             "read_models": ["OrderView"], "consumers": ["fulfillment"], "invariants": ["one seller per line"]}]}),
            encoding="utf-8")
        (model / "transactions.json").write_text(json.dumps({"schema_version": "1.0", "transactions": [
            {"transaction_id": "capture", "title": "Capture", "responsibility": "Capture payment",
             "owner_domain": "orders", "objects": ["order"], "command": "order.confirm",
             "readback": "order.get", "idempotency": "required", "states_before": ["DRAFT"],
             "states_after": ["PAID"], "events": ["order.confirmed"], "permissions": ["consumer"],
             "failure_cases": ["duplicate"]}]}), encoding="utf-8")
        for name, payload in (("roles.json", {"roles": [{"role_id": "consumer"}]}),
                              ("journeys.json", {"journeys": []}),
                              ("pages.json", {"pages": []}),
                              ("providers.json", {"providers": []}),
                              ("ledger.json", {})):
            (model / name).write_text(json.dumps({"schema_version": "1.0", **payload}), encoding="utf-8")
        doc = build(root)
        (model / "COGNITION.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        assert check(root)["status"] == "ALIGNED"
        tampered = json.loads((model / "COGNITION.json").read_text(encoding="utf-8"))
        tampered["entries"] = []
        (model / "COGNITION.json").write_text(json.dumps(tampered), encoding="utf-8")
        assert check(root)["status"] == "INVALID"
        (model / "COGNITION.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        obj = json.loads((model / "objects.json").read_text(encoding="utf-8"))
        obj["objects"][0]["invariants"].append("new invariant")
        (model / "objects.json").write_text(json.dumps(obj), encoding="utf-8")
        assert check(root)["status"] == "STALE"
    print("MODEL_INDEX SELF-TEST PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--review-digest", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    if args.review_digest:
        print(json.dumps({"review_digest": review_digest(root)}, indent=2))
        return 0
    if args.check:
        state = check(root)
        print(json.dumps({"status": state["status"], "source_digest": state["doc"]["source_digest"],
                          "index_digest": state["doc"]["index_digest"]}, ensure_ascii=False, indent=2))
        return 0 if state["status"] == "ALIGNED" else 1
    doc = build(root)
    if args.write:
        (root / "MODEL/COGNITION.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (root / "MODEL/COGNITION.md").write_text(render_md(doc), encoding="utf-8")
    print(json.dumps({"status": doc["status"], "source_digest": doc["source_digest"],
                      "index_digest": doc["index_digest"], "counts": doc["counts"]},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
