"""小程序起步模板：浏览器替身、微信官方编译、单元测试、页面测试；故意弄坏的每样都红，说得出是什么；配真后端；旧小程序配新后端；走一张卡。

要 node、pnpm、装好的 Chromium；Backend 那一类还要 Docker（见 tests/README.md）。官方编译和页面测试都不联网、不登录。
"""
import gzip
import json
import os
import re
import shutil
import signal
import subprocess
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import test_starters
import runner
from base import Project
from support import Case, REPO, behavior, card, git, write

STARTER, CASES = REPO / "starters/weapp-native", Path(__file__).resolve().parent / "cases/weapp"
BLOCKS = Path(__file__).resolve().parent / "cases/blocks"
JUNK = shutil.ignore_patterns("node_modules", ".preview", "dist", "miniprogram_npm", "test-results")
LAYERS = json.loads((STARTER / "commands.json").read_text(encoding="utf-8"))["test"]
E2E = ["tests/e2e/requests.spec.ts", "tests/e2e/stand-in.spec.ts"]
HERO = ["tests/e2e/hero.spec.ts", "tests/e2e/notch.spec.ts", "tests/e2e/phone.spec.ts"]


class Weapp(test_starters.Starter):
    """模板放好、装好；folder 是小程序在项目里的位置。"""

    def lay(self, *cases, folder="."):
        self.weapp = self.root / folder
        shutil.copytree(str(STARTER), str(self.weapp), ignore=JUNK)
        for case in cases:
            shutil.copytree(str(CASES / case), str(self.weapp), dirs_exist_ok=True)
        if cases:
            shutil.rmtree(str(self.weapp / "miniprogram/pages/home"))
        write(self.root, {"package/tool/page_rules.js": (REPO / "tool/page_rules.js").read_text(encoding="utf-8")})
        self.run_in("pnpm install --frozen-lockfile")

    def alone(self, *cases):
        self.lay(*cases)
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "小程序")
        patch = mock.patch.dict(os.environ, {"ORDEXA_WORKERS": "2"})
        patch.start()
        self.addCleanup(patch.stop)
        self.project = Project(self.root)

    def databases(self):
        """单独用的时候没有库；配后端的那一类再换回去。"""
        return []

    def run_in(self, command, ok=0, says=(), **env):
        done = subprocess.run(command, shell=True, cwd=str(self.weapp), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env={**os.environ, **env})
        self.assertEqual(done.returncode, ok, done.stdout)
        for text in [says] if isinstance(says, str) else says:
            self.assertIn(text, done.stdout)
        return done.stdout

    def weapp_layer(self, name, *files):
        with mock.patch.dict(test_starters.LAYERS, LAYERS):
            return self.layer(name, *files)

    def swap(self, name, old, new):
        """改一处，返回改回来的办法。"""
        path = self.weapp / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        return lambda: path.write_text(text, encoding="utf-8")


class Alone(Weapp):
    def test_skeleton(self):
        """刚抄出来的空骨架：类型、检查、官方编译都过；第三层没有账号，都说“没做”、退出 1；主题照 tokens.css 生成。"""
        self.alone()
        self.run_in("pnpm check")
        self.run_in("node scripts/compile.cjs", says=["官方编译过了", "没有联网，没有登录"])
        self.assertEqual(git(self.root, "status", "--porcelain"), "", "编译不留下要提交的东西")
        self.run_in("node scripts/upload.mjs preview", 1, "没做预览：缺 AppID")
        self.run_in("node scripts/upload.mjs upload 1.0.0 第一版", 1, "没做上传：缺上传密钥", WEAPP_APPID="wx0000000000000000", WEAPP_KEY_FILE="")
        write(self.box, {"假的.key": "x"})
        self.run_in("node scripts/upload.mjs upload 1.0.0 第一版", 1, "没做上传：miniprogram/utils/config.ts 里 trial 的接口地址还是", WEAPP_APPID="wx0000000000000000", WEAPP_KEY_FILE=str(self.box / "假的.key"))
        self.run_in("node scripts/old-weapp.mjs", 1, "没做：写上一次发布的提交或标签")
        self.device()
        self.theme()

    def device(self):
        self.run_in("node scripts/device.mjs", 1, ["没做：主旅程在 iPhone 上走通", "7 条里 7 条没做"])
        path = self.weapp / "device-check.json"
        rows = json.loads(path.read_text(encoding="utf-8"))
        for row in rows:
            row.update(who="李雷", when="2026-12-25", device="iPhone 15", commit=git(self.root, "rev-parse", "HEAD").strip(), ok=True)
        path.write_text(json.dumps([*rows[:-1], {**rows[-1], "device": ""}], ensure_ascii=False), encoding="utf-8")
        self.run_in("node scripts/device.mjs", 1, ["没做：读屏（没写什么手机）", "7 条里 1 条没做"])
        path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        self.run_in("node scripts/device.mjs", says="7 条都有人看过")
        back = self.swap("miniprogram/app.ts", "globalData: {}", "globalData: { x: 1 }")
        self.run_in("node scripts/device.mjs", 1, "之后小程序又改过")
        back()

    def theme(self):
        write(self.root, {"package/design/tokens.css": ":root {\n  --color-surface: #fff; /* 底 */\n  --color-text: #222222;\n  --color-primary: #2f7de1;\n  --color-on-primary: #ffffff;\n  --color-danger: #d54941;\n  --text-sm: 12px;\n  --space-4: 1rem;\n  --shadow-overlay: ;\n}\n@media (prefers-reduced-motion: reduce) { :root { --duration: 0ms; } }\n"})
        self.run_in("pnpm check", 1, "app.wxss 和 package/design/tokens.css 对不上：运行 node scripts/theme.mjs")
        self.run_in("node scripts/theme.mjs")
        self.run_in("node scripts/theme.mjs --check")
        made = (self.weapp / "miniprogram/app.wxss").read_text(encoding="utf-8")
        for part in ("--color-primary: #2f7de1;", "--text-sm: 26rpx; /* 原来 12px", "--space-4: 32rpx;", "从 #2f7de1 加深", "从 #d54941 加深"):
            self.assertIn(part, made)
        self.assertNotIn("--shadow-overlay", made)
        ratios = [float(x) for x in re.findall(r"/\* ([\d.]+):1", made)]
        self.assertTrue(len(ratios) >= 7 and min(ratios) >= 4.5, ratios)

    def test_whole(self):
        """从空目录：装、类型、官方编译、单元、页面全过；页面测试两路同时跑。替身的每一种组件都用到。"""
        self.alone("app", "fake")
        self.run_in("pnpm check")
        self.run_in("node scripts/compile.cjs", says="官方编译过了")
        report, code, _ = self.weapp_layer("unit", "tests/unit/requests.test.ts")
        self.assertEqual(([t["status"] for t in report.tests], code), (["passed", "passed"], 0), report.problems)
        report, code, env = self.weapp_layer("e2e", *E2E)
        self.assertEqual((self.statuses(report), code, report.problems), ({f"B-0{n}": "passed" for n in (10, 12, 13, 30, 31, 32, 33)}, 0, []), report.tests)
        self.assertEqual(len(env["E2E_PORTS"].split(",")), 2)
        shots = {a["name"] for t in report.tests for a in t["attachments"] if a["name"].startswith("shot-")}
        self.assertEqual(shots, {"shot-375", "shot-320", "shot-430"})
        self.run_in("pnpm exec vitest run && node -e ''", says="2 passed")  # 不带路径也不会把 .spec.ts 捡进来

    def test_tabs(self):
        """有底部栏、到底加载、自定义导航栏的。"""
        self.alone()
        shutil.copytree(str(CASES / "tabs"), str(self.weapp), dirs_exist_ok=True)
        self.run_in("node scripts/compile.cjs", says="官方编译过了")
        report, code, _ = self.weapp_layer("e2e", "tests/e2e/tabs.spec.ts")
        self.assertEqual((self.statuses(report), code, report.problems), ({"B-040": "passed"}, 0, []), report.tests)

    def test_page_ts_is_the_same_one(self):
        """page.ts 和网页那两套只差宽度从哪来、包在哪一层；axe.ts 一个字不差。"""
        web = REPO / "starters/node-next/tests/support"
        mine = STARTER / "tests/support"
        self.assertEqual((mine / "axe.ts").read_bytes(), (web / "axe.ts").read_bytes())
        ours, theirs = ((folder / "page.ts").read_text(encoding="utf-8").splitlines() for folder in (mine, web))
        only = [line for line in ours if line not in theirs]
        self.assertEqual(len(only), 12, only)
        self.assertTrue(all(re.search(r"SIZES|TALL|NARROW|ORDEXA_SIZES|shot-375|root|covered|自定义导航栏", line) for line in only), only)
        self.assertEqual(len([line for line in theirs if line not in ours]), 4)


class Broken(Weapp):
    """故意弄坏，每样都红，说得出是什么。"""

    def test_compile(self):
        """微信官方编译拦的：标签没闭合、组件路径错、写了不存在的页、体积超了。浏览器那一份也拦组件路径错。"""
        self.alone("app", "fake")
        page = "miniprogram/pages/requests/index"
        big = "miniprogram/utils/big.ts"
        write(self.weapp, {big: "export const big = '" + os.urandom(1_200_000).hex() + "'\n"})
        for name, old, new, says in [
            (f"{page}.wxml", "</text>", "", ["官方编译不过 10038", "pages/requests/index.wxml", "unexpected end tag: view"]),
            (f"{page}.wxml", "</t-button></view>\n</view>", "</t-button></view>\n", ["检查不过", "pages/requests/index.wxml 第 1 行：这个标签没有闭合"]),
            (f"{page}.json", "tdesign-miniprogram/tag/tag", "tdesign-miniprogram/tag/tagg", ["官方编译不过 10009", "pages/requests/index.json"]),
            ("miniprogram/app.json", "pages/parts/index", "pages/none/index", ["官方编译不过 10005", "pages/none/index"]),
            (f"{page}.ts", "import { ApiError, call } from", "import { big } from '../../utils/big'\nconsole.log(big)\nimport { ApiError, call } from", ["检查不过", "超过 2 MB"]),
        ]:
            with self.subTest(says):
                back = self.swap(name, old, new)
                said = self.run_in("node scripts/compile.cjs", 1, says)
                back()
                print("\n官方编译：" + "\n".join(line for line in said.splitlines() if "不过" in line)[:400])
        self.stops(f"{page}.wxml", "</text>", "", "pages/requests/index.wxml 第 11 行：这个标签没有闭合")
        self.stops(f"{page}.json", "tdesign-miniprogram/tag/tag", "tdesign-miniprogram/tag/tagg", "找不到组件：pages/requests/index.json 里的 tdesign-miniprogram/tag/tagg")
        self.stops(f"{page}.wxml", '<view class="bottom">', '<map longitude="1" /><view class="bottom">', "pages/requests/index.wxml：<map> 没在 usingComponents 里登记，浏览器替身里也没有这个内置组件")
        self.stops("miniprogram/pages/parts/index.wxml", "<scroll-view ", '<scroll-view refresher-enabled bind:refresherrefresh="more" ', "浏览器替身不认 <scroll-view> 的属性 refresher-enabled", "浏览器替身不认 <scroll-view> 的事件 refresherrefresh")
        back = self.swap(f"{page}.ts", "this.setData({ state: 'loading' })", "this.setData({ state: 'loading' }); document.title = 'x'")
        self.assertIn("Cannot find name 'document'", self.fails("pnpm check"))
        back()

    def fails(self, command):
        done = subprocess.run(command, shell=True, cwd=str(self.weapp), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertNotEqual(done.returncode, 0, done.stdout)
        return done.stdout

    def stops(self, name, old, new, *says):
        """浏览器替身编译时就停。"""
        with self.subTest(says):
            back = self.swap(name, old, new)
            self.run_in("node preview/serve.mjs", 1, says, E2E_PORT=str(test_starters.quiet_range(1)))
            back()

    def test_pages(self):
        """页面测试拦的：对比度不够、按钮太小、调了没写的 wx 接口（页面自己把错误接住了也拦）。三样各弄坏一次，各跑一次。"""
        self.alone("app", "fake")
        for name, old, new, ident, says in [
            ("miniprogram/app.wxss", "--td-warning-color: #8a4b00", "--td-warning-color: #e37318", "B-010", ["“默认”有", "[axe]", "color-contrast"]),
            ("miniprogram/pages/requests/index.wxml", '<t-button block theme="primary" size="large"', '<t-button block theme="primary" size="small"', "B-010", ["[touch] 320、375、430 宽", "“新建申请”", "手机上至少 40×40"]),
            ("miniprogram/pages/requests/index.ts", "onShow() { this.load() },", "onShow() { try { wx.scanCode({}) } catch { /* 不说 */ } this.load() },", "B-010", ["[console] 控制台", "浏览器替身没有 wx.scanCode"]),
        ]:
            with self.subTest(says):
                back = self.swap(name, old, new)
                report, _, _ = self.weapp_layer("e2e", E2E[0])
                back()
                found = {t["title"].split(" › ")[-1][:5]: t for t in report.tests}
                self.assertEqual(found[ident]["status"], "failed:assertion", report.tests or report.problems)
                for part in says:
                    self.assertIn(part, found[ident]["message"])
                print("\n页面测试：" + found[ident]["message"][:400])


class Designed(Weapp):
    """有设计的页面：满屏的头部、画布、自己的字、动效。用办公用品申领的首屏（cases/weapp/hero）。"""

    def test_hero(self):
        """类型、官方编译、页面测试都过；字和页面一起在主包里，不到 100 KB。"""
        self.alone("hero")
        self.run_in("pnpm check")
        said = self.run_in("node scripts/compile.cjs", says="官方编译过了")
        size = int(re.search(r"主包 (\d+) KB", said).group(1))
        print(f"\n首屏那个小程序：主包 {size} KB")
        self.assertLess(size, 100)
        report, code, _ = self.weapp_layer("e2e", *HERO)
        self.assertEqual((self.statuses(report), code, report.problems), ({f"B-05{n}": "passed" for n in range(7)}, 0, []), report.tests)
        [saved] = sorted((self.project.construction / "runs").rglob("*report.json.gz"))[-1:]
        self.assertIn('scanCode {\\"result\\":\\"CABINET-7\\"}', gzip.decompress(saved.read_bytes()).decode("utf-8"), "报告里要看得出是测试替手机答的")

    def test_broken(self):
        """画布不写替代文字、标题钻到胶囊和刘海底下、画布太大、画布用了只写在 wxss 里的字：都红，说得出是什么。"""
        self.alone("hero")
        page, chain = "miniprogram/pages/hero/index", "miniprogram/utils/chain.ts"
        for name, old, new, says in [
            (f"{page}.wxml", ' aria-label="{{said}}"', "", ["role-img-alt: #chain"]),
            (f"{page}.wxml", "height: {{tall}}px; padding-right: {{right}}px", "height: {{tall}}px; justify-content: flex-end", ["[capsule] 320、375、430 宽 view.bar“办公用品”：被胶囊挡住了：照 wx.getMenuButtonBoundingClientRect() 让开"]),
            (f"{page}.wxml", "padding-top: {{top}}px", "", ["[capsule] 320、375、430 宽 view.bar“办公用品”：被刘海、状态栏挡住了：照 wx.getWindowInfo().statusBarHeight 让开"]),
            (chain, "const scale = Math.min(wx.getWindowInfo().pixelRatio, MOST / Math.max(look.width, look.height))", "const scale = 2 * wx.getWindowInfo().pixelRatio + MOST * 0", ["[console]", "微信最大 1365"]),
            (chain, "22px Huangyou", "22px Figures", ["[console]", "画布里用了 Figures", "要用 wx.loadFontFace 装的字"]),
        ]:
            with self.subTest(says):
                back = self.swap(name, old, new)
                report, _, _ = self.weapp_layer("e2e", HERO[1])
                back()
                [found] = report.tests
                self.assertEqual(found["status"], "failed:assertion", report.tests or report.problems)
                for part in says:
                    self.assertIn(part, found["message"])
                print("\n页面测试：" + found["message"][:300])


class Backend(Weapp):
    """放进真后端的 weapp/，照 README 接上：两边一起起、连真的库，主旅程走通；旧小程序配新后端。"""

    databases = test_starters.Starter.databases

    def join(self, starter):
        self.prepare(starter, [BLOCKS / "both/base", BLOCKS / starter / "base", BLOCKS / "both/requests", BLOCKS / starter / "requests"])
        self.lay("app", folder="weapp")
        self.weapp = self.root
        config = json.loads((self.root / "tsconfig.json").read_text(encoding="utf-8"))
        config["exclude"].append("weapp")
        write(self.root, {"tsconfig.json": json.dumps(config, indent=2)})
        self.layers = json.loads(re.search(r"```json\n(.*?)```", (STARTER / "README.md").read_text(encoding="utf-8"), re.S).group(1))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "小程序 1.0")
        git(self.root, "tag", "v1.0")

    def together(self, starter):
        self.join(starter)
        with mock.patch.dict(test_starters.LAYERS, self.layers["test"]):
            report, code, _ = self.layer("weapp-unit", "weapp/tests/unit/requests.test.ts")
            self.assertEqual(([t["status"] for t in report.tests], code), (["passed", "passed"], 0), report.problems)
            report, code, env = self.layer("weapp", "weapp/tests/e2e/requests.spec.ts")
        self.assertEqual((self.statuses(report), code, report.problems), ({"B-010": "passed", "B-012": "passed", "B-013": "passed"}, 0, []), report.tests)
        self.assertEqual(len(env["E2E_PORTS"].split(",")), 2)

    def old_and_new(self, route, field):
        """新后端多给一个字段，旧小程序照样过；把旧字段改了名，就红。小程序自己同时也改了，跑的必须是旧的那份。"""
        self.swap("weapp/miniprogram/pages/new/index.wxml", "提交申请", "交上去")
        self.swap(route, field, f"{field}, 'x' as extra")
        port = str(test_starters.quiet_range(1))
        self.run_in("node weapp/scripts/old-weapp.mjs v1.0", says=["（v1.0），配", "1 passed", "旧小程序配新后端过了"], E2E_PORT=port)
        self.swap(route, f"{field}, 'x' as extra", field.replace("r.item", "r.item as goods"))
        self.run_in("node weapp/scripts/old-weapp.mjs v1.0", 1, ["1 failed", "旧小程序配新后端没过"], E2E_PORT=port)
        self.assert_clean([port])

    def opened(self, kill):
        """打开看：后端带着演示数据一起开。Ctrl-C 或者被直接杀掉，后端、库、端口都不留下。"""
        port = str(test_starters.quiet_range(1))
        with open(str(self.box / "output.txt"), "w", encoding="utf-8") as stream:
            process = subprocess.Popen(["node", "weapp/scripts/open.mjs"], cwd=str(self.root), env={**os.environ, "E2E_PORT": port}, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
        self.addCleanup(lambda: process.poll() is None and runner.stop_all(process))
        end = time.monotonic() + 90
        while "按 Ctrl-C 停。\n" not in self.output().rpartition("浏览器替身开着")[2]:
            self.assertIsNone(process.poll(), self.output())
            self.assertLess(time.monotonic(), end, self.output())
            time.sleep(0.2)
        self.assertIn("账号 lilei", self.output())
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as reply:
            self.assertIn("浏览器替身", reply.read().decode())
        family = runner.descendants(process.pid)
        process.send_signal(kill)
        process.wait(20)
        self.assert_clean([port], family, wait=10)

    def test_node_next(self):
        self.together("node-next")
        self.run_in(self.layers["check"])
        self.run_in(self.layers["build"], says="官方编译过了")
        self.old_and_new("lib/request-list.ts", "r.item")

    def test_node_fastify_next(self):
        self.together("node-fastify-next")

    def test_open(self):
        self.join("node-next")
        self.opened(signal.SIGINT)
        self.opened(signal.SIGKILL)


class Rehearse(Case):
    """只有小程序时的部署演练：拿工具的 rehearse 真走一遍。卡和行为用最小包里的，走得快；部署的是首屏那个小程序。"""

    def begin(self):
        shutil.copytree(str(STARTER), str(self.root), ignore=JUNK)
        shutil.copytree(str(CASES / "hero"), str(self.root), dirs_exist_ok=True)
        shutil.rmtree(str(self.root / "miniprogram/pages/home"))
        plan = json.loads((STARTER / "deploy.json").read_text(encoding="utf-8"))
        for step in ("mark", "read"):
            del plan["not_needed"][step]
            plan["steps"][step] = f"node scripts/rehearse.mjs {step} {{dir}} {{port}}"
        ignore = (self.root / ".gitignore").read_text(encoding="utf-8")
        self.build({"deploy.json": plan}, exam=False)
        write(self.root, {".gitignore": ignore + "report.xml\n"})
        git(self.root, "commit", "-qam", "小程序")
        self.env = {**self.env, "HOME": os.environ["HOME"], "ORDEXA_WORKERS": "2"}
        self.ordexa("exam")
        self.first_start()

    def outputs(self):
        folder = sorted((self.root / "construction/rehearse").iterdir(), key=lambda p: int(p.name))[-1]
        return {p.name.split(".")[0]: p.read_text(encoding="utf-8") for p in folder.glob("*output.txt")}

    def nothing_left(self):
        left = subprocess.run(["ps", "-axo", "pid,command"], stdout=subprocess.PIPE, text=True).stdout
        self.assertEqual([line for line in left.splitlines() if "ordexa-" in line and str(self.box.name) in line and "serve.mjs" in line], [])
        self.assertEqual([p for p in (self.box / "tmp").rglob("weapp") if p.is_dir()], [])

    def later(self, old, new, name="miniprogram/pages/hero/index.wxml"):
        path = self.root / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def test_whole(self):
        """换了首屏的字以后演练：装、开、看、停、升、退都走到，手机里存的没变；没上传、没发布写在报告里。"""
        self.begin()
        self.later("这个月领了", "本月领了")
        self.card_two()
        print("\n" + self.ordexa("rehearse", says=["试演", "上一版（S-0）", "真正的上传、提审、发布没跑，要负责人给 AppID 和上传密钥"]))
        said = self.outputs()
        order = [name.split("-")[1] for name in sorted(said)]
        self.assertEqual(order, "build up smoke mark read restart read read down build up smoke build upgrade smoke rollback smoke stop smoke down".split())
        by = {name: next(text for key, text in sorted(said.items(), reverse=True) if key.endswith(name)) for name in ("upgrade", "rollback")}
        for text in by.values():
            self.assertIn("手机里存的没有变：以后送到 二楼行政部", text)
        self.assertIn("没跑：真正的上传、提审、发布", said["02-up"])
        smokes = [said[key] for key in sorted(said) if key.endswith("smoke")]
        self.assertEqual(["本月领了" in text for text in smokes], [True, False, True, False, False])
        self.assertEqual(["这个月领了" in text for text in smokes], [False, True, False, True, False])
        self.assertIn("ERR_CONNECTION_REFUSED", smokes[-1])
        self.nothing_left()

    def test_lost(self):
        """新版换了存的名字，没管旧的：升级那一步红，说出之前之后，也收拾干净。"""
        self.begin()
        for name in ("hero", "place"):
            self.later("StorageSync('place'", "StorageSync('address'", f"miniprogram/pages/{name}/index.ts")
        self.card_two()
        print("\n" + self.ordexa("rehearse", ok=1, says=["演练失败", "upgrade 没成", "手机里存的不一样了。之前：以后送到 二楼行政部；之后：没有了"]))
        self.nothing_left()


class OneCard(Case):
    """用 ordexa.py 真走一张卡。工具还不认 375、320、430，只在这份副本里换掉那三个数。"""

    def test_card(self):
        shutil.copytree(str(STARTER), str(self.root), ignore=JUNK)
        for case in ("app", "fake"):
            shutil.copytree(str(CASES / case), str(self.root), dirs_exist_ok=True)
        shutil.rmtree(str(self.root / "miniprogram/pages/home"))
        page = "---\nid: P-01\ntitle: 我的申请\nroute: /pages/requests/index\nroles: 员工\njourneys: J-01\noperations: \nrequirements: R-001\nstates: 加载失败\n---\n列表。\n"
        commands = {k: v for k, v in json.loads((STARTER / "commands.json").read_text(encoding="utf-8")).items() if k != "starter"}
        commands["install"] = "pnpm install --frozen-lockfile --prefer-offline"
        rows = [behavior("B-013", layer="e2e", page="P-01", states=["加载失败"]), behavior("B-011")]
        files = {"design/pages/P-01.md": page, "commands.json": commands, "acceptance.json": rows, "deploy.json": json.loads((STARTER / "deploy.json").read_text(encoding="utf-8")),
                 "tasks/T-01.md": card("T-01", "B-013, B-011", pages="P-01"), "plan.json": {"lines": 1, "starts": [{"id": "S-0", "title": "申领", "goal": "g", "units": [{"id": "U-01", "title": "申领", "journeys": ["J-01"], "tasks": ["T-01"]}]}]}}
        shutil.copyfile(str(self.root / ".gitignore"), str(self.box / "ignore"))
        self.build(files, exam=False)
        (self.root / "package/tasks/T-02.md").unlink()  # 最小包里带的，用不着
        shutil.copyfile(str(self.box / "ignore"), str(self.root / ".gitignore"))
        for extra in ("src", "runner.py"):
            path = self.root / extra
            shutil.rmtree(str(path)) if path.is_dir() else path.unlink()
        reports = self.root / "package/tool/reports.py"
        text = reports.read_text(encoding="utf-8")
        self.assertIn('WIDTHS = ("390", "768", "1280")', text)
        write(self.root, {"package/tool/reports.py": text.replace('("390", "768", "1280")', '("375", "320", "430")')})
        # 从还没做的样子开始：断网不说，大宗算错
        good = {name: (self.root / name).read_text(encoding="utf-8") for name in ("miniprogram/pages/requests/index.ts", "miniprogram/utils/requests.ts")}
        write(self.root, {"miniprogram/pages/requests/index.ts": good["miniprogram/pages/requests/index.ts"].replace("else this.setData({ state: 'failed' })", "else this.setData({ state: 'ready' })"),
                          "miniprogram/utils/requests.ts": good["miniprogram/utils/requests.ts"].replace("quantity >= 50", "quantity > 50")})
        self.stamp()
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "骨架")
        subprocess.run("pnpm install --frozen-lockfile", shell=True, cwd=str(self.root), check=True, stdout=subprocess.DEVNULL)
        self.env = {**self.env, "HOME": os.environ["HOME"], "ORDEXA_WORKERS": "2"}
        self.ordexa("exam", says="checkState 也考过了")
        print("\n" + self.ordexa("red", "T-01"))
        write(self.root, good)
        self.ordexa("green", "T-01")
        shots = sorted(p.name for p in (self.root / "construction/shots/P-01").iterdir())
        self.assertEqual([s for s in shots if s.startswith("加载失败")], [f"加载失败-员工-{w}.jpg" for w in ("320", "375", "430")])
        print(self.ordexa("refactor", "T-01", "--none", "很短", says="页面规则查了 1 页 1 个状态"))
        print(self.ordexa("done", "T-01"))


if __name__ == "__main__":
    unittest.main()
