"""P2d-1: the local L2 verifier, trusted side (docs/design/P2d.md §2-§5, §8).

The single-user harness runs supervisor steps, job, signer and audit as the current user, with every place under a
temporary folder and a temporary ed25519 key. Root-only steps (user switch, pgrep/pkill -U, launchctl, crontab,
removing another user's files) are not run: the tests that touch them say NOT_RUN in their names and check the
command lists only. End-to-end cases need ``ORDEXA_TEST_PYTHON`` (the toolchain python: pytest, tomli).
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import GIT_ENV, REPO

sys.path.insert(0, str(REPO))

from ordexa.verifier import install, places as layout, protocol, status  # noqa: E402
from ordexa.verifier import job as jobs, sign as signer, supervise  # noqa: E402
from ordexa.verifier.places import Places  # noqa: E402
from ordexa.verifier.protocol import Invalid  # noqa: E402

PYTHON = os.environ.get("ORDEXA_TEST_PYTHON")
NEEDS = unittest.skipUnless(PYTHON, "set ORDEXA_TEST_PYTHON to the toolchain python (pytest, tomli)")
R3 = ["passed"] * 3
HAS_PLAYWRIGHT = bool(PYTHON) and subprocess.run([PYTHON or "false", "-c", "import playwright"],
                                                 capture_output=True).returncode == 0
LAUNCHER = REPO / "bin" / "ordexa-verifier"


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder)] + list(args), check=True, capture_output=True, text=True,
                          env=dict(os.environ, **GIT_ENV)).stdout.strip()


def real_git():
    done = subprocess.run(["/usr/bin/xcrun", "-f", "git"], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else shutil.which("git")


class Rig(unittest.TestCase):
    """Places under a temporary folder, a temporary key, tools.json pointing at the test python."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="ordexa-l2-"))
        self.addCleanup(shutil.rmtree, str(self.base), True)
        self.p = Places(self.base)
        me = (os.getuid(), os.getgid())
        layout.create(self.p, {"root": me, "ordexarun": me, "ordexasign": me})
        subprocess.run(["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "ordexa-verifier", "-f",
                        str(self.p.key)], check=True)
        install.publish_key(self.p)
        self.p.logfile.write_text("", "utf-8")
        (self.p.verifier / "COMMIT").write_text("harness\n", "utf-8")
        python = PYTHON or sys.executable
        shadow = subprocess.run([python, "-I", "-c", install.SHADOW], capture_output=True, text=True).stdout
        self.tools = {"git": real_git(), "ssh_keygen": "/usr/bin/ssh-keygen", "python": python,
                      "shadow": json.loads(shadow or "[]"), "user_dir": "-", "user_temp": "-"}
        self.p.tools.write_text(json.dumps(self.tools), "utf-8")
        self.repo = self.base / "project"
        self.repo.mkdir()

    def supervisor(self):
        return supervise.Supervisor(self.p, supervise.Harness(self.tools))

    def drain(self, *_args):
        sup = self.supervisor()
        sup.drain()
        return sup

    def project(self, browser=False, files=None):
        head = install.sample(self.repo, browser)
        return self.commit(files) if files else head

    def commit(self, files, message="change", empty=False):
        for rel, text in (files or {}).items():
            path = self.repo / rel
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, "utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", message, *(["--allow-empty"] if empty else []))
        return git(self.repo, "rev-parse", "HEAD")

    def queue(self, kind, name="-", commit=None):
        return protocol.request(str(self.repo), kind, name, commit or git(self.repo, "rev-parse", "HEAD"),
                                str(self.p.queue))["id"]

    def statement(self, ident):
        return install.verify(self.p, ident)

    def run_one(self, kind, name="-", commit=None):
        ident = self.queue(kind, name, commit)
        self.drain()
        return self.statement(ident)

    def log(self):
        return [json.loads(x) for x in self.p.logfile.read_text("utf-8").splitlines()]


class Layout(unittest.TestCase):
    """§2: the access each account gets, computed from owners and modes alone; and the on-disk check."""

    def test_access_from_the_table(self):
        p = Places()
        cc, run, sign = (layout.access(p, who) for who in (("cc", {"staff", "admin", "everyone"}), (
            "ordexarun", {"ordexarun"}), ("ordexasign", {"ordexasign"})))
        self.assertTrue({"t", "r", "w"} <= sign[p.sign] and {"r", "w"} <= sign[p.key])
        self.assertTrue("w" in sign[p.results] and "w" in sign[p.logfile] and "w" in sign[p.statement])
        self.assertTrue({"t", "r", "w"} <= run[p.run_id] and "t" in run[p.run])
        for who in (cc, run):
            self.assertFalse(who[p.work] or who[p.sign] or who[p.key], "work/ and sign/ are root's and ordexasign's")
            self.assertNotIn("w", who[p.results] | who[p.logfile] | who[p.statement] | who[p.status])
            self.assertNotIn("w", who[p.verifier] | who[p.venv] | who[p.pub] | who[p.allowed] | who[p.tools])
            self.assertNotIn("r", who[p.run])  # 711: traverse only, no listing
        self.assertFalse(cc[p.run_id], "cc cannot reach a job's folder")
        self.assertFalse(sign[p.run_id] or sign[p.work], "the signer sees no job folder")
        self.assertEqual({path for path, flags in cc.items() if "w" in flags}, {p.queue})
        self.assertEqual({path for path, flags in run.items() if "w" in flags}, {p.queue, p.run_id})
        self.assertTrue("r" in cc[p.logfile] and "r" in cc[p.statement] and "r" in cc[p.pub])

    def test_check_on_disk(self):
        base = Path(tempfile.mkdtemp(prefix="ordexa-l2-"))
        self.addCleanup(shutil.rmtree, str(base), True)
        p, me = Places(base), (os.getuid(), os.getgid())
        ids = {"root": me, "ordexarun": me, "ordexasign": me}
        layout.create(p, ids)
        for path, mode in ((p.pub, 0o644), (p.allowed, 0o644), (p.tools, 0o644), (p.key, 0o600),
                           (p.logfile, 0o644)):
            path.write_text("x", "utf-8")
            os.chmod(str(path), mode)
        p.plist.parent.mkdir(parents=True)
        p.plist.write_text("x", "utf-8")
        os.chmod(str(p.plist), 0o644)
        self.assertEqual(layout.check(p, ids), [])
        os.chmod(str(p.results), 0o775)
        (p.venv / "bin").mkdir()
        (p.venv / "bin" / "x").write_text("x", "utf-8")
        os.chmod(str(p.venv / "bin" / "x"), 0o666)
        os.unlink(str(p.key))
        os.symlink(str(p.pub), str(p.key))
        found = "\n".join(layout.check(p, ids))
        self.assertIn(str(p.results), found)
        self.assertIn("bin/x", found)
        self.assertIn(str(p.key), found)


    def test_create_refuses_a_link_in_the_drop_folder(self):
        base = Path(tempfile.mkdtemp(prefix="ordexa-l2-"))
        self.addCleanup(shutil.rmtree, str(base), True)
        p, me = Places(base), (os.getuid(), os.getgid())
        target = base / "elsewhere"
        target.mkdir(mode=0o700)
        p.drop.mkdir(parents=True)
        p.queue.symlink_to(target)
        with self.assertRaises(ValueError):
            layout.create(p, {"root": me, "ordexarun": me, "ordexasign": me})
        self.assertEqual(os.stat(str(target)).st_mode & 0o7777, 0o700, "nothing changed through the link")


class Plans(unittest.TestCase):
    """§5: the dry-run plans print every action and child argv in order, with their environment."""

    def source(self):
        folder = Path(tempfile.mkdtemp(prefix="ordexa-src-"))
        self.addCleanup(shutil.rmtree, str(folder), True)
        for name in ("bin", "ordexa_runtime"):
            (folder / name).mkdir()
            (folder / name / "x").write_text("x", "utf-8")
        target = folder / "ordexa" / "verifier"
        target.mkdir(parents=True)
        shutil.copy(str(REPO / "ordexa" / "verifier" / "requirements.txt"), str(target / "requirements.txt"))
        git(folder, "init", "-q")
        git(folder, "add", "-A")
        git(folder, "commit", "-q", "-m", "src")
        return folder, git(folder, "rev-parse", "HEAD")

    def test_install_dry_run_plan(self):
        folder, head = self.source()
        out = io.StringIO()
        self.assertEqual(install.install(str(folder), head, dry=True, out=out), 0)
        text = out.getvalue()
        order = ["check: {} is at {} with a clean tree".format(folder, head), "launchctl bootout system/",
                 "dscl . -create /Groups/ordexarun", "dscl . -create /Users/ordexarun UserShell /usr/bin/false",
                 "dscl . -create /Users/ordexasign IsHidden 1", "append 'ordexarun' to /private/var/at/cron.deny",
                 "make the places", "copy bin, ordexa, ordexa_runtime", "-m venv --clear /Library/Ordexa/venv",
                 "pip install --isolated --no-input --only-binary=:all: --no-deps --require-hashes --index-url "
                 "https://pypi.org/simple -r /Library/Ordexa/verifier/ordexa/verifier/requirements.txt",
                 "requirements: exceptiongroup==1.3.2", "playwright install chromium",
                 "PLAYWRIGHT_BROWSERS_PATH=/Library/Ordexa/browsers", "chown -R root:wheel /Library/Ordexa",
                 "xcrun -f git", "run as ordexarun: /usr/bin/getconf DARWIN_USER_DIR", "write /Library/Ordexa/tools",
                 "run as ordexasign: /usr/bin/ssh-keygen -q -t ed25519 -N '' -C ordexa-verifier -f "
                 "/var/ordexa/sign/id_ed25519", "keep an existing key", "write /Library/LaunchDaemons/com.ordexa",
                 "launchctl bootstrap system /Library/LaunchDaemons/com.ordexa.verifier.plist",
                 "check every place against design", "self-test:"]
        at = 0
        for piece in order:
            found = text.find(piece, at)
            self.assertGreaterEqual(found, 0, "{!r} missing or out of order in:\n{}".format(piece, text))
            at = found
        runs = [x for x in text.splitlines() if " run as " in x]
        envs = [x for x in text.splitlines() if x.strip().startswith("env: ")]
        self.assertEqual(len(runs), len(envs))
        self.assertTrue(all("GIT_CONFIG_GLOBAL=/dev/null" in e and "PATH=/usr/bin:/bin:/usr/sbin:/sbin" in e
                            for e in envs))

    def test_install_refuses_a_dirty_or_other_source(self):
        folder, head = self.source()
        (folder / "extra").write_text("x", "utf-8")
        with self.assertRaises(install.Refused):
            install.install(str(folder), head, dry=True, out=io.StringIO())
        with self.assertRaises(install.Refused):
            install.install(str(folder), "0" * 40, dry=True, out=io.StringIO())

    def test_install_refuses_without_root_NOT_RUN_as_root(self):
        folder, head = self.source()
        if os.geteuid() == 0:
            self.skipTest("NOT_RUN: running as root")
        with self.assertRaises(install.Refused) as caught:
            install.install(str(folder), head, out=io.StringIO())
        self.assertIn("root", str(caught.exception))

    def test_uninstall_dry_run_plan(self):
        out = io.StringIO()
        self.assertEqual(install.uninstall(dry=True, out=out), 0)
        text = out.getvalue()
        for piece in ("launchctl bootout system/com.ordexa.verifier", "rm -f /Library/LaunchDaemons/",
                      "pkill -9 -U ordexarun", "dscl . -delete /Users/ordexarun", "dscl . -delete /Groups/ordexasign",
                      "from /private/var/at/at.deny", "rm -rf /Library/Ordexa", "rm -rf /var/ordexa",
                      "rm -rf /Users/Shared/OrdexaVerifier"):
            self.assertIn(piece, text)

    def test_requirements_lines(self):
        lines = install.requirements(REPO / "ordexa" / "verifier" / "requirements.txt")
        names = {x.split("==")[0] for x in lines}
        self.assertTrue({"pytest", "pluggy", "iniconfig", "packaging", "tomli", "exceptiongroup", "pygments",
                         "typing-extensions", "playwright", "greenlet", "pyee"} <= names)
        folder = Path(tempfile.mkdtemp(prefix="ordexa-req-"))
        self.addCleanup(shutil.rmtree, str(folder), True)
        for bad in ("pytest==8.4.2", "pytest>=8 --hash=sha256:" + "0" * 64, "-e git+https://x/y",
                    "--index-url https://evil", "pytest==8.4.2 --hash=sha256:" + "0" * 64 + " --no-binary :all:"):
            (folder / "r.txt").write_text(lines[0] + "\n" + bad + "\n", "utf-8")
            with self.assertRaises(install.Refused):
                install.requirements(folder / "r.txt")


class Pure(unittest.TestCase):
    """§3 shapes and limits, the T77 ini check, and the §3.6 verdict rules as pure functions."""

    def test_loads_limits(self):
        self.assertEqual(protocol.loads('{"a":[1,2.5,"x"]}'), {"a": [1, 2.5, "x"]})
        for text in ("1" * 21, '{"a":' + "9" * 25 + "}", "[" * 65 + "]" * 65, "[" * 200000, "NaN", "{bad"):
            with self.assertRaises(Invalid):
                protocol.loads(text)
        protocol.loads("[" * 64 + "]" * 64)

    def test_request_fields(self):
        good = {"schema": "ordexa/l2-request@1", "id": "a" * 32, "kind": "task", "name": "T-0001", "commit": "b" * 40,
                "key": "c" * 64}
        self.assertEqual(protocol.check_request(dict(good)), good)
        for change in ({"id": "A" * 32}, {"kind": "other"}, {"name": "-"}, {"kind": "suite"}, {"commit": "b" * 64},
                       {"key": "x"}, {"extra": 1}, {"schema": "x"}):
            with self.assertRaises(Invalid):
                protocol.check_request(dict(good, **change))
        with self.assertRaises(Invalid):
            protocol.check_request(dict(good), "d" * 32)

    def test_content_key_leaves_out_tool_files(self):
        rows = [b"100644 blob " + b"1" * 40 + b"\tsrc/a.py", b"100644 blob " + b"2" * 40 + b"\t.ordexa/ledger/x"]
        base = protocol.key_of(b"\0".join(rows) + b"\0")
        more = rows + [b"100644 blob " + b"3" * 40 + b"\tHANDOFF.md", b"100644 blob " + b"4" * 40 +
                       b"\tplan/DELIVERY.md"]
        self.assertEqual(base, protocol.key_of(b"\0".join(reversed(more)) + b"\0"))
        self.assertNotEqual(base, protocol.key_of(b"\0".join(rows[:1] + [b"100644 blob " + b"5" * 40 +
                                                                          b"\tplan/OTHER.md"]) + b"\0"))

    def ini(self, name, text):
        class Tree:
            blobs = {name: "x"}

            def read(self, _path):
                return text
        return jobs.ini_check(*jobs.ini(Tree()))

    def test_ini_check_T77(self):
        hits = [("pytest.ini", "[pytest]\npythonpath = /abs\n"), ("pytest.ini", "[pytest]\npythonpath = src ../up\n"),
                ("tox.ini", "[pytest]\ntestpaths = a/../../b\n"), ("setup.cfg", "[tool:pytest]\nrootdir = /x\n"),
                ("pytest.ini", "[pytest]\nconfcutdir = ..\n")]
        hits += [("pytest.ini", "[pytest]\naddopts = -q {}\n".format(a)) for a in (
            "-o x=1", "-ox=1", "--override-ini=x=1", "--override-ini x=1", "-c other.ini", "-cother.ini",
            "--config-file=o.ini", "--config-file o.ini", "--rootdir=/", "--rootdir /", "--confcutdir=/",
            "--confcutdir /", "-vc o.ini", "-qo x=1", "'-o' x=1")]
        hits += [(".pytest.ini", "[pytest]\naddopts = -o 'unbalanced\n"), ("pytest.ini", "[pytest]\nx = 1\nx = 2\n")]
        for name, text in hits:
            self.assertTrue(self.ini(name, text)[0], (name, text))
        for text in ("[pytest]\npythonpath = src lib/./x\ntestpaths = tests\naddopts = -q -rc -k 'a or o'\n",
                     "[pytest]\naddopts = -p myplugin -p no:cacheprovider --co\n"):
            self.assertEqual(self.ini("pytest.ini", text)[0], [], text)
        self.assertEqual(self.ini("pytest.ini", "[pytest]\naddopts = -p myplugin -pother\n")[1],
                         ["myplugin", "other"])
        self.assertEqual(self.ini("setup.cfg", "[metadata]\nname = x\naddopts = -o x\n"), ([], []))

    S = {"id": "s1", "kind": "task", "name": "T-0001", "commit": "c1", "tree": "t1", "key": "K", "outcome": "pass",
         "time": 1, "tokens": {"SC_0001": {"result": "passed", "runs": R3}}}

    def st(self, **change):
        return dict(self.S, **change)

    def test_task_rules(self):
        fact = {"ancestor": True, "tree": "t1", "position": 0}
        verdict = lambda ss, facts, key="K", live=("SC_0001",), queued=(): status.task_verdict(  # noqa: E731
            "T-0001", dict.fromkeys(live, 3), ss, facts, key, queued)["verdict"]
        self.assertEqual(verdict([self.st()], {"s1": fact}), "pass")
        self.assertEqual(verdict([self.st()], {"s1": fact}, key="K2"), "pending", "content key")
        self.assertEqual(verdict([self.st()], {"s1": dict(fact, ancestor=False)}), "pending", "orphan or other line")
        self.assertEqual(verdict([self.st()], {"s1": dict(fact, tree="t2")}), "pending", "tree mismatch")
        self.assertEqual(verdict([self.st()], {}), "pending", "not in D's history")
        fail = self.st(id="s2", outcome="fail", tokens={"SC_0001": {"result": "failed"}})
        self.assertEqual(verdict([self.st(), fail], {"s1": fact, "s2": fact}), "fail", "sticky: any fail at the key")
        self.assertEqual(verdict([fail, self.st()], {"s1": fact, "s2": fact}), "fail", "order does not matter")
        empty = dict(fact, position=1)
        self.assertEqual(verdict([fail], {"s2": empty}), "fail", "an empty commit on top gains nothing")
        suite = self.st(id="s3", kind="suite", name="-", outcome="ran", tokens={"SC_0001": {"result": "missing"}})
        self.assertEqual(verdict([self.st(), suite], {"s1": fact, "s3": fact}), "fail", "a suite missing the token")
        suite_ok = dict(suite, tokens={"SC_0001": {"result": "passed", "runs": R3}})
        self.assertEqual(verdict([suite_ok], {"s3": fact}), "pass", "a suite pass counts for the task")
        self.assertEqual(verdict([self.st()], {"s1": fact}, live=()), "none")
        for ignored in ("error", "none"):
            self.assertEqual(verdict([self.st(outcome=ignored, tokens={"SC_0001": {"result": "failed"}})],
                                     {"s1": fact}), "pending")
        queued = status.task_verdict("T-0001", {"SC_0001": 3}, [], {}, "K", [{"kind": "task", "name": "T-0001",
                                                                            "key": "K"}, {"kind": "suite",
                                                                                          "key": "K2"}])
        self.assertEqual((queued["verdict"], queued["queued"]), ("pending", 1))
        other = self.st(id="s4", key="K0", outcome="fail", time=5)
        out = status.task_verdict("T-0001", {"SC_0001": 3}, [self.st(), other], {"s1": fact, "s4": dict(
            fact, position=0)}, "K")
        self.assertEqual((out["verdict"], out["fails_elsewhere"], out["last"]["id"]), ("pass", 1, "s4"))

    def test_delivery_rules(self):
        fact = {"ancestor": True, "tree": "t1", "position": 0}
        suite = self.st(id="d1", kind="suite", name="-", outcome="ran", others_ok=True, tokens={
            "SC_0001": {"result": "passed", "runs": R3}, "SC_0002": {"result": "passed", "runs": R3}})
        go = lambda ss, live=("SC_0001", "SC_0002"): status.delivery_verdict(  # noqa: E731
            dict.fromkeys(live, 3), ss, {s["id"]: fact for s in ss}, "K")
        self.assertEqual(go([suite])["verdict"], "pass")
        self.assertEqual(go([suite], live=())["verdict"], "fail", "zero tokens: nothing to deliver")
        self.assertEqual(go([self.st()])["verdict"], "pending", "a task pass is not a suite")
        missing = dict(suite, id="d2", tokens={"SC_0001": {"result": "passed", "runs": R3},
                                               "SC_0002": {"result": "missing"}})
        self.assertEqual((go([suite, missing])["verdict"], go([missing])["missing"]), ("fail", ["SC_0002"]))
        failed = dict(suite, id="d3", tokens={"SC_0001": {"result": "failed"},
                                              "SC_0002": {"result": "passed", "runs": R3}})
        self.assertEqual((go([failed, suite])["verdict"], go([failed])["failed"]), ("fail", ["SC_0001"]))
        task_fail = self.st(id="d4", outcome="fail", tokens={"SC_0001": {"result": "failed"}})
        self.assertEqual(go([suite, task_fail])["verdict"], "fail", "any statement with a failed token")
        self.assertEqual(go([dict(suite, others_ok=False)])["verdict"], "fail", "untokenized tests failing")
        partial = dict(suite, tokens={"SC_0001": {"result": "passed", "runs": R3}})
        self.assertEqual(go([partial])["verdict"], "pending", "a token the suite did not name")
        out = status.audit([suite], {"d1": fact}, "K", {"T-0001": {"SC_0001": 3}, "T-0002": {"SC_0002": 3}})
        self.assertEqual(({t: v["verdict"] for t, v in out["tasks"].items()}, out["delivery"]["verdict"]),
                         ({"T-0001": "pass", "T-0002": "pass"}, "pass"))


class RootLayer(unittest.TestCase):
    """§4.1 steps 3-5: the root-only commands, checked as command lists (never run here)."""

    def test_cleanup_order_commands_NOT_RUN_as_root(self):
        calls = []

        class Recording(supervise.Host):
            def run(self, argv):
                calls.append(argv)
                return subprocess.CompletedProcess(argv, 0, "123\n" if argv[0].endswith("pgrep") and len(
                    calls) < 4 else "", "")

            def ids(self, user):
                return 461, 461
        host = Recording({"user_dir": "/var/folders/x/0", "user_temp": "/var/folders/x/T"})
        self.assertIsNone(host.cleanup("ordexarun"))
        self.assertEqual([c[0].rsplit("/", 1)[1] for c in calls[:7]], [
            "launchctl", "crontab", "pgrep", "pkill", "pgrep", "launchctl", "find"])
        self.assertEqual(calls[0], ["/bin/launchctl", "bootout", "user/461"])
        self.assertEqual(calls[1], ["/usr/bin/crontab", "-r", "-u", "ordexarun"])
        self.assertEqual(calls[3], ["/usr/bin/pkill", "-9", "-U", "ordexarun"])
        self.assertIn(["/usr/bin/find", "/private/tmp", "-xdev", "-user", "ordexarun", "-delete"], calls)
        self.assertEqual(calls[-1], ["/usr/bin/find", "/var/folders/x/T", "-mindepth", "1", "-delete"])
        self.assertEqual(host.as_user("ordexarun"), {"user": 461, "group": 461, "extra_groups": [], "umask": 0o077})
        calls.clear()

        class Stuck(Recording):
            def procs(self, user):
                return ["1"]
        self.assertIn("50 rounds", Stuck({}).cleanup("ordexarun"))


@NEEDS
class Jobs(Rig):
    """End to end: request, supervisor (single user), job, signer, statement verified with allowed_signers."""

    def test_selftest_sample_task_suite_audit(self):
        found = install.selftest(self.p, self.drain, io.StringIO(), browser=False)
        self.assertEqual(found["task"]["tokens"]["SC_0001"]["runs"], ["passed"] * 3)
        self.assertEqual(found["audit"]["key"], found["task"]["key"])
        self.assertEqual(found["audit"]["verifier"]["key"], signer.fingerprint(self.p.pub.read_text("utf-8")))
        self.assertTrue(found["suite"]["others_ok"])
        for name in (found["task"]["id"] + ".json", found["task"]["id"] + ".json.sig"):
            self.assertEqual(os.stat(str(self.p.results / name)).st_mode & 0o777, 0o644, name)

    @unittest.skipUnless(HAS_PLAYWRIGHT, "NOT_RUN: the test python has no Playwright")
    def test_playwright_selftest_NOT_RUN_without_playwright(self):
        install.selftest(self.p, self.drain, io.StringIO(), browser=True)

    def test_task_fail_three_repeats_and_redaction(self):
        self.project(files={"tests/test_sample.py": "from sample import add\n\n\ndef test_adds__SC_0001():\n"
                            "    assert add(2, 3) == 'AKIAABCDEFGHIJKLMNOP'\n"})
        found = self.run_one("task", "T-0001")
        self.assertEqual(found["outcome"], "fail")
        self.assertEqual(found["tokens"]["SC_0001"]["runs"], ["failed"] * 3)
        text = (self.p.results / (found["id"] + ".json")).read_text("utf-8")
        self.assertNotIn("AKIAABCDEFGHIJKLMNOP", text)
        self.assertIn("<redacted>", text)

    def test_none_and_unknown_task(self):
        self.project(files={".ordexa/ledger/project/task.jsonl": '{"id":"T-0001","scenarios":[]}\n'
                            '{"id":"T-0002","scenarios":["SC-0002"],"withdrawn":true}\n'})
        for name in ("T-0001", "T-0002", "T-0009"):
            found = self.run_one("task", name)
            self.assertEqual(found["outcome"], "none", name)

    def test_suite_untokenized_and_missing(self):
        self.project(files={"tests/test_other.py": "import pytest\n\n\ndef test_plain():\n    assert False\n\n\n"
                            "@pytest.mark.skip\ndef test_skipped():\n    pass\n",
                            "tests/test_sample.py": "def test_adds__SC_0001():\n    pass\n"})
        found = self.run_one("suite")
        self.assertEqual((found["outcome"], found["others_ok"]), ("ran", False))
        self.assertEqual({t: v["result"] for t, v in found["tokens"].items()}, {"SC_0001": "passed",
                                                                                 "SC_0002": "missing"})
        self.assertTrue(any("test_plain" in r for r in found["reasons"]))

    def test_tokenized_skip_is_failed(self):
        self.project(files={"tests/test_sample.py": "import pytest\nfrom sample import add\n\n\n"
                            "def test_adds__SC_0001():\n    pytest.skip('later')\n\n\n"
                            "def test_fails__SC_0002():\n    pass\n"})
        found = self.run_one("suite")
        self.assertEqual(found["tokens"]["SC_0001"]["result"], "failed")
        self.assertEqual(found["tokens"]["SC_0001"]["runs"][0], "skipped")
        self.assertEqual(found["tokens"]["SC_0002"]["result"], "passed")

    def test_result_files_listed(self):
        self.project(files={"tests/conftest.py": "", "colorsys.py": "", "src/sndhdr.py": "", "tools/plug.py":
                            "pytest_plugins = []\n", "tests/helpers/pluggy/x.py": "",
                            "pytest.ini": "[pytest]\npythonpath = src\naddopts = -p tools.plug\n"})
        found = self.run_one("task", "T-0001")
        self.assertEqual(found["outcome"], "pass", found["reasons"])
        for name in ("tests/conftest.py", "colorsys.py", "src/sndhdr.py", "tools/plug.py",
                     "pytest.ini: addopts -p tools.plug"):
            self.assertIn(name, found["result_files"])
        self.assertNotIn("tests/helpers/pluggy/x.py", found["result_files"])

    def test_ini_hit_in_pyproject_is_a_fail_T77(self):
        self.project(files={"pytest.ini": None, "pyproject.toml": '[tool.pytest.ini_options]\npythonpath = ["src"]\n'
                            'addopts = ["-q", "--override-ini=python_files=*.py"]\n'})
        found = self.run_one("task", "T-0001")
        self.assertEqual(found["outcome"], "fail")
        self.assertIn("--override-ini", found["reasons"][0])

    def test_audit_content_key_ancestry_orphan_empty_commit(self):
        c1 = self.project()
        task = self.run_one("task", "T-0001", c1)
        self.assertEqual(task["outcome"], "pass")
        empty = self.commit({}, "empty", empty=True)
        audit = self.run_one("audit", "-", empty)
        self.assertEqual(audit["tasks"]["T-0001"]["verdict"], "pass")
        self.assertEqual(audit["tasks"]["T-0001"]["statements"], [task["id"]])
        self.assertEqual(audit["tasks"]["T-0002"]["verdict"], "pending")
        self.assertEqual(audit["delivery"]["verdict"], "pending")
        orphan = git(self.repo, "commit-tree", c1 + "^{tree}", "-m", "orphan")
        git(self.repo, "update-ref", "refs/heads/orphan", orphan)
        audit = self.run_one("audit", "-", orphan)
        self.assertEqual(audit["tasks"]["T-0001"]["verdict"], "pending", "an orphan with the same tree")
        changed = self.commit({"src/sample.py": "def add(a, b):\n    return b + a\n"})
        audit = self.run_one("audit", "-", changed)
        self.assertEqual(audit["tasks"]["T-0001"]["verdict"], "pending", "other content")
        self.assertEqual(audit["tasks"]["T-0001"]["last"]["id"], task["id"])

    def test_sticky_fail_and_drop_rules(self):
        self.project(files={"tests/test_sample.py": "def test_adds__SC_0001():\n    assert False\n"})
        fail = self.run_one("task", "T-0001")
        self.assertEqual(fail["outcome"], "fail")
        again = self.queue("task", "T-0001", fail["commit"])
        self.drain()
        self.assertFalse((self.p.results / (again + ".json")).exists(), "dropped: same kind, name and commit")
        self.assertIn("dropped", (self.p.work / "supervisor.log").read_text("utf-8"))
        empty = self.commit({}, "retry", empty=True)
        rerun = self.run_one("task", "T-0001", empty)  # P2d-1b item 4: another commit, same key, runs
        self.assertEqual(rerun["outcome"], "fail")
        audit = self.run_one("audit", "-", empty)
        self.assertEqual(audit["tasks"]["T-0001"]["verdict"], "fail")
        self.assertEqual(audit["delivery"]["verdict"], "fail")
        second = self.run_one("audit", "-", empty)
        self.assertEqual(second["outcome"], "audited", "audits are never dropped")

    def test_queued_request_keeps_pending(self):
        head = self.project()
        waiting = self.queue("suite", "-", head)
        audit = self.queue("audit", "-", head)
        os.utime(str(self.p.queue / (audit + ".json")), ns=(1, 1))  # the audit is picked first
        sup = self.supervisor()
        sup.once()
        found = self.statement(audit)
        self.assertEqual((found["tasks"]["T-0001"]["verdict"], found["tasks"]["T-0001"]["queued"]), ("pending", 1))
        self.assertEqual(found["delivery"]["queued"], 1)
        self.assertTrue((self.p.queue / (waiting + ".json")).exists())

    def test_heartbeat(self):
        self.project()
        self.queue("task", "T-0001")
        sup = self.drain()
        beat = json.loads(self.p.heartbeat.read_text("utf-8"))
        self.assertEqual((beat["queued"], beat["current"], beat["halted"], beat["verifier"]), (0, None, None,
                                                                                               "harness"))
        self.assertIn("cleanup ordexarun", sup.host.not_run)
        self.assertEqual(os.listdir(str(self.p.run)), [])
        self.assertEqual([n for n in os.listdir(str(self.p.work)) if n != "supervisor.log"], [])


@NEEDS
class Errors(Rig):
    """§3.3: every error cause becomes a signed ``error`` statement that never counts."""

    def error_of(self, ident):
        found = self.statement(ident)
        self.assertEqual(found["outcome"], "error")
        return found["reasons"][0]

    def test_bad_bundle_prerequisites_and_ref(self):
        c1 = self.project()
        c2 = self.commit({"src/x.py": ""})
        ident = self.queue("task", "T-0001", c2)
        bundle = self.p.queue / (ident + ".bundle")
        git(self.repo, "update-ref", "refs/ordexa/l2/" + ident, c2)
        os.unlink(str(bundle))
        git(self.repo, "bundle", "create", str(bundle), "{}..refs/ordexa/l2/{}".format(c1, ident))
        other = self.queue("task", "T-0001", c2)
        git(self.repo, "update-ref", "refs/other", c2)
        os.unlink(str(self.p.queue / (other + ".bundle")))
        git(self.repo, "bundle", "create", str(self.p.queue / (other + ".bundle")), "refs/other")
        garbage = self.queue("suite", "-", c2)
        (self.p.queue / (garbage + ".bundle")).write_bytes(b"# v2 git bundle\nnot really\n")
        self.drain()
        self.assertIn("prerequisites", self.error_of(ident))
        self.assertIn("exactly refs/ordexa/l2/", self.error_of(other))
        self.assertIn("bad bundle", self.error_of(garbage))

    def test_key_mismatch_and_commit_mismatch_T81(self):
        head = self.project()
        ident = self.queue("task", "T-0001", head)
        path = self.p.queue / (ident + ".json")
        path.write_text(json.dumps(dict(json.loads(path.read_text("utf-8")), key="0" * 64)), "utf-8")
        second = self.queue("task", "T-0001", head)
        path = self.p.queue / (second + ".json")
        first = git(self.repo, "rev-list", "--max-parents=0", "HEAD")
        self.commit({"src/y.py": ""})
        path.write_text(json.dumps(dict(json.loads(path.read_text("utf-8")), commit=git(
            self.repo, "rev-parse", "HEAD"))), "utf-8")
        self.drain()
        self.assertIn("key mismatch", self.error_of(ident))
        self.assertIn("not the request's commit", self.error_of(second))
        self.assertTrue(first)

    def test_canary_failed(self):
        self.project()
        self.tools["python"], keep = "/usr/bin/python3", self.tools["python"]
        self.p.tools.write_text(json.dumps(self.tools), "utf-8")
        ident = self.queue("task", "T-0001")
        sup = self.supervisor()
        sup.child = lambda sub: [keep, "-I", "-B", str(LAUNCHER), sub, "--base", str(self.base)]
        sup.drain()
        self.assertIn("canary failed", self.error_of(ident))

    def test_timeout_crash_malformed_restart(self):
        self.project()
        slow = self.queue("task", "T-0001")
        sup = self.supervisor()
        old = dict(supervise.TIMEOUT)
        supervise.TIMEOUT["task"] = 0.2
        try:
            sup.drain()
        finally:
            supervise.TIMEOUT.update(old)
        self.assertEqual(self.error_of(slow), "timeout")
        for code, want in (("import sys; sys.exit(3)", "no message from the job (exit 3)"),
                           ("import os, sys; os.write(int(sys.argv[-1]), b'{bad'); sys.exit(0)", "malformed message"),
                           ("import os, sys; os.write(int(sys.argv[-1]), b'{}'); sys.exit(-9)", "crashed or was")):
            ident = self.queue("suite")
            sup = self.supervisor()
            real = sup.child
            sup.child = lambda sub, real=real, code=code: [sys.executable, "-c", code] if sub == "job" else real(sub)
            sup.drain()
            self.assertIn(want, self.error_of(ident))
        ident = "e" * 32
        for folder in (self.p.work / ident, self.p.run / ident):
            folder.mkdir()
        self.drain()
        self.assertEqual(self.error_of(ident), "supervisor restarted")
        self.assertFalse((self.p.run / ident).exists() or (self.p.work / ident).exists())

    def test_queue_files_T75(self):
        self.project()
        outside = self.base / "outside.json"
        cases = {}
        ident = self.queue("task", "T-0001")
        path = self.p.queue / (ident + ".json")
        outside.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(outside)
        cases[ident] = "invalid request"
        ident = self.queue("task", "T-0001")
        os.link(str(self.p.queue / (ident + ".bundle")), str(self.base / "hard"))
        cases[ident] = "invalid request: the bundle is not a regular file"
        ident = self.queue("task", "T-0001")
        path = self.p.queue / (ident + ".json")
        path.unlink()
        os.mkfifo(str(path))
        cases[ident] = "invalid request"
        ident = self.queue("task", "T-0001")
        (self.p.queue / (ident + ".json")).write_text(" " * 5000 + "{}", "utf-8")
        cases[ident] = "invalid request: not a regular file with one link within 4096"
        ident = self.queue("task", "T-0001")
        (self.p.queue / (ident + ".json")).write_text('{"schema": [', "utf-8")
        cases[ident] = "invalid request"
        ident = self.queue("task", "T-0001")
        bundle = self.p.queue / (ident + ".bundle")
        (self.base / "b").write_bytes(bundle.read_bytes())
        bundle.unlink()
        bundle.symlink_to(self.base / "b")
        cases[ident] = "invalid request"
        self.drain()
        for ident, want in cases.items():
            self.assertTrue(self.error_of(ident).startswith(want), (ident, want, self.error_of(ident)))
        self.assertTrue(outside.exists() and (self.base / "b").exists() and (self.base / "hard").exists())
        self.assertEqual(os.listdir(str(self.p.queue)), [])
        logged = [e["id"] for e in self.log()]
        self.assertEqual(sorted(logged), sorted(cases))
        again = "f" * 32
        (self.p.queue / (again + ".json")).write_text("{}", "utf-8")
        os.utime(str(self.p.queue / (again + ".json")), ns=(1, 1))
        first = next(iter(cases))
        (self.p.queue / (first + ".json")).write_text("{}", "utf-8")
        self.drain()
        self.assertEqual([e["id"] for e in self.log()].count(first), 1, "an ID already in the log is dropped")
        self.assertIn(again, [e["id"] for e in self.log()])

    def test_signer_writes_once(self):
        envelope = json.dumps({"id": "a" * 32, "reason": "test"}).encode("utf-8")
        self.assertEqual(signer.main(self.p, io.BytesIO(envelope)), 0)
        before = (self.p.results / ("a" * 32 + ".json")).read_bytes()
        with self.assertRaises(FileExistsError):
            signer.main(self.p, io.BytesIO(envelope))
        self.assertEqual(before, (self.p.results / ("a" * 32 + ".json")).read_bytes())
        self.assertEqual(signer.main(self.p, io.BytesIO(b"[" * 100000)), 2)
        self.assertEqual(signer.main(self.p, io.BytesIO(b'{"id": "../x"}')), 2)
        self.assertEqual(len(self.log()), 1)

    def test_request_command(self):
        head = self.project()
        env = dict(os.environ, ORDEXA_VERIFIER_DIR=str(self.p.drop))
        done = subprocess.run([sys.executable, "-I", str(LAUNCHER), "request", str(self.repo), "task", "T-0001", head],
                              capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        ident = done.stdout.strip()
        self.assertEqual(sorted(os.listdir(str(self.p.queue))), [ident + ".bundle", ident + ".json"])
        value = json.loads((self.p.queue / (ident + ".json")).read_text("utf-8"))
        self.assertEqual((value["commit"], value["key"]), (head, protocol.Git().key(self.repo, head)))
        self.assertEqual(git(self.repo, "for-each-ref", "refs/ordexa/"), "")
        bad = subprocess.run([sys.executable, "-I", str(LAUNCHER), "request", str(self.repo), "task", "-", head],
                             capture_output=True, text=True, env=env)
        self.assertEqual(bad.returncode, 1)


if __name__ == "__main__":
    unittest.main()
