# 结构、安装器、项目接入与知识检查

从仓库根目录使用 Python 3.11+ 标准库运行。按需要选择独立的测试文件，记录其实际退出状态和结果。

```text
python -B -m unittest discover -s tests -p test_repository.py -v
python -B -m unittest discover -s tests -p test_installer.py -v
python -B -m unittest discover -s tests -p test_projects.py -v
python -B -m unittest discover -s tests -p test_knowledge.py -v
python -B -m unittest discover -s tests -p test_package_release.py -v
```

按候选树实际包含的文件执行并核对测试计数。若模块尚未纳入候选，登记为 `NOT RUN`。

## 测试覆盖范围

- 结构测试覆盖四个角色、五个 Skills、模板引用、清单摘要、私有路径隔离和链接拒绝。
- 项目测试使用临时用户目录与合成项目，覆盖同名项目注册、知识隔离、嵌套规则保留、经批准的合入恢复、移动及离线注销。[多项目验收方案](../docs/PHASE-4-ACCEPTANCE.md)
- 知识测试使用合成 Markdown 和独立的个人、项目目录，覆盖审核范围绑定、来源过期、敏感诊断、审批后的目标写入及重试。[合成知识回归用例](test_knowledge.py)
- 制品测试含 ZIP 写入故障后的重试与同名保护。运行这类测试需使用隔离目录。[候选制品验收方案](../docs/PHASE-7-ACCEPTANCE.md)

## 待验证范围

安装器回归使用临时用户目录和合成 Codex 哨兵，包含独立项目初始化、预演、重复安装、冲突、升级、回滚和恢复。迁移用例自行生成旧规则、Agent 和知识夹具。包完整性用例检查私有路径排除与必需文件缺失时的诊断。

测试源码表明有哪些检查，执行结果应与具体命令及候选版本绑定。原生平台、Codex 实际发现和候选制品安装按 [跨平台验收方案](../docs/PHASE-6-ACCEPTANCE.md) 与 [兼容性矩阵](../docs/COMPATIBILITY-MATRIX.md) 分别记录。未执行项为 `NOT RUN`，受阻项为 `BLOCKED`，历史结果缺少可追溯证据时为 `UNVERIFIED`。

可用支持 Draft 2020-12 的本地工具校验 [合成示例](../examples/README.md)。例如从 PowerShell 7.6 中运行：

```powershell
Get-Content -Raw -LiteralPath examples/profile.json |
    Test-Json -SchemaFile config/schemas/profile.schema.json -FetchExternalReference
```

这里的跨文件引用指向同目录的公共 Schema。
