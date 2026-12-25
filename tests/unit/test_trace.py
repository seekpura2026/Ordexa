"""对着原文和字段查的五样：原文的去处、原文的数、字段对接口、角色两边一样、样例对表。每条规则都有过的和不过的。"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import context  # noqa: F401
import base
import plan
import trace
from support import behavior, card, package_files, write


class Bench(unittest.TestCase):
    """直接在进程里查，不用每次起一个命令。"""

    def setUp(self):
        self.box = tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        self.root = Path(self.box.name)

    def check(self, step, files, sources=None):
        """返回 ([拦的], [提醒])。sources 的值可以是 bytes。"""
        for name, text in (sources or {"PRD.md": "会算库存\n"}).items():
            path = self.root / "sources" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text if isinstance(text, bytes) else text.encode())
        write(self.root / "package", files)
        project = base.Project(self.root)
        pack = plan.Package(project)
        getattr(pack, f"check_{step}")()
        return [f"{p.name}｜{p.what}｜{p.where}" for p in pack.shapes or pack.problems], project.notes

    def found(self, words, rows):
        self.assertTrue(any(all(w in r for w in ([words] if isinstance(words, str) else words)) for r in rows), f"没有 {words}：{rows}")

    def quiet(self, words, rows):
        self.assertFalse([r for r in rows if words in r])


def r(number, source, text="x", **more):
    return {"id": f"R-{number:03}", "text": text, "source": source if isinstance(source, list) else [source], "origin": "written", "scope": "in", **more}


# ---- 原文每一段都有去处 ----

class Passages(unittest.TestCase):
    def cut(self, text, plain=False):
        """[(哪一种, 起, 止)]，标题不列。"""
        return [(p.kind, p.first, p.last) for p in trace.passages(trace.lines_of(text), plain)[0] if p.kind != "title"]

    def test_markdown(self):
        cases = {
            "表格": ("| 物品 | 上限 |\n|---|--:|\n| 笔 | 50 |\n| 纸<br>A4 | 5 |\n| | |\n", [("row", 3, 3), ("row", 4, 4)]),
            "没有外框的表格": ("物品 | 上限\n---|---\n笔 | 50\n\n下面是正文", [("row", 3, 3), ("text", 5, 5)]),
            "格子里有竖线": ("|甲|乙|\n|-|-|\n|`a|b`|c \\| d|\n", [("row", 3, 3)]),
            "嵌套列表": ("- 笔\n  - 蓝的\n    1. 细的\n  接着说蓝的\n* 纸\n", [("item", 1, 1), ("item", 2, 2), ("item", 3, 4), ("item", 5, 5)]),
            "中文编号": ("1、登录\n2.选物品\n（3）提交\n① 完成\n", [("item", n, n) for n in range(1, 5)]),
            "小数不是编号": ("领用\n3.5 元以内不用审批\n", [("text", 1, 2)]),
            "条款一条一段": ("3.1.1 单次最多 50 件。\n3.1.2 每人每月 3 次。\n第十条 离职要归还。\n", [("text", n, n) for n in range(1, 4)]),
            "代码块": ("说明\n```json\n{\n\n# 不是标题\n}\n```\n", [("text", 1, 1), ("code", 2, 7)]),
            "代码块里有更短的围栏": ("````\n```\n甲\n```\n````\n乙\n", [("code", 1, 5), ("text", 6, 6)]),
            "没收尾的代码块不吞后面": ("```\n甲\n\n乙\n", [("text", 2, 2), ("text", 4, 4)]),
            "标题": ("# 总则\n## 1.2 审批\n##没空格\n短标题\n===\n正文\n", [("text", 6, 6)]),
            "一整句下面有横线，不是标题": ("库存不够时不能批准，要说清还剩几件。\n---\n", [("text", 1, 1)]),
            "编号标题": ("第一章 总则\n\n一、范围\n\n给员工用。\n\n3.2 审批\n主管批。\n", [("text", 5, 5), ("text", 8, 8)]),
            "下面没有正文的编号行是内容": ("3.1 审批\n3.2 发货\n", [("text", 1, 1), ("text", 2, 2)]),
            "有数的不当标题": ("3.2 单次最多 50 件\n\n说明\n", [("text", 1, 1), ("text", 3, 3)]),
            "引用和注释": ("> 保留 3 年\n\n<!-- 注释\n还是注释 -->\n正文<!-- x -->\n", [("text", 1, 1), ("text", 5, 5)]),
            "目录、横线、空格不算": ("[TOC]\n- [1 总则](#1-总则)\n***\n&nbsp;\n<br>\n", []),
            "HTML 表格": ("<table>\n<tr><th>名</th></tr>\n<tr><td>笔</td>\n<td>50</td></tr>\n<tr><td>纸</td></tr></table>\n", [("row", 3, 4), ("row", 5, 5)]),
            "文件开头的表头": ("---\ntitle: 申领\n---\n正文\n", [("text", 2, 2), ("text", 4, 4)]),
        }
        for name, (text, wanted) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.cut(text), wanted)
                self.assertEqual(self.cut(text.replace("\n", "\r\n")), wanted)

    def test_plain_text(self):
        self.assertEqual(self.cut("1. 总则\n给员工用。\n2. 流程\n员工提。\n主管批。\n", True), [("text", n, n) for n in (2, 4, 5)])
        self.assertEqual(self.cut("员" * 40 + "\n接着上一行。\n", True), [("text", 1, 2)], "手工折的行算一段")

    def test_line_numbers_are_the_editors(self):
        self.assertEqual(trace.lines_of("甲\u2028乙\x0c丙\r\n丁\n"), ["甲\u2028乙\x0c丙", "丁"])


class Places(Bench):
    PRD = "# 申领\n\n员工提申请。\n\n- 笔\n- 纸\n"

    def one(self, rows, prd=PRD, name="PRD.md", **files):
        return self.check(1, {"decisions.json": [], "requirements.json": rows, **files}, {name: prd})

    def test_every_passage(self):
        self.assertEqual(self.one([r(1, "PRD.md:3"), r(2, ["PRD.md:5-6"])]), ([], []))
        bad, _ = self.one([r(1, "PRD.md:3"), r(2, "PRD.md:5")])
        self.assertEqual(bad, ["没去处｜这一段没有去处：“纸”｜sources/PRD.md:6"])

    def test_same_lines_with_a_mark_and_windows_newlines(self):
        for data in (b"\xef\xbb\xbf" + self.PRD.encode(), self.PRD.replace("\n", "\r\n").encode(), self.PRD.encode("utf-16"), self.PRD.encode("gb18030")):
            with self.subTest(data[:4]):
                bad, _ = self.one([r(1, "PRD.md:3"), r(2, "PRD.md:5")], data)
                self.assertEqual(bad, ["没去处｜这一段没有去处：“纸”｜sources/PRD.md:6"])

    def test_decisions_and_scope(self):
        bad, _ = self.check(1, {"requirements.json": [r(1, "./PRD.md:3", scope="out")], "decisions.json": [
            {"id": "D-01", "topic": "t", "choice": "c", "status": "written", "source": ["PRD.md:5-6"]}]}, {"PRD.md": self.PRD})
        self.assertEqual(bad, [], "指着它的是 R 还是 D、进不进范围都行")

    def test_background(self):
        def back(*at, why="目录"):
            return self.one([r(1, "PRD.md:3")], **{"explore/background.json": [{"at": a, "why": why} for a in at]})[0]
        for at in ("PRD.md:5-6", "PRD.md"):
            self.assertEqual(back(at), [])
        self.found(["格式不对", "第 1 条缺 why"], back("PRD.md", why=" "))
        self.found(["出处不对", "行号超出了文件"], back("PRD.md:5-60"))
        self.found(["出处不对", "没有.md"], back("没有.md"))
        self.assertEqual(len([b for b in back("没有.md") if "没去处" in b]), 2)

    def test_whole_folder_in_the_background(self):
        files = {"decisions.json": [], "requirements.json": [r(1, "PRD.md:1")], "explore/background.json": [{"at": "旧/", "why": "作废的旧稿"}]}
        self.assertEqual(self.check(1, files, {"PRD.md": "甲\n", "旧/a.md": "乙\n", "旧/b/c.txt": "丙\n"})[0], [])

    def test_lead_in_goes_with_its_list(self):
        prd = "可以申领这些：\n\n- 笔\n- 纸：\n  - A4\n\n满 50 件时：\n\n- 找经理\n"
        rows = [r(1, "PRD.md:3"), r(2, "PRD.md:5"), r(3, "PRD.md:9")]
        self.assertEqual([b.split("｜")[2] for b in self.one(rows, prd)[0]], ["sources/PRD.md:7"], "有数的引子自己要有去处")

    def test_more_than_twenty_become_one(self):
        for count, items in ((20, 20), (21, 1)):
            bad, _ = self.one([], "".join(f"- 第{n}样\n" for n in range(count)))
            self.assertEqual(len(bad), items)
        self.assertIn("共 21 处", bad[0])
        self.assertIn("sources/PRD.md:20：", bad[0])
        self.assertNotIn("sources/PRD.md:21：", bad[0])

    def test_reminders_only(self):
        prd = "员工提申请。\n主管审批。\n\n![流程](a.png)\n"
        bad, notes = self.check(1, {"decisions.json": [], "requirements.json": [r(1, "PRD.md:1")], "explore/background.json": [{"at": "a.png", "why": "流程和正文一样"}]}, {"PRD.md": prd, "a.png": b"\x89PNG"})
        self.assertEqual(bad, [])
        self.found("这几行没有，看看是不是漏了：PRD.md:2", notes)
        self.found("原文里有图片，图上的要求工具读不到，自己打开看一遍再登记：PRD.md:4", notes)

    def test_a_title_with_nothing_below(self):
        """要求只写在标题里：只提醒，说清在哪几行。"""
        def told(prd, *rows, **files):
            bad, notes = self.one([r(n, at) for n, at in enumerate(rows, 1)], prd, **files)
            self.assertEqual(bad, [])
            return [n.split("：")[1].split("。")[0] for n in notes if "这几个标题下面没有正文，标题本身可能就是要求" in n]
        two = "# 订单\n\n## 超过 5 天没付款自动取消\n\n### 用户可以取消未发货的订单。\n\n---\n## 退货\n正文\n"
        self.assertEqual(told(two, "PRD.md:9"), ["PRD.md:5"], "下面是更小一级的标题，算有正文")
        self.assertEqual(told("## 甲\n## 乙\n\n丙\n===\n丁\n---\n", "PRD.md:3"), ["PRD.md:1、PRD.md:2、PRD.md:6"])
        self.assertEqual(told(two, "PRD.md:9", "PRD.md:5"), [], "有 R 指着它")
        self.assertEqual(told(two, "PRD.md:9", **{"explore/background.json": [{"at": "PRD.md:5", "why": "只是分节"}]}), [])
        (self.root / "package/explore/background.json").unlink()
        self.assertEqual(told("## 目录\n- [退货](#退货)\n## 流程\n![图](a.png)\n## 表\n| 甲 |\n|---|\n## 退货\n正文\n", "PRD.md:9"), [], "图片、目录、表头都算下面有东西")

    def test_one_source_for_everything(self):
        items = "".join(f"- 第{n}样\n" for n in range(30))
        self.found("出处指得太宽，看不出说的是哪一句，也就查不出漏：R-001 的 PRD.md:1-30（30 段）", self.one([r(1, "PRD.md:1-30")], items)[1])
        self.quiet("指得太宽", self.one([r(1, "PRD.md:1-20"), r(2, "PRD.md:21-30")], items)[1])

    def test_csv(self):
        sheet = '名称,说明\n笔,"第一行\n第二行"\n纸,x\n'
        bad, _ = self.one([r(1, "表.csv:2")], sheet, "表.csv")
        self.assertEqual([b.split("｜")[2] for b in bad], ["sources/表.csv:4"])

    def test_no_requirements_yet(self):
        bad, notes = self.check(1, {"decisions.json": []}, {"PRD.md": self.PRD})
        self.assertEqual(bad, [])
        self.found("还没有 requirements.json，没查原文", notes)


class Files(Bench):
    """资料不一定是 PRD。每个文件都要读到：登记过、有“原名.md”文字版，或写明只是背景。"""
    PROTO = "<!doctype html><button>提交申请</button><button>再来一单</button>\n"
    TURNED = "# 原型.html 的文字版\n\n- 提交申请：在“领东西”\n- 再来一单：在“详情/已发货”\n"

    def look(self, sources, *rows, background=()):
        """([拦的], [提醒])"""
        shutil.rmtree(self.root / "sources", True)
        return self.check(1, {"decisions.json": [], "requirements.json": list(rows), "explore/background.json": [{"at": at, "why": "用不上"} for at in background]}, sources)

    def unread(self, sources, *rows, **more):
        return [name for b in self.look(sources, *rows, **more)[0] if "没人读过" in b for name in b.split("｜")[2].split()]

    def test_a_few_lines_of_a_json(self):
        """接口文档点到一行就算读过，可要说一声只点到几行；全点到、写进背景的不说。"""
        sources = {"PRD.md": "员工提申请。\n", "openapi.yaml": "a: 1\nb: 2\n\nc: 3\n", "价格.json": '{\n"a": 1,\n"b": 2\n}\n'}
        some = r(1, ["PRD.md:1", "openapi.yaml:2", "价格.json:2"])
        bad, notes = self.look(sources, some)
        self.assertEqual((bad, notes), ([], ["JSON、YAML 点到几行就算读过了，没点到的看看有没有漏：openapi.yaml 点到 1 行、共 3 行、价格.json 点到 1 行、共 2 行"]))
        self.assertEqual(self.look(sources, r(1, ["PRD.md:1", "openapi.yaml:1-4", "价格.json:2"]), background=["价格.json:3"]), ([], []))

    def test_only_the_prd_was_read(self):
        sources = {"PRD.md": "员工提申请。\n", "原型.html": self.PROTO, "物品清单.xlsx": b"PK\x03\x04\0", "发货页.png": b"\x89PNG\0", "制度.docx": b"PK\x03\x04\0", "openapi.yaml": "a: 1\nb: 2\n", "旧代码/app.ts": "x\n"}
        one = r(1, "PRD.md:1")
        self.assertEqual(self.unread(sources, one), sorted(f"sources/{n}" for n in sources if n != "PRD.md"))
        self.assertEqual(self.look(sources, one, r(2, "openapi.yaml:1-2"), background=["原型.html", "物品清单.xlsx", "发货页.png", "制度.docx", "旧代码/"]), ([], []))

    def test_only_a_prototype(self):
        rows = [r(1, "原型.html.md:3")]
        self.assertEqual(self.unread({"原型.html": self.PROTO}), ["sources/原型.html"])
        bad, _ = self.look({"原型.html": self.PROTO, "原型.html.md": self.TURNED}, *rows)
        self.assertEqual(bad, ["没去处｜这一段没有去处：“再来一单：在“详情/已发货””｜sources/原型.html.md:4"])
        self.assertEqual(self.look({"原型.html": self.PROTO, "原型.html.md": self.TURNED}, *rows, r(2, "原型.html.md:4"))[0], [])

    def test_only_a_spreadsheet(self):
        book, turned = b"PK\x03\x04\0", "# 物品清单.xlsx 的文字版\n\n| 编号 | 名称 | 备注 |\n|---|---|---|\n| OF-0001 | A4 纸 | |\n| OF-0005 | 碳粉盒 | 只有行政部能领 |\n"
        self.assertEqual(self.unread({"物品清单.xlsx": book}), ["sources/物品清单.xlsx"])
        bad, _ = self.look({"物品清单.xlsx": book, "物品清单.xlsx.md": turned}, r(1, "物品清单.xlsx.md:5"))
        self.assertEqual(bad, ["没去处｜这一段没有去处：“OF-0005 | 碳粉盒 | 只有行政部能领”｜sources/物品清单.xlsx.md:6"])
        self.assertEqual(self.look({"物品清单.xlsx": book, "物品清单.xlsx.md": turned}, r(1, "物品清单.xlsx.md:5-6"))[0], [])

    def test_what_does_not_count_as_read(self):
        proto = {"原型.html": self.PROTO}
        self.assertEqual(self.unread(proto, r(1, "原型.html:1")), ["sources/原型.html"], "点到一行，别的屏还是没人看")
        self.assertEqual(self.unread({"发货页.png": b"\x89PNG\n\0\n"}, r(1, "发货页.png:1")), ["sources/发货页.png"], "图片没有行号")
        self.assertEqual(self.unread({**proto, "原型.html.md": "# 原型\n\n"}), ["sources/原型.html"], "空的文字版")
        self.assertEqual(self.unread({"PRD.pdf": b"%PDF\0", "PRD.md": "员工提申请。\n"}, r(1, "PRD.md:1")), ["sources/PRD.pdf"], "同名的不一定是同一份")

    def test_many_become_one(self):
        bad, _ = self.look({f"旧代码/{n}.ts": "x\n" for n in range(30)})
        self.assertEqual(len(bad), 1)
        self.found(["30 份资料没人读过", "共 30 份"], bad)


# ---- 原文的数没丢 ----

class Numbers(Bench):
    def lost(self, line, *texts, **more):
        _, notes = self.check(1, {"decisions.json": [], "requirements.json": [r(n, "PRD.md:1", t, **more) for n, t in enumerate(texts, 1)]}, {"PRD.md": line + "\n"})
        return [n for n in notes if n.startswith("原文这几行的数")]

    def test_one_table_is_said_once(self):
        """一张价目表二十行，合成一处说；隔着标题的是另一张。写进背景的不说。"""
        table = "| 名称 | 单价 |\n|---|---|\n" + "".join(f"| 笔 {n} 号 | {n}00 元 |\n" for n in range(11, 15))
        text = "# 价目\n\n" + table + "\n# 另一张\n\n" + table + "\n最多 50 件\n"
        files = {"decisions.json": [], "requirements.json": [r(1, "PRD.md:1-18", "照价目表")]}
        note, = [n for n in self.check(1, files, {"PRD.md": text})[1] if n.startswith("原文这几行的数")]
        self.assertIn("都没写：PRD.md:5-8 这张表里 4 行 的 11，1100，12，1200，13，1300，14，1400、PRD.md:14-17 这张表里 4 行 的 ", note)
        self.assertIn("、PRD.md:19 的 50。", self.check(1, {**files, "requirements.json": [r(1, "PRD.md:1-19", "照价目表")]}, {"PRD.md": text})[1][-1])
        files["explore/background.json"] = [{"at": "PRD.md:3-17", "why": "价目表整张照搬"}]
        self.assertEqual([n for n in self.check(1, files, {"PRD.md": text})[1] if n.startswith("原文这几行的数")], [])

    def test_kept(self):
        for line, text in [
                ("单次最多 50 件", "最多 50 件"), ("1. 单次最多 50 件", "最多五十件"), ("上限 1,200 元", "上限 1200 元"), ("预算 5 万元", "预算 50000 元"), ("预算 50000 元", "预算五万元"),
                ("3 天内", "三天内"), ("打 8.50 折", "打 8.5 折"), ("超过 5% 要说明", "超过百分之五要说明"), ("2026年12月24日上线", "2026-12-24 上线"), ("１２ 件", "12 件"),
                ("见 3.2 节，第 4 章，https://a.b/99", "照附录"), ("用 A4 纸，编码 UTF-8", "用复印纸"), ("1）登录 2）提交", "登录、提交"), ("员工可以：1）登录；2）导出（含明细）；3) 打印", "登录、导出、打印"), ("先①登录再②导出", "先登录再导出"), ("~~最多~~ 1~50 件", "1 到 50 件"), ("长 3*4 米", "长 3 米，宽 4 米"), ("## 3.2 审批", "审批")]:
            with self.subTest(line):
                self.assertEqual(self.lost(line, text), [])

    def test_lost(self):
        for line, text, said in [
                ("单次最多 50 件，保留 3 年", "最多 50 件", "PRD.md:1 的 3。"), ("最多 50 件", "最多 5 件", "50"), ("超过 5% 要说明", "超过 5 件要说明", "5%"),
                ("2026-12-24 上线", "2026-12-25 上线", "2026-12-24"), ("最多（50）件", "有上限", "50"), ("最多 0.5 倍", "最多 5 倍", "0.5"),
                ("数量（1–50）、单位", "数量从 1 起", "PRD.md:1 的 50。"), ("分五档（0–4）打分", "从 0 起打分", "PRD.md:1 的 4。"), ("金额 numeric(24,8) 存", "金额按 24 位存", "PRD.md:1 的 8。"),
                ("数量 1~50 件", "数量从 1 起", "PRD.md:1 的 50。")]:
            with self.subTest(line):
                self.found(said, self.lost(line, text))

    def test_any_row_that_points_there_is_enough(self):
        self.assertEqual(self.lost("最多 50 件，保留 3 年", "最多 50 件", "保留 3 年"), [])
        self.assertEqual(self.lost("最多 50 件", "有上限", note="原话写 50"), [])

    def test_table(self):
        rows = [r(1, "PRD.md:3", "笔最多 50"), r(2, "PRD.md:4", "纸有上限")]
        _, notes = self.check(1, {"decisions.json": [], "requirements.json": rows}, {"PRD.md": "| 序号 | 物品 | 上限 |\n|--|--|--|\n| 1 | 笔 | 50 |\n| 2 | 纸 | 7 |\n"})
        self.found("都没写：PRD.md:4 的 7。", notes)

    def test_never_blocks(self):
        self.assertEqual(self.check(1, {"decisions.json": [], "requirements.json": [r(1, "PRD.md:1", "有上限")]}, {"PRD.md": "最多 50 件\n"})[0], [])


# ---- 字段对得上接口、角色两边一样 ----

SCHEMAS = {
    "Unit": {"type": "string", "enum": ["支", "包"]},
    "Item": {"type": "object", "properties": {"itemName": {"type": "string"}, "unit": {"$ref": "#/components/schemas/Unit"}, "parent": {"$ref": "#/components/schemas/Item"}}},
    "Line": {"allOf": [{"$ref": "#/components/schemas/Item"}, {"description": "只有说明"}, {"type": "object", "properties": {"quantity": {"type": "integer"}, "available": {"type": "integer"}}}]},
    "Request": {"type": "object", "properties": {
        "reason": {"type": ["string", "null"]}, "lines": {"type": "array", "items": {"$ref": "#/components/schemas/Line"}},
        "owner": {"anyOf": [{"type": "object", "properties": {"name": {"type": "string"}}}, {"type": "null"}]},
        "by": {"oneOf": [{"type": "object", "properties": {"userId": {}}}, {"type": "object", "properties": {"jobId": {}}}]},
        "labels": {"type": "object", "additionalProperties": {"type": "object", "properties": {"text": {"type": "string"}}}},
        "extra": {"type": "object", "additionalProperties": True}, "raw": {"type": "object"}}}}


def json_body(schema):
    return {"content": {"application/json": {"schema": schema}}}


def operation(name, good=None, body=None, roles=("员工", "主管"), code="200", **more):
    return {"operationId": name, "x-requirements": ["R-001"], "x-caller": "page", "x-tables": {"read": [], "write": []}, "x-roles": {k: "自己的" for k in roles},
            "responses": {code: json_body(good) if good else {}, "409": {"$ref": "#/components/responses/Refused"}}, **({"requestBody": json_body(body)} if body else {}), **more}


def ref(name):
    return {"$ref": f"#/components/schemas/{name}"}


def paths():
    return {
        "/requests/{id}": {"parameters": [{"name": "id", "in": "path", "schema": {"type": "string"}}], "get": operation("getRequest", ref("Request"))},
        "/requests": {"get": operation("listRequests", {"type": "object", "properties": {"items": {"type": "array", "items": ref("Request")}, "total": {"type": "integer"}}}),
                      "post": operation("createRequest", {"type": "object", "properties": {"id": {"type": "string"}}},
                                        {"type": "object", "properties": {"reason": {"type": "string"}, "items": {"type": "array", "items": {"type": "object", "properties": {"quantity": {}}}}}}, code="201")},
        "/items": {"get": operation("listItems", {"type": "array", "items": ref("Item")})},
        "/approve": {"post": operation("approveRequest", ref("Request"), roles=("主管",))},
        "/old": {"get": operation("oldThing")}}


OPS = "getRequest, listRequests, createRequest, listItems, oldThing"


class Pages(Bench):
    def page(self, body, roles="员工, 主管", operations=OPS, api=None, **more):
        files = package_files()
        text = f"---\nid: P-01\nroute: /x\ntitle: 详情\nroles: {roles}\nrequirements: R-001\noperations: {operations}\nstates: 默认\n---\n"
        refused = json_body({"type": "object", "properties": {"code": {}, "details": {"type": "object", "properties": {"left": {}}}}})
        files["design/api.json"] = {"openapi": "3.1.0", "paths": api or paths(), "components": {"schemas": SCHEMAS, "responses": {"Refused": refused}}}
        files["design/pages/P-01.md"] = text + body
        files["commands.json"] = {**files["commands.json"], "open": "x", "test": {**files["commands.json"]["test"], "e2e": {"run": "x", "kind": "playwright", "files": ["e2e/*"]}}}
        write(self.root / "package", more)
        bad, notes = self.check(6, files)
        return [b for b in bad if "可没有页面用它" not in b], notes

    def fields(self, *cells, title="字段"):
        return self.page(f"## {title}\n| 显示 | 来自 | 格式 |\n|---|---|---|\n" + "".join(f"| 甲 | {c} | `x.y[]` |\n" for c in cells))


class Fields(Pages):
    def test_good(self):
        for cell in ["`getRequest.reason`", "`getRequest.lines[].itemName`", "`getRequest.lines[].unit`", "`getRequest.lines[].parent.parent.unit`", "`getRequest.lines[].quantity` / `lines[].available`",
                     "`getRequest.lines[].quantity / available`", "`getRequest.lines[].{quantity,available}`", "`getRequest.owner.name`", "`getRequest.by.jobId`", "`getRequest.labels.zh.text`",
                     "`getRequest.extra.anything.at.all`", "`listRequests.items[].reason`", "`listRequests[].reason`", "`listRequests.items[].lines[].itemName`", "`listRequests.total`", "`listItems[].itemName`",
                     "getRequest.reason", "`getRequest`", "登录的人", "`getRequest.lines[0].itemName`", "`getRequest.lines.itemName`", "`getRequest:200.reason`", "`getRequest.code`"]:
            with self.subTest(cell):
                self.assertEqual(self.fields(cell)[0], [])
                for word in ("认不出", "没有核对", "不是数组"):
                    self.quiet(word, self.fields(cell)[1] if cell != "登录的人" else [])

    def test_missing(self):
        for cell, says in [("`getRequest.reson`", "接口 getRequest 的返回里没有它，那一层有 reason"), ("`getRequest.lines[].count`", "available、itemName"), ("`getRequest.owner.phone`", "name"),
                           ("`getRequest.labels.zh.no`", "text"), ("`getRequest.reason.x`", "没有它"), ("`listItems[].quantity`", "itemName"), ("getRequest.nope", "没有它"),
                           ("`getRequest.lines[].itemName`、`lines[].nope`", "lines[].nope：接口 getRequest"), ("`getRequets.reason`", "没有 getRequets 这个接口，像是 getRequest"),
                           ("`createRequest.nope`", "没有它")]:
            with self.subTest(cell):
                bad, _ = self.fields("`getRequest.reason`", cell)
                self.assertEqual(len(bad), 1, bad)
                self.found(["断链", says, "design/pages/P-01.md:14"], bad)

    def test_carries_on_from_the_row_above(self):
        bad, notes = self.fields("`getRequest.lines[].itemName`", "`lines[].quantity`、`lines[].available`", "`reason`")
        self.assertEqual((bad, [n for n in notes if "show roles" not in n]), ([], []))
        self.found("items[].nope：接口 listRequests", self.fields("`listRequests.items[].reason`", "`items[].nope`")[0])
        bad, _ = self.fields("`getRequest.reason`", "`lines[].quantity`", "`lines[].nope`")
        self.found(["lines[].nope", "P-01.md:15"], bad)

    def test_not_sure_only_reminds(self):
        for cell, says in [("`GET /requests`", "认不出"), ("`localStorage`", "认不出"), ("`session.user`", "认不出"), ("`oldThing.x`", "没写清返回或请求的结构，页面的字段没法核对：oldThing"),
                           ("`getRequest.raw.x`", "没写清返回"), ("`getRequest.owner[].name`", "不是数组，去掉 []"), ("`createRequest.reason`", "只在请求里有")]:
            with self.subTest(cell):
                bad, notes = self.fields("`getRequest.reason`", cell)
                self.assertEqual(bad, [])
                self.found(says, notes)
        self.found("写成 `操作名.路径`", self.fields("`session.user`")[1])

    def test_form_looks_at_the_request(self):
        for cell in ("`createRequest.reason`", "`createRequest.items[].quantity`", "`getRequest.id`", "`getRequest.reason`"):
            with self.subTest(cell):
                self.assertEqual(self.fields(cell, title="表单")[0], [])
        self.found("接口 createRequest 的请求里没有它", self.fields("`createRequest.id`", title="表单")[0])
        self.found("接口 createRequest 的请求里没有它", self.fields("`createRequest.items[].count`", title="表单")[0])

    def test_actions(self):
        table = "## 动作\n| 按钮 | 点了之后 |\n|---|---|\n| 提交 | 调 `createRequest`，带上 `createRequest.reason`，去 `createRequest.id` 那一页；`index.html`，不够时说 `createRequest.details.left` |\n"
        self.assertEqual(self.page(table)[0], [])
        self.found("createRequest.note：接口 createRequest 的返回和请求里没有它", self.page(table.replace("createRequest.reason", "createRequest.note"))[0])

    def test_other_sections_are_not_read(self):
        self.assertEqual(self.page("## 布局\n`getRequest.nope[]`\n```\n## 字段\n`getRequest.nope`\n```\n")[0], [])

    def test_pages_without_any_field(self):
        self.found("可没找到写明来自哪个接口的字段，没有核对：P-01", self.page("## 布局\n左边\n")[1])
        self.quiet("可没找到写明", self.page("", operations="")[1])

    def test_an_operation_the_page_did_not_list(self):
        bad, notes = self.page("## 字段\n- 原因：`getRequest.reason`\n", operations="listItems")
        self.assertEqual(bad, [])
        self.found("表头的 operations 里没写：package/design/pages/P-01.md:11 的 getRequest", notes)

    def test_circles_and_broken_references(self):
        api = paths()
        SCHEMAS["A"] = {"allOf": [ref("A")], "properties": {"b": ref("A")}}
        self.addCleanup(SCHEMAS.pop, "A")
        body = "## 字段\n- `listItems.b.b.b`\n- `listItems.c`\n"
        api["/items"]["get"]["responses"]["200"] = json_body(ref("A"))
        self.found("listItems.c：接口 listItems 的返回里没有它，那一层有 b", self.page(body, api=api)[0])
        api["/items"]["get"]["responses"]["200"] = json_body({"allOf": [ref("A"), ref("Gone")]})
        bad, notes = self.page(body, api=api)
        self.assertEqual(bad, [], "字段可能在指丢的那一份里")
        self.found(["$ref 指到了不存在的地方", "Gone"], notes)


class Roles(Pages):
    ACTION = "## 动作\n| 按钮 | 谁看得见 | 点了之后 |\n|---|---|---|\n| 批准 | %s | `approveRequest` |\n"

    def test_same(self):
        self.assertEqual(self.page("", operations="getRequest")[0], [])

    def test_a_role_the_operation_does_not_allow(self):
        bad, _ = self.page("", roles="员工, 仓库", operations="getRequest")
        self.assertEqual(len(bad), 1)
        self.found(["断链", "P-01 给 仓库 用", "getRequest 的 x-roles 里没有 仓库（有 主管、员工）", "package/design/pages/P-01.md:5"], bad)
        self.found("没有 员工", self.page("", roles="员工", operations="approveRequest")[0])

    def test_an_action_only_some_can_see(self):
        self.assertEqual(self.page(self.ACTION % "本部门主管，待审批时", operations="getRequest, approveRequest")[0], [])
        bad, _ = self.page(self.ACTION % "员工", operations="getRequest, approveRequest")
        self.found(["“动作”说 approveRequest 给 员工 用", "P-01.md:13"], bad)

    def test_an_action_that_does_not_say_who(self):
        for body in ("", self.ACTION % "待审批时"):
            bad, notes = self.page(body, operations="getRequest, approveRequest")
            self.assertEqual(bad, [])
            self.found("approveRequest 不让 员工 调，“动作”表里也没写谁看得见", notes)

    def test_everyone(self):
        api = paths()
        api["/items"]["get"]["x-roles"] = {"公开": "全部"}
        self.assertEqual(self.page("", roles="员工, 仓库", operations="listItems", api=api)[0], [])
        bad, notes = self.page("", roles="所有人", operations="approveRequest")
        self.assertEqual(bad, [])
        self.found("拿不准谁对", notes)

    def test_reminders(self):
        _, notes = self.page("", roles="员工", operations="getRequest")
        self.found("接口让这些角色调，可没有哪一页给他用：getRequest 的 主管", notes)
        api = paths()
        del api["/items"]["get"]["x-roles"]
        bad, notes = self.page("", operations="listItems", api=api)
        self.assertEqual(bad, [])
        self.found("没写 x-roles（谁能调、看得到哪几条），权限没法核对：listItems", notes)


# ---- 样例数据 ----

SQL = """create type kind as enum ('pen', 'paper');
create table app.item (
  id bigint primary key, -- 编号，自己长
  "Name" text not null default 'a,b(',
  price numeric(10, 2) check (price >= 0),
  status text not null check (status in ('on', 'off')),
  constraint one unique (id, price)
);
alter table app.item add column if not exists note text;
create table request (id int, state kind, foreign key (id) references app.item (id));
create table copy (like request);
"""


class Examples(Bench):
    def look(self, **files):
        pack = {**package_files(), "design/data.sql": SQL, **{f"examples/{k}.json": v for k, v in files.items()}}
        bad, notes = self.check(7, pack)
        return [b for b in bad if "examples/" in b], [n for n in notes if "样例" in n]

    def test_good(self):
        items = [{"id": 1, "Name": "笔", "price": 2, "status": "on", "note": None, "_说明": "x"}, {"id": 2, "status": "off"}]
        self.assertEqual(self.look(item=items, request=[{"id": 1, "state": "pen"}, {"state": "paper"}]), ([], []))
        self.assertEqual(self.look(), ([], []), "没有样例就不查")

    def test_wrong(self):
        self.found(["断链", "没有 items 这张表，像是 app.item", "examples/items.json"], self.look(items=[])[0])
        (self.root / "package/examples/items.json").unlink()
        self.found(["断链", "表 app.item 没有 itemName 这一列，像是 Name", "examples/item.json:4"], self.look(item=[{"id": 1, "itemName": "笔"}])[0])
        self.found(["格式不对", "最外层应该是数组"], self.look(item={"id": 1})[0])
        self.found(["格式不对", "读不出来"], self.look(item="[{")[0])

    def test_states(self):
        bad, notes = self.look(item=[{"status": "on"}, {"status": "gone"}])
        self.assertEqual(bad, [])
        self.found("app.item.status 缺 off、request 一条都没有", notes)
        self.found("app.item.status 写了 gone", notes)

    def test_columns_it_cannot_read(self):
        bad, notes = self.look(copy=[{"whatever": 1}])
        self.assertEqual(bad, [])
        self.found("没有核对：copy", notes)


class AnyType(Pages):
    """接口文件和样例里任何位置写成任何类型，都不许抛 Python 的错。"""

    def spots(self, value, path=()):
        yield path
        for key, inner in value.items() if isinstance(value, dict) else enumerate(value[:2]) if isinstance(value, list) else ():
            yield from self.spots(inner, path + (key,))

    def test_api(self):
        body = "## 字段\n- `getRequest.lines[].parent.unit`\n- `listItems[].itemName`\n- `getRequest.by.nope`\n## 表单\n- `createRequest.items[].quantity`\n"
        self.page(body)
        name = self.root / "package/design/api.json"
        good = json.loads(name.read_text(encoding="utf-8"))
        count = 0
        for path in list(self.spots(good))[1:]:
            for new in (None, 7, "#/x/1", [], {}, [7], {"x": 7}, True):
                data = json.loads(json.dumps(good))
                at = data
                for key in path[:-1]:
                    at = at[key]
                at[path[-1]] = new
                name.write_text(json.dumps(data), encoding="utf-8")
                count += 1
                with self.subTest(path=path, new=new):
                    pack = plan.Package(base.Project(self.root))
                    pack.check_6()
        self.assertGreater(count, 1000)

    def test_examples_and_background(self):
        for value in (None, 7, "x", [], {}, [7], [None], [{"id": {"a": [1]}}], [{"status": ["on"]}], True):
            with self.subTest(value):
                files = {**package_files(), "design/data.sql": SQL, "examples/item.json": json.dumps(value), "explore/background.json": json.dumps(value), "decisions.json": []}
                self.check(1, files)
                self.check(7, files)


if __name__ == "__main__":
    unittest.main()
