"""考工具读得对不对的四个小测试，平时不跑。"""
import os
import unittest


class Four(unittest.TestCase):
    def test_pass(self):
        """B-9901 会过"""
        self.assertEqual(1, 1)

    def test_fail(self):
        """B-9902 会失败"""
        self.assertEqual(1, 2)

    @unittest.skip("就是要跳过")
    def test_skip(self):
        """B-9903 跳过"""

    def test_crash(self):
        """B-9904 崩掉"""
        os.kill("不是进程号", 9)
