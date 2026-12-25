import os
import subprocess
import tempfile
import unittest


class Walk(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.home = box.name
        subprocess.run(["sh", "scripts/build.sh", self.home], check=True)

    def supplies(self, *args):
        done = subprocess.run([os.path.join(self.home, "supplies"), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=20,
                              env={"PATH": os.environ["PATH"], "HOME": self.home, "PYTHONIOENCODING": "utf-8"})
        return done.returncode, done.stdout, done.stderr

    def test_errors_in_words(self):
        """B-004 报错写在标准错误里，用字说清，不靠颜色"""
        self.supplies("put", "钢笔", "3")
        self.assertEqual(self.supplies("take", "钢笔", "4"), (2, "", "supplies: 钢笔只有 3，不够拿 4\n"))
        self.assertEqual(self.supplies("take", "订书机", "1"), (2, "", "supplies: 没有记过订书机\n"))
        self.assertEqual(self.supplies("put", "钢笔", "三"), (2, "", "supplies: 数量要写成 0 以上的整数，写的是 三\n"))

    def test_journey(self):
        """B-005 记下、拿走、看还剩多少"""
        self.assertEqual(self.supplies("put", "钢笔", "3"), (0, "钢笔 3\n", ""))
        self.assertEqual(self.supplies("take", "钢笔", "2"), (0, "钢笔 1\n", ""))
        self.assertEqual(self.supplies("take", "钢笔", "2")[0], 2)
        self.assertEqual(self.supplies("list"), (0, "钢笔 1\n", ""))
