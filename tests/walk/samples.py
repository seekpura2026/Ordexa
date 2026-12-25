#!/usr/bin/env python3
"""三个不是“一个网站加一个库”的小样品，各从 init 走到终审：命令行、后台加小程序、作品展示。每一步都照 next 打印的命令做。

用法：python3 tests/walk/samples.py --work <还不存在的目录> [--only cli|weapp|works]
样品的文件在 samples/：每个目录里 package/ 是包，别的目录名是“哪一步放进去”。每个两分钟以内；超过就算没过。
"""
import argparse
import json
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from walk import REPO, Walk, put  # noqa: E402
from support import make_skill  # noqa: E402

STARTER = REPO / "starters/node-next"
STEPS = {1: ["surfaces.json", "decisions.json", "requirements.json", "explore/background.json"], 2: ["explore"], 3: ["spec.md", "DECISIONS.md"], 4: ["model.md"], 5: ["design/pages", "design/system.md", "design/look", "design/tokens.css", "design/rules.json", "demo"],
         6: ["design/architecture.md", "design/external.md", "design/api.json", "design/data.sql", "commands.json", "deploy.json"], 7: ["acceptance.json", "tasks", "plan.json", "examples"], 8: ["START.md"]}
LIMIT = 300  # 机器忙的时候 works 要 100 秒上下


class Sample(Walk):
    """先按步写包，再一张卡一张卡做。用不上的模板删掉：没有接口就没有 api.json，没有库就没有 data.sql。"""
    name = ""
    LEFT = ()  # 查到第 8 步要列出来的没做的检查

    def __init__(self, work):
        self.home = HERE / "samples" / self.name
        work.mkdir(parents=True)
        super().__init__(work, "node-next")

    def planning(self):
        skill, self.plan = make_skill(self.work / "skill"), self.work / "出包"
        shutil.copytree(str(REPO / "templates"), str(skill / "templates"))
        tool = f"python3 '{skill}/tool/ordexa.py'"
        self.sh(f"{tool} --root '{self.plan}' init '{self.home / 'sources'}'")
        self.plan_next = f"{tool} --root '{self.plan}' next"

        def write(step):
            def files():
                for name in STEPS[step]:
                    source, target = self.home / "package" / name, self.plan / "package" / name
                    if target.exists():
                        shutil.rmtree(str(target)) if target.is_dir() else target.unlink()
                    if source.exists():
                        put(source, target)
            return files
        for step in range(1, 8):
            self.step(f"check {step}", [write(step)])
        self.step("review package", [write(8)])
        said = self.sh(f"{tool} --root '{self.plan}' check 8").split("要一条不少：\n")
        missing = [x for x in self.LEFT if f"- {x}" not in said[-1].splitlines()]
        assert len(said) == 2 and not missing, f"查到第 8 步没列出：{missing}\n{said[-1]}"
        self.step("review package", [self.verdict()])
        self.style_seen()
        self.step("pack")
        archive, = self.plan.glob("*.zip")
        self.root = self.work / "施工"
        with zipfile.ZipFile(archive) as stream:
            stream.extractall(str(self.root))

    def copy(self, name):
        put(self.home / name, self.root)

    def card(self, task, says=""):
        """先失败的测试和空壳，再写代码。"""
        folder = task.lower().replace("-", "")
        self.step(f"red {task}", [f"{folder}-tests", *(p.name for p in self.home.glob(f"{folder}-stub"))])
        self.step(f"green {task}", [f"{folder}-code"])
        self.step(f"refactor {task}", extra="--none '刚写完，没有重复'", says=says)
        self.step(f"done {task}")

    def build(self):
        self.step("git init")
        self.step("exam", ["t01-skeleton"], says="读得对")
        self.card("T-01")
        self.step("close U-01")
        self.step("close S-0")
        self.card("T-02")
        self.step("close U-02")

    def audit(self, *reviewers):
        """样板块评审，全量，演练，终审：没有页面也有产品审。"""
        self.step("review U-02")
        got = {p.name[2:] for p in (self.root / "construction/reviews/U-02").iterdir()}
        assert got == set(reviewers), got
        self.first_review()
        self.verdict()()
        said = self.sh("python3 package/tool/ordexa.py review U-02")
        assert "评审过了" in said, said
        self.verified = self.step("verify")
        self.rehearsed = self.step("rehearse", says="部署演练过了")
        self.step("audit")
        assert "product" in "".join(p.name for p in (self.root / "construction/audit").iterdir())
        self.step("audit", [self.verdict()])
        text, _ = self.next()
        assert "全部完成" in text, text
        assert not self.sh("git status --porcelain"), "收尾之后工作区应该是干净的"
        return text

    def first_review(self):
        pass

    def request(self, role):
        folder = self.root / f"construction/reviews/U-02/1-{role}"
        sheet = folder / "CHECKLIST.md"
        return (folder / "REQUEST.md").read_text(encoding="utf-8") + (sheet.read_text(encoding="utf-8") if sheet.is_file() else "")

    def steps_run(self):
        folder = max((self.root / "construction/rehearse").iterdir(), key=lambda p: int(p.name))
        return [p.name.split(".")[0].split("-", 1)[1] for p in sorted(folder.glob("*output.txt"))]


class Cli(Sample):
    """命令行：Python 标准库，不联网。没有页面、没有接口、没有起步模板；库存存在用户目录里。"""
    name = "cli"
    LEFT = ("部署步骤 migrate 不适用：没有数据库", "部署步骤 backup 不适用：库存在行政自己的电脑上，我们备份不了")

    def go(self):
        self.planning()
        assert not (self.root / "package/design/api.json").exists() and not (self.root / "package/design/data.sql").exists()
        self.build()
        self.audit("engineering", "product")
        # 上一版只有骨架，还不会存东西：如实说，不算演练失败
        assert "上一版（S-0）没有比数据：mark 没成" in self.rehearsed, self.rehearsed
        assert self.steps_run().count("smoke") == 5, self.steps_run()

    def first_review(self):
        text = self.request("product")
        assert "这里没有页面" in text and "命令行：supplies --help" in text and "登录" not in text, text


class Weapp(Sample):
    """后台加小程序：两个面、两组宽度、两个目录。浏览器是假的：axe 的结果、页面规则、截图、考工具的四个小测试，都是 fake_playwright.py 编出来的，只证明工具这一侧接得住。"""
    name = "weapp"
    LEFT = ("部署步骤 migrate 不适用：没有数据库", "没跑：顾客小程序：微信开发者工具和真机里走一遍主旅程")

    def go(self):
        self.planning()
        shutil.copyfile(str(REPO / "tests/fake_playwright.py"), str(self.root / "fake_playwright.py"))
        for place in ("", "weapp"):
            put(self.root / "package/starter/tests", self.root / place / "tests")
        self.build()
        text = self.audit("engineering", "product")
        waits = "没跑：顾客小程序：微信开发者工具和真机里走一遍主旅程（等 N-01 小程序 AppID）"
        for said in (self.verified, self.rehearsed, text, self.sh("python3 package/tool/ordexa.py status")):
            assert waits in said, said
        shots = {p.parent.name + "/" + p.stem.rsplit("-", 1)[1] for p in (self.root / "construction/shots").rglob("*.jpg")}
        assert shots == {"P-01/390", "P-01/1280", "P-02/320", "P-02/375", "P-02/430"}, shots

    def first_review(self):
        text = self.request("product")
        assert "P-01 是 390、1280 两种宽度；P-02 是 320、375、430 三种宽度" in text, text


class Works(Sample):
    """作品展示：没有库、没有接口、不用登录，有一个真的返回 404 的页，内容滚到才浮现。用真的浏览器。"""
    name = "works"
    LEFT = tuple(f"部署步骤 {name} 不适用：不存东西，内容都在 git 里" for name in ("migrate", "mark", "read", "restart", "backup", "wipe", "restore"))

    def go(self):
        self.planning()
        for name in ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml"):
            if (STARTER / name).is_file():
                shutil.copyfile(str(STARTER / name), str(self.root / name))
        put(self.root / "package/starter/tests", self.root / "tests")
        self.build()
        self.audit("engineering", "product")
        assert "没有演练 backup：不存东西，内容都在 git 里" in self.rehearsed, self.rehearsed
        assert "axe 扫了 3 页 3 个状态，违规 0" in self.verified, self.verified

    def first_review(self):
        text = self.request("product")
        assert "当一回“访客”，照“打开网址”进来，自己找路" in text and "登录一遍" not in text, text


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--work", required=True, type=Path)
    options.add_argument("--only", choices=["cli", "weapp", "works"])
    args = options.parse_args()
    late = []
    for kind in (Cli, Weapp, Works):
        if args.only in (None, kind.name):
            print(f"\n==== {kind.name}：{kind.__doc__}")
            sample = kind(args.work.absolute() / kind.name)
            sample.go()
            took = time.monotonic() - sample.begin
            print(f"{kind.name} 走完了，用时 {took:.0f} 秒")
            late += [f"{kind.name} {took:.0f} 秒"] if took > LIMIT else []
    if late:
        raise SystemExit(f"超过了 {LIMIT} 秒：{'、'.join(late)}")


if __name__ == "__main__":
    main()
