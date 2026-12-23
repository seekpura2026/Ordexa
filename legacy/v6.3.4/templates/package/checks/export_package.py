#!/usr/bin/env python3
"""Export a verified one-pack with control-plane evidence.

Preconditions: `onepack verify` PASS/WARN with no P0/P1, `team_audit verify`
PASS/PASS_WITH_LIMITATIONS, a current MANIFEST and no secret-like files.
Outputs: a deterministic zip, its .sha256, EXPORT.json and a
CONTROL_MANIFEST.sha256 covering gates, receipts and domain reviews.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gspec  # noqa: E402

CONTROL_PATTERNS = (
    "EXECUTION/TEAM_AUDIT_GATE.json",
    "EXECUTION/AUDIT_PLAN.json",
    "EXECUTION/AUDIT_SCOPE_MAP.json",
    "EXECUTION/AUDIT_STATE.json",
    "EXECUTION/AUDIT_BACKLOG.json",
    "EXECUTION/AUDIT_ADJUDICATIONS.json",
    "EXECUTION/AUDIT_RECEIPTS/**/*.json",
    "EXECUTION/AUDIT_ROUNDS/**/*.json",
    "EXECUTION/GATES/SPEC.json",
    "EXECUTION/ROUND_LEDGER.json",
    "EXECUTION/ROUND_STATE.json",
    "EXECUTION/HOST_INVENTORY.json",
    "EXECUTION/SOURCE_COVERAGE.*.json",
    "EXECUTION/START_HANDOFFS.json",
    "EXECUTION/HANDOFF.json",
    "EXECUTION/RUN_STATE.json",
    "EXECUTION/REPLAY.json",
    "EXECUTION/REVIEW_CALLS/**/*.json",
    "EXECUTION/AUTOMATED_ACCEPTANCE.json",
    "EXECUTION/DOMAIN_GATE.json",
    "EXECUTION/DOMAIN_REVIEWS/**/*.json",
    "CURRENT_SPEC/domains/**/reviews/**/*.json",
    "EXECUTION/COVERAGE.json",
    "EXECUTION/COVERAGE_BINDINGS.json",
    "EXECUTION/TEST_MATRIX.json",
    "EXECUTION/TEST_OWNERSHIP.json",
    "EXECUTION/UX_GATES.json",
    "EXECUTION/SHAPE.json",
    "EXECUTION/PRD_DERIVATION.json",
    "EXECUTION/PLAN_MIGRATION.json",
    "EXECUTION/SOURCE_REGISTRY.json",
    "EXECUTION/SOURCE_INDEX/**/*.json",
    "EXECUTION/SOURCE_CONVERSIONS/**/*.json",
    "EXECUTION/INTAKE_ROUNDS/**/*.json",
    "EXECUTION/INTAKE_REVIEWS/**/*.json",
    "EXECUTION/SEMANTIC_REVIEWS/**/*.json",
    "EXECUTION/SEMANTIC_OWNERS.json",
    "EXECUTION/SEMANTIC_PROMOTIONS.json",
    "EXECUTION/SOURCE_BINDINGS.json",
    "EXECUTION/FINALIZE_STATE.json",
    "EXECUTION/FINALIZE_STEPS.json",
    "EXECUTION/RUNTIME_CONTRACT.json",
    "EXECUTION/RELEASE.json",
    "EXECUTION/REVIEW_RECEIPTS.json",
    "EXECUTION/RECEIPTS.json",
    "EXECUTION/COGNITION_CONTRACT.json",
    "EXECUTION/COGNITION_RECEIPTS.json",
    "EXECUTION/MODEL_CHECK_CONTRACT.json",
    "EXECUTION/RUNTIME_CONTRACT.json",
    "EXECUTION/DEPLOYMENT_CONTRACT.json",
    "EXECUTION/DEPLOYMENT_INVENTORY.json",
    "EXECUTION/DEPLOYMENT_REVIEWS.json",
    "EXECUTION/PROVIDER_CONTRACT.json",
    "EXECUTION/DATA_POLICY.json",
    "EXECUTION/JOURNEYS.json",
    "EXECUTION/DELIVERY_HANDOFFS.json",
    "EXECUTION/CAPABILITY_CONTRACT.json",
    "EXECUTION/CHANGE_BINDINGS.json",
    "EXECUTION/FINALIZE_STATE.json",
    "EXECUTION/UX_CONTRACT.json",
    "EXECUTION/UI_CONSTRUCTION_POLICY.json",
    "HANDOFF.json",
    "HANDOFF.md",
    "state/STATE.json",
    "EXECUTION/SOURCE_GAPS.json",
    "EXECUTION/DERIVED_REVIEWS.json",
    "EXECUTION/POLICY.json",
    "EXECUTION/OWNERSHIP.json",
    "EXECUTION/AUTHORIZATION.json",
    "EXECUTION/ACCEPTANCE.json",
    "EXECUTION/STARTS.json",
    "EXECUTION/TASKS.json",
    "EXECUTION/EVIDENCE_INDEX.json",
    "EXECUTION/CHAIN.json",
    "EXECUTION/GATES/**/*.json",
    "EXECUTION/CHAIN_RUNS/**/*.json",
    "state/packets/**/*.json",
    "RUN_PROTOCOL.md",
)
REQUIRED_CONTROL = (
    "EXECUTION/COVERAGE.json",
    "EXECUTION/TEST_OWNERSHIP.json",
    "EXECUTION/UX_GATES.json",
    "EXECUTION/SHAPE.json",
)
SECRET_NAMES = re.compile(
    r"(^|/)(\.env(\.(?!example|sample|template).*)?|secrets?|credentials?)(/|$)|\.(pem|key|p12|pfx)$", re.I)
SECRET_CONTENT = (
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"sk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?i)(password|passwd|secret|api[_-]?key|access[_-]?key)\s*[:=]\s*[\"']?[A-Za-z0-9/+=_-]{12,}"),
    re.compile(r"(?i)postgres(?:ql)?://[^\s]+:[^\s]+@"),
    re.compile(r"(?i)mongodb(?:\+srv)?://[^\s]+:[^\s]+@"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"sk_live_[A-Za-z0-9]{20,}"),
    re.compile(r"rk_live_[A-Za-z0-9]{20,}"),
    re.compile(r"npm_[A-Za-z0-9]{30,}"),
    re.compile(r"(?i)\"?aws_secret_access_key\"?\s*[:=]\s*\"?[A-Za-z0-9/+=]{20,}"),
)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path, default=None):
    """Read an optional JSON file; a missing or broken file is the default."""
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def run(root: Path, *args: str) -> tuple[int, str]:
    """Run the exporter's own trusted checker, never the package's stub copy."""
    script = Path(__file__).with_name(args[0])
    if not script.is_file():
        return 1, f"TRUSTED_SCRIPT_MISSING: {script.name}"
    proc = subprocess.run([sys.executable, "-I", str(script), *args[1:]],
                          cwd=root, text=True, capture_output=True)
    return proc.returncode, (proc.stdout or proc.stderr or "")


def json_out(text: str) -> dict:
    try:
        return json.loads(text)
    except Exception:
        return {}


def control_files(root: Path) -> list[Path]:
    out = set()
    for pattern in CONTROL_PATTERNS:
        for path in root.glob(pattern):
            if path.is_file():
                out.add(path.resolve())
    return sorted(out)


def secret_scan(root: Path) -> list[str]:
    findings = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or ".git" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        if SECRET_NAMES.search(rel):
            findings.append(f"SECRET_NAME: {rel}")
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        text = data.decode("utf-8", errors="ignore")
        if not text:
            text = data.decode("latin-1", errors="ignore")
        if data[:2] in (b"\xff\xfe", b"\xfe\xff") or data[:200].count(b"\x00") > 20:
            try:
                text += "\n" + data.decode("utf-16", errors="ignore")
            except Exception:
                pass
        hit = False
        for pattern in SECRET_CONTENT:
            if pattern.search(text):
                findings.append(f"SECRET_CONTENT: {rel}")
                hit = True
                break
        if not hit:
            for token in re.findall(r"[A-Za-z0-9+/]{40,}={0,2}", text):
                try:
                    import base64
                    decoded = base64.b64decode(token + "=" * (-len(token) % 4)).decode(
                        "utf-8", errors="ignore").lower()
                except Exception:
                    continue
                if any(word in decoded for word in ("password", "secret", "token",
                                                    "api_key", "github_pat", "ghp_",
                                                    "aws_secret", "sk-")):
                    findings.append(f"SECRET_CONTENT_BASE64: {rel}")
                    break
    return findings


def excluded(rel: str) -> bool:
    parts = rel.split("/")
    if any(part in {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"} for part in parts):
        return True
    if rel.endswith((".pyc", ".pyo", ".DS_Store")):
        return True
    return False


def package_files(root: Path) -> list[str]:
    out = []
    for path in root.rglob("*"):
        rel = path.relative_to(root).as_posix()
        if not path.is_file() or excluded(rel):
            continue
        if path.is_symlink() or rel.startswith("/") or ".." in rel.split("/") or "\\" in rel:
            continue
        out.append(rel)
    return sorted(out)


def verify_manifest(root: Path) -> list[str]:
    manifest = root / "MANIFEST.sha256"
    if not manifest.is_file():
        return ["MANIFEST_MISSING"]
    errors = []
    for line in manifest.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        expected, rel = parts[0], parts[1].strip()
        path = root / rel
        if not path.is_file() or sha(path) != expected:
            errors.append(f"MANIFEST_MISMATCH: {rel}")
    return errors


def write_control_manifest(root: Path) -> str:
    target = root / "CONTROL_MANIFEST.sha256"
    if target.is_symlink():
        raise ValueError("CONTROL_MANIFEST.sha256 is a symlink")
    rows = [(sha(path), path.relative_to(root).as_posix()) for path in control_files(root)]
    text = "\n".join(f"{value}  {rel}" for value, rel in rows) + "\n"
    (root / "CONTROL_MANIFEST.sha256").write_text(text, encoding="utf-8")
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_control_manifest(root: Path) -> list[str]:
    path = root / "CONTROL_MANIFEST.sha256"
    if not path.is_file():
        return ["CONTROL_MANIFEST_MISSING"]
    errors = []
    lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    if not lines:
        return ["CONTROL_MANIFEST_EMPTY"]
    listed = set()
    for line in lines:
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        expected, rel = parts[0], parts[1].strip()
        if rel.startswith("/") or ".." in rel.split("/") or "\\" in rel:
            errors.append(f"CONTROL_PATH_ESCAPE: {rel}")
            continue
        listed.add(rel)
        target = root / rel
        if not target.is_file() or sha(target) != expected:
            errors.append(f"CONTROL_MISMATCH: {rel}")
    for target in control_files(root):
        rel = target.relative_to(root).as_posix()
        if rel not in listed:
            errors.append(f"CONTROL_UNLISTED: {rel}")
    return errors


def write_zip(root: Path, out: Path, files: list[str]) -> None:
    tmp = out.with_suffix(out.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in files:
            info = zipfile.ZipInfo(rel, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, (root / rel).read_bytes())
    tmp.replace(out)


def verify_zip(zip_path: Path, root: Path) -> list[str]:
    errors = []
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        for rel in ("MANIFEST.sha256", "CONTROL_MANIFEST.sha256"):
            if rel not in names:
                errors.append(f"ZIP_MISSING: {rel}")
        manifest = {}
        if "MANIFEST.sha256" in names:
            for line in zf.read("MANIFEST.sha256").decode("utf-8").splitlines():
                parts = line.split(None, 1)
                if len(parts) == 2:
                    manifest[parts[1].strip()] = parts[0]
        for rel, expected in manifest.items():
            if rel not in names:
                errors.append(f"ZIP_MISSING_MANIFEST_FILE: {rel}")
                continue
            actual = hashlib.sha256(zf.read(rel)).hexdigest()
            if actual != expected:
                errors.append(f"ZIP_MANIFEST_MISMATCH: {rel}")
            root_file = root / rel
            if root_file.is_file() and sha(root_file) != actual:
                errors.append(f"ZIP_ROOT_DRIFT: {rel}")
        control = {}
        if "CONTROL_MANIFEST.sha256" in names:
            for line in zf.read("CONTROL_MANIFEST.sha256").decode("utf-8").splitlines():
                parts = line.split(None, 1)
                if len(parts) == 2:
                    control[parts[1].strip()] = parts[0]
        for rel, expected in control.items():
            if rel not in names:
                errors.append(f"ZIP_MISSING_CONTROL_FILE: {rel}")
                continue
            actual = hashlib.sha256(zf.read(rel)).hexdigest()
            if actual != expected:
                errors.append(f"ZIP_CONTROL_MISMATCH: {rel}")
            root_file = root / rel
            if root_file.is_file() and sha(root_file) != actual:
                errors.append(f"ZIP_ROOT_DRIFT: {rel}")
    return errors


def _round_number(value: str) -> int:
    match = re.fullmatch(r"R([0-9]+)", str(value or "").strip())
    return int(match.group(1)) if match else -1


def round_problem(root: Path) -> str:
    """Refuse a package whose current or latest recorded round is not passing.

    ROUND_STATE is a projection, not the ledger. On a crash between the ledger
    and state writes, or after a later failed round, reading only the first
    PASS projection would export a package whose recorded round failed.
    """
    state = {}
    state_path = root / "EXECUTION/ROUND_STATE.json"
    if state_path.is_file():
        state = load(state_path, {}) or {}
        state = state if isinstance(state, dict) else {}
    latest = {}
    ledger_path = root / "EXECUTION/ROUND_LEDGER.json"
    if ledger_path.is_file():
        ledger = load(ledger_path, {}) or {}
        rounds = [r for r in ledger.get("rounds") or [] if isinstance(r, dict)] \
            if isinstance(ledger, dict) else []
        latest = rounds[-1] if rounds else {}
    if not state and not latest:
        return ""
    state_id = str(state.get("round_id") or "")
    latest_id = str(latest.get("round_id") or "")
    state_result = str(state.get("result") or "").upper()
    latest_result = str(latest.get("result") or "").upper()
    state_no = _round_number(state_id)
    latest_no = _round_number(latest_id)
    if state and not state_result:
        return "ROUND_STATE_INVALID"
    if latest and not latest_result:
        return "ROUND_LEDGER_INVALID"
    if state and latest:
        if state_no > latest_no:
            chosen, chosen_result, chosen_id = state, state_result, state_id
        elif latest_no > state_no:
            chosen, chosen_result, chosen_id = latest, latest_result, latest_id
        else:
            if state_result != latest_result:
                return f"ROUND_STATE_INCONSISTENT: state={state_result} ledger={latest_result}"
            chosen, chosen_result, chosen_id = state, state_result, state_id
    elif state:
        chosen, chosen_result, chosen_id = state, state_result, state_id
    else:
        chosen, chosen_result, chosen_id = latest, latest_result, latest_id
    if chosen_result == "FAIL":
        return f"ROUND_NOT_PASSED: {chosen_id or 'latest round'} is FAIL"
    plan = load(root / "construction/effective-plan.json", {}) or {}
    plan_digest = str(plan.get("plan_digest") or "")
    if not plan_digest:
        plan = load(root / "ONEPACK_PLAN.json", {}) or {}
        plan_digest = str(plan.get("plan_digest") or "")
    final_round = bool(latest) and (
        chosen is latest or (state_no >= 0 and state_no == latest_no)
        or (not state and chosen is latest))
    if final_round and plan_digest:
        epoch = latest.get("epoch") if isinstance(latest.get("epoch"), dict) else {}
        bound = str(epoch.get("plan_digest") or "")
        if bound and bound != plan_digest:
            return f"ROUND_EPOCH_STALE: round={bound} plan={plan_digest}"
    return ""


def result_policy(onepack: dict, allow_warn: bool) -> str:
    """Return the export result error, or '' when the result is allowed."""
    counts = onepack.get("finding_counts") or {}
    if (onepack.get("result") not in {"PASS", "WARN"}
            or int(counts.get("P0", 0) or 0) or int(counts.get("P1", 0) or 0)):
        return (f"ONEPACK_NOT_EXPORTABLE: result={onepack.get('result')!r} "
                f"P0={counts.get('P0')} P1={counts.get('P1')}")
    if onepack.get("result") == "WARN" and not allow_warn:
        return "ONEPACK_WARN_REQUIRES_ALLOW_WARN: export accepts WARN only with --allow-warn"
    return ""


def export(root: Path, out: Path, allow_warn: bool) -> int:
    errors = []
    self_path = Path(__file__).resolve()
    if root in self_path.parents:
        contract = load(root / "EXECUTION/RUNTIME_CONTRACT.json", {}) or {}
        files = contract.get("files") if isinstance(contract, dict) and isinstance(
            contract.get("files"), dict) else {}
        for name in ("onepack.py", "team_audit.py", "build_manifest.py", "a11y_scan.py"):
            expected = str(files.get(name) or "")
            sibling = self_path.with_name(name)
            actual = "sha256:" + sha(sibling) if sibling.is_file() else ""
            if expected and actual and actual != expected:
                errors.append(f"PACKAGE_CHECKER_TAMPERED: {name}")
    if errors:
        print(json.dumps({"result": "REFUSED", "errors": errors[:20]}, ensure_ascii=False, indent=2))
        return 1
    gspec_problem = gspec.legal_problem(root)
    if gspec_problem:
        errors.append(f"GSPEC_NOT_PASS: {gspec_problem}")
    round_error = round_problem(root)
    if round_error:
        errors.append(round_error)
    for rel in REQUIRED_CONTROL:
        if not (root / rel).is_file():
            errors.append(f"CONTROL_ARTIFACT_MISSING: {rel}")
    code, text = run(root, "onepack.py", "verify", "--root", ".")
    onepack = json_out(text)
    policy_error = result_policy(onepack, allow_warn)
    if policy_error:
        errors.append(policy_error)
    code, text = run(root, "team_audit.py", "verify", "--root", ".")
    audit = json_out(text)
    if audit.get("result") not in {"PASS", "PASS_WITH_LIMITATIONS"}:
        errors.append(f"AUDIT_NOT_PASSED: {audit.get('result')!r}")
    code, text = run(root, "build_manifest.py", "--root", ".", "--check")
    if code != 0:
        errors.append("MANIFEST_NOT_CURRENT")
    errors.extend(verify_manifest(root))
    errors.extend(secret_scan(root))
    try:
        gate = json.loads((root / "EXECUTION/TEAM_AUDIT_GATE.json").read_text(
            encoding="utf-8")) if (root / "EXECUTION/TEAM_AUDIT_GATE.json").is_file() else {}
    except Exception:
        gate = {}
    if gate.get("result") not in {"PASS", "PASS_WITH_LIMITATIONS"}:
        errors.append(f"TEAM_AUDIT_GATE_NOT_PASS: {gate.get('result')!r}")
    if audit.get("release_blocked") is True or gate.get("release_blocked") is True:
        errors.append("RELEASE_BLOCKED: audit has unresolved security/release P2 blockers")
    if errors:
        print(json.dumps({"result": "REFUSED", "errors": errors[:20]}, ensure_ascii=False, indent=2))
        return 1
    control_digest = write_control_manifest(root)
    errors.extend(check_control_manifest(root))
    if errors:
        print(json.dumps({"result": "REFUSED", "errors": errors[:20]}, ensure_ascii=False, indent=2))
        return 1
    symlinks = [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_symlink()]
    if symlinks:
        errors.append(f"SYMLINK_IN_PACKAGE: {symlinks[:8]}")
        print(json.dumps({"result": "REFUSED", "errors": errors[:20]}, ensure_ascii=False, indent=2))
        return 1
    files = package_files(root)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_zip(root, out, files)
    zip_hash = sha(out)
    errors = verify_zip(out, root)
    if package_files(root) != files:
        errors.append("EXPORT_FILE_SET_CHANGED: package changed during export")
    errors.extend(secret_scan(root))
    if errors:
        out.unlink(missing_ok=True)
        print(json.dumps({"result": "REFUSED", "errors": errors[:20]}, ensure_ascii=False, indent=2))
        return 1
    digest_path = out.with_suffix(out.suffix + ".sha256")
    digest_path.write_text(f"{zip_hash}  {out.name}\n", encoding="utf-8")
    try:
        plan = json.loads((root / "construction/effective-plan.json").read_text(
            encoding="utf-8")) if (root / "construction/effective-plan.json").is_file() else {}
    except Exception:
        plan = {}
    export_doc = {
        "schema_version": "1.0", "result": "EXPORTED",
        "package": plan.get("package"),
        "plan_digest": plan.get("plan_digest"),
        "plan_semantic_digest": (json.loads((root / "EXECUTION/AUDIT_PLAN.json").read_text(encoding="utf-8"))
                                 .get("plan_semantic_digest")
                                 if (root / "EXECUTION/AUDIT_PLAN.json").is_file() else None),
        "gate_result": audit.get("result") or gate.get("result"),
        "zip": out.name, "zip_sha256": "sha256:" + zip_hash,
        "sha256_file": digest_path.name,
        "control_manifest_sha256": control_digest,
        "files": len(files),
        "secret_scan": "PASS",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "limitations": ["Export proves package/control-plane integrity; it does not prove product execution."],
    }
    export_path = out.with_suffix(out.suffix + ".EXPORT.json")
    export_path.write_text(json.dumps(export_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(export_doc, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--out", help="output zip path (default: <package-name>.zip)")
    ap.add_argument("--allow-warn", action="store_true")
    ap.add_argument("--check-control", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if args.check_control:
        errors = check_control_manifest(root)
        print(json.dumps({"result": "PASS" if not errors else "FAIL", "errors": errors[:20]},
                         ensure_ascii=False, indent=2))
        return 0 if not errors else 1
    out = Path(args.out) if args.out else root.with_name(root.name + ".zip")
    return export(root, out, args.allow_warn)


if __name__ == "__main__":
    raise SystemExit(main())
