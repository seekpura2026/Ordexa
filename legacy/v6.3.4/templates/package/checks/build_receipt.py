#!/usr/bin/env python3
"""Execute a build/type/lint probe and bind its artifacts to the current commit.

This is a small host-side receipt tool. It does not decide product correctness;
it prevents an old build artifact from being presented as the current commit's
build. The command is executed, never inferred from a declared log.

Usage:
  python3 -I build_receipt.py --root . --out EXECUTION/BUILD_RECEIPT.json \
      --command "pnpm build" --artifact apps/web/dist
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def git(root: Path, *args: str) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(root), *args], text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    if path.is_dir():
        return sorted(p for p in path.rglob("*") if p.is_file())
    return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--out", default="EXECUTION/BUILD_RECEIPT.json")
    ap.add_argument("--command", required=True)
    ap.add_argument("--artifact", action="append", default=[])
    ap.add_argument("--lock", action="append", default=[])
    ap.add_argument("--timeout", type=int, default=900)
    args = ap.parse_args()
    root = Path(args.root).resolve()
    commit = git(root, "rev-parse", "HEAD")
    tree = git(root, "rev-parse", "HEAD^{tree}")
    if not commit:
        print(json.dumps({"result": "FAIL", "errors": ["not a git repository"]}))
        return 1
    before = {rel: sha(root / rel) for rel in args.artifact if (root / rel).is_file()}
    try:
        proc = subprocess.run(args.command, cwd=root, shell=True, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=args.timeout)
        exit_code = proc.returncode
        output = proc.stdout[-20000:]
    except (OSError, subprocess.SubprocessError) as exc:
        exit_code = 127
        output = str(exc)
    artifacts = []
    for rel in args.artifact:
        p = (root / rel).resolve()
        try:
            p.relative_to(root)
        except ValueError:
            artifacts.append({"path": rel, "error": "outside root"})
            continue
        if not p.exists():
            artifacts.append({"path": rel, "error": "missing"})
            continue
        for f in files(p):
            r = f.relative_to(root).as_posix()
            artifacts.append({"path": r, "sha256": sha(f), "bytes": f.stat().st_size,
                              "changed_by_run": before.get(r) != sha(f)})
    locks = [{"path": rel, "sha256": sha(root / rel)}
             for rel in args.lock if (root / rel).is_file()]
    receipt = {
        "schema_version": "1.0",
        "commit": commit,
        "tree": tree,
        "command": args.command,
        "exit_code": exit_code,
        "output_tail": output,
        "artifacts": artifacts,
        "locks": locks,
        "created_at": now(),
    }
    out = (root / args.out).resolve()
    try:
        out.relative_to(root)
    except ValueError:
        print(json.dumps({"result": "FAIL", "errors": ["output outside root"]}))
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = "PASS" if exit_code == 0 and all("error" not in x for x in artifacts) else "FAIL"
    print(json.dumps({"result": result, "receipt": str(out.relative_to(root)),
                      "exit_code": exit_code}, ensure_ascii=False))
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
