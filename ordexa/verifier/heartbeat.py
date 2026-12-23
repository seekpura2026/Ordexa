"""The Linux verifier's heartbeat file (docs/design/P2d-alt.md): schema, atomic write, safe read and summary.

The file records the last ``serve`` loop tick and is evidence of recent activity, not proof the process is alive.
"""
import json
import os
import stat
import time

SCHEMA = "ordexa-verifier-heartbeat@1"
STATES = ("serving", "idle", "stopped", "once_done")
CAP = 4096


def age_text(seconds):
    seconds = max(0, int(seconds))
    if seconds < 120:
        return "{}s ago".format(seconds)
    if seconds < 7200:
        return "{}m ago".format(seconds // 60)
    if seconds < 172800:
        return "{}h ago".format(seconds // 3600)
    return "{}d ago".format(seconds // 86400)


def write(base, state, processed, last_id):
    """Atomically write ``<base>/heartbeat`` (0644); return the OSError to note, or None."""
    data = {"schema": SCHEMA, "pid": os.getpid(), "state": state, "updated": time.time(),
            "processed": processed, "last_id": last_id}
    path = os.path.join(str(base), "heartbeat")
    temp = path + ".tmp"
    try:
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n")
        os.chmod(temp, 0o644)
        os.replace(temp, path)
    except OSError as exc:
        try:
            os.unlink(temp)
        except OSError:
            pass
        return exc
    return None


def read(base):
    """Read ``<base>/heartbeat``: summary dict, ``{"error": reason}`` or None when absent. Never raises."""
    path = os.path.join(str(base), "heartbeat")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return {"error": "unreadable: {}".format(str(exc)[:120])}
    try:
        info = os.fstat(fd)
        if not (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= CAP):
            return {"error": "not a regular file within {} bytes".format(CAP)}
        raw = os.read(fd, CAP + 1)
    except OSError as exc:
        return {"error": "unreadable: {}".format(str(exc)[:120])}
    finally:
        os.close(fd)
    if len(raw) > CAP:
        return {"error": "over {} bytes".format(CAP)}
    try:
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        return {"error": "invalid JSON: {}".format(str(exc)[:120])}
    updated = value.get("updated") if isinstance(value, dict) else None
    ok = (isinstance(value, dict) and value.get("schema") == SCHEMA and value.get("state") in STATES
          and isinstance(value.get("pid"), int) and not isinstance(value.get("pid"), bool)
          and isinstance(value.get("processed"), int) and not isinstance(value.get("processed"), bool)
          and value.get("processed") >= 0
          and isinstance(updated, (int, float)) and not isinstance(updated, bool)
          and updated == updated and abs(updated) < 1e15
          and (value.get("last_id") is None or isinstance(value.get("last_id"), str)))
    if not ok:
        return {"error": "malformed heartbeat fields"}
    now = time.time()
    return {"schema": SCHEMA, "pid": value["pid"], "state": value["state"], "updated": updated,
            "age": max(0, int(now - updated)), "processed": value["processed"], "last_id": value["last_id"]}


def text(summary):
    """Summary text after ``heartbeat``: ``none``, ``malformed (reason)`` or ``state age (pid ..)``."""
    if summary is None:
        return "none"
    if summary.get("error"):
        return "malformed ({})".format(summary["error"])
    return "{} {} (pid {}, processed {}, last_id {})".format(
        summary["state"], age_text(summary["age"]), summary["pid"], summary["processed"],
        summary["last_id"] or "-")
