import json
import os
import sys

import stock
from version import VERSION

HELP = """用法：
  supplies put 名字 数量    记一样，再记就改成新的数
  supplies take 名字 数量   拿走几个，不够就拒绝
  supplies list             看还有多少
  supplies --version"""
STORE = os.path.join(os.path.expanduser("~"), ".supplies.json")


def load():
    if not os.path.exists(STORE):
        return {}
    with open(STORE, encoding="utf-8") as stream:
        return json.load(stream)


def save(items):
    """先写临时文件再换过去：写到一半断了，原来的还在。"""
    with open(STORE + ".tmp", "w", encoding="utf-8") as stream:
        json.dump(items, stream, ensure_ascii=False)
    os.replace(STORE + ".tmp", STORE)


def fail(why):
    print(f"supplies: {why}", file=sys.stderr)
    return 2


def main(args):
    if args == ["--version"]:
        print(f"supplies {VERSION}")
    elif args == ["list"]:
        print("\n".join(stock.lines(load())))
    elif len(args) == 3 and args[0] in ("put", "take"):
        word, name, count = args
        if not count.isdigit():
            return fail(f"数量要写成 0 以上的整数，写的是 {count}")
        items = load()
        why = ""
        if word == "put":
            items = stock.put(items, name, int(count))
        else:
            why = stock.take(items, name, int(count))
        if why:
            return fail(why)
        save(items)
        print(f"{name} {items[name]}")
    else:
        print(HELP)
        return 0 if args in ([], ["--help"]) else 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
