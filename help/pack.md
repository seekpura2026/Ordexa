# Complete development pack: checklist and evidence

The built project is not the whole delivery: a complete pack (完整开发包) is code and tests +
Ordexa records (ledger, plans, reviews, DELIVERY.md, HANDOFF.md) + the documentation layer +
real-browser E2E and evidence + the independent L2 conclusion + packaging inputs and export.
This page is a delivery-completeness checklist, not a new tool-checked rule: trim each item to
the project's actual scope, but never fabricate a document, a result, a signature or a quote.

## Documentation layer (at least three documents + an index)

- **Per-page UI/UX spec.** Roles, terminals and entry points; design tokens and components; for
  every page: purpose, URL, permissions, field validation, actions and every state (default,
  loading, empty, error, validation, success); keyboard/ARIA/axe notes; responsive behavior;
  template and tests. Check page coverage both ways (built pages ↔ spec entries).
- **Architecture and engineering contract.** Modules, data model, state machine, permissions, API
  contracts, external notification contracts, non-functional requirements, deployment, a
  requirement → scenario → module → test traceability matrix, deviations and technical debt.
- **Independent audit report.** A read-only audit independent of planning and building: positive
  cross-checks plus an adversarial findings list (severity, evidence, impact); conclusion,
  remediation and re-verification list, residual risks. Never invent an independent review or
  owner words. Even with no blocking finding, list non-blocking findings and unverified items.
- **Document index and baseline.** HEAD, code rerun point, where L2 evidence lives, known
  limitations; the docs say which commit they describe.

## Real-browser E2E and evidence

- A core cross-role user journey driven through the real UI in a real browser (Chromium), not
  `test_client`; fixed clock and deterministic data; no external network.
- Evidence bound to the commit/HEAD: screenshots of key steps, axe-core scan JSON
  (`serious`/`critical` = 0), export samples where applicable, a journey report (steps,
  assertions, state trace, errors), a repeatable run command and a README.
- `evidence/` keeps the final full-test output and artifacts reviewers can reproduce.

## L2 independent rerun and evidence

- Signed suite/task result JSON with `.sig`, `allowed_signers` / verifier public-key
  fingerprint, a `results.log` summary and `VERIFY.md`: verification command, result, history
  and limits; explain task-level historical failures and superseded closes.
- Delivery status follows the final HEAD signed suite.

## Packaging and export

- `ordexa handoff --export <folder>` produces the zip and git bundle; `input/` holds copies of
  the original PRD and materials; the top-level `README.md` states status, HEAD, verification
  result, directory tree, recheck commands and residual risks. No secrets: run the normal secret
  checks and keep answers redacted.

## Test and environment contract

- All runtime and test dependencies (including test deps such as Playwright) belong in
  `requirements.txt`; the L2 container installs from it. That container has no network and no
  host Docker daemon: a deployment smoke that needs host Docker or the network is host release
  evidence, not an L2 scenario test.
- Browser tests launch `/usr/bin/chromium` or `PLAYWRIGHT_CHROMIUM_EXECUTABLE`; every environment
  variable or path a README promises must be implemented by the test helper, consistently.
  Tests and README assertions must not bind one machine's exact tool version, path or host
  detail; record versions at runtime or in a loose format.
- Test tokens use `__SC_XXXX` and `@pytest.mark.sc`. Label layers honestly: a `test_client`
  integration test is not browser E2E and does not stand in for a real-browser test.

Templates for this pack live in the skill's `templates/pack/`; copy and fill `{{...}}` placeholders.
Run `python3 tools/check_pack.py <pack-dir>` to check structure and basic evidence (not truth, runs or
signatures).

See `ordexa help delivery`, `ordexa help verifier` and `ordexa help build`.
