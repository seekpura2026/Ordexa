"""P2c-2b (PLAN v4.34 §8 "P2c-2b 细则" items 1-11): the fix round of P2c-2. One regression and one control per item;
every printed line or hint is run as printed (the W21 lesson). The flows come from XA-…, XN-… and X1-X15."""
import os
import subprocess
import tempfile
import zipfile

from build_support import DIV_SRC, DIV_TEST
from test_p2c2 import KEY, Case, Demo, Export

from ordexa import export, secrets  # noqa: E402

PEM = "-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----\n"


class Fix(Case):

    switch, out = Demo.switch, Export.out

    def demo_done(self):
        """T-0002 closed under DEMO from GREEN_OK, M1 rerun green (no review)."""
        self.use("DONE")
        self.switch("DEMO")
        self.ordexa("amend", "apply", expect=0)
        self.ordexa("plan", "--scope", expect=0)
        self.confirm()
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red 2")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        closed = self.run_then()
        self.rerun()
        return closed

    def export_out(self, *extra, expect=None):
        return self.ordexa("handoff", "--export", self.out(), *extra, expect=expect)[1]

    def hint(self, out):
        return [x.strip()[2:] for x in out.splitlines() if x.strip().startswith("$ ")]


class Item1(Fix):
    """DEMO makes no delivery claim anywhere (XA-08)."""

    def test_item1_DEMO_verify_next_and_close_print_no_DELIVERABLE(self):
        closed = self.demo_done()
        self.assertIn("T-0002 DONE@L0", closed)                                # its real level
        self.assertIn("Delivery: DEMO：不做交付声明", self.ordexa("verify")[1])
        for _ in range(4):
            out = self.ordexa("next")[1]
            self.assertNotIn("DELIVERABLE", out)
            if "Everything is done" in out and "Commit everything" not in out and "write the" not in out:
                break
            self.walk(out)

    def test_item1_control_DELIVERY_says_DELIVERABLE(self):
        self.delivered()
        self.assertIn("Delivery: DELIVERABLE: full rerun at", self.ordexa("verify")[1])
        self.assertIn("changed since then", self.ordexa("verify")[1])          # a whole sentence (item 10)


class Item2(Fix):
    """No file or record Ordexa writes holds a secret-shaped match (XA-06, X4, XA-07, X5, X13, XN-09)."""

    def test_item2_a_key_after_a_tab_is_redacted_in_the_record(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": "def test_adds__SC_0001():\n    cfg = 'key:\\t' + 'AKIA' + "
                     "'ABCDEFGHIJKLMNOP'\n    assert False, cfg\n"}, "red")
        self.ordexa("run", "red", expect=0)
        records = self.git("for-each-ref", "--format=%(objectname)", "refs/ordexa/runs/").split()
        text = "".join(self.git("cat-file", "-p", r) for r in records)
        self.assertNotIn("ABCDEFGHIJKLMNOP", text)
        self.assertIn("<redacted>", text)

    def test_item2_an_escaped_key_in_a_batch_and_a_dispose_text_are_I02(self):
        self.use("TODO")
        escaped = '{"id":"T-0001","outcome":"\\u0041KIAABCDEFGHIJKLMNOP"}'
        (self.root / "ordexa.batch.jsonl").write_text(escaped + "\n", encoding="utf-8")
        self.assertIn("this looks like a secret", self.ordexa("add", "--from", "ordexa.batch.jsonl", expect=1)[1])
        self.use("L1_OK")
        out = self.ordexa("review", "task", "T-0001", "--verdict", "reject", "--channel", "chat", "--by",
                          "fresh-session", "--quote", "needs work", "--commit", "HEAD", "--dispose",
                          "note=rotate " + KEY, expect=1)[1]
        self.assertIn("I02 --dispose - this looks like a secret", out)

    def test_item2_control_plain_dispose_and_quote_are_recorded(self):
        self.use("L1_OK")
        self.ordexa("review", "task", "T-0001", "--verdict", "reject", "--channel", "chat", "--by", "fresh-session",
                    "--quote", "needs work", "--commit", "HEAD", expect=0)

    def test_item2_the_registry_and_the_scope_page_are_written_redacted(self):
        self.use("TODO")
        prd = self.root / "PRD.md"
        prd.write_text(prd.read_text("utf-8") + "\n- 备注：沙箱密钥 {}。\n".format(KEY), encoding="utf-8")
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        self.ordexa("plan", "--scope")
        for rel in (".ordexa/sources/prd.json", "plan/SCOPE.md"):
            if (self.root / rel).is_file():
                self.assertNotIn(KEY, (self.root / rel).read_text("utf-8"), rel)

    def test_item2_E20_wording_by_whose_file(self):
        class Ctx:
            sources = [{"path": "PRD.md"}]
        self.assertIn("ordexa intake add PRD.md", export._hit(Ctx, "PRD.md", "AWS access key", "HEAD").message)
        self.assertIn("Ordexa's own file", export._hit(Ctx, ".ordexa/ledger/project/review.jsonl", "AWS access key",
                                                       "HEAD").message)
        self.assertIn("change the file, commit, then ordexa next", export._hit(Ctx, "docs/n.md", "AWS access key",
                                                                               "HEAD").message)  # control


class Item3(Fix):
    """Everything the bundle and zip carry is scanned, every match (XA-01, XA-02, XA-03, XA-04, X2)."""

    def test_item3_a_PEM_header_does_not_hide_a_key_in_the_same_test_file(self):
        self.delivered()
        self.commit({"tests/fixtures/creds.txt": PEM + "aws = {}\n".format(KEY)}, "creds")
        self.ship()
        out = self.export_out(expect=1)
        self.assertIn("E20 tests/fixtures/creds.txt - AWS access key", out)
        self.assertIn("git commit -am 'remove the secret'", out)               # the printed fix, never next alone

    def test_item3_a_commit_message_a_ref_blob_a_config_PEM_and_a_path_name(self):
        self.delivered()
        blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], input="k " + KEY, text=True,
                              cwd=str(self.root), capture_output=True).stdout.strip()
        self.git("update-ref", "refs/ordexa/keep/blob", blob)
        self.commit({"pyproject.toml": "[tool.deploy]\nkey = '''\n" + PEM + "'''\n",
                     "docs/{}.txt".format(KEY): "notes\n"}, "deploy key " + KEY)
        self.ship()
        out = self.export_out(expect=1)
        for where in ("refs/ordexa/keep/blob", "pyproject.toml - PEM private key", "docs/AKIA", "commit "):
            self.assertIn(where, out)

    def test_item3_control_a_PEM_header_alone_in_a_fixture_is_an_observation(self):
        self.delivered()
        self.commit({"tests/fixtures/key.pem": PEM}, "fixture")
        self.ship()
        self.assertIn("observation: tests/fixtures/key.pem", self.export_out(expect=0))


class Item4(Fix):
    """The relay keeps the run records (XN-03)."""

    def remote(self):
        bare = os.path.join(tempfile.mkdtemp(prefix="ordexa-bare-"), "b.git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        self.git("remote", "add", "origin", bare)
        return bare

    def test_item4_handoff_names_the_remote_and_a_clone_without_runs_fetches_first(self):
        self.delivered()
        bare = self.remote()
        out = self.ordexa("handoff", expect=0)[1]
        self.assertIn("Remote origin lacks the refs/ordexa/* refspecs", out)
        self.git("push", "-q", "origin", "HEAD")
        clone = os.path.join(tempfile.mkdtemp(prefix="ordexa-relay-"), "c")
        branch = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        subprocess.run(["git", "clone", "-q", "-b", branch, bare, clone], check=True)
        root, self.root = self.root, type(self.root)(clone)
        try:
            step = self.ordexa("next")[1]
            self.assertIn("have no run records here: fetch them", step)
            self.assertNotIn("Begin T-0001", step)
            self.assertIn("runs    FAILED", self.ordexa("doctor")[1])
        finally:
            self.root = root
        self.ordexa("init", expect=0)                                         # the printed fix, in the original
        self.git("push", "-q", "origin")                                      # then git push, as printed
        self.root = type(self.root)(clone)
        try:
            self.walk(self.ordexa("next")[1])                                 # the printed fetch, as printed
            self.assertNotIn("no run records", self.ordexa("next")[1])
        finally:
            self.root = root

    def test_item4_control_with_runs_next_continues(self):
        self.delivered()
        self.assertNotIn("no run records", self.ordexa("next")[1])


class Item5(Fix):
    """The switch-back refusal's line works as printed (XA-09, XN-04, X11)."""

    def test_item5_the_printed_switch_back_line_is_written_as_printed(self):
        Demo.test_W21_DEMO_end_to_end_and_the_switch_back(self)

    def test_item5_control_a_switch_with_the_full_reopen_list_is_accepted(self):
        self.demo_done()
        self.ordexa("handoff", expect=0)
        self.commit({}, "documents")
        self.assertNotIn("I02", self.switch("DELIVERY", ["T-0002"]))


class Item6(Fix):
    """A stale or hand-made DELIVERABLE claim is named in every state (XA-10)."""

    def test_item6_a_hand_made_claim_mid_build_is_named_by_next_and_verify(self):
        self.use("DONE")
        self.commit({"plan/DELIVERY.md": "# 交付说明\n\n- DELIVERABLE: full rerun at 0123456789ab (M1)\n"}, "claim")
        out = self.ordexa("next")[1]
        self.assertIn("plan/DELIVERY.md says DELIVERABLE, but the status now is: 1 task(s) not DONE", out)
        self.assertIn("Observation: plan/DELIVERY.md says DELIVERABLE", self.ordexa("verify")[1])
        self.ordexa("handoff", expect=0)                                      # what the line names
        self.assertNotIn("says DELIVERABLE", self.ordexa("next")[1])

    def test_item6_control_no_document_no_line(self):
        self.use("DONE")
        self.assertNotIn("says DELIVERABLE", self.ordexa("next")[1])


class Item7(Fix):
    """The export destination and the zip (X1, X8, XA-05, XN-07)."""

    def test_item7_a_file_destination_is_I02_and_a_case_variant_is_inside(self):
        self.delivered()
        target = os.path.join(tempfile.mkdtemp(prefix="ordexa-f-"), "file")
        open(target, "w").close()
        self.assertIn("I02", self.ordexa("handoff", "--export", target, expect=1)[1])
        variant = str(self.root).swapcase()
        if os.path.exists(variant):                                           # a case-insensitive file system
            self.assertIn("inside the project", self.ordexa("handoff", "--export", os.path.join(variant, "out"),
                                                            expect=1)[1])

    def test_item7_symlinks_are_zipped_as_links_even_dangling(self):
        self.delivered()
        os.symlink("README.md", str(self.root / "docs-link"))
        os.symlink("missing.txt", str(self.root / "dangling"))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "links")
        self.ship()
        target = self.out()
        self.ordexa("handoff", "--export", target, expect=0)
        archive = next(os.path.join(target, n) for n in os.listdir(target) if n.endswith(".zip"))
        with zipfile.ZipFile(archive) as z:
            info = z.getinfo("dangling")
            self.assertEqual(info.external_attr >> 28, 0o12)                  # a link
            self.assertEqual(z.read("dangling"), b"missing.txt")

    def test_item7_control_a_new_folder_outside_is_written(self):
        self.delivered()
        self.assertIn("Self-check", self.export_out(expect=0))


class Item8(Fix):
    """Patterns (X3, XA-11)."""

    def test_item8_fine_grained_GitHub_a_Google_key_ending_in_dash_and_PGP(self):
        for text in ("github_pat_" + "A1" * 15, "k=AIza" + "B" * 34 + "-\n", "-----BEGIN PGP PRIVATE KEY BLOCK-----"):
            self.assertTrue(secrets.find(text), text)

    def test_item8_control_EXAMPLE_and_short_values(self):
        for text in ("AKIAIOSFODNN7EXAMPLE", "github_pat_short", "AIza123"):
            self.assertEqual(secrets.find(text), [], text)


class Item9(Fix):
    """HANDOFF.md says what is true (XN-01, XN-02, XN-10, X9)."""

    def test_item9_own_tests_the_task_in_progress_a_released_HOLD_and_a_pending_scope(self):
        self.all_done()
        self.ordexa("handoff", expect=0)
        row = next(x for x in self.doc("HANDOFF.md").splitlines() if x.startswith("| T-0002 |"))
        self.assertIn("tests/test_div.py", row)
        self.assertNotIn("tests/test_add.py", row)                            # T-0001's test is not T-0002's
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.ordexa("handoff", expect=0)
        self.assertIn("## Task in progress: T-0002", self.doc("HANDOFF.md"))
        self.use("TODO")
        self.batch([{"kind": "decision", "class": "process", "hold": True, "task": "T-0001", "channel": "chat",
                     "quote": "停", "text": "pause T-0001"}])
        import re
        held = re.findall(r"D-\d+", self.ordexa("add", "--from", "ordexa.batch.jsonl", expect=0)[1])[0]
        self.batch([{"kind": "decision", "class": "process", "hold": False, "corrects": held, "task": "T-0001",
                     "channel": "chat", "quote": "继续", "text": "release"}])
        self.ordexa("add", "--from", "ordexa.batch.jsonl", expect=0)
        self.ordexa("handoff", expect=0)
        waits = self.doc("HANDOFF.md").split("## Waiting for the owner")[1].split("##")[0]
        self.assertNotIn("HOLD " + held, waits)

    def test_item9_a_pending_scope_confirmation_waits_for_the_owner(self):
        self.use("TODO")
        prd = self.root / "PRD.md"
        prd.write_text(prd.read_text("utf-8") + "\n- 备注：仅整数。\n", encoding="utf-8")
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        block = [b["id"] for b in self.blocks() if "仅整数" in b["text"]][0]
        self.add([{"kind": "exclusion", "block": block, "reason": "a note"}])
        self.ordexa("plan", "--scope", expect=0)                              # SCOPE_PENDING (P2d-0 item 8)
        self.ordexa("handoff", expect=0)
        waits = self.doc("HANDOFF.md").split("## Waiting for the owner")[1].split("##")[0]
        self.assertIn("the scope page waits for the owner's confirmation", waits)

    def test_item9_control_PLANNED_waits_for_nothing(self):
        self.use("TODO")
        self.ordexa("handoff", expect=0)
        self.assertIn("- nothing", self.doc("HANDOFF.md").split("## Waiting for the owner")[1].split("##")[0])


class Item10(Fix):
    """DELIVERY.md in the owner's language (XN-08, XN-05, X7)."""

    def test_item10_titles_statements_and_the_commit_that_added_a_secret(self):
        self.delivered()
        text = self.doc("plan/DELIVERY.md")
        self.assertIn("两数相加", text.split("## 1")[1].split("## 2")[0])     # the scenario title
        self.assertIn("changed since then", text)
        self.commit({"docs/notes.md": KEY + "\n"}, "a key")
        added = self.git("rev-parse", "HEAD").strip()
        self.commit({"docs/notes.md": "none\n"}, "removed")
        self.ship()
        self.assertIn("history: at " + added[:12], self.export_out(expect=1))

    def test_item10_control_a_project_with_nothing_deferred_says_none(self):
        self.all_done()
        self.ordexa("handoff", expect=0)
        self.assertIn("- 无", self.doc("plan/DELIVERY.md").split("## 3")[1].split("## 4")[0])


class Item11(Fix):
    """Under DEMO, verify shows E05 as an observation (X12)."""

    def test_item11_an_uncovered_block_under_DEMO_is_observed_not_blocking(self):
        self.demo_done()
        prd = self.root / "PRD.md"
        prd.write_text(prd.read_text("utf-8") + "\n- 备注：仅整数。\n", encoding="utf-8")
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        self.commit({}, "source")
        status, out = self.ordexa("verify")
        self.assertIn("E05", out.split("Observations (not blocking):")[1])
        self.assertNotIn("E05", out.split("Observations (not blocking):")[0])

    def test_item11_control_under_DELIVERY_E05_blocks(self):
        self.use("TODO")
        prd = self.root / "PRD.md"
        prd.write_text(prd.read_text("utf-8") + "\n- 备注：仅整数。\n", encoding="utf-8")
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        self.assertIn("E05", self.ordexa("verify", expect=1)[1].split("Observations")[0])

