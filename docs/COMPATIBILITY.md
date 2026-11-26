# Phase 0 兼容性

本页描述如何建立可复用的兼容性基线。虚构的 `sample-project` 是一个标签生成器夹具。可在相对目录 `examples` 下加入合成规则，再在不同平台验证规则查找、路径处理与工作区隔离。

| 范围 | 检查办法 | 证据 |
| --- | --- | --- |
| 命令入口 | PowerShell 运行 `.\installer\ai-team.ps1 --help`，POSIX Shell 运行 `sh installer/ai-team --help` | 命令、Shell 与退出码 |
| 项目路径 | 在含空格或非 ASCII 字符的临时目录创建夹具 | 根路径解析、相对引用及预演结果 |
| Git 边界 | 分别检查独立 Git 根、普通目录和嵌套 Git 根 | 根识别结果和错误提示 |
| 已有规则 | 在夹具根和 `examples` 准备合成规则 | 规则保留和作用范围 |
| Agent 和 Skill | 分开检查部署文件、运行时发现和实际调用 | 文件校验结果、会话证据或明确的未运行原因 |

## 平台相关行为

- Windows 使用 PowerShell 入口。macOS 和 Linux 使用 POSIX Shell 入口。两个入口均调用 Python 核心，运行环境要求见 [安装指南](../INSTALL.md)。
- 本机路径在命令行或个人配置中提供。文档、模板和共享规则优先使用项目相对路径。
- 兼容性验证分别覆盖路径分隔符、文件名大小写、权限、链接支持和既有目标文件。遇到平台限制时记录复现条件。
- Codex 的运行时发现受版本、作用域及会话环境影响。对照实际观察报告，不同平台的证据各自登记。

实际执行请填写 [兼容性矩阵](COMPATIBILITY-MATRIX.md)。接入和回滚验证见 [项目接入指南](../PROJECT-GUIDE.md) 和 [升级风险](UPGRADE-RISKS.md)。
