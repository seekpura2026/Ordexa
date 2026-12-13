#!/usr/bin/env python3
"""Build the repo-root ``rules.json`` from ``docs/rules.p1.json`` plus English help text.

The P0 catalogue (Chinese) is kept verbatim under ``zh``; the English fields are what
``ordexa help`` and error output show. Run with ``--check`` to fail when rules.json is stale.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = {
    "E01": ["test_E01_negative", "test_E01_positive"], "E02": ["test_E02_negative", "test_E02_positive"],
    "E03": ["test_E03_negative", "test_E03_positive"], "E04": ["test_E04_negative", "test_E04_positive"],
    "E05": ["test_E05_negative", "test_E05_positive"], "E06": ["test_E06_negative", "test_E06_positive",
                                                               "test_T18_must_scenario_removed"],
    "E07": ["test_T05_token_removed_from_test_name", "test_T06_skip_or_xfail_on_scenario_test",
            "test_D05_marker_token_and_unknown_token"],
    "E08": ["test_E08_red_commit_with_src", "test_D05_full_loop_two_tasks"],
    "E09": ["test_D05_missing_dependency_red_rejected", "test_D05_red_passing_test_rejected",
            "test_D05_red_assertion_failure_accepted"],
    "E10": ["test_T04_green_modifies_a_test_file", "test_T15_green_writes_outside_write_scope",
            "test_T22_green_adds_conftest_hook", "test_D05_full_loop_two_tasks"],
    "E11": ["test_T17_l1_checkout_differs_from_tree", "test_D05_full_loop_two_tasks"],
    "E12": ["test_T16_dirty_tree_at_run_or_close", "test_D05_full_loop_two_tasks"],
    "E13": ["test_T14_incompatible_version_range_on_writes", "test_D05_full_loop_two_tasks"],
    "E14": ["test_E14_negative", "test_E14_positive", "test_T13_requirement_changed_without_replan"],
    "E15": ["test_E15_negative", "test_E15_positive", "test_T11_open_closed_without_decision"],
    "E16": ["test_E16_high_risk_close_needs_approving_review", "test_D05_full_loop_two_tasks"],
    "E23": ["test_E23_close_reruns_done_scenarios", "test_D05_full_loop_two_tasks"],
}

EXTRA_TESTS = {
    "E01": ["test_F03_withdrawn_overturned_assumption_keeps_history"],
    "E05": ["test_F10_coverage_split_and_texts", "test_F08_open_cites_blocks"],
    "E06": ["test_F04_should_could_in_scope_or_deferred"],
    "E09": ["test_F13_red_test_without_assertion_rejected"],
    "E12": ["test_F12_review_scope_needs_committed_source", "test_T25_uncommitted_ledger_at_submit"],
    "E15": ["test_F07_conflicts_close_by_decision_and_block"],
}
EN = {
    "E01": ("Referenced ID does not exist or is withdrawn",
            "Every reference points to an entry of the right kind. Ordinary references must point to an active "
            "entry; a decision's closes, overturns, amends and on are history and may point to withdrawn entries.",
            "Check the spelling, or add the referenced entry first (same batch: \"@alias\"). If the target was "
            "withdrawn, withdraw or re-point the entry that refers to it; never withdraw or re-point a decision.",
            "Typed: a scenario's requirement must be a requirement ID; a block must be a current or changed block "
            "from `ordexa intake blocks`; an exclusion heading is a heading ID such as prd#3f2a9c1e."),
    "E02": ("Duplicate ID or token", "IDs are unique; scenario tokens are unique.",
            "Let the tool assign IDs and tokens; do not copy ledger lines by hand.",
            "In a batch, each \"as\" alias may be defined once."),
    "E03": ("Task dependency cycle", "Task depends_on links form a directed acyclic graph.",
            "Split the mutually dependent tasks, or merge them into one task.", ""),
    "E04": ("Scenario not in exactly one task", "Once tasks exist, every scenario belongs to exactly one task.",
            "Put the scenario into exactly one task's \"scenarios\" list (update the task by \"id\").", ""),
    "E05": ("Source block neither cited nor excluded",
            "Every current source block is cited by the \"blocks\" of a requirement, a reference or an OPEN item, "
            "or lies in an exclusion.",
            "Cite the block from the requirement, reference or OPEN it belongs to, or add an exclusion (heading "
            "range or block) with a reason; exclusions are listed on SCOPE.md.",
            "List uncovered blocks with `ordexa intake blocks --uncovered`. SCOPE.md splits the count: cited by "
            "requirements / references / OPEN items, excluded, uncovered. Under DELIVERY this blocks scope "
            "confirmation and planning."),
    "E06": ("Requirement scope not explicit",
            "Every active requirement has a scenario, unless it is SHOULD/COULD with \"deferred\" (a reason); a "
            "deferred requirement has no scenarios.",
            "Add a scenario placeholder ({\"kind\":\"scenario\",\"requirement\":\"R-0001\",\"title\":\"...\","
            "\"layer\":\"unit\"}), or, for a SHOULD/COULD not in this delivery, {\"id\":\"R-0003\","
            "\"deferred\":\"<reason>\"}. A MUST cannot be deferred until the owner changes its priority.",
            "SCOPE.md lists every deferral; confirming the page agrees to them. Un-defer with \"deferred\": null."),
    "E07": ("Executed set differs from inventory", "Run executes exactly the task's scenario tokens.",
            "Add missing tests or tokens, remove skip/xfail, remove duplicate tokens.", ""),
    "E08": ("RED commit contains src", "RED commits contain only test, test-support or config files.",
            "Move source changes to the GREEN commit.", ""),
    "E09": ("RED does not prove a failure",
            "RED accepts only ASSERTION or NOT_IMPLEMENTED failures, and each scenario test's own body contains an "
            "assert, pytest.raises/warns, or self.assert*/self.fail.",
            "Make the test fail on its target assertion, written in the test function itself; fix out-of-scope "
            "dependencies first.", "Assertions inside helpers do not count. Test strength is still a reviewer's job."),
    "E10": ("GREEN/REFACTOR changed files outside src or write scope",
            "GREEN and REFACTOR commits change only src inside the task's write scope.",
            "Move test/config changes back to RED; widening the write scope needs a new plan.", ""),
    "E11": ("L1 reproduction failed", "A clean checkout of the commit reproduces the same results.",
            "Find the difference locally (uncommitted changes, environment, flaky test), then submit again.", ""),
    "E12": ("Working tree not clean where the step requires it",
            "begin, submit and close need a fully clean tree, including the ledger (.ordexa/) and views (plan/); "
            "run red/green/refactor allows those tool-owned folders uncommitted; review scope needs every "
            "registered source committed and unchanged from HEAD.",
            "Commit or discard the changes (for sources, ledger and views: git add <source> .ordexa plan, then "
            "git commit), then retry.",
            "Evidence binds to commits, so the commit must hold what the step relies on."),
    "E13": ("Tool version outside the project's compatible range",
            "Writes require an ordexa version inside the range locked in .ordexa/config.json.",
            "Install a compatible ordexa version (doctor --migrate arrives in P2).", ""),
    "E14": ("Plan views out of date",
            "Ledger, config or sources changed after the last plan: a view differs from its recomputation.",
            "Run `ordexa plan` (or `ordexa plan --scope` before scope confirmation); a changed source needs "
            "`ordexa intake add` first and a new scope confirmation.",
            "Views end with an inputs stamp; `ordexa plan --check` recomputes them. Do not edit plan/ by hand."),
    "E15": ("OPEN or conflict closed without a decision",
            "An OPEN item or conflict marked closed has a decision whose \"closes\" names it.",
            "Add {\"kind\":\"decision\",\"closes\":\"Q-0001\",\"channel\":\"chat\","
            "\"text\":\"...\",\"quote\":\"<owner's words>\"}.",
            "You never set the status yourself: a decision with \"closes\" closes it."),
    "E23": ("Regression at close",
            "Close reruns the scenarios of every DONE task plus this task; any failure refuses the close.",
            "Fix the regression, then run green, submit and close again.",
            "This keeps earlier DONE tasks honest: a later task may not break them silently."),
    "E16": ("Close below the profile's level or review",
            "DELIVERY: a task is DONE at L1 or above; scope and high-risk tasks have reviews.",
            "Submit to get L1; add the missing review as `ordexa next` says.", ""),
}
OTHER = {
    "I01": ("input", "Line is not valid JSON", "Write one JSON object per line (no comments, no trailing commas)."),
    "I02": ("input", "Invalid field or value", "Use the fields and values listed in `ordexa help ledger`; "
            "fix every listed line, then run add again."),
    "I03": ("input", "Invalid command line", "Run `ordexa help start` or `ordexa <command> --help`."),
    "P01": ("input", "Path rejected", "Use a path inside the project that is not a symlink."),
    "S01": ("state", "Command not available in this state", "Run `ordexa next` and follow it."),
    "S02": ("state", "Project lock held", "Wait for the other command; if none runs, delete .ordexa/lock."),
    "S03": ("state", "GREEN/REFACTOR tests did not pass", "Fix the code inside the write scope, commit, run again."),
    "D01": ("state", "Runner canary failed or not yet recorded",
            "Run ordexa doctor. If an interpreter with pytest exists, point config python at it (ordexa init "
            "--python <path>); if installing is allowed, create .venv with pytest; otherwise ask the owner."),
    "D02": ("state", "pytest could not run or wrote no report",
            "Check that `<python> -m pytest --version` works; see `ordexa help failures`."),
    "O01": ("observe", "Requirement counts by priority", "Check that the priorities match the source."),
    "O03": ("observe", "Exclusion", "Make sure the reason is true; exclusions are shown to the owner."),
    "O04": ("observe", "Task BLOCKED", "Answer the OPEN item, or propose an assumption the owner confirms."),
    "O05": ("observe", "Requirement cites a changed block", "Point the requirement at the new block IDs."),
    "O06": ("observe", "Task waiting on a blocked dependency", "Unblock the dependency named in the message."),
    "O08": ("observe", "Requirement statement is rewritten",
            "The owner sees the statement beside the source text on SCOPE.md; keep the source's words when you can."),
    "O07": ("observe", "Test carries a token that is not in the ledger",
            "Fix the token, or add the scenario; unknown tokens are not run."),
}


def build():
    """Return the rules.json document."""
    source = json.loads((ROOT / "docs" / "rules.p1.json").read_text(encoding="utf-8"))
    out = []
    for rule in source["rules"]:
        title, check, fix, help_text = EN[rule["id"]]
        status = "active"
        zh = {key: rule[key] for key in ("title", "check", "negative_example", "positive_example", "fix")}
        out.append({"id": rule["id"], "level": rule["level"], "phase": rule["phase"], "status": status,
                    "title": title, "check": check, "fix": fix, "help": help_text,
                    "negative_example": rule["negative_example"], "positive_example": rule["positive_example"],
                    "tests": TESTS[rule["id"]] + EXTRA_TESTS.get(rule["id"], []), "zh": zh})
    for code, (level, title, fix) in OTHER.items():
        out.append({"id": code, "level": level, "phase": "P1", "status": "active", "title": title,
                    "check": title, "fix": fix})
    return {"schema": "ordexa/rules@1", "built_from": "docs/rules.p1.json", "rules": out}


def main(argv):
    text = json.dumps(build(), ensure_ascii=False, indent=1) + "\n"
    target = ROOT / "rules.json"
    if "--check" in argv:
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        if current != text:
            print("rules.json is stale: run python3 tools/build_rules.py")
            return 1
        print("rules.json is current")
        return 0
    target.write_text(text, encoding="utf-8")
    print("wrote rules.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
