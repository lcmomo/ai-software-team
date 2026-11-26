# Phase 6 自动化与兼容性验收

使用隔离安装目录与虚构的 `sample-project`。可在项目中加入 `fixtures/labels.csv`，其唯一数据值为虚构标识 `TAG-001`。

## 测试计划

在公开源文件根目录用 Python 3.11+ 运行全量测试。`python` 应解析到相应版本的解释器，macOS 和 Linux 可使用 `python3`。

```text
python -B -m unittest discover -s tests -p "test_*.py" -v
```

完整公开套件计划包含 `tests/test_repository.py`、`tests/test_installer.py`、`tests/test_projects.py`、`tests/test_knowledge.py` 和 `tests/test_package_release.py`。安装器迁移用例自行生成旧规则、Agent 和知识夹具。打包测试在临时目录中验证 ZIP 写入逻辑。

发现命令会略过缺失文件。验收时须核对实际发现的模块与上述五个模块一致。缺失模块的执行结果记为 `NOT RUN`，对应验收项记为 `BLOCKED`，并记录原因。

Windows PowerShell、原生 macOS 和原生 Linux 各执行一次全量测试。用本平台入口检查启动与诊断，并在隔离的用户及项目目录中运行诊断。

Windows PowerShell

```powershell
.\installer\ai-team.ps1 --help
.\installer\ai-team.ps1 doctor --runtime --json
```

原生 macOS 和 Linux 的 POSIX Shell

```sh
sh installer/ai-team --help
sh installer/ai-team doctor --runtime --json
```

使用 Windows 上的 POSIX Shell 时，记录实际宿主及 Shell。Git 项目检查需要本地 Git。权限和链接检查按原生平台执行，并记录命令或文件系统限制引起的跳过。

## 实际执行结果

| 验收项 | 执行方法与合成预期 | 状态 |
| --- | --- | --- |
| 公共源、安装与打包逻辑 | 跑全量测试。用隔离账户路径检查首次安装、重复安装、更新、回滚和卸载 | NOT RUN |
| 路径和权限 | 使用空格、非 ASCII 临时目录和故意不可写的目标检查诊断与停止行为 | NOT RUN |
| 项目接入与迁移 | 对两份合成夹具运行项目测试。只有选中项目进入上下文 | NOT RUN |
| 知识隔离 | 用带合成标记的 Markdown 验证来源、受众和人工审批边界 | NOT RUN |
| Codex Agent 与 Skill 文件 | 检查隔离安装下的配置、相对引用及目标目录 | NOT RUN |
| Codex 运行时发现 | 分别验证项目级与用户级发现。记录会话、作用域和发现证据 | NOT RUN |
| 角色和 Skill 实际执行 | 在另行授权的隔离运行环境执行无敏感数据的最小任务 | NOT RUN |

按实际使用的候选版本、操作系统、Python 版本、Shell、命令、退出码、测试计数与证据位置登记。结果记录到 [兼容性矩阵](COMPATIBILITY-MATRIX.md) 所列的原生平台。受阻项标记 `BLOCKED` 并说明原因，跳过或未执行项保留 `NOT RUN`。所有测试输出留在隔离目录。

## 验收结论

当前结论为 `NOT RUN`。根据各平台运行证据逐项判定。`doctor --runtime` 提供诊断范围。文件就位、运行时发现与角色或 Skill 的实际执行各自需要证据。
