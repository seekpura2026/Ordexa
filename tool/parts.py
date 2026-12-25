"""一样东西可以是一个文件，也可以是同名的目录（requirements.json 或 requirements/07.json…）。读进来合成一份，报错指到真正的文件和行。"""
from __future__ import annotations

import bisect
import json
import re

from base import TOOL, to_json
from trace import listed

SPLIT = ("decisions.json", "requirements.json", "acceptance.json", "design/api.json", "design/data.sql", "spec.md", "model.md")
TABLE = r'((?:"[^"]+"|\w+)(?:\.(?:"[^"]+"|\w+))?)'
CREATES = re.compile(r"create\s+(?:unlogged\s+)?table\s+(?:if\s+not\s+exists\s+)?" + TABLE, re.I)
BELONGS = re.compile(r"(?:alter\s+table|create\s+(?:unique\s+)?index\b.*?\son|create\s+(?:or\s+replace\s+)?(?:constraint\s+)?trigger\b.*?\son)\s+(?:if\s+exists\s+)?(?:only\s+)?" + TABLE, re.I | re.S)
REFERS = re.compile(r"\breferences\s+" + TABLE, re.I)
STATEMENT_END = re.compile(r"--[^\n]*|/\*.*?\*/|'(?:[^']|'')*'|\$(\w*)\$.*?\$\1\$|;", re.S)
MARK = re.compile(r"^-- ==== (.+\.sql) ====$", re.M)  # 合好的 data.sql 里，下面这些原来在哪个文件


def statements(sql):
    """把 SQL 切成一条条：[(前面的注释, 语句)]。字符串、注释和函数体里的分号不算。"""
    ends = [m.end() for m in STATEMENT_END.finditer(sql) if m.group() == ";"]
    out = []
    for start, end in zip([0, *ends], [*ends, len(sql)]):
        comment = re.match(r"(?:\s+|--[^\n]*|/\*.*?\*/)*", sql[start:end], re.S).end()
        if sql[start + comment:end]:
            out.append((sql[start:start + comment].strip(), sql[start + comment:end].strip()))
    return out


def number_of(part):
    """design/api/03.json → "03"。文件名前两位不是数字的，返回空。"""
    found = re.match(r"(\d\d)(?!\d)", part.rsplit("/", 1)[-1])
    return found.group(1) if found and "/" in part else ""


class Parts:
    """给 Package 用的那一半：找文件、合起来、说清在第几行。"""

    def parts(self, name):
        """这样东西由哪几个文件组成，按文件名的先后。"""
        if name not in SPLIT:
            return [name]
        if ("parts", name) not in self._read:
            stem, suffix = name.rsplit(".", 1)
            folder, single = self.dir / stem, (self.dir / name).is_file()
            inside = sorted(p for p in folder.iterdir() if not p.name.startswith(".")) if folder.is_dir() else []
            found = [f"{stem}/{p.name}" for p in inside if p.is_file() and p.suffix == "." + suffix]
            left = [f"package/{stem}/{p.name}" for p in inside if f"{stem}/{p.name}" not in found]
            if left:
                self.project.remind(f"{listed(left)} 没有读：{stem}/ 里只读 .{suffix} 文件，不读下一层目录")
            if found and single:
                self.bad("格式不对", f"{name} 和 {stem}/ 都有，不知道该信哪个", f"package/{name}，package/{stem}/（{'、'.join(f.rsplit('/', 1)[-1] for f in found[:20])}）",
                         f"{name} 还是模板就删掉它" if self.is_template(name) else f"只留一种：并进 {stem}/ 里的某个文件，或者去掉 {stem}/")
            self._read["parts", name] = found or [name]
        return self._read["parts", name]

    def split(self, name):
        return self.parts(name) != [name]

    def is_template(self, name):
        """还是 init 放的样子。搬成 00 的，和原来那份模板比；空的清单和没有公共表的 SQL 搬过去不改也对。"""
        if self.project.building:
            return False
        single = name
        if number_of(name):
            single = next((s for s in SPLIT if s.rsplit(".", 1)[0] == name.rsplit("/", 1)[0]), name)
            if single not in ("spec.md", "model.md", "design/api.json"):
                return False
        template, path = TOOL.parent / "templates" / single, self.dir / name
        return template.is_file() and path.is_file() and template.read_bytes() == path.read_bytes()

    def place(self, name):
        """给人看的位置：package/spec.md 或 package/spec/。"""
        return f"package/{name.rsplit('.', 1)[0]}/" if self.split(name) else f"package/{name}"

    def has(self, name):
        return self.split(name) or (self.dir / name).is_file()

    # ---- 在第几行 ----
    def raw(self, part):
        if ("raw", part) not in self._read:
            path = self.dir / part
            self._read["raw", part] = path.read_text(encoding="utf-8-sig", errors="replace") if path.is_file() else ""
        return self._read["raw", part]

    def line_at(self, part, offset):
        if ("breaks", part) not in self._read:
            self._read["breaks", part] = [m.start() for m in re.finditer("\n", self.raw(part))]
        return bisect.bisect_left(self._read["breaks", part], offset) + 1

    def spots(self, name):
        """{编号、接口名或表名: [(文件, 行), …]}，写了几次就有几个。"""
        if ("spots", name) not in self._read:
            out = {}
            for part in self.parts(name):
                pattern = CREATES if name.endswith(".sql") else re.compile(r'"(?:id|operationId)"\s*:\s*"([^"]+)"')
                for found in pattern.finditer(self.raw(part)) if name.endswith((".sql", ".json")) else ():
                    out.setdefault(found.group(1).replace('"', ""), []).append((part, self.line_at(part, found.start())))
            self._read["spots", name] = out
        return self._read["spots", name]

    def find(self, name, ident, nth=0):
        """(文件, 行)。找不到行就是 0。"""
        rows = self.spots(name).get(ident)
        if rows:
            return rows[min(nth, len(rows) - 1)]
        method, _, route = ident.partition(" ")
        for part in self.parts(name) if name == "design/api.json" and route else ():
            text = self.raw(part)
            at = text.find(json.dumps(route, ensure_ascii=False))
            inner = re.compile(r'"%s"\s*:' % re.escape(method.lower())).search(text, at) if at >= 0 else None
            if inner:
                return part, self.line_at(part, inner.start())
        return (name if not self.split(name) else name.rsplit(".", 1)[0] + "/"), 0

    def where(self, name, ident="", nth=0):
        if not ident:
            return self.place(name)
        part, line = self.find(name, ident, nth)
        return f"package/{part}" + (f":{line}" if line else "") + f" 的 {ident}"

    # ---- 合起来 ----
    def merge_api(self, pieces):
        """几份 OpenAPI 合成一份。重名的接口、内容不同的组件和顶层设置都拦。"""
        out, home, twice = {}, {}, []
        names = {p.rsplit("/", 1)[-1] for p, _ in pieces}

        def local(value):
            """指到旁边文件的 $ref（00.json#/components/…），合起来以后就在自己里面。"""
            if isinstance(value, dict):
                return {k: re.sub(r"^(?:\./)?([^/#]+)(?=#/)", lambda m: "" if m.group(1) in names else m.group(0), v) if k == "$ref" and isinstance(v, str) else local(v)
                        for k, v in value.items()}
            return [local(v) for v in value] if isinstance(value, list) else value

        def put(box, key, value, part, what):
            if key not in box:
                box[key], home[what] = value, part
            elif box[key] != value:
                self.bad("格式不对", f"{what} 在两个文件里都有，内容不一样", f"{self.spot_of(home[what], key)}，{self.spot_of(part, key)}", "只留一处；真是两样东西就换个名字")
            else:
                twice.append(f"{what}（{home[what]}、{part}）")

        for part, api in pieces:
            for key, value in local(api).items():
                if key == "paths":
                    for route, item in value.items():
                        for method, op in item.items():
                            if isinstance(op, dict) and number_of(part) and "operationId" in op:
                                op.setdefault("x-module", number_of(part))
                            if method in out.setdefault("paths", {}).get(route, {}) and "operationId" in (op if isinstance(op, dict) else {}):
                                self.bad("格式不对", f"接口 {method.upper()} {route} 在两个文件里都有",
                                         f"{self.spot_of(home[f'{route} 的 {method}'], op['operationId'])}，{self.spot_of(part, op['operationId'])}", "一个接口只归一个模块，去掉一处")
                            else:
                                put(out["paths"].setdefault(route, {}), method, op, part, f"{route} 的 {method}")
                elif key == "components" and isinstance(value, dict) and isinstance(out.get(key, {}), dict):
                    home.setdefault("最外层的 components", part)
                    for kind, entries in value.items():
                        for name, entry in entries.items() if isinstance(entries, dict) else ():
                            put(out.setdefault("components", {}).setdefault(kind, {}), name, entry, part, f"components/{kind}/{name}")
                elif key == "tags" and isinstance(value, list) and isinstance(out.get(key, []), list):
                    home.setdefault("最外层的 tags", part)
                    out["tags"] = out.get("tags", []) + [t for t in value if t not in out.get("tags", [])]
                elif key == "info":
                    out.setdefault(key, value)  # 标题和版本用第一份的
                else:
                    put(out, key, value, part, f"最外层的 {key}")
        twice = [t for t in twice if not t.startswith("最外层")]
        if twice:
            self.project.remind(f"写了两遍，内容一样，留一处就行：{listed(twice)}")
        return out

    # ---- 旅程 ----
    def read_journeys(self):
        if "journeys" not in self._read:
            out, home = {}, {}
            for part in self.parts("model.md"):
                self.text(part)
                for found in re.finditer(r"^###\s+(J-\d{2,})\s*(.*)$", self.raw(part), re.M):
                    ident, line = found.group(1), self.line_at(part, found.start())
                    if ident in home and home[ident][0] != part:
                        self.bad("格式不对", f"旅程 {ident} 在两个文件里都有", f"package/{home[ident][0]}:{home[ident][1]}，package/{part}:{line}", "后面那条换一个没用过的编号")
                    out[ident] = found.group(2)
                    home.setdefault(ident, (part, line))
            self._read["journeys"], self._read["spots", "model.md"] = out, {k: [v] for k, v in home.items()}
        return self._read["journeys"]

    # ---- 库表 ----
    def read_tables(self):
        """{表名: {internal, text, part, module}}。text 是建表语句，加上它的索引、触发器和后来的改动。"""
        name, out, rows, built, late = "design/data.sql", {}, [], set(), []
        self.text(name, need=self.has(name))
        for part in self.parts(name):
            module = number_of(part)
            for comment, text in statements(self.raw(part)):
                marks = MARK.findall(comment)
                module = number_of("/" + marks[-1]) if marks else module
                rows.append((part, module, comment, text))
        for part, module, comment, text in rows:
            found = CREATES.match(text)
            table = found.group(1).replace('"', "") if found else ""
            if table in out and out[table]["part"] != part:
                self.bad("格式不对", f"表 {table} 在两个文件里都建了", f"{self.where(name, table)}，{self.where(name, table, 1)}", "一张表只归一个模块，去掉一处")
            elif found:
                marks = set()  # 紧挨着建表语句的一两行
                for line in reversed(comment.split("\n")):
                    mark = re.match(r"\s*--\s*(internal|append):\s*\S", line)
                    if not mark:
                        break
                    marks.add(mark.group(1))
                out[table] = {"internal": "internal" in marks, "append": "append" in marks, "text": text, "part": part, "module": module}
        for part, _, _, text in rows:
            found = CREATES.match(text)
            built.add(found.group(1).replace('"', "") if found else "")
            wanted = [t.replace('"', "") for t in REFERS.findall(re.sub(r"--[^\n]*", "", text))]
            late += [f"{part} 用到 {t}（{out[t]['part']} 才建）" for t in wanted if t in out and t not in built and out[t]["part"] != part]
            found = BELONGS.match(text)
            if found and found.group(1).replace('"', "") in out:
                out[found.group(1).replace('"', "")]["text"] += "\n" + text
        if late:
            self.project.remind(f"按文件名的先后接起来执行，外键指到了后面才建的表，data.sql 会执行不了：{listed(late)}。把这条外键挪到后面那个文件里，用 alter table 加")
        return out

    def spot_of(self, part, key):
        found = re.search(r'"%s"' % re.escape(key), self.raw(part))
        return f"package/{part}" + (f":{self.line_at(part, found.start())}" if found else "")

    def merged(self):
        """成包时合成一份的：{文件名: 内容}。小包本来就是一份，没有要合的。"""
        return {name: make() for name, make in (("design/api.json", lambda: to_json(self.json("design/api.json"))), ("design/data.sql", self.merged_sql)) if self.split(name)}

    def merged_sql(self):
        """按文件名的先后接起来。最后一条忘了写分号的补上，不让它和下一个文件连成一句。"""
        out = []
        for part in self.parts("design/data.sql"):
            text = self.raw(part).strip()
            rows = statements(text)
            out.append(f"-- ==== {part.rsplit('/', 1)[-1]} ====\n\n{text}\n" + (";\n" if rows and not rows[-1][1].endswith(";") else ""))
        return "\n".join(out)
