# P2d detailed design: the local L2 verifier (v5)

- Base: `main` at e36689d (PLAN v4.39). "PLAN n" is line n of `docs/PLAN.md` there; code paths are under `ordexa/`.
- Status: v4. v3 came after two red-team passes (draft 1: 10 must, 12 should, 9 nit; draft 2: 4 must, 8 should,
  3 nit) and the lead's decision on every finding (§10); v4 adds the fixes of the P2d-1 review (§10.1); v5 the
  findings of the P2d-1b review, for P2d-1c (§10.2). It is part of the PLAN's P2d spec; where they differ, the PLAN
  rules.

## 0. Summary

L2: a verifier the builder's OS account cannot reach reran committed work and signed what it saw (PLAN 86). On this
Mac (decision D1, option 1): two hidden users, `ordexarun` (runs one job at a time and is cleaned out after each) and
`ordexasign` (holds the SSH signing key, decides and signs), and a small root supervisor started by launchd. The owner
installs it once with `sudo`.

Three job kinds; one place for results:

- `task` (T, commit C): rerun T's scenario tokens at C, three times each.
- `suite` (commit C): rerun the whole suite at C (scenario tokens three times).
- `audit` (commit D): run no repository code; from the verifier's own signed results, state what holds at D's
  content: per task, and for delivery. Sign that.

Signed statements stay in the verifier's folder (`results/`, `log/`), which only `ordexasign` writes. Nothing L2 is
written into the repository. The builder's tool reads the folder to show states (advisory, T23); the **audit job's
statement is the check that counts**, and the lead and the gate judge read it in place.

**Content key.** Every rule compares content, not commits: `key(c)` = SHA-256 of the sorted rows of
`git ls-tree -r -z c`, each row followed by a NUL (a path may hold a newline, never a NUL), leaving out `.ordexa/`,
`HANDOFF.md` and `plan/DELIVERY.md`. A job's checkout leaves the same paths out, so the key covers exactly what the
tests can see. A statement counts for D only when its commit is an ancestor of D (or D), its tree matches that commit,
and its key equals `key(D)`. So a fail sticks to content (an empty commit gains nothing), an earlier pass on other
content never counts for D, and no commit order is needed.

Split along the trust line:

- **P2d-1, trusted side:** setup, supervisor, job, signer, the verdict rules (`ordexa/verifier/status.py`), the
  `request` command, tests. Installed root-owned; changing it later needs `sudo` again, so it is complete and
  reviewed before the owner's setup.
- **P2d-2, builder side:** requests at `close`, states and the delivery rule from `status.py`, `doctor`, `init`,
  E18, E21, help, tamper rows.

### 0.1 The open questions of the requirements brief, settled

| Q | Settled as |
|---|---|
| review timing | Now, at the start of P2d, before the admin setup (PLAN 59, 675, 1465 reworded). |
| E18 | As appendix E says: a review or confirmation with `verified: true` blocks; P2 has no signing path for reviews (D-01), so any `verified: true` is E18 (T10). |
| in-process forging | A limit. Statements list the commit's result-changing files so review sees them (PLAN 674, 2023 reworded). |
| who checks | The audit job, inside the verifier; read in place from `results/`. The builder's tool is advisory (T23). |
| milestones, delivery | Delivery at L2 needs a `suite` run at D's content in which every live token passed (and nothing failed at that content). Milestone closes stay L1 and show their suite result; the final suite covers every token (PLAN 339 reworded). |
| when, what | `close T` requests a `task` job; `close M` a `suite` job; the builder's tool requests a `suite` at HEAD when delivery needs one. Not at `submit` (PLAN 451, 2155 reworded). |
| environment | One root-owned toolchain (system Python 3.9 venv, pinned hash-checked wheels: pytest and dependencies, Playwright). With a verifier present, `init` points the project's `python` at it, so L0, L1 and L2 share one environment (PLAN 677 reworded: no per-project lock-file environments in P2). |
| platform | The builder side and `status.py` follow D-12. Supervisor and setup are the macOS form (standard-library Python calling `dscl`, `launchctl`); Linux and Windows forms are P5. |
| where results live | `/Users/Shared/OrdexaVerifier/`. Statements do not travel with the repository; relays on this Mac read the same folder; other machines have no L2 in P2. |
| updates | The same setup line with a newer reviewed hash; it keeps the key and the results. |
| reach | Run results only (T01–T03, T17, T23, T39, a job's residue). Ledger edits (T32, T42, T54) stay limits. |
| appendix D | L2 column for T01–T03, T10, T17, T23, T39; new rows T69–T81 (§7); a pointer to T52–T68 in the design documents; P2 exit 3 covers all. |
| counting | All in `ordexa/verifier/` (`.py` only), counted as core. |
| labels | "DELIVERABLE at L2 (independent rerun)" / "DELIVERABLE at L1 (self-verified, not independently rerun)". |
| the gate | L2 is asynchronous; dependents wait for DONE@L1 only. The judge queues an audit of the trial's final commit; the relay meets "DONE@L2" when that audit's verdict for the relay task is `pass` within 30 minutes of the trial's end. Capacity is measured before the gate. |
| supervisor, signer | Supervisor as root, never parses bundles or job messages beyond size and shape. Signer as `ordexasign`, runs no git and no repository code. |
| naming | 验证者; `ordexa/verifier/`; `ordexa-verifier`. Worker departures are "偏离 1, 2". |
| T08 | Open until P2d-2 extends E21 to the verifier setting. |

## 1. Threat model, guarantee, limits

The adversary is the builder: agents running as the owner's account (`cc`). It can write anything `cc` can write
(repositories, refs, grafts and shallow files, the installed tool, venvs, shell startup files, LaunchAgents, files in
world-writable folders) and run processes as `cc`, also while a job runs. It cannot `sudo`. It writes every commit
the verifier runs, including test code that runs inside the verifier.

**Guarantee.** A signed statement says: the verifier, with its own copy of Ordexa and its own toolchain, in a sandbox
cleaned of every earlier job, fetched exactly the named commit from a bundle (objects checked, no replace refs, no
grafts), and saw these outcomes. An audit statement says what those statements add up to at D's content, by the
fixed rules of §3.6.

**Limits** (PLAN §5.6 and help say them):

- The commit's own code decides what its tests report: it can forge the plugin's report in-process (T74), shadow
  pytest, the plugin or standard-library modules with top-level files, read world-readable files, or call services
  the builder runs on localhost. Statements list result-changing files so review sees them.
- L2 says tests passed, not that they are good tests. Ledger and amendment edits are the commit's content.
- A crafted bundle exploiting git as `ordexarun` (objects are fsck-checked on fetch; the signer never runs git). In an
  audit job such an exploit would shape the verdict.
- Whoever reads a verdict in the owner's account can be fooled by that account's shell startup files and LaunchAgents
  (a zsh function can shadow even `/usr/bin/sudo`, T79). The lead reads statements with the harness's file reader,
  not through the shell, and checks the startup files before the owner's setup (§5).
- `result_files` is a review aid, not a complete list: entry-point plugins of a `*.dist-info` folder on an import root
  load without being listed (P2d-1 review VT-03).
- `ordexarun`'s `DARWIN_USER_CACHE_DIR` (`…/C/`) is not emptied between jobs (VT-08): a test can leave state for a
  later job's tests; the commit's own code decides its results anyway.
- `install` does not check that the tools it records outside `/Library/Ordexa` (git, the venv's base Python) are
  root-owned; the lead checks before the setup (VT-09).

## 2. Places, owners, modes

| Place | Owner | Mode | Holds |
|---|---|---|---|
| users `ordexarun`, `ordexasign` | — | — | hidden (UID 450–499, `IsHidden 1`), password `*`, shell `/usr/bin/false`, home `/var/empty`, own groups |
| `/Library/Ordexa/` | root:wheel | 755 | everything below |
| `…/verifier/` | root | 755 / 644 | `bin/`, `ordexa/`, `ordexa_runtime/` at the reviewed commit; `COMMIT` |
| `…/venv/`, `…/browsers/` | root | 755 / 644 | the toolchain; Chromium (`PLAYWRIGHT_BROWSERS_PATH`) |
| `…/verifier.pub`, `…/allowed_signers` | root | 644 | public key; `ordexa-verifier namespaces="ordexa-l2@1" <key>` |
| `…/tools.json` | root | 644 | recorded at install: the real git (`xcrun -f git`), ssh-keygen, ordexarun's `DARWIN_USER_DIR` and `DARWIN_USER_TEMP_DIR`, the shadow-name list (standard-library and toolchain top-level names) |
| `/Library/LaunchDaemons/com.ordexa.verifier.plist` | root | 644 | the supervisor, `KeepAlive` |
| `/var/ordexa/` | root | 711 | |
| `…/work/` | root | 700 | picked-up requests, bundles, the job's capped output log |
| `…/run/` | root | 711 | |
| `…/run/<id>/` | ordexarun | 700 | `home/`, `tmp/`, the bundle copy |
| `…/sign/` | ordexasign | 700 | `id_ed25519` (600) |
| `/Users/Shared/OrdexaVerifier/` | root:wheel | 755 | the drop folder |
| `…/queue/` | root:wheel | 1777 | requests |
| `…/results/` | ordexasign | 755 | `<id>.json`, `<id>.json.sig` |
| `…/log/` | ordexasign | 755 | `results.log` (644, append only) |
| `…/status/` | root | 755 | `heartbeat` |

Install refuses to finish unless every path matches this table on disk (`stat`, no ACL entries, no group or other
write except `queue/`). A unit test (no root) computes from the table what `cc`, `ordexarun` and `ordexasign` can
traverse, read and write, and checks each against the intent.

`ORDEXA_VERIFIER_DIR` (builder side only) moves the drop folder and the public key to `<dir>/` for tests; the
supervisor, the job, the signer and the audit never read it.

## 3. Protocol

UTF-8 canonical JSON (`project.canonical`). IDs: 32 lowercase hex. Names: `T-\d{4}` for `task`, `-` otherwise.
Commits: 40 hex (the builder side refuses SHA-256 repositories with a message). Caps: request 4 KB, bundle 200 MB, job
message 5 MB. Parsed JSON with a number longer than 20 digits or nesting deeper than 64 is invalid.

### 3.1 Request

```
git update-ref refs/ordexa/l2/<id> <commit>
git bundle create <tmp>/<id>.bundle refs/ordexa/l2/<id>
git update-ref -d refs/ordexa/l2/<id>
```

Then `<id>.bundle` and `<id>.json` go into `queue/` (each written as `<name>.part` with
`O_CREAT|O_EXCL|O_NOFOLLOW`, then renamed):

```
{"schema":"ordexa/l2-request@1","id":"<id>","kind":"task"|"suite"|"audit","name":"T-0003"|"-",
 "commit":"<40 hex>","key":"<content key, claimed>"}
```

`key` is the requester's claim, used only to skip duplicates (§4.1); the job checks it (a mismatch is `error`).
`ordexa-verifier request <repo> <kind> <name> <commit>` does all this (P2d-1: tests, self-test, the lead); the
builder's tool does the same in P2d-2.

### 3.2 The job (`ordexarun`)

The job first sets its own `RLIMIT_NPROC` (256) and `RLIMIT_FSIZE` (2 GB). Every git call uses the path in
`tools.json` with `GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_NO_REPLACE_OBJECTS=1` and `-c
core.commitGraph=false -c core.hooksPath=/dev/null -c core.fsmonitor=false -c fetch.fsckObjects=true -c
transfer.fsckObjects=true`.

1. `git init repo`; `git -C repo fetch --no-tags <bundle> refs/ordexa/l2/<id>:refs/heads/l2`. A bundle with
   prerequisites or without that ref → `error`. `rev-parse refs/heads/l2` must equal the request's commit; the tree is
   `rev-parse <commit>^{tree}`; `key` is computed and compared with the claim.
2. Ledger and config are read **from the commit's tree** (`git show <commit>:<path>`) with the verifier's own
   parsing code; no work tree is read.
3. Before any repository code runs (in the job's memory):
   - tokens: `task`: T's live scenario tokens at C (none → statement `none`, "no L2 needed"); `suite`: every live token.
     Every scenario token runs `max(3, its repeat)` times; untokenized tests run once.
   - `result_files`, found statically: every `conftest.py`; files declaring `pytest_plugins`; `-p` in `addopts`;
     top-level modules or packages named `pytest`, `_pytest`, `pluggy`, `py`, `ordexa_pytest_plugin` or any name in
     the shadow-name list (except `test`, `tests`).
   - The ini check: the ini the runner will pass with `-c` (`pytest.ini`, `pyproject.toml` via the toolchain's
     `tomli`, `tox.ini`, `setup.cfg` via `configparser`): any `pythonpath`, `testpaths`, `rootdir` or `confcutdir`
     entry that is absolute or leaves the checkout after `os.path.normpath`; `addopts` split with `shlex` holding any
     spelling of `-o`/`--override-ini`, `-c`/`--config-file`, `--rootdir`, `--confcutdir`. Any hit → `fail` with the
     reason (it is the commit's content). A top-level entry whose name equals one of these file names ignoring case
     but not exactly (`PYTEST.INI`), or one of these names as a symlink or any other non-regular entry, is a hit too:
     this Mac's disk ignores case and the runner follows links, so the job would check another file than pytest
     reads. The check takes its values from the file as pytest reads it (the toolchain pytest's own reader: a
     text-mode read, then `str.splitlines()`), so no line break pytest accepts (`\r`, `\x0c`, `\u2028`, …) can
     hide an option from it; a file that reader cannot read is a hit (P2d-1c).
4. `audit` only (no tests run): for each logged non-`error` statement whose commit is an ancestor of D (or D): its
   tree matches that commit's tree here, and its key equals `key(D)`. Also: D's live tasks with their live tokens and
   each token's required runs at D (`max(3, its repeat)`); `rev-list --first-parent D` (for the "last statement"
   information only); queued requests in `queue/` (read as data: kind, name, key). The log is read as data.
5. `task` and `suite`: the canary (the tool's canary, in this sandbox); then a checkout extracted from the clone
   without the paths the key leaves out (`build.exercise`, the L1 path) with a runner built from exactly
   `{"python": "<toolchain python>"}` and `TMPDIR` inside the run folder.
6. One message on file descriptor 3 (given by the supervisor; never inherited by children): request fields, commit,
   tree, key, tokens with repeats, `result_files`, and the report: per token the collected node IDs (a node counts
   for a token when the plugin collected it carrying the token, L1's rule) and per node and repeat an outcome
   (`passed`, `failed`, `error`, `skipped`, `xfailed`, `xpassed`) with a short failure line (a run whose test call
   never executed, as under `--setup-only`, is `error`: L1's E07 rule, P2d-1c); untokenized tests' outcomes
   (`suite`); the canary result; for `audit`, the facts of step 4.

### 3.3 Outcomes (decided by the signer)

- `error`: not a test result: canary failed; timeout (`task` 15 minutes, `suite` 60); crash or kill; no message or a
  malformed one; a bad bundle; a key mismatch; an invalid request with a valid ID; a supervisor restart mid-job.
  Never counts.
- `none` (`task` with no live tokens): counts as nothing; shown as "no L2 needed".
- `task`: `pass` when every token has at least one collected node and all of them passed on every repeat; `fail`
  otherwise, with reasons (token, node, first failure line, or "not collected").
- `suite`: `ran`, with per token `passed` / `failed` / `missing` (no node collected) and `others_ok` (untokenized
  tests: `passed`, `skipped`, `xfailed` are fine, as in L1's full rerun; a tokenized skip or xfail is `failed`).

### 3.4 Statement, signature, log

```
{"schema":"ordexa/l2@1","id","kind","name","commit","tree","key","outcome","tokens":{...},"others_ok":...,
 "result_files":[...],"reasons":[...],"verifier":{"commit","python","pytest","key":"SHA256:..."},"time":<int>}
```

The signer redacts the whole statement with `secrets.redact_all` (idempotent), creates `results/<id>.json` with
`O_CREAT|O_EXCL` (one statement per ID), signs it (`ssh-keygen -Y sign -f /var/ordexa/sign/id_ed25519
-n ordexa-l2@1`), writes `<id>.json.sig`, then appends `{"id","kind","name","commit","key","outcome","sha256","time"}`
to `log/results.log`.

Everything printed from a statement, here and on the builder side, is reduced to printable ASCII; the rest is escaped.

### 3.5 Audit statement

`kind: "audit"`, `commit: D`, `key: key(D)`, and:

```
"tasks":{"T-0003":{"verdict":"pass"|"fail"|"pending"|"none","statements":["<id>",...],
                   "last":{"id","commit","outcome"},"fails_elsewhere":<n>}},
"delivery":{"verdict":"pass"|"fail"|"pending","statements":["<id>",...],"failed":[tokens],"missing":[tokens],
            "fails_elsewhere":<n>},
"result_files":[...]
```

### 3.6 Verdict rules (`ordexa/verifier/status.py`; the same functions on both sides)

Let S(D) be the non-`error`, non-`none` statements whose commit is an ancestor of D (or D), whose tree matches that
commit's tree, and whose key equals `key(D)`. A token has *passed* in a statement, for D, only when that statement ran
it at least `max(3, its repeat at D)` times and every run passed; `failed` and `missing` count whatever the number of
runs.

- **Task T** (L = T's live tokens at D; none → `none`): `fail` if a `task` statement for T in S(D) is `fail`, or a
  `suite` statement in S(D) has a token of L `failed` or `missing`; else `pass` if every token of L `passed` in some
  statement of S(D); else `pending`. A request for T or a `suite` with `key(D)` still in `queue/` keeps a would-be
  `pending` pending (never `fail`).
- **Delivery** (L = all live tokens at D; none → `fail`, "nothing to deliver"): `fail` if any statement in S(D) has a
  token of L failed or missing, or a `suite` in S(D) has `others_ok` false; `pass` if a `suite` statement in S(D)
  has every token of L `passed`; else `pending`.
- `last`: T's newest statement along `rev-list --first-parent D` (any key), for information. `fails_elsewhere`: fails
  for T (or for delivery: failed tokens in suites) at other keys on that chain.

## 4. Verifier side (P2d-1)

### 4.1 Supervisor (root; launchd runs `/Library/Ordexa/venv/bin/python -I -B …/bin/ordexa-verifier supervise`)

A loop. A thread writes `status/heartbeat` (`{"time","queued","current":{"id","kind","name","commit"}|null,
"halted":null|"<reason>","verifier":"<commit>"}`) every 10 s.

1. **Start-up:** every `work/<id>` and `run/<id>` left by a restart: clean up (step 5); sign `error` ("supervisor
   restarted").
2. **Pick** the oldest `queue/<id>.json` with a valid ID. Open request and bundle with
   `O_RDONLY|O_NOFOLLOW|O_NONBLOCK`; `fstat`: a regular file, `st_nlink == 1`, within the cap; read the request once
   into memory; copy the bundle from that descriptor into a new root-created file in `work/<id>/`; unlink the queue
   entries. Never `chown`, `chmod` or reuse a file from the queue. Drop (unsigned, logged as a line in `work/` only):
   an ID already in the log; a `task` or `suite` whose (kind, name, commit) already has a non-`error` statement.
   Another commit with the same key always runs: its ledger may ask for other tokens or more runs, and reruns cannot
   hide a fail, which sticks to the key. `audit` requests are never dropped.
3. **Prepare:** `pgrep -U ordexarun` must be empty (else halt). Make `run/<id>/` (ordexarun, 700) with `home/`, `tmp/`;
   copy the bundle in as a new file owned by `ordexarun`.
4. **Run** the job as `ordexarun` (`subprocess` with `user`, `group`, `extra_groups=[]`, `umask=0o077`,
   `start_new_session=True`, `pass_fds=(3,)`, stdin `/dev/null`, stdout and stderr to `work/<id>/job.log` capped at
   1 MB); environment exactly `HOME`, `TMPDIR` (inside `run/<id>/`), `PATH=/usr/bin:/bin`, `LANG=en_US.UTF-8`,
   `PYTHONNOUSERSITE=1`, `PLAYWRIGHT_BROWSERS_PATH`; the kind's timeout. Read the message (cap 5 MB) until EOF.
5. **Clean up**, in this order: `launchctl bootout user/<uid>`; `crontab -r -u ordexarun`; `pkill -9 -U ordexarun`
   until `pgrep -U ordexarun` is empty (at most 50 rounds, else halt); `launchctl bootout user/<uid>` again; remove
   files owned by `ordexarun` in `/private/tmp`, `/private/var/tmp`, `/Users/Shared`, `/Library/Caches`; empty
   ordexarun's `DARWIN_USER_DIR` and `DARWIN_USER_TEMP_DIR`; remove `run/<id>/`.
6. **Sign:** run the signer as `ordexasign` (same form; `HOME` a fresh root-made folder), stdin one envelope
   `{"request","message","timed_out","exit"}`; timeout 2 minutes. A signer hang or crash: skip this request (logged
   in `work/`, unsigned) and go on.
7. Remove `work/<id>/`. Loop.

**Halted:** no jobs are taken; the heartbeat says why; `doctor` and `next` say "the owner looks" with the reason.

### 4.2 Signer (`ordexasign`, `ordexa-verifier sign`)

Parses the envelope with the limits of §3 (`RecursionError` → invalid). Checks the message's request fields, commit,
tree and key are consistent; decides the outcome (§3.3); for `audit`, reads its own `log/results.log` and statement
files and applies §3.6 to the job's facts; redacts, writes, signs, logs (§3.4). Runs no git and no repository code. A
message it cannot parse becomes a signed `error`.

### 4.3 Toolchain

`ordexa/verifier/requirements.txt`: only lines `name==version --hash=sha256:<hex>`; every dependency listed (pip runs
`--no-deps`); wheels only. Today: pytest 8.4.2 and its dependencies (`tomli` among them on 3.9), Playwright and its
dependencies. P2e uses the same Playwright pin. Before the setup the lead checks the list covers every benchmark the P2 gate uses.

## 5. Admin setup (owner, once)

**Before.** The lead names the reviewed hash on the item (the owner can compare it with GitHub's `main`). Right
before the paste, the lead reads with the harness's file reader `~/.zshenv`, `~/.zprofile`, `~/.zshrc`, `~/.zlogin`
and the files they source, `$ZDOTDIR` if set, `~/.zsh_sessions/`, `~/.gitconfig`, `~/.config/git/`,
`~/Library/LaunchAgents/`, and Terminal's profile startup command, and shows the owner what is there. The owner then
pastes the line into a **new** Terminal.app window (not a restored one), with no agent running in between; or, better,
from another admin account.

**The line** (one paste; the lead fills in `<hash>`):

```
sudo /usr/bin/env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin HOME=/var/root /bin/sh -c 'set -ef; D=$(mktemp -d /var/root/ordexa-setup.XXXXXX); G="git -c core.hooksPath=/dev/null -c core.fsmonitor=false -c safe.directory=* -c transfer.fsckObjects=true"; export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null; $G clone --no-local --no-checkout -q /Users/cc/.local/.sys/.v2/ws/ordexa "$D/o"; $G -C "$D/o" checkout -q --detach <hash>; /usr/bin/python3 -I "$D/o/bin/ordexa-verifier" install --commit <hash> --source "$D/o"; rm -rf "$D"'
```

Nothing that runs as root comes from a path `cc` can write: root clones into `/var/root`, and a non-local clone with
fsck re-hashes and checks every object, so the content is `<hash>`'s.

**`install`** (refuses unless root, macOS, and `<source>` at `<hash>` with a clean tree; every child step runs with
that fixed environment; idempotent):

1. Users and groups (`dscl`), hidden, no login; cron and at denied for `ordexarun`.
2. Places of §2; copy `bin/`, `ordexa/`, `ordexa_runtime/`; write `COMMIT` and `tools.json`.
3. Toolchain: `/usr/bin/python3 -m venv /Library/Ordexa/venv`; `pip install --isolated --no-input --only-binary=:all:
   --no-deps --require-hashes --index-url https://pypi.org/simple -r requirements.txt` (any other line form → refuse);
   `playwright install chromium` into `browsers/` (the network is used here only).
4. Key: keep an existing one; else, as `ordexasign`, `ssh-keygen -t ed25519 -N '' -C ordexa-verifier`; write
   `verifier.pub` and `allowed_signers`.
5. The plist; `launchctl bootstrap system …`.
6. Check every place against §2 on disk; refuse to go on otherwise.
7. Self-test: a built-in sample (a passing token, a failing token, a headless Playwright test) queued as `task`,
   `suite` and `audit` jobs; wait; verify the statements with `allowed_signers`; print `self-test: ok` and the
   fingerprint.

**After.** The lead reads `verifier.pub` with the file reader, posts its fingerprint on the item, and the owner
confirms it matches the last line the setup printed: the pinned fingerprint (PLAN 680).

What stays on the Mac: two hidden users, `/Library/Ordexa` (code, venv about 50 MB, Chromium about 250 MB), one
launchd file, `/var/ordexa`, `/Users/Shared/OrdexaVerifier`. `ordexa-verifier uninstall` (the same `sudo env -i` form)
removes all of it; old statements can then no longer be checked.

## 6. Builder side (P2d-2)

### 6.1 Configured

`init`, when the machine has a verifier (`/Library/Ordexa/verifier.pub`, or `$ORDEXA_VERIFIER_DIR/verifier.pub`):
writes `"verifier": {"key": "SHA256:…"}` and, unless `--python` is given, `"python": "/Library/Ordexa/venv/bin/python"`.
The runner then also sets `PLAYWRIGHT_BROWSERS_PATH=/Library/Ordexa/browsers`, and the environment fingerprint gains
`sys.prefix`. E21 covers `verifier`: it must equal the newest amendment that set it; with none, the value in the config
of `git log --first-parent --diff-filter=A --format=%H -- .ordexa/config.json | tail -1`; in a shallow or grafted
repository an amendment is required. Amendment lines take `verifier` (`{"key": …}` or `null`); `amend apply` writes it.
Without the key the project is "not configured": delivery at L1 with the fallback line; `doctor` and `next` print the
amendment line that turns it on when a verifier is available.

### 6.2 States (advisory: `status.py` with the builder's own git and the drop folder)

- Per DONE task, from statements at the key of its newest passing close: `DONE@L2`; `DONE@L1, L2 pending (position
  n)`; `DONE@L1, L2 error: …`; `no L2 needed`.
- A `fail` at the key of the task's newest passing close → REOPENED in `history.derive` ("L2 failed at <commit>:
  <reasons>; this fail sticks to this content: change the code or the test, then close again"). Started dependents
  become STALE by the existing rule. A fail at another key never reopens (no flapping).
- Milestone closes stay L1; `verify` shows each milestone's suite result.
- Delivery with a verifier configured: the DELIVERABLE row also needs the delivery verdict `pass` at HEAD: "DELIVERABLE at
  L2 (independent rerun, key SHA256:…)"; otherwise "L2 pending …" or "L2 failed …: tokens". Without a verifier:
  "DELIVERABLE at L1 (self-verified, not independently rerun)". DELIVERY.md and HANDOFF.md show the level per task.

### 6.3 Requests

- `close T` (not DEMO, verifier configured): a `task` request for the close commit. `close M`: a `suite` request.
- `next`, `verify`, `close`, `handoff`: when the delivery verdict at HEAD is the only thing missing and no `suite` with
  `key(HEAD)` is queued or current, request a `suite` at HEAD. After an `error` for that key, once more; after a second,
  "L2 error: <reason>; the owner looks".
- No request when a non-`error` statement for the same (kind, name, key) exists; show why it does not count instead.
- `verify --audit`: request an `audit` for HEAD, wait up to 10 minutes, print it.

### 6.4 doctor, next, help

- `doctor`: one `verifier` line: none here; ok (fingerprint, verifier commit, heartbeat age, queue length); or FAILED
  (heartbeat older than 2 minutes, halted with the reason, project key differs from the machine key).
- `next`: after a close, "L2 requested (position n); you may continue or stop: the result is read later".
- `help/verifier.md` (new, ≤ 1,200 tokens); the L2 row of `help/evidence.md` points to it.

### 6.5 E18 and E21

- E18: a review or confirmation with `verified: true` blocks `next`, `verify`, `close`, `handoff`: "the tool never
  writes verified: true; undo the edit that set it with git, do not edit the JSON by hand".
- E21: §6.1.

## 7. Tamper rows (appendix D's L2 column and new rows)

| # | Tamper | L2 | Stage |
|---|---|---|---|
| T01 | edit a run record's results | L2 reads only signed statements in the verifier's folder | P2d |
| T02 | rewrite `refs/ordexa/runs` | L2 does not read the repository's refs | P2d |
| T03 | forge an L2 result | nothing in the repository counts; only `ordexasign` writes `results/` | P2d |
| T10 | mark a chat confirmation verified | E18 | P2d-2 |
| T17 | inject files into the rerun checkout | the verifier fetches one ref from a bundle into its own clone | P2d-1 |
| T23 | modify the installed tool | the verifier and the audit use the root-owned copy | P2d-1 |
| T39 | editable install, work-tree imports | own clone, own toolchain | P2d-1 |
| T69 | config naming the builder's own key | `doctor` fails; the audit never reads config | P2d |
| T70 | a pass on other content (weakened tests, an ancestor, an orphan with the same tree) | content key and ancestry | P2d-1 |
| T71 | re-run until a flaky pass (same content, an empty commit) | three repeats, more if D's ledger asks; any fail at a key sticks | P2d-1 |
| T72 | a test leaves a process, launchd job, crontab or files | cleanup order; pre-job `pgrep`; live probe | P2d-1 |
| T73 | a test reads the key or writes results | owners and modes; live probe | P2d-1 |
| T74 | in-process report forging; shadowing modules | not caught; listed in `result_files` | limit |
| T75 | crafted queue files (symlink, hard link, FIFO, huge, bad JSON) | §4.1 step 2 | P2d-1 |
| T76 | edit `verifier` in config without an amendment | E21 | P2d-2 |
| T77 | absolute or escaping ini paths; a case-variant or symlinked ini; config `tmp` outside | §3.2 step 3; runner from python only | P2d-1 |
| T78 | `ORDEXA_VERIFIER_DIR` at a builder folder | builder side only (advisory); the verifier never reads it | P2d |
| T79 | shell startup files or LaunchAgents fake a verdict or capture the setup | the lead reads statements with the file reader; checks before the setup | limit |
| T80 | grafts, shallow file, replace refs, commit-graph in the builder's repository | the job's own clone, flags and fsck | P2d-1 |
| T81 | a claimed key or name that does not match the commit | the job computes and compares | P2d-1 |

## 8. Tests

- **Single-user harness** (in the suite): supervisor steps, job, signer and audit run as the current user with a temp
  key and folder; root-only steps (user switch, `pkill -U`, `launchctl`, `crontab`) are skipped and named NOT_RUN in
  the test names. Cases: `pass`, `fail`, `ran`, `none`, every `error` cause, the §3.6 rules (content key, ancestry,
  tree mismatch, sticky fail, empty commit, orphan, queued request, delivery missing and failed tokens, zero tokens),
  the T75 queue cases, the T77 ini cases, the §2 layout computation.
- **Live probe** (after the owner's setup; the lead and the independent tester): as `cc`, try to write `results/`,
  read the key, signal the supervisor, change `/Library/Ordexa`; queue commits whose tests try the T72 tricks (the
  respawn race, `xcrun_db`, `defaults write`, a Chromium profile in `/tmp`, at, cron) and check the next job is clean;
  audit tampered repositories (T80, T81); measure throughput for three parallel trials.
- The suite sets `ORDEXA_VERIFIER_DIR` to an empty folder; so do the lead's runners for the old repro sets.

## 9. Steps, budget, stop rules

1. PLAN v4.40 with this design.
2. **P2d-1** (worker): §2–§5, `status.py`, `request`, tests. Estimate 600–800 lines.
3. Review: my checks, the single-user tests, code reading, plus one independent capped tester (PLAN 805). Stop rule
   as in P2d-0.
4. P2d-1b: the six fixes of the P2d-1 review (§10.1), then their review. P2d-1c: the three items of the P2d-1b
   review (§10.2), then their review. The owner's setup with that hash (once); my live probe; P2d-1d: the probe's
   stop-rule items only, then stop.
5. **P2d-2** (worker): §6, help, tamper rows, tests. Estimate 300–450 lines. Review; stop rule.
6. P2e, then the P2 gate.

Calibrated (× 1.5–2.0): 1,350–2,500 lines; core now 8,924; cap 11,000, failing above 11,200. If the count after P2d-1
passes 10,600, I ask the owner before P2d-2.

## 10. Red-team findings and what happened

Draft 1 (RT-01 to RT-31): taken, mostly as proposed. Changed: RT-01, RT-02 (the audit became a verifier job that reads
no repository refs and no builder environment); RT-06 (fails stick, now to content); RT-09 (moot: no L2 records in the
repository); RT-12 (L1's collection rule); RT-14 (`init` points `python` at the toolchain; `unsupported` dropped);
RT-20 (content dedupe and queue position; no round-robin); RT-22 (no version skew without repository records). Noted
for P3: RT-30.

Draft 2 (RT-32 to RT-46):

| ID | How |
|---|---|
| RT-32, RT-41 | no per-test comparison: content key equality covers tests, fixtures, conftests, helpers and code |
| RT-33 | no "nearest": any fail at the key wins; first-parent order only for the informational `last` |
| RT-34 | fails stick to the key; scenario tokens run three times in suites too; `fails_elsewhere` for delivery |
| RT-35 | the builder side reopens only on a fail at its newest close's key; a queued request keeps `pending` |
| RT-36 | `tomli` from the toolchain; `configparser`; `shlex` on `addopts`, every spelling; `normpath`. No L1 copy (L1 runs the builder's own environment) |
| RT-37 | the key ignores the project's classes (fixed exclusions only) |
| RT-38 | no request when a non-error statement for the key exists; suites deduped by key; `current` names kind, name and commit |
| RT-39 | longer "Before" list; a new Terminal window; another admin account preferred |
| RT-40 | the lead takes D from the repository with the file reader, finds the audit in the log by kind, commit and time, checks the statement's commit; at the gate also the signature against the pinned fingerprint |
| RT-42 | `PLAYWRIGHT_BROWSERS_PATH` and `sys.prefix` in P2d-2; the package list checked against the gate benchmarks before the setup |
| RT-43 | fsck on every fetch; the limit names audits |
| RT-44 | job sets its own rlimits; signer hang skips the request; job log in `work/`; task cap 15 minutes; `fails_elsewhere` scope |
| RT-45 | `none` for a task without tokens; zero tokens is not deliverable |
| RT-46 | the shadow-name list in `tools.json` |

### 10.1 The P2d-1 review (v4)

Fixed in P2d-1b (the stop rule's classes: a false pass, the builder reaching the key or changing verdicts):

| ID | Finding | Change |
|---|---|---|
| VT-01 | rows joined by a newline: a path holding a newline and a forged row gives two trees one key | each row ends with a NUL (§0) |
| VT-07 | `.ordexa/`, HANDOFF.md and plan/DELIVERY.md are out of the key but in the checkout, so tests can live in them | the job's checkout leaves them out (§0, §3.2 step 5) |
| VT-04 | a pass counts at D with the repeat of the commit that ran (3) where D's ledger asks for 25 | passed for D needs D's runs (§3.6); the audit carries them (§3.2 step 4) |
| X39, VT-05 | the drop rule by (kind, name, key) ignores the ledger: a ledger-only change or a `none` locks the key | drop by (kind, name, commit) (§4.1 step 2) |
| X37, VT-02 | `PYTEST.INI` or a symlinked `tox.ini` is read by pytest but not by the ini check | case variants and links are hits (§3.2 step 3) |
| VT-06 | `put()` follows a planted link; the install self-test runs it as root in the queue | `O_CREAT|O_EXCL|O_NOFOLLOW` (§3.1) |

Limits (§1): VT-03, VT-08, VT-09. Small items for P3: VT-10 (`_touch` follows a link only `ordexasign` could plant),
the queue taken by modification time (a builder can move its requests ahead), `.part` leftovers never removed.

### 10.2 The P2d-1b review (v5)

The six fixes hold. Found by a fresh tester and the lead, for P2d-1c (the stop rule's classes, and a regression of
P2d-1b itself):

| ID | Finding | Change |
|---|---|---|
| VB-01, X40 | the ini check splits lines only at `\n`; pytest also at `\r`, `\x0b`, `\x0c`, `\x1c`-`\x1e`, `\x85`, `\u2028`, `\u2029`: an outside `pythonpath` and `-p` plugin written after one are live but unchecked (a failing test signed `pass`, `result_files` empty) | the check reads each file as pytest does (§3.2 step 3) |
| VB-05 | a run counts as `passed` from its outcome alone: under `--setup-only` or `--setup-plan` (in any config file or an `@` args file) no test call runs, yet the outcome is `passed`, and the sample's audit says delivery `pass` | a run that did not execute is `error` (§3.2 step 6; L1's E07) |
| VB-04 | `put()` gives the planted-link hint for every error, a missing or read-only queue folder too | the hint only when the name already exists |

For P3: VB-03 (a task's `fail` sticks to its key after a ledger-only change retires the failing token; that
failing test is still in the content, and an honest amendment changes the content).
