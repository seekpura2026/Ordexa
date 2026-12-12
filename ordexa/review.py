"""Reviews (D-13). P1a records the scope confirmation: ``review scope``.

A chat confirmation is recorded, never verified (``verified: false``). The review binds
to the ledger digest and to the hash of the SCOPE.md body the owner saw.
"""
from ordexa import coord, plan, verify
from ordexa.errors import OrdexaError
from ordexa.ledger import Ledger
from ordexa.project import DEFAULT_MODULE, git
from ordexa.util import paths


def record_scope(ctx, verdict, channel, quote):
    """Append a scope Review; return its ID."""
    if not quote.strip():
        raise OrdexaError("I02", "--quote", "the owner's exact words are required")
    if not paths.contained(ctx.root, plan.SCOPE).is_file():
        raise OrdexaError("S01", plan.SCOPE, "there is no scope page yet")
    _text, body = plan.render_scope(ctx)
    if plan.body_hash(paths.read_text(ctx.root, plan.SCOPE)) != body:
        raise OrdexaError("E14", plan.SCOPE, "the scope page is out of date; the owner must see the current one")
    codes = verify.INTEGRITY + (("E05", "E06") if verdict == "confirmed" else ())
    found = verify.run(ctx.ledger, ctx.sources, codes)
    if found:
        raise OrdexaError(found[0].code, found[0].location, found[0].message, findings=found)
    flipped = coord.overturned(ctx.ledger)
    covers = [a["id"] for a in ctx.ledger.of("assumption") if a["id"] not in flipped] if verdict == "confirmed" else []
    review = {"id": ctx.ledger.next_id("review", set()), "scope": "scope", "verdict": verdict, "channel": channel,
              "verified": False, "quote": quote, "covers": covers,
              "bound": {"ledger": "sha256:" + ctx.ledger.digest(), "scope": body,
                        "commit": git(ctx.root, "rev-parse", "HEAD")},
              "_module": (ctx.config.get("modules") or [DEFAULT_MODULE])[0], "_entity": "review", "_loc": "new"}
    Ledger(ctx.ledger.entries + [review]).save(ctx.root)
    return review["id"]
