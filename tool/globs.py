"""两个通配会不会指到同一个文件。写法和 base.glob_regex 一样：** 跨目录，* 和 ? 不跨，{a,b} 任选，方括号是普通字符。"""
from __future__ import annotations

import re
from functools import lru_cache


def spread(pattern):
    """{a,b} 摊开成几个。太多了返回空，表示说不准。"""
    todo, out = [pattern], []
    while todo:
        one = todo.pop()
        found = re.search(r"\{([^{}]*)\}", one)
        if not found:
            out.append(one)
        else:
            todo += [one[:found.start()] + x + one[found.end():] for x in found.group(1).split(",")]
        if len(out) + len(todo) > 200:
            return []
    return out


@lru_cache(maxsize=None)
def machine(pattern):
    """(每个状态不用吃字就能到的, 每个状态 [(吃什么, 到哪)])。吃什么：一个字，"^" 除了 / 都行，"*" 什么都行。"""
    free, moves, i = [[]], [[]], 0

    def new():
        free.append([])
        moves.append([])
        return len(free) - 1
    while i < len(pattern):
        at = len(free) - 1
        if pattern.startswith("**/", i):  # 零层或几层目录
            inside, end = new(), new()
            free[at].append(end)
            for state in (at, inside):
                moves[state] += [("*", inside), ("/", end)]
            i += 3
        elif pattern.startswith("**", i) or pattern[i] == "*":
            wide = pattern.startswith("**", i)
            end = new()
            free[at].append(end)
            moves[at].append(("*" if wide else "^", at))
            i += 2 if wide else 1
        else:
            end = new()
            moves[at].append(("^" if pattern[i] == "?" else ("字", pattern[i]), end))
            i += 1
    return free, [[(what[1] if isinstance(what, tuple) else what, isinstance(what, tuple) or what == "/", to) for what, to in row] for row in moves]


def same_letter(a, a_plain, b, b_plain):
    if a_plain and b_plain:
        return a == b
    if a_plain or b_plain:
        letter, wild = (a, b) if a_plain else (b, a)
        return wild == "*" or letter != "/"
    return True


@lru_cache(maxsize=None)
def cross(a, b):
    """两个没有花括号的通配，有没有哪个文件名两边都对得上。"""
    (free_a, moves_a), (free_b, moves_b) = machine(a), machine(b)
    end, seen, todo = (len(free_a) - 1, len(free_b) - 1), {(0, 0)}, [(0, 0)]
    while todo:
        x, y = todo.pop()
        if (x, y) == end:
            return True
        steps = [(n, y) for n in free_a[x]] + [(x, n) for n in free_b[y]]
        steps += [(n, m) for p, p_plain, n in moves_a[x] for q, q_plain, m in moves_b[y] if same_letter(p, p_plain, q, q_plain)]
        for step in steps:
            if step not in seen:
                seen.add(step)
                todo.append(step)
    return False


def fixed(pattern):
    """通配之前写死的那一截。"""
    return re.split(r"[*?{]", pattern, maxsplit=1)[0]


def tidy(pattern):
    """去掉开头的 ./；末尾的 / 是整个目录。"""
    pattern = re.sub(r"^(?:\./)+", "", pattern.strip())
    return pattern + "**" if pattern.endswith("/") else pattern


@lru_cache(maxsize=None)
def overlap(a, b):
    """"yes" 有共同的文件；"maybe" 说不准，当有；"" 没有。"""
    a, b = tidy(a), tidy(b)
    if a == b:
        return "yes"
    one, two = fixed(a), fixed(b)
    if not one.startswith(two) and not two.startswith(one):
        return ""
    left, right = spread(a), spread(b)
    if not left or not right:
        return "maybe"
    if any(cross(x, y) for x in left for y in right):
        return "yes"

    def folder(rows):  # app/orders 没写成 app/orders/**，可能是文件，也可能是目录
        return [x + "/**" for x in rows if not re.search(r"[.*?]", x.rsplit("/", 1)[-1])]
    return "maybe" if any(cross(x, y) for x in folder(left) for y in right) or any(cross(x, y) for x in left for y in folder(right)) else ""
