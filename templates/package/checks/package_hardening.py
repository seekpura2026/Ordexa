#!/usr/bin/env python3
"""v3.6.0 package hardening.

The team audit found that structural plans could pass `onepack verify` while
leaving test paths, START integration, release gates and write sets unbound.
This module makes those bindings mechanical for generated packages.

It does not invent semantic UX journeys, per-MUST oracles or ledger owners;
those remain planner/reviewer obligations and are checked by onepack.py.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quality_rules  # noqa: E402


def _cmd(path: str, plan: dict | None = None) -> str:
    """Use the project's runner templates when declared; keep a legacy fallback."""
    rc = plan.get("runner_contract") if isinstance(plan, dict) and isinstance(plan.get("runner_contract"), dict) else {}
    key = "python" if path.endswith(".py") else "node"
    template = rc.get(key)
    if isinstance(template, str) and "{path}" in template:
        return template.format(path=path)
    return f"pytest {path}" if path.endswith(".py") else f"pnpm test {path}"


def page_gate_id(page_id: str) -> str:
    pid = str(page_id or "")
    if pid.startswith("PAGE-"):
        return pid
    return f"PAGE-{pid}" if pid.startswith("P-") else f"PAGE-P-{pid}"


def permission_test_path(task: dict) -> str:
    tid = str(task.get("task_id") or "TASK")
    python_task = any(str(x).endswith(".py") for x in (task.get("test_paths") or []))
    return (f"tests/permissions/{tid}_test.py" if python_task
            else f"tests/permissions/{tid}.spec.ts")


def _selector(path: str, sid: str) -> str:
    return (f'pytest {path} -k "{sid}"' if path.endswith(".py")
            else f'pnpm test {path} -t "{sid}"')


def _add_gate(plan: dict, task: dict, suffix: str, path: str, oracle: str,
              layer: str = "TASK_FOCUSED", artifacts=None) -> str:
    aid = f"A-{task['task_id']}-{suffix}"
    acc = plan.setdefault("acceptance", [])
    if any(a.get("acceptance_id") == aid for a in acc):
        return aid
    acc.append({
        "acceptance_id": aid, "task_id": task["task_id"], "layer": layer,
        "first_run_due": "TASK" if layer == "TASK_FOCUSED" else "START_CLOSE",
        "command": _cmd(path, plan), "oracle": oracle,
        "required_artifacts": artifacts or ["junit", "trace"],
        "generated_by": "package_hardening",
    })
    task["acceptance_ids"] = list(dict.fromkeys((task.get("acceptance_ids") or []) + [aid]))
    return aid


STAGE_GATE = {
    "LOCAL_FRESH": "G-LOCAL-FRESH",
    "MIGRATION_RECOVERY": "G-MIGRATION-RECOVERY",
    "STAGING_FULL": "G-STAGING",
    "RC_INDEPENDENT": "G-RC",
    "RELEASE": "G-RELEASE",
    "PRODUCTION_SMOKE": "G-PROD",
}
STAGE_LAYER = {
    "LOCAL_FRESH": "LOCAL_FRESH",
    "MIGRATION_RECOVERY": "MIGRATION_RECOVERY",
    "STAGING_FULL": "STAGING_FULL",
    "RC_INDEPENDENT": "RC_INDEPENDENT",
    "RELEASE": "RC_INDEPENDENT",
    "PRODUCTION_SMOKE": "PRODUCTION_SMOKE",
}
STAGE_DUE = {
    "LOCAL_FRESH": "LOCAL_FRESH",
    "MIGRATION_RECOVERY": "STAGING",
    "STAGING_FULL": "STAGING",
    "RC_INDEPENDENT": "RC",
    "RELEASE": "RC",
    "PRODUCTION_SMOKE": "PRODUCTION",
}
STAGE_CAPABILITIES = {
    "LOCAL_FRESH": ["CONFORMANCE", "ENGINEERING", "DEPLOYMENT"],
    "MIGRATION_RECOVERY": ["CONFORMANCE", "ENGINEERING", "RELIABILITY"],
    "STAGING_FULL": ["CONFORMANCE", "ENGINEERING", "E2E"],
    "RC_INDEPENDENT": ["CONFORMANCE", "ENGINEERING", "AUDIT"],
    "RELEASE": ["CONFORMANCE", "ENGINEERING", "RELEASE"],
    "PRODUCTION_SMOKE": ["CONFORMANCE", "ENGINEERING", "RELEASE"],
}


def _ui(task: dict) -> bool:
    impact = task.get("impact_profile") if isinstance(task.get("impact_profile"), dict) else {}
    return bool(impact.get("ui_surfaces") or impact.get("interactive_ui_change") or impact.get("visual_change"))


def _add_case_gate(plan: dict, task: dict, case: dict) -> str:
    """Materialize one quality/E2E case as an acceptance gate."""
    cid = str(case.get("case_id") or "").strip()
    if not cid:
        return ""
    acc = plan.setdefault("acceptance", [])
    existing = next((a for a in acc if a.get("acceptance_id") == cid), None)
    if existing is None:
        layer = str(case.get("layer") or "TASK_FOCUSED").upper()
        gate = {
            "acceptance_id": cid,
            "task_id": task["task_id"],
            "layer": layer,
            "first_run_due": case.get("first_run_due") or ("TASK" if layer == "TASK_FOCUSED" else "START_CLOSE"),
            "command": case.get("command") or _cmd(str(case.get("test_path") or ""), plan),
            "oracle": case.get("assertion") or case.get("oracle") or "",
            "required_artifacts": case.get("required_artifacts") or ["junit", "trace"],
            "technique": case.get("technique"),
            "browser_project": case.get("browser_project"),
            "test_path": case.get("test_path"),
        }
        if isinstance(case.get("expected"), dict) and case.get("expected"):
            gate["expected"] = case["expected"]
        for key in ("axe_url", "axe_state", "axe_tags", "axe_engine",
                    "axe_engine_version", "axe_engine_sha256",
                    "axe_equivalent_scope", "axe_adapter",
                    "axe_state_selector", "axe_state_probe",
                    "keyboard_return", "viewport", "viewport_px", "axe_scope"):
            if case.get(key) not in (None, "", []):
                gate[key] = case[key]
        acc.append(gate)
    else:
        if isinstance(case.get("expected"), dict) and case.get("expected"):
            if not existing.get("expected"):
                existing["expected"] = case["expected"]
            elif existing.get("expected") != case["expected"]:
                existing["case_expected"] = case["expected"]
                existing["expected_conflict"] = True
        for key in ("technique", "browser_project", "test_path",
                    "axe_url", "axe_state", "axe_tags", "axe_engine",
                    "axe_engine_version", "axe_engine_sha256",
                    "axe_equivalent_scope", "axe_adapter",
                    "axe_state_selector", "axe_state_probe",
                    "keyboard_return", "viewport", "viewport_px", "axe_scope"):
            if existing.get(key) in (None, "", []) and case.get(key) not in (None, "", []):
                existing[key] = case.get(key)
    task["acceptance_ids"] = list(dict.fromkeys((task.get("acceptance_ids") or []) + [cid]))
    return cid


def harden(plan: dict, root: Path | None = None, write: bool = True) -> list[str]:
    """Apply deterministic package bindings. Returns warnings, not errors."""
    warnings: list[str] = []
    tasks = [t for t in (plan.get("tasks") or []) if isinstance(t, dict)]
    starts = [s for s in (plan.get("starts") or []) if isinstance(s, dict)]
    by_id = {t.get("task_id"): t for t in tasks}
    if not tasks or not starts:
        return warnings
    harness = plan.get("e2e_harness")
    if isinstance(harness, dict):
        harness.setdefault("applicability", "REQUIRED")

    # 1. Dependency projection: depends_on is the only authoritative edge set.
    for t in tasks:
        t.pop("depends_on_tasks", None)
        t.pop("depends_on_groups", None)
        t["dependencies"] = list(t.get("depends_on") or [])
        if t.get("depends_on") is None:
            t["depends_on"] = []

    # 1c. Bind authored START integration commands to their lead Task before
    # test-path gates are generated; otherwise the first harden misses the
    # integration test gate and a second harden changes the matrix.
    integration_paths: set[str] = set()
    for s in starts:
        aid0 = f"A-{s.get('start_id')}-INT"
        gate0 = next((a for a in (plan.get("acceptance") or [])
                      if isinstance(a, dict) and str(a.get("acceptance_id")) == aid0), None)
        if not gate0 or not gate0.get("command"):
            continue
        m0 = re.search(r"(tests/[^\s'\"`]+)", str(gate0.get("command")))
        lead0 = by_id.get(str((s.get("task_ids") or [None])[0]))
        if not m0 or lead0 is None:
            continue
        rel0 = m0.group(1)
        integration_paths.add(rel0)
        lead0["test_paths"] = list(dict.fromkeys(
            (lead0.get("test_paths") or []) + [rel0]))
        if not any(rel0 == str(x) or rel0.startswith(str(x).rstrip("/") + "/")
                   for x in (lead0.get("read_write_scope") or [])):
            lead0["read_write_scope"] = sorted(set(
                (lead0.get("read_write_scope") or []) + [rel0]))

    # 2. Test-path / UI E2E / permission gates.
    for t in tasks:
        tid = t.get("task_id")
        outcome = str(t.get("observable_outcome") or t.get("title") or "")
        binding = t.get("e2e_binding") if isinstance(t.get("e2e_binding"), dict) else {}
        mode = str(binding.get("mode") or "").upper()
        if mode == "REQUIRED_FOCUSED":
            cases = [c for c in (binding.get("cases") or []) if isinstance(c, dict)]
            for case in cases:
                path = str(case.get("test_path") or "")
                if path and path not in (t.get("test_paths") or []):
                    t["test_paths"] = list(dict.fromkeys((t.get("test_paths") or []) + [path]))
                    t["read_write_scope"] = sorted(set((t.get("read_write_scope") or []) + [path]))
                _add_case_gate(plan, t, case)
            t["focused_E2E_or_NA_reason"] = f"REQUIRED_FOCUSED: {len(cases)} case(s)"
        elif mode == "DEFERRED_TO_SURFACE":
            t["focused_E2E_or_NA_reason"] = (
                "DEFERRED_TO_SURFACE: " + ", ".join(str(x) for x in (binding.get("deferred_to") or [])))
        elif mode == "NOT_APPLICABLE":
            t["focused_E2E_or_NA_reason"] = "NOT_APPLICABLE: " + str(binding.get("reason") or "no browser surface")
        if t.get("permissions"):
            perm = permission_test_path(t)
            if perm not in (t.get("test_paths") or []):
                t["test_paths"] = list(dict.fromkeys((t.get("test_paths") or []) + [perm]))
                t["read_write_scope"] = sorted(set((t.get("read_write_scope") or []) + [perm]))
        start_stage_paths = {f"tests/e2e/{str(x.get('start_id')).lower()}/" for x in starts}
        case_paths = {str(c.get("test_path")) for c in ((t.get("e2e_binding") or {}).get("cases") or []) if isinstance(c, dict)}
        for i, path in enumerate(t.get("test_paths") or [], 1):
            if str(path) in case_paths:
                continue
            if str(path) in start_stage_paths or str(path) in integration_paths \
                    or re.match(r"tests/e2e/(s\d+|system-verify)/?$", str(path)):
                continue
            _add_gate(plan, t, f"T{i}", str(path),
                      f"{tid} test path {path}: {outcome[:160]}; observable result or denial is asserted.")
        if t.get("permissions"):
            perm = permission_test_path(t)
            _add_gate(plan, t, "PERM", perm,
                      f"{tid} permission denial: actor/action/object, expected denial state, no-write and audit trail for {', '.join(str(x) for x in (t.get('permissions') or [])[:4])}.")

    # 1a. Gate artifacts follow the Task's selected quality families. Remove
    # stale family artifacts from an earlier pass, then add only REQUIRED ones;
    # CONDITIONAL artifacts stay separate until their trigger is hit.
    def _gate_case_view(task: dict, gate: dict) -> dict:
        """The case-shaped facts a gate exposes to the technique selector."""
        negative = [str(x) for x in (gate.get("negative") or []) if str(x)]
        return {
            "layer": gate.get("layer"),
            "operation_ids": gate.get("operation_ids") or [],
            "expected": {
                "db": gate.get("db_assertions") or [],
                "readback": gate.get("readback"),
                "http": gate.get("expected_http") or [],
                "errors": gate.get("expected_errors") or [],
            },
            "negative_control": negative[0] if negative else "",
            "page_id": gate.get("page_id"),
            "browser_project": gate.get("browser_project"),
            "concurrency": gate.get("concurrency") or [],
            "replay": gate.get("replay") or [],
            "layers": gate.get("layers") or [],
        }

    def artifact_owners(t: dict) -> dict[str, set[str]]:
        """Family artifact -> acceptance gates that actually own that evidence.

        ``quality_selection.case_ids`` is the authored binding. Without it, a
        technique is owned only by gates whose case facts carry its signal, so
        a permission/API gate never inherits an axe or browser artifact merely
        because it belongs to a UI Task.
        """
        tid = str(t.get("task_id") or "")
        gates = [a for a in (plan.get("acceptance") or [])
                 if isinstance(a, dict) and str(a.get("task_id")) == tid
                 and not str(a.get("acceptance_id") or "").startswith("PAGE-")]
        owners: dict[str, set[str]] = {}
        for item in t.get("quality_selection") or []:
            if not isinstance(item, dict):
                continue
            if str(item.get("decision") or "").upper() != "REQUIRED":
                continue
            technique = str(item.get("technique") or "")
            artifact = quality_rules.ARTIFACTS.get(technique)
            if not artifact:
                continue
            declared = {str(x) for x in
                        (item.get("authored_case_ids") or item.get("case_ids") or [])
                        if str(x)}
            if declared:
                owned = declared
            else:
                owned = {str(a.get("acceptance_id") or a.get("gate_id") or "")
                         for a in gates
                         if str(a.get("acceptance_id") or a.get("gate_id") or "")
                         and quality_rules.technique_applies(_gate_case_view(t, a), technique)}
            owners.setdefault(artifact, set()).update(x for x in owned if x)
        return owners

    owners_by_task = {str(t.get("task_id") or ""): artifact_owners(t)
                      for t in tasks if isinstance(t, dict)}

    def apply_task_artifacts(a: dict) -> None:
        if str(a.get("acceptance_id") or "").startswith("PAGE-"):
            return
        if str(a.get("layer") or "").upper() != "TASK_FOCUSED":
            return
        t = by_id.get(a.get("task_id"))
        if not t:
            return
        gate_id = str(a.get("acceptance_id") or a.get("gate_id") or "")
        family_artifacts = set(quality_rules.ARTIFACTS.values())
        # An artifact the author put on this gate stays there. The family
        # dispatch may add owners, but it must not silently delete a scan the
        # gate explicitly requires.
        authored = [x for x in (a.get("required_artifacts") or [])
                    if x in family_artifacts and x not in {"junit", "trace"}]
        base = [x for x in (a.get("required_artifacts") or ["junit", "trace"])
                if x not in family_artifacts or x in {"junit", "trace"}]
        owners = owners_by_task.get(str(t.get("task_id") or ""), {})
        owned = [artifact for artifact, gates in owners.items()
                 if gate_id in gates and artifact not in {"junit"}]
        a["required_artifacts"] = sorted(set(base + ["junit"] + owned + authored))
        cond = [x for x in quality_rules.conditional_artifacts(t)
                if x not in (a.get("required_artifacts") or [])]
        if cond:
            a["conditional_artifacts"] = cond
        else:
            a.pop("conditional_artifacts", None)

    for a in plan.get("acceptance") or []:
        apply_task_artifacts(a)

    # 1c. Read-only pages do not own form-friction evidence.
    if root is not None and (root / "MODEL/pages.json").is_file():
        try:
            pages_doc = json.loads((root / "MODEL/pages.json").read_text(encoding="utf-8"))
        except Exception:
            pages_doc = {}
        pages_by = {str(p.get("page_id")): p for p in (pages_doc.get("pages") or [])
                    if isinstance(p, dict)}
        for t in tasks:
            page_ids = [str(x) for x in (t.get("page_ids") or []) if str(x) in pages_by]
            if not page_ids:
                continue
            if all(pages_by[pid].get("read_only") is True for pid in page_ids):
                for a in plan.get("acceptance") or []:
                    if str(a.get("task_id")) != str(t.get("task_id")):
                        continue
                    a["required_artifacts"] = [x for x in (a.get("required_artifacts") or [])
                                               if x != "form_friction_report"]
                    if isinstance(a.get("conditional_artifacts"), list):
                        a["conditional_artifacts"] = [x for x in a["conditional_artifacts"]
                                                      if x != "form_friction_report"]

    # 1b. Normalize Python test gate commands to pytest.
    for a in plan.get("acceptance") or []:
        cmd = str(a.get("command") or "")
        m = re.search(r"pnpm test\s+(\S+\.py)", cmd)
        if m:
            aid = str(a.get("acceptance_id") or "")
            a["command"] = f"pytest {m.group(1)}" + (f' -k "{aid}"' if aid else "")

    # 2b. One stable gate per MUST / TECH_DESIGN clause. The source ledgers are
    # read-only: bindings live in the plan and COVERAGE_BINDINGS, never in the
    # frozen index.
    if plan.get("per_must_gates") is True and root is not None:
        acc = plan.setdefault("acceptance", [])
        coverage = {str(c.get("source_id")): c for c in (plan.get("coverage") or [])
                    if isinstance(c, dict)}
        mode = str(plan.get("source_mode") or "PRD_ONLY").upper()
        ledgers = []
        source_dir = root / "EXECUTION/SOURCE_INDEX"
        if source_dir.is_dir():
            for index_path in sorted(source_dir.glob("*.json")):
                try:
                    source_doc = json.loads(index_path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if not isinstance(source_doc, dict):
                    continue
                kind = str(source_doc.get("kind") or "PRD").upper()
                if mode == "PRD_ONLY" and kind != "PRD":
                    continue
                if mode == "TECH_DESIGN_ONLY" and kind == "PRD":
                    continue
                prefix = {"PRD": "M", "TECH_DESIGN": "TD"}.get(kind, "SRC")
                ledgers.append((str(source_doc.get("source_id") or index_path.stem),
                                kind, index_path, prefix))
        # No derived-index fallback: a v6 plan is compiled from SOURCE_INDEX.
        for source_key, kind, path, prefix in ledgers:
            if not path.is_file():
                continue
            try:
                index = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            for st in index.get("statements") or []:
                if not isinstance(st, dict) or str(st.get("class") or "").upper() != "MUST":
                    continue
                t = by_id.get(st.get("task_id"))
                if not t:
                    continue
                sid = str(st.get("statement_id") or "")
                text = str(st.get("text") or st.get("statement") or "")
                h8 = hashlib.sha256(f"{sid}\n{text}".encode("utf-8")).hexdigest()[:8]
                base_aid = f"A-{t['task_id']}-{prefix}-{h8}"
                aid, suffix = base_aid, 2
                while any(isinstance(a, dict) and str(a.get("acceptance_id")) == aid
                          and str(a.get("statement_id") or "") not in {"", sid}
                          for a in acc):
                    aid = f"{base_aid}-{suffix}"
                    suffix += 1
                test_path = (t.get("test_paths")
                             or ["tests/must/" + str(t["task_id"]) + ".spec.ts"])[0]
                if test_path not in (t.get("test_paths") or []):
                    t["test_paths"] = list(dict.fromkeys(
                        (t.get("test_paths") or []) + [test_path]))
                template = str(t.get("must_gate_command") or "").strip()
                if not template:
                    rc = plan.get("runner_contract") if isinstance(plan.get("runner_contract"), dict) else {}
                    template = str(rc.get("must_gate") or "").strip()
                if template and "{sid}" in template:
                    command = template.replace("{sid}", sid).replace("{path}", str(test_path))
                else:
                    command = _selector(str(test_path), sid)
                existing = next((a for a in acc
                                 if str(a.get("acceptance_id")) == aid), None)
                if existing is None:
                    # A regenerated gate replaces an older generated gate for
                    # the same clause; gates never accumulate across builds.
                    acc[:] = [a for a in acc if not (
                        isinstance(a, dict) and a.get("generated_by")
                        and str(a.get("statement_id")) == sid
                        and str(a.get("acceptance_id")) != aid
                        and str(a.get("acceptance_id") or "").startswith(
                            f"A-{t['task_id']}-{prefix}"))]
                    existing = {
                        "acceptance_id": aid, "task_id": t["task_id"],
                        "layer": "TASK_FOCUSED", "first_run_due": "TASK",
                        "command": command,
                        "statement_id": sid, "source_key": source_key,
                        "source_kind": kind,
                        "oracle": f"Statement {sid}: {text}",
                        "required_artifacts": ["junit", "trace"],
                        "generated_by": "package_hardening",
                    }
                    acc.append(existing)
                else:
                    existing.setdefault("statement_id", sid)
                    existing.setdefault("source_key", source_key)
                    existing.setdefault("source_kind", kind)
                t["acceptance_ids"] = list(dict.fromkeys(
                    (t.get("acceptance_ids") or []) + [aid]))
                if sid in coverage:
                    coverage[sid]["gate_ids"] = [aid]
                    coverage[sid]["case_ids"] = list(dict.fromkeys(
                        (coverage[sid].get("case_ids") or []) + [aid]))

    # 2c. AC-* cluster cases may declare a local counterpart. A non-local
    # cluster case cannot be the only gate a Task points at.
    acc = plan.setdefault("acceptance", [])
    by_aid = {str(a.get("acceptance_id")): a for a in acc if isinstance(a, dict)}
    policy = str(plan.get("local_gate_policy") or "OPTIONAL").upper()
    for base in list(acc):
        aid = str(base.get("acceptance_id") or "")
        if not aid.startswith("AC-") or aid.endswith("-LOCAL"):
            continue
        local = base.get("local") if isinstance(base.get("local"), dict) else None
        if local:
            lid = f"{aid}-LOCAL"
            if lid not in by_aid:
                task_id = str(local.get("task_id") or base.get("task_id") or "")
                task = by_id.get(task_id)
                command = str(local.get("command") or "").strip()
                if task and command:
                    gate = {
                        "acceptance_id": lid, "task_id": task_id,
                        "layer": str(local.get("layer") or "TASK_FOCUSED").upper(),
                        "first_run_due": "TASK", "command": command,
                        "oracle": str(local.get("oracle") or base.get("oracle") or ""),
                        "required_artifacts": local.get("required_artifacts") or ["junit", "trace"],
                        "fixtures": local.get("fixtures") or [],
                        "base_case_id": aid, "generated_by": "package_hardening",
                    }
                    acc.append(gate)
                    by_aid[lid] = gate
                    if str(base.get("layer") or "").upper() != "TASK_FOCUSED":
                        base_task_id = str(base.get("task_id") or "")
                        if base_task_id and base_task_id != task_id:
                            warnings.append(f"AC_LOCAL_TASK_MISMATCH: {aid} on {base_task_id}, "
                                            f"local gate on {task_id}")
                        else:
                            for t in tasks:
                                if aid in (t.get("acceptance_ids") or []):
                                    ids = [x for x in t["acceptance_ids"] if x != aid]
                                    t["acceptance_ids"] = list(dict.fromkeys(ids + [lid]))
                else:
                    warnings.append(f"AC_LOCAL_INCOMPLETE: {aid} local block needs task_id and command")
        elif policy == "REQUIRED" and str(base.get("layer") or "").upper() != "TASK_FOCUSED":
            warnings.append(f"AC_LOCAL_MISSING: {aid} needs a local fixture block")

    # 2d. PAGE-P gates from the reviewed page contract, one per page.
    if (plan.get("ux_page_gates") is not False and root is not None
            and (root / "MODEL/pages.json").is_file()):
        pages_doc = json.loads((root / "MODEL/pages.json").read_text(encoding="utf-8"))
        for page in pages_doc.get("pages") or []:
            if not isinstance(page, dict):
                continue
            gate = page.get("gate") if isinstance(page.get("gate"), dict) else None
            if not gate:
                continue
            pid = str(page.get("page_id") or "")
            aid = page_gate_id(pid)
            task = by_id.get(str(gate.get("task_id") or ""))
            if not task or not str(gate.get("command") or "").strip():
                warnings.append(f"UX_PAGE_GATE_INCOMPLETE: {pid}")
                continue
            states = ((page.get("state_contract") or {}).get("states")
                      if isinstance(page.get("state_contract"), dict) else {})
            state_cases = []
            for row in (states or {}).values():
                if not isinstance(row, dict):
                    continue
                if str(row.get("applicability") or "").upper() in {"N/A", "NA", "NOT_APPLICABLE"}:
                    continue
                if row.get("case_id"):
                    state_cases.append(str(row.get("case_id")))
            page_gate = {
                "acceptance_id": aid, "task_id": task["task_id"],
                "layer": "TASK_FOCUSED", "first_run_due": "TASK",
                "command": str(gate.get("command")),
                "oracle": str(gate.get("oracle") or f"page {pid} states hold"),
                "required_artifacts": gate.get("required_artifacts") or (
                    ["junit"]
                    + (["axe_report"] if str(page.get("surface") or "web").lower()
                       not in {"miniapp", "mini-program", "wechat_mini_program", "ios", "android", "native"} else [])
                    + (["keyboard_trace"] if gate.get("keyboard") is not False else [])
                    + (["layout_metrics"] if page.get("surface") not in
                       {"miniapp", "mini-program", "wechat_mini_program", "ios", "android", "native"} else [])),
                "page_id": pid, "page_actor": gate.get("actor"),
                "surface": page.get("surface") or page.get("platform"),
                "viewport": gate.get("viewport"), "axe": gate.get("axe"),
                "viewport_px": page.get("viewport_px"),
                "axe_tags": gate.get("axe_tags") or page.get("axe_tags"),
                "axe_engine": gate.get("axe_engine") or page.get("axe_engine"),
                "axe_engine_version": (gate.get("axe_engine_version")
                                       or page.get("axe_engine_version")),
                "axe_engine_sha256": (gate.get("axe_engine_sha256")
                                      or page.get("axe_engine_sha256")),
                "axe_url": (gate.get("axe_url") or gate.get("url")
                            or page.get("route") or page.get("url")),
                "axe_state": gate.get("axe_state") or page.get("axe_state"),
                "axe_equivalent_scope": (gate.get("axe_equivalent_scope")
                                         or page.get("axe_equivalent_scope")),
                "axe_adapter": gate.get("axe_adapter") or page.get("axe_adapter"),
                "axe_state_selector": (gate.get("axe_state_selector")
                                       or page.get("axe_state_selector")),
                "axe_state_probe": (gate.get("axe_state_probe")
                                    or page.get("axe_state_probe")),
                "keyboard": gate.get("keyboard"),
                "keyboard_return": (gate.get("keyboard_return")
                                    or page.get("keyboard_return")),
                "touch": gate.get("touch"),
                "browsers": page.get("browsers") or [],
                "viewports": page.get("viewports") or [],
                "locators": page.get("locators") or {},
                "expected_visible_state": page.get("expected_visible_state"),
                "axe_scope": page.get("axe_scope"),
                "keyboard_sequence": page.get("keyboard_sequence") or [],
                "touch_target_px": page.get("touch_target_px"),
                "visual_baseline": page.get("visual_baseline"),
                "expected": page.get("expected") or gate.get("expected"),
                "state_case_ids": list(dict.fromkeys(state_cases)),
                "generated_by": "package_hardening",
            }
            if aid in by_aid:
                existing = by_aid[aid]
                for key, value in page_gate.items():
                    if key in {"acceptance_id", "task_id", "command", "oracle"}:
                        continue
                    if existing.get(key) in (None, "", []):
                        existing[key] = value
                existing["state_case_ids"] = list(dict.fromkeys(
                    (existing.get("state_case_ids") or []) + state_cases))
            else:
                acc.append(page_gate)
                by_aid[aid] = page_gate
            task["acceptance_ids"] = list(dict.fromkeys(
                (task.get("acceptance_ids") or []) + [aid]))

    # 3. START integration gates.
    acc = plan.setdefault("acceptance", [])
    acc_by = {a.get("acceptance_id"): a for a in acc if isinstance(a, dict)}
    for s in starts:
        sid = s.get("start_id")
        ids = [x for x in (s.get("task_ids") or []) if x in by_id]
        if not ids:
            continue
        # The START owns the integration contract. Honor an authored
        # integration_acceptance_id; if the author did not declare one, adopt
        # the single existing START_INTEGRATION gate that already covers this
        # exact Task set before falling back to a generated id. This prevents
        # the same START from carrying two integration gates under different
        # naming conventions.
        aid = str(s.get("integration_acceptance_id") or "")
        if not aid:
            candidates = [
                str(gid) for gid, gate in acc_by.items()
                if isinstance(gate, dict)
                and str(gate.get("layer") or "").upper() == "START_INTEGRATION"
                and sorted(str(x) for x in (gate.get("task_ids") or [])) == sorted(ids)
            ]
            aid = candidates[0] if len(candidates) == 1 else f"A-{sid}-INT"
        gate = acc_by.get(aid)
        journeys = ", ".join(str(x) for x in (s.get("integration_journeys") or [])) or "START integration journey"
        generated_oracle = (f"{sid} integration: {', '.join(ids)}; journeys: {journeys}. "
                            "Cross-Task command results are read back from the authority; duplicate/denied/unknown outcomes are rejected at START close.")
        stage_path = f"tests/e2e/{str(sid).lower()}/"
        lead = by_id.get(ids[0])
        if lead is not None and gate and gate.get("command"):
            cmd_path = re.search(r"(tests/[^\s'\"`]+)", str(gate.get("command")))
            if cmd_path:
                rel = cmd_path.group(1)
                lead["test_paths"] = list(dict.fromkeys(
                    (lead.get("test_paths") or []) + [rel]))
                if not any(rel == str(x) or rel.startswith(str(x).rstrip("/") + "/")
                           for x in (lead.get("read_write_scope") or [])):
                    lead["read_write_scope"] = sorted(set(
                        (lead.get("read_write_scope") or []) + [rel]))
        needs_stage_path = not gate or not gate.get("command")
        if (needs_stage_path and lead is not None
                and stage_path not in (lead.get("test_paths") or [])):
            lead["test_paths"] = list(dict.fromkeys((lead.get("test_paths") or []) + [stage_path]))
            lead["read_write_scope"] = sorted(set((lead.get("read_write_scope") or []) + [stage_path]))
        if not gate:
            gate = {"acceptance_id": aid, "task_id": ids[0], "task_ids": ids, "layer": "START_INTEGRATION",
                    "first_run_due": "START_CLOSE", "command": f"pnpm test {stage_path}",
                    "oracle": generated_oracle, "participants": ids,
                    "journeys": [str(x) for x in (s.get("integration_journeys") or [])],
                    "required_artifacts": ["junit", "trace"],
                    "cross_task_policy": "Cross-Task command results are read back from the authority; duplicate/denied/unknown outcomes are rejected at START close.",
                    "generated_by": "package_hardening"}
            acc.append(gate)
            acc_by[aid] = gate
        else:
            # The author's acceptance oracle is the contract. Packaging may add
            # the cross-task policy and participant roster, but it must not
            # replace the business expectation with generic prose: the test
            # command would stay the same while the meaning changed.
            gate["task_ids"] = ids
            gate["participants"] = ids
            gate["journeys"] = list(dict.fromkeys(
                (gate.get("journeys") or [])
                + [str(x) for x in (s.get("integration_journeys") or [])]))
            if not str(gate.get("oracle") or "").strip():
                gate["oracle"] = generated_oracle
            gate.setdefault("cross_task_policy",
                            "Cross-Task command results are read back from the authority; duplicate/denied/unknown outcomes are rejected at START close.")
            # An authored integration command is the project's real proof; only
            # synthesize the generic stage command when the author left it blank.
            if not gate.get("command"):
                gate["command"] = f"pnpm test {stage_path}"
                gate["generated_by"] = "package_hardening"
            if gate.get("task_id") not in ids:
                gate["task_id"] = ids[0]
        s["integration_acceptance_id"] = aid

    # 4. Release/system gates: ordered and uniquely evidenced.
    gates = [g for g in (plan.get("system_gates") or []) if isinstance(g, dict)]
    gate_by = {g.get("gate_id"): g for g in gates}
    # New packages declare their deployment stages. Only legacy packages
    # without a deployment_contract get the generic fallback gates.
    deploy_defaults_disabled = bool(isinstance(plan.get("deployment_contract"), dict) and plan.get("deployment_contract"))
    if (str(plan.get("source_mode") or "").upper() == "TECH_DESIGN_ONLY"
            or str(plan.get("package_scope") or "").upper() == "TECHNICAL_CONSTRUCTION"):
        deploy_defaults_disabled = True
    if not deploy_defaults_disabled:
        if "G-LOCAL-FRESH" not in gate_by:
            gates.append({"gate_id": "G-LOCAL-FRESH", "title": "Fresh local install and core smoke",
                          "layer": "LOCAL_FRESH", "command": "npm run test:e2e:local:fresh",
                          "oracle": "Clean local install and core journeys pass on a fresh database/seed.",
                          "required_stage_tests": ["tests/e2e/local-fresh/"],
                          "required_evidence": ["junit", "trace", "install_log"], "first_run_due": "LOCAL_FRESH",
                          "environment": "local", "rollback": "Remove the local environment and reinstall."})
        if "G-MIGRATION-RECOVERY" not in gate_by:
            gates.append({"gate_id": "G-MIGRATION-RECOVERY", "title": "Migration, backup restore and rollback drill",
                          "layer": "MIGRATION_RECOVERY", "command": "npm run test:migration:recovery",
                          "oracle": "Migration dry-run, backup restore and rollback/forward boundary pass on an isolated copy.",
                          "required_stage_tests": ["tests/migration/"],
                          "required_evidence": ["junit", "migration_log", "restore_report"], "first_run_due": "STAGING",
                          "environment": "staging", "rollback": "Restore the pre-migration backup; report roll-forward boundary."})
        if "G-RELEASE" not in gate_by:
            gates.append({"gate_id": "G-RELEASE", "title": "Release GO/NO-GO and same-artifact record",
                          "layer": "RC_INDEPENDENT", "command": "npm run release:verify",
                          "oracle": "Release record has release_id, artifact_digest, same_artifact, authorization_ref, rc_receipt, go_no_go and rollback evidence.",
                          "required_stage_tests": ["tests/release/"],
                          "required_evidence": ["release_record", "rc_receipt", "artifact_digest", "same_artifact", "authorization_ref", "rollback_evidence"],
                          "first_run_due": "RC", "environment": "staging",
                          "rollback": "NO-GO keeps the previous artifact; roll-forward only with a new release record."})

    # Rebuild after defaults so a stage update cannot create a duplicate gate.
    gate_by = {g.get("gate_id"): g for g in gates}
    deployment = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
    if str(deployment.get("applicability") or "").upper() == "REQUIRED":
        for stage in deployment.get("stages") or []:
            if not isinstance(stage, dict):
                continue
            stage_id = str(stage.get("stage_id") or stage.get("id") or "").upper()
            gid = str(stage.get("gate_id") or STAGE_GATE.get(stage_id) or "")
            if not gid:
                continue
            gate = gate_by.get(gid)
            if gate is None:
                gate = {"gate_id": gid, "title": stage.get("title") or stage_id or gid}
                gates.append(gate)
                gate_by[gid] = gate
            layer = str(stage.get("layer") or STAGE_LAYER.get(stage_id) or gate.get("layer") or "").upper()
            tests = stage.get("required_stage_tests") or stage.get("test_paths") or gate.get("required_stage_tests") or []
            stage["review_capabilities"] = stage.get("review_capabilities") or STAGE_CAPABILITIES.get(stage_id, [])
            stage["review_roles"] = stage.get("review_roles") or gate.get("review_roles") or []
            gate.update({
                "layer": layer,
                "first_run_due": stage.get("first_run_due") or STAGE_DUE.get(stage_id) or gate.get("first_run_due"),
                "command": stage.get("command") or gate.get("command") or "",
                "oracle": stage.get("oracle") or gate.get("oracle") or "",
                "required_stage_tests": tests,
                "required_evidence": stage.get("required_evidence") or gate.get("required_evidence") or [],
                "environment": stage.get("environment") or gate.get("environment"),
                "rollback": stage.get("rollback") or gate.get("rollback"),
                "deployment_stage": stage_id,
                "review_capabilities": stage.get("review_capabilities") or STAGE_CAPABILITIES.get(stage_id, []),
                "review_roles": stage.get("review_roles") or gate.get("review_roles") or [],
            })
    order = {"G-LOCAL-FRESH": 0, "G-MIGRATION-RECOVERY": 1, "G-STAGING": 2, "G-RC": 3, "G-RELEASE": 4, "G-PROD": 5}
    gates.sort(key=lambda g: order.get(str(g.get("gate_id")), 99))
    # Explicit chain: staging -> RC -> release -> prod; local/migration before staging.
    # Only reference gates that actually exist in this shape; a no-deployment
    # package may have G-RELEASE without a generated G-RC.
    gate_ids = {str(g.get("gate_id") or "") for g in gates}
    for g in gates:
        gid = g.get("gate_id")
        deps = {
            "G-MIGRATION-RECOVERY": ["SYS-G-LOCAL-FRESH"],
            "G-STAGING": ["SYS-G-LOCAL-FRESH", "SYS-G-MIGRATION-RECOVERY"],
            "G-RC": ["SYS-G-STAGING"],
            "G-RELEASE": ["SYS-G-RC"],
            "G-PROD": ["SYS-G-RELEASE"],
        }.get(gid, [])
        # `depends_on_tasks` names the generated SYSTEM task (`SYS-<gate>`),
        # while the existence check is against the gate id (`G-*`). Comparing
        # the two directly dropped every dependency.
        g["depends_on_tasks"] = [
            d for d in deps
            if (d[4:] if d.startswith("SYS-") else d) in gate_ids
        ]
        g["evidence_path"] = f"evidence/{gid}/"
    plan["system_gates"] = gates

    # 5. Same-START write-path serialization.
    graph = {tid: set(t.get("depends_on") or []) for tid, t in by_id.items()}
    path_tasks = defaultdict(list)
    for t in tasks:
        for p in t.get("write_paths") or []:
            path_tasks[str(p)].append(t["task_id"])
    by_path_start = defaultdict(list)
    for path, ids in path_tasks.items():
        for tid in ids:
            if tid in by_id:
                by_path_start[(path, by_id[tid].get("start_id"))].append(tid)
    for (path, sid), ids in by_path_start.items():
        if len(ids) < 2:
            continue
        s = next((x for x in starts if x.get("start_id") == sid), None)
        if not s:
            continue
        ordered = [x for x in (s.get("task_ids") or []) if x in ids]
        for a, b in zip(ordered, ordered[1:]):
            if a in graph[b]:
                continue
            graph[b].add(a)
            # cycle guard
            state = {}
            def visit(n):
                state[n] = 1
                for d in graph.get(n, []):
                    if state.get(d) == 1:
                        return False
                    if state.get(d, 0) == 0 and not visit(d):
                        return False
                state[n] = 2
                return True
            if not all(visit(n) for n in graph if state.get(n, 0) == 0):
                graph[b].discard(a)
            else:
                warnings.append(f"serialized shared write path {path}: {b} depends on {a}")
    for tid, deps in graph.items():
        if tid in by_id:
            by_id[tid]["depends_on"] = sorted(deps)
            by_id[tid]["dependencies"] = sorted(deps)

    semantic_contracts(plan, root, tasks, starts, by_id, warnings, write=write)

    # 6. Production scope is agent-declared per START. Do not hardcode a
    # project-specific START id; keep production only where the plan says so.
    production_starts = {str(x) for x in (plan.get("production_starts") or [])}
    for s in starts:
        env = list(s.get("environments") or ["local"])
        declared = s.get("start_id") in production_starts or any(str(x).lower() == "production" for x in env)
        if declared:
            s["environments"] = list(dict.fromkeys(env + ["production"]))
            for tid in s.get("task_ids") or []:
                if tid in by_id:
                    by_id[tid]["environment_permission"] = "local/staging/production with release authorization"
        else:
            s["environments"] = [x for x in env if str(x).lower() != "production"] or ["local", "staging"]

    # Final artifact binding: per-MUST and START integration gates are created
    # after the first pass, so apply the Task's quality families once more.
    for a in plan.get("acceptance") or []:
        apply_task_artifacts(a)

    # Re-trim read-only pages after the final artifact pass; that pass must not
    # re-add form_friction to a page with no form.
    if root is not None and (root / "MODEL/pages.json").is_file():
        try:
            pages_doc = json.loads((root / "MODEL/pages.json").read_text(encoding="utf-8"))
        except Exception:
            pages_doc = {}
        pages_by = {str(p.get("page_id")): p for p in (pages_doc.get("pages") or [])
                    if isinstance(p, dict)}
        for t in tasks:
            page_ids = [str(x) for x in (t.get("page_ids") or []) if str(x) in pages_by]
            if page_ids and all(pages_by[pid].get("read_only") is True for pid in page_ids):
                for a in plan.get("acceptance") or []:
                    if str(a.get("task_id")) != str(t.get("task_id")):
                        continue
                    a["required_artifacts"] = [x for x in (a.get("required_artifacts") or [])
                                               if x != "form_friction_report"]
                    if isinstance(a.get("conditional_artifacts"), list):
                        a["conditional_artifacts"] = [x for x in a["conditional_artifacts"]
                                                      if x != "form_friction_report"]

    policy = str(plan.get("tdd_case_policy") or "OFF").upper()
    if policy in {"DERIVED_V1", "ENFORCE", "EXPLICIT"}:
        if plan.get("tdd_merge_m_gates") is True:
            warnings.extend(merge_statement_gates(plan))
        warnings.extend(derive_tdd_cases(plan, policy))
    # TDD derivation can add applicable case ids to a quality family; rerun the
    # ownership projection so the artifact set and the final case binding agree.
    owners_by_task = {str(t.get("task_id") or ""): artifact_owners(t)
                      for t in tasks if isinstance(t, dict)}
    for a in plan.get("acceptance") or []:
        apply_task_artifacts(a)
    # Deterministic order: a second harden pass must produce the same plan.
    plan["acceptance"] = sorted(
        [a for a in (plan.get("acceptance") or []) if isinstance(a, dict)],
        key=lambda a: str(a.get("acceptance_id") or a.get("gate_id") or ""))
    plan["test_matrix"] = sorted(
        [c for c in (plan.get("test_matrix") or []) if isinstance(c, dict)],
        key=lambda c: (str(c.get("task_id") or ""), str(c.get("case_id") or "")))
    for task in plan.get("tasks") or []:
        if isinstance(task, dict) and isinstance(task.get("acceptance_ids"), list):
            task["acceptance_ids"] = sorted(str(x) for x in task["acceptance_ids"])
    return warnings



def _strip_test_selector(command: str) -> str:
    """Drop a trailing -k/-t selector so a merged gate runs the whole file."""
    text = str(command or "")
    text = re.sub(r"\s+-k\s+(?:\"[^\"]*\"|'[^']*'|\S+)", "", text)
    text = re.sub(r"\s+-t\s+(?:\"[^\"]*\"|'[^']*'|\S+)", "", text)
    return text.strip()

TDD_CASE_POLICIES = {"OFF", "DERIVED_V1", "ENFORCE", "EXPLICIT"}
TDD_MAX_CASES_PER_TASK = 24
_M_GATE = re.compile(r"^A-T.*-M(?:\d+|[0-9a-f]{6,}|-[0-9a-f]{6,})$")
_TDD_EXCLUDED_LAYERS = {"START_INTEGRATION", "RELEASE", "PRODUCTION_SMOKE"}


def _gate_id(gate: dict) -> str:
    return str(gate.get("acceptance_id") or gate.get("gate_id") or "")


def _gate_files(command: str) -> list[str]:
    return re.findall(r"(tests/[^\s'\"`]+\.(?:py|ts|tsx|js|mjs|cjs))", str(command or ""))


def _gate_node(command: str) -> str:
    """Return only an explicit file::nodeid; -k/-t are filters, not node ids."""
    for token in str(command or "").replace('"', " ").replace("'", " ").split():
        if "::" in token and token.startswith(("tests/", "./tests/")):
            return token[2:] if token.startswith("./") else token
    return ""


def _case_techniques(task: dict, gate: dict, case: dict | None = None) -> list[str]:
    gate_id = _gate_id(gate)
    selected = []
    for item in task.get("quality_selection") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("decision") or "").upper() != "REQUIRED":
            continue
        technique = str(item.get("technique") or "").strip()
        cases = {str(x) for x in (item.get("case_ids") or [])}
        # Include a REQUIRED technique when it applies to the behavior, not
        # only when the derived case_ids already list it. The latter changed
        # between harden passes and made rebuild --check non-idempotent.
        if gate_id in cases or (case is not None and quality_rules.technique_applies(case, technique)):
            selected.append(technique)
    if selected:
        return sorted({x for x in selected if x})
    inferred = []
    if gate.get("db_assertions") or gate.get("readback"):
        inferred.append("DB_MIGRATION")
    if gate.get("expected_http") or gate.get("expected_errors"):
        inferred.append("API_CONTRACT")
    if gate.get("page_id") or gate.get("browser_project"):
        inferred.append("E2E_BEHAVIOR")
    return sorted(set(inferred or ["BUSINESS_ORACLE"]))


def _case_object(task: dict, gate: dict, start_id: str) -> dict:
    command = str(gate.get("command") or "")
    files = _gate_files(command)
    node = _gate_node(command)
    negative = [str(x) for x in (gate.get("negative") or []) if str(x)]
    case = {
        "case_id": "",
        "task_id": str(task.get("task_id") or gate.get("task_id") or ""),
        "start_id": start_id,
        "behavior": str(gate.get("oracle") or gate.get("acceptance_id") or "")[:300],
        "covers": [_gate_id(gate)],
        "test": {"file": files[0] if files else "", "node": node},
        "needs_node": not bool(node),
        "command": command,
        "expected": {
            "http": [int(x) for x in (gate.get("expected_http") or []) if str(x).isdigit()],
            "errors": [str(x) for x in (gate.get("expected_errors") or []) if str(x)],
            "readback": gate.get("readback"),
            "db": [str(x) for x in (gate.get("db_assertions") or []) if str(x)],
        },
        "fixtures": [str(x) for x in (gate.get("fixtures") or []) if str(x)],
        "negative_control": negative[0] if negative else "",
        "min_assertions": 2,
        "techniques": [],
        "artifacts": [str(x) for x in (gate.get("required_artifacts") or []) if str(x)],
        "operation_ids": [str(x) for x in (gate.get("operation_ids") or []) if str(x)],
        "page_id": gate.get("page_id"),
        "browser_project": gate.get("browser_project"),
        "replay": [str(x) for x in (gate.get("replay") or []) if str(x)],
        "concurrency": [str(x) for x in (gate.get("concurrency") or []) if str(x)],
        "layers": [str(x) for x in (gate.get("layers") or []) if str(x)],
        "layer": str(gate.get("layer") or "TASK_FOCUSED"),
        "status": "NOT_RUN",
    }
    case["techniques"] = _case_techniques(task, gate, case)
    return case


def _derive_behaviors(task: dict, cases: list[dict]) -> list[dict]:
    """One reviewed DER obligation becomes one TDD behavior/cycle."""
    seed_rows = [x for x in (task.get("behaviors") or []) if isinstance(x, dict)]
    if not seed_rows:
        return []
    by_case = {str(c.get("case_id")): c for c in cases
               if isinstance(c, dict) and c.get("case_id")}
    behaviors: list[dict] = []
    used: set[str] = set()
    for index, seed in enumerate(seed_rows, start=1):
        bid = str(seed.get("behavior_id") or f"BEH-{task.get('task_id')}-{index:02d}")
        if bid in used:
            continue
        used.add(bid)
        # Seeds arrive from build_plan with acceptance_ids. A second harden
        # sees the behaviors this function produced, which carry covers; fall
        # back to them so rebuilds (finalize/round) stay idempotent.
        covers = [str(x) for x in (seed.get("acceptance_ids") or seed.get("covers") or [])
                  if str(x) in by_case]
        case = by_case.get(covers[0]) if covers else {}
        test = dict((case.get("test") or {}) if isinstance(case.get("test"), dict) else {})
        negatives = [x for x in (seed.get("negative_cases") or []) if isinstance(x, dict)]
        floor = max(int((case or {}).get("min_assertions") or 1), 1 + len(negatives))
        behaviors.append({
            "behavior_id": bid,
            "task_id": str(task.get("task_id") or ""),
            "source": "PRD_DERIVATION",
            "derivation_id": str(seed.get("derivation_id") or ""),
            "title": str(seed.get("title") or ""),
            "behavior": str(seed.get("then") or seed.get("outcome")
                            or seed.get("title") or bid),
            "class": str(seed.get("class") or ""),
            "type": str(seed.get("type") or ""),
            "given": str(seed.get("given") or ""),
            "when": str(seed.get("when") or ""),
            "then": str(seed.get("then") or ""),
            "readback": str(seed.get("readback") or ""),
            "oracle": str(seed.get("oracle") or ""),
            "negative_cases": negatives,
            "negative_count": len(negatives),
            "covers": covers,
            "test": test,
            "min_assertions": floor,
            "shared_review": (seed.get("shared_review")
                              if isinstance(seed.get("shared_review"), dict) else {}),
            "status": "NOT_RUN",
        })
    task["behaviors"] = behaviors
    for case in cases:
        cid = str(case.get("case_id") or "")
        case["behavior_ids"] = [b["behavior_id"] for b in behaviors
                                if cid in (b.get("covers") or [])]
    return behaviors


def derive_tdd_cases(plan: dict, policy: str = "DERIVED_V1") -> list[str]:
    """Derive one TDD case per authored acceptance gate.

    M gates are statement-level echoes, not independent behaviours. They are
    attached to an authored case as assertion aliases; only a cluster with no
    authored target becomes its own case. Cases are strings on the Task because
    execution_gate._tdd() normalizes each entry with str().
    """
    warnings: list[str] = []
    policy = str(policy or "OFF").upper()
    if policy not in TDD_CASE_POLICIES:
        return [f"TDD_CASE_POLICY_INVALID: {policy}"]
    if policy == "OFF":
        return warnings
    tasks = [t for t in (plan.get("tasks") or []) if isinstance(t, dict)]
    gates = [g for g in (plan.get("acceptance") or []) if isinstance(g, dict)]
    by_task: dict[str, list[dict]] = {}
    for gate in gates:
        tid = str(gate.get("task_id") or "")
        if not tid:
            owners = [str(x) for x in (gate.get("task_ids") or []) if str(x)]
            if len(owners) == 1:
                tid = owners[0]
        if tid:
            by_task.setdefault(tid, []).append(gate)
    matrix: list[dict] = []
    for task in tasks:
        tid = str(task.get("task_id") or "")
        if not tid:
            continue
        if policy == "EXPLICIT":
            declared = [str(x) for x in (task.get("tdd_cases") or []) if str(x)]
            known = {_gate_id(g): g for g in by_task.get(tid, [])}
            missing = [x for x in declared if x not in known]
            if missing:
                warnings.append(f"TDD_CASES_INVALID: {tid} unknown cases {missing[:6]}")
            if not declared:
                warnings.append(f"TDD_CASES_MISSING: {tid} explicit policy has no tdd_cases")
            supplied = {str(c.get("case_id")): c for c in (task.get("test_matrix") or [])
                        if isinstance(c, dict) and c.get("case_id")}
            cases = []
            for cid in declared:
                gate = known.get(cid)
                if not gate:
                    continue
                case = _case_object(task, gate, str(task.get("start_id") or ""))
                case["case_id"] = cid
                case["covers"] = [cid]
                if cid in supplied:
                    case.update({k: v for k, v in supplied[cid].items()
                                 if k in {"test", "command", "expected", "fixtures",
                                          "negative_control", "min_assertions", "techniques",
                                          "artifacts", "kind"}})
                cases.append(case)
            task["tdd_cases"] = [c["case_id"] for c in cases]
            _derive_behaviors(task, cases)
            for item in task.get("quality_selection") or []:
                if (isinstance(item, dict)
                        and str(item.get("decision") or "").upper() in {"REQUIRED", "CONDITIONAL"}):
                    technique = str(item.get("technique") or "")
                    authored = [str(x) for x in
                                (item.get("authored_case_ids") or item.get("case_ids") or [])
                                if str(x)]
                    applicable = [c["case_id"] for c in cases
                                  if quality_rules.technique_applies(c, technique)]
                    # Authored case ids remain the artifact-dispatch contract;
                    # the union keeps every derived case covered by a family.
                    item["authored_case_ids"] = list(dict.fromkeys(authored))
                    item["case_ids"] = list(dict.fromkeys(authored + applicable))
            task.pop("tdd_cases_overflow", None)
            if len(cases) > TDD_MAX_CASES_PER_TASK:
                task["tdd_cases_overflow"] = [
                    c["case_id"] for c in cases[TDD_MAX_CASES_PER_TASK:]]
                warnings.append(
                    f"TDD_CASE_CAP_EXCEEDED: {tid} has {len(cases)} cases; "
                    f"cap={TDD_MAX_CASES_PER_TASK}, split the Task or declare an exception")
            matrix.extend(cases)
            continue
        authored = [g for g in by_task.get(tid, [])
                    if not _M_GATE.match(_gate_id(g))
                    and not _gate_id(g).startswith("PAGE-")
                    and str(g.get("layer") or "").upper() not in _TDD_EXCLUDED_LAYERS]
        authored.sort(key=_gate_id)
        cases = [_case_object(task, gate, str(task.get("start_id") or ""))
                 for gate in authored]
        m_gates = [g for g in by_task.get(tid, []) if _M_GATE.match(_gate_id(g))]
        clusters: dict[tuple, list[dict]] = {}
        for gate in m_gates:
            key = (tuple(sorted(str(x) for x in (gate.get("operation_ids") or []) if str(x))),
                   tuple(sorted(str(x) for x in (gate.get("expected_http") or []))),
                   tuple(sorted(str(x) for x in (gate.get("expected_errors") or []))))
            if not any(key):
                key = (_gate_id(gate),)
            clusters.setdefault(key, []).append(gate)
        for _key, group in sorted(clusters.items(), key=lambda item: _gate_id(item[1][0])):
            group_ids = [_gate_id(g) for g in group]
            op_ids = {str(x) for g in group for x in (g.get("operation_ids") or []) if str(x)}
            target = next((case for case in cases
                           if op_ids and op_ids & {str(x) for x in (case.get("operation_ids") or [])}),
                          None)
            if target is not None:
                target["covers"] = list(dict.fromkeys(target["covers"] + group_ids))
                target["covers_m_gates"] = list(dict.fromkeys(
                    (target.get("covers_m_gates") or []) + group_ids))
                continue
            case = _case_object(task, group[0], str(task.get("start_id") or ""))
            case["covers"] = group_ids
            case["covers_m_gates"] = group_ids
            case["behavior"] = f"{tid} M-gate cluster ({len(group_ids)} statements)"
            cases.append(case)
        used: set[str] = set()
        for index, case in enumerate(cases, 1):
            # Use the authored acceptance gate as the TDD case id. The gate id
            # already names the executable contract; a synthetic TDD-* id
            # would force every runner to maintain a second mapping.
            covers = [str(x) for x in (case.get("covers") or []) if str(x)]
            case_id = covers[0] if covers else f"TDD-{tid}-{index:02d}"
            if case_id in used:
                case_id = f"TDD-{tid}-{index:02d}"
            used.add(case_id)
            case["case_id"] = case_id
            if not case.get("test", {}).get("node"):
                case["test"]["node"] = ""
            matrix.append(case)
        task["tdd_cases"] = [case["case_id"] for case in cases]
        _derive_behaviors(task, cases)
        for item in task.get("quality_selection") or []:
            if (isinstance(item, dict)
                    and str(item.get("decision") or "").upper() in {"REQUIRED", "CONDITIONAL"}):
                technique = str(item.get("technique") or "")
                authored = [str(x) for x in
                            (item.get("authored_case_ids") or item.get("case_ids") or [])
                            if str(x)]
                applicable = [case["case_id"] for case in cases
                              if quality_rules.technique_applies(case, technique)]
                item["authored_case_ids"] = list(dict.fromkeys(authored))
                item["case_ids"] = list(dict.fromkeys(authored + applicable))
        task.pop("tdd_cases_overflow", None)
        if len(cases) > TDD_MAX_CASES_PER_TASK:
            task["tdd_cases_overflow"] = [case["case_id"] for case in cases[TDD_MAX_CASES_PER_TASK:]]
            warnings.append(
                f"TDD_CASE_CAP_EXCEEDED: {tid} has {len(cases)} cases; "
                f"cap={TDD_MAX_CASES_PER_TASK}, split the Task or declare an exception")
    plan["test_matrix"] = matrix
    plan["behavior_matrix"] = sorted(
        [b for task in tasks for b in (task.get("behaviors") or []) if isinstance(b, dict)],
        key=lambda b: (str(b.get("task_id") or ""), str(b.get("behavior_id") or "")))
    plan["tdd_case_policy"] = policy
    plan["tdd_case_source"] = "DERIVED_V1"
    return warnings



def merge_statement_gates(plan: dict) -> list[str]:
    """Collapse per-statement M gates that share one task and command.

    The statement ids stay in the merged gate, and coverage still points at the
    surviving gate. The operation is idempotent; callers gate it behind
    tdd_merge_m_gates so legacy packages are untouched.
    """
    warnings: list[str] = []
    gates = [g for g in (plan.get("acceptance") or []) if isinstance(g, dict)]
    by_task = {str(t.get("task_id")): t for t in (plan.get("tasks") or [])
               if isinstance(t, dict) and t.get("task_id")}
    groups: dict[tuple[str, str], list[dict]] = {}
    for gate in gates:
        aid = _gate_id(gate)
        tid = str(gate.get("task_id") or "")
        if not tid or not _M_GATE.match(aid):
            continue
        files = _gate_files(str(gate.get("command") or ""))
        key_tail = files[0] if files else str(gate.get("command") or "")
        groups.setdefault((tid, key_tail), []).append(gate)
    merged_ids: list[str] = []
    for (tid, _command), group in sorted(groups.items()):
        if len(group) < 2:
            continue
        group.sort(key=_gate_id)
        survivor = group[0]
        others = group[1:]
        keep = _gate_id(survivor)
        statement_ids = []
        merged_from = []
        for gate in group:
            statement_ids.extend(str(x) for x in (gate.get("statement_ids") or []) if str(x))
            if gate.get("statement_id"):
                statement_ids.append(str(gate.get("statement_id")))
            merged_from.append(_gate_id(gate))
        survivor["statement_ids"] = list(dict.fromkeys(statement_ids))
        survivor["merged_from"] = list(dict.fromkeys(merged_from))
        for key in ("required_artifacts", "conditional_artifacts", "fixtures",
                    "negative", "db_assertions", "expected_http", "expected_errors",
                    "operation_ids", "layers"):
            values = []
            for gate in group:
                values.extend(gate.get(key) or [])
            survivor[key] = list(dict.fromkeys(values))
        if _gate_files(str(survivor.get("command") or "")):
            survivor["command"] = _strip_test_selector(str(survivor.get("command") or ""))
        survivor["oracle"] = (str(survivor.get("oracle") or "")
                              + f" [merged {len(group)} statements]")
        remove = {_gate_id(gate) for gate in others}
        plan["acceptance"] = [g for g in (plan.get("acceptance") or [])
                              if _gate_id(g) not in remove]
        task = by_task.get(tid)
        if task:
            task["acceptance_ids"] = [
                keep if str(x) in remove else str(x)
                for x in (task.get("acceptance_ids") or [])]
            task["acceptance_ids"] = list(dict.fromkeys(task["acceptance_ids"]))
        for row in plan.get("coverage") or []:
            if not isinstance(row, dict):
                continue
            row["case_ids"] = list(dict.fromkeys(
                keep if str(x) in remove else str(x)
                for x in (row.get("case_ids") or [])))
        merged_ids.append(keep)
    if merged_ids:
        warnings.append(f"TDD_M_GATES_MERGED: {len(merged_ids)} gates: {merged_ids[:8]}")
    return warnings


def _canonical_root(path: str) -> str:
    parts = [x for x in str(path or "").replace("\\", "/").split("/") if x]
    if not parts:
        return ""
    # Keep a stable root: three segments for src/<layer>/<domain> so one
    # domain does not own every src/domain/* write; two elsewhere.
    n = 3 if parts[0] == "src" and len(parts) >= 3 else 2
    return "/".join(parts[:n]) + "/"


def _reachable(graph: dict, src: str, dst: str, seen=None) -> bool:
    seen = seen or set()
    if src == dst:
        return True
    if src in seen:
        return False
    seen.add(src)
    return any(_reachable(graph, n, dst, seen) for n in graph.get(src, []))


def semantic_contracts(plan: dict, root: Path | None, tasks: list[dict], starts: list[dict],
                      by_id: dict, warnings: list[str], write: bool = True) -> None:
    """Add semantic ownership/release/production/stage contracts.

    These are structural contracts; the planner still owns the real business
    choice. The contract makes the choice explicit and checkable.
    """
    # Ledger ownership: one owner per canonical write root.
    roots: dict[str, list[str]] = defaultdict(list)
    for t in tasks:
        for p in t.get("write_paths") or []:
            r = _canonical_root(p)
            if r and t["task_id"] not in roots[r]:
                roots[r].append(t["task_id"])
    start_order = {s.get("start_id"): i for i, s in enumerate(starts)}
    task_order = {tid: i for i, tid in enumerate(t for s in starts for t in s.get("task_ids") or [])}
    owners = []
    graph = {tid: set(by_id[tid].get("depends_on") or []) for tid in by_id}
    for r, ids in sorted(roots.items()) if plan.get("auto_ledger_owners") is True else []:
        ids = sorted(ids, key=lambda x: (start_order.get(by_id[x].get("start_id"), 99), task_order.get(x, 9999)))
        # Pick an upstream member as owner: no path from it to another writer,
        # so adding consumer -> owner cannot create a cycle.
        owner = next((cand for cand in ids
                      if not any(_reachable(graph, cand, other) for other in ids if other != cand)), ids[0])
        consumers = [x for x in ids if x != owner]
        ordered = []
        for c in consumers:
            if _reachable(graph, c, owner) or _reachable(graph, owner, c):
                ordered.append(c)
                continue
            graph[c].add(owner)
            # cycle guard
            state = {}
            def visit(n):
                state[n] = 1
                for d in graph.get(n, []):
                    if state.get(d) == 1:
                        return False
                    if state.get(d, 0) == 0 and not visit(d):
                        return False
                state[n] = 2
                return True
            if not all(visit(n) for n in graph if state.get(n, 0) == 0):
                graph[c].discard(owner)
                warnings.append(f"ledger owner cycle skipped: {c} -> {owner} ({r})")
            else:
                ordered.append(c)
        srcs = by_id[owner].get("source_requirements") or by_id[owner].get("source_statement_ids") or []
        owners.append({"root": r, "owner_task": owner, "consumers": ordered,
                       "authority_source": ", ".join(str(x) for x in srcs[:3]),
                       "reason": "single authoritative writer for the canonical write root"})
    if plan.get("auto_ledger_owners") is True:
        plan["ledger_owners"] = owners
    elif not plan.get("ledger_owners"):
        plan["ledger_owners"] = []
    for tid, deps in graph.items():
        if tid in by_id:
            by_id[tid]["depends_on"] = sorted(deps)
            by_id[tid]["dependencies"] = sorted(deps)

    # Release contract: derive from the project's deployment stages; never
    # hardcode a reference package's G-RELEASE/G-PROD IDs.
    dep = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
    stages = [x for x in (dep.get("stages") or []) if isinstance(x, dict)]
    if str(dep.get("applicability") or "").upper() == "REQUIRED" and stages:
        order = []
        producer = None
        production_gate = None
        for stage in stages:
            sid = str(stage.get("stage_id") or "").upper()
            gid = str(stage.get("gate_id") or "")
            if gid:
                order.append("SYS-" + gid)
            if sid == "RELEASE":
                producer = "SYS-" + gid if gid else None
            if sid == "PRODUCTION_SMOKE" and gid:
                production_gate = gid
        if not producer and order:
            producer = order[-1]
        plan["release_contract"] = {
            "producer_task": producer,
            "order": order,
            "artifact": {"schema": "RELEASE_RECORD_V1", "path": "evidence/RELEASE.json",
                         "fields": ["release_id", "artifact_digest", "same_artifact",
                                    "authorization_ref", "rc_receipt", "go_no_go", "rollback"]},
            "authorization": {"required": True, "scope": "production_release",
                              "ref_field": "authorization_ref"},
            "production_gate": production_gate,
        }
    elif not plan.get("release_contract"):
        if str(dep.get("applicability") or "").upper() == "NOT_APPLICABLE":
            plan["release_contract"] = {"applicability": "NOT_APPLICABLE",
                                        "reason": dep.get("reason") or "deployment is N/A"}
        else:
            plan.pop("release_contract", None)
    for g in plan.get("system_gates") or []:
        gid = g.get("gate_id")
        if gid == "G-RC":
            g["required_evidence"] = [x for x in (g.get("required_evidence") or []) if x != "release_record"]
        if gid == "G-RELEASE":
            g["produces"] = "release_record"
            g["evidence_path"] = "evidence/RELEASE.json"
            g["required_evidence"] = list(dict.fromkeys((g.get("required_evidence") or []) + ["rc_receipt"]))
        if gid == "G-PROD":
            g["consumes"] = "release_record"
            g["requires_go_no_go"] = True
            g["required_evidence"] = list(dict.fromkeys((g.get("required_evidence") or []) + ["release_record"]))

    # Production obligations: MUSTs that require the production environment.
    obligations = []
    source_statements = []
    source_dir = root / "EXECUTION/SOURCE_INDEX" if root is not None else None
    if source_dir is not None and source_dir.is_dir():
        for index_path in sorted(source_dir.glob("*.json")):
            try:
                source_doc = json.loads(index_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(source_doc, dict):
                source_statements.extend(
                    st for st in source_doc.get("statements") or [] if isinstance(st, dict))
    # No derived-index fallback: production obligations come from SOURCE_INDEX.
    for st in source_statements:
        if str(st.get("class") or "").upper() != "MUST":
            continue
        text = str(st.get("text") or "")
        if any(w in text for w in ("生产环境", "真实支付", "真实用户", "线上", "实盘")):
            obligations.append({"statement_id": st.get("statement_id"),
                                "task_id": st.get("task_id"),
                                "production_gate": "G-PROD"})
    plan["production_obligations"] = obligations
    for g in plan.get("system_gates") or []:
        if g.get("gate_id") == "G-PROD":
            g["source_requirements"] = [o["statement_id"] for o in obligations] or ["SYSTEM"]
            generated = ("Production obligations " + ", ".join(o["statement_id"] for o in obligations) +
                         " are exercised on the same verified artifact with release authorization and readback.")
            if not str(g.get("oracle") or "").strip():
                g["oracle"] = generated
            else:
                g["production_policy"] = generated

    # Stage scope contract.
    for s in starts:
        s["stage_scope"] = {
            "objective": s.get("objective") or s.get("title"),
            "capabilities": sorted({str(by_id[x].get("group_key")) for x in (s.get("task_ids") or []) if x in by_id}),
            "task_ids": list(s.get("task_ids") or []),
            "close_evidence": [s.get("integration_acceptance_id")] if s.get("integration_acceptance_id") else [],
            "out_of_scope": list(s.get("out_of_scope") or []),
        }

    # Runner contract.
    if not isinstance(plan.get("runner_contract"), dict) or not plan.get("runner_contract"):
        plan["runner_contract"] = {"python": "pytest {path}", "node": "pnpm test {path}",
                                   "python_ext": [".py"], "node_ext": [".ts", ".tsx", ".js"],
                                   "source": "DEFAULT_FALLBACK"}

    # Contract registry: drop stale owner tasks when a registry exists.
    if root is not None and (root / "CURRENT_SPEC/CONTRACT_REGISTRY.json").is_file():
        reg_path = root / "CURRENT_SPEC/CONTRACT_REGISTRY.json"
        try:
            reg = json.loads(reg_path.read_text(encoding="utf-8"))
            live = set(by_id)
            for c in reg.get("contracts") or []:
                c["owner_tasks"] = [x for x in (c.get("owner_tasks") or []) if x in live]
            if write:
                reg_path.write_text(json.dumps(reg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception as exc:
            warnings.append(f"contract registry not rewritten: {exc}")



def write_plan(root: Path, plan: dict) -> None:
    (root / "ONEPACK_PLAN.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "EXECUTION/SOURCE_INDEX").mkdir(parents=True)
        (root / "EXECUTION/SOURCE_INDEX/product.json").write_text(json.dumps({
            "schema_version": "6.0", "source_id": "product", "kind": "PRD",
            "statements": [{"statement_id": "PC-1", "class": "MUST", "task_id": "T1",
                            "text": "A required result.", "case_ids": []}]
        }, ensure_ascii=False), encoding="utf-8")
        plan = {
            "tasks": [
                {"task_id": "T1", "start_id": "S1", "title": "one", "observable_outcome": "one result",
                 "status": "PLANNED", "test_paths": ["tests/t1.py"], "write_paths": ["src/t1/"],
                 "read_write_scope": ["src/t1/", "tests/t1.py"], "acceptance_ids": ["A-T1-P"],
                 "depends_on": [], "permissions": ["role"], "impact_profile": {"ui_surfaces": ["web"]},
                 "ux_journeys": [{"journey_id": "J-T1"}], "ux_decisions": [{"decision_id": "D-T1"}],
                 "quality_selection": [
                     {"technique": "A11Y_AUTOMATED", "decision": "NOT_APPLICABLE", "reason": "fixture"},
                     {"technique": "API_CONTRACT", "decision": "REQUIRED", "reason": "fixture", "case_ids": ["A-T1-P"]},
                 ],
                 "e2e_binding": {"mode": "REQUIRED_FOCUSED", "owner_task": "T1",
                                 "scenarios": ["fixture"], "browser_projects": ["chromium"],
                                 "cases": [{"case_id": "A-T1-E2E", "technique": "E2E_BEHAVIOR",
                                            "test_path": "tests/e2e/t1.spec.ts",
                                            "command": "pnpm playwright test tests/e2e/t1.spec.ts",
                                            "browser_project": "chromium",
                                            "assertion": "fixture journey", "required_artifacts": ["trace"]}]},
                 "form_friction_contract": None},
                {"task_id": "T2", "start_id": "S1", "title": "two", "observable_outcome": "two result",
                 "status": "PLANNED", "test_paths": ["tests/t2.py"], "write_paths": ["src/t1/"],
                 "read_write_scope": ["src/t1/", "tests/t2.py"], "acceptance_ids": ["A-T2-P"],
                 "depends_on": [], "impact_profile": {}, "permissions": []},
            ],
            "starts": [{"start_id": "S1", "title": "start one", "task_ids": ["T1", "T2"],
                        "objective": "start one", "depends_on": [], "dependencies": [],
                        "regression_scope": [], "integration_journeys": [], "shared_contracts": [],
                        "environments": ["local"], "risk": "medium", "out_of_scope": [],
                        "stage_gates": ["closed"], "stop_boundary": "STOP",
                        "required_stage_tests": []}],
            "acceptance": [{"acceptance_id": "A-T1-P", "task_id": "T1", "layer": "TASK_FOCUSED",
                            "first_run_due": "TASK", "command": "python -m pytest tests/t1.py",
                            "oracle": "readback", "required_artifacts": ["junit"]},
                           {"acceptance_id": "A-T2-P", "task_id": "T2", "layer": "TASK_FOCUSED",
                            "first_run_due": "TASK", "command": "python -m pytest tests/t2.py",
                            "oracle": "readback", "required_artifacts": ["junit"]}],
            "coverage": [{"source_id": "PC-1", "task_id": "T1", "case_ids": ["A-T1-P"]}],
            "system_gates": [],
            "per_must_gates": True,
        }
        harden(plan, root)
        ids = {a["acceptance_id"] for a in plan["acceptance"]}
        before = len(plan["acceptance"])
        harden(plan, root)
        idempotent = len(plan["acceptance"]) == before
        gate_t1 = next((a for a in plan["acceptance"] if a.get("acceptance_id") == "A-T1-P"), {})
        gate_m1 = next((a for a in plan["acceptance"]
                        if a.get("statement_id") == "PC-1"), {})
        # The same gate derivation reads the canonical SOURCE_INDEX; there is
        # no derived-index fallback left.
        plan["acceptance"] = [a for a in plan["acceptance"]
                              if a.get("statement_id") != "PC-1"]
        harden(plan, root)
        source_gate = next((a for a in plan["acceptance"]
                            if a.get("statement_id") == "PC-1"), {})
        checks = {
            "per_must": bool(gate_m1.get("acceptance_id")) and str(
                gate_m1.get("acceptance_id")).startswith("A-T1-M-"),
            "source_index": source_gate.get("source_key") == "product",
            "artifact_filter": ("contract_report" in (gate_t1.get("required_artifacts") or [])
                                and "axe_report" not in (gate_t1.get("required_artifacts") or [])
                                and "contract_report" not in (gate_m1.get("required_artifacts") or [])),
            "e2e_case": "A-T1-E2E" in ids and any("t1.spec.ts" in str(a.get("command", ""))
                                                  for a in plan["acceptance"] if a.get("acceptance_id") == "A-T1-E2E"),
            "start_int": "A-S1-INT" in ids and plan["starts"][0].get("integration_acceptance_id") == "A-S1-INT",
            "test_paths": all(any(str(p) in str(a.get("command", "")) for a in plan["acceptance"] if a.get("task_id") == t["task_id"])
                              for t in plan["tasks"] for p in (t.get("test_paths") or [])),
            "release_gates": {"G-LOCAL-FRESH", "G-MIGRATION-RECOVERY", "G-RELEASE"} <= {g["gate_id"] for g in plan["system_gates"]},
            "dep_projection": plan["tasks"][0].get("dependencies") == plan["tasks"][0].get("depends_on"),
            "write_serialized": "T1" in (plan["tasks"][1].get("depends_on") or []),
            "idempotent": idempotent,
        }
        ok = all(checks.values())
        print(json.dumps({"result": "PASS" if ok else "FAIL", "checks": checks}, ensure_ascii=False))
        return 0 if ok else 1


if __name__ == "__main__":
    import sys
    if "--self-test" in sys.argv:
        raise SystemExit(self_test())
    raise SystemExit("use --self-test")
