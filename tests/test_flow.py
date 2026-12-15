"""End-to-end flow, decisions (D-02, D-03, D-07, D-13) and command behaviour."""
import json
import os
import subprocess
import sys
import unittest

from support import REPO, SMALL_PRD, ProjectCase


class FlowTests(ProjectCase):

    def assert_one_action(self, expected_state):
        code, out = self.ordexa("next", expect=0)
        lines = [x for x in out.strip().splitlines() if not x.startswith("WARNING")]
        self.assertLessEqual(len(lines), 15, out)
        self.assertTrue(lines[0].startswith("State: " + expected_state), out)
        self.assertTrue(any(x.startswith("Then:  ") for x in lines), out)
        self.assertTrue(lines[-1].startswith("Help:  ordexa help "), out)
        return out

    def test_D04_next_at_each_state(self):
        self.assertIn("ordexa init", self.assert_one_action("NOT_INITIALIZED"))
        self.ordexa("init", expect=0)
        self.assertIn("ordexa intake add", self.assert_one_action("INTAKE"))
        self.write("docs/PRD.md", (REPO / "examples" / "meeting-room" / "PRD.md").read_text("utf-8"))
        self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        self.assertIn("21 block(s) unreferenced", self.assert_one_action("INTAKE"))
        self.add(self.fixture("meeting_scope.jsonl"))
        self.assertIn("ordexa plan --scope", self.assert_one_action("INTAKE"))
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("Commit the registered sources first", self.assert_one_action("SCOPE_PENDING"))
        self.commit({}, "sources and ledger")
        self.assertIn("ordexa review scope", self.assert_one_action("SCOPE_PENDING"))
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.assertIn("Group scenarios into tasks (11", self.assert_one_action("SCOPED"))
        self.add(self.fixture("meeting_tasks.jsonl"))
        self.assertIn("Then:  ordexa plan", self.assert_one_action("SCOPED"))
        self.ordexa("plan", expect=0)
        out = self.assert_one_action("PLANNED")
        self.assertIn("T-0001 is next", out)
        self.assertIn("T-0001 is next; add given/when/then", out)

    def test_D13_review_scope_recorded_not_verified(self):
        self.meeting_scoped()
        review = self.ledger("review")[0]
        self.assertEqual(review["id"], "RV-0001")
        self.assertEqual((review["verdict"], review["channel"], review["verified"]), ("confirmed", "chat", False))
        self.assertEqual(review["quote"], "OK")
        self.assertEqual(review["covers"], ["A-0001"])
        self.assertTrue(review["bound"]["ledger"].startswith("sha256:"))
        self.assertEqual(len(review["bound"]["scope"]), 64)

    def test_D13_rejected_scope_shows_owner_words(self):
        self.start()
        self.add(self.fixture("meeting_scope.jsonl"))
        self.ordexa("plan", "--scope", expect=0)
        self.ordexa("review", "scope", "--verdict", "rejected", "--channel", "chat", "--quote", "R9 必须是 MUST",
                    expect=0)
        out = self.assert_one_action("SCOPE_PENDING")
        self.assertIn("R9 必须是 MUST", out)
        self.add([{"kind": "requirement", "id": "R-0009", "priority": "MUST", "deferred": None},
                  {"kind": "scenario", "requirement": "R-0009", "title": "auto release", "layer": "unit"}])
        self.assert_one_action("INTAKE")
        self.ordexa("plan", "--scope", expect=0)
        self.assert_one_action("SCOPE_PENDING")

    def test_D02_scope_change_needs_new_confirmation(self):
        self.meeting_planned()
        self.add([{"kind": "exclusion", "id": "EX-0001", "reason": "Background only"}])
        self.assertTrue(self.state().startswith("State: INTAKE"))
        code, out = self.ordexa("plan", expect=1)
        self.assertIn("S01", out)
        self.ordexa("plan", "--scope", expect=0)
        self.assertTrue(self.state().startswith("State: SCOPE_PENDING"))

    def test_D02_task_change_keeps_scope_confirmation(self):
        self.meeting_planned()
        self.add([{"kind": "task", "id": "T-0006", "outcome": "Booking stays under 500 ms"}])
        self.assertTrue(self.state().startswith("State: SCOPED"))
        self.ordexa("plan", expect=0)
        self.assertTrue(self.state().startswith("State: PLANNED"))

    def test_D02_changed_source_gives_new_blocks(self):
        self.meeting_planned()
        prd = self.root / "docs" / "PRD.md"
        prd.write_text(prd.read_text("utf-8").replace("最多持有 1 个预订", "最多持有 2 个预订"), encoding="utf-8")
        self.assertIn("register it again", self.ordexa("next")[1])
        code, out = self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        self.assertIn("21 blocks (1 new, 1 changed: 1 anchored, 0 moved, 0 without anchor)", out)
        code, out = self.ordexa("verify", expect=1)
        self.assertIn("E05 docs/PRD.md:20", out)
        self.assertIn("O05 ", out)
        self.assertIn("R-0006 cites changed block prd#6e8f3aac@c5e8619a, re-anchored to prd:20 (by ID R6)", out)
        self.assertIn("stale citation: R-0006 cites prd:20, edited (by ID R6)", out)
        self.assertTrue(self.state().startswith("State: INTAKE"))

    def test_D02_intake_segmentation(self):
        self.start(SMALL_PRD)
        rows = [(b["line"], b["trail"], b["kind"]) for b in self.blocks()]
        self.assertEqual(rows, [(4, ["Background"], "para"), (7, ["Requirements"], "item"),
                                (8, ["Requirements"], "item"), (12, ["Requirements"], "row"),
                                (14, ["Requirements"], "code"), (19, ["Open"], "item")])
        code, out = self.ordexa("intake", "blocks", expect=0)
        self.assertIn("[{}] 2. Requirements (line 6)".format(self.heading("2. Requirements")), out)
        self.assertIn("docs/PRD.md:12  | N3 | MUST: titles are at most 80 characters |", out)

    def test_D03_repeat_defaults_by_risk(self):
        self.start()
        self.add(self.fixture("meeting_scope.jsonl"))
        repeats = {row["requirement"]: row["repeat"] for row in self.ledger("scenario")}
        self.assertEqual(repeats["R-0005"], 3)
        self.assertEqual(repeats["R-0004"], 1)

    def test_D07_open_blocks_task_until_assumption_confirmed(self):
        self.small_covered()
        self.ordexa("plan", "--scope", expect=0)
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "ok", expect=0)
        self.add([{"kind": "task", "outcome": "notes", "scenarios": ["SC-0001"], "write_scope": ["src/notes.py"]},
                  {"kind": "task", "outcome": "limits", "scenarios": ["SC-0002"], "write_scope": ["src/limit.py"]}])
        self.ordexa("plan", expect=0)
        card = (self.root / "plan" / "tasks" / "T-0001.md").read_text("utf-8")
        self.assertIn("- 阻塞（来自台账）: Q-0001 未关闭，且没有已确认的假设", card)
        self.assertNotIn("阻塞（来自台账）", (self.root / "plan" / "tasks" / "T-0002.md").read_text("utf-8"))
        self.assertIn("O04 .ordexa/ledger/project/task.jsonl:1 - T-0001 is BLOCKED", self.ordexa("verify")[1])
        self.add([{"kind": "assumption", "covers": "Q-0001", "text": "no sync in v1"}])
        self.assertIn("is BLOCKED", self.ordexa("verify")[1], "a proposed assumption does not unblock")
        self.ordexa("plan", "--scope", expect=0)
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "yes", expect=0)
        self.ordexa("plan", expect=0)
        self.assertNotIn("阻塞（来自台账）", (self.root / "plan" / "tasks" / "T-0001.md").read_text("utf-8"))

    def test_D07_new_blocking_open_blocks_planned_task(self):
        self.meeting_planned()
        self.assertNotIn("BLOCKED:", self.ordexa("verify")[1])
        self.add([{"kind": "open", "on": ["R-0010"], "text": "May admins see names on the timeline?"}])
        out = self.ordexa("verify")[1]
        self.assertIn("T-0004 is BLOCKED: Q-0003 is open", out)
        self.add([{"kind": "open", "on": ["R-0011"], "blocking": False, "text": "Paging?"}])
        self.assertNotIn("Q-0004", self.ordexa("verify")[1])

    def test_D07_constrained_by_cross_cutting_requirement(self):
        self.meeting_planned()
        self.add([{"kind": "decision", "closes": "Q-0001", "overturns": ["A-0001"], "channel": "chat",
                   "text": "Use OIDC from day one", "quote": "用 OIDC"}])
        out = self.ordexa("verify")[1]
        self.assertIn("T-0002 is BLOCKED: needs replan: its basis changed (A-0001, D-0001)", out)
        self.assertIn("T-0005 is BLOCKED", out)
        code, out = self.add([{"kind": "task", "id": "T-0002", "write_scope": ["src/auth/"]}], expect=1)
        self.assertIn("T-0002: its basis changed (A-0001, D-0001); add \"replan\"", out)
        self.add([{"kind": "task", "id": "T-0002", "replan": "OIDC login replaces the local accounts"},
                  {"kind": "task", "id": "T-0005", "replan": "nothing to change: the audit log is the same"},
                  {"kind": "task", "id": "T-0003", "constrained_by": ["R-0013"]},
                  {"kind": "open", "on": ["R-0013"], "text": "Which OIDC provider?"}])
        out = self.ordexa("verify")[1]
        self.assertNotIn("T-0002 is BLOCKED", out)
        self.assertIn("T-0003 is BLOCKED: Q-0003", out)
        self.assertNotIn("T-0003 is BLOCKED: needs replan", out, "a task's own change takes the current elements")
        self.assertIn("replan is accepted only when its basis changed", self.add(
            [{"kind": "task", "id": "T-0002", "replan": "again"}], expect=1)[1])

    def test_add_batch_errors_name_the_line(self):
        self.start()
        self.write(".ordexa/b.jsonl", '\n{"kind":"requirement","statement":"s","priority":"MUST"}\n{bad\n')
        code, out = self.ordexa("add", "--from", ".ordexa/b.jsonl", expect=1)
        self.assertIn("I01 .ordexa/b.jsonl:3", out)
        code, out = self.add([{"kind": "requirement", "statement": "s", "priority": "MUST", "prio": 1}], expect=1)
        self.assertIn("I02 ordexa.batch.jsonl:1 - unknown field(s) for requirement: prio", out)
        code, out = self.add([{"kind": "requirement", "statement": "s"}], expect=1)
        self.assertIn("needs the field \"priority\"", out)
        code, out = self.add([{"kind": "task", "outcome": "o", "write_scope": ["../x"]}], expect=1)
        self.assertIn("I02", out)
        code, out = self.add([{"kind": "review", "verdict": "confirmed"}], expect=1)
        self.assertIn("I02", out)

    def test_add_modules_and_updates(self):
        self.start()
        self.add([{"kind": "requirement", "module": "booking", "statement": "s", "priority": "COULD"}])
        self.add([{"kind": "requirement", "id": "R-0001", "priority": "SHOULD"}])
        self.assertEqual(self.ledger("requirement", "booking")[0]["priority"], "SHOULD")
        config = json.loads((self.root / ".ordexa" / "config.json").read_text("utf-8"))
        self.assertEqual(config["modules"], ["project", "booking"])

    def test_plan_requires_confirmed_scope(self):
        self.start()
        code, out = self.ordexa("plan", expect=1)
        self.assertIn("S01", out)
        self.assertIn("help: ordexa help S01", out)

    def test_review_needs_current_scope_page(self):
        self.start()
        self.add(self.fixture("meeting_scope.jsonl"))
        self.ordexa("plan", "--scope", expect=0)
        self.add([{"kind": "requirement", "id": "R-0003", "priority": "COULD"}])
        code, out = self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "ok",
                                expect=1)
        self.assertIn("E14 plan/SCOPE.md", out)

    def test_P01_paths_stay_inside_project(self):
        self.ordexa("init", expect=0)
        outside = self.root.parent / (self.root.name + "-outside.md")
        outside.write_text("# x\n", encoding="utf-8")
        self.addCleanup(outside.unlink)
        code, out = self.ordexa("intake", "add", "../" + outside.name, "--kind", "prd", expect=1)
        self.assertIn("P01", out)
        try:
            os.symlink(str(outside), str(self.root / "link.md"))
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        code, out = self.ordexa("intake", "add", "link.md", "--kind", "prd", expect=1)
        self.assertIn("P01", out)
        self.assertIn("symlinks are not followed", out)

    def test_S02_project_lock(self):
        self.start()
        (self.root / ".ordexa" / "lock").write_text("1 1\n", encoding="utf-8")
        code, out = self.add([{"kind": "requirement", "statement": "s", "priority": "MUST"}], expect=1)
        self.assertIn("S02 .ordexa/lock", out)
        code, out = self.ordexa("doctor", expect=1)
        self.assertIn(".ordexa/lock exists", out)

    def test_doctor_basic(self):
        self.ordexa("init", "--python", sys.executable, expect=0)
        code, out = self.ordexa("doctor")
        for word in ("python  3.", "git     ", "ordexa  0.3.0", "profile DELIVERY", "compatible", "canary  "):
            self.assertIn(word, out)
        has_pytest = subprocess.run([sys.executable, "-c", "import pytest"], capture_output=True).returncode == 0
        self.assertEqual(code, 0 if has_pytest else 1, out)
        if not has_pytest:
            self.assertIn("-m pip install pytest", out)
            self.assertIn("ordexa init --python .venv", out)

    def test_help_every_code_and_topic(self):
        catalogue = json.loads((REPO / "rules.json").read_text("utf-8"))["rules"]
        for rule in catalogue:
            code, out = self.ordexa("help", rule["id"], expect=0)
            self.assertIn(rule["id"], out)
        for topic in ("start", "intake", "ledger", "references", "scope", "open", "plan", "verify", "build",
                      "rework", "tokens", "failures", "evidence"):
            self.ordexa("help", topic, expect=0)
        code, out = self.ordexa("help", "nonsense", expect=1)
        self.assertIn("I02", out)

    def test_every_printable_code_has_help(self):
        import re
        source = "".join(p.read_text("utf-8") for p in (REPO / "ordexa").rglob("*.py"))
        known = {r["id"] for r in json.loads((REPO / "rules.json").read_text("utf-8"))["rules"]}
        printable = set(re.findall(r"\b([EISDOP]\d\d)\b", source))
        self.assertEqual(printable - known, set())
        for code in sorted(printable):
            code_, out = self.ordexa("help", code, expect=0)
            self.assertIn("Fix", out)
        code, out = self.ordexa("help", expect=0)
        self.assertLessEqual(len(out.splitlines()), 30, "the index fits one screen")
        for code in known:
            self.assertIn(code, out)

    def test_statemachine_cells_have_tests(self):
        import re
        lists = [json.loads((REPO / "docs" / name).read_text("utf-8")) for name in ("statemachine.p1.json",
                                                                                    "statemachine.p2.json")]
        listed = {k: [i for d in lists for i in d[k]] for k in ("cells", "substates", "paths")}
        names = set(re.findall(r"def (test_\w+)\(", "".join(p.read_text("utf-8")
                                                             for p in (REPO / "tests").glob("test_*.py"))))
        for ident in listed["cells"] + listed["substates"] + listed["paths"]:
            stem = "test_" + re.sub(r"[-.]", "_", ident)
            self.assertTrue(any(n == stem or n.startswith(stem + "_") for n in names), ident)

    def test_rules_name_existing_tests(self):
        source = "".join(p.read_text("utf-8") for p in (REPO / "tests").glob("test_*.py"))
        for rule in json.loads((REPO / "rules.json").read_text("utf-8"))["rules"]:
            for name in rule.get("tests", []):
                self.assertIn("def {}(".format(name), source, rule["id"])

    def test_rules_json_is_built_from_catalogue(self):
        done = subprocess.run([sys.executable, "-I", str(REPO / "tools" / "build_rules.py"), "--check"],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_budgets(self):
        done = subprocess.run([sys.executable, "-I", str(REPO / "tools" / "check_budgets.py")],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("budgets: ok", done.stdout)


if __name__ == "__main__":
    unittest.main()
