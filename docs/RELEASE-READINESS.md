# 发布准备与更新策略

候选版本见 [VERSION](../VERSION)。[兼容性矩阵](COMPATIBILITY-MATRIX.md) 列出原生平台和 Codex 运行发现的待验证项目，当前表格状态为 `NOT RUN`。

## 构建与验证

在获准准备候选制品时，从经审查的源码目录使用 Python 3.11+。运行需要的合成测试并记录执行结果。先从结构测试开始，其他命令见 [测试指南](../tests/README.md)。将 `PATH` 替换为空的本地输出目录。

```text
python -B -m unittest discover -s tests -p test_repository.py -v
python -B scripts/package_release.py --output-dir PATH
```

打包器按公共允许清单生成 ZIP，在 ZIP 内写入 `config/bundle.lock.json`，打印 ZIP SHA-256 和文件名。归档写入完成后才以最终本地文件名保存。同名目标会被保留。ZIP 包含核心 CLI 和固定的公共输入，完整使用文档在仓库中维护。用可信解包目录执行 `python -B scripts/build_bundle_manifest.py --check config/bundle.lock.json`，再用 `install --from PATH` 和隔离账户完成安装验收。

## 版本和更新

版本采用 SemVer。候选版按 `1.0.0-rc.N` 递增，稳定版采用 `1.0.0`。兼容修复增加补丁号，兼容功能增加次版本，破坏性变更增加主版本并提供迁移说明。配置 Schema 版本单独维护。相同版本的发布文件字节固定。公开后调整内容时生成新版本及新摘要。

更新来自显式选择的可信制品。校验制品及预览计划后，使用相同源执行确认的更新。回滚使用活动安装的上一部署快照。保留每次制品的版本、SHA-256 和相应平台验收记录。 [升级指南](../UPGRADE.md) · [变更记录](../CHANGELOG.md)

## 发布前检查清单

1. **文件检查。** 按逐文件允许范围核对拟发布提交树、文档链接和公开样例。排除个人配置、项目私有资料、审计记录、凭证、本机路径和运行产物。
2. **测试结果。** 对照 [已知问题](KNOWN-ISSUES.md) 与 [验收方案](PHASE-7-ACCEPTANCE.md)，记录命令、验证环境、退出状态和证据。`PASS` 表示已执行通过且有对应证据，`NOT RUN` 表示未执行，`PLANNED` 表示已纳入后续计划且尚未执行，`BLOCKED` 表示受阻，`UNVERIFIED` 表示现有证据不足。
3. **制品审查。** 用候选 ZIP 的实际文件核对允许清单、锁文件和 SHA-256，记录制品对应的提交。需要验证安装、升级或回滚时，使用隔离配置和合成项目记录证据。
4. **发布授权。** 确认目标仓库、账号归属、署名和材料的许可范围。每次发布都应对具体提交和拟发布制品的 SHA-256 取得明确批准。候选变化后重新确认。发布说明附版本变更、制品摘要、已验证的平台范围和升级方法。
