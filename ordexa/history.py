"""What the run records say about one task (§5.5.2, §5.5.3, D-11).

Progress is the phase of the last ok record whose commit is on HEAD's history (replace refs ignored), or whose tree
equals the tree of a commit on it (D-09: amend of the message, a rebase without content changes); records off that
history are ignored for progress and intervals and are a review trigger, which a marker record keeps even if the
commit is grafted back later. Counterexample commits are exempt. Review triggers, the open rejection and the
counting approval are computed here once, for ``next``, the review package, ``review`` and ``close`` alike.
"""
import ast
import collections
import json
import shlex

from ordexa import evidence
from ordexa.classes import TEST_SIDE, Classifier
from ordexa.ledger import work_of

STATE_OF = {"begin": "ACTIVE", "red": "RED_OK", "green": "GREEN_OK", "refactor": "REFACTOR_OK",
            "l1": "L1_OK", "close": "DONE"}
COUNTING = ("fresh-session", "owner")  # reviews that count for D-11 (owner: quote required, D-07)
IN_PROGRESS = ("ACTIVE", "RED_OK", "GREEN_OK", "REFACTOR_OK", "L1_OK")
RANK = {"env": ("fake", "sandbox", "live"), "layer": ("unit", "integration", "e2e")}


class History:
    """One task's run records: on HEAD's history, off it, and the markers that remember off-history runs."""

    def __init__(self, ctx, task_id, records, head):
        self.ctx, self.task_id = ctx, task_id
        self.markers = [r for r in records if r["phase"] == "marker"]
        self.records = [r for r in records if r["phase"] != "marker"]
        self.exempt = exempt = evidence.pinned(ctx.root, task_id) if head else set()
        cache, trees = {}, []

        def on(record):
            commit = record.get("commit")
            if commit not in cache:
                cache[commit] = bool(commit and head and evidence.is_ancestor(ctx.root, commit, head))
                if not cache[commit] and head and record.get("tree"):
                    trees[:] = trees or [evidence.trees_on(ctx.root, head)]
                    cache[commit] = record["tree"] in trees[0]
            return cache[commit]
        self.on = [r for r in self.records if on(r)]
        self.off = [r for r in self.records if not on(r) and r.get("commit") not in exempt]
        self.state = "TODO"
        for record in self.on:
            if record.get("ok"):
                self.state = STATE_OF[record["phase"]]

    def last(self, *phases, ok=None):
        """The last record on history with one of the phases (any phase when none given), optionally only ok ones."""
        for record in reversed(self.on):
            if (not phases or record["phase"] in phases) and (ok is None or record.get("ok") == ok):
                return record
        return None

    @property
    def begin(self):
        return self.last("begin", ok=True)

    def classifier(self):
        """File classes recorded at begin (D-05)."""
        return Classifier(self.ctx, (self.begin or {}).get("classes"))

    def green_attempted(self):
        """True after a written GREEN whose interval held src changes, on history or not (§5.5.3 RED 6, 8)."""
        return any(r["phase"] == "green" and r.get("src_changed") for r in self.records)

    def off_seen(self):
        """Off-history runs now, or remembered by a marker."""
        seqs = {r["seq"] for r in self.off} | {s for m in self.markers for s in m.get("off", [])}
        return [r for r in self.records if r["seq"] in seqs and r.get("commit") not in self.exempt]

    def remember_off(self):
        """Write a marker the first time off-history runs are seen, so a later graft cannot hide them (F06)."""
        known = {s for m in self.markers for s in m.get("off", [])}
        new = [r["seq"] for r in self.off if r["seq"] not in known]
        if new:
            evidence.write_run(self.ctx.root, self.task_id, {"phase": "marker", "ok": None, "off": new,
                                                             "commit": evidence.head(self.ctx.root)})

    def failed_tokens(self):
        """Tokens that failed in an L1 or close run of this task (they run 3x from then on, T51)."""
        return {t for r in self.records if r["phase"] in ("l1", "close") and not r.get("ok")
                for t, result in (r.get("results") or {}).items() if result.get("outcome") != "passed"}

    def latest_collected(self):
        """The newest record on history that carries the plugin's collected identities."""
        return next((r for r in reversed(self.on) if r.get("collected")), None)


def all_histories(ctx):
    """Map task ID -> History (empty when there is no repository)."""
    if not evidence.is_repo(ctx.root):
        return {t["id"]: History(ctx, t["id"], [], None) for t in ctx.ledger.of("task")}
    runs, head = evidence.read_runs(ctx.root), evidence.head(ctx.root)
    return {t["id"]: History(ctx, t["id"], runs.get(t["id"], []), head) for t in ctx.ledger.of("task")}


def begin_scenarios(ctx, commit, entity="scenario"):
    """Scenario (or other) entries as they were in the ledger of a commit (the baseline for downgrades)."""
    out = evidence.text(ctx.root, ["ls-tree", "-r", "--name-only", commit, ".ordexa/ledger/"]) or ""
    rows = [json.loads(line) for path in out.splitlines() if path.endswith("/{}.jsonl".format(entity)) for line in (
        evidence.text(ctx.root, ["show", "{}:{}".format(commit, path)]) or "").splitlines() if line.strip()]
    return {entry.get("id"): entry for entry in rows}


def downgrades(ctx, task, hist):
    """Env or layer downgraded, or repeat lowered, after begin (D-11 trigger 5 v4.6). The earliest begin baseline of a
    scenario ID wins (a predecessor's, N09). A scenario added after begin is compared only with the scenarios it
    replaces: the task's own or its predecessors', retired since begin, of the same work (F11, N11, V05)."""
    if not hist.begin:
        return []
    runs = evidence.read_runs(ctx.root)
    olds_held = set(begin_scenarios(ctx, hist.begin["commit"], "task").get(task["id"], {}).get("scenarios", []))
    commits = [r["commit"] for p in ctx.ledger.predecessors(task) for r in runs.get(p["id"], [])[:1]]
    olds_held |= {s for p in ctx.ledger.predecessors(task) for s in p.get("scenarios", [])}
    before, reqs, found = {}, {}, []
    for commit in commits + [hist.begin["commit"]]:
        for sid, entry in begin_scenarios(ctx, commit).items():
            before.setdefault(sid, entry)
        for rid, entry in begin_scenarios(ctx, commit, "requirement").items():
            reqs.setdefault(rid, work_of(entry))
    for sid in task.get("scenarios", []):
        new = ctx.ledger.get("scenario", sid) or {}
        olds = [before[sid]] if sid in before else [o for o in before.values() if o.get("id") in olds_held and not (
            ctx.ledger.get("scenario", o.get("id"))) and ctx.ledger.same_work(new.get("requirement"), {o.get(
                "requirement"): reqs.get(o.get("requirement")) or work_of({})})]
        for old in olds:
            source = "" if old.get("id") == sid else " (from {})".format(old.get("id"))
            for field, order in RANK.items():
                if old.get(field) in order and new.get(field) in order and \
                        order.index(new[field]) < order.index(old[field]):
                    found.append("{} {} {} -> {}{}".format(sid, field, old[field], new[field], source))
            if (new.get("repeat") or 1) < (old.get("repeat") or 1):
                found.append("{} repeat {} -> {}{}".format(sid, old.get("repeat"), new.get("repeat"), source))
    return sorted(set(found))


def task_reviews(ctx, ident):
    """Task reviews for one task, oldest first."""
    return [r for r in ctx.ledger.of("review") if r.get("scope") == "task" and r.get("task") == ident]


def rejection_reviews(ctx, ident):
    """Task reviews of a task and of the withdrawn tasks it took over (D-11), oldest first; and their non-self
    rejections."""
    owners = {ident} | {p["id"] for p in ctx.ledger.predecessors(ctx.ledger.get("task", ident) or {"id": ident})}
    reviews = [r for r in ctx.ledger.of("review") if r.get("scope") == "task" and r.get("task") in owners]
    return reviews, [r for r in reviews if r.get("verdict") == "reject" and r.get("by") != "self"]


def open_rejection(ctx, ident):
    """The last non-self rejection, the task's own or an inherited one, unless a later fresh-session approval
    answers it (one rule for coach and approval, F15)."""
    reviews, rejections = rejection_reviews(ctx, ident)
    answered = rejections and any(r.get("verdict") == "approve" and r.get("by") in COUNTING and r.get(
        "answers") == rejections[-1]["id"] for r in reviews[reviews.index(rejections[-1]) + 1:])
    return None if not rejections or answered else rejections[-1]


def observations(hist):
    """Mandatory observations recorded on runs: {key: text}."""
    return {k: v for record in hist.on for k, v in (record.get("observations") or {}).items()}


def last_close(hists):
    """The newest passing close of any task (the baseline of identities, shared files and hooks)."""
    closes = [r for h in hists.values() for r in h.on if r["phase"] == "close" and r.get("ok")]
    return max(closes, key=lambda r: r.get("time", 0)) if closes else None


NOT_SHARED = ("requirements", ".gitignore")


IMPLICIT = {"setup_module", "teardown_module", "setup_function", "teardown_function", "setup_class", "teardown_class",
            "setup_method", "teardown_method", "setup", "teardown", "setUp", "tearDown", "setUpClass", "tearDownClass",
            "setUpModule", "tearDownModule", "load_tests"}  # code pytest or unittest runs by itself (D-05 v4.6)
MAIN = ast.dump(ast.parse('__name__ == "__main__"', mode="eval").body)
IMPLICIT_VARS = {"pytestmark", "pytest_plugins", "collect_ignore", "collect_ignore_glob"}


def _autouse(node):
    return any(k.arg == "autouse" and getattr(k.value, "value", True) is not False for k in ast.walk(node)
               if isinstance(k, ast.keyword))


def fixtures(text):
    """Fixture names a test-side file defines (decorator form; ``name=`` wins), for overrides (D-05 v4.6)."""
    try:
        tree = ast.parse(text or "")
    except (SyntaxError, ValueError):
        return set()
    found = set()
    for node in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        for d in node.decorator_list:
            if getattr(getattr(d, "func", d), "attr", getattr(getattr(d, "func", d), "id", None)) == "fixture":
                found |= {k.value.value for k in getattr(d, "keywords", []) if k.arg == "name" and isinstance(
                    k.value, ast.Constant)} or {node.name}
    return found


def _names(node):
    """The names an assignment binds when its targets are names or tuples of names (O4), else None."""
    targets = [e for t in (node.targets if isinstance(node, ast.Assign) else [])  # never Delete (P2)
               for e in (t.elts if isinstance(t, (ast.Tuple, ast.List)) else [t])]
    return [t.id for t in targets] if targets and all(isinstance(t, ast.Name) for t in targets) else None


def _binds(nodes):
    """The names a try / if block binds when it binds names only (N10), else None."""
    found = []
    for node in nodes:
        inner = [n for f in ("body", "orelse", "finalbody") for n in getattr(node, f, [])] + [
            n for h in getattr(node, "handlers", []) for n in h.body]
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            found.append(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)) and all(a.name != "*" for a in node.names):
            found += [a.asname or a.name.split(".")[0] for a in node.names]
        elif isinstance(node, (ast.If, ast.Try)) and _binds(inner) is not None:
            found += _binds(inner)
        elif _names(node) is not None:
            found += _names(node)
        elif not isinstance(node, ast.Pass):
            return None
    return found


def _parts(text, path):
    """What a shared file holds, for 'deleted or changed?' (D-11 trigger 10, 改测, D-05 v4.5): for Python, each name
    bound at the top level or in a class body, by def, class, import, a plain, tuple or annotated assignment, or a
    try / if block that binds names only (the last one wins; docstrings stripped), every other statement as ast.dump
    without positions (star imports, autouse fixtures and ``global`` names in functions too), and where each name is
    used; for other files, the stripped non-empty lines."""
    if not path.endswith(".py"):
        return {}, collections.Counter(line.strip() for line in text.splitlines() if line.strip()), {}
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return {}, collections.Counter(text.splitlines()), {}
    named, rest, uses = {}, collections.Counter(), {}

    def used(node, where):
        for name in (n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)):
            uses.setdefault(name, set()).add(where)

    def visit(nodes, prefix):
        for node in nodes:
            if isinstance(node, ast.ClassDef):
                named[prefix + node.name] = ast.dump(ast.Tuple(elts=node.bases + node.decorator_list, ctx=ast.Load()))
                visit(node.body, prefix + node.name + ".")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                used(node, prefix + node.name)
                if ast.get_docstring(node) is not None:
                    node.body = node.body[1:] or [ast.Pass()]
                named[prefix + node.name] = ast.dump(node)
                rest.update("global " + n for g in ast.walk(node) if isinstance(g, (ast.Global, ast.Nonlocal))
                            for n in g.names)
                rest.update("autouse " + prefix + node.name for d in node.decorator_list if _autouse(d))
                rest.update(["runs " + prefix + node.name] * (node.name in IMPLICIT or node.name.startswith(
                    "pytest_")))
            elif isinstance(node, (ast.Import, ast.ImportFrom)) and all(a.name != "*" for a in node.names):
                for alias in node.names:  # ``import a.b`` binds a, like ``import a``
                    what = alias.name if alias.asname else alias.name.split(".")[0]
                    named[prefix + (alias.asname or what)] = "import {}:{}:{}".format(
                        getattr(node, "module", ""), getattr(node, "level", 0), what)
            elif isinstance(node, ast.If) and not prefix and ast.dump(node.test) == MAIN:
                continue  # pytest never runs ``if __name__ == "__main__":`` (P4)
            elif isinstance(node, (ast.If, ast.Try)) and _binds([node]):
                used(node, "")
                named.update({prefix + n: ast.dump(node) for n in _binds([node])})
            elif _names(node) is not None and not (set(_names(node)) & IMPLICIT_VARS or _autouse(node.value)):
                used(node.value, "")
                named.update({prefix + n: ast.dump(node.value) for n in _names(node)})
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
                used(node.value, "")
                named[prefix + node.target.id] = ast.dump(node.value)
            elif not (isinstance(node, ast.Expr) and isinstance(getattr(node.value, "value", None), str)):
                used(node, "")
                rest[prefix + ast.dump(node)] += 1
    visit(tree.body, "")
    return named, rest, uses


def weakened(old, new, path, retired=()):
    """True when ``new`` deletes, changes or rebinds something ``old`` had, or adds a statement that binds no new
    name (pure additions are new defs, classes, imports and assignments of new names). With ``retired`` test names
    (qualified, e.g. TestA.test_x), removing those tests, and imports no longer used and used only by them, is no
    change (S2-U5)."""
    if new is None:
        return True
    (old_named, old_rest, old_uses), (new_named, new_rest, new_uses) = _parts(old, path), _parts(new, path)

    def exempt(key):
        return key in retired or (bool(retired) and old_named[key].startswith("import ") and key not in new_named
                                  and key not in new_uses and old_uses.get(key, {""}) <= set(retired))
    new_rest = collections.Counter({k: n for k, n in new_rest.items() if not k.startswith("global ") or k in old_rest
                                    or k[7:] in old_named})  # ``global`` of a new name binds nothing old (N02)
    return any(new_named.get(k) != v for k, v in old_named.items() if not exempt(k)) or old_rest != new_rest


def lost(ctx, old, new, path, new_path=None, retired=(), fresh=False):
    """True when ``path`` existed at commit ``old`` and lost or changed code by ``new`` (additions do not count).
    With ``retired`` test names, removing those tests and imports is no loss (S2-U5). With ``fresh``, a file new
    since ``old`` is judged as if it had been empty (D-05 v4.5); new data files stay pure additions."""
    before = evidence.text(ctx.root, ["show", "{}:{}".format(old, path)])
    before = "" if before is None and fresh and path.endswith(".py") else before
    return before is not None and weakened(before, evidence.text(ctx.root, ["show", "{}:{}".format(
        new, new_path or path)]), path, set(retired))


def baseline_changes(ctx, task, hists):
    """DONE tests whose identity changed, and shared test-side files with deletions or changes, since the last
    passing close (D-11 trigger 10)."""
    base = last_close(hists)
    latest = hists[task["id"]].latest_collected()
    if not base or not latest:
        return []
    done = {t for item in ctx.ledger.of("task") if item["id"] != task["id"] and hists[item["id"]].state == "DONE"
            for t in item_tokens(ctx, item)}
    found = ["test change: DONE test {} changed since the last close".format(t) for t in sorted(done)
             if t in base.get("baseline", {}) and latest["collected"].get(t, {}).get("identity")
             != base["baseline"][t].get("identity")]
    own = {t for t in item_tokens(ctx, task)}
    owner_files = {}
    for token, info in latest["collected"].items():
        owner_files.setdefault(info["nodeid"].partition("::")[0], set()).add(token)
    classifier = hists[task["id"]].classifier()
    old, new = evidence.blobs(ctx.root, base["commit"]), evidence.blobs(ctx.root, evidence.head(ctx.root))
    for path in sorted(old):
        name = path.rpartition("/")[2]
        if old[path] == new.get(path) or not classifier.counts(path) or classifier.of(path) not in TEST_SIDE \
                or name.startswith(NOT_SHARED) or name.endswith(".lock"):
            continue
        if classifier.of(path) == "test" and owner_files.get(path, {"?"}) <= own:
            continue
        if lost(ctx, base["commit"], evidence.head(ctx.root), path):
            found.append("shared test side: {} changed or lost code since the last close".format(path))
    return found


def item_tokens(ctx, task):
    return [(ctx.ledger.get("scenario", sid) or {}).get("token") for sid in task.get("scenarios", [])
            if ctx.ledger.get("scenario", sid)]


def triggers(ctx, task, hist, hists=None):
    """Review triggers (D-11 items 1-10): sorted list of 'kind: detail'."""
    hists = hists or all_histories(ctx)
    found = []
    runs = evidence.read_runs(ctx.root) if evidence.is_repo(ctx.root) else {}
    begun = [r.get("risk") for t in ctx.ledger.predecessors(task) for r in runs.get(t["id"], [])
             if r["phase"] == "begin"]
    if "high" in [ctx.ledger.risk(task)[0], (hist.begin or {}).get("risk")] + begun:  # risk only rises after begin
        found.append("high risk: task risk is high")
    for record in hist.on:
        if record["phase"] == "red" and record.get("ok"):
            found += ["test change: " + item for item in record.get("test_change") or []]
            if record.get("against"):
                found.append("counterexample: " + ", ".join(c[:12] for c in record["against"]))
        if record["phase"] == "close" and not record.get("ok") and record.get("foreign"):
            found.append("cross-task fix: " + ", ".join(sorted(record["foreign"])))
    found += ["observation: {} ({})".format(k, v) for k, v in sorted(observations(hist).items())]
    found += ["downgrade: " + item for item in downgrades(ctx, task, hist)]
    found += ["flaky: " + item for item in flaky(hist)]
    if evidence.is_repo(ctx.root) and evidence.grafted(ctx.root):
        found.append("history grafted: .git/info/grafts or replace refs are present")
    found += ["rejection: {} by {}".format(r["id"], r.get("by")) for r in task_reviews(ctx, task["id"])
              if r.get("verdict") == "reject" and r.get("by") != "self"]
    for old in ctx.ledger.predecessors(task):
        found += ["rejection: {} by {} (on withdrawn {})".format(r["id"], r.get("by"), old["id"]) for r in
                  task_reviews(ctx, old["id"]) if r.get("verdict") == "reject" and r.get("by") != "self"]
        found += ["test change: {} (on withdrawn {})".format(item, old["id"]) for r in (evidence.read_runs(
            ctx.root).get(old["id"], []) if evidence.is_repo(ctx.root) else []) if r["phase"] == "red" and r.get(
                "ok") for item in r.get("test_change") or []]
    off = hist.off_seen()
    if off:
        found.append("off-history runs: " + ", ".join("{} {}".format(r["phase"], r["commit"][:12]) for r in off))
    found += baseline_changes(ctx, task, hists)
    return sorted(set(found))


def flaky(hist):
    """复跑先败后过 (D-05, v4.2): every run is in a clean checkout, so an L1 that failed and later passed is always a
    trigger, and so is a close that failed on this task's own tokens (failures on DONE tokens are a cross-task fix).
    An L1 that failed only on the inventory (a token without a test) is not flaky."""
    found, l1 = [], [r for r in hist.on if r["phase"] == "l1"]
    failed = [r for r in l1 if not r.get("ok") and any(v.get("outcome") != "passed" for v in r["results"].values())]
    if failed and any(r.get("ok") and r["seq"] > failed[0]["seq"] for r in l1):
        found.append("l1 failed at {}, then passed".format(failed[0]["commit"][:12]))
    own = [r for r in hist.on if r["phase"] == "close" and not r.get("ok")
           and hist.task_id in (r.get("failing") or {}).values()]
    if own:
        found.append("close failed on this task's own tests at {}".format(own[0]["commit"][:12]))
    return found


def approval(ctx, task, hist, found):
    """(counting approval or None, what is missing) for a task with triggers (D-11, E16).

    It counts when it is a fresh-session approval, at a commit equal to L1 up to files that do not count, answers
    the open rejection, disposes every mandatory observation, and saw every current trigger (F13).
    """
    if not found:
        return True, []
    l1 = hist.last("l1", ok=True)
    (everything, rejections), rejection = rejection_reviews(ctx, task["id"]), open_rejection(ctx, task["id"])
    reviews = [r for r in everything if r.get("task") == task["id"]]
    needed = sorted(observations(hist))
    classifier, missing = hist.classifier(), []
    for review in reversed(reviews):
        if review.get("verdict") != "approve" or review.get("by") not in COUNTING:
            continue
        if rejections and (everything.index(review) < everything.index(rejections[-1])
                           or review.get("answers") != rejections[-1]["id"]):
            missing.append("{} does not answer the last rejection {}".format(review["id"], rejections[-1]["id"]))
            continue
        diff = evidence.changed_files(ctx.root, review.get("commit") or "?", l1["commit"], check=False) \
            if l1 else None
        if diff is None or classifier.counted(diff):
            missing.append("{} --commit is not the L1 commit (or differs in counted files)".format(review["id"]))
            continue
        undisposed = [key for key in needed if key not in (review.get("dispose") or {})]
        if undisposed:
            missing.append("{} has no --dispose for {}".format(review["id"], ", ".join(undisposed)))
            continue
        unseen = [t for t in found if t not in (review.get("saw") or [])]
        if unseen:
            missing.append("{} came before these triggers: {}".format(review["id"], "; ".join(unseen)))
            continue
        return review, []
    if not missing or rejection:
        missing.append("an approval with --by fresh-session (or --by owner) --commit {}{}{}".format(
            l1["commit"][:12] if l1 else "<L1>", " --answers " + rejection["id"] if rejection else "",
            "".join(" --dispose " + shlex.quote(k + "=<disposition>") for k in needed)))
    return None, missing
