"""公用的底子：拦人的说法、目录、安全写文件、日志、git。"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shlex
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

TOOL = Path(__file__).resolve().parent


class Refuse(Exception):
    """不行：说清哪里不行、在哪、怎么改。name 是设计第 8 节表里的名字。"""

    def __init__(self, name, what, where, fix):
        super().__init__(what)
        self.name, self.what, self.where, self.fix = name, what, where, fix

    def text(self):
        return f"不行：{self.what}（{self.name}）\n在哪：{self.where}\n怎么改：{self.fix}"


class Refusals(Exception):
    """一次说清几个问题。"""

    def __init__(self, items):
        super().__init__(f"{len(items)} 处不行")
        self.items = items


class Usage(Exception):
    """用法不对，或者环境缺东西。退出码 2。"""


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def safe_path(root, target):
    """只许写在 root 里面，路上不许有符号链接。"""
    root = Path(root).resolve()
    target = Path(os.path.abspath(root / target))
    try:
        parts = target.relative_to(root).parts
    except ValueError:
        raise Refuse("格式不对", "要写的文件跑到项目外面去了", str(target), "把路径改到项目里面")
    current = root
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise Refuse("格式不对", "要写的地方是符号链接，写下去会改到别处", str(current), "删掉这个链接，换成真的文件或目录")
    return target


def write_file(root, target, data):
    """先写临时文件再换名，不会留下写了一半的文件。"""
    target = safe_path(root, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    handle, temporary = tempfile.mkstemp(dir=str(target.parent), prefix=".tmp-")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.chmod(temporary, 0o644)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return target


def to_json(value):
    return json.dumps(value, ensure_ascii=False, indent=1) + "\n"


def glob_regex(pattern):
    """`**` 跨目录，`*` 不跨，`{a,b}` 任选；方括号当普通字符，因为 Next.js 的目录名里有。"""
    out, i, depth = "", 0, 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
            continue
        if pattern.startswith("**", i):
            out, i = out + ".*", i + 2
            continue
        if c == "*":
            out += "[^/]*"
        elif c == "?":
            out += "[^/]"
        elif c == "{":
            out, depth = out + "(?:", depth + 1
        elif c == "}" and depth:
            out, depth = out + ")", depth - 1
        elif c == "," and depth:
            out += "|"
        else:
            out += re.escape(c)
        i += 1
    return re.compile(out + r"\Z")


def matches(path, patterns):
    return any(glob_regex(p).match(path) for p in patterns)


def mentions(text, ident):
    """B-012 不能被 B-0123 或 SUB-012 冒充。"""
    return re.search(r"(?<![A-Za-z0-9-])" + re.escape(ident) + r"(?![0-9])", text) is not None


def records(data):
    """日志里的记录，和不是工具写的那几行是第几行：(记录, 行号)。写了一半的、不是对象的、没有编号和事件的，都不算记录。"""
    out, bad = [], []
    for number, line in enumerate((data or b"").decode("utf-8", "replace").split("\n"), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            row = None
        if isinstance(row, dict) and type(row.get("n")) is int and isinstance(row.get("event"), str):
            out.append(row)
        else:
            bad.append(number)
    return out, bad


class Project:
    """一个工作目录。有 package/MANIFEST.json 的是施工项目，没有的是出包的工作目录。"""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.package = self.root / "package"
        self.construction = self.root / "construction"
        self.log_file = self.construction / "log.jsonl"
        self.building = (self.package / "MANIFEST.json").is_file()
        self.notes = []
        self._line = None
        self.main = None    # 合并用的干净克隆里：主线那份。开着哪几路要问它，克隆里没有那些分支

    @property
    def line(self):
        """在哪一路里：看分支名，line/U-03 就是 U-03。主线、干净克隆里是空的。"""
        if self._line is None:
            name = self.git("symbolic-ref", "-q", "--short", "HEAD", check=False).text.strip() if (self.root / ".git").exists() else ""
            self._line = name[len("line/"):] if name.startswith("line/") else ""
        return self._line

    # ---- 给人看的 ----
    def rel(self, path):
        try:
            return Path(path).relative_to(self.root).as_posix()
        except ValueError:
            return str(path)

    def command(self, args):
        """打印给人抄的命令。"""
        if self.building:
            return f"python3 package/tool/ordexa.py {args}"
        return f"python3 {shlex.quote(str(TOOL / 'ordexa.py'))} --root {shlex.quote(str(self.root))} {args}"

    def remind(self, text):
        if text not in self.notes:
            self.notes.append(text)

    def write(self, target, data):
        return write_file(self.root, target, data)

    # ---- 日志 ----
    def events(self):
        return self.records(self.log_file.read_bytes()) if self.log_file.is_file() else []

    def records(self, data, whose=""):
        """读一份日志；有几行不是记录，提醒是第几行。whose：不是这里这一份的时候，说是谁的。"""
        out, bad = records(data)
        if bad:
            self.remind(f"{whose}construction/log.jsonl 第 {'、'.join(map(str, bad[:8]))}{' 等' if bad[8:] else ''} 行不是一条完整的记录，跳过了，别的行照算。"
                        "多半是写到一半断了，或者手改过：是手改的就还原，不是就只删掉这几行，别的一个字不动")
        return out

    def log(self, event, ok=True, **fields):
        """加锁追加一行。两个进程同时写，编号也不会重。一路里写的带 line 和 id：合进主线时 n 要重排，id 不变。"""
        mine = {"line": self.line, "id": uuid.uuid4().hex[:12]} if self.line else {}
        safe_path(self.root, self.log_file)
        self.construction.mkdir(parents=True, exist_ok=True)
        with open(self.log_file, "a+b") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.seek(0)
            data = stream.read()
            numbers = [int(x) for x in re.findall(rb'^\{"n": ?(\d+)', data, re.M)]
            row = {"n": max(numbers, default=0) + 1, "time": now(), "event": event, **mine}
            row.update(fields)
            row["ok"] = ok
            line = (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8")
            stream.write(line if not data or data.endswith(b"\n") else b"\n" + line)
            stream.flush()
            os.fsync(stream.fileno())
        return row

    def new_dir(self, parent, suffix=""):
        """runs/0007-… 这样的新目录。锁住上一层目录再取号，两个进程不会拿到同一个。"""
        base = safe_path(self.root, self.construction / parent)
        base.mkdir(parents=True, exist_ok=True)
        handle = os.open(str(base), os.O_RDONLY)
        try:
            fcntl.flock(handle, fcntl.LOCK_EX)
            used = [int(m.group(1)) for m in (re.match(r"(\d+)", p.name) for p in base.iterdir()) if m]
            number = max(used, default=0) + 1
            suffix = f"{self.line}-{suffix}" if self.line and suffix else suffix  # 几路各自取号，带上是哪一路就不会撞
            path = base / (f"{number:04d}-{suffix}" if suffix else str(number))
            path.mkdir()
            return path
        finally:
            os.close(handle)

    # ---- git ----
    def git(self, *args, check=True, env=None, cwd=None, data=None, alone=False):
        """alone：自己一个进程组，工具整组被杀掉时它也做完手上这一步。"""
        full = dict(os.environ, LC_ALL="C", **(env or {}))
        done = subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=str(cwd or self.root), env=full,
                              input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=alone)
        if check and done.returncode != 0:
            raise Usage(f"git {' '.join(args[:3])} 出错：{done.stderr.decode('utf-8', 'replace').strip()[:600]}")
        done.text = done.stdout.decode("utf-8", "replace")
        return done

    def has_repo(self):
        return (self.root / ".git").exists() and self.git("rev-parse", "HEAD", check=False).returncode == 0

    def need_repo(self):
        if not self.has_repo():
            raise Refuse("没提交", "这里还不是 git 仓库，或者一次都没提交过", str(self.root),
                         "运行 " + self.first_commit())

    def known(self):
        return self.git("var", "GIT_AUTHOR_IDENT", check=False).returncode == 0

    def first_commit(self):
        """收到包以后第一次提交的命令。git 不知道是谁在提交时（新电脑常这样），先在这个仓库里写一个名字，不动全局设置。"""
        who = "" if self.known() else "git config user.name ordexa && git config user.email ordexa@localhost && "
        return f"git init && {who}git add -A && git commit -m '收到的包'"

    def head(self):
        return self.git("rev-parse", "HEAD").text.strip()

    def scope(self):
        """哪些文件算“内容”：施工看代码（不含包和记录），出包看 package/。"""
        return [".", ":(exclude)construction", ":(exclude)package"] if self.building else ["package"]

    def tree(self, commit=None, scope=None):
        """这些文件此刻内容的指纹。commit 不给就看工作区（含没提交的），不动真正的暂存区。"""
        with tempfile.TemporaryDirectory(prefix="ordexa-index-") as folder:
            env = {"GIT_INDEX_FILE": os.path.join(folder, "index")}
            self.git("read-tree", commit or "HEAD", env=env)
            if not commit:
                self.git("add", "-A", "--", ".", ":(exclude)construction", env=env)
            listing = self.git("ls-files", "-s", "-z", "--", *(scope or self.scope()), env=env).stdout
        return sha(listing)[:40]

    def dirty(self, scope=None):
        """没提交的文件；记录目录不算。"""
        rows = self.git("status", "--porcelain", "-z", "--untracked-files=all", "--", *(scope or [".", ":(exclude)construction"])).text
        return [row[3:] for row in rows.split("\0") if len(row) > 3]

    def need_clean(self):
        files = self.dirty()
        if files:
            raise Refuse("没提交", "工作区还有没提交的改动", "、".join(files[:8]) + ("…" if len(files) > 8 else ""),
                         "属于这张卡的改动，重新运行 refactor，工具会提交；密钥和装出来的东西写进 .gitignore；不要的就还原；别的改动自己提交")

    def commit(self, message, only=None):
        """提交。only 给了就只提交那几个目录。没有可提交的就不提交。"""
        # 密钥文件和装好的依赖万一没写进 .gitignore，也不替人提交；它们会让 done 说“工作区不干净”
        paths = only or [".", *(f":(exclude,glob)**/{name}" for name in (".env", ".env.local", ".env.production", "*.pem", "node_modules/**"))]
        self.git("add", "-A", "--", *paths)
        if self.git("diff", "--cached", "--quiet", "--", *paths, check=False).returncode != 0:
            self.git(*self.who(), "-c", "commit.gpgsign=false", "commit", "--no-verify", "-q", "-m", message, "--", *paths)
        return self.head()

    def who(self):
        """git 不知道是谁在提交时，给一个名字。"""
        return [] if self.git("config", "user.email", check=False).text.strip() else ["-c", "user.name=ordexa", "-c", "user.email=ordexa@localhost"]

    def ancestor(self, old, new):
        return self.git("merge-base", "--is-ancestor", old, new, check=False).returncode == 0

    def blob(self, commit, name):
        """那个提交里这个文件的内容；没有是 None。"""
        done = self.git("show", f"{commit}:{name}", check=False)
        return done.stdout if done.returncode == 0 else None

    def save_records(self, message):
        if self.has_repo() and self.construction.is_dir():
            from state import progress
            self.write(self.construction / "PROGRESS.md", progress(self))
            self.commit(message, ["construction"])

    def files(self):
        """工作区里 git 管着的和还没加进去的文件（忽略的不算）。"""
        listing = self.git("ls-files", "-co", "--exclude-standard", "-z").text.split("\0")
        return sorted({name for name in listing if name and (self.root / name).is_file()})
