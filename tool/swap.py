"""临时换掉几个文件，用完放回原样。原样先存进 git 目录：中途被 kill -9，下一条命令照着放回去。"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
from pathlib import Path

from base import Usage, sha, to_json


def snapshot(root, names):
    """这些文件现在的样子：{名字: (内容, 权限, 修改时间)}；链接是 (指向哪, None, None)；没有的是 None。"""
    out = {}
    for name in names:
        path = Path(root) / name
        if path.is_symlink():
            out[name] = (os.readlink(path).encode("utf-8", "surrogateescape"), None, None)
        elif path.is_file():
            stat = path.stat()
            out[name] = (path.read_bytes(), stat.st_mode & 0o7777, stat.st_mtime_ns)
        else:
            out[name] = None
    return out


def mark(item):
    """拿来比一不一样：内容和权限。"""
    return item and [sha(item[0]), item[1]]


def put_back(root, saved):
    """让这些文件变成 snapshot 记下的样子：先都拿开，再放回去。返回放不回去的（那个位置被别的东西占了）。

    每个文件先在旁边写好再换名，断在哪里都不会留下半个文件。"""
    root, stuck = Path(root), []
    for name in saved:
        path = root / name
        if path.is_symlink() or path.is_file():
            path.unlink()
        for folder in path.parents:  # 空出来的目录也收走，别挡住同名的文件
            if folder == root or not folder.is_dir() or folder.is_symlink() or any(folder.iterdir()):
                break
            folder.rmdir()
    for number, (name, item) in enumerate(saved.items()):
        if item:
            path, (data, mode, mtime) = root / name, item
            beside = path.with_name(f".ordexa-swap-{number}")
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                if mode is None:
                    beside.symlink_to(data.decode("utf-8", "surrogateescape"))
                else:
                    beside.write_bytes(data)
                    beside.chmod(mode)
                    os.utime(beside, ns=(mtime, mtime))
                os.replace(beside, path)
            except OSError:
                stuck.append(name)
                with contextlib.suppress(OSError):
                    beside.unlink()
    return stuck


def place(project, name="ordexa-swap"):
    return project.root / project.git("rev-parse", "--git-path", name).text.strip()


def lock(project):
    """正在换文件的那个进程一直拿着；它被杀掉，锁自己就放了。"""
    stream = open(place(project, "ordexa-swap.lock"), "w")
    try:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        stream.close()
        raise Usage("另一条 proof 正在跑，业务代码临时换掉了。等它跑完再来")
    return stream


def store(folder, now, new):
    """原样存好，再一次换名放到位：看得见这个文件夹，里面就一定是全的。"""
    draft = folder.with_name(folder.name + ".draft")
    shutil.rmtree(str(draft), ignore_errors=True)
    draft.mkdir()
    rows = []
    for number, (name, item) in enumerate(now.items()):
        if item:
            with open(draft / str(number), "wb") as stream:
                stream.write(item[0])
                stream.flush()
                os.fsync(stream.fileno())
        rows.append({"name": name, "file": str(number) if item else None, "mode": item and item[1], "mtime": item and item[2], "was": mark(item), "new": mark(new[name])})
    (draft / "list.json").write_text(to_json(rows), encoding="utf-8")
    os.replace(draft, folder)


def drop(folder):
    """先换名再删，删到一半断了也不会被当成没放回去的。"""
    gone = folder.with_name(folder.name + ".draft")
    shutil.rmtree(str(gone), ignore_errors=True)
    os.replace(folder, gone)
    shutil.rmtree(str(gone), ignore_errors=True)


@contextlib.contextmanager
def swapped(project, new):
    """with 里面，这些文件是 new 的样子；出来就放回原样。"""
    with lock(project):
        folder, now = place(project), snapshot(project.root, new)
        store(folder, now, new)
        try:
            stuck = put_back(project.root, new)
            if stuck:
                raise Usage("这些文件换不了，那个位置有别的东西：" + "、".join(stuck))
            yield
        finally:
            stuck = put_back(project.root, now)
            if stuck:  # 存的那份留着，下一条命令会说它在哪
                raise Usage(f"这些文件没能放回去：{'、'.join(stuck)}。原样存在 {folder}")
            drop(folder)


def recover(project):
    """上次换到一半断了，就照存的放回去。断了以后有人改过的文件不动。"""
    folder = place(project)
    if not folder.is_dir():
        return
    with lock(project):
        if not folder.is_dir():
            return
        rows = json.loads((folder / "list.json").read_text(encoding="utf-8"))
        here, back, touched = snapshot(project.root, [r["name"] for r in rows]), {}, []
        for row in rows:
            for half in (project.root / row["name"]).parent.glob(".ordexa-swap-*"):  # 断在写文件的那一下留下的
                half.unlink()
            now = mark(here[row["name"]])
            if now == row["was"]:
                continue
            if now in (row["new"], None):  # 没有了：断在拿开和放回之间
                back[row["name"]] = row["file"] and ((folder / row["file"]).read_bytes(), row["mode"], row["mtime"])
            else:
                touched.append(row["name"])
        touched += put_back(project.root, back)
        project.remind("上次跑到一半断了，业务代码已经放回原样")
        if not touched:
            drop(folder)
            return
        number = 1
        while folder.with_name(f"{folder.name}-kept-{number}").exists():
            number += 1
        kept = folder.with_name(f"{folder.name}-kept-{number}")
        os.replace(folder, kept)
        files = {r["name"]: r["file"] for r in rows}
        project.remind("除了这几个，断了以后又改过，没有动它们；断之前的样子存在："
                       + "；".join(f"{n} → {kept / files[n] if files[n] else '（原来没有这个文件）'}" for n in touched))
