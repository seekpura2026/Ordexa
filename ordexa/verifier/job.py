"""The job (design §3.2), run as ``ordexarun``: fetch one ref from the bundle into its own clone, read ledger and
config from the commit's tree, check before any repository code runs, run the canary and the tests through the L1
path, and send one message on the descriptor the supervisor gave it."""
import json
import os
import posixpath
import re
import resource
import shlex
import shutil
import tempfile
import types

from ordexa import build, evidence, runner
from ordexa.classes import Classifier
from ordexa.errors import OrdexaError
from ordexa.ledger import ENTITIES, LEDGER, Ledger, l2_runs
from ordexa.project import canonical
from ordexa.verifier import protocol
from ordexa.verifier.protocol import ID, Invalid

GUARDED = {"pytest", "_pytest", "pluggy", "py", "ordexa_pytest_plugin"}
LONG = ("--override-ini", "--config-file", "--rootdir", "--confcutdir")
VALUED = set("kmprWn")  # pytest short options whose value may follow in the same word


def limits(harness):
    """The job's own limits (§3.2). The single-user harness skips RLIMIT_NPROC: it counts every process of the
    account, and there the account is the tester's own."""
    resource.setrlimit(resource.RLIMIT_FSIZE, (2 * 2 ** 30, 2 * 2 ** 30))
    if not harness:
        resource.setrlimit(resource.RLIMIT_NPROC, (256, 256))


def bundle_ref(path, ident):
    """A bundle without prerequisites holding exactly ``refs/ordexa/l2/<id>``, or Invalid."""
    with open(path, "rb") as handle:
        lines = handle.read(65536).split(b"\n")
    if lines[0] not in (b"# v2 git bundle", b"# v3 git bundle"):
        raise Invalid("bad bundle: not a git bundle")
    refs = []
    for line in lines[1:]:
        if not line:
            break
        if line.startswith(b"-"):
            raise Invalid("bad bundle: it has prerequisites")
        if not line.startswith(b"@"):
            refs.append(line.partition(b" ")[2])
    want = "refs/ordexa/l2/" + ident
    if refs != [want.encode()]:
        raise Invalid("bad bundle: it must hold exactly " + want)
    return want


class Tree:
    """A commit's tree, read through git (no work tree)."""

    def __init__(self, git, repo, commit):
        self.git, self.repo, self.commit = git, repo, commit
        rows = git(repo, "ls-tree", "-r", "-z", "--full-tree", commit).decode("utf-8", "surrogateescape")
        self.blobs = {r.split("\t", 1)[1]: r.split()[2] for r in rows.split("\0") if r and r.split()[1] == "blob"}
        self.modes = {r.split("\t", 1)[1]: r.split()[0] for r in rows.split("\0") if r}

    def read(self, path):
        return self.git(self.repo, "cat-file", "blob", self.blobs[path]).decode("utf-8", "replace")

    def ledger(self):
        """The ledger at the commit, parsed as ``Ledger.load`` does (I01 shapes are Invalid)."""
        entries = []
        modules = sorted({p.split("/")[2] for p in self.blobs if p.startswith(LEDGER + "/") and p.count("/") == 3})
        for rel in ["{}/{}/{}.jsonl".format(LEDGER, m, e) for m in modules for e in ENTITIES]:
            for number, line in enumerate(self.read(rel).splitlines() if rel in self.blobs else (), 1):
                if line.strip():
                    entry = protocol.loads(line)
                    if not isinstance(entry, dict):
                        raise Invalid("ledger {}:{} is not a JSON object".format(rel, number))
                    entries.append(dict(entry, _module=rel.split("/")[2], _entity=rel.rsplit("/", 1)[1][:-6],
                                        _loc="{}:{}".format(rel, number)))
        return Ledger(entries, [])

    def config(self):
        value = protocol.loads(self.read(".ordexa/config.json")) if ".ordexa/config.json" in self.blobs else {}
        return value if isinstance(value, dict) else {}


def live(ledger):
    """{task: {token: runs}} for the live tasks: an env=live scenario token runs once (P3-live v1), the
    others max(3, its repeat) times (ledger.l2_runs)."""
    out = {}
    for task in ledger.of("task"):
        out[task["id"]] = {}
        for sid in task.get("scenarios") or []:
            scenario = ledger.get("scenario", sid)
            if scenario and scenario.get("token"):
                requirement = ledger.get("requirement", scenario.get("requirement")) or {}
                out[task["id"]][scenario["token"]] = l2_runs(scenario, requirement)
    return out


def _ini_sections(text):
    """Sections of an ini file by iniconfig's line rules over ``text.splitlines(True)`` (every line break pytest
    accepts, not only ``\n``); a malformed file raises."""
    sections, section, last = {}, None, None
    for raw in text.splitlines(True):
        line = "" if raw.lstrip()[:1] in ("#", ";") else raw.rstrip()
        if not line:
            continue
        if line[0] == "[":
            header = line
            for mark in ("#", ";"):
                header = header.split(mark)[0].rstrip()
            if header.endswith("]"):
                name = header[1:-1]
                if not name:
                    raise ValueError("empty section name")
                if name in sections:
                    raise ValueError("duplicate section {!r}".format(name))
                sections[name], section, last = {}, name, None
                continue
        if not line[0].isspace() and line[0] != "[":
            try:
                name, value = line.split("=", 1)
                if ":" in name:
                    raise ValueError
            except ValueError:
                try:
                    name, value = line.split(":", 1)
                except ValueError:
                    raise ValueError("unexpected line: {!r}".format(line))
            name, value = name.strip(), value.strip()
            if section is None:
                raise ValueError("no section header defined")
            if name in sections[section]:
                raise ValueError("duplicate name {!r}".format(name))
            sections[section][name] = value
            last = name
        else:
            if last is None:
                raise ValueError("unexpected value continuation")
            before = sections[section][last]
            sections[section][last] = "{}\n{}".format(before, line.strip()) if before else line.strip()
    return sections


def _ini_values(name, text):
    """Values of the pytest section of an ini file as pytest reads it: the toolchain's iniconfig reader, or the
    same line rules when it is not importable; parse errors raise."""
    try:
        import iniconfig
    except ImportError:
        sections = _ini_sections(text)
    else:
        sections = {key: dict(value) for key, value in iniconfig.IniConfig(name, data=text).sections.items()}
    return sections.get("tool:pytest" if name == "setup.cfg" else "pytest", {})


def ini(tree):
    """(file name, values) of the ini the runner passes with ``-c`` (runner.INI_ORDER), or (None, {})."""
    for name, section in runner.INI_ORDER:
        if name in tree.blobs:
            try:
                text = tree.read(name)
            except Exception as exc:  # the reader could not read the file: a hit (design §3.2 step 3)
                return name, {"": "cannot be read: {}".format(str(exc).splitlines()[0][:200] if str(exc) else exc)}
            if section is None or section in text:
                break
    else:
        return None, {}
    try:
        if name == "pyproject.toml":
            import tomli  # the toolchain's (pytest needs it on 3.9)
            values = tomli.loads(text).get("tool", {}).get("pytest", {}).get("ini_options", {})
        else:
            values = _ini_values(name, text)
    except ImportError:
        raise Invalid("the toolchain has no tomli")
    except Exception as exc:  # the commit's ini does not parse: pytest would not run it either
        return name, {"": "cannot be read: {}".format(str(exc).splitlines()[0][:200] if str(exc) else exc)}
    return name, values if isinstance(values, dict) else {}


def hidden_ini(tree):
    """Top-level entries pytest may take as its config while ``ini`` reads another file (§3.2 step 3, T77): a config
    name in another letter case (this Mac's disk ignores case), or a config name that is a link, a submodule or a
    folder (the runner follows links)."""
    names = {n for n, _section in runner.INI_ORDER}
    found = set()
    for path, mode in tree.modes.items():
        top, sep, _rest = path.partition("/")
        if top.casefold() in names and (top not in names or sep or mode not in ("100644", "100755")):
            found.add(top + sep)
    return sorted(found)


def _words(value):
    if isinstance(value, list):
        return [str(v) for v in value]
    try:
        return shlex.split(str(value))
    except ValueError:
        return [str(value), "-o"]  # unsplittable: reported below as an override


def ini_check(name, values):
    """(hits, plugins) of the ini check (§3.2 step 3, T77)."""
    hits, plugins = (["{}: {}".format(name, values[""])] if "" in values else []), []
    for key in ("pythonpath", "testpaths", "rootdir", "confcutdir"):
        for entry in _words(values.get(key, "")):
            if posixpath.isabs(entry) or posixpath.normpath(entry).split("/")[0] == "..":
                hits.append("{}: {} entry {!r} is absolute or leaves the checkout".format(name, key, entry))
    words = _words(values.get("addopts", ""))
    for at, word in enumerate(words):
        if word.startswith("--"):
            if word.split("=", 1)[0] in LONG:
                hits.append("{}: addopts holds {}".format(name, word.split("=", 1)[0]))
            continue
        for place, letter in enumerate(word[1:] if word.startswith("-") else ""):
            if letter in "oc":
                hits.append("{}: addopts holds -{} (in {!r})".format(name, letter, word))
                break
            if letter in VALUED:
                if letter == "p":
                    plugins.append(word[place + 2:] or (words[at + 1] if at + 1 < len(words) else ""))
                break
    return hits, plugins


def result_files(tree, git, values, shadow, ini_name, plugins):
    """Files that can change what the tests report (§3.2 step 3): conftests, files naming ``pytest_plugins``,
    ``-p`` plugins, and modules named like pytest, the plugin or a shadow name on an import root."""
    found = {p for p in tree.blobs if p.rsplit("/", 1)[-1] == "conftest.py"}
    out = git(tree.repo, "grep", "-I", "-l", "-z", "-w", "-e", "pytest_plugins", tree.commit, "--", "*.py",
              check=False) or b""
    found |= {p.decode("utf-8", "surrogateescape").partition(":")[2] for p in out.split(b"\0") if p}
    names = (GUARDED | set(shadow)) - {"test", "tests"}
    roots = {""} | {posixpath.normpath(e) for e in _words(values.get("pythonpath", ""))}
    for path in tree.blobs:
        base = path.rsplit("/", 1)[-1]
        if base == "conftest.py" or base.startswith("test_") and base.endswith(".py") or base.endswith("_test.py"):
            folder = posixpath.dirname(path)
            while folder and folder + "/__init__.py" in tree.blobs:
                folder = posixpath.dirname(folder)
            roots.add(folder)
    for root in {"" if r == "." else r for r in roots}:
        prefix = root + "/" if root else ""
        for path in [p for p in tree.blobs if p.startswith(prefix)]:
            top, _sep, below = path[len(prefix):].partition("/")
            module = top if below and prefix + top + "/__init__.py" in tree.blobs else top.split(".")[0] if (
                not below and re.search(r"\.(py|pyc|so)$", top)) else None  # a folder without __init__ never shadows
            if module in names:
                found.add(path)
    return sorted(found) + ["{}: addopts -p {}".format(ini_name, p) for p in plugins]


def junit_files(tree, config):
    """Result-changing files of a junit adapter: its config and the scripts named by its commands."""
    found = set()
    if ".ordexa/config.json" in tree.blobs:
        found.add(".ordexa/config.json")
    junit = config.get("junit") if isinstance(config, dict) else None
    commands = []
    if isinstance(junit, dict):
        if isinstance(junit.get("command"), list):
            commands.append(junit["command"])
        canary = junit.get("canary")
        if isinstance(canary, dict) and isinstance(canary.get("command"), list):
            commands.append(canary["command"])
        if isinstance(junit.get("filter"), list):
            commands.append(junit["filter"])
    for argv in commands:
        for part in argv:
            if not isinstance(part, str):
                continue
            candidates = [part]
            if "=" in part:
                candidates.append(part.split("=", 1)[1])
            for candidate in candidates:
                if not candidate or "{report}" in candidate:
                    continue
                clean = candidate.replace("\\", "/")
                if posixpath.isabs(clean) or posixpath.normpath(clean).split("/")[0] == "..":
                    continue
                rel = posixpath.normpath(clean)
                if rel.startswith("./"):
                    rel = rel[2:]
                if rel in tree.blobs:
                    found.add(rel)
    return found


def word(result):
    """One repeat's outcome for a node (§3.2 step 6); a test call that did not execute (``ran`` false, as under
    ``--setup-only``) is ``error`` unless it failed: L1's E07 rule."""
    if not result:
        return "error"
    if result.get("xfail"):
        return "xpassed" if result.get("outcome") == "passed" else "xfailed"
    outcome = result.get("outcome")
    if outcome == "passed" and not result.get("ran"):
        return "error"
    return outcome if outcome in ("passed", "failed", "skipped") else "error"


def report(result, tokens):
    """Per token: collected nodes, the outcome of each repeat, the first failure line; untokenized: outcomes."""
    why = {f.location: f.message for f in result["findings"] if f.code == "E07"}
    out = {}
    for token, repeat in sorted(tokens.items()):
        item, outcome = result["by_token"].get(token), result["results"].get(token) or {}
        if item is None:
            seen = result["collected"].get(token)
            nodes = [seen["nodeid"]] if seen else []
            out[token] = {"repeat": repeat, "nodes": nodes, "runs": [], "first": why.get(token) or (
                why.get(nodes[0]) if nodes else None) or "not collected"}
        else:
            runs = [word(r) for r in result["rounds"].get(token) or []]
            out[token] = {"repeat": repeat, "nodes": item["nodeids"] or [item["nodeid"]], "runs": runs,
                          "first": (item["error"] or {}).get("first") or outcome.get("first") or outcome.get(
                              "message") or ""}
    others = {}
    for key, value in result["results"].items():
        if key in tokens:
            continue
        runs = result["rounds"].get(key) or []
        others[key] = "error" if value["outcome"] == "passed" and any(word(r) == "error" for r in runs) else value[
            "outcome"]
    return out, others


def queued(places):
    """(kind, name, key) of the requests in ``queue/``, read as data with the supervisor's checks."""
    found = []
    for name in sorted(os.listdir(str(places.queue))):
        if name.endswith(".json") and ID.match(name[:-5]):
            try:
                value = protocol.check_request(protocol.loads(read_plain(places.queue / name, protocol.CAPS[
                    "request"]).decode("utf-8")), name[:-5])
                found.append({k: value[k] for k in ("kind", "name", "key")})
            except (OSError, Invalid, UnicodeDecodeError):
                continue
    return found


def read_plain(path, cap):
    """A regular file with one link, opened without following links or blocking, at most ``cap`` bytes."""
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not (info.st_mode & 0o170000 == 0o100000 and info.st_nlink == 1 and info.st_size <= cap):
            raise Invalid("not a regular file with one link within {} bytes".format(cap))
        data = b""
        while len(data) <= cap:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                return data
            data += chunk
        raise Invalid("over {} bytes".format(cap))
    finally:
        os.close(fd)


def facts(git, repo, commit, places):
    """The audit facts (§3.2 step 4) for every logged non-error statement."""
    chain = {c: n for n, c in enumerate((git.text(repo, "rev-list", "--first-parent", commit) or "").split())}
    seen, out = {}, {}
    lines = places.logfile.read_text("utf-8", "replace").splitlines() if places.logfile.exists() else []
    for line in lines:
        try:
            entry = protocol.loads(line)
            ident, at = entry["id"], entry["commit"]
            if entry["outcome"] == "error" or not ID.match(ident) or not protocol.COMMIT.match(at):
                continue
        except (Invalid, KeyError, TypeError):
            continue
        if at not in seen:
            seen[at] = {"ancestor": git(repo, "merge-base", "--is-ancestor", at, commit, check=False) is not None,
                        "tree": git.text(repo, "rev-parse", "--verify", "--quiet", at + "^{tree}"),
                        "position": chain.get(at)}
        out[ident] = seen[at]
    return out


def job(places, folder, request, tools):
    """The message for one request (§3.2 steps 1-6)."""
    git = protocol.Git(tools["git"])
    os.environ.update(protocol.GIT_ENV)
    evidence.GIT = git.argv
    ref = bundle_ref(os.path.join(folder, request["id"] + ".bundle"), request["id"])
    repo = os.path.join(folder, "repo")
    git(folder, "init", "-q", "--template=", repo)
    git(repo, "fetch", "-q", "--no-tags", os.path.join(folder, request["id"] + ".bundle"), ref + ":refs/heads/l2")
    commit = request["commit"]
    if git.text(repo, "rev-parse", "--verify", "--quiet", "refs/heads/l2") != commit:
        raise Invalid("bad bundle: its ref is not the request's commit")
    key = git.key(repo, commit)
    if key != request["key"]:
        raise Invalid("key mismatch: the commit's content key is {}, the request claims {}".format(
            key, request["key"]))
    message = {"request": request, "commit": commit, "tree": git.text(repo, "rev-parse", commit + "^{tree}"),
               "key": key}
    tree = Tree(git, repo, commit)
    try:
        ledger, config = tree.ledger(), tree.config()
    except Invalid as exc:
        raise Invalid("the ledger or config at the commit cannot be read: {}".format(exc))
    try:
        adapter = runner.adapter(config)
    except OrdexaError as exc:
        raise Invalid("the config runner is invalid: {}".format(exc.findings[0].message))
    tasks = live(ledger)
    name, values = ini(tree)
    hits, plugins = ini_check(name, values)
    odd = hidden_ini(tree)
    hits += ["{}: a pytest config name in another letter case, a link or not a regular file: pytest may read it "
             "unchecked".format(e) for e in odd]
    files = set(result_files(tree, git, values, tools.get("shadow") or [], name, plugins)) | set(odd)
    if adapter == "junit":
        files |= junit_files(tree, config)
    message["result_files"] = sorted(files)
    if request["kind"] == "audit":
        return dict(message, facts=facts(git, repo, commit, places), live=tasks,
                    queued=queued(places))
    if request["kind"] == "task":
        tokens = tasks.get(request["name"]) or {}
        message["none"] = "{} is not a live task at this commit".format(request["name"]) if request[
            "name"] not in tasks else "{} has no live scenario tokens".format(request["name"])
    else:
        tokens = {t: n for v in tasks.values() for t, n in v.items()}
    message.update(tokens=tokens, ini=hits)
    if not tokens or hits:
        return message
    probe = None
    if adapter == "junit":
        probe = tempfile.mkdtemp(prefix="ordexa-l2-co-")
        try:
            evidence.extract(repo, commit, probe, protocol.left_out)
            runner.link_node_modules(probe, probe)
            run_ = runner.JunitRunner(probe, {"runner": "junit", "junit": config.get("junit")})
        except (OrdexaError, OSError) as exc:
            shutil.rmtree(probe, ignore_errors=True)
            detail = exc.findings[0].message if isinstance(exc, OrdexaError) else str(exc)
            message.update(canary={"ok": False, "detail": detail}, env=None)
            return message
    else:
        run_ = runner.Runner(repo, {"python": tools["python"]})
    try:
        canary = run_.canary()
        message.update(canary={"ok": canary["ok"], "detail": canary["detail"]}, env=run_.fingerprint())
        if not canary["ok"]:
            return message
        ctx = types.SimpleNamespace(root=repo, ledger=ledger, config=config, sources=[], milestones=None)
        classifier = Classifier(ctx)
        try:
            result = build.exercise(ctx, run_, commit, tokens, classifier.scopes, classifier, tokens,
                                    everything=request["kind"] == "suite", leave_out=protocol.left_out)
        except OrdexaError as exc:
            if adapter == "junit":
                message["error"] = "the JUnit run failed: " + exc.findings[0].message
                return message
            raise
        message["report"], message["others"] = report(result, tokens)
        message["problems"] = [f.message for f in result["findings"] if f.code == "E11"]
        return message
    finally:
        if probe is not None:
            shutil.rmtree(probe, ignore_errors=True)


def main(places, folder, fd, harness=False):
    """``ordexa-verifier job <run folder> --fd <n>``: always one message on ``fd``, exit 0."""
    os.set_inheritable(fd, False)
    request = None
    try:
        limits(harness)
        tools = json.loads(places.tools.read_text("utf-8"))
        request = protocol.check_request(protocol.loads(
            open(os.path.join(folder, "request.json"), encoding="utf-8").read()))
        message = job(places, folder, request, tools)
    except Invalid as exc:
        message = {"request": request, "error": str(exc)}
    except Exception as exc:  # anything else is an error statement, never a result
        message = {"request": request, "error": "the job failed: {}: {}".format(type(exc).__name__, exc)[:400]}
    data = canonical(message).encode("utf-8")
    while data:
        data = data[os.write(fd, data):]
    os.close(fd)
    return 0
