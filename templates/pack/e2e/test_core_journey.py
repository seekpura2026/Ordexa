"""模板骨架：真实浏览器核心旅程（Playwright + axe-core）。

复制到实际开发包后按项目填写所有 ``{{...}}`` 占位符。这是骨架，不含项目业务逻辑，
也不代表任何测试已运行或通过；运行前请先把依赖写入项目 ``requirements.txt``。
"""
import json
import os
from pathlib import Path

import pytest

PACK_ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = PACK_ROOT / "evidence"


def chromium_executable():
    """浏览器路径：优先 PLAYWRIGHT_CHROMIUM_EXECUTABLE，其次 /usr/bin/chromium。"""
    return os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or "/usr/bin/chromium"


def save_axe(page, label):
    """对当前页面运行 axe-core，并返回可写入 evidence/axe-results.json 的记录。

    实际项目中需要把 axe-core 脚本注入页面（或通过 add_script_tag 加载本地副本），
    并把汇总写入 evidence/ 下的 axe*.json；下面只是字段骨架。
    """
    raise NotImplementedError("模板骨架：按项目接入本地 axe-core 脚本后实现")


@pytest.mark.sc("__SC_XXXX")
def test_core_journey_placeholder():
    """模板骨架：填入真实跨角色核心旅程与断言；未实现前保持 skip，不得声称已通过。"""
    pytest.skip("模板骨架：尚未实现真实浏览器核心旅程")
