# AI Software Team 1.0.0

提供本地配置、Agent 和 Skill 文件部署、项目接入与诊断、安装和卸载。AI Software Team 1.0.0 首发支持 Ubuntu 22.04.3 LTS x86_64、CPython 3.11.18。其他系统、发行版、架构及 Python 组合超出首发范围。Codex 会话的发现、枚举、读取、恢复和调用均延期。

[版本](VERSION) · [安装指南](INSTALL.md) · [项目接入指南](PROJECT-GUIDE.md)

团队能力由本仓库维护，个人偏好和项目注册信息保存在本机，每个项目独立维护规则、任务和知识。 [架构总览](docs/architecture/OVERVIEW.md)

## 设计原则

- 一个主控入口和四种角色定义。
- 主控负责接收需求、拆解、派工、汇总和向用户申请审批。
- 产品、架构、研发、测试四个角色职责隔离。
- 角色配置定义工作职责。实际工具权限由 Codex 环境控制。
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

Linux 首装需要来自可信发行来源的 Codex CLI 0.172.0（Linux x86_64 musl）。账户 doctor 运行其版本探针。默认从 PATH 查找，或设置 AI_TEAM_CODEX 为绝对可执行路径。显式路径无效时停止，不回退到 PATH。从可信 ZIP 的解包根按 [安装指南](INSTALL.md) 校验并完成安装。按 [项目接入指南](PROJECT-GUIDE.md) 预演、确认和诊断项目。

## 模型

Agent TOML 不写死模型，默认继承主会话模型和 Provider。这样可继续使用你当前已配置且能正常工作的 Codex Provider。确认当前 Provider 支持目标模型和 Subagents 后，再统一调整模型配置。
