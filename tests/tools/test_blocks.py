"""起步模板：两块业务各在一个分支上加，合到一起不冲突；重了名说清是哪两个文件；三个助手真的抓得到。

要 node、pnpm、装好的 Chromium 和 Docker（见 tests/README.md）。
"""
import gzip
import json
import re
import signal
import subprocess
import time
import unittest
import urllib.request
from pathlib import Path

import test_starters
from support import git, write

BLOCKS = Path(__file__).resolve().parent / "cases/blocks"
API, SPEED = ["tests/api/requests.test.ts", "tests/api/suppliers.test.ts", "tests/api/schema.test.ts"], "tests/speed/requests.test.ts"


class Blocks(test_starters.Starter):
    def begin(self, starter):
        self.starter = starter
        self.prepare(starter, [BLOCKS / "both/base", BLOCKS / starter / "base"])

    def add(self, block):
        """新建这一块的文件。返回新建了哪几个。"""
        made = []
        for source in (BLOCKS / "both" / block, BLOCKS / self.starter / block):
            for path in (p for p in source.rglob("*") if p.is_file()):
                name = path.relative_to(source).as_posix()
                self.assertFalse((self.root / name).exists(), f"{name} 已经有了：加一块不许改现成的文件")
                write(self.root, {name: path.read_text(encoding="utf-8")})
                made.append(name)
        return made

    def both(self):
        for block in ("requests", "suppliers"):
            self.add(block)

    def swap(self, name, old, new):
        path = self.root / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")
        return lambda: path.write_text(text, encoding="utf-8")

    def told(self, layer, *files):
        """跑出来没过的那几条说了什么，必须是断言失败。"""
        report, _, _ = self.layer(layer, *files)
        bad = [t for t in report.tests if t["status"] != "passed"]
        self.assertEqual({t["status"] for t in bad}, {"failed:assertion"}, (report.tests, report.problems))
        return "\n".join(t["message"] for t in bad)


class Merged(Blocks):
    """验收：两个分支各加一块，合起来没有冲突，构建和测试都过。"""

    def together(self, starter):
        self.begin(starter)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "底子")
        trunk = git(self.root, "branch", "--show-current").strip()
        for block in ("requests", "suppliers"):
            git(self.root, "checkout", "-q", "-b", block, trunk)
            self.add(block)
            git(self.root, "add", "-A")
            git(self.root, "commit", "-qm", block)
            self.assertEqual(git(self.root, "diff", "--diff-filter=a", "--name-only", trunk, block), "", "只新建，不改现成的")
        git(self.root, "checkout", "-q", trunk)
        for block in ("requests", "suppliers"):
            git(self.root, "merge", "-q", "--no-ff", "-m", block, block)
        self.sh("pnpm typecheck && pnpm lint")
        report, code, _ = self.layer("api", *API)
        self.assertEqual((set(self.statuses(report).values()), len(report.tests), code), ({"passed"}, 5, 0), report.tests)
        report, code, _ = self.layer("e2e", "tests/e2e/requests.spec.ts")  # 正式构建的网站，菜单和文案在浏览器里也读得到
        self.assertEqual((self.statuses(report), code), ({"B-403": "passed"}, 0), (report.tests, report.problems))
        self.opened()

    def opened(self):
        """open：两块的演示数据都放进去了，后台任务在跑，库的地址打印出来，拿它读得到。"""
        port = str(test_starters.quiet_range(1))
        process = self.by_hand(["node", "scripts/open.mjs"], E2E_PORT=port)
        end = time.monotonic() + 60
        while "Ctrl-C" not in self.output():
            self.assertIsNone(process.poll(), self.output())
            self.assertLess(time.monotonic(), end, self.output())
            time.sleep(0.2)
        url = next(line.split("DATABASE_URL=")[1] for line in self.output().splitlines() if "DATABASE_URL=" in line)
        rows = self.sh(f"docker compose -f compose.dev.yml exec -T db psql -U app -d {url.rsplit('/', 1)[1]} -Atc 'select item from request union all select name from supplier'").split("\n")
        self.assertEqual({r for r in rows if r}, {"A4 纸", "订书机", "晨光文具批发部"})
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as reply:
            self.assertEqual(reply.status, 200)
        while "后台任务在跑：requests.count" not in self.output():
            self.assertLess(time.monotonic(), end, self.output())
            time.sleep(0.2)
        process.send_signal(signal.SIGINT)
        self.assertEqual(process.wait(20), 0, self.output())
        self.assert_clean([port], wait=5)

    def test_node_next(self):
        self.together("node-next")

    def test_node_fastify_next(self):
        self.together("node-fastify-next")


class Twice(Blocks):
    """两块重了名：网站起不来，说清是哪两个文件。"""

    def twice(self, starter, *places):
        self.begin(starter)
        self.both()
        for folder in places:
            with self.subTest(folder):
                name = f"{folder}/zz.ts"
                write(self.root, {name: (self.root / f"{folder}/requests.ts").read_text(encoding="utf-8")})
                process = self.by_hand(["node", "scripts/open.mjs"], E2E_PORT=str(test_starters.quiet_range(1)))
                self.assertNotEqual(process.wait(90), 0)
                self.assertRegex(self.output(), rf"里有两个“[^”]+”：{folder}/requests.ts 和 {folder}/zz.ts")
                (self.root / name).unlink()

    def test_node_next(self):
        self.twice("node-next", "lib/menu", "lib/texts", "lib/permissions", "lib/jobs")

    def test_node_fastify_next(self):
        self.twice("node-fastify-next", "lib/menu", "lib/texts", "server/permissions", "server/jobs", "server/routes")

    def test_demo_data(self):
        """演示数据：重了账号、互相等、等一个没有的，都说清楚。不用开网站。"""
        self.root.mkdir()
        write(self.root, {"scripts/demo-data.mjs": (test_starters.REPO / "starters/node-next/scripts/demo-data.mjs").read_text(encoding="utf-8")})

        def load(**files):
            for old in self.root.glob("scripts/demo/*"):
                old.unlink()
            write(self.root, {f"scripts/demo/{k}.mjs": v for k, v in files.items()})
            return subprocess.run(["node", "-e", "import('./scripts/demo-data.mjs').then((m) => m.loadDemoData({})).then((a) => console.log(a.map((x) => x.login).join(' ')), (e) => console.log(e.message))"],
                                  cwd=str(self.root), stdout=subprocess.PIPE, text=True).stdout.strip()

        def part(login, after=""):
            return f"export const after = [{after}]\nexport default async ({{ accounts }}) => [{{ role: '员工', login: '{login}' + accounts.length, password: 'x' }}]\n"
        self.assertEqual(load(), "")
        self.assertEqual(load(a=part("a", "'b'"), b=part("b"), c=part("c")), "b0 a1 c2", "a 要 b 的，b 就先放")
        same = "export default async () => [{ role: '员工', login: 'lilei', password: 'x' }]\n"
        self.assertEqual(load(a=same, b=same), "演示数据里有两个账号“lilei”：scripts/demo/a.mjs 和 scripts/demo/b.mjs。改掉其中一个")
        self.assertEqual(load(a=part("a", "'b'"), b=part("b", "'a'")), "演示数据：a → b → a 互相等")
        self.assertEqual(load(a=part("a", "'z'")), "演示数据：scripts/demo/a.mjs 的 after 写了 z，没有 scripts/demo/z.mjs")
        self.assertEqual(load(a="export default async () => { throw new Error('409') }"), "演示数据：scripts/demo/a.mjs 没放成：409")


class Jobs(Blocks):
    """后台任务：到点的再多也不占光网站的连接；几个实例只有一个在做；锁断了接得上。"""

    def jobs(self, starter):
        self.begin(starter)
        report, code, _ = self.layer("api", "tests/api/jobs.test.ts")
        self.assertEqual((self.statuses(report), code, report.problems), ({"B-421": "passed", "B-422": "passed", "B-423": "passed"}, 0, []), report.tests)

    def test_node_next(self):
        self.jobs("node-next")

    def test_node_fastify_next(self):
        self.jobs("node-fastify-next")


class Helpers(Blocks):
    """tryEveryRole、比迁移、量快慢：好的过，坏的因为断言失败，话说得清。"""

    def roles(self, starter, *late):
        self.begin(starter)
        self.both()
        for name, old, new in late:
            self.swap(name, old, new)
        return self.told("api", "tests/api/requests.test.ts", "tests/api/suppliers.test.ts")

    def test_roles_node_next(self):
        """先查记录后查权限；权限表多放了一个角色；接口抛错。"""
        guard = "  const no = refuse('getRequest', who?.role)\n  if (no) return Response.json({ error: 'no' }, { status: no })\n"
        detail, last = "app/api/requests/[id]/route.ts", "  return rows[0] ?"
        text = self.roles("node-next", (detail, guard, ""), (detail, last, "  if (!rows[0]) return Response.json({}, { status: 404 })\n" + guard + last),
                          ("lib/permissions/suppliers.ts", "listSuppliers: ['行政']", "listSuppliers: ['行政', '主管']"),
                          ("app/api/suppliers/route.ts", "  if (typeof name !== 'string' || !name)", "  if (name === undefined) throw new Error('没给名字')\n  if (typeof name !== 'string' || !name)"))
        self.assertIn("有 2 处和 x-roles 不一样：\n- getRequest（GET /api/requests/{id}），没登录：要 401，得到 404。多半是先查了记录、后查角色", text)
        self.assertIn("getRequest（GET /api/requests/{id}），行政：要 403，得到 404", text)
        self.assertIn("listSuppliers（GET /api/suppliers），主管：要 403，得到 200。不该进的进去了", text)
        self.assertIn("createSupplier（POST /api/suppliers），行政：要进得去，得到 抛了错：没给名字", text)

    def test_roles_node_fastify_next(self):
        """权限放在 preHandler：Fastify 先查了参数。"""
        text = self.roles("node-fastify-next", ("server/routes/suppliers.ts", "{ onRequest: enter('createSupplier')", "{ preHandler: enter('createSupplier')"))
        self.assertIn("createSupplier（POST /api/suppliers），没登录：要 401，得到 400。多半是先读了参数、后查角色", text)
        self.assertIn("createSupplier（POST /api/suppliers），员工：要 403，得到 400", text)

    def test_schema(self):
        self.begin("node-next")
        tables, check = "migrations/001-tables.sql", "tests/api/schema.test.ts"
        cases = [((" check (quantity > 0)", ""), "- 表 request 的约束 CHECK ((quantity > 0))：合同里有，迁移出来没有"),
                 (("  phone text\n", "  phone varchar(20) not null default ''\n"), "- 表 supplier 的列 phone：合同里是 text 可以空，迁移出来是 character varying(20) 不能空 默认 ''::character varying"),
                 (("create index request_newest on request (created_at desc, id desc)", "create index other_name on request (created_at)"), "- 表 request 的索引 CREATE INDEX ON public.request USING btree (created_at)：合同里没有，迁移出来有"),
                 ((" unique,\n  phone", ",\n  phone"), "- 表 supplier 的约束 UNIQUE (name)：合同里有，迁移出来没有")]
        for (old, new), says in cases:
            with self.subTest(old):
                back = self.swap(tables, old, new)
                self.assertIn(says, self.told("api", check))
                back()
        back = self.swap(tables, "create index request_newest", "create index another_name")  # 只是名字不同
        self.assertEqual(self.statuses(self.layer("api", check)[0]), {"B-400": "passed"})
        back()
        for path in self.root.glob("migrations/*.sql"):
            path.unlink()
        text = self.told("api", check)
        self.assertIn("有 3 处不一样：\n- 表 request：合同里有，迁移出来没有", text, "一张表没建只说一句")
        self.assertEqual(self.databases(), [])

    def test_speed(self):
        """好的过，量到的数在报告里；去掉索引就不过。"""
        self.begin("node-next")
        self.both()
        self.forget()
        report, code, _ = self.layer("speed", SPEED)
        self.assertEqual((self.statuses(report), code), ({"B-404": "passed"}, 0), report.tests)
        saved = max((self.root / "construction/runs").rglob("*report.json.gz"), key=lambda p: p.stat().st_mtime)
        found = json.loads(gzip.decompress(saved.read_bytes()))["testResults"][0]["assertionResults"][0]["meta"]["speed"]
        self.assertEqual({k: found[k] for k in ("name", "rows", "people", "within")}, {"name": "申请列表", "rows": 200000, "people": 10, "within": 60})
        self.assertEqual(found["said"], f"申请列表：200,000 条，10 人同时，95% 在 {found['p95']} 毫秒以内，要求 60")
        example = re.search(r"```diff\n(.*?)```", (test_starters.REPO / "starters/README.md").read_text(encoding="utf-8"), re.S).group(1)
        write(self.box, {"slow.patch": example})
        git(self.root, "apply", str(self.box / "slow.patch"))  # 说明里给的那份补丁
        text = self.told("speed", SPEED)
        self.assertRegex(text, r"申请列表：200,000 条，10 人同时，95% 在 \d+ 毫秒以内，要求 60。量了 3 轮：\d+、\d+、\d+ 毫秒")


if __name__ == "__main__":
    unittest.main()
