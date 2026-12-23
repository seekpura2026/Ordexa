# engineering-delivery changelog

## v6.3.4 — mode router, execution contract, facts and impact

This release absorbs the useful execution-layer patterns from a real TradeOS
1.5.7 mother package without copying its deferred-independence gap. It adds a
deterministic mode router, a read-only execution contract, structured facts,
native collection/execution inventory comparison, consumer-impact vocabulary,
and reviewed repair scopes.

- **Mode router**: `EXECUTION/MODE.json` + `checks/mode_route.py`. Two
  orthogonal dimensions (`rigor_mode`, `package_mode`) plus `profile`
  (`DEMO/DELIVERY/REGULATED`). Default is `START_GATED + IN_PACKAGE + DELIVERY`;
  `SINGLE_MAINLINE` requires single builder/team, no regulated/external audit,
  and a CI receipt for delivery claims. Mode is a package-level lock and
  `onepack` rejects missing/inconsistent modes.
- **Execution contract**: `EXECUTION/EXECUTION_CONTRACT.json` +
  `checks/execution_contract.py`, a deterministic read-only projection of
  `TASKS`/`ACCEPTANCE` (cases, branches, layers, consumer edges). It is not a
  second plan and is verified against source digests.
- **Facts**: `EXECUTION/FACTS/` + `SCHEMAS/execution-fact.schema.json` +
  `checks/fact_check.py`; `factRefs` must resolve to archived logs/artifacts
  with matching SHA-256. `SELF_REVIEW` remains a local self-check, not
  independent acceptance.
- **Native inventory**: `checks/native_inventory.py` compares collected and
  executed selectors; missing, unexpected, skipped, duplicate or failed target
  rows are rejected.
- **Consumer impact**: `EXECUTION/IMPACT_CONTRACT.json` +
  `checks/impact_contract.py`, separating business consumer candidates from
  schedule descendants; a candidate is only verified by a current-commit
  regression/fact.
- **Repair scope**: `CHANGE_CONTROL.repair_scopes` makes reopen/repair a
  reviewed, history-preserving action; a repaired task cannot silently rewrite
  its old tests.
- **Imported plans**: `EXECUTION/TRACE_CROSSWALK.json` +
  `checks/trace_crosswalk.py` provide a two-way mapping between external
  package layers and this skill's `PRD_INDEX`/`ACCEPTANCE`/`TASKS`/design
  layers. `references/trace-crosswalk.md` records the TradeOS crosswalk.
- `verify_skill.py` runs all new self-tests; no spec text change and no
  existing gate removed.

## v6.3.3 — change control and as-built design conformance

This release responds to a real construction package's feedback: the strict
control plane was directionally right, but it had no legal path for revising a
canonical test, registering/upgrading test tooling, applying a design revision,
or recording which design zones were actually built. The result was ad-hoc
control-plane extension and repeated "true gap vs mapping" checks.

- New execution ledger `EXECUTION/CHANGE_CONTROL.json` with five sections:
  `test_revisions`, `tooling_register`, `design_revisions`,
  `design_conformance`, `control_plane_extensions`.
- New `checks/change_control.py validate|--self-test`: validates review
  independence, hashes, revision chains, pinned tool versions, apply paths,
  per-zone as-built status, GAP decisions, and extension self-tests. It rejects
  `weakens_gate=true` and placeholder reviewers.
- New `references/change-control.md`: legal change paths, fail-closed
  control-plane self-test rules, and cost controls that do not weaken gates:
  batch baselines per unchanged test file/commit, page-level design observation
  reuse with action/zone mapping, and `DEMO`/`DELIVERY`/`REGULATED` rigor
  profiles.
- Design conformance requires every required page zone to be `IMPLEMENTED`,
  `MAPPED_EQUIVALENT`, `DEFERRED` or `GAP`; `MAPPED_EQUIVALENT` needs a real
  locator/mapping, `DEFERRED` needs a real Task/acceptance, and `GAP` needs a
  business decision. This separates a true missing zone from a mapping issue.
- Package entries (`START_HERE.md`, `AGENTS.md`, `README.md`), runbook,
  change-lifecycle, test-identity-history and UX references now point at the
  ledger. `verify_skill.py` runs the new checker self-test (527 steps).
- No spec text change; no existing gate removed; the ledger is an
  execution-layer record, not a second START/Task plan.

## v6.3.2 — six-route professional audit remediation

This release closes the confirmed P1 findings of a six-route independent audit
(deployment/install, source admission, semantic/model/plan, package execution,
adversarial security, fresh-user trial). It does not claim the skill now
understands arbitrary PRDs; the Agent still authors semantics.

- Source fidelity: two-column key/value and role tables keep the subject (and
  numeric business tables are no longer discarded as references); escaped
  pipes and code spans survive table tokenization; CRLF/BOM sources hash the
  same canonical text as the registry; MUST→non-MUST assignment requires a
  reason and owner; placeholder reviewers are rejected.
- Admission integrity: stale/REJECT source reviews block registry and intake
  admission; round ids cannot be reused; bindings are required exactly for
  PRD+TECH_DESIGN and the template covers both MUST sets; resolved conflicts
  are accepted; malformed external conflict ledgers fail closed.
- Compiler correctness: event routes require the consumer to be downstream of
  the producer; generated system gates depend on real `SYS-G-*` tasks; per-MUST
  generated gates satisfy the frozen coverage summary and TECH_DESIGN case
  check; TD statements materialize document-graph nodes; deferred/trigger
  writes reject unknown Tasks; semantic-owner fallback is accepted; task cycles
  fail at `build_plan`; NON_GOAL/OPEN do not require acceptance cases; stale
  `ONEPACK_PLAN` no longer shadows `PLAN_MAPPING`.
- Package/execution: task-first RUN evidence is detected before rebuild and the
  evidence index is preserved; a PASS gate with missing required artifacts is
  rejected by verify/export; Task contexts and RUN_PROTOCOL include
  `evidence tdd-suite` and `run task-precommit`; a failing verify records
  handoff blockers instead of authorizing START.
- Security: compiler outputs use contained, symlink-safe writes
  (`path_safety.py`); source snapshots validate before copying; team-audit
  round ids are path-safe; verify runs the skill's domain checker, not
  package-controlled code, and package live-inventory commands require an
  explicit `--run-live-checks`; source size/statement limits and non-object
  ledger guards fail with structured errors.
- Packaging: release zip preserves executable bits and no longer ships stale
  root history; README documents a clean upgrade (delete then unzip) and no
  longer points at files absent from the installed tree.

Regression: `verify_skill.py` 526/526 PASS; fixtures 8/8; strict spec coverage
PASS; template manifest 139 entries PASS; source and extracted zip share the
same `skill_tree_sha256`.

## v6.3.1 — repository layout: runtime only at root

Repository hygiene release; no construction-package semantics changed.

- Historical audits, releases, plans and regression records moved under
  `docs/` (`docs/audits`, `docs/releases`, `docs/plans`, `docs/regressions`).
  They stay as evidence, but are not runtime skill content.
- `scripts/build_release.py` excludes `docs/`, so the install zip contains only
  runtime files (`SKILL.md`, `references/`, `templates/`, `scripts/`, version
  and verification manifests).
- `templates/package/checks/verify_skill.py` excludes `docs/` from
  `skill_tree_sha256`, so repository history does not change runtime identity.
- Root `README.md` states what to install and what is repository history.
- No template behavior, gate, spec text or package contract changed.

Historical entries below may name pre-6.3.1 bare paths; those files now live under
`docs/` (see `docs/README.md` for the mapping).

## v6.3.0 — PRD-to-package closure

This release closes the professional audit of the documented PRD → one-piece
package path. The audit found a table-block P0 and several P1 defects that made
a normal PRD impossible to compile or made the generated package contradictory.

- Source fidelity: parser-excluded blocks (tables, fences, comments, rules) no
  longer get a fabricated `class`/`obligation_count`; role/responsibility tables
  keep the subject column in the statement ledger. Source review templates and
  assignment templates are generated by the CLI, and missing review files return
  JSON instead of a traceback.
- Registry/admission: changing the source set recomputes dimensions instead of
  overwriting a new SOURCED dimension with the old DERIVED one; intake rounds
  re-hash source files; OPEN conflicts can be recorded then resolved; external
  `SOURCE_CONFLICTS.json` rows fail closed.
- Compiler/plan: non-legacy plans are hardening-strict consistently before and
  after `build_onepack`; per-MUST generated gates satisfy the PRD case check;
  REFERENCE statements no longer require acceptance gates; derivation
  exclusions count as reviewed; G-RELEASE/G-STAGING only depend on gates that
  exist; semantic-owner Task fallback removes the source-assignment circularity.
- Package: task contexts use the plan's write/test paths, include the exact
  Task execution commands, and link an EVIDENCE_INDEX that now exists; package-
  local rebuilds preserve the SPEC_POINTER digest; finalize skips empty domain
  trees and reviewed domain packs; template placeholder ledgers that caused
  false P0/P1 findings were removed.
- New tests: source block fidelity, registry mode change, review/assignment
  templates, per-MUST/REFERENCE handling, package state/evidence/spec pointer.
- `references/prd-to-package-runbook.md` is the single ordered runbook for
  PRD + related docs → verified package.

The audit and remediation ledger is `docs/audits/AUDIT_v6.3.0_PRD_TO_PACKAGE.md`.

## v6.2.0 — additive execution-evidence plane

This release absorbs five control-plane mechanisms that were proven in the
TradeOS and PrivateCommerce construction packages. It is additive: new packages
carry `EXECUTION/EVIDENCE_V620.json`; legacy packages without the marker remain
read-only and are not forced to migrate.

- Append-only execution journal (`EXECUTION/JOURNAL.jsonl`) with seq, event id,
  hash chain, state `journal_head` projection, torn-tail backup/recovery, and
  automatic append after accepted `run`/`evidence --write` commands.
- Test/fixture identity history (`EXECUTION/TEST_HISTORY.json`) with Git-tracked
  paths, file/node/fixture/helper digests, Python AST append-only proof, generic
  byte-prefix guard, and a final-release identity check.
- Live runtime surface (`EXECUTION/RUNTIME_SURFACE.json`) from a project-provided
  inventory command, with OpenAPI/declared-route bidirectional comparison and
  rejection of hidden, duplicate, empty-method, unregistered and stale-identity
  routes.
- Build receipt (`EXECUTION/BUILD_RECEIPT.json`) that executes the build/type/
  lint probe and binds commit/tree/exit/artifacts/locks to the current HEAD.
- Ownership matrix (`EXECUTION/OWNERSHIP_MATRIX.json`) validating one owner Task
  and acceptance per API/PAGE/ROUTE/OBJECT/PROVIDER, with an explicit `--require`
  mode for hardened/commerce release gates.
- `onepack verify` gains a `v620_evidence` check; `build_onepack` materializes
  the contracts, schemas, scripts and runtime contract entries.
- New executable tests cover journal tamper/torn-tail/state-head, test history
  exact/append-only/untracked fixture, runtime surface hidden/duplicate/drift/
  stale identity, build receipt commit binding, and ownership errors.

These tools prove host execution and evidence identity; they do not prove
business correctness, reviewer independence, deployment or release. Static
checks remain `STATIC`/`NOT_RUN` where no real run occurred.

## v6.1.3 — deep-chain audit closure

This release closes the v6.1.2 deep audit (D01–D37). The audit looked for
chains whose individual files look correct but whose authority, admission or
digest binding does not actually close; it did not re-run the same checks.

Admission and sources:
- The current ADMITTED intake round must cover exactly the registry's PRESENT
  sources; adding/removing a source requires a new round, and a review file is
  bound to the source it is filed under.
- `mode` is derived from the PRESENT kind set and cannot be hand-relabelled.
  PRD+TECH_DESIGN requires reviewed `SOURCE_BINDINGS` in DUAL and MULTI_SOURCE;
  TD_ONLY may carry API/ADR supplements and no longer fails as a PRD-less MULTI.
- `source_registry_v6 --write` rejects malformed/unreadable indexes instead of
  dropping them, preserves source status/version/authority/supersedes/
  retention/conversion and dimensions, and does not resurrect SUPERSEDED rows.
- `SOURCE_INDEX.review.content_digest` is content-bound; `onepack` verifies
  every present source's index identity, source-file digest, review digest and
  registry membership.
- Intake reviews cannot record OPEN P0/P1 under a PASS verdict; CLOSED P0/P1
  need fix/recheck refs. Conflict winners/sources and declared conversion
  receipts are validated.

Planning, semantics and domains:
- `onepack verify` revalidates the semantic promotion ledger after build;
  compiler binds `derivation_sha256`; effective plan keeps derivation and
  semantic-owner fields; `derivation_required` must be a real boolean.
- MODEL promotions must cover the reviewed MODEL file set when MODEL is
  REQUIRED; team-audit binding facts include every consumed binding field.
- G-SPEC's digest includes plan bytes and `legal_problem` compares the fresh
  status/findings, so a stale source or plan cannot pass `gspec.py check`.
- Domain REVIEW_A/B bind `pack_content_digest`; domain coverage uses the
  effective plan rather than the mutable TASKS ledger, rejects registry entries
  for missing packs, and validates non-domain exemptions.

Quality, deployment and model:
- An impact-required quality family cannot be downgraded to CONDITIONAL with a
  self-declared false trigger; required artifacts must have a TASK_FOCUSED
  owner. N/A still needs reviewer + resolvable evidence.
- A FULLSTACK_WEB REQUIRED deployment must carry the full stage ladder;
  CONDITIONAL deployment still runs production obligations; N/A approval
  evidence must resolve and cannot be self-approved.
- MODEL coverage runs whenever MODEL applicability is REQUIRED, not only for
  commerce or an unsupported `model_required` field.
- `ux_page_gates:false` cannot neutralize a page-declared gate; UI P0 journeys
  need a browser matrix and a focused browser case; disabled MODEL providers
  need a reason.

Round, export, views and execution:
- `package_round run` requires `--write`; role timeouts are collected before
  export; a final FAIL removes the zip, `.sha256` and `.EXPORT.json`.
- Export reads both `ROUND_STATE` and the latest `ROUND_LEDGER`, refuses a newer
  FAIL, equal-round disagreement, or a final-round epoch bound to another plan.
- Team audit archives under the current `R<n>`; finalize reruns build steps when
  the plan changed; docs-refresh tracks state projections; DOCUMENT_GRAPH binds
  the current plan and pre-execution acceptance bytes.
- PASS_WITH_LIMITATIONS is a passing audit in HANDOFF/state projections.
- CONTROL_MANIFEST covers host inventory, source coverage, start handoffs,
  review calls, replay, handoff and run state.
- `tdd-suite` now enforces the RED diff guard and post-run candidate checks;
  task-first START close reads TASK DONE receipts; integration evidence uses
  the current record, not a superseded PASS; test matrix is bound to the plan.

## v6.1.2 — five-route audit closure

This release fixes the v6.1.1 audit findings in one batch.

- `verify_skill` no longer fail-opens when `expected_steps.json` is missing; every
  FAIL step, including harness FAILs, now decides the result.
- DUAL plans bind `source_bindings_sha256` to the exact pretty JSON bytes that
  `build_onepack` writes; DUAL G-SPEC no longer reports a guaranteed stale digest.
- `source_registry_v6 --write` preserves `current_round/round_refs/conflicts` and
  fails closed with `SOURCE_PRESENT_BUT_MISSING` instead of silently dropping a
  PRESENT source and its MUST statements.
- START integration gates honor the authored `integration_acceptance_id`, adopt
  the single existing integration gate for the same Task set, and never create a
  duplicate under a second naming convention.
- `semantic_planning` is derived from the reviewed `SEMANTIC_OWNERS.review`, so
  the P2 is satisfiable instead of permanently red.
- State-dependent documents are regenerated after `state/STATE.json` and
  `HANDOFF.json` exist; `START_HERE`/`PACKAGE_STATUS` no longer ship empty
  pointers, and `DOCUMENT_GRAPH` binds the written ACCEPTANCE bytes.
- `PACKAGE_INDEX.md` only links files that exist.
- A page-owned UI Task now requires a delivery handoff using the MODEL page
  route even when it omits `route_ids`.
- Round and export agree: `package_round` only exports a passing round, and
  `export_package` refuses when the current `ROUND_STATE`/latest ledger is FAIL.
- MULTI_SOURCE requires a PRESENT PRD; technical-only packages use
  TECH_DESIGN_ONLY.
- A compiled package cannot disable G-SPEC with R0 or an empty round, and a
  missing G-SPEC is a P1 once an audit gate exists.
- Task-first verify/legal/cognition gates apply to every generated,
  non-historical package; removing compiler/source markers no longer skips them.
- Team audit receipts cannot mark a P0/P1 CLOSED without `fix_ref` and
  `recheck_ref`.
- CONTROL_MANIFEST covers runtime/model/cognition/deployment/provider/state/
  handoff/round inputs; `__pycache__`/`.pyc` stay out of the archive.
- Draft review exposes `--reviewer-context` and promote rejects a context equal
  to the builder context.
- SKILL/package-model/package-contract/migration/spec-alignment commands and
  shape claims are aligned with the shipped v6 CLI.

The commerce/domain fixture is explicitly synthetic: it carries a full page,
journey, harness, domain pack and distinct review contexts, but its reviews are
fixture-authored and the browser/API cases are declarations. It proves the
control plane, not a real business delivery.

Verified 524/524 in the source tree and extracted zip; fixtures 8/8, source v6
19/19, remediation 11/11, spec strict PASS, template manifest PASS.

## v6.1.1 — commerce and domain closure

H1/H2 are closed by a permanent v6 commerce fixture, not by a one-off run. The
fixture compiles a real commerce package: one page with an eight-state contract
and PAGE gate, a P0 journey bound to focused browser cases through one shared
Playwright harness, capability and quality decisions, a reviewed
`SEMANTIC_OWNERS` ledger, and a domain pack generated from MODEL with
independent REVIEW_A/B, OWNERSHIP facts and `audit_domains --deep`. The package
verifies `WARN` with zero P0/P1, passes the deep domain gate, exports, and opens
START_00 from the extracted copy; removing the domain pack fails closed with
`DOMAIN_PACKS_REQUIRED`. A second `build_onepack --write` on the hardened
package now stays byte-identical: behavior derivation reuses the derived
`covers` on rebuild instead of clearing them, so finalize/round can rebuild a
hardened v6 plan without `PLAN_OUTPUT_DRIFT`.

Verified 524/524 in the source tree; fixtures 8/8, source v6 19/19, remediation
9/9, spec strict PASS, template manifest PASS. The two new permanent steps are
`v6-domain:build-review-deep-audit` and `v6-commerce:verify-start-export`.

## v6.1.0 — continuous remediation

`onepack verify` no longer crashes when a commerce/hardened package declares a
semantic owner ledger; the v6 SOURCE_INDEX branch builds the statement set
instead of reading the removed legacy index. `integrate_domains` and
`audit_domains` read source statements from `EXECUTION/SOURCE_INDEX`, so domain
gates no longer fail on a missing `PRD_INDEX`. Cold packages without git return
a structured `RUN_GIT_REQUIRED` error instead of a traceback.

Historical shapes are verify/status-only for every command: `run begin`,
`replay`, `close`, `archive`, `group` and `evidence` return
`LEGACY_PACKAGE_READ_ONLY`; only `start --force` preview remains. `build_onepack`
refuses `legacy:true` in the shipped CLI. G-SPEC is required by export and is
checked by verify, round and start; a missing round or non-ADMITTED round
blocks compilation. A round may not pass with WAIVED P0/P1 findings, finding
attempts are counted per round, and the ledger/state are written before the
round zip is exported.

Semantic promotions bind `draft_digest`, a real independent `review_ref` and
every promoted target digest; changing a target after promotion is drift.
`team_audit verify --resume` revalidates the audit plan, roles, scope and receipt
digests instead of trusting a stale gate. MULTI_SOURCE packages now load every
PRESENT source index into the plan ledger: API/UX/ADR MUST statements keep their
source_key/source_kind and must own a Task and case instead of disappearing.
A real REFACTOR may change implementation after GREEN; it promotes the refactored
tree to the Task candidate and keeps GREEN bound through `green_candidate`.
A COMMITTED Task behind HEAD recovers when later commits did not touch its
write/test paths. `#`-free documentation commands, the source-index block digest,
and the control manifest (COVERAGE/TEST_MATRIX/TEST_OWNERSHIP/UX_GATES/SHAPE/
PRD_DERIVATION/PLAN_MIGRATION) were aligned with the shipped CLIs.

Verified 522/522; fixtures 8/8, source v6 19/19, remediation 9/9, spec strict
PASS, template manifest PASS. The legacy execution fixtures still drive the old
coordinator through a test-process-only shim; the shipped CLI has no such
switch and the read-only negative is tested separately.

## v6.0.3 — source clean cut

`build_plan.py` now compiles only from `EXECUTION/SOURCE_INDEX`; the v5
`SOURCE_REGISTRY`/`PRD_INDEX`/`TECH_DESIGN_INDEX` fallback, the derived-index
digest branch and the old registry module are gone. `build_onepack.py` validates
the v6 registry and source-index digests only. The package-local
`LEGACY_EXECUTION_APPROVAL.json` self-signature is removed: legacy shapes remain
readable by `onepack verify/status`, and any forensic execution requires the
external `EXECUTION/AUTHORIZATION.json` grant bound to the frozen plan digest
and START scope. `audit_package.py`, `legacy_migration.py`,
`build_tech_design_index.py` and the old `source_registry.py` are removed from
the shipped tree. `run_fixtures.py` drops the 19 legacy audit negatives and
keeps the v6 helper probes plus `SOURCE_INDEX_REQUIRED`; legacy-migration steps
are replaced by a removal assertion. `--allow-warn` now gates WARN exports,
`team_audit verify --resume` reuses a gate only when plan/scope/receipt digests
still match, and `evidence tdd --phase baseline` has an end-to-end probe.
`build_plan` requires all five independently reviewed semantic drafts to be
promoted through `EXECUTION/SEMANTIC_PROMOTIONS.json`, and promoted target
digests are checked when recorded. The shipped `onepack` now treats every
historical shape as verify/status-only (`LEGACY_PACKAGE_READ_ONLY` for start,
task-begin and run admission); static legacy fixtures use a test-harness-only
monkeypatch, not a package or CLI switch. A cold exported v6 package now
opens a real START (not a --force preview). Verified 519/519; fixtures 8/8,
v6 19/19, remediation 8/8, spec strict PASS, template manifest PASS; release
zip built from this tree.

## v6.0.2 — round/admission/replay hardening

Binds the admitted intake-round document into the G-SPEC digest; makes round
PASS depend on every build/verify/audit command and the team-audit gate result;
selects the latest admitted round numerically; requires the v6 source bundle in
the round controller; moves replay state/archive writes behind `--write`, resets
START/Task/gate/evidence state on replay, and records `rewind_reset`; populates
`source_versions` from the registry. P2 flags and legacy architecture removal
remain open. Verified 516/516, fixtures 25/25, v6 19/19, remediation 8/8.

## v6.0.1 — audit remediation

Closes the P1 findings from `AUDIT_v6.0.0.md`: the round controller now runs
team-audit verify and conditional export and produces a host inventory; G-SPEC
also binds `plan_digest`; DIFF_GUARD is the default; a11y requires actor and
browser matrix and no axe on native; replay requires explicit confirmation and
archives old evidence; release rejects non-PRODUCT RC/provider probes; legacy
index builders are read-only for v6 source indexes. Adds `schema:v6` and
`remediation:v6-tests` regression probes. Verified 516/516, fixtures 25/25,
v6 19/19, remediation 7/7.

## v6.0.0 — clean-cut construction chain

v6 supersedes the v5.31/v5.32 decisions. The canonical chain is
`SOURCE_INDEX → SOURCE_REGISTRY → INTAKE_ROUNDS/REVIEWS → DRAFTS/SEMANTIC_REVIEWS
→ promote → build_plan → build_onepack → G-SPEC → package_round → onepack
verify/start/dispatch → team audit → export`. `PRD_INDEX`/`TECH_DESIGN_INDEX`
are in-memory derived views only; historical packages are read-only and are not
migrated or recompiled.

This release includes semantic drafts with independent review, G-SPEC admission,
claim leaves, evidence digest/origin with PRODUCT-only release, round ledger
with role timeout and cross-role adjudication, START packets/RUN_PROTOCOL, TDD
DIFF_GUARD/baseline, E2E/axe actor/incomplete/native/viewport checks, release
certifications and PLAN_MIGRATION replay. Verified 514/514, fixtures 25/25,
test_source_v6 18/18, spec coverage strict PASS.


## v6.0.0-dev — construction round controller (M4 batch)

`package_round.py` is the thin round controller: it calls `build_plan`,
`build_onepack`, `finalize --phase build`, `team_audit prepare` and
`onepack verify`, and writes only `EXECUTION/ROUND_LEDGER.json` and
`EXECUTION/ROUND_STATE.json`. The ledger epoch binds the plan digest, latest
intake-round digest and host inventory; round count is capped by
`construction/ROUND_POLICY.json`. Findings are recorded with stable IDs and
OPEN/CLOSED/WAIVED status; a round cannot PASS with an open finding.

M5A-0 starts the execution-hardening layer: `tdd_git_mode`, `source_round` and
`units` are accepted plan fields and project into the effective plan;
`execution_profile`/`claims_mode` are rejected control fields.

M5B-3 completes the accessibility contract: both scanners accept `--actor` and
record it; the gate rejects `A11Y_ACTOR_MISMATCH`, requires per-rule/node
`manual_reviews` for non-empty `incomplete` results, forbids axe on native or
miniapp surfaces, and binds the report viewport to the planned 390/1280 matrix
(`E2E_MATRIX_UNCOVERED`).

M5B-5 adds migration replay: `PLAN_MIGRATION` carries
`replay_required/rewind_to_start/spec_change_ref`; `onepack replay --write`
records `EXECUTION/REPLAY.json`, and `legal_gate` blocks missing, stale or
wrong-rewind replay.

M5B-4 adds release certifications: when `certifications_required` is true,
`RELEASE.json.certifications` must cover provider, environment, config,
API version, expiry and commit. Missing, expired or commit-mismatched
certifications block the release; projects that do not declare the flag are
unchanged.

M5B-1 adds TDD DIFF_GUARD: when the effective plan or Task declares
`tdd_git_mode=DIFF_GUARD`, RED may only change declared test paths
(`TDD_RED_SOURCE_BEFORE_TEST`), GREEN must change an in-scope implementation
path (`TDD_GREEN_NO_SOURCE_CHANGE`/`TDD_GREEN_OUT_OF_SCOPE`), and REFACTOR is
limited to effective write paths. RED stores baseline/red candidate/red post
manifests. `--phase baseline` records existing correct behavior with passing
tests and test-only changes; execution and evidence gates accept a baseline
record instead of RED/GREEN. PHASE_CHAIN remains optional.

M5A-2 adds `onepack status --claims`: acceptance gates become unique leaves
with owner/bound/stale state; generated gates are bound by
statement/source/behavior/covers without requiring `derivation_ids`, and a
leaf cannot reuse another leaf's evidence. No second claims ledger is written.

M5A-3 adds evidence provenance: `host_evidence.capture` records the current
`plan_digest`, `spec_digest` and a context-derived `evidence_origin`;
`evidence_check` rejects stale digests and invalid origins, and
`evidence.schema.json` carries the optional fields. Release stage evidence must
now declare `evidence_origin=PRODUCT`; a FIXTURE record blocks the release.

M5A-1 adds `gspec.py`: it binds the admitted intake round, source registry,
all PRESENT source indexes, intake reviews, reviewed derivation and source
bindings into `EXECUTION/GATES/SPEC.json`. `legal_gate` refuses
`GSPEC_MISSING`/`GSPEC_STALE`/`GSPEC_BYPASS` and surfaces round/source/review
failures; packages with no source round report SKIP.
Round policy now enforces `max_role_wait_seconds`: `team_audit.py wait` and
`package_round` report `ROLE_TIMEOUT` when audit roles have not written receipts
inside the window.

Task runs now carry an `epoch` and ordered `attempts[]`. An abort marks the open
attempt ABORTED; a following begin keeps the same epoch and appends a new attempt.
Reopen appends an attempt and increments `review_round`. `max_attempts` (Task) or
`max_task_attempts` (plan budget) caps attempts, defaulting to three.

Team audit now keeps `finding_id`, `status`, `fix_ref`, `recheck_ref` and
`reviewer_context`; only OPEN findings count, P0/P1 cannot be WAIVED, and each
verify archives the gate under `EXECUTION/AUDIT_ROUNDS/<round>.json`.
A CONFIRMED/REFUTED split across roles becomes a `conflict_id`; it blocks until
an independent `adjudicator` records a decision in
`EXECUTION/AUDIT_ADJUDICATIONS.json` (`team_audit.py adjudicate`). Open release
blockers now fail the audit instead of only setting `release_blocked`.
`prepare --delta` marks only roles whose scope digest changed; verify remains
full-scope, so an unchanged receipt is reused only while its scope digest is
current and every changed role must re-issue.
`onepack status --next` exposes `state/STATE.json.next_legal_action` instead of
creating a second next-state. `package_round.py` travels in `RUNTIME_FILES`, the
package `scripts/`/`checks/` copies and the control manifest.

The exported zip is now tested as a cold package: extract it, run
`scripts/onepack.py start START_00 --force`, and require the packet-era runtime
plus `round-ledger.schema.json` to resolve locally. A valid authorization and
cognition receipt also exercise `dispatch --write` end to end, producing
`state/packets/<start>.json` and `RUN_PROTOCOL.md`. Verified: verify_skill
514/514, fixtures 25/25, test_source_v6 15/15, build_plan self-test PASS.

## v5.30.0 — behavior-level TDD

Each reviewed `DER-*` obligation now becomes one Task behavior (`BEH-*`), and
one behavior gets one gate, one test node and one RED/GREEN/REFACTOR cycle.
Plan hardening derives `behaviors`/`behavior_matrix` and binds every behavior to
its acceptance cases; two behaviors sharing a gate or a test node are rejected
unless a reviewed shared test is recorded. `evidence tdd --behavior` captures the
cycle per behavior, with behavior-scoped state, JUnit and logs; a gate with one
behavior auto-binds, a gate with several requires `--behavior`. Task capsules
render the behavior table. `execution_gate` enforces one record per behavior,
node match, assertion floor including declared negatives, and shared-review
exceptions. Packages without `PRD_DERIVATION` keep per-case TDD. Regression adds
`tdd:behaviors` (positive generation, single-behavior compatibility, shared
gate/node, ambiguous and missing records). Verified: verify_skill 507/507,
fixtures 25/25, spec strict PASS.

## v5.29.0 — PRD derivation contract (prose to behaviors)

The package now separates extraction from interpretation. `PRD_INDEX` stays the
literal sections/blocks/statements ledger; `PRD_DERIVATION` turns narrative PRD
into reviewed, testable obligations (`DER-*`) with source statement/locator,
class/type, actor/object/trigger/outcome, given/when/then, negative cases,
readback/oracle, MODEL refs, Task/acceptance bindings, rationale, confidence,
exclusions, questions and conflicts. A draft generator is provided, but only a
reviewed contract (status REVIEWED/APPROVED, independent reviewer) compiles.
`build_plan` requires coverage of every MUST/SHOULD and every otherwise
UNCLASSIFIED statement, rejects missing operational fields and unresolved
blocking questions, and carries `derivation_ids` into coverage and gates.
`build_onepack` emits `EXECUTION/PRD_DERIVATION.json`,
`CURRENT_SPEC/PRD_DERIVATION.md`, and derivation nodes/edges in
`DOCUMENT_GRAPH.json`. `onepack verify` adds `prd_derivation`; the regression
`derivation:coherence` proves the positive contract and four negative mutations
(removed obligation, draft status, missing readback, blocking question), plus a
narrative-PRD draft. Commerce plans default to required; generic plans opt in
with `derivation_required: true`.

## v5.28.0 — package document graph and PRD traceability

The one-pack now carries a real document layer instead of a status blurb:
`CURRENT_SPEC/PRD_INDEX.md` traces every indexed PRD clause to its source
locator, Task, cases and acceptance gates; `PACKAGE_INDEX.md` is the ordered
reading path (PRD source → index → plan → START/Task → acceptance → evidence →
handoff) with current pointers; `DOCUMENT_GRAPH.json` records document, START,
Task, gate and statement nodes with source/assignment/acceptance/evidence
edges. Task contexts add the source clause text and package-relative locator;
START contexts link member Tasks and format the integration gate instead of
dumping raw JSON. `onepack verify` checks graph endpoints, source line ranges,
Task/gate bindings, human indexes and entry pointers (`DOC_*` findings).
External PRD/TECH_DESIGN sources are snapshotted under `CURRENT_SPEC/source/`
and locators are rewritten to package-relative paths. The package status file
and `STARTS.md` are generated at build, and `AGENTS.md` points at real files.

## v5.27.0 — five-role audit remediation

Closes the v5.26.9 independent-audit findings. Business oracles now keep the
negation across documented verb families (`must not be set/updated to`, `must
not equal/return/become`, `must never be`, `must not be one of`), read natural
`shows/displays ... as` and `returns ... with status` sentences, reject
`db_snapshot` bare-string assertions and any reported FAIL (including
undeclared duplicates), bind fieldless/localized assertions through explicit
expected values, and require `db_snapshot` at evidence-run time when a gate
declares `db_assertions`. Chinese verb-first forms and `必须`/`状态必须为` now
parse without the field/over-block defects; dotted identities no longer fall
back to an unrelated sole leaf.

Accessibility evidence is bound to the exact package file: local pages must
resolve inside the package root, routes compare whole segments, executed
adapters must resolve to the declared adapter file, the engine must be the
packaged `vendor/axe-core/axe.min.js` (an alternate engine needs an explicit
`axe_engine_sha256`), and declared generic state selectors/probes always fail.
Violations are judged against the engine's own rule-impact table; self-declared
`status`/`resolved` and lowered `impact` no longer close a critical finding.
`evidence run` validates captured artifacts before recording PASS or updating
Acceptance, and PAGE-gate viewport mappings cannot override the page contract.

Lifecycle: PASS acceptance gates must resolve to a PASS evidence record with
the same case and required artifacts; generated `CLOSED_DONE` STARTs without a
close gate are P1; `build_plan` writes the `db_snapshot` requirement into the
plan so ACCEPTANCE and plan cannot drift; task-first `chain advance/recover`
write full run evidence or refuse; `CHAIN.json` binds the approved chain id and
plan digest; `check_results` distinguishes PASS/FAIL/WARN/SKIPPED and includes
membership; runtime START/TASK ledgers are checked against the plan.

Ledger/tests: `verify_spec_coverage --strict` recomputes the spec digest,
requires unique complete group ids, pinned counts, a real step for every FULL
basis, and an owner/approval_ref for N/A. The quality-matrix probe now exercises
runtime metadata and invalid Q/V ids, M045 has a regression step, contract
negatives assert severity and a clean baseline, and all 25 fixtures assert
their own mutation (including three previously base-hit cases).

## v5.26.9 — team-audit SF-01…SF-10 remediation

DB assertions declared on an acceptance gate are now projected into the
`db_snapshot` artifact contract and compared item by item; the gate also
requires the snapshot when assertions are declared. Task-first close receipts
recompute their canonical content digest, so changing receipt content while
keeping the pointer digest and file hash is rejected. Accessibility reports are
bound to the frozen candidate (adapters auto-detect the active TASK_RUN or take
`--candidate`), local pages match their full relative path, and labeled
viewports resolve through `viewport_px` to one browser pixel size. The negative
fixture runner now asserts exact `(code, severity, path)`, and six public-path
fixtures cover postconditions, DB assertions, accessibility paths, close-time
VIEWS, evidence history and close receipts. The historical spec-coverage snapshot is no longer used as a current debt list; `references/spec-coverage-current.json` records 17 CORE (15 FULL / 2 PARTIAL), 42 OPTIONAL and 1 N/A. FULL cites its check/regression basis, PARTIAL cites the next check or runtime boundary, and OPTIONAL is owned by the project/host. The a11y wrapper spawn check is documented as a static
boundary, and `hardening:false` promotion semantics are explicit. Packages that use labeled viewports (`mobile`/`desktop`) must add `page.viewport_px`; pixel viewports are unchanged.

## v5.26.8 — v5.26.7 team audit remediation

The postcondition reader now covers the documented verb families (`reads`,
`returns`, `shows`, `displays`, `become`, `be set/updated to`, `one of A|B`,
Chinese 读到/返回/显示/为/是), keeps quoted multi-word values and typed literals
(numbers, booleans, zero), checks several assertions in one sentence, and reads
the artifact's own postcondition when `expected` is absent. Explicit expected
fields supplement rather than suppress it; contradictory values fail. Lowercase
narrative without a matching readback field remains prose. The `readback` and
`db_snapshot` artifact kinds now honour the same comparison. Permission
matrices preserve empty grant cells, role names that contain behavior words,
note columns and single-subject tables. Two model journeys can no longer infer
the same registry entry, and a model journey with a business result must be
registered or explicitly bound. The accessibility gate now executes the adapter
by argv (a wrapper that only receives its path fails), matches local pages by
their full relative path, binds non-default states to the declared
selector/probe (generic `body`/`true` fails), requires provenance for declared
and equivalent adapters, checks engine version consistency, and rejects
false-like `applicable` strings. Evidence reruns keep every prior record in
`history`, close receipts recompute their content digest, explicitly authored
gate artifacts survive family dispatch, and handoff sync regenerates
VIEWS/STARTS/START_HERE (chain id and status included). Vendor self-copy and
optional a11y builder checks are fixed; manifest unlisted checks skip
node_modules/.venv.

## v5.26.7 — v5.26.6 independent audit remediation

Comparable postconditions (`must be STORED`, `reads PAID`, 状态必须是) are now
machine-checked against the observed readback; explicit expected fields still
win when the readback has several fields. A model journey registered under a
different id is bound through `journey_na` (explicit id or the single unmatched
pair), and a P0 registered journey with no model counterpart fails closed.
Permission matrices whose action column is named 操作/权限/功能 keep every
subject's grant. The accessibility contract (URL, state, tags, engine, adapter,
viewport) is projected into EXECUTION/ACCEPTANCE for Task and PAGE gates; the
packaged adapter must actually appear in the gate command, non-default states
must be observed through a visible selector or state probe, and native results
carry adapter and engine path/sha256 provenance. Every host run copies its
declared artifacts into `evidence/runs/<invocation>/`, so a later regression
cannot overwrite a closed START's originals. Chain id/status and the run phase
are synchronised into HANDOFF/RUN_STATE/VIEWS, and `build-views` tracks
EVIDENCE_INDEX/CHAIN/HANDOFF so default resume matches a direct rebuild. A
reviewed NOT_APPLICABLE model packages with or without an optional derived
index. CONTROL_MANIFEST.sha256/EXPORT.json are no longer reported as stray
files. Skill self-test 500/500; negative fixtures 19/19.

## v5.26.6 — native accessibility evidence

Automatic accessibility scans are dispatched by the case that renders the page:
`quality_selection.case_ids` binds the artifact, derivation fills only unbound
families, and task-level family artifacts reach `TASK_FOCUSED` gates only.
Deleting the sole owning case fails plan verification. The package ships a
pinned axe-core 4.10.3 (`vendor/axe-core` with SHA256SUMS/VERSION/LICENSE) and
Python/Node Playwright adapters that enter the requested page state, run
`axe.run` with the WCAG tags, and save the engine's complete native result with
URL, viewport, state, tags, engine version/SHA and case. The execution gate
reads that result and binds it to this run window, case, page, state, viewport,
rule scope and engine; summaries without `testEngine`, arrays, conflicting
statuses, `applicable:false`, wrong page/state/scope, stale copies and
unapproved engine versions are rejected in both TDD modes. Lower-impact
violations and `incomplete` items stay in the original result and appear in the
VIEWS/START_HERE a11y summary. `keyboard_trace` needs a passing focus
sequence and the gate's `keyboard_return`. Equivalent engines require a
declared scope; missing environments leave the scan unverified. `a11y_scan.py`
is an optional runtime module, so older packages remain compatible.

## v5.26.5 — v5.26.4 independent recheck remediation

Closes the remaining bypasses in the 2026-12-07 independent recheck. Table
headers now reach every data row, permission matrices keep the action and each
subject's grant, and block/statement ids depend on section, occurrence and text
rather than line position, so moving text by a blank line preserves existing
assignments (`block_parser` 1.3). A P0 journey needs a structured, readable
outcome even when it is the only journey in its stage; a documented
`NOT_APPLICABLE` model compiles mapping-only Tasks without inventing a domain
transaction. Expected `readback`/`postcondition` strings describe the query and
are not required response fields; JSON comparison is type- and value-exact for
nested booleans and 64-bit integers; concurrency accepts any genuinely
overlapping pair while rejecting sequential-only traces. RC reads native
Playwright JSON reports (`suites/specs/tests/results`, annotations, retries,
skips, first-run facts). Team audit treats every MODEL transaction, including
its failure branches, as a domain fact. A PASS regression run registers itself
on the closing START, the close gate reads that link, and START_HERE is
regenerated as a view of `state/STATE.json` and the execution ledgers;
build-views prefers that same state source, a changed blocker ledger
invalidates a resumed view step, update-status tolerates a package without
contracts and binds authorization to the plan digest, and generated export
scripts compare checker digests with the `sha256:` prefix.

## v5.26.4 — second-round audit hardening

Closes the bypasses found by the independent cross-audit: resume re-checks step
definitions, output fingerprints and plan digests, and never resumes no-output
check steps; cross-START regression reads the plan scope, rejects plan-only or
unknown prior STARTs, requires candidate/case/exit-code facts and real reuse
authority; table rows are parsed by cell and review exclusions retain owner,
decision and original obligations; existing gates receive case `expected`, and
all business fields project under TDD OFF; readback artifacts and prose zero/one
checks compare named counts with strict types; concurrency/recovery arrays and
failing status payloads are rejected; RC reads every matching native row, nested
cases, JUnit suite properties and skipped attributes; team-audit scope covers
the whole acceptance gate; generated/template/reference docs point to
`team-audit-prepare`; empty/corrupt plans are P0 and empty native acceptance is
reported as empty rather than missing.

## v5.26.3 — v5.26.2 full-chain audit remediation

One source block now derives independently classified, assigned and verified
obligations; authored stage oracles and structured page/E2E expectations survive
compilation and packaging. Evidence judgment compares observed values with the
obligation's expected value, so a specified zero is a result and an opposite
observation is rejected. Concurrency and recovery reports must expose native
attempts/events; RC matrices are reconciled against the runner's own first-run
facts. Team-audit scopes include business assertion fields. Resume re-checks
declared outputs. Cross-START regression scope needs current evidence or a
reviewed reuse basis. Foreign plans and native acceptance matrices are reported
as adapter boundaries instead of current-field failures or "not found".

## v5.26.2 — Independently acceptable STARTs

Planning follows the user result through its owned pages, focused verification and
stage integration. An upstream service can defer a client only with independently
source-bound service acceptance. Greenfield plans that postpone the first usable
journey behind multiple service stages need a source decision for separate client
delivery. Existing-service extensions retain a separate client stage.

## v5.26.1 — START and Task outcome ownership

The plan compiler, verifier and team pre-audit trace concentrated frontend work
to its modeled result transaction, business object, observable state and focused
case. Cross-stage delivery requires a named, dependent surface Task. The gate
permits shared components and repeated tests of the same result. Task counts
carry no quota. The planning and audit prompts now ask what each stage can
demonstrate before it closes.

## v5.26.0: full-chain audit remediation

This release implements the code-fixable findings of `AUDIT_v5.25.21/FULL_CHAIN_AUDIT.md`. It does not claim a local checker can prove host execution; that boundary is now labelled explicitly.

- **Trust boundary**: Task DONE rows/receipts carry `trust_basis=LOCAL_HOST_SESSION_TRACEABLE_NOT_TAMPER_PROOF`; local records are traceable, not tamper-proof. Release host trust remains opt-in via Ed25519.
- **Task-first entry/exit**: `task-begin` and START close now enforce `legal_gate` (team audit, current START, dependencies) and `cognition_gate` for compiled/strict packages; parallel group admission uses `group-open` instead. `task-reopen` refuses a closed START or completed chain.
- **Reviewer binding**: `--checkout` is validated against the frozen candidate content (worktree rows), not the baseline HEAD; `reviewer_tree` is always the frozen candidate digest, persisted into review records; `task-review` verifies the live worktree is still the frozen candidate before and after a host review. `review_check` requires `reviewer_tree` on Task A/B records.
- **Commit identity**: `task-commit` re-binds `build_inputs`, `runtime` and `runtime_actual` to the frozen candidate, not only the Git diff.
- **START closure**: `chain recover`/advance validate the close gate file hash, receipt digest, `start_id` and `gate_result`; `REUSE_VALID_TASK_REVIEWS` refs must resolve to stored review receipts (including nested IDs).
- **Release**: GO requires Task `DONE` only; deployment `REQUIRED` must declare required stages and release-grade declared stages must be required; RC receipt must resolve to a package file/evidence record (no inline object) and carry a P0 journey×browser matrix with a resolvable native report file; stage evidence must be structured JSON with artifact digest, run id and observed postcondition; `PRODUCTION_SMOKE` is post-GO, not a GO precondition; enabled core Providers must be `LIVE_VERIFIED`; `release_contract` is consumed; START close receipts are content-checked; supply chain digests are required when declared.
- **Deployment**: `NOT_APPLICABLE` is rejected when UI Tasks, journeys, production obligations, core Providers, or `shape=UNKNOWN` exist without an approved exception; production obligations are checked independently of deployment applicability and must bind to a generated production gate/Task.
- **Journeys**: only executing E2E modes and required stages count; `NOT_APPLICABLE`/deferred-only references no longer make a journey executable.
- **UI/E2E**: UI impact derives from `page_ids` as well as surfaces/routes; UI techniques require `browser_project` (P1); the harness must cover every case browser; PAGE gates carry `browsers/viewports/locators/expected_visible_state/axe_scope/keyboard_sequence/touch_target_px/visual_baseline`; the PAGE oracle must reference the expected state and a locator, and the viewport/browser matrices must cover the page.
- **TDD**: `assertion_count` is mandatory for per-case records; formal acceptance evidence is bound to the matrix `test.node` and test file for ENFORCE/EXPLICIT tasks; PAGE aggregate gates are excluded from TDD case derivation.
- **Compiler**: migration signatures cover the full authored acceptance fields and deployment/release/provider/runtime/journey/harness contracts; legacy signatures remain byte-compatible; statement text is no longer truncated (full text + sha, truncation rejected); MODEL journeys/pages/objects are reconciled to the plan (or explicit `journey_na`/`page_na`), and MODEL providers referenced by tasks must be contracted; deleting `effective-plan.json` while audit/execution evidence exists is rejected.
- **Quality**: N/A evidence must resolve to a package file/evidence record/audit receipt; N/A reviewed by the builder is rejected; required families are re-checked for page-owned Tasks.
- **Audit**: `team_audit prepare` runs the full deterministic `onepack verify --pre-audit` (all plan/contract checks except team-audit, cognition and execution-state gates); CONFIRMED machine P0/P1 now fails the audit; dispositions are keyed by `(code, where)`; Task facts include slice/impact/E2E/UX/form/recovery/test-plan fields; `e2e_harness` is an E2E_RELEASE fact.
- **Host evidence**: nested package roots are handled by stripping `git rev-parse --show-prefix`; repo files outside the package no longer count as worktree dirt.
- **Coverage ledger**: `references/spec-coverage.json` and `spec-coverage-audit.md` are marked HISTORICAL SNAPSHOT, not current proof.
- **Tests**: 441/441 PASS on the full suite; lint PASS (historical warnings only).

## v5.25.21: team audit consumes deterministic plan findings

- **Machine findings**: `team_audit.py prepare` runs the deterministic plan checks (E2E harness/journey, deployment stages, quality decisions) and records every P0/P1 in `AUDIT_PLAN.json.machine_findings` and every role packet.
- **Dispositions**: each machine finding must be dispositioned by a receipt as `CONFIRMED` or `REFUTED` with a reason. An undispositioned finding is `AUDIT_MACHINE_FINDING_UNDISPOSITIONED` and fails the audit. Confirmed P0/P1 still fail normally.
- **Harness fact**: `e2e_harness` is a leaf fact owned by `E2E_RELEASE`; the role packet now explicitly asks for the shared harness, journey executability and Staging/RC P0 coverage, and RC receipt/matrix binding.
- **Regression**: the fixture helper refutes machine findings only because fixtures intentionally omit fields; a negative fixture removes `e2e_harness`, prepares, writes receipts without dispositions, and must fail until one is recorded.
- **Test**: `team-audit:machine-finding`; 441/441 PASS.
- **Scope**: the audit still does not replace the deterministic verifier or execution gates; it can no longer silently ignore plan findings the verifier already made.

## v5.25.20: release assurance chain

- **RC receipt**: a GO `rc_receipt` must resolve to a package file or an `EXECUTION/EVIDENCE_INDEX.json` record; a dangling string is rejected. When `RC_INDEPENDENT` is required, the receipt must carry `fresh_replay: true`, `seed_namespace`, `environment_id`, and a `journey_cases` matrix over every P0 journey×browser: `status/first_run_status=PASS`, `retries/skipped/flaky=0`, `negative_assertions=true`, 64-hex `native_report_sha256` (`RC_JOURNEY_MATRIX_INCOMPLETE`, `RC_CASE_NOT_NATIVE_FIRST_RUN_PASS`, `RC_CASE_UNKNOWN_JOURNEY_BROWSER`).
- **Same artifact**: the RC receipt artifact digest must equal the release artifact; a release `plan_digest` must equal the effective plan.
- **Supply chain**: every `deployment_contract.artifact.required_digests` key must appear in release `supply_chain`/`artifact_digests` as a real digest.
- **START closure**: compiled packages require every `CLOSED_DONE` START row to carry a `close_gate` whose file, `file_sha256` and `receipt_digest` still match (`START_CLOSE_RECEIPT_MISSING`, `START_CLOSE_RECEIPT_TAMPERED`).
- **Host trust**: `release.host_trust.required` verifies an Ed25519 proof over the canonical release identity using `public_key_env`; missing key, bad signature and key-id mismatch fail closed (`RELEASE_HOST_TRUST_*`). Legacy contracts without the flag are unchanged.
- **Tests**: `release:rc-matrix`, `release:supply-chain`, `release:start-close-receipt`, `release:host-trust`; 440/440 PASS.
- **Boundary**: this verifies recorded release evidence and, when required, a host-held public key; it does not deploy, run the browser matrix, or hold the signing secret.

## v5.25.19: shared E2E harness and journey execution coverage

- **Shared browser harness**: when a Task carries a browser `REQUIRED_FOCUSED` case or `STAGING_FULL` declares `browser_projects`, the plan must declare `e2e_harness` with a real harness Task, runner command, package-local `config_path` naming a browser runner, fixture namespace and browser matrix. `NOT_APPLICABLE` cannot coexist with browser cases.
- **Findings**: `E2E_HARNESS_MISSING`, `E2E_HARNESS_NA_BROWSER`, `E2E_HARNESS_NA_REASON`, `E2E_HARNESS_TASK_UNKNOWN`, `E2E_HARNESS_TASK_TEST`, `E2E_HARNESS_RUNNER_MISSING`, `E2E_HARNESS_RUNNER_INVALID`, `E2E_HARNESS_CONFIG_MISSING`, `E2E_HARNESS_CONFIG_ESCAPE`, `E2E_HARNESS_CONFIG_FILE`, `E2E_HARNESS_NAMESPACE_MISSING`, `E2E_HARNESS_BROWSERS_MISSING`, `E2E_HARNESS_CLEANUP`, `E2E_HARNESS_APPLICABILITY`.
- **Journey executability**: every `journey_registry` entry must appear in a Task `e2e_binding.journey_ids` or a deployment stage `journey_ids`/`critical_journey_ids`, else `JOURNEY_NOT_EXECUTABLE` (P1).
- **P0 release coverage**: required `STAGING_FULL.journey_ids` and `RC_INDEPENDENT.critical_journey_ids` must cover every P0 journey; a smaller subset is `STAGING_P0_JOURNEY_UNCOVERED` / `RC_P0_JOURNEY_UNCOVERED` unless a per-journey `journey_exceptions` entry has reason, reviewer and evidence.
- **Plumbing**: `build_plan` passes `e2e_harness`; `build_onepack` writes it into the effective plan (legacy byte shape unchanged); `onepack` rejects plan/effective drift.
- **Tests**: `e2e:harness-missing-negative`, `e2e:harness-config-negative`, `e2e:harness-na-negative`, `e2e:journey-executable-negative`, `e2e:p0-journey-stage-coverage`; 436/436 PASS.
- **Boundary**: this binds the harness/host contract and P0 coverage declaration; it does not prove the browser actually ran.

## v5.25.18: reviewer checkout/tree binding

- **`task-review --checkout <path>`**: an independent checkout must be a different directory, must be a Git worktree, and its `HEAD^{tree}` must equal the frozen Task candidate tree; otherwise `REVIEW_CHECKOUT_MISSING`, `REVIEW_CHECKOUT_NOT_INDEPENDENT`, `REVIEW_CHECKOUT_INVALID`, or `REVIEW_CHECKOUT_TREE_MISMATCH`.
- **Receipts**: reviews store `reviewer_checkout`, `reviewer_head`, `reviewer_tree`; `review_check` rejects a receipt whose tree differs from the Task candidate.
- **Test**: `review:checkout-tree`; 431/431 PASS.
- **Boundary**: this binds the checkout content, not a cryptographic reviewer identity; host trust remains external.

## v5.25.17: evidence producer contract for axe and E2E

- **axe provenance**: strict `axe_report` now requires `tool` containing `axe`, a scanned `url`/`page`, a `viewport`, a `ruleset`, and a `violations` list. A self-declared `{"status":"PASS","violations":[]}` alone is rejected.
- **E2E command binding**: a UI/browser case must declare `test_path` and its `command` must execute that path; `command: "true"` or a case without a test file is invalid.
- **Tests**: `tdd:axe-provenance`, `quality:e2e-command-binding`; 430/430 PASS.
- **Boundary**: this is a producer contract, not proof that axe-core ran; external runner provenance remains open.

## v5.25.16: parallel TDD end-to-end

- **Full TDD parallel fixture**: two workers in separate worktrees run `tdd-suite` RED → write implementation → GREEN, assert per-case assertion floors, run formal evidence, A/B review, precommit and export; the coordinator imports both bundles, integrates, closes both Tasks, and passes `group-verify` / `group-close` under `ENFORCE`.
- **Test**: `parallel:tdd-lifecycle`; 428/428 PASS.
- **Open**: evidence producer binding (axe/E2E/deploy), reviewer checkout/tree identity, real package MODEL upgrades.

## v5.25.15: per-Task test and quality obligations

- **Test obligation**: every Task must have `test_paths`, or a reviewed `test_obligation` N/A with `decision=N/A`, `reason`, `reviewer` and `evidence`. Missing both is `TASK_TEST_OBLIGATION_MISSING` (P1). This is applicability-based, not blanket: docs-only Tasks can record an evidenced N/A.
- **Quality obligation**: every REQUIRED technique for a Task (API/DB/E2E/A11Y/KEYBOARD/LAYOUT/SECURITY/…) must have a `quality_selection` decision; missing is `TASK_QUALITY_DECISION_MISSING` (P1). N/A already requires reviewer/evidence.
- **SYSTEM tasks**: generated system gates receive explicit REQUIRED quality decisions for their required techniques instead of an empty list.
- **Tests**: `task:test-obligation`, `quality:required-decision-missing`; 427/427 PASS.
- **Still open**: full two-worker parallel TDD RED/GREEN e2e; evidence producer binding; real axe/E2E receipts.

## v5.25.14: parallel TDD import gate

- **`group-open`** copies `EXECUTION/TEST_MATRIX.json` into each worker worktree.
- **`group-import`** now rejects a worker under ENFORCE/EXPLICIT unless every declared `tdd_case` has a PASS TDD record on the frozen candidate, with `assertion_count >= min_assertions` and a GREEN JUnit path: `PARALLEL_TDD_MISSING`, `PARALLEL_TDD_ASSERTION_FLOOR`, `PARALLEL_TDD_JUNIT_MISSING`.
- **Tests**: `parallel:tdd-gate`; 425/425 PASS.
- **Still open**: a full two-worker parallel fixture that runs `tdd-suite` RED/GREEN for every case and completes import/integrate/verify/close; this gate is the first half.

## v5.25.13: per-case assertion strength

- **Per-case assertion count**: `host_evidence.node_assertion_count()` parses the declared Python test function (AST) or JS/TS test block and counts assertions inside that node, not the whole file. `evidence tdd` and `tdd-suite` require the case's `min_assertions`; records carry `assertion_count` and the gate rejects a short count.
- **Zero-assert**: a test file with no assertions can no longer satisfy the floor because the count is per declared node.
- **Tests**: `tdd:assertion-per-case`; 424/424 PASS.
- **Concurrent TDD**: TASK_PARALLEL group lifecycle is implemented and tested, but parallel workers with per-case ENFORCE TDD are not yet covered; this remains open.

## v5.25.12: task-first chain and hard gates

- **Task-first chain**: `chain advance` / `resume` / `recover` now handle `task_first:true` from `EXECUTION/STARTS.json` and `EXECUTION/CHAIN.json`; they no longer require `state/RUN.json`. New tests: `chain:task-first-advance`, `chain:task-first-recover`.
- **PAGE gates**: `ux_page_gates:false` no longer disables PAGE gates with a free-text reason; an approved `ux_page_gates_exception` with reviewer/reason/evidence is required, otherwise the gate is still enforced.
- **Quality N/A**: a REQUIRED technique marked NOT_APPLICABLE now needs `reason` + `reviewer` + `evidence`; a bare reason is rejected.
- **Deployment N/A**: `FULLSTACK_WEB` cannot declare deployment N/A without `na_approval` reviewer/reason/evidence.
- **Release GO**: `release_check` now requires `EXECUTION/STARTS.json` and `EXECUTION/TASKS.json` with every START `CLOSED_DONE` and every Task `DONE`/`COMMITTED` before a GO record is accepted.
- **Tests**: 423/423 PASS.
- **Still open**: package boundary/executable test producers, real-package MODEL upgrades, evidence producer binding, reviewer checkout/tree identity, skill invocation receipts.

## v5.25.11: withdraw unsafe in-place TDD migration

- **`onepack tdd-migrate` removed.** The v5.25.10 audit confirmed it changed raw/effective/TASKS/MANIFEST digests without resetting bound approvals, so it added `PLAN_MIGRATION_REQUIRED`, 60 `TASK_PLAN_FIELD_DRIFT`, stale source hashes and manifest drift. There is no safe metadata-only migration.
- **Definite path for old packages**: upgrade MODEL to the current schema, then `build_plan --write` → `build_onepack --write` → re-run team audit/authorization. In-place TDD migration is not supported.
- **Tests**: 421/421 PASS.
- **Still open (P0, not fixed)**: Task-first `advance/resume/recover`, PAGE/quality/deployment self-declared N/A, Release GO global closure, real package MODEL upgrades, executable test/axe/E2E producers.

## v5.25.10: TDD migration for existing packages

- **`onepack tdd-migrate`**: derives per-case TDD ledgers for an existing compiled package from its ACCEPTANCE gates and Task test paths, without recompiling MODEL/PRD. It writes `tdd_case_policy`, `tdd_cases`, `test_matrix`, `EXECUTION/TEST_MATRIX.json` and aligned effective-plan/TASKS rows.
- **All task types**: derivation covers every authored acceptance gate, not only UX/UI; UI page gates remain separate. Example: frame-desk-v2 copy, 61 Tasks → 236 TDD cases; mini package UI task 23 cases and API task 4 cases.
- **Scope**: default `DERIVED_V1` (shadow metadata) because old packages have no exact nodes; `--tdd-policy ENFORCE` is available when nodes are supplied. Migration does not bypass `onepack verify`; old MODEL P1 still blocks execution until the package MODEL is upgraded.
- **Tests**: `tdd:migrate-legacy`; 422/422 PASS.
- **Reference alignment**: the R36/Hudain/AICF crosswalk is the design reference; their per-Task RED/GREEN/E2E model is what this migration restores for old packages.

## v5.25.9: generated-package chain fixes

Fixes from the v5.25.8 generated-package audit:

- **PAGE gate id**: no more `PAGE-P-P-*`; `P-BOOK` maps to `PAGE-P-BOOK`, and `PAGE-` ids pass through (`generator:page-gate-id`).
- **PAGE/E2E collision**: PAGE gates are excluded from the E2E case-id requirement, so default ENFORCE UI packages verify instead of `TASK_E2E_BINDING_INVALID`.
- **M gates**: `_M_GATE` accepts `A-T1-M-<hash8>` and `A-T-...-M<n>` (`generator:m-gate-id`).
- **Refactor JUnit**: REFACTOR persists to `*-refactor-junit.xml`; it no longer overwrites the GREEN copy.
- **Harden idempotency**: integration test paths are bound before test-path gates; acceptance/matrix/ids are sorted. `build_onepack --write` then `--check` passes (`tdd:rebuild-idempotent`).
- **Python permissions**: permission gates use `tests/permissions/<task>_test.py` + pytest when the Task has Python tests (`generator:permission-language`).
- **Local-only deployment**: LOCAL_FRESH-only contracts no longer require production RC/smoke/release fields; local command is required.
- **E2E reality**: case `test_path` must exist; a `browser_project` case must reference a test/sibling module containing a browser runner (`TASK_E2E_TEST_MISSING`, `TASK_E2E_BROWSER_TEST`).
- **Integration ownership**: authored START integration test paths are bound to the lead Task before gates, without creating a fake standalone gate.
- **Passthrough**: `tdd_merge_m_gates` is accepted from mapping.
- **Tests**: 421/421 PASS.

Still open from the audit: placeholder UX field values, synthetic axe/E2E artifacts, skill-adoption without invocation receipts, fake release/deployment JSON, real-package MODEL gaps.

## v5.25.8: full-chain audit remediation

The v5.25.7 full-chain audit found release-blocking gaps. Fixed:

- **Zero-assertion TDD**: `evidence tdd-suite` now rejects a suite whose test files contain fewer assertions than declared cases (`TDD_ASSERTION_FLOOR`). A fake RED/GREEN with empty tests can no longer reach precommit/close (`tdd:zero-assert-suite`).
- **Policy downgrade**: effective-plan/TASKS `tdd_case_policy` must equal the approved raw plan; a computed `content_digest` no longer hides ENFORCE→DERIVED (`tdd:policy-downgrade`).
- **Rebuild idempotency**: `_case_techniques()` no longer re-infers techniques from already-derived `quality_selection.case_ids`; `build_onepack --write` followed by `--check` passes (`tdd:rebuild-idempotent`).
- **Old compiler rebuild**: plans without the `tdd_default_since` marker stay OFF and no longer fail `PLAN_OUTPUT_DRIFT`; v5.24.1 package rebuild passes without promotion.
- **Source index**: old compilers without `source_index_digests` no longer report every source as `PLAN_SOURCE_INDEX_CHANGED` (`tdd:old-source-index`).
- **Cap**: `tdd_case_cap_exception` (reason + reviewer) is implemented; EXPLICIT also caps; a cap failure is checked before `build()` and leaves effective/TASKS/TEST_MATRIX untouched.
- **Shared nodes**: `shared: true` requires `shared_review.reviewer/reason`; bare shared rows still fail `TDD_NODE_SHARED`.
- **JUnit binding**: suite records must use `evidence/<task>/tdd/suite-<phase>-junit.xml`; a record pointing at an unrelated clean JUnit fails `TDD_SUITE_JUNIT_PATH`. Malformed XML is a `TDD_*_JUNIT_PARSE_ERROR`, not a traceback. Case records must match the matrix test file (`TDD_CASE_FILE_MISMATCH`).
- **Review CLI**: `--finding "P1|case_id|IMPL|message"` writes `case_id` and `gap_type` directly.
- **Docs/templates**: `templates/model/pages.schema.json` and README document the UX fields, state contract, page gate, components and tokens; SKILL examples include `--test-node/--junit` and distinguish task-first from legacy `run begin`.
- **Tests**: 418/418 PASS.
- **Still open**: same-file behavior binding when the matrix has no node (file scope is checked; semantic choice is a reviewed operator decision), real-package MODEL/artifact gaps, and external-runner execution provenance.

## v5.25.7: JUnit XML is authoritative for skip/status

- **Skip relabel**: the execution gate now re-parses the JUnit XML at the record's path and derives the testcase status from the file. A record that claims `passed` while the XML still contains `<skipped/>` now fails with `TDD GREEN JUNIT_FILE_STATUS='skipped'`; rewriting the record's status/hash alone is no longer enough.
- **Evidence**: adds `tdd:skip-rewrite`; the red-team M8 probe now returns `gate=FAIL` with the specific finding.
- **Boundary**: if a writer rewrites the XML itself so the skipped test no longer appears skipped, no file-based checker can distinguish that from a real pass; that residual case still needs an external runner. Normal construction and the audit's concrete M8 attack do not require external proof.
- **Tests**: 410/410 PASS, lint PASS.

## v5.25.6: default enforcement and residual fixes

- **Default policy**: newly compiled plans now default to `ENFORCE`; `DERIVED_V1` is an explicit opt-in for migration/shadow packages. Plans without a policy still stay `OFF`, so v5.24.1/v5.25.1 packages are not promoted. This makes per-case TDD the default for new packages instead of a shadow recommendation.
- **TASKS drift**: `TASK_PLAN_FIELD_DRIFT` now compares `tdd_case_policy`, `tdd_cases`, `test_matrix` and `tdd_cases_overflow` whenever the policy is not OFF; deleting them from `TASKS.json` is caught (`tdd:tasks-policy-drift`).
- **Command digest**: per-case records must have `command_sha256 == sha256(command)`; the old placeholder value is rejected (`tdd:per-case-gate`).
- **Legacy bytes**: a golden test compares nine semantic files built by v5.24.1 and HEAD for byte equality (`tdd:legacy-byte`).
- **Suite extraction**: RED now contains three tests (two failing, one passing) and the suite command still accepts only the two declared cases (`tdd:junit-suite`).
- **Named negatives**: adds `tdd:matrix-capsule`, `tdd:junit-suite`, `tdd:junit-no-assertion`, `tdd:selector-exact`, `tdd:forged-record`, `tdd:skipped-green`, `tdd:quality-one-case`, `tdd:artifact-padding`, `tdd:tasks-policy-drift`, `tdd:legacy-byte`.
- **Docs**: plan §5 uses measured counts (328 cases, 400 M gates, 0 derived nodes, 657 `-k` commands; 3 Tasks over 24); DERIVED is documented as delaying per-case records/quality/review but not product strictness; `AUDIT_v5.25.2/VERDICT.md` marks the remediated items.
- **Tests**: 409/409 PASS, lint PASS.
- **Still open**: real-package rebuild/S1 pilot (PrivateCommerce BLOCKED_PENDING_MODEL_OWNER), external-runner execution provenance, and the skip-record rewrite boundary.

## v5.25.5: complete residual audit ledger

- `AUDIT_v5.25.2/VERDICT.md` now lists every OPEN/PARTIAL item that survived v5.25.3, including the plan's 260/68 count mismatch, DERIVED strict-artifact inconsistency, legacy byte-tree test gap, default-policy/suite extraction coverage, per-case-gate fake command digest, and the still-missing individually named negative steps.
- No code change. Verification remains 398/398 PASS; this release only makes the residual status durable and complete.

## v5.25.4: persist the v5.25.2 audit evidence

- **Audit record**: the four v5.25.2 audit reports and the red-team probes now live in `AUDIT_v5.25.2/` (`PLAN_CONFORMANCE.md`, `RED_TEAM.md`, `COMPATIBILITY.md`, `TEST_THEATER.md`, `VERDICT.md`, `probes/`), not only in `/tmp`. `VERDICT.md` maps each finding to its v5.25.3 fix, test evidence, or OPEN/PARTIAL status.
- **Projection strictness**: `projection_losses()` now checks field presence as well as value, so a declared empty field (`negative: []`, `readback: null`) cannot be dropped silently.
- **References**: CHANGELOG, W10 and the construction plan point at the repository audit directory instead of ephemeral `/tmp` paths.
- **Tests**: 398/398 PASS, lint PASS. No behavioural change beyond the projection presence check.

## v5.25.3: post-release audit remediation

Four independent audits of v5.25.2 (plan conformance, red team, compatibility, test theater; reports in `AUDIT_v5.25.2/`) confirmed release-blocking defects. Fixed:

- **Default scope**: `build_onepack.py` no longer infers `DERIVED_V1` from a compiler marker. Only `build_plan.py` writes the policy for a newly compiled plan; a plan without an explicit policy (including v5.24.1/v5.25.1 builds) stays `OFF`. This removes the silent promotion and the v5.24 `PLAN_OUTPUT_DRIFT` on rebuild.
- **Rejected rebuild**: `--write` restores `ONEPACK_PLAN.json` when validation fails, so a failed migration no longer leaves a half-derived raw plan or a policy the operator did not approve.
- **Per-case proof**: `evidence tdd-suite` and the execution gate reject two cases backed by the same `file::nodeid` (`TDD_NODE_SHARED`), unless every matrix row is marked `shared: true`. Real plans with `-k` commands can no longer alias two behaviours to one test.
- **Review matrix lifecycle**: the ENFORCE/EXPLICIT matrix now runs in `task-precommit`, first and re-derived `task-done`, and `run close --start`; the suite's CLI lifecycle probe tampers a review round and requires precommit to fail. The previous claim that only close wired it is corrected by tests, not prose.
- **Cap**: overflow above 24 cases is a build error under `ENFORCE`/`EXPLICIT`; `tdd_cases_overflow` is carried into the effective plan/TASKS ledger.
- **OFF capsule**: legacy/OFF Task capsules no longer render structured acceptance fields, restoring the v5.24 capsule shape. The negative test now also reads the capsule.
- **Projection**: the positive test asserts all 13 projected fields; the negative test proves `build()` calls the guard (stubbed guard surfaces through the real build path), not just the helper.
- **Artifacts**: names that contain `junit` but are not an exact junit artifact (`fake_junit_report.txt`) are rejected.
- **Compiler input**: `build_plan.py` rejects an unknown `tdd_case_policy` instead of passing it to `build_onepack`.
- **Tests**: 398 self-verification steps. Adds `tdd:rejected-rebuild-no-write`, `tdd:cap-enforce`, `tdd:node-shared`, `tdd:shadow-boundary`; suite-multicase now runs the full lifecycle under `ENFORCE`.
- **Docs**: `SKILL.md` documents `tdd_case_policy` modes, `tdd-suite`, `--case-node`, shared-node and cap behaviour.

**Remaining boundaries**: real-package rebuild/S1 pilot is still not validated (PrivateCommerce remains BLOCKED_PENDING_MODEL_OWNER); external-runner provenance and assertion adequacy are unchanged; `selector-exact`, explicit `skipped-green` and assertion-floor probes remain partial. No claim of those is made.

## v5.25.2: compiler default and projection guard

- **Default policy**: `build_plan.py` now writes `tdd_case_policy: DERIVED_V1` into every compiled plan unless the mapping states otherwise. `build_onepack.py` applies the same default to non-legacy plans carrying a compiler marker, so a new package no longer needs a hand-injected policy. Plans marked `legacy: true` (and hand-authored plans without a compiler marker) keep `OFF` and the v5.24 byte behaviour.
- **Shadow boundary**: `DERIVED_V1` derives `tdd_cases`, `TEST_MATRIX.json` and the Task capsule table but does not turn on per-case enforcement. `_tdd`, per-case quality and the review matrix gate activate only for `ENFORCE`/`EXPLICIT`, matching the plan's SHADOW stage. Freshly compiled packages keep equivalent-check and single-record Tasks until a pilot opts in.
- **Projection guard**: `build_onepack.projection_losses()` compares the declared structured acceptance fields with the built ledger and fails with `ACCEPTANCE_PROJECTION_LOSS` on a mismatch, so a whitelist regression cannot silently drop test design.
- **Tests**: 394 self-verification steps. Adds `tdd:default-policy` (a compiled fixture reaches DERIVED_V1, non-empty cases, `TEST_MATRIX` and the capsule table with no injection) and `tdd:projection-negative` (a dropped field is reported). Full suite PASS.
- **Release**: tagged v5.25.2, resolving the v5.25.1 tag/HEAD drift. The external-runner boundary is unchanged; no real-package rebuild or S1 pilot is claimed.

## v5.25.1: post-release audit remediation

The v5.25.0 "complete" claim was withdrawn after four independent audits. Fixed so far:

- **JUnit provenance**: suite/per-case TDD requires the JUnit artifact to be touched by this run (`changed_by_run`, or newly created), with phase-specific copies. This proves freshness, not that a real test runner executed; a driver that writes forged XML is still possible without an external runner.
- **RED source**: per-case RED failure type/message comes only from the current JUnit; the stdout heuristic can no longer be overridden by a forged JUnit.
- **Evidence binding**: per-case TDD records must be in `EVIDENCE_INDEX` with matching task/case, and JUnit path/sha are checked.
- **Contract**: covers now needs a matrix row per required case; `OFF` rejects `tdd_cases`; `ENFORCE` derives like `DERIVED_V1`; `EXPLICIT` builds cases from declared `tdd_cases` instead of an empty matrix.
- **Legacy/migration**: the CLI derives and rewrites the raw plan when a TDD policy is enabled; a GRANTED authorization is reset to PENDING when the TDD migration changes the plan digest.
- **Quality**: per-case quality evidence must be a PASS TDD record with a green phase, not any record with a matching case id.
- **Review**: `onepack` Task/START close now passes the derived case matrix and `max_rounds`; P1 is no longer a standalone opt-in.
- **P2**: M gates merge by test file with selectors stripped; on the real plan 400 M gates collapse to 28, total 686→314 (the 286 target was approximate).
- **Quality applicability**: quality items only claim cases whose fields carry the technique signal (API/DB/events/security/UI/performance); the real plan’s quality refs drop from 2,021 to ~1,203.
- **Nodes**: `-k/-t` filters are not treated as node ids; only explicit `file::nodeid` is accepted. Cases carry `needs_node` when the plan command has no node; `ENFORCE` no longer rejects at build time and the executor supplies `--case-node` at `tdd-suite` time.
- **Runner**: per-case TDD requires a known test runner token (pytest/unittest/jest/...); a custom driver is rejected (`TDD_TEST_RUNNER_MISSING`). This blocks the exact driver-forge probe, but external-runner provenance remains the only way to prove real execution.
- **Tests**: 392 self-verification steps; adds quality-applicability and non-empty-node assertions.

**Release boundary**: v5.25.1 is the audited TDD skill release. JUnit execution provenance, quality technique-specific proof, and a malicious host remain external-runner boundaries. PrivateCommerce is **BLOCKED_PENDING_MODEL_OWNER**: mechanical model migration reduces 518 P1 to 24, but 22 are semantic write-class/event contracts and 2 are stale reviews; no rebuild or S1 pilot was claimed. v5.25.0 remains a development milestone; do not use it as a delivered TDD fix.

## v5.25.0: per-case TDD and lossless acceptance projection

- **Projection**: with `tdd_case_policy` enabled, `EXECUTION/ACCEPTANCE.json` keeps `negative/db_assertions/readback/expected_http/expected_errors/fixtures/replay/concurrency/ledger_assertions/provider_failure/statement_ids/operation_ids/layers`; OFF keeps v5.24 byte behaviour.
- **Case model**: authored acceptance gates become TDD cases; `A-T-*-M#` statement gates become `covers` assertion aliases instead of separate TDD cases; cap 24 with explicit `tdd_cases_overflow`; REQUIRED/CONDITIONAL quality items expand to every derived case.
- **Matrix**: `EXECUTION/TEST_MATRIX.json` and the Task capsule expose case → covers → test node → expected → artifacts.
- **Suite-level TDD**: `onepack evidence tdd-suite` runs a suite/file once per phase and extracts per-case RED/GREEN from JUnit by exact `file::nodeid`; per-case records carry `test_node`, `junit`, assertion, candidate and evidence ids.
- **Gate**: per-case `_tdd` requires `tdd_cases`, a `covers` bijection, exact test node, JUnit RED failure/GREEN pass, `EVIDENCE_INDEX` membership, and an assertion distinct from the captured failure; quality evidence and strict artifact semantics (`db_snapshot/readback/request_response/junit/PNG`) are per case.
- **Review**: `review_check --matrix --max-rounds` derives case status from TDD/evidence, rejects unbound/unknown findings, flags `REVIEW_CASE_GAP`, and stops beyond the round limit unless a new P0 exists.
- **P2**: `tdd_merge_m_gates` merges statement gates sharing a task/command, preserving `statement_ids`, `merged_from` and coverage; default off.
- **Tests**: 381/381 PASS.
- **Compatibility**: default `tdd_case_policy=OFF`; existing packages keep old behaviour. PrivateCommerce must be rebuilt with the new compiler before per-case TDD applies; its old PASS is not reproducible with v5.25 (audit found 263 P1 on the v5.24.1 copy).
- **Boundary**: JUnit proves a named node ran and failed/passed; it does not prove assertion adequacy. Reviewer identity and writer trust remain external-runner problems. M-gate merge is opt-in.

## v5.24.1: post-release TASK_PARALLEL audit remediation

Two independent audits (gate security, compatibility/lifecycle) re-ran the v5.24.0 group commands. Confirmed findings fixed:

- **Worker head binding**: import and integrate require `candidate.head` and the live worktree HEAD to equal the group base; a worker that commits before freezing is rejected with `PARALLEL_CANDIDATE_HEAD_MOVED`.
- **START close group gate**: `run close` requires every group for the START to be CLOSED and each `close_head` to be an ancestor of current HEAD; `group-verify` returns non-zero on FAIL. A failing post-merge check can no longer be bypassed through the legacy close path.
- **Admission**: group-import/integrate call `action_admission` unconditionally, so legacy packages also reject a revoked authorization or paused/stopped chain before touching ledgers.
- **Dry-run**: `group-integrate` without `--write` only checks the patch and returns `PREVIEW`; Git is not moved.
- **Order and anchor**: group `order` must follow the START task order at build and group-open; a group reuses the START's existing `chain_anchor`, so a DONE serial dependency followed by a group closes on one chain; reviewed serial commits may follow a closed group (ancestry check).
- **Worker ledger**: group-open copies `EXECUTION/TASKS.json` and the other authoritative ledgers into each worktree, so external dependencies are visible at task-begin.
- **Lease/isolation**: `--lease` is mandatory and exact; `log_dir` is realpath-normalized before uniqueness checks.
- **Tests**: 364/364 PASS; `parallel:group-negative` now covers eleven probes including CLI overlap, revoked authorization, dry-run integration, stale lease, tampered bundle, candidate drift, order, and isolation ports/DB.
- **Residual**: the suite does not cover external-dependency groups or mixed group/serial close end to end; both were exercised by the audit probes. Post-merge PASS is a coordinator ledger, not a cryptographic proof.

## v5.24.0: TASK_PARALLEL construction groups

- **Plan**: an optional top-level `parallel_groups` declares `group_id / start_id / task_ids / order / base / integration`. `build_onepack` carries it into the effective plan, writes `execution_mode: TASK_PARALLEL`, and defaults `max_parallel_writers` to the largest group size. Packages without groups stay `SINGLE_NEXT`.
- **Commands**: `run group-open|group-import|group-integrate|group-verify|group-close`; `run task-export`; `run task-begin --group --lease <fencing_token>`.
- **Worker/coordinator**: each member runs in its own git worktree and produces a frozen bundle (`task-export`). The coordinator verifies the bundle digest, candidate content digest, evidence digest, review digest and precommit receipt, then imports it. Integration replays each frozen diff onto the coordinator branch as a linear commit; every replayed path must match the frozen blob and mode. `group-verify` reruns every member's acceptance commands on the final tree; `group-close` requires PASS.
- **Admission guards**: intra-group dependencies, overlapping write/test scopes, glob scopes, shared DB namespace/port/log/test resource, duplicate or nested worktrees, worktrees with a different plan snapshot, stale fencing tokens, tampered bundles, candidate drift, wrong integration order, and a second active group are rejected.
- **Compatibility**: serial Task runs are unchanged; START close accepts group members through their recorded `integration.parent`; v5.22/v5.23 packages keep their behaviour.
- **Tests**: 364/364 PASS, including a two-worktree end-to-end group and nine negative probes (`parallel:group-lifecycle`, `parallel:group-negative`).
- **Boundary**: same-host single coordinator, serial replay. Merge commits/DAGs, intra-group dependencies, glob scopes, cross-host leases and automatic worktree creation are out of scope. Isolation remains host-attested plus machine-checked facts, not an OS sandbox.

## v5.23.4: post-release gate audit remediation

Four independent audits (gate logic, compatibility, docs/prose, red team) reviewed the v5.23.3 tree. Confirmed P0/P1 findings fixed:

- **Capability trigger reachability**: `page_ids`/`journey_ids` survive `normalize()`, so the page/journey trigger fires on the shipped verify path; `task_md()` prints both fields.
- **Artifact scope**: control-ledger rejection uses the resolved package-relative path, so `./`, `..` and absolute spellings are caught; root control files are rejected too.
- **Runtime evidence**: only an `EVIDENCE_INDEX.json` PASS record counts; the record must match Task/case/run, carry a `candidate_tree` and artifacts, and the case must belong to the Task; unknown `runtime_evidence.status` values are rejected.
- **Specialist execution**: checklist enforcement follows the plan's reviewer role (including UX/ACCESSIBILITY); a specialist row no longer substitutes for A/B; `role`/`reviewer_role` class conflicts are rejected; `review_roles` may name A/B.
- **Receipt compatibility**: `role` and `checklist` enter the digest only when present, so v5.23.2 A/B digests remain valid; legacy `reviewer_role`-only specialty receipts still match.
- **Close path**: START close re-binds `REVIEW_RECEIPTS` to `TASK_RUNS`; duplicate non-empty `review_id` is rejected.
- **Migration**: signatures compare against the fields the frozen snapshot tracked (`signature_fields`, or the union of old keys); security decrease uses the old raw Tasks and detects partial removal, specialist downgrade and removed Q10/Q11 quality; a security-decrease approval must carry a `diff_digest` binding the diff.
- **Input robustness**: one unknown layer is P1; permission elements and checklist entries must be non-empty strings; whitespace is trimmed before triggers; a non-list `affected_layers` cannot crash verify; cross-Task acceptance IDs are rejected.
- **Docs/prose**: `W10_REGRESSION.md` records the truthful residual status; positive wording for coverage/E2E/design pass; auth docs point at the configured credential helper.

Tests: 362/362 PASS (`2026-12-02T02:58:59Z`).

## v5.23.3: independent-audit remediation

- **Capability triggers**: Tasks bound by `page_ids`/`journey_ids`, high-risk permissions, or declared Q10/Q11 quality now require `capability_decision`; `affected_layers` and `permissions` must be lists, and both are plan-bound so an edited effective plan cannot silently disable the trigger.
- **Capability evidence**: `host_inventory` and `candidates` are required lists; ADOPTED artifacts must be package files outside control-ledger directories; `VERIFIED_IN_RUNTIME` requires a PASS evidence record matching the Task, case and run.
- **Specialist reviews**: exact role matching (`SECURITY`/`PERFORMANCE`/`UX`/`ACCESSIBILITY`), checklist subset enforcement at execution, specialty rows carry their own role identity; legacy RUN review/commit stays on A/B.
- **Source integrity**: `TECH_DESIGN_ONLY` must keep product and UX dimensions `ABSENT/BLOCKED`; DUAL accepts `FULL` or `PRODUCT_ACCEPTANCE` and still requires bound MUST clauses.
- **Migration**: task signatures include capability, specialist, review-role, permission, page/journey, and impact fields; removed security controls are named in the migration diff and require an explicit `security_decrease` declaration.
- **Docs**: audit role matrix, state-source scoping, exact role IDs, spec section, counts, coverage vocabulary, and positive rule wording corrected; repository target is EngForge.
- **Tests**: 362/362 PASS. The capability fixture now asserts its expected drift code; the clean positive runs through `PLAN_MAPPING` and the e2e package asserts capability-field retention with P0/P1 = 0.

## v5.23.2: capability decisions and specialist reviews

- **Capability decision**: UI/security/performance Tasks must record host inventory, candidates, decision (ADOPTED/REUSED_EXISTING/NOT_NEEDED/BLOCKED), reason and any adopted artifact; ADOPTED requires a real package artifact, and VERIFIED_IN_RUNTIME requires case/run/evidence. This makes skill discovery an explicit decision instead of relying on host routing.
- **Specialist reviews**: security/perf Tasks declare `specialist_review_plan` (reviewer role + checklist) and add the role to `review_roles`; execution gate requires that specialist review at Task close. Specialist reviews coexist with A/B instead of replacing them.
- **Execution**: `task-review` accepts SECURITY/PERFORMANCE/UX/ACCESSIBILITY roles; A/B remains mandatory, specialty receipts propagate into REVIEW_RECEIPTS with evidence digest; chain attempts accept specialty reviews alongside A/B.
- **Tests**: 362/362 PASS (`capability:decision-specialist-review` fixture covers missing decision, missing artifact, unproven runtime, missing specialist role).

## v5.23.1: independent-audit remediation

- **Verification**: REFERENCE source rows are exempt from case/gate requirements in `onepack` (matching build_plan/build_onepack); 361/361 PASS after remediation.
- **Source integrity**: source ids are restricted to safe filename characters and coverage output keys are guarded; DUAL bindings are digest-checked and audited as leaf facts; TECH_DESIGN index digests are checked by the sole gate; mode/scope/product/system source claims are bound to PRESENT source kinds.
- **Technical-only packages**: no fallback release gates; synthesized N/A deployment no longer conflicts; a substantive release contract still requires a product source; TECH_DESIGN reviews require a reviewer identity.
- **Release**: `release_check` rejects authorization-after-release, placeholder/too-short signoff and DB guard values, reviewer==preparer, stage evidence outside the package or containing failure text, placeholder or malformed digests (GO and stage artifact digests must be real 64-hex values), and consumes audit release blockers.
- **Audit/gates**: stored gate counts/blockers compared to live; per-MUST commands honor `must_gate_command`/`runner_contract.must_gate`; AC/LOCAL cross-task and duplicate acceptance IDs are flagged; system gate cases bound; explicit per-MUST/page-gate opt-outs require a reason; finalize steps are an audited leaf fact.
- **Export/finalize**: exporter uses trusted skill checkers, refuses release blockers and symlinks, catches more secret encodings, rescans after zip, and finalize fails closed on missing required scripts with arg/path containment.
- **Packaging**: build scripts and `package_hardening.py` ship with the package so default finalize runs; old v5.23.0 packages need a rebuild for the expanded runtime contract.

## v5.23.0: source-aware packages, auditable leaf scopes and controlled export

- **Source registry**: `EXECUTION/SOURCE_REGISTRY.json` declares `PRD_ONLY` / `TECH_DESIGN_ONLY` / `DUAL`, package scope and per-dimension source state; the plan compiler binds source mode, scopes, digests, indexes and DUAL bindings. TECH_DESIGN is a first-class ledger; `TDD` remains RED/GREEN/REFACTOR execution evidence.
- **Stable gates**: one `A-<task>-M-<hash8>` / `A-<task>-TD-<hash8>` gate per MUST, generated in a single build pass; source ledgers stay read-only; `COVERAGE_BINDINGS.json` carries statement→Task/gate/case; `AC-<n>-LOCAL` is the local counterpart of a cluster case.
- **Write classes**: `DIRECT_OWNER` / `ATOMIC_PARTICIPANT` / `SYSTEM_SHARED` / `COMMAND_TO_OWNER` / `EVENT_TO_OWNER` / `SCHEMA_TRIGGER` / `BOOTSTRAP`; model_check rejects undeclared cross-owner writes, missing routes/handlers/contracts and trigger/deferred conflicts; `migrate_cross_owner.py` is dry-run by default.
- **Audit 2.0**: leaf facts have one owning role; `AUDIT_SCOPE_MAP.json` and `role_scope_digest` drive per-role invalidation and `prepare --delta`; gate/receipt/state are 2.0; 1.0 receipts in a 2.0 package are rejected; role matrix is 7/8 by source mode; P2/P3 enter `AUDIT_BACKLOG.json` with owner/due and release blockers.
- **UX page contract**: eight-state `state_contract` (empty/loading/error/partial/conflict/denied/unknown/success), `PAGE-P-<page>` gates with actor/viewport/axe/keyboard/touch, component catalog, token contrast pairs and notification consent templates.
- **Finalize/export**: `finalize_package.py --phase build` stops at `team_audit prepare`; independent receipts then `--phase verify --resume`; `export_package.py` refuses failed gates/MANIFEST/secrets and writes a deterministic zip, `.sha256`, `EXPORT.json` and `CONTROL_MANIFEST.sha256`.
- **Release/live**: release contracts are validated even when deployment is N/A; GO requires signoff/SoD, authorization within 72h and a DB guard; TECHNICAL_CONSTRUCTION cannot claim product completion/release; provider negatives prove missing credentials fail closed.
- **Tests**: 361/361 PASS (`verify_skill.py`), all W0–W9 fixtures included.

## v5.22.0 R10: host-executed review receipts (`review_mode=HOST_CALL_REQUIRED`)

- **Host review call**: `run task-review --invoke-reviewer "<command>"` executes the reviewer command on the host, captures invocation/cwd/exit/stdout/stderr hashes, parses its JSON result (`reviewer`, `role`, `verdict`, `summary`, `context_id`, `host_call_ref`, `candidate_digest`, findings), and writes `EXECUTION/REVIEW_CALLS/<task>-<role>-<invocation>.json`. The review record binds `host_receipt_path`/`host_receipt_digest`/`host_receipt_sha256`.
- **Review mode**: a Task may declare `review_mode: HOST_CALL_REQUIRED`; strict gate then requires both A/B reviews to carry a host receipt whose kind/task/role/reviewer/verdict/candidate and receipt digest match. A declared-only review returns `HOST_REVIEW_RECEIPT_MISSING`.
- **Plan binding**: `review_mode` is preserved by `build_onepack`/`OnePack.normalize` and bound in `PLAN_BINDING_TASK_FIELDS`.
- **Boundary**: this is a real host-executed result, not a cryptographic identity proof; the caller chooses the reviewer command. Default projects may still use declared reviews, so B05 remains a host/identity boundary.
- **Tests**: 350/350 PASS (host review call receipt + required-mode gate probe).

## v5.21.0 R9: 集中复审加强反例修复（artifact 语义、host 消费、ID 引用、阶段修复）

- **Artifact 语义（B04 加强）**: `junit` XML 必须以真实 `<testcase>` 计数，声明 `tests` 但没有 case 失败；`business_oracle` 拒绝 `FAILED`/全 false readback；`security_report` 拒绝未关闭的 CRITICAL/HIGH finding；`contract_report` 的 run payload 必须有 command 与合同内容；`.zip/.png/.jpg` 必须有真实 magic；`axe_report` 要求 PASS 且无未解决 violation。格式检查仍不替代业务语义。
- **Host 产物消费（C03 加强）**: `verify_work` 的 START_INTEGRATION artifact 名称解析兼容 host `[{"path":...}]` 行，不再对 dict 做 `set()` 导致 `TypeError`。
- **变更 ID 引用（C04 加强）**: `changes_check` 对 `TASK-*`/`EV-*` 引用解析真实 `EXECUTION/TASKS.json`/`EVIDENCE_INDEX.json`；Task 必须是 DONE/COMMITTED，Evidence 必须 PASS；实现 Task 与 Evidence Task 必须一致。`TASK-nonexistent`/`EV-nonexistent` 不会再被当成普通字符串归档。
- **阶段修复（B07 加强）**: stage review 遇到真实 tree 变化时把旧 A/B 回执标记 superseded 并记录 history，允许修复后的新 tree 重新 A/B；新增 `run task-reopen`（仅最后一个 DONE Task，HEAD==Task commit）受控回到 ADMITTED，保留 DONE 历史尝试，重做 evidence/review/precommit/commit/done 后可再次 close。`_task_commit_attempts` 同时收 COMMITTED 与 DONE 历史。
- **阶段复用理由（B07）**: close 在复用 Task 评审且 Task 含安全/数据/并发/恢复风险时要求 START 有 `no_new_stage_risk_reason`，否则 `STAGE_REUSE_REASON_REQUIRED`；不再用默认 medium 静默复用。
- **事务范围（B08）**: `task-begin` 与 `task-rework` 的 TASK_RUN + TASKS + STATE 主记录纳入 `atomic_many` journal；close/evidence/coverage/handoff 仍未全部事务化，保留为明确边界。
- **Tests**: 349/349 PASS（新增六类 artifact 格式、host artifact rows、TASK/EV 引用、tree change 重审、DONE reopen 探针）。

## v5.20.0 R8: full-lifecycle audit closure (B02/B03/B04/B06/B07/B08/B09/C01-C04)

- **Committed-rework chain (B02)**: `run close` no longer requires the Task's current commit list to equal the literal `anchor..HEAD` path. `TASK_RUNS` now stores an immutable `chain_anchor` and first-admission `admission_baseline`; close expands each Task's authorized COMMITTED attempts (SHA/tree/reviews/precommit digest), verifies the real ancestry against the anchor, and rejects interposed unreviewed commits. First-Task and non-first-Task rework both close; the original attempt remains in the chain.
- **Precommit receipt consumption (B03)**: `task-commit` re-reads the formal `TASK-<id>-PRECOMMIT.json`, verifies its file hash, `receipt_digest`, candidate/evidence/review digests, changed paths and PASS gate. Deleting or editing the receipt returns `TASK_PRECOMMIT_RECEIPT_MISSING`/`TAMPERED`/`MISMATCH`; commit-time errors no longer pass silently.
- **Strict artifact content (B04/B01 mechanical)**: strict evidence rows require `path/exists/sha256/bytes`; a new `artifact_check.py` validates JUnit XML (tests>0, no failures/errors, not all skipped), structured command/exit_code run payloads, `business_oracle` fields, contract/migration/security/trace formats, and rejects placeholder text. `host_evidence` now records `preexisting`/`changed_by_run`; strict gate rejects an artifact that existed before the command and was not produced by it. The two-START E2E now runs a wrapper that writes the declared artifacts during the real test command, so its evidence has run provenance. This closes the "ordinary text/fake report" bypasses, not semantic assertion completeness.
- **Candidate identity (B06)**: file mode, symlink target, rename sides, build inputs and runtime files enter `candidate_content_digest`; commit checks each frozen Git blob and `ls-tree` mode (including symlinks). A mode-only change invalidates the candidate.
- **Stage review recovery (B07)**: stage review now goes through authorization/chain admission, supports `REJECT` and later re-review with `superseded_by`, blocks close while any current receipt is REJECT, and supports `stage_review_mode=RISK_DERIVED` (security/db/concurrency/recovery/permissions → A/B).
- **State coordination (B08)**: `evidence run/tdd` uses the Coordinator lock; `task-review` without `--write` is a true preview; `task-commit`/`task-done` are idempotent on retry; commit/done multi-file writes use `state/TXN.json` and are rolled back by the next Coordinator action after an interrupted process.
- **Release and change checks (C01-C04)**: OnePack and `release_check` share the custom/standard/G-RELEASE record paths and detect conflicting records; a valid GO record returns `RECORDED`, not `PASS`, and placeholders/`not-a-hash`/plain-text stage evidence fail. `verify_work` rejects an unknown `current_start` instead of reporting CONVERGED. `changes_check` keys verification rows by capability+requirement, resolves implementation/test/evidence paths, rejects missing same-name cross-domain rows, and rolls back multi-file archive writes.
- **Tests**: 346/346 PASS (expected_steps exact 346), including independent probes for B02, B03, B04, B06, B07 REJECT recovery, B09, C01, C02, C03 and C04.
- **Residual boundaries**: a formal JUnit/JSON artifact can still be produced by a test that does not assert the business invariant; `reviewer/context_id/host_call_ref` remain caller-declared text; release records do not deploy or prove live Provider/Smoke; transaction recovery is process-level and does not cover every cross-ledger operation. Real independent reviewers, deployments and adversarial-write roots remain host responsibilities.

## v5.19.0 R7: pre-commit admission, Task recovery, formal test separation

- **Pre-commit admission**: `run task-precommit` performs the complete Task gate against the frozen candidate and writes a bound precommit receipt before the host creates the Git commit; `task-commit` requires a matching receipt and revalidates after commit. Harness asserts the HEAD did not move when evidence/review is missing.
- **Task recovery**: `run task-rework --task` moves FROZEN or COMMITTED back to ADMITTED while preserving history; `run task-abort` marks an uncommitted Task ABORTED and a new begin is allowed (a committed Task uses rework so its Git history is retained). A rejected review no longer strands the Task.
- **Formal test separation**: `evidence tdd GREEN/REFACTOR` is TDD proof only; it no longer flips the acceptance gate. The host must run `evidence run` on the same frozen case for formal acceptance. Formal evidence is rejected before the Task begins and while the Task is ADMITTED or ABORTED; after COMMITTED/DONE it binds the current HEAD tree.
- **Candidate/identity closure**: RED and GREEN re-check worktree content after the command; FROZEN evidence re-checks post-run candidate; post-commit/START integration evidence re-checks HEAD and worktree; `task-commit` rejects a dirty worktree and accounts for both sides of a rename; `task-done` rejects HEAD drift and dirty candidate. Strict evidence now requires host artifact rows, not bare names.
- **Abort recovery**: a new Task after ABORTED keeps the dirty work as the first admitted delta instead of writing it into the baseline; `task-abort` applies to uncommitted Tasks and committed Tasks use `task-rework`, preserving Git history. Rework from COMMITTED requires HEAD to still equal the Task commit; a new begin after ABORTED requires HEAD to still equal the aborted baseline; and START close re-derives a linear commit chain so an interposed unreviewed commit cannot enter the integrated tree.
- **Per-case TDD state**: `state/TDD/<task>/<case>.json`; multiple cases no longer overwrite one Task-level record.
- **Risk-driven START review**: a START declared `stage_review_mode=STAGE_AB_REQUIRED`, `stage_ab_required=true`, or `risk=high|critical` uses STAGE_AB_REQUIRED instead of unconditional Task-review reuse. `build_onepack` and `OnePack.normalize` preserve these fields through the effective plan and runtime view; `run stage-review --start ... --role A/B` records the required independent stage receipts.
- **Tests**: 335/335 PASS (expected_steps exact 335).

## v5.18.0 R6: Task-first execution core, host evidence, real TDD, cognition R/A/S

- **Task-first lifecycle**: non-legacy plans get `state/TASK_RUNS/<task>.json` and `run task-begin|task-freeze|task-review|task-commit|task-done`; each Task needs an independent Git commit, dependencies DONE, scope-bounded delta, same-candidate A/B review, and pre-commit evidence. `run close` consumes DONE Tasks and the final integration tree; `START_COMMIT_NOT_TASK`/`TASK_COMMIT_CANDIDATE_SET`/phantom-ancestry negatives are enforced. Old `run begin/freeze/review/commit` returns `TASK_LIFECYCLE_REQUIRED` for compiler plans. Compiled plans re-check `plan_binding_problem` before begin/freeze/commit/done/close, so ACCEPTANCE/COVERAGE cannot be rewritten to a trivial oracle; Task begin/done advance `state/STATE.json` and regenerate HANDOFF/RUN_STATE views.
- **Host-verified evidence**: `checks/host_evidence.py` executes commands with the host adapter and records invocation, cwd, exit, output hashes/tails, artifact paths/hashes, candidate and Git tree. New `evidence run` writes the acceptance record and applies the gate/coverage; non-legacy PASS requires `HOST_VERIFIED`, the acceptance command and matching artifacts. `DECLARED`/`UNVERIFIED` cannot pass.
- **Real TDD causality**: `evidence tdd --phase red|green|refactor` captures RED before implementation while the Task is ADMITTED, GREEN/REFACTOR only on the frozen candidate, and binds the exact test-file bytes across phases. RED must be a behavioral failure; local unimplemented modules count as NOT_IMPLEMENTED, external missing dependencies are `TDD_RED_MISSING_DEPENDENCY`. RED is persisted as a host capture under `EXECUTION/TDD_RED/` and digest-bound in state; GREEN/REFACTOR require the live worktree still equal the frozen candidate, and the test path must be an argument to a real runner (no `sh -c`/comment spoofing; traversal is canonicalized against Task scope). The TDD record is the acceptance evidence for that case and carries host RED/GREEN/REFACTOR snapshots with invocation/output hashes. Non-behavior Tasks may use an equivalent check only with a reason plus an independent `equivalent_review` bound to the candidate.
- **Review content binding**: `task-review --summary` is required; receipts store `summary`, `findings`, `evidence_digest` and `review_digest`. A later evidence change or edited review content fails `TASK_COMMIT_GATE_FAILED`; A/B still need distinct reviewer/context/host call. Commit/DONE require the persisted `REVIEW_RECEIPTS.json` entry to match the Task run (missing/edited is rejected), and Task acceptance evidence must carry the gate's own case id.
- **MODEL review content binding**: `model_index.review_digest` covers every MODEL file plus the APPLICABILITY declaration/review (excluding only its own `review.content_digest`), and is stored as `review.content_digest`; a changed MODEL or applicability decision after review fails `MODEL_REVIEW_STALE`, a missing binding fails `MODEL_REVIEW_UNBOUND`; legacy plans keep a warning (`MODEL_REVIEW_UNBOUND_LEGACY`). New packages bind `review_binding=content_digest/v1` in `MODEL_CHECK_CONTRACT.json`; an old bundled checker fails `MODEL_CHECK_CONTRACT_LEGACY`.
- **Chain admission**: every Task-first action and `evidence run/tdd` goes through admission; RUNNING chains require an approved, non-empty `CHAIN_PLAN.json` with a valid deadline/budget and consistent completed receipts (`CHAIN_PLAN_MISSING`/`CHAIN_PLAN_NOT_APPROVED`/`CHAIN_DEADLINE`/`CHAIN_BUDGET_EXCEEDED`/`CHAIN_STATE_INVALID`/`CHAIN_STATE_TAMPERED`), in addition to current-START and PAUSED/STOPPED protection; `dispatch` is deadline-checked. Missing/unknown `CHAIN.json` fails closed (`CHAIN_STATE_MISSING`/`CHAIN_STATE_INVALID`), the approved plan digest is bound in chain state (`CHAIN_PLAN_CHANGED`), `evidence run` rejects unknown Task ids (`TASK_NOT_IN_PLAN`) and gates that do not own the Task, and legacy/no-run evidence still goes through chain admission. `chain recover` backfills the plan digest for an existing state. Compiled/Task-first packages now have a real `chain start` path, and `run close` advances the chain (`EXECUTION/CHAIN_RUNS/` receipts) to the next START or `COMPLETE`.
- **Cognition R/A/S (V07)**: `cognition attest` grades the relations/actions/states projection as well as core-F; non-empty axes need `core_ras_similarity` recall **and** precision (default 0.6), one answer item can evidence only one target, every axis-bearing object must pass, F-only or single-string/all-object-union answers are `UNCERTAIN`, and receipts expose `ras_percent`/`ras_floor`/`ras_objects`. A hand-edited effective plan cannot disable cognition or lower `pass_percent`/`core_f_similarity`/`core_ras_similarity`/identity-miss floors for non-legacy packages.
- **Complete non-legacy E2E (V08)**: a compiled hardened package with two dependent Tasks in START_00 and a dependent recovery Task in START_01 runs real SQLite DB/permission/API/HTML-UI/recovery tests, a real Chromium DOM proof for the UI gates, RED/GREEN, quality gates, Task A/B, per-Task commits, START admission/close, integration evidence and two `CLOSED_DONE` closes; the Task-first chain advances to `COMPLETE`. Final `onepack verify` has 0 P0/P1 (4 residual P2: semantic-planning receipt/reviewer, advanced UX states, model-gate limitation). The manifest is refreshed per Task commit, so package verify no longer needs the post-DONE skip; `MANIFEST_UNLISTED` ignores `.git`/`evidence`/cache files.
- **Tests**: 334/334 PASS (exact expected-step set), including strict CLI host evidence, Task-first two-commit lifecycle, plan-oracle/plan-downgrade tamper, phantom ancestry, real RED/GREEN TDD with changed-test/passing-RED/frozen-candidate/forged-proof/scope/interpreter negatives, review receipt guard, MODEL review binding/legacy checker, chain task-first admission (paused/stopped/deadline/missing/bogus/plan-changed/GHOST), R/A/S precision/no-axis/list-and-string union/contract-floor, cognition `start`, and the full two-START compiled E2E with real test bodies and START admission.
- **Trust boundary**: plan/state/TDD/review records remain writable by the implementer. The skill detects drift/incoherence and requires bound receipts, but an actor who rewrites every writable copy and recomputes the plain digests can still mimic legacy; production adversarial-write guarantees need a host-provided signed plan digest, protected Git ref, append-only receipt or independent Runner. This is stated in `SKILL.md` and `references/execution-contract.md`.
- **Still open**: release/packaging (version remains 5.17.0), Task-first chain start/advance for compiled plans, reviewer identity/principal hardening beyond recorded host refs, exact E2E visual/browser proof, and residual P2/P3 findings. Released as v5.18.0 with the documented trust-boundary limitation.


## v5.17.0 R5: compiler source closure, single applicability, domain contract depth

- **Compiler source identity closure**: `build_plan` emits `generated_by`, `scope`, `package_verify_required`, `compiler_version`, `prd_source_sha256`, `prd_index_sha256`, `mapping_digest`, `model_source_digest`, `model_index_digest` and `model_applicability_digest`. `build_onepack` refuses a non-legacy plan without the marker (`PLAN_COMPILER_MISSING`/`PLAN_NOT_COMPILED`), re-runs `build_plan` plus the deterministic hardening projection and rejects drift (`PLAN_OUTPUT_DRIFT`/`PLAN_RECOMPILE_FAILED`); `onepack verify` rechecks every digest and marker (`PLAN_*_CHANGED`, `PLAN_COMPILER_INVALID`). Hand-written non-legacy plans are diagnostic only. Domain manifests record `source_digest`, `model_source_digest`, `model_index_digest`, `plan_digest` and `compiler_version`; a commerce package with stale packs fails (`DOMAIN_PACK_SOURCE_STALE`/`MODEL_STALE`/`PLAN_STALE`/`COMPILER_STALE`).
- **Single MODEL applicability source**: `MODEL/APPLICABILITY.json` declares `REQUIRED`/`N/A` per section with `reason`, `source_refs` and an independent review. `model_check`, `build_plan`, `build_onepack`, `onepack check_model_gate` and cognition consume the same decision. `objects`/`transactions` are always REQUIRED when the model is REQUIRED; commerce requires roles and ledger and cannot be NOT_APPLICABLE; `model_required=false` cannot exempt commerce; an N/A model is an explicit reviewed decision, not an empty model.
- **Domain contract depth (N08)**: `build_domains` compiles OpenAPI request bodies, path parameters, success/error responses, state transitions, idempotency status, components, security and per-operation `x-unresolved`; typed event payloads with version/key/occurred_at; read-model fields/projection/consistency/readback; entity relations/indexes/transaction boundaries/constraints; role-derived permissions with allowed roles/conditions/high-risk; acceptance negatives/readback/statement ids from the MODEL transaction. Every missing or heuristic fact is listed in `manifest.unresolved[]` and `contract_depth`; a REVIEWED pack with unresolved items fails `DOMAIN_UNRESOLVED_REVIEWED`.
- **Migration and N/A hardening**: `plan_migration` no longer suppresses the compiler marker or the canonical recompile comparison; the branch is only used when a frozen effective-plan digest actually changed and the from-digest matches. `onepack` runs the full `model_check` for a `NOT_APPLICABLE` decision (source_refs, review, commerce, profile) instead of a reason-only subset. Cognition requires the applicability review before treating N/A as reviewed.
- **Domain task coverage and pipeline order**: `SYS-G-*` system-verification Tasks are not construction Tasks; `audit_domains` excludes them from domain ownership and `build_domains` accepts them in `non_domain_tasks`. The domain `plan_digest` is the semantic hardened projection, not the raw file bytes, so the documented fresh order `build_plan -> build_domains -> build_onepack` no longer stales the pack; `build_onepack --write` always ships the contract checkers under `checks/`, so the swapped order does not lose the domain gate. Commerce manifests must carry all five source digests (`DOMAIN_PACK_DIGEST_MISSING`); a REVIEWED pack re-derives unresolved facts from OpenAPI/read models/permissions/acceptance/events and also rejects placeholder `consistency=UNRESOLVED`, non-boolean `high_risk`, empty entity constraints and missing acceptance facts (`DOMAIN_UNRESOLVED_REVIEWED`); `lint_domains` exits nonzero on P1.
- **Migration and schema closure**: the migration diff includes acceptance and coverage signatures, so an approved empty-diff migration cannot inject commands/coverage. `generated_by` is not accepted from the reviewed mapping (`CASE_FIELD_FORBIDDEN`); generated gates present in both the frozen and new snapshots are still compared, so an empty-diff migration cannot change a generated gate command; one-sided generated acceptance/system-gate additions and removals are reported; `A-SYS-<id>`/`A-START_<start>-INT` are treated as materialized only when the id is declared in `system_gates`/`starts`, so reserved-prefix injections are reported and genuine one-sided materialization artifacts are not phantom removals. Domain acceptance is compiled from reviewed plan gates only, so `build_domains --check` stays ALIGNED after hardening. `model_check` enforces the applicability schema's allowed keys (top-level, sections, review), a non-empty profile, a reason for every section, and rejects unknown sections; REVIEWED domain packs also re-derive empty projection sources/event payloads, empty roles, and missing read-model facts.
- **Known boundary**: an approved `plan_migration` remains the governing control for system-gate/start metadata content; the migration diff signs gate identities and acceptance/coverage facts, but a custom system gate's `command`/`oracle` or a start's `gates` can still change under a valid approval record. This is a hand-edited-plan + independent-approval boundary, not an unapproved execution path (audited as non-blocking P2).
- **Tests**: 323/323 PASS, including a real `build_prd_index -> build_plan -> build_onepack -> onepack` chain with PRD/index/MODEL/hand-written-plan/`plan_migration` tamper negatives, generic N/A, N/A-without-source and unreviewed-N/A negatives, commerce-flag bypass negatives, the documented fresh commerce `build_plan -> build_domains -> build_onepack` order (no stale/checker finding), a hardened generated package with domain packs and `SYS-G-*` tasks (no `DOMAIN_TASK_UNCOVERED`), and a domain pack with request/response/error/event/read-model/entity/permission/acceptance depth accepted by `audit_domains`/`lint_domains`.

## v5.16.0 R4: PRD block ledger and source identity

- **No silent block drops**: `build_prd_index.py` now records every non-empty PRD block in `blocks[]` with `block_id`, section, line range, text and a disposition: `STATEMENT` (with statement id/class) or `EXCLUDED` (with a deterministic or reviewer reason). Blocks without a modal are `UNCLASSIFIED` review-required, never discarded.
- **Review/exclusion workflow**: `--assignments` now accepts both `statements` (class/task/case) and `exclusions` (`block_id -> reason`); excluding a block removes its statement and records the reason. `coverage` adds `blocks_total/statements/excluded/unclassified/unaccounted/excluded_without_reason/adjudicated_total/blocks_unreviewed/coverage_percent`; automation never claims semantic review.
- **Source identity and provenance**: `prd.digest` is written alongside `sha256`; `onepack verify`, `build_plan` and `build_onepack` re-hash the source path (`PRD_SOURCE_DRIFT`) and re-derive the whole block ledger from the source with the same parser (`block_parser`, `PRD_BLOCK_SOURCE_MISMATCH`). A ledger pruned before compilation no longer passes: binding the index to the plan is not provenance. Relabeling the index `schema_version:"1.0"` does not disable it (`PRD_INDEX_VERSION` for a 1.0 index carrying 1.1 fields; source provenance runs for every schema), and deleting `blocks`/`prd.path` fails for a non-legacy package (`PRD_BLOCK_SOURCE_MISMATCH`/`PRD_SOURCE_MISSING`). `PRD_SOURCE_OUTSIDE` keeps the executable source inside the package root; block/statement `text`, `text_truncated`, `source_locator` and statement pointers are rechecked against the source block, not only the hash.
- **Structure is not a requirement**: same-line `作者：…，业务说明。` and `参见：附录 A，业务说明。` now stay `UNCLASSIFIED` (the whole line must be a value or a pure pointer); horizontal rules (`=====`, `---`, `***`, `___`) are `STRUCTURAL_MARKDOWN`; 1-3-space ATX headings are real sections. `processed_ranges` records per-section `section_ids` and `digest`; sections carry `sha256`, and both gates re-hash every range and require it to name exactly the sections it covers (`PRD_PROCESSED_RANGE_MISMATCH`).
- **Closure**: `build_plan`/`onepack` require one statement block per statement (`PRD_BLOCK_ONE_TO_ONE`), the parser identity (`PRD_BLOCK_PARSER`), and explicit `MUST/SHOULD/COULD` exclusion owner/decision. A PRD with no business statement fails the builder unless an `empty_review` owner/reason is recorded; `empty_review` is an intake record for a non-executable PRD, so `build_plan`/`onepack` still require at least one business statement.
- **Schema**: PRD index 1.1 (`block_parser`, `empty_review`); a 1.0 index remains readable as legacy with P2 `PRD_BLOCK_LEDGER_MISSING`/`PRD_SOURCE_MISSING` only for a legacy plan, and is not provenance. The v4 PRD preview yields 6332 blocks / 5664 statements (613 MUST, 5048 UNCLASSIFIED, 668 explicit exclusions) — the real review burden, not a silent subset.
- **Release hygiene**: the template `MANIFEST.sha256` is regenerated and checked by the harness.
- **Tests**: 315/315 PASS, including module self-tests for PRD index/plan/domain/code index/model, plain-prose no-drop, metadata exclusion, digest, block accounting, same-line metadata/reference prose, structural Markdown, pre-compilation pruning, schema-downgrade refusal, text/source-locator spoofing, processed-range digests, parser identity, outside source, one-to-one blocks, empty review, template manifest, and the full R2 suite.

## v5.15.0 R2: Task lifecycle, host evidence and evidence-bound CLOSED

- **Task DONE has one legal entry**: `onepack run task-done --task <id> --write` re-derives `execution_gate.check_task` against the RUN candidate/commit: TDD RED/GREEN/REFACTOR identity, formal test/acceptance evidence, required artifacts, coverage and same-candidate A/B review. It writes the Task identity (`candidate_tree`, `commit_sha`, `commit_tree`, `commit_candidate`, `evidence_refs`) and `EXECUTION/GATES/TASK-<id>.json`. Hand-edited TASKS status no longer opens close.
- **Review host attestation**: `run review` records `context_id`, `reviewer_role` and `host_call_ref`; A/B contexts must differ. A Task without an explicit `REVIEW_RECEIPTS.json` derives its review from the RUN's A/B PASS on the same candidate, avoiding a mechanically stacked second review pair.
- **Per-Task implementation scope**: `run freeze` requires each member Task to have an admitted delta under its own `write_paths`/`test_paths` (`RUN_TASK_SCOPE_UNTOUCHED`); a README for one Task cannot stand in for another Task's implementation. `--adopt-baseline` claims pre-existing paths per Task.
- **Evidence-bound close**: `run close` reuses `evidence_check`, `review_check`, `execution_gate` and `verify_work`, verifies every Task DONE receipt (binding, `task_record_digest`, per-Task evidence/gate/coverage digests, no drift), derives START commit/tree/candidate and `commit_scope=START`, and requires the START integration gate (case = `integration_acceptance_id`, required artifacts, resolvable `case_run_refs`), plan membership equality, `stage_review_mode`, and A/B/stage reviews. It writes `EXECUTION/GATES/START-<id>.json`; `CLOSED` now requires `closure_basis=EXECUTION_EVIDENCE`. `onepack verify` rechecks all CLOSED receipts/digests/START binding and live plan/runtime/worktree drift.
- **Plan authority**: START/Task membership and requirements come from `construction/effective-plan.json`; the type plan is bound to `ONEPACK_PLAN.json` (`PLAN_CONTENT_DRIFT`), and acceptance/coverage structure to the execution ledgers (`PLAN_ACCEPTANCE_DRIFT`/`PLAN_COVERAGE_DRIFT`). TASKS can no longer hide a Task, delete `acceptance_ids`/`quality_selection`/`review_roles`, or redirect a scope; `RUN_TASK_SET_MISMATCH`/`TASK_PLAN_FIELD_DRIFT` catch it.
- **Receipts/runtime**: each Task receipt binds only its own evidence, gates and coverage, so sequential `task-done` stays valid; `verify` rechecks Task/START receipt gate results, candidate/commit binding, close-gate digest/file hash, `runtime_actual`, build inputs and the live worktree. Rebuilding an executed package is refused (`BUILD_EXECUTED_PACKAGE`), including ADMITTED; an evidenced CLOSED package is never rebuildable; `--allow-executed-rebuild` is limited to an exact pre-R2 six-module runtime contract or a package with no recorded START close gates; pre-R2 COMMITTED claims first. START close gates bind per-START Task receipts/integration evidence and are rechecked across all STARTs.
- **Migration/packaging**: pre-R2 `CLOSED` can be labeled `CLOSED_LEGACY`/`LEGACY_CLAIM`; `CLOSED_CLAIMED` can be upgraded, aborted, or archived (`run archive`) before a rebuild; old chain receipts are P2 `CHAIN_RECEIPT_LEGACY` instead of hard failure; `chain recover` refuses claimed/legacy runs. `build_onepack` copies every runtime module into `checks/` and validates that runner; `review_check` fails malformed input; path-like artifacts must exist.
- **Honest claim path**: `run close --claim-only --reason <...>` writes `CLOSED_CLAIMED`/`closure_basis=PACKAGE_CLAIM`, does not advance `state/STATE.json`, and `chain advance/resume` refuses it (`CHAIN_CLOSURE_NOT_EVIDENCED`). Chain receipts carry `closure_basis` and are revalidated. A claimed close can later be upgraded with evidence (`task-done` + evidence-bound `close`) or aborted (`run abort` resets the START to PLANNED for a fresh RUN).
- **Gate contract**: `execution_gate` accepts `commit_candidate` (RUN manifest identity) separately from the git tree and supports `commit_scope=START`; `evidence_check`/`review_check`/`verify_work` expose reusable validators used by the coordinator. The runtime contract now binds those four modules too, so rebuild generated packages (`RUNTIME_CONTRACT_INCOMPLETE` until then).
- **Tests**: 301/301 PASS, including the N01 repro (scope-untouched freeze, hand-set DONE/membership/integration-evidence/acceptance-drift close refusal), task-done ordering/dependency/sequential flow, targeted receipt tampering and gate tampering, forged CLOSED, claim-only/upgrade/abort/legacy relabel, plan-scope drift, glob scopes, missing artifacts, runtime swap, executed-rebuild refusal, checks/ runner, idempotent close and a two-START evidence-bound chain.

## v5.14.0 R1/R3a: uniform admission, rework and TDD identity

- **Single admission**: `run begin/freeze/review/commit/close`, `dispatch` now share `action_admission` (scope/revocation/expiry/plan digest) and refuse a PAUSED/STOPPED chain; `rework` is allowed on a paused chain, blocked on STOPPED; `abort` remains available as a safety stop. Dispatch no longer uses the weaker inline authorization copy.
- **Baseline policy**: `run begin` rejects a dirty baseline (`RUN_BASELINE_DIRTY`) unless `--adopt-existing`; adoption also accepts manifest-only drift with `manifest_drift_adopted` recorded (a tracked modified file still requires a later `build_manifest.py`). `run freeze` requires a post-admission delta (`RUN_NO_ADMITTED_DELTA`) unless the adopted baseline is explicitly claimed with `--adopt-baseline`. `admitted_delta` is recorded.
- **Rework/abort**: `run rework` clears rejected reviews/candidate and returns to ADMITTED with history; `run abort` ends an ADMITTED/FROZEN run and pauses a running chain. `chain_resume` refuses FROZEN+REJECT (`RUN_REWORK_REQUIRED`).
- **Concurrency/state**: all mutating `run`/`chain` CLI actions take an exclusive `state/COORDINATOR.lock` (legacy `state/RUN.lock` still returns RUN_BUSY); RUN/CHAIN carry a monotonic `revision`; chain start does not double as resume.
- **TDD identity**: RED must be a pre-implementation candidate distinct from final; GREEN/REFACTOR must equal final; optional `test_code_sha256` must match RED. The execution fixture uses a real pre-implementation RED tree.
- **Chain stop/abort**: `run abort` records `ABORTED` (allowed chain stop reason) and pauses a running chain; `chain stop` aborts an ADMITTED/FROZEN RUN first and refuses a COMMITTED RUN (`CHAIN_STOP_COMMITTED_RUN`), so STOPPED never coexists with an active RUN.
- **Tests**: 265/265 PASS, including revoked/paused freeze, dispatch revoked, dirty/manifest baseline adoption, rework, paused-rework-resume, abort, chain abort/stop-active, TDD RED=final and chain lock negatives.

## v5.13.0 Continuous chain runner

- **`onepack chain`**: `plan/validate`, `start`, `advance`, `pause`, `stop`, `status`. `construction/CHAIN_PLAN.json` must be user `APPROVED` with approver/time, every plan START in order, exact `max_starts`, attempts/deadline budget, `default=DENY` high-risk with forbidden release/payment/irreversible-migration, the full STOP condition set, and a GRANTED authorization covering all chain starts/digest.
- **State**: `EXECUTION/CHAIN.json` records chain id/plan digest/status/completed/current/attempts/stop reason. `start` admits the first START through the coordinator; `advance` requires the current RUN CLOSED, records completion, checks deadline/budget/verify, and admits the next START. `pause`/`stop` are explicit; STOP reasons include budget, deadline, verify, high risk, review, cognition and user stop.
- **Boundary**: `advance` admits the next START but does not write product code or run tests; the agent/host still implements each START. A chain cannot start without a user-approved plan and authorization scope.
- **Integrity**: chain state is verified (`CHAIN_STATE_INVALID`) for ordered completed prefix, plan digest, per-START run/commit evidence, current RUN match, attempts and stop reasons; `advance` records run evidence and propagates write-time admission errors instead of leaving a phantom advance; `resume` recovers PAUSED chains; approval time/approver and authorization expiry/revocation are validated; `chain --check`/malformed states fail structurally.
- **Recovery/integrity**: `chain recover` adopts a RUN with missing/old CHAIN state when history is unambiguous and refuses gaps without evidence; resume handles a CLOSED current RUN; revoked/expired authorization and `revoked_at` block admission and `chain plan`; chain starts must match the approved plan; each completed START has a `CHAIN_RUNS/<start>.json` receipt whose hash/start/run/commit/candidate must match the chain row, and the commit must exist when git is present; malformed starts/completed fail structurally.
- **Integrity**: run receipts are validated against every chain row (path/hash/start/run/commit/candidate/status), `COMPLETE`/`STOPPED` chains cannot have an active RUN, and recovery rejects wrong starts/malformed receipts.
- **Recovery**: `chain_recover` revalidates existing receipts and commit existence before adopting completed STARTs, and refuses malformed receipts rather than writing an invalid state.
- **Tests**: 252/252 PASS, including full chain start → run lifecycle → close → advance, forged COMPLETE, fake runs/real unrelated commit, expired/revoked authorization, pause/resume, crash recovery, malformed/wrong-starts receipts.

## v5.12.0 Domain pack draft compiler

- **build_domains.py**: renders DRAFT domain packs from reviewed MODEL + ONEPACK_PLAN + `construction/DOMAIN_MAPPING.json`: README, acceptance.md/json, entities.json, read_models.json, events.ts, permissions.yaml, openapi.yaml, manifest.json with file hashes. Endpoints carry owner task, source statements, permission, business object, transaction and write authority; objects/transactions are partitioned exactly once; uncovered statements fail.
- **Registry/views**: merges `CURRENT_SPEC/CONTRACT_REGISTRY.json` DOMAIN_PACK entries, `EXECUTION/TRACEABILITY.json` task contract files and an honest `EXECUTION/DOMAIN_REVIEWS.json` ledger with `NOT_REVIEWED`. It never writes REVIEW_A/B or a PASS verdict; the domain gate stays FAIL until two independent reviews exist.
- **Safety/partition**: duplicate MODEL/plane IDs, invalid domain IDs, duplicate method+path, cross-domain objects/tasks, endpoint owners outside the domain, unknown/other-task statements, unassigned Tasks and uncovered statements fail; internal/non-HTTP transactions are explicit; reviewed packs require `--force`; pack and domains-root symlinks/out-of-root paths rejected; writes are staged with rollback; trace refs use the trailing slash expected by audit. Acceptance gates with empty oracle/command fail; YAML scalars are JSON-quoted; non-domain-Task statements must be explicitly declared.
- **Tests**: 243/243 PASS, including draft generation, manifest hash verification, `--check`, and an audit confirming the draft fails only on missing independent reviews/ownership rather than malformed packs.

## v5.11.0 Code cognition index

- **build_code_index.py**: scans the package worktree (excluding `.git/node_modules/dist/build/state/evidence/EXECUTION/CURRENT_SPEC`), records file path/language/sha256/bytes/lines, symbols (Python AST; Go/Rust/JVM/Ruby/PHP/TS-JS patterns), imports, test and entrypoint flags, and a deterministic digest. `--write/--check/--self-test` are atomic and idempotent.
- **code-brief**: `onepack cognition code-brief --start START_00` projects the START brief plus only the indexed files inside the START's Task write/test scopes, with `cognition-code/v1`, `scope: CODE`, code index digest and per-file F/R/A/S. A missing index yields `code_status: NOT_INDEXED`; an empty scope yields an explicit `CODE:none`.
- **Integrity**: roots must resolve inside the package; symlinks, binary/null-byte files, invalid UTF-8 and read errors are skipped; Python symbols include nested/class members; TS/JS symbols use comment/string-stripped text; caps report `symbols_total`/`imports_total`; test/entrypoint heuristics use path segments and real `__main__` patterns.
- **Staleness**: `onepack verify` validates `CODE_COGNITION.json` digest/paths/current hashes (`CODE_INDEX_INVALID`/`CODE_INDEX_STALE`/`CODE_INDEX_UNSAFE_PATH`); package and code briefs refuse a stale or tampered index; empty Task scope yields an explicit `CODE:none`; package briefs include CODE objects. Code-brief rejects unsafe scopes and duplicate paths.
- **Extraction fixes**: any null byte skips the file; TS/JS imports ignore comments; Java/Kotlin/Rust/Ruby/PHP modifiers (`public static class`, `data class`, `pub(crate) fn`, `def self.x`, `public static function`) are recognised; Python syntax errors are recorded as `parse_error`; `test_*.py`/`*_test.py` and `main.go` flags are handled; package runtime `scripts/`/`checks/` are excluded from the default index.
- **Boundary**: this is an index/projection, not a test runner or a code-quality oracle; it does not create code receipts or gate execution.
- **Tests**: 241/241 PASS, including code index scanning/exclusions/symbols/imports/tests, idempotent `--check`, code-brief scoping, stale-index, outside-root and package integration.

## v5.10.0 Execution coordinator

- **`onepack run`**: `begin` → `freeze` → `review` → `commit` → `close`, plus `status`, with a single `state/RUN.json`. `begin` requires a current START, a GRANTED authorization bound to the plan, legal/cognition gates, a package verify PASS/WARN, and legacy approval where applicable.
- **Candidate identity**: `git HEAD/tree + worktree manifest (changed/untracked/deleted files with content digests, repo-root and package-relative paths, rename-aware) + build-input digest + runtime contract hashes`. Freeze rejects empty runs and paths outside the START's Task write/test scopes.
- **A/B review**: two distinct roles and reviewer contexts, bound to the frozen candidate digest; commit requires both PASS.
- **Commit**: requires the recorded SHA to be HEAD, a new descendant of the admitted baseline, unchanged build inputs/runtime, the exact frozen path set, and every frozen path to exist in the commit with the same blob content. Supersets, omissions, wrong-parent commits and post-freeze changes fail.
- **Close**: requires HEAD still at the committed SHA, build inputs/runtime unchanged, the live worktree equal to the frozen candidate, every member Task DONE with its own acceptance gate PASS, then closes the START, advances `state/STATE.json`, updates both handoff JSON views, `HANDOFF.md` and `EXECUTION/RUN_STATE.json`, records TASKS/ACCEPTANCE digests, and re-runs verify with rollback on failure.
- **Verify**: `check_run_state` validates status/start/candidate digest/A-B reviews/commit binding, commit existence/tree/ancestry and frozen path set; forged RUN candidates/commits fail `RUN_CANDIDATE_INVALID`/`RUN_COMMIT_INVALID`.
- **Concurrency**: `run begin` takes an exclusive `state/RUN.lock`; parallel admissions serialize or return `RUN_BUSY`.
- **Boundary**: `start`/`dispatch` remain context/intent projections; recorded execution must go through `run`. `TASKS`/`ACCEPTANCE` statuses are the package's claim — the coordinator binds and digests them, but does not execute tests; external evidence remains the host's responsibility.
- **Tests**: 236/236 PASS, including full lifecycle, active-run, review-incomplete, reviewer-independence, no-implementation, out-of-scope, candidate-changed, close-before-commit, forged-state/commit, evidence-drift and acceptance-not-passed negatives.

## v5.9.0 Whole-package cognition

- **Package brief**: `cognition package-brief` projects the whole package (PACKAGE + every START + every Task + every MODEL entry + shared contracts) as `cognition-package/v1`, with `scope: PACKAGE` and a digest. It refuses a stale/invalid MODEL index and a tampered runtime.
- **Package challenge/attest**: `package-challenge` and `package-attest` use the canonical sample, digest and answer checks; receipts use `start_id: PACKAGE`, are stored separately (`package-challenge.json`, `package-attest-*.json`) and are visible in `cognition status`.
- **Optional gate**: `COGNITION_CONTRACT.package_required=true` makes `start`/`dispatch` require a valid package receipt in addition to the START receipt; `build_onepack` emits the flag from the plan's cognition declaration (default false).
- **START receipt compatibility**: `check_cognition` now binds PACKAGE receipts to the current package brief; package receipts are not reported as unknown STARTs.
- **Integrity fixes**: answers files confined to the package; challenge IDs path-safe; challenge `brief_sha256`, `brief_digest` and `plan_digest` must match the current brief before attest; PACKAGE is a reserved START id in `build_plan`/`build_onepack`/`onepack`; shared `CONTRACT_REGISTRY` entries are included with missing/unsafe paths visible; duplicate model IDs fail both package and START briefs; receipts carry `scope` and are capped per START/PACKAGE (50) so unrelated receipts cannot evict a valid one; package `R`/`A` and Task path lists are no longer truncated at 6.
- **Tests**: 224/224 PASS, including package brief, package gate (missing → present), package status, answers-path/attestation-ID/brief-sha negatives, and the runtime/model tamper checks.

## v5.8.0 PRD ledger + MODEL-bound plan compiler

- **build_prd_index.py**: freezes every PRD line into `EXECUTION/PRD_INDEX.json` with sections, processed ranges, stable statement IDs, source locators and a review queue. Conservative auto-classification: only 必须/不得/禁止/严禁/应当/不允许/不应/不可以 and must/shall/prohibited/forbidden/not allowed become MUST; 应该/should become SHOULD; may/could/optional become COULD. 建议/可以/不能/不可/无需/需要/须/required and negated required stay `UNCLASSIFIED`/`REVIEW_REQUIRED`. Handles BOM, CRLF, fences, indented code, comments, table headers, setext headings; assignments are validated; writes are atomic; outside-root paths require opt-in.
- **build_plan.py**: compiles a reviewed MODEL + PRD ledger + `construction/PLAN_MAPPING.json` into `ONEPACK_PLAN.json`. It derives business_object/transaction_boundary/observable_readback/model_refs/coverage from MODEL transactions and binds every statement to its Task/case; it never invents paths, commands, oracles, Tasks or acceptance cases. Rejects duplicate/unknown transactions, multi-START ownership, ghost model refs, case/owner mismatches, provider reciprocity gaps, unsafe/protected/symlink paths, invalid classes, duplicate statements/cases, unassigned normative statements and type-lax inputs. Writes atomically and marks the output `PLAN_BINDING_ONLY`, `executable:false`, `package_verify_required:true`.
- **Pass-through allowlist**: only semantic decision fields (provider/deployment/capability/release/UX/system gates/journeys/ledger/decisions path/shape) pass from the mapping. Control/evidence keys (`legacy`, `_template`, `quality_autofill`, `semantic_planning`, `cognition_contract`, `runner_contract`, `plan_migration`, `plan_decisions`) and unknown fields fail `PLAN_CONTROL_FIELD_FORBIDDEN`/`PLAN_UNKNOWN_FIELD`; `plan_decisions_path` must stay inside the package, and `onepack`/`team_audit` now confine it too. Every statement (including NON_GOAL/OPEN) needs a Task and a case.
- **Control boundary**: `build_onepack` always enables cognition and clamps thresholds (challenge_size ≥10, pass ≥80, misses ≤1, core-F ≥0.6); `quality_autofill` is honored only for `legacy:true` plans. A `legacy:true` plan is executable only with an explicit `construction/LEGACY_EXECUTION_APPROVAL.json` bound to the raw plan digest and START; otherwise `start`/`dispatch` fail `LEGACY_EXECUTION_NOT_APPROVED`.
- **Honest boundary**: compile success proves model/PRD binding only; the plan still requires `build_onepack` + `onepack verify` and the mapping's semantic decisions (quality, E2E, provider/deployment/release, owner ledger, domains).
- **Tests**: 218/218 PASS, including new `build_prd_index` and `build_plan` self-tests and the `prd-index:write-check-assign` integration step.

## v5.7.0 MODEL FRAS cognition index

- **MODEL FRAS**: objects now require `responsibility` + `relations`; transactions require `responsibility`; pages require `objects` + `readback`; providers require `responsibility` + `consumers` + `operations`.
- **model_index.py**: deterministically renders `MODEL/COGNITION.json`/`.md` with F/R/A/S, `source_digest`, `index_digest`, status and counts. Model changes without regeneration are `STALE`.
- **model_check.py**: requires every object/transaction/page/provider to have an index entry and non-empty F/R/A/S; missing/stale index is P1.
- **onepack cognition**: `cognition brief` includes referenced MODEL entries and binds `model_index_digest`; receipts and `COGNITION_CONTRACT` carry the model digest, so model changes invalidate old receipts.
- **Gate binding**: generated packages carry `EXECUTION/MODEL_CHECK_CONTRACT.json` (model_check/model_index hashes) and `EXECUTION/RUNTIME_CONTRACT.json` (runner/cognition/model/quality/team_audit hashes). Missing contracts, missing checker hashes, or byte drift are P1; `model_required=false` no longer skips a present `MODEL/`.
- **Brief integrity**: `cognition brief` refuses to project a `STALE`/`INVALID` `MODEL/COGNITION.json`; `index_ref` resolves `MODEL/COGNITION.json#<entry_id>` and unknown refs fail admission.
- **Receipt integrity**: stored index entries are re-hashed, duplicate challenge IDs rejected, attestation paths confined to the package, and non-finite/overflowing contract or receipt numbers fall back safely instead of crashing.
- **Team audit**: `AUDIT_PLAN.checker_sha256` is mandatory; the live run must match the stored plan digest and receipt digests; an untrusted checker is never executed, and `team_audit` is no longer imported at runner startup.
- **Generated marker**: `generated` is sticky across `ONEPACK_PLAN.json` removal and schema edits (runtime/model contracts and plan digests in the effective plan, `state/STATE.json` or `EXECUTION/STATE.json` also prove generation), so strict checks cannot be downgraded to legacy. A plan with no proof is reported as `PACKAGE_GENERATION_UNPROVEN`; `start`/`dispatch` refuse all legacy/effective-plan/ledger execution with `LEGACY_PACKAGE_NOT_EXECUTABLE` until the package is rebuilt or migrated. `LEGACY_MIGRATION.json` is a draft, not an execution license.
- **Brief runtime**: `cognition brief` verifies all six bound runtime modules before building; a stubbed `model_index.py` fails `RUNTIME_TAMPERED` instead of printing poisoned entries. MODEL checker contracts with omitted hash keys fail `MODEL_CHECK_CONTRACT_INCOMPLETE`.
- **Challenge integrity**: `attest` verifies the challenge digest and requires the canonical sample for the current brief; substituted or hand-picked challenges fail `COGNITION_CHALLENGE_DIGEST`/`COGNITION_CHALLENGE_SAMPLE`. `cognition challenge --write` recomputes the digest after adding `brief_path`, so printed and stored challenges are identical and attestable.
- **Crash hardening**: scalar MODEL list fields, non-object contracts, non-dict or invalid team-audit counts, empty gate stdout, malformed challenge inputs and duplicate challenge objects return structured findings; `attest` rejects duplicates before writing a receipt. `model_check` now reports `MODEL_FIELD_TYPE` instead of crashing, and the model/domain gates treat empty or non-structured checker output as `*_GATE_UNREADABLE`.
- **Docs/schemas**: model-first reference, package model, and `templates/model/*.schema.json` updated.
- **Tests**: 215/215 PASS, including model_index self-test, model_check FRAS/index coverage, runtime-tamper, unbound team-audit checker, full marker strip, effective-plan deletion, legacy migration non-license, incomplete MODEL contract, scalar MODEL fields/checker crash, stale-index brief, absolute attestation, Infinity receipt/counts, duplicate-challenge, challenge-substitution and challenge-write-digest negatives.

## v5.6.0 Model-first construction

- **MODEL/ contract**: commerce/hardened packages must provide `MODEL/objects.json`, `transactions.json`, `roles.json`, `journeys.json`, `pages.json`, `providers.json`, `ledger.json` before plan/domain generation.
- **model_check.py**: validates required files, object fields/states/commands/read models/invariants, transaction objects/commands/readback/idempotency/failure cases, roles/journeys/pages/providers/ledger references, and rejects template object fields.
- **onepack**: new `MODEL_MISSING` / `MODEL_GATE_FAILED` / `MODEL_GATE_LIMITATIONS`; commerce/hardened package cannot verify without a reviewed model.
- **build_onepack**: copies `model_check.py` into `scripts/` and `checks/`.
- **Docs**: `references/model-first-construction.md`; SKILL.md main chain now starts with PRD intake → MODEL → plan/domains.
- **Tests**: 186/186 PASS, including model_check self-test and a commerce package without MODEL failing closed.

## v5.5.0 Anti-mechanical construction gate

- **Audit-driven upgrade**: independent and third-party audits of `private-commerce-v3` found 112/117 entities with one five-field template, per-Task `execute/read` APIs, 37 Tasks with exactly 80 statements, 41 UI Tasks compressed into 8 routes, and 5,664 template oracles.
- **Domain gate**: `audit_domains.py` now rejects per-Task entities (`DOMAIN_ENTITY_PER_TASK`), field-set templates (`DOMAIN_ENTITY_TEMPLATE`), per-Task API shells (`DOMAIN_API_TASK_SHELL`) and template acceptance (`DOMAIN_ACCEPTANCE_TEMPLATE`).
- **onepack**: new `check_construction_semantics` rejects entity/API/acceptance templates, count slicing, large Tasks without `business_object`/`transaction_boundary`/`observable_readback`, UI route compression/catch-alls, missing AGENTS/CLAUDE/SPEC_POINTER, and FAIL gates with empty/stale handoff blockers.
- **Package entry**: `build_onepack` now emits `AGENTS.md`, `CLAUDE.md` and `SPEC_POINTER.json` so a cold unzip has an entry point and spec digest pointer.
- **Spec**: `references/anti-mechanical-construction.md` defines the positive contract shape and error codes.
- **Tests**: 184/184 PASS, including a mechanical-pack negative (`DOMAIN_ENTITY_PER_TASK`, `DOMAIN_ACCEPTANCE_TEMPLATE`, `DOMAIN_API_TASK_SHELL`) and package-entry generation.

## v5.4.0 Cognition gate (AOCI-CODE adapted)

- **Studied**: cloned and read `aoci-spec/aoci-code` v0.2.0-rc4 (Go CLI + nine-tool MCP server), including Whole-Index/Volumes, FRAS, Managed Scope, Overview/Attestation, refresh generation, capacity stop, Maintain and authority boundaries. See `references/cognition-gate.md`.
- **Cognition brief**: `build_onepack` now emits `EXECUTION/COGNITION_CONTRACT.json`; `onepack cognition brief` derives a scoped F/R/A/S projection from the effective plan, Task capsules, Acceptance and contracts. It is explicitly `DERIVED_PROJECTION_NOT_SOURCE`, not a second truth.
- **Challenge/attestation**: `cognition challenge` samples 10 objects; `cognition attest` grades core-F with Jaccard ≥ 0.6, requires 80% pass and at most one identity miss, and writes a receipt bound to `plan_digest + brief_digest + challenge_digest + brief_sha256`.
- **Gate**: `start`/`dispatch` require a `RELIABLE` receipt for the current brief. Missing/stale receipts fail with `COGNITION_RECEIPT_MISSING`/`COGNITION_RECEIPT_STALE`; `--force` remains preview-only.
- **Compaction/handoff**: handoff may carry receipt identity and `cognition_reload_required=true` only; carrying brief/index bodies is P1. A compacted session must reload and re-attest.
- **One runner**: when an older package still has `checks/`, `build_onepack` syncs the runtime runner/cognition/quality/audit scripts there too, so `checks/onepack.py` cannot silently run a weaker gate than `scripts/onepack.py`.
- **Verify**: cognition contract must bind the current plan; stale/unknown/invalid receipts are P2; empty briefs and stale contracts are P1.
- **Tests**: 182/182 PASS, including missing-contract/missing-receipt negatives, CLI brief/challenge/attest, receipt-opens-start and stale-receipt negative.

## v5.3.12 Semantic owner ledger is a blocking artifact

- **Semantic owner ledger**: commerce/hardened packages must provide `EXECUTION/SEMANTIC_OWNERS.json` with one reviewed owner decision per PRD statement (owner Task, rationale, locator, independent reviewer, plan digest).
- **Catch-all guard**: a Task owning >120 statements or spanning >4 PRD chapters must declare at least two owner clusters and `SPLIT_CANDIDATE|JUSTIFIED_MONOLITH`; otherwise P1.
- **Domain freshness**: commerce packages must carry domain packs and each pack's `source_digest` must match the current `EXECUTION/PRD_INDEX.json`.
- **onepack**: `verify` now rejects missing/stale/mismatched owner ledgers, thin rationales, undeclared catch-all Tasks, missing commerce domain packs and stale pack digests.
- **Tests**: 176/176 PASS, including missing ledger, reviewed ledger, catch-all negative and the existing domain/release/auth negatives.

## v5.3.11 Domain gate enforcement and fail-closed verifiers

- **onepack**: a package carrying `CURRENT_SPEC/domains/*/manifest.json` now runs the live `audit_domains.py --no-legacy --deep` gate in `onepack verify`; domain FAIL blocks the package, domain WARN is P2. This closes the gap where domain P1s could coexist with an onepack PASS.
- **release_check**: missing effective plan, unresolved stage evidence, unapproved/mismatched authorization, simulated/unverified core Providers and missing probe receipts now fail closed; production smoke is post-release and not required for GO.
- **dispatch authorization**: `onepack dispatch` now requires a schema-valid GRANTED authorization bound to the current plan/package digest and START.
- **domain/docs**: package model and SKILL entry document the domain gate; review/packet/hardening/system-gate fixes from the v5.3.10 audit are regression-tested.
- **tests**: 173/173 PASS, including domain-gate negative, authorization-invalid dispatch, release-check missing-plan negative and audit packet digest.

## v5.3.10 Remaining static closure: migration evidence and effective content

- **Migration**: real Task signature diff, exact added/modified/removed/preserved IDs, affected evidence, and approved `approval_ref`; preserved Task/Commit/Acceptance/Coverage evidence survives rebuild. Added regression.
- **Effective plan**: content digest excluding mutable execution fields detects hand-edited compiled plan content.
- **State views**: HANDOFF/RUN_STATE current/auth/product drift is checked; RUN_STATE/authorization are kept in sync.
- **Release**: core Provider cannot be `NOT_CONFIGURED/FAILED` at GO.
- **UX**: package-stage UX_GATES PASS/AGENT_REVIEWED/MANUAL is premature P1; DESIGN_PASS requires locator/digest.
- **Tests**: schema instance checks, exact expected step manifest, required-step/duplicate guards, migration preservation.
- **Regression**: 168 steps PASS.

## v5.3.9 Remaining static closure: migration, content and test manifest

- **Migration**: plan migrations require a real Task signature diff, exact `added/modified/removed/preserved_task_ids`, affected evidence for modified/removed Tasks, and an approved `approval_ref` bound to the prior digest. Same-plan/migration rebuild preserves execution evidence only for preserved Task IDs.
- **Effective plan**: a content digest covers the compiled plan (excluding mutable execution fields); hand-edited Task/acceptance plan data is detected.
- **State views**: HANDOFF/RUN_STATE current pointers, authorization status and product status must agree with `state/STATE.json`; HANDOFF.md drift is visible.
- **Release**: core Providers cannot remain `NOT_CONFIGURED/FAILED` at GO; stage/provider evidence still required.
- **UX**: package-stage UX_GATES may only be `NOT_RUN/BLOCKED`; any PASS/AGENT_REVIEWED/MANUAL is premature and P1.
- **Tests**: schema instances for UX_GATES/RELEASE, `expected_steps.json`, exact step-set/duplicate checks, and regression for audit receipts/secret/migration.
- **Regression**: 167 steps PASS.

## v5.3.8 Audit closure: receipts, hardening, rebuild and release views

- **P0 team audit**: `onepack` now requires `AUDIT_PLAN.json` and every role receipt, verifies receipt role/plan digest/principal/host ref, and rejects missing receipts; a bare mutable gate is no longer sufficient.
- **Hardening default**: new generated packages default to `hardening=true`; only explicit `legacy=true` keeps the old read-only path. `onepack` rejects generated packages with hardening disabled.
- **Rebuild**: same-plan `build_onepack --write` preserves DELIVERY_HANDOFFS, JOURNEYS, SHAPE, DEPLOYMENT_INVENTORY, DEPLOYMENT_REVIEWS and TEST_OWNERSHIP; execution evidence is no longer reset.
- **Release contract**: derived from deployment stages instead of hardcoded `SYS-G-RELEASE/G-PROD`; producer/order/production gate refs are checked; N/A deployment gets an explicit N/A contract.
- **Release GO**: `onepack` invokes `release_check`; GO must have stage evidence and provider receipts. `release_check` now accepts minimal NO_GO records.
- **System/eligibility**: deployment REQUIRED without system gates is P1; eligible/blocked views normalize `START_xx_CLOSE` and exclude closed STARTs.
- **Security**: raw `api_key/secret/token/password/credential` values in the plan are rejected before generation; secret refs remain allowed.
- **Delivery**: IMPLEMENTED handoff pages must have existing UI files/consumer tests and non-placeholder API refs.
- **Regression**: 165 steps PASS.

## v5.3.7 Precise negative findings

- Converted 40 exact `onepack` negative assertions from substring checks to parsed `(code, severity)` checks via `has_finding`.
- Command-level negatives (build/execution/release/team audit) remain exact error-message checks because those outputs carry errors, not finding severities.
- Regression: 162 steps PASS.

## v5.3.6 Decision anchors, conditional status and stronger negative assertions

- **PLAN_DECISIONS**: hardened logs need a `DEC-xxx`/`Decision:` record and a PRD section/line/statement anchor; missing anchors are P1. The file digest remains bound to the team audit gate.
- **CONDITIONAL quality**: execution gates require `trigger_status`; `TRIGGERED` requires case IDs and matching evidence.
- **Negative tests**: key P1/P2 negatives now assert `(code, severity)` from parsed findings, not only substring presence.
- **Regression**: 162 steps PASS.

## v5.3.5 Release-stage and conditional quality closure

- **Release stages**: a GO record for a deployment contract with `required_stages` must include per-stage `verdict=PASS`, `evidence_ref` and the same artifact digest; enabled LIVE providers need a release provider receipt. Missing stage evidence is a release-check failure.
- **Conditional quality**: `CONDITIONAL` quality with `trigger_status=TRIGGERED` must have case IDs and matching evidence; a missing trigger is an execution-gate error.
- **G6**: UI execution requires G6 as well as G7/V15.
- **Regression**: 162 steps PASS.

## v5.3.4 Remaining audit follow-up: START dependencies, G6, decisions and delivery handoffs

- **START_CLOSE dependencies**: `legal_gate` and state eligibility normalize `START_xx_CLOSE` to `START_xx`; verify/start now agree.
- **Execution UX**: G6 is required together with G7/V15 for UI Tasks; G6/G7/V15 need `AGENT_REVIEWED`, independent reviewer role, real evidence and a current UX gate digest.
- **PLAN_DECISIONS**: the decision file digest is included in `AUDIT_PLAN`/`TEAM_AUDIT_GATE`; changing decisions stales the audit. Non-empty but unanchored decision text is P2.
- **Delivery handoffs**: `DELIVERY_HANDOFFS` is generated from the plan and checked per UI route; missing page→owner→UI/API/test binding is P1.
- **Regression**: 160 steps PASS.

## v5.3.3 Full audit follow-up: identity, admission and UI execution truth

- **Plan identity**: `onepack` recomputes `plan_digest` from canonical `ONEPACK_PLAN.json`; state/authorization/START/TASK ledgers carry the digest. Hand-edited digest is P1.
- **Team audit admission**: `onepack` recomputes required roles from the current plan and rejects gate-role mismatch, zero roles/no coverage, duplicate `principal_id`, duplicate host refs, stale scopes.
- **Derived contracts**: missing UX/UI/DATA/CAPABILITY contract views are P1; all five views are drift-checked.
- **Provider truth**: LIVE requires successful probe/readback with PASS/SUCCESS result; missing/failed receipt is P1; top-level vs deployment provider field conflicts are P1; empty provider list still checks Task references.
- **UX truth**: unified `is_ui_task` across quality/E2E/team audit/execution; non-hardened UI package is P1; DESIGN_PASS needs a real locator/digest; decision refs cannot self-reference; artifact/runtime evidence must resolve; G7/V15 require independent REVIEWER_AGENT/VISION_AGENT evidence, no builder/self/user review, and fresh plan digest.
- **Execution state**: same-plan rebuild preserves HANDOFF/RUN_STATE evidence, authorization, task/START status, acceptance/coverage and recomputes eligibility; changed plan marks old UX gates `REVERIFY_REQUIRED`.
- **Ownership/quality**: TEST_OWNERSHIP is reconciled in both directions (rows vs Task paths, all consumers); REQUIRED quality must have case IDs and matching evidence; `--check` no longer writes PRD_INDEX/contract registry.
- **Harness**: verify_skill fails on SKIP, fewer than 160 steps, or positive package verdicts with P0/P1; delivery/deployment fixtures run team audit.
- **Regression**: 160 steps PASS.

## v5.3.2 Partial UX audit follow-up

- **Execution UX gate**: when a UI Task has `ux_design_contract`, `execution_gate task` requires `G7` and `V15` to be `PASS`/`AGENT_REVIEWED` with evidence and an independent reviewer; `NOT_RUN` visual/UX slots no longer pass execution closure.
- **Preview boundary**: normal `start`/`dispatch` previews remain readable, but `--write` still requires package verify PASS/WARN; no construction file is written from a FAIL package.
- **Regression**: 154 steps PASS.

## v5.3.1 Audit closure: independent audit, execution state and false-LIVE

- **P0 team audit**: `team_audit.py verify` now recomputes required roles/scopes from the current plan; empty role lists, removed roles, stale scopes, duplicate `host_call_ref`/`agent_run_id`, and zero-role gates fail. `onepack` also rejects gates with no roles/coverage.
- **Admission**: `start --write` and `dispatch --write` run the package verifier first and refuse to write on `FAIL`; `CLOSED_BLOCKED/FAILED` STARTs cannot start. Preview reads remain available.
- **Derived contracts**: UX/provider/data/capability views are compared with the effective plan. Tampered `UX_CONTRACT`, `UI_CONSTRUCTION_POLICY`, `DATA_POLICY`, `PROVIDER_CONTRACT`, or `CAPABILITY_CONTRACT` files now fail instead of passing.
- **Provider truth**: `PROBE_RECEIPT_MISSING` is P1; artifacts/receipts must be real files or run receipts with `run_id+result`; `IMPLEMENTATION_PLANNED` is allowed with a contract-test/task obligation; `LIVE_VERIFIED` with absent credentials, disabled client, or missing receipt fails; empty provider lists no longer skip Task references; top-level/deployment provider conflicts fail.
- **Runtime data**: explicit `test_fixtures=RUNTIME_ALLOWED`, `seed_data=DEMO_*`, and `final_commit=SHIP_DEMO_RECORDS` are P1; `EXPLICIT_DEMO` without an independent artifact is P1; release GO for a demo artifact fails. Secret path matching now covers `secrets/**`, `.env.*`, nested env files, and broad globs.
- **UX truth**: §02.3 statuses are accepted in both capability and UX adoption; `VERIFIED_IN_RUNTIME` requires a real artifact and run/receipt evidence; `ADOPTED_IN_DECISION` requires a decision ref; external inputs must map to candidate decisions; baseline reviewer cannot be USER/HUMAN/CUSTOMER/OWNER; `APPROVED` needs approval evidence; task tokens/components are checked against the design system; G0–G12 and V01–V16 PASS without evidence/reviewer fail.
- **State preservation**: same-plan rebuild preserves current START/Task, Task/START status, acceptance/coverage evidence, authorization, and UX gate records; changed plans mark recorded gates `REVERIFY_REQUIRED` rather than wiping them.
- **Visual regression**: `VISUAL_REGRESSION` is required only for `approved_visual_baseline` or `design_baseline_status=APPROVED`, not a PROPOSED baseline ID.
- **Release record**: explicit `--release` never falls back to another record; a missing requested record fails.
- **Execution gate**: required quality cases must have matching evidence; open P0/P1 review findings block; START close requires every child Task `DONE`; empty deployment stage details fail.
- **Regression**: 154 steps PASS.

## v5.3.0 UX/UI design contract and skill adoption

- **UX design contract**: hardened packages with UI Tasks declare `ux_design_contract` (design inputs, design system, tokens/components refs, baseline, skill adoption, gaps). `build_onepack` generates `EXECUTION/UX_CONTRACT.json`, `UI_CONSTRUCTION_POLICY.json` and `UX_GATES.json`.
- **No fake pages**: no automatic `/group/page`/empty `entry_source`/fixed checkout fields. PRD UX/design tokens/design system are ingested first; missing responsive/a11y/states are supplemented and recorded. Without a design source the agent must run a design pass; `MISSING` baseline is P1.
- **UI Task binding**: UI Tasks bind `route_ids/design_system_id/tokens_ref/component_refs/design_baseline_id`; missing design baseline/tokens is P1, missing component/route is P2. `onepack` checks `UX_CONTRACT_*`, `UX_DESIGN_SOURCE_*`, `UX_DESIGN_SYSTEM_*`, `UX_BASELINE_*`, `UX_TASK_*`.
- **External UI Skill**: adoption is optional and follows the 02.3 chain (`problem_id → candidate → source/version/license → decision → artifact → runtime_evidence`). `mandatory=true` is P1; install/read alone is not adoption; `VERIFIED_IN_RUNTIME` without artifact/runtime evidence is P1. No hardcoded skill names and no runtime fetching.
- **Team audit**: UX_DESIGN checks design source/Token/component/baseline coverage and skill adoption; existing construction visual review remains agent/vision reviewer, never the end user.
- **Docs/coverage**: expanded `references/ux-and-prototype.md` §0; updated package model/contract, quality, professional capability, spec alignment and coverage ledger (CORE 32 / OPTIONAL 27 / N/A 1).
- **Regression**: 140 steps PASS (UX contract/source/task/skill/gate positives and negatives).

## v5.2.0 Runtime data truth and external dependency contracts

- **Runtime data policy**: hardened packages declare `runtime_data_policy` (`REAL_ONLY` default). `runtime_mock` and `demo_fallback` must be `FORBIDDEN`; test fixtures are `TESTS_ONLY_ISOLATED`; seeds are `REFERENCE_ONLY`; unconfigured externals `FAIL_CLOSED`. `STATIC_CONTENT` is limited to `FRONTEND_STATIC` with a real content source. Missing/invalid policy fails; `EXECUTION/DATA_POLICY.json` is generated.
- **Provider contract**: each provider declares `development_mode=REAL_CLIENT`, `client_status`, `credential_source`, `configuration_status`, `runtime_fallback=FAIL_CLOSED`, `mock_in_runtime=false`, `contract_test`, `probe/probe_receipt` and optional `task_ids`. Missing credentials are allowed at package/development stage (`NOT_CONFIGURED`) but not `LIVE_VERIFIED`; runtime fake success and simulation-as-LIVE fail. `EXECUTION/PROVIDER_CONTRACT.json` is generated with the normalized ledger.
- **Task split**: provider adapter/implementation can complete with test-only contract tests; live acceptance stays `NOT_RUN/ENVIRONMENT_MISSING` until the user provides credentials. Task `provider_ids` bind external dependencies; unknown providers fail.
- **Data rules**: runtime may not import mock/demo/sample records or fall back to them; test fixtures must be isolated and cannot ship as product seed. A pure-frontend `mock_contract` remains possible only as declared `STATIC_CONTENT` with real/approved content.
- **Docs**: added `references/runtime-data-and-external-dependencies.md`; updated package model/contract, deployment, provider, project-shape, semantic-planning and autonomous-completion guidance.
- **Regression**: 132 steps PASS (data policy missing/runtime-mock/static-shape, provider real-client/fail-closed/LIVE-without-probe/absent-credentials/ledger).

## v5.1.0 Static-safe control-plane closure

- **Plan decisions**: hardened packages must carry a non-empty `PLAN_DECISIONS.md`; `plan_decisions_path` lets the agent place it elsewhere. Missing/empty is P2 `PLAN_DECISIONS_MISSING`/`PLAN_DECISIONS_EMPTY`, not an invented template.
- **Test ownership**: `build_onepack` emits `EXECUTION/TEST_OWNERSHIP.json` with `rows[]`; one Task is `TASK_LOCAL`, multiple Tasks become an unowned `SHARED_TEST_EXCLUSIVE` until the plan names a canonical owner Task plus canonical START/integration owner. `onepack` accepts both `rows` and legacy `tests`, detects template rows, duplicates, unknown Tasks, unbound owners and missing integration ownership. A factual `no_shared_tests_reason` is accepted when no test is shared.
- **System gates**: quality families and environment are project-declared. `build_onepack` no longer fixes `chromium`, E2E quality, or `local/staging/production`; missing declarations are P2 `SYSTEM_GATE_QUALITY_UNDECLARED`/`SYSTEM_GATE_ENVIRONMENT_UNDECLARED`. Generic UI-impact inference is not applied to SYSTEM Tasks.
- **Commerce profile**: missing suggested roots are P3 `SEMANTIC_PROFILE_ROOT_SUGGESTION`, not a P2 that pretends the project must have those routes.
- **Legacy adapter**: `legacy_migration.py analyze` extracts an existing execution-ledger/effective-plan/state-tasks package into a non-authoritative `construction/LEGACY_MIGRATION.json` draft plus explicit semantic gaps; it never fabricates PRD, E2E, quality, UX, deployment or release decisions and cannot be executed.
- **Regression**: 125 steps PASS (ownership ledger/shared negative, plan decisions, system gate quality/environment, legacy migration positive/write/negative).

## v5.0.0 Framework correction: remove reference-package defaults

- **Corrected after independent audit**: reference packages were being mistaken for schema. Removed the `auto_ux` generator (it emitted `/group/page`, empty `entry_source`, fixed checkout fields), removed the `S19` production special-case, and removed fixed fallback deployment gates when a `deployment_contract` is present.
- **Write ownership**: canonical write roots now aggregate by prefix for non-test paths; `src/api/users/a.ts` and `b.ts` share `src/api/users/` and require one owner/consumers.
- **Deployment**: `required_stages` is project-declared; `onepack` no longer hardcodes six stages. `package_hardening` only supplies legacy fallback gates when no deployment contract exists.
- **Runner**: `runner_contract` templates can override generated commands (`pytest {path}`, `pnpm test {path}` remain fallback only).
- **Team audit**: receipts now require `principal_id` and `host_call_ref`/`agent_run_id`; synthetic/self-reported receipts fail. Fixture receipts updated.
- **Release**: added `release_check.py` positive verification of `RELEASE.json` (artifact/authorization/RC/same_artifact/rollback).
- **DAG handoff**: `next_legal_entries` is derived from START dependencies; `blocked_until_previous_pass` is dependency-based, not `starts[1:]`.
- **Quality**: reasoned N/A is allowed for a required family; silent N/A remains a P1. A/B role classes (`role_class`/`axis`) allow project-local role names.
- **Regression**: 118 steps PASS.


## v4.4.0 Project-local stage roles

- **Correction**: v4.1.1/v4.2.0 introduced Hudain's specialist role names (`E2E_SPECIALIST`, `INDEPENDENT_AUDITOR`, `RELEASE_SPECIALIST`) and T34/T35/T36 labels as if they were the skill's schema. Other packages will not use the same Task IDs or role names.
- **Generic model**: stages now declare `review_capabilities` (`CONFORMANCE`, `ENGINEERING`, `DEPLOYMENT`, `RELIABILITY`, `E2E`, `AUDIT`, `RELEASE`) and project-local `review_roles`. The skill checks capabilities, not fixed Hudain names.
- **Checks**: Staging requires `E2E`, RC requires `AUDIT`, Release/Production requires `RELEASE`, every stage requires conformance + engineering; `execution_gate` checks the declared project roles, cross-stage identity exclusion and same artifact. No T34/T35/T36 IDs in the skill schema.
- **Regression**: 113 steps PASS.


## v4.3.0 positive stage semantics and host receipts

- **Gap**: T34/T35/T36 had roles and cross-stage exclusion, but several rules were negative-only: "do not fake LIVE", "do not claim N/A", "do not self-review" lacked positive evidence slots; Staging/RC/Production could pass with only gate names.
- **Positive semantics**: Staging requires `browser_projects/journey_ids/clean_seed/first_run`; RC requires `fresh_seed/critical_journey_ids`; Release requires authorization/artifact digest; Production requires `smoke_registry/read_only`.
- **Release identity**: `artifact.required_digests` should include lockfile/package/schema/migration_manifest/sbom/provenance; release needs a record path; LIVE providers need `probe_receipt` slots; N/A deployment needs `absence_evidence`.
- **Host receipts**: Task/stage/deployment reviews now require `host_call_ref`/`agent_run_id`; a role string or JSON PASS is not a positive reviewer receipt.
- **Regression**: 113 steps PASS.


## v4.2.0 T34/T35/T36 stage independence

- **Gap**: v4.1.1 required specialist roles but did not enforce Hudain's cross-stage independence: RC must not reuse Staging principal/session/seed/run; Release/Production must not reuse RC identities; all stages must share one artifact digest.
- **New**: `execution_gate deployment` checks `EXECUTION/DEPLOYMENT_REVIEWS.json`:
  - required roles per stage: staging E2E role, RC audit role, Release/Production release role, plus conformance/engineering;
  - same artifact digest across staging/RC/release/production;
  - RC principal/session/seed/run disjoint from Staging;
  - Release/Production disjoint from RC;
  - verdict PASS and required identity fields.
- **Output**: `--write` writes `EXECUTION/GATES/DEPLOYMENT.json`; package template `EXECUTION/DEPLOYMENT_REVIEWS.json` is a slot only.
- **Regression**: 113 steps PASS; positive, RC reuse, artifact mismatch and missing E2E role negative.


## v4.1.1 Stage specialist roles

- **Gap**: The Hudain reference stages require stage-specific E2E/AUDIT/RELEASE roles in addition to conformance and engineering review. Skill v4.1.0 had stage gates but no required specialist roles.
- **Fix**: deployment stages now carry `review_roles`; defaults are:
  - Staging: conformance + engineering + E2E role
  - RC: conformance + engineering + audit role
  - Release/Production: conformance + engineering + release role
  - Fresh/Migration: conformance + engineering + deployment/reliability specialist.
- **Checks**: `onepack` requires stage roles and matches them to the SYSTEM Task; `execution_gate task` requires declared roles and rejects a reviewer principal equal to the builder.
- **Regression**: 109 steps PASS.


## v4.1.0 A/B roles, capability adoption and change boundary

- **A/B roles**: `execution_gate task` now requires explicit `reviewer_role`/`role`: A = PRODUCT/UX/BUSINESS, B = ENGINEERING/SECURITY/QUALITY. `SPEC_COMPLIANCE`/`CODE_QUALITY` axes no longer substitute for A/B roles.
- **Gate output**: `execution_gate task|start --write` writes `EXECUTION/GATES/TASK-<id>.json` or `START-<id>.json` for close/handoff.
- **Capability contract**: `capability_contract` compiles host capability statuses and professional-resource adoption; `onepack` rejects `ADOPTED_IN_ARTIFACT` without artifact and `VERIFIED_IN_RUNTIME` without artifact/invocation/runtime evidence; install/read is not adoption.
- **Change boundary**: `change_bindings` links OpenSpec change → Task/START → `archive_after` (TASK_CLOSE/START_CLOSE). `archive` remains a text merge, not rollback; rollback is `PLAN_MIGRATION.rollback` / migration / release.
- **Regression**: 109 steps PASS; includes A/B role negative, gate write, capability positive/negative, change binding positive/negative.


## v4.0.2 START exact integration commit

- **Gap**: `execution_gate start` checked `integrated_tree` and `included_task_commits` but did not require a distinct START commit. AICF requires `start_exact_commit_required: true` and `start_commit_may_reuse_task_sha: false`; R36 also has a START integration commit.
- **Fix**: START close now requires `start_commit_sha` and `start_commit_tree == integrated_tree`; by default it may not reuse a Task commit. `start_commit_may_reuse_task_sha` is an explicit reviewed exception.
- **Boundary**: Task still has exactly one final independent commit; START has its own integration commit. Both are execution facts, not package-stage files.
- **Regression**: 103 steps PASS, including missing START commit negative.


## v4.0.1 Task/START execution evidence gate

- **Gap**: `review_check.py` and `verify_work.py` were optional and not enough to answer whether a Task has real double review and whether a START has accepted all included Tasks. `onepack` remains package-static.
- **New**: `execution_gate.py` with `task`, `start`, `verify`.
  - Task gate: DONE/COMMITTED, candidate_tree, commit_tree, evidence refs, TDD RED/GREEN/REFACTOR (or equivalent), every acceptance gate PASS with evidence/artifacts, SPEC_COMPLIANCE + CODE_QUALITY reviews on the same candidate with distinct context/run, no open CRITICAL/BLOCKER.
  - START gate: all included Tasks DONE, integration gate covers participants, integrated_tree, included task commits, REUSE_VALID_TASK_REVIEWS basis or STAGE_AB_REQUIRED A/B receipts, case/run refs, regression START closed, handoff/STOP.
- **Boundary**: `execution_gate.py` is `gate_eligible:false` and `can_close_*:false`; it proves recorded evidence consistency, not real runner/reviewer identity. Trusted Runner/Git/Reviewer receipts remain required for actual DONE/CLOSED.
- **Regression**: 102 steps PASS; positive Task/START, missing TDD, missing CODE_QUALITY, missing stage A/B negative.


## v4.0.0 Task E2E binding, journey registry and deployment contract

- **Why**: v3.9.x had quality-family names, E2E layer names and generic system gates, but no Task-level E2E ownership, no executable case binding, no journey registry and no machine deployment/release contract. The reference packages (R36 per-UI-task suites, Hudain REQUIRED_FOCUSED/DEFERRED_TO_SURFACE + T33–T36, AICF dedicated E2E Tasks + release_assurance) could not be represented.
- **Task E2E binding**: every hardened Task has `e2e_binding` with `REQUIRED_FOCUSED / DEFERRED_TO_SURFACE / NOT_APPLICABLE / ENVIRONMENT_E2E / FULL_SYSTEM / INDEPENDENT_RECHECK / PRODUCTION_SMOKE`. Deferral must resolve to a real surface Task with focused/full evidence; UI impact cannot be N/A. `REQUIRED_FOCUSED` cases carry case_id/technique/test_path/command/browser/assertion/artifacts. `build_onepack` materializes case gates and no longer force-adds a generic E2E gate to every UI Task.
- **Journey registry**: package-level P0 journeys carry layers/actors/browsers and focused/full/independent/smoke owners; `onepack` rejects orphan owners, unknown Tasks and missing browser matrices.
- **Deployment contract**: `deployment_contract` declares applicability/shape/stages/artifact/release/inventory/providers/post_release. REQUIRED chains must materialize LOCAL_FRESH, MIGRATION_RECOVERY, STAGING_FULL, RC_INDEPENDENT, RELEASE, PRODUCTION_SMOKE gates and SYSTEM Tasks; release requires independent authorization, independent RC, same artifact and smoke registry. `NOT_APPLICABLE` needs a factual reason and cannot keep release gates.
- **Inventory/providers**: `EXECUTION/DEPLOYMENT_INVENTORY.json` is a package-stage slot (`origin: NOT_EXPORTED`); only deployed runtime exports `origin: deployed_runtime`. Provider contracts distinguish SIMULATED and LIVE; LIVE needs a probe/readback, never a config flag.
- **Artifacts**: `EXECUTION/JOURNEYS.json`, `EXECUTION/SHAPE.json`, `EXECUTION/DEPLOYMENT_CONTRACT.json`, `EXECUTION/PROVIDER_CONTRACT.json`, `EXECUTION/DEPLOYMENT_INVENTORY.json`, plus schemas. Task contexts include E2E binding/cases and acceptance gates.
- **Audit**: `E2E_RELEASE` role for UI/journey/deployable packages; checks binding/owner/deferral, P0 journey ownership, release chain, inventory/providers.
- **Regression**: 94 steps PASS; covers focused binding, deferred owner, missing binding, missing journey owner, missing deployment contract, complete stage chain, missing stage and missing release authorization. Hardening self-test covers case gate materialization.


## v3.9.3 Task capsule and impact consistency

- **Gap**: the Task capsule listed field summaries but not its acceptance gates, so the executor had to cross-read `EXECUTION/ACCEPTANCE.json`. It also inherited artifacts from every selected quality family, including `NOT_APPLICABLE` ones, so backend Tasks were told to produce `axe_report`/`keyboard_trace`/`visual_review`. The package could carry contradictory `impact_profile` (interactive/visual/form true with no UI surface), empty form contracts, one-step pseudo-route UX journeys, and generic `positive/negative/recovery` invariants without a P1.
- **Task capsule**: `construction/tasks/<id>.md` now includes every bound gate (id, layer, due, command, oracle, required/conditional artifacts) and a Task close block (RED/GREEN/REFACTOR evidence, evidence directory, review, rollback, TASKS update, START handoff boundary).
- **Artifacts**: `required_artifacts` only follows `REQUIRED` families; `CONDITIONAL` artifacts are separate and are not imposed until the trigger is hit. Stale family artifacts from earlier hardening passes are removed; per-MUST and START-integration gates get the final binding.
- **Checks**: P1 for `TASK_IMPACT_CONTRADICTION`, `TASK_QUALITY_REQUIRED_NA`, `TASK_FORM_IMPACT_NA`, `TASK_UI_SURFACE_WITHOUT_UI_LAYER`; P2 for `TASK_QUALITY_UNDECIDED`, `TASK_ACCEPTANCE_INVARIANTS_GENERIC`, `UX_BASELINE_DEFERRED`. Explicit UX pseudo-routes/one-step journeys/missing loading-empty-error and empty form fields are now P1 for hardened packages; duplicate P2 checks were removed.
- **Docs**: package-model now states agent-owned quality selection and the Task capsule gate/close contract.
- **Regression**: 83 steps PASS, including Task gate/close, artifact filtering and impact contradiction negatives.

## v3.9.2 Per-START handoff contract

- **Gap**: the package had a package-level `HANDOFF.json` and a START `stop_boundary`, but no explicit per-START close/handoff contract. A fresh session could see "STOP" without knowing what must be true before the STOP, what the next legal entry is, or where to resume. The reference packages carry `HANDOFF.md`, `EXECUTION/HANDOFF.json`, `EXECUTION/RUN_STATE.json` and a handoff schema; the generated package only had the root JSON.
- **Build**: every START now gets `handoff_contract` (`handoff_id`, `from_start`, `to_start`, `predecessor_starts`, `entry_requires`, `close_requires`, `resume_point`, `stop_boundary`, `next_legal_entry`, `no_auto_advance`). `build_onepack` preserves an agent-declared contract and only fills missing mechanical defaults.
- **Artifacts**: generated packages now include `EXECUTION/START_HANDOFFS.json` (one row per START), `HANDOFF.md`, `EXECUTION/HANDOFF.json`, `EXECUTION/RUN_STATE.json`, `EXECUTION/DELIVERY_HANDOFFS.json` (empty until pages/SDKs are proven) and `SCHEMAS/handoff.schema.json`. All are views of `state/STATE.json` / the effective plan; state remains the single source.
- **Checks**: `onepack` adds `START_HANDOFF_MISSING`, `START_HANDOFF_OWNER`, `START_HANDOFF_RESUME_POINT`, `START_HANDOFF_CLOSE_MISSING`, `START_HANDOFF_NEXT_MISSING`, `START_HANDOFF_UNKNOWN_NEXT`, `START_HANDOFF_REGISTRY_MISSING/ROW_MISSING/UNKNOWN/STALE`, `HANDOFF_VIEW_MISSING/CONFLICT`, `RUN_STATE_MISSING`, `HANDOFF_SCHEMA_MISSING`. Hardened packages must provide the contract and registry; legacy packages are not retro-failed.
- **Context**: `onepack start` and `dispatch` include the START's handoff contract; `construction/starts/<id>.md` renders it next to the stop boundary.
- **Regression**: 80 steps PASS, including registry-positive, missing-contract negative and missing-registry negative; `build_onepack --check` is idempotent.

## v3.9.1 Quality decisions belong to the agent

- **Gap**: `build_onepack` still auto-filled `SPEC_DEFAULT` quality entries, so a generated package looked complete without the agent deciding E2E/axe/keyboard/layout/visual/API/DB/security/performance applicability.
- **Fix**: `quality_selection` is now agent-owned for hardened packages. `fill_quality` (SPEC_DEFAULT) runs only with explicit `"quality_autofill": true`, or for legacy non-hardened plans. Missing required families are a P1 from `onepack`, not silently filled.
- **Artifacts**: `quality_rules.ARTIFACTS` maps selected families to gate artifacts (axe_report, keyboard_trace, layout_metrics, visual_review, screenshot, contract_report, migration_log, etc.); hardening adds them to acceptance gates.
- **Boundary**: E2E/axe/keyboard/layout/visual/API/DB/event/security/performance are construction mechanisms. Package stage records the agent's decision and evidence slot; construction runs them. Deep product/system discovery remains the agent's job, recorded in `discovery`/`PLAN_DECISIONS.md`.

## v3.9.0 Framework core over rulebook

- **Correction**: v3.7/v3.8 turned audit findings into mandatory fields, artifacts and per-MUST gates. That produced boilerplate (`/<group>/page`, earliest-writer owners, empty forms) instead of judgment.
- **Framework core**: spec truth, TDD RED/GREEN/REFACTOR, Superpowers plan→execute→independent review, OpenSpec change lifecycle, evidence/handoff and independent audit. These remain the core.
- **Agent autonomy**: Task slicing, START grouping, ledger owner identity, UX journeys/forms, provider split and release producer are the agent's decisions. The agent records a free-form `PLAN_DECISIONS.md` with PRD locators; no five-document mandate.
- **Hard gates only**: PRD coverage, IDs/DAG, one owner per write root (multi-writer roots are P1 until declared), release producer/verifier path, G-PROD GO + authorization, production MUST not local-only, protected paths, explicit placeholders.
- **Downgraded to P2**: semantic planning receipt/reviewer, profile roots, UX entry/steps/state, form field details, stage capabilities/close evidence. The independent team audit judges these; the build does not box-tick them.
- **Auto-generation opt-in**: `per_must_gates`, `auto_ux`, `auto_ledger_owners` default false. The skill does not invent semantic content to make a gate green.
- **Profiles** remain vocabulary checklists, not required roots.

## v3.8.0 Semantic planning protocol and profiles

- **Gap**: v3.7.0 made semantic fields checkable, but a planner could still fill them with placeholders (`/<group>/page`, earliest-writer owner, one-step journeys, empty form fields, self-asserted release). The skill lacked a formal semantic-planning procedure and profile vocabulary.
- **New**: `references/semantic-planning.md` defines the generic protocol and five required artifacts: `LEDGER_OWNERS.md`, `UX_CONTRACT.md`, `STAGE_SCOPE.md`, `RELEASE_CONTRACT.md`, `PRODUCTION_OBLIGATIONS.md`, each with source locators, owner/consumer contracts and placeholder rejection rules.
- **Profiles**: `references/profiles/commerce.md` declares the commerce ledger roots, UX sources, provider split and release order; `references/profiles/generic.md` is the default. Actual owner Tasks/routes/IDs remain package data.
- **Checks**: `onepack` adds `SEMANTIC_PROFILE_MISSING`, `SEMANTIC_PLANNING_RECEIPT_MISSING/REVIEWER_MISSING`, `SEMANTIC_PROFILE_ROOT_MISSING`, `SEMANTIC_LEDGER_AUTHORITY_MISSING/OWNER_SUBPATH`, `SEMANTIC_UX_ENTRY/STEPS/DECISION_*`, `SEMANTIC_FORM_PLACEHOLDER`, `SEMANTIC_RELEASE_*`, `SEMANTIC_GPROD_NO_GO_REQUIRED`, `SEMANTIC_STAGE_CAPABILITIES/CLOSE_EVIDENCE_MISSING`.
- **Build**: effective plan carries `profile` and `semantic_planning`; hardening adds `authority_source`, stage capabilities, `requires_go_no_go` and `entry_source` as planning inputs, not as proof.
- **Regression**: 77 steps PASS; hardening self-test unchanged.
- **Boundary**: the skill cannot choose the business ledger owner or write the PRD journey; it requires the planner to record them and the reviewer to reject placeholders.

## v3.7.0 Semantic contract layer

- **Gap**: v3.6.0 made mechanical bindings reproducible, but the team audit still rejected plans because ledger ownership, release producer/authorization, production obligations, stage scope, per-MUST command selectors and UX/form contracts were not part of the plan contract.
- **New**: `package_hardening.py` now generates and checks `ledger_owners` (one owner/consumers per canonical write root), `release_contract` (producer, order, artifact schema, authorization), `production_obligations` bound to `G-PROD`, per-START `stage_scope`, `runner_contract`, per-MUST gate command selectors, page-bound multi-step `ux_journeys`/`ux_decisions` and non-empty form contracts.
- **Build**: effective plan carries the semantic fields; START capsules include `integration_acceptance_id`, the full integration gate and `stage_scope`; system START gets its own integration gate and stage scope; system evidence paths are unique.
- **Checks**: `onepack` adds `SEMANTIC_LEDGER_*`, `SEMANTIC_RELEASE_*`, `SEMANTIC_PRODUCTION_OBLIGATION_UNBOUND`, `SEMANTIC_STAGE_SCOPE_*`, `SEMANTIC_UX_*`, `SEMANTIC_FORM_FIELDS_EMPTY`, `SEMANTIC_CONTRACT_OWNER_STALE` and `SEMANTIC_RUNNER_CONTRACT_MISSING` for hardened plans.
- **Regression**: 77 steps PASS; `package_hardening.py --self-test` covers per-MUST, START integration, test paths, release gates, dependency projection, write serialization and idempotency.
- **Boundary**: these are structural/semantic contracts, not proof of business correctness; the team audit remains the independent gate.

## v3.6.0 Mechanical package hardening

- **Gap**: the team audit rejected a plan that passed `onepack verify` because test paths, START integration, release gates and write sets were declared but not bound; 3,043 MUSTs shared a small number of generic P/N/R gates, UI Tasks lacked state/oracle binding, and same-START writers were not serialized.
- **New**: `package_hardening.py` generates one gate per declared test path, UI E2E gates, permission gates and per-MUST gates from `EXECUTION/PRD_INDEX.json`; adds ordered LOCAL_FRESH/MIGRATION_RECOVERY/RELEASE system gates; keeps `dependencies == depends_on`; serializes same-START shared write paths. It is opt-in with `ONEPACK_PLAN.json {"hardening": true}`.
- **Build**: `build_onepack.py` runs hardening before digest/validation and writes the hardened plan back on `--write`; `onepack.py` adds `HARDEN_TEST_PATH_UNBOUND`, `HARDEN_START_INTEGRATION_MISSING`, `HARDEN_RELEASE_GATE_MISSING`, `HARDEN_WRITE_UNSERIALIZED`, `HARDEN_UX_JOURNEY_MISSING`, `HARDEN_FORM_CONTRACT_MISSING` and `HARDEN_MUST_ORACLE` checks for hardened plans.
- **Regression**: `verify_skill` adds `package_hardening.py --self-test`; all 76 existing steps plus the new self-test PASS.
- **Boundary**: hardening makes mechanical bindings reproducible; it does **not** invent real UX journeys, per-MUST semantics or ledger ownership. The planner/reviewer must still provide those; the team audit remains the semantic gate.

## v3.5.0 Automatic independent team audit

- **New**: `team_audit.py` prepares role packets, validates independent receipts and writes `EXECUTION/TEAM_AUDIT_GATE.json`; roles cover PRD sections/statements, domain task slices, acceptance gates, START executability, security/release, and UX when UI exists.
- **Automatic**: `build_onepack --write` copies the auditor, runs `prepare`, and writes packets; the host agent launches one fresh reviewer context per required role without asking the user. Receipts must cover every scoped ID, carry a unique context and the current plan digest; P0/P1 block the gate.
- **Gates**: `onepack verify` requires a PASS/PASS_WITH_LIMITATIONS team gate matching the current plan; `start`/`dispatch` refuse with `TEAM_AUDIT_NOT_PASSED` when it is missing, failed or stale. This makes “the package can start” include “PRD/START coverage was independently audited”.
- **Regression**: `verify_skill` 76 steps PASS, including team-audit, missing-role, P0, stale-plan and start-without-audit negatives.
- **Boundary**: the gate proves a recorded independent review, not product execution or cryptographic independence; high-risk/production still follow host-receipt/account rules.

## v3.4.2 Semantic Task slicing + dynamic replan gate

- **Gap**: `check_task_slicing` only rejected broad/empty outcomes. A plan cut every ~22 statements passed, even though spec 04.2 forbids fixed word/paragraph quotas and requires one observable result per Task. The optional `PLAN_MIGRATION` record was not enforced by the core builder/runner.
- **Fix**: generated Tasks now require `slice_basis` (observable result, write/transaction boundary, split/merge reason), `source_requirements`, and rejection of fixed-size rules; uniform source counts in one START are a P2 review flag. `build_onepack` refuses to rewrite a frozen plan without a valid `plan_migration`; `onepack` detects plan-digest conflicts, validates the migration record and requires state/handoff/authorization/tasks to be rebound.
- **Docs**: `discovery-delta-evidence.md` and `dynamic-plan-and-ownership.md` now state the dynamic re-slice/replan rules; system-gate Tasks also carry `slice_basis`.
- **Regression**: `verify_skill` 71 steps PASS, including `negative:task-slice-basis`, `negative:plan-migration-required` and `negative:build-plan-migration`.
- **Boundary**: `slice_basis` is a recorded semantic rationale, not a proof of good slicing. The machine gate can reject fixed buckets and missing migration; a reviewer/planner still owns the actual semantic boundary.

## v3.4.1 PRD Intake gate

- **Gap**: `onepack` only checked statement→coverage mapping. A regex-generated `PRD_INDEX` with no section status, no chunk ledger, no MUST→Task→case assignment and no intake review could still pass `verify` and be handed off as executable.
- **Fix**: generated packages now fail on `PRD_SECTIONS_EMPTY / PRD_UNREAD_SECTION / PRD_UNPROCESSED_RANGE / PRD_MUST_UNASSIGNED / PRD_MUST_NO_CASE / PRD_MUST_UNKNOWN_CASE / PRD_COVERAGE_SUMMARY_MISSING / PRD_REVIEW_PENDING` and related findings. Legacy shapes remain exempt; generated packages can no longer omit the intake ledger.
- **Regression**: `verify_skill` 68 steps PASS, including `negative:prd-unread` and `negative:prd-must-unassigned`.
- **Boundary**: this proves the intake ledger is complete, internally consistent and reviewed; it does not prove semantic understanding or business correctness. Full PRD reading and independent review remain the author's obligation.

## v3.4.0 Full audit hardening (P0/P1)

- **Spec snapshot**: synced `references/spec.md` to project v1.1 (948 lines, sha `1d138ccb…01e97`); restored GREENFIELD_NO_SYSTEM, chain authorization, START state machine/rollback, candidate identity, trusted recovery, release authorization/rc_receipt and same-artifact rules; coverage ledger now 60 groups (CORE 27 / OPTIONAL 32 / N/A 1).
- **P0 acceptance closure**: `build_onepack` requires non-empty acceptance, valid Task↔gate binding and case closure; `onepack` rejects empty ACCEPTANCE and unknown cases/tasks; zero-acceptance and dangling-case fixtures added.
- **P0 false completion**: `onepack` checks `release_status/product_status/go_no_go/production_go` across state/RELEASE views; GO without artifact/auth/RC proof fails P0.
- **Control plane**: current START required for start/dispatch; `--force --write` rejected; legacy shapes fail closed without a current pointer; Task DAG cycles detected; protected/secret path policy generated and enforced; `AUTHORIZATION.json` PENDING generated and dispatch requires a real grant; `HANDOFF.json` excluded from immutable manifest; empty/unlisted manifest checks; path traversal IDs rejected; source vs capsule identity split.
- **Evidence/quality**: TDD RED/GREEN may use different candidates (RED before implementation, GREEN after); empty evidence → NOT_RUN, malformed evidence → FAIL; `verify_work` binds evidence to Task/case/gate; checkout requires CONCURRENCY_IDEMPOTENCY; Q10 only from SECURITY; partial impact and host-aware UI families; UX baseline/journey/form N/A reasons; unknown Q/V/technique/layer rejected.
- **Verification**: `verify_skill` 66 steps PASS; system-gate, shape-detection, force-write, authorization, zero-acceptance, task-cycle, policy and false-completion negatives included.
- **Fresh PRD test**: 11,334-line PRD → 2,014 sentence-level excerpts, 76 Task / 11 START / 232 gates; `onepack verify` PASS; reference shapes PASS/WARN (legacy packages have no executable acceptance gates).


## v3.3.1 Genericization

- Removed old package names and reference-package-specific counts/IDs from skill docs and code comments.
- Renamed package-shape identifiers: `EFFECTIVE_PLAN` / `STATE_TASKS` / `EXECUTION_LEDGER`; old names remain only in external reference directories, not in the skill.
- Rewrote "not X but Y" / "what it is not" prose into direct definitions and boundaries; the authoritative `references/spec.md` is unchanged.
- Regression at v3.3.1: `verify_skill` 57 PASS, fixtures 19/19, coverage strict PASS, reference shapes PASS/WARN, manifest PASS.


## v3.3.0 P0/P1 absorption (Superpowers/OpenSpec/Spec Kit/GSD/Skills/Eval)

- **P0 TDD RED failure reason**: `evidence_check.py` requires `red.failure_type` + `failure_message`; only `ASSERTION / EXPECTED_FAILURE / NOT_IMPLEMENTED` count as behavior failures. `ENVIRONMENT / COMPILE_ERROR / MISSING_DEPENDENCY / AUTH / TIMEOUT` no longer pass as RED.
- **P0 OpenSpec change verify**: `changes_check.py verify` checks task checkboxes, requirement→implementation/test/evidence rows in `verification.md`, REMOVED/RENAMED handling, and design-decision mapping; outputs CRITICAL/WARNING/SUGGESTION. `archive --require-verified` refuses CRITICAL changes. Template `CHANGES/_TEMPLATE/verification.md`.
- **P0 Skill lint**: `skill_lint.py` checks SKILL.md frontmatter/name/description/triggers, reference paths, 500-line budget, `SKILL_VERSION.json`, spec digest/lines, changelog entry. Integrated into `verify_skill` with a negative.
- **P1 convergence**: `verify_work.py` compares coverage/acceptance/tasks/starts/evidence, emits `CONVERGED / GAPS_FOUND / NOT_VERIFIED`, writes `EXECUTION/CONVERGENCE.json` with suggested tasks; execution-layer only.
- **P1 regression scope**: START `regression_scope` + `regression_na_reason`; `build_onepack` copies to contexts/ledgers; `onepack` checks unknown/self references. System START defaults to all domain STARTs.
- **P1 two-stage review**: `review_check.py` validates per-Task SPEC_COMPLIANCE + CODE_QUALITY receipts on the same candidate, distinct context/run, no unresolved CRITICAL; `--strict` requires both stages. Execution-layer only.
- **Build**: generated packages receive `scripts/quality_rules.py`, `evidence_check.py`, `verify_work.py`, `review_check.py` alongside `onepack.py`/`changes_check.py`; the package-local `scripts/onepack.py` is now exercised by `verify_skill` (previously only the skill-side copy was tested, which hid a missing `quality_rules` import).
- **Audit fixes**: system-gate acceptance defaults evidence artifacts instead of P1-failing; `doctor` detects package kind; `status` reports gate count separately from source rows; `start`/`dispatch` refuse a non-current START unless `--force`; `onepack` overlays execution status from `EXECUTION/STARTS|TASKS`, verifies task `source_sha256` and `MANIFEST.sha256` hashes, rejects stale `state.current_start/current_task` pointers, and accepts the full Task lifecycle enum. Coverage ledger FULL claims that were only structural were downgraded to PARTIAL.
- **Verification**: `verify_skill` now 57 steps PASS; includes `tdd-red-environment`, `changes-verify`, `changes-verify-negative`, `skill-lint`, `skill-lint-negative`, `verify-work-gaps`, `verify-work-converged`, `regression-scope-negative`, `review-receipts`, `review-receipts-negative`, `chain-local-runner`, `source-sha-negative`, `manifest-negative`, `start-gate-negative`, `start-gate-positive`, `state-stale-negative`, `state-advance-positive`.
- **Audit report**: `references/audit-2026-11-25.md` records the 12 findings/fixes, spec-section comparison, full-chain run and residual risks (review/change/verify_work limits; P1-7–9 still deferred).
- **Fresh PRD test**: extracted 2,014 sentence-level PRD excerpts (965 MUST / 1,049 SHOULD) from an 11,334-line production PRD (sha `6f1053…`), sliced into 73+3 Task / 10+1 START / 232 gates; 2,014/2,014 valid source locators (not all contiguous verbatim); `onepack verify` PASS. Coverage rows preserve `source_locator/section_id/class`. Report: `/tmp/prd_fresh/TEST_REPORT.md`; zip: `/tmp/prd-fresh-test.zip`. Full audit: `references/audit-2026-11-25-full.md`.

## v3.2.2 TDD REFACTOR evidence

- **Gap**: spec 05.2 requires RED/GREEN/REFACTOR each to retain command, exit code, assertion, candidate identity and test data; the v3.1 gate only checked RED/GREEN. REFACTOR had no machine evidence slot.
- **Fix**: `evidence_check.py` now requires each phase's `run_id/command/assertion/candidate_tree/test_data`; RED fails, GREEN passes, REFACTOR keeps tests green (`exit_code=0`), all runs distinct. REFACTOR may change the candidate; the record's final `candidate_tree` must match it. No refactor requires a non-empty `refactor_reason`, and then the final candidate must still be the GREEN candidate.
- **Where it executes**: inside `IMPLEMENTING`, after GREEN and before formal tests/freeze; `ADMITTED → RED_VERIFIED` records RED, `IMPLEMENTING → TESTED_CANDIDATE` now requires `refactor_run_or_reason`.
- **Templates/docs**: Task default is `RED/GREEN/REFACTOR`; capsule, execution contract, AGENT_PROTOCOL, change template, discovery/evidence doc and coverage ledger updated.
- **Verification**: `verify_skill` adds `tdd-refactor-negative` (REFACTOR fails must fail) and `tdd-no-refactor-reason` (missing refactor/reason must fail).

## v3.2.1 Task context parity

- **Bug**: `construction/tasks/<id>.md` was written from the raw plan Task, while `effective-plan.json`/`EXECUTION/TASKS.json` used the enriched view. The executing agent saw `quality selection: -` even though `onepack` verified auto-derived families; `focused_E2E_or_NA_reason`/`formal_test_plan` defaults could also diverge.
- **Fix**: one `enrich_task()` view feeds both the context file and the ledger; quality families are readable per line; UI impact derives focused E2E even without a legacy `ui` flag.
- **Noise fix**: explicitly empty lists (root START/Task `dependencies`, empty out-of-scope) are valid contract values and no longer raise P2 `*_INPUT_INCOMPLETE`.
- **Verification**: `verify_skill` 38 steps, adds `task-context-parity` (every ledger technique must appear in the Task context).

## v3.2 OpenSpec change lifecycle

- **`changes_check.py`**: `validate` (kebab-case ids/capabilities; proposal `Why/What Changes/Impact`; delta sections; ADDED/MODIFIED require `### Requirement:` + `#### Scenario:` + SHALL/MUST; REMOVED keys; RENAMED FROM/TO; numbered task checklist) and `archive` (text-level ADDED/MODIFIED/REMOVED/RENAMED merge into `specs/<capability>/spec.md`, move to `archive/<date>-<id>`).
- **Dual layout**: `openspec/specs|changes` or self-contained `CHANGES/` with `CHANGES/specs` merge base; `--specs` can target `CURRENT_SPEC`.
- **CHANGE-mode package check**: generated packages with `delta.mode=CHANGE` must have at least one active change (P1 `CHANGE_MODE_NO_CHANGE`); GREENFIELD unaffected; reference packages cannot be false-failed (`generated` guard).
- **Build integration**: `build_onepack` copies `changes_check.py` into `scripts/`; template `CHANGES/_TEMPLATE` + README.
- **Verification**: `verify_skill` adds `changes-validate`, `changes-archive` (merge + archive asserted), `changes-negative` (missing scenario must fail), `change-mode-gate` (CHANGE without active change fails) and `change-mode-admit` (valid change admits).
- **Docs**: `references/change-lifecycle.md`; absorption doc marks OpenSpec lifecycle absorbed; M006 artifact updated.

## v3.1 TDD execution evidence + Superpowers/OpenSpec absorption plan

- **TDD execution gate**: `evidence_check.py` now validates `kind=TDD` / `red` / `green` records: RED must fail (`exit_code != 0`), GREEN must pass (`exit_code == 0`), same `candidate_tree`, distinct run IDs, non-empty assertions; `EQUIVALENT_CHECK` requires `equivalent_reason`. This closes the gap between the spec contract (05.1/05.2 `RED_VERIFIED/EQUIVALENT_CHECK`) and execution evidence.
- **TDD is a core Task field**: `onepack` generated-package core fields now include `TDD_or_equivalent_check` (P1); `build_onepack` defaults it to `RED/GREEN or documented EQUIVALENT_CHECK`.
- **Coverage ledger**: M028 (05.2 TDD) moved OPTIONAL → CORE/PARTIAL; counts `CORE 27 / OPTIONAL 24 / N/A 1 / MISSING 0`.
- **`verify_skill` 32 steps**: added `tdd-evidence` positive and `tdd-negative` (red passing must fail) fixtures.
- **Absorption plan**: `references/absorption-superpowers-openspec.md` records the two-round research and exact decisions — Superpowers execution discipline (TDD/verification/review) and OpenSpec change lifecycle (`CHANGES/` proposal/delta/design/tasks → validate → archive) as optional execution layers, never package-stage gates. What we already had (TDD contract) vs what was missing (execution gate) is stated explicitly.

## Domain gate / skill verification (G0–G4, P0–P4)

- **G0**: 8-class defect model, 6 JSON Schemas, 22 negative fixtures, gate matrix.
- **G1**: machine-readable `REVIEW_A/B.json`, `FIX_MAP.json`, `RECHECK_A/B.json`; `audit_domains.py` finding-level P1 closure; legacy bootstrap.
- **G2A**: `OWNERSHIP.json`, ownership/permissions/state-events lints.
- **G2B**: schema/entities/acceptance/UI lints.
- **G3**: `integrate_domains.py`, `update_status.py`, `build_manifest.py`, `build_views.py`; idempotent generation.
- **G4**: final regression, explicit legacy debt policy, docs/templates.
- **P0**: `verify_skill.py` — temp-package full-chain verification, never touches a user project; `SKILL_VERIFY.json`.
- **P1**: template `REVIEW_A/B.json`, `FIX_MAP.json`, `RECHECK_A/B.json`, `acceptance.json`, `OWNERSHIP.json`; strict ownership/delegate/acceptance lint.
- **P2**: `audit_domains.py --deep` merges strict lint P1 into the L3.6 gate; negative deep-gate fixture.
- **P3**: generator runbook/check mode in docs; no hand-maintained counts.
- **P2.5**: permission role/read-model/route elevation, state reachability/undefined events, schema required/entity relations, acceptance statement gaps/external facts, UI route/publish readback, ownership conformance/pending refs; strict flags for permissions/state.
- **P2.6**: pack/registry statement cross-check; reviewer context + host receipt validation (`EXECUTION/RECEIPTS.json`); missing/weak receipt negatives.
- **P2.7 (audit the audit)**: inputs_digest includes receipts/ownership; A/B receipt role + distinct run/host refs; exact domain/operation delegate target; null requestBody safe; route roles from route definition; recheck context; ledger summary reconciliation; explicit external statements. Added negatives for swapped receipts, same run, bad recheck context, summary mismatch, wrong-domain delegate, external statements.
- **P4**: final skill-only regression and verification artifact.
- **P7 (three-shape alignment)**: `references/package-model.md` rewritten around three one-pack shapes; `checks/build_onepack.py` compiles `ONEPACK_PLAN.json` into `construction/effective-plan.json`, `EXECUTION/STARTS|TASKS|COVERAGE|ACCEPTANCE`, START/Task contexts, `state/STATE.json`, a package-local `onepack.py`, and manifest; `checks/onepack.py` verifies/adapts execution-ledger (`EXECUTION/STARTS+TASKS`), effective-plan (`construction/effective-plan.json`) and state-tasks (`state/STATE+tasks`), and generates START context/dispatch. Acceptance remains `NOT_RUN`/`UNCOVERED`; no UX/visual/A-B/lease/release in the package gate. The earlier `PACKAGE_PLAN/build_package/package_check` toy model was removed; `audit_package.py` remains legacy.
- **v3.0 coverage closure**: `spec-coverage.json` resolved to `CORE 26 / OPTIONAL 25 / N/A 1 / MISSING 0`; `verify_spec_coverage.py --strict` rejects LEGACY/DOC/MISSING and enforces OPTIONAL artifact/owner + N/A reason/approved_by; `verify_skill` runs strict coverage.
- **v2.4 discovery/delta/slicing/evidence**: `onepack.check_discovery_delta` (product/system sources must differ; GREENFIELD/CHANGE delta), `check_task_slicing` (one observable outcome/case/write scope/no self-dep), `check_evidence_slots` (oracle/artifacts); optional `evidence_check.py` for native evidence/Oracle; `references/discovery-delta-evidence.md`; coverage ledger `MISSING=0`, `CORE 26`.
- **v2.3 quality/visual topology**: `quality_rules.TECH_DIMENSIONS` (Q01–Q12), `TECH_VISUAL_FACES` (V01–V16), `E2E_LAYERS/LAYER_DUE`; `build_onepack` enriches quality entries and acceptance layers; `onepack.check_quality_metadata`/`check_e2e_layers`; new `references/quality-and-visual.md`; coverage ledger `CORE 22 / MISSING 4`.
- **v2.2 package closure**: coverage ledger `references/spec-coverage.json` (52 groups, 72 routes) + `verify_spec_coverage.py`; `build_onepack` requires every coverage row to resolve to Task/START/case and generates `HANDOFF.json`; `onepack` checks coverage/handoff and treats core START/Task inputs as P1 for generated packages; `verify_skill` 30 steps.
- **P8 (spec-to-quality compiler)**: `checks/quality_rules.py` maps Task impact (`ui_surfaces`, `interactive_ui_change`, `critical_user_journey`, `checkout_or_complex_form`, `affected_layers`) to required test families; `build_onepack` fills missing families and `onepack verify` fails P1 `TASK_MISSING_QUALITY` for generated packages. Covers E2E/axe/keyboard/layout/visual/Oracle/form/API/DB/async/AI/security/performance/install without running them; legacy reference shapes remain PASS.
- **P6 (pre-authorization control plane)**: `audit_package.py --mode preflight`; structural task checks no longer skip `PLANNED`; capsule `source_path/source_sha256/capsule_sha256` semantics (no self-hash); `test_paths` inside the effective write grant; shared-test ownership validation; blockers/STATE/HANDOFF sync; L0–L8 phase prerequisites; `CONTROL_PLANE_READY` fixed as L6; domain gate/lint digest freshness; placeholder scan; `STARTS.md` generator; manifest excludes mutable `EXECUTION/`; `refresh_identity.py`; `update_status --check` rejects stale gate/lint; 7 new negative fixtures.
- **P5 (rebuild audit)**: `references/domain-pipeline-discipline.md`; freeze PRD_INDEX + per-domain input before Builder; canonical statement IDs/alias map; machine-recomputed coverage (no hand-written counts); FIX_MAP/RECHECK P1 closure state machine; cross-domain `x-external-source-statements`; batch A/B/Fix/Recheck orchestration; table-row locator/column integrity; `manifest.status` DRAFT/REVIEWED only. SKILL §3.6 and domain-build-review/prd-intake updated.

Safety:
- Skill upgrades must not modify a user package. Use `templates/package` or a temp copy.
- `SKILL_VERIFY.json` is the skill's own regression evidence; it is not a package deliverable.
