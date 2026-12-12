"""Command line: argument parsing, dispatch and uniform error output.

Every error prints code, location and a one-line message, then the fix and
``ordexa help <code>``. Exit codes: 0 ok, 1 findings or errors.
"""
import argparse
import os
import sys
from pathlib import Path

from ordexa import VERSION, coord, doctor, help as helppages, intake, plan, review, verify
from ordexa.errors import OrdexaError
from ordexa.ledger import apply_batch
from ordexa.project import DEFAULT_MODULE, WriteLock, compat_range, require_root, rules, save_config
from ordexa.util import paths

COMMANDS = ("init", "intake", "add", "plan", "review", "next", "verify", "help", "doctor")
SHOW_LIMIT = 30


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
    take = sub.add_parser("intake", help="register sources and list their blocks")
    take_sub = take.add_subparsers(dest="action", parser_class=Parser)
    take_add = take_sub.add_parser("add")
    take_add.add_argument("path")
    take_add.add_argument("--kind", choices=("prd", "spec"), required=True)
    take_add.add_argument("--as", dest="alias")
    take_list = take_sub.add_parser("blocks")
    take_list.add_argument("--uncovered", action="store_true")
    take_list.add_argument("--source")
    add = sub.add_parser("add", help="write a JSONL batch into the ledger")
    add.add_argument("--from", dest="source", required=True)
    plan_cmd = sub.add_parser("plan", help="write SCOPE.md (--scope), task cards, or check views")
    group = plan_cmd.add_mutually_exclusive_group()
    group.add_argument("--scope", action="store_true")
    group.add_argument("--check", action="store_true")
    rev = sub.add_parser("review", help="record a review (P1a: scope)")
    rev.add_argument("target", choices=("scope",))
    rev.add_argument("--verdict", choices=("confirmed", "rejected"), required=True)
    rev.add_argument("--channel", choices=("chat",), required=True)
    rev.add_argument("--quote", required=True)
    sub.add_parser("next", help="print the one next action")
    ver = sub.add_parser("verify", help="blocking rules and observations")
    ver.add_argument("--quick", action="store_true")
    hlp = sub.add_parser("help", help="explain a rule code or a topic")
    hlp.add_argument("name", nargs="?")
    sub.add_parser("doctor", help="check Python, git, version and project lock")
    return parser


def print_findings(findings, out):
    """Group findings by code; each group ends with its fix and help line."""
    groups = {}
    for finding in findings:
        groups.setdefault(finding.code, []).append(finding)
    catalogue = rules()
    for code in sorted(groups):
        items = groups[code]
        for finding in items[:SHOW_LIMIT]:
            out.write("{} {} - {}\n".format(code, finding.location, finding.message))
        if len(items) > SHOW_LIMIT:
            out.write("{} ... and {} more\n".format(code, len(items) - SHOW_LIMIT))
        fix = catalogue.get(code, {}).get("fix", "")
        if fix:
            out.write("  fix: {}\n".format(fix))
        out.write("  help: ordexa help {}\n".format(code))


def cmd_init(args, cwd):
    if paths.find_root(cwd) == Path(os.path.abspath(cwd)):
        print("Already initialized: .ordexa/config.json exists.")
    else:
        config = {"schema": "ordexa/config@1", "profile": "DELIVERY", "ordexa": compat_range(),
                  "modules": [args.module]}
        save_config(cwd, config)
        print("Initialized .ordexa/ (profile DELIVERY, ordexa {}).".format(config["ordexa"]["series"]))
    lines, _ok = doctor.report(cwd)
    print("\n".join(lines))
    return 0


def cmd_intake(args, ctx):
    if args.action == "blocks":
        _used, _excluded, uncovered = verify.coverage(ctx.ledger, ctx.sources)
        wanted = {block["id"] for block, _source in uncovered}
        titles = intake.heading_index(ctx.sources)
        for source in ctx.sources:
            if args.source and source["alias"] != args.source:
                continue
            heading = None
            for block in source["blocks"]:
                here = "{}#{}".format(source["alias"], block["path"])
                if args.uncovered and block["id"] not in wanted:
                    continue
                if here != heading:
                    heading = here
                    print("[{}] {}".format(here, titles.get(here, "")))
                print("{}  {}:{}  {}".format(block["id"], source["path"], block["line"],
                                             intake.preview(block["text"], 100)))
        return 0
    if args.action != "add":
        raise OrdexaError("I03", "intake", "use: ordexa intake add <path> --kind prd|spec, or ordexa intake blocks")
    with WriteLock(ctx.root):
        done = intake.register(ctx.root, Path(os.getcwd()) / args.path, args.kind, args.alias)
    print("Registered {path} as '{alias}': {blocks} blocks ({new} new, {changed} changed), "
          "{under_headings} under headings, {seconds:.3f}s.".format(**done))
    return 0


def cmd_add(args, ctx):
    rel = paths.display(ctx.root, Path(os.getcwd()) / args.source)
    text = paths.read_text(ctx.root, rel)
    merged, created, updated = apply_batch(ctx.ledger, ctx.config, rel, text)
    found = verify.run(merged, ctx.sources, verify.INTEGRITY)
    if found:
        raise OrdexaError(found[0].code, found[0].location, found[0].message, findings=found)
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
    print("Added {}: {}".format(len(created), ", ".join(names) or "-"))
    if updated:
        print("Updated {}: {}".format(len(updated), ", ".join(updated)))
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
    with WriteLock(ctx.root):
        ident = review.record_scope(ctx, args.verdict, args.channel, args.quote)
    print("Recorded {} ({}, channel {}: recorded, not verified).".format(ident, args.verdict, args.channel))
    return 0


def cmd_verify(args, ctx):
    codes = ("E01", "E02", "E03", "E04", "E06", "E15") if args.quick else \
        ("E01", "E02", "E03", "E04", "E05", "E06", "E15")
    found = verify.run(ctx.ledger, ctx.sources, codes)
    if not args.quick:
        found += plan.check(ctx)
    if found:
        print_findings(found, sys.stdout)
    if not args.quick:
        print("Observations (not blocking):")
        print_findings(verify.observations(ctx), sys.stdout)
    print("{} blocking finding(s).".format(len(found)))
    return 1 if found else 0


def dispatch(args, cwd):
    if args.command == "init":
        return cmd_init(args, cwd)
    if args.command == "help":
        print(helppages.show(args.name))
        return 0
    if args.command == "doctor":
        lines, ok = doctor.report(cwd)
        print("\n".join(lines))
        return 0 if ok else 1
    if args.command == "next" and paths.find_root(cwd) is None:
        print("State: NOT_INITIALIZED\nDo:    Create the project ledger.\nWrite: nothing\n"
              "Then:  ordexa init\nHelp:  ordexa help start")
        return 0
    ctx = coord.Context(require_root(cwd))
    if args.command == "next":
        print("\n".join(coord.next_action(ctx)))
        return 0
    handler = {"intake": cmd_intake, "add": cmd_add, "plan": cmd_plan, "review": cmd_review, "verify": cmd_verify}
    code = handler[args.command](args, ctx)
    if args.command in ("intake", "add", "plan", "review") and code == 0 and getattr(args, "action", "") != "blocks":
        print("Run `ordexa next` for the next step.")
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
        print_findings(error.findings, sys.stdout)
        return 1
