"""出包的开头和结尾、改包、重开、部署演练。"""
from __future__ import annotations

import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import zlib
from pathlib import Path

import lines
from base import TOOL, Project, Refusals, Refuse, Usage, sha, to_json, write_file
from plan import TRACED, Package, affected, changed_files, manifest
from runner import Recorder, clone, discard, free_port, project_name, scratch, tail
from surfaces import NOD, NO_STYLE
from state import State, need_task, package_commit, progress

SKILL = TOOL.parent
SKIP = {".git", "node_modules", "__pycache__", ".DS_Store"}
AGENTS = """# 给在这个目录里干活的 AI

先读 `START.md`，然后只需要记住一条命令：

```sh
python3 package/tool/ordexa.py next
```

它会说现在在哪、做什么、读哪份说明、做完运行什么。`package/` 是施工依据，要改它只能走 `change`；`construction/` 是工具写的记录，不要手改。
"""


# ---- 出包 ----

def init(root, source):
    source, root = Path(source).resolve(), Path(root).resolve()
    if not source.exists():
        raise Usage(f"资料不存在：{source}")
    if source == root or source in root.parents:
        raise Usage("工作目录不能放在资料目录里面，换一个地方：--root <一个新的空目录>")
    if root.exists() and (not root.is_dir() or any(p.name not in (".git", ".DS_Store") for p in root.iterdir())):
        raise Usage(f"{root} 不是空的，不动它。换一个地方：--root <一个新的空目录>")
    target = root / "sources"
    root.mkdir(parents=True, exist_ok=True)
    if source.is_file():
        target.mkdir()
        shutil.copy2(str(source), str(target / source.name))
    else:
        shutil.copytree(str(source), str(target), ignore=lambda _, names: [n for n in names if n in SKIP])
    for path in (target, *target.rglob("*")):  # 资料文件只读；目录要能写，资料夹本来只读的也是
        if not path.is_symlink():
            path.chmod(0o444 if path.is_file() else path.stat().st_mode | 0o200)
    project = Project(root)
    templates = SKILL / "templates"
    for path in sorted(templates.rglob("*")) if templates.is_dir() else []:
        if path.is_file() and path.name not in SKIP and path.relative_to(templates).parts[0] != "each":  # each/ 是每页、每张卡的样子，留在 skill 里看
            project.write(root / "package" / path.relative_to(templates), path.read_bytes())
    project.package.mkdir(exist_ok=True)
    project.write(root / ".gitignore", "/*.zip\n.DS_Store\n")  # 只挡成包的那个；资料里的 zip 要进 git，评审才看得到
    if not (root / ".git").exists():
        project.git("init", "-q")
    if not project.known():  # 新电脑：只在这个仓库里写一个名字，后面谁在这里提交都不会失败
        project.git("config", "user.name", "ordexa")
        project.git("config", "user.email", "ordexa@localhost")
    project.log("init", source=source.name)
    project.commit("出包开始", [n for n in ("sources", "package", "construction", ".gitignore") if (root / n).is_file() or any((root / n).glob("*"))])
    found = [f"  sources/{where}：{why}" for where, why in secrets(target)]
    told = "\n".join(["资料里有像密钥的，已经进了这个工作目录和它的 git。现在就换成 <密码>、删掉这个工作目录、重新 init；不是密钥就不用管。真的密钥，提醒负责人作废重发。", *found[:20], *([f"  ……共 {len(found)} 处"] if found[20:] else [])]) + "\n" if found else ""
    return f"工作目录建好了：{root}\n{told}下一步：{project.command('next')}"


def check(project, step=None):
    state = State(project)
    current = next((n for n in range(1, 9) if n not in state.steps), 8)
    upto = 8 if project.building else step or current
    pack = Package(project)
    if pack.check(upto):
        raise Refusals(pack.problems)
    if not project.building:
        for number in range(1, upto + 1):
            if number not in state.steps:
                project.log("check", step=number)
    text = f"查到第 {upto} 步，没有漏的。"
    asked = [d for d in pack.decisions(need=False) if d.get("ask") and not d.get("answer")] if upto == 1 else []
    left = pack.left_out() if upto == 8 else []
    if left:
        text += f"\n没做的检查 {len(left)} 样，DECISIONS.md 的“这个包没有做的检查”里要一条不少：" + "".join(f"\n- {said}" for _, said in left)
    if asked:
        text += "\n现在就把这几条发给负责人，不等答复，照建议接着做：" + "".join(f"\n- {d['id']} {d['topic']}：建议 {d['choice']}" for d in asked)
    return text


SECRET_FILE = re.compile(r"(^|/)(\.env(\.(?!example$|sample$|template$)[^/]*)?|id_(rsa|dsa|ecdsa|ed25519)|\.npmrc|\.pgpass)$|\.(pem|key|p12|pfx|jks|keystore)$", re.I)
SECRET_TEXT = [re.compile(p) for p in (
    r"github_pat_[A-Za-z0-9_]{20,}", r"\bgh[pousr]_[A-Za-z0-9]{20,}", r"\bglpat-[A-Za-z0-9_-]{20,}", r"\bAKIA[0-9A-Z]{16}\b", r"\bASIA[0-9A-Z]{16}\b",
    r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----", r"\bxox[abeoprs]-[A-Za-z0-9-]{10,}", r"\b[rs]k_live_[A-Za-z0-9]{20,}", r"\bnpm_[A-Za-z0-9]{30,}",
    r"\bAIza[A-Za-z0-9_-]{35}", r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",
    r"(?<![A-Za-z0-9-])sk-(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{20,}")]
SECRET_PAIR = re.compile(r"""(?ix)(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|密码|口令|密钥)["']?\s*[:=：]\s*
                         (?:"([^"\n]{8,})"|'([^'\n]{8,})'|([^\s"'`,;，。；、)<>|]{8,}))""")
SECRET_URL = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://([^\s:/@\"'`]+):([^\s/@\"'`]+)@([^\s/:\"'`?]+)")
PLACEHOLDER = re.compile(r"(?i)[$<{%*]|\.\.\.|…|example|changeme|change-me|placeholder|your[-_ ]|dummy|process\.env|os\.environ|xxxx|\(|示例")


def looks_secret(value):
    """像真的密钥：同时有字母和数字，不是占位的写法。纯单词、变量名、类型名不算。"""
    return not PLACEHOLDER.search(value) and re.search(r"[A-Za-z]", value) and re.search(r"\d", value) \
        and not re.fullmatch(r"[A-Za-z_.]+\d?|\d{4}-\d\d-\d\d.*|[BDJPRSTUX]-\d+.*", value)


def secrets(folder):
    """[(文件:行, 哪种)]。只说位置，不把密钥本身打印出来。"""
    return [x for path in sorted(Path(folder).rglob("*")) if path.is_file() and ".git" not in path.relative_to(folder).parts
            for x in secrets_in(path.relative_to(folder).as_posix(), path.read_bytes())]


def secrets_in(name, data):
    if SECRET_FILE.search(name):
        return [(name, "这种文件本身就是放密钥的")]
    if data[:4] == b"PK\x03\x04":  # Word、Excel 也是压缩文件
        return secrets_in_zip(name, data)
    lines = {}
    for text in readings(data):
        for number, line in enumerate(text.splitlines(), 1):
            # 只是引用环境变量的不算
            lines.setdefault(number, secret_in_line(re.sub(r"\$\{\w+(:?\?[^}]*)?\}", "$X", line)))
            lines[number] = lines[number] or secret_in_line(re.sub(r"\$\{\w+(:?\?[^}]*)?\}", "$X", unescape(line)))
    return [(f"{name}:{number}", kind) for number, kind in sorted(lines.items()) if kind]


def secrets_in_zip(name, data):
    out = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = [m for m in archive.infolist() if not m.is_dir()]
            for member in members:
                try:
                    inside = archive.read(member)
                except (RuntimeError, NotImplementedError, OSError, EOFError, ValueError, zipfile.BadZipFile, zlib.error):
                    out.append((f"{name} › {member.filename}", "读不了，没法查里面有没有密钥"))
                    continue
                out += [(f"{name} › {where}", kind) for where, kind in secrets_in(member.filename, inside)]
    except (zipfile.BadZipFile, ValueError, OSError):
        out.append((name, "读不了，没法查里面有没有密钥"))
    return out


def readings(data):
    """同一份内容可能的几种读法。"""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return [data.decode("utf-16", "replace")]
    out = [data.decode("utf-8", "replace")]
    if b"\0" in data:  # 没有 BOM 的 UTF-16：英文字母的空字节总在同一边
        odd, even = data[1::2].count(0), data[::2].count(0)
        out.append(data.decode("utf-16-le" if odd > even else "utf-16-be", "replace"))
    if out[0].lstrip()[:5] == "<?xml":  # Word 会把一句话拆进几个标签里
        out.append(re.sub(r"<[^>]+>", "", re.sub(r"</(?:\w+:p|si|row)>", "\n", out[0])))
    return out


def unescape(line):
    """JSON 文字里的 \\n、\\t 紧贴着密钥时，会让它看起来像别的词的一部分。"""
    return re.sub(r"\\(?:u([0-9a-fA-F]{4})|.)", lambda m: chr(int(m.group(1), 16)) if m.group(1) else " ", line)


def secret_in_line(line):
    pair, url = SECRET_PAIR.search(line), SECRET_URL.search(line)
    if any(p.search(line) for p in SECRET_TEXT):
        return "像真的访问令牌或私钥"
    if pair and looks_secret(next(g for g in pair.groups() if g)):
        return "像真的密码或密钥"
    if url and not PLACEHOLDER.search(url.group(2)) and url.group(1) != url.group(2) and url.group(3) not in ("localhost", "127.0.0.1", "db", "postgres", "host.docker.internal"):
        return "连接地址里带着密码"
    return ""


def copy_file(source, target):
    """只抄内容和执行位，不抄“只读”：装好的 skill 整个只读是正常的，抄出来的要能写、能删。"""
    shutil.copyfile(str(source), str(target))
    target.chmod(0o755 if source.stat().st_mode & 0o100 else 0o644)


def copy_tree(source, target, leaves_out=SKIP.__contains__):
    """整个目录照上面那样抄；目录都是新建的，已经有的就往里加。"""
    target.mkdir(parents=True, exist_ok=True)
    for path in sorted(source.iterdir()):
        if not leaves_out(path.name):
            if path.is_dir():
                copy_tree(path, target / path.name, leaves_out)
            else:
                copy_file(path, target / path.name)


def copy_part(source, target, what):
    files = [p for p in sorted(source.glob("*")) if p.is_file() and p.name not in SKIP] if source.is_dir() else []
    if not files:
        raise Usage(f"skill 不完整：缺 {what}（{source}）")
    target.mkdir(parents=True, exist_ok=True)
    for path in files:
        copy_file(path, target / path.name)


def starter_leaves_out(name):
    return name in SKIP | {"commands.json", "deploy.json", ".next", "dist", ".preview", "miniprogram_npm", "next-env.d.ts", "test-results", "playwright-report"} or name.endswith(".tsbuildinfo")


def copy_starters(places, target):
    """起步模板跟着包走，几套叠成一份骨架，点开头的文件也带上。两份 json 包里已经有了，不带；编译和打包出来的也不带。"""
    for place, name in sorted(places.items(), key=lambda x: x[0] != "."):
        copy_tree(SKILL / "starters" / name, target / place, starter_leaves_out)
        if not (SKILL / "starters" / name / "README.md").is_file():  # 网站的两套共用一份说明
            copy_file(SKILL / "starters/README.md", target / place / "README.md")


def page_helpers(package):
    """有页面又没用起步模板的，也带上页面检查的两个助手，exam 要他抄。几套模板里是同一份。"""
    if package.starters() or not package.browser_pages():
        return {}
    folder = next((p for p in sorted((SKILL / "starters").glob("*/tests/support")) if (p / "page.ts").is_file()), None)
    return {f"starter/tests/support/{name}": folder / name for name in ("page.ts", "axe.ts")} if folder else {}


def write_lines(package, root):
    """重新生成 package/LINES.md 和每块的派工单；旧的那些先去掉。"""
    root = root.resolve()  # 临时目录可能隔着一层链接
    shutil.rmtree(str(root / "package/lines"), ignore_errors=True)
    for name, text in lines.of(package).pages().items():
        write_file(root, root / "package" / name, text)


def pack(project):
    if project.building:
        raise Usage("这里已经是导出的包了。改包用 change begin / change end")
    state = State(project)
    package = Package(project)
    if package.check(8):
        raise Refusals(package.problems)
    waits = package.unanswered()
    if waits:
        raise Refuse("没答复", NOD, "、".join(package.where("decisions.json", d["id"]) for d in waits), "把样板页发给负责人，说明只差这一句；他回了，原话写进这条决定的 answer，要改的改完再 check")
    if package.has_surfaces() and package.seen_faces() and not package.style_seen():
        raise Refuse("缺文件", NO_STYLE, "construction/style/review.md", "派一个没参与的新会话，照 roles/reviewer-look.md 的“看样板”用一遍，结果写到这里；它说的 must 改完")
    from review import need_review
    need_review(project, state, "package")
    later = after_review(project, state.reviews["package"]["asked"]["commit"])
    links = [project.rel(p) for p in (*project.package.rglob("*"), *(project.root / "sources").rglob("*")) if p.is_symlink()]
    if links:
        raise Refuse("格式不对", "包里有符号链接，解压到别处会断", "、".join(links[:5]), "换成真的文件")
    if (project.package / "sources").exists():
        raise Refuse("格式不对", "package/sources/ 里自己放了东西：它是成包时照 sources/ 自动放的", "package/sources/", "把里面的内容移到工作目录的 sources/，再删掉 package/sources/")
    out = project.root / (re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", project.root.name) + "-package.zip")
    with tempfile.TemporaryDirectory(prefix="ordexa-pack-") as folder:
        stage = Path(folder) / "stage"
        copy_tree(project.package, stage / "package")
        for name, text in package.merged().items():  # 施工方用合好的一份
            shutil.rmtree(str(stage / "package" / name.rsplit(".", 1)[0]))
            (stage / "package" / name).write_text(text, encoding="utf-8")
        shutil.move(str(stage / "package/START.md"), str(stage / "START.md"))
        (stage / "AGENTS.md").write_text(AGENTS, encoding="utf-8")
        copy_part(TOOL, stage / "package/tool", "tool/")
        copy_part(SKILL / "guides/build", stage / "package/guide", "guides/build/")
        copy_part(SKILL / "roles", stage / "package/roles", "roles/")
        copy_starters(package.starters(), stage / "package/starter")
        for name, source in page_helpers(package).items():
            (stage / "package" / name).parent.mkdir(parents=True, exist_ok=True)
            copy_file(source, stage / "package" / name)
        write_lines(package, stage)
        copy_tree(project.root / "sources", stage / "package/sources")
        (stage / "package/MANIFEST.json").write_text(to_json({"after_review": later, "files": manifest(stage / "package")}), encoding="utf-8")
        found = secrets(stage)
        if found:
            raise Refusals([Refuse("有密钥", why, where, "删掉它，换成说明“从哪个环境变量来”；只是例子就写成 <密码> 这样。真的泄露过的要作废重发") for where, why in found])
        temporary = Path(folder) / "out.zip"
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(p for p in stage.rglob("*") if p.is_file()):
                info = zipfile.ZipInfo(path.relative_to(stage).as_posix(), (1980, 1, 1, 0, 0, 0))
                info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, (0o755 if path.stat().st_mode & 0o100 else 0o644) << 16
                archive.writestr(info, path.read_bytes())
        recheck(temporary, Path(folder) / "again")
        shutil.copyfile(str(temporary), str(out))
    digest = sha(out.read_bytes())
    project.log("pack", zip=out.name, sha256=digest, after_review=later, tree=project.tree(), commit=project.head())
    project.save_records("成包")
    return f"成包了：{out}\nsha256 {digest}\n解到空目录重查过一遍，没有漏的。" + (f"\n评审通过之后又改过：{'、'.join(later)}" if later else "")


def after_review(project, commit):
    """最后一轮评审请求写出以后又改过的文件。改了不用再评，但要如实说。"""
    names = project.git("diff", "--name-only", "--no-renames", "-z", commit, "--", "package", "sources").text + project.git("ls-files", "-o", "-z", "--", "package", "sources").text
    return sorted({n for n in names.split("\0") if n and n.rsplit("/", 1)[-1] not in SKIP})


def recheck(archive, folder):
    """解到空目录里，用包里自带的工具再查一遍。"""
    with zipfile.ZipFile(archive) as stream:
        stream.extractall(str(folder))
    done = subprocess.run([sys.executable, str(folder / "package/tool/ordexa.py"), "check"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    changed = changed_files(folder / "package")
    if done.returncode != 0 or changed:
        raise Refuse("复验不一致", "解压之后重查没过" + (f"，文件对不上：{changed[:3]}" if changed else ""), done.stdout[-1500:], "照上面说的改 package/，再成包")


# ---- 改包和重开 ----

def change_begin(project, why):
    project.need_repo()
    state = State(project)
    if state.change:
        raise Refuse("包被改了", f"已经在改包了：{state.change['why']}", "construction/log.jsonl", "先收尾：" + project.command("change end"))
    project.log("change-begin", why=why, base=package_commit(project), commit=project.head())
    return "可以改 package/ 了。改完运行 " + project.command("change end")


def change_end(project):
    state = State(project)
    if not state.change:
        raise Refuse("包被改了", "没有正在进行的改包", "construction/log.jsonl", "先运行 " + project.command('change begin "为什么"'))
    pack_now = Package(project)
    if pack_now.check(8):
        raise Refusals(pack_now.problems)
    changed = changed_files(project.package)
    with tempfile.TemporaryDirectory(prefix="ordexa-old-") as folder:
        archive = project.git("archive", "--format=tar", state.change["base"], "package").stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as stream:
            stream.extractall(folder)
        hit, behaviors = affected(Package(Project(folder)), pack_now)
    reopened = [t for t in hit if t in state.tasks and state.tasks[t].closed]
    meant = {b for h in pack_now.handoffs() if h.get("kind") == "data" for b in h["behaviors"]}
    left = [b for t in state.tasks.values() if t.closed and t.id not in hit for b in t.pending("red") if b not in meant]
    if left:
        raise Refuse("断链", f"接头测试 {'、'.join(left)} 还没过，本来在等别的块，可改完以后没有哪块交给它了", "package/plan.json 的 handoffs",
                     f"在 handoffs 里写清现在由哪张卡交给 {state.owner[left[0]]}；这个联动不要了，就把它从 acceptance.json 和 {state.owner[left[0]]} 的 behaviors 里去掉。改好再运行 " + project.command("change end"))
    write_lines(pack_now, project.root)
    old = json.loads((project.package / "MANIFEST.json").read_text(encoding="utf-8"))
    project.write(project.package / "MANIFEST.json", to_json({**old, "files": manifest(project.package)}))
    project.log("change-end", why=state.change["why"], changed=changed, tasks=hit, reopened=reopened, behaviors=behaviors, commit=project.head())
    project.write(project.construction / "PROGRESS.md", progress(project))
    project.commit(f"change: {state.change['why']}", ["package", "construction"])
    vague = [c for c in changed if not re.match(TRACED + r"|LINES\.md$|lines/", c)]
    if vague:
        project.remind("这些文件改了，工具看不出影响哪张卡，自己对一下：" + "、".join(vague))
    return f"包改好了，动了 {len(changed)} 个文件。\n受影响的卡：{'、'.join(hit) or '没有'}\n重开的卡：{'、'.join(reopened) or '没有'}"


def reopen(project, ident, why, tidy=False):
    from work import ready
    state = ready(project)
    task = need_task(state, ident)
    if not task.closed and not (tidy and task.reopened):  # 重开错了走法，还没有新的红灯，可以改成只改写法
        raise Refuse("没通过", f"{ident} 还没关，不用重开", "construction/log.jsonl", "直接接着做：" + project.command("next"))
    project.log("reopen", task=ident, why=why, tidy=tidy, commit=project.head())
    project.save_records(f"{ident} reopen: {why}")
    return f"{ident} 重开了。" + ("行为和测试都不动，直接改代码。" if tidy else "先要有一条能重现它的失败测试。")


# ---- 部署演练 ----

class Rehearsal:
    def __init__(self, project, state, folder):
        self.project, self.state, self.steps = project, state, state.package.deploy()
        self.recorder = Recorder(project, folder)
        self.name = f"{project_name(project)}-r{os.urandom(3).hex()}"
        self.port, self.count, self.notes, self.started = str(free_port()), 0, [], False
        self.data = scratch(project, f"rehearse-{folder.name}")
        self.new, self.old, self.last = None, None, None
        self.previous, self.previous_name = None, None
        self.final = state.all_closed()   # 全部做完以后的那次，样样都要成
        self.at = ""   # 正在跑哪一步
        self.on = {}   # 现在装着的是哪一版：空的是这一版；旧版是它的目录和提交

    def step(self, name, where=None, here=None, want=True):
        """跑一步，返回标准输出。not_needed 的步骤跳过，理由写进报告。want：True 要成，False 要不成，None 成不成都行；没成的返回 None。"""
        command = (self.steps.get("steps") or {}).get(name)
        if not command:
            note = f"没有演练 {name}：{self.steps['not_needed'][name]}"
            if note not in self.notes:
                self.notes.append(note)
            return None
        values = {"name": self.name, "port": self.port, "dir": shlex.quote(str(self.data)), "here": here or self.commit, "prev": self.previous or ""}
        for key, value in values.items():
            command = command.replace("{" + key + "}", value)
        self.count, self.at = self.count + 1, name
        label = f"{self.count:02d}-{name}"
        saved = self.data / "stdout.txt"
        # 标准输出单独留一份，read 前后比的就是它
        self.started = self.started or name == "up"
        code, text = self.recorder.run(label, f"( {command}\n) > {shlex.quote(str(saved))}; code=$?; cat {shlex.quote(str(saved))}; exit $code", cwd=where or self.new)
        where_text = f"{self.recorder.where(label)}，最后几行：\n{tail(text)}"
        if want is False and code == 0:
            raise Refuse("演练失败", "已经 stop 了，smoke 还是通过：stop 没真的停掉，或者 smoke 没在看装上的那一份", where_text,
                         "先看进程、端口、装上的文件还在不在：还在就改 stop。都没了，就让 smoke 真的去用装上的那一份，用不了就返回非 0：网站访问 {port} 上的正式入口，命令行和库调装好的那个")
        if want and code != 0:
            old = f"。这一步跑的是上一版（{self.previous_name}，{self.previous[:12]}）里的脚本" if where and where == self.old else ""
            raise Refuse("演练失败", f"第 {self.count} 步 {name} 没成（{'超时' if code is None else f'退出码 {code}'}）：{command}{old}", where_text, "看原始输出，改 deploy.json 用到的脚本或配置；要改 deploy.json 本身就走 change"
                         + ("。旧提交改不了：那一版缺文件的，重开它的卡补上、再收口" if old else ""))
        return saved.read_text(encoding="utf-8", errors="replace").strip() if code == 0 and saved.is_file() else None

    def same(self, when):
        got = self.step("read", **self.on) if self.last else self.last
        if got != self.last:
            raise Refuse("演练失败", f"{when}，读回来的不一样", f"{self.recorder.where(f'{self.count:02d}-read')}\n    之前：{str(self.last)[:300]}\n    之后：{got[:300]}",
                         "数据丢了就查卷和备份；只是输出里有时间之类会变的东西，就让 read 只打印不变的字段")

    def run(self):
        project, state = self.project, self.state
        if not self.steps.get("steps"):
            raise Refuse("演练失败", "每一步都写了不需要，什么都没跑，不能说演练过了", "package/deploy.json 的 not_needed", "装上、真用一次、停掉、升级、退回，哪种项目都要：走 change，在 steps 里写上命令")
        self.commit = project.head()
        before = state.previous_start(project.tree())
        self.previous, self.previous_name = before and before["commit"], before and before["name"]
        self.data.mkdir(parents=True, exist_ok=True)
        self.new = clone(project, self.commit, self.data / "new")
        for name in ("build", "up", "migrate", "smoke"):
            self.step(name)
        self.mark("这一版", self.commit, final=self.final)
        self.step("restart")
        self.same("重启之后")
        self.step("backup")
        if self.step("wipe") is not None and self.last and self.step("read", want=None) == self.last:
            raise Refuse("演练失败", "wipe 之后还读得到原来那条：没有真的清掉，恢复读得回来也证明不了备份是好的", self.recorder.where(f"{self.count:02d}-read"), "看 wipe 清的是不是 mark 写进去的那个地方")
        self.step("restore")
        self.same("清空再恢复之后")
        self.step("stop")
        self.step("smoke", want=False)
        self.step("down")
        if self.previous:
            self.upgrade(before)
        else:
            self.notes.append("没有上一版（收口过、送评审过的 START 里，没有哪个的代码和现在不同），升级和回滚没有演练")
        self.started = False

    def upgrade(self, before):
        """用上一版从头起一套，写进数据，升上来，再退回去。退回去的是旧版，看它、读它都用它自己的脚本。"""
        self.old = clone(self.project, self.previous, self.data / "old")
        self.on = old = {"where": self.old, "here": self.previous}
        whose = f"上一版（{before['what']}）"
        try:
            for name in ("build", "up", "migrate", "smoke"):
                self.step(name, **old)
            self.mark(whose, self.previous)
        except Refuse:
            if self.final:
                raise
            # 旧提交改不了：脚本的毛病在这一版已经修好了，就不能让它一直拦着
            self.notes.append(f"{whose}的 {self.at} 没成，这次没有演练升级和退回。原始输出 {self.recorder.where(f'{self.count:02d}-{self.at}')}")
            self.step("stop", want=None)
            self.sweep()
            return
        self.step("build")
        for action, when in (("upgrade", "升级之后"), ("rollback", "回滚之后")):
            if self.step(action) is not None:
                self.on = old if action == "rollback" else {}
            self.step("smoke", **self.on)
            self.same(when)
        for name in ("stop", "down"):
            self.step(name)

    def mark(self, whose, commit, final=False):
        """写进一条，以后每次读回来都和 self.last 比。那时已经有写数据的接口的，一定要写得进、读得出；没有的试一下，不成就写明为什么没有比。
        final：全部做完以后的那次，deploy.json 写了 mark 就要成。"""
        must, self.last = final or self.can_write(commit), None
        before = self.step("read", want=None, **self.on)
        why = "" if self.step("mark", want=must or None, **self.on) is not None else "mark 没成"
        if not all((self.steps.get("steps") or {}).get(n) for n in ("mark", "read")):
            why = "deploy.json 写着不需要 mark、read"
        elif not why:
            got = self.step("read", want=must or None, **self.on)
            why = "mark 成了，可 read 读不出来" if got is None else "mark 之后 read 什么都没打印" if not got else "mark 之后 read 和之前一样，mark 没写进去" if got == before else ""
            if why and must:
                raise Refuse("演练失败", f"{whose}：{why}，后面没有东西可比", self.recorder.where(f"{self.count:02d}-read"), "看 mark 是不是真的写进去了：接口拒了它也要返回非 0（curl 加 -f）；read 要把写进去的那条打印出来")
            self.last = None if why else got
        if why:
            self.notes.append(f"{whose}没有比数据：{why}")

    def can_write(self, commit):
        """看事实：那个提交的日志里已经 done 的卡，它们的接口有没有会写表的。"""
        rows = self.project.git("show", f"{commit}:construction/log.jsonl", check=False).text.splitlines()
        done = {e.get("task") for e in map(json.loads, rows) if e["event"] == "done" and e.get("ok")}
        ops, cards = self.state.package.operations(), self.state.package.tasks()
        return any(ops[o]["writes"] and ops[o]["method"] != "get" for t in done if t in cards for o in cards[t]["operations"] if o in ops)

    def clean(self):
        """出错时也要把容器和卷收走。"""
        if self.started:
            self.sweep()
        discard(self.data)

    def sweep(self):
        try:
            self.step("down")
        except Refuse as error:
            self.project.remind("收拾演练的容器没成，请手动清理名字以 " + self.name + " 开头的容器和卷：" + error.what)


def rehearse(project):
    from work import ready
    state = ready(project)
    project.need_clean()
    trial = not state.all_closed()
    if trial and not any(state.start_closed(s) for s in state.plan):
        raise Refuse("没通过", "还没有 START 收口，没有东西可以演练", "construction/PROGRESS.md", project.command("next"))
    rehearsal = Rehearsal(project, state, project.new_dir("rehearse"))
    if state.package.problems:
        raise Refusals(state.package.problems)
    folder, problem = rehearsal.recorder.folder, None
    try:
        rehearsal.run()
    except Refuse as error:
        problem = error
    finally:
        rehearsal.clean()
        rehearsal.recorder.save(commit=project.head(), previous=rehearsal.previous, previous_name=rehearsal.previous_name, notes=rehearsal.notes, problem=problem and problem.text())
    if problem:
        raise problem
    project.log("rehearse", trial=trial, tree=project.tree(), commit=project.head(), previous=rehearsal.previous, previous_name=rehearsal.previous_name, notes=rehearsal.notes, run=folder.relative_to(project.construction).as_posix())
    project.save_records("rehearse")
    return (("第一次部署演练" if not state.tried else "这次") + "是试演，全部 START 收口之后还要再来一次。\n" if trial else "") + f"部署演练过了，跑了 {rehearsal.count} 步，原始输出在 {project.rel(folder)}。" + (f"\n上一版：{rehearsal.previous_name}" if rehearsal.previous else "") + "".join("\n如实列出：" + n for n in rehearsal.notes) + state.package.not_run_lines()
