"""The signer (design §4.2), run as ``ordexasign``: one envelope on stdin, one signed statement. It decides the outcome
(§3.3), applies the verdict rules for an audit from its own log and statements, redacts, writes with O_EXCL, signs
and logs (§3.4). It runs no git and no repository code."""
import base64
import hashlib
import json
import os
import subprocess
import sys

from ordexa import secrets
from ordexa.project import canonical
from ordexa.verifier import protocol, status
from ordexa.verifier.protocol import COMMIT, ID, Invalid

ENVELOPE_CAP = protocol.CAPS["message"] * 2 + 65536


def fingerprint(pub_text):
    """``SHA256:…`` of an OpenSSH public key line."""
    blob = base64.b64decode(pub_text.split()[1])
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode("ascii").rstrip("=")


def token_results(message):
    """{token: {"result", "nodes", "runs", "first"}} and the reasons of the failing ones (§3.3)."""
    out, reasons = {}, []
    hits = [str(h) for h in message.get("ini") or []]
    for token, repeat in sorted(message["tokens"].items()):
        entry = (message.get("report") or {}).get(token) or {"nodes": [], "runs": [], "first": "not run"}
        nodes, runs, first = [str(n) for n in entry["nodes"]], [str(r) for r in entry["runs"]], str(entry["first"])
        if hits:
            result, first = "failed", hits[0]
        elif not nodes:
            result = "missing"
        else:
            result = "passed" if len(runs) >= int(repeat) and all(r == "passed" for r in runs) else "failed"
        out[token] = {"result": result, "nodes": nodes, "runs": runs, "first": "" if result == "passed" else first}
        if result != "passed":
            reasons.append("{} {}: {}".format(token, nodes[0] if nodes else "not collected", first)[:300])
    return out, hits + [str(p) for p in message.get("problems") or []] + reasons


def logged(places):
    """The log's entries, parsed as data."""
    found = []
    text = places.logfile.read_text("utf-8", "replace") if places.logfile.exists() else ""
    for line in text.splitlines():
        try:
            entry = protocol.loads(line)
            if isinstance(entry, dict) and ID.match(entry.get("id") or ""):
                found.append(entry)
        except Invalid:
            continue
    return found


def own_statements(places, ids):
    """Our own statements for these IDs, each checked against its log line's sha256, in log order."""
    found = []
    for entry in logged(places):
        if entry["id"] in ids:
            try:
                data = (places.results / (entry["id"] + ".json")).read_bytes()
                if hashlib.sha256(data).hexdigest() == entry.get("sha256"):
                    found.append(protocol.loads(data.decode("utf-8")))
            except (OSError, Invalid, UnicodeDecodeError):
                continue
    return found


def decide(envelope, places):
    """The statement's outcome and its fields (§3.3-§3.5)."""
    ident, request = envelope["id"], envelope.get("request")
    good = isinstance(request, dict) and request.get("id") == ident
    out = {"schema": "ordexa/l2@1", "id": ident, "tree": None, "result_files": [], "tokens": {}, "reasons": []}
    out.update({k: request.get(k) if good else None for k in ("kind", "name", "commit", "key")})

    def error(reason):
        return dict(out, outcome="error", reasons=[str(reason)[:400]])
    if envelope.get("reason"):
        return error(envelope["reason"])
    try:
        protocol.check_request(request, ident)
    except Invalid as exc:
        return error("invalid request: {}".format(exc))
    if envelope.get("timed_out"):
        return error("timeout")
    if not isinstance(envelope.get("message"), str):
        return error("no message from the job (exit {})".format(envelope.get("exit")))
    try:
        message = protocol.loads(envelope["message"])
        if not isinstance(message, dict):
            raise Invalid("not an object")
    except Invalid as exc:
        return error("malformed message: {}".format(exc))
    if message.get("error"):
        return error(message["error"])
    if envelope.get("exit") != 0:
        return error("the job crashed or was killed (exit {})".format(envelope.get("exit")))
    if message.get("request") != request or message.get("commit") != request["commit"] or not COMMIT.match(
            str(message.get("tree"))) or message.get("key") != request["key"]:
        return error("the message does not match the request (request fields, commit, tree or key)")
    out.update(tree=message["tree"], result_files=[str(f) for f in message.get("result_files") or []])
    try:
        return decide_kind(out, message, places, error)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return error("malformed message: {}".format(type(exc).__name__))


def decide_kind(out, message, places, error):
    if out["kind"] == "audit":
        facts = {k: v for k, v in message["facts"].items() if isinstance(v, dict)}
        found = status.audit(own_statements(places, set(facts)), facts, out["key"], {
            k: {str(t): int(n) for t, n in v.items()} for k, v in message["live"].items()}, message.get("queued") or [])
        return dict(out, outcome="audited", **found)
    if not message["tokens"]:
        return dict(out, outcome="none", reasons=["no L2 needed: " + str(message.get("none") or "no tokens")])
    if not message.get("ini") and not (message.get("canary") or {}).get("ok"):
        return error("canary failed: {}".format((message.get("canary") or {}).get("detail")))
    tokens, reasons = token_results(message)
    env = message.get("env") or {}
    out.update(tokens=tokens, reasons=reasons, verifier={"python": env.get("version"), "pytest": env.get("pytest")})
    if out["kind"] == "task":
        return dict(out, outcome="pass" if not reasons else "fail")
    others = message.get("others") or {}
    bad = sorted(k for k, v in others.items() if v != "passed")
    return dict(out, outcome="ran", others_ok=not bad and not message.get("problems") and not message.get("ini"),
                reasons=reasons + ["untokenized {}: {}".format(k, others[k]) for k in bad[:20]])


def write(statement, places, tools):
    """Redact, create with O_EXCL, sign, log (§3.4)."""
    verifier = statement.setdefault("verifier", {})
    commit_file = places.verifier / "COMMIT"
    verifier.update(commit=commit_file.read_text("utf-8").strip() if commit_file.exists() else None,
                    key=fingerprint(places.pub.read_text("utf-8")))
    statement["time"] = protocol.now()
    data = canonical(secrets.redact_all(statement)).encode("utf-8")
    path = places.results / (statement["id"] + ".json")
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    subprocess.run([tools["ssh_keygen"], "-q", "-Y", "sign", "-f", str(places.key), "-n", protocol.NAMESPACE,
                    str(path)], check=True, capture_output=True, timeout=60, env={"PATH": "/usr/bin:/bin"})
    done = json.loads(data)
    line = canonical(dict({k: done.get(k) for k in ("id", "kind", "name", "commit", "key", "outcome", "time")},
                          sha256=hashlib.sha256(data).hexdigest()))
    fd = os.open(str(places.logfile), os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    return done


def main(places, stream=None):
    """``ordexa-verifier sign``: exit 0 when a statement was written and signed. Statements, signatures and the
    log are world-readable (§2), whatever umask the user switch gave."""
    os.umask(0o022)
    raw = (stream or sys.stdin.buffer).read(ENVELOPE_CAP + 1)
    try:
        if len(raw) > ENVELOPE_CAP:
            raise Invalid("envelope too large")
        envelope = protocol.loads(raw.decode("utf-8"))
        if not isinstance(envelope, dict) or not ID.match(str(envelope.get("id"))):
            raise Invalid("no valid id")
    except (Invalid, UnicodeDecodeError) as exc:
        print("sign: unusable envelope: {}".format(exc), file=sys.stderr)
        return 2
    tools = json.loads(places.tools.read_text("utf-8"))
    write(decide(envelope, places), places, tools)
    return 0
