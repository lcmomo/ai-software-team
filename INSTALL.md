# 安装 AI Software Team

AI Software Team 1.0.0 首发支持 Ubuntu 22.04.3 LTS x86_64、CPython 3.11.18。其他系统、发行版、架构及 Python 组合超出首发范围。Linux 首装需要来自可信发行来源的 Codex CLI 0.172.0（Linux x86_64 musl）。账户 doctor 运行其版本探针。默认从 PATH 查找，或设置 AI_TEAM_CODEX 为绝对可执行路径。版本探针在私有临时目录中运行，不写入实际用户配置目录。显式路径无效时停止，不回退到 PATH。本地 Git 用于 Git 项目的识别和规则检查。

## 从可信来源安装

从已审查的完整 checkout，或含 `config/bundle.lock.json` 的可信 ZIP 解包目录启动。运行前核对发布方提供的 ZIP SHA-256。安装器会验证显式指定制品的文件清单、大小和哈希。哈希校验用于完整性，发布来源需要单独确认。

从可信 ZIP 解包根执行。先用 `doctor` 检查运行环境，核对 `install --dry-run` 的计划后再安装。

在 POSIX Shell 中执行。将安装计划 ID 放入 INSTALL_PLAN。预演和确认使用同一普通账户、工作目录及配置。

```sh
export AI_TEAM_PYTHON=/path/to/python3.11
# 如果不使用 PATH，可设置 AI_TEAM_CODEX 为已验证的绝对可执行路径。
"${AI_TEAM_CODEX-codex}" --version
sh ./installer/ai-team doctor --json
sh ./installer/ai-team install --from "$PWD" --dry-run --json
sh ./installer/ai-team install --from "$PWD" --apply "$INSTALL_PLAN" --json
sh ./installer/ai-team doctor --json
sh ./installer/ai-team list --verbose --json
```

保持同一 HOME 和绝对 CODEX_HOME。未设置 CODEX_HOME 时使用 HOME 下的 .codex。账户诊断检查版本、权限及资产状态，安装后活动版本应为 1.0.0。私有状态目录和文件应由当前账户持有，并分别使用 0700 和 0600。出现冲突或计划过期时，检查实际状态并重新预演。

## 检查与接入

安装后用 `doctor` 核对部署与本机状态。此命令检查路径、工具版本和文件等可读取状态。Codex 会话的发现、枚举、读取、恢复和调用均延期。

以已建好的合成目录 `../sample-project` 为例，在对应的平台入口后运行 `init --project ../sample-project --dry-run`。核对计划并完成初始化后，用 `doctor --project ../sample-project` 检查项目状态。[项目接入指南](PROJECT-GUIDE.md)

个人配置、项目配置和部署路径见 [配置指南](CONFIGURATION.md)。更新、显式恢复与卸载见 [升级指南](UPGRADE.md)。命令与恢复说明见 [安装器说明](installer/README.md)，常见故障见 [排障指南](TROUBLESHOOTING.md)。

## 卸载

保留同一账户及 HOME、CODEX_HOME，从可信解包根运行 `sh ./installer/ai-team uninstall --dry-run --json`。检查待移除项并把计划 ID 放入 REMOVE_PLAN，再执行 `sh ./installer/ai-team uninstall --apply "$REMOVE_PLAN" --json`。随后 `sh ./installer/ai-team list --verbose --json` 应报告空活动版本和空资产列表。个人配置、知识、项目登记、项目文件和非受管文件按合同保留。历史、备份和锁可能保留。升级、回滚、旧部署接管及真实用户迁移仅保留参考说明，首发承诺覆盖新装、基本使用和卸载。
