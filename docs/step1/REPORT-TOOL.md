# Step 1, part C: the Ordexa command

**Works (measured)**
- Whole walk, `init` to 全部完成 with only what `next` prints: node-next twice on this Mac (327 s, 375 s), node-fastify-next once (421 s, other work running). Real PostgreSQL, Chromium, axe, Docker rehearsal (29 steps). The first audit reports a fault on purpose, which becomes card T-03 in a new S-2, so the last rehearsal compares data across upgrade and rollback.
- Linux container, `init` to `verify`: node-next twice (104 s, 132 s).
- 50 tests, all pass, 76 s on the Mac; the 43 that need no Node also pass on Linux (19 s). Every row of section 8 is refused, then accepted after the advised fix.
- After the last walk started, one line of `pack` changed (`exist_ok=True`); the pack test was rerun, the walks were not.

**Departures from the design**
1. `tool/` is about 3,000 lines, not 2,000.
2. axe on a 404 page at the right address passes all four checks. The helper attaches a second item, `page` (address, status); the tool refuses 400 and above, and does not notice if the item is missing.
3. An interface that declares no error response gets a reminder, not a block.
4. If the earlier START has no interface that writes (S-0 never does), upgrade and rollback check start and smoke only; the report says so.
5. `{here}` means the commit of the copy a command runs in. `down` runs before the old version is set up, and `build` again before `upgrade`.
6. Disagreement: the builder writes `DISPUTE.md` beside `RESULT.json` and runs `review` again. **The guides need this name.**
7. `init` makes a git repository and `review` commits in it. Which files each `check` step needs: `check_1`…`check_8` in `tool/plan.py`. `.env`, `*.pem` and `node_modules` are never committed by the tool.
8. With several layers in one run, files are named `api.report.json.gz`, `api.output.txt`. New variables: `ORDEXA_TIMEOUT`, `ORDEXA_PORTS`, `ORDEXA_COMPOSE_NAME`.

**NOT_RUN**: rehearsal on Linux; fastify on Linux; Firefox and WebKit; the real guides, roles and templates (placeholders used); reviews by a real second session (prepared files); JUnit tools other than pytest (its `exam` was run by hand once).

**Felt wrong in use**
- `commands.json` is in the package, so one wrong test command in S-0 already needs `change`.
- Red needs a stub, so "business code moved during red" appears on almost every card and reviewers will stop reading it.
- A failed `expect` inside `beforeEach` counts as red, and Vitest's `test.fails` as a pass: the reports do not show the difference. Reviewers must look.
- Source lines cannot be checked after export, because `sources/` is not in the package.

# Round 1

Everything in FIX-C1, REVIEW-PER-UNIT, FIX-C2 and the three wordings from the joint check is done. Points above that changed since: 2 (a missing `page` is now refused), 6 (`DISPUTE.md` is in the guides), stub reminder (gone from the console), source lines (checked after export too).

Red first:
- M1–M4, S1–S3, S5–S9: tests written and run before the tool was touched; each failed for the reason in your list. S7's test was rewritten later and failed on the old tool with twice the same port.
- S4 and FIX-C2: tests written after the fix, then run against the old tool (b6a87f8), where they failed for the right reason.
- Reviews per Unit: tests written after the change. Against the old tool they fail simply because it wants a review per card, so that red proves little.

| Item | Test |
|---|---|
| M1 | `TestFiles` (renamed, shared, moved with a reason) |
| M2 | `Package.test_change_voids_verify_and_rehearse` |
| M3 | `Init.test_used_directory_is_left_alone` |
| M4 | `Checks.test_starter_travels_with_the_package`; the walk takes the skeleton from the zip |
| S1 | `Package.test_way_back_works_after_a_commit` runs the printed command |
| S2 | `Shapes` (over 1,000 changes), seven rows in `Checks.test_every_gap`; your `fuzz.py`: 1,592 changes, 0 crashes |
| S3 | `Rehearse.test_trial_after_the_first_start` |
| S4 | `AxeFlow.test_axe`, the row without `page` |
| S5, S7 | `Ports`, `TwoReviewers` |
| S6, S8 | `Red.test_staged_secret_file_is_not_committed`, `Red.test_code_touched_during_red_is_told_to_reviewer` |
| S9 | `Package.test_change_names_files_it_cannot_trace` |
| S10 | `Playwright.test_timeout_closes_the_site`: test only, never red |
| Review per Unit | `Review`, seven tests |
| FIX-C2 1–4 | `Checks.test_pack`, `test_any_file_left_as_the_template`, `test_reminders_do_not_block`, `test_show` |
| Wordings | rows in `test_every_gap`, `test_pack`, `test_reminders_do_not_block` |

Never red, kept as guards: `TestFiles.test_one_of_two_files_removed_after_red`, `Init.test_empty_repository_is_fine_and_only_own_files_are_committed`.

**Runs**
- Full test run: 74 tests, all pass, 87 s; again with `ORDEXA_PORTS=4200-4214`, the range that failed for you: all pass, 106 s. In Linux 67 unit tests pass, 24 s.
- Walks on the final tool, all three at the same time: node-next on the Mac 351 s, node-fastify-next on the Mac 366 s (both to 全部完成, with Docker rehearsals), node-next in Linux to `verify` 114 s.
- The dry-run package (12 pages, 227 behaviours) with the guides of branch `ed-step1-guides` at 1f4e598: `init`, `check`, both reviews (prepared answers), `pack`, unzip, `next`. Its health check says `x-caller: deploy`, which is refused; I changed it to `external` in my copy. `show T-05` prints 21 KB.

**Decided on the way**
1. A Unit opened again long after its review: the range starts where its card was reopened, not at the previous round's commit, because everything other Units did lies in between. Without other work in between it is the previous round's commit.
2. While a review asks for changes, code changed outside a reopened card does not start a new round. In the other states such a change makes the review out of date.
3. When a field has the wrong type, `check` reports only wrong types; the rest would mostly follow from them.
4. The printed way back also removes files added to `package/` and commits, when the change was committed.
5. Found on the way and fixed: `status` crashed while `plan.json` named a card not written yet; `${DB_PASSWORD:?}` was taken for a password; indexes and triggers now belong to their table, so changing one reopens its cards; a START or Unit number used twice is refused.
6. `tool/` is 3,264 lines (2,997 before): `show` and the table of shapes are most of the growth.

**NOT_RUN**: rehearsal and fastify on Linux, as before; Firefox and WebKit; reviews by a real second session (prepared answers); a review with both reviewers in the walk of a Unit with several cards (the toy has one card per Unit; covered by unit tests).

`neg1.py` s2 and s13 need `to_done` instead of `to_review` (renamed in `tests/support.py`); s3 runs the old way back by itself, so it still shows the message twice.

# Round 2

All four items of FIX-C3 are done. The tests for the tool (`open` as a known field, the reminder, the line in the request, the order in the audit request, "都", the starters' own names) were red first; the scripts of the starters were tried by hand and in the walk.

- Both starters share `scripts/site.mjs` between the browser tests and `open`: build, start, stop, drop the database. So the site of the browser tests now drops its database itself too.
- `loadDemoData` runs after the site answers and gets its address, so data can be made through the product's own interfaces.
- `open` starts the development database itself when `DATABASE_URL` is not set.
- Tried on both starters: Ctrl-C and SIGTERM while running and in the middle of the build, demo data that throws, a port in use. Each time nothing was left: no database, no process, port free.
- Found on the way and fixed: on Python 3.9 `"starter": "README.md"` passed `check 6`.
- Full test run: 77 pass, 119 s (other work running). Walks to 全部完成, both at the same time: node-next 399 s, node-fastify-next 436 s; each opens the site once after S-1.
- NOT_RUN: Linux (tests and walk), and `open` with real demo data and accounts: the toy has no login.
- While `open` runs, browser tests and a new build in the same copy get in its way (same port, same `.next`); it says so when it starts. The guides may want to say it too.
