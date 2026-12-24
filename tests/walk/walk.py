#!/usr/bin/env python3
"""真走一遍：办公用品申领，从 init 到全部完成。每一步都照 next 打印的命令做。

用法：python3 tests/walk/walk.py --work <空目录> [--starter node-next] [--until verify]
"""
import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
TOY = HERE / "toy"
sys.path.insert(0, str(HERE.parent))
from support import make_skill  # noqa: E402

PLAN_FILES = {
    1: ["decisions.json"], 2: ["explore"], 3: ["spec.md", "DECISIONS.md", "requirements.json"], 4: ["model.md"],
    5: ["design/pages", "design/system.md", "design/tokens.css", "demo"],
    6: ["design/architecture.md", "design/external.md", "design/data.sql", "design/api.json"],
    7: ["acceptance.json", "tasks", "plan.json"], 8: ["START.md"]}


def put(source, target):
    if source.is_dir():
        shutil.copytree(str(source), str(target), dirs_exist_ok=True)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(str(source), str(target))


class Walk:
    def __init__(self, work, starter):
        self.work, self.starter, self.root, self.lines = work, REPO / "starters" / starter, None, []
        self.own = TOY / f"product-{starter}"  # 这个起步模板有自己写法的文件
        self.begin = time.monotonic()

    def sh(self, command, ok=0):
        started = time.monotonic()
        done = subprocess.run(command, shell=True, cwd=str(self.root or self.work), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        short = re.sub(r"python3 \S*ordexa\.py( --root ('[^']*'|\S+))?", "ordexa", command)
        line = f"{time.monotonic() - self.begin:6.1f}s  +{time.monotonic() - started:5.1f}s  {short[:90]}  → {done.returncode}"
        print(line, flush=True)
        if done.returncode != ok:
            print(done.stdout)
            raise SystemExit(f"应该返回 {ok}：{command}")
        return done.stdout

    def next(self, tool=None):
        text = self.sh(tool or "python3 package/tool/ordexa.py next")
        return text, re.search(r"^做完运行：(.*)$", text, re.M).group(1)

    def step(self, expected, prepare=(), extra="", ok=0, says=""):
        """next 要指到 expected；放好准备的文件；照着运行。"""
        text, command = self.next(self.plan_next if self.root is None else None)
        if expected not in command:
            raise SystemExit(f"next 应该指到 {expected}，实际：\n{text}")
        for item in prepare:
            item() if callable(item) else self.copy(item)
        out = self.sh(command + (" " + extra if extra else ""), ok)
        if says not in out:
            raise SystemExit(f"输出里应该有“{says}”：\n{out}")
        return out

    def copy(self, name):
        """先放共用的，再盖上这个起步模板自己的。接口写在 Fastify 里的，就不要 Next.js 的接口文件。"""
        base = TOY / "product" / name
        for path in (p for p in base.rglob("*") if p.is_file()):
            place = path.relative_to(base)
            if not (self.own.is_dir() and place.parts[:2] == ("app", "api")):
                put(path, self.root / place)
        if (self.own / name).is_dir():
            put(self.own / name, self.root)

    def verdict(self, *changes):
        """替评审写出结果。changes：{角色: 发现}。"""
        decided = dict(changes)

        def write():
            base = (self.root or self.plan) / "construction"
            for path in sorted(base.rglob("REQUEST.md")):
                target = path.with_name("RESULT.json")
                if target.exists():
                    continue
                text = path.read_text(encoding="utf-8")
                assert str(target) in text, "请求里要写明结果写到哪"
                example = json.loads(re.search(r"```json\n(.*?)```", text, re.S).group(1))
                clone = Path(re.search(r"干净克隆在 `(.*?)`", text).group(1))
                assert (clone / "package").is_dir(), "干净克隆要真的在"
                finding = decided.get(example["role"])
                example.update(verdict="changes" if finding else "pass", findings=[finding] if finding else [], checked=[
                    {"what": f"第 {i} 项", "command": "预先准备的评审结果", "result": "符合"} for i in (1, 2, 3)])
                target.write_text(json.dumps(example, ensure_ascii=False), encoding="utf-8")
        return write

    # ---- 出包 ----
    def planning(self):
        skill = make_skill(self.work / "skill")
        self.plan = self.work / "出包 工作目录"
        tool = f"python3 '{skill}/tool/ordexa.py'"
        self.sh(f"{tool} --root '{self.plan}' init '{TOY / 'sources'}'")
        self.plan_next = f"{tool} --root '{self.plan}' next"

        def plan(step):
            def write():
                for name in PLAN_FILES[step]:
                    put(TOY / "package" / name, self.plan / "package" / name)
                if step == 6:
                    for name in ("commands.json", "deploy.json"):
                        put(self.starter / name, self.plan / "package" / name)
            return write

        for step in range(1, 5):
            self.step(f"check {step}", [plan(step)])
        self.step("review model")
        self.step("review model", [self.verdict()])
        for step in range(5, 8):
            self.step(f"check {step}", [plan(step)])
        self.step("review package", [plan(8)])
        self.step("review package", [self.verdict()])
        self.step("pack")
        archive, = self.plan.glob("*.zip")
        self.root = self.work / "施工 项目"
        with zipfile.ZipFile(archive) as stream:
            stream.extractall(str(self.root))

    # ---- 施工 ----
    def skeleton(self):
        """和施工方一样，只用包里带来的骨架。"""
        put(self.root / "package/starter", self.root)
        self.sh("pnpm install --frozen-lockfile")

    def unit(self, unit):
        self.step(f"review {unit}")
        self.step(f"review {unit}", [self.verdict()])
        self.step(f"close {unit}")

    def start_0(self):
        self.step("git init")
        self.step("exam", [self.skeleton])
        self.step("red T-01", ["t01-tests", "t01-stub"])
        self.step("green T-01", ["t01-code"])
        self.step("refactor T-01", ["t01-refactor"])
        self.step("done T-01")
        self.unit("U-01")
        self.step("close S-0")

    def break_it(self):
        """弄坏“数量不对返回 400”，做成补丁，再还原。"""
        for path in [p for p in self.root.rglob("*.ts") if "node_modules" not in p.parts and ".next" not in p.parts and "tests" not in p.parts]:
            text = path.read_text(encoding="utf-8")
            if "'bad_request'" in text:
                path.write_text(re.sub(r"\b400\b", "422", text), encoding="utf-8")
        (self.work / "break.patch").write_text(self.sh("git diff"), encoding="utf-8")
        self.sh("git checkout -q -- . ':!construction'")

    def start_1(self):
        self.step("red T-02", ["t02-tests1", "t02-stub"], "B-005 B-006 B-007")
        self.step("green T-02", ["t02-code1"])
        early = "t02-tests2/tests/api/bad-request.test.ts"
        put(next(p for p in (self.own / early, TOY / "product" / early) if p.is_file()), self.root / "tests/api/bad-request.test.ts")
        self.step("red T-02", extra="B-009", ok=1, says="proof B-009")
        self.break_it()
        self.sh(f"python3 package/tool/ordexa.py proof B-009 --break '{self.work / 'break.patch'}'")
        self.step("red T-02", ["t02-tests2"])
        self.step("green T-02", ["t02-code2"])
        self.step("refactor T-02", extra="--none '刚写完，没有重复'")
        self.step("done T-02")
        assert "createRequest" in self.sh("python3 package/tool/ordexa.py show U-02")
        self.step("review U-02")
        finding = {"id": "F1", "level": "must", "where": "migrations/001-items.sql:4", "what": "数据库没有拦住负数库存", "repro": "update item set stock = -1", "expected": "被约束拒绝"}
        self.step("review U-02", [self.verdict(("engineering", finding))], ok=1, says="数据库没有拦住负数库存")
        _, command = self.next()
        assert "reopen T-…" in command, command
        self.sh("python3 package/tool/ordexa.py reopen T-02 'F1 数据库没有拦住负数库存' --tidy")
        self.step("refactor T-02", ["t02-fix"])
        self.step("done T-02")
        self.unit("U-02")
        self.step("close S-1")
        self.open_site()
        self.step("verify")

    def open_site(self):
        """照评审请求里写的环境变量和命令打开网站，看一眼，按 Ctrl-C。"""
        request = max((self.root / "construction/reviews/U-02").glob("*-engineering/REQUEST.md")).read_text(encoding="utf-8")
        env = {**os.environ, **dict(re.findall(r"^export (\w+)=(.*)$", request, re.M))}
        command = re.search(r"^(.*?)    # 打开系统自己用", request, re.M).group(1)
        list_databases = """import pg from 'pg'; import { execSync } from 'node:child_process'
            const url = process.env.DATABASE_URL ?? 'postgres://app:app@' + execSync('docker compose -f compose.dev.yml port db 5432', { encoding: 'utf8' }).trim() + '/postgres'
            const client = new pg.Client({ connectionString: url }); await client.connect()
            console.log((await client.query('select datname from pg_database')).rows.map((row) => row.datname).join(' ')); await client.end()"""

        def databases():
            out = subprocess.run(["node", "--input-type=module", "-e", list_databases], cwd=str(self.root), env=env, stdout=subprocess.PIPE, text=True, check=True).stdout
            return [name for name in out.split() if name.startswith(env["ORDEXA_RUN"])]
        started, log = time.monotonic(), self.work / "open.txt"
        with open(log, "w", encoding="utf-8") as stream:
            process = subprocess.Popen(command, shell=True, cwd=str(self.root), env=env, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            while "系统开着" not in log.read_text(encoding="utf-8"):
                assert process.poll() is None and time.monotonic() - started < 120, log.read_text(encoding="utf-8")
                time.sleep(0.2)
            address = re.search(r"系统开着：(\S+)", log.read_text(encoding="utf-8")).group(1)
            assert address.endswith(":" + env["E2E_PORT"]), address
            for page in ("/", "/api/health"):
                with urllib.request.urlopen(address + page) as answer:
                    assert answer.status == 200
            assert len(databases()) == 1, databases()
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGINT)  # 终端里的 Ctrl-C 会发给整组进程
            code = process.wait(30)
        assert code == 0, log.read_text(encoding="utf-8")
        with socket.socket() as probe:
            assert probe.connect_ex(("127.0.0.1", int(env["E2E_PORT"]))), "网站还留在端口上"
        assert databases() == [], databases()
        print(f"{time.monotonic() - self.begin:6.1f}s  +{time.monotonic() - started:5.1f}s  open：打开、访问、停掉，端口和数据库都收走了", flush=True)

    def add_card(self):
        """终审的发现写成新卡：T-03，放进新的 S-2。"""
        package = self.root / "package"

        def edit(name, change):
            data = json.loads((package / name).read_text(encoding="utf-8"))
            change(data)
            (package / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        edit("requirements.json", lambda d: d.append({"id": "R-007", "text": "记下是谁申领的", "source": [], "origin": "added", "scope": "in"}))
        edit("acceptance.json", lambda d: d.append({
            "id": "B-013", "title": "申领时写了姓名，列表里能读到是谁要的", "requirements": ["R-007"], "layer": "api", "covers": ["createRequest:201"],
            "given": "库存 5", "when": "李雷申领 1 支", "then": "列表里这条的 requester 是 李雷"}))
        edit("plan.json", lambda d: d["starts"].append({"id": "S-2", "title": "记下申领人", "goal": "查得到是谁要的", "units": [
            {"id": "U-03", "title": "申领人", "journeys": [], "tasks": ["T-03"]}]}))
        (package / "tasks/T-03.md").write_text(
            "---\nid: T-03\ntitle: 记下是谁申领的\ndepends: T-02\nrequirements: R-007\npages:\noperations: createRequest\ntables: request\nbehaviors: B-013\nrisk: normal\n---\n结果：列表里读得到申领人。\n",
            encoding="utf-8")

    def finish(self):
        self.step("rehearse", says="没有写数据的接口")
        self.step("audit")
        finding = {"id": "F1", "level": "must", "where": "package/spec.md:3", "what": "没有记下是谁申领的", "repro": "看列表接口", "expected": "能读到申领人"}
        self.step("audit", [self.verdict(("final-auditor", finding))], ok=1, says="没有记下是谁申领的")
        self.step("change begin")
        self.step("change end", [self.add_card], says="T-03")
        self.step("red T-03", ["t03-tests"])
        self.step("green T-03", ["t03-code"])
        self.step("refactor T-03", extra="--none '只多了一列'")
        self.step("done T-03")
        self.unit("U-03")
        for command in ("close S-2", "verify", "rehearse", "audit"):
            self.step(command)
        self.step("audit", [self.verdict()])
        text, _ = self.next()
        assert "全部完成" in text, text
        assert not self.sh("git status --porcelain"), "收尾之后工作区应该是干净的"


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--work", required=True, type=Path)
    options.add_argument("--starter", default="node-next")
    options.add_argument("--until", choices=["verify"])
    args = options.parse_args()
    args.work.mkdir(parents=True)
    walk = Walk(args.work.absolute(), args.starter)
    try:
        for part in (walk.planning, walk.start_0, walk.start_1, *(() if args.until else (walk.finish,))):
            part()
        print(walk.sh("git log --oneline | cat"))
        print(f"走完了，用时 {time.monotonic() - walk.begin:.0f} 秒")
    finally:
        if walk.root and "DATABASE_URL" not in os.environ:
            name = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, 'package/tool'); from base import Project; from runner import project_name; print(project_name(Project('.')))"],
                                  cwd=str(walk.root), stdout=subprocess.PIPE, text=True).stdout.strip()
            subprocess.run(["docker", "compose", "-p", name, "down", "-v"], stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
