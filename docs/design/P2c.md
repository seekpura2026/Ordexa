# P2c detailed design: milestones, delivery documents, export and DEMO (v3)

- Base: `main` at f43fe95 (PLAN v4.29).
  - Every code `file:line` is at that commit; paths are under `ordexa/` unless they say otherwise.
  - "PLAN n" is line n of `docs/PLAN.md` at f43fe95.
- Status: v3.
  - It follows three red teams and the lead's decisions on every finding (Review history).
  - It is to become `docs/design/P2c.md`, part of the PLAN's P2c spec. Where they differ, the PLAN text rules.
- Conventions:
  - **Proposal** marks something the PLAN does not say; **Departure** marks a difference from PLAN text.
  - Line estimates are core lines as `tools/check_budgets.py:41-53` counts them.

## Changes from v2

| Finding | Resolution | Section |
|---|---|---|
| Split | P2c becomes P2c-1 then P2c-2, each implemented, reviewed and merged in turn. P2c-1: milestones, the rerun and review, the RED-proof signals, the delivery status for `next` and `verify`. P2c-2: delivery documents, `handoff`, export and E20, the secret-text check, DEMO | §0 |
| C1 | While any live task is not DONE, an untokenized test failure of any class is listed, not a failure. Once every live task is DONE it fails. This replaces A7's NOT_IMPLEMENTED-only rule | §1.4 |
| C2 | `next` prints a reopen only for tokenized failures (the token's task). An untokenized failure prints "fix it, commit, then `ordexa close <M>`", with any owner guess only in a detail line | §1.4, §1.10 |
| C3 | A failed rerun with checkout problems (E11) reuses the run path's specific hints from the record. `ordexa doctor` only when there are none | §1.10 |
| C4 | Lead item (a) becomes two display-only signals: "assertion outside the test function (<file:line>)" and "went green with no src change". They replace v2's test-side diff window, so C14 is void | §1.7 |
| C5, C15 | E20 checks content patterns and symlinks only. A value containing `EXAMPLE` never matches; a PEM private-key header in a test-side file is an observation; `write_run` redacts matches | §2.5, §2.6 |
| C6 | `add` refuses a `milestone` change on a task whose milestone has an open non-self rejection | §1.2 |
| C7 | One rerun key K decides "nothing to rerun", R.fail, R.rej and R.norun. The approval binding is unchanged. `uncovered` is derived, not stored | §1.3, §1.10 |
| C8 | The package lists untokenized test code lost since the milestone base | §1.8 |
| C9 | Milestone records move to `refs/ordexa/milestones/<M>/<seq>`. Names are unique ignoring case and never equal a task ID | §1.2 |
| C10 | With no current rerun, R.rej prints the rerun first and puts the reopen in a detail line | §1.10 |
| C11 | The secret-text check moves to the shared batch path and `review`. Reasons that `next` prints never copy failure messages | §2.6, §1.10 |
| C12 | HANDOFF.md lives at the repository root (PLAN 471). Its state line uses the delivery status. The history-less zip is named `-no-history`. The "nothing is written" wording is fixed | §2.4, §2.5 |
| C13 | DEMO keeps the scope confirmation (part of D8; a Departure from PLAN 330). An open rejection holds a DEMO milestone. Switching back is judged under the proposed profile and must reopen every task closed under DEMO. `met()` and R.unmet are dropped | §2.7 |
| Lead on v2 §2.18 | Accepted: the status line names the full rerun's commit (A10); the approval binding is members, closes and counted tree; D8; P9 with the quote I02 (high-confidence patterns). D3 and D6 go into the PLAN text with this spec. Weak signals refuse nothing | §1.6, §1.9, §2.3, §2.5, §2.7 |
| Document | v1's option analysis and the v1/v2 discussion moved to "Review history" | end |

## 0. Scope, order and budget

**Order.** P2c is step 3 of P2 (PLAN 798); it splits into two steps. P2d (verifier), P2e (Playwright) and the P2 gate
follow (PLAN 795-801).

| Step | Holds |
|---|---|
| P2c-1 | the cap in `check_budgets`; the `milestone` field and states; `close <M>` with the full test inventory and E22; `review milestone` and its package; `next`'s milestone steps; the delivery status for `next` and `verify`, with E19(b); lead items a, b, c, e; task closes record `review`; 0.4.0 |
| P2c-2 | DELIVERY.md, HANDOFF.md, `handoff` and `next`'s document steps; `handoff --export` and E20; the secret-text I02 and redaction; DEMO |

At the end of P2c-1, `next`'s last step says "Everything is done (delivery documents arrive in P2c-2)", as
`coach.py:74-79` does today.

**Budget.** Core is 7,179 lines. The owner's P2 cap is 11,000, failing above 11,200 (PLAN 1184, 1230, 1325).
Calibrated = design × 1.5 to × 2.0; central × 1.75.

| Step | Design | Calibrated | Central | Core after (central) |
|---|---|---|---|---|
| P2c-1 | 344–471 (§1.17) | 516–942 | ~715 | ~7,890 |
| P2c-2 | 264–361 (§2.15) | 396–722 | ~545 | ~8,440 |
| P2d, low confidence (its setup script counts) | 330–510 | 495–1,020 | ~735 | — |
| rest of the tamper corpus; P2e | 0–60 | 0–120 | ~55 | — |
| **All of P2** | **938–1,402** | **1,407–2,804** | **~2,050** | **~9,230 (8,590–9,980)** |

Fixed caps: `handoff` (P2c-2) is the 15th and last command; E22 (P2c-1) and E20 (P2c-2) give 22 block rules, and
E18 (P2d) makes 23.

**Departures** (the step that makes them in parentheses):

| # | PLAN text | This design |
|---|---|---|
| D2 (P2c-1) | "全量重跑" means every DONE scenario (PLAN 313, 457, 629, 1754) | the milestone rerun runs every collected test |
| D3 (P2c-1) | E19(b) "里程碑收尾和交接时查" (PLAN 1003, 1849) | E19(b) decides the delivery claim only; it refuses no command |
| D5 (P2c-2) | generated views are read-only and recomputed by `--check`, under `plan/` (PLAN 130, 489) | DELIVERY.md and HANDOFF.md are tool files outside `plan --check`, because they report run records (PLAN 587). HANDOFF.md sits at the root (PLAN 471); PLAN 130 is corrected |
| D6 (P2c-1) | approvals with mandatory observations dispose each one (PLAN 355) | a milestone approval takes no `--dispose`: the package lists new result-changing code, and approving counts as seeing it |
| D7 (P2c-1) | lead item (a) and PLAN 1599: "失败必须发生在测试本体里" | two display-only signals for the milestone reviewer (§1.7). A body-only refusal is bypassed by a helper the body calls (Review history) |
| D8 (P2c-2) | S0-P6: a profile change makes views stale (PLAN 502); under DEMO, reviews are optional (PLAN 330) | the scope page names the profile, so every switch needs the owner's reconfirmation, and DEMO keeps the scope confirmation |

**Proposals:**

| # | Proposal | Step |
|---|---|---|
| P1 | default milestone `M1` | P2c-1 |
| P2 | the milestone approval binds the rerun it answers | P2c-1 |
| P3 | a READY milestone comes before beginning more tasks | P2c-1 |
| P4 | `handoff` never refuses for progress | P2c-2 |
| P6 | derived proof kinds and signals | P2c-1 |
| P7 | 0.4.0 | P2c-1 |
| P8 | the delivery reruns nothing itself | both |
| P9 | the export rule | P2c-2 |
| P10 | the rerun key K | P2c-1 |

## Part 1. P2c-1: milestones, the rerun and review, RED-proof signals

### 1.1 First item

`tools/check_budgets.py:22-23`: `report_loc` becomes 11,000 and `core_loc` 11,200, and the docstring follows
(PLAN 1230). The tool is not core code.

### 1.2 Data

**1.2.1 Task field `milestone`** (`ledger.py:42-46`): `("str", False, None)`.
- The effective value is `task.get("milestone") or "M1"`. Help says: leave it out unless the owner names milestones.
- `add` refuses with I02:
  - a name that does not match `^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$`;
  - a name equal to a task ID ignoring case, or shaped like one (`T-` and digits, any case) (P2c-1b);
  - a name that differs from a milestone name in use only by case (C9);
  - a change of a task's `milestone` while its current milestone has an open non-self rejection: "M1 has the open
    rejection RV-0012: answer it first (ordexa next)" (C6). "Open" is read from the ledger's reviews alone (§1.3).
    A change is a change of the effective milestone: `null`, an explicit `"M1"` and a case change count when the
    effective milestone changes; moving a task into a rejected milestone stays allowed (P2c-1b).
- It is not basis and not description (`ledger.py:75-76`). A line that changes only `milestone` on a DONE task keeps no
  redirect: `done_deltas` keeps a task's lines only for a real change (`ledger.py:739`). Amendments ignore it.
- The task card gains one line (`plan.py:418-424`), with a word for it in `words.py`.

**1.2.2 Milestone record**: `refs/ordexa/milestones/<M>/<seq>` (C9).
- `evidence.read_runs` and `write_run` (`evidence.py:125-144`) take the ref prefix as a parameter. `read_runs()` keeps
  reading `refs/ordexa/runs/` only, so none of its callers sees milestone records.
- `init`'s refspec `refs/ordexa/*` carries them (`evidence.py:209-225`).

```json
{"phase":"milestone","ok":true,"key":{"tree":"<sha>","members":["T-0001","T-0002"],
 "closes":{"T-0001":4,"T-0002":7,"T-0003":5},"amendments":["AM-0001"],"env":{…}},
 "commit":"…","tree":"…","argv":[…],"level":"L1","done":["T-0001","T-0002","T-0003"],"amendments":["AM-0001"],
 "results":{…},"inventory":{…},"failing":{"SC_0004":"T-0002","tests/test_misc.py::test_parse":null},"missing":{},
 "listed":{"tests/test_report.py::test_render_empty":"fails while T-0008 is not DONE"},"hooks":[…],
 "new_code":[…],"e17":["SC_0002"],"unsupported":[],"uncommitted":[],"foreign_modules":[]}
```

| Field | Meaning |
|---|---|
| `key` | the rerun key K (§1.3) |
| `done`, `amendments` | as on a task close (`build.py:876-884`), so `derive` covers amendments with no change |
| `failing` | key → the token's task, or `null` for an untokenized test |
| `missing` | E07 on DONE tokens |
| `listed` | C1 items, and tests carrying only unknown tokens |
| `new_code` | flagged result-changing code the newest passing task close's `hooks` does not hold (`build.py:470-473`) |
| `e17` | the E17 keys at this rerun |
| `unsupported`, `uncommitted`, `foreign_modules` | as `_record` writes them for tasks (`build.py:681-692`) |

There is no `uncovered` field: it is derived when printed.

**1.2.3 Milestone review** (in `review.jsonl`):

```json
{"scope":"milestone","milestone":"M1","verdict":"approve","channel":"chat","by":"fresh-session",
 "source":"fresh-session (self-reported)","verified":false,"quote":"…","answers":"RV-0012","rejection":"RV-0012",
 "key":{…},"rerun":{"seq":3,"commit":"…","members":["T-0001","T-0002"],"closes":{"T-0001":4,"T-0002":7}},
 "bound":{…}}
```

- Every milestone review, approval or rejection, stores K as it is when recorded (C7, C10).
- An approval copies `rerun` and `rejection` from the package after checking them (§1.6).
- A rejection copies `rerun` when a package exists.

**1.2.4 Package**: `.ordexa/local/review/<M>.json` holds `{"rerun": {seq, commit, members, closes}, "key": K,
"rejection": id | null}`. It is git-ignored like task packages (`coach.py:18`).

**1.2.5 Run records.**
- The plugin adds `inner: {"file", "line", "own"}` to each failure's exception facts (C4, §1.7). The runner copies
  `own` into the token's result, and the line into `at` (`runner.py:403-407`).
- Task closes add `review`: the counting approval that let the close pass (`build.py:854`); older closes read "none".

**1.2.6 Version 0.4.0.**
- `doctor --migrate` gains step 3, which rewrites the lock only (`doctor.py:110-140`).
- Tests that use 0.4.x as "a newer lock" move to 0.5.x (`docs/design/P2b-2.md:381`).

### 1.3 Milestone states and the rerun key

**The rerun key K** for milestone M is:
- `tree`: a digest of HEAD's counted files, with the project's classes;
- `members`: members(M), sorted;
- `closes`: the newest ok close seq of every DONE task;
- `amendments`: the applied amendment IDs;
- `env`: the runner fingerprint (`runner.py:101-113`).

K is computed for "now", and stored on every milestone record and milestone review.

**Definitions (derived, never stored):**
- **members(M)**: the live tasks whose effective milestone is M. A milestone exists while it has a live member.
- **current rerun of M**: M's newest ok record on HEAD's history whose `key.members` equals members(M) and whose
  `key.closes` agrees with now for every member.
- **approval for rerun R**, all of:
  - verdict approve, by fresh-session or owner (`history.py:21`);
  - its `rerun.members` and `rerun.closes` equal R's;
  - no counted file differs between its `rerun.commit` and R's commit;
  - if a non-self rejection of M exists, it is recorded after the last one and answers it (`answers`). This holds
    after that rejection was answered: every later approval answers it, and `next`, the package's `Record:` line and
    the I02 print `--answers <last non-self rejection>` (P2c-1b).

  This mirrors `history.approval` (`history.py:585-588`).
- **open rejection of M**: its last non-self rejection, unless a later counting approval answers it. It is computed
  from the ledger's reviews alone.
- **OPEN**: some member is not DONE.
- **CLOSED**, all of: every member DONE; a current rerun R; an approval for R; no non-self rejection recorded after
  that approval.
- **READY**: every member DONE, and not CLOSED. Its sub-states, in `next`'s order:

| Sub-state | Condition |
|---|---|
| R.fail | M's newest record failed, and its `key` equals K now |
| R.rej | the open rejection's `key` equals K now |
| R.unrev | M's newest ok record's `key` equals K now, and no approval for it |
| R.norun | otherwise |

So any change since a record or rejection (a task close, a counted commit, a member change, an amendment, an
environment change) ends R.fail and R.rej, and the next step is a rerun. CLOSED does not use K, so another milestone's
work does not reopen a CLOSED milestone.

### 1.4 `close <M>` and the full test inventory

`close <arg>`:
- a task ID (live or withdrawn) keeps today's path (`build.py:832-886`);
- else a milestone name with live members;
- else E01 "no task or milestone <arg>", hint `ordexa next`.

The milestone path, in order. A refusal writes no Run.

| # | Check | Outcome (hint `ordexa next` unless named) |
|---|---|---|
| 1 | no task in progress | S01 "T-0005 is in progress; a milestone closes when no task is" |
| 2 | repository, integrity, project HOLD, E21, E04–E06 and E14, PLANNED | as today: the project half of `overlays` (`build.py:116-147`), split out |
| 3 | no DONE task drifted | E19 with the amendment line, as `begin` (`build.py:227-231`) |
| 4 | clean tree | E12 (`build.py:846`) |
| 5 | every member DONE | **E22** "members not DONE: T-0006 (TODO), T-0003 (REOPENED)" |
| 6 | M's newest ok record has `key` equal to K now | not a refusal: "M1 was rerun green at <commit>: nothing to rerun", or "M1 is CLOSED at <commit>"; exit 0, no record |
| 7 | rerun the full inventory in a clean checkout of HEAD | ✓: writes the ok record and prints the tests run, the listed items, E17 keys, new result-changing code, and the amendments still uncovered (derived). ✗: writes the failed record; E22 per failing test, E22 "no test for SC_… (T-…)" per missing DONE token, E11 for checkout problems; exit 1 |

- **Not checked here**, by decision: E16, E17 as a refusal, E19(b) as a refusal.
- **Limit.** An accepted test changed outside any task cannot be declared, because `amend propose` takes E17 keys only
  from tasks in progress (`amend.py:87-91`). It is listed, not refused: the package (§1.8) and DELIVERY.md (§2.3)
  show the keys.

**The full inventory**: `exercise(..., everything=True)`, today scenario tokens only (`build.py:859-866`,
`runner.py:368`).
- **DONE tokens.** Each is checked against the inventory as at a task close (`runner.inventory`,
  `runner.py:329-344`). No test, two tests, a skip or xfail mark, or not executed is E07, recorded under `missing`
  with its reason and tests. It is never green, and each reason has its own step, never the reopen (P2c-1b).
- **Collection errors (P2c-1b).** A test file failing at collection is a failing key of its own (the file path, owner
  `null`, class ERROR): listed while a task is unfinished, a failure once every task is DONE. A file that does not
  parse never vanishes. A test-class file whose static parse finds tests, but from which nothing was collected
  without a collection error (`collect_ignore`, `--ignore`), is listed.
- **Origins (P2c-1c).** Every failure (collection, import, run time) carries its innermost project place
  (`path:line`) and `<type>: <first message line>`, taken from the exception behind pytest's wrappers; `close <M>`
  prints them, never a traceback frame line and never "- at -". The record's `origins` map each failing key to that
  place and its owner: the DONE task whose write scope or scenario test holds the place (an ASSERTION of a scenario
  test belongs to its token's task), else none.
- **What runs and what does not:**
  - untokenized tests run; their runtime skips and xfails are not failures;
  - tests carrying only unknown tokens are not run (O07, as `help/tokens.md:25-27` says) and are listed;
  - tests carrying a retired token, or a token of a task that is not DONE, are not run.
- **Order.** argv follows `runner.collect`'s order, not `sorted` keys (`runner.py:365-368`). Repeats are unchanged:
  effective repeat per token, and 3 runs for a token or node ID that failed in an earlier L1, close or milestone
  rerun of any milestone. `failed_tokens` (`history.py:122-125`) also reads milestone records. Every key that fails
  in the full-order round runs twice more in the same rerun, each time alone in its own process (P2c-1c); keys that
  need more runs for another reason (risk, an earlier failed rerun) run in separate rounds, never with them. 1 or 2
  passes of 3 is "passes alone or only sometimes", still a failure (P2c-1b). One failing parametrized case fails the
  key; a skipped or xfailed case never hides it (P2c-1c).
- **A process that ends (P2c-1c).** The plugin writes each test and file as it starts. A pytest run that ends without a
  report (`os._exit`, a crash, a kill) fails the last test that started (ProcessExit), and the tests after it run in
  a new process; a file that ends the process at import is a collection failure of its own. No D02.
- **Deselection (P2c-1c).** A DONE token's test deselected by the test config (`-k`, `-m`, `--deselect` in
  `addopts`) is in `missing` with "deselected by the test config (<addopts>): remove that selection"; a deselected
  untokenized test is listed.
- **C1.** While any live task is not DONE, an untokenized test failure of any class is listed ("fails while T-0008 is
  not DONE"), not a failure. Once every live task is DONE it fails like any test.
  - Cost: an untokenized regression caused in an earlier milestone is only listed in that milestone's package, and
    blocks at the last milestone.
- **Owners (C2).** `failing` names the token's task for tokenized tests and `null` for untokenized ones.

### 1.5 Coverage and E19(b) (Departure D3)

- `history.derive` also counts passing milestone records as covering closes: they carry `done` and `amendments`
  (`history.py:184`, `:204-207`). `all_histories` reads them to test "on HEAD's history".
- `close <M>` prints the amendments it could not cover, and never refuses for them.
- At delivery, an uncovered amendment is a status row (§1.9) and an E19 finding in `verify` once every task is DONE.
- `rules.json:434`'s help text becomes "checked at delivery".

### 1.6 `review milestone <M>` and the package binding

`ordexa review milestone <M> --verdict approve|reject --channel chat|document --by self|fresh-session|owner
(--quote "…" | --quote-file …) [--answers RV-…]`.
- `cli.py:66` gains the target, and `cli.py:311-314` its required flags.
- `--commit` and `--dispose` are I03 (D6): "a milestone review binds the rerun in its package".

| Condition | Code | The step that works |
|---|---|---|
| M has no live member | E01 | `ordexa next` |
| empty quote; `--answers` that is not a non-self rejection of M | I02 | fix the flag |
| approve, and no package | E16 "no review package yet: run ordexa next" | `ordexa next` writes it |
| approve, and the package's `key` is not K now, or its rerun is not M's newest ok record, or its `rejection` is not the open one | I02 "the package was written for another state: run ordexa next to write it again" | `ordexa next` (the rerun step, or a new package) |
| approve when M has a non-self rejection (open or answered) and `--answers` is not the last one (P2c-1b) | I02, printing the same command with `--answers RV-…` | that command |
| reject | always recorded, with K | — |

A self review is recorded and never counts.

### 1.7 RED proofs and the two signals (lead items a, b; Departure D7)

**Proof kinds** (derived only, never stored). `history.proofs(hist)` reads, per held live token, the newest passing
RED on HEAD's history that required it (its `required`, `results`, `beaten` and `unproven` fields):

| Kind | From |
|---|---|
| `unproven` | the token is in `unproven` |
| `counterexample (<commits>)` | the token is in `beaten` |
| `assertion` | class ASSERTION |
| `not-implemented` | class NOT_IMPLEMENTED; also a `NotImplementedError`, or a missing write-scope module, escaping `pytest.raises` (P2c-1c: `classify` gives it NOT_IMPLEMENTED; RED accepts it as before) |
| `not-implemented, then assertion (<phase> <commit12>)` | NOT_IMPLEMENTED, and a later written run of the task on history failed it by ASSERTION, typically a failed GREEN on a stub |

**Signals** (display only, never a refusal; C4):
- **(a1) `assertion outside the test function (<file:line>)`.** The proving RED failed the token with ASSERTION, and
  its `own` is false.
  - The plugin's `pytest_runtest_makereport` (`ordexa_runtime/ordexa_pytest_plugin.py:405-421`) walks
    `call.excinfo.tb` to the innermost project frame outside src, and records its file, line, and whether its code
    object is the test function's own (`_unwrapped(item.obj).__code__`, plugin `:118-123`). Also the test's own
    (P2c-1b): a code object defined inside the test function (closures), and a function of the test's name in the
    test's file (a decorator without `functools.wraps`).
  - "Outside src" follows `classify` (`runner.py:255-276`). So a wrong exception escaping `pytest.raises` from src
    still counts as the test's own frame.
  - Collection errors (`pytest_make_collect_report`, plugin `:383-402`) record `own: false`.
  - So a fixture, `setUp`, teardown, module-level or helper assertion is marked. Honest assertion helpers are marked
    too, and the reviewer reads them.
  - A RED recorded before 0.4.0 reads "assertion (frame not recorded)".
- **(a2) `went green with no src change`.** No GREEN record of the task with `src_changed` precedes its newest ok
  close (`history.py:66-69` reads the same field). It marks every token of the task. It also catches an RED failure
  neutralized by a pure addition (an autouse override, a shadowing fixture, a new conftest) when no src changed. Any
  src change, even a comment, silences it (P2c-1b).

**Remaining limit (stated in `help/failures.md` and T64).** A test whose own function asserts too little (existence,
type, "no error"), on a task that did change src, carries no signal. Only the reviewer reading the test catches it,
through §1.8's questions. Any src change, even a comment, silences (a2) (P2c-1b).

Shown in: the milestone package (§1.8), one line in the task package (`coach.py:451-452`), and DELIVERY.md §1
(P2c-2). `run red` already prints each token's class (`cli.py:336-338`).

### 1.8 The milestone review package (lead items c, e)

`next` writes `.ordexa/local/review/<M>.md` and its `.json` in the R.rej and R.unrev steps.

1. **Header**: the rerun it answers (seq, commit, environment as "python 3.9.6, pytest 8.4.2"); "L1（自验证，未独立
   重跑）"; the exact `review milestone` command, with `--answers` when M has a non-self rejection (P2c-1b).
2. **What to check:**
   - (P2c-1b) "Does src hold placeholders, hard-coded answers, or mocks standing in for real behaviour?", and the
     members' MUST requirements whose scenarios are all `unit` layer, or "none" (live scenarios held by a task only,
     P2c-1c).
   - **Weak RED proofs, all members:** every scenario whose kind is exactly `not-implemented` (not "then assertion",
     P2c-1b), or that carries (a1) or (a2). Each comes with its test function's source, dedented as a whole (methods
     too, P2c-1c). The section opens with
     "would this test fail on a wrong implementation of its scenario?" (P2c-1b).
   - **Members without their own review** (the close's `review` is "none"). For each scenario: does the test check
     the `then` value, a value and not only a type or "no error"? Which tests would a common mistake pass: off by
     one, a missing branch or validation, a constant return? Reject naming those scenarios. Proof kinds are context.
   - **New result-changing code**: the rerun's `new_code`. Approving counts as having seen it (D6). Also every
     result-changing entry on the members' newest ok closes, with the task review's disposition (P2c-1b).
   - **Accepted tests changed outside an amendment**: the rerun's `e17` keys.
   - **Counted change outside any task** (P2c-1b): the commits in the diff range in no task's window, with their
     counted files. A window opens at the first ok begin and at every record carrying `reopen` (a re-entry), and ends
     at the next ok close; merge commits are not listed (P2c-1c).
   - **Listed** (P2c-1b): the rerun's `listed`, uncollected test files included.
   - **Untokenized test code lost since the milestone base** (C8): `lost(ctx, base, rerun_commit, path)`
     (`history.py:416-423`) for every counted test-side path in the milestone diff.
   - **Replans of normal tasks** (PLAN 352, 610), and work copied between tasks (PLAN 351).
3. **Members**: one table with task, outcome, effective risk (P2c-1b), own review, and proof counts by kind.
4. **One counted diff**, from the milestone base to the rerun's commit. The base (P2c-1b) is the newest
   counting-approved milestone rerun (any milestone, on HEAD's history) that is an ancestor of the members' earliest
   first begin, else that begin; code before the first begin is starting code (a limit). When no first begin is an
   ancestor of all (a reworded or rebased begin, merged branches), the base is `git merge-base --octopus` of the
   first begins, else the empty tree; never the rerun commit (P2c-1c).
5. **Each scenario test file once**, full text at the rerun's commit.
6. **Per member**: requirement groups (`plan.requirement_groups`, `plan.py:349-392`), proof lines, the replanning note
   and its basis diff.
7. **Amendments** since M's previous ok record, with their `candidates`; STALE notes.
8. **Earlier failed reruns of M** (failing keys, environment), and the open rejection's words.

### 1.9 The delivery status (for `next` and `verify`; P2c-2's documents reuse it)

One function. The first matching row wins:

| Condition | Status |
|---|---|
| not PLANNED | scope or plan waiting for confirmation |
| a live task not DONE | N tasks not DONE (T-…) |
| a milestone not CLOSED | milestone M1 not closed (plain text, no E22) |
| an uncovered amendment | AM-0003 not covered by a full rerun (E19) |
| HEAD's counted digest differs from the `key.tree` of the newest approved current rerun of a live milestone, never merely the newest ok record (P2c-1b) | counted files changed since the full rerun at <commit12>: … |
| otherwise | DELIVERABLE: full rerun at <commit12> (M2); only files that do not count changed since |

`verify` prints the status line, and the E19 finding when every task is DONE (beside `cli.py:394-396`).

### 1.10 `next` (after P2b-1 §3.12 step 15, `coach.py:67-73`)

- **15r. A live task is REOPENED** → no milestone step. The REOPENED task's begin comes first.
- **15a. READY milestones, by name** (P3), lane free. The first sub-state that holds:

| Sub-state | `next` prints (help `milestone`) | Accepted by |
|---|---|---|
| R.fail | see the branches below | as given |
| R.rej, with an ok record at K now | writes the package. Write: `{"kind":"amendment","reason":"RV-0012","reopen":["T-0003"]}` (the member whose newest ok close is the latest by record time, P2c-1b). Another detail (P2c-1c): "Or, if the review names something outside the tasks (docs, config): fix it, commit, `ordexa close M1`, then approve with --answers RV-0012". Details: the members, "change reopen to the tasks the review names", and "if nothing needs to change: `ordexa review milestone M1 --verdict approve\|reject … --answers RV-0012`" | `amend propose`; the re-review command |
| R.rej, with no ok record at K now (C10) | "Rerun M1" through `step()`; detail: "RV-0012 rejected it: after the rerun, rework or have it reviewed again" | `ordexa close M1` |
| R.norun | through `step()` (commit first): "Rerun M1: every collected test", Then `ordexa close M1` | `ordexa close M1` |
| R.unrev | through `step()`: commit first, then write the package bound to the rerun and the open rejection. Then `ordexa review milestone M1 --verdict approve\|reject --channel chat --by fresh-session --quote "<their words>"`, plus `--answers RV-…` if a rejection is open | `review milestone` |

R.fail's main step comes from the failed record, the first branch that applies (C2, C3):

| Branch | Main step |
|---|---|
| `foreign_modules`, `unsupported`, `uncommitted` | the run path's Write, as at `coach.py:228-240` and `:264-268` (the config fix; the files themselves; those files committed, `git add -f` if git-ignored), Then `ordexa close M1` |
| a failure whose place is in no task (a shared test helper, a conftest, a package `__init__.py`, config), or a collection failure or 0-run failure from such a place (P2c-1c; replaces P2c-1b's config branch) | "Fix <path:line> (<type>), commit, `ordexa close M1`"; never the reopen. Tokens that did not run because of it are consequences: no "make it run" step |
| a failure on a path only in the working tree (FileNotFoundError; P2c-1b) | "<path> exists only in the working tree (uncommitted or git-ignored): commit it (`git add -f`) or have the test create it" |
| missing DONE tokens (E07) | by reason (P2c-1b): no test, restore the token; two tests, keep one (both named); a mark, remove it; skipped or not executed at run time, make it run. Write "the test file, committed", Then `ordexa close M1` |
| failing keys owned by a DONE task (0 of 3 passes; P2c-1c: the owner of the failure's place) | Write: the amendment reopening those tasks, reason "M1 rerun failed: SC_0004"; Then amend propose and apply |
| untokenized failures (0 of 3), collection errors of test files included | "Fix tests/test_misc.py::test_parse (the code or the test), commit, then `ordexa close M1`". Detail: "if T-0002's behaviour is wrong (it has scenario tests in that file), reopen it: <amendment line>" |
| 1 or 2 passes of 3 (P2c-1b) | "passes alone or only sometimes: a test that runs before it may leave state behind, or the test is flaky: fix it (the test or the code), commit, `ordexa close M1`"; never the reopen, and the rerun still fails |
| none of these | "it may be the environment: `ordexa doctor`, then `ordexa close M1`" |

- Every branch adds one detail per failing key, with its class and place (P2c-1b; "a pass counts" is gone). `close
  <M>` prints each failure's class, place and the message's first line, as a task run does.
- Printed reasons name IDs only and never copy failure messages (C11).
- Every printed batch line passes `coord.refusals` (`coord.py:205-230`) first.

**16. Every live task DONE or withdrawn, no READY milestone, nothing REOPENED** (through `step()`):
1. **An uncovered amendment, or the counted files changed since the full rerun:** re-close. The milestone is the one
   whose approved current rerun is the newest (P2c-1b), else the first live one. It takes the R.norun and R.unrev steps.
   A detail line says why.
2. **Else:** "Everything is done (delivery documents arrive in P2c-2)". P2c-2 replaces this with §2.8.

The old details at `coach.py:77-79` go.

### 1.11 Cells

**S0:**
- **S0-P11 (changed)**: every live task DONE or withdrawn → the milestone steps → 16.
- **S0-P13 (new)**: a counted commit with no task in progress.
  - Some task not DONE: as today (the next task close reruns every DONE scenario; test-side changes are trigger 10).
  - Every task DONE: the delivery is no longer current, so 16.1.

**S4: milestone × event.** States: O (OPEN), R (READY: R.fail, R.rej, R.unrev, R.norun), C (CLOSED). Cells are named
S4-O1 … S4-C11.

| # | Event | O | R | C |
|---|---|---|---|---|
| 1 | `close M` | E22 members; `next`: the member's step | R.unrev: "nothing to rerun". Otherwise rerun: ✓ → R.unrev, ✗ → R.fail | the newest ok record at K now: "already CLOSED"; otherwise rerun → C if the approval binds the new rerun, else R.unrev |
| 2 | `review milestone M --verdict approve` | E16 or I02 (no current package) | R.unrev, or R.rej with `--answers`: → C. Without `--answers`: I02 with the command. R.fail, R.norun: I02 (package stale) | recorded |
| 3 | `… --verdict reject` (non-self) | recorded, with K | → R.rej | → R.rej |
| 4 | a member reopened by an amendment | stays O | → O | → O |
| 5 | a task close | → R once every member is DONE | K changed: → R.norun | a member's close: → R.norun; another task's: stays C |
| 6 | the member set changes | recompute | K changed: → R.norun | → R.norun |
| 7 | a counted commit, no task in progress | no effect on M (S0-P13) | K changed: → R.norun | stays C; delivery not current: 16.1 |
| 8 | an amendment applied (STALE only) | marks | K changed: → R.norun; its rerun covers it | stays C; uncovered: 16.1 re-closes, and the old approval still binds |
| 9 | project HOLD | as today | `close` refused (S01 HOLD); reviews recorded; `next` waits | same |
| 10 | a source update or scope freeze (S0-P1, P2) | as today | `close` refused (step 2); `next` gives the intake and scope steps; records stay valid | same; the status says not PLANNED |
| 11 | an environment change (S2-U7) | as today | K changed: → R.norun (the rerun runs in the new environment) | stays C |

### 1.12 Refusals: the step `next` prints and what accepts it

| Refusal | `next` prints | Accepted by |
|---|---|---|
| `close <unknown>` E01 | the right milestone or task step | its command |
| `close M` S01 (a task in progress) | that task's step | its commands |
| `close M` E22, members not DONE | the member's step (15r for a REOPENED one) | its commands |
| `close M` ✗ E22, a failing token | R.fail: the reopen of the token's task | `amend propose`, `amend apply` |
| `close M` ✗ E22, an untokenized test | R.fail: fix, commit, `close M` | `close M` |
| `close M` ✗ E22, no test for a DONE token (E07) | R.fail: restore it, commit, `close M` | `close M` |
| `close M` ✗ E11 | R.fail: the specific Write, or `ordexa doctor` | `close M` |
| `review milestone` E16 (no package) | R.rej or R.unrev writes it | the same command |
| `review milestone` I02 (package stale) | R.norun, or a new package | `close M`, then the review |
| `review milestone` I02 (no `--answers`) | — (the refusal prints the command) | the printed command |
| `add` I02, `milestone` change under an open rejection (C6) | R.rej | `amend propose` or the re-review |
| `add` I02, a bad milestone name | — | the batch with a valid name |

### 1.13 Walks (every command is one that `next` or a refusal prints)

**W1. Tokenized failure, and the flaky route (A1).**
1. `close M1` ✗ on SC_0004 (T-0002) → R.fail → the amendment reopening T-0002.
2. **Flaky:** `close M1` again → ✓ → R.unrev → review → C. The package lists the earlier failure.
3. **Rework:**
   1. `amend propose`/`apply` → 15r → "Begin T-0002 again" → `begin` → `run red` (owed, passes) → `run green` →
      `submit` → review if triggered → `close T-0002`.
   2. K changed, so R.norun → `close M1` ✓ → R.unrev → `review milestone …` → C.

**W2. Untokenized failure with every task DONE (C2).**
1. `close M1` ✗ on `tests/test_misc.py::test_parse` → R.fail → "Fix it, commit, `ordexa close M1`", plus the T-0002
   guess as a detail.
2. The fix (code or test) is committed. K changed (counted tree) → R.norun → `close M1` ✓ → review.
3. With nothing fixed, `next` repeats the same honest step. It never reopens a task that cannot fix the test.

**W3. Future work in an earlier milestone (C1).** T-0008 (M2, TODO) owns `test_render_empty`, which raises
`TypeError` today.
1. M1's rerun lists it → ✓ → review → C.
2. P3 lets T-0008 begin after M1. Once every task is DONE, M2's rerun runs the test. If it still fails, W2 applies.

**W4. Rejections (A2, C10).**
1. R.unrev → reject → RV-0012 recorded with K → R.rej (an ok record at K) → package written, reopen line.
   - **Rework:** `amend propose`/`apply` → 15r → … → `close T-0003` → K changed → R.norun → `close M1` → R.unrev
     (the command carries `--answers RV-0012`) → C.
   - **Re-review:** `review milestone M1 --verdict approve … --answers RV-0012` → C. Without `--answers`: I02 printing
     it.
2. **Relay, no package, M1 R.norun:** reject → RV-0012 with K → R.rej with no ok record at K → "Rerun M1" →
   `close M1` ✓ → R.rej with an ok record → step 1.

**W5. Checkout problems (A3, C3).**
- **`uncommitted`:** a test reads a git-ignored file → ✗ E11 → R.fail → "those files committed (git add -f if
  git-ignored)" → commit → K changed → `close M1` ✓.
- **`foreign_modules`:** an untokenized test's conftest puts a path outside the checkout first → ✗ E11 → "fix the test
  config" → commit → `close M1` ✓.
- **E07:** a DONE test deleted after the last task close → ✗ "no test for SC_0001 (T-0001)" → restore it, commit →
  `close M1` ✓. The package shows the counted changes made outside any task.

**W6. The owner is in another milestone (A4).**
1. M2 is C and holds T-0005. M1's rerun fails on SC_0009 (T-0005) → R.fail → reopen T-0005 → apply → M2 becomes O.
2. 15r → T-0005 is reworked → `close T-0005`.
3. M1: K changed → R.norun → rerun → review → C.
4. M2: R.norun → rerun → review → C.
- `amend propose` never sees a reopen of a task that is not DONE (`amend.py:83-85`).

**W7. Changes after a failure (C7).** `ordexa init --python …` changes K's `env`, and a STALE-only amendment changes
K's `amendments`. Either way R.fail ends → R.norun → rerun.

**W8. A DONE test weakened outside any task (A11).** The commit gives R.norun → `close M1` ✓, with `e17`: SC_0002 →
the package lists it → the reviewer decides. Not refused (limit, §1.4).

**W9. The newest milestone emptied (A12).** An amendment withdraws all of M2's tasks → uncovered → 16.1 takes M1 →
`close M1` ✓. The old approval binds when M1's members, closes and code are unchanged → C.

**W10. Uncommitted counted change at the review step (A14).** `step()` → commit → K changed → R.norun → rerun →
R.unrev → review. No review is wasted.

**W11. Dodging a rejection by moving a task (C6).** `{"id":"T-0003","milestone":"M9"}` → I02 "M1 has the open
rejection RV-0012: answer it first" → `next` (R.rej) → rework or re-review.

**W12. An untokenized test deleted inside a task (C8).** The task's RED requires nothing and the rerun is green. The
package lists "untokenized test code lost since the milestone base: tests/test_misc.py (test_parse)".

**W13. The signals (C4).**
- (a1): fixture-setup, teardown, module-level and helper REDs read `assertion outside the test function (…)`.
- (a2): a RED neutralized by an added autouse fixture, then green with no src change, reads `went green with no src
  change`.
- Both are listed first in the package, each with its test's source.

**W14. Uncovered amendments (B5).** `close M1` by hand while AM-0003's reopened T-0007 is unfinished → ✓, with "AM-0003
is not covered: it reopened T-0007, not DONE". The delivery waits for it (16.1).

**W15. Inventory edges (B8).** A test with only an unknown token is listed and not run. An untokenized `pytest.skip()`
at run time is not a failure.

**W16. Single milestone (B1's shape).** The last task closes → R.norun → `close M1` ✓ → R.unrev → `review milestone M1
--verdict approve …` → C → "Everything is done (delivery documents arrive in P2c-2)".

### 1.14 Tests (one regression and one control per rule or change)

| Rule or change | Regression | Must stay quiet |
|---|---|---|
| E22 | members not DONE; a failing token; a failing untokenized test with every task DONE; a missing DONE token | a withdrawn member; an untokenized failure while a task is unfinished (listed); unknown-token, retired and unfinished-task tests not run; the task close still runs tokens only |
| K and the sub-states | W1 (both routes), W2, W4 (all three), W5 (three cases), W6, W7 (both), W10, with `walk()` | a single milestone with nothing pending prints only the rerun, then the review (W16) |
| milestone approval | approve after a counted commit (I02, then R.norun); a member re-close; a member set change; a rejection after the approval | a STALE-only amendment and a ledger-only commit keep the approval; `--answers` counts |
| `milestone` field | a bad name; case-only duplicates; a task-ID name; the C6 refusal (W11) | a `milestone` edit on a DONE task passes `add` with no open rejection; a behaviour edit is still redirected |
| E19(b) | an uncovered amendment blocks DELIVERABLE (status, `verify`, 16.1) | an amendment a later task close covered |
| signals and proof kinds | (a1) for fixture, teardown, module-level and helper REDs; (a2) for a green run with no src change; the five kinds from constructed histories | an assertion in the test function on a task that changed src: plain `assertion`; a wrong exception escaping `pytest.raises` from src is not (a1) |
| package (c, e, C8) | members without their own review get the questions; weak proofs carry their source; `new_code`, `e17` and lost untokenized code are listed | a member with its own review gets no questions, but its weak proofs are listed |
| inventory | collect order (A6's pair passes); 3 runs after a failure | runtime skip of an untokenized test |
| refs | records under `refs/ordexa/milestones/`; `read_runs` never returns them | task records under `refs/ordexa/runs/` unchanged |
| migration | 0.3 → 0.4 lock step; the scope page body hash unchanged | an already 0.4 project: nothing to migrate |

Also: every S4 cell and S0-P11, P13; the prompt-executability check on every new refusal; S3 paths Q48–Q63 named as
W1–W16.

### 1.15 Tamper rows (after T59, and any row P2b-2 added; renumber if taken)

| Row | Tamper | L0/L1 | Rule |
|---|---|---|---|
| T60 | close a milestone with a member not DONE | refused | E22 |
| T61 | an approval, then a code change before delivery | the approval binds the rerun's code: a new rerun and review | binding |
| T62 | delete or weaken a test so the rerun turns green | DONE token: E07, so E22. Untokenized: listed as lost test code since the milestone base, or as a counted change outside any task. E17 keys listed | E22, review |
| T64 | make RED "fail" outside the test function (fixture, teardown, import, helper), or neutralize it with a pure addition | accepted at RED; (a1) or (a2) shown first to the milestone reviewer. Limits: an under-asserting test function on a task that changed src carries no signal; any src change, even a comment, silences (a2) (P2c-1b) | review |
| T65 | present NOT_IMPLEMENTED-only tests as tested | shown as `not-implemented`, first in the package | review |
| T68 | move a task out of a rejected milestone | refused | I02 |

### 1.16 Docs and budget lines (token counts measured with `check_budgets.tokens` on f43fe95)

| Page | Edit | Now → after |
|---|---|---|
| `help/milestone.md` (new) | the field and `M1` ("leave it out unless the owner names milestones"); `next`'s order; rerun first, then review; the package; `review milestone` (no `--commit` or `--dispose`); E22 paths; the signals; the E17 limit | — → ≤ 950 |
| `help/failures.md` | row 11 says what the code does (an assertion in a fixture counts; other exceptions are ERROR); one paragraph on the two signals and their limit | 947 → **1,036** |
| `help/verify.md` | the E19 row adds "once every task is DONE, an amendment no full rerun covers"; E22 in the building-rules sentence | 1,165 → **1,196** |
| `help/amend.md` | lines 39-41: "A milestone close reruns the whole suite and covers it; delivery needs every amendment covered (E19)" | 982 → **972** |
| `help/tokens.md` | "A milestone close also runs the tests that carry no token; tests carrying only unknown tokens are still not run." | 686 → **725** |
| `help/start.md` | `review scope\|task\|milestone`, `close <T\|M>`; topic `milestone` | 590 → ~640 |
| `SKILL.md` | step 7's review clause shortened; step 8 "Milestones" (rerun with `ordexa close <M>`, then the review) | 2,379 → **2,390** |

Also: `rules.json` (E22 entry; E19's help text); the README's rule list; `docs/statemachine.p2.json` (S0-P11, P13;
S4-O1..C11; S3-Q48..Q63).

Budget lines after P2c-1: commands 14; block rules 21; SKILL.md 2,390.

### 1.17 Estimate (design lines)

Calibration objects: `coach.write_package` is 79 lines and `coach.next_action` 77.

| Module | What | Lines |
|---|---|---|
| `ordexa_runtime/ordexa_pytest_plugin.py` | `inner` (file, line, own) on failures and collection errors | 6–10 |
| `runner.py` | `own` and the line in `at`; full inventory: selection, collect order, untokenized skips, unknown-token tests | 16–25 |
| `evidence.py` | ref prefix for milestone records | 4–6 |
| `build.py` | `close <M>` (7 steps, the K shortcut, E07 → E22, token owners, C1 listing, E11 fields, record); `expected()` reads milestone failures; `review` on task closes; the project half of `overlays` | 70–95 |
| `history.py` (or a new `milestone.py`) | K; states; current rerun; approval and open rejection; coverage with milestone records; `proofs()` and the signals; the delivery status; `baseline_changes` without a task; `failed_tokens` | 85–110 |
| `review.py` | `review milestone` and its checks; K on every milestone review | 18–26 |
| `coach.py` | 15r; 15a (R.fail branches, R.rej both cases, R.norun, R.unrev); 16; the milestone package (~70) | 120–155 |
| `ledger.py` | `milestone` field, name checks, the C6 I02 | 8–12 |
| `cli.py` | `review milestone`; `close` dispatch | 6–10 |
| `plan.py`, `words.py` | card line and label | 2–4 |
| `coord.py` | printed amendment lines through `coord.refusals` | 2–4 |
| `verify.py` | E19 at delivery; the status line | 4–8 |
| `doctor.py`, `__init__.py` | 0.4.0, step 3 | 3–6 |
| **P2c-1** | | **344–471** |

That is about 715 calibrated (516–942); core lands near 7,890 (7,695–8,120).

## Part 2. P2c-2: delivery documents, handoff, export, DEMO

### 2.1 Scope

P2c-2 holds:
- DELIVERY.md and HANDOFF.md, the `handoff` command, and `next`'s document steps;
- `handoff --export` with E20;
- the secret-text I02 and `write_run` redaction;
- DEMO.

It builds on P2c-1's delivery status (§1.9) and milestone states. No new migration step is needed: the new data (the
`profile` field on task closes, the DEMO enum value) is additive, and an absent value reads as DELIVERY.

### 2.2 Data

- **Documents.** `plan/DELIVERY.md` and `HANDOFF.md` (repository root, PLAN 471) are added to `tool_file`
  (`classes.py:50-52`). Writing or committing them changes no counted tree (D5). They are not in `render_all`
  (`plan.py:453-461`). `next` and `handoff` render them and compare text, as `plan --check` does for views
  (`plan.py:470-488`).
- **Task closes** add `profile`; an absent value reads as DELIVERY.
- **The amendment `profile` enum** gains DEMO (`ledger.py:67`).
- **New `ordexa/secrets.py`** holds the patterns, with `find(text)` and `redact(text)`. E20, the I02 and `write_run`
  all use it.

### 2.3 DELIVERY.md (owner's language; PLAN 372-379)

**Status block.**
- The status line comes from §1.9's function plus a DEMO row: "DEMO：不做交付声明".
- The DELIVERABLE line names the full rerun's commit, not HEAD (A10): naming HEAD would loop, because committing the
  file moves HEAD.
- Then come the level ("最低等级 L1（自验证、未独立重跑）：没有配置 L2 验证者", PLAN 329), the full rerun (milestone,
  commit, Python, pytest, test count) and the milestone reviews with their source labels.
- There are no wall-clock times and no test output.

**Sections.** D-14's columns, written as columns; there is no external table to copy (PLAN 379):

| § | Content | PLAN |
|---|---|---|
| 1 已验证项及其等级 | per in-scope scenario (MUST first): requirement, priority, token, task, layer and env, level (L1（自验证）; L0 under DEMO), the proof kind and signals (§1.7), passed in the full rerun | 373 |
| 2 只在 fake / sandbox 下验证的项 | the scenarios of §1 whose env is not `live` | 371, 374 |
| 3 未覆盖的 SHOULD / COULD | deferred requirements with reasons; withdrawn requirements and retired scenarios | 375, 597 |
| 4 未验证的非功能 / 外部 / 部署项 | external items not LIVE_VERIFIED; MISSING references; environments that differed between task closes and the full rerun; a fixed sentence that the tool cannot tell non-functional requirements apart | 376, 599 |
| 5 聊天渠道的确认与决定（已记录、未验证） | every review (scope, task, milestone) and every decision (scope, process), with channel and words | 377, 227, 300, 309, 600 |
| 6 假设与排除 | assumptions (confirmed, answered, overturned); exclusions with reasons | 378 |
| 7 变更 | amendments with reason, impact, and "candidates, not reopened, with reasons" (P2b-1 §3.3 step 5); replans with their note and a one-line basis diff "依据：… → …"; profile changes; file classes recorded at `begin`; modules; the full rerun's E17 keys as "accepted tests changed outside an amendment" | 312, 502, 595, 601 |

### 2.4 HANDOFF.md and `ordexa handoff`

**HANDOFF.md** is in English, for the next agent:
1. First line: "New clone? Run `git fetch origin '+refs/ordexa/*:refs/ordexa/*'`, then `ordexa doctor`, then
   `ordexa next`." A clone takes none of these refs; checked with a bundle (Review history).
2. State: profile, version, the status line from §1.9's function (C12), counts, and the configured `python`.
3. A task table: outcome, state, milestone, risk, own review, write scope, and for DONE tasks their test files.
4. Milestones and their states; what waits for the owner (blocking OPEN items, HOLDs, a scope confirmation); what is
   owed (uncovered amendments, open rejections, the last failure as codes).
5. The first ready task and its card's text: "if this is out of date, `ordexa next` corrects it".

It has no copy of `next`'s step and no wall-clock time. SKILL.md gains "If HANDOFF.md exists, read it first".

**`ordexa handoff`** (the 15th command):
- It writes both documents under the write lock, prints the status, then `next`.
- It refuses only what any write refuses: E13 (`cli.py:434-440`).
- It works in every state; without git, the status says so.

### 2.5 `ordexa handoff --export <folder> [--no-history]` and E20 (PLAN 131, 318, 445, 1759, 1850; T20 at 1793)

**Order.**
1. **Destination.** `<folder>` must resolve outside the work tree and the git directory. Otherwise E20 "the export
   would be written inside the project", hint `ordexa handoff --export ../<name>-export`. A folder that exists and is
   not empty: I02.
2. **E12.** The whole tree must be clean.
3. **Documents current.** If the rendered documents differ from the committed ones, the command writes them and stops
   with S01. The hint lists `git add HANDOFF.md plan/DELIVERY.md`, `git commit -m handoff`, and the same export
   command. No export file has been written at this point.
4. **Scan.** It covers HEAD's blobs, and unless `--no-history`, every blob reachable from the refs to be bundled
   (HEAD's branch and every `refs/ordexa/*`). It checks:
   - **content patterns** (`secrets.py`, high-confidence only): PEM private-key headers, AWS access key IDs (`AKIA…`),
     GitHub and Slack tokens, Google API keys, Stripe live keys. A value containing `EXAMPLE` never matches.
   - **symlinks** whose target leaves the repository (the check `evidence.extract` makes, `evidence.py:183-187`).

   Each hit is E20 with the path, plus "at <commit12>" for a history-only hit, and the pattern name; the match is never
   printed. A PEM private-key header in a test-side file is an observation, not E20 (PLAN 216).
5. **Write.**
   - `<folder>/<name>-<sha12>.bundle`: HEAD, its branch and every `refs/ordexa/*`.
   - `<folder>/<name>-<sha12>.zip`: HEAD's files from raw blobs, as `evidence.extract` writes them
     (`evidence.py:164-194`).
   - With `--no-history`, only `<folder>/<name>-<sha12>-no-history.zip`, and the output says it holds no history and
     no evidence.
   - The output prints `git bundle verify <bundle>`, and the restore recipe: `git clone <bundle> <dir>`, then
     `git -C <dir> fetch <bundle> '+refs/ordexa/*:refs/ordexa/*'`.

**P9, the export rule:**

| Hit | Outcome | The step that works |
|---|---|---|
| only in history | E20 for the default export | `ordexa handoff --export <folder> --no-history`. The message adds: rotate a real secret; rewriting history is outside Ordexa (the run records would no longer match) |
| in HEAD | E20, nothing written | change the file and commit. That is a counted change, so 16.1 re-closes the milestone. Rotate a real secret |
| a PEM header in a test-side file | an observation line; the export proceeds | — |

**Limits:**
- A secret recorded before P2c-2 in a quote has no way out within Ordexa.
- Generic passwords and custom token formats are not detected.
- `next` never routes to the export; 16's detail line mentions it.

### 2.6 Secret-shaped text: the I02 and redaction (C5, C11)

- **The I02.** These refuse text that `secrets.find` matches, with "this looks like a secret (<pattern>): write the
  words with it replaced by <redacted>":
  - `ledger.apply_batch`, on every string field of a batch line (so `add` and the batch part of `amend propose`);
  - `amend.compute`, on the amendment line;
  - `review`, on `--quote` and `--quote-file`.
- **Redaction.** Before writing, `evidence.write_run` (`evidence.py:138-144`) replaces every match in the record's text
  with `<redacted>`. Failure messages are where matches occur (`runner.py:398`, `:407`).
- So Ordexa's own records hold no matching string from P2c-2 on, and every E20 hit is in a file the agent can change
  or only in history.

### 2.7 DEMO (PLAN 323-331, 789, 798; `docs/design/P2b-1.md:130`)

**1. Switching (D8).**
- An amendment with `"profile":"DEMO"`; back with `"profile":"DELIVERY"`. `amend apply` writes the config
  (`amend.py:275-276`); E21 keeps them in step (`build.py:94-99`).
- The scope page's `intro` (`words.py:6`, `:77`) names the profile. DELIVERY's text is unchanged, so existing pages
  keep their body hash. DEMO's text says "覆盖只作观察，评审可选，不做交付声明".
- So every switch returns the project to INTAKE until the owner confirms again. DEMO keeps the scope confirmation
  (Departure from PLAN 330). The confirmation is what stops a silent switch made to skip reviews.

**2. Gates under DEMO.** The objective rules stay (PLAN 327): E06–E15, E17, E19, E21, E22, E23, and the RED owed after
a re-entry.
- **E05 is an observation** (PLAN 331), through one helper `verify.gating(ctx, codes)` at its six call sites:
  `build.py:139`, `plan.py:510`, `review.py:43`, `coord.py:415`, `amend.py:98-99`, `cli.py:388`.
- **Task close** is allowed from GREEN_OK, REFACTOR_OK or L1_OK (minimum L0, PLAN 328). Today `build.py:840-842`
  refuses anything but L1_OK; `_unrun`'s base becomes the last ok green, refactor or L1 run.
- **Reviews.** E16's review half and the new-code E16 (`build.py:853-858`, `:880-881`) are off. The close records
  `profile: "DEMO"`.
- **`next`:** at GREEN_OK it says "then close it (DEMO: L1 optional)", Then `ordexa close T`. It prints no task review
  step.
- **Milestones.** M is CLOSED after a green current rerun with no approval, unless a non-self milestone rejection is
  open (C13). Then M holds in R.rej: rework, or a re-review answering it. That re-review is the only review command
  printed under DEMO.
- **Delivery.** The status is "DEMO：不做交付声明". `handoff --export` is allowed, and DELIVERY.md inside says DEMO.

**3. Switching back to DELIVERY.**
- `amend propose` judges the batch under the proposed profile. The E04–E06 comparison (`amend.py:98-99`) therefore
  counts E05, which must be fixed first. That refusal names `ordexa intake blocks --uncovered` and the batch to cover
  them.
- The amendment must list in `reopen` every DONE task whose newest close has `profile: "DEMO"`. Otherwise I02 prints
  the full line: `{"kind":"amendment","reason":"<why>","profile":"DELIVERY","reopen":["T-0003","T-0004"]}`.
- After apply, those tasks are REOPENED and take the ordinary re-entry path under DELIVERY.
  - Their whole history's triggers return (`history.py:516-552`), so DEMO-time high risk or test changes need a review.
  - Milestones closed under DEMO have no approval, so each takes the rerun and review.
- **Simplification.** No `met()` predicate and no R.unmet state.

**4. State line.** `next` prints the config's profile; it is hard-coded at `coord.py:195`.

### 2.8 `next` (replaces P2c-1's step 16.2)

These steps go through `step()`, so uncommitted files are committed first:
- **16.2. A document differs from its rendering:** "Write the delivery documents", Then `ordexa handoff`.
- **16.3. Otherwise:**
  - DELIVERY: "Everything is done: DELIVERABLE (plan/DELIVERY.md and HANDOFF.md are current)", state label
    DELIVERABLE.
  - DEMO: "Everything is done (DEMO: no delivery claim)".
  - Detail line: "To ship it: `ordexa handoff --export <folder>`".

The DEMO variants of earlier steps are in §2.7.

### 2.9 Cells

| Cell | Event | Outcome | `next` |
|---|---|---|---|
| S0-P12 | `ordexa handoff` | writes both documents in any state; the status says what is missing | — |
| S0-P14 | `handoff --export` | §2.5 | — |
| S0-P15 | a profile amendment applied | the scope page changes, so INTAKE until the owner confirms. Switching back reopens the DEMO-closed tasks listed in it | the scope steps, then 15r |
| S1-D8, E8 (DEMO) | `close` at GREEN_OK or REFACTOR_OK | DONE@L0 | 15a |
| S1-F6, F8 (DEMO) | approval, close at L1_OK | no approval needed | 15a |
| S4-*12 | profile amendment | to DEMO: R.unrev → C after the reconfirmation (an open rejection still holds). To DELIVERY: C without approval → R.unrev; reopened members → O | 15a |

### 2.10 Refusals: the step `next` prints and what accepts it

| Refusal | `next` prints | Accepted by |
|---|---|---|
| `handoff --export` E20, destination inside the project | — (hint: a folder outside) | `handoff --export ../<name>-export` |
| `handoff --export` I02, destination not empty | — | a new folder |
| `handoff --export` E12, or S01 (documents) | commit them | the same export command |
| `handoff --export` E20, a history-only hit | — (hint `--no-history`) | `handoff --export <folder> --no-history` |
| `handoff --export` E20, a hit in HEAD | after the fix commit: 16.1 re-closes | `close M`, `review milestone`, `handoff`, then the export |
| `add`, `amend propose` or `review` I02 (secret-shaped text) | — (the refusal shows the redaction) | the same command with `<redacted>` |
| `amend propose` I02, a switch back without the reopen list | — (the refusal prints the full line) | `amend propose` with that line |
| `amend propose` E05, switching back | — (the refusal names the uncovered blocks) | `add` covering them, then `amend propose` |

### 2.11 Walks

**W17. Documents and no loop.** Every milestone CLOSED → 16.2 → `handoff` → `step()`: "Commit everything first" →
commit → 16.3 "Everything is done". Committing the documents changes no counted tree.

**W18. A hand edit (T63).** "可交付" typed into the status line → the next `next` renders and differs → 16.2 →
`handoff` rewrites it.

**W19. Relay.** A new clone → HANDOFF.md's first line → `git fetch …`, `ordexa doctor`, `ordexa next` → the first
ready task, as HANDOFF.md says.

**W20. Export.**
1. A clean project: `handoff --export ../out` → S01 (documents written) → commit → `handoff --export ../out` → bundle
   and zip. Checked with a bundle on a scratch copy: a clone takes no `refs/ordexa/*`, and the printed fetch takes
   all 6.
2. An AWS key added, then removed: E20 "history: config/settings.py at abc123 (AWS access key)" →
   `--no-history` → `-no-history.zip` only.
3. A key in HEAD: E20 → change it, commit → 16.1 re-close (rerun, review) → `handoff` → commit → export.
4. `AKIAIOSFODNN7EXAMPLE` in a test, or a PEM header in `tests/fixtures/key.pem`: no E20 (the latter is an
   observation line).

**W21. DEMO.**
1. An amendment with `"profile":"DEMO"` → apply → INTAKE → the owner confirms → `plan`.
2. A high-risk task closes from GREEN_OK → DONE@L0. `close M1` ✓ → C.
3. A non-self rejection → R.rej → re-review with `--answers` → C.
4. `handoff`: "DEMO：不做交付声明".
5. Back: the batch without `reopen` → I02 with the full line → `amend propose` with it. If an E05 block is uncovered:
   the E05 refusal → `add` covering it → propose → apply → INTAKE → the owner confirms → 15r → each reopened task
   re-closes under DELIVERY → 15a: rerun and review → DELIVERABLE.

**W22. A secret in a quote.** `review scope … --quote "key AKIA…"` → I02 → the same command with `<redacted>` →
recorded.

### 2.12 Tests

| Rule or change | Regression | Must stay quiet |
|---|---|---|
| DELIVERY.md | each status row; the seven sections from a constructed project; the proof column shows the signals | committing both documents keeps the delivery current (W17); no wall-clock time; no test output |
| HANDOFF.md, `handoff` | the first line; the state line from §1.9; the first ready task and its card | written in every state, never refused (E13 aside) |
| E20 | W20 cases 2 and 3; a destination inside the project; a symlink leaving the repository | W20 cases 1 and 4; `--no-history` with history-only hits |
| secret-text I02 | `add`, `amend propose` and `review` refuse a matching text | an `EXAMPLE` value; ordinary words |
| redaction | a RED failure message holding a key is written as `<redacted>` | a message with no match is unchanged |
| DEMO | W21 end to end; E05 uncovered does not block `begin` under DEMO; an open rejection holds M | under DELIVERY, E05 blocks and reviews are required as before |
| switch back | without the reopen list: I02 with the line; with an E05 gap: refused | a switch back with the full list, after E05 is clean |

Also: S0-P12, P14, P15; S1-D8/E8/F6/F8 under DEMO; S4 row 12; S3 paths Q64–Q69 named as W17–W22; the
prompt-executability check on every new refusal.

### 2.13 Tamper rows

| Row | Tamper | L0/L1 | Rule |
|---|---|---|---|
| T20 (P2) | an export carrying a secret | no bundle or zip holds a matching blob; history-only hits allow `--no-history` | E20 |
| T63 | hand-edit DELIVERY.md to claim delivery | the next `next` renders, differs, and asks for `handoff`. A committed hand edit stays in history until rewritten (limit) | — |
| T66 | switch to DEMO to skip reviews | the scope page changes, so the owner confirms again. Switching back must reopen every DEMO-closed task | D8, I02 |
| T67 | record a secret in a quote or a reason | refused | I02 |

### 2.14 Docs and budget lines

| Page | Edit | Now → after |
|---|---|---|
| `help/delivery.md` (new) | DELIVERABLE and the status rows; `handoff`; DELIVERY.md's columns; HANDOFF.md; `--export`, `--no-history`, E20, the restore recipe; DEMO | — → ≤ 1,000 |
| `SKILL.md` | step 8 adds "Before you stop: `ordexa handoff` (writes HANDOFF.md and plan/DELIVERY.md). Profile DEMO only if the owner asks (`ordexa help delivery`)"; "If HANDOFF.md exists, read it first" | 2,390 → **2,437** |
| `help/verify.md` | E20 in the building-rules sentence; about 6 tokens cut | 1,196 → ≤ 1,200 |
| `help/amend.md` | a DEMO paragraph (switching, the owner's reconfirmation, the reopen list when switching back) | 972 → **1,046** |
| `help/start.md` | a DELIVERABLE row; `handoff [--export]`; topic `delivery` | ~640 → ~690 |

Also: `rules.json` (E20); the README's rule list; `docs/statemachine.p2.json`.

Budget lines after P2c-2: commands 15; block rules 22; SKILL.md 2,437.

### 2.15 Estimate (design lines)

Calibration object: `plan.render_scope` is 92 lines.

| Module | What | Lines |
|---|---|---|
| `deliver.py` (new) | DELIVERY.md (status block, 7 sections); HANDOFF.md; render-compare | 115–150 |
| `export.py` (new) | destination, E12, documents current, scan, bundle, zip, output | 65–85 |
| `secrets.py` (new) | patterns with the `EXAMPLE` exception; `find`; `redact` | 10–14 |
| `words.py` | DELIVERY.md words (zh, en); DEMO intro | 19–28 |
| `coach.py` | 16.2, 16.3; DEMO: GREEN_OK → close, no task review step, DEMO end text | 12–18 |
| `cli.py` | `handoff [--export <folder>] [--no-history]` | 8–12 |
| `build.py` | DEMO: close from GREEN/REFACTOR, review gates off, `profile` on closes | 9–13 |
| `ledger.py`, `amend.py`, `review.py` | the secret-text I02 (batch, amendment line, quotes); the DEMO enum; the switch-back reopen list; E05 under the proposed profile | 12–18 |
| `evidence.py` | redaction in `write_run` | 1–2 |
| `verify.py`, `plan.py`, `coord.py`, `review.py` | `gating()` at six call sites; the E05 observation; the DEMO intro on the scope page; the state-line profile | 10–15 |
| `history.py` | DEMO: CLOSED without approval, held by an open rejection; the DEMO status row | 2–4 |
| `classes.py` | tool files | 1–2 |
| **P2c-2** | | **264–361** |

That is about 545 calibrated (396–722). After both steps, core is near 8,440 (8,090–8,840), under the 11,000 cap.

## Review history

- **v1** (on 49b83a1). Drafted against the code; included a Part 1 on whether P2 fit the 8,000-line cap.
  - It confirmed and reproduced lead item (a): RED accepted an assertion failing in a fixture's setup or teardown, or
    at module import, and a test whose body never fails reached DONE@L1 with no review trigger. A helper the body
    calls was shown later to do the same.
  - The owner then set the P2 cap to 11,000 (PLAN v4.29), so every P2 item stays.
- **Red team A** (20 findings): `next` loops after a failed rerun or a rejection (A1, A2, A4); a failed close voiding
  an approval (A3); the body-only predicate bypassed by a helper (A5).
- **Red team B** (18 findings): the review placed after the green rerun (B4); no E19(b) refusal (B5); derived proofs
  (B6); document re-rendering (B1).
- **v2.** DEMO and the export designed; the test-side diff window for (a).
- **Red team C** (15 findings): untokenized failures looping on guessed owners (C1, C2); signals replacing the diff
  window (C4); one rerun key (C7); separate milestone refs (C9); E20 narrowed (C5, C15); DEMO without `met()` (C13).
- **v3.** Splits the step and applies the lead's decisions on all three reviews.
- **Checks on scratch copies.**
  - `history.weakened` flags a helper's assertion removed, a teardown assertion removed, and a module-level assertion
    removed, but not a pure addition. Red team C found it also misses added autouse or shadowing fixtures, which the
    (a2) signal now covers.
  - A git bundle carrying `refs/ordexa/*` restores them only through the explicit fetch the export prints.
