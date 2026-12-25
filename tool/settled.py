"""一路合进主线时撞了，手工解的那几下：在哪个提交里、动了哪些文件、丢了哪些行。改的内容只留在合并提交里，别处看不到。"""
from __future__ import annotations

import re
import shlex
from collections import Counter

REST = (".", ":(exclude)construction")


class Hand:
    """一个手工改过东西的合并提交。files：和 git 自己合的不一样的；lost：[(文件, 行)]，两边有一边留着、合完却没了的。"""

    def __init__(self, project, unit, commit, told):
        self.unit, self.commit, sides = unit, commit, (commit + "^1", commit + "^2")
        self.shown = project.git("show", "--cc", "--format=", commit, "--", *REST).text
        parts = re.split(r"^diff --cc (.+)$", self.shown, flags=re.M)[1:]
        seen = {name: {row[2:] for row in text.splitlines() if "-" in row[:2]} for name, text in zip(parts[::2], parts[1::2])}
        made = project.git("merge-tree", "--write-tree", *sides, check=False).text.split("\n")[0]  # 撞了也给出一棵树，撞的地方带着记号
        if re.fullmatch(r"[0-9a-f]{40,64}", made):
            self.files = names(project, made, commit)
        else:  # git 2.38 以前没有这条命令：看得见的，加上日志里记的测试
            self.files = sorted({*seen, *told})
        self.lost, self.unseen = [], []
        base = project.git("merge-base", *sides).text.split()[0]
        texts = {name: [rows(project, c, name) for c in (base, commit, *sides)] for name in self.files}
        for side in (0, 1):
            hidden = []
            for name, (old, new, *both) in texts.items():
                gone = lost(old, new, both[side], both[1 - side])
                self.lost += [(name, row) for row in gone if (name, row) not in self.lost]
                hidden += [name] if set(gone) - seen.get(name, set()) else []
            if hidden:
                self.unseen.append((sides[side], hidden))

    def lines(self):
        """评审请求里的几条命令。整处只留了一边的，--cc 不显示，另给一条。"""
        out = [f"`git show --cc {self.commit[:12]} -- . ':(exclude)construction'` {self.unit} 合进主线时解冲突，手工改的"] if self.shown.strip() else []
        for side, files in self.unseen:
            whose = "这一路自己" if side.endswith("1") else "主线"
            out.append(f"`git diff {self.commit[:12]}{side[-2:]} {self.commit[:12]} -- {' '.join(map(shlex.quote, files))}` {self.unit} 解冲突时丢了{whose}的几行" + ("，上一条里看不到" if self.shown.strip() else ""))
        return out or [f"`git diff {self.commit[:12]}^1 {self.commit[:12]} -- {' '.join(map(shlex.quote, self.files))}` {self.unit} 合进主线时解冲突，手工改的"]


def of(project, state, units, base, head):
    """base 到 head 之间，这几块那几路里手工解过冲突的合并提交，从早到晚。没开过路就是空的。"""
    synced = [e for e in state.events if e["event"] == "synced" and e.get("ok") and e["what"] in units]
    if not synced:
        return []
    inside, found = set(project.git("rev-list", "--merges", f"{base}..{head}").text.split()), {}
    told = {e["commit"]: e["settled"] for e in synced}
    for e in synced:  # 一笔 synced 前面可能不止一个合并提交：有人自己运行过 git merge
        for commit in project.git("rev-list", "--reverse", "--merges", "--first-parent", f"{e['main']}..{e['commit']}").text.split():
            if commit in inside and commit not in found:
                found[commit] = Hand(project, e["what"], commit, told.get(commit, ()))
    return [hand for hand in found.values() if hand.files]


def names(project, old, new):
    return [f for f in project.git("diff", "--name-only", "--no-renames", "-z", old, new, "--", *REST).text.split("\0") if f]


def rows(project, commit, name):
    return [row for row in (project.blob(commit, name) or b"").decode("utf-8", "replace").splitlines() if row.strip()]


def lost(old, new, mine, other):
    """mine 里有、合完没了的行。另一边本来就删了它的不算。"""
    old, new, other, out = Counter(old), Counter(new), Counter(other), []
    left = {row: n - new[row] - max(0, old[row] - other[row]) for row, n in Counter(mine).items()}
    for row in mine:
        if left[row] > 0:
            left[row] -= 1
            out.append(row)
    return out
