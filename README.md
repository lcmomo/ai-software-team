# AI Software Team 1.0

面向个人开发者和小型研发团队的 AI Agent 协作框架，以 Codex 为首个执行引擎。当前仓库提供团队安装、项目管理及知识提取与人工晋升。 [版本](VERSION) · [安装指南](INSTALL.md) · [项目接入指南](PROJECT-GUIDE.md) · [知识管理指南](KNOWLEDGE-GUIDE.md)

团队能力由本仓库维护，个人偏好和项目注册信息保存在本机，每个项目独立维护规则、任务和知识。 [架构总览](docs/architecture/OVERVIEW.md)

## 设计原则

- 一个主控入口（Codex 主会话）+ 四个专业 Subagent。
- 主控负责接收需求、拆解、派工、汇总和向用户申请审批。
- 产品、架构、研发、测试四个角色职责隔离。
- 子 Agent 沿用主会话的 Provider、MCP 和实际工具授权，角色配置定义工作职责。
- 任何高风险操作都必须由用户明确确认。
- 按只读调研、需求确认、方案批准、实现和独立验收推进。 [团队工作流](workflows/README.md)

## 目录

| 路径 | 用途 |
| --- | --- |
| [团队规则](AGENTS.md)、[工作流](workflows/README.md) | 主控规则、阶段审批、交接及质量约定 |
| [Agent 源](.codex/agents/)、[Skills 源](.agents/skills/) | 四个角色与五个 Skills 的维护位置 |
| [项目规则模板](templates/PROJECT_AGENTS.md)、[公共知识](knowledge/shared/README.md) | 通用项目规则及经维护者审核的共享知识 |
| [配置](CONFIGURATION.md)、[合成示例](examples/README.md) | 默认配置、优先级、JSON Schema、发布输入与样例 |
| [安装器](installer/README.md) | PowerShell 和 POSIX Shell 入口及 Python 核心 |
| [测试](tests/README.md)、[架构决策](docs/adr/README.md) | 结构、安装、项目接入和知识晋升的回归检查及已批准架构 |
| [升级](UPGRADE.md)、[排障](TROUBLESHOOTING.md) | 更新、回滚、旧资产接管及故障处理 |
| [变更记录](CHANGELOG.md)、[发布准备](docs/RELEASE-READINESS.md)、[候选版验收方案](docs/PHASE-7-ACCEPTANCE.md) | 版本变化和发布前的检查步骤 |

## 结构验证与清单预览

在仓库根目录用 Python 3.11+ 运行结构测试并预览发布文件清单。其他测试及其适用范围见 [测试指南](tests/README.md)。

```text
python -B -m unittest discover -s tests -p test_repository.py -v
python -B scripts/build_bundle_manifest.py
```

发布输入按 [显式文件清单](config/bundle-files.json) 选取，生成的清单包含版本、文件大小和 SHA-256。个人配置和项目知识留在各自的本地范围。 [清单生成及检查用法](config/README.md)

## 快速开始

先确认 Python 和 Codex CLI 可用，再从团队仓库根目录运行。示例使用位于仓库旁边的虚构项目 `sample-project`。请先准备该目录，或换成你明确选定的项目目录。分别查看安装和初始化的预演结果，核对后再执行对应的写入命令。若命令返回需确认的计划，按 [安装指南](INSTALL.md) 或 [项目接入指南](PROJECT-GUIDE.md) 使用相同选项和对应的计划 ID。

### Windows

在 PowerShell 中执行。

```powershell
$project = '../sample-project'
.\installer\ai-team.ps1 doctor
.\installer\ai-team.ps1 install --dry-run
.\installer\ai-team.ps1 install
.\installer\ai-team.ps1 init --project $project --dry-run
.\installer\ai-team.ps1 init --project $project
.\installer\ai-team.ps1 doctor --project $project
```

### macOS / Linux

使用 POSIX Shell 执行。

```sh
project='../sample-project'
sh installer/ai-team doctor
sh installer/ai-team install --dry-run
sh installer/ai-team install
sh installer/ai-team init --project "$project" --dry-run
sh installer/ai-team init --project "$project"
sh installer/ai-team doctor --project "$project"
```

安装器部署四个 Agent 和五个 Skills。项目初始化保留已有规则，当根目录的 `AGENTS.md` 和 `AGENTS.override.md` 均不存在时，根据 [通用项目模板](templates/PROJECT_AGENTS.md) 生成使用相对引用的根规则。安装和项目诊断完成后，可从项目根打开新的 Codex 会话，按 [团队工作流](workflows/README.md) 提交任务。

`doctor` 核对本机配置及文件状态。角色和 Skill 的运行时发现与实际调用需要在合成项目中单独验证。 [运行时验证方案](docs/PHASE-6-ACCEPTANCE.md)

## 模型

Agent TOML 不写死模型，默认继承主会话模型和 Provider。这样可继续使用你当前已配置且能正常工作的 Codex Provider。确认当前 Provider 支持目标模型和 Subagents 后，再统一调整模型配置。
