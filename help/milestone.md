# Milestones: the full rerun and its review

A task belongs to a milestone with `"milestone": "M1"`. Leave it out unless the owner names milestones: every task
is then in `M1`. A name is letters, digits, `_` and `-`; it may not differ from another name only by case, or
look like a task ID (`T-` and digits). While the milestone has an open rejection (below), `add` refuses to move a
task out of it: `null`, `"M1"` written out or a case change count when the milestone changes.

## Order in `ordexa next`

A REOPENED task comes first. A milestone whose tasks are all DONE (READY) comes before beginning more tasks:
rerun first, then the review.

```
ordexa close M1                       # reruns every collected test in a clean checkout of HEAD
ordexa review milestone M1 --verdict approve|reject --channel chat --by fresh-session --quote "<their words>"
```

## `ordexa close <M>`

It needs no task in progress, a clean tree and every member DONE (else E22). It runs the DONE scenario tests and
every untokenized test (a failure is only listed while another task is unfinished). Tests with only
unknown tokens, a retired token or an unfinished task's token do not run. Each test failing in the full order
runs twice more, each time alone in its own process; one that failed in any rerun runs 3 times next time. One
failing parametrized case fails the test. A file failing at collection, or a test that ends the process, is a
failure of its own; tests not collected (`collect_ignore`) or deselected by the test config are listed.

`close` prints each failure's `<type>: <first line>` and the innermost project place (`file:line`); `next` routes
it by that place:
- code in no task (a shared test helper, a conftest, a package `__init__.py`, config): fix it, commit,
  `ordexa close M1` (tests it stopped get no step of their own);
- a file only in the working tree: commit it (`git add -f`) or have the test create it;
- a DONE token's test missing, doubled, marked skip, deselected or not run: restore it, keep one, remove the mark or
  the selection, make it run;
- a DONE task's code or scenario test failing all 3 runs: the amendment reopening that task;
- an untokenized test failing in its own file: fix it (the code or the test), commit, `ordexa close M1`;
- passing alone or only sometimes (1 or 2 of 3): a test before it may leave state behind, or it is flaky: fix it,
  commit, `ordexa close M1`. It still fails the rerun; it never reopens a task.

## The review

`next` writes `.ordexa/local/review/M1.md` after a green rerun. First come the weak RED proofs, each with its source
(would it fail on a wrong implementation?): `not-implemented`, and two signals that refuse nothing:
- `assertion outside the test function (<file:line>)`: RED failed in a fixture, teardown, helper or at import;
- `went green with no src change`.

Then: questions for members without their own review; result-changing code (approving counts as having seen it);
E17 keys; commits outside any task; lost untokenized test code; listed tests; replans; one counted diff (from the
newest approved rerun before the members began); each scenario test file.

`review milestone` takes no `--commit` or `--dispose`: it binds the package's rerun. Only
`--by fresh-session` or `owner` counts. Once M has a non-self rejection, every later approval needs `--answers`
with the last one; `next` prints it. A rejection of something outside the tasks (docs, config): fix it, commit,
`ordexa close M1`, then approve with `--answers`. Any change since the package (a close, an amendment, the
environment, a commit that counts: README too, every file but Ordexa's own and the registered sources) needs a new
rerun and review: finish the docs before the last review.

CLOSED: every task DONE, the current rerun green and approved, no rejection after. The delivery compares HEAD with
the newest approved rerun, never an unreviewed one.

## Limits

A test asserting too little (only a type, or "no error") on a task that changed src carries no signal, and any src
change (a comment too) hides "went green with no src change": the reviewer reads the tests. An
accepted test changed outside any task cannot be declared; it is listed.
