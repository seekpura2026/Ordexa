"""P2b-1d regressions (PLAN v4.22 §8 "P2b-1d 细则", items 1-3): every command next prints after a partly failed RED
works as printed; a test name bound to a live token now is never retired; E17 names each owner once. Steps come from
``next`` and the refusals' paths."""
from build_support import DIV_SRC, DIV_TEST
from state_support import ADD_SRC, ADD_TEST
from test_p2b1c import MixedOffers

PAIR = ("import pytest\n\nfrom calc.add import add\n\n\ndef _check(value):\n{helper}\n\n\n"
        "def test_adds__SC_0001():\n    assert add(2, 3) == 5\n\n\n@pytest.mark.sc(\"{sc}\")\ndef test_pair():\n"
        "    _check(add(2, -2))\n")
STRICT, VACUOUS = "    assert value == 0", "    return None"


class PartialFailures(MixedOffers):
    """Item 1: after the K1 mix, a RED that a flag got partly through still prints every flag the next RED needs."""

    def side(self, name, src):
        here = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        self.git("switch", "-q", "-c", name)
        self.commit({"src/calc/add.py": src}, name)
        sha = self.git("rev-parse", "HEAD").strip()
        self.git("switch", "-q", here)
        return sha

    def partly_failed(self):
        """--unproven SC_0001 got through; a counterexample that does not beat SC_0003 failed it."""
        text = self.failed_mixed_red()
        weak = self.side("cx-weak", "def add(a, b):\n    return b + a\n")
        then = next(x for x in text.splitlines() if x.startswith("Then:"))[6:].strip()
        out = self.ordexa(*then.replace("<commit>", weak).split()[1:], expect=1)[1]
        self.assertIn("SC_0003", out)
        return self.ordexa("next")[1]

    def test_item1_a_partly_failed_red_keeps_every_flag(self):
        text = self.partly_failed()
        then = next(x for x in text.splitlines() if x.startswith("Then:"))
        self.assertEqual(then, "Then:  ordexa run red --against <commit> --unproven SC_0001")

    def test_item1_walk_after_a_partial_failure_first_option(self):
        text = self.partly_failed()
        self.assertIn("T-0001 RED_OK", self.run_printed(text, "first"))
        self.then()
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")
        self.to_review()

    def test_item1_walk_after_a_partial_failure_last_option(self):
        text = self.partly_failed()
        self.assertIn("T-0001 RED_OK", self.run_printed(text, "last"))
        self.then()
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")
        self.to_review()

    def test_item1_after_unproven_alone_the_next_command_keeps_it(self):
        self.failed_mixed_red()
        out = self.ordexa("run", "red", "--unproven", "SC_0001", expect=1)[1]
        self.assertIn("SC_0003", out)
        text = self.ordexa("next")[1]
        then = next(x for x in text.splitlines() if x.startswith("Then:"))
        self.assertEqual(then, "Then:  ordexa run red --against <commit> --unproven SC_0001")
        self.assertIn("T-0001 RED_OK", self.run_printed(text, "first"))

    def test_item1_a_beaten_token_keeps_its_commit(self):
        self.use("DONE")
        self.reopen_t1([{"kind": "scenario", "requirement": "R-0001", "title": "负数相加", "layer": "unit",
                         "given": "a=-1, b=1", "when": "调用 add", "then": "返回 0"},
                        {"kind": "scenario", "requirement": "R-0001", "title": "零加零", "layer": "unit",
                         "given": "a=0, b=0", "when": "调用 add", "then": "返回 0"},
                        {"id": "T-0001", "scenarios": ["SC-0001", "SC-0003", "SC-0004"]}], "SC-0003 new, SC-0004 new")
        if "ordexa begin T-0001" in self.ordexa("next")[1]:
            self.walk(self.ordexa("next")[1])
        self.commit({"tests/test_add.py": ADD_TEST + "\n\ndef test_neg__SC_0003():\n    assert add(-1, 1) == 0\n"
                     "\n\ndef test_zero__SC_0004():\n    assert add(0, 0) == 0\n"}, "two new tests")
        self.ordexa("run", "red", expect=1)
        neg = self.side("cx-neg", "def add(a, b):\n    return abs(a) + b\n")  # beats SC_0003 only
        out = self.ordexa("run", "red", "--against", neg, expect=1)[1]
        self.assertIn("SC_0004", out)
        then = next(x for x in self.ordexa("next")[1].splitlines() if x.startswith("Then:"))
        self.assertEqual(then, "Then:  ordexa run red --against {} --against <commit>".format(neg))
        zero = self.side("cx-zero", "def add(a, b):\n    return a + b + (a == 0 and b == 0)\n")
        self.assertIn("T-0001 RED_OK", self.ordexa(*then[6:].strip().replace("<commit>", zero).split()[1:])[1])


class LiveBindings(MixedOffers):
    """Item 2 (K4): history says test_pair was SC_0003's, now retired; it is bound to live SC_0004. Its helper made
    vacuous by a later task is an E17 key, named with its owner once (item 3)."""

    def test_item2_a_test_bound_to_a_live_token_now_is_never_retired(self):
        self.use("TODO")
        self.add([{"kind": "scenario", "as": "p", "requirement": "R-0001", "title": "负数相加", "layer": "unit",
                   "given": "a=2, b=-2", "when": "调用 add", "then": "返回 0"},
                  {"id": "T-0001", "scenarios": ["SC-0001", "@p"]}])
        self.rescope()
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": PAIR.format(helper=STRICT, sc="SC-0003")}, "red")
        self.ordexa("run", "red", expect=0)
        self.add([{"kind": "scenario", "as": "q", "requirement": "R-0001", "title": "负数相加（改）",
                   "layer": "unit", "given": "a=2, b=-2", "when": "调用 add", "then": "返回 0"},
                  {"id": "SC-0003", "withdrawn": True},
                  {"id": "T-0001", "scenarios": ["SC-0001", "@q"], "replan": "SC-0003 换成 SC-0004"}])
        self.rescope()
        self.commit({"tests/test_add.py": PAIR.format(helper=STRICT, sc="SC-0004")}, "re-point test_pair")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.walk(self.ordexa("next")[1])
        if "needs a review" in self.ordexa("next")[1]:
            self.approve()
            self.commit({}, "approved")
            self.ordexa("close", "T-0001", expect=0)
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST, "tests/test_add.py": PAIR.format(helper=VACUOUS, sc="SC-0004")},
                    "red 2, the helper made vacuous")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        out = self.ordexa("close", "T-0002", expect=1)[1]
        self.assertIn("E17 T-0002", out)
        self.assertIn("tests/test_add.py (T-0001)", out)
        self.assertNotIn("T-0001, T-0001", out)

    def rescope(self):
        self.ordexa("plan", "--scope", expect=0)
        self.confirm()
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
