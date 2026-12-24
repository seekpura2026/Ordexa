"""读包，查漏。查的都是客观的事：格式、断链、没归属、没覆盖、出处。"""
from __future__ import annotations

import hashlib
import json
import re

from base import Project, Refuse, TOOL

STEPS = {1: "对齐真源", 2: "双轴探索", 3: "定规格", 4: "建模", 5: "页面、设计系统、Demo", 6: "工程合同", 7: "任务和验收", 8: "成包"}
GUIDES = {1: "1-sources", 2: "2-explore", 3: "3-spec", 4: "4-model", 5: "5-pages", 6: "6-contracts", 7: "7-tasks", 8: "8-pack"}
DEPLOY_STEPS = ["build", "up", "migrate", "smoke", "mark", "read", "restart", "backup", "wipe", "restore", "upgrade",
                "rollback", "stop", "down"]
METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")
LISTS = ("requirements", "operations", "states", "roles", "depends", "pages", "tables", "behaviors")


def by_id(rows):
    return {r["id"]: r for r in rows if isinstance(r, dict) and r.get("id")}


class Package:
    def __init__(self, project: Project):
        self.project, self.dir = project, project.package
        self.problems = []
        self._read = {}

    # ---- 报问题 ----
    def bad(self, name, what, where, fix):
        self.problems.append(Refuse(name, what, where, fix))

    def where(self, name, ident=""):
        return f"package/{name}" + (f" 的 {ident}" if ident else "")

    # ---- 读文件 ----
    def text(self, name, need=True):
        path = self.dir / name
        if name == "START.md" and self.project.building:
            path = self.project.root / name  # 导出时放到了根目录
        if not path.is_file() or not path.read_bytes().strip():
            if need and ("missing", name) not in self._read:
                self._read["missing", name] = True
                self.bad("缺文件", f"缺 {name}，或者是空的", self.where(name), f"写出 package/{name}")
            return ""
        data = path.read_text(encoding="utf-8", errors="replace")
        template = TOOL.parent / "templates" / name
        if need and not self.project.building and template.is_file() and template.read_bytes() == path.read_bytes() \
                and ("same", name) not in self._read:
            self._read["same", name] = True
            self.bad("缺文件", f"{name} 还是没动过的模板", self.where(name), "照这个项目重写；用不上就删掉")
        return data

    def json(self, name, kind=list, need=True):
        """读一次就记住；格式不对只报一次。"""
        if name in self._read:
            return self._read[name]
        text, value = self.text(name, need), kind()
        if text:
            try:
                value = json.loads(text)
                if not isinstance(value, kind):
                    raise ValueError("最外层应该是" + ("数组" if kind is list else "对象"))
            except ValueError as error:
                self.bad("格式不对", f"{name} 读不出来：{error}", self.where(name), "改成合法的 JSON，格式见设计里的例子")
                value = kind()
        self._read[name] = value
        return value

    def rows(self, name, fields, choices=None, prefix="", need=True):
        """一个数组文件：查编号、必填字段、可选值。只返回能用的行。"""
        key = ("rows", name)
        if key in self._read:
            return self._read[key]
        good, seen = [], set()
        for i, row in enumerate(self.json(name, list, need), 1):
            ident = row.get("id") if isinstance(row, dict) else None
            if not isinstance(ident, str) or not re.fullmatch(re.escape(prefix) + r"-\d{2,}", ident):
                self.bad("格式不对", f"第 {i} 条的编号不对，应该像 {prefix}-01", self.where(name), "补上编号；写过的编号不要改")
                continue
            if ident in seen:
                self.bad("格式不对", f"编号 {ident} 用了两次", self.where(name, ident), "后面那条换一个没用过的编号")
                continue
            seen.add(ident)
            missing = [f for f in fields if row.get(f) in (None, "")]
            wrong = [f"{f} 写的是 {row.get(f)!r}，只能是 {'、'.join(v)}" for f, v in (choices or {}).items() if row.get(f) not in v]
            wrong += [f"{f} 应该是数组" for f in ("source", "requirements", "covers", "goes_to") if f in row and not isinstance(row[f], list)]
            if missing or wrong:
                self.bad("格式不对", f"{ident} " + "；".join((["缺 " + "、".join(missing)] if missing else []) + wrong),
                         self.where(name, ident), "照格式补全")
            if not any("数组" in w for w in wrong):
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
            missing = [f for f in fields if f not in head]
            if missing:
                self.bad("格式不对", "表头缺 " + "、".join(missing), self.where(name), "补上；没有内容就把冒号后面空着")
            for field in LISTS:
                if field in fields:
                    head[field] = [x.strip() for x in re.split(r"[,，]", head.get(field, "")) if x.strip()]
            if head.get("id") != path.stem or not re.fullmatch(prefix + r"-\d{2,}", path.stem):
                self.bad("格式不对", f"表头的 id 是 {head.get('id')!r}，和文件名对不上", self.where(name), f"文件名和 id 都写成 {prefix}-01 这样")
                continue
            out[path.stem] = head
        self._read[key] = out
        return out

    # ---- 各份内容 ----
    def decisions(self, need=True):
        return self.rows("decisions.json", ["topic", "choice"], {"status": ("written", "code", "proposed", "conflict")}, "D", need)

    def requirements(self, need=True):
        return self.rows("requirements.json", ["text"], {"origin": ("written", "added", "assumed"), "scope": ("in", "later", "out")}, "R", need)

    def compare(self):
        return self.rows("explore/compare.json", ["what", "why"], {
            "found_by": ("product", "technical", "both"),
            "class": ("must", "enhance", "base", "configurable", "future", "unrelated")}, "X")

    def behaviors(self):
        return by_id(self.rows("acceptance.json", ["title", "layer", "given", "when", "then"], None, "B"))

    def pages(self):
        return self.headers("design/pages", "P", ["id", "route", "title", "roles", "requirements", "operations", "states"])

    def tasks(self):
        return self.headers("tasks", "T", ["id", "title", "depends", "requirements", "pages", "operations", "tables", "behaviors", "risk"])

    def journeys(self):
        return dict(re.findall(r"^###\s+(J-\d{2,})\s*(.*)$", self.text("model.md"), re.M))

    def operations(self):
        if "operations" in self._read:
            return self._read["operations"]
        out, api = {}, self.json("design/api.json", dict)
        if api and not str(api.get("openapi", "")).startswith("3.1"):
            self.bad("格式不对", f"openapi 写的是 {api.get('openapi')!r}", self.where("design/api.json"), "写成 3.1.0")
        for route, item in (api.get("paths") or {}).items():
            for method in METHODS:
                op = item.get(method) if isinstance(item, dict) else None
                if not isinstance(op, dict):
                    continue
                spot, name = self.where("design/api.json", f"{method.upper()} {route}"), op.get("operationId")
                wrong = [k for k, good in (("operationId", isinstance(name, str) and name),
                                           ("x-requirements", isinstance(op.get("x-requirements"), list)),
                                           ("x-tables", isinstance(op.get("x-tables"), dict)),
                                           ("x-caller", op.get("x-caller") in ("page", "worker", "external")),
                                           ("responses", isinstance(op.get("responses"), dict) and op.get("responses"))) if not good]
                if wrong:
                    self.bad("格式不对", "这个接口缺或写错了 " + "、".join(wrong), spot, "照设计 3.3 补全")
                if not name:
                    continue
                if name in out:
                    self.bad("格式不对", f"operationId {name} 用了两次", spot, "每个接口一个名字")
                tables = op.get("x-tables") if isinstance(op.get("x-tables"), dict) else {}
                out[name] = {"method": method, "route": route, "caller": op.get("x-caller"),
                             "requirements": op.get("x-requirements") or [], "reads": tables.get("read") or [],
                             "writes": tables.get("write") or [], "codes": [str(c) for c in op.get("responses") or {}],
                             "raw": json.dumps(op, sort_keys=True, ensure_ascii=False)}
        self._read["operations"] = out
        return out

    def tables(self):
        """建表语句：{表名: {internal, text}}。"""
        out, text = {}, self.text("design/data.sql", need=self.project.package.joinpath("design/data.sql").exists())
        pattern = r'create\s+(?:unlogged\s+)?table\s+(?:if\s+not\s+exists\s+)?((?:"[^"]+"|\w+)(?:\.(?:"[^"]+"|\w+))?)'
        for found in re.finditer(pattern, text, re.I):
            before = text[:found.start()].rstrip("\n").rsplit("\n", 1)[-1]
            line = text[text.rfind("\n", 0, found.start()) + 1:found.start()]
            if line.strip().startswith("--"):
                continue
            end = text.find(";", found.end())
            out[found.group(1).replace('"', "")] = {"internal": bool(re.match(r"\s*--\s*internal:\s*\S", before)),
                                                    "text": text[found.start():end if end > 0 else len(text)]}
        return out

    def commands(self):
        if "commands" in self._read:
            return self._read["commands"]
        value, spot = self.json("commands.json", dict), self.where("commands.json")
        if value:
            missing = [k for k in ("install", "check", "build", "start", "code", "test") if not value.get(k)]
            if missing:
                self.bad("格式不对", "缺 " + "、".join(missing), spot, "照设计 3.4 补全；真没有的命令写 true")
            for name, layer in (value.get("test") or {}).items():
                good = isinstance(layer, dict) and layer.get("run") and isinstance(layer.get("files"), list) and layer["files"] \
                    and layer.get("kind") in ("vitest", "playwright", "junit") and (layer.get("kind") != "junit" or layer.get("report"))
                if not good:
                    self.bad("格式不对", f"test.{name} 写得不全", spot, "要有 run、kind（vitest、playwright、junit）、files；junit 还要 report")
                    value = dict(value, test={k: v for k, v in value["test"].items() if k != name})
        self._read["commands"] = value
        return value

    def layers(self):
        return self.commands().get("test") or {}

    def deploy(self):
        value, spot = self.json("deploy.json", dict), self.where("deploy.json")
        if value:
            steps, skipped = value.get("steps") or {}, value.get("not_needed") or {}
            for name in DEPLOY_STEPS:
                if not steps.get(name) and not str(skipped.get(name) or "").strip():
                    self.bad("格式不对", f"部署步骤 {name} 没有命令，也没写为什么不需要", spot, f"在 steps 里写命令，或在 not_needed 里写理由")
        return value

    def plan(self):
        if "plan" in self._read:
            return self._read["plan"]
        value, spot, good = self.json("plan.json", dict), self.where("plan.json"), []
        for start in value.get("starts") or []:
            units = start.get("units") if isinstance(start, dict) else None
            if not isinstance(units, list) or not units or not re.fullmatch(r"S-\d+", str(start.get("id"))):
                self.bad("格式不对", "有一个 START 的 id 或 units 不对", spot, "id 写成 S-0、S-1，units 至少一块")
                continue
            if all(isinstance(u, dict) and re.fullmatch(r"U-\d{2,}", str(u.get("id"))) and u.get("tasks") for u in units):
                good.append(start)
            else:
                self.bad("格式不对", f"{start['id']} 里有一块的 id 不对，或没有 tasks", spot, "id 写成 U-01，tasks 至少一张卡")
        if value and (not good or good[0]["id"] != "S-0"):
            self.bad("格式不对", "第一个 START 不是 S-0", spot, "第一个固定叫 S-0，只搭环境：骨架、测试工具、数据库、健康检查、首页")
        self._read["plan"] = good
        return good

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

    def check_sources(self, rows, name, needs):
        folder = self.project.root / "sources"
        for row in rows:
            entries = row.get("source") or []
            if not entries and needs(row):
                self.bad("出处不对", f"{row['id']} 没有写出处", self.where(name, row["id"]), "写上 文件:行；资料里没有就改 status 或 origin")
            for entry in entries:
                found = re.fullmatch(r"(.+):(\d+)(?:-(\d+))?", str(entry))
                if not found:
                    self.bad("出处不对", f"{row['id']} 的出处 {entry!r} 写法不对", self.where(name, row["id"]), "写成 PRD.md:12 或 PRD.md:12-14")
                    continue
                if not folder.is_dir():
                    continue  # 导出的包里没有原始资料
                first, last = int(found.group(2)), int(found.group(3) or found.group(2))
                path = folder / found.group(1)
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []
                wrong = "文件不存在" if not path.is_file() else "行号超出了文件" if not 1 <= first <= last <= len(lines) \
                    else "那几行是空的" if not "".join(lines[first - 1:last]).strip() else ""
                if wrong:
                    self.bad("出处不对", f"{row['id']} 的出处 {entry} {wrong}", self.where(name, row["id"]), f"打开 sources/{found.group(1)} 找到原话，写对行号")

    def check_1(self):
        if not self.project.building and not any((self.project.root / "sources").glob("*")):
            self.bad("缺文件", "sources/ 里没有资料", "sources/", "把 PRD 等原始资料放进去")
        self.check_sources(self.decisions(), "decisions.json", lambda r: r.get("status") in ("written", "conflict"))

    def check_2(self):
        self.text("explore/product.md")
        self.text("explore/technical.md")
        self.compare()

    def check_3(self):
        self.text("spec.md")
        self.text("DECISIONS.md")
        rows, decisions = by_id(self.requirements()), by_id(self.decisions())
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
        pages, rows = self.pages(), by_id(self.requirements())
        if not pages:
            self.project.remind("design/pages/ 里没有页面，按没有页面的项目处理")
            return
        for name in ("design/system.md", "design/tokens.css", "demo/index.html"):
            self.text(name)
        for ident, page in pages.items():
            spot = self.where(f"design/pages/{ident}.md")
            for r in page["requirements"]:
                self.link(r, rows, "需求", spot)
            if not page["states"]:
                self.bad("格式不对", f"{ident} 没有写状态", spot, "states 至少写一个，第一个是默认状态")
            if not str(page.get("route", "")).startswith("/"):
                self.bad("格式不对", f"{ident} 的 route 要以 / 开头", spot, "写成 /requests 这样")

    def check_6(self):
        self.text("design/architecture.md")
        self.text("design/external.md")
        self.deploy()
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
        layers = self.layers()
        for name in ("e2e", "a11y") if pages else ():
            if layers.get(name, {}).get("kind") != "playwright":
                self.bad("格式不对", f"有页面，可 commands.json 里没有用 playwright 的 {name} 层", self.where("commands.json"), f"在 test 里加上 {name}")

    def check_7(self):
        behaviors, tasks = self.behaviors(), self.tasks()
        rows, pages, ops, tables = by_id(self.requirements()), self.pages(), self.operations(), self.tables()
        journeys, layers = self.journeys(), self.layers()
        self.check_behaviors(behaviors, rows, pages, ops, journeys, layers)
        self.check_tasks(tasks, rows, pages, ops, tables, behaviors)
        self.check_order(tasks, journeys, behaviors)
        in_scope = [r for r in rows.values() if r.get("scope") == "in"]
        self.check_owners(tasks, {"requirements": ("需求", [r["id"] for r in in_scope]), "pages": ("页面", pages), "operations": ("接口", ops),
                                  "tables": ("表", tables), "behaviors": ("行为", behaviors)})
        self.check_coverage(in_scope, behaviors, pages, ops, journeys)

    def check_behaviors(self, behaviors, rows, pages, ops, journeys, layers):
        for ident, b in behaviors.items():
            spot = self.where("acceptance.json", ident)
            for r in b.get("requirements") or []:
                self.link(r, rows, "需求", spot)
            self.link(b.get("layer"), layers, "测试层", spot)
            if b.get("journey"):
                self.link(b["journey"], journeys, "旅程", spot)
            if b.get("page") and self.link(b["page"], pages, "页面", spot) and b.get("state"):
                self.link(b["state"], pages[b["page"]]["states"], f"{b['page']} 的状态", spot)
            if b.get("layer") == "a11y" and not (b.get("page") and b.get("state")):
                self.bad("格式不对", f"{ident} 是 a11y，却没写 page 和 state", spot, "写上扫哪一页的哪个状态")
            for cover in b.get("covers") or []:
                name, _, code = str(cover).partition(":")
                if self.link(name, ops, "接口", spot):
                    self.link(code, ops[name]["codes"], f"接口 {name} 的返回码", spot)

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
            if card.get("risk") not in ("normal", "high"):
                self.bad("格式不对", f"{ident} 的 risk 要写 normal 或 high", spot, "涉及钱、权限、库存、并发、删除的写 high")
            if not card["behaviors"]:
                self.bad("没归属", f"{ident} 没有行为，没法先写失败的测试", spot, "给它行为，或者并进别的卡")
            if len(card["behaviors"]) > 12:
                self.project.remind(f"{ident} 有 {len(card['behaviors'])} 条行为，超过 12 条，考虑拆开")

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

    def check_owners(self, tasks, kinds):
        for field, (what, idents) in kinds.items():
            for ident in idents:
                owners = [t for t, card in tasks.items() if ident in card[field]]
                if not owners:
                    self.bad("没归属", f"{what} {ident} 没有任务负责", f"package/tasks/ 各卡的 {field}", "写进负责它的那张卡的表头")
                elif field == "behaviors" and len(owners) > 1:
                    self.bad("没归属", f"行为 {ident} 有两张卡：{'、'.join(owners)}", "package/tasks/", "只留一张卡负责")

    def check_coverage(self, in_scope, behaviors, pages, ops, journeys):
        spot, every = "package/acceptance.json", behaviors.values()
        for r in in_scope:
            if not any(r["id"] in (b.get("requirements") or []) for b in every):
                self.bad("没覆盖", f"需求 {r['id']} 没有行为：{r.get('text', '')[:40]}", spot, "加一条行为：一次操作，一个能读回的结果")
        for ident, page in pages.items():
            if not any(b.get("page") == ident and b.get("layer") == "e2e" for b in every):
                self.bad("没覆盖", f"页面 {ident} 没有 e2e 行为", spot, f'加一条 "layer":"e2e","page":"{ident}" 的行为')
            for state in page["states"]:
                if not any(b.get("page") == ident and b.get("state") == state and b.get("layer") == "a11y" for b in every):
                    self.bad("没覆盖", f"页面 {ident} 的状态“{state}”没有 a11y 行为", spot, f'加一条 "layer":"a11y","page":"{ident}","state":"{state}" 的行为')
        covered = {c for b in every for c in b.get("covers") or []}
        for name, op in ops.items():
            refusals = [c for c in op["codes"] if c[0] in "45"]
            if not any(f"{name}:{c}" in covered for c in op["codes"] if c[0] in "123"):
                self.bad("没覆盖", f"接口 {name} 没有成功的行为", spot, f'加一条行为，covers 写 "{name}:200" 这样的')
            if refusals and not any(f"{name}:{c}" in covered for c in refusals):
                self.bad("没覆盖", f"接口 {name} 没有被拒的行为（它会返回 {'、'.join(refusals)}）", spot, f'加一条行为，covers 写 "{name}:{refusals[0]}"')
            if not refusals:
                self.project.remind(f"接口 {name} 没写任何会返回的错误，真的不会失败吗")
        for ident, title in journeys.items():
            if not any(b.get("journey") == ident and (b.get("layer") == "e2e" or not pages) for b in every):
                self.bad("没覆盖", f"旅程 {ident} {title} 没有从头走到尾的 e2e", spot, f'加一条 "layer":"e2e","journey":"{ident}" 的行为')

    def check_8(self):
        self.text("START.md")
        for path in sorted(self.dir.rglob("*")):
            name = path.relative_to(self.dir).as_posix()
            if path.suffix in (".md", ".json", ".sql") and path.is_file() and not re.match(r"(guide|roles|tool)/|MANIFEST", name):
                for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if re.search(r"\bTODO\b|\bTBD\b|待定|待补|以后再说", line):
                        self.project.remind(f"像没写完：package/{name}:{number} {line.strip()[:40]}")

    def check(self, upto=8):
        for step in range(1, upto + 1):
            getattr(self, f"check_{step}")()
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
