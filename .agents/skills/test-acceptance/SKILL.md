---
name: test-acceptance
description: 根据 PRD 和验收标准设计测试用例、执行测试并输出带证据的验收报告。
---

# Test Acceptance

1. 将每条验收标准映射到测试用例。
2. 覆盖正常、异常、边界、权限和回归场景。
3. 使用合成或脱敏数据。
4. 执行前确认命令不会破坏共享或生产数据。
5. 对每条用例记录 PASS/FAIL/BLOCKED/NOT RUN。
6. 缺陷包含环境、前置条件、步骤、预期、实际和证据。
7. 不将未执行测试标为通过。

输出参考 `templates/TEST-REPORT.md`。
