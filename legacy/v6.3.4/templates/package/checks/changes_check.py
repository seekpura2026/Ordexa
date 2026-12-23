#!/usr/bin/env python3
"""OpenSpec-style change lifecycle for a one-pack.

Absorbed from OpenSpec: proposal → delta specs → design/tasks → validate →
archive. It is an execution/change layer, not a package-stage gate: a package
can be verified without any active change; a CHANGE-mode package should have
one.

Layout (both accepted):
  openspec/specs/<capability>/spec.md      main spec base
  openspec/changes/<change-id>/            active change
  openspec/changes/archive/<date>-<id>/    archived change

  CHANGES/<change-id>/                     alternative, self-contained
  CHANGES/specs/<capability>/spec.md       merge target for CHANGES/

Usage:
  python3 -I checks/changes_check.py validate --root .
  python3 -I checks/changes_check.py validate --root . --change add-booking
  python3 -I checks/changes_check.py verify   --root . --change add-booking
  python3 -I checks/changes_check.py archive  --root . --change add-booking
  python3 -I checks/changes_check.py archive  --root . --change add-booking
  python3 -I checks/changes_check.py archive  --root . --change add-booking --specs CURRENT_SPEC
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from datetime import date
from pathlib import Path

GATE_FIELDS = {
    "evidence_level": "STATIC", "audit_class": "LINT_ONLY",
    "gate_eligible": False, "can_close_task": False, "can_close_start": False, "can_close_release": False,
}
OPS = ("ADDED", "MODIFIED", "REMOVED", "RENAMED")
CHANGE_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
REQ_HEAD = re.compile(r"^### Requirement:\s*(.+?)\s*$", re.M)
SCENARIO = re.compile(r"^#### Scenario:\s*(.+?)\s*$", re.M)
TASK_BOX = re.compile(r"^\s*- \[[ xX]\]\s*(\d+(?:\.\d+)*)?", re.M)


def discover(root: Path):
    """Return (changes_dir, specs_dir). OpenSpec layout wins."""
    if (root / "openspec/changes").is_dir():
        return root / "openspec/changes", root / "openspec/specs"
    return root / "CHANGES", root / "CHANGES/specs"


def active_changes(changes_dir: Path, specs_dir: Path | None = None):
    if not changes_dir.is_dir():
        return []
    out = []
    for p in sorted(changes_dir.iterdir()):
        if not p.is_dir() or p.name == "archive" or p.name.startswith(("_", ".")):
            continue
        if specs_dir is not None and p.resolve() == specs_dir.resolve():
            continue  # CHANGES/specs is the merge base, not a change
        out.append(p)
    return out


def section(text: str, title: str) -> str:
    m = re.search(rf"^##\s+{re.escape(title)}\s*$", text, re.M)
    if not m:
        return ""
    start = m.end()
    nxt = re.search(r"^##\s+", text[start:], re.M)
    return text[start:start + nxt.start()] if nxt else text[start:]


def split_ops(text: str) -> dict[str, str]:
    """Split a delta spec into {OP: body} by '## OP Requirements' headings."""
    out: dict[str, str] = {}
    current = None
    buf: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^##\s+(ADDED|MODIFIED|REMOVED|RENAMED)\s+Requirements\s*$", line, re.I)
        if m:
            if current:
                out[current] = "\n".join(buf).strip()
            current = m.group(1).upper()
            buf = []
        elif current is not None and re.match(r"^##\s+", line):
            out[current] = "\n".join(buf).strip()
            current = None
            buf = []
        elif current is not None:
            buf.append(line)
    if current:
        out[current] = "\n".join(buf).strip()
    return out


def requirement_blocks(body: str):
    """Return [(name, block)] where block includes the '### Requirement:' line."""
    matches = list(REQ_HEAD.finditer(body))
    blocks = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        tail = re.search(r"^##\s+", body[m.end():end], re.M)
        if tail:
            end = m.end() + tail.start()
        blocks.append((m.group(1), body[m.start():end].rstrip() + "\n"))
    return blocks


def rename_pairs(body: str):
    """Parse '- FROM: `### Requirement: A`' / '- TO: `### Requirement: B`'."""
    pairs = []
    old = None
    for raw in body.splitlines():
        line = raw.strip()
        m = re.match(r"^[-*]\s*FROM:\s*`?### Requirement:\s*(.+?)`?\s*$", line)
        if m:
            old = m.group(1).strip()
            continue
        m = re.match(r"^[-*]\s*TO:\s*`?### Requirement:\s*(.+?)`?\s*$", line)
        if m and old:
            pairs.append((old, m.group(1).strip()))
            old = None
    return pairs


def normative(block: str) -> bool:
    return bool(re.search(r"\b(SHALL|MUST)\b", block))


def validate_change(change: Path, errors: list[str]):
    cid = change.name
    if not CHANGE_ID.match(cid):
        errors.append(f"{cid}: change id must be kebab-case")
    proposal = change / "proposal.md"
    if not proposal.is_file():
        errors.append(f"{cid}: proposal.md missing")
    else:
        text = proposal.read_text(encoding="utf-8", errors="replace")
        for title in ("Why", "What Changes", "Impact"):
            body = section(text, title)
            if not body.strip():
                errors.append(f"{cid}: proposal.md has no non-empty '## {title}'")
    deltas = sorted((change / "specs").glob("*/spec.md")) if (change / "specs").is_dir() else []
    if not deltas:
        errors.append(f"{cid}: no specs/<capability>/spec.md delta")
    for delta in deltas:
        cap = delta.parent.name
        if not CHANGE_ID.match(cap):
            errors.append(f"{cid}: capability {cap!r} must be kebab-case")
        text = delta.read_text(encoding="utf-8", errors="replace")
        ops = split_ops(text)
        if not any(ops.values()):
            errors.append(f"{cid}/{cap}: no ADDED/MODIFIED/REMOVED/RENAMED Requirements section")
            continue
        for op in OPS:
            body = ops.get(op, "")
            if not body:
                continue
            if op in {"ADDED", "MODIFIED"}:
                blocks = requirement_blocks(body)
                if not blocks:
                    errors.append(f"{cid}/{cap}: {op} has no '### Requirement:'")
                for name, block in blocks:
                    if not SCENARIO.search(block):
                        errors.append(f"{cid}/{cap}: requirement {name!r} has no '#### Scenario:'")
                    if not normative(block):
                        errors.append(f"{cid}/{cap}: requirement {name!r} lacks SHALL/MUST")
            elif op == "REMOVED":
                if not requirement_blocks(body):
                    errors.append(f"{cid}/{cap}: REMOVED has no '### Requirement:'")
            elif op == "RENAMED":
                if not rename_pairs(body):
                    errors.append(f"{cid}/{cap}: RENAMED needs FROM/TO pairs")
    tasks = change / "tasks.md"
    if not tasks.is_file():
        errors.append(f"{cid}: tasks.md missing")
    else:
        text = tasks.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"^##\s+\d+\.", text, re.M):
            errors.append(f"{cid}: tasks.md has no numbered section")
        boxes = TASK_BOX.findall(text)
        if not boxes:
            errors.append(f"{cid}: tasks.md has no '- [ ]' checklist item")
        elif not any(boxes):
            errors.append(f"{cid}: tasks.md checklist items have no 1.1-style id")


def parse_table(md: str, title: str):
    """Parse a simple Markdown table under '## <title>'."""
    body = section(md, title)
    rows = []
    header = None
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip().strip("`") for c in line.strip("|").split("|")]
        if header is None:
            header = [c.lower() for c in cells]
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        if len(cells) < len(header):
            cells += [""] * (len(header) - len(cells))
        rows.append(dict(zip(header, cells)))
    return rows


def norm_req(name: str) -> str:
    value = (name or "").strip().strip("`")
    return re.sub(r"^###\s*Requirement:\s*", "", value, flags=re.I).strip()


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def row_capability(row: dict) -> str:
    for key in ("capability", "capability_id", "cap", "domain", "spec"):
        value = str(row.get(key) or "").strip().strip("`")
        if value:
            return value
    return ""


def path_like(value: str) -> bool:
    value = str(value or "").strip().strip("`")
    if not value or value in {"-", "n/a", "N/A"}:
        return False
    if value.startswith(("http://", "https://", "sha256:", "EV-", "TASK-")):
        return False
    return "/" in value or bool(re.search(r"\.[A-Za-z0-9]{1,8}$", value))


def resolve_ref(root: Path | None, value: str) -> bool:
    value = str(value or "").strip().strip("`")
    if root is None or not path_like(value):
        return True
    value = re.sub(r":\d+(?:-\d+)?$", "", value)
    path = (root / value).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return False
    return path.exists()


def resolve_id_ref(root: Path | None, value: str):
    """Resolve TASK-/EV- references against the execution ledgers.

    Returns (error_or_empty, task_id, evidence_id).
    """
    token = str(value or "").strip().strip("`")
    if root is None:
        return ("reference ledger unavailable", "", "") if token.startswith(("TASK-", "EV-")) else ("", "", "")
    if token.startswith("TASK-"):
        tasks_doc = load(root / "EXECUTION/TASKS.json", None)
        if not isinstance(tasks_doc, dict):
            return (f"TASK ledger missing for reference {token}", token, "")
        row = next((t for t in tasks_doc.get("tasks") or []
                    if isinstance(t, dict) and str(t.get("task_id")) == token), None)
        if row is None:
            return (f"TASK reference does not exist: {token}", token, "")
        status = str(row.get("status") or "").upper()
        if status and status not in {"DONE", "COMMITTED"}:
            return (f"TASK reference is not completed: {token} status={status}", token, "")
        return ("", token, "")
    if token.startswith("EV-"):
        evidence_doc = load(root / "EXECUTION/EVIDENCE_INDEX.json", None)
        if not isinstance(evidence_doc, dict):
            return (f"evidence ledger missing for reference {token}", "", token)
        row = next((r for r in evidence_doc.get("records") or []
                    if isinstance(r, dict)
                    and str(r.get("evidence_id") or r.get("id")) == token), None)
        if row is None:
            return (f"evidence reference does not exist: {token}", "", token)
        if str(row.get("result") or "").upper() not in {"PASS", "SUCCESS", "VERIFIED"}:
            return (f"evidence reference is not PASS: {token}", "", token)
        return ("", str(row.get("task_id") or ""), token)
    return ("", "", "")


def verification_doc(change: Path):
    path = change / "verification.md"
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    return {"requirements": parse_table(text, "Requirements"),
            "design": parse_table(text, "Design Adherence")}


def design_decisions(change: Path):
    path = change / "design.md"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    names = []
    for line in text.splitlines():
        m = re.match(r"^#{2,4}\s+(?:Decision|Approach|Architecture|Design Decision)\b[:\s-]*(.*)$", line, re.I)
        if m and m.group(1).strip():
            names.append(m.group(1).strip())
    return names


def verify_change(change: Path, root: Path | None = None):
    """Structural OpenSpec-style verification; does not run code or tests."""
    findings = []
    errors: list[str] = []
    validate_change(change, errors)
    for e in errors:
        findings.append({"severity": "CRITICAL", "code": "CHANGE_INVALID",
                         "message": e, "fix": "Fix the change structure first."})
    cid = change.name
    completeness = "FAIL" if errors else "PASS"
    correctness = "NOT_VERIFIED"
    coherence = "N/A"
    if not errors:
        tasks_text = (change / "tasks.md").read_text(encoding="utf-8", errors="replace")
        unchecked = [m.group(1).strip() for m in re.finditer(r"^\s*- \[ \]\s*(.+)$", tasks_text, re.M)]
        for item in unchecked:
            findings.append({"severity": "CRITICAL", "code": "TASK_INCOMPLETE",
                             "message": f"{cid}: task not checked: {item}",
                             "fix": "Complete the task and mark it '[x]'."})
        completeness = "FAIL" if unchecked else "PASS"

        required = []
        for delta in sorted((change / "specs").glob("*/spec.md")):
            ops = split_ops(delta.read_text(encoding="utf-8", errors="replace"))
            cap = delta.parent.name
            for op in ("ADDED", "MODIFIED"):
                for name, _ in requirement_blocks(ops.get(op, "")):
                    required.append((name, op, cap))
            for name, _ in requirement_blocks(ops.get("REMOVED", "")):
                required.append((name, "REMOVED", cap))
            for old, new in rename_pairs(ops.get("RENAMED", "")):
                required.append((new, "RENAMED", cap))
        doc = verification_doc(change)
        if doc is None:
            if required:
                names = ", ".join(n for n, _, _ in required[:6])
                findings.append({"severity": "CRITICAL", "code": "VERIFICATION_MISSING",
                                 "message": f"{cid}: verification.md missing; requirements: {names}",
                                 "fix": "Add verification.md with requirement→implementation/test/evidence rows."})
            correctness = "FAIL"
        else:
            rows_by_key = {}
            rows_by_name = {}
            for row in doc["requirements"]:
                name = norm_req(row.get("requirement") or row.get("requirement name") or "")
                if not name:
                    continue
                cap_name = row_capability(row)
                rows_by_key[(cap_name, name)] = row
                rows_by_name.setdefault(name, []).append(row)
            required_caps = sorted({cap for _n, _op, cap in required})
            capability_tagged = any(row_capability(row) for row in doc["requirements"])
            if len(required_caps) > 1 and not capability_tagged:
                findings.append({
                    "severity": "CRITICAL", "code": "VERIFICATION_CAPABILITY_MISSING",
                    "message": f"{cid}: requirements span {required_caps} but verification.md "
                               "has no capability column; same-named requirements cannot be distinguished",
                    "fix": "Add a Capability column (or capability-prefixed requirement IDs).",
                })
            for name, op, cap in required:
                row = rows_by_key.get((cap, name))
                if row is None and len(required_caps) == 1 and not capability_tagged:
                    candidates = rows_by_name.get(name) or []
                    row = candidates[0] if len(candidates) == 1 else None
                if row is None:
                    findings.append({"severity": "CRITICAL", "code": "REQ_NOT_VERIFIED",
                                     "message": f"{cid}/{cap}: {op} requirement has no capability-bound "
                                                f"verification row: {name}",
                                     "fix": "Add a row with Capability, implementation/test/evidence and VERIFIED status."})
                    continue
                status = str(row.get("status") or "").upper()
                rtype = str(row.get("type") or "").upper()
                impl = str(row.get("implementation") or "").strip()
                test = str(row.get("test") or "").strip()
                evidence = str(row.get("evidence") or "").strip()
                if rtype and rtype != op:
                    findings.append({"severity": "WARNING", "code": "REQ_TYPE_MISMATCH",
                                     "message": f"{cid}/{cap}: {name} type={rtype} but delta op={op}",
                                     "fix": "Align the verification row type with the delta section."})
                ok_status = status in {"VERIFIED", "PASS", "REMOVED_VERIFIED", "PRESERVED"}
                ok_refs = bool(test and test != "-" and evidence and evidence != "-")
                if op in {"ADDED", "MODIFIED", "RENAMED"}:
                    ok_refs = ok_refs and bool(impl and impl != "-")
                if not ok_status:
                    findings.append({"severity": "CRITICAL", "code": "REQ_NOT_VERIFIED",
                                     "message": f"{cid}/{cap}: {op} requirement status={status or 'EMPTY'}: {name}",
                                     "fix": "Complete the requirement and mark it VERIFIED."})
                if not ok_refs:
                    findings.append({"severity": "CRITICAL", "code": "REQ_EVIDENCE_MISSING",
                                     "message": f"{cid}/{cap}: {op} requirement lacks implementation/test/evidence: {name}",
                                     "fix": "Record concrete implementation, test and evidence references."})
                ref_tasks: list[str] = []
                ref_evidence: list[str] = []
                for label, value in (("implementation", impl), ("test", test), ("evidence", evidence)):
                    if not value or value == "-":
                        continue
                    if not resolve_ref(root, value):
                        findings.append({
                            "severity": "CRITICAL", "code": "REQ_REFERENCE_UNRESOLVED",
                            "message": f"{cid}/{cap}: {name} {label} reference does not exist: {value}",
                            "fix": "Point the requirement at an existing file/artifact or record the real owner path.",
                        })
                    id_error, ref_task, ref_ev = resolve_id_ref(root, value)
                    if id_error:
                        findings.append({
                            "severity": "CRITICAL", "code": "REQ_REFERENCE_UNRESOLVED",
                            "message": f"{cid}/{cap}: {name} {label} {id_error}",
                            "fix": "Use an existing completed Task or PASS evidence record, or an existing file path.",
                        })
                        continue
                    if ref_task:
                        ref_tasks.append(ref_task)
                    if ref_ev:
                        ref_evidence.append(ref_ev)
                if ref_tasks and ref_evidence:
                    evidence_doc = load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
                    by_id = {str(r.get("evidence_id") or r.get("id")): r
                             for r in (evidence_doc.get("records") or []) if isinstance(r, dict)}
                    for ev_id in ref_evidence:
                        ev_row = by_id.get(ev_id) or {}
                        if str(ev_row.get("task_id") or "") not in ref_tasks:
                            findings.append({
                                "severity": "CRITICAL", "code": "REQ_EVIDENCE_TASK_MISMATCH",
                                "message": f"{cid}/{cap}: {name} evidence {ev_id} belongs to "
                                           f"{ev_row.get('task_id')!r}, not {ref_tasks}",
                                "fix": "Bind the evidence to the same Task as the implementation reference.",
                            })
            correctness = "FAIL" if any(
                f["severity"] == "CRITICAL" and f["code"] in {
                    "REQ_NOT_VERIFIED", "REQ_EVIDENCE_MISSING",
                    "REQ_REFERENCE_UNRESOLVED", "REQ_EVIDENCE_TASK_MISMATCH",
                    "VERIFICATION_CAPABILITY_MISSING"}
                for f in findings) else "PASS"

        decisions = design_decisions(change)
        if decisions:
            if doc is None or not doc["design"]:
                findings.append({"severity": "WARNING", "code": "DESIGN_NOT_VERIFIED",
                                 "message": f"{cid}: design.md has decisions but no Design Adherence table.",
                                 "fix": "Map each decision to FOLLOWED/DIVERGED with evidence."})
                coherence = "NOT_VERIFIED"
            else:
                drow = {}
                for row in doc["design"]:
                    dname = str(row.get("decision") or "").strip().strip("`")
                    if dname:
                        drow[dname] = row
                for decision in decisions:
                    row = drow.get(decision)
                    if row is None:
                        findings.append({"severity": "WARNING", "code": "DESIGN_NOT_VERIFIED",
                                         "message": f"{cid}: design decision not mapped: {decision}",
                                         "fix": "Add a Design Adherence row with status and evidence."})
                        coherence = "NOT_VERIFIED"
                        continue
                    status = str(row.get("status") or "").upper()
                    evidence = str(row.get("evidence") or "").strip()
                    if status == "DIVERGED":
                        findings.append({"severity": "WARNING", "code": "DESIGN_DIVERGED",
                                         "message": f"{cid}: design decision diverged: {decision}",
                                         "fix": "Update implementation or revise design.md."})
                        coherence = "WARNING"
                    elif status not in {"FOLLOWED", "VERIFIED"} or not evidence or evidence == "-":
                        findings.append({"severity": "WARNING", "code": "DESIGN_NOT_VERIFIED",
                                         "message": f"{cid}: design decision not verified: {decision}",
                                         "fix": "Record FOLLOWED and concrete evidence, or NOT_VERIFIED with reason."})
                        coherence = "NOT_VERIFIED"
                if coherence == "N/A":
                    coherence = "PASS"
    critical = [f for f in findings if f["severity"] == "CRITICAL"]
    warnings = [f for f in findings if f["severity"] == "WARNING"]
    result = "FAIL" if critical else ("WARN" if warnings else "PASS")
    return {
        "schema_version": "1.0", **GATE_FIELDS, "kind": "CHANGES_CHECK", "command": "verify",
        "change": change.name,
        "dimensions": {"completeness": completeness, "correctness": correctness, "coherence": coherence},
        "findings": findings, "result": result,
        "verification_status": "VERIFIED" if result == "PASS" else ("PARTIAL" if result == "WARN" else "FAILED"),
        "errors": [f["message"] for f in critical],
        "limitations": ["Structural evidence check only; it does not run code/tests or prove implementation."],
    }, critical


def base_spec(specs_dir: Path, cap: str) -> Path:
    return specs_dir / cap / "spec.md"


def ensure_base(path: Path, cap: str) -> str:
    if path.is_file():
        return path.read_text(encoding="utf-8", errors="replace")
    return f"# {cap} Specification\n\n## Purpose\n\nTBD.\n\n## Requirements\n"


def parse_base(text: str):
    """Return (prefix, [(name, block)], suffix). Suffix is a trailing '## ' section."""
    m = REQ_HEAD.search(text)
    if not m:
        return text.rstrip(), [], ""
    prefix = text[:m.start()]
    area = text[m.start():]
    tail = re.search(r"^##\s+", area, re.M)
    suffix = ""
    if tail:
        suffix = area[tail.start():].strip()
        area = area[:tail.start()]
    blocks = []
    matches = list(REQ_HEAD.finditer(area))
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(area)
        blocks.append((match.group(1), area[match.start():end].strip()))
    return prefix.rstrip(), blocks, suffix


def merge_capability(specs_dir: Path, cap: str, ops: dict[str, str], errors: list[str]) -> str:
    path = base_spec(specs_dir, cap)
    text = ensure_base(path, cap)
    prefix, blocks, suffix = parse_base(text)
    names = [n for n, _ in blocks]

    for op in OPS:
        body = ops.get(op, "")
        if not body:
            continue
        if op == "ADDED":
            for name, block in requirement_blocks(body):
                if name in names:
                    errors.append(f"{cap}: ADDED requirement already exists: {name!r}")
                    continue
                blocks.append((name, block.strip()))
                names.append(name)
        elif op == "MODIFIED":
            for name, block in requirement_blocks(body):
                if name not in names:
                    errors.append(f"{cap}: MODIFIED requirement missing in base: {name!r}")
                    continue
                blocks[names.index(name)] = (name, block.strip())
        elif op == "REMOVED":
            for name, _ in requirement_blocks(body):
                if name not in names:
                    errors.append(f"{cap}: REMOVED requirement missing in base: {name!r}")
                    continue
                idx = names.index(name)
                blocks.pop(idx)
                names.pop(idx)
        elif op == "RENAMED":
            for old, new in rename_pairs(body):
                if old not in names:
                    errors.append(f"{cap}: RENAMED source missing in base: {old!r}")
                    continue
                if new in names:
                    errors.append(f"{cap}: RENAMED target already exists: {new!r}")
                    continue
                idx = names.index(old)
                _, block = blocks[idx]
                blocks[idx] = (new, block.replace(f"### Requirement: {old}", f"### Requirement: {new}", 1))
                names[idx] = new
    out = prefix
    if blocks:
        out = (out.rstrip() + "\n\n" if out.strip() else "") + "\n\n".join(b for _, b in blocks)
    if suffix:
        out = out.rstrip() + "\n\n" + suffix
    return out.rstrip() + "\n"


def do_validate(root: Path, only: str | None):
    changes_dir, specs_dir = discover(root)
    errors: list[str] = []
    if not changes_dir.is_dir():
        errors.append(f"{changes_dir.relative_to(root)}/ missing")
        return {
            "schema_version": "1.0", **GATE_FIELDS, "kind": "CHANGES_CHECK", "command": "validate",
            "changes_dir": str(changes_dir.relative_to(root)), "changes": [],
            "result": "FAIL", "errors": errors,
            "limitations": ["Structural validation only; it does not prove implementation or test results."],
        }, errors
    changes = active_changes(changes_dir, specs_dir)
    if only:
        changes = [c for c in changes if c.name == only]
        if not changes:
            errors.append(f"active change {only!r} not found")
    if not changes:
        errors.append("no active change")
    for change in changes:
        validate_change(change, errors)
    return {
        "schema_version": "1.0", **GATE_FIELDS, "kind": "CHANGES_CHECK", "command": "validate",
        "changes_dir": str(changes_dir.relative_to(root)), "changes": [c.name for c in changes],
        "result": "PASS" if not errors else "FAIL", "errors": errors,
        "limitations": ["Structural validation only; it does not prove implementation or test results."],
    }, errors


def do_verify(root: Path, only: str | None):
    changes_dir, specs_dir = discover(root)
    errors: list[str] = []
    if not changes_dir.is_dir():
        errors.append(f"{changes_dir.relative_to(root)}/ missing")
        return {"result": "FAIL", "errors": errors}, errors
    changes = active_changes(changes_dir, specs_dir)
    if only:
        changes = [c for c in changes if c.name == only]
        if not changes:
            errors.append(f"active change {only!r} not found")
    if not changes:
        errors.append("no active change")
    reports = []
    all_findings = []
    for change in changes:
        report, _ = verify_change(change, root)
        reports.append(report)
        all_findings.extend(report["findings"])
    critical = [f for f in all_findings if f["severity"] == "CRITICAL"]
    warnings = [f for f in all_findings if f["severity"] == "WARNING"]
    result = "FAIL" if (critical or errors) else ("WARN" if warnings else "PASS")
    out = {
        "schema_version": "1.0", **GATE_FIELDS, "kind": "CHANGES_CHECK", "command": "verify",
        "changes": [c.name for c in changes], "reports": reports,
        "findings": all_findings, "result": result,
        "errors": [f["message"] for f in critical] + errors,
        "limitations": ["Structural evidence check only; it does not run code/tests or prove implementation."],
    }
    return out, [f["message"] for f in critical] + errors


def do_archive(root: Path, only: str, specs_override: str | None, require_verified: bool = True):
    changes_dir, specs_dir = discover(root)
    if specs_override:
        specs_dir = (root / specs_override).resolve()
    errors: list[str] = []
    change = changes_dir / only
    if not CHANGE_ID.match(only) or not change.is_dir():
        errors.append(f"active change {only!r} not found")
    if errors:
        return {"result": "FAIL", "errors": errors}, errors
    if require_verified:
        vreport, critical = verify_change(change, root)
        if critical or vreport.get("result") != "PASS":
            return {**vreport, "command": "archive", "result": "FAIL"}, critical or [f["message"] for f in vreport.get("findings", []) if f["severity"] == "WARNING"]
    else:
        validate_change(change, errors)
        if errors:
            return {"result": "FAIL", "errors": errors}, errors
    deltas = sorted((change / "specs").glob("*/spec.md"))
    pending = []
    merged = []
    for delta in deltas:
        cap = delta.parent.name
        ops = split_ops(delta.read_text(encoding="utf-8", errors="replace"))
        path = base_spec(specs_dir, cap)
        pending.append((path, merge_capability(specs_dir, cap, ops, errors)))
        merged.append(str(path.relative_to(root)))
    if errors:
        # Nothing is written when any capability fails to merge.
        return {"result": "FAIL", "errors": errors}, errors
    archive = changes_dir / "archive"
    dest = archive / f"{date.today().isoformat()}-{only}"
    if dest.exists():
        errors.append(f"archive target already exists: {dest.name}")
        return {"result": "FAIL", "errors": errors}, errors
    backups: dict[Path, bytes] = {}
    created: list[Path] = []
    moved = False
    try:
        for path, text in pending:
            if path.exists():
                backups[path] = path.read_bytes()
            else:
                created.append(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        archive.mkdir(parents=True, exist_ok=True)
        shutil.move(str(change), str(dest))
        moved = True
    except Exception as exc:  # noqa: BLE001
        for path, data in backups.items():
            try:
                path.write_bytes(data)
            except OSError:
                pass
        for path in created:
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                pass
        if moved and dest.exists() and not change.exists():
            try:
                shutil.move(str(dest), str(change))
            except OSError:
                pass
        errors.append(f"archive interrupted and rolled back: {type(exc).__name__}: {exc}")
        return {"result": "FAIL", "errors": errors}, errors
    return {
        "schema_version": "1.0", **GATE_FIELDS, "kind": "CHANGES_CHECK", "command": "archive",
        "change": only, "archived_to": str(dest.relative_to(root)), "merged": merged,
        "result": "PASS", "errors": [],
        "limitations": ["Text-level merge; review the base spec after archive."],
    }, []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["validate", "verify", "archive"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--change", default="")
    ap.add_argument("--specs", default="")
    ap.add_argument("--allow-unverified", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if args.command == "validate":
        report, errors = do_validate(root, args.change or None)
    elif args.command == "verify":
        report, errors = do_verify(root, args.change or None)
    else:
        if not args.change:
            report, errors = {"result": "FAIL", "errors": ["--change is required for archive"]}, ["--change required"]
        else:
            report, errors = do_archive(root, args.change, args.specs or None, not args.allow_unverified)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
