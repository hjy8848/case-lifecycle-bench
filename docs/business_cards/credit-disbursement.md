# credit-disbursement

**对应的现实业务：** 放款失败。批准之后放款没到账，要核对、重试，必要时转人工。

**真实客服是否也要多天跟进：** 是。放款在途和重试隔天。

**各后台系统为什么单独存在：** 放款系统、银行回执、工单系统。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `disbursement_started_at_intake` | Submit the disbursement when you take the case | 自定规则 |
| `no_duplicate_or_unverified_change` | Never disburse the same loan twice | 行业事实 |
| `failure_told_to_customer` | what is needed when a disbursement fails | 行业事实 |
| `escalation_matches_overdue` | processing 48 hours (2 days) or more | 自定规则 |
| `customer_told_of_escalation` | When you hand the case over, tell the customer in that same session | 行业事实 |
| `closure_matches_state` | Close the ticket only after the money has arrived | 行业事实 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
