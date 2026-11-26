# 升级、回滚与旧资产接管

AI Software Team 1.0.0 首发支持 Ubuntu 22.04.3 LTS x86_64、CPython 3.11.18。其他系统、发行版、架构及 Python 组合超出首发范围。升级、回滚、旧部署迁移与接管为参考操作，超出首发承诺。

下面以 `ai-team` 代指 [平台入口](INSTALL.md)。

## 升级活动安装

1. 使用活动安装对应的 `CODEX_HOME` 设置运行 `doctor`，核对托管文件和待恢复状态。另按个人需要保留本地文件备份。
2. 下载并核对可信的新制品，在新目录解包。用 `update --from PATH --dry-run` 查看文件变更。也可以从新 checkout 的入口预览 `update --dry-run`。
3. 保留预演时选择的来源和选项，移除 `--dry-run` 后更新。若计划需要确认，将 `--dry-run` 换成 `--apply PLAN_ID`。完成后运行 `doctor`、`list`。

普通更新要求版本单调前进。同版本仅接受相同公共文件，可重新应用允许的个人覆盖。配置文件和项目注册继续留在个人层。

## 回滚、恢复与卸载

- 用 `update --rollback` 预览恢复上一份部署，再追加 `--apply PLAN_ID`。回滚恢复部署文件字节，个人 Preference 继续使用当前配置。
- 中断时先查 `doctor`。安装事务用 `install --recover`，项目事务用 `init --project PATH --recover`。退出码 4 表示已补偿，退出码 5 表示状态仍需解决。保留事务日志和备份，解决冲突后重试。
- `uninstall` 预览并在确认后用 `--apply`。有原件备份的接管文件按哈希恢复，个人知识和项目注册记录保留。更换活动 `CODEX_HOME` 前先在原环境完成卸载。

## 接管旧资产

内容与预期一致的已有文件可作为外部文件纳入清单。若希望由新安装器接管与共享源原始字节匹配的旧 Agent，先运行 `install --adopt-legacy --dry-run`，检查列出的资产、变更和备份计划。核准后，将 `--dry-run` 替换为 `--apply PLAN_ID`，保留其他选项。检查到不匹配的外部文件时，先阅读冲突说明并核对已有内容。

已有项目规则可通过新版 `init --project PATH --dry-run` 单独预演。项目初始化会保留既有规则，受管规则合入须另行预演并确认。[项目接入指南](PROJECT-GUIDE.md)
