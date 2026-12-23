# P3-final2 design: build/smoke/p95 adapter templates and `read_runs` batch reads

- Base: `ordexa-p3-final2` from `36fee45` (P3-final1); branch only, no history rewrite.
- Budget: core non-blank lines **15,940 → 15,963** (+23, ≤ +50 target, final ≤ 15,990; P3 cap
  16,000, fails above 16,200). Commands (15), block rules (23) and help/README token limits are
  unchanged. The adapter script lives under `templates/`, so it is not counted in core LOC.
- Delivered: `templates/adapters/junit_check.py`, `templates/adapters/README.md`,
  `ordexa/evidence.py` (`read_runs` only), `tools/package_skill.py` required-file list,
  `tests/test_adapter_templates.py`, `tests/test_perf_read_runs.py`, `tests/test_package_skill.py`,
  `.github/workflows/ci.yml`, README and this design.

## 1. Build / smoke / p95 adapter templates (`templates/adapters/`)

### 1.1 Why templates instead of new commands/rules

The remaining README item “构建/冒烟/P95 适配器” (build/smoke/p95 adapters) is met without
growing core: a copied, committed script emits ordinary JUnit XML with the project's scenario
token, and the existing `runner: junit` adapter (`docs/design/P3-adapters.md`) reads it through
the same strict parser, token validation and E07 rules. No new command, config key or rule is
added, and the script is not imported by Ordexa (`templates/` is distributed in the Skill zip
alongside `templates/pack/`).

### 1.2 Interface and semantics

`python3 junit_check.py <build|smoke|p95> --token SC_0001 [--token ...] [--report <path>]
[options] [-- <argv...>]` (stdlib only, Python 3.9+, no shell):

- **Tokens**: at least one `--token`, each matching `^SC_[0-9]+$`, distinct. One
  `<testcase classname="check" name="<kind> [SC_0001]">` per token; all tokens receive the same
  outcome and failure detail.
- **Report**: `--report` or `$ORDEXA_REPORT` (`--report` wins); the JUnit runner always exports
  `ORDEXA_REPORT` and substitutes `{report}` with a fresh path per invocation. XML is built with
  `xml.etree.ElementTree`, written as UTF-8 `<testsuite>`, `tests`/`failures`/`errors`/`skipped`/
  `time` attributes set; failures use `<failure message="..." type="AssertionError">details</failure>`.
- **Exit codes**: 0 passed (report written); 1 check failed (report written; JUnitRunner accepts
  non-zero exit when a valid report exists); 2 bad arguments, missing command/URL/token/report
  path or report write failure (no report written; JUnitRunner reports D02).
- **Output safety**: command stdout/stderr are merged (`stderr=STDOUT`), decoded with
  `utf-8/replace`, redacted with bounded regexes (Bearer/Basic, key assignments, PEM header,
  AWS/GitHub/GitLab/Slack/Google/Stripe keys, JWT, ≥32-char token-like strings containing a
  digit → `[redacted]`), non-XML control characters removed, then truncated to the last 500
  characters. Redaction happens before truncation; only this tail is written to XML.
- **One-line stdout summary**: kind, passed/failed, message, token count and report path.
- **`build`**: `--timeout SEC` default 1800 (>0, finite); requires `-- <argv...>`. Exit 0 =
  passed; non-zero exit, timeout or spawn error = failure with exit code/timeout and redacted
  output tail. Timeout is a `<failure>`, not `<error>`.
- **`smoke`**: `--url URL` repeatable ≥1 (absolute `http`/`https` only), `--expect-status`
  default `200` (`[1-5]` + two digits or `xx`), `--timeout` per request default 10 (>0). Uses
  `urllib.request` GET. **Redirect policy**: urllib's default handler is used, so 301/302/303/
  307/308 with `Location` are followed and the final status is matched; a 3xx expectation only
  matches a 3xx that is not followed (e.g. no `Location`). 4xx/5xx are read from `HTTPError` as
  statuses; connection/TLS/timeout errors fail the URL. Any mismatch fails the check and lists
  URL (redacted), actual/expected status or error.
- **`p95`**: `--max-ms FLOAT` required >0, `--samples N` default 10 (integer ≥1), `--timeout`
  per run default 300 (>0), requires `-- <argv...>`. Runs the command sequentially N times and
  measures wall-clock milliseconds with `time.monotonic()`. Any non-zero exit, timeout or spawn
  error fails immediately (details name the sample, exit code/timeout and output tail). All
  successful samples use the **nearest-rank** p95: sort ascending, take index
  `ceil(0.95 * N) - 1` (implemented as `(95*N + 99)//100 - 1`; e.g. N=1 → 1st, N=10 → 10th,
  N=20 → 19th). `p95 <= max_ms` passes, otherwise failure details include p95, threshold,
  sample count, formula and per-sample timings.

### 1.3 Configuration, L2 and builder notes

Copy `templates/adapters/junit_check.py` into the project (e.g. `scripts/ordexa_junit_check.py`)
and commit it; `templates/adapters/README.md` gives copy steps, three complete
`init --runner junit --junit-config` JSON examples (build/smoke/p95) and token/report/exit-code
conventions. L2/container notes:

- Committed scripts are extracted from the commit; uncommitted files are unavailable (canary/D02).
- The L2 base image has `python3`; the script installs nothing and never accesses the network by
  itself. L2 containers run `--network none`, so external `smoke` URLs cannot be reached in L2;
  smoke is for builder/host environments or an already reachable in-container URL.
- `p95` measures only the committed command in the clean checkout (dependencies must come from the
  image / `requirements.txt` / npm project image, not runtime installs).
- Outer `junit.timeout` must exceed inner timeouts and total smoke/p95 time (N × per-run timeout);
  otherwise Ordexa reports D02 before the script can write a report.
- Build/smoke/p95 remain separate tokens/checks selected by project config; the existing
  whole-command JUnit limitations (no node filtering/`alone`, degraded pytest identity checks, no
  automatic dependency installation) still apply.

## 2. `evidence.read_runs` batch read

### 2.1 Before / after

`read_runs(root, prefix=RUNS)` used one `git for-each-ref` to list refs, then one
`git cat-file blob <oid>` process **per record**. For N records this is **N+1 git processes**
(200 records = 201 processes; 300 = 301). `write_run` calls `read_runs` to compute the next
sequence, so every record write paid the same cost.

Now it spends **2 git processes** (constant) for any non-empty prefix: one `for-each-ref` and one
`cat-file --batch` whose stdin is all sorted object IDs separated by `\n`. For empty refs (or a
prefix matching no ref) it returns `{}` after the single `for-each-ref` call and never starts
cat-file.

### 2.2 Protocol and preserved semantics

- `for-each-ref` output is sorted by refname, so task grouping and sequence order (zero-padded
  `.../<task>/<seq>`) are unchanged; groups are built by the same `name[len(prefix):].split("/")[0]`
  expression and records receive the same `_ref` field before grouping.
- The batch response is parsed exactly by size: header `<oid> <type> <size>\n`, then exactly
  `size` bytes of content, then the protocol's trailing `\n` (`at = end + 2 + size`). Blob content
  containing newlines, Unicode or JSON whitespace is read safely (not split by lines).
- The header is checked against the requested object ID and must be `<oid> blob <size>` with a
  numeric size; empty output, missing objects (`... missing`), truncated headers/content, missing
  trailing newline or invalid UTF-8/JSON raise an actionable `OrdexaError("S01", "git cat-file",
  ...)` naming the ref/object (instead of silently skipping a record). Empty refs are not an error.
- All existing `prefix` uses (`RUNS`, `MILESTONES`, custom prefixes) call the same batched path.
  `write_run` still computes `seq = len(read_runs(...).get(task, [])) + 1`, writes the blob with
  `hash-object -w --stdin` and updates the ref as before.

### 2.3 Tests

`tests/test_perf_read_runs.py` builds a temporary git repo with 200 run records across two tasks
(120 + 80) using mixed pretty/compact JSON, embedded newlines and Chinese text, seeded in reverse
order with batched `hash-object -w --stdin-paths` and `update-ref --stdin`. It asserts:

- output matches the expected records dictionary (sorted ref order, task grouping, sequence
  order, `_ref`, content);
- monkeypatched `evidence.git` records exactly 2 calls for 200 records (one `for-each-ref`, one
  `cat-file --batch` with all 200 object IDs) instead of 201;
- `prefix=evidence.MILESTONES` and a custom prefix stay separate; each non-empty prefix takes 2
  git calls and an absent prefix takes 1 (no cat-file);
- an empty repository returns `{}` with only `for-each-ref`;
- malformed batch outputs (empty, missing object, truncated, bad JSON) raise `OrdexaError` S01
  with actionable messages;
- `write_run` still produces sequence 1, 2, 3 and readable refs;
- a loose timing guard (200-record read < 5 s) without brittle thresholds.

`tests/test_adapter_templates.py` covers build pass/failure/timeout/control-characters/bad args,
smoke against a local `ThreadingHTTPServer` (2xx, exact status, redirect following, 404/500,
connection error, bad args), p95 pass/failure/nonzero/timeout/spawn error/bad args, the
nearest-rank algorithm and exact `p95 == max_ms` boundary, `--report` vs `ORDEXA_REPORT`, report
write failure, redaction/truncation, and XML parsing through `ordexa.junit.parse_report` with
token/outcome/status checks. The package test now requires `templates/adapters/junit_check.py`
and `templates/adapters/README.md` in the distributed Skill zip; CI runs both new test files.

## 3. Limits and remaining work

- Adapter templates are opt-in copies, not auto-generated by `init`; users must commit the script
  and configure `junit.command` themselves. The script does not install dependencies, manage
  services, retry flaky checks, or parse coverage/JUnit from other tools.
- `smoke` only issues GET and follows urllib's default redirect policy; it has no auth headers,
  request bodies, status lists per URL, or TLS customization. L2 has no network, so external
  smoke cannot pass there.
- `p95` is a single-command wall-clock nearest-rank p95 (not a statistical confidence interval),
  sequential only, and includes process startup; a failed sample stops the run.
- Redaction is best-effort pattern based (like `ordexa.secrets`) and only the last 500 characters
  are kept; a secret split across the truncation boundary could leave a harmless fragment, and a
  novel secret format may not match. Do not print secrets from check commands.
- The script only kills the direct child on timeout (same limitation as Ordexa's runner).
- Core budget after this change is 15,963 / 16,000 (reported cap; fail tolerance 16,200), with
  `read_runs` adding 23 non-blank lines. Remaining README P3 items: non-XLSX single-file
  multi-sheet import and a strong external L2 anchor (CI).
