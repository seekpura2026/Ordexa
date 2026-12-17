"""``install`` and ``uninstall`` (design §5): the steps in order, every child with one fixed environment; the
on-disk check against §2; the self-test with a built-in sample. ``--dry-run`` needs no root: it prints every action
and every child argv, in order, with its environment, and changes nothing."""
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ordexa.verifier import places as layout, protocol
from ordexa.verifier.places import LABEL, USERS, Places

ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": "/var/root", "LANG": "en_US.UTF-8",
       "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
GIT = ["/usr/bin/git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "safe.directory=*"]
REQUIREMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*==[A-Za-z0-9.]+( --hash=sha256:[0-9a-f]{64})+$")
DENY = ("/private/var/at/cron.deny", "/private/var/at/at.deny")
COPIED = ("bin", "ordexa", "ordexa_runtime")
SHADOW = ("import json, os, pkgutil, sys, sysconfig\n"
          "paths = [sysconfig.get_paths()[k] for k in ('stdlib', 'platstdlib', 'purelib', 'platlib')]\n"
          "paths += [os.path.join(sysconfig.get_paths()['stdlib'], 'lib-dynload')]\n"
          "names = set(sys.builtin_module_names) | {m.name for m in pkgutil.iter_modules(paths)}\n"
          "print(json.dumps(sorted(n for n in names if not n.startswith('_') or n in ('_pytest',))))\n")
SAMPLE = {
    ".ordexa/config.json": "{}\n",
    ".ordexa/ledger/project/requirement.jsonl": '{"id":"R-0001","statement":"add adds","priority":"MUST"}\n',
    ".ordexa/ledger/project/scenario.jsonl": "".join(
        '{{"id":"SC-000{0}","token":"SC_000{0}","requirement":"R-0001"}}\n'.format(n) for n in (1, 2, 3)),
    ".ordexa/ledger/project/task.jsonl": '{"id":"T-0001","scenarios":["SC-0001","SC-0003"],"write_scope":["src/"]}\n'
                                        '{"id":"T-0002","scenarios":["SC-0002"],"write_scope":["src/"]}\n',
    "pytest.ini": "[pytest]\npythonpath = src\n",
    "src/sample.py": "def add(a, b):\n    return a + b\n",
    "tests/test_sample.py": "from sample import add\n\n\ndef test_adds__SC_0001():\n    assert add(2, 3) == 5\n\n\n"
                            "def test_fails__SC_0002():\n    assert add(2, 2) == 5\n",
    "tests/test_browser.py": "def test_page__SC_0003():\n    from playwright.sync_api import sync_playwright\n"
                             "    with sync_playwright() as p:\n        browser = p.chromium.launch(headless=True)\n"
                             "        page = browser.new_page()\n        page.set_content('<h1>ok</h1>')\n"
                             "        assert page.inner_text('h1') == 'ok'\n        browser.close()\n"}
EXPECTED = {"task": ("pass", {"SC_0001": "passed", "SC_0003": "passed"}),
            "suite": ("ran", {"SC_0001": "passed", "SC_0002": "failed", "SC_0003": "passed"})}


class Refused(Exception):
    pass


class Plan:
    """Prints each action as it goes; runs it unless dry."""

    def __init__(self, dry, out=None):
        self.dry, self.out, self.number = dry, out or sys.stdout, 0

    def say(self, text):
        self.number += 1
        print("[{:02d}] {}".format(self.number, text), file=self.out)

    def run(self, argv, user="root", env=None, check=True, data=None):
        env = dict(env or ENV)
        self.say("run as {}: {}\n     env: {}".format(user, " ".join(shlex.quote(str(a)) for a in argv), " ".join(
            "{}={}".format(k, env[k]) for k in sorted(env))))
        if self.dry:
            return "<output of {}>".format(os.path.basename(str(argv[0])))
        extra = {} if user == "root" else {"user": user, "group": user, "extra_groups": [], "umask": 0o022}
        done = subprocess.run([str(a) for a in argv], env=env, input=data, capture_output=True, text=True,
                              timeout=3600, **extra)
        if check and done.returncode:
            raise Refused("{} failed: {}".format(argv[0], (done.stderr or done.stdout).strip()[-400:]))
        return done.stdout.strip()

    def do(self, text, action=None, *args):
        self.say(text)
        if not self.dry and action:
            return action(*args)
        return None


def requirements(path):
    """The requirement lines, or Refused when any line has another form (§4.3)."""
    lines = [x for x in Path(path).read_text("utf-8").splitlines() if x.strip() and not x.startswith("#")]
    bad = [x for x in lines if not REQUIREMENT.match(x)]
    if bad or not lines:
        raise Refused("requirements.txt: a line is not name==version --hash=sha256:<hex>: {}".format(bad[:1]))
    return lines


def free_ids(plan):
    """One number in 450-499 unused as a UID and a GID, per verifier user (existing users keep theirs)."""
    if plan.dry:
        return {u: ("<id of {}>".format(u), "<id of {}>".format(u)) for u in USERS}
    used = set()
    for kind in (["/Users", "UniqueID"], ["/Groups", "PrimaryGroupID"]):
        used |= {int(x.split()[-1]) for x in plan.run(["/usr/bin/dscl", ".", "-list"] + kind).splitlines()
                 if x.split() and x.split()[-1].isdigit()}
    found = {}
    for user in USERS:
        try:
            import pwd
            entry = pwd.getpwnam(user)
            found[user] = (entry.pw_uid, entry.pw_gid)
        except KeyError:
            number = min(n for n in range(450, 500) if n not in used)
            used.add(number)
            found[user] = (number, number)
    return found


def users(plan, ids, made):
    """Step 1: hidden users and groups, no login; cron and at denied for ordexarun."""
    for user in USERS:
        if user in made:
            continue
        uid, gid = ids[user]
        for target, pairs in (("/Groups/" + user, [("PrimaryGroupID", gid), ("Password", "*")]), (
                "/Users/" + user, [("UniqueID", uid), ("PrimaryGroupID", gid), ("UserShell", "/usr/bin/false"),
                                   ("NFSHomeDirectory", "/var/empty"), ("Password", "*"), ("IsHidden", "1"),
                                   ("RealName", "Ordexa verifier " + user[6:])])):
            plan.run(["/usr/bin/dscl", ".", "-create", target])
            for key, value in pairs:
                plan.run(["/usr/bin/dscl", ".", "-create", target, key, value])
    for path in DENY:
        plan.do("append 'ordexarun' to {} (unless present)".format(path), _deny, path)


def _deny(path):
    text = Path(path).read_text("utf-8") if os.path.exists(path) else ""
    if "ordexarun" not in text.split():
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(("" if not text or text.endswith("\n") else "\n") + "ordexarun\n")


def copy_code(source, target, commit):
    for name in COPIED:
        shutil.rmtree(str(target / name), ignore_errors=True)
        shutil.copytree(str(Path(source) / name), str(target / name), symlinks=False,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (target / "COMMIT").write_text(commit + "\n", "utf-8")


def write_file(path, text, mode=0o644):
    temp = Path(str(path) + ".new")
    temp.write_text(text, "utf-8")
    os.chmod(str(temp), mode)
    os.replace(str(temp), str(path))


def plist(p):
    args = "".join("<string>{}</string>".format(a) for a in (p.venv / "bin" / "python", "-I", "-B", p.verifier / "bin"
                                                             / "ordexa-verifier", "supervise"))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0"><dict>'
            "<key>Label</key><string>{}</string><key>ProgramArguments</key><array>{}</array>"
            "<key>UserName</key><string>root</string><key>RunAtLoad</key><true/><key>KeepAlive</key><true/>"
            "<key>EnvironmentVariables</key><dict><key>PATH</key><string>/usr/bin:/bin</string>"
            "<key>LANG</key><string>en_US.UTF-8</string></dict><key>StandardErrorPath</key>"
            "<string>{}</string></dict></plist>\n").format(LABEL, args, p.var / "supervisor.err")


def refuse_unless(plan, source, commit, dry):
    """Root (unless dry), macOS, and ``source`` at ``commit`` with a clean tree."""
    if not dry and os.geteuid() != 0:
        raise Refused("run as root (the setup line of design §5)")
    if platform.system() != "Darwin":
        raise Refused("macOS only in P2 (Linux and Windows forms are P5)")
    if not protocol.COMMIT.match(commit or ""):
        raise Refused("--commit must be a full 40-hex commit")
    at = subprocess.run(GIT + ["-C", str(source), "rev-parse", "HEAD"], capture_output=True, text=True, env=ENV)
    dirty = subprocess.run(GIT + ["-C", str(source), "status", "--porcelain", "--untracked-files=all"],
                           capture_output=True, text=True, env=ENV)
    plan.say("check: {} is at {} with a clean tree".format(source, commit))
    if at.stdout.strip() != commit or at.returncode or dirty.returncode or dirty.stdout.strip():
        raise Refused("{} is not at {} with a clean tree".format(source, commit))


def install(source, commit, dry=False, out=None, wait=None):
    """``ordexa-verifier install --commit <hash> --source <dir>`` (§5 steps 1-7)."""
    plan, p = Plan(dry, out), Places()
    refuse_unless(plan, source, commit, dry)
    reqs = requirements(Path(source) / "ordexa" / "verifier" / "requirements.txt")
    plan.run(["/bin/launchctl", "bootout", "system/" + LABEL], check=False)
    made = set() if dry else {u for u in USERS if subprocess.run(["/usr/bin/id", "-u", u], capture_output=True,
                                                                 env=ENV).returncode == 0}
    ids = free_ids(plan)
    users(plan, ids, made)
    owners = dict(ids, root=(0, 0))
    plan.do("make the places of design §2 (owners and modes from the table)", _create, p, owners)
    plan.do("copy {} from {} into {}; write COMMIT".format(", ".join(COPIED), source, p.verifier), copy_code,
            source, p.verifier, commit)
    plan.run(["/usr/bin/python3", "-I", "-m", "venv", "--clear", p.venv])
    plan.run([p.venv / "bin" / "python", "-I", "-m", "pip", "install", "--isolated", "--no-input",
              "--only-binary=:all:", "--no-deps", "--require-hashes", "--index-url", "https://pypi.org/simple",
              "-r", p.verifier / "ordexa" / "verifier" / "requirements.txt"])
    plan.say("requirements: " + ", ".join(x.split(" ")[0] for x in reqs))
    plan.run([p.venv / "bin" / "python", "-I", "-m", "playwright", "install", "chromium"],
             env=dict(ENV, PLAYWRIGHT_BROWSERS_PATH=str(p.browsers)))
    plan.run(["/usr/sbin/chown", "-R", "root:wheel", p.lib])
    plan.run(["/bin/chmod", "-R", "go-w", p.lib])
    tools = {"git": plan.run(["/usr/bin/xcrun", "-f", "git"]), "ssh_keygen": "/usr/bin/ssh-keygen",
             "python": str(p.venv / "bin" / "python"), "shadow": plan.run([p.venv / "bin" / "python", "-I", "-c",
                                                                            SHADOW]),
             "user_dir": plan.run(["/usr/bin/getconf", "DARWIN_USER_DIR"], user="ordexarun"),
             "user_temp": plan.run(["/usr/bin/getconf", "DARWIN_USER_TEMP_DIR"], user="ordexarun")}
    plan.do("write {} (git, ssh-keygen, python, ordexarun's DARWIN_USER_DIR and DARWIN_USER_TEMP_DIR, the "
            "shadow-name list)".format(p.tools), lambda: write_file(p.tools, json.dumps(dict(tools, shadow=json.loads(
                tools["shadow"])), indent=1, sort_keys=True)))
    if dry or not p.key.exists():
        plan.run(["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "ordexa-verifier", "-f", p.key],
                 user="ordexasign", env=dict(ENV, HOME="/var/empty"))
    plan.do("keep an existing key; write {} and {}".format(p.pub, p.allowed), publish_key, p)
    plan.do("create {} (ordexasign, 644) unless present".format(p.logfile), _touch, p.logfile, owners["ordexasign"])
    plan.do("write " + str(p.plist), write_file, p.plist, plist(p))
    plan.run(["/bin/launchctl", "bootstrap", "system", p.plist])
    plan.do("check every place against design §2 on disk", lambda: _checked(p, owners))
    plan.say("self-test: a sample with a passing token, a failing token and a headless Playwright test, queued as "
             "task, suite and audit; statements verified with " + str(p.allowed))
    if not dry:
        selftest(p, wait or poll, out)
    return 0


def publish_key(p):
    pub = Path(str(p.key) + ".pub").read_text("utf-8").strip()
    write_file(p.pub, pub + "\n")
    write_file(p.allowed, 'ordexa-verifier namespaces="{}" {}\n'.format(protocol.NAMESPACE, " ".join(
        pub.split()[:2])))


def _touch(path, owner):
    if not path.exists():
        path.write_text("", "utf-8")
    os.chown(str(path), *owner)
    os.chmod(str(path), 0o644)


def _create(p, owners):
    try:
        layout.create(p, owners)
    except ValueError as exc:
        raise Refused(str(exc))


def _checked(p, owners):
    problems = layout.check(p, owners)
    if problems:
        raise Refused("places do not match design §2:\n  " + "\n  ".join(problems[:20]))


def sample(folder, browser=True):
    """The built-in sample as a committed repository; returns its HEAD."""
    for rel, text in SAMPLE.items():
        if not browser:
            text = text.replace('"SC-0001","SC-0003"', '"SC-0001"').replace(
                '{"id":"SC-0003","token":"SC_0003","requirement":"R-0001"}\n', "")
        if browser or "browser" not in rel:
            path = Path(folder) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, "utf-8")
    env = dict(ENV, GIT_AUTHOR_NAME="ordexa", GIT_AUTHOR_EMAIL="ordexa@invalid", GIT_COMMITTER_NAME="ordexa",
               GIT_COMMITTER_EMAIL="ordexa@invalid", HOME=str(folder))
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "sample"]):
        subprocess.run(GIT + ["-C", str(folder)] + args, check=True, capture_output=True, env=env)
    return subprocess.run(GIT + ["-C", str(folder), "rev-parse", "HEAD"], check=True, capture_output=True,
                          text=True, env=env).stdout.strip()


def poll(p, ids, limit=3600):
    end = time.time() + limit
    while time.time() < end and not all((p.results / (i + ".json.sig")).exists() for i in ids):
        time.sleep(3)


def verify(p, ident, ssh_keygen="/usr/bin/ssh-keygen"):
    """The statement, if its signature verifies with ``allowed_signers``; else Refused."""
    path = p.results / (ident + ".json")
    if not os.path.exists(str(path) + ".sig"):
        raise Refused("statement {} is not signed".format(ident))
    with open(str(path), "rb") as handle:
        done = subprocess.run([ssh_keygen, "-Y", "verify", "-f", str(p.allowed), "-I", "ordexa-verifier", "-n",
                               protocol.NAMESPACE, "-s", str(path) + ".sig"], stdin=handle, capture_output=True,
                              env={"PATH": "/usr/bin:/bin"})
    if done.returncode:
        raise Refused("statement {} does not verify: {}".format(ident, done.stderr.decode("utf-8", "replace")))
    return json.loads(path.read_text("utf-8"))


def selftest(p, wait, out=None, browser=True):
    """§5 step 7: task, suite, then audit of the sample; each statement verified; prints the fingerprint."""
    folder = tempfile.mkdtemp(prefix="ordexa-selftest-")
    try:
        head = sample(folder, browser)
        expected = {k: (v[0], {t: r for t, r in v[1].items() if browser or t != "SC_0003"})
                    for k, v in EXPECTED.items()}
        made = {k: protocol.request(folder, k, n, head, p.queue)["id"] for k, n in (("task", "T-0001"),
                                                                                  ("suite", "-"))}
        wait(p, list(made.values()))
        made["audit"] = protocol.request(folder, "audit", "-", head, p.queue)["id"]
        wait(p, [made["audit"]])
        found = {k: verify(p, i) for k, i in made.items()}
        for kind, (outcome, tokens) in expected.items():
            got = {t: v["result"] for t, v in found[kind]["tokens"].items()}
            if found[kind]["outcome"] != outcome or got != tokens:
                raise Refused("self-test {}: {} {}, want {} {}".format(kind, found[kind]["outcome"], got, outcome,
                                                                    tokens))
        tasks = {t: v["verdict"] for t, v in found["audit"]["tasks"].items()}
        if tasks != {"T-0001": "pass", "T-0002": "fail"} or found["audit"]["delivery"]["verdict"] != "fail":
            raise Refused("self-test audit: {} delivery {}".format(tasks, found["audit"]["delivery"]["verdict"]))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print("self-test: ok", file=out or sys.stdout)
    print("fingerprint: " + found["audit"]["verifier"]["key"], file=out or sys.stdout)
    return found


def uninstall(dry=False, out=None):
    """``ordexa-verifier uninstall``: removes everything §5 lists; old statements can no longer be checked."""
    plan, p = Plan(dry, out), Places()
    if not dry and os.geteuid() != 0:
        raise Refused("run as root")
    if platform.system() != "Darwin":
        raise Refused("macOS only in P2")
    plan.run(["/bin/launchctl", "bootout", "system/" + LABEL], check=False)
    plan.run(["/bin/rm", "-f", p.plist])
    for user in USERS:
        plan.run(["/usr/bin/pkill", "-9", "-U", user], check=False)
        plan.run(["/usr/bin/crontab", "-r", "-u", user], check=False)
        plan.run(["/usr/bin/dscl", ".", "-delete", "/Users/" + user], check=False)
        plan.run(["/usr/bin/dscl", ".", "-delete", "/Groups/" + user], check=False)
    for path in DENY:
        plan.do("remove the line 'ordexarun' from " + path, _undeny, path)
    for path in (p.lib, p.var, p.drop):
        plan.run(["/bin/rm", "-rf", path])
    return 0


def _undeny(path):
    if os.path.exists(path):
        lines = Path(path).read_text("utf-8").splitlines()
        Path(path).write_text("".join(x + "\n" for x in lines if x.strip() != "ordexarun"), "utf-8")
