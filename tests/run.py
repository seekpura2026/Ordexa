#!/usr/bin/env python3
"""把测试拆成互不相干的几份，最多四份同时跑。

python3 tests/run.py          单元测试和真测试工具
python3 tests/run.py unit     只跑不要 node 的
"""
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def parts(folder):
    for path in sorted((HERE / folder).glob("test_*.py")):
        for name, body in re.findall(r"^class (\w+)\([\w.]+\):\n(.*?)(?=^\S|\Z)", path.read_text(encoding="utf-8"), re.M | re.S):
            tests = re.findall(r"^    def (test_\w+)", body, re.M)
            # 真测试工具的每个测试都要自己开网站，一个个分开；其余一类一份，好共用现成的进度
            for item in [f"{name}.{t}" for t in tests] if folder == "tools" else [name] if tests else []:
                yield path, item


def run(part):
    path, name = part
    begin = time.monotonic()
    done = subprocess.run([sys.executable, str(path), name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    count = re.search(r"^Ran (\d+) test", done.stdout, re.M)
    print(f"{'过' if done.returncode == 0 else '没过'}  {time.monotonic() - begin:5.1f}s  {path.name} {name}（{count.group(1) if count else 0} 个）", flush=True)
    if done.returncode:
        print(done.stdout, flush=True)
    return done.returncode, int(count.group(1)) if count else 0


begin = time.monotonic()
todo = [p for folder in (sys.argv[1:] or ["tools", "unit"]) for p in parts(folder)]
todo.sort(key=lambda p: p[0].name != "test_order.py")  # 最久的先跑，免得最后只剩它一个
with ThreadPoolExecutor(4) as pool:
    results = list(pool.map(run, todo))
print(f"共 {sum(n for _, n in results)} 个测试，{sum(1 for c, _ in results if c)} 份没过，用时 {time.monotonic() - begin:.0f} 秒")
sys.exit(1 if any(c for c, _ in results) else 0)
