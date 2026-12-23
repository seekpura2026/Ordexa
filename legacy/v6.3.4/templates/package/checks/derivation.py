#!/usr/bin/env python3
"""PRD derivation contract: turn prose/rules into testable obligations.

``EXECUTION/PRD_INDEX.json`` is extraction: sections, blocks, statements and
locators. It is deliberately literal. A PRD written for humans does not follow
that slicing: one paragraph can contain a state transition, a permission and a
retry rule; a sentence can be normative without the word MUST.

This module owns the missing layer: a reviewed set of obligations (DER-*),
each citing source statement(s)/locator(s), carrying actor, object, trigger,
outcome, negative cases, readback, oracle, model refs, Task and acceptance
bindings. The plan consumes these obligations; the PRD index remains the raw
evidence. The layer is judgment, not auto-generated truth: a draft must be
reviewed before it can block or unblock a build.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_source_index  # noqa: E402

SCHEMA_VERSION = "1.0"
DEFAULT_PATH = "construction/PRD_DERIVATION.json"
TYPES = {"BEHAVIOR", "RULE", "STATE", "PERMISSION", "DATA", "NFR", "UX", "INTEGRATION"}
CLASSES = {"MUST", "SHOULD", "COULD", "DECISION"}
CONFIDENCE = {"HIGH", "MEDIUM", "LOW"}
LOCATOR = re.compile(r"^(?P<path>.+?)#L(?P<start>\d+)(?:-L(?P<end>\d+))?(?:#clause-\d+)?$")


def load(root: Path, mapping: dict | None = None) -> dict:
    rel = str((mapping or {}).get("derivation_path") or DEFAULT_PATH)
    path = root / rel
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    return doc if isinstance(doc, dict) else {}


def digest(root: Path, mapping: dict | None = None) -> str:
    rel = str((mapping or {}).get("derivation_path") or DEFAULT_PATH)
    path = root / rel
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def prd_index_path(root: Path) -> Path:
    folder = root / "EXECUTION/SOURCE_INDEX"
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            try:
                doc = json.loads(path.read_text(encoding="utf-8-sig"))
            except Exception:
                continue
            if isinstance(doc, dict) and str(doc.get("kind") or "PRD").upper() == "PRD":
                return path
    return root / "EXECUTION/PRD_INDEX.json"


def prd_index_digest(root: Path) -> str:
    path = prd_index_path(root)
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def prd_document(root: Path) -> dict:
    path = prd_index_path(root)
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    if not isinstance(doc, dict):
        return {}
    if path.parent.name == "SOURCE_INDEX":
        return build_source_index.plan_view(doc, "PRD")
    return doc


def _text(value) -> str:
    return str(value or "").strip()


def _as_list(value) -> list:
    return value if isinstance(value, list) else []


def _locator_problem(root: Path, locator: str) -> str | None:
    match = LOCATOR.match(str(locator or ""))
    if not match:
        return "not path#Lx[-Ly]"
    rel = match.group("path")
    if Path(rel).is_absolute():
        return "absolute source path"
    path = (root / rel).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return "source path escapes the package"
    if not path.is_file():
        return f"source file missing: {rel}"
    total = len(path.read_text(encoding="utf-8-sig").splitlines())
    start = int(match.group("start"))
    end = int(match.group("end") or start)
    if start < 1 or end < start or end > total:
        return f"line range L{start}-L{end} outside {rel} ({total})"
    return None


def _model_ids(root: Path) -> dict[str, set[str]]:
    out = {"object": set(), "transaction": set(), "role": set(), "page": set(),
           "journey": set(), "provider": set()}
    files = {"object": ("MODEL/objects.json", "objects", "object_id"),
             "transaction": ("MODEL/transactions.json", "transactions", "transaction_id"),
             "role": ("MODEL/roles.json", "roles", "role_id"),
             "page": ("MODEL/pages.json", "pages", "page_id"),
             "journey": ("MODEL/journeys.json", "journeys", "journey_id"),
             "provider": ("MODEL/providers.json", "providers", "provider_id")}
    for kind, (rel, key, id_key) in files.items():
        try:
            doc = json.loads((root / rel).read_text(encoding="utf-8"))
        except Exception:
            continue
        vals = doc.get(key) if isinstance(doc, dict) else []
        out[kind].update(str(row.get(id_key)) for row in (vals or [])
                         if isinstance(row, dict) and row.get(id_key))
    return out


def validate(root: Path, doc: dict, prd: dict, statements: list[dict],
             tasks: list[dict], acceptance: list[dict]) -> tuple[dict[str, list[str]], dict[str, str], list[str]]:
    """Return (statement->DERs, statement->derived class, errors)."""
    errors: list[str] = []
    coverage: dict[str, list[str]] = {}
    derived_class: dict[str, str] = {}
    if not isinstance(doc, dict) or not doc:
        return coverage, derived_class, errors
    if str(doc.get("schema_version") or "") != SCHEMA_VERSION:
        errors.append(f"PRD_DERIVATION_VERSION: {doc.get('schema_version')!r}")
    if str(doc.get("status") or "").upper() not in {"REVIEWED", "APPROVED"}:
        errors.append("PRD_DERIVATION_UNREVIEWED: status must be REVIEWED/APPROVED")
    review = doc.get("review") if isinstance(doc.get("review"), dict) else {}
    if str(review.get("verdict") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}:
        errors.append("PRD_DERIVATION_REVIEW: review.verdict must be PASS/PASS_WITH_LIMITATIONS")
    if not _text(review.get("reviewer")):
        errors.append("PRD_DERIVATION_REVIEW: review.reviewer is missing")
    prd_sha = prd_index_digest(root)
    if not _text(doc.get("prd_index_sha256")):
        errors.append("PRD_DERIVATION_NO_DIGEST: prd_index_sha256 is required")
    elif _text(doc.get("prd_index_sha256")) != prd_sha:
        errors.append("PRD_DERIVATION_STALE: prd_index_sha256 does not match the PRD source index")
    known_statements = {str(s.get("statement_id")): s for s in statements}
    task_ids = {str(t.get("task_id")) for t in tasks if isinstance(t, dict)}
    gate_ids = {str(g.get("gate_id") or g.get("acceptance_id")) for g in acceptance
                if isinstance(g, dict)}
    model_ids = _model_ids(root)
    obligations = [o for o in _as_list(doc.get("obligations")) if isinstance(o, dict)]
    seen: set[str] = set()
    for row in obligations:
        did = _text(row.get("derivation_id")) or "<missing>"
        if did in seen:
            errors.append(f"PRD_DERIVATION_DUPLICATE: {did}")
        seen.add(did)
        sources = [str(x) for x in _as_list(row.get("source_statement_ids")) if str(x)]
        locators = [str(x) for x in _as_list(row.get("source_locators")) if str(x)]
        if not sources and not locators:
            errors.append(f"{did}: no source statement/locator")
        for sid in sources:
            if sid not in known_statements:
                errors.append(f"{did}: unknown statement {sid!r}")
        for locator in locators:
            problem = _locator_problem(root, locator)
            if problem:
                errors.append(f"{did}: source locator {locator!r}: {problem}")
        cls = str(row.get("class") or "").upper()
        if cls not in CLASSES:
            errors.append(f"{did}: class {cls!r} not in {sorted(CLASSES)}")
        typ = str(row.get("type") or "").upper()
        if typ not in TYPES:
            errors.append(f"{did}: type {typ!r} not in {sorted(TYPES)}")
        for key in ("title", "rule", "actor", "object", "trigger", "outcome",
                    "readback", "oracle", "rationale"):
            if not _text(row.get(key)):
                errors.append(f"{did}: missing {key}")
        if not (_text(row.get("then")) or _text(row.get("outcome"))):
            errors.append(f"{did}: missing then/outcome")
        if str(row.get("confidence") or "").upper() not in CONFIDENCE:
            errors.append(f"{did}: confidence must be HIGH/MEDIUM/LOW")
        negatives = [x for x in _as_list(row.get("negative_cases")) if isinstance(x, dict)]
        if not negatives and not _text(row.get("negative_na_reason")):
            errors.append(f"{did}: no negative_cases and no negative_na_reason")
        for case in negatives:
            if not any(_text(case.get(key)) for key in
                       ("given", "when", "then", "description", "expected")):
                errors.append(f"{did}: negative case has no given/when/then/description")
        missing_tasks = [str(x) for x in _as_list(row.get("task_ids")) if str(x) not in task_ids]
        if missing_tasks:
            errors.append(f"{did}: unknown Task(s) {missing_tasks}")
        missing_gates = [str(x) for x in _as_list(row.get("acceptance_ids")) if str(x) not in gate_ids]
        if missing_gates:
            errors.append(f"{did}: unknown acceptance(s) {missing_gates}")
        if not _as_list(row.get("task_ids")):
            errors.append(f"{did}: no Task binding")
        if not _as_list(row.get("acceptance_ids")):
            errors.append(f"{did}: no acceptance binding")
        for ref in _as_list(row.get("model_refs")):
            kind, _, ident = str(ref).partition(":")
            if kind in model_ids and ident and ident not in model_ids[kind]:
                errors.append(f"{did}: model ref {ref!r} does not resolve")
        for sid in sources:
            coverage.setdefault(sid, []).append(did)
            previous = derived_class.get(sid)
            if previous and previous != cls:
                errors.append(f"{sid}: conflicting derived classes {previous}/{cls}")
            derived_class[sid] = cls
    exclusions = [e for e in _as_list(doc.get("exclusions")) if isinstance(e, dict)]
    excluded: set[str] = set()
    for row in exclusions:
        sid = _text(row.get("source_statement_id"))
        if sid not in known_statements:
            errors.append(f"PRD_DERIVATION_EXCLUSION: unknown statement {sid!r}")
            continue
        if not _text(row.get("reason")) or not _text(row.get("owner")):
            errors.append(f"PRD_DERIVATION_EXCLUSION: {sid} needs reason/owner")
        excluded.add(sid)
    questions = [q for q in _as_list(doc.get("questions")) if isinstance(q, dict)]
    for row in questions:
        qid = _text(row.get("id")) or "<question>"
        if row.get("blocking") is True and str(row.get("status") or "").upper() != "RESOLVED":
            errors.append(f"PRD_DERIVATION_BLOCKING_QUESTION: {qid}: {_text(row.get('question'))}")
        if not _text(row.get("owner")):
            errors.append(f"PRD_DERIVATION_QUESTION_OWNER: {qid}")
    for row in _as_list(doc.get("conflicts")):
        if not isinstance(row, dict):
            continue
        if str(row.get("status") or "").upper() != "RESOLVED":
            errors.append(f"PRD_DERIVATION_CONFLICT: {_text(row.get('description')) or '<conflict>'}")
    for sid, statement in known_statements.items():
        cls = str(statement.get("class") or "UNCLASSIFIED").upper()
        if sid in excluded:
            continue
        if cls in {"MUST", "SHOULD", "COULD", "DECISION"} and sid not in coverage:
            errors.append(f"PRD_DERIVATION_COVERAGE: {sid} ({cls}) has no obligation")
        if cls == "UNCLASSIFIED" and sid not in coverage:
            errors.append(f"PRD_DERIVATION_UNCLASSIFIED: {sid} is not derived or excluded")
    return coverage, derived_class, errors


def render_md(root: Path, doc: dict, prd: dict) -> str:
    source = str((prd.get("prd") or {}).get("path") or "PRD")
    lines = [
        "# PRD derivation",
        "",
        f"> Source `{source}`; reviewed derivation contract. "
        "Generated from `construction/PRD_DERIVATION.json`; do not edit this view.",
        "",
        f"- status: {doc.get('status') or '-'}",
        f"- reviewer: {(doc.get('review') or {}).get('reviewer') or '-'}",
        f"- obligations: {len(doc.get('obligations') or [])}",
        "",
    ]
    questions = [q for q in (doc.get("questions") or []) if isinstance(q, dict)]
    if questions:
        lines += ["## Open questions", ""]
        for q in questions:
            lines.append(f"- `{q.get('id') or '-'}` blocking={q.get('blocking')} "
                         f"status={q.get('status')} owner={q.get('owner') or '-'} — "
                         f"{q.get('question') or ''}")
        lines.append("")
    exclusions = [e for e in (doc.get("exclusions") or []) if isinstance(e, dict)]
    if exclusions:
        lines += ["## Exclusions", ""]
        for e in exclusions:
            lines.append(f"- `{e.get('source_statement_id') or '-'}` "
                         f"owner={e.get('owner') or '-'} — {e.get('reason') or ''}")
        lines.append("")
    conflicts = [c for c in (doc.get("conflicts") or []) if isinstance(c, dict)]
    if conflicts:
        lines += ["## Conflicts", ""]
        for c in conflicts:
            lines.append(f"- status={c.get('status') or '-'} "
                         f"resolved_by={c.get('resolved_by') or '-'} — "
                         f"{c.get('description') or ''}")
        lines.append("")
    for row in doc.get("obligations") or []:
        if not isinstance(row, dict):
            continue
        did = row.get("derivation_id") or "-"
        sources = ", ".join(str(x) for x in (row.get("source_statement_ids") or [])) or "-"
        refs = ", ".join(str(x) for x in (row.get("model_refs") or [])) or "-"
        tasks = ", ".join(str(x) for x in (row.get("task_ids") or [])) or "-"
        gates = ", ".join(str(x) for x in (row.get("acceptance_ids") or [])) or "-"
        lines += [
            f"## {did} — {row.get('title') or ''}",
            "",
            f"- class/type: {row.get('class') or '-'} / {row.get('type') or '-'}",
            f"- source: {sources}",
            f"- rule: {row.get('rule') or ''}",
            f"- actor/object: {row.get('actor') or '-'} / {row.get('object') or '-'}",
            f"- trigger: {row.get('trigger') or '-'}",
            f"- outcome: {row.get('outcome') or '-'}",
            f"- given/when/then: {row.get('given') or '-'} / {row.get('when') or '-'} / {row.get('then') or '-'}",
            f"- negative cases: {len(row.get('negative_cases') or [])}",
            f"- readback/oracle: {row.get('readback') or '-'} / {row.get('oracle') or '-'}",
            f"- model refs: {refs}",
            f"- Task/acceptance: {tasks} / {gates}",
            f"- confidence: {row.get('confidence') or '-'}",
            f"- rationale: {row.get('rationale') or ''}",
            "",
        ]
    return "\n".join(lines)


def draft(root: Path, prd: dict, mapping: dict) -> dict:
    """A reviewable starting point, never a silent substitute for judgment."""
    statements = [s for s in (prd.get("statements") or []) if isinstance(s, dict)]
    tasks = [t for t in (mapping.get("tasks") or []) if isinstance(t, dict)]
    task_ids = {str(t.get("task_id")) for t in tasks}
    acceptance = [a for a in (mapping.get("acceptance") or []) if isinstance(a, dict)]
    gate_by_case = {}
    for gate in acceptance:
        gid = str(gate.get("acceptance_id") or gate.get("gate_id") or "")
        for case in gate.get("case_ids") or []:
            gate_by_case[str(case)] = gate
        if gate.get("task_id"):
            gate_by_case.setdefault(str(gate.get("task_id")), gate)
    obligations = []
    exclusions = []
    questions = []
    for index, statement in enumerate(statements, start=1):
        sid = str(statement.get("statement_id") or "")
        text = _text(statement.get("text"))
        locator = _text(statement.get("source_locator"))
        cls = str(statement.get("class") or "UNCLASSIFIED").upper()
        if cls not in CLASSES and cls != "UNCLASSIFIED":
            exclusions.append({"source_statement_id": sid,
                               "reason": f"{cls} statement is not a behavior obligation",
                               "owner": "planner"})
            continue
        task = str(statement.get("task_id") or "")
        cases = [str(x) for x in (statement.get("case_ids") or []) if str(x)]
        gate = next((gate_by_case.get(c) for c in cases if gate_by_case.get(c)), {})
        gate_id = str((gate or {}).get("acceptance_id") or (gate or {}).get("gate_id") or "")
        did = f"DER-{index:03d}"
        obligations.append({
            "derivation_id": did,
            "source_statement_ids": [sid] if sid else [],
            "source_locators": [locator] if locator else [],
            "class": cls if cls in CLASSES else "UNDECIDED",
            "title": text[:60] or did,
            "rule": text,
            "type": ("NFR" if re.search(r"\d+\s*(ms|秒|%|SLO|QPS)", text) else
                     "PERMISSION" if re.search(r"权限|只能|允许|禁止|角色|管理员|客服", text) else
                     "STATE" if re.search(r"状态|变为|回到|已支付|取消", text) else
                     "BEHAVIOR"),
            "actor": "",
            "object": "",
            "trigger": text,
            "outcome": text,
            "given": "",
            "when": text,
            "then": text,
            "negative_cases": [],
            "negative_na_reason": "",
            "readback": str((gate or {}).get("readback") or ""),
            "oracle": str((gate or {}).get("oracle") or ""),
            "model_refs": [],
            "task_ids": [task] if task in task_ids else [],
            "acceptance_ids": [gate_id] if gate_id else [],
            "rationale": "AUTO-DRAFT: split/interpret the source sentence and replace placeholders before review.",
            "confidence": "LOW",
        })
        if cls == "UNCLASSIFIED":
            questions.append({"id": f"Q-{index:03d}", "question": f"Decide the class and obligation for {sid}: {text}",
                              "blocking": True, "owner": "planner", "status": "OPEN"})
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "PRD_DERIVATION",
        "prd_index_sha256": prd_index_digest(root),
        "status": "DRAFT",
        "review": {"verdict": "PENDING", "reviewer": ""},
        "obligations": obligations,
        "exclusions": exclusions,
        "questions": questions,
        "conflicts": [],
        "glossary": [],
    }


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    mapping = {}
    try:
        mapping = json.loads((root / "construction/PLAN_MAPPING.json").read_text(encoding="utf-8"))
    except Exception:
        mapping = {}
    prd = prd_document(root)
    if args.draft:
        doc = draft(root, prd, mapping)
        out = root / str(mapping.get("derivation_path") or DEFAULT_PATH)
        if args.write:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "DRAFT" if args.write else "PREVIEW",
                          "path": out.relative_to(root).as_posix(),
                          "obligations": len(doc["obligations"]),
                          "questions": len(doc["questions"])}, ensure_ascii=False, indent=2))
        return 0
    doc = load(root, mapping)
    tasks = [t for t in (mapping.get("tasks") or []) if isinstance(t, dict)]
    acceptance = [a for a in (mapping.get("acceptance") or []) if isinstance(a, dict)]
    statements = [s for s in (prd.get("statements") or []) if isinstance(s, dict)]
    coverage, derived_class, errors = validate(root, doc, prd, statements, tasks, acceptance)
    print(json.dumps({"status": "FAIL" if errors else "PASS",
                      "obligations": len(doc.get("obligations") or []),
                      "covered_statements": len(coverage),
                      "errors": errors}, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
