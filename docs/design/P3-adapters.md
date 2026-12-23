# P3-3 detailed design: generic JUnit adapter (stage A parser + stage B wiring)

- Base: `ordexa-p3-junit` from `45eec73` (P2d-1c / pack templates). Stage A delivered
  `ordexa/junit.py`, `tests/test_junit.py` and this design (no runner/build/CLI wiring).
- Stage B (this branch, `ordexa-p3-junit-b`) wires the adapter through `runner`, `build`,
  `init`/`doctor`/`next`, evidence records and the L2 job as specified in §4, with tests in
  `tests/test_junit_adapter.py`. See §7 for what was implemented, deviations and limits.
- P3-final3 (branch `ordexa-p3-final3`) adds optional `junit.filter` node filtering and ordered
  `alone` reruns (§8), with tests in `tests/test_junit_filter.py`.

## 0. Goal and staging

### 0.1 What is supported

`ordexa run` / `submit` / `close` currently run tests only through `ordexa/runner.py`: it invokes
`<python> -m pytest` with `ordexa_runtime/ordexa_pytest_plugin.py` and reads the plugin's JSON
report. P3 requires adapters for **vitest**, **Playwright** and any command that writes
**JUnit XML**. This design adds one generic adapter (`"runner": "junit"`) that covers all three:

| Tool | Command sketch | Report path injection |
|---|---|---|
| vitest | `npx vitest run --reporter=junit --outputFile={report}` | `{report}` argv placeholder |
| Playwright | `npx playwright test --reporter=junit` | `report_env: "PLAYWRIGHT_JUNIT_OUTPUT_NAME"` |
| pytest (optional) | `<python> -m pytest --junitxml={report}` | `{report}` or `ORDEXA_REPORT` |
| any script | `./scripts/tests.sh {report}` | `{report}`, `ORDEXA_REPORT`, or `report_env` |

The adapter is a **whole-command** runner: it executes the configured argv for the project, gets
one fresh JUnit XML report per invocation, and reads every testcase from it. It does not know how
to ask the tool for a collect-only pass or to filter one test by node ID.

### 0.2 Why stage A first

The JUnit report is untrusted input: a test process (or a committed test script) controls its
bytes. The four hygiene rules in `docs/PLAN.md` §8 P3 are the security boundary:

1. reject `DOCTYPE`/`ENTITY` before XML parsing;
2. use a new report path on every invocation and never read an old file;
3. treat `<error>` as a collection/environment problem, never as an assertion failure;
4. a token found in the report must be on exactly one testcase that was not skipped.

Getting those right, and specifying the config/report mapping, is independent of Run/history/L1
state. Stage A therefore delivers:

- `ordexa/junit.py` — pure standard library parser and validation helpers, no global state, no
  dependency on `runner.py`;
- `tests/test_junit.py` — 16 unit tests covering the parser, hygiene and validation;
- this contract. Stage B adds wiring and integration tests; nobody can half-wire the state
  machine before that review.

### 0.3 Differences from the pytest runner

| Aspect | pytest runner | JUnit adapter |
|---|---|---|
| Report source | plugin JSON written via `ORDEXA_REPORT` | tool-written JUnit XML via `{report}` / env |
| Collection | `--collect-only` pass, AST static scan of uncollected tests | none: test cases are whatever the command reports |
| Selection | passes selected node IDs per round | always runs the configured command; expected tokens are read from the report |
| Failure facts | exception type, traceback frames, `import_home`, `own` static assertion check | only `<failure>`/`<error>` type+message+text, truncated and redacted |
| Runtime observations | hooks, autouse fixtures, module origins, file AST digests, test identity, `around` | none; see §3.3 |
| `xfail` | plugin marker | not represented; `<skipped>` is skipped |
| Node ID | real pytest node ID, e.g. `tests/test_a.py::test_x` | synthetic `junit::<classname>::<name>` (§3.2) |

## 1. Configuration contract

`.ordexa/config.json` keeps `"schema": "ordexa/config@1"`. Existing projects are unchanged:
without a `"runner"` key the runner is `"pytest"`. New keys are committed project configuration
(tool files, editable by the owner and reviewed like other config). For a `runner: junit` project,
`runner` / `junit` changes are part of the commit's L2 content key through the runner-aware key
(§7); pytest projects and all other `.ordexa/` files keep the old key exactly.

### 1.1 Schema

```json
{
  "runner": "junit",
  "junit": {
    "command": ["npx", "vitest", "run", "--reporter=junit", "--outputFile={report}"],
    "filter": ["--testNamePattern", "{pattern}"],
    "report_env": "PLAYWRIGHT_JUNIT_OUTPUT_NAME",
    "token_pattern": "\\[\\s*sc[-_](\\d+)\\s*\\]",
    "timeout": 1800,
    "canary": {"command": ["./scripts/junit-canary.sh", "{report}"]}
  }
}
```

| Field | Required | Type / default | Rule |
|---|---|---|---|
| `runner` | no | `"pytest"` (default) or `"junit"` | any other value is a config error (I02/I03 at load/doctor) |
| `junit` | when `runner == "junit"` | object | unknown keys are config errors |
| `junit.command` | yes | non-empty array of non-empty strings | argv list, **no shell**, `argv[0]` is executed via PATH or a path inside the checkout; `{report}` in any element is replaced by the fresh report path |
| `junit.filter` | no | non-empty array of non-empty strings with at least one `{pattern}` substring | appended after `command` on filtered rounds and alone reruns (§8); `{pattern}` inside an element is replaced by the `|`-joined `re.escape(testcase name)` of the selected tokens from the first full report (never split: a multi-name pattern stays one argv element); NUL rejected; absent means the old whole-command behavior; changes the environment fingerprint and content key |
| `junit.report_env` | no | env var name | `^[A-Za-z_][A-Za-z0-9_]*$`; reserved names (`PATH`, `HOME`, `TMPDIR`, `PYTHONPATH`, `NODE_OPTIONS`, `NODE_PATH`, `LD_PRELOAD`, `LD_LIBRARY_PATH`, `ORDEXA_REPORT`) rejected; setting it also exports the fresh report path under this name |
| `junit.token_pattern` | no | regex string (or compiled pattern in Python API) | default `\[\s*sc[-_](\d+)\s*\]` with `re.IGNORECASE`; must compile; group 1 if it has a capture group else group 0; token is `.strip()`, `-`→`_`, uppercased |
| `junit.timeout` | no | positive number, default `1800` seconds | bool/zero/negative/non-number rejected |
| `junit.canary` | no | object `{"command": [...]}` | same argv rules; run in an isolated empty temp directory; report must parse and contain a `failed` or `error` case |

There is **no fixed `report` filename** in the config. A fixed path makes “new report path per
run” impossible to guarantee, so the path is always generated by Ordexa and passed in; a project
whose tool config hard-codes `outputFile` must override it on the CLI (`--outputFile={report}`)
or via the tool's env variable (`report_env`), or wrap the tool in a small committed script.
`ORDEXA_REPORT` is always exported to the child, even when neither placeholder nor `report_env` is
used, so a wrapper script can read it.

Playwright note: `report_env: "PLAYWRIGHT_JUNIT_OUTPUT_NAME"` works when the Playwright config does
not explicitly set a JUnit `outputFile`; if it does, the env var is not reliable, so remove the
fixed outputFile or pass a CLI/config override.

### 1.2 Command execution, environment and report path

Stage B implementation target: `runner.JunitRunner` (or a small factory returning it), sharing
`temp_root(root, config)` with the pytest runner.

- **cwd**: the clean checkout root (`build.Checkout.folder`). Not configurable; tools take path
  flags if they need a subdirectory. The command must not rely on the working tree.
- **argv substitution**: for every element of `command`, replace every literal `{report}` with
  the round's fresh absolute report path. Do not use `str.format` (braces in tool args are
  literal). No shell (`shell=False`), so no quoting/injection through config values.
- **fresh path per invocation**: create
  `scratch = tempfile.mkdtemp(prefix="ordexa-run-", dir=run.tmp)` and
  `report_path = os.path.join(scratch, "report.xml")`. The directory is new and empty for every
  round, canary, L1 and close run. Nothing is read from a previous path. The scratch directory is
  removed in `finally` after the bytes are read into memory.
- **environment cleanup**: copy `os.environ` minus
  `DROPPED_ENV_JUNIT = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "NODE_OPTIONS",
  "NODE_PATH", "ORDEXA_REPORT", report_env_if_configured)`; record the names actually present in
  `dropped_env`, like pytest does. Then set `ORDEXA_REPORT=<report_path>` and, when configured,
  `<report_env>=<report_path>`. No shell startup files are involved; no config-supplied env map
  in v1 (a wrapper script can set env for the tool). `PYTHONDONTWRITEBYTECODE=1` is harmless for
  Python wrapper scripts and may be set too.
- **timeout**: `subprocess.run(..., timeout=timeout, capture_output=True, text=True)`. On timeout
  or `OSError` raise a runner error (D02-style, see §3.4); never treat it as a test failure. Like
  today, timeout kills the direct child only.
- **exit code**: test runners exit non-zero when tests fail, so a non-zero exit is **not** an
  error when a valid report exists. The report is authoritative. If the report is missing or is
  rejected by `junit.parse_report`, the run is refused before any Run record is written; the
  message includes exit code and the last non-empty stderr/stdout line (redacted, bounded).
- **reading the report**: after the process exits, open `report_path` only if it is a regular
  file and not a symlink (`os.lstat`, `stat.S_ISREG`, then `os.open` with
  `getattr(os, "O_NOFOLLOW", 0)`; `fstat` size <= `DEFAULT_MAX_BYTES` before reading). A missing,
  symlinked, non-regular or over-limit file is a runner error (D02-style). Reading bytes in
  binary and passing them to `parse_report` lets the parser do size/encoding checks. The raw XML
  is never written to evidence (it may contain secrets or host paths); only a bounded summary is
  recorded (§3.4).
- **command availability**: `argv[0]` is resolved as a path inside the checkout if it contains a
  separator and is relative, otherwise via `shutil.which`. Resolve with the actual argv[0] on
  PATH. Dependencies are not installed by the runner: L0/L1 use the builder's installed
  `node_modules` (or `$ORDEXA_NODE_MODULES`); L2 builds a project image from committed
  `package.json` + `package-lock.json` (P3-Node, `docs/design/P3-node.md`) and exposes its
  `/app/node_modules` as a symlink in checkouts/probes/canary directories.

### 1.3 Token naming and uniqueness

- The ledger scenario `SC-0012` has token `SC_0012` (`ledger.py`: `id.replace("-", "_")`).
- JUnit testcase `name` (not `classname`) is searched with the token pattern. Default pattern:
  `[SC-0012]`, `[SC_0012]`, `[sc-0012]`, `[ SC-0012 ]` all produce `SC_0012`; digit count is not
  fixed (`[SC-7]` → `SC_7`). Whitespace around the token inside the brackets and the `sc` prefix
  are case-insensitive; the `-`/`_` separator is either. A token outside brackets is not
  recognized.
- A testcase carrying two distinct tokens is a parse error (`JunitError`): one testcase cannot
  prove two scenarios. Repeating the same token in one name is deduplicated.
- Multiple testcases with the same token are a conflict: `parse_report` keeps them in
  `duplicates` (not `by_token`); `validate` reports it; stage B emits E07 “token X is on N
  tests: …”. A token with no testcase is E07 “no test carries token X”.
- A token on a `<skipped>` testcase is not a pass and not usable: `skipped_tokens` lists it;
  `validate` reports it; stage B emits E07 (same wording as pytest’s skip E07: “scenario test is
  marked skip or xfail” / “was skipped or xfailed”). Untracked skipped testcases are only counted
  in `counts`.
- `token_pattern` may be customized for a tool that wraps titles differently; the resulting
  token must still equal the ledger token (`SC_...`), e.g. `token_re=r"@req:(SC-\d+)"` on a name
  `case @req:SC-0100` yields `SC_0100`.

### 1.4 Minimal changes to `init` / `doctor` / `evidence` / `verifier`

- **`init`**: existing behavior is unchanged and unknown template keys (including `runner`,
  `junit`) are preserved when reloading an existing config. Stage B adds optional
  `--runner pytest|junit` and `--junit-config <json file>` (the file holds the `junit` object);
  `--runner junit` without a valid command (from config or `--junit-config`) is refused with I03.
  No new schema version.
- **`doctor`**: `runner` line becomes adapter-aware. For `pytest` unchanged. For `junit`, validate
  the schema (config error prints one FAILED line naming the key and exits non-zero), print
  `runner  junit <resolved executable or MISSING> command: <argv template>`, run the canary and
  print it; skip the pytest-specific `has_pytest` fix lines. A missing executable is a failed
  doctor/canary line, not a crash.
- **`evidence`**: `evidence.write_run`/`read_canary` already treat records as generic JSON and
  redact all strings; no storage change. Run records gain `"adapter": "pytest" | "junit"` (old
  records without it mean pytest) and, for junit, `"native_report": {"format": "junit",
  "bytes": int, "sha256": first 16 hex of sha256(raw), "counts": {...}}`. The existing
  `argv`, `results`, `inventory`, `collected`, `env`, `dropped_env` fields keep their meanings.
  Canary records use the same `env` fingerprint object, so `build.ensure_canary` /
  `canary_ok` work unchanged once `Runner.fingerprint()` is adapter-aware.
- **`verifier`**: `ordexa/verifier/job.py` reads config from the commit’s tree, so stage B selects
  the adapter from that config and must run the configured command with the verifier’s own
  toolchain/PATH, never the builder’s. If the command/executable is unavailable in the L2
  container, the canary must fail and the job returns an error statement — never a pass. The
  Node/vitest/Playwright runtime gap was delivered by P3-Node (`docs/design/P3-node.md`): the L2
  base image includes Debian `nodejs` + `npm` and `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium`,
  a commit with `package.json` + `package-lock.json` gets a cached project image built with
  `npm ci --ignore-scripts`, and `job.py` exposes `$ORDEXA_NODE_MODULES` (`/app/node_modules`) as a
  `node_modules` symlink in the probe. JUnit reports for Python projects can still use the existing
  container Python (e.g. pytest `--junitxml={report}`).
  `result_files` in `job.py` is pytest-specific (conftests/ini); add the `.ordexa/config.json`
  command entry points and scripts referenced by `junit.command`/`canary.command` to the signed
  “files that can change results” list, including `guard` for `.ordexa/config.json` itself.

## 2. `ordexa/junit.py` (stage A, delivered)

Pure standard library (`math`, `re`, `xml.etree.ElementTree`, `secrets`). Exception:
`JunitError(ValueError)`. No module-level mutable state.

### 2.1 API

```python
JunitError(ValueError)

parse_report(data, *, token_re=None, max_bytes=16*1024*1024, max_text=2000) -> dict
validate(report, expected=None) -> list[str]
acceptable(report, expected=None) -> bool
check_report(data, *, expected=None, token_re=None, max_bytes=..., max_text=...) -> list[str]
```

`parse_report` accepts `str` or `bytes`/`bytearray`/`memoryview`. It returns:

```python
{
  "cases": [
    {"name": str, "classname": str, "time": float | None,
     "token": str | None, "status": "passed" | "failed" | "error" | "skipped",
     "message": str | None, "text": str | None, "type": str | None}
  ],
  "by_token": {token: case},        # tokens carried by exactly one testcase
  "duplicates": {token: [case, ...]},  # tokens on >= 2 testcases
  "untracked": [case, ...],         # testcases with no token, in document order
  "skipped_tokens": [token, ...],   # sorted; unique tokens whose testcase is skipped
  "counts": {"total": int, "passed": int, "failed": int, "error": int, "skipped": int,
             "tokens": int, "untracked": int, "duplicates": int}
}
```

- `message`, `text`, `type` are `None` when absent/empty. `text` is the concatenated text of the
  winning child (including nested elements); `type` is the child’s `type` attribute.
- `time` is a non-negative finite float in seconds, or `None` when missing/invalid.
- `validate(report, expected)` returns human-readable problems: duplicate tokens, skipped
  token-bound testcases, and (when `expected` is given) expected tokens with no testcase.
  `acceptable` is `not validate(...)`. `check_report(data, ...)` parses and validates in one
  call, turning `JunitError` into a one-element problem list — useful to refuse a report in
  stage B without losing the reason.
- Cases are in document order (nested suites included). XML namespaces are ignored on element
  names (matched by local name); standard attributes (`name`, `classname`, `time`, `message`,
  `type`) are unqualified attribute names. Prefixed/namespaced *attributes* are not read; this
  is documented, not an error. Attribute order is irrelevant.

### 2.2 Hygiene rule 1 — reject `DOCTYPE`/`ENTITY` before parsing

Implementation: `_decode` and `_read` in `ordexa/junit.py`, called by `parse_report` before
`xml.etree.ElementTree.fromstring`.

- Input limits first: `max_bytes` is validated as a positive integer; bytes are checked by raw
  length, `str` by UTF-8 encoded length (surrogates are refused).
- Encoding: bytes may be UTF-8 (optional BOM), UTF-16 with BOM (LE/BE); `str` is accepted as-is.
  UTF-32 (BOM) is refused. Invalid UTF-8/UTF-16 is refused with a clear error. NUL characters in
  the decoded text are refused. An XML declaration `encoding=` is checked: only UTF-8/US-ASCII or
  UTF-16 families are allowed, and the declared family must match the decoded byte family; a
  mismatched or unsupported declaration is refused. UTF-16 without BOM is not guessed.
- After decoding (and stripping a leading U+FEFF), the text is scanned with
  `re.compile(r"<\s*!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)` over the **whole decoded text**,
  including comments and CDATA. `<!DOCTYPE`, `<!doctype`, `<!   DOCTYPE`, `<\n!\tDocType`,
  `< ! DOCTYPE`, `<!ENTITY`, `<! entity`, and UTF-16-encoded equivalents all match. Any match
  raises `JunitError("<keyword> declarations are not allowed in JUnit reports (rejected before
  XML parsing)")`. The XML parser therefore never sees a DTD or entity declaration, so external
  entities (`SYSTEM`/`PUBLIC`), parameter entities and internal entity expansion are never
  resolved. Escaped text such as `&lt;!DOCTYPE` is not markup and passes (it is the test’s
  content). The conservative choice to reject a literal `<!DOCTYPE` inside CDATA/comments is
  documented: a report that needs that must be fixed or filtered by the tool.
- After the scan, `ET.fromstring` parses the text. Malformed XML, unsupported constructs,
  `ParseError`, `ValueError`, `LookupError` and `RecursionError` become
  `JunitError("invalid JUnit XML: ...")`. The root local name must be `testsuites` or `testsuite`;
  otherwise `JunitError("not a JUnit report: root element is ...")`.
- Traversal is iterative (no Python recursion limit): `testsuites`/`testsuite` containers are
  walked; `testcase` elements anywhere inside them are collected in document order. Unknown
  elements (`properties`, `system-out`, `system-err`, etc.) are ignored. A testcase with no
  `name` or an empty name is refused. A report with zero testcases (`<testsuites/>`, an empty
  suite, etc.) is refused as `JUnit report contains no testcases` — an empty report is treated
  as a runner/reporting failure, not as “0 passed”.

### 2.3 Hygiene rule 2 — a new report path for every run

Implemented in stage B’s `JunitRunner` (§1.2 and §4), using the parser as the only reader:

- every invocation gets its own `tempfile.mkdtemp(prefix="ordexa-run-", dir=run.tmp)` and
  `report.xml`; the path never repeats across rounds, repeats, canary, L1 or close;
- no fallback to a previous report or to stdout; missing/empty/invalid report is an error (never
  an empty result); the report file must be a regular, non-symlink file within
  `DEFAULT_MAX_BYTES`;
- the scratch folder is deleted after parsing, and the raw XML is never stored in git evidence.

### 2.4 Hygiene rule 3 — `<error>` is a collection/environment problem

`parse_report` classifies each testcase by direct children, with precedence
**error > failure > skipped > passed** (so a malformed testcase with both `<skipped>` and
`<failure>` cannot hide the failure, and `<error>` dominates):

- `<failure>` → `status: "failed"` (assertion failure candidate);
- `<error>` → `status: "error"` (collection/setup/environment problem; stage B maps it to
  `class: "ERROR"`, outcome `error`; it never satisfies a RED assertion requirement);
- `<skipped>` → `status: "skipped"` (never a pass; bound tokens are listed in `skipped_tokens`
  and rejected by `validate`);
- no child → `status: "passed"`.

Only the winning child supplies `message`/`text`/`type`; sibling children are ignored for
details. Multiple `<failure>` children use the first. Stage B maps `<failure>` to
`ASSERTION`, and does not attempt `NOT_IMPLEMENTED`/`MISSING_DEPENDENCY` heuristics from JUnit
messages (see §3.3).

### 2.5 Hygiene rule 4 — token uniqueness and no skipped binding

Implemented by `parse_report` (token assignment and `duplicates`/`skipped_tokens`) and
`validate`/`acceptable`/`check_report`. A token case that is duplicated or skipped is never in
`by_token`; `validate` names every case by `classname::name` when available. Stage B calls
`validate(report, expected_tokens)` on every round’s report and turns problems into E07 findings
(and still records the round only for tokens with a unique, non-skipped case).

### 2.6 Details, redaction and truncation

- `message`, `text`, `type` pass through `secrets.redact` before truncation to `max_text`
  characters (default 2000; `max_text` must be a positive integer). Truncation happens after
  redaction, so a secret cannot be cut in half and survive; empty values become `None`.
  `name`/`classname` are not redacted here (they are identity data); `evidence.write_run`
  redacts every string of a stored record as the second layer.
- Unicode (Chinese names/messages), XML entities (`&amp;`, `&lt;`, `&quot;`), CDATA and nested
  elements inside `<failure>`/`<error>` are decoded/preserved by ElementTree; `text` joins all
  text nodes.
- XML comments and PIs are ignored by the parser; unknown elements are ignored as above.
- `time` accepts standard decimal floats only; `NaN`, `inf`, negatives and non-numeric strings
  become `None`.

## 3. Mapping to the existing runner report and Run record

### 3.1 Per-status mapping

Stage B builds the same `result`/round shapes `runner.summarize` and `verifier/job.report` expect:

| JUnit status | round result (`rounds[token]`) | summary `results[token]` |
|---|---|---|
| `passed` | `{"outcome": "passed", "ran": True, "xfail": False}` | `outcome: "passed"`, `class: None`, `runs: n`, `passed: n`, `type/message: None` |
| `failed` (`<failure>`) | `{"outcome": "failed", "ran": True, "xfail": False}` | `outcome: "failed"`, `class: "ASSERTION"`, `runs/passed`, `type`, `message` (≤200), `where` = classname or nodeid, `first` = `type: message` or message |
| `error` (`<error>`) | `{"outcome": "error", "ran": True, "xfail": False}` | `outcome: "error"`, `class: "ERROR"`, `type`, `message`, `first`, `where` |
| `skipped` | `{"outcome": "skipped", "ran": False, "xfail": False}` | not usable: E07 finding; if recorded for untracked cases, outcome `skipped` |

Round result also carries `case` details internally only as needed; the public keys stay
`outcome`/`ran`/`xfail`. For repeats, a token’s rounds come from successive full-command
invocations; `runs` is the number of rounds expected by `repeats[token]`, `passed` counts
`outcome == "passed"`; a missing token in a round counts as an error result (and E07 “did not
execute” via `runner.outcome_findings` where applicable). If any round failed → summary outcome
`failed` with class `ASSERTION`; else if any round errored → outcome `error`, class `ERROR`;
otherwise `passed` only if every required round passed. `<failure>` is never accepted as
`NOT_IMPLEMENTED`; new-test RED therefore requires `<failure>`, and `<error>` produces an E09
rejection with the error-class message (the existing RED rule for `ERROR`).

`results[token]` has no `at`, `origin`, `inner`, `own` beyond what the table lists; `own` is
supplied separately as `None` (§3.3). For `failed`/`error`, `message` is `case["message"]` if
present, else the first line of `case["text"]`, truncated to 200 chars (already redacted in the
parser); `first` prefixes `type` when present.

### 3.2 Synthetic items, node IDs and inventory

Stage B constructs items for the existing `runner.inventory` / `outcome_findings` helpers from
each parsed report:

- `nodeid = "junit::<classname>::<name>"` (if `classname` is empty, omit it:
  `junit::<name>`). The literal pseudo-file `junit` keeps untrusted `classname` values out of
  path operations (`statics.find`/`edited`, history `owner_files` path checks). If two cases
  produce the same synthetic ID (e.g. repeated parameterized names), append `#2`, `#3` in report
  order. `nodeids = [nodeid]`.
- `tokens = {token}` when present else `set()`; `skip = status == "skipped"`; `error = None`;
  `identity = None`; `around` absent/empty. Untracked cases are items with `tokens = set()` and
  are only run/mapped into `results`/`rounds` when `everything=True` (milestone rerun), where
  they are keyed by their synthetic nodeid like pytest’s untracked tests. In normal runs
  untracked case failures do not fail the task; their counts are in `native_report`.
- `runner.inventory(items, expected, known, report)` produces the existing E07 findings for
  duplicate tokens, missing tokens and skipped testcases, and `by_token`; `report` is a minimal
  dict (`{"deselected": [], "selection": ""}`) or the synthetic metadata. `unknown` is the sorted
  set of tokens in all cases minus `known` ledger tokens. `outcome_findings(by_token, rounds)`
  catches runtime skips/no-execution.
- `collected[token] = {"nodeid": nodeid, "identity": None, "file": None, "around": []}`;
  `record["inventory"] = {token: nodeid}`; `record["failure_class"]` comes from results;
  `record["collected"]` is used by close baseline and rework comparisons exactly as today.
- `hooks = []`, `flagged = []`, `foreign = []`, `uncommitted = []`, `scope = runner.Scope(scopes)`
  (no import roots), `own = {token: None for token in by_token}`.

### 3.3 Capabilities lost or degraded under JUnit

| pytest capability | JUnit adapter behavior | Effect on rules |
|---|---|---|
| test-body identity (`collected.identity`, `around`) | `identity: null`, `around: []`; no plugin hooks | Accepted-test body edits with the same case name are not detected by identity comparison; shared test-side file changes still feed the existing git/static checks, and review triggers still apply. Documented limitation; JUnit has no safe way to read test code identity generically. |
| hooks/autouse/patched/replaced observations | none (`hooks=[]`) | Observation-only; review/repo diff remains the guard. |
| AST own-assertion check (`statics.find`) | `own[token] = None` → `missing-test-function:<token>` observation, never E09 block | RED’s E09 still blocks a passing test; the static “body has own assertion” gate is unavailable for non-Python tools. |
| import origin (`foreign_modules`, `uncommitted`) | empty; E11 import checks do not apply | E11 remains for pytest; L2 container/clean checkout still isolates code. |
| collection errors, `deselected`, config error, `ended` crash | not available; a missing/malformed report is a runner error; `<error>` is an `error` result | E07 for missing cases; `<error>` fails GREEN/submit/close; no “deselected” message (report only has what ran). |
| traceback frames (`origin`, `at`, `own` runtime, exception `module`, `import_home`) | only `<failure>`/`<error>` type/message/text | Failure messages are less precise; hints are message-only; classification is limited to `ASSERTION`/`ERROR`. |
| selecting individual tests / alone reruns | command always runs its configured scope; repeats = full-command rounds; no `alone` rerun for a failed full-order test | With `junit.filter` (§8), repeat rounds r≥2 and ordered `alone` reruns run only selected testcase names; without `filter` the whole command still runs every round and no `alone` rerun happens. |
| untracked tests in normal runs | command may run them anyway; their results are ignored unless `everything=True` | Their failures do not block a task; milestone `everything` includes them. |

### 3.4 Run / flow impact

- **run red/green/refactor**: `build.exercise` branches to the JUnit path for collection/mapping
  but returns the same result dict keys (`by_token`, `results`, `argvs`, `listed`, `gaps`,
  `findings`, `unknown`, `env`, `own`, `collected`, `hooks`, `flagged`, `foreign`,
  `unsupported`, `uncommitted`, `scope`, `rounds`). `_record`, `_red_judgement`, E07/E08/E09/E10/
  E11/E12 logic and Run writing are reused unchanged. A JUnit parse/hygiene failure raises a
  D02-style `OrdexaError` (like pytest writing no report) and writes no Run.
- **submit / L1**: `execute` runs the command for the requested tokens in fresh checkouts; L1
  compares `results` outcome/passed/runs and `env` fingerprint exactly as today. `fingerprint()`
  for JUnit returns `{"runner": "junit", "command": [...], "filter": <list or None>,
  "token_pattern": <pattern source>, "report_env": <name or None>, "executable": <resolved path
  or None>}` (no Python/pytest fields); the existing `submit` environment check compares dicts,
  so a changed command, filter or executable path requires a green rerun. `plugins` is `None`.
- **close / milestone**: `exercise` with `tokens` (close) uses the JUnit path; `everything=True`
  (milestone) additionally records untracked cases in `results`/`rounds` keyed by synthetic
  nodeid so `_everything`/E22 sees full-suite outcomes. `failing`, `missing`, review triggers
  are computed from the same result fields.
- **Evidence**: each Run record carries `adapter: "junit"` and `native_report` summary; `env`
  is the JUnit fingerprint; `dropped_env` lists removed variables; `argv` stores actual argv
  including the fresh temp report path (as pytest argv already stores checkout paths).
- **canary**: parser self-test always runs (built-in XML with passed/failed/error/skipped cases;
  also asserts that a DOCTYPE payload is refused). If `junit.canary.command` is configured, it
  runs in a fresh temp folder with a fresh report path and must produce a report with ≥1
  `failed`/`error` case; otherwise D01 fails. Without `canary`, doctor says `parser-only canary`
  and `ok` is true with that explicit detail. Fingerprint is stored in the canary record so a
  changed command/path invalidates it.
- **L2**: `job.py` selects the adapter from the commit config, uses its own toolchain, and
  passes the result through the existing `report()`/sign pipeline; unknown/unsupported command
  availability fails the canary → error statement. `verifier/install.py` self-tests remain
  pytest-based; stage B should add a JUnit fixture self-test (script writing XML) to the toolchain
  probe or leave as an explicit follow-up.

### 3.5 Risks and limits

- **Report forgery by test code**: like pytest’s plugin report, the tested project runs in the
  same process/user as the report writer and can write a forged XML report or overwrite the
  report env path. L0/L1 remain self-verified; L2’s container/one-shot runner is the isolation
  boundary. The signature only attests what the verifier ran.
- **Report path trust**: the path is unguessable only by obscurity (fresh temp dir); the child
  receives it via argv/env and can inspect it. Ordexa protects *reading* (fresh dir, no old
  file, regular/no-follow, size cap) not against a malicious child writing it.
- **Untrusted names**: `classname`/`name` are arbitrary strings. Synthetic node IDs keep them
  out of filesystem paths; messages/finding locations are display-only and redacted at record
  write. `name` itself is not redacted in the parser (tokens/identity rely on it), so a secret
  placed in a test name would still be stored in `collected` unless stage B applies
  `secrets.redact_all` (it does at `write_run`; also redact in displayed node IDs if needed).
- **Command trust**: `junit.command` is committed configuration executing arbitrary code, like
  tests themselves. Stage B must not pass config values through a shell and must document that
  `result_files`/L2 include config command entries.
- **No isolation of child processes** beyond `subprocess.run` timeout; a command spawning
  detached children can outlive the call (same as existing pytest runner).
- **Performance / repeats**: whole-suite command runs per round; a repeat of 3 reruns the whole
  suite 3 times. Milestone/close cost is higher for large suites.
- **Parsing limits**: 16 MiB report bytes, 2000 chars per message/text field; huge failure
  output is truncated (after redaction). XML with nested unknown elements is ignored; only
  standard JUnit structure is understood.

## 4. Stage B implementation checklist (delivered; see §7 for deviations)

1. **Adapter config** (`ordexa/runner.py`, ~40 lines; keep `ordexa/junit.py` pure):
   `adapter(config)` → `"pytest"|"junit"`; `junit_config(config)` validates the schema in §1.1
   (types, unknown keys, reserved `report_env`, positive timeout, compiled token regex), raises
   `OrdexaError("I02", ".ordexa/config.json", ...)` with a clear hint. Share it with `init` and
   `doctor`. Resolve `argv[0]` helper (`shutil.which` or checkout-relative path).
2. **`JunitRunner`** (`ordexa/runner.py`, ~150–200 lines):
   - `__init__(root, config, …)`: `self.tmp = temp_root(root, config)`, template, timeout,
     token_re, report_env, `dropped` list;
   - `fingerprint()` per §3.4; `describe()`/`label` for error locations (`run.python` is
     pytest-specific in `build.ensure_canary` and `doctor`);
   - `invoke(run_root)` per §1.2: fresh scratch dir, substitute argv, clean env, run subprocess
     with timeout, read report bytes safely, remove scratch, return `(report_dict, argv, raw_bytes,
     returncode)`; parse via `junit.parse_report(bytes, token_re=..., max_text=...)`; convert
     `JunitError` to `OrdexaError("D02", ...)` with a hint (`ordexa doctor`), never write a Run;
   - `canary()` per §3.4 (parser self-test + optional command canary), returning
     `{"runner": "junit", "ok": bool, "detail": str, "env": fingerprint(), ...}` and a compatible
     `"pytest": None`/absent key;
   - `execute_junit(run_root, expected_tokens, repeats, ordered/everything, known_tokens)`:
     invoke `max(repeats.values(), default=1)` rounds (or 1 for only untracked), parse each
     report, synthesize items per §3.2, call `runner.inventory`, map rounds/results per §3.1,
     validate each report with `junit.validate` and map duplicates/skips/missing to E07 findings
     and `outcome_findings`, collect `unknown`, `listed`/`gaps` for `everything`, `native_report`
     summary;
   - Refactor `build.exercise` with a small adapter branch (keep pytest path byte-for-byte
     equivalent), reusing all post-processing; update `ordexa/build.py._record`,
     `ensure_canary`, `cli.py`/`doctor.py` for `adapter`/`label`/no-pytest fields, and
     `runner.py` imports. Update `help`/README only after wiring works.
3. **CLI/config**: `init --runner`/`--junit-config` (§1.4), `doctor` adapter line and canary;
   keep existing `--python` behavior for pytest. Add clear config validation errors.
4. **Evidence**: add `adapter` to `_record`; add `native_report` summary; unchanged canary shape.
5. **Verifier**: `verifier/job.py` selects adapter from commit config, uses its own toolchain,
   includes config/command scripts in `result_files`; `verifier/help/verifier.md` note JUnit
   command support and container runtime limits. Do not claim L2 pass for unavailable commands
   (canary failure → error statement). Node/Playwright JS in the container is supported by
   P3-Node (`docs/design/P3-node.md`): Debian `nodejs`/`npm` in the base image,
   `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium`, cached project images built from committed
   `package.json` + `package-lock.json` with `npm ci --ignore-scripts`, and a `node_modules`
   symlink in checkouts/probes/canary directories (limits remain documented in P3-node).
6. **Tests** (`tests/test_junit_adapter.py`, see §5): helper Python scripts writing JUnit XML
   (pass/fail/error/skip, DOCTYPE, missing, symlink, slow/timeout, wrong path) run through
   `JunitRunner` and full CLI projects (red → green → submit → close; L1; doctor/init; canary;
   repeats; untracked milestone). No network/vitest/playwright install required.
7. **Docs**: update `README.md` progress line, `help/failures.md`/`help/verifier.md` carefully
   (help pages are at the 1200-token cap), and `tools/check_budgets.py` only if the plan raises
   the core cap (§6).

## 5. Test matrix

### 5.1 Stage A (delivered in `tests/test_junit.py`, 16 tests, all pass)

| Area | Covered cases |
|---|---|
| Normal | single `<testsuite>`, nested `<testsuites>`, multiple cases, classname/time, passed/failed/error/skipped, counts, untracked, skipped_tokens, attribute order, unknown elements ignored |
| Tokens | default `[SC-0012]` / `[sc-0012]` / `[ SC-0012 ]` / `[SC_0012]` / `[SC-7]`, no-token and non-token text untracked, same token twice in one name, two distinct tokens refused, custom regex with group / compiled / no group, invalid regex, token only in name not classname, empty capture refused |
| Precedence/details | skipped+failure → failed, failure+error → error, two failures use first, self-closing skipped, nested error text concatenated, CDATA/escapes/Chinese |
| Hygiene | DOCTYPE / lowercase / mixed case / whitespace/newline variants, `<!ENTITY`, external entity `SYSTEM file://`, UTF-16 encoded payloads, comment/CDATA-containing declarations conservatively refused, escaped `&lt;!DOCTYPE` accepted as text |
| Bad input | empty/whitespace/not XML/malformed/duplicate attribute, wrong root, zero testcases, missing/empty testcase name, non-str/bytes, invalid UTF-8, NUL, UTF-32, unsupported/mismatched encoding declarations, unpaired surrogate |
| Limits/redaction | UTF-8 BOM, UTF-16 BOM LE/BE, `max_bytes` over-run for str and bytes, invalid `max_bytes`/`max_text`, secret redaction in message/text/type before truncation, `max_text` truncation, time parsing valid/invalid |
| Validation helpers | duplicates (2 and 3 cases), skipped bound token, missing expected token, `validate` ordering, `acceptable`, `check_report` for good/missing/hygiene/malformed, no cross-call state |

### 5.2 Stage B planned tests (no network)

| Area | Test shape |
|---|---|
| Command/report path | helper script writes XML to `sys.argv[1]` or `$ORDEXA_REPORT`; assert fresh path per round, old report in checkout never read, missing report → D02-style error, symlink report refused, empty/DOCTYPE report refused, oversize report refused |
| Env/cwd/timeout | script prints cwd/env; assert clean checkout cwd, dropped `PYTEST_ADDOPTS`/`PYTHONPATH`/`NODE_OPTIONS`, `ORDEXA_REPORT`/`report_env` point to fresh file, timeout → error not failed Run |
| Repeats/outcomes | script varies result per round via a counter; pass/fail/error/skip mapping; `<error>` fails GREEN/submit, never satisfies RED; skipped token E07; duplicate/missing token E07; untracked failures ignored in run but included in milestone `everything` |
| Canary/doctor | parser canary passes; configured canary script with failure passes; canary always-passing report fails D01; bad config/exe/missing executable doctor lines; init flags |
| End-to-end CLI | minimal temp project with a script command (e.g. tests script that checks src logic and writes JUnit): `begin` → `red` → `green` → `submit` → `close`, identity/failure-class limits, review triggers; changed runner config requires green rerun |
| Verifier/L2 | `job.job`/`report` with JUnit adapter on a temp repo; unavailable command → error statement; signature/audit unchanged; result_files includes config/command files |

Stage B tests are delivered in `tests/test_junit_adapter.py` (13 tests: unit runner/config/canary/report
hygiene, CLI init/doctor/next, full CLI red→green→submit→close plus milestone everything, L2 job tests).

Existing test commands for stage A:

```
ORDEXA_TEST_PYTHON=/tmp/ordexa-venv82/bin/python /tmp/ordexa-venv82/bin/python -m pytest -q tests/test_junit.py
python3 tools/check_budgets.py
python3 tools/build_rules.py --check
python3 tools/build_omissions.py --check
```

## 6. Budget and open questions

**Budget (stage A)**: `ordexa/junit.py` is 227 non-blank lines; core LOC was **14,302** / 14,500
reported cap (14,700 failure tolerance).

**Budget (stage B, delivered)**: core LOC is **14,913** (`python3 tools/check_budgets.py`), +611
over stage A. `tools/check_budgets.py` raises the P3 core report cap to **16,000** and the failure
tolerance to **16,200** (same +200 tolerance as §9.1). The extra lines over the original 300–450
estimate are the full adapter path: schema validation, safe report reader, parser/command canary,
whole-command round mapping/validation (including multi-round native reports), build/doctor/CLI
branching, and the L2 probe/result-file guard. Actual usage stays well below the 16,000 cap.

**Budget (P3-final3, delivered)**: core LOC is **16,028** (`python3 tools/check_budgets.py`), +65
over 15,963 after P3-final2. `tools/check_budgets.py` raises the P3 core report cap to **16,500**
and the failure tolerance to **16,700** (same +200 tolerance) for the optional filter schema,
filtered round/alone execution, fingerprint/filter-file wiring and docs; see §8.

**Open questions / `env=live` semantics (small note, P3 pre-work requirement)**:

- **Resolved by P3-live v1** (`docs/design/P3-live.md`, branch `ordexa-p3-live`): an active
  `env=live` scenario token runs once per stage (no repeat/high-risk/failed amplification; v1 keeps
  RED/GREEN/L1 once each), `DELIVERY.md` lists each live scenario's last passing task-close or
  milestone-rerun commit, and `job.live`/`builder._live` share `ledger.l2_runs`. The JUnit
  whole-command caveat (other tokens' rounds still invoke the configured command) is recorded
  there.
- Historical note: PLAN P3 asked to decide how `env: live` scenarios run at close and milestone;
  the recommended policy was one run per task close and one per milestone close (no repeat
  amplification, no RED/GREEN runs), with DELIVERY.md listing the last passing commit per live
  scenario. The JUnit adapter is whole-command, so P3-live records the JUnit physical-invocation
  limit rather than excluding tests from the command.
- Should the L2 container gain a pinned Node runtime for vitest/Playwright JUnit commands, or
  is builder-side L0/L1 enough until P5 CI/L2 work? **Resolved by P3-Node**
  (`docs/design/P3-node.md`): Debian `nodejs npm` in the base image, `package-lock.json`
  `npm ci --ignore-scripts` project images, and `node_modules` symlinks in checkouts/probes/canaries.
- Should stage B add a `junit.filter_template`/node-id selection mechanism (to avoid whole-suite
  runs per round and enable alone reruns), or keep the whole-command model until measured cost
  requires it? This design keeps whole-command for the first wiring.


## 7. Stage B implementation status (delivered)

Implemented in `ordexa-p3-junit-b`:

- **Config/adapter** (`ordexa/runner.py`): `adapter(config)`, `validate_junit`, `junit_config`,
  `resolve_executable`, `create(root, config)`, `label(root, config)`. Default stays `pytest`;
  `runner: junit` validates the §1.1 schema, rejects unknown keys/reserved `report_env`/bad timeout/
  bad regex with `I02`, and `{report}` is substituted literally (no `str.format`).
- **`JunitRunner`**: `fingerprint()` (per §3.4), `invoke()` (fresh `ordexa-run-*` scratch dir per
  call, checkout cwd, no shell, env cleanup including `PYTEST_*`, `NODE_OPTIONS`, `NODE_PATH`,
  `PYTHONPATH`, `ORDEXA_REPORT` and configured `report_env`, timeout, strict regular/non-symlink/
  size-capped report read, D02 errors including exit code and redacted tail), `canary()` (parser
  self-test with passed/failed/error/skipped cases + DOCTYPE refusal, optional command canary in a
  fresh empty temp cwd; missing main executable fails D01), `execute_junit()` (whole-command
  rounds, synthetic `junit::classname::name` node IDs with `#2` suffixes, token/status mapping,
  duplicates/skips/missing E07 findings, untracked counts and milestone `everything` inclusion,
  `native_report` summary).
- **Build/CLI/doctor**: `build.exercise` branches to the JUnit path while the pytest branch keeps
  its behavior; `_record` adds `adapter: "pytest"|"junit"` and (junit) `native_report`;
  begin/reopen records carry `adapter`; `ensure_canary` and environment-mismatch errors use the
  adapter label. `init` adds `--runner pytest|junit` and `--junit-config <file>` (existing config
  behavior and unknown-key preservation unchanged; missing junit command with `--runner junit` is
  `I03`). `doctor` validates the schema (one `runner FAILED` line, non-zero), prints
  `runner  junit <exe|MISSING> command: <argv>` and the parser-only/command canary without pytest
  fix lines. `next` warning and milestone environment display are adapter-aware.
- **L2**: `verifier/job.py` selects the adapter from the commit config; JUnit jobs extract the
  commit into a probe checkout, run the commit's command through the verifier's own PATH/Python,
  require the canary, and map missing/failed commands or reports to error statements (never a
  pass). `result_files` includes `.ordexa/config.json` and scripts named by `junit.command` /
  `junit.canary.command` (in addition to the existing pytest list). `protocol.left_out` is
  restored to its old rule (all `.ordexa/` stays out of keys and checkouts/probes; the job passes
  the config to the runner in memory). For a valid `runner: junit` config, `protocol.key_of` /
  `protocol.Git.key` derives the key from the old kept rows plus a canonical hash of only
  `{"runner": "junit", "junit": <value>}`; pytest, missing, invalid and non-junit configs keep the
  exact old SHA-256 key. Request creation, builder dedupe and the job check all use `Git.key`.
  Signing/audit protocol shapes are unchanged.
- **Tests**: `tests/test_junit_adapter.py` (15 tests) covers schema validation, executable
  resolution, fresh paths/env/cwd/cleanup, missing/symlink/directory/oversize/DOCTYPE/empty/old
  reports, timeout, parser/command/missing-executable canary, status/repeat/missing-round mapping,
  duplicate/missing/skipped E07, CLI init/doctor/next, a real CLI JUnit project
  `init(runner=junit)→intake→scope→begin→red→green→config change→green→submit→review→close→close M1`,
  and host-simulated L2 `job.job` success/unavailable-command/missing-report; key tests cover
  old `key_of` behavior, pytest key stability across config edits, and JUnit key tracking only
  runner/junit fields.

### Deviations and notes

- **Canary cwd**: the command canary runs with cwd = a fresh empty temp directory as §1.1 says;
  relative file arguments that exist under the project root (e.g. `python script.py {report}`) are
  resolved to absolute paths so a committed script can still be invoked from that empty cwd.
- **Multi-round `native_report`**: one invocation matches `{"format", "bytes", "sha256", "counts"}`
  exactly. With repeats, `bytes`/`sha256` cover the concatenated raw reports and `counts` are
  summed across all rounds; the raw XML is never stored.
- **Content key**: `protocol.left_out` keeps its exact P2d behavior (all `.ordexa/` paths,
  including `.ordexa/config.json`, are left out of the key and L2 checkouts/probes), so every
  existing pytest project keeps its old SHA-256 key and signed L2 suites stay valid. Instead,
  `protocol.key_of(ls_tree, config=None)` / `protocol.Git.key` add, only for a valid
  `runner: junit` config, a domain-separated canonical hash of `{"runner": "junit", "junit":
  <value>}` to the old kept rows: unrelated config fields (path, verifier, classes, python, ...)
  do not change the key, while `junit.command`/`canary`/`timeout`/etc. and changing runner to or
  from junit do. Invalid, missing or pytest configs return the exact old key. JUnit probes still
  receive the config in memory; committed command scripts stay extracted from the commit.
- **`junit.command` absent executable**: doctor prints `MISSING` and exits non-zero; `canary()`
  fails D01 rather than accepting parser-only. Runtime invocation still resolves `argv[0]` per
  checkout, so a checkout-relative script missing from a particular commit is a D02 error.
- **Matrix/help docs**: `help/build.md`, `help/verifier.md` and `help/evidence.md` are at the
  1,200-token cap (1,196/1,197/1,195), so no help-page wording was changed; README and this
  design carry the new adapter documentation.

### Not implemented / limits (unchanged or explicit)

- **`env=live` policy** (§6 open question): implemented by P3-live v1 (`docs/design/P3-live.md`);
  stage B itself had no live special-casing. JUnit's whole-command adapter still executes every
  configured invocation when other tokens need rounds; P3-live records that caveat.
- **Node / vitest / Playwright runtime in L2 container**: delivered by P3-Node
  (`docs/design/P3-node.md`) after stage B. The base image now has Debian `nodejs` + `npm` and
  `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium`; L2 JUnit projects with committed
  `package.json` + `package-lock.json` build a cached project image with
  `npm ci --ignore-scripts --no-audit --no-fund` and expose `node_modules` to checkouts, the probe
  and canary directories. Limits (unchanged): Playwright browsers are not downloaded, pnpm/yarn
  locks are unsupported, only a single root `node_modules` is exposed, and package lifecycle
  scripts never run. `verifier/install.py` self-test remains pytest-based.
- **Whole-command cost / selection**: without `junit.filter` there is no node-id filtering and
  no `alone` rerun; every repeat reruns the whole configured command. P3-final3 adds the optional
  `junit.filter` template (§8): configured projects run later repeat rounds and ordered `alone`
  reruns only for selected testcase names, while the first round stays a full unfiltered run.
- **Degraded pytest capabilities under JUnit**: `identity: null`, `around: []`, `own: null`
  (`missing-test-function:<token>` observation), no hooks/import-origin/AST checks, no
  collect-only/deselected/config-error/ended-process reporting, `<failure>` maps only to
  ASSERTION and `<error>` to ERROR, skipped tokens are unusable (E07), untracked failures are
  ignored in normal runs and included only in milestone `everything`.
- **Report trust**: the tested code/user can still forge a report written to the fresh path; L0/L1
  are self-verified and L2's container is the isolation boundary. Report read hygiene (fresh path,
  no symlink, regular file, 16 MiB cap, DOCTYPE/ENTITY rejection before XML parsing) is enforced.


## 8. P3-final3: optional `junit.filter` and ordered `alone` reruns

- **Config**: `junit.filter` is an optional non-empty argv list of non-empty strings, no NUL, and
  must contain at least one `{pattern}` substring (rejected with I02 naming
  `.ordexa/config.json` and `junit.filter`). `junit_config` returns the normalized list or `None`;
  `JunitRunner.fingerprint()` includes `"filter": list or None`, so changing the filter changes
  the environment fingerprint and requires a green rerun. `verifier/job.py:junit_files` also scans
  filter argv elements for committed script paths (`.ordexa/config.json` is already included);
  `protocol.key_of` already hashes the whole `junit` object, so the filter is part of the L2
  content key. `doctor`/canary need no special output; `filter` absent keeps every prior behavior
  byte-for-byte.
- **Filter invocation**: a filtered call appends `filter` to `command` as one template; each
  filter element replaces every literal `{pattern}` with `|`-joined `re.escape(name)` values taken
  from the first full report's `by_token` cases for the selected tokens. Replacement happens inside
  the element (no splitting), so a pattern covering several testcase names stays a single argv
  element. `{report}` substitution and clean env/cwd/timeout/report hygiene are unchanged.
- **Rounds**: round 1 always runs the unfiltered `command` (inventory, E07, untracked and first
  results come from it). With `rounds_count = max(1, max(repeats.values()))`, for each
  r = 2..rounds_count the selected tokens are expected tokens with a unique first-round case and
  `repeats[token] >= r`; if none are selected the invocation is skipped. Selected tokens are read
  only from that round's filtered report: other tokens' absence/duplicates/skips produce no E07;
  a selected token missing from the report is recorded as an error/missing detail for that round
  (existing later-round semantics: no duplicate E07, `outcome_findings` reports no execution);
  duplicates/skips of selected tokens keep the existing E07/detail mapping. Each token gets exactly
  `repeat` results (first round + its later filtered rounds), in round order. Without `filter`,
  all rounds still run the whole command and repeat results are taken from the first `repeat`
  invocations as before.
- **Alone**: only when `filter` is configured and `execute_junit(..., ordered=True)` is passed
  (`build.exercise` passes `ordered=everything` for milestone/close reruns). Each expected token
  whose first-round status was `failed` and that is not in `single` (`build.exercise` passes the
  active `env=live` token set as `single`) is run twice more with a filter pattern containing only
  its escaped testcase name. Those two results are appended to the token's results/details, so
  `runs`/`passed` reflect the total; a missing/skipped/duplicate case in a solo report records the
  matching error/skipped detail. First-round `error`/`skipped` tokens, passed tokens, untracked
  milestone items, live (`single`) tokens and projects without `filter` are never run alone.
- **Aggregates**: `argvs` lists every actual invocation argv in call order (first full round,
  filtered rounds, alone reruns); `native_report` keeps `{format, bytes, sha256, counts}` with
  bytes/sha256 over the concatenated raw XML of all actual invocations and counts summed over all
  of them; `rounds`/`details`/`results` stay aligned per token.
- **Tests**: `tests/test_junit_filter.py` (13 tests, no network) covers filter schema/I02,
  fingerprint changes, escaped multi-name single-arg patterns, repeated filtered rounds with exact
  argv/native summary, missing/skipped/duplicate filtered-round semantics, empty selection skip,
  ordered alone and its missing/skipped solo details, the `ordered`/`filter`/`single` gating and
  no-filter regression, plus L2 `junit_files` filter scanning. Existing `tests/test_junit.py` and
  `tests/test_junit_adapter.py` stay green; CI's unit list includes the new file.
- **Limits**: the filter only works with a project test runner that accepts a name regex and
  prints JUnit XML for the matching cases; names are matched by the runner's own semantics (the
  adapter only escapes and joins them). Without a filter, repeats remain whole-command and no
  alone isolation exists. Alone reruns only trigger from first-round `failed` tokens (ordered), not
  from later filtered rounds. `identity`, `around`, `own` and other pytest-only observations remain
  unavailable exactly as in §3.3.
