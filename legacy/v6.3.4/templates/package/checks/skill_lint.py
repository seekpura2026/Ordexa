#!/usr/bin/env python3
"""Lint the skill package itself (Anthropic Skills-style checks).

This is not a product/package gate. It checks the skill's own entry contract:
frontmatter, description/triggers, reference integrity, size budget, version
and spec digest consistency.

Usage:
  python3 -I checks/skill_lint.py --skill-root .
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

FRONTMATTER = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)
NAME_LINE = re.compile(r"^name:\s*(.+?)\s*$", re.M)
DESC_LINE = re.compile(r"^description:\s*(.+?)\s*$", re.M)
MD_LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
CODE_PATH = re.compile(r"((?:references|templates|checks|scripts)/[A-Za-z0-9_./-]+\.(?:md|json|py|ya?ml))")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill-root", default=".")
    ap.add_argument("--skip-verify-artifact", action="store_true")
    args = ap.parse_args()
    root = Path(args.skill_root).resolve()
    errors: list[str] = []
    warnings: list[str] = []
    checked: list[str] = []

    skill = root / "SKILL.md"
    checked.append("SKILL.md")
    if not skill.is_file():
        errors.append("SKILL.md missing")
    else:
        text = skill.read_text(encoding="utf-8", errors="replace")
        fm = FRONTMATTER.match(text)
        if not fm:
            errors.append("SKILL.md has no YAML frontmatter")
        else:
            block = fm.group(1)
            name_m = NAME_LINE.search(block)
            desc_m = DESC_LINE.search(block)
            name = name_m.group(1).strip().strip("\"'") if name_m else ""
            desc = desc_m.group(1).strip().strip("\"'") if desc_m else ""
            if not name:
                errors.append("frontmatter.name missing")
            elif not re.match(r"^[a-z0-9][a-z0-9-]*$", name):
                errors.append(f"frontmatter.name is not lowercase-kebab: {name!r}")
            elif name != root.name:
                warnings.append(f"frontmatter.name={name!r} != folder {root.name!r}")
            if not desc:
                errors.append("frontmatter.description missing")
            else:
                if len(desc) < 20:
                    warnings.append("frontmatter.description is very short")
                if len(desc) > 1024:
                    errors.append("frontmatter.description exceeds 1024 chars")
                if not re.search(r"触发|Use when|Triggers|use when|trigger", desc):
                    warnings.append("frontmatter.description has no explicit trigger cue")
        body_lines = len(text.splitlines())
        if body_lines > 500:
            errors.append(f"SKILL.md has {body_lines} lines (budget 500); move detail to references/")
        # Reference integrity: markdown links + explicit file paths in backticks.
        targets = []
        for m in MD_LINK.finditer(text):
            target = m.group(1).strip()
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            targets.append(target.split("#", 1)[0])
        for m in CODE_PATH.finditer(text):
            targets.append(m.group(1))
        for target in sorted(set(targets)):
            if any(ch in target for ch in "<>{}*"):
                continue
            candidates = [root / target, root / "templates/package" / target]
            if any(p.exists() for p in candidates):
                continue
            if target.startswith("scripts/"):
                warnings.append(f"SKILL.md mentions generated package path: {target}")
            else:
                errors.append(f"SKILL.md references missing path: {target}")
        checked.append("frontmatter/references")

    version_path = root / "SKILL_VERSION.json"
    checked.append("SKILL_VERSION.json")
    version = {}
    if not version_path.is_file():
        errors.append("SKILL_VERSION.json missing")
    else:
        try:
            version = json.loads(version_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"SKILL_VERSION.json invalid JSON: {exc}")
        skill_version = str(version.get("skill_version") or "")
        if not re.match(r"^\d+\.\d+\.\d+$", skill_version):
            errors.append(f"skill_version is not semver: {skill_version!r}")
        spec_rel = version.get("spec_path") or "references/spec.md"
        spec = root / spec_rel
        if not spec.is_file():
            errors.append(f"spec_path missing: {spec_rel}")
        else:
            digest = sha256(spec)
            if version.get("spec_sha256") and version.get("spec_sha256") != digest:
                errors.append("spec_sha256 does not match references/spec.md")
            if version.get("spec_lines") and int(version["spec_lines"]) != len(spec.read_text(encoding="utf-8").splitlines()):
                errors.append("spec_lines does not match references/spec.md")
        changelog = root / "CHANGELOG.md"
        if not changelog.is_file():
            errors.append("CHANGELOG.md missing")
        elif skill_version and skill_version not in changelog.read_text(encoding="utf-8", errors="replace"):
            warnings.append(f"CHANGELOG.md has no entry for {skill_version}")

    verify_path = root / "SKILL_VERIFY.json"
    if verify_path.is_file():
        checked.append("SKILL_VERIFY.json")
        try:
            verify = json.loads(verify_path.read_text(encoding="utf-8"))
        except Exception:
            verify = {}
        steps = verify.get("steps") if isinstance(verify.get("steps"), list) else []
        if not getattr(args, "skip_verify_artifact", False):
            if verify.get("result") != "PASS":
                errors.append("SKILL_VERIFY.json result is not PASS")
            if len(steps) < 176:
                errors.append(f"SKILL_VERIFY.json has only {len(steps)} steps; expected at least 162")
            if any(isinstance(x, dict) and x.get("status") == "SKIP" for x in steps):
                errors.append("SKILL_VERIFY.json contains SKIP steps")
    else:
        errors.append("SKILL_VERIFY.json missing (run verify_skill.py)")
    if any(p.name == "__pycache__" for p in root.rglob("__pycache__")):
        warnings.append("__pycache__ present in skill tree")

    out = {
        "schema_version": "1.0", "kind": "SKILL_LINT", "result": "PASS" if not errors else "FAIL",
        "evidence_level": "STATIC", "audit_class": "LINT_ONLY",
        "gate_eligible": False, "can_close_task": False, "can_close_start": False, "can_close_release": False,
        "skill_root": ".", "skill_version": version.get("skill_version"),
        "checked": checked, "errors": errors, "warnings": warnings,
        "limitations": ["Checks the skill entry/reference contract, not agent behavior or package execution."],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
