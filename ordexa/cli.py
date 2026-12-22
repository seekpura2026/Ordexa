"""Command line: argument parsing, dispatch and uniform error output.

Every error prints code, location and a one-line message, then the fix and
``ordexa help <code>``. Exit codes: 0 ok, 1 findings or errors.
"""
import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from ordexa import VERSION, build, coord, doctor, evidence, help as helppages, intake, plan, review, runner, verify
from ordexa.errors import OrdexaError
from ordexa.classes import DEFAULT_CLASSES
from ordexa.ledger import apply_batch, as_list, one_line
from ordexa.project import (DEFAULT_MODULE, WriteLock, compat_range, compatible, load_config, require_root, rules,
                            save_config)
from ordexa.util import paths

COMMANDS = ("init", "intake", "add", "plan", "review", "next", "verify", "help", "doctor",
            "begin", "run", "submit", "close", "amend", "handoff")
SHOW_LIMIT = 30
BATCH_LIMIT = 50
LIST_KINDS = ("requirement", "scenario", "task", "open", "reference", "external", "assumption", "decision",
              "conflict", "exclusion", "omission", "amendment")


class Parser(argparse.ArgumentParser):
    """argparse that reports usage errors as I03 instead of exiting."""

    def error(self, message):
        raise OrdexaError("I03", "command line", message)


def build_parser():
    """All P1a commands."""
    parser = Parser(prog="ordexa", description="Ordexa {}: PRD -> construction package.".format(VERSION))
    sub = parser.add_subparsers(dest="command", parser_class=Parser)
    init = sub.add_parser("init", help="create .ordexa/ in the current directory")
    init.add_argument("--module", default=DEFAULT_MODULE)
    init.add_argument("--classes", help="a JSON file with file-class patterns (config, test, test-support)")
    init.add_argument("--lang", choices=("zh", "en"), default="zh")
    init.add_argument("--python", help="the project's interpreter with pytest (default python3); "
                                       "on an existing project, sets config python")
    init.add_argument("--tmp", help="folder for Ordexa's temp files (default: the system temp folder); "
                                    "relative paths are taken from the project root")
    init.add_argument("--verifier", help="L2 verifier folder (default $ORDEXA_VERIFIER_DIR if it has verifier.pub)")
    init.add_argument("--runner", choices=("pytest", "junit"), help="test adapter (default pytest)")
    init.add_argument("--junit-config", help="a JSON file with the junit config object (runner junit)")
    take = sub.add_parser("intake", help="register sources and list their blocks")
    take_sub = take.add_subparsers(dest="action", parser_class=Parser)
    take_add = take_sub.add_parser("add")
    take_add.add_argument("path")
    take_add.add_argument("--kind", choices=("prd", "spec"), required=True)
    take_add.add_argument("--as", dest="alias")
    take_list = take_sub.add_parser("blocks")
    take_list.add_argument("--uncovered", action="store_true")
    take_list.add_argument("--source")
    add = sub.add_parser("add", help="write a JSONL batch into the ledger, or list entries")
    add_group = add.add_mutually_exclusive_group(required=True)
    add_group.add_argument("--from", dest="source")
    add_group.add_argument("--list", choices=LIST_KINDS)
    plan_cmd = sub.add_parser("plan", help="write SCOPE.md (--scope), task cards, or check views")
    group = plan_cmd.add_mutually_exclusive_group()
    group.add_argument("--scope", action="store_true")
    group.add_argument("--check", action="store_true")
    rev = sub.add_parser("review", help="record a scope confirmation or a task review")
    rev.add_argument("target", choices=("scope", "task", "milestone"))
    rev.add_argument("task", nargs="?")
    rev.add_argument("--verdict", choices=("confirmed", "rejected", "approve", "reject"), required=True)
    rev.add_argument("--channel", choices=("chat", "document"), required=True)
    rev.add_argument("--by", choices=("self", "fresh-session", "owner"))
    rev.add_argument("--quote")
    rev.add_argument("--quote-file", help="the exact words from a UTF-8 file under .ordexa/local/")
    rev.add_argument("--commit", help="task reviews: the commit the reviewer looked at")
    rev.add_argument("--answers", help="task reviews: the rejection (RV-…) this review answers")
    rev.add_argument("--dispose", action="append", default=[], help="task reviews: <observation>=<disposition>")
    hand = sub.add_parser("handoff", help="write HANDOFF.md and plan/DELIVERY.md, or --export the project")
    hand.add_argument("--export", metavar="FOLDER", help="a git bundle and a zip of HEAD, in a folder outside")
    hand.add_argument("--no-history", action="store_true", help="--export: only HEAD's files, no history")
    for name in ("begin", "submit", "close"):
        sub.add_parser(name, help="{} a task".format(name)).add_argument("task")
    run = sub.add_parser("run", help="run the active task's tests")
    run.add_argument("phase", choices=("red", "green", "refactor"))
    run.add_argument("--against", action="append", default=[], help="run red: a counterexample commit")
    run.add_argument("--unproven", action="append", default=[], help="run red: a changed test not proven stronger")
    sub.add_parser("next", help="print the one next action")
    ver = sub.add_parser("verify", help="blocking rules and observations")
    ver.add_argument("--quick", action="store_true")
    ver.add_argument("--all", action="store_true", help="print every finding")
    ver.add_argument("--audit", action="store_true", help="request or print the verifier's signed audit for HEAD")
    ver.add_argument("--audit-timeout", type=float, default=600.0, metavar="SECONDS",
                     help="--audit: wait at most this many seconds (default 600)")
    hlp = sub.add_parser("help", help="explain a rule code or a topic")
    hlp.add_argument("name", nargs="?")
    sub.add_parser("doctor", help="check Python, git, version and project lock").add_argument(
        "--migrate", action="store_true", help="move a project made with an older ordexa to this version")
    amend = sub.add_parser("amend", help="change finished work: propose an amendment batch, then apply it")
    amend.add_argument("action", choices=("propose", "apply"))
    amend.add_argument("--from", dest="source")
    return parser


def _line_key(finding):
    """Sort key for batch errors: file, then line number."""
    path, _sep, line = finding.location.rpartition(":")
    return (path, int(line)) if line.isdigit() else (finding.location, 0)


def _fix_lines(code, out, found=(), by_line=False, key=None):
    imports = found and all("MISSING_DEPENDENCY" in f.message or "outside the write scope" in f.message for f in found)
    freeze = found and all("keeps its scenarios" in f.message for f in found)
    general = code == "I02" and not by_line  # not a batch line: no "run add again" (P2a-1b)
    amend = found and all(any(m in f.message for m in AMEND_MARKS) for f in found)  # the add redirect (P2b-1 §3.2)
    fix = rules().get(code, {}).get(key if key and code == "I02" else "fix_import" if imports else "fix_freeze" if
                                    freeze else "fix_amend" if amend and code == "I02" else "fix_general" if general
                                    else "fix", "")
    if fix:
        out.write("  fix: {}\n".format(fix))
    out.write("  help: ordexa help {}\n".format(code))


AMEND_MARKS = ("changes only through an amendment", "this batch also changes the basis",
               "amendments are written only by", "reopen it first with an amendment")


def print_findings(findings, out, limit=SHOW_LIMIT, by_line=False, key=None):
    """Print findings with code, location and message, then each code's fix and help line.

    Default: grouped by code, at most ``limit`` per code. ``by_line``: one list sorted by
    location (batch errors), at most ``limit`` in total, then fix and help per code.
    """
    groups = {None: sorted(findings, key=_line_key)} if by_line else {}
    for finding in [] if by_line else findings:
        groups.setdefault(finding.code, []).append(finding)
    for code in sorted(groups, key=str):
        for finding in groups[code][:limit]:
            out.write("{} {} - {}\n".format(finding.code, finding.location, " ".join(finding.message.splitlines())))
        if len(groups[code]) > limit:
            out.write("{}... and {} more{}\n".format(code + " " if code else "", len(groups[code]) - limit,
                                                    " (ordexa verify --all)" if code else " error(s)"))
        for each in sorted({f.code for f in groups[code]}):
            _fix_lines(each, out, [f for f in groups[code] if f.code == each], by_line, key)


def load_classes(cwd, path):
    """File-class patterns from a JSON file: {"config": [...], "test": [...], "test-support": [...]}."""
    try:
        data = json.loads(paths.read_text(cwd, paths.display(cwd, Path(os.getcwd()) / path)))
    except ValueError as exc:
        raise OrdexaError("I01", path, "classes file is not valid JSON: {}".format(exc))
    if not isinstance(data, dict) or not all(k in DEFAULT_CLASSES and isinstance(v, list) for k, v in data.items()):
        raise OrdexaError("I02", path, "classes must map config/test/test-support to lists of patterns")
    return dict(DEFAULT_CLASSES, **data)


def _junit_command_ok(value):
    return isinstance(value, dict) and isinstance(value.get("command"), list) and bool(value["command"]) and all(
        isinstance(x, str) and x.strip() for x in value["command"])


def load_junit_config(cwd, path, require_command=False):
    """The junit object from a JSON file in the project, validated (I02 on schema errors, I03 without a command)."""
    rel = paths.display(cwd, Path(os.getcwd()) / path)
    if not paths.contained(cwd, rel).is_file():
        raise OrdexaError("I03", rel, "no such junit config file; write the junit object as JSON first")
    try:
        data = json.loads(paths.read_text(cwd, rel))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise OrdexaError("I02", rel, "junit config file is not valid JSON: {}".format(exc))
    if require_command and not _junit_command_ok(data):
        raise OrdexaError("I03", "--runner", "runner junit needs a junit config with a non-empty command list: "
                          "ordexa init --runner junit --junit-config <file>", hint=["ordexa doctor"])
    runner.validate_junit(data)
    return data


def cmd_init(args, cwd):
    existing = paths.find_root(cwd) == Path(os.path.abspath(cwd))
    if existing:
        print("Already initialized: .ordexa/config.json exists.")
        config = load_config(cwd)
    else:
        config = {"schema": "ordexa/config@1", "profile": "DELIVERY", "ordexa": compat_range(),
                  "modules": [args.module], "lang": args.lang, "python": "python3", "classes": DEFAULT_CLASSES}
    for key, value in (("python", args.python), ("tmp", args.tmp), ("runner", args.runner),
                       ("classes", args.classes and load_classes(cwd, args.classes))):
        if value:
            config[key] = value
            if existing:
                print("Set config classes (tasks begun from now on use them; commit .ordexa/config.json, then plan)."
                      if key == "classes" else "Set config {} to {} (commit .ordexa/config.json).".format(key, value))
    if args.junit_config:
        require = args.runner == "junit" or (args.runner is None and config.get("runner") == "junit")
        config["junit"] = load_junit_config(cwd, args.junit_config, require)
        if existing:
            print("Set config junit (commit .ordexa/config.json).")
    if config.get("runner") == "junit" and (args.runner == "junit" or args.junit_config):
        if not _junit_command_ok(config.get("junit")):
            raise OrdexaError("I03", "--runner", "runner junit needs a junit config with a non-empty command list: "
                              "ordexa init --runner junit --junit-config <file>", hint=["ordexa doctor"])
        runner.junit_config(config)
    verifier_dir = getattr(args, "verifier", None)
    env_dir = os.environ.get("ORDEXA_VERIFIER_DIR")
    if not verifier_dir and env_dir and os.path.isfile(os.path.join(env_dir, "verifier.pub")):
        verifier_dir = env_dir
    verifier_value = None
    if verifier_dir:
        from ordexa.verifier import builder
        try:
            verifier_value = builder.value_from_dir(verifier_dir)
        except ValueError as exc:
            raise OrdexaError("I03", "--verifier", str(exc))
        config["verifier"] = verifier_value
    save_config(cwd, config)
    if verifier_value:
        print("Set config verifier to {} ({}).".format(verifier_value["key"], verifier_value["dir"]))
    if not existing:
        print("Initialized .ordexa/ (profile DELIVERY, ordexa {}).".format(config["ordexa"]["series"]))
    ignore = paths.contained(cwd, ".gitignore")
    text = paths.read_text(cwd, ".gitignore") if ignore.is_file() else ""
    wanted = [coord.BATCH, ".venv/", ".ordexa/local/"]
    tmp = config.get("tmp")
    if tmp and not os.path.isabs(tmp) and not tmp.replace("\\", "/").startswith("../"):
        wanted.append(tmp.replace("\\", "/").rstrip("/") + "/")
    missing = [line for line in wanted if line not in text.splitlines()]
    if missing:
        paths.write_text(cwd, ".gitignore", text + ("" if not text or text.endswith("\n") else "\n")
                         + "".join(line + "\n" for line in missing))
    if evidence.text(cwd, ["rev-parse", "--git-dir"]) and evidence.remotes(cwd):
        evidence.add_refspecs(cwd)
        print("Added fetch/push refspecs for refs/ordexa/* to: " + ", ".join(evidence.remotes(cwd)))
    lines, _ok = doctor.report(cwd, canary=False)
    print("\n".join(lines))
    return 0


def cmd_intake(args, ctx):
    if args.action == "blocks":
        uncovered = verify.coverage(ctx.ledger, ctx.sources)[2]
        wanted = {block["id"] for block, _source in uncovered}
        headings = intake.heading_index(ctx.sources)
        for source in ctx.sources:
            if args.source and source["alias"] != args.source:
                continue
            heading = None
            for block in source["blocks"]:
                here = intake.heading_key(source, block)
                if args.uncovered and block["id"] not in wanted:
                    continue
                if here != heading:
                    heading = here
                    head = headings.get(here, {})
                    print("[{}] {} (line {})".format(here, head.get("title", ""), head.get("line", 1)))
                print("{}  {}:{}  {}".format(block["id"], source["path"], block["line"],
                                             intake.preview(block["text"], 100)))
        return 0
    if args.action != "add":
        raise OrdexaError("I03", "intake", "use: ordexa intake add <path> --kind prd|spec, or ordexa intake blocks")
    with WriteLock(ctx.root):
        done = intake.register(ctx.root, Path(os.getcwd()) / args.path, args.kind, args.alias)
    print("Registered {path} as '{alias}': {blocks} blocks ({new} new, {changed} changed{how}), "
          "{under_headings} under headings, {seconds:.3f}s.".format(how=": {anchored} anchored, {moved} moved, {lost} "
                                                                    "without anchor".format(**done) if done["changed"]
                                                                    else "", **done))
    for line in done["renamed"]:
        print("Heading renamed: " + line)
    print("Commit {} with the next ledger commit: review scope needs every registered source committed.".format(
        done["path"]))
    return 0


def summarize(entry):
    """One-line summary of a ledger entry for ``add --list``."""
    kind = entry.get("type") or entry["_entity"]
    parts = [entry["id"]]
    if kind == "requirement":
        parts += [entry.get("priority", ""), ",".join(entry.get("source_ids", [])) or "-", entry.get("statement", "")]
    elif kind == "scenario":
        parts += [entry.get("requirement", ""), entry.get("layer", ""), entry.get("title", "")]
    elif kind == "task":
        parts += [",".join(entry.get("scenarios", [])) or "-", entry.get("outcome", "")]
    elif kind == "omission":
        parts += [entry.get("check", "")] + [w + " " + ",".join(as_list(entry.get(w))) for w in ("covered_by", "open")
                                               if entry.get(w)] + (["na " + entry["na"]] if entry.get("na") else [])
    elif kind in ("open", "reference", "conflict"):
        parts += [",".join(entry.get("on", [])) or "-", entry.get("status", ""), entry.get("text", "")]
    else:
        parts += [entry.get("status", "") or entry.get("heading", "") or entry.get("block", ""),
                  entry.get("text", "") or entry.get("reason", "")]
    return intake.preview("  ".join(p for p in parts if p), 150)


def cmd_add(args, ctx):
    if args.list:
        for entry in ctx.ledger.of(args.list):
            print(summarize(entry))
        return 0
    rel = paths.display(ctx.root, Path(os.getcwd()) / args.source)
    if not paths.contained(ctx.root, rel).is_file():
        raise OrdexaError("I03", rel, "no such batch file; write it first (one JSON object per line), then run "
                          "ordexa add --from {} again".format(rel))
    try:
        text = paths.read_text(ctx.root, rel)
    except UnicodeDecodeError:
        raise OrdexaError("I03", rel, "the batch file is not UTF-8 text; save it as UTF-8, then run add again")
    done = build.done_tasks(ctx)
    merged, created, updated, errors, failed = apply_batch(ctx.ledger, ctx.config, rel, text, done,
                                                               build.begun_risks(ctx), build.obligations(ctx))
    merged.done = done
    integrity = verify.run(merged, ctx.sources, verify.INTEGRITY)
    found = errors + [f for f in integrity if not any(ident in f.message for ident in failed)]
    found += [] if errors else build.progress_checks(ctx, merged)
    if found:
        error = OrdexaError(found[0].code, found[0].location, found[0].message, findings=found)
        error.by_line = True
        raise error
    with WriteLock(ctx.root):
        modules = list(ctx.config.get("modules", []))
        for entry in merged.entries:
            if entry["_module"] not in modules:
                modules.append(entry["_module"])
        if modules != ctx.config.get("modules"):
            ctx.config["modules"] = modules
            save_config(ctx.root, ctx.config)
        merged.save(ctx.root)
    names = ["{}{}".format(ident, " (@{})".format(alias) if alias else "") for ident, alias in created]
    if created or not updated:
        print("Added {}: {}".format(len(created), ", ".join(names) or "-"))
    if updated:
        print("Updated {}: {}".format(len(updated), ", ".join(updated)))
    for line in coord.overturn_hint(merged, created, done):
        print(line)
    from ordexa.classes import TEST_SIDE, Classifier
    side = [(t["id"], p) for t in merged.of("task") for p in t.get("write_scope", [])
            if Classifier(ctx).of(p.rstrip("/") + ("/x.py" if p.endswith("/") else "")) in TEST_SIDE]
    for ident, path in side:
        print("WARNING {} write_scope lists {}: test-side files change only through run red".format(ident, path))
    return 0


def cmd_plan(args, ctx):
    if args.check:
        found = plan.check(ctx)
        if not paths.contained(ctx.root, plan.SCOPE).is_file():
            raise OrdexaError("S01", plan.SCOPE, "nothing is planned yet")
        if found:
            print_findings(found, sys.stdout)
            return 1
        print("Plan views are current.")
        return 0
    with WriteLock(ctx.root):
        if args.scope:
            print("Wrote " + plan.write_scope(ctx))
        else:
            print("Wrote " + ", ".join(plan.write_plan(ctx)))
    return 0


def cmd_review(args, ctx):
    scope_verdicts = ("confirmed", "rejected")
    if (args.target == "scope") != (args.verdict in scope_verdicts):
        raise OrdexaError("I03", "--verdict", "scope takes confirmed|rejected; task takes approve|reject")
    if args.target == "milestone" and (args.commit or args.dispose):
        raise OrdexaError("I03", "--commit" if args.commit else "--dispose", "a milestone review binds the rerun in "
                          "its package: drop --commit and --dispose (ordexa help milestone)")
    if args.target == "milestone" and (not args.task or not args.by):
        raise OrdexaError("I03", "review milestone", "use: ordexa review milestone <M> --verdict approve|reject "
                                                     "--channel chat|document --by self|fresh-session|owner "
                                                     "--quote \"...\" [--answers RV-…]")
    if args.target == "task" and (not args.task or not args.by or not args.commit):
        raise OrdexaError("I03", "review task", "use: ordexa review task <T> --verdict approve|reject "
                                                "--channel chat|document --by self|fresh-session|owner --commit <sha> "
                                                "--quote \"...\" [--answers RV-…] [--dispose <key>=<text>]")
    if (args.quote is None) == (args.quote_file is None):
        raise OrdexaError("I03", "--quote", "give the exact words with --quote or --quote-file (one of them)")
    quote = args.quote
    if args.quote_file is not None:
        command = ["ordexa", "review", args.target] + [args.task] * bool(args.task) + [
            "--verdict", args.verdict, "--channel", args.channel] + [x for k in ("by", "commit", "answers") for x in (
                "--" + k, getattr(args, k)) if getattr(args, k)] + [x for d in args.dispose for x in ("--dispose", d)]
        quote = review.quote_file(ctx.root, args.quote_file, shlex.join(command + [
            "--quote-file", ".ordexa/local/quote.txt"]))
    with WriteLock(ctx.root):
        if args.target == "scope":
            ident = review.record_scope(ctx, args.verdict, args.channel, quote)
        elif args.target == "milestone":
            ident = review.record_milestone(ctx, args.task, args.verdict, args.channel, args.by, quote, args.answers,
                                            args.quote_file)
        else:
            ident = review.record_task(ctx, args.task, args.verdict, args.channel, args.by, quote, args.commit,
                                       args.answers, args.dispose, args.quote_file)
    print("Recorded {} ({}, channel {}: recorded, not verified).".format(ident, args.verdict, args.channel))
    return 0


def print_results(record):
    """Per-token results of a run record."""
    for token, result in sorted(record.get("results", {}).items()):
        detail = " {}".format(result["class"]) if result.get("class") else ""
        print("  {} {} {}/{} passed{}".format(token, result["outcome"], result["passed"], result["runs"], detail))
    for key in sorted(record.get("observations") or {}):
        print("O09 (mandatory observation) {}: this will need a review (ordexa help O09)".format(key))


def cmd_build(args, ctx):
    with WriteLock(ctx.root):
        if args.command == "begin":
            record = build.begin(ctx, args.task)
            print("{} began again at RED_OK (reopened); base commit {}.".format(args.task, record["commit"][:12])
                  if "reopen" in record else "{} is ACTIVE; base commit {}.".format(args.task, record["commit"][:12]))
        elif args.command == "run":
            task, record = build.run(ctx, args.phase, args.against, args.unproven)
            print_results(record)
            if record["unknown_tokens"]:
                print("O07 (observation) tokens not in the ledger, not run: " + ", ".join(record["unknown_tokens"]))
            print("{} {}_OK at {} (commit {}).".format(task["id"], args.phase.upper(), build.LEVEL["L0"],
                                                       record["commit"][:12]))
        elif args.command == "submit":
            record = build.submit(ctx, args.task)
            if record.get("already"):
                print("{} is already L1_OK (commit {}); nothing to run.".format(args.task, record["commit"][:12]))
                return 0
            print_results(record)
            print("{} L1_OK: clean checkout reproduced the results, {}.".format(args.task, build.LEVEL["L1"]))
        else:
            record = build.close(ctx, args.task)
            if record.get("phase") != "milestone":
                print_results(record)
            if record.get("already"):
                print(record["already"])
            elif record.get("phase") == "milestone":  # P2c-1 §1.4 step 7
                print("{} rerun green at {}: {} test(s) ran, {}.".format(args.task, record["commit"][:12], len(
                    record["results"]), build.LEVEL["L1"]))
                for key, why in sorted(record["listed"].items()):
                    print("  listed: {} ({})".format(key, why))
                for line in (["E17 keys (accepted tests changed outside a task): " + ", ".join(record["e17"])] *
                             bool(record["e17"]) + ["new result-changing code: " + ", ".join(record["new_code"])] *
                             bool(record["new_code"]) + ["{} is not covered: it reopened {}, not DONE".format(
                                 a["id"], ", ".join(a.get("reopen") or []) or "-") for a in ctx.ledger.of(
                                     "amendment") if a["id"] in record["amendments"] and not set(a.get(
                                         "reopen") or []) <= set(record["done"])]):
                    print("  " + line)
                print("Next: ordexa review milestone {} (ordexa next writes its package).".format(args.task))
            else:
                print("{} DONE@{}; regression of all DONE scenarios passed.".format(args.task, build.LEVEL[record.get(
                    "level") or "L1"]))  # DEMO closes at L0 (P2c-2b item 1)
            if record.get("l2_request"):
                from ordexa.verifier import builder
                print(builder.request_line(record["l2_request"]))
    return 0


def cmd_amend(args, ctx):
    """``amend propose --from <batch>`` and ``amend apply`` (P2b-1)."""
    from ordexa import amend
    if args.action == "propose" and not args.source:
        raise OrdexaError("I03", "amend propose", "use: ordexa amend propose --from ordexa.batch.jsonl")
    with WriteLock(ctx.root):
        if args.action == "propose":
            ident, lines = amend.propose(ctx, Path(os.getcwd()) / args.source)
            print("Proposed {} (not written yet; ordexa amend apply writes it):".format(ident))
        else:
            ident, lines = amend.apply(ctx)
            print("Applied {}:".format(ident))
    print("\n".join("  " + one_line(line) for line in lines))
    return 0


def cmd_handoff(args, ctx):
    """``handoff``: write both delivery documents in any state (P2c-2 §2.4); ``--export`` (§2.5)."""
    from ordexa import deliver, export, history
    verified = verify.run(ctx.ledger, ctx.sources, ("E18",))
    if verified:
        print_findings(verified, sys.stdout)
        return 1
    if args.no_history and not args.export:
        raise OrdexaError("I03", "--no-history", "--no-history goes with --export <folder>",
                          hint=["ordexa handoff --export <folder> --no-history"])
    if args.export:
        return export.run(ctx, args.export, args.no_history)
    if not evidence.is_repo(ctx.root):
        print("Status: no git repository yet: commit the project first (ordexa help start).")
        return 0
    hists = history.all_histories(ctx)
    from ordexa.verifier import builder
    request = builder.maybe_request_suite(ctx, hists)
    if request and request.get("requested"):
        print(builder.request_line(request))
    print("Wrote " + ", ".join(deliver.write(ctx, hists)) + ".")
    print("\n".join(["Status: " + deliver.status(ctx, hists)] + deliver.unpushed(ctx.root)))
    return 0


def cmd_verify(args, ctx):
    if args.audit:
        from ordexa.verifier import builder
        if not args.audit_timeout >= 0:
            raise OrdexaError("I03", "--audit-timeout", "--audit-timeout must be a non-negative number of seconds")
        result = builder.audit(ctx, timeout=args.audit_timeout)
        print("\n".join(result["lines"]))
        return 0 if result.get("ok") else 1
    from ordexa import deliver
    codes = ("E01", "E02", "E03", "E04", "E06", "E15", "E18") if args.quick else \
        verify.gating(ctx.config, ("E01", "E02", "E03", "E04", "E05", "E06", "E15", "E18"))
    ctx.ledger.done = build.done_tasks(ctx)
    found = verify.run(ctx.ledger, ctx.sources, codes)
    if not args.quick:
        found += plan.check(ctx)
        from ordexa import milestone
        from ordexa.errors import Finding
        hists = build.all_histories(ctx)
        found += [Finding("E19", t, "{} is DONE but its basis changed outside an amendment ({}): {}".format(
            t, ", ".join(keys), build.amend_line())) for t, keys in sorted(build.drifted(
                ctx, hists).items())] + build.config_drift(ctx)
        if hists and all(h.state == "DONE" for h in hists.values()):  # E19(b) at delivery (P2c-1 §1.5, D3)
            found += [Finding("E19", a["id"], "{} is not covered by a full rerun: ordexa close <milestone> reruns "
                              "every collected test".format(a["id"])) for a in milestone.uncovered(ctx)]
    limit = 10 ** 9 if args.all else SHOW_LIMIT
    if found:
        print_findings(found, sys.stdout, limit)
    if not args.quick:
        print("Observations (not blocking):")
        print_findings(verify.observations(ctx) + ([f for f in verify.run(ctx.ledger, ctx.sources, ("E05",))] if (
            ctx.config.get("profile") == "DEMO") else []), sys.stdout, limit)  # E05 observed under DEMO (P2c-2b 11)
        print("Tasks: {}.".format(coord.summary(ctx.ledger, ctx.ledger.done or ())))
        if evidence.is_repo(ctx.root):
            print("Delivery: " + milestone.delivery(ctx, hists))
            from ordexa.verifier import builder
            for line in builder.verify_lines(ctx, hists):
                print(line)
            for note in deliver.false_claims(ctx, hists):
                print("Observation: " + note)  # P2c-2b item 6
    print("{} blocking finding(s).".format(len(found)))
    return 1 if found else 0


def dispatch(args, cwd):
    if args.command == "init":
        return cmd_init(args, cwd)
    if args.command == "help":
        print(helppages.show(args.name))
        return 0
    if args.command == "doctor" and args.migrate:
        print("\n".join(doctor.migrate(require_root(cwd))))
        return 0
    if args.command == "doctor":
        lines, ok = doctor.report(cwd, canary=True)
        print("\n".join(lines))
        return 0 if ok else 1
    if args.command == "next" and paths.find_root(cwd) is None:
        print("State: NOT_INITIALIZED\nDo:    Create the project ledger.\nWrite: nothing\n"
              "Then:  ordexa init\nHelp:  ordexa help start")
        return 0
    ctx = coord.Context(require_root(cwd))
    if args.command == "next":
        lines = coord.next_action(ctx)
        if paths.find_root(ctx.root) and not build.canary_ok(ctx):
            lines.insert(0, "WARNING D01: no passing runner canary recorded for {} on this machine; run ordexa "
                            "doctor (planning works, begin needs it)".format(runner.label(ctx.root, ctx.config)))
        print("\n".join(lines))
        return 0
    writes = args.command in ("review", "begin", "run", "submit", "close", "amend", "handoff") or \
        (args.command == "add" and args.source) or (args.command == "plan" and not args.check) or (
            args.command == "intake" and args.action == "add")
    if writes and not compatible(ctx.config):
        lock = ctx.config.get("ordexa") if isinstance(ctx.config.get("ordexa"), dict) else {}
        raise OrdexaError("E13", ".ordexa/config.json", "ordexa {} is outside the project's range {} >= {}".format(
            VERSION, lock.get("series"), lock.get("min")), hint=["ordexa next"])
    handler = {"intake": cmd_intake, "add": cmd_add, "plan": cmd_plan, "review": cmd_review, "verify": cmd_verify,
               "begin": cmd_build, "run": cmd_build, "submit": cmd_build, "close": cmd_build, "amend": cmd_amend,
               "handoff": cmd_handoff}
    code = handler[args.command](args, ctx)
    quiet = getattr(args, "action", "") == "blocks" or getattr(args, "list", None) or getattr(args, "check", False)
    if args.command in ("intake", "add", "plan", "review", "begin", "run", "submit", "close", "amend",
                        "handoff") and code == 0 \
            and not quiet:
        after = coord.Context(ctx.root)
        after.read_only = True  # the step only: the review package is written by ``next`` itself
        print("\n".join(coord.next_action(after)))
    return code


def main(argv):
    """CLI entry point; returns the exit code."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        args = build_parser().parse_args(argv)
        if not args.command:
            print("Usage: ordexa <{}>. Start with: ordexa next".format("|".join(COMMANDS)))
            return 0
        return dispatch(args, os.getcwd())
    except OrdexaError as error:
        by_line = getattr(error, "by_line", False)
        print_findings(error.findings, sys.stdout, BATCH_LIMIT if by_line else SHOW_LIMIT, by_line,
                       getattr(error, "fix_key", None))
        if getattr(error, "hint", None):
            print("Path that works now:")
            print("\n".join("  $ " + step for step in error.hint))
        return 1
