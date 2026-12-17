"""P2d-0 (PLAN v4.37 §8 "P2d-0 细则" items 1-8): the fix round at the head of P2d. One regression and one control per
item; every printed line or hint is run as printed. The flows come from X17, ZA-09, ZC-01..ZC-05, ZN-01..ZN-04, X24,
X26 and X27."""
import os
import shutil
import subprocess
import tempfile

from build_support import DIV_SRC, DIV_TEST
from test_p2c2 import KEY, Demo
from test_p2c2b import PEM, Fix

from ordexa import export  # noqa: E402


class P2d0(Fix):

    def sh(self, command, cwd=None):
        return subprocess.run(command, shell=True, cwd=str(cwd or self.root), capture_output=True, text=True)

    def then(self, out):
        return next(x for x in out.splitlines() if x.startswith("Then:"))[6:].strip()

    def run_printed(self, then):
        import shlex
        for part in then.split(", then "):
            if part.startswith("ordexa "):
                self.ordexa(*shlex.split(part)[1:])
            else:
                self.assertEqual(self.sh(part).returncode, 0, part)

    def at(self, folder):
        root, self.root = self.root, type(self.root)(folder)
        return root


class Item1(P2d0):
    """Relay: one test for Ordexa's HANDOFF.md, one rule for missing runs, only steps that can be done."""

    def remote_clone(self):
        bare = os.path.join(tempfile.mkdtemp(prefix="ordexa-bare-"), "b.git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        self.git("remote", "add", "origin", bare)
        self.ordexa("init", expect=0)
        branch = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        self.git("push", "-q", "origin", branch)                              # the branch only: runs stay behind
        clone = os.path.join(tempfile.mkdtemp(prefix="ordexa-relay-"), "c")
        subprocess.run(["git", "clone", "-q", "-b", branch, bare, clone], check=True)
        return clone

    def test_item1_runs_left_behind_get_the_fetch_step_and_the_printed_fetch_works(self):
        self.delivered()
        clone = self.remote_clone()
        root = self.at(clone)
        try:
            out = self.ordexa("next")[1]
            self.assertIn("have no run records here: fetch them", out)
            self.assertIn("git fetch origin", self.then(out))
            self.assertIn("runs    FAILED", self.ordexa("doctor")[1])
            self.assertIn("S01", self.ordexa("begin", "T-0001", expect=1)[1])
        finally:
            self.root = root
        self.git("push", "-q", "origin", "refs/ordexa/*:refs/ordexa/*")        # the original pushes its runs
        root = self.at(clone)
        try:
            self.run_printed(self.then(self.ordexa("next")[1]))
            self.assertNotIn("no run records here", self.ordexa("next")[1])
        finally:
            self.root = root

    def test_item1_no_remote_rewrites_HANDOFF_as_printed_and_the_tasks_restart(self):
        self.delivered()
        recv = tempfile.mkdtemp(prefix="ordexa-zip-")
        for name in os.listdir(str(self.root)):
            if name != ".git":
                src = os.path.join(str(self.root), name)
                (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, os.path.join(recv, name))
        self.sh("git init -q && git add -A && git commit -qm received", recv)
        root = self.at(recv)
        try:
            out = self.ordexa("next")[1]
            self.assertIn("no remote to fetch from", out)
            self.assertNotIn("git fetch", self.then(out))
            self.run_printed(self.then(out))
            self.assertNotIn("no run records here", self.ordexa("next")[1])
        finally:
            self.root = root

    def test_item1_control_a_copied_or_foreign_HANDOFF_triggers_nothing_an_edited_own_one_still_counts(self):
        self.use("TODO")
        self.commit({"HANDOFF.md": "New clone? Run `git fetch origin '+refs/ordexa/*:refs/ordexa/*'`\n\n"
                     "| T-0001 | another project's task | DONE |\n"}, "copied")
        self.assertNotIn("no run records here", self.ordexa("next")[1])
        self.commit({"HANDOFF.md": "# my notes (edited)\n\n| T-0001 | 加法 | DONE | M1 |\n"}, "own, edited")
        self.assertIn("no run records here", self.ordexa("next")[1])


class Item2(P2d0):
    """DEMO switch-back: a task begun again is not listed (X26)."""

    switch = Demo.switch

    def test_item2_a_reopened_task_begun_again_is_not_in_the_switch_back_list(self):
        self.demo_done()
        self.batch([{"kind": "amendment", "reason": "owner: redo div", "reopen": ["T-0002"]}])
        self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)
        self.ordexa("amend", "apply", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "reopen T-0002")
        self.ordexa("begin", "T-0002", expect=0)
        self.assertNotIn("I02", self.switch("DELIVERY"))

    def test_item2_control_a_REOPENED_DEMO_closed_task_is_listed(self):
        self.demo_done()
        self.batch([{"kind": "amendment", "reason": "owner: redo div", "reopen": ["T-0002"]}])
        self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)
        self.ordexa("amend", "apply", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "reopen T-0002")
        self.assertIn('"reopen":["T-0002"]', self.switch("DELIVERY"))


class Item3(P2d0):
    """The export scan reads what the bundle carries, from the objects themselves (ZC-01, X24, ZC-02)."""

    def test_item3_tree_entry_names_and_a_PEM_blob_in_a_tree_hung_on_a_ref(self):
        self.delivered()
        blob = self.sh("printf 'x' | git hash-object -w --stdin").stdout.strip()
        pem = self.sh("printf '%s' '{}' | git hash-object -w --stdin".format(PEM.replace("\n", "\\n"))).stdout.strip()
        tree = self.sh("printf '100644 blob {}\\t{}.txt\\n100644 blob {}\\tkey.pem\\n' | git mktree".format(
            blob, KEY, pem)).stdout.strip()
        self.git("update-ref", "refs/ordexa/keep/tree", tree)
        out = self.export_out(expect=1)
        self.assertIn("AWS access key", out)
        self.assertIn("PEM private key", out)                                  # hung on a ref: never test-side

    def test_item3_history_reads_ignore_the_user_s_git_config(self):
        self.delivered()
        self.git("config", "log.diffMerges", "combined")
        self.git("config", "diff.ignoreSubmodules", "all")
        self.commit({"deploy/{}.txt".format(KEY): "x\n"}, "a key-shaped name")
        self.git("rm", "-q", "deploy/{}.txt".format(KEY))
        self.git("commit", "-q", "-m", "removed")
        self.ship()
        self.assertIn("history: at", self.export_out(expect=1))

    def test_item3_control_a_fixture_PEM_reached_only_by_commits_is_an_observation(self):
        self.delivered()
        self.commit({"tests/fixtures/key.pem": PEM}, "fixture")
        self.ship()
        self.assertIn("observation: tests/fixtures/key.pem", self.export_out(expect=0))


class Item4(P2d0):
    """Printed ways out work as printed and touch only what they name (ZC-05, X27)."""

    def walk_out(self, out):
        for command in self.hint(out)[:-1]:
            self.assertEqual(self.sh(command).returncode, 0, command)
        return self.ordexa(*__import__("shlex").split(self.hint(out)[-1])[1:])[1]

    def test_item4_rename_to_a_free_name_and_delete_a_ref_directly_under_refs_ordexa(self):
        self.delivered()
        self.git("branch", "delivery")
        self.git("branch", "-m", "rel-" + KEY)
        out = self.export_out(expect=1)
        self.assertIn("git branch -m delivery-2", out)
        self.assertIn("Self-check", self.walk_out(out))
        self.git("update-ref", "refs/ordexa/" + KEY, "HEAD")
        self.assertIn("Self-check", self.walk_out(self.export_out(expect=1)))

    def test_item4_a_symbolic_ref_is_deleted_not_its_branch_and_shell_syntax_is_quoted(self):
        self.delivered()
        branch = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        self.git("symbolic-ref", "refs/ordexa/keep/rel-" + KEY, "refs/heads/" + branch)
        self.git("update-ref", "refs/ordexa/n$(touch${IFS}INJECTED)/" + KEY, "HEAD")
        out = self.export_out(expect=1)
        for _ in range(2):
            out = self.walk_out(out) if "E20" in out else out
        self.assertFalse((self.root / "INJECTED").exists())
        self.git("rev-parse", "--verify", "refs/heads/" + branch)             # the branch is still there

    def test_item4_control_a_plain_ref_folder_delete_then_the_export(self):
        self.delivered()
        self.git("update-ref", "refs/ordexa/notes/" + KEY, "HEAD")
        self.assertIn("Self-check", self.walk_out(self.export_out(expect=1)))


class Item5(P2d0):
    """E20 in a registered source names --kind and a commit that commits it (ZN-01)."""

    def test_item5_the_source_lines(self):
        class Ctx:
            sources = [{"path": "docs/my PRD.md", "kind": "spec"}]
            root = "."
        finding = export._hit(Ctx, "docs/my PRD.md", "AWS access key", "HEAD")
        self.assertIn("ordexa intake add 'docs/my PRD.md' --kind spec", finding.message)
        self.assertEqual(export._way_out(Ctx, [finding], "ordexa handoff --export x")[:2],
                         ["ordexa intake add 'docs/my PRD.md' --kind spec", "git add -A"])

    def test_item5_control_intake_add_with_kind_is_accepted(self):
        self.use("TODO")
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)


class Item6(P2d0):
    """E20 in an accepted test of a DONE task: the amendment route, never the next task's E16 (ZN-03)."""

    def test_item6_a_changed_accepted_test_reopens_its_owner_before_the_next_task(self):
        self.use("DONE")
        test = (self.root / "tests/test_add.py").read_text("utf-8")
        self.commit({"tests/test_add.py": test.replace("== 5", "== 2 + 3")}, "accepted test edited")  # P2d-0b 1
        out = self.ordexa("next")[1]
        self.assertIn("T-0001's accepted test tests/test_add.py changed outside an amendment", out)
        self.assertIn("E17", self.ordexa("begin", "T-0002", expect=1)[1])
        self.walk(out)                                                        # the printed amendment
        self.assertIn("T-0001", self.ordexa("next")[1])                       # T-0001 comes back first

    def test_item6_control_unchanged_accepted_tests_begin_the_next_task(self):
        self.use("DONE")
        self.assertIn("Begin T-0002", self.ordexa("next")[1])

    def test_item6_the_E20_names_the_amendment(self):
        class Ctx:
            sources = []
            accepted = {"tests/test_add.py": ["T-0001"]}
        finding = export._hit(Ctx, "tests/test_add.py", "AWS access key", "HEAD")
        self.assertIn("the amendment that reopens T-0001", finding.message)
        self.assertIn("ordexa amend propose --from ordexa.batch.jsonl", export._way_out(Ctx, [finding], "x"))


class Item7(P2d0):
    """The end step with a remote that lacks the refspecs (ZN-04)."""

    def test_item7_the_end_step_s_Then_is_the_fix(self):
        self.delivered()
        bare = os.path.join(tempfile.mkdtemp(prefix="ordexa-bare-"), "b.git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        self.git("remote", "add", "origin", bare)
        self.assertEqual(self.then(self.ordexa("next")[1]), "ordexa init, then git push")

    def test_item7_control_without_a_remote_nothing(self):
        self.assertTrue(self.then(self.delivered()).startswith("nothing"))


class Item8(P2d0):
    """SCOPED waits for nobody; DELIVERY.md names the agent's pending step (ZN-02)."""

    def test_item8_SCOPED(self):
        self.use("TODO")
        self.add([{"kind": "task", "outcome": "乘法", "scenarios": [], "write_scope": ["src/calc/mul.py"]}],
                 expect=None)
        self.assertIn("State: SCOPED", self.ordexa("next")[1])
        self.ordexa("handoff", expect=0)
        waits = self.doc("HANDOFF.md").split("## Waiting for the owner")[1].split("##")[0]
        self.assertIn("- nothing", waits)
        self.assertIn("plan not built", self.doc("plan/DELIVERY.md"))

    def test_item8_control_SCOPE_PENDING_waits_for_the_owner(self):
        self.use("TODO")
        prd = self.root / "PRD.md"
        prd.write_text(prd.read_text("utf-8") + "\n- 备注：仅整数。\n", encoding="utf-8")
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        block = [b["id"] for b in self.blocks() if "仅整数" in b["text"]][0]
        self.add([{"kind": "exclusion", "block": block, "reason": "a note"}])
        self.ordexa("plan", "--scope", expect=0)
        self.ordexa("handoff", expect=0)
        waits = self.doc("HANDOFF.md").split("## Waiting for the owner")[1].split("##")[0]
        self.assertIn("the scope page waits for the owner's confirmation", waits)
