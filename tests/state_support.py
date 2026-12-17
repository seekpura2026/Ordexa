"""State templates for the S1 cell tests (§5.5.6) and the hint check (F3).

One template project per task state (A TODO ... G DONE) is built once per test class; each test copies the
state it needs. ``follow`` executes the commands a refusal or ``next`` names, until a success or a designed
wait, failing on a repeated (state, reason) pair or after more than 6 steps.
"""
import json
import re
import shlex
import shutil
from pathlib import Path

from build_support import ADD_SRC, ADD_TEST, BuildCase

STATES = ("TODO", "ACTIVE", "RED_OK", "GREEN_OK", "REFACTOR_OK", "L1_OK", "DONE")
REFACTORED = "def add(a, b):\n    total = a + b\n    return total\n"
STRONGER = ADD_TEST + "    assert add(-1, 1) == 0\n"
BUILD = ("begin", "run", "submit", "close", "add", "plan")


def dollar_lines(text):
    return [line.strip()[2:] for line in text.splitlines() if line.strip().startswith("$ ")]


def then_commands(text):
    """Executable commands of ``next``'s Then line; [] for a designed wait (a human step or a choice)."""
    line = next((x for x in text.splitlines() if x.startswith("Then:")), "")[6:].strip()
    if "the $ lines" in line:
        return dollar_lines(text)
    parts = [p.strip() for p in re.split(r",\s*then\s+|,\s+", line) if p.strip()]
    if not parts or any("<" in p or " or " in p or not p.startswith(("ordexa ", "git ")) for p in parts):
        return []
    return parts


class StateCase(BuildCase):
    """Copies of the calc project at each task state of T-0001."""

    states = {}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        maker = cls("run")
        maker.root = cls.template.parent / "state"
        shutil.copytree(str(cls.template), str(maker.root), symlinks=True)
        steps = [("TODO", None), ("ACTIVE", lambda: maker.ordexa("begin", "T-0001", expect=0)),
                 ("RED_OK", lambda: (maker.commit({"tests/test_add.py": ADD_TEST}, "red"),
                                     maker.ordexa("run", "red", expect=0))),
                 ("GREEN_OK", lambda: (maker.commit({"src/calc/add.py": ADD_SRC}, "green"),
                                       maker.ordexa("run", "green", expect=0)))]
        for name, action in steps:
            if action:
                action()
            cls.states[name] = cls.snapshot(maker.root, name)
        maker.commit({"src/calc/add.py": REFACTORED}, "refactor")
        maker.ordexa("run", "refactor", expect=0)
        cls.states["REFACTOR_OK"] = cls.snapshot(maker.root, "REFACTOR_OK")
        shutil.rmtree(str(maker.root))
        shutil.copytree(str(cls.states["GREEN_OK"]), str(maker.root), symlinks=True)
        maker.ordexa("submit", "T-0001", expect=0)
        cls.states["L1_OK"] = cls.snapshot(maker.root, "L1_OK")
        maker.ordexa("close", "T-0001", expect=0)
        cls.states["DONE"] = cls.snapshot(maker.root, "DONE")

    @classmethod
    def snapshot(cls, root, name):
        target = cls.template.parent / name
        shutil.copytree(str(root), str(target), symlinks=True)
        return target

    def use(self, state):
        """Start this test from a copy of a state template."""
        shutil.rmtree(str(self.root))
        shutil.copytree(str(self.states[state]), str(self.root), symlinks=True)
        self.assertTrue(self.state_line().startswith("State: BUILDING") or state == "TODO")

    def state_line(self):
        return next(x for x in self.ordexa("next")[1].splitlines() if x.startswith("State:"))

    def progress(self, task="T-0001"):
        """The task's progress as the run records say (reads them through the tool's own module)."""
        import json
        refs = self.git("for-each-ref", "--format=%(objectname)", "refs/ordexa/runs/{}/".format(task)).split()
        return [json.loads(self.git("cat-file", "blob", ref)) for ref in refs]

    def follow(self, out, max_steps=6):
        """F3: execute the hint commands of a refusal, then ``next``'s, until ✓ or a designed wait.

        A step is one ordexa command; the git commands a hint names belong to the step they lead into.
        """
        commands, seen, steps = dollar_lines(out), set(), 0
        while steps <= max_steps:
            if not commands:
                text = self.ordexa("next")[1]
                writes = next((x for x in text.splitlines() if x.startswith("Write:")), "Write: nothing")
                if not writes.startswith("Write: nothing"):
                    return "wait"
                commands = dollar_lines(text) or then_commands(text)
                if not commands:
                    return "wait"
            command = commands.pop(0)
            args = shlex.split(command)
            if args[0] == "git":
                tests = {p for p in self.git("ls-files").split() if re.search(r"(^|/)(test_\w*|\w*_test)\.py$", p)}
                self.git(*args[1:])
                gone = tests - set(self.git("ls-files").split())
                self.assertFalse(gone, "a hint deleted tests: {}".format(", ".join(sorted(gone))))
                continue
            if args[1] == "next":
                steps += 1  # a step of only git commands and next still counts: no endless follow
                continue
            steps += 1
            code, out = self.ordexa(*args[1:])
            if code == 0:
                if args[1] in BUILD and not commands:
                    return "ok"
                continue
            reason = (self.state_line(), out.splitlines()[0] if out else "")
            self.assertNotIn(reason, seen, "the hints go round in circles: {}".format(out))
            seen.add(reason)
            commands = dollar_lines(out)
        self.fail("no ✓ or designed wait within {} steps".format(max_steps))

    def batch_lines(self, text):
        """(mode, [objects], commands) a message asks for: "with only {…}" and "with {…} and {…}" (P2b-2 §3.5)
        replace the batch, "add the line {…}" and "add {…} and {…} to it" append; the commands are the message's
        "then run …" or ``next``'s Then line."""
        decoder, found, mode = json.JSONDecoder(), [], None
        for marker, kind in (("with only ", "replace"), ("add the line ", "append"), ("Write: ordexa.batch.jsonl with ",
                                                                                     "replace")):
            at = text.find(marker)
            if at >= 0 and text[at + len(marker):].startswith("{"):
                item, end = decoder.raw_decode(text, at + len(marker))
                found.append(item)
                while text.startswith(" and {", end):
                    item, end = decoder.raw_decode(text, end + 5)
                    found.append(item)
                mode = mode or kind
                break
        for match in re.finditer(r"add (\{.*?\}) to it", text):
            found += [json.loads(x) for x in re.findall(r"\{[^{}]*\}", match.group(0))]
            mode = mode or "append"
        if not found:
            return None, [], []
        commands = re.findall(r"then run (ordexa amend propose --from \S+)", text)
        if "then ordexa amend propose --from ordexa.batch.jsonl and ordexa amend apply" in text:
            commands = ["ordexa amend propose --from ordexa.batch.jsonl", "ordexa amend apply"]
        return mode, found, commands or then_commands(text)

    def walk(self, out, max_steps=8):
        """P2b-1 §8.1: ``follow``, and at a Write step write the batch lines the message gives (placeholders filled),
        then run its commands. A Write step that names src or test files is a real wait ("wait")."""
        seen = set()
        for _ in range(max_steps):
            mode, objects, commands = self.batch_lines(out)
            if objects:
                text = "\n".join(re.sub(r"<[^<>]*>", "walked", json.dumps(o, ensure_ascii=False)) for o in objects)
                path = self.root / "ordexa.batch.jsonl"
                old = path.read_text("utf-8").rstrip("\n") + "\n" if mode == "append" and path.exists() else ""
                path.write_text(old + text + "\n", encoding="utf-8")
                for command in commands:
                    out = self.ordexa(*shlex.split(command)[1:])[1]
                continue
            if self.follow(out) == "ok":
                return "ok"
            out = self.ordexa("next")[1]
            key = (self.state_line(), next((x for x in out.splitlines() if x.startswith("Do:")), ""))
            self.assertNotIn(key, seen, "walk goes round in circles: " + out)
            seen.add(key)
            if not self.batch_lines(out)[1]:
                return "wait"
        self.fail("no ✓ or designed wait within {} steps".format(max_steps))

    def refused(self, *args, code=None, text=None):
        """Run a command that must be refused; assert no Run was written; follow its hint (F3)."""
        before = len(self.progress())
        status, out = self.ordexa(*args)
        self.assertEqual(status, 1, out)
        if code:
            self.assertIn(code, out.split()[0] if out else "")
        if text:
            self.assertIn(text, out)
        self.assertEqual(len(self.progress()), before, "a refused run writes no Run")
        self.assertIn(self.follow(out), ("ok", "wait"))
        return out

    def approve(self, task="T-0001", verdict="approve", by="fresh-session", extra=()):
        """Record a review the way the review step does: ``next`` writes the package, then the verdict."""
        self.ordexa("next")
        return self.ordexa("review", "task", task, "--verdict", verdict, "--channel", "chat", "--by", by,
                           "--commit", "HEAD", "--quote", "看过了", *extra)


__all__ = ["StateCase", "STATES", "REFACTORED", "STRONGER", "ADD_SRC", "ADD_TEST", "Path"]
