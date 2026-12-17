# Delivery: the documents, the handoff, the export, DEMO

## The documents

`ordexa handoff` writes `plan/DELIVERY.md` (the owner's language) and `HANDOFF.md` (for the next agent). Both are
tool files: they never count, and committing them changes no counted tree. `next` renders them and compares the
text: a document that differs (a hand edit, or a change since the last handoff) gives "Everything is done; write
the delivery documents", Then `ordexa handoff`, then the commit. `handoff` works in every state and is never refused for
progress.

DELIVERY.md starts with the status line:
- `scope not ready …`, `scope page waiting for the owner's confirmation`, `plan not built`; `N task(s) not DONE`;
  `milestone M1 not closed`;
- `AM-… not covered by a full rerun (E19)`; `counted files changed since the full rerun at …`;
- `DELIVERABLE: full rerun at <commit> (M1)`; under DEMO, `DEMO：不做交付声明`.

Then the level (L1, self-verified, not independently rerun), the full rerun, the milestone reviews, and: verified
items with their level and proof; items verified only under fake or sandbox; SHOULD/COULD not covered;
non-functional, external and deployment items not verified; confirmations and decisions by chat (recorded, not
verified); assumptions and exclusions; changes; counted code outside every DONE task's write scope.

HANDOFF.md's first line says what a new clone runs: `git fetch origin '+refs/ordexa/*:refs/ordexa/*'`, then
`ordexa doctor`, then `ordexa next`. If HANDOFF.md exists, read it first. It lists the tasks, milestones, what waits
for the owner, what is owed, the known problems (weak proofs, listed tests, accepted tests changed outside an
amendment, unverified external items) and the first ready task.

Quality only a person can judge: write its testable part as requirements and scenarios, mark the requirement high
risk, and the owner reviews it.

## The export

`ordexa handoff --export <folder>` needs a folder outside the project, a clean tree and current documents. It writes
a git bundle (HEAD, its branch and every `refs/ordexa/*`) and a zip of HEAD's files, then checks itself: a clone from
the bundle, with the runs fetched, must give the same doctor result and status. Restore: `git clone <bundle> <dir>`,
then `git -C <dir> fetch <bundle> '+refs/ordexa/*:refs/ordexa/*'`.

E20 refuses a high-confidence secret (a PEM or PGP private key; AWS, GitHub, Slack, Google or Stripe live keys; a
value with `EXAMPLE` never matches) in any file, any name a file had, ref names, commit or tag messages (nested too)
or run records the export carries, read without replace refs, or a symlink leaving the repository. In a file in
HEAD: change it, commit, `ordexa next` (the milestone reruns), rotate a real secret; in a registered source: change
it with the owner, `ordexa intake add <path> --kind <its kind>`, `git add -A`, commit, `ordexa next`. Only in
history: `--no-history` writes HEAD's files only, with no history and no evidence; rewriting history is outside
Ordexa. A PEM header is an observation only if every path its file ever had is a test or test-support file. A
key-shaped ref name: rename the branch or delete the ref, as printed. `add`, `amend` and `review` (quotes,
`--dispose`) refuse secret-shaped text (I02: write `<redacted>` instead); Ordexa writes its records, the source
registry, views and documents redacted. Symlinks are zipped as links.

The run records travel only through remotes with the `refs/ordexa/*` refspecs: `handoff` and the end step name a
remote without them (`ordexa init` adds them, then `git push`). A clone without them stops at the fetch step.

## DEMO

Only if the owner asks: an amendment with `"profile":"DEMO"`. The scope page names the profile, so the owner
confirms it again. Under DEMO, E05 is an observation, a task closes from GREEN_OK (L0), reviews are optional, and a
milestone closes after a green rerun unless a rejection is open; no status says DELIVERABLE. Switching back
(`"profile":"DELIVERY"`) must reopen every task whose last close was under DEMO, whatever its state: a DEMO close
never counts under DELIVERY; the refusal prints the full line, and the owner confirms the scope again.
