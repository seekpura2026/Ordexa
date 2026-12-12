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
   by hand, never run pytest yourself to decide anything, never mark anything verified.
3. **One rule, one fix.** When a command fails, read the code it prints and run `ordexa help <code>`.
   Fix that one thing. Do not read the tool's source code.

## Always run `ordexa next`

It prints exactly one action: what to do, which file to write, the command to run, and the help topic.
Do it, run the command, then run `ordexa next` again. The path it drives:

1. **Set up.** `ordexa init`, then `ordexa doctor`. The tool runs `<python> -m pytest`, so config
   `python` must be an interpreter with pytest. If doctor prints a `fix`, run exactly those commands
   (they create `.venv`, install pytest, and run `ordexa init --python .venv/bin/python`).
2. **Intake.** `ordexa intake add docs/PRD.md --kind prd`; `ordexa intake blocks` shows every block ID.
3. **Ledger.** In `ordexa.batch.jsonl` write requirements (cite `blocks`, keep the PRD's own numbers
   in `source_ids`, copy statements in the PRD's language, mark a priority you chose with
   `"priority_source":"assumed"`), a scenario placeholder with `layer` for every MUST, OPEN items,
   assumptions, references for text pointing elsewhere ("详见第…节"), and exclusions with reasons.
   `ordexa add --from ordexa.batch.jsonl`; repeat until `next` stops asking. `ordexa add --list <kind>`
   shows IDs.
4. **Scope.** `ordexa plan --scope` writes `plan/SCOPE.md`. Show it to the owner and record their verdict:
   `ordexa review scope --verdict confirmed|rejected --channel chat --quote "<their exact words>"`.
5. **Plan.** Write tasks (outcome, scenarios, write_scope, depends_on, risk), add them, `ordexa plan`.
6. **Details.** Add `given`/`when`/`then` to the scenarios of the next task, `ordexa plan`.
7. **Build one task at a time:** `ordexa begin <T>`, `ordexa run red`, `ordexa run green`,
   optionally `ordexa run refactor`, `ordexa submit <T>` (L1), a review for high-risk tasks
   (`ordexa review task <T> --verdict approve|reject --channel chat --by fresh-session --quote "…"`),
   `ordexa close <T>` (reruns every DONE scenario). Then the next task.
8. **Done.** `next` says plainly when every task is DONE@L1. Handoff and DELIVERY.md come in P2.

## Commit rhythm

- **Ledger and views:** after `add`, `plan` and `review`, commit `.ordexa/` and `plan/`
  (`git add .ordexa plan`, `git commit`). `begin`, `submit` and `close` refuse otherwise (E12).
- **Tests only:** one failing test per scenario token, named `test_<what>__SC_0001`; commit only test,
  test-support and config files; then `ordexa run red`.
- **Src only:** implement inside the task's `write_scope`; commit only those files; then
  `ordexa run green`. Changing a test after RED is refused (E10).

## When the owner says no

Record the rejection verbatim with `ordexa review scope --verdict rejected --quote "<their words>"`.
`ordexa next` shows their words; change only what they asked (a priority they set gets
`"priority_source":"owner"`), run `ordexa plan --scope`, and ask again. Never argue the PRD into
saying something else, and never record a confirmation they did not give.

## Help

`ordexa help` lists every topic and code on one screen. Start with `ordexa help start`.
