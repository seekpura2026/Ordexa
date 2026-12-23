# 真实浏览器核心旅程 E2E（{{PROJECT}}）

> 模板说明：本目录只是骨架与清单模板，不含项目业务逻辑，也没有任何已运行或已通过的测试；
> 复制后按实际项目填写，并把真实运行产物放到 `evidence/`。未运行前不得写成“已验证/已通过”。

## 范围与要求

- 一条跨角色/跨阶段的核心用户旅程，经真实 Chromium 驱动真实 UI；不得用 `test_client` 集成测试
  冒充真实浏览器 E2E。
- 固定时钟、确定性数据、无外部网络；测试依赖（Playwright、axe-core 等）写入项目 `requirements.txt`。
- 浏览器使用 `/usr/bin/chromium` 或 `PLAYWRIGHT_CHROMIUM_EXECUTABLE` 指定的可执行文件；
  测试和 README 不绑定某一台机器的精确工具版本、路径或环境细节。
- L2 离线容器无外网、无宿主机 Docker daemon；需要宿主机 Docker/外网的部署冒烟只能作为宿主发布证据。
- 测试令牌使用 `__SC_XXXX` 与 `@pytest.mark.sc`，令牌与测试节点在项目测试中真实声明。

## 运行命令

```sh
# 依赖（示例：按项目实际环境）
pip install -r requirements.txt
# 浏览器
export PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium   # 或确保 /usr/bin/chromium 存在
# 运行核心旅程
{{E2E_COMMAND}}
```

## 文件清单

| 文件 | 用途 | 填写说明 |
| --- | --- | --- |
| `e2e/test_core_journey.py` | 真实浏览器核心旅程测试 | 复制骨架后替换 `{{...}}`，实现真实步骤与断言 |
| `e2e/README.md` | 本说明：运行命令、环境、证据产出 | 更新命令与已知限制 |
| `evidence/{{SCREENSHOT_GLOB}}` | 关键步骤截图（PNG） | 由真实运行产生，绑定提交 `{{HEAD}}` |
| `evidence/{{AXE_JSON_NAME}}` | axe-core 扫描结果 | 含 serious / critical 计数且均为 0 |
| `evidence/{{JOURNEY_REPORT_NAME}}` | 旅程报告 | 步骤、断言、状态轨迹、错误与耗时 |
| `evidence/{{FINAL_TEST_FILE}}` | 最终全量测试输出 | 由最终重跑实际捕获 |

## 旅程步骤与证据对应

| 步骤 | 角色 | 动作 | 预期状态/断言 | 截图 | axe 扫描 |
| --- | --- | --- | --- | --- | --- |
| {{STEP_NO}} | {{ROLE}} | {{ACTION}} | {{ASSERTION}} | `{{SCREENSHOT}}` | `{{AXE_SCAN_LABEL}}` |

## 已知局限

- 未覆盖路径 / 浏览器差异：{{E2E_GAPS}}
- 与 L2 容器环境的差异：{{L2_ENV_DIFF}}
- 是否声称已运行：本模板未运行任何 E2E；仅在填入真实命令与真实运行产物后才可声称结果。
