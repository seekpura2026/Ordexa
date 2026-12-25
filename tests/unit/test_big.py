"""大样品：三块业务、七十多条需求、四十八个接口。从第 1 步一路查到成包，再逐样弄坏；最后量一次速度。"""
import copy
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

import context  # noqa: F401
import base
import plan
from big import big
from support import Case, make_skill, write

STEPS = {1: ("surfaces.json", "decisions.json", "requirements.json", "explore/background.json"), 2: ("explore/",), 3: ("spec.md", "DECISIONS.md"), 4: ("model.md",), 5: ("design/pages/", "design/system.md", "design/look/", "design/tokens.css", "design/rules.json", "demo/"),
         6: ("design/", "commands.json", "deploy.json"), 7: ("acceptance.json", "tasks/", "plan.json", "examples/"), 8: ("START.md",)}


class Whole(Case):
    def test_from_the_first_step_to_the_package(self):
        sources, files = big()
        self.assertGreaterEqual(len(files["requirements.json"]), 70)
        write(self.box / "资 料", sources)
        tool = make_skill(self.box / "技 能") / "tool/ordexa.py"

        def run(*args, **more):
            return self.ordexa("--root", str(self.root), *args, tool=tool, **more)
        run("init", str(self.box / "资 料"))
        write(self.root, {"construction/style/review.md": "样品：看过样板了"})
        for step, wanted in STEPS.items():
            write(self.root / "package", {k: v for k, v in files.items() if k.startswith(wanted)})
            said = run("check", str(step))
            for line in [x for x in said.splitlines() if x.startswith("提醒：")]:
                self.assertRegex(line, "条需求写了|超过 10 张|先切模块|提醒：排班：|show roles", "好的样品不该有别的提醒")
        run("review", "model")
        self.answer()
        run("review", "model")
        run("review", "package")
        self.answer()
        run("review", "package")
        run("pack", says="成包了")
        archive, = self.root.glob("*.zip")
        with zipfile.ZipFile(archive) as stream:
            stream.extractall(str(self.box / "包"))
        self.ordexa("check", tool=self.box / "包/package/tool/ordexa.py", says="没有漏的")


class Spoiled(unittest.TestCase):
    """弄坏一处，只报那一处，并且说得清在哪。"""

    @classmethod
    def setUpClass(cls):
        cls.sources, cls.files = big()

    def look(self, spoil=None, prd=None):
        files = copy.deepcopy(self.files)
        if spoil:
            spoil(files)
        with tempfile.TemporaryDirectory() as folder:
            write(folder, {"sources/PRD.md": prd or self.sources["PRD.md"]})
            write(Path(folder) / "package", files)
            project = base.Project(folder)
            return [(p.name, p.what, p.where) for p in plan.Package(project).check(8)], [n.replace(folder, "@") for n in project.notes]

    def one(self, spoil, name, what, where):
        bad, _ = self.look(spoil)
        self.assertEqual(len(bad), 1, bad)
        self.assertEqual(bad[0][0], name)
        self.assertIn(what, bad[0][1])
        self.assertIn(where, bad[0][2])

    def test_as_written(self):
        self.assertEqual(self.look()[0], [])

    def test_a_source_goes_missing(self):
        def spoil(files):
            files["requirements.json"][7].update(source=[], origin="added")
        at = self.files["requirements.json"][7]["source"][0]
        self.one(spoil, "没去处", "超过 21 件不收，说清上限。", f"sources/{at}")

    def test_a_number_changes(self):
        def spoil(files):
            files["requirements.json"][7]["text"] = files["requirements.json"][7]["text"].replace("21", "12")
        bad, notes = self.look(spoil)
        self.assertEqual(bad, [])
        self.assertEqual([n for n in notes if "都没写" in n], [f"原文这几行的数，指着它的 R 和 D 里都没写：{self.files['requirements.json'][7]['source'][0]} 的 21。漏了就补进 text；没用的数不用管"])

    def test_the_source_gains_a_paragraph(self):
        bad, _ = self.look(prd=self.sources["PRD.md"] + "离职时要还清借用的东西。\n")
        self.assertEqual([(b[0], b[2]) for b in bad], [("没去处", f"sources/PRD.md:{self.sources['PRD.md'].count(chr(10)) + 1}")])

    def page(self, name, old, new):
        def spoil(files):
            assert old in files[name]
            files[name] = files[name].replace(old, new)
        return spoil

    def test_a_field_the_operation_does_not_return(self):
        self.one(self.page("design/pages/P-04.md", "getForm002.note", "getForm002.remark"), "断链", "getForm002.remark：接口 getForm002 的返回里没有它，那一层有 id、note", "package/design/pages/P-04.md:15")
        self.one(self.page("design/pages/P-03.md", "`items[].owner.name`", "`items[].owner.phone`"), "断链", "items[].owner.phone：接口 listForm002", "package/design/pages/P-03.md:15")
        self.one(self.page("design/pages/P-03.md", "createForm002.note", "createForm002.why"), "断链", "接口 createForm002 的请求里没有它", "package/design/pages/P-03.md:24")

    def told_in_states(self, row, details=None):
        """P-04 加一节“状态”；details：passForm002 的 403 里 details 的写法。"""
        def spoil(files):
            files["design/pages/P-04.md"] += f"\n## 状态\n| 状态 | 什么时候 | 页面说什么 |\n|---|---|---|\n{row}\n"
            if details:
                body = {"type": "object", "properties": {"code": {"type": "string"}, "details": details}}
                files["design/api.json"]["paths"]["/api/form_002/{id}"]["post"]["responses"]["403"] = {"description": "x", "content": {"application/json": {"schema": body}}}
        return self.look(spoil)

    def test_a_field_quoted_in_the_words_of_a_state(self):
        """“状态”一节的原话里写全了的 操作名.路径 也对，别的字一概不认。"""
        row, by = "| 被抢先 | 别人先批了 | “刚被王敏批准”，名字来自 `passForm002.details.handledBy` |", {"type": "object", "properties": {"handledBy": {"type": "string"}}}
        quiet = self.look()
        self.assertEqual(self.told_in_states(row, by), quiet)
        bad, _ = self.told_in_states(row)
        self.assertEqual([b[0] for b in bad], ["断链"])
        self.assertIn("passForm002.details.handledBy：接口 passForm002 的返回里没有它", bad[0][1])
        self.assertIn("package/design/pages/P-04.md:", bad[0][2])
        for other in ("| 默认 | `passForm002` 成功 | `items[].nothing`、`details.nothing`、`lines[]`，看 `P-03.md`、`passForm002:403` |", "| 没连上 | navigator.onLine 是假的 | `system.md` 里的那句，等 `location.reload` |"):
            self.assertEqual(self.told_in_states(other), quiet)

    def test_details_of_a_refusal_not_spelled_out(self):
        """报错的 details 只写了是个对象：说清是哪里没写，不列成功返回里的字段。"""
        row = "| 被抢先 | 别人先批了 | 名字来自 `passForm002.details.handledBy` |"
        (_, what, _), = self.told_in_states(row, {"type": "object"})[0]
        self.assertIn("接口 passForm002 报错的返回里有 details，可没写它有哪些字段", what)
        self.assertIn("design/api.json", what)
        self.assertNotIn("那一层有", what)
        (_, what, _), = self.told_in_states("| x | y | `passForm002.remark` |", {"type": "object"})[0]
        self.assertIn("没有它，那一层有 id、note", what)

    def test_the_operation_drops_a_field(self):
        def spoil(files):
            del files["design/api.json"]["components"]["schemas"]["Form002"]["properties"]["note"]
        self.one(spoil, "断链", "getForm002.note", "package/design/pages/P-04.md:15")

    def test_the_operation_drops_a_role(self):
        def drop(route, method, role):
            return lambda files: files["design/api.json"]["paths"][route][method]["x-roles"].pop(role)
        self.one(drop("/api/form_002/{id}", "get", "员工"), "断链", "P-04 给 员工 用，可它用的接口 getForm002 的 x-roles 里没有 员工", "package/design/pages/P-04.md:5")

        def swap(files):
            files["design/api.json"]["paths"]["/api/form_002/{id}"]["post"]["x-roles"] = {"仓库": "全部"}
        self.one(swap, "断链", "P-04 的“动作”说 passForm002 给 主管 用", "package/design/pages/P-04.md:20")

    def test_every_operation_tried_by_every_role(self):
        def untold(files):
            for b in files["acceptance.json"]:
                b["covers"] = [c for c in b.get("covers", []) if c != "passForm002:roles"]
        self.one(untold, "没覆盖", "接口 passForm002 没有哪条行为拿每个角色试它", "package/acceptance.json")

        def exempt(files):
            untold(files)
            files["design/api.json"]["paths"]["/api/form_002/{id}"]["post"]["x-caller"] = "worker"
        self.assertFalse([b for b in self.look(exempt)[0] if "每个角色" in str(b)])

        def open_to_all(files):
            untold(files)
            files["design/api.json"]["paths"]["/api/form_002/{id}"]["post"]["x-roles"] = {"公开": "全部"}
        self.assertFalse([b for b in self.look(open_to_all)[0] if "每个角色" in str(b)])

        def bare(files):
            del files["design/api.json"]["paths"]["/api/form_002/{id}"]["post"]["x-roles"]
        self.assertTrue([b for b in self.look(bare)[0] if "要拿每个角色试 passForm002，可它没写 x-roles" in str(b)])

    def test_an_example_with_a_column_the_table_lacks(self):
        def spoil(files):
            files["examples/form_003.json"][1]["amount"] = files["examples/form_003.json"][1].pop("quantity")
        self.one(spoil, "断链", "表 form_003 没有 amount 这一列", "package/examples/form_003.json:")

    def test_a_status_without_an_example(self):
        def spoil(files):
            files["examples/form_003.json"].pop()
        bad, notes = self.look(spoil)
        self.assertEqual(bad, [])
        self.assertIn("样例数据每个状态至少要一条：form_003.status 缺 passed", notes)

    def test_everything_at_once(self):
        """几类一起坏，一次全报出来；一类太多就合成一条。"""
        def spoil(files):
            files["requirements.json"] = files["requirements.json"][:6]
            files["explore/background.json"].pop()
            files["examples/form_999.json"] = []
            for name in [n for n in files if n.startswith("design/pages/")]:
                files[name] = files[name].replace(".quantity`", ".count`")
        bad, _ = self.look(spoil)
        kinds = [name for name, what, _ in bad if "同一类共" in what]
        self.assertEqual(kinds, ["没去处", "断链"])
        self.assertTrue(any("没有 form_999 这张表" in what for _, what, _ in bad))


class Speed(unittest.TestCase):
    def test_a_real_sized_package(self):
        """三十万字、三百个接口、两千条行为，全查一遍不到 5 秒。"""
        sources, files = big(things=75, more=16, padding=640)
        self.assertGreater(len(sources["PRD.md"]), 280_000)
        self.assertGreater(len(files["acceptance.json"]), 2000)
        with tempfile.TemporaryDirectory() as folder:
            write(folder, {"sources/" + k: v for k, v in sources.items()})
            write(Path(folder) / "package", files)
            project = base.Project(folder)
            begin = time.process_time()
            self.assertEqual([p.what for p in plan.Package(project).check(8)], [])
            took = time.process_time() - begin
        print(json.dumps({"字": len(sources["PRD.md"]), "行为": len(files["acceptance.json"]), "秒": round(took, 2)}, ensure_ascii=False))
        self.assertLess(took, 5)


if __name__ == "__main__":
    unittest.main()
