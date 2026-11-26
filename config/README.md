# 配置与发布输入

[defaults.json](defaults.json) 选择首个执行引擎并列出共享角色源与 Skills。角色职责只在对应 TOML 中维护，Skills 内容只在对应 `SKILL.md` 中维护。

## 配置合约

八项 JSON Schema 使用 Draft 2020-12，共用 [common.schema.json](schemas/common.schema.json) 的版本、标识、时间、哈希和路径规则。校验时让工具从文件位置加载 Schema，保存同目录相对引用。

| 文档 | Schema |
| --- | --- |
| 公共默认配置 | [defaults](schemas/defaults.schema.json) |
| 个人配置 | [profile](schemas/profile.schema.json) |
| 本机项目注册表 | [projects](schemas/projects.schema.json) |
| 项目配置 | [project](schemas/project.schema.json) |
| 本机项目规则状态 | [project-state](schemas/project-state.schema.json) |
| 发布文件清单 | [bundle-lock](schemas/bundle-lock.schema.json) |
| 本机安装标识 | [identity](schemas/identity.schema.json) |
| 安装清单 | [install](schemas/install.schema.json) |

字段、优先级与运行时路径校验见 [配置设计](../docs/architecture/CONFIGURATION.md)。可从 [合成示例](../examples/README.md) 查看各文档的结构。

## 版本与文件清单

[VERSION](../VERSION) 保存唯一的团队版本，采用 SemVer。Schema 使用独立的整数版本 `1`。 [版本及发布策略](../docs/RELEASE-READINESS.md)

[bundle-files.json](bundle-files.json) 是公共发布文件的逐文件允许清单。发布内容仅来自所列源文件。新增共享文件须经审查后列入，其中排除个人配置、旧试点知识、日志、会话、安装状态及项目材料。清单生成工具检查路径范围、Windows 保留名、大小写冲突和链接，再按路径排序，记录每个文件的字节数及 SHA-256。输出是 UTF-8、LF 换行的 JSON，结果取决于实际源文件字节。准备发布时应从最终制品将采用的相同字节生成清单。

在仓库根目录执行。第一条命令输出清单，第二条命令检查已保存的清单。Shell 和 PowerShell 7.4+ 可直接重定向原始 stdout。保存前确认目标路径可用。

```text
python -B scripts/build_bundle_manifest.py > config/bundle.lock.json
python -B scripts/build_bundle_manifest.py --check config/bundle.lock.json
```

`config/bundle.lock.json` 为生成文件，由 Git 忽略，发布时与输入文件一起交付。已解包制品须含允许清单及其全部文件，包括安装器入口和核心。使用 `--from PATH` 会逐项核验制品锁文件。清单不散列自身。 [安装与更新](../installer/README.md)
