"""卡、页面、规格、模型里写着 package/… 的文件，成包以后要真有。光写文件名的、package/ 以外的代码文件不查。"""
from __future__ import annotations

import fnmatch
import re

from base import TOOL
from trace import tell

START = re.compile(r"(?<![A-Za-z0-9_./@>〕}-])(?:\./)?package/")
WORD = re.compile(r"[^\s`'\"“”‘’「」《》()（）|，。、；：！？,;:!?#]*")
BLANK = re.compile(r"[<>{}〔〕$…]|\.\.\.|(?<![A-Za-z])(?:xx+|XX+)(?![A-Za-z])")  # T-xx.md、<模块号>.md 这种是样子，不是哪一个文件
MERGED = re.compile(r"design/(?:api|data)(?:/|$)")


def packed(pack):
    """成包以后 package/ 里有哪些文件。施工方直接看目录；出包时照 release.pack 会放的算。"""
    import lines
    from release import SKIP, page_helpers, starter_leaves_out

    def inside(folder, leaves_out=SKIP.__contains__):
        for path in folder.iterdir() if folder.is_dir() else ():
            if leaves_out(path.name):
                continue
            if path.is_dir():
                yield from (f"{path.name}/{name}" for name in inside(path, leaves_out))
            else:
                yield path.name
    names = set(inside(pack.dir))
    if pack.project.building:
        return names
    for name in ("design/api.json", "design/data.sql"):
        if pack.split(name):
            names = {n for n in names if not n.startswith(name.rsplit(".", 1)[0] + "/")} | {name}
    skill = TOOL.parent
    for put, folder in (("tool", TOOL), ("guide", skill / "guides/build"), ("roles", skill / "roles")):
        names |= {f"{put}/{p.name}" for p in folder.glob("*") if p.is_file() and p.name not in SKIP}
    names |= {f"sources/{n}" for n in inside(pack.project.root / "sources")}
    for place, starter in pack.starters().items():
        names |= {f"starter/{n}" if place == "." else f"starter/{place}/{n}" for n in (*inside(skill / "starters" / starter, starter_leaves_out), "README.md")}
    names = {n for n in names if n != "START.md" and not n.startswith("lines/")}
    return names | {"MANIFEST.json", *page_helpers(pack), *lines.of(pack).names()}


def exists(rest, word, names, folders):
    """rest 是 package/ 后面的整行，word 是其中像路径的那一段。拿不准的当有。"""
    folder, word = word.endswith("/"), word.rstrip("./")
    if not word or BLANK.search(word) or word in names or word in folders:
        return True
    # 文件名后面紧跟着别的字：spec.md里、spec.md/model.md；文件名里有空格、括号的也在这里认
    if any(rest.startswith(n) and not re.match(r"[A-Za-z0-9_-]|\.[A-Za-z0-9]", rest[len(n):]) for n in names):
        return True
    if re.search(r"[*?\[]", word):
        return any(fnmatch.fnmatchcase(n, word) for n in names)
    above, _, last = word.rpartition("/")
    if re.search(r"\.[A-Za-z0-9]+", last):
        return False
    if not folder and any(n.startswith(word + ".") for n in names):
        return True  # 省了后缀：tasks/T-03
    ascii_part = re.match(r"[\x00-\x7f]*", last).group()
    return last != ascii_part and (f"{above}/{ascii_part}".strip("/") in folders | {""})  # 目录后面紧跟着中文：design/pages/里的


def check(pack):
    names, rows = packed(pack), {}
    folders = {n[:at.start()] for n in names for at in re.finditer("/", n)}
    texts = [f"{folder}/{p.name}" for folder in ("tasks", "design/pages") for p in sorted((pack.dir / folder).glob("*.md"))]
    for name in [*texts, *pack.parts("spec.md"), *pack.parts("model.md")]:
        for number, line in enumerate(pack.raw(name).splitlines(), 1):
            for found in START.finditer(line):
                rest = line[found.end():]
                word = re.sub(r"(\.[A-Za-z0-9]+)\*+$", r"\1", WORD.match(rest).group().split("/package/")[0])  # 去掉加粗的 **
                if not exists(rest, word, names, folders):
                    word = word.rstrip("./")
                    rows.setdefault(how(pack, word), {})[f"package/{word} 成包以后没有", f"package/{name}:{number}"] = True
    for fix, found in rows.items():
        tell(pack, "断链", list(found), fix)


def how(pack, word):
    if MERGED.match(word):
        return "成包时各模块的接口、库表合成了一份：改成写接口名、表名，或者 " + ("`package/design/api.json`" if word.startswith("design/api") else "`package/design/data.sql`")
    if word == "START.md":
        return "成包以后它在最外层：写 `START.md`"
    if word in ("decisions.json", "requirements.json", "acceptance.json", "spec.md", "model.md") and pack.split(word):
        return f"这个包里它是目录：写到那一份，如 `package/{pack.parts(word)[0]}`"
    return "改成真有的文件；是要新建的代码，前面不写 package/"
