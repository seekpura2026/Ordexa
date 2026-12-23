#!/usr/bin/env python3
"""Cognition brief, challenge and receipt for a construction package.

The mechanism is adapted from AOCI-CODE's governed cognition loop
(https://github.com/aoci-spec/aoci-code): the machine issues the scope, the
model reads the current projection, a challenge samples what it retained, and
a receipt binds the result to one exact brief and plan. This module does not
become a second source of truth and does not generate business semantics; the
brief is a derived projection of authored plan/Task/contract facts.

Adapted rules:
  * challenge size 10, pass at 80 percent, at most one identity miss;
  * core-F comparison uses Jaccard similarity over normalized tokens with a
    0.6 floor, so paraphrase passes but a different object does not;
  * a receipt is valid only for the exact brief digest and plan digest;
  * a compacted session must reload and re-attest; a receipt copied into a
    handoff is identity only, never cognition content.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

BRIEF_VERSION = "cognition-brief/v1"
CONTRACT_VERSION = "1.0"
DEFAULT_CHALLENGE_SIZE = 10
DEFAULT_PASS_PERCENT = 80
DEFAULT_MAX_IDENTITY_MISSES = 1
DEFAULT_CORE_F_SIMILARITY = 0.6
DEFAULT_CORE_RAS_SIMILARITY = 0.6


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def canonical_sha(data) -> str:
    text = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def text_sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(str(text).encode("utf-8", "surrogatepass")).hexdigest()


def number(value, default, lo=None, hi=None):
    """Contract numbers are data; invalid/NaN/inf must not crash a gate."""
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(out):
        return default
    if lo is not None and out < lo:
        return default
    if hi is not None and out > hi:
        return default
    return out


def as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(x) for x in value if str(x)]
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [str(value)]


def compact(value: str, limit: int = 360) -> str:
    value = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def bound_items(items, max_items: int, max_chars: int) -> list[str]:
    """Keep an FRAS field dense: bounded item count and bounded characters."""
    out: list[str] = []
    used = 0
    for item in as_list(items):
        text = compact(item, 120)
        if not text:
            continue
        extra = len(text) + (2 if out else 0)
        if len(out) >= max_items or used + extra > max_chars:
            break
        out.append(text)
        used += extra
    return out


def _normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return re.sub(r"\s+", " ", text).strip()


def token_set(text: str) -> set[str]:
    """Token set used by the core-F comparison.

    Space-delimited scripts contribute words; Han/Kana/Hangul runs contribute
    character bigrams because they carry no word boundary. This follows the
    AOCI-CODE calibration without copying its Go implementation.
    """
    text = _normalized(text)
    tokens: set[str] = set()
    word: list[str] = []
    ideographs: list[str] = []

    def flush_word():
        if len(word) >= 2:
            token = "".join(word).lower()
            if token not in {"the", "and", "for", "with", "from", "that", "this", "into", "over", "when"}:
                tokens.add(token)
        word.clear()

    def flush_ideographs():
        if len(ideographs) == 1:
            tokens.add(ideographs[0])
        else:
            for i in range(len(ideographs) - 1):
                tokens.add(ideographs[i] + ideographs[i + 1])
        ideographs.clear()

    for ch in text:
        if "一" <= ch <= "鿿" or "぀" <= ch <= "ヿ" or "가" <= ch <= "힯":
            flush_word()
            ideographs.append(ch)
        elif ch.isalnum():
            flush_ideographs()
            word.append(ch)
        else:
            flush_word()
            flush_ideographs()
    flush_word()
    flush_ideographs()
    return tokens


def core_f_matches(answer: str, target: str, floor: float = DEFAULT_CORE_F_SIMILARITY) -> bool:
    if not _normalized(answer) or not _normalized(target):
        return False
    if _normalized(answer) == _normalized(target):
        return True
    left, right = token_set(answer), token_set(target)
    if not left or not right:
        return False
    shared = len(left & right)
    union = len(left | right)
    return bool(union) and shared / union >= floor


def _axis_items(value) -> list[str]:
    if isinstance(value, list):
        raw = [str(x) for x in value]
    elif value is None:
        raw = []
    else:
        raw = [str(value)]
    out: list[str] = []
    for item in raw:
        for part in re.split(r"[;；\n]", item):
            text = compact(part, 240)
            if text:
                out.append(text)
    return out


def axis_matches(answer_value, target_value, floor: float = DEFAULT_CORE_RAS_SIMILARITY):
    """Recall and precision of the target R/A/S items in one answer axis.

    Recall proves the axis was read; precision keeps a union of every object's
    axes from passing as one object's answer. ``None`` means the target axis is
    empty and is not scored.
    """
    expected = _axis_items(target_value)
    if not expected:
        return None
    given = _axis_items(answer_value)
    # One answer item can evidence at most one target: a single concatenated
    # string containing every object's axes must not count as N items.
    used: set[int] = set()
    hits = 0
    for target in expected:
        for index, item in enumerate(given):
            if index in used:
                continue
            if core_f_matches(item, target, floor) or _normalized(target) in _normalized(item):
                used.add(index)
                hits += 1
                break
    recall = hits / len(expected)
    precision = min(1.0, (hits / len(given))) if given else 0.0
    return {"recall": recall, "precision": precision, "hits": hits,
            "expected": len(expected), "given": len(given)}


def _acceptance_index(root: Path) -> dict[str, dict]:
    for rel in ("EXECUTION/ACCEPTANCE.json", "construction/effective-plan.json"):
        doc = load(root / rel, {}) or {}
        rows = doc.get("gates") or doc.get("acceptance") or []
        if isinstance(rows, list) and rows:
            return {
                str(row.get("acceptance_id") or row.get("gate_id")): row
                for row in rows
                if isinstance(row, dict) and (row.get("acceptance_id") or row.get("gate_id"))
            }
    return {}


def _contract_index(root: Path) -> list[dict]:
    rows: list[dict] = []
    registry = load(root / "CURRENT_SPEC/CONTRACT_REGISTRY.json", {}) or {}
    registry = registry if isinstance(registry, dict) else {}
    for entry in (registry.get("contracts") or []):
        if not isinstance(entry, dict) or not entry.get("path"):
            continue
        rel = str(entry["path"])
        unsafe = rel.startswith("/") or ".." in Path(rel).parts
        path = root / rel
        if not unsafe:
            try:
                path.resolve().relative_to(root.resolve())
            except ValueError:
                unsafe = True
        if unsafe:
            status = "UNSAFE_PATH"
        elif not path.is_file():
            status = "MISSING"
        else:
            status = f"sha256={text_sha(path.read_text(encoding='utf-8', errors='replace'))}"
        rows.append({
            "object_id": f"CONTRACT:{rel}",
            "kind": "CONTRACT",
            "title": compact(rel, 80),
            "F": compact(f"Shared contract ({entry.get('kind') or 'CONTRACT'}) owned by "
                         f"{', '.join(str(x) for x in (entry.get('owner_tasks') or [])) or 'unassigned'}", 160),
            "R": bound_items(as_list(entry.get("owner_tasks")), 16, 400),
            "A": [rel],
            "S": bound_items([f"status={entry.get('status') or 'DRAFT'}",
                              f"authority={entry.get('authority') or 'UNKNOWN'}",
                              status], 6, 400),
            "source_refs": [] if (unsafe or status == "MISSING") else [rel],
        })
    for base in ("CURRENT_SPEC/domains", "contracts/current"):
        folder = root / base
        if not folder.is_dir():
            continue
        for manifest_path in sorted(folder.glob("*/manifest.json")):
            try:
                manifest = load(manifest_path, {}) or {}
            except Exception:
                manifest = {}
            domain_id = str(manifest.get("domain_id") or manifest_path.parent.name)
            rows.append({
                "object_id": f"DOMAIN:{domain_id}",
                "kind": "DOMAIN",
                "title": compact(str(manifest.get("title") or manifest.get("name") or domain_id), 80),
                "F": compact(f"Authoritative contract pack for {domain_id}"
                             + (f" ({manifest.get('authority')})" if manifest.get("authority") else ""), 160),
                "R": bound_items(as_list([manifest.get("authority")]) + as_list(manifest.get("owner_tasks")), 8, 360),
                "A": bound_items(as_list([str(manifest_path.relative_to(root))]), 6, 400),
                "S": bound_items(as_list([f"status={manifest.get('status') or 'DRAFT'}",
                                          f"review={((manifest.get('review_status') or {}).get('status')) or 'NOT_REVIEWED'}"]), 8, 600),
                "source_refs": [str(manifest_path.relative_to(root))],
            })
    return rows


def _source_hashes(root: Path, refs: list[str]) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for ref in refs:
        path = root / ref
        if path.is_file():
            try:
                hashes[ref] = text_sha(path.read_text(encoding="utf-8"))
            except Exception:
                hashes[ref] = "UNREADABLE"
    return hashes


def build_brief(root: Path, starts: list[dict], tasks: list[dict], start_id: str,
                contract: dict | None = None) -> dict:
    """Build one deterministic, scoped cognition brief for a START."""
    contract = contract if isinstance(contract, dict) else {}
    start = next((s for s in starts if str(s.get("start_id")) == start_id), None)
    if not start:
        raise ValueError(f"unknown START {start_id}")
    gates = _acceptance_index(root)
    members = [t for t in tasks if str(t.get("task_id")) in {str(x) for x in (start.get("task_ids") or [])}
               or str(t.get("start_id")) == start_id]
    objects: list[dict] = []

    def add(obj: dict):
        clean = {k: v for k, v in obj.items() if v not in (None, "", [], {})}
        refs = as_list(clean.get("source_refs"))
        if refs:
            clean["source_sha256"] = _source_hashes(root, refs)
        if clean.get("object_id") not in {o.get("object_id") for o in objects}:
            objects.append(clean)

    add({
        "object_id": str(start.get("start_id")),
        "kind": "START",
        "title": compact(str(start.get("title") or start_id), 80),
        "F": compact(str(start.get("objective") or start.get("title") or start_id), 160),
        "R": bound_items(as_list(start.get("depends_on")) + as_list(start.get("shared_contracts"))
                         + as_list(start.get("integration_journeys")), 8, 360),
        "A": bound_items(as_list(start.get("task_ids")) + as_list(start.get("gates") or start.get("stage_gates")), 6, 400),
        "S": bound_items(as_list([f"risk={start.get('risk')}"] if start.get("risk") else [])
                         + as_list([f"stop={start.get('stop_boundary')}"] if start.get("stop_boundary") else [])
                         + as_list([f"out_of_scope={x}" for x in (start.get("out_of_scope") or [])]), 8, 600),
        "source_refs": [f"construction/starts/{start_id}.md"],
    })
    for task in sorted(members, key=lambda x: str(x.get("task_id"))):
        tid = str(task.get("task_id"))
        gate_ids = [str(x) for x in (task.get("acceptance_ids") or [])]
        gate_rows = [gates.get(g) for g in gate_ids if gates.get(g)]
        api = list(gate_ids)
        for row in gate_rows[:2]:
            if row.get("command"):
                api.append(str(row.get("command")))
            if row.get("oracle"):
                api.append("oracle: " + str(row.get("oracle")))
        add({
            "object_id": tid,
            "kind": "TASK",
            "title": compact(str(task.get("title") or tid), 80),
            "F": compact(str(task.get("observable_outcome") or task.get("title") or tid), 160),
            "R": bound_items(as_list(task.get("depends_on")) + as_list(task.get("domain_objects"))
                             + as_list(task.get("provider_ids")) + as_list(task.get("route_ids"))
                             + as_list(task.get("source_requirements"))[:3], 8, 360),
            "A": bound_items(as_list(task.get("write_paths")) + as_list(task.get("test_paths")) + api, 32, 1600),
            "S": bound_items(as_list(task.get("acceptance_invariants"))
                             + as_list([f"rollback={task.get('rollback_or_recovery')}"] if task.get("rollback_or_recovery") else [])
                             + as_list([f"stop={task.get('stop_boundary')}"] if task.get("stop_boundary") else []), 8, 600),
            "source_refs": [str(task.get("capsule_path") or f"construction/tasks/{tid}.md")],
        })
    # MODEL cognition: include only the model entries referenced by this
    # START's Tasks. MODEL JSON remains the source; this is a derived view.
    model_path = root / "MODEL/COGNITION.json"
    model_doc = load(model_path, {}) if model_path.is_file() else {}
    if not isinstance(model_doc, dict):
        model_doc = {}
    model_files = sorted((root / "MODEL").glob("*.json")) if (root / "MODEL").is_dir() else []
    app_path = root / "MODEL/APPLICABILITY.json"
    app_doc = load(app_path, {}) if app_path.is_file() else {}
    app_review = app_doc.get("review") if isinstance(app_doc, dict) and isinstance(app_doc.get("review"), dict) else {}
    model_na = (isinstance(app_doc, dict)
                and str(app_doc.get("model_decision") or "").upper() == "NOT_APPLICABLE"
                and str(app_review.get("verdict") or "").upper() in {"PASS", "PASS_WITH_LIMITATIONS"}
                and bool(str(app_review.get("reviewer") or "").strip()))
    if model_files and not model_path.is_file() and not model_na:
        raise ValueError("MODEL_COGNITION_NOT_ALIGNED:MISSING")
    model_status = None
    if model_path.is_file():
        try:
            here = str(Path(__file__).resolve().parent)
            if here not in sys.path:
                sys.path.insert(0, here)
            import model_index  # noqa: PLC0415
            model_status = model_index.check(root).get("status")
        except Exception:
            model_status = "INVALID"
        if model_status != "ALIGNED":
            # Never project model entries from a stale/tampered index: the
            # brief would look authoritative while contradicting MODEL/.
            model_doc = {}
    model_entries = {}
    for entry in (model_doc.get("entries") or []):
        if not isinstance(entry, dict) or not entry.get("entry_id"):
            continue
        if str(entry["entry_id"]) in model_entries:
            raise ValueError(f"MODEL_COGNITION_DUPLICATE:{entry['entry_id']}")
        model_entries[str(entry["entry_id"])] = entry
    unresolved_model_refs = []
    refs = []
    for task in members:
        refs.extend(as_list(task.get("model_refs")))
        refs.extend(as_list(task.get("business_object")))
        refs.extend(as_list(task.get("transaction_boundary")))
        for raw in as_list(task.get("index_ref")):
            text = str(raw)
            if "#" in text:
                prefix, frag = text.split("#", 1)
                refs.append(frag if prefix.endswith("MODEL/COGNITION.json") else text)
            else:
                refs.append(text)
    refs = list(dict.fromkeys(str(x) for x in refs if str(x)))
    if model_entries:
        for ref in refs:
            row = model_entries.get(ref)
            if not row:
                unresolved_model_refs.append(ref)
                continue
            add({
                "object_id": f"MODEL:{ref}", "kind": f"MODEL_{row.get('kind') or 'OBJECT'}",
                "title": compact(str(row.get("title") or ref), 80),
                "F": compact(str(row.get("F") or ""), 160),
                "R": bound_items(row.get("R") or [], 8, 360),
                "A": bound_items(row.get("A") or [], 6, 400),
                "S": bound_items(row.get("S") or [], 8, 600),
                "source_refs": [str(row.get("source_ref") or "MODEL/COGNITION.json")],
            })
    else:
        unresolved_model_refs.extend(refs)

    # Domain contracts are shared objects; include only those named by a member
    # Task so the brief stays scoped to this START.
    named_domains = {str(x) for t in members for x in (t.get("domain_objects") or [])}
    for row in _contract_index(root):
        domain_id = row["object_id"].split(":", 1)[1]
        if domain_id in named_domains or row["object_id"] in named_domains:
            add(row)
    plan_digest = ""
    for rel in ("construction/effective-plan.json", "EXECUTION/STATE.json"):
        doc = load(root / rel, {}) or {}
        if doc.get("plan_digest"):
            plan_digest = str(doc["plan_digest"])
            break
    header = {
        "schema_version": CONTRACT_VERSION,
        "brief_version": BRIEF_VERSION,
        "start_id": start_id,
        "plan_digest": plan_digest,
        "authority": "DERIVED_PROJECTION_NOT_SOURCE",
        "objects": objects,
    }
    if model_doc:
        header["model_source_digest"] = model_doc.get("source_digest")
        header["model_index_digest"] = model_doc.get("index_digest")
    if model_status and model_status != "ALIGNED":
        header["model_cognition_status"] = model_status
    if unresolved_model_refs:
        header["unresolved_model_refs"] = sorted(set(unresolved_model_refs))
    source_rows = []
    for obj in objects:
        for ref, digest in sorted((obj.get("source_sha256") or {}).items()):
            source_rows.append(f"{ref}:{digest}")
    header["source_digest"] = canonical_sha(source_rows)
    header["brief_digest"] = canonical_sha(header)
    return header


PACKAGE_BRIEF_VERSION = "cognition-package/v1"

CODE_BRIEF_VERSION = "cognition-code/v1"


def build_code_brief(root: Path, starts: list[dict], tasks: list[dict], start_id: str,
                     contract: dict | None = None) -> dict:
    """START brief plus source files inside the START's Task write/test scopes."""
    brief = build_brief(root, starts, tasks, start_id, contract)
    brief["brief_version"] = CODE_BRIEF_VERSION
    brief["scope"] = "CODE"
    start = next((s for s in starts if str(s.get("start_id")) == start_id), {})
    members = [t for t in tasks if str(t.get("task_id")) in
               {str(x) for x in (start.get("task_ids") or [])} or str(t.get("start_id")) == start_id]
    scopes = []
    for task in members:
        scopes.extend(str(x) for x in as_list(task.get("write_paths")))
        scopes.extend(str(x) for x in as_list(task.get("test_paths")))
    for scope in scopes:
        if scope.startswith("/") or ".." in Path(scope).parts:
            raise ValueError(f"CODE_SCOPE_INVALID:{scope}")
    scopes = sorted({s.rstrip("/") for s in scopes if s})
    index_path = root / "EXECUTION/CODE_COGNITION.json"
    index = load(index_path, {})
    index = index if isinstance(index, dict) else {}
    if not index:
        brief["code_status"] = "NOT_INDEXED"
        brief["brief_digest"] = canonical_sha({k: v for k, v in brief.items() if k != "brief_digest"})
        return brief
    if (not isinstance(index.get("files"), list)
            or index.get("digest") != text_sha(json.dumps(index["files"], ensure_ascii=False,
                                                          sort_keys=True, separators=(",", ":")))):
        raise ValueError("CODE_INDEX_INVALID")
    files = []
    seen_paths = set()
    for row in (index.get("files") or []):
        if not isinstance(row, dict) or not row.get("path"):
            continue
        path = str(row["path"])
        if path in seen_paths:
            raise ValueError(f"CODE_INDEX_DUPLICATE:{path}")
        seen_paths.add(path)
        if not scopes:
            continue
        if not any(path == s or path.startswith(s + "/") for s in scopes):
            continue
        live = (root / path).resolve()
        try:
            live.relative_to(root.resolve())
        except ValueError:
            raise ValueError(f"CODE_INDEX_ESCAPE:{path}")
        if not live.is_file() or text_sha(live.read_text(encoding="utf-8", errors="replace")) != row.get("sha256"):
            raise ValueError(f"CODE_INDEX_STALE:{path}")
        files.append(row)
    brief["code_index_digest"] = index.get("digest")
    brief["code_status"] = "INDEXED" if scopes else "NO_SCOPE"
    if not files:
        brief["objects"].append({
            "object_id": "CODE:none", "kind": "CODE_FILE",
            "title": "no indexed source under Task scopes",
            "F": ("This START has no Task write/test scopes." if not scopes
                  else "No indexed source file is inside this START's Task write/test scopes."),
            "R": [], "A": [], "S": [f"code_status={brief['code_status']}"],
            "source_refs": ["EXECUTION/CODE_COGNITION.json"],
        })
    for row in files:
        path = str(row["path"])
        symbols = [s.get("name") for s in (row.get("symbols") or []) if isinstance(s, dict) and s.get("name")]
        brief["objects"].append({
            "object_id": f"CODE:{path}", "kind": "CODE_FILE", "title": path,
            "F": compact(f"{row.get('language') or 'source'} file {path}; symbols: "
                         f"{', '.join(symbols[:8]) or 'none'}", 200),
            "R": bound_items(row.get("imports") or [], 16, 600),
            "A": bound_items(symbols, 32, 1200),
            "S": bound_items([f"sha256={row.get('sha256')}", f"lines={row.get('lines')}",
                              f"test={bool(row.get('is_test'))}",
                              f"parse_error={bool(row.get('parse_error'))}"], 8, 500),
            "source_refs": [path],
        })
    source_rows = []
    for obj in brief["objects"]:
        for ref, digest in sorted((obj.get("source_sha256") or {}).items()):
            source_rows.append(f"{ref}:{digest}")
    brief["source_digest"] = canonical_sha(source_rows)
    brief["brief_digest"] = canonical_sha({k: v for k, v in brief.items() if k != "brief_digest"})
    return brief





def build_package_brief(root: Path, starts: list[dict], tasks: list[dict],
                        contract: dict | None = None) -> dict:
    """Build the whole-package cognition brief.

    The START brief is scoped to one START; this projection covers every START,
    Task, MODEL entry and shared contract, so a worker cannot prove knowledge of
    only its own slice while missing cross-START obligations.
    """
    contract = contract if isinstance(contract, dict) else {}
    objects: list[dict] = []

    def add(obj: dict):
        clean = {k: v for k, v in obj.items() if v not in (None, "", [], {})}
        refs = as_list(clean.get("source_refs"))
        if refs:
            clean["source_sha256"] = _source_hashes(root, refs)
        if clean.get("object_id") not in {o.get("object_id") for o in objects}:
            objects.append(clean)

    effective = load(root / "construction/effective-plan.json", {}) or {}
    effective = effective if isinstance(effective, dict) else {}
    package = effective.get("package") if isinstance(effective.get("package"), dict) else {}
    add({
        "object_id": "PACKAGE",
        "kind": "PACKAGE",
        "title": compact(str(package.get("name") or "Whole package"), 80),
        "F": compact(str(effective.get("system_objective") or "Execute the package START by START without losing cross-START obligations"), 200),
        "R": bound_items([str(s.get("start_id")) for s in starts], 64, 2000),
        "A": bound_items([str(t.get("task_id")) for t in tasks], 64, 2000),
        "S": bound_items([f"plan_digest={effective.get('plan_digest')}",
                          f"starts={len(starts)}", f"tasks={len(tasks)}"], 8, 400),
        "source_refs": ["construction/effective-plan.json"],
    })
    for start in sorted(starts, key=lambda x: str(x.get("start_id"))):
        sid = str(start.get("start_id"))
        add({
            "object_id": f"START:{sid}", "kind": "START",
            "title": compact(str(start.get("title") or sid), 80),
            "F": compact(str(start.get("objective") or start.get("title") or sid), 160),
            "R": bound_items(as_list(start.get("depends_on")) + as_list(start.get("shared_contracts"))
                             + as_list(start.get("integration_journeys")), 8, 360),
            "A": bound_items(as_list(start.get("task_ids")) + as_list(start.get("gates") or start.get("stage_gates")), 6, 400),
            "S": bound_items(([f"risk={start.get('risk')}"] if start.get("risk") else [])
                             + ([f"stop={start.get('stop_boundary')}"] if start.get("stop_boundary") else [])
                             + [f"out_of_scope={x}" for x in (start.get("out_of_scope") or [])], 8, 600),
            "source_refs": [f"construction/starts/{sid}.md"],
        })
    for task in sorted(tasks, key=lambda x: str(x.get("task_id"))):
        tid = str(task.get("task_id"))
        add({
            "object_id": f"TASK:{tid}", "kind": "TASK",
            "title": compact(str(task.get("title") or tid), 80),
            "F": compact(str(task.get("observable_outcome") or task.get("title") or tid), 160),
            "R": bound_items(as_list(task.get("depends_on")) + as_list(task.get("domain_objects"))
                             + as_list(task.get("provider_ids")) + as_list(task.get("route_ids"))
                             + ([str(task.get("business_object"))] if task.get("business_object") else [])
                             + ([str(task.get("transaction_boundary"))] if task.get("transaction_boundary") else []), 32, 1200),
            "A": bound_items(as_list(task.get("write_paths")) + as_list(task.get("test_paths")), 32, 1600),
            "S": bound_items(as_list(task.get("acceptance_invariants")), 32, 1600),
            "source_refs": [str(task.get("capsule_path") or f"construction/tasks/{tid}.md")],
        })
    model_path = root / "MODEL/COGNITION.json"
    model_doc = load(model_path, {}) if model_path.is_file() else {}
    if not isinstance(model_doc, dict):
        model_doc = {}
    model_files = sorted((root / "MODEL").glob("*.json")) if (root / "MODEL").is_dir() else []
    app_path = root / "MODEL/APPLICABILITY.json"
    app_doc = load(app_path, {}) if app_path.is_file() else {}
    app_review = app_doc.get("review") if isinstance(app_doc, dict) and isinstance(app_doc.get("review"), dict) else {}
    model_na = (isinstance(app_doc, dict)
                and str(app_doc.get("model_decision") or "").upper() == "NOT_APPLICABLE"
                and str(app_review.get("verdict") or "").upper() in {"PASS", "PASS_WITH_LIMITATIONS"}
                and bool(str(app_review.get("reviewer") or "").strip()))
    if model_files and not model_path.is_file() and not model_na:
        raise ValueError("MODEL_COGNITION_NOT_ALIGNED:MISSING")
    model_status = None
    if model_path.is_file():
        try:
            here = str(Path(__file__).resolve().parent)
            if here not in sys.path:
                sys.path.insert(0, here)
            import model_index  # noqa: PLC0415
            model_status = model_index.check(root).get("status")
        except Exception:
            model_status = "INVALID"
        if model_status != "ALIGNED":
            raise ValueError(f"MODEL_COGNITION_NOT_ALIGNED:{model_status}")
    seen_model_ids = set()
    for row in (model_doc.get("entries") or []):
        if not isinstance(row, dict) or not row.get("entry_id"):
            continue
        if str(row["entry_id"]) in seen_model_ids:
            raise ValueError(f"MODEL_COGNITION_DUPLICATE:{row['entry_id']}")
        seen_model_ids.add(str(row["entry_id"]))
        add({
            "object_id": f"MODEL:{row['entry_id']}", "kind": f"MODEL_{row.get('kind') or 'OBJECT'}",
            "title": compact(str(row.get("title") or row["entry_id"]), 80),
            "F": compact(str(row.get("F") or ""), 160),
            "R": bound_items(row.get("R") or [], 8, 360),
            "A": bound_items(row.get("A") or [], 6, 400),
            "S": bound_items(row.get("S") or [], 8, 600),
            "source_refs": [str(row.get("source_ref") or "MODEL/COGNITION.json")],
        })
    for row in _contract_index(root):
        add(row)
    code_path = root / "EXECUTION/CODE_COGNITION.json"
    code_doc = load(code_path, {})
    if isinstance(code_doc, dict) and isinstance(code_doc.get("files"), list):
        for row in code_doc["files"]:
            if not isinstance(row, dict) or not row.get("path"):
                continue
            path = str(row["path"])
            live = (root / path).resolve()
            try:
                live.relative_to(root.resolve())
            except ValueError:
                raise ValueError(f"CODE_INDEX_ESCAPE:{path}")
            if not live.is_file() or text_sha(live.read_text(encoding="utf-8-sig", errors="replace")) != row.get("sha256"):
                raise ValueError(f"CODE_INDEX_STALE:{path}")
            symbols = [s.get("name") for s in (row.get("symbols") or [])
                       if isinstance(s, dict) and s.get("name")]
            add({
                "object_id": f"CODE:{path}", "kind": "CODE_FILE", "title": path,
                "F": compact(f"{row.get('language') or 'source'} file {path}; symbols: "
                             f"{', '.join(symbols[:8]) or 'none'}", 200),
                "R": bound_items(row.get("imports") or [], 16, 600),
                "A": bound_items(symbols, 32, 1200),
                "S": bound_items([f"sha256={row.get('sha256')}", f"lines={row.get('lines')}",
                                  f"test={bool(row.get('is_test'))}",
                              f"parse_error={bool(row.get('parse_error'))}"], 8, 500),
                "source_refs": [path],
            })
    header = {
        "schema_version": CONTRACT_VERSION,
        "brief_version": PACKAGE_BRIEF_VERSION,
        "scope": "PACKAGE",
        "start_id": "PACKAGE",
        "plan_digest": str(effective.get("plan_digest") or ""),
        "authority": "DERIVED_PROJECTION_NOT_SOURCE",
        "objects": objects,
    }
    if model_doc:
        header["model_source_digest"] = model_doc.get("source_digest")
        header["model_index_digest"] = model_doc.get("index_digest")
    if isinstance(code_doc, dict) and code_doc.get("digest"):
        header["code_index_digest"] = code_doc.get("digest")
    if model_status and model_status != "ALIGNED":
        header["model_cognition_status"] = model_status
    source_rows = []
    for obj in objects:
        for ref, digest in sorted((obj.get("source_sha256") or {}).items()):
            source_rows.append(f"{ref}:{digest}")
    header["source_digest"] = canonical_sha(source_rows)
    header["brief_digest"] = canonical_sha(header)
    return header


def brief_text(brief: dict) -> str:
    lines = [
        f"# COGNITION BRIEF — {brief.get('start_id')}",
        f"brief_version: {brief.get('brief_version')}",
        f"scope: {brief.get('scope') or 'START'}",
        f"code_status: {brief.get('code_status') or '-'}",
        f"code_index_digest: {brief.get('code_index_digest') or '-'}",
        f"plan_digest: {brief.get('plan_digest')}",
        f"brief_digest: {brief.get('brief_digest')}",
        f"model_index_digest: {brief.get('model_index_digest') or '-'}",
        f"scope: {brief.get('start_id')}",
        "authority: DERIVED_PROJECTION_NOT_SOURCE — the plan, Task capsules and contracts are truth;",
        "           this brief is a compact projection and never overrides them.",
        "",
        "Read every object below before acting. A compacted session must reload this brief and",
        "re-attest; a summary or receipt copied into a handoff is not cognition.",
        "",
    ]
    for obj in brief.get("objects") or []:
        lines.append(f"## {obj.get('object_id')} [{obj.get('kind')}] {obj.get('title') or ''}".rstrip())
        lines.append(f"F: {obj.get('F') or '-'}")
        lines.append("R: " + ("; ".join(as_list(obj.get("R"))) or "-"))
        lines.append("A: " + ("; ".join(as_list(obj.get("A"))) or "-"))
        lines.append("S: " + ("; ".join(as_list(obj.get("S"))) or "-"))
        for ref, digest in sorted((obj.get("source_sha256") or {}).items()):
            lines.append(f"source: {ref}@{str(digest).replace('sha256:', '')[:12]}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def challenge_sample(brief: dict, contract: dict | None = None) -> list[dict]:
    """The canonical sample for this brief; challenge contents must match it."""
    contract = contract if isinstance(contract, dict) else {}
    size = int(number(contract.get("challenge_size"), DEFAULT_CHALLENGE_SIZE, 1, 100000))
    objects = [o for o in (brief.get("objects") or []) if o.get("object_id")]
    if not objects:
        raise ValueError("cognition brief has no objects")
    digest = str(brief.get("brief_digest") or "")
    ranked = sorted(objects, key=lambda o: hashlib.sha256(f"{digest}:{o['object_id']}".encode("utf-8")).hexdigest())
    return ranked[: min(max(1, size), len(ranked))]


def make_challenge(brief: dict, contract: dict | None = None, brief_sha256: str = "") -> dict:
    picked = challenge_sample(brief, contract)
    digest = str(brief.get("brief_digest") or "")
    challenge = {
        "schema_version": CONTRACT_VERSION,
        "challenge_id": "COG-" + secrets.token_hex(12),
        "start_id": brief.get("start_id"),
        "brief_digest": digest,
        "brief_sha256": brief_sha256,
        "plan_digest": brief.get("plan_digest"),
        "objects": [{"object_id": o["object_id"], "kind": o.get("kind")} for o in picked],
        "axes": ["R", "A", "S"],
    }
    challenge["challenge_digest"] = canonical_sha(challenge)
    return challenge


def grade_challenge(brief: dict, challenge: dict, answers: dict, contract: dict | None = None) -> dict:
    contract = contract if isinstance(contract, dict) else {}
    pass_percent = number(contract.get("pass_percent"), DEFAULT_PASS_PERCENT, 0, 100)
    max_misses = int(number(contract.get("max_identity_misses"), DEFAULT_MAX_IDENTITY_MISSES, 0, 1000000))
    floor = number(contract.get("core_f_similarity"), DEFAULT_CORE_F_SIMILARITY, 0, 1)
    ras_floor = number(contract.get("core_ras_similarity"), DEFAULT_CORE_RAS_SIMILARITY, 0, 1)
    expected = {o["object_id"]: o for o in (brief.get("objects") or [])
                if isinstance(o, dict) and o.get("object_id")}
    answer_rows = answers.get("answers") if isinstance(answers, dict) else []
    answer_rows = answer_rows if isinstance(answer_rows, list) else []
    by_id = {str(a.get("object_id")): a for a in answer_rows if isinstance(a, dict)}
    challenge_objects = [o for o in (challenge.get("objects") or []) if isinstance(o, dict)]
    total = len(challenge_objects)
    passed = 0
    identity_misses = 0
    axis_values: list[float] = []
    axis_objects = 0
    axis_objects_failed = 0
    details = []
    for obj in challenge_objects:
        oid = str(obj.get("object_id"))
        target = expected.get(oid) or {}
        answer = by_id.get(oid)
        if not answer:
            identity_misses += 1
            details.append({"object_id": oid, "result": "MISSING"})
            continue
        if str(answer.get("object_id")) != oid:
            identity_misses += 1
            details.append({"object_id": oid, "result": "IDENTITY_MISMATCH"})
            continue
        core_f = str(answer.get("core_f") or answer.get("F") or "")
        f_ok = core_f_matches(core_f, str(target.get("F") or ""), floor)
        axes = {}
        axes_ok = True
        object_has_axis = False
        for axis in ("R", "A", "S"):
            matched = axis_matches(
                answer.get(axis) if answer.get(axis) is not None else answer.get(axis.lower()),
                target.get(axis), ras_floor)
            if matched is None:
                axes[axis] = None
                continue
            object_has_axis = True
            axes[axis] = {"recall": round(matched["recall"], 4),
                          "precision": round(matched["precision"], 4),
                          "hits": matched["hits"], "expected": matched["expected"],
                          "given": matched["given"]}
            axis_values.append(matched["recall"])
            if matched["recall"] < ras_floor or matched["precision"] < ras_floor:
                axes_ok = False
        if object_has_axis:
            axis_objects += 1
            if not axes_ok:
                axis_objects_failed += 1
        if f_ok and axes_ok:
            passed += 1
            details.append({"object_id": oid, "result": "PASS", "axes": axes})
        elif not f_ok:
            details.append({"object_id": oid, "result": "CORE_F_MISMATCH", "axes": axes})
        else:
            details.append({"object_id": oid, "result": "CORE_RAS_MISMATCH", "axes": axes})
    percent = (100.0 * passed / total) if total else 0.0
    ras_percent = (100.0 * sum(axis_values) / len(axis_values)) if axis_values else None
    require_ras = contract.get("require_ras") is not False
    reliable = (total > 0 and percent >= pass_percent and identity_misses <= max_misses
                and (not require_ras or (axis_objects > 0 and axis_objects_failed == 0)))
    return {
        "challenge_total": total,
        "challenge_passed": passed,
        "identity_misses": identity_misses,
        "coverage_percent": round(percent, 2),
        "ras_percent": round(ras_percent, 2) if ras_percent is not None else None,
        "ras_floor": ras_floor,
        "ras_objects": axis_objects,
        "ras_objects_failed": axis_objects_failed,
        "require_ras": require_ras,
        "result": "RELIABLE" if reliable else "UNCERTAIN",
        "details": details,
    }


def receipts_path(root: Path) -> Path:
    return root / "EXECUTION/COGNITION_RECEIPTS.json"


def load_receipts(root: Path) -> dict:
    doc = load(receipts_path(root), {}) or {}
    if not isinstance(doc, dict):
        doc = {}
    doc.setdefault("schema_version", CONTRACT_VERSION)
    doc.setdefault("generation", 0)
    doc.setdefault("receipts", [])
    return doc


def save_receipts(root: Path, doc: dict) -> None:
    path = receipts_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


MAX_RECEIPTS = 1000
MAX_RECEIPTS_PER_KEY = 50


def append_receipt(root: Path, receipt: dict) -> dict:
    doc = load_receipts(root)
    doc["generation"] = int(doc.get("generation") or 0) + 1
    receipt = dict(receipt)
    receipt["generation"] = doc["generation"]
    rows = [r for r in (doc.get("receipts") or []) if isinstance(r, dict)]
    rows.append(receipt)
    # Keep a bounded history per scope/start; unrelated receipts must not evict
    # a valid START or PACKAGE receipt.
    keep: list[dict] = []
    counts: dict[str, int] = {}
    for row in reversed(rows):
        key = f"{row.get('scope') or ('PACKAGE' if row.get('start_id') == 'PACKAGE' else 'START')}:{row.get('start_id')}"
        counts[key] = counts.get(key, 0) + 1
        if counts[key] <= MAX_RECEIPTS_PER_KEY:
            keep.append(row)
    doc["receipts"] = list(reversed(keep))
    save_receipts(root, doc)
    return receipt


def valid_receipt(root: Path, start_id: str, brief: dict, contract: dict | None = None) -> dict | None:
    contract = contract if isinstance(contract, dict) else {}
    doc = load_receipts(root)
    wanted_brief = str(brief.get("brief_digest") or "")
    wanted_plan = str(brief.get("plan_digest") or "")
    for receipt in reversed(doc.get("receipts") or []):
        if not isinstance(receipt, dict):
            continue
        if str(receipt.get("start_id")) != start_id:
            continue
        want_scope = ("PACKAGE" if (brief.get("scope") == "PACKAGE"
                                    or brief.get("brief_version") == PACKAGE_BRIEF_VERSION) else "START")
        have_scope = str(receipt.get("scope") or ("PACKAGE" if str(receipt.get("start_id")) == "PACKAGE" else "START"))
        if have_scope != want_scope:
            continue
        if str(receipt.get("brief_digest")) != wanted_brief:
            continue
        if wanted_plan and str(receipt.get("plan_digest")) != wanted_plan:
            continue
        if brief.get("model_index_digest") and str(receipt.get("model_index_digest") or "") != str(brief.get("model_index_digest")):
            continue
        if str(receipt.get("result")).upper() != "RELIABLE":
            continue
        try:
            total = int(receipt.get("challenge_total") or 0)
            passed = int(receipt.get("challenge_passed") or 0)
            misses = int(receipt.get("identity_misses") or 0)
        except (TypeError, ValueError, OverflowError):
            continue
        pass_percent = number(contract.get("pass_percent"), 80, 0, 100)
        max_misses = int(number(contract.get("max_identity_misses"), 1, 0, 1000000))
        if total < 1 or passed * 100.0 / total < pass_percent or misses > max_misses:
            continue
        if not receipt.get("challenge_digest"):
            continue
        ap = receipt.get("attestation_path")
        if not ap:
            continue
        rel = Path(str(ap))
        if rel.is_absolute() or ".." in rel.parts:
            continue
        record_path = (root / rel).resolve()
        try:
            record_path.relative_to(root.resolve())
        except ValueError:
            continue
        if not record_path.is_file():
            continue
        record = load(record_path, {})
        if not isinstance(record, dict) or canonical_sha(record) != str(receipt.get("attestation_digest")):
            continue
        challenge = record.get("challenge") if isinstance(record.get("challenge"), dict) else {}
        answers = record.get("answers") if isinstance(record.get("answers"), dict) else {}
        if str(challenge.get("challenge_id")) != str(receipt.get("challenge_id")):
            continue
        if str(challenge.get("challenge_digest")) != str(receipt.get("challenge_digest")):
            continue
        challenge_body = {k: v for k, v in challenge.items() if k != "challenge_digest"}
        if not challenge.get("challenge_digest") or canonical_sha(challenge_body) != str(challenge.get("challenge_digest")):
            continue
        if str(challenge.get("brief_digest") or "") != str(brief.get("brief_digest") or ""):
            continue
        if str(challenge.get("plan_digest") or "") != str(brief.get("plan_digest") or ""):
            continue
        expected_ids = {str(o.get("object_id")) for o in (brief.get("objects") or []) if isinstance(o, dict)}
        challenge_ids = [str(o.get("object_id")) for o in (challenge.get("objects") or []) if isinstance(o, dict)]
        if not challenge_ids or len(set(challenge_ids)) != len(challenge_ids) or not set(challenge_ids) <= expected_ids:
            continue
        try:
            sample_ids = {str(o.get("object_id")) for o in challenge_sample(brief, contract)}
        except ValueError:
            continue
        if set(challenge_ids) != sample_ids:
            continue
        minimum = min(int(number(contract.get("challenge_size"), 10, 1, 100000)), len(expected_ids))
        if len(challenge_ids) < minimum:
            continue
        if str(challenge.get("brief_sha256") or "") != text_sha(brief_text(brief)):
            continue
        regraded = grade_challenge(brief, challenge, answers, contract)
        if regraded.get("result") != "RELIABLE":
            continue
        if int(receipt.get("challenge_total") or 0) != int(regraded.get("challenge_total") if regraded.get("challenge_total") is not None else -1):
            continue
        if int(receipt.get("challenge_passed") or 0) != int(regraded.get("challenge_passed") if regraded.get("challenge_passed") is not None else -1):
            continue
        if int(receipt.get("identity_misses") or 0) != int(regraded.get("identity_misses") if regraded.get("identity_misses") is not None else -1):
            continue
        recorded = receipt.get("coverage_percent")
        if recorded is not None:
            try:
                if abs(float(recorded) - (passed * 100.0 / total)) > 0.01:
                    continue
            except Exception:
                continue
        recorded_ras = receipt.get("ras_percent")
        if recorded_ras is not None:
            actual_ras = regraded.get("ras_percent")
            try:
                if actual_ras is None or abs(float(recorded_ras) - float(actual_ras)) > 0.01:
                    continue
            except Exception:
                continue
        recorded_floor = receipt.get("ras_floor")
        if recorded_floor is not None:
            try:
                if abs(float(recorded_floor) - float(regraded.get("ras_floor") or -1)) > 1e-9:
                    continue
            except Exception:
                continue
        return receipt
    return None


def receipt_for_answers(root: Path, brief: dict, challenge: dict, answers: dict,
                        result: dict, event: str = "INITIAL") -> dict:
    receipt = {
        "schema_version": CONTRACT_VERSION,
        "receipt_id": "COG-RCPT-" + secrets.token_hex(10),
        "start_id": brief.get("start_id"),
        "scope": "PACKAGE" if brief.get("scope") == "PACKAGE" else "START",
        "run_id": str(answers.get("run_id") or "UNSPECIFIED"),
        "agent": str(answers.get("agent") or "UNSPECIFIED"),
        "event": event or "INITIAL",
        "plan_digest": brief.get("plan_digest"),
        "brief_digest": brief.get("brief_digest"),
        "model_index_digest": brief.get("model_index_digest"),
        "challenge_id": challenge.get("challenge_id"),
        "challenge_digest": challenge.get("challenge_digest"),
        "challenge_total": result.get("challenge_total"),
        "challenge_passed": result.get("challenge_passed"),
        "identity_misses": result.get("identity_misses"),
        "coverage_percent": result.get("coverage_percent"),
        "ras_percent": result.get("ras_percent"),
        "ras_floor": result.get("ras_floor"),
        "ras_objects": result.get("ras_objects"),
        "ras_objects_failed": result.get("ras_objects_failed"),
        "result": result.get("result"),
        "created_at": answers.get("created_at") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return receipt
