"""对着字段查：页面写的字段对得上接口，角色两边一样，样例数据对得上表。"""
from __future__ import annotations

import difflib
import json
import re

from trace import MOST, cells, listed, tell

METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")


# ---- 接口的返回和请求 ----

BARE = {"title", "description", "default", "example", "examples", "deprecated", "readOnly", "writeOnly", "$comment", "nullable", "type", "required"}
SCALAR = {"string", "number", "integer", "boolean", "null"}


class Api:
    """在 api.json 的结构里按路径找字段。$ref、allOf、oneOf、数组、可空、additionalProperties 都跟进去。"""

    def __init__(self, api):
        self.api, self.ops, self.broken, self._open, self._asked = api, {}, set(), {}, {}
        for item in api.get("paths", {}).values():
            for method in METHODS:
                if item.get(method, {}).get("operationId"):
                    self.ops.setdefault(item[method]["operationId"], (method, item[method], item))

    def follow(self, value):
        """整个是一个 $ref 的（返回、请求体、参数），找到它指的那一份。"""
        for _ in range(20):
            if not (isinstance(value, dict) and isinstance(value.get("$ref"), str)):
                break
            value = self.pointer(value["$ref"])
        return value if isinstance(value, dict) else {}

    def pointer(self, ref):
        at = self.api if ref.startswith("#/") else None
        for key in ref[2:].split("/"):
            key = key.replace("~1", "/").replace("~0", "~")
            at = at.get(key) if isinstance(at, dict) else at[int(key)] if isinstance(at, list) and key.isdigit() and int(key) < len(at) else None
        if at is None:
            self.broken.add(ref)
        return at

    def flat(self, schema, seen=()):
        """把一层结构摊成几份：自己写的，加上 $ref、allOf、oneOf、anyOf 里的。None 是说不清的（没写结构、指到不存在的地方）。"""
        if not isinstance(schema, dict):
            return [None] if schema in (True, None) else []
        if id(schema) in seen:
            return []
        if id(schema) in self._open:
            return self._open[id(schema)]
        seen, out = (*seen, id(schema)), []
        inner = [s for k in ("allOf", "oneOf", "anyOf") if isinstance(schema.get(k), list) for s in schema[k]
                 if k != "allOf" or len(schema[k]) == 1 or not isinstance(s, dict) or not set(s) <= BARE]  # allOf 里只写了说明的那一份，不算说不清
        inner += [schema[k] for k in ("then", "else") if k in schema]
        if isinstance(schema.get("$ref"), str):
            inner.append(self.pointer(schema["$ref"]))
        for one in inner:
            out += self.flat(one, seen)
        kinds = schema.get("type") if isinstance(schema.get("type"), list) else [schema.get("type")]
        loose = {k for k in schema if not k.startswith("x-")} <= BARE and not all(isinstance(k, str) and k in SCALAR for k in kinds)
        if not loose:
            out.append(schema)
        else:
            out.append(None)
        if len(seen) == 1:
            self._open[id(schema)] = out
        return out

    def walk(self, nodes, segs):
        """沿着路径走：("yes"、"no"、"open", 停在的那一层有哪些字段)。open 是接口没写清，没法核对。"""
        for seg in segs:
            found, open_, names = [], False, set()
            for node in nodes:
                if node is None:
                    open_ = True
                    continue
                items = [node["items"]] if "items" in node else []
                items += node["prefixItems"] if isinstance(node.get("prefixItems"), list) else []
                if seg == "[]":
                    found += [x for s in items for x in self.flat(s)]
                    continue
                props = node.get("properties") if isinstance(node.get("properties"), dict) else {}
                names |= set(props)
                if seg in props:
                    found += self.flat(props[seg]) or [{}]
                    continue
                more = node.get("additionalProperties")
                patterns = node.get("patternProperties") if isinstance(node.get("patternProperties"), dict) else {}
                if more is True or more == {} or patterns:
                    return "yes", set()  # 写明了什么键都可以有
                if isinstance(more, dict):
                    found += self.flat(more) or [{}]
                elif items:  # 忘了写 []
                    inside, more_names = self.step(items, seg)
                    found, names = found + inside, names | more_names
            if not found:
                return ("open" if open_ else "no"), names
            nodes = found
        return "yes", set()

    def step(self, items, seg):
        nodes = [x for s in items for x in self.flat(s) if x]
        props = [n["properties"] for n in nodes if isinstance(n.get("properties"), dict)]
        return [x for p in props if seg in p for x in self.flat(p[seg]) or [{}]], {k for p in props for k in p}

    def bodies(self, holder):
        """返回或请求体里的结构。不是 JSON 的（下载的文件）说不清。"""
        content = holder.get("content") if isinstance(holder.get("content"), dict) else {}
        out = []
        for kind, media in content.items():
            known = isinstance(media, dict) and "schema" in media and re.search(r"json|form|\*/\*", kind)
            out += self.flat(media["schema"]) if known else [None]
        return out

    def response(self, name):
        """(成功的返回, 报错的返回)。"""
        good, bad = [], []
        for code, answer in self.ops[name][1].get("responses", {}).items():
            nodes = self.bodies(self.follow(answer))
            if code[:1] in "45d":
                bad += nodes
            elif code not in ("204", "205", "304"):
                good += nodes or [None]
        return good, bad

    def request(self, name):
        _, op, item = self.ops[name]
        given = [p for box in (item, op) if isinstance(box.get("parameters"), list) for p in box["parameters"]]
        params = {p["name"]: p.get("schema", {}) for p in map(self.follow, given) if isinstance(p.get("name"), str)}
        return self.bodies(self.follow(op.get("requestBody"))) + ([{"properties": params}] if params else [])

    def ask(self, name, segs, side):
        """side："response" 或 "request"。返回 ("yes"、"no"、"open"、"shape", 那一层有的字段)。shape：字段有，[] 写得不对。"""
        key = name, tuple(segs), side
        if key not in self._asked:
            self._asked[key] = self.look(name, list(segs), side)
        return self._asked[key]

    def look(self, name, segs, side):
        good, bad = self.response(name) if side == "response" else (self.request(name), [])
        got, names = self.walk(good, segs)
        if got == "yes" or self.walk(bad, segs)[0] == "yes":
            return "yes", set()
        for inner in self.wrapped(good):  # 分页、data 这样包着一层的，不写那一层也认
            if self.walk(inner, segs)[0] == "yes" or segs[0] == "[]" and self.walk(inner, segs[1:])[0] == "yes":
                return "yes", set()
        if "[]" in segs and any(s != "[]" for s in segs):
            plain = [s for s in segs if s != "[]"]
            if any(self.walk(nodes, plain)[0] == "yes" for nodes in (good, *self.wrapped(good))):
                return "shape", set()
        return ("open" if got == "open" or not good and side == "request" else "no"), names

    def bare(self, name, segs):
        """报错的返回里走到哪一层就没写字段了，比如 details 只写了 {"type": "object"}：那一层的路径。不是这么回事就是空的。"""
        good, bad = self.response(name)
        for cut in range(1, len(segs)):
            if self.walk(bad, segs[:cut])[0] == "yes" and self.walk(bad, segs[:cut + 1])[0] == "open" and self.walk(good, segs[:cut])[0] != "yes":
                return ".".join(segs[:cut]).replace(".[]", "[]")
        return ""

    def wrapped(self, nodes):
        out = []
        for node in nodes:
            for key, value in (node or {}).get("properties", {}).items() if isinstance((node or {}).get("properties"), dict) else ():
                inner = self.flat(value)
                if key in ("data", "result", "payload", "page") or any(x and "items" in x for x in inner):
                    out.append(inner + [y for x in inner if x and "items" in x for y in self.flat(x["items"])])
        return out


# ---- 页面文件 ----

WORD = r"[^\W\d][\w$]*"
PATH = re.compile(rf"(?:\[\]\.)?{WORD}(?:\[\d*\])*(?:\.{WORD}(?:\[\d*\])*)*")
DOTTED = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\[\d*\])*(?:\.[A-Za-z_$][A-Za-z0-9_$]*(?:\[\d*\])*)+|[A-Za-z_$][A-Za-z0-9_$]*(?:\[\d*\])+")
FILES = re.compile(r"\.(tsx?|jsx?|mjs|json|md|sql|html|css|csv|pdf|xlsx?)$")
HOW = "写成 `操作名.路径`，数组写 []，如 `getRequest.lines[].itemName`；同一格的几个字段分开写，后面的可以省掉操作名"


def body_rows(text):
    """页面正文里要看的行：[(行号, 哪一种, 那一行, {列名: 格} 或 None)]。哪一种：fields、form、actions、states。"""
    out, stack, header, fence, inside = [], [], None, False, 0
    lines = text.split("\n")
    if lines and lines[0].strip() == "---":
        inside = next((k for k in range(1, len(lines)) if lines[k].strip() == "---"), 0) + 1
    for number, line in enumerate(lines[inside:], inside + 1):
        if re.match(r"\s*(```|~~~)", line):
            fence = not fence
        title = None if fence else re.match(r"\s{0,3}(#{1,6})\s+(.*)", line)
        if title:
            deep, name = len(title.group(1)), title.group(2)
            stack = [x for x in stack if x[0] < deep]
            kind = "form" if "表单" in name else "fields" if "字段" in name else "actions" if "动作" in name or "操作" in name else stack[-1][1] if stack and stack[-1][1] else "states" if "状态" in name else ""
            stack.append((deep, kind))
            header = None
            continue
        if not stack or not stack[-1][1] or not line.strip():
            header = None
            continue
        if fence or re.match(r"\s*(```|~~~)", line):
            continue
        row = None
        if "|" not in line:
            header = None
        else:
            got = cells(line)
            if header is None:
                header = got
                continue
            if all(re.fullmatch(r":?-+:?", c) for c in got if c) and any(got):
                continue
            row = dict(zip(header, got))
        out.append((number, stack[-1][1], line, row))
    return out


def pieces(cell):
    """一格里的写法：[(写法, 是不是反引号里的)]。没有反引号就从字里找带点的。"""
    quoted = re.findall(r"`([^`]+)`", cell)
    if not quoted:
        return [(m.group(), False) for m in DOTTED.finditer(cell)]
    out = []
    for text in quoted:
        several = re.fullmatch(r"(.*)\{([^{}]+)\}(.*)", text)
        text = " ".join(several.group(1) + x.strip() + several.group(3) for x in several.group(2).split(",")) if several else text
        out += [(t, True) for t in ([text] if text.startswith("/") else re.split(r"[\s、，,/+&＋–—~→]+", text)) if t]
    return out


def split_path(token):
    return [s for s in re.split(r"\.|(\[)\d*\]", token) if s for s in (["[]"] if s == "[" else [s])]


class Fields:
    """一页一页对。拿不准的放进 unsure，最后合成几条提醒。"""

    def __init__(self, pack):
        self.pack, self.api = pack, Api(pack.api())
        self.wrong, self.unsure, self.vague, self.shape, self.guests, self.empty = [], [], set(), [], [], []

    def run(self):
        for ident, page in self.pack.pages().items():
            self.page, self.known = page, [o for o in page["operations"] if o in self.api.ops]
            self.file, self.seen, carry, last = f"design/pages/{ident}.md", 0, {}, ""
            for number, kind, line, row in body_rows((self.pack.dir / self.file).read_text(encoding="utf-8-sig", errors="replace")):
                self.spot = f"package/{self.file}:{number}"
                self.prior = None
                if kind == "states":
                    self.quoted(row.values() if row else [line])
                    continue
                column = next((c for c in row if re.search("来自|来源|接口|提交", c)), None) if row and kind != "actions" else None
                for name, cell in row.items() if row else [("", line)]:
                    strict = name == column and column is not None
                    found = pieces(cell)
                    before = self.seen
                    for token, quoted in found:
                        carry[kind] = self.token(token, quoted, kind, strict, carry.get(kind))
                    if strict and self.seen == before and re.search(r"`[^`]*[A-Za-z][^`]*`", cell):
                        self.unsure.append(f"{self.spot} 的 {cell[:40]}")
            if self.known and not self.seen:
                self.empty.append(ident)
        self.report()

    def quoted(self, cells):
        """“状态”一节的原话里带的数、名字：只认写全了的 操作名.路径，别的字不看，也不算这页写过字段。"""
        before = self.seen
        for token, _ in (p for cell in cells for p in pieces(cell)):
            segs = split_path(token) if PATH.fullmatch(token) else []
            if len(segs) > 1 and segs[0] in self.api.ops:
                self.token(token, True, "states", False, None)
        self.seen = before

    def token(self, token, quoted, kind, strict, carry):
        """看一个写法，返回后面省掉操作名时沿用的接口。"""
        token = re.sub(r"^(\w+):\d{3}(?=\.|$)", r"\1", token)
        if not PATH.fullmatch(token):
            return carry
        segs = split_path(token)
        if segs[0] in self.api.ops:
            if segs[0] not in self.page["operations"]:
                self.guests.append(f"{self.spot} 的 {segs[0]}")
            if len(segs) > 1:
                self.explicit(segs[0], segs[1:], token, kind)
            else:
                self.seen += strict
            return segs[0]
        marked = "[]" in segs and quoted
        if FILES.search(token) or not (marked or strict and (quoted or carry)):
            return carry
        self.short(segs, token, kind, carry, marked, strict)
        return carry

    def sides(self, op, segs, kind):
        """这一种地方该在哪边找：[(哪边, 结果, 有的字段)]，合适的在前。"""
        order = {"fields": ("response", "request"), "form": ("request", "response"), "actions": ("response", "request"), "states": ("response", "request")}[kind]
        return [(side, *self.api.ask(op, segs, side)) for side in order]

    def explicit(self, op, segs, token, kind):
        self.seen += 1
        self.prior = segs
        if FILES.search(token) and segs[-1] in ("ts", "tsx", "js", "json", "md"):
            return
        first, second = self.sides(op, segs, kind)
        if first[1] in ("yes", "shape"):
            if first[1] == "shape":
                self.shape.append(f"{self.spot} 的 {token}")
        elif second[1] in ("yes", "shape") and (kind in ("actions", "states") or kind == "form" and self.api.ops[op][0] in ("get", "head")):
            pass
        elif second[1] in ("yes", "shape") and kind == "fields":
            self.unsure.append(f"{self.spot} 的 {token}（只在请求里有，返回里没有；是要填的就写到“表单”一节）")
        elif "open" in (first[1], second[1] if kind == "actions" else ""):
            self.vague.add(op)
        else:
            where = "请求" if kind == "form" else "返回" if kind in ("fields", "states") else "返回和请求"
            self.missing(token, op, where, segs, first[2] | (second[2] if kind == "actions" else set()))

    def missing(self, token, op, where, segs, names):
        bare = "" if where == "请求" else self.api.bare(op, segs)
        if bare:
            self.wrong.append((f"{token}：接口 {op} 报错的返回里有 {bare}，可没写它有哪些字段，没法核对。在 design/api.json 这个接口报错的返回里，把 {bare} 的字段一个个写出来", self.spot))
            return
        want = [s for s in segs if s != "[]"][-1]
        near = difflib.get_close_matches(want, sorted(names), 3, 0.5)
        shown = near + [n for n in sorted(names) if n not in near]
        self.wrong.append((f"{token}：接口 {op} 的{where}里没有它" + (f"，那一层有 {'、'.join(shown[:8])}{'…' if len(shown) > 8 else ''}" if shown else ""), self.spot))

    def short(self, segs, token, kind, carry, marked, strict):
        """没写操作名：沿用上一个；上一个里没有，再看这一页的别的接口。"""
        names = ([carry] if carry else []) + [o for o in self.known if o != carry]
        prior = [self.prior[:cut] + segs for cut in range(len(self.prior or []), -1, -1)] if self.prior else [segs]  # 和前一个字段同在一层的也认
        first = set()  # 最该在的那个接口、最该在的那一边，各种走法的结果
        for op in names:
            for way in prior if op == carry else [segs]:
                for at, (_, result, _) in enumerate(self.sides(op, way, kind)):
                    if result in ("yes", "shape"):
                        if op != carry and carry:
                            self.unsure.append(f"{self.spot} 的 {token}（沿用上一个是 {carry}，可它在 {op} 里，写上操作名）")
                        self.prior, self.seen = way if op == carry else self.prior, self.seen + 1
                        return
                    first |= {result} if op == names[0] and at == 0 else set()
        head = any(self.api.ask(op, segs[:1], side)[0] == "yes" for op in names[:1] for side in ("response", "request"))
        if not strict and not head:
            return  # 别的列里带 [] 的字，不一定说的是接口
        self.seen += 1
        if not names:
            self.unsure.append(f"{self.spot} 的 {token}（前面没有写过是哪个接口）")
            return
        if "open" in first:
            self.vague.add(names[0])
            return
        inside = self.sides(names[0], segs, kind)[0][2]
        typo = "." in token and difflib.get_close_matches(segs[0], self.api.ops, 1, 0.8)
        if typo:
            self.wrong.append((f"{token}：没有 {segs[0]} 这个接口，像是 {typo[0]}", self.spot))
        elif marked or head:
            self.missing(token, names[0], "请求" if kind == "form" else "返回", segs, inside)
        else:
            self.unsure.append(f"{self.spot} 的 {token}")

    def report(self):
        tell(self.pack, "断链", self.wrong, "改成 api.json 里真有的字段；接口确实该有，就在 design/api.json 里补上。" + HOW)
        say = self.pack.project.remind
        if self.shape:
            say(f"字段有，可接口里那一层不是数组，去掉 []：{listed(self.shape)}")
        if self.unsure:
            say(f"这些字段认不出是接口的哪一个，没有核对：{listed(self.unsure)}。{HOW}")
        if self.vague:
            say(f"这些接口没写清返回或请求的结构，页面的字段没法核对：{listed(sorted(self.vague))}。在 design/api.json 里写上 schema")
        if self.guests:
            say(f"页面用了这些接口，表头的 operations 里没写：{listed(self.guests)}")
        if self.empty:
            say(f"这些页面有接口，可没找到写明来自哪个接口的字段，没有核对：{listed(self.empty)}。在“字段”表的“来自”一列{HOW}")
        if self.api.broken:
            say(f"design/api.json 里这些 $ref 指到了不存在的地方：{listed(sorted(self.api.broken))}")


def check_fields(pack):
    """第 6 步。"""
    if pack.pages():
        Fields(pack).run()


# ---- 角色 ----

EVERYONE = {"公开", "所有人", "任何人", "全部", "全部角色", "所有角色", "登录用户", "已登录", "所有登录用户"}


def names_in(value):
    return [r.strip() for r in re.split(r"[、,，/；;]", value) if r.strip()]


def who_may(pack):
    """照 x-roles：({角色: 能调的接口}, 人能调的全部接口)。没登录的只能调公开的，写着“登录用户”这类的谁登录了都能调。"""
    ops = {name: {r for key in op["roles"] for r in names_in(key)} for name, op in pack.operations().items() if op["roles"] and op["caller"] != "worker"}
    named = list(dict.fromkeys(r for name in ops for key in pack.operations()[name]["roles"] for r in names_in(key) if r not in EVERYONE))
    return {who: [n for n, allow in ops.items() if who in allow or allow & EVERYONE] for who in named}, ops


def check_roles(pack):
    """第 6 步。页面给谁用，它用到的接口就要让谁调；某个动作只给几个角色的，看“动作”表的“谁看得见”。"""
    ops, pages = pack.operations(), pack.pages()
    if not pages:
        return
    allow = {name: {r for key in op["roles"] or {} for r in names_in(key)} for name, op in ops.items()}
    every = {r for roles in allow.values() for r in roles} | {r for p in pages.values() for v in p["roles"] for r in names_in(v)}
    every -= EVERYONE
    wrong, unsure, used = [], [], {}
    for ident, page in pages.items():
        path = f"design/pages/{ident}.md"
        text = (pack.dir / path).read_text(encoding="utf-8-sig", errors="replace")
        roles = [r for v in page["roles"] for r in names_in(v)]
        spot = next((f"package/{path}:{k}" for k, line in enumerate(text.split("\n"), 1) if line.startswith("roles:")), f"package/{path}")
        only, seen_by = action_roles(text, every, ops), set(roles) & EVERYONE
        for name in [o for o in page["operations"] if o in ops]:
            used.setdefault(name, set()).update(every if seen_by - {"公开"} else roles)
            if not allow[name] or allow[name] & EVERYONE:
                if "公开" in roles and allow[name] and "公开" not in allow[name]:
                    unsure.append(f"{ident} 不登录就能看，可 {name} 要登录")
                continue
            limited = only.get(name)
            if limited:
                wrong += [(f"{ident} 的“动作”说 {name} 给 {r} 用，可接口的 x-roles 里没有 {r}（有 {'、'.join(sorted(allow[name]))}）", at) for r, at in sorted(limited.items()) if r not in allow[name]]
                continue
            lost = [r for r in roles if r not in allow[name] and r not in EVERYONE]
            if seen_by:
                unsure.append(f"{ident} 写给 {'、'.join(sorted(seen_by))}，可 {name} 只让 {'、'.join(sorted(allow[name]))} 调")
            elif lost and (ops[name]["method"] in ("get", "head") or len(lost) == len(roles)):
                wrong += [(f"{ident} 给 {r} 用，可它用的接口 {name} 的 x-roles 里没有 {r}（有 {'、'.join(sorted(allow[name]))}）", spot) for r in lost]
            elif lost:
                unsure.append(f"{ident} 的 {name} 不让 {'、'.join(lost)} 调，“动作”表里也没写谁看得见")
    tell(pack, "断链", wrong, "该给他用，就在 design/api.json 这个接口的 x-roles 里加上；不该，就改页面的 roles，或者在“动作”表这个接口那一行的“谁看得见”写清只给谁")
    if unsure:
        pack.project.remind(f"页面和接口的角色对不上，拿不准谁对：{listed(unsure)}")
    bare = [name for name, op in ops.items() if op["roles"] is None and op["caller"] == "page"]
    if bare:
        pack.project.remind(f"这些接口没写 x-roles（谁能调、看得到哪几条），权限没法核对：{listed(bare)}")
    idle = [f"{name} 的 {r}" for name, op in ops.items() if op["caller"] == "page" and name in used for r in sorted(allow[name] - EVERYONE - used[name])]
    if idle:
        pack.project.remind(f"接口让这些角色调，可没有哪一页给他用：{listed(idle)}")


def action_roles(text, every, ops):
    """{接口: {角色: 在哪}}，只有“谁看得见”那一格点了名的才有。几行都用同一个接口的合在一起；有一行没点名，就不算只给几个人。"""
    out, open_, last, path = {}, set(), None, re.search(r"^id:\s*(\S+)", text, re.M)
    for number, kind, line, row in body_rows(text):
        who = next((c for c in row if "谁" in c or "角色" in c), None) if row and kind == "actions" else None
        if who is None:
            continue
        cell = row[who]
        if not cell.startswith("同上"):
            rest = cell
            last = set()
            for role in sorted(every, key=len, reverse=True):  # 先认长的，免得“仓库主管”也算成“主管”
                if role in rest:
                    rest = rest.replace(role, " ")
                    last.add(role)
            if re.search(r"除.{0,4}(外|以外|之外)|不是|以外|看不见|看不到|不可见|" + "|".join(EVERYONE), cell):
                last = set()
        for name in {n for n in re.findall(r"[A-Za-z_]\w*", line) if n in ops}:
            if last:
                for role in last:
                    out.setdefault(name, {}).setdefault(role, f"package/design/pages/{path.group(1) if path else ''}.md:{number}")
            else:
                open_.add(name)
    return {name: roles for name, roles in out.items() if name not in open_}


# ---- 样例数据 ----

CONSTRAINT = re.compile(r"(constraint|primary|foreign|unique|check|exclude|period)\b", re.I)
PIECE = re.compile(r"'(?:[^']|'')*'|\"[^\"]*\"|--[^\n]*|/\*.*?\*/|[(),\[\]]", re.S)
STATUS = re.compile(r"(^|_)(status|state|stage|phase)$|状态$", re.I)


def split_top(body):
    """按最外层的逗号切开；引号、括号、注释里的不算。"""
    out, depth, start = [], 0, 0
    for m in PIECE.finditer(body):
        if m.group() in "([":
            depth += 1
        elif m.group() in ")]":
            depth -= 1
        elif m.group() == "," and depth == 0:
            out.append(body[start:m.start()])
            start = m.end()
    return [*out, body[start:]]


def without_notes(sql):
    return re.sub(r"'(?:[^']|'')*'|--[^\n]*|/\*.*?\*/", lambda m: m.group() if m.group()[0] == "'" else " ", sql, flags=re.S)


def folded(name):
    """没加引号的名字，数据库当小写看。"""
    return name.strip('"') if name.startswith('"') else name.lower()


def shape_of(sql, enums):
    """建表语句 → (列, {状态列: [能取的值]})。写法读不懂的，列是 None。"""
    sql = without_notes(sql)
    head = re.match(r"create\s[^(]*?table[^(]*\(", sql, re.I)
    if not head or re.search(r"\b(as|of|inherits|partition\s+of)\b[^(]*\($", head.group(), re.I):
        return None, {}
    depth, end = 1, len(sql)
    for m in PIECE.finditer(sql, head.end()):
        depth += (m.group() == "(") - (m.group() == ")")
        if depth == 0:
            end = m.start()
            break
    parts, columns, states = [p.strip() for p in split_top(sql[head.end():end])], [], {}
    if any(re.match(r"like\b", p, re.I) for p in parts) or re.match(r"\)\s*inherits\b", sql[end:], re.I):
        return None, {}
    more = [(m.group(1), m.group(2)) for m in re.finditer(r'\badd\s+(?:column\s+)?(?:if\s+not\s+exists\s+)?("[^"]+"|\w+)\s+([^,;]*)', sql[end:], re.I)]
    for name, rest in [(m.group(1), m.group(2)) for m in (re.match(r'("[^"]+"|\w+)\s*(.*)', p, re.S) for p in parts) if m] + more:
        if CONSTRAINT.match(name):
            continue
        columns.append(folded(name))
        kind = re.match(r'(?:\w+\.)?("[^"]+"|\w+)', rest)
        if STATUS.search(columns[-1]) and kind and folded(kind.group(1)) in enums:
            states[columns[-1]] = enums[folded(kind.group(1))]
    for old, new in re.findall(r'\brename\s+(?:column\s+)?("[^"]+"|\w+)\s+to\s+("[^"]+"|\w+)', sql[end:], re.I):
        columns = [folded(new) if c == folded(old) else c for c in columns]
    for name in [c for c in columns if STATUS.search(c)]:
        found = re.search(r'(?<!\w)"?%s"?(?:::\w+)?\s*(?:in\s*\(|=\s*any\s*\(\s*(?:array\s*\[)?)((?:\s*\'(?:[^\']|\'\')*\'(?:::\w+)?\s*,?)+)' % re.escape(name), sql, re.I)
        if found:
            states[name] = [v.replace("''", "'") for v in re.findall(r"'((?:[^']|'')*)'", found.group(1))]
    return columns, states


def check_examples(pack):
    """第 7 步。examples/ 一张表一个 JSON：文件名是表名，字段是列名，有状态的每个状态至少一条。"""
    folder = pack.dir / "examples"
    files = sorted(p for p in folder.glob("*.json") if not p.name.startswith(".")) if folder.is_dir() else []
    if not files or not (pack.tables() or any(op["reads"] or op["writes"] for op in pack.operations().values())):
        return  # 没有库、接口也没提到表的，样例想叫什么就叫什么
    sql = without_notes(pack.text("design/data.sql", need=False))
    enums = {folded(name): re.findall(r"'((?:[^']|'')*)'", values) for name, values in re.findall(r'create\s+type\s+(?:\w+\.)?("[^"]+"|\w+)\s+as\s+enum\s*\(([^)]*)\)', sql, re.I)}
    tables = {}
    for name, table in pack.tables().items():
        tables[name.lower()] = tables[name.rsplit(".", 1)[-1].lower()] = name, table["text"]
    wrong, shapeless, vague, missing, strange, seen = [], [], [], [], [], set()
    for path in files:
        spot = f"package/examples/{path.name}"
        if path.stem.lower() not in tables:
            near = difflib.get_close_matches(path.stem.lower(), tables, 1, 0.6)
            wrong.append((f"没有 {path.stem} 这张表" + (f"，像是 {tables[near[0]][0]}" if near else ""), spot))
            continue
        name, text = tables[path.stem.lower()]
        seen.add(name)
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        try:
            rows = json.loads(raw)
        except (ValueError, RecursionError) as error:
            shapeless.append((f"{path.name} 读不出来：{error}", spot))
            continue
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            shapeless.append((f"{path.name} 最外层应该是数组，里面一条数据一个对象", spot))
            continue
        columns, states = shape_of(text, enums)
        if columns is None:
            vague.append(name)
            continue
        low = {c.lower() for c in columns}
        for key in dict.fromkeys(k for r in rows for k in r):
            if key.lower() not in low and not key.startswith(("_", "$")):
                found = re.search(r'"%s"\s*:' % re.escape(json.dumps(key, ensure_ascii=False)[1:-1]), raw)
                line = f":{raw.count(chr(10), 0, found.start()) + 1}" if found else ""
                near = [c for c in columns for m in difflib.get_close_matches(key.lower().replace("_", ""), [x.lower().replace("_", "") for x in columns], 1, 0.5) if c.lower().replace("_", "") == m]
                wrong.append((f"表 {name} 没有 {key} 这一列" + (f"，像是 {near[0]}" if near else f"，它有 {'、'.join(columns[:8])}{'…' if len(columns) > 8 else ''}"), spot + line))
        for column, values in states.items():
            have = {str(v) for r in rows for k, v in r.items() if k.lower() == column.lower() and v is not None}
            missing += [f"{name}.{column} 缺 {'、'.join(v for v in values if v not in have)}"] if set(values) - have else []
            strange += [f"{name}.{column} 写了 {v}" for v in sorted(have - set(values))]
    for name, table in pack.tables().items():
        if name not in seen and shape_of(table["text"], enums)[1]:
            missing.append(f"{name} 一条都没有")
    tell(pack, "格式不对", shapeless, '一张表一个 JSON：[{"列名": "值"}, …]')
    tell(pack, "断链", wrong, "文件名写表名，字段写 design/data.sql 里的列名")
    if missing:
        pack.project.remind(f"样例数据每个状态至少要一条：{listed(missing)}")
    if strange:
        pack.project.remind(f"样例里的状态不在表允许的值里，灌进去会出错：{listed(strange)}")
    if vague:
        pack.project.remind(f"这些表的列读不出来（建表时照抄了别的表），样例没有核对：{listed(vague)}")
