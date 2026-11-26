# 配置契约与优先级

## 格式和 Schema

结构化配置使用 UTF-8 JSON，公共契约为 JSON Schema Draft 2020-12。每种文档分别声明 `schemaVersion: 1`，Schema 对象默认拒绝未知字段。SemVer 团队版本与整数 Schema 版本独立。使用不支持的 Schema 版本、重复键、非法 Unicode 或其他无效值时在预检中报错，保留现有输入文件。 [公共 Schema](../../config/schemas/)

| 文件 | v1 必填字段 | 可选字段与约束 |
| --- | --- | --- |
| `config/defaults.json` | `schemaVersion`、`engine`（`"codex"`）、`roles`、`skills` | `roles` 从四个固定 role ID 映射到源相对路径。 `skills` 为五个唯一 skill ID；模型默认值缺省 |
| `personal/profile.json` | `schemaVersion` | `defaultModel`、`agentOverrides`、`enginePreferences`、`technicalPreferences`。个人知识单独存放，配置不引用其他项目 |
| `personal/projects.json` | `schemaVersion`、`projects` | 每项含 `projectId`、`root`、`displayName`、`registeredAt`。`projectId` 为 UUIDv4，`root` 是规范绝对路径，ID/根均唯一 |
| 项目 `.ai-team/project.json` | `schemaVersion`、`projectId`、`displayName`、`initializedAt`、`teamVersion`、`ruleMode`、`stack` | `ruleMode` 取 `generated`、`existing` 或 `integrated`。`stack` 是由 `kind`、`root`、`evidence[]` 组成的数组；识别结果待评审，支持空数组 |
| 项目 `.ai-team/local/<installationId>/state.json` | `schemaVersion`、`projectId`、`transactionId`、`rule` | `rule` 含 `owner`（`external`、`created` 或 `integrated`）、`path`、`originalSha256`、`appliedSha256`、`backupId`。不存在的值用 `null`。内含备份的位置保持在同一私有目录 |
| `config/bundle.lock.json` | `schemaVersion`、`teamVersion`、`files` | 文件项含 `path`、`size`、`sha256`。`VERSION` 与 `teamVersion` 一致。锁文件独立校验，文件清单不包含自身 |
| `state/identity.json` | `schemaVersion`、`installationId` | `installationId` 为本机状态根首次写入时生成并持续持有的 UUIDv4 |
| `state/install.json` | `schemaVersion`、`teamVersion`、`transactionId`、`roots`、`files` | `roots` 为规范绝对根的固定映射，文件项含 `rootId`、`path`、`sha256`、`owner`。显式接管项另有 `originalBackupId` 与原始哈希，逻辑根及状态见 [安装器设计](INSTALLER-DESIGN.md) |

时间为以 `Z` 结尾的 UTC RFC 3339，哈希为 64 位小写十六进制 SHA-256，事务及备份标识使用 UUIDv4。文件路径用 `/` 分隔的相对字符串，项目组件根额外允许 `.`。Schema 校验结构和字面格式。日期的实际有效性、重复 JSON 键、各记录的唯一 ID 与路径、文件系统大小写或链接冲突和物理边界由运行时预检负责。私有配置和原始错误内容只在本机受控范围读取。CLI 报告字段、类型和状态码，隐去敏感值。

个人配置示例，其中设置值均为合成数据：

```json
{
  "schemaVersion": 1,
  "agentOverrides": {
    "architect": {
      "model": null,
      "instructionsAppend": "方案中列出最小回滚步骤。"
    }
  },
  "enginePreferences": {
    "providerLabel": "work",
    "mcpServiceLabels": ["docs"]
  },
  "technicalPreferences": {
    "stack": ["Python"],
    "coding": ["先查项目已有规范"]
  }
}
```

## 字段级加载规则

| 值 | 解析次序与效果 |
| --- | --- |
| 用户主目录与个人根 | 系统账户主目录由 `Path.home()` 解析，团队私有根为 `<home>/.ai-team`。同一用户只管理一套活动安装 |
| Codex Home | 非空 `CODEX_HOME` → `<home>/.codex`。v1 要求显式值为绝对路径。状态根不随 Codex Home 改变 |
| Skills 用户根 | 由 Codex 适配器按官方用户发现位置解析为 `<home>/.agents/skills`，独立于 `CODEX_HOME` |
| 项目 | 显式 `--project PATH` → 当前目录所属的已注册根，适用于允许省略参数的只读检查。没有匹配时报告状态；具体匹配规则见 [项目管理](PROJECT-MANAGEMENT.md) |
| 角色 ID、职责和交接协议 | 共享 TOML 为角色定义源，个人字段只能追加说明及选择模型。项目只能提供当前任务约束和项目规范。共享角色 ID、共享职责及审批由工作流保留 |
| 子 Agent 模型 | 个人对应 role 的 `model` → 个人 `defaultModel` → Codex 会话继承。角色 `model: null` 明确选择会话继承。缺省时生成 TOML 省略 `model` 键 |
| Provider/MCP/技术偏好 | `enginePreferences` 只接受 `providerLabel`、`mcpServiceLabels[]` 的本地别名，CLI 不解析 Provider/MCP 配置或写入引擎配置。`technicalPreferences` 的 `stack[]`、`coding[]` 仅供用户显式参考，项目规范决定项目实践 |
| 可见规则 | Codex 原生指令链仍生效，项目管理明确报告根规则、override 和嵌套规则。团队工具不设置全局 `AGENTS.md` 或修改 Codex 指令优先级 |

`agentOverrides` 的键必须是共享 role ID，值只接受 `model`（非空字符串或 `null`）和 `instructionsAppend`（文本）。每个对象逐字段应用；项目文件不能改写个人配置、角色文件或会话。安装器验证字段，并展示涉及的角色 ID 与覆盖类型。实际模型对当前 Provider 的可用性留给经批准的运行验证。Profile 不接受 URL、API Key、Token、命令或任意 Codex 配置片段作为结构化引擎设置。自由文本也只在本机存放。

## Codex Agent 和 Skill 适配

- TOML 的 `name`、`description`、`developer_instructions` 转换成内部角色对象，文件名和 role ID 的映射沿用现状。未启用覆盖时保留原字节，以识别旧部署。启用覆盖时由适配器安全转义并回读，验证角色 ID 和内容。
- 适配器将每个 Skill 目录及允许的依赖部署到对应用户级目录。`requirement-analysis`、`architecture-design`、`test-acceptance` 各自使用生成的包内参考文件。源码工作区继续使用同一公共模板。Skills 中的项目路径必须从当前项目获得。
- 计划检查目标文件名、TOML 的真实 `name`、Skill frontmatter 及项目根或当前工作目录一路到根的同名定义。源团队 checkout 与已安装派生副本可同时被 Codex 看见，由诊断指出重复及来源。工具不依赖特定优先级，也不编辑用户的禁用或信任设置。
- `doctor` 区分文件存在与运行发现。至少验证默认及自定义 `CODEX_HOME`、同名角色/Skill、嵌套目录与新会话。官方路径是设计依据，版本和客户端差异用真实环境复核。 [Codex Subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents) · [Codex Skills](https://learn.chatgpt.com/docs/build-skills) · [Codex 项目指令](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
