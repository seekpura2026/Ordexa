"""P3-Node: L2 Node/npm runtime, package-lock project images and node_modules exposure (docs/design/P3-node.md).
No network or Docker needed; the host Node tests skip when node is not in PATH."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import GIT_ENV, REPO

sys.path.insert(0, str(REPO))

from ordexa import evidence, runner  # noqa: E402
from ordexa.verifier import container, job as jobs, protocol  # noqa: E402
from ordexa.verifier.protocol import Invalid  # noqa: E402

GIT = shutil.which("git") or "git"
HOST_NODE = shutil.which("node")
PKG = '{"name": "sample", "version": "1.0.0", "private": true}\n'
LOCK = ('{"name": "sample", "version": "1.0.0", "lockfileVersion": 3, "requires": true, '
        '"packages": {"": {"name": "sample", "version": "1.0.0"}}}\n')


def sha12(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def git(folder, *args):
    done = subprocess.run([GIT, "-C", str(folder)] + list(args), capture_output=True, text=True,
                          env=dict(os.environ, **GIT_ENV))
    if done.returncode:
        raise AssertionError("git {} failed: {}".format(" ".join(args), done.stderr))
    return done.stdout.strip()


class Base(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ordexa-node-test-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def write(self, root, rel, text, mode=None):
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if mode is not None:
            os.chmod(str(path), mode)
        return path

    def bundle(self, files, name="project"):
        repo = self.tmp / name
        repo.mkdir()
        for rel, text in files.items():
            self.write(repo, rel, text)
        git(repo, "init", "-q")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "initial")
        head = git(repo, "rev-parse", "HEAD")
        work = self.tmp / (name + "-work")
        work.mkdir()
        request = protocol.request(str(repo), "task", "T-0001", head, queue=str(work))
        return work, request


class BaseImageTests(unittest.TestCase):

    def test_base_dockerfile_has_debian_node_npm_and_chromium_env(self):
        text = container.base_dockerfile("python:3.12-slim")
        self.assertIn("git ca-certificates chromium fonts-liberation nodejs npm", text)
        self.assertIn("ENV PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium\n", text)
        self.assertIn("--no-install-recommends git ca-certificates chromium fonts-liberation nodejs npm", text)
        self.assertIn("source=/dns.conf,target=/etc/resolv.conf", text)
        self.assertIn("pytest==8.4.2", text)
        first = "ordexa-verifier-base:" + sha12(text)
        changed = container.base_dockerfile("python:3.13-slim")
        self.assertNotEqual(first, "ordexa-verifier-base:" + sha12(changed))


class ProjectDockerfileTests(unittest.TestCase):

    def test_node_only_python_only_and_mixed(self):
        node_only = container.proj_dockerfile("base:1", "1.1.1.1", node=True, requirements=False)
        for piece in ("FROM base:1\n", "WORKDIR /app\n", "COPY package.json package-lock.json /app/\n",
                      "npm ci --ignore-scripts --no-audit --no-fund", "ENV ORDEXA_NODE_MODULES=/app/node_modules\n",
                      "source=/dns.conf,target=/etc/resolv.conf"):
            self.assertIn(piece, node_only)
        self.assertNotIn("requirements.txt", node_only)
        self.assertNotIn("pip install", node_only)
        python_only = container.proj_dockerfile("base:1", "1.1.1.1", node=False, requirements=True)
        for piece in ("COPY requirements.txt /tmp/requirements.txt\n",
                      "pip install --no-cache-dir -r /tmp/requirements.txt\n",
                      "source=/dns.conf,target=/etc/resolv.conf"):
            self.assertIn(piece, python_only)
        self.assertNotIn("npm ci", python_only)
        self.assertNotIn("ORDEXA_NODE_MODULES", python_only)
        self.assertEqual(python_only, container.proj_dockerfile("base:1", "1.1.1.1"))
        mixed = container.proj_dockerfile("base:1", "8.8.8.8", node=True, requirements=True)
        for piece in ("WORKDIR /app", "COPY package.json package-lock.json /app/",
                      "npm ci --ignore-scripts --no-audit --no-fund",
                      "COPY requirements.txt /tmp/requirements.txt",
                      "pip install --no-cache-dir -r /tmp/requirements.txt",
                      "ENV ORDEXA_NODE_MODULES=/app/node_modules", 'ARG BUILD_DNS="8.8.8.8"'):
            self.assertIn(piece, mixed)
        self.assertEqual(mixed.count("source=/dns.conf,target=/etc/resolv.conf"), 2)
        self.assertLess(mixed.index("npm ci"), mixed.index("pip install"))
        self.assertLess(mixed.index("pip install"), mixed.index("ENV ORDEXA_NODE_MODULES"))


class PackageFileTests(Base):

    def test_package_json_must_be_a_valid_json_object(self):
        self.assertEqual(container.package_object("package.json", PKG), json.loads(PKG))
        for text, word in (("{broken", "not valid JSON"), ("[]", "JSON object"), ("null", "JSON object"),
                           ('{"x": NaN}', "not valid JSON")):
            with self.assertRaises(Invalid) as caught:
                container.package_object("package.json", text)
            self.assertIn(word, str(caught.exception))

    def test_package_files_requires_both_valid_utf8_and_object(self):
        work, request = self.bundle({"package.json": PKG, "package-lock.json": LOCK})
        tools = {"git": GIT}
        self.assertEqual(container._package_files(tools, work, request), (PKG, LOCK))
        self.assertEqual(container._bundle_file(tools, work, request, "package.json", strict=True), PKG)
        self.assertIsNone(container._bundle_file(tools, work, request, "missing.json", strict=True))
        work, request = self.bundle({"package.json": PKG}, "pkg-only")
        self.assertIsNone(container._package_files(tools, work, request))
        work, request = self.bundle({"package-lock.json": LOCK}, "lock-only")
        with self.assertRaises(Invalid) as caught:
            container._package_files(tools, work, request)
        self.assertIn("without package.json", str(caught.exception))
        work, request = self.bundle({"package.json": "{bad", "package-lock.json": LOCK}, "bad-json")
        with self.assertRaises(Invalid) as caught:
            container._package_files(tools, work, request)
        self.assertIn("package.json is not valid JSON", str(caught.exception))
        work, request = self.bundle({"package.json": "[]", "package-lock.json": LOCK}, "array-json")
        with self.assertRaises(Invalid) as caught:
            container._package_files(tools, work, request)
        self.assertIn("package.json must be a JSON object", str(caught.exception))
        work, request = self.bundle({"package.json": PKG, "package-lock.json": "{} oops"}, "bad-lock")
        with self.assertRaises(Invalid) as caught:
            container._package_files(tools, work, request)
        self.assertIn("package-lock.json is not valid JSON", str(caught.exception))
        work, request = self.bundle({"package.json": PKG, "package-lock.json": "[]"}, "array-lock")
        with self.assertRaises(Invalid) as caught:
            container._package_files(tools, work, request)
        self.assertIn("package-lock.json must be a JSON object", str(caught.exception))

    def test_package_files_utf8_and_8mib_cap(self):
        self.assertEqual(container.PACKAGE_CAP, 8 * 2 ** 20)
        repo = self.tmp / "utf8"
        repo.mkdir()
        (repo / "package.json").write_bytes(b'{"name": "\xff"}')
        self.write(repo, "package-lock.json", LOCK)
        git(repo, "init", "-q")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "utf8")
        work = self.tmp / "utf8-work"
        work.mkdir()
        request = protocol.request(str(repo), "task", "T-0001", git(repo, "rev-parse", "HEAD"), queue=str(work))
        with self.assertRaises(Invalid) as caught:
            container._package_files({"git": GIT}, work, request)
        self.assertIn("package.json is not valid UTF-8", str(caught.exception))
        with mock.patch.object(container, "PACKAGE_CAP", 16):
            work, request = self.bundle({"package.json": PKG, "package-lock.json": LOCK}, "over-cap")
            with self.assertRaises(Invalid) as caught:
                container._package_files({"git": GIT}, work, request)
            self.assertIn("is over 16 bytes", str(caught.exception))
        big = '{"name": "' + "a" * (8 * 2 ** 20) + '"}\n'
        work, request = self.bundle({"package.json": big, "package-lock.json": LOCK}, "really-over-cap")
        with self.assertRaises(Invalid) as caught:
            container._package_files({"git": GIT}, work, request)
        self.assertIn("package.json is over {} bytes".format(8 * 2 ** 20), str(caught.exception))
        work, request = self.bundle({"package.json": PKG, "package-lock.json": LOCK}, "utf8-fine")
        self.assertEqual(container._package_files({"git": GIT}, work, request), (PKG, LOCK))

    def test_requirements_and_node_rules_are_independent(self):
        base_tools = {"git": GIT, "base_image": "ordexa-verifier-base:abc"}
        work, request = self.bundle({"package.json": PKG}, "no-lock-with-req")
        # package.json without a lock keeps the old behavior: no Node image, base returned.
        self.assertEqual(container._project_image(None, base_tools, work, request),
                         "ordexa-verifier-base:abc")
        work, request = self.bundle({"requirements.txt": "-e git+https://x/y\n"}, "bad-req")
        with self.assertRaises(Invalid) as caught:
            container._project_image(None, base_tools, work, request)
        self.assertIn("requirements.txt: unsafe or unsupported line", str(caught.exception))
        work, request = self.bundle({"requirements.txt": "# only comment\n"}, "empty-req")
        self.assertEqual(container._project_image(None, base_tools, work, request),
                         "ordexa-verifier-base:abc")


class ProjectImageDigestTests(Base):

    def test_requirements_only_keeps_old_formula_and_node_changes_it(self):
        base = "ordexa-verifier-base:abc123"
        text = "# pinned\nsix==1.16.0\n"
        lines = container.requirements_lines(text)
        old = "ordexa-verifier-proj-" + sha12(base + "\n" + text)
        self.assertEqual(container.project_image_name(base, text, lines, None), old)
        node = (PKG, LOCK)
        node_name = container.project_image_name(base, text, lines, node)
        self.assertNotEqual(node_name, old)
        self.assertRegex(node_name, r"^ordexa-verifier-proj-[0-9a-f]{12}$")
        self.assertEqual(node_name, container.project_image_name(base, text, lines, node))
        self.assertNotEqual(node_name, container.project_image_name(base + "x", text, lines, node))
        self.assertNotEqual(node_name, container.project_image_name(
            base, "six==1.17.0\n", container.requirements_lines("six==1.17.0\n"), node))
        self.assertNotEqual(node_name, container.project_image_name(
            base, text, lines, (PKG.replace("1.0.0", "1.0.1"), LOCK)))
        self.assertNotEqual(node_name, container.project_image_name(
            base, text, lines, (PKG, LOCK.replace("3", "2"))))
        self.assertEqual(node_name, container.project_image_name(
            base, "# another comment\nsix==1.16.0\n", lines, node))
        self.assertNotEqual(node_name, container.project_image_name(base, None, [], node))


class ProjectImageBuildTests(Base):

    def fake_docker(self, state, capture, build_log):
        script = self.write(self.tmp, "fake-docker.py", '''
import json, os, shutil, sys
STATE, CAPTURE, BUILD_LOG = {state!r}, {capture!r}, {log!r}
args = sys.argv[1:]
if args[:2] == ["image", "inspect"]:
    if os.path.exists(STATE):
        print("sha256:" + "a" * 64)
        sys.exit(0)
    sys.exit(1)
if args[:1] == ["build"]:
    with open(BUILD_LOG, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(args) + "\\n")
    context = args[-1]
    dockerfile = args[args.index("-f") + 1]
    os.makedirs(CAPTURE, exist_ok=True)
    shutil.copy2(dockerfile, CAPTURE)
    for name in sorted(os.listdir(context)):
        if name != os.path.basename(dockerfile):
            shutil.copy2(os.path.join(context, name), CAPTURE)
    open(STATE, "w").write("built")
    sys.exit(0)
sys.exit(2)
'''.format(state=str(state), capture=str(capture), log=str(build_log)), mode=0o755)
        return [sys.executable, str(script)]

    def run_build(self, files, name):
        work, request = self.bundle(files, name)
        docker = self.fake_docker(self.tmp / (name + ".state"), self.tmp / (name + ".ctx"),
                                  self.tmp / (name + ".log"))
        tools = {"git": GIT, "base_image": "base:sha", "docker": docker}
        p = type("P", (), {"tools": self.tmp / (name + ".tools.json")})()
        p.tools.write_text("{}\n", "utf-8")
        inode = container._project_image(p, tools, work, request)
        built = container._project_image(p, tools, work, request)
        self.assertEqual(inode, built)
        self.assertEqual(p.tools, self.tmp / (name + ".tools.json"))
        recorded = json.loads(p.tools.read_text("utf-8"))
        self.assertEqual(recorded["images"][inode], "sha256:" + "a" * 64)
        lines = (self.tmp / (name + ".log")).read_text("utf-8").splitlines()
        return inode, lines, self.tmp / (name + ".ctx")

    def test_node_only_mixed_and_python_only_build_contexts_and_cache(self):
        node_name, log, ctx = self.run_build(
            {"package.json": PKG, "package-lock.json": LOCK}, "node-only")
        self.assertEqual(node_name, container.project_image_name("base:sha", None, [], (PKG, LOCK)))
        self.assertEqual(len(log), 1)
        self.assertIn('"BUILD_DNS=1.1.1.1 8.8.8.8"', log[0])
        self.assertEqual(sorted(os.listdir(str(ctx))),
                         ["Dockerfile.proj", "package-lock.json", "package.json"])
        self.assertIn("npm ci --ignore-scripts", (ctx / "Dockerfile.proj").read_text("utf-8"))
        mixed_name, log, ctx = self.run_build(
            {"package.json": PKG, "package-lock.json": LOCK, "requirements.txt": "six==1.16.0\n"}, "mixed")
        self.assertEqual(mixed_name, container.project_image_name(
            "base:sha", "six==1.16.0\n", ["six==1.16.0"], (PKG, LOCK)))
        self.assertEqual(len(log), 1)
        self.assertEqual(sorted(os.listdir(str(ctx))),
                         ["Dockerfile.proj", "package-lock.json", "package.json", "requirements.txt"])
        text = (ctx / "Dockerfile.proj").read_text("utf-8")
        self.assertIn("npm ci", text)
        self.assertIn("pip install", text)
        py_name, log, ctx = self.run_build({"requirements.txt": "six==1.16.0\n"}, "python-only")
        self.assertEqual(py_name, "ordexa-verifier-proj-" + sha12("base:sha\n" + "six==1.16.0\n"))
        self.assertEqual(sorted(os.listdir(str(ctx))), ["Dockerfile.proj", "requirements.txt"])
        self.assertNotIn("npm ci", (ctx / "Dockerfile.proj").read_text("utf-8"))


class RunnerNodeModulesTests(Base):

    def project(self, name="project", node_modules=True):
        root = self.tmp / name
        root.mkdir()
        if node_modules:
            marker = self.write(root, "node_modules/pkg/marker.txt", "keep " + name)
            self.write(root, "node_modules/.bin/tool", "#!/bin/sh\necho tool\n", mode=0o755)
            return root, marker
        return root, None

    def test_link_prefers_env_skips_existing_and_cleans_without_following(self):
        root, marker = self.project()
        other = self.tmp / "other_modules"
        self.write(other, "pkg/marker.txt", "other")
        checkout = self.tmp / "checkout"
        checkout.mkdir()
        with mock.patch.dict(os.environ, {"ORDEXA_NODE_MODULES": str(other)}, clear=False):
            link = runner.link_node_modules(root, checkout)
            self.assertEqual(link, str(checkout / "node_modules"))
            self.assertTrue((checkout / "node_modules").is_symlink())
            self.assertEqual(os.path.realpath(str(checkout / "node_modules")), os.path.realpath(str(other)))
            self.assertIsNone(runner.link_node_modules(root, checkout))
        self.assertTrue(checkout.joinpath("node_modules").is_symlink())
        self.assertEqual(os.path.realpath(str(checkout / "node_modules")), os.path.realpath(str(other)))
        # existing target is never replaced, whether a directory, file or symlink
        for kind in ("dir", "file", "link"):
            target = self.tmp / ("existing-" + kind)
            target.mkdir()
            if kind == "dir":
                (target / "node_modules").mkdir()
                (target / "node_modules" / "keep").write_text("yes")
            elif kind == "file":
                (target / "node_modules").write_text("yes")
            else:
                os.symlink(str(other), str(target / "node_modules"))
            self.assertIsNone(runner.link_node_modules(root, target))
    # cleanup of a symlink-containing checkout keeps its target

    def test_rmtree_cleanup_does_not_follow_node_modules_symlink(self):
        root, marker = self.project("owner")
        checkout = self.tmp / "checkout-rm"
        checkout.mkdir()
        self.assertTrue(runner.link_node_modules(root, checkout))
        self.assertTrue((checkout / "node_modules/pkg/marker.txt").is_file())
        shutil.rmtree(str(checkout))
        self.assertFalse(checkout.exists())
        self.assertTrue(marker.is_file())
        self.assertEqual(marker.read_text("utf-8"), "keep owner")

    def test_env_source_missing_is_ignored_and_missing_root_gives_no_link(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        target = self.tmp / "target"
        target.mkdir()
        with mock.patch.dict(os.environ, {"ORDEXA_NODE_MODULES": str(self.tmp / "absent")}, clear=False):
            self.assertIsNone(runner.link_node_modules(empty, target))
        self.assertFalse(os.path.lexists(str(target / "node_modules")))
        self.assertIsNone(runner.link_node_modules(self.tmp / "no-root", target))

    def test_resolve_executable_through_node_modules_symlink_and_real_path(self):
        root, _marker = self.project("resolve-root")
        deps = root / "node_modules"
        tool = self.write(deps, "pkgs/tool.js", "#!/bin/sh\necho hi\n", mode=0o755)
        os.chmod(str(deps), 0o755)
        outside = self.write(self.tmp, "outside/evil.sh", "#!/bin/sh\necho no\n", mode=0o755)
        outside_link = self.write(deps, ".bin/evil", "", mode=0o755)
        outside_link.unlink()
        os.symlink(str(outside), str(outside_link))
        (deps / ".bin").mkdir(exist_ok=True)
        (deps / ".bin" / "tool").unlink()
        bin_link = deps / ".bin" / "tool"
        bin_link.symlink_to("../pkgs/tool.js")
        self.assertEqual(runner.resolve_executable(root, "./node_modules/.bin/tool"),
                         os.path.realpath(str(tool)))
        self.assertIsNone(runner.resolve_executable(root, "./node_modules/.bin/evil"))
        self.assertIsNone(runner.resolve_executable(root, "../outside/evil.sh"))
        checkout = self.tmp / "resolve-checkout"
        checkout.mkdir()
        self.assertTrue(runner.link_node_modules(root, checkout))
        with mock.patch.dict(os.environ, {"ORDEXA_NODE_MODULES": str(deps)}, clear=False):
            self.assertEqual(runner.resolve_executable(checkout, "./node_modules/.bin/tool"),
                             os.path.realpath(str(tool)))
        other = self.tmp / "resolve-other"
        self.write(other, ".bin/tool", "#!/bin/sh\n", mode=0o755)
        with mock.patch.dict(os.environ, {"ORDEXA_NODE_MODULES": str(other)}, clear=False):
            self.assertEqual(runner.resolve_executable(self.tmp / "no-modules", "./node_modules/.bin/tool"),
                             os.path.realpath(str(other / ".bin/tool")))

    def test_junit_runner_creates_symlink_runs_bin_and_cleans_safely(self):
        root, marker = self.project("runner-root")
        script = self.write(root, "node_modules/.bin/junit-tool", '''#!{}
import os, sys
link = os.path.join(os.getcwd(), "node_modules")
if not os.path.islink(link):
    open(sys.argv[1], "w").write('<testsuite><testcase classname="c" name="no-link"/></testsuite>')
else:
    open(sys.argv[1], "w").write(
        '<testsuite><testcase classname="c" name="ok [SC-0001]"/></testsuite>')
'''.format(sys.executable), mode=0o755)
        link_bin = root / "node_modules" / ".bin" / "junit-tool"
        self.assertTrue(os.path.isfile(str(link_bin)))
        checkout = self.tmp / "co"
        checkout.mkdir()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ORDEXA_NODE_MODULES", None)
            run = runner.JunitRunner(root, {"runner": "junit", "junit": {
                "command": ["./node_modules/.bin/junit-tool", "{report}"], "timeout": 20}})
            report, argv, _raw, _code = run.invoke(str(checkout))
        self.assertEqual(report["by_token"]["SC_0001"]["status"], "passed")
        self.assertEqual(argv[0], os.path.realpath(str(script)))
        self.assertTrue((checkout / "node_modules").is_symlink())
        self.assertEqual(os.path.realpath(str(checkout / "node_modules")),
                         os.path.realpath(str(root / "node_modules")))
        self.assertEqual(run.fingerprint()["executable"], os.path.realpath(str(script)))
        shutil.rmtree(str(checkout))
        self.assertFalse(checkout.exists())
        self.assertTrue(marker.is_file())
        self.assertTrue(script.is_file())

    def test_junit_runner_env_priority_existing_target_and_symlink_failure(self):
        root, _marker = self.project("env-root")
        deps = self.tmp / "env-deps"
        tool = self.write(deps, ".bin/tool", '''#!{}
import sys
open(sys.argv[1], "w").write('<testsuite><testcase classname="c" name="ok [SC-0001]"/></testsuite>')
'''.format(sys.executable), mode=0o755)
        self.assertTrue(os.path.isfile(str(tool)))
        checkout = self.tmp / "co-env"
        checkout.mkdir()
        cfg = {"runner": "junit", "junit": {"command": ["./node_modules/.bin/tool", "{report}"], "timeout": 20}}
        with mock.patch.dict(os.environ, {"ORDEXA_NODE_MODULES": str(deps)}, clear=False):
            report, argv, _raw, _code = runner.JunitRunner(root, cfg).invoke(str(checkout))
            self.assertEqual(report["by_token"]["SC_0001"]["status"], "passed")
            self.assertEqual(argv[0], os.path.realpath(str(tool)))
            self.assertEqual(os.path.realpath(str(checkout / "node_modules")), os.path.realpath(str(deps)))
        existing = self.tmp / "co-existing"
        existing.mkdir()
        self.write(existing, "node_modules/keep.txt", "mine")
        abs_cfg = {"runner": "junit", "junit": {"command": [sys.executable, str(tool), "{report}"],
                                                "timeout": 20}}
        with mock.patch.dict(os.environ, {"ORDEXA_NODE_MODULES": str(deps)}, clear=False):
            report, _argv, _raw, _code = runner.JunitRunner(root, abs_cfg).invoke(str(existing))
        self.assertEqual(report["by_token"]["SC_0001"]["status"], "passed")
        self.assertFalse((existing / "node_modules").is_symlink())
        self.assertEqual((existing / "node_modules" / "keep.txt").read_text("utf-8"), "mine")
        # a symlink failure is not reported as a runner error; the command's own result still stands
        plain = self.tmp / "co-fail-link"
        plain.mkdir()
        py = self.write(self.tmp, "ok_runner.py", '''
import sys
open(sys.argv[1], "w", encoding="utf-8").write(
    '<testsuite><testcase classname="c" name="ok [SC-0001]"/></testsuite>')
''')
        with mock.patch.object(runner.os, "symlink", side_effect=OSError("no symlink")):
            with mock.patch.dict(os.environ, {"ORDEXA_NODE_MODULES": str(deps)}, clear=False):
                report, _argv, _raw, _code = runner.JunitRunner(
                    root, {"runner": "junit", "junit": {"command": [sys.executable, str(py), "{report}"],
                                                        "timeout": 20}}).invoke(str(plain))
        self.assertEqual(report["by_token"]["SC_0001"]["status"], "passed")
        self.assertFalse(os.path.lexists(str(plain / "node_modules")))
        missing = self.tmp / "co-missing"
        missing.mkdir()
        silent = self.write(self.tmp, "silent.py", "import sys\nprint('boom', file=sys.stderr)\nraise SystemExit(7)\n")
        with mock.patch.object(runner.os, "symlink", side_effect=OSError("no symlink")):
            with mock.patch.dict(os.environ, {"ORDEXA_NODE_MODULES": str(deps)}, clear=False):
                run = runner.JunitRunner(root, {"runner": "junit", "junit": {
                    "command": [sys.executable, str(silent), "{report}"], "timeout": 20}})
                with self.assertRaises(Exception) as caught:
                    run.invoke(str(missing))
        self.assertIn("wrote no report", caught.exception.findings[0].message)
        self.assertIn("(exit 7)", caught.exception.findings[0].message)

    def test_canary_temp_dir_has_node_modules_symlink_and_target_survives(self):
        root, marker = self.project("canary-root")
        capture = self.tmp / "canary-info.json"
        canary = self.write(root, "node_modules/.bin/canary-tool", '''#!{}
import json, os, sys
link = os.path.join(os.getcwd(), "node_modules")
info = {{"link": os.path.islink(link), "target": os.path.realpath(link) if os.path.exists(link) else None}}
with open({capture!r}, "w", encoding="utf-8") as handle:
    json.dump(info, handle)
open(sys.argv[1], "w", encoding="utf-8").write(
    '<testsuite><testcase classname="c" name="canary">'
    '<failure message="x" type="AssertionError"/></testcase></testsuite>')
'''.format(sys.executable, capture=str(capture)), mode=0o755)
        ok = self.write(self.tmp, "ok.py", '''
import sys
open(sys.argv[1], "w", encoding="utf-8").write(
    '<testsuite><testcase classname="c" name="ok [SC-0001]"/></testsuite>')
''')
        cfg = {"runner": "junit", "junit": {"command": [sys.executable, str(ok), "{report}"],
                                            "canary": {"command": ["./node_modules/.bin/canary-tool", "{report}"]},
                                            "timeout": 20}}
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ORDEXA_NODE_MODULES", None)
            result = runner.JunitRunner(root, cfg).canary()
        self.assertTrue(result["ok"], result)
        info = json.loads(capture.read_text("utf-8"))
        self.assertTrue(info["link"])
        self.assertEqual(info["target"], os.path.realpath(str(root / "node_modules")))
        self.assertTrue(marker.is_file())


NODE_JUNIT = '''import fs from "node:fs";
import path from "node:path";
const report = process.argv[2];
const issues = [];
const link = path.join(process.cwd(), "node_modules");
if (!fs.lstatSync(link).isSymbolicLink()) issues.push("cwd node_modules is not a symlink");
const deps = process.env.ORDEXA_NODE_MODULES;
if (!deps || fs.realpathSync(link) !== fs.realpathSync(deps)) issues.push("node_modules target mismatch");
if (!fs.existsSync(path.join(link, ".bin", "canary-tool"))) issues.push("node_modules .bin missing");
const body = issues.length
  ? `<failure message="${issues.join("; ")}" type="AssertionError">${issues.join("; ")}</failure>`
  : "";
fs.writeFileSync(report,
  `<testsuite name="node"><testcase classname="node" name="adds [SC-0001]">${body}</testcase></testsuite>`);
'''


@unittest.skipUnless(HOST_NODE, "NOT_RUN: node is not in PATH")
class JobNodeModulesTests(Base):

    def canary_script(self):
        return '''#!{}
import json, os, sys
report, marker = sys.argv[1], sys.argv[2]
probe = os.path.dirname(os.path.dirname(marker))
deps = os.environ.get("ORDEXA_NODE_MODULES")
cwd_link = os.path.join(os.getcwd(), "node_modules")
probe_link = os.path.join(probe, "node_modules")
info = {{
    "cwd_link": os.path.islink(cwd_link),
    "cwd_target": os.path.realpath(cwd_link) if os.path.exists(cwd_link) else None,
    "probe_link": os.path.islink(probe_link),
    "probe_target": os.path.realpath(probe_link) if os.path.exists(probe_link) else None,
    "deps": os.path.realpath(deps) if deps else None,
    "marker": os.path.isfile(marker),
}}
with open({capture!r}, "w", encoding="utf-8") as handle:
    json.dump(info, handle)
open(report, "w", encoding="utf-8").write(
    '<testsuite><testcase classname="canary" name="canary">'
    '<failure message="canary" type="AssertionError"/></testcase></testsuite>')
'''.format(sys.executable, capture=str(self.tmp / "probe-info.json"))

    def make_repo(self):
        deps = self.tmp / "host-modules"
        self.write(deps, "tools/canary.py", self.canary_script(), mode=0o755)
        (deps / ".bin").mkdir()
        os.symlink("../tools/canary.py", str(deps / ".bin" / "canary-tool"))
        files = {
            ".ordexa/config.json": json.dumps({
                "schema": "ordexa/config@1", "runner": "junit", "junit": {
                    "command": ["node", "tests/node_junit.mjs", "{report}"],
                    "canary": {"command": ["./node_modules/.bin/canary-tool", "{report}", "tests/probe_marker.txt"]},
                    "timeout": 30}}),
            ".ordexa/ledger/project/requirement.jsonl": '{"id":"R-0001","statement":"adds","priority":"MUST"}\n',
            ".ordexa/ledger/project/scenario.jsonl":
                '{"id":"SC-0001","token":"SC_0001","requirement":"R-0001"}\n',
            ".ordexa/ledger/project/task.jsonl":
                '{"id":"T-0001","scenarios":["SC-0001"],"write_scope":["src/"]}\n',
            "tests/node_junit.mjs": NODE_JUNIT,
            "tests/probe_marker.txt": "probe\n",
        }
        repo = self.tmp / "host-repo"
        repo.mkdir()
        for rel, text in files.items():
            self.write(repo, rel, text)
        git(repo, "init", "-q")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "node")
        head = git(repo, "rev-parse", "HEAD")
        work = self.tmp / "host-work"
        work.mkdir()
        request = protocol.request(str(repo), "task", "T-0001", head, queue=str(work))
        return work, request, deps

    def test_job_probe_and_run_checkouts_expose_node_modules(self):
        work, request, deps = self.make_repo()
        tools = {"git": GIT, "python": sys.executable, "shadow": []}
        with mock.patch.dict(os.environ, {"ORDEXA_NODE_MODULES": str(deps)}, clear=False):
            message = jobs.job(None, str(work), request, tools)
        self.assertNotIn("error", message, message)
        self.assertTrue(message["canary"]["ok"], message["canary"])
        self.assertEqual(message["env"]["runner"], "junit")
        self.assertTrue(message["env"]["executable"])
        self.assertEqual(message["report"]["SC_0001"]["runs"], ["passed", "passed", "passed"])
        self.assertEqual(message["report"]["SC_0001"]["nodes"], ["junit::node::adds [SC-0001]"])
        info = json.loads((self.tmp / "probe-info.json").read_text("utf-8"))
        expected = os.path.realpath(str(deps))
        self.assertTrue(info["marker"], info)
        self.assertTrue(info["cwd_link"], info)
        self.assertEqual(info["cwd_target"], expected)
        self.assertTrue(info["probe_link"], info)
        self.assertEqual(info["probe_target"], expected)
        self.assertEqual(info["deps"], expected)
        self.assertIn("tests/node_junit.mjs", message["result_files"])
        self.assertTrue((deps / "tools" / "canary.py").is_file())


if __name__ == "__main__":
    unittest.main()
