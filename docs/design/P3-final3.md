# P3-final3 design: JUnit optional node filter + ordered alone reruns, remaining-item closure

- Base: `ordexa-p3-final3` from merged `origin/main` @ `99bf34c` (P3-final2). Branch only; no history
  rewrite, no push.
- Budget: core non-blank lines **15,963 → 16,028** (+65). `tools/check_budgets.py` raises the P3
  core report cap from 16,000 to **16,500** and the failure tolerance from 16,200 to **16,700**
  (same +200 tolerance) for the optional filter schema, filtered round/alone execution,
  fingerprint/file-scan wiring and documentation. Commands (15), block rules (23), SKILL.md and
  help-page token limits are unchanged.
- Delivered: `ordexa/runner.py` (`junit.filter` schema/`junit_config`/`fingerprint`/`invoke_filtered`/
  `execute_junit` filter rounds + alone), `ordexa/build.py` (`exercise` passes `ordered=everything`
  and `single=live`), `ordexa/verifier/job.py` (`junit_files` scans `filter` argv for scripts),
  `tests/test_junit_filter.py` (13 tests), `.github/workflows/ci.yml` (new test file in `unit`),
  `tools/check_budgets.py` (cap), `README.md`, `docs/design/P3-adapters.md` (§1.1/§3.3/§3.4/§6/§7
  and new §8) and this design.

## 1. `junit.filter` configuration

`junit` gains an optional `"filter"` key: a non-empty argv list of non-empty strings with no NUL,
and at least one element must contain the substring `{pattern}`. Violations raise I02 naming
`.ordexa/config.json` and `junit.filter`. `junit_config` normalizes it to a list copy or `None`;
`JUNIT_KEYS` allows `"filter"`. No shell is used: the list is appended to `command` and each
element is substituted literally (no `str.format`, no splitting), so a multi-name pattern inside
one element stays one argv argument. `{report}` substitution and the fresh-report path hygiene are
unchanged.

`JunitRunner.fingerprint()` now contains `"filter": list or None`: changing the filter changes the
environment fingerprint and requires a green rerun (L1/canary compare the fingerprint dict).
`verifier/job.py:junit_files` also scans `filter` argv elements for committed script paths (like
command/canary), and `.ordexa/config.json` is already a result file; `protocol.key_of` already
hashes the whole `junit` object, so the filter is part of the L2 content key. `doctor`/canary need
no new output. With no `filter`, every existing behavior is unchanged (each round runs the whole
command; repeat results come from the first `repeat` invocations; no alone reruns).

## 2. Filtered repeat rounds

`execute_junit(run_root, tokens, repeats, known, everything=False, choose=None, ordered=False,
single=())`:

1. Round 1 always runs the **unfiltered** full command; inventory, E07, untracked handling and the
   first-round results come from its report as before.
2. With `filter` configured and `rounds_count = max(1, max(repeats.values()))`, round r =
   2..rounds_count selects expected tokens that have a unique first-round case in `by_token` and
   `repeats[token] >= r`. If the selection is empty the command is not invoked. Otherwise the
   adapter calls `invoke_filtered`: `command + filter` with every `{pattern}` replaced by the
   selected testcase `name` values, each `re.escape`d and joined with `|` (a single argv element).
3. Filtered reports are parsed only for the selected tokens: other tokens' absence, duplicates or
   skips produce no E07. A selected token missing from a filtered report gets the usual
   error/missing detail for that round (no duplicate E07; `outcome_findings` reports non-execution).
   Duplicates/skips of selected tokens keep the existing E07/detail mapping. Tokens without a
   matchable first-round case are already missing/duplicate/skipped from round 1 and are not
   selected.
4. Each expected token in `by_token` records exactly `repeat` results (round 1 plus its selected
   later rounds), in round order, matching `details`/`rounds`/`results`.

Without `filter`, the code runs all `rounds_count` full-command invocations and maps the first
`repeat` of them, byte-for-byte preserving the old behavior.

## 3. Ordered alone reruns and live (`single`) exclusion

Only when `filter` is configured and `ordered=True` (passed by `build.exercise` as
`ordered=everything`, i.e. milestone/close reruns): each expected token whose **first-round** status
was `failed` and that is not in `single` runs 2 more times with a filter pattern containing only
its own escaped testcase name. Those two results are appended to the token's result/detail lists;
`runs`/`passed` reflect the total, and `outcome` rules are unchanged (failed if any failed, else
error, else skipped, else all passed). If a solo report omits the token or marks it skipped, the
matching error/missing or skipped detail is recorded. Passed/error/skipped first-round tokens,
untracked milestone items and projects without `filter` never run alone.

`build.exercise` passes `single=live` (active `env=live` scenario tokens): P3-live keeps live
tokens at one run per stage, so they do not enter alone reruns even if ordered, and their
`repeats=1` also keeps them out of filtered repeat rounds (live runs only once with the full first
round). This was tested directly through `execute_junit(..., ordered=True, single={...})`.

## 4. Reports and aggregates

- `argvs` contains every actual invocation argv in call order: full first round, filtered rounds
  (only when non-empty), then alone reruns.
- `native_report` keeps `{"format": "junit", "bytes", "sha256", "counts"}`: bytes/sha256 are over
  the concatenation of all actual raw reports in call order and counts are summed over every
  actual report (including filtered and alone reports).
- `rounds` cell shape stays `{"outcome", "ran", "xfail"}`; `details` and `_summarize_junit` results
  stay aligned with each token's result order.

## 5. Tests and verification

`tests/test_junit_filter.py` (13 tests, no network) uses a generated helper script that accepts
`--grep PATTERN` (or `-t`, `--grep=...`), filters its cases with `re.search`, logs argv/pattern/raw
XML per call and varies outcomes per call number. Covered:

- schema errors (non-list, empty list, empty/blank element, missing `{pattern}`, NUL, non-string)
  raise I02 at `.ordexa/config.json` naming `filter`; valid filters normalize; fingerprint changes
  with the filter (including vs no filter and between filters);
- A repeat=3 + B repeat=1 + C repeat=3: 3 invocations (full + two filtered), exact single-argument
  escaped `name1|name2` pattern, argvs count/shape, A 3 / B 1 results, native bytes/sha/counts;
  escaped regex metacharacters stay one argument;
- filtered-round missing token → error/missing detail, skipped → skipped detail, duplicate →
  duplicate detail + existing E07; empty filtered selection skips the invocation;
- ordered alone: first-round failed token reruns twice with its own filter (runs=3, passed
  reflects, argvs/native include them), passed/error tokens not alone, `ordered=False`, no filter,
  and `single` (live) all skip alone; solo missing/skipped details; no-filter ordered run still
  invokes the full command every repeat with no alone;
- L2 `junit_files` includes scripts referenced by `filter` argv.

Commands run (local venv Python 3.14 + pytest 8.4.2):

```
ORDEXA_TEST_PYTHON=/tmp/ordexa-venv82/bin/python /tmp/ordexa-venv82/bin/python -m pytest -q \
  tests/test_junit.py tests/test_junit_adapter.py tests/test_junit_filter.py
# 44 passed in 6.72s
ORDEXA_TEST_PYTHON=/tmp/ordexa-venv82/bin/python /tmp/ordexa-venv82/bin/python -m pytest -q tests/test_flow.py
# 24 passed in 28.27s
ORDEXA_TEST_PYTHON=/tmp/ordexa-venv82/bin/python /tmp/ordexa-venv82/bin/python -m pytest -q \
  tests/test_package_skill.py tests/test_pack_tools.py
# 22 passed in 2.01s
python3 tools/check_budgets.py     # budgets: ok (core 16,028 / cap 16,500 / fails above 16,700)
python3 tools/build_rules.py --check    # rules.json is current
python3 tools/build_omissions.py --check    # omissions.json is current
```

## 6. Documentation closure of remaining P3 items

README's P3-3 and "P3 剩余未做" sections now state:

- JUnit optional `junit.filter` node filtering and `ordered` alone reruns are implemented, with
  no-filter projects keeping the old whole-command repeats/no-alone behavior.
- Limits remain explicit: JUnit test identity is unavailable (`identity: null`, `around: []`),
  the `own` static assertion check is an observation (`missing-test-function:<token>`), no
  hooks/import-origin/AST observations, failure/error map only to ASSERTION/ERROR, and filtering depends
  on the project runner's own name-regex support.
- Non-XLSX multi-table import: Markdown multiple tables, XLSX multiple worksheets and JSON
  multi-record files are already supported; legacy `.xls`, ODS and HTML are not supported.
- Strong external L2 anchors (independent CI adapter / release attestation) are P5 work and remain
  undone; the current GitHub Actions workflow has really passed the `unit` job and the manually
  triggered `verifier-docker` end-to-end job.
- P3-live note: with `filter`, live tokens (single) are excluded from alone and filtered repeat
  rounds; without `filter`, the whole command still reruns when other tokens need rounds.

## 7. Limits

- The adapter does not match test names itself: it escapes and joins the first report's testcase
  names, and the project's runner must implement the filter flag (e.g. `vitest -t`,
  `playwright -g`, `pytest -k`, custom `--grep`). If the runner's regex semantics differ from
  Python `re.escape`/`|` expectations, the filter may not select exactly the intended cases; the
  filtered report is still checked (missing selected token becomes an error result).
- Alone reruns only follow first-round `failed` tokens in ordered runs; failures that appear only
  in later filtered rounds get no alone isolation.
- Without `filter`, no isolated selection or alone rerun is possible, so repeat cost stays
  whole-command.
- Filter patterns are passed as one argv element and are never shell-quoted; no shell is used.
