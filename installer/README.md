# 安装与维护 AI Software Team

Windows 的 PowerShell 入口与 macOS、Linux 的 POSIX Shell 入口调用同一套 Python 安装器。[兼容性矩阵](../docs/COMPATIBILITY-MATRIX.md) 列出待验证场景，表格当前为 `NOT RUN`。

## 启动

需要 Python 3.11+ 和可从 PATH 启动的 Codex CLI。从可信的完整 checkout 或解包根目录运行以下预演和安装命令。核对计划后再执行安装。若计划需要确认，按下文使用计划 ID。

```powershell
.\installer\ai-team.ps1 doctor
.\installer\ai-team.ps1 install --dry-run
.\installer\ai-team.ps1 install
.\installer\ai-team.ps1 list --json
```

```sh
sh installer/ai-team doctor
sh installer/ai-team install --dry-run
sh installer/ai-team install
sh installer/ai-team list --json
```

设置 `AI_TEAM_PYTHON` 可显式选用另一个本机 Python。入口确认版本后原样转发参数。个人目录由账户主目录解析，Agents 使用 `CODEX_HOME` 或默认 `~/.codex`，Skills 使用 `~/.agents/skills`。

## 操作

| 命令 | 用途 |
| --- | --- |
| `install` | 从入口所在的可信 checkout 或制品安装。可用 `--from PATH` 选用带已生成发布清单的本地制品 |
| `install --adopt-legacy` | 预览接管与共享源原始字节匹配的旧 Agent。核对计划后使用 `--apply PLAN_ID` |
| `update [--from PATH]` | 更新到选定版本，或应用当前个人角色覆盖。更换版本通常会移除旧版本运行文件，先预览再用 `--apply PLAN_ID` 执行 |
| `update --rollback` | 预览回到上一个可用部署快照。使用相同命令加 `--apply PLAN_ID` 确认 |
| `doctor`、`list` | 查看 Python、Codex、部署、冲突、恢复状态及本机项目摘要 |
| `uninstall` | 预览卸载，追加 `--apply PLAN_ID` 执行已核对的计划 |

写操作支持 `--dry-run`。命令支持 `--json`。确认执行计划时，使用 `--apply PLAN_ID`，并用输出中的计划 ID 替换占位符。如果预演使用了 `--dry-run`，先移除该选项，再保留原命令的其他参数。目标文件或源内容变化会导致原计划失效。已绑定一个活动安装时，先根据原 `CODEX_HOME` 完成卸载，再更换目标。

事务中断后，`doctor` 会报告待恢复状态。确认后运行 `install --recover`，恢复命令只处理上次事务，随后可重试原操作。退出码 4 表示已补偿恢复到事务前的部署，退出码 5 表示仍有待恢复事项。历史记录可追踪写入与补偿。回滚还原文件字节，原 ACL 或时间戳不在快照范围。空目录、恢复记录和备份可能保留。

日常引擎诊断查询 Codex 版本，`doctor --project PATH` 执行指定项目的只读检查。`doctor --runtime` 将运行时发现报告为 `NOT RUN`。角色与 Skill 的发现及调用具有独立的 [验证方案](../docs/PHASE-6-ACCEPTANCE.md)。

安装器维护已授权的角色、Skill 和运行文件，本机 Provider、MCP、登录及会话继续由 Codex 管理。安装日志、原件备份和个人配置位于 `~/.ai-team/`。卸载后可继续查阅个人知识、项目注册表及部署历史。运行级诊断、路径与恢复细节见 [安装器设计](../docs/architecture/INSTALLER-DESIGN.md)。

按 [项目接入指南](../PROJECT-GUIDE.md) 预演并登记已有项目，保留其根规则和嵌套规则。需接管旧 Agent 时，参见 [升级指南](../UPGRADE.md)。

个人或项目知识的提取、审核、晋升与撤回使用 `knowledge` 子命令。 [知识提取与晋升](../KNOWLEDGE-GUIDE.md)
