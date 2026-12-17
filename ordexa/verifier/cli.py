"""``ordexa-verifier``: install, uninstall, supervise, job, sign, request. ``--base`` moves every place under a
folder for the single-user harness; the installed verifier never gets it."""
import argparse
import sys

from ordexa.verifier import protocol
from ordexa.verifier.places import Places


def main(argv):
    parser = argparse.ArgumentParser(prog="ordexa-verifier", description="Ordexa's local L2 verifier")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("install", "uninstall"):
        one = sub.add_parser(name)
        one.add_argument("--dry-run", action="store_true")
        if name == "install":
            one.add_argument("--commit", required=True)
            one.add_argument("--source", required=True)
    for name in ("supervise", "job", "sign"):
        one = sub.add_parser(name)
        one.add_argument("--base", help=argparse.SUPPRESS)
        if name == "supervise":
            one.add_argument("--once", action="store_true", help="drain the queue, then exit")
        if name == "job":
            one.add_argument("folder")
            one.add_argument("--fd", type=int, required=True)
    one = sub.add_parser("request", help="bundle a commit and queue a request")
    one.add_argument("repo")
    one.add_argument("kind", choices=protocol.KINDS)
    one.add_argument("name")
    one.add_argument("commit")
    args = parser.parse_args(argv)
    if args.command in ("install", "uninstall"):
        from ordexa.verifier import install
        try:
            return install.install(args.source, args.commit, args.dry_run) if args.command == "install" else \
                install.uninstall(args.dry_run)
        except install.Refused as exc:
            print("{}: refused: {}".format(args.command, exc), file=sys.stderr)
            return 1
    if args.command == "request":
        try:
            made = protocol.request(args.repo, args.kind, args.name, args.commit)
        except (protocol.Invalid, OSError) as exc:
            print("request: {}".format(exc), file=sys.stderr)
            return 1
        print(made["id"])
        return 0
    places = Places(args.base)
    if args.command == "job":
        from ordexa.verifier import job
        return job.main(places, args.folder, args.fd, harness=bool(args.base))
    if args.command == "sign":
        from ordexa.verifier import sign
        return sign.main(places)
    from ordexa.verifier.supervise import Harness, Supervisor
    supervisor = Supervisor(places)
    if args.base:
        supervisor.host = Harness(supervisor.tools)
    supervisor.drain() if args.once else supervisor.loop()
    return 0
