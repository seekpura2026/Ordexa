"""查漏：每一种漏先报出来，补上就过。出包的目录直接用工具自己的 init 建。"""
import copy
import json
import unittest
import zipfile

import context  # noqa: F401
from support import Case, behavior, card, git, make_skill, package_files, write


def full():
    """在最小包上加一页、两个接口、两张表。"""
    files = package_files()
    files["requirements.json"].append({"id": "R-002", "text": "以后再做", "source": [], "origin": "added", "scope": "later"})
    files["decisions.json"] = [{"id": "D-01", "topic": "库", "status": "written", "choice": "PG", "source": ["PRD.md:3"], "reason": "", "alternative": "", "ask": False}]
    files["explore/compare.json"] = [{"id": "X-01", "found_by": "both", "what": "库存", "class": "must", "goes_to": ["R-001"], "why": "要"}]
    files["design/system.md"], files["design/tokens.css"], files["demo/index.html"] = "白底", ":root{}", "<h1>x</h1>"
    files["design/pages/P-01.md"] = "---\nid: P-01\nroute: /items\ntitle: 库存\nroles: 员工\nrequirements: R-001\noperations: take, list\nstates: 默认, 不够\n---\n"
    op = {"x-requirements": ["R-001"], "x-caller": "page"}
    files["design/api.json"] = {"openapi": "3.1.0", "paths": {"/api/items": {
        "get": {**op, "operationId": "list", "x-tables": {"read": ["item"], "write": []}, "responses": {"200": {}}},
        "post": {**op, "operationId": "take", "x-tables": {"read": [], "write": ["item"]}, "responses": {"201": {}, "409": {}}}}}}
    files["design/data.sql"] = "create table item (id text);\n-- internal: 迁移脚本\ncreate table if not exists log (id text);\n"
    files["acceptance.json"] += [
        behavior("B-004", covers=["list:200", "take:201"]), behavior("B-005", covers=["take:409"]), behavior("B-006", layer="e2e", page="P-01"),
        behavior("B-007", layer="a11y", page="P-01", state="默认"), behavior("B-008", layer="a11y", page="P-01", state="不够")]
    files["acceptance.json"][2]["layer"] = "e2e"
    files["tasks/T-02.md"] = card("T-02", "B-002, B-003, B-004, B-005, B-006, B-007, B-008", "T-01", operations="take, list", tables="item, log", pages="P-01")
    for name in ("e2e", "a11y"):
        files["commands.json"]["test"][name] = {"run": "x", "kind": "playwright", "files": [f"tests/{name}/*.spec.ts"]}
    return files


def edit(name, change):
    """改一个 JSON 文件里的内容。"""
    def apply(files):
        files[name] = copy.deepcopy(files[name])
        change(files[name])
    return apply


def swap(name, old, new):
    def apply(files):
        assert old in files[name]
        files[name] = files[name].replace(old, new)
    return apply


def drop(name):
    return lambda files: files.update({name: None})


def op(method):
    return lambda api: api["paths"]["/api/items"][method]


def set_in(name, *path):
    """把 JSON 里 path 指的地方换成最后那个值。"""
    *keys, last, value = path

    def change(data):
        for key in keys:
            data = data[key]
        data[last] = value
    return edit(name, change)


API = ("design/api.json", "paths", "/api/items", "post")
CASES = [
    ("格式不对", set_in("acceptance.json", 3, "covers", [{"take": 201}]), "B-004 的 covers 第 1 项应该是文字"),
    ("格式不对", set_in("acceptance.json", 3, "requirements", "R-001"), "B-004 的 requirements 应该是数组"),
    ("格式不对", set_in(*API, "x-tables", {"read": "item"}), "post › x-tables 的 read 应该是数组"),
    ("格式不对", set_in("design/api.json", "paths", "x"), "paths 应该是对象"),
    ("格式不对", set_in("deploy.json", "steps", 7), "steps 应该是对象"),
    ("格式不对", set_in("deploy.json", "steps", "build", ["docker"]), "build 应该是文字"),
    ("格式不对", set_in("plan.json", "starts", 1, "units", 0, "tasks", 7), "S-1 › U-02 的 tasks 应该是数组"),
    ("格式不对", set_in("commands.json", "test", "unit", "files", "tests/*.ts"), "unit 的 files 应该是数组"),
    ("格式不对", set_in("commands.json", "open", ["node"]), "open 应该是文字"),
    ("断链", set_in("commands.json", "starter", "README.md"), "没有 README.md 这个起步模板"),
    ("断链", set_in("commands.json", "starter", "../tool"), "没有 ../tool 这个起步模板"),
    # 名字（表里的行）、怎么弄坏、应该看到的话
    ("缺文件", drop("spec.md"), "缺 spec.md"),
    ("缺文件", drop("explore/product.md"), "缺 explore/product.md"),
    ("缺文件", drop("demo/index.html"), "缺 demo/index.html"),
    ("格式不对", lambda f: f.update({"plan.json": "{坏的"}), "plan.json 读不出来"),
    ("格式不对", edit("requirements.json", lambda d: d[0].update(scope="maybe")), "只能是 in、later、out"),
    ("格式不对", edit("requirements.json", lambda d: d[1].update(id="R-001")), "用了两次"),
    ("格式不对", swap("tasks/T-02.md", "id: T-02", "id: T-20"), "和文件名对不上"),
    ("格式不对", swap("tasks/T-02.md", "risk: normal\n", ""), "表头缺 risk"),
    ("格式不对", edit("plan.json", lambda d: d["starts"].pop(0)), "第一个 START 不是 S-0"),
    ("格式不对", edit("commands.json", lambda d: d["test"].pop("a11y")), "没有用 playwright 的 a11y 层"),
    ("格式不对", edit("deploy.json", lambda d: d["steps"].pop("backup")), "backup 没有命令"),
    ("格式不对", edit("design/api.json", lambda d: op("post")(d).pop("x-caller")), "external（别的系统、部署脚本、健康检查）"),
    ("格式不对", edit("design/api.json", lambda d: op("post")(d)["x-tables"].pop("read")), "x-tables（read 和 write 都要写）"),
    ("格式不对", edit("plan.json", lambda d: d["starts"][1]["units"][0].update(id="U-01") or d["starts"][1].update(id="S-0")), "用了两次"),
    ("断链", edit("acceptance.json", lambda d: d[0].update(requirements=["R-404"])), "需求 R-404 不存在"),
    ("断链", edit("acceptance.json", lambda d: d[3].update(covers=["take:418", "list:200", "take:201"])), "返回码 418"),
    ("断链", edit("acceptance.json", lambda d: d[7].update(state="没有这个状态")), "P-01 的状态"),
    ("断链", edit("explore/compare.json", lambda d: d[0].update(goes_to=["R-009"])), "需求 R-009 不存在"),
    ("断链", swap("design/pages/P-01.md", "take, list", "take, list, gone"), "接口 gone 不存在"),
    ("断链", lambda f: (swap("tasks/T-01.md", "depends: ", "depends: T-02")(f)), "互相等"),
    ("断链", edit("plan.json", lambda d: d["starts"][0]["units"][0].update(journeys=["J-01"])), "在后面一块才做"),
    ("没归属", swap("tasks/T-02.md", "B-002, ", ""), "行为 B-002 没有任务负责"),
    ("没归属", swap("tasks/T-01.md", "behaviors: B-001", "behaviors: B-001, B-002"), "B-002 有两张卡"),
    ("没归属", swap("tasks/T-02.md", "pages: P-01", "pages: "), "页面 P-01 没有任务"),
    ("没归属", swap("tasks/T-02.md", "operations: take, list", "operations: take"), "接口 list 没有任务"),
    ("没归属", swap("tasks/T-02.md", "tables: item, log", "tables: item"), "表 log 没有任务"),
    ("没归属", swap("design/data.sql", "-- internal: 迁移脚本\n", ""), "没有接口碰表 log"),
    ("没归属", edit("plan.json", lambda d: d["starts"][1]["units"][0].update(tasks=["T-01"])), "T-02 不在计划里"),
    ("没覆盖", lambda f: (edit("requirements.json", lambda d: d[1].update(scope="in"))(f), swap("tasks/T-02.md", "R-001", "R-001, R-002")(f)), "需求 R-002 没有行为"),
    ("没覆盖", edit("acceptance.json", lambda d: d[5].pop("page")), "P-01 没有 e2e"),
    ("没覆盖", edit("acceptance.json", lambda d: d[7].update(state="默认")), "“不够”没有 a11y"),
    ("没覆盖", edit("acceptance.json", lambda d: d[4].pop("covers")), "take 没有被拒的行为"),
    ("没覆盖", edit("acceptance.json", lambda d: d[3].update(covers=["take:201"])), "list 没有成功的行为"),
    ("没覆盖", edit("acceptance.json", lambda d: d[2].pop("journey")), "旅程 J-01"),
    ("出处不对", edit("requirements.json", lambda d: d[0].update(source=["PRD.md:99"])), "行号超出了文件"),
    ("出处不对", edit("requirements.json", lambda d: d[0].update(source=["PRD.md:2"])), "是空的"),
    ("出处不对", edit("requirements.json", lambda d: d[0].update(source=["别的.md:1"])), "文件不存在"),
    ("出处不对", edit("decisions.json", lambda d: d[0].update(source=[])), "没有写出处"),
]


class Shapes(unittest.TestCase):
    """AI 会把任何位置写成任何类型：都要说“不行”，不许抛 Python 的错。"""

    def spots(self, value, path=()):
        yield path
        items = value.items() if isinstance(value, dict) else enumerate(value[:2]) if isinstance(value, list) else ()
        for key, inner in items:
            yield from self.spots(inner, path + (key,))

    def test_any_value_of_any_type(self):
        import tempfile
        from pathlib import Path
        import base
        import plan
        import state
        with tempfile.TemporaryDirectory() as folder:
            files = full()
            write(folder, {"sources/PRD.md": "库存不能是负数\n\n用 PG\n"})
            write(Path(folder) / "package", files)
            count, silent = 0, []
            for name in [n for n in files if n.endswith(".json")]:
                for path in self.spots(files[name]):
                    for new in (None, 7, "x", [], {}, [7], {"x": 7}, True):
                        data = [copy.deepcopy(files[name])]
                        at = data
                        for key in (0, *path)[:-1]:
                            at = at[key]
                        at[(0, *path)[-1]] = new
                        write(Path(folder) / "package", {name: data[0]})
                        count += 1
                        with self.subTest(name, path=path, new=new):
                            pack = plan.Package(base.Project(folder))
                            pack.check(8)
                            state.State(base.Project(folder))
                            if new == {"x": 7} and not pack.problems:
                                silent.append((name, path))
                write(Path(folder) / "package", {name: files[name]})
            self.assertGreater(count, 1000)
            # 只有返回码的说明不归工具管，写什么都行
            self.assertEqual([s for s in silent if "responses" not in s[1]], [])


class Init(Case):
    def init(self, root, **more):
        write(self.box / "资 料", {"PRD.md": "x\n"})
        self.skill = make_skill(self.box / "技 能")
        return self.ordexa("init", str(self.box / "资 料/PRD.md"), "--root", str(root), tool=self.skill / "tool/ordexa.py", **more)

    def test_used_directory_is_left_alone(self):
        root = self.box / "旧仓库"
        write(root, {".gitignore": "dist/\nsecret-notes/\n", "dist/a.js": "x", "secret-notes/a.txt": "x", "README.md": "旧"})
        git(root, "init", "-q")
        git(root, "add", "-A")
        git(root, "commit", "-qm", "旧的")
        write(root, {"README.md": "没提交的改动"})
        before = git(root, "log", "--oneline"), git(root, "status", "--porcelain")
        self.init(root, ok=2, says=["不是空的", "--root <一个新的空目录>"])
        self.assertEqual((git(root, "log", "--oneline"), git(root, "status", "--porcelain")), before)
        self.assertEqual((root / ".gitignore").read_text(), "dist/\nsecret-notes/\n")
        self.assertFalse((root / "sources").exists())

    def test_empty_repository_is_fine_and_only_own_files_are_committed(self):
        root = self.box / "空仓库"
        write(root, {".DS_Store": "x", "手放的.txt": "x"})
        git(root, "init", "-q")
        git(root, "add", "手放的.txt")
        (root / "手放的.txt").unlink()
        self.init(root)
        self.assertEqual({n.split("/")[0] for n in git(root, "-c", "core.quotepath=off", "ls-tree", "-r", "--name-only", "HEAD").split()}, {".gitignore", "sources", "construction"})


class Checks(Case):
    def test_starter_travels_with_the_package(self):
        self.planning()
        files = full()
        files["commands.json"]["starter"] = "node-next"
        self.packed(files)
        self.plan("pack")
        archive, = self.root.glob("*.zip")
        with zipfile.ZipFile(archive) as stream:
            stream.extractall(str(self.box / "包"))
        starter = self.box / "包/package/starter"
        self.assertTrue((starter / ".gitignore").is_file() and (starter / "tests/support/axe.ts").is_file())
        self.assertFalse((starter / "commands.json").exists() or (starter / "deploy.json").exists())
        self.assertIn("starter/.gitignore", json.loads((self.box / "包/package/MANIFEST.json").read_text(encoding="utf-8"))["files"])
        tool = self.box / "包/package/tool/ordexa.py"
        self.ordexa("check", tool=tool)
        for name in ("work.py", "reports.py"):
            self.assertNotIn("starters", (tool.parent / name).read_text(encoding="utf-8"), "施工方手里没有 starters/")

    def fill(self, files):
        for path in sorted((self.root / "package").rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        write(self.root / "package", {k: v for k, v in files.items() if v is not None})

    def planning(self):
        self.skill = self.box / "技 能"
        if not self.skill.exists():
            make_skill(self.skill)
        write(self.box / "资 料", {"PRD.md": "库存不能是负数\n\n用 PG\n"})
        self.tool = self.skill / "tool/ordexa.py"
        self.plan = lambda *a, **k: self.ordexa("--root", str(self.root), *a, tool=self.tool, **k)
        self.plan("init", str(self.box / "资 料"))

    def test_every_gap(self):
        self.planning()
        self.fill(full())
        self.assertNotIn("提醒：像没写完", self.plan("check", "8"))
        for name, spoil, says in CASES:
            with self.subTest(says):
                files = full()
                spoil(files)
                self.fill(files)
                self.plan("check", "8", ok=1, says=[f"（{name}）", says])
        self.fill(full())
        self.plan("check", "8")

    def test_only_looks_as_far_as_the_step(self):
        self.planning()
        self.plan("check", ok=1, says="缺 decisions.json")
        write(self.root / "package", {"decisions.json": []})
        self.plan("check", says="查到第 1 步")
        self.plan("check", ok=1, says="缺 explore/product.md")

    def test_reminders_do_not_block(self):
        self.planning()
        files = full()
        files["spec.md"] = "待定：上限\n"
        files["acceptance.json"] += [behavior(f"B-0{n}") for n in range(20, 30)]
        files["spec.md"] = "待定：上限\n以后再说：采购\n"
        files["acceptance.json"] += [behavior(f"B-0{n}", layer="a11y", page="P-01", state="默认") for n in range(40, 50)]
        few, a11y = [", ".join(f"B-0{n}" for n in numbers) for numbers in (range(20, 30), range(40, 50))]
        files["tasks/T-01.md"] = card("T-01", f"B-001, {few}, {a11y}", pages="P-01")
        self.fill(files)
        said = self.plan("check", "8", says="提醒：像没写完：package/spec.md:1")
        self.assertNotIn("超过 12 条", said, "a11y 不算")
        self.assertNotIn("采购", said, "“以后再说”是决定，不是没写完")
        files["acceptance.json"] += [behavior("B-030"), behavior("B-031")]
        files["tasks/T-01.md"] = card("T-01", f"B-001, {few}, B-030, B-031", pages="P-01")
        files["acceptance.json"] = [b for b in files["acceptance.json"] if not "B-040" <= b["id"] <= "B-049"]
        self.fill(files)
        self.plan("check", "8", says="T-01 有 13 条行为")

    def packed(self, files):
        self.fill(files)
        self.plan("review", "package")
        self.answer()
        self.plan("review", "package")

    def test_pack(self):
        self.planning()
        self.plan("pack", ok=1, says="缺 decisions.json")
        self.fill(full())
        self.plan("pack", ok=1, says=["评审没过", "还没有评审"])
        files = full()
        files["design/external.md"] = 'password = "Zx9-real-Pa55"\n'
        self.packed(files)
        self.plan("pack", ok=1, says=["有密钥", "package/design/external.md:1"])
        files["design/external.md"] = "密码从环境变量 DB_PASSWORD 来\n"
        self.fill(files)
        self.plan("pack", ok=1, says="还没有评过现在的内容")
        self.packed(files)
        self.plan("pack", says="成包了")
        archive, = self.root.glob("*.zip")
        with zipfile.ZipFile(archive) as stream:
            names = stream.namelist()
        self.assertEqual(archive.name, "项 目-package.zip", "中文目录名要留着")
        for name in ("START.md", "AGENTS.md", "package/sources/PRD.md", "package/tool/ordexa.py", "package/guide/1-task.md", "package/roles/final-auditor.md", "package/MANIFEST.json"):
            self.assertIn(name, names)
        self.assertNotIn("package/START.md", names)
        with zipfile.ZipFile(archive) as stream:
            stream.extractall(str(self.box / "包"))
        inside = self.box / "包/package"
        rows = json.loads((inside / "requirements.json").read_text(encoding="utf-8"))
        rows[0]["source"] = ["PRD.md:99"]
        write(inside, {"requirements.json": rows})
        self.ordexa("check", tool=inside / "tool/ordexa.py", ok=1, says=["行号超出了文件", "package/sources/PRD.md"])
        first = archive.read_bytes()
        self.plan("pack")
        self.assertEqual(archive.read_bytes(), first, "同样的内容要成出同样的包")

    def test_untouched_template(self):
        self.planning()
        write(self.skill / "templates", {"decisions.json": []})
        self.fill(full())
        write(self.root / "package", {"decisions.json": (self.skill / "templates/decisions.json").read_text(encoding="utf-8")})
        self.plan("check", "1", ok=1, says="还是没动过的模板")

    def test_any_file_left_as_the_template(self):
        self.skill = make_skill(self.box / "技 能")
        write(self.skill / "templates", {"没人读的.md": "例子", "each/task.md": "例子"})
        self.planning()
        self.assertEqual([p.name for p in (self.root / "package").iterdir()], ["没人读的.md"])
        write(self.root / "package", {k: v for k, v in full().items()})
        self.plan("check", "8", ok=1, says=["没人读的.md 还是没动过的模板", "用不上就删掉"])
        (self.root / "package/没人读的.md").unlink()
        self.plan("check", "8")

    def test_pages_without_a_way_to_open_the_site(self):
        self.planning()
        files = full()
        self.fill(files)
        self.plan("check", "8", says=["提醒：", "commands.json 没有 open"])
        files["commands.json"]["open"] = "node scripts/open.mjs"
        self.fill(files)
        self.assertNotIn("没有 open", self.plan("check", "8"))

    def test_starters_name_themselves_and_can_be_opened(self):
        for folder in [p for p in sorted((self.skill_folder() / "starters").iterdir()) if p.is_dir()]:
            commands = json.loads((folder / "commands.json").read_text(encoding="utf-8"))
            self.assertEqual(commands.get("starter"), folder.name)
            self.assertEqual(commands.get("open"), "node scripts/open.mjs")
            for name in ("open.mjs", "demo-data.mjs"):
                self.assertTrue((folder / "scripts" / name).is_file(), f"{folder.name} {name}")

    def skill_folder(self):
        return make_skill(self.box / "技 能")

    def test_show(self):
        self.planning()
        files = full()
        api = files["design/api.json"]
        api["components"] = {"schemas": {"Item": {"properties": {"unit": {"$ref": "#/components/schemas/Unit"}}}, "Unit": {"enum": ["支"], "x": {"$ref": "#/components/schemas/Item"}}, "Other": {}}}
        op("post")(api)["responses"]["201"] = {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Item"}}}}
        files["design/data.sql"] += "create index item_id on item (id); -- 分号; 在注释里\n"
        self.fill(files)
        said = self.plan("show", "T-02", says=["B-004 行为 B-004", "  then: 对", "==== 接口 take：POST /api/items", "==== components/schemas/Unit", "create table item", "create index item_id"])
        self.assertNotIn("components/schemas/Other", said)
        self.assertNotIn("B-001", said)
        self.assertEqual(said.count("==== components/schemas/Item"), 1)
        self.plan("show", "U-02", says=["U-02 库存，旅程 J-01", "==== T-02"])
        self.plan("show", "T-99", ok=1, says="没有 T-99")
        self.assertTrue(self.plan("show", "T-01").startswith("==== T-01"))


class Secrets(unittest.TestCase):
    REAL = ['password: "hunter2x99"', "token = ghp_abcdefghij0123456789ABCD", "postgres://app:s3cr3tpw@db.example-corp.internal:5432/x", "密码：Abcd1234!", "AKIAIOSFODNN7ABCDEFG",
            "-----BEGIN ENCRYPTED PRIVATE KEY-----", "OPENAI=sk-proj-a1B2c3D4e5F6g7H8i9J0k1L2", '{"api_key": "9f8e7d6c5b4a39281706"}']
    FINE = ["DATABASE_URL: postgres://app:${DB_PASSWORD:?}@db:5432/app", 'POSTGRES_PASSWORD: "${DB_PASSWORD:?}"', "password: <密码>", "DATABASE_URL=postgres://app:app@localhost:5432/app", "class='task-management-panel-wrapper-2'", 'const password = hashPassword(input2)',
            '"password": {"type": "string"}', "token: ${API_TOKEN_2}", "secret = process.env.SECRET_2", "npm_config_store_dir=/tmp/x", "password: string", "密码：至少 8 位",
            "sha256 0f343b0931126a20f133d67c2b018a3b5e8f0d3c0a3e8a1f1f1f1f1f1f1f1f1f"]

    def test_lines(self):
        import tempfile
        from pathlib import Path
        from release import secrets
        for expected, lines in ((1, self.REAL), (0, self.FINE)):
            for line in lines:
                with self.subTest(line), tempfile.TemporaryDirectory() as folder:
                    (Path(folder) / "a.md").write_text("第一行\n" + line + "\n", encoding="utf-8")
                    self.assertEqual(len(secrets(folder)), expected)

    def test_names_and_utf16(self):
        import tempfile
        from pathlib import Path
        from release import secrets
        with tempfile.TemporaryDirectory() as folder:
            for name in (".env", "server.pem", ".env.example", "docs-secrets.md"):
                (Path(folder) / name).write_text("x\n")
            (Path(folder) / "wide.txt").write_bytes("password: hunter2x99\n".encode("utf-16"))
            self.assertEqual([w.split(":")[0] for w, _ in secrets(folder)], [".env", "server.pem", "wide.txt"])


if __name__ == "__main__":
    unittest.main()
