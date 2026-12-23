"""Linux container L2 verifier (docs/design/P2d-alt.md): install a base folder, serve the queue by re-running
bundles in offline Docker containers, audit on the host, sign with ssh-keygen. A single-user sandbox whose
account has passwordless sudo is not a cryptographically strong L2: the builder can become root there."""
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from ordexa.project import canonical
from ordexa.verifier import heartbeat
from ordexa.verifier import install as macinstall
from ordexa.verifier import job as jobs
from ordexa.verifier import protocol, sign as signer
from ordexa.verifier.protocol import CAPS, ID, Invalid

DEFAULT_BASE = "/var/lib/ordexa-verifier"
TIMEOUT = {"task": 15 * 60, "suite": 60 * 60, "audit": 15 * 60}
DNS = "1.1.1.1 8.8.8.8"
BASE_PACKAGES = "pytest==8.4.2 tomli==2.5.0 iniconfig==2.1.0 pluggy==1.6.0 packaging==26.3 pygments==2.21.0"
BASE_APT = "git ca-certificates chromium fonts-liberation nodejs npm"
PACKAGE_CAP = 8 * 2 ** 20
REQ_LINE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9._,-]+\])?"
    r"((==|>=|<=|~=|!=|>|<)[A-Za-z0-9.*+-]+(,(==|>=|<=|~=|!=|>|<)[A-Za-z0-9.*+-]+)*)?"
    r"( --hash=sha256:[0-9a-f]{64})*$")
IMAGE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]*$")


class Refused(Exception):
    """An install or CLI refusal, with a message for the operator."""


class AltPlaces:
    """Every place under ``base`` (design §2); ``verifier`` is base so ``places.verifier / 'COMMIT'`` works."""

    def __init__(self, base):
        self.base = Path(base).resolve()
        b = self.base
        self.queue, self.results, self.log = b / "queue", b / "results", b / "log"
        self.logfile, self.keys = self.log / "results.log", b / "keys"
        self.key, self.pub, self.allowed = self.keys / "id_ed25519", b / "verifier.pub", b / "allowed_signers"
        self.code, self.work, self.tools, self.verifier = b / "code", b / "work", b / "tools.json", b
        self.heartbeat = b / "heartbeat"


def _which(name):
    """The tool's absolute path from PATH or /usr/bin, or None."""
    return shutil.which(name) or ("/usr/bin/" + name if os.access("/usr/bin/" + name, os.X_OK) else None)


def _split(cmd):
    return shlex.split(cmd) if isinstance(cmd, str) else list(cmd)


def _docker(tools):
    return _split(os.environ.get("ORDEXA_DOCKER") or tools.get("docker") or "docker")


def _dns(tools):
    return os.environ.get("ORDEXA_DOCKER_DNS") or tools.get("dns") or DNS


def _image_id(docker, image):
    try:
        done = subprocess.run(list(docker) + ["image", "inspect", "--format", "{{.Id}}", image],
                              capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def base_dockerfile(base_image, dns=DNS):
    """The verifier base image: python slim, git, chromium + fonts-liberation, Debian nodejs + npm, pytest, with
    the DNS bind-mount trick. The image tag is the Dockerfile hash, so changing it rebuilds on the next install."""
    return (
        "# syntax=docker/dockerfile:1\n"
        "FROM {b} AS dnscfg\n"
        "ARG BUILD_DNS=\"{d}\"\n"
        "RUN for server in $BUILD_DNS; do echo \"nameserver $server\"; done > /dns.conf\n"
        "FROM {b}\n"
        "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1\n"
        "ENV PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium\n"
        "RUN --mount=type=bind,from=dnscfg,source=/dns.conf,target=/etc/resolv.conf \\\n"
        "    apt-get update && apt-get install -y --no-install-recommends " + BASE_APT + " \\\n"
        "    && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir " + BASE_PACKAGES + "\n"
    ).format(b=base_image, d=dns)


def proj_dockerfile(base_image, dns=DNS, node=False, requirements=True):
    """A project image: the verifier base plus package.json/package-lock.json installed with ``npm ci
    --ignore-scripts`` (no npm lifecycle scripts) into /app and/or the project's requirements.txt."""
    head = (
        "# syntax=docker/dockerfile:1\n"
        "FROM {b} AS dnscfg\n"
        "ARG BUILD_DNS=\"{d}\"\n"
        "RUN for server in $BUILD_DNS; do echo \"nameserver $server\"; done > /dns.conf\n"
        "FROM {b}\n"
    ).format(b=base_image, d=dns)
    body = ""
    if node:
        body += (
            "WORKDIR /app\n"
            "COPY package.json package-lock.json /app/\n"
            "RUN --mount=type=bind,from=dnscfg,source=/dns.conf,target=/etc/resolv.conf \\\n"
            "    npm ci --ignore-scripts --no-audit --no-fund && mkdir -p /app/node_modules\n"
        )
    if requirements:
        body += (
            "COPY requirements.txt /tmp/requirements.txt\n"
            "RUN --mount=type=bind,from=dnscfg,source=/dns.conf,target=/etc/resolv.conf \\\n"
            "    pip install --no-cache-dir -r /tmp/requirements.txt\n"
        )
    if node:
        body += "ENV ORDEXA_NODE_MODULES=/app/node_modules\n"
    return head + body


def package_object(name, text):
    """A package.json or package-lock.json must be a valid JSON object (protocol.loads rejects NaN/Infinity)."""
    try:
        value = protocol.loads(text)
    except Invalid as exc:
        raise Invalid("{} is not valid JSON: {}".format(name, exc))
    if not isinstance(value, dict):
        raise Invalid("{} must be a JSON object".format(name))
    return value


def project_image_name(base_image, text, lines, node=None):
    """The cached project image name. Without Node files keep the old requirements-text formula (old caches stay
    valid); with Node files include the base image, the validated requirements lines and raw package texts."""
    if node is None:
        return "ordexa-verifier-proj-" + _sha12(base_image + "\n" + text)
    return "ordexa-verifier-proj-" + _sha12(
        base_image + "\n" + "\n".join(lines) + "\n" + node[0] + "\n" + node[1])


def requirements_lines(text):
    """The project requirements.txt lines (comments and blanks skipped); unsafe or unsupported lines are Invalid."""
    lines = [x.strip() for x in text.splitlines() if x.strip() and not x.strip().startswith("#")]
    for line in lines:
        if not REQ_LINE.match(line):
            raise Invalid("requirements.txt: unsafe or unsupported line {!r}".format(line[:200]))
    return lines


def _sha12(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def run_argv(docker, code, work, image, ident):
    """The docker run argv (design §3 step 4); a non-root harness passes --user so it can clean the bind mount."""
    docker = _split(docker)
    argv = list(docker) + ["run", "--rm", "--name", "ordexa-l2-" + ident, "--network", "none",
                           "--pids-limit", "256", "--memory", "2g", "--read-only",
                           "--tmpfs", "/tmp:rw,exec,nosuid,nodev,mode=1777"]
    if os.getuid() != 0:
        argv += ["--user", "{}:{}".format(os.getuid(), os.getgid())]
    argv += ["-v", "{}:/opt/ordexa:ro".format(code), "-v", "{}:/work:rw".format(work),
             "-e", "PYTHONPATH=/opt/ordexa", "-e", "TMPDIR=/tmp", "-e", "HOME=/tmp", str(image),
             "python", "-m", "ordexa.verifier.container_entry", "/work/request.json", "/work/message.json"]
    return argv


def install(base, source, commit, base_image="python:3.12-slim", docker=None, dns=None, dry=False, out=None):
    """Create ``base`` (design §2-§3), copy the code, key and files, and build the base image (unless dry)."""
    out = out or sys.stdout
    base, source = Path(base).resolve(), Path(source).resolve()
    say = lambda text: print(text, file=out)  # noqa: E731
    if not protocol.COMMIT.match(commit or ""):
        raise Refused("--commit must be a full 40-hex commit")
    if not IMAGE.match(base_image or ""):
        raise Refused("--base-image is not a valid image reference")
    for name in ("ordexa", "ordexa_runtime", "bin"):
        if not (source / name).is_dir():
            raise Refused("{} has no {}/ directory".format(source, name))
    dns = dns or os.environ.get("ORDEXA_DOCKER_DNS") or DNS
    if not re.match(r"^[0-9A-Za-z.: ]+$", dns):
        raise Refused("--dns/ORDEXA_DOCKER_DNS holds characters outside addresses")
    docker_cmd = _split(docker or os.environ.get("ORDEXA_DOCKER") or "docker")
    dockerline = " ".join(shlex.quote(str(x)) for x in docker_cmd)
    dockerfile = base_dockerfile(base_image, dns)
    image = "ordexa-verifier-base:" + _sha12(dockerfile)
    ssh_keygen = _which("ssh-keygen")
    git = _which("git")
    p = AltPlaces(base)
    plan = [
        "mkdir -p {}/{{queue,results,log,keys,code,work}}".format(base),
        "copy ordexa, ordexa_runtime, bin from {} into {}/code; write {}/COMMIT ({})".format(
            source, base, base, commit),
        "{} -q -t ed25519 -N '' -C ordexa-verifier -f {} (keep an existing key)".format(
            ssh_keygen or "ssh-keygen", p.key),
        "write {}/verifier.pub and {}/allowed_signers".format(base, base),
        "write {}/tools.json (git, ssh-keygen, python, shadow, base_image={})".format(base, image),
        "write {}/Dockerfile.verifier; {} build --build-arg BUILD_DNS=\"{}\" -t {} -f {} {}".format(
            p.code, dockerline, dns, image, p.code / "Dockerfile.verifier", p.code),
    ]
    if dry:
        [say("[{:02d}] {}".format(number, step)) for number, step in enumerate(plan, 1)]
        return 0
    if not ssh_keygen:
        raise Refused("ssh-keygen is not in PATH")
    if not git:
        raise Refused("git is not in PATH")
    try:
        for name, mode in (("queue", 0o1777), ("results", 0o755), ("log", 0o755), ("keys", 0o700),
                           ("code", 0o755), ("work", 0o700)):
            path = base / name
            if path.is_symlink():
                raise Refused("{} is a symlink".format(path))
            path.mkdir(parents=True, exist_ok=True)
            os.chmod(str(path), mode)
    except OSError as exc:
        raise Refused("cannot create the base folders under {}: {}".format(base, exc))
    code = p.code
    for name in ("ordexa", "ordexa_runtime", "bin"):
        target = code / name
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.exists():
            shutil.rmtree(str(target))
        shutil.copytree(str(source / name), str(target), symlinks=False,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (code / "Dockerfile.verifier").write_text(dockerfile, "utf-8")
    (base / "COMMIT").write_text(commit + "\n", "utf-8")
    if p.key.is_symlink():
        raise Refused("{} is a symlink".format(p.key))
    if not p.key.exists():
        done = subprocess.run([ssh_keygen, "-q", "-t", "ed25519", "-N", "", "-C", "ordexa-verifier",
                               "-f", str(p.key)], capture_output=True, text=True, timeout=120)
        if done.returncode:
            raise Refused("ssh-keygen failed: {}".format((done.stderr or done.stdout).strip()[-300:]))
    pub_file = Path(str(p.key) + ".pub")
    if not pub_file.is_file() or pub_file.is_symlink():
        raise Refused("{} is missing".format(pub_file))
    pub = pub_file.read_text("utf-8").strip()
    p.pub.write_text(pub + "\n", "utf-8")
    p.allowed.write_text('ordexa-verifier namespaces="{}" {}\n'.format(
        protocol.NAMESPACE, " ".join(pub.split()[:2])), "utf-8")
    try:
        done = subprocess.run([sys.executable, "-I", "-c", macinstall.SHADOW], capture_output=True,
                              text=True, timeout=120)
        shadow = json.loads(done.stdout) if done.returncode == 0 else []
    except (OSError, ValueError, subprocess.SubprocessError):
        shadow = []
    image_id = _image_id(docker_cmd, image)
    if not image_id:
        done = subprocess.run(docker_cmd + ["build", "--build-arg", "BUILD_DNS=" + dns, "-t", image,
                                            "-f", str(code / "Dockerfile.verifier"), str(code)],
                              capture_output=True, text=True, timeout=3600)
        if done.returncode:
            tail = ((done.stderr or "") + (done.stdout or "")).strip()[-400:]
            raise Refused("docker build failed: " + tail)
        image_id = _image_id(docker_cmd, image)
    if not image_id:
        raise Refused("the base image {} was not built".format(image))
    tools = {"git": git, "ssh_keygen": ssh_keygen, "python": sys.executable, "shadow": shadow,
             "user_dir": "-", "user_temp": "-", "docker": dockerline, "base_image": image,
             "base_image_source": base_image, "base_image_id": image_id, "dns": dns,
             "images": {image: image_id}}
    p.tools.write_text(json.dumps(tools, indent=1, sort_keys=True) + "\n", "utf-8")
    if not p.logfile.exists():
        p.logfile.write_text("", "utf-8")
    for path in (p.pub, p.allowed, p.tools, base / "COMMIT"):
        os.chmod(str(path), 0o644)
    say("installed base {} (commit {}, key {}, base image {})".format(base, commit,
                                                                     signer.fingerprint(pub), image))
    return 0


def status(base, out=None):
    """Print folders, images, queue count and the last log line; read-only."""
    p, out = AltPlaces(base), out or sys.stdout
    for name in ("base", "queue", "results", "log", "code", "work"):
        print("{}: {}".format(name, getattr(p, name)), file=out)
    queued = len([n for n in os.listdir(str(p.queue)) if n.endswith(".json")]) if p.queue.is_dir() else 0
    results = len(list(p.results.glob("*.json"))) if p.results.is_dir() else 0
    print("queued: {} results: {}".format(queued, results), file=out)
    try:
        tools = json.loads(p.tools.read_text("utf-8"))
    except (OSError, ValueError):
        tools = {}
    images = tools.get("images") or {}
    print("images: {}".format(", ".join(sorted(images)) or "none"), file=out)
    last = "none"
    try:
        lines = p.logfile.read_text("utf-8", "replace").splitlines()
        last = lines[-1][:400] if lines else "none"
    except OSError:
        pass
    print("last: {}".format(last), file=out)
    print("heartbeat: {}".format(heartbeat.text(heartbeat.read(p.base))), file=out)
    from ordexa.verifier import service
    print("service: {}".format(service.status_text(p.base)), file=out)
    return 0


def _note(p, line):
    try:
        with open(str(p.work / "serve.log"), "a", encoding="utf-8") as handle:
            handle.write("{} {}\n".format(protocol.now(), protocol.ascii_text(line)[:400]))
    except OSError:
        pass


def _logged(p):
    """(IDs in the log, (kind, name, commit) with a non-error statement)."""
    ids, done = set(), set()
    try:
        lines = p.logfile.read_text("utf-8", "replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            entry = protocol.loads(line)
            ident = entry["id"]
            if not ID.match(ident):
                continue
            ids.add(ident)
            if entry.get("outcome") != "error":
                done.add((entry["kind"], entry["name"] if entry["kind"] == "task" else "-", entry["commit"]))
        except (Invalid, KeyError, TypeError):
            continue
    return ids, done


def _pick(p):
    found = []
    for name in os.listdir(str(p.queue)):
        if name.endswith(".json") and ID.match(name[:-5]):
            try:
                found.append((os.lstat(str(p.queue / name)).st_mtime_ns, name[:-5]))
            except OSError:
                continue
    return min(found)[1] if found else None


def _unlink(folder, ident):
    for suffix in (".json", ".bundle"):
        try:
            os.unlink(str(folder / (ident + suffix)))
        except OSError:
            pass


def _copy_bundle(src, dst):
    """Copy one verified-regular bundle (no links, cap) into a new file; never follows a link."""
    fd = os.open(str(src), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not (info.st_mode & 0o170000 == 0o100000 and info.st_nlink == 1
                and info.st_size <= CAPS["bundle"]):
            raise Invalid("the bundle is not a regular file with one link within {} bytes".format(
                CAPS["bundle"]))
        out = os.open(str(dst), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        size = 0
        with os.fdopen(out, "wb") as handle:
            while True:
                chunk = os.read(fd, 1 << 20)
                if not chunk:
                    break
                size += len(chunk)
                if size > CAPS["bundle"]:
                    raise Invalid("the bundle is over the cap of {} bytes".format(CAPS["bundle"]))
                handle.write(chunk)
    finally:
        os.close(fd)


def _bundle_file(tools, work, request, name, cap=2 ** 20, strict=False):
    """A file's text from the request's commit in the bundle, through the verifier's hardened git; None if absent.
    ``strict`` (package files): over ``cap`` bytes or invalid UTF-8 is Invalid instead of None/replaced."""
    inspect = work / "inspect"
    shutil.rmtree(str(inspect), ignore_errors=True)
    os.mkdir(str(inspect), 0o700)
    git = protocol.Git(tools["git"])
    out = None
    try:
        git(inspect, "init", "-q", "--template=")
        git(inspect, "fetch", "-q", "--no-tags", str(work / (request["id"] + ".bundle")),
            "refs/ordexa/l2/" + request["id"] + ":refs/heads/l2")
        out = git(inspect, "show", request["commit"] + ":" + name, check=False)
    except (Invalid, OSError, subprocess.SubprocessError):
        out = None
    finally:
        shutil.rmtree(str(inspect), ignore_errors=True)
    if out is None:
        return None
    if len(out) > cap:
        if strict:
            raise Invalid("{} is over {} bytes".format(name, cap))
        return None
    if strict:
        try:
            return out.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise Invalid("{} is not valid UTF-8: {}".format(name, exc))
    return out.decode("utf-8", "replace")


def _package_files(tools, work, request):
    """(package.json, package-lock.json) texts when both are committed and valid JSON objects <= 8 MiB each;
    None when package-lock.json is absent (old behavior, even if package.json exists); Invalid for a lock
    without package.json or invalid/oversized package files."""
    lock = _bundle_file(tools, work, request, "package-lock.json", cap=PACKAGE_CAP, strict=True)
    if lock is None:
        return None
    pkg = _bundle_file(tools, work, request, "package.json", cap=PACKAGE_CAP, strict=True)
    if pkg is None:
        raise Invalid("package-lock.json is committed without package.json: add package.json or remove "
                      "package-lock.json")
    package_object("package.json", pkg)
    package_object("package-lock.json", lock)
    return pkg, lock


def _record(p, tools, image, ident):
    if not ident:
        return
    images = tools.setdefault("images", {})
    if images.get(image) == ident:
        return
    images[image] = ident
    try:
        p.tools.write_text(json.dumps(tools, indent=1, sort_keys=True) + "\n", "utf-8")
    except OSError:
        pass


def _project_image(p, tools, work, request):
    """Base image or a cached project image built from the commit's requirements.txt and Node package files."""
    base_image = tools["base_image"]
    docker = _docker(tools)
    text = _bundle_file(tools, work, request, "requirements.txt")
    lines = requirements_lines(text) if text is not None else []
    node = _package_files(tools, work, request)
    if node is None and not lines:
        return base_image
    image = project_image_name(base_image, text, lines, node)
    ident = _image_id(docker, image)
    if ident:
        _record(p, tools, image, ident)
        return image
    ctx = work / "reqctx"
    shutil.rmtree(str(ctx), ignore_errors=True)
    os.mkdir(str(ctx), 0o700)
    try:
        if lines:
            (ctx / "requirements.txt").write_text("\n".join(lines) + "\n", "utf-8")
        if node is not None:
            (ctx / "package.json").write_text(node[0], "utf-8")
            (ctx / "package-lock.json").write_text(node[1], "utf-8")
        (ctx / "Dockerfile.proj").write_text(
            proj_dockerfile(base_image, _dns(tools), node=node is not None, requirements=bool(lines)), "utf-8")
        done = subprocess.run(docker + ["build", "--build-arg", "BUILD_DNS=" + _dns(tools), "-t", image,
                                        "-f", str(ctx / "Dockerfile.proj"), str(ctx)],
                              capture_output=True, text=True, timeout=3600)
        if done.returncode:
            tail = ((done.stderr or "") + (done.stdout or "")).strip()[-300:]
            raise Invalid("project image build failed: " + tail)
    finally:
        shutil.rmtree(str(ctx), ignore_errors=True)
    _record(p, tools, image, _image_id(docker, image))
    return image


def _host_message(p, work, request, tools):
    try:
        return canonical(jobs.job(p, str(work), request, tools))
    except Invalid as exc:
        return canonical({"request": request, "error": str(exc)})
    except Exception as exc:
        return canonical({"request": request, "error": "the job failed: {}: {}".format(
            type(exc).__name__, exc)[:400]})


def _run_container(argv, docker, ident, timeout, log):
    with open(str(log), "wb") as handle:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=handle, stderr=subprocess.STDOUT,
                                start_new_session=True)
        try:
            return proc.wait(timeout=timeout), False
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            proc.wait()
    try:
        subprocess.run(list(docker) + ["rm", "-f", "ordexa-l2-" + ident], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass
    return None, True


def _container_job(p, tools, work, request, image):
    docker = _docker(tools)
    ident = request["id"]
    argv = run_argv(docker, p.code, work, image, ident)
    code, timed_out = _run_container(argv, docker, ident, TIMEOUT.get(request["kind"], 900),
                                     work / "job.log")
    try:
        data = jobs.read_plain(work / "message.json", CAPS["message"])
        message = data.decode("utf-8", "replace")
    except (OSError, Invalid):
        message = None
    return message, code, timed_out


def _sign_envelope(p, tools, ident, envelope):
    try:
        statement = signer.decide(envelope, p)
        signer.write(statement, p, tools)
    except FileExistsError:
        _note(p, "{}: dropped: result file already exists".format(ident))
    except Exception as exc:
        _note(p, "{}: signing failed: {}: {}".format(ident, type(exc).__name__, exc))


def _process(p, tools, ident):
    q = p.queue
    raw, request, reason = None, None, None
    try:
        raw = jobs.read_plain(q / (ident + ".json"), CAPS["request"])
        request = protocol.check_request(protocol.loads(raw.decode("utf-8")), ident)
    except (OSError, Invalid, UnicodeDecodeError) as exc:
        reason = "invalid request: {}".format(getattr(exc, "strerror", None) or exc)
    if request is not None:
        ids, done = _logged(p)
        if ident in ids or (p.results / (ident + ".json")).exists():
            _unlink(q, ident)
            _note(p, "{}: dropped: already logged or signed".format(ident))
            return
        if request["kind"] != "audit" and (request["kind"], request["name"], request["commit"]) in done:
            _unlink(q, ident)
            _note(p, "{}: dropped: a statement exists for {} {} at this commit".format(
                ident, request["kind"], request["name"]))
            return
    if reason is not None:
        _unlink(q, ident)
        _sign_envelope(p, tools, ident, {"id": ident, "request": None, "reason": reason})
        return
    work = p.work / ident
    shutil.rmtree(str(work), ignore_errors=True)
    os.mkdir(str(work), 0o700)
    try:
        (work / "request.json").write_bytes(raw)
        try:
            _copy_bundle(q / (ident + ".bundle"), work / (ident + ".bundle"))
        except (OSError, Invalid) as exc:
            _unlink(q, ident)
            _sign_envelope(p, tools, ident, {
                "id": ident, "request": request, "reason": "invalid request: {}".format(
                    getattr(exc, "strerror", None) or exc)})
            return
        _unlink(q, ident)
        envelope = {"id": ident, "request": request, "message": None, "timed_out": False, "exit": None}
        if request["kind"] == "audit":
            envelope["message"] = _host_message(p, work, request, tools)
            envelope["exit"] = 0
        else:
            try:
                image = _project_image(p, tools, work, request)
            except (Invalid, OSError, subprocess.SubprocessError) as exc:
                envelope["message"] = canonical({"request": request, "error":
                                                 "the project image cannot be built: {}".format(exc)[:400]})
                envelope["exit"] = 0
            else:
                try:
                    envelope["message"], envelope["exit"], envelope["timed_out"] = _container_job(
                        p, tools, work, request, image)
                except (OSError, subprocess.SubprocessError) as exc:
                    envelope["reason"] = "the job could not run: {}: {}".format(
                        type(exc).__name__, exc)[:300]
        _sign_envelope(p, tools, ident, envelope)
    finally:
        shutil.rmtree(str(work), ignore_errors=True)


def serve(base, once=False, out=None):
    """Drain the queue sequentially (``once`` exits when empty; otherwise loops)."""
    os.umask(0o022)
    p = AltPlaces(base)
    if not p.tools.is_file():
        raise Refused("{} is not an installed base (no tools.json)".format(base))
    tools = json.loads(p.tools.read_text("utf-8"))
    processed, last_id, noted = 0, None, set()

    def beat(state):
        error = heartbeat.write(p.base, state, processed, last_id)
        if error is not None and str(error) not in noted:
            noted.add(str(error))
            _note(p, "heartbeat write failed: {}".format(error))

    beat("idle")

    def terminate(signum, frame):
        raise KeyboardInterrupt

    try:
        previous = signal.signal(signal.SIGTERM, terminate)
    except (AttributeError, OSError, ValueError):
        previous = None
    try:
        while True:
            ident = _pick(p)
            if ident is None:
                if once:
                    beat("once_done")
                    return 0
                beat("idle")
                time.sleep(2)
                continue
            beat("serving")
            try:
                _process(p, tools, ident)
            except Exception as exc:
                _unlink(p.queue, ident)
                shutil.rmtree(str(p.work / ident), ignore_errors=True)
                _note(p, "{}: unexpected error: {}: {}".format(ident, type(exc).__name__, exc))
                _sign_envelope(p, tools, ident, {
                    "id": ident, "request": None, "reason": "the verifier failed: {}: {}".format(
                        type(exc).__name__, exc)[:300]})
            processed += 1
            last_id = ident
            beat("idle")
    except KeyboardInterrupt:
        beat("stopped")
        return 0
    except BaseException:
        beat("stopped")
        raise
    finally:
        if previous is not None:
            try:
                signal.signal(signal.SIGTERM, previous)
            except (OSError, ValueError):
                pass
