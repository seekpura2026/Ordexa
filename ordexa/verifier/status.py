"""Verdict rules (design §3.6): pure functions over plain data, the same on both sides.

A statement is a dict with ``id``, ``kind``, ``name``, ``commit``, ``tree``, ``key``, ``outcome``, ``time`` and
``tokens`` ({token: {"result": "passed" | "failed" | "missing", ...}}), suites also ``others_ok``. A fact per
statement ID says, from D's history: ``ancestor`` (its commit is D or an ancestor of D), ``tree`` (that commit's
tree there) and ``position`` (its index on ``rev-list --first-parent D``, or None).
"""


def counts(statement, fact, key):
    """True when the statement is in S(D): not error or none, its commit an ancestor of D (or D), its tree that
    commit's tree, its key key(D)."""
    return statement.get("outcome") not in ("error", "none") and bool(fact) and fact.get("ancestor") is True and \
        fact.get("tree") == statement.get("tree") and statement.get("key") == key


def result(statement, token, need=0):
    """A token's result in a statement, or None when the statement does not name the token. ``passed`` needs at
    least ``need`` runs (the required runs at D), all passed; with fewer it is ``short`` (neither pass nor fail)."""
    entry = (statement.get("tokens") or {}).get(token)
    found = entry.get("result") if isinstance(entry, dict) else None
    runs = entry.get("runs") if isinstance(entry, dict) else None
    if found == "passed" and not (isinstance(runs, list) and len(runs) >= need and all(r == "passed" for r in runs)):
        return "short"
    return found


def counting(statements, facts, key):
    """S(D), in log order."""
    return [s for s in statements if counts(s, facts.get(s.get("id")), key)]


def _chain(statements, facts, key, mine, failed):
    """(last, fails elsewhere) along D's first-parent chain: the newest statement of ``mine``, any key; and how
    many of them at another key ``failed``."""
    on = [s for s in statements if mine(s) and (facts.get(s.get("id")) or {}).get("position") is not None]
    on.sort(key=lambda s: (facts[s["id"]]["position"], -int(s.get("time") or 0)))
    last = {"id": on[0]["id"], "commit": on[0]["commit"], "outcome": on[0]["outcome"]} if on else None
    return last, sum(1 for s in on if s.get("key") != key and failed(s))


def task_verdict(name, live, statements, facts, key, queued=()):
    """One task's verdict at D (``live``: {its live token at D: the runs D requires, 1 for an env=live
    scenario else max(3, repeat at D)})."""
    chosen = counting(statements, facts, key)
    own = [s for s in chosen if s["kind"] == "task" and s.get("name") == name]
    suites = [s for s in chosen if s["kind"] == "suite"]
    last, elsewhere = _chain(statements, facts, key, lambda s: s["kind"] == "task" and s.get("name") == name,
                             lambda s: s.get("outcome") == "fail")
    out = {"verdict": "none", "statements": [], "last": last, "fails_elsewhere": elsewhere}
    if not live:
        return out
    out["statements"] = [s["id"] for s in own + [s for s in suites if any(result(s, t) for t in live)]]
    if any(s["outcome"] == "fail" for s in own) or any(result(s, t) in ("failed", "missing") for s in suites
                                                       for t in live):
        out["verdict"] = "fail"
    elif all(any(result(s, t, live[t]) == "passed" for s in own + suites) for t in live):
        out["verdict"] = "pass"
    else:
        out["verdict"] = "pending"
        out["queued"] = sum(1 for q in queued if q.get("key") == key and (q.get("kind") == "suite" or (
            q.get("kind") == "task" and q.get("name") == name)))
    return out


def delivery_verdict(live, statements, facts, key, queued=()):
    """Delivery at D (``live``: {every live token at D: its required runs at D})."""
    chosen = counting(statements, facts, key)
    suites = [s for s in chosen if s["kind"] == "suite"]
    last, elsewhere = _chain(statements, facts, key, lambda s: s["kind"] == "suite",
                             lambda s: any(result(s, t) == "failed" for t in s.get("tokens") or {}))
    out = {"verdict": "fail", "statements": [s["id"] for s in chosen if any(result(s, t) for t in live)],
           "failed": sorted({t for s in chosen for t in live if result(s, t) == "failed"}),
           "missing": sorted({t for s in chosen for t in live if result(s, t) == "missing"}),
           "fails_elsewhere": elsewhere, "last": last}
    if not live:
        out["reasons"] = ["nothing to deliver: no live scenario tokens"]
        return out
    if out["failed"] or out["missing"] or any(s.get("others_ok") is False for s in suites):
        out["reasons"] = ["a suite at this content has untokenized tests failing"] if not (
            out["failed"] or out["missing"]) else []
        return out
    if any(all(result(s, t, live[t]) == "passed" for t in live) for s in suites):
        out["verdict"] = "pass"
    else:
        out.update(verdict="pending", missing=sorted(t for t in live if not any(result(s, t, live[t]) == "passed"
                                                                                  for s in suites)),
                   queued=sum(1 for q in queued if q.get("kind") == "suite" and q.get("key") == key))
    return out


def audit(statements, facts, key, live, queued=()):
    """The audit statement's ``tasks`` and ``delivery`` (§3.5); ``live``: {task: {live token: required runs}} at D."""
    every = {t: n for tokens in live.values() for t, n in tokens.items()}
    return {"tasks": {name: task_verdict(name, tokens, statements, facts, key, queued)
                      for name, tokens in sorted(live.items())},
            "delivery": delivery_verdict(every, statements, facts, key, queued)}
