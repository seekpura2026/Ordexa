"""让各个测试文件找得到 tests/support.py 和 tool/。"""
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(TESTS), str(TESTS.parent / "tool")]
