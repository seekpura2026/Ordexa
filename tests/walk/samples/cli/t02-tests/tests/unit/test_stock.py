import unittest

import stock


class Stock(unittest.TestCase):
    def test_put_again(self):
        """B-002 再记一次就改成新的数，按名字排"""
        items = stock.put(stock.put(stock.put({}, "钢笔", 3), "本子", 5), "钢笔", 1)
        self.assertEqual(stock.lines(items), ["本子 5", "钢笔 1"])

    def test_not_enough(self):
        """B-003 不够拿就拒绝，数不变"""
        items = {"钢笔": 3}
        self.assertEqual(stock.take(items, "钢笔", 4), "钢笔只有 3，不够拿 4")
        self.assertEqual(items, {"钢笔": 3})
