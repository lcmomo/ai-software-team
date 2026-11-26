# 安装 AI Software Team

准备 Python 3.11+ 和 PATH 中的 Codex CLI。Windows 入口使用 PowerShell，macOS 和 Linux 入口使用 POSIX Shell。Git 项目的初始化和私有目录检查还需要 Git。[兼容性矩阵](docs/COMPATIBILITY-MATRIX.md) 列出各平台待验证的场景，当前表格状态为 `NOT RUN`。

## 从可信来源安装

从已审查的完整 checkout，或含 `config/bundle.lock.json` 的可信 ZIP 解包目录启动。运行前核对发布方提供的 ZIP SHA-256。安装器会验证显式指定制品的文件清单、大小和哈希。哈希校验用于完整性，发布来源需要单独确认。

从解包根或 checkout 根执行。先用 `doctor` 检查运行环境，核对 `install --dry-run` 的计划后再安装。

Windows 使用 PowerShell。

```powershell
.\installer\ai-team.ps1 doctor
.\installer\ai-team.ps1 install --dry-run
.\installer\ai-team.ps1 install
.\installer\ai-team.ps1 doctor
.\installer\ai-team.ps1 list
```

macOS/Linux 使用以下命令。

```sh
sh ./installer/ai-team doctor
sh ./installer/ai-team install --dry-run
sh ./installer/ai-team install
sh ./installer/ai-team doctor
sh ./installer/ai-team list
```

当有多套 Python 或 Windows 的 `python.exe` 只是应用商店别名时，将 `AI_TEAM_PYTHON` 设置为可用解释器的完整路径后重试。指定另一份解包目录时，在安装命令加上 `--from PATH` 并保留其中的锁文件。若计划需要确认，执行安装时保留预演使用的其他选项，将 `--dry-run` 换成 `--apply PLAN_ID`。

## 检查与接入

安装后用 `doctor` 核对部署与本机状态。此命令检查路径、工具版本和文件等可读取状态。角色或 Skill 的运行时发现及实际调用由 [验收方案](docs/PHASE-6-ACCEPTANCE.md) 单独验证。

以已建好的合成目录 `../sample-project` 为例，在对应的平台入口后运行 `init --project ../sample-project --dry-run`。核对计划并完成初始化后，用 `doctor --project ../sample-project` 检查项目状态，再从项目根打开新的 Codex 会话。[项目接入指南](PROJECT-GUIDE.md)

个人配置、项目配置和部署路径见 [配置指南](CONFIGURATION.md)。更新、显式恢复与卸载见 [升级指南](UPGRADE.md)。命令与恢复说明见 [安装器说明](installer/README.md)，常见故障见 [排障指南](TROUBLESHOOTING.md)。
