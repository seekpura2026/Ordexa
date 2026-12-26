"""查漏：每一种漏先报出来，补上就过。出包的目录直接用工具自己的 init 建。"""
import copy
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest import mock

import context  # noqa: F401
from release import secrets
from support import face, faced, GUARD, REPO, Case, behavior, card, git, make_skill, nodded, package_files, three_starts, write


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
        behavior("B-007", layer="e2e", page="P-01", states=["默认", "不够"])]
    files["acceptance.json"][2]["layer"] = "e2e"
    files["tasks/T-02.md"] = card("T-02", "B-002, B-003, B-004, B-005, B-006, B-007", "T-01", operations="take, list", tables="item, log", pages="P-01")
    files["plan.json"]["handoffs"] = [{"id": "H-01", "from": "T-01", "to": "T-02", "what": "库存数，按件算", "behaviors": ["B-002"]}]
    files["plan.json"]["needs"] = [{"id": "N-01", "what": "公司邮箱账号", "who": "负责人", "before": "T-02", "until": "用本机的假邮箱"}]
    files["DECISIONS.md"] = "# 给负责人\n## 要您给的\n- 公司邮箱账号，做 T-02 之前要\n\n## 做法说明\n- 别的\n"
    files["design/rules.json"] = {"words": [{"no": "后端", "use": "系统", "from": "默认"}], "formats": {"date": ["YYYY-MM-DD"], "money": ["¥#,##0.00"]},
                                  "rules": [{"id": "G-01", "text": "显示名字", "check": "raw-id", "from": "默认"}, {"id": "G-02", "text": "说清还剩几支", "check": "B-007", "from": "默认"},
                                            {"id": "G-03", "text": "一个说法", "check": "review", "from": "默认"}],
                                  "except": [{"rule": "touch", "page": "P-01", "state": "默认", "why": "老设备", "by": "负责人 12-24：“先这样”", "until": "2999-01-31"}]}
    files["commands.json"]["test"]["e2e"] = {"run": "x", "kind": "playwright", "files": ["tests/e2e/*.spec.ts"]}
    return faced(files, face())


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


RULES = "design/rules.json"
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
    ("格式不对", swap("tasks/T-02.md", "risk: none\n", ""), "表头缺 risk"),
    ("格式不对", swap("tasks/T-02.md", "risk: none", "risk: high"), "T-02 的 risk 写的是“high”"),
    ("格式不对", swap("tasks/T-02.md", "risk: none", "risk: none, money"), "T-02 的 risk 写的是“none, money”"),
    ("格式不对", swap("tasks/T-02.md", "risk: none", "risk: money, 权限"), "T-02 的 risk 写的是“money, 权限”"),
    ("格式不对", swap("tasks/T-02.md", "risk: none", "risk:"), "T-02 的 risk 写的是“”"),
    ("格式不对", swap("tasks/T-02.md", "risk: none\n---\n", "risk: money, access\n---\n## 要防什么\n- 批两次\n  只扣一次\n- 越权\n## 不做的\n- 发货\n"), "“要防什么”只有 2 条"),
    ("格式不对", swap("design/pages/P-01.md", "roles: 员工", "roles: 员工\ncore: true"), "P-01 的 core 写的是 'true'"),
    ("格式不对", edit("plan.json", lambda d: d["starts"].pop(0)), "第一个 START 不是 S-0"),
    ("无障碍", edit("commands.json", lambda d: d["test"]["e2e"].update(kind="vitest")), "a11y 写 axe，可它的 walk 层 e2e 不是 playwright"),
    ("格式不对", edit("acceptance.json", lambda d: d[6].update(states="默认")), "B-007 的 states 应该是数组"),
    ("格式不对", edit("acceptance.json", lambda d: d[6].pop("page")), "B-007 写了 states，却没写 page"),
    ("格式不对", edit("acceptance.json", lambda d: d[6].update(layer="unit")), "不在 看这一页的 e2e 层"),
    ("格式不对", edit("deploy.json", lambda d: d["steps"].pop("backup")), "backup 没有命令"),
    ("格式不对", edit("design/api.json", lambda d: op("post")(d).pop("x-caller")), "external（别的系统、部署脚本、健康检查）"),
    ("格式不对", edit("design/api.json", lambda d: op("post")(d)["x-tables"].pop("read")), "x-tables（read 和 write 都要写）"),
    ("格式不对", edit("plan.json", lambda d: d["starts"][1]["units"][0].update(id="U-01") or d["starts"][1].update(id="S-0")), "用了两次"),
    ("断链", edit("acceptance.json", lambda d: d[0].update(requirements=["R-404"])), "需求 R-404 不存在"),
    ("断链", edit("acceptance.json", lambda d: d[3].update(covers=["take:418", "list:200", "take:201"])), "返回码 418"),
    ("断链", edit("acceptance.json", lambda d: d[6].update(states=["默认", "没有这个状态"])), "P-01 的状态"),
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
    ("没覆盖", edit("acceptance.json", lambda d: d[5].pop("page") and d[6].update(layer="unit")), "P-01 没有页面测试"),
    ("没覆盖", edit("acceptance.json", lambda d: d[6].update(states=["默认"])), "“不够”没有行为扫 axe"),
    ("没覆盖", edit("acceptance.json", lambda d: d[4].pop("covers")), "take 没有被拒的行为"),
    ("没覆盖", edit("acceptance.json", lambda d: d[3].update(covers=["take:201"])), "list 没有成功的行为"),
    ("没覆盖", edit("acceptance.json", lambda d: d[2].pop("journey")), "旅程 J-01"),
    ("格式不对", swap("tasks/T-02.md", "files: src/**, tests/**\n", ""), "表头缺 files"),
    ("格式不对", swap("tasks/T-02.md", "files: src/**, tests/**", "files: "), "T-02 的 files 是空的"),
    ("格式不对", set_in("plan.json", "handoffs", 0, "behaviors", []), "H-01）缺 behaviors"),
    ("格式不对", set_in("plan.json", "needs", 0, "until", ""), "N-01）缺 until"),
    ("格式不对", set_in("plan.json", "needs", 0, "id", "X-1"), "needs 第 1 条（X-1）的编号不对"),
    ("断链", set_in("plan.json", "needs", 0, "before", "T-09"), "任务 T-09 不存在"),
    ("断链", set_in("plan.json", "handoffs", 0, "to", "T-09"), "任务 T-09 不存在"),
    ("断链", set_in("plan.json", "handoffs", 0, "behaviors", ["B-404"]), "行为 B-404 不存在"),
    ("断链", set_in("plan.json", "handoffs", 0, "behaviors", ["B-001"]), "B-001 归 T-01，排在 T-02 前面"),
    ("断链", edit("plan.json", lambda d: d["handoffs"][0].update({"from": "T-02", "to": "T-01"})), "T-01 没有直接或间接依赖 T-02"),
    ("出处不对", edit("requirements.json", lambda d: d[0].update(source=["PRD.md:99"])), "行号超出了文件"),
    ("出处不对", edit("requirements.json", lambda d: d[0].update(source=["PRD.md:2"])), "是空的"),
    ("出处不对", edit("requirements.json", lambda d: d[0].update(source=["别的.md:1"])), "文件不存在"),
    ("出处不对", edit("decisions.json", lambda d: d[0].update(source=[])), "没有写出处"),
    ("格式不对", lambda f: f.update({RULES: "{坏的"}), "rules.json 读不出来"),
    ("格式不对", set_in(RULES, "excepts", []), "不认识 excepts"),
    ("格式不对", set_in(RULES, "formats", "time", []), "不认识 formats 的 time"),
    ("格式不对", set_in(RULES, "words", 0, "no", ""), "words 第 1 条没有写 no"),
    ("格式不对", set_in(RULES, "words", ["后端"]), "words 第 1 项应该是对象"),
    ("格式不对", set_in(RULES, "formats", "date", ["年月日"]), "formats 的 date 写的是“年月日”"),
    ("格式不对", set_in(RULES, "formats", "money", ["元"]), "formats 的 money 写的是“元”"),
    ("格式不对", set_in(RULES, "rules", 1, "id", "G-01"), "rules 第 2 条（G-01）的编号不对、用了两次"),
    ("断链", set_in(RULES, "rules", 0, "check", "raw-ids"), "G-01 的 check 写的是“raw-ids”"),
    ("断链", set_in(RULES, "rules", 1, "check", "B-404"), "行为 B-404 不存在"),
    *(("格式不对", set_in(RULES, "except", 0, k, ""), f"except 第 1 条缺 {k}") for k in ("rule", "page", "why", "by", "until")),
    ("断链", set_in(RULES, "except", 0, "rule", "tuoch"), "rule 写的是“tuoch”"),
    ("断链", set_in(RULES, "except", 0, "page", "P-09"), "页面 P-09 不存在"),
    ("断链", set_in(RULES, "except", 0, "state", "没有这个"), "P-01 的状态"),
    ("格式不对", set_in(RULES, "except", 0, "by", "负责人同意了"), "没有负责人的原话"),
    ("格式不对", set_in(RULES, "except", 0, "until", "2999-02-31"), "不是日期"),
    ("格式不对", set_in(RULES, "except", 0, "until", "明年"), "不是日期"),
]


class Shapes(unittest.TestCase):
    """AI 会把任何位置写成任何类型：都要说“不行”，不许抛 Python 的错。"""

    def spots(self, value, path=()):
        yield path
        items = value.items() if isinstance(value, dict) else enumerate(value[:2]) if isinstance(value, list) else ()
        for key, inner in items:
            yield from self.spots(inner, path + (key,))

    def test_any_value_of_any_type(self):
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

    def test_secrets_are_told_at_once_and_zips_are_committed(self):
        value = "q7Lm2Xv9Rt4K"
        write(self.box / "一夹", {"PRD.md": "会算库存\n", "旧代码/.env": f"DB_PASSWORD={value}\n", "接口.md": f"地址\npassword: {value}\n", "以前的.zip": "x"})
        tool, root = make_skill(self.box / "技 能") / "tool/ordexa.py", self.box / "工作"
        said = self.ordexa("init", str(self.box / "一夹"), "--root", str(root), tool=tool, says=["工作目录建好了", "sources/接口.md:2", "sources/旧代码/.env", "重新 init"])
        self.assertNotIn(value, said)
        self.assertIn("sources/以前的.zip", git(root, "-c", "core.quotepath=off", "ls-files"))
        (root / "成包.zip").write_text("x")
        self.assertNotIn("成包.zip", git(root, "-c", "core.quotepath=off", "status", "--porcelain"))
        (self.box / "一夹/以前的.zip").unlink()
        write(self.box / "一夹", {"旧代码/.env": "", "接口.md": "password: <密码>\n"})
        (self.box / "一夹/旧代码/.env").unlink()
        self.assertNotIn("密钥", self.ordexa("init", str(self.box / "一夹"), "--root", str(self.box / "又一个"), tool=tool))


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
        self.assertTrue((starter / "README.md").is_file(), "0-setup.md 叫施工的人看它")
        self.assertFalse((starter / "commands.json").exists() or (starter / "deploy.json").exists())
        self.assertIn("starter/.gitignore", json.loads((self.box / "包/package/MANIFEST.json").read_text(encoding="utf-8"))["files"])
        tool = self.box / "包/package/tool/ordexa.py"
        self.ordexa("check", tool=tool)
        for name in ("work.py", "reports.py"):
            self.assertNotIn("starters", (tool.parent / name).read_text(encoding="utf-8"), "施工方手里没有 starters/")

    def test_packed_from_a_read_only_skill(self):
        """装好的 skill 整个只读：照样成包，和可写的那份逐字节一样，解开都能写，脚本还能执行，临时目录不剩。"""
        self.planning()
        script = self.skill / "starters/node-next/scripts/hello.sh"
        write(self.skill, {script.relative_to(self.skill): "#!/bin/sh\necho 好\n"})
        script.chmod(0o755)
        files = full()
        files["commands.json"]["starter"] = {".": "node-next", "weapp": "weapp-native"}
        self.packed(files)
        self.plan("pack")
        archive, = self.root.glob("*.zip")
        writable = archive.read_bytes()
        archive.unlink()
        self.lock(self.skill)
        self.plan("pack", says="成包了")
        self.assertEqual(archive.read_bytes(), writable)
        self.assertEqual([p.name for p in (self.box / "tmp").iterdir()], [])
        with zipfile.ZipFile(archive) as stream:
            modes = {i.filename: i.external_attr >> 16 for i in stream.infolist()}
        self.assertEqual({n for n, m in modes.items() if m != 0o644}, {"package/starter/scripts/hello.sh"})
        self.assertEqual(modes["package/starter/scripts/hello.sh"], 0o755)
        if shutil.which("unzip"):
            subprocess.run(["unzip", "-q", str(archive), "-d", str(self.box / "包")], check=True)
            for path in (self.box / "包").rglob("*"):
                self.assertTrue(path.stat().st_mode & 0o200, path)
            self.assertEqual(subprocess.run([str(self.box / "包/package/starter/scripts/hello.sh")], stdout=subprocess.PIPE, text=True).stdout, "好\n")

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
        write(self.root, {"construction/style/review.md": "样品：看过样板了"})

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
        self.plan("check", ok=1, says="缺 surfaces.json")
        write(self.root / "package", {"decisions.json": []})
        self.plan("check", ok=1, says=["缺 surfaces.json", "谁从哪进来用它"])
        write(self.root / "package", {"surfaces.json": [{k: v for k, v in face().items() if k in ("id", "title", "used", "who", "enter")}]})
        self.plan("check", says="查到第 1 步")
        self.plan("check", ok=1, says="缺 explore/product.md")

    def test_reminders_do_not_block(self):
        self.planning()
        files = full()
        files["spec.md"] = "待定：上限\n"
        files["spec.md"] = "待定：上限\n以后再说：采购\n"
        self.fill(files)
        said = self.plan("check", "8", says="提醒：像没写完：package/spec.md:1")
        self.assertNotIn("采购", said, "“以后再说”是决定，不是没写完")

    def test_files_that_are_neither_code_nor_tests(self):
        """业务代码没写进 commands.json 的 code，提醒一句；同一个目录一条。"""
        self.planning()
        files = full()

        def said(listed):
            files["tasks/T-02.md"] = re.sub(r"(?m)^files: .*$", "files: " + listed, files["tasks/T-02.md"])
            self.fill(files)
            return self.plan("check", "7")
        quiet = "src/**, src/pages/*, src/a.py, src/[id]/x.py, tests/**, tests/unit/a.check, tests/helpers.py, public/logo.svg, docs/how.md, docs/**, lib/README.md, vite.config.ts, vitest.api.ts, package.json, compose.dev.yml, Dockerfile, .env.example, **/*.css"
        self.assertNotIn("既不算", said(quiet))
        text = said(quiet + ", server/routes/a.ts, server/routes/b.ts, server/**, lib/*.py, main.py, 前端/x y/a.ts")
        self.assertIn("也不算哪一层测试：lib/、main.py、server/、前端/x y/。里面有业务代码，就把它写进 commands.json 的 code", text)
        text = said(", ".join(f"mod{n:02}/a.py" for n in range(12)))
        self.assertIn("mod09/…（共 12 处）", text)
        self.assertNotIn("mod10/", text)
        files["commands.json"]["code"] = ["src/**/*.py", "main.py"]
        text = said("src/a.css, src/**/*.sql, src/**, src/a.py, main.py")
        self.assertIn("也不算哪一层测试：src/。", text)
        files["commands.json"]["code"] = ["backend/app/**", "web/src/**"]  # 前后端各一个目录
        files["commands.json"]["test"]["unit"]["files"] = ["backend/tests/**/*.check"]
        quiet = "backend/pyproject.toml, backend/conftest.py, backend/setup.py, backend/Dockerfile, backend/.env.example, backend/tests/helpers.py, web/vite.config.ts, web/public/a.svg, web/public/**, web/docs/a.html, backend/app/x.py"
        self.assertNotIn("既不算", said(quiet))
        text = said(quiet + ", backend/run.py, backend/alembic/versions/003.py, web/orders.service.ts, worker/a.py, worker/jobs/b.py")
        self.assertIn("也不算哪一层测试：backend/、backend/alembic/versions/、web/、worker/。", text)

    def test_page_rules_that_only_remind(self):
        self.planning()
        files = full()
        self.fill(files)
        self.assertNotIn("rules.json", self.plan("check", "8"))
        self.plan("status", says="- touch：P-01 的“默认”，到 2999-01-31。老设备（负责人 12-24：“先这样”）")
        files["design/rules.json"]["except"][0]["until"] = date.today().isoformat()
        self.fill(files)
        self.plan("check", "8", says=f"提醒：rules.json 的 except 第 1 条（P-01 的 touch）{date.today().isoformat()} 到期了")
        self.assertNotIn("老设备", self.plan("status"))
        files["design/rules.json"] = None
        self.fill(files)
        self.plan("check", "8", says="提醒：没有 design/rules.json")
        files["design/rules.json"] = json.loads((REPO / "templates/design/rules.json").read_text(encoding="utf-8"))
        self.fill(files)
        self.assertNotIn("rules.json", self.plan("check", "8"), "模板里的默认规则自己要过")

    def test_behaviors_in_rules_wait_for_step_seven(self):
        self.planning()
        files = full()
        files["acceptance.json"] = None
        self.fill(files)
        self.plan("check", "5")

    def test_handoffs_and_needs_that_were_forgotten(self):
        self.planning()
        files = full()
        self.fill(files)
        said = self.plan("check", "8")
        for text in ("要您给的", "handoffs"):
            self.assertNotIn(text, said)
        files["DECISIONS.md"] = "## 要您给的\n- 仓库的推送权限\n## 做法说明\n公司邮箱账号\n"
        self.fill(files)
        self.plan("check", "8", says=["“要您给的”没写：N-01 公司邮箱账号", "plan.json 的 needs 没写：仓库的推送权限"])
        more = three_starts()  # T-03 在 S-2，用 S-1 的 T-02；大家都用的骨架不算
        plan = {**more["plan.json"], "needs": [], "handoffs": []}
        files.update({**more, "plan.json": plan, "acceptance.json": files["acceptance.json"] + [behavior("B-008"), behavior("B-009")],
                      "tasks/T-03.md": card("T-03", "B-008", "T-02"), "tasks/T-04.md": card("T-04", "B-009", "T-03"), "DECISIONS.md": "## 要您给的\n- 没有\n"})
        self.fill(files)
        said = self.plan("check", "8", says="handoffs 里没写交的是什么：T-03 用 T-02")
        self.assertNotIn("T-02 用 T-01", said)
        self.assertNotIn("要您给的", said)
        plan["handoffs"] = [{"id": "H-01", "from": "T-01", "to": "T-04", "what": "隔着两张卡", "behaviors": ["B-009"]}, {"id": "H-02", "from": "T-02", "to": "T-03", "what": "库存", "behaviors": ["B-009"]}]
        self.fill(files)
        self.assertNotIn("handoffs", self.plan("check", "8"), "间接依赖、后面的卡来证明，都行")

    def test_risk_that_does_not_match_the_operations(self):
        """外面打进来的、会删的接口，卡没写就提醒；写了就不提醒。"""
        self.planning()
        files = full()
        op("post")(files["design/api.json"])["x-caller"] = "external"
        edit("design/api.json", lambda d: d["paths"]["/api/items"].update(delete=d["paths"]["/api/items"].pop("get")))(files)
        self.fill(files)
        self.plan("check", "7", says=["x-caller 是 external 的接口，卡的 risk 没写 outside：T-02 的 take", "DELETE 接口，卡的 risk 没写 data：T-02 的 list"])
        swap("tasks/T-02.md", "risk: none\n---\n", f"risk: outside, data\n---\n{GUARD}")(files)
        self.fill(files)
        self.assertNotIn("卡的 risk 没写", self.plan("check", "7"))

    def test_too_many(self):
        """卡 20 条、START 10 张卡、行为是需求的 2 倍而且超过 40 条：到了门槛不说，过了才说。"""
        self.planning()

        def sized(cards, each):
            files, names = full(), [f"T-{n}" for n in range(10, 10 + cards)]
            for at, name in enumerate(names):
                idents = [f"B-1{at:02}{n:02}" for n in range(each)]
                files["acceptance.json"] += [behavior(i) for i in idents]
                files[f"tasks/{name}.md"] = card(name, ", ".join(idents), "T-01")
            files["plan.json"]["starts"][1]["units"][0]["tasks"] = [*names, "T-02"]
            self.fill(files)
            return self.plan("check", "8")
        said = sized(1, 20)
        for text in ("超过 20 条", "超过 10 张", "条行为，多半"):
            self.assertNotIn(text, said)
        self.assertIn("T-10 有 21 条行为，超过 20 条", sized(1, 21))
        self.assertNotIn("超过 10 张", sized(9, 1))
        self.assertIn("S-1 有 11 张卡，超过 10 张", sized(10, 1))
        self.assertNotIn("多半把同一条规则", sized(3, 11))
        self.assertIn("1 条需求写了 41 条行为，多半把同一条规则", sized(2, 17))

    def test_init_from_read_only_folders(self):
        """skill 和资料夹都只读：工作目录里的目录、抄过来的模板都能写，只有资料文件只读。"""
        skill, source, root = make_skill(self.box / "技 能"), self.box / "一夹", self.box / "工作"
        shutil.copytree(str(REPO / "templates"), str(skill / "templates"))
        write(source, {"PRD.md": "会算库存\n", "夹/a.md": "x\n"})
        self.lock(skill, source)
        self.ordexa("--root", str(root), "init", str(source), tool=skill / "tool/ordexa.py")
        rows = [p for p in (root, *root.rglob("*")) if ".git" not in p.relative_to(root).parts]
        self.assertIn(root / "package/DECISIONS.md", rows)
        self.assertEqual(sorted(p.relative_to(root).as_posix() for p in rows if not p.stat().st_mode & 0o200), ["sources/PRD.md", "sources/夹/a.md"])

    def lock(self, *folders):
        """这几个目录整个去掉写权限，别的位不动。收尾时把整个临时目录的写权限加回来，没过的时候也删得掉。"""
        def back():
            for path in self.box.rglob("*"):
                if not path.is_symlink():
                    path.chmod(path.stat().st_mode | 0o200)
        self.addCleanup(back)
        for path in [p for folder in folders for p in (folder, *folder.rglob("*"))]:
            path.chmod(path.stat().st_mode & ~0o222)

    def test_questions_for_the_owner_are_printed_at_step_one(self):
        self.planning()
        files = full()
        files["decisions.json"] += [{"id": "D-02", "topic": "保留多久", "status": "proposed", "choice": "一年", "ask": True},
                                    {"id": "D-03", "topic": "谁审批", "status": "proposed", "choice": "主管", "ask": True, "answer": "主管"}]
        self.fill(files)
        said = self.plan("check", "1", says=["现在就把这几条发给负责人，不等答复，照建议接着做", "D-02 保留多久：建议 一年"])
        self.assertNotIn("D-03", said)
        self.assertNotIn("现在就把", self.plan("check", "2"))

    def test_model_is_reviewed_alone_only_when_the_package_is_big(self):
        self.planning()
        files = full()
        for count, expected in ((100, "check 5"), (101, "review model")):
            files["requirements.json"] = [{"id": f"R-{n:03}", "text": "x", "source": ["PRD.md:1"], "origin": "written", "scope": "in"} for n in range(1, count + 1)]
            self.fill(files)
            self.assertTrue(self.plan("check", "4").strip().endswith(expected))
        self.plan("review", "model")
        self.answer(self.HINT, verdict="changes")
        self.plan("review", "model", says=["这一份算过", "第 1 轮评审过了"])
        self.assertIn("check 5", self.plan("next"))

    HINT = {"id": "F1", "level": "should", "where": "package/requirements.json:1", "what": "可以更清楚"}

    def packed(self, files):
        self.fill(files)
        self.plan("review", "package")
        self.answer()
        self.plan("review", "package")

    def test_pack(self):
        self.planning()
        self.plan("pack", ok=1, says="缺 surfaces.json")
        self.fill(full())
        self.plan("pack", ok=1, says=["评审没过", "还没有评审"])
        files = full()
        files["design/external.md"] = 'password = "Zx9-real-Pa55"\n'
        self.packed(files)
        self.plan("pack", ok=1, says=["有密钥", "package/design/external.md:1"])
        files["design/external.md"] = "密码从环境变量 DB_PASSWORD 来\n"
        self.fill(files)
        self.plan("check", "8")
        self.assertTrue(self.plan("next").strip().endswith(" pack"), "过了就是过了")
        self.plan("pack", says=["成包了", "评审通过之后又改过：package/design/external.md"])
        archive, = self.root.glob("*.zip")
        with zipfile.ZipFile(archive) as stream:
            names = stream.namelist()
            self.assertEqual(json.loads(stream.read("package/MANIFEST.json"))["after_review"], ["package/design/external.md"])
        self.assertEqual(self.log_rows("pack")[-1]["after_review"], ["package/design/external.md"])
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

    def test_package_review_with_suggestions_only(self):
        """写了 changes、只有 should：过了，改完 should 直接成包，不开第 2 轮。"""
        self.planning()
        self.fill(full())
        self.plan("review", "package")
        self.answer(self.HINT, verdict="changes")
        self.plan("review", "package", says=["F1 都是建议，没有 must，这一份算过", "第 1 轮评审过了"])
        write(self.root / "package", {"spec.md": "上限 9\n"})
        self.plan("check", "8")
        self.assertIn("成包", self.plan("next"))
        self.plan("pack", says="又改过")
        self.assertFalse(list((self.root / "construction/reviews/package").glob("2-*")))

    def test_package_review_with_a_must(self):
        self.planning()
        self.fill(full())
        self.assertIn("没有单独评过", (self.plan("review", "package"), self.request("reviews/package/1-package-auditor"))[1])
        self.answer({"id": "F1", "level": "must", "where": "package/spec.md:1", "what": "没写上限"})
        self.plan("review", "package", ok=1, says="没写上限")
        self.plan("review", "package", ok=1, says="没写上限")
        self.plan("pack", ok=1, says="没写上限")
        write(self.root / "package", {"spec.md": "上限 9\n"})
        self.plan("check", "8")
        self.plan("pack", ok=1, says="改过之后还没有再评")
        self.assertIn("review package", self.plan("next"))
        self.plan("review", "package", says="第 2 轮")
        for text in ("只核对", "F1 没写上限", "git diff"):
            self.assertIn(text, self.request("reviews/package/2-package-auditor"))
        self.answer()
        self.plan("review", "package")
        self.assertNotIn("又改过", self.plan("pack"))

    def test_untouched_template(self):
        self.planning()
        write(self.skill / "templates", {"decisions.json": []})
        self.fill(full())
        write(self.root / "package", {"decisions.json": (self.skill / "templates/decisions.json").read_text(encoding="utf-8")})
        self.plan("check", "1", ok=1, says=["还是没动过的模板", "用不上就删掉"])
        write(self.skill / "templates", {"spec.md": "# 规格\n"})
        self.fill({**full(), "spec.md": "# 规格\n"})
        said = self.plan("check", "3", ok=1, says="spec.md 还是没动过的模板")
        self.assertNotIn("用不上就删掉", said, "必须写的，删了只会换成“缺文件”")

    def test_pack_waits_for_the_sample_page_word(self):
        self.planning()
        files = nodded(full(), answer="")
        self.packed(files)
        self.plan("check", "8")
        self.assertIn("另外：还差负责人对样板页的一句话", self.plan("next"))
        self.plan("pack", ok=1, says=["还差负责人对样板页的一句话", "decisions.json"])
        self.assertEqual(list(self.root.glob("*.zip")), [])
        self.packed(nodded(files))
        self.assertNotIn("样板页的一句话", self.plan("next"))
        seen = self.root / "construction/style/review.md"
        seen.unlink()
        self.assertIn("没参与的人还没把样板用过一遍", self.plan("check", "8"))
        self.plan("pack", ok=1, says=["没参与的人还没把样板用过一遍", "看样板"])
        write(self.root, {"construction/style/review.md": "样品：看过样板了", "package/sources/request.md": "负责人后来的话"})
        self.plan("pack", ok=1, says=["package/sources/ 里自己放了东西", "移到工作目录的 sources/"])
        shutil.rmtree(self.root / "package/sources")
        self.packed(files)
        self.plan("pack", says="成包了")

    def test_commits_work_when_git_does_not_know_who(self):
        """新电脑没设 git 身份：init 以后在这个目录里提交，也不会失败；设过的不动。"""
        config = self.box / "gitconfig"
        env = {k: v for k, v in self.env.items() if not re.match(r"GIT_(AUTHOR|COMMITTER)_|EMAIL$", k)}
        for known, text in ((True, "[user]\nname = t\nemail = t@t\n"), (False, "[user]\nuseConfigOnly = true\n")):
            with self.subTest(known), mock.patch.object(self, "env", {**env, "GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1"}):
                config.write_text(text, encoding="utf-8")
                shutil.rmtree(self.root, True)
                self.planning()
                write(self.root, {"package/spec.md": "x"})
                done = subprocess.run("git add -A && git commit -qm 写规格 && git log -1 --format=%an", shell=True, cwd=self.root, env=self.env, capture_output=True, text=True)
                self.assertEqual((done.returncode, done.stdout.strip()), (0, "t" if known else "ordexa"), done.stderr)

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
            wanted = ["open.mjs"] + ["demo-data.mjs"] * (folder / "scripts/site.mjs").is_file()  # 有自己后端的才有演示数据
            for name in wanted:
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
        handoff, need = "H-01 T-01 交给 T-02：库存数，按件算；B-002 证明接得上", "N-01 公司邮箱账号：找负责人要，最晚 T-02 之前；没给时用本机的假邮箱"
        self.assertIn(handoff, said)
        self.assertIn(need, said)
        self.assertIn("会动的文件：src/**、tests/**", said)
        first = self.plan("show", "T-01", says=handoff)
        self.assertNotIn(need, first)
        self.plan("status", says=["## 要别人给的", need, "## 谁交给谁", handoff])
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
        for expected, lines in ((1, self.REAL), (0, self.FINE)):
            for line in lines:
                with self.subTest(line), tempfile.TemporaryDirectory() as folder:
                    (Path(folder) / "a.md").write_text("第一行\n" + line + "\n", encoding="utf-8")
                    self.assertEqual(len(secrets(folder)), expected)

    def test_right_after_an_escape_in_json(self):
        for line in (r'{"text": "第一行\nghp_abcdefghij0123456789ABCD"}', r'{"text": "名字\tAKIAIOSFODNN7ABCDEFG"}', r'{"text": "{\"api_key\": \"9f8e7d6c5b4a39281706\"}"}',
                     r'{"text": "\u5bc6\u7801\uff1aAbcd1234!"}'):
            with self.subTest(line):
                self.assertEqual(self.found({"a.json": line.encode()}), ["a.json:1"])

    def test_inside_office_files(self):
        def zipped(members):
            box = io.BytesIO()
            with zipfile.ZipFile(box, "w", zipfile.ZIP_DEFLATED) as archive:
                for name, data in members.items():
                    archive.writestr(name, data)
            return box.getvalue()
        word = '<?xml version="1.0"?><w:document><w:p><w:r><w:t>密码：</w:t></w:r><w:r><w:t>Abcd</w:t></w:r><w:r><w:t>1234!</w:t></w:r></w:p></w:document>'
        excel = '<?xml version="1.0"?><connections><connection string="Host=x;Password=hunter2x99"/></connections>'
        clean = '<?xml version="1.0"?><w:document><w:p><w:r><w:t>密码：至少 8 位</w:t></w:r></w:p></w:document>'
        self.assertEqual(self.found({"a.docx": zipped({"word/document.xml": word}), "b.xlsx": zipped({"xl/connections.xml": excel}), "c.docx": zipped({"word/document.xml": clean}),
                                     "d.zip": zipped({"里面.zip": zipped({".env": "x"})})}),
                         ["a.docx › word/document.xml:1", "b.xlsx › xl/connections.xml:1", "d.zip › 里面.zip › .env"])
        locked = bytearray(zipped({"word/document.xml": clean}))
        for mark, at in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
            locked[locked.index(mark) + at] |= 1  # 标成加了密
        self.assertEqual(self.found({"锁了.docx": bytes(locked), "坏的.docx": b"PK\x03\x04xx"}), ["坏的.docx", "锁了.docx › word/document.xml"])

    def test_utf16_without_a_mark(self):
        for code in ("utf-16-le", "utf-16-be"):
            for text in ("password: hunter2x99", "一二三四五六七八九十，一共十个字\n密码：Abcd1234!"):
                with self.subTest(code, text=text):
                    self.assertEqual(len(self.found({"a.txt": text.encode(code)})), 1)

    def found(self, files):
        with tempfile.TemporaryDirectory() as folder:
            for name, data in files.items():
                (Path(folder) / name).write_bytes(data)
            return [where for where, _ in secrets(folder)]

    def test_names_and_utf16(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in (".env", "server.pem", ".env.example", "docs-secrets.md"):
                (Path(folder) / name).write_text("x\n")
            (Path(folder) / "wide.txt").write_bytes("password: hunter2x99\n".encode("utf-16"))
            self.assertEqual([w.split(":")[0] for w, _ in secrets(folder)], [".env", "server.pem", "wide.txt"])


if __name__ == "__main__":
    unittest.main()
