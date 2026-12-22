"""Container entry of the Linux L2 job (docs/design/P2d-alt.md): run ``job.job`` for one request in the offline
container and write its canonical message JSON; failures become error messages. ``/opt/ordexa`` is read-only;
a single-user sandbox with passwordless sudo is not a cryptographically strong L2."""
import json
import os
import shutil
import subprocess
import sys

from ordexa.project import canonical
from ordexa.verifier import install, job, protocol
from ordexa.verifier.protocol import Invalid


def tools():
    """The container tools: its git and python, and the shadow-name list from ``install.SHADOW``."""
    try:
        done = subprocess.run([sys.executable, "-I", "-c", install.SHADOW], capture_output=True,
                              text=True, timeout=120)
        shadow = json.loads(done.stdout) if done.returncode == 0 else []
    except (OSError, ValueError, subprocess.SubprocessError):
        shadow = []
    return {"git": shutil.which("git") or "/usr/bin/git", "python": sys.executable, "shadow": shadow,
            "user_dir": "-", "user_temp": "-"}


def main(argv):
    if len(argv) != 2:
        print("usage: python -m ordexa.verifier.container_entry <request.json> <message.json>",
              file=sys.stderr)
        return 2
    request_path, message_path = argv
    folder = os.path.dirname(os.path.abspath(request_path))
    request = None
    try:
        job.limits(True)
        with open(request_path, encoding="utf-8") as handle:
            request = protocol.check_request(protocol.loads(handle.read()))
        message = job.job(None, folder, request, tools())
    except Invalid as exc:
        message = {"request": request, "error": str(exc)}
    except Exception as exc:
        message = {"request": request, "error": "the job failed: {}: {}".format(
            type(exc).__name__, exc)[:400]}
    data = canonical(message).encode("utf-8")
    try:
        fd = os.open(message_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
    except OSError as exc:
        print("container_entry: cannot write {}: {}".format(message_path, exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
