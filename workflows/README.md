# 团队工作流

由主控接收目标、确认范围并协调交付。按目标工作区的规则检查 Git 状态和用户已有修改，同一工作区每次由一名 Agent 写入。

| 阶段 | 负责人 | 使用的 Skill | 交付与进入条件 |
| --- | --- | --- | --- |
| 需求 | `product_manager` | `requirement-analysis` | [PRD](../templates/PRD.md) 与可观察的验收标准。关键业务规则由用户确认 |
| 方案 | `architect` | `architecture-design` | [技术方案](../templates/TECH-DESIGN.md) 含现有代码证据、范围、测试和回滚。用户批准方案后进入实施 |
| 实施 | `developer` | `code-development` | 受控工作区内的变更、实际检查结果和 [MR 草稿](../templates/MR-TEMPLATE.md) |
| 审查与验收 | `qa_engineer` | `code-review`、`test-acceptance` | 独立检查 diff 并执行安全可行的测试。按验收项交付 [测试报告](../templates/TEST-REPORT.md)。缺陷修复后复测 |
| 交付 | 主控 | | 核对范围与交付物、测试和审批记录。报告已知限制和需要用户决定的事项 |

## 任务与交接

[任务模板](../templates/TASK.md) 记录项目和任务生命周期。[交接表](../templates/HANDOFF.yaml) 描述发送方、接收方、目标、输入、产出、事实、假设、决策、问题、风险、证据、下一步和审批。填写实际项目标识，证据使用本项目相对路径、命令结果或适用的来源引用。任务和交接记录保存在所属项目。

任务使用 `draft`、`ready`、`in_progress`、`blocked`、`review`、`completed`、`cancelled`。交接使用 `ready`、`in_progress`、`completed`、`blocked`，描述该次交接的状态。一个任务可有多次交接。

## 质量与授权

- 方案和实现以仓库证据为准，复用现有技术栈与测试入口。将每个验收条件映射到验证方法，记录环境、命令和实际结果。
- 使用合成或脱敏数据。每个检查记录 PASS、FAIL、BLOCKED 或 NOT RUN，失败附复现条件。完成前逐项核查交付物和未解决问题。
- 提交、推送、创建或合并 MR/PR、发布、部署、删除及生产或数据库写操作由用户明确批准。权限以会话和实际工具授权为准。
- 可复用经验在当前项目形成草稿。经脱敏和人工确认后才进入个人或公共知识。 [公共知识入口](../knowledge/shared/README.md)
