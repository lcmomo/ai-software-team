# 安装与维护 AI Software Team

AI Software Team 1.0.0 首发支持 Ubuntu 22.04.3 LTS x86_64、CPython 3.11.18。其他系统、发行版、架构及 Python 组合超出首发范围。

## 启动

Linux 首装需要来自可信发行来源的 Codex CLI 0.172.0（Linux x86_64 musl）。账户 doctor 运行其版本探针。默认从 PATH 查找，或设置 AI_TEAM_CODEX 为绝对可执行路径。显式路径无效时停止，不回退到 PATH。正式实包命令及计划确认步骤见 [安装指南](../INSTALL.md)。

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

日常引擎诊断查询 Codex 版本，`doctor --project PATH` 执行指定项目的只读检查。`doctor --runtime` 将运行时发现报告为 `NOT RUN`。Codex 会话的发现、枚举、读取、恢复和调用均延期。

安装器维护已授权的角色、Skill 和运行文件，本机 Provider、MCP、登录及会话继续由 Codex 管理。安装日志、原件备份和个人配置位于 `~/.ai-team/`。卸载后可继续查阅个人知识、项目注册表及部署历史。运行级诊断、路径与恢复细节见 [安装器设计](../docs/architecture/INSTALLER-DESIGN.md)。

按 [项目接入指南](../PROJECT-GUIDE.md) 预演并登记已有项目，保留其根规则和嵌套规则。升级、回滚、旧资产接管与复杂恢复属于参考路径，超出 1.0.0 首发承诺。

个人或项目知识的提取、审核、晋升与撤回使用 `knowledge` 子命令。 [知识提取与晋升](../KNOWLEDGE-GUIDE.md)
