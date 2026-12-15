"""P2b-2 flows (PLAN v4.24 §8 "P2b-2 细则" items 3-8 and 11, design §6): a source change walked through ``next`` and
the refusals' paths, asserting the end state. Each PRD edit is our own text."""
import json
import re
import sys

from build_support import DIV_SRC, DIV_TEST
from support import REPO
from test_p2b1 import P2b1Case

sys.path.insert(0, str(REPO))
from ordexa import intake  # noqa: E402

C1 = "- MUST C1：add(a, b) 返回 a 与 b 的和。"
C2 = "- MUST C2：div(a, b) 返回 a 除以 b 的商；b 为 0 时抛出 ValueError。"


class SourceCase(P2b1Case):

    def prd(self, old, new, path="PRD.md"):
        """Edit the PRD and register it again, as the drift step says."""
        target = self.root / path
        text = target.read_text("utf-8")
        self.assertIn(old, text)
        target.write_text(text.replace(old, new), encoding="utf-8")
        self.assertIn("register it again", self.ordexa("next")[1])
        return self.ordexa("intake", "add", path, "--kind", "prd", expect=0)[1]

    def req(self, ident):
        return next(r for r in self.ledger("requirement") if r["id"] == ident)

    def block_of(self, needle):
        return next(b for b in self.blocks() if needle in b["text"])

    def printed(self, out):
        """The step's batch objects and its Then commands."""
        mode, objects, commands = self.batch_lines(out)
        self.assertEqual(mode, "replace", out)
        return objects, commands

    def run_batch(self, objects, commands):
        (self.root / "ordexa.batch.jsonl").write_text("\n".join(json.dumps(o, ensure_ascii=False) for o in objects)
                                                      + "\n", encoding="utf-8")
        return [self.ordexa(*c.split()[1:]) for c in commands]

    def reconfirm(self):
        """From the scope page to a confirmed scope and a fresh plan, as next says."""
        for _ in range(4):
            out = self.ordexa("next")[1]
            if "State: SCOPE_PENDING" in out:
                self.confirm()
            elif "ordexa plan --scope" in out or "Then:  ordexa plan\n" in out:
                self.ordexa(*next(x for x in out.splitlines() if x.startswith("Then:"))[6:].split()[1:], expect=0)
            else:
                return out
        return self.ordexa("next")[1]

    def extend(self, section, needle, extra=None):
        """Append a section, cite its block from a new R-0003 held by T-0002, and reach PLANNED again."""
        self.use("TODO")
        self.prd(C2, C2 + "\n\n" + section)
        rows = [{"kind": "requirement", "as": "r", "source_ids": [], "blocks": [self.block_of(needle)["id"]],
                 "priority": "MUST", "statement": needle},
                {"kind": "scenario", "as": "s", "requirement": "@r", "title": needle, "layer": "unit"},
                {"id": "T-0002", "scenarios": ["SC-0002", "@s"], "replan": "加上 R-0003"}] + (extra or [])
        uncovered = [b for b in self.blocks() if b["id"] not in {rows[0]["blocks"][0]} and b["line"] > 5]
        rows += [{"kind": "exclusion", "block": b["id"], "reason": "示例"} for b in uncovered]
        self.add(rows)
        self.reconfirm()
        self.commit({}, "extended")

    def to_package(self):
        """T-0002 (high risk) submitted from DONE; next writes its review package."""
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red 2")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.assertIn("needs a review", self.ordexa("submit", "T-0002", expect=0)[1])
        self.ordexa("next")


class EditFlows(SourceCase):
    """§3.5: edits under TODO and DONE tasks, a keyword change, a deletion."""

    def test_S3_Q38_an_edit_under_a_TODO_task(self):
        self.use("TODO")
        was = self.block_of("ValueError")["id"]
        self.prd("抛出 ValueError。", "抛出 ZeroDivisionError。")
        out = self.ordexa("next")[1]
        self.assertIn("Cover the source: 1 block(s) unreferenced, 1 stale citation(s)", out)
        self.assertIn("R-0002 cites prd:5, edited (by ID C2): “…商；b 为 0 时抛出 ValueError。” → “…商；b 为 0 时抛出 "
                      "ZeroDivisionError。”", out)
        self.assertIn("Then:  ordexa add --from ordexa.batch.jsonl", out)
        objects, commands = self.printed(out)
        objects[0].update(statement="div(a, b) 返回 a 除以 b 的商；b 为 0 时抛出 ZeroDivisionError。")
        objects.append({"id": "SC-0002", "title": "除以零抛出 ZeroDivisionError", "then": "抛出 ZeroDivisionError"})
        self.assertEqual([c for c, _o in self.run_batch(objects, commands)], [0])
        out = self.reconfirm()
        self.assertIn("ordexa begin T-0001", out)
        self.assertEqual(self.req("R-0002")["blocks"], [self.block_of("ZeroDivisionError")["id"]])
        self.done_first_from_planned()
        out = self.ordexa("next")[1]
        self.assertIn("T-0002 needs replan: its basis changed (R-0002, SC-0002)", out)
        self.assertEqual(self.walk(out), "ok")                               # the replan line, then begin
        task = next(t for t in self.ledger("task") if t["id"] == "T-0002")
        self.assertEqual(task["basis_src"]["R-0002"], [self.block_of("ZeroDivisionError")["id"]])
        self.assertEqual(task["basis_src_before"]["R-0002"], [was])
        card = (self.root / "plan/tasks/T-0002.md").read_text("utf-8")
        self.assertIn("“MUST C2：div(a, b) 返回 a 除以 b 的商；b 为 0 时抛出 ZeroDivisionError。”", card)  # texts,
        self.assertNotRegex(card, r"src [0-9a-f]{8}")                                                    # no hashes

    def test_a_source_only_change_reads_source_text(self):
        self.use("TODO")
        self.prd("抛出 ValueError。", "抛出 ValueError 异常。")
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")           # the re-point line alone
        self.reconfirm()
        card = (self.root / "plan/tasks/T-0002.md").read_text("utf-8")
        self.assertIn("R-0002 (source text: “…出 ValueError。” → “…出 ValueError 异常。”)", card)

    def done_first_from_planned(self):
        self.commit({}, "replanned scope")
        self.ordexa("begin", "T-0001", expect=0)
        from state_support import ADD_SRC, ADD_TEST
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.close_t1()

    def test_S3_Q39_an_edit_under_a_DONE_task_takes_the_amendment_batch(self):
        self.use("DONE")
        self.prd("返回 a 与 b 的和。", "返回 a 与 b 的和，结果保留两位小数。")
        out = self.ordexa("next")[1]
        objects, commands = self.printed(out)
        self.assertEqual(objects[-1], {"kind": "amendment", "reason": "<why>"})
        self.assertEqual(commands, ["ordexa amend propose --from ordexa.batch.jsonl", "ordexa amend apply"])
        objects[0].update(statement="add(a, b) 返回 a 与 b 的和，结果保留两位小数。")
        objects[-1]["reason"] = "PRD: 和保留两位小数"
        self.assertEqual([c for c, _o in self.run_batch(objects, commands)], [0, 0])
        self.assertIn("T-0001 is STALE since AM-0001", self.ordexa("verify")[1])
        self.assertEqual(self.req("R-0001")["statement"], "add(a, b) 返回 a 与 b 的和，结果保留两位小数。")
        self.assertNotIn("E19", self.ordexa("verify")[1])
        task = next(t for t in self.ledger("task") if t["id"] == "T-0001")
        self.assertEqual(task["basis_src"]["R-0001"], [self.block_of("两位小数")["id"]])

    def test_S3_Q40_a_keyword_change_under_a_DONE_task_takes_the_priority_line_and_no_amendment(self):
        self.use("DONE")
        self.prd("MUST C1", "SHOULD C1")
        out = self.ordexa("next")[1]
        self.assertIn("priority keyword changed (by ID C1): MUST → SHOULD", out)
        self.assertNotIn("If the meaning changed", out)
        objects, commands = self.printed(out)
        self.assertEqual(objects, [{"id": "R-0001", "blocks": [self.block_of("SHOULD C1")["id"]],
                                    "priority": "SHOULD"}])
        self.assertEqual(commands, ["ordexa add --from ordexa.batch.jsonl"])
        self.assertEqual(self.walk(out), "ok")
        self.assertEqual(self.req("R-0001")["priority"], "SHOULD")
        self.assertNotIn("E19", self.ordexa("verify")[1])

    def test_S3_Q41_a_deletion_the_owner_retires_the_requirement(self):
        self.use("TODO")
        self.prd(C2 + "\n", "")
        out = self.ordexa("next")[1]
        self.assertIn("R-0002 cites prd:5, deleted", out)
        self.assertIn("The owner decides: retire R-0002", out)
        self.assertIsNone(self.batch_lines(out)[0])                          # no pasteable re-point
        choice = next(x for x in out.splitlines() if "To retire it:" in x).split("To retire it: ")[1]
        self.assertIn('{"id":"SC-0002","withdrawn":true} and {"id":"T-0002","replan":"<why>"}', choice)
        self.assertEqual(self.walk("Write: " + choice.replace(", then ", "\nThen:  ")), "ok")  # the owner's choice
        self.assertTrue(self.req("R-0002").get("withdrawn"))
        self.assertNotIn("stale citation", self.ordexa("verify")[1])


class RenameFlows(SourceCase):
    """§3.3, §3.6, §3.9: a heading rename asks only for the reconfirmation; a moved file; the page labels."""

    def test_S3_Q42_a_heading_rename_only_needs_the_reconfirmation(self):
        self.use("DONE")
        out = self.prd("## 1. 需求", "## 1. 功能需求")
        self.assertIn("2 changed: 2 anchored, 0 moved, 0 without anchor", out)
        self.assertIn("Heading renamed: “1. 需求” → “1. 功能需求”", out)
        out = self.ordexa("next")[1]
        self.assertIn("Generate the scope page", out)
        self.assertIn("heading renamed: “1. 需求” → “1. 功能需求”", out)
        self.ordexa("plan", "--scope", expect=0)
        page = (self.root / "plan/SCOPE.md").read_text("utf-8")
        self.assertIn("（沿用 2）", page)
        self.assertIn("（已变化 → prd:4）（标题已改：“1. 需求” → “1. 功能需求”）", page)
        self.assertIn("标题改名：“1. 需求” → “1. 功能需求”", page.split("<!-- ordexa:meta")[1])
        out = self.reconfirm()
        self.assertNotIn("replan", out)
        self.assertNotIn("E19", self.ordexa("verify")[1])
        self.assertIn("RV-", self.ledger("review")[-1]["id"])
        self.assertEqual(self.ledger("review")[-1]["bound"]["sources"]["prd"], intake.load_sources(self.root)[0][
            "sha256"])
        self.ordexa("plan", "--scope", expect=0)  # after the confirmation the change section is empty again
        self.assertNotIn("标题改名", (self.root / "plan/SCOPE.md").read_text("utf-8"))

    def test_S3_Q43_a_moved_file(self):
        self.use("DONE")
        (self.root / "docs").mkdir()
        self.git("mv", "PRD.md", "docs/PRD.md")
        out = self.ordexa("next")[1]
        self.assertIn("Source PRD.md missing or unreadable", out)
        line = next(x for x in out.splitlines() if "If it moved:" in x).split(": ", 1)[1]
        self.assertEqual(line, "ordexa intake add <new path> --kind prd --as prd")
        out = self.ordexa(*line.replace("<new path>", "docs/PRD.md").split()[1:], expect=0)[1]
        self.assertIn("Registered docs/PRD.md as 'prd': 2 blocks (0 new, 0 changed)", out)
        self.reconfirm()
        self.assertNotIn("stale citation", self.ordexa("verify")[1])
        self.assertEqual(intake.load_sources(self.root)[0]["path"], "docs/PRD.md")

    def test_the_default_alias_takes_a_moved_file_too(self):
        self.use("TODO")
        (self.root / "spec").mkdir()
        self.git("mv", "PRD.md", "spec/prd.md")  # default_alias("spec/prd.md") is "prd"
        out = self.ordexa("intake", "add", "spec/prd.md", "--kind", "prd", expect=0)[1]
        self.assertIn("as 'prd'", out)


class ExclusionFlows(SourceCase):
    """§3.4: a move under an excluded heading, a new block under it, and a heading exclusion after a rename."""

    def with_background(self):
        self.use("TODO")
        self.prd(C2, C2 + "\n\n## 2. 背景\n\n- 计算器给小学生用。")
        self.add([{"kind": "exclusion", "heading": "prd#" + intake.hash8("背景"), "reason": "背景介绍"}])

    def test_S3_Q44_a_move_under_an_excluded_heading_is_the_owner_s_choice(self):
        self.with_background()
        self.prd(C2 + "\n\n## 2. 背景\n\n- 计算器给小学生用。", "\n## 2. 背景\n\n- 计算器给小学生用。\n" + C2)
        out = self.ordexa("next")[1]
        self.assertIn("R-0002 cites prd:5, moved under “2. 背景” (EX-0001: 背景介绍)", out)
        self.assertIn("narrow the exclusion", out)
        self.assertIsNone(self.batch_lines(out)[0])
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("（在排除范围内：EX-0001）", (self.root / "plan/SCOPE.md").read_text("utf-8"))

    def test_a_new_block_under_an_excluded_heading_is_listed(self):
        self.with_background()
        self.reconfirm()
        self.prd("- 计算器给小学生用。", "- 计算器给小学生用。\n- 也给家长用。")
        self.assertIn("new at this registration, under an excluded heading: prd:10 “也给家长用。”",
                      self.ordexa("next")[1])
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("本次新增、落在排除标题下：prd:10 “也给家长用。”", (self.root / "plan/SCOPE.md").read_text("utf-8"))

    def test_S3_Q45_a_heading_exclusion_after_a_rename_gets_one_batch(self):
        self.with_background()
        self.prd("## 2. 背景\n\n- 计算器给小学生用。", "## 2. 项目背景\n\n- 计算器给小学生用。\n- 也给家长用。")
        out = self.ordexa("next")[1]
        self.assertIn("excluded headings were renamed", out)
        self.assertIn("EX-0001: “2. 背景” → “2. 项目背景”; new under it: prd:10 “也给家长用。”", out)
        objects, commands = self.printed(out)
        self.assertEqual(objects, [{"id": "EX-0001", "heading": "prd#" + intake.hash8("项目背景")}])
        self.assertEqual(self.walk(out), "ok")
        self.assertNotIn("E01", self.ordexa("verify")[1])


class Bindings(SourceCase):
    """§3.7, §3.8, §3.5 HOLD, and the tamper row."""

    def test_package_digest_a_rename_keeps_an_approval_an_edit_voids_it(self):
        self.to_package()
        self.prd("## 1. 需求", "## 1. 功能需求")  # no next in between: it would rewrite the package
        out = self.ordexa("review", "task", "T-0002", "--verdict", "approve", "--channel", "chat", "--by",
                          "fresh-session", "--commit", "HEAD", "--quote", "看过了")
        self.assertEqual(out[0], 0, out[1])
        self.to_package()
        self.prd("抛出 ValueError。", "抛出 ValueError（除数为零）。")
        out = self.ordexa("review", "task", "T-0002", "--verdict", "approve", "--channel", "chat", "--by",
                          "fresh-session", "--commit", "HEAD", "--quote", "看过了", expect=1)[1]
        self.assertIn("the requirements, source text or scenarios changed since the review package", out)

    def test_S3_Q46_a_re_registration_between_propose_and_apply(self):
        self.use("DONE")
        self.batch([{"id": "SC-0001", "title": "两数相加（整数）"}, {"kind": "amendment", "reason": "owner"}])
        self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)
        self.prd("## 1. 需求", "## 1. 功能需求")
        out = self.ordexa("amend", "apply", expect=1)[1]
        self.assertRegex(out, r"the sources changed since AM-0001 was proposed: propose it again")
        self.assertIn("$ ordexa amend propose --from ordexa.batch.jsonl", out)
        self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)
        self.ordexa("amend", "apply", expect=0)
        record = self.ledger("amendment")[-1]
        self.assertEqual(record["bound"]["sources"], {"prd": intake.load_sources(self.root)[0]["sha256"]})

    def test_S3_Q47_a_held_task_s_scenarios_wait_for_the_release(self):
        self.use("TODO")
        self.add([{"kind": "decision", "class": "process", "task": "T-0002", "hold": True, "channel": "chat",
                   "quote": "先停", "text": "pause"}])
        self.prd("抛出 ValueError。", "抛出 ZeroDivisionError。")
        out = self.ordexa("next")[1]
        self.assertIn("T-0002 is on HOLD (D-0001): its scenarios wait for the release.", out)
        self.assertEqual(self.walk(out), "ok")

    def test_tamper_row_re_pointing_at_a_registered_copy_restores_the_hash(self):
        """L0/L1 limit (help intake): a registered copy of the old text lets a DONE task skip its amendment."""
        self.use("DONE")
        self.write("NOTES.md", "# 笔记\n\n" + C1 + "\n")
        self.ordexa("intake", "add", "NOTES.md", "--kind", "spec", expect=0)
        self.prd("返回 a 与 b 的和。", "返回 a 与 b 的差。")
        copy = json.loads((self.root / ".ordexa/sources/notes.json").read_text("utf-8"))["blocks"][0]["id"]
        self.add([{"id": "R-0001", "blocks": [copy]}, {"kind": "exclusion", "block": self.block_of("的差")["id"],
                                                        "reason": "x"}])
        self.assertNotIn("E19", self.ordexa("verify")[1])                    # the stored hash is back: not detected
        self.ordexa("plan", "--scope", expect=0)
        self.assertRegex((self.root / "plan/SCOPE.md").read_text("utf-8"), r"\| R-0001 \|.*notes:3")


class Plumbing(SourceCase):
    """§2.2: loaded and merged ledgers give equal bases; task creation writes basis_src with the basis."""

    def test_loaded_and_merged_ledgers_give_equal_bases_and_creation_writes_basis_src(self):
        self.use("TODO")
        from ordexa.coord import Context
        from ordexa.ledger import apply_batch
        ctx = Context(self.root)
        merged = apply_batch(ctx.ledger, ctx.config, "b.jsonl", json.dumps({"id": "R-0001", "risk": "normal"}))[0]
        for task in ctx.ledger.of("task"):
            self.assertEqual(ctx.ledger.basis(task), merged.basis(merged.get("task", task["id"])))
            self.assertRegex(task["basis"][sorted(ctx.ledger.requirements_of(task))[0]], r" \| src [0-9a-f]{8}$")
            self.assertEqual(task["basis_src"], ctx.ledger.basis_src(task))


class Migration(SourceCase):
    """§4: step 2 appends the source hash and writes basis_src; stale() and the page body do not change."""

    def as_02x(self):
        """A DONE project as 0.2.x left it: no source hash in the basis, no basis_src, the lock 0.2.x."""
        self.use("DONE")
        path = self.root / ".ordexa/ledger/project/task.jsonl"
        rows = [json.loads(x) for x in path.read_text("utf-8").splitlines() if x.strip()]
        for row in rows:
            row.pop("basis_src", None)
            row["basis"] = {k: re.sub(r" \| src (?:[0-9a-f]{8}|-)$", "", v) if isinstance(v, str) else v
                            for k, v in row["basis"].items()}
        path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
                                for r in rows), encoding="utf-8")
        config = json.loads((self.root / ".ordexa/config.json").read_text("utf-8"))
        config["ordexa"] = {"series": "0.2.x", "min": "0.2.0"}
        (self.root / ".ordexa/config.json").write_text(json.dumps(config), encoding="utf-8")

    def stale_of_all(self):
        from ordexa.coord import Context
        ctx = Context(self.root)
        return {t["id"]: ctx.ledger.stale(t) for t in ctx.ledger.of("task")}

    def body(self):
        return (self.root / "plan/SCOPE.md").read_text("utf-8").split("<!-- ordexa:meta")[0]

    def test_step2_keeps_stale_and_the_body_and_runs_once(self):
        self.as_02x()
        body = self.body()
        self.assertIn("Then:  ordexa doctor --migrate", self.ordexa("next")[1])
        out = self.ordexa("doctor", "--migrate", expect=0)[1]
        self.assertIn("from ordexa 0.2.x to 0.3.x", out)
        self.assertIn("1. Pending review packages go stale once", out)
        self.assertIn("2. A pending amendment proposal lapses", out)
        self.assertNotIn("now raise E19", out)                              # step 1 did not run
        self.assertEqual(self.stale_of_all(), {"T-0001": [], "T-0002": []})
        tasks = self.ledger("task")
        self.assertTrue(all(re.search(r" \| src [0-9a-f]{8}$", t["basis"]["R-0001"]) for t in tasks if "R-0001" in
                            t["basis"]))
        self.assertTrue(all("basis_src" in t for t in tasks))
        before = (self.root / ".ordexa/ledger/project/task.jsonl").read_text("utf-8")
        self.assertIn("nothing to migrate", self.ordexa("doctor", "--migrate", expect=0)[1])
        from ordexa.doctor import src_step
        src_step(self.root)                                                  # a second run changes nothing
        self.assertEqual((self.root / ".ordexa/ledger/project/task.jsonl").read_text("utf-8"), before)
        self.ordexa("plan", "--scope", expect=0)
        self.assertEqual(self.body(), body)

    def test_an_interrupted_run_then_a_rerun_and_a_garbage_lock_and_0_1_x(self):
        self.as_02x()
        from ordexa.doctor import src_step
        src_step(self.root)                                                  # the ledger written, the lock not
        out = self.ordexa("doctor", "--migrate", expect=0)[1]
        self.assertIn("Migrated", out)
        self.assertEqual(self.stale_of_all(), {"T-0001": [], "T-0002": []})
        for lock in ({"series": "x", "min": "abc"}, {"series": "0.1.x", "min": "0.1.0"}):
            self.as_02x()
            config = json.loads((self.root / ".ordexa/config.json").read_text("utf-8"))
            config["ordexa"] = lock
            (self.root / ".ordexa/config.json").write_text(json.dumps(config), encoding="utf-8")
            out = self.ordexa("doctor", "--migrate", expect=0)[1]
            self.assertIn("now raise E19", out)                             # every step ran
            self.assertIn("Pending review packages go stale once", out)
            self.assertEqual(self.stale_of_all(), {"T-0001": [], "T-0002": []})
