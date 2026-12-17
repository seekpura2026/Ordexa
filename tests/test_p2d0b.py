"""P2d-0b (PLAN v4.38 §8 "P2d-0b 细则" items 1-3): the last fix round of P2d-0. One regression and one control per
item; printed lines are run as printed. The flows come from X28, X29, X32 and X33."""
import os
import subprocess
import tempfile

from test_p2d0 import P2d0


class Item1(P2d0):
    """A changed accepted test counts the way E17 counts it (X28)."""

    def test_item1_a_comment_or_a_new_test_in_a_DONE_test_file_does_not_stop_the_next_task(self):
        self.use("DONE")
        test = (self.root / "tests/test_add.py").read_text("utf-8")
        self.commit({"tests/test_add.py": test + "\n# a note\n\n\ndef test_extra():\n    assert True\n"}, "additions")
        out = self.ordexa("next")[1]
        self.assertIn("Begin T-0002", out)
        self.assertNotIn("E17", self.ordexa("begin", "T-0002")[1])

    def test_item1_control_an_edited_DONE_test_still_takes_the_amendment_route(self):
        self.use("DONE")
        test = (self.root / "tests/test_add.py").read_text("utf-8")
        self.commit({"tests/test_add.py": test.replace("== 5", "== 2 + 3")}, "edited")
        self.assertIn("changed outside an amendment", self.ordexa("next")[1])
        self.assertIn("E17", self.ordexa("begin", "T-0002", expect=1)[1])


class Item2(P2d0):
    """The rewrite route only after a real fetch from every remote brought nothing (X32, X33)."""

    def relay(self, names=("origin",), with_runs=True):
        """A clone of the delivered project whose remotes are ``names``; the last one holds the runs if asked."""
        self.delivered()
        bares = {}
        for name in names:
            bares[name] = os.path.join(tempfile.mkdtemp(prefix="ordexa-bare-"), "b.git")
            subprocess.run(["git", "init", "-q", "--bare", bares[name]], check=True)
        branch = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        holder = bares[names[-1]]
        self.git("push", "-q", holder, branch, *(["refs/ordexa/*:refs/ordexa/*"] if with_runs else []))
        clone = os.path.join(tempfile.mkdtemp(prefix="ordexa-relay-"), "c")
        subprocess.run(["git", "clone", "-q", "-b", branch, holder, clone], check=True)
        subprocess.run(["git", "-C", clone, "remote", "remove", "origin"], check=True)
        for name in names:
            if names[-1] != name:
                self.sh("git push -q {} {}".format(bares[name], branch))
            subprocess.run(["git", "-C", clone, "remote", "add", name, bares[name]], check=True)
        return clone

    def test_item2_a_second_next_without_a_fetch_still_fetches_from_every_remote(self):
        clone = self.relay(("alpha", "zulu"))
        root = self.at(clone)
        try:
            self.ordexa("next")
            out = self.ordexa("next")                                         # no fetch in between
            self.assertNotIn("Still no run records", out[1])
            then = self.then(out[1])
            self.assertIn("git fetch alpha", then)
            self.assertIn("git fetch zulu", then)
            self.assertNotIn("rewrite HANDOFF.md", self.ordexa("doctor")[1])
            self.run_printed(then)
            self.assertNotIn("no run records here", self.ordexa("next")[1])
        finally:
            self.root = root

    def test_item2_control_after_a_real_empty_fetch_from_every_remote_the_rewrite_route(self):
        clone = self.relay(("origin",), with_runs=False)
        root = self.at(clone)
        try:
            self.run_printed(self.then(self.ordexa("next")[1]))               # the printed fetch: brings nothing
            out = self.ordexa("next")[1]
            self.assertIn("Still no run records after the fetch step", out)
            self.run_printed(self.then(out))                                  # the printed rewrite
            self.assertNotIn("no run records here", self.ordexa("next")[1])
        finally:
            self.root = root


class Item3(P2d0):
    """doctor keeps its report when the ledger cannot be read (X29)."""

    def test_item3_a_conflict_marker_keeps_the_report_and_fails_one_line(self):
        self.use("DONE")
        with open(str(self.root / ".ordexa/ledger/project/task.jsonl"), "a", encoding="utf-8") as ledger:
            ledger.write("<<<<<<< HEAD\n")
        code, out = self.ordexa("doctor")
        self.assertNotEqual(code, 0)
        for line in ("python ", "repo    ", "runs    FAILED: the relay check cannot read the project: I01"):
            self.assertIn(line, out)

    def test_item3_control_an_intact_project_has_no_runs_line(self):
        self.use("DONE")
        self.assertNotIn("runs    FAILED", self.ordexa("doctor")[1])
