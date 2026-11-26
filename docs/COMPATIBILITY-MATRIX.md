# 兼容性矩阵

按原生平台登记实际结果。表格为模板，所有检查均以 `NOT RUN` 开始。Windows 上的 POSIX Shell 结果可单独登记其宿主和 Shell。

| 检查项 | Windows PowerShell | macOS 原生 | Linux 原生 | 合成验收依据 |
| --- | --- | --- | --- | --- |
| CLI 启动 | NOT RUN | NOT RUN | NOT RUN | 入口帮助与退出码 |
| 安装、重跑、卸载 | NOT RUN | NOT RUN | NOT RUN | 隔离账户中的部署文件和重复运行结果 |
| 更新与回滚 | NOT RUN | NOT RUN | NOT RUN | 计划 ID、快照哈希与恢复诊断 |
| 注册、多项目隔离与规则恢复 | NOT RUN | NOT RUN | NOT RUN | 虚构 `sample-project` 和另一份同名夹具的 ID、规则哈希及诊断结果 |
| 权限、链接和非 ASCII 路径 | NOT RUN | NOT RUN | NOT RUN | 受控路径的执行状态与错误类型 |
| Agent 和 Skill 文件 | NOT RUN | NOT RUN | NOT RUN | 安装清单、文件哈希及模板引用检查 |
| 运行时发现与实际调用 | NOT RUN | NOT RUN | NOT RUN | 分别记录项目级和用户级发现，再记录独立的合成任务调用 |
| 知识隔离与人工晋升 | NOT RUN | NOT RUN | NOT RUN | 虚构标签标记及输出范围比对 |

单项记录包括版本、命令、退出码、证据位置及 `PASS`、`FAIL`、`BLOCKED` 或 `NOT RUN`。平台、权限或会话限制应附原因。命令和验收边界见 [自动化与兼容性验收](PHASE-6-ACCEPTANCE.md)。
