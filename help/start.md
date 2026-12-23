# Ordexa: start here

Ordexa turns a PRD into a construction package: requirements -> scenarios -> tasks -> evidence.
You write meaning (the ledger); the tool decides the next step and writes the views.

## The loop

1. Run `ordexa next`. It prints exactly one action: what to do, which file to write,
   the command to run afterwards, and the help page to read.
2. Do that one thing. Run the command it names.
3. Repeat. Never guess the next step; never edit `.ordexa/` or `plan/` by hand.
   Your only files are the batch, `ordexa.batch.jsonl` at the project root, and a quote file in
   `.ordexa/local/` for `--quote-file`.

## Project states

| State | Meaning | Leaves with |
|---|---|---|
| INTAKE | sources registered; ledger being written | `ordexa plan --scope` |
| SCOPE_PENDING | `plan/SCOPE.md` is current; owner has not confirmed it | `ordexa review scope` |
| SCOPED | owner confirmed this exact scope page | `ordexa plan` |
| PLANNED | task DAG and task cards are current | `ordexa begin <T>` |
| BUILDING | tasks are being built (`ordexa help build`) | every task DONE@L1（自验证） |
| DONE | milestones closed; `next` says DELIVERABLE once the documents are current (`ordexa help delivery`) | — |

Any change that alters the scope page (requirements, scenarios added, withdrawn or retitled,
deferrals, exclusions, OPEN items, conflicts, assumptions, decisions, references, external items,
sources) sends the project back to INTAKE and
needs a new confirmation. When every task is DONE, `next` says so.

## Commands in this version

`init [--lang zh|en] [--python <path>] [--tmp <dir>] [--verifier <dir>]`, `intake add|blocks`, `add --from|--list`, `plan [--scope|--check]`,
`review scope|task|milestone`, `next`, `verify [--quick] [--all] [--audit]`, `help <code|topic>`, `doctor`,
`begin <T>`, `run red|green|refactor`, `submit <T>`, `close <T|M>`, `amend propose|apply`, `doctor --migrate`,
`handoff [--export <folder> [--no-history]]` (`ordexa help delivery`).
Milestones (`ordexa help milestone`): once their tasks are DONE, `close <M>` reruns everything, then a review.

## Errors

Every error prints a code, a location, a one-line message, the fix, and `ordexa help <code>`.
Read that help page; do not read the tool's source.

## Topics

`intake`, `ledger`, `references`, `scope`, `open`, `plan`, `verify`, `build`, `rework`, `tokens`,
`failures`, `evidence`, `amend`, `milestone`, `delivery`, `verifier`, `pack`.
