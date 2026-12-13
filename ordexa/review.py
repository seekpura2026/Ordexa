"""Reviews (D-13). P1a records the scope confirmation: ``review scope``.

A chat or document confirmation is recorded, never verified (``verified: false``). The review
binds to the ledger digest and to the hash of the SCOPE.md body the owner saw, and keeps a
snapshot of requirements and items so the next scope page can show what changed since.
"""
import json
import shlex
from pathlib import Path

from ordexa import coord, plan, verify
from ordexa import evidence
from ordexa.errors import Finding, OrdexaError
from ordexa.ledger import Ledger
from ordexa.project import DEFAULT_MODULE, git
from ordexa.util import paths


def uncommitted_sources(ctx):
    """Registered sources that are untracked, ignored, or differ from HEAD (E12 for review scope)."""
    if not evidence.is_repo(ctx.root):
        return [source["path"] for source in ctx.sources]
    changed = set(evidence.dirty(ctx.root))
    tracked = set((evidence.text(ctx.root, ["ls-files", "-z"]) or "").split("\0"))
    return [s["path"] for s in ctx.sources if s["path"] in changed or s["path"] not in tracked]


def record_scope(ctx, verdict, channel, quote):
    """Append a scope Review; return its ID."""
    if not quote.strip():
        raise OrdexaError("I02", "--quote", "the owner's exact words are required")
    if not paths.contained(ctx.root, plan.SCOPE).is_file():
        raise OrdexaError("S01", plan.SCOPE, "there is no scope page yet")
    _text, body = plan.render_scope(ctx)
    if plan.body_hash(paths.read_text(ctx.root, plan.SCOPE)) != body:
        raise OrdexaError("E14", plan.SCOPE, "the scope page is out of date; the owner must see the current one")
    uncommitted = uncommitted_sources(ctx)
    if uncommitted:
        raise OrdexaError("E12", uncommitted[0], "registered source is not committed", findings=[
            Finding("E12", path, "registered source is not committed (git add it, git commit, then review)")
            for path in uncommitted])
    codes = verify.INTEGRITY + (("E05", "E06") if verdict == "confirmed" else ())
    found = verify.run(ctx.ledger, ctx.sources, codes)
    if found:
        raise OrdexaError(found[0].code, found[0].location, found[0].message, findings=found)
    flipped = coord.overturned(ctx.ledger)
    covers = [a["id"] for a in ctx.ledger.of("assumption") if a["id"] not in flipped] if verdict == "confirmed" else []
    review = {"id": ctx.ledger.next_id("review", set()), "scope": "scope", "verdict": verdict, "channel": channel,
              "verified": False, "quote": quote, "covers": covers, "snapshot": plan.snapshot(ctx.ledger),
              "bound": {"ledger": "sha256:" + ctx.ledger.digest(), "scope": body,
                        "commit": git(ctx.root, "rev-parse", "HEAD")},
              "_module": (ctx.config.get("modules") or [DEFAULT_MODULE])[0], "_entity": "review", "_loc": "new"}
    Ledger(ctx.ledger.entries + [review]).save(ctx.root)
    paths.write_text(ctx.root, plan.SCOPE, plan.render_scope(coord.Context(ctx.root))[0])
    return review["id"]


SOURCES = {"self": "self", "fresh-session": "fresh-session (self-reported)", "owner": "owner (self-reported)"}


def record_task(ctx, ident, verdict, channel, by, quote, commit, answers=None, dispose=()):
    """Append a task Review (D-13): verdict, channel, source label, quote, the commit the reviewer looked at,
    the rejection it answers and the disposition of each mandatory observation; recorded, not verified."""
    gone = ctx.ledger.get("task", ident, withdrawn=True)
    if ctx.ledger.get("task", ident) is None:
        raise OrdexaError("S01" if gone else "E01", ident, "{} is WITHDRAWN ({}); add a new task".format(
            ident, gone.get("withdrawn_reason")) if gone else "no task " + ident, hint=["ordexa next"])
    if not quote.strip():
        raise OrdexaError("I02", "--quote", "the reviewer's exact words are required")
    full = git(ctx.root, "rev-parse", "--verify", "--quiet", "{}^{{commit}}".format(commit))
    if not full:
        raise OrdexaError("I02", "--commit", "{} is not a commit; give the commit the reviewer looked at".format(
            commit))
    if answers and not any(r["id"] == answers and r.get("task") == ident and r.get("verdict") == "reject"
                           for r in ctx.ledger.of("review")):
        raise OrdexaError("I02", "--answers", "{} is not a rejection of {}".format(answers, ident))
    disposition = {}
    for item in dispose:
        key, sep, value = item.partition("=")
        if not sep or not value.strip():
            raise OrdexaError("I02", "--dispose", "use --dispose <observation>=<disposition>")
        disposition[key] = value
    from ordexa import history

    hists = history.all_histories(ctx)
    saw = history.triggers(ctx, ctx.ledger.get("task", ident), hists[ident], hists)
    package = Path(ctx.root, ".ordexa", "local", "review", ident + ".json")
    shown = json.loads(package.read_text(encoding="utf-8")).get("triggers") if package.is_file() else None
    undisposed = sorted(k for k in history.observations(hists[ident]) if k not in disposition)
    if verdict == "approve" and saw and (shown != saw or undisposed):
        raise OrdexaError("E16", ident, "no review package yet: run ordexa next" if shown is None else
                          "this approval would not count: no --dispose for " + ", ".join(undisposed) if shown == saw
                          else "the triggers changed since the review package was written (now: {}); run ordexa "
                          "next to write it again and have it reviewed again".format("; ".join(saw)),
                          hint=["ordexa next"] if shown != saw else [shlex.join(
                              ["ordexa", "review", "task", ident, "--verdict", verdict, "--channel", channel, "--by",
                               by, "--commit", commit, "--quote", quote] + (["--answers", answers] if answers else [])
                              + [a for k, v in disposition.items() for a in ("--dispose", k + "=" + v)]
                              + [a for k in undisposed for a in ("--dispose", k + "=<disposition>")])])
    review = {"id": ctx.ledger.next_id("review", set()), "scope": "task", "task": ident, "verdict": verdict,
              "channel": channel, "by": by, "source": SOURCES[by], "verified": False, "quote": quote,
              "commit": full, "answers": answers, "dispose": disposition, "saw": saw,
              "bound": {"ledger": "sha256:" + ctx.ledger.digest(), "commit": git(ctx.root, "rev-parse", "HEAD")},
              "_module": (ctx.config.get("modules") or [DEFAULT_MODULE])[0], "_entity": "review", "_loc": "new"}
    Ledger(ctx.ledger.entries + [review]).save(ctx.root)
    return review["id"]
