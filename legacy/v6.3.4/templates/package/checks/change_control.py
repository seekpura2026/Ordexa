#!/usr/bin/env python3
"""Validate the execution-layer change-control ledger.

This is a static, execution-layer check. It validates the legal change paths
for test revisions, tooling adoption, design revisions, as-built design
conformance and control-plane extensions. It does not run product tests and
cannot close a Task/START/Release.

Usage:
  python3 -I checks/change_control.py validate --root .
  python3 -I checks/change_control.py --self-test
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

LEDGER = "EXECUTION/CHANGE_CONTROL.json"
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{2,79}$")
SHA_RE = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40,64}$")

REVIEW_MODES = {"INDEPENDENT_AGENT", "HUMAN", "SELF_REVIEW"}
TEST_STATUS = {"PROPOSED", "APPROVED", "APPLIED", "REJECTED"}
TOOL_STATUS = {"REGISTERED", "INSTALLED", "ADOPTED", "VERIFIED"}
TOOL_KINDS = {"TEST_RUNNER", "BROWSER", "A11Y", "NATIVE", "BUILD", "SCANNER"}
TOOL_SOURCES = {"npm", "pip", "system", "binary"}
TOOL_SCOPES = {"PACKAGE", "TASK", "START", "RELEASE"}
DESIGN_SCOPES = {"PAGE", "SURFACE", "ZONE", "COMPOSITE"}
ZONE_STATUS = {"IMPLEMENTED", "MAPPED_EQUIVALENT", "DEFERRED", "GAP"}
EXTENSION_KINDS = {"COMMAND", "CHECK", "LEDGER", "APPLY_PATH"}
RIGOR_PROFILES = {"DEMO", "DELIVERY", "REGULATED"}
PLACEHOLDERS = {"", "TBD", "TODO", "REPLACE", "REPLACE_ME", "PENDING", "<reviewer>"}


def finding(code: str, path: str, message: str, fix: str) -> dict:
    return {"code": code, "severity": "P1", "path": path, "message": message, "fix": fix}


def nonempty(value) -> bool:
    return isinstance(value, str) and value.strip() not in PLACEHOLDERS


def sha_ok(value) -> bool:
    return isinstance(value, str) and bool(SHA_RE.fullmatch(value))


def list_of_strings(value) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) and x.strip() for x in value)


def safe_path(root: Path, rel: str, *, must_exist: bool = False) -> Path | None:
    if not nonempty(rel) or rel.startswith(("/", "\\")) or ".." in Path(rel).parts:
        return None
    p = root / rel
    try:
        if p.is_symlink():
            return None
        resolved = p.resolve()
        if not resolved.is_relative_to(root.resolve()):
            return None
    except OSError:
        return None
    if must_exist and not p.is_file():
        return None
    return p


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def review_problems(review, path: str, findings: list[dict], *, required: bool,
                    profile: str) -> None:
    if not required:
        return
    if not isinstance(review, dict):
        findings.append(finding("CHANGE_REVIEW_MISSING", path, "missing review object",
                                "Add decision/review_mode/reviewer/finding."))
        return
    if review.get("decision") != "APPROVE":
        findings.append(finding("CHANGE_REVIEW_NOT_APPROVED", path, "review decision is not APPROVE",
                                "Record the actual review decision; do not self-approve silently."))
    mode = review.get("review_mode")
    if mode not in REVIEW_MODES:
        findings.append(finding("CHANGE_REVIEW_MODE_INVALID", path, f"invalid review_mode {mode!r}",
                                "Use INDEPENDENT_AGENT, HUMAN or SELF_REVIEW."))
    elif mode == "SELF_REVIEW" and profile != "DEMO":
        findings.append(finding("CHANGE_REVIEW_NOT_INDEPENDENT", path,
                                "SELF_REVIEW is only allowed for DEMO rigor",
                                "Use an independent agent/human review for DELIVERY/REGULATED."))
    reviewer = review.get("reviewer")
    if not nonempty(reviewer) or str(reviewer).upper() in {"USER", "HUMAN", "OWNER", "CUSTOMER", "SYSTEM"}:
        findings.append(finding("CHANGE_REVIEWER_INVALID", path, "reviewer is a placeholder or role, not an identity",
                                "Record a real reviewer identity."))
    if not nonempty(review.get("finding")):
        findings.append(finding("CHANGE_REVIEW_FINDING_MISSING", path, "review finding is empty",
                                "Record the substantive finding, not a blank approval."))


def validate_rigor(profile, findings: list[dict]) -> str:
    path = "rigor_profile"
    if not isinstance(profile, dict):
        findings.append(finding("RIGOR_PROFILE_MISSING", path, "missing rigor_profile object",
                                "Declare DEMO, DELIVERY or REGULATED with a rationale."))
        return "DELIVERY"
    name = profile.get("profile")
    if name not in RIGOR_PROFILES:
        findings.append(finding("RIGOR_PROFILE_INVALID", path, f"invalid profile {name!r}",
                                "Use DEMO, DELIVERY or REGULATED."))
        name = "DELIVERY"
    if not nonempty(profile.get("rationale")):
        findings.append(finding("RIGOR_RATIONALE_MISSING", path, "missing rationale",
                                "State why this rigor profile applies."))
    if name == "DEMO" and str(profile.get("claim_scope", "")).upper() in {"DELIVERED", "RELEASE", "PRODUCTION"}:
        findings.append(finding("RIGOR_DEMO_CLAIMS_DELIVERY", path,
                                "DEMO profile cannot claim delivered/release/production",
                                "Use DELIVERY or REGULATED, or remove the delivery claim."))
    for key in ("baseline_batching", "design_observation_batching", "review_batching"):
        value = profile.get(key)
        if value is None:
            continue
        if not isinstance(value, dict) or not isinstance(value.get("allowed"), bool):
            findings.append(finding("RIGOR_BATCHING_INVALID", f"{path}.{key}",
                                    "batching entry must be an object with allowed=true|false",
                                    "Declare the batching rule explicitly."))
            continue
        if name != "DEMO" and value.get("allowed") is True:
            if key == "baseline_batching" and value.get("requires_independent_review") is not True:
                findings.append(finding("RIGOR_BASELINE_REVIEW_MISSING", f"{path}.{key}",
                                        "batch baseline must require independent review",
                                        "Set requires_independent_review=true."))
            if key == "design_observation_batching":
                if value.get("requires_zone_subset") is not True or value.get("requires_action_mapping") is not True:
                    findings.append(finding("RIGOR_DESIGN_BATCHING_WEAK", f"{path}.{key}",
                                            "design observation reuse needs zone-subset and action mapping",
                                            "Set requires_zone_subset/requires_action_mapping=true."))
                if value.get("forbid_reuse_across_roles_states_viewports") is not True:
                    findings.append(finding("RIGOR_DESIGN_BATCHING_REUSE", f"{path}.{key}",
                                            "cross-role/state/viewport screenshot reuse must be forbidden",
                                            "Set forbid_reuse_across_roles_states_viewports=true."))
    return name


def validate_test_revisions(root: Path, rows, profile: str, findings: list[dict]) -> None:
    path = "test_revisions"
    if not isinstance(rows, list):
        findings.append(finding("TEST_REVISIONS_NOT_LIST", path, "test_revisions must be a list",
                                "Use [] when there is no revision."))
        return
    ids = set()
    by_test: dict[str, list[dict]] = {}
    for i, row in enumerate(rows):
        p = f"{path}[{i}]"
        if not isinstance(row, dict):
            findings.append(finding("TEST_REVISION_NOT_OBJECT", p, "row must be an object",
                                    "Use one object per revision."))
            continue
        rid = row.get("id")
        if not isinstance(rid, str) or not ID_RE.fullmatch(rid):
            findings.append(finding("TEST_REVISION_ID_INVALID", p, f"invalid id {rid!r}",
                                    "Use a stable ID such as TR-001."))
        elif rid in ids:
            findings.append(finding("TEST_REVISION_ID_DUPLICATE", p, f"duplicate id {rid}",
                                    "Keep revision IDs unique."))
        ids.add(rid)
        test_path = row.get("test_path")
        if not isinstance(test_path, str) or not test_path.startswith("tests/"):
            findings.append(finding("TEST_REVISION_PATH_INVALID", p, "test_path must be under tests/",
                                    "Point at the canonical tracked test file."))
            continue
        if not safe_path(root, test_path, must_exist=True):
            findings.append(finding("TEST_REVISION_FILE_UNSAFE", p, f"test file missing/unsafe: {test_path}",
                                    "Use a tracked file inside the package, not a symlink."))
        nodes = row.get("test_nodes")
        if not list_of_strings(nodes) or not nodes:
            findings.append(finding("TEST_REVISION_NODES_MISSING", p, "test_nodes must be a non-empty string list",
                                    "Name every affected selector."))
        else:
            for node in nodes:
                if "::" not in node or node.split("::", 1)[0] != test_path:
                    findings.append(finding("TEST_REVISION_NODE_MISMATCH", p, f"node does not belong to {test_path}: {node}",
                                            "Use file::case selectors from that file."))
        base, new = row.get("base_sha256"), row.get("new_sha256")
        if not sha_ok(base) or not sha_ok(new):
            findings.append(finding("TEST_REVISION_SHA_INVALID", p, "base/new sha256 must be 64-hex",
                                    "Hash the exact before/after test bytes."))
        elif base == new:
            findings.append(finding("TEST_REVISION_NO_CHANGE", p, "base and new hashes are identical",
                                    "A revision must change the test bytes."))
        if not nonempty(row.get("reason")):
            findings.append(finding("TEST_REVISION_REASON_MISSING", p, "missing reason",
                                    "State the spec/design change that requires the revision."))
        if not nonempty(row.get("semantic_change")):
            findings.append(finding("TEST_REVISION_SEMANTIC_MISSING", p, "missing semantic_change",
                                    "Describe the assertion-level change, not only the diff."))
        preserved = row.get("preserved_assertions")
        if not list_of_strings(preserved):
            findings.append(finding("TEST_REVISION_PRESERVED_INVALID", p, "preserved_assertions must be a string list",
                                    "Use [] only for a fully replaced test with replacement evidence."))
        replacement = row.get("replacement_evidence")
        if list_of_strings(preserved) and not preserved and not (list_of_strings(replacement) and replacement):
            findings.append(finding("TEST_REVISION_PRESERVED_EMPTY", p,
                                    "empty preserved_assertions needs replacement_evidence",
                                    "A full replacement must bind the new assertions/acceptance/run."))
        removed = row.get("removed_assertions", [])
        if not list_of_strings(removed):
            findings.append(finding("TEST_REVISION_REMOVED_INVALID", p, "removed_assertions must be a string list",
                                    "Use [] when nothing is removed."))
        elif removed:
            if not list_of_strings(replacement) or not replacement:
                findings.append(finding("TEST_REVISION_REPLACEMENT_MISSING", p,
                                        "removed assertions need replacement evidence",
                                        "Bind each removal to a new assertion/acceptance/run."))
        status = row.get("status")
        if status not in TEST_STATUS:
            findings.append(finding("TEST_REVISION_STATUS_INVALID", p, f"invalid status {status!r}",
                                    "Use PROPOSED, APPROVED, APPLIED or REJECTED."))
        if status in {"APPROVED", "APPLIED"}:
            review_problems(row.get("review"), p, findings, required=True, profile=profile)
            evidence = row.get("evidence_refs")
            if not list_of_strings(evidence) or not evidence:
                findings.append(finding("TEST_REVISION_EVIDENCE_MISSING", p, "approved/applied revision needs evidence_refs",
                                        "Attach the real test run/JUnit/claim evidence."))
        if status == "APPLIED" and safe_path(root, test_path, must_exist=True):
            actual = file_sha(root / test_path)
            if not sha_ok(new) or actual != str(new).removeprefix("sha256:"):
                findings.append(finding("TEST_REVISION_HASH_MISMATCH", p,
                                        "applied revision does not match current test bytes",
                                        "Recompute the hash or re-apply the reviewed revision."))
        by_test.setdefault(test_path, []).append(row)
    for test_path, chain in by_test.items():
        applied = [r for r in chain if r.get("status") in {"APPROVED", "APPLIED"}]
        for prev, cur in zip(applied, applied[1:]):
            if prev.get("new_sha256") != cur.get("base_sha256"):
                findings.append(finding("TEST_REVISION_CHAIN_BROKEN", f"{path}:{test_path}",
                                        "revision chain base does not match the previous new hash",
                                        "Order revisions and keep base→new hashes linked."))


def validate_tooling(rows, profile: str, findings: list[dict]) -> None:
    path = "tooling_register"
    if not isinstance(rows, list):
        findings.append(finding("TOOLING_NOT_LIST", path, "tooling_register must be a list",
                                "Use [] when no tool is registered."))
        return
    ids = set()
    for i, row in enumerate(rows):
        p = f"{path}[{i}]"
        if not isinstance(row, dict):
            findings.append(finding("TOOLING_NOT_OBJECT", p, "row must be an object", "Use one object per tool."))
            continue
        tid = row.get("tool_id")
        if not isinstance(tid, str) or not ID_RE.fullmatch(tid):
            findings.append(finding("TOOLING_ID_INVALID", p, f"invalid tool_id {tid!r}", "Use a stable kebab/snake ID."))
        elif tid in ids:
            findings.append(finding("TOOLING_ID_DUPLICATE", p, f"duplicate tool_id {tid}", "Keep tool IDs unique."))
        ids.add(tid)
        if row.get("kind") not in TOOL_KINDS:
            findings.append(finding("TOOLING_KIND_INVALID", p, f"invalid kind {row.get('kind')!r}", "Use a declared tool kind."))
        version = row.get("version")
        if not nonempty(version) or str(version).lower() in {"latest", "*", "head"}:
            findings.append(finding("TOOLING_VERSION_UNPINNED", p, "tool version must be pinned",
                                    "Record the exact version; no latest/*."))
        if row.get("source") not in TOOL_SOURCES:
            findings.append(finding("TOOLING_SOURCE_INVALID", p, f"invalid source {row.get('source')!r}",
                                    "Use npm, pip, system or binary."))
        if row.get("scope") not in TOOL_SCOPES:
            findings.append(finding("TOOLING_SCOPE_INVALID", p, f"invalid scope {row.get('scope')!r}",
                                    "Use PACKAGE, TASK, START or RELEASE."))
        if not nonempty(row.get("owner_task")):
            findings.append(finding("TOOLING_OWNER_MISSING", p, "missing owner_task", "Name the Task that owns adoption."))
        install = row.get("install_evidence", [])
        verification = row.get("verification_evidence", [])
        if not list_of_strings(install):
            findings.append(finding("TOOLING_INSTALL_EVIDENCE_INVALID", p, "install_evidence must be a string list",
                                    "Use [] until installed."))
        if not list_of_strings(verification):
            findings.append(finding("TOOLING_VERIFY_EVIDENCE_INVALID", p, "verification_evidence must be a string list",
                                    "Use [] until verified."))
        status = row.get("adoption_status")
        if status not in TOOL_STATUS:
            findings.append(finding("TOOLING_STATUS_INVALID", p, f"invalid adoption_status {status!r}",
                                    "Use REGISTERED, INSTALLED, ADOPTED or VERIFIED."))
            continue
        if status in {"INSTALLED", "ADOPTED", "VERIFIED"} and not install:
            findings.append(finding("TOOLING_INSTALL_EVIDENCE_MISSING", p, f"{status} needs install_evidence",
                                    "Attach lockfile/version/probe evidence."))
        if status in {"ADOPTED", "VERIFIED"} and not verification:
            findings.append(finding("TOOLING_VERIFY_EVIDENCE_MISSING", p, f"{status} needs verification_evidence",
                                    "Attach a real run receipt, not a declaration."))
        if status == "VERIFIED" and not nonempty(row.get("rollback")):
            findings.append(finding("TOOLING_ROLLBACK_MISSING", p, "VERIFIED needs rollback",
                                    "State how to revert the tool/lockfile."))
        if status in {"ADOPTED", "VERIFIED"}:
            review_problems(row.get("review"), p, findings, required=True, profile=profile)
        if not list_of_strings(row.get("limitations", [])):
            findings.append(finding("TOOLING_LIMITATIONS_INVALID", p, "limitations must be a string list",
                                    "Use [] or state the real limitation."))


def validate_design_revisions(root: Path, rows, profile: str, findings: list[dict]) -> None:
    path = "design_revisions"
    if not isinstance(rows, list):
        findings.append(finding("DESIGN_REVISIONS_NOT_LIST", path, "design_revisions must be a list",
                                "Use [] when there is no revision."))
        return
    ids = set()
    for i, row in enumerate(rows):
        p = f"{path}[{i}]"
        if not isinstance(row, dict):
            findings.append(finding("DESIGN_REVISION_NOT_OBJECT", p, "row must be an object", "Use one object per revision."))
            continue
        rid = row.get("id")
        if not isinstance(rid, str) or not ID_RE.fullmatch(rid):
            findings.append(finding("DESIGN_REVISION_ID_INVALID", p, f"invalid id {rid!r}", "Use a stable ID such as DR-001."))
        elif rid in ids:
            findings.append(finding("DESIGN_REVISION_ID_DUPLICATE", p, f"duplicate id {rid}", "Keep revision IDs unique."))
        ids.add(rid)
        base, new = row.get("base_design_revision"), row.get("new_design_revision")
        if not sha_ok(base) or not sha_ok(new):
            findings.append(finding("DESIGN_REVISION_SHA_INVALID", p, "base/new design revision must be 64-hex",
                                    "Use the design revision produced by the design source."))
        elif base == new:
            findings.append(finding("DESIGN_REVISION_NO_CHANGE", p, "base and new revision are identical",
                                    "A revision must change the design revision."))
        if row.get("scope") not in DESIGN_SCOPES:
            findings.append(finding("DESIGN_REVISION_SCOPE_INVALID", p, f"invalid scope {row.get('scope')!r}",
                                    "Use PAGE, SURFACE, ZONE or COMPOSITE."))
        page_ids = row.get("page_ids")
        if not list_of_strings(page_ids) or not page_ids:
            findings.append(finding("DESIGN_REVISION_PAGES_MISSING", p, "page_ids must be a non-empty string list",
                                    "Name every affected page."))
        changes = row.get("zone_changes")
        if not isinstance(changes, list) or not changes:
            findings.append(finding("DESIGN_REVISION_ZONES_MISSING", p, "zone_changes must be a non-empty list",
                                    "Record before/after zones for each page."))
        else:
            for j, change in enumerate(changes):
                cp = f"{p}.zone_changes[{j}]"
                if not isinstance(change, dict):
                    findings.append(finding("DESIGN_ZONE_CHANGE_NOT_OBJECT", cp, "zone change must be an object",
                                            "Use page_id/before/after/reason."))
                    continue
                if change.get("page_id") not in page_ids:
                    findings.append(finding("DESIGN_ZONE_PAGE_UNKNOWN", cp, "zone change page is not in page_ids",
                                            "Add the page or fix the change."))
                before, after = change.get("before"), change.get("after")
                if not list_of_strings(before) or not list_of_strings(after):
                    findings.append(finding("DESIGN_ZONE_LIST_INVALID", cp, "before/after must be string lists",
                                            "Record the exact zone names."))
                if not nonempty(change.get("reason")):
                    findings.append(finding("DESIGN_ZONE_REASON_MISSING", cp, "zone change needs a reason",
                                            "State why the zone is added/changed/removed."))
                if list_of_strings(before) and list_of_strings(after):
                    removed = [z for z in before if z not in after]
                    if removed and not nonempty(change.get("removal_reason")):
                        findings.append(finding("DESIGN_ZONE_REMOVAL_UNREVIEWED", cp,
                                                f"zones removed without removal_reason: {removed}",
                                                "Give each removal a reviewed reason and affected acceptance."))
        if row.get("scope") == "COMPOSITE":
            composite = row.get("composite_pages")
            if not isinstance(composite, list) or not composite:
                findings.append(finding("DESIGN_COMPOSITE_MISSING", p, "COMPOSITE needs composite_pages",
                                        "Map child pages and their zones."))
            else:
                for j, comp in enumerate(composite):
                    cp = f"{p}.composite_pages[{j}]"
                    if not isinstance(comp, dict) or not nonempty(comp.get("page_id")):
                        findings.append(finding("DESIGN_COMPOSITE_INVALID", cp, "composite page needs page_id",
                                                "Name the composite page."))
                        continue
                    children = comp.get("children")
                    mapping = comp.get("mapping")
                    if not list_of_strings(children) or not children:
                        findings.append(finding("DESIGN_COMPOSITE_CHILDREN_MISSING", cp, "children must be a non-empty list",
                                                "Name the child pages."))
                    if not isinstance(mapping, dict) or set(mapping) != set(children or []):
                        findings.append(finding("DESIGN_COMPOSITE_MAPPING_MISMATCH", cp,
                                                "mapping keys must equal children",
                                                "Map every child page to its zones."))
        affected = row.get("affected_requirements")
        if not list_of_strings(affected) or not affected:
            findings.append(finding("DESIGN_REVISION_AFFECTED_MISSING", p,
                                    "affected_requirements must be a non-empty list",
                                    "Name the PAGE/ACTION claims to re-run."))
        apply_path = row.get("apply_path")
        if not list_of_strings(apply_path) or not apply_path:
            findings.append(finding("DESIGN_REVISION_APPLY_MISSING", p, "apply_path must be a non-empty list",
                                    "Provide the command that applies the revision."))
        elif safe_path(root, apply_path[0]) is None:
            findings.append(finding("DESIGN_REVISION_APPLY_UNSAFE", p, "apply_path first entry must be a relative script",
                                    "Use a package-relative script path."))
        elif row.get("status") in {"APPROVED", "APPLIED"} and safe_path(root, apply_path[0], must_exist=True) is None:
            findings.append(finding("DESIGN_REVISION_APPLY_MISSING_FILE", p, "apply script does not exist",
                                    "Add the reviewed apply script or fix the path."))
        status = row.get("status")
        if status not in TEST_STATUS:
            findings.append(finding("DESIGN_REVISION_STATUS_INVALID", p, f"invalid status {status!r}",
                                    "Use PROPOSED, APPROVED, APPLIED or REJECTED."))
        if status in {"APPROVED", "APPLIED"}:
            review_problems(row.get("review"), p, findings, required=True, profile=profile)
            evidence = row.get("evidence_refs")
            if not list_of_strings(evidence) or not evidence:
                findings.append(finding("DESIGN_REVISION_EVIDENCE_MISSING", p, "approved/applied revision needs evidence_refs",
                                        "Attach design source/review/preview evidence."))


def validate_design_conformance(rows, profile: str, findings: list[dict]) -> None:
    path = "design_conformance"
    if not isinstance(rows, list):
        findings.append(finding("DESIGN_CONFORMANCE_NOT_LIST", path, "design_conformance must be a list",
                                "Use [] when no UI page exists."))
        return
    page_ids = set()
    for i, row in enumerate(rows):
        p = f"{path}[{i}]"
        if not isinstance(row, dict):
            findings.append(finding("DESIGN_CONFORMANCE_NOT_OBJECT", p, "row must be an object", "Use one object per page."))
            continue
        pid = row.get("page_id")
        if not nonempty(pid):
            findings.append(finding("DESIGN_CONFORMANCE_PAGE_MISSING", p, "missing page_id", "Name the page."))
        elif pid in page_ids:
            findings.append(finding("DESIGN_CONFORMANCE_PAGE_DUPLICATE", p, f"duplicate page_id {pid}",
                                    "Keep page rows unique."))
        page_ids.add(pid)
        if not nonempty(row.get("surface")):
            findings.append(finding("DESIGN_CONFORMANCE_SURFACE_MISSING", p, "missing surface",
                                    "Name the physical surface."))
        if not sha_ok(row.get("design_revision")):
            findings.append(finding("DESIGN_CONFORMANCE_REVISION_INVALID", p, "design_revision must be 64-hex",
                                    "Use the approved design revision."))
        zones = row.get("zones")
        if not isinstance(zones, list) or not zones:
            findings.append(finding("DESIGN_CONFORMANCE_ZONES_MISSING", p, "zones must be a non-empty list",
                                    "Record every required zone."))
            continue
        seen = set()
        gap = False
        for j, zone in enumerate(zones):
            zp = f"{p}.zones[{j}]"
            if not isinstance(zone, dict):
                findings.append(finding("DESIGN_ZONE_NOT_OBJECT", zp, "zone must be an object",
                                        "Use zone/status/as_built_ref/evidence_refs."))
                continue
            name = zone.get("zone")
            if not nonempty(name):
                findings.append(finding("DESIGN_ZONE_NAME_MISSING", zp, "missing zone name", "Name the required zone."))
            elif name in seen:
                findings.append(finding("DESIGN_ZONE_DUPLICATE", zp, f"duplicate zone {name}", "Keep zones unique per page."))
            seen.add(name)
            status = zone.get("status")
            if status not in ZONE_STATUS:
                findings.append(finding("DESIGN_ZONE_STATUS_INVALID", zp, f"invalid status {status!r}",
                                        "Use IMPLEMENTED, MAPPED_EQUIVALENT, DEFERRED or GAP."))
                continue
            if status in {"IMPLEMENTED", "MAPPED_EQUIVALENT"}:
                if not nonempty(zone.get("as_built_ref")):
                    findings.append(finding("DESIGN_ZONE_AS_BUILT_MISSING", zp, f"{status} needs as_built_ref",
                                            "Record the real locator/component/file."))
                evidence = zone.get("evidence_refs")
                if not list_of_strings(evidence) or not evidence:
                    findings.append(finding("DESIGN_ZONE_EVIDENCE_MISSING", zp, f"{status} needs evidence_refs",
                                            "Attach a real observation/run."))
            if status == "MAPPED_EQUIVALENT" and not nonempty(zone.get("mapping_reason")):
                findings.append(finding("DESIGN_ZONE_MAPPING_REASON_MISSING", zp,
                                        "MAPPED_EQUIVALENT needs mapping_reason",
                                        "Explain the equivalent page/component and return path."))
            if status == "DEFERRED":
                if not nonempty(zone.get("owner_task")) or not nonempty(zone.get("acceptance_ref")):
                    findings.append(finding("DESIGN_ZONE_DEFERRED_TARGET_MISSING", zp,
                                            "DEFERRED needs owner_task and acceptance_ref",
                                            "Point at a real later Task/START acceptance."))
            if status == "GAP":
                gap = True
                if not nonempty(zone.get("decision_ref")) or not nonempty(zone.get("owner_task")):
                    findings.append(finding("DESIGN_ZONE_GAP_DECISION_MISSING", zp,
                                            "GAP needs decision_ref and owner_task",
                                            "Record the business decision; the builder cannot self-waive."))
            if status in {"DEFERRED", "GAP"} and not nonempty(zone.get("reason")):
                findings.append(finding("DESIGN_ZONE_REASON_MISSING", zp, f"{status} needs a reason",
                                        "State why the zone is deferred/gapped."))
        if row.get("composite") is True:
            if not list_of_strings(row.get("children")) or not row.get("children"):
                findings.append(finding("DESIGN_CONFORMANCE_CHILDREN_MISSING", p,
                                        "composite page needs children",
                                        "List the child pages."))
        review_problems(row.get("review"), p, findings, required=True, profile=profile)
        if gap:
            # A page with GAP is not conformant; the review must explicitly acknowledge it.
            review = row.get("review") if isinstance(row.get("review"), dict) else {}
            if not nonempty(review.get("gap_acknowledgement")):
                findings.append(finding("DESIGN_GAP_NOT_ACKNOWLEDGED", p,
                                        "page has GAP zones but review lacks gap_acknowledgement",
                                        "Record the approved gap and its delivery impact."))


def validate_repair_scopes(rows, profile: str, findings: list[dict]) -> None:
    path = "repair_scopes"
    if not isinstance(rows, list):
        findings.append(finding("REPAIR_SCOPES_NOT_LIST", path, "repair_scopes must be a list",
                                "Use [] when no repair/reopen scope is needed."))
        return
    ids = set()
    for i, row in enumerate(rows):
        p = f"{path}[{i}]"
        if not isinstance(row, dict):
            findings.append(finding("REPAIR_SCOPE_NOT_OBJECT", p, "repair scope must be an object",
                                    "Use id/reason/base_commit/tasks/preserve_history."))
            continue
        rid = row.get("id")
        if not isinstance(rid, str) or not ID_RE.fullmatch(rid):
            findings.append(finding("REPAIR_SCOPE_ID_INVALID", p, f"invalid id {rid!r}",
                                    "Use a stable ID such as RS-001."))
        elif rid in ids:
            findings.append(finding("REPAIR_SCOPE_ID_DUPLICATE", p, f"duplicate id {rid}",
                                    "Keep repair scope IDs unique."))
        ids.add(rid)
        if not nonempty(row.get("reason")):
            findings.append(finding("REPAIR_SCOPE_REASON_MISSING", p, "missing reason",
                                    "State the audited defect and why the scope is reopened."))
        if not isinstance(row.get("base_commit"), str) or not COMMIT_RE.fullmatch(row.get("base_commit", "")):
            findings.append(finding("REPAIR_SCOPE_COMMIT_INVALID", p, "base_commit must be a Git sha",
                                    "Record the exact base commit."))
        tasks = row.get("tasks")
        if not list_of_strings(tasks) or not tasks:
            findings.append(finding("REPAIR_SCOPE_TASKS_MISSING", p, "tasks must be a non-empty list",
                                    "Name only the audited affected tasks; do not use reopen to clear unrelated blockers."))
        if row.get("preserve_history") is not True and profile != "DEMO":
            findings.append(finding("REPAIR_SCOPE_HISTORY_WEAKENED", p,
                                    "DELIVERY/REGULATED repair must preserve_history=true",
                                    "Old tests/evidence stay protected; revise them through test_revisions."))
        if row.get("rebaseline_required") is not True:
            findings.append(finding("REPAIR_SCOPE_REBASELINE_MISSING", p, "rebaseline_required must be true",
                                    "Re-run the affected history after the repair."))
        if not list_of_strings(row.get("affected_artifacts", [])):
            findings.append(finding("REPAIR_SCOPE_ARTIFACTS_INVALID", p, "affected_artifacts must be a string list",
                                    "Use [] or name the tests/fixtures/evidence to re-run."))
        status = row.get("status")
        if status not in TEST_STATUS:
            findings.append(finding("REPAIR_SCOPE_STATUS_INVALID", p, f"invalid status {status!r}",
                                    "Use PROPOSED, APPROVED, APPLIED or REJECTED."))
        if status in {"APPROVED", "APPLIED"}:
            review_problems(row.get("review"), p, findings, required=True, profile=profile)
            evidence = row.get("evidence_refs")
            if not list_of_strings(evidence) or not evidence:
                findings.append(finding("REPAIR_SCOPE_EVIDENCE_MISSING", p,
                                        "approved/applied repair scope needs evidence_refs",
                                        "Attach the defect, review and impacted baseline evidence."))


def validate_extensions(root: Path, rows, profile: str, findings: list[dict]) -> None:
    path = "control_plane_extensions"
    if not isinstance(rows, list):
        findings.append(finding("CPE_NOT_LIST", path, "control_plane_extensions must be a list",
                                "Use [] when no extension is needed."))
        return
    ids = set()
    for i, row in enumerate(rows):
        p = f"{path}[{i}]"
        if not isinstance(row, dict):
            findings.append(finding("CPE_NOT_OBJECT", p, "row must be an object", "Use one object per extension."))
            continue
        rid = row.get("id")
        if not isinstance(rid, str) or not ID_RE.fullmatch(rid):
            findings.append(finding("CPE_ID_INVALID", p, f"invalid id {rid!r}", "Use a stable ID such as CPE-001."))
        elif rid in ids:
            findings.append(finding("CPE_ID_DUPLICATE", p, f"duplicate id {rid}", "Keep extension IDs unique."))
        ids.add(rid)
        if row.get("kind") not in EXTENSION_KINDS:
            findings.append(finding("CPE_KIND_INVALID", p, f"invalid kind {row.get('kind')!r}",
                                    "Use COMMAND, CHECK, LEDGER or APPLY_PATH."))
        if not nonempty(row.get("purpose")):
            findings.append(finding("CPE_PURPOSE_MISSING", p, "missing purpose", "State the problem the extension solves."))
        if not isinstance(row.get("base_commit"), str) or not COMMIT_RE.fullmatch(row.get("base_commit", "")):
            findings.append(finding("CPE_BASE_COMMIT_INVALID", p, "base_commit must be a Git sha",
                                    "Record the exact base commit."))
        files = row.get("files")
        if not list_of_strings(files) or not files:
            findings.append(finding("CPE_FILES_MISSING", p, "files must be a non-empty list",
                                    "Name the changed control-plane files."))
        else:
            for rel in files:
                if safe_path(root, rel, must_exist=row.get("status") in {"APPROVED", "APPLIED"}) is None:
                    findings.append(finding("CPE_FILE_UNSAFE", p, f"unsafe/missing extension file: {rel}",
                                            "Use package-relative files, no symlink/escape."))
        if not nonempty(row.get("contract")):
            findings.append(finding("CPE_CONTRACT_MISSING", p, "missing contract",
                                    "Describe inputs/outputs/failure semantics/permissions."))
        if not nonempty(row.get("self_test")):
            findings.append(finding("CPE_SELF_TEST_MISSING", p, "missing self_test",
                                    "Provide a runnable negative/fail-closed test."))
        if row.get("weakens_gate") is not False:
            findings.append(finding("CPE_WEAKENS_GATE", p, "extension may not weaken an existing gate",
                                    "Set weakens_gate=false; add a legal entry point instead."))
        replaces = row.get("replaces_gate")
        if replaces is not None and not nonempty(replaces):
            findings.append(finding("CPE_REPLACES_GATE_INVALID", p, "replaces_gate must be null or a gate ID",
                                    "Name the exact gate or leave null."))
        if not nonempty(row.get("rollback")):
            findings.append(finding("CPE_ROLLBACK_MISSING", p, "missing rollback",
                                    "State how to revert the extension."))
        status = row.get("status")
        if status not in TEST_STATUS:
            findings.append(finding("CPE_STATUS_INVALID", p, f"invalid status {status!r}",
                                    "Use PROPOSED, APPROVED, APPLIED or REJECTED."))
        if status in {"APPROVED", "APPLIED"}:
            review_problems(row.get("review"), p, findings, required=True, profile=profile)
            evidence = row.get("evidence_refs")
            if not list_of_strings(evidence) or not evidence:
                findings.append(finding("CPE_EVIDENCE_MISSING", p, "approved/applied extension needs evidence_refs",
                                        "Attach the self-test and review evidence."))


def validate_ledger(root: Path, ledger: dict) -> dict:
    findings: list[dict] = []
    if ledger.get("_template") is True:
        return {
            "schema_version": "1.0", "kind": "CHANGE_CONTROL", "result": "NOT_APPLICABLE",
            "evidence_level": "STATIC", "audit_class": "LINT_ONLY",
            "gate_eligible": False, "can_close_task": False, "can_close_start": False,
            "can_close_release": False,
            "findings": [], "limitations": ["Template ledger is unfilled; this is not a pass."],
        }
    if ledger.get("_template") is not False:
        findings.append(finding("CHANGE_CONTROL_TEMPLATE_FLAG_MISSING", "_template",
                                "_template must be false for a generated package",
                                "Set _template=false when using the ledger."))
    profile = validate_rigor(ledger.get("rigor_profile"), findings)
    validate_test_revisions(root, ledger.get("test_revisions", []), profile, findings)
    validate_tooling(ledger.get("tooling_register", []), profile, findings)
    validate_design_revisions(root, ledger.get("design_revisions", []), profile, findings)
    validate_design_conformance(ledger.get("design_conformance", []), profile, findings)
    validate_repair_scopes(ledger.get("repair_scopes", []), profile, findings)
    validate_extensions(root, ledger.get("control_plane_extensions", []), profile, findings)
    repair_ids = {row.get("id") for row in ledger.get("repair_scopes", [])
                  if isinstance(row, dict) and row.get("id")}
    for section in ("test_revisions", "control_plane_extensions"):
        for i, row in enumerate(ledger.get(section, [])):
            if not isinstance(row, dict):
                continue
            ref = row.get("repair_scope")
            if ref and ref not in repair_ids:
                findings.append(finding("REPAIR_SCOPE_REFERENCE_MISSING", f"{section}[{i}]",
                                        f"repair_scope {ref!r} is not declared",
                                        "Add the reviewed repair scope or remove the reference."))
    return {
        "schema_version": "1.0", "kind": "CHANGE_CONTROL",
        "result": "PASS" if not findings else "FAIL",
        "evidence_level": "STATIC", "audit_class": "LINT_ONLY",
        "gate_eligible": False, "can_close_task": False, "can_close_start": False,
        "can_close_release": False,
        "profile": profile,
        "findings": findings,
        "limitations": [
            "Checks ledger structure and referenced paths; does not execute tests, run the product, or prove business acceptance.",
            "A passing ledger is not a substitute for real test/runtime/review evidence.",
        ],
    }


def load_ledger(root: Path) -> tuple[dict | None, dict | None]:
    p = root / LEDGER
    if not p.exists():
        return None, {
            "schema_version": "1.0", "kind": "CHANGE_CONTROL", "result": "NOT_APPLICABLE",
            "evidence_level": "STATIC", "audit_class": "LINT_ONLY",
            "gate_eligible": False, "can_close_task": False, "can_close_start": False,
            "can_close_release": False,
            "findings": [], "limitations": ["No CHANGE_CONTROL.json; the package does not use this execution-layer ledger."],
        }
    if p.is_symlink():
        return None, {
            "schema_version": "1.0", "kind": "CHANGE_CONTROL", "result": "FAIL",
            "findings": [finding("CHANGE_CONTROL_SYMLINK", LEDGER, "ledger is a symlink",
                                 "Use a regular file inside the package.")],
        }
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return None, {
            "schema_version": "1.0", "kind": "CHANGE_CONTROL", "result": "FAIL",
            "findings": [finding("CHANGE_CONTROL_JSON_INVALID", LEDGER, f"invalid JSON: {exc}",
                                 "Fix the JSON syntax.")],
        }
    if not isinstance(data, dict):
        return None, {
            "schema_version": "1.0", "kind": "CHANGE_CONTROL", "result": "FAIL",
            "findings": [finding("CHANGE_CONTROL_NOT_OBJECT", LEDGER, "ledger must be a JSON object",
                                 "Use an object with the declared sections.")],
        }
    return data, None


def self_test() -> int:
    checks = 0
    with tempfile.TemporaryDirectory(prefix="change-control-") as td:
        root = Path(td)
        (root / "tests/unit").mkdir(parents=True)
        (root / "scripts").mkdir()
        (root / "engineering").mkdir()
        test = root / "tests/unit/test_auth.py"
        test.write_text("def test_login():\n    assert True\n", encoding="utf-8")
        new_hash = file_sha(test)
        base_hash = "0" * 64
        (root / "scripts/design_apply.py").write_text("# apply\n", encoding="utf-8")
        (root / "engineering/test_revision.py").write_text("# extension\n", encoding="utf-8")
        valid = {
            "schema_version": "1.0", "_template": False,
            "rigor_profile": {
                "profile": "DELIVERY", "claim_scope": "DELIVERY", "rationale": "delivery",
                "baseline_batching": {"allowed": True, "requires_same_commit_and_test_file": True,
                                      "requires_per_behavior_selector": True, "requires_independent_review": True},
                "design_observation_batching": {"allowed": True, "page_level_reuse": True,
                                                "requires_zone_subset": True, "requires_action_mapping": True,
                                                "forbid_reuse_across_roles_states_viewports": True},
                "review_batching": {"allowed": True, "unit_level": True,
                                    "requires_independent_reviewer_for_delivery": True},
            },
            "test_revisions": [{
                "id": "TR-001", "test_path": "tests/unit/test_auth.py",
                "test_nodes": ["tests/unit/test_auth.py::test_login"],
                "base_sha256": base_hash, "new_sha256": new_hash,
                "reason": "spec change", "semantic_change": "assertion change",
                "preserved_assertions": ["still rejects bad input"],
                "removed_assertions": [], "replacement_evidence": [],
                "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
                           "reviewer": "reviewer-a", "finding": "checked"},
                "evidence_refs": ["RUN:test"], "status": "APPLIED",
            }],
            "tooling_register": [{
                "tool_id": "playwright", "kind": "TEST_RUNNER", "version": "1.49.0",
                "source": "npm", "scope": "PACKAGE", "owner_task": "T00",
                "install_evidence": ["package-lock.json"], "adoption_status": "VERIFIED",
                "verification_evidence": ["RUN:web"], "limitations": ["web only"],
                "rollback": "revert lockfile",
                "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
                           "reviewer": "reviewer-b", "finding": "checked"},
            }],
            "design_revisions": [{
                "id": "DR-001", "base_design_revision": "1" * 64,
                "new_design_revision": "2" * 64, "scope": "PAGE",
                "page_ids": ["C18A"],
                "zone_changes": [{"page_id": "C18A", "before": ["a"], "after": ["a", "b"],
                                  "reason": "new requirement"}],
                "affected_requirements": ["PAGE:MINI_CUSTOMER:C18A"],
                "apply_path": ["scripts/design_apply.py"],
                "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
                           "reviewer": "reviewer-c", "finding": "checked"},
                "evidence_refs": ["DESIGN:source"], "status": "APPLIED",
            }],
            "design_conformance": [{
                "page_id": "C18A", "surface": "MINI_CUSTOMER", "design_revision": "2" * 64,
                "zones": [
                    {"zone": "a", "status": "IMPLEMENTED", "as_built_ref": "apps/x#a",
                     "evidence_refs": ["RUN:a"]},
                    {"zone": "b", "status": "MAPPED_EQUIVALENT", "as_built_ref": "apps/y#b",
                     "mapping_reason": "separate page", "evidence_refs": ["RUN:b"]},
                ],
                "composite": False,
                "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
                           "reviewer": "reviewer-d", "finding": "checked"},
            }],
            "repair_scopes": [{
                "id": "RS-001", "reason": "audited defect", "base_commit": "a" * 40,
                "tasks": ["T00"], "preserve_history": True, "rebaseline_required": True,
                "affected_artifacts": ["tests/unit/test_auth.py"],
                "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
                           "reviewer": "reviewer-f", "finding": "checked"},
                "evidence_refs": ["RUN:repair"], "status": "APPLIED",
            }],
            "control_plane_extensions": [{
                "id": "CPE-001", "kind": "COMMAND", "purpose": "test revision",
                "base_commit": "a" * 40, "files": ["engineering/test_revision.py"],
                "contract": "input/output", "self_test": "python3 -I tests/gate/test_test_revision.py",
                "weakens_gate": False, "replaces_gate": None,
                "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
                           "reviewer": "reviewer-e", "finding": "checked"},
                "rollback": "revert", "status": "APPLIED", "evidence_refs": ["RUN:self-test"],
            }],
        }
        cases = 0
        out = validate_ledger(root, valid)
        cases += 1
        if out["result"] != "PASS":
            print("SELF_TEST FAIL valid fixture", json.dumps(out, ensure_ascii=False))
            return 1

        def expect_fail(label: str, mutate) -> bool:
            nonlocal cases
            cases += 1
            import copy
            bad = copy.deepcopy(valid)
            mutate(bad)
            got = validate_ledger(root, bad)
            if got["result"] != "FAIL":
                print("SELF_TEST FAIL", label, json.dumps(got, ensure_ascii=False))
                return False
            return True

        ok = True
        ok &= expect_fail("missing test review", lambda x: x["test_revisions"][0].pop("review"))
        ok &= expect_fail("unpinned tool", lambda x: x["tooling_register"][0].__setitem__("version", "latest"))
        ok &= expect_fail("gap without decision", lambda x: x["design_conformance"][0]["zones"].append(
            {"zone": "c", "status": "GAP", "owner_task": "T01", "reason": "not now"}))
        ok &= expect_fail("weakens gate", lambda x: x["control_plane_extensions"][0].__setitem__("weakens_gate", True))
        ok &= expect_fail("repair weakens history",
                          lambda x: x["repair_scopes"][0].__setitem__("preserve_history", False))
        ok &= expect_fail("removed assertion without replacement",
                         lambda x: x["test_revisions"][0].update({"removed_assertions": ["old"],
                                                                  "replacement_evidence": []}))
        ok &= expect_fail("empty preserved without replacement",
                         lambda x: x["test_revisions"][0].update({"preserved_assertions": [],
                                                                  "removed_assertions": []}))
        ok &= expect_fail("applied hash mismatch",
                         lambda x: x["test_revisions"][0].__setitem__("new_sha256", "f" * 64))
        if not ok:
            return 1
        print(f"SELF_TEST PASS {cases}/{cases}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", nargs="?", choices=["validate"], default="validate")
    ap.add_argument("--root", default=".")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    ledger, early = load_ledger(root)
    out = early if ledger is None else validate_ledger(root, ledger)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("result") in {"PASS", "NOT_APPLICABLE"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
