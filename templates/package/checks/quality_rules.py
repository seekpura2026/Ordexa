#!/usr/bin/env python3
"""Spec-to-Task quality selector (06.1/06.5/06.7).

The vibe-coding agent executes the package, not the 948-line spec. This module
turns Task impact facts into the required test/evidence families so the skill
can compile them into the Task contract.

It does not run any test. It only fills/checks Task.quality_selection and
impact_profile at package build time.
"""

from __future__ import annotations

TECHNIQUES = {
    "E2E_BEHAVIOR", "A11Y_AUTOMATED", "KEYBOARD_FOCUS", "LAYOUT_GEOMETRY",
    "VISUAL_PROFESSIONAL_REVIEW", "VISUAL_REGRESSION", "BUSINESS_ORACLE",
    "FORM_FRICTION", "TOUCH_INPUT", "ZOOM_REFLOW", "I18N_RTL", "MOTION_REDUCED",
    "API_CONTRACT", "DB_MIGRATION", "CONCURRENCY_IDEMPOTENCY", "EVENTS_ASYNC",
    "AI_EVAL", "SECURITY", "PERFORMANCE", "RECOVERY", "PACKAGE_INSTALL",
}

UI_BASE = {"A11Y_AUTOMATED", "VISUAL_PROFESSIONAL_REVIEW"}
UI_LAYERS = {"ui", "web", "frontend", "mobile", "miniapp", "mini-program", "wechat_mini_program", "desktop", "pc"}
MOBILE_SURFACES = {"wechat_mini_program", "miniapp", "mini-program", "mobile", "ios", "android"}
WEB_SURFACES = {"web", "desktop", "pc", "browser"}
SECURITY_LAYERS = {"security", "auth", "permission", "permissions", "privacy",
                   "role", "roles", "grant", "manage", "superuser"}
PERFORMANCE_LAYERS = {"performance", "slo", "latency", "throughput"}
HIGH_RISK_PERMISSIONS = {"admin", "owner", "role", "roles", "permission",
                         "permissions", "grant", "manage", "superuser", "root"}
KNOWN_LAYERS = (UI_LAYERS | MOBILE_SURFACES | WEB_SURFACES | SECURITY_LAYERS
                | PERFORMANCE_LAYERS | {
                    "api", "service", "domain", "backend", "db", "data",
                    "persistence", "migration", "event", "events", "async",
                    "worker", "provider", "concurrency", "idempotency", "ai",
                    "model", "llm", "deploy", "release", "install", "recovery",
                    "ops", "observability", "integration", "external", "storage",
                    "billing", "payment", "notification", "reporting", "search",
                    "system", "start", "package",
                })
IMPACT_DEFAULTS = {
    "ui_surfaces": [], "interactive_ui_change": False, "visual_change": False,
    "critical_user_journey": False, "checkout_or_complex_form": False,
    "touch": False, "zoom_reflow": False, "i18n_rtl": False, "motion": False,
}


def default_impact(task: dict) -> dict:
    """Merge explicit partial profiles with defaults and affected_layers."""
    explicit = task.get("impact_profile") if isinstance(task.get("impact_profile"), dict) else {}
    impact = dict(IMPACT_DEFAULTS)
    impact.update(explicit)
    if (task.get("ui") or task.get("route_ids")
            or task.get("ux_journeys") or task.get("design_system_id")
            or task.get("component_refs")):
        impact["ui_surfaces"] = impact["ui_surfaces"] or ["web"]
        impact["interactive_ui_change"] = True
        impact["visual_change"] = True
    raw_layers = task.get("affected_layers")
    layers = ({str(x).strip().lower() for x in raw_layers}
              if isinstance(raw_layers, list) else set())
    ui_layers = layers & UI_LAYERS
    if ui_layers:
        if not impact["ui_surfaces"]:
            impact["ui_surfaces"] = sorted(ui_layers)
        if "interactive_ui_change" not in explicit:
            impact["interactive_ui_change"] = True
        if "visual_change" not in explicit:
            impact["visual_change"] = True
    if layers & MOBILE_SURFACES and "touch" not in explicit:
        impact["touch"] = True
    return impact


def is_ui_task(task: dict) -> bool:
    impact = default_impact(task)
    return bool(impact.get("ui_surfaces") or impact.get("interactive_ui_change")
                or impact.get("visual_change") or task.get("ux_journeys")
                or task.get("page_ids") or task.get("route_ids")
                or task.get("design_system_id")
                or task.get("tokens_ref") or task.get("component_refs"))


def layer_list_problem(task: dict) -> str:
    """Return a schema error for affected_layers, or '' when the list is valid."""
    value = task.get("affected_layers")
    if value is None:
        return ""
    if not isinstance(value, list):
        return "affected_layers must be a list of non-empty strings"
    if any(not isinstance(x, str) or not x.strip() for x in value):
        return "affected_layers must be a list of non-empty strings"
    return ""


def permission_list_problem(task: dict) -> str:
    """Return a schema error for permissions, or '' when the list is valid."""
    value = task.get("permissions")
    if value is None:
        return ""
    if not isinstance(value, list):
        return "permissions must be a list of non-empty strings"
    if any(not isinstance(x, str) or not x.strip() for x in value):
        return "permissions must be a list of non-empty strings"
    return ""



def technique_applies(case: dict, technique: str) -> bool:
    """Whether a technique has a real signal on this behavior case."""
    tech = str(technique or "").upper()
    layer = str(case.get("layer") or "").upper()
    operations = [str(x) for x in (case.get("operation_ids") or []) if str(x)]
    expected = case.get("expected") if isinstance(case.get("expected"), dict) else {}
    db = expected.get("db") if isinstance(expected.get("db"), list) else []
    readback = expected.get("readback")
    http = expected.get("http") if isinstance(expected.get("http"), list) else []
    errors = expected.get("errors") if isinstance(expected.get("errors"), list) else []
    negative = str(case.get("negative_control") or "").strip()
    page = bool(case.get("page_id") or case.get("browser_project"))
    ui_layer = layer in {"PAGE", "E2E", "UI", "START_INTEGRATION"}
    if tech == "API_CONTRACT":
        return bool(operations or http or errors)
    if tech == "DB_MIGRATION":
        return bool(db or readback)
    if tech in {"CONCURRENCY_IDEMPOTENCY", "RECOVERY"}:
        return bool(case.get("concurrency") or case.get("replay") or errors or negative)
    if tech == "EVENTS_ASYNC":
        return bool(operations or "E" in (case.get("layers") or []))
    if tech == "SECURITY":
        return bool(negative or errors)
    if tech in {"E2E_BEHAVIOR", "A11Y_AUTOMATED", "KEYBOARD_FOCUS", "LAYOUT_GEOMETRY",
                "VISUAL_PROFESSIONAL_REVIEW", "VISUAL_REGRESSION", "FORM_FRICTION",
                "TOUCH_INPUT", "ZOOM_REFLOW", "I18N_RTL", "MOTION_REDUCED"}:
        return bool(page or ui_layer)
    if tech == "PERFORMANCE":
        return bool(operations or db)
    return True


def required_techniques(task: dict) -> set[str]:
    impact = default_impact(task)
    raw_layers = task.get("affected_layers")
    layers = ({str(x).strip().lower() for x in raw_layers}
              if isinstance(raw_layers, list) else set())
    hosts = {str(x).lower() for x in (impact.get("ui_surfaces") or [])}
    required: set[str] = set()
    ui = bool(hosts) or bool(impact.get("interactive_ui_change")) or bool(impact.get("visual_change"))
    if ui:
        required |= {"VISUAL_PROFESSIONAL_REVIEW", "E2E_BEHAVIOR"}
        web = bool(hosts & WEB_SURFACES) or (ui and not hosts)
        mobile = bool(hosts & MOBILE_SURFACES)
        if web:
            required |= {"A11Y_AUTOMATED", "KEYBOARD_FOCUS", "LAYOUT_GEOMETRY"}
        if mobile:
            required |= {"TOUCH_INPUT", "LAYOUT_GEOMETRY"}
        if not web and not mobile:
            required |= {"KEYBOARD_FOCUS", "LAYOUT_GEOMETRY"}
    if impact.get("visual_change") and (impact.get("approved_visual_baseline")
                                       or str(task.get("design_baseline_status") or "").upper() == "APPROVED"):
        required.add("VISUAL_REGRESSION")
    if impact.get("critical_user_journey"):
        required.add("BUSINESS_ORACLE")
    if impact.get("checkout_or_complex_form"):
        required |= {"FORM_FRICTION", "CONCURRENCY_IDEMPOTENCY"}
    if impact.get("touch"):
        required.add("TOUCH_INPUT")
    if impact.get("zoom_reflow"):
        required.add("ZOOM_REFLOW")
    if impact.get("i18n_rtl"):
        required.add("I18N_RTL")
    if impact.get("motion"):
        required.add("MOTION_REDUCED")
    if layers & {"api", "service", "domain", "backend"}:
        required.add("API_CONTRACT")
    if layers & {"db", "data", "persistence", "migration"}:
        required |= {"DB_MIGRATION", "BUSINESS_ORACLE"}
    if layers & {"event", "events", "async", "worker", "provider"}:
        required |= {"EVENTS_ASYNC", "RECOVERY"}
    if layers & {"concurrency", "idempotency"}:
        required.add("CONCURRENCY_IDEMPOTENCY")
    if layers & {"ai", "model", "llm"}:
        required.add("AI_EVAL")
    if layers & SECURITY_LAYERS:
        required.add("SECURITY")
    if layers & PERFORMANCE_LAYERS:
        required.add("PERFORMANCE")
    raw_permissions = task.get("permissions")
    permissions = ({str(x).lower() for x in raw_permissions}
                   if isinstance(raw_permissions, list) else set())
    if permissions & HIGH_RISK_PERMISSIONS:
        required.add("SECURITY")
    if layers & {"deploy", "release", "install"}:
        required.add("PACKAGE_INSTALL")
    return required


def quality_map(task: dict) -> dict[str, dict]:
    out = {}
    for q in task.get("quality_selection") or []:
        if isinstance(q, dict) and q.get("technique"):
            out[str(q["technique"])] = q
    return out


def required_decisions(task: dict) -> dict[str, str]:
    """Required families mapped to the decision the plan actually recorded."""
    return {tech: str((quality_map(task).get(tech) or {}).get("decision") or "").upper()
            for tech in required_techniques(task)}


def missing_techniques(task: dict) -> list[str]:
    """Required families that are absent or downgraded from REQUIRED.

    A self-declared CONDITIONAL trigger cannot turn an impact-derived family
    into optional work; the trigger must change the impact facts first.
    """
    return sorted(tech for tech, decision in required_decisions(task).items()
                  if decision not in {"REQUIRED", "N/A", "NOT_APPLICABLE"})


def fill_quality(task: dict) -> list[dict]:
    """Return quality_selection with required families present as REQUIRED."""
    existing = quality_map(task)
    missing = set(missing_techniques(task))
    case_ids = task.get("acceptance_ids") or []
    result = [row for tech, row in existing.items() if tech not in missing]
    for tech in sorted(missing):
        result.append({"technique": tech, "decision": "REQUIRED",
                       "reason": "SPEC_DEFAULT: derived from Task impact; replace with task-specific fact if needed",
                       "trigger": None, "case_ids": case_ids})
    return result


def invalid_na(task: dict) -> list[str]:
    bad = []
    for tech, q in quality_map(task).items():
        decision = str(q.get("decision") or "").upper()
        if decision in {"N/A", "NOT_APPLICABLE"}:
            if not (q.get("reason") or q.get("trigger")):
                bad.append(tech)
            elif not (q.get("reviewer") and q.get("evidence")):
                bad.append(tech)
    return bad


def invalid_decisions(task: dict) -> list[str]:
    bad = []
    for tech, q in quality_map(task).items():
        decision = str(q.get("decision") or "").upper()
        if decision not in {"REQUIRED", "CONDITIONAL", "N/A", "NOT_APPLICABLE"}:
            bad.append(f"{tech}: decision={decision or 'EMPTY'}")
        elif decision == "CONDITIONAL" and not q.get("trigger"):
            bad.append(f"{tech}: CONDITIONAL without trigger")
        elif decision in {"N/A", "NOT_APPLICABLE"} and not q.get("reason"):
            bad.append(f"{tech}: N/A without reason")
    return bad



ARTIFACTS = {
    "E2E_BEHAVIOR": "trace",
    "A11Y_AUTOMATED": "axe_report",
    "KEYBOARD_FOCUS": "keyboard_trace",
    "LAYOUT_GEOMETRY": "layout_metrics",
    "VISUAL_PROFESSIONAL_REVIEW": "visual_review",
    "VISUAL_REGRESSION": "screenshot",
    "BUSINESS_ORACLE": "business_oracle",
    "FORM_FRICTION": "form_friction_report",
    "TOUCH_INPUT": "touch_trace",
    "ZOOM_REFLOW": "reflow_metrics",
    "API_CONTRACT": "contract_report",
    "DB_MIGRATION": "migration_log",
    "CONCURRENCY_IDEMPOTENCY": "concurrency_trace",
    "EVENTS_ASYNC": "event_trace",
    "AI_EVAL": "ai_eval_report",
    "SECURITY": "security_report",
    "PERFORMANCE": "perf_report",
    "RECOVERY": "recovery_trace",
    "PACKAGE_INSTALL": "install_log",
}


def required_artifacts(task: dict) -> list[str]:
    """Artifacts implied by REQUIRED quality families only.

    A family recorded as NOT_APPLICABLE must not burden every gate with its
    artifact; a CONDITIONAL family is reported separately until its trigger is
    actually hit.
    """
    out = ["junit"]
    for tech, q in quality_map(task).items():
        decision = str(q.get("decision") or "").upper()
        art = ARTIFACTS.get(tech)
        if art and decision == "REQUIRED":
            out.append(art)
    return sorted(set(out))


def conditional_artifacts(task: dict) -> list[str]:
    """Artifacts that only become required when a CONDITIONAL trigger fires."""
    out = []
    for tech, q in quality_map(task).items():
        decision = str(q.get("decision") or "").upper()
        art = ARTIFACTS.get(tech)
        if art and decision == "CONDITIONAL":
            out.append(art)
    return sorted(set(out))


def invalid_na_for_required(task: dict) -> list[str]:
    """Required techniques must not be *silently* marked NOT_APPLICABLE.

    An agent may record a factual N/A reason; the audit challenges the reason.
    Only an N/A without any reason is a hard error.
    """
    qmap = quality_map(task)
    bad = []
    for tech in required_techniques(task):
        q = qmap.get(tech) or {}
        decision = str(q.get("decision") or "").upper()
        if decision in {"N/A", "NOT_APPLICABLE"}:
            if not (q.get("reason") or q.get("trigger")):
                bad.append(tech)
            elif not (q.get("reviewer") and q.get("evidence")):
                bad.append(tech)
    return sorted(bad)

def unknown_techniques(task: dict) -> list[str]:
    return sorted(set(quality_map(task)) - TECHNIQUES)


E2E_LAYERS = {"TASK_FOCUSED", "START_INTEGRATION", "LOCAL_FRESH", "STAGING_FULL", "RC_INDEPENDENT", "PRODUCTION_SMOKE", "MIGRATION_RECOVERY"}
LAYER_DUE = {
    "TASK_FOCUSED": "TASK",
    "START_INTEGRATION": "START_CLOSE",
    "LOCAL_FRESH": "LOCAL_FRESH",
    "STAGING_FULL": "STAGING",
    "RC_INDEPENDENT": "RC",
    "PRODUCTION_SMOKE": "PRODUCTION",
    "MIGRATION_RECOVERY": "STAGING",
}

TECH_DIMENSIONS = {
    "E2E_BEHAVIOR": ["Q03", "Q07"],
    "A11Y_AUTOMATED": ["Q05"],
    "KEYBOARD_FOCUS": ["Q03", "Q05"],
    "LAYOUT_GEOMETRY": ["Q04", "Q05"],
    "VISUAL_PROFESSIONAL_REVIEW": ["Q04", "Q06"],
    "VISUAL_REGRESSION": ["Q04"],
    "BUSINESS_ORACLE": ["Q01", "Q08", "Q09"],
    "FORM_FRICTION": ["Q02", "Q03"],
    "TOUCH_INPUT": ["Q04", "Q05"],
    "ZOOM_REFLOW": ["Q03", "Q05"],
    "I18N_RTL": ["Q03", "Q05"],
    "MOTION_REDUCED": ["Q03", "Q04"],
    "API_CONTRACT": ["Q08"],
    "DB_MIGRATION": ["Q08"],
    "CONCURRENCY_IDEMPOTENCY": ["Q08"],
    "EVENTS_ASYNC": ["Q08", "Q09"],
    "AI_EVAL": ["Q08", "Q10"],
    "SECURITY": ["Q10"],
    "PERFORMANCE": ["Q11"],
    "RECOVERY": ["Q11", "Q12"],
    "PACKAGE_INSTALL": ["Q12"],
}

QUALITY_DIMENSIONS = [f"Q{i:02d}" for i in range(1, 13)]
VISUAL_FACES = [f"V{i:02d}" for i in range(1, 17)]
# V01 is proven by the same-candidate evidence/screenshot binding, V09/V10 only
# apply to media/licence and professional-workbench tasks; they are explicit
# evidence-only faces rather than a technique mapping.
VISUAL_FACE_EVIDENCE_ONLY = {
    "V01": "same-candidate source/build/runtime screenshot+trace",
    "V09": "media/licence task evidence",
    "V10": "professional-workbench task evidence",
}

TECH_VISUAL_FACES = {
    "E2E_BEHAVIOR": ["V07", "V13"],
    "A11Y_AUTOMATED": ["V12"],
    "KEYBOARD_FOCUS": ["V12"],
    "LAYOUT_GEOMETRY": ["V02", "V03"],
    "VISUAL_PROFESSIONAL_REVIEW": ["V04", "V05", "V06", "V15"],
    "VISUAL_REGRESSION": ["V16"],
    "BUSINESS_ORACLE": ["V13"],
    "FORM_FRICTION": ["V05", "V07", "V13"],
    "TOUCH_INPUT": ["V03", "V11"],
    "ZOOM_REFLOW": ["V03"],
    "I18N_RTL": ["V03", "V04"],
    "MOTION_REDUCED": ["V08"],
    "PERFORMANCE": ["V14"],
}


def enrich_quality(task: dict) -> list[dict]:
    out = []
    for q in task.get("quality_selection") or []:
        if not isinstance(q, dict):
            continue
        q = dict(q)
        tech = str(q.get("technique") or "")
        if tech in TECH_DIMENSIONS and not q.get("dimensions"):
            q["dimensions"] = list(TECH_DIMENSIONS[tech])
        if tech in TECH_VISUAL_FACES and not q.get("visual_faces"):
            q["visual_faces"] = list(TECH_VISUAL_FACES[tech])
        out.append(q)
    return out


def missing_quality_metadata(task: dict) -> list[str]:
    bad = []
    valid_faces = set(VISUAL_FACES) | set(VISUAL_FACE_EVIDENCE_ONLY)
    for q in task.get("quality_selection") or []:
        if not isinstance(q, dict):
            continue
        tech = str(q.get("technique") or "")
        if tech in TECH_DIMENSIONS and not q.get("dimensions"):
            bad.append(f"{tech}:dimensions")
        if tech in TECH_VISUAL_FACES and not q.get("visual_faces"):
            bad.append(f"{tech}:visual_faces")
        unknown_q = [str(x) for x in (q.get("dimensions") or [])
                     if str(x) not in QUALITY_DIMENSIONS]
        if unknown_q:
            bad.append(f"{tech}:unknown-dimensions:{unknown_q[:4]}")
        unknown_v = [str(x) for x in (q.get("visual_faces") or [])
                     if str(x) not in valid_faces]
        if unknown_v:
            bad.append(f"{tech}:unknown-visual-faces:{unknown_v[:4]}")
    return bad


def bad_acceptance_layer(layer: str, due: str) -> bool:
    layer = str(layer or "").upper()
    due = str(due or "").upper()
    if layer in LAYER_DUE:
        return due != LAYER_DUE[layer]
    return False


E2E_MODES = {
    "REQUIRED_FOCUSED", "DEFERRED_TO_SURFACE", "NOT_APPLICABLE",
    "ENVIRONMENT_E2E", "FULL_SYSTEM", "INDEPENDENT_RECHECK", "PRODUCTION_SMOKE",
}
SYSTEM_E2E_MODES = {"ENVIRONMENT_E2E", "FULL_SYSTEM", "INDEPENDENT_RECHECK", "PRODUCTION_SMOKE"}
UI_CASE_TECHNIQUES = UI_BASE | {
    "E2E_BEHAVIOR", "KEYBOARD_FOCUS", "LAYOUT_GEOMETRY", "VISUAL_REGRESSION",
    "FORM_FRICTION", "TOUCH_INPUT", "ZOOM_REFLOW", "I18N_RTL", "MOTION_REDUCED",
}


def binding_cases(task: dict) -> list[dict]:
    binding = task.get("e2e_binding") if isinstance(task.get("e2e_binding"), dict) else {}
    return [c for c in (binding.get("cases") or []) if isinstance(c, dict)]


def e2e_binding_issues(task: dict) -> list[str]:
    """Structural issues of a Task's E2E binding, independent of the task map."""
    binding = task.get("e2e_binding")
    if not isinstance(binding, dict) or not binding:
        return ["binding missing"]
    mode = str(binding.get("mode") or "").upper()
    issues = []
    if mode not in E2E_MODES:
        issues.append(f"unknown mode {mode!r}")
        return issues
    impact = default_impact(task)
    ui = bool(impact.get("ui_surfaces") or impact.get("interactive_ui_change") or impact.get("visual_change"))
    if mode == "REQUIRED_FOCUSED":
        if str(binding.get("owner_task") or task.get("task_id")) != str(task.get("task_id")):
            issues.append("REQUIRED_FOCUSED owner is not this Task")
        if not binding.get("scenarios"):
            issues.append("REQUIRED_FOCUSED has no scenarios")
        cases = binding_cases(task)
        if not cases:
            issues.append("REQUIRED_FOCUSED has no cases")
        for c in cases:
            cid = str(c.get("case_id") or "")
            technique = str(c.get("technique") or "").upper()
            if not cid or not technique:
                issues.append("case lacks case_id/technique")
            if not (c.get("test_path") or c.get("command")):
                issues.append(f"case {cid} lacks test_path/command")
            if technique in UI_CASE_TECHNIQUES:
                if not c.get("browser_project"):
                    issues.append(f"case {cid} has no browser_project for a browser technique")
                if not c.get("test_path"):
                    issues.append(f"case {cid} has no test_path for a browser technique")
                elif str(c.get("test_path")) not in str(c.get("command") or ""):
                    issues.append(f"case {cid} command does not execute its test_path")
            if not c.get("assertion"):
                issues.append(f"case {cid} lacks assertion")
    elif mode == "DEFERRED_TO_SURFACE":
        deferred = binding.get("deferred_to") or []
        if not deferred:
            issues.append("DEFERRED_TO_SURFACE has no deferred_to")
        if str(task.get("task_id")) in [str(x) for x in deferred]:
            issues.append("Task defers to itself")
        if not binding.get("reason"):
            issues.append("DEFERRED_TO_SURFACE has no reason")
    elif mode == "NOT_APPLICABLE":
        if not binding.get("reason"):
            issues.append("NOT_APPLICABLE has no reason")
        if ui and (impact.get("ui_surfaces") or task.get("ux_journeys")):
            issues.append("UI-impact Task is NOT_APPLICABLE")
    elif mode in SYSTEM_E2E_MODES:
        if str(task.get("verification_scope") or "").upper() != "SYSTEM":
            issues.append(f"{mode} is reserved for SYSTEM Tasks")
    # Required UI families need a concrete case on the Task that owns E2E.
    if mode == "REQUIRED_FOCUSED":
        cases = binding_cases(task)
        case_tech = {str(c.get("technique") or "") for c in cases}
        selected = {tech for tech, q in quality_map(task).items()
                    if str(q.get("decision") or "").upper() == "REQUIRED"}
        for tech in sorted((selected & UI_CASE_TECHNIQUES) - case_tech):
            issues.append(f"required UI family {tech} has no case")
        declared = {str(x) for tech, q in quality_map(task).items()
                    if tech in UI_CASE_TECHNIQUES for x in (q.get("case_ids") or [])
                    if not str(x).startswith("PAGE-")}
        case_ids = {str(c.get("case_id")) for c in cases}
        if declared and not declared <= case_ids:
            issues.append(f"quality_selection references unknown cases {sorted(declared - case_ids)[:6]}")
    return issues


BROWSER_RUNNERS = ("playwright", "cypress", "webdriver", "selenium", "puppeteer", "wdio")


def browser_e2e_tasks(tasks: list[dict]) -> list[dict]:
    """Tasks whose binding carries browser-bearing cases, in any E2E mode."""
    out: list[dict] = []
    for task in tasks:
        if not isinstance(task, dict):
            continue
        binding = task.get("e2e_binding") if isinstance(task.get("e2e_binding"), dict) else {}
        mode = str(binding.get("mode") or "").upper()
        if mode in {"NOT_APPLICABLE", "DEFERRED_TO_SURFACE", ""}:
            continue
        for case in binding.get("cases") or []:
            if not isinstance(case, dict):
                continue
            if (str(case.get("technique") or "").upper() in UI_CASE_TECHNIQUES
                    or bool(case.get("browser_project"))):
                out.append(task)
                break
    return out


def harness_required(plan: dict, tasks: list[dict]) -> bool:
    """Browser proof exists at Task or staging level, so it needs a harness."""
    if browser_e2e_tasks(tasks):
        return True
    deployment = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
    for stage in deployment.get("stages") or []:
        if (isinstance(stage, dict)
                and str(stage.get("stage_id") or "").upper() == "STAGING_FULL"
                and stage.get("browser_projects")):
            return True
    return False


def e2e_harness_issues(plan: dict, tasks: list[dict]) -> list[str]:
    """Structural contract for the one shared browser E2E harness.

    A browser suite without one declared runner/config/fixture namespace lets
    every Task invent its own browser and turns the suite into theater. The
    harness is a Task, not a paragraph: its runner, config and namespace are
    read by the package verifier and by every focused browser case.
    """
    harness = plan.get("e2e_harness") if isinstance(plan.get("e2e_harness"), dict) else {}
    required = harness_required(plan, tasks)
    if not harness:
        return (["E2E_HARNESS_MISSING: browser E2E is declared but e2e_harness is absent"]
                if required else [])
    issues: list[str] = []
    mode = str(harness.get("applicability") or "REQUIRED").upper()
    if mode == "NOT_APPLICABLE":
        if required:
            issues.append("E2E_HARNESS_NA_BROWSER: browser E2E exists, so the harness cannot be NOT_APPLICABLE")
        if not str(harness.get("reason") or "").strip():
            issues.append("E2E_HARNESS_NA_REASON: NOT_APPLICABLE needs a factual reason")
        return issues
    if mode != "REQUIRED":
        return [f"E2E_HARNESS_APPLICABILITY: {mode!r}"]
    task_id = str(harness.get("task_id") or "").strip()
    if not task_id:
        issues.append("E2E_HARNESS_TASK_UNKNOWN: task_id is empty")
    elif not any(str(t.get("task_id")) == task_id for t in tasks if isinstance(t, dict)):
        issues.append(f"E2E_HARNESS_TASK_UNKNOWN: {task_id} is not a Task")
    runner = str(harness.get("runner") or "").strip()
    if not runner:
        issues.append("E2E_HARNESS_RUNNER_MISSING")
    elif not runner.startswith(("pnpm ", "npm ", "npx ", "yarn ", "python", "node ", "go ", "dotnet ", "mvn ", "gradle", "bun ")):
        issues.append("E2E_HARNESS_RUNNER_INVALID: runner is not an executable test command")
    if not str(harness.get("config_path") or "").strip():
        issues.append("E2E_HARNESS_CONFIG_MISSING: config_path is empty")
    if not str(harness.get("fixture_namespace") or "").strip():
        issues.append("E2E_HARNESS_NAMESPACE_MISSING")
    if not isinstance(harness.get("browsers"), list) or not harness.get("browsers"):
        issues.append("E2E_HARNESS_BROWSERS_MISSING")
    cleanup = harness.get("cleanup")
    if cleanup is not None:
        if not isinstance(cleanup, dict) or not str(cleanup.get("command") or "").strip():
            issues.append("E2E_HARNESS_CLEANUP: cleanup has no command")
        elif cleanup.get("always") is not True:
            issues.append("E2E_HARNESS_CLEANUP: cleanup must run always=true")
    return issues


EXECUTING_E2E_MODES = {"REQUIRED_FOCUSED", "FULL_SYSTEM", "ENVIRONMENT_E2E",
                       "INDEPENDENT_RECHECK", "PRODUCTION_SMOKE"}


def journey_binding_issues(plan: dict, tasks: list[dict]) -> list[str]:
    """Every declared journey must be executed by a working Task or required stage.

    A string reference from a NOT_APPLICABLE Task, or from a stage that is not
    in required_stages under an applicable deployment contract, is not execution.
    """
    journeys = [j for j in (plan.get("journey_registry") or []) if isinstance(j, dict)]
    if not journeys:
        return []
    by_id = {str(t.get("task_id")): t for t in tasks if isinstance(t, dict)}
    referenced: set[str] = set()

    def add_task(task: dict, seen: set[str]) -> None:
        tid = str(task.get("task_id") or "")
        if not tid or tid in seen:
            return
        seen.add(tid)
        binding = task.get("e2e_binding") if isinstance(task.get("e2e_binding"), dict) else {}
        mode = str(binding.get("mode") or "").upper()
        if mode in EXECUTING_E2E_MODES:
            for jid in binding.get("journey_ids") or []:
                referenced.add(str(jid))
        elif mode == "DEFERRED_TO_SURFACE":
            for target_id in binding.get("deferred_to") or []:
                target = by_id.get(str(target_id))
                if target:
                    add_task(target, seen)

    for task in tasks:
        if isinstance(task, dict):
            add_task(task, set())
    deployment = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
    applicability = str(deployment.get("applicability") or "").upper()
    required_stages = {str(s).upper() for s in (deployment.get("required_stages") or []) if str(s)}
    if applicability in {"REQUIRED", "CONDITIONAL"}:
        for stage in deployment.get("stages") or []:
            if not isinstance(stage, dict):
                continue
            sid = str(stage.get("stage_id") or stage.get("id") or "").upper()
            if sid not in required_stages:
                continue
            for key in ("journey_ids", "critical_journey_ids"):
                for jid in stage.get(key) or []:
                    referenced.add(str(jid))
    missing = []
    for journey in journeys:
        jid = str(journey.get("journey_id") or "")
        if jid and jid not in referenced:
            missing.append(jid)
    return [f"JOURNEY_NOT_EXECUTABLE: {jid}" for jid in missing]


def journey_coverage_issues(stage: dict, journeys: list[str], key: str) -> list[str]:
    """P0 journeys a required stage does not run; per-journey exception is explicit."""
    covered = {str(x) for x in (stage.get(key) or [])}
    exceptions = (stage.get("journey_exceptions")
                  if isinstance(stage.get("journey_exceptions"), dict) else {})
    missing = []
    for jid in journeys:
        if jid in covered:
            continue
        approval = exceptions.get(jid)
        if (isinstance(approval, dict) and str(approval.get("reason") or "").strip()
                and str(approval.get("reviewer") or "").strip()
                and str(approval.get("evidence") or "").strip()):
            continue
        missing.append(jid)
    return missing


# Fields that may legitimately change after the plan is compiled (execution
# state, identities and receipts). build_onepack's content_digest and
# onepack's check_effective_content must use this one definition.
EFFECTIVE_MUTABLE = {
    "status", "start_status", "evidence_refs", "evidence_id", "candidate_tree",
    "commit_sha", "commit", "commit_tree", "commit_candidate", "completed_at",
    "reviewed_at", "status_source", "done_receipt", "verified_at",
    "integrated_tree", "start_commit_sha", "start_commit_tree",
    "start_commit_candidate", "commit_scope", "included_task_commits",
    "stage_review_mode", "no_new_stage_risk_reason", "task_review_refs",
    "case_run_refs", "newly_executed_cases", "reused_evidence", "closed_at",
    "run_id", "result", "plan_digest", "content_digest",
    "capsule_sha256", "source_sha256", "close_gate",
}
