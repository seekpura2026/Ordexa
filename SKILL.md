---
name: ordexa
description: >-
  Turn a PRD or spec into a construction package (施工包): requirements, scenarios, tasks and
  evidence, with the tool deciding every next step. Use when the user says "PRD 转施工包",
  "把 PRD 拆成任务", "生成施工包", "需求拆解", "范围确认", "ordexa", "PRD to construction package",
  "plan this PRD", "break this PRD into tasks", or "construction package".
---

# Ordexa

Ordexa is a coordinator for "requirement -> scenario -> task -> evidence".
You write meaning into a ledger and the code; the `ordexa` tool decides the next step, writes the
views, runs the tests itself and records evidence. L0 and L1 are self-verified（自验证）.

Run it as `python3 -I <this skill>/bin/ordexa <command>` from inside the project.
Below, `ordexa` means that command.

## Three iron rules

1. **Never invent facts.** Do not change the PRD's wording, priorities or numbers to make a
   check pass. If something is unknown, write an OPEN item and, if needed, an assumption the
   owner confirms. Record the owner's words verbatim; never write a confirmation they did not give.
2. **Only the tool writes state.** Your only file is `ordexa.batch.jsonl` at the project root; load it
   with `ordexa add --from ordexa.batch.jsonl`. Never edit `.ordexa/` or `plan/` by hand; never mark
   anything verified yourself.
3. **One rule, one fix.** When a command fails, read the code it prints and run
   `ordexa help <code>`. Fix that one thing. Do not read the tool's source code.

## Always run `ordexa next`

`ordexa next` prints exactly one action: what to do, which file to write, the command to run
afterwards, and the help topic. Do it, run the command, then run `ordexa next` again.

The usual path in this version:

1. `ordexa init`, then `ordexa intake add docs/PRD.md --kind prd`.
2. `ordexa intake blocks` shows every block ID. Write requirements (citing blocks and the
   PRD's own numbers), scenario placeholders for every MUST, OPEN items, assumptions and
   exclusions into `ordexa.batch.jsonl`; run `ordexa add --from ordexa.batch.jsonl`. Copy statements
   in the PRD's language; mark a priority you chose as `"priority_source":"assumed"`. Text pointing
   outside the sources ("详见第…节") becomes a `reference`. `ordexa add --list <kind>` shows IDs.
3. `ordexa plan --scope` writes `plan/SCOPE.md`. Show it to the owner and record their verdict:
   `ordexa review scope --verdict confirmed|rejected --channel chat --quote "<their words>"`.
4. Write tasks, `ordexa add --from ...`, then `ordexa plan`. Check with `ordexa plan --check`.
5. Build one task at a time: add given/when/then, `ordexa begin <T>`, commit failing tests named
   `test_…__SC_0001`, `ordexa run red`, commit the code, `ordexa run green`, `ordexa submit <T>`,
   a review for high-risk tasks, `ordexa close <T>`. Never run pytest yourself to decide anything.

## Help

`ordexa help` lists topics and codes. Topics: `start`, `intake`, `ledger`, `references`, `scope`,
`open`, `plan`, `verify`, `build`, `tokens`, `failures`, `evidence`. `ordexa doctor` checks Python, git, the Ordexa version and the project lock.
