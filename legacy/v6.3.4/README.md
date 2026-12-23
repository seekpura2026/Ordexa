# EngForge / engineering-delivery

把 PRD + 技术设计/API 编译成可验证、可执行的一体施工包（Claude Code Skill）。

## 安装：只装运行时

仓库分为“运行时”和“历史证据”两层，git clone 下来的内容不等于都要装。

| 路径 | 是否安装 | 内容 |
|---|---|---|
| `SKILL.md` | 是 | skill 入口 |
| `references/` | 是 | 规范、语义规划、E2E、UX、审计等运行参考 |
| `templates/` | 是 | 施工包模板与 `checks/` 生成器/验证器 |
| `scripts/` | 是 | 发布与同步脚本 |
| `SKILL_VERSION.json` / `SKILL_VERIFY.json` | 是 | 版本与验证身份 |
| `CHANGELOG.md` | 是 | 版本记录 |
| `docs/` | 否 | 历史审计/发布/计划/回归证据 |
| `dist/` | 否 | 发布 zip 与 sha256 |
| `AGENTS.md`、`README.md` | 是 | 仓库与安装维护说明 |

推荐用发布物安装，不拉历史。升级时先删除旧目录，不要在旧目录上直接
`unzip`（`-q` 遇到已存在文件会跳过，非交互下会静默留在旧版本）：

```bash
rm -rf ~/.claude/skills/engineering-delivery
mkdir -p ~/.claude/skills/engineering-delivery
unzip -q <release.zip> -d ~/.claude/skills/engineering-delivery
```

也可以 clone 后只保留运行时：

```bash
git clone https://github.com/seekpura2026/EngForge.git engineering-delivery
rm -rf engineering-delivery/.git engineering-delivery/docs engineering-delivery/dist
```

保留 `docs/` 也不影响运行：skill 只加载 `SKILL.md` 与它引用的
`references/`、`templates/`；`docs/` 不在发布 zip 内。

## 验证

```bash
python3 -I templates/package/checks/verify_skill.py
python3 -I templates/package/checks/fixtures/run_fixtures.py
python3 -I templates/package/checks/verify_spec_coverage.py --strict
```

## 发布

`SKILL_VERSION.json` 是版本真源。构建确定性发布包：

```bash
python3 -I scripts/build_release.py
```

产物写入 `dist/`；`docs/`、`dist/`、历史 `AUDIT_*` 不会进入 zip。

## 历史证据

- 审计：`docs/audits/`
- 发布说明：`docs/releases/`
- 计划：`docs/plans/`
- 回归/兼容：`docs/regressions/`
- 索引与旧路径映射：`docs/README.md`

历史包与历史证据只读；v6 只对新建包负责。
