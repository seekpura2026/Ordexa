"""Builder side of the Linux container L2 verifier (docs/design/P2d-alt.md): read the configured verifier folder
(``config["verifier"]["dir"]``), verify its signed statements, apply the shared verdict rules (``status.py``) at
HEAD and at each DONE task's newest passing close, queue ``task`` and ``suite`` requests, and render the status
lines of doctor, next, verify, DELIVERY.md and HANDOFF.md. Advisory: the verifier's audit statement is the check
that counts."""
import base64
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import time
from pathlib import Path

from ordexa import evidence
from ordexa.ledger import l2_runs
from ordexa.verifier import heartbeat, protocol, sign as l2sign, status as l2status

SCHEMA = "ordexa/l2@1"
FINGERPRINT = re.compile(r"^SHA256:[A-Za-z0-9+/=]{8,}$")
LOG_CAP = 32 * 2 ** 20
RESULT_CAP = 16 * 2 ** 20
PASS, PENDING, ERROR, FAILED, NONE = "DONE@L2", "L2 pending", "L2 error", "L2 failed", "no L2 needed"
AUDIT_TIMEOUT, AUDIT_POLL = 600.0, 1.0


def _read(path, cap):
    """Read one regular file with one link without following links (no FIFO blocking); at most ``cap`` bytes."""
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= cap):
            raise OSError("not a regular file with one link within {} bytes".format(cap))
        data = b""
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                return data
            data += chunk
            if len(data) > cap:
                raise OSError("over {} bytes".format(cap))
    finally:
        os.close(fd)


def _regular(path):
    try:
        return stat.S_ISREG(os.lstat(str(path)).st_mode)
    except OSError:
        return False


def _dir(path):
    try:
        return stat.S_ISDIR(os.lstat(str(path)).st_mode)
    except OSError:
        return False


def _key_of(root, commit):
    try:
        return protocol.Git(hardened=False).key(root, commit)
    except Exception:
        return None


def _ssh_keygen(base):
    """The verifier's ssh-keygen (tools.json), else one on PATH, else /usr/bin/ssh-keygen."""
    try:
        tools = json.loads(_read(base / "tools.json", 65536).decode("utf-8"))
        candidate = tools.get("ssh_keygen") if isinstance(tools, dict) else None
        if isinstance(candidate, str) and candidate and os.access(candidate, os.X_OK):
            return candidate
    except (OSError, ValueError, UnicodeDecodeError):
        pass
    found = shutil.which("ssh-keygen")
    if found:
        return found
    path = "/usr/bin/ssh-keygen"
    return path if os.access(path, os.X_OK) else None


def _allowed_has_key(path, key):
    """True when ``allowed_signers`` holds a public key whose fingerprint is ``key``."""
    try:
        text = _read(path, 65536).decode("utf-8", "replace")
    except OSError:
        return False
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.search(r"(?:^|\s)((?:ssh|ecdsa|sk)-[A-Za-z0-9-]+)\s+([A-Za-z0-9+/=]+)", line)
        if not match:
            continue
        try:
            blob = base64.b64decode(match.group(2))
        except (ValueError, TypeError):
            continue
        if "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode("ascii").rstrip("=") == key:
            return True
    return False


def info(root, config):
    """Inspect ``config["verifier"]`` and its folder: state none | failed | ok, key, dir, verification mode."""
    value = config.get("verifier") if isinstance(config, dict) else None
    out = {"configured": value is not None, "state": "none", "reason": None, "key": None, "dir": None,
           "pub_key": None, "mode": "none", "verifier_commit": None, "ssh_keygen": None, "heartbeat": None}
    if value is None:
        return out
    if not isinstance(value, dict):
        out.update(state="failed", reason="config verifier is not an object")
        return out
    key, folder = value.get("key"), value.get("dir")
    out["key"] = key if isinstance(key, str) else None
    if not isinstance(key, str) or not FINGERPRINT.match(key):
        out.update(state="failed", reason="config verifier.key is missing or not a SHA256: fingerprint")
        return out
    if not isinstance(folder, str) or not folder:
        out.update(state="failed", reason="config verifier.dir is missing (ordexa init --verifier <dir>)")
        return out
    if not os.path.isabs(folder):
        out.update(state="failed", reason="config verifier.dir is not an absolute path: " + folder)
        return out
    base = Path(folder)
    out["dir"] = str(base)
    if not _dir(base):
        out.update(state="failed", reason="verifier dir {} does not exist".format(base))
        return out
    out["heartbeat"] = heartbeat.read(base)
    try:
        pub_text = _read(base / "verifier.pub", 65536).decode("utf-8")
        pub_key = l2sign.fingerprint(pub_text)
    except Exception as exc:
        out.update(state="failed", reason="verifier.pub in {} is missing or not an OpenSSH key: {}".format(
            base, str(exc)[:120]))
        return out
    out["pub_key"] = pub_key
    if pub_key != key:
        out.update(state="failed", reason="project verifier key {} differs from {}/verifier.pub ({})".format(
            key, base, pub_key))
        return out
    try:
        out["verifier_commit"] = _read(base / "COMMIT", 4096).decode("utf-8", "replace").strip() or None
    except OSError:
        pass
    out["state"] = "ok"
    ssh = _ssh_keygen(base)
    out["ssh_keygen"] = ssh
    if not ssh or not _regular(base / "allowed_signers"):
        out["mode"] = "unverified"
        out["reason"] = "ssh-keygen is unavailable" if not ssh else "allowed_signers is missing"
    elif not _allowed_has_key(base / "allowed_signers", key):
        out.update(state="failed", reason="allowed_signers in {} does not list the configured verifier key {}".format(
            base, key))
    else:
        out["mode"] = "verified"
    return out


def configured(ctx):
    return isinstance(ctx.config, dict) and ctx.config.get("verifier") is not None


def active(ctx):
    """True when a verifier is configured and the profile is not DEMO (L2 requests and status apply)."""
    return configured(ctx) and ctx.config.get("profile") != "DEMO"


def queue_requests(base):
    """The valid requests in ``<base>/queue``, oldest first, each with a 1-based ``position``."""
    if not base:
        return []
    folder = Path(base) / "queue"
    if not _dir(folder):
        return []
    try:
        names = os.listdir(str(folder))
    except OSError:
        return []
    found = []
    for name in sorted(names):
        if not (name.endswith(".json") and protocol.ID.match(name[:-5])):
            continue
        path = folder / name
        try:
            value = protocol.loads(_read(path, protocol.CAPS["request"]).decode("utf-8"))
            request = protocol.check_request(value, name[:-5])
            mtime = path.lstat().st_mtime_ns
        except (OSError, ValueError, UnicodeDecodeError, TypeError):
            continue
        found.append({"id": request["id"], "kind": request["kind"], "name": request["name"],
                      "commit": request["commit"], "key": request["key"], "mtime": mtime})
    found.sort(key=lambda q: (q["mtime"], q["id"]))
    for position, item in enumerate(found, 1):
        item["position"] = position
    return found


def _counts(base):
    """(queued requests, result files) in the verifier folder, without trusting their content."""
    if not base:
        return 0, 0
    results, queue = Path(base) / "results", Path(base) / "queue"
    queued = count = 0
    if _dir(results):
        try:
            count = sum(1 for n in os.listdir(str(results)) if n.endswith(".json") and protocol.ID.match(n[:-5])
                        and _regular(results / n))
        except OSError:
            count = 0
    if _dir(queue):
        try:
            queued = sum(1 for n in os.listdir(str(queue)) if n.endswith(".json") and
                         protocol.ID.match(n[:-5]) and _regular(queue / n))
        except OSError:
            queued = 0
    return queued, count


def _verify_sig(ssh, allowed, data, sig):
    try:
        _read(sig, RESULT_CAP)
    except OSError as exc:
        return False, "signature is missing or unreadable: {}".format(str(exc)[:120])
    try:
        done = subprocess.run([ssh, "-Y", "verify", "-f", str(allowed), "-I", "ordexa-verifier", "-n",
                               protocol.NAMESPACE, "-s", str(sig)], input=data, capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "ssh-keygen failed: {}".format(str(exc)[:120])
    if done.returncode == 0:
        return True, None
    tail = (done.stderr or b"").decode("utf-8", "replace").strip().splitlines()
    return False, "signature does not verify" + (": " + tail[-1][:160] if tail else "")


def _log_entries(path):
    try:
        text = _read(path, LOG_CAP).decode("utf-8", "replace")
    except OSError:
        return []
    found = []
    for line in text.splitlines():
        try:
            entry = protocol.loads(line)
        except (protocol.Invalid, ValueError):
            continue
        if isinstance(entry, dict) and isinstance(entry.get("id"), str) and protocol.ID.match(entry["id"]):
            found.append(entry)
    return found


def load_statements(inf):
    """Read ``results/<id>.json`` indexed by the log (or the files when no log exists), verify each signature, and
    return ``{"statements", "rejected", "mode", "ignored"}``. In unverified mode statements are returned advisory."""
    base = Path(inf["dir"]) if inf.get("dir") else None
    out = {"statements": [], "rejected": [], "mode": inf.get("mode") or "none", "ignored": 0}
    if base is None or inf.get("state") != "ok":
        return out
    results = base / "results"
    log_path = base / "log" / "results.log"
    entries = _log_entries(log_path)
    candidates = []
    if entries:
        for entry in entries:
            candidates.append((entry["id"], entry))
    elif _dir(results):
        try:
            names = sorted(os.listdir(str(results)))
        except OSError:
            names = []
        for name in names:
            if name.endswith(".json") and protocol.ID.match(name[:-5]):
                candidates.append((name[:-5], None))
    listed = set()
    seen = set()
    for ident, entry in candidates:
        if ident in seen:
            continue
        seen.add(ident)
        listed.add(ident)
        path = results / (ident + ".json")
        try:
            data = _read(path, RESULT_CAP)
        except OSError as exc:
            out["rejected"].append({"id": ident, "reason": "result file is unreadable: {}".format(str(exc)[:120])})
            continue
        if entry is not None and isinstance(entry.get("sha256"), str):
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                out["rejected"].append({"id": ident, "reason": "log sha256 differs from the result file"})
                continue
        if out["mode"] == "verified":
            ok, why = _verify_sig(inf["ssh_keygen"], base / "allowed_signers", data,
                                  Path(str(path) + ".sig"))
            if not ok:
                out["rejected"].append({"id": ident, "reason": why})
                continue
        try:
            statement = protocol.loads(data.decode("utf-8"))
            if not isinstance(statement, dict):
                raise protocol.Invalid("not a JSON object")
            if statement.get("id") != ident:
                raise protocol.Invalid("statement id differs from its file name")
            if statement.get("schema") != SCHEMA:
                raise protocol.Invalid("statement schema is not " + SCHEMA)
        except (protocol.Invalid, UnicodeDecodeError) as exc:
            out["rejected"].append({"id": ident, "reason": "malformed statement: {}".format(str(exc)[:120])})
            continue
        out["statements"].append(statement)
    if entries and _dir(results):
        try:
            out["ignored"] = sum(1 for n in os.listdir(str(results)) if n.endswith(".json") and
                                 protocol.ID.match(n[:-5]) and n[:-5] not in listed and _regular(results / n))
        except OSError:
            pass
    elif entries:
        out["ignored"] = 0
    return out


def _live(ledger):
    """{task: {token: runs}} for the live tasks, as the job computes it (job.live): env=live tokens run
    once (P3-live v1), the others max(3, their repeat) (ledger.l2_runs)."""
    out = {}
    for task in ledger.of("task"):
        out[task["id"]] = {}
        for sid in task.get("scenarios") or []:
            scenario = ledger.get("scenario", sid)
            if scenario and scenario.get("token"):
                requirement = ledger.get("requirement", scenario.get("requirement")) or {}
                out[task["id"]][scenario["token"]] = l2_runs(scenario, requirement)
    return out


def _facts(root, commit, statements):
    """Per statement ID: ancestor, tree and first-parent position relative to ``commit`` (status.py facts)."""
    git = protocol.Git(hardened=False)
    try:
        chain = {c: n for n, c in enumerate((git.text(root, "rev-list", "--first-parent", commit) or "").split())}
    except Exception:
        chain = {}
    out = {}
    for statement in statements:
        ident, at = statement.get("id"), statement.get("commit")
        if not isinstance(ident, str):
            continue
        if not isinstance(at, str) or not protocol.COMMIT.match(at):
            out[ident] = {"ancestor": False, "tree": None, "position": None}
            continue
        try:
            ancestor = git(root, "merge-base", "--is-ancestor", at, commit, check=False) is not None
            tree = git.text(root, "rev-parse", "--verify", "--quiet", at + "^{tree}")
        except Exception:
            ancestor, tree = False, None
        out[ident] = {"ancestor": ancestor, "tree": tree, "position": chain.get(at)}
    return out


def _queue_matches(queue, key, kind=None, name=None):
    found = []
    for item in queue:
        if item.get("key") != key:
            continue
        if kind is not None and item.get("kind") != kind:
            continue
        if name is not None and item.get("name") != name:
            continue
        found.append(item)
    return found


def _error_statements(statements, key, kind, name):
    return [s for s in statements if s.get("outcome") == "error" and s.get("key") == key and
            s.get("kind") == kind and s.get("name") == name]


def _error_text(errors):
    if not errors:
        return None
    reasons = errors[-1].get("reasons") or ["error"]
    return str(reasons[0])[:300] if reasons else "error"


def _failure_reasons(statements, facts, key, tokens, task_name=None):
    """Short reasons of failing tokens at ``key`` from the counting statements (task or suite)."""
    chosen = l2status.counting(statements, facts, key)
    reasons, failed = [], set()
    for statement in chosen:
        kind = statement.get("kind")
        if task_name is not None and kind == "task" and statement.get("name") != task_name:
            continue
        if kind not in ("task", "suite"):
            continue
        entries = statement.get("tokens") or {}
        for token in sorted(tokens):
            result = l2status.result(statement, token)
            if result in ("failed", "missing"):
                failed.add(token)
                entry = entries.get(token) or {}
                first = entry.get("first") if isinstance(entry, dict) else None
                if first:
                    reasons.append("{} {}: {}".format(token, entry.get("result") or result, first))
                else:
                    reasons.append("{} {}".format(token, result))
        if kind == "suite" and statement.get("others_ok") is False:
            reasons.append("untokenized tests failing")
        if kind == "task" and statement.get("outcome") == "fail" and not any(
                t in failed for t in tokens):
            for reason in statement.get("reasons") or []:
                reasons.append(str(reason))
    return sorted(failed), sorted(dict.fromkeys(reasons))[:8]


def _delivery_status(dv, statements, facts, key, every, queue, delivery_error):
    """The builder's delivery summary dict (status.py's delivery verdict plus queue and error facts)."""
    out = dict(dv)
    failed, reasons = _failure_reasons(statements, facts, key, every) if out.get("verdict") == "fail" else (
        [], [])
    out["details"] = reasons
    if out.get("reasons"):
        out["details"] = list(dict.fromkeys(list(out.get("reasons") or []) + out["details"]))[:8]
    matches = _queue_matches(queue, key, kind="suite")
    out["queue"] = matches[0]["position"] if matches else None
    out["queue_id"] = matches[0]["id"] if matches else None
    out["error"] = delivery_error
    errors = _error_statements(statements, key, "suite", "-")
    out["error_count"] = len(errors)
    return out


def _task_state(tid, live_tokens, close_commit, key, statements, facts, queue, mode):
    """One DONE task's L2 status dict (task_verdict plus error/queue information and a display label)."""
    verdict = l2status.task_verdict(tid, live_tokens, statements, facts, key, queue)
    found = {"id": tid, "status": NONE, "label": NONE, "verdict": verdict.get("verdict"), "failed": [],
             "reasons": [], "queued": 0, "position": None, "queue_id": None, "error": None, "error_count": 0,
             "statements": verdict.get("statements") or [], "close": close_commit, "key": key, "level": "L1",
             "superseded_fail": None}
    if verdict.get("verdict") == "none" or not live_tokens:
        found.update(status=NONE, label=NONE, verdict="none")
        return found
    errors = _error_statements(statements, key, "task", tid)
    found["error_count"] = len(errors)
    matches = [q for q in queue if q.get("key") == key and (q.get("kind") == "suite" or (
        q.get("kind") == "task" and q.get("name") == tid))]
    if matches:
        found.update(queued=len(matches), position=matches[0]["position"], queue_id=matches[0]["id"])
    if verdict.get("verdict") == "pass":
        if mode == "verified":
            found.update(status=PASS, label=PASS, level="L2")
        else:
            found.update(status="L2 unverified", level="L1",
                         label="DONE@L1, L2 unverified (advisory pass: signatures not verified)")
        return found
    if verdict.get("verdict") == "fail":
        failed, reasons = _failure_reasons(statements, facts, key, live_tokens, task_name=tid)
        found.update(status=FAILED, failed=failed, reasons=reasons)
        text = "DONE@L1, L2 failed" + (": tokens " + ", ".join(failed) if failed else "")
        if reasons:
            text += "; " + "; ".join(reasons[:3])
        if mode != "verified":
            found["status"], text = "L2 unverified", "DONE@L1, L2 failed (unverified advisory)" + (
                ": tokens " + ", ".join(failed) if failed else "")
        found["label"] = text
        return found
    if matches:
        found.update(status=PENDING,
                     label="DONE@L1, L2 pending (queue position {})".format(matches[0]["position"]))
        return found
    if errors:
        reason = _error_text(errors)
        found.update(status=ERROR, error=reason, label="DONE@L1, L2 error: {}".format(reason))
        return found
    found.update(status=PENDING, label="DONE@L1, L2 pending")
    return found


def _superseded_fail(item, head_verdict):
    """Turn a failed DONE task's row into DONE@L2 when the signed HEAD-key suite passed every live token, keeping
    the earlier close failure in ``superseded_fail`` for audit."""
    old = {"close": item.get("close"), "key": item.get("key"), "verdict": item.get("verdict"),
           "failed": list(item.get("failed") or []), "reasons": list(item.get("reasons") or []),
           "label": item.get("label"), "statements": list(item.get("statements") or [])}
    item.update(level="L2", verdict="pass", status=PASS, failed=[], reasons=[], queued=0, position=None,
                queue_id=None, error=None, error_count=0,
                label="DONE@L2 (via signed suite at HEAD; earlier L2 failure at {} superseded)".format(
                    str(item.get("close") or "")[:12]),
                statements=list(head_verdict.get("statements") or []), superseded_fail=old)
    return item


def status(ctx, hists=None):
    """The builder's L2 status: inspect the folder, verify statements, evaluate DONE tasks and delivery at HEAD."""
    inf = info(ctx.root, ctx.config)
    out = {"configured": inf["configured"], "state": inf["state"], "reason": inf["reason"], "info": inf,
           "mode": inf["mode"], "key": inf["key"], "dir": inf["dir"], "heartbeat": inf.get("heartbeat"),
           "head": None, "head_key": None, "tasks": {}, "delivery": None, "queue": [], "statements": [],
           "rejected": [], "ignored": 0, "results": 0, "queued": 0, "lowest": "L1"}
    if inf["state"] == "none":
        return out
    queued, results = _counts(inf["dir"])
    out.update(queued=queued, results=results)
    if inf["state"] != "ok":
        return out
    loaded = load_statements(inf)
    out["statements"] = loaded["statements"]
    out["rejected"] = loaded["rejected"]
    out["ignored"] = loaded["ignored"]
    queue = queue_requests(inf["dir"])
    out["queue"] = queue
    if hists is None:
        from ordexa import history
        hists = history.all_histories(ctx)
    live = _live(ctx.ledger)
    head = evidence.head(ctx.root) if evidence.is_repo(ctx.root) else None
    head_key = _key_of(ctx.root, head) if head else None
    out.update(head=head, head_key=head_key)
    facts_head = _facts(ctx.root, head, loaded["statements"]) if head else {}
    for task in ctx.ledger.of("task"):
        tid = task["id"]
        hist = hists.get(tid)
        if hist is None or hist.state != "DONE":
            continue
        close = hist.last("close", ok=True) or {}
        commit = close.get("commit") if isinstance(close.get("commit"), str) else head
        key = _key_of(ctx.root, commit) if commit else None
        if not key:
            out["tasks"][tid] = {"id": tid, "status": "L2 unavailable", "label": "L2 unavailable (no content key)",
                                 "verdict": None, "failed": [], "reasons": [], "queued": 0, "position": None,
                                 "error": None, "error_count": 0, "statements": [], "close": commit, "key": None,
                                 "level": "L1", "superseded_fail": None}
            continue
        out["tasks"][tid] = _task_state(tid, live.get(tid) or {}, commit, key, loaded["statements"], facts_head,
                                        queue, inf["mode"])
    if head and head_key and inf["mode"] == "verified":
        for tid, item in out["tasks"].items():
            if item.get("status") != FAILED or item.get("key") == head_key:
                continue
            tokens = live.get(tid) or {}
            if not tokens:
                continue
            head_verdict = l2status.task_verdict(tid, tokens, loaded["statements"], facts_head, head_key, queue)
            if head_verdict.get("verdict") == "pass":
                _superseded_fail(item, head_verdict)
    if head and head_key:
        every = {t: n for tokens in live.values() for t, n in tokens.items()}
        facts = facts_head
        if not every:
            # no live scenario tokens yet (e.g. INTAKE): nothing is deliverable, so L2 delivery stays pending
            out["delivery"] = {"verdict": "pending", "failed": [], "missing": [], "details": [], "reasons": [],
                               "queue": None, "queue_id": None, "error": None, "error_count": 0, "empty": True}
        else:
            dv = l2status.delivery_verdict(every, loaded["statements"], facts, head_key, queue)
            errors = _error_statements(loaded["statements"], head_key, "suite", "-")
            matches = _queue_matches(queue, head_key, kind="suite")
            delivery_error = _error_text(errors) if errors and not matches and not dv.get("verdict") == "pass" \
                else None
            out["delivery"] = _delivery_status(dv, loaded["statements"], facts, head_key, every, queue,
                                               delivery_error)
    else:
        out["delivery"] = {"verdict": "pending", "failed": [], "missing": [], "details": [], "reasons": [],
                           "queue": None, "queue_id": None, "error": None, "error_count": 0}
    out["lowest"] = lowest_level(out)
    return out


def lowest_level(st):
    """L2 only when signed statements prove every DONE task and the delivery at HEAD; else L1."""
    if st.get("state") != "ok" or st.get("mode") != "verified":
        return "L1"
    tasks = st.get("tasks") or {}
    delivery = st.get("delivery") or {}
    if not tasks or delivery.get("verdict") != "pass":
        return "L1"
    if all(t.get("status") in (PASS, NONE) for t in tasks.values()):
        return "L2"
    return "L1"


def delivery_tokens(delivery):
    """Failed and missing tokens of a delivery verdict, sorted together."""
    return sorted(set(delivery.get("failed") or []) | set(delivery.get("missing") or []))


def delivery_text(st):
    """One-line delivery conclusion for docs and commands (status.py verdict plus tokens/queue/error)."""
    state = st.get("state")
    if state == "failed":
        return "L2 unavailable: {}".format(st.get("reason"))
    if state != "ok":
        return "L2 not configured"
    dv = st.get("delivery") or {}
    verdict = dv.get("verdict")
    if st.get("mode") != "verified":
        base = "L2 unverified (signatures not checked: {})".format(st.get("reason") or "no verifier key")
        if verdict == "pass":
            return base + ": advisory pass (not counted as L2)"
        if verdict == "fail":
            tokens = delivery_tokens(dv)
            return base + ": advisory failed" + (": tokens " + ", ".join(tokens) if tokens else "")
        return base + ": advisory pending"
    if verdict == "pass":
        return "L2 pass (key SHA256:{})".format(st.get("head_key"))
    if verdict == "fail":
        tokens = delivery_tokens(dv)
        text = "L2 failed" + (": tokens " + ", ".join(tokens) if tokens else "")
        details = list(dv.get("details") or [])
        if details:
            text += " (" + "; ".join(details[:3]) + ")"
        return text
    if dv.get("error"):
        return "L2 error: {}; the owner looks".format(dv["error"])
    text = "L2 pending"
    missing = dv.get("missing") or []
    if missing:
        text += " (missing tokens: {})".format(", ".join(missing[:8]))
    if dv.get("queue"):
        text += " (suite queued, position {})".format(dv["queue"])
    return text


def summary_line(st, lang="zh"):
    """The level + task L2 statuses + delivery conclusion line (without the leading '- ')."""
    level = st.get("lowest") or "L1"
    if lang == "zh":
        level_text = "最低等级：{}".format("L2（独立重跑）" if level == "L2" else "L1（自验证）")
    else:
        level_text = "Lowest level {}".format("L2 (independent rerun)" if level == "L2" else "L1 (self-verified)")
    if st.get("state") == "failed":
        return (level_text + ("；L2 不可用：" if lang == "zh" else "; L2 unavailable: ") + str(st.get("reason")))
    if st.get("state") != "ok":
        return level_text + ("；未配置 L2 验证者" if lang == "zh" else "; no L2 verifier")
    sep = "；" if lang == "zh" else "; "
    label = "L2 已配置" if lang == "zh" else "L2 configured"
    tasks = st.get("tasks") or {}
    listed = ", ".join("{} {}".format(tid, item.get("label")) for tid, item in sorted(tasks.items()))
    if lang == "zh":
        listed = listed or "无"
        delivery_label = "交付"
    else:
        listed = listed or "none"
        delivery_label = "delivery"
    text = level_text + sep + "{}: {}".format(label, st.get("dir"))
    if st.get("mode") != "verified":
        text += sep + ("未验签（advisory：{}）" if lang == "zh" else "unverified (advisory: {})").format(
            st.get("reason"))
    text += sep + ("任务: " if lang == "zh" else "tasks: ") + listed
    text += sep + "{}: {}".format(delivery_label, delivery_text(st))
    return text


def report_lines(st):
    """Lines for next/verify: rejected-statement warning and explicit failure/error lines, then a summary."""
    if st.get("state") == "none":
        return []
    lines = []
    if st.get("state") == "failed":
        return ["L2 unavailable: {}".format(st.get("reason"))]
    if st.get("rejected"):
        lines.append("L2 rejected {} statement(s): {}".format(len(st["rejected"]), "; ".join(
            "{} ({})".format(r["id"], r["reason"]) for r in st["rejected"][:3])))
    queue_by_id = {q["id"]: q for q in st.get("queue") or []}
    for tid, item in sorted((st.get("tasks") or {}).items()):
        if item.get("superseded_fail"):
            lines.append("L2 {}: superseded earlier close failure at {} (HEAD signed suite pass)".format(
                tid, str(item["superseded_fail"].get("close") or "")[:12]))
        elif item.get("status") in (FAILED, ERROR) or (item.get("status") == "L2 unverified" and "failed" in
                                                        (item.get("label") or "")):
            lines.append("L2 {}: {}".format(tid, item.get("label")))
        elif item.get("status") == PENDING and item.get("queue_id") in queue_by_id:
            q = queue_by_id[item["queue_id"]]
            lines.append("L2 requested: {} {} at {} (request {}, queue position {})".format(
                q.get("kind"), q.get("name"), str(q.get("commit"))[:12], q.get("id"), q.get("position")))
    dv = st.get("delivery") or {}
    if dv.get("verdict") == "fail":
        tokens = delivery_tokens(dv)
        lines.append("L2 delivery failed" + (": tokens " + ", ".join(tokens) if tokens else "") +
                     (" ({})".format("; ".join((dv.get("details") or [])[:3])) if dv.get("details") else ""))
    elif dv.get("error"):
        lines.append("L2 delivery error: {}; the owner looks".format(dv["error"]))
    elif dv.get("verdict") == "pending" and dv.get("queue_id") in queue_by_id:
        q = queue_by_id[dv["queue_id"]]
        lines.append("L2 requested: {} {} at {} (request {}, queue position {})".format(
            q.get("kind"), q.get("name"), str(q.get("commit"))[:12], q.get("id"), q.get("position")))
    lines.append("L2: " + summary_line(st, "en"))
    return lines


def next_lines(ctx, hists=None):
    """Summary lines inserted in ``next`` (empty when no verifier is configured)."""
    if not active(ctx):
        return []
    return report_lines(status(ctx, hists))


def verify_lines(ctx, hists=None):
    if not active(ctx):
        return []
    return report_lines(status(ctx, hists))


def delivery_status(ctx, hists, base):
    """The delivery status at the HEAD key for the configured verifier, or ``base`` when it does not apply."""
    if not active(ctx):
        return base
    st = status(ctx, hists)
    if st.get("state") == "none":
        return base
    if st.get("state") == "failed":
        if base.startswith("DELIVERABLE"):
            return ("DELIVERABLE at L1 (self-verified, not independently rerun): L2 unavailable: {}".format(
                st.get("reason")))
        return base
    if not base.startswith("DELIVERABLE"):
        return base
    suffix = base.split(":", 1)[1].strip() if ":" in base else ""
    if st.get("mode") != "verified":
        note = "L2 signatures unverified ({}); advisory {}".format(
            st.get("reason") or "no verifier key", delivery_text(st))
        return "DELIVERABLE at L1 (self-verified, not independently rerun): " + note
    dv = st.get("delivery") or {}
    if dv.get("verdict") == "pass":
        text = "DELIVERABLE at L2 (independent rerun, key SHA256:{})".format(st.get("head_key"))
        return text + ("; " + suffix if suffix else "")
    if dv.get("verdict") == "fail":
        return delivery_text(st) + ("; " + suffix if suffix else "")
    if dv.get("error"):
        return "L2 error: {}; the owner looks".format(dv["error"])
    return delivery_text(st) + ("; " + suffix if suffix else "")


def doc_lines(st, lang="zh"):
    """Lines (without bullets) added to DELIVERY.md/HANDOFF.md when a verifier is configured."""
    if st.get("state") == "none":
        return []
    if lang == "zh":
        if st.get("state") == "failed":
            return ["L2 不可用：{}".format(st.get("reason")),
                    "最低等级：L1（自验证）"]
        lines = ["最低等级：{}".format("L2（独立重跑）" if st.get("lowest") == "L2" else "L1（自验证）")]
        lines.append("L2 已配置：{}（{}）".format(st.get("dir"), st.get("key")))
        if st.get("mode") != "verified":
            lines.append("L2 未验签（advisory）：{}".format(st.get("reason")))
        for tid, item in sorted((st.get("tasks") or {}).items()):
            lines.append("L2 {}：{}".format(tid, item.get("label")))
        lines.append("L2 交付：{}".format(delivery_text(st)))
    else:
        if st.get("state") == "failed":
            return ["L2 unavailable: {}".format(st.get("reason")),
                    "Lowest level L1 (self-verified)"]
        lines = ["Lowest level {}".format("L2 (independent rerun)" if st.get("lowest") == "L2"
                                          else "L1 (self-verified)")]
        lines.append("L2 configured: {} ({})".format(st.get("dir"), st.get("key")))
        if st.get("mode") != "verified":
            lines.append("L2 unverified (advisory): {}".format(st.get("reason")))
        for tid, item in sorted((st.get("tasks") or {}).items()):
            lines.append("L2 {}: {}".format(tid, item.get("label")))
        lines.append("L2 delivery: {}".format(delivery_text(st)))
    if st.get("rejected"):
        lines.append("L2 rejected statements: {} ({})".format(len(st["rejected"]), "; ".join(
            "{}: {}".format(r["id"], r["reason"]) for r in st["rejected"][:3])))
    return lines


def doc_level_cell(st, task_id, base):
    """The DELIVERY.md level cell: L2 only when this task's signed status is DONE@L2."""
    item = (st.get("tasks") or {}).get(task_id) if st else None
    if not item or st.get("state") != "ok":
        if st and st.get("state") == "failed":
            return base + " (L2 unavailable)"
        return base
    status_now = item.get("status")
    if status_now == PASS:
        return "L2"
    if status_now == NONE:
        return base + " (no L2 needed)"
    if status_now == PENDING:
        return base + " (L2 pending)"
    if status_now == ERROR:
        return base + " (L2 error)"
    if status_now == FAILED:
        return base + " (L2 failed)"
    return base + " (L2 unverified)"


def doctor_line(root, config):
    """(line, ok) for ``ordexa doctor``: none, ok (...) or FAILED (...)."""
    inf = info(root, config)
    if inf["state"] == "none":
        return "verifier none (no L2 verifier configured; ordexa init --verifier <dir>)", True
    if inf["state"] == "failed":
        parts = []
        if inf.get("key"):
            parts.append("key " + inf["key"])
        if inf.get("dir"):
            parts.append("dir " + inf["dir"])
            queued, results = _counts(inf["dir"])
            parts.append("queued {}, results {}".format(queued, results))
        parts.append("last unavailable")
        return "verifier FAILED: {} ({})".format(inf["reason"], "; ".join(parts)), False
    queued, results = _counts(inf["dir"])
    loaded = load_statements(inf)
    last = "none"
    if loaded["statements"]:
        statement = loaded["statements"][-1]
        last = "{} {} {} ({})".format(statement.get("kind"), statement.get("name"), statement.get("outcome"),
                                      str(statement.get("id"))[:8])
    line = "verifier ok: key {}, dir {}; commit {}; queued {}, results {}; last {}; heartbeat {}".format(
        inf["key"], inf["dir"], (inf.get("verifier_commit") or "-")[:12], queued, results, last,
        heartbeat.text(inf.get("heartbeat")))
    if inf["mode"] != "verified":
        line += " (signatures unverified: {})".format(inf["reason"])
    if loaded["rejected"]:
        line += " ({} rejected statement(s))".format(len(loaded["rejected"]))
    return line, True


def _ancestor(git, root, old, new):
    """True when commit ``old`` is an ancestor of (or equal to) ``new``; False when git cannot tell."""
    if not isinstance(old, str) or not protocol.COMMIT.match(old):
        return False
    if old == new:
        return True
    try:
        return git(root, "merge-base", "--is-ancestor", old, new, check=False) is not None
    except Exception:
        return False


def _commit_of(ctx, commit):
    head = commit or (evidence.head(ctx.root) if evidence.is_repo(ctx.root) else None)
    if not head:
        return None
    full = evidence.text(ctx.root, ["rev-parse", "--verify", "--quiet", str(head) + "^{commit}"])
    return full if full and protocol.COMMIT.match(full) else None


def request_job(ctx, kind, name, commit=None):
    """Request one ``task``/``suite``/``audit`` job when active and not already queued or answered.

    Returns None when no verifier is active, else a dict: ``{"requested": bool, ...}``. Never raises."""
    if not active(ctx):
        return None
    inf = info(ctx.root, ctx.config)
    if inf["state"] != "ok":
        return {"requested": False, "status": "unavailable", "reason": inf["reason"] or "verifier unavailable"}
    if kind not in ("task", "suite", "audit") or not isinstance(name, str) or (kind == "audit" and name != "-"):
        return {"requested": False, "status": "failed", "reason": "invalid request kind or name"}
    full = _commit_of(ctx, commit)
    if not full:
        return {"requested": False, "status": "failed", "reason": "no commit to request at"}
    key = _key_of(ctx.root, full)
    if not key:
        return {"requested": False, "status": "failed", "reason": "no content key for commit", "kind": kind,
                "name": name, "commit": full}
    base = Path(inf["dir"])
    queue_dir = base / "queue"
    if not _dir(queue_dir):
        return {"requested": False, "status": "failed", "reason": "verifier queue folder is missing"}
    try:
        loaded = load_statements(inf)
        statements = loaded["statements"]
        queue = queue_requests(inf["dir"])
        git = protocol.Git(hardened=False)
        same_queue = [q for q in queue if q.get("kind") == kind and q.get("name") == name and
                      q.get("key") == key and _ancestor(git, ctx.root, q.get("commit"), full)]
        if same_queue:
            return {"requested": False, "status": "queued", "reason": "already queued", "id": same_queue[0]["id"],
                    "position": same_queue[0]["position"], "kind": kind, "name": name,
                    "commit": same_queue[0]["commit"]}
        same = [s for s in statements if s.get("kind") == kind and s.get("name") == name and
                s.get("key") == key and s.get("outcome") != "error" and
                _ancestor(git, ctx.root, s.get("commit"), full)]
        if same:
            return {"requested": False, "status": "concluded", "reason": "a statement exists",
                    "id": same[-1].get("id"), "outcome": same[-1].get("outcome"), "kind": kind, "name": name,
                    "commit": same[-1].get("commit")}
        errors = [s for s in statements if s.get("kind") == kind and s.get("name") == name and
                  s.get("key") == key and s.get("outcome") == "error" and
                  _ancestor(git, ctx.root, s.get("commit"), full)]
        if len(errors) >= 2:
            return {"requested": False, "status": "error", "errors": len(errors),
                    "reason": _error_text(errors) or "error", "kind": kind, "name": name, "commit": full}
        made = protocol.request(ctx.root, kind, name, full, queue=str(queue_dir))
    except (protocol.Invalid, OSError, ValueError) as exc:
        return {"requested": False, "status": "failed", "reason": str(exc)[:300], "kind": kind, "name": name,
                "commit": full}
    after = queue_requests(inf["dir"])
    mine = next((q for q in after if q["id"] == made["id"]), None)
    return {"requested": True, "status": "requested", "id": made["id"], "kind": kind, "name": name,
            "commit": full, "key": made["key"], "position": mine["position"] if mine else len(after),
            "queued": len(after), "errors_before": len(errors)}


def request_line(req):
    """One human line for a request_job result."""
    if not req:
        return None
    short = str(req.get("commit") or "")[:12]
    what = "{} {} at {}".format(req.get("kind"), req.get("name"), short)
    if req.get("requested"):
        return "L2 requested: {} (request {}, queue position {}); the result is read later.".format(
            what, req.get("id"), req.get("position"))
    if req.get("status") == "queued":
        return "L2 already queued: {} (request {}, queue position {}).".format(
            what, req.get("id"), req.get("position"))
    if req.get("status") == "concluded":
        return "L2 conclusion already exists: {} ({} {}).".format(what, req.get("id"), req.get("outcome"))
    if req.get("status") == "error":
        return "L2 error for {}: {}; the owner looks.".format(what, req.get("reason"))
    if req.get("status") == "unavailable":
        return "L2 unavailable: {}.".format(req.get("reason"))
    return "L2 not requested: {}.".format(req.get("reason") or req.get("status") or "unavailable")


def _audit_matches(statements, git, root, head, key, outcome="audited"):
    """(index, statement) of audit statements at HEAD's key whose commit is HEAD or an ancestor of HEAD."""
    found = []
    for index, statement in enumerate(statements):
        if statement.get("kind") == "audit" and statement.get("outcome") == outcome and \
                statement.get("key") == key and _ancestor(git, root, statement.get("commit"), head):
            found.append((index, statement))
    return found


def _newest(found):
    """The newest of ``(index, statement)`` pairs by statement time, then log/index order."""
    def rank(pair):
        stamp = pair[1].get("time")
        return (stamp if isinstance(stamp, (int, float)) and not isinstance(stamp, bool) else 0, pair[0])
    return max(found, key=rank)[1] if found else None


def _rejected_lines(loaded):
    if not loaded.get("rejected"):
        return []
    return ["L2 audit rejected {} statement(s): {}".format(len(loaded["rejected"]), "; ".join(
        "{} ({})".format(r["id"], r["reason"]) for r in loaded["rejected"][:3]))]


def _task_failed_tokens(statements, facts, key, tid, tokens):
    """Failed or missing tokens of task ``tid`` at ``key`` from the counting task/suite statements."""
    if not tokens:
        return []
    try:
        failed, _reasons = _failure_reasons(statements, facts, key, tokens, task_name=tid)
        return failed
    except Exception:
        return []


def _audit_lines(ctx, inf, head, key, found, statements, advisory=None):
    """Human lines for a signed (or, with ``advisory``, unverified) audit statement at HEAD."""
    prefix = "L2 audit advisory" if advisory else "L2 audit"
    ident = found.get("id")
    if advisory:
        lines = ["L2 audit advisory (signatures not verified: {}): statement {} at HEAD {} key SHA256:{}".format(
            advisory, ident, str(head)[:12], key)]
    else:
        lines = ["L2 audit (verified): statement {} at HEAD {} key SHA256:{}".format(
            ident, str(head)[:12], key)]
    verifier = found.get("verifier") if isinstance(found.get("verifier"), dict) else {}
    signer = verifier.get("key") if isinstance(verifier.get("key"), str) else inf.get("key")
    vcommit = verifier.get("commit")
    lines.append("{} verifier: key {}, signer {}, dir {}, commit {}; signature {}".format(
        prefix, inf.get("key"), signer, inf.get("dir"),
        str(vcommit)[:12] if isinstance(vcommit, str) else "-",
        "unverified (advisory)" if advisory else "verified"))
    delivery = found.get("delivery") if isinstance(found.get("delivery"), dict) else {}
    details = []
    for field in ("failed", "missing"):
        values = delivery.get(field) if isinstance(delivery.get(field), list) else []
        if values:
            details.append("{} tokens: {}".format(field, ", ".join(str(v) for v in values)))
    line = "{} delivery: verdict {}".format(prefix, delivery.get("verdict"))
    if details:
        line += " (" + "; ".join(details) + ")"
    lines.append(line)
    tasks = found.get("tasks") if isinstance(found.get("tasks"), dict) else {}
    facts = _facts(ctx.root, head, statements)
    live = _live(ctx.ledger)
    bad = set()
    for field in ("failed", "missing"):
        values = delivery.get(field) if isinstance(delivery.get(field), list) else []
        bad.update(str(v) for v in values)
    for tid in sorted(tasks):
        item = tasks[tid] if isinstance(tasks[tid], dict) else {}
        parts = []
        if item.get("verdict") == "fail":
            failed = _task_failed_tokens(statements, facts, key, tid, live.get(tid) or {})
            if not failed:
                failed = sorted(set(live.get(tid) or {}) & bad)
            if failed:
                parts.append("failed tokens: " + ", ".join(failed))
        listed = item.get("statements") if isinstance(item.get("statements"), list) else []
        if listed:
            parts.append("statements: " + ", ".join(str(x) for x in listed[:8]))
        line = "{} task {}: verdict {}".format(prefix, tid, item.get("verdict"))
        if parts:
            line += " (" + "; ".join(parts) + ")"
        lines.append(line)
    return lines


def audit(ctx, timeout=None, interval=None):
    """Read or request the signed audit for HEAD (P2d §6.3): wait up to ``timeout`` seconds (default 600).

    Returns ``{"ok", "state", "lines", ...}``; only a signature-verified ``audited`` statement counts. Never raises
    for a missing/unconfigured verifier, a rejected statement, a queue error or a timeout."""
    timeout = AUDIT_TIMEOUT if timeout is None else float(timeout)
    if not timeout >= 0:
        timeout = 0.0
    interval = AUDIT_POLL if interval is None else max(0.01, float(interval))
    inf = info(ctx.root, ctx.config)
    if inf["state"] == "none":
        reason = "no verifier configured (ordexa init --verifier <dir>)"
        return {"ok": False, "state": "unavailable", "reason": reason,
                "lines": ["L2 audit unavailable: " + reason]}
    if inf["state"] == "failed":
        reason = inf["reason"] or "verifier unavailable"
        return {"ok": False, "state": "unavailable", "reason": reason,
                "lines": ["L2 audit unavailable: " + reason]}
    if not active(ctx):
        reason = "verifier is inactive under profile {}".format(ctx.config.get("profile"))
        return {"ok": False, "state": "unavailable", "reason": reason,
                "lines": ["L2 audit unavailable: " + reason]}
    head = evidence.head(ctx.root) if evidence.is_repo(ctx.root) else None
    if not head:
        reason = "no git HEAD to audit"
        return {"ok": False, "state": "unavailable", "reason": reason,
                "lines": ["L2 audit unavailable: " + reason]}
    key = _key_of(ctx.root, head)
    if not key:
        reason = "no content key for HEAD"
        return {"ok": False, "state": "unavailable", "reason": reason,
                "lines": ["L2 audit unavailable: " + reason]}
    git = protocol.Git(hardened=False)
    loaded = load_statements(inf)
    if inf["mode"] != "verified":
        reason = inf["reason"] or "ssh-keygen or allowed_signers unavailable"
        advisory = _newest(_audit_matches(loaded["statements"], git, ctx.root, head, key))
        note = "L2 audit unavailable: signatures not verified ({}); an audit is advisory only".format(reason)
        if advisory:
            lines = _rejected_lines(loaded) + _audit_lines(ctx, inf, head, key, advisory,
                                                           loaded["statements"], advisory=reason)
            return {"ok": False, "state": "advisory", "reason": reason, "id": advisory.get("id"),
                    "statement": advisory, "lines": lines}
        return {"ok": False, "state": "unavailable", "reason": reason, "lines": _rejected_lines(loaded) + [note]}
    found = _newest(_audit_matches(loaded["statements"], git, ctx.root, head, key))
    if found:
        lines = _rejected_lines(loaded) + _audit_lines(ctx, inf, head, key, found, loaded["statements"])
        return {"ok": True, "state": "audited", "id": found.get("id"), "statement": found, "lines": lines}
    req = request_job(ctx, "audit", "-", head)
    if req is None:
        reason = "verifier unavailable"
        return {"ok": False, "state": "unavailable", "reason": reason,
                "lines": ["L2 audit unavailable: " + reason]}
    notice = []
    if req.get("requested"):
        notice.append("L2 requested: audit - at {} (request {}, queue position {}); waiting up to {:g}s.".format(
            str(req.get("commit") or head)[:12], req.get("id"), req.get("position"), timeout))
    elif req.get("status") == "queued":
        notice.append("L2 requested: audit - at {} (request {}, queue position {}); already queued, waiting up to "
                      "{:g}s.".format(str(req.get("commit") or head)[:12], req.get("id"), req.get("position"),
                                      timeout))
    elif req.get("status") == "error":
        reason = req.get("reason") or "error"
        return {"ok": False, "state": "error", "reason": reason,
                "lines": ["L2 audit error: {}; the owner looks".format(reason)]}
    elif req.get("status") == "concluded":
        loaded = load_statements(inf)
        found = _newest(_audit_matches(loaded["statements"], git, ctx.root, head, key))
        if found:
            lines = _rejected_lines(loaded) + _audit_lines(ctx, inf, head, key, found, loaded["statements"])
            return {"ok": True, "state": "audited", "id": found.get("id"), "statement": found, "lines": lines}
        reason = "an audit statement exists ({}) but is not an audited statement for HEAD".format(req.get("id"))
        return {"ok": False, "state": "unavailable", "reason": reason,
                "lines": _rejected_lines(loaded) + ["L2 audit unavailable: " + reason]}
    else:
        reason = req.get("reason") or req.get("status") or "request failed"
        return {"ok": False, "state": "unavailable", "reason": reason,
                "lines": ["L2 audit unavailable: " + reason]}
    deadline = time.monotonic() + timeout
    while True:
        loaded = load_statements(inf)
        statements = loaded["statements"]
        found = _newest(_audit_matches(statements, git, ctx.root, head, key))
        if found:
            lines = notice + _rejected_lines(loaded) + _audit_lines(ctx, inf, head, key, found, statements)
            return {"ok": True, "state": "audited", "id": found.get("id"), "statement": found, "lines": lines}
        errors = [s for _index, s in _audit_matches(statements, git, ctx.root, head, key, outcome="error")]
        pending = [q for q in queue_requests(inf["dir"]) if q.get("kind") == "audit" and q.get("key") == key
                   and _ancestor(git, ctx.root, q.get("commit"), head)]
        if errors and not pending:
            reason = _error_text(errors) or "error"
            return {"ok": False, "state": "error", "reason": reason,
                    "lines": notice + _rejected_lines(loaded) + ["L2 audit error: {}; the owner looks".format(reason)]}
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            tail = "L2 audit timeout: no signed audit for HEAD {} (key SHA256:{}) within {:g}s".format(
                str(head)[:12], key, timeout)
            if pending:
                tail += "; request {} still queued (position {})".format(pending[0]["id"], pending[0]["position"])
            return {"ok": False, "state": "timeout", "reason": "timeout",
                    "lines": notice + _rejected_lines(loaded) + [tail]}
        time.sleep(min(interval, remaining))


def request_for_close(ctx, ident, record):
    """Request the close's job (task for ``close T``, suite for ``close M``) after a successful close."""
    if not active(ctx):
        return None
    if record.get("phase") == "milestone":
        kind, name = "suite", "-"
    else:
        kind, name = "task", ident
    try:
        return request_job(ctx, kind, name, record.get("commit"))
    except Exception as exc:  # a close that succeeded never fails because the request could not be queued
        return {"requested": False, "status": "unavailable", "kind": kind, "name": name,
                "commit": record.get("commit"), "reason": "{}: {}".format(type(exc).__name__, str(exc)[:200])}


def maybe_request_suite(ctx, hists=None):
    """Request a suite at HEAD when the delivery is otherwise current and L2 at HEAD is the only gap."""
    if not active(ctx):
        return None
    st = status(ctx, hists)
    if st.get("state") != "ok":
        return None
    if st.get("mode") != "verified":
        return None
    dv = st.get("delivery") or {}
    if dv.get("verdict") != "pending" or dv.get("empty"):
        return None
    if dv.get("error_count", 0) >= 2:
        return {"requested": False, "status": "error", "errors": dv.get("error_count"),
                "reason": dv.get("error") or "two errors", "kind": "suite", "name": "-", "commit": st.get("head")}
    if not st.get("head"):
        return None
    if hists is None:
        from ordexa import history
        hists = history.all_histories(ctx)
    from ordexa import milestone
    if not hists or any(h.state != "DONE" for h in hists.values()):
        return None
    if any(milestone.state(ctx, name, hists)[0] != "CLOSED" for name in milestone.names(ctx.ledger)):
        return None
    base = milestone.delivery(ctx, hists, l2=False)
    if not milestone.finished(base) or not base.startswith("DELIVERABLE"):
        return None
    return request_job(ctx, "suite", "-", st.get("head"))


def value_from_dir(folder):
    """The config value for ``init --verifier <dir>``: ``{"key": "SHA256:…", "dir": <absolute path>}``."""
    if not isinstance(folder, str) or not folder.strip():
        raise ValueError("no verifier folder given")
    base = Path(os.path.abspath(os.path.expanduser(folder)))
    if not _dir(base):
        raise ValueError("{} is not a folder".format(base))
    try:
        pub = _read(base / "verifier.pub", 65536).decode("utf-8")
        key = l2sign.fingerprint(pub)
    except Exception as exc:
        raise ValueError("{}/verifier.pub is missing or not an OpenSSH public key: {}".format(
            base, str(exc)[:120]))
    return {"key": key, "dir": str(base)}
