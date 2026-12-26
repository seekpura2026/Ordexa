#!/usr/bin/env python3
"""面：surfaces.json 的查漏、尺寸只写一处、几个目录各跑各的、没跑的一路带到最后（设计 3.9）。浏览器用 fake_playwright.py 冒充。"""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import context  # noqa: F401
import base
import lines
import plan
import release
import show
import state
import tries
from support import REPO, RUNNER, Case, behavior, card, deploy_plan, face, git, make_skill, nodded, package_files, three_starts, write

HELPER = "export async function checkState() {}\n"
AXE = "export async function expectNoA11yViolations() {}\n"
PAGE = "---\nid: {id}\nroute: {route}\ntitle: 页 {id}\nroles: 员工\nrequirements: R-001\noperations:\nstates: 默认, 空的\n{more}---\n"


def layer(place="", files="tests/e2e/**/*.page"):
    runner = f"{sys.executable} {'../' * bool(place)}fake_playwright.py"
    return {"run": runner, "kind": "playwright", "files": [f"{place + '/' if place else ''}{files}"], **({"in": place} if place else {})}


def two():
    """后台加小程序：两个面、两组宽度、两个目录。"""
    files = package_files()
    files["surfaces.json"] = [
        face("admin", sizes=[390, 1280], keeps="订单在库里"),
        face("weapp", "weapp", sizes=[320, 375, 430], keeps="不存，都在服务端", first="weapp",
             not_run=[{"what": "真机里走一遍", "needs": "N-01"}])]
    files["commands.json"]["test"].update(e2e=layer(), weapp=layer("weapp"))
    files["commands.json"]["test"]["unit"]["exam"] = "tests/four.exam"
    files["commands.json"]["open"] = "true"
    files["commands.json"]["code"].append("weapp/src/**")
    files["design/pages/P-01.md"] = PAGE.format(id="P-01", route="/", more="surface: admin\n")
    files["design/pages/P-02.md"] = PAGE.format(id="P-02", route="/index.html", more="surface: weapp\n")
    files["design/system.md"], files["design/tokens.css"], files["demo/index.html"] = "白底", ":root{}", "<h1>x</h1>"
    files["model.md"] = "模型\n### J-01 走一遍\n### J-02 扫码走一遍\n"
    files["acceptance.json"] = [behavior("B-001"), behavior("B-002", layer="e2e", page="P-01", states=["默认", "空的"], journey="J-01"),
                                behavior("B-003", layer="weapp", page="P-02", states=["默认", "空的"], journey="J-02")]
    files["tasks/T-01.md"] = card("T-01", "B-001")
    files["tasks/T-02.md"] = card("T-02", "B-002, B-003", "T-01", pages="P-01, P-02", files="src/**, tests/**, weapp/**")
    files["plan.json"]["starts"][1]["units"][0]["journeys"] = ["J-01", "J-02"]
    files["plan.json"]["needs"] = [{"id": "N-01", "what": "小程序 AppID", "who": "负责人", "before": "T-02", "until": "用测试号"}]
    files["DECISIONS.md"] = "# 给负责人\n## 要您给的\n- N-01 小程序 AppID\n## 这个包没有做的检查\n- 没跑：真机里走一遍\n"
    return nodded(files)


FOUR = {"tests/four.exam": "B-9901 会过 | 1 == 1\nB-9902 会失败 | 1 == 2\nB-9903 跳过 | skip\nB-9904 崩掉 | no_such_name\n"}


def cli(keeps="不存，只读输入的文件"):
    """一个命令行：没有页面，没有接口。"""
    files = package_files()
    files["surfaces.json"] = [face("cli", "unit", "敲", title="命令行", enter="supplies --help", keeps=keeps)]
    files["commands.json"]["test"]["unit"]["exam"] = "tests/four.exam"
    return files


class Looks(unittest.TestCase):
    """只查漏，不走施工。"""

    def look(self, files, sources="会算库存\n", upto=8, building=False):
        with tempfile.TemporaryDirectory() as folder:
            write(Path(folder) / ("package" if building else ""), {"sources/PRD.md": sources})
            write(Path(folder) / "package", files)
            if building:
                write(folder, {"package/MANIFEST.json": {"files": {}}, "START.md": "开始"})
            pack = plan.Package(base.Project(folder))
            return [p.text() for p in pack.check(upto)], pack.project.notes, pack

    def refused(self, spoil, *says, files=None, **more):
        files = copy.deepcopy(files or two())
        spoil(files)
        bad, _, _ = self.look(files, **more)
        self.assertTrue(any(all(s in b for s in says) for b in bad), f"没有 {says}：{bad}")
        self.assertTrue(all("怎么改：" in b and len(b.split("怎么改：")[1]) > 4 for b in bad))

    def surface(self, number, **change):
        return lambda files: files["surfaces.json"][number].update(change)

    def test_as_written(self):
        bad, notes, pack = self.look(two())
        self.assertEqual(bad, [])
        self.assertFalse([n for n in notes if "没有做的检查" in n], notes)
        self.assertEqual(([s.name for s in pack.sizes("e2e")], [s.name for s in pack.sizes("weapp")]), (["390", "1280"], ["320", "375", "430"]))
        self.assertEqual(self.look(two(), building=True)[0], [])

    def test_first_step(self):
        early = {k: v for k, v in two().items() if k in ("decisions.json", "requirements.json")}
        self.refused(lambda f: None, "缺 surfaces.json", files=early, upto=1)
        rows = [{k: v for k, v in row.items() if k in ("id", "title", "used", "who", "enter")} for row in two()["surfaces.json"]]
        early["surfaces.json"] = rows
        self.assertEqual(self.look(early, upto=1)[0], [])
        self.refused(self.surface(1, used="点"), "weapp 的 used 写的是“点”", "看（人看屏幕）", files=early, upto=1)
        self.refused(self.surface(1, id="admin"), "'admin' 用了两次", files=early, upto=1)
        self.refused(self.surface(0, enter=""), "admin 缺 enter", files=early, upto=1)
        said = "要一个小程序。\n还要桌面版，和给别人用的 SDK。\nserver/app.py 是旧代码，apply 一下。\n"
        notes = "\n".join(self.look({**early, "surfaces.json": [{**rows[0], "title": "桌面程序"}]}, said, 1)[1])
        self.assertIn("资料里写着“小程序”（sources/PRD.md:1）", notes)
        self.assertIn("资料里写着“SDK”（sources/PRD.md:2）", notes)
        self.assertNotIn("“桌面”", notes)
        self.assertNotIn("“App”", notes)

    def test_six_things(self):
        for name in ("look", "first", "walk", "a11y", "keeps", "ship"):
            self.refused(self.surface(0, **{name: ""}), f"面 admin 缺 {name}")
        self.refused(self.surface(0, walk="e2f"), "admin 的 walk", "e2f 不存在")
        self.refused(self.surface(0, a11y="B-404"), "a11y：行为 B-404 不存在")
        self.refused(self.surface(0, a11y="看过了"), "a11y 写的是“看过了”")
        self.refused(self.surface(0, sizes=["390px"]), "'390px' 看不懂", "900x640@2")
        self.refused(self.surface(0, sizes=["900x640", "900x700"]), "两种都叫 900")

    def test_nobody_looks_at_a_page(self):
        self.refused(self.surface(1, a11y="没人看"), "面 weapp 是给人看的，a11y 却写着“没人看”", "写 axe", "B-…")

    def test_one_layer_one_set_of_sizes(self):
        def spoil(files):
            files["surfaces.json"][1].update(walk="e2e")
        self.refused(spoil, "admin、weapp 都在 e2e 层走，sizes 却不一样", "admin 是 390、1280；weapp 是 320、375、430", "分成两层")
        def unsaid(files):  # 没写的就是默认那三种，也算一组
            spoil(files)
            del files["surfaces.json"][0]["sizes"]
        self.refused(unsaid, "admin、weapp 都在 e2e 层走，sizes 却不一样", "admin 是 390、768、1280")

    def test_the_layer_it_is_first_built_in(self):
        """平时在源码上跑、走一遍用打好的包：两层同一组尺寸。哪个面都没提到的层不给。"""
        files = two()
        files["surfaces.json"] = [face("desk", walk="packed", first="e2e", sizes=["900x640", "1200x800"], keeps="存在用户自己那里：本机")]
        files["commands.json"]["test"].update(packed=layer(files="tests/packed/*.page"))
        pack = self.look(files)[2]
        self.assertEqual([pack.sizes_for(n) for n in ("packed", "e2e", "weapp")], ["900x640,1200x800", "900x640,1200x800", ""])

    def test_who_looks_at_a_block_without_pages(self):
        """后台加命令行：只做命令行的块也要产品审；只有后台的，没碰页面的块不派。"""
        files = two()
        files["tasks/T-02.md"] = card("T-02", "B-002, B-003", "T-01", files="src/**, tests/**, weapp/**")
        self.assertNotIn("product", self.look(files)[2].wanted(["T-02"]))
        files["surfaces.json"].append(face("cli", "unit", "敲", keeps="不存", title="命令行"))
        pack = self.look(files)[2]
        self.assertIn("product", pack.wanted(["T-02"]))
        self.assertIn("product", pack.wanted(["T-01"]))

    def test_examples_when_there_are_no_tables(self):
        """有接口、没有表：样例想叫什么就叫什么。接口提到了表，照旧按表名查。"""
        def api(files, tables):
            files["design/api.json"] = {"openapi": "3.1.0", "paths": {"/quote": {"post": {"operationId": "quote", "x-requirements": [], "x-tables": {"read": tables, "write": []}, "x-roles": {"公开": "都行"}, "x-caller": "external", "responses": {"200": {}}}}}}
            files["examples/quote.json"] = {"items": 3}
            return files
        self.assertFalse([b for b in self.look(api(cli(), []))[0] if "这张表" in b])
        self.refused(lambda f: api(f, ["prices"]), "没有 quote 这张表", files=cli())

    def test_a_command_walked_in_the_unit_layer(self):
        files = cli()
        files["surfaces.json"][0]["walk"] = "cli"
        files["commands.json"]["test"]["cli"] = {**files["commands.json"]["test"]["unit"], "files": ["tests/cli/*.check"]}
        self.refused(lambda f: None, "面 cli「命令行」没有一条旅程在 cli 层从头走到尾", '"layer":"cli"', "supplies --help", files=files)
        files["acceptance.json"][2]["layer"] = "cli"
        self.assertEqual(self.look(files)[0], [])

    def test_one_journey_counts_for_one_face(self):
        """几个面共用一层：一条没写 page 的旅程只抵一个面，写了 page 的只抵那一页的面。"""
        files = cli()
        files["surfaces.json"] += [face("night", "unit", "敲", keeps="不存", title="定时任务", first="unit"), face("lib", "unit", "调", keeps="不存", title="库", first="unit")]
        self.refused(lambda f: None, "cli「命令行」、night「定时任务」、lib「库」 都在 unit 层走，没写 page 的旅程只有 1 条", "一个面至少一条", files=files)
        files["acceptance.json"] += [behavior("B-008", journey="J-01"), behavior("B-009", journey="J-01")]
        files["tasks/T-02.md"] = files["tasks/T-02.md"].replace("B-002, B-003", "B-002, B-003, B-008, B-009")
        self.assertEqual(self.look(files)[0], [])
        # 两个看的面一层：后台的旅程不能替小程序算
        def share(files):
            files["surfaces.json"][1].update(walk="e2e", sizes=[390, 1280])
            files["acceptance.json"][2].update(layer="e2e")
            del files["acceptance.json"][2]["journey"]
        self.refused(share, "面 weapp「面 weapp」没有一条旅程在 e2e 层从头走到尾", "给「面 weapp」另写一条从它的入口进来的旅程")

    def test_a_journey_only_in_the_unit_layer(self):
        """第二条旅程只写在单测层，不算走到尾。"""
        files = cli()
        files["surfaces.json"][0]["walk"] = "cli"
        files["commands.json"]["test"]["cli"] = {**files["commands.json"]["test"]["unit"], "files": ["tests/cli/*.check"]}
        files["acceptance.json"][2]["layer"] = "cli"
        files["acceptance.json"].append(behavior("B-009", journey="J-02"))
        files["model.md"] = "模型\n### J-01 走一遍\n### J-02 退掉\n"
        files["plan.json"]["starts"][1]["units"][0]["journeys"] = ["J-01", "J-02"]
        files["tasks/T-02.md"] = files["tasks/T-02.md"].replace("B-002, B-003", "B-002, B-003, B-009")
        self.refused(lambda f: None, "J-02", files=files)
        files["acceptance.json"][-1]["layer"] = "cli"
        self.assertEqual(self.look(files)[0], [])

    def test_waiting_for_something_nobody_asked_for(self):
        self.refused(self.surface(1, not_run=[{"what": "真机里走一遍", "needs": "N-09"}]), "“真机里走一遍”等 N-09", "plan.json 的 needs 加上")

    def test_pages_belong_somewhere(self):
        def swap(old, new, name="design/pages/P-02.md"):
            return lambda f: f.update({name: f[name].replace(old, new)})
        self.refused(swap("surface: weapp\n", ""), "有 2 个面，P-02 没写归哪一个", "surface: admin、weapp")
        self.refused(swap("surface: weapp", "surface: app"), "surface 写的是“app”，没有这个面")
        self.refused(swap("surface: weapp", "surface: admin"), "面 weapp「面 weapp」是给人看的，可没有一页归它")
        self.refused(lambda f: f["acceptance.json"][2].update(layer="e2e"), "B-003 写了 states", "看这一页的 weapp 层")
        self.refused(lambda f: f["acceptance.json"][2].update(states=["默认"]), "P-02 的状态“空的”没有行为", '"page":"P-02"')

    def test_no_axe_outside_the_browser(self):
        self.refused(lambda f: f["commands.json"]["test"]["weapp"].update(kind="junit", report="r.xml"), "weapp 不是 playwright", "写一条真行为的编号")
        files = two()
        files["commands.json"]["test"]["weapp"].update(kind="junit", report="r.xml", exam="weapp/four.exam")
        files["surfaces.json"][1]["a11y"] = "B-003"
        bad, _, pack = self.look(files)
        self.assertEqual((bad, list(pack.browser_pages()), list(pack.seen_pages())), ([], ["P-01"], ["P-01", "P-02"]))

    def test_misspelt_or_left_as_the_template(self):
        """字段名写错、还留着模板的〔……〕、只写了空格，都算没写，点名是哪个面的哪个字段。"""
        self.refused(self.surface(1, size=[320]), "面 weapp 里不认识 size", "sizes", "not_run")
        self.refused(self.surface(1, notRun=[]), "面 weapp 里不认识 notRun")
        self.refused(self.surface(1, not_run=[{"what": "真机里走一遍", "need": "N-01"}]), "面 weapp 里不认识 not_run 的 need")
        self.refused(self.surface(0, look="〔按什么算好看〕", ship="〔怎么交到人手里〕"), "面 admin 缺 look")
        self.refused(self.surface(0, ship="〔怎么交到人手里〕"), "面 admin 缺 ship")
        self.refused(self.surface(0, enter="〔从哪进来〕"), "面 admin 缺 enter")
        for what in ("   ", "〔该做、这里没条件做的〕"):
            self.refused(self.surface(1, not_run=[{"what": what, "needs": "N-01"}]), "面 weapp 的 not_run 有一条没写全 what 和 needs")
        self.refused(self.surface(1, sizes=["９００x640"]), "'９００x640' 看不懂")

    def test_the_file_that_was_there_when_the_package_came(self):
        """收到的包里有 surfaces.json，施工中删掉，要拦；从来没有它的旧包照旧。"""
        files = two()
        del files["surfaces.json"]
        with tempfile.TemporaryDirectory() as folder:
            write(Path(folder) / "package", files)
            for had, wanted in ((True, True), (False, False)):
                write(folder, {"package/MANIFEST.json": {"files": {"surfaces.json": "x"} if had else {}}, "START.md": "开始"})
                bad = [p.text() for p in plan.Package(base.Project(folder)).check(8)]
                self.assertEqual(any("缺 surfaces.json：收到的包里有它" in b and "git" in b for b in bad), wanted, bad)

    def test_where_a_layer_runs(self):
        for place in ("./weapp", "."):
            self.refused(lambda f: f["commands.json"]["test"]["weapp"].update({"in": place, "files": [f"{place}/tests/**"]}), f"test.weapp 在 {place} 里跑", "不带 ./" if place == "." else "比如 weapp/tests/**")
        self.refused(lambda f: f["commands.json"]["test"]["weapp"].update(files=["tests/e2e/*.page"]), "test.weapp 在 weapp 里跑，files 却不都在它下面", "weapp/tests/**")
        self.refused(lambda f: f["commands.json"].update(starter=["node-next"]), "starter 写法不对", '"weapp": "weapp-native"')
        self.refused(lambda f: f["commands.json"].update(starter={"weapp": "nothing"}), "没有 nothing 这个起步模板")
        self.refused(lambda f: f["commands.json"].update(starter={"../x": "node-next"}), "'../x'，不是一个子目录")

    def free(self, *names, reason="托管平台自己管"):
        def spoil(files):
            plan = files["deploy.json"]
            for name in names or list(plan["steps"]):
                del plan["steps"][name]
                plan["not_needed"][name] = reason
        return spoil

    def test_steps_nobody_can_skip(self):
        """十四步全写不需要：拦。存东西的，备份那几步也不能不要；migrate 可以。"""
        self.refused(self.free(), "部署步骤 build、up、smoke、upgrade、rollback、stop、down 写了不需要，可哪种项目都要", "在 steps 里写命令")
        self.refused(self.free(), "mark、read、restart、backup、wipe、restore 写了不需要，可面 admin 存着东西：订单在库里", "存在用户自己那里")
        self.refused(self.free("backup"), "部署步骤 backup 写了不需要，可面 admin 存着东西")
        files = cli()
        self.free("migrate", "mark", "read", "restart", "backup", "wipe", "restore")(files)
        self.assertEqual(self.look(files)[0], [])
        files = two()
        self.free("migrate", reason="程序启动时自己做")(files)
        self.assertEqual(self.look(files)[0], [])

    def test_no_pages_still_two_reviewers(self):
        """没有页面的项目：产品审照派。旧包照旧。"""
        pack = self.look(cli())[2]
        self.assertEqual(pack.reviewers("U-02"), {"product": "now", "engineering": "now"})
        self.assertEqual(self.look(package_files(), building=True)[2].reviewers("U-02"), {"engineering": "now"})

    def test_no_interfaces_no_tables(self):
        """没有接口就不要 api.json，没有表就不要 data.sql，样例的文件名也不必是表名；有就照旧查。"""
        files = cli()
        del files["design/api.json"]
        files["examples/works.json"] = [{"title": "一张海报"}]
        self.assertEqual(self.look(files)[0], [])
        files["design/api.json"] = "{}"
        self.refused(lambda f: None, "openapi 写的是 None", files=files)
        files["design/api.json"] = {"openapi": "3.1.0", "paths": {"/works": {"get": {"operationId": "listWorks", "x-requirements": [], "x-tables": {"read": ["works"], "write": []}, "x-caller": "external", "responses": {"200": {}}}}}}
        self.refused(lambda f: None, "没有 works 这张表", files=files)

    def test_pages_without_interfaces(self):
        files = two()
        for name in ("design/api.json", "design/data.sql"):
            files.pop(name, None)
        self.assertEqual(self.look(files)[0], [])

    def test_the_sample_page_needs_a_word_from_the_owner(self):
        """给人看、没有原型的面：要有样板页那条决定。照原型的，图真在才不用。"""
        def without(files):
            files["decisions.json"] = []
        self.refused(without, "面 admin、weapp 是给人看的，又没有原型", '"ask": true', upto=5)
        self.assertFalse([b for b in self.look({**two(), "decisions.json": []}, upto=4)[0] if "样板页" in b])
        self.refused(lambda f: nodded(f, ask=False), "样板页要请负责人点头", upto=5)
        self.refused(lambda f: nodded(f, topic="看看样板页"), "样板页要请负责人点头", upto=5)
        files = two()
        without(files)
        files["surfaces.json"][0]["look"] = files["surfaces.json"][1]["look"] = "照原型，1280 宽"
        files["design/proto/P-01-默认-1280.png"] = files["design/proto/P-011-默认.png"] = "图"
        self.refused(lambda f: None, "面 weapp 是给人看的，又没有原型", files=files, upto=5)
        files["design/proto/P-02-默认-1280.png"] = "图"
        self.assertEqual(self.look(files)[0], [])
        without(files := two())
        self.assertEqual(self.look(files, building=True)[0], [], "施工时不再要")
        self.assertFalse([b for b in self.look({**cli(), "decisions.json": []})[0] if "样板页" in b])

    def test_waits_for_the_sample_page_word(self):
        self.assertEqual([d["id"] for d in self.look(nodded(two(), answer=""))[2].unanswered()], ["D-99"])
        self.assertEqual(self.look(two())[2].unanswered(), [])
        self.assertEqual(self.look(nodded(cli(), answer=""))[2].unanswered(), [], "没有给人看的面，不等")

    def test_sample_pages(self):
        """给人看的面都要有样板页、能打开的网页和“招牌”，照原型的也要。每页每种宽度一张定稿图，一次说全缺哪几张。"""
        def lose(*names):
            def spoil(files):
                for name in names:
                    del files[name]
            return spoil
        self.refused(lose("design/look/P-02-320.png", "design/look/P-02-430.png"), "面 weapp「面 weapp」的样板页不够：缺 P-02-320.png、P-02-430.png", upto=5)
        self.refused(lose("design/look/P-01-390.png", "design/look/P-01-1280.png"), "面 admin", "还差 1 页，每页 390、1280 宽各一张", upto=5)
        self.refused(lose("design/look/index.html"), "design/look/ 里没有能打开的网页", upto=5)
        for text in ("白底", "## 2. 招牌\n\n<!-- 例子 -->\n\n## 3. 导航\n左边", (REPO / "templates/design/system.md").read_text(encoding="utf-8")):
            self.refused(lambda f: f.update({"design/system.md": text}), "没有写“招牌”这一节", upto=5)
        for head in ("## 2. 后台的招牌", "## 二、招牌", "## **招牌**", "# 招牌（后台）"):
            self.assertEqual(self.look({**two(), "design/system.md": f"{head}\n货架\n"}, upto=5)[0], [], head)
        for sizes in (["900x640@2"], ["900×640"]):  # 看不懂的，别处已经报了
            odd = two()
            odd["surfaces.json"][0]["sizes"] = sizes
            self.assertFalse([p for p in self.look(odd, upto=5)[0] if "样板页不够" in str(p)], sizes)
        files = two()
        files["design/system.md"] = "## 2. 招牌\n### 后台\n货架\n## 3. 导航\n"
        files["surfaces.json"][0]["sizes"] = [390, 1280, "900x640@2"]
        files["design/look/shelf.woff2"] = "字体"
        bad, notes, _ = self.look(files, upto=5)
        self.assertEqual(bad, [], "一个面写一小节也算；放大到 200% 的不要定稿图")
        self.assertTrue([n for n in notes if "没有 LICENSES.md" in n] and [n for n in notes if "没参与的人还没把样板用过一遍" in n], notes)
        self.assertFalse([n for n in self.look({**files, "design/look/LICENSES.md": "OFL"}, upto=5)[1] if "LICENSES" in n])
        four = two()
        for n in (3, 4, 5):
            four[f"design/pages/P-0{n}.md"] = four["design/pages/P-01.md"].replace("P-01", f"P-0{n}").replace("route: /", f"route: /{n}")
        self.refused(lambda f: None, "面 admin", "还差 2 页", files=four, upto=5)
        for name in ("P-03-390", "P-03-1280", "P-04-390"):
            four[f"design/look/{name}.png"] = "样品"
        self.refused(lambda f: None, "面 admin「面 admin」的样板页不够：缺 P-04-1280.png（", files=four, upto=5)
        four["design/look/P-04-1280.png"] = "样品"
        self.assertEqual(self.look(four, upto=5)[0], [], "四页里做三页就够")
        self.assertEqual(self.look(lose("design/look/index.html")(files) or files, building=True, upto=5)[0], [], "施工时不查")

    def test_helpers_of_a_face_in_a_folder(self):
        """派工单里页面助手的路径，带上这一层 in 的目录。"""
        self.assertIn("调用 `checkState`（`tests/support/page.ts`、`weapp/tests/support/page.ts`）", lines.of(self.look(two())[2]).sheet("U-02"))

    def test_a_template_sentence_left_in(self):
        """改了一半、还留着模板那句〔……〕的，不算写了；自己写的〔〕不碍事。"""
        left = "〔谁，在哪、拿什么用〕"
        self.assertIn(left, (REPO / "templates/surfaces.json").read_text(encoding="utf-8"))
        self.refused(self.surface(0, who="店员，" + left), "面 admin 缺 who", upto=1)
        files = two()
        files["surfaces.json"][0].update(title="后台〔店里〕", who="店员〔早班、晚班〕")
        self.assertEqual(self.look(files)[0], [])

    def test_two_layers_on_the_same_files(self):
        """两层 playwright 盖到同一批文件、尺寸又不同：后台的测试会照手机的尺寸再跑一遍。"""
        def split(admin):
            files = two()
            files["commands.json"]["test"]["phone"] = {"run": "x", "kind": "playwright", "files": [admin]}
            files["surfaces.json"][1]["first"] = "phone"
            files["surfaces.json"][1]["walk"] = "phone"
            files["acceptance.json"][2]["layer"] = "phone"
            return files
        self.refused(lambda f: None, "test.e2e 和 test.phone 的 files 盖到同一批文件", "分到不重叠的目录", files=split("tests/e2e/phone/**/*.page"), upto=6)
        self.assertEqual(self.look(split("tests/phone/**/*.page"), upto=6)[0], [])

    def test_needed_only_before_going_live(self):
        """before 写“上线”：不挡任何一张卡，START.md 和给负责人的话里要有。"""
        files = two()
        files["plan.json"]["needs"][0]["before"] = "上线"
        bad, notes, pack = self.look(files)
        self.assertEqual(bad, [])
        self.assertTrue([n for n in notes if "上线之前要拿到，START.md 里没写：N-01 小程序 AppID" in n], notes)
        self.assertEqual(state.need_line(pack.needs()[0]), "N-01 小程序 AppID：找负责人要，最晚上线之前，不挡哪张卡；没给时用测试号")
        files["START.md"] = "上线之前要拿到：小程序 AppID\n"
        self.assertFalse([n for n in self.look(files)[1] if "START.md 里没写" in n])
        self.refused(lambda f: f["plan.json"]["needs"][0].update(before="发布"), "发布")

    def test_which_guide_for_the_fifth_step(self):
        """一个给人看的面都没有：读 5b-noscreen；有的，和没有 surfaces.json 的旧包：读 5-pages。"""
        both = cli()
        both["surfaces.json"].append(face("web"))
        for files, name in ((cli(), "5b-noscreen.md"), (two(), "5-pages.md"), (both, "5-pages.md"), (package_files(), "5-pages.md")):
            self.assertTrue(state.plan_guide(5, self.look(files)[2]).endswith("/guides/plan/" + name))
        self.assertTrue(state.plan_guide(6, self.look(cli())[2]).endswith("6-contracts.md"))

    def test_a_step_that_is_not_needed_is_told(self):
        """不适用的部署步骤也是没做的检查：第 8 步列得出来，DECISIONS.md 里没写就提醒。"""
        files = cli()
        files["deploy.json"] = deploy_plan()
        files["deploy.json"]["steps"].pop("migrate", None)
        files["deploy.json"]["not_needed"] = {"migrate": "没有数据库"}
        files["DECISIONS.md"] = "# 给负责人\n没有数据库。\n## 这个包没有做的检查\n- 命令行 没有查无障碍：没人看\n"
        _, notes, pack = self.look(files)
        self.assertIn("部署步骤 migrate 不适用：没有数据库", [said for _, said in pack.left_out()])
        self.assertIn("DECISIONS.md 的“这个包没有做的检查”里没写：部署步骤 migrate 不适用：没有数据库", notes)
        files["DECISIONS.md"] += "- 部署步骤 migrate 不适用：没有数据库\n"
        self.assertFalse([n for n in self.look(files)[1] if "没有做的检查”里没写" in n])

    def test_nothing_for_the_owner_to_decide(self):
        """没有要定的：照“用不上就删掉”删掉 decisions.json，不再说缺文件，不用编一条出来。"""
        files = cli()
        files.pop("decisions.json", None)
        self.assertEqual(self.look(files)[0], [])

    def health(self, **more):
        def spoil(files):
            files["design/api.json"] = {"openapi": "3.1.0", "paths": {"/api/health": {"get": {"operationId": "getHealth", "x-requirements": [], "x-tables": {"read": [], "write": []}, "x-roles": {"公开": "通不通"}, "x-caller": "external",
                                                                                              "responses": {"200": {}}, **more}}}}
            files["tasks/T-01.md"] = card("T-01", "B-001", operations="getHealth")
            files["acceptance.json"][0]["covers"] = ["getHealth:200"]
        files = cli()
        spoil(files)
        bad, notes, _ = self.look(files)
        self.assertEqual(bad, [])
        return [n for n in notes if "没写 outside" in n]

    def test_health_check_is_not_outside(self):
        self.assertEqual(self.health(), [])
        self.assertTrue(self.health(parameters=[{"name": "echo", "in": "query"}]))
        self.assertTrue(self.health(**{"x-caller": "external", "requestBody": {"content": {}}}))

    def test_each_face_has_its_own_way_in(self):
        """后台要登录、小程序不登录：单子各引各的 enter 原话，不替谁猜。"""
        files = two()
        files["surfaces.json"][0]["enter"], files["surfaces.json"][1]["enter"] = "打开网址，用 warehouse 账号登录", "扫码打开首页，不登录能看"
        pack = self.look(files)[2]
        state = SimpleNamespace(package=pack, tasks={t: SimpleNamespace(card=c) for t, c in pack.tasks().items()}, cards=lambda units: ["T-02"], units={}, answered={}, reviews={})
        self.assertEqual(list(tries.listed(state, "U-02", "product", [], ["U-02"]).values()),
                         ["当一回“员工”，照“打开网址，用 warehouse 账号登录”进来，自己找路，走到 P-01", "当一回“员工”，照“扫码打开首页，不登录能看”进来，自己找路，走到 P-02"])

    def test_what_is_kept_and_where(self):
        """keeps 三种写法：不存；存在用户自己那里；其余的都算存着东西。"""
        own, kept = ("backup", "wipe", "restore"), ("mark", "read", "restart", "backup", "wipe", "restore")
        def with_free(keeps, *names):
            files = cli(keeps)
            self.free(*names)(files)
            return files
        for keeps in ("不存", "不存。", "不存，订单都在别人的系统里", "不存（深浅色只记在浏览器里，丢了不要紧）"):
            self.assertEqual(self.look(with_free(keeps, *kept))[0], [], keeps)
        for keeps in ("不存在本机，全部数据在服务端的 PostgreSQL 里", "不存密码，别的全在 SQLite", "不存在我们这里，送货地址在顾客手机里"):
            self.refused(lambda f: None, "backup、wipe、restore 写了不需要，可面 cli 存着东西", files=with_free(keeps, *own))
        theirs = "存在用户自己那里：送货地址在顾客手机里"
        self.assertEqual(self.look(with_free(theirs, *own))[0], [])
        self.refused(lambda f: None, "mark、read、restart 写了不需要，可面 cli 的东西存在用户自己那里", files=with_free(theirs, *kept))

    def test_mark_and_read_go_together(self):
        for one, other in (("mark", "read"), ("read", "mark")):
            files = cli("不存")
            self.free(one)(files)
            self.refused(lambda f: None, f"部署步骤 {other} 写了命令，{one} 却写不需要", "一起", files=files)

    def test_our_own_tables_are_kept(self):
        """自己的接口写表，就是存东西，不管 keeps 怎么写；点名是哪个接口。"""
        for keeps in ("不存", "存在用户自己那里：草稿"):
            for lost in (("backup",), ("mark", "read")):
                files = cli(keeps)
                self.free(*lost)(files)
                files["design/api.json"] = {"openapi": "3.1.0", "paths": {"/works": {"post": {"operationId": "addWork", "x-requirements": [], "x-tables": {"read": [], "write": ["works"]}, "x-caller": "external", "responses": {"201": {}}}}}}
                self.refused(lambda f: None, f"部署步骤 {'、'.join(lost)} 写了不需要，可接口 addWork 会写表", files=files)

    def test_mark_when_something_is_written(self):
        files = cli()
        self.free("mark", "read")(files)
        files["design/api.json"] = {"openapi": "3.1.0", "paths": {"/works": {"post": {"operationId": "addWork", "x-requirements": [], "x-tables": {"read": [], "write": ["works"]}, "x-caller": "external", "responses": {"201": {}}}}}}
        self.refused(lambda f: None, "部署步骤 mark、read 写了不需要，可接口 addWork 会写表", files=files)

    def test_layers_the_tool_cannot_examine(self):
        def put(path):
            return lambda f: f["commands.json"]["test"]["unit"].update(exam=path)
        self.refused(put(""), "test.unit 用 junit，这种语言的小测试工具不会写，又没写 exam", "S-0 的第一张卡写", files=cli())
        self.refused(put("tests/four.check"), "test.unit 的 exam 写的是 tests/four.check", "不能落在哪一层的 files 里", files=cli())
        self.refused(lambda f: f["commands.json"]["test"]["e2e"].update(exam="x"), "test.e2e 写了 exam，可 playwright 的小测试工具自己会写")

    def test_what_was_left_out(self):
        files = two()
        files["DECISIONS.md"] = "# 给负责人\n## 要您给的\n- N-01 小程序 AppID\n"
        _, notes, pack = self.look(files)
        self.assertIn("DECISIONS.md 的“这个包没有做的检查”里没写：没跑：面 weapp：真机里走一遍", notes)

    def test_old_packages(self):
        """不带 surfaces.json 的：有页面的当一个网页面，没有的当一个“调”的面，一条新规则都不用。"""
        files = two()
        del files["surfaces.json"]
        for name in ("P-01", "P-02"):
            files[f"design/pages/{name}.md"] = files[f"design/pages/{name}.md"].replace("surface: ", "x: ")
        bad, _, pack = self.look(files, building=True)
        self.assertEqual(bad, [])
        self.assertEqual((list(pack.browser_pages()), [s.name for s in pack.sizes("e2e")], pack.sizes_for("e2e"), pack.left_out(), pack.not_run()), (["P-01", "P-02"], ["390", "768", "1280"], "", [], []))
        self.assertEqual(self.look(package_files(), building=True)[:1], ([],))


class Says(unittest.TestCase):
    """只提醒，不拦：没人看的安全和快慢、没告诉负责人的、每个角色能调哪几个。"""

    def notes(self, files, *words, **more):
        with tempfile.TemporaryDirectory() as folder:
            write(Path(folder) / ("package" if more.get("building") else ""), {"sources/PRD.md": "会算库存\n"})
            write(Path(folder) / "package", files)
            if more.get("building"):
                write(folder, {"package/MANIFEST.json": {"files": {}}, "START.md": "开始"})
            pack = plan.Package(base.Project(folder))
            pack.check(8)
            return [n for n in pack.project.notes if any(w in n for w in words)]

    def risky(self, *risks, text="会算库存", roles=None, said=""):
        files = cli()
        files["tasks/T-02.md"] = card("T-02", "B-002, B-003", "T-01", risk=", ".join(risks) or "none")
        files["requirements.json"][0]["text"] = text
        files["DECISIONS.md"] += f"\n## 做法说明\n{said}\n## 别的\n性能、安全\n"
        if roles:
            files["design/api.json"] = {"openapi": "3.1.0", "paths": {"/api/items": {"get": operation("listItems", roles)}}}
        return self.notes(files, "不会有性能评审", "不会有安全评审")

    def test_nobody_looks_at_speed_or_safety(self):
        plain = self.risky()
        self.assertEqual(len(plain), 2, plain)
        self.assertNotIn("没有人会去攻", "".join(plain))
        self.assertIn("性能", "".join(self.risky("access")))
        self.assertEqual(len(self.risky("access")), 1)
        self.assertEqual(self.risky("money", "speed"), [])
        self.assertEqual(self.risky(said="不做性能评审：最多 50 行。不做安全评审：只在自己电脑上用。"), [])
        for more, word in (({"roles": {"主管": "全部"}}, "登录"), ({"text": "批准后付款给供应商"}, "钱"), ({"text": "满 100 元免运费", "roles": {"登录用户": "自己的"}}, "登录、钱")):
            self.assertIn(f"可它有{word}：没有人会去攻", "".join(self.risky(**more)))
        self.assertNotIn("没有人会去攻", "".join(self.risky(roles={"公开": "不登录"})))
        self.assertEqual(self.notes(cli(), "不会有", building=True), [], "成包以后不再说")

    def owner(self, *lines, building=False):
        """office 的几条：R-012 导出是我们加的，R-013 打印照 D-04，R-014 加急照他答过的 D-05，R-015 撤回是资料里写的。"""
        files = cli()
        files["requirements.json"] += [{"id": i, "text": t, "source": s, "origin": o, "scope": "out", "note": n} for i, t, s, o, n in (
            ("R-012", "申领记录能导出", [], "added", "X-01"), ("R-013", "批准单能打印", ["PRD.md:1"], "written", "照 D-04"),
            ("R-014", "加急的申领", [], "added", "照 D-05"), ("R-015", "申领能撤回", ["PRD.md:1"], "written", ""))]
        files["decisions.json"] = [{"id": i, "topic": t, "status": s, "choice": "不做", "source": ["PRD.md:1"], "reason": "", "alternative": "", "ask": False, "answer": a} for i, t, s, a in (
            ("D-04", "要不要打印批准单", "proposed", ""), ("D-05", "要不要加急", "proposed", "要，主管批"), ("D-06", "领到哪一层", "written", ""))]
        files["DECISIONS.md"] = "# 给负责人的一页\n" + "\n".join(lines) + "\n"
        with tempfile.TemporaryDirectory() as folder:
            write(Path(folder) / ("package" if building else ""), {"sources/PRD.md": "会算库存\n"})
            write(Path(folder) / "package", files)
            if building:
                write(folder, {"package/MANIFEST.json": {"files": {}}, "START.md": "开始"})
            pack = plan.Package(base.Project(folder))
            pack.check(8)
            return [p.text() for p in pack.problems if "负责人说的" in p.what], [n for n in pack.project.notes if "负责人说的" in n]

    def test_ours_told_as_the_owners(self):
        bad, _ = self.owner("## 这一版不做的", "- 撤回（R-015）、打印批准单（R-013）您说了不要。")
        self.assertEqual(len(bad), 1, bad)
        for word in ("DECISIONS.md:3", "R-013", "D-04“要不要打印批准单”的 status 是 proposed", "我们先这么定，不同意就"):
            self.assertIn(word, bad[0])
        self.assertIn("R-012 说成了负责人说的，其实它的 origin 是 added", self.owner("- 您要求能导出申领记录（R-012）")[0][0])
        for line in ("领用上限照您定的 D-04", "D-04 您点过头", "D-04：您答的是不打印", "按您写的，不打印 D-04", "您明确说不打印，见 D-04", "打印是您要的（D-04）", "| 打印批准单 | 您说不要 | D-04 |",
                     "您说一声就改；打印您说过不要（D-04）", "您当时要求 R-012，R-015 也是", "您说先不做（D-04），我们照办"):
            self.assertEqual(len(self.owner(line)[0]), 1, line)
        self.assertEqual(len(self.owner("您说了不要：R-012、R-013、D-04")[0]), 3)
        self.assertEqual((self.owner("打印您说了不要（D-04）", building=True)[0], len(self.owner("打印您说了不要（D-04）", building=True)[1])), ([], 1), "旧包只提醒")

    def test_not_about_what_the_owner_said(self):
        for line in ("打印批准单（D-04）先不做，您说一声就改", "## 要您定的 D-04", "要您给的：打印机型号（D-04）", "您没答的：D-04", "D-04 等您定了再做", "D-04 您定了我们再做", "D-04 您说了算", "如果您说要打印，就加上 D-04",
                     "您说要就加上 D-04", "D-04 您同意的话就这么做", "免审批的件数要您点头（D-04）", "改过几次您看得到（R-012）", "D-04 不是您说的，是我们先定的", "请您写明用哪台打印机（D-04）", "这条还没跟您说过：D-04",
                     "导出（R-012）比您的原话窄：只导当月", "您说了不要撤回（R-015）。打印（D-04）我们先不做，不同意就加", "撤回您说了不要（R-015），打印（D-04）我们先这么定，不同意就说",
                     "加急您答过要做（D-05、R-014）", "领到三楼是您写的（D-06）", "您说了不要打印", "您说了不要：R-099"):
            self.assertEqual(self.owner(line), ([], []), line)

    def test_added_by_us_and_not_told(self):
        files = cli()
        files["requirements.json"] += [{"id": i, "text": t, "source": [], "origin": o, "scope": s} for i, t, o, s in (
            ("R-002", "能导出", "added", "in"), ("R-003", "能撤回", "added", "in"), ("R-004", "以后再说", "added", "later"), ("R-005", "只有一个仓库", "assumed", "in"))]
        files["DECISIONS.md"] += "\n## 我们加了的，和这一版不做的\n- 加了：撤回（R-003）\n"
        note, = self.notes(files, "是我们加的")
        self.assertIn("这 1 条是我们加的", note)
        self.assertIn("\n  - R-002 能导出", note)
        for ident in ("R-003", "R-004", "R-005"):
            self.assertNotIn(ident, note)

    def test_what_each_role_may_call(self):
        files = cli()
        ops = {"listItems": {"员工、主管": "自己的"}, "passItem": {"主管": "全部"}, "me": {"登录用户": "自己"}, "login": {"公开": "登录之前要用"}, "sweep": {"主管": "x"}, "odd": None}
        files["design/api.json"] = {"openapi": "3.1.0", "paths": {f"/api/{n}": {"get": operation(n, roles, "worker" if n == "sweep" else "page")} for n, roles in ops.items()}}
        self.assertEqual(len(self.notes(files, "show roles")), 1)
        self.assertEqual(self.notes(cli(), "show roles"), [])
        with tempfile.TemporaryDirectory() as folder:
            write(Path(folder) / "package", files)
            text = show.show(base.Project(folder), "roles")
            for line in ("| 没登录的 | 1 个：login | 3 个：listItems、passItem、me |", "| 员工 | 3 个：listItems、me、login | 1 个：passItem |", "| 主管 | 全部 4 个 | 0 个 |", "没写 x-roles 的，不在表里：odd"):
                self.assertIn(line, text)
            self.assertNotIn("sweep", text)
            many = {f"/api/{m}/{n}": {"get": {**operation(f"{m}{n}", {"主管": "全部", **({} if m == "b" or n == 3 else {"员工": "全部"})}), "x-module": m}} for m in "ab" for n in range(12)}
            write(Path(folder) / "package", {"design/api.json": {"openapi": "3.1.0", "paths": many}})
            text = show.show(base.Project(folder), "roles")
            self.assertIn("| 不能调 |", text)
            self.assertRegex(text, r"\| 员工 \| 11 个：a a0、.*a11 \| 13 个：a a3；b 全部 12 个 \|")
            self.assertIn("- b：b0、b1、", text)
            for item in many.values():
                del item["get"]["x-module"]
            write(Path(folder) / "package", {"design/api.json": {"openapi": "3.1.0", "paths": many}})
            self.assertEqual(show.show(base.Project(folder), "roles"), text, "没写 x-module 的，照路径的第一段分")
            write(Path(folder) / "package", {"design/api.json": {"openapi": "3.1.0", "paths": {}}})
            with self.assertRaises(base.Refuse):
                show.show(base.Project(folder), "roles")


def operation(name, roles, caller="page"):
    return {"operationId": name, "x-requirements": ["R-001"], "x-caller": caller, "x-tables": {"read": [], "write": []}, **({"x-roles": roles} if roles else {}), "responses": {"200": {}, "403": {}}}


class Pack(unittest.TestCase):
    def test_two_starters_make_one_skeleton(self):
        """几套模板叠成一份；在模板目录里编译、打包出来的不带。"""
        with tempfile.TemporaryDirectory() as folder:
            skill = make_skill(Path(folder) / "skill")
            for name in ("README.md", "electron/README.md"):
                self.assertTrue((skill / "starters" / name).is_file())
            for name in ("dist/x.js", ".preview/x.js", "miniprogram_npm/x.js", "node_modules/x.js"):
                write(skill / "starters/node-next", {name: "x"})
            usual, release.SKILL = release.SKILL, skill
            try:
                release.copy_starters({"desk": "electron", ".": "node-next"}, Path(folder) / "out")
            finally:
                release.SKILL = usual
            out = Path(folder) / "out"
            self.assertTrue((out / "tests/support/page.ts").is_file() and (out / "desk/tests/support/page.ts").is_file())
            self.assertIn("## 加一块业务", (out / "README.md").read_text(encoding="utf-8"), "网站的两套自己没有说明，带上共用的那份")
            self.assertNotIn("## 加一块业务", (out / "desk/README.md").read_text(encoding="utf-8"))
            self.assertFalse([p for p in out.rglob("*") if p.name in ("dist", ".preview", "miniprogram_npm", "commands.json", "node_modules")])


class Builds(Case):
    """真的走：两层在两个目录里跑，各用各的宽度。"""

    def put(self, files=None):
        self.box_files = {"fake_playwright.py": (REPO / "tests/fake_playwright.py").read_text(encoding="utf-8")}
        for place in ("", "weapp/"):
            self.box_files.update({f"{place}tests/support/page.ts": HELPER, f"{place}tests/support/axe.ts": AXE})
        self.box_files.update(FOUR)
        self.box_files["weapp/src/app.py"] = "page = 0\n"
        write(self.root, self.box_files)
        self.build(files or two(), exam=False)

    WEB = "B-002 看得到 | app.page == 1 and sizes == ['390', '1280'] | / 默认,空的\n"
    APP = "B-003 扫码看得到 | app.page == 1 and sizes == ['320', '375', '430'] | /index.html 默认,空的\n"

    def test_exam_looks_at_each_place(self):
        self.put()
        self.ordexa("exam", says=["e2e、weapp", "tests/support/page.ts、weapp/tests/support/page.ts"])
        (self.root / "weapp/tests/support/page.ts").unlink()
        self.ordexa("next", says="页面助手改过了")
        self.ordexa("exam", ok=1, says=["weapp 层看的页面，weapp/ 的测试目录里没有哪个文件导出 checkState", "weapp/tests/support/page.ts"])

    def test_two_faces_to_the_end(self):
        self.put()
        self.ordexa("exam")
        self.first_start()
        write(self.root, {"src/app.py": "stock = 5\npage = 0\n", "tests/e2e/a.page": self.WEB, "weapp/tests/e2e/a.page": self.APP})
        self.ordexa("red", "T-02")
        write(self.root, {"src/app.py": "stock = 5\npage = 1\n", "weapp/src/app.py": "page = 1\n"})
        self.ordexa("green", "T-02")
        self.ordexa("refactor", "T-02", "--none", "短", says="2 页 4 个状态，每种宽度")
        self.ordexa("done", "T-02")
        shots = sorted(p.relative_to(self.root / "construction/shots").as_posix() for p in (self.root / "construction/shots").rglob("*.jpg"))
        self.assertEqual(shots, sorted([f"P-01/{s}-{w}.jpg" for s in ("默认", "空的") for w in (390, 1280)] + [f"P-02/{s}-{w}.jpg" for s in ("默认", "空的") for w in (320, 375, 430)]))
        run = json.loads(sorted((self.root / "construction/runs").glob("*-T-02-green/record.json"))[-1].read_text(encoding="utf-8"))["commands"]
        self.assertEqual({r["name"]: (r["env"].get("ORDEXA_SIZES"), r["cwd"].endswith("/weapp")) for r in run}, {"e2e": ("390,1280", False), "weapp": ("320,375,430", True)})
        self.ordexa("close", "U-02")
        self.ordexa("review", "U-02")
        text = self.request("reviews/U-02/1-product")
        for part in ("P-01 是 390、1280 两种宽度；P-02 是 320、375、430 三种宽度", "“手机上”看最窄的那种宽度：390、320", "默认-390.jpg", "(cd weapp && export ORDEXA_SIZES=320,375,430 && "):
            self.assertIn(part, text)
        self.answer()
        self.ordexa("review", "U-02")
        waits = "没跑：面 weapp：真机里走一遍（等 N-01 小程序 AppID）"
        self.ordexa("rehearse", says=waits)
        self.ordexa("verify", says=waits)
        self.ordexa("rehearse", says=waits)
        self.ordexa("audit")
        self.answer()
        self.ordexa("audit", says=["全部完成。" + waits])
        self.ordexa("status", says="- " + waits)

    def test_a_page_after_the_hash(self):
        """route 带 # 的页，从 red 走到 green：截图归对页。"""
        files = two()
        files["design/pages/P-01.md"] = files["design/pages/P-01.md"].replace("route: /\n", "route: /#/orders\n")
        self.put(files)
        self.ordexa("exam")
        self.first_start()
        write(self.root, {"src/app.py": "stock = 5\npage = 0\n", "tests/e2e/a.page": self.WEB.replace("| / ", "| /#/orders "), "weapp/tests/e2e/a.page": self.APP})
        self.ordexa("red", "T-02")
        write(self.root, {"src/app.py": "stock = 5\npage = 1\n", "weapp/src/app.py": "page = 1\n"})
        self.ordexa("green", "T-02")
        self.assertEqual(sorted({p.parent.name for p in (self.root / "construction/shots").rglob("*.jpg")}), ["P-01", "P-02"])

    def test_said_for_the_phone(self):
        """测试替手机答的：评审请求里看得出是哪几条，最后一句话也带着。正当的 404 页声明过就过。"""
        self.put()
        self.ordexa("exam")
        self.first_start()
        web, app = self.WEB.strip() + " | 404\n", self.APP.strip() + " | | scanCode CABINET-7\n"
        write(self.root, {"src/app.py": "stock = 5\npage = 0\n", "tests/e2e/a.page": web, "weapp/tests/e2e/a.page": app})
        self.ordexa("red", "T-02")
        write(self.root, {"src/app.py": "stock = 5\npage = 1\n", "weapp/src/app.py": "page = 1\n"})
        self.ordexa("green", "T-02", ok=1, says=["返回 404", "checkState 的 fails 里写明"])
        write(self.root, {"tests/e2e/a.page": web.replace("404", "404 声明过")})
        write(self.root, {"src/app.py": "stock = 5\npage = 0\n"})
        self.ordexa("red", "T-02", "B-002")
        write(self.root, {"src/app.py": "stock = 5\npage = 1\n"})
        self.ordexa("green", "T-02")
        self.ordexa("refactor", "T-02", "--none", "短")
        self.ordexa("done", "T-02")
        self.ordexa("close", "U-02")
        self.ordexa("review", "U-02")
        self.assertIn("手机是测试替它答的，只说明代码接住了这个回答，不说明手机真的这样答：B-003 scanCode CABINET-7", self.request("reviews/U-02/1-product"))
        self.assertIn("当一回“员工”，照“打开首页”进来，自己找路，走到 P-01、P-02", (self.root / "construction/reviews/U-02/1-product/CHECKLIST.md").read_text(encoding="utf-8"))
        self.answer()
        self.ordexa("review", "U-02")
        self.ordexa("verify")
        self.ordexa("rehearse")
        self.ordexa("audit")
        self.answer()
        self.ordexa("audit", says="有 1 条测试是替手机答的，不是手机真答的：B-003")

    def test_a_size_that_was_not_looked_at(self):
        """测试助手少查了包里写的宽度：不过，说得出少了哪几种。"""
        self.put()
        self.ordexa("exam")
        self.first_start()
        fake = (self.root / "fake_playwright.py").read_text(encoding="utf-8").replace('os.environ.get("ORDEXA_SIZES") or "390,768,1280"', '"390,768,1280"')
        write(self.root, {"fake_playwright.py": fake, "src/app.py": "stock = 5\npage = 0\n", "tests/e2e/a.page": self.WEB.replace(" and sizes == ['390', '1280']", ""), "weapp/tests/e2e/a.page": self.APP.split(" and")[0] + " | /index.html 默认,空的\n"})
        self.ordexa("red", "T-02")
        write(self.root, {"src/app.py": "stock = 5\npage = 1\n", "weapp/src/app.py": "page = 1\n"})
        self.ordexa("green", "T-02", ok=1, says="B-003 状态“默认”少查了宽度 320、375、430")

    def test_desktop_sizes(self):
        """900x640、放大到 200%：原样交给测试，截图名认得出 900@2；最窄的超过 480 就不叫手机。"""
        files = two()
        files["surfaces.json"][1]["sizes"] = [640, "900x640", "900x640@2"]
        self.put(files)
        self.ordexa("exam")
        self.first_start()
        write(self.root, {"src/app.py": "stock = 5\npage = 0\n", "tests/e2e/a.page": self.WEB, "weapp/tests/e2e/a.page": self.APP.replace("['320', '375', '430']", "['640', '900', '900@2']")})
        self.ordexa("red", "T-02")
        write(self.root, {"src/app.py": "stock = 5\npage = 1\n", "weapp/src/app.py": "page = 1\n"})
        self.ordexa("green", "T-02")
        self.assertTrue((self.root / "construction/shots/P-02/默认-900@2.jpg").is_file())
        self.ordexa("refactor", "T-02", "--none", "短")
        self.ordexa("done", "T-02")
        self.ordexa("close", "U-02")
        self.ordexa("review", "U-02")
        text = self.request("reviews/U-02/1-product")
        self.assertIn("P-02 不在手机上用，这一项看最窄时还好不好用", text)
        self.assertIn("- 对着看的图：P-01 定稿图 `package/design/look/P-01-1280.png`、`package/design/look/P-01-390.png`；P-02 定稿图", text)
        # 照抄单子上小程序那一层的命令：只跑它自己的文件，尺寸也是它的
        line = next(x for x in text.splitlines() if "# weapp 层；只跑几个文件，就只留那几个文件名" in x)
        done = subprocess.run(["sh", "-c", line.replace(sys.executable + " ../fake_playwright.py", 'echo "$ORDEXA_SIZES"')], cwd=str(self.root), stdout=subprocess.PIPE, text=True)
        self.assertEqual(done.stdout, "640,900x640,900x640@2 tests/e2e/a\\.page$\n")

    def test_pages_and_a_command_in_one_block(self):
        """后台加命令行：产品审的请求里也写命令行从哪进来、看帮助和报错。没走到它的那一轮不写。"""
        files = two()
        files["surfaces.json"].append(face("cli", "unit", "敲", keeps="不存", title="命令行", enter="supplies --help", first="unit"))
        files["acceptance.json"].append(behavior("B-004", journey="J-01"))
        files["tasks/T-02.md"] = files["tasks/T-02.md"].replace("B-002, B-003", "B-002, B-003, B-004")
        self.put(files)
        pack = plan.Package(base.Project(self.root))
        cards = pack.tasks()
        self.assertEqual([[r["id"] for r in pack.typed([cards[t]])[1]] for t in ("T-01", "T-02")], [["cli"], ["cli"]])
        self.assertEqual(pack.typed([{**cards["T-02"], "behaviors": ["B-002"]}]), (True, []))
        self.ordexa("exam")
        self.first_start()
        write(self.root, {"src/app.py": "stock = 5\npage = 0\n", "tests/e2e/a.page": self.WEB, "weapp/tests/e2e/a.page": self.APP, "tests/cli.check": "B-004 敲得出来 | app.page == 1\n"})
        self.ordexa("red", "T-02")
        write(self.root, {"src/app.py": "stock = 5\npage = 1\n", "weapp/src/app.py": "page = 1\n"})
        self.ordexa("green", "T-02")
        self.ordexa("refactor", "T-02", "--none", "短")
        self.ordexa("done", "T-02")
        self.ordexa("close", "U-02")
        self.ordexa("review", "U-02")
        text = self.request("reviews/U-02/1-product")
        self.assertIn("这几个面没有页面，另外看：在一个干净地方，只看帮助、README、文档，照着从头用一次。从哪进来：命令行：supplies --help", text)
        self.assertNotIn("这里没有页面", text)


class NoPages(Case):
    """没有页面、没有起步模板的：自己写四个小测试考工具，两路评审，装上真用一次。"""

    def test_commands_with_a_page_each(self):
        """命令超过十个的命令行，一条命令写一份 P-xx：不要 axe，产品审照派，请求里说这里没有页面、从哪进来。"""
        files = cli()
        for ident, route in (("P-01", "supplies put 名字 数量"), ("P-02", "supplies take 名字 数量")):
            files[f"design/pages/{ident}.md"] = PAGE.format(id=ident, route=route, more="").replace("states: 默认, 空的", "states: 成功, 参数错")
        files["acceptance.json"][1].update(page="P-01", states=["成功", "参数错"])
        files["acceptance.json"][2].update(page="P-02", states=["成功", "参数错"])
        files["tasks/T-02.md"] = card("T-02", "B-002, B-003", "T-01", pages="P-01, P-02")
        self.assertEqual(Looks("look").look(files)[0], [])
        self.build(files, exam=False)
        write(self.root, FOUR)
        self.ordexa("exam")
        self.two_starts()
        self.assertFalse([e for e in self.log_rows("refactor") if e.get("rules")], "没有页面，不数查了几页")
        self.ordexa("review", "U-02")
        text = self.request("reviews/U-02/1-product")
        for part in ("这里没有页面，话术里说用浏览器的，换成这样", "从哪进来：命令行：supplies --help"):
            self.assertIn(part, text)
        text = self.request("reviews/U-02/1-engineering")
        self.assertIn("这几条红灯是工具靠字认的，请看一眼是不是真停在断言上：\n  - B-001 不相等\n  - B-002 不相等\n", text)
        self.assertNotIn("靠字认的", self.request("reviews/U-02/1-product"))

    def test_no_pytest(self):
        """Python 的 junit 层没写 exam，又没有 pytest：直接说加 exam，不叫人先装 pytest。命令本身是 unittest 的，这句话只在报告里。"""
        away = """import sys
open("report.xml", "w").write("<testsuite><testcase name='tests/test_x.py'><error message='collection failure'>E   ModuleNotFoundError: No module named 'pytest'</error></testcase></testsuite>")
sys.exit(1)
"""
        for run in ("sh -c \"echo No module named pytest; exit 1\"", f"{sys.executable} away.py"):
            with self.subTest(run):
                files = package_files()
                files["commands.json"]["test"]["unit"].update(run=run, files=["tests/test_*.py"])
                self.build(files, exam=False)
                write(self.root, {"away.py": away})
                self.ordexa("exam", ok=1, says=["unit 层没写 exam", "没有 pytest", "package/commands.json 的 test.unit 里加 exam"])
                self.tearDown(); self.setUp()

    def test_four_that_were_never_run(self):
        """小测试只在注释里提了一句、会失败的没报出来、命令把退出码吞了，都不算考过。"""
        four, files = FOUR["tests/four.exam"], cli()
        self.build(files, exam=False)
        for old, new, says in (("B-9903 跳过 | skip\n", "# B-9903 跳过\n", ["B-9903 跳过，报告里没有它，这一次的输出里也没有", "真写一个"]),
                               ("B-9904 崩掉 | no_such_name\n", "# B-9904 崩掉\n", ["B-9904 崩掉，报告里没有它"]),
                               ("B-9902 会失败 | 1 == 2\n", "# B-9902 会失败\n", ["B-9902 会失败，应该读成“断言失败”，读出来是“报告里找不到”"])):
            write(self.root, {"tests/four.exam": four.replace(old, new)})
            self.ordexa("exam", ok=1, says=says)
        # 报告里不写跳过的：输出里看得到它就算考过；真写了、可测试工具连名字都不打印的，不拦，说没考
        runner = (self.root / "runner.py").read_text(encoding="utf-8")
        mute = runner.replace("sys.path.insert(0", "out_of = 'B-9903'\nsys.path.insert(0", 1).replace('if not os.path.exists("no-report")', "out = [x for x in out if out_of not in x]\nif not os.path.exists('no-report')")
        self.assertNotEqual(mute, runner)
        write(self.root, {"tests/four.exam": four, "runner.py": mute})
        self.ordexa("exam", says=["unit 层的通过、失败、崩掉都读得对；unit 层没有考跳过", "跳过读得对不对没考过"])
        write(self.root, {"runner.py": mute.replace("sys.exit(bad)", "print('SKIP B-9903 跳过'); sys.exit(bad)")})
        self.ordexa("exam", says="unit 层的通过、失败、跳过、崩掉都读得对")
        write(self.root, {"runner.py": runner})
        self.tearDown(); self.setUp()
        files["commands.json"]["test"]["unit"]["run"] = f'f() {{ {sys.executable} runner.py "$@" || true; }}; f'
        self.build(files, exam=False)
        write(self.root, FOUR)
        self.ordexa("exam", ok=1, says="unit 层有测试失败，命令却返回 0")

    def test_the_script_that_writes_the_report(self):
        """考过以后改了转报告的脚本、改了小测试，要重考。旧包照旧。"""
        files = cli()
        files["commands.json"]["test"]["unit"]["run"] = f"date +%s%N > raw.json; true report.xml && {sys.executable} runner.py"  # 命令里点了报告、中间结果的名字：它们每次都变，git 忽略了，不是脚本
        self.build(files, exam=False)
        write(self.root, {**FOUR, ".gitignore": "report.xml\nraw.json\n"})
        self.ordexa("exam")
        self.assertNotIn("改过了", self.ordexa("next"))
        write(self.root, self.T1[0])
        self.ordexa("red", "T-01", says=["看一眼是不是真停在断言上", "\n  B-001：不相等"])
        write(self.root, self.T1[1])
        self.ordexa("green", "T-01")
        self.ordexa("refactor", "T-01", "--none", "很短")
        self.ordexa("done", "T-01")
        self.ordexa("close", "U-01")
        self.ordexa("close", "S-0")
        write(self.root, {"runner.py": (self.root / "runner.py").read_text(encoding="utf-8") + "\n# 改松了\n"})
        self.ordexa("next", says=["转报告的脚本、小测试改过了：runner.py", "再考一次"])
        self.ordexa("red", "T-02", ok=1, says=["转报告的脚本、小测试改过了，再考一次", "runner.py"])
        self.ordexa("exam")
        self.assertNotIn("改过了", self.ordexa("next"))

    def test_a_report_left_out_of_gitignore(self):
        """run 里点名的报告没写进 .gitignore：考的时候就说，不绕到“再考一次”上去。"""
        files = cli()
        files["commands.json"]["test"]["unit"]["run"] = f"{sys.executable} runner.py --junit report.xml"
        self.build(files, exam=False)
        runner = (self.root / "runner.py").read_text(encoding="utf-8").replace("sys.argv[1:]", "sys.argv[3:]")
        write(self.root, {**FOUR, "runner.py": runner, ".gitignore": "node_modules\n"})
        for _ in range(2):  # 上一次留下的也认得
            self.ordexa("exam", ok=1, says=["report.xml 是跑测试时写出来的", "把 report.xml 写进 .gitignore"])
        write(self.root, {".gitignore": "report.xml\nnode_modules\n"})
        self.ordexa("exam")
        self.first_start()

    def test_reports_of_a_layer_in_a_folder(self):
        """JUnit 层写了 in：在那个目录里跑，读那里的报告；上一次留下的绿报告不能冒充这一次的。"""
        files = cli()
        files["commands.json"]["code"].append("app/src/**")
        files["commands.json"]["test"]["app"] = {"run": f"{sys.executable} ../runner.py", "kind": "junit", "report": "report.xml", "files": ["app/tests/*.check"], "in": "app", "exam": "app/four.exam"}
        files["surfaces.json"].append(face("app", "app", "敲", keeps="不存", title="手机", first="app"))
        files["acceptance.json"].append(behavior("B-009", layer="app", journey="J-01"))
        files["tasks/T-02.md"] = card("T-02", "B-002, B-003, B-009", "T-01", files="src/**, tests/**, app/**")
        self.build(files, exam=False)
        write(self.root, {**FOUR, "app/four.exam": FOUR["tests/four.exam"], "app/src/app.py": "page = 0\n"})
        self.ordexa("exam")
        self.first_start()
        write(self.root, {**self.STUB, **self.T2[0], "app/tests/a.check": "B-009 走一遍 | app.page == 1\n"})
        self.ordexa("red", "T-02")
        write(self.root, {**self.T2[1], "app/src/app.py": "page = 1\n"})
        self.ordexa("green", "T-02")
        self.assertTrue((self.root / "app/report.xml").is_file())
        write(self.root, {"app/no-report": "x"})
        self.ordexa("refactor", "T-02", "--none", "短", ok=1, says="app 这一层没跑好")

    def test_exam_with_its_own_four(self):
        self.build(cli(), exam=False)
        self.ordexa("exam", ok=1, says=["unit 层的小测试还没写：没有 tests/four.exam", "test.unit.exam", "B-9901 会过、B-9902 会失败、B-9903 跳过、B-9904 崩掉"])
        write(self.root, {"tests/four.exam": FOUR["tests/four.exam"].replace("B-9904 崩掉 | no_such_name\n", "")})
        self.ordexa("exam", ok=1, says="小测试里没有 B-9904 崩掉")
        write(self.root, {"tests/four.exam": FOUR["tests/four.exam"].replace("no_such_name", "1 == 2")})  # 崩了的，报告里写成了断言失败
        self.ordexa("exam", ok=1, says=["B-9904 崩掉，应该读成“出错（不是断言失败）”，读出来是“断言失败”", "exam/unit.report.xml.gz"])
        write(self.root, FOUR)
        self.assertNotIn("重试", self.ordexa("exam", says="unit 层的通过、失败、跳过、崩掉都读得对"))
        self.first_start()  # 小测试留在仓库里，平时不跑它

    def test_two_reviewers_to_the_end(self):
        self.build(cli(), exam=False)
        write(self.root, FOUR)
        self.ordexa("exam")
        self.two_starts()
        self.ordexa("review", "U-02")
        text = self.request("reviews/U-02/1-product")
        for part in ("这里没有页面", "只看帮助、README、文档，照着从头用一次。从哪进来：命令行：supplies --help"):
            self.assertIn(part, text)
        self.answer()
        self.ordexa("review", "U-02")
        self.ordexa("verify")
        self.ordexa("rehearse")
        self.ordexa("audit")
        self.assertIn("这里没有页面", self.request("audit/1-product"))
        self.answer()
        self.ordexa("audit", says="全部完成")

    def test_report_that_was_not_written(self):
        """报告没写出来，就不指向它。"""
        self.load("s0")
        write(self.root, {**self.STUB, **self.T2[0], "no-report": "x"})
        said = self.ordexa("red", "T-02", ok=1, says=["没有写出报告", "tests/two.check，没有报告"])
        self.assertNotIn("report.json.gz", said)

    def deploys(self, **steps):
        """部署脚本里写死这一版会什么：旧版没有新功能。"""
        plan = deploy_plan()
        plan["steps"].update(steps)
        return {**cli("配置存在用户目录里"), "deploy.json": plan}

    READ = "test -f $1/site && cat $1/data\n"

    def rehearse(self, files, *says, ok=0):
        self.build(files, exam=False)
        write(self.root, {**FOUR, "deploy/smoke.sh": "test -f $1/site\n", "deploy/read.sh": self.READ})
        self.ordexa("exam")
        self.first_start()
        # 新版的冒烟多查一样旧版没有的，读法也用了旧版没有的功能
        write(self.root, {"deploy/smoke.sh": "test -f $1/site && grep -q take $1/site\n", "deploy/read.sh": "grep -q take $1/site && " + self.READ})
        self.card_two()
        return self.ordexa("rehearse", ok=ok, says=[*([] if ok else ["试演"]), *says])

    APP = "$HOME/{name}"

    def test_old_version_could_already_write(self):
        """按计划上一版已经有写数据的接口，mark 在旧版上没成：演练不过，不能说一句“没有比数据”就放行。"""
        files = self.deploys(mark=f"grep -q take {self.APP}/site && echo pen-3 >> {self.APP}/data")
        files["design/api.json"] = self.WRITES
        files["design/data.sql"] = "create table works (id int);\n"
        files["tasks/T-01.md"] = card("T-01", "B-001", operations="addWork", tables="works")
        self.build(files, exam=False)
        write(self.root, FOUR)
        self.ordexa("exam")
        self.first_start()
        self.card_two()
        said = self.ordexa("rehearse", says=["试演", "上一版（S-0）的 mark 没成，这次没有演练升级和退回"])  # 旧提交改不了，不能让它一直拦着
        self.assertNotIn("没有比数据", said)
        self.ordexa("close", "U-02")
        self.passed("U-02")
        self.ordexa("verify")
        self.assertNotIn("没有比数据", self.ordexa("rehearse", ok=1, says=["mark 没成", "这一步跑的是上一版（S-0 收口时的提交，", "重开它的卡补上、再收口"]))

    def test_a_script_mended_after_the_first_rehearsal(self):
        """第一次演练查出 smoke 写错，修好就过：上一版是修好以前送评审的那次提交，跑不起来只写明，后面照样能做。"""
        files = {**self.deploys(smoke=f"sh deploy/smoke.sh {self.APP}", rollback=self.BACK), **three_starts()}
        self.build(files, exam=False)
        write(self.root, {**FOUR, "deploy/smoke.sh": "test -f $1/sitee\n"})
        self.ordexa("exam")
        self.two_starts()
        self.ordexa("review", "U-02")
        self.ordexa("rehearse", ok=1, says="smoke 没成")
        write(self.root, {"deploy/smoke.sh": "test -f $1/site\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "smoke 的路径写错了")
        self.ordexa("rehearse", says=["试演", "上一版（U-02）的 smoke 没成，这次没有演练升级和退回", "-smoke"])
        self.assertNotIn("ordexa.py rehearse", self.ordexa("next"))
        self.answer()
        self.ordexa("review", "U-02")
        self.ordexa("close", "S-1")

    def test_upgrade_that_fails_is_still_refused(self):
        """从 upgrade 起跑的是这一版的脚本：试演也照旧要成。"""
        self.rehearse(self.deploys(upgrade="false"), "upgrade 没成", ok=1)

    def test_old_version_has_its_own_smoke(self):
        """退回去以后跑旧版自己那份冒烟；没有接口、写了 mark 的，升级和退回也比数据。"""
        said = self.rehearse(self.deploys(smoke=f"sh deploy/smoke.sh {self.APP}", rollback=f"sh -c 'git show {{prev}}:src/app.py > {self.APP}/site'"))
        self.assertNotIn("没有比数据", said)
        folder = max((self.root / "construction/rehearse").iterdir(), key=lambda p: int(p.name))
        order = [p.name.split(".")[0].split("-")[1] for p in sorted(folder.glob("*output.txt"))]
        self.assertEqual(order, ("build up migrate smoke read mark read restart read backup wipe read restore read stop smoke down "
                                 "build up migrate smoke read mark read build upgrade smoke read rollback smoke read stop down").split())

    BACK = f"sh -c 'git show {{prev}}:src/app.py > {APP}/site'"

    def test_old_version_is_read_its_own_way(self):
        """退回旧版以后，用旧版自己的读法读。"""
        self.rehearse(self.deploys(smoke=f"sh deploy/smoke.sh {self.APP}", read=f"sh deploy/read.sh {self.APP}", rollback=self.BACK))

    def test_stop_that_does_nothing(self):
        """停了以后冒烟还过：两种可能都说。"""
        self.rehearse(self.deploys(smoke=f"sh deploy/smoke.sh {self.APP}", rollback=self.BACK, stop="true"), "已经 stop 了，smoke 还是通过：stop 没真的停掉，或者 smoke 没在看装上的那一份", ok=1)

    def test_nothing_to_compare(self):
        """那时已经会写数据的，写不进、读不出就是没过；还不会的，照实说是哪一步没成。"""
        def one(can, *reads, mark=""):
            notes, reads = [], iter(reads)
            r = release.Rehearsal.__new__(release.Rehearsal)
            r.steps, r.count, r.on, r.notes, r.recorder = {"steps": {"mark": "x", "read": "x"}}, 7, {}, notes, SimpleNamespace(where=lambda label: label)
            r.can_write, r.step = lambda commit: can, lambda name, **_: mark if name == "mark" else next(reads)
            r.mark("上一版（S-0）", "c0")
            return r.last, "".join(notes)
        self.assertEqual(one(True, None, "pen-3"), ("pen-3", ""), "写之前读不出来不算错")
        for reads, why in ((("[]", "[]"), "mark 之后 read 和之前一样，mark 没写进去"), (("", ""), "read 什么都没打印"), ((None, None), "mark 成了，可 read 读不出来")):
            with self.assertRaises(base.Refuse) as caught:
                one(True, *reads)
            self.assertIn(why, caught.exception.text())
            last, note = one(False, *reads)
            self.assertIsNone(last)
            self.assertIn("上一版（S-0）没有比数据：", note)
            self.assertIn(why, note)
        self.assertEqual(one(False, "[]", mark=None), (None, "上一版（S-0）没有比数据：mark 没成"))

    def test_wipe_that_clears_nothing(self):
        """清空清错了地方、恢复什么都没做：前后读回来一样，也不能算过。"""
        self.rehearse(self.deploys(wipe=f"rm -f {self.APP}/dat", restore="echo 恢复好了"), "wipe 之后还读得到原来那条", ok=1)

    WRITES = {"openapi": "3.1.0", "paths": {"/works": {"post": {"operationId": "addWork", "x-requirements": [], "x-tables": {"read": [], "write": ["works"]}, "x-roles": {"公开": "都行"}, "x-caller": "external", "responses": {"201": {}}}}}}

    def test_no_write_interface_yet(self):
        """样板块只能查、写接口在后一个 START：第一次演练照实说没比，算过。后面的卡做完了，上一版还是那一块送评审时的提交，照样不拿它当会写的。"""
        mark = f"grep -q limit {self.APP}/site && echo pen-3 >> {self.APP}/data"
        more = three_starts()
        files = {**self.deploys(mark=mark), **more, "design/api.json": self.WRITES, "design/data.sql": "create table works (id int);\n", "tasks/T-03.md": card("T-03", "B-004", "T-02", operations="addWork", tables="works")}
        self.build(files, exam=False)
        write(self.root, FOUR)
        self.ordexa("exam")
        self.two_starts()
        self.ordexa("review", "U-02")
        self.ordexa("rehearse", says=["这一版没有比数据：mark 没成", "上一版（S-0）没有比数据：mark 没成"])
        self.answer()
        self.ordexa("review", "U-02")
        self.ordexa("close", "S-1")
        self.card_three()
        said = self.ordexa("rehearse", says="上一版（S-1）没有比数据：mark 没成")
        self.assertNotIn("这一版没有比数据", said)

    def test_data_lost_on_upgrade(self):
        self.build(self.deploys(upgrade=f"cp src/app.py {self.APP}/site && rm {self.APP}/data && touch {self.APP}/data"), exam=False)
        write(self.root, FOUR)
        self.ordexa("exam")
        self.two_starts()
        self.ordexa("rehearse", ok=1, says=["升级之后，读回来的不一样", "之前：pen-3"])

    def test_old_version_that_cannot_store_yet(self):
        """上一版还不会存东西：如实说没有比数据，不算演练失败。"""
        self.rehearse(self.deploys(mark=f"grep -q take {self.APP}/site && echo pen-3 >> {self.APP}/data"), "上一版（S-0）没有比数据：mark 没成")

    def test_only_what_really_ran(self):
        """旧包也一样：一步都没跑，不能说演练过了；没跑的、没比的都写明。"""
        plan = deploy_plan()
        self.load("all", {"deploy.json": {"steps": {}, "not_needed": dict.fromkeys(plan["steps"], "托管平台自己管")}})
        self.ordexa("rehearse", ok=1, says=["每一步都写了不需要，什么都没跑", "change"])
        shutil.rmtree(self.root)
        lost = ("smoke", "rollback", "mark", "read")
        self.load("all", {"deploy.json": {"steps": {k: v for k, v in plan["steps"].items() if k not in lost}, "not_needed": dict.fromkeys(lost, "平台自己管")}})
        self.ordexa("rehearse", says=["没有演练 smoke：平台自己管", "没有演练 rollback", "上一版（S-0）没有比数据：deploy.json 写着不需要 mark、read"])


class Speed(Case):
    """when: stage 的层量快慢：平时只有它自己那张卡跑；阶段收口、最后全量时，等别的都跑完，单独跑。"""

    def slow(self, ms="80 毫秒"):
        files = cli()
        run = 'import os\nos.makedirs("slow", exist_ok=True)' + RUNNER.replace("report.xml", "slow/report.xml").replace('"<testcase name=%s>%s</testcase>" % (', f'"<testcase name=%s><properties><property name=\\"speed\\" value=\\"5 万条里查：{ms}\\"/></properties>%s</testcase>" % (')
        files["commands.json"]["test"]["slow"] = {"run": f"{sys.executable} slow.py", "kind": "junit", "report": "slow/report.xml", "files": ["slow/*.check"], "exam": "tests/four.exam", "when": "stage"}
        files["commands.json"]["test"] = {k: files["commands.json"]["test"][k] for k in ("slow", "unit")}  # 写在前面也最后跑
        files["acceptance.json"].append(behavior("B-004", layer="slow"))
        files["tasks/T-02.md"] = card("T-02", "B-002, B-003, B-004", "T-01", files="src/**, tests/**, slow/**", risk="speed").rstrip("\n") + "\n## 要防什么\n- 灌 5 万条，一个人查，200 毫秒以内\n"
        self.build(files, exam=False)
        write(self.root, {**FOUR, "slow.py": run})

    def ran(self, what, env=None):
        """这一次跑了哪几层，照先后。"""
        folder = sorted((self.root / "construction").glob(what))[-1]
        return [r["env"].get(env) if env else r["name"] for r in json.loads((folder / "record.json").read_text(encoding="utf-8"))["commands"] if r["name"] in ("unit", "slow")]

    def test_runs_last_and_alone(self):
        self.slow()
        self.ordexa("exam")
        self.first_start()
        write(self.root, {**self.STUB, **self.T2[0], "slow/find.check": "B-004 查得快 | app.take(1) == 4\n"})
        self.ordexa("red", "T-02")
        write(self.root, self.T2[1])
        self.ordexa("green", "T-02")
        self.assertIn("slow", self.ran("runs/*-T-02-green"))
        self.ordexa("refactor", "T-02", "--none", "短")
        self.ordexa("done", "T-02", says="1 条量快慢的结果引用")
        self.assertEqual(self.ran("runs/*-T-02-done"), ["unit"])
        self.ordexa("close", "U-02", says="量快慢的 1 条没跑，等 S-1 收口时单独跑")
        self.assertEqual(self.ran("runs/*-U-02-close"), ["unit"])
        self.assertIn("B-004 5 万条里查：80 毫秒", self.ordexa("status"))
        self.passed("U-02")
        self.ordexa("verify")
        self.assertEqual(self.ran("verify/*"), ["unit", "slow"])
        self.assertEqual(self.ran("verify/*", "ORDEXA_WORKERS")[1], "1", "量快慢的只开一个进程，不和自己抢")
        self.assertEqual(self.log_rows("verify")[-1]["speed"], {"B-004": ["5 万条里查：80 毫秒"]})
        self.ordexa("rehearse")

    def test_performance_reviewer_sees_the_numbers(self):
        self.slow()
        self.ordexa("exam")
        self.first_start()
        write(self.root, {**self.STUB})
        self.card_done("T-02", {**self.T2[0], "slow/find.check": "B-004 查得快 | app.take(1) == 4\n"}, self.T2[1])
        self.ordexa("close", "U-02")
        self.passed("U-02")
        self.ordexa("verify")
        self.ordexa("rehearse")
        self.ordexa("audit")
        for role in ("performance", "final-auditor"):
            text = self.request(f"audit/1-{role}")
            self.assertIn("测试量到的数，自己再量一遍，别照抄", text)
            self.assertIn("B-004 5 万条里查：80 毫秒", text)

    def test_wrong_word(self):
        files = cli()
        files["commands.json"]["test"]["unit"]["when"] = "night"
        with tempfile.TemporaryDirectory() as folder:
            write(Path(folder), {"sources/PRD.md": "会算库存\n"})
            write(Path(folder) / "package", files)
            said = [p.text() for p in plan.Package(base.Project(folder)).check(8)]
        self.assertTrue(any("when 写的是“night”" in t and '量快慢的写 "stage"' in t for t in said), said)


if __name__ == "__main__":
    unittest.main()
