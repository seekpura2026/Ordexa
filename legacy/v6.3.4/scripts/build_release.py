#!/usr/bin/env python3
"""Build the deterministic v6 release archive and its manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = json.loads((Path(__file__).resolve().parents[1] / "SKILL_VERSION.json").read_text(encoding="utf-8"))["skill_version"]
EXCLUDE = re.compile(r"(^|/)(\.git|dist|__pycache__|AUDIT_v[^/]*|TEAM_AUDIT_v[^/]*)(/|$)|^docs/")


def files(root: Path) -> list[Path]:
    out = []
    for path in root.rglob("*"):
        if not path.is_file() or EXCLUDE.search(path.relative_to(root).as_posix()):
            continue
        if path.suffix in {".pyc", ".pyo"} or path.name.endswith(".zip"):
            continue
        out.append(path)
    return sorted(out, key=lambda p: p.relative_to(root).as_posix())


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    dist = root / "dist"
    dist.mkdir(exist_ok=True)
    default_out = dist / f"engineering-delivery-v{VERSION}.zip"
    out = Path(args.out) if args.out else default_out
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in files(root):
            rel = path.relative_to(root).as_posix()
            data = path.read_bytes()
            info = zipfile.ZipInfo(rel, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = 0o755 if os.access(path, os.X_OK) else 0o644
            info.external_attr = mode << 16
            zf.writestr(info, data)
            rows.append({"path": rel, "sha256": "sha256:" + hashlib.sha256(data).hexdigest(),
                         "bytes": len(data)})
    digest = sha(out)
    (out.with_suffix(out.suffix + ".sha256")).write_text(
        f"{digest}  {out.name}\n", encoding="utf-8")
    manifest = {
        "schema_version": "1.0", "kind": "SKILL_RELEASE",
        "skill": "engineering-delivery", "version": VERSION,
        "tag": f"v{VERSION}", "generated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "zip": out.name, "zip_sha256": "sha256:" + digest,
        "files": rows,
    }
    manifest_path = (dist / "RELEASE_MANIFEST.json"
                     if out.resolve() == default_out.resolve()
                     else out.with_suffix(".RELEASE.json"))
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"result": "BUILT", "zip": str(out), "files": len(rows),
                      "sha256": "sha256:" + digest}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
