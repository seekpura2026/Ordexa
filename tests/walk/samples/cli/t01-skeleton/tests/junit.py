"""把标准库的 unittest 跑成一份 JUnit 报告：python3 tests/junit.py <报告> <测试文件>……。标题是测试说明的第一行。"""
import importlib.util
import os
import sys
import traceback
import unittest
from xml.sax.saxutils import escape, quoteattr


class Rows(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.rows, self.bad = [], 0

    def put(self, test, kind="", error=None):
        inner = f"<{kind} type={quoteattr(error[0].__name__ if error else '')} message={quoteattr(str(error[1]) if error else '')}>{escape(''.join(traceback.format_exception(*error)) if error else '')}</{kind}>" if kind else ""
        self.rows.append(f"<testcase name={quoteattr(test.shortDescription() or test.id())}>{inner}</testcase>")
        self.bad += kind in ("failure", "error")

    def addSuccess(self, test): self.put(test)
    def addFailure(self, test, err): self.put(test, "failure", err)
    def addError(self, test, err): self.put(test, "error", err)
    def addSkip(self, test, reason): self.put(test, "skipped")


out, files = sys.argv[1], sys.argv[2:]
sys.path.insert(0, "app")
rows = Rows()
for number, name in enumerate(files):
    spec = importlib.util.spec_from_file_location(f"test_{number}", name)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as error:
        rows.bad += 1
        rows.rows.append(f'<testcase name={quoteattr(name)}><error message="collection failure">E   {escape(type(error).__name__ + ": " + str(error))}</error></testcase>')
        continue
    unittest.defaultTestLoader.loadTestsFromModule(module).run(rows)
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf-8") as stream:
    stream.write("<testsuite>" + "".join(rows.rows) + "</testsuite>")
sys.exit(1 if rows.bad else 0)
