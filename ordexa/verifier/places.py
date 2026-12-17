"""Places, owners, modes (design §2): one table for ``install`` (create, then check on disk) and for the access
computation the tests run. Every path comes from one ``Places`` object, so the single-user harness can move them all
under a temporary folder."""
import os
import stat
import subprocess
from pathlib import Path

USERS = ("ordexarun", "ordexasign")
LABEL = "com.ordexa.verifier"
# attribute, owner, mode, kind: d (directory), f (file), tree (root-owned, nothing group- or other-writable below),
# D and F (templates the access test uses: one job's folder, one statement)
TABLE = (("lib", "root", 0o755, "d"), ("verifier", "root", 0o755, "tree"), ("venv", "root", 0o755, "tree"),
         ("browsers", "root", 0o755, "tree"), ("pub", "root", 0o644, "f"), ("allowed", "root", 0o644, "f"),
         ("tools", "root", 0o644, "f"), ("plist", "root", 0o644, "f"), ("var", "root", 0o711, "d"),
         ("work", "root", 0o700, "d"), ("run", "root", 0o711, "d"), ("sign", "ordexasign", 0o700, "d"),
         ("key", "ordexasign", 0o600, "f"), ("drop", "root", 0o755, "d"), ("queue", "root", 0o1777, "d"),
         ("results", "ordexasign", 0o755, "d"), ("log", "ordexasign", 0o755, "d"),
         ("logfile", "ordexasign", 0o644, "f"), ("status", "root", 0o755, "d"),
         ("run_id", "ordexarun", 0o700, "D"), ("statement", "ordexasign", 0o644, "F"))


class Places:
    """Every path of §2. ``base`` moves them all (the single-user harness); the installed verifier uses none."""

    def __init__(self, base=None):
        top = Path(base) if base else Path("/")
        self.base = base
        self.lib = top / "Library" / "Ordexa"
        self.var = top / "var" / "ordexa" if base else Path("/var/ordexa")
        self.drop = top / "Users" / "Shared" / "OrdexaVerifier"
        self.plist = top / "Library" / "LaunchDaemons" / (LABEL + ".plist")
        self.verifier, self.venv, self.browsers = self.lib / "verifier", self.lib / "venv", self.lib / "browsers"
        self.pub, self.allowed, self.tools = self.lib / "verifier.pub", self.lib / "allowed_signers", \
            self.lib / "tools.json"
        self.work, self.run, self.sign = self.var / "work", self.var / "run", self.var / "sign"
        self.key = self.sign / "id_ed25519"
        self.queue, self.results, self.log, self.status = (self.drop / n for n in ("queue", "results", "log",
                                                                                     "status"))
        self.logfile, self.heartbeat = self.log / "results.log", self.status / "heartbeat"
        self.run_id, self.statement = self.run / "<id>", self.results / "<id>.json"

    def rows(self, templates=False):
        """(path, owner, mode, kind) for every place, parents first."""
        return [(getattr(self, a), o, m, k) for a, o, m, k in TABLE if templates or k not in "DF"]


def _bits(row, who):
    """The rwx bits ``who`` (user, groups) gets on a row; root gets all."""
    _path, owner, mode, _kind = row
    user, groups = who
    if user == "root":
        return 7
    if user == owner:
        return (mode >> 6) & 7
    return (mode >> 3) & 7 if (owner if owner != "root" else "wheel") in groups else mode & 7


def access(places, who):
    """{path: set of "t" (traverse), "r" (read), "w" (write, or create inside a folder)} for one account, from
    owners and modes alone. Places outside the table (``/Library``, ``/var``, ``/Users/Shared``) are taken as
    traversable."""
    rows = places.rows(templates=True)
    found = {}
    for row in rows:
        path, kind = row[0], row[3]
        parent = next((r for r in reversed(rows) if r[0] in path.parents and r[3] not in "fF"), None)
        reach = parent is None or "t" in found[parent[0]]
        bits = _bits(row, who)
        file = kind in "fF"
        found[path] = {flag for flag, ok in (("t", not file and bits & 1), ("r", bits & 4), (
            "w", bits & 2 and (file or bits & 1))) if ok and reach}
    return found


def create(places, ids):
    """Make every folder of the table with its owner and mode (idempotent). ``ids``: owner -> (uid, gid). A place
    that exists as a link, as no folder, or owned by anyone but root or its owner (the drop folder's parent is
    world-writable) is refused: ValueError, nothing is changed through it."""
    for path, owner, mode, kind in places.rows():
        if kind in ("d", "tree"):
            try:
                info = os.lstat(str(path))
                if not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, ids[owner][0]):
                    raise ValueError("{} exists and is not a folder of root or {}: remove it first".format(path,
                                                                                                         owner))
            except FileNotFoundError:
                path.mkdir(parents=True)
            os.chown(str(path), *ids[owner], follow_symlinks=False)
            os.chmod(str(path), mode, follow_symlinks=False)


def check(places, ids, acl=True):
    """Problems of every place on disk against the table (§2): owner, group, mode, no symlink, no ACL entry; below
    a ``tree`` place every entry belongs to root's id and nothing is group- or other-writable."""
    problems = []
    for path, owner, mode, kind in places.rows():
        try:
            info = os.lstat(str(path))
        except OSError as exc:
            problems.append("{}: {}".format(path, exc.strerror))
            continue
        uid, gid = ids[owner]
        want = (stat.S_IFDIR if kind != "f" else stat.S_IFREG) | mode
        if (info.st_uid, info.st_gid, info.st_mode & (0o170000 | 0o7777)) != (uid, gid, want):
            problems.append("{}: owner {}:{} mode {:o}, want {}:{} {:o}".format(
                path, info.st_uid, info.st_gid, info.st_mode, uid, gid, want))
        if acl and len(subprocess.run(["/bin/ls", "-lde", str(path)], capture_output=True, text=True,
                                      env={"PATH": "/usr/bin:/bin"}).stdout.strip().splitlines()) > 1:
            problems.append("{}: has ACL entries".format(path))
        for top, dirs, files in os.walk(str(path)) if kind == "tree" else ():
            for name in dirs + files:
                entry = os.lstat(os.path.join(top, name))
                if entry.st_uid != uid or (not stat.S_ISLNK(entry.st_mode) and entry.st_mode & 0o022):
                    problems.append("{}: owner {} mode {:o}".format(os.path.join(top, name), entry.st_uid,
                                                                     entry.st_mode))
    return problems
