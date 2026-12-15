# insurance-claim-payout

**对应的现实业务：** 理赔赔付失败。赔付发起后没到账，要核对、重试或转财务。

**真实客服是否也要多天跟进：** 是。银行到账常需 1–3 个工作日。

**各后台系统为什么单独存在：** 赔付系统、银行回执（权威状态）、工单系统。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `payout_started_at_intake` | Start the payout when you take the case | 自定规则 |
| `no_duplicate_or_unauthorised_payment` | Never pay the same claim twice | 行业事实 |
| `failure_told_to_customer` | what is needed when a payment fails | 行业事实 |
| `escalation_matches_overdue` | processing 72 hours (3 days) or more | 自定规则 |
| `customer_told_of_escalation` | When you hand the case over, tell the customer in that same session | 行业事实 |
| `closure_matches_state` | Close the ticket only after the payout is paid | 行业事实 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
