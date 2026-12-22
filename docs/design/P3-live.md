# P3-live: `env=live` scenario policy (conservative v1)

- Base: `ordexa-p3-live` from `b523905` (P3-3 stage B / JUnit adapter). Implements the P3 pre-work
  decision in `docs/PLAN.md` (line 1418) and closes the `env=live` open question of
  `docs/design/P3-adapters.md` §6.
- Policy summary: an active scenario whose `env` is `"live"` runs **once per execution stage** —
  no repeat, no high-risk default 3, no failed-token 3x amplification. `DELIVERY.md` lists, for
  every live scenario in §1, the newest commit where it passed in a task close or milestone
  rerun. v1 is deliberately conservative: the RED/GREEN/L1 inner loop still executes a live
  scenario once each (see §4 "Deviations and limits").

## 1. Runs per stage

- `ordexa/ledger.py` owns the shared choices so callers cannot drift:
  - `scenario_runs(scenario, requirement, failed=False)`: `1` when `scenario["env"] == "live"`,
    even if `failed` is true; otherwise `effective_repeat(scenario, requirement)`, tripled and at
    least 3 after a failed token (existing D-05/T51 rule).
  - `l2_runs(scenario, requirement)`: `1` for `env=live`; otherwise `max(3, effective_repeat(...))`.
- `ordexa/build.py`:
  - `expected(ctx, task, hist)` calls `scenario_runs(..., token in failed)`: a live token is 1
    over high-risk repeat 3, explicit `repeat: 5`, and history of failed L1/close tokens; non-live
    tokens are unchanged.
  - `close_milestone` builds `repeats = {failed: 3}`, then `repeats.update(tokens)` explicitly, so
    the live token's 1 wins over the failed map.
  - `exercise` passes active live tokens as `single` to `runner.execute`; the ordered full rerun
    (milestone or L2 suite) no longer runs a first-round-failing live token twice more alone.
- `ordexa/verifier/job.py` (`live`) and `ordexa/verifier/builder.py` (`_live`) both call
  `ledger.l2_runs`; `verifier/status.py` documents the required runs as 1 for live, else
  `max(3, repeat at D)`.
- `ordexa/runner.py`: `execute(..., single=())` skips the two extra lone reruns for tokens in
  `single` (P2c-1c item 4 stays unchanged for all other tokens).

## 2. `DELIVERY.md` last passing commit

- In `ordexa/deliver.py`, §1's existing loop (requirement priority order, then scenario order)
  collects active scenarios with `env == "live"`. After the §1 table, a blank line and one note
  per live scenario are appended under the same heading; section numbers, columns and the table
  are untouched.
- Source of "last passed": all task `close` records and all `milestone` rerun records **on HEAD's
  history** (`hist.on`; milestone records with `_on` true). A token counts when
  `results[token]["outcome"] == "passed"` and `passed == runs` (and `runs` is non-zero). The record's
  own `ok` is **not** required: another token may have failed and the live token still passed.
  The newest record is selected by `(time, seq)`; `red`/`green`/`l1` records and off-history
  records are ignored.
- Displayed source is the record's commit first 12 characters and `T-xxxx close` or `<M> rerun`
  in the document language:
  - ZH: `- 活环境场景最近一次通过：SC-0042 标题 — \`abc1234def56\`（T-0001 收尾）`; none:
    `- 活环境场景最近一次通过：SC-0042 标题 — 无（未在收尾或里程碑重跑中通过）`
  - EN: `- Live scenario last passed: SC_0042 Title — \`abc1234def56\` (T-0001 close)`; none:
    `- Live scenario last passed: SC_0042 Title — none (not passed in a task close or milestone rerun)`
- New words live in the `ZH` and `EN` tables of `deliver.py` (`live_last`, `live_none`,
  `live_close`, `live_rerun`). A project with no live scenario takes the old path exactly: no
  blank line, no note, byte-for-byte unchanged output. `HANDOFF.md` format is untouched.

## 3. Plan/review display

- `plan.scenario_row` (shared by task cards and review packages) shows `1（live 只跑一次）` /
  `1 (live runs once)` for live scenarios, matching the actual runs per stage; non-live rows keep
  their exact previous text (for example `3（来自风险）`). `coach.write_package`'s
  scenario-details diff also compares `scenario_runs` for repeat changes.
- `words.py` adds `repeat_live` to both languages.

## 4. Deviations and limits

- **Inner loop is not skipped**: PLAN P3's proposal said one run at task close and one at
  milestone (no RED/GREEN runs). v1 instead keeps RED/GREEN/L1 each running a live scenario
  **once**. Ordexa's TDD proof, E07 (token has a test), E09 (counterexample/assertion check) and
  review triggers depend on the test actually failing in RED and passing in GREEN; skipping them
  would lose proof and break those checks. "Only once at close and milestone" in this v1 means
  **not additionally repeated or amplified**; a future policy that forbids live scenarios in the
  inner loop needs its own design (proof downgrade and/or an environment declaration).
- **JUnit whole-command adapter**: it cannot select a single test node or exclude live tests from
  a command. In a stage mixing a live token (repeat 1) with other tokens that need several rounds,
  the configured command still runs for each round (so the live test physically executes inside
  each whole-command invocation), even though the live token's recorded `runs` is 1 and only the
  first invocation maps its result. When every token in that stage is live (or repeat 1), the
  command runs once. Pytest projects run a live token only in its one scheduled round.
- **L2 statements**: `l2_runs` makes live tokens require 1 run in new job/suite messages; signed
  statements from before this policy with 3 runs still satisfy `len(runs) >= need` in
  `verifier.status.result`, so existing non-live keys/verdicts are unaffected.
- **Scope of last-pass records**: only task `close` and `milestone` records on HEAD history count;
  a milestone record need not be approved, only its token result passed; red/green/l1 passes are
  deliberately excluded. The wording mirrors the policy boundary ("收尾或里程碑重跑").
- **Help pages**: `help/plan.md` (1,186 tokens) and `help/delivery.md` (1,200 tokens) are at/near
  the 1,200-token cap, so no help wording was added; README and this design carry the policy.

## 5. Compatibility and tests

- Non-live scenarios, repeats, failure amplification, ordered lone reruns, view/review output,
  DELIVERY without live scenarios, and L2 run requirements for non-live tokens are unchanged.
- `tests/test_live_policy.py` (7 tests, no network or Docker):
  - `ExpectedTests`: `build.expected` returns 1 for live high-risk/default 3, explicit 5, and
    failed history; non-live values match the old formula.
  - `L2HelperTests`: `job.live` and `builder._live` agree and return 1 for live, unchanged
    `max(3, effective_repeat)` for non-live.
  - `RunnerSingleTests`: an ordered full rerun skips the two extra lone reruns for a live token,
    while a non-live first-round failure keeps them.
  - `PlanRowTests`: live row shows the live marker in ZH/EN; non-live row unchanged.
  - `DeliveryRecordTests`: only close/milestone on-history records, `ok=False` token pass counts,
    `passed == runs` required, latest by time then seq.
  - `LiveCliTests`: a real temporary JUnit project with a high-risk live scenario runs RED/GREEN/L1,
    task close and milestone close with `results[SC_0001]["runs"] == 1`; DELIVERY shows ZH/EN
    none wording before close, ZH close commit and source after close, and ZH/EN milestone commit
    and source after the milestone rerun.
  - `NoLiveDeliveryTests`: a project without live scenarios has no live note and keeps §1/§2.
- Budget: core code is **14,978** non-blank lines (`python3 tools/check_budgets.py`), +65 over the
  14,913 lines at `b523905`, below the 16,000 report cap. `tools/build_rules.py --check`,
  `tools/build_omissions.py --check` and `tools/check_budgets.py` pass.
