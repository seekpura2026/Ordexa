"""P2b-1e regressions (PLAN v4.23 §8 "P2b-1e 细则", items 1-3): a known counterexample printed by next is still
valid for HEAD; one failed RED with all three kinds (only --unproven, either, only --against) walked both ways from
the first failure and from a partial one. Steps come from ``next`` and the refusals' paths."""
from state_support import ADD_SRC, ADD_TEST
from test_p2b1 import THEN
from test_p2b1b import P2b1bCase

ZERO = "\n\ndef test_zero__SC_0003():\n    assert add(0, 0) == 0\n"
CHANGED = ZERO + "    assert add(0, 7) == 7\n\n\ndef test_neg__SC_0004():\n    assert add(-1, 1) == 0\n"
SOURCES = {"none": "def add(a, b):\n    return b + a\n", "neg": "def add(a, b):\n    return abs(a) + b\n",
           "seven": "def add(a, b):\n    return 0 if b == 7 else a + b\n",
           "all": "def add(a, b):\n    return 0 if b == 7 else abs(a) + b\n"}


class ThreeKinds(P2b1bCase):
    """T-0001 closes holding SC-0001 and SC-0003; an amendment changes SC-0001's text and adds SC-0004. SC_0001 then
    offers only --unproven, SC_0003 either way (its accepted test changed and still passes), SC_0004 only
    --against (a new test that passes on HEAD)."""

    def three_kinds(self):
        self.use("TODO")
        self.add([{"kind": "scenario", "requirement": "R-0001", "title": "零加零", "layer": "unit",
                   "given": "a=0, b=0", "when": "调用 add", "then": "返回 0"},
                  {"id": "T-0001", "scenarios": ["SC-0001", "SC-0003"]}])
        self.replanned()
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST + ZERO}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("close", "T-0001", expect=0)
        self.batch([{"kind": "scenario", "requirement": "R-0001", "title": "负数相加", "layer": "unit",
                     "given": "a=-1, b=1", "when": "调用 add", "then": "返回 0"},
                    {"id": "T-0001", "scenarios": ["SC-0001", "SC-0003", "SC-0004"]}, {"id": "SC-0001", "then": THEN},
                    {"kind": "amendment", "reason": "owner: integer results; negative inputs"}])
        self.walk(self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)[1])
        for _ in range(4):  # the scope reconfirmation, plan and begin that next prints
            if "State: SCOPE_PENDING" in self.ordexa("next")[1]:
                self.confirm()
            if any(r.get("reopen") is not None for r in self.progress()):
                break
            self.walk(self.ordexa("next")[1])
        self.commit({"tests/test_add.py": ADD_TEST + CHANGED}, "SC-0003 changed, SC-0004 new")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertEqual(out.count("E09 "), 3, out)
        here = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        self.cx = {}
        for name, src in SOURCES.items():
            self.git("switch", "-q", "-c", "cx-" + name)
            self.commit({"src/calc/add.py": src}, name)
            self.cx[name] = self.git("rev-parse", "HEAD").strip()
            self.git("switch", "-q", here)
        return self.then_line()

    def replanned(self):
        self.ordexa("plan", "--scope", expect=0)
        self.confirm()
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def then_line(self):
        return next(x for x in self.ordexa("next")[1].splitlines() if x.startswith("Then:"))[6:].strip()

    def run_option(self, then, pick, commit):
        options = then.split(", or ")
        command = (options[0] if pick == "first" else options[-1]).replace("<commit>", self.cx[commit])
        return self.ordexa(*command.split()[1:])[1]

    def test_item2_the_three_kinds_in_one_failed_red(self):
        then = self.three_kinds()
        self.assertEqual(then, "ordexa run red --against <commit> --unproven SC_0001, or ordexa run red --against "
                               "<commit> --unproven SC_0001 --unproven SC_0003")

    def test_item2_walk_from_the_first_failure_first_option_to_the_close(self):
        then = self.three_kinds()
        self.assertIn("T-0001 RED_OK", self.run_option(then, "first", "all"))
        self.then()                                                     # run green, as next prints
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")       # submit
        self.to_review()

    def test_item2_walk_from_the_first_failure_last_option(self):
        then = self.three_kinds()
        self.assertIn("T-0001 RED_OK", self.run_option(then, "last", "neg"))

    def partly(self):
        then = self.three_kinds()
        out = self.run_option(then, "first", "neg")                     # beats SC_0004, not SC_0003
        self.assertIn("SC_0003", out)
        return self.then_line()

    def test_item2_walk_from_a_partial_failure_first_option(self):
        then = self.partly()
        self.assertEqual(then, "ordexa run red --against {0} --against <commit> --unproven SC_0001, or ordexa run "
                               "red --against {0} --unproven SC_0001 --unproven SC_0003".format(self.cx["neg"]))
        self.assertIn("T-0001 RED_OK", self.run_option(then, "first", "seven"))

    def test_item2_walk_from_a_partial_failure_last_option(self):
        self.assertIn("T-0001 RED_OK", self.run_option(self.partly(), "last", "seven"))

    def test_item1_a_known_commit_is_printed_only_while_valid_for_HEAD(self):
        for pick in ("first", "last"):  # both options walked after HEAD moved (P2b-1e item 1)
            self.partly()
            self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "quote": "整数", "text": "只要整数"},
                      {"id": "T-0001", "replan": "负责人：只要整数"}])
            self.replanned()                                            # HEAD moves on Ordexa's own files only
            then = self.then_line()
            self.assertNotIn(self.cx["neg"], then)
            self.assertEqual(then, "ordexa run red --against <commit> --unproven SC_0001, or ordexa run red "
                                   "--against <commit> --unproven SC_0001 --unproven SC_0003")
            here = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
            self.git("switch", "-q", "-c", "cx-again")
            self.commit({"src/calc/add.py": SOURCES["all"]}, "a counterexample for the new HEAD")
            self.cx["again"] = self.git("rev-parse", "HEAD").strip()
            self.git("switch", "-q", here)
            self.assertIn("T-0001 RED_OK", self.run_option(then, pick, "again"), pick)
            self.then()                                                 # run green, as next prints
            self.assertEqual(self.walk(self.ordexa("next")[1]), "ok", pick)  # submit

    def test_item3_one_token_takes_unproven(self):
        self.use("DONE")
        self.reopen_t1()
        self.commit({"src/calc/add.py": "def add(a, b):\n    return round(a + b, 10)\n"}, "src")
        self.then()
        self.then()
        text = self.ordexa("next")[1]
        self.assertIn("SC_0001 takes --unproven", text)
        self.assertNotIn("SC_0001 take --unproven", text)
