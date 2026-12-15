# Common omissions (D-16)

The tool carries a list of 13 general questions (actions, data, pages) and checks whether the
registered sources mention each one: who may and may not act, failures, undo, simultaneous
actions, limits, audit, notifications, data retention, deletion, privacy, page states, screen
widths, and a page without permission. It reads every current block and heading, excluded ones
too. SCOPE.md lists each question as mentioned (words and lines) or possibly missing; the page
questions apply only when a prd source names a page (页面, 界面, app …).

Run `ordexa verify`: O10 lists every possibly missing question without a disposition. Give each
one a disposition with an `omission` entry (ID `M-`), exactly one of three ways:

```
{"kind":"omission","check":"OM-ACT-UNDO","covered_by":["R-0007"]}
{"kind":"omission","check":"OM-ACT-AUDIT","open":"Q-0004"}
{"kind":"omission","check":"OM-PAGE-*","na":"no user interface: a command-line batch job"}
```

- `covered_by`: requirements or references (`RF-`) that already say it in other words. Point only
  at one that cites source blocks, or a requirement with an owner decision `on` it; never at an
  external (`X-`).
- `open`: an OPEN item for the owner. Several questions may share one collecting OPEN: list each
  concrete question in its text, write `on: "*"` and `"blocking": false`. To give a question an
  assumption (the owner may ask for that, or work needs its answer first), move it to its own OPEN
  with `on` naming the requirements it really affects, covered by one assumption: one per question,
  never on `"*"`, which would make every task replan once the owner overturns it.
- `na`: the reason it cannot apply (no payment, so no refund). The wildcards `OM-ACT-*`,
  `OM-DATA-*` and `OM-PAGE-*` take only `na`; a single question's entry wins over a wildcard.
- Page states and screen widths the PRD does not give: use `open`, do not invent scenarios.

One live entry per question: to change it, update it (`{"id":"M-0003","covered_by":null,"open":"Q-0005"}`).
Entries are never E01: when a requirement is deferred or an OPEN is answered, the disposition
still holds; when every target is withdrawn it lapses and the question is untreated again (O10
says why). The owner sees the section and confirms it with the page.

Limits of this first version: it checks a mention, not whether it is right. A partial omission
(one action has an undo, another has none) and omissions specific to a domain are not found.
