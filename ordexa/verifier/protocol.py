"""The L2 protocol (design §3): names and caps, the limited JSON parser, git as the verifier calls it, the content
key, and ``request`` (§3.1). Standard library only; the request side uses the caller's own git."""
import errno
import hashlib
import json
import os
import re
import secrets
import subprocess
import tempfile
import time

from ordexa.project import canonical

ID = re.compile(r"^[0-9a-f]{32}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
TASK = re.compile(r"^T-\d{4}$")
KINDS = ("task", "suite", "audit")
CAPS = {"request": 4096, "bundle": 200 * 2 ** 20, "message": 5 * 2 ** 20}
NAMESPACE = "ordexa-l2@1"
EXCLUDED = ("HANDOFF.md", "plan/DELIVERY.md")
GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_NO_REPLACE_OBJECTS": "1"}
GIT_FLAGS = ["-c", "core.commitGraph=false", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
             "-c", "fetch.fsckObjects=true", "-c", "transfer.fsckObjects=true"]
DROP = "/Users/Shared/OrdexaVerifier"


class Invalid(ValueError):
    """Input that breaks the protocol's shape or limits."""


def loads(text):
    """Parse JSON with the limits of §3: no number longer than 20 digits, nesting at most 64, no NaN/Infinity;
    RecursionError is invalid."""
    def number(kind):
        def parse(raw):
            if len(raw.lstrip("-")) > 20:
                raise Invalid("a number longer than 20 digits")
            return kind(raw)
        return parse

    def constant(raw):
        raise Invalid("not JSON: " + raw)
    try:
        value = json.loads(text, parse_int=number(int), parse_float=number(float), parse_constant=constant)
    except RecursionError:
        raise Invalid("nesting too deep")
    except ValueError as exc:
        raise Invalid(str(exc)[:200])
    todo = [(value, 1)]
    while todo:
        item, depth = todo.pop()
        if depth > 64:
            raise Invalid("nesting deeper than 64")
        if isinstance(item, (dict, list)):
            todo += [(v, depth + 1) for v in (item.values() if isinstance(item, dict) else item)]
    return value


def check_request(value, ident=None):
    """The request's fields (§3.1), or Invalid. ``ident`` is the ID its file name carries."""
    if not isinstance(value, dict) or value.get("schema") != "ordexa/l2-request@1":
        raise Invalid("not an ordexa/l2-request@1 object")
    if set(value) != {"schema", "id", "kind", "name", "commit", "key"}:
        raise Invalid("fields must be schema, id, kind, name, commit, key")
    kind, name = value["kind"], value["name"]
    if not isinstance(value["id"], str) or not ID.match(value["id"]) or (ident and value["id"] != ident):
        raise Invalid("bad id")
    if kind not in KINDS or not isinstance(name, str) or not (TASK.match(name) if kind == "task" else name == "-"):
        raise Invalid("bad kind or name")
    for field in ("commit", "key"):
        if not isinstance(value[field], str) or not (COMMIT if field == "commit" else KEY).match(value[field]):
            raise Invalid("bad " + field)
    return value


KEY = re.compile(r"^[0-9a-f]{64}$")


def left_out(path):
    """The paths the content key leaves out, and so a job's checkout too (§0)."""
    return path.startswith(".ordexa/") or path in EXCLUDED


def _junit_relevant(config):
    """The runner-relevant config for a valid junit project, or None (no/invalid/non-junit config: old key)."""
    if isinstance(config, (str, bytes)):
        try:
            config = loads(config.decode("utf-8") if isinstance(config, bytes) else config)
        except (UnicodeDecodeError, Invalid):
            return None
    if not isinstance(config, dict) or config.get("runner") != "junit":
        return None
    from ordexa import runner
    from ordexa.errors import OrdexaError
    try:
        runner.validate_junit(config.get("junit"))
    except OrdexaError:
        return None
    return {"runner": "junit", "junit": config.get("junit")}


def key_of(ls_tree, config=None):
    """The content key (§0) from ``git ls-tree -r -z`` output: SHA-256 of the sorted entry rows, each followed by a
    NUL (a path may hold a newline, never a NUL), leaving out ``.ordexa/``, HANDOFF.md and plan/DELIVERY.md.

    For a valid ``runner: junit`` config (P3-3), the old kept rows gain one canonical hash of only
    ``{"runner": "junit", "junit": <value>}``: runner/junit changes alter the key while path, verifier,
    classes and other config fields do not. No config, invalid/non-junit config and ``runner: pytest`` keep the
    exact old key.
    """
    rows = [r for r in ls_tree.decode("utf-8", "surrogateescape").split("\0") if r]
    kept = sorted(r for r in rows if not left_out(r.split("\t", 1)[1]))
    parts = [r + "\0" for r in kept]
    relevant = _junit_relevant(config)
    if relevant is not None:
        parts.append(hashlib.sha256(canonical(relevant).encode("utf-8")).hexdigest() + "\0")
    return hashlib.sha256("".join(parts).encode("utf-8", "surrogateescape")).hexdigest()


class Git:
    """git as the verifier runs it: one binary, fixed flags and environment (§3.2)."""

    def __init__(self, path="git", hardened=True, env=None):
        self.argv = [path] + (GIT_FLAGS if hardened else [])
        self.env = dict(env if env is not None else os.environ, **(GIT_ENV if hardened else {}))

    def __call__(self, root, *args, check=True, data=None):
        done = subprocess.run(self.argv + list(args), cwd=str(root), input=data, capture_output=True,
                              env=self.env, timeout=600)
        if check and done.returncode:
            raise Invalid("git {}: {}".format(args[0], (done.stderr.decode("utf-8", "replace").strip().splitlines()
                                                         or ["failed"])[-1][:300]))
        return done.stdout if not done.returncode else None

    def text(self, root, *args):
        out = self(root, *args, check=False)
        return out.decode("utf-8", "replace").strip() if out is not None else None

    def key(self, root, commit):
        rows = self(root, "ls-tree", "-r", "-z", "--full-tree", commit)
        config = None
        for row in rows.decode("utf-8", "surrogateescape").split("\0"):
            if row and row.split("\t", 1)[1] == ".ordexa/config.json":
                meta = row.split("\t", 1)[0].split()
                if len(meta) == 3 and meta[1] == "blob":
                    raw = self(root, "cat-file", "blob", meta[2], check=False)
                    if raw is not None:
                        try:
                            config = loads(raw.decode("utf-8"))
                        except (UnicodeDecodeError, Invalid):
                            config = None
                break
        return key_of(rows, config)


def drop_folder():
    """The drop folder the builder side writes: ``$ORDEXA_VERIFIER_DIR`` or the fixed one (§2)."""
    return os.environ.get("ORDEXA_VERIFIER_DIR") or DROP


def put(folder, name, data):
    """Write ``folder/name`` as ``<name>.part`` (created new, never through a link), then rename (§3.1)."""
    part = os.path.join(folder, name + ".part")
    try:
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    except OSError as exc:  # an OSError still, so callers handle it as any write failure
        message = "cannot create {} ({})".format(part, exc.strerror)
        if exc.errno == errno.EEXIST:
            message += ": a file or link of that name may already be there; nothing was written through it"
        raise type(exc)(exc.errno, message)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    os.rename(part, os.path.join(folder, name))


def request(repo, kind, name, commit, queue=None):
    """``ordexa-verifier request <repo> <kind> <name> <commit>`` (§3.1): bundle one ref, queue it; returns the
    request. Uses the caller's git."""
    git = Git(hardened=False)
    full = git.text(repo, "rev-parse", "--verify", "--quiet", commit + "^{commit}")
    if not full or not COMMIT.match(full):
        raise Invalid("{} is not a commit in {} (SHA-1 repositories only)".format(commit, repo))
    value = {"schema": "ordexa/l2-request@1", "id": secrets.token_hex(16), "kind": kind, "name": name,
             "commit": full, "key": git.key(repo, full)}
    check_request(value)
    ref = "refs/ordexa/l2/" + value["id"]
    queue = queue or os.path.join(drop_folder(), "queue")
    scratch = tempfile.mkdtemp(prefix="ordexa-l2-")
    try:
        git(repo, "update-ref", ref, full)
        try:
            git(repo, "bundle", "create", os.path.join(scratch, "b"), ref)
        finally:
            git(repo, "update-ref", "-d", ref, check=False)
        with open(os.path.join(scratch, "b"), "rb") as handle:
            put(queue, value["id"] + ".bundle", handle.read())
        put(queue, value["id"] + ".json", canonical(value).encode("utf-8"))
    finally:
        for left in os.listdir(scratch):
            os.unlink(os.path.join(scratch, left))
        os.rmdir(scratch)
    return value


def ascii_text(text):
    """Printable ASCII only; everything else escaped (§3.4)."""
    return "".join(c if 32 <= ord(c) < 127 else "\\x{:02x}".format(ord(c)) if ord(c) < 256 else
                   "\\u{:04x}".format(ord(c)) for c in str(text))


def now():
    return int(time.time())
