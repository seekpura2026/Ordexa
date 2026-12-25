"""两套网页模板的 deploy.json：健康检查没建表就回 503、登录要短信验证码，部署演练也要走得通。

要 Docker（见 tests/README.md）。
"""
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "unit"))
import context  # noqa: E402,F401
from base import Project  # noqa: E402
from release import Rehearsal  # noqa: E402
from runner import free_port, release  # noqa: E402
from support import Case, REPO, git, write  # noqa: E402

CASES = Path(__file__).resolve().parent / "cases/deploy"
OLD, NEW = "select text from note limit 1", "select tag from note limit 1"


class Unready(Case):
    """表没建好，应用就不健康：先建表再起应用，清空以后先恢复再起应用。"""

    def commit(self, name):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", name)
        return self.project.head()

    def rehearse(self, starter, health, code=False):
        shutil.copytree(str(REPO / "starters" / starter), str(self.root), ignore=shutil.ignore_patterns("node_modules", ".next"))
        for case in ("both", starter, *(("code", f"code-{starter}") if code else ())):
            shutil.copytree(str(CASES / case), str(self.root), dirs_exist_ok=True)
        if code:  # 项目自己要改的只有这一处
            compose = (self.root / "deploy/compose.yml").read_text(encoding="utf-8")
            write(self.root, {"deploy/compose.yml": compose.replace("    environment:\n", "    environment:\n      SMS_URL: ${SMS_URL:?}\n      SMS_KEY: ${SMS_KEY:?}\n", 1)})
        git(self.root, "init", "-q")
        self.project = Project(self.root)
        before = self.commit("旧版")
        # 新版的健康检查要新的一列：升级也得先改表
        good = (self.root / health).read_text(encoding="utf-8")
        self.assertIn(OLD, good)
        write(self.root, {health: good.replace(OLD, NEW), "migrations/002-tag.sql": "alter table note add tag text not null default '';\n"})
        self.commit("新版")
        package = mock.Mock(**{"plan.return_value": [], "operations.return_value": {}, "tasks.return_value": {},
                               "deploy.return_value": json.loads((self.root / "deploy.json").read_text(encoding="utf-8"))})
        state = mock.Mock(package=package, **{"previous_start.return_value": {"commit": before, "name": "旧版", "what": "S-1"}})
        rehearsal = Rehearsal(self.project, state, self.project.new_dir("rehearse"))
        try:
            rehearsal.run()
        finally:
            rehearsal.clean()
        self.assertEqual(rehearsal.notes, [])
        left = [self.sh(f"docker {what} --filter {{}}={rehearsal.name}*".format(how)) for what, how in (("ps -aq", "name"), ("images -q", "reference"))]
        self.assertEqual(left, ["", ""], "假服务的容器和镜像也要收走")
        ran = {row["name"].split("-", 1)[1] for row in rehearsal.recorder.rows}
        self.assertEqual(ran, set(package.deploy()["steps"]), "每一步都要真的跑过")

    def sh(self, command, ok=True, **env):
        clean = {k: v for k, v in os.environ.items() if k not in ("SMS_URL", "SMS_KEY")}
        done = subprocess.run(command, shell=True, cwd=str(self.root), env={**clean, **env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertEqual(done.returncode == 0, ok, done.stdout)
        return done.stdout

    def for_real(self):
        """正式部署只用 compose.sh：没给短信的地址、密钥就起不来，给了就只有给的，没有假服务的。"""
        name, port = f"ordexa-dev-real-{os.getpid()}", free_port()
        compose = f"sh deploy/compose.sh {name} v1 {port}"
        self.addCleanup(release, port)
        self.sh(f"docker build -q -t {name}:v1 .")
        self.addCleanup(self.sh, f"{compose} down -v --remove-orphans && docker image rm -f {name}:v1", SMS_URL="x", SMS_KEY="x")
        self.assertIn("SMS_URL", self.sh(f"{compose} up -d", ok=False, SMS_KEY="real"))
        self.assertIn("SMS_KEY", self.sh(f"{compose} up -d", ok=False, SMS_URL="https://sms.example"))
        self.sh(f"{compose} up -d --wait db && {compose} run --rm --no-deps app node scripts/migrate.mjs && {compose} up -d --wait", SMS_URL="https://sms.example", SMS_KEY="real")
        self.assertEqual(self.sh(f"docker ps --filter label=com.docker.compose.project={name} --format '{{{{.Label \"com.docker.compose.service\"}}}}'").split(), ["app", "db"])
        inside = self.sh(f"docker exec {name}-app-1 sh -c 'env; ls scripts'")
        self.assertIn("SMS_URL=https://sms.example\n", inside)
        self.assertIn("SMS_KEY=real\n", inside)
        self.assertNotIn("it's a test", inside)
        self.assertNotIn("fakes", inside)

    def test_node_next(self):
        self.rehearse("node-next", "app/api/health/route.ts")

    def test_node_fastify_next(self):
        self.rehearse("node-fastify-next", "server/routes/notes.ts")

    def test_code_node_next(self):
        self.rehearse("node-next", "app/api/health/route.ts", code=True)
        self.for_real()

    def test_code_node_fastify_next(self):
        self.rehearse("node-fastify-next", "server/routes/notes.ts", code=True)
        self.for_real()


if __name__ == "__main__":
    unittest.main()
