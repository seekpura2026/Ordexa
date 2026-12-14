"""The omission check, first version (D-16, PLAN v4.15 §8 P2a-2): which of the 13 common questions the sources mention.

The list is data (``omissions.json``, built by ``tools/build_omissions.py``). The whole project is judged: every
current block and heading of every registered source, excluded ones included (marked). A question is mentioned or
possibly missing; the page questions apply only when a prd source names a page. The agent answers a possibly missing
question with an ``omission`` entry (``covered_by``, ``open`` or ``na``); it is history for E01 and never blocks.
"""
import difflib
import json
import re
import unicodedata

from ordexa.ledger import as_list, corrected, one_line
from ordexa.project import TOOL_ROOT

WILDCARDS = ("OM-ACT-*", "OM-DATA-*", "OM-PAGE-*")
WAYS = ("covered_by", "open", "na")
_LIST = []


def _line(value):
    """A batch line as messages print it."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def catalogue():
    """The omission list (omissions.json)."""
    if not _LIST:
        with open(str(TOOL_ROOT / "omissions.json"), encoding="utf-8") as handle:
            _LIST.append(json.load(handle))
    return _LIST[0]


def ids():
    return [item["id"] for item in catalogue()["items"]]


def stamp():
    """``v<version> <digest[:8]>``: the list data and the matching rules."""
    return "v{} {}".format(catalogue()["version"], catalogue()["digest"][:8])


# --- matching code (its digest is part of the list's "match" tag; tools/build_omissions.py) ---
def found(word, text):
    """True when the (NFKC) text mentions the word: a substring for Chinese, an ASCII word with boundaries."""
    if word.isascii():
        return re.search(r"(?<![A-Za-z0-9_]){}(?![A-Za-z0-9_])".format(re.escape(word)), text, re.I) is not None
    return word in text


def _drop(phrases, text):
    """Cut the not-counted phrases, with the same word boundary as ``found`` for ASCII ones."""
    for phrase in [unicodedata.normalize("NFKC", p) for p in phrases]:
        pattern = r"(?<![A-Za-z0-9_]){}(?![A-Za-z0-9_])" if phrase.isascii() else "{}"
        text = re.sub(pattern.format(re.escape(phrase)), " ", text, flags=re.I)
    return text


def units(ledger, sources):
    """[(rank, location, text, excluded)] for every current block and heading: requirement-cited blocks first,
    excluded ones last."""
    from ordexa import verify
    _used, excluded, _u, _s = verify.coverage(ledger, sources)
    cited = {b for r in ledger.of("requirement") for b in r.get("blocks", [])}
    heads = [(s["alias"], h) for x in ledger.of("exclusion") for s in sources for h in s["headings"] if x.get(
        "heading") == "{}#{}".format(s["alias"], h["heading"])]
    out = []
    for source in sources:
        for head in source["headings"]:  # a heading exclusion marks headings of its own source only (P2a-2b)
            out_of = any(a == source["alias"] and h["trail"] and head["trail"][:len(h["trail"])] == h["trail"]
                         for a, h in heads)
            out.append((2 if out_of else 1, source["alias"], head["line"], head["title"], out_of, source["kind"]))
        for block in source["blocks"]:
            rank = 0 if block["id"] in cited else 2 if block["id"] in excluded else 1
            out.append((rank, source["alias"], block["line"], block["text"], block["id"] in excluded, source["kind"]))
    return [(r, "{}:{}".format(a, line), unicodedata.normalize("NFKC", t), x, k)
            for r, a, line, t, x, k in sorted(out, key=lambda u: (u[0], u[1], u[2]))]


def judge(ledger, sources):
    """({item ID: [(word, location, excluded)]}, page questions apply)."""
    every = units(ledger, sources)
    pages = any(found(w, text) for _r, _l, text, _x, kind in every if kind == "prd" for w in catalogue()["page_words"])
    hits = {}
    for item in catalogue()["items"]:
        hits[item["id"]] = []
        for _rank, location, text, excluded, _kind in every:
            text = _drop(item["not_counted"], text)
            word = next((w for w in item["words"] if found(unicodedata.normalize("NFKC", w), text)), None)
            if word:
                hits[item["id"]].append((word, location, excluded))
    return hits, pages
# --- end of the matching code ---


def dispositions(ledger):
    """({check: its omission entry}, entries whose check is no longer in the list)."""
    known, mine, gone = set(ids()) | set(WILDCARDS), {}, []
    for entry in ledger.of("omission"):
        (mine if entry.get("check") in known else {}).setdefault(entry.get("check"), entry)
        gone += [] if entry.get("check") in known else [entry]
    return mine, gone


def _state(ledger, entry):
    """(way, targets shown, lapse reason or None) of one disposition."""
    from ordexa import verify
    if entry.get("na"):
        return "na", one_line(entry["na"]), None
    if entry.get("open"):
        item = ledger.get("open", entry["open"], withdrawn=True) or {}
        if item.get("withdrawn") or not item:
            return "open", entry["open"], "{} was withdrawn".format(entry["open"])
        closer = verify.closing_decisions(ledger).get(entry["open"])
        return "open", "{}：{}{}".format(entry["open"], one_line(item.get("text", ""))[:40], "（{}：{}）".format(
            closer["id"], one_line(closer["text"])[:40]) if closer else ""), None
    shown, live = [], []
    for ref in as_list(entry.get("covered_by")):
        target = ledger.by_id.get(ref) or {}
        mark = "（已撤回）" if target.get("withdrawn") else "（已暂缓）" if target.get("deferred") else ""
        live += [] if target.get("withdrawn") else [ref]
        shown.append("{}{}：{}".format(ref, mark, one_line(target.get("statement") or target.get("text") or "")[:40]))
    return "covered_by", "；".join(shown), None if live else "{} withdrawn".format(", ".join(as_list(entry.get(
        "covered_by"))))


def status(ledger, sources):
    """One row per question: {id, question, hits, applies, entry, way, shown, lapsed, untreated}."""
    hits, pages = judge(ledger, sources)
    mine, _gone = dispositions(ledger)
    rows = []
    for item in catalogue()["items"]:
        applies = pages or item["category"] != "page"
        entry = mine.get(item["id"]) or mine.get(item["id"].rsplit("-", 1)[0] + "-*")
        way, shown, lapsed = _state(ledger, entry) if entry else (None, None, None)
        missing = applies and not hits[item["id"]]
        rows.append({"id": item["id"], "question": item["question"], "hits": hits[item["id"]], "applies": applies,
                     "entry": entry, "way": way, "shown": shown, "lapsed": lapsed,
                     "untreated": applies and (bool(lapsed) or (missing and not entry))})  # n/a never (P2a-2b)
    return rows


def untreated(ledger, sources):
    return [r["id"] for r in status(ledger, sources) if r["untreated"]]


def section(ledger, sources, w):
    """The scope page section (owner's language)."""
    rows, lang = status(ledger, sources), w["om_lang"]
    out = ["## " + w["om_head"], "", w["om_intro"].format(stamp()), ""]
    if not any(r["applies"] for r in rows if r["id"].startswith("OM-PAGE-")):
        out.append("- OM-PAGE-*：" + w["om_no_pages"])
    for row in [r for r in rows if r["applies"]]:
        hits = row["hits"]
        judged = w["om_missing"] if not hits else w["om_found"] + "、".join("“{}” {}{}".format(
            word, where, w["om_excluded"] if out_of else "") for word, where, out_of in hits[:3]) + (
                w["om_more"].format(len(hits) - 3) if len(hits) > 3 else "")
        way = "；{}：{}".format(w["om_" + row["way"]], row["shown"]) if row["way"] else ""
        tail = "；{}：{}；{}".format(w["om_lapsed"], row["lapsed"], w["om_untreated"]) if row["lapsed"] else (
            "；" + w["om_untreated"] if row["untreated"] else "")
        out.append("- {} {}：{}{}{}".format(row["id"], row["question"][lang], judged, way, tail))
    gone = dispositions(ledger)[1]
    if gone:
        out += ["", w["om_gone"] + "：" + "；".join("{} ({})".format(e["id"], e.get("check")) for e in gone)]
    return out


def findings(ctx):
    """O10 lines for verify: untreated questions, then the na count, unsourced covered_by, na on a mentioned
    question, and entries whose check left the list."""
    from ordexa import coord, plan
    from ordexa.errors import Finding
    ledger = ctx.ledger
    rows = status(ledger, ctx.sources)
    confirmed = [r for r in coord.scope_reviews(ledger) if r.get("verdict") == "confirmed"]
    seen = set((confirmed[-1].get("omissions") or {}).get("untreated", [])) if confirmed else set()
    out = []
    building = bool(ledger.of("task")) and (coord.latest_scope_review(ctx, plan.render_scope(ctx)[1]) or {}).get(
        "verdict") == "confirmed"
    for row in [r for r in rows if r["untreated"]]:
        entry, other = row["entry"], "na" if row["way"] == "open" else "open"
        fix = "update it: {} or {}".format(_line({"id": entry["id"], row["way"]: None, other: (
            "<why it cannot apply>" if other == "na" else "Q-…")}), _line({
                "id": entry["id"], row["way"]: "Q-…" if row["way"] == "open" else ["R-…"]})) \
            if entry else 'add {{"kind":"omission","check":"{}","open":"Q-…"}} (or covered_by, or na; ordexa help ' \
            'omissions)'.format(row["id"])
        if building and row["id"] in seen:  # P2a-2b: a disposition now changes the confirmed page
            fix = "handle it with the next scope change: a disposition added now changes the confirmed page, and " \
                  "building stops until the owner confirms it again"
        out.append(Finding("O10", entry["_loc"] if entry else "omissions", "{} {}: {}; {}{}".format(
            row["id"], row["question"]["en"], "disposition lapsed: " + row["lapsed"] if row["lapsed"] else
            "possibly missing, no disposition", fix, " (untreated on the confirmed page)" if row["id"] in seen
            else ""), "observe"))
    na = [r["id"] for r in rows if r["way"] == "na"]
    out += [Finding("O10", "omissions", "{} question(s) answered na: {}".format(len(na), ", ".join(na)),
                    "observe")] if na else []
    void = corrected(ledger)
    owned = {r for d in ledger.of("decision") if d.get("class", "scope") == "scope" and d["id"] not in void
             for r in ledger.targets(d.get("on"))}
    for entry in ledger.of("omission"):
        for ref in as_list(entry.get("covered_by")):
            target = ledger.get("requirement|reference", ref)
            if target and not target.get("blocks") and (target.get("type") == "reference" or ref not in owned):
                out.append(Finding("O10", entry["_loc"], "{} covered_by {}: it cites no source block{}".format(
                    entry["id"], ref, "" if target.get("type") == "reference" else " and no owner decision is on it"),
                    "observe"))
    out += [Finding("O10", r["entry"]["_loc"], "{} is na, but the sources now mention {} ({}): review it".format(
        r["entry"]["id"], r["id"], ", ".join(h[1] for h in r["hits"][:3])), "observe") for r in rows
        if r["way"] == "na" and r["hits"]]  # a wildcard's na too (P2a-2b)
    out += [Finding("O10", e["_loc"], "{} names {}, which is no longer in the omission list ({})".format(
        e["id"], e.get("check"), stamp()), "observe") for e in dispositions(ledger)[1]]
    return out


def batch_errors(entries, by_id, rows):
    """I02 for omission lines of a batch (on its merged result): a known check, exactly one way, a wildcard only
    with na, one live entry per check, live targets of the right kind. Each message gives a line that works."""
    from ordexa.errors import Finding
    errors, new = [], {r["id"] for _l, r in rows if r.get("_new")}
    for location, row in [(loc, r) for loc, r in rows if r.get("kind") == "omission"]:
        entry = by_id[row["id"]]
        if entry.get("withdrawn"):
            continue
        ways, check = [f for f in WAYS if entry.get(f)], entry.get("check")
        named = [f for f in WAYS if row.get(f)]  # the ways this line writes
        close = difflib.get_close_matches(check, ids() + list(WILDCARDS), 1)
        twin = next((e for e in entries if e.get("type") == "omission" and e.get("check") == check and e["id"] !=
                     entry["id"] and not e.get("withdrawn")), None)
        bad = [ref for ref in as_list(entry.get("covered_by")) if (by_id.get(ref) or {}).get("withdrawn") or (
            by_id.get(ref) or {}).get("_entity") != "requirement" and (by_id.get(ref) or {}).get("type") != "reference"]
        bad += [entry["open"]] if entry.get("open") and ((by_id.get(entry["open"]) or {}).get("type") != "open" or
                                                        by_id[entry["open"]].get("withdrawn")) else []
        keep = (named or ways or ["open"])[0]
        if check not in ids() and check not in WILDCARDS:
            why = "check {} is not in the omission list{}; the checks: {}, or {} (na only)".format(
                check, " (did you mean {}?)".format(close[0]) if close else "", ", ".join(ids()), ", ".join(WILDCARDS))
        elif len(ways) != 1 and entry["id"] in new:  # P2a-2b: a new line keeps one way; null is for updates
            why = "this line keeps exactly one way: covered_by, open or na (it has {}), e.g. {}".format(
                ", ".join(ways) or "none", _line({"kind": "omission", "check": check, keep: row.get(
                    keep) or "Q-…"}))
        elif len(ways) != 1:  # an update: clear the old way this line does not name
            why = "{} would have {}: keep exactly one, e.g. {}".format(
                entry["id"], ", ".join(ways) or "no way", _line(dict({"id": entry["id"]}, **{
                    f: None for f in ways if f != keep}, **{keep: entry.get(keep) or "Q-…"})))
        elif check in WILDCARDS and ways != ["na"]:
            why = "{} takes only na; name one question (e.g. {}) for covered_by or open".format(check, next(
                i for i in ids() if i.startswith(check[:-1])))
        elif twin and twin["id"] in new and entry["id"] in new:
            why = "two lines of this batch write {} ({} and {}): keep one of them".format(
                check, *sorted([location, twin["_loc"]], key=lambda x: int(x.rpartition(":")[2] or 0)))
        elif twin:
            why = "{} already has {}: remove this line and change {} instead, e.g. {}".format(
                check, twin["id"], twin["id"], _line(dict({"id": twin["id"]}, **{f: None for f in WAYS if twin.get(
                    f) and f != ways[0]}, **{ways[0]: entry[ways[0]]})))
        elif bad:
            why = "{} points to {}, which is missing, withdrawn or of the wrong kind (covered_by: requirements or " \
                  "references, RF-; open: an OPEN item)".format(entry["id"], ", ".join(bad))
        else:
            continue
        errors.append(Finding("I02", location, why))
    return errors
