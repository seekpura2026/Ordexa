# Semantic planning — framework, not a rulebook

> The skill owns the **framework and hard boundaries**. The agent owns the
> **semantic judgment**: reading the PRD, slicing Tasks, grouping STARTs,
> choosing ledger owners, writing UX journeys/forms, defining the release chain
> and production obligations. The independent audit challenges the result.

## 1. Framework core

These mechanisms are the core; they are not optional checklists:

| Mechanism | What it means here |
|---|---|
| **Spec truth** | PRD/spec is the authority. Every plan decision returns to a section/line/statement. No invented business fact. |
| **TDD** | Every Task has RED → GREEN → REFACTOR (or a recorded equivalent). Tests/acceptance are first-class, not afterthoughts. |
| **Superpowers discipline** | Brainstorm/plan → execute per Task in isolated context → independent review → verification before completion. Subagents are fresh contexts, not the builder grading itself. |
| **OpenSpec change lifecycle** | Changes use proposal/delta/design/tasks → validate/verify → archive; the package's delta and `CHANGES/` stay authoritative for increments. |
| **Evidence and handoff** | State, lease, review receipts, acceptance evidence slots, STOP/handoff. A package is executable only when these are present. |
| **Independent audit** | PRD coverage, domain/architecture, test/acceptance, START execution, security/release, UX. P0/P1 block handoff. |

The skill must not replace these with a form-filling gate. A package with all
fields but no judgment is worse than a concise plan with a real decision log.

## 2. Hard invariants (the only build-blocking semantics)

These are safety/coverage invariants, not style rules:

1. Every PRD section is read; every statement has a Task and a case; every
   MUST can be traced to a case.
2. Task/START IDs, membership, DAG, write/test scope and acceptance IDs are
   consistent; no cycles or dangling references.
3. Every canonical write root has **one** authoritative owner. Other writers
   are consumers with a dependency path. A migration root has one sequence
   owner.
4. The release record has one producer, one verifier path, one order; production
   consumes a GO record and an independent authorization. A local/staging Task
   cannot be the only owner of a production MUST.
5. No Task writes protected paths/secrets or claims production/GO at package
   stage.
6. Explicit placeholders are rejected: synthetic `/group/page`, Task-ID pseudo
   pages, empty form fields, identical decisions, self-asserted authorization,
   `N/A: produced during construction` for a required UI contract.

Everything else — Task boundary, START cluster, ledger owner identity, UX
journey content, form fields, provider split, release producer identity — is a
judgment the agent must make and the audit must challenge.

## 3. Agent-owned decisions

The agent should write a `PLAN_DECISIONS.md` (or JSON decision log; set
`plan_decisions_path` if the file lives elsewhere). Hardened packages are
checked for a non-empty log and at least one `DEC-xxx`/`Decision:` record with
a PRD section/line/statement anchor (P1 if unanchored). Its digest is bound to
the team audit gate. It is not a five-document template; it records:

- decision and scope;
- PRD source (section/line/statement);
- alternatives considered and why rejected;
- owner/consumers and dependency;
- acceptance/evidence and risk;
- open questions/limitations.

Also record `runtime_data_policy` (real runtime vs isolated fixtures vs explicit demo) and each external provider's real-client/fail-closed decision. Do not treat "no credentials" as permission to fake success.

Recommended entries (only when they exist in the PRD):

- ledger ownership and consumer graph;
- Task slicing/merge rationale (`slice_basis`);
- START grouping/stage close evidence;
- UX journey/state/form and design foundation;
- provider split;
- release producer/order/authorization;
- production obligations and PC-1249-class MUSTs.

The agent may use any representation (Markdown, JSON, tables) as long as the
plan and audit can trace it.

### Planning Task and START boundaries

For each user journey, name the final state, the authoritative query that observes it
and the focused case that checks it. Group work around this result. Bring the
first usable route, its command and its readback together for stage acceptance.
Determine the number of Tasks after identifying outcomes and dependencies.
Shared components and independently testable infrastructure can have their own
Tasks. Put full-system regression in the integration or release stage.

In a MODEL-backed plan the compiler and pre-audit require an explicit outcome
when a producer defers a page journey to another START, a focused Task participates in several page journeys, or one surface START
owns journey pages whose data comes from multiple predecessor STARTs. For example:

- In MODEL/journeys.json, set `result_transaction_id` to `capture`,
  `result_object_id` to `Order`, and `result_postcondition` to
  `the same order reads PAID after reload`. The object must appear in the journey
  and transaction and match the readback operation's business object (or the
  transaction Task's business object when the operation has no object mapping).
- Assign the journey's focused result Task in `journey_registry.focused_tasks`.
  If several Tasks contribute, use `result_task` to identify the accountable one.
  Its REQUIRED_FOCUSED E2E_BEHAVIOR case names the journey, command, test path,
  browser and case ID. Set `expected.readback` to the transaction's authoritative
  query and `expected.postcondition` to the modeled final state.
  A postcondition that states a comparison is checked against the observed
  readback. The comparable forms include `must be`, `must become`, `must be set
  to`, `reads`, `returns`, `shows`, `displays`, `must transition to`, `must be
  one of A|B`, `状态必须是`, `必须读到`, `状态为`, and `页面显示`; quoted values
  such as `status must be "IN TRANSIT"`, typed literals (`100`, `true`) and
  several assertions in one sentence are kept. The artifact's own
  `postcondition` is checked even when `expected` is absent or names only the
  query. Explicit `expected` business fields supplement the postcondition: all
  are compared, and a field that contradicts the sentence fails. With several
  readback fields, name the field or add explicit expected values so the
  binding is unambiguous. A lowercase-word narrative without a matching
  readback field (`The order must be paid`) remains prose.
- A model journey may be registered under another id. `journey_na` records that
  the registered journey represents it; the compiler binds the pair explicitly
  (`registry_journey_id`) or by the single unmatched model/registry pair. A P0
  registered journey with no model counterpart fails closed instead of silently
  skipping the outcome contract.
- Keep the result Task in the transaction owner's START, or declare
  `DEFERRED_TO_SURFACE` on the transaction owner with the result Task in
  `deferred_to` and a dependency back to that owner. Name the journey in the
  receiving START's `integration_journeys`. A START that promises a registered
  journey must be able to use its focused result and its known page owners by close.
- In the producer's E2E binding, `service_acceptance_id` identifies the
  service result that can be verified before the client exists. Use an authored
  TASK_FOCUSED gate due at TASK close, with the producer as sole owner. Link a
  source requirement assigned to that Task to the gate in its `case_ids`.
  The gate names the transaction command in `operation_ids`, the authoritative
  query in `readback`, the state assertion in `oracle`, an owned test in its
  command and a readback, DB snapshot or business-oracle artifact.
- In greenfield work, bring a usable user journey into an earlier business
  START when a later surface stage combines independent service milestones.
  If the source calls for a separately staged client, its receiving START may
  cite that DECISION's statement ID in `stage_scope.separate_client_source_id`.
  Bind that decision to a Task in the client START and its START_INTEGRATION
  gate via `case_ids`. The planning reviewer checks the cited wording and
  the release boundary. A client added to existing services can use the
  ordinary change plan and independent service acceptance.

Multiple clients can exercise one result.
  Assign distinct result transactions to independently reviewable focused Tasks.

The reviewer checks the chosen object and state against the source journey.
Static checks establish these links. The focused test verifies actual behavior during execution.

## 4. Profile = vocabulary, not a mandate

`references/profiles/commerce.md` and `generic.md` list typical ledger roots,
UX sources and release risks. They are checklists to help the agent read the
PRD, not required keys. The agent decides which roots/pages/providers actually
exist; the profile should not force a root that the PRD does not have.

## 5. Validation split

- `onepack verify` enforces **hard invariants** (coverage, IDs/DAG, ownership
  conflicts, release path/authorization, production confinement, placeholders
  that are objectively detectable).
- The independent team audit judges **semantic quality**: is the ledger owner
  the business owner, is the journey real, is the stage closable, is the
  release producer/authorization credible.
- The skill must not auto-generate UX journeys, form fields, ledger owners or
  release decisions to make a gate green. Missing judgment is reported, not
  fabricated.

## 6. Procedure

1. Read the PRD and build `PRD_INDEX` (sections/statements).
2. Read the profile for vocabulary hints.
3. Draft the plan:
   - slice Tasks by observable result/write set/transaction boundary;
   - group STARTs by stage-closable capability;
   - decide ledger owners/consumers, UX contracts, release chain, production
     obligations;
   - record decisions in `PLAN_DECISIONS.md` with locators.
4. Independent planning review challenges the decisions (free-form receipt).
5. Build with `"hardening": true`; the skill only fills **mechanical** bindings
   (test paths, E2E/permission gates, START integration, release gates,
   write-path serialization) and reports missing semantics.
6. Team audit; fix P0/P1; re-audit. A package that relies on placeholders does
   not pass.

## 7. What not to do

- Do not turn audit findings into hundreds of mandatory fields.
- Do not generate fake UX/ledger/release content to satisfy a check.
- Do not require a fixed number of gates, Tasks, STARTs or documents.
- Do not slice by line count, paragraph count or time.
- Do not let a builder approve its own semantic decisions.

## 8. Quality families are construction mechanisms

E2E behavior, axe/a11y, keyboard/focus, layout/geometry, visual review, API
contract, DB migration, events/async, AI eval, security and performance are
**construction mechanisms**. The agent decides for each Task:

- `REQUIRED` / `CONDITIONAL` (with trigger) / `NOT_APPLICABLE` (with reason);
- the case IDs and evidence artifacts (axe report, keyboard trace, layout
  metrics, visual review, screenshot, contract report, migration log, etc.);
- the real test/browser command and host.

The package stage only records the decision and evidence slot. It does not run
E2E/axe or claim their PASS. `quality_autofill: true` is an explicit legacy
escape hatch; hardened packages default to agent-owned selection and
`onepack` reports missing required families as P1.

Deep product discovery (users, roles, journeys, risks) and system discovery
(code/schema/events/providers/incidents) are also agent duties; the skill
provides the two-source protocol and evidence requirements, not the answers.


## 9. Semantic owner ledger (blocking for commerce/hardened packages)

A `task_id` column in `PRD_INDEX` is not a semantic plan. Keyword matching or
copying an old package can produce a structurally complete but wrong plan.

For `profile: commerce` or `semantic_owner_ledger_required: true`, write
`EXECUTION/SEMANTIC_OWNERS.json` (path configurable) with:

- `status: REVIEWED`, `plan_digest` matching the effective plan;
- one entry per PRD statement: `statement_id`, `task_id`, `rationale`
  (primary business object/activity and why this Task owns it), `source_locator`;
- `review: {verdict: PASS|PASS_WITH_LIMITATIONS, reviewer: <independent>}`;
- `task_clusters` for every Task that owns more than 120 statements or spans
  more than four PRD chapters: at least two clusters plus
  `slice_decision = SPLIT_CANDIDATE|JUSTIFIED_MONOLITH`.

`onepack verify` rejects a missing/stale ledger, a statement without an owner,
an owner that disagrees with `PRD_INDEX`/the plan, a thin rationale, and an
undeclared catch-all Task. The ledger is a planning artifact, not a formality:
the planner writes it, an independent reviewer challenges it, and only then is
the plan buildable.

## v6
- Machine output is a DRAFT: `build_drafts.py init` writes five drafts plus missing-input ledgers.
- Independent review binds `content_digest`; promotion requires PASS, no placeholders and no TBD/AUTO-DRAFT text.
- `build_plan` rejects remaining DRAFT or `PLAN_MAPPING.status=DRAFT`.
- Semantic owners and derivation read the canonical source index, not a separate PRD ledger.
