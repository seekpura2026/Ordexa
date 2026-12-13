# Evidence and levels

| level | meaning | shown as |
|---|---|---|
| L0 | the tool ran the tests in your working copy (`run red/green/refactor`) | L0（自验证） |
| L1 | `submit` reran them in a clean extract of the commit and got the same results | L1（自验证） |
| L2 | an independent verifier the builder cannot reach reran and signed (P2) | — |

L0 and L1 are **self-verified**: the same account that builds could forge them (edit records, change
the tool). They prove reproducibility, not independence. Chat and document reviews are recorded,
not verified. DELIVERY needs L1 for DONE.

## Run records

Every `begin`, `run`, `submit` and `close` writes a JSON record as a git blob at
`refs/ordexa/runs/<task>/<seq>`: phase, argv, commit, tree, inventory, results per token, failure
classes, level, runner version; RED also records each test's AST hash and file blob. Failed runs
are recorded too. Nothing is written to the working tree. `ordexa init` adds fetch and push refspecs
for `refs/ordexa/*` to every remote, so `git push` and `git fetch` carry the evidence.

## L1 (`submit`)

1. `git archive` of the task's last GREEN/REFACTOR commit, extracted with Python's `tarfile` into a
   fresh temporary folder.
2. Every extracted file is hashed as a git blob and compared with `git ls-tree -r`; a missing, extra
   or different file is E11 (for example a `.gitattributes` export rule).
3. The task's tests are rerun there (same interpreter, plugin and repeats) and compared per token
   with the GREEN/REFACTOR run; any difference is E11.
4. The folder is removed.

L1 cannot catch a builder who rewrites `refs/ordexa/runs` or the tool itself; that needs L2 (P2).

## Temp folder and isolation

Every temp file goes to config `tmp` (`ordexa init --tmp <dir>`; relative to the project root;
default the system temp folder): the canary, run reports, and L1 extracts. `ordexa doctor` prints
it. The canary result is kept in `.ordexa/local/` (git-ignored, per machine).

Every pytest run (in place, L1, canary) passes `--rootdir` and `--confcutdir` set to the run root
and `-c` with the run root's own config file (pytest.ini, .pytest.ini, pyproject.toml with
`[tool.pytest.ini_options]`, tox.ini with `[pytest]`, setup.cfg with `[tool:pytest]`) or an empty
one in the temp folder. Config files, conftests and plugins above the run root take no part. The
child drops PYTEST_ADDOPTS, PYTEST_PLUGINS and PYTHONPATH (recorded as `dropped_env` in the run
record); set import paths with pytest's `pythonpath` ini option.
