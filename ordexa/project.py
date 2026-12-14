"""Project configuration, the write lock, digests and the rule catalogue."""
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

from ordexa import VERSION
from ordexa.errors import OrdexaError
from ordexa.util import paths

TOOL_ROOT = Path(__file__).resolve().parent.parent
LOCK = ".ordexa/lock"
DEFAULT_MODULE = "project"


def canonical(value):
    """Deterministic JSON text used for every digest."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(text):
    """sha256 hex digest of a text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compat_range(version=VERSION):
    """Compatible range locked by ``init``: same minor series, at least this patch."""
    major, minor, _patch = version.split(".")
    return {"series": "{}.{}.x".format(major, minor), "min": version}


def compatible(config, version=VERSION):
    """True when ``version`` lies in the range locked in the project config."""
    lock = config.get("ordexa", {})
    series = lock.get("series", "")
    if not series.endswith(".x") or not version.startswith(series[:-1]):
        return False
    as_tuple = [int(x) for x in version.split(".")]
    return as_tuple >= [int(x) for x in lock.get("min", "0.0.0").split(".")]


def load_config(root):
    """Read ``.ordexa/config.json``."""
    try:
        return json.loads(paths.read_text(root, paths.CONFIG))
    except ValueError as exc:
        raise OrdexaError("I01", str(paths.CONFIG), "config is not valid JSON: {}".format(exc))


def save_config(root, config):
    """Write ``.ordexa/config.json`` (pretty, stable key order)."""
    text = json.dumps(config, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    paths.write_text(root, paths.CONFIG, text)


def require_root(cwd):
    """Return the project root or raise S01 with the fix ``ordexa init``."""
    root = paths.find_root(cwd)
    if root is None:
        raise OrdexaError("S01", str(cwd), "not an Ordexa project (no .ordexa/config.json here or above)")
    return root


class WriteLock:
    """Exclusive project lock: an O_EXCL lock file, portable to every platform."""

    def __init__(self, root):
        self.path = paths.contained(root, LOCK)

    def __enter__(self):
        try:
            fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise OrdexaError("S02", LOCK, "another ordexa command holds the project lock")
        with os.fdopen(fd, "w") as handle:
            handle.write("{} {}\n".format(os.getpid(), int(time.time())))
        return self

    def __exit__(self, *_exc):
        if self.path.exists():
            self.path.unlink()


def git(root, *args):
    """Run git without a shell; return stdout or None when git or the repo is missing."""
    try:
        done = subprocess.run(["git"] + list(args), cwd=str(root), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


_RULES = None


def rules():
    """The rule catalogue ``rules.json`` as a dict keyed by code."""
    global _RULES
    if _RULES is None:
        with open(str(TOOL_ROOT / "rules.json"), encoding="utf-8") as handle:
            data = json.load(handle)
        _RULES = {rule["id"]: rule for rule in data["rules"]}
    return _RULES
