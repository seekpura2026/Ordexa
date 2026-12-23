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
    "E11": ["test_T39_imports_from_the_working_tree", "test_N04_test_side_shadow_package_cannot_stand_in",
            "test_D05_full_loop_two_tasks"],
    "E12": ["test_T16_dirty_tree_at_run_or_close", "test_D05_full_loop_two_tasks"],
    "E13": ["test_T14_incompatible_version_range_on_writes", "test_D05_full_loop_two_tasks"],
    "E14": ["test_E14_negative", "test_E14_positive", "test_T13_requirement_changed_without_replan"],
    "E15": ["test_E15_negative", "test_E15_positive", "test_T11_open_closed_without_decision"],
    "E16": ["test_E16_high_risk_close_needs_approving_review", "test_D05_full_loop_two_tasks"],
    "E23": ["test_E23_close_reruns_done_scenarios", "test_D05_full_loop_two_tasks"],
    "O12": ["test_O12_guard_negative_observation"],
}

EXTRA_TESTS = {
    "E01": ["test_F03_withdrawn_overturned_assumption_keeps_history"],
    "E05": ["test_F10_coverage_split_and_texts", "test_F08_open_cites_blocks"],
    "E06": ["test_F04_should_could_in_scope_or_deferred"],
    "E09": ["test_F13_red_test_without_assertion_rejected"],
    "E12": ["test_F12_review_scope_needs_committed_source", "test_E12_uncommitted_ledger_at_submit"],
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
    "E05": ("Source block neither cited nor excluded, or a stale citation",
            "Every current source block is cited by the \"blocks\" of a requirement, a reference, an OPEN item or a "
            "conflict, or lies in an exclusion; and no citation is stale (a cited block that changed, other than "
            "through identical text under the same or a renamed heading).",
            "Cite the block from the requirement, reference, OPEN or conflict it belongs to, or add an exclusion "
            "(heading range or block) with a reason; exclusions are listed on SCOPE.md. For a stale citation, "
            "ordexa next prints the re-point lines in one batch (with an amendment line when a DONE task's basis "
            "holds the requirement); under an exclusion or deleted, the owner decides: retire the requirement, "
            "narrow the exclusion, or re-point by hand.",
            "List uncovered blocks with `ordexa intake blocks --uncovered`. SCOPE.md splits the count: cited by "
            "requirements / references / OPEN items and conflicts, excluded, uncovered. Under DELIVERY this blocks "
            "scope confirmation and planning. See `ordexa help intake` for re-anchoring."),
    "E06": ("Requirement scope not explicit",
            "Every active requirement has a scenario, unless it is SHOULD/COULD with \"deferred\" (a reason); a "
            "deferred requirement has no scenarios.",
            "Add a scenario placeholder ({\"kind\":\"scenario\",\"requirement\":\"R-0001\",\"title\":\"...\","
            "\"layer\":\"unit\"}), or, for a SHOULD/COULD not in this delivery, {\"id\":\"R-0003\","
            "\"deferred\":\"<reason>\"}. A MUST cannot be deferred until the owner changes its priority.",
            "SCOPE.md lists every deferral; confirming the page agrees to them. Un-defer with \"deferred\": null."),
    "E07": ("Executed set differs from inventory", "Run executes exactly the task's scenario tokens.",
            "Add missing tests or tokens, remove skip/xfail, remove duplicate tokens.", ""),
    "E08": ("RED interval contains src changes",
            "From the commit of the last written run (refused runs never count) to HEAD there are no counted src "
            "changes.",
            "If src has simply not been run yet: run green. If src and test-side changes are mixed: park the "
            "test side (git restore + commit), run green, git revert the park commit, run red.",
            "The error lists the exact commands that work now. Files that do not count (tool files, registered "
            "sources) are ignored."),
    "E09": ("RED does not prove the tests can fail",
            "Every required test (new, or changed since the last ok RED) fails on HEAD with an accepted class "
            "(new: ASSERTION or NOT_IMPLEMENTED; changed: ASSERTION only) or is beaten by a qualifying counterexample; "
            "and each scenario test's own body has an assertion. A changed test declared --unproven is not E09 "
            "(it is a test change and goes to review).",
            "Make the test fail on HEAD on its assertion. If the code already satisfies it, give a counterexample: "
            "run red --against <commit>. A changed test that cannot be proven stronger: run red --unproven <token>.",
            "ASSERTION and counterexamples: ordexa help failures, ordexa help rework."),
    "E10": ("GREEN/REFACTOR changed counted files outside write-scope src",
            "From the last ok RED to HEAD only write-scope src and files that do not count changed (classes as "
            "recorded at begin).",
            "Out-of-scope file: restore it (the error lists the commands), or widen the write scope (add, then "
            "plan). Test-side changes go through run red.", ""),
    "E11": ("L1 reproduction failed",
            "submit reruns the task's scenarios in a clean checkout of HEAD and matches the last GREEN/REFACTOR; a "
            "tree mismatch, or a write-scope module imported from outside the checkout, makes the reproduction "
            "invalid.",
            "Src fix: run green, then submit. Missing test-side files (e.g. git-ignored test data): commit them, run "
            "red. A flaky pass on a retry is flagged 复跑先败后过 and needs a review.", ""),
    "E12": ("Working tree not clean where the step requires it",
            "begin, submit and close need a fully clean tree, including the ledger (.ordexa/) and views (plan/); "
            "run red/green/refactor allows those tool-owned folders uncommitted; review scope needs every "
            "registered source committed and unchanged from HEAD.",
            "Commit or discard the changes (for sources, ledger and views: git add <source> .ordexa plan, then "
            "git commit), then retry.",
            "Evidence binds to commits, so the commit must hold what the step relies on."),
    "E13": ("Tool version outside the project's compatible range",
            "Writes require an ordexa version inside the range locked in .ordexa/config.json.",
            "Install a compatible ordexa, or for a project made with an older one: ordexa doctor --migrate.", ""),
    "E14": ("Plan views out of date",
            "Ledger, config or sources changed after the last plan: a view differs from its recomputation.",
            "Run `ordexa plan` (or `ordexa plan --scope` before scope confirmation); a changed source needs "
            "`ordexa intake add` first and a new scope confirmation. While the scope page waits for the owner's "
            "confirmation, building is frozen: `ordexa next` names the step.",
            "Views end with an inputs stamp; `ordexa plan --check` recomputes them. Do not edit plan/ by hand."),
    "E15": ("OPEN or conflict closed without a decision",
            "An OPEN item or conflict marked closed has a decision whose \"closes\" names it.",
            "Add {\"kind\":\"decision\",\"closes\":\"Q-0001\",\"channel\":\"chat\","
            "\"text\":\"...\",\"quote\":\"<owner's words>\"}.",
            "You never set the status yourself: a decision with \"closes\" closes it."),
    "E23": ("Regression at close",
            "Close reruns, in a clean checkout of HEAD, the scenarios of every DONE task plus this task; any failure "
            "refuses the close.",
            "This task's token: run red or run green. Another DONE task's token: widen this task's write scope, fix "
            "it here (a cross-task fix, needs a review). Looks like the environment: ordexa doctor.",
            "The close run records the failing tokens and their tasks; ordexa next names the path."),
    "E16": ("Close below the profile's level or review",
            "DELIVERY: the task is at L1, and a task with any review trigger has a counting approval: by "
            "fresh-session or owner, --commit differing from the L1 commit only in files that do not count, "
            "answering the last non-self rejection, and disposing every mandatory observation.",
            "Before L1: ordexa submit first. At L1_OK: run ordexa next to write the review package, then have a "
            "fresh session review it and record its words with the printed command.",
            "Triggers: high risk, test change, counterexample, mandatory observations, downgrade, flaky, cross-task "
            "fix, non-self rejection, runs off HEAD's history. Self reviews never count."),
    "O12": ("Permission wording without a guard negative scenario",
            "An active requirement whose statement mentions permissions, roles, access control or denial, has at "
            "least one active scenario and no scenario with negative: true. Deferred, withdrawn, unplanned and "
            "already-negative requirements are not reported; one finding per requirement.",
            "Add a negative: true scenario covering the denied/unauthorized path (guard negative).",
            "Conservative hint only: permission/role/authoriz*/forbidden/denied/access control/role and "
            "权限/角色/仅…可/不可/禁止/拒绝/访问控制/越权/仅限/管理员 wording; the tool has no role x action table."),
}
P2 = {  # block rules added in P2b-1 (PLAN v4.19, Appendix E); id: (title, check, fix, help, tests)
    "E17": ("Accepted tests changed without a test revision",
            "At close (and at next's L1_OK step), every DONE test whose identity changed, and every shared test-side "
            "or config file that lost code, since the newest passing close is declared in tests of an amendment "
            "applied since then. A task's own tests and helpers only they use do not count.",
            "Write ordexa.batch.jsonl with only {\"kind\":\"amendment\",\"reason\":\"<why>\",\"tests\":[<the keys>]}, "
            "then ordexa amend propose --from ordexa.batch.jsonl and ordexa amend apply.",
            "The keys are printed by the refusal and by ordexa next; the changes stay review triggers.",
            ["test_E17_a_later_task_weakens_a_shared_fixture"]),
    "E19": ("A DONE task's basis changed outside an amendment",
            "A DONE task (not REOPENED) whose basis, without retired elements, differs from the one recorded for it.",
            "Write ordexa.batch.jsonl with only {\"kind\":\"amendment\",\"reason\":\"<why>\"}, then ordexa amend "
            "propose --from ordexa.batch.jsonl and ordexa amend apply: the task becomes STALE. A source-only change "
            "reads \"R-0004 (source text: old → new)\"; its re-point lines go in the same batch.",
            "Checked by begin and listed by verify. The half 'no full rerun after an amendment' is checked at "
            "delivery: once every task is DONE, verify lists each amendment no full rerun covers, and the delivery "
            "waits for ordexa close <M>; it refuses no command.", ["test_E19_drift_refuses_begin_until_an_amendment"]),
    "E22": ("Milestone rerun not green, or members not DONE",
            "ordexa close <M> needs every member DONE; it reruns every collected test in a clean checkout of HEAD: "
            "a failing test, or a DONE token with no test (E07), is not green. While a task is unfinished, an "
            "untokenized failure is only listed.",
            "Each failure's step: ordexa next (it routes each one by the file it comes from).",
            "The milestone record lives under refs/ordexa/milestones/<M>/; ordexa next names the path (ordexa help "
            "milestone).", ["test_E22_members_not_DONE_then_the_member_step"]),
    "E21": ("Profile or verifier changed without an amendment",
            "The profile and the L2 verifier in .ordexa/config.json are the ones the newest amendment set (profile "
            "default DELIVERY; verifier default: the config as first added in git history; in a shallow or grafted "
            "repository an amendment is required).",
            "Write ordexa.batch.jsonl with only {\"kind\":\"amendment\",\"reason\":\"<why>\","
            "\"profile\":\"DELIVERY\"} or \"verifier\":{\"key\":\"SHA256:…\"} (null removes it), then ordexa amend "
            "propose --from ordexa.batch.jsonl and ordexa amend apply (apply writes the config).",
            "Refused by begin, run, submit and close; add, plan, review and amend still work.",
            ["test_E21_profile_edited_by_hand", "test_E21_verifier_edited_by_hand"]),
    "E18": ("A review or confirmation records verified: true",
            "The tool never writes verified: true. A review or scope confirmation whose verified field is true "
            "blocks next, verify, close and handoff.",
            "Undo the edit that set verified: true with git (git restore the ledger file), then ordexa next; do not "
            "edit the JSON by hand.",
            "Reviews are recorded, not verified (ordexa help verify).",
            ["test_E18_verified_true_blocks"]),
    "E20": ("The export would carry a secret or a symlink leaving the repository",
            "ordexa handoff --export writes outside the project, and no exported file holds a high-confidence "
            "secret (a PEM private key, an AWS, GitHub, Slack, Google or Stripe live key; values with EXAMPLE never "
            "match) or a symlink leaving the repository; the clone from the bundle must match the project.",
            "In HEAD: change the file, commit, rotate a real secret. Only in history: ordexa handoff --export "
            "<folder> --no-history. Inside the project: give a folder outside it.",
            "A PEM header in a test-side file is an observation. The match itself is never printed (ordexa help "
            "delivery).", ["test_E20_a_key_in_HEAD_and_in_history"]),
}
OTHER = {
    "I01": ("input", "Line is not valid JSON", "Write one JSON object per line (no comments, no trailing commas)."),
    "I02": ("input", "Invalid field or value", "Use the fields and values listed in `ordexa help ledger`; "
            "fix every listed line, then run add again."),
    "I03": ("input", "Invalid command line", "Run `ordexa help start` or `ordexa <command> --help`."),
    "P01": ("input", "Path rejected", "Use a path inside the project that is not a symlink."),
    "S01": ("state", "Command not available in this state", "Run `ordexa next` and follow it."),
    "S02": ("state", "Project lock held", "Wait for the other command; if none runs, delete .ordexa/lock."),
    "S03": ("state", "GREEN/REFACTOR tests did not pass", "Fix the code inside the write scope, commit, run "
            "again. If the test itself is wrong: change the test, commit, run red (needs a review)."),
    "D01": ("state", "Runner canary failed or not yet recorded",
            "Run ordexa doctor. If an interpreter with pytest exists, point config python at it (ordexa init "
            "--python <path>); if installing is allowed, create .venv with pytest; otherwise ask the owner. A canary "
            "reported as ::test_canary: the temp folder is the cause; ordexa init --tmp <a folder by the project>."),
    "D02": ("state", "pytest could not run or wrote no report",
            "Check that `<python> -m pytest --version` works; see `ordexa help failures`."),
    "O01": ("observe", "Requirement counts by priority", "Check that the priorities match the source."),
    "O03": ("observe", "Exclusion", "Make sure the reason is true; exclusions are shown to the owner."),
    "O04": ("observe", "Task BLOCKED", "Follow the reason: an open item waits for the owner's answer (or a "
            "confirmed assumption); a stale basis takes the replan line it gives; ordexa next names the step."),
    "O05": ("observe", "Requirement cites a changed block",
            "Point the requirement at the new block IDs (the ending says where it went: re-anchored, moved, deleted "
            "with the closest block, or a renamed heading); after a renumbering, check source_ids."),
    "O06": ("observe", "Task waiting on a blocked dependency", "Unblock the dependency named in the message."),
    "O09": ("observe", "Review trigger from the build history",
            "Listed for the reviewer; mandatory ones (hook, missing-test-function, two-tokens) need --dispose."),
    "O08": ("observe", "Requirement statement is rewritten",
            "The owner sees the statement beside the source text on SCOPE.md; keep the source's words when you can."),
    "O07": ("observe", "Test carries a token that is not in the ledger",
            "Fix the token, or add the scenario; unknown tokens are not run."),
    "O10": ("observe", "Common omission without a disposition",
            "Give each possibly missing question a disposition (covered_by, open or na; ordexa help omissions)."),
    "O11": ("observe", "Priority or risk set by the owner without a decision",
            "Record the owner's words as a scope decision with \"on\" naming the requirement."),
}


FIX_IMPORT = ("A missing module or name: follow the line above. Widen the write scope with the line it gives, or, "
              "for a package to install, the owner decides (S2-U7, ordexa help failures). A counterexample cannot help "
              "while the tests cannot import.")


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
    for code, (title, check, fix, help_text, tests) in P2.items():
        out.append({"id": code, "level": "block", "phase": "P2", "status": "active", "title": title, "check": check,
                    "fix": fix, "help": help_text, "tests": tests})
    for code, (level, title, fix) in OTHER.items():
        out.append({"id": code, "level": level, "phase": "P1", "status": "active", "title": title,
                    "check": title, "fix": fix})
    for rule in [r for r in out if r["id"] in ("E09", "S03")]:
        rule["fix_import"] = FIX_IMPORT
    next(r for r in out if r["id"] == "I02")["fix_general"] = (
        "Fix what the message names, then run the same command again, or take the path listed below.")
    next(r for r in out if r["id"] == "I02")["fix_amend"] = (
        "A DONE task changes only through an amendment: add one {\"kind\":\"amendment\",\"reason\":\"<why>\"} line to "
        "the batch, then run ordexa amend propose --from <the batch> (ordexa help amend).")
    next(r for r in out if r["id"] == "I02")["fix_amend_batch"] = (
        "Fix every listed line, then run ordexa amend propose --from <the batch> again (ordexa help amend).")
    next(r for r in out if r["id"] == "I02")["fix_freeze"] = (
        "A frozen task (an open review obligation, or a hold) keeps its scenarios and write scope until the freeze "
        "lifts; the message says how. Meanwhile edit scenarios in place, add scenarios, or withdraw or defer a "
        "scenario with its requirement. Help: ordexa help rework.")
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
