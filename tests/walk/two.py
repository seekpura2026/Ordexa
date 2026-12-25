#!/usr/bin/env python3
"""几路同时写，真走一遍：样板块之后两路一起做，合进来，到全部完成。真的 Vitest、Playwright、PostgreSQL、Docker。

用法：python3 tests/walk/two.py --work <空目录>
包和 walk.py 是同一个，这里多加一页“领用人”。它只要“记下申领人”写进库的数据，所以两块同时做；
它自己的接头测试先等着，“记下申领人”合进来时才跑得过。
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import walk
from walk import HERE, TOY, Walk, put

TASK = """---
id: T-04
title: 每人领了几支
depends: T-02
requirements: R-008
pages: P-03
operations: listTakers
tables:
behaviors: B-020, B-021, B-022
files: app/api/takers/**, app/takers/**, tests/api/takers.test.ts, tests/e2e/takers.spec.ts
risk: none
---
结果：领用人页看得到每人领了几支。
"""
PAGE = """---
id: P-03
route: /takers
title: 领用人
roles: 员工
requirements: R-008
operations:
states: 默认
---
一行一个人：姓名和支数；没写姓名的合在一起，排最后。
"""


def more(target):
    """照原来的包另摆一份，加上这一页；申领人那一列一开始就建好。"""
    shutil.copytree(str(TOY), str(target))
    package = target / "package"

    def edit(name, change):
        value = json.loads((package / name).read_text(encoding="utf-8"))
        change(value)
        (package / name).write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    behavior = {"requirements": ["R-008"], "layer": "api"}

    def acceptance(rows):
        rows[:] = [b for b in rows if b["id"] != "B-014"] + [
            {**behavior, "id": "B-020", "title": "每人领了几支加在一起", "covers": ["listTakers:200"], "given": "李雷领过两次", "when": "GET /api/takers", "then": "李雷 3 支"},
            {**behavior, "id": "B-021", "title": "韩梅梅申领 2 支以后，领用人里有她", "given": "库存 5", "when": "韩梅梅在申领接口申领 2 支", "then": "领用人里有 韩梅梅 2 支"},
            {**behavior, "id": "B-022", "title": "领用人页看得到每人领了几支", "layer": "e2e", "page": "P-03", "states": ["默认"], "given": "有申领记录", "when": "打开 /takers", "then": "一行一个人，写着几支"}]

    def plan(value):
        value["lines"] = 2
        value["starts"][2]["units"].append({"id": "U-04", "title": "领用人", "journeys": [], "tasks": ["T-04"]})
        value["handoffs"].append({"id": "H-02", "kind": "data", "from": "T-03", "to": "T-04", "what": "写进 request 表的 requester", "behaviors": ["B-021"]})
    edit("acceptance.json", acceptance)
    edit("plan.json", plan)
    edit("requirements.json", lambda rows: rows.append({"id": "R-008", "text": "看得到每人领了几支", "source": ["PRD.md:12"], "origin": "added", "scope": "in"}))
    edit("design/api.json", lambda api: api["paths"].update({"/api/takers": {"get": {
        "operationId": "listTakers", "x-requirements": ["R-008"], "x-tables": {"read": ["request"], "write": []}, "x-caller": "external", "responses": {"200": {"description": "每人几支"}}}}}))
    (package / "tasks/T-04.md").write_text(TASK, encoding="utf-8")
    (package / "design/pages/P-03.md").write_text(PAGE, encoding="utf-8")
    three = package / "tasks/T-03.md"
    text = three.read_text(encoding="utf-8").replace("B-013, B-014", "B-013")
    three.write_text(re.sub(r"^files:.*$", "files: app/api/requests/**, tests/api/requester.test.ts", text, flags=re.M), encoding="utf-8")
    put(HERE / "two", target / "product")
    shutil.move(str(target / "product/t03-code/migrations"), str(target / "product/t02-code1/migrations"))


class Line(Walk):
    """一路：自己那份代码，自己一个会话，一样照 next 走。"""

    def __init__(self, main, unit):
        self.__dict__.update(main.__dict__)
        self.unit, self.root = unit, main.root.resolve().parent / f"{main.root.name}-lines" / unit

    def sh(self, command, ok=0):
        return super().sh(f"{command}  # {self.unit}", ok)

    def three(self):
        self.step("red T-03", ["t03-tests"])
        self.step("green T-03", ["t03-code"])
        self.step("refactor T-03", extra="--none '只多了一列'")
        self.step("done T-03")

    def four(self):
        self.step("red T-04", ["t04-tests", "t04-stub"], "B-020 B-021", says="B-021 等 U-03")
        self.step("green T-04", ["t04-code"])
        self.step("red T-04", ["t04-page-tests"])
        self.step("green T-04", ["t04-page"])
        self.step("refactor T-04", extra="--none '刚写完'")
        self.step("done T-04", says="1 条浏览器的结果引用")


class Two(Walk):
    def sample(self):
        """样板块评过、演练过，才开两路；演练不等评审。"""
        self.step("review U-02")
        self.step("rehearse", says="第一次部署演练")
        text, _ = self.next()
        assert "样板块 U-02 在等评审" in text, text
        said = self.sh("python3 package/tool/ordexa.py line U-03", ok=1)
        assert "样板块 U-02 在等评审" in said, said
        self.verdict()()
        self.step("review U-02")

    def lines(self):
        self.step("line U-04 U-03")  # 活多的排前面
        three, four = Line(self, "U-03"), Line(self, "U-04")
        started = time.monotonic()
        with ThreadPoolExecutor(3) as pool:  # 两路在写，主线同时收口 S-1
            for one in [pool.submit(three.three), pool.submit(four.four), pool.submit(self.step, "close S-1")]:
                one.result()
        print(f"两路同时做完，用时 {time.monotonic() - started:.0f} 秒", flush=True)
        self.separate(three, four)
        text, _ = self.next()
        assert "merge U-03" in text and "U-04 关了 1/1 张卡，可以合了" in text, text
        assert "接头测试 B-021 等 U-03" in self.sh("python3 package/tool/ordexa.py merge U-04")  # 故意让要数据的先合
        assert "卡关了 3/4 张，需求做到 6/8 条，开着 1 路，合进 3/4 块。在等：U-03 写完；" in (self.root / "construction/PROGRESS.md").read_text(encoding="utf-8")
        assert "已经合进主线了" in four.sh("python3 package/tool/ordexa.py next")
        self.step("merge U-03")
        merged = [json.loads(x) for x in (self.root / "construction/log.jsonl").read_text(encoding="utf-8").splitlines()][-1]
        assert merged["event"] == "merge" and merged["behaviors"]["B-021"] == "passed", merged

    def separate(self, *lines):
        """两路用的端口、库的名字没有一个相同，进程数按两路平分过。"""
        used = []
        for line in lines:
            rows = [row["env"] for path in (line.root / "construction/runs").glob(f"*-{line.unit}-*/record.json") for row in json.loads(path.read_text(encoding="utf-8"))["commands"]]
            assert rows, line.unit
            used.append({env["ORDEXA_RUN"] for env in rows})
            print(f"{line.unit} 的测试分 {sorted({env['ORDEXA_WORKERS'] for env in rows if 'ORDEXA_WORKERS' in env})} 个进程跑")
        assert not used[0] & used[1], used

    def finish(self):
        self.step("verify", says="S-2 也收口了")
        assert not (self.root.resolve().parent / f"{self.root.name}-lines").exists(), "收口了，两路的代码都收走"
        self.step("rehearse")
        self.step("audit")
        self.step("audit", [self.verdict()])
        text, _ = self.next()
        assert "全部完成" in text, text
        assert not self.sh("git status --porcelain")
        page = (self.root / "construction/PROGRESS.md").read_text(encoding="utf-8")
        assert "卡关了 4/4 张，需求做到 8/8 条，开着 0 路，合进 4/4 块" in page, page[:400]


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--work", required=True, type=Path)
    args = options.parse_args()
    args.work.mkdir(parents=True)
    work = args.work.absolute()
    more(work / "toy")
    walk.TOY = work / "toy"
    two = Two(work, "node-next")
    try:
        for part in (two.planning, two.start_0, two.start_1, two.sample, two.lines, two.finish):
            part()
        print(two.sh("git log --oneline --graph | cat"))
        print(f"走完了，用时 {time.monotonic() - two.begin:.0f} 秒")
    finally:
        if two.root:
            name = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, 'package/tool'); from base import Project; from runner import project_name; print(project_name(Project('.')))"],
                                  cwd=str(two.root), stdout=subprocess.PIPE, text=True).stdout.strip()
            subprocess.run(["docker", "compose", "-p", name, "down", "-v"], stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
