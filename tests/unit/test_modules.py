"""大包：同名目录合起来读、模块表、next 说轮到谁、整包评审一次三份、成包时合成一份。"""
import copy
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

import context  # noqa: F401
import base
import modules
import named
import plan
from big import MODULES, big, by_module
from support import REPO, Case, faced, make_skill, package_files, write

SOURCES, SMALL = big()
FILES = by_module(SMALL)
SPLIT = ("decisions", "requirements", "acceptance", "spec", "model", "design/api", "design/data")


class Whole(Case):
    """带着真的模板，从 init 走到成包；每一步都先问 next，照它说的做。"""

    def run_tool(self, *args, **more):
        return self.ordexa("--root", str(self.root), *args, tool=self.tool, **more)

    def put(self, *starts, only=lambda name: True):
        write(self.root / "package", {k: v for k, v in FILES.items() if k.startswith(starts) and only(k)})

    def says(self, *wanted, without=()):
        said = self.run_tool("next")
        for one in wanted:
            self.assertIn(one, said)
        for one in without:
            self.assertNotIn(one, said)

    def turn(self, step, public, mine):
        """一圈：公共部分 → 各模块交回 → 查漏。"""
        self.says("先写公共部分", "package/" + public[0], "“每一步公共部分写什么”", without=["没交回"])
        self.put(*public)
        self.says("还差 3 个模块没交回第 %d 步：01 申领、02 库存、03 采购" % step, "module-author.md" if step == 3 else f"“做第 {step} 步”", f"construction/modules/01-{step}.md", "“每一步怎么转一圈”")
        self.put(*mine)
        for m in ("01", "03"):
            write(self.root / "construction/modules", {f"{m}-{step}.md": "写了"})
        self.says("还差 1 个模块没交回第 %d 步：02 库存" % step, without=["01 申领", "03 采购"])
        write(self.root / "construction/modules", {f"02-{step}.md": ""})
        self.says("还差 1 个模块", without=["都交回了"])
        write(self.root / "construction/modules", {f"02-{step}.md": "写了"})
        self.says("各模块都交回了", f"check {step}")
        said = self.run_tool("check", str(step))
        for line in [x for x in said.splitlines() if x.startswith("提醒：")]:
            self.assertRegex(line, "条需求写了|超过 10 张|提醒：排班：|show roles", "好的样品不该有别的提醒")

    def test_from_init_to_the_package(self):
        write(self.box / "资 料", SOURCES)
        self.tool = make_skill(self.box / "技 能") / "tool/ordexa.py"
        shutil.copytree(str(REPO / "templates"), str(self.box / "技 能/templates"))
        self.run_tool("init", str(self.box / "资 料"))
        write(self.root, {"construction/style/review.md": "样品：看过样板了"})
        package = self.root / "package"
        for stem in SPLIT:  # 0-modules.md 里的那几句 mv
            (package / stem).mkdir(parents=True, exist_ok=True)
            old, = package.glob(stem + ".*")
            old.rename(package / stem / ("00" + old.suffix))
        self.put("surfaces.json", "decisions/", "requirements/", "explore/background.json")
        self.run_tool("check", "1")
        self.says("第 2 步", without=["写不下来"])  # 72 条还不到线；要不要切，写包的人也可以自己定
        self.put("explore/")
        self.assertNotIn("先切模块", self.run_tool("check", "2"))
        self.put("modules.json")
        self.assertNotIn("提醒", self.run_tool("check", "2"))
        self.turn(3, ["spec/00.md", "design/rules.json", "DECISIONS.md"], ["spec/"])
        self.turn(4, ["model/00.md"], ["model/"])
        self.says("review model")
        self.run_tool("review", "model")
        self.assertIn("`package/model/`", self.request("reviews/model/1-package-auditor"))
        self.answer()
        self.run_tool("review", "model")
        self.turn(5, ["design/system.md", "design/tokens.css", "demo/"], ["design/pages/", "design/look/"])
        self.turn(6, ["design/architecture.md", "design/external.md", "commands.json", "deploy.json", "design/api/00.json", "design/data/00.sql"], ["design/api/", "design/data/"])
        self.turn(7, ["plan.json"], ["acceptance/", "tasks/", "examples/"])
        self.put("START.md")
        self.run_tool("check", "8")
        self.three_reviews()
        self.unpacked()

    def three_reviews(self):
        self.run_tool("review", "package")
        folder = self.root / "construction/reviews/package"
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["1-cards", "1-pages", "1-sources"])
        for role, face in {"sources": "对原文", "cards": "拿卡开工", "pages": "走页面和旅程"}.items():
            text = self.request(f"reviews/package/1-{role}")
            self.assertIn("roles/package-auditor.md", text)
            self.assertIn(f"看哪一面：**{face}**", text)
            self.assertIn("01 申领、02 库存、03 采购", text)
            self.assertIn(f'"role": "{role}"', text)
        self.answer({"id": "F1", "level": "must", "where": "package/model/01.md:1", "what": "a", "repro": "b", "expected": "c"}, only="1-cards")
        self.answer({"id": "F1", "level": "should", "where": "package/model/01.md:1", "what": "a"}, only="1-pages", verdict="changes")  # 只有建议的不用再派
        self.answer()
        self.run_tool("review", "package", ok=1, says="F1")
        write(self.root / "package", {"model/01.md": "# 模块 01 的对象，改过"})
        self.run_tool("review", "package")
        self.assertEqual(sorted(p.name for p in folder.iterdir() if p.name.startswith("2-")), ["2-cards"])
        self.assertIn("看哪一面：**拿卡开工**", self.request("reviews/package/2-cards"))
        self.answer()
        self.run_tool("review", "package")

    def unpacked(self):
        will = named.packed(plan.Package(base.Project(self.root)))
        self.run_tool("pack", says="成包了")
        archive, = self.root.glob("*.zip")
        with zipfile.ZipFile(archive) as stream:
            stream.extractall(str(self.box / "包"))
        package = self.box / "包/package"
        self.assertEqual(sorted(p.name for p in (package / "design").iterdir() if p.name.startswith(("api", "data"))), ["api.json", "data.sql"])
        self.assertTrue((package / "acceptance/01.json").is_file())
        self.assertEqual(will, {p.relative_to(package).as_posix() for p in package.rglob("*") if p.is_file()}, "查漏时算的和成包真放的要一样")
        api = json.loads((package / "design/api.json").read_text(encoding="utf-8"))
        self.assertEqual(api["paths"]["/api/form_003"]["get"]["x-module"], "03")
        self.assertNotIn("00.json", json.dumps(api))
        self.ordexa("check", tool=package / "tool/ordexa.py", says="没有漏的")
        said = self.ordexa("show", "T-01002", tool=package / "tool/ordexa.py")
        for wanted in ("createForm001", "create table form_002", "B-0100005", "reserve(tx, lines)", "components/schemas/Error"):
            self.assertIn(wanted, said)


class Look(unittest.TestCase):
    def look(self, spoil=None, files=FILES, sources=SOURCES, upto=8, building=False):
        files = copy.deepcopy(files)
        if spoil:
            spoil(files)
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder) / ("package" if building else "") / "sources"
            write(home, sources)
            write(Path(folder) / "package", files if building else faced(files))
            if building:
                write(Path(folder) / "package", {"MANIFEST.json": {"files": {}}})
                write(folder, {"START.md": "开始"})
            project = base.Project(folder)
            return [(p.name, p.what, p.where) for p in plan.Package(project).check(upto)], project.notes

    def one(self, spoil, name, what, *where, **more):
        bad, _ = self.look(spoil, **more)
        self.assertEqual(len(bad), 1, bad)
        self.assertEqual(bad[0][0], name)
        self.assertIn(what, bad[0][1])
        for one in where:
            self.assertIn(one, bad[0][2])

    def reminded(self, spoil, what, times=1, **more):
        bad, notes = self.look(spoil, **more)
        self.assertEqual(bad, [])
        self.assertEqual(len([n for n in notes if what in n]), times, notes)


def line_of(name, wanted, files=FILES):
    text = files[name] if isinstance(files[name], str) else json.dumps(files[name], ensure_ascii=False, indent=1)
    return f"package/{name}:{next(n for n, line in enumerate(text.splitlines(), 1) if wanted in line)}"


class Folders(Look):
    def test_as_written(self):
        self.assertEqual(self.look()[0], [])

    def test_file_and_folder_both(self):
        def spoil(files):
            files["acceptance.json"] = []
        self.one(spoil, "格式不对", "acceptance.json 和 acceptance/ 都有", "package/acceptance.json", "package/acceptance/", "03.json")

    def test_broken_piece_is_named(self):
        def spoil(files):
            files["requirements/07.json"] = "[{"
        self.one(spoil, "格式不对", "requirements/07.json 读不出来", "package/requirements/07.json")

    def test_same_id_in_two_files(self):
        def spoil(files):
            files["acceptance/03.json"][2]["id"] = files["acceptance/01.json"][0]["id"]
        bad, _ = self.look(spoil)
        self.assertIn(("格式不对", "编号 B-0100001 用了两次"), [b[:2] for b in bad])
        self.assertTrue(any("package/acceptance/03.json:" in b[2] for b in bad if "用了两次" in b[1]), bad)

    def test_same_operation_table_component_and_journey(self):
        def spoil(files):
            files["design/api/03.json"]["paths"]["/api/form_001"] = copy.deepcopy(files["design/api/01.json"]["paths"]["/api/form_001"])
            files["design/api/03.json"]["components"]["schemas"]["Form001"] = {"type": "string"}
            files["design/data/03.sql"] += "create table form_001 (id text);\n"
            files["model/03.md"] += "\n### J-0001 又一条\n"
        bad, _ = self.look(spoil)
        for what, *places in (("接口 GET /api/form_001 在两个文件里都有", "design/api/01.json:", "design/api/03.json:"), ("components/schemas/Form001 在两个文件里都有", "design/api/01.json:", "design/api/03.json:"),
                              ("表 form_001 在两个文件里都建了", "design/data/01.sql:1", "design/data/03.sql:"), ("旅程 J-0001 在两个文件里都有", "model/00.md:2", "model/03.md:2")):
            found = [b for b in bad if what in b[1]]
            self.assertEqual(len(found), 1, bad)
            for place in places:
                self.assertIn("package/" + place, found[0][2])

    def test_a_module_that_was_not_written(self):
        """modules.json 里列了的模块，规格、模型缺哪个就报哪个。"""
        self.one(lambda files: files.pop("model/02.md"), "缺文件", "还缺 package/model/02.md", upto=4)
        def two(files):
            del files["spec/01.md"]
            del files["spec/03.md"]
        self.one(two, "缺文件", "还缺 package/spec/01.md、package/spec/03.md", upto=3)

    def test_the_old_troubles_point_into_the_folder(self):
        def field(files):
            del files["design/api/02.json"]["components"]["schemas"]["Form002"]["properties"]["note"]
        self.one(field, "断链", "getForm002.note", "package/design/pages/P-02004.md:15")

        def role(files):
            files["design/api/02.json"]["paths"]["/api/form_002/{id}"]["get"]["x-roles"].pop("员工")
        self.one(role, "断链", "P-02004 给 员工 用", "package/design/pages/P-02004.md:5")

        def source(files):
            files["requirements/02.json"][1].update(source=[], origin="added")
        self.one(source, "没去处", "超过 21 件不收", "sources/PRD.md:")

        def number(files):
            files["requirements/02.json"][1]["text"] = files["requirements/02.json"][1]["text"].replace("21", "12")
        self.reminded(number, "指着它的 R 和 D 里都没写")

        def line(files):
            files["requirements/02.json"][1]["source"].append("PRD.md:99999")
        self.one(line, "出处不对", "R-02002", line_of("requirements/02.json", '"R-02002"'))

    def test_a_key_to_a_table_built_later(self):
        def late(files):
            files["design/data/01.sql"] = files["design/data/01.sql"].replace("note text", "note text,\n  other bigint references form_002(id)", 1)
        self.reminded(late, "外键指到了后面才建的表")

        def fine(files):
            files["design/data/02.sql"] = files["design/data/02.sql"].replace("note text", "note text,\n  other bigint references form_001(id)", 1)
        self.reminded(fine, "外键", 0)

    def test_the_last_statement_without_a_semicolon(self):
        with tempfile.TemporaryDirectory() as folder:
            write(Path(folder) / "package", {"design/data/01.sql": "create table a (id int) -- 忘了分号", "design/data/02.sql": "create table b (id int);"})
            text = plan.Package(base.Project(folder)).merged_sql()
            write(Path(folder) / "两", {"package/design/data.sql": text})
            self.assertEqual({k: v["module"] for k, v in plan.Package(base.Project(Path(folder) / "两")).tables().items()}, {"a": "01", "b": "02"})


class Table(Look):
    def test_no_modules_means_nothing_new(self):
        _, notes = self.look(files=package_files(), sources={"PRD.md": "库存不能是负数\n"}, upto=2)
        self.assertFalse([n for n in notes if "模块" in n])

    def test_a_long_source_or_many_needs_are_reminded(self):
        self.reminded(None, "资料有 40,000 字，一个会话写不下来", files=package_files(), sources={"PRD.md": "库存不能是负数。" * 5000 + "\n"}, upto=2)
        def many(count):
            row = SMALL["requirements.json"][0]
            return {**SMALL, "requirements.json": [{**row, "id": f"R-{n:03}", "scope": "in"} for n in range(1, count + 1)]}
        for count, step, times in ((100, 2, 0), (101, 2, 1), (101, 3, 0)):
            notes = self.look(files=many(count), upto=step)[1]
            self.assertEqual(len([n for n in notes if "范围内的需求有 101 条，一个会话写不下来" in n]), times, notes)
        with tempfile.TemporaryDirectory() as folder:
            write(Path(folder), {"sources/PRD.md": "x\n"})
            write(Path(folder) / "package", many(101))
            said, = modules.hint(plan.Package(base.Project(folder)), 2)
            self.assertIn("范围内的需求有 101 条，对完账接着切模块", said)
            self.assertIn("“第 2 步：对账，切模块”", said)

    def test_short_ids_from_before_the_cut(self):
        """切模块之前编的 P-09、R-001、D-09 留着，算公共的，不报断链。"""
        def spoil(files):
            files["design/pages/P-09.md"] = files["design/pages/P-02003.md"].replace("P-02003", "P-09")
            files["decisions/00.json"] = [*files.get("decisions/00.json", []), {**files["decisions/03.json"][0], "id": "D-09"}]
        self.assertFalse([b for b in self.look(spoil, upto=5)[0] if "哪个模块" in b[1]])

    def test_the_table_itself(self):
        def row(**change):
            return lambda files: files["modules.json"][1].update(change)
        self.one(row(uses=["09"]), "断链", "模块 02 的 uses 写了 09，没有这个模块", line_of("modules.json", '"id": "02"'), upto=2)
        self.one(row(uses=["02"]), "断链", "那是它自己", upto=2)
        self.one(row(uses=["03"]), "断链", "02 → 03 → 02", "package/modules.json", upto=2)
        self.one(row(id="2"), "格式不对", "第 2 个模块（2）的编号要写两位数字，还要有 title", "package/modules.json")
        self.one(row(id="01"), "格式不对", "第 2 个模块（01）的编号用了两次", "package/modules.json")
        self.one(lambda files: files.update({"modules.json": []}), "格式不对", "一个模块都没有", "package/modules.json")

    def test_an_id_of_no_module(self):
        def spoil(files):
            files["design/pages/P-0901.md"] = files["design/pages/P-02003.md"].replace("P-02003", "P-0901")
        self.one(spoil, "断链", "页面 P-0901 的前两位 09 不是哪个模块的编号", "package/design/pages/P-0901.md", upto=5)

        def rows(files):
            files["acceptance/03.json"].append({**files["acceptance/03.json"][0], "id": "B-0800001"})
            files["decisions/03.json"][0]["id"] = "D-0801"
            files["model/03.md"] += "\n### J-0801 走\n"
            files["plan.json"]["starts"][1]["units"][0]["id"] = "U-08003"
        bad, _ = self.look(rows)
        for ident, place in (("行为 B-0800001", "acceptance/03.json:"), ("决定 D-0801", "decisions/03.json:"), ("旅程 J-0801", "model/03.md:2"), ("块 U-08003", "plan.json:")):
            self.assertTrue(any(f"{ident} 的前两位 08" in b[1] and place in b[2] for b in bad), (ident, bad))

    def test_the_old_short_decisions_are_public(self):
        def spoil(files):
            files["decisions/00.json"] = [{**files["decisions/01.json"][0], "id": "D-07"}, *files["decisions/00.json"]]
        self.assertEqual(self.look(spoil)[0], [])

    def test_a_row_in_the_wrong_file(self):
        def spoil(files):
            files["acceptance/01.json"].append(files["acceptance/03.json"].pop())
        self.reminded(spoil, "却写在另一个模块的文件里：B-030")

    def test_a_sample_block_holds_cards_of_several_modules(self):
        def spoil(files):
            units = files["plan.json"]["starts"][1]["units"]
            units[0].update(id="U-0002")
            units[0]["tasks"] += units.pop(4)["tasks"]
        self.assertEqual(self.look(spoil)[0], [])

    def test_needs_without_a_module(self):
        def bare(files):
            del files["requirements/07.json"][2]["module"]
        self.one(bare, "没归属", "需求 R-07003 没有写归哪个模块", line_of("requirements/07.json", '"R-07003"'), upto=2)

        def later(files):
            bare(files)
            files["requirements/07.json"][2]["scope"] = "later"
        self.assertEqual(self.look(later, upto=2)[0], [])

        def unknown(files):
            files["requirements/07.json"][2]["module"] = "07"
        self.one(unknown, "断链", "需求 R-07003 归的模块 07 不存在", "package/requirements/07.json:", upto=2)

        def every(files):
            for name in [n for n in files if n.startswith("requirements/")]:
                for row in files[name]:
                    del row["module"]
        self.one(every, "没归属", "同一类共 72 处", upto=2)

    def test_old_single_requirements_with_a_module(self):
        """已经编成 R-001、没有拆开的大包也认。"""
        files = copy.deepcopy(FILES)
        rows = [r for name in sorted(n for n in files if n.startswith("requirements/")) for r in files.pop(name)]
        text, names = json.dumps(files, ensure_ascii=False), {r["id"]: f"R-{n:03}" for n, r in enumerate(rows, 1)}
        for old, new in names.items():
            text = text.replace(old, new)
        files = {**json.loads(text), "requirements.json": [{**r, "id": names[r["id"]]} for r in rows]}
        self.assertEqual(self.look(files=files)[0], [])

    def test_a_table_of_two_modules(self):
        def twice(files):
            files["modules.json"][2]["tables"].append("form_002")
        self.one(twice, "没归属", "表 form_002 归了两个模块：02 库存、03 采购", line_of("modules.json", '"id": "02"'), line_of("modules.json", '"id": "03"'), upto=6)

        def nobody(files):
            files["modules.json"][1]["tables"].remove("form_002")
        self.one(nobody, "没归属", "表 form_002 没有归哪个模块", "package/design/data/02.sql:1", upto=6)

        def missing(files):
            files["modules.json"][1]["tables"].append("stock")
        self.one(missing, "断链", "模块 02 库存 的表 stock 不存在", "package/modules.json:", upto=6)

        def elsewhere(files):
            files["modules.json"][1]["tables"].remove("form_002")
            files["modules.json"][0]["tables"].append("form_002")
        self.one(elsewhere, "没归属", "归 01 申领，却写在 02 的文件里", "package/design/data/02.sql:1", upto=6)

    def test_writing_a_table_of_another_module(self):
        def spoil(files):
            files["plan.json"]["handoffs"] = []
        self.one(spoil, "断链", "01 申领 的接口 createForm001 写了 02 库存 的表 form_002，没有一条交接", line_of("design/api/01.json", '"createForm001"'))

        def other(files):
            files["plan.json"]["handoffs"][0].update({"from": "T-0001"})
        self.one(other, "断链", "createForm001 写了 02 库存 的表 form_002")

        def reads(files):
            spoil(files)
            tables = files["design/api/01.json"]["paths"]["/api/form_001"]["post"]["x-tables"]
            tables.update(read=["form_001", "form_002"], write=["form_001"])
        self.assertEqual(self.look(reads)[0], [])

    def test_a_page_calls_another_module(self):
        def spoil(files):
            files["design/pages/P-02003.md"] = files["design/pages/P-02003.md"].replace("operations: ", "operations: listForm003, ")
        self.reminded(spoil, "02 库存 要加 03（P-02003 用 listForm003）", upto=6)

        def allowed(files):
            files["design/pages/P-01001.md"] = files["design/pages/P-01001.md"].replace("operations: ", "operations: listForm002, ")
        self.reminded(allowed, "uses 里没写", 0, upto=6)

    def test_the_builder_judges_the_same(self):
        """合成一份以后，施工方看到的模块、表的归属和报错都一样。"""
        with tempfile.TemporaryDirectory() as folder:
            write(folder, {"sources/PRD.md": SOURCES["PRD.md"]})
            write(Path(folder) / "package", FILES)
            merged = plan.Package(base.Project(folder)).merged()
        files = {**{k: v for k, v in FILES.items() if not k.startswith(("design/api/", "design/data/"))}, **merged}
        self.assertEqual(self.look(files=files, building=True)[0], [])

        def spoil(files):
            files["plan.json"]["handoffs"] = []
        self.one(spoil, "断链", "01 申领 的接口 createForm001 写了 02 库存 的表 form_002", "package/design/api.json:", files=files, building=True)

    def test_everything_at_once(self):
        def spoil(files):
            files["plan.json"]["handoffs"] = []
            files["modules.json"][2]["tables"].append("form_005")
            files["modules.json"][1]["uses"] = ["09"]
            del files["requirements/07.json"][2]["module"]
        bad, _ = self.look(spoil)
        self.assertEqual([b[0] for b in bad], ["断链", "没归属", "没归属", "断链"], bad)


class Shapes(Look):
    def test_any_value_of_any_type(self):
        """模块表和分开的接口文件里，任何位置写成任何类型，都不许抛 Python 的错。"""
        def spots(value, path=()):
            yield path
            for key, inner in value.items() if isinstance(value, dict) else enumerate(value[:2]) if isinstance(value, list) else ():
                yield from spots(inner, path + (key,))
        api = {"openapi": "3.1.0", "paths": {"/api/a": {"get": {"operationId": "a", "x-requirements": ["R-001"], "x-caller": "worker", "x-tables": {"read": ["a"], "write": ["b"]}, "responses": {"200": {}}}}},
               "components": {"schemas": {"A": {"type": "object"}}}, "tags": [{"name": "x"}]}
        files = package_files()
        del files["design/api.json"]
        files.update({"modules.json": [{"id": "01", "title": "甲", "tables": ["a"], "uses": ["02"]}, {"id": "02", "title": "乙", "tables": ["b"], "uses": []}],
                      "design/api/00.json": copy.deepcopy(api), "design/api/01.json": api, "design/data/01.sql": "create table a (id int);", "design/data/02.sql": "create table b (id int);"})
        files["design/api/00.json"]["paths"] = {}
        with tempfile.TemporaryDirectory() as folder:
            write(folder, {"sources/PRD.md": "库存不能是负数\n"})
            write(Path(folder) / "package", files)
            for name in ("modules.json", "design/api/01.json"):
                for path in spots(files[name]):
                    for new in (None, 7, "x", [], {}, [7], {"x": 7}, True):
                        data = [copy.deepcopy(files[name])]
                        at = data
                        for key in (0, *path)[:-1]:
                            at = at[key]
                        at[(0, *path)[-1]] = new
                        write(Path(folder) / "package", {name: data[0]})
                        with self.subTest(name, path=path, new=new):
                            pack = plan.Package(base.Project(folder))
                            pack.check(8)
                            pack.merged()
                write(Path(folder) / "package", {name: files[name]})


class Named(Look):
    """写着 package/… 的文件，照成包以后的样子要真有。"""

    def say(self, line, name="tasks/T-02003.md"):
        def spoil(files):
            files[name] += line + "\n"
        return spoil, f"package/{name}:{FILES[name].count(chr(10)) + 1}"

    def test_the_pieces_are_gone_after_packing(self):
        for word in ("design/api/03.json", "design/data/03.sql", "design/api/"):
            spoil, where = self.say(f"- `package/{word}` 的几个接口")
            self.one(spoil, "断链", f"package/{word.rstrip('/')} 成包以后没有", where)

    def test_every_kind_of_text_is_read(self):
        for name in ("design/pages/P-01001.md", "spec/03.md", "model/02.md"):
            files = copy.deepcopy(FILES)
            files[name] += "\n见 package/design/no.md。\n"
            bad, _ = self.look(files=files)
            self.assertEqual([(b[0], b[1], b[2].rsplit(":", 1)[0]) for b in bad], [("断链", "package/design/no.md 成包以后没有", f"package/{name}")])

    def test_missing_ones(self):
        for word in ("tasks/T-0999.md", "spec.md", "START.md", "guide/9-none.md", "sources/别的.md", "design/pages/首页.md", "design/nothing", "examples/*.csv", "design/pages/P-88.md", "guides/plan/7-tasks.md"):
            spoil, where = self.say(f"先读 `package/{word}` 第 2 节")
            self.one(spoil, "断链", f"package/{word} 成包以后没有", where)

    def test_bold(self):
        spoil, where = self.say("读 **package/spec/03.md** 和 **package/spec/08.md**")
        self.one(spoil, "断链", "package/spec/08.md 成包以后没有", where)

    def test_what_is_really_there(self):
        lines = ["`package/spec/03.md` 第 4 节；package/model/00.md里的状态表，package/design/api.json。", "package/design/data.sql:12-30、[页面](package/design/pages/P-02003.md#字段)", "`package/tool/ordexa.py`、`package/guide/1-task.md`、`package/roles/final-auditor.md`、`package/MANIFEST.json`",
                 "`package/sources/PRD.md:12`、package/sources/附件 一（新）.md 第 3 段", "package/design/pages/里每一页，package/design/pages/、`package/`，package/examples/*.json", "package/spec/01.md/02.md，package/tasks/T-02003，./package/spec/00.md",
                 "package/tasks/T-xx.md、package/spec/<模块>.md、package/tasks/T-….md、package/design/api/{模块}.json"]
        spoil, _ = self.say("\n".join(lines))
        self.assertEqual(self.look(spoil, sources={**SOURCES, "附件 一（新）.md": "# 附件\n"})[0], [])

    def test_what_is_not_looked_at(self):
        spoil, _ = self.say("P-99.md、design/api/03.json、新建 `src/orders/new.ts`、`src/package/none.ts`、`packages/none.ts`、https://x.cn/package/none.md、subpackage/none.md、@x/package/none.md")
        self.assertEqual(self.look(spoil)[0], [])

    def test_the_starter_goes_along(self):
        def spoil(files):
            files["commands.json"]["starter"] = "node-next"
            files["tasks/T-0001.md"] += "抄 `package/starter/package.json`、`package/starter/tests/support/axe.ts`\n"
        self.assertEqual(self.look(spoil)[0], [])

        def left(files):
            files["commands.json"]["starter"] = "node-next"
            files["tasks/T-0001.md"] += "抄 `package/starter/deploy.json`\n"
        self.one(left, "断链", "package/starter/deploy.json 成包以后没有", "package/tasks/T-0001.md:")

    def test_the_builder_looks_at_the_folder(self):
        files = {**package_files(), "guide/1-task.md": "x"}
        files["tasks/T-02.md"] += "`package/guide/1-task.md`、`package/sources/PRD.md`、`package/plan.json`\n"
        self.assertEqual(self.look(files=files, sources={"PRD.md": "库存不能是负数\n"}, building=True)[0], [])
        files["tasks/T-02.md"] += "`package/guide/2-review.md`\n"
        self.one(None, "断链", "package/guide/2-review.md 成包以后没有", "package/tasks/T-02.md:", files=files, sources={"PRD.md": "库存不能是负数\n"}, building=True)


class NextInASmallPackage(Case):
    def test_first_step_with_long_sources(self):
        write(self.box / "资 料", {"PRD.md": "库存不能是负数。" * 5000 + "\n"})
        tool = make_skill(self.box / "技 能") / "tool/ordexa.py"
        self.ordexa("--root", str(self.root), "init", str(self.box / "资 料"), tool=tool)
        said = self.ordexa("--root", str(self.root), "next", tool=tool)
        self.assertIn("资料有 40,000 字", said)
        self.assertIn("“第 1 步：分章登记”", said)


class Speed(unittest.TestCase):
    def test_a_real_sized_package(self):
        """三十万字、三百个接口、两千条行为，按模块分开，全查一遍不到 5 秒。"""
        import time
        sources, files = big(things=75, more=16, padding=640)
        files = by_module(files)
        with tempfile.TemporaryDirectory() as folder:
            write(folder, {"sources/" + k: v for k, v in sources.items()})
            write(Path(folder) / "package", files)
            begin = time.process_time()
            pack = plan.Package(base.Project(folder))
            self.assertEqual([p.what for p in pack.check(8)], [])
            took = time.process_time() - begin
            count = {"字": len(sources["PRD.md"]), "行为": len(pack.behaviors()), "接口": len(pack.operations()), "模块": len(MODULES), "秒": round(took, 2)}
        print(json.dumps(count, ensure_ascii=False))
        self.assertGreaterEqual(count["接口"], 300)
        self.assertGreater(count["行为"], 2000)
        self.assertLess(took, 5)


if __name__ == "__main__":
    unittest.main()
