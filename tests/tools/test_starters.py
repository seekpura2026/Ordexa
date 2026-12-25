"""起步模板的测试几路同时跑：各用各的网站和库；怎么停都不留下库、进程和占着的端口。

要 node、pnpm、装好的 Chromium 和 Docker（见 tests/README.md）。
"""
import http.server
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "unit"))
import context  # noqa: E402,F401
import runner  # noqa: E402
from base import Project  # noqa: E402
from runner import Recorder, run_layer  # noqa: E402
from support import Case, REPO, git, write  # noqa: E402

CASES = Path(__file__).resolve().parent / "cases/starters"
LAYERS = {"e2e": {"run": "pnpm exec playwright test", "kind": "playwright", "files": ["tests/e2e/*.spec.ts"]},
          "api": {"run": "pnpm exec vitest run --config vitest.api.ts", "kind": "vitest", "files": ["tests/api/*.test.ts"]},
          "speed": {"run": "pnpm exec vitest run --config vitest.speed.ts", "kind": "vitest", "files": ["tests/speed/*.test.ts"]}}
TOOL = """import sys
sys.path[:0] = [sys.argv[1]]
from base import Project
from runner import Recorder, run_layer
import json
project = Project(sys.argv[2])
run_layer(Recorder(project, project.new_dir("runs", "x")), "x", json.loads(sys.argv[3]), sys.argv[4:])
"""


def quiet_range(count):
    """连着几个空端口，不在 ORDEXA_PORTS 里挑：那一段同时跑的别的测试也在用，随时会被占走。"""
    while True:
        first = random.randrange(20000, 30000)
        if not any(runner.taken(p) for p in range(first, first + count)):
            return first


class Ports(unittest.TestCase):
    """工具给几个端口。"""

    def setUp(self):
        self.addCleanup(lambda: [runner.release(p) for p in list(runner.HELD)])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch("runner.port_folder", return_value=Path(folder.name))
        patch.start()
        self.addCleanup(patch.stop)

    def test_how_many(self):
        for wanted, cores, count in [("", 10, 4), ("", 6, 3), ("", 1, 1), ("2", 10, 2), ("6", 10, 6), ("0", 10, 1)]:
            with self.subTest((wanted, cores)), mock.patch.dict(os.environ, {"ORDEXA_WORKERS": wanted}), mock.patch("os.cpu_count", return_value=cores):
                self.assertEqual(runner.worker_count(Project(REPO)), count)

    def test_ports_are_never_given_twice(self):
        project = Project(REPO)
        low = quiet_range(30)
        for given in (f"{low}-{low + 29}", ""):
            with self.subTest(given), mock.patch.dict(os.environ, {"ORDEXA_PORTS": given, "ORDEXA_WORKERS": "4"}):
                envs = [runner.environment(project) for _ in range(3)]
                ports = [p for env in envs for p in env["E2E_PORTS"].split(",")]
                self.assertEqual((len(ports), len(set(ports))), (12, 12))
                self.assertTrue(all(env["E2E_PORT"] == env["E2E_PORTS"].split(",")[0] for env in envs))
                for env in envs:
                    runner.release_ports(env)
                self.assertEqual(runner.HELD, {})

    def test_narrow_range(self):
        """范围里只剩两个：不等，拿两个；放掉之后又都能拿。"""
        first = quiet_range(3)
        with mock.patch.dict(os.environ, {"ORDEXA_PORTS": f"{first}-{first + 2}", "ORDEXA_WORKERS": "4"}):
            busy = runner.free_port()
            begin = time.monotonic()
            env = runner.site_ports(4)
            self.assertLess(time.monotonic() - begin, 2)
            self.assertEqual({*env["E2E_PORTS"].split(","), str(busy)}, {str(first + n) for n in range(3)})
            runner.release_ports(env)
            self.assertEqual(list(runner.HELD), [busy])
            requests = [runner.environment(Project(REPO)) for _ in range(2)]  # 只剩两个，两份评审请求各一个
            self.assertEqual({env["E2E_PORTS"] for env in requests}, {str(first + n) for n in range(3)} - {str(busy)})

    def test_ports_in_review_requests_are_left_alone(self):
        """写进评审请求的端口，命令结束以后也先不挑；只剩它们时照样拿，过了 3 小时就不算。"""
        first, project = quiet_range(20), Project(REPO)

        def numbers(env):
            return [int(p) for p in env["E2E_PORTS"].split(",")]
        with mock.patch.dict(os.environ, {"ORDEXA_PORTS": f"{first}-{first + 19}", "ORDEXA_WORKERS": "4"}):
            requests = [runner.environment(project) for _ in range(2)]
            given = {p for env in requests for p in numbers(env)}
            self.assertEqual(len(given), 8)
            for env in requests:
                runner.release_ports(env)
            for _ in range(50):
                env = runner.site_ports(4)
                self.assertEqual((len(numbers(env)), given & {*numbers(env)}), (4, set()))
                runner.release_ports(env)
            Recorder(project, Path(runner.port_folder()) / "x")  # 工具自己跑命令，不算给出去
            self.assertEqual({p for p in range(first, first + 20) if runner.lent(p)}, given)
            others = [runner.free_port() for _ in range(12)]
            self.assertEqual(given & {*others}, set())
            begin = time.monotonic()
            env = runner.site_ports(4)
            self.assertLess(time.monotonic() - begin, 2)
            self.assertEqual((len(numbers(env)), {*numbers(env)} <= given), (4, True))
            for port in given:
                os.utime(str(runner.port_folder() / f"{port}.lent"), (time.time() - 4 * 3600,) * 2)
            self.assertFalse(any(runner.lent(p) for p in given))


class Starter(Case):
    """骨架加上一个会写库、会倒下的小页面，自己的数据库容器。"""

    def prepare(self, starter, cases=(CASES,)):
        shutil.copytree(str(REPO / "starters" / starter), str(self.root), ignore=shutil.ignore_patterns("node_modules", ".next"))
        for case in cases:
            shutil.copytree(str(case), str(self.root), dirs_exist_ok=True)
        git(self.root, "init", "-q")
        git(self.root, "commit", "-q", "--allow-empty", "-m", "x")
        name = f"ordexa-dev-starters-{os.getpid()}"
        patch = mock.patch.dict(os.environ, {"ORDEXA_COMPOSE_NAME": name, "COMPOSE_PROJECT_NAME": name, "ORDEXA_WORKERS": "2"})
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.sh, "docker compose -f compose.dev.yml down -v")
        self.sh("pnpm install --frozen-lockfile")
        self.sh("docker compose -f compose.dev.yml up -d --wait")
        self.project = Project(self.root)

    def sh(self, command):
        done = subprocess.run(command, shell=True, cwd=str(self.root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        return done.stdout

    def forget(self):
        shutil.rmtree(str(self.root / "met"), ignore_errors=True)

    def layer(self, layer, *files):
        """用工具跑。返回 (报告, 退出码, 环境变量)，顺便查有没有留下东西。"""
        self.forget()
        recorder = Recorder(self.project, self.project.new_dir("runs", "x"))
        report, code = run_layer(recorder, "x", LAYERS[layer], list(files))
        env = recorder.rows[-1]["env"]
        self.assert_clean(env["E2E_PORTS"].split(","))
        self.assertEqual(runner.HELD, {})
        return report, code, env

    def databases(self):
        names = self.sh("docker compose -f compose.dev.yml exec -T db psql -U app -d postgres -Atc 'select datname from pg_database'").split()
        return sorted(set(names) - {"app", "postgres", "template0", "template1"})

    def assert_clean(self, ports, family=(), wait=0):
        end = time.monotonic() + wait
        while True:
            left = {"库": self.databases(), "端口": [p for p in ports if runner.taken(int(p))], "进程": [p for p in family if runner.alive(p)]}
            if not any(left.values()) or time.monotonic() > end:
                break
            time.sleep(0.2)
        self.assertEqual(left, {"库": [], "端口": [], "进程": []})

    def by_hand(self, command, ports=None, **more):
        """不经过工具，直接跑。"""
        self.forget()
        env = {k: v for k, v in os.environ.items() if k not in ("E2E_PORT", "E2E_PORTS", "ORDEXA_RUN")}
        if ports:
            env.update(E2E_PORT=ports[0], E2E_PORTS=",".join(ports))
        with open(self.box / "output.txt", "w", encoding="utf-8") as stream:
            process = subprocess.Popen(command, cwd=str(self.root), env={**env, **more}, stdin=subprocess.DEVNULL,
                                       stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
        self.addCleanup(lambda: process.poll() is None and runner.stop_all(process))
        return process

    def output(self):
        return (self.box / "output.txt").read_text(encoding="utf-8")

    def ports(self, count):
        env = runner.site_ports(count)
        self.addCleanup(runner.release_ports, env)
        ports = env["E2E_PORTS"].split(",")
        self.assertEqual(len(ports), count)
        return ports

    def until_hanging(self, process):
        end = time.monotonic() + 60
        while len(list((self.root / "met").glob("hang/*"))) < 2:
            self.assertIsNone(process.poll(), self.output())
            self.assertLess(time.monotonic(), end, self.output())
            time.sleep(0.1)
        return [process.pid, *runner.descendants(process.pid)]

    def statuses(self, report):
        return {t["title"].split(" › ")[-1][:5]: t["status"] for t in report.tests}


PLAYWRIGHT = ["node", "node_modules/@playwright/test/cli.js", "test"]
VITEST = ["node", "node_modules/vitest/vitest.mjs", "run", "--config", "vitest.api.ts"]


class Together(Starter):
    """几路同时跑，各写各的。"""

    def both(self, starter):
        self.prepare(starter)
        report, code, env = self.layer("e2e", "tests/e2e/own.spec.ts")
        self.assertEqual((self.statuses(report), code, report.problems), ({"B-301": "passed", "B-302": "passed"}, 0, []), report.tests)
        self.assertEqual(len(env["E2E_PORTS"].split(",")), 2)
        report, code, _ = self.layer("e2e", "tests/e2e/cached.spec.ts")
        self.assertEqual((self.statuses(report), code, report.problems), ({"B-309": "passed", "B-310": "passed"}, 0, []), report.tests)
        report, code, _ = self.layer("api", "tests/api/same1.test.ts", "tests/api/same2.test.ts")
        self.assertEqual((self.statuses(report), code, report.problems), ({"B-311": "passed", "B-312": "passed"}, 0, []), report.tests)

    def test_node_next(self):
        self.both("node-next")

    def test_node_fastify_next(self):
        self.both("node-fastify-next")

    def test_one_port(self):
        """只给 E2E_PORT，或者范围里只剩一个：一路，照样过。"""
        self.prepare("node-next")
        port = str(quiet_range(1))
        process = self.by_hand([*PLAYWRIGHT, "alone"], E2E_PORT=port)
        self.assertEqual(process.wait(90), 0, self.output())
        self.assert_clean([port])
        with mock.patch.dict(os.environ, {"ORDEXA_PORTS": f"{port}-{port}", "ORDEXA_WORKERS": "4"}):
            report, code, env = self.layer("e2e", "tests/e2e/alone.spec.ts")
        self.assertEqual((self.statuses(report), code, env["E2E_PORTS"]), ({"B-303": "passed"}, 0, port), report.problems)


class Broken(Starter):
    """出了事：都算没过，不卡住，不留东西。"""

    def test_site_dies(self):
        self.prepare("node-fastify-next")
        report, code, _ = self.layer("e2e", "tests/e2e/crash.spec.ts")
        self.assertEqual((self.statuses(report)["B-307"], code), ("failed:error", 1), report.tests)
        report, code, _ = self.layer("e2e", "tests/e2e/late.spec.ts")
        self.assertEqual((self.statuses(report), code), ({"B-308": "passed"}, 1))
        self.assertIn("网站就自己停了", "\n".join(report.problems))

    def test_site_never_starts(self):
        self.prepare("node-next")
        page = self.root / "app/notes/page.tsx"
        good = page.read_text(encoding="utf-8")
        for files in ({"app/notes/page.tsx": "export default function ("}, {"app/notes/page.tsx": good, "migrations/002-bad.sql": "create tabel x"}):
            with self.subTest(list(files)[-1]):
                write(self.root, files)
                begin = time.monotonic()
                report, code, _ = self.layer("e2e", "tests/e2e/alone.spec.ts")
                self.assertLess(time.monotonic() - begin, 60)
                self.assertNotEqual(code, 0)
                self.assertIn("was not able to start", "\n".join(report.problems))

    def test_someone_else_on_the_port(self):
        class Old(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_):
                pass
        self.prepare("node-next")
        for place, says in ((0, "already used"), (1, "有人在用，不能拿来测")):
            with self.subTest(place):
                ports = self.ports(2)
                old = http.server.ThreadingHTTPServer(("127.0.0.1", int(ports[place])), Old)
                threading.Thread(target=old.serve_forever, daemon=True).start()
                try:
                    process = self.by_hand([*PLAYWRIGHT, "alone"], ports)
                    self.assertNotEqual(process.wait(60), 0)
                    self.assertIn(says, self.output())
                    self.assertNotIn("passed", self.output())
                    self.assert_clean([ports[1 - place]])
                finally:
                    old.shutdown()
                    old.server_close()


class Stopped(Starter):
    """中途被停掉。"""

    def stop(self, command, ports, how):
        process = self.by_hand(command, ports)
        family = self.until_hanging(process)
        self.assertTrue(self.databases())
        how(process)
        self.assertNotEqual(process.wait(20), 0)
        self.assert_clean(ports, family, wait=15)

    def test_browser(self):
        self.prepare("node-next")
        for name, how in (("超时", runner.stop_all), ("SIGTERM", lambda p: p.terminate()), ("SIGKILL", lambda p: p.kill())):
            with self.subTest(name):
                self.stop([*PLAYWRIGHT, "hang"], self.ports(2), how)

    def test_api(self):
        self.prepare("node-fastify-next")
        for name, how in (("超时", runner.stop_all), ("SIGTERM", lambda p: p.terminate())):
            with self.subTest(name):
                self.stop([*VITEST, "tests/api/hang1", "tests/api/hang2"], [], how)

    def test_tool(self):
        """停的是工具：它先把跑着的都停掉再退出。"""
        self.prepare("node-fastify-next")
        for layer, files in (("e2e", ["tests/e2e/hang.spec.ts"]), ("api", ["tests/api/hang1.test.ts", "tests/api/hang2.test.ts"])):
            with self.subTest(layer):
                command = [sys.executable, "-c", TOOL, str(REPO / "tool"), str(self.root), json.dumps(LAYERS[layer]), *files]
                usual = signal.signal(signal.SIGINT, signal.SIG_IGN)  # 就像放在后台跑：子进程一开始就忽略 SIGINT
                try:
                    self.stop(command, [], lambda p: p.terminate())
                finally:
                    signal.signal(signal.SIGINT, usual)


if __name__ == "__main__":
    unittest.main()
