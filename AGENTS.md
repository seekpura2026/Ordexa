# 在这个仓库里干活的规矩

- 先读 `docs/DESIGN.md`，照它定的文件格式和命令做；觉得它错了就写进交付说明，不要自己改格式。
- 不推送，不加远端。`legacy/v6.3.4/AGENTS.md` 里的自动推送规则作废，不要运行那里的 `autosync.sh`。
- 不改 `legacy/`，只从里面取内容。
- 新工具只用 Python 3.9 标准库。测试放 `tests/`，跑法写在 `tests/README.md`。
