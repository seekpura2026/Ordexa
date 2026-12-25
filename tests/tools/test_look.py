"""tool/look.cjs：好页面一条都不报；同一页改坏一处，正好报出那一处。

要 node、装了 playwright 的目录（写在 NODE_PATH；没写就在起步模板的一份拷贝里装）和 Chromium（见 tests/README.md）。
"""
import atexit
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
CASES = Path(__file__).resolve().parent / "cases/look"
KIT = []


def kit():
    """装了 playwright 的 node_modules。"""
    if not KIT:
        given = os.environ.get("NODE_PATH", "")
        if given and any((Path(p) / name).is_dir() for p in given.split(os.pathsep) for name in ("playwright", "@playwright/test")):
            KIT.append(given)
        else:
            folder = tempfile.mkdtemp(prefix="look-kit-")
            atexit.register(shutil.rmtree, folder, ignore_errors=True)
            for name in ("package.json", "pnpm-lock.yaml"):
                shutil.copy(str(REPO / "starters/node-next" / name), folder)
            subprocess.run(["pnpm", "install", "--frozen-lockfile"], cwd=folder, check=True, stdout=subprocess.DEVNULL)
            KIT.append(folder + "/node_modules")
    return KIT[0]


class Look(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.box = Path(os.path.realpath(box.name))
        self.site = self.box / "site"
        shutil.copytree(str(CASES), str(self.site))
        self.good = (self.site / "good.html").read_text(encoding="utf-8")

    def spoil(self, *pairs):
        """好页面改坏几处，写成 bad.html。"""
        text = self.good
        for old, new in pairs:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        (self.site / "bad.html").write_text(text, encoding="utf-8")
        return "bad.html"

    def add(self, html):
        """在好页面的标题前面加一段。"""
        return self.spoil(("<h1>", html + "<h1>"))

    def look(self, verb, page, *options, code=0, env=None):
        done = subprocess.run(["node", str(REPO / "tool/look.cjs"), verb, page if "://" in page else str(self.site / page), *options], cwd=str(self.box),
                              env={**os.environ, "NODE_PATH": kit(), "TMPDIR": str(self.box), **(env or {})}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertEqual(done.returncode, code, done.stdout)
        return done.stdout

    def faults(self, text):
        return re.findall(r"^毛病：(.*)$", text, re.M)

    def one(self, says, verb, page, *options):
        """只有一处毛病，说的就是它。"""
        text = self.look(verb, page, *options, code=1)
        found = self.faults(text)
        self.assertEqual(len(found), 1, text)
        self.assertRegex(found[0], says)
        self.assertRegex(text.strip().split("\n")[-1], "^结论：查出 1 处毛病")
        return text


class Good(Look):
    def test_nothing_to_say(self):
        before, begin = sorted(p.name for p in self.site.iterdir()), time.monotonic()
        for verb in ("press", "contrast", "fit", "weigh", "shot"):
            text = self.look(verb, "good.html")
            self.assertNotIn("毛病：", text)
            self.assertNotIn("没查：", text)
            self.assertRegex(text.strip().split("\n")[-1], "^结论：(没有毛病|截好了)$")
        self.assertLess(time.monotonic() - begin, 60, "一页五样加起来一分钟以内")
        self.assertEqual(sorted(p.name for p in self.site.iterdir()), before, "不写页面所在的文件夹")
        self.assertNotIn("毛病：", self.look("contrast", "good.html#open"))


class Press(Look):
    def test_dead_button(self):
        """悬停和焦点圈会变样子，那不算反应。"""
        self.one(r"^button#down“加一行到最下面” 点了什么都没变（1440、390 宽）$", "press", self.spoil(('onclick="low.hidden = false"', "")))

    def test_dead_link(self):
        self.one(r"^a“规则” 点了什么都没变", "press", self.spoil(('<a href="#rules">领用规则</a>', '领用<a href="#">规则</a>')))

    def test_covered_by_the_bottom_bar(self):
        """弹层比底栏低一层：最下面的按钮，或者最后一行字，压在底栏下面。"""
        low, tail = ("z-index: 10", "z-index: 1"), "  <p>提交后主管会收到提醒。</p>\n"
        self.one(r"^点 button#ask“申领用品” 打开的弹层 div#sheet“申领用品” 的最后一行“提交后主管会收到提醒。”看不到：被 div\.bar“申领用品” 盖住", "press", self.spoil(low))
        text = self.look("press", self.spoil(low, (tail, "")), code=1)
        self.assertRegex(text, r"毛病：点 button#ask“申领用品” 打开的弹层 div#sheet“申领用品” 里的 button“取消” 点不到：五个点有 5 个点到的是 div\.bar")
        self.assertRegex(text, r"里的 button“提交” 点不到：五个点有 \d 个点到的是")

    def test_cut_off(self):
        """弹层放不下又不能滚。"""
        text = self.look("press", self.spoil(("max-height: 80vh; overflow: auto", "height: 70px; overflow: hidden")), code=1)
        self.assertRegex(text, r"最后一行“提交后主管会收到提醒。”看不到")

    def test_open_from_the_start(self):
        """#状态 已经开着弹层：压在它下面的不算毛病，但要说没点。"""
        text = self.look("press", "good.html#open", "--size", "390x844")
        self.assertRegex(text, "没查：button#ask“申领用品” 被一打开就在的弹层挡着，没点")

    SLIDES = '<div id="show" style="overflow:hidden;width:300px;height:120px"><div id="film" style="display:flex;width:900px;flex-wrap:wrap">' + "".join(
        f'<a href="#s{n}" style="width:300px;height:120px;background:#ddd">第{n}张</a>' for n in (1, 2, 3)) + '</div></div><button onclick="film.style.marginLeft = \'-300px\'">下一张</button>'

    def test_slides_waiting_their_turn(self):
        text = self.look("press", self.add(self.SLIDES))
        self.assertNotIn("毛病：", text)
        self.assertRegex(text, r"没查：div#show“.*” 里的 a“第2张”、a“第3张” 被裁在外面，要靠别的按钮挪过来，挪过来再看一眼（1440、390 宽）")

    def test_cut_off_but_not_a_slide_show(self):
        """竖着裁掉的，和整层一个都没露出来的，照旧是毛病。"""
        for name, old, new in (("竖着", "width:900px", "width:300px"), ("整层", "display:flex;width:900px", "display:flex;width:900px;margin-left:300px")):
            with self.subTest(name):
                text = self.look("press", self.add(self.SLIDES.replace(old, new)), "--size", "1440x900", code=1)
                self.assertRegex(text, "毛病：a“第3张” 点不到")
                self.assertNotIn("被裁在外面", text)

    HANDLES = "".join(f'<button role="{role}" aria-valuenow="1" aria-label="{role}">把手</button>' for role in ("slider", "separator"))

    def test_dragged_not_clicked(self):
        text = self.look("press", self.add(self.HANDLES))
        self.assertNotIn("毛病：", text)
        self.assertRegex(text, "没查：button“slider”、button“separator” 要拖或者按左右键，自己试一下（1440、390 宽）")

    def test_covered_handle(self):
        """把手被盖住照旧报；旁边不是把手的死按钮也照旧报。"""
        cover = '<div style="position:relative;width:200px">%s<div style="position:absolute;inset:0;background:#fff"></div></div><button>死的</button>'
        found = self.faults(self.look("press", self.add(cover % self.HANDLES), code=1))
        self.assertEqual(len(found), 3, found)
        self.assertRegex("\n".join(sorted(found)), r"button“separator” 点不到：.*\n.*button“slider” 点不到：.*\n.*button“死的” 点了什么都没变")

    def test_script_error(self):
        self.one(r"^button#late“慢慢来” 点出脚本错误：.*nope", "press", self.spoil(("setTimeout(() => { tab.textContent = '收好了' }, 700)", "nope()")))

    def test_missing_page(self):
        self.one(r"点了去的页面打不开：没有.html", "press", self.spoil(('href="#card"', 'href="没有.html"')))


class Contrast(Look):
    def test_light_text_on_a_picture(self):
        """图一半亮一半暗，字压在亮的那边。"""
        self.one(r"^对比不够 1\.\d+:1，要 4.5:1  p“仓库今天开到五点”  字 #ffffff 底 #dfe6e2", "contrast", self.spoil(("rgb(0 0 0 / .65)", "rgb(0 0 0 / 0)")))

    def test_only_its_tail_is_on_the_light_part(self):
        self.one(r"p“仓库今天开到五点”", "contrast", self.spoil(("rgb(0 0 0 / .65)", "linear-gradient(90deg, rgb(0 0 0 / .8) 110px, transparent 110px)")))

    def test_faded(self):
        self.one(r"p“黑色 0.5，每人每月两支。”", "contrast", self.spoil(("<p>黑色", '<p style="opacity:.5">黑色')))

    def test_big_text(self):
        """同一个灰，24 像素够，16 像素不够。"""
        self.one(r"要 4.5:1  p#low“新的一行”", "contrast", self.spoil(
            ('<p id="low" hidden>', '<p style="color:#888;font-size:24px">大的一行</p><p id="low" style="color:#888">')))

    def test_says_what_it_did_not_look_at(self):
        text = self.look("contrast", self.spoil(("<h1>", '<canvas id="chart" width="200" height="50"></canvas><iframe src="https://example.com/x" title="外面"></iframe><h1>')))
        self.assertRegex(text, "没查：画布 canvas#chart 里的字")
        self.assertRegex(text, "没查：框 https://example.com/x 里的内容")
        self.assertRegex(text, "没查：不联网，没去拿 https://example.com/x")
        self.assertRegex(text.strip().split("\n")[-1], r"^结论：没有毛病；有 3 样没查，要自己看$")

    def outlined(self, style):
        return self.add(f'<div style="background:linear-gradient(#eee,#ccc)"><p style="color:#fff;font:800 24px sans-serif;{style}">描边的字</p></div>')

    def test_outlined_text(self):
        svg = '<svg width="300" height="60"><rect width="300" height="60" fill="#ddd"/><text y="40" font-size="24" fill="#fff" stroke="#111" stroke-width="4" paint-order="stroke">图里的字</text></svg>'
        for page in (lambda: self.outlined("-webkit-text-stroke:4px #111;paint-order:stroke"), lambda: self.add(svg)):
            self.assertNotIn("毛病：", self.look("contrast", page()))

    def test_outline_that_does_not_help(self):
        for name, style, back in (("太细", "-webkit-text-stroke:1px #111;paint-order:stroke", "#[de]"), ("画在字上面", "-webkit-text-stroke:4px #111", "#[de]"),
                                  ("颜色和字差不多", "-webkit-text-stroke:4px #ddd;paint-order:stroke", "#dddddd"), ("几乎透明", "-webkit-text-stroke:4px rgb(0 0 0 / .05);paint-order:stroke", "#")):
            with self.subTest(name):
                self.one(f"^对比不够 1.*描边的字”  字 #ffffff 底 {back}", "contrast", self.outlined(style))

    def test_inside_a_scrolling_box(self):
        """页面自己不滚，里面一大块在滚：也一屏一屏查到底。"""
        self.one(r"p#rules“领用规则：每人每月不超过两次。”", "contrast", self.spoil(
            ("main { ", "html, body { height: 100%; overflow: hidden } main { box-sizing: border-box; height: 100%; overflow: auto; "), ('<p id="rules">', '<p id="rules" style="color:#aaa">')))


class Fit(Look):
    def test_one_row_too_wide_on_a_phone(self):
        self.one(r"^页面能左右滚，多出 \d+px：.*“待审批” 伸出去 \d+px.*（390 宽）$", "fit", self.spoil(("flex-wrap: wrap; ", "white-space: nowrap; ")))

    def test_small_target(self):
        """手机要 44，电脑 32 就够。"""
        self.one(r"^button#ask“申领用品” 点得到的地方只有 \d+×36，要 44（390 宽）$", "fit", self.spoil(('<button id="ask"', '<button id="ask" style="min-height:36px"')))

    def test_label_counts(self):
        self.one(r"^input 点得到的地方只有 1\d×1\d，要 44", "fit", self.spoil(("<label style", "<label for=x style")), "--width", "390")


class Weigh(Look):
    def test_by_kind(self):
        (self.site / "x.js").write_text("//" + "x" * 51198, encoding="utf-8")
        page = self.spoil(("<h1>", '<script src="x.js"></script><h1>'))
        text = self.look("weigh", page)
        code = (51200 + (self.site / page).stat().st_size) / 1024
        self.assertIn(f"代码 {code:.0f} KB，图 0.2 KB，字体 0.0 KB", text)
        self.one("^首屏 .* KB，超过 40 KB", "weigh", page, "--max", "40")

    def test_written_into_the_page(self):
        """写在代码里的图算图，不重复算进代码。"""
        page = self.spoil(("<h1>", '<img alt="" src="data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22%3E%3C!--' + "x" * 20480 + '--%3E%3C/svg%3E"><h1>'))
        text = self.look("weigh", page)
        self.assertRegex(text, r"代码 [34]\.\d KB，图 20 KB")

    def test_missing_file(self):
        self.one("^没下载到 没有.js", "weigh", self.spoil(("<h1>", '<script src="没有.js"></script><h1>')))


class Shot(Look):
    def size(self, path):
        return struct.unpack(">II", Path(path).read_bytes()[16:24])

    def test_sizes(self):
        out = self.box / "图"
        self.look("shot", "good.html#open", "--size", "1440x900,390x844", "--still", "--out", str(out))
        names = {p.name: self.size(p) for p in out.iterdir()}
        self.assertEqual(names, {"good-open-1440x900-still.png": (1440, 900), "good-open-390x844-still.png": (780, 1688)})
        self.assertRegex(self.look("shot", "good.html", "--slow", "--half", "--grey", "--out", str(out / "a.png")), r"放慢六倍：看见第一样东西 \d+\.\d 秒，最大的一块 \d+\.\d 秒")
        self.assertEqual(self.size(out / "a.png"), (1440, 900))
        path = re.search(r"^(/.*\.png)", self.look("shot", "good.html", "--full", "--y", "300"), re.M).group(1)
        self.assertGreater(self.size(path)[1], 1400)

    def test_misuse(self):
        for args, says in ((("draw", "good.html"), "第一个词写要做什么"), (("shot", "没有.html"), "没有这个文件"), (("fit", "good.html", "--full"), "不认识 --full"),
                           (("shot", "good.html", "--size", "大"), "写成 1440x900"), (("shot", "good.html", "--out", str(self.site / "图")), "在页面所在的文件夹里")):
            with self.subTest(says):
                self.assertIn(says, self.look(*args, code=2))
        self.assertIn("找不到 playwright", self.look("shot", "good.html", code=2, env={"NODE_PATH": ""}))


if __name__ == "__main__":
    unittest.main()
