# Phase 4 多项目验收

使用隔离的本机安装和虚构项目验证注册、迁移、规则保留与项目隔离。本页提供可复用的验收方案。表中的证据均为预期，本页状态为 `NOT RUN`。

## 交付与设计

项目内的持久 ID 和本机注册表共同标识项目。已有规则由项目维护。工具仅在需要时生成相对引用或私有建议稿。准备两个不同目录下的 `sample-project` 夹具，其中一个使用 Git，另一个为普通目录。示例内容可为 `fixtures/labels.csv`，两份夹具分别使用 `TAG-001` 和 `TAG-002`。为 Git 夹具添加根规则和 `examples/AGENTS.md`，并先保存这两个合成文件的哈希。

## 验收结果

| 检查项 | 操作 | 合成项目预期 | 状态 |
| --- | --- | --- | --- |
| 初始化和重复注册 | 对第一份夹具预演、确认计划后初始化，再重复注册并运行 `doctor --project PATH` | 项目 ID 稳定，重复操作无额外改动 | NOT RUN |
| 同名与上下文隔离 | 注册第二份夹具，对两份夹具分别运行诊断和检查知识入口 | 显示名可相同，项目 ID 与知识范围独立 | NOT RUN |
| 已有规则 | 比较初始化前后保留的根和示例目录规则哈希 | 两份规则保持原有字节，合入建议写入私有区 | NOT RUN |
| 移动与独立副本 | 使用临时目录模拟移动和复制，分别预览 `--relocate` 与 `--new-id` | 移动保留 ID，独立副本取得新 ID | NOT RUN |
| 注销与恢复 | 预览普通注销和 `--restore-rules`。在夹具中单独验证工具受管规则与人工修改场景 | 普通注销保留项目内容。恢复依据所有权和哈希，冲突需人工处理 | NOT RUN |
| 写入中断 | 在隔离夹具使用自动化测试覆盖中断后的重复操作 | 诊断能定位待处理事务，恢复结果有记录 | NOT RUN |

命令示例中的 `PATH` 代表受控夹具根。从仓库根运行：

```text
sh installer/ai-team init --project PATH --dry-run
sh installer/ai-team doctor --project PATH
python -B -m unittest discover -s tests -p test_projects.py -v
```

Windows 可用 `.\installer\ai-team.ps1` 代替 Shell 入口。计划确认和命令选项见 [项目接入指南](../PROJECT-GUIDE.md)。

## 遗留事项

将原生平台、文件系统、账户权限和符号链接场景逐项记录。写入与中断恢复只针对隔离夹具。实际执行时记录命令、退出码和脱敏证据，并区分 `PASS`、`FAIL`、`BLOCKED` 和 `NOT RUN`。

相关文档见 [兼容性矩阵](COMPATIBILITY-MATRIX.md) 和 [项目管理设计](architecture/PROJECT-MANAGEMENT.md)。
