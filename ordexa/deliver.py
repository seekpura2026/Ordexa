"""The delivery documents (P2c-2 §2.3, §2.4): ``plan/DELIVERY.md`` (the owner's language) and ``HANDOFF.md``
(English, for the next agent). Both are tool files: ``next`` renders them and compares the text byte for byte, as
``plan --check`` does for views; ``ordexa handoff`` writes them. No wall-clock time and no test output."""
from ordexa import evidence, milestone
from ordexa.history import IN_PROGRESS
from ordexa.ledger import holds
from ordexa.classes import Classifier, in_scope
from ordexa.util import paths

DELIVERY, HANDOFF = "plan/DELIVERY.md", "HANDOFF.md"
FIRST = "New clone? Run `git fetch origin '+refs/ordexa/*:refs/ordexa/*'`, then `ordexa doctor`, then `ordexa next`."
ZH = {"title": "交付说明", "note": "由 `ordexa handoff` 生成；手改会被 `ordexa next` 发现并重写。", "status": "状态",
      "level": "最低等级 L1（自验证、未独立重跑）：没有配置 L2 验证者", "demo_level": "等级 L0（DEMO：覆盖只作观察）",
      "rerun": "全量重跑", "reviews": "里程碑评审", "s1": "1 已验证项及其等级", "s2": "2 只在 fake / sandbox 下验证的项",
      "s3": "3 未覆盖的 SHOULD / COULD", "s4": "4 未验证的非功能 / 外部 / 部署项", "s5": "5 聊天渠道的确认与决定（已记录、未验证）",
      "s6": "6 假设与排除", "s7": "7 变更", "s8": "8 不在任何已完成任务写范围里的计入代码",
      "cols": "| 需求 | 优先级 | 场景 | 令牌 | 任务 | 层 / 环境 | 等级 | 证明 | 全量重跑 |", "none": "无",
      "retired": "已退役的场景", "envs": "任务收尾和全量重跑的环境不同",
      "nfr": "工具分不出哪些需求是非功能性的：请负责人逐条看需求。", "passed": "通过", "not_run": "未在全量重跑中",
      "demo": "DEMO：不做交付声明",
      "live_last": "活环境场景最近一次通过：{} {} — `{}`（{}）",
      "live_none": "活环境场景最近一次通过：{} {} — 无（未在收尾或里程碑重跑中通过）",
      "live_close": "{} 收尾", "live_rerun": "{} 重跑"}
EN = {"title": "Delivery", "note": "Written by `ordexa handoff`; `ordexa next` finds and rewrites hand edits.",
      "status": "Status", "level": "Lowest level L1 (self-verified, not independently rerun): no L2 verifier",
      "demo_level": "Level L0 (DEMO: coverage is observed only)", "rerun": "Full rerun", "reviews": "Milestone reviews",
      "s1": "1 Verified items and their level", "s2": "2 Verified only under fake / sandbox",
      "s3": "3 SHOULD / COULD not covered", "s4": "4 Non-functional, external and deployment items not verified",
      "s5": "5 Confirmations and decisions by chat (recorded, not verified)", "s6": "6 Assumptions and exclusions",
      "s7": "7 Changes", "s8": "8 Counted code outside every DONE task's write scope",
      "cols": "| Requirement | Priority | Scenario | Token | Task | Layer / env | Level | Proof | Full rerun |",
      "none": "none", "retired": "retired scenario", "envs": "a task close ran in another environment than the rerun",
      "nfr": "The tool cannot tell non-functional requirements apart: the owner reads each requirement.",
      "passed": "passed", "not_run": "not in the full rerun", "demo": "DEMO: no delivery claim",
      "live_last": "Live scenario last passed: {} {} — `{}` ({})",
      "live_none": "Live scenario last passed: {} {} — none (not passed in a task close or milestone rerun)",
      "live_close": "{} close", "live_rerun": "{} rerun"}


def demo(ctx):
    return ctx.config.get("profile") == "DEMO"


def status(ctx, hists):
    """§1.9's status line, plus the DEMO row."""
    return milestone.delivery(ctx, hists)


def _cell(text):
    return " ".join(str(text or "-").split()).replace("|", "/")


def _passed_records(ctx, hists):
    """Task close and milestone rerun records on history: the source of each live scenario's last pass (off-history
    records are ignored like progress; a record itself need not be ok if the token passed)."""
    return [r for _ident, hist in sorted(hists.items()) for r in hist.on if r.get("phase") == "close"] + [
        r for rs in (getattr(ctx, "milestones", None) or {}).values() for r in rs
        if r.get("phase") == "milestone" and r.get("_on", True)]


def _last_passed(records, token):
    """The newest record where token passed every run (outcome passed and passed == runs), by time then seq; the
    record's own ok is not required (another token may have failed); None without one."""
    best = None
    for record in records:
        result = (record.get("results") or {}).get(token) or {}
        if result.get("outcome") != "passed" or not result.get("runs") or result.get(
                "passed") != result.get("runs"):
            continue
        key = (record.get("time") or 0, record.get("seq") or 0)
        if best is None or key >= best[0]:
            best = (key, record)
    return best[1] if best else None


def delivery(ctx, hists):
    w, ledger = ZH if ctx.config.get("lang", "zh") == "zh" else EN, ctx.ledger
    from ordexa.verifier import builder
    l2 = builder.status(ctx, hists) if builder.active(ctx) else None
    rerun, where = milestone.deliverable(ctx, hists)
    results = (rerun or {}).get("results") or {}
    env = milestone.environment((rerun or {}).get("env"))
    level_line = builder.summary_line(l2, "zh" if ctx.config.get("lang", "zh") == "zh" else "en") if l2 else (
        w["demo_level"] if demo(ctx) else w["level"])
    out = ["# " + w["title"], "", w["note"], "", "## " + w["status"], "", "- " + status(ctx, hists),
           "- " + level_line]
    if rerun:
        out.append("- {}: {} {} ({}, {} tests)".format(w["rerun"], where, rerun["commit"][:12], env, len(results)))
    out.append("- {}: {}".format(w["reviews"], "; ".join("{} {} {} ({})".format(r["id"], r["milestone"], r[
        "verdict"], r.get("by")) for r in ledger.of("review") if r.get("scope") == "milestone") or w["none"]))
    owner = {s: t for t in ledger.of("task") for s in t.get("scenarios", [])}
    rows, partial, live = [], [], []
    for req in sorted(ledger.of("requirement"), key=lambda r: ("MUST", "SHOULD", "COULD").index(r["priority"])):
        for sc in [s for s in ledger.of("scenario") if s.get("requirement") == req["id"] and s["id"] in owner]:
            task = owner[sc["id"]]
            hist = hists.get(task["id"])
            kind = milestone.proofs(hist).get(sc.get("token"), ("-",))[0] if hist else "-"
            flags = milestone.signals(hist, sc.get("token")) if hist and hist.state == "DONE" else []
            ran = (results.get(sc.get("token")) or {}).get("outcome")
            level = (hist.last("close", ok=True) or {}).get("level") or "L1" if hist and hist.state == "DONE" else \
                hist.state if hist else "-"
            if l2 and hist and hist.state == "DONE":
                level = builder.doc_level_cell(l2, task["id"], level)
            rows.append("| {} | {} | {} | {} | {} | {} / {} | {} | {} | {} |".format(
                req["id"], req["priority"], _cell(sc.get("title")), sc.get("token"), task["id"], sc.get("layer") or "-",
                sc.get("env"), level,
                _cell("; ".join([kind] + flags)), w["passed"] if ran == "passed" else w["not_run"]))
            if sc.get("env") == "live":
                live.append(sc)
            else:
                partial.append("- {} {} ({}, {})".format(sc.get("token"), _cell(sc.get("title")), sc.get("env"),
                                                          task["id"]))
    out += ["", "## " + w["s1"], "", w["cols"], "|---|---|---|---|---|---|---|---|---|"] + rows
    if live:
        records = _passed_records(ctx, hists)
        notes = []
        for sc in live:
            passed_at = _last_passed(records, sc.get("token"))
            if passed_at:
                source = w["live_close"].format(passed_at.get("task")) if passed_at.get("phase") == "close" else \
                    w["live_rerun"].format(passed_at.get("task"))
                notes.append("- " + w["live_last"].format(sc["id"], _cell(sc.get("title")),
                                                           passed_at["commit"][:12], source))
            else:
                notes.append("- " + w["live_none"].format(sc["id"], _cell(sc.get("title"))))
        out += [""] + notes
    out += ["", "## " + w["s2"], ""] + (partial or ["- " + w["none"]])
    later = ["- {} {} “{}”: {}".format(r["id"], r["priority"], _cell(r.get("statement")), _cell(r.get(
        "deferred"))) for r in ledger.of("requirement") if r.get("deferred")] + [
        "- {} ({}): {}".format(r["id"], "withdrawn", _cell(r.get("statement"))) for r in ledger.entries if r[
            "_entity"] == "requirement" and r.get("withdrawn")] + [
        "- {} ({}): {}".format(sc["id"], w["retired"], _cell(sc.get("title"))) for sc in ledger.entries if sc[
            "_entity"] == "scenario" and sc.get("withdrawn")]
    out += ["", "## " + w["s3"], ""] + (later or ["- " + w["none"]])
    external = ["- {} {}: {}".format(x["id"], x.get("status"), _cell(x.get("text"))) for x in ledger.of(
        "external") if x.get("status") != "LIVE_VERIFIED"] + ["- {} MISSING: {}".format(r["id"], _cell(r.get(
            "text"))) for r in ledger.of("reference") if r.get("status") == "MISSING"]
    envs = sorted({"- {}: {} ({}; {})".format(w["envs"], t, milestone.environment(c.get("env")), env) for t, h in
                   sorted(hists.items()) for c in [h.last("close", ok=True)] if rerun and c and milestone.environment(
                       c.get("env")) != env})
    out += ["", "## " + w["s4"], ""] + external + envs + ["- " + w["nfr"]]
    said = ["- {} {} {} ({}, {}): “{}”".format(r["id"], r.get("scope") or "task", r.get("task") or r.get(
        "milestone") or "", r.get("verdict"), r.get("channel"), _cell(r.get("quote"))) for r in ledger.of("review")] + [
        "- {} ({}, {}): {} “{}”".format(d["id"], d.get("class"), d.get("channel"), _cell(d.get("text")), _cell(d.get(
            "quote"))) for d in ledger.of("decision")]
    out += ["", "## " + w["s5"], ""] + (said or ["- " + w["none"]])
    assumed = ["- {}: {}".format(a["id"], _cell(a.get("text"))) for a in ledger.of("assumption")] + [
        "- {}: {}".format(x["id"], _cell(x.get("reason"))) for x in ledger.of("exclusion")]
    out += ["", "## " + w["s6"], ""] + (assumed or ["- " + w["none"]])
    changes = ["- {}: {}{}{}".format(a["id"], _cell(a.get("reason")), "; reopen " + ", ".join(a["reopen"]) if a.get(
        "reopen") else "", "; profile " + a["profile"] if a.get("profile") else "") for a in ledger.of("amendment")] + [
        "- {} replan: {}".format(t["id"], _cell(t["replan"])) for t in ledger.of("task") if t.get("replan")] + [
        "- E17 key {}".format(k) for k in (rerun or {}).get("e17") or []]
    out += ["", "## " + w["s7"], ""] + (changes or ["- " + w["none"]])
    out += ["", "## " + w["s8"], ""] + (["- " + p for p in outside_scopes(ctx, hists)] or ["- " + w["none"]])
    return "\n".join(out) + "\n"


def outside_scopes(ctx, hists):
    """Counted src files at HEAD in no DONE task's write scope (PLAN v4.31)."""
    if not evidence.is_repo(ctx.root):
        return []
    classifier, scopes = Classifier(ctx), [p for t in ctx.ledger.of("task") if hists.get(t["id"]) and hists[
        t["id"]].state == "DONE" for p in t["write_scope"]]
    return sorted(p for p in evidence.blobs(ctx.root, evidence.head(ctx.root)) if classifier.counts(p) and
                  classifier.of(p) == "src" and p.endswith(".py") and not in_scope(p, scopes))


def handoff(ctx, hists):
    from ordexa import coord
    from ordexa.verifier import builder
    l2 = builder.status(ctx, hists) if builder.active(ctx) else None
    tasks = ctx.ledger.of("task")
    out = [FIRST, "", "# Handoff", "", "## State", "",
           "- Profile {}, ordexa series {}, python {}".format(ctx.config.get("profile"), (ctx.config.get(
               "ordexa") or {}).get("series"), ctx.config.get("python")),
           "- Status: " + status(ctx, hists),
           "- Tasks: {} ({} DONE)".format(len(tasks), sum(1 for t in tasks if hists[t["id"]].state == "DONE"))]
    if l2:
        out += ["", "## L2", ""] + ["- " + line for line in builder.doc_lines(l2, "en")]
    out += ["", "## Tasks", "", "| Task | Outcome | State | Milestone | Risk | Own review | Write scope | Tests |",
            "|---|---|---|---|---|---|---|---|"]
    for task in tasks:
        hist = hists[task["id"]]
        close = hist.last("close", ok=True) or {}
        own = {(ctx.ledger.get("scenario", sc) or {}).get("token") for sc in task.get("scenarios", [])}
        tests = sorted({n.partition("::")[0] for t, n in (close.get("inventory") or {}).items() if t in own})
        out.append("| {} | {} | {} | {} | {} | {} | {} | {} |".format(task["id"], _cell(task["outcome"]), hist.state,
                                                                    milestone.name(task), ctx.ledger.risk(task)[0],
                                                                    close.get("review") or "-", ", ".join(
                                                                        task["write_scope"]), ", ".join(tests) or "-"))
    out += ["", "## Milestones", ""] + ["- {}: {}".format(m, milestone.state(ctx, m, hists)[0]) for m in
                                        milestone.names(ctx.ledger)]
    waits = sorted({"- {}: {}".format(i["id"], _cell(i.get("text"))) for t in tasks for i in coord.blocking_items(
        ctx.ledger, t)}) + ["- HOLD {}: {}".format(d["id"], _cell(d.get("text"))) for d in
                                           holds(ctx.ledger).values()]  # a released HOLD is not (P2c-2b item 9)
    state = coord.state(ctx)
    waits += ["- the scope page waits for the owner's confirmation (ordexa review scope)"] * (
        state == "SCOPE_PENDING")  # only while the owner owes a verdict (P2d-0 item 8)
    out += ["", "## Waiting for the owner", ""] + (waits or ["- nothing"])
    owed = ["- {} not covered by a full rerun".format(a["id"]) for a in milestone.uncovered(ctx)] + [
        "- {} has the open rejection {}".format(m, r["id"]) for m in milestone.names(ctx.ledger) for r in [
            milestone.open_rejection(ctx.ledger, m)] if r] + [
        "- {}'s last {} failed: {}".format(t["id"], hists[t["id"]].last()["phase"], ", ".join(hists[t["id"]].last().get(
            "findings") or ["S03"])) for t in tasks if hists[t["id"]].last() and not hists[t["id"]].last().get("ok")]
    out += ["", "## Owed", ""] + (owed or ["- nothing"])
    out += ["", "## Known problems", ""] + (known(ctx, hists) or ["- none"])
    statuses = coord.task_statuses(ctx.ledger, done={t for t, h in hists.items() if h.state == "DONE"})
    busy = next((t for t in tasks if hists[t["id"]].state in IN_PROGRESS), None)  # named first (P2c-2b item 9)
    ready = busy or next((t for t in tasks if hists[t["id"]].state in ("TODO", "REOPENED") and statuses[t["id"]][
        0] == "TODO"), None)
    if ready:
        card = paths.contained(ctx.root, "plan/tasks/{}.md".format(ready["id"]))
        out += ["", "## {}: {}".format("Task in progress" if busy else "First ready task", ready["id"]), "",
                "If this is out of date, `ordexa next` corrects it.", ""] + [
            "> " + line for line in (card.read_text("utf-8").splitlines() if card.is_file() else [])
            if not line.startswith("<!--")]
    return "\n".join(out) + "\n"


def known(ctx, hists):
    """Known problems (PLAN v4.31): weak proofs, listed-not-failed tests, accepted tests changed outside an
    amendment, unverified external items."""
    found = []
    for task in ctx.ledger.of("task"):
        hist = hists[task["id"]]
        proven = milestone.proofs(hist)
        found += ["- weak proof {} ({}): {}".format(t, task["id"], "; ".join([k] + milestone.signals(hist, t, proven)))
                  for t, (k, _r, _x) in sorted(proven.items()) if hist.state == "DONE" and milestone.weak_proof(
                      k, milestone.signals(hist, t, proven))]
    rerun = milestone.deliverable(ctx, hists)[0] or {}
    found += ["- listed, not counted as a failure: {} ({})".format(k, _cell(v)) for k, v in sorted((rerun.get(
        "listed") or {}).items())]
    found += ["- accepted test changed outside an amendment: E17 key " + k for k in rerun.get("e17") or []]
    found += ["- external item not verified: {} ({})".format(x["id"], x.get("status")) for x in ctx.ledger.of(
        "external") if x.get("status") != "LIVE_VERIFIED"]
    return found


FETCH = "git fetch origin '+refs/ordexa/*:refs/ordexa/*'"


def unpushed(root):
    """Remotes a `git push` would leave the run records behind on (P2c-2b item 4), with the fix."""
    return ["Remote {} lacks the refs/ordexa/* refspecs, so git push leaves the run records behind: run ordexa init "
            "(it adds them), then git push".format(r) for r in evidence.remotes(root) if evidence.refspecs_missing(
                root, r)] if evidence.is_repo(root) else []


def relay_gap(ctx):
    """The tasks a committed HANDOFF.md of this project marks DONE that have no passing close here (P2d-0 item 1).
    It is this project's by its rows: a task ID and outcome that match the ledger; its first line plays no part."""
    root = ctx.root
    if not evidence.is_repo(root):
        return []
    outcomes = {t["id"]: _cell(t["outcome"]) for t in ctx.ledger.of("task")}
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in (evidence.text(root, [
        "show", "HEAD:" + HANDOFF]) or "").splitlines() if line.startswith("| T-")]
    ours = [r for r in rows if len(r) > 2 and outcomes.get(r[0]) == r[1]]
    runs = evidence.read_runs(root) if ours else {}
    return sorted(r[0] for r in ours if r[2] == "DONE" and not any(
        x.get("phase") == "close" and x.get("ok") for x in runs.get(r[0], [])))


REWRITE = ["ordexa handoff", "git add HANDOFF.md plan/DELIVERY.md", "git commit -m handoff", "ordexa next"]


def _fetch_time(root):
    """When the last fetch wrote FETCH_HEAD, or None."""
    import os
    path = (evidence.text(root, ["rev-parse", "--git-path", "FETCH_HEAD"]) or "").strip()
    full = os.path.join(str(root), path) if path and not os.path.isabs(path) else path
    return os.path.getmtime(full) if full and os.path.isfile(full) else None


def fetch_step(ctx, gap, remember=False):
    """(do, then commands, details) for a relay gap: only what can be done (P2d-0 item 1). The fetch names a remote
    that exists; with none, or once a fetch brought nothing, HANDOFF.md is rewritten from this repository's
    records (the tasks then restart), or the original is added as a remote."""
    import json
    import shlex
    remotes = evidence.remotes(ctx.root)
    marker = ".ordexa/local/relay.json"
    seen = json.loads(paths.read_text(ctx.root, marker)) if paths.contained(ctx.root, marker).is_file() else {}
    fetched = _fetch_time(ctx.root)  # a fetch happened after the step was printed: judged from FETCH_HEAD (P2d-0b 2)
    tried = seen.get("gap") == gap and seen.get("printed") is not None and fetched is not None and fetched > seen[
        "printed"]
    if remember and not tried and seen.get("gap") != gap:
        import time
        paths.write_text(ctx.root, marker, json.dumps({"gap": gap, "printed": time.time()}) + "\n")
    named = "Tasks HANDOFF.md marks DONE without a passing close here: " + ", ".join(gap)
    keep = "To keep the work: the original pushes its runs (there: ordexa init, then git push){}.".format(
        "" if remotes else "; add it here with git remote add origin <its URL>, then fetch")
    if remotes and not tried:  # from every remote (P2d-0b item 2)
        return ("HANDOFF.md marks tasks DONE that have no run records here: fetch them.", [
            "git fetch {} '+refs/ordexa/*:refs/ordexa/*'".format(shlex.quote(r)) for r in remotes] + ["ordexa next"], [
            named, "If the fetch brings nothing: " + ", then ".join(REWRITE) + " (the tasks then restart). " + keep])
    return ("{}HANDOFF.md marks tasks DONE that have no run records here{}: rewrite HANDOFF.md from this repository's "
            "records (the tasks then restart).".format("Still no run records after the fetch step. " if tried else "",
                                                       "" if remotes else ", and no remote to fetch from"),
            REWRITE, [named, keep])


def false_claims(ctx, hists=None):
    """A document that says DELIVERABLE while the status does not (P2c-2b item 6), in any state."""
    claims = [rel for rel in (DELIVERY, HANDOFF) if paths.contained(ctx.root, rel).is_file() and any(
        "DELIVERABLE:" in line or "DELIVERABLE at L1" in line or "DELIVERABLE at L2" in line
        for line in paths.read_text(ctx.root, rel).splitlines()[:12])]
    if not claims or not evidence.is_repo(ctx.root):
        return []
    from ordexa import history
    now = milestone.delivery(ctx, hists if hists is not None else history.all_histories(ctx))
    return [] if now.startswith("DELIVERABLE") else ["{} says DELIVERABLE, but the status now is: {}; ordexa handoff "
                                                      "rewrites it".format(rel, now) for rel in claims]


def render(ctx, hists):
    from ordexa import secrets  # written redacted (P2c-2b item 2)
    return {DELIVERY: secrets.redact(delivery(ctx, hists)), HANDOFF: secrets.redact(handoff(ctx, hists))}


def stale(ctx, hists):
    """The documents whose text differs from their rendering (a hand edit, or a change since the last handoff)."""
    return [rel for rel, text in sorted(render(ctx, hists).items()) if not paths.contained(ctx.root, rel).is_file()
            or paths.read_text(ctx.root, rel) != text]


def write(ctx, hists):
    for rel, text in render(ctx, hists).items():
        paths.write_text(ctx.root, rel, text)
    return sorted(render(ctx, hists))
