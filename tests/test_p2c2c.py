"""P2c-2c (PLAN v4.35 §8 "P2c-2c 细则" items 1-4): the last round of P2c-2. One regression and one control per item;
every printed line or hint is run as printed. The flows come from ZA-01..ZA-07, X20 and X23."""
import os
import subprocess
import tempfile

from test_p2c2 import KEY
from test_p2c2b import PEM, Fix


class Item1(Fix):
    """Nothing closed under DEMO counts under DELIVERY (ZA-06)."""

    def test_item1_a_DEMO_closed_task_brought_back_by_wording_must_still_be_reopened(self):
        self.demo_done()
        self.ordexa("handoff", expect=0)
        self.commit({}, "documents")
        then = [s for s in self.ledger("scenario") if s["id"] == "SC-0002"][0]["then"]
        self.batch([{"id": "SC-0002", "then": then + "（改）"}, {"kind": "amendment", "reason": "owner: wording"}])
        self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)
        self.ordexa("amend", "apply", expect=0)                               # T-0002 reopens under DEMO
        self.ordexa("plan", expect=0)
        self.commit({}, "wording")
        self.batch([{"id": "SC-0002", "then": then}, {"kind": "amendment", "reason": "back", "profile": "DELIVERY"}])
        out = self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=1)[1]
        line = out.split("closed under DEMO: ", 1)[1].splitlines()[0]
        self.assertIn('"reopen":["T-0002"]', line)
        (self.root / "ordexa.batch.jsonl").write_text('{"id":"SC-0002","then":%s}\n%s\n' % (
            __import__("json").dumps(then, ensure_ascii=False), line), encoding="utf-8")
        self.assertNotIn("I02", self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)[1])

    def test_item1_control_the_printed_switch_back_still_works(self):
        from test_p2c2 import Demo
        Demo.test_W21_DEMO_end_to_end_and_the_switch_back(self)


class Item2(Fix):
    """The export scans what the bundle and zip carry, as they carry them (ZA-01..ZA-05, X23)."""

    def sh(self, command):
        return subprocess.run(command, shell=True, cwd=str(self.root), capture_output=True, text=True)

    def test_item2_a_key_shaped_branch_name_then_the_printed_rename(self):
        self.delivered()
        self.git("branch", "-m", "release-" + KEY)
        out = self.export_out(expect=1)
        self.assertIn("E20 ref refs/heads/release-<redacted> - AWS access key in a ref name", out)
        self.assertNotIn(KEY, out)
        for command in self.hint(out)[:-1]:
            self.sh(command)
        self.assertIn("Self-check", self.ordexa(*self.hint(out)[-1].split()[1:], expect=0)[1])

    def test_item2_a_key_shaped_ref_name_then_the_printed_delete(self):
        self.delivered()
        self.git("update-ref", "refs/ordexa/notes/" + KEY, "HEAD")
        out = self.export_out(expect=1)
        self.assertIn("ref refs/ordexa/notes/<redacted>", out)
        for command in self.hint(out)[:-1]:
            self.sh(command)
        self.assertIn("Self-check", self.ordexa(*self.hint(out)[-1].split()[1:], expect=0)[1])

    def test_item2_nested_tags_renamed_paths_moved_PEM_ref_blobs_and_replace_refs(self):
        self.delivered()
        self.write("docs/{}.txt".format(KEY), "notes\n")
        self.write("deploy/server.pem", PEM)
        self.git("add", "-A", "-f")
        self.git("commit", "-q", "-m", "files")
        self.git("mv", "docs/{}.txt".format(KEY), "docs/notes.txt")
        (self.root / "tests" / "fixtures").mkdir(parents=True, exist_ok=True)
        self.git("mv", "deploy/server.pem", "tests/fixtures/server.pem")
        self.git("commit", "-q", "-m", "renamed")
        inner = self.sh("git tag -a -m 'deploy key {}' inner HEAD && git rev-parse inner".format(KEY)).stdout.strip()
        outer = self.sh("git tag -a -m plain outer {} && git rev-parse outer".format(inner)).stdout.strip()
        self.git("update-ref", "refs/ordexa/keep/rel", outer)
        self.git("tag", "-d", "inner", "outer")
        blob = self.sh("printf '%s' '{}' | git hash-object -w --stdin".format(PEM.replace("\n", "\\n"))).stdout.strip()
        self.git("update-ref", "refs/ordexa/keep/tests/server.pem", blob)
        self.ship()
        out = self.export_out(expect=1)
        for where in ("tag ", "docs/AKIA", "server.pem - PEM private key", "refs/ordexa/keep/tests/server.pem"):
            self.assertIn(where, out)

    def test_item2_a_replace_ref_never_hides_a_key(self):
        self.delivered()
        self.commit({"config/deploy.txt": "key = {}\n".format(KEY)}, "deploy")
        blob = self.git("rev-parse", "HEAD:config/deploy.txt").strip()
        clean = self.sh("printf 'key = <redacted>\\n' | git hash-object -w --stdin").stdout.strip()
        self.git("replace", blob, clean)
        self.ship()
        self.assertIn("E20 config/deploy.txt - AWS access key", self.export_out(expect=1))

    def test_item2_control_a_PEM_header_only_ever_in_a_fixture_is_an_observation(self):
        self.delivered()
        self.commit({"tests/fixtures/key.pem": PEM}, "fixture")
        self.ship()
        self.assertIn("observation: tests/fixtures/key.pem", self.export_out(expect=0))


class Item3(Fix):
    """The two regressions of P2c-2b (ZA-07, X20)."""

    def test_item3_a_link_into_the_project_or_its_git_is_inside(self):
        self.delivered()
        outside = tempfile.mkdtemp(prefix="ordexa-links-")
        os.symlink(str(self.root / "src"), os.path.join(outside, "srclink"))
        os.symlink(str(self.root / ".git" / "info"), os.path.join(outside, "gitlink"))
        for link in ("srclink", "gitlink"):
            out = self.ordexa("handoff", "--export", os.path.join(outside, link, "exp"), expect=1)[1]
            self.assertIn("inside the project", out)

    def test_item3_a_foreign_HANDOFF_md_does_not_send_a_project_to_the_fetch_step(self):
        self.use("TODO")
        self.commit({"HANDOFF.md": "# Handoff notes\n\n| Item | Owner | State |\n|---|---|---|\n"
                     "| login page | ana | DONE |\n"}, "our own notes")
        self.assertNotIn("no run records", self.ordexa("next")[1])
        self.assertNotIn("runs    FAILED", self.ordexa("doctor")[1])

    def test_item3_control_a_link_to_a_folder_outside_is_written(self):
        self.delivered()
        outside = tempfile.mkdtemp(prefix="ordexa-links-")
        real = tempfile.mkdtemp(prefix="ordexa-real-")
        os.symlink(real, os.path.join(outside, "out"))
        self.assertIn("Self-check", self.ordexa("handoff", "--export", os.path.join(outside, "out", "exp"),
                                                expect=0)[1])


class Item4(Fix):
    """Docs follow items 1-3."""

    def test_item4_help_delivery_names_ref_names_and_the_DEMO_rule(self):
        from support import REPO
        text = " ".join((REPO / "help/delivery.md").read_text("utf-8").split())
        self.assertIn("ref names", text)
        self.assertIn("never counts under DELIVERY", text)
