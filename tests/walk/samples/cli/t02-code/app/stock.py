"""一样用品：名字和数量。"""


def put(items, name, count):
    return {**items, name: count}


def take(items, name, count):
    """拿走几个。返回为什么拿不了；拿走了是空的。"""
    if name not in items:
        return f"没有记过{name}"
    if items[name] < count:
        return f"{name}只有 {items[name]}，不够拿 {count}"
    items[name] -= count
    return ""


def lines(items):
    return [f"{name} {items[name]}" for name in sorted(items)]
