# L2 verifier: independent rerun and signed statements

L2 means an independent verifier reran the committed work and signed what it saw. The builder-side tool reads the
verifier's folder (advisory); the verifier's signed audit statement is the check that counts.

## Setup and configuration

`ordexa init --verifier <dir>` reads `<dir>/verifier.pub`, writes
`"verifier": {"key": "SHA256:…", "dir": "<abs dir>"}` into `.ordexa/config.json`. Without `--verifier`,
`ORDEXA_VERIFIER_DIR` is used when its `verifier.pub` exists. `ordexa doctor` prints one `verifier` line: `none`,
`ok` (key, dir, commit, queued/results, last statement, heartbeat age) or `FAILED` (missing folder/pub or a key that
differs from `verifier.pub`). Change the configured verifier only through an amendment with `"verifier": {...}` or
`"verifier": null` (E21).

## Requests and status

Under a non-DEMO profile, a successful `ordexa close T-0001` queues one `task` job for that close commit, and
`close <M>` queues one `suite` job for HEAD. Requests are not duplicated when the same (kind, name, commit) is
already queued or has a non-error statement; after two error statements the tool stops and says the owner looks.

`DELIVERY.md`, `HANDOFF.md`, `next`, `verify` and `doctor` show each DONE task's L2 state (`DONE@L2`, `L2 pending`
with its queue position, `L2 error`, `L2 failed` with tokens, or `no L2 needed`) and the delivery verdict at HEAD
(`pass`, `pending` with missing tokens, `fail` with failed/missing tokens). `DELIVERABLE at L2 (independent rerun)`
is shown only when signatures verify and the delivery suite at HEAD passed every live token; otherwise the status
stays at L1 (`self-verified`). An earlier close's `L2 failed` is shown as `DONE@L2 (superseded)` when signatures
verify and a signed suite at the HEAD content key passes every live token of that task; the earlier failure stays
recorded in `superseded_fail` and the task is not reopened.

## Audit

`ordexa verify --audit [--audit-timeout SECONDS]` prints HEAD's signed audit, or queues an `audit` request
(deduplicated by content key and ancestry) and waits up to 600 s (1 s polls). Output names HEAD, key, statement
id, signer/verifier, delivery verdict with failed/missing tokens, and each task's verdict and failed tokens. Exit
0 means a signature-verified audit was printed (its verdict may still be fail); 1 means unavailable, unverified,
rejected, error or timeout. Without verified signatures the audit is advisory only and never counts. The
verifier's `serve` must run and writes `<dir>/heartbeat` (age, not liveness); host audit reads its own results, no
container.

## Signature checks and limits

The tool verifies each statement in `results/<id>.json` against `results/<id>.json.sig` with
`ssh-keygen -Y verify -f <dir>/allowed_signers -I ordexa-verifier -n ordexa-l2@1`, matching the log's sha256.
Statements that fail a check are rejected and named, never counted. If `ssh-keygen` or `allowed_signers` is
missing, the tool reads statements only as unverified advice and says so; it never claims L2 from them.

On a Linux sandbox where the single `user` has passwordless `sudo`, the builder can become root: the container
verifier protects against ordinary path and tool tampering, not a cryptographic attacker. A strong external anchor
needs another host or CI. Keep the verifier folder owner-controlled; do not point `verifier.dir` at a builder-writable
folder (that is `ORDEXA_VERIFIER_DIR` at a builder folder, advisory only).

The verifier base image includes `chromium` (`/usr/bin/chromium`) and `fonts-liberation`. Browser E2E tests must
declare `playwright` in `requirements.txt` and launch `/usr/bin/chromium` (`PLAYWRIGHT_CHROMIUM_EXECUTABLE` or
`executable_path`); Playwright's own browser path is not in the image and the offline container cannot download
one. The container has no network and no host Docker daemon, so tests needing either cannot run as L2 scenarios.
Keep tests and README claims portable: never assert a host tool's exact version or path (such as a Chromium
version); resolve the browser via `/usr/bin/chromium` or an environment variable, and make README promises match
the test helper.
