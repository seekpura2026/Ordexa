#!/usr/bin/env python3
"""冒充 Playwright：读几行一条的小测试，写出它那种 JSON 报告，附上 axe、page、rules 和截图。不开浏览器。

一行一条：标题 | 断言（Python，能用 app 这个模块） | 网址 状态1,状态2 | 页面返回的状态码（不写就是 200；本来就该这样的写 404 声明过） | 测试替手机答的
宽度读 ORDEXA_SIZES。考试文件里写的是 TypeScript：认出那几条小测试，照好的工具该有的结果写，顺便看它引的助手在不在。
"""
import base64
import json
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, "src")
SIZES = [re.sub(r"x\d+", "", s) for s in (os.environ.get("ORDEXA_SIZES") or "390,768,1280").split(",")]
SITE = "http://127.0.0.1:" + os.environ["E2E_PORT"]


def attach(name, value):
    data = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
    return {"name": name, "contentType": "application/json", "body": base64.b64encode(data).decode()}


def seen(state, url, code="200", stop=(), violations=()):
    """checkState 走一次附上的东西。"""
    return [attach("page", {"state": state, "url": url, "status": int(code.split()[0]), **({"expected": True} if " " in code else {})}),
            attach("axe", {"state": state, "url": url, "testEngine": {"name": "axe-core"}, "passes": [{"id": "x"}], "violations": list(violations), "incomplete": []}),
            *(attach("shot-" + s, b"jpeg") for s in SIZES),
            attach("rules", {"state": state, "url": url, "widths": {s: {"stop": list(stop), "note": []} for s in SIZES}, "stop": [], "note": []})]


def spec(title, status, message="", attachments=(), tries=1, phone=""):
    result = {"status": status, "errors": [{"message": message}] if message else [], "attachments": list(attachments)}
    return {"title": title, "tests": [{"expectedStatus": "skipped" if status == "skipped" else "passed", "status": "flaky" if tries > 1 else "", "annotations": [{"type": "测试替手机答的", "description": phone}] if phone else [], "results": [result] * tries}]}


WRONG = "Error: expect(received).toBe(expected)\n\nExpected: true"


def exam(path, text):
    for helper in re.findall(r"from '(\.[^']+)'", text):
        if not (path.parent / (helper + ".ts")).resolve().is_file():
            return [], [{"message": f"Cannot find module '{helper}'"}]
    out = [spec("B-9901 会过", "passed"), spec("B-9902 会失败", "failed", WRONG), spec("B-9903 跳过", "skipped"), spec("B-9904 重试才过", "passed", tries=2)]
    url = re.search(r"goto\(`(.*?)\$\{n\}`", text)
    for ident in re.findall(r"\['(B-99\d\d)', own", text):
        good, bad = (url.group(1) + str(n) for n in (1, 2))
        nameless = [{"id": "button-name", "help": "x", "nodes": [1]}] if ident < "B-9950" else []
        leaked = [{"rule": "raw-id", "element": "p", "text": "undefined", "why": "x"}] if ident >= "B-9950" else []
        out += [spec(f"{ident}-1 助手", "passed", "", seen("没毛病", good)), spec(f"{ident}-2 助手", "failed", WRONG, [*seen("有毛病", bad, stop=leaked, violations=nameless), attach("ordexa-rules", ["button-name"])])]
    return out, []


def run(path):
    text = path.read_text(encoding="utf-8")
    if "B-9901" in text:
        return exam(path, text)
    out = []
    for line in text.splitlines():
        if "|" not in line:
            continue
        title, code, where, answer, phone = ([x.strip() for x in line.split("|")] + ["", "", ""])[:5]
        url, _, states = where.partition(" ")
        shots = [a for s in states.split(",") if s for a in seen(s, SITE + url, answer or "200")]
        try:
            import app
            ok, why = bool(eval(code, {"app": app, "os": os, "sizes": SIZES})), WRONG
        except Exception as error:
            ok, why = False, f"{type(error).__name__}: {error}"
        out.append(spec(title, "passed" if ok else "failed", "" if ok else why, shots, phone=phone))
    return out, []


found, errors, bad = [], [], 0
for pattern in [a for a in sys.argv[1:] if not a.startswith("--")]:
    name = re.sub(r"\\(.)", r"\1", pattern.rstrip("$"))
    specs, more = run(Path(name))
    found.append({"title": name, "specs": specs})
    errors += more
    bad = bad or bool(more) or any(r["status"] == "failed" for s in specs for r in s["tests"][0]["results"])
Path(os.environ["PLAYWRIGHT_JSON_OUTPUT_FILE"]).write_text(json.dumps({"suites": found, "errors": errors}, ensure_ascii=False), encoding="utf-8")
sys.exit(1 if bad else 0)
