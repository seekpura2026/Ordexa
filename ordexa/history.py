"""What the run records say about one task (§5.5.2, §5.5.3, D-11).

Progress is the phase of the last ok record whose commit is on HEAD's history; records off that history are
ignored for progress and intervals, and are a review trigger. Intervals: E08 from the last written run, E10
from the last ok RED. Review triggers and the counting approval live here too.
"""
import json

from ordexa import evidence
from ordexa.classes import Classifier

STATE_OF = {"begin": "ACTIVE", "red": "RED_OK", "green": "GREEN_OK", "refactor": "REFACTOR_OK",
            "l1": "L1_OK", "close": "DONE"}
IN_PROGRESS = ("ACTIVE", "RED_OK", "GREEN_OK", "REFACTOR_OK", "L1_OK")
RANK = {"env": ("fake", "sandbox", "live"), "layer": ("unit", "integration", "e2e")}
MANDATORY = ("hook", "missing-test-function", "two-tokens")


class History:
    """One task's run records split into those on HEAD's history and those off it."""

    def __init__(self, ctx, task_id, records, head):
        self.ctx, self.task_id, self.records = ctx, task_id, records
        cache = {}

        def on(record):
            commit = record.get("commit")
            if commit not in cache:
                cache[commit] = bool(commit and head and evidence.is_ancestor(ctx.root, commit, head))
            return cache[commit]
        self.on = [r for r in records if on(r)]
        self.off = [r for r in records if not on(r)]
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
        begin = self.begin
        return Classifier(self.ctx, (begin or {}).get("classes"))

    def green_attempted(self):
        """True after a written GREEN whose interval held src changes (§5.5.3 RED rule 6)."""
        return any(r["phase"] == "green" and r.get("src_changed") for r in self.on)

    def flaky(self):
        """L1 or close failed, then passed with the same counted tree and environment: 复跑先败后过."""
        found = []
        for phase in ("l1", "close"):
            failed = []
            for record in (r for r in self.on if r["phase"] == phase):
                key = (record.get("counted_tree"), json.dumps(record.get("env"), sort_keys=True))
                if not record.get("ok"):
                    failed.append(key)
                elif key in failed:
                    found.append("{} at {}".format(phase, record["commit"][:12]))
        return found


def all_histories(ctx):
    """Map task ID -> History (empty when there is no repository)."""
    if not evidence.is_repo(ctx.root):
        return {t["id"]: History(ctx, t["id"], [], None) for t in ctx.ledger.of("task")}
    runs, head = evidence.read_runs(ctx.root), evidence.head(ctx.root)
    return {t["id"]: History(ctx, t["id"], runs.get(t["id"], []), head) for t in ctx.ledger.of("task")}


def begin_scenarios(ctx, commit):
    """Scenario entries as they were in the ledger of a commit (the baseline for downgrades)."""
    out = evidence.text(ctx.root, ["ls-tree", "-r", "--name-only", commit, ".ordexa/ledger/"]) or ""
    found = {}
    for path in out.splitlines():
        if path.endswith("/scenario.jsonl"):
            for line in (evidence.text(ctx.root, ["show", "{}:{}".format(commit, path)]) or "").splitlines():
                if line.strip():
                    entry = json.loads(line)
                    found[entry.get("id")] = entry
    return found


def downgrades(ctx, task, hist):
    """Env or layer downgraded, or repeat lowered, after begin (D-11 trigger 5)."""
    begin = hist.begin
    if not begin:
        return []
    before, found = begin_scenarios(ctx, begin["commit"]), []
    for sid in task.get("scenarios", []):
        old, new = before.get(sid), ctx.ledger.get("scenario", sid)
        if not old or not new:
            continue
        for field, order in RANK.items():
            if old.get(field) in order and new.get(field) in order and \
                    order.index(new[field]) < order.index(old[field]):
                found.append("{} {} {} -> {}".format(sid, field, old[field], new[field]))
        if (new.get("repeat") or 1) < (old.get("repeat") or 1):
            found.append("{} repeat {} -> {}".format(sid, old.get("repeat"), new.get("repeat")))
    return found


def task_reviews(ctx, ident):
    """Task reviews for one task, oldest first."""
    return [r for r in ctx.ledger.of("review") if r.get("scope") == "task" and r.get("task") == ident]


def observations(hist):
    """Mandatory observations recorded on RED runs: {key: text}."""
    found = {}
    for record in hist.on:
        for key, text in (record.get("observations") or {}).items():
            found[key] = text
    return found


def triggers(ctx, task, hist, extra=()):
    """Review triggers (D-11 items 1-9): list of (kind, detail)."""
    found = [(kind, detail) for kind, detail in extra]
    if task.get("risk") == "high":
        found.append(("high risk", "task risk is high"))
    for record in hist.on:
        for item in record.get("test_change") or []:
            found.append(("test change", item))
        if record["phase"] == "red" and record.get("ok") and record.get("against"):
            found.append(("counterexample", ", ".join(c[:12] for c in record["against"])))
        if record["phase"] == "close" and not record.get("ok") and record.get("foreign"):
            found.append(("cross-task fix", ", ".join(sorted(record["foreign"]))))
    for key, text in sorted(observations(hist).items()):
        found.append(("observation", "{} ({})".format(key, text)))
    found += [("downgrade", item) for item in downgrades(ctx, task, hist)]
    found += [("flaky", item) for item in hist.flaky()]
    for review in task_reviews(ctx, task["id"]):
        if review.get("verdict") == "reject" and review.get("by") != "self":
            found.append(("rejection", "{} by {}".format(review["id"], review.get("by"))))
    if hist.off:
        found.append(("off-history runs", ", ".join("{} {}".format(r["phase"], r["commit"][:12]) for r in hist.off)))
    return found


def approval(ctx, task, hist, found):
    """(counting approval or None, what is missing) for a task with triggers (D-11, E16)."""
    if not found:
        return True, []
    l1 = hist.last("l1", ok=True)
    reviews = task_reviews(ctx, task["id"])
    rejections = [r for r in reviews if r.get("verdict") == "reject" and r.get("by") != "self"]
    needed = sorted(observations(hist))
    classifier, missing = hist.classifier(), []
    for review in reversed(reviews):
        if review.get("verdict") != "approve" or review.get("by") != "fresh-session":
            continue
        if rejections and (reviews.index(review) < reviews.index(rejections[-1])
                           or review.get("answers") != rejections[-1]["id"]):
            missing.append("{} does not answer the last rejection {}".format(review["id"], rejections[-1]["id"]))
            continue
        commit = review.get("commit")
        if not l1 or not commit or (commit != l1["commit"] and classifier.counted(
                evidence.changed_files(ctx.root, commit, l1["commit"], check=False) or ["?"])):
            missing.append("{} --commit is not the L1 commit (or differs in counted files)".format(review["id"]))
            continue
        undisposed = [key for key in needed if key not in (review.get("dispose") or {})]
        if undisposed:
            missing.append("{} has no --dispose for {}".format(review["id"], ", ".join(undisposed)))
            continue
        return review, []
    if not missing:
        missing.append("an approval with --by fresh-session --commit {}".format(l1["commit"][:12] if l1 else "<L1>"))
        if rejections:
            missing[-1] += " --answers " + rejections[-1]["id"]
        if needed:
            missing[-1] += " " + " ".join("--dispose {}=<disposition>".format(key) for key in needed)
    return None, missing
