"""读包，查漏。查的都是客观的事：格式、断链、没归属、没覆盖、出处。"""
from __future__ import annotations

import hashlib
import itertools
import json
import re
import textwrap
from datetime import date

import lines
import match
import modules
import named
import trace
from base import Project, Refuse, TOOL, matches, mentions
from parts import Parts
from surfaces import NAME as SURFACES, Surfaces

STEPS = {1: "对齐真源", 2: "双轴探索", 3: "定规格", 4: "建模", 5: "页面、设计系统、Demo", 6: "工程合同", 7: "任务和验收", 8: "成包"}
LAUNCH = "上线"   # needs 的 before 写它：不挡任何一张卡，只挡上线
GUIDES = {1: "1-sources", 2: "2-explore", 3: "3-spec", 4: "4-model", 5: "5-pages", 6: "6-contracts", 7: "7-tasks", 8: "8-pack"}
DEPLOY_STEPS = ["build", "up", "migrate", "smoke", "mark", "read", "restart", "backup", "wipe", "restore", "upgrade",
                "rollback", "stop", "down"]
RULES = ("overflow", "tiny-text", "touch", "clipped", "one-char-lines", "overlap", "raw-id", "raw-time", "raw-enum", "placeholder", "broken-image",
         "dialog-focus", "lost-input", "closed", "unseen", "server-error", "first-screen", "console", "requests", "words", "date-format", "money-format",
         "long-text", "many-actions", "many-filters", "disabled", "wide-dialog", "twice-in-nav", "scrolled-actions", "short-wrap", "line-start")  # page_rules.js 和 checkState 会报的名字
METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")
LISTS = ("requirements", "operations", "states", "roles", "depends", "pages", "tables", "behaviors", "files")

RISKS = ("money", "access", "data", "outside", "speed")
ATTACKED = set(RISKS[:4])  # 写了其中一样就派 security
OLD_RISKS = {"high": ATTACKED, "normal": set()}    # 旧包的写法

TRACED = r"(tasks|design/pages|requirements|acceptance)/|(requirements|acceptance|design/api)\.json$|design/data\.sql$"  # 改了能算出影响哪张卡的文件

# DECISIONS.md 里说“这是您说的”的几种说法。前面是“要、等、不是”，后面是“就、再”的，说的是还没发生的事，不算。
SAID = re.compile(r"您(?:已经|自己|也|都|明确|早就|当时|之前|上次)?(?:(?:说|写|定|答|答复|答应|选|提|要求|同意|确认|点头|拍板)(?:过|了|的)|要的|点[过了]头|说(?:要|不|先|只|：|“)|写(?:着|明)|要求)"
                  r"(?!算|话|时候|以后|之后|之前|才|，?(?:我们)?[就再])")
NOT_SAID = re.compile(r"(?:要|请|等|由|让|给|跟|向|对|替|如果|若|假如|除非|万一|以后|不是|并非|没有)$")

# 每份 JSON 该长什么样。读进来就照它核对，后面的代码不用再防着类型不对。"*" 是任意键；None 是不管；没列出的键也不管。
OPERATION = {"operationId": str, "x-requirements": [str], "x-tables": {"read": [str], "write": [str]}, "x-caller": str, "x-roles": {"*": str}, "x-module": str, "responses": {"*": None}}
SHAPES = {
    "decisions.json": [{**dict.fromkeys(("id", "topic", "status", "choice", "reason", "alternative", "answer"), str), "source": [str], "ask": bool}],
    "requirements.json": [{**dict.fromkeys(("id", "text", "origin", "scope", "note", "module"), str), "source": [str]}],
    "explore/background.json": [{"at": str, "why": str}],
    "modules.json": [{"id": str, "title": str, "tables": [str], "uses": [str]}],
    "explore/compare.json": [{**dict.fromkeys(("id", "found_by", "what", "class", "decided", "why"), str), "goes_to": [str]}],
    "acceptance.json": [{**dict.fromkeys(("id", "title", "layer", "journey", "page", "given", "when", "then"), str), "requirements": [str], "covers": [str], "states": [str]}],
    "plan.json": {"starts": [{"id": str, "title": str, "goal": str, "units": [{"id": str, "title": str, "journeys": [str], "tasks": [str]}]}],
                  "handoffs": [{**dict.fromkeys(("id", "kind", "from", "to", "what"), str), "behaviors": [str]}], "lines": int,
                  "needs": [dict.fromkeys(("id", "what", "who", "before", "until"), str)]},
    SURFACES: [{**dict.fromkeys(("id", "title", "used", "who", "enter", "first", "walk", "a11y", "look", "keeps", "ship"), str), "sizes": [None], "not_run": [{"what": str, "needs": str}]}],
    "commands.json": {**dict.fromkeys(("install", "services", "check", "build", "start", "open"), str), "starter": None, "code": [str],
                      "test": {"*": {**dict.fromkeys(("run", "kind", "report", "in", "exam", "when"), str), "files": [str]}}},
    "deploy.json": {"steps": {"*": str}, "not_needed": {"*": str}},
    "design/rules.json": {"words": [dict.fromkeys(("no", "use", "from"), str)], "formats": {"date": [str], "money": [str]},
                          "rules": [dict.fromkeys(("id", "text", "check", "from"), str)], "except": [dict.fromkeys(("rule", "page", "state", "why", "by", "until"), str)]},
    "design/api.json": {"openapi": str, "paths": {"*": dict.fromkeys(METHODS, OPERATION)}},
}
DOCS = {"md", "mdx", "txt", "rst", "adoc"}
CONFIG = {*DOCS, "json", "jsonc", "yml", "yaml", "toml", "ini", "cfg", "conf", "lock", "xml", "properties", "gradle", "mod", "sum", "env"}


def kind_of(name):
    """文件的后缀；通配里没写后缀的是空的。"""
    return name.rpartition(".")[2] if re.search(r"\.\w+$", name) else ""


def is_config(name):
    """文档和配置文件，哪一层目录都一样：pyproject.toml、vite.config.ts、conftest.py、Dockerfile、.env.example。"""
    plain = not re.search(r"[*?{]", name)
    return kind_of(name) in CONFIG or plain and ("." not in name or name.startswith(".")) or bool(re.search(r"(^|[._-])(config|setup|conftest)\.\w+$", name))


NAMES = {str: "文字", int: "整数", bool: "true 或 false", list: "数组", dict: "对象"}


def fit(value, shape, path, wrong):
    """照 shape 收拾 value：类型不对的记进 wrong，换成空的；写成 null 的当没写。"""
    kind = shape if isinstance(shape, type) else type(shape)
    if shape is None:
        return value
    if not isinstance(value, kind):
        name = path[-1] if path else "最外层"
        wrong.append((" › ".join(path[:-1]) + " 的 " if path[1:] else "") + name + (" " if name.isascii() else "") + "应该是" + NAMES[kind])
        return kind()
    if kind is list:
        out = []
        for number, item in enumerate(value, 1):
            ident = item.get("id") if isinstance(item, dict) else None
            name = ident if isinstance(ident, str) and ident else f"{path[-1] if path else ''} 第 {number} 项".strip()
            out.append(fit(item, shape[0], path[:-1] + [name], wrong))
        return out
    if kind is dict:
        return {k: fit(v, shape.get(k, shape.get("*")), path + [k], wrong) for k, v in value.items() if v is not None}
    return value


def risk_words(card):
    return [w.strip() for w in re.split(r"[,，、]", card.get("risk", "")) if w.strip()]


def bullets(text, title):
    """这个标题下面的每一条，折行的接成一条；注释不算，小标题里的算。"""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    found = re.search(rf"^(#+)[ \t]*{title}[^\n]*\n(.*?)(?=^(?!\1#)#+[ \t]|\Z)", text, re.M | re.S)
    out, open_ = [], False
    for line in textwrap.dedent(found.group(2)).splitlines() if found else ():
        item = re.match(r"(?:[-*+][ \t]+|\d+[.)、](?!\d)[ \t]*)(.*)", line)
        if item:
            out.append(item.group(1).strip())
        elif open_ and out and line.strip():
            out[-1] += " " + line.strip()
        open_ = bool(line.strip()) and (bool(item) or open_)
    return [x for x in out if x]


def only_alive(op):
    """只回答好不好的接口：GET，不收参数，不碰表。健康检查就是这样，没有什么可攻的。"""
    raw = json.loads(op["raw"])
    return op["method"] == "get" and not (op["reads"] or op["writes"] or "{" in op["route"] or raw.get("parameters") or raw.get("requestBody"))


def by_id(rows):
    return {r["id"]: r for r in rows if isinstance(r, dict) and r.get("id")}


class Package(Parts, Surfaces):
    def __init__(self, project: Project):
        self.project, self.dir = project, project.package
        self.problems = []
        self.shapes = []  # 格式问题；有它们的时候，别的问题多半是它们带出来的
        self._read = {}

    # ---- 报问题 ----
    def bad(self, name, what, where, fix):
        self.problems.append(Refuse(name, what, where, fix))

    # ---- 读文件 ----
    def text(self, name, need=True):
        if self.split(name):
            return "\n".join(self.text(part, need) for part in self.parts(name))
        path = self.dir / name
        if name == "START.md" and self.project.building:
            path = self.project.root / name  # 导出时放到了根目录
        if not path.is_file() or not path.read_bytes().strip():
            if need and ("missing", name) not in self._read:
                self._read["missing", name] = True
                self.bad("缺文件", f"缺 {name}，或者是空的", self.where(name), f"写出 package/{name}")
            return ""
        data = path.read_text(encoding="utf-8-sig", errors="replace")
        if need:
            self.not_template(name, need)
        return data

    def not_template(self, name, need=False):
        if ("same", name) not in self._read and self.is_template(name):
            self._read["same", name] = True
            self.bad("缺文件", f"{name} 还是没动过的模板", self.where(name), "照这个项目重写" + ("" if need else "；用不上就删掉"))

    def json(self, name, need=True):
        """读一次就记住；类型不对的地方都报出来，换成空的。是目录的，合成一份。"""
        if name not in self._read:
            pieces = [(part, self.load(part, SHAPES[name], need)) for part in self.parts(name)]
            self._read["home", name] = [(part, n) for part, value in pieces for n in range(1, len(value) + 1)]  # 第几条在哪个文件里排第几
            self._read[name] = pieces[0][1] if not self.split(name) else self.merge_api(pieces) if name == "design/api.json" else [row for _, value in pieces for row in value]
        return self._read[name]

    def load(self, part, shape, need):
        text, value, wrong = self.text(part, need), type(shape)(), []
        try:
            value = fit(json.loads(text), shape, [], wrong) if text else value
        except ValueError as error:
            wrong = [f"{part} 读不出来：{error}"]
        found = [Refuse("格式不对", what, f"package/{part}", "改成合法的 JSON，" + self.example(part)) for what in wrong]
        self.shapes += found
        self.problems += found
        return value

    def example(self, part):
        """样子在哪看：出包时有模板，施工的包里没有。"""
        for name in (part, f"each/{part}"):
            if (TOOL.parent / "templates" / name).is_file():
                return f"格式照 {TOOL.parent / 'templates' / name}"
        return "字段和类型照 package/tool/plan.py 的 SHAPES"

    def rows(self, name, fields, choices=None, prefix="", need=True):
        """一个数组文件：查编号、必填字段、可选值。只返回能用的行。"""
        key = ("rows", name)
        if key in self._read:
            return self._read[key]
        good, seen = [], {}
        for row, (part, i) in zip(self.json(name, need), self._read["home", name]):
            ident = row.get("id", "")
            if not re.fullmatch(re.escape(prefix) + r"-\d{2,}", ident):
                self.bad("格式不对", f"第 {i} 条的编号不对，应该像 {prefix}-01", f"package/{part}", "补上编号；写过的编号不要改")
                continue
            seen[ident] = seen.get(ident, -1) + 1
            if seen[ident]:
                self.bad("格式不对", f"编号 {ident} 用了两次", self.where(name, ident, seen[ident]), "后面那条换一个没用过的编号")
                continue
            missing = [f for f in fields if row.get(f) in (None, "")]
            wrong = [f"{f} 写的是 {row.get(f)!r}，只能是 {'、'.join(v)}" for f, v in (choices or {}).items() if row.get(f) not in v]
            if missing or wrong:
                self.bad("格式不对", f"{ident} " + "；".join((["缺 " + "、".join(missing)] if missing else []) + wrong),
                         self.where(name, ident), "照格式补全")
            good.append(row)
        self._read[key] = good
        return good

    def headers(self, folder, prefix, fields):
        """页面和任务卡的表头。"""
        key = ("headers", folder)
        if key in self._read:
            return self._read[key]
        out = {}
        for path in sorted((self.dir / folder).glob("*.md")) if (self.dir / folder).is_dir() else []:
            name = f"{folder}/{path.name}"
            text = self.text(name)
            found = re.match(r"---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(\r?\n|\Z)", text, re.S)
            if not text:
                continue
            if not found:
                self.bad("格式不对", "文件开头没有表头", self.where(name), "最前面放两行 ---，中间一行一个“键: 值”")
                continue
            head = {}
            for line in found.group(1).splitlines():
                if line.strip():
                    k, _, v = line.partition(":")
                    head[k.strip()] = v.strip()
            missing = [f for f in fields if f not in head and not (f == "files" and self.project.building)]  # 旧包没有 files
            if missing:
                self.bad("格式不对", "表头缺 " + "、".join(missing), self.where(name), "补上；没有内容就把冒号后面空着")
                head.update(dict.fromkeys(missing, ""))
            for field in LISTS:
                if field in fields:
                    head[field] = [x.strip() for x in re.split(r"[,，](?![^{}]*\})", head.get(field, "")) if x.strip()]  # {a,b} 里的逗号不算
            if head.get("id") != path.stem or not re.fullmatch(prefix + r"-\d{2,}", path.stem):
                self.bad("格式不对", f"表头的 id 是 {head.get('id')!r}，和文件名对不上", self.where(name), f"文件名和 id 都写成 {prefix}-01 这样")
                continue
            out[path.stem] = head
        self._read[key] = out
        return out

    # ---- 各份内容 ----
    def page_rules(self):
        """项目自己的页面规则；没有这个文件就是空的，照默认的查。"""
        return self.json("design/rules.json", need=False)

    def excepts(self):
        """还在用的例外：到期那天起就不算了。"""
        return [x for x in self.page_rules().get("except") or [] if str(x.get("until", "")) > date.today().isoformat()]

    def decisions(self, need=True):
        return self.rows("decisions.json", ["topic", "choice"], {"status": ("written", "code", "proposed", "conflict")}, "D", need)

    def requirements(self, need=True):
        return self.rows("requirements.json", ["text"], {"origin": ("written", "added", "assumed"), "scope": ("in", "later", "out")}, "R", need)

    def in_scope(self):
        return [r for r in self.requirements(need=False) if r.get("scope") == "in"]

    def compare(self):
        return self.rows("explore/compare.json", ["what", "why"], {
            "found_by": ("product", "technical", "both"),
            "class": ("must", "enhance", "base", "configurable", "future", "unrelated")}, "X")

    def behaviors(self):
        return by_id(self.rows("acceptance.json", ["title", "layer", "given", "when", "then"], None, "B"))

    def pages(self):
        return self.headers("design/pages", "P", ["id", "route", "title", "roles", "requirements", "operations", "states"])

    def core(self):
        """核心页面的编号：评审打分不够要拦住。"""
        return {p for p, head in self.seen_pages().items() if head.get("core") == "yes"}

    def tasks(self):
        return self.headers("tasks", "T", ["id", "title", "depends", "requirements", "pages", "operations", "tables", "behaviors", "files", "risk"])

    def risks(self):
        """每张卡碰了哪几样：{"T-05": {"money", "access"}}，没有就是空的。旧包的 high 算要攻的四样都有。"""
        if "risks" not in self._read:
            self._read["risks"] = {t: set(OLD_RISKS.get(card["risk"], set())) | {r for r in risk_words(card) if r in RISKS} for t, card in self.tasks().items()}
        return self._read["risks"]

    def dangers(self, task):
        """卡里“要防什么”的每一条，原文。"""
        return bullets(self.text(f"tasks/{task}.md"), "要防什么")

    def sample(self):
        """样板块：S-0 之后的第一块业务；只有 S-0 就是空的。"""
        return next((u["id"] for s in self.plan()[1:] for u in s["units"]), "")

    def wanted(self, cards):
        """这几张卡要派哪几路评审，照设计第 6 节的表。没碰给人看的页、项目里又有敲的或调的面，product 照派：看帮助、报错、说明。"""
        cards = [t for t in cards if t in self.tasks()]
        pages, risks = {p for t in cards for p in self.tasks()[t]["pages"]}, set().union(*(self.risks()[t] for t in cards))
        unseen = cards if not pages & set(self.seen_pages()) and any(r.get("used") != "看" for r in self.surfaces()) else []
        rows = (("product", pages or unseen), ("look", pages & self.core()), ("engineering", cards), ("security", risks & ATTACKED), ("performance", "speed" in risks))
        return [role for role, needed in rows if needed]

    def reviewers(self, unit):
        """这块业务派哪几路，什么时候：{"product": "now", "look": "stage"}。now 是收口就评，stage 是阶段末。

        S-0 不单独评，跟样板块一起看，所以它碰了什么算在样板块头上，它自己是空的。"""
        first, sample = [u for s in self.plan()[:1] for u in s["units"]], self.sample()
        if unit in [u["id"] for u in first]:
            return {}
        roles = self.wanted(t for u in [u for _, u in self.units() if u["id"] == unit] + (first if unit == sample else []) for t in u["tasks"])
        now = "now" if unit == sample or "security" in roles else "stage"
        return {role: "stage" if role == "performance" or (role == "look" and unit != sample) else now for role in roles}

    def journeys(self):
        return self.read_journeys()

    def api(self):
        """没有接口就不用写 api.json。"""
        return self.json("design/api.json") if self.has("design/api.json") else {}

    def operations(self):
        if "operations" in self._read:
            return self._read["operations"]
        out, api = {}, self.api()
        if self.has("design/api.json") and not api.get("openapi", "").startswith("3.1") and self.text("design/api.json"):
            self.bad("格式不对", f"openapi 写的是 {api.get('openapi')!r}", self.where("design/api.json"), "写成 3.1.0")
        for route, item in api.get("paths", {}).items():
            for method in [m for m in METHODS if m in item]:
                op = item[method]
                spot, name = self.where("design/api.json", f"{method.upper()} {route}"), op.get("operationId")
                wrong = [k for k, good in (("operationId", name), ("x-requirements", "x-requirements" in op), ("x-tables（read 和 write 都要写）", {"read", "write"} <= set(op.get("x-tables", {}))),
                                           ("x-caller", op.get("x-caller") in ("page", "worker", "external")), ("responses", op.get("responses"))) if not good]
                if wrong:
                    self.bad("格式不对", "这个接口缺或写错了 " + "、".join(wrong), spot,
                             "x-caller 只能写 page（页面）、worker（后台任务）、external（别的系统、部署脚本、健康检查）；x-requirements 和 x-tables 的 read、write 是数组，没有就写 []；responses 至少一个返回码"
                             + ("" if self.project.building else f"。例子见 {TOOL.parent}/guides/plan/6b-server.md 的“接口”"))
                if not name:
                    continue
                if name in out:
                    self.bad("格式不对", f"operationId {name} 用了两次", spot, "每个接口一个名字")
                tables = op.get("x-tables", {})
                out[name] = {"method": method, "route": route, "caller": op.get("x-caller"),
                             "requirements": op.get("x-requirements", []), "reads": tables.get("read", []),
                             "writes": tables.get("write", []), "roles": op.get("x-roles"), "module": op.get("x-module", ""), "codes": list(op.get("responses", {})),
                             "raw": json.dumps(op, sort_keys=True, ensure_ascii=False)}
        self._read["operations"] = out
        return out

    def tables(self):
        if "tables" not in self._read:
            self._read["tables"] = self.read_tables()
        return self._read["tables"]

    def commands(self):
        if "commands" in self._read:
            return self._read["commands"]
        value, spot = self.json("commands.json"), self.where("commands.json")
        missing = [k for k in ("install", "check", "build", "start", "code", "test") if not value.get(k)]
        if value and missing:
            self.bad("格式不对", "缺 " + "、".join(missing), spot, "补全；真没有的命令写 true")
        good = {}
        for name, layer in value.get("test", {}).items():
            if layer.get("run") and layer.get("files") and layer.get("kind") in ("vitest", "playwright", "junit") and (layer["kind"] != "junit" or layer.get("report")):
                good[name] = layer
            else:
                self.bad("格式不对", f"test.{name} 写得不全", spot, "要有 run、kind（vitest、playwright、junit）、files；junit 还要 report")
                continue
            if layer.get("when") not in (None, "stage"):
                self.bad("格式不对", f"test.{name} 的 when 写的是“{layer['when']}”", spot, '量快慢的写 "stage"：平时只有它自己那张卡跑，阶段收口和最后全量时单独跑；别的层去掉 when')
            place = layer.get("in", "")
            if place and (place != place.strip("/") or {"..", "."} & set(place.split("/")) or not all(f.startswith(place + "/") for f in layer["files"])):
                self.bad("格式不对", f"test.{name} 在 {place} 里跑，files 却不都在它下面：{'、'.join(layer['files'])}", spot, f"in 写仓库里的目录，前后不带 /，不带 ./，就是根目录的不写 in；files 从仓库根写起，比如 {'/'.join(p for p in place.split('/') if p not in ('', '.', '..')) or 'weapp'}/tests/**；report 从 in 那个目录写起")
        self._read["commands"] = {**value, "test": good}
        return self._read["commands"]

    def layers(self):
        return self.commands()["test"]

    def staged(self, behavior):
        """这条行为在不在量快慢的那种层：平时只有它自己那张卡跑，阶段收口和最后全量时单独跑。"""
        return self.layers().get(self.behaviors().get(behavior, {}).get("layer"), {}).get("when") == "stage"

    def starters(self):
        """从哪几套模板起步：{放到哪个子目录: 哪一套}，"." 是根目录；没用就是空的。"""
        value = self.commands().get("starter") or {}
        return {".": value} if isinstance(value, str) else value if isinstance(value, dict) and all(isinstance(v, str) for v in value.values()) else {}

    def deploy(self):
        value, spot = self.json("deploy.json"), self.where("deploy.json")
        for name in DEPLOY_STEPS if value else ():
            if not value.get("steps", {}).get(name) and not value.get("not_needed", {}).get(name, "").strip():
                self.bad("格式不对", f"部署步骤 {name} 没有命令，也没写为什么不需要", spot, "在 steps 里写命令，或在 not_needed 里写理由")
        self.check_free([n for n in DEPLOY_STEPS if value and not value.get("steps", {}).get(n) and value.get("not_needed", {}).get(n, "").strip()])
        return value

    def plan(self):
        if "plan" in self._read:
            return self._read["plan"]
        value, spot, good, seen = self.json("plan.json"), self.where("plan.json"), [], set()
        for start in value.get("starts", []):
            units, ids = start.get("units"), [start.get("id", ""), *(u.get("id", "") for u in start.get("units", []))]
            if not units or not re.fullmatch(r"S-\d+", ids[0]):
                self.bad("格式不对", "有一个 START 的 id 或 units 不对", spot, "id 写成 S-0、S-1，units 至少一块")
            elif not all(re.fullmatch(r"U-\d{2,}", u.get("id", "")) and u.get("tasks") for u in units):
                self.bad("格式不对", f"{ids[0]} 里有一块的 id 不对，或没有 tasks", spot, "id 写成 U-01，tasks 至少一张卡")
            elif seen & set(ids) or len(set(ids)) < len(ids):
                self.bad("格式不对", f"{ids[0]} 或它里面某一块的 id 用了两次", spot, "换一个没用过的")
            else:
                good.append(start)
            seen.update(ids)
        if value and (not good or good[0]["id"] != "S-0"):
            self.bad("格式不对", "第一个 START 不是 S-0", spot, "第一个固定叫 S-0，只搭环境：骨架、测试工具、数据库、健康检查、首页")
        self._read["plan"] = good
        return good

    def links(self, name, fields):
        """plan.json 里的 handoffs、needs。写得不全的报出来，只返回能用的。"""
        if ("links", name) not in self._read:
            good, seen, spot = [], set(), self.where("plan.json", name)
            for number, row in enumerate(self.json("plan.json").get(name, []), 1):
                ident, missing = row.get("id", ""), [f for f in fields if not row.get(f)]
                if not re.fullmatch(name[0].upper() + r"-\d{2,}", ident) or ident in seen or missing:
                    self.bad("格式不对", f"{name} 第 {number} 条（{ident or '没有编号'}）" + ("缺 " + "、".join(missing) if missing else "的编号不对，或者用了两次"), spot,
                             f"编号写成 {name[0].upper()}-01 这样，不重复；{'、'.join(fields)} 都要写")
                else:
                    good.append(row)
                seen.add(ident)
            self._read["links", name] = good
        return self._read["links", name]

    def handoffs(self):
        return self.links("handoffs", ("from", "to", "what", "behaviors"))

    def needs(self):
        return self.links("needs", ("what", "who", "before", "until"))

    def units(self):
        """按计划顺序：[(start, unit), …]"""
        return [(s, u) for s in self.plan() for u in s["units"]]

    def owner(self, behavior):
        return next((t for t, card in self.tasks().items() if behavior in card["behaviors"]), None)

    # ---- 查漏 ----
    def link(self, value, known, what, spot):
        if value not in known:
            self.bad("断链", f"{what} {value} 不存在", spot, "改成真有的编号，或者把缺的那一条补上")
            return False
        return True

    def sources(self):
        if "sources" not in self._read:
            self._read["sources"] = trace.Sources((self.dir if self.project.building else self.project.root) / "sources")
        return self._read["sources"]

    def check_sources(self, rows, name, needs):
        sources = self.sources()
        for row in rows:
            entries = row.get("source") or []
            if not entries and needs(row):
                self.bad("出处不对", f"{row['id']} 没有写出处", self.where(name, row["id"]), "写上 文件:行；资料里没有就改 status 或 origin")
            for entry in entries:
                found = trace.entry(entry)
                if not found:
                    self.bad("出处不对", f"{row['id']} 的出处 {entry!r} 写法不对", self.where(name, row["id"]), "写成 PRD.md:12 或 PRD.md:12-14")
                    continue
                wrong = sources.wrong(*found) if sources.there else ""  # 以前导出的包里没有原始资料
                if wrong:
                    self.bad("出处不对", f"{row['id']} 的出处 {entry} {wrong}", self.where(name, row["id"]), f"打开 {self.project.rel(sources.folder / found[0])} 找到原话，写对行号")

    def check_1(self):
        if not self.project.building and not any((self.project.root / "sources").glob("*")):
            self.bad("缺文件", "sources/ 里没有资料", "sources/", "把 PRD 等原始资料放进去")
        self.not_template("decisions.json")  # 没有要定的就删掉它；没动过的不算
        self.check_sources(self.decisions(need=False), "decisions.json", lambda r: r.get("status") in ("written", "conflict"))
        trace.check(self)

    def check_2(self):
        self.text("explore/product.md")
        self.text("explore/technical.md")
        self.compare()

    def check_3(self):
        self.text("spec.md")
        self.text("DECISIONS.md")
        rows, decisions = by_id(self.requirements()), by_id(self.decisions(need=False))
        self.check_sources(rows.values(), "requirements.json", lambda r: r.get("origin") == "written")
        for row in self.compare():
            spot = self.where("explore/compare.json", row["id"])
            for ident in row.get("goes_to") or []:
                if self.link(ident, rows, "需求", spot) and row.get("class") in ("future", "unrelated") and rows[ident].get("scope") == "in":
                    self.bad("格式不对", f"{row['id']} 归到 {row['class']}，却进了范围内的 {ident}", spot, "改分类，或者把那条需求移出范围")
            if row.get("decided"):
                self.link(row["decided"], decisions, "决定", spot)
            if row.get("class") in ("must", "base") and not row.get("goes_to"):
                self.project.remind(f"{row['id']} 是 {row['class']}，却没有去处（goes_to 是空的）")

    def check_4(self):
        if self.text("model.md") and not self.journeys():
            self.project.remind("model.md 里没有旅程（标题要写成 ### J-01 名称）")

    def check_5(self):
        pages, rows, seen = self.pages(), by_id(self.requirements()), self.seen_pages()
        if not pages:
            if not self.has_surfaces():
                self.project.remind("design/pages/ 里没有页面，按没有页面的项目处理")
            return
        for name in ("design/system.md", "design/tokens.css", "demo/index.html") if seen else ():
            self.text(name)
        for ident, page in pages.items():
            spot = self.where(f"design/pages/{ident}.md")
            for r in page["requirements"]:
                self.link(r, rows, "需求", spot)
            if not page["states"]:
                self.bad("格式不对", f"{ident} 没有写状态", spot, "states 至少写一个，第一个是默认状态")
            if page.get("core", "no") not in ("yes", "no"):
                self.bad("格式不对", f"{ident} 的 core 写的是 {page['core']!r}", spot, "只能写 yes 或 no；写别的会被当成普通页面，打分不够也拦不住")
            if ident in seen and not str(page.get("route", "")).startswith("/"):
                self.bad("格式不对", f"{ident} 的 route 要以 / 开头", spot, "写成 /requests 这样")
        if seen:
            self.check_page_rules(seen)

    def check_page_rules(self, pages):
        name = "design/rules.json"
        if not (self.dir / name).is_file():
            self.project.remind("没有 design/rules.json：页面照默认的规则查，不查禁用词、日期和金额的写法")
            return
        rules, spot = self.page_rules(), self.where(name)
        odd = [k for k in rules if k not in SHAPES[name]] + [f"formats 的 {k}" for k in rules.get("formats") or {} if k not in ("date", "money")]
        if odd:
            self.bad("格式不对", f"rules.json 里不认识 {'、'.join(odd)}", spot, "只有 words、formats（date、money）、rules、except，照模板写")
        for number, word in enumerate(rules.get("words") or [], 1):
            if not word.get("no", "").strip():
                self.bad("格式不对", f"words 第 {number} 条没有写 no", spot, '写成 {"no": "不许出现的词", "use": "改成什么", "from": "谁说的"}')
        for kind, good, example in (("date", r"[YMDHhms]", "YYYY-MM-DD"), ("money", r"[#0]", "¥#,##0.00")):
            for one in (rules.get("formats") or {}).get(kind) or []:
                if not re.search(good, one):
                    self.bad("格式不对", f"formats 的 {kind} 写的是“{one}”，看不出是什么写法", spot, f"写成 {example} 这样")
        seen = set()
        for number, rule in enumerate(rules.get("rules") or [], 1):
            ident, check = rule.get("id", ""), rule.get("check", "")
            if not re.fullmatch(r"G-\d{2,}", ident) or ident in seen or not rule.get("text", "").strip():
                self.bad("格式不对", f"rules 第 {number} 条（{ident or '没写编号'}）的编号不对、用了两次，或者没写 text", spot, "编号写成 G-01 这样，不重复；text 写一句话")
            seen.add(ident)
            if check not in RULES and check != "review" and not re.fullmatch(r"B-\d{2,}", check):  # 行为真不真有，第 7 步查
                self.bad("断链", f"{ident} 的 check 写的是“{check}”，没有这条机器规则", self.where(name, ident), f"写机器规则的名字（{'、'.join(RULES)}）、行为编号，或者 review")
        for number, one in enumerate(rules.get("except") or [], 1):
            self.check_except(one, f"except 第 {number} 条", pages, spot)

    def check_except(self, one, name, pages, spot):
        """只有负责人能批的例外：五样齐全，指得到真的页面和状态，写着原话。"""
        missing = [k for k in ("rule", "page", "why", "by", "until") if not one.get(k, "").strip()]
        if missing:
            self.bad("格式不对", f"{name}缺 {'、'.join(missing)}", spot, "写全 rule、page、why、by、until；没有负责人批就删掉这条，去改页面")
            return
        if one["rule"] not in RULES:
            self.bad("断链", f"{name}的 rule 写的是“{one['rule']}”，没有这条机器规则", spot, "写对名字：" + "、".join(RULES))
        if self.link(one["page"], pages, "页面", f"{spot} 的 {name}") and one.get("state"):
            self.link(one["state"], pages[one["page"]]["states"], f"{one['page']} 的状态", f"{spot} 的 {name}")
        if not re.search(r"“[^”]+”|「[^」]+」|\"[^\"]+\"", one["by"]):
            self.bad("格式不对", f"{name}的 by 没有负责人的原话：{one['by']}", spot, "写成 负责人 12-24：“原话”")
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", one["until"]):
                raise ValueError
            due = date(*map(int, one["until"].split("-")))
        except ValueError:
            self.bad("格式不对", f"{name}的 until 写的是“{one['until']}”，不是日期", spot, "写成 2027-01-31 这样")
            return
        if due <= date.today():
            self.project.remind(f"rules.json 的 {name}（{one['page']} 的 {one['rule']}）{one['until']} 到期了，页面重新拦：改好页面，或者请负责人再定")

    def check_6(self):
        self.text("design/architecture.md")
        self.text("design/external.md")
        self.deploy()
        starters, said = [p.name for p in sorted((TOOL.parent / "starters").glob("*")) if p.is_dir()], self.commands().get("starter")
        if said and not self.starters():
            self.bad("格式不对", "commands.json 的 starter 写法不对", self.where("commands.json", "starter"), '写一套的名字，或者一张表：{".": "node-fastify-next", "weapp": "weapp-native"}，左边是放到哪个子目录')
        for place, wanted in {} if self.project.building else self.starters().items():
            if wanted not in starters:
                self.bad("断链", f"没有 {wanted} 这个起步模板", self.where("commands.json", "starter"), f"写成 {'、'.join(starters)} 里的一个；不用现成的就去掉 starter")
            if place != "." and (place != place.strip("/") or not place or {"..", "."} & set(place.split("/"))):
                self.bad("格式不对", f"starter 要放到 {place!r}，不是一个子目录", self.where("commands.json", "starter"), "根目录写 .，子目录写 weapp 这样，前后不带 /")
        rows, tables, ops, pages = by_id(self.requirements()), self.tables(), self.operations(), self.pages()
        touched = set()
        for name, op in ops.items():
            spot = self.where("design/api.json", name)
            for r in op["requirements"]:
                self.link(r, rows, "需求", spot)
            for t in op["reads"] + op["writes"]:
                self.link(t, tables, "表", spot)
                touched.add(t)
            if op["caller"] == "page" and not any(name in p["operations"] for p in pages.values()):
                self.bad("没归属", f"接口 {name} 说是页面调用的，可没有页面用它", spot, "写进那一页的 operations，或者改 x-caller")
        for ident, page in pages.items():
            for name in page["operations"]:
                self.link(name, ops, "接口", self.where(f"design/pages/{ident}.md"))
        for name, table in tables.items():
            if name not in touched and not table["internal"]:
                self.bad("没归属", f"没有接口碰表 {name}", self.where("design/data.sql", name), "在用它的接口的 x-tables 里写上；确实只有内部用，就在建表语句上一行写 -- internal: 谁在用")
        if pages and not self.commands().get("open"):
            self.project.remind("有页面，可 commands.json 没有 open：评审和负责人没法一条命令打开系统自己用")
        if pages and not self.has_surfaces() and self.layers().get("e2e", {}).get("kind") != "playwright":
            self.bad("格式不对", "有页面，可 commands.json 里没有用 playwright 的 e2e 层", self.where("commands.json"), "在 test 里加上 e2e")
        match.check_fields(self)
        match.check_roles(self)
        if not self.project.building and match.who_may(self)[0]:
            self.project.remind(f"运行 {self.project.command('show roles')}，看每个角色能调哪几个接口、不能调哪几个，和 model.md 的权限、页面的 roles 对一遍")

    def check_7(self):
        behaviors, tasks = self.behaviors(), self.tasks()
        rows, pages, ops, tables = by_id(self.requirements()), self.pages(), self.operations(), self.tables()
        journeys, layers = self.journeys(), self.layers()
        self.check_behaviors(behaviors, rows, pages, ops, journeys, layers)
        for rule in self.page_rules().get("rules") or [] if pages else []:
            if re.fullmatch(r"B-\d{2,}", rule.get("check", "")):
                self.link(rule["check"], behaviors, "行为", self.where("design/rules.json", rule.get("id", "")))
        self.check_tasks(tasks, rows, pages, ops, tables, behaviors)
        self.check_order(tasks, journeys, behaviors)
        self.check_handoffs(tasks, behaviors)
        self.check_needs(tasks)
        self.check_code(tasks)
        if tasks and not self.project.building:
            self.check_risks()
        in_scope = self.in_scope()
        if len(behaviors) > max(40, 2 * len(in_scope)):
            self.project.remind(f"{len(in_scope)} 条需求写了 {len(behaviors)} 条行为，多半把同一条规则的不同数据拆成了几条：并成一条，用一个测试跑几组数据")
        for start in self.plan():
            count = sum(len(u["tasks"]) for u in start["units"])
            if count > 10:
                self.project.remind(f"{start['id']} 有 {count} 张卡，超过 10 张，考虑拆成两个 START")
        self.check_owners(tasks, {"requirements": ("需求", [r["id"] for r in in_scope]), "pages": ("页面", pages), "operations": ("接口", ops),
                                  "tables": ("表", tables), "behaviors": ("行为", behaviors)})
        self.check_coverage(in_scope, behaviors, pages, ops, journeys)
        match.check_examples(self)
        named.check(self)
        lines.check(self)

    def check_behaviors(self, behaviors, rows, pages, ops, journeys, layers):
        for ident, b in behaviors.items():
            spot = self.where("acceptance.json", ident)
            for r in b.get("requirements") or []:
                self.link(r, rows, "需求", spot)
            self.link(b.get("layer"), layers, "测试层", spot)
            if b.get("journey"):
                self.link(b["journey"], journeys, "旅程", spot)
            if b.get("page") and self.link(b["page"], pages, "页面", spot):
                for state in b.get("states") or []:
                    self.link(state, pages[b["page"]]["states"], f"{b['page']} 的状态", spot)
            if b.get("states") and not (b.get("page") and self.walked(b, b["page"])):
                walk = self.surface_of(b.get("page")).get("walk")
                self.bad("格式不对", f"{ident} 写了 states，却没写 page，或者不在 " + (f"看这一页的 {walk} 层" if walk else "playwright 的层里"), spot, f"写上是哪一页，layer 写 {walk}" if walk else "写上是哪一页；axe 只能在浏览器里扫")
            for cover in b.get("covers") or []:
                name, _, code = str(cover).partition(":")
                if self.link(name, ops, "接口", spot) and code == "roles":
                    if not ops[name]["roles"]:
                        self.bad("断链", f"{ident} 要拿每个角色试 {name}，可它没写 x-roles", spot, f"在 design/api.json 的 {name} 写上 x-roles：谁能调、看得到哪几条")
                elif name in ops:
                    self.link(code, ops[name]["codes"], f"接口 {name} 的返回码", spot)

    def in_browser(self, behavior):
        """看这一层用什么跑，不看它叫什么。"""
        return self.by_browser(behavior.get("layer"))

    def check_tasks(self, tasks, rows, pages, ops, tables, behaviors):
        known = {"requirements": ("需求", rows), "pages": ("页面", pages), "operations": ("接口", ops), "tables": ("表", tables),
                 "behaviors": ("行为", behaviors), "depends": ("任务", tasks)}
        if not tasks:
            self.bad("缺文件", "tasks/ 里没有任务卡", "package/tasks/", "写出 T-01.md 等任务卡")
        for ident, card in tasks.items():
            spot = self.where(f"tasks/{ident}.md")
            for field, (what, values) in known.items():
                for value in card[field]:
                    self.link(value, values, what, spot)
            self.check_risk(ident, card, spot)
            if not card["behaviors"]:
                self.bad("没归属", f"{ident} 没有行为，没法先写失败的测试", spot, "给它行为，或者并进别的卡")
            if not card["files"] and not self.project.building:
                self.bad("格式不对", f"{ident} 的 files 是空的", spot, "写上这张卡会动的文件，路径或通配，测试也算；S-0 的那张卡搭骨架，写 **")
            if len(card["behaviors"]) > 20:
                self.project.remind(f"{ident} 有 {len(card['behaviors'])} 条行为，超过 20 条，考虑拆开")

        bare = [ident for ident, card in tasks.items() if not card["files"]]
        if bare and self.project.building:
            self.project.remind("没写会动哪些文件（表头的 files）：" + "、".join(bare))

        risks, ops = self.risks(), self.operations()
        for word, why, touched in (("outside", "x-caller 是 external 的接口", lambda op: op["caller"] == "external" and not only_alive(op)), ("data", "DELETE 接口", lambda op: op["method"] == "delete")):
            lost = [f"{t} 的 {name}" for t, card in tasks.items() if word not in risks[t] for name in card["operations"] if name in ops and touched(ops[name])]
            if lost:
                self.project.remind(f"{why}，卡的 risk 没写 {word}：" + "、".join(lost))

    def check_risk(self, ident, card, spot):
        """risk 写 none，或者五样里的几样；不是 none 的，要防什么写够三条，只有 speed 的写一条，专项审照着试。施工时旧包的写法照收。"""
        words, old = risk_words(card), self.project.building
        if not (old and card["risk"] in OLD_RISKS) and (not words or [w for w in words if w not in RISKS]) and words != ["none"]:
            self.bad("格式不对", f"{ident} 的 risk 写的是“{card['risk']}”", spot, f"写碰了哪几样，逗号隔开：{'、'.join(RISKS)}；没有就写 none")
            return
        count, least = len(self.dangers(ident)), 3 if self.risks()[ident] & ATTACKED else 1
        if self.risks()[ident] and count < least:
            what = f"{ident} 的 risk 是 {card['risk']}，“要防什么”只有 {count} 条"
            if old:
                self.project.remind(what)
            else:
                self.bad("格式不对", what, spot, "正文加一节“## 要防什么”，写一条就够：哪个动作、灌多少条、几个人同时、多少毫秒以内" if least == 1 else "正文加一节“## 要防什么”，至少三条，一条一种攻法和应当看到的结果，数写死：“同一张单批两次：第二次拒绝，库存只扣一次”")

    def check_order(self, tasks, journeys, behaviors):
        spot, place, units = self.where("plan.json"), {}, self.units()
        for index, (_, unit) in enumerate(units):
            for t in unit["tasks"]:
                self.link(t, tasks, "任务", f"{spot} 的 {unit['id']}")
                if t in place:
                    self.bad("没归属", f"{t} 在计划里出现了两次", spot, "只留一处")
                place.setdefault(t, index)
        for ident in tasks:
            if ident not in place:
                self.bad("没归属", f"{ident} 不在计划里", spot, "放进某个 Unit 的 tasks")
        for index, (_, unit) in enumerate(units):
            for j in unit.get("journeys") or []:
                self.link(j, journeys, "旅程", f"{spot} 的 {unit['id']}")
                for ident, b in behaviors.items():
                    if b.get("journey") == j and place.get(self.owner(ident), index) > index:
                        self.bad("断链", f"{unit['id']} 收口要跑 {j}，可它的 {ident} 在后面一块才做", spot, "把旅程挪到最后做完它的那一块")
        done, left = set(), [t for t in tasks]
        while left:
            ready = [t for t in left if all(d in done or d not in tasks for d in tasks[t]["depends"])]
            if not ready:
                self.bad("断链", "这些任务互相等：" + "、".join(left), "package/tasks/", "去掉一个 depends，或者把共同的部分拆成一张先做的卡")
                break
            done.update(ready)
            left = [t for t in left if t not in ready]
        for t, card in tasks.items():
            for d in card["depends"]:
                if place.get(d, -1) > place.get(t, len(units)):
                    self.bad("断链", f"{t} 要等 {d}，可 {d} 在后面一块", spot, "调整计划的顺序")

    def check_handoffs(self, tasks, behaviors):
        order, units = [t for _, u in self.units() for t in u["tasks"]], {t: u["id"] for _, u in self.units() for t in u["tasks"]}

        def upstream(ident, seen):
            for d in tasks[ident]["depends"] if ident in tasks else ():
                if d not in seen:
                    seen.add(d)
                    upstream(d, seen)
            return seen
        for h in self.handoffs():
            spot = self.where("plan.json", h["id"])
            if not all([self.link(h[end], tasks, "任务", spot) for end in ("from", "to")]):
                continue
            if h.get("kind") != "data" and h["from"] not in upstream(h["to"], set()):
                self.bad("断链", f"{h['id']}：{h['to']} 没有直接或间接依赖 {h['from']}，轮到它时东西可能还没做出来", spot, f"在 {h['to']} 的 depends 里写上 {h['from']}，或者改 from、to")
            for b in h["behaviors"]:
                if self.link(b, behaviors, "行为", spot) and h["to"] in order and self.owner(b) not in order[order.index(h["to"]):]:
                    self.bad("断链", f"{h['id']} 的 {b} 归 {self.owner(b) or '没有卡'}，排在 {h['to']} 前面：那时还没接，证明不了接得上", spot, f"写一条归 {h['to']} 或它后面的卡管的行为")
        first = [t for u in self.plan()[0]["units"] for t in u["tasks"]] if self.plan() else []  # 人人都用骨架，不算交接
        told = {(h["from"], h["to"]) for h in self.handoffs()}
        schedule = lines.of(self)
        vague = {(t, d) for t, d in lines.across(self, schedule)[0]} if lines.planned(schedule) else set()  # 看不出用了什么的，排班那边说
        lost = [f"{t} 用 {d}" for t, card in tasks.items() for d in card["depends"] if t in units and d in units and units[t] != units[d] and d not in first and (d, t) not in told | {(d, t) for t, d in vague}]
        if lost:
            self.project.remind("跨了块的依赖，plan.json 的 handoffs 里没写交的是什么：" + "、".join(lost))

    def check_needs(self, tasks):
        text = self.text("DECISIONS.md", need=False)
        part = re.search(r"^#+[^\n]*要[您你]给的[^\n]*\n(.*?)(?=^#|\Z)", text, re.M | re.S)
        rows = [r.strip()[1:].strip() for r in part.group(1).splitlines() if re.match(r"\s*[-*]\s", r)] if part else []
        for n in self.needs():
            if n["before"] != LAUNCH:
                self.link(n["before"], tasks, "任务", self.where("plan.json", n["id"]))
        lost = [f"{n['id']} {n['what']}" for n in self.needs() if not any(n["what"] in r or mentions(r, n["id"]) for r in rows)]
        if lost:
            self.project.remind("plan.json 的 needs 有，DECISIONS.md 的“要您给的”没写：" + "、".join(lost))
        extra = [r for r in rows if not re.match(r"(没有|无|暂无)", r) and not any(n["what"] in r or mentions(r, n["id"]) for n in self.needs())]
        if extra:
            self.project.remind("DECISIONS.md 的“要您给的”有，plan.json 的 needs 没写：" + "、".join(r[:30] for r in extra))

    def check_code(self, tasks):
        """卡会动的文件，既不算业务代码也不算测试的，列出来：真是业务代码，“先失败再写”那几条规矩就看不见它。"""
        code, tests = self.commands().get("code") or [], [p for layer in self.layers().values() for p in layer["files"]]
        if not code:
            return

        def folder(pattern):
            """通配之前的那一段目录，带着末尾的 /；根目录是空的。"""
            return "".join(part + "/" for part in itertools.takewhile(lambda part: not re.search(r"[*?{]", part), pattern.split("/")[:-1]))

        def has_code(place):
            return any(folder(p).startswith(place) or place.startswith(folder(p)) for p in code if "/" in p)
        test_places = {p.split("/")[0] + "/" for p in tests if folder(p)} | {folder(p) for p in tests if folder(p)}
        test_places = {place for place in test_places if not has_code(place)}
        inside = [folder(p) for p in code if folder(p) and p.endswith("*")]

        def known(pattern):
            *above, name = pattern.split("/")
            if above and not folder(pattern) or matches(re.sub(r"\*+", "x", pattern), code + tests):
                return True  # ** 和 **/x 说不出是哪个目录
            if {"public", "docs", "doc"} & set(above) or folder(pattern).startswith(tuple(test_places)) or is_config(name):
                return True
            if not above:  # 根目录只看像程序的：main.py 算，vitest.api.ts 不算
                return "*" in name or name.count(".") > 1
            return "*" in pattern and not kind_of(name) and folder(pattern).startswith(tuple(inside))
        lost = {folder(f) or f for card in tasks.values() for f in card["files"] if not known(f)}
        lost = sorted(d for d in lost if not any(d != other and other.endswith("/") and d.startswith(other) and not has_code(other) for other in lost))
        if lost:
            self.project.remind("卡的 files 里，这些既不算 commands.json 的 code，也不算哪一层测试：" + "、".join(lost[:10]) + (f"…（共 {len(lost)} 处）" if lost[10:] else "")
                                + "。里面有业务代码，就把它写进 commands.json 的 code")

    def check_owners(self, tasks, kinds):
        for field, (what, idents) in kinds.items():
            for ident in idents:
                owners = [t for t, card in tasks.items() if ident in card[field]]
                if not owners:
                    self.bad("没归属", f"{what} {ident} 没有任务负责", f"package/tasks/ 各卡的 {field}", "写进负责它的那张卡的表头")
                elif field == "behaviors" and len(owners) > 1:
                    self.bad("没归属", f"行为 {ident} 有两张卡：{'、'.join(owners)}", "package/tasks/", "只留一张卡负责")

    def check_coverage(self, in_scope, behaviors, pages, ops, journeys):
        spot, every = self.place("acceptance.json"), behaviors.values()
        for r in in_scope:
            if not any(r["id"] in (b.get("requirements") or []) for b in every):
                self.bad("没覆盖", f"需求 {r['id']} 没有行为：{r.get('text', '')[:40]}", spot, "加一条行为：一次操作，一个能读回的结果")
        for ident, page in pages.items():
            mine, walk = [b for b in every if b.get("page") == ident and self.walked(b, ident)], self.surface_of(ident).get("walk") or "e2e"
            if not mine:
                self.bad("没覆盖", f"页面 {ident} 没有页面测试", spot, f'加一条 "layer":"{walk}","page":"{ident}" 的行为')
            for state in page["states"]:
                if not any(state in (b.get("states") or []) for b in mine):
                    self.bad("没覆盖", f"页面 {ident} 的状态“{state}”没有行为" + ("扫 axe" if self.by_browser(walk) else f"在 {walk} 层走到"), spot, f'在走到这个状态的页面测试上写 "page":"{ident}","states":["{state}"]')
        covered = {c for b in every for c in b.get("covers") or []}
        for name, op in ops.items():
            refusals = [c for c in op["codes"] if c[0] in "45"]
            if not any(f"{name}:{c}" in covered for c in op["codes"] if c[0] in "123"):
                self.bad("没覆盖", f"接口 {name} 没有成功的行为", spot, f'加一条行为，covers 写 "{name}:200" 这样的')
            if refusals and not any(f"{name}:{c}" in covered for c in refusals):
                self.bad("没覆盖", f"接口 {name} 没有被拒的行为（它会返回 {'、'.join(refusals)}）", spot, f'加一条行为，covers 写 "{name}:{refusals[0]}"')
            if not refusals:
                self.project.remind(f"接口 {name} 没写任何会返回的错误，真的不会失败吗")
        untried = [name for name, op in ops.items() if op["roles"] and op["caller"] != "worker" and set(op["roles"]) != {"公开"} and f"{name}:roles" not in covered]
        if self.project.building and untried:
            self.project.remind(f"这些接口没有哪条行为拿每个角色试过（covers 写 {untried[0]}:roles）：{trace.listed(untried)}")
        elif untried:
            trace.tell(self, "没覆盖", [(f"接口 {name} 没有哪条行为拿每个角色试它", spot) for name in untried],
                 f'每块业务一条行为，调 tryEveryRole，把这块的接口都写上，covers 写 "{untried[0]}:roles" 这样的')
        for ident, title in journeys.items():
            walks = [r.get("walk") or "" for r in self.surfaces()]
            if not any(b.get("journey") == ident and (b.get("layer") in walks if walks else self.in_browser(b) or not pages) for b in every):
                self.bad("没覆盖", f"旅程 {ident} {title} 没有从头走到尾的 {'、'.join(dict.fromkeys(walks)) or 'e2e'}", spot, f'加一条 "layer":"{(walks or ["e2e"])[0]}","journey":"{ident}" 的行为')

    def explained(self, word):
        """DECISIONS.md 的“做法说明”里提到了它。"""
        part = re.search(r"^#+[^\n]*做法说明[^\n]*\n(.*?)(?=^#|\Z)", self.text("DECISIONS.md", need=False), re.M | re.S)
        return bool(part) and word in part.group(1)

    def check_risks(self):
        """没有一张卡写 speed、写要攻的那几样，就没有人看快慢、看安全：说一声。"""
        used = set().union(*self.risks().values())
        how = "，或者在 DECISIONS.md 的“做法说明”写为什么不要"
        if "speed" not in used and not self.explained("性能"):
            self.project.remind("没有一张卡的 risk 写 speed，这份计划不会有性能评审。数据多、要算得快的，给那张卡写上" + how)
        if not used & ATTACKED and not self.explained("安全"):
            login = any(set(op["roles"] or {}) - {"公开"} for op in self.operations().values())
            money = any(re.search(r"金额|付款|支付|收款|退款|收费|缴费|价格|单价|工资|余额|\d\s*元", r.get("text", "")) for r in self.requirements() if r.get("scope") == "in")
            has = "、".join(word for word, some in (("登录", login), ("钱", money)) if some)
            words = "、".join(r for r in RISKS if r in ATTACKED)
            self.project.remind(f"没有一张卡的 risk 写 {words}，这份计划不会有安全评审" + (f"。可它有{has}：没有人会去攻，越权、改错钱要到上线以后才知道。现在就给做{has}的卡写上" if has else "。碰到这几样的卡要写上") + how)

    def not_his(self, ident):
        """这条 R、D 为什么不是负责人说的；是他说的、说不准的，就是空的。proposed 的 D 有了 answer，就是他答过的。"""
        decisions = by_id(self.decisions(need=False))
        ours = lambda d: d.get("status") == "proposed" and not d.get("answer", "").strip()  # noqa: E731
        told = lambda d: f"{d['id']}“{d.get('topic', '')}”的 status 是 proposed，是我们先定的"  # noqa: E731
        if ident in decisions:
            return told(decisions[ident]) if ours(decisions[ident]) else ""
        row = by_id(self.requirements(need=False)).get(ident, {})
        based = [d for d in decisions.values() if mentions(row.get("note", ""), d["id"])]
        if any(map(ours, based)):
            return "它的 note 里 " + "；".join(told(d) for d in based if ours(d))
        return "它的 origin 是 added，是我们加的" if row.get("origin") == "added" and not any(d.get("answer", "").strip() for d in based) else ""

    def check_said(self, page):
        """一个分句里说“您说的”，同一分句里的编号就得真是他说的。"""
        rows = []
        for number, line in enumerate(page.splitlines(), 1):
            for clause in re.split(r"[。；;]", line):
                if not any(not NOT_SAID.search(clause[:m.start()]) for m in SAID.finditer(clause)):
                    continue
                for part in clause.split("，"):
                    if "我们" in part and not SAID.search(part):
                        continue  # “……，R-012 是我们先这么定的”，说清了是谁定的
                    for ident in dict.fromkeys(re.findall(r"(?<![A-Za-z0-9-])[RD]-\d+", part)):
                        why = self.not_his(ident)
                        if why:
                            rows.append((f"{ident} 说成了负责人说的，其实{why}：{clause.strip()[:60]}", f"package/DECISIONS.md:{number}"))
        if rows and self.project.building:  # 旧包已经这么写了，不挡施工
            self.project.remind("DECISIONS.md 把我们定的说成了负责人说的：" + trace.listed(f"{where.split(':')[-1]} 行 {what}" for what, where in rows))
        elif rows:
            trace.tell(self, "出处不对", rows, "改成“我们先这么定，不同意就……”，别说是他说的。他真说过，就把原话写进那条决定的 answer；需求是资料里有的，origin 改成 written，写上出处")

    def check_8(self):
        start = self.text("START.md")
        page = self.text("DECISIONS.md", need=False)
        self.check_said(page)
        added = [f"\n  - {r['id']} {r.get('text', '')}" for r in self.requirements() if r.get("origin") == "added" and r.get("scope") == "in" and not mentions(page, r["id"])]
        if added and not self.project.building:
            self.project.remind(f"这 {len(added)} 条是我们加的，这一版要做，DECISIONS.md 里没有它们的编号。“我们加了的”那一节讲到了没有：" + "".join(added))
        late = [f"{n['id']} {n['what']}" for n in self.needs() if n["before"] == LAUNCH and n["what"] not in start and not mentions(start, n["id"])]
        if late and not self.project.building:
            self.project.remind("这几样上线之前要拿到，START.md 里没写：" + "、".join(late))
        templates = TOOL.parent / "templates"
        for path in sorted(templates.rglob("*")):
            self.not_template(path.relative_to(templates).as_posix())
        for path in sorted(self.dir.rglob("*")):
            name = path.relative_to(self.dir).as_posix()
            if path.suffix in (".md", ".json", ".sql") and path.is_file() and not re.match(r"(guide|roles|tool|starter|sources|lines)/|MANIFEST|LINES", name):
                for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if re.search(r"\bTODO\b|\bTBD\b|待定|待补", line):
                        self.project.remind(f"像没写完：package/{name}:{number} {line.strip()[:40]}")

    def check(self, upto=8):
        for step in range(1, upto + 1):
            self.check_surfaces(step)
            getattr(self, f"check_{step}")()
            modules.check(self, step, upto)
        self.problems = self.shapes or self.problems
        return self.problems


# ---- 清单 ----

def manifest(folder):
    """package/ 里每个文件的指纹。"""
    out = {}
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if name == "MANIFEST.json" or "__pycache__" in name or path.name == ".DS_Store":
            continue
        if path.is_symlink():
            out[name] = "symlink"
        elif path.is_file():
            out[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def changed_files(folder):
    """和清单比，哪些文件变了。"""
    old = json.loads((folder / "MANIFEST.json").read_text(encoding="utf-8")).get("files", {})
    new = manifest(folder)
    return sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))


def affected(old, new):
    """两版包的差别：(受影响的任务, 内容变了的行为, 看不出影响谁的文件)。"""
    before, after = {}, {}
    for box, pack in ((before, old), (after, new)):
        box["behaviors"] = {k: json.dumps(v, sort_keys=True) for k, v in pack.behaviors().items()}
        box["requirements"] = {r["id"]: json.dumps(r, sort_keys=True) for r in pack.requirements()}
        box["operations"] = {k: v["raw"] + v["route"] + v["method"] for k, v in pack.operations().items()}
        box["tables"] = {k: v["text"] for k, v in pack.tables().items()}
        box["pages"] = {p.stem: p.read_text(encoding="utf-8") for p in (pack.dir / "design/pages").glob("*.md")}
        box["cards"] = {p.stem: p.read_text(encoding="utf-8") for p in (pack.dir / "tasks").glob("*.md")}
    changed = {kind: {k for k in set(before[kind]) | set(after[kind]) if before[kind].get(k) != after[kind].get(k)} for kind in before}
    hit = set()
    for ident, card in new.tasks().items():
        if ident in changed["cards"] or any(changed[kind] & set(card[kind]) for kind in ("behaviors", "requirements", "operations", "tables", "pages")):
            hit.add(ident)
    return sorted(hit), sorted(changed["behaviors"] & set(new.behaviors()))
