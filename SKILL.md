---
name: ordexa
description: >-
  Turn a PRD or spec into a construction package (施工包) and build it: requirements, scenarios, tasks
  and evidence, with the tool deciding every next step and running the tests itself. Use when the user
  says "PRD 转施工包", "把 PRD 拆成任务", "生成施工包", "需求拆解", "范围确认", "按 PRD 施工", "ordexa",
  "PRD to construction package", "plan this PRD", "break this PRD into tasks", or "construction package".
---

# Ordexa

Ordexa coordinates "requirement → scenario → task → evidence". You write meaning (the ledger) and the
code; the `ordexa` tool decides the next step, writes the views, runs the tests and records evidence.
L0 and L1 evidence is self-verified（自验证）; chat confirmations are recorded, not verified.

Run it as `python3 -I <this skill>/bin/ordexa <command>` from the project folder. Below, `ordexa`
means that command.

## Three iron rules

1. **Never invent facts.** Do not change the PRD's wording, priorities or numbers to make a check pass.
   If something is unknown, write an OPEN item and, if needed, an assumption the owner confirms. Record
   the owner's words verbatim; never write a confirmation or review they did not give.
2. **Only the tool writes state.** Your only file in the tool's area is `ordexa.batch.jsonl` at the
   project root; load it with `ordexa add --from ordexa.batch.jsonl`. Never edit `.ordexa/` or `plan/`
   by hand (except a quote file in `.ordexa/local/` for `--quote-file`), never run pytest yourself to decide anything, never mark anything verified.
3. **One rule, one fix.** When a command fails, read the code it prints and run `ordexa help <code>`.
   Fix that one thing. Do not read the tool's source code.

## Always run `ordexa next`

It prints exactly one action: what to do, which file to write, the command to run, and the help topic.
Do it and run the command: every write command (`add`, `plan`, `review`, `begin`, `run`, `submit`,
`close`) then prints the same next step. Run `ordexa next` yourself when unsure, after an error, or
after a break. The path it drives:

1. **Set up.** `ordexa init` (optionally `--tmp <dir>`: all of Ordexa's temp files go there; default
   the system temp folder), then `ordexa doctor`. The tool runs `<python> -m pytest`, so config
   `python` must be an interpreter with pytest; `next` warns until doctor has proven it. If doctor
   lists options, take the first that applies: an interpreter with pytest that already exists
   (`ordexa init --python <path>`); a venv with pytest, only if installing is allowed; otherwise ask
   the owner. Never install what the owner has not allowed.
2. **Intake.** `ordexa intake add docs/PRD.md --kind prd`; `ordexa intake blocks` shows every block ID.
   Commit the source with your next ledger commit.
3. **Ledger.** In `ordexa.batch.jsonl` write requirements (cite `blocks`; `source_ids` are the labels
   the source gives, else the section number; copy statements in the source's language; mark a
   priority you chose `"priority_source":"assumed"`), OPEN items (citing their blocks), conflicts,
   assumptions, references for text pointing elsewhere ("详见第…节"), and exclusions with reasons;
   give each common omission `ordexa verify` lists (O10) a disposition (`ordexa help omissions`).
   Scope split: write scenarios for every requirement you include (`layer` is required for MUST).
   Mark a SHOULD/COULD `"deferred": "<reason>"` only with a reason; the owner decides on the page.
   `ordexa add --from ordexa.batch.jsonl`; repeat until `next` stops asking. Aliases (`"as"`) work
   inside one batch file only; later, use IDs from `ordexa add --list <kind>`.
4. **Scope.** Commit the source and ledger (`git add docs/PRD.md .ordexa .gitignore`, `git commit`),
   then `ordexa plan --scope` writes `plan/SCOPE.md`; commit it (`git add plan`, `git commit`).
   Show it to the owner and record their verdict:
   `ordexa review scope --verdict confirmed|rejected --channel chat --quote "<their exact words>"`
   (long or multi-line words: `--quote-file .ordexa/local/quote.txt` instead of `--quote`).
5. **Plan.** Write tasks (outcome, scenarios, write_scope, depends_on, risk), add them, `ordexa plan`.
6. **Details.** Add `given`/`when`/`then` to the scenarios of the next task, `ordexa plan`. Use the
   source's concrete values (numbers, limits, wording); a negative scenario also says what must not
   change; a time-based one fixes the clock.
7. **Build one task at a time:** `ordexa begin <T>`, `ordexa run red`, `ordexa run green`,
   optionally `ordexa run refactor`, `ordexa submit <T>` (L1), a review for high-risk tasks
   (`ordexa review task <T> … --by fresh-session`, as `next` prints it),
   `ordexa close <T>` (reruns every DONE scenario). Then the next task.
8. **Milestones.** Once a milestone's tasks are DONE, `ordexa close <M>` reruns every test, then
   `ordexa review milestone <M>` (`ordexa help milestone`). `next` says when everything is done.
   Before you stop: `ordexa handoff` (writes HANDOFF.md and plan/DELIVERY.md). The complete pack
   (docs, browser E2E evidence, L2, export): `ordexa help pack`. Profile DEMO only if the owner
   asks (`ordexa help delivery`). If HANDOFF.md exists, read it first.

## Commit rhythm

- **Sources, ledger and views:** commit the source when you register it, and commit `.ordexa/` and
  `plan/` after `add`, `plan` and `review`: `git add docs/PRD.md .ordexa .gitignore`, plus `plan` once
  it exists (before the first `plan --scope` it does not), then `git commit`. `init` writes the
  `.gitignore` lines that keep the batch file and `.ordexa/local/` out.
  `review scope` refuses while a source is uncommitted; `begin`, `submit` and `close` refuse while
  the ledger or views are (E12).
- **Tests only:** one failing test per scenario token, named `test_<what>__SC_0001`, with its own
  assert; commit only test, test-support and config files; then `ordexa run red`.
- **Src only:** implement inside the task's `write_scope`; commit only those files; then
  `ordexa run green`. Changing a test after RED is refused (E10).

## Going back after GREEN (rework)

Until a task is DONE you may run red or green again at any time; `next` and every refusal print the
commands that work now. Changed tests: commit them, `ordexa run red`. A test that already passes on
HEAD needs a counterexample (a wrong implementation on a side branch, `ordexa run red --against <commit>`)
or, for a changed test that is not provably stronger, `--unproven <token>`. Test changes,
counterexamples, flaky reruns, rewritten history and similar are review triggers: `next` writes the
review package; record the fresh-session reviewer with `--commit <L1 commit>` (plus `--answers` after
a rejection, `--dispose` for each mandatory observation). Never rewrite recorded commits (no rebase, no `git commit --amend`).
`ordexa help rework` has the details.

## Changing finished work

A DONE task, its scenarios, its basis or its accepted tests change only through an amendment: add
`{"kind":"amendment","reason":"<why>"}` to the batch, `ordexa amend propose --from ordexa.batch.jsonl`,
read what it reopens and marks STALE, then `ordexa amend apply` (`ordexa help amend`).

## Owner answers

Record what the owner decides with their exact words: `{"kind":"decision","channel":"chat",
"quote":"<their words>","text":"<one line>", ...}`. A **scope** decision (the default) changes what is
built: `closes` (the OPEN or conflict it answers), `overturns` or `amends` (assumptions it contradicts or
corrects), `on` (requirements it applies to); it needs a new scope confirmation, and affected tasks are
replanned. A **process** decision (`"class":"process"`, optionally `"task":"T-…"`) is about how or when
to work; `"hold":true` stops the task or project until a later process decision `corrects` it with
`"hold":false`. Decisions are never edited: correct one with a new decision (`corrects`). A partial
answer closes the OPEN and opens a new one for the rest. Never write the owner's facts into an
assumption as if they were your guess. `ordexa help open` has the full table.

## When the owner says no

Record the rejection verbatim with `ordexa review scope --verdict rejected --quote "<their words>"`.
`ordexa next` shows their words; record what they said as decisions, change only what they asked (a
priority they set gets `"priority_source":"owner"`), run `ordexa plan --scope`, and ask again. Never
argue the PRD into saying something else, and never record a confirmation they did not give.

## Help

`ordexa help` lists every topic and code on one screen. Start with `ordexa help start`.
