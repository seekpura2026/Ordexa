# Scope page and confirmation

`ordexa plan --scope` writes `plan/SCOPE.md` in the owner's language (config `lang`, default zh):
sources; coverage (cited by requirements / references / OPEN items, excluded, uncovered, and 沿用 n
for blocks covered through an unchanged chain); counts by priority; every requirement with source IDs,
priority (marked assumed or set by owner), risk, cited block lines (a changed block shows its new
location, （标题已改：“old” → “new”） or （在排除范围内：EX-…）), scenario count or 暂缓, and a mark when the statement is not whole source text
(（节选）, （另引）, （改写）, see `ordexa help ledger`); the deferrals with reasons; exclusions; OPEN items and conflicts; the assumptions in
effect; overturned assumptions; the owner's decisions with their quotes; references; external
items; the common omissions (`ordexa help omissions`) with each question's mention or 可能遗漏 and
its disposition; appendices with scenario titles and the marked statements beside the source text; and,
below the meta line, the changes since the last review: every page entry added, removed or
changed, with old → new per field; and the source changes since the last confirmation (edited, moved
and deleted blocks with old → new text, renamed headings, new blocks under excluded headings).

## Confirmation

Show SCOPE.md to the owner (or the owner proxy). Record their verdict and their exact words:

```
ordexa review scope --verdict confirmed --channel chat --quote "<their exact words>"
ordexa review scope --verdict rejected  --channel chat --quote "<their exact words>"
```

Use `--channel document` when the owner answered in a document (e.g. a signed-off copy), and
`--quote-file .ordexa/local/quote.txt` instead of `--quote` for long or multi-line words (UTF-8; only
that git-ignored folder).

- Do not paraphrase, and never write a confirmation the owner did not give.
- A chat or document confirmation is recorded with `verified: false` ("recorded, not verified").
- The review binds to the ledger digest and to the scope page the owner saw. If the page
  changes later (a requirement, a scenario added, withdrawn or retitled, an exclusion, OPEN item,
  assumption or source changes), the confirmation no longer applies and the owner must confirm again.
- Confirming also confirms every assumption in effect, assumed priority, risk judgement and
  deferral on the page.
- Confirmation needs full coverage (E05), an explicit scope for every requirement (E06), and every
  registered source committed (E12).
- After a rejection, `ordexa next` shows the owner's words. Record what they said as decisions
  (`ordexa help open`), change only what they asked, run `ordexa plan --scope` and ask again. In
  the same batch, also correct your own wording that their decision makes wrong, and tell them;
  never change the owner's words or the PRD's.
