#!/usr/bin/env python3
"""Generic one-pack verifier and START context generator.

It understands three common construction-package shapes:
  - EXECUTION/STARTS.json + EXECUTION/TASKS.json       (execution-ledger shape)
  - construction/effective-plan.json                     (effective-plan shape)
  - state/STATE.json + state/tasks/*.json                (state-tasks shape)

Package-stage checks only prove the package can be executed START-by-START;
they do NOT require product code, runtime evidence or COVERED coverage. All
acceptance may remain NOT_RUN / UNCOVERED at this stage.

Usage:
  python3 -I checks/onepack.py verify --root .
  python3 -I checks/onepack.py status --root .
  python3 -I checks/onepack.py start START_00 --root .
  python3 -I checks/onepack.py dispatch START_00 --root . --write
  python3 -I checks/onepack.py doctor --root .
"""

from __future__ import annotations

import argparse
import fcntl
import fnmatch
import hashlib
import hmac
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import artifact_check  # noqa: E402
import build_plan  # noqa: E402
import build_manifest  # noqa: E402
import build_prd_index  # noqa: E402
import cognition  # noqa: E402
import evidence_check  # noqa: E402
import execution_gate  # noqa: E402
import host_evidence  # noqa: E402
import model_check  # noqa: E402
import package_docs  # noqa: E402
import derivation  # noqa: E402
import gspec  # noqa: E402
import package_hardening  # noqa: E402
import model_index  # noqa: E402
import quality_rules  # noqa: E402
import source_conflicts  # noqa: E402
import review_check  # noqa: E402
import build_source_index  # noqa: E402
import source_registry_v6  # noqa: E402
import verify_work  # noqa: E402
try:  # optional execution-layer modules; older package-local runners may omit them
    import mode_route  # noqa: E402
    import execution_contract  # noqa: E402
    import trace_crosswalk  # noqa: E402
    import impact_contract  # noqa: E402
    import fact_check  # noqa: E402
except ImportError:  # pragma: no cover - compatibility path for older package copies
    mode_route = execution_contract = trace_crosswalk = impact_contract = fact_check = None

PASS_STATUSES = {"PLANNED", "READY", "NOT_STARTED", "NOT_RUN", "AUTHORIZED", "IN_PROGRESS", "PREPARED_NOT_EXECUTED", "PREPARED_BLOCKED", "NO_GO", "HOLD", "PAUSED"}

RUNTIME_FILES = ("onepack.py", "build_prd_index.py",
                 "build_source_index.py", "build_source_bindings.py",
                 "source_conversion.py", "intake_rounds.py", "source_conflicts.py",
                 "build_drafts.py",
                 "migrate_cross_owner.py",
                 "finalize_package.py", "export_package.py",
                 "source_registry_v6.py",
                 "release_check.py", "audit_domains.py",
                 "build_plan.py", "build_onepack.py", "build_domains.py",
                 "package_hardening.py",
                 "cognition.py", "model_check.py",
                 "model_index.py", "quality_rules.py", "team_audit.py",
                 "artifact_check.py", "evidence_check.py", "execution_gate.py",
                 "host_evidence.py", "review_check.py", "verify_work.py",
                 "execution_journal.py", "test_history_check.py",
                 "runtime_surface_check.py", "build_receipt.py", "ownership_check.py",
                 "package_docs.py", "derivation.py", "gspec.py",
                 "build_manifest.py", "build_views.py", "update_status.py",
                 "integrate_domains.py", "build_code_index.py",
                 "package_round.py")

# Optional runtime modules may be present in newer packages. Their absence is
# compatible with older packages; when declared in RUNTIME_CONTRACT.json their
# bytes are verified like every core module.
OPTIONAL_RUNTIME_FILES = ("a11y_scan.py",)


def _int(value, default: int = 0) -> int:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not (number == number and abs(number) != float("inf")):
        return default
    return int(number)


PLAN_BINDING_TASK_FIELDS = (
    "start_id", "write_paths", "test_paths", "acceptance_ids", "depends_on",
    "source_requirements", "quality_selection", "review_roles", "review_mode", "e2e_binding",
    "impact_profile", "provider_ids", "route_ids", "design_system_id",
    "tokens_ref", "component_refs", "design_baseline_id", "page_ids", "journey_ids",
    "affected_layers", "permissions",
    "capability_decision", "specialist_review_plan",
    "tdd_cases", "tdd_cases_overflow",
)
PLAN_BINDING_START_FIELDS = ("task_ids", "depends_on", "integration_acceptance_id",
                             "regression_scope")


def _binding_value(row: dict, field: str):
    if field == "write_paths":
        value = row.get("write_paths") or row.get("write_scopes") or []
    elif field in {"depends_on", "task_ids", "regression_scope"}:
        value = row.get(field) or row.get("dependencies") or []
        return sorted(str(x) for x in value) if isinstance(value, list) else value
    else:
        value = row.get(field)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return value


DERIVED_BINDING_FIELDS = {"quality_selection", "impact_profile"}
STRICT_BINDING_FIELDS = {"capability_decision", "specialist_review_plan"}


def assertion_floor_problem(assertions: int, floor: int) -> str:
    """Return the assertion-floor error, or an empty string when satisfied."""
    if int(assertions) < int(floor):
        return f"TDD_ASSERTION_FLOOR: {assertions} < {floor}"
    return ""


def _binding_pair_equal(raw_row: dict, eff_row: dict, field: str) -> bool:
    """Compare plan requirements while ignoring fields the compiler derives."""
    raw = raw_row.get(field)
    eff = eff_row.get(field)
    if raw is None and isinstance(eff, (dict, list)):
        # An undeclared field may legitimately default to an empty value.
        # A non-empty value is accepted only for fields the compiler derives
        # (impact/quality); an author-declared decision must exist in the raw
        # plan, otherwise editing the effective plan would add authority.
        if not eff:
            return True
        return field in DERIVED_BINDING_FIELDS
    if field == "review_roles":
        return (raw or []) == (eff or [])
    if field == "quality_selection":
        def norm(value):
            items = []
            for item in value or []:
                if isinstance(item, dict):
                    items.append({k: item.get(k) for k in
                                  ("technique", "decision", "reason", "trigger", "case_ids")})
                else:
                    items.append(item)
            return items
        return norm(raw) == norm(eff)
    if isinstance(raw, dict):
        if field in STRICT_BINDING_FIELDS:
            return raw == eff
        return isinstance(eff, dict) and all(eff.get(k) == v for k, v in raw.items())
    if field == "write_paths":
        return ((raw or raw_row.get("write_scopes") or [])
                == (eff or eff_row.get("write_scopes") or []))
    if field in {"depends_on", "task_ids", "regression_scope"}:
        def ids(value):
            if isinstance(value, list):
                return sorted(str(x) for x in value)
            return [str(value)] if value else []
        raw_value = raw if raw is not None else raw_row.get("dependencies")
        eff_value = eff if eff is not None else eff_row.get("dependencies")
        return ids(raw_value) == ids(eff_value)
    return raw == eff


EVIDENCE_PLANE_REQUIRED = (
    "EXECUTION/TASKS.json",
    "EXECUTION/ACCEPTANCE.json",
    "EXECUTION/EVIDENCE_INDEX.json",
    "EXECUTION/COVERAGE.json",
)
EVIDENCE_PLANE_FILES = EVIDENCE_PLANE_REQUIRED + ("EXECUTION/REVIEW_RECEIPTS.json",)


def file_digest(path: Path) -> str:
    if not path.is_file():
        return ""
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _command_scripts(command: str) -> list[str]:
    """The scripts a shell command executes, not paths passed as arguments."""
    try:
        argv = shlex.split(command)
    except ValueError:
        argv = command.split()
    interpreters = {"python", "python3", "node", "nodejs", "deno", "bun", "tsx", "ts-node"}
    runners = {"playwright", "jest", "vitest", "mocha", "pytest"}
    suffixes = {".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".tsx"}
    scripts: list[str] = []
    for index, token in enumerate(argv):
        stem = Path(token).name.rsplit(".", 1)[0].lower()
        if stem in interpreters or re.fullmatch(r"python\d+(?:\.\d+)?", stem):
            cursor = index + 1
            if cursor < len(argv) and argv[cursor] == "-m":
                continue
            while cursor < len(argv) and argv[cursor].startswith("-"):
                cursor += 1
            if cursor < len(argv):
                scripts.append(argv[cursor])
        elif stem in runners:
            for later in argv[index + 1:]:
                if not later.startswith("-") and Path(later).suffix.lower() in suffixes:
                    scripts.append(later)
                    break
    if argv and Path(argv[0]).suffix.lower() in suffixes:
        scripts.append(argv[0])
    return list(dict.fromkeys(scripts))


def canonical_digest(value) -> str:
    return "sha256:" + hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _safe_token(value) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value))


def _scope_is_glob(scope: str) -> bool:
    return any(ch in str(scope) for ch in "*?[")


def _literal_scope_overlap(left: str, right: str) -> bool:
    left = str(left).strip().rstrip("/")
    right = str(right).strip().rstrip("/")
    if not left or not right:
        return False
    return left == right or left.startswith(right + "/") or right.startswith(left + "/")


def parallel_scope_overlap(left: list[str], right: list[str]) -> tuple[str, str] | None:
    """Conservative write-set overlap for parallel Task admission.

    TASK_PARALLEL accepts literal paths and directory prefixes. A glob on
    either side is rejected rather than guessed at; callers can split the Task
    or fall back to a serial group. This is deliberately stricter than the
    normal scope matcher so a false positive costs a parallel slot, never a
    corrupt integration.
    """
    for a in left:
        for b in right:
            aa, bb = str(a).strip(), str(b).strip()
            if not aa or not bb:
                continue
            if _scope_is_glob(aa) or _scope_is_glob(bb):
                return aa, bb
            if _literal_scope_overlap(aa, bb):
                return aa, bb
    return None


def parallel_tdd_problems(task: dict, rows: list[dict], candidate: str) -> list[str]:
    """Parallel workers must prove every ENFORCE/EXPLICIT TDD case before import."""
    policy = str((task or {}).get("tdd_case_policy") or "OFF").upper()
    if policy not in {"ENFORCE", "EXPLICIT"}:
        return []
    matrix = {str(c.get("case_id")): c for c in ((task or {}).get("test_matrix") or [])
              if isinstance(c, dict)}
    problems: list[str] = []
    for cid in (task or {}).get("tdd_cases") or []:
        cid = str(cid)
        row = next((r for r in rows
                    if str(r.get("kind") or "").upper() == "TDD"
                    and str(r.get("case_id") or r.get("gate_id")) == cid
                    and str(r.get("result") or "").upper() == "PASS"
                    and str(r.get("candidate_tree") or r.get("source_tree") or "") == str(candidate)), None)
        if not row:
            problems.append(f"PARALLEL_TDD_MISSING: {cid}")
            continue
        floor = int((matrix.get(cid) or {}).get("min_assertions") or 1)
        if row.get("assertion_count") is not None and int(row["assertion_count"]) < floor:
            problems.append(f"PARALLEL_TDD_ASSERTION_FLOOR: {cid}")
        green = row.get("green") if isinstance(row.get("green"), dict) else {}
        if not isinstance(green.get("junit"), dict) or not green["junit"].get("path"):
            problems.append(f"PARALLEL_TDD_JUNIT_MISSING: {cid}")
    return problems


def _task_scope_values(task: dict) -> list[str]:
    return ([str(x) for x in (task.get("write_paths") or [])]
            + [str(x) for x in (task.get("test_paths") or [])])


_LOCK_HANDLES: list[int] = []


def acquire_coordinator_lock(root: Path):
    legacy = root / "state/RUN.lock"
    if legacy.is_file() and time.time() - legacy.stat().st_mtime < 300:
        return None, "RUN_BUSY"
    lock = root / "state/COORDINATOR.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None, "COORDINATOR_BUSY"
    _LOCK_HANDLES.append(fd)
    return fd, None


def atomic_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_many(root: Path, items: list[tuple[Path, str]]) -> None:
    """Replace several text files under one recoverable journal."""
    root = Path(root).resolve()
    journal = root / "state/TXN.json"
    targets = []
    for path, text in items:
        rel = str(path.resolve().relative_to(root))
        before = path.read_text(encoding="utf-8") if path.is_file() else None
        targets.append({"path": rel, "before": before, "after": text})
    atomic_text(journal, json.dumps({"schema_version": "1.0", "targets": targets},
                                    ensure_ascii=False, indent=2) + "\n")
    for path, text in items:
        atomic_text(path, text)
    try:
        journal.unlink()
    except OSError:
        pass


def recover_pending_txn(root: Path) -> int:
    """Roll back an interrupted multi-file write before the next coordinator action."""
    root = Path(root).resolve()
    journal = root / "state/TXN.json"
    if not journal.is_file():
        return 0
    doc = load(journal, {}) or {}
    restored = 0
    for row in doc.get("targets") or []:
        if not isinstance(row, dict):
            continue
        rel = str(row.get("path") or "")
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            continue
        before = row.get("before")
        if before is None:
            try:
                if target.is_file():
                    target.unlink()
            except OSError:
                pass
        else:
            atomic_text(target, str(before))
        restored += 1
    try:
        journal.unlink()
    except OSError:
        pass
    return restored


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


JOURNAL_EVENT_TYPES = {
    "begin": "START_BEGIN",
    "task-begin": "TASK_BEGIN",
    "task-freeze": "TASK_FREEZE",
    "task-review": "REVIEW",
    "task-commit": "TASK_COMMIT",
    "task-done": "TASK_DONE",
    "task-rework": "REWORK",
    "task-reopen": "REWORK",
    "task-abort": "ABORT",
    "stage-review": "REVIEW",
    "commit": "PACKAGE_COMMIT",
    "close": "START_CLOSE",
    "rework": "REWORK",
    "abort": "ABORT",
    "archive": "ARCHIVE",
    "task-export": "TASK_EXPORT",
    "group-open": "GROUP_OPEN",
    "group-import": "GROUP_IMPORT",
    "group-integrate": "GROUP_INTEGRATE",
    "group-verify": "GROUP_VERIFY",
    "group-close": "GROUP_CLOSE",
}


def _first_string(value, keys: tuple[str, ...]) -> str:
    if isinstance(value, dict):
        for key in keys:
            item = value.get(key)
            if isinstance(item, (str, int, float)) and str(item).strip():
                return str(item).strip()
        for item in value.values():
            found = _first_string(item, keys)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _first_string(item, keys)
            if found:
                return found
    return ""


def append_journal_event(root: Path, event_type: str, *, start_id: str = "",
                         task_id: str = "", doc=None, payload: dict | None = None) -> tuple[dict | None, str]:
    """Append an accepted execution event; never let a broken journal pass silently."""
    if not (Path(root) / "EXECUTION/EVIDENCE_V620.json").is_file():
        return None, ""
    try:
        import execution_journal
        run_id = _first_string(doc, ("run_id",))
        candidate = _first_string(doc, ("candidate_digest",))
        if not candidate and isinstance(doc, dict) and isinstance(doc.get("candidate"), dict):
            candidate = str(doc["candidate"].get("digest") or "")
        if not candidate:
            candidate = _first_string(doc, ("candidate_tree", "source_tree"))
        commit = _first_string(doc, ("commit_sha", "commit"))
        if not commit:
            try:
                commit = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"],
                                                 text=True, stderr=subprocess.DEVNULL).strip()
            except Exception:
                commit = ""
        event = execution_journal.append(
            root, event_type, task_id=str(task_id or ""), start_id=str(start_id or ""),
            run_id=run_id, candidate=candidate, commit=commit,
            payload=payload or {})
        return event, ""
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}"


def _artifact_name_matches(required: str, source: str) -> bool:
    """Match a gate's artifact role to a captured file, including generic names."""
    name = Path(str(source or "")).name.lower()
    stem = Path(name).stem
    wanted = str(required or "").lower()
    if not wanted:
        return False
    if wanted in {name, stem}:
        return True
    if wanted == "junit" and name.endswith(".xml"):
        return True
    if wanted == "axe_report" and "axe" in name:
        return True
    return False


class OnePack:
    def __init__(self, root: Path):
        self.root = root
        self.findings: list[dict[str, str]] = []
        self.checked: list[str] = []
        self.kind = "UNKNOWN"
        self.generated = False
        self.foreign_plan: dict | None = None
        self.broken_plan: str | None = None
        self.native_acceptance: list[dict] = []
        self.check_results: list[dict] = []
        self.skipped_checks: dict[str, str] = {}
        self.run_live_checks = False

    def add(self, sev, code, path, issue, fix):
        self.findings.append({"severity": sev, "code": code, "path": path, "issue": issue, "fix": fix})

    def _legacy_plan(self, plan) -> bool:
        """True only for a genuinely old plan (no compiler identity).

        A compiler-bound package cannot opt out of delivery/quality checks by
        adding ``legacy:true``; that flag is a boundary for pre-compiler
        packages, not a switch.
        """
        if not isinstance(plan, dict) or plan.get("legacy") is not True:
            return False
        if isinstance(plan.get("compiler"), dict) and plan.get("compiler"):
            return False
        if plan.get("source_mode"):
            return False
        return True

    def _sign_close_receipt(self, receipt: dict) -> dict:
        """Add a host HMAC when the host key is configured.

        The key lives in the host environment, not in the package, so a package
        editor who recomputes receipt files still cannot re-sign the receipt.
        Without the key the receipt remains tamper-evident only, and the
        trust_basis says so.
        """
        key = os.environ.get("ENGINEERING_DELIVERY_HOST_KEY", "").encode("utf-8")
        if key:
            body = {k: v for k, v in receipt.items()
                    if k not in {"receipt_digest", "host_hmac", "trust_basis"}}
            receipt["trust_basis"] = "HOST_HMAC_SHA256"
            receipt["host_hmac"] = "hmac-sha256:" + hmac.new(
                key, json.dumps(body, ensure_ascii=False, sort_keys=True,
                                separators=(",", ":")).encode("utf-8"),
                hashlib.sha256).hexdigest()
        else:
            receipt.setdefault("trust_basis",
                               "LOCAL_HOST_SESSION_TRACEABLE_NOT_TAMPER_PROOF")
        return receipt

    def _host_hmac_problem(self, receipt: dict) -> str | None:
        key = os.environ.get("ENGINEERING_DELIVERY_HOST_KEY", "").encode("utf-8")
        if not key:
            return None
        declared = str(receipt.get("host_hmac") or "")
        if not declared:
            return "host HMAC is missing"
        body = {k: v for k, v in receipt.items()
                if k not in {"receipt_digest", "host_hmac", "trust_basis"}}
        actual = "hmac-sha256:" + hmac.new(
            key, json.dumps(body, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":")).encode("utf-8"),
            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(declared, actual):
            return "host HMAC does not match the receipt"
        return None

    def _skip(self, reason: str) -> None:
        """Mark the calling check as not run (legacy/non-generated boundary)."""
        import inspect
        frame = inspect.currentframe()
        caller = frame.f_back.f_code.co_name if frame and frame.f_back else ""
        if caller:
            self.skipped_checks.setdefault(caller, reason)

    def _run_check(self, name, fn, *args, **kwargs):
        """Run one check and record PASS/FAIL/SKIPPED for that check."""
        before = len(self.findings)
        fn(*args, **kwargs)
        added = self.findings[before:]
        skipped = fn.__name__ in self.skipped_checks and not added
        status = "PASS"
        if skipped:
            status = "SKIPPED"
        elif any(str(f.get("severity")).upper() in {"P0", "P1"} for f in added):
            status = "FAIL"
        elif added:
            status = "WARN"
        entry = {"name": name, "status": status}
        if skipped:
            entry["reason"] = self.skipped_checks[fn.__name__]
        self.check_results.append(entry)

    def source_index_doc(self, kind: str) -> tuple[str, dict | None]:
        """Return the canonical SOURCE_INDEX for a kind, if the package has one."""
        folder = self.root / "EXECUTION/SOURCE_INDEX"
        if not folder.is_dir():
            return "", None
        for path in sorted(folder.glob("*.json")):
            doc = load(path, {})
            if not isinstance(doc, dict):
                continue
            if str(doc.get("kind") or "PRD").upper() != kind:
                continue
            return str(doc.get("source_id") or path.stem), doc
        return "", None

    def source_mode(self) -> str:
        """Registry is authoritative; the compiled plan is the fallback.
        Packages without either keep the v5.22 PRD-only behavior."""
        registry = load(self.root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
        mode = str(registry.get("mode") or "").upper() if isinstance(registry, dict) else ""
        if mode:
            return mode
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        if isinstance(effective, dict):
            compiler = effective.get("compiler") if isinstance(effective.get("compiler"), dict) else {}
            mode = str(compiler.get("source_mode") or effective.get("source_mode") or "").upper()
        if not mode:
            plan = load(self.root / "ONEPACK_PLAN.json", {}) or {}
            if isinstance(plan, dict):
                compiler = plan.get("compiler") if isinstance(plan.get("compiler"), dict) else {}
                mode = str(compiler.get("source_mode") or plan.get("source_mode") or "").upper()
        return mode or "PRD_ONLY"

    # ---------- detection / normalization ----------

    def detect(self):
        # A generated package stays generated even if its top-level marker is
        # renamed or deleted: every build writes bound runtime/model contracts.
        markers = ("ONEPACK_PLAN.json", "EXECUTION/RUNTIME_CONTRACT.json",
                   "EXECUTION/MODEL_CHECK_CONTRACT.json")
        self.generated = any((self.root / rel).is_file() for rel in markers)
        if not self.generated:
            for rel in ("state/STATE.json", "EXECUTION/STATE.json"):
                state = load(self.root / rel, {})
                if isinstance(state, dict) and state.get("plan_digest"):
                    self.generated = True
                    break
        if (self.root / "construction/effective-plan.json").is_file():
            self.kind = "EFFECTIVE_PLAN"
            raw = load(self.root / "construction/effective-plan.json")
            if not isinstance(raw, dict):
                self.broken_plan = "PLAN_UNREADABLE"
                return [], []
            plan = raw
            schema = str(plan.get("schema") or "")
            compiler = plan.get("compiler") if isinstance(plan.get("compiler"), dict) else {}
            starts = [s for s in (plan.get("starts") or []) if isinstance(s, dict)]
            tasks = [t for t in (plan.get("tasks") or []) if isinstance(t, dict)]
            if not starts or not tasks:
                self.broken_plan = "PLAN_EMPTY"
                return [], []
            modern = (bool(compiler) or schema.startswith("ONEPACK")
                      or bool(plan.get("source_mode")))
            legacy_plan = plan.get("legacy") is True
            identity = bool(compiler or schema or plan.get("source_mode")
                            or plan.get("plan_digest"))
            digest_only = bool(plan.get("plan_digest")) and not modern and not legacy_plan
            if modern and (schema.startswith("ONEPACK") or plan.get("plan_digest")):
                self.generated = True
            elif not self.generated and (not modern or digest_only or legacy_plan
                                         or not identity):
                # A foreign effective plan (AICF and similar) carries its own
                # execution facts but not the current contract. Reading its
                # tasks through current required-field checks would report
                # thousands of "missing" fields that are really adapter limits.
                reason = "FOREIGN_SCHEMA"
                if legacy_plan:
                    reason = "LEGACY_PLAN"
                elif not identity:
                    reason = "PLAN_IDENTITY_MISSING"
                elif digest_only and not schema:
                    reason = "PLAN_COMPILER_MISSING"
                self.foreign_plan = {
                    "schema": ("LEGACY" if legacy_plan else (schema or "UNKNOWN")),
                    "starts": len(starts),
                    "tasks": len(tasks),
                    "reason": reason,
                    "native_entries": [rel for rel in
                                       ("scripts/onepack.py", "checks/audit_r36.py",
                                        "scripts/validate_pack.py")
                                       if (self.root / rel).is_file()],
                }
                self.generated = False
            # Execution status lives in EXECUTION/STARTS|TASKS; the effective
            # plan is the compiled plan and may keep its initial statuses.
            self.overlay_execution_status(starts, tasks)
            return self.from_effective_plan(plan)
        if (self.root / "EXECUTION/STARTS.json").is_file() and (self.root / "EXECUTION/TASKS.json").is_file():
            self.kind = "EXECUTION_LEDGER"
            starts = load(self.root / "EXECUTION/STARTS.json") or {}
            tasks = load(self.root / "EXECUTION/TASKS.json") or {}
            return self.normalize(starts.get("starts") or [], tasks.get("tasks") or [])
        if (self.root / "state/STATE.json").is_file() and (self.root / "state/tasks").is_dir():
            self.kind = "STATE_TASKS"
            state = load(self.root / "state/STATE.json") or {}
            starts = []
            for sid in state.get("prepared_starts") or []:
                title, task_ids = sid, []
                md = self.root / "docs/macro_starts" / f"{sid}.md"
                if md.is_file():
                    text = md.read_text(encoding="utf-8", errors="replace")
                    first = next((ln.strip("# ").strip() for ln in text.splitlines() if ln.startswith("#")), "")
                    title = first or sid
                    for ln in text.splitlines():
                        if "Task" in ln and "包含" in ln:
                            task_ids = re.findall(r"\bT\d{2}\b", ln)
                            break
                starts.append({"start_id": sid, "title": title, "task_ids": task_ids, "depends_on": [], "internal": False})
            tasks = []
            for p in sorted((self.root / "state/tasks").glob("*.json")):
                d = load(p) or {}
                tasks.append(d)
                sid = d.get("start_id")
                for s in starts:
                    if s["start_id"] == sid and d.get("task_id") not in s["task_ids"]:
                        s["task_ids"].append(d.get("task_id"))
            # Some state-tasks plans use user-level START groups and internal task groups
            # START_14..START_36. Add missing internal groups rather than
            # treating their tasks as unknown.
            known = {s["start_id"] for s in starts}
            for d in tasks:
                sid = d.get("start_id")
                if sid and sid not in known:
                    starts.append({"start_id": sid, "title": sid, "task_ids": [], "depends_on": [], "internal": True})
                    known.add(sid)
            for d in tasks:
                for s in starts:
                    if s["start_id"] == d.get("start_id") and d.get("task_id") not in s["task_ids"]:
                        s["task_ids"].append(d.get("task_id"))
            return self.normalize(starts, tasks)
        return [], []

    def overlay_execution_status(self, starts, tasks):
        """Overlay mutable status from EXECUTION ledgers onto the compiled plan."""
        starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        if not isinstance(starts_doc, dict):
            starts_doc = {}
        if not isinstance(tasks_doc, dict):
            tasks_doc = {}
        start_status = {
            s.get("start_id"): s.get("start_status") or s.get("status")
            for s in (starts_doc.get("starts") or []) if isinstance(s, dict) and s.get("start_id")
        }
        task_status = {
            t.get("task_id"): t.get("status")
            for t in (tasks_doc.get("tasks") or []) if isinstance(t, dict) and t.get("task_id")
        }
        for s in starts:
            if isinstance(s, dict) and start_status.get(s.get("start_id")):
                s["start_status"] = start_status[s["start_id"]]
        for t in tasks:
            if isinstance(t, dict) and task_status.get(t.get("task_id")):
                t["status"] = task_status[t["task_id"]]

    def from_effective_plan(self, plan):
        starts = plan.get("starts") or []
        tasks = plan.get("tasks") or []
        for s in starts:
            s.setdefault("depends_on", s.get("requires_start") or [])
            s.setdefault("title", s.get("name") or s.get("start_id"))
        for t in tasks:
            t.setdefault("write_scopes", t.get("write_paths") or [])
        return self.normalize(starts, tasks)

    @classmethod
    def as_deps(cls, value):
        if isinstance(value, list):
            return [str(x) for x in value if str(x)]
        if not isinstance(value, str) or value.strip() in {"", "—", "-", "–"}:
            return []
        out = []
        for part in value.replace("，", ",").split(","):
            part = part.strip()
            if not part:
                continue
            m = __import__("re").fullmatch(r"([A-Za-z]+)(\d+)[–-]([A-Za-z]*)(\d+)", part)
            if m:
                prefix, a, prefix2, b = m.groups()
                prefix2 = prefix2 or prefix
                if prefix2 == prefix:
                    for n in range(int(a), int(b) + 1):
                        out.append(f"{prefix}{n:02d}" if len(a) == 2 else f"{prefix}{n}")
                    continue
            out.append(part)
        return out

    @staticmethod
    def as_list(value):
        if isinstance(value, list):
            return [str(x) for x in value if str(x)]
        if isinstance(value, str) and value.strip() not in {"", "—", "-", "–"}:
            return [value.strip()]
        return []

    def normalize(self, starts, tasks):
        norm_starts = []
        for s in starts:
            sid = s.get("start_id") or s.get("id")
            if not sid:
                continue
            norm_starts.append({
                "start_id": sid,
                "title": s.get("title") or s.get("name") or sid,
                "task_ids": list(s.get("task_ids") or []),
                "depends_on": list(s.get("depends_on") or s.get("requires_start") or []),
                "dependencies": list(s.get("dependencies") or s.get("depends_on") or s.get("requires_start") or []),
                "included_tasks": list(s.get("included_tasks") or s.get("task_ids") or []),
                "gates": s.get("pass_conditions") or s.get("gates") or s.get("exit_gate") or [],
                "status": s.get("start_status") or s.get("status") or "PLANNED",
                "internal": bool(s.get("internal")),
                "objective": s.get("objective") or s.get("title") or s.get("name") or sid,
                "integration_journeys": list(s.get("integration_journeys") or []),
                "shared_contracts": list(s.get("shared_contracts") or []),
                "environments": list(s.get("environments") or []),
                "risk": s.get("risk"),
                "stage_review_mode": s.get("stage_review_mode"),
                "stage_ab_required": s.get("stage_ab_required"),
                "no_new_stage_risk_reason": s.get("no_new_stage_risk_reason"),
                "out_of_scope": list(s.get("out_of_scope") or []),
                "stage_gates": list(s.get("stage_gates") or s.get("gates") or s.get("pass_conditions") or []),
                "required_stage_tests": list(s.get("required_stage_tests") or []),
                "stop_boundary": s.get("stop_boundary"),
                "integration_acceptance_id": s.get("integration_acceptance_id"),
                "handoff_contract": s.get("handoff_contract"),
                "regression_scope": s.get("regression_scope"),
                "regression_na_reason": s.get("regression_na_reason"),
            })
        norm_tasks = []
        for t in tasks:
            tid = t.get("task_id") or t.get("id")
            if not tid:
                continue
            norm_tasks.append({
                "task_id": tid,
                "start_id": t.get("start_id") or "",
                "title": t.get("title") or tid,
                "status": t.get("status") or t.get("product_status") or "PLANNED",
                "source_path": t.get("source_path") or "",
                "source_sha256": t.get("source_sha256"),
                "capsule_path": t.get("capsule_path") or "",
                "capsule_sha256": t.get("capsule_sha256"),
                "write_paths": list(t.get("write_scopes") or t.get("write_paths") or []),
                "test_paths": list(t.get("test_paths") or []),
                "test_obligation": t.get("test_obligation"),
                "depends_on": self.as_deps(t.get("depends_on") or t.get("dependencies")),
                "acceptance_ids": list(t.get("acceptance_ids") or []),
                "verification_scope": t.get("verification_scope"),
                "acceptance_layer": t.get("acceptance_layer"),
                "source_requirements": list(t.get("source_requirements") or t.get("source_refs") or []),
                "user_jobs": list(t.get("user_jobs") or []),
                "observable_outcome": t.get("observable_outcome") or "",
                "slice_basis": t.get("slice_basis") or "",
                "domain_objects": list(t.get("domain_objects") or []),
                "model_refs": ([str(x) for x in t.get("model_refs")] if isinstance(t.get("model_refs"), list)
                               else ([str(t.get("model_refs"))] if t.get("model_refs") else [])),
                "index_ref": t.get("index_ref"),
                "business_object": t.get("business_object"),
                "transaction_boundary": t.get("transaction_boundary"),
                "observable_readback": t.get("observable_readback"),
                "states": list(t.get("states") or []),
                "permissions": (t.get("permissions") if isinstance(t.get("permissions"), list)
                                else ([] if t.get("permissions") is None else t.get("permissions"))),
                "dependencies": list(t.get("dependencies") or t.get("depends_on") or []),
                "read_write_scope": list(t.get("read_write_scope") or t.get("write_paths") or t.get("write_scopes") or []),
                "acceptance_invariants": list(t.get("acceptance_invariants") or []),
                "design_and_architecture_decisions": list(t.get("design_and_architecture_decisions") or []),
                "affected_layers": (t.get("affected_layers") if isinstance(t.get("affected_layers"), list)
                                    else ([] if t.get("affected_layers") is None else t.get("affected_layers"))),
                "external_capability_plan": t.get("external_capability_plan"),
                "capability_decision": t.get("capability_decision"),
                "specialist_review_plan": t.get("specialist_review_plan"),
                "provider_ids": list(t.get("provider_ids") or []),
                "route_ids": list(t.get("route_ids") or []),
                "page_ids": (t.get("page_ids") if isinstance(t.get("page_ids"), list)
                             else ([] if t.get("page_ids") is None else t.get("page_ids"))),
                "journey_ids": (t.get("journey_ids") if isinstance(t.get("journey_ids"), list)
                                else ([] if t.get("journey_ids") is None else t.get("journey_ids"))),
                "design_system_id": t.get("design_system_id"),
                "tokens_ref": t.get("tokens_ref"),
                "component_refs": list(t.get("component_refs") or []),
                "TDD_or_equivalent_check": t.get("TDD_or_equivalent_check"),
                "tdd_cases": list(t.get("tdd_cases") or []),
                "tdd_case_policy": t.get("tdd_case_policy"),
                "test_matrix": list(t.get("test_matrix") or []),
                "formal_test_plan": t.get("formal_test_plan"),
                "focused_E2E_or_NA_reason": t.get("focused_E2E_or_NA_reason"),
                "regression_risk": t.get("regression_risk"),
                "reviewer_independence": t.get("reviewer_independence"),
                "environment_permission": t.get("environment_permission"),
                "rollback_or_recovery": t.get("rollback_or_recovery"),
                "evidence_destination": t.get("evidence_destination"),
                "impact_profile": t.get("impact_profile"),
                "quality_selection": list(t.get("quality_selection") or []),
                "e2e_binding": t.get("e2e_binding"),
                "review_roles": list(t.get("review_roles") or []),
                "review_mode": t.get("review_mode"),
                "ux_journeys": list(t.get("ux_journeys") or []),
                "ux_decisions": list(t.get("ux_decisions") or []),
                "design_baseline_id": t.get("design_baseline_id"),
                "design_baseline_na_reason": t.get("design_baseline_na_reason"),
                "prototype_refs": list(t.get("prototype_refs") or []),
                "ux_journeys_na_reason": t.get("ux_journeys_na_reason"),
                "ux_decisions_na_reason": t.get("ux_decisions_na_reason"),
                "form_friction_contract": t.get("form_friction_contract"),
                "form_friction_na_reason": t.get("form_friction_na_reason"),
            })
        return norm_starts, norm_tasks

    # ---------- checks ----------

    def verify(self, pre_audit: bool = False):
        starts, tasks = self.detect()
        self._tasks = tasks
        if self.broken_plan:
            self.add("P0", self.broken_plan, "construction/effective-plan.json",
                     f"Effective plan is {self.broken_plan.lower().replace('plan_', '')}: "
                     "unreadable, empty, or missing starts/tasks.",
                     "Restore a readable effective plan or rebuild as a v6 package; an empty/corrupt plan is a real failure, not an adapter boundary.")
            return self.report()
        if self.foreign_plan:
            self._run_check("foreign_plan", self.check_foreign_plan, starts, tasks)
            return self.report()
        if not starts or not tasks:
            self.add("P0", "PLAN_NOT_FOUND", ".", "No recognized effective plan/START/TASK ledger.", "Provide EXECUTION/STARTS+TASKS, construction/effective-plan.json, or state/STATE+tasks.")
            return self.report()
        start_ids = {s["start_id"] for s in starts}
        task_ids = {t["task_id"] for t in tasks}
        self._run_check("ids", self.check_ids, starts, tasks)
        self._run_check("gspec", self.check_gspec)
        self._run_check("applicability_matrix", self.check_applicability_matrix)
        self._run_check("v620_evidence", self.check_v620_evidence)
        self._run_check("mode_contracts", self.check_mode_contracts)
        for s in starts:
            if str(s["start_id"]).upper() == "PACKAGE":
                self.add("P1", "START_ID_RESERVED", s["start_id"],
                         "START id PACKAGE is reserved for whole-package cognition.",
                         "Rename the START; package receipts use the PACKAGE namespace.")
            if not s["title"]:
                self.add("P2", "START_NO_TITLE", s["start_id"], "START has no title.", "Add a human-readable objective.")
            if not s["task_ids"]:
                self.add("P1", "START_NO_TASKS", s["start_id"], "START has no Tasks.", "Bind at least one Task.")
            if not s.get("internal"):
                ctx = self.context_file("start", s["start_id"])
                if not ctx:
                    self.add("P2", "START_CONTEXT_MISSING", s["start_id"], "No START context file.", "Add EXECUTION/STARTS/<id>.md, construction/starts/<id>.md or docs/macro_starts/<id>.md.")
            for dep in s["depends_on"]:
                if dep and not self.known_dep(dep, task_ids, start_ids):
                    self.add("P1", "START_UNKNOWN_DEP", s["start_id"], f"Unknown dependency {dep}.", "Fix the START DAG.")
            for tid in s["task_ids"]:
                if tid not in task_ids:
                    self.add("P0", "START_UNKNOWN_TASK", s["start_id"], f"Unknown Task {tid}.", "Fix START membership.")
                elif self.kind != "STATE_TASKS" and next((t for t in tasks if t["task_id"] == tid), {}).get("start_id") not in {"", s["start_id"]}:
                    self.add("P0", "TASK_START_MISMATCH", tid, "Task.start_id does not match its START.", "One authoritative membership.")
        self._run_check("membership", self.check_membership, starts, tasks)
        for t in tasks:
            if t["start_id"] and t["start_id"] not in start_ids:
                self.add("P0", "TASK_UNKNOWN_START", t["task_id"], f"Unknown START {t['start_id']}.", "Fix the plan.")
            ctx = self.context_file("task", t["task_id"])
            if not ctx:
                self.add("P2", "TASK_CONTEXT_MISSING", t["task_id"], "No Task context file.", "Add the task file so the agent can execute without reading the whole PRD.")
            if t["source_path"] and not (self.root / t["source_path"]).is_file():
                self.add("P2", "TASK_SOURCE_MISSING", t["task_id"], f"source_path {t['source_path']} is missing.", "Point to the real capsule/source.")
            for dep in t["depends_on"]:
                if dep and not self.known_dep(dep, task_ids, start_ids):
                    sev = "P1" if self.generated else "P2"
                    self.add(sev, "TASK_UNKNOWN_DEP", t["task_id"], f"Unknown dependency {dep}.", "Fix the DAG or record the external dependency.")
        self._run_check("cycle", self.check_cycle, starts)
        self._run_check("task_cycle", self.check_task_cycle, tasks)
        self._run_check("policy", self.check_policy, tasks)
        self._run_check("source_identity", self.check_source_identity, tasks)
        if self.generated:
            self._run_check("spec_inputs", self.check_spec_inputs, starts, tasks)
            self._run_check("ux_inputs", self.check_ux_inputs, tasks)
            self._run_check("ux_design_contract", self.check_ux_design_contract, tasks)
            self._run_check("ux_page_contract", self.check_ux_page_contract, tasks)
        self._run_check("ui_quality", self.check_ui_quality, tasks)
        self._run_check("quality_case_ownership", self.check_quality_case_ownership, tasks)
        self._run_check("capability_decisions", self.check_capability_decisions, tasks)
        self._run_check("quality_metadata", self.check_quality_metadata, tasks)
        self._run_check("delivery_bindings", self.check_delivery_bindings, starts, tasks)
        self._run_check("data_policy", self.check_data_policy)
        self._run_check("provider_contract", self.check_provider_contract, tasks)
        self._run_check("derived_contracts", self.check_derived_contracts)
        self._run_check("deployment_contract", self.check_deployment_contract, starts, tasks)
        self._run_check("capability_contract", self.check_capability_contract, tasks)
        self._run_check("change_bindings", self.check_change_bindings, starts, tasks)
        self._run_check("e2e_layers", self.check_e2e_layers)
        self._run_check("discovery_delta", self.check_discovery_delta, tasks)
        self._run_check("task_slicing", self.check_task_slicing, tasks)
        self._run_check("hardening", self.check_hardening, starts, tasks)
        self._run_check("semantic_contracts", self.check_semantic_contracts, starts, tasks)
        self._run_check("semantic_quality", self.check_semantic_quality, starts, tasks)
        self._run_check("plan_decisions", self.check_plan_decisions)
        self._run_check("effective_content", self.check_effective_content)
        self._run_check("test_ownership", self.check_test_ownership, tasks)
        self._run_check("test_obligation", self.check_test_obligation, tasks)
        self._run_check("plan_migration", self.check_plan_migration)
        self._run_check("plan_binding", self.check_plan_binding)
        self._run_check("compiler_sources", self.check_compiler_sources)
        self._run_check("source_ledger", self.check_source_ledger)
        self._run_check("semantic_promotions", self.check_semantic_promotions)
        self._run_check("generation_proof", self.check_generation_proof, starts)
        self._run_check("runtime_contract", self.check_runtime_contract)
        if not pre_audit:
            self._run_check("team_audit", self.check_team_audit)
        self._run_check("regression_scope", self.check_regression_scope, starts)
        self._run_check("evidence_slots", self.check_evidence_slots)
        self._run_check("system_gates", self.check_system_gates, starts, tasks)
        self._run_check("coverage", self.check_coverage, tasks)
        self._run_check("coverage_bindings", self.check_coverage_bindings, tasks)
        self._run_check("prd_derivation", self.check_prd_derivation, tasks)
        self._run_check("tdd_behaviors", self.check_tdd_behaviors, tasks)
        mode = self.source_mode()
        registry = load(self.root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
        kinds = source_registry_v6.present_kinds(registry) if isinstance(registry, dict) else set()
        if "PRD" in kinds or mode in {"PRD_ONLY", "DUAL"}:
            self._run_check("prd_index", self.check_prd_index, starts, tasks)
        if "TECH_DESIGN" in kinds or mode in {"TECH_DESIGN_ONLY", "DUAL"}:
            self._run_check("tech_design_index", self.check_tech_design_index, starts, tasks)
        self._run_check("source_bindings", self.check_source_bindings)
        self._run_check("scope_claims", self.check_scope_claims)
        self._run_check("semantic_owner_ledger", self.check_semantic_owner_ledger, tasks)
        if not pre_audit:
            self._run_check("cognition", self.check_cognition, starts, tasks)
        self._run_check("state_consistency", self.check_state_consistency, starts, tasks)
        if not pre_audit:
            self._run_check("run_state", self.check_run_state)
            self._run_check("start_close_gates", self.check_start_close_gates)
            self._run_check("chain_state", self.check_chain_state)
        self._run_check("code_index", self.check_code_index)
        self._run_check("handoff", self.check_handoff)
        self._run_check("start_handoffs", self.check_start_handoffs, starts)
        self._run_check("acceptance", self.check_acceptance)
        self._run_check("document_graph", self.check_document_graph)
        self._run_check("contracts", self.check_contracts)
        self._run_check("domain_gate", self.check_domain_gate)
        self._run_check("model_gate", self.check_model_gate)
        self._run_check("construction_semantics", self.check_construction_semantics, starts, tasks)
        self._run_check("package_entry", self.check_package_entry)
        if not pre_audit:
            self._run_check("release_record", self.check_release_record)
        self._run_check("state_views", self.check_state_views)
        self._run_check("state", self.check_state)
        self._run_check("manifest", self.check_manifest)
        self._run_check("handoff_gate_consistency", self.check_handoff_gate_consistency)
        self.checked.extend(["plan", "starts", "tasks", "acceptance", "contracts", "state", "manifest"])
        return self.report()

    def check_handoff_gate_consistency(self) -> None:
        """A failed verify must not present 'authorize START' as the handoff."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("handoff_gate_consistency")
            return
        blocking = [f for f in self.findings
                    if str(f.get("severity") or "").upper() in {"P0", "P1"}
                    and not str(f.get("code") or "").startswith(("HANDOFF_", "MANIFEST_"))]
        handoff = load(self.root / "HANDOFF.json", {}) or {}
        if not isinstance(handoff, dict):
            handoff = {}
        if blocking:
            if not handoff.get("blockers"):
                self.add("P1", "HANDOFF_BLOCKERS_EMPTY", "HANDOFF.json",
                         f"{len(blocking)} P0/P1 finding(s) exist but handoff blockers is empty.",
                         "Record the failing gates as blockers; do not present start authorization.")
            nxt = handoff.get("next_legal_action")
            nxt = nxt if isinstance(nxt, dict) else {}
            if str(nxt.get("type") or "").upper() not in {"STOP", "BLOCK", "HOLD"}:
                self.add("P1", "HANDOFF_NEXT_ACTION_STALE", "HANDOFF.json",
                         f"P0/P1 findings exist but next_legal_action={nxt!r}.",
                         "Set the next action to the failing gate/blocker.")
        self.checked.append("handoff_gate_consistency")

    def check_applicability_matrix(self) -> None:
        """Validate the reviewed mechanism matrix when the package carries one."""
        path = self.root / "EXECUTION/APPLICABILITY.json"
        if not path.is_file():
            self.checked.append("applicability_matrix")
            return
        doc = load(path, {}) or {}
        if not isinstance(doc, dict):
            self.add("P1", "APPLICABILITY_MATRIX_INVALID", "EXECUTION/APPLICABILITY.json",
                     "APPLICABILITY.json is not an object.", "Restore the mechanism matrix.")
            self.checked.append("applicability_matrix")
            return
        if str(doc.get("status") or "").upper() == "DRAFT":
            self.add("P2", "APPLICABILITY_MATRIX_DRAFT", "EXECUTION/APPLICABILITY.json",
                     "The mechanism matrix is still DRAFT; REQUIRED/N/A decisions are not reviewed.",
                     "Complete owner/evidence/reason and set status REVIEWED.")
            self.checked.append("applicability_matrix")
            return
        rows = [r for r in (doc.get("mechanisms") or []) if isinstance(r, dict)]
        if not rows:
            self.add("P1", "APPLICABILITY_MATRIX_EMPTY", "EXECUTION/APPLICABILITY.json",
                     "No mechanism rows.", "Declare every applicable mechanism with a factual decision.")
        for row in rows:
            mid = str(row.get("mechanism_id") or "<mechanism>")
            decision = str(row.get("decision") or "").upper()
            if decision not in {"REQUIRED", "CONDITIONAL", "N/A"}:
                self.add("P1", "APPLICABILITY_DECISION", "EXECUTION/APPLICABILITY.json",
                         f"{mid}: invalid decision {decision!r}.",
                         "Use REQUIRED, CONDITIONAL or N/A.")
            if not str(row.get("reason") or "").strip():
                self.add("P1", "APPLICABILITY_REASON", "EXECUTION/APPLICABILITY.json",
                         f"{mid}: no factual reason.", "Cite the PRD/SHAPE evidence.")
            owners = [str(x) for x in (row.get("owner_tasks") or []) if str(x)]
            evidence = [str(x) for x in (row.get("evidence_required") or []) if str(x)]
            if decision in {"REQUIRED", "CONDITIONAL"} and not owners:
                self.add("P1", "APPLICABILITY_OWNER", "EXECUTION/APPLICABILITY.json",
                         f"{mid}: {decision} has no owner Task.", "Name the accountable Task/START.")
            if decision == "REQUIRED" and not evidence:
                self.add("P1", "APPLICABILITY_EVIDENCE", "EXECUTION/APPLICABILITY.json",
                         f"{mid}: REQUIRED has no evidence_required.", "Name the real evidence shape.")
            if decision == "CONDITIONAL" and not str(row.get("trigger") or "").strip():
                self.add("P1", "APPLICABILITY_TRIGGER", "EXECUTION/APPLICABILITY.json",
                         f"{mid}: CONDITIONAL has no trigger.", "State the trigger or decide N/A.")
        self.checked.append("applicability_matrix")

    def check_v620_evidence(self) -> None:
        """Validate additive v6.2 execution-evidence contracts when present."""
        marker = self.root / "EXECUTION/EVIDENCE_V620.json"
        if not marker.is_file():
            self._skip("not a v6.2 evidence package")
            return
        import execution_journal
        import test_history_check
        import runtime_surface_check
        import ownership_check
        errors: list[str] = []
        try:
            marker_doc = json.loads(marker.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            marker_doc = {}
            errors.append(f"EVIDENCE_V620 invalid JSON: {exc}")
        if not isinstance(marker_doc, dict) or str(marker_doc.get("schema_version") or "") != "1.0":
            errors.append("EVIDENCE_V620 must be an object with schema_version 1.0")
        journal = self.root / "EXECUTION/JOURNAL.jsonl"
        if journal.is_file() and journal.stat().st_size:
            errors += execution_journal.verify(self.root)
        history = self.root / "EXECUTION/TEST_HISTORY.json"
        if history.is_file():
            errors += test_history_check.verify(self.root)
        else:
            errors.append("EXECUTION/TEST_HISTORY.json missing")
        surface = self.root / "EXECUTION/RUNTIME_SURFACE.json"
        if surface.is_file():
            try:
                contract = json.loads(surface.read_text(encoding="utf-8-sig"))
            except Exception as exc:
                contract = {}
                errors.append(f"RUNTIME_SURFACE invalid JSON: {exc}")
            if contract.get("applicability") not in {"REQUIRED", "NOT_APPLICABLE"}:
                errors.append("RUNTIME_SURFACE applicability must be REQUIRED or NOT_APPLICABLE")
            elif contract.get("applicability") == "NOT_APPLICABLE":
                if not str(contract.get("reason") or "").strip():
                    errors.append("RUNTIME_SURFACE NOT_APPLICABLE requires a reason")
            else:
                if not isinstance(contract.get("inventory_command"), list) or not contract["inventory_command"]:
                    errors.append("RUNTIME_SURFACE REQUIRED needs inventory_command")
                if not contract.get("openapi_path") and not isinstance(contract.get("declared_routes"), list):
                    errors.append("RUNTIME_SURFACE REQUIRED needs openapi_path or declared_routes")
                else:
                    head = ""
                    try:
                        head = subprocess.check_output(["git", "-C", str(self.root), "rev-parse", "HEAD"],
                                                       text=True, stderr=subprocess.DEVNULL).strip()
                    except Exception:
                        pass
                    run_id = ""
                    for rel in ("state/RUN.json", "EXECUTION/STATE.json"):
                        doc = load(self.root / rel, {}) or {}
                        if isinstance(doc, dict):
                            run_id = str(doc.get("run_id") or doc.get("current_run_id") or "") if isinstance(doc, dict) else ""
                            if not run_id and isinstance(doc.get("current_run"), dict):
                                run_id = str(doc["current_run"].get("run_id") or "")
                        if run_id:
                            break
                    errors += runtime_surface_check.verify(
                        self.root, head, run_id, run_command=self.run_live_checks)
        else:
            errors.append("EXECUTION/RUNTIME_SURFACE.json missing")
        receipt = self.root / "EXECUTION/BUILD_RECEIPT.json"
        if receipt.is_file():
            try:
                doc = json.loads(receipt.read_text(encoding="utf-8-sig"))
            except Exception as exc:
                errors.append(f"BUILD_RECEIPT invalid JSON: {exc}")
            else:
                head = ""
                try:
                    head = subprocess.check_output(["git", "-C", str(self.root), "rev-parse", "HEAD"],
                                                   text=True, stderr=subprocess.DEVNULL).strip()
                except Exception:
                    pass
                if head and str(doc.get("commit") or "") != head:
                    errors.append("BUILD_RECEIPT commit differs from current HEAD")
                try:
                    exit_code = int(doc.get("exit_code", 1))
                except (TypeError, ValueError):
                    exit_code = 1
                if exit_code != 0:
                    errors.append("BUILD_RECEIPT exit_code is not 0")
        errors += ownership_check.verify(
            self.root, require=(marker_doc.get("ownership") == "REQUIRED"))
        for err in errors:
            self.add("P1", "V620_EVIDENCE", "EXECUTION/EVIDENCE_V620.json", err,
                     "Fix the v6.2 journal/test-history/runtime-surface/build receipt/ownership evidence.")
        self.checked.append("v620_evidence")

    def check_mode_contracts(self) -> None:
        if mode_route is None:
            if self.generated:
                self.add("P2", "MODE_CONTRACT_MODULES_MISSING", "scripts/",
                         "package-local runner lacks the optional mode/contract modules",
                         "Rebuild the package or copy the new scripts/ modules.")
            return
        mode_path = self.root / "EXECUTION/MODE.json"
        if mode_path.is_file():
            for err in mode_route.check_mode(self.root):
                self.add("P1", "MODE_INVALID", "EXECUTION/MODE.json", err,
                         "Rerun checks/mode_route.py route/check; do not hand-edit the mode lock.")
        elif self.generated:
            self.add("P2", "MODE_MISSING", "EXECUTION/MODE.json",
                     "generated package has no mode lock",
                     "Run checks/mode_route.py route --write before build_plan.")
        contract = self.root / "EXECUTION/EXECUTION_CONTRACT.json"
        if contract.is_file():
            for err in execution_contract.verify(self.root):
                self.add("P1", "EXECUTION_CONTRACT_INVALID", "EXECUTION/EXECUTION_CONTRACT.json", err,
                         "Rebuild the projection from TASKS/ACCEPTANCE; never hand-edit it.")
        elif self.generated:
            self.add("P2", "EXECUTION_CONTRACT_MISSING", "EXECUTION/EXECUTION_CONTRACT.json",
                     "generated package has no execution contract",
                     "Run build_onepack --write.")
        for rel, module in (("EXECUTION/TRACE_CROSSWALK.json", trace_crosswalk),
                            ("EXECUTION/IMPACT_CONTRACT.json", impact_contract)):
            doc, early = module.load_ledger(self.root)
            out = early if doc is None else module.validate(self.root, doc)
            for f in (out or {}).get("findings", []):
                self.add("P1", f.get("code", "CHANGE_CONTRACT_INVALID"), rel,
                         f.get("message", ""), f.get("fix", ""))
        facts = fact_check.validate_all(self.root)
        for f in facts.get("findings", []):
            self.add("P1", f.get("code", "FACT_INVALID"), f.get("path", "EXECUTION/FACTS"),
                     f.get("message", ""), f.get("fix", ""))

    def check_gspec(self) -> None:
        """A compiled v6 package must carry a current PASS G-SPEC."""
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if self._legacy_plan(plan) or not isinstance(plan.get("compiler"), dict):
            self.checked.append("gspec")
            return
        # A missing gate is blocked at start/export; an existing FAIL/stale gate
        # is a verify finding so it cannot hide behind a later manual start.
        if not (self.root / "EXECUTION/GATES/SPEC.json").is_file():
            # Pre-audit fixtures may verify before G-SPEC is written. Once an
            # independent audit gate exists, the package claims delivery
            # readiness and a missing admission gate is a hard finding.
            if (self.root / "EXECUTION/TEAM_AUDIT_GATE.json").is_file():
                self.add("P1", "GSPEC_MISSING", "EXECUTION/GATES/SPEC.json",
                         "The package has an audit gate but no G-SPEC admission gate.",
                         "Run gspec.py write after the admitted round and re-audit.")
            self.checked.append("gspec")
            return
        problem = gspec.legal_problem(self.root)
        if problem:
            self.add("P1", problem, "EXECUTION/GATES/SPEC.json",
                     "The cross-layer source/round/plan admission gate is missing, stale or failed.",
                     "Run gspec.py write after the current round/reviews/plan; fix every finding first.")
        self.checked.append("gspec")

    def check_membership(self, starts, tasks):
        """One authoritative START per Task; visible in check_results too."""
        owners: dict[str, list[str]] = {}
        for s in starts:
            for tid in s["task_ids"]:
                owners.setdefault(str(tid), []).append(str(s["start_id"]))
        for tid, sids in sorted(owners.items()):
            if len(sids) > 1:
                self.add("P0", "START_TASK_DUPLICATE_MEMBERSHIP", tid,
                         f"Task appears in multiple STARTs: {sids}.",
                         "One authoritative START membership; remove the duplicate.")
        for task in tasks:
            tid = str(task.get("task_id") or "")
            if tid and tid not in owners:
                self.add("P1", "TASK_ORPHAN", tid,
                         f"Task {tid} is not a member of any START.",
                         "Bind the Task to one START or remove it from the plan.")
        self.checked.append("membership")

    def check_foreign_plan(self, starts, tasks):
        """Read a foreign effective plan without judging it by current fields.

        The generic adapter can verify identity/membership and report counts.
        It cannot decide whether the foreign plan's Tasks satisfy the current
        ONEPACK contract, so it must not emit per-Task P1s for fields that the
        plan was never written to carry.
        """
        self.check_ids(starts, tasks)
        start_ids = {s["start_id"] for s in starts}
        task_ids = {t["task_id"] for t in tasks}
        for s in starts:
            for tid in s["task_ids"]:
                if tid not in task_ids:
                    self.add("P1", "FOREIGN_START_UNKNOWN_TASK", s["start_id"],
                             f"Unknown Task {tid} in the foreign plan.",
                             "Fix the foreign package or run its native checker.")
            for dep in s["depends_on"]:
                if dep and not self.known_dep(dep, task_ids, start_ids):
                    self.add("P1", "FOREIGN_START_UNKNOWN_DEP", s["start_id"],
                             f"Unknown dependency {dep} in the foreign plan.",
                             "Fix the foreign package or run its native checker.")
        self.check_membership(starts, tasks)
        for t in tasks:
            if t["start_id"] and t["start_id"] not in start_ids:
                self.add("P1", "FOREIGN_TASK_UNKNOWN_START", t["task_id"],
                         f"Unknown START {t['start_id']} in the foreign plan.",
                         "Fix the foreign package or run its native checker.")
        meta = self.foreign_plan or {}
        native = ", ".join(meta.get("native_entries") or []) or "none detected"
        self.add("P2", "LEGACY_PLAN_FOREIGN_SCHEMA", "construction/effective-plan.json",
                 f"Effective plan schema={meta.get('schema')!r} with {meta.get('starts')} STARTs "
                 f"and {meta.get('tasks')} Tasks is not the current ONEPACK contract. "
                 "The generic adapter read identities only; missing current fields are an "
                 "adapter boundary, not evidence that the package is incomplete.",
                 f"Use the package's native entry ({native}) for contract/completeness, or "
                 "declare legacy:true for read-only inspection, or rebuild as a v6 package.")
        if str(meta.get("reason") or "") == "PLAN_COMPILER_MISSING":
            self.add("P1", "PLAN_COMPILER_MISSING", "construction/effective-plan.json",
                     "Plan has starts/tasks (and maybe plan_digest) but no compiler/schema/source_mode. "
                     "It cannot be treated as a complete current plan.",
                     "Rebuild with build_plan.py so compiler identity is recorded; do not rely on a bare plan_digest.")
        if str(meta.get("reason") or "") == "PLAN_IDENTITY_MISSING":
            self.add("P1", "PLAN_IDENTITY_MISSING", "construction/effective-plan.json",
                     "Plan has starts/tasks but no compiler, schema, source_mode, plan_digest or legacy marker. "
                     "It cannot be classified as a verified current or legacy plan.",
                     "Restore the plan identity or declare legacy:true; do not let an anonymous plan pass as foreign.")
        self.checked.extend(["foreign-plan", "ids", "starts", "tasks"])

    def check_source_identity(self, tasks):
        if not self.generated:
            self._skip("non-generated package")
            return
        def check_hash(task_id, rel, expected, code):
            if not rel:
                return
            path = self.root / rel
            if not path.is_file():
                self.add("P1", "TASK_SOURCE_MISSING", task_id, f"{rel} is missing.", "Regenerate the file.")
                return
            if not expected:
                self.add("P2", "TASK_SOURCE_NO_SHA", task_id, f"{rel} has no hash.", "Bind the hash.")
                return
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if expected not in {actual, "sha256:" + actual}:
                self.add("P1", code, task_id, f"{rel} hash does not match.", "Regenerate the file; do not edit it silently.")
        for t in tasks:
            check_hash(t["task_id"], t.get("source_path"), t.get("source_sha256"), "STALE_SOURCE_SHA")
            check_hash(t["task_id"], t.get("capsule_path"), t.get("capsule_sha256"), "STALE_CAPSULE_SHA")
        self.checked.append("source-identity")

    def check_ids(self, starts, tasks):
        if len({s["start_id"] for s in starts}) != len(starts):
            self.add("P0", "DUPLICATE_START_ID", "STARTS", "Duplicate START id.", "Keep START ids unique.")
        if len({t["task_id"] for t in tasks}) != len(tasks):
            self.add("P0", "DUPLICATE_TASK_ID", "TASKS", "Duplicate Task id.", "Keep Task ids unique.")
        for s in starts:
            if s["status"] not in PASS_STATUSES and s["status"] not in {
                    "CLOSED_DONE", "CLOSED_CLAIMED", "CLOSED_BLOCKED", "CLOSED_FAILED"}:
                sev = "P1" if self.generated else "P2"
                self.add(sev, "UNKNOWN_START_STATUS", s["start_id"], f"status={s['status']}.", "Use a known START status.")
        for t in tasks:
            if t["status"] not in PASS_STATUSES and t["status"] not in {
                "DONE", "ADMITTED", "RED_VERIFIED", "EQUIVALENT_CHECK", "IMPLEMENTING",
                "TESTED_CANDIDATE", "REVIEWING", "REVIEW_ACCEPTED", "COMMITTED",
            }:
                sev = "P1" if self.generated else "P2"
                self.add(sev, "UNKNOWN_TASK_STATUS", t["task_id"], f"status={t['status']}.", "Use a known Task status.")

    @staticmethod
    def known_dep(dep: str, task_ids: set[str], start_ids: set[str]) -> bool:
        if dep in task_ids or dep in start_ids:
            return True
        # Some plans use START_xx_CLOSE as an implicit start-close dependency.
        if dep.endswith("_CLOSE") and dep[:-6] in start_ids:
            return True
        return False

    def check_cycle(self, starts):
        graph = {s["start_id"]: [d for d in s["depends_on"] if d] for s in starts}
        visiting, done = set(), set()

        def visit(n):
            if n in visiting:
                self.add("P0", "START_DEP_CYCLE", n, "Dependency cycle.", "Break the START DAG.")
                return
            if n in done:
                return
            visiting.add(n)
            for m in graph.get(n, []):
                if m in graph:
                    visit(m)
            visiting.remove(n)
            done.add(n)

        for n in graph:
            visit(n)

    def check_policy(self, tasks):
        if not self.generated:
            self._skip("non-generated package")
            return
        policy = load(self.root / "EXECUTION/POLICY.json", {}) or {}
        if not isinstance(policy, dict) or not policy:
            self.add("P1", "POLICY_MISSING", "EXECUTION/POLICY.json",
                     "Generated package has no policy.", "Generate the default protected/secret path policy.")
            return
        protected = [str(x) for x in (policy.get("protected_paths") or [])]
        secrets = [str(x) for x in (policy.get("secret_paths") or [])]
        for t in tasks:
            paths = set()
            for key in ("write_paths", "test_paths", "read_write_scope"):
                paths.update(str(x) for x in (t.get(key) or []))
            for raw in paths:
                path = raw.replace("\\", "/").strip()
                if not path:
                    continue
                if path.startswith("/") or ".." in Path(path).parts:
                    self.add("P0", "TASK_PATH_UNSAFE", t["task_id"], f"Unsafe write path {path!r}.", "Use a relative path inside the package.")
                    continue
                if any(ch in path for ch in "*?[") and "**" in path:
                    self.add("P1", "TASK_WRITE_BROAD_GLOB", t["task_id"],
                             f"Write path {path!r} is a broad glob.", "Use a concrete directory/file scope; do not claim **.")
                for p in protected:
                    if path == p.rstrip("/") or path.startswith(p.rstrip("/") + "/"):
                        self.add("P1", "TASK_WRITE_PROTECTED", t["task_id"], f"Write path {path!r} intersects protected {p!r}.", "Remove the protected path from the Task scope.")
                for pattern in secrets:
                    pat = pattern.replace("\\", "/")
                    matched = False
                    if pat.endswith("/"):
                        matched = path == pat.rstrip("/") or path.startswith(pat)
                    elif "**" in pat:
                        import re as _re
                        rx = _re.escape(pat).replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
                        matched = bool(_re.search(rx, path))
                    else:
                        matched = fnmatch.fnmatch(path, pat) or fnmatch.fnmatch(Path(path).name, pat)
                    if matched:
                        self.add("P1", "TASK_WRITE_SECRET", t["task_id"], f"Write path {path!r} matches secret pattern {pattern!r}.", "Never write credentials or secret files from a Task.")
        self.checked.append("policy")

    def check_task_cycle(self, tasks):
        task_ids = {t["task_id"] for t in tasks}
        graph = {t["task_id"]: [d for d in (t.get("depends_on") or []) if d in task_ids] for t in tasks}
        visiting, done = set(), set()

        def visit(node):
            if node in visiting:
                self.add("P0", "TASK_DEP_CYCLE", node, "Task dependency cycle.", "Break the Task DAG.")
                return
            if node in done:
                return
            visiting.add(node)
            for dep in graph.get(node, []):
                visit(dep)
            visiting.remove(node)
            done.add(node)

        for node in graph:
            visit(node)
        self.checked.append("task-cycle")

    def check_spec_inputs(self, starts, tasks):
        start_fields = ["objective", "task_ids", "dependencies", "integration_journeys", "shared_contracts",
                        "environments", "risk", "out_of_scope", "stage_gates", "stop_boundary"]
        task_fields = ["source_requirements", "user_jobs", "observable_outcome", "dependencies",
                       "read_write_scope", "acceptance_invariants", "design_and_architecture_decisions",
                       "affected_layers", "external_capability_plan", "TDD_or_equivalent_check",
                       "formal_test_plan", "focused_E2E_or_NA_reason", "regression_risk",
                       "reviewer_independence", "environment_permission", "rollback_or_recovery",
                       "evidence_destination", "impact_profile", "quality_selection"]
        core_start = ["objective", "task_ids", "dependencies", "stop_boundary"]
        core_task = ["source_requirements", "observable_outcome", "read_write_scope", "evidence_destination", "TDD_or_equivalent_check"]

        def is_missing(value) -> bool:
            # An explicitly empty list is a valid contract value (root START/Task
            # with no dependencies, empty out-of-scope); a missing key is not.
            if value is None or value == "":
                return True
            if isinstance(value, list):
                return False
            if isinstance(value, dict):
                return not value
            return False

        missing_core_start = [f"{s['start_id']}:{k}" for s in starts for k in core_start
                              if k not in s or (k != "dependencies" and s.get(k) in (None, "", []))]
        missing_core_task = [f"{t['task_id']}:{k}" for t in tasks for k in core_task
                             if k not in t or t.get(k) in (None, "", [])]
        missing_starts = [f"{s['start_id']}:{k}" for s in starts for k in start_fields
                          if k not in s or is_missing(s.get(k))]
        missing_tasks = [f"{t['task_id']}:{k}" for t in tasks for k in task_fields
                         if (k not in t and k != "dependencies")
                         or (k in t and is_missing(t.get(k)))]
        if missing_core_start:
            self.add("P1", "START_INPUT_CORE_MISSING", "STARTS", f"Core START input missing: {missing_core_start[:8]}.", "Fill objective/task_ids/dependencies/stop_boundary before handoff.")
        if missing_core_task:
            self.add("P1", "TASK_INPUT_CORE_MISSING", "TASKS", f"Core Task input missing: {missing_core_task[:8]}.", "Fill source_requirements/observable_outcome/read_write_scope/evidence_destination before handoff.")
        if missing_starts:
            self.add("P2", "START_INPUT_INCOMPLETE", "STARTS", f"{len(missing_starts)} start input field(s) missing: {missing_starts[:6]}.", "Fill the rest of the 04.3/04.5 START input contract; runtime values may remain NOT_RUN.")
        if missing_tasks:
            effective = load(self.root / "construction/effective-plan.json", {}) or {}
            hardened = isinstance(effective, dict) and effective.get("hardening") is True
            sev = "P1" if self.generated and hardened else "P2"
            self.add(sev, "TASK_INPUT_INCOMPLETE", "TASKS", f"{len(missing_tasks)} task input field(s) missing: {missing_tasks[:6]}.", "Fill the rest of the 04.4 Task input contract; do not fabricate runtime evidence.")
        for t in tasks:
            impact = t.get("impact_profile")
            if not isinstance(impact, dict) or not impact:
                self.add("P2", "IMPACT_PROFILE_MISSING", t["task_id"], "No impact_profile.", "Record UI/critical journey/form impact; do not default to false without facts.")
        self.checked.append("spec-inputs")

    def check_capability_decisions(self, tasks):
        """UI/security/performance Tasks need an explicit capability decision,
        and security/performance need a named specialist reviewer."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("capability-decisions")
            return
        for t in tasks:
            if not isinstance(t, dict):
                continue
            tid = str(t.get("task_id") or "")
            layer_problem = quality_rules.layer_list_problem(t)
            if layer_problem:
                self.add("P1", "AFFECTED_LAYERS_INVALID", tid, layer_problem,
                         "Declare affected_layers as a list of non-empty layer names.")
            raw_layers = t.get("affected_layers")
            layers = ({str(x).strip().lower() for x in raw_layers}
                      if isinstance(raw_layers, list) else set())
            unknown_layers = sorted(layers - quality_rules.KNOWN_LAYERS) if not layer_problem else []
            if unknown_layers:
                self.add("P1", "AFFECTED_LAYERS_UNKNOWN", tid,
                         f"Unrecognized affected_layers: {unknown_layers}.",
                         "Use canonical layer names; an unknown name disables its trigger.")
            raw_permissions = t.get("permissions")
            permission_problem = quality_rules.permission_list_problem(t)
            if permission_problem:
                self.add("P1", "TASK_PERMISSIONS_INVALID", tid, permission_problem,
                         "Declare permissions as a list of non-empty strings.")
                raw_permissions = []
            permissions = ({str(x).strip().lower() for x in raw_permissions}
                           if isinstance(raw_permissions, list) else set())
            required = quality_rules.required_techniques(t)
            qmap = quality_rules.quality_map(t)
            high_risk_perm = bool(permissions & quality_rules.HIGH_RISK_PERMISSIONS)
            ui = (quality_rules.is_ui_task(t) or t.get("ui") is True
                  or bool(t.get("page_ids")) or bool(t.get("journey_ids")))
            security = (bool(layers & quality_rules.SECURITY_LAYERS)
                        or "SECURITY" in required or high_risk_perm
                        or str((qmap.get("SECURITY") or {}).get("decision") or "").upper() == "REQUIRED")
            performance = (bool(layers & quality_rules.PERFORMANCE_LAYERS)
                           or "PERFORMANCE" in required
                           or str((qmap.get("PERFORMANCE") or {}).get("decision") or "").upper() == "REQUIRED")
            if not (ui or security or performance):
                continue
            decision = t.get("capability_decision")
            if not isinstance(decision, dict) or not decision:
                self.add("P1", "CAPABILITY_DECISION_MISSING", tid,
                         "UI/security/performance Task has no capability decision.",
                         "Record host inventory, candidates, decision, reason and any adopted artifact.")
            else:
                kind = str(decision.get("decision") or "").upper()
                if kind not in {"ADOPTED", "REUSED_EXISTING", "NOT_NEEDED", "BLOCKED"}:
                    self.add("P1", "CAPABILITY_DECISION_INVALID", tid,
                             f"decision={kind or 'MISSING'!r}.",
                             "Use ADOPTED/REUSED_EXISTING/NOT_NEEDED/BLOCKED.")
                if str(decision.get("applicability") or "").upper() != "REQUIRED":
                    self.add("P1", "CAPABILITY_DECISION_APPLICABILITY", tid,
                             "Triggered capability decision must be REQUIRED.",
                             "Set applicability=REQUIRED or remove the trigger.")
                if not isinstance(decision.get("host_inventory"), list):
                    self.add("P1", "CAPABILITY_HOST_INVENTORY", tid,
                             "Capability decision has no host_inventory list.",
                             "Record the host skills/tools considered (an empty list is a fact).")
                if not isinstance(decision.get("candidates"), list):
                    self.add("P1", "CAPABILITY_CANDIDATES", tid,
                             "Capability decision has no candidates list.",
                             "Record the candidate skills/tools considered (an empty list is a fact).")
                reason = str(decision.get("reason") or "").strip()
                if len(reason) < 10:
                    self.add("P1", "CAPABILITY_DECISION_REASON", tid,
                             "Capability decision reason is missing or too generic.",
                             "State the concrete reason for the selected/reused/none path.")
                if kind == "BLOCKED":
                    self.add("P1", "CAPABILITY_BLOCKED", tid,
                             "Capability is blocked; the Task cannot be dispatched.",
                             "Resolve the capability or record an authorized alternative.")
                if kind == "ADOPTED":
                    adoption = decision.get("adoption") if isinstance(decision.get("adoption"), dict) else {}
                    rel = str(adoption.get("artifact_path") or "")
                    artifact = (self.root / rel).resolve() if rel else None
                    inside = False
                    inside_rel = ""
                    if artifact is not None:
                        try:
                            inside_rel = artifact.relative_to(self.root.resolve()).as_posix()
                            inside = True
                        except ValueError:
                            inside = False
                    if not rel or not inside or not artifact.is_file():
                        self.add("P1", "CAPABILITY_ARTIFACT_MISSING", tid,
                                 f"adopted capability artifact={rel!r} is missing or outside the package.",
                                 "Bind a real adopted component/token/file inside the package.")
                    elif (inside_rel in {"ONEPACK_PLAN.json", "MANIFEST.sha256",
                                         "CONTROL_MANIFEST.sha256", "SKILL_VERSION.json"}
                          or any(inside_rel == d.rstrip("/") or inside_rel.startswith(d)
                                 for d in ("EXECUTION/", "state/", "construction/", "CURRENT_SPEC/",
                                           "MODEL/", "EXPORT/", "evidence/"))):
                        self.add("P1", "CAPABILITY_ARTIFACT_SCOPE", tid,
                                 f"adopted capability artifact={rel!r} is a control ledger, not a product artifact.",
                                 "Bind the actual component/token/file produced by adoption.")
                    runtime = adoption.get("runtime_evidence")
                    if runtime is not None and not isinstance(runtime, dict):
                        self.add("P1", "CAPABILITY_RUNTIME_UNPROVEN", tid,
                                 "runtime_evidence must be an object.",
                                 "Record status plus case/run/evidence for runtime proof.")
                    elif isinstance(runtime, dict) and runtime:
                        runtime_status = str(runtime.get("status") or "").strip().upper()
                        if runtime_status not in {"PLANNED", "VERIFIED_IN_RUNTIME"}:
                            self.add("P1", "CAPABILITY_RUNTIME_STATUS", tid,
                                     f"runtime_evidence.status={runtime_status or 'MISSING'!r}.",
                                     "Use PLANNED or VERIFIED_IN_RUNTIME.")
                        elif runtime_status == "VERIFIED_IN_RUNTIME":
                            missing = [k for k in ("case_id", "run_id", "evidence_ref")
                                       if not str(runtime.get(k) or "").strip()]
                            if missing:
                                self.add("P1", "CAPABILITY_RUNTIME_UNPROVEN", tid,
                                         f"VERIFIED_IN_RUNTIME lacks {missing}.",
                                         "Attach the real case/run/evidence reference.")
                            else:
                                ev = str(runtime.get("evidence_ref"))
                                idx = load(self.root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
                                records = [r for r in idx.get("records") or [] if isinstance(r, dict)]
                                record = next((r for r in records
                                               if str(r.get("evidence_id") or r.get("id")) == ev), None)
                                if record is None:
                                    self.add("P1", "CAPABILITY_RUNTIME_UNPROVEN", tid,
                                             f"runtime evidence {ev!r} is not in EVIDENCE_INDEX.json.",
                                             "Use an evidence_id from the package evidence ledger.")
                                else:
                                    result = str(record.get("result") or record.get("status") or "").upper()
                                    if result != "PASS":
                                        self.add("P1", "CAPABILITY_RUNTIME_UNPROVEN", tid,
                                                 f"runtime evidence {ev!r} is not PASS.",
                                                 "Use a PASS evidence record.")
                                    if str(record.get("task_id") or "") != tid:
                                        self.add("P1", "CAPABILITY_RUNTIME_UNPROVEN", tid,
                                                 f"runtime evidence {ev!r} belongs to another Task.",
                                                 "Use evidence owned by this Task.")
                                    if str(record.get("case_id") or "") != str(runtime.get("case_id") or ""):
                                        self.add("P1", "CAPABILITY_RUNTIME_UNPROVEN", tid,
                                                 "runtime case_id does not match the evidence record.",
                                                 "Bind the exact case.")
                                    if str(record.get("run_id") or "") != str(runtime.get("run_id") or ""):
                                        self.add("P1", "CAPABILITY_RUNTIME_UNPROVEN", tid,
                                                 "runtime run_id does not match the evidence record.",
                                                 "Bind the exact run.")
                                    candidate = str(record.get("candidate_tree") or "").strip()
                                    if not candidate:
                                        self.add("P1", "CAPABILITY_RUNTIME_UNPROVEN", tid,
                                                 f"runtime evidence {ev!r} has no candidate_tree.",
                                                 "Record the candidate tree the runtime proof ran on.")
                                    else:
                                        run = self.load_task_run(tid)
                                        run_candidate = str((run.get("candidate") or {}).get("digest") or "")
                                        if run_candidate and candidate != run_candidate:
                                            self.add("P1", "CAPABILITY_RUNTIME_UNPROVEN", tid,
                                                     "runtime candidate_tree does not match the Task run.",
                                                     "Use evidence captured on this Task's candidate.")
                                    artifacts = record.get("artifacts")
                                    if not isinstance(artifacts, list) or not artifacts:
                                        self.add("P1", "CAPABILITY_RUNTIME_UNPROVEN", tid,
                                                 f"runtime evidence {ev!r} has no artifacts.",
                                                 "Attach the run trace/report produced by the proof.")
                                    accepted = {str(x) for x in (t.get("acceptance_ids") or [])}
                                    case_id = str(runtime.get("case_id") or "")
                                    if accepted and case_id not in accepted:
                                        self.add("P1", "CAPABILITY_RUNTIME_UNPROVEN", tid,
                                                 f"runtime case {case_id!r} is not an acceptance case of this Task.",
                                                 "Bind an acceptance case owned by the Task.")
            if security or performance:
                plan = t.get("specialist_review_plan") if isinstance(t.get("specialist_review_plan"), dict) else {}
                roles = {str(x).upper() for x in (t.get("review_roles") or [])}
                for axis, active in (("security", security), ("performance", performance)):
                    if not active:
                        continue
                    row = plan.get(axis) if isinstance(plan.get(axis), dict) else {}
                    role = str(row.get("reviewer_role") or "").strip().upper()
                    if role not in {"SECURITY", "PERFORMANCE", "UX", "ACCESSIBILITY"}:
                        self.add("P1", "SPECIALIST_REVIEW_ROLE_INVALID", tid,
                                 f"{axis}: reviewer_role={role!r}.",
                                 "Use SECURITY/PERFORMANCE/UX/ACCESSIBILITY.")
                    if row.get("required") is not True:
                        self.add("P1", "SPECIALIST_REVIEW_PLAN_MISSING", tid,
                                 f"{axis}: specialist review is not declared required.",
                                 "Add a specialist_review_plan row with reviewer_role and checklist.")
                    checklist = row.get("checklist")
                    if (not isinstance(checklist, list) or not checklist
                            or any(not isinstance(x, str) or not x.strip() for x in checklist)):
                        self.add("P1", "SPECIALIST_REVIEW_CHECKLIST", tid,
                                 f"{axis}: specialist checklist must be a non-empty list of strings.",
                                 "List the concrete checks the specialist must perform.")
                    if role not in roles:
                        self.add("P1", "SPECIALIST_REVIEW_ROLE_MISSING", tid,
                                 f"{axis}: review_roles lacks {role}.",
                                 "Add the specialist role so execution gate requires the review.")
        self.checked.append("capability-decisions")

    def check_ui_quality(self, tasks):
        for t in tasks:
            if not t.get("impact_profile") and not t.get("affected_layers") and not quality_rules.is_ui_task(t):
                continue
            if t.get("verification_scope") == "SYSTEM":
                # System gates declare their own evidence families/host; do not
                # turn a project declaration into an inferred UI requirement.
                for item in quality_rules.invalid_decisions(t):
                    self.add("P2", "SYSTEM_GATE_QUALITY_INVALID", t["task_id"],
                             f"quality_selection decision invalid: {item}.",
                             "Use REQUIRED/CONDITIONAL/NOT_APPLICABLE with reason/trigger.")
                for tech in quality_rules.unknown_techniques(t):
                    self.add("P2", "SYSTEM_GATE_QUALITY_UNKNOWN", t["task_id"],
                             f"quality_selection uses unknown technique {tech!r}.",
                             "Use a technique in quality_rules.TECHNIQUES or extend the rule table.")
                continue
            missing = quality_rules.missing_techniques(t)
            if missing:
                self.add("P1", "TASK_MISSING_QUALITY", t["task_id"],
                         f"Task impact requires quality families not selected: {missing}.",
                         "Add the required E2E/axe/keyboard/layout/visual/API/DB/async/AI/security/performance families, or record a factual N/A reason.")
            for item in quality_rules.invalid_decisions(t):
                self.add("P1", "QUALITY_DECISION_INVALID", t["task_id"],
                         f"quality_selection decision invalid: {item}.",
                         "Use REQUIRED/CONDITIONAL/NOT_APPLICABLE with reason/trigger.")
            for tech in quality_rules.unknown_techniques(t):
                self.add("P1", "QUALITY_UNKNOWN_TECHNIQUE", t["task_id"],
                         f"quality_selection uses unknown technique {tech!r}.",
                         "Use a technique in quality_rules.TECHNIQUES or extend the rule table.")
        self.checked.append("quality-selection")

    def check_quality_case_ownership(self, tasks):
        """A REQUIRED quality family must be owned by a real acceptance case.

        This is the task-level counterpart of the browser/API split: the
        family's artifact is required only on the case(s) that own the
        technique, and those case ids must exist. Deleting the only scanning
        case therefore fails plan verification instead of silently leaving the
        obligation unowned.
        """
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("quality-case-ownership")
            return
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        # Hardened plans own the artifact projection; legacy plans keep their
        # authored artifact sets and are judged by the older gates only.
        if not isinstance(effective, dict) or effective.get("hardening") is not True \
                or self._legacy_plan(effective):
            self.checked.append("quality-case-ownership")
            return
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gates = [g for g in (acc.get("gates") or acc.get("acceptance") or [])
                 if isinstance(g, dict)]
        gate_ids = {str(g.get("gate_id") or g.get("acceptance_id") or "") for g in gates}
        gate_by = {str(g.get("gate_id") or g.get("acceptance_id") or ""): g for g in gates}
        matrix = load(self.root / "EXECUTION/TEST_MATRIX.json", {}) or {}
        matrix_ids = {str(c.get("case_id")) for c in (matrix.get("cases") or [])
                      if isinstance(c, dict) and c.get("case_id")}
        for t in tasks:
            if str(t.get("verification_scope") or "").upper() == "SYSTEM" \
                    or str(t.get("acceptance_layer") or "").upper() in {
                        "LOCAL_FRESH", "STAGING_FULL", "RC_INDEPENDENT",
                        "PRODUCTION_SMOKE", "MIGRATION_RECOVERY"}:
                continue
            tid = str(t.get("task_id") or "")
            for item in t.get("quality_selection") or []:
                if not isinstance(item, dict):
                    continue
                if str(item.get("decision") or "").upper() != "REQUIRED":
                    continue
                technique = str(item.get("technique") or "")
                case_ids = [str(x) for x in
                            (item.get("authored_case_ids") or item.get("case_ids") or [])
                            if str(x)]
                artifact = quality_rules.ARTIFACTS.get(technique)
                if not case_ids:
                    self.add("P1", "QUALITY_CASE_OWNER_MISSING", tid,
                             f"required quality {technique} names no case; no case owns its evidence.",
                             "Bind the technique to the acceptance case that renders/exercises it.")
                    continue
                unknown = [cid for cid in case_ids
                           if cid not in gate_ids and cid not in matrix_ids]
                if unknown:
                    self.add("P1", "QUALITY_CASE_UNKNOWN", tid,
                             f"required quality {technique} names unknown case(s) {unknown[:6]}.",
                             "Bind the technique to an existing acceptance gate or TDD case.")
                owners = [gate_by[cid] for cid in case_ids if cid in gate_by]
                focused_owners = [gate for gate in owners
                                  if str(gate.get("layer") or "").upper() == "TASK_FOCUSED"]
                if artifact and not focused_owners:
                    self.add("P1", "QUALITY_ARTIFACT_UNOWNED", tid,
                             f"required quality {technique} has no TASK_FOCUSED case; "
                             f"artifact {artifact!r} would have no owner.",
                             "Bind the technique to a Task-focused case that requires the artifact.")
                elif artifact and not any(
                        artifact in (gate.get("required_artifacts") or [])
                        for gate in focused_owners):
                    self.add("P1", "QUALITY_ARTIFACT_UNOWNED", tid,
                             f"required quality {technique} artifact {artifact!r} is not "
                             f"required by its case(s) {sorted(set(case_ids))[:6]}.",
                             "Attach the artifact to the owning case, not to unrelated gates.")
        self.checked.append("quality-case-ownership")

    def _evidence_ref_resolves(self, ref: str) -> bool:
        """A quality N/A evidence string must name a real artifact, not a label."""
        text = str(ref or "").strip()
        if not text:
            return False
        if text.startswith(("http://", "https://")):
            return False
        path = (self.root / text).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError:
            return False
        if path.exists():
            return True
        index = load(self.root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
        for record in index.get("records") or []:
            if not isinstance(record, dict):
                continue
            if text in {str(record.get("evidence_id") or ""), str(record.get("id") or "")}:
                return True
        for receipt_path in (self.root / "EXECUTION/AUDIT_RECEIPTS").glob("*.json") \
                if (self.root / "EXECUTION/AUDIT_RECEIPTS").is_dir() else []:
            receipt = load(receipt_path, {}) or {}
            if not isinstance(receipt, dict):
                continue
            if text in {str(receipt.get("role") or ""), str(receipt.get("reviewer_context") or ""),
                        str(receipt.get("principal_id") or "")}:
                return True
        return False

    def check_quality_metadata(self, tasks):
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        hardened = effective.get("hardening") is True
        for t in tasks:
            missing = quality_rules.missing_quality_metadata(t)
            if missing:
                sev = "P1" if self.generated else "P2"
                self.add(sev, "TASK_QUALITY_METADATA_MISSING", t["task_id"],
                         f"quality_selection entries lack or invent dimension/visual mapping: {missing[:8]}.",
                         "Add valid Q01–Q12 dimensions and V01–V16 visual faces for the selected techniques.")
            if not self.generated:
                continue
            impact = quality_rules.default_impact(t)
            raw_layers = t.get("affected_layers")
            layers = ({str(x).strip().lower() for x in raw_layers}
                      if isinstance(raw_layers, list) else set())
            ui_impact = bool(impact.get("ui_surfaces"))
            contradictory = (not ui_impact and
                             (impact.get("interactive_ui_change") or impact.get("visual_change")
                              or impact.get("checkout_or_complex_form") or t.get("ux_journeys")))
            sev = "P1" if hardened else "P2"
            if contradictory:
                self.add(sev, "TASK_IMPACT_CONTRADICTION", t["task_id"],
                         "impact_profile has no ui_surfaces but claims interactive/visual/form or carries a UX journey.",
                         "Set ui_surfaces/affected_layers consistently, or remove the UI/form flags and journey.")
            if ui_impact and not (layers & quality_rules.UI_LAYERS):
                self.add(sev, "TASK_UI_SURFACE_WITHOUT_UI_LAYER", t["task_id"],
                         "impact_profile declares a UI surface but affected_layers has no UI/web layer.",
                         "Declare the UI layer or mark the Task as a backend consumer.")
            qmap = quality_rules.quality_map(t)
            if not qmap:
                implementation = bool(t.get("write_paths") or t.get("test_paths"))
                self.add("P1" if (hardened and implementation) else "P2",
                         "TASK_QUALITY_UNDECIDED", t["task_id"],
                         "Task has no quality_selection decision (even N/A must be recorded).",
                         "Record REQUIRED/CONDITIONAL/NOT_APPLICABLE per applicable family.")
            required = quality_rules.required_techniques(t)
            if t.get("page_ids"):
                required |= set(quality_rules.UI_BASE) | {
                    "E2E_BEHAVIOR", "KEYBOARD_FOCUS", "LAYOUT_GEOMETRY"}
            required_decisions = {tech for tech, q in qmap.items()
                                  if str(q.get("decision") or "").upper()
                                  in {"REQUIRED", "N/A", "NOT_APPLICABLE"}}
            missing_quality = sorted(required - required_decisions)
            if missing_quality:
                self.add("P1", "TASK_QUALITY_DECISION_MISSING", t["task_id"],
                         f"required quality families have no decision: {missing_quality[:8]}.",
                         "Record REQUIRED or a reviewed N/A with reviewer/evidence for each family.")
            invalid_na = quality_rules.invalid_na_for_required(t)
            if invalid_na:
                self.add(sev, "TASK_QUALITY_REQUIRED_NA", t["task_id"],
                         f"required quality families are marked NOT_APPLICABLE: {invalid_na[:8]}.",
                         "Make the impact profile consistent or provide a real trigger/evidence instead of N/A.")
            builder = str(effective.get("builder_context") or "").strip()
            for technique, q in qmap.items():
                if str(q.get("decision") or "").upper() not in {"N/A", "NOT_APPLICABLE"}:
                    continue
                reviewer = str(q.get("reviewer") or "").strip()
                evidence = str(q.get("evidence") or "").strip()
                if reviewer and builder and reviewer == builder:
                    self.add("P1", "TASK_QUALITY_NA_SELF_REVIEW", t["task_id"],
                             f"{technique} N/A is reviewed by the builder context.",
                             "Use an independent reviewer for an N/A decision.")
                if evidence and not self._evidence_ref_resolves(evidence):
                    self.add("P1", "TASK_QUALITY_NA_EVIDENCE_UNRESOLVED", t["task_id"],
                             f"{technique} N/A evidence {evidence!r} does not resolve to a package file, "
                             "evidence record or audit receipt.",
                             "Attach the real evidence or remove the N/A.")
            if impact.get("checkout_or_complex_form"):
                form = qmap.get("FORM_FRICTION") or {}
                if str(form.get("decision") or "").upper() in {"N/A", "NOT_APPLICABLE"}:
                    self.add(sev, "TASK_FORM_IMPACT_NA", t["task_id"],
                             "checkout_or_complex_form is true but FORM_FRICTION is NOT_APPLICABLE.",
                             "Record the form contract, or remove the checkout/form flag.")
            inv = {str(x).strip().lower() for x in (t.get("acceptance_invariants") or [])}
            if len(inv) >= 2 and inv <= {"positive", "negative", "recovery"}:
                self.add("P2", "TASK_ACCEPTANCE_INVARIANTS_GENERIC", t["task_id"],
                         "acceptance_invariants are only the generic positive/negative/recovery labels.",
                         "Write the Task-specific invariants that the gates must read back.")
        self.checked.append("quality-metadata")

    def check_delivery_bindings(self, starts, tasks):
        """Task E2E ownership and package journey registry (v4.0)."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("delivery-bindings")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("delivery-bindings")
            return
        by_id = {t["task_id"]: t for t in tasks}
        journeys = {str(j.get("journey_id")): j for j in (plan.get("journey_registry") or []) if isinstance(j, dict)}
        gate_ids = {str(g.get("gate_id") or g.get("acceptance_id")) for g in
                    (load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}).get("gates") or []}
        # One shared browser harness (runner/config/fixture namespace) is a
        # Task, not a paragraph. Focused browser cases without it let every
        # Task invent a private browser and turn the suite into theater.
        for issue in quality_rules.e2e_harness_issues(plan, tasks):
            code = issue.split(":", 1)[0]
            self.add("P1", code, "e2e_harness", issue,
                     "Declare one shared browser Task with runner/config/fixture namespace/browsers.")
        harness = plan.get("e2e_harness") if isinstance(plan.get("e2e_harness"), dict) else {}
        if str(harness.get("applicability") or "REQUIRED").upper() == "REQUIRED":
            config_rel = str(harness.get("config_path") or "").strip()
            if config_rel:
                config_path = (self.root / config_rel).resolve()
                try:
                    config_path.relative_to(self.root.resolve())
                except ValueError:
                    self.add("P1", "E2E_HARNESS_CONFIG_ESCAPE", "e2e_harness",
                             f"config_path {config_rel!r} escapes the package.",
                             "Keep the harness config inside the package.")
                else:
                    if not config_path.is_file():
                        self.add("P1", "E2E_HARNESS_CONFIG_FILE", "e2e_harness",
                                 f"config_path {config_rel!r} does not exist.",
                                 "Create the real harness config or fix the path.")
                    else:
                        body = config_path.read_text(encoding="utf-8", errors="replace").lower()
                        if not any(token in body for token in quality_rules.BROWSER_RUNNERS):
                            self.add("P1", "E2E_HARNESS_CONFIG_FILE", "e2e_harness",
                                     f"config_path {config_rel!r} names no browser runner.",
                                     "Point at a real Playwright/Cypress/WebDriver config.")
            harness_task_id = str(harness.get("task_id") or "")
            harness_task = by_id.get(harness_task_id)
            if harness_task and not (harness_task.get("test_paths")
                                     or harness_task.get("test_obligation")):
                self.add("P1", "E2E_HARNESS_TASK_TEST", harness_task_id,
                         "Harness Task has no test_paths or reviewed test obligation.",
                         "Give the harness Task its own executable setup/fixture check.")
            harness_browsers = {str(b) for b in (harness.get("browsers") or []) if str(b)}
            if harness_browsers:
                for task in tasks:
                    for case in quality_rules.binding_cases(task):
                        browser = str(case.get("browser_project") or "")
                        if browser and browser not in harness_browsers:
                            self.add("P1", "E2E_HARNESS_BROWSER_UNBOUND", str(task.get("task_id")),
                                     f"case {case.get('case_id')} browser {browser!r} is not in e2e_harness.browsers.",
                                     "Add the browser to the shared harness or remove the case claim.")
        ui_tasks = [t for t in tasks if quality_rules.default_impact(t).get("ui_surfaces")]
        for t in tasks:
            tid = t["task_id"]
            binding = t.get("e2e_binding")
            if not isinstance(binding, dict) or not binding:
                self.add("P1", "TASK_E2E_BINDING_MISSING", tid,
                         "Task has no e2e_binding decision.",
                         "Declare REQUIRED_FOCUSED / DEFERRED_TO_SURFACE / NOT_APPLICABLE / a release mode.")
                continue
            issues = quality_rules.e2e_binding_issues(t)
            if issues:
                self.add("P1", "TASK_E2E_BINDING_INVALID", tid,
                         "; ".join(issues[:8]), "Fix the Task E2E ownership/cases/browser/assertion.")
            mode = str(binding.get("mode") or "").upper()
            if mode == "DEFERRED_TO_SURFACE":
                for target_id in binding.get("deferred_to") or []:
                    target = by_id.get(str(target_id))
                    if not target:
                        self.add("P1", "TASK_E2E_DEFERRED_UNKNOWN", tid,
                                 f"deferred_to {target_id!r} is not a Task.", "Point at a real surface Task.")
                        continue
                    target_mode = str((target.get("e2e_binding") or {}).get("mode") or "").upper()
                    if target_mode not in {"REQUIRED_FOCUSED", "FULL_SYSTEM", "ENVIRONMENT_E2E"}:
                        self.add("P1", "TASK_E2E_DEFERRED_NO_OWNER", tid,
                                 f"deferred_to {target_id} has mode {target_mode or 'missing'}.",
                                 "The deferred owner must actually carry focused/system E2E.")
            if mode == "REQUIRED_FOCUSED":
                for case in quality_rules.binding_cases(t):
                    cid = str(case.get("case_id") or "")
                    if cid and cid not in gate_ids:
                        self.add("P1", "TASK_E2E_CASE_UNBOUND", tid,
                                 f"case {cid} has no acceptance gate.", "Materialize the case as an acceptance gate.")
                    if str(case.get("technique") or "") in quality_rules.UI_CASE_TECHNIQUES and not case.get("browser_project"):
                        self.add("P1", "TASK_E2E_BROWSER_MISSING", tid,
                                 f"case {cid} has no browser_project.", "Bind the real browser/device host.")
                    test_rel = str(case.get("test_path") or "")
                    if test_rel:
                        # The browser claim belongs to the program the command
                        # actually runs. A wrapper that receives the adapter
                        # path as an argument is not the runner.
                        executed = _command_scripts(str(case.get("command") or ""))
                        check_rels = executed or [test_rel]
                        runnable: list[Path] = []
                        for rel in check_rels:
                            target = (self.root / rel).resolve()
                            try:
                                target.relative_to(self.root.resolve())
                            except ValueError:
                                self.add("P1", "TASK_E2E_TEST_ESCAPE", tid,
                                         f"case {cid} test_path escapes the package.",
                                         "Keep tests inside the package.")
                                continue
                            if not target.is_file():
                                self.add("P1", "TASK_E2E_TEST_MISSING", tid,
                                         f"case {cid} test file {rel} does not exist.",
                                         "Create the real test or fix the path.")
                                continue
                            runnable.append(target)
                        if (runnable and case.get("browser_project")
                                and str(case.get("technique") or "") in quality_rules.UI_CASE_TECHNIQUES):
                            # The declared test_path may be the packaged adapter
                            # a wrapper executes; its browser runner counts.
                            declared = (self.root / test_rel).resolve()
                            paths = list(runnable) + sorted(
                                {parent for target in runnable
                                 for parent in target.parent.glob("*.py")})
                            if declared.is_file() and declared not in paths:
                                paths.append(declared)
                            body = "\n".join(
                                p.read_text(encoding="utf-8", errors="replace")
                                for p in paths if p.is_file()).lower()
                            if not any(tok in body for tok in
                                       ("playwright", "puppeteer", "cypress",
                                        "selenium", "webdriver")):
                                self.add("P1", "TASK_E2E_BROWSER_TEST", tid,
                                         f"case {cid} declares browser_project but the executed "
                                         f"runner {check_rels[0]} contains no browser runner.",
                                         "Use a real browser test or remove the browser claim.")
            for jid in binding.get("journey_ids") or []:
                if str(jid) not in journeys:
                    self.add("P1", "TASK_E2E_UNKNOWN_JOURNEY", tid,
                             f"journey {jid!r} is not in journey_registry.", "Add the journey or remove the reference.")
        for issue in quality_rules.journey_binding_issues(plan, tasks):
            jid = issue.split(": ", 1)[-1]
            self.add("P1", "JOURNEY_NOT_EXECUTABLE", jid,
                     "Journey is declared but no Task or deployment stage runs it.",
                     "Bind it in e2e_binding.journey_ids or a stage journey list.")
        dep0 = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
        if (ui_tasks or str(dep0.get("applicability") or "").upper() == "REQUIRED") and not journeys:
            self.add("P1", "JOURNEY_REGISTRY_MISSING", "ONEPACK_PLAN.json",
                     "UI/deployable package has no journey_registry.", "Declare the stable journeys and their owners.")
        seen = set()
        for j in journeys.values():
            jid = str(j.get("journey_id"))
            if jid in seen:
                self.add("P1", "JOURNEY_DUPLICATE", jid, "Duplicate journey id.", "Keep one authoritative journey row.")
            seen.add(jid)
            priority = str(j.get("priority") or "").upper()
            focused = [str(x) for x in (j.get("focused_tasks") or [])]
            full = str(j.get("full_system_task") or "")
            independent = str(j.get("independent_task") or "")
            if priority == "P0" and not (focused or full or independent):
                self.add("P1", "JOURNEY_P0_NO_OWNER", jid,
                         "P0 journey has no focused/full/independent owner.", "Bind a real Task or demote with review.")
            if priority == "P0" and not (j.get("browsers") or []):
                ui_owned = any(quality_rules.is_ui_task(by_id.get(str(tid)) or {})
                               for tid in focused)
                self.add("P1" if ui_owned else "P2", "JOURNEY_BROWSER_MISSING", jid,
                         "P0 journey has no browser/device matrix.", "Declare the real host matrix.")
            if priority == "P0" and (j.get("browsers") or []):
                for tid in focused:
                    target = by_id.get(tid) or {}
                    if not quality_rules.is_ui_task(target):
                        continue
                    cases = quality_rules.binding_cases(target)
                    if not any(str(case.get("browser_project") or "").strip() for case in cases):
                        self.add("P1", "JOURNEY_BROWSER_UNBOUND", jid,
                                 f"focused UI Task {tid} has no case bound to the journey browser matrix.",
                                 "Bind a browser_project to the focused case or correct the journey owner.")
            for target_id in focused:
                target = by_id.get(target_id)
                if not target:
                    self.add("P1", "JOURNEY_UNKNOWN_TASK", jid, f"focused task {target_id} does not exist.", "Fix the owner.")
                elif str((target.get("e2e_binding") or {}).get("mode") or "").upper() != "REQUIRED_FOCUSED":
                    self.add("P1", "JOURNEY_FOCUSED_OWNER_NOT_BOUND", jid,
                             f"focused task {target_id} has no REQUIRED_FOCUSED binding.", "Bind the Task or remove it.")
            for label, target_id, valid in (("full_system_task", full, {"FULL_SYSTEM", "ENVIRONMENT_E2E"}),
                                            ("independent_task", independent, {"INDEPENDENT_RECHECK"})):
                if not target_id:
                    continue
                target = by_id.get(target_id)
                if not target:
                    self.add("P1", "JOURNEY_UNKNOWN_TASK", jid, f"{label} {target_id} does not exist.", "Fix the release Task.")
                elif str((target.get("e2e_binding") or {}).get("mode") or "").upper() not in valid:
                    self.add("P1", "JOURNEY_RELEASE_OWNER_NOT_BOUND", jid,
                             f"{label} {target_id} has no {sorted(valid)} binding.", "Bind the release Task.")
        self.checked.append("delivery-bindings")

    STAGE_CAPABILITIES = {
        "LOCAL_FRESH": {"CONFORMANCE", "ENGINEERING", "DEPLOYMENT"},
        "MIGRATION_RECOVERY": {"CONFORMANCE", "ENGINEERING", "RELIABILITY"},
        "STAGING_FULL": {"CONFORMANCE", "ENGINEERING", "E2E"},
        "RC_INDEPENDENT": {"CONFORMANCE", "ENGINEERING", "AUDIT"},
        "RELEASE": {"CONFORMANCE", "ENGINEERING", "RELEASE"},
        "PRODUCTION_SMOKE": {"CONFORMANCE", "ENGINEERING", "RELEASE"},
    }

    def check_data_policy(self):
        """Runtime data truth: no mock/demo fallback in the delivered product."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("data-policy")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("data-policy")
            return
        policy = plan.get("runtime_data_policy")
        if not isinstance(policy, dict) or not policy:
            self.add("P1", "DATA_POLICY_MISSING", "runtime_data_policy",
                     "Hardened package has no runtime data policy.",
                     "Declare REAL_ONLY/STATIC_CONTENT and forbid runtime mock/demo fallback.")
            self.checked.append("data-policy")
            return
        required = ["mode", "runtime_mock", "demo_fallback", "final_commit",
                    "test_fixtures", "seed_data", "external_unconfigured"]
        missing = [k for k in required if not policy.get(k)]
        if missing:
            self.add("P1", "DATA_POLICY_FIELD", "runtime_data_policy",
                     f"runtime_data_policy lacks {missing}.", "Fill the full data contract.")
        mode = str(policy.get("mode") or "").upper()
        if mode not in {"REAL_ONLY", "STATIC_CONTENT", "EXPLICIT_DEMO"}:
            self.add("P1", "DATA_POLICY_MODE", "runtime_data_policy",
                     f"mode={mode or 'MISSING'}.", "Use REAL_ONLY/STATIC_CONTENT/EXPLICIT_DEMO.")
        shape = str(plan.get("shape") or "").upper()
        if mode == "STATIC_CONTENT" and shape != "FRONTEND_STATIC":
            self.add("P1", "DATA_POLICY_STATIC_SHAPE", "runtime_data_policy",
                     f"STATIC_CONTENT is only valid for FRONTEND_STATIC, not {shape or 'UNKNOWN'}.",
                     "Use REAL_ONLY or declare the actual static shape.")
        if mode == "EXPLICIT_DEMO":
            self.add("P2", "DATA_POLICY_DEMO_MODE", "runtime_data_policy",
                     "Explicit demo mode is declared.", "Keep it a separate artifact; it cannot receive production GO.")
            if not policy.get("demo_artifact_path"):
                self.add("P1", "DATA_POLICY_DEMO_ARTIFACT", "runtime_data_policy",
                         "Explicit demo mode has no separate artifact path.", "Name the demo-only entrypoint/artifact.")
        if mode == "STATIC_CONTENT" and not policy.get("content_source"):
            self.add("P2", "DATA_POLICY_CONTENT_SOURCE", "runtime_data_policy",
                     "STATIC_CONTENT has no real/approved content source.", "Name the content source; do not use lorem or fake business records.")
        if str(policy.get("runtime_mock") or "").upper() != "FORBIDDEN":
            self.add("P1", "DATA_POLICY_RUNTIME_MOCK", "runtime_data_policy",
                     "runtime_mock is not FORBIDDEN.", "Remove runtime mock/demo fallback.")
        if str(policy.get("demo_fallback") or "").upper() != "FORBIDDEN":
            self.add("P1", "DATA_POLICY_DEMO_FALLBACK", "runtime_data_policy",
                     "demo_fallback is not FORBIDDEN.", "Fail closed; do not fall back to demo records.")
        if str(policy.get("external_unconfigured") or "").upper() != "FAIL_CLOSED":
            self.add("P1", "DATA_POLICY_EXTERNAL_BEHAVIOR", "runtime_data_policy",
                     "external_unconfigured is not FAIL_CLOSED.", "Return a typed configuration error, never fake success.")
        if str(policy.get("test_fixtures") or "").upper() != "TESTS_ONLY_ISOLATED":
            self.add("P1", "DATA_POLICY_TEST_FIXTURES", "runtime_data_policy",
                     "test_fixtures is not TESTS_ONLY_ISOLATED.", "Keep fixtures in tests/isolated schema; never load them at runtime.")
        if str(policy.get("seed_data") or "").upper() not in {"REFERENCE_ONLY", "NONE"}:
            self.add("P1", "DATA_POLICY_SEED", "runtime_data_policy",
                     "seed_data is not REFERENCE_ONLY/NONE.", "Do not ship demo users/orders/transactions.")
        if str(policy.get("final_commit") or "").upper() != "NO_DEMO_RECORDS":
            self.add("P1", "DATA_POLICY_FINAL_COMMIT", "runtime_data_policy",
                     "final_commit is not NO_DEMO_RECORDS.", "Remove demo records from the deliverable.")
        self.checked.append("data-policy")

    def check_provider_contract(self, tasks):
        """External providers: real client, optional credentials, fail-closed."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("provider-contract")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("provider-contract")
            return
        dep = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
        raw = plan.get("provider_contract") if isinstance(plan.get("provider_contract"), list) and plan.get("provider_contract") else (dep.get("providers") or [])
        providers = [p for p in raw if isinstance(p, dict)]
        referenced = {str(pid) for t in tasks for pid in (t.get("provider_ids") or [])}
        contract_ids = {str(p.get("provider_id") or p.get("id")) for p in providers
                        if p.get("provider_id") or p.get("id")}
        for pid in sorted(referenced - contract_ids):
            self.add("P1", "PROVIDER_CONTRACT_MISSING", pid,
                     "Task references a provider but no provider contract exists.",
                     "Declare the provider, or remove the reference.")
        model_providers = load(self.root / "MODEL/providers.json", {}) or {}
        for provider in model_providers.get("providers") or []:
            if not isinstance(provider, dict):
                continue
            pid = str(provider.get("provider_id") or "")
            disabled = (provider.get("enabled") is False
                        or str(provider.get("client_status") or "").upper() == "DISABLED_BY_DESIGN")
            if not pid:
                continue
            if disabled:
                if provider.get("real_client") is True and not str(
                        provider.get("disabled_reason") or "").strip():
                    self.add("P2", "MODEL_PROVIDER_DISABLED_NO_REASON", pid,
                             "MODEL provider is disabled without a reason.",
                             "Record disabled_reason or remove the provider from the reviewed model.")
                continue
            if pid not in contract_ids:
                self.add("P1", "MODEL_PROVIDER_UNCONTRACTED", pid,
                         "MODEL provider has no provider_contract entry.",
                         "Declare its real client, credentials, fail-closed behavior and probe.")
        if not providers:
            self.checked.append("provider-contract")
            return
        if plan.get("provider_negatives_required") is True:
            acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
            gate_by = {str(g.get("gate_id") or g.get("acceptance_id")): g
                       for g in (acc.get("gates") or []) if isinstance(g, dict)}
            for provider in providers:
                pid = str(provider.get("provider_id") or provider.get("id") or "")
                if provider.get("enabled") is False:
                    continue
                neg = [str(x) for x in (provider.get("negative_case_ids") or []) if str(x)]
                if not neg:
                    self.add("P1", "PROVIDER_NEGATIVE_MISSING", pid,
                             "Enabled provider has no unconfigured-credentials negative.",
                             "Bind a gate that proves missing credentials fail closed.")
                    continue
                for cid in neg:
                    gate = gate_by.get(cid)
                    if not gate:
                        self.add("P1", "PROVIDER_NEGATIVE_UNKNOWN", f"{pid}:{cid}",
                                 "Provider negative case is not an acceptance gate.",
                                 "Bind an existing gate owned by the provider Task.")
                        continue
                    gate_task = str(gate.get("task_id") or
                                    ((gate.get("task_ids") or [""])[0]))
                    if gate_task != str(provider.get("implementation_task_id") or ""):
                        self.add("P1", "PROVIDER_NEGATIVE_OWNER", f"{pid}:{cid}",
                                 "Provider negative case is not owned by the implementation Task.",
                                 "Use the provider's implementation Task gate.")
                    oracle = str(gate.get("oracle") or "").lower()
                    if not any(word in oracle for word in ("unconfigured", "missing credential",
                                                            "absent credential", "not configured",
                                                            "fail closed", "failed closed")):
                        self.add("P1", "PROVIDER_NEGATIVE_NOT_UNCONFIGURED", f"{pid}:{cid}",
                                 "Provider negative oracle does not prove missing credentials.",
                                 "Assert fail-closed behavior when credentials are absent.")
        dep_providers = dep.get("providers") if isinstance(dep.get("providers"), list) else []
        top_providers = plan.get("provider_contract") if isinstance(plan.get("provider_contract"), list) else []
        top_ids = {str(x.get("provider_id") or x.get("id") or "") for x in top_providers if isinstance(x, dict)}
        dep_ids = {str(x.get("provider_id") or x.get("id") or "") for x in dep_providers if isinstance(x, dict)}
        if top_ids and dep_ids and top_ids != dep_ids:
            self.add("P1", "PROVIDER_CONTRACT_CONFLICT", "provider_contract",
                     "Top-level provider_contract and deployment_contract.providers disagree.",
                     "Keep one authoritative provider source; do not declare different provider sets.")
        elif top_ids and dep_ids:
            dep_by_id = {str(x.get("provider_id") or x.get("id") or ""): x for x in dep_providers if isinstance(x, dict)}
            for top in top_providers:
                pid = str(top.get("provider_id") or top.get("id") or "")
                dep_row = dep_by_id.get(pid)
                if not dep_row:
                    continue
                for key in ("client_status", "credential_source", "configuration_status",
                            "production_mode", "runtime_fallback", "mock_in_runtime"):
                    if top.get(key) is not None and dep_row.get(key) is not None and top.get(key) != dep_row.get(key):
                        self.add("P1", "PROVIDER_CONTRACT_CONFLICT", pid,
                                 f"provider field {key} differs between top-level and deployment contracts.",
                                 "Keep one authoritative provider contract; do not split state.")
                        break
        ledger = load(self.root / "EXECUTION/PROVIDER_CONTRACT.json", {}) or {}
        if not ledger:
            self.add("P1", "PROVIDER_LEDGER_MISSING", "EXECUTION/PROVIDER_CONTRACT.json",
                     "Provider contract ledger is missing.", "Regenerate the package.")
        elif str(ledger.get("mock_in_runtime") or "").upper() not in {"", "FORBIDDEN"}:
            self.add("P1", "PROVIDER_LEDGER_MOCK_ALLOWED", "EXECUTION/PROVIDER_CONTRACT.json",
                     "Provider ledger permits runtime mock.", "Set mock_in_runtime=FORBIDDEN.")
        ledger_ids = {str(p.get("provider_id")) for p in (ledger.get("providers") or []) if isinstance(p, dict)}
        task_by = {t["task_id"]: t for t in tasks}
        allowed_client = {"REAL_CLIENT_IMPLEMENTED", "IMPLEMENTATION_PLANNED",
                          "NOT_IMPLEMENTED", "DISABLED_BY_DESIGN"}
        allowed_dev = {"REAL_CLIENT", "REAL_CLIENT_IMPLEMENTED"}
        allowed_cred = {"USER_PROVIDED", "HOST_ENV", "ABSENT", "UNKNOWN"}
        allowed_prod = {"NOT_CONFIGURED", "CONFIG_READY_LIVE_NOT_VERIFIED", "TESTED_SIMULATED",
                        "LIVE_VERIFIED", "FAILED", "DISABLED"}
        for p in providers:
            pid = str(p.get("provider_id") or p.get("id") or "")
            if not pid:
                self.add("P1", "PROVIDER_ID_MISSING", "provider_contract", "Provider has no id.", "Name the provider.")
                continue
            client = str(p.get("client_status") or "").upper()
            dev = str(p.get("development_mode") or "").upper()
            cred = str(p.get("credential_source") or "").upper()
            config = str(p.get("configuration_status") or "").upper()
            prod = str(p.get("production_mode") or "").upper()
            fallback = str(p.get("runtime_fallback") or "").upper()
            mock_runtime = p.get("mock_in_runtime")
            if client not in allowed_client:
                self.add("P1", "PROVIDER_CLIENT_STATUS", pid,
                         f"client_status={client or 'MISSING'}.", "Declare REAL_CLIENT_IMPLEMENTED/NOT_IMPLEMENTED/DISABLED_BY_DESIGN.")
            if client in {"NOT_IMPLEMENTED", "IMPLEMENTATION_PLANNED"}:
                if prod in {"LIVE_VERIFIED", "CONFIG_READY_LIVE_NOT_VERIFIED"}:
                    self.add("P1", "PROVIDER_CLIENT_NOT_IMPLEMENTED", pid,
                             "Provider claims a live/ready mode but its real client is not implemented.",
                             "Implement the real adapter before claiming live, or mark NOT_CONFIGURED/DISABLED.")
                elif not p.get("contract_test") and not p.get("implementation_task_id") and not p.get("task_ids"):
                    self.add("P1", "PROVIDER_IMPLEMENTATION_OBLIGATION", pid,
                             "Provider implementation has no task/contract test obligation.",
                             "Bind implementation_task_id/contract_test; package may be prepared, but the obligation must be real.")
            if (client == "DISABLED_BY_DESIGN" or prod == "DISABLED") and not p.get("disabled_reason"):
                self.add("P2", "PROVIDER_DISABLED_REASON", pid,
                         "Disabled provider has no factual reason.", "Record why this capability is not enabled.")
            if dev not in allowed_dev:
                self.add("P1", "PROVIDER_DEV_MODE_NOT_REAL", pid,
                         f"development_mode={dev or 'MISSING'}.", "Use REAL_CLIENT; simulation belongs only to tests.")
            if cred not in allowed_cred:
                self.add("P1", "PROVIDER_CREDENTIAL_SOURCE", pid,
                         f"credential_source={cred or 'MISSING'}.", "Declare USER_PROVIDED/HOST_ENV/ABSENT/UNKNOWN.")
            if config not in {"CONFIGURED", "NOT_CONFIGURED"}:
                self.add("P1", "PROVIDER_CONFIG_STATUS", pid,
                         f"configuration_status={config or 'MISSING'}.", "Declare CONFIGURED/NOT_CONFIGURED.")
            if prod not in allowed_prod:
                self.add("P1", "PROVIDER_PRODUCTION_MODE", pid,
                         f"production_mode={prod or 'MISSING'}.", "Use the spec provider states.")
            if fallback != "FAIL_CLOSED":
                self.add("P1", "PROVIDER_FALLBACK_NOT_FAIL_CLOSED", pid,
                         f"runtime_fallback={fallback or 'MISSING'}.", "Fail closed when credentials/configuration are absent.")
            if mock_runtime is not False:
                self.add("P1", "PROVIDER_RUNTIME_MOCK", pid,
                         "mock_in_runtime is not false.", "Remove runtime mock; use test-only doubles.")
            if cred == "ABSENT" and config == "CONFIGURED":
                self.add("P1", "PROVIDER_ABSENT_BUT_CONFIGURED", pid,
                         "Credentials are absent but configuration is CONFIGURED.", "Fix the declaration.")
            if cred == "ABSENT" and prod == "LIVE_VERIFIED":
                self.add("P1", "PROVIDER_ABSENT_BUT_LIVE", pid,
                         "Credentials are absent but production_mode is LIVE_VERIFIED.", "Provide a real probe/receipt or mark NOT_CONFIGURED.")
            if client == "DISABLED_BY_DESIGN" and prod != "DISABLED":
                self.add("P1", "PROVIDER_DISABLED_LIVE_CONFLICT", pid,
                         "Client is DISABLED_BY_DESIGN but production_mode is not DISABLED.",
                         "Use DISABLED consistently, or implement the real client before claiming LIVE.")
            if prod == "LIVE_VERIFIED":
                if cred not in {"USER_PROVIDED", "HOST_ENV"}:
                    self.add("P1", "PROVIDER_LIVE_CREDENTIAL_UNKNOWN", pid,
                             "LIVE_VERIFIED requires a known USER_PROVIDED/HOST_ENV credential source.",
                             "Declare the real credential source.")
                if config != "CONFIGURED":
                    self.add("P1", "PROVIDER_LIVE_NOT_CONFIGURED", pid,
                             "LIVE_VERIFIED requires configuration_status=CONFIGURED.", "Configure and probe the provider.")
                if client != "REAL_CLIENT_IMPLEMENTED":
                    self.add("P1", "PROVIDER_LIVE_CLIENT_NOT_READY", pid,
                             "LIVE_VERIFIED requires REAL_CLIENT_IMPLEMENTED.", "Implement the real client before LIVE.")
                if not p.get("probe"):
                    self.add("P1", "PROVIDER_LIVE_WITHOUT_PROBE", pid,
                             "LIVE_VERIFIED provider has no probe contract.", "Add the real readback/probe.")
                if not p.get("probe_receipt"):
                    self.add("P1", "PROVIDER_PROBE_RECEIPT_MISSING", pid,
                             "LIVE_VERIFIED provider has no probe_receipt slot.", "Attach the official readback/callback evidence slot.")
                elif not self.probe_receipt_ok(p.get("probe_receipt")):
                    self.add("P1", "PROVIDER_PROBE_RECEIPT_REF", pid,
                             "probe_receipt is not a successful real readback/receipt.",
                             "Attach a real PASS/SUCCESS provider receipt or host readback.")
            if client == "REAL_CLIENT_IMPLEMENTED" and not p.get("contract_test"):
                self.add("P2", "PROVIDER_NO_CONTRACT_TEST", pid,
                         "Real client has no contract test slot.", "Bind a test-only contract test.")
            for tid in (p.get("task_ids") or []):
                if str(tid) not in task_by:
                    self.add("P2", "PROVIDER_UNKNOWN_TASK", pid,
                             f"Provider references unknown Task {tid}.", "Fix the provider/task binding.")
            if ledger and pid not in ledger_ids:
                self.add("P2", "PROVIDER_LEDGER_ROW_MISSING", pid,
                         "Provider is absent from the generated ledger.", "Regenerate the provider ledger.")
        for t in tasks:
            for pid in (t.get("provider_ids") or []):
                if str(pid) not in {str(p.get("provider_id") or p.get("id")) for p in providers}:
                    self.add("P1", "TASK_UNKNOWN_PROVIDER", t["task_id"],
                             f"Task declares unknown provider {pid}.", "Declare the provider or remove the reference.")
        self.checked.append("provider-contract")

    def check_derived_contracts(self):
        """Derived contract views must not drift from the effective plan."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("derived-contracts")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("derived-contracts")
            return
        for rel in ("EXECUTION/STARTS.json", "EXECUTION/TASKS.json", "EXECUTION/COVERAGE.json",
                    "EXECUTION/ACCEPTANCE.json", "EXECUTION/TEST_OWNERSHIP.json",
                    "EXECUTION/JOURNEYS.json", "EXECUTION/DELIVERY_HANDOFFS.json",
                    "EXECUTION/SHAPE.json", "EXECUTION/DEPLOYMENT_CONTRACT.json",
                    "EXECUTION/DEPLOYMENT_INVENTORY.json", "EXECUTION/DEPLOYMENT_REVIEWS.json"):
            if not (self.root / rel).is_file():
                self.add("P1", "PACKAGE_VIEW_MISSING", rel,
                         "Generated package view is missing.", "Regenerate the package through build_onepack.")
        checks = [
            ("EXECUTION/UX_CONTRACT.json", "ux_design_contract",
             {"schema_version", "status"}, "UX_CONTRACT_DRIFT"),
            ("EXECUTION/UI_CONSTRUCTION_POLICY.json", "ui_construction_policy",
             {"schema_version", "status"}, "UI_POLICY_DRIFT"),
            ("EXECUTION/DATA_POLICY.json", "runtime_data_policy",
             {"schema_version", "status"}, "DATA_POLICY_DRIFT"),
            ("EXECUTION/CAPABILITY_CONTRACT.json", "capability_contract",
             {"schema_version", "status"}, "CAPABILITY_CONTRACT_DRIFT"),
        ]
        for rel, key, strip, code in checks:
            path = self.root / rel
            if not path.is_file():
                self.add("P1", code + "_MISSING", rel,
                         "Derived contract is missing while its effective-plan source exists.",
                         "Regenerate through build_onepack; do not delete contract views.")
                continue
            doc = load(path, {}) or {}
            actual = {k: v for k, v in doc.items() if k not in strip}
            expected = plan.get(key)
            expected = expected if isinstance(expected, dict) else {}
            if actual != expected:
                self.add("P1", code, rel,
                         f"{rel} differs from effective-plan.{key}.",
                         "Regenerate through build_onepack; do not edit derived contracts.")
        ledger = load(self.root / "EXECUTION/PROVIDER_CONTRACT.json", {}) or {}
        if ledger:
            if list(ledger.get("providers") or []) != list(plan.get("provider_contract") or []):
                self.add("P1", "PROVIDER_LEDGER_DRIFT", "EXECUTION/PROVIDER_CONTRACT.json",
                         "Provider ledger differs from effective-plan.provider_contract.", "Regenerate the provider ledger.")
        self.checked.append("derived-contracts")

    def check_deployment_contract(self, starts, tasks):
        """Shape-specific Fresh/Staging/RC/Production contract (v4.0)."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("deployment-contract")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("deployment-contract")
            return
        dep = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
        if not dep:
            self.add("P1", "DEPLOYMENT_CONTRACT_MISSING", "ONEPACK_PLAN.json",
                     "Hardened package has no deployment_contract.", "Declare shape/applicability/stages/inventory/release.")
            self.checked.append("deployment-contract")
            return
        applicability = str(dep.get("applicability") or "").upper()
        if applicability not in {"REQUIRED", "CONDITIONAL", "NOT_APPLICABLE"}:
            self.add("P1", "DEPLOYMENT_APPLICABILITY", "deployment_contract",
                     f"applicability={applicability or 'MISSING'}.", "Use REQUIRED/CONDITIONAL/NOT_APPLICABLE.")
        if applicability == "NOT_APPLICABLE":
            shape = str(plan.get("shape") or "").upper()
            approval = dep.get("na_approval") if isinstance(dep.get("na_approval"), dict) else {}
            builder = str(plan.get("builder_context") or "").strip().casefold()
            reviewer = str(approval.get("reviewer") or "").strip()
            ui_tasks = [t for t in tasks if (quality_rules.is_ui_task(t)
                                             or t.get("page_ids") or t.get("route_ids"))]
            journeys = [j for j in (plan.get("journey_registry") or []) if isinstance(j, dict)]
            obligations = [o for o in (plan.get("production_obligations") or [])
                           if isinstance(o, dict)]
            providers = plan.get("provider_contract") if isinstance(plan.get("provider_contract"), list) else (dep.get("providers") or [])
            core_providers = [p for p in providers if isinstance(p, dict)
                              and p.get("core") is not False
                              and str(p.get("client_status") or "").upper() != "DISABLED_BY_DESIGN"]
            deployable = bool(ui_tasks or journeys or obligations or core_providers)
            approved = bool(reviewer and approval.get("reason") and approval.get("evidence"))
            if approved and builder and reviewer.casefold() == builder:
                approved = False
                self.add("P1", "DEPLOYMENT_NA_SELF_APPROVED", "deployment_contract",
                         "Deployment N/A approval is by the builder.",
                         "Use an independent release reviewer.")
            if approved and deployable and not self._evidence_ref_resolves(
                    str(approval.get("evidence") or "")):
                approved = False
                self.add("P1", "DEPLOYMENT_NA_EVIDENCE_UNRESOLVED", "deployment_contract",
                         f"Na approval evidence {approval.get('evidence')!r} is not a real file/evidence record.",
                         "Attach the surface/inventory evidence proving no deployable target exists.")
            if shape in {"FULLSTACK_WEB", "UNKNOWN", ""} and not approved:
                self.add("P1", "DEPLOYMENT_NA_FULLSTACK", "deployment_contract",
                         f"{shape or 'UNKNOWN'} shape with deployment N/A lacks an approved exception.",
                         "Declare deployment or record na_approval reviewer/reason/evidence.")
            if deployable and not approved:
                self.add("P1", "DEPLOYMENT_NA_UNDER_DEPLOYABLE_SURFACE", "deployment_contract",
                         f"Deployment is N/A although the package has {len(ui_tasks)} UI Task(s), "
                         f"{len(journeys)} journey(s), {len(obligations)} production obligation(s) "
                         f"and {len(core_providers)} core Provider(s).",
                         "Declare deployment REQUIRED or record na_approval reviewer/reason/evidence "
                         "with the absence evidence for every surface.")
            if not dep.get("reason"):
                self.add("P1", "DEPLOYMENT_NA_REASON", "deployment_contract",
                         "N/A deployment has no factual reason.", "Record why this shape has no deployable surface.")
            elif not dep.get("absence_evidence"):
                self.add("P2", "DEPLOYMENT_NA_EVIDENCE", "deployment_contract",
                         "N/A deployment has a reason but no absence evidence.",
                         "Attach the surface/inventory evidence proving no deployable target exists.")
            if any(str(g.get("gate_id")) in {"G-STAGING", "G-RC", "G-RELEASE", "G-PROD"} for g in plan.get("system_gates") or []):
                self.add("P1", "DEPLOYMENT_NA_WITH_RELEASE_GATES", "deployment_contract",
                         "N/A deployment still declares staging/RC/production gates.",
                         "Remove the gates or change applicability with real evidence.")
            self.check_production_obligations(plan, tasks)
            self.checked.append("deployment-contract")
            return
        if applicability == "CONDITIONAL":
            if not dep.get("trigger") or not dep.get("reason"):
                self.add("P1", "DEPLOYMENT_CONDITIONAL_TRIGGER", "deployment_contract",
                         "Conditional deployment has no trigger/reason.", "Record when it becomes REQUIRED.")
            self.check_production_obligations(plan, tasks)
            self.checked.append("deployment-contract")
            return
        required_stages = [str(x).upper() for x in (dep.get("required_stages") or []) if str(x)]
        if not required_stages:
            self.add("P1", "DEPLOYMENT_REQUIRED_STAGES_MISSING", "deployment_contract",
                     "No required_stages declared.", "Declare the project's actual stage set; the skill must not fix six stages.")
            required_stages = []
        shape = str(plan.get("shape") or "").upper()
        ui_tasks = [t for t in tasks if quality_rules.is_ui_task(t)]
        journeys = [j for j in (plan.get("journey_registry") or []) if isinstance(j, dict)]
        providers = plan.get("provider_contract") if isinstance(
            plan.get("provider_contract"), list) else []
        deployable = bool(ui_tasks or journeys or providers)
        if shape == "FULLSTACK_WEB" and deployable:
            ladder = {"LOCAL_FRESH", "STAGING_FULL", "RC_INDEPENDENT",
                      "RELEASE", "PRODUCTION_SMOKE"}
            missing_ladder = sorted(ladder - set(required_stages))
            if missing_ladder:
                self.add("P1", "DEPLOYMENT_STAGE_LADDER", "deployment_contract",
                         f"FULLSTACK_WEB deployment omits required stages {missing_ladder}.",
                         "Declare the full LOCAL_FRESH → STAGING_FULL → RC_INDEPENDENT → RELEASE → PRODUCTION_SMOKE ladder.")
        stages = [s for s in (dep.get("stages") or []) if isinstance(s, dict)]
        stage_by = {str(s.get("stage_id") or s.get("id") or "").upper(): s for s in stages}
        gate_by = {str(g.get("gate_id")): g for g in (plan.get("system_gates") or []) if isinstance(g, dict)}
        task_by = {t["task_id"]: t for t in tasks}
        stage_gate = {"LOCAL_FRESH": "G-LOCAL-FRESH", "MIGRATION_RECOVERY": "G-MIGRATION-RECOVERY",
                      "STAGING_FULL": "G-STAGING", "RC_INDEPENDENT": "G-RC",
                      "RELEASE": "G-RELEASE", "PRODUCTION_SMOKE": "G-PROD"}
        stage_layer = {"LOCAL_FRESH": "LOCAL_FRESH", "MIGRATION_RECOVERY": "MIGRATION_RECOVERY",
                       "STAGING_FULL": "STAGING_FULL", "RC_INDEPENDENT": "RC_INDEPENDENT",
                       "RELEASE": "RC_INDEPENDENT", "PRODUCTION_SMOKE": "PRODUCTION_SMOKE"}
        for sid in required_stages:
            stage = stage_by.get(sid)
            if not stage:
                self.add("P1", "DEPLOYMENT_STAGE_MISSING", sid,
                         f"Required deployment stage {sid} is missing.", "Declare the stage Task/command/evidence.")
                continue
            gid = str(stage.get("gate_id") or stage_gate.get(sid) or "")
            gate = gate_by.get(gid)
            if not gid or not gate:
                self.add("P1", "DEPLOYMENT_STAGE_GATE_MISSING", sid,
                         f"stage {sid} has no system gate.", "Bind the stage to a materialized system gate.")
                continue
            if str(gate.get("layer") or "").upper() != stage_layer.get(sid):
                self.add("P1", "DEPLOYMENT_STAGE_LAYER", sid,
                         f"gate {gid} layer={gate.get('layer')!r}, expected {stage_layer.get(sid)}.", "Fix the E2E identity.")
            if not gate.get("command") or not gate.get("oracle"):
                self.add("P1", "DEPLOYMENT_STAGE_NO_COMMAND", sid,
                         f"gate {gid} has no command/oracle.", "Bind a real command and postcondition.")
            if not (gate.get("required_stage_tests") or gate.get("test_paths")):
                self.add("P1", "DEPLOYMENT_STAGE_NO_TESTS", sid,
                         f"gate {gid} has no stage tests.", "Name the real install/deploy/smoke tests.")
            required_roles = [str(x) for x in (gate.get("review_roles") or stage.get("review_roles") or [])]
            if not required_roles:
                self.add("P1", "DEPLOYMENT_STAGE_REVIEW_ROLES", sid,
                         f"stage {sid} has no project-declared reviewer roles.",
                         "Declare project-local roles; names are not fixed by the skill.")
            caps = {str(x).upper() for x in (gate.get("review_capabilities") or stage.get("review_capabilities") or [])}
            expected_caps = self.STAGE_CAPABILITIES.get(sid, set())
            missing_caps = sorted(expected_caps - caps)
            if expected_caps and missing_caps:
                self.add("P1", "DEPLOYMENT_STAGE_REVIEW_CAPABILITIES", sid,
                         f"stage {sid} lacks reviewer capabilities {missing_caps}.",
                         "Declare conformance/engineering plus the stage-specific capability (E2E/AUDIT/RELEASE/...).")
            sys_task = task_by.get(f"SYS-{gid}")
            if not sys_task:
                self.add("P1", "DEPLOYMENT_STAGE_NO_TASK", sid,
                         f"gate {gid} has no SYSTEM Task.", "Generate one Task per deployment stage.")
            else:
                if str(sys_task.get("acceptance_layer") or "").upper() != stage_layer.get(sid):
                    self.add("P1", "DEPLOYMENT_STAGE_TASK_LAYER", sid,
                             f"SYSTEM Task {sys_task['task_id']} layer mismatch.", "Keep the stage identity.")
                task_roles = [str(x) for x in (sys_task.get("review_roles") or [])]
                if required_roles and not set(required_roles) <= set(task_roles):
                    self.add("P1", "DEPLOYMENT_STAGE_TASK_REVIEW_ROLES", sid,
                             f"SYSTEM Task {sys_task['task_id']} lacks {sorted(set(required_roles) - set(task_roles))}.",
                             "Bind the stage reviewer roles to the SYSTEM Task.")
        stage_required = {
            "STAGING_FULL": [("browser_projects", "list"), ("journey_ids", "list"),
                             ("clean_seed", "true"), ("first_run", "true")],
            "RC_INDEPENDENT": [("fresh_seed", "true"), ("critical_journey_ids", "list")],
            "RELEASE": [("authorization_required", "true"), ("artifact_digest_required", "true")],
            "PRODUCTION_SMOKE": [("smoke_registry", "list"), ("read_only", "true")],
        }
        for sid, rules in stage_required.items():
            stage = stage_by.get(sid)
            if not stage:
                continue
            for key, kind in rules:
                value = stage.get(key)
                ok = (isinstance(value, list) and bool(value)) if kind == "list" else value is True
                if not ok:
                    self.add("P1", "DEPLOYMENT_STAGE_SEMANTICS", sid,
                             f"stage {sid} missing {key} ({kind}).",
                             "Declare the positive stage behavior, not only a gate name.")
        # Release-grade stages must run every P0 journey, not a friendly subset.
        p0_journeys = [str(j.get("journey_id")) for j in (plan.get("journey_registry") or [])
                       if isinstance(j, dict) and str(j.get("priority") or "").upper() == "P0"
                       and str(j.get("journey_id") or "")]
        for sid, key, code in (
                ("STAGING_FULL", "journey_ids", "STAGING_P0_JOURNEY_UNCOVERED"),
                ("RC_INDEPENDENT", "critical_journey_ids", "RC_P0_JOURNEY_UNCOVERED")):
            stage = stage_by.get(sid)
            if sid not in required_stages or not stage or not p0_journeys:
                continue
            missing = quality_rules.journey_coverage_issues(stage, p0_journeys, key)
            if missing:
                self.add("P1", code, sid,
                         f"stage {sid} does not run P0 journeys {missing[:8]}.",
                         "Add them to the stage list or approve journey_exceptions "
                         "with reviewer/reason/evidence.")
        artifact = dep.get("artifact") if isinstance(dep.get("artifact"), dict) else {}
        required_digests = [str(x) for x in (artifact.get("required_digests") or [])]
        for key in ("lockfile", "package", "schema", "migration_manifest", "sbom", "provenance"):
            if key not in required_digests:
                self.add("P2", "DEPLOYMENT_ARTIFACT_DIGEST_MISSING", key,
                         f"artifact.required_digests lacks {key}.", "Record the release identity bundle.")
        production_required = bool(set(required_stages) & {
            "STAGING_FULL", "RC_INDEPENDENT", "RELEASE", "PRODUCTION_SMOKE"})
        release = dep.get("release") if isinstance(dep.get("release"), dict) else {}
        if production_required:
            for key in ("authorization_required", "independent_rc", "same_artifact"):
                if release.get(key) is not True:
                    self.add("P1", "DEPLOYMENT_RELEASE_FIELD", key,
                             f"deployment_contract.release.{key} is not true.", "Require the real release control.")
            if not release.get("smoke_registry"):
                self.add("P1", "DEPLOYMENT_SMOKE_REGISTRY", "deployment_contract",
                         "No production smoke registry.", "Declare non-destructive smoke cases.")
        else:
            local = stage_by.get("LOCAL_FRESH")
            if not local or not str(local.get("command") or "").strip():
                self.add("P1", "DEPLOYMENT_LOCAL_FRESH_MISSING", "deployment_contract",
                         "Local-only deployment has no LOCAL_FRESH stage command.",
                         "Declare a real local install/run/test command.")
        if not release.get("record_path"):
            self.add("P2", "DEPLOYMENT_RELEASE_RECORD", "deployment_contract",
                     "No release record path.", "Declare the positive GO record path.")
        inventory = dep.get("inventory") if isinstance(dep.get("inventory"), dict) else {}
        if not inventory.get("path") or not inventory.get("required_fields"):
            self.add("P1", "DEPLOYMENT_INVENTORY_CONTRACT", "deployment_contract",
                     "No deployment inventory contract.", "Declare the runtime inventory path/fields.")
        else:
            inv_path = self.root / str(inventory["path"])
            inv = load(inv_path, {}) or {}
            if not inv:
                self.add("P1", "DEPLOYMENT_INVENTORY_MISSING", str(inventory["path"]),
                         "Inventory slot is missing.", "Generate the package slot; export it from deployed runtime later.")
            elif inv.get("origin") == "deployed_runtime":
                missing = [k for k in ("source_sha", "artifact_digest", "environment_id", "core")
                           if not inv.get(k)]
                if missing:
                    self.add("P1", "DEPLOYMENT_INVENTORY_INCOMPLETE", str(inventory["path"]),
                             f"Inventory lacks {missing}.", "Export the real runtime inventory.")
        post = dep.get("post_release") if isinstance(dep.get("post_release"), dict) else {}
        if post.get("required") is True and not post.get("checks"):
            self.add("P1", "POST_RELEASE_CHECKS_MISSING", "deployment_contract",
                     "post_release.required but no checks.", "Declare the observation/rollback checks.")
        if str(plan.get("shape") or "").upper() in {"", "UNKNOWN"}:
            self.add("P1", "SHAPE_MISSING", "ONEPACK_PLAN.json",
                     "Hardened deployable package has no shape.", "Declare FULLSTACK_WEB/BACKEND_API_SDK_LIB_CLI/...")
        self.check_production_obligations(plan, tasks)
        self.checked.append("deployment-contract")

    def check_production_obligations(self, plan: dict, tasks: list[dict]) -> None:
        """Production MUSTs are checked independent of deployment applicability.

        A package cannot escape them by declaring deployment/release N/A; each
        obligation must bind to the declared production gate and that gate must
        be a real system gate.
        """
        obligations = [o for o in (plan.get("production_obligations") or [])
                       if isinstance(o, dict)]
        if not obligations:
            return
        rc = plan.get("release_contract") if isinstance(plan.get("release_contract"), dict) else {}
        gate_id = str(rc.get("production_gate") or "")
        gates = {str(g.get("gate_id")): g for g in (plan.get("system_gates") or [])
                 if isinstance(g, dict)}
        if not gate_id:
            self.add("P1", "PRODUCTION_OBLIGATION_UNBOUND", "release_contract",
                     "Production obligations exist but no production gate is bound.",
                     "Bind the production gate and its generated Task to the release contract.")
            return
        gate = gates.get(gate_id)
        if not gate:
            self.add("P1", "SEMANTIC_RELEASE_GATE_UNKNOWN", gate_id,
                     "production_gate is not in system_gates.",
                     "Bind a real production gate.")
            return
        task_by_id = {str(t.get("task_id")) for t in tasks}
        if f"SYS-{gate_id}" not in task_by_id:
            self.add("P1", "PRODUCTION_GATE_TASK_MISSING", gate_id,
                     "production gate has no SYSTEM Task.", "Generate the stage Task.")
        bound = {str(x) for x in (gate.get("source_requirements") or [])}
        for obligation in obligations:
            sid = str(obligation.get("statement_id") or "")
            if sid and sid not in bound:
                self.add("P1", "SEMANTIC_PRODUCTION_OBLIGATION_UNBOUND", sid,
                         "production MUST is not bound to the production gate.",
                         "Add it to the production gate source_requirements.")

    def artifact_ref_ok(self, value) -> bool:
        if isinstance(value, dict):
            value = value.get("path") or value.get("artifact")
        if not isinstance(value, str) or not value.strip():
            return False
        if value.startswith(("http://", "https://")):
            return True
        return (self.root / value).exists()

    def runtime_evidence_ok(self, value) -> bool:
        """Evidence must be a run/receipt tied to a Task/candidate, not an install log."""
        def ok(doc) -> bool:
            outcome = str(doc.get("result") or doc.get("status") or "").upper() if isinstance(doc, dict) else ""
            return bool(isinstance(doc, dict) and doc.get("run_id")
                        and outcome in {"PASS", "SUCCESS", "OK", "VERIFIED", "LIVE_VERIFIED"}
                        and (doc.get("task_id") or doc.get("case_id"))
                        and (doc.get("candidate_tree") or doc.get("artifact_digest") or doc.get("host_call_ref")))
        if isinstance(value, dict):
            return ok(value)
        if isinstance(value, str) and value.strip():
            if value.startswith(("http://", "https://")):
                return False
            path = self.root / value
            if not path.is_file():
                return False
            try:
                return ok(json.loads(path.read_text(encoding="utf-8")))
            except Exception:
                return False
        return False

    def probe_receipt_ok(self, value) -> bool:
        if isinstance(value, dict):
            doc = value
        elif isinstance(value, str) and value.strip() and not value.startswith(("http://", "https://")):
            path = self.root / value
            if not path.is_file():
                return False
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return False
        else:
            return False
        outcome = str(doc.get("result") or doc.get("status") or "").upper()
        return bool(outcome in {"PASS", "SUCCESS", "OK", "VERIFIED", "LIVE_VERIFIED"}
                    and (doc.get("provider") or doc.get("provider_id") or doc.get("run_id")))

    def check_capability_contract(self, tasks):
        """Spec 02: host capability and professional-resource adoption chain."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("capability-contract")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("capability-contract")
            return
        cap = plan.get("capability_contract") if isinstance(plan.get("capability_contract"), dict) else {}
        if not cap:
            self.add("P2", "CAPABILITY_CONTRACT_MISSING", "ONEPACK_PLAN.json",
                     "No capability_contract (host capabilities/adoption/provenance).",
                     "Declare host capabilities and professional-resource adoption, or a factual N/A.")
        host = cap.get("host_capabilities") if isinstance(cap.get("host_capabilities"), list) else []
        for h in host:
            if not isinstance(h, dict):
                continue
            cid = str(h.get("capability_id") or h.get("id") or "")
            status = str(h.get("status") or "").upper()
            if not cid:
                self.add("P2", "CAPABILITY_HOST_ID_MISSING", "capability_contract",
                         "Host capability has no id.", "Name the capability.")
            if status not in {"NOT_AVAILABLE", "DECLARED_UNVERIFIED", "LOCAL_REFERENCE", "HOST_PROVEN"}:
                self.add("P1", "CAPABILITY_HOST_STATUS", cid,
                         f"host capability status={status or 'MISSING'}.", "Use the 02.1 capability statuses.")
            if status == "HOST_PROVEN" and not h.get("evidence"):
                self.add("P1", "CAPABILITY_HOST_PROVEN_NO_EVIDENCE", cid,
                         "HOST_PROVEN capability has no evidence.", "Attach the real host probe/receipt.")
        adoption = cap.get("adoption") if isinstance(cap.get("adoption"), list) else []
        for a in adoption:
            if not isinstance(a, dict):
                continue
            cid = str(a.get("candidate_id") or a.get("id") or "")
            status = str(a.get("adoption_status") or a.get("status") or "").upper()
            if not cid or not a.get("kind") or not a.get("source"):
                self.add("P2", "CAPABILITY_ADOPTION_FIELD", cid or "candidate",
                         "Adoption entry lacks id/kind/source.", "Declare the professional-resource identity.")
            allowed_status = {"DISCOVERED", "EVALUATED", "SELECTED", "INSTALLED", "READ",
                              "INSTALLED_AND_PROBED", "READ_AND_USED", "INVOKED",
                              "ADOPTED_IN_DECISION", "ADOPTED_IN_ARTIFACT",
                              "VERIFIED_IN_RUNTIME", "REJECTED", "DEFERRED", "FAILED"}
            if status not in allowed_status:
                self.add("P1", "CAPABILITY_ADOPTION_STATUS", cid,
                         f"adoption_status={status or 'MISSING'}.", "Use the 02.3 adoption chain.")
            if status in {"REJECTED", "DEFERRED", "FAILED"} and not a.get("reason"):
                self.add("P2", "CAPABILITY_ADOPTION_REASON", cid,
                         f"{status} has no reason.", "Record why it was rejected/deferred/failed.")
            if status == "ADOPTED_IN_DECISION" and not (a.get("decision_ref") or a.get("decision")):
                self.add("P1", "CAPABILITY_ADOPTED_NO_DECISION", cid,
                         "ADOPTED_IN_DECISION has no decision reference.", "Bind the design/engineering decision and verification condition.")
            if status == "ADOPTED_IN_ARTIFACT" and not a.get("artifact"):
                self.add("P1", "CAPABILITY_ADOPTED_NO_ARTIFACT", cid,
                         "ADOPTED_IN_ARTIFACT without artifact path.", "Bind the actual artifact.")
            if status == "VERIFIED_IN_RUNTIME":
                missing = [k for k in ("artifact", "invocation", "runtime_evidence") if not a.get(k)]
                if missing:
                    self.add("P1", "CAPABILITY_RUNTIME_NO_PROOF", cid,
                             f"VERIFIED_IN_RUNTIME lacks {missing}.", "Attach artifact/invocation/runtime evidence.")
                elif not self.artifact_ref_ok(a.get("artifact")):
                    self.add("P1", "CAPABILITY_RUNTIME_ARTIFACT_MISSING", cid,
                             "Runtime-verified artifact does not exist.", "Bind the actual project artifact, not a component name/install log.")
                elif not self.runtime_evidence_ok(a.get("runtime_evidence")):
                    self.add("P1", "CAPABILITY_RUNTIME_EVIDENCE_WEAK", cid,
                             "runtime_evidence is not a run/receipt with run_id + result.", "Attach a real host receipt or receipt JSON.")
        if cap.get("cannot_prove") and not isinstance(cap.get("cannot_prove"), list):
            self.add("P2", "CAPABILITY_CANNOT_PROVE_TYPE", "capability_contract",
                     "cannot_prove must be a list.", "Record what this capability cannot prove.")
        self.checked.append("capability-contract")

    def check_change_bindings(self, starts, tasks):
        """OpenSpec change lifecycle boundary: change -> Task/START -> archive."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("change-bindings")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("change-bindings")
            return
        delta = plan.get("delta") if isinstance(plan.get("delta"), dict) else {}
        mode = str(delta.get("mode") or "").upper()
        bindings = [b for b in (plan.get("change_bindings") or []) if isinstance(b, dict)]
        active = []
        for base in ("CHANGES", "openspec/changes"):
            d = self.root / base
            if d.is_dir():
                active.extend(p.name for p in d.iterdir()
                              if p.is_dir() and p.name not in {"archive", "specs"} and not p.name.startswith(("_", ".")))
        if mode == "CHANGE" and active and not bindings:
            self.add("P2", "CHANGE_BINDINGS_MISSING", "ONEPACK_PLAN.json",
                     "Active changes have no change_bindings.", "Bind each change to Tasks/START and archive point.")
        task_ids = {t["task_id"] for t in tasks}
        start_ids = {s["start_id"] for s in starts}
        for b in bindings:
            cid = str(b.get("change_id") or b.get("id") or "")
            if not cid:
                self.add("P2", "CHANGE_BINDING_ID", "change_bindings", "Binding has no change_id.", "Name the change.")
                continue
            if cid not in active:
                self.add("P2", "CHANGE_BINDING_UNKNOWN", cid,
                         "Binding change is not an active CHANGES/openspec change.", "Fix the change id or archive state.")
            for tid in b.get("tasks") or []:
                if str(tid) not in task_ids:
                    self.add("P1", "CHANGE_BINDING_TASK_UNKNOWN", cid,
                             f"Task {tid} does not exist.", "Bind a real Task.")
            sid = str(b.get("start_id") or "")
            if sid and sid not in start_ids:
                self.add("P1", "CHANGE_BINDING_START_UNKNOWN", cid,
                         f"START {sid} does not exist.", "Bind a real START.")
            if str(b.get("archive_after") or "").upper() not in {"TASK_CLOSE", "START_CLOSE"}:
                self.add("P2", "CHANGE_BINDING_ARCHIVE_POINT", cid,
                         "archive_after must be TASK_CLOSE or START_CLOSE.", "Record when the delta is merged.")
        self.checked.append("change-bindings")

    def check_e2e_layers(self):
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gates = [g for g in (acc.get("gates") or []) if isinstance(g, dict)]
        for g in gates:
            layer = str(g.get("layer") or "").upper()
            due = str(g.get("first_run_due") or "").upper()
            if layer not in quality_rules.E2E_LAYERS:
                sev = "P1" if self.generated else "P2"
                self.add(sev, "E2E_LAYER_UNKNOWN", g.get("gate_id") or "<gate>",
                         f"Unknown acceptance layer {layer!r}.",
                         "Use TASK_FOCUSED/START_INTEGRATION/STAGING_FULL/RC_INDEPENDENT/PRODUCTION_SMOKE.")
            elif due != quality_rules.LAYER_DUE[layer]:
                sev = "P1" if self.generated else "P2"
                self.add(sev, "E2E_LAYER_DUE_MISMATCH", g.get("gate_id") or "<gate>",
                         f"layer={layer} expects first_run_due={quality_rules.LAYER_DUE[layer]}, got {due}.",
                         "Keep E2E identities separate: Task/START/Staging/RC/Production.")
        self.checked.append("e2e-layers")

    def check_discovery_delta(self, tasks):
        if not self.generated:
            self._skip("non-generated package")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        disc = plan.get("discovery")
        if not isinstance(disc, dict):
            self.add("P1", "DISCOVERY_MISSING", "construction/effective-plan.json",
                     "No discovery object (product route + system route + merged coverage).",
                     "Record product-forward and system-reverse sources separately; do not copy one table twice.")
        else:
            product = disc.get("product") if isinstance(disc.get("product"), dict) else {}
            system = disc.get("system") if isinstance(disc.get("system"), dict) else {}
            product_source = product.get("source")
            system_source = system.get("source")

            def source_is_path(value) -> bool:
                text = str(value or "")
                return bool(re.search(
                    r"\.(?:md|markdown|json|ya?ml|txt|csv|html?|tsx?|jsx?|mjs|cjs|py|go|rs|java|sql)$",
                    text, re.I)) or text.startswith(("./", "/"))

            def resolved_source(value):
                if not value:
                    return None
                path = (self.root / str(value)).resolve()
                try:
                    path.relative_to(self.root.resolve())
                except ValueError:
                    return False
                return path if path.exists() else None

            for label, value in (("product", product_source), ("system", system_source)):
                if not value or not source_is_path(value):
                    continue
                resolved = resolved_source(value)
                if resolved is None:
                    self.add("P1", "DISCOVERY_SOURCE_UNRESOLVED",
                             "construction/effective-plan.json",
                             f"{label} discovery source {value!r} does not resolve "
                             "to a file/directory in the package.",
                             "Point discovery at the real source it read.")
                elif resolved is False:
                    self.add("P1", "DISCOVERY_SOURCE_UNRESOLVED",
                             "construction/effective-plan.json",
                             f"{label} discovery source {value!r} escapes the package.",
                             "Discovery sources must be package evidence.")
            product_resolved = (resolved_source(product_source)
                                if source_is_path(product_source) else None)
            system_resolved = (resolved_source(system_source)
                               if source_is_path(system_source) else None)
            if product_resolved and system_resolved and product_resolved is not False \
                    and system_resolved is not False and product_resolved == system_resolved:
                self.add("P1", "DISCOVERY_NOT_INDEPENDENT",
                         "construction/effective-plan.json",
                         "Product and system discovery resolve to the same source.",
                         "Use two genuinely different evidence paths.")
            if self.source_mode() == "TECH_DESIGN_ONLY":
                if not system_source:
                    self.add("P1", "DISCOVERY_SOURCE_MISSING", "construction/effective-plan.json",
                             "TECH_DESIGN_ONLY discovery lacks the system source.",
                             "Record the technical-design source and its evidence.")
                elif product_source and str(product_source) == str(system_source):
                    self.add("P1", "DISCOVERY_NOT_INDEPENDENT", "construction/effective-plan.json",
                             "Product and system discovery share the same source.",
                             "Use two different evidence paths or remove the product claim.")
            elif not product_source or not system_source:
                self.add("P1", "DISCOVERY_SOURCE_MISSING", "construction/effective-plan.json",
                         "Discovery lacks product/system source.", "Record both source paths and their evidence.")
            elif str(product_source) == str(system_source):
                self.add("P1", "DISCOVERY_NOT_INDEPENDENT", "construction/effective-plan.json",
                         "Product and system discovery share the same source.", "Use two different evidence paths; a single self-report is not independent discovery.")
            merged = disc.get("merged") or []
            if not merged:
                self.add("P1", "DISCOVERY_MERGED_EMPTY", "construction/effective-plan.json",
                         "Merged discovery coverage is empty.", "Merge the two route findings into source→Task/case coverage.")
            task_ids = {t["task_id"] for t in tasks}
            for row in merged:
                if not isinstance(row, dict):
                    self.add("P1", "DISCOVERY_MERGED_ROW_INVALID",
                             "construction/effective-plan.json",
                             "Merged discovery row is not an object.",
                             "Record source_id, task_id and case_ids for each row.")
                    continue
                missing = [key for key in ("source_id", "task_id", "case_ids")
                           if not row.get(key)]
                if missing:
                    self.add("P1", "DISCOVERY_MERGED_ROW_INVALID",
                             "construction/effective-plan.json",
                             f"Merged discovery row is missing {missing}.",
                             "Every merged row must carry the source it came from, "
                             "the Task that owns it and its cases.")
                tid = row.get("task_id")
                if tid and task_ids and tid not in task_ids:
                    self.add("P1", "DISCOVERY_UNKNOWN_TASK", "construction/effective-plan.json", f"Merged row references unknown Task {tid}.", "Fix discovery→Task ownership.")
        delta = plan.get("delta")
        if not isinstance(delta, dict):
            self.add("P1", "DELTA_MISSING", "construction/effective-plan.json",
                     "No delta object (GREENFIELD/CHANGE, stable IDs, affected consumers).",
                     "Record added/modified/removed/renamed or GREENFIELD baseline.")
        else:
            mode = str(delta.get("mode") or "").upper()
            if mode not in {"GREENFIELD", "CHANGE"}:
                self.add("P1", "DELTA_BAD_MODE", "construction/effective-plan.json", f"delta.mode={mode!r}.", "Use GREENFIELD or CHANGE.")
            if mode == "CHANGE":
                for key in ("added", "modified", "removed", "renamed", "affected_consumers"):
                    if not isinstance(delta.get(key), list):
                        self.add("P1", "DELTA_FIELD_MISSING", "construction/effective-plan.json", f"delta.{key} must be a list.", "Record all change classes, even when empty.")
                change_dirs = [self.root / "openspec/changes", self.root / "CHANGES"]
                active = []
                for d in change_dirs:
                    if d.is_dir():
                        active.extend(p for p in d.iterdir()
                                      if p.is_dir() and p.name not in {"archive", "specs"}
                                      and not p.name.startswith(("_", ".")))
                if not active:
                    self.add("P1", "CHANGE_MODE_NO_CHANGE", "construction/effective-plan.json",
                             "delta.mode=CHANGE but no active CHANGES/<id> or openspec/changes/<id>.",
                             "Create the change folder (proposal/delta/tasks) or use GREENFIELD mode.")
            if mode == "GREENFIELD" and not delta.get("baseline"):
                self.add("P2", "DELTA_GREENFIELD_NO_BASELINE", "construction/effective-plan.json", "GREENFIELD delta has no baseline note.", "Record ABSENT_GREENFIELD or the baseline source.")
        self.checked.append("discovery-delta")

    def legacy_execution_problem(self, plan, sid: str) -> dict | None:
        """Historical packages are read-only evidence, never an execution mode.

        They remain inspectable through verify/status. There is no package-local
        approval and no external grant that turns a v5 shape into a runnable v6
        package; rebuild from SOURCE_INDEX instead.
        """
        if not isinstance(plan, dict) or plan.get("legacy") is not True:
            return None
        return {"error": "LEGACY_PACKAGE_READ_ONLY", "start_id": sid,
                "fix": "Historical packages are verify/status-only. Rebuild from SOURCE_INDEX for v6 execution."}

    def _historical_plan(self, plan) -> bool:
        if not isinstance(plan, dict):
            return False
        compiler = plan.get("compiler") if isinstance(plan.get("compiler"), dict) else {}
        if plan.get("legacy") is True and not compiler:
            return True
        schema = str(plan.get("schema") or "")
        return (not compiler and not schema.startswith("ONEPACK")
                and not plan.get("source_mode") and bool(plan.get("starts") or plan.get("tasks")))

    def legacy_command_problem(self, command: str, force: bool = False) -> dict | None:
        """The shipped CLI allows only verify/status (and START preview) on history."""
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        historical = self._historical_plan(plan)
        if not plan:
            # execution-ledger / state-tasks packages have no effective-plan;
            # their execution ledgers still make them historical, not a v6
            # package whose plan went missing.
            starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
            tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
            if starts_doc.get("starts") or tasks_doc.get("tasks"):
                historical = True
        if not historical:
            return None
        if command in {"verify", "status"}:
            return None
        if command == "start" and force:
            return None
        return {"error": "LEGACY_PACKAGE_READ_ONLY",
                "command": command,
                "fix": "Historical packages are verify/status-only; rebuild from SOURCE_INDEX."}

    def check_generation_proof(self, starts):
        """A package with an execution plan must prove it was generated.

        Deleting every generation marker must not silently downgrade a package
        to legacy and skip runtime/team/model/effective-content/manifest gates.
        Legacy forms remain inspectable, but they are not executable as-is.
        """
        if not starts:
            self.checked.append("generation-proof")
            return
        if self.generated:
            self.checked.append("generation-proof")
            return
        self.add("P2", "PACKAGE_GENERATION_UNPROVEN", "construction/",
                 "Package has a START/Task plan but no generation marker (ONEPACK_PLAN, runtime/model contract, schema or plan_digest).",
                 "Rebuild the package; legacy plans are inspectable but start/dispatch refuse admission until migrated.")
        self.checked.append("generation-proof")

    def check_runtime_contract(self):
        """The package runner and its cognition/model modules are one runtime.

        A generated package binds their bytes so a swapped cognition.py or
        model_index.py cannot silently change what `verify` proves.
        """
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("runtime-contract")
            return
        path = self.root / "EXECUTION/RUNTIME_CONTRACT.json"
        contract = load(path, {})
        if not isinstance(contract, dict) or not isinstance(contract.get("files"), dict):
            plan_doc = load(self.root / "ONEPACK_PLAN.json", {}) or {}
            # A package built by the current builder also carries the
            # cognition/model contracts; losing only the runtime contract is
            # tampering. A pre-contract package never had any of them.
            current_build = any((self.root / rel).is_file() for rel in (
                "EXECUTION/COGNITION_CONTRACT.json",
                "EXECUTION/MODEL_CHECK_CONTRACT.json"))
            old_package = not current_build and (
                not isinstance(plan_doc, dict)
                or self._legacy_plan(plan_doc)
                or not plan_doc.get("compiler"))
            self.add("P2" if old_package else "P1", "RUNTIME_CONTRACT_MISSING",
                     "EXECUTION/RUNTIME_CONTRACT.json",
                     "Generated package has no runtime hash contract.",
                     "Rebuild with build_onepack so the runner/cognition modules are bound.")
            self.checked.append("runtime-contract")
            return
        files = contract.get("files") or {}
        declared = set(files)
        allowed = set(RUNTIME_FILES) | set(OPTIONAL_RUNTIME_FILES)
        if not set(RUNTIME_FILES) <= declared or declared - allowed:
            self.add("P1", "RUNTIME_CONTRACT_INCOMPLETE", "EXECUTION/RUNTIME_CONTRACT.json",
                     f"Runtime contract binds {sorted(files)}; expected core "
                     f"{sorted(RUNTIME_FILES)} plus optional {sorted(OPTIONAL_RUNTIME_FILES)}.",
                     "Regenerate the contract; a partial binding leaves a module unbound.")
        for name in tuple(RUNTIME_FILES) + tuple(
                n for n in OPTIONAL_RUNTIME_FILES if n in declared):
            expected = str(files.get(name) or "")
            if not expected:
                self.add("P1", "RUNTIME_CONTRACT_INCOMPLETE", f"EXECUTION/RUNTIME_CONTRACT.json#{name}",
                         f"{name} has no bound hash.", "Regenerate the runtime contract.")
                continue
            candidates = [self.root / "scripts" / name, self.root / "checks" / name]
            present = [p for p in candidates if p.is_file()]
            if not present:
                self.add("P1", "RUNTIME_SCRIPT_MISSING", f"scripts/{name}",
                         f"Runtime module {name} is missing from the package.",
                         "Rebuild the package so the runtime is complete.")
                continue
            for candidate in present:
                actual = "sha256:" + hashlib.sha256(candidate.read_bytes()).hexdigest()
                if actual != expected:
                    self.add("P1", "RUNTIME_TAMPERED", str(candidate.relative_to(self.root)),
                             f"{name} bytes differ from RUNTIME_CONTRACT.json.",
                             "Restore the generated runtime module or rebuild the package.")
        for base in ("scripts", "checks"):
            if not (self.root / base / "onepack.py").is_file():
                continue
            for name in RUNTIME_FILES:
                if not (self.root / base / name).is_file():
                    self.add("P1", "RUNTIME_SCRIPT_MISSING", f"{base}/{name}",
                             f"{base}/onepack.py is present but {base}/{name} is missing.",
                             "Rebuild the package so that runner's imports are complete.")
        self.checked.append("runtime-contract")

    def check_team_audit(self):
        if not self.generated:
            self._skip("non-generated package")
            return
        path = self.root / "EXECUTION/TEAM_AUDIT_GATE.json"
        if not path.is_file():
            self.add("P1", "TEAM_AUDIT_MISSING", "EXECUTION/TEAM_AUDIT_GATE.json",
                     "No independent team audit gate for a generated package.",
                     "Run team_audit.py prepare, have each role write an independent receipt, then verify --write.")
            self.checked.append("team-audit")
            return
        gate = load(path, {})
        if not isinstance(gate, dict):
            self.add("P1", "TEAM_AUDIT_INVALID", "EXECUTION/TEAM_AUDIT_GATE.json",
                     "Team audit gate is not a JSON object.", "Regenerate it with team_audit.py verify --write.")
            self.checked.append("team-audit")
            return
        if not (gate.get("roles") or []):
            self.add("P0", "TEAM_AUDIT_NO_ROLES", "EXECUTION/TEAM_AUDIT_GATE.json",
                     "Team audit gate has no independent roles.", "Rerun team_audit.py prepare/verify; zero-role PASS is invalid.")
        preplan = load(self.root / "EXECUTION/AUDIT_PLAN.json", {})
        preplan = preplan if isinstance(preplan, dict) else {}
        expected_roles = [r for r in (preplan.get("roles") or [])
                          if isinstance(r, dict) and r.get("required")]
        expected_names = {str(r.get("role")) for r in expected_roles}
        gate_names = {str(r.get("role")) for r in (gate.get("roles") or []) if isinstance(r, dict)}
        if expected_names and gate_names != expected_names:
            self.add("P0", "TEAM_AUDIT_ROLE_MISMATCH", "EXECUTION/TEAM_AUDIT_GATE.json",
                     f"Team audit roles {sorted(gate_names)} do not match required {sorted(expected_names)}.",
                     "Rerun team_audit.py prepare/verify against the current plan.")
        audit_plan = load(self.root / "EXECUTION/AUDIT_PLAN.json", {}) or {}
        audit_plan = audit_plan if isinstance(audit_plan, dict) else {}
        effective_doc = load(self.root / "construction/effective-plan.json", {}) or {}
        if (isinstance(effective_doc, dict)
                and str(effective_doc.get("audit_schema_version") or "") == "2.0"):
            if str(gate.get("schema_version") or "") != "2.0":
                self.add("P0", "TEAM_AUDIT_SCHEMA_MISMATCH", "EXECUTION/TEAM_AUDIT_GATE.json",
                         "A 2.0 package carries a legacy audit gate.",
                         "Rerun team_audit.py prepare/verify --write.")
            if str(audit_plan.get("schema_version") or "") != "2.0":
                self.add("P0", "AUDIT_PLAN_LEGACY_SCHEMA", "EXECUTION/AUDIT_PLAN.json",
                         "A 2.0 package carries a legacy audit plan.",
                         "Rerun team_audit.py prepare --full.")
            if not str(gate.get("plan_semantic_digest") or ""):
                self.add("P1", "TEAM_AUDIT_SEMANTIC_UNBOUND", "EXECUTION/TEAM_AUDIT_GATE.json",
                         "The audit gate does not bind the leaf-fact semantic digest.",
                         "Regenerate the gate with team_audit.py verify --write.")
        checker_path = self.root / "checks/team_audit.py"
        if not checker_path.is_file():
            checker_path = self.root / "scripts/team_audit.py"
        checker_trusted = False
        if checker_path.is_file():
            expected_checker = str(audit_plan.get("checker_sha256") or "")
            actual_checker = "sha256:" + hashlib.sha256(checker_path.read_bytes()).hexdigest()
            if not expected_checker:
                self.add("P1", "TEAM_AUDIT_CHECKER_UNBOUND", "EXECUTION/AUDIT_PLAN.json",
                         "Audit plan does not bind the checker bytes; removing the hash must not disable the check.",
                         "Regenerate the audit plan with team_audit.py prepare so checker_sha256 is present.")
            elif expected_checker != actual_checker:
                self.add("P1", "TEAM_AUDIT_CHECKER_TAMPERED", "checks/team_audit.py",
                         "Team audit checker bytes differ from the prepared audit plan.",
                         "Restore the generated team_audit.py and rerun team_audit.py prepare.")
            else:
                checker_trusted = True
        else:
            self.add("P1", "TEAM_AUDIT_CHECKER_MISSING", "checks/team_audit.py",
                     "Package has no team_audit.py; live audit cannot be recomputed.",
                     "Regenerate the package or restore scripts/team_audit.py.")
        if not isinstance(audit_plan, dict) or not audit_plan:
            self.add("P0", "TEAM_AUDIT_PLAN_MISSING", "EXECUTION/AUDIT_PLAN.json",
                     "Team audit gate exists but its audit plan/receipts are missing.",
                     "Rerun team_audit.py prepare/verify; the gate alone is not evidence.")
        else:
            plan_roles = {str(r.get("role")): r for r in (audit_plan.get("roles") or []) if isinstance(r, dict)}
            if set(plan_roles) != gate_names:
                self.add("P0", "TEAM_AUDIT_ROLE_MISMATCH", "EXECUTION/AUDIT_PLAN.json",
                         "Gate roles do not match the audit plan roles.",
                         "Regenerate the gate from the current audit plan.")
            for name in sorted(gate_names):
                role = plan_roles.get(name) or {}
                rel = str(role.get("receipt") or f"EXECUTION/AUDIT_RECEIPTS/{name}.json")
                receipt = load(self.root / rel, {}) or {}
                if not isinstance(receipt, dict) or not receipt:
                    self.add("P0", "TEAM_AUDIT_RECEIPT_MISSING", rel,
                             f"Team audit receipt for {name} is missing.",
                             "The gate cannot pass without the actual independent receipt.")
                    continue
                if str(receipt.get("role")) != name:
                    self.add("P1", "TEAM_AUDIT_RECEIPT_ROLE", rel,
                             "Receipt role does not match its role file.", "Keep one role per receipt.")
                if str(receipt.get("plan_digest") or "") != str(gate.get("plan_digest") or ""):
                    self.add("P1", "TEAM_AUDIT_RECEIPT_STALE", rel,
                             "Receipt plan_digest is stale.", "Rerun the role after the plan change.")
                if not receipt.get("principal_id") or not (receipt.get("host_call_ref") or receipt.get("agent_run_id")):
                    self.add("P1", "TEAM_AUDIT_RECEIPT_IDENTITY", rel,
                             "Receipt lacks principal_id/host_call_ref.",
                             "Record the actual independent host call identity.")
        checker = self.root / "checks/team_audit.py"
        if not checker.is_file():
            checker = self.root / "scripts/team_audit.py"
        if checker.is_file() and checker_trusted:
            try:
                proc = subprocess.run([sys.executable, "-I", str(checker), "verify", "--root", str(self.root)],
                                      capture_output=True, text=True, timeout=120)
                live = json.loads(proc.stdout or "{}")
                if not isinstance(live, dict):
                    raise ValueError("live team audit output is not a JSON object")
            except Exception as exc:  # noqa: BLE001
                live = {"result": "UNREADABLE", "errors": [str(exc)]}
            live_result = str(live.get("result") or "").upper()
            if live_result not in {"PASS", "PASS_WITH_LIMITATIONS"}:
                self.add("P1", "TEAM_AUDIT_LIVE_FAILED", "EXECUTION/TEAM_AUDIT_GATE.json",
                         f"Live team audit result={live_result or 'MISSING'}; stored gate={gate.get('result')!r}.",
                         "Rerun team_audit.py verify --write after the reviewer receipts change.")
            elif str(gate.get("result") or "").upper() != live_result:
                self.add("P1", "TEAM_AUDIT_STALE", "EXECUTION/TEAM_AUDIT_GATE.json",
                         f"Stored gate={gate.get('result')!r}, live gate={live_result!r}.",
                         "Regenerate TEAM_AUDIT_GATE.json from the current receipts.")
            elif str(live.get("plan_digest") or "") != str(gate.get("plan_digest") or ""):
                self.add("P1", "TEAM_AUDIT_STALE", "EXECUTION/TEAM_AUDIT_GATE.json",
                         "Live team audit is bound to a different plan digest.",
                         "Regenerate TEAM_AUDIT_GATE.json from the current plan and receipts.")
            elif gate.get("finding_counts") != live.get("finding_counts"):
                self.add("P1", "TEAM_AUDIT_STALE", "EXECUTION/TEAM_AUDIT_GATE.json",
                         "Stored finding counts differ from the live receipts.",
                         "Regenerate TEAM_AUDIT_GATE.json from the current receipts.")
            elif gate.get("release_blocked") != live.get("release_blocked"):
                self.add("P1", "TEAM_AUDIT_STALE", "EXECUTION/TEAM_AUDIT_GATE.json",
                         "Stored release blockers differ from the live audit.",
                         "Regenerate TEAM_AUDIT_GATE.json from the current receipts.")
            elif not isinstance(live.get("receipt_digests"), dict) or gate.get("receipt_digests") != live.get("receipt_digests"):
                self.add("P1", "TEAM_AUDIT_STALE", "EXECUTION/TEAM_AUDIT_GATE.json",
                         "Reviewer receipt content changed but the stored gate digest is stale or unbound.",
                         "Regenerate TEAM_AUDIT_GATE.json from the current receipts; the live run must report receipt digests.")
        if not (gate.get("coverage") or {}):
            self.add("P1", "TEAM_AUDIT_NO_COVERAGE", "EXECUTION/TEAM_AUDIT_GATE.json",
                     "Team audit gate has no coverage ledger.", "Recompute required roles/scopes and rerun.")
        result = str(gate.get("result") or "").upper()
        if result not in {"PASS", "PASS_WITH_LIMITATIONS"}:
            self.add("P0", "TEAM_AUDIT_FAILED", "EXECUTION/TEAM_AUDIT_GATE.json",
                     f"Independent team audit result={result or 'MISSING'}.",
                     "Fix P0/P1 findings and rerun the team audit; do not hand off.")
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        digest = effective.get("plan_digest") if isinstance(effective, dict) else None
        if digest and str(gate.get("plan_digest")) != str(digest):
            self.add("P1", "TEAM_AUDIT_STALE", "EXECUTION/TEAM_AUDIT_GATE.json",
                     "Team audit does not cover the current plan digest.",
                     "Rerun team_audit.py prepare/verify after the plan change.")
        declared_decisions = effective.get("plan_decisions_path")
        decisions_rel = "PLAN_DECISIONS.md" if declared_decisions in (None, "") else str(declared_decisions)
        decisions_path = (self.root / decisions_rel).resolve()
        try:
            decisions_path.relative_to(self.root.resolve())
        except ValueError:
            self.add("P1", "PLAN_DECISIONS_PATH_UNSAFE", decisions_rel,
                     "Plan decisions path escapes the package root.",
                     "Keep plan decisions inside the package.")
            decisions_path = self.root / "PLAN_DECISIONS.md"
        current_decisions = None
        if decisions_path.is_file():
            current_decisions = "sha256:" + hashlib.sha256(decisions_path.read_bytes()).hexdigest()
        if str(gate.get("plan_decisions_digest")) != str(current_decisions):
            self.add("P1", "TEAM_AUDIT_DECISIONS_STALE", "EXECUTION/TEAM_AUDIT_GATE.json",
                     "Team audit does not cover the current plan decisions.",
                     "Rerun team_audit.py prepare/verify after decision changes.")
        counts = gate.get("finding_counts", {})
        if not isinstance(counts, dict):
            self.add("P1", "TEAM_AUDIT_FINDING_COUNTS_INVALID", "EXECUTION/TEAM_AUDIT_GATE.json",
                     "Team audit finding_counts is not an object.", "Regenerate the gate with team_audit.py verify --write.")
            counts, open_p0, open_p1 = {}, 1, 1
        else:
            def _count(key):
                if key not in counts:
                    return 0
                value = counts.get(key)
                number = cognition.number(value, None, 0, 10**9)
                if number is None or number != int(number):
                    return None
                return int(number)
            p0, p1 = _count("P0"), _count("P1")
            if p0 is None or p1 is None:
                self.add("P1", "TEAM_AUDIT_FINDING_COUNTS_INVALID", "EXECUTION/TEAM_AUDIT_GATE.json",
                         f"Team audit finding_counts has an invalid value: {counts!r}.",
                         "Regenerate the gate with team_audit.py verify --write.")
                open_p0, open_p1 = 1, 1
            else:
                open_p0, open_p1 = p0, p1
        if open_p0 or open_p1:
            self.add("P0", "TEAM_AUDIT_OPEN_FINDINGS", "EXECUTION/TEAM_AUDIT_GATE.json",
                     f"Team audit has open P0/P1: {counts}.", "Close findings and rerun.")
        if gate.get("missing_roles"):
            self.add("P1", "TEAM_AUDIT_MISSING_ROLE", "EXECUTION/TEAM_AUDIT_GATE.json",
                     f"Missing audit roles: {gate.get('missing_roles')}.", "Run every required independent review role.")
        if gate.get("errors"):
            self.add("P1", "TEAM_AUDIT_ERRORS", "EXECUTION/TEAM_AUDIT_GATE.json",
                     f"Team audit reported {len(gate.get('errors') or [])} structural error(s).",
                     "Fix the receipts/audit plan and rerun.")
        self.checked.append("team-audit")

    def check_hardening(self, starts, tasks):
        """v3.6.0 strict bindings for plans that opted into hardening."""
        if not self.generated:
            self._skip("non-generated package")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            if not self._legacy_plan(plan):
                self.add("P1", "HARDENING_DISABLED", "construction/effective-plan.json",
                         "Generated package has hardening disabled without an explicit legacy declaration.",
                         "Set hardening=true, or declare legacy=true for a read-only old package.")
            self.checked.append("hardening")
            return
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gates = [g for g in (acc.get("gates") or []) if isinstance(g, dict)]
        by_id = {str(g.get("gate_id") or g.get("acceptance_id")): g for g in gates}
        for t in tasks:
            tid = t["task_id"]
            if list(t.get("dependencies") or []) != list(t.get("depends_on") or []):
                self.add("P1", "HARDEN_DEPENDENCY_PROJECTION", tid,
                         "dependencies != depends_on.", "Keep one authoritative edge set.")
            if t.get("verification_scope") != "SYSTEM":
                for path in t.get("test_paths") or []:
                    bound = any(
                        str(path) in str(g.get("command") or "")
                        for g in gates
                        if tid in (g.get("task_ids") or ([g.get("task_id")] if g.get("task_id") else []))
                    )
                    if not bound:
                        self.add("P1", "HARDEN_TEST_PATH_UNBOUND", tid,
                                 f"test path {path!r} has no gate command.",
                                 "Bind every declared test path.")
            if quality_rules.is_ui_task(t):
                if not t.get("ux_journeys") and not t.get("ux_journeys_na_reason"):
                    self.add("P1", "HARDEN_UX_JOURNEY_MISSING", tid,
                             "UI Task has no ux_journeys.", "Add a page-bound journey or a factual N/A.")
                if not t.get("ux_decisions") and not t.get("ux_decisions_na_reason"):
                    self.add("P1", "HARDEN_UX_DECISION_MISSING", tid,
                             "UI Task has no ux_decisions.", "Add the decision record or a factual N/A.")
                if quality_rules.default_impact(t).get("checkout_or_complex_form") and not t.get("form_friction_contract") and not t.get("form_friction_na_reason"):
                    self.add("P1", "HARDEN_FORM_CONTRACT_MISSING", tid,
                             "Checkout Task has no form_friction_contract.", "Add the field-level contract or a factual N/A.")
        raw_starts = {x.get("start_id"): x for x in (plan.get("starts") or []) if isinstance(x, dict)}
        for s in starts:
            sid = s["start_id"]
            aid = s.get("integration_acceptance_id") or raw_starts.get(sid, {}).get("integration_acceptance_id")
            if not aid or aid not in by_id:
                self.add("P1", "HARDEN_START_INTEGRATION_MISSING", sid,
                         "START has no bound integration gate.", "Bind A-<START>-INT and keep it in the effective plan.")
            else:
                oracle = str(by_id[aid].get("oracle") or "")
                ids = [x for x in (s.get("task_ids") or []) if x in {t["task_id"] for t in tasks}]
                named_in_oracle = sum(1 for x in ids if x in oracle)
                cross_task = re.search(
                    r"integrat|readback|read back|recover|journey|across|between|"
                    r"duplicate|denied|unknown|receipt|ledger|permission|API|UI",
                    oracle, re.I)
                semantic = len(oracle.strip()) >= 30 and bool(cross_task)
                if len(ids) >= 2 and named_in_oracle < 2 and not semantic:
                    self.add("P1", "HARDEN_START_INTEGRATION_ORACLE", sid,
                             "Integration oracle neither names two participants nor states a substantive cross-Task outcome.",
                             "Keep the authored oracle (at least a real sentence), or name the cross-Task participants and readback; participants metadata alone is not the oracle.")
        sys_gates = {g.get("gate_id") for g in (plan.get("system_gates") or []) if isinstance(g, dict)}
        dep = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
        # New packages use their declared stage set; legacy packages without a
        # deployment_contract keep the three generic fallback gates.
        if not dep:
            for gid in ("G-LOCAL-FRESH", "G-MIGRATION-RECOVERY", "G-RELEASE"):
                if gid not in sys_gates:
                    self.add("P1", "HARDEN_RELEASE_GATE_MISSING", gid,
                             f"Hardened package lacks {gid}.", "Add the release/migration/local gate.")
        # Same-START write paths must have a dependency path (direct or transitive).
        graph = {t["task_id"]: [d for d in (t.get("depends_on") or []) if d in {x["task_id"] for x in tasks}] for t in tasks}
        def reaches(src, dst, seen=None):
            seen = seen or set()
            if src == dst:
                return True
            if src in seen:
                return False
            seen.add(src)
            return any(reaches(n, dst, seen) for n in graph.get(src, []))
        by_start = defaultdict(list)
        for t in tasks:
            by_start[t.get("start_id")].append(t)
        for sid, ts in by_start.items():
            for i, a in enumerate(ts):
                for b in ts[i + 1:]:
                    shared = set(a.get("write_paths") or []) & set(b.get("write_paths") or [])
                    if not shared:
                        continue
                    if reaches(a["task_id"], b["task_id"]) or reaches(b["task_id"], a["task_id"]):
                        continue
                    self.add("P1", "HARDEN_WRITE_UNSERIALIZED", f"{a['task_id']}/{b['task_id']}",
                             f"Same-START shared write path {sorted(shared)[:2]} has no dependency path.",
                             "Serialize the writers or split the write scope.")
        if (plan.get("hardening") is True and not self._legacy_plan(plan)
                and plan.get("per_must_gates") is False
                and plan.get("per_must_gates_explicit") is True
                and not str(plan.get("per_must_gates_reason") or "").strip()):
            self.add("P1", "PER_MUST_GATES_DISABLED", "construction/effective-plan.json",
                     "A hardened package disables per-MUST gates without a reason.",
                     "Enable per-MUST gates or record a factual per_must_gates_reason.")
        if plan.get("per_must_gates") is True:
            acc_doc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
            gates = [g for g in (acc_doc.get("gates") or []) if isinstance(g, dict)]
            by_statement: dict[str, list[dict]] = {}
            for gate in gates:
                sid = str(gate.get("statement_id") or "")
                if sid:
                    by_statement.setdefault(sid, []).append(gate)
            source_dir = self.root / "EXECUTION/SOURCE_INDEX"
            ledger_paths = (sorted(source_dir.glob("*.json"))
                            if source_dir.is_dir()
                            else [self.root / "EXECUTION/PRD_INDEX.json",
                                  self.root / "EXECUTION/TECH_DESIGN_INDEX.json"])
            for path in ledger_paths:
                if not path.is_file():
                    continue
                index = load(path, {}) or {}
                for st in index.get("statements") or []:
                    if not isinstance(st, dict):
                        continue
                    if str(st.get("class") or "").upper() != "MUST":
                        continue
                    sid = str(st.get("statement_id") or "")
                    rows = by_statement.get(sid, [])
                    if not rows:
                        self.add("P1", "HARDEN_MUST_CASE_MISSING", sid,
                                 "MUST has no generated gate.",
                                 "Generate exactly one stable M/TD gate for the clause.")
                        continue
                    if not any("Statement " in str(g.get("oracle") or "")
                               and sid in str(g.get("oracle") or "") for g in rows):
                        self.add("P1", "HARDEN_MUST_ORACLE", sid,
                                 "MUST gate oracle does not name the statement.",
                                 "Use the full statement oracle; do not template or truncate it.")
        self.checked.append("hardening")

    def check_semantic_contracts(self, starts, tasks):
        """v3.7.0 semantic ownership/release/production/stage/UX contracts."""
        if not self.generated:
            self._skip("non-generated package")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("semantic-contracts")
            return
        task_by = {t["task_id"]: t for t in tasks}
        graph = {t["task_id"]: [d for d in (t.get("depends_on") or []) if d in task_by] for t in tasks}
        def reaches(a, b, seen=None):
            seen = seen or set()
            if a == b:
                return True
            if a in seen:
                return False
            seen.add(a)
            return any(reaches(n, b, seen) for n in graph.get(a, []))
        owners = {str(o.get("root")): o for o in (plan.get("ledger_owners") or []) if isinstance(o, dict)}
        root_tasks = defaultdict(set)
        for t in tasks:
            if t.get("verification_scope") == "SYSTEM":
                continue
            for p in t.get("write_paths") or []:
                parts = [x for x in str(p).replace("\\", "/").split("/") if x]
                if not parts:
                    continue
                # Test paths are not business write roots. Do not require a
                # ledger owner merely because several Tasks touch tests/.
                if any(x.lower() in {"test", "tests", "spec", "specs", "e2e", "__tests__"} for x in parts):
                    continue
                n = 3 if parts[0] == "src" and len(parts) >= 3 else 2
                root = "/".join(parts[:n]) + "/"
                root_tasks[root].add(t["task_id"])
        if not owners:
            # No declared ownership: only multiple writers are a hard conflict.
            for root, ids in sorted(root_tasks.items()):
                if len(ids) > 1:
                    self.add("P1", "SEMANTIC_LEDGER_OWNER_UNDECLARED", root,
                             f"{len(ids)} Tasks write {root!r} with no declared owner.",
                             "Declare the business owner/consumers or split the write scope.")
        else:
            for root, ids in sorted(root_tasks.items()):
                if len(ids) < 2:
                    continue
                o = owners.get(root)
                if not o:
                    for tid in sorted(ids):
                        self.add("P1", "SEMANTIC_LEDGER_OWNER_MISSING", tid,
                                 f"write root {root!r} has no ledger owner.", "Declare one owner/consumers.")
                    continue
                if o.get("owner_task") not in task_by:
                    self.add("P1", "SEMANTIC_LEDGER_OWNER_UNKNOWN", root,
                             f"owner {o.get('owner_task')!r} does not exist.", "Fix the owner Task.")
                    continue
                for tid in sorted(ids):
                    if tid != o.get("owner_task") and tid not in (o.get("consumers") or []):
                        self.add("P1", "SEMANTIC_LEDGER_CONSUMER_UNDECLARED", tid,
                                 f"{tid} writes {root!r} but is not a declared consumer.", "Declare it or remove the write scope.")
                    elif tid in (o.get("consumers") or []) and not reaches(tid, o.get("owner_task")):
                        self.add("P1", "SEMANTIC_LEDGER_CONSUMER_UNSERIALIZED", tid,
                                 f"consumer does not depend on owner {o.get('owner_task')}.", "Add the owner dependency.")
        dep_doc = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
        dep_app = str(dep_doc.get("applicability") or "").upper()
        stage_ids = {str(s.get("stage_id") or s.get("id") or "").upper()
                     for s in (dep_doc.get("stages") or []) if isinstance(s, dict)}
        local_only = (dep_app == "REQUIRED"
                      and not stage_ids & {"STAGING_FULL", "RC_INDEPENDENT", "RELEASE", "PRODUCTION_SMOKE"})
        release_na = dep_app == "NOT_APPLICABLE" or local_only
        rc = plan.get("release_contract") if isinstance(plan.get("release_contract"), dict) else {}
        release_required = (not release_na) or any(
            rc.get(k) for k in ("producer_task", "order", "artifact", "authorization", "production_gate"))
        if release_required:
            for k in ("producer_task", "order", "artifact", "authorization", "production_gate"):
                if not rc.get(k):
                    self.add("P1", "SEMANTIC_RELEASE_CONTRACT_MISSING", "release_contract",
                             f"release_contract lacks {k}.", "Declare the producer/order/artifact/authorization.")
            task_ids_all = {t["task_id"] for t in tasks}
            for tid in (rc.get("order") or []):
                if str(tid) not in task_ids_all:
                    self.add("P1", "SEMANTIC_RELEASE_ORDER_UNKNOWN", str(tid),
                             "release order references an unknown Task.", "Use generated SYS-<gate> Tasks.")
            if rc.get("producer_task") and str(rc["producer_task"]) not in task_ids_all:
                self.add("P1", "SEMANTIC_RELEASE_PRODUCER_UNKNOWN", str(rc["producer_task"]),
                         "release producer is not a Task.", "Bind the actual system gate Task.")
            producer = next((t for t in tasks if str(t.get("task_id")) == str(rc.get("producer_task") or "")), None)
            if producer and str(producer.get("verification_scope") or "").upper() != "SYSTEM":
                self.add("P1", "RELEASE_PRODUCER_NOT_SYSTEM", str(rc.get("producer_task")),
                         "Release record must be produced by a SYSTEM gate Task.",
                         "Bind the RELEASE system gate Task, not a domain Task.")
            gates = {g.get("gate_id"): g for g in (plan.get("system_gates") or []) if isinstance(g, dict)}
            if rc.get("production_gate") and str(rc["production_gate"]) not in gates:
                self.add("P1", "SEMANTIC_RELEASE_GATE_UNKNOWN", str(rc["production_gate"]),
                         "production_gate is not in system_gates.", "Bind a real production gate.")
            if "G-RC" in gates and "release_record" in (gates["G-RC"].get("required_evidence") or []):
                self.add("P1", "SEMANTIC_RELEASE_CYCLE", "G-RC",
                         "G-RC requires release_record produced after RC.", "Remove it; G-RELEASE consumes rc_receipt.")
            if "G-RELEASE" in gates and "rc_receipt" not in (gates["G-RELEASE"].get("required_evidence") or []):
                self.add("P1", "SEMANTIC_RELEASE_RC_MISSING", "G-RELEASE",
                         "G-RELEASE does not consume rc_receipt.", "Require rc_receipt.")
            if "G-PROD" in gates and "release_record" not in (gates["G-PROD"].get("required_evidence") or []):
                self.add("P1", "SEMANTIC_RELEASE_RECORD_MISSING", "G-PROD",
                         "G-PROD does not consume release_record.", "Require the GO record.")
        raw_starts = {x.get("start_id"): x for x in (plan.get("starts") or []) if isinstance(x, dict)}
        for s in starts:
            scope = s.get("stage_scope") if isinstance(s.get("stage_scope"), dict) else {}
            if not scope:
                scope = raw_starts.get(s["start_id"], {}).get("stage_scope") or {}
            if not scope:
                self.add("P2", "SEMANTIC_STAGE_SCOPE_MISSING", s["start_id"],
                         "START has no stage_scope.", "Declare objective/task_ids/close_evidence.")
            elif set(scope.get("task_ids") or []) != set(s.get("task_ids") or []):
                self.add("P2", "SEMANTIC_STAGE_SCOPE_MISMATCH", s["start_id"],
                         "stage_scope.task_ids != START.task_ids.", "Keep one authoritative membership.")
        reg = load(self.root / "CURRENT_SPEC/CONTRACT_REGISTRY.json", {}) or {}
        live = set(task_by)
        for c in reg.get("contracts") or []:
            for tid in c.get("owner_tasks") or []:
                if tid not in live:
                    self.add("P1", "SEMANTIC_CONTRACT_OWNER_STALE", str(c.get("contract_id")),
                             f"owner Task {tid} does not exist.", "Regenerate the contract registry.")
        runner = plan.get("runner_contract") if isinstance(plan.get("runner_contract"), dict) else {}
        if not runner:
            self.add("P1", "SEMANTIC_RUNNER_CONTRACT_MISSING", "runner_contract",
                     "No runner contract.", "Declare python/node runners.")
        self.checked.append("semantic-contracts")

    def check_semantic_quality(self, starts, tasks):
        """v3.8.0 semantic planning protocol: reject placeholders, not just fields."""
        if not self.generated:
            self._skip("non-generated package")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("semantic-quality")
            return
        profile = str(plan.get("profile") or "").lower()
        if profile not in {"commerce", "generic"}:
            self.add("P2", "SEMANTIC_PROFILE_MISSING", "ONEPACK_PLAN.json",
                     "No semantic profile (commerce/generic).", "Select a profile and load its required roots/sources.")
        receipt = plan.get("semantic_planning") if isinstance(plan.get("semantic_planning"), dict) else {}
        if str(receipt.get("verdict") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}:
            self.add("P2", "SEMANTIC_PLANNING_RECEIPT_MISSING", "ONEPACK_PLAN.json",
                     "No PASS/PASS_WITH_LIMITATIONS semantic-planning receipt.", "Record the planner/reviewer and the five decision records.")
        if not receipt.get("reviewer"):
            self.add("P2", "SEMANTIC_PLANNING_REVIEWER_MISSING", "ONEPACK_PLAN.json",
                     "Semantic planning has no independent reviewer.", "Name the reviewer context.")
        owners = [o for o in (plan.get("ledger_owners") or []) if isinstance(o, dict)]
        if profile == "commerce":
            roots = " ".join(str(o.get("root") or "") for o in owners).lower()
            for required in ("commission", "settlement", "points", "entitlement", "supply", "consent", "provider"):
                if required not in roots:
                    self.add("P3", "SEMANTIC_PROFILE_ROOT_SUGGESTION", required,
                             f"commerce profile suggests a {required} ledger root.",
                             "Declare its owner/consumers, or record why this project has no such root.")
        for o in owners:
            root = str(o.get("root") or "")
            owner = task_by_id = next((t for t in tasks if t["task_id"] == o.get("owner_task")), None)
            if not owner:
                continue
            if not o.get("authority_source"):
                self.add("P2", "SEMANTIC_LEDGER_AUTHORITY_MISSING", root,
                         "Ledger owner has no PRD authority_source.", "Cite the PRD section/statement that makes it the business owner.")
            paths = [str(x) for x in (owner.get("write_paths") or [])]
            if root and not any(str(p).startswith(root.rstrip("/")) for p in paths):
                self.add("P2", "SEMANTIC_LEDGER_OWNER_SUBPATH", root,
                         f"Owner {o.get('owner_task')} does not write the canonical root.",
                         "Make the owner write the root or choose the task that does.")
        for t in tasks:
            journeys = t.get("ux_journeys") or []
            if not journeys and not quality_rules.is_ui_task(t):
                continue
            for j in journeys:
                if not isinstance(j, dict):
                    self.add("P1", "SEMANTIC_UX_JOURNEY_INVALID", t["task_id"],
                             "journey entry is not an object.",
                             "Write entry, entry_source, steps and states as an object.")
                    continue
                entry = str(j.get("entry") or "")
                if (not entry.startswith("/") or re.search(r"T-[A-Z0-9-]+", entry)
                        or re.match(r"^/[^/]+/page/?$", entry) or not j.get("entry_source")):
                    self.add("P1", "SEMANTIC_UX_ENTRY_PLACEHOLDER", t["task_id"],
                             f"journey entry {entry!r} is a Task-ID/pseudo route or lacks a PRD source.",
                             "Use the real PRD page route and entry_source.")
                if len(j.get("steps") or []) < 2:
                    self.add("P1", "SEMANTIC_UX_STEPS_PLACEHOLDER", t["task_id"],
                             "journey has fewer than 2 steps.", "Write the real interaction steps.")
                states = [str(x).lower() for x in (j.get("states") or [])]
                if not {"loading", "empty", "error", "success"} <= set(states):
                    self.add("P1", "SEMANTIC_UX_STATES", t["task_id"],
                             "journey lacks loading/empty/error/success states.", "Add the state group with real transitions.")
                if not {"unknown", "denied", "conflict", "partial"} & set(states):
                    self.add("P2", "SEMANTIC_UX_STATES_ADVANCED", t["task_id"],
                             "journey has no unknown/denied/conflict/partial state.", "Add the states that apply to this journey.")
            decisions = t.get("ux_decisions") or []
            decision_rows = [d for d in decisions if isinstance(d, dict)]
            if decision_rows and len({str(d.get("decision") or "") for d in decision_rows}) == 1 and len(decision_rows) > 1:
                self.add("P2", "SEMANTIC_UX_DECISION_BOILERPLATE", t["task_id"],
                         "all UX decisions are identical.", "Record page/layout/token/state/a11y decisions.")
            for d in decisions:
                if not isinstance(d, dict):
                    self.add("P1", "SEMANTIC_UX_DECISION_INVALID", t["task_id"],
                             "UX decision is not an object.",
                             "Record decision, rationale and route/case/evidence binding.")
                    continue
                if not (d.get("case_id") or d.get("evidence_ref") or d.get("route_id")):
                    self.add("P2", "SEMANTIC_UX_DECISION_EVIDENCE", t["task_id"],
                             "UX decision has no route/case/evidence binding.", "Bind the decision to the affected route/state/case.")
            if quality_rules.default_impact(t).get("checkout_or_complex_form"):
                fields = (t.get("form_friction_contract") or {}).get("fields") or []
                if not fields or any(not f.get("necessity") or not f.get("disclosure") or not f.get("error_recovery") for f in fields if isinstance(f, dict)):
                    self.add("P1", "SEMANTIC_FORM_PLACEHOLDER", t["task_id"],
                             "checkout form has empty/generic fields.", "Declare necessity/disclosure/error recovery per field.")
        rc = plan.get("release_contract") if isinstance(plan.get("release_contract"), dict) else {}
        dep_doc = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
        dep_app = str(dep_doc.get("applicability") or "").upper()
        stage_ids = {str(s.get("stage_id") or s.get("id") or "").upper()
                     for s in (dep_doc.get("stages") or []) if isinstance(s, dict)}
        local_only = (dep_app == "REQUIRED"
                      and not stage_ids & {"STAGING_FULL", "RC_INDEPENDENT", "RELEASE", "PRODUCTION_SMOKE"})
        release_na = dep_app == "NOT_APPLICABLE" or local_only
        release_required = (not release_na) or any(
            rc.get(k) for k in ("producer_task", "order", "artifact", "authorization", "production_gate"))
        if release_required:
            artifact = rc.get("artifact") if isinstance(rc.get("artifact"), dict) else {}
            apath = str(artifact.get("path") or "")
            if apath and apath not in ("EXECUTION/RELEASE.json", "evidence/RELEASE.json", "evidence/G-RELEASE/RELEASE.json"):
                self.add("P1", "SEMANTIC_RELEASE_PATH_UNVERIFIED", apath,
                         "release record path is not read by onepack.", "Use a verifier-supported path.")
            auth = rc.get("authorization") if isinstance(rc.get("authorization"), dict) else {}
            if not auth.get("required"):
                self.add("P1", "SEMANTIC_RELEASE_AUTH_MISSING", "release_contract",
                         "release authorization is not required.", "Require an independent grant.")
            gp = next((g for g in (plan.get("system_gates") or []) if g.get("gate_id") == "G-PROD"), {})
            if gp and not (gp.get("requires_go_no_go") or str(gp.get("go_no_go") or "").upper() == "GO"):
                self.add("P1", "SEMANTIC_GPROD_NO_GO_REQUIRED", "G-PROD",
                         "G-PROD does not require a GO record.", "Require go_no_go=GO before production.")

        raw_starts = {x.get("start_id"): x for x in (plan.get("starts") or []) if isinstance(x, dict)}
        for s in starts:
            scope = s.get("stage_scope") if isinstance(s.get("stage_scope"), dict) else {}
            if not scope:
                scope = raw_starts.get(s["start_id"], {}).get("stage_scope") or {}
            if not scope.get("capabilities"):
                self.add("P2", "SEMANTIC_STAGE_CAPABILITIES_MISSING", s["start_id"],
                         "stage_scope has no capability cluster.", "Declare the stage capability and out-of-scope.")
            if not scope.get("close_evidence"):
                self.add("P2", "SEMANTIC_STAGE_CLOSE_EVIDENCE_MISSING", s["start_id"],
                         "stage_scope has no close evidence.", "Bind the integration gate.")
        self.checked.append("semantic-quality")

    def check_regression_scope(self, starts):
        if not self.generated:
            self._skip("non-generated package")
            return
        start_ids = {s["start_id"] for s in starts}
        for s in starts:
            sid = s["start_id"]
            scope = s.get("regression_scope")
            reason = s.get("regression_na_reason")
            if scope is None and not reason:
                self.add("P2", "START_REGRESSION_SCOPE_MISSING", sid,
                         "No regression_scope or regression_na_reason.",
                         "List prior STARTs whose tests must be re-run, or record a factual N/A reason.")
            if scope is None:
                continue
            if not isinstance(scope, list):
                self.add("P1", "START_REGRESSION_SCOPE_BAD", sid,
                         "regression_scope must be a list of START ids.",
                         "Use a list, or leave it out with regression_na_reason.")
                continue
            for dep in scope:
                if dep == sid:
                    self.add("P1", "START_REGRESSION_SELF", sid,
                             "START includes itself in regression_scope.",
                             "A START cannot be its own regression baseline.")
                elif dep not in start_ids:
                    self.add("P1", "START_REGRESSION_UNKNOWN", sid,
                             f"Unknown regression START {dep}.",
                             "Point to an existing earlier START.")
        self.checked.append("regression-scope")

    def check_task_slicing(self, tasks):
        if not self.generated:
            self._skip("non-generated package")
            return
        banned = re.compile(r"(所有|全部|整个系统|端到端全部|all interfaces|entire system|everything)", re.I)
        fixed = re.compile(r"(按|每)\s*(字数|段落|行数|语句数|\d+\s*(条|句|段|行))|fixed\s*(size|length|chunk)", re.I)
        by_start = {}
        for t in tasks:
            outcome = str(t.get("observable_outcome") or t.get("title") or "")
            title = str(t.get("title") or "")
            basis = str(t.get("slice_basis") or "").strip()
            sources = t.get("source_requirements") or t.get("source_refs") or []
            if not outcome or banned.search(outcome):
                self.add("P1", "TASK_SLICE_TOO_BROAD", t["task_id"],
                         f"Task outcome is empty or too broad: {outcome!r}.",
                         "Make the Task one observable result; split unrelated outcomes.")
            if not basis or len(basis) < 20:
                self.add("P1", "TASK_SLICE_BASIS_MISSING", t["task_id"],
                         "Task has no slice_basis explaining its one observable result and boundary.",
                         "State why this is one independently acceptable result, its write/transaction boundary, and any split/merge decision.")
            elif fixed.search(basis):
                self.add("P1", "TASK_SLICE_FIXED_BUCKET", t["task_id"],
                         f"slice_basis uses a fixed size/length rule: {basis[:120]!r}.",
                         "Slice by observable result, write set and transaction boundary, not word/line/paragraph quotas.")
            if not sources:
                self.add("P1", "TASK_SLICE_NO_SOURCE", t["task_id"],
                         "Task has no source_requirements.", "Bind the PRD statements this Task owns.")
            if title and outcome.strip() == title.strip():
                self.add("P2", "TASK_SLICE_OUTCOME_TITLE_ONLY", t["task_id"],
                         "observable_outcome is only the title.", "State the postcondition a user/test can observe.")
            if not t.get("acceptance_ids"):
                self.add("P1", "TASK_SLICE_NO_CASE", t["task_id"], "Task has no acceptance case.", "Bind at least one observable case.")
            if not t.get("write_paths"):
                self.add("P2", "TASK_SLICE_NO_WRITE_SCOPE", t["task_id"], "Task has no write scope.", "Declare the files/dirs the Task may write.")
            if t["task_id"] in (t.get("depends_on") or []):
                self.add("P0", "TASK_SELF_DEP", t["task_id"], "Task depends on itself.", "Break the self-edge.")
            by_start.setdefault(t.get("start_id"), []).append(len(sources))
        # A plan that cuts every Task to the same statement count is a smell,
        # not proof of wrong slicing; report it as P2 so a reviewer explains it.
        for sid, counts in by_start.items():
            if len(counts) >= 3 and len(set(counts)) == 1 and counts[0] >= 5:
                self.add("P2", "TASK_SLICE_UNIFORM_COUNTS", str(sid),
                         f"All {len(counts)} Tasks in {sid} own exactly {counts[0]} source statements.",
                         "Confirm this is semantic slicing, not a fixed-size bucket; record slice_basis per Task.")
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        for code, where, issue in build_plan.vertical_slice_findings(self.root, plan):
            self.add("P1", code, where, issue,
                     "Trace the user outcome from its MODEL transaction to its focused case and START handoff.")
        self.checked.append("task-slicing")

    def _plan_migration(self):
        path = self.root / "EXECUTION/PLAN_MIGRATION.json"
        if not path.is_file():
            return None
        doc = load(path, {})
        return doc if isinstance(doc, dict) else {}

    def check_plan_decisions(self):
        """Agent decision log is part of the framework, not a fixed template."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("plan-decisions")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("plan-decisions")
            return
        declared = plan.get("plan_decisions_path")
        rel = "PLAN_DECISIONS.md" if declared in (None, "") else str(declared)
        path = (self.root / rel).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError:
            self.add("P1", "PLAN_DECISIONS_PATH_UNSAFE", rel,
                     "Plan decisions path escapes the package root.",
                     "Keep plan decisions inside the package.")
            self.checked.append("plan-decisions")
            return
        if not path.is_file():
            self.add("P2", "PLAN_DECISIONS_MISSING", rel,
                     "Hardened package has no plan decision log.",
                     "Record Task/START/ledger/UX/release decisions with PRD locators, alternatives and risks.")
        elif not path.read_text(encoding="utf-8", errors="replace").strip():
            self.add("P2", "PLAN_DECISIONS_EMPTY", rel,
                     "Plan decision log is empty.", "Record the semantic decisions, not a template title.")
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
            if not re.search(r"(PRD|§|L\d+|Section)", text, re.I):
                self.add("P1", "PLAN_DECISIONS_UNSTRUCTURED", rel,
                         "Plan decisions have no PRD locator.",
                         "Record decision IDs with PRD section/line/statement anchors.")
            if not re.search(r"(DEC-\d+|决定|Decision\s*[:：])", text, re.I):
                self.add("P1", "PLAN_DECISIONS_NO_DECISION", rel,
                         "Plan decisions have no decision record/anchor.",
                         "Record DEC-xxx (or Decision:) with alternative/risk/acceptance.")
        self.checked.append("plan-decisions")

    def check_test_obligation(self, tasks):
        """Every Task records tests, or a reviewed N/A with evidence."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("test-obligation")
            return
        for task in tasks:
            if task.get("test_paths"):
                continue
            decision = task.get("test_obligation") if isinstance(task.get("test_obligation"), dict) else {}
            if (str(decision.get("decision") or "").upper() in {"N/A", "NOT_APPLICABLE"}
                    and str(decision.get("reason") or "").strip()
                    and str(decision.get("reviewer") or "").strip()
                    and str(decision.get("evidence") or "").strip()):
                continue
            self.add("P1", "TASK_TEST_OBLIGATION_MISSING", task["task_id"],
                     "Task has no test_paths and no reviewed test_obligation N/A.",
                     "Declare test paths, or a factual N/A with reviewer and evidence.")
        self.checked.append("test-obligation")

    def check_test_ownership(self, tasks):
        """Shared/cross-START test ownership (old `rows` and new `tests`)."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("test-ownership")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("test-ownership")
            return
        rel = "EXECUTION/TEST_OWNERSHIP.json"
        doc = load(self.root / rel, {}) or {}
        raw = doc.get("rows") if isinstance(doc.get("rows"), list) else (
            doc.get("tests") if isinstance(doc.get("tests"), list) else [])
        rows = [x for x in raw if isinstance(x, dict)]
        if doc.get("_template") is True:
            self.add("P2", "TEST_OWNERSHIP_TEMPLATE", rel,
                     "Generated package still ships the ownership template.",
                     "Replace the template with real test ownership rows or a factual no-shared reason.")
        all_test_paths = {str(path) for t in tasks for path in (t.get("test_paths") or [])
                          if not str(path).startswith("tests/e2e/start_")}
        if not rows:
            reason = str(doc.get("no_shared_tests_reason") or "").strip()
            if all_test_paths:
                self.add("P1", "TEST_OWNERSHIP_MISSING", rel,
                         "Tasks declare test paths but TEST_OWNERSHIP has no rows.",
                         "Bind every Task test path; a no-shared reason cannot erase ownership.")
            elif not reason:
                self.add("P2", "TEST_OWNERSHIP_MISSING", rel,
                         "No test ownership rows and no factual no-shared reason.",
                         "Bind each shared test path to a canonical owner, or record why none is shared.")
            self.checked.append("test-ownership")
            return
        by_task = {t["task_id"]: t for t in tasks}
        start_ids = {str(x.get("start_id")) for x in (plan.get("starts") or []) if isinstance(x, dict)}
        expected_paths = {str(path) for t in tasks for path in (t.get("test_paths") or [])
                          if not str(path).startswith("tests/e2e/start_")}
        seen = set()
        for row in rows:
            path = str(row.get("test_target") or row.get("test_path") or "")
            owner = str(row.get("owner_task") or "")
            consumers = [str(x) for x in (row.get("consumer_tasks") or [])]
            ids = [str(x) for x in (row.get("tasks") or [])]
            if not ids:
                ids = ([owner] if owner else []) + consumers
            kind = str(row.get("kind") or "").upper()
            shared = bool(row.get("shared")) or kind in {"SHARED_TEST_EXCLUSIVE", "CROSS_START_EXCLUSIVE"} or len(ids) > 1
            integration = str(row.get("integration_owner") or row.get("canonical_owner_start") or "")
            if not path:
                self.add("P2", "TEST_OWNERSHIP_PATH", rel,
                         "Test ownership row has no test_target/test_path.", "Name the test target.")
            elif path in seen:
                self.add("P2", "TEST_OWNERSHIP_DUPLICATE", path,
                         "Duplicate test ownership row.", "Keep one authoritative owner.")
            seen.add(path)
            for tid in ids:
                if tid not in by_task:
                    self.add("P2", "TEST_OWNERSHIP_UNKNOWN_TASK", tid,
                             "Test ownership names an unknown Task.", "Fix the owner/consumers.")
            if shared and not owner:
                self.add("P2", "TEST_OWNERSHIP_SHARED_NO_OWNER", path,
                         "Shared test target has no canonical owner Task.",
                         "Declare exactly one canonical writer; other tasks are consumers.")
            if shared and not integration:
                self.add("P2", "TEST_OWNERSHIP_SHARED_NO_INTEGRATION", path,
                         "Shared test target has no canonical START/integration owner.",
                         "Name the START that owns cross-Task readback, or integration_owner.")
            elif integration and integration not in by_task and integration not in start_ids:
                self.add("P2", "TEST_OWNERSHIP_UNKNOWN_INTEGRATION", path,
                         f"integration owner {integration} is not a Task/START.",
                         "Bind a real Task or START.")
            if owner and ids and owner not in ids:
                self.add("P2", "TEST_OWNERSHIP_OWNER_OUTSIDE_TASKS", path,
                         f"owner_task {owner} is not in the row's tasks/consumers.",
                         "Keep owner and consumers consistent.")
            if (kind != "PROVIDER_PROBE" and owner and owner in by_task
                    and path not in (by_task[owner].get("test_paths") or [])):
                self.add("P2", "TEST_OWNERSHIP_OWNER_NOT_BOUND", path,
                         f"owner {owner} does not declare this test path.", "Bind the path to the owner Task.")
            actual_users = {t["task_id"] for t in tasks if path in (t.get("test_paths") or [])}
            missing_users = sorted(actual_users - set(ids))
            if missing_users:
                self.add("P1", "TEST_OWNERSHIP_CONSUMER_MISSING", path,
                         f"Ownership row omits actual users {missing_users[:6]}.", "List every owner/consumer for the test path.")
        missing_rows = sorted(expected_paths - seen)
        if missing_rows:
            self.add("P1", "TEST_OWNERSHIP_ROW_MISSING", "EXECUTION/TEST_OWNERSHIP.json",
                     f"Test paths have no ownership row: {missing_rows[:8]}.",
                     "Regenerate ownership from Task test_paths or declare an explicit owner.")
        probe_rows = {str(r.get("test_target") or r.get("test_path"))
                      for r in rows if str(r.get("kind") or "").upper() == "PROVIDER_PROBE"}
        extra_rows = sorted(p for p in seen if p and p not in expected_paths
                            and p not in probe_rows and not p.startswith("tests/e2e/start_"))
        if extra_rows:
            self.add("P2", "TEST_OWNERSHIP_ROW_EXTRA", "EXECUTION/TEST_OWNERSHIP.json",
                     f"Ownership rows not present in any Task test_paths: {extra_rows[:8]}.",
                     "Remove stale rows or bind the test path to its Task.")
        self.checked.append("test-ownership")

    def check_effective_content(self):
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("effective-content")
            return
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        expected = effective.get("content_digest")
        if not expected:
            self.add("P1", "EFFECTIVE_DIGEST_MISSING", "construction/effective-plan.json",
                     "Effective plan has no content digest.", "Regenerate the package.")
            self.checked.append("effective-content")
            return
        mutable = quality_rules.EFFECTIVE_MUTABLE

        def strip(value):
            if isinstance(value, dict):
                return {k: strip(v) for k, v in value.items() if k not in mutable}
            if isinstance(value, list):
                return [strip(v) for v in value]
            return value
        actual = "sha256:" + hashlib.sha256(
            json.dumps(strip(effective), ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        if str(expected) != actual:
            self.add("P1", "EFFECTIVE_CONTENT_DRIFT", "construction/effective-plan.json",
                     "Effective plan content differs from its frozen content digest.",
                     "Regenerate the package; do not hand-edit the compiled plan.")
        self.checked.append("effective-content")

    def check_plan_migration(self):
        if not self.generated:
            self._skip("non-generated package")
            return
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        digest = effective.get("plan_digest") if isinstance(effective, dict) else None
        if not digest:
            self.add("P1", "PLAN_DIGEST_MISSING", "construction/effective-plan.json",
                     "Effective plan has no plan_digest.", "Regenerate the plan through build_onepack.")
            self.checked.append("plan-migration")
            return
        raw_plan = load(self.root / "ONEPACK_PLAN.json", {}) or {}
        if raw_plan:
            canonical = "sha256:" + hashlib.sha256(
                json.dumps(raw_plan, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
            if str(digest) != canonical:
                self.add("P1", "PLAN_DIGEST_MISMATCH", "construction/effective-plan.json",
                         "plan_digest does not match the canonical ONEPACK_PLAN.json.",
                         "Regenerate the package; do not hand-edit the digest.")
        refs = {}
        for rel in ["HANDOFF.json", "EXECUTION/HANDOFF.json", "EXECUTION/STATE.json",
                    "state/STATE.json", "EXECUTION/AUTHORIZATION.json"]:
            doc = load(self.root / rel, {}) or {}
            if not isinstance(doc, dict):
                continue
            pd = doc.get("plan_digest") or (doc.get("chain") or {}).get("plan_digest")
            if pd:
                refs[rel] = str(pd)
        for rel in ["EXECUTION/STARTS.json", "EXECUTION/TASKS.json"]:
            doc = load(self.root / rel, {}) or {}
            if isinstance(doc, dict) and doc.get("plan_digest"):
                refs[rel] = str(doc["plan_digest"])
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        for t in tasks_doc.get("tasks") or []:
            if isinstance(t, dict) and t.get("plan_digest"):
                refs[f"TASKS:{t.get('task_id')}"] = str(t["plan_digest"])
        values = set(refs.values())
        migration = self._plan_migration()
        conflict = digest not in values and bool(values)
        if len(values) > 1 or conflict:
            if migration is None:
                self.add("P0", "PLAN_MIGRATION_REQUIRED", "EXECUTION/PLAN_MIGRATION.json",
                         f"Plan digest {digest[:16]}… conflicts with bound digests {sorted(v[:16] for v in values)}.",
                         "Record an APPROVED/APPLIED PLAN_MIGRATION.json and rebind state/handoff/authorization/tasks.")
            else:
                self._check_migration_record(migration, digest, refs)
        elif migration is not None:
            self._check_migration_record(migration, digest, refs)
        self.checked.append("plan-migration")

    def _check_migration_record(self, migration, digest, refs):
        status = str(migration.get("status") or "").upper()
        if status not in {"APPROVED", "APPLIED"}:
            self.add("P1", "PLAN_MIGRATION_STATUS", "EXECUTION/PLAN_MIGRATION.json",
                     f"PLAN_MIGRATION status={status or 'MISSING'}.", "Use APPROVED or APPLIED.")
        for key in ["migration_id", "previous_digest", "round", "migration_log",
                    "from_plan_digest", "to_plan_digest", "added", "modified", "removed",
                    "preserved_task_ids", "affected_evidence", "approval_ref", "rollback"]:
            if key not in migration or migration.get(key) in (None, "", []):
                if key not in {"added", "modified", "removed", "preserved_task_ids", "affected_evidence"}:
                    self.add("P1", "PLAN_MIGRATION_FIELD", "EXECUTION/PLAN_MIGRATION.json",
                             f"PLAN_MIGRATION is missing {key}.", "Record the full migration contract.")
        if not isinstance(migration.get("round"), int) or isinstance(migration.get("round"), bool) \
                or migration.get("round", 0) < 1:
            self.add("P1", "PLAN_MIGRATION_ROUND", "EXECUTION/PLAN_MIGRATION.json",
                     "PLAN_MIGRATION.round must be a positive integer.",
                     "Record the migration round number.")
        if not isinstance(migration.get("migration_log"), list) or not migration.get("migration_log"):
            self.add("P1", "PLAN_MIGRATION_LOG", "EXECUTION/PLAN_MIGRATION.json",
                     "PLAN_MIGRATION.migration_log must be a non-empty list.",
                     "Append the migration history instead of overwriting it.")
        if migration.get("replay_required") is True:
            rewind = str(migration.get("rewind_to_start") or "").strip()
            plan = load(self.root / "construction/effective-plan.json", {}) or {}
            starts = {str(row.get("start_id")) for row in (plan.get("starts") or [])
                      if isinstance(row, dict)}
            if not rewind or (starts and rewind not in starts):
                self.add("P1", "REWIND_INVALID", "EXECUTION/PLAN_MIGRATION.json",
                         "replay requires a valid rewind_to_start.",
                         "Name an existing START to replay from.")
            if not str(migration.get("spec_change_ref") or "").strip():
                self.add("P1", "REPLAY_REQUIRED", "EXECUTION/PLAN_MIGRATION.json",
                         "replay requires spec_change_ref.",
                         "Bind the source/spec change that triggered replay.")
            replay = load(self.root / "EXECUTION/REPLAY.json", {}) or {}
            if str(replay.get("status") or "").upper() != "COMPLETED" \
                    or str(replay.get("plan_digest") or "") != str(digest):
                self.add("P1", "REPLAY_REQUIRED", "EXECUTION/REPLAY.json",
                         "PLAN_MIGRATION replay has not completed for the current plan.",
                         "Run onepack.py replay --write after the rewind.")
        approval_ref = str(migration.get("approval_ref") or "")
        if approval_ref:
            if (Path(approval_ref).is_absolute() or ".." in approval_ref.split("/")
                    or "\\" in approval_ref
                    or not (self.root / approval_ref).is_file()):
                self.add("P1", "PLAN_MIGRATION_APPROVAL", approval_ref,
                         "Migration approval_ref is outside the package or missing.",
                         "Keep the approval record inside the package.")
            else:
                approval = load(self.root / approval_ref, {}) or {}
                if str(approval.get("status") or "").upper() not in {"APPROVED", "GRANTED", "APPLIED"}:
                    self.add("P1", "PLAN_MIGRATION_APPROVAL", approval_ref,
                             "Migration approval record is missing or not approved.",
                             "Attach an independent approval tied to the old plan digest.")
        if migration.get("to_plan_digest") and str(migration["to_plan_digest"]) != str(digest):
            self.add("P1", "PLAN_MIGRATION_TARGET", "EXECUTION/PLAN_MIGRATION.json",
                     "PLAN_MIGRATION.to_plan_digest does not match the effective plan.",
                     "Rebind the migration record to the current plan digest.")
        stale = sorted(rel for rel, val in refs.items() if str(val) != str(digest))
        if stale:
            self.add("P1", "PLAN_MIGRATION_NOT_REBOUND", "EXECUTION/PLAN_MIGRATION.json",
                     f"Plan migrated but these bindings still point to an old digest: {', '.join(stale[:8])}.",
                     "Rebind state/handoff/authorization/tasks to the new plan digest.")

    def check_evidence_slots(self):
        if not self.generated:
            self._skip("non-generated package")
            return
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        for g in acc.get("gates") or []:
            if not isinstance(g, dict):
                continue
            gid = g.get("gate_id") or "<gate>"
            if not g.get("oracle"):
                self.add("P1", "EVIDENCE_NO_ORACLE", f"EXECUTION/ACCEPTANCE.json#{gid}", "Acceptance gate has no oracle.", "Record the authoritative postcondition/readback.")
            if not g.get("required_artifacts"):
                self.add("P1", "EVIDENCE_NO_ARTIFACTS", f"EXECUTION/ACCEPTANCE.json#{gid}", "Acceptance gate has no required artifacts.", "Name the run/trace/DB/Provider evidence.")
        self.checked.append("evidence-slots")

    def check_system_gates(self, starts, tasks):
        if not self.generated:
            self._skip("non-generated package")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        gates = plan.get("system_gates") or []
        sys_tasks = [t for t in tasks if t.get("verification_scope") == "SYSTEM" or t.get("acceptance_layer")]
        if gates and not sys_tasks:
            self.add("P1", "SYSTEM_GATE_MISSING", "construction/effective-plan.json",
                     "system_gates declared but no SYSTEM Task was generated.", "Generate one Task per system gate; do not hide system verification in every domain Task.")
        for t in sys_tasks:
            if not t.get("acceptance_layer"):
                self.add("P1", "SYSTEM_GATE_NO_LAYER", t["task_id"], "SYSTEM Task has no acceptance_layer.", "Use LOCAL_FRESH/STAGING_FULL/RC_INDEPENDENT/PRODUCTION_SMOKE/MIGRATION_RECOVERY.")
            elif str(t.get("acceptance_layer")).upper() not in quality_rules.E2E_LAYERS:
                self.add("P1", "SYSTEM_GATE_BAD_LAYER", t["task_id"], f"Unknown system gate layer {t.get('acceptance_layer')!r}.", "Use a known E2E layer.")
            if not t.get("test_paths"):
                self.add("P1", "SYSTEM_GATE_NO_TESTS", t["task_id"], "SYSTEM Task has no test paths.", "Bind real stage tests; acceptance IDs alone are not tests.")
            if not t.get("quality_selection"):
                self.add("P2", "SYSTEM_GATE_QUALITY_UNDECLARED", t["task_id"],
                         "SYSTEM Task has no quality_selection.", "Declare the evidence families/host or a factual N/A.")
            if not t.get("environment_permission"):
                self.add("P2", "SYSTEM_GATE_ENVIRONMENT_UNDECLARED", t["task_id"],
                         "SYSTEM Task has no environment declaration.",
                         "Name the local/staging/RC/production environment instead of a default.")
        sys_start_ids = {t["start_id"] for t in sys_tasks}
        for sid in sys_start_ids:
            start = next((s for s in starts if s["start_id"] == sid), None)
            if start and not start["depends_on"]:
                self.add("P1", "SYSTEM_GATE_NO_DEP", sid, "System verification START has no dependency on the domain chain.", "Depend on the domain STARTs/Tasks it verifies.")
        if not gates:
            shape = load(self.root / "EXECUTION/SHAPE.json", {}) or {}
            dep = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
            applicability = str(shape.get("deployment_applicability") or dep.get("applicability") or "").upper()
            if applicability == "REQUIRED":
                self.add("P1", "SYSTEM_GATE_MISSING", "construction/effective-plan.json",
                         "Deployment is REQUIRED but the plan has no system_gates.",
                         "Add local fresh/staging/RC/production gates, or change applicability with evidence.")
        self.checked.append("system-gates")

    def check_coverage(self, tasks):
        cases = [g for g in (load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}).get("gates", []) if isinstance(g, dict)]
        rows = []
        cov = load(self.root / "EXECUTION/COVERAGE.json", {}) or {}
        rows = [r for r in (cov.get("requirements") or []) if isinstance(r, dict)]
        if not rows and self.generated:
            plan = load(self.root / "construction/effective-plan.json", {}) or {}
            rows = [r for r in (plan.get("coverage") or []) if isinstance(r, dict)]
        if not rows:
            if self.generated:
                self.add("P1", "COVERAGE_MISSING", "EXECUTION/COVERAGE.json", "Generated package has no coverage rows.", "Map every MUST/source to a Task/START/case.")
            return
        task_ids = {t["task_id"] for t in tasks}
        case_ids = {str(c.get("gate_id") or c.get("case_id")) for c in cases if isinstance(c, dict)}
        seen = set()
        for row in rows:
            src = str(row.get("source_id") or row.get("statement_id") or "")
            tid = row.get("task_id")
            if not src:
                self.add("P1", "COVERAGE_NO_SOURCE", "EXECUTION/COVERAGE.json", "Coverage row without source_id.", "Bind the PRD/source statement.")
            elif src in seen:
                self.add("P1", "COVERAGE_DUPLICATE", "EXECUTION/COVERAGE.json", f"Duplicate coverage source {src}.", "Keep one responsible row per source.")
            seen.add(src)
            if not tid or (task_ids and tid not in task_ids):
                self.add("P0", "COVERAGE_UNKNOWN_TASK", "EXECUTION/COVERAGE.json", f"{src}: unknown Task {tid!r}.", "Fix the owner Task.")
            if not row.get("case_ids") and str(row.get("class") or "").upper() != "REFERENCE":
                self.add("P1", "COVERAGE_NO_CASE", "EXECUTION/COVERAGE.json", f"{src}: no case_ids.", "Bind at least one acceptance case.")
            if self.generated:
                for cid in row.get("case_ids") or []:
                    if str(cid) not in case_ids:
                        self.add("P1", "COVERAGE_UNKNOWN_CASE", "EXECUTION/COVERAGE.json", f"{src}: unknown case {cid}.", "Bind the case to ACCEPTANCE.")
        self.checked.append("coverage")

    def check_coverage_bindings(self, tasks):
        """Statement -> Task/case/gate bindings are a first-class view.

        The frozen source ledgers are never written by the compiler; this view
        proves each covered clause has a planned Task and a real acceptance
        gate, and that a generated per-MUST/TECH_DESIGN gate exists exactly
        once for every MUST.
        """
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("coverage-bindings")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        compiler = plan.get("compiler") if isinstance(plan.get("compiler"), dict) else {}
        new_style = bool(plan.get("source_mode") or compiler.get("source_mode"))
        path = self.root / "EXECUTION/COVERAGE_BINDINGS.json"
        if not path.is_file():
            if new_style:
                self.add("P1", "COVERAGE_BINDINGS_MISSING", "EXECUTION/COVERAGE_BINDINGS.json",
                         "The compiled package has no statement binding view.",
                         "Rebuild with build_onepack.py --write.")
            self.checked.append("coverage-bindings")
            return
        doc = load(path, {})
        if not isinstance(doc, dict):
            self.add("P1", "COVERAGE_BINDINGS_INVALID", "EXECUTION/COVERAGE_BINDINGS.json",
                     "Binding view is not a JSON object.", "Rebuild the package.")
            self.checked.append("coverage-bindings")
            return
        plan_digest = str(plan.get("plan_digest") or "")
        if str(doc.get("plan_digest") or "") != plan_digest:
            self.add("P1", "COVERAGE_BINDINGS_STALE", "EXECUTION/COVERAGE_BINDINGS.json",
                     "Binding view does not match the compiled plan digest.",
                     "Rebuild the package; do not edit the binding view in place.")
        rows = {}
        for row in doc.get("bindings") or []:
            if not isinstance(row, dict):
                continue
            sid = str(row.get("statement_id") or "")
            if not sid or sid in rows:
                self.add("P1", "COVERAGE_BINDING_DUPLICATE", "EXECUTION/COVERAGE_BINDINGS.json",
                         f"duplicate/blank statement {sid!r}.", "Keep one binding row per clause.")
                continue
            rows[sid] = row
        cov = load(self.root / "EXECUTION/COVERAGE.json", {}) or {}
        coverage = [r for r in (cov.get("requirements") or []) if isinstance(r, dict)]
        if not coverage:
            coverage = [r for r in (plan.get("coverage") or []) if isinstance(r, dict)]
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gate_ids = {str(g.get("gate_id") or g.get("acceptance_id"))
                    for g in (acc.get("gates") or []) if isinstance(g, dict)}
        for row in coverage:
            sid = str(row.get("source_id") or "")
            binding = rows.get(sid)
            if not binding:
                self.add("P1", "COVERAGE_BINDING_MISSING", "EXECUTION/COVERAGE_BINDINGS.json",
                         f"{sid}: covered clause has no binding row.",
                         "Regenerate the binding view from the plan.")
                continue
            if str(binding.get("task_id") or "") != str(row.get("task_id") or ""):
                self.add("P1", "COVERAGE_BINDING_TASK", "EXECUTION/COVERAGE_BINDINGS.json",
                         f"{sid}: Task differs from coverage.", "Rebuild; do not hand-edit bindings.")
            gates = [str(g) for g in (binding.get("gate_ids") or [])]
            if not gates and str(binding.get("class") or "").upper() != "REFERENCE":
                self.add("P1", "COVERAGE_BINDING_NO_GATE", "EXECUTION/COVERAGE_BINDINGS.json",
                         f"{sid}: no acceptance gate.", "Bind a real gate or add the per-MUST gate.")
            for gid in gates:
                if gid not in gate_ids:
                    self.add("P1", "COVERAGE_BINDING_UNKNOWN_GATE", "EXECUTION/COVERAGE_BINDINGS.json",
                             f"{sid}:{gid}.", "Use a gate that exists in ACCEPTANCE.")
            if (str(binding.get("class") or "").upper() == "MUST"
                    and plan.get("per_must_gates") is True):
                generated = [str(g) for g in (binding.get("generated_gate_ids") or [])]
                if len(generated) != 1:
                    self.add("P1", "COVERAGE_BINDING_GATE_COUNT", "EXECUTION/COVERAGE_BINDINGS.json",
                             f"{sid}: {len(generated)} generated gates for one MUST.",
                             "Generate exactly one stable M/TD gate per clause.")
                for gid in generated:
                    gate_row = next((g for g in acc.get("gates") or []
                                     if isinstance(g, dict)
                                     and str(g.get("gate_id") or g.get("acceptance_id")) == gid), {})
                    if str(gate_row.get("statement_id") or "") != sid:
                        self.add("P1", "COVERAGE_BINDING_GATE_MISMATCH",
                                 "EXECUTION/COVERAGE_BINDINGS.json",
                                 f"{sid}: generated gate {gid} belongs to another statement.",
                                 "Rebuild the binding view; do not swap gates.")
        if str(plan.get("local_gate_policy") or "").upper() == "REQUIRED":
            for gate in acc.get("gates") or []:
                if not isinstance(gate, dict):
                    continue
                aid = str(gate.get("gate_id") or gate.get("acceptance_id") or "")
                if (aid.startswith("AC-") and not aid.endswith("-LOCAL")
                        and str(gate.get("layer") or "").upper() != "TASK_FOCUSED"
                        and f"{aid}-LOCAL" not in gate_ids):
                    self.add("P1", "AC_LOCAL_MISSING", "EXECUTION/ACCEPTANCE.json",
                             f"{aid} has no local counterpart.",
                             "Declare local.command/task_id and rebuild; non-local cluster cases need a local gate.")
        for gate in acc.get("gates") or []:
            if not isinstance(gate, dict):
                continue
            aid = str(gate.get("gate_id") or gate.get("acceptance_id") or "")
            if not aid.endswith("-LOCAL"):
                continue
            base_id = str(gate.get("base_case_id") or "")
            base_gate = next((g for g in acc.get("gates") or []
                              if isinstance(g, dict)
                              and str(g.get("gate_id") or g.get("acceptance_id")) == base_id), {})
            base_task = str(base_gate.get("task_id") or ((base_gate.get("task_ids") or [""])[0]))
            local_task = str(gate.get("task_id") or ((gate.get("task_ids") or [""])[0]))
            if base_gate and base_task != local_task:
                self.add("P1", "AC_LOCAL_TASK_MISMATCH", aid,
                         "Local counterpart and base case belong to different Tasks.",
                         "Keep the local gate on the same Task as its base case.")
            if (str(gate.get("layer") or "").upper() != "TASK_FOCUSED"
                    or str(gate.get("first_run_due") or "").upper() != "TASK"):
                self.add("P1", "AC_LOCAL_LAYER", "EXECUTION/ACCEPTANCE.json",
                         f"{aid}: layer={gate.get('layer')!r} due={gate.get('first_run_due')!r}.",
                         "A local counterpart runs at TASK layer before any remote stage.")
        mode = self.source_mode()
        if mode in {"TECH_DESIGN_ONLY", "DUAL"}:
            _, td_source = self.source_index_doc("TECH_DESIGN")
            if td_source is not None:
                td = build_source_index.plan_view(td_source, "TECH_DESIGN")
            else:
                td_path = self.root / "EXECUTION/TECH_DESIGN_INDEX.json"
                td = load(td_path, {}) if td_path.is_file() else {}
            statements = td.get("statements") if isinstance(td, dict) else []
            musts = {str(row.get("statement_id")) for row in (statements or [])
                     if isinstance(row, dict)
                     and str(row.get("class") or "").upper() == "MUST"
                     and row.get("statement_id")}
            if not musts:
                self.add("P1", "TECH_DESIGN_INDEX_EMPTY", "EXECUTION/TECH_DESIGN_INDEX.json",
                         "TECH_DESIGN source mode has no MUST statements to close.",
                         "Rebuild the technical-design index; a source with no MUST is not a contract.")
            plan_cov = {str(row.get("source_id")) for row in (plan.get("coverage") or [])
                        if isinstance(row, dict)
                        and str(row.get("class") or "").upper() == "MUST"}
            exec_cov = {str(row.get("source_id")) for row in coverage
                        if str(row.get("class") or "").upper() == "MUST"}
            bound = {sid for sid, row in rows.items()
                     if str(row.get("source_kind") or "").upper() == "TECH_DESIGN"
                     and str(row.get("class") or "").upper() == "MUST"}
            for sid in sorted(musts):
                missing = []
                if sid not in plan_cov:
                    missing.append("plan coverage")
                if sid not in exec_cov:
                    missing.append("EXECUTION/COVERAGE")
                if sid not in bound:
                    missing.append("COVERAGE_BINDINGS")
                if missing:
                    self.add("P1", "COVERAGE_STATEMENT_OMITTED",
                             "EXECUTION/COVERAGE.json",
                             f"{sid}: TECH_DESIGN MUST is absent from {missing}.",
                             "Every MUST keeps its Task/case/gate coverage; do not drop the clause.")
            for sid in sorted(bound - musts):
                self.add("P1", "COVERAGE_BINDING_ORPHAN", "EXECUTION/COVERAGE_BINDINGS.json",
                         f"{sid}: binding has no TECH_DESIGN MUST statement.",
                         "Remove the binding or restore the statement it claims to close.")
        self.checked.append("coverage-bindings")

    def check_ux_page_contract(self, tasks):
        """Live page contract: eight states, PAGE gate and component/token refs."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("ux-page-contract")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if self._legacy_plan(plan):
            self.checked.append("ux-page-contract")
            return
        path = self.root / "MODEL/pages.json"
        if not path.is_file():
            self.checked.append("ux-page-contract")
            return
        pages_doc = load(path, {}) or {}
        pages = [p for p in (pages_doc.get("pages") or []) if isinstance(p, dict)]
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gates = {str(g.get("gate_id") or g.get("acceptance_id")): g
                 for g in (acc.get("gates") or []) if isinstance(g, dict)}
        components_doc = load(self.root / "MODEL/components.json", {}) or {}
        components = {str(c.get("component_id")): c for c in (components_doc.get("components") or [])
                      if isinstance(c, dict)}
        tokens_doc = load(self.root / "MODEL/tokens.json", {}) or {}
        tokens = tokens_doc.get("tokens") if isinstance(tokens_doc.get("tokens"), dict) else {}
        strict = plan.get("hardening") is True
        page_gates_enabled = plan.get("ux_page_gates") is not False
        if strict and not page_gates_enabled and not str(plan.get("ux_page_gates_reason") or "").strip():
            self.add("P1", "UX_PAGE_GATES_DISABLED", "construction/effective-plan.json",
                     "Hardened UI pages disable PAGE gates without a reason.",
                     "Enable PAGE gates or record a factual ux_page_gates_reason.")
        for page in pages:
            pid = str(page.get("page_id") or "")
            contract = page.get("state_contract") if isinstance(page.get("state_contract"), dict) else {}
            if strict and not contract:
                self.add("P1", "UX_STATE_CONTRACT_MISSING", f"MODEL/pages.json#{pid}",
                         "Hardened page has no eight-state contract.",
                         "Declare state_contract with all eight observable states.")
            states = contract.get("states") if isinstance(contract.get("states"), dict) else {}
            if contract:
                missing = [s for s in model_check.UX_STATES if s not in states]
                if missing:
                    self.add("P1", "UX_STATE_GAP", f"MODEL/pages.json#{pid}",
                             f"missing states {missing}.", "Cover every state or mark N/A with a reason.")
                for name, row in states.items():
                    if not isinstance(row, dict):
                        continue
                    if str(row.get("applicability") or "").upper() in {"N/A", "NA", "NOT_APPLICABLE"}:
                        if not str(row.get("na_reason") or "").strip():
                            self.add("P1", "UX_STATE_NA_REASON", f"MODEL/pages.json#{pid}#{name}",
                                     "N/A state has no reason.", "State the factual reason.")
                        continue
                    case_id = str(row.get("case_id") or "")
                    if case_id and case_id not in gates:
                        self.add("P1", "UX_STATE_CASE_UNKNOWN", f"MODEL/pages.json#{pid}#{name}",
                                 f"case_id={case_id!r} is not an acceptance gate.",
                                 "Register the state case in EXECUTION/ACCEPTANCE.json.")
            page_gate = page.get("gate") if isinstance(page.get("gate"), dict) else None
            aid = (pid if pid.startswith("PAGE-")
                   else (f"PAGE-{pid}" if pid.startswith("P-") else f"PAGE-P-{pid}"))
            if page_gate is not None and not page_gates_enabled:
                self.add("P1", "UX_PAGE_GATE_DECLARED_DISABLED", aid,
                         "The page declares an executable gate while PAGE gates are disabled.",
                         "Enable PAGE gates or remove the declared page.gate; a reason cannot neutralize a declared test.")
            materialized = gates.get(aid)
            if strict and page_gates_enabled and page_gate is None:
                self.add("P1", "UX_PAGE_GATE_MISSING", f"MODEL/pages.json#{pid}",
                         "Hardened page has no executable PAGE gate.",
                         "Declare page.gate with actor/viewport/axe/keyboard/touch.")
            if page_gate is not None and page_gates_enabled and materialized is None:
                self.add("P1", "UX_PAGE_GATE_NOT_MATERIALIZED", aid,
                         "Page gate was declared but not generated.",
                         "Rebuild with build_onepack.py --write.")
            if materialized is not None:
                for key in ("page_actor", "viewport", "axe", "keyboard", "touch"):
                    if materialized.get(key) in (None, "", []):
                        self.add("P1", "UX_PAGE_GATE_FIELD", aid, f"{key} is missing.",
                                 "Regenerate the PAGE gate from the page contract.")
                for key in ("browsers", "viewports", "locators", "expected_visible_state",
                            "axe_scope", "keyboard_sequence", "touch_target_px"):
                    if materialized.get(key) in (None, "", []):
                        self.add("P1", "UX_PAGE_GATE_CONTRACT_FIELD", aid,
                                 f"{key} is missing from the materialized PAGE gate.",
                                 "Carry the page's declared UX fields into the gate; do not drop them.")
                expected_state = str(materialized.get("expected_visible_state") or "")
                oracle = str(materialized.get("oracle") or "")
                locators = materialized.get("locators") if isinstance(materialized.get("locators"), dict) else {}
                if expected_state and expected_state not in oracle:
                    self.add("P1", "UX_PAGE_ORACLE_INERT", aid,
                             f"PAGE oracle does not assert expected_visible_state={expected_state!r}.",
                             "Make the page gate assert the declared visible state.")
                if locators and not any(str(k) in oracle or str(v) in oracle for k, v in locators.items()):
                    self.add("P1", "UX_PAGE_ORACLE_INERT", aid,
                             "PAGE oracle does not reference any declared locator.",
                             "Make the page gate assert a real locator, not a generic statement.")
                page_viewports = {str(x) for x in (page.get("viewports") or []) if str(x)}
                gate_viewports = {str(x) for x in (materialized.get("viewports") or []) if str(x)}
                if page_viewports and not page_viewports <= gate_viewports:
                    self.add("P1", "UX_PAGE_VIEWPORT_UNBOUND", aid,
                             f"PAGE gate lacks viewports {sorted(page_viewports - gate_viewports)}.",
                             "Carry the page viewport matrix into the gate.")
                page_browsers = {str(x) for x in (page.get("browsers") or []) if str(x)}
                gate_browsers = {str(x) for x in (materialized.get("browsers") or []) if str(x)}
                if page_browsers and not page_browsers <= gate_browsers:
                    self.add("P1", "UX_PAGE_BROWSER_UNBOUND", aid,
                             f"PAGE gate lacks browsers {sorted(page_browsers - gate_browsers)}.",
                             "Carry the page browser matrix into the gate.")
                state_cases = {str(x) for x in (materialized.get("state_case_ids") or [])}
                for name, row in states.items():
                    if not isinstance(row, dict) or str(row.get("applicability") or "").upper() in {
                            "N/A", "NA", "NOT_APPLICABLE"}:
                        continue
                    cid = str(row.get("case_id") or "")
                    if cid and cid not in state_cases:
                        self.add("P1", "UX_PAGE_GATE_STATE", aid,
                                 f"{name}: case {cid!r} is not bound to the page gate.",
                                 "Bind every non-N/A state case into PAGE-P.")
            refs = [str(x) for x in (page.get("component_refs") or []) if str(x)]
            if components_doc and components:
                for ref in refs:
                    if ref not in components:
                        self.add("P1", "UX_COMPONENT_UNKNOWN", f"MODEL/pages.json#{pid}",
                                 f"component_ref={ref!r}.", "Declare the component or remove the ref.")
            elif strict and refs:
                self.add("P1", "UX_COMPONENTS_MISSING", "MODEL/components.json",
                         "Pages reference components but no catalog exists.",
                         "Add the reviewed component catalog.")
        pairs = tokens_doc.get("contrast_pairs") if isinstance(tokens_doc.get("contrast_pairs"), list) else []
        for index, pair in enumerate(pairs):
            if not isinstance(pair, dict):
                continue
            fg = tokens.get(str(pair.get("foreground") or ""))
            bg = tokens.get(str(pair.get("background") or ""))
            actual = model_check.contrast_ratio(str(fg or ""), str(bg or ""))
            usage = str(pair.get("usage") or "text").lower()
            threshold = 3.0 if usage in {"control", "ui", "graphic"} else 4.5
            if actual is not None and actual + 0.05 < threshold:
                self.add("P1", "UX_CONTRAST_LOW", "MODEL/tokens.json",
                         f"pair {index}: ratio={actual:.2f} < {threshold}.",
                         "Raise the contrast or change the token pair.")
        self.checked.append("ux-page-contract")

    def check_ux_design_contract(self, tasks):
        """UX design source/system/baseline/skill adoption for hardened UI."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("ux-design-contract")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        ui_tasks = [t for t in tasks if quality_rules.is_ui_task(t)]
        if not ui_tasks:
            self.checked.append("ux-design-contract")
            return
        if not plan.get("hardening"):
            self.add("P1", "UX_HARDENING_REQUIRED", "ux_design_contract",
                     "UI Tasks exist in a non-hardened package; UX contract checks are disabled.",
                     "Set hardening=true and declare the UX design contract, or remove UI Tasks.")
            self.checked.append("ux-design-contract")
            return
        contract = plan.get("ux_design_contract") if isinstance(plan.get("ux_design_contract"), dict) else {}
        if not contract:
            self.add("P1", "UX_CONTRACT_MISSING", "ux_design_contract",
                     "UI Tasks exist but no UX design contract was declared.",
                     "Declare design inputs, design system/tokens/components, baseline and skill adoption.")
            self.checked.append("ux-design-contract")
            return
        applicability = str(contract.get("applicability") or "").upper()
        if applicability not in {"REQUIRED", "CONDITIONAL", "NOT_APPLICABLE"}:
            self.add("P1", "UX_CONTRACT_APPLICABILITY", "ux_design_contract",
                     f"applicability={applicability or 'MISSING'}.", "Use REQUIRED/CONDITIONAL/NOT_APPLICABLE.")
        if applicability == "NOT_APPLICABLE":
            self.add("P1", "UX_CONTRACT_NA_WITH_UI", "ux_design_contract",
                     "UX contract is N/A but UI Tasks exist.", "Declare REQUIRED or remove the UI Tasks.")
        inputs = [x for x in (contract.get("design_inputs") or []) if isinstance(x, dict)]
        if not inputs:
            self.add("P1", "UX_DESIGN_SOURCE_MISSING", "ux_design_contract",
                     "No design inputs were analyzed.", "Record PRD UX/design system/tokens/prototype/figma/existing code or brand source.")
        valid_kinds = {"PRD_UX", "DESIGN_PASS", "DESIGN_SYSTEM", "TOKENS", "FIGMA", "PROTOTYPE",
                       "SCREENSHOT", "EXISTING_CODE", "BRAND", "EXTERNAL_SKILL"}
        usable = 0
        project_usable = 0
        external_candidates = set()
        for item in inputs:
            iid = str(item.get("input_id") or item.get("kind") or "input")
            kind = str(item.get("kind") or "").upper()
            status = str(item.get("status") or "").upper()
            authority = str(item.get("authority") or "").upper()
            if kind not in valid_kinds:
                self.add("P1", "UX_DESIGN_INPUT_KIND", iid, f"Unknown design input kind {kind!r}.", "Use a declared input kind.")
            if authority and authority not in {"AUTHORITATIVE", "EVIDENCE", "REFERENCE"}:
                self.add("P2", "UX_DESIGN_INPUT_AUTHORITY", iid, f"Unknown authority {authority!r}.", "Use AUTHORITATIVE/EVIDENCE/REFERENCE.")
            if not item.get("source"):
                self.add("P2", "UX_DESIGN_INPUT_SOURCE", iid, "Design input has no source.", "Cite PRD/file/URL/version.")
            if status not in {"USED", "PARTIAL", "REJECTED", "NOT_AVAILABLE"}:
                self.add("P2", "UX_DESIGN_INPUT_STATUS", iid, f"Unknown status {status!r}.", "Use USED/PARTIAL/REJECTED/NOT_AVAILABLE.")
            if kind == "EXTERNAL_SKILL":
                candidate = str(item.get("candidate_id") or "").strip()
                if not candidate:
                    self.add("P2", "UX_DESIGN_INPUT_CANDIDATE", iid,
                             "EXTERNAL_SKILL input has no candidate_id.", "Bind the candidate identity.")
                else:
                    external_candidates.add(candidate)
            if kind == "DESIGN_PASS":
                if not item.get("review_role"):
                    self.add("P2", "UX_DESIGN_PASS_REVIEWER", iid,
                             "DESIGN_PASS has no independent review role.", "Bind UX_DESIGN/REVIEWER_AGENT; not the end user.")
                src = str(item.get("source") or "")
                locator = str(item.get("source_locator") or item.get("design_pass_ref") or "")
                digest = str(item.get("digest") or "")
                if not (locator or digest):
                    self.add("P1", "UX_DESIGN_PASS_SOURCE_UNPROVEN", iid,
                             "DESIGN_PASS has no source_locator/digest.",
                             "Attach the design pass artifact locator and digest; a label is not evidence.")
                if locator and not locator.startswith(("http://", "https://", "PRD")) and not (self.root / locator).exists():
                    self.add("P1", "UX_DESIGN_PASS_SOURCE_MISSING", iid,
                             f"DESIGN_PASS locator {locator!r} does not exist.", "Attach the real design pass artifact.")
                if src and not src.startswith(("http://", "https://")) and (
                        src.startswith(("./", "/", "CURRENT_SPEC/", "docs/", "src/", "tests/", "evidence/"))
                        and not (self.root / src).exists()):
                    self.add("P1", "UX_DESIGN_PASS_SOURCE_MISSING", iid,
                             f"DESIGN_PASS source {src!r} does not exist.", "Attach the design pass artifact or correct the source.")
            if status in {"USED", "PARTIAL"}:
                usable += 1
                if kind != "EXTERNAL_SKILL":
                    project_usable += 1
        if not usable:
            self.add("P1", "UX_DESIGN_SOURCE_MISSING", "ux_design_contract",
                     "All design inputs are rejected or unavailable.", "Analyze and supplement a real design source/design pass.")
        if usable and not project_usable:
            self.add("P1", "UX_PROJECT_DESIGN_SOURCE_MISSING", "ux_design_contract",
                     "Only external references are marked usable; no project design source/design pass.",
                     "Ingest PRD/design system/tokens/existing code, or run and record a DESIGN_PASS.")
        ds = contract.get("design_system") if isinstance(contract.get("design_system"), dict) else {}
        tokens_ref = str(ds.get("tokens_ref") or "")
        components_ref = str(ds.get("components_ref") or "")
        if not ds or not tokens_ref or not components_ref:
            self.add("P1", "UX_DESIGN_SYSTEM_MISSING", "ux_design_contract",
                     "Design system lacks tokens_ref/components_ref.",
                     "Bind the project design tokens and component inventory, or run a design pass.")
        missing_meta = [k for k in ("themes", "locales", "breakpoints", "a11y") if not ds.get(k)]
        if missing_meta:
            self.add("P2", "UX_DESIGN_SYSTEM_METADATA", "ux_design_contract",
                     f"design_system lacks {missing_meta}.", "Declare themes/locales/breakpoints/a11y for the UI surfaces.")
        for label, ref in (("tokens", tokens_ref), ("components", components_ref)):
            if ref and not ref.startswith(("http://", "https://")) and not (self.root / ref).exists():
                self.add("P2", f"UX_{label.upper()}_REF_MISSING", ref,
                         f"{label} reference does not exist in the package.", "Add the real file/artifact or correct the ref.")
        baseline = contract.get("baseline") if isinstance(contract.get("baseline"), dict) else {}
        bstatus = str(baseline.get("status") or "").upper()
        if bstatus not in {"PROPOSED", "APPROVED", "MISSING"}:
            self.add("P1", "UX_BASELINE_STATUS", "ux_design_contract",
                     f"baseline.status={bstatus or 'MISSING'}.", "Use PROPOSED/APPROVED/MISSING.")
        elif bstatus == "MISSING":
            self.add("P1", "UX_BASELINE_MISSING", "ux_design_contract",
                     "No design baseline was proposed/approved.", "Run a design pass and bind a baseline; do not leave UI to chance.")
        elif not baseline.get("baseline_id") or not baseline.get("source"):
            self.add("P1", "UX_BASELINE_INCOMPLETE", "ux_design_contract",
                     "Baseline lacks id/source.", "Bind the design direction/source and baseline id.")
        review_role = str(baseline.get("review_role") or "").upper()
        if bstatus in {"PROPOSED", "APPROVED"} and not review_role:
            self.add("P2", "UX_BASELINE_REVIEWER", "ux_design_contract",
                     "Baseline has no independent review role.", "Use UX_DESIGN/REVIEWER_AGENT; not the end user.")
        elif review_role in {"USER", "HUMAN", "CUSTOMER", "OWNER"}:
            self.add("P1", "UX_BASELINE_REVIEWER_INVALID", "ux_design_contract",
                     f"Baseline reviewer role {review_role} is the end user.", "Use an independent reviewer/vision agent.")
        if bstatus == "APPROVED" and not (baseline.get("approval_ref") or baseline.get("review_evidence")):
            self.add("P1", "UX_BASELINE_APPROVAL_UNPROVEN", "ux_design_contract",
                     "Baseline is APPROVED without approval/review evidence.", "Attach the independent review/approval receipt.")
        adoption = [x for x in (contract.get("skill_adoption") or []) if isinstance(x, dict)]
        if not adoption and not contract.get("no_external_skill_reason"):
            self.add("P2", "UX_SKILL_ANALYSIS_MISSING", "ux_design_contract",
                     "No UI skill/design-system adoption analysis.", "Record the decision, or why existing design system/components suffice.")
        adoption_ids = {str(a.get("candidate_id") or a.get("id") or "") for a in adoption}
        if external_candidates - adoption_ids:
            self.add("P1", "UX_SKILL_DECISION_MISSING", "ux_design_contract",
                     f"EXTERNAL_SKILL inputs lack adoption rows: {sorted(external_candidates - adoption_ids)[:6]}.",
                     "Record candidate → decision → artifact/runtime evidence for each input.")
        for a in adoption:
            cid = str(a.get("candidate_id") or a.get("id") or "candidate")
            decision = str(a.get("decision") or a.get("status") or "").upper()
            if not a.get("problem_id") or not a.get("source"):
                self.add("P2", "UX_SKILL_FIELD", cid, "Skill adoption lacks problem/source.", "Record the gap and source/version.")
            allowed_decision = {"REUSE_EXISTING", "DISCOVERED", "EVALUATED", "SELECTED",
                                "INSTALLED", "READ", "INSTALLED_AND_PROBED", "READ_AND_USED",
                                "INVOKED", "ADOPTED_IN_DECISION", "ADOPTED_IN_ARTIFACT",
                                "VERIFIED_IN_RUNTIME", "REJECTED", "DEFERRED", "FAILED"}
            if decision not in allowed_decision:
                self.add("P1", "UX_SKILL_DECISION", cid, f"Unknown skill decision {decision!r}.", "Use the 02.3 adoption chain.")
            if decision in {"REJECTED", "DEFERRED", "FAILED"} and not a.get("reason"):
                self.add("P2", "UX_SKILL_REASON", cid, f"{decision} has no reason.", "Record why the candidate was rejected/deferred/failed.")
            if decision == "ADOPTED_IN_DECISION" and not (a.get("decision_ref") or a.get("decision_id")):
                self.add("P1", "UX_SKILL_DECISION_REF_MISSING", cid,
                         "ADOPTED_IN_DECISION has no decision reference.", "Bind the design decision and verification condition.")
            if decision == "ADOPTED_IN_ARTIFACT" and not a.get("artifact"):
                self.add("P1", "UX_SKILL_ARTIFACT_MISSING", cid, "Adopted skill has no artifact.", "Bind the actual component/token/file.")
            elif decision == "ADOPTED_IN_ARTIFACT" and not self.artifact_ref_ok(a.get("artifact")):
                self.add("P1", "UX_SKILL_ARTIFACT_MISSING", cid, "Adopted artifact does not exist.", "Bind the real project artifact.")
            if decision == "VERIFIED_IN_RUNTIME":
                if not (a.get("artifact") and a.get("runtime_evidence")):
                    self.add("P1", "UX_SKILL_RUNTIME_UNPROVEN", cid,
                             "Skill is VERIFIED_IN_RUNTIME without artifact/runtime evidence.",
                             "Run it in the project and attach the real evidence.")
                elif not self.artifact_ref_ok(a.get("artifact")) or not self.runtime_evidence_ok(a.get("runtime_evidence")):
                    self.add("P1", "UX_SKILL_RUNTIME_UNPROVEN", cid,
                             "Skill runtime evidence is not a real artifact/run receipt.",
                             "Bind the actual project artifact and a run/receipt with run_id + result.")
            if decision in {"DISCOVERED", "EVALUATED", "SELECTED", "INSTALLED", "READ",
                            "INSTALLED_AND_PROBED", "READ_AND_USED", "INVOKED"}:
                self.add("P2", "UX_SKILL_NOT_ADOPTED", cid,
                         f"Skill is only {decision}; it is not part of the UI.", "Use/adapt it, or record REJECTED/REUSE_EXISTING.")
        cap = plan.get("capability_contract") if isinstance(plan.get("capability_contract"), dict) else {}
        cap_status = {}
        for row in (cap.get("adoption") or []):
            if isinstance(row, dict):
                cap_status[str(row.get("candidate_id") or row.get("id") or "")] = str(
                    row.get("adoption_status") or row.get("status") or "").upper()
        for a in adoption:
            cid = str(a.get("candidate_id") or a.get("id") or "")
            decision = str(a.get("decision") or a.get("status") or "").upper()
            if decision in {"ADOPTED_IN_DECISION", "ADOPTED_IN_ARTIFACT", "VERIFIED_IN_RUNTIME"}:
                if cap_status.get(cid) in {"REJECTED", "DEFERRED", "FAILED"}:
                    self.add("P1", "UX_SKILL_CAPABILITY_CONFLICT", cid,
                             "UX contract adopts a candidate rejected/deferred in capability_contract.",
                             "Use one candidate ledger; reconcile the decision before claiming adoption.")
        policy = plan.get("ui_construction_policy") if isinstance(plan.get("ui_construction_policy"), dict) else {}
        missing_policy = [k for k in ("authority", "framework", "design_system", "reuse_order", "acceptance")
                          if not policy.get(k)]
        if missing_policy:
            self.add("P1", "UI_POLICY_FIELD", "ui_construction_policy",
                     f"UI construction policy lacks {missing_policy}.",
                     "Declare authority/framework/design_system/reuse_order/acceptance.")
        acceptance = policy.get("acceptance") if isinstance(policy.get("acceptance"), dict) else {}
        if acceptance and acceptance.get("never_assume_pass") is not True:
            self.add("P2", "UI_POLICY_NEVER_ASSUME_PASS", "ui_construction_policy",
                     "UI policy does not set acceptance.never_assume_pass=true.",
                     "Never assume UI acceptance without evidence.")
        ext = policy.get("external_skill") if isinstance(policy.get("external_skill"), dict) else {}
        mandatory = ext.get("mandatory")
        if mandatory is not None and not isinstance(mandatory, bool):
            self.add("P1", "UX_SKILL_MANDATORY_TYPE", "ui_construction_policy",
                     "external_skill.mandatory must be a boolean.", "Use true/false, not a string.")
        if mandatory is True:
            self.add("P1", "UX_SKILL_MANDATORY_FORBIDDEN", "ui_construction_policy",
                     "External UI Skill is marked mandatory.", "External UI Skills are optional candidates, never a package dependency.")
        file_policy = load(self.root / "EXECUTION/UI_CONSTRUCTION_POLICY.json", {}) or {}
        file_ext = file_policy.get("external_skill") if isinstance(file_policy.get("external_skill"), dict) else {}
        if file_ext.get("mandatory") is not None and not isinstance(file_ext.get("mandatory"), bool):
            self.add("P1", "UX_SKILL_MANDATORY_TYPE", "EXECUTION/UI_CONSTRUCTION_POLICY.json",
                     "external_skill.mandatory must be a boolean.", "Use true/false, not a string.")
        if file_ext.get("mandatory") is True:
            self.add("P1", "UX_SKILL_MANDATORY_FORBIDDEN", "EXECUTION/UI_CONSTRUCTION_POLICY.json",
                     "External UI Skill is marked mandatory in the generated policy.",
                     "Keep external UI Skills optional; never a package dependency.")
        for task in ui_tasks:
            tid = task["task_id"]
            if not task.get("design_system_id"):
                self.add("P1", "UX_TASK_DESIGN_UNBOUND", tid,
                         "UI Task has no design_system_id.", "Bind the Task to the design system.")
            if not task.get("design_baseline_id"):
                self.add("P1", "UX_TASK_BASELINE_UNBOUND", tid,
                         "UI Task has no design_baseline_id.", "Bind the Task to a PROPOSED/APPROVED baseline.")
            task_tokens = str(task.get("tokens_ref") or "")
            if not task_tokens:
                self.add("P1", "UX_TASK_TOKEN_UNBOUND", tid,
                         "UI Task has no token reference.", "Bind project tokens; do not hardcode colors/spacing.")
            elif not task_tokens.startswith(("http://", "https://")) and not (self.root / task_tokens).exists():
                self.add("P2", "UX_TASK_TOKEN_REF_MISSING", tid,
                         f"token ref {task_tokens} does not exist.", "Add the real token artifact.")
            if task.get("tokens_ref") and tokens_ref and str(task["tokens_ref"]) != tokens_ref:
                self.add("P2", "UX_TASK_TOKEN_MISMATCH", tid,
                         "Task token ref differs from the design-system contract.", "Use the canonical project token source or justify a variant.")
            if not task.get("component_refs") and not task.get("route_ids"):
                self.add("P2", "UX_TASK_COMPONENT_UNBOUND", tid,
                         "UI Task binds no components or routes.", "Map the page/component to the design inventory.")
            if components_ref and task.get("component_refs") and not components_ref.startswith(("http://", "https://")):
                inv = load(self.root / components_ref, {}) or {}
                names = inv.get("components") if isinstance(inv, dict) else inv
                if isinstance(names, list):
                    known = {str(x.get("component_id") if isinstance(x, dict) else x) for x in names}
                    unknown = sorted(str(x) for x in task["component_refs"] if str(x) not in known)
                    if unknown:
                        self.add("P2", "UX_TASK_COMPONENT_UNKNOWN", tid,
                                 f"Components not in inventory: {unknown[:6]}.", "Use declared components or add them to the inventory.")
            for rid in task.get("route_ids") or []:
                route = str(rid)
                if not route.startswith("/") or re.search(r"T-[A-Z0-9-]+", route):
                    self.add("P1", "UX_TASK_ROUTE_PLACEHOLDER", tid,
                             f"route {route!r} is not a real page path.", "Use the PRD/project route.")
            if ds.get("design_system_id") and task.get("design_system_id") and str(ds["design_system_id"]) != str(task["design_system_id"]):
                self.add("P2", "UX_TASK_DESIGN_SYSTEM_MISMATCH", tid,
                         "Task design_system_id differs from the contract.", "Use one authoritative design system id.")
            if baseline.get("baseline_id") and task.get("design_baseline_id") and str(baseline["baseline_id"]) != str(task["design_baseline_id"]):
                self.add("P2", "UX_TASK_BASELINE_MISMATCH", tid,
                         "Task design_baseline_id differs from the contract.", "Use one authoritative baseline id.")
        handoffs = load(self.root / "EXECUTION/DELIVERY_HANDOFFS.json", {}) or {}
        pages = [x for x in (handoffs.get("pages") or []) if isinstance(x, dict)]
        model_pages = [p for p in (load(self.root / "MODEL/pages.json", {}) or {}).get("pages") or []
                       if isinstance(p, dict)]
        for task in ui_tasks:
            task_routes = {str(x) for x in (task.get("route_ids") or [])}
            if not task_routes:
                # A page-owned Task is a UI delivery surface even when it does
                # not repeat the route: take the route from the reviewed MODEL
                # page so omitting route_ids cannot skip the UI→API→test chain.
                owned_pages = {str(x) for x in (task.get("page_ids") or [])}
                task_routes = {str(p.get("route")) for p in model_pages
                               if str(p.get("page_id")) in owned_pages
                               and str(p.get("route") or "").strip()}
            if not task_routes:
                continue
            matched = [p for p in pages if str(p.get("route") or p.get("page_id")) in task_routes]
            if not matched:
                self.add("P1", "DELIVERY_HANDOFF_MISSING", task["task_id"],
                         "UI Task route has no page → owner → UI/API/test handoff.",
                         "Add a delivery handoff with route, owner_task, ui_files, api_refs and consumer_tests.")
                continue
            for page in matched:
                for key in ("owner_task", "ui_files", "api_refs", "consumer_tests"):
                    if not page.get(key):
                        self.add("P1", "DELIVERY_HANDOFF_FIELD", task["task_id"],
                                 f"handoff page lacks {key}.", "Bind the full UI→API→test delivery chain.")
                implementers = {str(x) for x in (page.get("implementer_tasks") or [])}
                if str(page.get("owner_task")) != task["task_id"] and task["task_id"] not in implementers:
                    self.add("P2", "DELIVERY_HANDOFF_OWNER", task["task_id"],
                             "handoff owner_task differs from the UI Task.", "Keep one owner for the page and list shared implementers.")
                if str(page.get("status") or "").upper() == "IMPLEMENTED":
                    for key in ("ui_files", "consumer_tests"):
                        for ref in page.get(key) or []:
                            ref_s = str(ref)
                            if not ref_s.startswith(("http://", "https://")) and not (self.root / ref_s).exists():
                                self.add("P1", "DELIVERY_HANDOFF_UNPROVEN", task["task_id"],
                                         f"IMPLEMENTED handoff {key} does not exist: {ref_s}.",
                                         "Provide the real file/test or keep the page NOT_IMPLEMENTED.")
                    for ref in page.get("api_refs") or []:
                        if str(ref).strip().upper() in {"", "TBD", "TODO"}:
                            self.add("P1", "DELIVERY_HANDOFF_UNPROVEN", task["task_id"],
                                     "IMPLEMENTED handoff has placeholder api_ref.", "Bind a real API/SDK operation.")
        for rel in ["EXECUTION/UX_CONTRACT.json", "EXECUTION/UI_CONSTRUCTION_POLICY.json",
                    "EXECUTION/UX_GATES.json", "EXECUTION/DESIGN_BASELINE.md"]:
            if not (self.root / rel).is_file():
                self.add("P1", f"{rel.split('/')[-1].replace('.json','').replace('-','_')}_MISSING", rel,
                         "UX artifact is missing.", "Regenerate the package.")
        gates_doc = load(self.root / "EXECUTION/UX_GATES.json", {}) or {}
        runs_dir = self.root / "state/TASK_RUNS"
        executed = bool(list(runs_dir.glob("*.json"))) if runs_dir.is_dir() else False
        if not executed:
            run_doc = self.load_run()
            executed = str(run_doc.get("status") or "").upper() not in {"", "PLANNED", "ADMITTED"}
        if gates_doc.get("plan_digest") and str(gates_doc.get("plan_digest")) != str(plan.get("plan_digest")):
            self.add("P1", "UX_GATES_STALE", "EXECUTION/UX_GATES.json",
                     "UX gates are bound to a different plan digest.", "Rebuild or mark evidence stale.")
        expected_gates = {f"G{i}" for i in range(13)}
        expected_faces = {f"V{i:02d}" for i in range(1, 17)}
        missing_gates = sorted(expected_gates - set((gates_doc.get("gates") or {}).keys()))
        missing_faces = sorted(expected_faces - set((gates_doc.get("visual_faces") or {}).keys()))
        if missing_gates or missing_faces:
            self.add("P1", "UX_GATES_INCOMPLETE", "EXECUTION/UX_GATES.json",
                     f"UX gates missing G={missing_gates[:6]} V={missing_faces[:6]}.",
                     "Declare every G0–G12/V01–V16 slot, even when NOT_RUN.")
        for group in ("gates", "visual_faces"):
            for gid, gate in (gates_doc.get(group) or {}).items():
                if not isinstance(gate, dict):
                    continue
                if (not executed
                        and str(gate.get("status") or "").upper() in {"PASS", "AGENT_REVIEWED", "MANUAL"}):
                    self.add("P1", "UX_GATE_PREMATURE_PASS", gid,
                             f"Package-stage UX gate is {gate.get('status')}; visual acceptance belongs to construction.",
                             "Keep package gates NOT_RUN; execution_gate verifies the construction receipt.")
        self.checked.append("ux-design-contract")

    def check_ux_inputs(self, tasks):
        if not self.generated:
            self._skip("non-generated package")
            return
        for t in tasks:
            impact = quality_rules.default_impact(t)
            if not quality_rules.is_ui_task(t):
                continue
            if not t.get("design_baseline_id") and not t.get("design_baseline_na_reason"):
                self.add("P2", "UX_BASELINE_MISSING", t["task_id"],
                         "UI Task has no design_baseline_id or factual N/A reason.",
                         "Record the approved baseline id, or a factual N/A reason.")
            elif (not t.get("design_baseline_id")
                  and re.search(r"(during|in|established at) construction|produced during construction",
                                str(t.get("design_baseline_na_reason") or ""), re.I)):
                self.add("P2", "UX_BASELINE_DEFERRED", t["task_id"],
                         "Design baseline is deferred with a generic construction-stage reason.",
                         "Bind the real design baseline/prototype, or give a factual non-deferral reason.")
            if impact.get("critical_user_journey") and (not t.get("ux_journeys") or not t.get("ux_decisions")) and not (t.get("ux_journeys_na_reason") and t.get("ux_decisions_na_reason")):
                self.add("P2", "UX_JOURNEY_MISSING", t["task_id"],
                         "Critical-journey UI Task lacks ux_journeys/ux_decisions.",
                         "Bind the journey and decisions, or record a factual N/A reason.")
            if "FORM_FRICTION" in quality_rules.quality_map(t) and not t.get("form_friction_contract") and not t.get("form_friction_na_reason"):
                self.add("P2", "FORM_FRICTION_CONTRACT_MISSING", t["task_id"],
                         "Task requires FORM_FRICTION but has no form_friction_contract.",
                         "Add the field-level friction contract or record a factual N/A reason.")
        self.checked.append("ux-inputs")

    def check_state_consistency(self, starts, tasks):
        if not self.generated:
            self._skip("non-generated package")
            return
        state = load(self.root / "state/STATE.json", {}) or {}
        current_start = state.get("current_start")
        current_task = state.get("current_task")
        closed = {"CLOSED_DONE"}
        by_start = {s["start_id"]: s for s in starts}
        by_task = {t["task_id"]: t for t in tasks}

        def is_closed(start):
            return str(start.get("status") or "").upper() in closed

        starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
        ledger_starts = {str(row.get("start_id")): row
                         for row in (starts_doc.get("starts") or [])
                         if isinstance(row, dict) and row.get("start_id")}
        if ledger_starts:
            for start in starts:
                sid = str(start["start_id"])
                row = ledger_starts.get(sid)
                if not row:
                    self.add("P1", "PLAN_START_LEDGER_MISSING", "EXECUTION/STARTS.json",
                             f"Plan START {sid} is absent from the runtime ledger.",
                             "Regenerate the ledger from the effective plan.")
                    continue
                want = {str(x) for x in (start.get("task_ids") or [])}
                have = {str(x) for x in (row.get("task_ids") or [])}
                if want != have:
                    self.add("P1", "PLAN_START_LEDGER_MEMBERSHIP", "EXECUTION/STARTS.json",
                             f"START {sid} ledger Task set {sorted(have)} != plan "
                             f"{sorted(want)}.",
                             "The plan is authoritative; rebuild the ledger, do not edit it.")
            for sid in sorted(set(ledger_starts) - set(by_start)):
                self.add("P1", "PLAN_START_LEDGER_UNKNOWN", "EXECUTION/STARTS.json",
                         f"Ledger START {sid} is not in the plan.",
                         "Remove the stale row or restore the plan START.")
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        ledger_tasks = {str(row.get("task_id")): row
                        for row in (tasks_doc.get("tasks") or [])
                        if isinstance(row, dict) and row.get("task_id")}
        if ledger_tasks:
            for task in tasks:
                tid = str(task["task_id"])
                row = ledger_tasks.get(tid)
                if not row:
                    self.add("P1", "PLAN_TASK_LEDGER_MISSING", "EXECUTION/TASKS.json",
                             f"Plan Task {tid} is absent from the runtime ledger.",
                             "Regenerate the ledger from the effective plan.")
                    continue
                if str(row.get("start_id") or "") != str(task.get("start_id") or ""):
                    self.add("P1", "PLAN_TASK_LEDGER_START", "EXECUTION/TASKS.json",
                             f"Task {tid} ledger start_id={row.get('start_id')!r} != "
                             f"plan {task.get('start_id')!r}.",
                             "Keep one authoritative membership.")
        cur = by_start.get(current_start)
        if current_start and not cur:
            self.add("P1", "STATE_UNKNOWN_START", "state/STATE.json", f"current_start {current_start!r} is not in the plan.", "Point state at a real START.")
        if current_task and current_task not in by_task:
            self.add("P1", "STATE_UNKNOWN_TASK", "state/STATE.json", f"current_task {current_task!r} is not in the plan.", "Point state at a real Task.")
        if cur and str(cur.get("status") or "").upper() == "CLOSED_CLAIMED":
            # A claimed close intentionally leaves the pointer on this START:
            # its dependencies are not proven, so later STARTs stay blocked.
            self.checked.append("state-consistency")
            return
        if cur and is_closed(cur):
            def dep_start(dep):
                dep = str(dep)
                if dep.endswith("_CLOSE") and dep[:-6] in by_start:
                    return by_start[dep[:-6]]
                return by_start.get(dep)

            eligible = [s for s in starts if not is_closed(s) and all(
                dep_start(dep) is not None and is_closed(dep_start(dep))
                for dep in (s.get("depends_on") or [])
            )]
            if eligible:
                self.add("P1", "STATE_POINTER_STALE", "state/STATE.json",
                         f"current_start {current_start} is CLOSED_DONE; next eligible is {eligible[0]['start_id']}.",
                         "Advance state/STATE.json and HANDOFF.json to the next eligible START before handoff.")
        if cur and not is_closed(cur) and current_task:
            task = by_task.get(current_task)
            if task and str(task.get("status") or "").upper() in {"DONE", "COMMITTED"}:
                members = [t for t in tasks if str(t.get("start_id")) == str(cur.get("start_id"))]
                ready_to_close = bool(members) and all(
                    str(m.get("status") or "").upper() in {"DONE", "COMMITTED"} for m in members)
                if not ready_to_close:
                    self.add("P1", "STATE_TASK_STALE", "state/STATE.json",
                             f"current_task {current_task} is DONE but its START is not closed.",
                             "Advance current_task within the START, or close the START and hand off.")
        self.checked.append("state-consistency")

    def check_handoff(self):
        if not self.generated:
            self._skip("non-generated package")
            return
        h = load(self.root / "HANDOFF.json", {})
        if not isinstance(h, dict) or not h:
            self.add("P1", "HANDOFF_MISSING", "HANDOFF.json", "Generated package has no HANDOFF.json.", "Generate resume point/current/next action; a new session must not rediscover.")
            return
        required = {
            "resume_point": dict,
            "next_legal_action": dict,
            "completed_task_commits": list,
            "completed_task_runs": list,
            "reviewer_runs": list,
            "external_side_effects": list,
            "stale_checks": list,
        }
        for key, kind in required.items():
            if key not in h:
                self.add("P1", "HANDOFF_FIELD_MISSING", "HANDOFF.json",
                         f"Handoff contract is missing {key!r}.",
                         "Regenerate the handoff; the 09.4 resume contract must be explicit.")
            elif not isinstance(h.get(key), kind):
                self.add("P1", "HANDOFF_FIELD_INVALID", "HANDOFF.json",
                         f"Handoff {key!r} must be {kind.__name__}.",
                         "Regenerate the handoff from state/STATE.json.")
        state = load(self.root / "state/STATE.json", {}) or {}
        cur = h.get("current") or {}
        if cur.get("start_id") != state.get("current_start") or cur.get("task_id") != state.get("current_task"):
            self.add("P1", "HANDOFF_STATE_CONFLICT", "HANDOFF.json", "HANDOFF current differs from state/STATE.json.", "Regenerate from the single state source.")
        if self.generated:
            effective = load(self.root / "construction/effective-plan.json", {}) or {}
            view_sev = "P1" if effective.get("hardening") is True else "P2"
            for rel in ["EXECUTION/HANDOFF.json", "HANDOFF.md"]:
                if not (self.root / rel).is_file():
                    self.add(view_sev, "HANDOFF_VIEW_MISSING", rel,
                             "Generated package has no handoff view.", "Regenerate the package; the view must be readable without a JSON parser.")
            ex = load(self.root / "EXECUTION/HANDOFF.json", {}) or {}
            ex_cur = ex.get("current") or {}
            if ex and (ex_cur.get("start_id") != state.get("current_start") or ex_cur.get("task_id") != state.get("current_task")):
                self.add("P1", "HANDOFF_VIEW_CONFLICT", "EXECUTION/HANDOFF.json",
                         "Execution handoff view differs from state/STATE.json.", "Regenerate from the single state source.")
            if not (self.root / "EXECUTION/RUN_STATE.json").is_file():
                self.add("P2", "RUN_STATE_MISSING", "EXECUTION/RUN_STATE.json",
                         "No run-state view.", "Generate a read-only view from state/STATE.json.")
            if not (self.root / "SCHEMAS/handoff.schema.json").is_file():
                self.add("P2", "HANDOFF_SCHEMA_MISSING", "SCHEMAS/handoff.schema.json",
                         "No handoff schema.", "Add the handoff contract schema.")
            gate = load(self.root / "EXECUTION/TEAM_AUDIT_GATE.json", {}) or {}
            if str(gate.get("result") or "").upper() == "FAIL":
                if not h.get("blockers"):
                    self.add("P1", "HANDOFF_BLOCKERS_EMPTY", "HANDOFF.json",
                             "Team audit FAIL but handoff blockers is empty.",
                             "Record the failing gate/roles as blockers; do not present authorize as the next action.")
                nxt = h.get("next_legal_action") if isinstance(h.get("next_legal_action"), dict) else {}
                if str(nxt.get("type") or "").upper() not in {"STOP", "BLOCK", "HOLD"}:
                    self.add("P1", "HANDOFF_NEXT_ACTION_STALE", "HANDOFF.json",
                             f"Team audit FAIL but next_legal_action={nxt!r}.",
                             "Set the next action to the failing gate/blocker, not to start authorization.")
        self.checked.append("handoff")

    def check_start_handoffs(self, starts):
        """Every START must close into an explicit, resumable handoff."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("start-handoffs")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not plan.get("hardening"):
            self.checked.append("start-handoffs")
            return
        by_id = {s["start_id"]: s for s in starts}
        for s in starts:
            sid = s["start_id"]
            hc = s.get("handoff_contract")
            if not isinstance(hc, dict) or not hc:
                self.add("P1", "START_HANDOFF_MISSING", sid,
                         "START has no close/handoff contract.", "Add handoff_id/close_requires/next_legal_entry/stop_boundary.")
                continue
            if hc.get("from_start") != sid:
                self.add("P1", "START_HANDOFF_OWNER", sid,
                         f"handoff.from_start={hc.get('from_start')!r} does not match the START.",
                         "Bind the handoff contract to its START.")
            if str(hc.get("resume_point") or "") != "state/STATE.json":
                self.add("P1", "START_HANDOFF_RESUME_POINT", sid,
                         "handoff resume_point must be state/STATE.json.", "Use the single state source.")
            if not hc.get("close_requires"):
                self.add("P1", "START_HANDOFF_CLOSE_MISSING", sid,
                         "handoff has no close requirements.", "Declare the Tasks/integration/evidence needed to close.")
            if not hc.get("next_legal_entry"):
                self.add("P1", "START_HANDOFF_NEXT_MISSING", sid,
                         "handoff has no next legal entry.", "Name the next START or RELEASE_OR_HOLD.")
            if not hc.get("stop_boundary"):
                self.add("P1", "START_HANDOFF_STOP_MISSING", sid,
                         "handoff has no stop boundary.", "Record the STOP boundary.")
            nxt = hc.get("to_start")
            if nxt and nxt not in by_id:
                self.add("P1", "START_HANDOFF_UNKNOWN_NEXT", sid,
                         f"handoff.to_start={nxt!r} is not a START.", "Point to a real START or null.")
        registry = load(self.root / "EXECUTION/START_HANDOFFS.json", {}) or {}
        if not registry:
            self.add("P1", "START_HANDOFF_REGISTRY_MISSING", "EXECUTION/START_HANDOFFS.json",
                     "No per-START handoff registry.", "Generate one entry per START from the effective plan.")
        else:
            entries = {e.get("from_start"): e for e in (registry.get("starts") or []) if isinstance(e, dict)}
            for sid in by_id:
                if sid not in entries:
                    self.add("P1", "START_HANDOFF_REGISTRY_ROW_MISSING", sid,
                             "START is not in EXECUTION/START_HANDOFFS.json.", "Regenerate the registry.")
            for sid, e in entries.items():
                hc = by_id.get(sid, {}).get("handoff_contract") or {}
                if sid not in by_id:
                    self.add("P1", "START_HANDOFF_REGISTRY_UNKNOWN", sid,
                             "Registry contains a START not in the plan.", "Remove or regenerate.")
                elif (e.get("handoff_id") != hc.get("handoff_id")
                      or e.get("next_legal_entry") != hc.get("next_legal_entry")
                      or e.get("stop_boundary") != hc.get("stop_boundary")
                      or e.get("resume_point") != hc.get("resume_point")
                      or e.get("close_requires") != hc.get("close_requires")):
                    self.add("P1", "START_HANDOFF_REGISTRY_STALE", sid,
                             "Registry differs from the effective plan handoff contract.",
                             "Regenerate the registry.")
        self.checked.append("start-handoffs")

    def _check_acceptance_evidence(self, gates):
        """A PASS acceptance gate needs the evidence record it names.

        status/evidence_id are not plan fields, so plan binding cannot see a
        hand-edited PASS. The ledger must resolve to a PASS record that covers
        the same case and carries every required artifact.
        """
        norm = lambda value: str(value or "").strip()
        idx = load(self.root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
        records = idx.get("records") if isinstance(idx, dict) and isinstance(idx.get("records"), list) else []
        by_id = {str(r.get("evidence_id")): r for r in records
                 if isinstance(r, dict) and r.get("evidence_id")}
        for gate in gates:
            if not isinstance(gate, dict):
                continue
            gid = str(gate.get("gate_id") or gate.get("acceptance_id"))
            if norm(gate.get("status")).upper() not in {"PASS", "PASSED"}:
                continue
            eid = norm(gate.get("evidence_id"))
            if not eid:
                self.add("P1", "ACCEPTANCE_PASS_NO_EVIDENCE", gid,
                         f"Gate {gid} is PASS without evidence_id.",
                         "Bind the passing gate to the evidence record that proved it.")
                continue
            record = by_id.get(eid)
            if not isinstance(record, dict):
                self.add("P1", "ACCEPTANCE_EVIDENCE_MISSING", gid,
                         f"Gate {gid} names evidence {eid!r}, which is not in "
                         "EXECUTION/EVIDENCE_INDEX.json.",
                         "Re-run the gate through evidence run; do not hand-edit PASS.")
                continue
            if norm(record.get("result")).upper() != "PASS":
                self.add("P1", "ACCEPTANCE_EVIDENCE_NOT_PASS", gid,
                         f"Gate {gid} is PASS but evidence {eid} result="
                         f"{record.get('result')!r}.",
                         "A gate cannot be PASS on non-PASS evidence.")
            if norm(record.get("case_id") or record.get("gate_id")) != gid:
                self.add("P1", "ACCEPTANCE_EVIDENCE_CASE_MISMATCH", gid,
                         f"Gate {gid} uses evidence {eid} for case "
                         f"{record.get('case_id')!r}.",
                         "Bind evidence to the gate's own case.")
            names = set()
            rows = [row for row in (record.get("artifacts") or [])
                    if isinstance(row, dict)]
            for row in rows:
                src = str(row.get("source_path") or row.get("path") or "")
                names.add(Path(src).name)
                names.add(Path(src).stem)
                rel = str(row.get("path") or "")
                if rel:
                    path = (self.root / rel).resolve()
                    try:
                        path.relative_to(self.root.resolve())
                    except ValueError:
                        self.add("P1", "ACCEPTANCE_EVIDENCE_ESCAPE", gid,
                                 f"Evidence {eid} artifact escapes the package: {rel}")
                        continue
                    if not path.is_file():
                        self.add("P1", "ACCEPTANCE_EVIDENCE_ARTIFACT_MISSING", gid,
                                 f"Evidence {eid} artifact file is missing: {rel}")
            required = [str(x) for x in (gate.get("required_artifacts") or []) if str(x)]
            # Name-only artifact lists are the synthetic/legacy fixture shape;
            # host evidence carries path rows, and only that shape can prove
            # which files the run produced.
            missing = ([name for name in required
                        if not any(_artifact_name_matches(name, src) for src in names)]
                       if rows else [])
            if missing:
                self.add("P1", "ACCEPTANCE_EVIDENCE_ARTIFACTS", gid,
                         f"Gate {gid} PASS evidence {eid} is missing artifacts {missing[:6]}.",
                         "Re-run evidence capture with every required artifact.")

    def check_document_graph(self):
        """Every obligation and document pointer must form one resolvable graph."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("document-graph")
            return
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        if self._legacy_plan(effective):
            self._skip("legacy package keeps its authored documents")
            self.checked.append("document-graph")
            return
        for severity, code, path, issue, fix in package_docs.check_document_graph(self.root):
            self.add(severity, code, path, issue, fix)
        graph = load(self.root / "DOCUMENT_GRAPH.json", {}) or {}
        if isinstance(graph, dict) and graph:
            plan_digest = str(effective.get("plan_digest") or "")
            if plan_digest and str(graph.get("plan_digest") or "") != plan_digest:
                self.add("P1", "DOCUMENT_GRAPH_PLAN_STALE", "DOCUMENT_GRAPH.json",
                         "Document graph binds another plan digest.",
                         "Refresh the document graph after the plan/state change.")
            acceptance = self.root / "EXECUTION/ACCEPTANCE.json"
            execution_started = (
                (self.root / "state/TASK_RUNS").is_dir()
                and any((self.root / "state/TASK_RUNS").glob("*.json"))) or (
                (self.root / "EXECUTION/EVIDENCE_INDEX.json").is_file()
                and bool((load(self.root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}).get("records")))
            if acceptance.is_file() and not execution_started:
                actual = "sha256:" + hashlib.sha256(acceptance.read_bytes()).hexdigest()
                if str(graph.get("acceptance_sha256") or "") != actual:
                    self.add("P1", "DOCUMENT_GRAPH_ACCEPTANCE_STALE", "DOCUMENT_GRAPH.json",
                             "Document graph binds another ACCEPTANCE.json.",
                             "Refresh the document graph; the traceability view is stale.")
        self.checked.append("document-graph")

    def check_prd_derivation(self, tasks):
        """Reviewed PRD derivation must connect prose to Tasks and gates."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("prd-derivation")
            return
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        if self._legacy_plan(effective):
            self._skip("legacy package keeps its authored derivation")
            self.checked.append("prd-derivation")
            return
        mapping = load(self.root / "construction/PLAN_MAPPING.json", {}) or {}
        required = mapping.get("derivation_required")
        if required is not None and not isinstance(required, bool):
            self.add("P1", "DERIVATION_REQUIRED_INVALID", "construction/PLAN_MAPPING.json",
                     f"derivation_required={required!r}; use true/false.",
                     "A string/object value cannot silently disable the reviewed derivation.")
            required = bool(required)
        commerce = str((effective or {}).get("profile") or "").lower() == "commerce"
        required = commerce or required is True
        doc = derivation.load(self.root, mapping)
        if not doc:
            if required is True:
                self.add("P1", "PRD_DERIVATION_MISSING", "construction/PRD_DERIVATION.json",
                         "This plan requires a reviewed PRD derivation.",
                         "Run python3 -I scripts/derivation.py --root . --draft --write, complete it, and record review.")
            self.checked.append("prd-derivation")
            return
        compiler = effective.get("compiler") if isinstance(effective.get("compiler"), dict) else {}
        plan_binding = effective.get("prd_derivation") if isinstance(
            effective.get("prd_derivation"), dict) else {}
        bound = str(compiler.get("derivation_sha256")
                    or plan_binding.get("sha256") or "")
        actual = derivation.digest(self.root, mapping)
        if not bound:
            self.add("P1", "PRD_DERIVATION_UNBOUND", "construction/effective-plan.json",
                     "The compiled plan does not bind construction/PRD_DERIVATION.json.",
                     "Rebuild the plan with build_plan.py so compiler.derivation_sha256 is recorded.")
        elif bound != actual:
            self.add("P1", "PRD_DERIVATION_BOUND_DRIFT", "construction/PRD_DERIVATION.json",
                     "The reviewed derivation differs from the bytes the plan bound.",
                     "Restore the reviewed derivation or run a new reviewed promotion and recompile.")
        _, prd_source = self.source_index_doc("PRD")
        prd = (build_source_index.plan_view(prd_source, "PRD")
               if prd_source is not None
               else load(self.root / "EXECUTION/PRD_INDEX.json", {}) or {})
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gates = [g for g in (acc.get("gates") or []) if isinstance(g, dict)]
        _coverage, _classes, errors = derivation.validate(
            self.root, doc, prd,
            [s for s in (prd.get("statements") or []) if isinstance(s, dict)],
            tasks, gates)
        for problem in errors:
            self.add("P1", "PRD_DERIVATION_INVALID", "construction/PRD_DERIVATION.json",
                     problem, "Fix the derivation; do not bypass it with a copy of PRD text.")
        self.checked.append("prd-derivation")

    def check_tdd_behaviors(self, tasks):
        """Each reviewed behavior owns one TDD cycle, test node and gate."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("tdd-behaviors")
            return
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        if self._legacy_plan(effective):
            self._skip("legacy package keeps its authored TDD policy")
            self.checked.append("tdd-behaviors")
            return
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gates = {str(g.get("gate_id") or g.get("acceptance_id")): g
                 for g in (acc.get("gates") or []) if isinstance(g, dict)}
        plan_matrix = effective.get("test_matrix") if isinstance(
            effective.get("test_matrix"), list) else None
        disk_matrix = load(self.root / "EXECUTION/TEST_MATRIX.json", {}) or {}
        disk_cases = disk_matrix.get("cases") if isinstance(disk_matrix.get("cases"), list) else None
        if plan_matrix is not None and disk_cases is not None \
                and json.dumps(plan_matrix, sort_keys=True) != json.dumps(disk_cases, sort_keys=True):
            self.add("P1", "TEST_MATRIX_STALE", "EXECUTION/TEST_MATRIX.json",
                     "The mutable test matrix differs from the compiled plan.",
                     "Regenerate TEST_MATRIX from the plan; do not rebind evidence to an edited matrix.")
        for task in tasks:
            tid = str(task.get("task_id") or "")
            behaviors = [b for b in (task.get("behaviors") or []) if isinstance(b, dict)]
            if not behaviors:
                continue
            seen: set[str] = set()
            by_gate: dict[str, str] = {}
            by_node: dict[str, list[str]] = {}
            derivations: set[str] = set()
            for behavior in behaviors:
                bid = str(behavior.get("behavior_id") or "")
                if not bid or bid in seen:
                    self.add("P1", "TDD_BEHAVIOR_DUPLICATE", f"EXECUTION/TASKS.json#{tid}",
                             f"Duplicate or empty behavior id {bid!r}.",
                             "Give every behavior a unique id.")
                    continue
                seen.add(bid)
                did = str(behavior.get("derivation_id") or "")
                derivations.add(did)
                if behavior.get("source") == "PRD_DERIVATION" and not did:
                    self.add("P1", "TDD_BEHAVIOR_DERIVATION_MISSING",
                             f"EXECUTION/TASKS.json#{tid}",
                             f"{bid} has no derivation_id.",
                             "Bind the behavior to its reviewed DER obligation.")
                covers = [str(x) for x in (behavior.get("covers") or []) if str(x)]
                if not covers:
                    self.add("P1", "TDD_BEHAVIOR_NO_CASE", f"EXECUTION/TASKS.json#{tid}",
                             f"{bid} covers no acceptance gate.",
                             "Bind the behavior to the gate that proves it.")
                for aid in covers:
                    owner = by_gate.get(aid)
                    if owner and owner != bid:
                        self.add("P1", "TDD_BEHAVIOR_SHARED_GATE",
                                 f"EXECUTION/ACCEPTANCE.json#{aid}",
                                 f"Gate {aid} is claimed by {owner} and {bid}.",
                                 "Split the gate or merge the two obligations into one behavior.")
                    by_gate[aid] = bid
                test = behavior.get("test") if isinstance(behavior.get("test"), dict) else {}
                node = str(test.get("node") or "")
                if node:
                    by_node.setdefault(node, []).append(bid)
                if behavior.get("negative_count"):
                    floor = int(behavior.get("min_assertions") or 1)
                    if floor < int(behavior.get("negative_count") or 0) + 1:
                        self.add("P1", "TDD_BEHAVIOR_ASSERTION_FLOOR",
                                 f"EXECUTION/TASKS.json#{tid}",
                                 f"{bid} has {behavior.get('negative_count')} negative case(s) "
                                 f"but min_assertions={floor}.",
                                 "Assert the positive outcome and every declared negative case.")
            matrix = {str(c.get("case_id")): c for c in (task.get("test_matrix") or [])
                      if isinstance(c, dict)}
            for cid, case in matrix.items():
                declared = {str(x) for x in (case.get("behavior_ids") or []) if str(x)}
                expected = {b["behavior_id"] for b in behaviors if cid in (b.get("covers") or [])}
                if declared != expected:
                    self.add("P1", "TDD_BEHAVIOR_CASE_BINDING",
                             f"EXECUTION/TEST_MATRIX.json#{cid}",
                             f"Case behavior_ids {sorted(declared)} != behaviors {sorted(expected)}.",
                             "Regenerate the behavior matrix; do not hand-edit one side.")
            for node, bids in by_node.items():
                if len(bids) < 2:
                    continue
                approved = all(
                    (next((b for b in behaviors if b.get("behavior_id") == bid), {})
                     .get("shared_review") or {}).get("reviewer")
                    and (next((b for b in behaviors if b.get("behavior_id") == bid), {})
                         .get("shared_review") or {}).get("reason")
                    for bid in bids)
                if not approved:
                    self.add("P1", "TDD_BEHAVIOR_NODE_SHARED",
                             f"EXECUTION/TASKS.json#{tid}",
                             f"Test node {node} is reused by {sorted(bids)}.",
                             "Give each behavior its own test, or record a reviewed shared test.")
            for aid in task.get("acceptance_ids") or []:
                gate = gates.get(str(aid)) or {}
                for did in gate.get("derivation_ids") or []:
                    if str(did) not in derivations:
                        self.add("P1", "TDD_BEHAVIOR_NOT_BOUND",
                                 f"EXECUTION/ACCEPTANCE.json#{aid}",
                                 f"Gate {aid} carries derivation {did} but no behavior on {tid}.",
                                 "Bind the obligation to a behavior on this Task.")
        self.checked.append("tdd-behaviors")

    def check_acceptance(self):
        sources = []
        for rel in ["EXECUTION/COVERAGE.json", "EXECUTION/ACCEPTANCE.json", "EXECUTION/AUTOMATED_ACCEPTANCE.json"]:
            if (self.root / rel).is_file():
                sources.append(rel)
        state_doc = load(self.root / "state/STATE.json", {}) or {}
        if isinstance(state_doc.get("acceptance_rows"), int) and state_doc["acceptance_rows"] > 0:
            sources.append("state/STATE.json")
        total = 0
        for rel in sources:
            if rel.endswith(".json"):
                d = load(self.root / rel) or {}
                rows = d.get("requirements") or d.get("gates") or d.get("acceptance") or []
                total += len(rows) if isinstance(rows, list) else 0
        # Native acceptance formats that the generic gate can locate but not
        # evaluate. Report the boundary instead of "no acceptance found".
        native = []
        auto_path = self.root / "EXECUTION/AUTOMATED_ACCEPTANCE.json"
        if auto_path.exists() and not auto_path.is_file():
            native.append({"path": "EXECUTION/AUTOMATED_ACCEPTANCE.json",
                           "format": "AUTOMATED_ACCEPTANCE", "rows": 0,
                           "empty": False, "unreadable": True, "native_entry": ""})
        elif auto_path.is_file():
            auto = load(auto_path, {}) or {}
            suites = auto.get("suites") if isinstance(auto, dict) and isinstance(auto.get("suites"), list) else []
            states = auto.get("states") if isinstance(auto, dict) and isinstance(auto.get("states"), list) else []
            entry = "checks/audit_r36.py" if (self.root / "checks/audit_r36.py").is_file() else ""
            native.append({"path": "EXECUTION/AUTOMATED_ACCEPTANCE.json",
                           "format": "AUTOMATED_ACCEPTANCE",
                           "rows": len(suites) + len(states),
                           "empty": not (suites or states),
                           "native_entry": entry})
        for path in sorted((self.root / "project_truth").glob("*Acceptance*Matrix*.csv")):
            rel = path.relative_to(self.root).as_posix()
            if not path.is_file():
                native.append({"path": rel, "format": "ACCEPTANCE_MATRIX_CSV", "rows": 0,
                               "empty": False, "unreadable": True, "native_entry": ""})
                continue
            rows = max(0, len(path.read_text(encoding="utf-8", errors="replace").splitlines()) - 1)
            entry = "scripts/validate_pack.py" if (self.root / "scripts/validate_pack.py").is_file() else ""
            native.append({"path": rel,
                           "format": "ACCEPTANCE_MATRIX_CSV", "rows": rows,
                           "empty": rows == 0, "native_entry": entry})
        self.native_acceptance = native
        gates = (load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}).get("gates") or []
        gate_ids = {str(g.get("gate_id") or g.get("acceptance_id")) for g in gates if isinstance(g, dict)}
        if self.generated and not gate_ids:
            self.add("P1", "ACCEPTANCE_EMPTY", "EXECUTION/ACCEPTANCE.json",
                     "Generated package has no acceptance gates.",
                     "Add at least one real gate; START gates must be materialized.")
        if self.generated:
            seen_ids = Counter(str(g.get("gate_id") or g.get("acceptance_id"))
                               for g in gates if isinstance(g, dict))
            for gid, count in seen_ids.items():
                if count > 1:
                    self.add("P1", "ACCEPTANCE_DUPLICATE", "EXECUTION/ACCEPTANCE.json",
                             f"{gid}: {count} gates share one ID.",
                             "Give every acceptance gate a unique ID.")
            evidence_rows = ((load(self.root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {})
                             .get("records") or [])
            evidence_rows = [r for r in evidence_rows if isinstance(r, dict)]
            for gate in gates:
                if isinstance(gate, dict) and not gate.get("command"):
                    self.add("P1", "ACCEPTANCE_NO_COMMAND", gate.get("gate_id") or "<gate>",
                             "Acceptance gate has no command.", "Bind a real command and oracle.")
                if isinstance(gate, dict) and "positive/negative/readback assertions pass" in str(
                        gate.get("oracle") or "").lower():
                    self.add("P1", "ACCEPTANCE_TEMPLATE_ORACLE",
                             str(gate.get("gate_id") or gate.get("acceptance_id") or "<gate>"),
                             "Acceptance oracle is a generic template, not a business assertion.",
                             "Write the observable postcondition/readback for this case.")
                if not isinstance(gate, dict):
                    continue
                gid = str(gate.get("gate_id") or gate.get("acceptance_id") or "")
                required = [str(x) for x in (gate.get("required_artifacts") or []) if str(x)]
                if not gid or str(gate.get("status") or "").upper() != "PASS" or not required:
                    continue
                records = [r for r in evidence_rows
                           if str(r.get("case_id") or "") == gid
                           and str(r.get("result") or "").upper() == "PASS"]
                if not records:
                    self.add("P1", "ACCEPTANCE_EVIDENCE_MISSING", gid,
                             "Gate is PASS but no PASS evidence record exists.",
                             "Capture evidence for this gate before marking it PASS.")
                    continue
                names = set()
                for record in records:
                    for row in record.get("artifacts") or []:
                        if isinstance(row, dict):
                            rel = str(row.get("source_path") or row.get("path") or "")
                        elif isinstance(row, str):
                            rel = row
                        else:
                            continue
                        names.add(Path(rel).name)
                        names.add(Path(rel).stem)
                missing = [name for name in required
                           if name not in names
                           and not any(_artifact_name_matches(name, value) for value in names)]
                if missing:
                    self.add("P1", "ACCEPTANCE_EVIDENCE_ARTIFACTS_MISSING", gid,
                             f"PASS evidence lacks required artifact(s): {missing[:6]}.",
                             "Attach the declared artifacts; a zero-artifact PASS is not evidence.")

        elif not self.generated and not gate_ids and total == 0:
            if native:
                for row in native:
                    entry = row.get("native_entry") or ""
                    pointer = (f"Use the package's native entry ({entry})." if entry
                               else "This package does not carry a native entry; restore it or migrate the ledger.")
                    if row.get("unreadable"):
                        self.add("P2", "NATIVE_ACCEPTANCE_UNREADABLE", row["path"],
                                 f"Native acceptance path {row['format']} exists but is not a readable file.",
                                 "Restore a readable native ledger; do not treat a broken path as missing acceptance.")
                    elif row.get("empty"):
                        self.add("P2", "NATIVE_ACCEPTANCE_EMPTY", row["path"],
                                 f"Native acceptance format {row['format']} exists but has zero recognizable rows.",
                                 pointer)
                    else:
                        self.add("P2", "NATIVE_ACCEPTANCE_NOT_EVALUATED", row["path"],
                                 f"Native acceptance format {row['format']} with {row['rows']} row(s) is present. "
                                 "The generic adapter can locate it but does not evaluate this format, so "
                                 "its absence of findings is not a missing-acceptance verdict.",
                                 pointer)
                sources.extend(row["path"] for row in native if row["path"] not in sources)
                total += sum(int(row["rows"]) for row in native)
            else:
                self.add("P2", "ACCEPTANCE_NOT_FOUND", ".",
                         "No executable acceptance gate or row detected.",
                         "Add gates or mark the package with a factual acceptance source.")
        if gate_ids:
            self._check_acceptance_evidence(gates)
            owners = {}
            for gate in gates:
                if not isinstance(gate, dict):
                    continue
                gid = str(gate.get("gate_id") or gate.get("acceptance_id"))
                ids = {str(x) for x in (gate.get("task_ids") or []) if str(x)}
                if gate.get("task_id"):
                    ids.add(str(gate.get("task_id")))
                owners[gid] = ids
            for t in getattr(self, "_tasks", []):
                for aid in t.get("acceptance_ids") or []:
                    if str(aid) not in gate_ids:
                        sev = "P1" if self.generated else "P2"
                        self.add(sev, "TASK_ACCEPTANCE_UNKNOWN", t["task_id"],
                                 f"acceptance {aid} is not in ACCEPTANCE.json.",
                                 "Bind the Task to a real gate or fix the ID.")
                    elif owners.get(str(aid)) and t["task_id"] not in owners[str(aid)]:
                        self.add("P1", "TASK_ACCEPTANCE_OTHER_OWNER", t["task_id"],
                                 f"acceptance {aid} is owned by {sorted(owners[str(aid)])}.",
                                 "Bind the Task to its own acceptance case; another Task's evidence cannot close it.")
        self.acceptance_sources = sources
        self.acceptance_total = total

    def check_contracts(self):
        dirs = [d for d in ["CURRENT_SPEC", "contracts/current", "contracts", "project_truth"] if (self.root / d).is_dir()]
        if not dirs:
            docs = [d for d in ["docs/02_API与数据模型.md", "docs/03_权限矩阵.md"] if (self.root / d).is_file()]
            if not docs:
                self.add("P2", "CONTRACTS_NOT_FOUND", ".", "No CURRENT_SPEC/contracts/docs contracts detected.", "Add shape-appropriate contracts; do not claim CONTRACTS_READY without them.")
        self.contract_dirs = dirs

    def check_semantic_owner_ledger(self, tasks):
        """Semantic owner decisions must be a reviewed, machine-checkable ledger.

        A `task_id` column in the PRD index is not a semantic plan: it can be
        produced by keyword matching or by copying an old package. This check
        requires an explicit owner decision per statement, a rationale and an
        independent review, and it makes catch-all Tasks justify their breadth.
        """
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        profile = str(plan.get("profile") or "").lower()
        required = plan.get("semantic_owner_ledger_required") is True or profile == "commerce"
        if not self.generated or not required:
            self.checked.append("semantic-owner-ledger")
            return
        source_dir = self.root / "EXECUTION/SOURCE_INDEX"
        statements = []
        sections = {}
        if source_dir.is_dir() and any(source_dir.glob("*.json")):
            for source_path in sorted(source_dir.glob("*.json")):
                source_doc = load(source_path, {})
                if not isinstance(source_doc, dict):
                    continue
                for section in source_doc.get("sections") or []:
                    if isinstance(section, dict) and section.get("section_id"):
                        sections[str(section.get("section_id"))] = section
                for row in source_doc.get("statements") or []:
                    if isinstance(row, dict) and row.get("statement_id"):
                        tagged = dict(row)
                        tagged["source_key"] = str(source_doc.get("source_id") or "")
                        tagged["source_kind"] = str(source_doc.get("kind") or "PRD").upper()
                        statements.append(tagged)
        else:
            idx = load(self.root / "EXECUTION/PRD_INDEX.json", {}) or {}
            statements = [s for s in (idx.get("statements") or [])
                          if isinstance(s, dict) and s.get("statement_id")]
            sections = {s.get("section_id"): s for s in (idx.get("sections") or [])
                        if isinstance(s, dict)}
        if not statements:
            self.add("P2", "SEMANTIC_OWNER_LEDGER_NO_PRD", "EXECUTION/SOURCE_INDEX",
                     "Owner ledger is required but the source index has no statements.",
                     "Record the source statements before claiming a semantic plan.")
            self.checked.append("semantic-owner-ledger")
            return
        rel = str(plan.get("semantic_owner_ledger_path") or "EXECUTION/SEMANTIC_OWNERS.json")
        doc = load(self.root / rel, None)
        if not isinstance(doc, dict):
            self.add("P1", "SEMANTIC_OWNER_LEDGER_MISSING", rel,
                     "Commerce/hardened package has no semantic owner ledger.",
                     "Write every statement's owner Task, rationale, PRD locator and independent review to this file.")
            self.checked.append("semantic-owner-ledger")
            return
        review = doc.get("review") if isinstance(doc.get("review"), dict) else {}
        if str(doc.get("status") or "").upper() != "REVIEWED":
            self.add("P1", "SEMANTIC_OWNER_LEDGER_STATUS", rel,
                     f"status={doc.get('status')!r}; expected REVIEWED.",
                     "Complete the independent semantic planning review before build.")
        if str(review.get("verdict") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}:
            self.add("P1", "SEMANTIC_OWNER_LEDGER_REVIEW", rel,
                     f"review.verdict={review.get('verdict')!r}; expected PASS/PASS_WITH_LIMITATIONS.",
                     "Have an independent reviewer check the statement→Task decisions.")
        if not review.get("reviewer"):
            self.add("P1", "SEMANTIC_OWNER_LEDGER_REVIEWER", rel,
                     "review.reviewer is missing.", "Name the independent planning reviewer.")
        ledger_digest = str(doc.get("plan_digest") or "")
        if ledger_digest and ledger_digest != str(plan.get("plan_digest") or ""):
            self.add("P1", "SEMANTIC_OWNER_LEDGER_STALE", rel,
                     "plan_digest does not match the effective plan.",
                     "Regenerate/review the ledger after any plan change.")
        entries = [e for e in (doc.get("entries") or []) if isinstance(e, dict)]
        by_stmt = {}
        duplicates = []
        for e in entries:
            sid = str(e.get("statement_id") or "")
            if not sid:
                continue
            if sid in by_stmt:
                duplicates.append(sid)
            by_stmt[sid] = e
        if duplicates:
            self.add("P1", "SEMANTIC_OWNER_DUPLICATE", rel,
                     f"Duplicate owner entries: {duplicates[:8]}", "Keep one owner decision per statement.")
        src = {str(s.get("statement_id")): s for s in statements}
        missing = sorted(set(src) - set(by_stmt))
        unknown = sorted(set(by_stmt) - set(src))
        if missing:
            self.add("P1", "SEMANTIC_OWNER_MISSING", rel,
                     f"{len(missing)} statement(s) have no owner decision: {missing[:8]}",
                     "Cover every PRD statement, including reference/SHOULD rows.")
        if unknown:
            self.add("P1", "SEMANTIC_OWNER_UNKNOWN", rel,
                     f"{len(unknown)} owner entries reference unknown statements: {unknown[:8]}",
                     "Remove or fix stale statement IDs.")
        task_ids = {t["task_id"] for t in tasks}
        mismatches = []
        thin = []
        for sid, e in by_stmt.items():
            st = src.get(sid)
            if not st:
                continue
            tid = str(e.get("task_id") or "")
            if tid not in task_ids:
                mismatches.append(f"{sid}:{tid or 'MISSING'}")
            elif str(st.get("task_id") or "") and str(st.get("task_id")) != tid:
                # The owner ledger is the planning decision when the frozen
                # source carries no Task binding; only a conflicting explicit
                # source binding is an error.
                mismatches.append(f"{sid}:{tid}!={st.get('task_id')}")
            if len(str(e.get("rationale") or "").strip()) < 20:
                thin.append(sid)
        if mismatches:
            self.add("P1", "SEMANTIC_OWNER_TASK_MISMATCH", rel,
                     f"{len(mismatches)} owner decisions disagree with PRD_INDEX/plan: {mismatches[:8]}",
                     "Fix the statement owner in the ledger and the plan; keep one authoritative decision.")
        if thin:
            self.add("P1", "SEMANTIC_OWNER_THIN_RATIONALE", rel,
                     f"{len(thin)} owner entries have no substantive rationale: {thin[:8]}",
                     "State the primary business object/activity and why this Task owns it.")
        # Catch-all guard: a Task owning too many statements, or spanning too
        # many PRD chapters, must declare clusters or a justified monolith.
        per_task = defaultdict(list)
        for sid, e in by_stmt.items():
            if sid in src:
                per_task[str(e.get("task_id"))].append(sid)
        limit = int(plan.get("semantic_owner_max_per_task") or 120)
        clusters = doc.get("task_clusters") if isinstance(doc.get("task_clusters"), dict) else {}
        for tid, sids in sorted(per_task.items()):
            chapters = set()
            for sid in sids:
                sec = sections.get((src.get(sid) or {}).get("section_id")) or {}
                title = str(sec.get("title") or "")
                chapters.add(title.split("｜")[0][:2])
            over = len(sids) > limit
            broad = len(chapters) > 4
            if not (over or broad):
                continue
            c = clusters.get(tid) if isinstance(clusters.get(tid), dict) else {}
            cluster_list = [x for x in (c.get("clusters") or []) if isinstance(x, dict)]
            decision = str(c.get("slice_decision") or "").upper()
            covered = set()
            malformed = False
            for cluster in cluster_list:
                ids = [str(x) for x in (cluster.get("statement_ids") or []) if str(x)]
                if not str(cluster.get("cluster_id") or "").strip() or not ids:
                    malformed = True
                covered.update(ids)
            if (len(cluster_list) < 2 or decision not in {"SPLIT_CANDIDATE", "JUSTIFIED_MONOLITH"}
                    or malformed or not set(sids) <= covered):
                self.add("P1", "SEMANTIC_OWNER_CATCH_ALL", rel,
                         f"{tid} owns {len(sids)} statements across {sorted(chapters)}; declare clusters + slice_decision.",
                         "Split the Task or record at least two named clusters whose statement_ids cover every owner statement.")
        self.checked.append("semantic-owner-ledger")

    # ---------- cognition gate (AOCI-CODE adapted) ----------

    def cognition_contract(self) -> dict:
        doc = load(self.root / "EXECUTION/COGNITION_CONTRACT.json", {}) or {}
        doc = doc if isinstance(doc, dict) else {}
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        plan = plan if isinstance(plan, dict) else {}
        declared = plan.get("cognition_contract") if isinstance(plan.get("cognition_contract"), dict) else {}
        # The compiled plan is the authority for security-critical thresholds;
        # a hand-edited COGNITION_CONTRACT.json cannot lower/disable them.
        defaults = {"enabled": True, "mode": "PACKAGE", "challenge_size": 10,
                    "pass_percent": 80, "max_identity_misses": 1, "core_f_similarity": 0.6,
                    "core_ras_similarity": 0.6}
        merged = {**defaults, **doc}
        for key, fallback in defaults.items():
            merged[key] = declared.get(key, fallback)
        merged["challenge_size"] = min(1000, int(cognition.number(merged.get("challenge_size"), 10, 1, 1000)))
        merged["pass_percent"] = min(100, int(cognition.number(merged.get("pass_percent"), 80, 0, 100)))
        merged["max_identity_misses"] = min(1, int(cognition.number(merged.get("max_identity_misses"), 1, 0, 1000)))
        merged["core_f_similarity"] = min(1.0, cognition.number(merged.get("core_f_similarity"), 0.6, 0, 1))
        merged["core_ras_similarity"] = min(1.0, cognition.number(
            merged.get("core_ras_similarity"), 0.6, 0, 1))
        legacy = self._legacy_plan(plan)
        if not legacy or self._compiled_artifacts():
            # A hand-edited effective plan must not weaken the cognition gate.
            merged["enabled"] = True
            merged["pass_percent"] = max(80, merged["pass_percent"])
            merged["max_identity_misses"] = min(1, merged["max_identity_misses"])
            merged["core_f_similarity"] = max(0.6, merged["core_f_similarity"])
            merged["core_ras_similarity"] = max(0.6, merged["core_ras_similarity"])
            merged["require_ras"] = True
        else:
            merged["require_ras"] = declared.get("require_ras") is True
        if "package_required" in declared:
            merged["package_required"] = declared.get("package_required") is True
        merged["brief_version"] = doc.get("brief_version") or "cognition-brief/v1"
        merged["authority"] = doc.get("authority") or "DERIVED_PROJECTION_NOT_SOURCE"
        return merged

    def runtime_problem(self) -> str | None:
        """Check the modules a cognition brief depends on before using them."""
        contract = load(self.root / "EXECUTION/RUNTIME_CONTRACT.json", {})
        if not isinstance(contract, dict) or not isinstance(contract.get("files"), dict):
            return "RUNTIME_CONTRACT_MISSING"
        files = contract.get("files") or {}
        for name in RUNTIME_FILES:
            expected = str(files.get(name) or "")
            if not expected:
                return "RUNTIME_CONTRACT_INCOMPLETE"
            candidates = [self.root / "scripts" / name, self.root / "checks" / name]
            present = [p for p in candidates if p.is_file()]
            if not present:
                return "RUNTIME_SCRIPT_MISSING"
            if any("sha256:" + hashlib.sha256(p.read_bytes()).hexdigest() != expected for p in present):
                return "RUNTIME_TAMPERED"
        return None

    def cognition_brief(self, sid: str) -> dict:
        starts, tasks = self.detect()
        if self.generated:
            problem = self.runtime_problem()
            if problem:
                raise RuntimeError(problem)
        return cognition.build_brief(self.root, starts, tasks, sid, self.cognition_contract())

    def package_brief(self) -> dict:
        starts, tasks = self.detect()
        if self.generated:
            problem = self.runtime_problem()
            if problem:
                raise RuntimeError(problem)
        return cognition.build_package_brief(self.root, starts, tasks, self.cognition_contract())

    def code_brief(self, sid: str) -> dict:
        starts, tasks = self.detect()
        if self.generated:
            problem = self.runtime_problem()
            if problem:
                raise RuntimeError(problem)
        return cognition.build_code_brief(self.root, starts, tasks, sid, self.cognition_contract())

    def check_cognition(self, starts, tasks):
        contract = self.cognition_contract()
        if not self.generated and not contract:
            self.checked.append("cognition")
            return
        if not contract:
            self.add("P1", "COGNITION_CONTRACT_MISSING", "EXECUTION/COGNITION_CONTRACT.json",
                     "Generated package has no cognition contract.",
                     "Run build_onepack so each START can be read before it is dispatched.")
            return
        if str(contract.get("enabled", True)).lower() in {"false", "0", "no"}:
            self.checked.append("cognition")
            return
        if not str(contract.get("brief_version") or ""):
            self.add("P1", "COGNITION_BRIEF_VERSION_MISSING", "EXECUTION/COGNITION_CONTRACT.json",
                     "Cognition contract has no brief_version.", "Declare cognition-brief/v1.")
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        plan_digest = str(effective.get("plan_digest") or "")
        if plan_digest and str(contract.get("plan_digest") or "") != plan_digest:
            self.add("P1", "COGNITION_PLAN_DIGEST_STALE", "EXECUTION/COGNITION_CONTRACT.json",
                     "Cognition contract is bound to a different plan.",
                     "Regenerate the contract; do not keep a receipt from an older plan.")
        model_cog = load(self.root / "MODEL/COGNITION.json", {}) or {}
        model_cog = model_cog if isinstance(model_cog, dict) else {}
        if model_cog:
            mstate = model_index.check(self.root)
            if mstate.get("status") != "ALIGNED":
                self.add("P1", "COGNITION_MODEL_INDEX_INVALID", "MODEL/COGNITION.json",
                         f"MODEL index status={mstate.get('status')}; brief/admission cannot trust it.",
                         "Regenerate MODEL/COGNITION.json from the current MODEL.")
        if model_cog and contract.get("model_index_digest") and str(contract.get("model_index_digest")) != str(model_cog.get("index_digest")):
            self.add("P1", "COGNITION_MODEL_INDEX_STALE", "EXECUTION/COGNITION_CONTRACT.json",
                     "Cognition contract is bound to a different MODEL index.",
                     "Regenerate the package after model_index.py --write; old receipts are stale.")
        for start in starts:
            sid = str(start.get("start_id"))
            try:
                brief = cognition.build_brief(self.root, starts, tasks, sid, contract)
            except Exception as exc:
                self.add("P1", "COGNITION_BRIEF_BUILD_FAILED", sid, str(exc),
                         "Fix the START/Task/contract inputs before dispatching this START.")
                continue
            if not brief.get("objects"):
                self.add("P1", "COGNITION_BRIEF_EMPTY", sid,
                         "Cognition brief has no objects.", "Include the START, its Tasks and named contracts.")
            if brief.get("unresolved_model_refs"):
                self.add("P1", "COGNITION_MODEL_REF_UNKNOWN", sid,
                         f"Task model_refs unresolved: {brief['unresolved_model_refs'][:8]}.",
                         "Bind each model_ref to a MODEL_COGNITION entry.")
            if brief.get("plan_digest") and plan_digest and brief["plan_digest"] != plan_digest:
                self.add("P1", "COGNITION_BRIEF_DIGEST_STALE", sid,
                         "Cognition brief does not bind the current plan.", "Rebuild the package.")
        receipts = cognition.load_receipts(self.root)
        current = {}
        for start in starts:
            try:
                current[("START", str(start.get("start_id")))] = cognition.build_brief(
                    self.root, starts, tasks, str(start.get("start_id")), contract).get("brief_digest")
            except Exception:
                pass
        try:
            current[("PACKAGE", "PACKAGE")] = cognition.build_package_brief(
                self.root, starts, tasks, contract).get("brief_digest")
        except Exception:
            pass
        for receipt in receipts.get("receipts") or []:
            if not isinstance(receipt, dict):
                self.add("P2", "COGNITION_RECEIPT_INVALID", "EXECUTION/COGNITION_RECEIPTS.json",
                         "Receipt is not an object.", "Keep one JSON object per receipt.")
                continue
            sid = str(receipt.get("start_id") or "")
            rscope = str(receipt.get("scope") or ("PACKAGE" if sid == "PACKAGE" else "START"))
            key = ("PACKAGE", "PACKAGE") if rscope == "PACKAGE" else ("START", sid)
            if key not in current:
                self.add("P2", "COGNITION_RECEIPT_UNKNOWN_START", sid or "EXECUTION/COGNITION_RECEIPTS.json",
                         "Receipt names a START that is not in the plan.", "Remove or rebind the receipt.")
            elif str(receipt.get("brief_digest") or "") != str(current.get(key) or ""):
                self.add("P2", "COGNITION_RECEIPT_STALE", sid,
                         "Receipt was issued for an older cognition brief.",
                         "Re-read the current brief, challenge and attest before dispatch.")
            if str(receipt.get("result") or "").upper() not in {"RELIABLE", "UNCERTAIN"}:
                self.add("P2", "COGNITION_RECEIPT_RESULT_INVALID", sid,
                         f"Unknown receipt result {receipt.get('result')!r}.",
                         "Use RELIABLE or UNCERTAIN.")
        forbidden = {"cognition_body", "brief_body", "whole_index", "index_entries", "cognition_entries"}
        for rel in ("HANDOFF.json", "EXECUTION/HANDOFF.json"):
            handoff = load(self.root / rel, {}) or {}
            if not isinstance(handoff, dict):
                continue
            present = sorted(forbidden & set(handoff))
            if present:
                self.add("P1", "COGNITION_BODY_IN_HANDOFF", rel,
                         f"Handoff carries cognition content {present}; a compacted session must reload.",
                         "Keep only receipt identity, digest and a reload instruction in the handoff.")
            if handoff.get("cognition_receipt_id") and handoff.get("cognition_reload_required") is not True:
                self.add("P2", "COGNITION_RELOAD_FLAG_MISSING", rel,
                         "Handoff names a receipt but does not require reload.",
                         "Set cognition_reload_required=true; a receipt is identity, not retained cognition.")
        handoff_md = self.root / "HANDOFF.md"
        if handoff_md.is_file():
            text = handoff_md.read_text(encoding="utf-8", errors="replace")
            if "COGNITION BRIEF" in text or "brief_digest" in text and "cognition_receipt_id" not in text:
                self.add("P1", "COGNITION_BODY_IN_HANDOFF", "HANDOFF.md",
                         "Handoff view carries cognition body or a bare brief digest.",
                         "Keep receipt identity and a reload instruction; the brief is reloaded, not copied.")
        self.checked.append("cognition")

    def cognition_gate(self, sid: str) -> dict | None:
        """Return a failure object when this START has no reliable cognition receipt."""
        if self.generated and not (self.root / "EXECUTION/COGNITION_CONTRACT.json").is_file():
            return {"error": "COGNITION_CONTRACT_MISSING", "start_id": sid,
                    "fix": "Regenerate the package; a generated package needs its cognition contract."}
        contract = self.cognition_contract()
        if not contract:
            if self.generated:
                return {"error": "COGNITION_CONTRACT_MISSING", "start_id": sid,
                        "fix": "Regenerate the package with build_onepack; a generated package cannot bypass the cognition contract."}
            return None
        if str(contract.get("enabled", True)).lower() in {"false", "0", "no"}:
            return None
        if str(contract.get("mode") or "PACKAGE").upper() != "PACKAGE":
            return {"error": "COGNITION_CODE_INDEX_REQUIRED", "start_id": sid,
                    "fix": "CODE mode needs an authored code cognition index and receipt; PACKAGE briefs do not substitute for code cognition."}
        if (self.root / "MODEL/COGNITION.json").is_file():
            mstate = model_index.check(self.root)
            if mstate.get("status") != "ALIGNED":
                return {"error": "COGNITION_MODEL_INDEX_INVALID", "start_id": sid,
                        "status": mstate.get("status"),
                        "fix": "Regenerate MODEL/COGNITION.json from the current MODEL before dispatch."}
        try:
            brief = self.cognition_brief(sid)
        except Exception as exc:
            return {"error": "COGNITION_BRIEF_BUILD_FAILED", "start_id": sid, "detail": str(exc),
                    "fix": "Fix the plan/capsule inputs before dispatch."}
        if brief.get("unresolved_model_refs"):
            return {"error": "COGNITION_MODEL_REF_UNKNOWN", "start_id": sid,
                    "refs": brief["unresolved_model_refs"],
                    "fix": "Bind model_refs to MODEL_COGNITION entries before dispatch."}
        receipt = cognition.valid_receipt(self.root, sid, brief, contract)
        if receipt:
            if contract.get("package_required") is True:
                try:
                    pbrief = cognition.build_package_brief(self.root, *self.detect()[:2], contract)
                except Exception as exc:
                    return {"error": "PACKAGE_COGNITION_BRIEF_FAILED", "start_id": sid, "detail": str(exc),
                            "fix": "Regenerate the package cognition brief before dispatch."}
                if not cognition.valid_receipt(self.root, "PACKAGE", pbrief, contract):
                    return {"error": "PACKAGE_COGNITION_RECEIPT_MISSING", "start_id": sid,
                            "brief_digest": pbrief.get("brief_digest"),
                            "fix": "Run cognition package-brief, package-challenge and package-attest."}
            return None
        receipts = cognition.load_receipts(self.root)
        related = [r for r in (receipts.get("receipts") or [])
                   if isinstance(r, dict) and str(r.get("start_id")) == sid]
        if related:
            last = related[-1]
            try:
                total = int(last.get("challenge_total") or 0)
                passed = int(last.get("challenge_passed") or 0)
            except (TypeError, ValueError, OverflowError):
                total, passed = 0, 0
            threshold = cognition.number(contract.get("pass_percent"), 80, 0, 100)
            if total < 1 or passed > total or (total and passed * 100.0 / total < threshold):
                return {"error": "COGNITION_RECEIPT_SCORE", "start_id": sid,
                        "last_receipt": last.get("receipt_id"),
                        "fix": "Re-run challenge/attest; the stored receipt does not meet the pass threshold."}
            if not last.get("attestation_path") or not last.get("attestation_digest"):
                return {"error": "COGNITION_RECEIPT_UNVERIFIED", "start_id": sid,
                        "last_receipt": last.get("receipt_id"),
                        "fix": "Re-run attest so the receipt binds a stored challenge/answer record."}
            return {"error": "COGNITION_RECEIPT_STALE", "start_id": sid,
                    "brief_digest": brief.get("brief_digest"),
                    "last_receipt": last.get("receipt_id"),
                    "fix": "The plan or Task capsules changed. Re-read the brief, run challenge and attest."}
        return {"error": "COGNITION_RECEIPT_MISSING", "start_id": sid,
                "brief_digest": brief.get("brief_digest"),
                "fix": "Run cognition brief, challenge and attest before start/dispatch."}

    def check_tech_design_index(self, starts, tasks):
        """TECH_DESIGN is a first-class ledger when it is a truth source."""
        source_id, source_doc = self.source_index_doc("TECH_DESIGN")
        if source_doc is not None:
            doc = build_source_index.plan_view(source_doc, "TECH_DESIGN")
        else:
            path = self.root / "EXECUTION/TECH_DESIGN_INDEX.json"
            if not path.is_file():
                self.add("P1", "TECH_DESIGN_INDEX_MISSING", "EXECUTION/TECH_DESIGN_INDEX.json",
                         "The registry declares TECH_DESIGN but the package has no frozen index.",
                         "Build EXECUTION/SOURCE_INDEX/<source_id>.json with build_source_index.py before build_plan.py.")
                self.checked.append("tech-design-index")
                return
            doc = load(path, {})
        if not isinstance(doc, dict):
            self.add("P1", "TECH_DESIGN_INDEX_INVALID", "EXECUTION/TECH_DESIGN_INDEX.json",
                     "TECH_DESIGN index is not a JSON object.", "Rebuild the canonical SOURCE_INDEX with build_source_index.py.")
            self.checked.append("tech-design-index")
            return
        if str(doc.get("kind") or "") != "TECH_DESIGN_INDEX":
            self.add("P1", "TECH_DESIGN_INDEX_KIND", "EXECUTION/TECH_DESIGN_INDEX.json",
                     f"kind={doc.get('kind')!r}.", "Rebuild the canonical SOURCE_INDEX with build_source_index.py.")
        review = doc.get("review") if isinstance(doc.get("review"), dict) else {}
        if str(review.get("verdict") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}:
            self.add("P1", "TECH_DESIGN_REVIEW_PENDING", "EXECUTION/TECH_DESIGN_INDEX.json",
                     "TECH_DESIGN index has no PASS review.", "Review the technical design ledger.")
        statements = [s for s in (doc.get("statements") or []) if isinstance(s, dict)]
        blocks = [b for b in (doc.get("blocks") or []) if isinstance(b, dict)]
        sections = [s for s in (doc.get("sections") or []) if isinstance(s, dict)]
        registry = load(self.root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
        rows = [s for s in (registry.get("sources") or []) if isinstance(s, dict)
                and str(s.get("kind") or "").upper() == "TECH_DESIGN"]
        meta = doc.get("tech_design") if isinstance(doc.get("tech_design"), dict) else {}
        rel = str(meta.get("path") or "")
        digest = str(meta.get("digest") or meta.get("sha256") or "")
        if not rows:
            self.add("P1", "TECH_DESIGN_SOURCE_MISSING", "EXECUTION/SOURCE_REGISTRY.json",
                     "TECH_DESIGN index exists but the registry has no TECH_DESIGN source.",
                     "Declare the source in SOURCE_REGISTRY.json and recompile.")
        else:
            row = rows[0]
            if rel != str(row.get("path") or "") or digest != str(row.get("digest") or ""):
                self.add("P1", "TECH_DESIGN_SOURCE_MISMATCH", "EXECUTION/TECH_DESIGN_INDEX.json",
                         "Index source path/digest differs from the registry.",
                         "Rebuild the index from the registry source; do not relabel it.")
        task_ids = {str(t.get("task_id")) for t in tasks if isinstance(t, dict)}
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        case_ids = {str(g.get("gate_id") or g.get("acceptance_id"))
                    for g in (acc.get("gates") or []) if isinstance(g, dict)}
        plan_doc = (load(self.root / "construction/effective-plan.json", {})
                    or load(self.root / "ONEPACK_PLAN.json", {}) or {})
        per_must = isinstance(plan_doc, dict) and plan_doc.get("per_must_gates") is True
        generated_cases: dict[str, list[str]] = {}
        for row in ((load(self.root / "EXECUTION/COVERAGE_BINDINGS.json", {}) or {})
                    .get("bindings") or []):
            if isinstance(row, dict):
                sid = str(row.get("statement_id") or "")
                gates = [str(g) for g in (row.get("generated_gate_ids") or []) if str(g)]
                if sid and gates:
                    generated_cases[sid] = gates
        for st in statements:
            sid = str(st.get("statement_id") or "")
            if str(st.get("class") or "").upper() == "MUST":
                tid = str(st.get("task_id") or "")
                if tid not in task_ids:
                    self.add("P1", "TECH_DESIGN_MUST_UNASSIGNED", "EXECUTION/TECH_DESIGN_INDEX.json",
                             f"{sid}: task_id={tid!r}.", "Bind the clause to a planned Task.")
                cids = [str(c) for c in (st.get("case_ids") or [])]
                if not cids and per_must:
                    cids = generated_cases.get(sid, [])
                if not cids:
                    self.add("P1", "TECH_DESIGN_MUST_NO_CASE", "EXECUTION/TECH_DESIGN_INDEX.json",
                             f"{sid} has no case.", "Bind a statement-specific acceptance gate.")
                for cid in cids:
                    if cid not in case_ids:
                        self.add("P1", "TECH_DESIGN_UNKNOWN_CASE", "EXECUTION/TECH_DESIGN_INDEX.json",
                                 f"{sid}:{cid}.", "Use an acceptance gate that exists in the plan.")
        if rel:
            source = Path(rel) if Path(rel).is_absolute() else (self.root / rel)
            if not source.is_file():
                self.add("P1", "TECH_DESIGN_SOURCE_MISSING", "EXECUTION/TECH_DESIGN_INDEX.json",
                         f"Source {rel!r} is missing.", "Restore the reviewed TECH_DESIGN source.")
            else:
                text = source.read_text(encoding="utf-8-sig")
                actual = "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
                if not digest or actual != digest:
                    self.add("P1", "TECH_DESIGN_SOURCE_DRIFT", "EXECUTION/TECH_DESIGN_INDEX.json",
                             "TECH_DESIGN source changed after the index was frozen.",
                             "Rebuild the index; do not edit the source in place.")
                for problem in build_prd_index.ledger_problems(text, rel, blocks, statements)[:6]:
                    self.add("P1", "TECH_DESIGN_BLOCK_SOURCE_MISMATCH", "EXECUTION/TECH_DESIGN_INDEX.json",
                             problem, "Rebuild the canonical SOURCE_INDEX with build_source_index.py.")
                ranges = doc.get("processed_ranges") if isinstance(doc.get("processed_ranges"), list) else []
                for problem in build_prd_index.range_problems(text, sections, ranges)[:4]:
                    self.add("P1", "TECH_DESIGN_PROCESSED_RANGE_MISMATCH", "EXECUTION/TECH_DESIGN_INDEX.json",
                             problem, "Rebuild the ledger; every source line must be processed.")
        self.checked.append("tech-design-index")

    def check_source_bindings(self):
        mode = self.source_mode()
        registry = load(self.root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
        required = source_registry_v6.requires_bindings(registry)
        path = self.root / "EXECUTION/SOURCE_BINDINGS.json"
        if required:
            if not path.is_file():
                self.add("P1", "SOURCE_BINDINGS_MISSING", "EXECUTION/SOURCE_BINDINGS.json",
                         "A package with PRESENT PRD and TECH_DESIGN must carry reviewed source bindings.",
                         "Write construction/SOURCE_BINDINGS.json and rebuild the package.")
            else:
                doc = load(path, {})
                if not isinstance(doc, dict) or str(doc.get("status") or "").upper() != "PASS":
                    self.add("P1", "SOURCE_BINDINGS_INVALID", "EXECUTION/SOURCE_BINDINGS.json",
                             "Source bindings are not a PASS ledger.",
                             "Fix unbound/unknown/conflicting bindings and rebuild.")
                elif not doc.get("bindings"):
                    self.add("P1", "SOURCE_BINDINGS_EMPTY", "EXECUTION/SOURCE_BINDINGS.json",
                             "A DUAL package has an empty binding ledger.",
                             "Bind every PRD/TECH_DESIGN MUST clause.")
                else:
                    _, prd_source = self.source_index_doc("PRD")
                    _, td_source = self.source_index_doc("TECH_DESIGN")
                    prd = (build_source_index.plan_view(prd_source, "PRD")
                           if prd_source is not None
                           else load(self.root / "EXECUTION/PRD_INDEX.json", {}) or {})
                    td = (build_source_index.plan_view(td_source, "TECH_DESIGN")
                          if td_source is not None
                          else load(self.root / "EXECUTION/TECH_DESIGN_INDEX.json", {}) or {})
                    known = ({str(s.get("statement_id")) for s in (prd.get("statements") or [])}
                             | {str(s.get("statement_id")) for s in (td.get("statements") or [])})
                    for row in doc.get("bindings") or []:
                        if not isinstance(row, dict):
                            continue
                        for key in ("prd_statement_id", "tech_design_statement_id"):
                            if str(row.get(key) or "") not in known:
                                self.add("P1", "SOURCE_BINDING_UNKNOWN_STATEMENT",
                                         "EXECUTION/SOURCE_BINDINGS.json",
                                         f"{row.get('binding_id')}:{key}={row.get(key)!r}.",
                                         "Bind only clauses that exist in the frozen ledgers.")
        elif path.is_file():
            self.add("P1", "SOURCE_BINDINGS_OUT_OF_SCOPE", "EXECUTION/SOURCE_BINDINGS.json",
                     f"Bindings exist but mode={mode} has no PRD+TECH_DESIGN pair.",
                     "Remove the binding input or add the reviewed technical source.")
        self.checked.append("source-bindings")

    def check_scope_claims(self):
        registry = load(self.root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
        scope = str(registry.get("package_scope") or "").upper() if isinstance(registry, dict) else ""
        mode = self.source_mode()
        release = {}
        for rel in ("EXECUTION/RELEASE.json", "evidence/RELEASE.json",
                    "evidence/G-RELEASE/RELEASE.json"):
            path = self.root / rel
            if path.is_file():
                release = load(path, {}) or {}
                break
        release_go = (isinstance(release, dict)
                      and (str(release.get("record_verdict") or "").upper() == "GO"
                           or str(release.get("go_no_go") or "").upper() == "GO"
                           or str(release.get("status") or "").upper() in {"RELEASED", "GO"}))
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        release_contract = effective.get("release_contract") if isinstance(effective, dict) else None
        state_doc = load(self.root / "state/STATE.json", {}) or {}
        product_status = str(state_doc.get("product_status") or "").upper() if isinstance(state_doc, dict) else ""
        auth_doc = load(self.root / "EXECUTION/AUTHORIZATION.json", {}) or {}
        auth_scope = auth_doc.get("scope") if isinstance(auth_doc, dict) and isinstance(auth_doc.get("scope"), dict) else {}
        production_auth = bool(auth_doc.get("production_release") if isinstance(auth_doc, dict) else False) \
            or "production_release" in (auth_scope.get("actions") or []) \
            or "production" in (auth_scope.get("environments") or [])
        if scope == "TECHNICAL_CONSTRUCTION" and release_go:
            self.add("P1", "CLAIM_SCOPE_VIOLATION", "EXECUTION/RELEASE.json",
                     "A TECHNICAL_CONSTRUCTION package claims a release GO.",
                     "Remove the release claim or add the product source and review it.")
        if scope == "TECHNICAL_CONSTRUCTION" and product_status in {"COMPLETE", "DELIVERED", "DONE"}:
            self.add("P1", "CLAIM_SCOPE_VIOLATION", "state/STATE.json",
                     f"A TECHNICAL_CONSTRUCTION package claims product_status={product_status}.",
                     "Report the product dimension as absent/blocked until a product source exists.")
        if scope == "TECHNICAL_CONSTRUCTION" and production_auth:
            self.add("P1", "CLAIM_SCOPE_VIOLATION", "EXECUTION/AUTHORIZATION.json",
                     "A TECHNICAL_CONSTRUCTION package carries production-release authorization.",
                     "Scope authorization to technical construction; production requires a product source.")
        rc_scope = str((release_contract or {}).get("applicability") or "").upper() if isinstance(release_contract, dict) else ""
        rc_active = (isinstance(release_contract, dict)
                     and any(release_contract.get(k) for k in
                             ("producer_task", "order", "artifact", "authorization", "production_gate")))
        if mode == "TECH_DESIGN_ONLY" and (release_go or rc_active):
            self.add("P1", "RELEASE_REQUIRES_PRODUCT_SOURCE", "construction/effective-plan.json",
                     "A TECH_DESIGN_ONLY package cannot claim a release contract.",
                     "Remove the release contract or add a reviewed product source and use DUAL.")
        elif scope == "TECHNICAL_CONSTRUCTION" and rc_scope and rc_scope != "NOT_APPLICABLE":
            self.add("P1", "RELEASE_REQUIRES_PRODUCT_SOURCE", "construction/effective-plan.json",
                     "A TECHNICAL_CONSTRUCTION package declares a release contract.",
                     "Product release requires a reviewed product source (PRD or DUAL).")
        _, prd_index = self.source_index_doc("PRD")
        _, td_index = self.source_index_doc("TECH_DESIGN")
        if mode == "TECH_DESIGN_ONLY" and (
                prd_index is not None or (self.root / "EXECUTION/PRD_INDEX.json").is_file()):
            self.add("P1", "SOURCE_INDEX_OUT_OF_SCOPE", "EXECUTION/PRD_INDEX.json",
                     "A TECH_DESIGN_ONLY package carries a PRD ledger.",
                     "Remove the out-of-scope ledger or declare DUAL and review it.")
        if mode == "PRD_ONLY" and (
                td_index is not None or (self.root / "EXECUTION/TECH_DESIGN_INDEX.json").is_file()):
            self.add("P1", "SOURCE_INDEX_OUT_OF_SCOPE", "EXECUTION/TECH_DESIGN_INDEX.json",
                     "A PRD_ONLY package carries a TECH_DESIGN ledger.",
                     "Remove the out-of-scope ledger or declare DUAL and review it.")
        if mode != "PRD_ONLY":
            gaps_path = self.root / "EXECUTION/SOURCE_GAPS.json"
            if not gaps_path.is_file():
                self.add("P1", "SOURCE_GAPS_MISSING", "EXECUTION/SOURCE_GAPS.json",
                         "A multi-source package must declare its source gaps.",
                         "Rebuild with build_onepack.py --write.")
            else:
                gaps_doc = load(gaps_path, {})
                gaps = [g for g in (gaps_doc.get("gaps") or []) if isinstance(g, dict)]
                declared = {str(g.get("dimension")) for g in gaps}
                dims = registry.get("dimensions") if isinstance(registry, dict) else {}
                dims = dims if isinstance(dims, dict) else {}
                for dim, row in dims.items():
                    if (isinstance(row, dict)
                            and str(row.get("state") or "").upper() in {"ABSENT", "BLOCKED"}
                            and dim not in declared):
                        self.add("P1", "SOURCE_GAP_UNDECLARED", "EXECUTION/SOURCE_GAPS.json",
                                 f"{dim}: {row.get('state')} has no gap row.",
                                 "Declare the gap and its owner; do not silently treat it as covered.")
                for gap in gaps:
                    if str(gap.get("status") or "").upper() not in {"OPEN", "BLOCKED"}:
                        self.add("P1", "SOURCE_GAP_FALSE_CLOSURE", "EXECUTION/SOURCE_GAPS.json",
                                 f"{gap.get('gap_id')}: status={gap.get('status')!r}.",
                                 "A gap can only close with product/source evidence and review.")
            dims = registry.get("dimensions") if isinstance(registry, dict) else {}
            derived = [dim for dim, row in (dims or {}).items()
                       if isinstance(row, dict) and str(row.get("state") or "").upper() == "DERIVED"]
            if derived:
                reviews_doc = load(self.root / "EXECUTION/DERIVED_REVIEWS.json", {}) or {}
                reviewed = {str(r.get("dimension")): r for r in (reviews_doc.get("reviews") or [])
                            if isinstance(r, dict)}
                for dim in derived:
                    row = reviewed.get(dim) or {}
                    if (str(row.get("verdict") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}
                            or not str(row.get("reviewer") or "").strip()
                            or not row.get("evidence_ref")):
                        self.add("P2", "DERIVED_NOT_COVERED", "EXECUTION/DERIVED_REVIEWS.json",
                                 f"{dim}: derived dimension has no reviewed evidence.",
                                 "Review the derived contract or mark the dimension ABSENT.")
        self.checked.append("scope-claims")

    def check_prd_index(self, starts, tasks):
        if not self.generated:
            self._skip("non-generated package")
            return
        source_id, source_doc = self.source_index_doc("PRD")
        if source_doc is not None:
            doc = build_source_index.plan_view(source_doc, "PRD")
            path = build_source_index.index_path(self.root, source_id)
        else:
            path = self.root / "EXECUTION/PRD_INDEX.json"
            if not path.is_file():
                self.add("P1", "PRD_INDEX_MISSING", "EXECUTION/PRD_INDEX.json",
                         "No PRD index for a generated package.", "Record sections/statements and their locators.")
                return
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                self.add("P1", "PRD_INDEX_INVALID", "EXECUTION/PRD_INDEX.json",
                         "PRD_INDEX.json is not valid JSON.", "Restore a valid PRD index.")
                return
        if not isinstance(doc, dict):
            self.add("P1", "PRD_INDEX_INVALID", "EXECUTION/PRD_INDEX.json",
                     "PRD_INDEX.json is not a JSON object.", "Use an object with prd/sections/statements.")
            return

        summary = doc.get("summary") if isinstance(doc.get("summary"), dict) else {}
        sections = doc.get("sections") if isinstance(doc.get("sections"), list) else []
        statements = doc.get("statements") if isinstance(doc.get("statements"), list) else []
        blocks = doc.get("blocks") if isinstance(doc.get("blocks"), list) else None
        truncated = [str(st.get("statement_id") or "") for st in statements
                     if isinstance(st, dict)
                     and str(st.get("class") or "").upper() == "MUST"
                     and st.get("text_truncated") is True]
        if truncated:
            self.add("P1", "PRD_STATEMENT_TRUNCATED", "EXECUTION/PRD_INDEX.json",
                     f"{len(truncated)} MUST statement(s) were truncated: {truncated[:6]}.",
                     "Keep the full statement text and recompile; a truncated obligation is not coverage.")
        task_ids = {str(t.get("task_id")) for t in tasks if isinstance(t, dict)}
        gates = (load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}).get("gates") or []
        case_ids = {str(g.get("gate_id") or g.get("case_id")) for g in gates if isinstance(g, dict)}
        cov_rows = (load(self.root / "EXECUTION/COVERAGE.json", {}) or {}).get("requirements") or []
        plan_doc = (load(self.root / "construction/effective-plan.json", {}) or {})
        if not isinstance(plan_doc, dict) or not plan_doc:
            plan_doc = load(self.root / "ONEPACK_PLAN.json", {}) or {}
        per_must_gates = isinstance(plan_doc, dict) and plan_doc.get("per_must_gates") is True
        reviewed_unclassified: set[str] = set()
        try:
            derivation_doc = derivation.load(self.root, plan_doc if isinstance(plan_doc, dict) else {})
        except Exception:
            derivation_doc = {}
        for row in (derivation_doc.get("obligations") or []) if isinstance(derivation_doc, dict) else []:
            if isinstance(row, dict):
                reviewed_unclassified |= {str(x) for x in (row.get("source_statement_ids") or []) if str(x)}
        for row in (derivation_doc.get("exclusions") or []) if isinstance(derivation_doc, dict) else []:
            if isinstance(row, dict) and row.get("source_statement_id"):
                reviewed_unclassified.add(str(row["source_statement_id"]))
        binding_rows = ((load(self.root / "EXECUTION/COVERAGE_BINDINGS.json", {}) or {})
                        .get("bindings") or [])
        generated_cases: dict[str, list[str]] = {}
        for row in binding_rows:
            if not isinstance(row, dict):
                continue
            sid = str(row.get("statement_id") or "")
            for gid in row.get("generated_gate_ids") or []:
                if sid and str(gid):
                    generated_cases.setdefault(sid, []).append(str(gid))

        if summary.get("tasks") not in (None, len(tasks)):
            self.add("P2", "PRD_INDEX_TASK_COUNT", "EXECUTION/PRD_INDEX.json",
                     f"summary.tasks={summary.get('tasks')} != {len(tasks)}.", "Regenerate the summary.")
        if summary.get("starts") not in (None, len(starts)):
            self.add("P2", "PRD_INDEX_START_COUNT", "EXECUTION/PRD_INDEX.json",
                     f"summary.starts={summary.get('starts')} != {len(starts)}.", "Regenerate the summary.")

        # Section ledger: every PRD section must be read/extracted/reviewed or factually N/A.
        section_ids = set()
        unread, bad_ranges, unknown_statement, na_no_reason = [], [], [], []
        if not sections:
            self.add("P0", "PRD_SECTIONS_EMPTY", "EXECUTION/PRD_INDEX.json",
                     "No PRD sections.", "Build a section map; every section must be read or factual N/A.")
        for sec in sections:
            if not isinstance(sec, dict):
                continue
            sid = str(sec.get("section_id") or "<unknown>")
            section_ids.add(sid)
            status = str(sec.get("status") or "").upper()
            if status not in {"READ", "EXTRACTED", "REVIEWED", "NON_GOAL", "NA"}:
                unread.append(f"{sid}={status or 'MISSING'}")
            if status in {"NON_GOAL", "NA"} and not (sec.get("reason") or sec.get("na_reason")):
                na_no_reason.append(sid)
            a, b = sec.get("start_line"), sec.get("end_line")
            if not isinstance(a, int) or not isinstance(b, int) or a > b:
                bad_ranges.append(sid)
            for stmt_id in sec.get("statement_ids") or []:
                if str(stmt_id) not in {str(x.get("statement_id")) for x in statements if isinstance(x, dict)}:
                    unknown_statement.append(f"{sid}:{stmt_id}")
        if unread:
            self.add("P0", "PRD_UNREAD_SECTION", "EXECUTION/PRD_INDEX.json",
                     f"{len(unread)} section(s) not READ/EXTRACTED/REVIEWED: {', '.join(unread[:8])}.",
                     "Read every section; use NON_GOAL/NA only with a factual reason.")
        if na_no_reason:
            self.add("P1", "PRD_SECTION_NA_REASON", "EXECUTION/PRD_INDEX.json",
                     f"{len(na_no_reason)} NON_GOAL/NA section(s) lack a reason: {', '.join(na_no_reason[:8])}.",
                     "Record a factual reason for every NON_GOAL/NA section.")
        if bad_ranges:
            self.add("P1", "PRD_SECTION_RANGE", "EXECUTION/PRD_INDEX.json",
                     f"{len(bad_ranges)} section(s) have invalid line ranges: {', '.join(bad_ranges[:8])}.",
                     "Record source line ranges.")
        if unknown_statement:
            self.add("P1", "PRD_SECTION_UNKNOWN_STATEMENT", "EXECUTION/PRD_INDEX.json",
                     f"{len(unknown_statement)} section statement reference(s) are unknown.",
                     "Fix the statement references.")

        # Statement ledger: classification, locator, MUST -> Task -> case.
        allowed = {"MUST", "SHOULD", "COULD", "NON_GOAL", "OPEN", "ASSUMPTION", "DECISION", "REFERENCE"}
        class_counts = {c: 0 for c in allowed}
        seen, duplicates, unclassified, no_source, unknown_section = set(), [], [], [], []
        unassigned, no_case, unknown_task, unknown_case = [], [], [], []
        span_missing = []
        if str(doc.get("schema_version") or "") == "1.2":
            span_missing = [str(st.get("statement_id") or "<unknown>") for st in statements
                            if isinstance(st, dict) and st.get("text_span") is None]
        for st in statements:
            if not isinstance(st, dict):
                continue
            sid = str(st.get("statement_id") or "<unknown>")
            if sid in seen:
                duplicates.append(sid)
            seen.add(sid)
            cls = str(st.get("class") or "").upper()
            if cls == "UNCLASSIFIED" and sid in reviewed_unclassified:
                continue
            if cls not in allowed:
                unclassified.append(sid)
            else:
                class_counts[cls] += 1
            if not st.get("source_locator") or not st.get("section_id"):
                no_source.append(sid)
            elif str(st.get("section_id")) not in section_ids:
                unknown_section.append(sid)
            if cls == "MUST":
                tid = st.get("task_id")
                if not tid or str(tid).upper() == "UNASSIGNED":
                    unassigned.append(sid)
                elif str(tid) not in task_ids:
                    unknown_task.append(f"{sid}:{tid}")
                cids = [str(c) for c in (st.get("case_ids") or []) if str(c).upper() != "UNASSIGNED"]
                if not cids and per_must_gates:
                    cids = generated_cases.get(sid, [])
                if not cids:
                    no_case.append(sid)
                else:
                    bad = [c for c in cids if c not in case_ids]
                    if bad:
                        unknown_case.append(f"{sid}:{bad[0]}")
                    else:
                        pass
        if span_missing:
            self.add("P1", "PRD_STATEMENT_SPAN_MISSING", "EXECUTION/PRD_INDEX.json",
                     f"{len(span_missing)} statement(s) lack text_span: {span_missing[:6]}.",
                     "Rebuild the 1.2 ledger with build_prd_index; text_span is required for clause provenance.")
        if duplicates:
            self.add("P0", "PRD_DUPLICATE_STATEMENT", "EXECUTION/PRD_INDEX.json",
                     f"{len(duplicates)} duplicate statement ID(s): {', '.join(duplicates[:8])}.",
                     "Keep statement IDs stable and unique.")
        if unclassified:
            self.add("P0", "PRD_UNCLASSIFIED", "EXECUTION/PRD_INDEX.json",
                     f"{len(unclassified)} statement(s) have no valid class: {', '.join(unclassified[:8])}.",
                     "Classify every statement; UNCLASSIFIED must be zero.")
        if no_source:
            self.add("P1", "PRD_STATEMENT_NO_SOURCE", "EXECUTION/PRD_INDEX.json",
                     f"{len(no_source)} statement(s) lack source_locator/section_id.",
                     "Every statement must return to the PRD line/section.")
        if unknown_section:
            self.add("P1", "PRD_STATEMENT_UNKNOWN_SECTION", "EXECUTION/PRD_INDEX.json",
                     f"{len(unknown_section)} statement(s) reference an unknown section.",
                     "Fix the section reference.")
        if class_counts["MUST"]:
            if unassigned:
                self.add("P1", "PRD_MUST_UNASSIGNED", "EXECUTION/PRD_INDEX.json",
                         f"{len(unassigned)}/{class_counts['MUST']} MUST statement(s) have no Task.",
                         "Assign every MUST before calling the package executable.")
            if unknown_task:
                self.add("P1", "PRD_MUST_UNKNOWN_TASK", "EXECUTION/PRD_INDEX.json",
                         f"{len(unknown_task)} MUST statement(s) reference an unknown Task.",
                         "Bind every MUST to a real Task.")
            if no_case:
                self.add("P1", "PRD_MUST_NO_CASE", "EXECUTION/PRD_INDEX.json",
                         f"{len(no_case)}/{class_counts['MUST']} MUST statement(s) have no case_ids.",
                         "Bind a test case/oracle to every MUST.")
            if unknown_case:
                self.add("P1", "PRD_MUST_UNKNOWN_CASE", "EXECUTION/PRD_INDEX.json",
                         f"{len(unknown_case)} MUST statement(s) reference an unknown case.",
                         "Bind every MUST case to EXECUTION/ACCEPTANCE.json.")

        # Block ledger: every non-empty PRD block is a statement or an
        # explicitly-reasoned exclusion; no silent drops.
        statement_ids = {str(s.get("statement_id")) for s in statements if isinstance(s, dict)}
        schema = str(doc.get("schema_version") or "")
        strict_blocks = schema >= "1.1"
        effective_doc = load(self.root / "construction/effective-plan.json", {}) or {}
        if not isinstance(effective_doc, dict):
            effective_doc = {}
        plan_doc = effective_doc or (load(self.root / "ONEPACK_PLAN.json", {}) or {})
        plan_legacy = self._legacy_plan(plan_doc)
        sections_doc = [s for s in sections if isinstance(s, dict)]
        statement_blocks = excluded_blocks = 0
        statement_block_counts: dict[str, int] = {}
        bad_blocks: list = []
        unreasoned: list = []
        # The schema string is part of the mutable ledger. A 1.0 label cannot
        # downgrade a ledger that still carries 1.1 evidence, and the source
        # provenance below runs for every schema so deleting the evidence does
        # not help a non-legacy package either.
        downgraded = (schema == "1.0" and (
            blocks is not None or "block_parser" in doc
            or any(s.get("sha256") for s in sections_doc)))
        if downgraded:
            self.add("P1", "PRD_INDEX_VERSION", "EXECUTION/PRD_INDEX.json",
                     "PRD index claims schema 1.0 but carries 1.1 ledger fields.",
                     "Rebuild EXECUTION/PRD_INDEX.json with build_prd_index; do not relabel its schema.")
        if strict_blocks and str(doc.get("block_parser") or "") != build_prd_index.BLOCK_PARSER:
            self.add("P1", "PRD_BLOCK_PARSER", "EXECUTION/PRD_INDEX.json",
                     f"PRD index block_parser={doc.get('block_parser')!r}; the gate can only "
                     f"prove provenance against parser {build_prd_index.BLOCK_PARSER}.",
                     "Rebuild the ledger with build_prd_index; do not hand-write block rows.")
        if not statements:
            self.add("P1", "PRD_INDEX_NO_STATEMENTS", "EXECUTION/PRD_INDEX.json",
                     "PRD index has no statements for a generated package.",
                     "Build the ledger from the source; a non-empty PRD cannot have an empty statement set.")
        if blocks is None:
            self.add("P1" if strict_blocks else "P2", "PRD_BLOCK_LEDGER_MISSING",
                     "EXECUTION/PRD_INDEX.json",
                     "PRD index has no block ledger; block-level drops are not auditable.",
                     "Rebuild with build_prd_index so every block has a disposition.")
        elif not blocks:
            self.add("P1" if strict_blocks else "P2", "PRD_BLOCK_LEDGER_MISSING",
                     "EXECUTION/PRD_INDEX.json",
                     "PRD index has an empty block ledger.",
                     "Every non-empty PRD block must have a disposition.")
        else:
            bad_blocks, unknown_blocks, unreasoned, block_statement_missing = [], [], [], []
            duplicate_blocks, bad_ranges, excluded_with_statement, class_mismatch = [], [], [], []
            seen_blocks: set[str] = set()
            statement_block_ids: set[str] = set()
            statement_by_id = {str(s.get("statement_id")): s for s in statements if isinstance(s, dict)}
            section_by_id = {str(s.get("section_id")): s for s in sections if isinstance(s, dict)}
            prd_lines_value = (doc.get("prd") or {}).get("lines") if isinstance(doc.get("prd"), dict) else None
            statement_blocks = excluded_blocks = 0
            for block in blocks:
                if not isinstance(block, dict):
                    bad_blocks.append("<non-object>")
                    continue
                bid = str(block.get("block_id") or "")
                if (not bid or not isinstance(block.get("line_start"), int)
                        or isinstance(block.get("line_start"), bool)
                        or not isinstance(block.get("line_end"), int)
                        or isinstance(block.get("line_end"), bool)):
                    bad_blocks.append(bid or "<missing>")
                    continue
                if bid in seen_blocks:
                    duplicate_blocks.append(bid)
                seen_blocks.add(bid)
                a, b = block.get("line_start"), block.get("line_end")
                if a > b or a < 1 or (isinstance(prd_lines_value, int) and b > prd_lines_value):
                    bad_ranges.append(bid)
                section = section_by_id.get(str(block.get("section_id")))
                if section and isinstance(section.get("start_line"), int) and isinstance(section.get("end_line"), int):
                    if a < section["start_line"] or b > section["end_line"]:
                        bad_ranges.append(bid)
                if str(block.get("section_id")) not in section_ids:
                    unknown_blocks.append(bid)
                disposition = str(block.get("disposition") or "").upper()
                if disposition == "STATEMENT":
                    statement_blocks += 1
                    sids = block.get("statement_ids")
                    if not isinstance(sids, list) or not sids:
                        sids = [block.get("statement_id")] if block.get("statement_id") else []
                    if not sids:
                        block_statement_missing.append(f"{bid}:MISSING")
                    classes = []
                    for sid_raw in sids:
                        sid = str(sid_raw)
                        statement_block_counts[sid] = statement_block_counts.get(sid, 0) + 1
                        if sid not in statement_ids:
                            block_statement_missing.append(f"{bid}:{sid or 'MISSING'}")
                        else:
                            statement_block_ids.add(sid)
                            st = statement_by_id.get(sid) or {}
                            classes.append(str(st.get("class") or "").upper())
                    if classes:
                        unique = sorted(set(classes))
                        aggregate = unique[0] if len(unique) == 1 else "MIXED"
                        if str(block.get("class") or "").upper() != aggregate:
                            class_mismatch.append(f"{bid}:{aggregate}")
                        if block.get("classes") not in (None, classes):
                            class_mismatch.append(f"{bid}:classes")
                elif disposition == "EXCLUDED":
                    excluded_blocks += 1
                    if not str(block.get("exclude_reason") or "").strip():
                        unreasoned.append(bid)
                    if (block.get("statement_id") or block.get("statement_ids")
                            or block.get("class")):
                        excluded_with_statement.append(bid)
                    if str(block.get("excluded_by") or "") == "REVIEW":
                        for problem in build_prd_index.exclusion_fields_problems(block):
                            self.add("P1", "PRD_BLOCK_EXCLUSION_INVALID",
                                     "EXECUTION/PRD_INDEX.json", f"{bid}: {problem}",
                                     "Record the owner, decision, original obligations and normative flag for the review exclusion.")
                else:
                    bad_blocks.append(f"{bid}:{disposition or 'MISSING'}")
            if bad_blocks:
                self.add("P1", "PRD_BLOCK_INVALID", "EXECUTION/PRD_INDEX.json",
                         f"{len(bad_blocks)} block(s) lack a valid id/range/disposition: {bad_blocks[:8]}.",
                         "Give every block a STATEMENT or reasoned EXCLUDED disposition.")
            if unknown_blocks:
                self.add("P1", "PRD_BLOCK_UNKNOWN_SECTION", "EXECUTION/PRD_INDEX.json",
                         f"{len(unknown_blocks)} block(s) reference an unknown section: {unknown_blocks[:8]}.",
                         "Fix the block section references.")
            if unreasoned:
                self.add("P0", "PRD_BLOCK_EXCLUDE_NO_REASON", "EXECUTION/PRD_INDEX.json",
                         f"{len(unreasoned)} excluded block(s) lack a reason: {unreasoned[:8]}.",
                         "Record why each non-business block is excluded.")
            if block_statement_missing:
                self.add("P1", "PRD_BLOCK_STATEMENT_MISSING", "EXECUTION/PRD_INDEX.json",
                         f"{len(block_statement_missing)} statement block(s) point to missing statements: "
                         f"{block_statement_missing[:8]}.",
                         "Rebuild the ledger; do not delete a statement without excluding its block.")
            if duplicate_blocks:
                self.add("P1", "PRD_BLOCK_DUPLICATE", "EXECUTION/PRD_INDEX.json",
                         f"{len(duplicate_blocks)} duplicate block id(s): {duplicate_blocks[:8]}.",
                         "Keep block IDs unique and stable.")
            if bad_ranges:
                self.add("P1", "PRD_BLOCK_RANGE", "EXECUTION/PRD_INDEX.json",
                         f"{len(bad_ranges)} block(s) have invalid or out-of-section ranges: {bad_ranges[:8]}.",
                         "Point every block at its real source lines.")
            if excluded_with_statement:
                self.add("P1", "PRD_BLOCK_EXCLUDED_LIVE", "EXECUTION/PRD_INDEX.json",
                         f"{len(excluded_with_statement)} excluded block(s) still carry a statement/class: "
                         f"{excluded_with_statement[:8]}.",
                         "An excluded block has no live statement; rebuild the ledger.")
            if class_mismatch:
                self.add("P1", "PRD_BLOCK_CLASS", "EXECUTION/PRD_INDEX.json",
                         f"{len(class_mismatch)} block(s) disagree with their statement class: {class_mismatch[:8]}.",
                         "Keep one class per block/statement.")
            if statement_blocks + excluded_blocks != len(blocks):
                self.add("P1", "PRD_BLOCK_ACCOUNTING", "EXECUTION/PRD_INDEX.json",
                         f"{len(blocks)} blocks but {statement_blocks} statements + {excluded_blocks} excluded.",
                         "Account for every block.")
            if statement_ids != statement_block_ids:
                self.add("P1" if strict_blocks else "P2", "PRD_STATEMENT_WITHOUT_BLOCK",
                         "EXECUTION/PRD_INDEX.json",
                         f"statement IDs and statement blocks are not a bijection: "
                         f"missing blocks={sorted(statement_ids - statement_block_ids)[:6]}, "
                         f"block-only={sorted(statement_block_ids - statement_ids)[:6]}.",
                         "Every statement must return to exactly one block; rebuild the ledger.")
            repeated_statement_blocks = sorted(
                sid for sid, count in statement_block_counts.items() if count != 1)
            if repeated_statement_blocks:
                self.add("P1", "PRD_BLOCK_ONE_TO_ONE", "EXECUTION/PRD_INDEX.json",
                         f"{len(repeated_statement_blocks)} statement(s) own more than one statement block: "
                         f"{repeated_statement_blocks[:8]}.",
                         "One statement has exactly one source block; rebuild the ledger.")

        # PRD source identity: the source file must still match the ledger.
        prd_meta = doc.get("prd") if isinstance(doc.get("prd"), dict) else {}
        prd_digest = str(prd_meta.get("digest") or prd_meta.get("sha256") or "")
        prd_rel = str(prd_meta.get("path") or "")
        if not prd_rel:
            self.add("P2" if plan_legacy else "P1", "PRD_SOURCE_MISSING",
                     "EXECUTION/PRD_INDEX.json",
                     "PRD index does not name its source file.",
                     "Record prd.path so the source can be re-hashed; a non-legacy package has no "
                     "source provenance without it.")
        else:
            source_path = Path(prd_rel) if Path(prd_rel).is_absolute() else (self.root / prd_rel)
            if not source_path.is_file():
                self.add("P2" if plan_legacy else "P1", "PRD_SOURCE_MISSING",
                         "EXECUTION/PRD_INDEX.json",
                         f"PRD source {prd_rel!r} is missing.",
                         "Restore the source or rebuild the ledger from it; a non-legacy package has no "
                         "source provenance without it.")
            else:
                source_text = source_path.read_text(encoding="utf-8-sig")
                actual_digest = "sha256:" + hashlib.sha256(source_text.encode("utf-8")).hexdigest()
                if not prd_digest or prd_digest != actual_digest:
                    self.add("P1", "PRD_SOURCE_DRIFT", "EXECUTION/PRD_INDEX.json",
                             "PRD source changed after the index was frozen.",
                             "Rebuild the PRD index from the current source; do not edit statements by hand.")
                if isinstance(prd_meta.get("lines"), int) and prd_meta.get("lines") != len(source_text.splitlines()):
                    self.add("P1", "PRD_SOURCE_LINES", "EXECUTION/PRD_INDEX.json",
                             "PRD line count differs from the source.", "Rebuild the PRD index.")
                try:
                    source_path.resolve().relative_to(self.root.resolve())
                except ValueError:
                    self.add("P1", "PRD_SOURCE_OUTSIDE", "EXECUTION/PRD_INDEX.json",
                             f"PRD source {prd_rel!r} is outside the package root.",
                             "The package PRD is the only executable source; restore docs/prd/PRD.md "
                             "and rebuild the ledger from it.")
                block_rows = blocks if isinstance(blocks, list) else []
                problems = build_prd_index.ledger_problems(
                    source_text, prd_rel, block_rows, statements, schema)
                if problems:
                    self.add("P1", "PRD_BLOCK_SOURCE_MISMATCH", "EXECUTION/PRD_INDEX.json",
                             f"{len(problems)} ledger block(s) do not match the source parse: "
                             f"{problems[:6]}.",
                             "Rebuild EXECUTION/PRD_INDEX.json from the source with build_prd_index; "
                             "a block may only change disposition through a recorded review exclusion.")
                if not plan_legacy:
                    ranges = doc.get("processed_ranges") if isinstance(doc.get("processed_ranges"), list) else []
                    range_issues = build_prd_index.range_problems(source_text, sections_doc, ranges)
                    if range_issues:
                        self.add("P1", "PRD_PROCESSED_RANGE_MISMATCH", "EXECUTION/PRD_INDEX.json",
                                 f"processed_ranges do not match the source/section map: {range_issues[:6]}.",
                                 "Rebuild the chunk ledger with build_prd_index; every range needs a true "
                                 "digest, its real section ids and full coverage.")

        # Bind the mutable index to the plan that was compiled from it.
        effective = effective_doc
        compiler = effective.get("compiler") if isinstance(effective, dict) and isinstance(effective.get("compiler"), dict) else {}
        if compiler:
            bound = str(compiler.get("prd_index_sha256") or "")
            actual_index = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
            if not bound or bound != actual_index:
                self.add("P1", "PRD_INDEX_DRIFT", "EXECUTION/PRD_INDEX.json",
                         "PRD index changed after the plan was compiled.",
                         "Rebuild the plan from the current PRD index; do not prune the ledger.")
        elif not self._legacy_plan(effective):
            self.add("P2", "PRD_INDEX_UNBOUND", "EXECUTION/PRD_INDEX.json",
                     "Plan carries no compiler PRD index digest; the ledger is not bound to the plan.",
                     "Compile the plan with build_plan.py so compiler.prd_index_sha256 is recorded.")
        plan_sources = set()
        for row in (effective.get("coverage") if isinstance(effective, dict) else []) or []:
            if not isinstance(row, dict) or not row.get("source_id"):
                continue
            kind = str(row.get("source_kind") or "").upper()
            key = str(row.get("source_key") or "")
            if kind and kind != "PRD":
                continue
            if key and key not in {"prd", str(self.source_index_doc("PRD")[0] or "prd")}:
                continue
            plan_sources.add(str(row["source_id"]))
        if plan_sources:
            missing_in_index = sorted(plan_sources - statement_ids)
            if missing_in_index:
                self.add("P1", "PRD_INDEX_PLAN_MISMATCH", "EXECUTION/PRD_INDEX.json",
                         f"Plan/coverage claim {len(missing_in_index)} source(s) missing from the PRD ledger: "
                         f"{missing_in_index[:8]}.",
                         "Restore the dropped statements/blocks or recompile the plan from a reviewed ledger.")
            required_missing = sorted(
                str(s.get("statement_id")) for s in statements
                if isinstance(s, dict)
                and str(s.get("class") or "").upper() in {"MUST", "SHOULD", "COULD"}
                and str(s.get("statement_id")) not in plan_sources)
            if required_missing:
                self.add("P1", "PRD_INDEX_UNMAPPED", "EXECUTION/PRD_INDEX.json",
                         f"{len(required_missing)} normative statement(s) have no plan coverage: "
                         f"{required_missing[:8]}.",
                         "Map every MUST/SHOULD/COULD statement to a Task/case.")

        # Declared coverage totals must match the statement ledger.
        cov = doc.get("coverage") if isinstance(doc.get("coverage"), dict) else {}
        expected = {
            "must_total": class_counts["MUST"], "must_assigned": class_counts["MUST"] - len(unassigned) - len(unknown_task),
            "must_with_case": class_counts["MUST"] - len(no_case) - len(unknown_case),
            "should_total": class_counts["SHOULD"], "could_total": class_counts["COULD"],
            "non_goal_total": class_counts["NON_GOAL"], "open_total": class_counts["OPEN"],
        }
        for key, actual in expected.items():
            declared = cov.get(key, summary.get(key))
            if (key == "must_with_case" and per_must_gates and generated_cases):
                # The frozen source index was built before plan gates existed;
                # per-MUST gates are the case, so the pre-plan count is stale.
                continue
            if declared is not None and declared != actual:
                self.add("P1", "PRD_COVERAGE_COUNT_MISMATCH", "EXECUTION/PRD_INDEX.json",
                         f"{key}={declared} but statement ledger={actual}.", "Recompute coverage from the ledger.")
        if not cov:
            self.add("P1", "PRD_COVERAGE_SUMMARY_MISSING", "EXECUTION/PRD_INDEX.json",
                     "No machine coverage totals for the PRD ledger.",
                     "Record must_total/must_assigned/must_with_case and non-MUST totals.")
        if strict_blocks:
            required_cov = {"must_total", "must_assigned", "must_with_case", "should_total",
                            "could_total", "non_goal_total", "open_total", "unclassified",
                            "orphan", "blocks_total", "blocks_statements", "blocks_excluded",
                            "blocks_unaccounted", "excluded_without_reason"}
            missing_cov = sorted(required_cov - set(cov))
            if missing_cov:
                self.add("P1", "PRD_COVERAGE_INCOMPLETE", "EXECUTION/PRD_INDEX.json",
                         f"Coverage lacks {missing_cov}.", "Recompute coverage from the block ledger.")
        if blocks is not None:
            aggregate_expected = {
                "blocks_total": len(blocks),
                "blocks_statements": statement_blocks,
                "blocks_excluded": excluded_blocks,
                "blocks_unaccounted": len(bad_blocks),
                "excluded_without_reason": len(unreasoned),
            }
            for key, actual in aggregate_expected.items():
                if key in cov and _int(cov.get(key), -1) != actual:
                    self.add("P1", "PRD_COVERAGE_COUNT_MISMATCH", "EXECUTION/PRD_INDEX.json",
                             f"coverage.{key}={cov.get(key)!r} but recomputed={actual}.",
                             "Recompute coverage from the block ledger.")
        try:
            unclassified_total = int(cov.get("unclassified", 0) or 0)
            orphan_total = int(cov.get("orphan", 0) or 0)
        except (TypeError, ValueError, OverflowError):
            self.add("P1", "PRD_COVERAGE_INVALID", "EXECUTION/PRD_INDEX.json",
                     "coverage.unclassified/orphan is not an integer.",
                     "Recompute coverage from the ledger.")
            unclassified_total = orphan_total = 0
        if unclassified_total != 0 or orphan_total != 0:
            self.add("P0", "PRD_COVERAGE_NOT_CLOSED", "EXECUTION/PRD_INDEX.json",
                     "coverage.unclassified/orphan is not zero.", "Classify/assign every statement before handoff.")

        # Chunk ledger: processed_ranges must cover the whole PRD, no holes.
        prd = doc.get("prd") if isinstance(doc.get("prd"), dict) else {}
        lines = prd.get("lines")
        ranges = doc.get("processed_ranges") if isinstance(doc.get("processed_ranges"), list) else []
        if not isinstance(lines, int) or lines <= 0:
            self.add("P1", "PRD_LINES_MISSING", "EXECUTION/PRD_INDEX.json",
                     "PRD line count is missing or invalid.", "Record prd.lines so the chunk ledger can be checked.")
        elif not ranges:
            self.add("P1", "PRD_PROCESSED_RANGES_MISSING", "EXECUTION/PRD_INDEX.json",
                     "No processed_ranges chunk ledger.", "Record every read chunk and cover all PRD lines.")
        else:
            intervals = []
            for r in ranges:
                if (isinstance(r, dict) and isinstance(r.get("start_line"), int)
                        and isinstance(r.get("end_line"), int)
                        and not isinstance(r.get("start_line"), bool)
                        and not isinstance(r.get("end_line"), bool)):
                    if r["start_line"] < 1 or r["end_line"] > lines or r["start_line"] > r["end_line"]:
                        self.add("P1", "PRD_PROCESSED_RANGE_INVALID", "EXECUTION/PRD_INDEX.json",
                                 f"Invalid processed range {r['start_line']}..{r['end_line']} for {lines} lines.",
                                 "Use bounded integer ranges.")
                        continue
                    intervals.append((r["start_line"], r["end_line"]))
            if not intervals:
                self.add("P1", "PRD_PROCESSED_RANGE_INVALID", "EXECUTION/PRD_INDEX.json",
                         "processed_ranges has no valid start_line/end_line pair.",
                         "Use integer line ranges for every processed chunk.")
            else:
                intervals.sort()
                cursor = 1
                hole = None
                for a, b in intervals:
                    if a > cursor:
                        hole = (cursor, a - 1)
                        break
                    cursor = max(cursor, b + 1)
                if hole:
                    self.add("P0", "PRD_UNPROCESSED_RANGE", "EXECUTION/PRD_INDEX.json",
                             f"Lines {hole[0]}-{hole[1]} are not covered by any processed range.",
                             "Read every chunk; no unprocessed PRD line.")
                elif cursor <= lines:
                    self.add("P0", "PRD_UNPROCESSED_TAIL", "EXECUTION/PRD_INDEX.json",
                             f"Lines {cursor}-{lines} are not covered.", "Read the remaining sections/appendices.")

        # Independent intake review receipt.
        review = doc.get("review") if isinstance(doc.get("review"), dict) else {}
        verdict = str(review.get("verdict") or "").upper()
        if verdict not in {"PASS", "PASS_WITH_LIMITATIONS"}:
            self.add("P1", "PRD_REVIEW_PENDING", "EXECUTION/PRD_INDEX.json",
                     f"PRD Intake review verdict={verdict or 'MISSING'}.",
                     "Record PASS/PASS_WITH_LIMITATIONS after an independent review.")
        if not review.get("reviewer"):
            self.add("P1", "PRD_REVIEWER_MISSING", "EXECUTION/PRD_INDEX.json",
                     "No independent reviewer for PRD Intake.", "Record the reviewer/context.")

        # Existing mapping check: every indexed statement needs a coverage row.
        if statements:
            cov_ids = {str(c.get("source_id")) for c in cov_rows if isinstance(c, dict)}
            missing = sorted({str(s.get("statement_id")) for s in statements if isinstance(s, dict)} - cov_ids)
            if missing:
                self.add("P1", "PRD_INDEX_UNMAPPED", "EXECUTION/PRD_INDEX.json",
                         f"{len(missing)} PRD statement(s) have no coverage row.", "Map every PRD statement to Task/case.")
        self.checked.append("prd-index")

    def check_domain_gate(self):
        """A package that carries domain packs must pass the domain gate.

        `onepack verify` used to ignore `audit_domains`; a package with failing
        domain contracts could therefore look executable. Run the live domain
        gate instead of trusting a possibly stale DOMAIN_GATE.json.
        """
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        profile = str(plan.get("profile") or "").lower()
        domains = self.root / "CURRENT_SPEC/domains"
        packs = [p for p in domains.glob("*/manifest.json") if p.is_file()] if domains.is_dir() else []
        if not packs:
            if self.generated and profile == "commerce":
                self.add("P1", "DOMAIN_PACKS_REQUIRED", "CURRENT_SPEC/domains/",
                         "Commerce profile package carries no domain packs.",
                         "Build domain packs from the current PRD and run audit_domains before handoff.")
            self.checked.append("domain-gate")
            return
        if self.generated and profile == "commerce":
            _prd_sid, _prd_source = self.source_index_doc("PRD")
            if _prd_source is not None:
                prd_digest = str(_prd_source.get("source_digest") or "")
            else:
                prd = load(self.root / "EXECUTION/PRD_INDEX.json", {}) or {}
                prd_digest = str((prd.get("prd") or {}).get("digest") or "")
            cognition = load(self.root / "MODEL/COGNITION.json", {}) or {}
            model_source = str(cognition.get("source_digest") or "")
            model_index = str(cognition.get("index_digest") or "")
            plan_path = self.root / "ONEPACK_PLAN.json"
            plan_doc = load(plan_path, {}) if plan_path.is_file() else {}
            plan_digest = ("sha256:" + hashlib.sha256(
                json.dumps(plan_doc, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
                if isinstance(plan_doc, dict) and plan_doc else "")
            effective = load(self.root / "construction/effective-plan.json", {}) or {}
            compiler = effective.get("compiler") if isinstance(effective.get("compiler"), dict) else {}
            compiler_version = str(compiler.get("compiler_version") or "")
            stale, stale_model, stale_plan, stale_compiler, missing_digest = [], [], [], [], []
            required_digests = ("source_digest", "model_source_digest", "model_index_digest",
                                "plan_digest", "compiler_version")
            for manifest_path in packs:
                m = load(manifest_path, {}) or {}
                name = str(manifest_path.parent.name)
                absent = [key for key in required_digests if not str(m.get(key) or "")]
                if absent:
                    missing_digest.append(f"{name}:{','.join(absent)}")
                if not prd_digest or str(m.get("source_digest") or "") != prd_digest:
                    stale.append(name)
                if model_source and m.get("model_source_digest") and str(m.get("model_source_digest")) != model_source:
                    stale_model.append(name)
                if model_index and m.get("model_index_digest") and str(m.get("model_index_digest")) != model_index:
                    stale_model.append(name)
                if plan_digest and m.get("plan_digest") and str(m.get("plan_digest")) != plan_digest:
                    stale_plan.append(name)
                if compiler_version and m.get("compiler_version") and str(m.get("compiler_version")) != compiler_version:
                    stale_compiler.append(name)
            if missing_digest:
                self.add("P1", "DOMAIN_PACK_DIGEST_MISSING", "CURRENT_SPEC/domains/",
                         f"Commerce domain packs lack required source digests: {missing_digest[:8]}",
                         "Rebuild each pack with build_domains so source/model/plan/compiler digests are recorded.")
            if stale:
                self.add("P1", "DOMAIN_PACK_SOURCE_STALE", "CURRENT_SPEC/domains/",
                         f"Domain packs lack the current PRD digest: {stale[:8]}",
                         "Rebuild each pack from EXECUTION/PRD_INDEX.json and record source_digest.")
            if stale_model:
                self.add("P1", "DOMAIN_PACK_MODEL_STALE", "CURRENT_SPEC/domains/",
                         f"Domain packs lack the current MODEL digest: {sorted(set(stale_model))[:8]}",
                         "Rebuild each pack from the current MODEL/COGNITION.json.")
            if stale_plan:
                self.add("P1", "DOMAIN_PACK_PLAN_STALE", "CURRENT_SPEC/domains/",
                         f"Domain packs were built from another plan: {stale_plan[:8]}",
                         "Rebuild each pack from the current ONEPACK_PLAN.json.")
            if stale_compiler:
                self.add("P1", "DOMAIN_PACK_COMPILER_STALE", "CURRENT_SPEC/domains/",
                         f"Domain packs use another compiler version: {sorted(set(stale_compiler))[:8]}",
                         "Rebuild each pack with the current build_plan/build_onepack.")
        # Run the skill's canonical checker, never package-controlled code.
        checker = Path(__file__).with_name("audit_domains.py")
        if not checker.is_file():
            self.add("P1", "DOMAIN_GATE_CHECKER_MISSING", "checks/audit_domains.py",
                     "Package carries domain packs but has no audit_domains.py.",
                     "Copy the domain gate checker or remove the domain packs.")
            self.checked.append("domain-gate")
            return
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(checker), "--root", str(self.root), "--no-legacy", "--deep"],
                capture_output=True, text=True, timeout=180,
            )
            raw = (proc.stdout or "").strip()
            if not raw:
                raise ValueError(f"empty stdout (exit {proc.returncode}): {(proc.stderr or '')[-300:]}")
            doc = json.loads(raw)
            if not isinstance(doc, dict):
                raise ValueError("gate output is not a JSON object")
        except Exception as exc:  # noqa: BLE001
            self.add("P1", "DOMAIN_GATE_UNREADABLE", "checks/audit_domains.py",
                     f"Domain gate did not produce readable JSON: {exc}",
                     "Fix the domain gate/contracts and rerun onepack verify.")
            self.checked.append("domain-gate")
            return
        result = str(doc.get("result") or "").upper()
        if result not in {"PASS", "WARN", "FAIL"}:
            self.add("P1", "DOMAIN_GATE_UNREADABLE", "checks/audit_domains.py",
                     f"Domain gate result={result or 'MISSING'!r}; expected PASS/WARN/FAIL.",
                     "Fix the gate so it reports a structured result.")
            self.checked.append("domain-gate")
            return
        counts = doc.get("finding_counts")
        counts = counts if isinstance(counts, dict) else {}
        if result == "FAIL":
            self.add("P1", "DOMAIN_GATE_FAILED", "EXECUTION/DOMAIN_GATE.json",
                     f"Domain gate FAIL (P0={counts.get('P0', '?')}, P1={counts.get('P1', '?')}). "
                     "A package with failing domain contracts is not executable.",
                     "Fix the domain P1s (reviews, permissions, ownership, acceptance) and rerun the gate.")
        elif result == "WARN":
            self.add("P2", "DOMAIN_GATE_LIMITATIONS", "EXECUTION/DOMAIN_GATE.json",
                     f"Domain gate WARN (P2={counts.get('P2', '?')}); record the limitations.",
                     "Review the domain P2s before START; they do not block the package.")
        self.checked.append("domain-gate")

    def check_model_gate(self):
        """Commerce/hardened packages need a reviewed MODEL/, not just a plan."""
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("model-gate")
            return
        profile = str(plan.get("profile") or "").lower()
        flag = plan.get("model_required")
        flag_true = flag is True or str(flag).lower() in {"true", "1"}
        flag_false = flag is False or str(flag).lower() in {"false", "0"}
        legacy = self._legacy_plan(plan)
        model_dir = self.root / "MODEL"
        model_present = model_dir.is_dir() and any(model_dir.glob("*.json"))
        app_path = model_dir / "APPLICABILITY.json"
        app = load(app_path, {}) if app_path.is_file() else {}
        app = app if isinstance(app, dict) else {}
        app_decision = str(app.get("model_decision") or "").upper()
        sections = app.get("sections") if isinstance(app.get("sections"), dict) else {}
        review = app.get("review") if isinstance(app.get("review"), dict) else {}
        review_ok = (str(review.get("verdict") or "").upper() in {"PASS", "PASS_WITH_LIMITATIONS"}
                     and bool(str(review.get("reviewer") or "").strip()))
        required = flag_true or profile == "commerce" or model_present
        if not app and not legacy:
            self.add("P1", "MODEL_APPLICABILITY_MISSING", "MODEL/APPLICABILITY.json",
                     "Non-legacy package has no MODEL applicability declaration.",
                     "Declare REQUIRED/N/A per section with reasons, source_refs and an independent review.")
        if app_decision == "NOT_APPLICABLE":
            app_profile = str(app.get("profile") or "").lower()
            if profile and app_profile and app_profile != profile:
                self.add("P1", "MODEL_APPLICABILITY_PROFILE", "MODEL/APPLICABILITY.json",
                         f"applicability.profile={app_profile!r} != plan.profile={profile!r}.",
                         "Use the reviewed applicability for this package profile.")
            result = model_check.run(self.root)
            counts = result.get("finding_counts") or {}
            if result.get("result") not in {"PASS", "WARN"}:
                codes = [f.get("code") for f in result.get("findings") or []
                         if f.get("severity") in {"P0", "P1"}]
                self.add("P1", "MODEL_GATE_FAILED", "EXECUTION/MODEL_GATE.json",
                         f"MODEL gate FAIL for NOT_APPLICABLE (P1={counts.get('P1', '?')} codes={codes}).",
                         "Fix the applicability reasons/source_refs/review/conflicts and rerun.")
            self.checked.append("model-gate")
            return
        if app_decision not in {"REQUIRED", ""}:
            self.add("P1", "MODEL_APPLICABILITY_INVALID", "MODEL/APPLICABILITY.json",
                     f"model_decision={app_decision!r}; use REQUIRED or NOT_APPLICABLE.",
                     "Fix the applicability declaration.")
        if app_decision == "REQUIRED":
            required = True
            if flag_false:
                self.add("P2", "MODEL_FLAG_CONTRADICTS_APPLICABILITY", "construction/effective-plan.json",
                         "model_required=false contradicts MODEL/APPLICABILITY.json REQUIRED.",
                         "Keep the plan flag consistent with the reviewed applicability.")
        if not required and not model_present:
            self.checked.append("model-gate")
            return
        if not model_present:
            self.add("P1", "MODEL_MISSING", "MODEL/objects.json",
                     "Commerce/hardened package has no reviewed business model.",
                     "Author MODEL/objects.json, transactions.json, roles.json, journeys.json, pages.json, providers.json and ledger.json; then run model_check.py.")
            self.checked.append("model-gate")
            return
        checker = self.root / "scripts/model_check.py"
        if not checker.is_file():
            checker = self.root / "checks/model_check.py"
        if not checker.is_file():
            self.add("P1", "MODEL_CHECKER_MISSING", "scripts/model_check.py",
                     "MODEL/ exists but model_check.py is not in the package.",
                     "Regenerate the package or copy model_check.py into scripts/.")
            self.checked.append("model-gate")
            return
        contract = load(self.root / "EXECUTION/MODEL_CHECK_CONTRACT.json", {}) or {}
        if not isinstance(contract, dict) or not contract:
            self.add("P1", "MODEL_CHECK_CONTRACT_MISSING", "EXECUTION/MODEL_CHECK_CONTRACT.json",
                     "MODEL/ exists but the checker contract is missing.",
                     "Rebuild the package so model_check/model_index hashes are bound.")
            self.checked.append("model-gate")
            return
        if self._strict_evidence() and str(contract.get("review_binding") or "") != "content_digest/v1":
            self.add("P1", "MODEL_CHECK_CONTRACT_LEGACY", "EXECUTION/MODEL_CHECK_CONTRACT.json",
                     "The bundled model checker predates the content-bound applicability review.",
                     "Rebuild the package with the current model_check/model_index; v5.17 checkers cannot enforce the review binding.")
            self.checked.append("model-gate")
            return
        expected = str(contract.get("model_check_sha256") or "")
        expected_index = str(contract.get("model_index_sha256") or "")
        actual = "sha256:" + hashlib.sha256(checker.read_bytes()).hexdigest()
        if not expected or not expected_index:
            self.add("P1", "MODEL_CHECK_CONTRACT_INCOMPLETE", "EXECUTION/MODEL_CHECK_CONTRACT.json",
                     "The checker contract omits model_check_sha256 or model_index_sha256.",
                     "Rebuild the package; an omitted hash must not disable the binding.")
            self.checked.append("model-gate")
            return
        if expected != actual:
            self.add("P1", "MODEL_CHECKER_TAMPERED", "scripts/model_check.py",
                     "Model checker bytes differ from the generated contract.",
                     "Restore the generated model_check.py or rebuild the package.")
            self.checked.append("model-gate")
            return
        index_checker = self.root / "scripts/model_index.py"
        if not index_checker.is_file():
            index_checker = self.root / "checks/model_index.py"
        if not index_checker.is_file():
            self.add("P1", "MODEL_INDEX_CHECKER_MISSING", "scripts/model_index.py",
                     "MODEL/ exists but model_index.py is missing.", "Rebuild the package.")
            self.checked.append("model-gate")
            return
        actual_index = "sha256:" + hashlib.sha256(index_checker.read_bytes()).hexdigest()
        if expected_index != actual_index:
            self.add("P1", "MODEL_INDEX_CHECKER_TAMPERED", "scripts/model_index.py",
                     "Model index checker bytes differ from the generated contract.",
                     "Restore the generated model_index.py or rebuild the package.")
            self.checked.append("model-gate")
            return
        try:
            proc = subprocess.run([sys.executable, "-I", str(checker), "--root", str(self.root)],
                                  capture_output=True, text=True, timeout=120)
            raw = (proc.stdout or "").strip()
            if not raw:
                raise ValueError(f"empty stdout (exit {proc.returncode}): {(proc.stderr or '')[-300:]}")
            doc = json.loads(raw)
            if not isinstance(doc, dict):
                raise ValueError("model gate output is not a JSON object")
        except Exception as exc:  # noqa: BLE001
            self.add("P1", "MODEL_GATE_UNREADABLE", "scripts/model_check.py",
                     f"model_check.py did not produce readable JSON: {exc}",
                     "Fix MODEL/ or the checker and rerun onepack verify.")
            self.checked.append("model-gate")
            return
        result = str(doc.get("result") or "").upper()
        if result not in {"PASS", "WARN", "FAIL"}:
            self.add("P1", "MODEL_GATE_UNREADABLE", "scripts/model_check.py",
                     f"model_check result={result or 'MISSING'!r}; expected PASS/WARN/FAIL.",
                     "Fix the checker so it reports a structured result.")
            self.checked.append("model-gate")
            return
        counts = doc.get("finding_counts")
        counts = counts if isinstance(counts, dict) else {}
        if result == "FAIL":
            self.add("P1", "MODEL_GATE_FAILED", "EXECUTION/MODEL_GATE.json",
                     f"MODEL gate FAIL (P1={counts.get('P1', '?')}).",
                     "Fix the model structure/references and rerun model_check.py.")
        elif result == "WARN":
            self.add("P2", "MODEL_GATE_LIMITATIONS", "EXECUTION/MODEL_GATE.json",
                     f"MODEL gate WARN (P2={counts.get('P2', '?')}).",
                     "Review the model limitations before START.")
        if profile == "commerce" or flag_true or app_decision == "REQUIRED":
            self.check_model_coverage(plan)
        self.checked.append("model-gate")

    def check_model_coverage(self, plan: dict) -> None:
        """Every MODEL journey/page/object must reach the executable plan."""
        tasks = [t for t in (plan.get("tasks") or []) if isinstance(t, dict)]
        task_ids = {str(t.get("task_id")) for t in tasks}
        journeys_doc = load(self.root / "MODEL/journeys.json", {}) or {}
        model_journeys = {str(j.get("journey_id")) for j in (journeys_doc.get("journeys") or [])
                          if isinstance(j, dict) and j.get("journey_id")}
        plan_journeys = {str(j.get("journey_id")) for j in (plan.get("journey_registry") or [])
                         if isinstance(j, dict)}
        journey_na = plan.get("journey_na") if isinstance(plan.get("journey_na"), dict) else {}
        for jid in sorted(model_journeys - plan_journeys):
            approval = journey_na.get(jid) if isinstance(journey_na.get(jid), dict) else {}
            if not (approval.get("reason") and approval.get("reviewer")):
                self.add("P1", "MODEL_JOURNEY_UNMAPPED", jid,
                         "MODEL journey is absent from journey_registry.",
                         "Bind it to a Task or record journey_na with reason/reviewer.")
        pages_doc = load(self.root / "MODEL/pages.json", {}) or {}
        model_pages = {str(p.get("page_id")) for p in (pages_doc.get("pages") or [])
                       if isinstance(p, dict) and p.get("page_id")}
        owned = {str(pid) for t in tasks for pid in (t.get("page_ids") or [])}
        handoffs = load(self.root / "EXECUTION/DELIVERY_HANDOFFS.json", {}) or {}
        for page in (handoffs.get("pages") or []) if isinstance(handoffs, dict) else []:
            if isinstance(page, dict) and page.get("page_id"):
                owned.add(str(page.get("page_id")))
        page_na = plan.get("page_na") if isinstance(plan.get("page_na"), dict) else {}
        for pid in sorted(model_pages - owned):
            approval = page_na.get(pid) if isinstance(page_na.get(pid), dict) else {}
            if not (approval.get("reason") and approval.get("reviewer")):
                self.add("P1", "MODEL_PAGE_UNMAPPED", pid,
                         "MODEL page has no owning Task or delivery handoff.",
                         "Bind it to a Task page_ids or record page_na with reason/reviewer.")
        objects_doc = load(self.root / "MODEL/objects.json", {}) or {}
        for obj in objects_doc.get("objects") or []:
            if not isinstance(obj, dict):
                continue
            owner = str(obj.get("owner_task") or "")
            if owner and owner not in task_ids:
                self.add("P1", "MODEL_OBJECT_OWNER_UNKNOWN", str(obj.get("object_id") or "object"),
                         f"MODEL object owner_task {owner!r} is not a Task.",
                         "Bind the object owner to a real Task.")

    def check_construction_semantics(self, starts, tasks):
        """Reject mechanically generated construction contracts.

        A package can be structurally complete and still be unusable: one
        entity per Task, generic execute/read endpoints, template oracles, and
        route-compressed UI tasks. These are P1 construction-definition defects,
        not presentation nits.
        """
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        if not self.generated or not plan.get("hardening"):
            self.checked.append("construction-semantics")
            return
        domains = self.root / "CURRENT_SPEC/domains"
        packs = [p.parent for p in sorted(domains.glob("*/manifest.json"))] if domains.is_dir() else []
        if not packs:
            self.checked.append("construction-semantics")
            return
        try:
            import yaml  # type: ignore
        except Exception:  # noqa: BLE001
            yaml = None
        entity_total = 0
        entity_sigs: Counter = Counter()
        shell_ops = 0
        op_total = 0
        write_unbound = 0
        acceptance_cases = []
        for pack in packs:
            manifest = load(pack / "manifest.json", {}) or {}
            task_ids = [str(x) for x in (manifest.get("tasks") or [])]
            ent = load(pack / "entities.json", {}) or {}
            entities = [e for e in (ent.get("entities") or []) if isinstance(e, dict)]
            if entities:
                entity_total += len(entities)
                for e in entities:
                    entity_sigs[tuple(str(x) for x in (e.get("fields") or []))] += 1
                if len(task_ids) > 3 and len(entities) == len(task_ids) and not manifest.get("model_basis"):
                    self.add("P1", "DOMAIN_ENTITY_PER_TASK", str(pack.relative_to(self.root)),
                             f"{len(task_ids)} Tasks map 1:1 to {len(entities)} entities with no model_basis.",
                             "Model the business objects/transactions; do not generate one entity per Task.")
            acc = load(pack / "acceptance.json", {}) or {}
            acceptance_cases.extend([c for c in (acc.get("cases") or []) if isinstance(c, dict)])
            if (pack / "openapi.yaml").is_file() and yaml is not None:
                try:
                    doc = yaml.safe_load((pack / "openapi.yaml").read_text(encoding="utf-8")) or {}
                except Exception:  # noqa: BLE001
                    doc = {}
                for path, item in (doc.get("paths") or {}).items():
                    if not isinstance(item, dict):
                        continue
                    for method, op in item.items():
                        if method not in {"get", "post", "put", "patch", "delete"} or not isinstance(op, dict):
                            continue
                        op_total += 1
                        oid = str(op.get("operationId") or "")
                        if re.search(r"(^|[._-])t-[a-z0-9]+([._-]|$)", oid) and re.search(r"\.(execute|read)$", oid):
                            shell_ops += 1
                        if method != "get" and str(op.get("x-effect") or "").upper() != "READ":
                            if not (op.get("x-business-object") and op.get("x-transaction") and op.get("x-write-authority")):
                                write_unbound += 1
        if entity_total > 10 and entity_sigs:
            sig, count = entity_sigs.most_common(1)[0]
            if count / entity_total > 0.5:
                self.add("P1", "DOMAIN_ENTITY_TEMPLATE", "CURRENT_SPEC/domains/",
                         f"{count}/{entity_total} entities share the same field set {sig}.",
                         "Replace the template with business-object fields, constraints and lifecycle states.")
        if op_total and shell_ops / op_total > 0.5:
            self.add("P1", "DOMAIN_API_TASK_SHELL", "CURRENT_SPEC/domains/",
                     f"{shell_ops}/{op_total} operations are per-Task execute/read shells.",
                     "Name operations after business objects/actions; bind transaction and readback contracts.")
        if write_unbound:
            self.add("P1", "DOMAIN_API_BUSINESS_BINDING", "CURRENT_SPEC/domains/",
                     f"{write_unbound} write operation(s) lack x-business-object/x-transaction/x-write-authority.",
                     "Bind every write to a business object, transaction boundary and single write authority.")
        if len(acceptance_cases) >= 5:
            positives = [json.dumps(c.get("positive"), ensure_ascii=False) for c in acceptance_cases]
            top = Counter(positives).most_common(1)[0] if positives else ("", 0)
            template = sum(1 for p in positives if "positive/negative/readback assertions pass" in p
                           or "命令返回持久对象与权威读回" in p)
            if template / len(acceptance_cases) > 0.2 or top[1] / len(acceptance_cases) > 0.2:
                self.add("P1", "DOMAIN_ACCEPTANCE_TEMPLATE", "CURRENT_SPEC/domains/",
                         f"{max(template, top[1])}/{len(acceptance_cases)} acceptance cases use a template oracle.",
                         "Give each case a scenario, input, operation, assertion and authoritative readback.")
        big = [t for t in tasks if len(t.get("source_requirements") or []) >= 60]
        missing = [t for t in big if not all(t.get(k) for k in ("business_object", "transaction_boundary", "observable_readback"))]
        if missing:
            self.add("P1", "TASK_SEMANTIC_BOUNDARY_MISSING", missing[0]["task_id"],
                     f"{len(missing)} large Task(s) lack business_object/transaction_boundary/observable_readback.",
                     "Slice by business transaction and observable readback; keep the statement count as a consequence, not the rule.")
        if tasks:
            sizes = Counter(len(t.get("source_requirements") or []) for t in tasks)
            size, count = sizes.most_common(1)[0]
            if size >= 60 and count > 10:
                self.add("P1", "TASK_COUNT_SLICING", "ONEPACK_PLAN.json",
                         f"{count} Tasks own exactly {size} statements; this is count slicing, not semantic slicing.",
                         "Re-slice by business transaction, ownership boundary and independently verifiable result.")
        ui = [t for t in tasks if str((t.get("e2e_binding") or {}).get("mode") or "").upper() == "REQUIRED_FOCUSED"]
        if len(ui) >= 8:
            routes = Counter(str((t.get("e2e_binding") or {}).get("route") or "") for t in ui)
            if len(routes) < (len(ui) + 2) // 3:
                self.add("P1", "UI_ROUTE_COMPRESSION", "ONEPACK_PLAN.json",
                         f"{len(ui)} UI Tasks collapse into {len(routes)} routes.",
                         "Map page families and real routes per role/task; do not reuse checkout/orders as catch-alls.")
            top_route, n = routes.most_common(1)[0]
            if n > 5:
                self.add("P1", "UI_ROUTE_CATCH_ALL", str(top_route),
                         f"{n} UI Tasks share route {top_route!r}.",
                         "Give each page family a real entry and page contract; split the catch-all route.")
        self.checked.append("construction-semantics")

    def check_package_entry(self):
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("package-entry")
            return
        for name in ("AGENTS.md", "CLAUDE.md"):
            if not (self.root / name).is_file():
                self.add("P1", "PACKAGE_ENTRY_MISSING", name,
                         "A generated package without agent entry instructions is not cold-unzip executable.",
                         "Generate AGENTS.md and CLAUDE.md from the skill templates.")
        if not (self.root / "SPEC_POINTER.json").is_file():
            self.add("P2", "SPEC_POINTER_MISSING", "SPEC_POINTER.json",
                     "No spec version/digest pointer.",
                     "Bind the governing spec version and digest; keep the spec text outside the package.")
        self.checked.append("package-entry")

    def check_release_record(self):
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("release-record")
            return
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        dep = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
        rc = plan.get("release_contract") if isinstance(plan.get("release_contract"), dict) else {}
        rc_active = any(rc.get(k) for k in
                        ("producer_task", "order", "artifact", "authorization", "production_gate"))
        record_exists = any((self.root / rel).is_file() for rel in
                            ("EXECUTION/RELEASE.json", "evidence/RELEASE.json",
                             "evidence/G-RELEASE/RELEASE.json"))
        if (str(dep.get("applicability") or "").upper() != "REQUIRED"
                and not rc_active and not record_exists):
            self.checked.append("release-record")
            return
        release_cfg = dep.get("release") if isinstance(dep.get("release"), dict) else {}
        candidates: list[str] = []
        configured = str(release_cfg.get("record_path") or "").strip()
        if configured:
            candidates.append(configured)
        candidates += ["EXECUTION/RELEASE.json", "evidence/RELEASE.json",
                       "evidence/G-RELEASE/RELEASE.json"]
        existing: list[str] = []
        for candidate in dict.fromkeys(candidates):
            path = (self.root / candidate).resolve()
            try:
                path.relative_to(self.root.resolve())
            except ValueError:
                self.add("P1", "RELEASE_RECORD_PATH_ESCAPE", candidate,
                         "Release record path escapes the package.",
                         "Keep the release record inside the package root.")
                continue
            if path.is_file():
                existing.append(candidate)
        if not existing:
            self.checked.append("release-record")
            return
        if len(existing) > 1:
            first = (self.root / existing[0]).read_bytes()
            if any((self.root / other).read_bytes() != first for other in existing[1:]):
                self.add("P1", "RELEASE_RECORD_CONFLICT", existing[0],
                         f"Multiple release records disagree: {existing[:4]}",
                         "Keep one authoritative release record; remove or reconcile the others.")
        script = Path(__file__).with_name("release_check.py")
        if not script.is_file():
            self.add("P1", "RELEASE_CHECK_MISSING", "scripts/release_check.py",
                     "Release record exists but release_check.py is not in the package.",
                     "Regenerate the package runner/checks.")
            self.checked.append("release-record")
            return
        proc = subprocess.run([sys.executable, "-I", str(script), "verify", "--root", str(self.root),
                               "--release", existing[0]],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if proc.returncode != 0:
            self.add("P1", "RELEASE_RECORD_INVALID", existing[0],
                     "release_check rejected the recorded GO/stage/provider evidence.",
                     "Fix the release record or provide real stage/provider receipts.")
        self.checked.append("release-record")

    def check_state_views(self):
        sync_error = self.root / "state/VIEW_SYNC_ERROR.json"
        if sync_error.is_file():
            data = load(sync_error, {}) or {}
            self.add("P1", "STATE_VIEW_SYNC_FAILED", "state/VIEW_SYNC_ERROR.json",
                     f"Derived views could not be refreshed: {data.get('error')!r}.",
                     "Restore build_views and re-close; a stale START_HERE/VIEWS is not a valid handoff.")
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("state-views")
            return
        state = load(self.root / "state/STATE.json", {}) or {}
        handoff = load(self.root / "HANDOFF.json", {}) or {}
        run_state = load(self.root / "EXECUTION/RUN_STATE.json", {}) or {}
        auth = load(self.root / "EXECUTION/AUTHORIZATION.json", {}) or {}
        current = str(state.get("current_start") or "")
        task = str(state.get("current_task") or "")
        h = handoff.get("current") if isinstance(handoff.get("current"), dict) else {}
        if current and (str(h.get("start_id") or "") != current or str(h.get("task_id") or "") != task):
            self.add("P1", "HANDOFF_VIEW_DRIFT", "HANDOFF.json",
                     "HANDOFF current pointer differs from state/STATE.json.",
                     "Regenerate the handoff views from state.")
        if current and (str(run_state.get("current_start") or "") != current or str(run_state.get("current_task") or "") != task):
            self.add("P1", "RUN_STATE_VIEW_DRIFT", "EXECUTION/RUN_STATE.json",
                     "RUN_STATE current pointer differs from state/STATE.json.",
                     "Regenerate the run-state view from state.")
        if str(run_state.get("authorization_status") or "").upper() != str(auth.get("status") or "").upper():
            self.add("P1", "RUN_STATE_AUTH_DRIFT", "EXECUTION/RUN_STATE.json",
                     "RUN_STATE authorization status differs from AUTHORIZATION.json.",
                     "Regenerate the run-state view from authorization.")
        if str(run_state.get("product_status") or "NOT_IMPLEMENTED").upper() != str(state.get("product_status") or "NOT_IMPLEMENTED").upper():
            self.add("P1", "RUN_STATE_PRODUCT_DRIFT", "EXECUTION/RUN_STATE.json",
                     "RUN_STATE product status differs from STATE.json.",
                     "Regenerate the run-state view from state.")
        md = self.root / "HANDOFF.md"
        if md.is_file() and current and current not in md.read_text(encoding="utf-8", errors="replace"):
            self.add("P2", "HANDOFF_MD_DRIFT", "HANDOFF.md",
                     "HANDOFF.md does not mention the current START.", "Regenerate the markdown handoff view.")
        self.checked.append("state-views")

    def check_state(self):
        candidates = ["EXECUTION/STATE.json", "state/STATE.json", "construction/current-status.json", "PACKAGE_STATUS.json"]
        existing = [c for c in candidates if (self.root / c).is_file()]
        if not existing:
            self.add("P1", "STATE_NOT_FOUND", ".", "No package state/status file.", "Add STATE/PACKAGE_STATUS so the next action is unambiguous.")
            return
        self.state_path = existing[0]
        for state_path in existing:
            try:
                d = json.loads((self.root / state_path).read_text(encoding="utf-8"))
            except Exception:
                self.add("P1", "STATE_INVALID_JSON", state_path, "State file is not valid JSON.", "Restore a valid state file.")
                continue
            if not isinstance(d, dict):
                self.add("P1", "STATE_NOT_OBJECT", state_path, "State file is not a JSON object.", "Use an object.")
                continue
            release = str(d.get("release_status") or d.get("release_go") or "").upper()
            go_no_go = str(d.get("go_no_go") or "").upper()
            if d.get("production_go") is True or release in {"GO", "RELEASE_GO", "READY"} or go_no_go in {"GO", "RELEASE_GO"}:
                self.add("P0", "FALSE_PRODUCTION_GO", state_path, "Package claims production GO.", "Revert to HOLD/NO_GO; production is never package-stage evidence.")
            product = str(d.get("product_status") or d.get("product_code") or "").upper()
            if product in {"IMPLEMENTED", "COMPLETE", "DONE"}:
                self.add("P0", "FALSE_PRODUCT_COMPLETE", state_path, "Package claims product code complete.", "Use NOT_IMPLEMENTED until real evidence exists.")
        release, release_path = {}, "EXECUTION/RELEASE.json"
        for rel in ("EXECUTION/RELEASE.json", "evidence/RELEASE.json",
                    "evidence/G-RELEASE/RELEASE.json"):
            if (self.root / rel).is_file():
                release, release_path = load(self.root / rel, {}) or {}, rel
                break
        if str(release.get("go_no_go") or "").upper() in {"GO", "RELEASE_GO"}:
            missing = [k for k in ("artifact_digest", "authorization_ref", "rc_receipt", "same_artifact")
                       if not release.get(k)]
            if missing:
                self.add("P0", "FALSE_PRODUCTION_GO", release_path,
                         f"RELEASE.json claims GO with missing {missing}.", "Do not claim GO without artifact/auth/RC proof.")

    def check_manifest(self):
        manifest = self.root / "MANIFEST.sha256"
        if not any((self.root / f).is_file() for f in ["MANIFEST.sha256", "FILE_SHA256.json", "SNAPSHOT_MANIFEST.json"]):
            sev = "P1" if self.generated else "P2"
            self.add(sev, "MANIFEST_NOT_FOUND", ".", "No package manifest.", "Add a manifest or package identity file.")
            return
        if self.generated and not manifest.is_file():
            self.add("P1", "MANIFEST_UNSUPPORTED", ".", "Generated package has no MANIFEST.sha256.", "Generate MANIFEST.sha256; other manifest filenames are not verified.")
            return
        if self.generated and manifest.is_file():
            valid_lines = [ln for ln in manifest.read_text(encoding="utf-8", errors="replace").splitlines()
                           if ln.strip() and not ln.startswith("#") and len(ln.split(None, 1)) == 2]
            if not valid_lines:
                self.add("P1", "MANIFEST_EMPTY", "MANIFEST.sha256", "Manifest has no valid entries.", "Regenerate the manifest.")
            for line in manifest.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split(None, 1)
                if len(parts) != 2:
                    self.add("P1", "MANIFEST_BAD_LINE", "MANIFEST.sha256", f"Bad manifest line: {line[:80]}", "Use '<sha256>  <path>'.")
                    continue
                expected, rel = parts[0], parts[1].strip()
                rel_path = Path(rel)
                path = (self.root / rel).resolve()
                if rel_path.is_absolute() or ".." in rel_path.parts or not path.is_relative_to(self.root.resolve()):
                    self.add("P1", "MANIFEST_PATH_UNSAFE", rel, "Manifest path escapes the package root.", "Use a relative path inside the package.")
                    continue
                if not path.is_file():
                    self.add("P1", "MANIFEST_PATH_MISSING", rel, "Manifest-listed file is missing.", "Restore the file or regenerate the manifest.")
                elif hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                    self.add("P1", "MANIFEST_MISMATCH", rel, "File hash differs from MANIFEST.sha256.", "Do not edit immutable package files; regenerate the manifest if the change is intentional.")
            listed = {line.split(None, 1)[1].strip() for line in manifest.read_text(encoding="utf-8", errors="replace").splitlines()
                      if line.strip() and not line.startswith("#") and len(line.split(None, 1)) == 2}
            mutable = {"HANDOFF.json", "HANDOFF.md", "PACKAGE_STATUS.json", "STARTS.md",
                       "START_HERE.md", "CONFLICTS.md", "CONTROL_MANIFEST.sha256",
                       "EXPORT.json", "PACKAGE_INDEX.md", "DOCUMENT_GRAPH.json",
                       "CURRENT_SPEC/PRD_INDEX.md", "CURRENT_SPEC/TECH_DESIGN_INDEX.md"}
            prefixes = ("EXECUTION/", "state/", "docs/states/", "__pycache__/",
                        ".git/", ".pytest_cache/", "evidence/")
            for p in self.root.rglob("*"):
                if not p.is_file():
                    continue
                rel = p.relative_to(self.root).as_posix()
                if any(part in {"node_modules", ".venv", "__pycache__", ".git"}
                       for part in p.parts):
                    continue
                if rel == "MANIFEST.sha256" or rel in mutable or rel.startswith(prefixes) or "/__pycache__/" in rel:
                    continue
                if rel not in listed:
                    self.add("P2", "MANIFEST_UNLISTED", rel, "File is not listed in MANIFEST.sha256.", "Regenerate the manifest or remove the stray file.")
        self.checked.append("manifest")

    # ---------- context ----------

    def replay_problem(self) -> str | None:
        migration = load(self.root / "EXECUTION/PLAN_MIGRATION.json", {}) or {}
        if migration.get("replay_required") is not True:
            return None
        rewind = str(migration.get("rewind_to_start") or "").strip()
        if not rewind or not str(migration.get("spec_change_ref") or "").strip():
            return "REPLAY_REQUIRED"
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        spec = load(self.root / "EXECUTION/GATES/SPEC.json", {}) or {}
        replay = load(self.root / "EXECUTION/REPLAY.json", {}) or {}
        if str(replay.get("status") or "").upper() != "COMPLETED":
            return "REPLAY_REQUIRED"
        if str(replay.get("plan_digest") or "") != str(effective.get("plan_digest") or ""):
            return "REPLAY_REQUIRED"
        if str(replay.get("rewind_to_start") or "") != rewind:
            return "REWIND_INVALID"
        archive = str(replay.get("evidence_archive") or "")
        if archive and not (self.root / archive).is_file():
            return "REPLAY_REQUIRED"
        if spec.get("spec_digest") and str(replay.get("spec_digest") or "") != str(spec.get("spec_digest")):
            return "REPLAY_REQUIRED"
        return None

    def legal_gate(self, sid):
        """Only the current/eligible START may start/dispatch (all shapes)."""
        gspec_problem = gspec.legal_problem(self.root)
        if gspec_problem:
            return gspec_problem
        replay_problem = self.replay_problem()
        if replay_problem:
            return replay_problem
        starts, _ = self.detect()
        if self.generated:
            gate = load(self.root / "EXECUTION/TEAM_AUDIT_GATE.json", {}) or {}
            if not isinstance(gate, dict) or str(gate.get("result") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}:
                return "TEAM_AUDIT_NOT_PASSED"
            effective = load(self.root / "construction/effective-plan.json", {}) or {}
            if effective.get("plan_digest") and str(gate.get("plan_digest")) != str(effective.get("plan_digest")):
                return "TEAM_AUDIT_NOT_PASSED"
        start = next((s for s in starts if s["start_id"] == sid), None)
        if not start:
            return "START_NOT_FOUND"
        closed = {"CLOSED_DONE", "COMPLETED", "DONE"}
        blocked = {"CLOSED_BLOCKED", "CLOSED_FAILED", "BLOCKED"}

        def is_closed(value):
            return str(value or "").upper() in closed

        if str(start.get("status") or "").upper() in blocked:
            return "START_BLOCKED"
        if is_closed(start.get("status")):
            return "START_ALREADY_CLOSED"
        state = {}
        for rel in ["state/STATE.json", "EXECUTION/STATE.json", "construction/current-status.json", "PACKAGE_STATUS.json"]:
            candidate = load(self.root / rel, {}) or {}
            if candidate:
                state = candidate
                break
        current = state.get("current_start") or (state.get("current") or {}).get("start_id")
        if current:
            if sid != current:
                return "START_NOT_CURRENT"
        elif not self.generated:
            return "START_POINTER_MISSING"
        start_ids = {s["start_id"] for s in starts}
        for dep in start.get("depends_on") or []:
            dep_id = dep[:-6] if str(dep).endswith("_CLOSE") and str(dep)[:-6] in start_ids else dep
            dep_start = next((s for s in starts if s["start_id"] == dep_id), None)
            if not dep_start or not is_closed(dep_start.get("status")):
                return "START_DEPENDENCY_NOT_CLOSED"
        return None

    def context_file(self, kind, ident):
        if kind == "start":
            candidates = [f"EXECUTION/STARTS/{ident}.md", f"construction/starts/{ident}.md", f"docs/macro_starts/{ident}.md"]
        else:
            candidates = [f"EXECUTION/TASKS/{ident}.md", f"construction/tasks/{ident}.md", f"docs/tasks/{ident}.md"]
        return next((c for c in candidates if (self.root / c).is_file()), None)

    def start_context(self, sid):
        starts, tasks = self.detect()
        start = next((s for s in starts if s["start_id"] == sid), None)
        if not start:
            self.add("P0", "START_NOT_FOUND", sid, f"Unknown START {sid}.", "Use a START in the effective plan.")
            return None
        members = [t for t in tasks if t["task_id"] in start["task_ids"] or t["start_id"] == sid]
        lines = [
            f"# START CONTEXT — {sid}",
            "",
            f"> Generated by onepack.py; package kind: `{self.kind}`. Read this file and the task context files; do not read the whole PRD.",
            "",
            f"## Objective\n{start['title']}",
            "",
            f"## Dependencies\n" + (", ".join(start["depends_on"]) or "-"),
            "",
            "## START input",
            f"- integration journeys: {', '.join(start.get('integration_journeys') or []) or '-'}",
            f"- shared contracts: {', '.join(start.get('shared_contracts') or []) or '-'}",
            f"- environments: {', '.join(start.get('environments') or []) or '-'}",
            f"- risk: {start.get('risk') or '-'}",
            f"- out of scope: {', '.join(start.get('out_of_scope') or []) or '-'}",
            f"- regression scope: {', '.join(start.get('regression_scope') or []) or ('N/A: ' + start.get('regression_na_reason') if start.get('regression_na_reason') else '-')}",
            f"- required stage tests: {', '.join(start.get('required_stage_tests') or []) or '-'}",
            f"- stop boundary: {start.get('stop_boundary') or 'STOP after this START'}",
            "",
            "## Handoff contract",
        ]
        hc = start.get("handoff_contract") or {}
        lines += [
            f"- handoff id: {hc.get('handoff_id') or '-'}",
            f"- next legal entry: {hc.get('next_legal_entry') or '-'}",
            f"- resume point: {hc.get('resume_point') or 'state/STATE.json'}",
            "- close requires: " + ("; ".join(hc.get("close_requires") or []) or "-"),
            f"- no auto advance: {hc.get('no_auto_advance', True)}",
            "",
            f"## Tasks ({len(members)})",
        ]
        for t in members:
            ctx = self.context_file("task", t["task_id"]) or "(missing context)"
            lines += [f"### {t['task_id']} — {t['title']}", f"- status: `{t['status']}`",
                      f"- context: `{ctx}`", f"- write: {', '.join(t['write_paths']) or '-'}",
                      f"- tests: {', '.join(t['test_paths']) or '-'}",
                      f"- acceptance: {', '.join(t['acceptance_ids']) or '-'}",
                      f"- impact: {t.get('impact_profile') or '-'}",
                      f"- e2e binding: {t.get('e2e_binding') or '-'}",
                      f"- quality: {t.get('quality_selection') or '-'}"]
        try:
            contract = self.cognition_contract()
            brief = self.cognition_brief(sid)
            receipt = cognition.valid_receipt(self.root, sid, brief, contract)
            lines += [
                "",
                "## Cognition",
                f"- brief digest: `{brief.get('brief_digest')}`",
                f"- receipt: `{(receipt or {}).get('receipt_id') or 'NONE'}` "
                f"({(receipt or {}).get('result') or 'MISSING'})",
                f"- read before acting: `python3 -I scripts/onepack.py cognition brief --root . --start {sid}`",
                f"- prove retention: `python3 -I scripts/onepack.py cognition challenge --root . --start {sid} --write`",
                "- after context compaction: reload the brief and re-attest; never reuse a summary or a copied receipt body.",
                "- the brief is a derived projection; the plan, Task capsules and contracts remain the truth.",
            ]
        except Exception:
            pass
        lines += ["", "## Gates"]
        lines += [f"- {g}" for g in start["gates"]] if start["gates"] else ["- (no explicit gates)"]
        lines += ["", "## Rule", "Complete only this START; then STOP and hand off. Do not auto-advance to the next START."]
        return "\n".join(lines) + "\n"

    def start_packet(self, sid):
        """M4-5: the fixed START packet, not a second state ledger."""
        starts, tasks = self.detect()
        start = next((s for s in starts if s["start_id"] == sid), None)
        if not start:
            return None
        members = [t for t in tasks if t["task_id"] in start["task_ids"] or t["start_id"] == sid]
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gates = [g for g in (acc.get("gates") or []) if isinstance(g, dict)]
        gate_by_id = {str(g.get("gate_id") or g.get("acceptance_id")): g for g in gates}
        member_ids = {str(t.get("task_id")) for t in members}
        accepted = []
        for gate in gates:
            gid = str(gate.get("gate_id") or gate.get("acceptance_id") or "")
            owners = {str(gate.get("task_id") or "")} | {
                str(x) for x in (gate.get("task_ids") or [])}
            if not gid or not (owners & member_ids or gid == str(
                    start.get("integration_acceptance_id") or "")):
                continue
            command = str(gate.get("command") or "").strip()
            oracle = str(gate.get("oracle") or "").strip()
            if command and oracle:
                accepted.append({
                    "gate_id": gid, "command": command, "oracle": oracle,
                    "required_artifacts": [str(x) for x in (gate.get("required_artifacts") or [])],
                })
        if not accepted and str(start.get("integration_acceptance_id") or "") in gate_by_id:
            gate = gate_by_id[str(start["integration_acceptance_id"])]
            accepted.append({
                "gate_id": str(gate.get("gate_id") or gate.get("acceptance_id")),
                "command": str(gate.get("command") or ""),
                "oracle": str(gate.get("oracle") or ""),
                "required_artifacts": [str(x) for x in (gate.get("required_artifacts") or [])],
            })
        read_first = ["PACKAGE_INDEX.md", "START_HERE.md"]
        start_doc = self.context_file("start", sid)
        if start_doc:
            read_first.append(start_doc)
        for task in members:
            doc = self.context_file("task", str(task.get("task_id") or ""))
            if doc:
                read_first.append(doc)
        write_scope = sorted({str(x) for t in members for x in (t.get("write_paths") or [])})
        test_scope = sorted({str(x) for t in members for x in (t.get("test_paths") or [])})
        evidence_commands = []
        task_by_gate = {}
        for gate in gates:
            gid = str(gate.get("gate_id") or gate.get("acceptance_id") or "")
            tid = str(gate.get("task_id") or (gate.get("task_ids") or [""])[0])
            task_by_gate[gid] = tid
        for row in accepted:
            tid = task_by_gate.get(row["gate_id"], "")
            if tid:
                evidence_commands.append(
                    f'python3 -I scripts/onepack.py evidence run --task {tid} '
                    f'--case {row["gate_id"]} --command {json.dumps(row["command"])}')
        if not evidence_commands:
            evidence_commands = ["python3 -I scripts/onepack.py evidence run --task <TASK> --case <GATE> --command <COMMAND>"]
        receipt = "PENDING"
        try:
            contract = self.cognition_contract()
            brief = self.cognition_brief(sid)
            valid = cognition.valid_receipt(self.root, sid, brief, contract)
            if isinstance(valid, dict) and valid.get("receipt_id"):
                receipt = str(valid["receipt_id"])
        except Exception:
            pass
        packet = {
            "schema_version": "1.0",
            "start_id": sid,
            "objective": str(start.get("title") or sid),
            "task_ids": [str(t.get("task_id")) for t in members],
            "read_first": read_first,
            "write_scope": write_scope,
            "test_scope": test_scope,
            "acceptance": accepted,
            "evidence_commands": evidence_commands,
            "stop_boundary": str(start.get("stop_boundary") or "STOP after this START"),
            "cognition_receipt": receipt,
        }
        packet["packet_digest"] = "sha256:" + hashlib.sha256(
            json.dumps(packet, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")).encode("utf-8")).hexdigest()
        return packet

    def claims_view(self):
        """M5A-2: project acceptance gates as owned/bound/stale leaves.

        A generated gate is a leaf even without derivation_ids; it is bound by
        statement/source/behavior/covers, not by a second evidence ledger.
        """
        plan = load(self.root / "construction/effective-plan.json", {}) or {}
        acceptance = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gates = [g for g in (plan.get("acceptance") or acceptance.get("gates")
                             or acceptance.get("acceptance") or []) if isinstance(g, dict)]
        spec = load(self.root / "EXECUTION/GATES/SPEC.json", {}) or {}
        spec_digest = str(spec.get("spec_digest") or "")
        evidence = load(self.root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
        records = [r for r in (evidence.get("records") or []) if isinstance(r, dict)]
        findings = []
        seen = {}
        for gate in gates:
            gid = str(gate.get("gate_id") or gate.get("acceptance_id") or "")
            if not gid:
                findings.append({"code": "CLAIM_UNBOUND", "gate_id": "", "detail": "gate has no ID"})
                continue
            if gid in seen:
                findings.append({"code": "CLAIM_DUPLICATE", "gate_id": gid,
                                 "detail": "gate ID is not unique"})
                continue
            seen[gid] = gate
        rows = []
        for gid, gate in sorted(seen.items()):
            owner = str(gate.get("task_id") or gate.get("start_id") or "").strip()
            owners = [str(x) for x in (gate.get("task_ids") or []) if str(x)]
            if not owner and owners:
                owner = owners[0]
            bound = any(gate.get(key) for key in (
                "statement_id", "source_key", "covers", "behavior_id",
                "behaviors", "source_requirement_ids", "derivation_ids"))
            if not owner:
                findings.append({"code": "CLAIM_UNOWNED", "gate_id": gid,
                                 "detail": "gate has no Task/START owner"})
            if not bound:
                findings.append({"code": "CLAIM_UNBOUND", "gate_id": gid,
                                 "detail": "gate has no source/behavior/covers binding"})
            linked = [r for r in records if str(r.get("case_id") or r.get("gate_id") or "") == gid]
            stale = False
            for record in linked:
                declared_plan = str(record.get("plan_digest") or "")
                declared_spec = str(record.get("spec_digest") or "")
                if (declared_plan and declared_plan != str(plan.get("plan_digest") or "")) or (
                        declared_spec and spec_digest and declared_spec != spec_digest):
                    stale = True
                    findings.append({"code": "CLAIM_STALE", "gate_id": gid,
                                     "detail": "evidence digest differs from the current plan/spec"})
            rows.append({"gate_id": gid, "owner": owner, "bound": bound,
                         "stale": stale, "evidence_count": len(linked)})
        evidence_gate = {}
        for record in records:
            eid = str(record.get("evidence_id") or record.get("id") or "")
            gid = str(record.get("case_id") or record.get("gate_id") or "")
            if eid and gid:
                evidence_gate.setdefault(eid, set()).add(gid)
        for eid, gids in evidence_gate.items():
            if len(gids) > 1:
                findings.append({"code": "CLAIM_EVIDENCE_REUSED", "gate_id": ",".join(sorted(gids)),
                                 "detail": f"evidence {eid} is bound to multiple leaves"})
        result = "FAIL" if any(f["code"] in {"CLAIM_DUPLICATE", "CLAIM_UNOWNED",
                                             "CLAIM_UNBOUND", "CLAIM_STALE",
                                             "CLAIM_EVIDENCE_REUSED"} for f in findings) else "PASS"
        return {"schema_version": "1.0", "result": result,
                "plan_digest": str(plan.get("plan_digest") or ""),
                "spec_digest": spec_digest, "claims": rows, "findings": findings}

    def dispatch(self, sid):
        starts, tasks = self.detect()
        start = next((s for s in starts if s["start_id"] == sid), None)
        if not start:
            return None
        members = [t for t in tasks if t["task_id"] in start["task_ids"] or t["start_id"] == sid]
        cognition_view = None
        try:
            contract = self.cognition_contract()
            brief = self.cognition_brief(sid)
            receipt = cognition.valid_receipt(self.root, sid, brief, contract)
            cognition_view = {
                "mode": contract.get("mode") or "PACKAGE",
                "brief_digest": brief.get("brief_digest"),
                "plan_digest": brief.get("plan_digest"),
                "receipt_id": (receipt or {}).get("receipt_id"),
                "result": (receipt or {}).get("result") or "MISSING",
                "authority": brief.get("authority"),
                "reload_after_compaction": True,
            }
        except Exception:
            pass
        return {"start_id": sid, "objective": start["title"],
                "handoff_contract": start.get("handoff_contract"),
                "integration_acceptance_id": start.get("integration_acceptance_id"),
                "cognition": cognition_view,
                "tasks": [
            {"task_id": t["task_id"], "title": t["title"], "context": self.context_file("task", t["task_id"]),
             "write_paths": t["write_paths"], "test_paths": t["test_paths"], "acceptance_ids": t["acceptance_ids"],
             "depends_on": t["depends_on"], "status": t["status"],
             "impact_profile": t.get("impact_profile"), "e2e_binding": t.get("e2e_binding"),
             "quality_selection": t.get("quality_selection")} for t in members]}

    def check_code_index(self):
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("code-index")
            return
        path = self.root / "EXECUTION/CODE_COGNITION.json"
        if not path.is_file():
            self.checked.append("code-index")
            return
        doc = load(path, {})
        if not isinstance(doc, dict) or not isinstance(doc.get("files"), list):
            self.add("P1", "CODE_INDEX_INVALID", "EXECUTION/CODE_COGNITION.json",
                     "CODE_COGNITION.json is not a valid index.", "Rebuild it with build_code_index.py --write.")
            self.checked.append("code-index")
            return
        expected = "sha256:" + hashlib.sha256(
            json.dumps(doc["files"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if doc.get("digest") != expected:
            self.add("P1", "CODE_INDEX_INVALID", "EXECUTION/CODE_COGNITION.json",
                     "Index digest does not match its files.", "Rebuild the index.")
        seen = set()
        for row in doc["files"]:
            if not isinstance(row, dict) or not row.get("path"):
                self.add("P1", "CODE_INDEX_INVALID", "EXECUTION/CODE_COGNITION.json",
                         "Index row has no path.", "Rebuild the index.")
                continue
            rel = str(row["path"])
            if rel in seen:
                self.add("P1", "CODE_INDEX_INVALID", "EXECUTION/CODE_COGNITION.json",
                         f"Duplicate path {rel}.", "Rebuild the index.")
            seen.add(rel)
            try:
                live = (self.root / rel).resolve()
                live.relative_to(self.root.resolve())
            except ValueError:
                self.add("P1", "CODE_INDEX_UNSAFE_PATH", rel, "Indexed path escapes the package.", "Rebuild the index.")
                continue
            if not live.is_file():
                self.add("P1", "CODE_INDEX_STALE", rel, "Indexed file is missing.", "Rebuild the index.")
            elif "sha256:" + hashlib.sha256(live.read_text(encoding="utf-8-sig", errors="replace").encode("utf-8")).hexdigest() != str(row.get("sha256")):
                self.add("P1", "CODE_INDEX_STALE", rel, "Indexed file changed since the index was built.", "Rebuild the index.")
        self.checked.append("code-index")

    # ---------- continuous chain ----------

    CHAIN_STOPS = {"VERIFY_FAILED", "BUDGET_EXCEEDED", "DEADLINE", "HIGH_RISK",
                   "REVIEW_REJECTED", "COGNITION_FAILED", "USER_STOP", "ABORTED", "ERROR"}

    def chain_state_path(self):
        return self.root / "EXECUTION/CHAIN.json"

    def load_chain_state(self):
        doc = load(self.chain_state_path(), {})
        return doc if isinstance(doc, dict) else {}

    def save_chain_state(self, doc):
        doc["revision"] = _int(doc.get("revision"), 0) + 1
        doc["updated_at"] = self._now()
        atomic_text(self.chain_state_path(), json.dumps(doc, ensure_ascii=False, indent=2) + "\n")

    def validate_chain_plan(self):
        plan_path = self.root / "construction/CHAIN_PLAN.json"
        if not plan_path.is_file():
            return {}, ["CHAIN_PLAN_MISSING"]
        try:
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
        except Exception:
            return {}, ["CHAIN_PLAN_INVALID"]
        if not isinstance(plan, dict):
            return {}, ["CHAIN_PLAN_MISSING"]
        errors = []
        if str(plan.get("status") or "").upper() != "APPROVED":
            errors.append("CHAIN_PLAN_NOT_APPROVED")
        if not isinstance(plan.get("approved_by"), str) or not plan.get("approved_by").strip():
            errors.append("CHAIN_APPROVER_MISSING")
        if not plan.get("approved_at"):
            errors.append("CHAIN_APPROVED_AT_MISSING")
        else:
            try:
                approved = datetime.fromisoformat(str(plan.get("approved_at")).replace("Z", "+00:00"))
                if approved.tzinfo is None:
                    approved = approved.replace(tzinfo=timezone.utc)
                if approved > datetime.now(timezone.utc) + timedelta(minutes=5):
                    errors.append("CHAIN_APPROVED_AT_FUTURE")
            except Exception:
                errors.append("CHAIN_APPROVED_AT_INVALID")
        raw_starts = plan.get("starts")
        if not isinstance(raw_starts, list) or not all(isinstance(x, str) for x in raw_starts):
            errors.append("CHAIN_STARTS_INVALID")
            raw_starts = []
        chain_starts = [str(x) for x in raw_starts]
        starts, _tasks = self.detect()
        plan_ids = [str(s.get("start_id")) for s in starts]
        if not chain_starts:
            errors.append("CHAIN_STARTS_EMPTY")
        elif chain_starts != plan_ids:
            errors.append("CHAIN_STARTS_INCOMPLETE: chain must include every plan START in order")
        budget = plan.get("budget") if isinstance(plan.get("budget"), dict) else {}
        if _int(budget.get("max_starts"), 0) != len(chain_starts):
            errors.append("CHAIN_BUDGET_STARTS_MISMATCH")
        if _int(budget.get("max_attempts_per_start"), 1) < 1:
            errors.append("CHAIN_BUDGET_ATTEMPTS_INVALID")
        try:
            deadline = datetime.fromisoformat(str(budget.get("deadline") or "").replace("Z", "+00:00"))
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            if deadline < datetime.now(timezone.utc):
                errors.append("CHAIN_DEADLINE_EXPIRED")
        except Exception:
            errors.append("CHAIN_DEADLINE_INVALID")
        high = plan.get("high_risk") if isinstance(plan.get("high_risk"), dict) else {}
        if str(high.get("default") or "").upper() != "DENY":
            errors.append("CHAIN_HIGH_RISK_DEFAULT")
        forbidden = {str(x) for x in (high.get("forbidden") or [])}
        if not {"production_release", "real_payment", "irreversible_migration"} <= forbidden:
            errors.append("CHAIN_HIGH_RISK_FORBIDDEN_INCOMPLETE")
        if forbidden & {str(x) for x in (high.get("allowed") or [])}:
            errors.append("CHAIN_HIGH_RISK_CONFLICT")
        stops = {str(x).upper() for x in (plan.get("stop_conditions") or [])}
        if not (self.CHAIN_STOPS - {"ERROR", "ABORTED"}) <= stops:
            errors.append("CHAIN_STOP_CONDITIONS_INCOMPLETE")
        auth = load(self.root / "EXECUTION/AUTHORIZATION.json", {})
        auth = auth if isinstance(auth, dict) else {}
        scope = auth.get("scope") if isinstance(auth.get("scope"), dict) else {}
        auth_starts = {str(x) for x in (scope.get("starts") or [])} if isinstance(scope.get("starts"), list) else set()
        if str(auth.get("status") or "").upper() != "GRANTED":
            errors.append("CHAIN_AUTHORIZATION_NOT_GRANTED")
        if not set(chain_starts) <= auth_starts:
            errors.append("CHAIN_AUTHORIZATION_SCOPE")
        if str(plan.get("authorization_ref") or "") != str(auth.get("authorization_id") or ""):
            errors.append("CHAIN_AUTHORIZATION_REF")
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        effective_digest = str(effective.get("plan_digest") if isinstance(effective, dict) else "")
        if str(auth.get("plan_digest") or "") != effective_digest:
            errors.append("CHAIN_AUTHORIZATION_STALE")
        if chain_starts:
            auth_problem = self.authorization_problem(chain_starts[0], effective_digest)
            if auth_problem:
                errors.append(f"CHAIN_{auth_problem}")
        return plan, errors

    @staticmethod
    def chain_error_reason(errors: list[str]) -> str:
        text = " ".join(str(e) for e in errors)
        if "COGNITION" in text:
            return "COGNITION_FAILED"
        if "PACKAGE_VERIFY" in text or "VERIFY_" in text:
            return "VERIFY_FAILED"
        if "REVIEW" in text:
            return "REVIEW_REJECTED"
        if "HIGH_RISK" in text:
            return "HIGH_RISK"
        return "ERROR"

    def chain_stop_reason(self, state, plan) -> str | None:
        budget = plan.get("budget") if isinstance(plan.get("budget"), dict) else {}
        try:
            deadline = datetime.fromisoformat(str(budget.get("deadline") or "").replace("Z", "+00:00"))
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) > deadline:
                return "DEADLINE"
        except Exception:
            return "DEADLINE"
        if len(state.get("completed") or []) >= _int(budget.get("max_starts"), 0):
            return "BUDGET_EXCEEDED"
        run = self.load_run()
        if run and str(run.get("status") or "").upper() not in {"CLOSED", "ABORTED"}:
            if str(run.get("status") or "").upper() in {"FROZEN", "COMMITTED"}:
                return "REVIEW_REJECTED"
        if self.generated and not self.verify_ready():
            return "VERIFY_FAILED"
        return None

    def chain_start(self, write=False):
        plan, errors = self.validate_chain_plan()
        if errors:
            return None, errors
        state = self.load_chain_state()
        if str(state.get("status") or "READY").upper() != "READY":
            return None, [f"CHAIN_STATUS: {state.get('status')}; use chain resume after pause"]
        starts = [str(x) for x in plan["starts"]]
        reason = self.chain_stop_reason({"completed": []}, plan)
        if reason:
            return None, [f"CHAIN_STOPPED: {reason}"]
        if self._execution_gates_apply():
            gates = []
            for gate in (self.legal_gate(starts[0]), self.cognition_gate(starts[0])):
                if gate:
                    gates.append(gate if isinstance(gate, str) else str(gate.get("error") or gate))
            if gates:
                return None, gates
            tf_state = {
                "schema_version": "1.0", "kind": "CHAIN",
                "chain_id": str(plan.get("chain_id") or "CHAIN"),
                "plan_digest": (load(self.root / "construction/effective-plan.json", {}) or {}).get("plan_digest"),
                "chain_plan_digest": ("sha256:" + hashlib.sha256(
                    (self.root / "construction/CHAIN_PLAN.json").read_bytes()).hexdigest()),
                "status": "RUNNING", "starts": starts, "completed": [], "current": starts[0],
                "attempts": {starts[0]: 1}, "runs": {}, "stop_reason": None,
                "updated_at": self._now(), "task_first": True,
            }
            if write:
                self.save_chain_state(tf_state)
            return {"chain": tf_state, "run": None, "task_first": True}, []
        doc, errors = self.run_begin(starts[0], write=False, from_chain=True)
        if errors:
            return None, errors
        state = {
            "schema_version": "1.0", "kind": "CHAIN", "chain_id": str(plan.get("chain_id") or "CHAIN"),
            "plan_digest": (load(self.root / "construction/effective-plan.json", {}) or {}).get("plan_digest"),
            "chain_plan_digest": ("sha256:" + hashlib.sha256(
                (self.root / "construction/CHAIN_PLAN.json").read_bytes()).hexdigest()),
            "status": "RUNNING", "starts": starts, "completed": [], "current": starts[0],
            "attempts": {starts[0]: 1}, "runs": {}, "stop_reason": None, "updated_at": self._now(),
        }
        if write:
            _doc, errors = self.run_begin(starts[0], write=True, from_chain=True)
            if errors:
                state["status"] = "PAUSED"
                state["stop_reason"] = self.chain_error_reason(errors)
                self.save_chain_state(state)
                return None, errors
            self.save_chain_state(state)
        return {"chain": state, "run": doc}, []

    def _write_chain_receipt(self, run: dict, sid: str) -> dict:
        rel = f"EXECUTION/CHAIN_RUNS/{sid}.json"
        receipt = {"schema_version": "1.0", "kind": "CHAIN_RUN_RECEIPT", "start_id": sid,
                   "run_id": run.get("run_id"), "status": run.get("status"),
                   "closure_basis": run.get("closure_basis"),
                   "commit": run.get("commit"), "candidate": run.get("candidate"),
                   "close_gate": run.get("close_gate"),
                   "closed_at": run.get("closed_at")}
        text = json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
        atomic_text(self.root / rel, text)
        return {"run_id": run.get("run_id"), "start_id": sid,
                "commit_sha": (run.get("commit") or {}).get("sha"),
                "candidate_digest": (run.get("candidate") or {}).get("digest"),
                "closed_at": run.get("closed_at"), "receipt_path": rel,
                "receipt_sha256": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()}

    def _chain_receipt_problem(self, row, sid: str) -> str | None:
        if not isinstance(row, dict):
            return "row"
        rel = str(row.get("receipt_path") or "")
        if not rel:
            return "path"
        path = (self.root / rel).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError:
            return "escape"
        if not path.is_file():
            return "missing"
        if "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() != str(row.get("receipt_sha256")):
            return "digest"
        data = load(path, {})
        if (not isinstance(data, dict) or str(data.get("start_id")) != sid
                or str(data.get("run_id")) != str(row.get("run_id"))
                or str((data.get("commit") or {}).get("sha")) != str(row.get("commit_sha"))
                or str((data.get("candidate") or {}).get("digest")) != str(row.get("candidate_digest"))
                or str(data.get("status")) != "CLOSED"):
            return "content"
        if "closure_basis" not in data:
            return "legacy"
        if str(data.get("closure_basis")) != "EXECUTION_EVIDENCE":
            return "content"
        return None

    def _task_first_ledger(self) -> dict:
        doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
        return {str(row.get("start_id")): row for row in (doc.get("starts") or [])
                if isinstance(row, dict) and row.get("start_id")}

    def _task_first_close_problem(self, row) -> str | None:
        if not isinstance(row, dict):
            return "missing start row"
        status = str(row.get("start_status") or row.get("status") or "").upper()
        if status != "CLOSED_DONE":
            return f"start status is {status or 'MISSING'}"
        gate = row.get("close_gate") if isinstance(row.get("close_gate"), dict) else {}
        rel = str(gate.get("path") or "")
        if not rel or not gate.get("digest"):
            return "close gate is missing"
        path = (self.root / rel).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError:
            return "close gate escapes the package"
        if not path.is_file():
            return f"close gate file {rel} is missing"
        declared_sha = str(gate.get("file_sha256") or "")
        if declared_sha:
            actual = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
            if declared_sha.startswith("sha256:"):
                actual_hex = actual[len("sha256:"):]
                declared_hex = declared_sha[len("sha256:"):]
            else:
                actual_hex = actual[len("sha256:"):]
                declared_hex = declared_sha
            if actual_hex != declared_hex:
                return "close gate file hash changed"
        receipt = load(path, {}) or {}
        if not isinstance(receipt, dict):
            return "close gate receipt is not an object"
        if str(receipt.get("receipt_digest") or "") != str(gate.get("digest") or ""):
            return "close gate receipt digest mismatch"
        content = {key: value for key, value in receipt.items() if key != "receipt_digest"}
        if canonical_digest(content) != str(receipt.get("receipt_digest") or ""):
            return "close gate receipt content digest mismatch"
        hmac_problem = self._host_hmac_problem(receipt)
        if hmac_problem:
            return hmac_problem
        gate_result = receipt.get("gate_result") if isinstance(receipt.get("gate_result"), dict) else {}
        verdict = str(gate_result.get("result") or "").upper()
        if verdict and verdict not in {"PASS", "READY_TO_CLOSE"}:
            return f"close gate result is {verdict}"
        return None

    def _task_first_receipt(self, sid: str, row: dict) -> dict | None:
        gate = row.get("close_gate") if isinstance(row.get("close_gate"), dict) else {}
        if not gate.get("path") or not gate.get("digest"):
            return None
        gate_doc = load(self.root / str(gate.get("path")), {}) or {}
        if not isinstance(gate_doc, dict):
            gate_doc = {}
        return self._sign_close_receipt({
                "schema_version": "1.0", "kind": "CHAIN_RUN_RECEIPT", "start_id": sid,
                "run_id": (row.get("run_id") or gate_doc.get("run_id")
                           or "TASK-REUSE-" + sid),
                "status": "CLOSED",
                "closure_basis": "EXECUTION_EVIDENCE",
                "commit": {"sha": (row.get("start_commit_sha") or gate_doc.get("commit_sha")
                                   or gate_doc.get("start_commit_sha")),
                           "tree": (row.get("start_commit_tree") or gate_doc.get("commit_tree")
                                    or gate_doc.get("start_commit_tree"))},
                "candidate": {"digest": (row.get("start_commit_candidate")
                                         or gate_doc.get("candidate_digest"))},
                "close_gate": {"path": gate.get("path"), "digest": gate.get("digest")},
                "closed_at": self._now()})

    def _chain_run_row(self, sid: str, row: dict, receipt: dict | None = None) -> dict:
        """Build the run row check_chain_state requires from ledger or receipt."""
        receipt = receipt or {}
        commit = receipt.get("commit") if isinstance(receipt.get("commit"), dict) else {}
        candidate = receipt.get("candidate") if isinstance(receipt.get("candidate"), dict) else {}
        return {
            "run_id": row.get("run_id") or receipt.get("run_id"),
            "commit_sha": (row.get("commit_sha") or row.get("start_commit_sha")
                           or commit.get("sha")),
            "candidate_digest": (row.get("candidate_digest")
                                 or row.get("start_commit_candidate")
                                 or candidate.get("digest")),
            "receipt_path": f"EXECUTION/CHAIN_RUNS/{sid}.json",
            "receipt_sha256": ("sha256:" + hashlib.sha256(
                (self.root / "EXECUTION/CHAIN_RUNS" / f"{sid}.json").read_bytes()).hexdigest()
                if (self.root / "EXECUTION/CHAIN_RUNS" / f"{sid}.json").is_file() else ""),
            "closed_at": receipt.get("closed_at") or row.get("closed_at"),
        }

    def _chain_advance_task_first(self, state: dict, plan: dict, write: bool):
        starts = [str(x) for x in plan.get("starts") or []]
        ledger = self._task_first_ledger()
        completed = [str(x) for x in (state.get("completed") or []) if str(x)]
        if len(completed) != len(set(completed)):
            return None, ["CHAIN_STATE_INVALID: duplicate completed"]
        if any(sid not in starts for sid in completed):
            return None, ["CHAIN_STATE_INVALID: unknown completed start"]
        if completed != starts[:len(completed)]:
            return None, ["CHAIN_STATE_INVALID: completed is not a prefix"]
        for sid in completed:
            problem = self._task_first_close_problem(ledger.get(sid))
            if problem:
                return None, [f"CHAIN_START_NOT_CLOSED: {sid}: {problem}"]
        runs = state.get("runs") if isinstance(state.get("runs"), dict) else {}
        for sid in completed:
            row = ledger.get(sid) or {}
            rel = f"EXECUTION/CHAIN_RUNS/{sid}.json"
            receipt_path = self.root / rel
            receipt = load(receipt_path, {}) if receipt_path.is_file() else {}
            if (not isinstance(receipt, dict) or not receipt
                    or not (receipt.get("commit") or {}).get("sha")
                    or not (receipt.get("candidate") or {}).get("digest")):
                receipt = self._task_first_receipt(sid, row) or {}
                if write and receipt:
                    atomic_text(receipt_path,
                                json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
            candidate = self._chain_run_row(sid, row, receipt)
            if not (candidate.get("run_id") and candidate.get("commit_sha")
                    and candidate.get("candidate_digest")):
                return None, [f"CHAIN_START_RUN_EVIDENCE: {sid} has no "
                              "run/commit/candidate evidence"]
            existing = runs.get(sid) if isinstance(runs.get(sid), dict) else {}
            if not (existing.get("run_id") and existing.get("commit_sha")
                    and existing.get("candidate_digest")):
                runs[sid] = candidate
        state["runs"] = runs
        current = str(state.get("current") or "")
        if current and current not in completed:
            if current not in starts:
                return None, [f"CHAIN_CURRENT_UNKNOWN: {current}"]
            problem = self._task_first_close_problem(ledger.get(current))
            if not problem:
                completed.append(current)
                receipt = self._task_first_receipt(current, ledger[current])
                rel = f"EXECUTION/CHAIN_RUNS/{current}.json"
                receipt_path = self.root / rel
                if write and receipt and not receipt_path.is_file():
                    atomic_text(receipt_path,
                                json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
                row = ledger.get(current) or {}
                runs = state.get("runs") if isinstance(state.get("runs"), dict) else {}
                if receipt:
                    runs[current] = {
                        "run_id": receipt.get("run_id"),
                        "commit_sha": (receipt.get("commit") or {}).get("sha"),
                        "candidate_digest": (receipt.get("candidate") or {}).get("digest"),
                        "receipt_path": rel,
                        "receipt_sha256": ("sha256:" + hashlib.sha256(
                            receipt_path.read_bytes()).hexdigest()) if receipt_path.is_file() else "",
                    }
                elif row:
                    runs[current] = {
                        "run_id": row.get("run_id"),
                        "commit_sha": row.get("commit_sha") or row.get("start_commit_sha"),
                        "candidate_digest": row.get("candidate_digest") or row.get("start_commit_candidate"),
                        "receipt_path": rel,
                    }
                state["runs"] = runs
            else:
                # The current START is the next work item, not a closed RUN.
                state["completed"] = completed
                state["current"] = current
                state["status"] = "RUNNING"
                state["task_first"] = True
                if write:
                    self.save_chain_state(state)
                return {"chain": state, "run": None, "task_first": True,
                        "pending_start": current}, []
        remaining = [x for x in starts if x not in completed]
        state["completed"] = completed
        state["current"] = remaining[0] if remaining else None
        state["status"] = "RUNNING" if remaining else "COMPLETE"
        state["stop_reason"] = None
        state["task_first"] = True
        if write:
            self.save_chain_state(state)
        return {"chain": state, "run": None, "task_first": True,
                "current": state["current"]}, []

    def _chain_resume_task_first(self, state: dict, plan: dict, write: bool):
        if str(state.get("status") or "") != "PAUSED":
            return None, [f"CHAIN_STATUS: {state.get('status')}"]
        state["status"] = "RUNNING"
        state["stop_reason"] = None
        state["task_first"] = True
        if write:
            self.save_chain_state(state)
        current = str(state.get("current") or "")
        return {"chain": state, "run": None, "task_first": True,
                "current": current or None}, []

    def _chain_recover_task_first(self, plan: dict, write: bool):
        starts = [str(x) for x in plan.get("starts") or []]
        ledger = self._task_first_ledger()
        completed: list[str] = []
        closed_flags = []
        for sid in starts:
            closed_flags.append(self._task_first_close_problem(ledger.get(sid)) is None)
        # Closed starts must form a prefix; a closed later START with an open
        # earlier one is unsafe to infer.
        seen_open = False
        for sid, closed in zip(starts, closed_flags):
            if closed and seen_open:
                return None, ["CHAIN_RECOVERY_UNSAFE: closed start after an open start"]
            if closed:
                completed.append(sid)
            else:
                seen_open = True
        runs: dict[str, dict] = {}
        for sid in completed:
            rel = f"EXECUTION/CHAIN_RUNS/{sid}.json"
            receipt_path = self.root / rel
            fresh = self._task_first_receipt(sid, ledger[sid])
            if not fresh:
                return None, [f"CHAIN_RECOVERY_UNSAFE: no close gate for {sid}"]
            data = load(receipt_path, {}) if receipt_path.is_file() else {}
            if not isinstance(data, dict) or data.get("kind") != "CHAIN_RUN_RECEIPT" \
                    or not (data.get("commit") or {}).get("sha") \
                    or not (data.get("candidate") or {}).get("digest"):
                data = fresh
                if write:
                    atomic_text(receipt_path,
                                json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            runs[sid] = self._chain_run_row(sid, ledger.get(sid) or {}, data)
            if not (runs[sid].get("run_id") and runs[sid].get("commit_sha")
                    and runs[sid].get("candidate_digest")):
                return None, [f"CHAIN_RECOVERY_UNSAFE: {sid} has no "
                              "run/commit/candidate evidence"]
        remaining = [x for x in starts if x not in completed]
        state = {"schema_version": "1.0", "kind": "CHAIN",
                 "chain_id": str(plan.get("chain_id") or "CHAIN"),
                 "plan_digest": (load(self.root / "construction/effective-plan.json", {}) or {}).get("plan_digest"),
                 "chain_plan_digest": (("sha256:" + hashlib.sha256(
                     (self.root / "construction/CHAIN_PLAN.json").read_bytes()).hexdigest())
                     if (self.root / "construction/CHAIN_PLAN.json").is_file() else ""),
                 "status": "RUNNING" if remaining else "COMPLETE",
                 "starts": starts, "completed": completed,
                 "current": remaining[0] if remaining else None,
                 "attempts": {x: 1 for x in starts},
                 "runs": runs,
                 "stop_reason": None, "updated_at": self._now(), "task_first": True}
        if write:
            self.save_chain_state(state)
        return {"chain": state, "run": None, "task_first": True}, []

    def chain_advance(self, write=False):
        state = self.load_chain_state()
        if not isinstance(state, dict) or not state:
            return None, ["CHAIN_NOT_STARTED"]
        if not isinstance(state.get("starts"), list) or not isinstance(state.get("completed", []), list):
            return None, ["CHAIN_STATE_INVALID: starts/completed"]
        if str(state.get("status") or "") != "RUNNING":
            return None, [f"CHAIN_STATUS: {state.get('status') or 'NOT_STARTED'}"]
        plan, errors = self.validate_chain_plan()
        if errors:
            return None, errors
        if state.get("task_first"):
            return self._chain_advance_task_first(state, plan, write)
        current = str(state.get("current") or "")
        run = self.load_run()
        if (isinstance(run, dict) and str(run.get("status")) in {"CLOSED_CLAIMED", "CLOSED_LEGACY"}
                and str(run.get("start_id")) == current):
            return None, ["CHAIN_CLOSURE_NOT_EVIDENCED"]
        if not isinstance(run, dict) or str(run.get("status") or "") != "CLOSED" or str(run.get("start_id")) != current:
            return None, ["CHAIN_RUN_NOT_CLOSED"]
        if str(run.get("closure_basis") or "") != "EXECUTION_EVIDENCE":
            return None, ["CHAIN_CLOSURE_NOT_EVIDENCED"]
        close_gate = run.get("close_gate") if isinstance(run.get("close_gate"), dict) else {}
        if not close_gate.get("path") or not close_gate.get("digest"):
            return None, ["CHAIN_CLOSURE_NOT_EVIDENCED"]
        completed = [str(x) for x in (state.get("completed") or []) if str(x)]
        if len(completed) != len(set(completed)):
            return None, ["CHAIN_STATE_INVALID: duplicate completed"]
        if current in completed:
            return None, ["CHAIN_ALREADY_ADVANCED"]
        runs = state.get("runs") if isinstance(state.get("runs"), dict) else {}
        if write:
            runs[current] = self._write_chain_receipt(run, current)
        else:
            runs[current] = {"run_id": run.get("run_id"), "start_id": current,
                             "commit_sha": (run.get("commit") or {}).get("sha"),
                             "candidate_digest": (run.get("candidate") or {}).get("digest"),
                             "closed_at": run.get("closed_at"),
                             "receipt_path": f"EXECUTION/CHAIN_RUNS/{current}.json"}
        state["runs"] = runs
        completed.append(current)
        state["completed"] = completed
        state["last_closed_start"] = current
        remaining = [x for x in plan["starts"] if x not in completed]
        if not remaining:
            state["status"] = "COMPLETE"
            state["current"] = None
            state["stop_reason"] = None
            state["updated_at"] = self._now()
            if write:
                self.save_chain_state(state)
            return {"chain": state}, []
        budget = plan.get("budget") if isinstance(plan.get("budget"), dict) else {}
        if len(completed) >= _int(budget.get("max_starts"), 0):
            state["status"] = "STOPPED"
            state["stop_reason"] = "BUDGET_EXCEEDED"
            state["current"] = None
            if write:
                self.save_chain_state(state)
            return {"chain": state}, []
        reason = self.chain_stop_reason(state, plan)
        if reason:
            state["status"] = "STOPPED"
            state["stop_reason"] = reason
            state["current"] = None
            if write:
                self.save_chain_state(state)
            return {"chain": state}, []
        nxt = remaining[0]
        state["current"] = nxt
        attempts = state.get("attempts") if isinstance(state.get("attempts"), dict) else {}
        attempts[nxt] = _int(attempts.get(nxt), 0) + 1
        state["attempts"] = attempts
        if _int(attempts[nxt], 0) > _int(budget.get("max_attempts_per_start"), 0):
            state["status"] = "STOPPED"
            state["stop_reason"] = "BUDGET_EXCEEDED"
            if write:
                self.save_chain_state(state)
            return {"chain": state}, []
        state["updated_at"] = self._now()
        doc, errors = self.run_begin(nxt, write=False, from_chain=True)
        if errors:
            state["status"] = "PAUSED"
            state["stop_reason"] = self.chain_error_reason(errors)
            if write:
                self.save_chain_state(state)
            return None, errors
        if write:
            _doc, errors = self.run_begin(nxt, write=True, from_chain=True)
            if errors:
                state["status"] = "PAUSED"
                state["stop_reason"] = self.chain_error_reason(errors)
                self.save_chain_state(state)
                return None, errors
            self.save_chain_state(state)
        return {"chain": state, "run": doc}, []

    def chain_resume(self, write=False):
        state = self.load_chain_state()
        if not isinstance(state, dict) or not state:
            return None, ["CHAIN_NOT_STARTED"]
        if not isinstance(state.get("completed", []), list) or not isinstance(state.get("starts"), list):
            return None, ["CHAIN_STATE_INVALID"]
        if str(state.get("status") or "") != "PAUSED":
            return None, [f"CHAIN_STATUS: {state.get('status')}"]
        plan, errors = self.validate_chain_plan()
        if errors:
            return None, errors
        if state.get("task_first"):
            return self._chain_resume_task_first(state, plan, write)
        current = str(state.get("current") or "")
        run = self.load_run()
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        digest = str(effective.get("plan_digest") if isinstance(effective, dict) else "")
        if current:
            auth_problem = self.authorization_problem(current, digest)
            if auth_problem:
                return None, [auth_problem]
        if (current and isinstance(run, dict) and str(run.get("start_id")) == current
                and str(run.get("status")) in {"CLOSED_CLAIMED", "CLOSED_LEGACY"}):
            return None, ["CHAIN_CLOSURE_NOT_EVIDENCED"]
        if current and isinstance(run, dict) and str(run.get("start_id")) == current and str(run.get("status")) == "CLOSED":
            close_gate = run.get("close_gate") if isinstance(run.get("close_gate"), dict) else {}
            if (str(run.get("closure_basis") or "") != "EXECUTION_EVIDENCE"
                    or not close_gate.get("path") or not close_gate.get("digest")):
                return None, ["CHAIN_CLOSURE_NOT_EVIDENCED"]
            state["status"] = "RUNNING"
            state["stop_reason"] = None
            state["updated_at"] = self._now()
            if write:
                self.save_chain_state(state)
                return self.chain_advance(True)
            return {"chain": state, "pending_advance": True}, []
        if current and isinstance(run, dict) and str(run.get("start_id")) == current and str(run.get("status")) == "FROZEN":
            if any(str(r.get("verdict") or "").upper() == "REJECT"
                   for r in (run.get("reviews") or []) if isinstance(r, dict)):
                return None, ["RUN_REWORK_REQUIRED: run rework before chain resume"]
        if current and isinstance(run, dict) and str(run.get("start_id")) == current and str(run.get("status")) in {
                "ADMITTED", "FROZEN", "COMMITTED"}:
            state["status"] = "RUNNING"
            state["stop_reason"] = None
            state["updated_at"] = self._now()
            if write:
                self.save_chain_state(state)
            return {"chain": state, "run": run}, []
        completed = {str(x) for x in (state.get("completed") or [])}
        remaining = [x for x in plan["starts"] if x not in completed]
        if not remaining:
            state["status"] = "COMPLETE"
            if write:
                self.save_chain_state(state)
            return {"chain": state}, []
        nxt = remaining[0]
        doc, errors = self.run_begin(nxt, write=False, from_chain=True, allow_paused=True)
        if errors:
            return None, errors
        if write:
            _doc, errors = self.run_begin(nxt, write=True, from_chain=True, allow_paused=True)
            if errors:
                state["status"] = "PAUSED"
                state["stop_reason"] = self.chain_error_reason(errors)
                self.save_chain_state(state)
                return None, errors
            state["current"] = nxt
            state["status"] = "RUNNING"
            state["stop_reason"] = None
            state["updated_at"] = self._now()
            self.save_chain_state(state)
        return {"chain": state, "run": doc}, []

    def chain_recover(self, write=False):
        """Recover a RUN/CHAIN crash window without inventing completion."""
        plan, errors = self.validate_chain_plan()
        if errors:
            return None, errors
        starts = [str(x) for x in plan["starts"]]
        state = self.load_chain_state()
        if state.get("task_first") or (not self.load_run()
                                       and (self.root / "EXECUTION/STARTS.json").is_file()):
            return self._chain_recover_task_first(plan, write)
        run = self.load_run()
        if not run:
            return None, ["CHAIN_RUN_MISSING"]
        if str(run.get("status")) in {"CLOSED_CLAIMED", "CLOSED_LEGACY"}:
            return None, ["CHAIN_CLOSURE_NOT_EVIDENCED"]
        if str(run.get("status")) == "CLOSED":
            close_gate = run.get("close_gate") if isinstance(run.get("close_gate"), dict) else {}
            if (str(run.get("closure_basis") or "") != "EXECUTION_EVIDENCE"
                    or not close_gate.get("path") or not close_gate.get("digest")):
                return None, ["CHAIN_CLOSURE_NOT_EVIDENCED"]
        if state and (not isinstance(state.get("starts"), list)
                      or not isinstance(state.get("completed", []), list)
                      or not all(isinstance(x, str) for x in state.get("completed", []))):
            return None, ["CHAIN_STATE_INVALID"]
        if state and [str(x) for x in state.get("starts")] != starts:
            return None, ["CHAIN_STATE_INVALID: starts"]
        rid = str(run.get("start_id") or "")
        if rid not in starts:
            return None, ["CHAIN_RUN_UNKNOWN_START"]
        idx = starts.index(rid)
        if not state:
            if idx != 0:
                return None, ["CHAIN_RECOVERY_UNSAFE: missing chain history"]
            state = {
                "schema_version": "1.0", "kind": "CHAIN", "chain_id": str(plan.get("chain_id") or "CHAIN"),
                "plan_digest": (load(self.root / "construction/effective-plan.json", {}) or {}).get("plan_digest"),
                "chain_plan_digest": ("sha256:" + hashlib.sha256(
                    (self.root / "construction/CHAIN_PLAN.json").read_bytes()).hexdigest()),
                "status": "RUNNING", "starts": starts, "completed": [], "current": rid,
                "attempts": {rid: 1}, "runs": {}, "stop_reason": None, "updated_at": self._now(),
            }
        else:
            completed = [str(x) for x in (state.get("completed") or [])]
            if completed != starts[:len(completed)]:
                return None, ["CHAIN_RECOVERY_UNSAFE: completed prefix"]
            runs = state.get("runs") if isinstance(state.get("runs"), dict) else {}
            for sid in completed:
                row = runs.get(sid)
                rel = f"EXECUTION/CHAIN_RUNS/{sid}.json"
                receipt_path = self.root / rel
                if isinstance(row, dict) and row.get("receipt_path") and (self.root / str(row["receipt_path"])).is_file():
                    receipt_problem = self._chain_receipt_problem(row, sid)
                    if receipt_problem and receipt_problem != "legacy":
                        return None, [f"CHAIN_RECOVERY_UNSAFE: malformed receipt {sid}"]
                    if (self.root / ".git").exists():
                        try:
                            self._git("cat-file", "-e", f"{row.get('commit_sha')}^{{commit}}")
                        except Exception:
                            return None, [f"CHAIN_RECOVERY_UNSAFE: missing commit {sid}"]
                    continue
                if sid == rid and str(run.get("status")) == "CLOSED":
                    runs[sid] = self._write_chain_receipt(run, sid) if write else {}
                    if not write:
                        return None, ["CHAIN_RECOVERY_REQUIRES_WRITE"]
                elif receipt_path.is_file():
                    data = load(receipt_path, {})
                    if not isinstance(data, dict):
                        return None, ["CHAIN_RECOVERY_UNSAFE: receipt"]
                    candidate_row = {"run_id": data.get("run_id"), "start_id": sid,
                                     "commit_sha": (data.get("commit") or {}).get("sha"),
                                     "candidate_digest": (data.get("candidate") or {}).get("digest"),
                                     "closed_at": data.get("closed_at"), "receipt_path": rel,
                                     "receipt_sha256": "sha256:" + hashlib.sha256(receipt_path.read_bytes()).hexdigest()}
                    receipt_problem = self._chain_receipt_problem(candidate_row, sid)
                    if receipt_problem and receipt_problem != "legacy":
                        return None, [f"CHAIN_RECOVERY_UNSAFE: malformed receipt {sid}"]
                    if (self.root / ".git").exists():
                        try:
                            self._git("cat-file", "-e", f"{candidate_row.get('commit_sha')}^{{commit}}")
                        except Exception:
                            return None, [f"CHAIN_RECOVERY_UNSAFE: missing commit {sid}"]
                    runs[sid] = candidate_row
                else:
                    return None, [f"CHAIN_RECOVERY_UNSAFE: missing evidence {sid}"]
            state["runs"] = runs
            if idx < len(completed):
                if str(run.get("status")) == "CLOSED":
                    state["status"] = "RUNNING"
                    if write:
                        self.save_chain_state(state)
                    return self.chain_advance(write)
                return None, ["CHAIN_RECOVERY_UNSAFE: RUN already completed"]
            if idx > len(completed):
                return None, ["CHAIN_RECOVERY_UNSAFE: gap in completed history"]
            state["current"] = rid
            state["status"] = "RUNNING"
            state["updated_at"] = self._now()
        if state and not state.get("chain_plan_digest"):
            state["chain_plan_digest"] = ("sha256:" + hashlib.sha256(
                (self.root / "construction/CHAIN_PLAN.json").read_bytes()).hexdigest())
        if write:
            self.save_chain_state(state)
        if str(run.get("status")) == "CLOSED":
            return self.chain_advance(write)
        return {"chain": state, "run": run}, []

    def check_chain_state(self):
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("chain-state")
            return
        path = self.chain_state_path()
        if not path.is_file():
            self.checked.append("chain-state")
            return
        state = load(path, {})
        if isinstance(state, dict) and _int(state.get("revision"), 0) < 1:
            self.add("P2", "CHAIN_REVISION_MISSING", "EXECUTION/CHAIN.json",
                     "CHAIN has no monotonic revision.", "Write CHAIN through the coordinator.")
        if not isinstance(state, dict) or str(state.get("status") or "") not in {
                "RUNNING", "PAUSED", "STOPPED", "COMPLETE"}:
            self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                     "Chain state is not valid.", "Restart via onepack chain start.")
            self.checked.append("chain-state")
            return
        if not isinstance(state.get("starts"), list) or not isinstance(state.get("completed", []), list):
            self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                     "starts/completed are not lists.", "Restart the chain.")
            self.checked.append("chain-state")
            return
        starts = [str(x) for x in (state.get("starts") or [])]
        completed = [str(x) for x in (state.get("completed") or [])]
        if not starts or len(completed) != len(set(completed)) or completed != starts[:len(completed)]:
            self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                     "Completed STARTs are not an ordered prefix of the chain.", "Re-run the chain.")
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        if str(state.get("plan_digest") or "") != str(effective.get("plan_digest") if isinstance(effective, dict) else ""):
            self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                     "Chain is bound to a different plan digest.", "Restart the chain for the current plan.")
        chain_plan = load(self.root / "construction/CHAIN_PLAN.json", {})
        if isinstance(chain_plan, dict) and isinstance(chain_plan.get("starts"), list):
            if [str(x) for x in chain_plan["starts"]] != starts:
                self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                         "Chain starts do not match the approved CHAIN_PLAN.", "Restart the chain from the approved plan.")
            plan_chain_id = str(chain_plan.get("chain_id") or "")
            if plan_chain_id and str(state.get("chain_id") or "") != plan_chain_id:
                self.add("P1", "CHAIN_ID_MISMATCH", "EXECUTION/CHAIN.json",
                         f"Chain id {state.get('chain_id')!r} != approved "
                         f"{plan_chain_id!r}.",
                         "Restart the chain from the approved CHAIN_PLAN; do not rename it.")
            plan_path = self.root / "construction/CHAIN_PLAN.json"
            if plan_path.is_file():
                expected_digest = "sha256:" + hashlib.sha256(plan_path.read_bytes()).hexdigest()
                if str(state.get("chain_plan_digest") or "") != expected_digest:
                    self.add("P1", "CHAIN_PLAN_DIGEST_MISMATCH", "EXECUTION/CHAIN.json",
                             "Chain plan digest does not match construction/CHAIN_PLAN.json.",
                             "Restart the chain; plan budget/stop conditions changed.")
        runs = state.get("runs") if isinstance(state.get("runs"), dict) else {}
        for sid in completed:
            row = runs.get(sid)
            if not isinstance(row, dict) or not row.get("run_id") or not row.get("commit_sha") or not row.get("candidate_digest"):
                self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                         f"Completed START {sid} has no run/commit/candidate evidence.", "Re-run the coordinator/chain.")
            else:
                receipt_problem = self._chain_receipt_problem(row, sid)
                if receipt_problem == "legacy":
                    self.add("P2", "CHAIN_RECEIPT_LEGACY", "EXECUTION/CHAIN.json",
                             f"Completed START {sid} has a pre-R2 receipt without closure_basis; it is not delivery evidence.",
                             "Re-close that START with evidence if the chain is to be trusted.")
                elif receipt_problem:
                    self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                             f"Completed START {sid} run receipt is missing or does not match.", "Re-run the coordinator/chain.")
            if (self.root / ".git").exists() and isinstance(row, dict) and row.get("commit_sha"):
                try:
                    self._git("cat-file", "-e", f"{row['commit_sha']}^{{commit}}")
                except Exception:
                    self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                             f"Completed START {sid} references a missing commit.", "Re-run the coordinator/chain.")
        attempts = state.get("attempts") if isinstance(state.get("attempts"), dict) else {}
        for sid, value in attempts.items():
            if not isinstance(_int(value, -1), int) or _int(value, -1) < 0:
                self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                         f"Attempt count for {sid} is invalid.", "Fix the chain state.")
        if str(state.get("status")) == "RUNNING":
            nxt = starts[len(completed)] if len(completed) < len(starts) else None
            if not nxt or str(state.get("current")) != nxt:
                self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                         "RUNNING chain current does not match the next START.", "Re-run the chain.")
            run = self.load_run()
            if not state.get("task_first") and (not run or str(run.get("start_id")) != nxt):
                self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                         "RUNNING chain has no RUN for the current START.", "Run chain advance/resume.")
            elif str(run.get("status")) == "CLOSED_CLAIMED":
                self.add("P2", "CHAIN_CURRENT_CLAIMED", "EXECUTION/CHAIN.json",
                         "Current RUN is closed on a package claim; the chain cannot advance.",
                         "Produce Task/START evidence and re-close, or abort/stop the chain.")
        if str(state.get("status")) in {"COMPLETE", "STOPPED"}:
            run = self.load_run()
            if run and str(run.get("status")) in {"ADMITTED", "FROZEN", "COMMITTED"}:
                self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                         "Chain is COMPLETE/STOPPED but a RUN is still active.", "Close/abort the RUN before completing the chain.")
        if str(state.get("status")) == "COMPLETE" and completed != starts:
            self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                     "COMPLETE chain did not finish every START.", "Re-run the chain.")
        stop = str(state.get("stop_reason") or "")
        if stop and stop not in self.CHAIN_STOPS:
            self.add("P1", "CHAIN_STATE_INVALID", "EXECUTION/CHAIN.json",
                     f"Unknown chain stop reason {stop!r}.", "Fix the chain state.")
        self.checked.append("chain-state")

    def chain_status(self):
        state = self.load_chain_state()
        if not state:
            return {"schema_version": "1.0", "kind": "CHAIN_STATUS", "status": "NOT_STARTED"}
        return {"schema_version": "1.0", "kind": "CHAIN_STATUS", **state}

    def check_start_close_gates(self):
        gate_dir = self.root / "EXECUTION/GATES"
        starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
        current_run = self.load_run()
        legacy_context = str(current_run.get("status") or "") in {"CLOSED_LEGACY", "CLOSED_CLAIMED"}
        gate_files = sorted(gate_dir.glob("START-*.json")) if gate_dir.is_dir() else []
        current_gate = current_run.get("close_gate") if isinstance(current_run.get("close_gate"), dict) else {}
        handcrafted = (not self.generated and not gate_files and not legacy_context
                       and not current_gate.get("path"))
        for start in starts_doc.get("starts") or []:
            if not isinstance(start, dict):
                continue
            if str(start.get("start_status") or start.get("status") or "").upper() != "CLOSED_DONE":
                continue
            sid = str(start.get("start_id") or "")
            pointer = start.get("close_gate") if isinstance(start.get("close_gate"), dict) else {}
            if not pointer.get("path") or not pointer.get("digest"):
                self.add("P2" if (legacy_context or handcrafted) else "P1",
                         "RUN_CLOSE_GATE_LEGACY" if (legacy_context or handcrafted) else "RUN_CLOSE_GATE_MISSING",
                         "EXECUTION/STARTS.json",
                         f"CLOSED_DONE START {sid} has no close-gate pointer.",
                         "Re-close the START through the coordinator.")
                continue
            pointer_path = (self.root / str(pointer["path"])).resolve()
            try:
                pointer_path.relative_to(self.root.resolve())
            except ValueError:
                self.add("P1", "RUN_CLOSE_GATE_INVALID", str(pointer["path"]),
                         f"START {sid} close gate escapes the package.", "Re-close the START.")
                continue
            if not pointer_path.is_file():
                self.add("P1", "RUN_CLOSE_GATE_MISSING", str(pointer["path"]),
                         f"START {sid} close-gate file is missing.", "Re-close the START.")
                continue
            pointer_data = load(pointer_path, None)
            safe_sid = re.sub(r"[^A-Za-z0-9_.-]+", "-", sid)
            if (not isinstance(pointer_data, dict)
                    or str(pointer_data.get("receipt_digest")) != str(pointer.get("digest"))):
                self.add("P1", "RUN_CLOSE_GATE_INVALID", str(pointer["path"]),
                         f"START {sid} close-gate pointer does not match the receipt.", "Re-close the START.")
            elif (str(pointer_data.get("kind")) != "START_CLOSE_GATE"
                  or str(pointer_data.get("start_id")) != sid
                  or Path(str(pointer["path"])).name != f"START-{safe_sid}.json"):
                self.add("P1", "RUN_CLOSE_GATE_INVALID", str(pointer["path"]),
                         f"START {sid} close-gate pointer is not this START's gate.", "Re-close the START.")
            elif pointer.get("file_sha256") and file_digest(pointer_path) != str(pointer.get("file_sha256")):
                self.add("P1", "RUN_CLOSE_GATE_INVALID", str(pointer["path"]),
                         f"START {sid} close-gate file changed.", "Re-close the START.")
        if not gate_dir.is_dir():
            self.checked.append("start-close-gates")
            return
        for path in sorted(gate_dir.glob("START-*.json")):
            rel_path = str(path.relative_to(self.root))
            data = load(path, None)
            if not isinstance(data, dict):
                self.add("P1", "RUN_CLOSE_GATE_INVALID", rel_path,
                         "START close gate is not an object.", "Re-close through the coordinator.")
                continue
            body = {k: v for k, v in data.items() if k != "receipt_digest"}
            if canonical_digest(body) != str(data.get("receipt_digest")):
                self.add("P1", "RUN_CLOSE_GATE_INVALID", rel_path,
                         "START close gate digest does not match its content.", "Re-close through the coordinator.")
            hmac_problem = self._host_hmac_problem(data)
            if hmac_problem:
                self.add("P1", "RUN_CLOSE_GATE_UNSIGNED", rel_path, hmac_problem,
                         "Re-close through the host that holds the HMAC key.")
            result = data.get("gate_result") if isinstance(data.get("gate_result"), dict) else {}
            if str(result.get("result")) not in {"PASS", "READY_TO_CLOSE"}:
                self.add("P1", "RUN_CLOSE_GATE_INVALID", rel_path,
                         f"START close gate result={result.get('result')!r}.", "Re-run the evidence gate.")
            gate_kind = str(data.get("kind") or "")
            close_digests = data.get("close_digests") if isinstance(data.get("close_digests"), dict) else {}
            if not close_digests:
                self.add("P1" if gate_kind == "START_CLOSE_GATE" else "P2",
                         "RUN_CLOSE_GATE_INVALID" if gate_kind == "START_CLOSE_GATE" else "RUN_CLOSE_GATE_LEGACY",
                         rel_path, "START close gate has no per-START close digests.", "Re-close the START.")
            else:
                if not data.get("plan_digest") or not isinstance(data.get("plan_task_ids"), list):
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", rel_path,
                             "START close gate lacks plan_digest/plan_task_ids.", "Re-close the START.")
                for file_rel in ("ONEPACK_PLAN.json", "EXECUTION/RUNTIME_CONTRACT.json"):
                    actual = file_digest(self.root / file_rel)
                    if close_digests.get(file_rel) != actual:
                        self.add("P1", "RUN_EVIDENCE_DRIFT", file_rel,
                                 "Plan/runtime input changed after a START close gate was recorded.",
                                 "Re-close the START through the coordinator.")
                effective_now = load(self.root / "construction/effective-plan.json", {}) or {}
                if (close_digests.get("effective_plan_content_digest")
                        and str(effective_now.get("content_digest") or "")
                        != str(close_digests.get("effective_plan_content_digest"))):
                    self.add("P1", "RUN_EVIDENCE_DRIFT", "construction/effective-plan.json",
                             "Effective plan content changed after a START close gate was recorded.",
                             "Re-close the START.")
                if (close_digests.get("effective_plan_digest")
                        and str(effective_now.get("plan_digest") or "")
                        != str(close_digests.get("effective_plan_digest"))):
                    self.add("P1", "RUN_CLOSE_GATE_STALE", rel_path,
                             "START close gate was recorded for a different raw plan.", "Re-close the START.")
                if (close_digests.get("runtime_actual")
                        and str(close_digests.get("runtime_actual"))
                        != canonical_digest(self.runtime_actual())):
                    self.add("P1", "RUN_EVIDENCE_DRIFT", rel_path,
                             "Runtime modules changed after a START close gate was recorded.",
                             "Re-close the START through the coordinator.")
                adm_path = str(close_digests.get("admission_path") or "")
                adm_digest = str(close_digests.get("admission_digest") or "")
                gate_doc = {"run_id": data.get("run_id"), "admission_path": adm_path,
                            "commit": {"sha": data.get("commit_sha")}}
                _adm_rel, committed_adm = self._committed_admission(gate_doc)
                if not adm_path and committed_adm is not None:
                    self.add("P1", "RUN_ADMISSION_INVALID", rel_path,
                             "An admission record for this RUN is committed but the START gate does not reference it.",
                             "Re-close the START through the coordinator.")
                elif adm_path and committed_adm is not None and str(committed_adm.get("digest")) != adm_digest:
                    self.add("P1", "RUN_ADMISSION_INVALID", rel_path,
                             "START gate admission digest differs from the committed admission.",
                             "Re-close the START through the coordinator.")
                if adm_path:
                    adm_data = load(self.root / adm_path, None)
                    adm_body = ({k: v for k, v in adm_data.items() if k != "digest"}
                                if isinstance(adm_data, dict) else {})
                    if not isinstance(adm_data, dict) or canonical_digest(adm_body) != adm_digest:
                        self.add("P1", "RUN_ADMISSION_INVALID", rel_path,
                                 "START close gate admission record is missing or tampered.",
                                 "Re-close the START through the coordinator.")
                    else:
                        preexisting = {str(r.get("path")) for r in
                                       ((adm_data.get("baseline") or {}).get("worktree") or [])
                                       if isinstance(r, dict)}
                        claims = data.get("baseline_claims") if isinstance(data.get("baseline_claims"), dict) else {}
                        if preexisting and not claims:
                            self.add("P1", "RUN_BASELINE_CLAIMS_MISSING", rel_path,
                                     "START close gate has no baseline claims for an adopted baseline.",
                                     "Re-close the START through the coordinator.")
                        for tid in (data.get("plan_task_ids") or []):
                            claimed = claims.get(str(tid)) if isinstance(claims.get(str(tid)), list) else []
                            if preexisting and (not claimed or not set(map(str, claimed)) <= preexisting):
                                self.add("P1", "RUN_BASELINE_CLAIMS_INVALID", rel_path,
                                         f"START close gate claim for {tid} is missing or not in the admitted baseline.",
                                         "Re-close the START through the coordinator.")
            task_receipts = data.get("task_receipt_digests") if isinstance(data.get("task_receipt_digests"), dict) else {}
            if not task_receipts:
                self.add("P1" if gate_kind == "START_CLOSE_GATE" else "P2",
                         "RUN_CLOSE_GATE_INVALID" if gate_kind == "START_CLOSE_GATE" else "RUN_CLOSE_GATE_LEGACY",
                         rel_path, "START close gate has no Task receipt digests.", "Re-close the START.")
            for tid, row in task_receipts.items():
                if not isinstance(row, dict) or not row.get("path") or not row.get("digest"):
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", rel_path,
                             f"Task receipt digest for {tid} is incomplete.", "Re-close the START.")
                    continue
                receipt_path = (self.root / str(row["path"])).resolve()
                try:
                    receipt_path.relative_to(self.root.resolve())
                except ValueError:
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", rel_path,
                             f"Task receipt for {tid} escapes the package.", "Re-close the START.")
                    continue
                receipt_data = load(receipt_path, None)
                if (not isinstance(receipt_data, dict)
                        or str(receipt_data.get("receipt_digest")) != str(row.get("digest"))):
                    self.add("P1", "RUN_TASK_RECEIPT_STALE", str(row["path"]),
                             "Task receipt changed after the START close gate was recorded.", "Re-close the START.")
                elif row.get("file_sha256") and file_digest(receipt_path) != str(row["file_sha256"]):
                    self.add("P1", "RUN_TASK_RECEIPT_STALE", str(row["path"]),
                             "Task receipt file changed after the START close gate was recorded.", "Re-close the START.")
            integration = data.get("integration_evidence") if isinstance(data.get("integration_evidence"), dict) else {}
            if not integration:
                self.add("P1" if gate_kind == "START_CLOSE_GATE" else "P2",
                         "RUN_CLOSE_GATE_INVALID" if gate_kind == "START_CLOSE_GATE" else "RUN_CLOSE_GATE_LEGACY",
                         rel_path, "START close gate has no integration evidence digest.", "Re-close the START.")
            else:
                ev_id = str(integration.get("evidence_id") or "")
                ev_doc = load(self.root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
                ev = next((r for r in (ev_doc.get("records") or [])
                           if isinstance(r, dict) and str(r.get("evidence_id")) == ev_id), None)
                if not ev or canonical_digest(ev) != str(integration.get("digest")):
                    self.add("P1", "RUN_EVIDENCE_DRIFT", "EXECUTION/EVIDENCE_INDEX.json",
                             "Integration evidence changed after a START close gate was recorded.",
                             "Re-close the START.")
            plan_digest = str(data.get("plan_digest") or "")
            effective = load(self.root / "construction/effective-plan.json", {}) or {}
            if plan_digest and str(effective.get("plan_digest") or "") != plan_digest:
                self.add("P1", "RUN_CLOSE_GATE_STALE", rel_path,
                         "START close gate was recorded for a different plan.", "Re-close the START.")
            sid = str(data.get("start_id") or "")
            plan_start, plan_members = self._plan_start(sid) if sid else (None, [])
            receipt_ids = data.get("plan_task_ids")
            if plan_start and isinstance(receipt_ids, list):
                if sorted(str(x) for x in receipt_ids) != sorted(str(t.get("task_id")) for t in plan_members):
                    self.add("P1", "RUN_TASK_SET_MISMATCH", rel_path,
                             "START close gate Task set differs from the plan.", "Re-close the START.")
        self.checked.append("start-close-gates")

    def check_run_state(self):
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("run-state")
            return
        path = self.root / "state/RUN.json"
        if not path.is_file():
            self.checked.append("run-state")
            return
        doc = load(path, {})
        if not isinstance(doc, dict):
            self.add("P1", "RUN_STATE_INVALID", "state/RUN.json", "RUN.json is not an object.", "Regenerate it via onepack run.")
            self.checked.append("run-state")
            return
        status = str(doc.get("status") or "").upper()
        if _int(doc.get("revision"), 0) < 1:
            self.add("P2", "RUN_REVISION_MISSING", "state/RUN.json",
                     "RUN has no monotonic revision.", "Write RUN through the coordinator.")
        if status not in {"ADMITTED", "FROZEN", "COMMITTED", "CLOSED", "CLOSED_CLAIMED",
                          "CLOSED_LEGACY", "ABORTED"}:
            self.add("P1", "RUN_STATE_INVALID", "state/RUN.json", f"status={status!r}.", "Use a coordinator-written RUN.json.")
        starts, _tasks = self.detect()
        if doc.get("start_id") not in {s["start_id"] for s in starts}:
            self.add("P1", "RUN_STATE_INVALID", "state/RUN.json", "start_id is not in the plan.", "Rebind the run.")
        if status == "ADMITTED":
            starts_ledger = load(self.root / "EXECUTION/STARTS.json", {}) or {}
            admitted_start = next((s for s in (starts_ledger.get("starts") or [])
                                   if isinstance(s, dict) and str(s.get("start_id")) == str(doc.get("start_id"))), None)
            if (isinstance(admitted_start, dict)
                    and str(admitted_start.get("start_status") or admitted_start.get("status") or "").upper()
                    in {"CLOSED_CLAIMED", "CLOSED_DONE", "CLOSED_LEGACY"}):
                self.add("P1", "RUN_START_STATUS", "EXECUTION/STARTS.json",
                         "ADMITTED RUN's START is already closed.",
                         "Reset the START to PLANNED (run abort/archive) before beginning.")
        plan_start, plan_members = self._plan_start(str(doc.get("start_id")))
        if plan_start:
            set_problem = self._task_set_problem(str(doc.get("start_id")), plan_members)
            if set_problem:
                self.add("P1", "RUN_TASK_SET_MISMATCH", "EXECUTION/TASKS.json", set_problem,
                         "Restore the plan START membership; reclose through the coordinator.")
            ledger_by = {str(t.get("task_id")): t for t in self._ledger_tasks(str(doc.get("start_id")))}
            for plan_task in plan_members:
                ledger_task = ledger_by.get(str(plan_task.get("task_id")))
                if not ledger_task:
                    continue
                fields = ["write_paths", "test_paths", "acceptance_ids",
                          "quality_selection", "review_roles"]
                policy = str(plan_task.get("tdd_case_policy")
                             or ledger_task.get("tdd_case_policy") or "OFF").upper()
                if policy != "OFF":
                    fields += ["tdd_case_policy", "tdd_cases", "test_matrix",
                               "tdd_cases_overflow"]
                for field in fields:
                    if not _binding_pair_equal(plan_task, ledger_task, field):
                        self.add("P1", "TASK_PLAN_FIELD_DRIFT", str(plan_task.get("task_id")),
                                 f"{field} differs between the compiled plan and EXECUTION/TASKS.json.",
                                 "Rebuild the ledger from the plan; do not delete Task requirements.")
        admission = self._load_admission(doc) if doc.get("admission_path") else None
        if doc.get("admission_path") and admission is None:
            self.add("P1", "RUN_ADMISSION_INVALID", "state/RUN.json",
                     "RUN admission record is missing or does not match its digest.",
                     "Do not edit the admission record; re-begin through the coordinator.")
        if not doc.get("admission_path") and self._admission_for_run_id(str(doc.get("run_id"))):
            self.add("P1", "RUN_ADMISSION_INVALID", "state/RUN.json",
                     "An admission record for this RUN exists but RUN does not reference it.",
                     "Do not remove admission_path; re-begin through the coordinator.")
        committed_rel, committed_admission = (self._committed_admission(doc)
                                              if status in {"COMMITTED", "CLOSED"} else ("", None))
        if status in {"COMMITTED", "CLOSED"}:
            if doc.get("admission_path") and not committed_admission:
                self.add("P1", "RUN_ADMISSION_NOT_COMMITTED", "state/RUN.json",
                         "RUN admission record is not in the RUN commit.",
                         "Commit EXECUTION/ADMISSIONS/<run_id>.json with the implementation commit.")
            if not doc.get("admission_path") and committed_admission:
                self.add("P1", "RUN_ADMISSION_INVALID", "state/RUN.json",
                         "An admission record for this RUN is committed but RUN does not reference it.",
                         "Do not remove admission_path; re-begin through the coordinator.")
        if committed_admission is not None:
            if (doc.get("admission_digest")
                    and str(doc.get("admission_digest")) != str(committed_admission.get("digest"))):
                self.add("P1", "RUN_ADMISSION_INVALID", "state/RUN.json",
                         "RUN admission digest differs from the committed admission.",
                         "Do not edit the admission record; re-begin through the coordinator.")
            working_admission = self._load_admission(doc)
            if (working_admission is not None
                    and str(working_admission.get("digest")) != str(committed_admission.get("digest"))):
                self.add("P1", "RUN_ADMISSION_INVALID", "state/RUN.json",
                         "Working admission differs from the committed admission.",
                         "Restore the committed admission or re-begin.")
            admission = committed_admission
        baseline = (admission or {}).get("baseline") if isinstance(admission, dict) else None
        if not isinstance(baseline, dict):
            baseline = doc.get("baseline") if isinstance(doc.get("baseline"), dict) else {}
        if baseline:
            baseline_payload = {k: v for k, v in baseline.items() if k != "digest"}
            if canonical_digest(baseline_payload) != str(baseline.get("digest")):
                self.add("P1", "RUN_BASELINE_INVALID", "state/RUN.json",
                         "Baseline manifest digest does not match its content.",
                         "Re-run the coordinator; do not edit the baseline record.")
        if (not doc.get("admission_path")
                and (str(doc.get("baseline_policy") or "") == "ADOPTED"
                     or (doc.get("baseline") or {}).get("worktree"))):
            self.add("P2", "RUN_ADMISSION_LEGACY", "state/RUN.json",
                     "Pre-v5.15 RUN has no admission record; adoption is recorded only in RUN.json.",
                     "Re-create the RUN with the current coordinator for a durable admission record.")
        if plan_start:
            claims_problem = self._baseline_claims_problem(doc, plan_members, baseline)
            if claims_problem:
                sev = "P1" if status == "CLOSED" else "P2"
                code = claims_problem.split(":", 1)[0]
                self.add(sev, code, "state/RUN.json", claims_problem,
                         "Re-freeze with --adopt-baseline so per-Task claims are recorded.")
            else:
                claims = doc.get("baseline_claims") if isinstance(doc.get("baseline_claims"), dict) else {}
                for plan_task in plan_members:
                    tid = str(plan_task.get("task_id"))
                    claimed = claims.get(tid) if isinstance(claims.get(tid), list) else []
                    if not claimed:
                        continue
                    write_paths = [str(x) for x in (plan_task.get("write_paths") or [])]
                    if write_paths and not any(self._under_scopes(str(p), write_paths) for p in claimed):
                        self.add("P2", "RUN_TEST_ONLY_ADOPTION", tid,
                                 "Task adopted only test paths; no implementation path was claimed.",
                                 "Record a reviewed reason or implement the Task.")
        candidate = doc.get("candidate") if isinstance(doc.get("candidate"), dict) else {}
        if candidate and not isinstance(candidate.get("worktree"), list):
            self.add("P1", "RUN_CANDIDATE_INVALID", "state/RUN.json",
                     "candidate.worktree is not a list.", "Re-freeze via onepack run freeze.")
        if status in {"FROZEN", "COMMITTED", "CLOSED", "CLOSED_CLAIMED", "CLOSED_LEGACY"}:
            payload = {k: v for k, v in candidate.items() if k != "digest"}
            expected = "sha256:" + hashlib.sha256(
                json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            if not candidate or candidate.get("digest") != expected:
                self.add("P1", "RUN_CANDIDATE_INVALID", "state/RUN.json",
                         "Frozen candidate digest does not match its manifest.", "Re-freeze via onepack run freeze.")
            try:
                live = self.candidate_manifest()
            except Exception:
                live = None
            if isinstance(live, dict) and not (doc.get("legacy_claim") or status == "CLOSED_LEGACY"):
                if live.get("build_inputs") != candidate.get("build_inputs"):
                    self.add("P1", "RUN_BUILD_INPUTS_CHANGED", "state/RUN.json",
                             "Plan/build inputs changed after the RUN was frozen.",
                             "Re-run the coordinator on the current plan; do not edit a frozen build input.")
                if (live.get("runtime") != candidate.get("runtime")
                        or live.get("runtime_actual") != candidate.get("runtime_actual")):
                    self.add("P1", "RUN_RUNTIME_CHANGED", "state/RUN.json",
                             "Runtime contract or runtime module bytes changed after the RUN was frozen.",
                             "Restore the frozen runtime or re-run the coordinator.")
                frozen_rows = {str(r.get("path")): str(r.get("digest"))
                               for r in (candidate.get("worktree") or []) if isinstance(r, dict)}
                live_rows = {str(r.get("path")): str(r.get("digest"))
                             for r in (live.get("worktree") or []) if isinstance(r, dict)}
                if status == "FROZEN":
                    changed = frozen_rows != live_rows
                else:
                    changed = bool(live_rows)
                if changed:
                    self.add("P1", "RUN_CANDIDATE_CHANGED", "state/RUN.json",
                             "Worktree differs from the frozen/closed candidate.",
                             "Restore the candidate or reopen through the coordinator.")
        if status in {"COMMITTED", "CLOSED", "CLOSED_CLAIMED", "CLOSED_LEGACY"}:
            commit = doc.get("commit") if isinstance(doc.get("commit"), dict) else {}
            if not commit.get("sha") or not commit.get("tree"):
                self.add("P1", "RUN_COMMIT_INVALID", "state/RUN.json", "Committed run has no commit sha/tree.", "Run onepack run commit with a real commit.")
            else:
                try:
                    actual_tree = self._git("rev-parse", f"{commit['sha']}^{{tree}}").strip()
                    self._git("cat-file", "-e", f"{commit['sha']}^{{commit}}")
                    if actual_tree != str(commit.get("tree")):
                        self.add("P1", "RUN_COMMIT_INVALID", "state/RUN.json",
                                 "RUN commit tree does not match the git object.", "Re-commit via the coordinator.")
                    baseline_head = str((doc.get("baseline") or {}).get("head") or "")
                    if not baseline_head or str(commit["sha"]) == baseline_head:
                        self.add("P1", "RUN_COMMIT_INVALID", "state/RUN.json",
                                 "RUN commit is the baseline, not a new implementation commit.", "Re-run the coordinator.")
                    else:
                        self._git("merge-base", "--is-ancestor", baseline_head, str(commit["sha"]))
                        rows = [r for r in (candidate.get("worktree") or []) if isinstance(r, dict)]
                        expected = {str(r.get("path")) for r in rows}
                        raw_diff = self._git("diff", "--name-status", "-z", baseline_head, str(commit["sha"]), "--")
                        parts = raw_diff.split("\0")
                        got, i = set(), 0
                        prefix = self._git("rev-parse", "--show-prefix").strip()
                        while i < len(parts):
                            st = parts[i]
                            if not st:
                                i += 1
                                continue
                            if st[:1] in {"R", "C"} and i + 2 < len(parts):
                                path = parts[i + 2]
                                i += 3
                            elif i + 1 < len(parts):
                                path = parts[i + 1]
                                i += 2
                            else:
                                break
                            rel = path[len(prefix):] if prefix and path.startswith(prefix) else path
                            if not self._mutable_path(rel):
                                got.add(rel)
                        if got != expected:
                            self.add("P1", "RUN_COMMIT_INVALID", "state/RUN.json",
                                     "RUN commit path set does not match the frozen candidate.", "Re-run the coordinator.")
                except Exception:
                    self.add("P1", "RUN_COMMIT_INVALID", "state/RUN.json",
                             "RUN commit is not a valid descendant of the baseline.", "Re-commit via the coordinator.")
            if not (doc.get("legacy_claim") or status == "CLOSED_LEGACY"):
                effective = load(self.root / "construction/effective-plan.json", {}) or {}
                if isinstance(effective, dict) and str(doc.get("plan_digest")) != str(effective.get("plan_digest")):
                    self.add("P1", "RUN_PLAN_STALE", "state/RUN.json",
                             "RUN is bound to a different plan digest.", "Re-run the coordinator for the current plan.")
                reviews = {str(r.get("role")): r for r in (doc.get("reviews") or []) if isinstance(r, dict)}
                if set(reviews) != {"A", "B"} or any(str(reviews[k].get("verdict")) != "PASS" for k in ("A", "B")):
                    self.add("P1", "RUN_REVIEWS_INVALID", "state/RUN.json", "Run has no two PASS reviews.", "Record A/B PASS before commit.")
                elif str(reviews["A"].get("reviewer") or "").strip().casefold() == str(reviews["B"].get("reviewer") or "").strip().casefold():
                    self.add("P1", "RUN_REVIEWS_INVALID", "state/RUN.json", "A/B reviewers are not independent.", "Use two reviewer contexts.")
                elif any(str(r.get("candidate_digest")) != str(candidate.get("digest")) for r in reviews.values()):
                    self.add("P1", "RUN_REVIEWS_STALE", "state/RUN.json", "Review is bound to a different candidate.", "Re-review the frozen candidate.")
        if status == "CLOSED_LEGACY":
            self.add("P2", "RUN_CLOSED_LEGACY", "state/RUN.json",
                     "Legacy CLOSED state was relabeled as a package claim; it is not execution evidence.",
                     "Produce evidence and re-close, or keep the legacy limitation explicit.")
            if str(doc.get("closure_basis") or "") != "LEGACY_CLAIM":
                self.add("P1", "RUN_CLAIM_BASIS", "state/RUN.json",
                         "CLOSED_LEGACY without closure_basis=LEGACY_CLAIM.", "Relabel via `run close --claim-only --reason ...`.")
            if not doc.get("legacy_reason"):
                self.add("P1", "RUN_CLAIM_REASON_MISSING", "state/RUN.json",
                         "Legacy close has no reason.", "Record the migration reason.")
        if status == "CLOSED_CLAIMED":
            self.add("P2", "RUN_CLOSED_CLAIMED", "state/RUN.json",
                     "RUN is closed on a package claim, not execution evidence.",
                     "Produce Task/START evidence and re-close, or keep the chain stopped here.")
            if str(doc.get("closure_basis") or "") != "PACKAGE_CLAIM":
                self.add("P1", "RUN_CLAIM_BASIS", "state/RUN.json",
                         "CLOSED_CLAIMED without closure_basis=PACKAGE_CLAIM.",
                         "Use `run close --claim-only --reason ...`.")
            if not doc.get("claim_reason"):
                self.add("P1", "RUN_CLAIM_REASON_MISSING", "state/RUN.json",
                         "Claimed close has no reason.", "Record why evidence-free closure was chosen.")
            evidence = doc.get("evidence") if isinstance(doc.get("evidence"), dict) else {}
            for rel, key in (("EXECUTION/TASKS.json", "tasks_sha256"),
                             ("EXECUTION/ACCEPTANCE.json", "acceptance_sha256")):
                path = self.root / rel
                actual = ("sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()) if path.is_file() else ""
                if evidence.get(key) != actual:
                    self.add("P1", "RUN_EVIDENCE_DRIFT", "state/RUN.json",
                             f"{rel} changed after the claimed close.", "Re-run the coordinator on the current ledger.")
        if status == "CLOSED":
            if not doc.get("closed_at"):
                self.add("P1", "RUN_STATE_INVALID", "state/RUN.json", "Closed run has no closed_at.", "Re-close via the coordinator.")
            if str(doc.get("closure_basis") or "") != "EXECUTION_EVIDENCE":
                self.add("P1", "RUN_CLOSURE_BASIS", "state/RUN.json",
                         "CLOSED without closure_basis=EXECUTION_EVIDENCE.",
                         "Close through the evidence-bound coordinator path; a package claim is CLOSED_CLAIMED.")
            evidence = doc.get("evidence") if isinstance(doc.get("evidence"), dict) else {}
            for rel, key in (("EXECUTION/TASKS.json", "tasks_sha256"),
                             ("EXECUTION/ACCEPTANCE.json", "acceptance_sha256"),
                             ("EXECUTION/EVIDENCE_INDEX.json", "evidence_index_sha256"),
                             ("EXECUTION/REVIEW_RECEIPTS.json", "review_receipts_sha256"),
                             ("EXECUTION/COVERAGE.json", "coverage_sha256"),
                             ("EXECUTION/STARTS.json", "starts_sha256"),
                             ("state/STATE.json", "state_sha256"),
                             ("ONEPACK_PLAN.json", "plan_sha256"),
                             ("construction/effective-plan.json", "effective_plan_sha256"),
                             ("EXECUTION/RUNTIME_CONTRACT.json", "runtime_contract_sha256")):
                path = self.root / rel
                actual = ("sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()) if path.is_file() else ""
                if evidence.get(key) != actual:
                    self.add("P1", "RUN_EVIDENCE_DRIFT", "state/RUN.json",
                             f"{rel} changed after close.", "Do not edit closed evidence; reopen/re-run the coordinator.")
            if evidence.get("runtime_actual") != canonical_digest(candidate.get("runtime_actual") or {}):
                self.add("P1", "RUN_EVIDENCE_DRIFT", "state/RUN.json",
                         "runtime_actual evidence does not match the RUN candidate.",
                         "Do not edit closed evidence; reopen/re-run the coordinator.")
            close_gate = doc.get("close_gate") if isinstance(doc.get("close_gate"), dict) else {}
            receipt_rel = str(close_gate.get("path") or "")
            receipt_path = (self.root / receipt_rel).resolve() if receipt_rel else None
            receipt = None
            if not receipt_rel:
                self.add("P1", "RUN_CLOSE_GATE_MISSING", "state/RUN.json",
                         "CLOSED has no START close-gate receipt.", "Close through the evidence-bound coordinator path.")
            elif receipt_path is None or self.root.resolve() not in receipt_path.parents:
                self.add("P1", "RUN_CLOSE_GATE_MISSING", "state/RUN.json",
                         "Close-gate receipt escapes the package.", "Re-close via the coordinator.")
            elif not receipt_path.is_file():
                self.add("P1", "RUN_CLOSE_GATE_MISSING", "state/RUN.json",
                         "Close-gate receipt is missing.", "Re-close via the coordinator.")
            else:
                receipt = load(receipt_path, {})
                if not isinstance(receipt, dict):
                    receipt = None
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                             "Close-gate receipt is not an object.", "Re-close via the coordinator.")
            if isinstance(receipt, dict):
                body = {k: v for k, v in receipt.items() if k != "receipt_digest"}
                if canonical_digest(body) != str(receipt.get("receipt_digest")):
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                             "Close-gate receipt digest does not match its content.", "Re-close via the coordinator.")
                if str(close_gate.get("digest")) != str(receipt.get("receipt_digest")):
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                             "RUN.close_gate.digest does not match the receipt.", "Re-close via the coordinator.")
                if receipt_path is not None and receipt_path.is_file():
                    actual_file = "sha256:" + hashlib.sha256(receipt_path.read_bytes()).hexdigest()
                    if close_gate.get("file_sha256") and str(close_gate.get("file_sha256")) != actual_file:
                        self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                                 "RUN.close_gate.file_sha256 does not match the receipt file.", "Re-close via the coordinator.")
                if str(receipt.get("run_id")) != str(doc.get("run_id")):
                    self.add("P1", "RUN_CLOSE_GATE_STALE", receipt_rel,
                             "Close-gate receipt belongs to another RUN.", "Re-close via the coordinator.")
                if (str(receipt.get("kind")) != "START_CLOSE_GATE"
                        or str(receipt.get("start_id")) != str(doc.get("start_id"))):
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                             "Close-gate receipt is not this RUN's START close gate.", "Re-close via the coordinator.")
                if (str(receipt.get("candidate_digest")) != str(candidate.get("digest"))
                        or str(receipt.get("commit_sha")) != str((doc.get("commit") or {}).get("sha"))
                        or str(receipt.get("commit_tree")) != str((doc.get("commit") or {}).get("tree"))):
                    self.add("P1", "RUN_CLOSE_GATE_STALE", receipt_rel,
                             "Close-gate receipt candidate/commit differs from the RUN.", "Re-close via the coordinator.")
                result = receipt.get("gate_result") if isinstance(receipt.get("gate_result"), dict) else {}
                if str(result.get("result")) not in {"PASS", "READY_TO_CLOSE"}:
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                             f"Close gate result={result.get('result')!r}.", "Re-run the evidence gate.")
                task_results = receipt.get("task_gate_results") if isinstance(receipt.get("task_gate_results"), dict) else {}
                plan_ids = {str(t.get("task_id")) for t in plan_members} if plan_start else set()
                if plan_ids and set(task_results) != plan_ids:
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                             f"Close gate Task set {sorted(task_results)} != plan {sorted(plan_ids)}.",
                             "Re-close through the coordinator.")
                if plan_ids and not isinstance(receipt.get("plan_task_ids"), list):
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                             "Close-gate receipt lacks plan_task_ids.", "Re-close through the coordinator.")
                if not receipt.get("plan_digest"):
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                             "Close-gate receipt lacks plan_digest.", "Re-close through the coordinator.")
                receipt_plan_ids = receipt.get("plan_task_ids")
                if receipt_plan_ids is not None and plan_ids and set(map(str, receipt_plan_ids)) != plan_ids:
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                             "Close-gate receipt plan_task_ids differ from the plan.",
                             "Re-close through the coordinator.")
                if receipt.get("plan_digest") and str(receipt.get("plan_digest")) != str(doc.get("plan_digest")):
                    self.add("P1", "RUN_CLOSE_GATE_STALE", receipt_rel,
                             "Close-gate receipt plan_digest differs from the RUN.", "Re-close through the coordinator.")
                if receipt.get("baseline_claims") != (doc.get("baseline_claims") or {}):
                    self.add("P1", "RUN_BASELINE_CLAIMS_INVALID", receipt_rel,
                             "Close-gate baseline_claims differ from the RUN.",
                             "Re-close through the coordinator.")
                close_digests = receipt.get("close_digests") if isinstance(receipt.get("close_digests"), dict) else {}
                adm_path = str(close_digests.get("admission_path") or "")
                adm_digest = str(close_digests.get("admission_digest") or "")
                if adm_path:
                    adm_data = load(self.root / adm_path, None)
                    adm_body = ({k: v for k, v in adm_data.items() if k != "digest"}
                                if isinstance(adm_data, dict) else {})
                    if (not isinstance(adm_data, dict)
                            or canonical_digest(adm_body) != adm_digest
                            or str(adm_data.get("run_id")) != str(doc.get("run_id"))
                            or adm_path != str(doc.get("admission_path") or "")
                            or adm_digest != str(doc.get("admission_digest") or "")):
                        self.add("P1", "RUN_ADMISSION_INVALID", receipt_rel,
                                 "Close-gate admission record differs from the RUN.",
                                 "Re-close through the coordinator.")
                for task_id, task_result in task_results.items():
                    if not isinstance(task_result, dict) or str(task_result.get("result")) != "PASS":
                        self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                                 f"Close gate Task {task_id} result is not PASS.", "Re-close through the coordinator.")
                close_digests = receipt.get("close_digests") if isinstance(receipt.get("close_digests"), dict) else {}
                missing_close = [r for r in ("ONEPACK_PLAN.json", "EXECUTION/RUNTIME_CONTRACT.json",
                                             "effective_plan_content_digest", "effective_plan_digest")
                                 if r not in close_digests]
                if missing_close:
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                             f"Close-gate receipt lacks close digests {missing_close}.", "Re-close through the coordinator.")
                for file_rel in ("ONEPACK_PLAN.json", "EXECUTION/RUNTIME_CONTRACT.json"):
                    actual = file_digest(self.root / file_rel)
                    if close_digests.get(file_rel) != actual:
                        self.add("P1", "RUN_EVIDENCE_DRIFT", file_rel,
                                 "Plan/runtime input changed after the START gate was recorded.", "Re-close through the coordinator.")
                effective_now = load(self.root / "construction/effective-plan.json", {}) or {}
                if (close_digests.get("effective_plan_content_digest")
                        and str(effective_now.get("content_digest") or "")
                        != str(close_digests.get("effective_plan_content_digest"))):
                    self.add("P1", "RUN_EVIDENCE_DRIFT", "construction/effective-plan.json",
                             "Effective plan content changed after the START gate was recorded.", "Re-close through the coordinator.")
                if (close_digests.get("effective_plan_digest")
                        and str(doc.get("plan_digest") or "") != str(close_digests.get("effective_plan_digest"))):
                    self.add("P1", "RUN_CLOSE_GATE_STALE", receipt_rel,
                             "Close-gate receipt plan digest differs from the RUN.", "Re-close through the coordinator.")
                if (close_digests.get("runtime_actual")
                        and str(close_digests.get("runtime_actual"))
                        != canonical_digest(candidate.get("runtime_actual") or {})):
                    self.add("P1", "RUN_EVIDENCE_DRIFT", receipt_rel,
                             "Close-gate runtime_actual differs from the RUN.", "Re-close through the coordinator.")
                task_receipts = receipt.get("task_receipt_digests") if isinstance(receipt.get("task_receipt_digests"), dict) else {}
                if plan_ids and set(task_receipts) != plan_ids:
                    self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                             "Close-gate receipt Task receipts differ from the plan.", "Re-close through the coordinator.")
                for tid, row in task_receipts.items():
                    if not isinstance(row, dict) or not row.get("path") or not row.get("digest"):
                        self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                                 f"Close-gate Task receipt {tid} is incomplete.", "Re-close through the coordinator.")
                        continue
                    task_receipt_path = (self.root / str(row["path"])).resolve()
                    try:
                        task_receipt_path.relative_to(self.root.resolve())
                    except ValueError:
                        self.add("P1", "RUN_CLOSE_GATE_INVALID", receipt_rel,
                                 f"Close-gate Task receipt {tid} escapes the package.", "Re-close through the coordinator.")
                        continue
                    task_receipt_data = load(task_receipt_path, None)
                    if not isinstance(task_receipt_data, dict) or str(task_receipt_data.get("receipt_digest")) != str(row["digest"]):
                        self.add("P1", "RUN_TASK_RECEIPT_STALE", str(row["path"]),
                                 "Task receipt changed after the START gate was recorded.", "Re-close through the coordinator.")
                    elif row.get("file_sha256") and file_digest(task_receipt_path) != str(row["file_sha256"]):
                        self.add("P1", "RUN_TASK_RECEIPT_STALE", str(row["path"]),
                                 "Task receipt file changed after the START gate was recorded.", "Re-close through the coordinator.")
                integration = receipt.get("integration_evidence") if isinstance(receipt.get("integration_evidence"), dict) else {}
                ev_id = str(integration.get("evidence_id") or "")
                ev_record = None
                ev_doc = load(self.root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
                if ev_id:
                    ev_record = next((r for r in (ev_doc.get("records") or [])
                                      if isinstance(r, dict) and str(r.get("evidence_id")) == ev_id), None)
                if not ev_record or canonical_digest(ev_record) != str(integration.get("digest")):
                    self.add("P1", "RUN_EVIDENCE_DRIFT", "EXECUTION/EVIDENCE_INDEX.json",
                             "Integration evidence changed after the START gate was recorded.", "Re-close through the coordinator.")
            member = [t for t in (load(self.root / "EXECUTION/TASKS.json", {}) or {}).get("tasks", [])
                      if isinstance(t, dict) and str(t.get("start_id")) == str(doc.get("start_id"))]
            if not member:
                self.add("P1", "RUN_EVIDENCE_DRIFT", "EXECUTION/TASKS.json",
                         "Closed RUN has no member Tasks.", "Restore the Task ledger.")
            run_receipts = doc.get("task_receipts") if isinstance(doc.get("task_receipts"), dict) else {}
            for task in member:
                tid = str(task.get("task_id"))
                holder = task.get("done_receipt")
                rel = str(holder.get("path") or "") if isinstance(holder, dict) else ""
                row = run_receipts.get(tid) if isinstance(run_receipts.get(tid), dict) else {}
                if not rel or not row:
                    self.add("P1", "RUN_TASK_RECEIPT_MISSING", f"Task {tid}",
                             "Closed RUN has a Task without a DONE gate receipt.",
                             "Run `onepack run task-done --task <id>` before close.")
                    continue
                receipt_task = (self.root / rel).resolve()
                try:
                    receipt_task.relative_to(self.root.resolve())
                except ValueError:
                    self.add("P1", "RUN_TASK_RECEIPT_INVALID", rel,
                             "Task DONE gate receipt escapes the package.", "Re-run task-done.")
                    continue
                if not receipt_task.is_file():
                    self.add("P1", "RUN_TASK_RECEIPT_MISSING", rel,
                             "Task DONE gate receipt is missing.", "Re-run task-done.")
                    continue
                data = load(receipt_task, {})
                if not isinstance(data, dict):
                    self.add("P1", "RUN_TASK_RECEIPT_INVALID", rel,
                             "Task DONE gate receipt is not an object.", "Re-run task-done.")
                    continue
                body = {k: v for k, v in data.items() if k != "receipt_digest"}
                if canonical_digest(body) != str(data.get("receipt_digest")) or str(row.get("digest")) != str(data.get("receipt_digest")):
                    self.add("P1", "RUN_TASK_RECEIPT_INVALID", rel,
                             "Task DONE gate receipt digest does not match.", "Re-run task-done.")
                record_digest = canonical_digest({k: v for k, v in task.items() if k != "done_receipt"})
                if (str(data.get("task_id")) != tid
                        or str(data.get("run_id")) != str(doc.get("run_id"))
                        or str(data.get("candidate_digest")) != str(candidate.get("digest"))
                        or str(data.get("commit_sha")) != str((doc.get("commit") or {}).get("sha"))
                        or str(data.get("commit_tree")) != str((doc.get("commit") or {}).get("tree"))
                        or str(data.get("task_record_digest")) != record_digest):
                    self.add("P1", "RUN_TASK_RECEIPT_STALE", rel,
                             "Task DONE gate receipt belongs to another RUN/candidate.", "Re-run task-done.")
                gate_result = data.get("gate_result") if isinstance(data.get("gate_result"), dict) else {}
                if str(gate_result.get("result")) != "PASS":
                    self.add("P1", "RUN_TASK_RECEIPT_INVALID", rel,
                             f"Task DONE gate result={gate_result.get('result')!r}.", "Re-run task-done.")
                plan_task = next((p for p in plan_members
                                  if str(p.get("task_id")) == tid), None)
                expected_binding = self._task_evidence_binding(task, plan_task)
                if data.get("task_evidence_digests") != expected_binding:
                    self.add("P1", "RUN_TASK_RECEIPT_STALE", rel,
                             "Task evidence changed after the DONE receipt was recorded.", "Re-run task-done.")
            starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
            start = next((s for s in (starts_doc.get("starts") or [])
                          if isinstance(s, dict) and str(s.get("start_id")) == str(doc.get("start_id"))), None)
            if isinstance(start, dict):
                if str(start.get("start_status") or start.get("status") or "").upper() != "CLOSED_DONE":
                    self.add("P1", "RUN_START_NOT_CLOSED", "EXECUTION/STARTS.json",
                             "CLOSED RUN's START is not CLOSED_DONE.", "Close through the coordinator.")
                if str(start.get("start_commit_sha") or "") != str((doc.get("commit") or {}).get("sha")):
                    self.add("P1", "RUN_START_BINDING", "EXECUTION/STARTS.json",
                             "START commit differs from the RUN commit.", "Close through the coordinator.")
                if str(start.get("integrated_tree") or "") != str(candidate.get("digest")):
                    self.add("P1", "RUN_START_BINDING", "EXECUTION/STARTS.json",
                             "START integrated_tree differs from the RUN candidate.", "Close through the coordinator.")
        self.checked.append("run-state")

    # ---------- execution coordinator ----------

    def _now(self):
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _git(self, *args):
        proc = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)}: {(proc.stderr or proc.stdout).strip()[:300]}")
        return proc.stdout

    def _git_bytes(self, *args) -> bytes:
        proc = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True)
        if proc.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)}: {(proc.stderr or proc.stdout).decode('utf-8', 'replace').strip()[:300]}")
        return proc.stdout

    def runtime_actual(self) -> dict:
        runtime_doc = load(self.root / "EXECUTION/RUNTIME_CONTRACT.json", {})
        names = (runtime_doc.get("files") if isinstance(runtime_doc, dict)
                 and isinstance(runtime_doc.get("files"), dict) else {})
        actual = {}
        for name in names:
            candidates = [self.root / "scripts" / str(name), self.root / "checks" / str(name)]
            present = next((p for p in candidates if p.is_file()), None)
            if present is not None:
                actual[str(name)] = "sha256:" + hashlib.sha256(present.read_bytes()).hexdigest()
        return actual

    def _root_rel(self, git_path: str) -> str:
        prefix = self._git("rev-parse", "--show-prefix").strip()
        return git_path[len(prefix):] if prefix and git_path.startswith(prefix) else git_path

    def _manifest_changed_paths(self, rows: list[dict]) -> set[str]:
        paths: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            path = str(row.get("path") or "")
            if path:
                paths.add(path)
            if (row.get("old_git_path")
                    and str(row.get("status") or "")[:1].upper() == "R"):
                paths.add(self._root_rel(str(row.get("old_git_path"))))
        return paths

    @staticmethod
    def _file_mode(path: Path) -> str:
        if path.is_symlink():
            return "120000"
        if path.is_dir():
            return "040000"
        if path.is_file():
            try:
                return "100755" if (path.stat().st_mode & 0o111) else "100644"
            except OSError:
                return "100644"
        return ""

    def candidate_manifest(self) -> dict:
        """Content identity for the worktree + build inputs + runtime."""
        if not (self.root / ".git").exists():
            try:
                self._git("rev-parse", "--show-toplevel")
            except Exception as exc:
                raise RuntimeError(f"RUN_GIT_REQUIRED: {exc}")
        head = self._git("rev-parse", "HEAD").strip()
        tree = self._git("rev-parse", "HEAD^{tree}").strip()
        status = self._git("status", "--porcelain=v1", "-z", "--untracked-files=all")
        prefix = self._git("rev-parse", "--show-prefix").strip()
        parts = status.split("\0")
        rows = []
        i = 0
        mutable = ("state/", "EXECUTION/", "evidence/", "MANIFEST.sha256", "HANDOFF",
                   "PACKAGE_STATUS.json", "STARTS.md", "START_HERE.md",
                   "PACKAGE_INDEX.md", "DOCUMENT_GRAPH.json",
                   "CURRENT_SPEC/PRD_INDEX.md", "CURRENT_SPEC/TECH_DESIGN_INDEX.md")
        while i < len(parts):
            item = parts[i]
            if not item:
                i += 1
                continue
            code, git_path = item[:2], item[3:]
            old_git = ""
            if code[:1] in {"R", "C"} and i + 1 < len(parts):
                old_git = parts[i + 1]
                i += 1
            i += 1
            root_path = git_path[len(prefix):] if prefix and git_path.startswith(prefix) else git_path
            if prefix and not git_path.startswith(prefix):
                continue
            if root_path.startswith(mutable):
                continue
            if ("__pycache__" in root_path.split("/") or ".pytest_cache" in root_path.split("/")
                    or root_path.endswith((".pyc", ".pyo"))):
                continue
            full = self.root / root_path
            if full.is_symlink():
                digest = "link:" + os.readlink(full)
            elif full.is_file():
                digest = "sha256:" + hashlib.sha256(full.read_bytes()).hexdigest()
            elif full.exists():
                digest = "DIR"
            else:
                digest = "DELETED"
            row = {"path": root_path, "status": code, "digest": digest,
                   "mode": self._file_mode(full), "git_path": git_path}
            if old_git:
                row["old_git_path"] = old_git
            rows.append(row)
        rows.sort(key=lambda r: r["path"])
        inputs = {}
        for rel in ("ONEPACK_PLAN.json", "construction/effective-plan.json",
                    "MODEL/COGNITION.json", "EXECUTION/COGNITION_CONTRACT.json"):
            path = self.root / rel
            if path.is_file():
                inputs[rel] = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
        runtime_doc = load(self.root / "EXECUTION/RUNTIME_CONTRACT.json", {})
        runtime = {}
        if isinstance(runtime_doc, dict) and isinstance(runtime_doc.get("files"), dict):
            runtime = {str(k): str(v) for k, v in runtime_doc["files"].items()}
        runtime_actual = self.runtime_actual()
        payload = {"head": head, "tree": tree, "worktree": rows,
                   "build_inputs": inputs, "runtime": runtime,
                   "runtime_actual": runtime_actual}
        digest = "sha256:" + hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return {"digest": digest, **payload}

    @staticmethod
    def _manifest_digest(manifest: dict) -> str:
        payload = {k: (manifest or {}).get(k) for k in
                   ("head", "tree", "worktree", "build_inputs", "runtime", "runtime_actual")}
        return "sha256:" + hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    @staticmethod
    def candidate_content_diff(left: dict, right: dict) -> list[str]:
        """Explain which content identity fields differ between two manifests."""
        left = left if isinstance(left, dict) else {}
        right = right if isinstance(right, dict) else {}
        out: list[str] = []
        for key in ("head", "tree", "build_inputs", "runtime", "runtime_actual"):
            if left.get(key) != right.get(key):
                out.append(key)
        left_rows = {str(r.get("path") or ""): r for r in (left.get("worktree") or [])
                     if isinstance(r, dict)}
        right_rows = {str(r.get("path") or ""): r for r in (right.get("worktree") or [])
                      if isinstance(r, dict)}
        for path in sorted(set(left_rows) | set(right_rows)):
            a, b = left_rows.get(path) or {}, right_rows.get(path) or {}
            if (a.get("digest"), a.get("mode"), a.get("old_git_path")) != (
                    b.get("digest"), b.get("mode"), b.get("old_git_path")):
                out.append(path)
        return out[:8]

    @staticmethod
    def candidate_content_digest(manifest: dict) -> str:
        """Content identity ignoring incidental Git index/status transitions."""
        manifest = manifest if isinstance(manifest, dict) else {}
        rows = [{"path": str(r.get("path") or ""), "digest": str(r.get("digest") or ""),
                 "mode": str(r.get("mode") or ""),
                 "old_git_path": str(r.get("old_git_path") or "")}
                for r in (manifest.get("worktree") or []) if isinstance(r, dict)]
        rows.sort(key=lambda r: r["path"])
        payload = {"head": manifest.get("head"), "tree": manifest.get("tree"),
                   "worktree": rows, "build_inputs": manifest.get("build_inputs"),
                   "runtime": manifest.get("runtime"), "runtime_actual": manifest.get("runtime_actual")}
        return "sha256:" + hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    def run_path(self):
        return self.root / "state/RUN.json"

    def load_run(self):
        doc = load(self.run_path(), {})
        return doc if isinstance(doc, dict) else {}

    def save_run(self, doc: dict):
        path = self.run_path()
        doc["revision"] = _int(doc.get("revision"), 0) + 1
        doc["updated_at"] = self._now()
        atomic_text(path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n")

    def authorization_problem(self, sid: str, plan_digest: str) -> str | None:
        auth = load(self.root / "EXECUTION/AUTHORIZATION.json", {})
        if not isinstance(auth, dict):
            return "AUTHORIZATION_MISSING"
        scope = auth.get("scope") if isinstance(auth.get("scope"), dict) else {}
        starts = scope.get("starts")
        if not isinstance(starts, list):
            return "AUTHORIZATION_SCOPE_INVALID"
        required = ("authorization_id", "granted_by", "budget", "terminal", "package_digest", "plan_digest")
        missing = [k for k in required if not auth.get(k)]
        if auth.get("revoked_at") or auth.get("revoked") is True:
            return "AUTHORIZATION_REVOKED"
        status = str(auth.get("status") or "").upper()
        if status in {"REVOKED", "EXPIRED", "DENIED"}:
            return "AUTHORIZATION_REVOKED"
        if status != "GRANTED":
            return "AUTHORIZATION_NOT_GRANTED"
        expiry = auth.get("expires_at") or auth.get("expires") or auth.get("valid_until")
        if expiry:
            try:
                deadline = datetime.fromisoformat(str(expiry).replace("Z", "+00:00"))
                if deadline.tzinfo is None:
                    deadline = deadline.replace(tzinfo=timezone.utc)
                if deadline < datetime.now(timezone.utc):
                    return "AUTHORIZATION_EXPIRED"
            except Exception:
                return "AUTHORIZATION_EXPIRY_INVALID"
        if sid not in [str(x) for x in starts]:
            return "AUTHORIZATION_SCOPE"
        if missing:
            return "AUTHORIZATION_INVALID"
        if str(auth.get("plan_digest")) != plan_digest or str(auth.get("package_digest")) != plan_digest:
            return "AUTHORIZATION_STALE"
        return None

    def chain_action_problem(self, sid: str, action: str, from_chain: bool = False,
                             allow_paused: bool = False) -> str | None:
        state = self.load_chain_state()
        plan_path = self.root / "construction/CHAIN_PLAN.json"
        plan_doc = load(plan_path, {}) or {}
        plan_approved = (plan_path.is_file() and isinstance(plan_doc, dict)
                         and str(plan_doc.get("status") or "").upper() == "APPROVED")
        if not isinstance(state, dict) or not state:
            if plan_approved and not from_chain:
                return "CHAIN_STATE_MISSING"
            return None
        status = str(state.get("status") or "").upper()
        task_actions = {"task-begin", "task-freeze", "task-review", "task-commit", "task-done"}
        guarded = {"begin", "freeze", "review", "commit", "close", "dispatch",
                   "evidence", "stage-review"} | task_actions
        if status not in {"RUNNING", "PAUSED", "STOPPED", "COMPLETE"}:
            return f"CHAIN_STATE_INVALID: status={status or 'EMPTY'}"
        if status == "COMPLETE" and action in guarded:
            return "CHAIN_COMPLETE"
        if plan_approved:
            actual_digest = "sha256:" + hashlib.sha256(plan_path.read_bytes()).hexdigest()
            recorded_digest = str(state.get("chain_plan_digest") or "")
            if not recorded_digest:
                return "CHAIN_STATE_INVALID: chain_plan_digest"
            if recorded_digest != actual_digest:
                return "CHAIN_PLAN_CHANGED"
        if status == "PAUSED" and action in guarded:
            if not allow_paused:
                return "CHAIN_PAUSED"
        if status == "STOPPED" and action in guarded | {"rework"}:
            return "CHAIN_STOPPED"
        if status == "RUNNING" and action in guarded:
            _validated, errors = self.validate_chain_plan()
            if errors:
                first = str(errors[0])
                if "DEADLINE" in first:
                    return "CHAIN_DEADLINE"
                if "BUDGET" in first:
                    return "CHAIN_BUDGET_EXCEEDED"
                if "NOT_APPROVED" in first or "APPROVER" in first or "APPROVED_AT" in first:
                    return "CHAIN_PLAN_NOT_APPROVED"
                return f"CHAIN_PLAN_INVALID: {first}"
            completed = state.get("completed")
            if not isinstance(completed, list):
                return "CHAIN_STATE_INVALID"
            starts = plan_doc.get("starts") if isinstance(plan_doc.get("starts"), list) else []
            if any(str(x) not in {str(y) for y in starts} for x in completed):
                return "CHAIN_STATE_INVALID"
            receipts = self.root / "EXECUTION/CHAIN_RUNS"
            for sid_done in completed:
                if not (receipts / f"{sid_done}.json").is_file():
                    return "CHAIN_STATE_TAMPERED"
            if len(completed) >= _int((plan_doc.get("budget") or {}).get("max_starts"), 0):
                return "CHAIN_BUDGET_EXCEEDED"
        if status == "RUNNING" and not from_chain:
            current = str(state.get("current") or "")
            if current and current != sid:
                return f"CHAIN_CURRENT_MISMATCH: {current}"
        return None

    def _gate_validation_errors(self, record: dict, gate: dict) -> list[str]:
        """Judge captured artifacts before a gate is marked PASS.

        ``evidence run`` used to record PASS on the command's exit code and
        update the Acceptance ledger before the full gate could see a wrong
        page, adapter, engine or missing artifact.
        """
        errors: list[str] = []
        # Capture-time validation checks semantic artifacts in depth. The full
        # required-artifact set (junit/trace/contract_report) is enforced by
        # verify and export, where a zero-artifact PASS is a gate failure.
        semantic_required = {"business_oracle", "readback", "db_snapshot",
                             "axe_report", "keyboard_trace", "request_response"}
        required = [str(x) for x in (gate.get("required_artifacts") or [])
                    if str(x) in semantic_required]
        if gate.get("db_assertions") and "db_snapshot" not in required:
            required.append("db_snapshot")
        rows = [row for row in (record.get("artifacts") or []) if isinstance(row, dict)]
        by_name: dict[str, dict] = {}
        for row in rows:
            src = str(row.get("source_path") or row.get("path") or "")
            by_name[Path(src).name] = row
            by_name.setdefault(Path(src).stem, row)
        for name in required:
            row = by_name.get(name)
            if not row:
                row = next((r for src, r in by_name.items()
                            if _artifact_name_matches(name, src)), None)
            if not row:
                errors.append(f"evidence is missing required artifact {name!r}")
                continue
            rel = str(row.get("path") or row.get("source_path") or "")
            declared = str(row.get("sha256") or "")
            path = (self.root / rel).resolve()
            try:
                path.relative_to(self.root.resolve())
            except ValueError:
                errors.append(f"artifact {name!r} escapes the package")
                continue
            if not path.is_file():
                errors.append(f"artifact {name!r} file is missing: {rel}")
                continue
            if declared and declared != "sha256:" + hashlib.sha256(
                    path.read_bytes()).hexdigest():
                errors.append(f"artifact {name!r} hash does not match the captured file")
        context = {
            "command": gate.get("command") or record.get("command") or "",
            "started_at": record.get("started_at"),
            "finished_at": record.get("finished_at"),
            "candidate_tree": record.get("candidate_tree") or record.get("source_tree"),
            "case_id": str(record.get("case_id") or ""),
            "page_id": gate.get("page_id"),
            "url": gate.get("axe_url") or gate.get("page_url") or gate.get("route"),
            "state": gate.get("axe_state"),
            "state_selector": gate.get("axe_state_selector"),
            "state_probe": gate.get("axe_state_probe"),
            "db_assertions": gate.get("db_assertions") or [],
            "viewport": gate.get("viewport"),
            "viewport_px": gate.get("viewport_px"),
            "tags": gate.get("axe_tags") or [],
            "engine": gate.get("axe_engine"),
            "engine_version": gate.get("axe_engine_version"),
            "engine_sha256": gate.get("axe_engine_sha256"),
            "equivalent_scope": gate.get("axe_equivalent_scope"),
            "adapter": gate.get("axe_adapter"),
            "focus_return": gate.get("keyboard_return") or gate.get("focus_return"),
        }
        semantic = {"business_oracle", "readback", "db_snapshot", "axe_report",
                    "keyboard_trace", "request_response"}
        seen = set()
        for name, row in by_name.items():
            rel = str(row.get("path") or row.get("source_path") or "")
            if not rel or rel in seen:
                continue
            seen.add(rel)
            stem = Path(rel).stem
            if name not in semantic and stem not in semantic:
                continue
            for problem in artifact_check.validate_artifact(
                    self.root, rel, str(gate.get("command") or ""), strict=True,
                    expected=gate.get("expected"), context=context):
                errors.append(f"{name}: {problem}")
        blockers = [e for e in errors if "unresolved violations" in e]
        errors = [e for e in errors if "unresolved violations" not in e]
        return errors, blockers

    def _reset_claimed_acceptance(self, plan_ids) -> None:
        ids = {str(x) for x in (plan_ids or [])}
        path = self.root / "EXECUTION/ACCEPTANCE.json"
        acc = load(path, {}) or {}
        if not isinstance(acc, dict):
            return
        changed = False
        for gate in acc.get("gates") or acc.get("acceptance") or []:
            if not isinstance(gate, dict):
                continue
            members = {str(x) for x in (gate.get("task_ids") or [])}
            if gate.get("task_id"):
                members.add(str(gate.get("task_id")))
            if members and not (members & ids):
                continue
            if str(gate.get("status") or "").upper() in {"PASS", "PASSED", "COMPLETED", "DONE"}:
                gate["status"] = "NOT_RUN"
                gate.pop("evidence_id", None)
                changed = True
        if changed:
            atomic_text(path, json.dumps(acc, ensure_ascii=False, indent=2) + "\n")

    def _apply_evidence_to_gate(self, record: dict) -> None:
        if str(record.get("result") or "").upper() != "PASS":
            return
        case_id = str(record.get("case_id") or "")
        task_id = str(record.get("task_id") or "")
        eid = str(record.get("evidence_id") or "")
        acc_path = self.root / "EXECUTION/ACCEPTANCE.json"
        acc = load(acc_path, {}) or {}
        if isinstance(acc, dict):
            changed = False
            for gate in acc.get("gates") or acc.get("acceptance") or []:
                if not isinstance(gate, dict):
                    continue
                if str(gate.get("gate_id") or gate.get("acceptance_id")) != case_id:
                    continue
                gate["status"] = "PASS"
                gate["evidence_id"] = eid
                if task_id:
                    gate["task_ids"] = list(dict.fromkeys(
                        [str(x) for x in (gate.get("task_ids") or [])] + [task_id]))
                changed = True
            if changed:
                atomic_text(acc_path, json.dumps(acc, ensure_ascii=False, indent=2) + "\n")
        cov_path = self.root / "EXECUTION/COVERAGE.json"
        cov = load(cov_path, {}) or {}
        if isinstance(cov, dict):
            changed = False
            for row in cov.get("requirements") or []:
                if not isinstance(row, dict) or str(row.get("task_id")) != task_id:
                    continue
                cases = {str(x) for x in (row.get("case_ids") or [])}
                if not cases:
                    # A row without a case cannot be proven by unrelated evidence.
                    continue
                if case_id and case_id not in cases:
                    continue
                row["coverage"] = "COVERED"
                row["evidence_id"] = eid
                changed = True
            if changed:
                atomic_text(cov_path, json.dumps(cov, ensure_ascii=False, indent=2) + "\n")

    def _tdd_key(self, case_id: str, behavior_id: str = "") -> str:
        safe_case = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(case_id or "case"))
        if behavior_id:
            safe_behavior = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(behavior_id))
            return f"{safe_case}--{safe_behavior}"
        return safe_case

    def _tdd_state_path(self, task_id: str, case_id: str, behavior_id: str = "") -> Path:
        safe_task = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(task_id))
        return self.root / "state/TDD" / safe_task / f"{self._tdd_key(case_id, behavior_id)}.json"

    def _load_tdd_state(self, task_id: str, case_id: str, behavior_id: str = "") -> dict:
        path = self._tdd_state_path(task_id, case_id, behavior_id)
        if not path.is_file() and behavior_id:
            path = self._tdd_state_path(task_id, case_id)
        doc = load(path, {}) or {}
        return doc if isinstance(doc, dict) else {}

    def _save_tdd_state(self, task_id: str, case_id: str, doc: dict,
                        behavior_id: str = "") -> None:
        path = self._tdd_state_path(task_id, case_id, behavior_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_text(path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n")

    def _tdd_log(self, task_id: str, case_id: str, phase: str, captured: dict,
                 behavior_id: str = "") -> str:
        safe = self._tdd_key(case_id, behavior_id)
        rel = f"evidence/{task_id}/tdd/{safe}-{phase}.log"
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        text = (f"phase: {phase}\ncommand: {captured.get('command')}\n"
                f"exit_code: {captured.get('exit_code')}\n"
                f"started_at: {captured.get('started_at')}\nfinished_at: {captured.get('finished_at')}\n"
                f"--- stdout ---\n{captured.get('raw_stdout') or ''}\n"
                f"--- stderr ---\n{captured.get('raw_stderr') or ''}\n")
        atomic_text(path, text)
        return rel

    def _tdd_red_path(self, task_id: str, case_id: str, behavior_id: str = "") -> Path:
        safe_task = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(task_id))
        return self.root / "EXECUTION/TDD_RED" / f"{safe_task}-{self._tdd_key(case_id, behavior_id)}.json"

    def _load_tdd_red(self, task_id: str, case_id: str, behavior_id: str = "") -> dict:
        path = self._tdd_red_path(task_id, case_id, behavior_id)
        if not path.is_file() and behavior_id:
            path = self._tdd_red_path(task_id, case_id)
        doc = load(path, {}) or {}
        return doc if isinstance(doc, dict) else {}

    def run_tdd_phase(self, task_id: str, case_id: str, command: str, phase: str,
                      test_files: list[str], artifacts: list[str], candidate: str,
                      timeout: int, refactor_reason: str = "", write: bool = False,
                      test_node: str = "", junit: str = "", assertion: str = "",
                      behavior_id: str = "", baseline_reason: str = ""):
        """Capture a real RED/GREEN/REFACTOR/BASELINE chain for one Task acceptance case.

        RED must fail behaviorally before the implementation is written and
        before the Task is frozen; GREEN must pass on the frozen candidate with
        the exact same test bytes; REFACTOR, when present, must keep them green
        on that same candidate. The resulting record is the Task's TDD proof and
        also serves as the acceptance evidence for the case it ran.
        """
        task_id = str(task_id or "")
        case_id = str(case_id or "")
        phase = str(phase or "").strip().lower()
        if phase not in {"red", "green", "refactor", "baseline"}:
            return None, ["TDD_PHASE_INVALID: use red|green|refactor|baseline"]
        plan_task, _scopes, _sid = self._task_scope(task_id)
        policy = str((plan_task or {}).get("tdd_case_policy") or "OFF").upper()
        per_case = policy in {"ENFORCE", "EXPLICIT"}
        test_node = str(test_node or "").strip()
        junit = str(junit or "").strip()
        assertion = str(assertion or "").strip()
        behaviors = [b for b in ((plan_task or {}).get("behaviors") or [])
                     if isinstance(b, dict)]
        behavior = None
        if behaviors:
            if behavior_id:
                behavior = next((b for b in behaviors
                                 if str(b.get("behavior_id")) == behavior_id), None)
                if behavior is None:
                    return None, [f"TDD_BEHAVIOR_UNKNOWN: {behavior_id}"]
                if case_id not in [str(x) for x in (behavior.get("covers") or [])]:
                    return None, [f"TDD_BEHAVIOR_CASE_MISMATCH: {behavior_id}:{case_id}"]
            else:
                candidates = [b for b in behaviors
                              if case_id in [str(x) for x in (b.get("covers") or [])]]
                if len(candidates) == 1:
                    behavior = candidates[0]
                    behavior_id = str(behavior.get("behavior_id") or "")
                elif len(candidates) > 1:
                    return None, [
                        f"TDD_BEHAVIOR_REQUIRED: {case_id} covers "
                        f"{[str(b.get('behavior_id')) for b in candidates]}; pass --behavior"]
            if behavior is not None:
                planned_node = str((behavior.get("test") or {}).get("node") or "").strip()
                if not test_node and planned_node:
                    test_node = planned_node
                elif planned_node and test_node and planned_node != test_node:
                    return None, [f"TDD_BEHAVIOR_NODE_MISMATCH: {behavior_id}:"
                                  f"{planned_node}!={test_node}"]
        if per_case:
            if case_id not in {str(x) for x in ((plan_task or {}).get("tdd_cases") or [])}:
                return None, [f"TDD_CASE_UNKNOWN: {case_id} is not in tdd_cases"]
            if not test_node or "::" not in test_node:
                return None, ["TDD_TEST_NODE_MISSING: per-case TDD needs file::nodeid"]
            node_file = test_node.split("::")[0].replace("\\", "/")
            if node_file not in {str(x).replace("\\", "/") for x in test_files}:
                return None, [f"TDD_TEST_FILE_NOT_DECLARED: {node_file}"]
            if test_node not in command:
                return None, [f"TDD_SELECTOR_NOT_EXACT: command must contain {test_node!r}"]
            if not junit:
                return None, ["TDD_JUNIT_MISSING: pass --junit"]
            if junit not in artifacts:
                artifacts = list(artifacts) + [junit]
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gates = [g for g in (acc.get("gates") or acc.get("acceptance") or []) if isinstance(g, dict)]
        gate = next((g for g in gates
                     if str(g.get("gate_id") or g.get("acceptance_id")) == case_id), None)
        if gate is None:
            return None, [f"CASE_NOT_FOUND: {case_id}"]
        gate_tasks = {str(x) for x in (gate.get("task_ids") or []) if str(x)}
        gate_task = str(gate.get("task_id") or "")
        if (gate_task and gate_task != task_id) or (gate_tasks and task_id not in gate_tasks):
            return None, [f"CASE_NOT_TASK: {case_id} does not belong to {task_id}"]
        if str(gate.get("layer") or "").upper() == "START_INTEGRATION":
            return None, [f"TDD_CASE_NOT_TASK_LAYER: {case_id} is a START integration gate"]
        expected = str(gate.get("command") or "").strip()
        command = str(command or expected).strip()
        if not command:
            return None, ["EVIDENCE_COMMAND_MISSING"]
        if expected and command != expected:
            return None, [f"EVIDENCE_COMMAND_MISMATCH: expected {expected!r}, got {command!r}"]
        try:
            bundle = host_evidence.test_bundle(
                self.root, test_files, [test_node] if per_case else None)
        except ValueError as exc:
            return None, [str(exc)]

        def junit_case(path: str):
            target = (self.root / path).resolve()
            root = Path(self.root).resolve()
            if root != target and root not in target.parents:
                return None, f"TDD_JUNIT_OUTSIDE_ROOT: {path}"
            if not target.is_file():
                return None, f"TDD_JUNIT_MISSING: {path}"
            rows = host_evidence.junit_results(target)
            matches = [row for row in rows if host_evidence.node_matches(test_node, row)]
            if len(matches) != 1:
                return None, f"TDD_JUNIT_NODE_AMBIGUOUS: {test_node} matched {len(matches)} testcases"
            artifact = next((a for a in (captured.get("artifacts") or [])
                             if str(a.get("path")) == path
                             or str(a.get("source_path")) == path), None)
            if not artifact:
                return None, f"TDD_JUNIT_NOT_ARTIFACT: {path}"
            if not artifact.get("exists"):
                return None, f"TDD_JUNIT_MISSING: {path}"
            if not (artifact.get("changed_by_run") or not artifact.get("preexisting")):
                return None, f"TDD_JUNIT_NOT_PRODUCED_BY_RUN: {path}"
            row = dict(matches[0])
            row["test_node"] = test_node
            row["path"] = path
            row["sha256"] = str(artifact.get("sha256") or "")
            return row, ""

        assertion_count = None
        if per_case:
            assertions = host_evidence.node_assertion_count(self.root, test_node)
            matrix_case = next((c for c in ((plan_task or {}).get("test_matrix") or [])
                                if str(c.get("case_id")) == case_id), {})
            if behavior is not None:
                floor = int(behavior.get("min_assertions") or 1)
            else:
                floor = int(matrix_case.get("min_assertions") or 1) if isinstance(matrix_case, dict) else 1
            if assertions is None:
                return None, [f"TDD_TEST_NODE_MISSING: {case_id}"]
            floor_problem = assertion_floor_problem(assertions, floor)
            if floor_problem:
                return None, [floor_problem]
            assertion_count = assertions
        _plan_task, scopes, _sid = self._task_scope(task_id)
        if not scopes:
            return None, ["TASK_SCOPE_MISSING"]
        if per_case:
            runner_problem = self._test_runner_problem(command)
            if runner_problem:
                return None, [runner_problem]
        runner = re.search(r"(?i)\b(pytest|py\.test|unittest|tox|nox|npm|pnpm|yarn|bun|jest|vitest|"
                           r"mocha|node\s+--test|go\s+test|cargo\s+test|dotnet\s+test|mvn|gradle)\b",
                           command)
        try:
            tokens = shlex.split(command)
        except ValueError:
            tokens = []
        if re.search(r"(^|\s)(sh|bash|zsh|python[0-9.]*|node|ruby|perl)\s+-c(\s|$)",
                     command):
            return None, ["TDD_COMMAND_INTERPRETER: interpreter -c cannot prove the named test ran"]
        for row in bundle["files"]:
            path = str(row.get("path") or "")
            if not self._under_scopes(path, scopes):
                return None, [f"TDD_TEST_OUT_OF_SCOPE: {path}"]
            basename = Path(path).name
            exact = any(token == path or token == f"./{path}"
                        or token == basename and "/" not in token and "#" not in token
                        for token in tokens)
            if not exact and not runner:
                return None, [f"TDD_COMMAND_NOT_TEST: {path} is not an argument to the command"]
        state = self._load_tdd_state(task_id, case_id, behavior_id)
        task_run = self.load_task_run(task_id)
        run_status = str((task_run or {}).get("status") or "")
        frozen = str(((task_run or {}).get("candidate") or {}).get("digest") or "")
        if phase == "red":
            if run_status != "ADMITTED":
                return None, [f"TDD_RED_REQUIRES_ADMITTED_TASK: {run_status or 'MISSING'}"]
            red_pre = self.candidate_manifest()
            diff_problem = self._tdd_diff_problem(task_run, "red", plan_task, test_files)
            if diff_problem:
                return None, [diff_problem]
            current = candidate or str(red_pre.get("digest") or "")
            captured = host_evidence.capture(self.root, task_id, case_id, command,
                                             list(artifacts), str(gate.get("oracle") or ""),
                                             current, timeout, raw=True)
            raw_out, raw_err = captured.pop("raw_stdout", ""), captured.pop("raw_stderr", "")
            if captured.get("timed_out") or str(captured.get("exit_code")) in {"0", "None"}:
                return None, ["TDD_RED_DID_NOT_FAIL"]
            output = (raw_out or "") + "\n" + (raw_err or "")
            if re.search(r"(no tests ran|Ran 0 tests|0 passed)", output, re.I):
                return None, ["TDD_RED_NO_TESTS"]
            red_post = self.candidate_manifest()
            if self.candidate_content_digest(red_pre) != self.candidate_content_digest(red_post):
                return None, ["TDD_CANDIDATE_CHANGED_DURING_RUN: RED changed the worktree"]
            captured.update({"baseline_manifest": task_run.get("baseline") or {},
                             "red_candidate": red_pre, "red_post": red_post})
            if per_case:
                jrow, jerr = junit_case(junit)
                if jerr:
                    return None, [jerr]
                rel_junit, sha_junit, bytes_junit = self._persist_tdd_junit(
                    task_id, case_id, "red", junit, behavior_id)
                jrow = dict(jrow)
                jrow["path"] = rel_junit
                jrow["sha256"] = sha_junit
                captured.update({"test_node": test_node,
                                 "test_file": test_node.split("::")[0],
                                 "junit": jrow,
                                 "junit_sha256": sha_junit,
                                 "artifacts": list(captured.get("artifacts") or []) + [{
                                     "path": rel_junit, "exists": True,
                                     "sha256": sha_junit, "bytes": bytes_junit}]})
                if jrow.get("status") != "failed":
                    return None, [f"TDD_RED_JUNIT_NOT_FAILED: {jrow.get('status')}"]
                failure_type = str(jrow.get("failure_type") or "")
                failure_message = str(jrow.get("message") or "")
                if failure_type == "NOT_IMPLEMENTED":
                    matrix_case = next((c for c in ((plan_task or {}).get("test_matrix") or [])
                                        if str(c.get("case_id")) == case_id), {})
                    if str((matrix_case or {}).get("kind") or "").upper() != "SCAFFOLD":
                        return None, ["TDD_RED_NOT_BEHAVIORAL: NOT_IMPLEMENTED is scaffold-only"]
            else:
                failure_type, failure_message = host_evidence.failure_of(captured)
                if failure_type == "MISSING_MODULE":
                    module = host_evidence.missing_module(captured)
                    first = module.split(".")[0].split("/")[0] if module else ""
                    local_roots = {str(path).strip("/").split("/")[0] for path in scopes if str(path).strip()}
                    local_roots |= {str(Path(row["path"]).parts[0]) for row in bundle["files"]
                                    if len(Path(row["path"]).parts) > 1}
                    local = (module.startswith(".") or bool(first and
                             (first in local_roots or (self.root / first).exists())))
                    if not local:
                        return None, [f"TDD_RED_MISSING_DEPENDENCY: {module or failure_message}"]
                    failure_type = "NOT_IMPLEMENTED"
            if per_case:
                output_problem = self._red_output_problem(captured, failure_type)
                if output_problem:
                    return None, [output_problem]
            if not failure_type:
                return None, ["TDD_RED_NOT_BEHAVIORAL: failure is not assertion/not-implemented/expected"]
            declared_assertion = assertion if per_case else failure_message
            captured.update({"assertion": declared_assertion, "test_data": bundle["digest"],
                             "test_code_sha256": bundle["digest"],
                             "assertion_count": assertion_count,
                             "failure_type": failure_type, "failure_message": failure_message})
            if write:
                log_rel = self._tdd_log(task_id, case_id, "red",
                                        dict(captured, raw_stdout=raw_out, raw_stderr=raw_err),
                                        behavior_id)
                captured["artifacts"] = host_evidence.artifact_rows(self.root, [log_rel])
                red_path = self._tdd_red_path(task_id, case_id, behavior_id)
                red_path.parent.mkdir(parents=True, exist_ok=True)
                atomic_text(red_path, json.dumps(captured, ensure_ascii=False, indent=2) + "\n")
                state = {"schema_version": "1.0", "task_id": task_id, "case_id": case_id,
                         "behavior_id": behavior_id, "command": command,
                         "test_files": [row["path"] for row in bundle["files"]],
                         "test_code_sha256": bundle["digest"], "red": captured,
                         "assertion_count": assertion_count,
                         "test_node": test_node if per_case else "",
                         "test_file": test_node.split("::")[0] if per_case else "",
                         "assertion": assertion if per_case else "",
                         "junit_sha256": (captured.get("junit") or {}).get("sha256") if per_case else "",
                         "red_digest": canonical_digest(captured)}
                self._save_tdd_state(task_id, case_id, state, behavior_id)
            return {"result": "RED_VERIFIED", "task_id": task_id, "case_id": case_id,
                    "behavior_id": behavior_id,
                    "failure_type": failure_type, "failure_message": failure_message,
                    "candidate_tree": current, "written": bool(write)}, []
        if phase == "baseline":
            if run_status != "ADMITTED":
                return None, [f"TDD_BASELINE_REQUIRES_ADMITTED_TASK: {run_status or 'MISSING'}"]
            diff_problem = self._tdd_diff_problem(task_run, "baseline", plan_task, test_files)
            if diff_problem:
                return None, [diff_problem]
            reason = str(baseline_reason or refactor_reason or "").strip()
            if not reason:
                return None, ["TDD_BASELINE_REASON_REQUIRED"]
            manifest = self.candidate_manifest()
            current = candidate or str(manifest.get("digest") or "")
            captured = host_evidence.capture(self.root, task_id, case_id, command,
                                             list(artifacts), str(gate.get("oracle") or ""),
                                             current, timeout, raw=True)
            raw_out, raw_err = captured.pop("raw_stdout", ""), captured.pop("raw_stderr", "")
            if captured.get("timed_out") or str(captured.get("exit_code")) != "0":
                return None, ["TDD_BASELINE_DID_NOT_PASS"]
            output = (raw_out or "") + "\n" + (raw_err or "")
            if re.search(r"(no tests ran|Ran 0 tests|0 passed)", output, re.I):
                return None, ["TDD_BASELINE_NO_TESTS"]
            if per_case:
                jrow, jerr = junit_case(junit)
                if jerr:
                    return None, [jerr]
                if jrow.get("status") != "passed":
                    return None, [f"TDD_BASELINE_JUNIT_NOT_PASSED: {jrow.get('status')}"]
                rel_junit, sha_junit, bytes_junit = self._persist_tdd_junit(
                    task_id, case_id, "baseline", junit, behavior_id)
                jrow = dict(jrow)
                jrow["path"] = rel_junit
                jrow["sha256"] = sha_junit
                captured.update({"test_node": test_node,
                                 "test_file": test_node.split("::")[0],
                                 "junit": jrow, "junit_sha256": sha_junit,
                                 "artifacts": list(captured.get("artifacts") or []) + [{
                                     "path": rel_junit, "exists": True,
                                     "sha256": sha_junit, "bytes": bytes_junit}]})
            captured.update({"assertion": (assertion if per_case else "baseline suite passed"),
                             "test_data": bundle["digest"],
                             "test_code_sha256": bundle["digest"],
                             "assertion_count": assertion_count or 0,
                             "baseline_reason": reason})
            extra = host_evidence.artifact_rows(self.root, list(artifacts))
            rows = list(captured.get("artifacts") or []) + [
                row for row in extra if row.get("path") not in
                {x.get("path") for x in (captured.get("artifacts") or [])}]
            if not rows:
                return None, ["TDD_ARTIFACT_REQUIRED: pass --artifact for the acceptance artifact"]
            bad = [row.get("path") for row in rows if row.get("error") or not row.get("exists")]
            if bad:
                return None, [f"TDD_ARTIFACT_UNAVAILABLE: {bad[0]}"]
            captured["artifacts"] = rows
            top = dict(captured)
            top.update({"case_id": case_id, "behavior_id": behavior_id, "kind": "TDD",
                        "task_id": task_id,
                        "test_files": [row["path"] for row in bundle["files"]],
                        "test_code_sha256": bundle["digest"],
                        "test_node": test_node,
                        "test_file": test_node.split("::")[0] if test_node else "",
                        "baseline": captured})
            if write:
                log_rel = self._tdd_log(task_id, case_id, "baseline",
                                        dict(captured, raw_stdout=raw_out, raw_stderr=raw_err),
                                        behavior_id)
                top["artifacts"] = host_evidence.artifact_rows(self.root, [log_rel])
                host_evidence.append_record(self.root, top)
                state = {"schema_version": "1.0", "task_id": task_id, "case_id": case_id,
                         "behavior_id": behavior_id, "command": command,
                         "test_files": [row["path"] for row in bundle["files"]],
                         "test_code_sha256": bundle["digest"], "baseline": captured,
                         "baseline_reason": reason, "assertion_count": assertion_count or 0,
                         "candidate": current, "baseline_digest": canonical_digest(captured)}
                self._save_tdd_state(task_id, case_id, state, behavior_id)
            return {"result": "BASELINE_VERIFIED", "task_id": task_id, "case_id": case_id,
                    "behavior_id": behavior_id, "candidate": current, "written": bool(write)}, []
        red = self._load_tdd_red(task_id, case_id, behavior_id)
        if not red:
            return None, ["TDD_RED_PROOF_MISSING"]
        if not state.get("red_digest") or canonical_digest(red) != str(state.get("red_digest")):
            return None, ["TDD_RED_PROOF_CHANGED"]
        if isinstance(state.get("red"), dict) and canonical_digest(state["red"]) != canonical_digest(red):
            return None, ["TDD_RED_PROOF_CHANGED"]
        if str(red.get("test_code_sha256") or "") != bundle["digest"]:
            return None, ["TDD_TEST_CHANGED: GREEN/REFACTOR must run the RED test bytes"]
        if str(state.get("test_code_sha256") or "") != bundle["digest"]:
            return None, ["TDD_TEST_CHANGED: GREEN/REFACTOR must run the RED test bytes"]
        if str(red.get("command") or "") != command:
            return None, ["TDD_COMMAND_CHANGED"]
        if run_status != "FROZEN":
            return None, [f"TDD_GREEN_REQUIRES_FROZEN_TASK: {run_status or 'MISSING'}"]
        if not frozen:
            return None, ["TDD_FROZEN_CANDIDATE_MISSING"]
        if candidate and candidate != frozen:
            return None, ["TDD_CANDIDATE_NOT_FROZEN"]
        live_manifest = self.candidate_manifest()
        live = self.candidate_content_digest(live_manifest)
        if phase == "refactor":
            # A real refactor changes implementation after GREEN. It runs on the
            # new live candidate, keeps the GREEN evidence bound to the previous
            # candidate, and promotes the refactored tree to the task candidate.
            if not state.get("green"):
                return None, ["TDD_GREEN_REQUIRED"]
            capture_candidate = live
        else:
            if live != self.candidate_content_digest(task_run.get("candidate") or {}):
                return None, ["TDD_CANDIDATE_NOT_FROZEN: live worktree content is not the frozen candidate"]
            capture_candidate = frozen
        diff_problem = self._tdd_diff_problem(task_run, phase, plan_task, test_files)
        if diff_problem:
            return None, [diff_problem]
        captured = host_evidence.capture(self.root, task_id, case_id, command,
                                         list(artifacts), str(gate.get("oracle") or ""),
                                         capture_candidate, timeout, raw=True)
        raw_out, raw_err = captured.pop("raw_stdout", ""), captured.pop("raw_stderr", "")
        if captured.get("timed_out") or str(captured.get("exit_code")) != "0":
            return None, ["TDD_GREEN_DID_NOT_PASS" if phase == "green" else "TDD_REFACTOR_BROKE_TESTS"]
        output = (raw_out or "") + "\n" + (raw_err or "")
        if re.search(r"(no tests ran|Ran 0 tests|0 passed)", output, re.I):
            return None, [f"TDD_{phase.upper()}_NO_TESTS"]
        if per_case:
            jrow, jerr = junit_case(junit)
            if jerr:
                return None, [jerr]
            if jrow.get("status") != "passed":
                return None, [f"TDD_GREEN_JUNIT_NOT_PASSED: {jrow.get('status')}"]
            rel_junit, sha_junit, bytes_junit = self._persist_tdd_junit(
                task_id, case_id, phase, junit, behavior_id)
            jrow = dict(jrow)
            jrow["path"] = rel_junit
            jrow["sha256"] = sha_junit
            captured.update({"test_node": test_node,
                             "test_file": test_node.split("::")[0],
                             "junit": jrow, "junit_sha256": sha_junit,
                             "artifacts": list(captured.get("artifacts") or []) + [{
                                 "path": rel_junit, "exists": True,
                                 "sha256": sha_junit, "bytes": bytes_junit}]})
        captured.update({"assertion": (assertion if per_case else "test suite passed"),
                         "test_data": bundle["digest"],
                         "test_code_sha256": bundle["digest"],
                         "assertion_count": assertion_count})
        if write:
            log_rel = self._tdd_log(task_id, case_id, phase,
                                    dict(captured, raw_stdout=raw_out, raw_stderr=raw_err),
                                    behavior_id)
            captured["artifacts"] = host_evidence.artifact_rows(self.root, [log_rel])
        post_manifest = self.candidate_manifest()
        expected_tree = (capture_candidate if phase == "refactor"
                         else self.candidate_content_digest(task_run.get("candidate") or {}))
        if self.candidate_content_digest(post_manifest) != expected_tree:
            return None, ["TDD_CANDIDATE_CHANGED_DURING_RUN: the command changed the worktree"]
        if phase == "green":
            state["green"] = captured
            if refactor_reason:
                state["refactor_reason"] = str(refactor_reason).strip()
        else:
            captured["green_candidate"] = frozen
            state["refactor"] = captured
            state["refactor_reason"] = ""
            state["refactor_candidate"] = capture_candidate
            if write and capture_candidate != frozen:
                task_run = dict(task_run)
                task_run["candidate"] = post_manifest
                task_run["refactor_candidate"] = {"from": frozen, "to": capture_candidate}
                self._save_task_run(task_id, task_run)
        latest = captured
        top = dict(latest)
        top.update({"case_id": case_id, "behavior_id": behavior_id, "kind": "TDD",
                    "task_id": task_id,
                    "test_files": [row["path"] for row in bundle["files"]],
                    "test_code_sha256": bundle["digest"],
                    "test_node": state.get("test_node") or test_node,
                    "test_file": state.get("test_file") or (test_node.split("::")[0] if test_node else ""),
                    "assertion": state.get("assertion") or assertion,
                    "assertion_count": state.get("assertion_count") or 0,
                    "junit_sha256": ((state.get("green") or {}).get("junit") or {}).get("sha256") or "",
                    "red": state.get("red"), "green": state.get("green")})
        if isinstance(state.get("refactor"), dict):
            top["refactor"] = state["refactor"]
        if state.get("refactor_reason"):
            top["refactor_reason"] = state["refactor_reason"]
        extra_arts = host_evidence.artifact_rows(self.root, list(artifacts))
        rows = list(latest.get("artifacts") or []) + [row for row in extra_arts
                                                      if row.get("path") not in
                                                      {x.get("path") for x in (latest.get("artifacts") or [])}]
        red_log = ((state.get("red") or {}).get("artifacts") or [])
        for row in red_log:
            if row.get("path") not in {x.get("path") for x in rows}:
                rows.append(row)
        top["artifacts"] = rows
        if not rows:
            return None, ["TDD_ARTIFACT_REQUIRED: pass --artifact for the acceptance artifact"]
        bad_artifacts = [row.get("path") for row in rows if row.get("error") or not row.get("exists")]
        if bad_artifacts:
            return None, [f"TDD_ARTIFACT_UNAVAILABLE: {bad_artifacts[0]}"]
        if write:
            host_evidence.append_record(self.root, top)
            # GREEN/REFACTOR is TDD proof, not the formal acceptance test. The
            # host must run `evidence run` on the same frozen case separately.
            self._save_tdd_state(task_id, case_id, state, behavior_id)
        return {"result": "GREEN_VERIFIED" if phase == "green" else "REFACTOR_VERIFIED",
                "task_id": task_id, "case_id": case_id, "record": top,
                "written": bool(write)}, []

    def _test_runner_problem(self, command: str) -> str:
        if re.search(r"(?i)\b(pytest|py\.test|unittest|tox|nox|npm|pnpm|yarn|bun|jest|vitest|"
                     r"mocha|node\s+--test|go\s+test|cargo\s+test|dotnet\s+test|mvn|gradle)\b",
                     str(command or "")):
            return ""
        return "TDD_TEST_RUNNER_MISSING"

    def _red_output_problem(self, captured: dict, failure_type: str) -> str:
        if failure_type not in {"ASSERTION", "EXPECTED_FAILURE"}:
            return ""
        text = ((captured.get("stdout_tail") or "") + "\n" +
                (captured.get("stderr_tail") or "")).lower()
        if "assertionerror" in text or "assert " in text:
            return ""
        if re.search(r"(runtimeerror|valueerror|typeerror|keyerror|importerror|"
                     r"modulenotfounderror|notimplementederror|systemexit)", text):
            return "TDD_RED_OUTPUT_NOT_ASSERTION"
        return ""

    def _persist_tdd_junit(self, task_id: str, case_id: str, phase: str, junit: str,
                           behavior_id: str = ""):
        source = (self.root / junit).resolve()
        safe = self._tdd_key(case_id, behavior_id)
        rel = f"evidence/{task_id}/tdd/{safe}-{phase}-junit.xml"
        target = self.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        data = source.read_bytes()
        target.write_bytes(data)
        return rel, host_evidence.sha_bytes(data), len(data)

    def _suite_junit_rows(self, captured: dict, junit: str):
        target = (self.root / junit).resolve()
        root = Path(self.root).resolve()
        if root != target and root not in target.parents:
            return [], "", f"TDD_JUNIT_OUTSIDE_ROOT: {junit}"
        if not target.is_file():
            return [], "", f"TDD_JUNIT_MISSING: {junit}"
        artifact = next((a for a in (captured.get("artifacts") or [])
                         if str(a.get("path")) == junit
                         or str(a.get("source_path")) == junit), None)
        if not artifact:
            return [], "", f"TDD_JUNIT_NOT_ARTIFACT: {junit}"
        if not artifact.get("exists"):
            return [], "", f"TDD_JUNIT_MISSING: {junit}"
        if not (artifact.get("changed_by_run") or not artifact.get("preexisting")):
            return [], "", f"TDD_JUNIT_NOT_PRODUCED_BY_RUN: {junit}"
        rows = host_evidence.junit_results(target)
        return rows, str(artifact.get("sha256") or ""), ""

    def run_tdd_suite(self, task_id: str, command: str, phase: str,
                      test_files: list[str], artifacts: list[str], candidate: str,
                      timeout: int, case_nodes: dict[str, str], junit: str,
                      assertions: dict[str, str] | None = None, write: bool = False):
        """One suite run, many per-case TDD records from one JUnit report.

        This is the affordable form of per-case TDD: the suite/file runs once
        per phase; each declared file::nodeid is extracted from JUnit and gets
        its own RED/GREEN record. It does not replace the formal acceptance run.
        """
        task_id = str(task_id or "")
        phase = str(phase or "").strip().lower()
        if phase not in {"red", "green"}:
            return None, ["TDD_SUITE_PHASE_INVALID: use red|green"]
        plan_task, scopes, _sid = self._task_scope(task_id)
        policy = str((plan_task or {}).get("tdd_case_policy") or "OFF").upper()
        if policy in {"", "OFF"}:
            return None, ["TDD_SUITE_REQUIRES_PER_CASE_POLICY"]
        runner_problem = self._test_runner_problem(command)
        if runner_problem:
            return None, [runner_problem]
        cases = {str(k): str(v) for k, v in (case_nodes or {}).items() if str(k) and str(v)}
        required = {str(x) for x in ((plan_task or {}).get("tdd_cases") or [])}
        if not cases:
            return None, ["TDD_SUITE_CASES_MISSING"]
        unknown = sorted(set(cases) - required)
        if unknown:
            return None, [f"TDD_CASE_UNKNOWN: {unknown[:6]}"]
        behavior_rows = [b for b in ((plan_task or {}).get("behaviors") or [])
                         if isinstance(b, dict)]
        for case_id in cases:
            candidates = [b for b in behavior_rows
                          if case_id in [str(x) for x in (b.get("covers") or [])]]
            if len(candidates) > 1:
                return None, [
                    f"TDD_BEHAVIOR_REQUIRED: {case_id} covers "
                    f"{[str(b.get('behavior_id')) for b in candidates]}; "
                    "use evidence tdd --behavior per behavior or split the gate"]
        # One test node cannot prove two different behaviors unless the matrix
        # explicitly marks the cases shared and a reviewer accepts the union.
        by_node: dict[str, list[str]] = {}
        for case_id, node in cases.items():
            by_node.setdefault(node, []).append(case_id)
        matrix_rows = {str(c.get("case_id")): c
                       for c in ((plan_task or {}).get("test_matrix") or [])
                       if isinstance(c, dict)}
        def shared_approved(cid: str) -> bool:
            row = matrix_rows.get(cid) or {}
            review = row.get("shared_review") if isinstance(row.get("shared_review"), dict) else {}
            return (row.get("shared") is True
                    and bool(str(review.get("reviewer") or "").strip())
                    and bool(str(review.get("reason") or "").strip()))
        for node, case_ids in by_node.items():
            if len(case_ids) < 2:
                continue
            if not all(shared_approved(cid) for cid in case_ids):
                return None, [f"TDD_NODE_SHARED: {node} is reused by {sorted(case_ids)[:4]}"]
        if not junit:
            return None, ["TDD_JUNIT_MISSING: pass --junit"]
        if junit not in artifacts:
            artifacts = list(artifacts) + [junit]
        for case_id, node in cases.items():
            if "::" not in node:
                return None, [f"TDD_TEST_NODE_MISSING: {case_id}"]
            node_file = node.split("::")[0].replace("\\", "/")
            if node_file not in {str(x).replace("\\", "/") for x in test_files}:
                return None, [f"TDD_TEST_FILE_NOT_DECLARED: {case_id}:{node_file}"]
            if node_file not in command:
                return None, [f"TDD_SELECTOR_NOT_EXACT: {case_id}:{node_file}"]
        try:
            bundle = host_evidence.test_bundle(self.root, test_files, list(cases.values()))
        except ValueError as exc:
            return None, [str(exc)]
        case_assertions: dict[str, int] = {}
        for cid, node in cases.items():
            count = host_evidence.node_assertion_count(self.root, node)
            floor = int((matrix_rows.get(cid) or {}).get("min_assertions") or 1)
            if count is None or count < floor:
                return None, [f"TDD_ASSERTION_FLOOR: {cid}: {count} < {floor}"]
            case_assertions[cid] = count
        assertions = {str(k): str(v) for k, v in (assertions or {}).items() if str(v).strip()}
        task_run = self.load_task_run(task_id)
        run_status = str((task_run or {}).get("status") or "")
        frozen = str(((task_run or {}).get("candidate") or {}).get("digest") or "")
        if phase == "red":
            if run_status != "ADMITTED":
                return None, [f"TDD_RED_REQUIRES_ADMITTED_TASK: {run_status or 'MISSING'}"]
            red_pre = self.candidate_manifest()
            diff_problem = self._tdd_diff_problem(task_run, "red", plan_task, test_files)
            if diff_problem:
                return None, [diff_problem]
            current = candidate or str(red_pre.get("digest") or "")
            captured = host_evidence.capture(self.root, task_id, "SUITE", command,
                                             list(artifacts), "", current, timeout, raw=True)
            raw_out, raw_err = captured.pop("raw_stdout", ""), captured.pop("raw_stderr", "")
            if captured.get("timed_out") or str(captured.get("exit_code")) in {"0", "None"}:
                return None, ["TDD_RED_DID_NOT_FAIL"]
            red_post = self.candidate_manifest()
            if self.candidate_content_digest(red_pre) != self.candidate_content_digest(red_post):
                return None, ["TDD_CANDIDATE_CHANGED_DURING_RUN: RED changed the worktree"]
            rows, junit_sha, jerr = self._suite_junit_rows(captured, junit)
            if jerr:
                return None, [jerr]
            output_problem = self._red_output_problem(captured, "ASSERTION")
            if output_problem:
                return None, [output_problem]
            rel_junit, junit_sha, bytes_junit = self._persist_tdd_junit(
                task_id, "suite", "red", junit)
            captured["artifacts"] = list(captured.get("artifacts") or []) + [{
                "path": rel_junit, "exists": True,
                "sha256": junit_sha, "bytes": bytes_junit}]
            results = {}
            for case_id, node in cases.items():
                matches = [row for row in rows if host_evidence.node_matches(node, row)]
                if len(matches) != 1:
                    return None, [f"TDD_JUNIT_NODE_AMBIGUOUS: {case_id}:{node}"]
                row = dict(matches[0])
                row["test_node"] = node
                row["path"] = rel_junit
                row["sha256"] = junit_sha
                if row.get("status") != "failed":
                    return None, [f"TDD_RED_JUNIT_NOT_FAILED: {case_id}:{row.get('status')}"]
                if row.get("failure_type") not in {"ASSERTION", "EXPECTED_FAILURE"}:
                    return None, [f"TDD_RED_NOT_BEHAVIORAL: {case_id}:{row.get('failure_type')}"]
                matrix_case = next((c for c in ((plan_task or {}).get("test_matrix") or [])
                                    if str(c.get("case_id")) == case_id), {})
                assertion = assertions.get(case_id) or str((matrix_case or {}).get("behavior") or "")
                if not assertion.strip() or assertion.strip() == str(row.get("message") or "").strip():
                    return None, [f"TDD_RED_ASSERTION_MISSING: {case_id}"]
                case_capture = dict(captured)
                case_capture.update({
                    "case_id": case_id, "test_node": node,
                    "test_file": node.split("::")[0],
                    "junit": row, "junit_sha256": row.get("sha256") or "",
                    "assertion": assertion,
                    "assertion_count": case_assertions.get(case_id, 0),
                    "test_data": bundle["digest"],
                    "test_code_sha256": bundle["digest"],
                    "failure_type": row.get("failure_type"),
                    "failure_message": row.get("message") or "",
                })
                if write:
                    state = {"schema_version": "1.0", "task_id": task_id,
                             "case_id": case_id, "command": command,
                             "test_files": [r["path"] for r in bundle["files"]],
                             "test_code_sha256": bundle["digest"],
                             "test_node": node, "test_file": node.split("::")[0],
                             "assertion": assertion, "junit_sha256": row.get("sha256") or "",
                             "red": case_capture, "red_digest": canonical_digest(case_capture)}
                    self._save_tdd_state(task_id, case_id, state)
                results[case_id] = {"failure_type": row.get("failure_type"),
                                    "failure_message": row.get("message")}
            return {"result": "RED_VERIFIED", "task_id": task_id, "cases": results,
                    "written": bool(write)}, []
        if run_status != "FROZEN":
            return None, [f"TDD_GREEN_REQUIRES_FROZEN_TASK: {run_status or 'MISSING'}"]
        if not frozen:
            return None, ["TDD_FROZEN_CANDIDATE_MISSING"]
        if candidate and candidate != frozen:
            return None, ["TDD_CANDIDATE_NOT_FROZEN"]
        if self.candidate_content_digest(self.candidate_manifest()) != self.candidate_content_digest(
                task_run.get("candidate") or {}):
            return None, ["TDD_CANDIDATE_NOT_FROZEN: live worktree content is not frozen"]
        diff_problem = self._tdd_diff_problem(task_run, "green", plan_task, test_files)
        if diff_problem:
            return None, [diff_problem]
        captured = host_evidence.capture(self.root, task_id, "SUITE", command,
                                         list(artifacts), "", frozen, timeout, raw=True)
        captured.pop("raw_stdout", "")
        captured.pop("raw_stderr", "")
        if captured.get("timed_out") or str(captured.get("exit_code")) != "0":
            return None, ["TDD_GREEN_DID_NOT_PASS"]
        green_post = self.candidate_manifest()
        if self.candidate_content_digest(green_post) != self.candidate_content_digest(
                task_run.get("candidate") or {}):
            return None, ["TDD_CANDIDATE_CHANGED_DURING_RUN: GREEN changed the worktree"]
        rows, junit_sha, jerr = self._suite_junit_rows(captured, junit)
        if jerr:
            return None, [jerr]
        rel_junit, junit_sha, bytes_junit = self._persist_tdd_junit(
            task_id, "suite", "green", junit)
        captured["artifacts"] = list(captured.get("artifacts") or []) + [{
            "path": rel_junit, "exists": True,
            "sha256": junit_sha, "bytes": bytes_junit}]
        out = {}
        for case_id, node in cases.items():
            state = self._load_tdd_state(task_id, case_id)
            red = state.get("red") if isinstance(state.get("red"), dict) else {}
            if not red:
                return None, [f"TDD_RED_PROOF_MISSING: {case_id}"]
            if str(red.get("test_code_sha256") or "") != bundle["digest"]:
                return None, [f"TDD_TEST_CHANGED: {case_id}"]
            matches = [row for row in rows if host_evidence.node_matches(node, row)]
            if len(matches) != 1:
                return None, [f"TDD_JUNIT_NODE_AMBIGUOUS: {case_id}:{node}"]
            row = dict(matches[0])
            row["test_node"] = node
            row["path"] = rel_junit
            row["sha256"] = junit_sha
            if row.get("status") != "passed":
                return None, [f"TDD_GREEN_JUNIT_NOT_PASSED: {case_id}:{row.get('status')}"]
            case_capture = dict(captured)
            case_capture.update({
                "case_id": case_id, "test_node": node,
                "test_file": node.split("::")[0],
                "junit": row, "junit_sha256": row.get("sha256") or "",
                "assertion": state.get("assertion") or "",
                "assertion_count": red.get("assertion_count") or 0,
                "test_data": bundle["digest"],
                "test_code_sha256": bundle["digest"],
            })
            top = dict(case_capture)
            top.update({"case_id": case_id, "kind": "TDD", "task_id": task_id,
                        "suite": True,
                        "test_files": [r["path"] for r in bundle["files"]],
                        "test_code_sha256": bundle["digest"],
                        "test_node": node, "test_file": node.split("::")[0],
                        "assertion": state.get("assertion") or "",
                        "red": red, "green": case_capture,
                        "refactor_reason": "suite TDD: no refactor",
                        "junit_sha256": row.get("sha256") or ""})
            top["evidence_id"] = "EV-" + hashlib.sha256(
                f"{captured.get('invocation_id')}\n{task_id}\n{case_id}".encode("utf-8")).hexdigest()[:16]
            if write:
                host_evidence.append_record(self.root, top)
                state["green"] = case_capture
                self._save_tdd_state(task_id, case_id, state)
            out[case_id] = top
        return {"result": "GREEN_VERIFIED", "task_id": task_id,
                "cases": {k: v.get("evidence_id") for k, v in out.items()},
                "written": bool(write)}, []

    def _strict_evidence(self) -> bool:
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        return (isinstance(effective, dict)
                and isinstance(effective.get("compiler"), dict)
                and not self._legacy_plan(effective))

    def action_admission(self, sid: str, action: str, from_chain: bool = False,
                         allow_paused: bool = False) -> str | None:
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        plan_digest = str(effective.get("plan_digest") or "") if isinstance(effective, dict) else ""
        auth = self.authorization_problem(sid, plan_digest)
        if auth:
            return auth
        chain = self.chain_action_problem(sid, action, from_chain, allow_paused)
        if chain:
            return chain
        return None

    def _reset_start_tasks(self, sid: str):
        """Start a fresh Task lifecycle for a new RUN of this START."""
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        tasks = [t for t in (tasks_doc.get("tasks") or []) if isinstance(t, dict)]
        changed = False
        for task in tasks:
            if str(task.get("start_id")) != sid:
                continue
            for key in ("candidate_tree", "commit_sha", "commit_tree", "commit_candidate",
                        "evidence_refs", "completed_at", "status_source", "done_receipt",
                        "verified_at", "review_refs", "evidence_id"):
                task.pop(key, None)
            task["status"] = "PLANNED"
            changed = True
        if changed:
            atomic_text(self.root / "EXECUTION/TASKS.json",
                        json.dumps(tasks_doc, ensure_ascii=False, indent=2) + "\n")
        state = load(self.root / "state/STATE.json", {}) or {}
        if str(state.get("current_start") or "") == sid:
            first = next((str(t.get("task_id")) for t in tasks
                          if str(t.get("start_id")) == sid), None)
            state["current_task"] = first
            atomic_text(self.root / "state/STATE.json",
                        json.dumps(state, ensure_ascii=False, indent=2) + "\n")
            self._sync_handoff_views(state, mid_run=True)

    def run_begin(self, sid: str, write: bool = False, from_chain: bool = False,
                  adopt_existing: bool = False, allow_paused: bool = False):
        if self._strict_evidence():
            return None, ["TASK_LIFECYCLE_REQUIRED"]
        errors = []
        run = self.load_run()
        if run and str(run.get("status") or "").upper() not in {"CLOSED", "CLOSED_LEGACY", "ABORTED"}:
            return None, [f"RUN_ACTIVE: {run.get('run_id')} {run.get('status')}"]
        starts, _tasks = self.detect()
        start = next((s for s in starts if s["start_id"] == sid), None)
        if not start:
            return None, ["START_NOT_FOUND"]
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        plan_digest = str(effective.get("plan_digest") or "") if isinstance(effective, dict) else ""
        plan_problem = self.plan_binding_problem()
        if plan_problem:
            errors.append(plan_problem)
        auth = self.action_admission(sid, "begin", from_chain, allow_paused)
        if auth:
            errors.append(auth)
        for gate in (self.legal_gate(sid), self.cognition_gate(sid)):
            if gate:
                errors.append(gate if isinstance(gate, str) else str(gate.get("error") or gate))
        manifest_drift = False
        if self.generated:
            report = self.verify()
            if report.get("result") == "FAIL":
                blocking = [f for f in report.get("findings") or []
                            if f.get("severity") in {"P0", "P1"}]
                if (adopt_existing and blocking
                        and all(str(f.get("code") or "").startswith("MANIFEST_") for f in blocking)):
                    manifest_drift = True
                else:
                    errors.append("PACKAGE_VERIFY_FAILED")
        legacy = self.legacy_execution_problem(effective, sid)
        if legacy:
            errors.append(str(legacy.get("error")))
        if errors:
            return None, errors
        try:
            manifest = self.candidate_manifest()
        except Exception as exc:
            return None, [str(exc)]
        preexisting = [r for r in (manifest.get("worktree") or []) if isinstance(r, dict)]
        if preexisting and not adopt_existing:
            paths = [str(r.get("path")) for r in preexisting[:8]]
            return None, [f"RUN_BASELINE_DIRTY: {paths}; commit/stash or use --adopt-existing with an explicit claim"]
        policy = "ADOPTED" if preexisting and adopt_existing else "CLEAN"
        preexisting_rows = preexisting if adopt_existing else []
        run_id = "RUN-" + hashlib.sha256(
            (sid + manifest["digest"] + self._now()).encode("utf-8")).hexdigest()[:16]
        doc = {
            "schema_version": "1.0", "kind": "RUN", "run_id": run_id,
            "start_id": sid, "status": "ADMITTED", "plan_digest": plan_digest,
            "authorization_id": (load(self.root / "EXECUTION/AUTHORIZATION.json", {}) or {}).get("authorization_id"),
            "admitted_at": self._now(), "baseline": manifest, "candidate": None,
            "baseline_policy": policy,
            "baseline_preexisting": preexisting_rows,
            "manifest_drift_adopted": manifest_drift,
            "reviews": [], "commit": None, "closed_at": None, "rework_count": 0,
        }
        admission_rel = f"EXECUTION/ADMISSIONS/{re.sub(r'[^A-Za-z0-9_.-]+', '-', run_id)}.json"
        admission = {"schema_version": "1.0", "kind": "RUN_ADMISSION",
                     "run_id": run_id, "start_id": sid, "created_at": self._now(),
                     "baseline": manifest, "baseline_policy": policy,
                     "baseline_preexisting": preexisting_rows}
        admission["digest"] = canonical_digest(admission)
        doc["admission_path"] = admission_rel
        doc["admission_digest"] = admission["digest"]
        if write:
            atomic_text(self.root / admission_rel,
                        json.dumps(admission, ensure_ascii=False, indent=2) + "\n")
            self.save_run(doc)
            self._reset_start_tasks(sid)
        return doc, []

    def _plan_start(self, sid: str) -> tuple[dict | None, list[dict]]:
        """Authoritative START membership from the compiled plan."""
        starts, tasks = self.detect()
        start = next((s for s in starts if str(s.get("start_id")) == str(sid)), None)
        if not start:
            return None, []
        by_id = {str(t.get("task_id")): t for t in tasks}
        members = [by_id[str(tid)] for tid in (start.get("task_ids") or []) if str(tid) in by_id]
        return start, members

    def _ledger_tasks(self, sid: str) -> list[dict]:
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        return [t for t in (tasks_doc.get("tasks") or [])
                if isinstance(t, dict) and str(t.get("start_id")) == str(sid)]

    def _task_set_problem(self, sid: str, plan_members: list[dict]) -> str | None:
        plan_ids = {str(t.get("task_id")) for t in plan_members}
        if not plan_ids:
            return "RUN_TASK_SET_MISMATCH: plan START has no Tasks"
        ledger_ids = {str(t.get("task_id")) for t in self._ledger_tasks(sid)}
        if ledger_ids != plan_ids:
            return (f"RUN_TASK_SET_MISMATCH: ledger={sorted(ledger_ids)} "
                    f"plan={sorted(plan_ids)}")
        starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
        start = next((s for s in (starts_doc.get("starts") or [])
                      if isinstance(s, dict) and str(s.get("start_id")) == str(sid)), None)
        if not isinstance(start, dict):
            return "RUN_TASK_SET_MISMATCH: START record missing"
        recorded = {str(x) for x in (start.get("task_ids") or [])}
        recorded |= {str(x) for x in (start.get("included_tasks") or [])}
        if recorded != plan_ids:
            return (f"RUN_TASK_SET_MISMATCH: STARTS={sorted(recorded)} "
                    f"plan={sorted(plan_ids)}")
        plan_start, _ = self._plan_start(sid)
        plan_int = str((plan_start or {}).get("integration_acceptance_id") or "")
        recorded_int = str(start.get("integration_acceptance_id") or "")
        if plan_int and recorded_int and plan_int != recorded_int:
            return (f"RUN_TASK_SET_MISMATCH: integration acceptance "
                    f"{recorded_int} != plan {plan_int}")
        return None

    def plan_binding_problem(self) -> str | None:
        """Compiled plan must still equal the raw plan the user approved.

        It also binds the plan's acceptance and coverage requirements to the
        execution ledgers, so they cannot be deleted after compilation.
        """
        raw_path = self.root / "ONEPACK_PLAN.json"
        eff_path = self.root / "construction/effective-plan.json"
        if not eff_path.is_file():
            return None
        if not raw_path.is_file():
            return "PLAN_CONTENT_DRIFT: ONEPACK_PLAN.json missing" if self.generated else None
        try:
            raw = load(raw_path)
            eff = load(eff_path)
        except Exception:
            return "PLAN_CONTENT_DRIFT: unreadable plan"
        if not isinstance(raw, dict) or not isinstance(eff, dict):
            return "PLAN_CONTENT_DRIFT: plan is not an object"
        raw_digest = "sha256:" + hashlib.sha256(
            json.dumps(raw, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        if str(eff.get("plan_digest") or "") != raw_digest:
            return "PLAN_CONTENT_DRIFT: plan_digest"
        for key in ("legacy", "hardening"):
            if bool(raw.get(key)) != bool(eff.get(key)):
                return f"PLAN_CONTENT_DRIFT: {key}"
        for key in ("profile", "compiler", "e2e_harness", "journey_na", "page_na"):
            if raw.get(key) != eff.get(key):
                return f"PLAN_CONTENT_DRIFT: {key}"
        raw_policy = str(raw.get("tdd_case_policy") or "OFF").upper()
        if raw_policy != str(eff.get("tdd_case_policy") or "OFF").upper():
            return "PLAN_CONTENT_DRIFT: tdd_case_policy"
        raw_matrix = json.dumps(raw.get("test_matrix") or [], ensure_ascii=False,
                                sort_keys=True, separators=(",", ":"))
        eff_matrix = json.dumps(eff.get("test_matrix") or [], ensure_ascii=False,
                                sort_keys=True, separators=(",", ":"))
        if raw_matrix != eff_matrix:
            return "PLAN_CONTENT_DRIFT: test_matrix"
        if raw.get("parallel_groups") != eff.get("parallel_groups"):
            return "PLAN_CONTENT_DRIFT: parallel_groups"
        raw_tasks = {str(t.get("task_id")): t for t in (raw.get("tasks") or [])
                     if isinstance(t, dict) and t.get("task_id")}
        eff_tasks = {str(t.get("task_id")): t for t in (eff.get("tasks") or [])
                     if isinstance(t, dict) and t.get("task_id")}
        if not set(raw_tasks) <= set(eff_tasks):
            return "PLAN_CONTENT_DRIFT: task set"
        for tid, task in eff_tasks.items():
            task_policy = str(task.get("tdd_case_policy") or raw_policy).upper()
            if task_policy != raw_policy:
                return f"PLAN_CONTENT_DRIFT: {tid}.tdd_case_policy"
        for tid in raw_tasks:
            for field in PLAN_BINDING_TASK_FIELDS:
                if not _binding_pair_equal(raw_tasks[tid], eff_tasks[tid], field):
                    return f"PLAN_CONTENT_DRIFT: {tid}.{field}"
        raw_starts = {str(s.get("start_id")): s for s in (raw.get("starts") or [])
                      if isinstance(s, dict) and s.get("start_id")}
        eff_starts = {str(s.get("start_id")): s for s in (eff.get("starts") or [])
                      if isinstance(s, dict) and s.get("start_id")}
        if not set(raw_starts) <= set(eff_starts):
            return "PLAN_CONTENT_DRIFT: start set"
        for sid in raw_starts:
            for field in PLAN_BINDING_START_FIELDS:
                if not _binding_pair_equal(raw_starts[sid], eff_starts[sid], field):
                    return f"PLAN_CONTENT_DRIFT: {sid}.{field}"
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gates = {str(g.get("gate_id") or g.get("acceptance_id")): g
                 for g in (acc.get("gates") or []) if isinstance(g, dict)}
        for row in raw.get("acceptance") or []:
            if not isinstance(row, dict):
                continue
            gid = str(row.get("acceptance_id") or row.get("gate_id") or "")
            gate = gates.get(gid)
            if not gate:
                return f"PLAN_ACCEPTANCE_DRIFT: {gid or '?'} missing"
            row_tasks = sorted(str(x) for x in (row.get("task_ids") or
                                                ([row.get("task_id")] if row.get("task_id") else [])))
            gate_tasks = sorted(str(x) for x in (gate.get("task_ids") or
                                                 ([gate.get("task_id")] if gate.get("task_id") else [])))
            if row_tasks != gate_tasks:
                return f"PLAN_ACCEPTANCE_DRIFT: {gid}.task_ids"
            for field in ("layer", "command", "oracle", "required_artifacts"):
                if not _binding_pair_equal(row, gate, field):
                    return f"PLAN_ACCEPTANCE_DRIFT: {gid}.{field}"
        cov = load(self.root / "EXECUTION/COVERAGE.json", {}) or {}
        rows = {str(r.get("source_id") or r.get("statement_id")): r
                for r in (cov.get("requirements") or []) if isinstance(r, dict)}
        for row in raw.get("coverage") or []:
            if not isinstance(row, dict):
                continue
            sid = str(row.get("source_id") or row.get("statement_id") or "")
            crow = rows.get(sid)
            if not crow:
                return f"PLAN_COVERAGE_DRIFT: {sid or '?'} missing"
            if str(crow.get("task_id") or "") != str(row.get("task_id") or ""):
                return f"PLAN_COVERAGE_DRIFT: {sid}.task_id"
            if sorted(str(x) for x in (crow.get("case_ids") or [])) != sorted(str(x) for x in (row.get("case_ids") or [])):
                return f"PLAN_COVERAGE_DRIFT: {sid}.case_ids"
        return None

    def check_semantic_promotions(self):
        """Reviewed drafts must still be the bytes the promotion ledger bound."""
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("semantic-promotions")
            return
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        if self._legacy_plan(effective):
            self._skip("legacy package keeps authored planning inputs")
            self.checked.append("semantic-promotions")
            return
        if not (self.root / "EXECUTION/SOURCE_INDEX").is_dir():
            self.checked.append("semantic-promotions")
            return
        errors: list[str] = []
        build_plan.check_semantic_promotions(self.root, errors)
        for problem in errors:
            self.add("P1", "SEMANTIC_PROMOTION_INVALID",
                     "EXECUTION/SEMANTIC_PROMOTIONS.json", problem,
                     "Re-review the changed draft, promote it, and rebuild the package.")
        self.checked.append("semantic-promotions")

    def check_source_ledger(self):
        """Every PRESENT registry source is one bound, reviewed index.

        A source bundle is not a bag of files: an unregistered or drifted index
        would either disappear from the plan or enter it without review.
        """
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("source-ledger")
            return
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        if self._legacy_plan(effective):
            self._skip("legacy package keeps authored sources")
            self.checked.append("source-ledger")
            return
        registry_path = self.root / "EXECUTION/SOURCE_REGISTRY.json"
        if not registry_path.is_file():
            self.checked.append("source-ledger")
            return
        registry = source_registry_v6.load(registry_path) or {}
        rows = {str(s.get("id")): s for s in registry.get("sources") or []
                if isinstance(s, dict) and s.get("id")}
        folder = self.root / "EXECUTION/SOURCE_INDEX"
        indexes = sorted(folder.glob("*.json")) if folder.is_dir() else []
        if not indexes and any(str(s.get("status") or "").upper() == "PRESENT"
                               for s in rows.values()):
            self.add("P1", "SOURCE_INDEX_REQUIRED", "EXECUTION/SOURCE_INDEX",
                     "The registry has PRESENT sources but no canonical indexes.",
                     "Rebuild every source with build_source_index.py --write.")
            self.checked.append("source-ledger")
            return
        for sid, row in rows.items():
            if str(row.get("status") or "").upper() != "PRESENT":
                continue
            path = build_source_index.index_path(self.root, sid)
            if not path.is_file():
                self.add("P1", "SOURCE_INDEX_MISSING", f"EXECUTION/SOURCE_INDEX/{sid}.json",
                         f"PRESENT source {sid} has no canonical index.",
                         "Restore the frozen index or rebuild it from the reviewed source.")
                continue
            try:
                doc = build_source_index.resolve(self.root, sid)
            except Exception as exc:  # noqa: BLE001
                self.add("P1", "SOURCE_INDEX_INVALID", f"EXECUTION/SOURCE_INDEX/{sid}.json",
                         f"index is unreadable: {exc}", "Rebuild the index.")
                continue
            kind = str(row.get("kind") or "").upper()
            if str(doc.get("source_id") or "") != sid:
                self.add("P1", "SOURCE_INDEX_ID_MISMATCH", f"EXECUTION/SOURCE_INDEX/{sid}.json",
                         f"source_id={doc.get('source_id')!r}, registry={sid!r}.",
                         "Keep one index per registry id.")
            if str(doc.get("kind") or "").upper() != kind:
                self.add("P1", "SOURCE_INDEX_KIND_MISMATCH", f"EXECUTION/SOURCE_INDEX/{sid}.json",
                         f"kind={doc.get('kind')!r}, registry={kind!r}.",
                         "Rebuild the index from the same source kind.")
            if str(doc.get("source_path") or "") != str(row.get("path") or ""):
                self.add("P1", "SOURCE_INDEX_PATH_MISMATCH", f"EXECUTION/SOURCE_INDEX/{sid}.json",
                         "Index source_path differs from the registry.",
                         "Restore the reviewed source path or recompile.")
            if str(doc.get("source_digest") or "") != str(row.get("digest") or ""):
                self.add("P1", "SOURCE_INDEX_DIGEST_MISMATCH", f"EXECUTION/SOURCE_INDEX/{sid}.json",
                         "Index source_digest differs from the registry.",
                         "Rebuild the index from the frozen source.")
            actual = source_registry_v6._path_digest(self.root, str(row.get("path") or ""))
            if actual != str(row.get("digest") or ""):
                self.add("P1", "SOURCE_FILE_DRIFT", str(row.get("path") or sid),
                         f"source file digest differs from the registry ({sid}).",
                         "Restore the reviewed source or run a new intake round.")
            for problem in build_source_index.review_problems(doc):
                self.add("P1", problem if problem != "SOURCE_REVIEW_DRIFT"
                         else "SOURCE_INDEX_REVIEW_DRIFT",
                         f"EXECUTION/SOURCE_INDEX/{sid}.json",
                         f"{sid}: {problem}",
                         "Re-review the frozen index and record its content_digest.")
        for path in indexes:
            try:
                doc = load(path, {}) or {}
            except Exception:
                doc = {}
            sid = str(doc.get("source_id") or path.stem) if isinstance(doc, dict) else path.stem
            row = rows.get(sid)
            if not isinstance(row, dict):
                self.add("P1", "SOURCE_INDEX_UNREGISTERED",
                         path.relative_to(self.root).as_posix(),
                         f"{sid} has an index but no registry source.",
                         "Register it through a new intake round or remove the stray index.")
            elif str(row.get("status") or "").upper() != "PRESENT":
                self.add("P2", "SOURCE_INDEX_INACTIVE",
                         path.relative_to(self.root).as_posix(),
                         f"{sid} is {row.get('status')!r} but an index is present.",
                         "Archive retired indexes or restore the admitted status.")
        self.checked.append("source-ledger")

    def check_compiler_sources(self):
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("compiler-sources")
            return
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        compiler = (effective.get("compiler") if isinstance(effective, dict)
                    and isinstance(effective.get("compiler"), dict) else {})
        if isinstance(effective, dict) and effective.get("legacy") is True \
                and not self._legacy_plan(effective):
            self.add("P1", "PLAN_LEGACY_FLAG_INVALID", "construction/effective-plan.json",
                     "A compiler-bound plan declares legacy:true to skip current checks.",
                     "Remove legacy:true; a compiled package is judged by the current contract.")
        if not compiler:
            if not (isinstance(effective, dict) and effective.get("legacy") is True):
                self.add("P1", "PLAN_COMPILER_MISSING", "construction/effective-plan.json",
                         "Non-legacy plan has no compiler source digests.",
                         "Compile the plan with build_plan.py; a hand-written plan is diagnostic only.")
            else:
                raw = load(self.root / "ONEPACK_PLAN.json", {}) or {}
                compiled_evidence = (self._compiled_artifacts()
                                     or (isinstance(raw, dict) and isinstance(raw.get("compiler"), dict)))
                if compiled_evidence:
                    self.add("P1", "PACKAGE_COMPILED_DOWNGRADE", "construction/effective-plan.json",
                             "A package with PRD/MODEL/compiler evidence declares itself legacy.",
                             "Do not downgrade a compiled package; restore the compiler marker or rebuild through the compiler.")
            self.checked.append("compiler-sources")
            return
        marker_bad = []
        if str(compiler.get("generated_by") or "") != "build_plan.py":
            marker_bad.append("generated_by")
        if str(compiler.get("scope") or "") != "PLAN_BINDING_ONLY":
            marker_bad.append("scope")
        if compiler.get("package_verify_required") is not True:
            marker_bad.append("package_verify_required")
        if not str(compiler.get("compiler_version") or ""):
            marker_bad.append("compiler_version")
        if not str(compiler.get("model_decision") or ""):
            marker_bad.append("model_decision")
        if not str(compiler.get("model_applicability_digest") or ""):
            marker_bad.append("model_applicability_digest")
        if marker_bad:
            self.add("P1", "PLAN_COMPILER_INVALID", "construction/effective-plan.json",
                     f"Compiler marker is incomplete: {marker_bad}.",
                     "Recompile the plan with build_plan.py; do not hand-write compiler fields.")
        source_id, prd_source = self.source_index_doc("PRD")
        if prd_source is not None:
            prd_path = build_source_index.index_path(self.root, source_id)
            prd_doc = build_source_index.plan_view(prd_source, "PRD")
        else:
            prd_path = self.root / "EXECUTION/PRD_INDEX.json"
            prd_doc = load(prd_path, {}) or {}
        mapping_path = self.root / "construction/PLAN_MAPPING.json"
        cognition = load(self.root / "MODEL/COGNITION.json", {}) or {}
        prd_meta = prd_doc.get("prd") if isinstance(prd_doc.get("prd"), dict) else {}
        prd_rel = str(prd_meta.get("path") or "")
        source_path = (Path(prd_rel) if Path(prd_rel).is_absolute() else self.root / prd_rel) if prd_rel else None
        source_sha = ""
        if source_path is not None and source_path.is_file():
            source_text = source_path.read_text(encoding="utf-8-sig")
            source_sha = "sha256:" + hashlib.sha256(source_text.encode("utf-8")).hexdigest()
        if str(compiler.get("prd_source_sha256") or "") != source_sha:
            self.add("P1", "PLAN_PRD_SOURCE_CHANGED", "EXECUTION/PRD_INDEX.json",
                     "PRD source digest differs from the compiled plan.",
                     "Restore the reviewed PRD and recompile the plan.")
        checks = []
        if self.source_mode() != "TECH_DESIGN_ONLY":
            checks.append(("prd_index_sha256", prd_path, "PLAN_PRD_INDEX_CHANGED", "PRD index"))
        checks.append(("mapping_digest", mapping_path, "PLAN_MAPPING_CHANGED", "PLAN_MAPPING.json"))
        for key, path, code, label in checks:
            bound = str(compiler.get(key) or "")
            actual = ("sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()) if path.is_file() else ""
            if not bound or bound != actual:
                self.add("P1", code, str(path.relative_to(self.root)),
                         f"{label} differs from the compiled plan source digest.",
                         "Recompile the plan; do not edit source or plan in place.")
        applicability_doc = load(self.root / "MODEL/APPLICABILITY.json", {}) or {}
        model_na = (str(applicability_doc.get("model_decision") or "").upper()
                    == "NOT_APPLICABLE")
        for key, current, code in (("model_index_digest", cognition.get("index_digest"), "PLAN_MODEL_INDEX_CHANGED"),
                                   ("model_source_digest", cognition.get("source_digest"), "PLAN_MODEL_SOURCE_CHANGED")):
            # A reviewed N/A model has no compiled domain contract. An optional
            # derived index is planning support, not a source change.
            if model_na:
                continue
            if str(compiler.get(key) or "") != str(current or ""):
                self.add("P1", code, "MODEL/COGNITION.json",
                         "MODEL cognition digest differs from the compiled plan.",
                         "Regenerate MODEL/COGNITION.json and recompile the plan.")
        app_bound = str(compiler.get("model_applicability_digest") or "")
        if app_bound:
            app_path = self.root / "MODEL/APPLICABILITY.json"
            app_actual = ("sha256:" + hashlib.sha256(app_path.read_bytes()).hexdigest()
                          if app_path.is_file() else "")
            if app_bound != app_actual:
                self.add("P1", "PLAN_MODEL_APPLICABILITY_CHANGED", "MODEL/APPLICABILITY.json",
                         "MODEL applicability differs from the compiled plan.",
                         "Recompile the plan after the reviewed applicability change.")
        registry_path = self.root / "EXECUTION/SOURCE_REGISTRY.json"
        compiler_mode = str(compiler.get("source_mode") or "")
        source_dir = self.root / "EXECUTION/SOURCE_INDEX"
        uses_source_index = source_dir.is_dir() and any(source_dir.glob("*.json"))
        registry_module = source_registry_v6
        if compiler_mode and not uses_source_index:
            self.add("P1", "SOURCE_INDEX_REQUIRED", "EXECUTION/SOURCE_INDEX",
                     "The compiled plan has a source binding but the canonical SOURCE_INDEX is missing.",
                     "Rebuild the package from SOURCE_INDEX; derived PRD/TECH_DESIGN views are not a source.")
        if registry_path.is_file() or compiler_mode:
            registry = registry_module.load(registry_path) if registry_path.is_file() else None
            if not isinstance(registry, dict):
                self.add("P1", "SOURCE_REGISTRY_MISSING", "EXECUTION/SOURCE_REGISTRY.json",
                         "The plan binds a source registry but the package carries none.",
                         "Rebuild the package with build_plan.py --write and build_onepack.py --write.")
            else:
                problems = registry_module.validate(self.root, registry)
                if problems:
                    self.add("P1", "SOURCE_REGISTRY_INVALID", "EXECUTION/SOURCE_REGISTRY.json",
                             "; ".join(problems[:4]),
                             "Restore the reviewed source registry or recompile from its sources.")
                external_rows, conflict_error = source_conflicts.external_rows(self.root)
                if conflict_error:
                    self.add("P1", conflict_error, "EXECUTION/SOURCE_CONFLICTS.json",
                             "The external conflict ledger is malformed; it must not fail open.",
                             "Rewrite it as {\"conflicts\": [...]} or a single conflict object.")
                for row in external_rows:
                    if str(row.get("status") or "OPEN").upper() == "OPEN":
                        self.add("P1", "SOURCE_CONFLICT_OPEN",
                                 "EXECUTION/SOURCE_CONFLICTS.json",
                                 f"{row.get('conflict_id') or '<conflict>'}: an OPEN source conflict cannot be admitted.",
                                 "Resolve/reject it with an independent adjudicator, then rebuild the registry.")
                if not compiler_mode:
                    self.add("P1", "SOURCE_MODE_UNBOUND", "construction/effective-plan.json",
                             "A source registry exists but the plan carries no source binding.",
                             "Recompile the plan with build_plan.py; do not hand-write the registry.")
                else:
                    if compiler_mode != str(registry.get("mode") or "").upper():
                        self.add("P1", "SOURCE_MODE_CHANGED", "EXECUTION/SOURCE_REGISTRY.json",
                                 f"plan={compiler_mode} registry={registry.get('mode')!r}.",
                                 "Restore the compiled source mode or recompile after the reviewed change.")
                    if (str(compiler.get("package_scope") or "")
                            != str(registry.get("package_scope") or "").upper()):
                        self.add("P1", "SOURCE_SCOPE_CHANGED", "EXECUTION/SOURCE_REGISTRY.json",
                                 "The registry package_scope differs from the compiled plan.",
                                 "Restore the reviewed scope or recompile the plan.")
                    if (str(compiler.get("source_registry_sha256") or "")
                            != registry_module.registry_digest(self.root, registry)):
                        self.add("P1", "SOURCE_REGISTRY_CHANGED", "EXECUTION/SOURCE_REGISTRY.json",
                                 "The source registry differs from the compiled plan.",
                                 "Recompile the plan; do not edit the registry in place.")
                    if (dict(compiler.get("source_digests") or {})
                            != registry_module.source_digests(registry)):
                        self.add("P1", "SOURCE_DIGEST_CHANGED", "EXECUTION/SOURCE_REGISTRY.json",
                                 "Source digests differ from the compiled plan.",
                                 "Restore the frozen sources or recompile the plan.")
                    bound_indexes = compiler.get("source_index_digests") if isinstance(
                        compiler.get("source_index_digests"), dict) else {}
                    kind_by_id = {str(row.get("id")): str(row.get("kind") or "").upper()
                                  for row in registry.get("sources") or [] if isinstance(row, dict)}
                    for sid, bound in bound_indexes.items():
                        rel = f"EXECUTION/SOURCE_INDEX/{sid}.json"
                        actual_index = ("sha256:" + hashlib.sha256(
                            (self.root / rel).read_bytes()).hexdigest()
                            if rel and (self.root / rel).is_file() else "")
                        if str(bound) != actual_index:
                            self.add("P1", "PLAN_SOURCE_INDEX_CHANGED", str(rel or sid),
                                     f"{sid}: source index differs from the compiled plan.",
                                     "Rebuild the ledger or recompile the plan.")
                    if compiler_mode == "DUAL":
                        bind_path = self.root / "EXECUTION/SOURCE_BINDINGS.json"
                        bind_doc = load(bind_path, None) if bind_path.is_file() else None
                        actual_bind = ("" if not isinstance(bind_doc, dict) else
                                       "sha256:" + hashlib.sha256(
                                           (json.dumps(bind_doc, ensure_ascii=False,
                                                       indent=2) + "\n").encode("utf-8")).hexdigest())
                        if (str(compiler.get("source_bindings_sha256") or "") != actual_bind):
                            self.add("P1", "SOURCE_BINDINGS_CHANGED", "EXECUTION/SOURCE_BINDINGS.json",
                                     "DUAL bindings differ from the compiled plan.",
                                     "Recompile the plan; do not edit bindings in place.")
        self.checked.append("compiler-sources")

    def check_plan_binding(self):
        if not self.generated:
            self._skip("non-generated package")
            self.checked.append("plan-binding")
            return
        problem = self.plan_binding_problem()
        if problem:
            self.add("P1", "PLAN_CONTENT_DRIFT", ".", problem,
                     "Recompile with build_onepack; do not edit the compiled plan or delete plan requirements.")
        if not (self.root / "state/RUN.json").is_file():
            _starts, plan_tasks = self.detect()
            tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
            ledger_by = {str(t.get("task_id")): t for t in (tasks_doc.get("tasks") or [])
                         if isinstance(t, dict)}
            for plan_task in plan_tasks:
                ledger = ledger_by.get(str(plan_task.get("task_id")))
                if not ledger:
                    continue
                fields = ["write_paths", "test_paths", "acceptance_ids",
                          "quality_selection", "review_roles"]
                policy = str(plan_task.get("tdd_case_policy")
                             or ledger.get("tdd_case_policy") or "OFF").upper()
                if policy != "OFF":
                    fields += ["tdd_case_policy", "tdd_cases", "test_matrix",
                               "tdd_cases_overflow"]
                for field in fields:
                    if not _binding_pair_equal(plan_task, ledger, field):
                        self.add("P1", "TASK_PLAN_FIELD_DRIFT", str(plan_task.get("task_id")),
                                 f"{field} differs between the compiled plan and EXECUTION/TASKS.json.",
                                 "Rebuild the ledger from the plan; do not delete Task requirements.")
        self.checked.append("plan-binding")

    def _start_scopes(self, sid: str) -> list[str]:
        starts, tasks = self.detect()
        start = next((s for s in starts if s["start_id"] == sid), None)
        if not start:
            return []
        members = [t for t in tasks if t["task_id"] in (start.get("task_ids") or [])
                   or str(t.get("start_id")) == sid]
        scopes = []
        for task in members:
            scopes.extend(str(x) for x in (task.get("write_paths") or []))
            scopes.extend(str(x) for x in (task.get("test_paths") or []))
        return sorted(set(scopes))

    @staticmethod
    def _mutable_path(path: str) -> bool:
        if "__pycache__" in path.split("/") or path.endswith((".pyc", ".pyo")):
            return True
        return path.startswith(("state/", "EXECUTION/", "evidence/", "MANIFEST.sha256", "HANDOFF",
                                "PACKAGE_STATUS.json", "STARTS.md", "START_HERE.md",
                                "PACKAGE_INDEX.md", "DOCUMENT_GRAPH.json",
                                "CURRENT_SPEC/PRD_INDEX.md", "CURRENT_SPEC/TECH_DESIGN_INDEX.md"))

    @staticmethod
    def _glob_match(path: str, pattern: str) -> bool:
        """Match a package-relative path against a plan glob.

        `*` and `?` never cross `/`; `**/` matches zero or more directories;
        a bare `**` matches everything (including `/`).
        """
        out = []
        i = 0
        while i < len(pattern):
            ch = pattern[i]
            if ch == "*" and pattern[i:i + 2] == "**":
                if pattern[i:i + 3] == "**/":
                    out.append("(?:.*/)?")
                    i += 3
                else:
                    out.append(".*")
                    i += 2
            elif ch == "*":
                out.append("[^/]*")
                i += 1
            elif ch == "?":
                out.append("[^/]")
                i += 1
            else:
                out.append(re.escape(ch))
                i += 1
        return re.fullmatch("".join(out), path) is not None

    @classmethod
    def _under_scopes(cls, path: str, scopes: list[str]) -> bool:
        for scope in scopes:
            clean = str(scope).strip()
            if not clean:
                continue
            if any(ch in clean for ch in "*?["):
                if cls._glob_match(path, clean):
                    return True
                continue
            clean = clean.rstrip("/")
            if not clean:
                continue
            if path == clean or path.startswith(clean + "/"):
                return True
        return False

    def _tdd_git_mode(self, plan_task: dict | None) -> str:
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        return str((plan_task or {}).get("tdd_git_mode")
                   or effective.get("tdd_git_mode") or "DIFF_GUARD").upper()

    def _tdd_changed_since_baseline(self, task_run: dict) -> tuple[list[str], str]:
        baseline = task_run.get("baseline") if isinstance(task_run.get("baseline"), dict) else {}
        manifest = self.candidate_manifest()
        base_head = str(baseline.get("head") or "")
        if base_head and str(manifest.get("head") or "") != base_head:
            return [], "TDD_BASELINE_HEAD_MOVED"
        base = {str(row.get("path") or ""): str(row.get("digest") or "")
                for row in (baseline.get("worktree") or []) if isinstance(row, dict)}
        current = {str(row.get("path") or ""): str(row.get("digest") or "")
                   for row in (manifest.get("worktree") or []) if isinstance(row, dict)}
        changed = set(base) ^ set(current)
        changed |= {path for path in set(base) & set(current) if base[path] != current[path]}
        return sorted(path for path in changed if path), ""

    def _tdd_diff_problem(self, task_run: dict, phase: str,
                          plan_task: dict | None, test_files: list[str]) -> str | None:
        if self._tdd_git_mode(plan_task) != "DIFF_GUARD":
            return None
        changed, problem = self._tdd_changed_since_baseline(task_run)
        if problem:
            return problem
        tests = [str(x).replace("\\", "/") for x in
                 (list((plan_task or {}).get("test_paths") or []) + list(test_files or []))]
        writes = [str(x).replace("\\", "/") for x in (plan_task or {}).get("write_paths") or []]

        def test_path(path: str) -> bool:
            return self._under_scopes(path, tests)

        def mutable(path: str) -> bool:
            return self._mutable_path(path) or path.startswith(("build/", "dist/", ".pc/"))

        if phase == "red":
            bad = [path for path in changed if not mutable(path) and not test_path(path)]
            return f"TDD_RED_SOURCE_BEFORE_TEST: {bad[0]}" if bad else None
        if phase == "baseline":
            bad = [path for path in changed if not mutable(path) and not test_path(path)]
            return f"TDD_BASELINE_SOURCE_CHANGED: {bad[0]}" if bad else None
        if phase == "green":
            source = [path for path in changed if not mutable(path) and not test_path(path)]
            if not source:
                return "TDD_GREEN_NO_SOURCE_CHANGE"
            out = [path for path in source if not self._under_scopes(path, writes)]
            return f"TDD_GREEN_OUT_OF_SCOPE: {out[0]}" if out else None
        source = [path for path in changed if not mutable(path) and not test_path(path)]
        out = [path for path in source if not self._under_scopes(path, writes)]
        return f"TDD_REFACTOR_OUT_OF_SCOPE: {out[0]}" if out else None

    def run_freeze(self, write: bool = False, adopt_baseline: bool = False):
        doc = self.load_run()
        if not doc:
            return None, ["RUN_NOT_STARTED"]
        if str(doc.get("status") or "") != "ADMITTED":
            return None, [f"RUN_STATUS: {doc.get('status')}"]
        plan_problem = self.plan_binding_problem()
        if plan_problem:
            return None, [plan_problem]
        admission = self.action_admission(str(doc.get("start_id")), "freeze")
        if admission:
            return None, [admission]
        manifest = self.candidate_manifest()
        scopes = self._start_scopes(str(doc.get("start_id")))
        worktree = [r for r in (manifest.get("worktree") or []) if isinstance(r, dict)]
        outside = [r for r in worktree if not self._under_scopes(str(r.get("path") or ""), scopes)]
        if outside:
            return None, [f"RUN_OUT_OF_SCOPE_PATH: {outside[0].get('path')}"]
        implementation = list(worktree)
        if not implementation:
            return None, ["RUN_NO_IMPLEMENTATION"]
        baseline = doc.get("baseline") if isinstance(doc.get("baseline"), dict) else {}
        baseline_rows = {str(r.get("path")): r.get("digest") for r in (baseline.get("worktree") or [])
                         if isinstance(r, dict)}
        admitted = [r for r in worktree
                    if baseline_rows.get(str(r.get("path"))) != r.get("digest")]
        if not admitted:
            if str(doc.get("baseline_policy")) == "ADOPTED" and adopt_baseline:
                doc["baseline_claimed"] = True
            else:
                return None, ["RUN_NO_ADMITTED_DELTA"]
        claimed_paths = {str(r.get("path")) for r in admitted}
        preexisting_paths = {str(r.get("path")) for r in (doc.get("baseline_preexisting") or [])
                             if isinstance(r, dict)}
        if str(doc.get("baseline_policy")) == "ADOPTED" and adopt_baseline:
            claimed_paths |= preexisting_paths
        _plan_start, plan_members = self._plan_start(str(doc.get("start_id")))
        set_problem = self._task_set_problem(str(doc.get("start_id")), plan_members)
        if set_problem:
            return None, [set_problem]
        for task in plan_members:
            task_scopes = [str(x) for x in (task.get("write_paths") or [])]
            task_scopes += [str(x) for x in (task.get("test_paths") or [])]
            if not task_scopes:
                return None, [f"RUN_TASK_SCOPE_MISSING: {task.get('task_id')}"]
            if not any(self._under_scopes(path, task_scopes) for path in claimed_paths):
                return None, [f"RUN_TASK_SCOPE_UNTOUCHED: {task.get('task_id')}"]
        if (str(doc.get("baseline_policy")) == "ADOPTED"
                or (doc.get("baseline") or {}).get("worktree")):
            claims = {}
            for task in plan_members:
                task_scopes = [str(x) for x in (task.get("write_paths") or [])]
                task_scopes += [str(x) for x in (task.get("test_paths") or [])]
                claims[str(task.get("task_id"))] = sorted(
                    path for path in preexisting_paths if self._under_scopes(path, task_scopes))
            doc["baseline_claims"] = claims
        doc["admitted_delta"] = [str(r.get("path")) for r in admitted]
        doc["status"] = "FROZEN"
        doc["candidate"] = manifest
        doc["changed_from_baseline"] = bool(
            (doc.get("baseline") or {}).get("digest") != manifest.get("digest"))
        doc["frozen_at"] = self._now()
        if write:
            self.save_run(doc)
        return doc, []

    def run_review(self, role: str, verdict: str, reviewer: str, write: bool = False,
                   host_call_ref: str = "", context_id: str = "", reviewer_role: str = ""):
        doc = self.load_run()
        if not doc:
            return None, ["RUN_NOT_STARTED"]
        if str(doc.get("status") or "") != "FROZEN":
            return None, [f"RUN_STATUS: {doc.get('status')}"]
        admission = self.action_admission(str(doc.get("start_id")), "review")
        if admission:
            return None, [admission]
        role = str(role or "").upper()
        verdict = str(verdict or "").upper()
        if role not in {"A", "B"}:
            return None, ["REVIEW_ROLE_INVALID"]
        if verdict not in {"PASS", "REJECT"}:
            return None, ["REVIEW_VERDICT_INVALID"]
        if not str(reviewer or "").strip():
            return None, ["REVIEWER_MISSING"]
        reviews = [r for r in (doc.get("reviews") or []) if isinstance(r, dict)]
        if any(str(r.get("role")) == role for r in reviews):
            return None, [f"REVIEW_ROLE_DUPLICATE: {role}"]
        if any(str(r.get("reviewer") or "").strip().casefold() == reviewer.strip().casefold() for r in reviews):
            return None, ["REVIEWER_NOT_INDEPENDENT"]
        if context_id and any(str(r.get("context_id") or "") == context_id for r in reviews):
            return None, ["REVIEW_CONTEXT_NOT_INDEPENDENT"]
        reviews.append({"role": role, "verdict": verdict, "reviewer": reviewer.strip(),
                        "reviewer_role": str(reviewer_role or "").strip().upper() or
                        ("PRODUCT" if role == "A" else ("ENGINEERING" if role == "B" else role)),
                        "context_id": str(context_id or f"{doc.get('run_id')}:{role}:{reviewer.strip()}"),
                        "host_call_ref": str(host_call_ref or "").strip() or None,
                        "candidate_digest": (doc.get("candidate") or {}).get("digest"),
                        "reviewed_at": self._now()})
        doc["reviews"] = reviews
        if write:
            self.save_run(doc)
        return doc, []

    def run_rework(self, write: bool = False):
        doc = self.load_run()
        if not doc:
            return None, ["RUN_NOT_STARTED"]
        if str(doc.get("status") or "") != "FROZEN":
            return None, [f"RUN_STATUS: {doc.get('status')}"]
        admission = self.action_admission(str(doc.get("start_id")), "rework")
        if admission:
            return None, [admission]
        reviews = [r for r in (doc.get("reviews") or []) if isinstance(r, dict)]
        if not any(str(r.get("verdict") or "").upper() == "REJECT" for r in reviews):
            return None, ["RUN_REWORK_NOT_REQUIRED"]
        history = doc.get("rework_history") if isinstance(doc.get("rework_history"), list) else []
        history.append({"candidate": doc.get("candidate"), "reviews": reviews, "at": self._now()})
        doc["rework_history"] = history
        doc["rework_count"] = _int(doc.get("rework_count"), 0) + 1
        doc["reviews"] = []
        doc["candidate"] = None
        doc["status"] = "ADMITTED"
        doc["reworked_at"] = self._now()
        if write:
            self.save_run(doc)
        return doc, []

    def run_abort(self, reason: str = "USER_ABORT", write: bool = False):
        doc = self.load_run()
        if not doc:
            return None, ["RUN_NOT_STARTED"]
        if str(doc.get("status") or "") not in {"ADMITTED", "FROZEN", "CLOSED_CLAIMED"}:
            return None, [f"RUN_STATUS: {doc.get('status')}"]
        if str(doc.get("status") or "") == "CLOSED_CLAIMED":
            starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
            for start in starts_doc.get("starts") or []:
                if isinstance(start, dict) and str(start.get("start_id")) == str(doc.get("start_id")):
                    start["start_status"] = "PLANNED"
                    start["claim_aborted_at"] = self._now()
            if write:
                atomic_text(self.root / "EXECUTION/STARTS.json",
                            json.dumps(starts_doc, ensure_ascii=False, indent=2) + "\n")
        doc["status"] = "ABORTED"
        doc["abort_reason"] = str(reason or "USER_ABORT")[:200]
        doc["closed_at"] = self._now()
        chain = self.load_chain_state()
        if (isinstance(chain, dict) and str(chain.get("status")) == "RUNNING"
                and str(chain.get("current")) == str(doc.get("start_id"))):
            chain["status"] = "PAUSED"
            chain["stop_reason"] = "ABORTED"
            chain["updated_at"] = self._now()
            if write:
                self.save_chain_state(chain)
        if write:
            self.save_run(doc)
        return doc, []

    def run_commit(self, sha: str, write: bool = False):
        doc = self.load_run()
        if not doc:
            return None, ["RUN_NOT_STARTED"]
        if str(doc.get("status") or "") != "FROZEN":
            return None, [f"RUN_STATUS: {doc.get('status')}"]
        admission = self.action_admission(str(doc.get("start_id")), "commit")
        if admission:
            return None, [admission]
        reviews = {str(r.get("role")): r for r in (doc.get("reviews") or []) if isinstance(r, dict)}
        if set(reviews) != {"A", "B"} or any(str(reviews[k].get("verdict")) != "PASS" for k in ("A", "B")):
            return None, ["RUN_REVIEWS_INCOMPLETE"]
        if str(reviews["A"].get("reviewer") or "").strip().casefold() == str(reviews["B"].get("reviewer") or "").strip().casefold():
            return None, ["REVIEWER_NOT_INDEPENDENT"]
        try:
            head = self._git("rev-parse", "HEAD").strip()
            tree = self._git("rev-parse", f"{sha}^{{tree}}").strip()
            self._git("cat-file", "-e", f"{sha}^{{commit}}")
        except Exception as exc:
            return None, [f"COMMIT_NOT_FOUND: {exc}"]
        if head != sha:
            return None, ["RUN_COMMIT_NOT_HEAD"]
        if doc.get("admission_path"):
            _adm_rel, committed_admission = self._committed_admission(doc, sha)
            if not committed_admission:
                return None, ["RUN_ADMISSION_NOT_COMMITTED"]
        baseline_head = str((doc.get("baseline") or {}).get("head") or "")
        if not baseline_head or sha == baseline_head:
            return None, ["RUN_COMMIT_NO_NEW_COMMIT"]
        try:
            self._git("merge-base", "--is-ancestor", baseline_head, sha)
        except Exception:
            return None, ["RUN_COMMIT_BASELINE_STALE"]
        frozen = doc.get("candidate") if isinstance(doc.get("candidate"), dict) else {}
        frozen_rows = [r for r in (frozen.get("worktree") or []) if isinstance(r, dict)]
        current = self.candidate_manifest()
        if current.get("build_inputs") != frozen.get("build_inputs"):
            return None, ["RUN_BUILD_INPUTS_CHANGED"]
        if (current.get("runtime") != frozen.get("runtime")
                or current.get("runtime_actual") != frozen.get("runtime_actual")):
            return None, ["RUN_RUNTIME_CHANGED"]
        frozen_paths = {str(r.get("path")) for r in frozen_rows}
        extra = [r for r in (current.get("worktree") or [])
                 if isinstance(r, dict) and r.get("path") not in frozen_paths and r.get("digest") != "DELETED"]
        if extra:
            return None, [f"RUN_CANDIDATE_CHANGED: {extra[0].get('path')}"]
        try:
            self._git("diff", "--quiet", sha, "--")
        except Exception:
            return None, ["RUN_COMMIT_DIRTY"]
        for row in (frozen.get("worktree") or []):
            path = str(row.get("path") or "")
            git_path = str(row.get("git_path") or path)
            digest = str(row.get("digest") or "")
            if not path:
                continue
            live = self.root / path
            if digest == "DELETED":
                if live.exists():
                    return None, [f"RUN_CANDIDATE_CHANGED: {path}"]
                try:
                    self._git("cat-file", "-e", f"{sha}:{git_path}")
                except Exception:
                    continue
                return None, [f"RUN_COMMIT_NOT_DELETED: {path}"]
            if digest.startswith("link:"):
                if not live.is_symlink() or "link:" + os.readlink(live) != digest:
                    return None, [f"RUN_CANDIDATE_CHANGED: {path}"]
                try:
                    blob = self._git_bytes("cat-file", "blob", f"{sha}:{git_path}").decode("utf-8", "replace")
                except Exception:
                    return None, [f"RUN_COMMIT_MISSING_CANDIDATE: {path}"]
                if blob != digest[len("link:"):]:
                    return None, [f"RUN_COMMIT_LINK_MISMATCH: {path}"]
                continue
            if not live.is_file() or "sha256:" + hashlib.sha256(live.read_bytes()).hexdigest() != digest:
                return None, [f"RUN_CANDIDATE_CHANGED: {path}"]
            try:
                blob = self._git_bytes("cat-file", "blob", f"{sha}:{git_path}")
            except Exception:
                return None, [f"RUN_COMMIT_MISSING_CANDIDATE: {path}"]
            if "sha256:" + hashlib.sha256(blob).hexdigest() != digest:
                return None, [f"RUN_COMMIT_MISSING_CANDIDATE: {path}"]
        try:
            raw_diff = self._git("diff", "--name-status", "-z", baseline_head, sha, "--")
        except Exception as exc:
            return None, [f"RUN_COMMIT_DIFF_UNREADABLE: {exc}"]
        diff_parts = raw_diff.split("\0")
        diff_paths = set()
        i = 0
        while i < len(diff_parts):
            status = diff_parts[i]
            if not status:
                i += 1
                continue
            if i + 1 >= len(diff_parts):
                break
            if status[:1] in {"R", "C"}:
                if i + 2 >= len(diff_parts):
                    break
                path = diff_parts[i + 2]
                i += 3
            else:
                path = diff_parts[i + 1]
                i += 2
            prefix = self._git("rev-parse", "--show-prefix").strip()
            rel = path[len(prefix):] if prefix and path.startswith(prefix) else path
            if not self._mutable_path(rel):
                diff_paths.add(rel)
        expected = {str(r.get("path")) for r in frozen_rows}
        if diff_paths != expected:
            return None, [f"RUN_COMMIT_CANDIDATE_SET: extra={sorted(diff_paths - expected)[:4]} missing={sorted(expected - diff_paths)[:4]}"]
        doc["commit"] = {"sha": sha, "tree": tree, "committed_at": self._now()}
        doc["status"] = "COMMITTED"
        if write:
            self.save_run(doc)
        return doc, []

    def _run_member_tasks(self, doc: dict) -> list[dict]:
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        sid = str(doc.get("start_id"))
        return [t for t in (tasks_doc.get("tasks") or [])
                if isinstance(t, dict) and str(t.get("start_id")) == sid]

    @staticmethod
    def _run_identity(doc: dict) -> dict:
        candidate = doc.get("candidate") if isinstance(doc.get("candidate"), dict) else {}
        commit = doc.get("commit") if isinstance(doc.get("commit"), dict) else {}
        return {
            "run_id": str(doc.get("run_id") or ""),
            "start_id": str(doc.get("start_id") or ""),
            "candidate_digest": str(candidate.get("digest") or ""),
            "commit_sha": str(commit.get("sha") or ""),
            "commit_tree": str(commit.get("tree") or ""),
        }

    def _derive_task_review_record(self, task_id: str, doc: dict, identity: dict) -> dict:
        """Bind the RUN's same-candidate A/B review to a Task.

        The RUN reviews are the review of record for every Task in the START
        candidate. Deriving a Task view avoids mechanically stacking a second
        A/B pair; the host may instead supply EXECUTION/REVIEW_RECEIPTS.json.
        """
        reviews = {str(r.get("role")): r for r in (doc.get("reviews") or []) if isinstance(r, dict)}
        rows = []
        for role, stage in (("A", "SPEC_COMPLIANCE"), ("B", "CODE_QUALITY")):
            review = reviews.get(role) or {}
            rows.append({
                "review_id": f"{identity['run_id']}-{role}",
                "stage": stage,
                "reviewer": review.get("reviewer"),
                "reviewer_role": review.get("reviewer_role") or ("PRODUCT" if role == "A" else "ENGINEERING"),
                "role_class": role,
                "context_id": review.get("context_id") or f"{identity['run_id']}:{role}:{review.get('reviewer')}",
                "run_id": f"{identity['run_id']}:{role}",
                "candidate_tree": identity["candidate_digest"],
                "host_call_ref": review.get("host_call_ref"),
                "verdict": review.get("verdict"),
                "source": "RUN_AB_REVIEW",
            })
        for role, review in reviews.items():
            if role in {"A", "B"}:
                continue
            rows.append({
                "review_id": f"{identity['run_id']}-{role}",
                "stage": f"{role}_REVIEW",
                "reviewer": review.get("reviewer"),
                "role": role,
                "reviewer_role": review.get("reviewer_role") or role,
                "role_class": role,
                "checklist": list(review.get("checklist") or []),
                "context_id": review.get("context_id") or f"{identity['run_id']}:{role}:{review.get('reviewer')}",
                "run_id": f"{identity['run_id']}:{role}",
                "candidate_tree": identity["candidate_digest"],
                "host_call_ref": review.get("host_call_ref"),
                "verdict": review.get("verdict"),
                "summary": review.get("summary") or "",
                "evidence_digest": review.get("evidence_digest") or "",
                "source": "RUN_SPECIALIST_REVIEW",
            })
        return {"task_id": task_id, "candidate_tree": identity["candidate_digest"],
                "source": "RUN_AB_REVIEW", "run_id": identity["run_id"], "reviews": rows}

    def _task_gate(self, task: dict, doc: dict, identity: dict):
        task_id = str(task.get("task_id"))
        gate = execution_gate.Gate(self.root)
        _plan_start, plan_members = self._plan_start(identity["start_id"])
        plan_task = next((t for t in plan_members if str(t.get("task_id")) == task_id), {})
        # Requirements (acceptance ids, quality selection, reviewer roles,
        # scopes) come from the compiled plan; execution facts come from the
        # mutable Task ledger.
        view = dict(plan_task) if plan_task else {}
        for key in ("status", "candidate_tree", "commit_sha", "commit_tree", "commit_candidate",
                    "evidence_refs", "evidence_id", "run_id", "result", "completed_at",
                    "reviewed_at", "review_refs", "done_receipt", "status_source", "verified_at",
                    "builder_id", "builder_session_id", "builder"):
            if key in task:
                view[key] = task[key]
        view.update({
            "status": "DONE",
            "candidate_tree": identity["candidate_digest"],
            "commit_sha": identity["commit_sha"],
            "commit_tree": identity["commit_tree"],
            "commit_candidate": identity["candidate_digest"],
        })
        gate.task_by[task_id] = view
        if not any(str(r.get("task_id")) == task_id for r in gate.review_records):
            gate.review_records.append(self._derive_task_review_record(task_id, doc, identity))
        return gate, view

    def _admission_for_run_id(self, run_id: str) -> dict | None:
        adm_dir = self.root / "EXECUTION/ADMISSIONS"
        if not adm_dir.is_dir() or not run_id:
            return None
        for path in sorted(adm_dir.glob("*.json")):
            data = load(path, None)
            if isinstance(data, dict) and str(data.get("run_id")) == str(run_id):
                body = {k: v for k, v in data.items() if k != "digest"}
                if canonical_digest(body) == str(data.get("digest")):
                    return data
        return None

    def _committed_admission(self, doc: dict, sha: str | None = None) -> tuple[str, dict | None]:
        commit_sha = sha or str((doc.get("commit") or {}).get("sha") or "")
        if not commit_sha:
            return "", None
        run_id = str(doc.get("run_id") or "")
        expected = f"EXECUTION/ADMISSIONS/{re.sub(r'[^A-Za-z0-9_.-]+', '-', run_id)}.json"
        candidates = []
        for rel in (str(doc.get("admission_path") or ""), expected):
            if rel and rel not in candidates:
                candidates.append(rel)
        for rel in candidates:
            try:
                raw = self._git_bytes("cat-file", "blob", f"{commit_sha}:{rel}")
            except Exception:
                continue
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                return rel, None
            if not isinstance(data, dict):
                return rel, None
            body = {k: v for k, v in data.items() if k != "digest"}
            if canonical_digest(body) != str(data.get("digest")):
                return rel, None
            return rel, data
        return expected, None

    def _load_admission(self, doc: dict) -> dict | None:
        rel = str(doc.get("admission_path") or "")
        if not rel:
            return None
        path = (self.root / rel).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError:
            return None
        data = load(path, None)
        if not isinstance(data, dict):
            return None
        body = {k: v for k, v in data.items() if k != "digest"}
        if canonical_digest(body) != str(data.get("digest")):
            return None
        if str(data.get("run_id")) != str(doc.get("run_id")):
            return None
        if str(doc.get("admission_digest") or "") != str(data.get("digest")):
            return None
        return data

    def _baseline_claims_problem(self, doc: dict, plan_members: list[dict],
                                 baseline: dict | None = None) -> str | None:
        baseline = baseline if isinstance(baseline, dict) else (
            doc.get("baseline") if isinstance(doc.get("baseline"), dict) else {})
        preexisting = {str(r.get("path")) for r in (baseline.get("worktree") or [])
                       if isinstance(r, dict)}
        if not preexisting:
            return None
        claims = doc.get("baseline_claims") if isinstance(doc.get("baseline_claims"), dict) else {}
        if not claims:
            return "RUN_BASELINE_CLAIMS_MISSING: adopted baseline has no per-Task claim map"
        for plan_task in plan_members:
            tid = str(plan_task.get("task_id"))
            claimed = claims.get(tid) if isinstance(claims.get(tid), list) else []
            if not claimed or not set(map(str, claimed)) <= preexisting:
                return f"RUN_BASELINE_CLAIMS_INVALID: {tid}"
        return None

    def _task_evidence_binding(self, task: dict, plan_task: dict | None = None) -> dict:
        """Per-Task evidence identity; later Tasks' records do not invalidate it."""
        task_id = str(task.get("task_id"))
        binding = {}
        allowed_cases = {str(x) for x in (plan_task or task).get("acceptance_ids") or []}
        records, _ = evidence_check.load_records(self.root)
        for row in records:
            if str(row.get("task_id")) != task_id:
                continue
            case = str(row.get("case_id") or row.get("gate_id") or "")
            if allowed_cases and case and case not in allowed_cases:
                # START integration evidence may carry the first Task's id;
                # it belongs to the START gate, not this Task's DONE receipt.
                continue
            eid = str(row.get("evidence_id") or "")
            if eid:
                binding[f"evidence:{eid}"] = canonical_digest(row)
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gates = {str(g.get("gate_id") or g.get("acceptance_id")): g
                 for g in (acc.get("gates") or []) if isinstance(g, dict)}
        for aid in (plan_task or task).get("acceptance_ids") or []:
            row = gates.get(str(aid))
            if row:
                binding[f"gate:{aid}"] = canonical_digest(row)
        cov = load(self.root / "EXECUTION/COVERAGE.json", {}) or {}
        for row in cov.get("requirements") or []:
            if isinstance(row, dict) and str(row.get("task_id")) == task_id:
                sid = str(row.get("source_id") or row.get("statement_id") or "")
                if sid:
                    binding[f"coverage:{sid}"] = canonical_digest(row)
        return binding

    def _task_first_receipt_problem(self, task_run: dict) -> str | None:
        """Task-first DONE is only legal with the receipt task-done wrote."""
        task_id = str(task_run.get("task_id") or "")
        rel = str(task_run.get("done_receipt") or "")
        if not rel:
            return f"TASK_DONE_RECEIPT_MISSING: {task_id}"
        path = (self.root / rel).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError:
            return f"TASK_DONE_RECEIPT_INVALID: {task_id}"
        data = load(path, {}) if path.is_file() else {}
        if not isinstance(data, dict) or not data:
            return f"TASK_DONE_RECEIPT_MISSING: {task_id}"
        body = {k: v for k, v in data.items() if k != "receipt_digest"}
        if str(data.get("kind")) != "TASK_DONE_GATE" \
                or not data.get("receipt_digest") \
                or canonical_digest(body) != str(data.get("receipt_digest")):
            return f"TASK_DONE_RECEIPT_INVALID: {task_id}"
        commit = task_run.get("commit") if isinstance(task_run.get("commit"), dict) else {}
        if (str(data.get("task_id")) != task_id
                or str(data.get("start_id")) != str(task_run.get("start_id"))
                or str(data.get("commit_sha")) != str(commit.get("sha") or "")
                or str(data.get("candidate_digest")) != str(
                    (task_run.get("candidate") or {}).get("digest") or "")):
            return f"TASK_DONE_RECEIPT_STALE: {task_id}"
        gate_result = data.get("gate_result") if isinstance(data.get("gate_result"), dict) else {}
        if str(gate_result.get("result")) != "PASS":
            return f"TASK_DONE_RECEIPT_INVALID: {task_id}"
        if str(data.get("task_evidence_digest") or "") != str(task_run.get("evidence_digest") or ""):
            return f"TASK_DONE_RECEIPT_STALE: {task_id}"
        return None

    def _task_receipt_problem(self, task: dict, doc: dict, identity: dict) -> str | None:
        task_id = str(task.get("task_id"))
        holder = task.get("done_receipt")
        rel = str(holder.get("path") or "") if isinstance(holder, dict) else str(holder or "")
        if not rel:
            return "TASK_DONE_RECEIPT_MISSING"
        receipts = doc.get("task_receipts") if isinstance(doc.get("task_receipts"), dict) else {}
        run_row = receipts.get(task_id) if isinstance(receipts.get(task_id), dict) else {}
        if not run_row:
            return "TASK_DONE_RECEIPT_MISSING"
        if run_row.get("path") and str(run_row.get("path")) != rel:
            return "TASK_DONE_RECEIPT_STALE"
        path = (self.root / rel).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError:
            return "TASK_DONE_RECEIPT_INVALID"
        if not path.is_file():
            return "TASK_DONE_RECEIPT_MISSING"
        data = load(path, {})
        if not isinstance(data, dict):
            return "TASK_DONE_RECEIPT_INVALID"
        body = {k: v for k, v in data.items() if k != "receipt_digest"}
        if not data.get("receipt_digest") or canonical_digest(body) != str(data.get("receipt_digest")):
            return "TASK_DONE_RECEIPT_INVALID"
        if (str(data.get("task_id")) != task_id
                or str(data.get("start_id")) != identity["start_id"]
                or str(data.get("run_id")) != identity["run_id"]
                or str(data.get("candidate_digest")) != identity["candidate_digest"]
                or str(data.get("commit_sha")) != identity["commit_sha"]
                or str(data.get("commit_tree")) != identity["commit_tree"]):
            return "TASK_DONE_RECEIPT_STALE"
        if run_row and str(run_row.get("digest")) != str(data.get("receipt_digest")):
            return "TASK_DONE_RECEIPT_STALE"
        record_digest = canonical_digest({k: v for k, v in task.items() if k != "done_receipt"})
        if str(data.get("task_record_digest")) != record_digest:
            return "TASK_DONE_RECEIPT_STALE"
        _plan_start, plan_members = self._plan_start(identity["start_id"])
        plan_task = next((t for t in plan_members
                          if str(t.get("task_id")) == task_id), None)
        expected = self._task_evidence_binding(task, plan_task)
        if data.get("task_evidence_digests") != expected:
            return "TASK_DONE_RECEIPT_STALE"
        gate_result = data.get("gate_result") if isinstance(data.get("gate_result"), dict) else {}
        if str(gate_result.get("result")) != "PASS":
            return "TASK_DONE_RECEIPT_INVALID"
        return None

    # ---------- Task-first lifecycle (R6) ----------

    def _task_run_path(self, task_id: str) -> Path:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(task_id))
        return self.root / "state/TASK_RUNS" / f"{safe}.json"

    def load_task_run(self, task_id: str) -> dict:
        data = load(self._task_run_path(task_id), {}) or {}
        return data if isinstance(data, dict) else {}

    def _save_task_run(self, task_id: str, doc: dict) -> None:
        path = self._task_run_path(task_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_text(path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n")

    def _task_scope(self, task_id: str) -> tuple[dict | None, list[str], str | None]:
        starts, _tasks = self.detect()
        for start in starts:
            plan_start, members = self._plan_start(str(start.get("start_id")))
            task = next((t for t in members if str(t.get("task_id")) == str(task_id)), None)
            if task is not None:
                scopes = [str(x) for x in (task.get("write_paths") or [])]
                scopes += [str(x) for x in (task.get("test_paths") or [])]
                return task, scopes, str(start.get("start_id"))
        return None, [], None

    def _task_review_record(self, task_id: str, task_run: dict) -> dict:
        rows = []
        for role, stage in (("A", "SPEC_COMPLIANCE"), ("B", "CODE_QUALITY")):
            review = next((r for r in (task_run.get("reviews") or [])
                           if isinstance(r, dict) and str(r.get("role")) == role), None)
            if not review:
                continue
            row = {
                "review_id": f"{task_run.get('run_id')}-{role}",
                "stage": stage, "reviewer": review.get("reviewer"),
                "reviewer_role": review.get("reviewer_role") or
                ("PRODUCT" if role == "A" else "ENGINEERING"),
                "role_class": role,
                "context_id": review.get("context_id"),
                "run_id": f"{task_run.get('run_id')}:{role}",
                "candidate_tree": task_run.get("candidate", {}).get("digest"),
                "reviewer_checkout": review.get("reviewer_checkout"),
                "reviewer_head": review.get("reviewer_head"),
                "reviewer_tree": review.get("reviewer_tree") or
                                 task_run.get("candidate", {}).get("digest"),
                "host_call_ref": review.get("host_call_ref"),
                "verdict": review.get("verdict"),
                "summary": review.get("summary") or "",
                "findings": review.get("findings") or [],
                "round": review.get("round") or task_run.get("review_round") or 1,
                "evidence_digest": review.get("evidence_digest") or "",
                "host_receipt_path": review.get("host_receipt_path"),
                "host_receipt_digest": review.get("host_receipt_digest"),
                "host_receipt_sha256": review.get("host_receipt_sha256"),
                "invocation_id": review.get("invocation_id"),
                "source": "TASK_RUN_AB_REVIEW",
            }
            row["review_digest"] = execution_gate.review_content_digest(row)
            rows.append(row)
        for review in task_run.get("reviews") or []:
            if not isinstance(review, dict):
                continue
            role = str(review.get("role") or "")
            if role in {"A", "B"}:
                continue
            row = {
                "review_id": f"{task_run.get('run_id')}-{role}",
                "stage": f"{role}_REVIEW", "reviewer": review.get("reviewer"),
                "role": role,
                "reviewer_role": review.get("reviewer_role") or role,
                "role_class": role,
                "checklist": list(review.get("checklist") or []),
                "context_id": review.get("context_id"),
                "run_id": f"{task_run.get('run_id')}:{role}",
                "candidate_tree": task_run.get("candidate", {}).get("digest"),
                "reviewer_checkout": review.get("reviewer_checkout"),
                "reviewer_head": review.get("reviewer_head"),
                "reviewer_tree": review.get("reviewer_tree") or
                                 task_run.get("candidate", {}).get("digest"),
                "host_call_ref": review.get("host_call_ref"),
                "verdict": review.get("verdict"),
                "summary": review.get("summary") or "",
                "findings": review.get("findings") or [],
                "round": review.get("round") or task_run.get("review_round") or 1,
                "evidence_digest": review.get("evidence_digest") or "",
                "source": "TASK_RUN_SPECIALIST_REVIEW",
            }
            row["review_digest"] = execution_gate.review_content_digest(row)
            rows.append(row)
        return {"task_id": str(task_id), "candidate_tree": task_run.get("candidate", {}).get("digest"),
                "source": "TASK_RUN_AB_REVIEW", "run_id": task_run.get("run_id"),
                "reviews": rows}

    def _write_task_review_receipt(self, task_id: str, task_run: dict) -> None:
        rows = [r for r in (task_run.get("reviews") or []) if isinstance(r, dict)]
        if not {"A", "B"} <= {str(r.get("role")) for r in rows}:
            return
        path = self.root / "EXECUTION/REVIEW_RECEIPTS.json"
        doc = load(path, {}) or {}
        if not isinstance(doc, dict):
            doc = {}
        tasks = [r for r in (doc.get("tasks") or []) if isinstance(r, dict)
                 and str(r.get("task_id")) != str(task_id)]
        tasks.append(self._task_review_record(task_id, task_run))
        doc["tasks"] = tasks
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_text(path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n")

    def _task_evidence_digest(self, task_id: str) -> str:
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        integration_ids = {str(s.get("integration_acceptance_id"))
                           for s in (effective.get("starts") or [])
                           if isinstance(s, dict) and s.get("integration_acceptance_id")}
        plan_task, _scopes, _sid = self._task_scope(str(task_id))
        task_gate_ids = {str(x) for x in ((plan_task or {}).get("acceptance_ids") or [])}
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gate_evidence = {str(g.get("evidence_id")) for g in (acc.get("gates") or [])
                         if isinstance(g, dict)
                         and str(g.get("gate_id") or g.get("acceptance_id")) in task_gate_ids
                         and g.get("evidence_id")}
        records, _ = evidence_check.load_records(self.root)
        rows = [r for r in records
                if str(r.get("task_id")) == str(task_id)
                and (str(r.get("case_id") or r.get("gate_id")) not in integration_ids
                     or str(r.get("evidence_id")) in gate_evidence)]
        rows.sort(key=lambda r: str(r.get("evidence_id") or ""))
        return canonical_digest(rows)

    def _precommit_receipt_problem(self, task_id: str, task_run: dict) -> str | None:
        """Re-read the formal precommit receipt instead of trusting a summary."""
        pre = task_run.get("precommit") if isinstance(task_run.get("precommit"), dict) else {}
        rel = str(pre.get("path") or "")
        if not rel:
            return "TASK_PRECOMMIT_RECEIPT_MISSING"
        path = (self.root / rel).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError:
            return "TASK_PRECOMMIT_RECEIPT_PATH_ESCAPE"
        if not path.is_file():
            return "TASK_PRECOMMIT_RECEIPT_MISSING"
        if pre.get("receipt_sha256") and file_digest(path) != str(pre.get("receipt_sha256")):
            return "TASK_PRECOMMIT_RECEIPT_TAMPERED"
        receipt = load(path, None)
        if not isinstance(receipt, dict):
            return "TASK_PRECOMMIT_RECEIPT_INVALID"
        if str(receipt.get("kind")) != "TASK_PRECOMMIT_GATE" or str(receipt.get("task_id")) != task_id:
            return "TASK_PRECOMMIT_RECEIPT_INVALID"
        declared = str(receipt.get("receipt_digest") or "")
        actual = canonical_digest({k: v for k, v in receipt.items() if k != "receipt_digest"})
        if not declared or declared != actual:
            return "TASK_PRECOMMIT_RECEIPT_TAMPERED"
        if declared != str(pre.get("receipt_digest") or ""):
            return "TASK_PRECOMMIT_RECEIPT_MISMATCH"
        for key in ("candidate_digest", "evidence_digest", "review_digest", "changed_paths"):
            if receipt.get(key) != pre.get(key):
                return f"TASK_PRECOMMIT_RECEIPT_MISMATCH: {key}"
        gate_result = receipt.get("gate_result") if isinstance(receipt.get("gate_result"), dict) else {}
        if str(gate_result.get("result") or "").upper() != "PASS":
            return "TASK_PRECOMMIT_RECEIPT_NOT_PASS"
        return None

    def _persisted_review_problem(self, task_id: str, task_run: dict) -> str | None:
        path = self.root / "EXECUTION/REVIEW_RECEIPTS.json"
        doc = load(path, {}) or {}
        rows = [r for r in (doc.get("tasks") or doc.get("records") or []) if isinstance(r, dict)]
        persisted = next((r for r in rows if str(r.get("task_id")) == str(task_id)), None)
        if not persisted:
            return "TASK_REVIEW_RECEIPT_MISSING"
        expected = self._task_review_record(task_id, task_run)
        got = {str(r.get("role_class") or r.get("stage") or ""): r
               for r in (persisted.get("reviews") or []) if isinstance(r, dict)}
        want = {str(r.get("role_class") or r.get("stage") or ""): r
                for r in (expected.get("reviews") or []) if isinstance(r, dict)}
        fields = ("reviewer", "reviewer_role", "context_id", "candidate_tree", "verdict",
                  "summary", "evidence_digest", "review_digest", "host_call_ref")
        for key in sorted(set(got) | set(want)):
            if key not in got or key not in want:
                return f"TASK_REVIEW_RECEIPT_MISMATCH: {key}"
            for field in fields:
                if got[key].get(field) != want[key].get(field):
                    return f"TASK_REVIEW_RECEIPT_MISMATCH: {key}.{field}"
        return None

    def _commit_superseded_safe(self, task_id: str, sha: str, head: str) -> bool:
        """True when a Task commit is an ancestor of HEAD and its files are untouched.

        A Task committed before a later Task keeps its evidence; the only thing
        that changed is HEAD. That is not a reason to strand the earlier Task.
        If a later commit touched the Task's write/test paths, the evidence is
        stale and the caller must rework instead.
        """
        if not sha or not head or sha == head:
            return False
        try:
            self._git("merge-base", "--is-ancestor", sha, head)
        except Exception:  # noqa: BLE001
            return False
        plan_task, _scopes, _sid = self._task_scope(task_id)
        paths = ([str(x) for x in (plan_task or {}).get("write_paths") or []]
                 + [str(x) for x in (plan_task or {}).get("test_paths") or []])
        if not paths:
            return False
        try:
            changed = self._git("diff", "--name-only", sha, head, "--", *paths).strip()
        except Exception:  # noqa: BLE001
            return False
        return not changed

    def _task_first_gate(self, task_id: str, task_run: dict, commit: dict,
                         status: str) -> tuple[dict, dict]:
        plan_task, _scopes, _sid = self._task_scope(task_id)
        view = dict(plan_task or {})
        view.update({
            "status": status,
            "candidate_tree": task_run.get("candidate", {}).get("digest"),
            "commit_sha": commit.get("sha"),
            "commit_tree": commit.get("tree"),
            "commit_candidate": task_run.get("candidate", {}).get("digest"),
        })
        gate = execution_gate.Gate(self.root)
        gate.strict_evidence = True
        gate.package_strict = self._strict_evidence()
        gate.task_by[str(task_id)] = view
        if not any(str(r.get("task_id")) == str(task_id) for r in gate.review_records):
            gate.review_records.append(self._task_review_record(task_id, task_run))
        result = gate.check_task(str(task_id), status_override=status)
        return result, view

    def _review_matrix_errors(self, task_id: str, task: dict) -> list[str]:
        """Validate persisted reviews against the per-case matrix.

        The matrix is only authoritative for ENFORCE/EXPLICIT. It must run on
        every lifecycle close (precommit, first done, re-derived done, START
        close), not only on the chain-level close.
        """
        policy = str((task or {}).get("tdd_case_policy") or "OFF").upper()
        if policy not in {"ENFORCE", "EXPLICIT"}:
            return []
        records, file_errors = review_check.load_records_checked(self.root)
        if file_errors:
            return list(file_errors)
        matrix = review_check.build_case_matrix(self.root)
        errors, _warnings = review_check.validate_records(
            [r for r in records if str(r.get("task_id")) == str(task_id)],
            {str(task_id): task}, strict=True, matrix=matrix, max_rounds=2)
        return list(errors)

    def _start_chain_anchor(self, sid: str, task_id: str, head: str) -> str:
        """The immutable START baseline, preserved across Task rework."""
        runs_dir = self.root / "state/TASK_RUNS"
        for path in (runs_dir.glob("*.json") if runs_dir.is_dir() else []):
            row = load(path, {}) or {}
            if (str(row.get("start_id")) == str(sid)
                    and str(row.get("chain_anchor") or "").strip()):
                return str(row.get("chain_anchor")).strip()
        _plan_start, members = self._plan_start(str(sid))
        first = str((members[0] or {}).get("task_id") or "") if members else ""
        return head if first and first == str(task_id) else ""

    def run_task_begin(self, task_id: str, write: bool = False,
                       group_id: str = "", lease_token: str = ""):
        task_id = str(task_id)
        plan_task, scopes, sid = self._task_scope(task_id)
        if not plan_task or not sid:
            return None, ["TASK_NOT_IN_PLAN"]
        group_id = str(group_id or "").strip()
        lease = {}
        if group_id:
            lease = load(self.root / "state/GROUP_LEASES" / f"{_safe_token(task_id)}.json", {}) or {}
            if not isinstance(lease, dict) or not lease:
                return None, ["PARALLEL_LEASE_MISSING"]
            if (str(lease.get("group_id") or "") != group_id
                    or str(lease.get("task_id") or "") != task_id
                    or str(lease.get("start_id") or "") != str(sid)):
                return None, ["PARALLEL_LEASE_INVALID"]
            if str(lease_token) != str(lease.get("fencing_token") or ""):
                return None, ["PARALLEL_LEASE_STALE"]
            if str(lease.get("worktree") or "") != str(self.root.resolve()):
                return None, ["PARALLEL_WORKTREE_MISMATCH"]
        existing = self.load_task_run(task_id)
        prior_aborted = bool(existing and str(existing.get("status")) == "ABORTED")
        prior_attempts = [row for row in (existing.get("attempts") or [])
                          if isinstance(row, dict)] if prior_aborted else []
        if prior_aborted:
            plan_doc = load(self.root / "construction/effective-plan.json", {}) or {}
            budget_doc = plan_doc.get("budget") if isinstance(plan_doc.get("budget"), dict) else {}
            max_attempts = _int((plan_task or {}).get("max_attempts"),
                                _int(budget_doc.get("max_task_attempts"), 3))
            if len(prior_attempts) >= max_attempts:
                return None, [f"TASK_ATTEMPTS_EXHAUSTED: {len(prior_attempts)}/{max_attempts}"]
        if existing and str(existing.get("status")) not in {"DONE", "ABORTED"}:
            return None, [f"TASK_RUN_ACTIVE: {existing.get('status')}"]
        if existing and str(existing.get("status")) == "DONE":
            return None, ["TASK_ALREADY_DONE"]
        if prior_aborted:
            prior_head = str((existing.get("baseline") or {}).get("head") or "")
            current_head = self._git("rev-parse", "HEAD").strip()
            if not prior_head or current_head != prior_head:
                return None, [f"TASK_BASELINE_HEAD_MOVED: {current_head} != {prior_head}"]
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        ledger = {str(t.get("task_id")): t for t in (tasks_doc.get("tasks") or [])
                  if isinstance(t, dict)}
        for dep in plan_task.get("depends_on") or []:
            row = ledger.get(str(dep)) or {}
            if str(row.get("status") or "").upper() != "DONE":
                return None, [f"TASK_DEPENDENCY_NOT_DONE: {dep}"]
        if not scopes:
            return None, ["TASK_SCOPE_MISSING"]
        plan_problem = self._strict_plan_problem()
        if plan_problem:
            return None, [plan_problem]
        compiled_evidence = self._compiled_artifacts()
        if self._execution_gates_apply():
            report = self.verify()
            if report.get("result") == "FAIL":
                return None, ["PACKAGE_VERIFY_FAILED"]
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        legacy = self.legacy_execution_problem(effective, str(sid))
        if legacy:
            return None, [str(legacy.get("error"))]
        admission = self.action_admission(str(sid), "task-begin")
        if admission:
            return None, [admission]
        if not group_id and self._execution_gates_apply():
            legal = self.legal_gate(str(sid))
            if legal:
                return None, [legal]
            cognition = self.cognition_gate(str(sid))
            if cognition:
                return None, [str(cognition.get("error"))]
        if not group_id:
            active = []
            runs_dir = self.root / "state/TASK_RUNS"
            for path in (runs_dir.glob("*.json") if runs_dir.is_dir() else []):
                row = load(path, {}) or {}
                if (str(row.get("start_id")) == str(sid)
                        and str(row.get("task_id")) != task_id
                        and str(row.get("status")) in {"ADMITTED", "FROZEN", "COMMITTED"}):
                    active.append(str(row.get("task_id")))
            if active:
                return None, [f"TASK_RUN_ACTIVE_FOR_START: {sorted(set(active))[0]}"]
        try:
            manifest = self.candidate_manifest()
        except RuntimeError as exc:
            return None, [str(exc)]
        if group_id and str(manifest.get("head") or "") != str(lease.get("base_commit") or ""):
            return None, ["PARALLEL_WORKTREE_BASE_MISMATCH"]
        if (manifest.get("worktree") or []) and not prior_aborted:
            return None, ["TASK_BASELINE_DIRTY"]
        baseline = manifest
        if prior_aborted and (manifest.get("worktree") or []):
            # After an abort, dirty work is new work relative to HEAD; keep the
            # baseline clean so the first freeze sees it as the admitted delta.
            baseline = dict(manifest)
            baseline["worktree"] = []
            baseline["digest"] = self._manifest_digest(baseline)
        run_id = "TASK-RUN-" + hashlib.sha256(
            (task_id + sid + manifest["digest"] + self._now()).encode("utf-8")).hexdigest()[:16]
        doc = {
            "schema_version": "1.0", "kind": "TASK_RUN", "run_id": run_id,
            "task_id": task_id, "start_id": sid, "status": "ADMITTED",
            "plan_digest": str((load(self.root / "construction/effective-plan.json", {}) or {}).get("plan_digest") or ""),
            "baseline": baseline, "admission_baseline": baseline,
            "candidate": None, "reviews": [], "commit": None,
            "epoch": (str(existing.get("epoch") or existing.get("run_id") or run_id)
                      if prior_aborted else run_id),
            "attempts": prior_attempts + [{
                "attempt": len(prior_attempts) + 1, "status": "OPEN",
                "run_id": run_id, "started_at": self._now(),
            }],
            "chain_anchor": (str(lease.get("chain_anchor") or "")
                             if group_id else
                             self._start_chain_anchor(sid, task_id, str(manifest.get("head") or ""))),
            "created_at": self._now(),
        }
        if group_id:
            doc.update({"group_id": group_id, "worktree": str(self.root.resolve()),
                        "lease_id": str(lease.get("lease_id") or ""),
                        "fencing_token": str(lease.get("fencing_token") or "")})
        if write:
            state = load(self.root / "state/STATE.json", {}) or {}
            items = [(self._task_run_path(task_id),
                      json.dumps(doc, ensure_ascii=False, indent=2) + "\n")]
            if isinstance(state, dict):
                state["current_start"] = str(sid)
                state["current_task"] = task_id
                if group_id:
                    state["active_group"] = group_id
                items.append((self.root / "state/STATE.json",
                              json.dumps(state, ensure_ascii=False, indent=2) + "\n"))
            atomic_many(self.root, items)
            if isinstance(state, dict):
                self._sync_handoff_views(state, mid_run=True)
        return doc, []

    def _refresh_manifest(self) -> None:
        """Refresh MANIFEST.sha256 after a Task commit, old and new builders alike."""
        if hasattr(build_manifest, "build"):
            build_manifest.build(self.root)
            return
        rows = build_manifest.entries(self.root)
        text = "\n".join(f"{digest}  {rel}" for rel, digest in rows) + "\n"
        atomic_text(self.root / "MANIFEST.sha256", text)

    def _compiled_artifacts(self) -> bool:
        prd = load(self.root / "EXECUTION/PRD_INDEX.json", {}) or {}
        meta = prd.get("prd") if isinstance(prd, dict) and isinstance(prd.get("prd"), dict) else {}
        if meta.get("sha256") or meta.get("path") or prd.get("block_parser"):
            return True
        folder = self.root / "EXECUTION/SOURCE_INDEX"
        return folder.is_dir() and any(folder.glob("*.json"))

    def _compiled_plan(self) -> bool:
        raw = load(self.root / "ONEPACK_PLAN.json", {}) or {}
        return (isinstance(raw, dict) and not self._legacy_plan(raw)
                and isinstance(raw.get("compiler"), dict))

    def _execution_gates_apply(self) -> bool:
        """Task-first actions on a generated, non-historical package are gated.

        Compiler/source markers are package content and can be removed; they
        must not be the switch that disables verify/legal/cognition.
        """
        if not self.generated:
            return False
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        # A compiler-bound plan cannot escape by adding legacy:true; that is a
        # tamper that plan_binding_problem must report, not a historical shape.
        compiler = effective.get("compiler") if isinstance(effective, dict) else None
        if isinstance(compiler, dict) and compiler:
            return True
        if self._historical_plan(effective):
            # A v6 package whose compiler marker was stripped still carries
            # SOURCE_INDEX/RUNTIME_CONTRACT evidence; it is a downgrade, not a
            # historical shape, and must be judged by the current gates.
            if (self.root / "EXECUTION/SOURCE_INDEX").is_dir():
                return True
            return False
        return True

    def _strict_plan_problem(self) -> str | None:
        if not self._execution_gates_apply():
            return None
        return self.plan_binding_problem()

    def _task_chain_guard(self, task_id: str, action: str,
                          doc: dict | None = None) -> str | None:
        """Apply chain/authorization admission to every Task-first action."""
        run = doc if isinstance(doc, dict) else self.load_task_run(task_id)
        run = run if isinstance(run, dict) else {}
        sid = str(run.get("start_id") or "")
        if not sid:
            _plan_task, _scopes, sid = self._task_scope(str(task_id))
        if not sid:
            return None
        if not run:
            chain_problem = self.chain_action_problem(sid, action)
            if chain_problem:
                return chain_problem
            if not self._execution_gates_apply():
                return None
        return self.action_admission(sid, action)

    def run_task_freeze(self, task_id: str, write: bool = False):
        task_id = str(task_id)
        doc = self.load_task_run(task_id)
        if not doc:
            return None, ["TASK_RUN_NOT_STARTED"]
        if str(doc.get("status")) != "ADMITTED":
            return None, [f"TASK_RUN_STATUS: {doc.get('status')}"]
        plan_problem = self._strict_plan_problem()
        if plan_problem:
            return None, [plan_problem]
        admission = self._task_chain_guard(task_id, "task-freeze", doc)
        if admission:
            return None, [admission]
        _plan_task, scopes, _sid = self._task_scope(task_id)
        manifest = self.candidate_manifest()
        worktree = [r for r in (manifest.get("worktree") or []) if isinstance(r, dict)]
        outside = [r for r in worktree if not self._under_scopes(str(r.get("path") or ""), scopes)]
        if outside:
            return None, [f"TASK_OUT_OF_SCOPE_PATH: {outside[0].get('path')}"]
        baseline_rows = {str(r.get("path")): r.get("digest")
                         for r in ((doc.get("baseline") or {}).get("worktree") or [])
                         if isinstance(r, dict)}
        changed = [r for r in worktree
                   if baseline_rows.get(str(r.get("path"))) != r.get("digest")]
        if not changed:
            return None, ["TASK_NO_ADMITTED_DELTA"]
        changed_paths = sorted(self._manifest_changed_paths(changed))
        doc.update({"status": "FROZEN", "candidate": manifest, "frozen_at": self._now(),
                    "changed_paths": changed_paths})
        if write:
            self._save_task_run(task_id, doc)
        return doc, []

    @staticmethod
    def _checkout_candidate_rows(path: Path) -> list[dict] | None:
        """Content rows of a reviewer checkout, independent of its HEAD commit."""
        try:
            manifest = OnePack(Path(path)).candidate_manifest()
        except Exception:
            return None
        return [r for r in (manifest.get("worktree") or []) if isinstance(r, dict)]

    @staticmethod
    def _candidate_content(rows: list[dict]) -> list[tuple]:
        return sorted((str(r.get("path") or ""), str(r.get("digest") or ""),
                       str(r.get("mode") or "")) for r in rows if isinstance(r, dict))

    @staticmethod
    def _reviewer_payload(text: str) -> dict | None:
        text = str(text or "").strip()
        candidates = [text]
        if "```" in text:
            candidates += [part.split("\n", 1)[-1].strip()
                           for part in text.split("```") if part.strip()]
        candidates += [line.strip() for line in text.splitlines() if line.strip().startswith("{")]
        for candidate in candidates:
            try:
                value = json.loads(candidate)
            except Exception:
                continue
            if isinstance(value, dict):
                return value
        return None

    def _host_review_call(self, task_id: str, role: str, command: str,
                          write: bool = False):
        """Execute a host reviewer command and capture its real result."""
        doc = self.load_task_run(task_id)
        candidate = str((doc.get("candidate") or {}).get("digest") or "")
        if not candidate:
            return None, ["REVIEW_HOST_CANDIDATE_MISSING"]
        captured = host_evidence.capture(self.root, task_id, f"REVIEW-{role}",
                                         command, [], "independent review", candidate,
                                         timeout=900, raw=True)
        stdout = str(captured.pop("raw_stdout", "") or captured.get("stdout_tail") or "")
        if str(captured.get("exit_code")) != "0":
            return None, [f"REVIEW_HOST_CALL_FAILED: exit={captured.get('exit_code')}"]
        payload = self._reviewer_payload(stdout)
        if payload is None:
            return None, ["REVIEW_HOST_OUTPUT_INVALID: reviewer stdout is not JSON"]
        verdict = str(payload.get("verdict") or "").upper()
        reviewer = str(payload.get("reviewer") or "").strip()
        summary = str(payload.get("summary") or "").strip()
        if verdict not in {"PASS", "REJECT"}:
            return None, ["REVIEW_HOST_OUTPUT_INVALID: verdict"]
        if not reviewer or not summary:
            return None, ["REVIEW_HOST_OUTPUT_INVALID: reviewer/summary"]
        if payload.get("role") and str(payload.get("role")).upper() != role:
            return None, ["REVIEW_HOST_OUTPUT_INVALID: role"]
        declared_candidate = str(payload.get("candidate_digest") or "")
        if declared_candidate and declared_candidate != candidate:
            return None, ["REVIEW_HOST_CANDIDATE_MISMATCH"]
        invocation = str(captured.get("invocation_id") or "")
        receipt = {
            "schema_version": "1.0", "kind": "HOST_REVIEW_CALL",
            "task_id": str(task_id), "role": role, "candidate_digest": candidate,
            "invocation_id": invocation, "command": command,
            "command_sha256": captured.get("command_sha256"),
            "stdout_sha256": captured.get("stdout_sha256"),
            "stderr_sha256": captured.get("stderr_sha256"),
            "started_at": captured.get("started_at"),
            "finished_at": captured.get("finished_at"),
            "exit_code": captured.get("exit_code"),
            "reviewer": reviewer,
            "reviewer_role": str(payload.get("reviewer_role") or "").strip().upper() or
                             ("PRODUCT" if role == "A" else "ENGINEERING"),
            "verdict": verdict, "summary": summary,
            "findings": list(payload.get("findings") or []),
            "context_id": str(payload.get("context_id") or f"{invocation}:{role}"),
            "host_call_ref": str(payload.get("host_call_ref") or invocation),
            "created_at": self._now(),
        }
        receipt["receipt_digest"] = canonical_digest(receipt)
        host_receipt = {"receipt_digest": receipt["receipt_digest"],
                        "invocation_id": invocation,
                        "reviewer": reviewer, "verdict": verdict,
                        "summary": summary, "findings": receipt["findings"],
                        "context_id": receipt["context_id"],
                        "host_call_ref": receipt["host_call_ref"],
                        "reviewer_role": receipt["reviewer_role"]}
        if write:
            safe_task = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(task_id))
            rel = f"EXECUTION/REVIEW_CALLS/{safe_task}-{role}-{invocation}.json"
            atomic_text(self.root / rel, json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
            host_receipt["path"] = rel
            host_receipt["receipt_sha256"] = file_digest(self.root / rel)
        return host_receipt, []

    def run_task_review(self, task_id: str, role: str, verdict: str, reviewer: str,
                        write: bool = False, host_call_ref: str = "",
                        context_id: str = "", reviewer_role: str = "",
                        summary: str = "", findings: list[dict] | None = None,
                        invoke_reviewer: str = "", checklist: list[str] | None = None,
                        checkout: str = ""):
        task_id = str(task_id)
        doc = self.load_task_run(task_id)
        if not doc:
            return None, ["TASK_RUN_NOT_STARTED"]
        if str(doc.get("status")) != "FROZEN":
            return None, [f"TASK_RUN_STATUS: {doc.get('status')}"]
        admission = self._task_chain_guard(task_id, "task-review", doc)
        if admission:
            return None, [admission]
        frozen = doc.get("candidate") if isinstance(doc.get("candidate"), dict) else {}
        if not frozen.get("digest"):
            return None, ["REVIEW_CANDIDATE_MISSING"]
        try:
            live = self.candidate_manifest()
        except Exception:  # noqa: BLE001
            live = None
        if live is not None and str(live.get("digest") or "") != str(frozen.get("digest") or ""):
            return None, ["REVIEW_LIVE_CANDIDATE_MISMATCH: the worktree is not the frozen candidate"]
        role = str(role or "").upper()
        verdict = str(verdict or "").upper()
        if role not in {"A", "B", "SECURITY", "PERFORMANCE", "UX", "ACCESSIBILITY"}:
            return None, ["REVIEW_ROLE_INVALID"]
        host_receipt = None
        if str(invoke_reviewer or "").strip():
            host_receipt, host_errors = self._host_review_call(
                task_id, role, str(invoke_reviewer).strip(), write)
            if host_errors:
                return None, host_errors
            reviewer = str(host_receipt.get("reviewer") or "")
            verdict = str(host_receipt.get("verdict") or "")
            summary = str(host_receipt.get("summary") or "")
            findings = list(host_receipt.get("findings") or [])
            context_id = str(host_receipt.get("context_id") or "")
            host_call_ref = str(host_receipt.get("host_call_ref") or "")
            reviewer_role = str(host_receipt.get("reviewer_role") or "")
            try:
                post_review = self.candidate_manifest()
            except Exception:  # noqa: BLE001
                post_review = None
            if (post_review is not None
                    and str(post_review.get("digest") or "") != str(frozen.get("digest") or "")):
                return None, ["REVIEW_LIVE_CANDIDATE_CHANGED: the reviewer changed the frozen candidate"]
        if verdict not in {"PASS", "REJECT"}:
            return None, ["REVIEW_VERDICT_INVALID"]
        if not str(reviewer or "").strip():
            return None, ["REVIEWER_MISSING"]
        if not str(summary or "").strip():
            return None, ["REVIEW_SUMMARY_REQUIRED"]
        reviewer_checkout = ""
        reviewer_head = ""
        reviewer_tree = str(frozen.get("digest") or "")
        if str(checkout or "").strip():
            checkout_path = Path(str(checkout)).resolve()
            if not checkout_path.is_dir():
                return None, ["REVIEW_CHECKOUT_MISSING"]
            if checkout_path == self.root.resolve():
                return None, ["REVIEW_CHECKOUT_NOT_INDEPENDENT"]
            try:
                reviewer_head = subprocess.run(
                    ["git", "-C", str(checkout_path), "rev-parse", "HEAD"],
                    check=True, capture_output=True, text=True).stdout.strip()
            except Exception:
                return None, ["REVIEW_CHECKOUT_INVALID"]
            rows = self._checkout_candidate_rows(checkout_path)
            if rows is None:
                return None, ["REVIEW_CHECKOUT_INVALID"]
            frozen_rows = [r for r in (frozen.get("worktree") or []) if isinstance(r, dict)]
            if self._candidate_content(rows) != self._candidate_content(frozen_rows):
                checkout_manifest = None
                try:
                    checkout_manifest = OnePack(checkout_path).candidate_manifest()
                except Exception:
                    checkout_manifest = None
                if (not isinstance(checkout_manifest, dict)
                        or str(checkout_manifest.get("digest") or "") != str(frozen.get("digest") or "")):
                    return None, ["REVIEW_CHECKOUT_CANDIDATE_MISMATCH: the checkout does not contain the frozen candidate"]
            reviewer_checkout = str(checkout_path)
        reviews = [r for r in (doc.get("reviews") or []) if isinstance(r, dict)]
        if any(str(r.get("role")) == role for r in reviews):
            return None, [f"REVIEW_ROLE_DUPLICATE: {role}"]
        if any(str(r.get("reviewer") or "").strip().casefold() == reviewer.strip().casefold()
               for r in reviews):
            return None, ["REVIEWER_NOT_INDEPENDENT"]
        if context_id and any(str(r.get("context_id") or "") == context_id for r in reviews):
            return None, ["REVIEW_CONTEXT_NOT_INDEPENDENT"]
        reviews.append({"role": role, "verdict": verdict, "reviewer": reviewer.strip(),
                        "reviewer_role": str(reviewer_role or "").strip().upper() or
                        ("PRODUCT" if role == "A" else ("ENGINEERING" if role == "B" else role)),
                        "context_id": str(context_id or f"{doc.get('run_id')}:{role}:{reviewer.strip()}"),
                        "host_call_ref": str(host_call_ref or "").strip() or None,
                        "candidate_digest": (doc.get("candidate") or {}).get("digest"),
                        "evidence_digest": self._task_evidence_digest(task_id),
                        "summary": str(summary or "").strip(),
                        "findings": list(findings or []),
                        "round": int(doc.get("review_round") or 1),
                        "reviewer_checkout": reviewer_checkout or None,
                        "reviewer_head": reviewer_head or None,
                        "reviewer_tree": reviewer_tree or None,
                        "checklist": [str(x) for x in (checklist or []) if str(x).strip()],
                        "host_receipt_path": (host_receipt or {}).get("path"),
                        "host_receipt_digest": (host_receipt or {}).get("receipt_digest"),
                        "invocation_id": (host_receipt or {}).get("invocation_id"),
                        "host_receipt_sha256": (host_receipt or {}).get("receipt_sha256"),
                        "reviewed_at": self._now()})
        doc["reviews"] = reviews
        if write:
            if len(reviews) >= 2:
                self._write_task_review_receipt(task_id, doc)
            self._save_task_run(task_id, doc)
        return doc, []

    def run_task_rework(self, task_id: str, reason: str = "", write: bool = False):
        task_id = str(task_id)
        doc = self.load_task_run(task_id)
        if not doc:
            return None, ["TASK_RUN_NOT_STARTED"]
        if str(doc.get("status")) not in {"FROZEN", "COMMITTED"}:
            return None, [f"TASK_REWORK_NOT_ALLOWED: {doc.get('status')}"]
        admission = self._task_chain_guard(task_id, "rework", doc)
        if admission:
            return None, [admission]
        history = [row for row in (doc.get("history") or []) if isinstance(row, dict)]
        prior_status = str(doc.get("status"))
        rework_baseline = None
        if prior_status == "COMMITTED":
            commit_sha = str((doc.get("commit") or {}).get("sha") or "")
            head = self._git("rev-parse", "HEAD").strip()
            if not commit_sha or head != commit_sha:
                return None, [f"TASK_REWORK_HEAD_MOVED: HEAD {head} != Task commit {commit_sha}"]
            rework_baseline = self.candidate_manifest()
            if rework_baseline.get("worktree"):
                rework_baseline = dict(rework_baseline)
                rework_baseline["worktree"] = []
                rework_baseline["digest"] = self._manifest_digest(rework_baseline)
        history.append({"status": prior_status, "candidate": doc.get("candidate"),
                        "reviews": doc.get("reviews") or [],
                        "changed_paths": doc.get("changed_paths") or [],
                        "commit": doc.get("commit"),
                        "precommit": doc.get("precommit"),
                        "reason": str(reason or "rework"), "at": self._now()})
        if prior_status == "COMMITTED":
            doc["baseline"] = rework_baseline
        doc.update({"status": "ADMITTED", "candidate": None, "reviews": [],
                    "commit": None, "precommit": None, "changed_paths": [],
                    "review_round": int(doc.get("review_round") or 1) + 1,
                    "history": history, "reworked_at": self._now()})
        if write:
            tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
            for row in tasks_doc.get("tasks") or []:
                if isinstance(row, dict) and str(row.get("task_id")) == task_id:
                    row.update({"status": "IN_PROGRESS", "status_source": "onepack run task-rework"})
            atomic_many(self.root, [
                (self._task_run_path(task_id),
                 json.dumps(doc, ensure_ascii=False, indent=2) + "\n"),
                (self.root / "EXECUTION/TASKS.json",
                 json.dumps(tasks_doc, ensure_ascii=False, indent=2) + "\n"),
            ])
            state = load(self.root / "state/STATE.json", {}) or {}
            if isinstance(state, dict) and str(state.get("current_start")) == str(doc.get("start_id")):
                state["current_task"] = task_id
                atomic_text(self.root / "state/STATE.json",
                            json.dumps(state, ensure_ascii=False, indent=2) + "\n")
                self._sync_handoff_views(state, mid_run=True)
        return doc, []

    def run_task_reopen(self, task_id: str, reason: str = "", write: bool = False):
        """Controlled reopen of a DONE Task to fix a real integration defect."""
        task_id = str(task_id)
        doc = self.load_task_run(task_id)
        if not doc:
            return None, ["TASK_RUN_NOT_STARTED"]
        if str(doc.get("status")) != "DONE":
            return None, [f"TASK_REOPEN_NOT_ALLOWED: {doc.get('status')}"]
        plan_task, _reopen_scopes, _reopen_sid = self._task_scope(task_id)
        chain = self.load_chain_state()
        if isinstance(chain, dict) and str(chain.get("status") or "").upper() == "COMPLETE":
            return None, ["TASK_REOPEN_CHAIN_COMPLETE: the delivered chain cannot be mutated; "
                          "open a new fix Task/START"]
        starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
        start_row = next((s for s in (starts_doc.get("starts") or [])
                          if isinstance(s, dict)
                          and str(s.get("start_id")) == str(doc.get("start_id"))), {})
        if str(start_row.get("start_status") or start_row.get("status") or "").upper() == "CLOSED_DONE":
            return None, ["TASK_REOPEN_START_CLOSED: the START is closed; open a new fix Task/START"]
        commit = doc.get("commit") if isinstance(doc.get("commit"), dict) else {}
        sha = str(commit.get("sha") or "")
        head = self._git("rev-parse", "HEAD").strip()
        if not sha or head != sha:
            return None, [f"TASK_REOPEN_NOT_HEAD: HEAD {head} != Task commit {sha}; "
                          "reopen only the last committed Task, or add a fix Task"]
        admission = self._task_chain_guard(task_id, "rework", doc)
        if admission:
            return None, [admission]
        manifest = self.candidate_manifest()
        if manifest.get("worktree"):
            return None, [f"TASK_REOPEN_CANDIDATE_DIRTY: {manifest['worktree'][0].get('path')}"]
        attempts = [row for row in (doc.get("attempts") or []) if isinstance(row, dict)]
        plan_doc = load(self.root / "construction/effective-plan.json", {}) or {}
        budget_doc = plan_doc.get("budget") if isinstance(plan_doc.get("budget"), dict) else {}
        max_attempts = _int((plan_task or {}).get("max_attempts"),
                            _int(budget_doc.get("max_task_attempts"), 3))
        if len(attempts) >= max_attempts:
            return None, [f"TASK_ATTEMPTS_EXHAUSTED: {len(attempts)}/{max_attempts}"]
        attempts.append({"attempt": len(attempts) + 1, "status": "OPEN",
                         "run_id": str(doc.get("run_id") or ""),
                         "started_at": self._now(), "reason": str(reason or "stage defect")})
        history = [row for row in (doc.get("history") or []) if isinstance(row, dict)]
        history.append({"status": "DONE", "candidate": doc.get("candidate"),
                        "reviews": doc.get("reviews") or [],
                        "changed_paths": doc.get("changed_paths") or [],
                        "commit": doc.get("commit"), "precommit": doc.get("precommit"),
                        "reason": str(reason or "stage defect"), "at": self._now()})
        baseline = dict(manifest)
        baseline["worktree"] = []
        baseline["digest"] = self._manifest_digest(baseline)
        doc.update({"status": "ADMITTED", "candidate": None, "reviews": [],
                    "commit": None, "precommit": None, "changed_paths": [],
                    "baseline": baseline, "history": history,
                    "epoch": str(doc.get("epoch") or doc.get("run_id") or ""),
                    "attempts": attempts,
                    "review_round": _int(doc.get("review_round"), 1) + 1,
                    "reopened_at": self._now()})
        if write:
            tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
            for row in tasks_doc.get("tasks") or []:
                if isinstance(row, dict) and str(row.get("task_id")) == task_id:
                    row.update({"status": "IN_PROGRESS", "status_source": "onepack run task-reopen"})
            atomic_many(self.root, [
                (self._task_run_path(task_id),
                 json.dumps(doc, ensure_ascii=False, indent=2) + "\n"),
                (self.root / "EXECUTION/TASKS.json",
                 json.dumps(tasks_doc, ensure_ascii=False, indent=2) + "\n"),
            ])
        return doc, []

    def run_task_abort(self, task_id: str, reason: str = "", write: bool = False):
        task_id = str(task_id)
        doc = self.load_task_run(task_id)
        if not doc:
            return None, ["TASK_RUN_NOT_STARTED"]
        if str(doc.get("status")) == "DONE":
            return None, ["TASK_ABORT_NOT_ALLOWED: DONE"]
        if str(doc.get("status")) == "COMMITTED":
            return None, ["TASK_ABORT_NOT_ALLOWED: COMMITTED; use task-rework to preserve history"]
        if str(doc.get("status")) == "ABORTED":
            return doc, []
        doc["status"] = "ABORTED"
        doc["abort_reason"] = str(reason or "USER_ABORT")
        doc["aborted_at"] = self._now()
        attempts = [row for row in (doc.get("attempts") or []) if isinstance(row, dict)]
        for attempt in reversed(attempts):
            if str(attempt.get("status") or "") == "OPEN":
                attempt.update({"status": "ABORTED", "ended_at": self._now()})
                break
        doc["attempts"] = attempts
        if write:
            self._save_task_run(task_id, doc)
        return doc, []

    def run_task_precommit(self, task_id: str, write: bool = False):
        """Validate a frozen Task before the host creates the real Git commit."""
        task_id = str(task_id)
        doc = self.load_task_run(task_id)
        if not doc:
            return None, ["TASK_RUN_NOT_STARTED"]
        if str(doc.get("status")) != "FROZEN":
            return None, [f"TASK_RUN_STATUS: {doc.get('status')}"]
        plan_problem = self._strict_plan_problem()
        if plan_problem:
            return None, [plan_problem]
        admission = self._task_chain_guard(task_id, "task-commit", doc)
        if admission:
            return None, [admission]
        reviews = {str(r.get("role")): r for r in (doc.get("reviews") or []) if isinstance(r, dict)}
        if (not {"A", "B"} <= set(reviews)) or any(
                str(reviews[k].get("verdict")) != "PASS" for k in ("A", "B")):
            return None, ["TASK_REVIEWS_INCOMPLETE"]
        receipt_problem = self._persisted_review_problem(task_id, doc)
        if receipt_problem:
            return None, [receipt_problem]
        _plan_task, scopes, _sid = self._task_scope(task_id)
        matrix_errors = self._review_matrix_errors(task_id, _plan_task or {})
        if matrix_errors:
            return None, ["TASK_REVIEW_MATRIX_FAILED"] + matrix_errors[:20]
        manifest = self.candidate_manifest()
        frozen = doc.get("candidate") or {}
        if self.candidate_content_digest(manifest) != self.candidate_content_digest(frozen):
            return None, ["TASK_PRECOMMIT_CANDIDATE_CHANGED: "
                          + ", ".join(self.candidate_content_diff(frozen, manifest))]
        worktree = [r for r in (manifest.get("worktree") or []) if isinstance(r, dict)]
        outside = [r for r in worktree if not self._under_scopes(str(r.get("path") or ""), scopes)]
        if outside:
            return None, [f"TASK_PRECOMMIT_OUT_OF_SCOPE: {outside[0].get('path')}"]
        baseline_rows = {str(r.get("path")): r.get("digest")
                         for r in ((doc.get("baseline") or {}).get("worktree") or [])
                         if isinstance(r, dict)}
        changed = self._manifest_changed_paths(
            [r for r in worktree
             if baseline_rows.get(str(r.get("path"))) != r.get("digest")])
        expected = {str(p) for p in (doc.get("changed_paths") or [])}
        if changed != expected:
            return None, [f"TASK_PRECOMMIT_CANDIDATE_SET: extra={sorted(set(changed) - expected)[:4]} "
                          f"missing={sorted(expected - set(changed))[:4]}"]
        commit = {"sha": "PRE_COMMIT", "tree": str(manifest.get("tree") or ""),
                  "committed_at": self._now()}
        result, _view = self._task_first_gate(task_id, doc, commit, "COMMITTED")
        if result.get("result") != "PASS":
            return None, ["TASK_PRECOMMIT_GATE_FAILED"] + (result.get("errors") or [])[:40]
        evidence_digest = self._task_evidence_digest(task_id)
        review_digest = canonical_digest(self._task_review_record(task_id, doc))
        receipt = {
            "schema_version": "1.0", "kind": "TASK_PRECOMMIT_GATE",
            "task_id": task_id, "start_id": doc.get("start_id"),
            "candidate_digest": (frozen or {}).get("digest"),
            "evidence_digest": evidence_digest, "review_digest": review_digest,
            "changed_paths": sorted(expected), "gate_result": result,
            "created_at": self._now(),
        }
        receipt["receipt_digest"] = canonical_digest(receipt)
        doc["precommit"] = {
            "candidate_digest": receipt["candidate_digest"],
            "evidence_digest": evidence_digest, "review_digest": review_digest,
            "changed_paths": sorted(expected), "receipt_digest": receipt["receipt_digest"],
            "created_at": receipt["created_at"],
        }
        if write:
            safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", task_id)
            rel = f"EXECUTION/GATES/TASK-{safe}-PRECOMMIT.json"
            atomic_text(self.root / rel, json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
            doc["precommit"]["path"] = rel
            doc["precommit"]["receipt_sha256"] = file_digest(self.root / rel)
            self._save_task_run(task_id, doc)
        return doc, []

    def run_task_commit(self, task_id: str, sha: str, write: bool = False):
        task_id = str(task_id)
        doc = self.load_task_run(task_id)
        if not doc:
            return None, ["TASK_RUN_NOT_STARTED"]
        if str(doc.get("status")) == "COMMITTED":
            if str((doc.get("commit") or {}).get("sha") or "") == str(sha or ""):
                return doc, []
            return None, [f"TASK_RUN_STATUS: {doc.get('status')}"]
        if str(doc.get("status")) != "FROZEN":
            return None, [f"TASK_RUN_STATUS: {doc.get('status')}"]
        plan_problem = self._strict_plan_problem()
        if plan_problem:
            return None, [plan_problem]
        admission = self._task_chain_guard(task_id, "task-commit", doc)
        if admission:
            return None, [admission]
        reviews = {str(r.get("role")): r for r in (doc.get("reviews") or []) if isinstance(r, dict)}
        if (not {"A", "B"} <= set(reviews)) or any(
                str(reviews[k].get("verdict")) != "PASS" for k in ("A", "B")):
            return None, ["TASK_REVIEWS_INCOMPLETE"]
        receipt_problem = self._persisted_review_problem(task_id, doc)
        if receipt_problem:
            return None, [receipt_problem]
        if str(reviews["A"].get("reviewer") or "").strip().casefold() == \
                str(reviews["B"].get("reviewer") or "").strip().casefold():
            return None, ["REVIEWER_NOT_INDEPENDENT"]
        precommit = doc.get("precommit") if isinstance(doc.get("precommit"), dict) else {}
        if not precommit:
            return None, ["TASK_PRECOMMIT_REQUIRED"]
        receipt_problem = self._precommit_receipt_problem(task_id, doc)
        if receipt_problem:
            return None, [receipt_problem]
        current_review = canonical_digest(self._task_review_record(task_id, doc))
        if (str(precommit.get("candidate_digest") or "") != str((doc.get("candidate") or {}).get("digest") or "")
                or str(precommit.get("evidence_digest") or "") != self._task_evidence_digest(task_id)
                or str(precommit.get("review_digest") or "") != current_review
                or sorted(str(x) for x in (precommit.get("changed_paths") or []))
                != sorted(str(x) for x in (doc.get("changed_paths") or []))):
            return None, ["TASK_PRECOMMIT_STALE"]
        try:
            commit_time = datetime.fromisoformat(
                self._git("log", "-1", "--format=%cI", sha).strip().replace("Z", "+00:00"))
            pre_time = datetime.fromisoformat(
                str(precommit.get("created_at") or "").replace("Z", "+00:00"))
            if commit_time < pre_time - timedelta(seconds=1):
                return None, ["TASK_PRECOMMIT_AFTER_COMMIT"]
        except Exception:
            return None, ["TASK_COMMIT_TIME_UNREADABLE"]
        try:
            head = self._git("rev-parse", "HEAD").strip()
            tree = self._git("rev-parse", f"{sha}^{{tree}}").strip()
            self._git("cat-file", "-e", f"{sha}^{{commit}}")
        except Exception as exc:
            return None, [f"TASK_COMMIT_NOT_FOUND: {exc}"]
        if head != sha:
            return None, ["TASK_COMMIT_NOT_HEAD"]
        baseline_head = str((doc.get("baseline") or {}).get("head") or "")
        if not baseline_head or sha == baseline_head:
            return None, ["TASK_COMMIT_NO_NEW_COMMIT"]
        try:
            self._git("merge-base", "--is-ancestor", baseline_head, sha)
        except Exception:
            return None, ["TASK_COMMIT_BASELINE_STALE"]
        try:
            ancestry = self._git("rev-list", "--reverse", "--ancestry-path",
                                 f"{baseline_head}..{sha}").splitlines()
        except Exception as exc:
            return None, [f"TASK_COMMIT_ANCESTRY_UNREADABLE: {exc}"]
        if ancestry != [sha]:
            return None, ["TASK_COMMIT_EXTRA_ANCESTOR"]
        _plan_task, scopes, _sid = self._task_scope(task_id)
        try:
            raw = self._git("diff", "--name-status", "-z", baseline_head, sha, "--")
        except Exception as exc:
            return None, [f"TASK_COMMIT_DIFF_UNREADABLE: {exc}"]
        parts = raw.split("\0")
        paths = set()
        i = 0
        while i < len(parts):
            status = parts[i]
            if not status:
                i += 1
                continue
            if i + 1 >= len(parts):
                break
            prefix = self._git("rev-parse", "--show-prefix").strip()
            if status[:1] in {"R", "C"}:
                if i + 2 >= len(parts):
                    break
                old_path, new_path = parts[i + 1], parts[i + 2]
                i += 3
                rel_new = new_path[len(prefix):] if prefix and new_path.startswith(prefix) else new_path
                if not self._mutable_path(rel_new):
                    paths.add(rel_new)
                if status[:1] == "R":
                    rel_old = old_path[len(prefix):] if prefix and old_path.startswith(prefix) else old_path
                    if not self._mutable_path(rel_old):
                        paths.add(rel_old)
            else:
                path = parts[i + 1]
                i += 2
                rel = path[len(prefix):] if prefix and path.startswith(prefix) else path
                if not self._mutable_path(rel):
                    paths.add(rel)
        outside = [p for p in paths if not self._under_scopes(p, scopes)]
        if outside:
            return None, [f"TASK_COMMIT_OUT_OF_SCOPE: {outside[0]}"]
        expected_paths = {str(p) for p in (doc.get("changed_paths") or [])}
        if paths != expected_paths:
            return None, [f"TASK_COMMIT_CANDIDATE_SET: extra={sorted(paths - expected_paths)[:4]} "
                          f"missing={sorted(expected_paths - paths)[:4]}"]
        live_manifest = self.candidate_manifest()
        if live_manifest.get("worktree"):
            return None, [f"TASK_COMMIT_CANDIDATE_DIRTY: {live_manifest['worktree'][0].get('path')}"]
        candidate = doc.get("candidate") or {}
        for key in ("build_inputs", "runtime", "runtime_actual"):
            if candidate.get(key) and live_manifest.get(key) != candidate.get(key):
                return None, [f"TASK_COMMIT_{key.upper()}_CHANGED: the committed package inputs/runtime "
                              "differ from the frozen candidate"]
        frozen_rows = [r for r in (candidate.get("worktree") or []) if isinstance(r, dict)]
        for row in frozen_rows:
            path = str(row.get("path") or "")
            digest = str(row.get("digest") or "")
            if not path:
                continue
            live = self.root / path
            if digest == "DELETED":
                if live.exists() or live.is_symlink():
                    return None, [f"TASK_CANDIDATE_CHANGED: {path}"]
                continue
            if digest.startswith("link:"):
                if not live.is_symlink() or "link:" + os.readlink(live) != digest:
                    return None, [f"TASK_CANDIDATE_CHANGED: {path}"]
                try:
                    blob = self._git_bytes("cat-file", "blob", f"{sha}:{path}")
                except Exception:
                    return None, [f"TASK_COMMIT_MISSING_CANDIDATE: {path}"]
                if "link:" + blob.decode("utf-8", "replace") != digest:
                    return None, [f"TASK_COMMIT_MISSING_CANDIDATE: {path}"]
            else:
                if not live.is_file() or "sha256:" + hashlib.sha256(live.read_bytes()).hexdigest() != digest:
                    return None, [f"TASK_CANDIDATE_CHANGED: {path}"]
                try:
                    blob = self._git_bytes("cat-file", "blob", f"{sha}:{path}")
                except Exception:
                    return None, [f"TASK_COMMIT_MISSING_CANDIDATE: {path}"]
                if "sha256:" + hashlib.sha256(blob).hexdigest() != digest:
                    return None, [f"TASK_COMMIT_MISSING_CANDIDATE: {path}"]
            declared_mode = str(row.get("mode") or "")
            if declared_mode:
                tree_row = self._git("ls-tree", sha, "--", path).strip()
                actual_mode = tree_row.split(None, 1)[0] if tree_row else ""
                if actual_mode != declared_mode:
                    return None, [f"TASK_COMMIT_MODE_MISMATCH: {path} {actual_mode} != {declared_mode}"]
        commit = {"sha": sha, "tree": tree, "committed_at": self._now()}
        result, _view = self._task_first_gate(task_id, doc, commit, "COMMITTED")
        if result.get("result") != "PASS":
            return None, ["TASK_COMMIT_GATE_FAILED"] + (result.get("errors") or [])[:40]
        if self.generated:
            try:
                self._refresh_manifest()
            except Exception as exc:  # noqa: BLE001
                return None, [f"MANIFEST_REFRESH_FAILED: {type(exc).__name__}: {exc}"]
        attempts = [row for row in (doc.get("attempts") or []) if isinstance(row, dict)]
        for attempt in reversed(attempts):
            if str(attempt.get("status") or "") == "OPEN":
                attempt.update({"status": "COMMITTED", "ended_at": self._now()})
                break
        doc.update({"status": "COMMITTED", "commit": commit, "committed_at": self._now(),
                    "attempts": attempts})
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        for row in tasks_doc.get("tasks") or []:
            if isinstance(row, dict) and str(row.get("task_id")) == task_id:
                row.update({"status": "COMMITTED", "candidate_tree": candidate.get("digest"),
                            "commit_sha": sha, "commit_tree": tree,
                            "commit_candidate": candidate.get("digest"),
                            "status_source": "onepack run task-commit"})
        if write:
            atomic_many(self.root, [
                (self._task_run_path(task_id),
                 json.dumps(doc, ensure_ascii=False, indent=2) + "\n"),
                (self.root / "EXECUTION/TASKS.json",
                 json.dumps(tasks_doc, ensure_ascii=False, indent=2) + "\n"),
            ])
        return doc, []

    def run_task_done_first(self, task_id: str, write: bool = False):
        task_id = str(task_id)
        doc = self.load_task_run(task_id)
        if not doc:
            return None, ["TASK_RUN_NOT_STARTED"]
        if str(doc.get("status")) == "DONE":
            if str(doc.get("evidence_digest") or "") != self._task_evidence_digest(task_id):
                return None, ["TASK_EVIDENCE_CHANGED_AFTER_DONE"]
            commit_sha = str((doc.get("commit") or {}).get("sha") or "")
            head_now = self._git("rev-parse", "HEAD").strip()
            if (commit_sha and head_now != commit_sha
                    and not self._commit_superseded_safe(task_id, commit_sha, head_now)):
                return None, ["TASK_DONE_HEAD_MOVED"]
            return doc, []
        if str(doc.get("status")) != "COMMITTED":
            return None, [f"TASK_RUN_STATUS: {doc.get('status')}"]
        plan_problem = self._strict_plan_problem()
        if plan_problem:
            return None, [plan_problem]
        admission = self._task_chain_guard(task_id, "task-done", doc)
        if admission:
            return None, [admission]
        commit = doc.get("commit") if isinstance(doc.get("commit"), dict) else {}
        receipt_problem = self._persisted_review_problem(task_id, doc)
        if receipt_problem:
            return None, [receipt_problem]
        sha = str(commit.get("sha") or "")
        try:
            self._git("cat-file", "-e", f"{sha}^{{commit}}")
        except Exception:
            return None, ["TASK_COMMIT_MISSING"]
        try:
            head = self._git("rev-parse", "HEAD").strip()
        except Exception:
            head = ""
        if head != sha and not self._commit_superseded_safe(task_id, sha, head):
            return None, [f"TASK_DONE_HEAD_MOVED: HEAD {head} != Task commit {sha}"]
        if (self.candidate_manifest().get("worktree") or []):
            return None, ["TASK_DONE_CANDIDATE_DIRTY"]
        plan_task, _scopes, _sid = self._task_scope(task_id)
        matrix_errors = self._review_matrix_errors(task_id, plan_task or {})
        if matrix_errors:
            return None, ["TASK_REVIEW_MATRIX_FAILED"] + matrix_errors[:20]
        result, view = self._task_first_gate(task_id, doc, commit, "DONE")
        if result.get("result") != "PASS":
            return None, ["TASK_GATE_FAILED"] + (result.get("errors") or [])[:40]
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        for row in tasks_doc.get("tasks") or []:
            if isinstance(row, dict) and str(row.get("task_id")) == task_id:
                row.update({"status": "DONE",
                            "trust_basis": "LOCAL_HOST_SESSION_TRACEABLE_NOT_TAMPER_PROOF",
                            "candidate_tree": view.get("candidate_tree"),
                            "commit_sha": sha, "commit_tree": view.get("commit_tree"),
                            "commit_candidate": view.get("candidate_tree"),
                            "completed_at": self._now(),
                            "status_source": "onepack run task-done"})
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", task_id)
        receipt_rel = f"EXECUTION/GATES/TASK-{safe}.json"
        receipt = {"schema_version": "1.0", "kind": "TASK_DONE_GATE", "task_id": task_id,
                   "start_id": doc.get("start_id"), "run_id": doc.get("run_id"),
                   "candidate_digest": view.get("candidate_tree"),
                   "commit_sha": sha, "commit_tree": view.get("commit_tree"),
                   "trust_basis": "LOCAL_HOST_SESSION_TRACEABLE_NOT_TAMPER_PROOF",
                   "review_source": "TASK_RUN_AB_REVIEW", "gate_result": result,
                   "task_run_digest": canonical_digest({k: v for k, v in doc.items()
                                                        if k not in {"receipt_digest"}})}
        receipt["receipt_digest"] = canonical_digest(receipt)
        receipt["task_evidence_digest"] = self._task_evidence_digest(task_id)
        receipt["receipt_digest"] = canonical_digest(
            {k: v for k, v in receipt.items() if k != "receipt_digest"})
        attempts = [row for row in (doc.get("attempts") or []) if isinstance(row, dict)]
        for attempt in reversed(attempts):
            if str(attempt.get("status") or "") in {"OPEN", "COMMITTED"}:
                attempt.update({"status": "DONE", "ended_at": self._now()})
                break
        doc.update({"status": "DONE", "completed_at": self._now(),
                    "attempts": attempts,
                    "done_receipt": receipt_rel,
                    "evidence_digest": receipt["task_evidence_digest"]})
        if write:
            atomic_many(self.root, [
                (self._task_run_path(task_id),
                 json.dumps(doc, ensure_ascii=False, indent=2) + "\n"),
                (self.root / "EXECUTION/TASKS.json",
                 json.dumps(tasks_doc, ensure_ascii=False, indent=2) + "\n"),
                (self.root / receipt_rel,
                 json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"),
            ])
            state = load(self.root / "state/STATE.json", {}) or {}
            if isinstance(state, dict) and str(state.get("current_start")) == str(doc.get("start_id")):
                _plan_start, members = self._plan_start(str(doc.get("start_id")))
                done_ids = {str(t.get("task_id")) for t in tasks_doc.get("tasks") or []
                            if isinstance(t, dict) and str(t.get("status")) in {"DONE", "COMMITTED"}}
                remaining = [str(t.get("task_id")) for t in members
                             if str(t.get("task_id")) not in done_ids]
                state["current_task"] = remaining[0] if remaining else None
                atomic_text(self.root / "state/STATE.json",
                            json.dumps(state, ensure_ascii=False, indent=2) + "\n")
                self._sync_handoff_views(state, mid_run=True)
        return doc, []

    def run_task_stage_review(self, sid: str, role: str, verdict: str, reviewer: str,
                              summary: str, host_call_ref: str, context_id: str,
                              write: bool = False):
        sid = str(sid)
        plan_problem = self._strict_plan_problem()
        if plan_problem:
            return None, [plan_problem]
        admission = self.action_admission(sid, "stage-review")
        if admission:
            return None, [admission]
        plan_start, members = self._plan_start(sid)
        if not plan_start or not members:
            return None, ["START_NOT_FOUND"]
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        ledger = {str(t.get("task_id")): t for t in (tasks_doc.get("tasks") or [])
                  if isinstance(t, dict)}
        not_done = [str(t.get("task_id")) for t in members
                    if str((ledger.get(str(t.get("task_id"))) or {}).get("status")).upper() != "DONE"]
        if not_done:
            return None, ["START_TASKS_NOT_DONE"] + not_done[:20]
        role = str(role or "").upper()
        verdict = str(verdict or "").upper()
        if role not in {"A", "B", "SECURITY", "PERFORMANCE", "UX", "ACCESSIBILITY"}:
            return None, ["REVIEW_ROLE_INVALID"]
        if verdict not in {"PASS", "REJECT"}:
            return None, ["REVIEW_VERDICT_INVALID"]
        if not str(reviewer or "").strip() or not str(summary or "").strip():
            return None, ["REVIEWER_OR_SUMMARY_MISSING"]
        if not str(host_call_ref or "").strip() and not str(context_id or "").strip():
            return None, ["REVIEW_HOST_BINDING_MISSING"]
        tree = self._git("rev-parse", "HEAD^{tree}").strip()
        path = self.root / "EXECUTION/STAGE_REVIEWS.json"
        doc = load(path, {}) or {}
        records = [r for r in (doc.get("starts") or doc.get("records") or []) if isinstance(r, dict)]
        rec = next((r for r in records if str(r.get("start_id")) == sid), None)
        if rec is None:
            rec = {"start_id": sid, "integrated_tree": tree, "reviews": []}
            records.append(rec)
        elif str(rec.get("integrated_tree") or "") != tree:
            old_reviews = [r for r in (rec.get("reviews") or []) if isinstance(r, dict)]
            for old in old_reviews:
                if not old.get("superseded_by"):
                    old["superseded_by"] = "STAGE_TREE_CHANGED"
                    old["superseded_at"] = self._now()
            rec.setdefault("history", []).append({
                "integrated_tree": str(rec.get("integrated_tree") or ""),
                "reviews": old_reviews, "reason": "stage tree changed",
                "superseded_at": self._now(),
            })
            rec["integrated_tree"] = tree
        reviews = [r for r in (rec.get("reviews") or []) if isinstance(r, dict)]
        prior = next((r for r in reviews if str(r.get("stage") or r.get("role")) == role
                      and not r.get("superseded_by")), None)
        if prior is not None and str(prior.get("verdict") or "").upper() != "REJECT":
            return None, [f"STAGE_REVIEW_ROLE_DUPLICATE: {role}"]
        if prior is not None:
            prior["superseded_by"] = f"STAGE-{sid}-{role}-{reviewer}-{len(reviews)}"
            prior["superseded_at"] = self._now()
        if any(str(r.get("reviewer") or "").strip().casefold() == str(reviewer).strip().casefold()
               for r in reviews if not r.get("superseded_by")):
            return None, ["REVIEWER_NOT_INDEPENDENT"]
        reviews.append({
            "stage": role, "role": role, "reviewer": str(reviewer).strip(),
            "reviewer_role": "PRODUCT" if role == "A" else "ENGINEERING",
            "context_id": str(context_id or f"{sid}:{role}:{reviewer}:{len(reviews)}"),
            "run_id": f"STAGE-{sid}-{role}-{reviewer}-{len(reviews)}",
            "host_call_ref": str(host_call_ref or "").strip() or None,
            "verdict": verdict, "candidate_tree": tree, "integrated_tree": tree,
            "summary": str(summary).strip(), "reviewed_at": self._now(),
        })
        rec["reviews"] = reviews
        doc["starts"] = records
        if write:
            atomic_text(path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
        return doc, []

    @staticmethod
    def stage_risk_indicators(tasks: list[dict] | None) -> bool:
        risk_techniques = {"SECURITY", "DB_MIGRATION", "CONCURRENCY_IDEMPOTENCY",
                           "RECOVERY", "EVENTS_ASYNC", "PERFORMANCE"}
        risk_layers = {"security", "db", "database", "payment", "auth",
                       "concurrency", "recovery", "migration"}
        for task in tasks or []:
            if not isinstance(task, dict):
                continue
            for quality in task.get("quality_selection") or []:
                if not isinstance(quality, dict):
                    continue
                if (str(quality.get("decision") or "").upper() == "REQUIRED"
                        and str(quality.get("technique") or "").upper() in risk_techniques):
                    return True
            raw_layers = task.get("affected_layers")
            layers = ({str(x).strip().lower() for x in raw_layers}
                      if isinstance(raw_layers, list) else set())
            if layers & risk_layers or task.get("permissions"):
                return True
        return False

    @staticmethod
    def task_stage_review_mode(plan_start: dict | None,
                               tasks: list[dict] | None = None) -> str:
        """Choose START close review mode from declared or derived risk."""
        plan_start = plan_start if isinstance(plan_start, dict) else {}
        mode = str(plan_start.get("stage_review_mode") or "").upper()
        if (mode == "STAGE_AB_REQUIRED"
                or plan_start.get("stage_ab_required") is True
                or str(plan_start.get("risk") or "").lower() in {"high", "critical"}):
            return "STAGE_AB_REQUIRED"
        if mode in {"RISK_DERIVED", "AUTO"} and tasks is not None:
            risk_techniques = {"SECURITY", "DB_MIGRATION", "CONCURRENCY_IDEMPOTENCY",
                               "RECOVERY", "EVENTS_ASYNC", "PERFORMANCE"}
            risk_layers = {"security", "db", "database", "payment", "auth",
                           "concurrency", "recovery", "migration"}
            for task in tasks:
                if not isinstance(task, dict):
                    continue
                for quality in task.get("quality_selection") or []:
                    if not isinstance(quality, dict):
                        continue
                    if (str(quality.get("decision") or "").upper() == "REQUIRED"
                            and str(quality.get("technique") or "").upper() in risk_techniques):
                        return "STAGE_AB_REQUIRED"
                raw_layers = task.get("affected_layers")
                layers = ({str(x).strip().lower() for x in raw_layers}
                          if isinstance(raw_layers, list) else set())
                if layers & risk_layers:
                    return "STAGE_AB_REQUIRED"
                if task.get("permissions"):
                    return "STAGE_AB_REQUIRED"
        return "REUSE_VALID_TASK_REVIEWS"

    @classmethod
    def stage_reuse_problem(cls, plan_start: dict | None,
                            tasks: list[dict] | None) -> str | None:
        plan_start = plan_start if isinstance(plan_start, dict) else {}
        if (cls.task_stage_review_mode(plan_start, tasks) == "REUSE_VALID_TASK_REVIEWS"
                and cls.stage_risk_indicators(tasks)
                and not str(plan_start.get("no_new_stage_risk_reason") or "").strip()):
            return "STAGE_REUSE_REASON_REQUIRED"
        return None

    def _advance_task_first_chain(self, sid: str, start: dict, gate_rel: str,
                                  close_receipt: dict) -> None:
        state = self.load_chain_state()
        if not isinstance(state, dict) or not state:
            return
        if str(state.get("status") or "").upper() != "RUNNING":
            return
        if str(state.get("current") or "") != str(sid):
            return
        plan = load(self.root / "construction/CHAIN_PLAN.json", {}) or {}
        if str(plan.get("status") or "").upper() != "APPROVED":
            return
        receipt_rel = f"EXECUTION/CHAIN_RUNS/{re.sub(r'[^A-Za-z0-9_.-]+', '-', sid)}.json"
        chain_receipt = {
            "schema_version": "1.0", "kind": "CHAIN_RUN_RECEIPT", "start_id": sid,
            "run_id": "TASK-REUSE-" + sid, "status": "CLOSED",
            "closure_basis": "EXECUTION_EVIDENCE",
            "commit": {"sha": start.get("start_commit_sha"), "tree": start.get("start_commit_tree")},
            "candidate": {"digest": start.get("start_commit_candidate")},
            "close_gate": {"path": gate_rel, "digest": close_receipt.get("receipt_digest")},
            "closed_at": self._now(),
        }
        text = json.dumps(chain_receipt, ensure_ascii=False, indent=2) + "\n"
        atomic_text(self.root / receipt_rel, text)
        completed = [str(x) for x in (state.get("completed") or [])]
        if sid not in completed:
            completed.append(sid)
        state["completed"] = completed
        runs = state.get("runs") if isinstance(state.get("runs"), dict) else {}
        runs[sid] = {"run_id": chain_receipt["run_id"], "start_id": sid,
                     "commit_sha": start.get("start_commit_sha"),
                     "candidate_digest": start.get("start_commit_candidate"),
                     "closed_at": chain_receipt["closed_at"],
                     "receipt_path": receipt_rel,
                     "receipt_sha256": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()}
        state["runs"] = runs
        starts = [str(x) for x in (state.get("starts") or [])]
        remaining = [x for x in starts if x not in completed]
        state["chain_plan_digest"] = ("sha256:" + hashlib.sha256(
            (self.root / "construction/CHAIN_PLAN.json").read_bytes()).hexdigest())
        state["status"] = "RUNNING" if remaining else "COMPLETE"
        state["current"] = remaining[0] if remaining else None
        state["stop_reason"] = None
        state["updated_at"] = self._now()
        self.save_chain_state(state)

    @staticmethod
    def _task_commit_attempts(run: dict) -> list[dict]:
        """All authorized commit attempts for one Task, oldest first."""
        rows: list[dict] = []
        for entry in run.get("history") or []:
            if not isinstance(entry, dict) or str(entry.get("status")) not in {"COMMITTED", "DONE"}:
                continue
            commit = entry.get("commit") if isinstance(entry.get("commit"), dict) else {}
            if not str(commit.get("sha") or ""):
                continue
            rows.append({
                "sha": str(commit.get("sha")), "tree": str(commit.get("tree") or ""),
                "changed_paths": [str(x) for x in (entry.get("changed_paths") or [])],
                "reviews": [r for r in (entry.get("reviews") or []) if isinstance(r, dict)],
                "precommit": entry.get("precommit") if isinstance(entry.get("precommit"), dict) else {},
                "superseded": True,
            })
        commit = run.get("commit") if isinstance(run.get("commit"), dict) else {}
        if str(commit.get("sha") or ""):
            rows.append({
                "sha": str(commit.get("sha")), "tree": str(commit.get("tree") or ""),
                "changed_paths": [str(x) for x in (run.get("changed_paths") or [])],
                "reviews": [r for r in (run.get("reviews") or []) if isinstance(r, dict)],
                "precommit": run.get("precommit") if isinstance(run.get("precommit"), dict) else {},
                "superseded": False,
            })
        deduped: list[dict] = []
        for row in rows:
            if not deduped or deduped[-1]["sha"] != row["sha"]:
                deduped.append(row)
        return deduped

    def run_task_close(self, sid: str, write: bool = False):
        sid = str(sid)
        plan_problem = self._strict_plan_problem()
        if plan_problem:
            return None, [plan_problem]
        admission = self.action_admission(sid, "close")
        if admission:
            return None, [admission]
        if self._execution_gates_apply():
            legal = self.legal_gate(sid)
            if legal:
                return None, [legal]
            cognition = self.cognition_gate(sid)
            if cognition:
                return None, [str(cognition.get("error"))]
        plan_start, members = self._plan_start(sid)
        if not plan_start or not members:
            return None, ["START_NOT_FOUND"]
        group_rows = []
        for path in ((self.root / "state/RUN_GROUPS").glob("*.json")
                     if (self.root / "state/RUN_GROUPS").is_dir() else []):
            row = load(path, {}) or {}
            if str(row.get("start_id")) == sid:
                group_rows.append(row)
        if group_rows:
            open_groups = [str(r.get("group_id")) for r in group_rows
                           if str(r.get("status") or "").upper() != "CLOSED"]
            if open_groups:
                return None, [f"PARALLEL_GROUP_NOT_CLOSED: {open_groups[0]}"]
            head_now = self._git("rev-parse", "HEAD").strip()
            for row in group_rows:
                close_head = str(row.get("close_head") or "")
                if not close_head:
                    return None, ["PARALLEL_GROUP_CLOSE_STALE"]
                ancestor = subprocess.run(
                    ["git", "-C", str(self.root), "merge-base", "--is-ancestor",
                     close_head, head_now], capture_output=True).returncode == 0
                if not ancestor:
                    return None, ["PARALLEL_GROUP_CLOSE_STALE"]
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        ledger = {str(t.get("task_id")): t for t in (tasks_doc.get("tasks") or [])
                  if isinstance(t, dict)}
        not_done = [str(t.get("task_id")) for t in members
                    if str((ledger.get(str(t.get("task_id"))) or {}).get("status")).upper() != "DONE"]
        if not_done:
            return None, ["START_TASKS_NOT_DONE"] + not_done[:20]
        for task in members:
            tid = str(task.get("task_id"))
            plan_task, _scopes, _sid = self._task_scope(tid)
            matrix_errors = self._review_matrix_errors(tid, plan_task or {})
            if matrix_errors:
                return None, [f"TASK_REVIEW_MATRIX_FAILED: {tid}"] + matrix_errors[:20]
        task_runs = []
        for task in members:
            tid = str(task.get("task_id"))
            run = self.load_task_run(tid)
            if not run or str(run.get("status")) != "DONE":
                return None, [f"TASK_RUN_NOT_DONE: {tid}"]
            receipt_problem = self._task_first_receipt_problem(run)
            if receipt_problem:
                return None, [receipt_problem]
            task_runs.append(run)
        manifest = self.candidate_manifest()
        if (manifest.get("worktree") or []):
            return None, ["START_CANDIDATE_DIRTY"]
        head = self._git("rev-parse", "HEAD").strip()
        tree = self._git("rev-parse", "HEAD^{tree}").strip()
        candidate = str(manifest.get("digest") or "")
        commits = [str((r.get("commit") or {}).get("sha") or "") for r in task_runs]
        if any(not sha for sha in commits):
            return None, ["TASK_COMMIT_MISSING"]
        if head not in commits:
            return None, [f"START_COMMIT_NOT_TASK: HEAD {head} is not a Task commit"]
        anchors = [str(r.get("chain_anchor") or "") for r in task_runs]
        if any(not a for a in anchors):
            return None, ["TASK_CHAIN_ANCHOR_MISSING"]
        if len(set(anchors)) != 1:
            return None, ["TASK_CHAIN_ANCHOR_MISMATCH"]
        anchor = anchors[0]
        attempts: list[tuple[str, dict]] = []
        for task_run in task_runs:
            task_attempts = self._task_commit_attempts(task_run)
            if not task_attempts:
                return None, [f"TASK_COMMIT_MISSING: {task_run.get('task_id')}"]
            for attempt in task_attempts:
                reviews = {str(r.get("role")): r for r in (attempt.get("reviews") or [])
                           if isinstance(r, dict)}
                if (not {"A", "B"} <= set(reviews)) or any(
                        str(reviews[k].get("verdict")) != "PASS" for k in ("A", "B")):
                    return None, [f"TASK_CHAIN_ATTEMPT_UNREVIEWED: {task_run.get('task_id')} "
                                  f"{attempt.get('sha')}"]
                precommit = attempt.get("precommit") or {}
                if not str(precommit.get("receipt_digest") or ""):
                    return None, [f"TASK_CHAIN_ATTEMPT_NO_PRECOMMIT: {task_run.get('task_id')} "
                                  f"{attempt.get('sha')}"]
                try:
                    attempt_tree = self._git("rev-parse", f"{attempt['sha']}^{{tree}}").strip()
                except Exception:
                    return None, [f"TASK_CHAIN_ATTEMPT_MISSING: {attempt.get('sha')}"]
                if attempt.get("tree") and attempt_tree != attempt.get("tree"):
                    return None, [f"TASK_CHAIN_ATTEMPT_TREE: {attempt.get('sha')}"]
                attempts.append((str(task_run.get("task_id")), attempt))
        expected = [attempt["sha"] for _tid, attempt in attempts]
        try:
            chain = self._git("rev-list", "--reverse", "--ancestry-path",
                              f"{anchor}..{head}").splitlines()
        except Exception as exc:
            return None, [f"TASK_CHAIN_UNREADABLE: {exc}"]
        if chain != expected:
            return None, [f"TASK_CHAIN_EXTRA_ANCESTOR: chain={chain[:8]} commits={expected[:8]}"]
        baselines = [str(((r.get("admission_baseline") or r.get("baseline")) or {}).get("head") or "")
                     for r in task_runs]
        if any(not b for b in baselines):
            return None, ["TASK_BASELINE_MISSING"]
        for index, (task_run, commit) in enumerate(zip(task_runs, commits)):
            integration_parent = str((task_run.get("integration") or {}).get("parent") or "")
            declared_baseline = integration_parent or baselines[index]
            if index > 0 and declared_baseline != commits[index - 1]:
                return None, [f"TASK_CHAIN_BASELINE_MISMATCH: {task_run.get('task_id')} "
                              f"baseline={declared_baseline} previous={commits[index - 1]}"]
        for task_run, commit in zip(task_runs, commits):
            try:
                self._git("merge-base", "--is-ancestor", commit, head)
            except Exception:
                return None, [f"TASK_COMMIT_NOT_ANCESTOR: {task_run.get('task_id')}:{commit}"]
            if str(task_run.get("evidence_digest") or "") != self._task_evidence_digest(
                    str(task_run.get("task_id"))):
                return None, [f"TASK_EVIDENCE_CHANGED_AFTER_DONE: {task_run.get('task_id')}"]
        for task_run in task_runs:
            problem = self._persisted_review_problem(str(task_run.get("task_id")), task_run)
            if problem:
                return None, [problem]
        stage_mode = self.task_stage_review_mode(plan_start, members)
        stage_reuse = self.stage_reuse_problem(plan_start, members)
        if stage_reuse:
            return None, [stage_reuse]
        start = {
            "start_id": sid, "start_status": "CLOSED_DONE", "status": "CLOSED_DONE",
            "task_ids": [str(t.get("task_id")) for t in members],
            "included_tasks": [str(t.get("task_id")) for t in members],
            "integrated_tree": tree, "start_commit_sha": head,
            "start_commit_tree": tree, "start_commit_candidate": tree,
            "included_task_commits": commits, "commit_scope": "TASK_REUSE",
            "start_commit_may_reuse_task_sha": True,
            "integration_acceptance_id": str(plan_start.get("integration_acceptance_id") or ""),
            "stage_review_mode": stage_mode,
            "no_new_stage_risk_reason": ("stage A/B required by declared START risk"
                                         if stage_mode == "STAGE_AB_REQUIRED"
                                         else "all Task commits and reviews are on the integrated tree"),
            "task_review_refs": [str(r.get("run_id")) for r in task_runs],
            "case_run_refs": [],
        }
        gate = execution_gate.Gate(self.root)
        gate.strict_evidence = True
        ledger_start = gate.start_by.get(sid) or {}
        for key in ("regression_scope", "regression_results"):
            if ledger_start.get(key) is not None:
                start[key] = ledger_start[key]
        gate.start_by[sid] = start
        aid = str(start.get("integration_acceptance_id") or "")
        gate_row = gate.gate_by.get(aid) if aid else None
        integration_ev = {}
        if gate_row is not None and gate_row.get("evidence_id"):
            start["case_run_refs"] = [str(gate_row.get("evidence_id"))]
            integration_ev = gate.evidence_for(gate_row) or {}
            if (str(integration_ev.get("git_tree") or "")
                    and str(integration_ev.get("git_tree")) != tree):
                return None, ["INTEGRATION_EVIDENCE_TREE: evidence was captured on another Git tree"]
            if (str(integration_ev.get("evidence_level") or "").upper() == "HOST_VERIFIED"
                    and integration_ev.get("worktree_clean") is not True):
                return None, ["INTEGRATION_EVIDENCE_DIRTY: evidence was captured on a dirty worktree"]
        result = gate.check_start(sid, require_closed=True, start_override=start)
        if result.get("result") != "PASS":
            return None, ["START_CLOSE_GATE_FAILED"] + (result.get("errors") or [])[:40]
        starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
        for row in starts_doc.get("starts") or []:
            if isinstance(row, dict) and str(row.get("start_id")) == sid:
                row.update(start)
        if write:
            gate_rel = f"EXECUTION/GATES/START-{re.sub(r'[^A-Za-z0-9_.-]+', '-', sid)}.json"
            task_receipt_digests = {}
            task_gate_results = {}
            for task in members:
                tid = str(task.get("task_id"))
                rel = f"EXECUTION/GATES/TASK-{re.sub(r'[^A-Za-z0-9_.-]+', '-', tid)}.json"
                receipt_data = load(self.root / rel, None)
                if isinstance(receipt_data, dict) and receipt_data.get("receipt_digest"):
                    task_receipt_digests[tid] = {
                        "path": rel, "digest": receipt_data.get("receipt_digest"),
                        "file_sha256": file_digest(self.root / rel)}
                    task_gate_results[tid] = receipt_data.get("gate_result")
            effective_now = load(self.root / "construction/effective-plan.json", {}) or {}
            receipt = {"schema_version": "1.0", "kind": "START_CLOSE_GATE",
                       "start_id": sid, "run_id": "TASK-REUSE-" + sid,
                       "status": "CLOSED_DONE", "candidate_digest": tree,
                       "integrated_tree": tree, "commit_sha": head, "commit_tree": tree,
                       "start_commit_sha": head, "start_commit_tree": tree,
                       "included_task_commits": commits,
                       "task_review_refs": start["task_review_refs"],
                       "baseline_claims": {},
                       "plan_digest": str(effective_now.get("plan_digest") or ""),
                       "plan_task_ids": sorted(str(t.get("task_id")) for t in members),
                       "task_receipt_digests": task_receipt_digests,
                       "task_gate_results": task_gate_results,
                       "integration_evidence": (
                           {"evidence_id": integration_ev.get("evidence_id"),
                            "digest": canonical_digest(integration_ev)}
                           if integration_ev else {}),
                       "close_digests": {
                           "ONEPACK_PLAN.json": file_digest(self.root / "ONEPACK_PLAN.json"),
                           "EXECUTION/RUNTIME_CONTRACT.json": file_digest(
                               self.root / "EXECUTION/RUNTIME_CONTRACT.json"),
                           "effective_plan_content_digest": str(
                               effective_now.get("content_digest") or ""),
                           "effective_plan_digest": str(effective_now.get("plan_digest") or ""),
                           "runtime_actual": canonical_digest(manifest.get("runtime_actual") or {}),
                           "admission_path": "", "admission_digest": "",
                       },
                       "gate_result": result, "created_at": self._now()}
            receipt = self._sign_close_receipt(receipt)
            receipt["receipt_digest"] = canonical_digest(receipt)
            atomic_text(self.root / gate_rel,
                        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
            for row in starts_doc.get("starts") or []:
                if isinstance(row, dict) and str(row.get("start_id")) == sid:
                    row["close_gate"] = {"path": gate_rel, "digest": receipt["receipt_digest"],
                                         "file_sha256": file_digest(self.root / gate_rel)}
            atomic_text(self.root / "EXECUTION/STARTS.json",
                        json.dumps(starts_doc, ensure_ascii=False, indent=2) + "\n")
            self._advance_task_first_chain(sid, start, gate_rel, receipt)
            state = load(self.root / "state/STATE.json", {}) or {}
            if str(state.get("current_start") or "") == sid:
                state["current_start"] = None
                state["current_task"] = None
                atomic_text(self.root / "state/STATE.json",
                            json.dumps(state, ensure_ascii=False, indent=2) + "\n")
                self._sync_handoff_views(state, mid_run=False)
        return {"start_id": sid, "status": "CLOSED_DONE", "integrated_tree": tree,
                "start_commit_sha": head, "included_task_commits": commits,
                "gate_result": result}, []

    def run_task_done(self, task_id: str, write: bool = False):
        """Legal Task DONE entry: re-derive the Task gate from recorded evidence."""
        if self.load_task_run(task_id):
            return self.run_task_done_first(task_id, write)
        if self._strict_evidence():
            return None, ["TASK_LIFECYCLE_REQUIRED"]
        doc = self.load_run()
        if not doc:
            return None, ["RUN_NOT_STARTED"]
        status = str(doc.get("status") or "")
        if status not in {"COMMITTED", "CLOSED_CLAIMED"}:
            return None, ["RUN_NOT_COMMITTED" if status == "FROZEN" else f"RUN_STATUS: {status}"]
        plan_problem = self.plan_binding_problem()
        if plan_problem:
            return None, [plan_problem]
        admission = self.action_admission(str(doc.get("start_id")), "task-done")
        if admission:
            return None, [admission]
        identity = self._run_identity(doc)
        if not identity["candidate_digest"] or not identity["commit_sha"]:
            return None, ["RUN_COMMIT_MISSING"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}", str(task_id)):
            return None, ["TASK_ID_UNSAFE"]
        _plan_start, plan_members = self._plan_start(identity["start_id"])
        if not _plan_start:
            return None, ["START_NOT_FOUND"]
        set_problem = self._task_set_problem(identity["start_id"], plan_members)
        if set_problem:
            return None, [set_problem]
        plan_by_id = {str(t.get("task_id")): t for t in plan_members}
        if str(task_id) not in plan_by_id:
            return None, ["TASK_NOT_IN_RUN"]
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        ledger_by_id = {str(t.get("task_id")): t for t in (tasks_doc.get("tasks") or [])
                        if isinstance(t, dict)}
        task = ledger_by_id.get(str(task_id))
        if not task:
            return None, ["TASK_NOT_FOUND"]
        for dep in plan_by_id[str(task_id)].get("depends_on") or []:
            dep_task = ledger_by_id.get(str(dep))
            if dep_task and str(dep_task.get("status") or "").upper() not in {"DONE", "COMMITTED"}:
                return None, [f"TASK_DEPENDENCY_NOT_DONE: {dep}"]
        records, file_errors = evidence_check.load_records(self.root)
        task_records = [r for r in records if str(r.get("task_id")) == str(task_id)]
        strict_evidence = self._strict_evidence()
        errors = list(file_errors) + evidence_check.validate_records(
            task_records, self.root, strict=strict_evidence)
        review_records, review_file_errors = review_check.load_records_checked(self.root)
        errors += review_file_errors
        task_reviews = [r for r in review_records if str(r.get("task_id")) == str(task_id)]
        errors += self._review_matrix_errors(
            task_id, plan_by_id.get(str(task_id)) or task)
        gate, _view = self._task_gate(task, doc, identity)
        result = gate.check_task(str(task_id), status_override="DONE")
        errors += result.get("errors") or []
        if errors:
            return None, ["TASK_GATE_FAILED"] + errors[:40]
        refs = []
        for row in task_records:
            eid = str(row.get("evidence_id") or "")
            if eid and eid not in refs:
                refs.append(eid)
        for aid in plan_by_id[str(task_id)].get("acceptance_ids") or []:
            gate_row = next((g for g in gate.gates
                             if str(g.get("gate_id") or g.get("acceptance_id")) == str(aid)), None)
            eid = str((gate_row or {}).get("evidence_id") or "")
            if eid and eid not in refs:
                refs.append(eid)
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(task_id))
        receipt_rel = f"EXECUTION/GATES/TASK-{safe}.json"
        task.update({
            "status": "DONE",
            "trust_basis": "LOCAL_HOST_SESSION_TRACEABLE_NOT_TAMPER_PROOF",
            "candidate_tree": identity["candidate_digest"],
            "commit_sha": identity["commit_sha"],
            "commit_tree": identity["commit_tree"],
            "commit_candidate": identity["candidate_digest"],
            "evidence_refs": refs,
            "completed_at": self._now(),
            "status_source": "onepack run task-done",
            "done_receipt": {"path": receipt_rel},
        })
        if write:
            atomic_text(self.root / "EXECUTION/TASKS.json",
                        json.dumps(tasks_doc, ensure_ascii=False, indent=2) + "\n")
            receipt = {
                "schema_version": "1.0", "kind": "TASK_DONE_GATE",
                "task_id": str(task_id), "start_id": identity["start_id"],
                "run_id": identity["run_id"],
                "candidate_digest": identity["candidate_digest"],
                "commit_sha": identity["commit_sha"], "commit_tree": identity["commit_tree"],
                "review_source": "REVIEW_RECEIPTS" if task_reviews else "RUN_AB_REVIEW",
                "gate_result": result,
                "task_record_digest": canonical_digest(
                    {k: v for k, v in task.items() if k != "done_receipt"}),
                "task_evidence_digests": self._task_evidence_binding(
                    task, plan_by_id.get(str(task_id))),
                "created_at": self._now(),
            }
            receipt["receipt_digest"] = canonical_digest(receipt)
            atomic_text(self.root / receipt_rel,
                        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
            receipts = doc.get("task_receipts") if isinstance(doc.get("task_receipts"), dict) else {}
            receipts[str(task_id)] = {"path": receipt_rel, "digest": receipt["receipt_digest"],
                                      "file_sha256": file_digest(self.root / receipt_rel),
                                      "recorded_at": self._now()}
            doc["task_receipts"] = receipts
            self.save_run(doc)
            doc = self.load_run()
            state = load(self.root / "state/STATE.json", {}) or {}
            if str(state.get("current_start") or "") == identity["start_id"]:
                remaining = [t for t in ledger_by_id.values()
                             if str(t.get("start_id")) == identity["start_id"]
                             and str(t.get("status") or "").upper() not in {"DONE", "COMMITTED"}]
                state["current_task"] = str(remaining[0].get("task_id")) if remaining else None
                atomic_text(self.root / "state/STATE.json",
                            json.dumps(state, ensure_ascii=False, indent=2) + "\n")
                self._sync_handoff_views(state, mid_run=True)
        return doc, []

    # ---------- parallel Task groups (TASK_PARALLEL) ----------

    def parallel_groups(self) -> list[dict]:
        for rel in ("construction/effective-plan.json", "ONEPACK_PLAN.json"):
            doc = load(self.root / rel, {}) or {}
            rows = doc.get("parallel_groups") if isinstance(doc, dict) else None
            if isinstance(rows, list) and rows:
                return [r for r in rows if isinstance(r, dict)]
        return []

    def _group_path(self, group_id: str) -> Path:
        return self.root / "state/RUN_GROUPS" / f"{_safe_token(group_id)}.json"

    def load_group(self, group_id: str) -> dict:
        doc = load(self._group_path(group_id), {}) or {}
        return doc if isinstance(doc, dict) else {}

    def _save_group(self, group_id: str, doc: dict) -> None:
        doc["revision"] = _int(doc.get("revision"), 0) + 1
        doc["updated_at"] = self._now()
        atomic_text(self._group_path(group_id),
                    json.dumps(doc, ensure_ascii=False, indent=2) + "\n")

    def _active_group_ids(self) -> list[str]:
        out = []
        folder = self.root / "state/RUN_GROUPS"
        for path in (folder.glob("*.json") if folder.is_dir() else []):
            row = load(path, {}) or {}
            if str(row.get("status") or "").upper() in {"OPEN", "ACTIVE", "INTEGRATING"}:
                out.append(str(row.get("group_id") or path.stem))
        return sorted(set(out))

    def _parallel_worktree_problem(self, worktree: str, base_commit: str) -> str | None:
        raw = str(worktree or "").strip()
        if not raw:
            return "PARALLEL_WORKTREE_MISSING"
        path = Path(raw)
        if not path.is_absolute():
            return "PARALLEL_WORKTREE_NOT_ABSOLUTE"
        try:
            resolved = path.resolve()
        except Exception:
            return "PARALLEL_WORKTREE_INVALID"
        if not resolved.is_dir():
            return "PARALLEL_WORKTREE_MISSING"
        try:
            resolved.relative_to(self.root.resolve())
            return "PARALLEL_WORKTREE_INSIDE_PACKAGE"
        except ValueError:
            pass
        try:
            top = subprocess.run(["git", "-C", str(resolved), "rev-parse", "--show-toplevel"],
                                 capture_output=True, text=True, check=True).stdout.strip()
            head = subprocess.run(["git", "-C", str(resolved), "rev-parse", "HEAD"],
                                  capture_output=True, text=True, check=True).stdout.strip()
        except Exception:
            return "PARALLEL_WORKTREE_NOT_GIT"
        if Path(top).resolve() != resolved:
            return "PARALLEL_WORKTREE_NOT_ROOT"
        if head != str(base_commit):
            return f"PARALLEL_WORKTREE_BASE_MISMATCH: {head}"
        status = subprocess.run(["git", "-C", str(resolved), "status", "--porcelain=v1", "-z",
                                 "--untracked-files=all"], capture_output=True, text=True)
        if status.returncode != 0:
            return "PARALLEL_WORKTREE_NOT_GIT"
        for item in status.stdout.split("\0"):
            if not item:
                continue
            rel = item[3:] if len(item) > 3 else ""
            if rel and not rel.startswith(("state/", "EXECUTION/", "evidence/",
                                           "MANIFEST.sha256", "HANDOFF",
                                           "PACKAGE_STATUS.json", "STARTS.md",
                                           "START_HERE.md")):
                return f"PARALLEL_WORKTREE_DIRTY: {rel}"
        return None

    @staticmethod
    def _parallel_isolation_problem(members: list[str], isolation: dict) -> str | None:
        databases, logs = {}, {}
        ports: dict[str, set[str]] = {}
        resources: dict[str, set[str]] = {}
        for tid in members:
            row = isolation.get(tid) if isinstance(isolation, dict) else None
            if not isinstance(row, dict):
                return f"PARALLEL_ISOLATION_INCOMPLETE: {tid}"
            namespace = str(row.get("database_namespace") or "").strip()
            log_dir = str(row.get("log_dir") or "").strip()
            port_rows = row.get("ports")
            if not namespace or not log_dir or not isinstance(port_rows, list) or not port_rows:
                return f"PARALLEL_ISOLATION_INCOMPLETE: {tid}"
            log_key = os.path.realpath(log_dir)
            resources[tid] = {str(x).strip() for x in (row.get("test_resources") or [])
                              if str(x).strip()}
            if namespace in databases:
                return f"PARALLEL_ISOLATION_SHARED: database {namespace} ({databases[namespace]},{tid})"
            if log_key in logs:
                return f"PARALLEL_ISOLATION_SHARED: log_dir {log_dir} ({logs[log_key]},{tid})"
            databases[namespace] = tid
            logs[log_key] = tid
            ports[tid] = {str(x).strip() for x in port_rows if str(x).strip()}
            if not ports[tid]:
                return f"PARALLEL_ISOLATION_INCOMPLETE: {tid}"
        order = list(members)
        for i, left in enumerate(order):
            for right in order[i + 1:]:
                if ports[left] & ports[right]:
                    shared = sorted(ports[left] & ports[right])[0]
                    return f"PARALLEL_ISOLATION_SHARED: port {shared} ({left},{right})"
                if resources[left] & resources[right]:
                    shared = sorted(resources[left] & resources[right])[0]
                    return f"PARALLEL_ISOLATION_SHARED: test_resource {shared} ({left},{right})"
        return None

    def group_open(self, sid: str, group_id: str, worktrees: dict[str, str],
                   isolation: dict[str, dict], write: bool = False):
        sid, group_id = str(sid), str(group_id)
        plan_problem = self._strict_plan_problem()
        if plan_problem:
            return None, [plan_problem]
        group = next((g for g in self.parallel_groups()
                      if str(g.get("group_id")) == group_id), None)
        if not group:
            return None, ["PARALLEL_GROUP_NOT_DECLARED"]
        if str(group.get("start_id") or "") != sid:
            return None, ["PARALLEL_GROUP_START_MISMATCH"]
        if str(group.get("base") or "START_ENTRY") != "START_ENTRY":
            return None, ["PARALLEL_BASE_UNSUPPORTED"]
        if str(group.get("integration") or "SERIAL_REPLAY") != "SERIAL_REPLAY":
            return None, ["PARALLEL_INTEGRATION_UNSUPPORTED"]
        members = [str(x) for x in (group.get("task_ids") or [])]
        order = [str(x) for x in (group.get("order") or members)]
        if len(members) < 2 or len(set(members)) != len(members) or set(order) != set(members):
            return None, ["PARALLEL_GROUP_INVALID_MEMBERS"]
        run = self.load_run()
        if run and (str(run.get("start_id")) != sid
                    or str(run.get("status") or "").upper() != "ADMITTED"):
            return None, [f"PARALLEL_START_RUN_ACTIVE: {run.get('status')}"]
        admission = self.action_admission(sid, "begin")
        if admission:
            return None, [admission]
        active_groups = self._active_group_ids()
        if active_groups:
            return None, [f"PARALLEL_GROUP_ACTIVE: {active_groups[0]}"]
        _plan_start, plan_members = self._plan_start(sid)
        by_id = {str(t.get("task_id")): t for t in plan_members}
        missing = [tid for tid in members if tid not in by_id]
        if missing:
            return None, [f"PARALLEL_TASK_NOT_IN_START: {missing[0]}"]
        plan_order = [str(t.get("task_id")) for t in plan_members
                      if str(t.get("task_id")) in set(members)]
        if order != plan_order:
            return None, ["PARALLEL_ORDER_MISMATCH"]
        for path in ((self.root / "state/TASK_RUNS").glob("*.json")
                     if (self.root / "state/TASK_RUNS").is_dir() else []):
            row = load(path, {}) or {}
            status = str(row.get("status") or "").upper()
            if status in {"ADMITTED", "FROZEN", "COMMITTED"}:
                if str(row.get("start_id")) == sid:
                    return None, [f"PARALLEL_TASK_RUN_ACTIVE: {row.get('task_id')}"]
                return None, [f"PARALLEL_OTHER_START_ACTIVE: "
                              f"{row.get('start_id')}:{row.get('task_id')}"]
        ledger = {str(t.get("task_id")): t for t in self._ledger_tasks(sid)}
        for tid in members:
            for dep in by_id[tid].get("depends_on") or []:
                dep = str(dep)
                if dep in members:
                    return None, [f"PARALLEL_INTERNAL_DEPENDENCY: {tid}->{dep}"]
                row = ledger.get(dep) or {}
                if str(row.get("status") or "").upper() not in {"DONE", "COMMITTED"}:
                    return None, [f"PARALLEL_DEPENDENCY_NOT_DONE: {tid}->{dep}"]
        for i, left in enumerate(members):
            for right in members[i + 1:]:
                hit = parallel_scope_overlap(_task_scope_values(by_id[left]),
                                             _task_scope_values(by_id[right]))
                if hit:
                    return None, [f"PARALLEL_WRITE_OVERLAP: {left}:{hit[0]} <> {right}:{hit[1]}"]
        authorization = load(self.root / "EXECUTION/AUTHORIZATION.json", {}) or {}
        budget = authorization.get("budget") if isinstance(authorization.get("budget"), dict) else {}
        max_writers = _int(budget.get("max_parallel_writers"), 1)
        if max_writers < len(members):
            return None, [f"PARALLEL_BUDGET_TOO_LOW: {max_writers} < {len(members)}"]
        manifest = self.candidate_manifest()
        if manifest.get("worktree"):
            return None, [f"PARALLEL_BASE_DIRTY: {manifest['worktree'][0].get('path')}"]
        base_commit = str(manifest.get("head") or "")
        base_tree = str(manifest.get("tree") or "")
        chain_anchor = base_commit
        for path in ((self.root / "state/TASK_RUNS").glob("*.json")
                     if (self.root / "state/TASK_RUNS").is_dir() else []):
            row = load(path, {}) or {}
            if (str(row.get("start_id")) == sid
                    and str(row.get("chain_anchor") or "").strip()):
                chain_anchor = str(row.get("chain_anchor")).strip()
                break
        if set(worktrees) != set(members):
            return None, ["PARALLEL_WORKTREE_SET_MISMATCH"]
        resolved: dict[str, Path] = {}
        for tid in members:
            problem = self._parallel_worktree_problem(worktrees.get(tid, ""), base_commit)
            if problem:
                return None, [f"{problem} [{tid}]"]
            path = Path(worktrees[tid]).resolve()
            if str(path) in {str(x) for x in resolved.values()}:
                return None, [f"PARALLEL_WORKTREE_DUPLICATE: {tid}"]
            resolved[tid] = path
            for rel in ("ONEPACK_PLAN.json", "construction/effective-plan.json",
                        "EXECUTION/AUTHORIZATION.json", "EXECUTION/ACCEPTANCE.json"):
                left = path / rel
                right = self.root / rel
                if (file_digest(left) if left.is_file() else "") != (
                        file_digest(right) if right.is_file() else ""):
                    return None, [f"PARALLEL_WORKTREE_PLAN_MISMATCH: {tid}:{rel}"]
        isolation_problem = self._parallel_isolation_problem(members, isolation)
        if isolation_problem:
            return None, [isolation_problem]
        listed = subprocess.run(["git", "-C", str(self.root), "worktree", "list", "--porcelain"],
                                capture_output=True, text=True).stdout
        registered = {str(Path(line.split(" ", 1)[1]).resolve())
                      for line in listed.splitlines() if line.startswith("worktree ")}
        for tid, path in resolved.items():
            if str(path) not in registered:
                return None, [f"PARALLEL_WORKTREE_NOT_REGISTERED: {tid}"]
        effective = load(self.root / "construction/effective-plan.json", {}) or {}
        plan_digest = str((effective or {}).get("plan_digest") or "")
        group_doc = {
            "schema_version": "1.0", "kind": "RUN_GROUP",
            "group_id": group_id, "start_id": sid, "status": "ACTIVE",
            "base_commit": base_commit, "base_tree": base_tree,
            "chain_anchor": chain_anchor,
            "plan_digest": plan_digest, "order": order,
            "members": [{
                "task_id": tid, "worktree": str(resolved[tid]),
                "lease_id": "", "fencing_token": "",
                "isolation": isolation.get(tid) or {},
                "import": {"status": "PENDING"}, "integration": {"status": "PENDING"},
            } for tid in order],
            "created_at": self._now(), "updated_at": self._now(),
        }
        leases: dict[str, dict] = {}
        for member in group_doc["members"]:
            tid = member["task_id"]
            lease = {
                "schema_version": "1.0", "kind": "GROUP_LEASE",
                "group_id": group_id, "start_id": sid, "task_id": tid,
                "lease_id": "LEASE-" + hashlib.sha256(
                    f"{group_id}\n{tid}\n{base_commit}\n{secrets.token_hex(8)}".encode("utf-8")
                ).hexdigest()[:16],
                "fencing_token": secrets.token_hex(16),
                "base_commit": base_commit, "base_tree": base_tree,
                "chain_anchor": chain_anchor, "plan_digest": plan_digest,
                "authorization_id": str((authorization or {}).get("authorization_id") or ""),
                "worktree": str(resolved[tid]), "created_at": self._now(),
            }
            lease["digest"] = canonical_digest(lease)
            leases[tid] = lease
            member["lease_id"] = lease["lease_id"]
            member["fencing_token"] = lease["fencing_token"]
        if write:
            for tid, lease in leases.items():
                folder = resolved[tid] / "state/GROUP_LEASES"
                folder.mkdir(parents=True, exist_ok=True)
                atomic_text(folder / f"{_safe_token(tid)}.json",
                            json.dumps(lease, ensure_ascii=False, indent=2) + "\n")
            state = load(self.root / "state/STATE.json", {}) or {}
            if isinstance(state, dict):
                state["execution_mode"] = "TASK_PARALLEL"
                state["active_group"] = group_id
                state["parallel_groups"] = [str(g.get("group_id"))
                                            for g in self.parallel_groups()]
                atomic_text(self.root / "state/STATE.json",
                            json.dumps(state, ensure_ascii=False, indent=2) + "\n")
            self._save_group(group_id, group_doc)
            for member in group_doc["members"]:
                self._import_ledger_snapshot(Path(member["worktree"]))
            group_doc = self.load_group(group_id)
        return group_doc, []

    def _import_ledger_snapshot(self, worktree: Path) -> None:
        """Give a worker the coordinator's mutable ledger snapshot."""
        source = self.root / "state"
        target = worktree / "state"
        if not source.is_dir():
            return
        target.mkdir(parents=True, exist_ok=True)
        for path in source.rglob("*"):
            if path.is_dir():
                continue
            rel = path.relative_to(source)
            if str(rel).startswith("RUN_GROUPS"):
                continue
            out = target / rel
            if out.exists() and out.read_bytes() != path.read_bytes():
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, out)
        for rel in ("EXECUTION/TASKS.json", "EXECUTION/STARTS.json",
                    "EXECUTION/AUTHORIZATION.json", "EXECUTION/ACCEPTANCE.json",
                    "EXECUTION/COVERAGE.json", "EXECUTION/TEST_MATRIX.json"):
            source_file = self.root / rel
            if source_file.is_file():
                target_file = worktree / rel
                target_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_file, target_file)

    @staticmethod
    def _import_tree(source: Path, target: Path) -> str | None:
        if not source.is_dir():
            return None
        for path in source.rglob("*"):
            if not path.is_file() and not path.is_symlink():
                continue
            rel = path.relative_to(source)
            out = target / rel
            if out.exists() or out.is_symlink():
                if (path.is_symlink() != out.is_symlink()) or (
                        path.is_file() and out.is_file() and path.read_bytes() != out.read_bytes()):
                    return f"PARALLEL_IMPORT_COLLISION: {rel}"
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            if path.is_symlink():
                os.symlink(os.readlink(path), out)
            else:
                shutil.copy2(path, out)
        return None

    def run_task_export(self, task_id: str, out: str, write: bool = False):
        task_id = str(task_id)
        doc = self.load_task_run(task_id)
        if not doc:
            return None, ["TASK_RUN_NOT_STARTED"]
        if str(doc.get("status")) != "FROZEN":
            return None, [f"TASK_RUN_STATUS: {doc.get('status')}"]
        group_id = str(doc.get("group_id") or "")
        if not group_id:
            return None, ["PARALLEL_TASK_NOT_IN_GROUP"]
        lease = load(self.root / "state/GROUP_LEASES" / f"{_safe_token(task_id)}.json", {}) or {}
        if str(lease.get("fencing_token") or "") != str(doc.get("fencing_token") or ""):
            return None, ["PARALLEL_LEASE_STALE"]
        frozen = doc.get("candidate") if isinstance(doc.get("candidate"), dict) else {}
        live = self.candidate_manifest()
        if self.candidate_content_digest(live) != self.candidate_content_digest(frozen):
            return None, ["PARALLEL_CANDIDATE_DRIFT"]
        records, record_errors = evidence_check.load_records(self.root)
        if record_errors:
            return None, record_errors[:1]
        evidence_rows = [r for r in records if str(r.get("task_id")) == task_id]
        receipts = load(self.root / "EXECUTION/REVIEW_RECEIPTS.json", {}) or {}
        review_row = next((r for r in (receipts.get("tasks") or receipts.get("records") or [])
                           if isinstance(r, dict) and str(r.get("task_id")) == task_id), None)
        pre = doc.get("precommit") if isinstance(doc.get("precommit"), dict) else {}
        pre_rel = str(pre.get("path") or "")
        if not pre_rel or not (self.root / pre_rel).is_file():
            return None, ["TASK_PRECOMMIT_RECEIPT_MISSING"]
        calls = []
        for review in doc.get("reviews") or []:
            if not isinstance(review, dict):
                continue
            rel = str(review.get("host_receipt_path") or "")
            if rel and (self.root / rel).is_file():
                calls.append({"path": rel, "sha256": file_digest(self.root / rel),
                              "record": load(self.root / rel, {})})
        tdd = []
        folder = self.root / "EXECUTION/TDD_RED"
        for path in sorted(folder.glob(f"{_safe_token(task_id).replace('-', '_')}-*.json")):
            tdd.append({"path": str(path.relative_to(self.root)),
                        "sha256": file_digest(path), "record": load(path, {})})
        artifacts = []
        seen = set()
        for row in evidence_rows + [x.get("record") for x in tdd if isinstance(x.get("record"), dict)]:
            for artifact in (row or {}).get("artifacts") or []:
                if not isinstance(artifact, dict):
                    continue
                rel = str(artifact.get("path") or "")
                if not rel or rel in seen:
                    continue
                seen.add(rel)
                path = self.root / rel
                artifacts.append({"path": rel, "exists": path.is_file(),
                                  "sha256": file_digest(path) if path.is_file() else "",
                                  "bytes": path.stat().st_size if path.is_file() else 0})
        body = {
            "schema_version": "1.0", "kind": "PARALLEL_TASK_BUNDLE",
            "group_id": group_id, "start_id": str(doc.get("start_id") or ""),
            "task_id": task_id, "worktree": str(self.root.resolve()),
            "base_commit": str(lease.get("base_commit") or ""),
            "lease_id": str(lease.get("lease_id") or ""),
            "fencing_token": str(lease.get("fencing_token") or ""),
            "plan_digest": str(lease.get("plan_digest") or ""),
            "candidate_digest": str(frozen.get("digest") or ""),
            "candidate_manifest": frozen, "changed_paths": list(doc.get("changed_paths") or []),
            "task_run": doc, "evidence": evidence_rows,
            "review_receipt": review_row, "review_calls": calls,
            "tdd_records": tdd, "artifacts": artifacts,
            "precommit": {"path": pre_rel, "record": load(self.root / pre_rel, {})},
            "exported_at": self._now(),
        }
        body["bundle_digest"] = canonical_digest(body)
        if write:
            atomic_text(Path(out), json.dumps(body, ensure_ascii=False, indent=2) + "\n")
        return {"bundle_path": str(out), "bundle_digest": body["bundle_digest"],
                "task_id": task_id, "group_id": group_id,
                "candidate_digest": body["candidate_digest"], "written": bool(write)}, []

    def group_import(self, group_id: str, task_id: str, bundle_path: str,
                     write: bool = False):
        group_id, task_id = str(group_id), str(task_id)
        plan_problem = self._strict_plan_problem()
        if plan_problem:
            return None, [plan_problem]
        group = self.load_group(group_id)
        if not group:
            return None, ["PARALLEL_GROUP_NOT_FOUND"]
        if str(group.get("status") or "").upper() not in {"ACTIVE", "INTEGRATING"}:
            return None, [f"PARALLEL_GROUP_STATUS: {group.get('status')}"]
        admission = self.action_admission(str(group.get("start_id") or ""), "task-commit")
        if admission:
            return None, [admission]
        member = next((m for m in (group.get("members") or [])
                       if isinstance(m, dict) and str(m.get("task_id")) == task_id), None)
        if not member:
            return None, ["PARALLEL_TASK_NOT_IN_GROUP"]
        bundle = load(Path(bundle_path), {}) or {}
        if not isinstance(bundle, dict) or not bundle:
            return None, ["PARALLEL_BUNDLE_MISSING"]
        body = {k: v for k, v in bundle.items() if k != "bundle_digest"}
        if str(bundle.get("kind")) != "PARALLEL_TASK_BUNDLE" or \
                canonical_digest(body) != str(bundle.get("bundle_digest") or ""):
            return None, ["PARALLEL_BUNDLE_TAMPERED"]
        if (str(bundle.get("group_id")) != group_id
                or str(bundle.get("task_id")) != task_id
                or str(bundle.get("start_id")) != str(group.get("start_id"))):
            return None, ["PARALLEL_BUNDLE_IDENTITY_MISMATCH"]
        imported = member.get("import") if isinstance(member.get("import"), dict) else {}
        digest = str(bundle.get("bundle_digest") or "")
        if str(imported.get("status")) == "IMPORTED":
            if str(imported.get("digest")) == digest:
                return group, []
            return None, ["PARALLEL_IMPORT_STALE"]
        worktree = Path(str(member.get("worktree") or ""))
        if str(worktree.resolve()) != str(Path(str(bundle.get("worktree") or "")).resolve()):
            return None, ["PARALLEL_BUNDLE_WORKTREE_MISMATCH"]
        if not worktree.is_dir():
            return None, ["PARALLEL_WORKTREE_MISSING"]
        if str(bundle.get("lease_id") or "") != str(member.get("lease_id") or ""):
            return None, ["PARALLEL_LEASE_MISMATCH"]
        run = bundle.get("task_run") if isinstance(bundle.get("task_run"), dict) else {}
        if (str(run.get("status")) != "FROZEN"
                or str(run.get("group_id")) != group_id
                or str(run.get("fencing_token") or "") != str(member.get("fencing_token") or "")):
            return None, ["PARALLEL_BUNDLE_RUN_INVALID"]
        worker = OnePack(worktree)
        worker.detect()
        frozen = run.get("candidate") if isinstance(run.get("candidate"), dict) else {}
        if (str(frozen.get("head") or "") != str(group.get("base_commit") or "")
                or str(bundle.get("base_commit") or "") != str(group.get("base_commit") or "")):
            return None, ["PARALLEL_CANDIDATE_HEAD_MOVED"]
        live = worker.candidate_manifest()
        if (str(live.get("head") or "") != str(group.get("base_commit") or "")
                or worker.candidate_content_digest(live) != worker.candidate_content_digest(frozen)):
            return None, ["PARALLEL_CANDIDATE_DRIFT"]
        if str(bundle.get("candidate_digest") or "") != str(frozen.get("digest") or ""):
            return None, ["PARALLEL_BUNDLE_CANDIDATE_MISMATCH"]
        derived_changed = sorted(self._manifest_changed_paths(
            [r for r in (frozen.get("worktree") or []) if isinstance(r, dict)]))
        if derived_changed != sorted(str(x) for x in (run.get("changed_paths") or [])):
            return None, ["PARALLEL_CHANGED_SET_MISMATCH"]
        evidence_digest = worker._task_evidence_digest(task_id)
        review_digest = canonical_digest(worker._task_review_record(task_id, run))
        pre = run.get("precommit") if isinstance(run.get("precommit"), dict) else {}
        if (str(pre.get("candidate_digest") or "") != str(frozen.get("digest") or "")
                or str(pre.get("evidence_digest") or "") != evidence_digest
                or str(pre.get("review_digest") or "") != review_digest):
            return None, ["PARALLEL_PRECOMMIT_BINDING_MISMATCH"]
        for problem in (worker._precommit_receipt_problem(task_id, run),
                        worker._persisted_review_problem(task_id, run)):
            if problem:
                return None, [problem]
        plan_task, _scopes, _sid = self._task_scope(task_id)
        records, _errors = evidence_check.load_records(worktree)
        worker_rows = [r for r in records if str(r.get("task_id")) == task_id]
        for aid in (plan_task or {}).get("acceptance_ids") or []:
            row = next((r for r in worker_rows
                        if str(r.get("case_id") or r.get("gate_id")) == str(aid)
                        and str(r.get("result") or "").upper() == "PASS"
                        and str(r.get("candidate_tree") or r.get("source_tree") or "") ==
                        str(frozen.get("digest") or "")), None)
            if not row:
                return None, [f"PARALLEL_EVIDENCE_MISSING: {aid}"]
        tdd_problems = parallel_tdd_problems(plan_task or {}, worker_rows,
                                              str(frozen.get("digest") or ""))
        if tdd_problems:
            return None, tdd_problems[:20]
        for artifact in bundle.get("artifacts") or []:
            rel = str((artifact or {}).get("path") or "")
            if not rel:
                continue
            path = worktree / rel
            if not path.is_file() or file_digest(path) != str(artifact.get("sha256") or ""):
                return None, [f"PARALLEL_ARTIFACT_MISSING: {rel}"]
        worker_acc = load(worktree / "EXECUTION/ACCEPTANCE.json", {}) or {}
        central_acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        worker_gates = {str(g.get("gate_id") or g.get("acceptance_id")): g
                        for g in (worker_acc.get("gates") or worker_acc.get("acceptance") or [])
                        if isinstance(g, dict)}
        central_gates = {str(g.get("gate_id") or g.get("acceptance_id")): g
                         for g in (central_acc.get("gates") or central_acc.get("acceptance") or [])
                         if isinstance(g, dict)}
        imported_ids = {str(r.get("evidence_id")) for r in worker_rows}
        for aid in (plan_task or {}).get("acceptance_ids") or []:
            aid = str(aid)
            worker_gate = worker_gates.get(aid)
            central_gate = central_gates.get(aid)
            if not isinstance(worker_gate, dict) or not isinstance(central_gate, dict):
                return None, [f"PARALLEL_ACCEPTANCE_MISSING: {aid}"]
            eid = str(worker_gate.get("evidence_id") or "")
            if (str(worker_gate.get("status") or "").upper() != "PASS"
                    or not eid or eid not in imported_ids):
                return None, [f"PARALLEL_ACCEPTANCE_UNPROVEN: {aid}"]
            central_gate["status"] = "PASS"
            central_gate["evidence_id"] = eid
            central_gate["task_ids"] = list(dict.fromkeys(
                [str(x) for x in (central_gate.get("task_ids") or [])] + [task_id]))
        worker_cov = load(worktree / "EXECUTION/COVERAGE.json", {}) or {}
        central_cov = load(self.root / "EXECUTION/COVERAGE.json", {}) or {}
        worker_cov_rows = {str(r.get("source_id") or r.get("statement_id")): r
                           for r in (worker_cov.get("requirements") or [])
                           if isinstance(r, dict)}
        for row in central_cov.get("requirements") or []:
            if not isinstance(row, dict) or str(row.get("task_id")) != task_id:
                continue
            key = str(row.get("source_id") or row.get("statement_id"))
            worker_row = worker_cov_rows.get(key)
            eid = str((worker_row or {}).get("evidence_id") or "")
            if (not isinstance(worker_row, dict)
                    or str(worker_row.get("coverage") or "").upper() != "COVERED"
                    or eid not in imported_ids):
                return None, [f"PARALLEL_COVERAGE_UNPROVEN: {key}"]
            row["coverage"] = "COVERED"
            row["evidence_id"] = eid
        if write:
            problem = self._import_tree(worktree / "evidence", self.root / "evidence")
            if not problem:
                problem = self._import_tree(worktree / "EXECUTION/TDD_RED",
                                            self.root / "EXECUTION/TDD_RED")
            if not problem:
                problem = self._import_tree(worktree / "EXECUTION/REVIEW_CALLS",
                                            self.root / "EXECUTION/REVIEW_CALLS")
            if problem:
                return None, [problem]
            pre_rel = str(pre.get("path") or "")
            if pre_rel:
                target = self.root / pre_rel
                source = worktree / pre_rel
                if source.is_file():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if target.is_file() and target.read_bytes() != source.read_bytes():
                        return None, [f"PARALLEL_IMPORT_COLLISION: {pre_rel}"]
                    if not target.is_file():
                        shutil.copy2(source, target)
                else:
                    return None, ["TASK_PRECOMMIT_RECEIPT_MISSING"]
            index_path = self.root / "EXECUTION/EVIDENCE_INDEX.json"
            index_doc = load(index_path, {}) or {}
            rows = [r for r in (index_doc.get("records") or []) if isinstance(r, dict)]
            by_id = {str(r.get("evidence_id")): r for r in rows}
            for row in worker_rows:
                eid = str(row.get("evidence_id") or "")
                if not eid:
                    return None, ["PARALLEL_EVIDENCE_INVALID"]
                if eid in by_id and canonical_digest(by_id[eid]) != canonical_digest(row):
                    return None, [f"PARALLEL_EVIDENCE_COLLISION: {eid}"]
                by_id[eid] = row
            index_doc["records"] = sorted(by_id.values(),
                                          key=lambda r: str(r.get("evidence_id")))
            receipts_path = self.root / "EXECUTION/REVIEW_RECEIPTS.json"
            receipts = load(receipts_path, {}) or {}
            task_rows = [r for r in (receipts.get("tasks") or []) if isinstance(r, dict)
                         and str(r.get("task_id")) != task_id]
            worker_receipts = load(worktree / "EXECUTION/REVIEW_RECEIPTS.json", {}) or {}
            review_row = next((r for r in (worker_receipts.get("tasks") or
                                           worker_receipts.get("records") or [])
                               if isinstance(r, dict) and str(r.get("task_id")) == task_id), None)
            if not review_row:
                return None, ["TASK_REVIEW_RECEIPT_MISSING"]
            task_rows.append(review_row)
            receipts["tasks"] = task_rows
            saved = dict(run)
            saved["origin_worktree"] = str(worktree.resolve())
            saved["import"] = {"status": "IMPORTED", "digest": digest,
                               "candidate_digest": str(frozen.get("digest") or ""),
                               "evidence_digest": evidence_digest,
                               "review_digest": review_digest,
                               "imported_at": self._now()}
            tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
            for row in tasks_doc.get("tasks") or []:
                if isinstance(row, dict) and str(row.get("task_id")) == task_id:
                    row.update({"status": "FROZEN",
                                "candidate_tree": str(frozen.get("digest") or ""),
                                "status_source": "onepack run group-import"})
            member["import"] = saved["import"]
            atomic_many(self.root, [
                (index_path, json.dumps(index_doc, ensure_ascii=False, indent=2) + "\n"),
                (receipts_path, json.dumps(receipts, ensure_ascii=False, indent=2) + "\n"),
                (self._task_run_path(task_id),
                 json.dumps(saved, ensure_ascii=False, indent=2) + "\n"),
                (self.root / "EXECUTION/TASKS.json",
                 json.dumps(tasks_doc, ensure_ascii=False, indent=2) + "\n"),
                (self.root / "EXECUTION/ACCEPTANCE.json",
                 json.dumps(central_acc, ensure_ascii=False, indent=2) + "\n"),
                (self.root / "EXECUTION/COVERAGE.json",
                 json.dumps(central_cov, ensure_ascii=False, indent=2) + "\n"),
            ])
            self._save_group(group_id, group)
        return group, []

    def group_integrate(self, group_id: str, task_id: str, write: bool = False):
        group_id, task_id = str(group_id), str(task_id)
        plan_problem = self._strict_plan_problem()
        if plan_problem:
            return None, [plan_problem]
        group = self.load_group(group_id)
        if not group:
            return None, ["PARALLEL_GROUP_NOT_FOUND"]
        if str(group.get("status") or "").upper() not in {"ACTIVE", "INTEGRATING"}:
            return None, [f"PARALLEL_GROUP_STATUS: {group.get('status')}"]
        admission = self.action_admission(str(group.get("start_id") or ""), "task-commit")
        if admission:
            return None, [admission]
        order = [str(x) for x in (group.get("order") or [])]
        if task_id not in order:
            return None, ["PARALLEL_TASK_NOT_IN_GROUP"]
        index = order.index(task_id)
        members = {str(m.get("task_id")): m for m in (group.get("members") or [])
                   if isinstance(m, dict)}
        for prior in order[:index]:
            state = str(((members.get(prior) or {}).get("integration") or {}).get("status") or "")
            if state != "INTEGRATED":
                return None, [f"PARALLEL_ORDER: {prior} is not integrated"]
        member = members[task_id]
        if str(((member.get("import") or {}).get("status")) or "") != "IMPORTED":
            return None, ["PARALLEL_TASK_NOT_IMPORTED"]
        integration = member.get("integration") if isinstance(member.get("integration"), dict) else {}
        if str(integration.get("status")) == "INTEGRATED":
            return group, []
        run = self.load_task_run(task_id)
        if not run or str(run.get("status")) != "FROZEN":
            return None, ["TASK_RUN_STATUS: NOT_FROZEN"]
        if str((run.get("candidate") or {}).get("head") or "") != str(group.get("base_commit") or ""):
            return None, ["PARALLEL_CANDIDATE_HEAD_MOVED"]
        derived_changed = sorted(self._manifest_changed_paths(
            [r for r in (run.get("candidate") or {}).get("worktree") or []
             if isinstance(r, dict)]))
        if derived_changed != sorted(str(x) for x in (run.get("changed_paths") or [])):
            return None, ["PARALLEL_CHANGED_SET_MISMATCH"]
        changed = [str(x) for x in (run.get("changed_paths") or [])]
        if not changed:
            return None, ["PARALLEL_CHANGED_SET_EMPTY"]
        worktree = Path(str(member.get("worktree") or ""))
        if not worktree.is_dir():
            return None, ["PARALLEL_WORKTREE_MISSING"]
        base = str((group.get("base_commit") or ""))
        add = subprocess.run(["git", "-C", str(worktree), "add", "-A", "--", *changed],
                             capture_output=True, text=True)
        if add.returncode != 0:
            return None, [f"PARALLEL_EXPORT_ADD_FAILED: {add.stderr.strip()[:200]}"]
        patch = subprocess.run(["git", "-C", str(worktree), "diff", "--cached", "--binary",
                                "--no-renames", base, "--", *changed],
                               capture_output=True)
        if patch.returncode != 0:
            return None, ["PARALLEL_EXPORT_DIFF_FAILED"]
        if self.candidate_manifest().get("worktree"):
            return None, ["PARALLEL_INTEGRATE_DIRTY"]
        if subprocess.run(["git", "-C", str(self.root), "diff", "--cached", "--quiet"]).returncode != 0:
            return None, ["PARALLEL_INTEGRATE_INDEX_DIRTY"]
        check = subprocess.run(["git", "-C", str(self.root), "apply", "--check",
                                "--whitespace=nowarn", "-"], input=patch.stdout,
                               capture_output=True)
        if check.returncode != 0:
            return None, [f"PARALLEL_INTEGRATE_CONFLICT: {check.stderr.decode('utf-8', 'replace').strip()[:300]}"]
        if not write:
            parent = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"],
                                    capture_output=True, text=True).stdout.strip()
            return {"schema_version": "1.0", "kind": "RUN_GROUP_PREVIEW",
                    "group_id": group_id, "task_id": task_id, "result": "PREVIEW",
                    "changed_paths": changed, "parent": parent}, []
        apply = subprocess.run(["git", "-C", str(self.root), "apply", "--index",
                                "--whitespace=nowarn", "-"], input=patch.stdout,
                               capture_output=True)
        if apply.returncode != 0:
            self._parallel_undo(changed)
            return None, [f"PARALLEL_INTEGRATE_APPLY_FAILED: {apply.stderr.decode('utf-8', 'replace').strip()[:300]}"]
        staged = subprocess.run(["git", "-C", str(self.root), "diff", "--cached",
                                 "--name-only", "--no-renames"],
                                capture_output=True, text=True).stdout.splitlines()
        if sorted(staged) != sorted(changed):
            self._parallel_undo(changed)
            return None, [f"PARALLEL_INTEGRATE_PATH_SET: staged={sorted(staged)[:8]} "
                          f"expected={sorted(changed)[:8]}"]
        frozen_rows = {str(r.get("path")): r
                       for r in (run.get("candidate") or {}).get("worktree") or []
                       if isinstance(r, dict)}
        for rel in changed:
            problem = self._parallel_path_problem(rel, frozen_rows.get(rel) or {})
            if problem:
                self._parallel_undo(changed)
                return None, [problem]
        tree = subprocess.run(["git", "-C", str(self.root), "write-tree"],
                              capture_output=True, text=True).stdout.strip()
        preview = {"sha": "PREVIEW", "tree": tree, "committed_at": self._now()}
        result, _view = self._task_first_gate(task_id, run, preview, "COMMITTED")
        if result.get("result") != "PASS":
            self._parallel_undo(changed)
            return None, ["TASK_COMMIT_GATE_FAILED"] + (result.get("errors") or [])[:40]
        parent = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"],
                                capture_output=True, text=True).stdout.strip()
        commit = subprocess.run(["git", "-C", str(self.root), "commit", "--no-verify",
                                 "-m", f"task({task_id}): parallel replay"],
                                capture_output=True, text=True)
        if commit.returncode != 0:
            self._parallel_undo(changed)
            return None, [f"PARALLEL_INTEGRATE_COMMIT_FAILED: {commit.stderr.strip()[:300]}"]
        sha = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"],
                             capture_output=True, text=True).stdout.strip()
        commit_tree = subprocess.run(["git", "-C", str(self.root), "rev-parse", f"{sha}^{{tree}}"],
                                     capture_output=True, text=True).stdout.strip()
        if commit_tree != tree:
            return None, ["PARALLEL_INTEGRATE_TREE_MISMATCH"]
        doc = dict(run)
        doc.update({"status": "COMMITTED",
                    "commit": {"sha": sha, "tree": commit_tree, "committed_at": self._now()},
                    "committed_at": self._now(),
                    "integration": {"parent": parent, "order_index": index,
                                    "candidate_digest": str((run.get("candidate") or {}).get("digest") or ""),
                                    "integrated_at": self._now()}})
        tasks_doc = load(self.root / "EXECUTION/TASKS.json", {}) or {}
        for row in tasks_doc.get("tasks") or []:
            if isinstance(row, dict) and str(row.get("task_id")) == task_id:
                row.update({"status": "COMMITTED",
                            "candidate_tree": str((run.get("candidate") or {}).get("digest") or ""),
                            "commit_sha": sha, "commit_tree": commit_tree,
                            "commit_candidate": str((run.get("candidate") or {}).get("digest") or ""),
                            "status_source": "onepack run group-integrate"})
        member["integration"] = doc["integration"] | {"status": "INTEGRATED"}
        group["status"] = "INTEGRATING"
        if write:
            self._refresh_manifest()
            atomic_many(self.root, [
                (self._task_run_path(task_id),
                 json.dumps(doc, ensure_ascii=False, indent=2) + "\n"),
                (self.root / "EXECUTION/TASKS.json",
                 json.dumps(tasks_doc, ensure_ascii=False, indent=2) + "\n"),
            ])
            self._save_group(group_id, group)
        return group, []

    def _parallel_undo(self, paths: list[str]) -> None:
        for rel in paths:
            tracked = subprocess.run(["git", "-C", str(self.root), "ls-files",
                                      "--error-unmatch", "--", rel],
                                     capture_output=True).returncode == 0
            if tracked:
                subprocess.run(["git", "-C", str(self.root), "checkout", "HEAD", "--", rel],
                               capture_output=True)
            else:
                path = self.root / rel
                if path.is_file() or path.is_symlink():
                    path.unlink()
        subprocess.run(["git", "-C", str(self.root), "reset", "-q", "--", *paths],
                       capture_output=True)

    def _parallel_path_problem(self, rel: str, row: dict) -> str | None:
        digest = str(row.get("digest") or "")
        mode = str(row.get("mode") or "")
        path = self.root / rel
        if digest == "DELETED":
            if path.exists() or path.is_symlink():
                return f"PARALLEL_INTEGRATE_CANDIDATE_CHANGED: {rel}"
            return None
        if digest.startswith("link:"):
            if not path.is_symlink() or "link:" + os.readlink(path) != digest:
                return f"PARALLEL_INTEGRATE_CANDIDATE_CHANGED: {rel}"
        else:
            if not path.is_file() or "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                return f"PARALLEL_INTEGRATE_CANDIDATE_CHANGED: {rel}"
        if mode:
            actual = self._file_mode(path)
            if actual != mode:
                return f"PARALLEL_INTEGRATE_MODE_MISMATCH: {rel} {actual} != {mode}"
        return None

    def group_verify(self, group_id: str, write: bool = False):
        group_id = str(group_id)
        group = self.load_group(group_id)
        if not group:
            return None, ["PARALLEL_GROUP_NOT_FOUND"]
        admission = self.action_admission(str(group.get("start_id") or ""), "close")
        if admission:
            return None, [admission]
        order = [str(x) for x in (group.get("order") or [])]
        members = {str(m.get("task_id")): m for m in (group.get("members") or [])
                   if isinstance(m, dict)}
        for tid in order:
            if str(((members.get(tid) or {}).get("integration") or {}).get("status") or "") != "INTEGRATED":
                return None, [f"PARALLEL_NOT_INTEGRATED: {tid}"]
            run = self.load_task_run(tid)
            if str(run.get("status") or "") not in {"COMMITTED", "DONE"}:
                return None, [f"PARALLEL_TASK_NOT_COMMITTED: {tid}"]
        head = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        tree = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD^{tree}"],
                              capture_output=True, text=True).stdout.strip()
        rows = []
        for tid in order:
            plan_task, _scopes, _sid = self._task_scope(tid)
            acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
            gates = {str(g.get("gate_id") or g.get("acceptance_id")): g
                     for g in (acc.get("gates") or []) if isinstance(g, dict)}
            for aid in (plan_task or {}).get("acceptance_ids") or []:
                gate = gates.get(str(aid)) or {}
                command = str(gate.get("command") or "").strip()
                if not command:
                    return None, [f"PARALLEL_POST_MERGE_COMMAND_MISSING: {tid}:{aid}"]
                captured = host_evidence.capture(self.root, tid, str(aid), command, [],
                                                 str(gate.get("oracle") or ""), tree, 900)
                rows.append({"task_id": tid, "case_id": str(aid), "command": command,
                             "exit_code": captured.get("exit_code"),
                             "result": captured.get("result"),
                             "tree": tree,
                             "stdout_sha256": captured.get("stdout_sha256"),
                             "stderr_sha256": captured.get("stderr_sha256"),
                             "finished_at": captured.get("finished_at")})
        result = "PASS" if all(str(row.get("result")) == "PASS" for row in rows) else "FAIL"
        doc = {"schema_version": "1.0", "kind": "POST_MERGE_VERIFICATION",
               "group_id": group_id, "start_id": str(group.get("start_id") or ""),
               "head": head, "tree": tree, "rows": rows, "result": result,
               "verified_at": self._now()}
        if write:
            atomic_text(self.root / "EXECUTION/POST_MERGE.json",
                        json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
        return doc, ([] if result == "PASS" else ["PARALLEL_POST_MERGE_FAILED"])

    def group_close(self, group_id: str, write: bool = False):
        group_id = str(group_id)
        group = self.load_group(group_id)
        if not group:
            return None, ["PARALLEL_GROUP_NOT_FOUND"]
        admission = self.action_admission(str(group.get("start_id") or ""), "close")
        if admission:
            return None, [admission]
        if str(group.get("status") or "").upper() not in {"ACTIVE", "INTEGRATING"}:
            return None, [f"PARALLEL_GROUP_STATUS: {group.get('status')}"]
        order = [str(x) for x in (group.get("order") or [])]
        for tid in order:
            run = self.load_task_run(tid)
            if str(run.get("status") or "") != "DONE":
                return None, [f"PARALLEL_TASK_NOT_DONE: {tid}"]
        head = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        tree = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD^{tree}"],
                              capture_output=True, text=True).stdout.strip()
        post = load(self.root / "EXECUTION/POST_MERGE.json", {}) or {}
        if str(post.get("result") or "").upper() != "PASS" or str(post.get("tree") or "") != tree:
            return None, ["PARALLEL_POST_MERGE_MISSING"]
        covered = {(str(r.get("task_id")), str(r.get("case_id")))
                   for r in (post.get("rows") or [])
                   if isinstance(r, dict) and str(r.get("result")).upper() == "PASS"}
        for tid in order:
            plan_task, _scopes, _sid = self._task_scope(tid)
            for aid in (plan_task or {}).get("acceptance_ids") or []:
                if (tid, str(aid)) not in covered:
                    return None, [f"PARALLEL_POST_MERGE_MISSING: {tid}:{aid}"]
        group["status"] = "CLOSED"
        group["closed_at"] = self._now()
        group["close_head"] = head
        group["close_tree"] = tree
        if write:
            state = load(self.root / "state/STATE.json", {}) or {}
            if isinstance(state, dict):
                state["active_group"] = None
                atomic_text(self.root / "state/STATE.json",
                            json.dumps(state, ensure_ascii=False, indent=2) + "\n")
            self._save_group(group_id, group)
        return group, []

    @staticmethod
    def _start_close_view(start: dict, identity: dict, plan_start: dict | None = None) -> dict:
        view = dict(start)
        plan_start = plan_start or {}
        view.update({
            "start_status": "READY_TO_CLOSE",
            "task_ids": list(plan_start.get("task_ids") or start.get("task_ids") or []),
            "included_tasks": list(plan_start.get("task_ids") or start.get("included_tasks") or []),
            "integration_acceptance_id": (plan_start.get("integration_acceptance_id")
                                          or start.get("integration_acceptance_id")),
            "integrated_tree": identity["candidate_digest"],
            "start_commit_sha": identity["commit_sha"],
            "start_commit_tree": identity["commit_tree"],
            "start_commit_candidate": identity["candidate_digest"],
            "commit_scope": "START",
            "included_task_commits": [identity["commit_sha"]],
        })
        return view

    def _close_evidence_problems(self, doc: dict, member: list[dict], identity: dict) -> dict:
        errors: list[str] = []
        for rel in EVIDENCE_PLANE_REQUIRED:
            if not (self.root / rel).is_file():
                errors.append(f"EVIDENCE_PLANE_MISSING: {rel}")
        if errors:
            return {"errors": errors, "start_result": None, "task_results": {}}
        member_ids = {str(t.get("task_id")) for t in member}
        records, file_errors = evidence_check.load_records(self.root)
        errors += file_errors
        errors += evidence_check.validate_records(
            [r for r in records if str(r.get("task_id")) in member_ids], self.root)
        review_records, review_file_errors = review_check.load_records_checked(self.root)
        errors += review_file_errors
        task_by_id = {str(t.get("task_id")): t for t in member}
        review_matrix = (review_check.build_case_matrix(self.root)
                         if any(str(t.get("tdd_case_policy") or "OFF").upper()
                                in {"ENFORCE", "EXPLICIT"} for t in member) else None)
        review_errors, _warnings = review_check.validate_records(
            [r for r in review_records if str(r.get("task_id")) in member_ids],
            task_by_id, strict=True, matrix=review_matrix, max_rounds=2)
        errors += review_errors
        gate = execution_gate.Gate(self.root)
        task_results = {}
        ledger_by_id = {str(t.get("task_id")): t for t in self._ledger_tasks(identity["start_id"])}
        for plan_task in member:
            task_id = str(plan_task.get("task_id"))
            task = ledger_by_id.get(task_id) or plan_task
            problem = self._task_receipt_problem(task, doc, identity)
            if problem:
                errors.append(f"{problem}: {task_id}")
            _task_gate, view = self._task_gate(task, doc, identity)
            gate.task_by[task_id] = view
            if not any(str(r.get("task_id")) == task_id for r in gate.review_records):
                gate.review_records.append(self._derive_task_review_record(task_id, doc, identity))
            result = gate.check_task(task_id)
            task_results[task_id] = result
            errors += [str(e) for e in (result.get("errors") or [])]
        convergence = verify_work.collect(self.root, "all")
        for gap in convergence.get("gaps") or []:
            code = str(gap.get("code") or "")
            if code == "START_NOT_CLOSED" and str(gap.get("start_id") or "") == identity["start_id"]:
                continue
            if (str(gap.get("start_id") or "") == identity["start_id"]
                    or str(gap.get("task_id") or "") in member_ids):
                errors.append(f"{code}: {gap.get('message')}")
        starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
        start = next((s for s in (starts_doc.get("starts") or [])
                      if isinstance(s, dict) and str(s.get("start_id")) == identity["start_id"]), None)
        plan_start, _plan_members = self._plan_start(identity["start_id"])
        start_result = None
        if not start:
            errors.append("START_NOT_FOUND")
        else:
            view = self._start_close_view(start, identity, plan_start)
            gate.start_by[identity["start_id"]] = view
            start_result = gate.check_start(identity["start_id"], require_closed=False,
                                            start_override=view)
            errors += [str(e) for e in (start_result.get("errors") or [])]
        integration_ref = None
        if plan_start:
            int_id = str(plan_start.get("integration_acceptance_id") or "")
            int_gate = gate.gate_by.get(int_id)
            ev_id = str((int_gate or {}).get("evidence_id") or "")
            if not ev_id and int_gate:
                resolved = gate.evidence_for(int_gate)
                ev_id = str((resolved or {}).get("evidence_id") or "")
            ev = gate.evidence_by.get(ev_id) if ev_id else None
            if isinstance(ev, dict):
                integration_ref = {"evidence_id": ev_id,
                                   "case_id": str(ev.get("case_id") or ev.get("gate_id") or ""),
                                   "digest": canonical_digest(ev)}
        return {"errors": list(dict.fromkeys(errors)), "start_result": start_result,
                "task_results": task_results, "integration_evidence": integration_ref}

    def _record_regression_result(self, record: dict, dep: str) -> None:
        """Register a PASS regression run on the START that must close.

        The evidence record proves the prior START's consumers on this
        candidate; the close gate reads `regression_results` from the current
        START's ledger row. The coordinator writes that link once, so a user
        running the public commands never has to edit the ledger by hand.
        """
        if str(record.get("result") or "").upper() != "PASS":
            return
        starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
        rows = [s for s in (starts_doc.get("starts") or []) if isinstance(s, dict)]
        if not rows:
            return
        state = load(self.root / "state/STATE.json", {}) or {}

        def scope(row: dict) -> list[str]:
            value = row.get("regression_scope")
            if isinstance(value, str):
                return [value]
            return [str(x) for x in (value or [])]

        candidates = [
            row for row in rows
            if str(row.get("start_id")) != dep and dep in scope(row)
            and str(row.get("start_status") or row.get("status") or "").upper()
            not in {"CLOSED_DONE", "CLOSED", "COMPLETED", "DONE"}]
        current = str(state.get("current_start") or "")
        target = next((row for row in candidates if str(row.get("start_id")) == current),
                      candidates[0] if candidates else None)
        if target is None:
            return
        results = [row for row in (target.get("regression_results") or [])
                   if isinstance(row, dict) and str(row.get("start_id")) != dep]
        evidence_id = str(record.get("evidence_id") or "")
        if not evidence_id:
            return
        results.append({
            "start_id": dep, "result": "PASS",
            "case_id": str(record.get("case_id") or ""),
            "evidence_refs": [evidence_id],
            "candidate_tree": str(record.get("candidate_tree") or ""),
            "git_tree": str(record.get("git_tree") or ""),
            "recorded_at": str(record.get("finished_at") or self._now()),
        })
        target["regression_results"] = results
        atomic_text(self.root / "EXECUTION/STARTS.json",
                    json.dumps(starts_doc, ensure_ascii=False, indent=2) + "\n")

    def _sync_handoff_views(self, state: dict, mid_run: bool = False, claim_closed: bool = False):
        chain = load(self.root / "EXECUTION/CHAIN.json", {}) or {}
        chain = chain if isinstance(chain, dict) else {}
        chain_id = str(chain.get("chain_id") or "")
        chain_status = str(chain.get("status") or "").upper()
        chain_plan_digest = str(chain.get("chain_plan_digest") or "")
        blocked = False
        audit_gate = {}
        try:
            audit_gate = load(self.root / "EXECUTION/TEAM_AUDIT_GATE.json", {}) or {}
            blocked = bool(audit_gate) and str(audit_gate.get("result") or "").upper() not in {
                "PASS", "PASS_WITH_LIMITATIONS"}
        except Exception:
            blocked = False
        if not blocked and not audit_gate:
            blocked = any("TEAM_AUDIT" in str(b) for b in (state.get("blockers") or []))
        if not blocked:
            state["blockers"] = [
                b for b in (state.get("blockers") or []) if "TEAM_AUDIT" not in str(b)]
        for rel in ("HANDOFF.json", "EXECUTION/HANDOFF.json"):
            handoff = load(self.root / rel, {})
            if isinstance(handoff, dict) and handoff:
                handoff["as_of"] = self._now()
                if chain_id:
                    previous_chain = handoff.get("chain") if isinstance(handoff.get("chain"), dict) else {}
                    handoff["chain"] = {
                        "id": chain_id,
                        "status": chain_status or previous_chain.get("status") or "PAUSED",
                        "plan_digest": (previous_chain.get("plan_digest")
                                        or state.get("plan_digest")),
                    }
                handoff["current"] = {"start_id": state.get("current_start"),
                                      "task_id": state.get("current_task"), "task_state": None}
                resume = handoff.get("resume_point") if isinstance(handoff.get("resume_point"), dict) else {}
                resume["first_incomplete_gate"] = state.get("current_start")
                handoff["resume_point"] = resume
                label = str(state.get("current_start") or "COMPLETE")
                if claim_closed and state.get("current_start"):
                    handoff["next_legal_action"] = {
                        "type": "RUN", "target": f"upgrade or abort claimed close {label}",
                        "owner": "agent"}
                elif mid_run and state.get("current_start"):
                    target = (f"{label}/{state.get('current_task')}" if state.get("current_task")
                              else f"close {label}")
                    handoff["next_legal_action"] = {"type": "RUN", "target": target, "owner": "agent"}
                elif blocked and state.get("current_start"):
                    handoff["next_legal_action"] = {
                        "type": "STOP",
                        "target": f"resolve team audit before authorizing {label}",
                        "owner": "agent",
                    }
                else:
                    handoff["next_legal_action"] = (
                        {"type": "ASK_USER", "target": f"authorize {label}", "owner": "user"}
                        if state.get("current_start")
                        else {"type": "NONE", "target": "chain complete", "owner": "user"})
                atomic_text(self.root / rel, json.dumps(handoff, ensure_ascii=False, indent=2) + "\n")
        run_state = load(self.root / "EXECUTION/RUN_STATE.json", {})
        if isinstance(run_state, dict) and run_state:
            run_state["as_of"] = self._now()
            if chain_id:
                run_state["chain_id"] = chain_id
            if chain_status:
                run_state["chain_status"] = chain_status
                if chain_status == "COMPLETE":
                    run_state["phase"] = "COMPLETE"
                elif chain_status == "RUNNING":
                    run_state["phase"] = "RUNNING"
            run_state["current_start"] = state.get("current_start")
            run_state["current_task"] = state.get("current_task")
            if claim_closed and state.get("current_start"):
                run_state["next_legal_action"] = (
                    f"RUN: upgrade or abort claimed close {state.get('current_start')}")
            elif mid_run and state.get("current_start"):
                target = (f"{state.get('current_start')}/{state.get('current_task')}"
                          if state.get("current_task") else f"close {state.get('current_start')}")
                run_state["next_legal_action"] = f"RUN: {target}"
            elif blocked and state.get("current_start"):
                run_state["next_legal_action"] = (
                    f"STOP: resolve team audit before authorizing {state.get('current_start')}")
            else:
                run_state["next_legal_action"] = (f"ASK_USER: authorize {state.get('current_start')}"
                                                  if state.get("current_start") else "PACKAGE_CHAIN_COMPLETE")
            atomic_text(self.root / "EXECUTION/RUN_STATE.json",
                        json.dumps(run_state, ensure_ascii=False, indent=2) + "\n")
        md = self.root / "HANDOFF.md"
        if md.is_file():
            text = md.read_text(encoding="utf-8", errors="replace")
            label = str(state.get("current_start") or "COMPLETE")
            if claim_closed and state.get("current_start"):
                action = f"RUN — upgrade or abort claimed close {label}"
            elif mid_run and state.get("current_start"):
                action = (f"RUN — continue {label} / {state.get('current_task')}"
                          if state.get("current_task") else f"RUN — close {label}")
            elif blocked and state.get("current_start"):
                action = f"STOP — resolve team audit before authorizing {label}"
            else:
                action = f"ASK_USER — authorize {label}" if state.get("current_start") else "NONE — chain complete"
            text = re.sub(r"(?m)^- current START / Task:.*$",
                          f"- current START / Task: {label} / {state.get('current_task') or '-'}", text)
            text = re.sub(r"(?m)^- resume_point:.*$",
                          f"- resume_point: {label} (state/STATE.json)", text)
            text = re.sub(r"(?m)^- next_legal_action:.*$",
                          f"- next_legal_action: {action}", text)
            if chain_id:
                package_plan = (load(self.root / "construction/effective-plan.json", {}) or {}).get(
                    "plan_digest") or state.get("plan_digest") or "-"
                text = re.sub(
                    r"(?m)^- chain / plan_digest:.*$",
                    f"- chain / plan_digest: {chain_id} / "
                    f"{chain_status or 'PAUSED'} / {package_plan}", text)
            atomic_text(md, text)
        self._sync_start_here()
        if not mid_run:
            try:
                package_docs.refresh(self.root)
            except Exception:
                pass

    def _sync_start_here(self) -> None:
        """Regenerate every derived view from the same state as the handoff.

        START_HERE, STARTS and EXECUTION/VIEWS.json are projections of the
        current ledgers; leaving them at the build-time claim ("all acceptance
        NOT_RUN", CHAIN/PAUSED) after a close makes the handoff contradict the
        state it points to. A package without the shipped view builder keeps
        its existing pages.
        """
        error_path = self.root / "state/VIEW_SYNC_ERROR.json"
        try:
            import build_views
        except Exception as exc:  # noqa: BLE001
            atomic_text(error_path, json.dumps(
                {"result": "FAIL", "error": f"build_views import: {exc}",
                 "at": self._now()}, ensure_ascii=False, indent=2) + "\n")
            return
        try:
            build_views.write_views(self.root)
        except Exception as exc:  # noqa: BLE001
            atomic_text(error_path, json.dumps(
                {"result": "FAIL", "error": f"write_views: {exc}",
                 "at": self._now()}, ensure_ascii=False, indent=2) + "\n")
            return
        if error_path.is_file():
            error_path.unlink()

    def run_close(self, write: bool = False, claim_only: bool = False, reason: str = ""):
        doc = self.load_run()
        if not doc:
            return None, ["RUN_NOT_STARTED"]
        status = str(doc.get("status") or "")
        if status == "CLOSED" and claim_only:
            if str(doc.get("closure_basis") or "") == "EXECUTION_EVIDENCE":
                return None, ["RUN_STATUS: CLOSED"]
            if not str(reason or "").strip():
                return None, ["RUN_CLAIM_REASON_REQUIRED"]
            doc["status"] = "CLOSED_LEGACY"
            doc["closure_basis"] = "LEGACY_CLAIM"
            doc["legacy_from"] = "CLOSED"
            doc["legacy_reason"] = str(reason).strip()[:500]
            doc["legacy_labeled_at"] = self._now()
            if write:
                self.save_run(doc)
                doc = self.load_run()
            return doc, []
        if status == "CLOSED":
            report = self.verify()
            if report.get("result") not in {"PASS", "WARN"}:
                codes = [f.get("code") for f in report.get("findings") or []
                         if f.get("severity") in {"P0", "P1"}]
                return None, ["RUN_CLOSE_INVALID"] + codes[:10]
            return doc, []
        if status not in {"COMMITTED", "CLOSED_CLAIMED"}:
            return None, [f"RUN_STATUS: {status}"]
        if claim_only and status != "COMMITTED":
            return None, [f"RUN_STATUS: {status}"]
        if not claim_only:
            plan_problem = self.plan_binding_problem()
            if plan_problem:
                return None, [plan_problem]
        admission = self.action_admission(str(doc.get("start_id")), "close")
        if admission:
            return None, [admission]
        state_now = load(self.root / "state/STATE.json", {}) or {}
        current = str(state_now.get("current_start") or "")
        commit = doc.get("commit") if isinstance(doc.get("commit"), dict) else {}
        sha = str(commit.get("sha") or "")
        partial_close = False
        if current and current != str(doc.get("start_id")):
            starts_probe = load(self.root / "EXECUTION/STARTS.json", {}) or {}
            probe = next((s for s in (starts_probe.get("starts") or [])
                          if isinstance(s, dict) and str(s.get("start_id")) == str(doc.get("start_id"))), None)
            if (claim_only or not probe
                    or str(probe.get("start_status") or probe.get("status") or "").upper() != "CLOSED_DONE"
                    or str(probe.get("start_commit_sha") or "") != sha):
                return None, [f"RUN_START_NOT_CURRENT: {current}"]
            partial_close = True
        frozen = doc.get("candidate") if isinstance(doc.get("candidate"), dict) else {}
        try:
            if not sha or self._git("rev-parse", "HEAD").strip() != sha:
                return None, ["RUN_HEAD_ADVANCED"]
        except Exception as exc:
            return None, [f"RUN_COMMIT_UNREADABLE: {exc}"]
        current = self.candidate_manifest() if not claim_only else frozen
        if not claim_only:
            if current.get("build_inputs") != frozen.get("build_inputs"):
                return None, ["RUN_BUILD_INPUTS_CHANGED"]
            if (current.get("runtime") != frozen.get("runtime")
                    or current.get("runtime_actual") != frozen.get("runtime_actual")):
                return None, ["RUN_RUNTIME_CHANGED"]
        else:
            payload = {k: v for k, v in frozen.items() if k != "digest"}
            if not frozen or frozen.get("digest") != canonical_digest(payload):
                return None, ["RUN_CANDIDATE_INVALID"]
            try:
                actual_tree = self._git("rev-parse", f"{sha}^{{tree}}").strip()
            except Exception as exc:
                return None, [f"RUN_COMMIT_INVALID: {exc}"]
            if actual_tree != str(commit.get("tree") or ""):
                return None, ["RUN_COMMIT_INVALID"]
        frozen_rows = [r for r in (frozen.get("worktree") or []) if isinstance(r, dict)]
        frozen_paths = {str(r.get("path")) for r in frozen_rows}
        extra = [r for r in (current.get("worktree") or [])
                 if isinstance(r, dict) and r.get("path") not in frozen_paths and r.get("digest") != "DELETED"]
        if extra:
            return None, [f"RUN_CANDIDATE_CHANGED: {extra[0].get('path')}"]
        for row in frozen_rows:
            path = str(row.get("path") or "")
            digest = str(row.get("digest") or "")
            live = self.root / path
            if digest == "DELETED":
                if live.exists():
                    return None, [f"RUN_CANDIDATE_CHANGED: {path}"]
            elif digest.startswith("link:"):
                if not live.is_symlink() or "link:" + os.readlink(live) != digest:
                    return None, [f"RUN_CANDIDATE_CHANGED: {path}"]
            elif not live.is_file() or "sha256:" + hashlib.sha256(live.read_bytes()).hexdigest() != digest:
                return None, [f"RUN_CANDIDATE_CHANGED: {path}"]
        sid = str(doc.get("start_id"))
        plan_start, plan_members = self._plan_start(sid)
        if not plan_start:
            return None, ["START_NOT_FOUND"]
        set_problem = self._task_set_problem(sid, plan_members)
        if set_problem:
            return None, [set_problem]
        plan_ids = {str(t.get("task_id")) for t in plan_members}
        member = [t for t in self._ledger_tasks(sid) if str(t.get("task_id")) in plan_ids]
        if not member or any(str(t.get("status") or "").upper() not in {"DONE", "PASS", "COMPLETED", "CLOSED_DONE"} for t in member):
            return None, ["TASKS_NOT_DONE"]
        acc = load(self.root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        member_ids = plan_ids
        gates = [g for g in (acc.get("gates") or []) if isinstance(g, dict)
                 and member_ids & {str(x) for x in (g.get("task_ids") or [])}]
        if not gates:
            return None, ["ACCEPTANCE_RECORD_MISSING"]
        for tid in sorted(member_ids):
            if not any(tid in {str(x) for x in (g.get("task_ids") or [])} for g in gates):
                return None, [f"ACCEPTANCE_RECORD_MISSING: {tid}"]
        if any(str(g.get("status") or "").upper() not in {"PASS", "PASSED", "COMPLETED", "DONE"} for g in gates):
            return None, ["ACCEPTANCE_NOT_PASSED"]
        starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
        starts = [s for s in (starts_doc.get("starts") or []) if isinstance(s, dict)]
        start = next((s for s in starts if str(s.get("start_id")) == sid), None)
        if not start:
            return None, ["START_NOT_FOUND"]
        identity = self._run_identity(doc)
        evidence = None
        start_receipt_rel = f"EXECUTION/GATES/START-{re.sub(r'[^A-Za-z0-9_.-]+', '-', sid)}.json"
        state = state_now
        if claim_only:
            if not str(reason or "").strip():
                return None, ["RUN_CLAIM_REASON_REQUIRED"]
            start["start_status"] = "CLOSED_CLAIMED"
            start["closed_at"] = self._now()
            doc["status"] = "CLOSED_CLAIMED"
            doc["closure_basis"] = "PACKAGE_CLAIM"
            doc["claim_reason"] = str(reason).strip()[:500]
            doc["legacy_claim"] = True
            doc["closed_at"] = self._now()
            doc["evidence"] = {
                "tasks_sha256": file_digest(self.root / "EXECUTION/TASKS.json"),
                "acceptance_sha256": file_digest(self.root / "EXECUTION/ACCEPTANCE.json"),
            }
            # A claim is explicitly unproven: do not leave the gates it relied
            # on marked PASS. Reset them so the ledger matches the claim.
            self._reset_claimed_acceptance(plan_ids)
            doc["evidence"]["acceptance_sha256"] = file_digest(
                self.root / "EXECUTION/ACCEPTANCE.json")
        else:
            working_admission = self._load_admission(doc)
            committed_rel, committed_admission = self._committed_admission(doc)
            if doc.get("admission_path") and not committed_admission:
                return None, ["RUN_ADMISSION_NOT_COMMITTED"]
            if not doc.get("admission_path") and committed_admission:
                return None, ["RUN_ADMISSION_INVALID: admission record exists but is not referenced"]
            if (not doc.get("admission_path") and not committed_admission
                    and self._admission_for_run_id(str(doc.get("run_id")))):
                return None, ["RUN_ADMISSION_INVALID: admission record exists but is not referenced"]
            if (working_admission is not None and committed_admission is not None
                    and str(working_admission.get("digest")) != str(committed_admission.get("digest"))):
                return None, ["RUN_ADMISSION_INVALID: working admission differs from the committed record"]
            admission = committed_admission or working_admission
            admission_baseline = (admission or {}).get("baseline")
            claims_problem = self._baseline_claims_problem(doc, plan_members, admission_baseline)
            if claims_problem:
                return None, [claims_problem]
            evidence = self._close_evidence_problems(doc, plan_members, identity)
            if evidence["errors"]:
                return None, ["RUN_CLOSE_EVIDENCE_FAILED"] + evidence["errors"][:60]
            start.update({
                "start_status": "CLOSED_DONE",
                "integrated_tree": identity["candidate_digest"],
                "start_commit_sha": identity["commit_sha"],
                "start_commit_tree": identity["commit_tree"],
                "start_commit_candidate": identity["candidate_digest"],
                "commit_scope": "START",
                "included_task_commits": [identity["commit_sha"]],
                "closed_at": self._now(),
            })
            if not partial_close:
                state["current_start"] = None
                state["current_task"] = None
                closed_ids = {str(s.get("start_id")) for s in starts
                              if str(s.get("start_status") or "").upper() in {"CLOSED_DONE", "COMPLETED", "DONE"}}
                for candidate in starts:
                    if str(candidate.get("start_status") or "").upper() in {"CLOSED_DONE", "COMPLETED", "DONE"}:
                        continue
                    deps = [str(d) for d in (candidate.get("depends_on") or [])]
                    if all(d in closed_ids for d in deps):
                        state["current_start"] = candidate.get("start_id")
                        tids = candidate.get("task_ids") or []
                        state["current_task"] = tids[0] if tids else None
                        break
                state["eligible_starts"] = [state.get("current_start")] if state.get("current_start") else []
                state["blocked_until_previous_pass"] = [
                    str(s.get("start_id")) for s in starts
                    if str(s.get("start_status") or "").upper() not in {"CLOSED_DONE", "COMPLETED", "DONE"}
                    and str(s.get("start_id")) != state.get("current_start")
                ]
            doc["status"] = "CLOSED"
            doc["closure_basis"] = "EXECUTION_EVIDENCE"
            doc["closed_at"] = self._now()
            doc["evidence"] = {
                "tasks_sha256": file_digest(self.root / "EXECUTION/TASKS.json"),
                "acceptance_sha256": file_digest(self.root / "EXECUTION/ACCEPTANCE.json"),
                "evidence_index_sha256": file_digest(self.root / "EXECUTION/EVIDENCE_INDEX.json"),
                "review_receipts_sha256": file_digest(self.root / "EXECUTION/REVIEW_RECEIPTS.json"),
                "coverage_sha256": file_digest(self.root / "EXECUTION/COVERAGE.json"),
                "plan_sha256": file_digest(self.root / "ONEPACK_PLAN.json"),
                "effective_plan_sha256": file_digest(self.root / "construction/effective-plan.json"),
                "runtime_contract_sha256": file_digest(self.root / "EXECUTION/RUNTIME_CONTRACT.json"),
                "runtime_actual": canonical_digest(frozen.get("runtime_actual") or {}),
            }
        if write:
            snapshot_paths = ["EXECUTION/STARTS.json", "state/STATE.json", "HANDOFF.json",
                              "EXECUTION/HANDOFF.json", "EXECUTION/RUN_STATE.json", "HANDOFF.md",
                              "state/RUN.json"]
            if not claim_only:
                snapshot_paths.append(start_receipt_rel)
            snapshot = {}
            for rel in snapshot_paths:
                target = self.root / rel
                snapshot[rel] = target.read_bytes() if target.is_file() else None
            atomic_text(self.root / "EXECUTION/STARTS.json",
                        json.dumps(starts_doc, ensure_ascii=False, indent=2) + "\n")
            atomic_text(self.root / "state/STATE.json",
                        json.dumps(state, ensure_ascii=False, indent=2) + "\n")
            self._sync_handoff_views(state, claim_closed=claim_only)
            if not claim_only:
                doc["evidence"]["state_sha256"] = file_digest(self.root / "state/STATE.json")
            if not claim_only and evidence and evidence.get("start_result") is not None:
                receipt = {
                    "schema_version": "1.0", "kind": "START_CLOSE_GATE",
                    "start_id": sid, "run_id": identity["run_id"],
                    "candidate_digest": identity["candidate_digest"],
                    "commit_sha": identity["commit_sha"], "commit_tree": identity["commit_tree"],
                    "gate_result": evidence["start_result"],
                    "task_gate_results": evidence["task_results"],
                    "baseline_claims": doc.get("baseline_claims") or {},
                    "plan_digest": doc.get("plan_digest"),
                    "plan_task_ids": sorted(plan_ids),
                    "task_receipt_digests": {
                        tid: doc["task_receipts"][tid] for tid in sorted(plan_ids)
                        if isinstance((doc.get("task_receipts") or {}).get(tid), dict)
                    },
                    "integration_evidence": (evidence or {}).get("integration_evidence"),
                    "close_digests": {
                        "ONEPACK_PLAN.json": file_digest(self.root / "ONEPACK_PLAN.json"),
                        "EXECUTION/RUNTIME_CONTRACT.json": file_digest(
                            self.root / "EXECUTION/RUNTIME_CONTRACT.json"),
                        "effective_plan_content_digest": str(
                            (load(self.root / "construction/effective-plan.json", {}) or {}
                             ).get("content_digest") or ""),
                        "effective_plan_digest": str(doc.get("plan_digest") or ""),
                        "runtime_actual": canonical_digest(frozen.get("runtime_actual") or {}),
                        "admission_path": str(doc.get("admission_path") or ""),
                        "admission_digest": str(doc.get("admission_digest") or ""),
                    },
                    "created_at": self._now(),
                }
                receipt["receipt_digest"] = canonical_digest(receipt)
                atomic_text(self.root / start_receipt_rel,
                            json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
                start["close_gate"] = {"path": start_receipt_rel,
                                       "digest": receipt["receipt_digest"],
                                       "file_sha256": file_digest(self.root / start_receipt_rel)}
                atomic_text(self.root / "EXECUTION/STARTS.json",
                            json.dumps(starts_doc, ensure_ascii=False, indent=2) + "\n")
                doc["close_gate"] = {"path": start_receipt_rel,
                                     "digest": receipt["receipt_digest"],
                                     "file_sha256": start["close_gate"]["file_sha256"]}
            if not claim_only:
                doc["evidence"]["starts_sha256"] = file_digest(self.root / "EXECUTION/STARTS.json")
            self.save_run(doc)
            if claim_only:
                return doc, []
            report = self.verify()
            if report.get("result") not in {"PASS", "WARN"}:
                for rel, data in snapshot.items():
                    target = self.root / rel
                    if data is None:
                        if target.exists():
                            target.unlink()
                    else:
                        handle, tmp = tempfile.mkstemp(prefix=target.name + ".", dir=str(target.parent))
                        with os.fdopen(handle, "wb") as fh:
                            fh.write(data)
                        os.replace(tmp, target)
                return None, ["PACKAGE_VERIFY_FAILED"]
        return doc, []
    def run_archive(self, write: bool = False):
        """Archive a terminal non-evidence RUN so a package can be rebuilt."""
        doc = self.load_run()
        if not doc:
            return None, ["RUN_NOT_STARTED"]
        status = str(doc.get("status") or "")
        if status not in {"CLOSED_CLAIMED", "CLOSED_LEGACY", "ABORTED"}:
            return None, [f"RUN_STATUS: {status}"]
        run_id = str(doc.get("run_id") or "RUN")
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", run_id)
        rel = f"state/RUN_ARCHIVE/{safe}.json"
        record = dict(doc, archived_at=self._now(), archived_from=status)
        sid = str(doc.get("start_id") or "")
        if write and status == "CLOSED_CLAIMED":
            starts_doc = load(self.root / "EXECUTION/STARTS.json", {}) or {}
            for start in starts_doc.get("starts") or []:
                if isinstance(start, dict) and str(start.get("start_id")) == sid:
                    start["start_status"] = "PLANNED"
                    start.pop("closed_at", None)
                    start.pop("claim_aborted_at", None)
            atomic_text(self.root / "EXECUTION/STARTS.json",
                        json.dumps(starts_doc, ensure_ascii=False, indent=2) + "\n")
        if write:
            chain = self.load_chain_state()
            if (isinstance(chain, dict) and str(chain.get("status")) == "RUNNING"
                    and str(chain.get("current")) == sid):
                chain["status"] = "PAUSED"
                chain["stop_reason"] = "USER_STOP"
                chain["updated_at"] = self._now()
                self.save_chain_state(chain)
            atomic_text(self.root / rel, json.dumps(record, ensure_ascii=False, indent=2) + "\n")
            self.run_path().unlink(missing_ok=True)
        return {"archived": rel, "run": record}, []

    def run_status(self):
        doc = self.load_run()
        if not doc:
            return {"schema_version": "1.0", "kind": "RUN_STATUS", "status": "NOT_STARTED"}
        return {"schema_version": "1.0", "kind": "RUN_STATUS", **doc}

    def verify_ready(self):
        report = self.verify()
        return report.get("result") in {"PASS", "WARN"}

    # ---------- report ----------

    def report(self):
        counts = {"P0": 0, "P1": 0, "P2": 0, "P3": 0}
        for f in self.findings:
            counts[f["severity"]] = counts.get(f["severity"], 0) + 1
        result = "FAIL" if counts["P0"] or counts["P1"] else ("WARN" if counts["P2"] or counts["P3"] else "PASS")
        return {"schema_version": "1.0", "kind": "ONEPACK", "package_kind": self.kind,
                "evidence_level": "STATIC", "audit_class": "LINT_ONLY",
                "gate_eligible": False, "can_close_task": False, "can_close_start": False, "can_close_release": False,
                "result": result, "finding_counts": counts, "checked": self.checked,
                "check_results": self.check_results,
                "findings": self.findings,
                "limitations": ["Static package/chain checks only; does not run code, tests, browsers, UX, deployment or release.",
                                "All acceptance may be NOT_RUN/UNCOVERED at package stage; this gate only proves the package can be executed START-by-START.",
                                "Cognition receipts prove a recorded challenge/attestation bound to the current brief; they do not prove the agent's internal state or prevent deliberate forgery by a writer."]
                                + ([] if self.generated else ["Legacy shape: generated-only strict checks (discovery/delta/quality/state/handoff) are skipped; PASS is structural."])}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["verify", "status", "start", "dispatch", "doctor", "audit", "cognition", "run", "chain", "evidence", "replay"])
    ap.add_argument("start_id", nargs="?")
    ap.add_argument("cognition_command", nargs="?")
    ap.add_argument("run_command", nargs="?")
    ap.add_argument("evidence_command", nargs="?")
    ap.add_argument("--start", dest="start_opt")
    ap.add_argument("--answers")
    ap.add_argument("--event", default="INITIAL")
    ap.add_argument("--root", default=".")
    ap.add_argument("--pre-audit", action="store_true",
                    help="Plan/contract checks only; skip team-audit, cognition and execution-state gates.")
    ap.add_argument("--run-live-checks", action="store_true",
                    help="Allow verify to execute the package-declared runtime inventory command.")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--force", action="store_true", help="Generate context for a non-current START (preview only).")
    ap.add_argument("--next", action="store_true", help="Include state/STATE.json next_legal_action in status.")
    ap.add_argument("--claims", action="store_true", help="Project acceptance gates as claim leaves.")
    ap.add_argument("--sha")
    ap.add_argument("--role")
    ap.add_argument("--verdict")
    ap.add_argument("--reviewer")
    ap.add_argument("--task")
    ap.add_argument("--case")
    ap.add_argument("--behavior")
    ap.add_argument("--command", dest="evidence_command_line")
    ap.add_argument("--artifact", action="append", default=[])
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--candidate")
    ap.add_argument("--regression", help="prior CLOSED_DONE START whose consumer suite is re-run on the current candidate")
    ap.add_argument("--tdd", action="store_true")
    ap.add_argument("--equivalent-reason")
    ap.add_argument("--equivalent-reviewer")
    ap.add_argument("--phase")
    ap.add_argument("--test-file", action="append", default=[])
    ap.add_argument("--test-node")
    ap.add_argument("--junit")
    ap.add_argument("--assertion")
    ap.add_argument("--case-node", action="append", default=[])
    ap.add_argument("--case-assertion", action="append", default=[])
    ap.add_argument("--refactor-reason")
    ap.add_argument("--baseline-reason")
    ap.add_argument("--confirm-rewind", action="store_true")
    ap.add_argument("--summary")
    ap.add_argument("--finding", action="append", default=[])
    ap.add_argument("--host-call-ref")
    ap.add_argument("--checkout")
    ap.add_argument("--invoke-reviewer")
    ap.add_argument("--context-id")
    ap.add_argument("--reviewer-role")
    ap.add_argument("--checklist", action="append", default=[])
    ap.add_argument("--claim-only", action="store_true")
    ap.add_argument("--reason")
    ap.add_argument("--group")
    ap.add_argument("--worktree", action="append", default=[])
    ap.add_argument("--lease")
    ap.add_argument("--bundle")
    ap.add_argument("--out")
    ap.add_argument("--isolation")
    ap.add_argument("--adopt-existing", action="store_true")
    ap.add_argument("--adopt-baseline", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    op = OnePack(root)
    op.run_live_checks = bool(getattr(args, "run_live_checks", False))
    historical = op.legacy_command_problem(str(args.command), bool(args.force))
    if historical:
        print(json.dumps({"result": "FAIL", **historical}, ensure_ascii=False, indent=2))
        return 1
    if args.command == "cognition":
        sub = str(args.cognition_command or "").lower()
        if not sub and str(args.start_id or "").lower() in {"brief", "challenge", "attest", "status",
                                                             "package-brief", "package-challenge",
                                                             "package-attest", "package-status", "code-brief"}:
            sub = str(args.start_id).lower()
        package_scope = sub.startswith("package-")
        action = sub.split("-", 1)[1] if package_scope else sub
        sid = "PACKAGE" if package_scope else str(args.start_opt or (args.start_id if sub != str(args.start_id or "").lower() else "") or "")
        contract = op.cognition_contract()
        if sub in {"status", "package-status"}:
            starts, _tasks = op.detect()
            rows = []
            for start in starts:
                sid_i = str(start.get("start_id"))
                try:
                    brief = op.cognition_brief(sid_i)
                except Exception as exc:
                    rows.append({"start_id": sid_i, "brief": None, "error": str(exc)})
                    continue
                receipt = cognition.valid_receipt(root, sid_i, brief, contract)
                rows.append({"start_id": sid_i, "brief_digest": brief.get("brief_digest"),
                             "valid_receipt": (receipt or {}).get("receipt_id"),
                             "result": (receipt or {}).get("result") or "MISSING"})
            package_row = None
            try:
                pbrief = op.package_brief()
                preceipt = cognition.valid_receipt(root, "PACKAGE", pbrief, contract)
                package_row = {"scope": "PACKAGE", "brief_digest": pbrief.get("brief_digest"),
                               "valid_receipt": (preceipt or {}).get("receipt_id"),
                               "result": (preceipt or {}).get("result") or "MISSING"}
            except Exception as exc:
                package_row = {"scope": "PACKAGE", "brief": None, "error": str(exc)}
            print(json.dumps({"kind": "COGNITION_STATUS", "contract": contract,
                              "generation": cognition.load_receipts(root).get("generation"),
                              "starts": rows, "package": package_row}, ensure_ascii=False, indent=2))
            return 0
        if sub == "code-brief":
            if not sid:
                print(json.dumps({"result": "FAIL", "error": "--start is required"}, ensure_ascii=False, indent=2))
                return 1
            try:
                cbrief = op.code_brief(sid)
            except Exception as exc:
                reason = str(exc)
                error = reason if reason.startswith(("RUNTIME_", "MODEL_COGNITION_")) else "CODE_BRIEF_BUILD_FAILED"
                print(json.dumps({"result": "FAIL", "error": error, "start_id": sid,
                                  "detail": reason}, ensure_ascii=False, indent=2))
                return 1
            if cbrief.get("model_cognition_status") not in (None, "ALIGNED"):
                print(json.dumps({"result": "FAIL", "error": "COGNITION_MODEL_INDEX_INVALID",
                                  "start_id": sid, "status": cbrief.get("model_cognition_status"),
                                  "fix": "Regenerate MODEL/COGNITION.json."}, ensure_ascii=False, indent=2))
                return 1
            print(cognition.brief_text(cbrief), end="")
            return 0
        if not action or action not in {"brief", "challenge", "attest"}:
            print(json.dumps({"result": "FAIL", "error": "COGNITION_SUBCOMMAND_REQUIRED",
                              "fix": "Use cognition brief|challenge|attest|status or package-brief|package-challenge|package-attest|package-status."}, ensure_ascii=False, indent=2))
            return 1
        if not sid:
            print(json.dumps({"result": "FAIL", "error": "--start is required"}, ensure_ascii=False, indent=2))
            return 1
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$", sid):
            print(json.dumps({"result": "FAIL", "error": "BAD_START_ID", "start_id": sid},
                             ensure_ascii=False, indent=2))
            return 1
        try:
            brief = op.package_brief() if package_scope else op.cognition_brief(sid)
        except Exception as exc:
            reason = str(exc)
            error = reason if reason.startswith("RUNTIME_") else "COGNITION_BRIEF_BUILD_FAILED"
            print(json.dumps({"result": "FAIL", "error": error,
                              "start_id": sid, "detail": reason}, ensure_ascii=False, indent=2))
            return 1
        if brief.get("model_cognition_status") not in (None, "ALIGNED"):
            print(json.dumps({"result": "FAIL", "error": "COGNITION_MODEL_INDEX_INVALID",
                              "start_id": sid, "status": brief.get("model_cognition_status"),
                              "fix": "Regenerate MODEL/COGNITION.json from the current MODEL."},
                             ensure_ascii=False, indent=2))
            return 1
        if action == "brief":
            print(cognition.brief_text(brief), end="")
            return 0
        challenge_path = root / "state/cognition" / ("package-challenge.json" if package_scope else f"challenge-{sid}.json")
        if action == "challenge":
            text = cognition.brief_text(brief)
            brief_sha = cognition.text_sha(text)
            challenge = cognition.make_challenge(brief, contract, brief_sha)
            if args.write:
                (root / "state/cognition").mkdir(parents=True, exist_ok=True)
                brief_name = "package-brief.md" if package_scope else f"brief-{sid}.md"
                (root / "state/cognition" / brief_name).write_text(text, encoding="utf-8")
                challenge["brief_path"] = f"state/cognition/{brief_name}"
                body = {k: v for k, v in challenge.items() if k != "challenge_digest"}
                challenge["challenge_digest"] = cognition.canonical_sha(body)
                challenge_path.write_text(json.dumps(challenge, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
            print(json.dumps(challenge, ensure_ascii=False, indent=2))
            return 0
        # attest
        if not args.answers:
            print(json.dumps({"result": "FAIL", "error": "--answers is required"},
                             ensure_ascii=False, indent=2))
            return 1
        answers_path = (root / str(args.answers)).resolve()
        try:
            answers_path.relative_to(root)
        except ValueError:
            print(json.dumps({"result": "FAIL", "error": "ANSWERS_PATH_UNSAFE",
                              "path": str(args.answers),
                              "fix": "Keep the answers file inside the package root."},
                             ensure_ascii=False, indent=2))
            return 1
        if not answers_path.is_file():
            print(json.dumps({"result": "FAIL", "error": "ANSWERS_NOT_FOUND",
                              "path": str(args.answers)}, ensure_ascii=False, indent=2))
            return 1
        try:
            answers = json.loads(answers_path.read_text(encoding="utf-8"))
            challenge = json.loads(challenge_path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(json.dumps({"result": "FAIL", "error": "COGNITION_INPUT_UNREADABLE",
                              "detail": str(exc)}, ensure_ascii=False, indent=2))
            return 1
        if not isinstance(answers, dict) or not isinstance(challenge, dict):
            print(json.dumps({"result": "FAIL", "error": "COGNITION_INPUT_INVALID",
                              "fix": "Answers and challenge must be JSON objects."},
                             ensure_ascii=False, indent=2))
            return 1
        cid = str(challenge.get("challenge_id") or "")
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$", cid):
            print(json.dumps({"result": "FAIL", "error": "COGNITION_CHALLENGE_ID_INVALID",
                              "fix": "Regenerate the challenge; the ID must be path-safe."},
                             ensure_ascii=False, indent=2))
            return 1
        if (str(challenge.get("brief_digest") or "") != str(brief.get("brief_digest") or "")
                or str(challenge.get("plan_digest") or "") != str(brief.get("plan_digest") or "")):
            print(json.dumps({"result": "FAIL", "error": "COGNITION_BRIEF_STALE",
                              "fix": "The challenge belongs to a different brief or plan; request a new challenge."},
                             ensure_ascii=False, indent=2))
            return 1
        if str(challenge.get("brief_sha256") or "") != cognition.text_sha(cognition.brief_text(brief)):
            print(json.dumps({"result": "FAIL", "error": "COGNITION_BRIEF_STALE",
                              "fix": "The challenge was not issued for the current brief; request a new challenge."},
                             ensure_ascii=False, indent=2))
            return 1
        challenge_rows = [o for o in (challenge.get("objects") or []) if isinstance(o, dict)]
        challenge_ids = [str(o.get("object_id")) for o in challenge_rows]
        if (len(challenge_rows) != len(challenge.get("objects") or [])
                or not challenge_ids or any(not o.get("object_id") for o in challenge_rows)
                or len(set(challenge_ids)) != len(challenge_ids)):
            print(json.dumps({"result": "FAIL", "error": "COGNITION_CHALLENGE_INVALID",
                              "fix": "Every challenge object must be a distinct object with an object_id; request a new challenge."},
                             ensure_ascii=False, indent=2))
            return 1
        body = {k: v for k, v in challenge.items() if k != "challenge_digest"}
        if not challenge.get("challenge_digest") or cognition.canonical_sha(body) != str(challenge.get("challenge_digest")):
            print(json.dumps({"result": "FAIL", "error": "COGNITION_CHALLENGE_DIGEST",
                              "fix": "The challenge content does not match its digest; request a new challenge."},
                             ensure_ascii=False, indent=2))
            return 1
        try:
            sample_ids = {str(o.get("object_id")) for o in cognition.challenge_sample(brief, contract)}
        except Exception:
            sample_ids = set()
        if set(challenge_ids) != sample_ids:
            print(json.dumps({"result": "FAIL", "error": "COGNITION_CHALLENGE_SAMPLE",
                              "fix": "The challenge is not the canonical sample for this brief; request a new challenge."},
                             ensure_ascii=False, indent=2))
            return 1
        if str(answers.get("challenge_id") or "") != str(challenge.get("challenge_id") or ""):
            print(json.dumps({"result": "FAIL", "error": "COGNITION_CHALLENGE_MISMATCH",
                              "fix": "Run cognition challenge again and answer that challenge."},
                             ensure_ascii=False, indent=2))
            return 1
        if str(answers.get("brief_sha256") or "") != str(challenge.get("brief_sha256") or ""):
            print(json.dumps({"result": "FAIL", "error": "COGNITION_DELIVERY_MISMATCH",
                              "fix": "Read the exact delivered brief, then answer with its brief_sha256."},
                             ensure_ascii=False, indent=2))
            return 1
        if str(answers.get("brief_digest") or "") != str(brief.get("brief_digest") or ""):
            print(json.dumps({"result": "FAIL", "error": "COGNITION_BRIEF_STALE",
                              "fix": "The brief changed; re-read it and request a new challenge."},
                             ensure_ascii=False, indent=2))
            return 1
        result = cognition.grade_challenge(brief, challenge, answers, contract)
        receipt = cognition.receipt_for_answers(root, brief, challenge, answers, result, args.event)
        record = {"schema_version": "1.0", "challenge": challenge,
                  "answers": answers, "grading": result}
        record_rel = (f"state/cognition/package-attest-{challenge.get('challenge_id')}.json"
                      if package_scope else f"state/cognition/attest-{challenge.get('challenge_id')}.json")
        receipt["attestation_path"] = record_rel
        receipt["attestation_digest"] = cognition.canonical_sha(record)
        if args.write:
            record_path = root / record_rel
            record_path.parent.mkdir(parents=True, exist_ok=True)
            record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            cognition.append_receipt(root, receipt)
        out = {"kind": "COGNITION_ATTEST", "scope": "PACKAGE" if package_scope else "START",
               "start_id": sid, "receipt": receipt, "grading": result,
               "written": bool(args.write)}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if result.get("result") == "RELIABLE" else 1
    if args.command == "evidence":
        _lock, _lock_error = acquire_coordinator_lock(root)
        if _lock_error:
            print(json.dumps({"result": "FAIL", "error": _lock_error,
                              "fix": "Another coordinator action is in progress."},
                             ensure_ascii=False, indent=2))
            return 1
        recover_pending_txn(root)
        evidence_sub = str(args.evidence_command or args.start_id or "").lower()
        if evidence_sub not in {"run", "tdd", "tdd-suite"}:
            print(json.dumps({"result": "FAIL", "error": "EVIDENCE_SUBCOMMAND_REQUIRED",
                              "fix": "Use evidence run|tdd|tdd-suite --task T --command ..."},
                             ensure_ascii=False, indent=2))
            return 1
        if not args.task:
            print(json.dumps({"result": "FAIL", "error": "TASK_REQUIRED"}, ensure_ascii=False, indent=2))
            return 1
        plan_task, _scopes, _task_sid = op._task_scope(str(args.task))
        _effective = load(root / "construction/effective-plan.json", {}) or {}
        _tasks_doc = load(root / "EXECUTION/TASKS.json", {}) or {}
        _has_plan = bool(_effective or _tasks_doc)
        if _has_plan and not plan_task:
            print(json.dumps({"result": "FAIL", "error": "TASK_NOT_IN_PLAN", "task_id": str(args.task)},
                             ensure_ascii=False, indent=2))
            return 1
        if evidence_sub == "tdd-suite":
            admission = op._task_chain_guard(str(args.task), "evidence")
            if admission:
                print(json.dumps({"result": "FAIL", "error": admission}, ensure_ascii=False, indent=2))
                return 1
            case_nodes: dict[str, str] = {}
            assertions: dict[str, str] = {}
            try:
                for item in args.case_node or []:
                    case_id, node = str(item).split("=", 1)
                    case_nodes[case_id.strip()] = node.strip()
                for item in args.case_assertion or []:
                    case_id, text = str(item).split("=", 1)
                    assertions[case_id.strip()] = text.strip()
                out, errors = op.run_tdd_suite(
                    str(args.task), str(args.evidence_command_line or ""),
                    str(args.phase or ""), list(args.test_file or []),
                    list(args.artifact or []), str(args.candidate or ""),
                    args.timeout, case_nodes, str(args.junit or ""),
                    assertions, bool(args.write))
            except ValueError:
                out, errors = None, ["CASE_NODE_FORMAT: use CASE=file::nodeid"]
            except Exception as exc:  # noqa: BLE001
                import traceback
                out, errors = None, [f"TDD_SUITE_FAILED: {type(exc).__name__}: {exc}\n{traceback.format_exc()[-1200:]}"]
            if errors:
                print(json.dumps({"result": "FAIL", "error": errors[0], "errors": errors},
                                 ensure_ascii=False, indent=2))
                return 1
            if args.write:
                phase = str(args.phase or "").lower()
                event_type = {"red": "TASK_RED", "green": "TASK_GREEN",
                              "refactor": "TASK_REFACTOR"}.get(phase, "TASK_EVIDENCE")
                event, journal_error = append_journal_event(
                    root, event_type, start_id=_first_string(out, ("start_id",)),
                    task_id=str(args.task), doc=out,
                    payload={"subcommand": "tdd-suite", "phase": phase})
                if journal_error:
                    print(json.dumps({"result": "FAIL", "error": "JOURNAL_APPEND_FAILED",
                                      "detail": journal_error}, ensure_ascii=False, indent=2))
                    return 1
                if isinstance(out, dict):
                    if event is not None:
                        out["journal_event"] = event.get("event_id")
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if evidence_sub == "tdd":
            if not str(args.case or "").strip():
                print(json.dumps({"result": "FAIL", "error": "CASE_REQUIRED"}, ensure_ascii=False, indent=2))
                return 1
            admission = op._task_chain_guard(str(args.task), "evidence")
            if admission:
                print(json.dumps({"result": "FAIL", "error": admission}, ensure_ascii=False, indent=2))
                return 1
            try:
                out, errors = op.run_tdd_phase(
                    str(args.task), str(args.case), str(args.evidence_command_line or ""),
                    str(args.phase or ""), list(args.test_file or []), list(args.artifact or []),
                    str(args.candidate or ""), args.timeout,
                    str(args.refactor_reason or ""), bool(args.write),
                    str(args.test_node or ""), str(args.junit or ""),
                    str(args.assertion or ""), str(args.behavior or ""), str(args.baseline_reason or ""))
            except Exception as exc:  # noqa: BLE001
                import traceback
                out, errors = None, [f"TDD_CAPTURE_FAILED: {type(exc).__name__}: {exc}\n{traceback.format_exc()[-1200:]}"]
            if errors:
                print(json.dumps({"result": "FAIL", "error": errors[0], "errors": errors},
                                 ensure_ascii=False, indent=2))
                return 1
            if args.write:
                phase = str(args.phase or "").lower()
                event_type = {"red": "TASK_RED", "green": "TASK_GREEN",
                              "refactor": "TASK_REFACTOR"}.get(phase, "TASK_EVIDENCE")
                event, journal_error = append_journal_event(
                    root, event_type, start_id=_first_string(out, ("start_id",)),
                    task_id=str(args.task), doc=out,
                    payload={"subcommand": "tdd", "phase": phase,
                             "case_id": str(args.case or "")})
                if journal_error:
                    print(json.dumps({"result": "FAIL", "error": "JOURNAL_APPEND_FAILED",
                                      "detail": journal_error}, ensure_ascii=False, indent=2))
                    return 1
                if isinstance(out, dict):
                    if event is not None:
                        out["journal_event"] = event.get("event_id")
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        acc = load(root / "EXECUTION/ACCEPTANCE.json", {}) or {}
        gate_rows = [g for g in (acc.get("gates") or acc.get("acceptance") or []) if isinstance(g, dict)]
        case_id = str(args.case or "")
        gate = next((g for g in gate_rows
                     if str(g.get("gate_id") or g.get("acceptance_id")) == case_id), None)
        if gate is None and case_id:
            print(json.dumps({"result": "FAIL", "error": "CASE_NOT_FOUND", "case_id": case_id},
                             ensure_ascii=False, indent=2))
            return 1
        if gate is None:
            print(json.dumps({"result": "FAIL", "error": "CASE_REQUIRED"}, ensure_ascii=False, indent=2))
            return 1
        gate_tasks = {str(x) for x in (gate.get("task_ids") or []) if str(x)}
        if gate.get("task_id"):
            gate_tasks.add(str(gate.get("task_id")))
        if gate_tasks and str(args.task) not in gate_tasks:
            print(json.dumps({"result": "FAIL", "error": "CASE_NOT_TASK",
                              "case_id": case_id, "task_id": str(args.task)},
                             ensure_ascii=False, indent=2))
            return 1
        regression_start = str(getattr(args, "regression", "") or "")
        if regression_start:
            starts_doc = load(root / "EXECUTION/STARTS.json", {}) or {}
            prior = next((s for s in (starts_doc.get("starts") or [])
                          if isinstance(s, dict) and str(s.get("start_id")) == regression_start), None)
            if prior is None or str(prior.get("start_status") or prior.get("status")).upper() != "CLOSED_DONE":
                print(json.dumps({"result": "FAIL", "error": "REGRESSION_START_NOT_CLOSED",
                                  "start_id": regression_start}, ensure_ascii=False, indent=2))
                return 1
            if str(prior.get("integration_acceptance_id") or "") != case_id:
                print(json.dumps({"result": "FAIL", "error": "REGRESSION_CASE_NOT_INTEGRATION",
                                  "start_id": regression_start, "case_id": case_id},
                                 ensure_ascii=False, indent=2))
                return 1
        else:
            admission = op._task_chain_guard(str(args.task), "evidence")
            if admission:
                print(json.dumps({"result": "FAIL", "error": admission}, ensure_ascii=False, indent=2))
                return 1
        expected_command = str(gate.get("command") or "").strip()
        command = str(args.evidence_command_line or expected_command).strip()
        if not command:
            print(json.dumps({"result": "FAIL", "error": "EVIDENCE_COMMAND_MISSING"}, ensure_ascii=False, indent=2))
            return 1
        if not op._strict_evidence() and not args.evidence_command_line:
            command = expected_command
        if op._strict_evidence() and command != expected_command:
            print(json.dumps({"result": "FAIL", "error": "EVIDENCE_COMMAND_MISMATCH",
                              "expected": expected_command, "actual": command},
                             ensure_ascii=False, indent=2))
            return 1
        candidate = str(args.candidate or "")
        if not candidate:
            try:
                candidate = str((op.candidate_manifest() or {}).get("digest") or "")
            except Exception:
                candidate = ""
        if not candidate:
            print(json.dumps({"result": "FAIL", "error": "EVIDENCE_CANDIDATE_MISSING",
                              "fix": "Pass --candidate with the frozen candidate digest."},
                             ensure_ascii=False, indent=2))
            return 1
        task_run = op.load_task_run(str(args.task))
        task_status = str((task_run or {}).get("status") or "") if isinstance(task_run, dict) else ""
        if not isinstance(task_run, dict) or not task_run:
            plan_task, _plan_scopes, plan_sid = op._task_scope(str(args.task))
            if plan_task and plan_sid:
                print(json.dumps({"result": "FAIL", "error": "EVIDENCE_TASK_RUN_MISSING",
                                  "fix": "Begin the Task before capturing formal acceptance evidence."},
                                 ensure_ascii=False, indent=2))
                return 1
        head_tree = ""
        if isinstance(task_run, dict) and task_run:
            if task_status == "ADMITTED":
                print(json.dumps({"result": "FAIL", "error": "EVIDENCE_TASK_NOT_FROZEN",
                                  "fix": "Freeze the Task candidate before capturing formal acceptance evidence."},
                                 ensure_ascii=False, indent=2))
                return 1
            if task_status == "ABORTED":
                print(json.dumps({"result": "FAIL", "error": "EVIDENCE_TASK_ABORTED",
                                  "fix": "A new Task run must be begun before capturing evidence."},
                                 ensure_ascii=False, indent=2))
                return 1
            if task_status not in {"FROZEN", "COMMITTED", "DONE"}:
                print(json.dumps({"result": "FAIL", "error": "EVIDENCE_TASK_STATUS",
                                  "status": task_status,
                                  "fix": "Only FROZEN, COMMITTED, or DONE Task runs can carry acceptance evidence."},
                                 ensure_ascii=False, indent=2))
                return 1
            if task_status in {"COMMITTED", "DONE"}:
                head_tree = op._git("rev-parse", "HEAD^{tree}").strip()
                if not head_tree or candidate != head_tree:
                    print(json.dumps({"result": "FAIL", "error": "EVIDENCE_CANDIDATE_NOT_HEAD",
                                      "fix": "Post-commit evidence must bind the current Task commit tree."},
                                     ensure_ascii=False, indent=2))
                    return 1
            elif task_status == "FROZEN":
                frozen = str((task_run.get("candidate") or {}).get("digest") or "")
                if not frozen or candidate != frozen:
                    print(json.dumps({"result": "FAIL", "error": "TDD_CANDIDATE_NOT_FROZEN",
                                      "fix": "Evidence must run on the Task's frozen candidate."},
                                     ensure_ascii=False, indent=2))
                    return 1
                live = op.candidate_manifest()
                if op.candidate_content_digest(live) != op.candidate_content_digest(
                        task_run.get("candidate") or {}):
                    print(json.dumps({"result": "FAIL", "error": "TDD_CANDIDATE_NOT_FROZEN",
                                      "fix": "The live worktree content is not the frozen candidate."},
                                     ensure_ascii=False, indent=2))
                    return 1
        record = host_evidence.capture(root, str(args.task), case_id, command,
                                       args.artifact, str(gate.get("oracle") or ""),
                                       candidate, args.timeout)
        effective = load(root / "construction/effective-plan.json", {}) or {}
        plan_task = next((t for t in (effective.get("tasks") or [])
                          if isinstance(t, dict) and str(t.get("task_id")) == str(args.task)), {})
        matrix_doc = ({"cases": plan_task.get("test_matrix") or []}
                      if plan_task else (load(root / "EXECUTION/TEST_MATRIX.json", {}) or {}))
        matrix_case = next((c for c in (matrix_doc.get("cases") or [])
                            if isinstance(c, dict) and str(c.get("case_id")) == case_id), {})
        matrix_node = str(((matrix_case.get("test") or {}) if isinstance(matrix_case.get("test"), dict)
                           else {}).get("node") or "")
        if matrix_node:
            record["test_node"] = matrix_node
            record["test_file"] = matrix_node.split("::")[0]
        if args.tdd:
            reason = str(args.equivalent_reason or "").strip()
            reviewer = str(args.equivalent_reviewer or "").strip()
            if not reason:
                print(json.dumps({"result": "FAIL", "error": "TDD_RED_REQUIRED",
                                  "fix": "Capture RED/GREEN with evidence tdd, or use --equivalent-reason plus --equivalent-reviewer for a non-behavior Task."},
                                 ensure_ascii=False, indent=2))
                return 1
            if not reviewer:
                print(json.dumps({"result": "FAIL", "error": "TDD_EQUIVALENT_REVIEWER_REQUIRED",
                                  "fix": "Name the reviewer who approved the non-behavior equivalent check."},
                                 ensure_ascii=False, indent=2))
                return 1
            if not str(args.host_call_ref or "").strip() and not str(args.context_id or "").strip():
                print(json.dumps({"result": "FAIL", "error": "TDD_EQUIVALENT_REVIEW_BINDING",
                                  "fix": "Record the reviewer's host_call_ref or context_id."},
                                 ensure_ascii=False, indent=2))
                return 1
            record.update({"kind": "TDD", "equivalent_check": True,
                           "equivalent_reason": reason,
                           "equivalent_review": {"reviewer": reviewer,
                                                 "candidate_digest": candidate,
                                                 "host_call_ref": str(args.host_call_ref or ""),
                                                 "context_id": str(args.context_id or ""),
                                                 "reviewed_at": host_evidence.now()}})
        if isinstance(task_run, dict) and task_run:
            post = op.candidate_manifest()
            if task_status == "FROZEN" and op.candidate_content_digest(post) != op.candidate_content_digest(
                    task_run.get("candidate") or {}):
                print(json.dumps({"result": "FAIL", "error": "EVIDENCE_CANDIDATE_CHANGED_DURING_RUN",
                                  "fix": "The command changed the frozen worktree; discard or re-freeze."},
                                 ensure_ascii=False, indent=2))
                return 1
            if task_status in {"COMMITTED", "DONE"}:
                post_head = op._git("rev-parse", "HEAD^{tree}").strip()
                if (post.get("worktree") or [] or not head_tree
                        or post_head != head_tree):
                    print(json.dumps({"result": "FAIL", "error": "EVIDENCE_CANDIDATE_CHANGED_DURING_RUN",
                                      "fix": "The integration evidence command changed the committed Task tree."},
                                     ensure_ascii=False, indent=2))
                    return 1
        if regression_start:
            record["kind"] = "REGRESSION"
            record["regression_start"] = regression_start
        if args.write:
            scan_blockers = []
            if (record.get("result") == "PASS" and not regression_start
                    and str(record.get("kind") or "").upper() != "TDD"):
                validation, scan_blockers = op._gate_validation_errors(record, gate)
                if validation:
                    record["result"] = "FAIL"
                    record["validation_errors"] = validation[:20]
                elif scan_blockers:
                    record["gate_blockers"] = scan_blockers[:20]
            host_evidence.append_record(root, record)
            if record.get("result") == "PASS":
                if regression_start:
                    op._record_regression_result(record, regression_start)
                elif not scan_blockers:
                    op._apply_evidence_to_gate(record)
        if (args.write and record.get("result") == "PASS"
                and record.get("test_file") and record.get("test_node")):
            try:
                import test_history_check
                history = test_history_check.write(
                    root, test_path=str(record["test_file"]), runner="host",
                    nodes=[str(record["test_node"])], owner_task=str(args.task),
                    run_id=str(record.get("run_id") or ""),
                    commit=op._git("rev-parse", "HEAD").strip(),
                    fixtures=[], helpers=[])
                record["test_history_record"] = history.get("record_digest")
            except Exception as exc:  # noqa: BLE001
                record["test_history_error"] = f"{type(exc).__name__}: {exc}"
        if args.write:
            event, journal_error = append_journal_event(
                root, "EVIDENCE", start_id=_first_string(record, ("start_id",)),
                task_id=str(args.task), doc=record,
                payload={"subcommand": "evidence", "case_id": case_id,
                         "result": record.get("result"),
                         "command_sha256": record.get("command_sha256")})
            if journal_error:
                print(json.dumps({"result": "FAIL", "error": "JOURNAL_APPEND_FAILED",
                                  "detail": journal_error}, ensure_ascii=False, indent=2))
                return 1
            if event is not None:
                record["journal_event"] = event.get("event_id")
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return 0 if record.get("result") == "PASS" else 1
    if args.command in {"verify", "audit"}:
        report = op.verify(pre_audit=bool(getattr(args, "pre_audit", False)))
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["result"] in {"PASS", "WARN"} else 1
    if args.command == "replay":
        migration = load(root / "EXECUTION/PLAN_MIGRATION.json", {}) or {}
        if migration.get("replay_required") is not True:
            print(json.dumps({"result": "NOT_APPLICABLE"}, ensure_ascii=False))
            return 0
        effective = load(root / "construction/effective-plan.json", {}) or {}
        spec = load(root / "EXECUTION/GATES/SPEC.json", {}) or {}
        rewind = str(args.start_opt or migration.get("rewind_to_start") or "").strip()
        starts = {str(row.get("start_id")) for row in (effective.get("starts") or [])
                  if isinstance(row, dict)}
        if not rewind or (starts and rewind not in starts):
            print(json.dumps({"result": "FAIL", "error": "REWIND_INVALID", "start": rewind},
                             ensure_ascii=False))
            return 1
        if not str(migration.get("spec_change_ref") or "").strip():
            print(json.dumps({"result": "FAIL", "error": "REPLAY_SPEC_CHANGE_REF_REQUIRED"},
                             ensure_ascii=False))
            return 1
        if not args.confirm_rewind:
            print(json.dumps({"result": "FAIL", "error": "REPLAY_CONFIRMATION_REQUIRED",
                              "fix": "Rewind the run to the declared START, then pass --confirm-rewind."},
                             ensure_ascii=False))
            return 1
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        archive_rel = ""
        reset = []
        if args.write:
            evidence = load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
            if evidence.get("records"):
                archive_rel = f"EXECUTION/REPLAY_ARCHIVE/{stamp}.json"
                archive = root / archive_rel
                archive.parent.mkdir(parents=True, exist_ok=True)
                archive.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
            tasks_doc = load(root / "EXECUTION/TASKS.json", {}) or {}
            member_tasks = {str(row.get("task_id")) for row in tasks_doc.get("tasks") or []
                            if isinstance(row, dict) and str(row.get("start_id")) == rewind}
            starts_doc = load(root / "EXECUTION/STARTS.json", {}) or {}
            for row in starts_doc.get("starts") or []:
                if isinstance(row, dict) and str(row.get("start_id")) == rewind:
                    row["status"] = "READY"
                    row.pop("closed_at", None)
                    reset.append(f"start:{rewind}")
            for row in tasks_doc.get("tasks") or []:
                if isinstance(row, dict) and str(row.get("task_id")) in member_tasks:
                    row["status"] = "PLANNED"
                    row.pop("completed_at", None)
                    reset.append(f"task:{row.get('task_id')}")
            if member_tasks:
                acceptance = load(root / "EXECUTION/ACCEPTANCE.json", {}) or {}
                for row in acceptance.get("gates") or []:
                    if isinstance(row, dict) and str(row.get("task_id")) in member_tasks:
                        row["status"] = "NOT_RUN"
                        row.pop("evidence_id", None)
                        reset.append(f"gate:{row.get('gate_id') or row.get('acceptance_id')}")
                archive_evidence = load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
                archive_evidence["records"] = [
                    row for row in archive_evidence.get("records") or []
                    if not (isinstance(row, dict) and str(row.get("task_id")) in member_tasks)]
                archive_evidence.setdefault("schema_version", "1.0")
                write_path = root / "EXECUTION/EVIDENCE_INDEX.json"
                write_path.write_text(json.dumps(archive_evidence, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")
                write_path2 = root / "EXECUTION/ACCEPTANCE.json"
                write_path2.write_text(json.dumps(acceptance, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")
                write_path3 = root / "EXECUTION/STARTS.json"
                write_path3.write_text(json.dumps(starts_doc, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")
                write_path4 = root / "EXECUTION/TASKS.json"
                write_path4.write_text(json.dumps(tasks_doc, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")
            state_path = root / "state/STATE.json"
            if state_path.is_file():
                state_doc = load(state_path, {}) or {}
                state_doc["current_start"] = rewind
                state_doc["current_task"] = None
                state_doc["replayed_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                state_path.write_text(json.dumps(state_doc, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")
        receipt = {"schema_version": "1.0", "kind": "REPLAY",
                   "status": "COMPLETED", "rewind_to_start": rewind,
                   "spec_change_ref": str(migration.get("spec_change_ref")),
                   "plan_digest": str(effective.get("plan_digest") or ""),
                   "spec_digest": str(spec.get("spec_digest") or ""),
                   "evidence_archive": archive_rel,
                   "rewind_reset": reset,
                   "rewind_confirmed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "completed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        if args.write:
            path = root / "EXECUTION/REPLAY.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
            print(json.dumps({"result": "WRITTEN", "path": "EXECUTION/REPLAY.json"},
                             ensure_ascii=False))
        else:
            print(json.dumps({"result": "PREVIEW", **receipt}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "status":
        if getattr(args, "claims", False):
            claims = op.claims_view()
            print(json.dumps(claims, ensure_ascii=False, indent=2))
            return 0 if claims["result"] == "PASS" else 1
        starts, tasks = op.detect()
        report = op.verify()
        visible_starts = [s for s in starts if not s.get("internal")]
        acc = load(root / "EXECUTION/ACCEPTANCE.json", {}) or load(root / "construction/effective-plan.json", {}) or {}
        gate_count = len(acc.get("gates") or acc.get("acceptance") or [])
        state_doc = load(root / "state/STATE.json", {}) or {}
        next_action = state_doc.get("next_legal_action") if isinstance(state_doc, dict) else None
        print(json.dumps({"kind": op.kind, "starts": len(visible_starts), "tasks": len(tasks),
                          "next_legal_action": next_action,
                          "acceptance_sources": getattr(op, "acceptance_sources", []),
                          "acceptance_gates": gate_count,
                          "acceptance_source_rows": getattr(op, "acceptance_total", 0),
                          "native_acceptance": getattr(op, "native_acceptance", []),
                          "foreign_plan": getattr(op, "foreign_plan", None),
                          "state": getattr(op, "state_path", None),
                          "result": report["result"], "finding_counts": report["finding_counts"]},
                         ensure_ascii=False, indent=2))
        return 0
    if args.command == "doctor":
        import shutil as _sh
        op.detect()
        tools = {name: _sh.which(name) for name in ["python3", "node", "pnpm", "git", "docker"]}
        print(json.dumps({"root": str(root), "tools": tools, "package_kind": op.kind,
                          "note": "Missing provider/credentials are not package failures."}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "run":
        op.detect()
        sub = str(args.run_command or args.start_id or "").lower()
        sid = str(args.start_opt or (args.start_id if args.start_id and args.start_id.lower() != sub else "") or "")
        if sub in {"begin", "freeze", "review", "task-begin", "task-freeze", "task-review",
                   "task-precommit", "task-done", "task-commit", "task-rework", "task-reopen", "task-abort",
                   "task-export", "group-open", "group-import", "group-integrate",
                   "group-verify", "group-close",
                   "stage-review", "commit", "close", "rework", "abort", "archive"}:
            _lock, _lock_error = acquire_coordinator_lock(root)
            if _lock_error:
                print(json.dumps({"result": "FAIL", "error": _lock_error,
                                  "fix": "Another coordinator action is in progress."}, ensure_ascii=False, indent=2))
                return 1
            recover_pending_txn(root)
        if sub == "status":
            print(json.dumps(op.run_status(), ensure_ascii=False, indent=2))
            return 0
        if sub not in {"begin", "freeze", "review", "task-begin", "task-freeze", "task-review",
                       "task-precommit", "task-done", "task-commit", "task-rework", "task-reopen", "task-abort",
                       "task-export", "group-open", "group-import", "group-integrate",
                       "group-verify", "group-close",
                   "stage-review", "commit", "close", "rework", "abort", "archive"}:
            print(json.dumps({"result": "FAIL", "error": "RUN_SUBCOMMAND_REQUIRED",
                              "fix": "Use run begin|freeze|review|task-begin|task-freeze|task-review|task-precommit|task-done|task-commit|task-rework|task-abort|stage-review|rework|abort|commit|close|archive|status."}, ensure_ascii=False, indent=2))
            return 1
        if sub in {"begin"} and not sid:
            print(json.dumps({"result": "FAIL", "error": "START_REQUIRED"}, ensure_ascii=False, indent=2))
            return 1
        if sub in {"task-begin", "task-freeze", "task-review", "task-precommit", "task-commit",
                   "task-rework", "task-reopen", "task-abort", "task-export",
                   "group-import", "group-integrate"} and not args.task:
            print(json.dumps({"result": "FAIL", "error": "TASK_REQUIRED"}, ensure_ascii=False, indent=2))
            return 1
        if sub in {"group-open", "group-import", "group-integrate",
                   "group-verify", "group-close"} and not args.group:
            print(json.dumps({"result": "FAIL", "error": "GROUP_REQUIRED"}, ensure_ascii=False, indent=2))
            return 1
        if sub == "begin":
            doc, errors = op.run_begin(sid, args.write, adopt_existing=args.adopt_existing)
        elif sub == "task-begin":
            doc, errors = op.run_task_begin(str(args.task), args.write,
                                            group_id=str(args.group or ""),
                                            lease_token=str(args.lease or ""))
        elif sub == "task-export":
            if not args.out:
                print(json.dumps({"result": "FAIL", "error": "OUT_REQUIRED"}, ensure_ascii=False, indent=2))
                return 1
            doc, errors = op.run_task_export(str(args.task), str(args.out), args.write)
        elif sub == "group-open":
            if not sid:
                print(json.dumps({"result": "FAIL", "error": "START_REQUIRED"}, ensure_ascii=False, indent=2))
                return 1
            worktrees = {}
            for raw in args.worktree or []:
                tid, sep, path = str(raw).partition("=")
                if not sep or not tid.strip() or not path.strip():
                    print(json.dumps({"result": "FAIL", "error": "WORKTREE_INVALID",
                                      "fix": "Use --worktree TASK=/abs/path."}, ensure_ascii=False, indent=2))
                    return 1
                worktrees[tid.strip()] = path.strip()
            isolation = {}
            if args.isolation:
                isolation = load((root / str(args.isolation)).resolve(), {}) or {}
                if not isinstance(isolation, dict):
                    print(json.dumps({"result": "FAIL", "error": "ISOLATION_INVALID"}, ensure_ascii=False, indent=2))
                    return 1
            doc, errors = op.group_open(sid, str(args.group), worktrees, isolation, args.write)
        elif sub == "group-import":
            if not args.bundle:
                print(json.dumps({"result": "FAIL", "error": "BUNDLE_REQUIRED"}, ensure_ascii=False, indent=2))
                return 1
            doc, errors = op.group_import(str(args.group), str(args.task), str(args.bundle), args.write)
        elif sub == "group-integrate":
            doc, errors = op.group_integrate(str(args.group), str(args.task), args.write)
        elif sub == "group-verify":
            doc, errors = op.group_verify(str(args.group), args.write)
        elif sub == "group-close":
            doc, errors = op.group_close(str(args.group), args.write)
        elif sub == "task-freeze":
            doc, errors = op.run_task_freeze(str(args.task), args.write)
        elif sub == "task-review":
            findings = []
            finding_error = ""
            for raw in args.finding or []:
                text = str(raw)
                if "|" in text:
                    parts = [p.strip() for p in text.split("|", 3)]
                    if len(parts) == 4:
                        sev, case_id, gap_type, message = parts
                    else:
                        sev, message = "", ""
                        case_id = gap_type = ""
                else:
                    sev, _, message = text.partition(":")
                    case_id = gap_type = ""
                sev = sev.strip().upper()
                if sev not in {"P0", "P1", "P2", "P3", "INFO"} or not message.strip():
                    finding_error = ("REVIEW_FINDING_INVALID: use SEVERITY: message "
                                     "or SEVERITY|case_id|gap_type|message")
                    break
                finding = {"severity": sev, "status": "OPEN",
                           "message": message.strip()}
                if case_id:
                    finding["case_id"] = case_id
                if gap_type:
                    finding["gap_type"] = gap_type.upper()
                findings.append(finding)
            if finding_error:
                print(json.dumps({"result": "FAIL", "error": finding_error},
                                 ensure_ascii=False, indent=2))
                return 1
            doc, errors = op.run_task_review(str(args.task), str(args.role or ""),
                                             str(args.verdict or ""), str(args.reviewer or ""),
                                             args.write, host_call_ref=str(args.host_call_ref or ""),
                                             context_id=str(args.context_id or ""),
                                             reviewer_role=str(args.reviewer_role or ""),
                                             summary=str(args.summary or ""), findings=findings,
                                             invoke_reviewer=str(args.invoke_reviewer or ""),
                                             checklist=[str(x) for x in (args.checklist or [])],
                                             checkout=str(args.checkout or ""))
        elif sub == "task-precommit":
            doc, errors = op.run_task_precommit(str(args.task), args.write)
        elif sub == "task-rework":
            doc, errors = op.run_task_rework(str(args.task), str(args.reason or ""), args.write)
        elif sub == "task-reopen":
            doc, errors = op.run_task_reopen(str(args.task), str(args.reason or ""), args.write)
        elif sub == "task-abort":
            doc, errors = op.run_task_abort(str(args.task), str(args.reason or ""), args.write)
        elif sub == "stage-review":
            if not sid:
                print(json.dumps({"result": "FAIL", "error": "START_REQUIRED"}, ensure_ascii=False, indent=2))
                return 1
            doc, errors = op.run_task_stage_review(
                sid, str(args.role or ""), str(args.verdict or ""), str(args.reviewer or ""),
                str(args.summary or ""), str(args.host_call_ref or ""),
                str(args.context_id or ""), args.write)
        elif sub == "task-commit":
            doc, errors = op.run_task_commit(str(args.task), str(args.sha or ""), args.write)
        elif sub == "freeze":
            doc, errors = op.run_freeze(args.write, adopt_baseline=args.adopt_baseline)
        elif sub == "review":
            doc, errors = op.run_review(str(args.role or ""), str(args.verdict or ""), str(args.reviewer or ""),
                                        args.write, host_call_ref=str(args.host_call_ref or ""),
                                        context_id=str(args.context_id or ""),
                                        reviewer_role=str(args.reviewer_role or ""))
        elif sub == "task-done":
            if not args.task:
                print(json.dumps({"result": "FAIL", "error": "TASK_REQUIRED"}, ensure_ascii=False, indent=2))
                return 1
            doc, errors = op.run_task_done(str(args.task), args.write)
        elif sub == "commit":
            doc, errors = op.run_commit(str(args.sha or ""), args.write)
        elif sub == "rework":
            doc, errors = op.run_rework(args.write)
        elif sub == "abort":
            doc, errors = op.run_abort(str(args.verdict or "USER_ABORT"), args.write)
        elif sub == "archive":
            doc, errors = op.run_archive(args.write)
            if errors:
                print(json.dumps({"result": "FAIL", "error": errors[0], "errors": errors},
                                 ensure_ascii=False, indent=2))
                return 1
            print(json.dumps({"result": "WRITTEN" if args.write else "PREVIEW", **doc},
                             ensure_ascii=False, indent=2))
            return 0
        else:
            task_files = sorted((root / "state/TASK_RUNS").glob("*.json")) \
                if (root / "state/TASK_RUNS").is_dir() else []
            if not op.load_run() and task_files:
                close_sid = sid
                if not close_sid:
                    first = load(task_files[0], {}) or {}
                    close_sid = str(first.get("start_id") or "")
                doc, errors = op.run_task_close(close_sid, args.write)
            else:
                doc, errors = op.run_close(args.write, claim_only=args.claim_only,
                                           reason=str(args.reason or ""))
        if errors:
            print(json.dumps({"result": "FAIL", "error": errors[0], "errors": errors,
                              "subcommand": sub}, ensure_ascii=False, indent=2))
            return 1
        journal_event = None
        if args.write and sub in JOURNAL_EVENT_TYPES:
            journal_event, journal_error = append_journal_event(
                root, JOURNAL_EVENT_TYPES[sub],
                start_id=str(sid or _first_string(doc, ("start_id",))),
                task_id=str(args.task or ""), doc=doc,
                payload={"subcommand": sub})
            if journal_error:
                print(json.dumps({"result": "FAIL", "error": "JOURNAL_APPEND_FAILED",
                                  "detail": journal_error, "subcommand": sub},
                                 ensure_ascii=False, indent=2))
                return 1
        print(json.dumps({"result": "WRITTEN" if args.write else "PREVIEW", "subcommand": sub,
                          "journal_event": (journal_event or {}).get("event_id"),
                          "run": doc}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "chain":
        sub = str(args.run_command or args.start_id or "").lower()
        if sub in {"start", "advance", "resume", "recover", "pause", "stop"}:
            _lock, _lock_error = acquire_coordinator_lock(root)
            if _lock_error:
                print(json.dumps({"result": "FAIL", "error": _lock_error,
                                  "fix": "Another coordinator action is in progress."}, ensure_ascii=False, indent=2))
                return 1
            recover_pending_txn(root)
        if sub == "status":
            print(json.dumps(op.chain_status(), ensure_ascii=False, indent=2))
            return 0
        if sub in {"plan", "validate"}:
            _plan, errors = op.validate_chain_plan()
            print(json.dumps({"result": "PASS" if not errors else "FAIL", "errors": errors},
                             ensure_ascii=False, indent=2))
            return 0 if not errors else 1
        if sub == "pause":
            state = op.load_chain_state()
            if not state:
                print(json.dumps({"result": "FAIL", "error": "CHAIN_NOT_STARTED"}, indent=2))
                return 1
            state["status"] = "PAUSED"
            state["updated_at"] = op._now()
            if args.write:
                op.save_chain_state(state)
            print(json.dumps({"result": "WRITTEN" if args.write else "PREVIEW", "chain": state},
                             ensure_ascii=False, indent=2))
            return 0
        if sub == "stop":
            state = op.load_chain_state()
            if not state:
                print(json.dumps({"result": "FAIL", "error": "CHAIN_NOT_STARTED"}, indent=2))
                return 1
            active = op.load_run()
            if active and str(active.get("status")) == "COMMITTED":
                print(json.dumps({"result": "FAIL", "error": "CHAIN_STOP_COMMITTED_RUN",
                                  "fix": "Close the committed RUN first, or leave the chain running; a committed RUN cannot be aborted."},
                                 ensure_ascii=False, indent=2))
                return 1
            if active and str(active.get("status")) in {"ADMITTED", "FROZEN"}:
                if args.write:
                    _aborted, aerr = op.run_abort("USER_STOP", write=True)
                    if aerr:
                        print(json.dumps({"result": "FAIL", "error": aerr[0], "errors": aerr},
                                         ensure_ascii=False, indent=2))
                        return 1
                else:
                    active = dict(active, status="ABORTED", abort_reason="USER_STOP")
            state["status"] = "STOPPED"
            state["stop_reason"] = "USER_STOP"
            state["updated_at"] = op._now()
            if args.write:
                op.save_chain_state(state)
            print(json.dumps({"result": "WRITTEN" if args.write else "PREVIEW", "chain": state},
                             ensure_ascii=False, indent=2))
            return 0
        if sub == "recover":
            doc, errors = op.chain_recover(args.write)
            if errors:
                print(json.dumps({"result": "FAIL", "error": errors[0], "errors": errors},
                                 ensure_ascii=False, indent=2))
                return 1
            print(json.dumps({"result": "WRITTEN" if args.write else "PREVIEW", **doc},
                             ensure_ascii=False, indent=2))
            return 0
        if sub not in {"start", "advance", "resume"}:
            print(json.dumps({"result": "FAIL", "error": "CHAIN_SUBCOMMAND_REQUIRED",
                              "fix": "Use chain start|advance|resume|pause|stop|status|plan."},
                             ensure_ascii=False, indent=2))
            return 1
        if sub == "start":
            doc, errors = op.chain_start(args.write)
        elif sub == "advance":
            doc, errors = op.chain_advance(args.write)
        else:
            doc, errors = op.chain_resume(args.write)
        if errors:
            print(json.dumps({"result": "FAIL", "error": errors[0], "errors": errors,
                              "subcommand": sub}, ensure_ascii=False, indent=2))
            return 1
        print(json.dumps({"result": "WRITTEN" if args.write else "PREVIEW", "subcommand": sub,
                          **doc}, ensure_ascii=False, indent=2))
        return 0
    if not args.start_id:
        print(json.dumps({"result": "FAIL", "error": "start_id is required"}, ensure_ascii=False))
        return 1
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$", args.start_id):
        print(json.dumps({"result": "FAIL", "error": "BAD_START_ID", "start_id": args.start_id},
                         ensure_ascii=False, indent=2))
        return 1
    if args.force and args.write:
        print(json.dumps({"result": "FAIL", "error": "FORCE_PREVIEW_READ_ONLY",
                          "fix": "Use --force without --write for a preview, or start the current START normally."},
                         ensure_ascii=False, indent=2))
        return 1
    if args.command in {"start", "dispatch"} and not args.force:
        op.detect()
        if op.kind in {"EFFECTIVE_PLAN", "EXECUTION_LEDGER", "STATE_TASKS"} and not op.generated:
            print(json.dumps({"result": "FAIL", "error": "LEGACY_PACKAGE_NOT_EXECUTABLE",
                              "start_id": args.start_id, "package_kind": op.kind,
                              "fix": "Rebuild or migrate the package; a legacy plan is inspectable but not executable as-is."},
                             ensure_ascii=False, indent=2))
            return 1
    if args.command == "dispatch" and not args.force:
        problem = op.action_admission(args.start_id, "dispatch")
        if problem:
            error = "AUTHORIZATION_INVALID" if problem.startswith("AUTHORIZATION") else problem
            print(json.dumps({"result": "FAIL", "error": error,
                              "start_id": args.start_id,
                              "fix": "Obtain a valid grant bound to this plan/package/START and an unpaused chain."},
                             ensure_ascii=False, indent=2))
            return 1
    if args.command in {"start", "dispatch"} and not args.force:
        gate = op.legal_gate(args.start_id)
        if gate:
            print(json.dumps({"result": "FAIL", "error": gate, "start_id": args.start_id,
                              "fix": "Finish/close the current START, or use --force only for a non-executable preview."},
                             ensure_ascii=False, indent=2))
            return 1
        cog = op.cognition_gate(args.start_id)
        if cog:
            print(json.dumps({"result": "FAIL", **cog}, ensure_ascii=False, indent=2))
            return 1
        report = op.verify()
        if report.get("result") == "FAIL":
            print(json.dumps({"result": "FAIL", "error": "PACKAGE_VERIFY_FAILED",
                              "finding_counts": report.get("finding_counts"),
                              "fix": "Fix package findings before writing START context/dispatch."},
                             ensure_ascii=False, indent=2))
            return 1
    if args.command in {"start", "dispatch"} and not args.force:
        effective = load(root / "construction/effective-plan.json", {}) or {}
        legacy = op.legacy_execution_problem(effective, args.start_id)
        if legacy:
            print(json.dumps({"result": "FAIL", **legacy, "start_id": args.start_id},
                             ensure_ascii=False, indent=2))
            return 1
    if args.command == "start":
        text = op.start_context(args.start_id)
        if text is not None and args.force:
            text = "> PREVIEW ONLY: this START is not the current executable START. Do not execute it.\n\n" + text
        if text is None:
            print(json.dumps({"result": "FAIL", "findings": op.findings}, ensure_ascii=False, indent=2))
            return 1
        if args.write:
            out = root / "state/contexts" / f"{args.start_id}.md"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
            print(json.dumps({"result": "WRITTEN", "path": str(out)}, ensure_ascii=False))
        else:
            print(text)
        return 0
    if args.command == "dispatch":
        data = op.dispatch(args.start_id)
        if data is not None and args.force:
            data["preview"] = True
            data["executable"] = False
            data["warning"] = "PREVIEW ONLY: this START is not the current executable START."
        if data is None:
            print(json.dumps({"result": "FAIL", "error": f"unknown START {args.start_id}"}, ensure_ascii=False))
            return 1
        if args.write:
            out = root / "state/dispatch" / f"{args.start_id}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            packet = op.start_packet(args.start_id)
            if isinstance(packet, dict):
                packet_path = root / "state/packets" / f"{args.start_id}.json"
                packet_path.parent.mkdir(parents=True, exist_ok=True)
                packet_path.write_text(
                    json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                protocol = [
                    f"# RUN_PROTOCOL — {args.start_id}", "",
                    f"Objective: {packet['objective']}", "",
                    "## Read first", "",
                    *[f"- `{x}`" for x in packet["read_first"]], "",
                    "## Acceptance", "",
                    *[f"- `{a['gate_id']}`: `{a['command']}` — {a['oracle']}"
                      for a in packet["acceptance"]], "",
                    "## Evidence commands", "",
                    *[f"- `{x}`" for x in packet["evidence_commands"]], "",
                    "## Task execution protocol", "",
                    f"Tasks: {', '.join(packet['task_ids']) or '<none>'}", "",
                    "- `python3 -I scripts/onepack.py run task-begin --task <TASK> --write`",
                    "- `python3 -I scripts/onepack.py run task-freeze --task <TASK> --write`",
                    "- `python3 -I scripts/onepack.py evidence tdd-suite --task <TASK> --phase red|green --command <CMD> --test-file <FILE> --case-node <GATE>=<FILE>::<NODE> --write`",
                    "- `python3 -I scripts/onepack.py evidence run --task <TASK> --case <GATE> --command <CMD> --artifact <PATH> --candidate <FROZEN> --write`",
                    "- `python3 -I scripts/onepack.py run task-review --task <TASK> --role A|B --verdict PASS|REJECT --reviewer <CTX> --host-call-ref <REF> --write`",
                    "- `python3 -I scripts/onepack.py run task-precommit --task <TASK> --write`",
                    "- `python3 -I scripts/onepack.py run task-commit --task <TASK> --sha <HEAD> --write`",
                    "- `python3 -I scripts/onepack.py run task-done --task <TASK> --write`",
                    "- `python3 -I scripts/onepack.py run close --write`",
                    "",
                    "## Stop", "", packet["stop_boundary"], "",
                ]
                (root / "RUN_PROTOCOL.md").write_text(
                    "\n".join(protocol) + "\n", encoding="utf-8")
            print(json.dumps({"result": "WRITTEN", "path": str(out)}, ensure_ascii=False))
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
