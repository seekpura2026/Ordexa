"""各种测试共用：拼出一份完整的 skill。"""
import atexit
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def make_skill(target):
    """tool/ 用真的；说明和话术还没写好时放占位文件，工具的测试不看它们的内容。不带模板。"""
    target = Path(target)
    shutil.copytree(str(REPO / "tool"), str(target / "tool"), ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(str(REPO / "starters"), str(target / "starters"), ignore=shutil.ignore_patterns("node_modules", ".next"))
    for folder, names in {"guides/build": ["0-setup", "1-task", "2-review", "3-stage", "4-release", "5-audit", "6-change"],
                          "roles": ["reviewer-product", "reviewer-engineering", "final-auditor", "package-auditor", "reviewer-look"]}.items():
        if (REPO / folder).is_dir():
            shutil.copytree(str(REPO / folder), str(target / folder))
        (target / folder).mkdir(parents=True, exist_ok=True)
        for name in names:
            if not (target / folder / f"{name}.md").exists():
                (target / folder / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")
    return target


# ---- 一个很小的施工项目，用几行 Python 冒充测试工具，好让顺序和拦人的测试跑得快 ----

RUNNER = r'''
import json, os, sys, time
from xml.sax.saxutils import quoteattr
sys.path.insert(0, "src")
sys.dont_write_bytecode = True
out, bad = [], 0
for name in sys.argv[1:]:
    for line in open(name, encoding="utf-8"):
        if "|" not in line: continue
        title, code = (x.strip() for x in line.split("|", 1))
        inner = ""
        if code.startswith("skip"): inner = "<skipped/>"
        elif code.startswith("flaky"): inner = "<flakyFailure/>"
        else:
            try:
                import app
                if not eval(code, {"app": app, "time": time, "os": os}): inner, bad = '<failure type="AssertionError" message="不相等"/>', 1
            except Exception as error: inner, bad = "<error type=%s message=%s/>" % (quoteattr(type(error).__name__), quoteattr(str(error))), 1
        out.append("<testcase name=%s>%s</testcase>" % (quoteattr(title), inner))
if os.path.exists("exit-3"): bad = 3
if not os.path.exists("no-report"): open("report.xml", "w", encoding="utf-8").write("<testsuite>" + "".join(out) + "</testsuite>")
sys.exit(bad)
'''


def write(root, files):
    for name, content in files.items():
        path = Path(root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")


GUARD = "\n## 要防什么\n- 同一张单批两次：第二次拒绝，库存只扣一次\n- 员工批自己的单：403，单子不动\n- 批一张不存在的单：404，不出 500\n"


def card(ident, behaviors, depends="", requirements="R-001", operations="", tables="", pages="", risk="none", files=""):
    files = files or ("**" if ident in ("T-01", "T-0001") else "src/**, tests/**")
    return (f"---\nid: {ident}\ntitle: 卡 {ident}\ndepends: {depends}\nrequirements: {requirements}\npages: {pages}\noperations: {operations}\n"
            f"tables: {tables}\nbehaviors: {behaviors}\nfiles: {files}\nrisk: {risk}\n---\n结果。\n" + ("" if risk in ("none", "speed") else GUARD))


def behavior(ident, **more):
    return {"id": ident, "title": f"行为 {ident}", "requirements": ["R-001"], "layer": "unit", "given": "无", "when": "算", "then": "对", **more}


def package_files():
    """一份能过全部查漏的最小包：没有页面、接口和数据库。"""
    return {
        "START.md": "开始", "DECISIONS.md": "没有要定的", "decisions.json": [], "spec.md": "规格", "model.md": "模型\n### J-01 走一遍\n",
        "explore/product.md": "从用户推", "explore/technical.md": "从系统推", "explore/compare.json": [],
        "requirements.json": [{"id": "R-001", "text": "会算库存", "source": ["PRD.md:1"], "origin": "written", "scope": "in"}],
        "design/architecture.md": "一个程序", "design/external.md": "没有", "design/api.json": {"openapi": "3.1.0", "paths": {}},
        "acceptance.json": [behavior("B-001"), behavior("B-002"), behavior("B-003", journey="J-01")],
        "tasks/T-01.md": card("T-01", "B-001"), "tasks/T-02.md": card("T-02", "B-002, B-003", "T-01"),
        "plan.json": {"starts": [{"id": "S-0", "title": "环境", "goal": "g", "units": [{"id": "U-01", "title": "骨架", "journeys": [], "tasks": ["T-01"]}]},
                                 {"id": "S-1", "title": "库存", "goal": "g", "units": [{"id": "U-02", "title": "库存", "journeys": ["J-01"], "tasks": ["T-02"]}]}]},
        "commands.json": {"install": "true", "check": "true", "build": "true", "start": "true", "code": ["src/**"], "test": {
            "unit": {"run": f"{sys.executable} runner.py", "kind": "junit", "report": "report.xml", "files": ["tests/**/*.check"]}}},
        "deploy.json": deploy_plan(),
    }


def face(ident="web", walk="e2e", used="看", **more):
    """一个写全了六件事的面。"""
    return {"id": ident, "title": f"面 {ident}", "used": used, "who": "员工", "enter": "打开首页", "first": "unit", "walk": walk, "a11y": "axe" if used == "看" else "没人看",
            "look": "几种宽度的截图", "keeps": "全在库里", "ship": "十四步", **more}


def nodded(files, **more):
    """给人看、又没有原型的面要有的那条决定：负责人对样板页点过头了。"""
    where = next((n for n in ("decisions/00.json", "decisions.json") if n in files), "decisions.json")
    row = {"id": "D-99", "topic": "样板页：用哪一版", "status": "proposed", "choice": "第一版", "source": [], "reason": "一屏看得全", "alternative": "第二版", "ask": True, "answer": "就用第一版", **more}
    files[where] = [d for d in files.get(where) or [] if d["id"] != "D-99"] + [row]
    return looked(files)


def looked(files):
    """样品：给人看的面要有的样板页、定稿图和“招牌”。只为过查漏，图是假的。"""
    faces = [r for r in files.get("surfaces.json") or [] if r["used"] == "看"]
    for row in faces:
        mine = [n.rsplit("/", 1)[1][:-3] for n in files if n.startswith("design/pages/") and (not faces[1:] or f"surface: {row['id']}\n" in files[n])]
        for page in sorted(mine)[:3]:
            files.update({f"design/look/{page}-{str(size).split('x')[0]}.png": "样品" for size in row.get("sizes") or (390, 768, 1280) if "@" not in str(size)})
    if faces:
        files["design/look/index.html"] = "<!-- 样品 --><h1>样板页</h1>"
        if "招牌" not in files.get("design/system.md", ""):
            files["design/system.md"] = files.get("design/system.md", "白底") + "\n\n## 2. 招牌\n样品：货架，P-01 用\n"
    return files


def faced(files, *rows):
    """出包时要写的那两样：有哪几个面（没给就是一个命令行），单元测试那一层自己的小测试在哪。"""
    commands = copy.deepcopy(files.get("commands.json"))
    if isinstance(commands, dict) and "unit" in (commands.get("test") or {}):
        commands["test"]["unit"].setdefault("exam", "tests/four.exam")
    out = {"surfaces.json": list(rows) or [face("cli", "unit", "敲")], **files, **({"commands.json": commands} if commands else {})}
    return nodded(out) if any(r["used"] == "看" for r in rows) else out


def three_starts():
    """多一个 S-2：S-1 就成了中间的 START，要评审；S-2 是最后一个，由终审评。"""
    files = package_files()
    files["plan.json"]["starts"].append({"id": "S-2", "title": "上限", "goal": "g", "units": [{"id": "U-03", "title": "上限", "journeys": [], "tasks": ["T-03", "T-04"]}]})
    files["acceptance.json"] += [behavior("B-004"), behavior("B-005")]
    return {**{k: files[k] for k in ("plan.json", "acceptance.json")}, "tasks/T-03.md": card("T-03", "B-004", "T-02"), "tasks/T-04.md": card("T-04", "B-005", "T-03")}


def lines_package(joint=""):
    """S-0，样板块 U-02，后面三块各占一个文件，能同时做；U-06 等 U-03 的代码。
    joint：T-04 多一条接头测试 B-017，要这张卡写进库的数据。"""
    names = {"T-03": "three", "T-04": "four", "T-05": "five", "T-06": "six"}
    files = package_files()
    files["acceptance.json"] += [behavior(f"B-0{n}") for n in range(13, 17)]
    files["plan.json"]["starts"][1]["units"] += [{"id": f"U-0{n}", "title": f"第 {n} 块", "journeys": [], "tasks": [f"T-0{n}"]} for n in (3, 4, 5)]
    files["plan.json"]["lines"] = 4
    files["plan.json"]["starts"].append({"id": "S-2", "title": "后面的", "goal": "g", "units": [{"id": "U-06", "title": "第 6 块", "journeys": [], "tasks": ["T-06"]}]})
    for n, (task, name) in enumerate(names.items(), 13):
        files[f"tasks/{task}.md"] = card(task, f"B-0{n}", "T-02, T-03" if task == "T-06" else "T-02", files=f"src/{name}.py, tests/{name}.check")
    if joint:
        files["acceptance.json"].append(behavior("B-017"))
        files["tasks/T-04.md"] = files["tasks/T-04.md"].replace("behaviors: B-014", "behaviors: B-014, B-017")
        files["plan.json"]["handoffs"] = [{"id": "H-01", "kind": "data", "from": joint, "to": "T-04", "what": "写进库的 w", "behaviors": ["B-017"]}]
    return files


def deploy_plan():
    """用一个文件夹冒充部署：网站是一个文件，数据是另一个文件。"""
    app = "$HOME/{name}"
    steps = {
        "build": "test -f src/app.py", "up": f"mkdir -p {app} && cp src/app.py {app}/site && touch {app}/data", "migrate": "true",
        "smoke": f"test -f {app}/site", "mark": f"echo pen-3 >> {app}/data", "read": f"cat {app}/data", "restart": "true",
        "backup": f"cp {app}/data {{dir}}/data", "wipe": f"rm {app}/data && touch {app}/data", "restore": f"cp {{dir}}/data {app}/data",
        "upgrade": f"cp src/app.py {app}/site", "rollback": f"echo {{prev}} > {app}/site", "stop": f"rm {app}/site", "down": f"rm -rf {app}"}
    return {"steps": steps, "not_needed": {}}


def scored(root, example, scores=None):
    """给请求里列的每一页打分，默认都是 4 分。scores：{页: 十个数}。截图有真的就指真的。"""
    rows = []
    for row in example.get("pages") or []:
        shot = next(iter(sorted((Path(root) / "construction/shots" / row["page"]).glob("*.jpg"))), None)
        rows.append({"page": row["page"], "scores": (scores or {}).get(row["page"], [4] * 10), "worst": f"{row['page']}/{shot.name if shot else '默认-390.jpg'}", "fix": "标题再大一号"})
    return {"pages": rows} if rows else {}


def git(root, *args):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


class Case(unittest.TestCase):
    """每个测试一个自己的目录，名字里带空格和中文，而且经过一层符号链接。"""

    def setUp(self):
        self.box = Path(tempfile.mkdtemp(prefix="ordexa-test-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.box), True)
        (self.box / "真的 目录").mkdir()
        (self.box / "链接").symlink_to(self.box / "真的 目录")
        self.root = self.box / "链接" / "项 目"
        self.env = {**os.environ, "HOME": str(self.box), "TMPDIR": str(self.box / "临时"), "GIT_CEILING_DIRECTORIES": str(self.box), "PYTHONDONTWRITEBYTECODE": "1"}
        (self.box / "tmp").mkdir()
        (self.box / "临时").symlink_to(self.box / "tmp")  # macOS 的临时目录就隔着一层链接

    def ordexa(self, *args, ok=0, says=(), env=None, tool=None):
        done = subprocess.run([sys.executable, str(tool or self.root / "package/tool/ordexa.py"), *args], cwd=str(self.root if self.root.is_dir() else self.box),
                              env={**self.env, **(env or {})}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertEqual(done.returncode, ok, f"{args}\n{done.stdout}")
        if ok == 1:
            for part in ("不行：", "在哪：", "怎么改："):
                self.assertIn(part, done.stdout)
        for text in [says] if isinstance(says, str) else says:
            self.assertIn(text, done.stdout)
        return done.stdout

    def build(self, files=None, exam=True):
        """直接摆出一个解压好的包，提交，考过测试工具。"""
        shutil.copytree(str(REPO / "tool"), str(self.root / "package/tool"), ignore=shutil.ignore_patterns("__pycache__"))
        content = {**package_files(), **(files or {})}
        write(self.root, {"START.md": content.pop("START.md"), "runner.py": RUNNER, "src/app.py": "stock = 0\n", ".gitignore": "report.xml\nnode_modules\ntest-results\n"})
        write(self.root / "package", content)
        self.stamp()
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "收到的包")
        if exam:
            self.ordexa("exam")

    def stamp(self):
        """照包的内容重写清单，只给搭环境用。"""
        sys.path.insert(0, str(REPO / "tool"))
        import plan
        write(self.root / "package", {"MANIFEST.json": {"files": plan.manifest(self.root / "package")}})

    def answer(self, *findings, only="", scores=None, **change):
        """替评审写结果，写到每个还没有结果的请求旁边。only：只写路径里带这个字样的。scores：{页: 十个数}。"""
        for path in sorted((self.root / "construction").rglob("REQUEST.md")):
            if only in str(path) and not path.with_name("RESULT.json").exists():
                result = json.loads(re.search(r"```json\n(.*?)```", path.read_text(encoding="utf-8"), re.S).group(1))
                result.update(verdict="changes" if any(f["level"] == "must" for f in findings) else "pass", findings=list(findings),
                              checked=[{"what": "x", "command": "y", "result": "z"}] * 3)
                sheet = path.with_name("CHECKLIST.md")  # 一定要试的都说试过了
                asked = re.findall(r"^- (A\d+) ", sheet.read_text(encoding="utf-8"), re.M) if sheet.is_file() else []
                if asked:
                    result["checked"][0] = {**result["checked"][0], "covers": asked}
                result.pop("not_tried", None)
                result.update({**scored(self.root, result, scores), **change})
                path.with_name("RESULT.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")

    def to_done(self, task, tests, code):
        """走到关卡之前：red、green、refactor。"""
        write(self.root, tests)
        self.ordexa("red", task)
        write(self.root, code)
        self.ordexa("green", task)
        self.ordexa("refactor", task, "--none", "很短")

    def card_done(self, task, tests, code, *more):
        self.to_done(task, tests, code)
        return self.ordexa("done", task, *more)

    def passed(self, subject):
        self.ordexa("review", subject)
        self.answer()
        return self.ordexa("review", subject)

    def request(self, folder):
        return (self.root / "construction" / folder / "REQUEST.md").read_text(encoding="utf-8")

    def log_rows(self, event):
        rows = [json.loads(line) for line in (self.root / "construction/log.jsonl").read_text(encoding="utf-8").splitlines()]
        return [r for r in rows if r["event"] == event and r.get("ok")]

    T1 = ({"tests/one.check": "B-001 库存是 5 | app.stock == 5\n"}, {"src/app.py": "stock = 5\n"})
    T2 = ({"tests/two.check": "B-002 拿走 2 剩 3 | app.take(2) == 3\nB-003 走一遍 | app.take(5) == 0\n"},
          {"src/app.py": "stock = 5\ndef take(n): return stock - n\n"})

    def first_start(self):
        self.card_done("T-01", *self.T1)
        self.ordexa("close", "U-01")
        self.ordexa("close", "S-0")

    def two_starts(self):
        self.first_start()
        self.card_two()
        self.ordexa("close", "U-02")

    def card_three(self):
        write(self.root, {"src/app.py": self.T2[1]["src/app.py"] + "limit = 0\n"})
        self.card_done("T-03", *self.T3)

    def card_four(self):
        write(self.root, {"src/app.py": self.T3[1]["src/app.py"] + "low = 0\n"})
        self.card_done("T-04", {"tests/four.check": "B-005 下限 | app.low == 1\n"}, {"src/app.py": self.T3[1]["src/app.py"] + "low = 1\n"})

    def tidy(self, task, why, code):
        """重开一张卡，只改写法，再关上；它那块收过口的，再收口一次。"""
        self.ordexa("reopen", task, why, "--tidy")
        write(self.root, code)
        self.ordexa("refactor", task)
        said = self.ordexa("done", task)
        plan = json.loads((self.root / "package/plan.json").read_text(encoding="utf-8"))
        unit = next(u["id"] for s in plan["starts"] for u in s["units"] if task in u["tasks"])
        return self.ordexa("close", unit) if any(r.get("what") == unit for r in self.log_rows("close")) else said

    def card_two(self, *more):
        write(self.root, self.STUB)
        self.card_done("T-02", *self.T2, *more)

    T3 = ({"tests/three.check": "B-004 上限 | app.limit == 9\n"}, {"src/app.py": T2[1]["src/app.py"] + "limit = 9\n"})
    STUB = {"src/app.py": "stock = 5\ndef take(n): return None\n"}

    def change(self, why, edit):
        """走一次 change；edit 收到 package/ 的路径。"""
        self.ordexa("change", "begin", why)
        edit(self.root / "package")
        return self.ordexa("change", "end")

    def explain_card(self, task):
        """只把卡的说明写清楚一点，让它重开。"""
        def edit(package):
            path = package / f"tasks/{task}.md"
            path.write_text(path.read_text(encoding="utf-8") + "补一句说明。\n", encoding="utf-8")
        return self.change("把卡的说明写清楚", edit)

    # ---- 现成的进度：每种只真走一次，之后复制 ----
    _saved = {}

    def load(self, name, files=None):
        """fresh：考过测试工具；s0：S-0 收口了；ready：T-02 等着 done；carded：T-02 关了，U-02 等着收口；all：U-02 评过了，最后的全量也过了。

        下面三种用三个 START 的包。closed：样板块 U-02 收口了，等着送评审；asked：它在等评审；audit：它过了，S-2 也做完，等着终审。"""
        if name in ("closed", "asked", "audit"):
            files = {**three_starts(), **(files or {})}
        key = name + json.dumps(files or {}, sort_keys=True)
        if key not in Case._saved:
            self.build(files)
            if name == "s0":
                self.first_start()
            elif name == "ready":
                self.first_start()
                write(self.root, self.STUB)
                self.to_done("T-02", *self.T2)
            elif name == "carded":
                self.first_start()
                self.card_two()
            elif name == "all":
                self.two_starts()
                self.passed("U-02")
                self.ordexa("verify")
            elif name != "fresh":
                self.two_starts()
                if name == "asked":
                    self.ordexa("review", "U-02")
                elif name == "audit":
                    self.passed("U-02")
                    self.ordexa("close", "S-1")
                    self.card_three()
                    self.card_four()
                    self.ordexa("close", "U-03")
                    self.ordexa("verify")
                    self.ordexa("rehearse")
            keep = Path(tempfile.mkdtemp(prefix="ordexa-saved-"))
            atexit.register(shutil.rmtree, str(keep), True)
            Case._saved[key] = keep / "copy"
            shutil.copytree(str(self.root), str(keep / "copy"), symlinks=True)
        else:
            shutil.copytree(str(Case._saved[key]), str(self.root), symlinks=True)
