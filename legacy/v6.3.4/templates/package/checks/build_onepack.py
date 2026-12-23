#!/usr/bin/env python3
"""Compile ONEPACK_PLAN.json into a one-pack construction package.

The package is a handoff artifact: all acceptance is NOT_RUN/UNCOVERED. It
contains the effective plan, START/Task contexts, state, contracts placeholders,
the generic onepack runner, and a manifest. It does not implement the product.

Usage:
  python3 -I checks/build_onepack.py --root . --write
  python3 -I checks/build_onepack.py --root . --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_plan  # noqa: E402
import build_prd_index  # noqa: E402
import build_source_index  # noqa: E402
import path_safety  # noqa: E402
import onepack  # noqa: E402
import quality_rules  # noqa: E402
import derivation  # noqa: E402
import gspec  # noqa: E402
import package_docs  # noqa: E402
import package_hardening  # noqa: E402
import finalize_package  # noqa: E402
import source_registry_v6  # noqa: E402
try:  # optional execution-layer modules; keep old package-local copies usable
    import execution_contract  # noqa: E402
    import impact_contract  # noqa: E402
    import mode_route  # noqa: E402
except ImportError:  # pragma: no cover - compatibility path for older copies
    execution_contract = impact_contract = mode_route = None


def legacy_build_problem(plan: dict) -> str:
    """A historical plan is evidence, not a build target."""
    if isinstance(plan, dict) and plan.get("legacy") is True:
        return "LEGACY_PACKAGE_READ_ONLY: historical plans cannot be rebuilt; use SOURCE_INDEX"
    return ""


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def source_index_for(root: Path, kind: str) -> tuple[str, Path | None, dict | None]:
    folder = root / "EXECUTION/SOURCE_INDEX"
    if not folder.is_dir():
        return "", None, None
    for path in sorted(folder.glob("*.json")):
        try:
            doc = load(path)
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        if str(doc.get("kind") or "PRD").upper() != kind:
            continue
        return str(doc.get("source_id") or path.stem), path, doc
    return "", None, None


def load_source_registry(root: Path) -> tuple[dict, object]:
    """Return the v6 registry. There is no pre-index registry branch."""
    path = root / "EXECUTION/SOURCE_REGISTRY.json"
    registry = (source_registry_v6.load(path) if path.is_file()
                else source_registry_v6.synthesize(root))
    if not isinstance(registry, dict):
        registry = source_registry_v6.synthesize(root)
    return registry, source_registry_v6


def write_json(p: Path, data, root: Path | None = None):
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if root is not None:
        path_safety.write_text(root, p, text)
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def sha_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _int(value, default: int) -> int:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not (number == number and abs(number) != float("inf")):
        return default
    return int(number)


def _float(value, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not (number == number and abs(number) != float("inf")):
        return default
    return number


def as_text(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, list):
        return ", ".join(str(x) for x in value) if value else "-"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value) or "-"


def md_cell(value) -> str:
    return str(value if value is not None else "-").replace("|", "\\|").replace("\n", " ").strip() or "-"


def coverage_binding_doc(plan: dict, plan_digest: str) -> dict:
    """The statement→Task/case/gate view consumed by verify and audit."""
    accepted = [a for a in (plan.get("acceptance") or []) if isinstance(a, dict)]
    generated: dict[str, list[str]] = {}
    for gate in accepted:
        sid = str(gate.get("statement_id") or "")
        if sid and gate.get("generated_by"):
            generated.setdefault(sid, []).append(str(gate.get("acceptance_id")))
    rows = []
    for row in plan.get("coverage") or []:
        if not isinstance(row, dict):
            continue
        sid = str(row.get("source_id") or "")
        cases = [str(c) for c in (row.get("case_ids") or [])]
        gate_ids = sorted(set(generated.get(sid, [])) | {c for c in cases if c})
        rows.append({
            "source_key": str(row.get("source_key") or "prd"),
            "source_kind": str(row.get("source_kind") or "PRD"),
            "statement_id": sid,
            "class": str(row.get("class") or ""),
            "statement_sha256": sha_text(str(row.get("statement") or "")),
            "task_id": row.get("task_id"),
            "start_id": row.get("start_id"),
            "gate_ids": gate_ids,
            "generated_gate_ids": sorted(generated.get(sid, [])),
            "case_ids": cases,
        })
    return {
        "schema_version": "1.0", "plan_digest": plan_digest,
        "source_mode": str(plan.get("source_mode") or "PRD_ONLY").upper(),
        "bindings": rows,
        "counts": {"bindings": len(rows),
                   "gated": sum(1 for r in rows if r["gate_ids"])},
    }


def acceptance_gate_lines(task: dict) -> str:
    gates = task.get("acceptance_gates") or []
    if not gates:
        return "- (no acceptance gate resolved)"
    lines = []
    structured = str(task.get("tdd_case_policy") or "OFF").upper() != "OFF"
    for g in gates:
        aid = g.get("gate_id") or g.get("acceptance_id") or "?"
        lines.append(
            f"- `{aid}` — layer={g.get('layer') or '-'}, due={g.get('first_run_due') or '-'}, "
            f"command=`{md_cell(g.get('command'))}`"
        )
        lines.append(f"  - oracle: {md_cell(g.get('oracle'))}")
        lines.append(f"  - required artifacts: {as_text(g.get('required_artifacts'))}")
        if g.get("conditional_artifacts"):
            lines.append(f"  - conditional artifacts: {as_text(g.get('conditional_artifacts'))}")
        statement_ids = [str(x) for x in (g.get("statement_ids") or [])]
        if g.get("statement_id"):
            statement_ids.append(str(g.get("statement_id")))
        if statement_ids:
            links = ", ".join(
                f"[{sid}](../../CURRENT_SPEC/PRD_INDEX.md{_prd_anchor(sid)})"
                for sid in statement_ids)
            lines.append(f"  - PRD trace: {links}")
        lines.append("  - ledger: [EXECUTION/ACCEPTANCE.json](../../EXECUTION/ACCEPTANCE.json)")
        if not structured:
            continue
        for key in ("negative", "db_assertions", "readback", "expected_http",
                    "expected_errors", "fixtures", "replay", "concurrency",
                    "ledger_assertions", "provider_failure", "statement_ids",
                    "operation_ids", "layers"):
            value = g.get(key)
            if value:
                lines.append(f"  - {key}: {md_cell(as_text(value))}")
    return "\n".join(lines)


def make_handoff_contract(start: dict, next_start_id: str | None,
                          next_legal_entries: list[str] | None = None) -> dict:
    """One explicit close/handoff contract per START.

    This is a package-stage contract, not execution evidence: it says what must
    be true before the START may STOP and what the next session may enter.
    """
    sid = start["start_id"]
    deps = list(start.get("depends_on") or [])
    integration = start.get("integration_acceptance_id")
    close_requires = [
        "all included Tasks DONE with their own evidence",
        f"{integration} PASS" if integration else "START integration acceptance PASS",
        "stage tests and regression scope PASS, or factual limitations recorded",
        "START verdict recorded",
        "cognition receipt for this START is RELIABLE for the current brief",
        "state/STATE.json and HANDOFF.json advanced",
    ]
    return {
        "schema_version": "1.0",
        "handoff_id": f"{sid}-HANDOFF",
        "from_start": sid,
        "to_start": next_start_id,
        "predecessor_starts": deps,
        "entry_requires": [f"{dep} CLOSED_DONE" for dep in deps] + ["USER authorization covers this START"],
        "close_requires": close_requires,
        "resume_point": "state/STATE.json",
        "stop_boundary": start.get("stop_boundary") or "Complete this START; STOP; do not auto-advance.",
        "next_legal_entries": list(next_legal_entries or ([next_start_id] if next_start_id else [])),
        "next_legal_entry": (next_legal_entries[0] if next_legal_entries else next_start_id) or "RELEASE_OR_HOLD",
        "no_auto_advance": True,
    }


def _prd_anchor(statement_id: str) -> str:
    sid = str(statement_id or "").lower().replace("_", "-")
    return "#" + sid if sid.startswith("req-") else "#req-" + sid


def _source_clauses(prd_index: dict | None, ids) -> str:
    if not isinstance(prd_index, dict):
        return ""
    by_id = {str(s.get("statement_id")): s for s in (prd_index.get("statements") or [])
             if isinstance(s, dict)}
    lines = []
    for sid in ids or []:
        row = by_id.get(str(sid))
        if not row:
            continue
        locator = str(row.get("source_locator") or "")
        source = ""
        match = re.match(r"^(?P<path>.+?)#L(?P<start>\d+)(?:-L(?P<end>\d+))?$", locator)
        if match:
            anchor = f"L{match.group('start')}"
            if match.group("end"):
                anchor += f"-L{match.group('end')}"
            source = f" — [{Path(match.group('path')).name}#L{match.group('start')}]({'../../' + match.group('path')}{'#' + anchor})"
        lines.append(f"- `{sid}` ({row.get('class') or '?'}) — {row.get('text') or ''}{source}")
    return "\n".join(lines)


def start_md(start: dict, prd_index: dict | None = None) -> str:
    tasks = "\n".join(
        f"- [`{t}`](../tasks/{t}.md)" for t in start.get("task_ids") or []) or "- (none)"
    integration = start.get("integration_gate") if isinstance(start.get("integration_gate"), dict) else {}
    integration_text = "No integration gate recorded."
    if integration:
        gid = integration.get("acceptance_id") or integration.get("gate_id") or "-"
        integration_text = (
            f"`{gid}` — layer={integration.get('layer') or '-'}, "
            f"due={integration.get('first_run_due') or '-'}\n\n"
            f"- oracle: {integration.get('oracle') or '-'}\n"
            f"- command: `{integration.get('command') or '-'}`\n"
            f"- required artifacts: {as_text(integration.get('required_artifacts'))}\n"
            f"- trace: [source index](../../EXECUTION/SOURCE_INDEX/) · "
            f"[ACCEPTANCE](../../EXECUTION/ACCEPTANCE.json)\n")
    gates = start.get("stage_gates") or start.get("gates") or start.get("pass_conditions") or []
    gates_text = "\n".join(f"- {g}" for g in gates) or "- (no explicit gates)"
    return f"""# {start['start_id']} — {start.get('objective') or start.get('title') or start.get('name') or start['start_id']}

> Generated START input contract. Complete only this START; then STOP and hand off.

## Objective
{start.get('objective') or start.get('title') or start.get('name') or start['start_id']}

## Included tasks
{tasks}

## Dependencies
{as_text(start.get('dependencies') or start.get('depends_on'))}

## Integration acceptance
{integration_text}

## Regression scope
{as_text(start.get('regression_scope'))}
{("- N/A reason: " + str(start.get('regression_na_reason'))) if start.get('regression_na_reason') else ""}

## Integration journeys
{as_text(start.get('integration_journeys'))}

## Shared contracts
{as_text(start.get('shared_contracts'))}

## Environments
{as_text(start.get('environments'))}

## Risk
{as_text(start.get('risk'))}

## Out of scope
{as_text(start.get('out_of_scope'))}

## Stage gates
{gates_text}

## Stop boundary
{start.get('stop_boundary') or 'Complete this START; STOP; do not auto-advance to the next START.'}

## Handoff contract
- handoff id: {start.get('handoff_contract', {}).get('handoff_id') or '-'}
- next legal entry: {start.get('handoff_contract', {}).get('next_legal_entry') or '-'}
- next legal entries: {as_text(start.get('handoff_contract', {}).get('next_legal_entries'))}
- resume point: {start.get('handoff_contract', {}).get('resume_point') or 'state/STATE.json'}
- close requires:
{chr(10).join('- ' + x for x in (start.get('handoff_contract', {}).get('close_requires') or [])) or '- (none)'}

## Required stage tests
{as_text(start.get('required_stage_tests'))}

## Where to look
- [PRD trace index](../../CURRENT_SPEC/PRD_INDEX.md)
- [compiled plan](../../ONEPACK_PLAN.json) · [acceptance](../../EXECUTION/ACCEPTANCE.json)
- [handoff](../../HANDOFF.md) · [state](../../state/STATE.json)
- [package index](../../PACKAGE_INDEX.md) · [document graph](../../DOCUMENT_GRAPH.json)
"""


def quality_lines(value) -> str:
    if not isinstance(value, list) or not value:
        return "-"
    lines = []
    for q in value:
        if not isinstance(q, dict):
            lines.append(f"  - {q}")
            continue
        tech = q.get("technique") or "?"
        decision = q.get("decision") or "?"
        reason = q.get("reason") or ""
        dims = ", ".join(q.get("dimensions") or [])
        faces = ", ".join(q.get("visual_faces") or [])
        extra = []
        if dims:
            extra.append(f"dims: {dims}")
        if faces:
            extra.append(f"visual: {faces}")
        suffix = f" [{'; '.join(extra)}]" if extra else ""
        lines.append(f"  - {tech}: {decision} — {reason}{suffix}")
    return "\n".join(lines)


def impact_text(value) -> str:
    if not isinstance(value, dict) or not value:
        return "-"
    return ", ".join(f"{k}={v}" for k, v in value.items())


def e2e_binding_lines(task: dict) -> str:
    binding = task.get("e2e_binding") if isinstance(task.get("e2e_binding"), dict) else {}
    if not binding:
        return "- (none)"
    lines = [
        f"- mode: {binding.get('mode') or '-'}",
        f"- owner: {binding.get('owner_task') or '-'}",
        f"- deferred_to: {as_text(binding.get('deferred_to'))}",
        f"- scenarios: {as_text(binding.get('scenarios'))}",
        f"- browser projects: {as_text(binding.get('browser_projects'))}",
        f"- journey ids: {as_text(binding.get('journey_ids'))}",
        f"- reason: {binding.get('reason') or '-'}",
    ]
    if binding.get("service_acceptance_id"):
        lines.append(f"- service acceptance before UI handoff: {binding['service_acceptance_id']}")
    cases = [c for c in (binding.get("cases") or []) if isinstance(c, dict)]
    if cases:
        lines.append("- cases:")
        for c in cases:
            lines.append(
                f"  - `{c.get('case_id') or '?'}` technique={c.get('technique') or '-'} "
                f"browser={c.get('browser_project') or '-'} test=`{c.get('test_path') or '-'}`"
            )
            if c.get("command"):
                lines.append(f"    - command: `{c.get('command')}`")
            if c.get("assertion"):
                lines.append(f"    - assertion: {c.get('assertion')}")
            if c.get("required_artifacts"):
                lines.append(f"    - artifacts: {as_text(c.get('required_artifacts'))}")
    return "\n".join(lines)


def tdd_case_lines(task: dict) -> str:
    cases = task.get("test_matrix") or []
    behaviors = [b for b in (task.get("behaviors") or []) if isinstance(b, dict)]
    lines: list[str] = []
    if behaviors:
        lines += ["## Behaviors (one TDD cycle each)",
                  "| behavior | derivation | outcome | test node | covers | negatives |",
                  "|---|---|---|---|---|---|"]
        for behavior in behaviors:
            test = behavior.get("test") if isinstance(behavior.get("test"), dict) else {}
            lines.append(
                f"| `{md_cell(behavior.get('behavior_id'))}` | "
                f"`{md_cell(behavior.get('derivation_id') or '-')}` | "
                f"{md_cell(behavior.get('behavior') or '-')} | "
                f"`{md_cell(test.get('node') or test.get('file') or '-')}` | "
                f"{md_cell(as_text(behavior.get('covers')))} | "
                f"{behavior.get('negative_count') or 0} |")
        lines.append("")
    if cases:
        lines += ["## TDD behavior cases",
                  "| case | covers | test node | expected | artifacts |",
                  "|---|---|---|---|---|"]
        for case in cases:
            if not isinstance(case, dict):
                continue
            test = case.get("test") if isinstance(case.get("test"), dict) else {}
            expected = case.get("expected") if isinstance(case.get("expected"), dict) else {}
            lines.append(
                f"| `{md_cell(case.get('case_id'))}` | {md_cell(as_text(case.get('covers')))} | "
                f"`{md_cell(test.get('node') or test.get('file') or '-')}` | "
                f"{md_cell(as_text(expected))} | {md_cell(as_text(case.get('artifacts')))} |")
    if not lines:
        return ""
    return "\n".join(lines) + "\n\n"


def task_md(task: dict, prd_index: dict | None = None) -> str:
    tdd_line = (f"- tdd cases: {as_text(task.get('tdd_cases'))}\n"
                if task.get("tdd_cases") else "")
    tdd_block = tdd_case_lines(task)
    clause_text = _source_clauses(prd_index, task.get("source_requirements"))
    source_block = f"## Source clauses\n{clause_text}\n\n" if clause_text else ""
    return f"""# {task['task_id']} — {task.get('title') or task['task_id']}

- START: `{task.get('start_id')}`
- status: `{task.get('status') or 'PLANNED'}`
- source requirements: {as_text(task.get('source_requirements') or task.get('source_refs'))}
- user jobs: {as_text(task.get('user_jobs'))}
- observable outcome: {task.get('observable_outcome') or '-'}
- slice basis: {task.get('slice_basis') or '-'}
- domain objects: {as_text(task.get('domain_objects'))}
- states: {as_text(task.get('states'))}
- permissions: {as_text(task.get('permissions'))}
- dependencies: {as_text(task.get('dependencies') or task.get('depends_on'))}
- read/write scope: {as_text(task.get('write_paths') or task.get('read_write_scope') or task.get('write_scopes'))}
- test paths: {as_text(task.get('test_paths'))}
- acceptance IDs: {as_text(task.get('acceptance_ids'))}
- acceptance invariants: {as_text(task.get('acceptance_invariants'))}
- design/architecture decisions: {as_text(task.get('design_and_architecture_decisions'))}
- affected layers: {as_text(task.get('affected_layers'))}
- external capability plan: {as_text(task.get('external_capability_plan'))}
- capability decision: {as_text(task.get('capability_decision'))}
- specialist review plan: {as_text(task.get('specialist_review_plan'))}
- provider IDs: {as_text(task.get('provider_ids'))}
- route IDs: {as_text(task.get('route_ids'))}
- page IDs: {as_text(task.get('page_ids'))}
- journey IDs: {as_text(task.get('journey_ids'))}
- design system: {as_text(task.get('design_system_id'))}
- tokens ref: {as_text(task.get('tokens_ref'))}
- component refs: {as_text(task.get('component_refs'))}
- TDD/equivalent check: {as_text(task.get('TDD_or_equivalent_check'))}
{tdd_line}- formal test plan: {as_text(task.get('test_paths') or task.get('formal_test_plan'))}
- focused E2E / N/A reason: {as_text(task.get('focused_E2E_or_NA_reason'))}
- regression risk: {as_text(task.get('regression_risk'))}
- reviewer independence: {as_text(task.get('reviewer_independence'))}
- review roles: {as_text(task.get('review_roles'))}
- environment / permission: {as_text(task.get('environment_permission'))}
- rollback / recovery: {as_text(task.get('rollback_or_recovery'))}
- evidence destination: {as_text(task.get('evidence_destination'))}
- impact profile: {impact_text(task.get('impact_profile'))}
- quality selection:
{quality_lines(task.get('quality_selection'))}
- UX journeys: {as_text(task.get('ux_journeys'))}
- UX decisions: {as_text(task.get('ux_decisions'))}
- design baseline: {as_text(task.get('design_baseline_id'))}
- design baseline N/A reason: {as_text(task.get('design_baseline_na_reason'))}
- prototype refs: {as_text(task.get('prototype_refs'))}
- form friction contract: {as_text(task.get('form_friction_contract'))}
- form friction N/A reason: {as_text(task.get('form_friction_na_reason'))}

{source_block}## E2E binding
{e2e_binding_lines(task)}

## Acceptance gates
{acceptance_gate_lines(task)}
All package-stage acceptance is `NOT_RUN`; run these exact gates and write their evidence.

{tdd_block}## Task close
- RED evidence: record the failing test/case before implementation.
- GREEN evidence: run every required gate above; record command, candidate tree and artifacts under {as_text(task.get('evidence_destination'))}.
- REFACTOR check: keep the same behavior and rerun the required gates.
- Review: {as_text(task.get('reviewer_independence'))}; do not self-approve.
- Rollback: {as_text(task.get('rollback_or_recovery'))}.
- Handoff: update `EXECUTION/TASKS.json`; do not advance the START until its `handoff_contract.close_requires` is satisfied.

## Commands
```bash
python3 -I scripts/onepack.py run task-begin --task {task['task_id']} --write
python3 -I scripts/onepack.py run task-freeze --task {task['task_id']} --write
python3 -I scripts/onepack.py evidence tdd-suite --task {task['task_id']} --phase red --command <CMD> --test-file <FILE> --case-node <GATE>=<FILE>::<NODE> --write
python3 -I scripts/onepack.py evidence tdd-suite --task {task['task_id']} --phase green --command <CMD> --test-file <FILE> --case-node <GATE>=<FILE>::<NODE> --write
python3 -I scripts/onepack.py evidence run --task {task['task_id']} --case <GATE> --command <CMD> --artifact <PATH> --candidate <FROZEN> --write
python3 -I scripts/onepack.py run task-review --task {task['task_id']} --role A --verdict PASS --reviewer <CTX-A> --host-call-ref <REF-A> --write
python3 -I scripts/onepack.py run task-review --task {task['task_id']} --role B --verdict PASS --reviewer <CTX-B> --host-call-ref <REF-B> --write
python3 -I scripts/onepack.py run task-precommit --task {task['task_id']} --write
python3 -I scripts/onepack.py run task-commit --task {task['task_id']} --sha "$(git rev-parse HEAD)" --write
python3 -I scripts/onepack.py run task-done --task {task['task_id']} --write
```

## Rule
Do not claim DONE without real tests, independent review, a frozen candidate and evidence.

## Where to look
- [PRD trace index](../../CURRENT_SPEC/PRD_INDEX.md)
- [compiled plan](../../ONEPACK_PLAN.json) · [acceptance](../../EXECUTION/ACCEPTANCE.json)
- [evidence index](../../EXECUTION/EVIDENCE_INDEX.json) · [handoff](../../HANDOFF.md)
- [START context](../starts/{task.get('start_id')}.md) · [package index](../../PACKAGE_INDEX.md)
"""


def normalize_provider(provider: dict) -> dict:
    """Keep provider declarations explicit; safe defaults never fake success."""
    out = dict(provider)
    out["provider_id"] = out.get("provider_id") or out.get("id")
    out.setdefault("development_mode", "UNSPECIFIED")
    out.setdefault("client_status", "UNSPECIFIED")
    out.setdefault("credential_source", "UNSPECIFIED")
    out.setdefault("configuration_status", "NOT_CONFIGURED")
    out.setdefault("production_mode", "NOT_CONFIGURED")
    out.setdefault("runtime_fallback", "FAIL_CLOSED")
    out.setdefault("mock_in_runtime", False)
    out.setdefault("contract_test", None)
    out.setdefault("task_ids", [])
    return out


def enrich_task(task: dict, autofill: bool = False) -> dict:
    """Return the Task view that both the context file and the ledger use.

    The executing agent reads construction/tasks/<id>.md; it must see the same
    impact profile, quality selection and focused-E2E default that onepack
    verifies in effective-plan.json. Quality decisions belong to the planner;
    only an explicit `quality_autofill: true` fills SPEC_DEFAULT entries.
    """
    impact = quality_rules.default_impact(task)
    base = {**task, "impact_profile": impact}
    selected = list(task.get("quality_selection") or [])
    if autofill:
        selected = quality_rules.fill_quality(base)
    quality = quality_rules.enrich_quality({**base, "quality_selection": selected})
    binding = task.get("e2e_binding") if isinstance(task.get("e2e_binding"), dict) else {}
    mode = str(binding.get("mode") or "").upper()
    focused = task.get("focused_E2E_or_NA_reason")
    if not focused:
        if mode == "REQUIRED_FOCUSED":
            focused = "REQUIRED_FOCUSED: explicit E2E cases"
        elif mode == "DEFERRED_TO_SURFACE":
            focused = "DEFERRED_TO_SURFACE: " + ", ".join(str(x) for x in (binding.get("deferred_to") or []))
        elif mode == "NOT_APPLICABLE":
            focused = "NOT_APPLICABLE: " + str(binding.get("reason") or "no browser surface")
    formal_plan = task.get("formal_test_plan") or task.get("test_paths")
    return {**task, "impact_profile": impact, "quality_selection": quality,
            "e2e_binding": binding or None,
            "focused_E2E_or_NA_reason": focused, "formal_test_plan": formal_plan}


SECRET_KEY_RE = __import__("re").compile(r"(api[_-]?key|secret|token|password|credential)", __import__("re").I)


def secret_material_paths(value, path="plan"):
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            key_s = str(key)
            allowed_keys = {"secret_paths", "credential_source", "credential_status",
                            "credential_env", "credential_ref", "secret_ref"}
            if (SECRET_KEY_RE.search(key_s) and key_s.lower() not in allowed_keys
                    and not key_s.lower().endswith(("_ref", "_path", "_env", "_name"))):
                if item not in (None, "", [], {}):
                    found.append(f"{path}.{key_s}")
            found.extend(secret_material_paths(item, f"{path}.{key_s}"))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            found.extend(secret_material_paths(item, f"{path}[{i}]"))
    return found


def canonical_digest(value) -> str:
    return "sha256:" + hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8")).hexdigest()


MIGRATION_FIELDS = ("start_id", "title", "write_paths", "test_paths", "acceptance_ids",
                    "depends_on", "source_requirements", "user_jobs", "observable_outcome",
                    "slice_basis", "read_write_scope", "acceptance_invariants", "affected_layers",
                    "permissions", "quality_selection", "e2e_binding", "provider_ids", "route_ids",
                    "design_system_id", "tokens_ref", "component_refs", "design_baseline_id",
                    "page_ids", "journey_ids", "impact_profile", "capability_decision",
                    "specialist_review_plan", "review_roles")
TDD_MIGRATION_FIELDS = ("tdd_cases", "tdd_case_policy", "test_matrix")


def task_signature(task: dict) -> dict:
    sig = {k: task.get(k) for k in MIGRATION_FIELDS if k in task}
    for key in TDD_MIGRATION_FIELDS:
        if key in task:
            sig[key] = task.get(key)
    return sig


def plan_signatures(plan: dict) -> dict:
    sigs = {str(t.get("task_id")): task_signature(t)
            for t in (plan.get("tasks") or []) if isinstance(t, dict) and t.get("task_id")}
    system_gate_ids = {str(g.get("gate_id")) for g in plan.get("system_gates") or []
                       if isinstance(g, dict) and g.get("gate_id")}
    start_ids = {str(s.get("start_id")) for s in plan.get("starts") or []
                 if isinstance(s, dict) and s.get("start_id")}
    start_ids.add("START_SYSTEM_VERIFY")
    if plan.get("system_start_id"):
        start_ids.add(str(plan.get("system_start_id")))
    for gate in plan.get("system_gates") or []:
        if isinstance(gate, dict) and gate.get("gate_id"):
            gid = str(gate["gate_id"])
            sigs["SYS-" + gid] = ({"system_gate": gid, "generated": True}
                                  if plan.get("legacy") is True else
                                  {"generated": True,
                                   "system_gate": {k: v for k, v in gate.items()
                                                   if k not in {"generated_by"}}})
    legacy = plan.get("legacy") is True
    acceptance_fields = tuple(dict.fromkeys((
        ("task_id", "task_ids", "layer", "command", "oracle",
         "required_artifacts", "source_requirements") if legacy else
        ("task_id", "task_ids", "layer", "command", "oracle", "required_artifacts",
         "source_requirements", "negative", "db_assertions", "readback", "expected_http",
         "expected_errors", "fixtures", "replay", "concurrency", "ledger_assertions",
         "provider_failure", "statement_ids", "statement_id", "operation_ids", "layers",
         "technique", "browser_project", "test_path", "test", "oracle_type", "page_id")
    )))
    for gate in plan.get("acceptance") or []:
        if not isinstance(gate, dict) or not gate.get("acceptance_id"):
            continue
        aid = str(gate["acceptance_id"])
        signature = {"acceptance": ({k: gate.get(k) for k in acceptance_fields}
                                    if legacy else
                                    {k: gate.get(k) for k in acceptance_fields if k in gate})}
        if aid.startswith("A-SYS-"):
            materialized = gate.get("generated_by") and aid[len("A-SYS-"):] in system_gate_ids
        elif aid.startswith("A-START_") and aid.endswith("-INT"):
            materialized = (gate.get("generated_by")
                            and aid[len("A-"):-len("-INT")] in start_ids)
        else:
            materialized = bool(gate.get("generated_by"))
        if materialized:
            signature["generated"] = True
            if aid.startswith("A-SYS-"):
                signature["system_gate"] = aid[len("A-SYS-"):]
            elif aid.startswith("A-START_") and aid.endswith("-INT"):
                signature["start"] = aid[len("A-"):-len("-INT")]
        sigs["ACCEPTANCE:" + aid] = signature
    for row in plan.get("coverage") or []:
        if isinstance(row, dict):
            key = "COVERAGE:" + str(row.get("source_id")) + ":" + str(row.get("task_id"))
            signature = {"coverage": {k: row.get(k) for k in
                                      ("source_id", "task_id", "case_ids", "statement",
                                       "start_id")}}
            if (str(row.get("task_id") or "").startswith("SYS-")
                    or row.get("generated_by")):
                signature["generated"] = True
            sigs[key] = signature
    if not legacy:
        for stage in plan.get("starts") or []:
            scope = stage.get("stage_scope") or {}
            if isinstance(scope, dict) and scope.get("separate_client_source_id"):
                sigs["CONTRACT:separate-client:" + str(stage.get("start_id"))] = {
                    "source_id": scope["separate_client_source_id"],
                    "acceptance_id": stage.get("integration_acceptance_id"),
                    "journeys": stage.get("integration_journeys") or [],
                }
        for name in ("deployment_contract", "release_contract", "provider_contract",
                     "runtime_data_policy", "journey_registry", "e2e_harness"):
            value = plan.get(name)
            if value:
                sigs["CONTRACT:" + name] = {"contract": name, "value": value}
    return sigs


def signature_compare_fields(old_sigs: dict, marker=None) -> set[str]:
    """Fields the frozen snapshot actually tracked.

    A build records its MIGRATION_FIELDS list as `signature_fields`. Older
    builds did not, so their tracked set is the union of the keys present in
    the frozen task signatures. Newly tracked fields must not make an
    unchanged Task look modified during an upgrade.
    """
    if isinstance(marker, list) and marker:
        return {str(x) for x in marker}
    fields = set()
    for key, sig in (old_sigs or {}).items():
        if (isinstance(sig, dict) and not sig.get("generated")
                and not str(key).startswith(("ACCEPTANCE:", "COVERAGE:", "SYS-"))):
            fields.update(str(k) for k in sig)
    return fields


def _restrict_signature(sig, fields):
    if not isinstance(sig, dict):
        return {}
    return {k: v for k, v in sig.items() if k in fields}


def migration_diff(old_sigs: dict, new_sigs: dict, compare_fields=None) -> dict:
    def generated(value) -> bool:
        return isinstance(value, dict) and value.get("generated") is True

    old = {str(k): v for k, v in (old_sigs or {}).items() if str(k)}
    new = {str(k): v for k, v in (new_sigs or {}).items() if str(k)}
    old_tasks = {k: v for k, v in old.items() if not generated(v)}
    new_tasks = {k: v for k, v in new.items() if not generated(v)}
    old_generated = {k: v for k, v in old.items() if generated(v)}
    new_generated = {k: v for k, v in new.items() if generated(v)}

    def compared(key, sig):
        if str(key).startswith("CONTRACT:"):
            return sig
        return _restrict_signature(sig, compare_fields) if compare_fields is not None else sig

    old_compared = {k: compared(k, v) for k, v in old_tasks.items()}
    new_compared = {k: compared(k, v) for k, v in new_tasks.items()}
    # One-sided generated gates: a new acceptance/system gate must be
    # declared, but a generated gate present only in the frozen snapshot is a
    # materialization artifact (A-SYS-*), not a user removal. A one-sided
    # system-gate key is a real system_gates change and must be declared.
    added = sorted(set(new_tasks) - set(old_tasks)
                   | {k for k in set(new_generated) - set(old_generated)
                      if str(k).startswith(("SYS-", "ACCEPTANCE:"))})
    removed_generated = {k for k in set(old_generated) - set(new_generated)
                         if str(k).startswith("SYS-")
                         or (str(k).startswith("ACCEPTANCE:")
                             and not (old_generated[k].get("system_gate")
                                      or old_generated[k].get("start")))}
    removed = sorted(set(old_tasks) - set(new_tasks) | removed_generated)
    modified = sorted(tid for tid in set(old_compared) & set(new_compared)
                      if old_compared[tid] != new_compared[tid])
    # A generated gate that exists in both snapshots is still compared; a
    # generated gate only in the frozen snapshot is a materialization artifact,
    # not a user removal.
    modified += sorted(k for k in set(old_generated) & set(new_generated)
                       if old_generated[k] != new_generated[k])
    preserved = sorted(tid for tid in set(old_tasks) & set(new_tasks) - set(modified)
                       if not str(tid).startswith(("ACCEPTANCE:", "COVERAGE:", "SYS-", "CONTRACT:")))
    return {"added": added, "removed": removed, "modified": sorted(set(modified)),
            "preserved_task_ids": preserved}


def migration_field_changes(old_sigs: dict, new_sigs: dict, modified: list[str],
                            compare_fields=None, extra_fields=None,
                            old_tasks: dict | None = None,
                            new_tasks: dict | None = None) -> dict:
    changes = {}
    extra_fields = extra_fields or {}
    old_tasks = old_tasks or {}
    new_tasks = new_tasks or {}
    for tid in modified:
        if str(tid).startswith(("ACCEPTANCE:", "COVERAGE:", "SYS-")):
            continue
        old = old_sigs.get(tid) if isinstance(old_sigs.get(tid), dict) else {}
        new = new_sigs.get(tid) if isinstance(new_sigs.get(tid), dict) else {}
        keys = set(old) | set(new)
        if compare_fields is not None:
            keys &= compare_fields
        fields = sorted(k for k in keys if old.get(k) != new.get(k))
        for key in extra_fields.get(tid) or []:
            if key not in fields:
                fields.append(key)
        fields = sorted(fields)
        if fields:
            def value(rows, sig, key):
                row = rows.get(tid)
                if isinstance(row, dict) and key in row:
                    return row.get(key)
                return sig.get(key)

            changes[tid] = {"before": {k: value(old_tasks, old, k) for k in fields},
                            "after": {k: value(new_tasks, new, k) for k in fields}}
    return changes


def _string_set(value) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {str(x).strip().lower() for x in value
            if isinstance(x, str) and str(x).strip()}


SECURITY_LOSS_FIELDS = {
    "security_layer": "affected_layers",
    "high_risk_permissions": "permissions",
    "specialist_review_plan": "specialist_review_plan",
    "specialist_review_required": "specialist_review_plan",
    "specialist_checklist": "specialist_review_plan",
    "review_roles": "review_roles",
    "security_quality": "quality_selection",
    "performance_quality": "quality_selection",
}


def security_control_loss(old: dict, new: dict) -> list[str]:
    """Name security controls removed or weakened by a migration."""
    losses = []
    old_layers = _string_set(old.get("affected_layers"))
    new_layers = _string_set(new.get("affected_layers"))
    if (old_layers & quality_rules.SECURITY_LAYERS) - new_layers:
        losses.append("security_layer")
    old_perms = _string_set(old.get("permissions"))
    new_perms = _string_set(new.get("permissions"))
    if (old_perms & quality_rules.HIGH_RISK_PERMISSIONS) - new_perms:
        losses.append("high_risk_permissions")
    old_plan = old.get("specialist_review_plan") if isinstance(old.get("specialist_review_plan"), dict) else {}
    new_plan = new.get("specialist_review_plan") if isinstance(new.get("specialist_review_plan"), dict) else {}
    if old_plan and not new_plan:
        losses.append("specialist_review_plan")
    else:
        for axis, row in old_plan.items():
            if not isinstance(row, dict) or row.get("required") is not True:
                continue
            new_row = new_plan.get(axis) if isinstance(new_plan.get(axis), dict) else {}
            if new_row.get("required") is not True:
                losses.append("specialist_review_required")
                continue
            if _string_set(row.get("checklist")) - _string_set(new_row.get("checklist")):
                losses.append("specialist_checklist")
    old_roles = ({str(x).strip().upper() for x in old.get("review_roles")
                  if isinstance(x, str) and str(x).strip()}
                 if isinstance(old.get("review_roles"), list) else set())
    new_roles = ({str(x).strip().upper() for x in new.get("review_roles")
                  if isinstance(x, str) and str(x).strip()}
                 if isinstance(new.get("review_roles"), list) else set())
    if old_roles - new_roles:
        losses.append("review_roles")
    old_quality = quality_rules.quality_map(old)
    new_quality = quality_rules.quality_map(new)
    for technique, loss in (("SECURITY", "security_quality"),
                            ("PERFORMANCE", "performance_quality")):
        old_decision = str((old_quality.get(technique) or {}).get("decision") or "").upper()
        new_decision = str((new_quality.get(technique) or {}).get("decision") or "").upper()
        if old_decision in {"REQUIRED", "CONDITIONAL"} and new_decision not in {"REQUIRED", "CONDITIONAL"}:
            losses.append(loss)
    return sorted(set(losses))


EFFECTIVE_MUTABLE = quality_rules.EFFECTIVE_MUTABLE


def _strip_mutable(value):
    if isinstance(value, dict):
        return {k: _strip_mutable(v) for k, v in value.items() if k not in EFFECTIVE_MUTABLE}
    if isinstance(value, list):
        return [_strip_mutable(v) for v in value]
    return value


def content_digest(effective: dict) -> str:
    return sha_text(json.dumps(_strip_mutable(effective), ensure_ascii=False, sort_keys=True))


PROJECTED_FIELDS = (
    "negative", "db_assertions", "readback", "expected", "expected_http", "expected_errors",
    "fixtures", "replay", "concurrency", "ledger_assertions", "provider_failure",
    "statement_ids", "operation_ids", "layers", "technique", "browser_project",
    "test_path", "generated_by", "browsers", "viewports", "viewport_px", "locators",
    "expected_visible_state", "axe_scope", "keyboard_sequence", "touch_target_px",
    "visual_baseline", "participants", "journeys",
    "axe_url", "axe_state", "axe_tags", "axe_engine", "axe_engine_version",
    "axe_engine_sha256", "axe_equivalent_scope", "axe_adapter",
    "axe_state_selector", "axe_state_probe", "keyboard_return",
)


def tdd_cap_errors(plan: dict, policy: str) -> list[str]:
    """ENFORCE/EXPLICIT must fail a Task that exceeds the per-Task case cap."""
    if str(policy or "").upper() not in {"ENFORCE", "EXPLICIT"}:
        return []
    errors: list[str] = []
    exceptions = (plan.get("tdd_case_cap_exception")
                  if isinstance(plan.get("tdd_case_cap_exception"), dict) else {})
    for task in plan.get("tasks") or []:
        if not isinstance(task, dict):
            continue
        overflow = task.get("tdd_cases_overflow") or []
        if not overflow:
            continue
        exception = exceptions.get(str(task.get("task_id")))
        if (isinstance(exception, dict) and str(exception.get("reason") or "").strip()
                and str(exception.get("reviewer") or "").strip()):
            continue
        errors.append(
            f"TDD_CASE_CAP_EXCEEDED: {task.get('task_id')} declares "
            f"{len(overflow)} extra cases; split the Task or record "
            f"tdd_case_cap_exception with reason/reviewer")
    return errors


def projection_losses(source_gates: list, built_gates: list) -> list[str]:
    """Compare declared structured acceptance fields with the built ledger.

    The projection is generated from the same source, so a mismatch means a
    regression in the whitelist or ordering, not a user input error. Report it
    instead of silently dropping test design.
    """
    losses: list[str] = []
    built_by = {str(g.get("gate_id") or g.get("acceptance_id")): g
                for g in built_gates if isinstance(g, dict)}
    for a in source_gates:
        if not isinstance(a, dict):
            continue
        gate_id = str(a.get("acceptance_id") or a.get("gate_id") or "")
        out = built_by.get(gate_id)
        if out is None:
            continue
        for field in PROJECTED_FIELDS:
            if field not in a:
                continue
            src = a.get(field)
            if field == "statement_ids" and not src:
                src = [a["statement_id"]] if a.get("statement_id") else []
            if field == "statement_ids" and not src:
                continue
            # Presence matters even for empty values: a declared `negative: []`
            # or `readback: null` must still survive into the ledger.
            if field not in out or out.get(field) != src:
                losses.append(
                    f"ACCEPTANCE_PROJECTION_LOSS: {gate_id} field={field} "
                    f"declared={src!r} projected={out.get(field)!r}")
    return losses


def _a11y_selected(doc) -> bool:
    """True when any quality selection requires the packaged scan adapters."""
    if isinstance(doc, dict):
        if str(doc.get("technique") or "").upper() == "A11Y_AUTOMATED" \
                and str(doc.get("decision") or "").upper() == "REQUIRED":
            return True
        return any(_a11y_selected(value) for value in doc.values())
    if isinstance(doc, list):
        return any(_a11y_selected(value) for value in doc)
    return False


def build(root: Path, plan: dict, write: bool, allow_executed: bool = False) -> list[str]:
    errors: list[str] = []
    a11y_selected = _a11y_selected(plan)
    # Defaults are written by build_plan.py at compile time. A plan without an
    # explicit policy stays OFF, so v5.24.1/v5.25.1 packages are not silently
    # promoted on rebuild.
    tdd_policy = str(plan.get("tdd_case_policy") or "OFF").upper()
    if tdd_policy not in {"OFF", "DERIVED_V1", "ENFORCE", "EXPLICIT"}:
        errors.append(f"TDD_CASE_POLICY_INVALID: {tdd_policy}")
    if tdd_policy == "OFF":
        for task in (plan.get("tasks") or []):
            if isinstance(task, dict) and (task.get("tdd_cases") or []):
                errors.append(f"TDD_CASES_WITHOUT_POLICY: {task.get('task_id')}")
                break
    if tdd_policy in {"DERIVED_V1", "ENFORCE", "EXPLICIT"}:
        if plan.get("tdd_merge_m_gates") is True:
            package_hardening.merge_statement_gates(plan)
        if not plan.get("test_matrix"):
            package_hardening.derive_tdd_cases(plan, tdd_policy)
        # Matrix nodes may be empty at plan time; the executor supplies
        # --case-node at tdd-suite time and the gate checks the real record.
    raw_groups = plan.get("parallel_groups")
    if raw_groups is not None:
        if not isinstance(raw_groups, list) or not all(isinstance(g, dict) for g in raw_groups):
            errors.append("PARALLEL_GROUPS_INVALID: parallel_groups must be a list of objects")
        else:
            seen_groups = set()
            for group in raw_groups:
                gid = str(group.get("group_id") or "").strip()
                start_id = str(group.get("start_id") or "").strip()
                task_ids = group.get("task_ids")
                order = group.get("order") or task_ids
                if not gid or gid in seen_groups:
                    errors.append("PARALLEL_GROUPS_INVALID: group_id must be non-empty and unique")
                    continue
                seen_groups.add(gid)
                if not start_id:
                    errors.append(f"PARALLEL_GROUPS_INVALID: {gid} has no start_id")
                    continue
                if (not isinstance(task_ids, list) or len(task_ids) < 2
                        or len({str(x) for x in task_ids}) != len(task_ids)):
                    errors.append(f"PARALLEL_GROUPS_INVALID: {gid} needs at least two unique task_ids")
                    continue
                if (not isinstance(order, list)
                        or {str(x) for x in order} != {str(x) for x in task_ids}):
                    errors.append(f"PARALLEL_GROUPS_INVALID: {gid} order must cover every member")
                    continue
                start_order = next(([str(t) for t in (s.get("task_ids") or [])]
                                    for s in (plan.get("starts") or [])
                                    if isinstance(s, dict)
                                    and str(s.get("start_id")) == start_id), [])
                members_set = {str(x) for x in task_ids}
                expected_order = [tid for tid in start_order if tid in members_set]
                if expected_order and [str(x) for x in order] != expected_order:
                    errors.append(f"PARALLEL_GROUPS_INVALID: {gid} order must follow the START task order")
    try:
        run_doc = load(root / "state/RUN.json") if (root / "state/RUN.json").is_file() else {}
    except Exception:
        run_doc = {}
    run_status = str(run_doc.get("status") or "").upper() if isinstance(run_doc, dict) else ""
    task_runs = list((root / "state/TASK_RUNS").glob("*.json")) if (root / "state/TASK_RUNS").is_dir() else []
    if task_runs and run_status not in {"ABORTED", "ABORTING"} and not allow_executed:
        return ["BUILD_EXECUTED_PACKAGE: state/TASK_RUNS contains executed task runs; "
                "archive/reopen the RUN or pass --allow-executed-rebuild"]
    if run_status in {"ABORTED", "ABORTING"}:
        return ["BUILD_ABORTED_RUN: an aborted RUN cannot be rebuilt in place; "
                "start a new RUN/package version after preserving the abort record"]
    if run_status in {"ADMITTED", "FROZEN", "COMMITTED", "CLOSED", "CLOSED_CLAIMED", "CLOSED_LEGACY"}:
        if run_status == "CLOSED" and str(run_doc.get("closure_basis") or "") == "EXECUTION_EVIDENCE":
            return ["BUILD_EXECUTED_PACKAGE: an evidenced CLOSED RUN cannot be rebuilt; "
                    "open a new package version instead"]
        if not allow_executed:
            return [f"BUILD_EXECUTED_PACKAGE: RUN status={run_status}; archive/reopen the RUN "
                    f"or pass --allow-executed-rebuild for a pre-R2 committed/legacy package"]
        try:
            contract = load(root / "EXECUTION/RUNTIME_CONTRACT.json") if (root / "EXECUTION/RUNTIME_CONTRACT.json").is_file() else {}
        except Exception:
            contract = {}
        contract_files = set((contract.get("files") or {}).keys()) if isinstance(contract, dict) else set()
        legacy_runtime = {"onepack.py", "cognition.py", "model_check.py", "model_index.py",
                          "quality_rules.py", "team_audit.py"}
        legacy_contract = contract_files == legacy_runtime
        start_gates = list((root / "EXECUTION/GATES").glob("START-*.json")) if (root / "EXECUTION/GATES").is_dir() else []
        try:
            starts_doc = load(root / "EXECUTION/STARTS.json") if (root / "EXECUTION/STARTS.json").is_file() else {}
        except Exception:
            starts_doc = {}
        pointer_gates = [
            s for s in (starts_doc.get("starts") or [])
            if isinstance(s, dict)
            and str(s.get("start_status") or s.get("status") or "").upper() == "CLOSED_DONE"
            and isinstance(s.get("close_gate"), dict) and s["close_gate"].get("path")
        ]
        if (start_gates or pointer_gates) and not legacy_contract:
            return ["BUILD_EXECUTED_PACKAGE: --allow-executed-rebuild requires a pre-R2 "
                    "runtime contract or a package with no recorded START close gates"]
    leaked = secret_material_paths(plan)
    if leaked:
        return [f"SECRET_MATERIAL_IN_PLAN: {', '.join(leaked[:8])}; use secret refs, never raw credentials"]
    compiler = plan.get("compiler") if isinstance(plan.get("compiler"), dict) else {}
    new_digest = sha_text(json.dumps(plan, ensure_ascii=False, sort_keys=True))
    old_effective = {}
    _old_path = root / "construction/effective-plan.json"
    if _old_path.is_file():
        try:
            old_effective = load(_old_path)
        except Exception:
            old_effective = {}
    old_digest = old_effective.get("plan_digest") if isinstance(old_effective, dict) else None
    if not old_digest and plan.get("legacy") is not True:
        frozen_evidence = ((root / "EXECUTION/TEAM_AUDIT_GATE.json").is_file()
                           or any((root / "EXECUTION/GATES").glob("START-*.json"))
                           or any((root / "state/TASK_RUNS").glob("*.json")))
        if frozen_evidence and not plan.get("plan_migration"):
            errors.append("PLAN_FREEZE_EVIDENCE_MISSING: audit/execution evidence exists but "
                          "construction/effective-plan.json is gone; restore it or add plan_migration{}")
            return errors
    migration = plan.get("plan_migration") if isinstance(plan.get("plan_migration"), dict) else None
    # A migration record only authorizes a plan whose frozen digest actually
    # changed and whose from-digest matches. On a first build, or with a
    # matching/absent digest, the canonical recompile comparison still runs.
    migration_branch = bool(old_digest and str(old_digest) != new_digest and migration
                            and str(migration.get("from_plan_digest") or "") == str(old_digest))
    if compiler:
        def file_sha(rel: str):
            path = root / rel
            return ("sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()) if path.is_file() else ""
        compiler_mode = str(compiler.get("source_mode") or "").upper()
        if compiler_mode != "TECH_DESIGN_ONLY":
            prd_index_rel = "EXECUTION/PRD_INDEX.json"
            source_dir = root / "EXECUTION/SOURCE_INDEX"
            if source_dir.is_dir():
                for index_path in sorted(source_dir.glob("*.json")):
                    try:
                        source_doc = load(index_path)
                    except Exception:
                        continue
                    if str(source_doc.get("kind") or "PRD").upper() == "PRD":
                        prd_index_rel = index_path.relative_to(root).as_posix()
                        break
            prd_bound = str(compiler.get("prd_index_sha256") or "")
            if not prd_bound or prd_bound != file_sha(prd_index_rel):
                errors.append("PLAN_PRD_INDEX_CHANGED: PRD index differs from the compiled plan")
        mapping_bound = str(compiler.get("mapping_digest") or "")
        if not mapping_bound or mapping_bound != file_sha("construction/PLAN_MAPPING.json"):
            errors.append("PLAN_MAPPING_CHANGED: PLAN_MAPPING.json differs from the compiled plan")
        cognition = load(root / "MODEL/COGNITION.json") if (root / "MODEL/COGNITION.json").is_file() else {}
        cognition = cognition if isinstance(cognition, dict) else {}
        applicability = load(root / "MODEL/APPLICABILITY.json") if (
            root / "MODEL/APPLICABILITY.json").is_file() else {}
        model_na = (str((applicability or {}).get("model_decision") or "").upper()
                    == "NOT_APPLICABLE")
        # A reviewed NOT_APPLICABLE model has no domain contract to bind. A
        # derived index may still be produced for planning convenience; it is
        # not a change to the compiled source and must not fail packaging.
        if not model_na:
            if (str(compiler.get("model_index_digest") or "")
                    != str(cognition.get("index_digest") or "")):
                errors.append("PLAN_MODEL_INDEX_CHANGED: MODEL/COGNITION.json differs from the compiled plan")
            if (str(compiler.get("model_source_digest") or "")
                    != str(cognition.get("source_digest") or "")):
                errors.append("PLAN_MODEL_SOURCE_CHANGED: MODEL source differs from the compiled plan")
        app_bound = str(compiler.get("model_applicability_digest") or "")
        if app_bound:
            app_path = root / "MODEL/APPLICABILITY.json"
            app_actual = ("sha256:" + hashlib.sha256(app_path.read_bytes()).hexdigest()
                          if app_path.is_file() else "")
            if app_bound != app_actual:
                errors.append("PLAN_MODEL_APPLICABILITY_CHANGED: MODEL applicability differs from the compiled plan")
    elif plan.get("legacy") is not True:
        errors.append("PLAN_COMPILER_MISSING: non-legacy plans must be compiled by build_plan.py "
                      "with compiler source digests; a migration record does not replace the compiler")
    if plan.get("legacy") is not True:
        registry_path = root / "EXECUTION/SOURCE_REGISTRY.json"
        registry, registry_module = load_source_registry(root)
        errors.extend(registry_module.validate(root, registry))
        if write and not registry_path.is_file():
            registry_path.parent.mkdir(parents=True, exist_ok=True)
            registry_path.write_text(registry_module.canonical_text(registry), encoding="utf-8")
        if compiler:
            declared = str(compiler.get("source_mode") or "")
            actual = str(registry.get("mode") or "").upper()
            if declared and declared != actual:
                errors.append(f"SOURCE_MODE_CHANGED: plan={declared} registry={actual}")
            if declared and (str(compiler.get("package_scope") or "")
                             != str(registry.get("package_scope") or "").upper()):
                errors.append("SOURCE_SCOPE_CHANGED: compiler package_scope differs from the registry")
            if declared and (str(compiler.get("source_registry_sha256") or "")
                             != registry_module.registry_digest(root, registry)):
                errors.append("SOURCE_REGISTRY_CHANGED: SOURCE_REGISTRY.json differs from the compiled plan")
            if declared and dict(compiler.get("source_digests") or {}) != registry_module.source_digests(registry):
                errors.append("SOURCE_DIGEST_CHANGED: registry source digests differ from the compiled plan")
            bound_indexes = compiler.get("source_index_digests") if isinstance(
                compiler.get("source_index_digests"), dict) else {}
            # Compilers before source_index_digests bound the PRD index through
            # prd_index_sha256 (checked above). Do not report every source as
            # changed just because the newer map is absent on an old plan.
            legacy_index_binding = (not bound_indexes
                                    and bool(compiler.get("prd_index_sha256")
                                             or compiler.get("tech_design_index_sha256")))
            for row in ([] if legacy_index_binding else registry.get("sources") or []):
                if not isinstance(row, dict) or str(row.get("status") or "").upper() != "PRESENT":
                    continue
                rel = f"EXECUTION/SOURCE_INDEX/{row.get('id')}.json"
                actual = ("sha256:" + hashlib.sha256((root / rel).read_bytes()).hexdigest()
                          if (root / rel).is_file() else "")
                if str(bound_indexes.get(str(row.get("id"))) or "") != actual:
                    errors.append(f"PLAN_SOURCE_INDEX_CHANGED: {row.get('id')} differs from the compiled plan")
    if plan.get("legacy") is not True and compiler:
        marker_bad = []
        if str(compiler.get("generated_by") or "") != "build_plan.py":
            marker_bad.append("generated_by")
        if str(compiler.get("scope") or "") != "PLAN_BINDING_ONLY":
            marker_bad.append("scope")
        if compiler.get("package_verify_required") is not True:
            marker_bad.append("package_verify_required")
        if not str(compiler.get("compiler_version") or ""):
            marker_bad.append("compiler_version")
        if (str(compiler.get("source_mode") or "").upper() != "TECH_DESIGN_ONLY"
                and not str(compiler.get("prd_source_sha256") or "")):
            marker_bad.append("prd_source_sha256")
        if not str(compiler.get("model_decision") or ""):
            marker_bad.append("model_decision")
        if not str(compiler.get("model_applicability_digest") or ""):
            marker_bad.append("model_applicability_digest")
        if marker_bad:
            errors.append(f"PLAN_NOT_COMPILED: compiler marker is incomplete {marker_bad}")
        elif (not migration_branch
              and not (not compiler.get("tdd_default_since")
                       and not plan.get("tdd_case_policy"))):
            # A pre-v5.25 compiler bound only prd_index_sha256 and has no
            # source_index_digests map. Keep such a package rebuildable as an
            # OFF package; do not require it to match the new compiler output.
            compiled, compile_errors = build_plan.build(root)
            if compile_errors:
                errors.append("PLAN_RECOMPILE_FAILED: " + "; ".join(compile_errors[:6]))
            elif compiled is not None:
                # build_onepack applies the deterministic hardening pass to the
                # compiled plan; compare the same projection, not the raw plan.
                if compiled.get("hardening") is not True and compiled.get("legacy") is not True:
                    compiled["hardening"] = True
                package_hardening.harden(compiled, root, write=False)
                canonical = lambda doc: json.dumps(doc, ensure_ascii=False, sort_keys=True)  # noqa: E731
                try:
                    disk_plan = load(root / "ONEPACK_PLAN.json")
                except Exception:
                    disk_plan = plan
                if not isinstance(disk_plan, dict):
                    disk_plan = plan
                if canonical(compiled) != canonical(disk_plan):
                    errors.append("PLAN_OUTPUT_DRIFT: ONEPACK_PLAN.json is not the canonical "
                                  "build_plan.py output for the current MODEL/PRD/mapping")
    has_source_index = ((root / "EXECUTION/SOURCE_INDEX").is_dir()
                        and any((root / "EXECUTION/SOURCE_INDEX").glob("*.json")))
    if (plan.get("legacy") is not True and not has_source_index
            and (root / "EXECUTION/PRD_INDEX.json").is_file()):
        try:
            index_doc = load(root / "EXECUTION/PRD_INDEX.json")
        except Exception:
            index_doc = {}
        if isinstance(index_doc, dict):
            prd_meta = index_doc.get("prd") if isinstance(index_doc.get("prd"), dict) else {}
            prd_rel = str(prd_meta.get("path") or "")
            block_rows = index_doc.get("blocks") if isinstance(index_doc.get("blocks"), list) else []
            statements = index_doc.get("statements") if isinstance(index_doc.get("statements"), list) else []
            sections_doc = index_doc.get("sections") if isinstance(index_doc.get("sections"), list) else []
            if not prd_rel:
                errors.append("PRD_SOURCE_MISSING: non-legacy package has no PRD source path")
            else:
                source = Path(prd_rel) if Path(prd_rel).is_absolute() else (root / prd_rel)
                if not source.is_file():
                    errors.append(f"PRD_SOURCE_MISSING: PRD source {prd_rel!r} is missing")
                else:
                    source_text = source.read_text(encoding="utf-8-sig")
                    problems = build_prd_index.ledger_problems(
                        source_text, prd_rel, block_rows, statements,
                        str(index_doc.get("schema_version") or ""))
                    for problem in problems[:8]:
                        errors.append(f"PRD_BLOCK_SOURCE_MISMATCH: {problem}")
                    ranges = index_doc.get("processed_ranges") if isinstance(index_doc.get("processed_ranges"), list) else []
                    for problem in build_prd_index.range_problems(source_text, sections_doc, ranges)[:6]:
                        errors.append(f"PRD_PROCESSED_RANGE_MISMATCH: {problem}")
    td_mode = str(plan.get("source_mode")
                  or (compiler or {}).get("source_mode") or "PRD_ONLY").upper()
    if plan.get("legacy") is not True and td_mode in {"TECH_DESIGN_ONLY", "DUAL"}:
        _, td_source_path, td_source_doc = source_index_for(root, "TECH_DESIGN")
        if td_source_doc is not None:
            td_path = td_source_path
            td_index = build_source_index.plan_view(td_source_doc, "TECH_DESIGN")
        else:
            td_path = root / "EXECUTION/TECH_DESIGN_INDEX.json"
            try:
                td_index = load(td_path) if td_path.is_file() else None
            except Exception:
                td_index = None
        if not isinstance(td_index, dict):
            errors.append("TECH_DESIGN_INDEX_MISSING: a TECH_DESIGN source requires its frozen index")
        else:
            meta = td_index.get("tech_design") if isinstance(td_index.get("tech_design"), dict) else {}
            rel = str(meta.get("path") or "")
            blocks = td_index.get("blocks") if isinstance(td_index.get("blocks"), list) else []
            statements = td_index.get("statements") if isinstance(td_index.get("statements"), list) else []
            sections_doc = td_index.get("sections") if isinstance(td_index.get("sections"), list) else []
            if not rel:
                errors.append("TECH_DESIGN_SOURCE_MISSING: TECH_DESIGN index has no source path")
            else:
                source = Path(rel) if Path(rel).is_absolute() else (root / rel)
                if not source.is_file():
                    errors.append(f"TECH_DESIGN_SOURCE_MISSING: TECH_DESIGN source {rel!r} is missing")
                else:
                    source_text = source.read_text(encoding="utf-8-sig")
                    for problem in build_prd_index.ledger_problems(
                            source_text, rel, blocks, statements,
                            str(td_index.get("schema_version") or ""))[:8]:
                        errors.append(f"TECH_DESIGN_BLOCK_SOURCE_MISMATCH: {problem}")
                    ranges = td_index.get("processed_ranges") if isinstance(
                        td_index.get("processed_ranges"), list) else []
                    for problem in build_prd_index.range_problems(
                            source_text, sections_doc, ranges)[:6]:
                        errors.append(f"TECH_DESIGN_PROCESSED_RANGE_MISMATCH: {problem}")
    migration_out = None
    if old_digest and str(old_digest) != new_digest:
        required = ["from_plan_digest", "rollback", "added", "modified", "removed",
                    "preserved_task_ids", "affected_evidence"]
        if not migration:
            errors.append("PLAN_MIGRATION_REQUIRED: the plan changed after an effective plan was frozen; add plan_migration{}")
        elif str(migration.get("from_plan_digest") or "") != str(old_digest):
            errors.append("PLAN_MIGRATION_FROM: plan_migration.from_plan_digest does not match the frozen plan")
        else:
            missing = [k for k in required if k not in migration]
            if missing:
                errors.append(f"PLAN_MIGRATION_FIELDS: missing {missing}")
            elif not migration.get("rollback"):
                errors.append("PLAN_MIGRATION_APPROVAL: rollback is required")
            else:
                old_signatures = old_effective.get("plan_signatures") or {}
                new_signatures = plan_signatures(plan)
                compare_fields = signature_compare_fields(
                    old_signatures, old_effective.get("signature_fields"))
                actual = migration_diff(old_signatures, new_signatures, compare_fields)
                old_task_rows = {str(t.get("task_id")): t
                                 for t in (old_effective.get("tasks") or [])
                                 if isinstance(t, dict) and t.get("task_id")}
                new_task_rows = {str(t.get("task_id")): t
                                 for t in (plan.get("tasks") or [])
                                 if isinstance(t, dict) and t.get("task_id")}
                security_losses = {}
                for tid in sorted(set(old_task_rows) & set(new_task_rows)):
                    loss = security_control_loss(old_task_rows[tid], new_task_rows[tid])
                    if loss:
                        security_losses[tid] = loss
                        if tid not in actual["modified"]:
                            actual["modified"] = sorted(set(actual["modified"]) | {tid})
                actual["preserved_task_ids"] = sorted(
                    tid for tid in actual["preserved_task_ids"]
                    if tid not in set(actual["modified"]))
                extra_fields = {tid: [SECURITY_LOSS_FIELDS[x] for x in loss_list
                                      if x in SECURITY_LOSS_FIELDS]
                                for tid, loss_list in security_losses.items()}
                fields = migration_field_changes(old_signatures, new_signatures,
                                                 actual["modified"], compare_fields,
                                                 extra_fields, old_task_rows, new_task_rows)
                approval_diff_digest = (canonical_digest({
                    "added": actual["added"], "removed": actual["removed"],
                    "modified": actual["modified"],
                    "preserved_task_ids": actual["preserved_task_ids"],
                    "security_decrease": {tid: sorted(loss)
                                          for tid, loss in sorted(security_losses.items())},
                }) if security_losses else "")
                for key in ("added", "modified", "removed", "preserved_task_ids"):
                    raw = migration.get(key)
                    if not isinstance(raw, list):
                        errors.append(f"PLAN_MIGRATION_DIFF: {key} must be a list")
                        continue
                    declared = sorted(str(x) for x in raw)
                    if declared != actual[key]:
                        errors.append(f"PLAN_MIGRATION_DIFF: {key} declared={declared[:8]} actual={actual[key][:8]}")
                if security_losses:
                    declared_losses = migration.get("security_decrease")
                    if not isinstance(declared_losses, dict):
                        errors.append(
                            "PLAN_MIGRATION_SECURITY_DECREASE: "
                            + ", ".join(f"{tid}:{loss}" for tid, loss in sorted(security_losses.items()))
                            + "; declare security_decrease with the removed controls")
                    else:
                        for tid, loss in sorted(security_losses.items()):
                            named = declared_losses.get(tid)
                            named_set = {str(x) for x in named} if isinstance(named, list) else set()
                            if not set(loss) <= named_set:
                                errors.append(
                                    f"PLAN_MIGRATION_SECURITY_DECREASE: {tid} removes {loss}; "
                                    f"security_decrease declares {sorted(named_set)}")
                if (actual["modified"] or actual["removed"]) and not migration.get("affected_evidence"):
                    errors.append("PLAN_MIGRATION_EVIDENCE: modified/removed Tasks require affected_evidence")
                approval_ref = str(migration.get("approval_ref") or "")
                if not approval_ref:
                    errors.append("PLAN_MIGRATION_APPROVAL_REF: approval_ref is required (not a self-approval string)")
                elif (Path(approval_ref).is_absolute() or ".." in approval_ref.split("/")
                      or "\\" in approval_ref
                      or not (root / approval_ref).is_file()):
                    errors.append("PLAN_MIGRATION_APPROVAL_REF: approval_ref must be a file inside the package")
                else:
                    try:
                        approval = load(root / approval_ref) or {}
                    except Exception:
                        approval = {}
                    if not isinstance(approval, dict) or str(approval.get("status") or "").upper() not in {"APPROVED", "GRANTED", "APPLIED"}:
                        errors.append("PLAN_MIGRATION_APPROVAL_REF: approval record is missing or not approved")
                    elif str(approval.get("from_plan_digest") or "") != str(old_digest):
                        errors.append("PLAN_MIGRATION_APPROVAL_REF: approval is bound to a different prior plan")
                    elif approval_diff_digest and str(approval.get("diff_digest") or "") != approval_diff_digest:
                        errors.append("PLAN_MIGRATION_APPROVAL_REF: approval.diff_digest must bind the migration diff "
                                      f"({approval_diff_digest})")
                    elif not (approval.get("approved_by") or approval.get("authorization_ref")):
                        errors.append("PLAN_MIGRATION_APPROVAL_REF: approval has no approver/authorization reference")
                if not any(e.startswith("PLAN_MIGRATION_") for e in errors):
                    round_no = int(migration.get("round") or 1)
                    migration_id = str(migration.get("migration_id") or (
                        "MIG-" + hashlib.sha256(
                            f"{old_digest}:{new_digest}:{round_no}".encode("utf-8")
                        ).hexdigest()[:12].upper()))
                    previous_digest = str(migration.get("previous_digest") or old_digest)
                    log = [x for x in (migration.get("migration_log") or [])
                           if isinstance(x, dict)]
                    log.append({
                        "migration_id": migration_id,
                        "previous_digest": previous_digest,
                        "to_plan_digest": new_digest,
                        "round": round_no,
                        "approval_ref": approval_ref,
                        "added": list(actual["added"]),
                        "modified": list(actual["modified"]),
                        "removed": list(actual["removed"]),
                    })
                    migration_out = {**migration, "schema_version": "1.0", "status": "APPLIED",
                                     "migration_id": migration_id,
                                     "previous_digest": previous_digest,
                                     "round": round_no,
                                     "migration_log": log,
                                     "to_plan_digest": new_digest,
                                     "replay_required": migration.get("replay_required") is True,
                                     "rewind_to_start": migration.get("rewind_to_start"),
                                     "spec_change_ref": migration.get("spec_change_ref"),
                                     "diff": {**actual, "fields": fields}}
    starts = [s for s in (plan.get("starts") or []) if isinstance(s, dict)]
    tasks = [s for s in (plan.get("tasks") or []) if isinstance(s, dict)]
    for s in starts:
        if str(s.get("start_id") or "").upper() == "PACKAGE":
            errors.append("START_ID_RESERVED: PACKAGE is reserved for whole-package cognition")
    start_ids = {s.get("start_id") for s in starts}
    task_ids = {t.get("task_id") for t in tasks}
    if not starts or not tasks:
        errors.append("plan must contain starts[] and tasks[]")
    safe_id = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")
    for s in starts:
        if not safe_id.match(str(s.get("start_id") or "")):
            errors.append(f"unsafe start_id: {s.get('start_id')!r}")
    for t in tasks:
        if not safe_id.match(str(t.get("task_id") or "")):
            errors.append(f"unsafe task_id: {t.get('task_id')!r}")
    sys_id = str(plan.get("system_start_id") or "START_SYSTEM_VERIFY")
    if not safe_id.match(sys_id):
        errors.append(f"unsafe system_start_id: {sys_id!r}")
    for t in tasks:
        tid = t.get("task_id")
        sid = t.get("start_id")
        if not tid or not sid:
            errors.append(f"task missing task_id/start_id: {tid!r}")
            continue
        if sid not in start_ids:
            errors.append(f"{tid}: start_id {sid} is not in starts")
        for dep in t.get("depends_on") or []:
            if dep not in task_ids and dep not in start_ids and not (str(dep).endswith("_CLOSE") and str(dep)[:-6] in start_ids):
                errors.append(f"{tid}: unknown dependency {dep}")
        for aid in t.get("acceptance_ids") or []:
            if not str(aid).strip():
                errors.append(f"{tid}: empty acceptance id")
    for s in starts:
        for tid in s.get("task_ids") or []:
            if tid not in task_ids:
                errors.append(f"{s.get('start_id')}: unknown task {tid}")
    # Package identity inputs must exist before declaring the package scaffold ready.
    if not isinstance(plan.get("discovery"), dict):
        errors.append("discovery{} is required")
    if not isinstance(plan.get("delta"), dict):
        errors.append("delta{} is required")
    if not any((root / d).is_dir() for d in ["CURRENT_SPEC", "contracts/current", "contracts", "project_truth"]):
        errors.append("contracts directory is required (CURRENT_SPEC/contracts/project_truth)")
    acceptance = [a for a in (plan.get("acceptance") or []) if isinstance(a, dict)]
    if not acceptance:
        errors.append("acceptance[] is required and must contain at least one real gate")
    acc_ids = [str(a.get("acceptance_id") or a.get("gate_id") or "") for a in acceptance]
    if any(not x for x in acc_ids):
        errors.append("acceptance gate without acceptance_id")
    if len(set(acc_ids)) != len(acc_ids):
        errors.append("duplicate acceptance_id")
    for a in acceptance:
        tid = a.get("task_id")
        if not tid or tid not in task_ids:
            errors.append(f"acceptance {a.get('acceptance_id')}: unknown task_id {tid!r}")
    for t in tasks:
        aids = [str(x) for x in (t.get("acceptance_ids") or [])]
        if not aids:
            errors.append(f"{t.get('task_id')}: Task must have at least one acceptance_id")
        for aid in aids:
            if aid not in acc_ids:
                errors.append(f"{t.get('task_id')}: acceptance {aid} not in acceptance[]")
    # Task DAG cycle (START deps are checked separately by onepack).
    graph = {str(t.get("task_id")): [str(d) for d in (t.get("depends_on") or []) if str(d) in task_ids] for t in tasks}
    visiting, done = set(), set()
    def visit(node):
        if node in visiting:
            errors.append(f"Task dependency cycle at {node}")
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
    # Coverage closure: every row must resolve to a Task/START/case, and every
    # source must be mapped exactly once.
    case_ids = set(acc_ids)
    coverage = [r for r in (plan.get("coverage") or []) if isinstance(r, dict)]
    if not coverage:
        errors.append("coverage[] is required: every MUST/source must map to a Task/START/case")
    seen_sources = set()
    for row in coverage:
        src = str(row.get("source_id") or row.get("statement_id") or "")
        tid = row.get("task_id")
        if not src:
            errors.append("coverage row without source_id")
        elif src in seen_sources:
            errors.append(f"duplicate coverage source {src}")
        seen_sources.add(src)
        if not tid or tid not in task_ids:
            errors.append(f"coverage {src}: unknown task {tid!r}")
            continue
        task = next((t for t in tasks if t.get("task_id") == tid), {})
        sid = row.get("start_id") or task.get("start_id")
        if sid != task.get("start_id"):
            errors.append(f"coverage {src}: start_id {sid} != task.start_id {task.get('start_id')}")
        cases = row.get("case_ids") or []
        if not cases and str(row.get("class") or "").upper() != "REFERENCE":
            errors.append(f"coverage {src}: no case_ids")
        for cid in cases:
            if str(cid) not in case_ids:
                errors.append(f"coverage {src}: case {cid} not in acceptance[]")
    if errors:
        return errors

    # Optional system-wide verification gates. These are dedicated late START
    # tasks, not checks duplicated into every domain Task.
    system_gates = []
    _seen_system = set()
    for g in plan.get("system_gates") or []:
        if not isinstance(g, dict):
            continue
        gid = str(g.get("gate_id") or g.get("id") or "SYS")
        if gid in _seen_system:
            errors.append(f"SYSTEM_GATE_DUPLICATE: {gid}")
            continue
        _seen_system.add(gid)
        system_gates.append(g)
    for gate in system_gates:
        gid = gate.get("gate_id") or gate.get("id") or "SYS"
        layer = str(gate.get("layer") or "").upper()
        if layer not in quality_rules.E2E_LAYERS:
            errors.append(f"{gid}: system gate layer {layer!r} is not a known E2E layer")
        if not (gate.get("required_stage_tests") or gate.get("test_paths")):
            errors.append(f"{gid}: system gate has no required_stage_tests/test_paths")
        if not gate.get("command"):
            errors.append(f"{gid}: system gate has no command")
    if errors:
        return errors
    if system_gates:
        sys_start_id = plan.get("system_start_id") or "START_SYSTEM_VERIFY"
        domain_start_ids = [s["start_id"] for s in starts]
        sys_tasks = []
        for gate in system_gates:
            gid = str(gate.get("gate_id") or gate.get("id") or "SYS")
            tid = "SYS-" + re.sub(r"[^A-Za-z0-9_.-]+", "-", gid)
            aid = "A-" + tid
            layer = gate.get("layer") or "SYSTEM_VERIFY"
            tests = gate.get("required_stage_tests") or gate.get("test_paths") or []
            binding_mode = {"LOCAL_FRESH": "ENVIRONMENT_E2E", "MIGRATION_RECOVERY": "ENVIRONMENT_E2E",
                            "STAGING_FULL": "FULL_SYSTEM", "RC_INDEPENDENT": "INDEPENDENT_RECHECK",
                            "PRODUCTION_SMOKE": "PRODUCTION_SMOKE"}.get(str(layer).upper(), "FULL_SYSTEM")
            sys_tasks.append({
                "task_id": tid, "start_id": sys_start_id, "title": gate.get("title") or gid,
                "status": "PLANNED", "ui": False,
                "verification_scope": "SYSTEM", "acceptance_layer": layer,
                "e2e_binding": {"mode": binding_mode, "owner_task": tid,
                                "scenarios": gate.get("scenarios") or [gid],
                                "browser_projects": gate.get("browser_projects") or [],
                                "journey_ids": gate.get("journey_ids") or [], "cases": gate.get("cases") or []},
                "review_roles": gate.get("review_roles") or [],
                "write_paths": list(dict.fromkeys([gate.get("evidence_path") or f"evidence/{gid}/"] + tests)), "test_paths": tests, "acceptance_ids": list(dict.fromkeys([aid] + [str(x) for x in (gate.get("cases") or []) if str(x)])),
                "permissions": gate.get("permissions") or [],
                "depends_on": gate.get("depends_on_tasks") or [],
                "source_requirements": gate.get("source_requirements") or ["SYSTEM"],
                "user_jobs": gate.get("user_jobs") or ["verify the system end to end"],
                "observable_outcome": gate.get("oracle") or gate.get("title") or gid,
                "slice_basis": gate.get("slice_basis") or f"One observable system result: {gate.get('oracle') or gate.get('title') or gid}; layer {layer}; write set evidence/.",
                "dependencies": gate.get("depends_on_tasks") or [],
                "read_write_scope": list(dict.fromkeys(["evidence/"] + tests)), "acceptance_invariants": ["system gate"],
                "design_and_architecture_decisions": [], "affected_layers": ["system"],
                "external_capability_plan": gate.get("external_capability_plan") or "SYSTEM",
                "TDD_or_equivalent_check": "system-level acceptance",
                "formal_test_plan": tests, "focused_E2E_or_NA_reason": "SYSTEM gate",
                "regression_risk": "system", "reviewer_independence": "independent reviewer",
                "environment_permission": gate.get("environment") or gate.get("environment_permission"),
                "rollback_or_recovery": gate.get("rollback") or "rollback plan required",
                "evidence_destination": gate.get("evidence_path") or f"evidence/{gid}/",
                "impact_profile": {"ui_surfaces": [], "interactive_ui_change": False,
                                   "visual_change": False, "critical_user_journey": True,
                                   "checkout_or_complex_form": False},
                "quality_selection": gate.get("quality_selection") or [],
                "ux_journeys": [], "ux_decisions": [], "form_friction_contract": None,
            })
            if not sys_tasks[-1].get("quality_selection"):
                sys_tasks[-1]["quality_selection"] = [
                    {"technique": tech, "decision": "REQUIRED",
                     "reason": "generated SYSTEM gate", "case_ids": [aid]}
                    for tech in sorted(quality_rules.required_techniques(sys_tasks[-1]))]
            default_artifacts = {
                "STAGING_FULL": ["junit", "trace", "staging_report"],
                "RC_INDEPENDENT": ["junit", "trace", "rc_report"],
                "PRODUCTION_SMOKE": ["smoke_report", "trace"],
            }.get(str(layer).upper(), ["junit", "trace"])
            plan.setdefault("acceptance", []).append({
                "acceptance_id": aid, "task_id": tid, "layer": layer,
                "first_run_due": gate.get("first_run_due") or quality_rules.LAYER_DUE.get(layer, "RC"),
                "command": gate.get("command") or "", "oracle": gate.get("oracle") or gate.get("title") or gid,
                "source_requirements": gate.get("source_requirements") or [],
                "required_artifacts": gate.get("required_evidence") or gate.get("required_artifacts") or default_artifacts,
                "generated_by": "build_onepack",
            })
            for case in gate.get("cases") or []:
                cid = str(case.get("case_id") or "")
                if not cid:
                    continue
                plan["acceptance"].append({
                    "acceptance_id": cid, "task_id": tid, "layer": layer,
                    "first_run_due": gate.get("first_run_due") or quality_rules.LAYER_DUE.get(layer, "RC"),
                    "command": case.get("command") or "", "oracle": case.get("assertion") or cid,
                    "required_artifacts": case.get("required_artifacts") or ["junit", "trace"],
                    "generated_by": "build_onepack",
                })
        tasks.extend(sys_tasks)
        sys_int_id = f"A-{sys_start_id}-INT"
        sys_task_ids = [t["task_id"] for t in sys_tasks]
        plan.setdefault("acceptance", []).append({
            "acceptance_id": sys_int_id, "task_id": sys_task_ids[0] if sys_task_ids else None,
            "task_ids": sys_task_ids,
            "layer": "START_INTEGRATION", "first_run_due": "START_CLOSE",
            "command": "pnpm test tests/e2e/system-verify",
            "oracle": f"System verification covers {', '.join(sys_task_ids[:6])}; release/pre-production readback and forbidden outcomes are asserted.",
            "required_artifacts": ["junit", "trace", "release_record"],
            "generated_by": "build_onepack",
        })
        starts.append({
            "start_id": sys_start_id, "title": plan.get("system_objective") or "System verification and release",
            "objective": plan.get("system_objective") or "System verification and release",
            "task_ids": [t["task_id"] for t in sys_tasks],
            "integration_acceptance_id": sys_int_id,
            "stage_scope": {"objective": plan.get("system_objective") or "System verification and release",
                            "capabilities": ["SYSTEM_VERIFY", "RELEASE"],
                            "task_ids": [t["task_id"] for t in sys_tasks],
                            "close_evidence": [sys_int_id], "out_of_scope": []},
            "depends_on": domain_start_ids,
            "regression_scope": domain_start_ids,
            "integration_journeys": plan.get("system_journeys") or [f"{sys_task_ids[0]} -> {sys_task_ids[-1]}: system verification and release evidence."] if sys_task_ids else [],
            "shared_contracts": plan.get("system_shared_contracts") or ["release", "deployment", "acceptance"],
            "environments": list(dict.fromkeys(g.get("environment") for g in system_gates if g.get("environment"))),
            "risk": "system_release",
            "out_of_scope": ["product feature implementation", "provider credentials", "real user data"],
            "gates": [g.get("title") or g.get("gate_id") for g in system_gates],
            "stage_gates": [g.get("title") or g.get("gate_id") for g in system_gates],
            "stop_boundary": "STOP after system verification/release gates",
            "required_stage_tests": [x for g in system_gates for x in (g.get("required_stage_tests") or [])],
            "internal": False,
        })

    # Every START owns an explicit close/handoff contract. The order is the
    # declared START order (domain chain, then the system verification START).
    start_order = [s["start_id"] for s in starts]
    successors: dict[str, list[str]] = {}
    for candidate in starts:
        for dep in candidate.get("depends_on") or []:
            if dep in start_order:
                successors.setdefault(str(dep), []).append(candidate["start_id"])
    for idx, s in enumerate(starts):
        next_sid = start_order[idx + 1] if idx + 1 < len(start_order) else None
        legal = successors.get(s["start_id"], [])
        if not legal and next_sid:
            legal = [next_sid]
        default_hc = make_handoff_contract(s, next_sid, legal)
        provided = s.get("handoff_contract") if isinstance(s.get("handoff_contract"), dict) else {}
        s["handoff_contract"] = {**default_hc, **provided}

    # One enriched view per Task: context file, ledger and verifier must agree.
    autofill_quality = (plan.get("quality_autofill") is True and plan.get("legacy") is True) or not plan.get("hardening")
    task_views = {t["task_id"]: enrich_task(t, autofill=autofill_quality) for t in tasks}
    gates_by_task: dict[str, list] = {}
    for a in plan.get("acceptance") or []:
        if not isinstance(a, dict):
            continue
        ids = list(a.get("task_ids") or [])
        if a.get("task_id"):
            ids.append(a["task_id"])
        for tid in dict.fromkeys(str(x) for x in ids if x):
            gates_by_task.setdefault(tid, []).append(a)
    for tid, view in task_views.items():
        view["acceptance_gates"] = gates_by_task.get(tid, [])
        view["tdd_cases"] = list((next((t for t in tasks if t["task_id"] == tid), {}) or {}).get("tdd_cases") or [])
        if tdd_policy != "OFF":
            view["tdd_case_policy"] = tdd_policy
        view["test_matrix"] = ([c for c in (plan.get("test_matrix") or [])
                                if isinstance(c, dict) and str(c.get("task_id")) == tid]
                               if tdd_policy != "OFF" else [])
    for s in starts:
        s["integration_gate"] = next((a for a in (plan.get("acceptance") or [])
                                       if (a.get("acceptance_id") or a.get("gate_id")) == s.get("integration_acceptance_id")), None)

    # START and Task context files.
    # Task/START contexts read every canonical source, not only PRD.
    prd_index = {"statements": [], "sections": []}
    source_dir = root / "EXECUTION/SOURCE_INDEX"
    if source_dir.is_dir():
        for source_path in sorted(source_dir.glob("*.json")):
            source_doc = load(source_path)
            if not isinstance(source_doc, dict):
                continue
            view = build_source_index.plan_view(source_doc, str(source_doc.get("kind") or "PRD"))
            for section in view.get("sections") or []:
                if isinstance(section, dict):
                    prd_index["sections"].append(section)
            for row in view.get("statements") or []:
                if isinstance(row, dict):
                    tagged = dict(row)
                    tagged["source_key"] = str(source_doc.get("source_id") or source_path.stem)
                    tagged["source_kind"] = str(source_doc.get("kind") or "PRD")
                    prd_index["statements"].append(tagged)
    else:
        prd_index_path = root / "EXECUTION/PRD_INDEX.json"
        prd_index = load(prd_index_path) if prd_index_path.is_file() else {}
    start_paths, task_paths = {}, {}
    for s in starts:
        text = start_md(s, prd_index)
        rel = f"construction/starts/{s['start_id']}.md"
        start_paths[s["start_id"]] = (rel, text)
        if write:
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        elif not (root / rel).is_file() or (root / rel).read_text(encoding="utf-8") != text:
            errors.append(f"{rel}: differs from plan")
    for t in tasks:
        text = task_md(task_views[t["task_id"]], prd_index)
        rel = f"construction/tasks/{t['task_id']}.md"
        task_paths[t["task_id"]] = (rel, text)
        if write:
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        elif not (root / rel).is_file() or (root / rel).read_text(encoding="utf-8") != text:
            errors.append(f"{rel}: differs from plan")

    # Normalized effective plan + execution ledgers.
    coverage_by_task = {}
    for row in plan.get("coverage") or []:
        if isinstance(row, dict) and row.get("task_id"):
            coverage_by_task.setdefault(row["task_id"], []).append(row.get("source_id") or row.get("statement_id"))
    plan_tasks = []
    for t in tasks:
        src_rel, src_text = task_paths[t["task_id"]]
        v = task_views[t["task_id"]]
        impact = v["impact_profile"]
        quality = v["quality_selection"]
        focused = v.get("focused_E2E_or_NA_reason")
        formal_plan = v.get("formal_test_plan")
        plan_tasks.append({
            "task_id": t["task_id"], "start_id": t["start_id"],
            "title": t.get("title") or t["task_id"],
            "status": t.get("status") or "NOT_STARTED",
            "source_path": "ONEPACK_PLAN.json", "source_sha256": sha_text((root / "ONEPACK_PLAN.json").read_text(encoding="utf-8")) if (root / "ONEPACK_PLAN.json").is_file() else None,
            "capsule_path": src_rel, "capsule_sha256": sha_text(src_text),
            "write_paths": t.get("write_paths") or t.get("write_scopes") or [],
            "test_paths": t.get("test_paths") or [],
            "acceptance_ids": t.get("acceptance_ids") or [],
            "verification_scope": t.get("verification_scope"),
            "acceptance_layer": t.get("acceptance_layer"),
            "depends_on": t.get("depends_on") or [],
            "source_requirements": t.get("source_requirements") or t.get("source_refs") or coverage_by_task.get(t["task_id"]) or [],
            "user_jobs": t.get("user_jobs") or [],
            "observable_outcome": t.get("observable_outcome") or t.get("title") or "",
            "slice_basis": t.get("slice_basis") or "",
            "domain_objects": t.get("domain_objects") or [],
            "model_refs": t.get("model_refs") or [],
            "index_ref": t.get("index_ref"),
            "business_object": t.get("business_object"),
            "transaction_boundary": t.get("transaction_boundary"),
            "observable_readback": t.get("observable_readback"),
            "states": t.get("states") or [],
            "permissions": t.get("permissions") or [],
            "dependencies": t.get("depends_on") or [],
            "read_write_scope": t.get("write_paths") or t.get("write_scopes") or [],
            "acceptance_invariants": t.get("acceptance_invariants") or [],
            "design_and_architecture_decisions": t.get("design_and_architecture_decisions") or [],
            "affected_layers": t.get("affected_layers") or [],
            "external_capability_plan": t.get("external_capability_plan"),
            "capability_decision": t.get("capability_decision"),
            "specialist_review_plan": t.get("specialist_review_plan"),
            "provider_ids": t.get("provider_ids") or [],
            "route_ids": t.get("route_ids") or [],
            "page_ids": t.get("page_ids") or [],
            "journey_ids": t.get("journey_ids") or [],
            "design_system_id": t.get("design_system_id"),
            "tokens_ref": t.get("tokens_ref"),
            "component_refs": t.get("component_refs") or [],
            "TDD_or_equivalent_check": t.get("TDD_or_equivalent_check") or "RED/GREEN/REFACTOR or documented EQUIVALENT_CHECK",
            "tdd_cases": list(t.get("tdd_cases") or []),
            **({"tdd_cases_overflow": list(t.get("tdd_cases_overflow") or [])}
               if tdd_policy != "OFF" and t.get("tdd_cases_overflow") else {}),
            **({"tdd_case_policy": tdd_policy,
                "test_matrix": [c for c in (plan.get("test_matrix") or [])
                                if isinstance(c, dict) and str(c.get("task_id")) == t["task_id"]],
                "behaviors": [b for b in (t.get("behaviors") or []) if isinstance(b, dict)],
                "derivation_ids": [str(x) for x in (t.get("derivation_ids") or [])]}
               if tdd_policy != "OFF" else {}),
            "formal_test_plan": formal_plan,
            "focused_E2E_or_NA_reason": focused,
            "regression_risk": t.get("regression_risk"),
            "reviewer_independence": t.get("reviewer_independence"),
            "environment_permission": t.get("environment_permission"),
            "rollback_or_recovery": t.get("rollback_or_recovery"),
            "evidence_destination": t.get("evidence_destination") or "evidence/",
            "impact_profile": impact,
            "quality_selection": quality,
            "e2e_binding": t.get("e2e_binding"),
            "review_roles": t.get("review_roles") or [],
            "review_mode": t.get("review_mode"),
            "ux_journeys": t.get("ux_journeys") or [],
            "ux_decisions": t.get("ux_decisions") or [],
            "design_baseline_id": t.get("design_baseline_id"),
            "design_baseline_na_reason": t.get("design_baseline_na_reason"),
            "prototype_refs": t.get("prototype_refs") or [],
            "ux_journeys_na_reason": t.get("ux_journeys_na_reason"),
            "ux_decisions_na_reason": t.get("ux_decisions_na_reason"),
            "form_friction_na_reason": t.get("form_friction_na_reason"),
            "form_friction_contract": t.get("form_friction_contract"),
        })
    plan_starts = []
    for s in starts:
        plan_starts.append({
            "start_id": s["start_id"], "name": s.get("objective") or s.get("title") or s.get("name") or s["start_id"],
            "objective": s.get("objective") or s.get("title") or s.get("name") or s["start_id"],
            "task_ids": s.get("task_ids") or [],
            "included_tasks": s.get("task_ids") or [],
            "integration_acceptance_id": s.get("integration_acceptance_id"),
            "integration_gate": next((a for a in (plan.get("acceptance") or []) if (a.get("acceptance_id") or a.get("gate_id")) == s.get("integration_acceptance_id")), None),
            "stage_scope": s.get("stage_scope"),
            "requires_start": s.get("depends_on") or [],
            "dependencies": s.get("depends_on") or [],
            "regression_scope": s.get("regression_scope"),
            "regression_na_reason": s.get("regression_na_reason"),
            "integration_journeys": s.get("integration_journeys") or [],
            "shared_contracts": s.get("shared_contracts") or [],
            "environments": s.get("environments") or [],
            "risk": s.get("risk"),
            "stage_review_mode": s.get("stage_review_mode"),
            "stage_ab_required": s.get("stage_ab_required"),
            "no_new_stage_risk_reason": s.get("no_new_stage_risk_reason"),
            "out_of_scope": s.get("out_of_scope") or [],
            "gates": s.get("stage_gates") or s.get("gates") or s.get("pass_conditions") or [],
            "stage_gates": s.get("stage_gates") or s.get("gates") or s.get("pass_conditions") or [],
            "stop_boundary": s.get("stop_boundary") or "Complete this START; STOP; do not auto-advance.",
            "required_stage_tests": s.get("required_stage_tests") or [],
            "handoff_contract": s.get("handoff_contract"),
            "sort_order": starts.index(s),
        })
    deployment_contract = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
    if not deployment_contract and str(plan.get("source_mode") or "").upper() == "TECH_DESIGN_ONLY":
        deployment_contract = {"applicability": "NOT_APPLICABLE",
                               "reason": "TECH_DESIGN_ONLY package has no product deployment claim"}
    raw_providers = plan.get("provider_contract") if isinstance(plan.get("provider_contract"), list) and plan.get("provider_contract") else (deployment_contract.get("providers") or [])
    provider_contract = [normalize_provider(p) for p in raw_providers if isinstance(p, dict)]
    for provider in provider_contract:
        if not provider.get("task_ids"):
            provider["task_ids"] = [t["task_id"] for t in plan_tasks
                                    if provider.get("provider_id") in (t.get("provider_ids") or [])]
    ux_contract = plan.get("ux_design_contract") if isinstance(plan.get("ux_design_contract"), dict) else {}
    ui_policy = plan.get("ui_construction_policy") if isinstance(plan.get("ui_construction_policy"), dict) else {}
    if not ui_policy and ux_contract:
        ui_policy = {
            "authority": "PRODUCT_JOURNEY_AND_APPROVED_DESIGN_THEN_EXISTING_COMPONENTS",
            "framework": plan.get("ui_framework") or "PROJECT_DECLARED",
            "design_system": ux_contract.get("design_system") or {},
            "reuse_order": ["approved design system", "existing project components",
                            "optional external reference", "new local component"],
            "external_skill": {"mandatory": False, "candidate_id": None,
                               "usage": "OPTIONAL_ONLY_WHEN_CURRENT_UI_TASK_BENEFITS"},
            "acceptance": {"state": "NOT_RUN", "never_assume_pass": True},
        }
    design_baseline_md = ""
    if ux_contract:
        ds = ux_contract.get("design_system") if isinstance(ux_contract.get("design_system"), dict) else {}
        baseline = ux_contract.get("baseline") if isinstance(ux_contract.get("baseline"), dict) else {}
        inputs = ux_contract.get("design_inputs") if isinstance(ux_contract.get("design_inputs"), list) else []
        gaps = ux_contract.get("gaps") if isinstance(ux_contract.get("gaps"), list) else []
        design_baseline_md = "\n".join([
            "# 设计方向与视觉基线", "",
            f"- applicability: {ux_contract.get('applicability')}",
            f"- design system: {ds.get('design_system_id') or '-'}",
            f"- tokens: {ds.get('tokens_ref') or '-'}",
            f"- components: {ds.get('components_ref') or '-'}",
            f"- baseline: {baseline.get('baseline_id') or '-'} ({baseline.get('status') or 'MISSING'})",
            f"- baseline source: {baseline.get('source') or '-'}",
            f"- review role: {baseline.get('review_role') or '-'}",
            "", "## Inputs",
            *[f"- {x.get('kind')}: {x.get('source') or '-'} [{x.get('status')}]" for x in inputs if isinstance(x, dict)],
            "", "## Gaps",
            *[f"- {x}" for x in gaps], "",
        ])
    journey_registry = [j for j in (plan.get("journey_registry") or []) if isinstance(j, dict)]
    capability_contract = plan.get("capability_contract") if isinstance(plan.get("capability_contract"), dict) else {}
    change_bindings = [x for x in (plan.get("change_bindings") or []) if isinstance(x, dict)]
    shape = str(plan.get("shape") or deployment_contract.get("shape") or "UNKNOWN")
    cognition_decl = plan.get("cognition_contract") if isinstance(plan.get("cognition_contract"), dict) else {}
    # A generated package cannot disable cognition or lower its thresholds.
    cognition_contract = {
        "schema_version": "1.0",
        "enabled": True,
        "mode": "PACKAGE",
        "brief_version": "cognition-brief/v1",
        "challenge_size": min(1000, max(10, _int(cognition_decl.get("challenge_size"), 10))),
        "pass_percent": min(100, max(80, _int(cognition_decl.get("pass_percent"), 80))),
        "max_identity_misses": min(1, max(0, _int(cognition_decl.get("max_identity_misses"), 1))),
        "core_f_similarity": min(1.0, max(0.6, _float(cognition_decl.get("core_f_similarity"), 0.6))),
        "core_ras_similarity": min(1.0, max(0.6, _float(cognition_decl.get("core_ras_similarity"), 0.6))),
        "require_ras": plan.get("legacy") is not True,
        "plan_digest": new_digest,
        "authority": "DERIVED_PROJECTION_NOT_SOURCE",
        "package_required": cognition_decl.get("package_required") is True,
        "scope": {
            "starts": [str(s.get("start_id")) for s in starts],
            "tasks": [str(t.get("task_id")) for t in tasks],
        },
    }
    try:
        model_cog = json.loads((root / "MODEL/COGNITION.json").read_text(encoding="utf-8"))
        if isinstance(model_cog, dict) and model_cog.get("index_digest"):
            cognition_contract["model_index_digest"] = model_cog.get("index_digest")
            cognition_contract["model_source_digest"] = model_cog.get("source_digest")
    except Exception:
        pass
    effective = {"schema": "ONEPACK_CURRENT_V1", "status": "PREPARED_NOT_EXECUTED",
                 "audit_schema_version": "2.0",
                 "hardening": plan.get("hardening") is True,
                 "legacy": plan.get("legacy") is True,
                 "profile": plan.get("profile"),
                 "package_scope": plan.get("package_scope"),
                 "model_required": plan.get("model_required"),
                 "quality_autofill": plan.get("quality_autofill") is True,
                 "per_must_gates": plan.get("per_must_gates") is True,
                 "per_must_gates_explicit": str(plan.get("per_must_gates_source") or "") == "MAPPING",
                 "per_must_gates_reason": plan.get("per_must_gates_reason"),
                 "local_gate_policy": plan.get("local_gate_policy"),
                 "ux_page_gates": plan.get("ux_page_gates") is not False,
                 "ux_page_gates_reason": plan.get("ux_page_gates_reason"),
                 "provider_negatives_required": plan.get("provider_negatives_required") is True,
                 "tdd_git_mode": plan.get("tdd_git_mode"),
                 "source_round": plan.get("source_round"),
                 "units": plan.get("units") or [],
                 "semantic_planning": plan.get("semantic_planning"),
                 "semantic_owner_ledger_required": plan.get("semantic_owner_ledger_required"),
                 "semantic_owner_ledger_path": plan.get("semantic_owner_ledger_path"),
                 "semantic_owner_max_per_task": plan.get("semantic_owner_max_per_task"),
                 "prd_derivation": plan.get("prd_derivation"),
                 "derivation_required": plan.get("derivation_required"),
                 "ledger_owners": plan.get("ledger_owners"),
                 "release_contract": plan.get("release_contract"),
                 "deployment_contract": deployment_contract,
                 "provider_contract": provider_contract,
                 "journey_registry": journey_registry,
                 "capability_contract": capability_contract,
                 "change_bindings": change_bindings,
                 "shape": shape,
                 "production_obligations": plan.get("production_obligations"),
                 "runner_contract": plan.get("runner_contract"),
                 "plan_decisions_path": plan.get("plan_decisions_path") or "PLAN_DECISIONS.md",
                 "plan_signatures": plan_signatures(plan),
                 "signature_fields": list(MIGRATION_FIELDS) + (
                     list(TDD_MIGRATION_FIELDS) if tdd_policy != "OFF" else []),
                 "runtime_data_policy": plan.get("runtime_data_policy"),
                 "provider_contract": provider_contract,
                 "ux_design_contract": ux_contract,
                 "ui_construction_policy": ui_policy,
                 "cognition_contract": cognition_contract,
                 "starts": plan_starts, "tasks": plan_tasks,
                 "coverage": plan.get("coverage") or [],
                 "discovery": plan.get("discovery"), "delta": plan.get("delta"),
                 "parallel_groups": plan.get("parallel_groups"),
                 "system_gates": system_gates,
                 "compiler": plan.get("compiler"),
                 "generated_by": plan.get("generated_by"),
                 "plan_digest": new_digest}
    if tdd_policy != "OFF":
        effective.update({
            "tdd_case_policy": tdd_policy,
            "tdd_case_source": plan.get("tdd_case_source"),
            "test_matrix": plan.get("test_matrix") or [],
            "behavior_matrix": plan.get("behavior_matrix") or [],
        })
    # Legacy packages keep their exact byte shape; a new nullable key would
    # break the v5.24.1 golden. Generated plans may carry a null harness.
    if plan.get("e2e_harness") is not None or plan.get("legacy") is not True:
        effective["e2e_harness"] = plan.get("e2e_harness")
    if (plan.get("journey_na") is not None or plan.get("page_na") is not None
            or plan.get("legacy") is not True):
        effective["journey_na"] = plan.get("journey_na")
        effective["page_na"] = plan.get("page_na")
    effective["content_digest"] = content_digest(effective)

    planned_ownership = plan.get("test_ownership") if isinstance(plan.get("test_ownership"), list) else []
    if planned_ownership:
        test_ownership = [x for x in planned_ownership if isinstance(x, dict)]
    else:
        by_test: dict[str, dict] = {}
        for t in plan_tasks:
            for path in t.get("test_paths") or []:
                row = by_test.setdefault(str(path), {
                    "test_target": str(path), "kind": "TASK_LOCAL",
                    "owner_task": None, "consumer_tasks": [], "tasks": [],
                    "canonical_owner_start": None, "integration_owner": None,
                    "consumer_proof_modes": [],
                })
                if t["task_id"] not in row["tasks"]:
                    row["tasks"].append(t["task_id"])
        for row in by_test.values():
            if len(row["tasks"]) == 1:
                row["owner_task"] = row["tasks"][0]
            elif row["tasks"]:
                row["kind"] = "SHARED_TEST_EXCLUSIVE"
                row["consumer_tasks"] = list(row["tasks"])
                row["owner_task"] = None
        test_ownership = sorted(by_test.values(), key=lambda x: x["test_target"])

    exec_starts = {"version": "ONEPACK-V1", "plan_digest": new_digest, "status": "PREPARED_NOT_EXECUTED",
                   "count": len(starts), "task_count": len(tasks),
                   "starts": [{"start_id": s["start_id"], "title": s.get("title") or s.get("name") or s["start_id"],
                               "objective": s.get("objective") or s.get("title") or s.get("name") or s["start_id"],
                               "task_ids": s.get("task_ids") or [], "integration_acceptance_id": s.get("integration_acceptance_id"), "depends_on": s.get("depends_on") or [],
                               "regression_scope": s.get("regression_scope"),
                               "regression_na_reason": s.get("regression_na_reason"),
                               "integration_journeys": s.get("integration_journeys") or [],
                               "shared_contracts": s.get("shared_contracts") or [],
                               "environments": s.get("environments") or [], "risk": s.get("risk"),
                               "out_of_scope": s.get("out_of_scope") or [],
                               "stage_gates": s.get("stage_gates") or s.get("gates") or s.get("pass_conditions") or [],
                               "stop_boundary": s.get("stop_boundary") or "STOP after this START",
                               "stage_review_mode": s.get("stage_review_mode"),
                               "stage_ab_required": s.get("stage_ab_required"),
                               "no_new_stage_risk_reason": s.get("no_new_stage_risk_reason"),
                               "task_review_refs": s.get("task_review_refs") or [],
                               "case_run_refs": s.get("case_run_refs") or [],
                               "handoff_contract": s.get("handoff_contract"),
                               "start_status": "NOT_STARTED", "pass_conditions": s.get("gates") or s.get("pass_conditions") or [],
                               "no_auto_advance": True} for s in starts]}
    exec_tasks = {"version": "ONEPACK-V1", "plan_digest": new_digest, "status": "PREPARED_NOT_EXECUTED", "count": len(tasks), "tasks": plan_tasks}

    # Preserve execution state for unchanged Tasks; plan migrations only keep
    # explicitly preserved IDs, never silently reuse modified evidence.
    preserve_ids = set()
    if old_digest and str(old_digest) == str(new_digest):
        preserve_ids = {t["task_id"] for t in plan_tasks}
    elif isinstance(migration_out, dict):
        preserve_ids = {str(x) for x in ((migration_out.get("diff") or {}).get("preserved_task_ids") or [])}
    if preserve_ids:
        old_starts_doc = {}
        old_tasks_doc = {}
        try:
            old_starts_doc = load(root / "EXECUTION/STARTS.json") or {}
            old_tasks_doc = load(root / "EXECUTION/TASKS.json") or {}
        except Exception:
            pass
        old_start_by = {str(x.get("start_id")): x for x in (old_starts_doc.get("starts") or []) if isinstance(x, dict)}
        old_task_by = {str(x.get("task_id")): x for x in (old_tasks_doc.get("tasks") or []) if isinstance(x, dict)}
        for start in exec_starts["starts"]:
            members = {str(x) for x in (start.get("task_ids") or [])}
            if members and not members <= preserve_ids:
                continue
            old_start = old_start_by.get(str(start.get("start_id")))
            if not old_start:
                continue
            for key in ("start_status", "start_commit_sha", "start_commit_tree",
                        "start_commit_candidate", "integrated_tree", "commit_scope",
                        "included_task_commits", "stage_review_mode", "no_new_stage_risk_reason",
                        "task_review_refs", "case_run_refs", "newly_executed_cases",
                        "reused_evidence", "closed_at", "close_gate"):
                if old_start.get(key) is not None:
                    start[key] = old_start[key]
        for task in exec_tasks["tasks"]:
            if str(task.get("task_id")) not in preserve_ids:
                continue
            old_task = old_task_by.get(str(task.get("task_id")))
            if not old_task:
                continue
            for key in ("status", "evidence_refs", "candidate_tree", "commit_sha", "commit_tree",
                        "commit_candidate", "completed_at", "review_refs", "evidence_id",
                        "status_source", "done_receipt", "verified_at"):
                if old_task.get(key) is not None:
                    task[key] = old_task[key]

    source_mode = str(plan.get("source_mode") or "PRD_ONLY").upper()
    coverage = []
    for row in plan.get("coverage") or []:
        out_row = {
            "source_id": row.get("source_id") or row.get("statement_id"),
            "source_locator": row.get("source_locator"),
            "section_id": row.get("section_id"),
            "class": row.get("class") or "MUST",
            "statement": row.get("statement") or "",
            "responsibility": "ASSIGNED",
            "delivery_status": "SPECIFIED",
            "coverage": "UNCOVERED",
            "task_id": row.get("task_id"),
            "case_ids": row.get("case_ids") or [],
            "start_id": row.get("start_id") or next((t["start_id"] for t in plan_tasks if t["task_id"] == row.get("task_id")), None),
            "evidence_id": None,
        }
        if source_mode != "PRD_ONLY":
            out_row["source_key"] = row.get("source_key") or "prd"
            out_row["source_kind"] = row.get("source_kind") or "PRD"
        coverage.append(out_row)
    if preserve_ids:
        old_cov = {}
        try:
            old_cov = load(root / "EXECUTION/COVERAGE.json") or {}
        except Exception:
            pass
        old_cov_by = {str(r.get("source_id")): r for r in (old_cov.get("requirements") or []) if isinstance(r, dict)}
        for row in coverage:
            old_row = old_cov_by.get(str(row.get("source_id")))
            if not old_row:
                continue
            if str(row.get("task_id") or "") not in preserve_ids:
                continue
            for key in ("coverage", "delivery_status", "evidence_id", "task_id", "start_id"):
                if old_row.get(key) is not None:
                    row[key] = old_row[key]
    tdd_policy = str(plan.get("tdd_case_policy") or "OFF").upper()
    acc = []
    service_gates = {binding["service_acceptance_id"] for t in tasks
                     if isinstance(binding := t.get("e2e_binding"), dict)
                     and isinstance(binding.get("service_acceptance_id"), str)}
    for a in (plan.get("acceptance") or []):
        if not isinstance(a, dict):
            continue
        layer = a.get("layer") or "TASK_FOCUSED"
        gate = {
            "gate_id": a.get("acceptance_id") or a.get("gate_id"),
            "task_ids": a.get("task_ids") or ([a["task_id"]] if a.get("task_id") else []),
            "statement_id": (a.get("statement_id") if tdd_policy == "OFF"
                             else (a.get("statement_id")
                                   or ((a.get("statement_ids") or [None])[0]))),
            "layer": layer,
            "first_run_due": a.get("first_run_due") or quality_rules.LAYER_DUE.get(layer, "TASK"),
            "command": a.get("command") or "", "oracle": a.get("oracle") or "",
            "source_requirements": a.get("source_requirements") or [],
            "required_artifacts": a.get("required_artifacts") or [],
            "conditional_artifacts": a.get("conditional_artifacts") or [],
            "page_id": a.get("page_id"), "page_actor": a.get("page_actor"),
            "surface": a.get("surface") or a.get("platform"),
            "viewport": a.get("viewport"), "axe": a.get("axe"),
            "keyboard": a.get("keyboard"), "touch": a.get("touch"),
            "state_case_ids": a.get("state_case_ids") or [],
            "base_case_id": a.get("base_case_id"),
            "source_key": a.get("source_key"),
            "status": "NOT_RUN",
        }
        if plan.get("legacy") is not True:
            gate.update({
                "browsers": a.get("browsers") or [],
                "viewports": a.get("viewports") or [],
                "locators": a.get("locators") or {},
                "expected_visible_state": a.get("expected_visible_state"),
                "axe_scope": a.get("axe_scope"),
                "axe_url": a.get("axe_url"),
                "axe_state": a.get("axe_state"),
                "axe_tags": a.get("axe_tags"),
                "axe_engine": a.get("axe_engine"),
                "axe_engine_version": a.get("axe_engine_version"),
                "axe_engine_sha256": a.get("axe_engine_sha256"),
                "axe_equivalent_scope": a.get("axe_equivalent_scope"),
                "axe_adapter": a.get("axe_adapter"),
                "axe_state_selector": a.get("axe_state_selector"),
                "axe_state_probe": a.get("axe_state_probe"),
                "keyboard_sequence": a.get("keyboard_sequence") or [],
                "keyboard_return": a.get("keyboard_return"),
                "touch_target_px": a.get("touch_target_px"),
                "visual_baseline": a.get("visual_baseline"),
                "viewport_px": a.get("viewport_px"),
            })
        if gate["gate_id"] in service_gates:
            gate.update({key: a[key] for key in ("readback", "operation_ids", "browser_project") if key in a})
        # Lossless execution projection: the plan's structured acceptance
        # fields must survive into the runtime ledger regardless of the TDD
        # policy. TDD OFF changes case derivation, not the business contract.
        gate.update({
            "negative": a.get("negative") or [],
            "db_assertions": a.get("db_assertions") or [],
            "readback": a.get("readback"),
            "expected_http": a.get("expected_http") or [],
            "expected_errors": a.get("expected_errors") or [],
            "fixtures": a.get("fixtures") or [],
            "replay": a.get("replay") or [],
            "concurrency": a.get("concurrency") or [],
            "ledger_assertions": a.get("ledger_assertions") or [],
            "provider_failure": a.get("provider_failure") or [],
            "statement_ids": a.get("statement_ids") or (
                [a["statement_id"]] if a.get("statement_id") else []),
            "merged_from": a.get("merged_from") or [],
            "operation_ids": a.get("operation_ids") or [],
            "layers": a.get("layers") or [],
            "technique": a.get("technique"),
            "browser_project": a.get("browser_project"),
            "test_path": a.get("test_path"),
            "generated_by": a.get("generated_by"),
        })
        if "expected" in a:
            gate["expected"] = a.get("expected")
        if "participants" in a:
            gate["participants"] = a.get("participants")
        if "journeys" in a:
            gate["journeys"] = a.get("journeys")
        # A declared DB assertion needs the snapshot that proves it. The
        # artifact check compares every declared string with assertions[].
        if gate.get("db_assertions") and plan.get("legacy") is not True \
                and "db_snapshot" not in (gate.get("required_artifacts") or []):
            gate["required_artifacts"] = (list(gate.get("required_artifacts") or [])
                                          + ["db_snapshot"])
        acc.append(gate)
    if preserve_ids:
        old_acc = {}
        try:
            old_acc = load(root / "EXECUTION/ACCEPTANCE.json") or {}
        except Exception:
            pass
        old_gate_by = {str(g.get("gate_id") or g.get("acceptance_id")): g for g in (old_acc.get("gates") or []) if isinstance(g, dict)}
        for gate in acc:
            old_gate = old_gate_by.get(str(gate.get("gate_id")))
            if not old_gate:
                continue
            gate_tasks = {str(x) for x in (gate.get("task_ids") or ([gate.get("task_id")] if gate.get("task_id") else []))}
            if gate_tasks and not gate_tasks <= preserve_ids:
                continue
            for key in ("status", "evidence_refs", "evidence_id", "run_id", "result", "completed_at", "limitations"):
                if old_gate.get(key) is not None:
                    gate[key] = old_gate[key]
    errors.extend(projection_losses(plan.get("acceptance") or [], acc))
    groups = plan.get("parallel_groups") if isinstance(plan.get("parallel_groups"), list) else []
    execution_mode = "TASK_PARALLEL" if groups else "SINGLE_NEXT"
    state = {"package_version": plan.get("package", {}).get("version", "v0.1"),
             "execution_mode": execution_mode,
             "current_start": starts[0]["start_id"],
             "current_task": (starts[0].get("task_ids") or [None])[0],
             "last_passed_task": None, "release_status": "NOT_STARTED",
             "prepared_starts": [s["start_id"] for s in starts],
             "eligible_starts": [s["start_id"] for s in starts if not (s.get("depends_on") or [])],
             "blocked_until_previous_pass": [s["start_id"] for s in starts if s.get("depends_on")],
             "acceptance_rows": len(acc), "product_status": "NOT_IMPLEMENTED",
             "plan_digest": new_digest,
             "notes": ["All STARTs are prepared; only the first is initially executable.", "Package-stage acceptance is NOT_RUN; it is not product acceptance."]}
    if preserve_ids:
        old_state = {}
        try:
            old_state = load(root / "state/STATE.json") or {}
        except Exception:
            pass
        if old_state.get("current_start") in {s["start_id"] for s in starts}:
            state["current_start"] = old_state["current_start"]
        if old_state.get("current_task") in {t["task_id"] for t in tasks}:
            state["current_task"] = old_state["current_task"]
        for key in ("last_passed_task", "release_status", "product_status", "execution_mode"):
            if old_state.get(key) is not None:
                state[key] = old_state[key]
    closed_statuses = {"CLOSED_DONE", "COMPLETED", "DONE"}
    closed_starts = {str(x.get("start_id")) for x in exec_starts["starts"]
                     if str(x.get("start_status") or x.get("status")).upper() in closed_statuses}
    def dep_start_id(dep):
        dep = str(dep)
        return dep[:-6] if dep.endswith("_CLOSE") and dep[:-6] in {x["start_id"] for x in starts} else dep

    state["eligible_starts"] = [s["start_id"] for s in starts
                                if str(s.get("start_status") or s.get("status")).upper() not in closed_statuses
                                and all(dep_start_id(d) in closed_starts for d in (s.get("depends_on") or []))]
    state["blocked_until_previous_pass"] = [s["start_id"] for s in starts
                                            if any(dep_start_id(d) not in closed_starts for d in (s.get("depends_on") or []))]
    handoff = {
        "schema_version": "1.0", "generated_from": "state/STATE.json",
        "as_of": plan.get("as_of") or "2026-11-25T00:00:00Z",
        "package": {"name": plan.get("package", {}).get("name", "OnePack"),
                    "version": plan.get("package", {}).get("version", "v0.1")},
        "chain": {"id": plan.get("chain_id") or "CHAIN", "plan_digest": plan.get("plan_digest") or effective["plan_digest"],
                  "status": "PAUSED"},
        "current": {"start_id": state["current_start"], "task_id": state["current_task"], "task_state": None},
        "resume_point": {"last_completed_gate": None, "first_incomplete_gate": state["current_start"],
                         "candidate_tree": None, "active_leases": []},
        "completed_task_commits": [], "completed_task_runs": [], "reviewer_runs": [],
        "external_side_effects": [], "blockers": [],
        "stale_checks": [],
        "next_legal_action": {"type": "ASK_USER", "target": f"authorize {state['current_start']}", "owner": "user"},
        "start_handoffs": "EXECUTION/START_HANDOFFS.json",
        "cognition_reload_required": True,
    }
    state["next_legal_action"] = (
        f"{handoff['next_legal_action']['type']}: {handoff['next_legal_action']['target']}")
    start_handoffs = {
        "schema_version": "1.0",
        "generated_from": "construction/effective-plan.json",
        "as_of": handoff["as_of"],
        "policy": {"one_start_per_user_turn": True, "stop_after_close": True,
                   "state_source": "state/STATE.json", "no_auto_advance": True},
        "starts": [s.get("handoff_contract") for s in plan_starts if s.get("handoff_contract")],
    }
    run_state = {
        "generated_from": "state/STATE.json",
        "as_of": handoff["as_of"],
        "phase": "PREPARED_NOT_EXECUTED",
        "chain_id": handoff["chain"]["id"],
        "chain_status": handoff["chain"]["status"],
        "authorization_status": "PENDING",
        "current_start": state["current_start"],
        "current_task": state["current_task"],
        "tasks_planned": len(tasks),
        "acceptance_planned": len(acc),
        "product_status": "NOT_IMPLEMENTED",
        "production_go": False,
        "package_version": plan.get("package", {}).get("version", "v0.1"),
        "next_legal_action": f"{handoff['next_legal_action']['type']}: {handoff['next_legal_action']['target']}",
    }
    if old_digest and str(old_digest) == str(new_digest):
        try:
            old_handoff = load(root / "HANDOFF.json") or {}
        except Exception:
            old_handoff = {}
        for key in ("completed_task_commits", "completed_task_runs", "reviewer_runs",
                    "external_side_effects", "blockers", "stale_checks"):
            if isinstance(old_handoff.get(key), list) and old_handoff[key]:
                handoff[key] = old_handoff[key]
    # A failing/stale team audit or an explicit blocker means the next legal
    # action is STOP, not an invitation to authorize the current START.
    try:
        audit_gate = load(root / "EXECUTION/TEAM_AUDIT_GATE.json") or {}
    except Exception:
        audit_gate = {}
    audit_failed = bool(audit_gate) and str(audit_gate.get("result") or "").upper() not in {
        "PASS", "PASS_WITH_LIMITATIONS"}
    if not audit_failed:
        handoff["blockers"] = [
            b for b in (handoff.get("blockers") or [])
            if "TEAM_AUDIT" not in str(b.get("code") if isinstance(b, dict) else b)]
    audit_codes = {str(b.get("code") if isinstance(b, dict) else b) for b in (handoff.get("blockers") or [])}
    if audit_failed and "TEAM_AUDIT_PENDING" not in audit_codes:
        handoff["blockers"].append({
            "code": "TEAM_AUDIT_PENDING",
            "detail": f"team audit result={audit_gate.get('result')}; close P0/P1 before authorizing {state['current_start']}",
        })
    if handoff["blockers"]:
        handoff["next_legal_action"] = {
            "type": "STOP",
            "target": f"resolve package blockers before authorizing {state['current_start']}",
            "owner": "agent",
        }
        run_state["next_legal_action"] = (
            f"STOP: {handoff['next_legal_action']['target']}")
        state["blockers"] = sorted({str(b.get("code") if isinstance(b, dict) else b)
                                    for b in handoff["blockers"]})
        run_state["blockers"] = state["blockers"]
        state["notes"] = list(state.get("notes") or []) + [
            f"{state['current_start']} is NOT authorized while package blockers remain."
        ]
    if (root / "EXECUTION/SOURCE_INDEX").is_dir():
        trace_doc = "EXECUTION/SOURCE_INDEX/"
    elif (root / "EXECUTION/PRD_INDEX.json").is_file():
        trace_doc = "CURRENT_SPEC/PRD_INDEX.md"
    else:
        trace_doc = "CURRENT_SPEC/TECH_DESIGN_INDEX.md"
    current_task_doc = (f"construction/tasks/{state['current_task']}.md"
                        if state.get("current_task") else "-")
    handoff_md = f"""# Handoff — {plan.get('package', {}).get('name', 'OnePack')}

- package / version: {plan.get('package', {}).get('name', 'OnePack')} / {plan.get('package', {}).get('version', 'v0.1')}
- chain / plan_digest: {handoff['chain']['id']} / {handoff['chain']['status']} / {handoff['chain']['plan_digest']}
- current START / Task: {state['current_start']} / {state['current_task']}
- resume_point: {handoff['resume_point']['first_incomplete_gate']} (state/STATE.json)
- START handoff registry: EXECUTION/START_HANDOFFS.json
- package index: PACKAGE_INDEX.md
- current Task context: {current_task_doc}
- source trace: {trace_doc}
- document graph: DOCUMENT_GRAPH.json
- completed_task_commits: {len(handoff['completed_task_commits'])}
- reviewer_runs: {len(handoff['reviewer_runs'])}
- external_side_effects: {len(handoff['external_side_effects'])}
- blockers: {len(handoff['blockers'])}
- next_legal_action: {handoff['next_legal_action']['type']} — {handoff['next_legal_action']['target']}
- cognition: reload the current brief and re-attest before acting; receipt identity is in EXECUTION/COGNITION_RECEIPTS.json
"""
    planned_delivery = plan.get("delivery_handoffs") if isinstance(plan.get("delivery_handoffs"), dict) else {}
    delivery_handoffs = {
        "schema_version": "1.0",
        "pages": planned_delivery.get("pages") or [],
        "sdk": planned_delivery.get("sdk") or [],
        "_rules": [
            "A page is not implemented until file, authorized API/SDK, and browser test are proven.",
            "An SDK candidate is not implemented until OpenAPI, typed contract, generated client, permission, and consumer round-trip are proven.",
            "Visual components cannot create business authority.",
        ],
    }
    readme = f"""# {plan.get('package', {}).get('name', 'OnePack')} — 施工包

- 状态：`PREPARED_NOT_EXECUTED`（scaffold；L6 未达成）
- 业务代码：`NOT_IMPLEMENTED`
- START：{len(starts)}；Task：{len(tasks)}；Acceptance：{len(acc)}（全部 `NOT_RUN`）
- 入口：`python3 -I scripts/onepack.py status --root .`；`start` 前先对该 START 跑 `cognition brief → challenge → attest`，回执为 `RELIABLE` 才放行
- 认知门：`EXECUTION/COGNITION_CONTRACT.json` + `EXECUTION/COGNITION_RECEIPTS.json`；brief 是派生投影，计划/Task/合同才是真源
- Task E2E：每个 Task 的 `e2e_binding` + `EXECUTION/JOURNEYS.json`；部署：`EXECUTION/DEPLOYMENT_CONTRACT.json` + `EXECUTION/DEPLOYMENT_INVENTORY.json`；均只到合同/证据槽，不宣称已运行。
- 独立审计：`EXECUTION/AUDIT_PLAN.json` 与角色 packet 由 `python3 -I scripts/finalize_package.py --phase build` 的 `team-audit-prepare` 步骤（`scripts/team_audit.py prepare --root .`）生成；每个角色写 receipt 后运行 `scripts/team_audit.py verify --root . --write`。`start` 要求审计 gate 通过。
- 变更控制：施工中的测试修订、工具登记、设计修订、竣工符合性、控制面扩展写 `EXECUTION/CHANGE_CONTROL.json`，并运行 `python3 -I scripts/change_control.py validate --root .`；规则见 `references/change-control.md`。
- 模式：`EXECUTION/MODE.json` 在施工前锁定 `rigor_mode/package_mode/profile`；入口先跑 `scripts/mode_route.py`，不要在任务中途静默换模式。

这不是已实现应用。按 START 逐个执行；每个 START 完成后 STOP + handoff。
"""
    package_templates = Path(__file__).resolve().parent.parent
    agent_entry = (package_templates / "AGENTS.md").read_text(encoding="utf-8") if (package_templates / "AGENTS.md").is_file() else "# Agent entry\n\nRead START_HERE.md and state/STATE.json.\n"
    claude_entry = (package_templates / "CLAUDE.md").read_text(encoding="utf-8") if (package_templates / "CLAUDE.md").is_file() else "# Claude entry\n\nFollow AGENTS.md.\n"
    skill_version = {}
    for candidate in (Path(__file__).resolve().parents[3] / "SKILL_VERSION.json",
                      Path(__file__).resolve().parents[1] / "SKILL_VERSION.json"):
        try:
            if candidate.is_file():
                skill_version = json.loads(candidate.read_text(encoding="utf-8"))
                break
        except Exception:
            continue
    existing_pointer = (load(root / "SPEC_POINTER.json")
                        if (root / "SPEC_POINTER.json").is_file() else {}) or {}
    spec_pointer = {
        "schema_version": "1.0",
        "spec_version": (skill_version.get("spec_version")
                         or existing_pointer.get("spec_version") or "v1.1"),
        "spec_sha256": (skill_version.get("spec_sha256")
                        or existing_pointer.get("spec_sha256") or ""),
        "spec_location": "engineering-delivery/references/spec.md",
        "authority": "EXTERNAL_SKILL_COPY_NOT_PACKAGE_COPY",
        "note": "The governing spec remains with the skill; this package binds its version and digest. Verify against the skill copy before changing a normative rule.",
    }
    manifest_md = f"""# Package manifest

- package / version: {plan.get('package', {}).get('name', 'OnePack')} / {plan.get('package', {}).get('version', 'v0.1')}
- starts / tasks / acceptance: {len(starts)} / {len(tasks)} / {len(acc)}
- product code: NOT_IMPLEMENTED
- acceptance: NOT_RUN / UNCOVERED
- immutable snapshot: MANIFEST.sha256
- document map: PACKAGE_INDEX.md
- source trace: {trace_doc}
- document graph: DOCUMENT_GRAPH.json
"""

    same_plan = bool(old_digest) and str(old_digest) == str(new_digest)
    preserved_exec = {}
    if same_plan:
        for rel in ("EXECUTION/DELIVERY_HANDOFFS.json", "EXECUTION/JOURNEYS.json",
                    "EXECUTION/DEPLOYMENT_INVENTORY.json", "EXECUTION/DEPLOYMENT_REVIEWS.json",
                    "EXECUTION/SHAPE.json", "EXECUTION/TEST_OWNERSHIP.json",
                    "EXECUTION/COGNITION_RECEIPTS.json", "EXECUTION/EVIDENCE_INDEX.json",
                    "EXECUTION/JOURNAL.jsonl", "EXECUTION/TEST_HISTORY.json",
                    "EXECUTION/CHANGE_CONTROL.json", "EXECUTION/MODE.json",
                    "EXECUTION/TRACE_CROSSWALK.json"):
            try:
                doc = load(root / rel)
                if isinstance(doc, dict) and doc:
                    preserved_exec[rel] = doc
            except Exception:
                pass

    default_ux_gates = {
        "schema_version": "1.0", "status": "NOT_RUN",
        "gates": {f"G{i}": {"status": "NOT_RUN", "evidence_refs": [], "reviewer": None,
                            "reviewer_role": None, "notes": ""} for i in range(13)},
        "visual_faces": {f"V{i:02d}": {"status": "NOT_RUN", "evidence_refs": [],
                                        "reviewer": None, "limitations": []} for i in range(1, 17)},
        "_rules": ["Package stage is NOT_RUN; visual/AT verification is construction-stage evidence.",
                   "A PASS requires evidence_refs and an independent reviewer agent; never self-approve."],
    }
    existing_ux_gates = {}
    try:
        existing_ux_gates = load(root / "EXECUTION/UX_GATES.json") or {}
    except Exception:
        existing_ux_gates = {}
    if isinstance(existing_ux_gates, dict):
        for group in ("gates", "visual_faces"):
            old_group = existing_ux_gates.get(group)
            if not isinstance(old_group, dict):
                continue
            for gid, old in old_group.items():
                if not isinstance(old, dict):
                    continue
                if (str(old.get("status") or "NOT_RUN").upper() == "NOT_RUN"
                        and not old.get("evidence_refs") and not old.get("reviewer")):
                    continue
                preserved = dict(old)
                if str(existing_ux_gates.get("plan_digest") or "") != str(new_digest):
                    preserved["status"] = "REVERIFY_REQUIRED"
                    preserved["stale_reason"] = "plan digest changed after this gate was recorded"
                default_ux_gates[group][gid] = preserved
    default_ux_gates["plan_digest"] = new_digest
    ux_gates = default_ux_gates

    authorization = {
        "schema_version": "1.0", "status": "PENDING", "scope": {"starts": []},
        "plan_digest": new_digest,
        "high_risk": {"default": "DENY", "allowed": [], "forbidden": ["production_release", "real_payment", "irreversible_migration"]},
        "budget": {"max_parallel_writers": max(
            [len(g.get("task_ids") or []) for g in groups if isinstance(g, dict)] or [1])},
        "continuous_chain": False, "execution_mode": "SINGLE_START_PER_USER_TURN",
    }
    if preserve_ids:
        try:
            old_auth = load(root / "EXECUTION/AUTHORIZATION.json") or {}
        except Exception:
            old_auth = {}
        scope = old_auth.get("scope") if isinstance(old_auth.get("scope"), dict) else {}
        old_policy = str(old_effective.get("tdd_case_policy") or "OFF").upper() if isinstance(old_effective, dict) else "OFF"
        tdd_reapproval = (old_auth.get("status") == "GRANTED"
                          and str(old_auth.get("plan_digest") or "") != str(new_digest)
                          and (tdd_policy != "OFF" or old_policy != "OFF"))
        if (old_auth.get("status") in {"PENDING", "GRANTED", "DENIED", "REVOKED"}
                and set(scope.get("starts") or []) <= {s["start_id"] for s in starts}
                and not tdd_reapproval):
            authorization = old_auth
    authorization["plan_digest"] = new_digest
    run_state["authorization_status"] = authorization.get("status") or "PENDING"
    run_state["product_status"] = state.get("product_status") or "NOT_IMPLEMENTED"

    default_change_control = {
        "schema_version": "1.0", "_template": False,
        "rigor_profile": {"profile": "DELIVERY", "claim_scope": "DELIVERY",
                          "rationale": "default delivery profile; select DEMO/REGULATED explicitly",
                          "baseline_batching": {"allowed": True,
                                                "requires_same_commit_and_test_file": True,
                                                "requires_per_behavior_selector": True,
                                                "requires_independent_review": True},
                          "design_observation_batching": {"allowed": True,
                                                          "page_level_reuse": True,
                                                          "requires_zone_subset": True,
                                                          "requires_action_mapping": True,
                                                          "forbid_reuse_across_roles_states_viewports": True},
                          "review_batching": {"allowed": True, "unit_level": True,
                                              "requires_independent_reviewer_for_delivery": True}},
        "test_revisions": [], "tooling_register": [], "design_revisions": [],
        "design_conformance": [], "control_plane_extensions": [],
    }
    change_control_doc = preserved_exec.get("EXECUTION/CHANGE_CONTROL.json", default_change_control)
    change_control_doc = dict(change_control_doc) if isinstance(change_control_doc, dict) else dict(default_change_control)
    change_control_doc["_template"] = False
    default_mode = {
        "schema_version": "1.0", "rigor_mode": "START_GATED",
        "package_mode": "IN_PACKAGE", "profile": "DELIVERY",
        "decision_basis": {"user_intent": "delivery", "builder_count": 1, "team_count": 1,
                           "task_count": len(exec_tasks), "multi_instance": False,
                           "regulated": False, "external_audit": False,
                           "ci_available": False, "delivery_claim": True, "defaulted": True},
        "evidence": [],
        "user_confirmation": {"required": False, "confirmed": False, "ref": None},
        "allowed_transitions": [], "locked_at": mode_route.now() if mode_route else "1970-01-01T00:00:00Z",
        "review": None,
    }
    mode_doc = preserved_exec.get("EXECUTION/MODE.json", default_mode)
    mode_doc = dict(mode_doc) if isinstance(mode_doc, dict) else dict(default_mode)
    default_trace = {"schema_version": "1.0", "_template": True,
                     "source_system": "<imported package/system>", "source_digest": "",
                     "rows": [], "summary": {"MAPPED": 0, "PARTIAL": 0, "NEW": 0,
                                             "UNMAPPED": 0, "NOT_APPLICABLE": 0}}
    trace_doc = preserved_exec.get("EXECUTION/TRACE_CROSSWALK.json", default_trace)
    trace_doc = dict(trace_doc) if isinstance(trace_doc, dict) else dict(default_trace)
    exec_contract_doc = (execution_contract.build_from_docs(exec_tasks, {"schema_version": "1.0", "gates": acc})
                         if execution_contract else {"schema_version": "1.0", "kind": "EXECUTION_CONTRACT",
                                                     "result": "NOT_APPLICABLE", "cases": {}, "tasks": {},
                                                     "summary": {"cases": 0, "branches": 0, "obligations": 0,
                                                                 "tasks": 0, "consumer_edges": 0},
                                                     "source_digests": {}})
    impact_doc = (impact_contract.build_from_tasks(exec_tasks) if impact_contract else
                  {"schema_version": "1.0", "kind": "IMPACT_CONTRACT", "_template": True,
                   "consumer_candidates": [], "schedule_descendants": [], "verified_impacts": []})
    facts_readme = """# EXECUTION/FACTS/

Each file is one structured observation for a case/task. Schema:
`SCHEMAS/execution-fact.schema.json`; checker: `checks/fact_check.py`.

- `factRefs` must point at real archived logs/artifacts in `evidence/` or
  `EXECUTION/` and their SHA-256 must match.
- `expected` is the original expectation; never overwrite it with `observed`.
- `reviewMode=SELF_REVIEW` is a local self-check; independent review needs a real
  `reviewer` and external/CI receipt.
- A fact is evidence, not a verdict; native tests and business review remain required.
"""
    facts_template = {
        "case": "<CASE or task>", "commit": "<40-64 hex>",
        "expected": "<original expected>", "observed": "<actual observed>",
        "runtimeIdentity": "<runtime/build/spec identity>", "actor": "<role>",
        "objectOrFixture": "<object/fixture>", "requestOrAction": "<request/action>",
        "independentReadback": "<independent readback>",
        "negativeOrBoundary": "<negative/boundary>",
        "specReview": "<business review>", "codeReview": "<code review>",
        "reviewMode": "SELF_REVIEW", "reviewer": None,
        "factRefs": [{"path": "evidence/<run>.log", "sha256": "<64 hex>"}],
    }
    outputs: dict[str, object] = {
        "construction/effective-plan.json": effective,
        "EXECUTION/GATES/SPEC.json": gspec.build(root, plan_override=effective),
        "EXECUTION/COGNITION_CONTRACT.json": cognition_contract,
        "EXECUTION/MODEL_CHECK_CONTRACT.json": {
            "schema_version": "1.0",
            "review_binding": "content_digest/v1",
            "model_check_sha256": "sha256:" + hashlib.sha256((Path(__file__).with_name("model_check.py")).read_bytes()).hexdigest(),
            "model_index_sha256": "sha256:" + hashlib.sha256((Path(__file__).with_name("model_index.py")).read_bytes()).hexdigest(),
        },
        "EXECUTION/RUNTIME_CONTRACT.json": {
            "schema_version": "1.0",
            "generated_by": "build_onepack.py",
            "files": {name: "sha256:" + hashlib.sha256((Path(__file__).with_name(name)).read_bytes()).hexdigest()
                      for name in tuple(onepack.RUNTIME_FILES) + tuple(
                          n for n in onepack.OPTIONAL_RUNTIME_FILES
                          if (Path(__file__).with_name(n)).is_file()
                          and (a11y_selected or n not in {"a11y_scan.py", "a11y_scan.mjs"}))},
        },
        "EXECUTION/COGNITION_RECEIPTS.json": preserved_exec.get(
            "EXECUTION/COGNITION_RECEIPTS.json",
            {"schema_version": "1.0", "generation": 0, "receipts": []}),
        "EXECUTION/STARTS.json": exec_starts,
        "EXECUTION/TASKS.json": exec_tasks,
        "EXECUTION/COVERAGE.json": {"schema_version": "1.0", "requirements": coverage},
        "EXECUTION/COVERAGE_BINDINGS.json": coverage_binding_doc(plan, new_digest),
        "EXECUTION/FINALIZE_STEPS.json": finalize_package.DEFAULT_STEPS,
        "EXECUTION/ACCEPTANCE.json": {"schema_version": "1.0", "gates": acc},
        "EXECUTION/EVIDENCE_INDEX.json": preserved_exec.get(
            "EXECUTION/EVIDENCE_INDEX.json", {"schema_version": "1.0", "records": []}),
        "EXECUTION/POLICY.json": {
            "schema_version": "1.0",
            "protected_paths": ["EXECUTION/", "state/", "MANIFEST.sha256", "HANDOFF.json", "AGENTS.md", "CLAUDE.md", "CURRENT_SPEC/", "contracts/"],
            "secret_paths": [".env", ".env.*", "**/.env", "**/.env.*", "secrets/", "**/secrets/**",
                             "*.pem", "*.key", "*.p12", "credentials*", "**/credentials/**",
                             "service-account*", "**/service-account*"],
            "denied_actions": ["production_release", "real_payment", "irreversible_migration", "arbitrary_shell_outside_task"],
        },
        "EXECUTION/AUTHORIZATION.json": authorization,
        "state/STATE.json": state,
        "HANDOFF.json": handoff,
        "HANDOFF.md": handoff_md,
        "EXECUTION/HANDOFF.json": handoff,
        "EXECUTION/RUN_STATE.json": run_state,
        "EXECUTION/START_HANDOFFS.json": start_handoffs,
        "EXECUTION/DELIVERY_HANDOFFS.json": preserved_exec.get("EXECUTION/DELIVERY_HANDOFFS.json", delivery_handoffs),
        "EXECUTION/JOURNEYS.json": preserved_exec.get("EXECUTION/JOURNEYS.json",
                                                       {"schema_version": "1.0", "journeys": journey_registry, "status": "NOT_RUN"}),
        "EXECUTION/SHAPE.json": preserved_exec.get("EXECUTION/SHAPE.json",
                                                    {"schema_version": "1.0", "primary_shape": shape,
                                                     "deployment_applicability": deployment_contract.get("applicability") or "UNSPECIFIED",
                                                     "reason": deployment_contract.get("reason")}),
        "EXECUTION/DEPLOYMENT_CONTRACT.json": {"schema_version": "1.0", **deployment_contract,
                                                "shape": shape, "providers": provider_contract,
                                                "status": "NOT_RUN"},
        "EXECUTION/UX_CONTRACT.json": {"schema_version": "1.0", "status": "DECLARED_NOT_VERIFIED",
                                        **ux_contract},
        **({"EXECUTION/DESIGN_BASELINE.md": design_baseline_md} if design_baseline_md else {}),
        "EXECUTION/UI_CONSTRUCTION_POLICY.json": {"schema_version": "1.0",
                                                  "status": "DECLARED_NOT_VERIFIED", **ui_policy},
        "EXECUTION/UX_GATES.json": ux_gates,
        "EXECUTION/PROVIDER_CONTRACT.json": {"schema_version": "1.0", "providers": provider_contract,
                                              "mock_in_runtime": "FORBIDDEN",
                                              "status": "DECLARED_NOT_VERIFIED"},
        "EXECUTION/DATA_POLICY.json": {
            "schema_version": "1.0",
            "status": "DECLARED_NOT_VERIFIED" if isinstance(plan.get("runtime_data_policy"), dict) and plan.get("runtime_data_policy") else "UNDECLARED",
            **(plan.get("runtime_data_policy") if isinstance(plan.get("runtime_data_policy"), dict) else {}),
        },
        "EXECUTION/CAPABILITY_CONTRACT.json": {"schema_version": "1.0", **capability_contract,
                                               "status": "DECLARED_NOT_VERIFIED"},
        "EXECUTION/CHANGE_BINDINGS.json": {"schema_version": "1.0", "changes": change_bindings},
        "EXECUTION/CHANGE_CONTROL.json": change_control_doc,
        "EXECUTION/MODE.json": mode_doc,
        "EXECUTION/EXECUTION_CONTRACT.json": exec_contract_doc,
        "EXECUTION/IMPACT_CONTRACT.json": impact_doc,
        "EXECUTION/TRACE_CROSSWALK.json": trace_doc,
        "EXECUTION/FACTS/README.md": facts_readme,
        "EXECUTION/FACTS/_template.json": facts_template,
        "EXECUTION/TEST_OWNERSHIP.json": preserved_exec.get("EXECUTION/TEST_OWNERSHIP.json",
                                                              {"schema_version": "1.0", "rows": test_ownership}),
        "EXECUTION/DEPLOYMENT_INVENTORY.json": preserved_exec.get("EXECUTION/DEPLOYMENT_INVENTORY.json", {
            "schema_version": "1.0", "origin": "NOT_EXPORTED", "status": "NOT_RUN",
            "source_sha": None, "artifact_digest": None, "environment_id": None,
            "core": {}, "capabilities": {},
        }),
        "EXECUTION/DEPLOYMENT_REVIEWS.json": preserved_exec.get("EXECUTION/DEPLOYMENT_REVIEWS.json", {
            "schema_version": "1.0", "stages": [], "status": "NOT_RUN",
        }),
        "START_HERE.md": readme,
        "AGENTS.md": agent_entry,
        "CLAUDE.md": claude_entry,
        "SPEC_POINTER.json": spec_pointer,
        "PACKAGE_MANIFEST.md": manifest_md,
    }
    outputs["EXECUTION/EVIDENCE_V620.json"] = {
        "schema_version": "1.0",
        "journal": "ENABLED_AT_EXECUTION",
        "test_history": "ENABLED_AT_EXECUTION",
        "runtime_surface": "REQUIRED_IF_HTTP_OR_UI",
        "build_receipt": "REQUIRED_AT_EXECUTION",
        "ownership": ("REQUIRED" if plan.get("ownership_matrix_required") is True
                      else "REQUIRED_IF_DECLARED"),
    }
    outputs["EXECUTION/TEST_HISTORY.json"] = {
        "schema_version": "1.0", "records": [],
        "_rules": ["Append accepted test/fixture records at Task/START close; never rewrite history."],
    }
    outputs["EXECUTION/RUNTIME_SURFACE.json"] = {
        "schema_version": "1.0",
        "applicability": "NOT_APPLICABLE",
        "reason": "package stage has no live runtime; set REQUIRED with inventory_command/openapi_path for HTTP/API/UI at execution",
    }
    if plan.get("ownership_matrix_required") is True:
        outputs["EXECUTION/OWNERSHIP_MATRIX.json"] = preserved_exec.get(
            "EXECUTION/OWNERSHIP_MATRIX.json",
            {"schema_version": "1.0", "surfaces": [],
             "_rules": ["Fill one row per API/PAGE/ROUTE/OBJECT/PROVIDER before execution close."]})
    if tdd_policy != "OFF":
        outputs["EXECUTION/TEST_MATRIX.json"] = {
            "schema_version": "1.0",
            "plan_digest": new_digest,
            "policy": tdd_policy,
            "source": plan.get("tdd_case_source"),
            "cases": plan.get("test_matrix") or [],
        }
    schema_dir = Path(__file__).resolve().parent.parent / "SCHEMAS"
    for schema_path in sorted(schema_dir.glob("*.schema.json")):
        try:
            outputs[f"SCHEMAS/{schema_path.name}"] = json.loads(
                schema_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    if source_mode != "PRD_ONLY":
        by_source: dict[str, dict] = {}
        for row in coverage:
            sid = str(row.get("source_key") or "prd")
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", sid):
                errors.append(f"SOURCE_COVERAGE_KEY_UNSAFE: {sid!r}")
                continue
            bucket = by_source.setdefault(sid, {
                "schema_version": "1.0", "source_id": sid,
                "source_kind": str(row.get("source_kind") or "PRD"),
                "requirements": []})
            bucket["requirements"].append(row)
        for sid, doc in by_source.items():
            outputs[f"EXECUTION/SOURCE_COVERAGE.{sid}.json"] = doc
        dims = registry.get("dimensions") if isinstance(registry, dict) else {}
        dims = dims if isinstance(dims, dict) else {}
        gaps = []
        for dim in source_registry_v6.DIMENSIONS:
            row = dims.get(dim) if isinstance(dims.get(dim), dict) else {}
            state = str(row.get("state") or "").upper()
            if state not in {"ABSENT", "BLOCKED"}:
                continue
            gaps.append({
                "gap_id": f"GAP-{dim}", "dimension": dim, "state": state,
                "source": str(row.get("source") or "none"),
                "reason": str(row.get("reason") or ""),
                "affected_start_ids": [str(s.get("start_id")) for s in starts],
                "affected_gate_ids": [], "owner": "", "severity": "P1" if state == "BLOCKED" else "P2",
                "status": "OPEN",
            })
        outputs["EXECUTION/SOURCE_GAPS.json"] = {
            "schema_version": "1.0", "source_mode": source_mode,
            "package_scope": str(registry.get("package_scope") or "") if isinstance(registry, dict) else "",
            "gaps": gaps, "status": "OPEN" if gaps else "NONE",
        }
        derived = [dim for dim, row in dims.items()
                   if isinstance(row, dict) and str(row.get("state") or "").upper() == "DERIVED"]
        outputs["EXECUTION/DERIVED_REVIEWS.json"] = preserved_exec.get(
            "EXECUTION/DERIVED_REVIEWS.json",
            {"schema_version": "1.0", "reviews": [
                {"dimension": dim, "verdict": "OPEN", "reviewer": "", "evidence_ref": ""}
                for dim in derived]})
    if isinstance(plan.get("source_bindings"), dict):
        outputs["EXECUTION/SOURCE_BINDINGS.json"] = plan["source_bindings"]
    if migration_out is not None:
        outputs["EXECUTION/PLAN_MIGRATION.json"] = migration_out
    mapping_doc = load(root / "construction/PLAN_MAPPING.json") if (root / "construction/PLAN_MAPPING.json").is_file() else {}
    derivation_doc = derivation.load(root, mapping_doc if isinstance(mapping_doc, dict) else {})
    if derivation_doc:
        if str(derivation_doc.get("prd_index_sha256") or "") != derivation.prd_index_digest(root):
            errors.append("PRD_DERIVATION_STALE: construction derivation is not bound to the current PRD source index")
        outputs["EXECUTION/PRD_DERIVATION.json"] = derivation_doc
        try:
            derivation_md = derivation.render_md(root, derivation_doc, prd_index)
            outputs["CURRENT_SPEC/PRD_DERIVATION.md"] = derivation_md
            if write:
                dr_path = root / "EXECUTION/PRD_DERIVATION.json"
                path_safety.write_text(
                    root, dr_path,
                    json.dumps(derivation_doc, ensure_ascii=False, indent=2) + "\n")
                md_path = root / "CURRENT_SPEC/PRD_DERIVATION.md"
                path_safety.write_text(root, md_path, derivation_md)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"PRD_DERIVATION_RENDER_FAILED: {type(exc).__name__}: {exc}")
    try:
        outputs.update(package_docs.build_outputs(root, plan, acc))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"DOC_GRAPH_BUILD_FAILED: {type(exc).__name__}: {exc}")
    doc_projections = {"START_HERE.md", "PACKAGE_INDEX.md", "STARTS.md",
                       "DOCUMENT_GRAPH.json", "PACKAGE_STATUS.json",
                       # Host-owned authorization state: check existence, not
                       # equality, because the host may grant/revoke after build.
                       "EXECUTION/RUN_STATE.json"}
    for rel, data in outputs.items():
        p = root / rel
        if rel in doc_projections and not write:
            if not p.is_file():
                errors.append(f"{rel}: missing")
            continue
        if write:
            if isinstance(data, str):
                path_safety.write_text(root, p, data)
            else:
                write_json(p, data, root)
        else:
            if not p.is_file():
                errors.append(f"{rel}: missing")
            elif isinstance(data, str):
                if p.read_text(encoding="utf-8") != data:
                    errors.append(f"{rel}: differs from plan")
            elif load(p) != data:
                errors.append(f"{rel}: differs from plan")
    # State-dependent documents are projections of state/STATE.json and
    # HANDOFF.json, which are written by the loop above. Recompute them once
    # after those files exist so a fresh package never ships an empty current
    # pointer or a document graph with a pre-write acceptance digest.
    if write:
        try:
            refreshed_docs = package_docs.build_outputs(root, plan, acc)
            for rel in doc_projections:
                data = refreshed_docs.get(rel)
                p = root / rel
                if data is None:
                    continue
                if isinstance(data, str):
                    path_safety.write_text(root, p, data)
                else:
                    write_json(p, data, root)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"DOC_GRAPH_REFRESH_FAILED: {type(exc).__name__}: {exc}")
    # The package owns copies of the generic runner and optional execution checks.
    for name, rel in (
        ("onepack.py", "scripts/onepack.py"),
        ("build_prd_index.py", "scripts/build_prd_index.py"),
        ("build_source_index.py", "scripts/build_source_index.py"),
        ("path_safety.py", "scripts/path_safety.py"),
        ("source_conversion.py", "scripts/source_conversion.py"),
        ("intake_rounds.py", "scripts/intake_rounds.py"),
        ("source_conflicts.py", "scripts/source_conflicts.py"),
        ("build_drafts.py", "scripts/build_drafts.py"),
        ("build_source_bindings.py", "scripts/build_source_bindings.py"),
        ("build_plan.py", "scripts/build_plan.py"),
        ("build_onepack.py", "scripts/build_onepack.py"),
        ("build_domains.py", "scripts/build_domains.py"),
        ("package_hardening.py", "scripts/package_hardening.py"),
        ("migrate_cross_owner.py", "scripts/migrate_cross_owner.py"),
        ("finalize_package.py", "scripts/finalize_package.py"),
        ("export_package.py", "scripts/export_package.py"),
        ("source_registry_v6.py", "scripts/source_registry_v6.py"),
        ("cognition.py", "scripts/cognition.py"),
        ("host_evidence.py", "scripts/host_evidence.py"),
        ("artifact_check.py", "scripts/artifact_check.py"),
        ("model_check.py", "scripts/model_check.py"),
        ("model_index.py", "scripts/model_index.py"),
        ("quality_rules.py", "scripts/quality_rules.py"),
        ("changes_check.py", "scripts/changes_check.py"),
        ("change_control.py", "scripts/change_control.py"),
        ("mode_route.py", "scripts/mode_route.py"),
        ("trace_crosswalk.py", "scripts/trace_crosswalk.py"),
        ("execution_contract.py", "scripts/execution_contract.py"),
        ("fact_check.py", "scripts/fact_check.py"),
        ("native_inventory.py", "scripts/native_inventory.py"),
        ("impact_contract.py", "scripts/impact_contract.py"),
        ("evidence_check.py", "scripts/evidence_check.py"),
        ("verify_work.py", "scripts/verify_work.py"),
        ("review_check.py", "scripts/review_check.py"),
        ("execution_gate.py", "scripts/execution_gate.py"),
        ("release_check.py", "scripts/release_check.py"),
        ("execution_journal.py", "scripts/execution_journal.py"),
        ("test_history_check.py", "scripts/test_history_check.py"),
        ("runtime_surface_check.py", "scripts/runtime_surface_check.py"),
        ("build_receipt.py", "scripts/build_receipt.py"),
        ("ownership_check.py", "scripts/ownership_check.py"),
        ("team_audit.py", "scripts/team_audit.py"),
        ("audit_domains.py", "scripts/audit_domains.py"),
        ("lint_domains.py", "scripts/lint_domains.py"),
        ("integrate_domains.py", "scripts/integrate_domains.py"),
        ("bootstrap_domain_reviews.py", "scripts/bootstrap_domain_reviews.py"),
        ("build_views.py", "scripts/build_views.py"),
        ("update_status.py", "scripts/update_status.py"),
        ("build_code_index.py", "scripts/build_code_index.py"),
        ("package_round.py", "scripts/package_round.py"),
        ("package_docs.py", "scripts/package_docs.py"),
        ("derivation.py", "scripts/derivation.py"),
        ("gspec.py", "scripts/gspec.py"),
        ("refresh_identity.py", "scripts/refresh_identity.py"),
        ("build_manifest.py", "scripts/build_manifest.py"),
        ("a11y_scan.py", "scripts/a11y_scan.py"),
        ("a11y_scan.mjs", "scripts/a11y_scan.mjs"),
    ):
        src = Path(__file__).with_name(name)
        dst = root / rel
        optional_scan = name in {"a11y_scan.py", "a11y_scan.mjs"} and not a11y_selected
        optional_new = name in {"mode_route.py", "trace_crosswalk.py", "execution_contract.py",
                                "fact_check.py", "native_inventory.py", "impact_contract.py"}
        if write and src.is_file():
            if optional_scan:
                if dst.is_file():
                    dst.unlink()
                continue
            if src.resolve() == dst.resolve():
                continue
            path_safety.write_bytes(root, dst, src.read_bytes())
        elif not dst.is_file():
            if not optional_scan and not optional_new:
                errors.append(f"{rel}: missing")
        elif src.is_file() and dst.read_bytes() != src.read_bytes():
            errors.append(f"{rel}: differs from the skill copy")
    # Older packages also expose a checks/ runner; keep it on the same bytes so
    # a stale duplicate cannot silently pass a weaker gate. Any runner the
    # builder ships must be importable: checks/ gets every runtime module.
    checks_dir = root / "checks"
    checks_extra = ("audit_domains.py", "lint_domains.py", "integrate_domains.py",
                    "build_manifest.py", "build_views.py", "update_status.py",
                    "refresh_identity.py", "changes_check.py", "release_check.py",
                    "build_code_index.py", "a11y_scan.py", "path_safety.py",
                    "mode_route.py", "execution_contract.py", "trace_crosswalk.py",
                    "impact_contract.py", "fact_check.py", "native_inventory.py",
                    "change_control.py")
    checks_modules = tuple(dict.fromkeys(tuple(onepack.RUNTIME_FILES) + checks_extra))
    if write or checks_dir.is_dir() or (root / "CURRENT_SPEC/domains").is_dir():
        if write:
            checks_dir.mkdir(parents=True, exist_ok=True)
        for name in checks_modules:
            src = Path(__file__).with_name(name)
            dst = checks_dir / name
            optional_scan = name == "a11y_scan.py" and not a11y_selected
            if write and src.is_file():
                if optional_scan:
                    if dst.is_file():
                        dst.unlink()
                    continue
                if src.resolve() == dst.resolve():
                    continue
                path_safety.write_bytes(root, dst, src.read_bytes())
            elif not dst.is_file():
                if not optional_scan:
                    errors.append(f"checks/{name}: missing")
            elif src.is_file() and dst.read_bytes() != src.read_bytes():
                errors.append(f"checks/{name}: differs from the skill copy")
    # The pinned accessibility engine travels with the package so a scan is
    # reproducible and the adapter can prove the loaded bytes.
    vendor_src = Path(__file__).resolve().parent.parent / "vendor"
    if vendor_src.is_dir():
        for src in sorted(vendor_src.rglob("*")):
            if not src.is_file():
                continue
            rel = src.relative_to(vendor_src).as_posix()
            dst = root / "vendor" / rel
            if src.resolve() == dst.resolve():
                # Running the packaged compiler inside the package resolves the
                # vendor source to the destination itself; the file is already
                # in place, so copying would raise SameFileError.
                continue
            if write:
                dst.parent.mkdir(parents=True, exist_ok=True)
                path_safety.write_bytes(root, dst, src.read_bytes())
            elif not dst.is_file():
                errors.append(f"vendor/{rel}: missing")
            elif dst.read_bytes() != src.read_bytes():
                errors.append(f"vendor/{rel}: differs from the skill copy")
    if write:
        proc = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("build_manifest.py")), "--root", str(root)],
                              check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if proc.returncode != 0:
            errors.append(f"build_manifest failed: {proc.stdout.strip()[:400]}")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--allow-executed-rebuild", action="store_true")
    args = ap.parse_args()
    if args.check and args.write:
        print(json.dumps({"result": "FAIL", "error": "CHECK_WRITE_CONFLICT",
                          "fix": "Run --check or --write, not both."},
                         ensure_ascii=False, indent=2))
        return 1
    root = Path(args.root).resolve()
    plan_path = root / "ONEPACK_PLAN.json"
    if not plan_path.is_file():
        print(json.dumps({"result": "FAIL", "error": "ONEPACK_PLAN.json is missing"}, ensure_ascii=False, indent=2))
        return 1
    plan = load(plan_path)
    legacy_problem = legacy_build_problem(plan)
    if legacy_problem:
        print(json.dumps({"result": "FAIL", "error": legacy_problem},
                         ensure_ascii=False, indent=2))
        return 1
    if plan.get("hardening") is not True and plan.get("legacy") is not True:
        plan["hardening"] = True
    if plan.get("_template") is True:
        print(json.dumps({"result": "FAIL", "error": "ONEPACK_PLAN.json is still the template"}, ensure_ascii=False, indent=2))
        return 1
    warnings = []
    original_plan = plan_path.read_bytes() if args.write and plan_path.is_file() else None
    tdd_policy = str(plan.get("tdd_case_policy") or "OFF").upper()
    if plan.get("hardening") is True:
        warnings = package_hardening.harden(plan, root, write=args.write)
        if args.write:
            package_hardening.write_plan(root, plan)
    elif tdd_policy in {"DERIVED_V1", "ENFORCE", "EXPLICIT"}:
        if plan.get("tdd_merge_m_gates") is True:
            warnings.extend(package_hardening.merge_statement_gates(plan))
        warnings.extend(package_hardening.derive_tdd_cases(plan, tdd_policy))
        if args.write:
            package_hardening.write_plan(root, plan)
    errors = tdd_cap_errors(plan, tdd_policy)
    conflicts = [str(g.get("acceptance_id") or g.get("gate_id"))
                 for g in (plan.get("acceptance") or [])
                 if isinstance(g, dict) and g.get("expected_conflict")]
    if conflicts:
        errors.append(f"CASE_EXPECTED_CONFLICT: {conflicts[:6]} author gate and case "
                      "declare different expected readback values")
    bad_expected = [str(g.get("acceptance_id") or g.get("gate_id"))
                    for g in (plan.get("acceptance") or [])
                    if isinstance(g, dict) and g.get("expected") is not None
                    and (not isinstance(g.get("expected"), dict) or not g.get("expected"))]
    if bad_expected:
        errors.append(f"CASE_EXPECTED_INVALID: {bad_expected[:6]} expected must be a non-empty object")
    if not errors:
        errors = build(root, plan, write=args.write,
                       allow_executed=args.allow_executed_rebuild)
    if args.write and errors and original_plan is not None:
        # A rejected rebuild must not rewrite the source plan: v5.25.2 wrote the
        # derived plan before validation and left the package in a half-migrated
        # state.
        plan_path.write_bytes(original_plan)
    print(json.dumps({"result": "PASS" if not errors else "FAIL", "mode": "write" if args.write else "check",
                      "errors": errors, "hardening": plan.get("hardening") is True,
                      "warnings": warnings[:20]}, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
