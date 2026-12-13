"""The construction loop (D-05, §5.5, §5.6 L1): begin, run red|green|refactor, submit, close.

Task progress is derived from the run records in ``refs/ordexa/runs/<task>/<seq>``; no
hand-editable field changes it. One task is active at a time (single lane, D-04).
TODO -> ACTIVE -> RED_OK -> GREEN_OK -> [REFACTOR_OK] -> L1_OK -> DONE (DONE@L1, self-verified).
"""
import re
import shutil
import tempfile

from ordexa import coord, evidence, plan, runner, verify
from ordexa.errors import Finding, OrdexaError

STATE_OF = {"begin": "ACTIVE", "red": "RED_OK", "green": "GREEN_OK", "refactor": "REFACTOR_OK",
            "l1": "L1_OK", "close": "DONE"}
ALLOWED = {"red": ("ACTIVE", "RED_OK"), "green": ("RED_OK", "GREEN_OK"), "refactor": ("GREEN_OK", "REFACTOR_OK"),
           "submit": ("GREEN_OK", "REFACTOR_OK", "L1_OK"), "close": ("L1_OK",)}
IN_PROGRESS = ("ACTIVE", "RED_OK", "GREEN_OK", "REFACTOR_OK", "L1_OK")
LEVEL = {"L0": "L0（自验证）", "L1": "L1（自验证）"}
DEFAULT_CLASSES = {
    "config": ["**/conftest.py", "**/pytest.ini", "**/pyproject.toml", "**/setup.cfg", "**/tox.ini",
               "**/requirements*.txt", "**/*.lock", "**/Pipfile.lock", "**/poetry.lock"],
    "test": ["tests/**/test_*.py", "**/*_test.py"],
    "test-support": ["tests/**"],
}


def _glob(pattern):
    """Compile a ``**`` glob to a regex over forward-slash paths."""
    out = ""
    for part in re.split(r"(\*\*/|\*\*|\*|\?)", pattern):
        out += {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part, re.escape(part))
    return re.compile("^" + out + "$")


def file_class(config, path):
    """src, test, test-support, config, or ordexa (tool-owned folders, ignored by the protocol)."""
    if path.startswith((".ordexa/", "plan/")):
        return "ordexa"
    classes = config.get("classes") or DEFAULT_CLASSES
    for name in ("config", "test", "test-support"):
        if any(_glob(pattern).match(path) for pattern in classes.get(name, DEFAULT_CLASSES[name])):
            return name
    return "src"


def progress(records):
    """(state, last ok record per phase) from a task's run records."""
    state, last = "TODO", {}
    for record in records:
        if record.get("ok"):
            state = STATE_OF[record["phase"]]
            last[record["phase"]] = record
    return state, last


def states(ctx):
    """Map task ID -> (progress state, last ok record per phase, all records)."""
    runs = evidence.read_runs(ctx.root) if evidence.is_repo(ctx.root) else {}
    return {t["id"]: progress(runs.get(t["id"], [])) + (runs.get(t["id"], []),) for t in ctx.ledger.of("task")}


def _fail(findings):
    raise OrdexaError(findings[0].code, findings[0].location, findings[0].message, findings=findings)


def _expected(ctx, task):
    """Scenario token -> repeat for one task."""
    found = {}
    for sid in task.get("scenarios", []):
        scenario = ctx.ledger.get("scenario", sid)
        if scenario:
            found[scenario["token"]] = scenario.get("repeat", 1)
    return found


def missing_details(ctx, task):
    """Scenario IDs of the task that lack given/when/then."""
    return [sid for sid in task.get("scenarios", [])
            if not all((ctx.ledger.get("scenario", sid) or {}).get(k) for k in ("given", "when", "then"))]


TOOL_OWNED = (".ordexa/", "plan/")


def gate(ctx, task, whole_tree):
    """Checks shared by begin, run, submit and close: not blocked, ledger and views valid, tree clean (E12).

    ``whole_tree`` (begin, submit, close): the commit must also hold the current ledger and views.
    Otherwise (run red/green/refactor) uncommitted tool-owned files under .ordexa/ and plan/ are allowed.
    """
    if not evidence.is_repo(ctx.root):
        raise OrdexaError("S01", str(ctx.root), "building needs a git repository with at least one commit")
    broken = verify.run(ctx.ledger, ctx.sources, verify.INTEGRITY)
    if broken:
        _fail(broken)
    status, reason = coord.task_statuses(ctx.ledger)[task["id"]]
    if status != "TODO":
        raise OrdexaError("S01", task["id"], "{} is {}: {} (blocked tasks cannot begin, run or close)".format(
            task["id"], status, reason))
    found = verify.run(ctx.ledger, ctx.sources, ("E04", "E05", "E06")) + plan.check(ctx)
    if found:
        _fail(found)
    if coord.state(ctx) != "PLANNED":
        raise OrdexaError("S01", plan.SCOPE, "the project is not PLANNED; run ordexa next")
    changed = evidence.dirty(ctx.root, () if whole_tree else TOOL_OWNED)
    if changed:
        _fail([Finding("E12", path, "uncommitted change" + (" (ledger and views must be committed here)"
                                                         if path.startswith(TOOL_OWNED) else ""))
               for path in changed])


def active(ctx, table):
    """The task in progress, or raise S01."""
    tasks = [t for t in ctx.ledger.of("task") if table[t["id"]][0] in IN_PROGRESS]
    if not tasks:
        raise OrdexaError("S01", "tasks", "no task is in progress; run ordexa next")
    return tasks[0]


def canary_ok(ctx):
    """True when a passing canary is recorded on this machine for the configured interpreter."""
    recorded = evidence.read_canary(ctx.root)
    python = runner.interpreter(ctx.root, ctx.config)
    return bool(recorded and recorded.get("ok") and recorded.get("python") == python)


def ensure_canary(ctx, run):
    """Run the canary once per interpreter; refuse with D01 when the runner cannot report a failure."""
    if canary_ok(ctx):
        return
    result = run.canary()
    evidence.write_canary(ctx.root, result)
    if not result["ok"]:
        raise OrdexaError("D01", run.python, "runner canary failed: {}; run ordexa doctor".format(
            result["detail"]))


def begin(ctx, ident):
    """``begin <T>``: a ready task with scenario details, on a clean tree; records the base commit."""
    task = ctx.ledger.get("task", ident)
    if task is None:
        raise OrdexaError("E01", ident, "no task " + ident)
    table = states(ctx)
    busy = [t for t, row in table.items() if row[0] in IN_PROGRESS]
    if busy:
        raise OrdexaError("S01", busy[0], "{} is in progress; finish it first (one task at a time)".format(busy[0]))
    if table[ident][0] != "TODO":
        raise OrdexaError("S01", ident, "{} is already {}".format(ident, table[ident][0]))
    gate(ctx, task, whole_tree=True)
    waiting = [d for d in task.get("depends_on", []) if table.get(d, ("TODO",))[0] != "DONE"]
    if waiting:
        raise OrdexaError("S01", ident, "dependencies are not DONE: " + ", ".join(waiting))
    lacking = missing_details(ctx, task)
    if lacking:
        raise OrdexaError("S01", ident, "scenarios need given/when/then first: " + ", ".join(lacking))
    ensure_canary(ctx, runner.Runner(ctx.root, ctx.config))
    commit = evidence.head(ctx.root)
    return evidence.write_run(ctx.root, ident, {"phase": "begin", "ok": True, "commit": commit,
                                                "tree": evidence.tree_of(ctx.root, commit), "level": "L0"})


def _diff_rule(ctx, task, phase, base, commit):
    """E08 (RED: only test, test-support, config) or E10 (GREEN/REFACTOR: only src in write scope)."""
    found = []
    for path in evidence.changed_files(ctx.root, base, commit):
        kind = file_class(ctx.config, path)
        if kind == "ordexa":
            continue
        if phase == "red" and kind == "src":
            found.append(Finding("E08", path, "RED commit changes a src file"))
        elif phase != "red" and kind != "src":
            found.append(Finding("E10", path, "{} commit changes a {} file".format(phase.upper(), kind)))
        elif phase != "red" and not runner.in_scope(path, task["write_scope"]):
            found.append(Finding("E10", path, "{} commit writes outside the write scope".format(phase.upper())))
    return found


def run_tests(ctx, run, cwd, expected, scope):
    """Collect, check the inventory, execute with repeats. Returns (by_token, results, argvs, findings, unknown)."""
    items, _errors = runner.collect(run, cwd, scope)
    known = {sc["token"] for sc in ctx.ledger.of("scenario")}
    by_token, found, unknown = runner.inventory(items, expected, known)
    rounds, argvs = runner.execute(run, cwd, by_token, expected)
    found += runner.outcome_findings(by_token, rounds)
    return by_token, runner.summarize(by_token, rounds, scope), argvs, found, unknown


def run(ctx, phase):
    """``run red|green|refactor`` on the task in progress."""
    table = states(ctx)
    task = active(ctx, table)
    state, last, _records = table[task["id"]]
    gate(ctx, task, whole_tree=False)
    if state not in ALLOWED[phase]:
        raise OrdexaError("S01", task["id"], "{} is {}; run {} is not possible now".format(task["id"], state, phase))
    base = {"red": last.get("begin"), "green": last.get("red")}.get(phase) or last.get("refactor") or last["green"]
    commit = evidence.head(ctx.root)
    if phase == "red" and commit == base["commit"]:
        raise OrdexaError("S01", "HEAD", "commit the failing tests first (HEAD is still the base commit)")
    run = runner.Runner(ctx.root, ctx.config)
    ensure_canary(ctx, run)
    found = _diff_rule(ctx, task, phase, base["commit"], commit)
    by_token, results, argvs, more, unknown = run_tests(ctx, run, ctx.root, _expected(ctx, task),
                                                        task["write_scope"])
    found += more
    if phase == "red":
        found += weak_tests(ctx, by_token)
    for token, result in sorted(results.items()):
        if phase == "red" and result["outcome"] == "passed":
            found.append(Finding("E09", by_token[token]["nodeid"], "test passed in RED; it must fail first"))
        elif phase == "red" and result["class"] not in runner.ACCEPTED_RED:
            found.append(Finding("E09", by_token[token]["nodeid"], "RED failure class {}: {}".format(
                result["class"], result["message"])))
        elif phase != "red" and result["outcome"] != "passed":
            found.append(Finding("S03", by_token[token]["nodeid"], "{}/{} runs passed: {}".format(
                result["passed"], result["runs"], result["message"])))
    record = {"phase": phase, "ok": not found, "commit": commit, "tree": evidence.tree_of(ctx.root, commit),
              "base": base["commit"], "argv": argvs, "level": "L0", "results": results,
              "inventory": {t: item["nodeid"] for t, item in by_token.items()}, "unknown_tokens": unknown,
              "failure_class": {t: r["class"] for t, r in results.items() if r["class"]},
              "dropped_env": run.dropped, "findings": sorted({f.code for f in found})}
    if phase == "red":
        record["identities"] = identities(ctx, by_token, commit)
    evidence.write_run(ctx.root, task["id"], record)
    if found:
        _fail(found)
    return task, record


def weak_tests(ctx, by_token):
    """E09: a RED test must be able to fail on its own (assert, pytest.raises/warns, self.assert*/fail in its body)."""
    found = []
    for item in by_token.values():
        rel, _sep, name = item["nodeid"].partition("::")
        name = name.split("[")[0]
        check = next((c for qual, _m, _s, _d, c in runner.static_tests(ctx.root, rel) if qual == name), True)
        if not check:
            found.append(Finding("E09", item["nodeid"], "test body has no assert, pytest.raises/warns or "
                                                       "self.assert*; it cannot fail on its own"))
    return found


def identities(ctx, by_token, commit):
    """Per test: AST hash of the test function and the git blob of its file (kept for P2)."""
    found = {}
    for token, item in by_token.items():
        rel, _sep, name = item["nodeid"].partition("::")
        name = name.split("[")[0]
        digest = next((d for qual, _m, _s, d, _c in runner.static_tests(ctx.root, rel) if qual == name), None)
        found[token] = {"nodeid": item["nodeid"], "ast": digest,
                        "blob": evidence.text(ctx.root, ["rev-parse", "{}:{}".format(commit, rel)])}
    return found


def submit(ctx, ident):
    """``submit <T>``: L1 — rerun the task's tests in a clean extract of its final commit and compare."""
    task = ctx.ledger.get("task", ident)
    table = states(ctx)
    if task is None or table[ident][0] not in ALLOWED["submit"]:
        raise OrdexaError("S01", ident, "submit needs a task in GREEN_OK or REFACTOR_OK")
    gate(ctx, task, whole_tree=True)
    last = table[ident][1]
    final = max((last[p] for p in ("green", "refactor") if p in last), key=lambda r: r["seq"])
    run = runner.Runner(ctx.root, ctx.config)
    folder = tempfile.mkdtemp(prefix="ordexa-l1-", dir=run.tmp)
    try:
        evidence.extract(ctx.root, final["commit"], folder)
        found = [Finding("E11", path, "checkout differs from the commit's tree")
                 for path in evidence.tree_mismatches(ctx.root, final["commit"], folder)]
        results = {}
        if not found:
            _by, results, _argvs, more, _unknown = run_tests(ctx, run, folder, _expected(ctx, task),
                                                             task["write_scope"])
            found += [Finding("E11", f.location, "L1 rerun: " + f.message) for f in more]
            for token, result in sorted(final["results"].items()):
                again = results.get(token, {})
                if (again.get("outcome"), again.get("passed")) != (result["outcome"], result["passed"]):
                    found.append(Finding("E11", token, "L1 rerun gave {} ({}/{} passed), {} gave {}".format(
                        again.get("outcome"), again.get("passed"), again.get("runs"), final["phase"],
                        result["outcome"])))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    record = {"phase": "l1", "ok": not found, "commit": final["commit"], "tree": final["tree"], "level": "L1",
              "results": results, "dropped_env": run.dropped, "findings": sorted({f.code for f in found})}
    evidence.write_run(ctx.root, ident, record)
    if found:
        _fail(found)
    return record


def task_reviews(ctx, ident):
    """Task reviews for one task, oldest first."""
    return [r for r in ctx.ledger.of("review") if r.get("scope") == "task" and r.get("task") == ident]


def close(ctx, ident):
    """``close <T>``: L1 and reviews present (E16), then rerun the scenarios of all DONE tasks and this one (E23)."""
    task = ctx.ledger.get("task", ident)
    if task is None:
        raise OrdexaError("E01", ident, "no task " + ident)
    table = states(ctx)
    gate(ctx, task, whole_tree=True)
    state = table[ident][0]
    if state in ("ACTIVE", "RED_OK", "GREEN_OK", "REFACTOR_OK"):
        raise OrdexaError("E16", ident, "{} is {}; DELIVERY needs L1 (ordexa submit {}) before close".format(
            ident, state, ident))
    if state != "L1_OK":
        raise OrdexaError("S01", ident, "{} is {}; only a task at L1_OK can close".format(ident, state))
    l1_commit = table[ident][1]["l1"]["commit"]
    later = [p for p in evidence.changed_files(ctx.root, l1_commit, evidence.head(ctx.root))
             if file_class(ctx.config, p) != "ordexa"]
    if later:
        raise OrdexaError("S01", later[0], "commits after L1 change {} file(s); run, then submit again".format(
            len(later)))
    reviews = task_reviews(ctx, ident)
    if task.get("risk") == "high" and not (reviews and reviews[-1].get("verdict") == "approve"):
        raise OrdexaError("E16", ident, "high-risk task needs an approving review (ordexa review task {})".format(
            ident))
    done = [t for t in ctx.ledger.of("task") if table[t["id"]][0] == "DONE"] + [task]
    expected = {}
    for item in done:
        expected.update(_expected(ctx, item))
    scope = [path for item in done for path in item["write_scope"]]
    run = runner.Runner(ctx.root, ctx.config)
    by_token, results, argvs, found, _unknown = run_tests(ctx, run, ctx.root, expected, scope)
    found = [Finding("E23", f.location, f.message) for f in found]
    for token, result in sorted(results.items()):
        if result["outcome"] != "passed":
            found.append(Finding("E23", by_token[token]["nodeid"], "regression: {}/{} runs passed: {}".format(
                result["passed"], result["runs"], result["message"])))
    commit = evidence.head(ctx.root)
    record = {"phase": "close", "ok": not found, "commit": commit, "tree": evidence.tree_of(ctx.root, commit),
              "level": "L1", "argv": argvs, "results": results, "dropped_env": run.dropped,
              "findings": sorted({f.code for f in found})}
    evidence.write_run(ctx.root, ident, record)
    if found:
        _fail(found)
    return record


def _step(ctx, label, do, then, topic, details):
    """An action for begin/submit/close, preceded by a commit when ledger or views are uncommitted (E12)."""
    pending = [p for p in evidence.dirty(ctx.root) if p.startswith(TOOL_OWNED)]
    if pending:
        shown = ", ".join(pending[:3]) + (" …" if len(pending) > 3 else "")
        return coord.action(label, "Commit the ledger and views first (E12), then: " + then, "nothing",
                            "git add .ordexa plan, git commit, then " + then, "build",
                            details + ["Uncommitted: " + shown])
    return coord.action(label, do, "nothing", then, topic, details)


def next_action(ctx):
    """``next`` once PLANNED: the one step of the construction loop to take now."""
    act = coord.action
    table = states(ctx)
    tasks = plan.topo_order(ctx.ledger)
    statuses = coord.task_statuses(ctx.ledger)
    label = "BUILDING" if any(row[2] for row in table.values()) else "PLANNED"
    done = sum(1 for t in tasks if table[t["id"]][0] == "DONE")
    ready = [t for t in tasks if table[t["id"]][0] == "TODO" and statuses[t["id"]][0] == "TODO"
             and all(table.get(d, ("TODO",))[0] == "DONE" for d in t.get("depends_on", []))]
    counts = "{} task(s): {} DONE, {}.".format(len(tasks), done, coord.summary(ctx.ledger))
    first = "First ready task: {} (plan/tasks/{}.md)".format(ready[0]["id"], ready[0]["id"]) if ready else \
        "No task is ready: answer the OPEN items or propose assumptions (ordexa verify lists O04)."
    if not evidence.is_repo(ctx.root):
        return act(label, "Planning is complete. Building needs git: commit the project first.", "nothing",
                   "git init, then git add -A and git commit", "build", [counts, first])
    current = [t for t in tasks if table[t["id"]][0] in IN_PROGRESS]
    if current:
        return _next_in_progress(ctx, current[0], table[current[0]["id"]], label)
    if done == len(tasks):
        return act("DONE", "Everything is done: all {} tasks are DONE@{}. Nothing is left to build.".format(
            done, LEVEL["L1"]), "nothing", "nothing (ordexa verify shows the observations)", "evidence",
            ["Handoff and DELIVERY.md arrive in P2; this version stops here."])
    if not ready:
        return act(label, counts, coord.BATCH + " (answers, assumptions)", "ordexa verify (O04/O06 say why)", "open",
                   [first])
    task = ready[0]
    lacking = missing_details(ctx, task)
    if lacking:
        return act(label, "{} is next; add given/when/then to {}.".format(task["id"], ", ".join(lacking)),
                   coord.BATCH + ' with {"id":"SC-…","given":"…","when":"…","then":"…"} per scenario',
                   "ordexa add --from {}, then ordexa plan".format(coord.BATCH), "build", [counts])
    return _step(ctx, label, "Begin {}: {}".format(task["id"], task["outcome"]), "ordexa begin " + task["id"],
                 "build", [counts, "Card: plan/tasks/{}.md".format(task["id"])])


def _next_in_progress(ctx, task, row, label):
    """``next`` for the task in progress."""
    act, ident = coord.action, task["id"]
    state, _last, records = row
    details = ["Card: plan/tasks/{}.md (scenarios, write scope)".format(ident)]
    if records and not records[-1].get("ok"):
        codes = records[-1].get("findings") or ["S03"]
        details.append("Last {} failed: {} (ordexa help {})".format(records[-1]["phase"], ", ".join(codes), codes[0]))
    if state == "ACTIVE":
        tokens = ", ".join(sorted(_expected(ctx, task)))
        return act(label, "{}: write one failing test per scenario token: {}.".format(ident, tokens),
                   "tests/test_*.py, names ending __SC_0001 (or @pytest.mark.sc(\"SC-0001\")); commit tests only",
                   "ordexa run red", "tokens", details)
    if state == "RED_OK":
        return act(label, "{}: implement until the tests pass, inside the write scope only.".format(ident),
                   "src in {}; commit src only".format(", ".join(task["write_scope"])), "ordexa run green", "build",
                   details)
    if state in ("GREEN_OK", "REFACTOR_OK"):
        do = "{}: optionally refactor (commit src, ordexa run refactor); then submit for L1.".format(ident)
        return _step(ctx, label, do, "ordexa submit " + ident, "evidence", details)
    reviews = task_reviews(ctx, ident)
    if task.get("risk") == "high" and not (reviews and reviews[-1].get("verdict") == "approve"):
        return act(label, "{} is high risk: have a fresh session review it; record its exact words.".format(ident),
                   "nothing", "ordexa review task {} --verdict approve|reject --channel chat --by fresh-session "
                   "--quote \"<words>\"".format(ident), "build", details)
    return _step(ctx, label, "{} is L1_OK ({}); close it (reruns every DONE scenario).".format(ident, LEVEL["L1"]),
                 "ordexa close " + ident, "build", details)
