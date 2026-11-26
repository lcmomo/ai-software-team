# Codex Configuration

项目级自定义 Agent 配置位于 `.codex/agents/*.toml`。
四个 TOML 是团队角色的维护源，公共默认配置记录角色 ID 与源文件的映射。 [配置合约](../config/README.md)

使用 [通用安装器](../INSTALL.md) 的 `install --dry-run` 预览部署计划并确认安装。用户级 Agent 部署到 `CODEX_HOME` 下的 `agents/`，未设置 `CODEX_HOME` 时使用用户主目录下的 `.codex/agents/`。

Agent 配置只定义角色行为，不构成安全隔离。所有 Agent 继承主会话权限、Provider 和 MCP。
