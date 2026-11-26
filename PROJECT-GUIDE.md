# 项目接入指南

先按 [安装指南](INSTALL.md) 完成当前团队版本的安装。项目注册信息保存在本机个人配置中，项目任务和知识保存在选中的项目目录。

## 初始化、诊断和列表

接受独立 Git worktree 根目录或非 Git 项目目录。AI Software Team 1.0.0 首发支持 Ubuntu 22.04.3 LTS x86_64、CPython 3.11.18。其他系统、发行版、架构及 Python 组合超出首发范围。

```sh
sh ./installer/ai-team init --project "$PROJECT" --dry-run --json
sh ./installer/ai-team init --project "$PROJECT" --apply "$INIT_PLAN" --json
sh ./installer/ai-team doctor --project "$PROJECT" --json
sh ./installer/ai-team list --verbose --json
```

将 PROJECT 设置为项目根目录，将 INIT_PLAN 替换为预演返回的计划 ID。Codex 会话的发现、枚举、读取、恢复和调用均延期。

- 初始化生成 `.ai-team/project.json` 和项目上下文目录，并将一个持久项目 UUID 注册到本机。重复初始化保持原项目和记录。不同目录中的同名项目有各自的 UUID。
- 技术栈结果是从项目清单、锁文件和构建配置推断的线索，保存在 `stack`。例如检测到 `go.mod` 会记录 Go 证据。工具不会运行构建命令。若移植到另一台机器，可在对应项目根重新注册。
- 根目录没有规则时生成 `AGENTS.md`，其中使用项目内相对路径。已有根规则、覆盖文件及嵌套规则保留原字节，私有建议稿在 `.ai-team/local/` 下。已有根覆盖文件时，诊断指出它是该层规则入口。
- `doctor --project PATH` 检查指定项目的配置、注册匹配、规则和私有边界。在已注册项目目录运行无参数的 `doctor`，可检查当前所属项目。 `list` 输出注册摘要，加入 `--verbose` 会显示本机路径。

## 管理已有规则和目录

| 操作 | 命令 |
| --- | --- |
| 预览合入团队规则片段 | `init --project PATH --integrate-rules` |
| 预览更新已移动的项目路径 | `init --project NEW_PATH --relocate` |
| 预览为独立副本分配新 UUID | `init --project COPY_PATH --new-id` |
| 预览注销项目 | `remove --project PATH` |
| 预览注销并恢复工具管理的根规则 | `remove --project PATH --restore-rules` |

核对预览后，用相同命令与选项加 `--apply PLAN_ID`。预览依据的项目文件、路径或注册数据变化后，需要重新预览。普通注销只移除本机登记，保留业务文件、规则、任务和知识。规则恢复需要本机所有权记录和一致的当前哈希。已离线项目可按原登记路径注销。

若写入被中断，`doctor` 会报告待恢复事务。核对项目路径后，可执行 `init --project PATH --recover`，随后重试原操作。事务日志和备份只在私有状态范围维护。 [事务与隔离](docs/architecture/PROJECT-MANAGEMENT.md)

需要复用项目经验时，从明确选定的项目资料起草脱敏知识，由有权限的用户核对具体内容与目标受众。 [知识提取与晋升](KNOWLEDGE-GUIDE.md)

## 合成项目示例

以虚构的标签生成器 `sample-project` 为例。在根 `AGENTS.md` 中记录适用于整个项目的约定，在 `examples/AGENTS.md` 中约定示例标签使用 `TAG-` 前缀。将规则引用写成项目内的相对路径，便于移动项目或在另一台机器上接入。

将 `PATH` 替换为合成项目根，先运行 `init --project PATH --dry-run` 检查计划。注册后可用 `doctor --project PATH` 检查规则识别情况，并比对注册前后的规则文件以确认内容保留。更多检查步骤见 [Phase 4 多项目验收方案](docs/PHASE-4-ACCEPTANCE.md)。
