"""Amendments (D-08, PLAN v4.19 §8 P2b-1): the one way to change finished work.

An amendment batch is an ordinary batch plus one ``{"kind":"amendment","reason":"…"}`` line. ``amend propose`` merges
it on an in-memory copy with ``add``'s own code (amend mode: DONE guards record deltas), runs the rules, computes the
impact (reopen, stale, replans, candidates; each with a reason) and stores a local proposal. ``amend apply``
recomputes it on the current state, writes the ledger, rewrites the bases of the DONE tasks it touches and appends
an append-only Amendment record (``AM-``).
"""
import json

from ordexa import secrets
from ordexa import build, coord, history, verify
from ordexa.classes import in_scope
from ordexa.errors import Finding, OrdexaError
from ordexa.ledger import SPEC, Ledger, _check_value, apply_batch, one_line, public, withdraw_done, work_of
from ordexa.project import DEFAULT_MODULE, canonical, git, save_config, sha
from ordexa.util import paths

PROPOSAL = ".ordexa/local/amend/proposal.json"
FIX = "fix_amend_batch"

TOOL_FIELDS = ("basis", "basis_before", "basis_src", "basis_src_before", "defaulted")


def _refuse(findings):
    error = OrdexaError(findings[0].code, findings[0].location, findings[0].message, findings=findings)
    error.by_line, error.fix_key = True, FIX
    raise error


def _states(hists):
    return sha(canonical({t: h.state for t, h in hists.items()}))


def _line(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _switch_line(amendment, reopen):
    """The switch-back line as it can be written back: it starts with the kind (P2c-2b item 5)."""
    kept = {k: v for k, v in amendment.items() if not k.startswith("_") and k not in ("kind", "id", "reopen") and
            v not in ({}, [], None)}
    return dict({"kind": "amendment"}, **kept, reopen=reopen)


def compute(ctx, name, text):
    """Merge the batch in amend mode and return (merged ledger, amendment line, impact, deltas); refuse (I02) with
    the line to write."""
    rows = [(n, line) for n, line in enumerate(text.splitlines(), 1) if line.strip()]
    for number, line in rows:  # P2c-2 §2.6
        try:
            secrets.check("{}:{}".format(name, number), json.loads(line))  # decoded strings (P2c-2b item 2)
        except ValueError:
            secrets.check("{}:{}".format(name, number), line)
    lines, broken = [], []
    for number, line in rows:
        try:
            row = json.loads(line)
        except ValueError as exc:  # reported at its line (P2b-1b item 12)
            broken.append(Finding("I01", "{}:{}".format(name, number), "line is not valid JSON: {}".format(exc)))
            continue
        if isinstance(row, dict) and row.get("kind") == "amendment":
            lines.append((number, row))
    if broken:
        _refuse(broken)
    if len(lines) != 1:
        _refuse([Finding("I02", "{}:{}".format(name, lines[1][0]) if lines else name, "an amendment batch needs "
                         "exactly one {\"kind\":\"amendment\",\"reason\":\"<why>\"} line")])
    number, line = lines[0]
    where = "{}:{}".format(name, number)
    unknown = sorted(set(line) - set(SPEC["amendment"]) - {"kind"})
    if unknown or "reason" not in line:
        _refuse([Finding("I02", where, "the amendment line takes reason*, tasks, reopen, tests, profile, verifier "
                         "(unknown or missing: {})".format(", ".join(unknown) or "reason"))])
    try:
        amendment = {f: _check_value("amendment", f, line[f], where) for f in SPEC["amendment"] if f in line}
    except OrdexaError as error:
        _refuse(error.findings)
    hists = history.all_histories(ctx)
    done = {t for t, h in hists.items() if h.state == "DONE"}
    stripped = "\n".join("" if n == number else x for n, x in enumerate(text.splitlines(), 1))
    merged, _created, _updated, errors, failed = apply_batch(
        ctx.ledger, ctx.config, name, stripped, done, build.begun_risks(ctx), build.obligations(ctx), amending=True,
        reopen=amendment.get("reopen", []))
    found, deltas = list(errors), merged.deltas
    reopen = {t: [] for t in amendment.get("reopen", [])}
    for t, d in deltas.items():
        if d["withdrawn"]:
            found.append(Finding("I02", d["loc"], withdraw_done(t)))
        if d["behaviour"]:
            reopen.setdefault(t, []).append(", ".join(d["behaviour"]))
        if d["replan"]:
            found.append(Finding("I02", d["replan"], "put {}'s reason in the amendment line: \"tasks\":{{\"{}\":\"<the "
                                 "same words>\"}}".format(t, t)))
    for t in amendment.get("reopen", []):  # a REOPENED task may stay listed: it stays reopened (P2c-2c item 1)
        if t not in done and (hists.get(t) is None or hists[t].state != "REOPENED"):
            found.append(Finding("I02", where, "{} is not DONE: drop it from reopen and edit it in the batch".format(
                t)))
    touched = {t for t, d in deltas.items() if any(d[k] for k in ("behaviour", "description", "basis", "drift"))}
    current = [t for t, h in hists.items() if h.state in history.IN_PROGRESS]
    keys = {k: o for t in current for k, o in history.baseline_changes(ctx, ctx.ledger.get("task", t), hists, True)}
    bad = [k for k in amendment.get("tests", []) if k not in keys]
    if bad:
        found.append(Finding("I02", where, "tests takes only the keys E17 reports now ({}); not: {}".format(
            ", ".join(sorted(keys)) or "none", ", ".join(bad))))
    if not found and not (touched or reopen or amendment.get("tests") or amendment.get("profile") or
                          "verifier" in amendment):
        found.append(Finding("I02", where, "nothing here needs an amendment: remove the amendment line and run "
                             "ordexa add --from {}".format(name)))
    merged.done = done - set(reopen)
    found += [f for f in verify.run(merged, ctx.sources, verify.INTEGRITY) if not any(i in f.message for i in failed)]
    proposed = dict(ctx.config, profile=amendment.get("profile") or ctx.config.get("profile"))  # P2c-2 §2.7
    now = {(f.code, f.message) for f in verify.run(ctx.ledger, ctx.sources, verify.gating(ctx.config, (
        "E04", "E05", "E06")))}
    found += [f for f in verify.run(merged, ctx.sources, verify.gating(proposed, ("E04", "E05", "E06"))) if (
        f.code, f.message) not in now]
    back = sorted(t for t, h in hists.items() if h.state in ("DONE", "REOPENED") and (h.last(
        "close", ok=True) or {}).get("profile") == "DEMO") if amendment.get("profile") == "DELIVERY" else []
    # DONE or REOPENED now; a task begun again closes under DELIVERY next time (P2c-2c item 1, P2d-0 item 2)
    if set(back) - set(reopen):  # switching back reopens every task closed under DEMO
        found.append(Finding("I02", where, "switching back to DELIVERY reopens every task closed under DEMO: {}".format(
            json.dumps(_switch_line(amendment, sorted(set(reopen) | set(back))), ensure_ascii=False,
                       separators=(",", ":")))))
    found += build.progress_checks(ctx, merged) if not errors else []
    if found:
        _refuse(found)
    impact = _impact(ctx, hists, merged, amendment, reopen, touched, deltas, keys)
    affected = set(impact["reopen"]) | set(impact["stale"])
    for t in amendment.get("tasks", {}):  # P2b-1b item 9
        if t in impact["replans"] and t not in done:
            found.append(Finding("I02", where, "{} is not DONE: give it its own line {}".format(t, _line(
                {"id": t, "replan": amendment["tasks"][t]}))))
        elif t not in done or t not in affected:
            found.append(Finding("I02", where, "{} is {}: drop it from tasks{}".format(t, "not DONE" if t not in done
                                                                                      else "not affected", "" if t
                                                                                      not in done else
                                                                                      ", or list it in reopen")))
    if found:
        _refuse(found)
    return merged, amendment, impact, deltas


def _impact(ctx, hists, merged, amendment, reopen, touched, deltas, keys):
    """The impact (P2b-1 §3.3 step 5): reopen, stale, replans and candidates, each with a reason."""
    done = {t for t, h in hists.items() if h.state == "DONE"}
    why = lambda t, cause: "{}: {}".format(cause, amendment.get("tasks", {}).get(t, amendment["reason"]))  # noqa
    impact = {"reopen": {t: why(t, "; ".join(c) or "listed in reopen") for t, c in reopen.items()}, "stale": {},
              "replans": {}, "candidates": {}}
    for t in sorted(touched - set(reopen)):
        d = deltas[t]
        impact["stale"][t] = why(t, "; ".join(x for x in (", ".join(d["description"]), "basis: " + ", ".join(
            d["basis"]) if d["basis"] else "", "drift: " + ", ".join(d["drift"]) if d["drift"] else "") if x))
    tasks = {t["id"]: t for t in merged.of("task")}
    for t, item in tasks.items():
        if t in reopen or hists.get(t) is None or hists[t].state in ("TODO", "REOPENED"):
            continue
        up = [d for d in _upstream(tasks, t) if d in reopen]
        if up:
            impact["stale"].setdefault(t, why(t, "depends on {} (reopened)".format(", ".join(up))))
    for key, owners in keys.items():
        for owner in owners if key in amendment.get("tests", []) else []:
            impact["stale"].setdefault(owner, why(owner, "its test {} is revised".format(key)))
    lines_ = merged.replanned
    for t in [x for x in merged.of("task") if x["id"] not in done]:
        before = ctx.ledger.get("task", t["id"])
        if before and set(merged.stale(t)) - set(ctx.ledger.stale(before)) or t["id"] in lines_ and before and \
                before.get("basis") != t.get("basis"):
            impact["replans"][t["id"]] = "basis: {}{}".format(", ".join(merged.stale(t)) or "changed", (
                " (replanned in the batch)" if t["id"] in lines_ else "; add {} or it becomes BLOCKED".format(_line(
                    {"id": t["id"], "replan": "<what changed, or why nothing needs to>"}))))
    work = {r["id"]: work_of(ctx.ledger.by_id[r["id"]]) for r in merged.of("requirement") if r["id"] in
            ctx.ledger.by_id and public(r) != public(ctx.ledger.by_id[r["id"]])}  # as recorded before the change
    for t, item in tasks.items():
        if t in reopen or t in impact["stale"] or hists.get(t) is None or hists[t].state == "TODO":
            continue
        shared = [r for r in reopen if any(in_scope(p, tasks[r]["write_scope"]) or in_scope(q, item["write_scope"])
                                           for p in item["write_scope"] for q in tasks[r]["write_scope"])]
        same = sorted({merged.get("scenario", s)["requirement"] for s in item.get("scenarios", []) if merged.get(
            "scenario", s) and work and merged.same_work(merged.get("scenario", s)["requirement"], work)})
        if shared or same:  # P2b-1b item 10: same work restored
            impact["candidates"][t] = "; ".join(x for x in ("holds {}, the same work as a changed requirement".format(
                ", ".join(same)) if same else "", "shares write scope with {} (reopened)".format(", ".join(
                    shared)) if shared else "") if x)
    return impact


def _upstream(tasks, ident, seen=None):
    seen = seen if seen is not None else set()
    for dep in tasks.get(ident, {}).get("depends_on", []):
        if dep not in seen:
            seen.add(dep)
            _upstream(tasks, dep, seen)
    return seen


def report(ident, impact):
    """The impact as printed lines."""
    out = []
    for part, label in (("reopen", "reopens"), ("stale", "marks STALE"), ("replans", "replans"),
                        ("candidates", "candidates (check them)")):
        out += [one_line("{} {} {}: {}".format(ident, label, t, w)) for t, w in sorted(impact[part].items())]
    return out or ["{} reopens nothing and marks nothing STALE".format(ident)]


def _read(ctx, source):
    rel = paths.display(ctx.root, source)
    if not paths.contained(ctx.root, rel).is_file():
        raise OrdexaError("I03", rel, "no such batch file; write it first, then run ordexa amend propose --from "
                          "{}".format(rel))
    try:
        return rel, paths.read_text(ctx.root, rel)
    except UnicodeDecodeError:
        raise OrdexaError("I03", rel, "the batch file is not UTF-8 text; save it as UTF-8, then propose again")


def propose(ctx, source):
    """``amend propose --from <batch>``: verify on a copy, report the impact, store the proposal."""
    name, text = _read(ctx, source)
    _merged, amendment, impact, _deltas = compute(ctx, name, text)
    ident = ctx.ledger.next_id("amendment", set())
    paths.write_text(ctx.root, PROPOSAL, json.dumps({
        "batch": name, "text": text, "id": ident, "ledger": ctx.ledger.digest(), "sources": source_hashes(ctx),
        "states": _states(history.all_histories(ctx)), "impact": impact}, ensure_ascii=False) + "\n")
    return ident, report(ident, impact)


def source_hashes(ctx):
    """Each registered alias's sha256 (P2b-2 §3.8)."""
    return {s["alias"]: s["sha256"] for s in ctx.sources}


def proposal(ctx):
    """The stored proposal while it is current (P2b-1 §2.3), else None."""
    target = paths.contained(ctx.root, PROPOSAL)
    if not target.is_file():
        return None
    try:  # a damaged proposal is no proposal (P2b-1b item 11)
        stored = json.loads(paths.read_text(ctx.root, PROPOSAL))
        assert isinstance(stored, dict) and all(isinstance(stored.get(k), str) for k in (
            "batch", "text", "id", "ledger", "states")) and isinstance(stored.get("impact"), dict)
        batch = paths.contained(ctx.root, stored["batch"])
    except (ValueError, AssertionError, UnicodeDecodeError, OrdexaError):
        return {"damaged": True, "current": False, "id": "the proposal", "batch": coord.BATCH}
    current = batch.is_file() and paths.read_text(ctx.root, stored["batch"]) == stored["text"] and \
        stored["ledger"] == ctx.ledger.digest() and stored["states"] == _states(history.all_histories(ctx))
    moved = stored.get("sources") != source_hashes(ctx)  # a proposal without hashes predates P2b-2: it lapses
    return dict(stored, current=current and not moved, moved=moved)


def apply(ctx):
    """``amend apply``: recompute the current proposal and write it."""
    stored = proposal(ctx)
    if stored is None:
        raise OrdexaError("I02", PROPOSAL, "there is no proposal: propose the amendment first",
                          hint=["ordexa amend propose --from " + coord.BATCH])
    if stored.get("damaged"):
        raise OrdexaError("I02", PROPOSAL, "the stored proposal is damaged: propose the amendment again",
                          hint=["ordexa amend propose --from " + coord.BATCH])
    if stored.get("moved"):
        raise OrdexaError("I02", stored["id"], "the sources changed since {} was proposed: propose it again".format(
            stored["id"]), hint=["ordexa amend propose --from " + stored["batch"]])
    if not stored["current"]:
        raise OrdexaError("I02", stored["id"], "the ledger, the build state or the batch file changed since {} was "
                          "proposed: propose it again".format(stored["id"]),
                          hint=["ordexa amend propose --from " + stored["batch"]])
    merged, amendment, impact, deltas = compute(ctx, stored["batch"], stored["text"])
    if impact != stored["impact"]:
        raise OrdexaError("I02", stored["id"], "the impact changed since {} was proposed: propose it again".format(
            stored["id"]), hint=["ordexa amend propose --from " + stored["batch"]])
    ident = stored["id"]
    for t in sorted(t for t, d in deltas.items() if t in amendment.get("reopen", []) or any(
            d[k] for k in ("behaviour", "description", "basis", "drift"))):  # only what this batch changes (P2b-1b)
        task = merged.get("task", t)
        if task:  # its card shows the note and the basis diff (P2b-1 §3.4)
            task["basis_before"], task["basis"] = task.get("basis"), merged.basis(task)
            task["basis_src_before"], task["basis_src"] = task.get("basis_src") or {}, merged.basis_src(task)
            task["replan"] = "{}: {}".format(ident, amendment.get("tasks", {}).get(t, amendment["reason"]))
    types = [k for k, on in (("behaviour", any(d["behaviour"] for d in deltas.values())), (
        "description", any(d["description"] for d in deltas.values())), ("basis", any(
            d["basis"] or d["drift"] for d in deltas.values())), ("reopen", amendment.get("reopen")), (
        "tests", amendment.get("tests")), ("profile", amendment.get("profile")), (
        "verifier", "verifier" in amendment)) if on]
    old = ctx.ledger.by_id
    changed = {}
    for entry in merged.entries:
        before = old.get(entry.get("id"))
        if before is None:
            changed[entry["id"]] = {"new": True}
            continue
        diff = {k: [before.get(k), entry.get(k)] for k in sorted(set(before) | set(entry)) if not k.startswith(
            "_") and k not in TOOL_FIELDS and before.get(k) != entry.get(k)}
        if diff:
            changed[entry["id"]] = diff
    has_verifier = "verifier" in amendment
    resolved_verifier = None
    if has_verifier and amendment["verifier"] is not None:
        resolved_verifier = dict(amendment["verifier"])
        old = ctx.config.get("verifier")
        if "dir" not in resolved_verifier and isinstance(old, dict) and isinstance(old.get("dir"), str):
            resolved_verifier["dir"] = old["dir"]
    record = dict(amendment, id=ident, types=types, changed=changed, impact=impact,
                  bound={"ledger": "sha256:" + ctx.ledger.digest(), "commit": git(ctx.root, "rev-parse", "HEAD"),
                         "sources": source_hashes(ctx)},
                  _module=(ctx.config.get("modules") or [DEFAULT_MODULE])[0], _entity="amendment", _loc="new")
    if has_verifier and resolved_verifier is not None:
        record["verifier"] = resolved_verifier
    record.setdefault("tasks", {})
    Ledger(merged.entries + [record], merged.sources).save(ctx.root)
    if amendment.get("profile"):
        ctx.config["profile"] = amendment["profile"]
    if has_verifier:
        if resolved_verifier is None:
            ctx.config.pop("verifier", None)
        else:
            ctx.config["verifier"] = resolved_verifier
    if amendment.get("profile") or has_verifier:
        save_config(ctx.root, ctx.config)
    paths.remove(ctx.root, PROPOSAL)
    return ident, report(ident, impact) + coord.overturn_hint(Ledger(merged.entries, merged.sources), [
        (e["id"], None) for e in merged.entries if e.get("id") not in old], build.done_tasks(ctx))

