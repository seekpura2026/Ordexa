"""Background service management for the Linux container verifier (docs/design/P2d-alt.md §10).

``<base>/serve.pid`` is a 0644 JSON file: ``{"schema", "pid", "started_at", "base"}`` where ``base`` is the
resolved folder. Stdout/stderr of the background ``serve`` append to ``<base>/log/serve.out``. v1 is a
single-machine, single-user helper: no systemd, no Windows, no automatic restart.
"""
import json
import math
import os
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

from ordexa.verifier import heartbeat
from ordexa.verifier.container import AltPlaces, Refused

SCHEMA = "ordexa-verifier-service@1"
NAME = "serve.pid"
OUT = "serve.out"
CAP = 4096
MAX_PID = 2 ** 22
START_WAIT = 5.0
STOP_WAIT = 10.0


def _pid_file(base):
    return Path(base) / NAME


def _remove(base):
    try:
        os.unlink(str(_pid_file(base)))
        return True
    except OSError:
        return False


def _write(base, pid, started_at):
    path = _pid_file(base)
    temp = str(path) + ".tmp"
    data = {"schema": SCHEMA, "pid": pid, "started_at": started_at, "base": str(base)}
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n")
        os.chmod(temp, 0o644)
        os.replace(temp, str(path))
    except OSError:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def _read(base):
    """(entry, problem): a valid pid entry, (None, None) when absent, or (None, reason) when corrupt."""
    try:
        fd = os.open(str(_pid_file(base)), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None, None
    except OSError as exc:
        return None, "unreadable pid file: {}".format(exc.strerror or exc)
    try:
        info = os.fstat(fd)
        if not (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= CAP):
            return None, "pid file is not a regular file within {} bytes".format(CAP)
        raw = os.read(fd, CAP + 1)
    except OSError as exc:
        return None, "unreadable pid file: {}".format(exc.strerror or exc)
    finally:
        os.close(fd)
    if len(raw) > CAP:
        return None, "pid file is over {} bytes".format(CAP)
    try:
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, "malformed pid file"
    pid = value.get("pid") if isinstance(value, dict) else None
    started = value.get("started_at") if isinstance(value, dict) else None
    ok = (isinstance(value, dict) and value.get("schema") == SCHEMA
          and isinstance(pid, int) and not isinstance(pid, bool) and 1 < pid <= MAX_PID
          and isinstance(started, (int, float)) and not isinstance(started, bool)
          and math.isfinite(started) and abs(started) < 1e15
          and value.get("base") == str(base))
    if not ok:
        return None, "malformed pid file"
    return {"pid": pid, "started_at": started}, None


def _alive(pid):
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1 or pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        state = Path("/proc/{}/stat".format(pid)).read_text("utf-8", "replace").rsplit(")", 1)[1].split()[0]
        if state == "Z":
            return False
    except (OSError, IndexError):
        pass
    return True


def _cmdline(pid):
    """The process argv, [] when /proc shows no such process, or None when /proc is unavailable/unreadable."""
    if not os.path.isdir("/proc"):
        return None
    try:
        with open("/proc/{}/cmdline".format(pid), "rb") as handle:
            raw = handle.read(1 << 16)
    except PermissionError:
        return None
    except FileNotFoundError:
        return []
    except OSError:
        return None
    return [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]


def inspect(base):
    """A dict with state running/stale/stopped, pid, started_at and reason (read-only)."""
    base = Path(base).resolve()
    entry, problem = _read(base)
    if entry is None:
        return {"state": "stale" if problem else "stopped", "pid": None, "started_at": None,
                "reason": problem or "no pid file"}
    pid, started = entry["pid"], entry["started_at"]
    if not _alive(pid):
        return {"state": "stale", "pid": pid, "started_at": started,
                "reason": "pid {} is not running".format(pid)}
    cmd = _cmdline(pid)
    if cmd is not None and str(base) not in cmd:
        return {"state": "stale", "pid": pid, "started_at": started,
                "reason": "pid {} is not this base's serve".format(pid)}
    return {"state": "running", "pid": pid, "started_at": started, "reason": None}


def status_text(base):
    """One status line body: running/stale/not running with pid and pid-file path."""
    info, path = inspect(base), _pid_file(Path(base).resolve())
    if info["state"] == "running":
        age = heartbeat.age_text(max(0.0, time.time() - info["started_at"]))
        return "running (pid {}, started {}, pid file {})".format(info["pid"], age, path)
    if info["state"] == "stale":
        return "stale pid file ({}: {})".format(path, info["reason"])
    return "not running (no pid file)"


def _cli():
    return Path(__file__).resolve().parents[2] / "bin" / "ordexa-verifier-linux"


def start(base, out=None):
    """Start ``serve`` detached, record ``serve.pid``, and wait briefly for its heartbeat."""
    out = out or sys.stdout
    p = AltPlaces(base)
    base = p.base
    if not p.tools.is_file():
        raise Refused("{} is not an installed base (no tools.json)".format(base))
    info = inspect(base)
    if info["state"] == "running":
        print("already running (pid {}, base {})".format(info["pid"], base), file=out)
        return 0
    if info["state"] == "stale":
        _remove(base)
    if p.log.is_symlink() or (p.log.exists() and not p.log.is_dir()):
        raise Refused("{} is not a regular directory".format(p.log))
    p.log.mkdir(mode=0o755, exist_ok=True)
    log = p.log / OUT
    argv = [sys.executable, str(_cli()), "serve", "--base", str(base)]
    started_at = time.time()
    fd = os.open(str(log), os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o644)
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=fd, stderr=subprocess.STDOUT,
                                start_new_session=True, close_fds=True)
    finally:
        os.close(fd)
    try:
        _write(base, proc.pid, started_at)
    except OSError:
        proc.terminate()
        try:
            proc.wait(timeout=STOP_WAIT)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        raise
    deadline = time.monotonic() + START_WAIT
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            _remove(base)
            print("start: serve exited during startup (see {})".format(log), file=sys.stderr)
            return 1
        beat = heartbeat.read(base)
        if beat and not beat.get("error") and beat.get("pid") == proc.pid:
            break
        time.sleep(0.05)
    if proc.poll() is not None:
        _remove(base)
        print("start: serve exited during startup (see {})".format(log), file=sys.stderr)
        return 1
    print("started (pid {}, base {}, log {})".format(proc.pid, base, log), file=out)
    return 0


def stop(base, out=None, wait=None):
    """SIGTERM the recorded ``serve`` (SIGKILL after ``wait``), then remove ``serve.pid``."""
    out, wait = out or sys.stdout, STOP_WAIT if wait is None else wait
    base = Path(base).resolve()
    info = inspect(base)
    if info["state"] == "stopped":
        print("not running (no pid file)", file=out)
        return 0
    if info["state"] == "stale":
        _remove(base)
        print("not running (removed stale pid file: {})".format(info["reason"]), file=out)
        return 0
    pid = info["pid"]
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        _remove(base)
        print("not running (pid {} exited; removed stale pid file)".format(pid), file=out)
        return 0
    except OSError as exc:
        print("stop: cannot signal pid {}: {}".format(pid, exc), file=sys.stderr)
        return 1
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline and _alive(pid):
        time.sleep(0.05)
    killed = _alive(pid)
    if killed:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            killed = False
        except OSError as exc:
            print("stop: cannot kill pid {}: {}".format(pid, exc), file=sys.stderr)
            return 1
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and _alive(pid):
            time.sleep(0.05)
        if _alive(pid):
            print("stop: pid {} did not exit after SIGKILL".format(pid), file=sys.stderr)
            return 1
    _remove(base)
    print("stopped (pid {}{}, base {})".format(pid, " after SIGKILL" if killed else "", base), file=out)
    return 0
