"""P2d-alt: the Linux container L2 verifier (docs/design/P2d-alt.md). Pure layout, dry-run and queue checks always
run; real-Docker end-to-end cases are skipped with NOT_RUN when no usable Docker is found (set ORDEXA_DOCKER)."""
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from support import GIT_ENV, REPO

sys.path.insert(0, str(REPO))

from ordexa.verifier import container, protocol, service  # noqa: E402
from ordexa.verifier.protocol import Invalid  # noqa: E402

GIT = shutil.which("git") or "git"
SSH_KEYGEN = shutil.which("ssh-keygen")


def _docker_works(cmd):
    try:
        done = subprocess.run(cmd + ["version", "--format", "{{.Server.Version}}"], capture_output=True,
                              text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def _find_docker():
    raw = os.environ.get("ORDEXA_DOCKER")
    choices = ([shlex.split(raw)] if raw else []) + [["docker"], ["sudo", "-n", "docker"]]
    for cmd in choices:
        if _docker_works(cmd):
            return cmd
    return None


DOCKER = _find_docker()
HAS_DOCKER = DOCKER is not None and SSH_KEYGEN is not None
DOCKER_STRING = " ".join(shlex.quote(x) for x in DOCKER) if DOCKER else ""
NEEDS_DOCKER = unittest.skipUnless(HAS_DOCKER, "NOT_RUN: no usable Docker/ssh-keygen (set ORDEXA_DOCKER)")
CLI = REPO / "bin" / "ordexa-verifier-linux"

SAMPLE = {
    ".ordexa/config.json": "{}\n",
    ".ordexa/ledger/project/requirement.jsonl": '{"id":"R-0001","statement":"add adds","priority":"MUST"}\n',
    ".ordexa/ledger/project/scenario.jsonl": '{"id":"SC-0001","token":"SC_0001","requirement":"R-0001"}\n'
                                             '{"id":"SC-0002","token":"SC_0002","requirement":"R-0001"}\n',
    ".ordexa/ledger/project/task.jsonl": '{"id":"T-0001","scenarios":["SC-0001"],"write_scope":["src/"]}\n'
                                         '{"id":"T-0002","scenarios":["SC-0002"],"write_scope":["src/"]}\n',
    "pytest.ini": "[pytest]\npythonpath = src\n",
    "src/sample.py": "def add(a, b):\n    return a + b\n",
    "tests/test_sample.py": "from sample import add\n\n\ndef test_adds__SC_0001():\n    assert add(2, 3) == 5\n"
                            "\n\ndef test_fails__SC_0002():\n    assert add(2, 2) == 5\n",
}
R3 = ["passed"] * 3
BROWSER_TEST = """import os

from playwright.sync_api import sync_playwright
from sample import add


def test_browser__SC_0001():
    assert add(2, 3) == 5
    executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE", "/usr/bin/chromium")
    assert os.path.isfile(executable), executable
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable, headless=True,
                                     args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
            assert browser.version
            page = browser.new_page()
            page.set_content("<h1 id='msg'>Ordexa L2 browser</h1>")
            assert page.inner_text("#msg") == "Ordexa L2 browser"
            page.goto("data:text/html,<p id='d'>browser-e2e-ok</p>")
            assert page.inner_text("#d") == "browser-e2e-ok"
        finally:
            browser.close()
"""


def git(folder, *args):
    done = subprocess.run([GIT, "-C", str(folder)] + list(args), capture_output=True, text=True,
                          env=dict(os.environ, **GIT_ENV))
    if done.returncode:
        raise AssertionError("git {} failed: {}".format(" ".join(args), done.stderr))
    return done.stdout.strip()


def write_files(folder, files):
    for rel, text in files.items():
        path = Path(folder) / rel
        if text is None:
            if path.exists() or path.is_symlink():
                path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")


def make_project(folder, files=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    write_files(folder, dict(SAMPLE, **(files or {})))
    git(folder, "init", "-q")
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", "initial")
    return git(folder, "rev-parse", "HEAD")


def commit(folder, files, message="change"):
    write_files(folder, files)
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "--allow-empty", "-m", message)
    return git(folder, "rev-parse", "HEAD")


def gone(pid):
    """True when ``pid`` is gone or a zombie (not a live serve)."""
    try:
        raw = Path("/proc/{}/stat".format(pid)).read_text("utf-8", "replace")
        if raw.rsplit(")", 1)[1].split()[0] in ("Z", "X"):
            return True
    except (OSError, IndexError):
        pass
    try:
        os.kill(pid, 0)
        return False
    except OSError:
        return True


def verify_sig(base, ident):
    base = Path(base)
    path = base / "results" / (ident + ".json")
    sig = Path(str(path) + ".sig")
    if not path.is_file() or not sig.is_file():
        raise AssertionError("statement or signature is missing for {}".format(ident))
    with open(str(path), "rb") as handle:
        done = subprocess.run([SSH_KEYGEN, "-Y", "verify", "-f", str(base / "allowed_signers"),
                               "-I", "ordexa-verifier", "-n", protocol.NAMESPACE, "-s", str(sig)],
                              stdin=handle, capture_output=True, text=True)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(path.read_text("utf-8"))


def minimal_base(base):
    p = container.AltPlaces(base)
    for name, mode in (("queue", 0o1777), ("results", 0o755), ("log", 0o755), ("keys", 0o700),
                       ("code", 0o755), ("work", 0o700)):
        path = p.base / name
        path.mkdir(parents=True, exist_ok=True)
        os.chmod(str(path), mode)
    subprocess.run([SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", "ordexa-verifier", "-f", str(p.key)],
                   check=True)
    pub = Path(str(p.key) + ".pub").read_text("utf-8").strip()
    p.pub.write_text(pub + "\n", "utf-8")
    p.allowed.write_text('ordexa-verifier namespaces="{}" {}\n'.format(protocol.NAMESPACE,
                                                                       " ".join(pub.split()[:2])), "utf-8")
    (p.base / "COMMIT").write_text("harness\n", "utf-8")
    p.tools.write_text(json.dumps({"git": GIT, "ssh_keygen": SSH_KEYGEN, "python": sys.executable,
                                   "shadow": [], "user_dir": "-", "user_temp": "-",
                                   "docker": ["docker"], "base_image": "test"}), "utf-8")
    p.logfile.write_text("", "utf-8")
    return p


class Unit(unittest.TestCase):
    """Layout, argv, requirements validation, dry-run install, status and help; no Docker needed."""

    def test_alt_places_and_run_argv_isolation(self):
        base = Path(tempfile.mkdtemp(prefix="ordexa-l2-paths-"))
        self.addCleanup(shutil.rmtree, str(base), True)
        p = container.AltPlaces(base)
        self.assertEqual(p.queue, p.base / "queue")
        self.assertEqual(p.logfile, p.base / "log" / "results.log")
        self.assertEqual(p.key, p.base / "keys" / "id_ed25519")
        self.assertEqual(p.verifier / "COMMIT", p.base / "COMMIT")
        argv = container.run_argv(["sudo", "-n", "docker"], Path("/base/code"), Path("/base/work"), "img:1",
                                  "a" * 32)
        self.assertEqual(argv[:4], ["sudo", "-n", "docker", "run"])
        self.assertIn("--rm", argv)
        self.assertIn("--read-only", argv)
        for flag, value in (("--network", "none"), ("--pids-limit", "256"), ("--memory", "2g")):
            self.assertEqual(argv[argv.index(flag) + 1], value)
        self.assertTrue(argv[argv.index("--tmpfs") + 1].startswith("/tmp:rw,exec,nosuid,nodev"))
        mounts = [argv[i + 1] for i, x in enumerate(argv) if x == "-v"]
        self.assertIn("/base/code:/opt/ordexa:ro", mounts)
        self.assertIn("/base/work:/work:rw", mounts)
        self.assertIn("PYTHONPATH=/opt/ordexa", argv)
        self.assertIn("TMPDIR=/tmp", argv)
        self.assertEqual(argv[-6:], ["img:1", "python", "-m", "ordexa.verifier.container_entry",
                                     "/work/request.json", "/work/message.json"])

    def test_base_dockerfile_has_chromium_and_fonts(self):
        text = container.base_dockerfile("python:3.12-slim")
        self.assertIn("--no-install-recommends git ca-certificates chromium fonts-liberation", text)
        self.assertIn("nodejs npm", text)
        self.assertIn("ENV PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium", text)
        self.assertIn("rm -rf /var/lib/apt/lists/*", text)
        self.assertIn("source=/dns.conf,target=/etc/resolv.conf", text)

    @unittest.skipUnless(SSH_KEYGEN, "NOT_RUN: no ssh-keygen in PATH")
    def test_node_lock_without_package_is_a_project_image_error(self):
        tmp = Path(tempfile.mkdtemp(prefix="ordexa-l2-node-bad-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        p = minimal_base(tmp / "base")
        repo = tmp / "project"
        head = make_project(repo, {"package-lock.json": '{"name":"x","lockfileVersion":3,"packages":{}}\n'})
        ident = protocol.request(str(repo), "task", "T-0001", head, queue=str(p.queue))["id"]
        self.assertEqual(container.serve(str(p.base), once=True), 0)
        found = verify_sig(p.base, ident)
        self.assertEqual(found["outcome"], "error")
        self.assertIn("the project image cannot be built", found["reasons"][0])
        self.assertIn("without package.json", found["reasons"][0])

    def test_requirements_validation(self):
        self.assertEqual(container.requirements_lines(
            "# comment\n\nsix==1.16.0\nrequests>=2.0 --hash=sha256:" + "0" * 64 + "\n"),
            ["six==1.16.0", "requests>=2.0 --hash=sha256:" + "0" * 64])
        self.assertEqual(container.requirements_lines("# only comments\n\n"), [])
        for bad in ("-e git+https://x/y", "--index-url https://evil", "six @ https://x/y",
                    "six==1.0; rm -rf /", "six==1.0 --no-binary :all:"):
            with self.assertRaises(Invalid):
                container.requirements_lines(bad + "\n")

    def test_install_dry_run_and_refusals(self):
        tmp = Path(tempfile.mkdtemp(prefix="ordexa-l2-dry-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        base = tmp / "base"
        out = io.StringIO()
        self.assertEqual(container.install(str(base), str(REPO), "a" * 40, docker="echo docker", dry=True,
                                           out=out), 0)
        text = out.getvalue()
        self.assertFalse(base.exists())
        for piece in ("[01] mkdir -p", "[02] copy ordexa", "[03] ", "ssh-keygen", "[04] write",
                      "allowed_signers", "[05] write", "tools.json",
                      'docker build --build-arg BUILD_DNS="1.1.1.1 8.8.8.8"', "a" * 40, str(base)):
            self.assertIn(piece, text)
        with self.assertRaises(container.Refused):
            container.install(str(base), str(REPO), "not-a-commit", dry=True, out=io.StringIO())
        with self.assertRaises(container.Refused):
            container.install(str(base), str(tmp / "missing"), "a" * 40, dry=True, out=io.StringIO())
        with self.assertRaises(container.Refused):
            container.install(str(base), str(REPO), "a" * 40, base_image="py;rm", dry=True,
                              out=io.StringIO())
        self.assertFalse(base.exists())

    def test_status_read_only(self):
        tmp = Path(tempfile.mkdtemp(prefix="ordexa-l2-status-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        out = io.StringIO()
        self.assertEqual(container.status(str(tmp / "absent"), out=out), 0)
        self.assertFalse((tmp / "absent").exists())
        text = out.getvalue()
        for piece in ("base: ", "queue: ", "results: ", "images: none", "last: none", "heartbeat: none"):
            self.assertIn(piece, text)

    def test_cli_help_limit_and_dry_run(self):
        done = subprocess.run([sys.executable, str(CLI), "--help"], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        low = " ".join(done.stdout.lower().split())
        self.assertIn("not a cryptographically strong l2", low)
        self.assertIn("passwordless sudo", low)
        for word in ("install", "serve", "status", "start", "stop"):
            self.assertIn(word, done.stdout)
        tmp = Path(tempfile.mkdtemp(prefix="ordexa-l2-cli-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        base = tmp / "base"
        done = subprocess.run([sys.executable, str(CLI), "install", "--base", str(base), "--source", str(REPO),
                               "--commit", "a" * 40, "--docker", "echo docker", "--dry-run"],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("ssh-keygen", done.stdout)
        self.assertIn(str(base), done.stdout)
        self.assertFalse(base.exists())

    @unittest.skipUnless(SSH_KEYGEN, "NOT_RUN: no ssh-keygen in PATH")
    def test_queue_rejections_without_docker(self):
        tmp = Path(tempfile.mkdtemp(prefix="ordexa-l2-unit-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        p = minimal_base(tmp / "base")
        bad = "a" * 32
        (p.queue / (bad + ".json")).write_text("{not json", "utf-8")
        link = "b" * 32
        outside = p.base / "outside.json"
        outside.write_text('{"schema":"x"}', "utf-8")
        os.symlink(str(outside), str(p.queue / (link + ".json")))
        self.assertEqual(container.serve(str(p.base), once=True), 0)
        for ident in (bad, link):
            found = verify_sig(p.base, ident)
            self.assertEqual(found["outcome"], "error")
            self.assertTrue(found["reasons"][0].startswith("invalid request: "), found["reasons"])
        self.assertEqual(outside.read_text("utf-8"), '{"schema":"x"}')
        self.assertEqual(os.listdir(str(p.queue)), [])

    @unittest.skipUnless(SSH_KEYGEN, "NOT_RUN: no ssh-keygen in PATH")
    def test_heartbeat_once_status_malformed_and_write_failure(self):
        tmp = Path(tempfile.mkdtemp(prefix="ordexa-l2-beat-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        p = minimal_base(tmp / "base")
        out = io.StringIO()
        self.assertEqual(container.status(str(p.base), out=out), 0)
        self.assertIn("heartbeat: none", out.getvalue())
        ident = "a" * 32
        (p.queue / (ident + ".json")).write_text("{not json", "utf-8")
        before = time.time()
        self.assertEqual(container.serve(str(p.base), once=True), 0)
        beat = json.loads(p.heartbeat.read_text("utf-8"))
        self.assertEqual(beat["schema"], "ordexa-verifier-heartbeat@1")
        self.assertEqual((beat["pid"], beat["state"], beat["processed"], beat["last_id"]),
                         (os.getpid(), "once_done", 1, ident))
        self.assertIsInstance(beat["updated"], (int, float))
        self.assertGreaterEqual(beat["updated"], before)
        self.assertLessEqual(beat["updated"], time.time() + 1)
        self.assertEqual(os.stat(str(p.heartbeat)).st_mode & 0o777, 0o644)
        out = io.StringIO()
        self.assertEqual(container.status(str(p.base), out=out), 0)
        self.assertRegex(out.getvalue(), r"heartbeat: once_done \d+[smhd] ago \(pid {}, processed 1, "
                                         r"last_id {}\)".format(os.getpid(), ident))
        self.assertEqual((p.results / (ident + ".json")).exists(), True)
        # each serve run counts its own processed requests
        first_updated = beat["updated"]
        self.assertEqual(container.serve(str(p.base), once=True), 0)
        beat = json.loads(p.heartbeat.read_text("utf-8"))
        self.assertEqual((beat["state"], beat["processed"], beat["last_id"]), ("once_done", 0, None))
        self.assertGreaterEqual(beat["updated"], first_updated)
        # malformed heartbeat files are reported, never crash status
        p.heartbeat.write_text("{broken", "utf-8")
        out = io.StringIO()
        self.assertEqual(container.status(str(p.base), out=out), 0)
        self.assertIn("heartbeat: malformed", out.getvalue())
        # a heartbeat write failure is noted but does not stop serve
        p.heartbeat.unlink()
        p.heartbeat.mkdir()
        out = io.StringIO()
        self.assertEqual(container.status(str(p.base), out=out), 0)
        self.assertIn("heartbeat: malformed", out.getvalue())
        other = "b" * 32
        (p.queue / (other + ".json")).write_text("{not json", "utf-8")
        self.assertEqual(container.serve(str(p.base), once=True), 0)
        self.assertTrue((p.results / (other + ".json")).is_file())
        self.assertIn("heartbeat write failed", (p.work / "serve.log").read_text("utf-8"))
        self.assertFalse((p.base / "heartbeat.tmp").exists())

    @unittest.skipUnless(SSH_KEYGEN, "NOT_RUN: no ssh-keygen in PATH")
    def test_heartbeat_idle_refresh_and_interrupt(self):
        tmp = Path(tempfile.mkdtemp(prefix="ordexa-l2-idle-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        p = minimal_base(tmp / "base")
        proc = subprocess.Popen([sys.executable, str(CLI), "serve", "--base", str(p.base)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            beat = None
            deadline = time.time() + 10
            while time.time() < deadline:
                try:
                    beat = json.loads(p.heartbeat.read_text("utf-8"))
                    if beat.get("state") == "idle":
                        break
                except (OSError, ValueError):
                    pass
                time.sleep(0.05)
            self.assertIsNotNone(beat)
            self.assertEqual((beat["state"], beat["pid"], beat["processed"], beat["last_id"]),
                             ("idle", proc.pid, 0, None))
            first = beat["updated"]
            deadline = time.time() + 6
            while time.time() < deadline and beat["updated"] <= first:
                time.sleep(0.1)
                try:
                    beat = json.loads(p.heartbeat.read_text("utf-8"))
                except (OSError, ValueError):
                    pass
            self.assertGreater(beat["updated"], first)
            proc.send_signal(signal.SIGINT)
            self.assertEqual(proc.wait(timeout=10), 0)
            stopped = json.loads(p.heartbeat.read_text("utf-8"))
            self.assertEqual((stopped["state"], stopped["pid"]), ("stopped", proc.pid))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

    @unittest.skipUnless(SSH_KEYGEN, "NOT_RUN: no ssh-keygen in PATH")
    def test_service_start_status_stop(self):
        tmp = Path(tempfile.mkdtemp(prefix="ordexa-l2-service-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        p = minimal_base(tmp / "base")
        holder = [None]

        def cleanup():
            if holder[0]:
                try:
                    os.kill(holder[0], signal.SIGKILL)
                except OSError:
                    pass
        self.addCleanup(cleanup)
        out = io.StringIO()
        self.assertEqual(container.status(str(p.base), out=out), 0)
        self.assertIn("service: not running (no pid file)", out.getvalue())
        missing = tmp / "missing"
        refused = subprocess.run([sys.executable, str(CLI), "start", "--base", str(missing)],
                                 capture_output=True, text=True, timeout=60)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("not an installed base (no tools.json)", refused.stderr)
        self.assertFalse(missing.exists())
        (p.base / "serve.pid").write_text("{broken", "utf-8")
        log = p.log / "serve.out"
        log.write_text("earlier output\n", "utf-8")
        started = subprocess.run([sys.executable, str(CLI), "start", "--base", str(p.base)],
                                 capture_output=True, text=True, timeout=60)
        self.assertEqual(started.returncode, 0, started.stderr)
        match = re.search(r"started \(pid (\d+), base ", started.stdout)
        self.assertIsNotNone(match, started.stdout)
        pid = int(match.group(1))
        holder[0] = pid
        self.assertIn(str(p.base.resolve()), started.stdout)
        data = json.loads((p.base / "serve.pid").read_text("utf-8"))
        self.assertEqual((data["schema"], data["pid"], data["base"]),
                         ("ordexa-verifier-service@1", pid, str(p.base.resolve())))
        self.assertIsInstance(data["started_at"], float)
        self.assertEqual(os.stat(str(p.base / "serve.pid")).st_mode & 0o777, 0o644)
        self.assertTrue(log.read_text("utf-8").startswith("earlier output\n"))
        os.kill(pid, 0)
        beat = json.loads(p.heartbeat.read_text("utf-8"))
        self.assertEqual((beat["state"], beat["pid"]), ("idle", pid))
        out = io.StringIO()
        self.assertEqual(container.status(str(p.base), out=out), 0)
        text = out.getvalue()
        self.assertIn("heartbeat: idle", text)
        self.assertRegex(text, r"service: running \(pid {}, started \d+[smhd] ago, pid file ".format(pid))
        again = subprocess.run([sys.executable, str(CLI), "start", "--base", str(p.base)],
                               capture_output=True, text=True, timeout=60)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("already running (pid {}, base ".format(pid), again.stdout)
        self.assertEqual(json.loads((p.base / "serve.pid").read_text("utf-8"))["pid"], pid)
        stopped = subprocess.run([sys.executable, str(CLI), "stop", "--base", str(p.base)],
                                 capture_output=True, text=True, timeout=60)
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertIn("stopped (pid {}".format(pid), stopped.stdout)
        self.assertFalse((p.base / "serve.pid").exists())
        deadline = time.time() + 5
        while time.time() < deadline and not gone(pid):
            time.sleep(0.05)
        self.assertTrue(gone(pid))
        holder[0] = None
        beat = json.loads(p.heartbeat.read_text("utf-8"))
        self.assertEqual((beat["state"], beat["pid"]), ("stopped", pid))
        out = io.StringIO()
        self.assertEqual(container.status(str(p.base), out=out), 0)
        text = out.getvalue()
        self.assertIn("service: not running (no pid file)", text)
        self.assertRegex(text, r"heartbeat: stopped \d+[smhd] ago \(pid {}, processed 0, last_id -\)".format(pid))
        stopped = subprocess.run([sys.executable, str(CLI), "stop", "--base", str(p.base)],
                                 capture_output=True, text=True, timeout=60)
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertIn("not running (no pid file)", stopped.stdout)

    @unittest.skipUnless(SSH_KEYGEN, "NOT_RUN: no ssh-keygen in PATH")
    def test_service_stale_pid_files_and_no_miskill(self):
        tmp = Path(tempfile.mkdtemp(prefix="ordexa-l2-stale-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        p = minimal_base(tmp / "base")
        pidfile = p.base / "serve.pid"
        entry = {"schema": "ordexa-verifier-service@1", "pid": 1, "started_at": time.time(),
                 "base": str(p.base.resolve())}
        for text in ("{not json", json.dumps(dict(entry, pid="x")),
                     json.dumps(dict(entry, pid=99999999)),
                     json.dumps(dict(entry, base=str(tmp / "other")))):
            pidfile.write_text(text, "utf-8")
            out = io.StringIO()
            self.assertEqual(container.status(str(p.base), out=out), 0)
            self.assertIn("service: stale pid file (", out.getvalue())
        stopped = subprocess.run([sys.executable, str(CLI), "stop", "--base", str(p.base)],
                                 capture_output=True, text=True, timeout=60)
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertIn("not running (removed stale pid file", stopped.stdout)
        self.assertFalse(pidfile.exists())
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        pidfile.write_text(json.dumps(dict(entry, pid=dead.pid)), "utf-8")
        out = io.StringIO()
        self.assertEqual(container.status(str(p.base), out=out), 0)
        self.assertIn("pid {} is not running".format(dead.pid), out.getvalue())
        stopped = subprocess.run([sys.executable, str(CLI), "stop", "--base", str(p.base)],
                                 capture_output=True, text=True, timeout=60)
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertIn("not running (removed stale pid file", stopped.stdout)
        self.assertFalse(pidfile.exists())
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(lambda: (other.kill(), other.wait()))
        pidfile.write_text(json.dumps(dict(entry, pid=other.pid)), "utf-8")
        out = io.StringIO()
        self.assertEqual(container.status(str(p.base), out=out), 0)
        self.assertIn("is not this base's serve", out.getvalue())
        stopped = subprocess.run([sys.executable, str(CLI), "stop", "--base", str(p.base)],
                                 capture_output=True, text=True, timeout=60)
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertIn("not running (removed stale pid file", stopped.stdout)
        self.assertFalse(pidfile.exists())
        self.assertIsNone(other.poll())
        outside = tmp / "outside.pid"
        outside.write_text("{keep", "utf-8")
        os.symlink(str(outside), str(pidfile))
        out = io.StringIO()
        self.assertEqual(container.status(str(p.base), out=out), 0)
        self.assertIn("service: stale pid file (", out.getvalue())
        stopped = subprocess.run([sys.executable, str(CLI), "stop", "--base", str(p.base)],
                                 capture_output=True, text=True, timeout=60)
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertFalse(pidfile.is_symlink() or pidfile.exists())
        self.assertEqual(outside.read_text("utf-8"), "{keep")

    @unittest.skipUnless(SSH_KEYGEN, "NOT_RUN: no ssh-keygen in PATH")
    def test_service_stop_sigkill_fallback(self):
        tmp = Path(tempfile.mkdtemp(prefix="ordexa-l2-kill-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        p = minimal_base(tmp / "base")
        ready = tmp / "ready"
        other = subprocess.Popen([sys.executable, "-c",
                                  "import pathlib, signal, time; "
                                  "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                                  "pathlib.Path({!r}).write_text('ready'); time.sleep(60)".format(str(ready)),
                                  "serve", str(p.base)])
        self.addCleanup(lambda: (other.kill(), other.wait()))
        deadline = time.time() + 5
        while time.time() < deadline and not ready.exists():
            time.sleep(0.02)
        self.assertTrue(ready.exists())
        entry = {"schema": "ordexa-verifier-service@1", "pid": other.pid, "started_at": time.time(),
                 "base": str(p.base)}
        (p.base / "serve.pid").write_text(json.dumps(entry), "utf-8")
        out = io.StringIO()
        self.assertEqual(service.stop(str(p.base), out=out, wait=0.3), 0)
        self.assertIn("stopped (pid {} after SIGKILL".format(other.pid), out.getvalue())
        self.assertFalse((p.base / "serve.pid").exists())
        self.assertIsNotNone(other.wait(timeout=5))


@NEEDS_DOCKER
class DockerTests(unittest.TestCase):
    """Real Docker end to end: task, suite, audit, errors, duplicates, isolation, requirements, timeout, CLI."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ordexa-l2-alt-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.base = self.tmp / "base"
        self.repo = self.tmp / "project"
        self.head = make_project(self.repo)
        self.source_commit = git(REPO, "rev-parse", "HEAD")
        self.assertEqual(container.install(str(self.base), str(REPO), self.source_commit,
                                           docker=DOCKER), 0)
        self.p = container.AltPlaces(self.base)

    def queue(self, kind, name="-", commit_id=None, repo=None, queue=None):
        return protocol.request(str(repo or self.repo), kind, name, commit_id or self.head,
                                queue=str(queue or (self.base / "queue")))["id"]

    def serve(self):
        self.assertEqual(container.serve(str(self.base), once=True), 0)

    def statement(self, ident):
        return verify_sig(self.base, ident)

    def log(self):
        text = (self.base / "log" / "results.log").read_text("utf-8")
        return [json.loads(x) for x in text.splitlines() if x.strip()]

    def test_task_suite_audit_NOT_RUN_without_docker(self):
        task_id = self.queue("task", "T-0001")
        self.serve()
        task = self.statement(task_id)
        self.assertEqual((task["outcome"], task["kind"], task["name"], task["commit"]),
                         ("pass", "task", "T-0001", self.head))
        self.assertEqual(task["tokens"], {"SC_0001": {
            "first": "", "nodes": ["tests/test_sample.py::test_adds__SC_0001"], "result": "passed",
            "runs": R3}})
        self.assertEqual(task["key"], protocol.Git(GIT).key(str(self.repo), self.head))
        self.assertEqual(task["tree"], git(self.repo, "rev-parse", self.head + "^{tree}"))
        self.assertEqual(task["verifier"]["pytest"], "8.4.2")
        self.assertEqual(task["verifier"]["commit"], self.source_commit)
        self.assertEqual(task["schema"], "ordexa/l2@1")
        self.assertEqual(os.stat(str(self.p.results / (task_id + ".json"))).st_mode & 0o777, 0o644)
        entries = self.log()
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual((entry["id"], entry["kind"], entry["name"], entry["outcome"]),
                         (task_id, "task", "T-0001", "pass"))
        data = (self.p.results / (task_id + ".json")).read_bytes()
        self.assertEqual(entry["sha256"], hashlib.sha256(data).hexdigest())
        suite_id = self.queue("suite")
        self.serve()
        suite = self.statement(suite_id)
        self.assertEqual((suite["outcome"], suite["kind"], suite["others_ok"]), ("ran", "suite", True))
        self.assertEqual({t: v["result"] for t, v in suite["tokens"].items()},
                         {"SC_0001": "passed", "SC_0002": "failed"})
        self.assertEqual(suite["tokens"]["SC_0001"]["runs"], R3)
        self.assertEqual(suite["tokens"]["SC_0002"]["runs"], ["failed"] * 3)
        self.assertTrue(any("SC_0002" in r for r in suite["reasons"]))
        audit_id = self.queue("audit")
        self.serve()
        audit = self.statement(audit_id)
        self.assertEqual((audit["outcome"], audit["kind"]), ("audited", "audit"))
        self.assertEqual({t: v["verdict"] for t, v in audit["tasks"].items()},
                         {"T-0001": "pass", "T-0002": "fail"})
        self.assertEqual(audit["delivery"]["verdict"], "fail")
        self.assertEqual(audit["delivery"]["failed"], ["SC_0002"])
        self.assertEqual(set(audit["tasks"]["T-0001"]["statements"]), {task_id, suite_id})
        self.assertEqual(len(self.log()), 3)
        self.assertEqual(os.listdir(str(self.p.queue)), [])

    def test_failing_task_redaction_NOT_RUN_without_docker(self):
        head = commit(self.repo, {"tests/test_sample.py": "from sample import add\n\n\ndef test_adds__SC_0001():"
                                  "\n    assert add(2, 3) == 'AKIAABCDEFGHIJKLMNOP'\n"})
        self.head = head
        ident = self.queue("task", "T-0001", head)
        self.serve()
        found = self.statement(ident)
        self.assertEqual(found["outcome"], "fail")
        self.assertEqual(found["tokens"]["SC_0001"]["result"], "failed")
        self.assertEqual(found["tokens"]["SC_0001"]["runs"], ["failed"] * 3)
        text = (self.p.results / (ident + ".json")).read_text("utf-8")
        self.assertNotIn("AKIAABCDEFGHIJKLMNOP", text)
        self.assertIn("<redacted>", text)

    def test_error_statements_NOT_RUN_without_docker(self):
        ident = self.queue("task", "T-0001")
        path = self.p.queue / (ident + ".json")
        value = json.loads(path.read_text("utf-8"))
        value["key"] = "0" * 64
        path.write_text(json.dumps(value, separators=(",", ":")), "utf-8")
        self.serve()
        found = self.statement(ident)
        self.assertEqual(found["outcome"], "error")
        self.assertIn("key mismatch", found["reasons"][0])
        ident = self.queue("suite")
        (self.p.queue / (ident + ".bundle")).write_bytes(b"# v2 git bundle\nnot really\n")
        self.serve()
        found = self.statement(ident)
        self.assertEqual(found["outcome"], "error")
        self.assertIn("bad bundle", found["reasons"][0])
        malformed = "3" * 32
        (self.p.queue / (malformed + ".json")).write_text("{not json", "utf-8")
        self.serve()
        found = self.statement(malformed)
        self.assertEqual(found["outcome"], "error")
        self.assertTrue(found["reasons"][0].startswith("invalid request: "), found["reasons"])
        linked = "4" * 32
        outside = self.p.base / "outside.json"
        outside.write_text('{"schema":"x"}', "utf-8")
        os.symlink(str(outside), str(self.p.queue / (linked + ".json")))
        self.serve()
        found = self.statement(linked)
        self.assertEqual(found["outcome"], "error")
        self.assertTrue(found["reasons"][0].startswith("invalid request: "), found["reasons"])
        self.assertEqual(outside.read_text("utf-8"), '{"schema":"x"}')
        linked = self.queue("task", "T-0001")
        bundle = self.p.queue / (linked + ".bundle")
        outside_bundle = self.p.base / "outside.bundle"
        outside_bundle.write_bytes(bundle.read_bytes())
        bundle.unlink()
        bundle.symlink_to(outside_bundle)
        self.serve()
        found = self.statement(linked)
        self.assertEqual(found["outcome"], "error")
        self.assertTrue(found["reasons"][0].startswith("invalid request: "), found["reasons"])
        self.assertTrue(outside_bundle.is_file())
        self.assertEqual(os.listdir(str(self.p.queue)), [])
        self.assertTrue(all(e["outcome"] == "error" for e in self.log()))
        self.assertEqual(len(self.log()), 5)

    def test_duplicates_signed_once_NOT_RUN_without_docker(self):
        first = self.queue("task", "T-0001")
        self.serve()
        first_bytes = (self.p.results / (first + ".json")).read_bytes()
        self.assertEqual(len(self.log()), 1)
        again = self.queue("task", "T-0001")
        queued = {ext: (self.p.queue / (again + ext)).read_bytes() for ext in (".json", ".bundle")}
        self.serve()
        self.assertFalse((self.p.results / (again + ".json")).exists())
        self.assertEqual(len(self.log()), 1)
        self.assertEqual(os.listdir(str(self.p.queue)), [])
        self.assertEqual([n for n in os.listdir(str(self.p.work)) if n != "serve.log"], [])
        self.assertIn("dropped", (self.p.work / "serve.log").read_text("utf-8"))
        value = json.loads(queued[".json"].decode("utf-8"))
        value["id"] = first
        (self.p.queue / (first + ".json")).write_text(json.dumps(value, separators=(",", ":")), "utf-8")
        (self.p.queue / (first + ".bundle")).write_bytes(queued[".bundle"])
        self.serve()
        self.assertEqual((self.p.results / (first + ".json")).read_bytes(), first_bytes)
        self.assertEqual(len(self.log()), 1)
        head = commit(self.repo, {"src/sample.py": "def add(a, b):\n    return a + b\n\n# touched\n"})
        self.head = head
        one = self.queue("task", "T-0001", head)
        two = self.queue("task", "T-0001", head)
        self.serve()
        done = {one, two}
        found = [i for i in done if (self.p.results / (i + ".json")).exists()]
        self.assertEqual(len(found), 1)
        self.assertEqual(len(self.log()), 2)
        audits = [self.queue("audit"), self.queue("audit")]
        self.serve()
        for ident in audits:
            self.assertEqual(self.statement(ident)["outcome"], "audited")
        self.assertEqual(len(self.log()), 4)

    def test_network_isolation_NOT_RUN_without_docker(self):
        head = commit(self.repo, {"tests/test_sample.py":
                                  "import errno, socket\nfrom sample import add\n\n\ndef test_adds__SC_0001():\n"
                                  "    sock = socket.socket()\n    sock.settimeout(2)\n    try:\n"
                                  "        sock.connect(('1.1.1.1', 53))\n    except OSError as exc:\n"
                                  "        assert exc.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH), exc\n"
                                  "    else:\n        raise AssertionError('network is reachable')\n"
                                  "    assert add(2, 3) == 5\n"})
        self.head = head
        ident = self.queue("task", "T-0001", head)
        self.serve()
        found = self.statement(ident)
        self.assertEqual(found["outcome"], "pass", found.get("reasons"))
        self.assertEqual(found["tokens"]["SC_0001"]["runs"], R3)

    def test_project_requirements_image_NOT_RUN_without_docker(self):
        head = commit(self.repo, {
            "requirements.txt": "six==1.16.0\n",
            "tests/test_sample.py": "import six\nfrom sample import add\n\n\ndef test_adds__SC_0001():\n"
                                    "    assert six.PY3 and add(2, 3) == 5\n"})
        self.head = head
        ident = self.queue("task", "T-0001", head)
        self.serve()
        found = self.statement(ident)
        self.assertEqual(found["outcome"], "pass", found.get("reasons"))
        tools = json.loads(self.p.tools.read_text("utf-8"))
        names = sorted(n for n in tools.get("images", {}) if n.startswith("ordexa-verifier-proj-"))
        self.assertEqual(len(names), 1, tools.get("images"))
        self.assertRegex(names[0], r"^ordexa-verifier-proj-[0-9a-f]{12}$")
        self.assertTrue(tools["base_image"].startswith("ordexa-verifier-base:"))
        done = subprocess.run(list(DOCKER) + ["image", "inspect", "--format", "{{.Id}}", names[0]],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), tools["images"][names[0]])

    def test_project_browser_playwright_e2e_NOT_RUN_without_docker(self):
        repo = self.tmp / "browser-project"
        head = make_project(repo, {
            "requirements.txt": "playwright==1.66.1\n",
            "tests/test_sample.py": BROWSER_TEST,
        })
        ident = self.queue("task", "T-0001", head, repo=repo)
        self.serve()
        found = self.statement(ident)
        self.assertEqual(found["outcome"], "pass", found.get("reasons"))
        self.assertEqual(found["tokens"]["SC_0001"]["result"], "passed")
        self.assertEqual(found["tokens"]["SC_0001"]["runs"], R3)
        self.assertEqual(found["tokens"]["SC_0001"]["nodes"],
                         ["tests/test_sample.py::test_browser__SC_0001"])

    def test_node_junit_package_project_NOT_RUN_without_docker(self):
        base = json.loads(self.p.tools.read_text("utf-8"))["base_image"]
        probe = ('command -v node; node --version; npm --version; echo "$PLAYWRIGHT_CHROMIUM_EXECUTABLE"; '
                 'test -x /usr/bin/chromium')
        done = subprocess.run(list(DOCKER) + ["run", "--rm", base, "sh", "-c", probe],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        lines = done.stdout.strip().splitlines()
        self.assertTrue(lines[0].startswith("/usr/bin/"), lines)
        self.assertRegex(lines[1], r"^v\d+\.")
        self.assertRegex(lines[2], r"^\d+\.\d+")
        self.assertEqual(lines[3], "/usr/bin/chromium")
        package = json.dumps({"name": "ordexa-node-sample", "version": "1.0.0", "private": True},
                             indent=2) + "\n"
        lock = json.dumps({"name": "ordexa-node-sample", "version": "1.0.0", "lockfileVersion": 3,
                           "requires": True, "packages": {"": {"name": "ordexa-node-sample",
                                                                "version": "1.0.0"}}}, indent=2) + "\n"
        script = r'''import fs from "node:fs";
import path from "node:path";
const report = process.argv[2];
const issues = [];
if (!/^v\d+\./.test(process.version)) issues.push("node version " + process.version);
if (!process.execPath.startsWith("/usr/bin/")) issues.push("node path " + process.execPath);
if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE !== "/usr/bin/chromium") issues.push("chromium env");
if (process.env.ORDEXA_NODE_MODULES !== "/app/node_modules") issues.push("node_modules env");
if (!fs.existsSync("/app/node_modules")) issues.push("/app/node_modules missing");
const link = path.join(process.cwd(), "node_modules");
let isLink = false;
try { isLink = fs.lstatSync(link).isSymbolicLink(); } catch (err) {}
if (!isLink) issues.push("checkout node_modules not a symlink");
else if (fs.realpathSync(link) !== fs.realpathSync("/app/node_modules")) {
  issues.push("node_modules target " + fs.realpathSync(link));
}
const escaped = issues.join("; ").replace(/&/g, "&amp;").replace(/"/g, "&quot;");
const body = issues.length ? `<failure message="${escaped}" type="AssertionError">${escaped}</failure>` : "";
const name = "node " + process.execPath + " " + process.version + " [SC-0001]";
const xml = '<testsuite name="node"><testcase classname="node" name="' + name + '">' + body +
  "</testcase></testsuite>";
fs.writeFileSync(report, xml);
'''
        repo = self.tmp / "node-project"
        head = make_project(repo, {
            ".ordexa/config.json": json.dumps({
                "schema": "ordexa/config@1", "runner": "junit", "junit": {
                    "command": ["node", "tests/node_junit.mjs", "{report}"], "timeout": 60}}),
            "package.json": package, "package-lock.json": lock, "tests/node_junit.mjs": script})
        cli_base = self.tmp / "node-cli-base"
        env = dict(os.environ)
        env.pop("ORDEXA_DOCKER", None)
        env.pop("ORDEXA_VERIFIER_DIR", None)
        done = subprocess.run([sys.executable, str(CLI), "install", "--base", str(cli_base), "--source",
                               str(REPO), "--commit", self.source_commit, "--docker", DOCKER_STRING],
                              capture_output=True, text=True, timeout=600, env=env)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        cli_tools = json.loads((cli_base / "tools.json").read_text("utf-8"))
        self.assertEqual(cli_tools["base_image"], base)
        base_image_id = subprocess.run(list(DOCKER) + ["image", "inspect", "--format", "{{.Id}}", base],
                                       capture_output=True, text=True, timeout=120)
        self.assertEqual(base_image_id.returncode, 0, base_image_id.stderr)
        self.assertEqual(cli_tools["base_image_id"], base_image_id.stdout.strip())
        ident = protocol.request(str(repo), "task", "T-0001", head, queue=str(cli_base / "queue"))["id"]
        done = subprocess.run([sys.executable, str(CLI), "serve", "--base", str(cli_base), "--once"],
                              capture_output=True, text=True, timeout=600, env=env)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        found = verify_sig(cli_base, ident)
        self.assertEqual(found["outcome"], "pass", found.get("reasons"))
        self.assertEqual(found["tokens"]["SC_0001"]["result"], "passed")
        self.assertEqual(found["tokens"]["SC_0001"]["runs"], R3)
        nodes = found["tokens"]["SC_0001"]["nodes"]
        self.assertEqual(len(nodes), 1)
        self.assertIn("[SC-0001]", nodes[0])
        self.assertRegex(nodes[0], r"/usr/bin/node v\d+\.\d+\.\d+")
        tools = json.loads((cli_base / "tools.json").read_text("utf-8"))
        expected_name = container.project_image_name(base, None, [], (package, lock))
        self.assertIn(expected_name, tools["images"])
        inspect = subprocess.run(list(DOCKER) + ["image", "inspect", "--format", "{{.Id}}", expected_name],
                                 capture_output=True, text=True, timeout=120)
        self.assertEqual(inspect.returncode, 0, inspect.stderr)
        self.assertEqual(inspect.stdout.strip(), tools["images"][expected_name])

    def test_timeout_NOT_RUN_without_docker(self):
        head = commit(self.repo, {"tests/test_sample.py":
                                  "import time\n\n\ndef test_adds__SC_0001():\n    time.sleep(30)\n"})
        self.head = head
        ident = self.queue("task", "T-0001", head)
        old = container.TIMEOUT["task"]
        container.TIMEOUT["task"] = 1
        try:
            self.serve()
        finally:
            container.TIMEOUT["task"] = old
        found = self.statement(ident)
        self.assertEqual(found["outcome"], "error")
        self.assertEqual(found["reasons"], ["timeout"])
        self.assertEqual(self.log()[-1]["outcome"], "error")
        done = subprocess.run(list(DOCKER) + ["ps", "-aq", "--filter", "name=ordexa-l2-" + ident],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.stdout.strip(), "")
        self.assertFalse((self.p.work / ident).exists())

    def test_cli_install_serve_status_NOT_RUN_without_docker(self):
        base = self.tmp / "cli-base"
        repo = self.tmp / "cli-project"
        head = make_project(repo)
        env = dict(os.environ)
        env.pop("ORDEXA_DOCKER", None)
        env.pop("ORDEXA_VERIFIER_DIR", None)
        done = subprocess.run([sys.executable, str(CLI), "install", "--base", str(base), "--source", str(REPO),
                               "--commit", self.source_commit, "--docker", DOCKER_STRING],
                              capture_output=True, text=True, timeout=600, env=env)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        self.assertEqual((base / "COMMIT").read_text("utf-8"), self.source_commit + "\n")
        self.assertTrue((base / "code" / "ordexa" / "verifier" / "container_entry.py").is_file())
        self.assertTrue((base / "code" / "bin" / "ordexa-verifier-linux").is_file())
        self.assertEqual(os.stat(str(base / "keys" / "id_ed25519")).st_mode & 0o777, 0o600)
        self.assertTrue((base / "allowed_signers").read_text("utf-8").startswith(
            'ordexa-verifier namespaces="ordexa-l2@1" ssh-ed25519 '))
        ident = protocol.request(str(repo), "task", "T-0001", head, queue=str(base / "queue"))["id"]
        done = subprocess.run([sys.executable, str(CLI), "serve", "--base", str(base), "--once"],
                              capture_output=True, text=True, timeout=600, env=env)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        found = verify_sig(base, ident)
        self.assertEqual(found["outcome"], "pass")
        beat = json.loads((base / "heartbeat").read_text("utf-8"))
        self.assertEqual(beat["schema"], "ordexa-verifier-heartbeat@1")
        self.assertEqual((beat["state"], beat["processed"], beat["last_id"]), ("once_done", 1, ident))
        self.assertIsInstance(beat["pid"], int)
        self.assertIsInstance(beat["updated"], (int, float))
        done = subprocess.run([sys.executable, str(CLI), "status", "--base", str(base)],
                              capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        for piece in (str(base), "queued: 0", "results: 1", "ordexa-verifier-base:", "last: ",
                      '"outcome":"pass"', "heartbeat: once_done "):
            self.assertIn(piece, done.stdout)


if __name__ == "__main__":
    unittest.main()
