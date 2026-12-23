# Task E2E binding, journey registry and deployment contract (v4.0)

> Framework for spec 05.3, 06.1–06.7 and 08.1–08.8. The agent decides the
> mode/owner/browser/environment; the skill checks only hard invariants. It
> never runs Playwright/axe/deployment or claims their PASS.

## 1. Three valid E2E ownership patterns

| Pattern | Who owns browser proof | Example |
|---|---|---|
| `REQUIRED_FOCUSED` | this Task, on its own candidate | UI Task completes a visible journey |
| `DEFERRED_TO_SURFACE` | a named later surface Task | backend Task defers browser proof to its UI consumer |
| `FULL_SYSTEM` / `ENVIRONMENT_E2E` / `INDEPENDENT_RECHECK` / `PRODUCTION_SMOKE` | a dedicated release/E2E Task | Staging, RC, fresh install, production smoke |

`NOT_APPLICABLE` is allowed only with a factual reason; a UI-impact Task cannot
use it to escape browser proof. A deferred Task must point to a real Task whose
binding actually carries `REQUIRED_FOCUSED`/`FULL_SYSTEM`/`ENVIRONMENT_E2E`.

## 2. Task `e2e_binding`

```json
{
  "mode": "REQUIRED_FOCUSED",
  "owner_task": "T-UI-01",
  "deferred_to": [],
  "scenarios": ["login", "axe", "keyboard", "layout", "visual"],
  "browser_projects": ["chromium-desktop-1440", "webkit-mobile-390"],
  "journey_ids": ["JRN-LOGIN-001"],
  "reason": "visible login surface",
  "cases": [{
    "case_id": "A-T-UI-01-A11Y",
    "technique": "A11Y_AUTOMATED",
    "test_path": "tests/e2e/login.spec.ts",
    "command": "pnpm playwright test tests/e2e/login.spec.ts --project=chromium-desktop-1440",
    "browser_project": "chromium-desktop-1440",
    "assertion": "axe scan + role/name + focus return",
    "required_artifacts": ["axe_report", "keyboard_trace"]
  }]
}
```

Rules:

- `REQUIRED_FOCUSED`: this Task owns `cases`; every `REQUIRED` UI quality
  family has a case with `technique`, test/command, assertion and host.
- `DEFERRED_TO_SURFACE`: `deferred_to` is a real Task and that Task has a
  matching focused/system binding; the backend Task still owns API/DB/event
  cases.
- `NOT_APPLICABLE`: factual reason; no UI-impact escape.
- release modes are only for `verification_scope: SYSTEM` Tasks.
- `quality_selection.case_ids` resolve to `e2e_binding.cases` for UI families.
- axe is a case with a real browser/URL/role/state and assertion, not a
  screenshot or an artifact name. Keyboard/layout/visual are separate cases.

### 2.1 Shared browser E2E harness

Browser proof is one shared harness, declared once at package level and owned
by a real Task. Without it every Task invents a private browser, fixture and
seed, and the suite cannot be run or trusted as a whole.

```json
{
  "applicability": "REQUIRED",
  "task_id": "T-E2E-HARNESS",
  "runner": "pnpm playwright test --config tests/e2e/playwright.config.ts",
  "config_path": "tests/e2e/playwright.config.ts",
  "fixture_namespace": "pkg-e2e",
  "base_url_env": "E2E_BASE_URL",
  "browsers": ["chromium-desktop-1440", "webkit-mobile-390"],
  "cleanup": {"command": "pnpm e2e:cleanup", "always": true}
}
```

Rules:

- Required when any Task carries a browser `REQUIRED_FOCUSED` case (a
  `UI_CASE_TECHNIQUES` case or a case with `browser_project`) or when
  `STAGING_FULL` declares `browser_projects`. No browser proof means the field
  may be omitted.
- `task_id` is a real Task; that Task has its own `test_paths` or a reviewed
  `test_obligation`, so harness setup is executed, not just named.
- `config_path` is a real file inside the package and names a browser runner
  (Playwright/Cypress/WebDriver/Selenium/Puppeteer/WDIO).
- `fixture_namespace` and `browsers` are non-empty; the namespace isolates the
  suite from development and production data.
- `NOT_APPLICABLE` is rejected while browser cases exist; a factual `reason` is
  required when it is genuinely unused.
- `cleanup` runs even after a failed case; `always: true` is the declared form.

## 3. Journey registry

```json
{
  "journey_id": "JRN-LOGIN-001",
  "name": "login",
  "priority": "P0",
  "actor": "consumer",
  "layers": ["UI", "API", "DB"],
  "browsers": ["chromium-desktop-1440", "webkit-mobile-390"],
  "focused_tasks": ["T-UI-01"],
  "full_system_task": "SYS-G-STAGING",
  "independent_task": "SYS-G-RC",
  "smoke_ids": ["SMOKE-001"]
}
```

P0 journeys need an owner and browser/device matrix. Focused owners must carry
`REQUIRED_FOCUSED`; full/independent owners must carry the matching release
mode. A journey cannot be silently removed or downgraded.

Every declared journey must be executed: its id appears in at least one Task's
`e2e_binding.journey_ids` or in a deployment stage `journey_ids` /
`critical_journey_ids`. A registry entry that no Task or stage runs is
`JOURNEY_NOT_EXECUTABLE`.

When `STAGING_FULL` is a required stage, its `journey_ids` must cover every P0
journey; when `RC_INDEPENDENT` is required, its `critical_journey_ids` must do
the same. A deliberate exclusion is a per-journey `journey_exceptions` entry
with `reason` + `reviewer` + `evidence`; a smaller friendly subset is rejected
as `STAGING_P0_JOURNEY_UNCOVERED` / `RC_P0_JOURNEY_UNCOVERED`.

## 4. Deployment contract

```json
{
  "applicability": "REQUIRED",
  "shape": "FULLSTACK_WEB",
  "migration_required": true,
  "artifact": {"build_command": "pnpm build", "digest_algorithm": "sha256", "same_artifact": true},
  "required_stages": ["LOCAL_FRESH", "STAGING_FULL", "RC_INDEPENDENT", "RELEASE", "PRODUCTION_SMOKE"],
  "stages": [
    {"stage_id": "LOCAL_FRESH", "gate_id": "G-LOCAL-FRESH", "layer": "LOCAL_FRESH",
     "environment": "local", "command": "pnpm acceptance:local",
     "oracle": "fresh install/migrate/restart/readback", "required_stage_tests": ["tests/env/local.spec.ts"],
     "required_evidence": ["junit", "trace", "install_log"],
     "review_roles": ["REVIEW_A", "REVIEW_B", "DEPLOYMENT_OWNER"]},
    {"stage_id": "STAGING_FULL", "gate_id": "G-STAGING", "layer": "STAGING_FULL", "environment": "staging",
     "command": "pnpm acceptance:staging", "oracle": "all P0 journeys",
     "required_stage_tests": ["tests/e2e/staging/"], "required_evidence": ["junit", "trace", "staging_report"]},
    {"stage_id": "RC_INDEPENDENT", "gate_id": "G-RC", "layer": "RC_INDEPENDENT", "environment": "staging",
     "command": "pnpm acceptance:rc", "oracle": "fresh independent replay on same artifact",
     "required_stage_tests": ["tests/e2e/rc/"], "required_evidence": ["junit", "trace", "rc_report", "rc_receipt"]},
    {"stage_id": "RELEASE", "gate_id": "G-RELEASE", "layer": "RC_INDEPENDENT", "environment": "staging",
     "command": "pnpm release:verify", "oracle": "release record",
     "required_stage_tests": ["tests/release/"], "required_evidence": ["release_record", "rc_receipt", "artifact_digest"]},
    {"stage_id": "PRODUCTION_SMOKE", "gate_id": "G-PROD", "layer": "PRODUCTION_SMOKE", "environment": "production",
     "command": "pnpm acceptance:smoke", "oracle": "non-destructive production smoke",
     "required_stage_tests": ["tests/e2e/production-smoke/"], "required_evidence": ["smoke_report", "trace", "release_record"]}
  ],
  "release": {"authorization_required": true, "independent_rc": true, "same_artifact": true,
              "smoke_registry": ["SMOKE-001"]},
  "inventory": {"path": "EXECUTION/DEPLOYMENT_INVENTORY.json",
                "required_fields": ["source_sha", "artifact_digest", "environment_id", "core", "capabilities"]},
  "providers": [{"provider_id": "payments", "capability": "payment",
                 "development_mode": "REAL_CLIENT", "client_status": "REAL_CLIENT_IMPLEMENTED",
                 "credential_source": "USER_PROVIDED", "configuration_status": "CONFIGURED",
                 "production_mode": "LIVE_VERIFIED", "runtime_fallback": "FAIL_CLOSED",
                 "mock_in_runtime": false, "contract_test": "tests/providers/payments.contract.test.ts",
                 "probe": "official readback", "probe_receipt": "evidence/payments/readback.json"}],
  "post_release": {"required": false, "checks": []}
}
```

Rules:

- `REQUIRED` means all required stages, gates and SYSTEM Tasks exist; each has
  a real command/oracle/tests/evidence and `review_roles`.
- `execution_gate deployment` checks the stage review bundle: RC must not reuse
  Staging principal/session/seed/run; Release/Production must not reuse RC;
  Staging/RC/Release/Production must share one artifact digest.
- Positive stage semantics: Staging needs `browser_projects`, `journey_ids`,
  `clean_seed=true`, `first_run=true`; RC needs `fresh_seed=true`,
  `critical_journey_ids`; Release needs authorization/artifact digest flags;
  Production needs `smoke_registry` and `read_only=true`.
- Release identity bundle: `artifact.required_digests` should include
  lockfile/package/schema/migration_manifest/sbom/provenance; release record
  needs a path; LIVE providers need `probe_receipt` slots.
- Review receipts need `host_call_ref`/`agent_run_id`; a role string alone is
  not a positive host receipt.
- Stage roles are project-local. The skill requires capabilities, not fixed
  names: Staging needs `E2E`, RC needs `AUDIT`, Release/Production needs
  `RELEASE`, and every stage needs `CONFORMANCE` + `ENGINEERING`. The project
  maps those capabilities to its own role names in `review_roles`.
  `execution_gate task` requires the declared roles and rejects a reviewer
  principal equal to the builder.
- `NOT_APPLICABLE` needs a factual reason and no staging/RC/production gates.
- `CONDITIONAL` needs a trigger and owner, and still runs `check_production_obligations`; it cannot hide production MUST clauses by leaving the REQUIRED branch early.
- `REQUIRED` for `FULLSTACK_WEB` with UI/journey/provider surfaces must declare the full `LOCAL_FRESH → STAGING_FULL → RC_INDEPENDENT → RELEASE → PRODUCTION_SMOKE` ladder. A shortened `required_stages` no longer skips staging/RC/release gates.
- Fresh/Staging/RC/Production consume the same artifact digest; RC is an
  independent replay, not a re-build.
- `DEPLOYMENT_INVENTORY.json` is a slot at package stage (`origin:
  NOT_EXPORTED`); only a deployed runtime can export `origin:
  deployed_runtime`. Config-ready is not LIVE.
- Provider `production_mode: LIVE_VERIFIED` requires a real probe/readback
  contract; simulated evidence never becomes LIVE.
- Package stage records contracts/evidence slots only; it never claims a
  deployment, release GO or production smoke PASS.

### 4.1 Release assurance record

A recorded GO is a chain, not a sentence. `release_check` requires:

- `rc_receipt` resolves to a package file or an `EVIDENCE_INDEX` record, and
  its `artifact_digest` equals the release artifact. A dangling receipt string
  is `rc_receipt ... does not resolve`.
- When `RC_INDEPENDENT` is a required stage, the receipt declares
  `fresh_replay: true`, `seed_namespace`, `environment_id`, and a
  `journey_cases` matrix covering every P0 journey×browser. Each case must be
  `status=PASS`, `first_run_status=PASS`, `retries=skipped=flaky=0`,
  `negative_assertions=true`, with a 64-hex `native_report_sha256`.
- Every `deployment_contract.artifact.required_digests` key appears in the
  release `supply_chain` (or `artifact_digests`) as a real digest.
- For a compiled package, every `CLOSED_DONE` START row has a `close_gate`
  whose file exists, whose `file_sha256` still matches, and whose
  `receipt_digest` matches the receipt. Status strings alone are not closure;
  a generated `CLOSED_DONE` without a close gate is P1 at any point, not a
  legacy P2. The receipt's `trust_basis` is
  `LOCAL_HOST_SESSION_TRACEABLE_NOT_TAMPER_PROOF`: content hashes detect
  edits, not a host that recomputes a self-consistent forgery. When the host
  sets the secret environment variable `ENGINEERING_DELIVERY_HOST_KEY`, the
  receipt carries `trust_basis=HOST_HMAC_SHA256` and `host_hmac`; verification
  then requires and recomputes the HMAC, so a package editor cannot re-sign a
  forged receipt. Without that key the boundary remains local and explicit.
- When `release.host_trust.required` is true, `host_trust_proof` is an Ed25519
  signature over the canonical release identity
  (`release_id, go_no_go, artifact_digest, plan_digest, authorization_ref,
  rc_receipt`) using the public key named by `public_key_env`. Missing key,
  bad signature and wrong key id fail closed.
- GO accepts only `DONE` Tasks. `deployment_contract.applicability=REQUIRED`
  must declare `required_stages`, and any declared release-grade stage must
  be required. `PRODUCTION_SMOKE` is post-GO evidence, not a GO precondition.
- The RC receipt must resolve to a package file or Evidence Index record (an
  inline object is not a receipt) and carry a P0 journey×browser matrix whose
  native report file exists and matches its sha256. Stage evidence must be a
  structured JSON record with `artifact_digest`, `run_id` and
  `observed_postcondition`; Staging also carries a P0 journey matrix.
- Enabled core Providers must be `LIVE_VERIFIED` at GO; `CONFIG_READY` is not
  LIVE. An active `release_contract` must name a real producer Task and a
  production gate tied to a required deployment stage.

## 5. Checks

`onepack` checks binding mode/owner/deferral/cases, the shared harness
(Task/runner/config/fixture namespace/browsers), journey executability, P0
journey coverage at Staging/RC, required stages/gates/tasks, release
authorization/RC/same-artifact, inventory, provider probes and post-release
checks. `build_onepack` materializes case gates and deployment stages; it does
not invent browser/deployment evidence.

## v6
- Browser cases keep one `test_path::case` identity across Task, START and Release; assertions are not duplicated.
- Chromium runs axe; Firefox/WebKit run compatibility E2E; axe evidence from Chromium cannot stand in for another browser.
- Page gates carry actor, surface, viewport matrix and conditional artifacts (`axe_report`, `keyboard_trace`, `layout_metrics`, native manual evidence).
- The viewport matrix is 390x844 and 1280x720/1280x900 as declared by the plan; report evidence must match.
