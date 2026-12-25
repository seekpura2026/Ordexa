#!/usr/bin/env python3
"""几路同时写，真走一遍：样板块之后两路一起做，合进来，到全部完成。真的 Vitest、Playwright、PostgreSQL、Docker。

用法：python3 tests/walk/two.py --work <空目录>
包和 walk.py 是同一个，这里多加一页“领用人”，申领记录里也写上是谁领的，两路就都有页面。“领用人”只要“记下申领人”写进库的数据，所以两块同时做；
它的接头测试先等着，“记下申领人”合进来时才跑得过。
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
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
            {**behavior, "id": "B-022", "title": "领用人页看得到每人领了几支", "layer": "e2e", "page": "P-03", "states": ["默认"], "given": "有申领记录", "when": "打开 /takers", "then": "一行一个人，写着几支"},
            {**behavior, "id": "B-023", "requirements": ["R-007"], "title": "申领记录里看得到是谁领的", "layer": "e2e", "page": "P-02", "states": ["默认"], "given": "韩梅梅领过 1 支", "when": "打开 /requests", "then": "那一行写着韩梅梅"}]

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
    look = package / "design/look"  # 样品：这一页的定稿图也是空白的，照 toy 里 P-02 的抄，只为走通工具
    for picture in sorted(look.glob("P-02-*.png")):
        shutil.copyfile(str(picture), str(look / picture.name.replace("P-02", "P-03")))
    index = look / "index.html"
    index.write_text(index.read_text(encoding="utf-8").replace("</body>", '<h1 id="P-03">领用人</h1></body>'), encoding="utf-8")
    three = package / "tasks/T-03.md"
    text = three.read_text(encoding="utf-8").replace("B-013, B-014", "B-013, B-023").replace("pages:", "pages: P-02")
    three.write_text(re.sub(r"^files:.*$", "files: app/api/requests/**, app/requests/**, tests/api/requester.test.ts, tests/e2e/requester.spec.ts", text, flags=re.M), encoding="utf-8")
    two = package / "design/pages/P-02.md"
    two.write_text(two.read_text(encoding="utf-8").replace("R-002, R-004, R-005", "R-002, R-004, R-005, R-007"), encoding="utf-8")
    put(HERE / "two", target / "product")
    shutil.move(str(target / "product/t03-code/migrations"), str(target / "product/t02-code1/migrations"))


class Line(Walk):
    """一路：自己那份代码，自己一个会话，一样照 next 走。"""

    def __init__(self, main, unit, together):
        self.__dict__.update(main.__dict__)
        self.together = together
        self.unit, self.root = unit, main.root.resolve().parent / f"{main.root.name}-lines" / unit

    def sh(self, command, ok=0):
        return super().sh(f"{command}  # {self.unit}", ok)

    def pages(self, task, *steps):
        """页面这一组：等另一路也做到这里，再一起开浏览器。"""
        for kind, files in zip(("red", "green"), steps):
            self.together.wait(180)
            self.step(f"{kind} {task}", [files])

    def three(self):
        self.step("red T-03", ["t03-tests"], "B-013")
        self.step("green T-03", ["t03-code"])
        self.pages("T-03", "t03-page-tests", "t03-page")
        self.step("refactor T-03", extra="--none '只多了一列'")
        self.step("done T-03", says="1 条浏览器的结果引用")

    def four(self):
        self.step("red T-04", ["t04-tests", "t04-stub"], "B-020 B-021", says="B-021 等 U-03")
        self.step("green T-04", ["t04-code"])
        self.pages("T-04", "t04-page-tests", "t04-page")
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
        together = threading.Barrier(2)
        three, four = Line(self, "U-03", together), Line(self, "U-04", together)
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
        """两路的浏览器真的同时开着过；端口、库名没有一个相同；进程数按两路平分过。"""
        ports, names, opened = [], [], []
        for line in lines:
            rows = [row for path in sorted((line.root / "construction/runs").glob(f"*-{line.unit}-*/record.json")) for row in json.loads(path.read_text(encoding="utf-8"))["commands"]]
            assert rows, line.unit
            ports.append({port for row in rows for port in row["env"].get("E2E_PORTS", "").split(",") if port})
            names.append({row["env"]["ORDEXA_RUN"] for row in rows})
            opened.append([(datetime.fromisoformat(row["started"].rstrip("Z")).timestamp(), row) for row in rows if row["name"] == "e2e"])
            print(f"{line.unit}：测试用过 {len(names[-1])} 个库名、{len(ports[-1])} 个端口，分 {sorted({row['env']['ORDEXA_WORKERS'] for row in rows if 'ORDEXA_WORKERS' in row['env']})} 个进程跑")
        assert not names[0] & names[1], names
        both = [(min(a + x["seconds"], b + y["seconds"]) - max(a, b), x["env"]["E2E_PORTS"], y["env"]["E2E_PORTS"]) for a, x in opened[0] for b, y in opened[1]]
        both = [row for row in both if row[0] > 1]  # started 只记到秒
        assert both, "两路的浏览器没有同时开着过"
        for seconds, one, other in both:
            assert not set(one.split(",")) & set(other.split(",")), (one, other)
            print(f"两路的浏览器测试同时跑了约 {seconds:.0f} 秒：端口 {one} 和 {other}")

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
