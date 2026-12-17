"""The supervisor (design §4.1), root, started by launchd: start-up recovery, the hardened pick, the drop rules,
the pre-job check, the run, the cleanup, the signer run, the heartbeat, the halted state. It never parses a bundle or
a job message beyond size and shape. Root-only actions go through ``Host``; the harness replaces it."""
import json
import os
import pwd
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from ordexa.project import canonical
from ordexa.verifier import protocol
from ordexa.verifier.job import read_plain
from ordexa.verifier.protocol import CAPS, ID, Invalid

BIN = Path(__file__).resolve().parent.parent.parent / "bin" / "ordexa-verifier"
TIMEOUT = {"task": 15 * 60, "suite": 60 * 60, "audit": 15 * 60}
SHARED = ("/private/tmp", "/private/var/tmp", "/Users/Shared", "/Library/Caches")
JOB_LOG = 2 ** 20


class Host:
    """Root-only actions: the user switch, pgrep/pkill -U, launchctl, crontab, removing another user's files."""

    def __init__(self, tools):
        self.tools = tools

    def run(self, argv):
        return subprocess.run(argv, capture_output=True, text=True, timeout=120, env={"PATH": "/usr/bin:/bin"})

    def ids(self, user):
        entry = pwd.getpwnam(user)
        return entry.pw_uid, entry.pw_gid

    def as_user(self, user):
        uid, gid = self.ids(user)
        return {"user": uid, "group": gid, "extra_groups": [], "umask": 0o077}

    def chown(self, path, user):
        os.chown(str(path), *self.ids(user))

    def procs(self, user):
        return self.run(["/usr/bin/pgrep", "-U", user]).stdout.split()

    def cleanup(self, user):
        """§4.1 step 5 up to the run folder; a reason to halt, or None."""
        uid = self.ids(user)[0]
        self.run(["/bin/launchctl", "bootout", "user/{}".format(uid)])
        self.run(["/usr/bin/crontab", "-r", "-u", user])
        for _round in range(50):
            if not self.procs(user):
                break
            self.run(["/usr/bin/pkill", "-9", "-U", user])
            time.sleep(0.1)
        else:
            return "processes of {} survive 50 rounds of pkill".format(user)
        self.run(["/bin/launchctl", "bootout", "user/{}".format(uid)])
        for folder in SHARED:
            self.run(["/usr/bin/find", folder, "-xdev", "-user", user, "-delete"])
        for folder in (self.tools["user_dir"], self.tools["user_temp"]):
            self.run(["/usr/bin/find", folder, "-mindepth", "1", "-delete"])
        return None


class Harness(Host):
    """The single-user harness: everything runs as the current user; root-only actions are recorded, not run
    (NOT_RUN)."""

    def __init__(self, tools):
        super().__init__(tools)
        self.not_run = []

    def ids(self, user):
        return os.getuid(), os.getgid()

    def as_user(self, user):
        return {"umask": 0o077}

    def chown(self, path, user):
        pass

    def procs(self, user):
        self.not_run.append("pgrep -U " + user)
        return []

    def cleanup(self, user):
        self.not_run.append("cleanup " + user)
        return None


class Supervisor:
    def __init__(self, places, host=None):
        self.places = places
        self.tools = json.loads(places.tools.read_text("utf-8"))
        self.host = host or Host(self.tools)
        self.current, self.halted = None, None
        commit = places.verifier / "COMMIT"
        self.commit = commit.read_text("utf-8").strip() if commit.exists() else None

    def child(self, sub):
        return [self.tools["python"], "-I", "-B", str(BIN), sub] + (
            ["--base", str(self.places.base)] if self.places.base else [])

    def note(self, line):
        with open(str(self.places.work / "supervisor.log"), "a", encoding="utf-8") as handle:
            handle.write("{} {}\n".format(protocol.now(), protocol.ascii_text(line)[:400]))

    def heartbeat(self):
        queued = len([n for n in os.listdir(str(self.places.queue)) if n.endswith(".json")])
        temp = self.places.status / ".heartbeat"
        temp.write_text(canonical({"time": protocol.now(), "queued": queued, "current": self.current,
                                   "halted": self.halted, "verifier": self.commit}), "utf-8")
        os.chmod(str(temp), 0o644)
        os.replace(str(temp), str(self.places.heartbeat))

    def logged(self):
        """(IDs in the log, (kind, name, commit) with a non-error statement)."""
        ids, done = set(), set()
        log = self.places.logfile
        for line in log.read_text("utf-8", "replace").splitlines() if log.exists() else ():
            try:
                entry = protocol.loads(line)
                ids.add(entry["id"])
                if entry["outcome"] != "error":
                    done.add((entry["kind"], entry["name"] if entry["kind"] == "task" else "-", entry["commit"]))
            except (Invalid, KeyError, TypeError):
                continue
        return ids, done

    def startup(self):
        """§4.1 step 1: whatever a restart left is cleaned up and signed ``error``."""
        ids, _done = self.logged()
        for ident in sorted({n for f in (self.places.work, self.places.run) for n in os.listdir(str(f))
                             if ID.match(n)}):
            self.clean(ident)
            request = None
            try:
                request = protocol.loads((self.places.work / ident / "request.json").read_text("utf-8"))
            except (OSError, Invalid):
                pass
            if ident not in ids:
                self.sign(ident, {"request": request, "reason": "supervisor restarted"})
            shutil.rmtree(str(self.places.work / ident), ignore_errors=True)

    def pick(self):
        """§4.1 step 2: (ID, request or None, reason or None) of the oldest queued request, or None."""
        queue = self.places.queue
        names = []
        for name in os.listdir(str(queue)):
            if name.endswith(".json") and ID.match(name[:-5]):
                try:
                    names.append((os.lstat(str(queue / name)).st_mtime_ns, name[:-5]))
                except OSError:
                    continue
        if not names:
            return None
        ident = min(names)[1]
        work = self.places.work / ident
        request, reason = None, None
        try:
            os.mkdir(str(work), 0o700)
        except OSError:
            reason = "dropped"
        if reason is None:
            try:
                raw = read_plain(queue / (ident + ".json"), CAPS["request"])
                request = protocol.check_request(protocol.loads(raw.decode("utf-8")), ident)
                (work / "request.json").write_bytes(raw)
                self.copy(queue / (ident + ".bundle"), work / "bundle")
            except (OSError, Invalid, UnicodeDecodeError) as exc:
                reason = "invalid request: {}".format(getattr(exc, "strerror", None) or exc)
        for suffix in (".json", ".bundle"):
            try:
                os.unlink(str(queue / (ident + suffix)))
            except OSError:
                pass
        return ident, request, reason

    def copy(self, source, target):
        """Copy from a descriptor opened without following links into a new root-made file (never chown, chmod or
        reuse a queue file)."""
        fd = os.open(str(source), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if not (info.st_mode & 0o170000 == 0o100000 and info.st_nlink == 1 and info.st_size <= CAPS["bundle"]):
                raise Invalid("the bundle is not a regular file with one link within the cap")
            out = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            size = 0
            with os.fdopen(out, "wb") as handle:
                while True:
                    chunk = os.read(fd, 1 << 20)
                    size += len(chunk)
                    if size > CAPS["bundle"]:
                        raise Invalid("the bundle is over the cap")
                    if not chunk:
                        break
                    handle.write(chunk)
        finally:
            os.close(fd)

    def dropped(self, ident, request):
        """§4.1 step 2's drop rules: an ID already logged; a task or suite whose (kind, name, commit) already has a
        non-error statement. Another commit with the same key always runs (its ledger may ask for more). Audits are
        never dropped."""
        ids, done = self.logged()
        if ident in ids:
            return "the ID is already in the log"
        if request and request["kind"] != "audit" and (request["kind"], request["name"], request["commit"]) in done:
            return "a non-error statement exists for {} {} at this commit".format(request["kind"], request["name"])
        return None

    def prepare(self, ident, request):
        """§4.1 step 3: no process of ordexarun; the run folder with home/, tmp/, the bundle and the request."""
        if self.host.procs("ordexarun"):
            self.halted = "ordexarun has processes before a job"
            return None
        folder = self.places.run / ident
        for path in (folder, folder / "home", folder / "tmp"):
            os.mkdir(str(path), 0o700)
            self.host.chown(path, "ordexarun")
        for name, data in ((ident + ".bundle", None), ("request.json", canonical(request).encode("utf-8"))):
            fd = os.open(str(folder / name), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as handle:
                if data is None:
                    with open(str(self.places.work / ident / "bundle"), "rb") as source:
                        shutil.copyfileobj(source, handle)
                else:
                    handle.write(data)
            self.host.chown(folder / name, "ordexarun")
        return folder

    def run_job(self, ident, request, folder):
        """§4.1 step 4: (message bytes or None, timed out, exit code, reason or None)."""
        read, write = os.pipe()
        env = {"HOME": str(folder / "home"), "TMPDIR": str(folder / "tmp"), "PATH": "/usr/bin:/bin",
               "LANG": "en_US.UTF-8", "PYTHONNOUSERSITE": "1", "PLAYWRIGHT_BROWSERS_PATH": str(self.places.browsers)}
        chunks, timed_out = [], False
        with open(str(self.places.work / ident / "job.log"), "wb") as log:
            proc = subprocess.Popen(self.child("job") + [str(folder), "--fd", str(write)], stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=str(folder),
                                    start_new_session=True, pass_fds=(write,), **self.host.as_user("ordexarun"))
            os.close(write)
            readers = [threading.Thread(target=_drain, args=(read, chunks, CAPS["message"] + 1), daemon=True),
                       threading.Thread(target=_capped, args=(proc.stdout, log), daemon=True)]
            for thread in readers:
                thread.start()
            try:
                proc.wait(timeout=TIMEOUT[request["kind"]])
            except subprocess.TimeoutExpired:
                timed_out = True
            try:
                os.killpg(proc.pid, signal.SIGKILL)  # the job's session: whatever it left behind
            except OSError:
                pass
            proc.wait()
            for thread in readers:
                thread.join(10)
            proc.stdout.close()
        os.close(read)
        data = b"".join(chunks)
        return data, timed_out, proc.returncode, "the job message is over 5 MB" if len(data) > CAPS[
            "message"] else None

    def clean(self, ident):
        """§4.1 step 5; a cleanup that cannot finish halts."""
        reason = self.host.cleanup("ordexarun")
        if reason:
            self.halted = reason
        shutil.rmtree(str(self.places.run / ident), ignore_errors=True)

    def sign(self, ident, envelope):
        """§4.1 step 6: the signer as ordexasign; a hang or crash skips the request (noted in work/)."""
        home = self.places.run / ("sign-" + ident)
        shutil.rmtree(str(home), ignore_errors=True)
        os.mkdir(str(home), 0o755)
        try:
            done = subprocess.run(self.child("sign"), input=canonical(dict(envelope, id=ident)).encode("utf-8"),
                                  capture_output=True, timeout=120, cwd=str(home), start_new_session=True,
                                  env={"HOME": str(home), "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"},
                                  **self.host.as_user("ordexasign"))
            if done.returncode:
                self.note("{}: the signer failed ({}): {}".format(ident, done.returncode, done.stderr[-300:]))
        except subprocess.TimeoutExpired:
            self.note("{}: the signer hung; skipped".format(ident))
        finally:
            shutil.rmtree(str(home), ignore_errors=True)

    def once(self):
        """One request through steps 2-7; False when the queue is empty or the supervisor is halted."""
        picked = None if self.halted else self.pick()
        if picked is None:
            return False
        ident, request, reason = picked
        why = self.dropped(ident, request) if reason != "dropped" else reason
        if why:
            self.note("{}: dropped: {}".format(ident, why))
            if reason != "dropped":
                shutil.rmtree(str(self.places.work / ident), ignore_errors=True)
            return True
        self.current = {k: (request or {}).get(k) for k in ("id", "kind", "name", "commit")}
        envelope = {"request": request, "reason": reason}
        if reason is None:
            folder = self.prepare(ident, request)
            if folder is None:
                return False  # halted: work/<id> stays; a restart signs it error
            try:
                message, timed_out, code, reason = self.run_job(ident, request, folder)
            finally:
                self.clean(ident)
            envelope.update(message=message.decode("utf-8", "replace") if message and not reason else None,
                            timed_out=timed_out, exit=code, reason=reason)
        self.sign(ident, envelope)
        shutil.rmtree(str(self.places.work / ident), ignore_errors=True)
        self.current = None
        return True

    def drain(self):
        """Start-up recovery, then every queued request (the harness and ``supervise --once``)."""
        self.startup()
        while self.once():
            self.heartbeat()
        self.heartbeat()

    def loop(self):
        self.startup()

        def beat():
            while True:
                try:
                    self.heartbeat()
                except OSError:
                    pass
                time.sleep(10)
        threading.Thread(target=beat, daemon=True).start()
        while True:
            if not self.once():
                time.sleep(2)


def _drain(fd, chunks, cap):
    size = 0
    while True:
        chunk = os.read(fd, 1 << 16)
        if not chunk:
            return
        if size <= cap:
            chunks.append(chunk)
        size += len(chunk)


def _capped(stream, log):
    size = 0
    for chunk in iter(lambda: stream.read(1 << 16), b""):
        if size < JOB_LOG:
            log.write(chunk[:JOB_LOG - size])
        size += len(chunk)
