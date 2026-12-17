"""Reviews (D-13). P1a records the scope confirmation: ``review scope``.

A chat or document confirmation is recorded, never verified (``verified: false``). The review
binds to the ledger digest and to the hash of the SCOPE.md body the owner saw, and keeps a
snapshot of requirements and items so the next scope page can show what changed since.
"""
import json
import os
import shlex
from pathlib import Path

from ordexa import secrets
from ordexa import coord, omissions, plan, verify
from ordexa import evidence
from ordexa.errors import Finding, OrdexaError
from ordexa.ledger import ALL, Ledger, holds, one_line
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
    secrets.check("--quote", quote)  # P2c-2 §2.6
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
    codes = verify.INTEGRITY + verify.gating(ctx.config, ("E05", "E06") if verdict == "confirmed" else ())
    found = verify.run(ctx.ledger, ctx.sources, codes)
    if found:
        raise OrdexaError(found[0].code, found[0].location, found[0].message, findings=found)
    flipped = coord.overturned(ctx.ledger)
    covers = [a["id"] for a in ctx.ledger.of("assumption") if a["id"] not in flipped] if verdict == "confirmed" else []
    review = {"id": ctx.ledger.next_id("review", set()), "scope": "scope", "verdict": verdict, "channel": channel,
              "verified": False, "quote": quote, "covers": covers, "snapshot": plan.snapshot(ctx.ledger),
              "omissions": {"list": omissions.stamp(), "untreated": omissions.untreated(ctx.ledger, ctx.sources)},
              "bound": {"ledger": "sha256:" + ctx.ledger.digest(), "scope": body,
                        "commit": git(ctx.root, "rev-parse", "HEAD"), "sources": {
                            s["alias"]: s["sha256"] for s in ctx.sources}},  # what the page showed (P2b-2 §3.6)
              "_module": (ctx.config.get("modules") or [DEFAULT_MODULE])[0], "_entity": "review", "_loc": "new"}
    Ledger(ctx.ledger.entries + [review], ctx.sources).save(ctx.root)
    paths.write_text(ctx.root, plan.SCOPE, plan.render_scope(coord.Context(ctx.root))[0])
    return review["id"]


SOURCES = {"self": "self", "fresh-session": "fresh-session (self-reported)", "owner": "owner (self-reported)"}


def record_task(ctx, ident, verdict, channel, by, quote, commit, answers=None, dispose=(), quote_path=None):
    """Append a task Review (D-13): verdict, channel, source label, quote, the commit the reviewer looked at,
    the rejection it answers and the disposition of each mandatory observation; recorded, not verified."""
    from ordexa import history
    gone = ctx.ledger.get("task", ident, withdrawn=True)
    if ctx.ledger.get("task", ident) is None:
        raise OrdexaError("S01" if gone else "E01", ident, "{} is WITHDRAWN ({}); add a new task".format(
            ident, gone.get("withdrawn_reason")) if gone else "no task " + ident, hint=["ordexa next"])
    secrets.check("--quote", quote)  # P2c-2 §2.6
    if not quote.strip():
        raise OrdexaError("I02", "--quote", "the reviewer's exact words are required")
    full = git(ctx.root, "rev-parse", "--verify", "--quiet", "{}^{{commit}}".format(commit))
    if not full:
        raise OrdexaError("I02", "--commit", "{} is not a commit; give the commit the reviewer looked at".format(
            commit))
    if answers and not any(r["id"] == answers for r in history.rejection_reviews(ctx, ident)[1]):
        raise OrdexaError("I02", "--answers", "{} is not a rejection of {}".format(answers, ident))
    disposition = {}
    secrets.check("--dispose", list(dispose))  # keys and texts (P2c-2b item 2)
    for item in dispose:
        key, sep, value = item.partition("=")
        if not sep or not value.strip():
            raise OrdexaError("I02", "--dispose", "use --dispose <observation>=<disposition>")
        disposition[key] = value

    hists = history.all_histories(ctx)
    saw = history.triggers(ctx, ctx.ledger.get("task", ident), hists[ident], hists)
    package = Path(ctx.root, ".ordexa", "local", "review", ident + ".json")
    stored = json.loads(package.read_text(encoding="utf-8")) if package.is_file() else {}
    shown = stored.get("triggers") if package.is_file() else None
    undisposed = sorted(k for k in history.observations(hists[ident]) if k not in disposition)
    if verdict == "approve" and saw and (shown != saw or undisposed):
        raise OrdexaError("E16", ident, "no review package yet: run ordexa next" if shown is None else
                          "this approval would not count: no --dispose for " + ", ".join(undisposed) if shown == saw
                          else "the triggers changed since the review package was written (now: {}); run ordexa "
                          "next to write it again and have it reviewed again".format("; ".join(saw)),
                          hint=["ordexa next"] if shown != saw else [shlex.join(
                              ["ordexa", "review", "task", ident, "--verdict", verdict, "--channel", channel, "--by",
                               by, "--commit", commit] + (["--quote-file", quote_path] if quote_path else [
                                   "--quote", one_line(quote)]) + (["--answers", answers] if answers else [])
                              + [a for k, v in disposition.items() for a in ("--dispose", k + "=" + v)]
                              + [a for k in undisposed for a in ("--dispose", k + "=<disposition>")])])
    if verdict == "approve" and saw and package.is_file() and stored.get("requirements") != plan.package_digest(
            ctx, ctx.ledger.get("task", ident)):  # approvals only, as E16: a rejection is always recorded (P2a-1b)
        held = holds(ctx.ledger)
        raise OrdexaError("I02", ident, "the requirements, source text or scenarios changed since the review package "
                          "was written; {} to write it again and have it reviewed again".format(
                              "{} is on HOLD: once the HOLD is released, run ordexa next".format(
                                  ident if ident in held else "the project") if ident in held or ALL in held else
                              "run ordexa next"), hint=["ordexa next"])
    review = {"id": ctx.ledger.next_id("review", set()), "scope": "task", "task": ident, "verdict": verdict,
              "channel": channel, "by": by, "source": SOURCES[by], "verified": False, "quote": quote,
              "commit": full, "answers": answers, "dispose": disposition, "saw": saw,
              "bound": {"ledger": "sha256:" + ctx.ledger.digest(), "commit": git(ctx.root, "rev-parse", "HEAD")},
              "_module": (ctx.config.get("modules") or [DEFAULT_MODULE])[0], "_entity": "review", "_loc": "new"}
    Ledger(ctx.ledger.entries + [review], ctx.sources).save(ctx.root)
    return review["id"]


def record_milestone(ctx, name, verdict, channel, by, quote, answers=None, quote_path=None):
    """Append a milestone Review (P2c-1 §1.6): it binds the rerun in the package ``next`` wrote, stores K, and an
    approval answers the open non-self rejection. A rejection is always recorded."""
    from ordexa import history, milestone
    if name not in milestone.names(ctx.ledger):
        raise OrdexaError("E01", name, "no milestone {} with a live task".format(name), hint=["ordexa next"])
    secrets.check("--quote", quote)  # P2c-2 §2.6
    if not quote.strip():
        raise OrdexaError("I02", "--quote", "the reviewer's exact words are required")
    rejections = [r for r in milestone.reviews(ctx.ledger, name) if r.get("verdict") == "reject" and r.get(
        "by") != "self"]
    if answers and answers not in {r["id"] for r in rejections}:
        raise OrdexaError("I02", "--answers", "{} is not a rejection of {}".format(answers, name))
    hists = history.all_histories(ctx)
    now = milestone.key(ctx, name, hists)
    package = Path(ctx.root, ".ordexa", "local", "review", name + ".json")
    stored = json.loads(package.read_text(encoding="utf-8")) if package.is_file() else None
    rejection = milestone.open_rejection(ctx.ledger, name)
    if verdict == "approve":
        if stored is None:
            raise OrdexaError("E16", name, "no review package yet: run ordexa next", hint=["ordexa next"])
        newest = milestone.newest(ctx, name, ok=True) or {}
        if not milestone.same(stored.get("key"), now) or stored.get("rerun", {}).get("seq") != newest.get(
                "seq") or stored.get("rejection") != (rejection or {}).get("id"):
            raise OrdexaError("I02", name, "the package was written for another state: run ordexa next to write it "
                              "again", hint=["ordexa next"])
        last = milestone.last_rejection(ctx.ledger, name)  # every later approval answers it (P2c-1b item 3)
        if last and answers != last["id"]:
            raise OrdexaError("I02", "--answers", "{} {}: an approval answers it".format(name, (
                "has the open rejection {}" if rejection else "had the rejection {}").format(last["id"])), hint=[
                    shlex.join(["ordexa", "review", "milestone", name, "--verdict", verdict, "--channel", channel,
                                "--by", by] + (["--quote-file", quote_path] if quote_path else [
                                    "--quote", one_line(quote)]) + ["--answers", last["id"]])])
    review = {"id": ctx.ledger.next_id("review", set()), "scope": "milestone", "milestone": name,
              "verdict": verdict, "channel": channel, "by": by, "source": SOURCES[by], "verified": False,
              "quote": quote, "answers": answers, "key": now, "rejection": (stored or {}).get("rejection"),
              "rerun": (stored or {}).get("rerun"), "bound": {"ledger": "sha256:" + ctx.ledger.digest(),
                                                              "commit": git(ctx.root, "rev-parse", "HEAD")},
              "_module": (ctx.config.get("modules") or [DEFAULT_MODULE])[0], "_entity": "review", "_loc": "new"}
    Ledger(ctx.ledger.entries + [review], ctx.sources).save(ctx.root)
    return review["id"]


QUOTE_LIMIT = 16 * 1024


def quote_file(root, given, command):
    """The owner's words from ``--quote-file`` (P2a-1): a UTF-8 file under ``.ordexa/local/`` (git-ignored, never
    dirty), recorded as is after removing a leading BOM and one trailing line ending."""
    target, local = (os.path.realpath(p) for p in (os.path.join(str(root), given), os.path.join(
        str(root), ".ordexa", "local")))  # a relative path is taken from the project root (P2a-1b)
    try:
        inside = os.path.commonpath([target, local]) == local and target != local
    except ValueError:  # another drive
        inside = False
    if not inside:
        raise OrdexaError("I02", "--quote-file", "--quote-file reads only files under .ordexa/local/ (git-ignored): "
                          "a file elsewhere counts as source and blocks later runs (E12); move it to "
                          ".ordexa/local/quote.txt", hint=[command])
    try:
        if not os.path.isfile(target):
            raise OrdexaError("I02", "--quote-file", "--quote-file {} does not exist".format(given))
        size = os.path.getsize(target)
        if size > QUOTE_LIMIT:
            raise OrdexaError("I02", "--quote-file", "--quote-file is larger than 16 KB ({} bytes)".format(size))
        with open(target, "rb") as handle:
            data = handle.read(QUOTE_LIMIT + 1)
    except OSError as exc:
        raise OrdexaError("I02", "--quote-file", "--quote-file {} cannot be read: {}".format(
            given, exc.strerror or exc))
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise OrdexaError("I02", "--quote-file", "--quote-file is not UTF-8 text; save it as UTF-8")
    text = text[1:] if text.startswith("\ufeff") else text
    text = text[:-2] if text.endswith("\r\n") else text[:-1] if text.endswith("\n") else text
    if not text.strip():
        raise OrdexaError("I02", "--quote-file", "--quote-file holds only whitespace; the owner's exact words are "
                          "required")
    return text

