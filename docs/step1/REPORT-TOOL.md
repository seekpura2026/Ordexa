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
