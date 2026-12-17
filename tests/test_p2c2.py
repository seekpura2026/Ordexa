"""P2c-2 (PLAN v4.33 §8 "P2c-2 细则", docs/design/P2c.md Part 2): the delivery documents, handoff, the export and E20,
secret-shaped text, DEMO, and the v4.31 and v4.32 additions. One regression and one control per rule; W17-W22 are
walked with the commands next or a refusal prints."""
import json
import os
import tempfile

from build_support import DIV_SRC, DIV_TEST
from test_p2c1 import APPROVE, REJECT
from test_p2c1c import Flow

from ordexa import evidence, secrets  # noqa: E402

KEY = "AKIA" + "ABCDEFGHIJKLMNOP"


class Case(Flow):

    def doc(self, rel):
        return (self.root / rel).read_text("utf-8")

    def delivered(self):
        self.all_done()
        return self.ship()

    def ship(self):
        """Follow next to DELIVERABLE: reruns, reviews, the documents and their commit."""
        for _ in range(12):
            out = self.ordexa("next")[1]
            if "write the delivery documents" in out and "Commit everything" not in out:
                self.ordexa("handoff", expect=0)
            elif self.git("status", "--porcelain").strip():
                self.git("add", "-A")
                self.git("commit", "-q", "-m", "handoff")
            elif "Everything is done" in out:
                return out
            else:
                self.drive(1)
        return self.ordexa("next")[1]


class Documents(Case):

    def test_W17_documents_then_DELIVERABLE_and_no_loop(self):
        out = self.delivered()
        self.assertIn("State: DONE", out)
        self.assertIn("Everything is done: DELIVERABLE (plan/DELIVERY.md and HANDOFF.md are current).", out)
        self.assertIn("To ship it: ordexa handoff --export <folder>", out)
        self.assertEqual(self.git("status", "--porcelain").strip(), "")
        self.assertEqual(self.ordexa("next")[1], out)                          # committing the documents: no loop
        self.assertIn("DELIVERABLE: full rerun at", self.doc("plan/DELIVERY.md"))

    def test_W18_a_hand_edit_is_found_and_rewritten(self):
        self.delivered()
        self.commit({"plan/DELIVERY.md": self.doc("plan/DELIVERY.md").replace("DELIVERABLE", "可交付")}, "hand edit")
        out = self.ordexa("next")[1]
        self.assertIn("Everything is done; write the delivery documents (plan/DELIVERY.md).", out)
        self.assertIn("Then:  ordexa handoff", out)
        self.walk(out)
        self.assertIn("Everything is done: DELIVERABLE", self.ordexa("next")[1])

    def test_handoff_in_any_state_names_the_first_ready_task(self):
        self.use("DONE")
        self.assertIn("Status: 1 task(s) not DONE (T-0002)", self.ordexa("handoff", expect=0)[1])
        text = self.doc("HANDOFF.md")
        self.assertTrue(text.startswith("New clone? Run `git fetch origin '+refs/ordexa/*:refs/ordexa/*'`, then "
                                        "`ordexa doctor`, then `ordexa next`."))
        self.assertIn("## First ready task: T-0002", text)
        self.assertIn("- Status: 1 task(s) not DONE (T-0002)", text)

    def test_delivery_sections_and_counted_code_outside_every_DONE_scope(self):
        self.all_done()
        self.commit({"src/calc/extra.py": "X = 1\n"}, "code no task owns")
        self.ordexa("handoff", expect=0)
        text = self.doc("plan/DELIVERY.md")
        for head in ("## 1 已验证项及其等级", "## 2 只在 fake / sandbox 下验证的项", "## 3 未覆盖的 SHOULD / COULD",
                     "## 4 未验证的非功能 / 外部 / 部署项", "## 5 聊天渠道的确认与决定（已记录、未验证）", "## 6 假设与排除",
                     "## 7 变更"):
            self.assertIn(head, text)
        self.assertIn("- src/calc/extra.py", text.split("## 8")[1])
        self.assertNotIn("src/calc/add.py", text.split("## 8")[1])           # control: in T-0001's scope

    def test_known_problems_in_HANDOFF(self):
        self.all_done()
        self.ordexa("handoff", expect=0)
        known = self.doc("HANDOFF.md").split("## Known problems")[1].split("##")[0]
        self.assertIn("weak proof SC_0001 (T-0001): not-implemented", known)


class Export(Case):

    def out(self):
        return os.path.join(tempfile.mkdtemp(prefix="ordexa-out-"), "out")

    def test_W20_export_inside_the_project_is_E20(self):
        self.delivered()
        self.assertIn("E20 inside - the export would be written inside the project",
                      self.ordexa("handoff", "--export", "inside", expect=1)[1])

    def test_W20_stale_documents_then_bundle_zip_and_self_check(self):
        self.all_done()
        target = self.out()
        out = self.ordexa("handoff", "--export", target, expect=1)[1]
        self.assertIn("S01", out)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "handoff")
        out = self.ordexa("handoff", "--export", target, expect=0)[1]
        self.assertIn("Self-check: a clone from the bundle", out)
        names = sorted(os.listdir(target))
        self.assertTrue(any(n.endswith(".bundle") for n in names) and any(n.endswith(".zip") for n in names), names)

    def test_W20_a_key_in_HEAD_is_E20_and_EXAMPLE_is_not(self):
        self.delivered()
        self.commit({"config/settings.py": "KEY = '{}'\n".format(KEY.replace("ABCDEFGHIJKLMNOP", "IOSFODNN7EXAMPLE"))},
                    "an example key")
        self.ship()
        self.assertNotIn("E20", self.ordexa("handoff", "--export", self.out())[1])
        self.commit({"config/settings.py": "KEY = '{}'\n".format(KEY)}, "a real key")
        self.ship()                                                          # rerun, review, documents
        out = self.ordexa("handoff", "--export", self.out())[1]
        self.assertIn("E20 config/settings.py - AWS access key in HEAD", out)
        self.assertNotIn(KEY, out)

    def test_E20_a_key_in_HEAD_and_in_history(self):
        self.delivered()
        self.commit({"config/settings.py": "KEY = '{}'\n".format(KEY)}, "a key")
        self.commit({"config/settings.py": "KEY = None\n"}, "removed")
        self.ship()
        target = self.out()
        out = self.ordexa("handoff", "--export", target, expect=1)[1]
        self.assertIn("E20 config/settings.py - history: at", out)
        self.assertIn("--no-history", out)
        out = self.ordexa("handoff", "--export", target, "--no-history", expect=0)[1]
        self.assertIn("no history and no evidence", out)
        self.assertEqual([n.endswith("-no-history.zip") for n in os.listdir(target)], [True])

    def test_W20_a_PEM_header_in_a_test_side_file_is_an_observation(self):
        self.delivered()
        self.commit({"tests/fixtures/key.pem": "-----BEGIN RSA PRIVATE KEY-----\nabc\n"}, "a fixture key")
        self.ship()
        out = self.ordexa("handoff", "--export", self.out(), expect=0)[1]
        self.assertIn("observation: tests/fixtures/key.pem holds a PEM private-key header", out)


class Secrets(Case):

    def test_W22_a_secret_in_a_quote_or_a_batch_is_I02(self):
        self.use("TODO")
        out = self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote",
                          "the key is " + KEY, expect=1)[1]
        self.assertIn("I02 --quote - this looks like a secret (AWS access key)", out)
        self.assertNotIn(KEY, out)
        self.assertIn("this looks like a secret", self.add([{"id": "T-0001", "outcome": "加法 " + KEY}],
                                                            expect=1)[1])

    def test_secret_control_EXAMPLE_and_ordinary_words(self):
        self.assertEqual(secrets.find("AKIAIOSFODNN7EXAMPLE and plain words"), [])
        self.assertEqual(secrets.redact("no match here"), "no match here")

    def test_a_failure_message_holding_a_key_is_redacted_in_the_record(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": "def test_adds__SC_0001():\n    assert False, '{}'\n".format(KEY)}, "red")
        self.ordexa("run", "red", expect=0)
        text = json.dumps(evidence.read_runs(self.root)["T-0001"][-1])
        self.assertNotIn(KEY, text)
        self.assertIn("<redacted>", text)


class Demo(Case):

    def switch(self, profile, reopen=None):
        line = dict({"kind": "amendment", "reason": "owner: " + profile, "profile": profile},
                    **({"reopen": reopen} if reopen else {}))
        self.batch([line])
        out = self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl")[1]
        return out

    def test_W21_DEMO_end_to_end_and_the_switch_back(self):
        self.use("DONE")
        self.switch("DEMO")
        self.ordexa("amend", "apply", expect=0)
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("Profile DEMO", self.doc("plan/SCOPE.md"))
        self.confirm()                                                       # the owner confirms again
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red 2")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        out = self.ordexa("next")[1]
        self.assertIn("then close it (DEMO: L1 optional)", out)
        self.assertIn("State: BUILDING (profile DEMO)", out)
        self.assertIn("DONE", self.run_then())                               # high risk, no review: DONE@L0
        self.rerun()
        self.assertEqual(self.now(), "CLOSED")                                # no approval under DEMO
        self.ordexa("handoff", expect=0)
        self.assertIn("DEMO：不做交付声明", self.doc("plan/DELIVERY.md"))
        self.commit({}, "documents")
        out = self.switch("DELIVERY")                                        # back: the reopen list is required
        self.assertIn("I02", out)
        line = out.split("closed under DEMO: ", 1)[1].splitlines()[0]        # the printed line, as printed
        self.assertTrue(line.startswith('{"kind":"amendment",'), line)
        self.assertIn('"reopen":["T-0002"]', line)
        (self.root / "ordexa.batch.jsonl").write_text(line + "\n", encoding="utf-8")
        self.assertNotIn("I02", self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)[1])
        self.walk(self.ordexa("next")[1])                                    # apply, the scope again, the rework

    def test_DEMO_control_under_DELIVERY_a_high_risk_close_needs_its_review(self):
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red 2")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.assertIn("E16", self.ordexa("close", "T-0002", expect=1)[1])

    def test_DEMO_an_open_rejection_holds_the_milestone(self):
        self.use("DONE")
        self.switch("DEMO")
        self.ordexa("amend", "apply", expect=0)
        self.ordexa("plan", "--scope", expect=0)
        self.confirm()
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.add([{"id": "T-0002", "milestone": "M2"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "M2")
        self.rerun()
        self.assertEqual(self.now(), "CLOSED")
        self.review(REJECT)
        self.commit({}, "rejected")
        self.assertNotEqual(self.now(), "CLOSED")
        self.review(APPROVE + ("--answers", self.ledger("review")[-1]["id"]))
        self.assertEqual(self.now(), "CLOSED")


class Edges(Case):

    def test_v432_dependency_edges_and_the_observation(self):
        self.all_done()                                                      # T-0002 depends on T-0001
        self.rerun()
        edges = self.section(self.package(), "Handoff candidates (dependency edges)")
        self.assertIn("- T-0001 -> T-0002", edges)
        self.assertIn("no integration or e2e scenario", edges)
        self.assertIn("observation: no edge has an integration or e2e scenario", edges)

    def test_v432_control_a_single_member_has_no_edges(self):
        self.ready()
        self.rerun()
        self.assertIn("- none", self.section(self.package(), "Handoff candidates (dependency edges)"))

    def test_v432_the_help_line_on_human_judged_quality(self):
        from support import REPO
        self.assertIn("Quality only a person can judge", (REPO / "help/delivery.md").read_text("utf-8"))




class Cells(Case):
    """Design §2.9 cells and §2.11 walks (S3-Q64..Q69 = W17..W22), named for the state machine."""

    switch, out = Demo.switch, Export.out

    def test_S0_P12_handoff_in_any_state(self):
        Documents.test_handoff_in_any_state_names_the_first_ready_task(self)

    def test_S0_P14_handoff_export(self):
        Export.test_W20_stale_documents_then_bundle_zip_and_self_check(self)

    def test_S0_P15_a_profile_amendment_needs_the_owner_s_confirmation_again(self):
        Demo.test_W21_DEMO_end_to_end_and_the_switch_back(self)

    def test_S4_O12_a_member_reopened_by_the_switch_back_is_OPEN(self):
        Demo.test_W21_DEMO_end_to_end_and_the_switch_back(self)

    def test_S4_R12_an_open_rejection_holds_a_READY_milestone_under_DEMO(self):
        Demo.test_DEMO_an_open_rejection_holds_the_milestone(self)

    def test_S4_C12_a_green_rerun_closes_without_approval_under_DEMO(self):
        Demo.test_DEMO_an_open_rejection_holds_the_milestone(self)

    def test_S1_D8_demo_close_from_GREEN_OK(self):
        Demo.test_W21_DEMO_end_to_end_and_the_switch_back(self)

    def test_S1_F8_demo_no_review_for_a_high_risk_task(self):
        Demo.test_W21_DEMO_end_to_end_and_the_switch_back(self)

    def test_S3_Q64_W17(self):
        Documents.test_W17_documents_then_DELIVERABLE_and_no_loop(self)

    def test_S3_Q65_W18(self):
        Documents.test_W18_a_hand_edit_is_found_and_rewritten(self)

    def test_S3_Q66_W19_relay_a_new_clone_follows_HANDOFF_s_first_line(self):
        import shutil
        import subprocess
        self.delivered()
        clone = os.path.join(tempfile.mkdtemp(prefix="ordexa-clone-"), "c")
        subprocess.run(["git", "clone", "-q", str(self.root), clone], check=True)
        first = (self.root / "HANDOFF.md").read_text("utf-8").splitlines()[0]
        self.assertIn("git fetch origin '+refs/ordexa/*:refs/ordexa/*'", first)
        subprocess.run(["git", "-C", clone, "fetch", "-q", "origin", "+refs/ordexa/*:refs/ordexa/*"], check=True)
        shutil.copytree(str(self.root / ".ordexa" / "local"), os.path.join(clone, ".ordexa", "local"),
                        dirs_exist_ok=True)
        root, self.root = self.root, type(self.root)(clone)
        try:
            self.assertIn("Everything is done: DELIVERABLE", self.ordexa("next")[1])
        finally:
            self.root = root

    def test_S3_Q67_W20(self):
        Export.test_E20_a_key_in_HEAD_and_in_history(self)

    def test_S3_Q68_W21(self):
        Demo.test_W21_DEMO_end_to_end_and_the_switch_back(self)

    def test_S3_Q69_W22(self):
        Secrets.test_W22_a_secret_in_a_quote_or_a_batch_is_I02(self)
