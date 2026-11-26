# 配置指南

本项目使用 UTF-8 JSON 和整数 `schemaVersion: 1`。团队版本单独采用 SemVer。配置字段和校验规则见 [Schema 索引](config/README.md)，可参考 [合成样例](examples/README.md)。

| 作用域 | 文件或目录 | 用途 |
| --- | --- | --- |
| 团队 | `config/defaults.json` | 四个角色与五个 Skills 的公共来源 |
| 个人 | `<home>/.ai-team/personal/profile.json` | 模型偏好、角色覆盖、Provider/MCP 别名及技术偏好 |
| 个人 | `<home>/.ai-team/personal/projects.json` | 本机项目 UUID 和路径的注册表 |
| 项目 | `<project>/.ai-team/project.json` | 项目标识、初始化版本、规则及技术栈线索 |
| 私有运行 | `<home>/.ai-team/state/` 和项目 `.ai-team/local/` | 所有权、审批、备份、事务与恢复记录 |

## 路径和优先级

- Agents 部署到 `CODEX_HOME/agents`，未配置时用 `<home>/.codex/agents`。`CODEX_HOME` 应为规范的本机绝对路径。Skills 部署到 `<home>/.agents/skills`。个人 Profile 在 `<home>/.ai-team/`。
- 模型先用个人角色 `model`，再用个人 `defaultModel`，最后继承 Codex 会话。角色显式填写 `model: null` 表示该角色直接继承会话。
- `enginePreferences` 的 Provider/MCP 标签只记录本地偏好。Provider、服务、凭证和登录在 Codex 自身配置中维护。项目规范决定该项目的工作要求。
- 显式 `--project` 选择一个项目。无参数的项目诊断在已注册项目中按当前目录定位。Codex 规则仍遵从原生的根目录、子目录和 override 发现机制。

若个人配置改变，可预览并运行 `update` 应用角色覆盖。将凭证、会话、注册表、机器路径和个人资料保留在本机。 [字段级契约和优先级](docs/architecture/CONFIGURATION.md)
