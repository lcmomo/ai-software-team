# ADR-001 三层边界与 Codex 适配

- 日期 2026-11-20
- 状态 已采用

## 背景

四个角色使用 Codex TOML，五个 Skills 使用可迁移的 `SKILL.md`。团队需要维护一份共享能力源，个人偏好和各项目的规则、任务与知识则各自存放。安装方式需要适配 PowerShell 与 POSIX Shell。

## 选项与决定

可迁移角色到独立中性格式，也可以保留现有最小 TOML 字段，由适配器转换。首版选择保留 `.codex/agents/` 和 `.agents/skills/` 作为共享维护源。适配器把角色解析为内部数据，安装时生成派生文件。工作流、模板和知识保留引擎中性的文档格式。

明确分开团队仓库、`<home>/.ai-team` 和业务项目根。Python 标准库承载核心，平台入口只转发。Codex 原生 Provider、MCP 和登录由用户在 Codex 管理。

## 后果

共享 Agent 文件仍使用少量 Codex 命名约定。未来适配其他引擎时增加相应渲染层，沿用内部角色字段。团队工作区可能同时发现源文件及用户安装副本，需报告同名来源并测试真实解析行为。

配置和路径约定见 [配置契约](../architecture/CONFIGURATION.md) 与 [三层目录结构](../architecture/DIRECTORY-STRUCTURE.md)。平台检查方式见 [验证基线模板](../BASELINE.md)。
