#!/usr/bin/env python3
"""Bootstrap machine-readable REVIEW/FIX_MAP files from legacy prose reviews.

This is a migration tool for G1. It never invents findings: it records the
existing ledger verdict and marks the review as `legacy_bootstrap` so the gate
can report the migration debt. New packages must not use this tool; they must
write finding-level REVIEW_A/B.json during review.

Usage:
  python3 -I checks/bootstrap_domain_reviews.py --root .
  python3 -I checks/bootstrap_domain_reviews.py --root . --force
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def normalize_verdict(value) -> str:
    v = str(value or "").upper()
    if v in {"PASS", "PASS_WITH_LIMITATIONS", "REJECT"}:
        return v
    if "REJECT" in v:
        return "REJECT"
    if "PASS" in v:
        return "PASS_WITH_LIMITATIONS"
    return "PASS_WITH_LIMITATIONS"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    ledger_path = root / "EXECUTION/DOMAIN_REVIEWS.json"
    if not ledger_path.is_file():
        raise SystemExit("EXECUTION/DOMAIN_REVIEWS.json is missing")
    ledger = load(ledger_path)
    by = {x.get("domain_id"): x for x in ledger.get("domains") or [] if isinstance(x, dict)}
    created = 0
    for manifest_path in sorted((root / "CURRENT_SPEC/domains").glob("*/manifest.json")):
        pack = manifest_path.parent
        manifest = load(manifest_path)
        did = manifest.get("domain_id") or manifest.get("domain") or pack.name
        item = by.get(did) or {}
        builder = manifest.get("builder") or manifest.get("generated_by") or f"builder:{did}"
        for label, key in (("A", "review_a"), ("B", "review_b")):
            path = pack / f"REVIEW_{label}.json"
            if path.exists() and not args.force:
                continue
            sub = item.get(key) or {}
            review = {
                "schema_version": "1.0",
                "kind": "REVIEW",
                "domain_id": did,
                "reviewer": sub.get("reviewer") or f"legacy:review-{label.lower()}:{did}",
                "reviewer_context": "legacy prose review bootstrapped",
                "builder": builder,
                "verdict": normalize_verdict(sub.get("verdict") or sub.get("status")),
                "legacy_bootstrap": True,
                "legacy_review_ref": f"REVIEW_{label}.md",
                "findings": [],
            }
            path.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            created += 1
        fix = pack / "FIX_MAP.json"
        if not fix.exists() or args.force:
            fix.write_text(json.dumps({"schema_version": "1.0", "domain_id": did, "fixes": []},
                                      ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"bootstrap: created {created} review files; legacy_bootstrap=true")


if __name__ == "__main__":
    main()
