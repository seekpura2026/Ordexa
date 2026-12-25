"""真跑命令：给环境变量、限时、连子进程一起停掉、留下原始输出和报告。"""
from __future__ import annotations

import fcntl
import gzip
import itertools
import os
import random
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import reports
from base import Refuse, Usage, glob_regex, mentions, now, sha, to_json

KEEP_HEAD, KEEP_TAIL = 60_000, 200_000


def limit_seconds():
    return int(os.environ.get("ORDEXA_TIMEOUT") or 1800)


HELD = {}  # 正在用的端口：锁着的文件；系统挑的没有文件


LENT_FOR = 3 * 3600  # 写进评审请求的端口，这么久之内尽量不给别人


def port_folder():
    folder = Path("/tmp") / f"ordexa-ports-{os.getuid()}"
    folder.mkdir(exist_ok=True)
    return folder


def lend(port):
    """写进评审请求的端口记一笔：命令结束锁就放了，可评审晚些才用它。标记的时间就是文件的修改时间。"""
    (port_folder() / f"{port}.lent").touch()


def lent(port):
    try:
        return time.time() - (port_folder() / f"{port}.lent").stat().st_mtime < LENT_FOR
    except FileNotFoundError:
        return False


def hold(port):
    """几个工具同时跑时，不让它们从同一段范围里挑中同一个端口。"""
    stream = open(port_folder() / str(port), "w")
    try:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        stream.close()
        return False
    HELD[port] = stream
    return True


def release(port):
    stream = HELD.pop(port, None)
    if stream:
        stream.close()


def taken(port):
    """先连一下：有人应答就是有人在用。再试着占；刚关掉的端口还在 TIME_WAIT，不算有人用。"""
    with socket.socket() as probe:
        if port and probe.connect_ex(("127.0.0.1", port)) == 0:
            return True
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def port_range():
    """ORDEXA_PORTS=4200-4239 可以限定范围；没设就由系统挑。"""
    wanted = os.environ.get("ORDEXA_PORTS")
    return [int(x) for x in wanted.split("-")] if wanted else None


def idle_ports():
    """范围里现在空着的，拿一个占一个。先挑没写进评审请求的，不够了才用写进去的。"""
    low, high = port_range()
    for port in sorted(random.sample(range(low, high + 1), high - low + 1), key=lent):
        if port not in HELD and not taken(port) and hold(port):
            yield port


def free_port():
    """用完要 release。限定了范围又都忙，就等一会儿。"""
    if not port_range():
        while True:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            if port not in HELD:
                HELD[port] = None
                return port
    end = time.monotonic() + 30
    while True:
        for port in idle_ports():
            return port
        if time.monotonic() > end:
            raise Usage(f"ORDEXA_PORTS={os.environ['ORDEXA_PORTS']} 里等了 30 秒也没有空闲端口：关掉占着它们的程序，或者把范围放大")
        time.sleep(0.3)


def worker_count(project):
    """测试分几路同时跑。没设就看处理器，开着几路业务就平分。"""
    if os.environ.get("ORDEXA_WORKERS"):
        try:
            return max(1, int(os.environ["ORDEXA_WORKERS"]))
        except ValueError:
            raise Usage(f"ORDEXA_WORKERS 写的是 {os.environ['ORDEXA_WORKERS']!r}：写一个整数，或者不设")
    from parallel import how_many
    return max(1, min(4, (os.cpu_count() or 1) // 2 // max(1, how_many(project))))


def site_ports(count, spare=0):
    """浏览器测试一路一个网站，一个网站一个端口。第一个等到有为止，其余的当场有空才拿；spare：拿的时候要给别人剩下几个。"""
    ports = [free_port()]
    if port_range():
        more = list(itertools.islice(idle_ports(), count - 1 + spare))
        keep = max(0, len(more) - spare)
        ports += more[:keep]
        for port in more[keep:]:
            release(port)
    else:
        ports += [free_port() for _ in range(count - 1)]
    return {"E2E_PORT": str(ports[0]), "E2E_PORTS": ",".join(map(str, ports))}


def release_ports(env):
    for port in env["E2E_PORTS"].split(","):
        release(int(port))


def project_name(project):
    """主仓库和它的各个工作树、干净克隆共用一个名字，也就共用一套开发用的数据库容器。"""
    if os.environ.get("ORDEXA_COMPOSE_NAME"):
        return os.environ["ORDEXA_COMPOSE_NAME"]
    common = Path(project.git("rev-parse", "--git-common-dir").text.strip())
    main = (project.root / common).resolve()
    slug = re.sub(r"[^a-z0-9]+", "-", main.parent.name.lower()).strip("-")[:20] or "app"
    return f"ordexa-dev-{slug}-{sha(str(main).encode())[:6]}"


def new_run():
    return f"ordexa_{uuid.uuid4().hex[:10]}"


def environment(project, lending=True):
    """端口一直占着，到 release 或命令结束：同时写两份评审请求时不会给出同一个；范围窄也要给第二份剩一个。
    lending：写进请求给评审用的，命令结束以后也尽量不再挑它们。"""
    env = {"COMPOSE_PROJECT_NAME": project_name(project), **site_ports(worker_count(project), spare=1), "ORDEXA_RUN": new_run()}
    if lending and port_range():
        for port in env["E2E_PORTS"].split(","):
            lend(port)
    return env


# ---- 一条命令 ----

def process_table():
    """[(进程, 父进程)]。精简的 Linux 镜像里没有 ps，就读 /proc。"""
    if shutil.which("ps"):
        listing = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], stdout=subprocess.PIPE, text=True).stdout
        return [tuple(int(x) for x in line.split()) for line in listing.splitlines()]
    rows = []
    for path in Path("/proc").glob("[0-9]*/stat"):
        try:
            rows.append((int(path.parent.name), int(path.read_text(errors="replace").rpartition(")")[2].split()[1])))
        except (OSError, ValueError, IndexError):
            continue
    return rows


def descendants(pid):
    children = {}
    for child, parent in process_table():
        children.setdefault(parent, []).append(child)
    out, queue = [], [pid]
    while queue:
        for child in children.get(queue.pop(), []):
            out.append(child)
            queue.append(child)
    return out


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def hear_sigint():
    """工具被放在后台（&）跑时，shell 让它忽略 SIGINT，还会一路传下去，pnpm 就不会把停的信号转给 Playwright。"""
    signal.signal(signal.SIGINT, signal.SIG_DFL)


def stop_all(process):
    """先发 SIGINT（Playwright 靠它关掉网站），再把还活着的子子孙孙都停掉。"""
    family = descendants(process.pid)
    try:
        os.killpg(process.pid, signal.SIGINT)
    except ProcessLookupError:
        pass
    end = time.monotonic() + 10
    while time.monotonic() < end:
        process.poll()
        family += [p for p in descendants(process.pid) if p not in family]
        if process.returncode is not None and not any(alive(p) for p in family):
            return
        time.sleep(0.1)
    for pid in [process.pid, *family]:
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    process.wait()


def shorten(data):
    if len(data) <= KEEP_HEAD + KEEP_TAIL:
        return data
    cut = len(data) - KEEP_HEAD - KEEP_TAIL
    return data[:KEEP_HEAD] + f"\n\n…… 中间截掉了 {cut} 字节 ……\n\n".encode() + data[-KEEP_TAIL:]


class Recorder:
    """一次运行的记录目录：record.json、每条命令的原始输出、每份报告。"""

    def __init__(self, project, folder, cwd=None, env=None, only_layer=None):
        self.project, self.folder, self.cwd = project, Path(folder), Path(cwd or project.root)
        self.only_layer = only_layer  # 只跑一层时，文件就叫 output.txt 和 report.json.gz
        self.env = env or environment(project, lending=False)
        release_ports(self.env)  # 安装、构建这些命令用不到它；真要占端口的，每层测试另外挑
        self.rows = []

    def file(self, name, kind):
        return kind if name == self.only_layer else f"{name}.{kind}"

    def save(self, **extra):
        self.project.write(self.folder / "record.json", to_json({"commands": self.rows, **extra}))

    def run(self, name, command, env=None, cwd=None):
        """跑一条命令。返回 (退出码, 原始输出)；超时的退出码是 None。"""
        cwd = Path(cwd or self.cwd)
        started, clock, timed_out = now(), time.monotonic(), False
        with tempfile.TemporaryFile() as output:
            # 输出写进文件而不是管道：有子进程不退出时也不会卡住
            process = subprocess.Popen(["/bin/sh", "-c", command], cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=output,
                                       stderr=subprocess.STDOUT, start_new_session=True, preexec_fn=hear_sigint,
                                       env={**os.environ, "PWD": str(cwd), **self.env, **(env or {})})
            usual = signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # 叫工具停，也要先把它跑着的都停掉
            try:
                code = process.wait(timeout=limit_seconds())
            except subprocess.TimeoutExpired:
                stop_all(process)
                code, timed_out = None, True
            except BaseException:
                stop_all(process)
                raise
            finally:
                signal.signal(signal.SIGTERM, usual)
            output.seek(0)
            data = output.read()
        target = self.folder / self.file(name, "output.txt")
        self.project.write(target, shorten(data))
        self.rows.append({"name": name, "command": command, "cwd": str(cwd), "started": started,
                          "seconds": round(time.monotonic() - clock, 2), "exit": code, "timed_out": timed_out,
                          "env": {**self.env, **(env or {})}, "output": target.name, "output_bytes": len(data)})
        self.save()
        return code, data.decode("utf-8", "replace")

    def must(self, name, command, refusal, fix):
        code, text = self.run(name, command)
        if code != 0:
            raise failed_command(self, name, command, code, text, refusal, fix)

    def said(self, name):
        """这条命令的原始输出，照存下来的读。"""
        return (self.folder / self.file(name, "output.txt")).read_text(encoding="utf-8", errors="replace")

    def where(self, name):
        return self.project.rel(self.folder / self.file(name, "output.txt"))


def tail(text, lines=12):
    rows = [x.rstrip() for x in reports.plain(text).splitlines() if x.strip()]
    return "\n".join("    " + x[:300] for x in rows[-lines:])


def failed_command(recorder, name, command, code, text, refusal, fix):
    why = f"超过 {limit_seconds()} 秒，已停掉" if code is None else f"退出码 {code}"
    return Refuse(refusal, f"{name} 这条命令没成（{why}）：{command}", f"{recorder.where(name)}，最后几行：\n{tail(text)}", fix)


# ---- 一层测试 ----

def layer_files(files, layer):
    regexes = [glob_regex(p) for p in layer["files"]]
    return [f for f in files if any(r.match(f) for r in regexes)]


def turn(found):
    """{文件: 编号} 翻成 {编号: 文件}。"""
    out = {}
    for name, idents in sorted(found.items()):
        for ident in idents:
            out.setdefault(ident, []).append(name)
    return out


def files_with(root, files, idents):
    """哪些测试文件的源码里写着这些编号。"""
    out = {}
    for name in files:
        text = (Path(root) / name).read_text(encoding="utf-8", errors="replace")
        found = [i for i in idents if mentions(text, i)]
        if found:
            out[name] = found
    return out


def chosen(layer, files):
    """接在 run 后面的文件名，加好引号：从 in 那个目录算起。"""
    place = layer.get("in", "")
    files = [f[len(place) + 1:] if place and f.startswith(place + "/") else f for f in files]
    if layer["kind"] == "playwright":  # 它把参数当正则
        files = [re.sub(r"([\\^$.*+?()\[\]{}|])", r"\\\1", f) + "$" for f in files]
    return "".join(" " + shlex.quote(f) for f in files)


def run_layer(recorder, name, layer, files, sizes=""):
    """只跑给出的文件，关掉重试，读原始报告。返回 (Report, 退出码)。sizes：在哪几种尺寸看，空的就用测试助手自己的默认。

    layer 写了 in 的在那个目录里跑：文件名从那里算起，报告也写在那里。"""
    kind, place = layer["kind"], layer.get("in", "")
    where = recorder.cwd / place
    with tempfile.TemporaryDirectory(prefix="ordexa-report-") as folder:
        report_file = Path(folder) / ("report.xml" if kind == "junit" else "report.json")
        # 每一层都用新端口和新名字
        workers = 1 if layer.get("when") == "stage" else worker_count(recorder.project)  # 量快慢的一条一条来，不互相抢机器
        env = {**site_ports(workers if kind == "playwright" else 1), "ORDEXA_RUN": new_run(), "ORDEXA_WORKERS": str(workers), **({"ORDEXA_SIZES": sizes} if sizes else {})}
        if kind == "vitest":
            extra = f" --reporter=json --outputFile={shlex.quote(str(report_file))} --retry=0"
        elif kind == "playwright":
            extra = " --reporter=json --retries=0"
            env["PLAYWRIGHT_JSON_OUTPUT_FILE"] = str(report_file)
        else:
            extra = ""
            declared = where / layer["report"]
            if declared.is_file():
                declared.unlink()  # 旧报告不能冒充这一次的
        command = layer["run"] + extra + chosen(layer, files)
        code, text = recorder.run(name, command, env, where)
        if kind == "junit" and declared.is_file():
            shutil.copyfile(str(declared), str(report_file))
        report = reports.read(kind, report_file, env["E2E_PORT"])
        if report_file.is_file():
            data = report_file.read_bytes()
            data = reports.without_shots(data) if kind == "playwright" else data
            saved = recorder.folder / recorder.file(name, f"report.{'xml' if kind == 'junit' else 'json'}.gz")
            recorder.project.write(saved, gzip.compress(data, mtime=0))
            recorder.rows[-1].update(report=saved.name, report_sha256=sha(data))
            recorder.save()
    release_ports(env)
    if code is None:
        report.problems.insert(0, f"超过 {limit_seconds()} 秒没跑完，已停掉")
    elif code != 0 and not report.failed() and not report.problems:
        report.problems.append(f"命令的退出码是 {code}，可报告里没有哪条测试失败。常见原因：没人接的 Promise 拒绝、覆盖率不够。输出最后几行：\n{tail(text)}")
    if report.problems and not report.tests:
        report.problems[0] += "" if report.problems[0] != "没有写出报告" else f"，输出最后几行：\n{tail(text)}"
    return report, code


def start_services(recorder, commands):
    if commands.get("services"):
        recorder.must("services", commands["services"], "没通过", "先让 commands.json 里的 services 命令能跑通（Docker 开着吗），再重来")


# ---- 干净克隆 ----

def clone(project, commit, target):
    """只含已提交内容的克隆；去掉远端，免得有人从里面推回主仓库。"""
    target = Path(target)
    if target.exists():
        shutil.rmtree(str(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    project.git("clone", "-q", "--no-hardlinks", "--no-checkout", str(project.root), str(target))
    project.git("checkout", "-q", "--detach", commit, cwd=target)
    project.git("remote", "remove", "origin", cwd=target)
    return target.resolve()


def discard(path):
    """删掉临时目录里的一份克隆；上一层空了也一起删。"""
    shutil.rmtree(str(path), ignore_errors=True)
    try:
        Path(path).parent.rmdir()
    except OSError:
        pass  # 里面还有别的克隆


def scratch(project, name):
    """临时目录里属于这个项目的一块地方。"""
    return Path(tempfile.gettempdir()).resolve() / f"ordexa-{sha(str(project.root).encode())[:8]}" / name
