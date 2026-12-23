"""P2d-alt builder side (docs/design/P2d-alt.md): init/doctor configuration, automatic task/suite requests at
close, signed-statement verification and statuses (DONE@L2, L2 pending, L2 error, L2 failed, no L2 needed),
DELIVERY.md/HANDOFF.md/next/verify output, E18 and E21. No Docker needed: a fake verifier base is signed with the
real ssh-keygen."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from build_support import ADD_SRC, ADD_TEST, DIV_SRC, DIV_TEST, PYTHON
from support import REPO, ProjectCase

sys.path.insert(0, str(REPO))

from ordexa import coord  # noqa: E402
from ordexa.project import canonical  # noqa: E402
from ordexa.verifier import builder, container, protocol  # noqa: E402
from ordexa.verifier import sign as l2sign  # noqa: E402
from ordexa.verifier import status as l2status  # noqa: E402

SSH = shutil.which("ssh-keygen") or ("/usr/bin/ssh-keygen" if os.access("/usr/bin/ssh-keygen", os.X_OK) else None)
NEEDS_SSH = unittest.skipUnless(SSH, "NOT_RUN: no ssh-keygen")
NEEDS_BUILD = unittest.skipUnless(PYTHON, "set ORDEXA_TEST_PYTHON to a Python with pytest to run building tests")
R3 = ["passed"] * 3


def make_base(folder=None):
    """A minimal verifier base (layout as container.AltPlaces): key, pub, allowed_signers, COMMIT, tools, log."""
    base = Path(folder) if folder is not None else Path(tempfile.mkdtemp(prefix="ordexa-vbase-"))
    for name in ("queue", "results", "log", "keys", "code", "work"):
        path = base / name
        path.mkdir(parents=True, exist_ok=True)
    key = base / "keys" / "id_ed25519"
    if not key.exists():
        subprocess.run([SSH, "-q", "-t", "ed25519", "-N", "", "-C", "ordexa-verifier", "-f", str(key)],
                       check=True)
    pub = Path(str(key) + ".pub").read_text("utf-8").strip()
    (base / "verifier.pub").write_text(pub + "\n", "utf-8")
    (base / "allowed_signers").write_text('ordexa-verifier namespaces="{}" {}\n'.format(
        protocol.NAMESPACE, " ".join(pub.split()[:2])), "utf-8")
    (base / "COMMIT").write_text("b" * 40 + "\n", "utf-8")
    (base / "tools.json").write_text(json.dumps({"ssh_keygen": SSH, "git": shutil.which("git") or "/usr/bin/git",
                                                 "python": PYTHON or sys.executable, "shadow": []}), "utf-8")
    (base / "log" / "results.log").write_text("", "utf-8")
    return base


def clean_base(base):
    """Drop queue, results and log content between tests (keep the key and public files)."""
    for name in ("queue", "results"):
        folder = base / name
        for item in folder.iterdir() if folder.is_dir() else []:
            if item.is_dir() and not item.is_symlink():
                shutil.rmtree(str(item), ignore_errors=True)
            else:
                item.unlink()
    (base / "log" / "results.log").write_text("", "utf-8")


def fingerprint(base):
    return l2sign.fingerprint((base / "verifier.pub").read_text("utf-8"))


def requests(base):
    """The valid request objects currently in <base>/queue, oldest first."""
    found = []
    for path in sorted((base / "queue").glob("*.json")):
        if protocol.ID.match(path.name[:-5]):
            value = protocol.loads(path.read_text("utf-8"))
            found.append(protocol.check_request(value, path.name[:-5]))
    return found


def git_key(root, commit):
    git = protocol.Git(hardened=False)
    return git.key(str(root), commit), git.text(str(root), "rev-parse", commit + "^{tree}")


def write_statement(base, root, ident, kind, name, commit, outcome, tokens, others_ok=None, reasons=()):
    """Sign and write one statement through the verifier's signer (real ssh-keygen signature and log line)."""
    key, tree = git_key(root, commit)
    statement = {"schema": "ordexa/l2@1", "id": ident, "kind": kind, "name": name, "commit": commit,
                 "tree": tree, "key": key, "outcome": outcome, "tokens": tokens, "result_files": [],
                 "reasons": list(reasons)}
    if kind == "suite":
        statement["others_ok"] = True if others_ok is None else others_ok
    l2sign.write(statement, container.AltPlaces(base), {"ssh_keygen": SSH})
    return statement


def write_audit(base, root, ident, commit, tasks, delivery):
    """Sign and write one audit statement through the verifier's signer (real signature and log line)."""
    key, tree = git_key(root, commit)
    statement = {"schema": "ordexa/l2@1", "id": ident, "kind": "audit", "name": "-", "commit": commit,
                 "tree": tree, "key": key, "outcome": "audited", "tokens": {}, "result_files": [],
                 "reasons": [], "tasks": tasks, "delivery": delivery}
    l2sign.write(statement, container.AltPlaces(base), {"ssh_keygen": SSH})
    return statement


def live_map(root):
    return builder._live(coord.Context(root).ledger)


def tokens_for(root, req, outcome="passed", failing=()):
    """Per-token results for a request at the current ledger: tokens from the task or every live task."""
    live = live_map(root)
    tokens = live.get(req["name"]) if req["kind"] == "task" else {
        t: n for values in live.values() for t, n in values.items()}
    out = {}
    for token, need in sorted((tokens or {"SC_UNKNOWN": 3}).items()):
        result = "failed" if token in failing else "passed"
        runs = ["failed" if result == "failed" else "passed"] * max(3, need)
        out[token] = {"result": result, "nodes": ["tests/test_{}.py::test_{}".format(token.lower(), token.lower())],
                      "runs": runs, "first": "assertion" if result == "failed" else ""}
    return out


def answer(base, root, req, outcome="pass", failing=()):
    """Write a signed statement answering one request and remove its queue files."""
    kind, name, commit = req["kind"], req["name"], req["commit"]
    if outcome == "error":
        statement = write_statement(base, root, req["id"], kind, name, commit, "error", {},
                                    reasons=["timeout"])
    else:
        tokens = tokens_for(root, req, failing=failing)
        statement = write_statement(base, root, req["id"], kind, name, commit, outcome, tokens,
                                    others_ok=True, reasons=["{} failed".format(t) for t in failing])
    for suffix in (".json", ".bundle"):
        path = base / "queue" / (req["id"] + suffix)
        if path.exists():
            path.unlink()
    return statement


@NEEDS_SSH
class ConfigTests(ProjectCase):
    """init --verifier, env adoption, doctor verifier line and the unconfigured path."""

    def base(self):
        base = make_base()
        self.addCleanup(shutil.rmtree, str(base), True)
        return base

    def test_init_verifier_writes_key_and_dir(self):
        base = self.base()
        code, out = self.ordexa("init", "--verifier", str(base), expect=0)
        self.assertIn("Set config verifier to {}".format(fingerprint(base)), out)
        config = json.loads((self.root / ".ordexa" / "config.json").read_text("utf-8"))
        self.assertEqual(config["verifier"], {"key": fingerprint(base), "dir": str(base.resolve())})
        self.assertEqual(config["profile"], "DELIVERY")
        # an existing verifier is kept when init runs again without --verifier
        self.ordexa("init", "--lang", "en", expect=0)
        config = json.loads((self.root / ".ordexa" / "config.json").read_text("utf-8"))
        self.assertEqual(config["verifier"]["key"], fingerprint(base))
        second = self.base()
        self.ordexa("init", "--verifier", str(second), expect=0)
        config = json.loads((self.root / ".ordexa" / "config.json").read_text("utf-8"))
        self.assertEqual(config["verifier"]["dir"], str(second.resolve()))
        # a bad explicit folder is refused and writes nothing
        self.ordexa("init", "--verifier", str(self.root / "nope"), expect=1)
        bad = self.root / "bad"
        bad.mkdir()
        out = self.ordexa("init", "--verifier", str(bad), expect=1)[1]
        self.assertIn("--verifier", out)
        self.assertIn("verifier.pub", out)

    def test_init_adopts_ORDEXA_VERIFIER_DIR_when_pub_exists(self):
        base = self.base()
        self.ordexa("init", expect=0, env={"ORDEXA_VERIFIER_DIR": str(base)})
        config = json.loads((self.root / ".ordexa" / "config.json").read_text("utf-8"))
        self.assertEqual(config["verifier"]["dir"], str(base.resolve()))
        empty = Path(tempfile.mkdtemp(prefix="ordexa-vempty-"))
        self.addCleanup(shutil.rmtree, str(empty), True)
        other = self.root.parent / (self.root.name + "-env")
        other.mkdir()
        done = subprocess.run([sys.executable, "-I", str(REPO / "bin" / "ordexa"), "init"], cwd=str(other),
                              capture_output=True, text=True, encoding="utf-8",
                              env=dict(os.environ, ORDEXA_VERIFIER_DIR=str(empty)))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        cfg = json.loads((other / ".ordexa" / "config.json").read_text("utf-8"))
        self.assertNotIn("verifier", cfg)
        shutil.rmtree(str(other), True)

    def test_doctor_verifier_none_ok_and_failed(self):
        out = self.ordexa("doctor")[1]
        self.assertIn("verifier none", out)
        base = self.base()
        self.ordexa("init", "--verifier", str(base), expect=0)
        self.ordexa("init", "--python", PYTHON or sys.executable, expect=0)
        code, out = self.ordexa("doctor")
        self.assertIn("verifier ok: key {}".format(fingerprint(base)), out)
        self.assertIn("dir {}".format(base.resolve()), out)
        # hand edit of config key: doctor says FAILED
        path = self.root / ".ordexa" / "config.json"
        config = json.loads(path.read_text("utf-8"))
        good = config["verifier"]["key"]
        config["verifier"]["key"] = "SHA256:" + "A" * 43
        path.write_text(json.dumps(config), encoding="utf-8")
        code, out = self.ordexa("doctor")
        self.assertEqual(code, 1, out)
        self.assertIn("verifier FAILED: project verifier key", out)
        # a missing folder/pub is FAILED, not a crash
        config["verifier"] = {"key": good, "dir": str(self.root / "missing-verifier")}
        path.write_text(json.dumps(config), encoding="utf-8")
        code, out = self.ordexa("doctor")
        self.assertEqual(code, 1, out)
        self.assertIn("verifier FAILED: verifier dir", out)
        # next and verify name the unavailable verifier instead of crashing
        out = self.ordexa("next")[1]
        self.assertIn("L2 unavailable", out)
        out = self.ordexa("verify")[1]
        self.assertNotIn("Traceback", out)

    def test_unconfigured_outputs_stay_unchanged(self):
        self.ordexa("init", "--python", PYTHON or sys.executable, expect=0)
        self.write("docs/PRD.md", (REPO / "examples" / "meeting-room" / "PRD.md").read_text("utf-8"))
        self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        self.add(self.fixture("meeting_scope.jsonl"))
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "sources")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "OK", expect=0)
        self.add(self.fixture("meeting_tasks.jsonl"))
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.ordexa("handoff", expect=0)
        delivery = (self.root / "plan" / "DELIVERY.md").read_text("utf-8")
        self.assertIn("- 最低等级 L1（自验证、未独立重跑）：没有配置 L2 验证者", delivery)
        self.assertNotIn("## L2", delivery)
        self.assertNotIn("L2 已配置", delivery)
        handoff = (self.root / "HANDOFF.md").read_text("utf-8")
        self.assertNotIn("## L2", handoff)
        out = self.ordexa("verify")[1]
        self.assertNotIn("L2:", out)


@NEEDS_SSH
class HeartbeatTests(ProjectCase):
    """The Linux verifier heartbeat file in builder info, status and doctor output."""

    def verifier_base(self):
        base = make_base()
        self.addCleanup(shutil.rmtree, str(base), True)
        self.ordexa("init", "--verifier", str(base), expect=0)
        return base

    def test_heartbeat_missing_valid_and_malformed(self):
        base = self.verifier_base()
        ctx = coord.Context(str(self.root))
        self.assertIsNone(builder.info(self.root, ctx.config)["heartbeat"])
        self.assertIsNone(builder.status(ctx)["heartbeat"])
        out = self.ordexa("doctor")[1]
        self.assertIn("verifier ok: key {}".format(fingerprint(base)), out)
        self.assertIn("; heartbeat none", out)
        ident = "c" * 32
        beat = {"schema": "ordexa-verifier-heartbeat@1", "pid": 4321, "state": "idle",
                "updated": time.time() - 12, "processed": 3, "last_id": ident}
        (base / "heartbeat").write_text(json.dumps(beat), "utf-8")
        out = self.ordexa("doctor")[1]
        self.assertRegex(out, r"heartbeat idle \d+[smhd] ago \(pid 4321, processed 3, last_id c{32}\)")
        info = builder.info(self.root, ctx.config)
        self.assertEqual((info["heartbeat"]["state"], info["heartbeat"]["pid"],
                          info["heartbeat"]["processed"], info["heartbeat"]["last_id"]),
                         ("idle", 4321, 3, ident))
        st = builder.status(coord.Context(str(self.root)))
        self.assertEqual((st["heartbeat"]["state"], st["heartbeat"]["processed"]), ("idle", 3))
        self.assertGreaterEqual(st["heartbeat"]["age"], 12)
        (base / "heartbeat").write_text("{broken", "utf-8")
        out = self.ordexa("doctor")[1]
        self.assertIn("heartbeat malformed", out)
        self.assertNotIn("Traceback", out)
        self.assertIn("error", builder.status(coord.Context(str(self.root)))["heartbeat"])
        (base / "heartbeat").write_text(json.dumps({"schema": "other"}), "utf-8")
        out = self.ordexa("doctor")[1]
        self.assertIn("heartbeat malformed", out)


@NEEDS_SSH
class RuleTests(ProjectCase):
    """E18 and E21 (verifier)."""

    def base(self):
        base = make_base()
        self.addCleanup(shutil.rmtree, str(base), True)
        return base

    def test_E18_verified_true_blocks(self):
        self.start()
        self.add(self.fixture("meeting_scope.jsonl"))
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "sources")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "OK", expect=0)
        self.commit({}, "review")
        path = self.root / ".ordexa" / "ledger" / "project" / "review.jsonl"
        rows = path.read_text("utf-8").splitlines()
        row = json.loads(rows[0])
        row["verified"] = True
        path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
        self.commit({}, "hand edit")
        out = self.ordexa("next")[1]
        self.assertIn("E18", out)
        self.assertIn("never writes verified: true", out)
        out = self.ordexa("verify", expect=1)[1]
        self.assertIn("E18 .ordexa/ledger/project/review.jsonl", out)
        out = self.ordexa("handoff", expect=1)[1]
        self.assertIn("E18", out)
        out = self.ordexa("close", "T-0001", expect=1)[1]
        self.assertIn("E18", out)
        out = self.ordexa("help", "E18", expect=0)[1]
        self.assertIn("verified: true", out)

    def test_E21_verifier_edited_by_hand(self):
        self.start()
        self.add(self.fixture("meeting_scope.jsonl"))
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "sources")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "OK", expect=0)
        self.add(self.fixture("meeting_tasks.jsonl"))
        self.ordexa("plan", expect=0)
        self.commit({}, "planned")
        base = self.base()
        self.ordexa("init", "--verifier", str(base), expect=0)
        self.commit({}, "verifier in config without an amendment")
        out = self.ordexa("verify", expect=1)[1]
        self.assertIn("E21 .ordexa/config.json", out)
        self.assertIn("verifier", out)
        out = self.ordexa("next")[1]
        self.assertIn("E21", out)
        self.assertIn("verifier", out)
        # the amendment the next line prints fixes it and keeps the local dir for a key-only value
        line = {"kind": "amendment", "reason": "install verifier", "verifier": {"key": fingerprint(base)}}
        self.batch([line])
        out = self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)[1]
        self.assertIn("AM-", out)
        self.ordexa("amend", "apply", expect=0)
        config = json.loads((self.root / ".ordexa" / "config.json").read_text("utf-8"))
        self.assertEqual(config["verifier"], {"key": fingerprint(base), "dir": str(base.resolve())})
        out = self.ordexa("verify")[1]
        self.assertNotIn("E21", out)
        # a hand edit of the verifier dir is refused too
        path = self.root / ".ordexa" / "config.json"
        edited = json.loads(path.read_text("utf-8"))
        saved = edited["verifier"]["dir"]
        edited["verifier"]["dir"] = str(self.root / "other-verifier")
        path.write_text(json.dumps(edited), encoding="utf-8")
        out = self.ordexa("verify")[1]
        self.assertIn("E21 .ordexa/config.json", out)
        self.assertIn("verifier", out)
        edited["verifier"]["dir"] = saved
        path.write_text(json.dumps(edited), encoding="utf-8")
        # null removes it through an amendment; hand edit after that is refused again
        self.batch([{"kind": "amendment", "reason": "remove verifier", "verifier": None}])
        self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)
        self.ordexa("amend", "apply", expect=0)
        config = json.loads((self.root / ".ordexa" / "config.json").read_text("utf-8"))
        self.assertNotIn("verifier", config)
        self.assertNotIn("E21", self.ordexa("verify")[1])


@NEEDS_SSH
class EmptyLiveDeliveryTests(ProjectCase):
    """A verifier is configured but no live scenario tokens exist yet (e.g. INTAKE): delivery stays pending."""

    def test_no_live_tokens_delivery_is_pending_and_not_failed(self):
        base = make_base()
        self.addCleanup(shutil.rmtree, str(base), True)
        self.ordexa("init", "--verifier", str(base), expect=0)
        self.commit({}, "initial")
        st = builder.status(coord.Context(str(self.root)))
        self.assertEqual((st["state"], st["mode"]), ("ok", "verified"))
        self.assertEqual(st["tasks"], {})
        self.assertEqual(st["delivery"], {
            "verdict": "pending", "failed": [], "missing": [], "details": [], "reasons": [],
            "queue": None, "queue_id": None, "error": None, "error_count": 0, "empty": True})
        self.assertEqual(st["lowest"], "L1")
        # status.py's pure rule keeps its own behaviour: an empty live map is still a fail there
        self.assertEqual(l2status.delivery_verdict({}, [], {}, st["head_key"])["verdict"], "fail")
        self.assertEqual(l2status.delivery_verdict({}, [], {}, st["head_key"])["reasons"],
                         ["nothing to deliver: no live scenario tokens"])
        lines = builder.report_lines(st) + builder.doc_lines(st, "en") + builder.doc_lines(st, "zh")
        lines += [builder.summary_line(st, "en"), builder.summary_line(st, "zh"), builder.delivery_text(st)]
        self.assertIn("L2 pending", builder.delivery_text(st))
        for line in lines:
            self.assertNotIn("delivery failed", line)
            self.assertNotIn("nothing to deliver", line)
        for command in ("next", "verify"):
            code, out = self.ordexa(command)
            self.assertEqual(code, 0, out)
            self.assertNotIn("delivery failed", out)
            self.assertNotIn("nothing to deliver", out)
        self.assertEqual(requests(base), [])


@NEEDS_SSH
class AuditUnavailableTests(ProjectCase):
    """verify --audit with no usable verifier: explicit reason, exit 1, no crash."""

    def test_no_verifier_configured(self):
        self.ordexa("init", expect=0)
        code, out = self.ordexa("verify", "--audit")
        self.assertEqual(code, 1, out)
        self.assertIn("L2 audit unavailable: no verifier configured", out)
        self.assertNotIn("Traceback", out)

    def test_failed_verifier_state_is_reported(self):
        base = make_base()
        self.ordexa("init", "--verifier", str(base), expect=0)
        shutil.rmtree(str(base), True)
        code, out = self.ordexa("verify", "--audit", "--audit-timeout", "0")
        self.assertEqual(code, 1, out)
        self.assertIn("L2 audit unavailable: verifier dir", out)
        self.assertNotIn("Traceback", out)

    def test_negative_timeout_is_input_error(self):
        self.ordexa("init", expect=0)
        code, out = self.ordexa("verify", "--audit", "--audit-timeout", "-1")
        self.assertEqual(code, 1, out)
        self.assertIn("--audit-timeout", out)

    def test_demo_profile_has_no_audit(self):
        base = make_base()
        self.addCleanup(shutil.rmtree, str(base), True)
        self.ordexa("init", "--verifier", str(base), expect=0)
        path = self.root / ".ordexa" / "config.json"
        config = json.loads(path.read_text("utf-8"))
        config["profile"] = "DEMO"
        path.write_text(json.dumps(config), encoding="utf-8")
        code, out = self.ordexa("verify", "--audit", "--audit-timeout", "0")
        self.assertEqual(code, 1, out)
        self.assertIn("L2 audit unavailable: verifier is inactive under profile DEMO", out)


@NEEDS_SSH
class L2Flow(unittest.TestCase):
    """End-to-end builder flows against a fake verifier base (no Docker; real ssh-keygen signatures)."""

    base = None
    template = None

    @classmethod
    def setUpClass(cls):
        if not PYTHON:
            raise unittest.SkipTest("set ORDEXA_TEST_PYTHON to a Python with pytest to run building tests")
        cls.base = make_base()
        cls.addClassCleanup(shutil.rmtree, str(cls.base), True)
        folder = Path(tempfile.mkdtemp(prefix="ordexa-l2-template-"))
        cls.addClassCleanup(shutil.rmtree, str(folder), True)
        cls.template = folder / "calc"
        maker = ProjectCase("run")
        maker.root = cls.template
        shutil.copytree(str(REPO / "tests" / "fixtures" / "calc"), str(cls.template))
        maker.ordexa("init", "--python", PYTHON, "--verifier", str(cls.base), expect=0)
        maker.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        maker.commit({}, "source")
        lines = {b["line"]: b["id"] for b in maker.blocks()}
        maker.add([{"kind": "requirement", "as": "c1", "source_ids": ["C1"], "blocks": [lines[4]],
                    "priority": "MUST", "statement": "add(a, b) 返回 a 与 b 的和。"},
                   {"kind": "requirement", "as": "c2", "source_ids": ["C2"], "blocks": [lines[5]],
                    "priority": "MUST", "risk": "high",
                    "statement": "div(a, b) 返回 a 除以 b 的商；b 为 0 时抛出 ValueError。"},
                   {"kind": "scenario", "requirement": "@c1", "title": "两数相加", "layer": "unit",
                    "given": "a=2, b=3", "when": "调用 add", "then": "返回 5"},
                   {"kind": "scenario", "requirement": "@c2", "title": "除以零抛出 ValueError", "negative": True,
                    "layer": "unit", "given": "b=0", "when": "调用 div(1, 0)", "then": "抛出 ValueError"}])
        maker.ordexa("plan", "--scope", expect=0)
        maker.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        maker.add([{"kind": "task", "as": "t1", "outcome": "加法", "scenarios": ["SC-0001"],
                    "write_scope": ["src/calc/add.py"]},
                   {"kind": "task", "outcome": "除法", "scenarios": ["SC-0002"], "write_scope": ["src/calc/div.py"],
                    "depends_on": ["@t1"], "risk": "high"}])
        maker.ordexa("plan", expect=0)
        maker.commit({}, "project")

    def setUp(self):
        clean_base(self.base)
        folder = Path(tempfile.mkdtemp(prefix="ordexa-l2-case-"))
        self.addCleanup(shutil.rmtree, str(folder), True)
        self.root = folder / "calc"
        shutil.copytree(str(self.template), str(self.root), symlinks=True)

    def context(self):
        return coord.Context(str(self.root))

    def ordexa(self, *args, expect=None):
        done = subprocess.run([sys.executable, "-I", str(REPO / "bin" / "ordexa")] + list(args),
                              cwd=str(self.root), capture_output=True, text=True, encoding="utf-8",
                              timeout=300, env=dict(os.environ))
        output = done.stdout + done.stderr
        if expect is not None:
            self.assertEqual(done.returncode, expect, output)
        return done.returncode, output

    def git(self, *args):
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid", GIT_CONFIG_NOSYSTEM="1")
        done = subprocess.run(["git"] + list(args), cwd=str(self.root), env=env, capture_output=True,
                              text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def commit(self, files, message="change"):
        for rel, text in files.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        if not (self.root / ".git").exists():
            self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def head(self):
        return self.git("rev-parse", "HEAD").strip()

    def to_done_first(self, output=False):
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        code, out = self.ordexa("close", "T-0001", expect=0)
        return out if output else None

    def finish_t2(self):
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red 2")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.ordexa("next")  # write the review package
        self.ordexa("review", "task", "T-0002", "--verdict", "approve", "--channel", "chat", "--by",
                    "fresh-session", "--commit", "HEAD", "--quote", "看过了", expect=0)
        self.commit({}, "approved")
        return self.ordexa("close", "T-0002", expect=0)[1]

    def test_close_task_requests_once_and_signed_pass_is_DONE_L2(self):
        out = self.to_done_first(output=True)
        self.assertIn("L2 requested: task T-0001 at", out)
        self.assertIn("queue position 1", out)
        queued = requests(self.base)
        self.assertEqual(len(queued), 1)
        req = queued[0]
        self.assertEqual((req["kind"], req["name"], req["commit"]), ("task", "T-0001", self.head()))
        self.assertEqual(req["key"], protocol.Git(hardened=False).key(str(self.root), req["commit"]))
        # no duplicate while queued
        ctx = self.context()
        again = builder.request_job(ctx, "task", "T-0001", req["commit"])
        self.assertFalse(again["requested"])
        self.assertEqual(again["status"], "queued")
        self.assertEqual(len(requests(self.base)), 1)
        # doctor, next and verify show the pending request
        out = self.ordexa("doctor")[1]
        self.assertIn("verifier ok: key {}".format(fingerprint(self.base)), out)
        self.assertIn("queued 1", out)
        out = self.ordexa("next")[1]
        self.assertIn("T-0001 DONE@L1, L2 pending (queue position 1)", out)
        out = self.ordexa("verify")[1]
        self.assertIn("L2:", out)
        self.assertIn("T-0001 DONE@L1, L2 pending (queue position 1)", out)
        self.assertNotIn("DELIVERABLE", out)
        # sign the pass; no duplicate once concluded
        answer(self.base, self.root, req)
        again = builder.request_job(ctx, "task", "T-0001", req["commit"])
        self.assertFalse(again["requested"])
        self.assertEqual(again["status"], "concluded")
        self.assertEqual(len(requests(self.base)), 0)
        ctx2 = self.context()
        st = builder.status(ctx2)
        self.assertEqual(st["state"], "ok")
        self.assertEqual(st["mode"], "verified")
        self.assertEqual(st["tasks"]["T-0001"]["status"], "DONE@L2")
        self.assertEqual(st["tasks"]["T-0001"]["level"], "L2")
        self.assertEqual(st["delivery"]["verdict"], "pending")
        self.assertEqual(st["delivery"]["missing"], ["SC_0001", "SC_0002"])
        out = self.ordexa("verify")[1]
        self.assertIn("T-0001 DONE@L2", out)
        self.assertNotIn("L2 pending (queue", out)
        out = self.ordexa("doctor")[1]
        self.assertIn("last task T-0001 pass", out)
        out = self.ordexa("handoff", expect=0)[1]
        delivery = (self.root / "plan" / "DELIVERY.md").read_text("utf-8")
        self.assertIn("最低等级：L1（自验证）", delivery)
        self.assertIn("L2 已配置", delivery)
        self.assertIn("T-0001 DONE@L2", delivery)
        self.assertIn("交付: L2 pending", delivery)
        self.assertIn("| L2 |", delivery)
        handoff = (self.root / "HANDOFF.md").read_text("utf-8")
        self.assertIn("## L2", handoff)
        self.assertIn("L2 T-0001: DONE@L2", handoff)
        self.assertIn("L2 delivery: L2 pending", handoff)

    def test_failed_task_and_suite_report_tokens_and_never_claim_L2_pass(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req, outcome="fail", failing=("SC_0001",))
        st = builder.status(self.context())
        item = st["tasks"]["T-0001"]
        self.assertEqual(item["status"], "L2 failed")
        self.assertEqual(item["failed"], ["SC_0001"])
        self.assertIn("SC_0001", item["label"])
        self.assertEqual(st["delivery"]["verdict"], "fail")
        self.assertEqual(st["delivery"]["failed"], ["SC_0001"])
        out = self.ordexa("verify")[1]
        self.assertIn("L2 T-0001: DONE@L1, L2 failed", out)
        self.assertIn("SC_0001", out)
        self.assertIn("L2 delivery failed: tokens SC_0001", out)
        self.assertNotIn("DELIVERABLE", out)
        out = self.ordexa("next")[1]
        self.assertIn("L2 T-0001:", out)
        self.assertIn("SC_0001", out)
        self.assertNotIn("DELIVERABLE", out)

    def test_error_statement_is_L2_error(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req, outcome="error")
        st = builder.status(self.context())
        self.assertEqual(st["tasks"]["T-0001"]["status"], "L2 error")
        self.assertIn("timeout", st["tasks"]["T-0001"]["label"])
        out = self.ordexa("verify")[1]
        self.assertIn("L2 error: timeout", out)
        # one more request may be made after one error; two are not
        ctx = self.context()
        second = builder.request_job(ctx, "task", "T-0001", self.head())
        self.assertTrue(second["requested"])
        req2 = [r for r in requests(self.base) if r["id"] == second["id"]][0]
        answer(self.base, self.root, req2, outcome="error")
        third = builder.request_job(ctx, "task", "T-0001", self.head())
        self.assertFalse(third["requested"])
        self.assertEqual(third["status"], "error")

    def test_same_key_ancestor_queue_dedupe_and_counted_change_requests(self):
        ctx = self.context()
        a = self.head()
        first = builder.request_job(ctx, "suite", "-", a)
        self.assertTrue(first["requested"])
        self.assertEqual(len(requests(self.base)), 1)
        key = protocol.Git(hardened=False).key(str(self.root), a)
        self.assertEqual(first["key"], key)
        # an edit outside the content key keeps the key: B descends from A and reuses A's request
        self.commit({"HANDOFF.md": "only handoff\n"}, "handoff only")
        b = self.head()
        self.assertNotEqual(a, b)
        self.assertEqual(protocol.Git(hardened=False).key(str(self.root), b), key)
        again = builder.request_job(ctx, "suite", "-", b)
        self.assertFalse(again["requested"])
        self.assertEqual(again["status"], "queued")
        self.assertEqual(again["id"], first["id"])
        self.assertEqual(again["position"], first["position"])
        self.assertEqual(again["commit"], a)
        self.assertEqual(len(requests(self.base)), 1)
        repeat = builder.request_job(ctx, "suite", "-", b)
        self.assertFalse(repeat["requested"])
        self.assertEqual((repeat["status"], repeat["id"]), ("queued", first["id"]))
        self.assertEqual(len(requests(self.base)), 1)
        # same key on a sibling commit (A is not its ancestor) is not merged
        twin = self.git("commit-tree", a + "^{tree}", "-p", a + "~1", "-m", "twin").strip()
        self.assertEqual(protocol.Git(hardened=False).key(str(self.root), twin), key)
        sibling = builder.request_job(ctx, "suite", "-", twin)
        self.assertTrue(sibling["requested"])
        self.assertEqual(sibling["commit"], twin)
        self.assertNotEqual(sibling["id"], first["id"])
        self.assertEqual(len(requests(self.base)), 2)
        # a counted change gets a new key and still requests a new suite
        self.commit({"README.md": "counted change\n"}, "counted")
        c = self.head()
        self.assertNotEqual(protocol.Git(hardened=False).key(str(self.root), c), key)
        fresh = builder.request_job(ctx, "suite", "-", c)
        self.assertTrue(fresh["requested"])
        self.assertEqual(fresh["commit"], c)
        self.assertEqual(len(requests(self.base)), 3)

    def test_same_key_ancestor_concluded_statement_dedupes_request(self):
        ctx = self.context()
        a = self.head()
        ident = "f" * 32
        tokens = tokens_for(self.root, {"kind": "suite", "name": "-"})
        write_statement(self.base, self.root, ident, "suite", "-", a, "pass", tokens)
        key = protocol.Git(hardened=False).key(str(self.root), a)
        self.commit({"HANDOFF.md": "only handoff\n"}, "handoff only")
        b = self.head()
        self.assertNotEqual(a, b)
        self.assertEqual(protocol.Git(hardened=False).key(str(self.root), b), key)
        res = builder.request_job(ctx, "suite", "-", b)
        self.assertFalse(res["requested"])
        self.assertEqual(res["status"], "concluded")
        self.assertEqual(res["id"], ident)
        self.assertEqual(res["outcome"], "pass")
        self.assertEqual(res["commit"], a)
        self.assertEqual(requests(self.base), [])
        # the same key at a sibling commit is not an ancestor match and still requests
        twin = self.git("commit-tree", a + "^{tree}", "-p", a + "~1", "-m", "twin").strip()
        self.assertEqual(protocol.Git(hardened=False).key(str(self.root), twin), key)
        sibling = builder.request_job(ctx, "suite", "-", twin)
        self.assertTrue(sibling["requested"])
        self.assertEqual(len(requests(self.base)), 1)
        # a counted change also requests rather than reusing the statement at A
        self.commit({"README.md": "counted change\n"}, "counted")
        c = self.head()
        fresh = builder.request_job(ctx, "suite", "-", c)
        self.assertTrue(fresh["requested"])
        self.assertEqual(len(requests(self.base)), 2)

    def test_forged_signature_is_rejected_and_not_counted(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req)
        path = self.base / "results" / (req["id"] + ".json")
        statement = json.loads(path.read_text("utf-8"))
        statement["reasons"] = ["edited after signing"]
        data = canonical(statement).encode("utf-8")
        path.write_bytes(data)
        log = self.base / "log" / "results.log"
        rows = log.read_text("utf-8").splitlines()
        entry = json.loads(rows[-1])
        entry["sha256"] = __import__("hashlib").sha256(data).hexdigest()
        log.write_text(json.dumps(entry, separators=(",", ":")) + "\n", encoding="utf-8")
        st = builder.status(self.context())
        self.assertEqual(st["tasks"]["T-0001"]["status"], "L2 pending")
        self.assertEqual(len(st["rejected"]), 1)
        self.assertIn("signature does not verify", st["rejected"][0]["reason"])
        out = self.ordexa("verify")[1]
        self.assertIn("L2 rejected 1 statement(s)", out)
        self.assertNotIn("DONE@L2", out)

    def test_log_sha_mismatch_is_rejected(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req)
        path = self.base / "results" / (req["id"] + ".json")
        path.write_bytes(path.read_bytes() + b" ")
        st = builder.status(self.context())
        self.assertEqual(st["tasks"]["T-0001"]["status"], "L2 pending")
        self.assertEqual(len(st["rejected"]), 1)
        self.assertIn("log sha256 differs", st["rejected"][0]["reason"])

    def test_no_live_tokens_is_no_L2_needed(self):
        item = builder._task_state("T-0001", {}, "a" * 40, "b" * 64, [], {}, [], "verified")
        self.assertEqual(item["status"], "no L2 needed")
        self.assertEqual(item["label"], "no L2 needed")

    def test_missing_allowed_signers_is_advised_unverified(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req)
        allowed = self.base / "allowed_signers"
        backup = self.base / "allowed_signers.bak"
        allowed.rename(backup)
        try:
            st = builder.status(self.context())
            self.assertEqual(st["mode"], "unverified")
            self.assertEqual(st["tasks"]["T-0001"]["status"], "L2 unverified")
            self.assertEqual(st["lowest"], "L1")
            out = self.ordexa("verify")[1]
            self.assertIn("unverified", out)
            self.assertIn("signatures not checked", out)
            self.assertIn("advisory pass", out)
            out = self.ordexa("doctor")[1]
            self.assertIn("signatures unverified", out)
            delivery = self.ordexa("handoff", expect=0)[1]
            text = (self.root / "plan" / "DELIVERY.md").read_text("utf-8")
            self.assertIn("未验签（advisory", text)
            self.assertNotIn("DELIVERABLE at L2 (independent rerun)", text)
        finally:
            backup.rename(allowed)

    def test_close_milestone_requests_suite_and_delivery_passes_at_L2(self):
        self.to_done_first()
        req1 = requests(self.base)[0]
        answer(self.base, self.root, req1)
        self.finish_t2()
        out = self.ordexa("next")[1]
        self.assertIn("ordexa close M1", out)
        code, out = self.ordexa("close", "M1", expect=0)
        self.assertIn("M1 rerun green", out)
        self.assertIn("L2 requested: suite - at", out)
        suite = [r for r in requests(self.base) if r["kind"] == "suite"]
        self.assertEqual(len(suite), 1)
        self.assertEqual(suite[0]["name"], "-")
        self.assertEqual(suite[0]["commit"], self.head())
        # milestone review, then the delivery waits for the signed suite
        out = self.ordexa("next")[1]
        self.assertIn("ordexa review milestone M1", out)
        self.ordexa("review", "milestone", "M1", "--verdict", "approve", "--channel", "chat", "--by",
                    "fresh-session", "--quote", "看过了，可以", expect=0)
        self.commit({}, "approved")
        out = self.ordexa("verify")[1]
        self.assertIn("Delivery: L2 pending", out)
        self.assertIn("suite queued, position", out)
        self.assertNotIn("DELIVERABLE", out)
        out = self.ordexa("next")[1]
        self.assertIn("L2 pending", out)
        self.assertNotIn("DELIVERABLE", out)
        # a lost request is queued again by handoff when the delivery only lacks L2
        for path in (self.base / "queue").iterdir():
            path.unlink()
        out = self.ordexa("handoff", expect=0)[1]
        self.assertIn("L2 requested: suite - at", out)
        suite = [r for r in requests(self.base) if r["kind"] == "suite"]
        self.assertEqual(len(suite), 1)
        # sign the suite pass: every live token, then delivery documents
        answer(self.base, self.root, suite[0])
        st = builder.status(self.context())
        self.assertEqual(st["delivery"]["verdict"], "pass")
        self.assertEqual(st["tasks"]["T-0001"]["status"], "DONE@L2")
        self.assertEqual(st["tasks"]["T-0002"]["status"], "DONE@L2")
        self.assertEqual(st["lowest"], "L2")
        out = self.ordexa("verify", expect=0)[1]
        self.assertIn("Delivery: DELIVERABLE at L2 (independent rerun, key SHA256:", out)
        self.assertIn("L2 pass", out)
        out = self.ordexa("handoff", expect=0)[1]
        delivery = (self.root / "plan" / "DELIVERY.md").read_text("utf-8")
        self.assertIn("DELIVERABLE at L2 (independent rerun", delivery)
        self.assertIn("最低等级：L2（独立重跑）", delivery)
        self.assertIn("交付: L2 pass (key SHA256:", delivery)
        self.assertIn("| L2 |", delivery)
        handoff = (self.root / "HANDOFF.md").read_text("utf-8")
        self.assertIn("Lowest level L2 (independent rerun)", handoff)
        self.assertIn("L2 delivery: L2 pass", handoff)
        self.commit({}, "documents")
        out = self.ordexa("next")[1]
        self.assertIn("Everything is done: DELIVERABLE at L2 (independent rerun)", out)
        # a hand edit to the verified document still claims DELIVERABLE and is flagged
        self.commit({"plan/DELIVERY.md": delivery.replace("DELIVERABLE at L2", "可交付")}, "hand edit")
        out = self.ordexa("next")[1]
        self.assertIn("write the delivery documents", out)

    def test_superseded_task_fail_is_DONE_L2_from_HEAD_signed_suite(self):
        self.to_done_first()
        close = self.head()
        req = requests(self.base)[0]
        answer(self.base, self.root, req, outcome="fail", failing=("SC_0001",))
        before = builder.status(self.context())
        self.assertEqual(before["tasks"]["T-0001"]["status"], builder.FAILED)
        self.assertEqual(before["lowest"], "L1")
        # a later content commit whose signed suite passes every live token supersedes the old close failure
        self.commit({"README.md": "fixed\n"}, "fix after failed close")
        head = self.head()
        git = protocol.Git(hardened=False)
        self.assertNotEqual(git.key(str(self.root), close), git.key(str(self.root), head))
        tokens = tokens_for(self.root, {"kind": "suite", "name": "-"})
        write_statement(self.base, self.root, "a" * 32, "suite", "-", head, "pass", tokens)
        st = builder.status(self.context())
        item = st["tasks"]["T-0001"]
        self.assertEqual(item["status"], builder.PASS)
        self.assertEqual(item["level"], "L2")
        self.assertEqual(item["verdict"], "pass")
        self.assertIn("DONE@L2 (via signed suite at HEAD", item["label"])
        self.assertIn("superseded", item["label"])
        self.assertIn(close[:12], item["label"])
        self.assertEqual(item["failed"], [])
        old = item["superseded_fail"]
        self.assertEqual(old["close"], close)
        self.assertEqual(old["key"], git.key(str(self.root), close))
        self.assertEqual(old["verdict"], "fail")
        self.assertEqual(old["failed"], ["SC_0001"])
        self.assertIn("DONE@L1, L2 failed", old["label"])
        self.assertTrue(old["reasons"])
        self.assertEqual(st["delivery"]["verdict"], "pass")
        self.assertEqual(st["lowest"], "L2")
        self.assertEqual(builder.doc_level_cell(st, "T-0001", "L1"), "L2")
        lines = builder.report_lines(st)
        self.assertFalse(any("DONE@L1, L2 failed" in line for line in lines))
        self.assertTrue(any("T-0001" in line and "superseded" in line for line in lines))
        self.assertTrue(any("T-0001 DONE@L2 (via signed suite at HEAD" in line for line in lines))
        docs = builder.doc_lines(st, "en")
        self.assertIn("Lowest level L2 (independent rerun)", docs)
        self.assertTrue(any("T-0001" in line and "superseded" in line for line in docs))
        out = self.ordexa("verify")[1]
        self.assertNotIn("L2 failed", out)
        self.assertIn("T-0001 DONE@L2 (via signed suite at HEAD", out)
        self.assertIn("Lowest level L2 (independent rerun)", out)
        out = self.ordexa("handoff", expect=0)[1]
        delivery = (self.root / "plan" / "DELIVERY.md").read_text("utf-8")
        self.assertIn("最低等级：L2（独立重跑）", delivery)
        self.assertIn("T-0001 DONE@L2 (via signed suite at HEAD", delivery)
        self.assertIn("| L2 |", delivery)
        self.assertNotIn("DONE@L1, L2 failed", delivery)
        handoff = (self.root / "HANDOFF.md").read_text("utf-8")
        self.assertIn("Lowest level L2 (independent rerun)", handoff)
        self.assertIn("superseded", handoff)
        from ordexa import history
        self.assertEqual(history.all_histories(self.context())["T-0001"].state, "DONE")

    def test_same_key_or_missing_HEAD_suite_fail_is_not_superseded(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req, outcome="fail", failing=("SC_0001",))
        st = builder.status(self.context())
        item = st["tasks"]["T-0001"]
        self.assertEqual(item["status"], builder.FAILED)
        self.assertEqual(item["verdict"], "fail")
        self.assertIsNone(item["superseded_fail"])
        self.assertIn("DONE@L1, L2 failed", item["label"])
        self.assertEqual(st["lowest"], "L1")
        self.assertEqual(builder.doc_level_cell(st, "T-0001", "L1"), "L1 (L2 failed)")
        self.assertTrue(any("L2 T-0001: DONE@L1, L2 failed" in line for line in builder.report_lines(st)))
        # a content change with no passing suite at HEAD keeps the failure too
        self.commit({"README.md": "changed without suite\n"}, "change")
        st = builder.status(self.context())
        item = st["tasks"]["T-0001"]
        self.assertEqual(item["status"], builder.FAILED)
        self.assertIsNone(item["superseded_fail"])
        self.assertIn("DONE@L1, L2 failed", item["label"])
        self.assertEqual(st["lowest"], "L1")
        self.assertEqual(builder.doc_level_cell(st, "T-0001", "L1"), "L1 (L2 failed)")
        self.assertIn("DONE@L1, L2 failed", self.ordexa("verify")[1])

    def test_forged_or_unverified_HEAD_suite_does_not_supersede(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req, outcome="fail", failing=("SC_0001",))
        self.commit({"README.md": "fixed\n"}, "change")
        head = self.head()
        tokens = tokens_for(self.root, {"kind": "suite", "name": "-"})
        ident = "b" * 32
        write_statement(self.base, self.root, ident, "suite", "-", head, "pass", tokens)
        # tamper after signing: the log hash matches, the signature does not
        path = self.base / "results" / (ident + ".json")
        statement = json.loads(path.read_text("utf-8"))
        statement["reasons"] = ["edited after signing"]
        data = canonical(statement).encode("utf-8")
        path.write_bytes(data)
        log = self.base / "log" / "results.log"
        rows = log.read_text("utf-8").splitlines()
        entry = json.loads(rows[-1])
        entry["sha256"] = hashlib.sha256(data).hexdigest()
        rows[-1] = json.dumps(entry, separators=(",", ":"))
        log.write_text("\n".join(rows) + "\n", encoding="utf-8")
        st = builder.status(self.context())
        item = st["tasks"]["T-0001"]
        self.assertEqual(len(st["rejected"]), 1)
        self.assertIn("signature does not verify", st["rejected"][0]["reason"])
        self.assertEqual(item["status"], builder.FAILED)
        self.assertIsNone(item["superseded_fail"])
        self.assertIn("DONE@L1, L2 failed", item["label"])
        self.assertEqual(st["lowest"], "L1")
        self.assertEqual(builder.doc_level_cell(st, "T-0001", "L1"), "L1 (L2 failed)")
        # the same signed suite read without signature verification is advisory only
        write_statement(self.base, self.root, "c" * 32, "suite", "-", head, "pass", tokens)
        allowed = self.base / "allowed_signers"
        backup = self.base / "allowed_signers.bak"
        allowed.rename(backup)
        try:
            st = builder.status(self.context())
            self.assertEqual(st["mode"], "unverified")
            item = st["tasks"]["T-0001"]
            self.assertEqual(item["status"], "L2 unverified")
            self.assertIn("DONE@L1, L2 failed (unverified advisory)", item["label"])
            self.assertIsNone(item["superseded_fail"])
            self.assertEqual(st["lowest"], "L1")
            self.assertEqual(builder.doc_level_cell(st, "T-0001", "L1"), "L1 (L2 unverified)")
        finally:
            backup.rename(allowed)

    def test_HEAD_suite_missing_or_failing_task_token_does_not_supersede(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req, outcome="fail", failing=("SC_0001",))
        self.commit({"README.md": "fixed\n"}, "change")
        head = self.head()
        missing = tokens_for(self.root, {"kind": "suite", "name": "-"})
        del missing["SC_0001"]
        write_statement(self.base, self.root, "d" * 32, "suite", "-", head, "pass", missing)
        st = builder.status(self.context())
        item = st["tasks"]["T-0001"]
        self.assertEqual(item["status"], builder.FAILED)
        self.assertIsNone(item["superseded_fail"])
        self.assertIn("DONE@L1, L2 failed", item["label"])
        self.assertEqual(st["lowest"], "L1")
        self.assertEqual(builder.doc_level_cell(st, "T-0001", "L1"), "L1 (L2 failed)")
        # a suite at HEAD with a failing token does not supersede either
        self.commit({"README.md": "fixed again\n"}, "change 2")
        head = self.head()
        failing = tokens_for(self.root, {"kind": "suite", "name": "-"}, failing=("SC_0001",))
        write_statement(self.base, self.root, "e" * 32, "suite", "-", head, "pass", failing)
        st = builder.status(self.context())
        item = st["tasks"]["T-0001"]
        self.assertEqual(item["status"], builder.FAILED)
        self.assertIsNone(item["superseded_fail"])
        self.assertIn("DONE@L1, L2 failed", item["label"])
        self.assertEqual(st["lowest"], "L1")
        self.assertEqual(builder.doc_level_cell(st, "T-0001", "L1"), "L1 (L2 failed)")

    def test_verify_audit_prints_existing_signed_audit_without_requesting(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req)
        head = self.head()
        ident = "1" * 32
        tasks = {"T-0001": {"verdict": "pass", "statements": [req["id"]], "last": None, "fails_elsewhere": 0}}
        delivery = {"verdict": "pending", "statements": [req["id"]], "failed": [], "missing": ["SC_0002"],
                    "fails_elsewhere": 0}
        write_audit(self.base, self.root, ident, head, tasks, delivery)
        key = protocol.Git(hardened=False).key(str(self.root), head)
        code, out = self.ordexa("verify", "--audit", "--audit-timeout", "0")
        self.assertEqual(code, 0, out)
        self.assertIn("L2 audit (verified): statement " + ident, out)
        self.assertIn("HEAD " + head[:12], out)
        self.assertIn("key SHA256:" + key, out)
        self.assertIn("signature verified", out)
        self.assertIn("delivery: verdict pending", out)
        self.assertIn("T-0001: verdict pass", out)
        self.assertIn("SC_0002", out)
        self.assertEqual(requests(self.base), [])

    def test_verify_audit_shows_delivery_fail_and_task_failed_tokens(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req, outcome="fail", failing=("SC_0001",))
        head = self.head()
        ident = "2" * 32
        tasks = {"T-0001": {"verdict": "fail", "statements": [req["id"]], "last": None, "fails_elsewhere": 0},
                 "T-0002": {"verdict": "pending", "statements": [], "last": None, "fails_elsewhere": 0}}
        delivery = {"verdict": "fail", "statements": [req["id"]], "failed": ["SC_0001"], "missing": ["SC_0002"],
                    "fails_elsewhere": 0}
        write_audit(self.base, self.root, ident, head, tasks, delivery)
        code, out = self.ordexa("verify", "--audit", "--audit-timeout", "0")
        self.assertEqual(code, 0, out)
        self.assertIn("delivery: verdict fail", out)
        self.assertIn("failed tokens: SC_0001", out)
        self.assertIn("missing tokens: SC_0002", out)
        task_line = next(line for line in out.splitlines() if "task T-0001" in line)
        self.assertIn("verdict fail", task_line)
        self.assertIn("failed tokens: SC_0001", task_line)
        self.assertIn("T-0002: verdict pending", out)

    def test_verify_audit_waits_for_real_verifier_audit(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req)
        outcome = {}

        def serve_audit():
            deadline = time.time() + 15
            while time.time() < deadline:
                if any(r["kind"] == "audit" for r in requests(self.base)):
                    try:
                        outcome["code"] = container.serve(str(self.base), once=True)
                    except Exception as exc:
                        outcome["error"] = repr(exc)
                    return
                time.sleep(0.05)
            outcome["error"] = "no audit request was queued"

        worker = threading.Thread(target=serve_audit)
        from ordexa import evidence
        saved_git, saved_env = evidence.GIT, dict(os.environ)
        worker.start()
        try:
            code, out = self.ordexa("verify", "--audit", "--audit-timeout", "10")
        finally:
            worker.join(20)
            evidence.GIT = saved_git
            os.environ.clear()
            os.environ.update(saved_env)
        self.assertNotIn("error", outcome)
        self.assertEqual(outcome.get("code"), 0, outcome)
        self.assertEqual(code, 0, out)
        self.assertIn("L2 requested: audit - at", out)
        self.assertIn("L2 audit (verified): statement", out)
        head = self.head()
        self.assertIn("HEAD " + head[:12], out)
        self.assertIn("delivery: verdict pending", out)
        self.assertIn("T-0001: verdict pass", out)
        log = [json.loads(x) for x in (self.base / "log" / "results.log").read_text("utf-8").splitlines()
               if x.strip()]
        audits = [entry for entry in log if entry["kind"] == "audit"]
        self.assertEqual(len(audits), 1)
        self.assertIn(audits[0]["id"], out)
        self.assertEqual(audits[0]["commit"], head)
        self.assertEqual(requests(self.base), [])

    def test_verify_audit_times_out_and_reuses_queued_request(self):
        self.to_done_first()
        answer(self.base, self.root, requests(self.base)[0])
        code, out = self.ordexa("verify", "--audit", "--audit-timeout", "0")
        self.assertEqual(code, 1, out)
        self.assertIn("L2 requested: audit - at", out)
        self.assertIn("L2 audit timeout", out)
        queued = requests(self.base)
        self.assertEqual(len(queued), 1)
        req = queued[0]
        head = self.head()
        self.assertEqual((req["kind"], req["name"], req["commit"]), ("audit", "-", head))
        self.assertEqual(req["key"], protocol.Git(hardened=False).key(str(self.root), head))
        code, out = self.ordexa("verify", "--audit", "--audit-timeout", "0")
        self.assertEqual(code, 1, out)
        self.assertIn("already queued", out)
        self.assertIn("still queued", out)
        self.assertEqual(requests(self.base), [req])
        tasks = {"T-0001": {"verdict": "pass", "statements": [], "last": None, "fails_elsewhere": 0}}
        delivery = {"verdict": "pending", "statements": [], "failed": [], "missing": ["SC_0002"],
                    "fails_elsewhere": 0}
        write_audit(self.base, self.root, req["id"], head, tasks, delivery)
        for suffix in (".json", ".bundle"):
            (self.base / "queue" / (req["id"] + suffix)).unlink()
        code, out = self.ordexa("verify", "--audit", "--audit-timeout", "0")
        self.assertEqual(code, 0, out)
        self.assertIn(req["id"], out)
        self.assertEqual(requests(self.base), [])

    def test_request_job_audit_kind_validation_and_dedupe(self):
        ctx = self.context()
        bad = builder.request_job(ctx, "audit", "T-0001", self.head())
        self.assertFalse(bad["requested"])
        self.assertEqual(bad["status"], "failed")
        a = self.head()
        first = builder.request_job(ctx, "audit", "-", a)
        self.assertTrue(first["requested"])
        self.assertEqual(first["kind"], "audit")
        queued = requests(self.base)
        self.assertEqual(len(queued), 1)
        self.assertEqual((queued[0]["kind"], queued[0]["name"], queued[0]["commit"]), ("audit", "-", a))
        again = builder.request_job(ctx, "audit", "-", a)
        self.assertFalse(again["requested"])
        self.assertEqual((again["status"], again["id"]), ("queued", first["id"]))
        self.commit({"HANDOFF.md": "only handoff\n"}, "handoff only")
        b = self.head()
        self.assertNotEqual(a, b)
        self.assertEqual(protocol.Git(hardened=False).key(str(self.root), b),
                         protocol.Git(hardened=False).key(str(self.root), a))
        reuse = builder.request_job(ctx, "audit", "-", b)
        self.assertFalse(reuse["requested"])
        self.assertEqual((reuse["status"], reuse["id"]), ("queued", first["id"]))
        self.assertEqual(len(requests(self.base)), 1)

    def test_verify_audit_unverified_mode_is_advisory_only(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req)
        head = self.head()
        ident = "3" * 32
        tasks = {"T-0001": {"verdict": "pass", "statements": [req["id"]], "last": None, "fails_elsewhere": 0}}
        delivery = {"verdict": "pass", "statements": [req["id"]], "failed": [], "missing": [],
                    "fails_elsewhere": 0}
        write_audit(self.base, self.root, ident, head, tasks, delivery)
        allowed = self.base / "allowed_signers"
        backup = self.base / "allowed_signers.bak"
        allowed.rename(backup)
        try:
            code, out = self.ordexa("verify", "--audit", "--audit-timeout", "0")
            self.assertEqual(code, 1, out)
            self.assertIn("L2 audit advisory", out)
            self.assertIn("not verified", out)
            self.assertIn("unverified", out)
            self.assertIn(ident, out)
            self.assertNotIn("L2 audit (verified)", out)
            self.assertIn("signature unverified (advisory)", out)
            self.assertEqual(requests(self.base), [])
            (self.base / "results" / (ident + ".json")).unlink()
            (self.base / "results" / (ident + ".json.sig")).unlink()
            log = self.base / "log" / "results.log"
            kept = [x for x in log.read_text("utf-8").splitlines()
                    if x.strip() and json.loads(x)["id"] != ident]
            log.write_text("\n".join(kept) + "\n", encoding="utf-8")
            code, out = self.ordexa("verify", "--audit", "--audit-timeout", "0")
            self.assertEqual(code, 1, out)
            self.assertIn("signatures not verified", out)
            self.assertIn("advisory", out)
            self.assertNotIn("L2 audit (verified)", out)
            self.assertEqual(requests(self.base), [])
        finally:
            backup.rename(allowed)

    def test_verify_audit_rejects_tampered_signature_and_never_prints_it(self):
        self.to_done_first()
        req = requests(self.base)[0]
        answer(self.base, self.root, req)
        head = self.head()
        ident = "4" * 32
        tasks = {"T-0001": {"verdict": "pass", "statements": [req["id"]], "last": None, "fails_elsewhere": 0}}
        delivery = {"verdict": "pass", "statements": [req["id"]], "failed": [], "missing": [],
                    "fails_elsewhere": 0}
        write_audit(self.base, self.root, ident, head, tasks, delivery)
        path = self.base / "results" / (ident + ".json")
        statement = json.loads(path.read_text("utf-8"))
        statement["reasons"] = ["tampered after signing"]
        data = canonical(statement).encode("utf-8")
        path.write_bytes(data)
        log = self.base / "log" / "results.log"
        rows = log.read_text("utf-8").splitlines()
        entry = json.loads(rows[-1])
        entry["sha256"] = hashlib.sha256(data).hexdigest()
        rows[-1] = json.dumps(entry, separators=(",", ":"))
        log.write_text("\n".join(rows) + "\n", encoding="utf-8")
        code, out = self.ordexa("verify", "--audit", "--audit-timeout", "0")
        self.assertEqual(code, 1, out)
        self.assertIn("L2 audit rejected 1 statement(s)", out)
        self.assertIn("signature does not verify", out)
        self.assertNotIn("L2 audit (verified)", out)
        self.assertNotIn("verdict pass", out)

    def test_demo_profile_makes_no_L2_request(self):
        # switch to DEMO before any task runs, then close T-0001 at L0 and check the queue stays empty
        self.batch_file({"kind": "amendment", "reason": "demo", "profile": "DEMO"})
        self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)
        self.ordexa("amend", "apply", expect=0)
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "demo scope")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "demo",
                    expect=0)
        self.commit({}, "confirmed")
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        code, out = self.ordexa("close", "T-0001", expect=0)
        self.assertIn("DONE@L0", out)
        self.assertNotIn("L2 requested", out)
        self.assertEqual(requests(self.base), [])

    def batch_file(self, row):
        (self.root / "ordexa.batch.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n",
                                                      encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
