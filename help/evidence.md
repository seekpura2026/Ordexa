# Evidence and levels

| level | meaning | shown as |
|---|---|---|
| L0 | the tool ran the tests in a clean checkout of the commit (`run red/green/refactor`) | L0（自验证） |
| L1 | `submit` reran them in another clean checkout and got the same results | L1（自验证） |
| L2 | an independent verifier the builder cannot reach reran and signed (P2) | — |

L0 and L1 are **self-verified**: the builder could forge them (edit records, change the tool). They
prove reproducibility, not independence. Reviews are recorded, not verified. DELIVERY needs L1 for DONE.

## Run records

Every `begin`, `run`, `submit` and `close` writes a JSON record as a git blob at
`refs/ordexa/runs/<task>/<seq>`: phase, argv, commit, tree, inventory, results per token, failure
classes, level, runner version, each collected test's identity, the result-changing hooks found
at run time and the environment fingerprint. Failed runs
are recorded too. `ordexa init` adds refspecs for `refs/ordexa/*` to every remote, so `git push`
and `git fetch` carry the evidence.

## HEAD, history and environment

Progress is the last passing run whose commit is on HEAD's history, or whose tree equals the tree of
a commit on it (an amend of the message, a rebase that changed no content). Other runs (a run on a
side branch, an amend that changed files) are ignored and are a review trigger, remembered by a
marker the first time `run`, `submit` or `close` sees them (`next` only reads; merging the old commit
back does not clear it; deleting the marker ref is ref tampering, T02); `--against` commits are
exempt. `.git/info/grafts` or replace refs are a trigger too ("history grafted"). Each run records an environment fingerprint (resolved
interpreter path and version, pytest version; loaded plugins are recorded, not compared); the canary is kept
per fingerprint, and submit refuses when the fingerprint differs from the run it compares against.

## L1 (`submit`)

1. HEAD must equal the last GREEN/REFACTOR commit up to files that do not count. **HEAD**'s raw blobs
   (`git ls-tree -r`, `git cat-file --batch`, with file modes) are written into a fresh temporary
   folder: `.gitattributes` eol, export rules and filters do not apply.
2. A path that cannot be written as in the tree (a submodule, a symlink leaving the repository, names
   that differ only in case on this file system) is E11 with a hint.
3. The task's tests are rerun there (same interpreter, plugin and repeats) and compared per token
   with the GREEN/REFACTOR run; any difference is E11, and so is a write-scope module imported from
   outside the checkout (for example through an editable install or an absolute pythonpath).
   A write-scope module is matched by name through the run's `sys.path` (`src/`, `lib/` or root
   layouts) and must load from its write-scope file; a test-side package of the same name is E11.
   Every run (red, green, refactor, counterexample, close) uses such a clean checkout of its commit,
   so git-ignored or uncommitted files never take part.
4. The folder is removed.

P1 limits: the checkout has no `.git` and no submodules, symlinks must stay inside the repository,
and generated files must be committed; such runs fail with a hint saying so.

L1 cannot catch a builder who rewrites `refs/ordexa/runs` or the tool itself; that needs L2 (P2).
Tests share a process with the plugin, so deliberate obfuscation (switching off its scan, fixtures
that patch only while a test runs) is beyond L0/L1: that is for reviewers and the P2 verifier.

## Temp folder and isolation

Every temp file goes to config `tmp` (`ordexa init --tmp <dir>`; relative to the project root;
default the system temp folder): the canary, run reports, and the checkouts. `ordexa doctor` prints
it. The canary result is kept in `.ordexa/local/` (git-ignored, per machine).

Every pytest run passes `--rootdir` and `--confcutdir` set to the run root and `-c` with the run
root's own pytest config file or an empty one, so nothing above the run root takes part. The
child drops PYTEST_ADDOPTS, PYTEST_PLUGINS and PYTHONPATH (recorded as `dropped_env` in the run
record); set import paths with pytest's `pythonpath` ini option.
