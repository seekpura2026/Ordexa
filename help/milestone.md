# Milestones: the full rerun and its review

A task belongs to a milestone with `"milestone": "M1"`. Leave it out unless the owner names milestones: every task
is then in `M1`. A name is letters, digits, `_` and `-`; it may not differ from another name only by case, or
look like a task ID (`T-` and digits). While the milestone has an open rejection (below), `add` refuses to move a
task out of it: `null`, `"M1"` written out or a case change count when the milestone changes.

## Order in `ordexa next`

1. A REOPENED task comes first: no milestone step while one exists.
2. A milestone whose tasks are all DONE (READY) comes before beginning more tasks.
3. Then: rerun first, then the review.

```
ordexa close M1                       # reruns every collected test in a clean checkout of HEAD
ordexa review milestone M1 --verdict approve|reject --channel chat --by fresh-session --quote "<their words>"
```

## `ordexa close <M>`

It needs no task in progress, a clean tree and every member DONE (else E22). It runs the DONE scenario tests and
every test that carries no token. While another task
is unfinished, an untokenized failure is only listed; once every task is DONE it fails. Tests that carry only
unknown tokens, a retired token or an unfinished task's token are not run. A test that fails in the full order runs
twice more, alone, in the same rerun; one that failed in any rerun runs 3 times next time. A test file that fails at
collection is a failure of its own; one whose tests were not collected (`collect_ignore`) is listed. If nothing
counted changed since the last green rerun, it says "nothing to rerun".

When it fails, `close` prints each failure's class, place and message, and `next` names the step:
- a conftest or config file failing at collection: fix it, commit, `ordexa close M1`;
- a file only in the working tree: commit it (`git add -f`) or have the test create it;
- a DONE token's test missing, doubled, marked skip or not run: restore it, keep one, remove the mark, make it run;
- a scenario test failing all 3 runs: the amendment reopening the task that owns it;
- an untokenized test or test file failing: fix it (the code or the test), commit, `ordexa close M1`;
- passing alone or only sometimes (1 or 2 of 3): a test before it may leave state behind, or it is flaky: fix it,
  commit, `ordexa close M1`. It still fails the rerun; it never reopens a task.

## The review

`next` writes `.ordexa/local/review/M1.md` after a green rerun. It lists first the weak RED proofs, with each
test's source and one question (would it fail on a wrong implementation?): `not-implemented`, and two signals that
refuse nothing:
- `assertion outside the test function (<file:line>)`: the RED failed in a fixture, teardown, helper or at import;
- `went green with no src change`.

Then, for members closed without their own review, questions per scenario; new result-changing code (approving
counts as having seen it) and that on the members' closes; E17 keys; commits outside any task; lost untokenized
test code; listed tests; replans; one counted diff (from the newest approved rerun before the members began) and
each scenario test file.

`review milestone` takes no `--commit` and no `--dispose`: it binds the rerun in the package. Only
`--by fresh-session` or `owner` counts. Once M has a non-self rejection, every later approval needs `--answers`
with the last one; `next` prints it. Any change since the package (a close, an amendment, the environment, a
commit that counts: README too, every file but Ordexa's own and the registered sources) needs a new rerun and
review: finish the docs before the last review.

A milestone is CLOSED when its tasks are DONE, its current rerun is green and approved, and no rejection came after.
The delivery compares HEAD with the newest approved rerun, never an unreviewed one.

## Limits

A test whose own function asserts too little (only a type, or "no error") on a task that changed src carries no
signal, and any src change (a comment too) hides "went green with no src change": the reviewer reads the tests. An
accepted test changed outside any task cannot be declared; it is listed.
