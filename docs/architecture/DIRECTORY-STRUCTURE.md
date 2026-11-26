# 三层目录结构

团队工作区维护共享能力。安装器维护本机配置和部署，项目初始化管理各项目的独立上下文。[仓库索引](../../README.md)

## Shared Core 工作区

```text
ai-software-team/
  AGENTS.md                     # 团队仓库贡献规则
  .codex/agents/*.toml          # 四角色唯一维护源
  .agents/skills/*/SKILL.md     # 五 Skills 唯一维护源
  workflows/                   # 主控、阶段审批、交接与质量标准
  templates/                   # 项目规则、PRD、方案、任务、MR 草稿、测试报告
  knowledge/shared/            # 经审查的公共知识
  config/
    defaults.json
    bundle-files.json          # 公共发布输入的允许清单
    schemas/
  VERSION                      # 团队版本
  installer/
    ai-team.ps1                # Windows PowerShell
    ai-team                     # macOS / Linux POSIX Shell
    ai_team/                   # CLI、配置、适配器、事务、项目管理
  scripts/
    build_bundle_manifest.py  # 生成或核对制品锁清单
    package_release.py         # 从允许清单准备本地候选制品
  examples/                    # 合成示例
  tests/
  docs/{architecture,adr}/
```

## Personal Profile 和引擎目标

```text
<用户主目录>/
  .ai-team/
    personal/
      profile.json
      projects.json
      knowledge/
      knowledge-local/          # 个人候选和批准记录
      knowledge-review/         # 由维护者审核的本机公共待审稿
    runtime/<version>/          # 所属版本的公共工作流、模板和公共知识
    state/
      identity.json              # 本机 Team 状态的稳定标识
      install.json
      history/
      transactions/
      backups/
      lock
  .agents/skills/<skill-id>/     # 当前 Codex 支持的用户级 Skills 原生位置
<CODEX_HOME 或 用户主目录/.codex>/
  agents/<role-file>.toml       # 用户级派生副本
```

个人目录和引擎目录在团队工作区之外。清单可记录只读外部引用，文件写入权限仅适用于本工具创建或明确接管的路径。已有的 Codex 配置、凭证、MCP 配置、会话与日志不进入安装内容。

## Project Context

```text
<project-root>/
  AGENTS.md                     # 已有项目规则或工具生成的根规则
  AGENTS.override.md            # 可选，由项目所有者维护
  .ai-team/
    project.json
    architecture/
    requirements/
    tasks/
    decisions/
    test-reports/
    knowledge/
    local/                       # 私有恢复状态、备份和按安装身份留存的知识草稿
    project.lock                 # 本机项目写入协调
    .gitignore                   # 保护 local/ 和 project.lock
```

`architecture/` 等目录可按需创建。用户决定哪些项目文档纳入项目 Git。根规则和项目配置仅使用项目内相对引用。注册表保存本机规范路径。涉及旧规则内容的备份留在项目的私有子目录；个人事务日志只保留恢复所需的元数据。

## 共享源与派生产物

| 内容 | 维护范围 |
| --- | --- |
| 根 `AGENTS.md` 和 `workflows/` | 维护团队仓库规则、交接、审批和质量要求 |
| 四个角色和五个 Skills | 维护共享源，由适配器生成部署文件。有模板依赖的 Skill 使用安装时生成的参考副本 |
| `installer/ai-team.ps1` 和 `installer/ai-team` | 作为 PowerShell 和 POSIX Shell 的通用安装与诊断入口 |
| 项目规则、任务和交接模板 | 用 [项目规则模板](../../templates/PROJECT_AGENTS.md) 在所选项目根生成相对引用。其他模板供各自在所属范围内编写资料 |
| 个人和项目资料 | 分别存放在本机个人目录和所属项目。公共知识只接收经过人工审核的材料 |
| 工作记录和日志 | 通用约定可共享，执行记录留在其个人或项目范围 |

源码范围和制品范围分别审查。打包器使用 [制品输入清单](../../config/bundle-files.json) 选取共享源，在制品中生成 `config/bundle.lock.json`。本机状态、运行记录和项目资料不属于制品输入。[发布前检查](../RELEASE-READINESS.md)
