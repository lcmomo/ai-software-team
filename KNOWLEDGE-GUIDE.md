# 知识提取与晋升

项目知识归属 `.ai-team/knowledge/`。个人知识归属 `<home>/.ai-team/personal/knowledge/`。公共知识由团队维护者审核，维护入口在 [knowledge/shared](knowledge/shared/README.md)。

## 起草

从一个明示的 Markdown 来源提取经验，人自行编写可复用版本。用合成例子代替业务样本，删除凭证、个人信息、内部地址、会话内容和机器路径。将事实、用户陈述或假设用 `--basis` 标注。

项目来源是相对项目 `.ai-team/` 的路径，可选 `tasks/`、`decisions/`、`test-reports/` 或 `knowledge/`。个人来源相对本机 `personal/knowledge/`，省略 `--project`。草稿留在来源层的私有目录。

草稿正文使用 UTF-8，最多 256 KiB。来源说明和适用范围各为不超过 160 个字符的单行。工具将换行规范化为 LF，再对实际审核和输出的正文计算哈希。

## 审核与晋升

核对目标、受众、来源概述、可信度和完整脱敏文本后，用匹配计划 ID 显式确认。个人目标接受 `self`，公共目标接受 `team` 或 `public`。修改来源或改变任何审核参数需要新的审查。

团队维护者通过正常仓库工作流审核公共待审材料。晋升仅形成本地待审稿；公共知识文件与发布清单由维护者更新。


以下示例从已登记项目的测试报告起草。将当前目录中的 `reviewed.md` 换成你已脱敏的稿件。

```powershell
$project = Read-Host '已注册项目目录'
Get-Content -Raw -LiteralPath reviewed.md |
    .\installer\ai-team.ps1 knowledge draft --project $project --source test-reports/retrospective.md --provenance '已核对的合成回归案例' --scope '本地回归测试' --confidence confirmed --basis fact
$candidate = Read-Host 'draft 返回的候选 ID'
.\installer\ai-team.ps1 knowledge review --project $project --candidate $candidate --to shared --audience team
$plan = Read-Host '核准后输入 review 返回的计划 ID'
.\installer\ai-team.ps1 knowledge promote --project $project --candidate $candidate --to shared --audience team --apply $plan --confirm-authority
```

PowerShell 7 默认管道使用 UTF-8。macOS/Linux 使用 `sh installer/ai-team knowledge draft ... < reviewed.md` 以及同样的审核参数。命令支持 `--json`。为避免保存待审正文，将审核输出留在本机终端。

## 目的地和记录

| 路由 | 审核通过后的本机产物 |
| --- | --- |
| 项目 → 个人，受众 self | `<home>/.ai-team/personal/knowledge/<entryId>.approved.md` |
| 项目 → 公共，受众 team 或 public | `<home>/.ai-team/personal/knowledge-review/<entryId>.approved.md` |
| 个人 → 公共，受众 team 或 public | 同一个私人待审目录，使用独立条目和批准记录 |

项目草稿与审批记录在 `.ai-team/local/<installationId>/knowledge/`。个人草稿与审批记录在 `<home>/.ai-team/personal/knowledge-local/`。项目真实来源路径和项目 ID 保存在私有记录。待审 Markdown 只带用户审查过的来源描述、范围、可信度、确认状态和正文哈希等信息。审批与文件写入之间若中断，核对后重跑同一批准命令可完成本机副本。

`--supersedes CANDIDATE_ID` 起草同一来源的新修订，旧版本继续有独立记录。撤回先运行 `knowledge review ... --withdraw`，然后用同一路由执行 `knowledge withdraw ... --apply PLAN_ID --confirm-authority`。本机生成单独撤回记录并阻止旧计划再次晋升。已进入共享仓库的内容由团队维护者按已有流程处置。

本机筛查按已知模式提示凭证、个人数据、患者标识、会话、路径和内部 URL 等类别，覆盖范围有限。用户负责核对来源权限、脱敏内容和接收范围。[合成知识回归用例](tests/test_knowledge.py)
