"""两套网页模板的 deploy.json：健康检查没建表就回 503，部署演练也要走得通。

要 Docker（见 tests/README.md）。
"""
import json
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "unit"))
import context  # noqa: E402,F401
from base import Project  # noqa: E402
from release import Rehearsal  # noqa: E402
from support import Case, REPO, git, write  # noqa: E402

CASES = Path(__file__).resolve().parent / "cases/deploy"
OLD, NEW = "select text from note limit 1", "select tag from note limit 1"


class Unready(Case):
    """表没建好，应用就不健康：先建表再起应用，清空以后先恢复再起应用。"""

    def commit(self, name):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", name)
        return self.project.head()

    def rehearse(self, starter, health):
        shutil.copytree(str(REPO / "starters" / starter), str(self.root), ignore=shutil.ignore_patterns("node_modules", ".next"))
        for case in ("both", starter):
            shutil.copytree(str(CASES / case), str(self.root), dirs_exist_ok=True)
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
        names = [row["name"].split("-", 1)[1] for row in rehearsal.recorder.rows]
        self.assertEqual(names, "build up migrate smoke mark read restart read backup wipe restore read down "
                                "build up migrate smoke mark read build upgrade smoke read rollback smoke read stop smoke down".split())

    def test_node_next(self):
        self.rehearse("node-next", "app/api/health/route.ts")

    def test_node_fastify_next(self):
        self.rehearse("node-fastify-next", "server/routes/notes.ts")


if __name__ == "__main__":
    unittest.main()
