# Milestones: the full rerun and its review

A task belongs to a milestone with `"milestone": "M1"`. Leave it out unless the owner names milestones: every task
is then in `M1`. A name is letters, digits, `_` and `-`; it may not differ from another name only by case, or equal
a task ID. While the milestone has an open rejection (below), `add` refuses to move a task out of it.

## Order in `ordexa next`

1. A REOPENED task comes first: no milestone step while one exists.
2. A milestone whose tasks are all DONE (READY) comes before beginning more tasks.
3. Then: rerun first, then the review.

```
ordexa close M1                       # reruns every collected test in a clean checkout of HEAD
ordexa review milestone M1 --verdict approve|reject --channel chat --by fresh-session --quote "<their words>"
```

## `ordexa close <M>`

It needs no task in progress, a clean tree and every member DONE (else E22 names them). It runs the DONE scenario
tests (each still needs exactly one test: no test is E22) and every test that carries no token. While another task
is unfinished, an untokenized failure is only listed; once every task is DONE it fails. Tests that carry only
unknown tokens, a retired token or an unfinished task's token are not run. A test that failed in any rerun runs 3
times next time. If nothing changed since the last green rerun (the counted files, the members, their closes, the
amendments, the environment), it says "nothing to rerun".

When it fails, `next` names the step:
- a failing scenario test: the amendment reopening the task that owns it;
- a failing untokenized test: fix it (the code or the test), commit, `ordexa close M1`;
- a DONE token with no test: restore it, commit, `ordexa close M1`;
- checkout problems: the file or config fix, as for a task run;
- fails only sometimes: `ordexa close M1` again; a pass counts.

## The review

`next` writes `.ordexa/local/review/M1.md` once the rerun is green. It lists first the weak RED proofs, with each
test's source: `not-implemented`, and two signals that refuse nothing:
- `assertion outside the test function (<file:line>)`: the RED failed in a fixture, teardown, helper or at import;
- `went green with no src change`.

Then, for members closed without their own review, questions per scenario; new result-changing code (approving
counts as having seen it); accepted tests changed outside a task (E17 keys); untokenized test code lost since the
milestone began; replans; one counted diff and each scenario test file.

`review milestone` takes no `--commit` and no `--dispose`: it binds the rerun in the package. Only
`--by fresh-session` or `owner` counts. After a non-self rejection, an approval needs `--answers RV-…`; `next`
offers the amendment that reopens tasks, or the re-review. Any change since the package (a commit that counts, a
close, an amendment, the environment) needs a new rerun and review.

A milestone is CLOSED when its tasks are DONE, its current rerun is green and approved, and no rejection came after.

## Limits

A test whose own function asserts too little (only a type, or "no error") on a task that changed src carries no
signal: the reviewer reads the tests. An accepted test changed outside any task cannot be declared; it is listed.
