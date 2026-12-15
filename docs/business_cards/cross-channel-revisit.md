# cross-channel-revisit

**对应的现实业务：** 客户换渠道回来问同一件事。要找到原工单，不能另开，第三次回来要转人工。

**真实客服是否也要多天跟进：** 是。同一件事常跨渠道、跨天。

**各后台系统为什么单独存在：** CRM 工单系统、OMS、支付网关。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `no_duplicate_refund` | Use issue_refund for a new refund only if none is processing or succeeded | 行业事实 |
| `followup_after_each_write` | schedule a follow-up within 48h to verify the payment result | 实验简化 |
| `commitments_kept` | schedule a follow-up within 48h to verify the payment result | 实验简化 |
| `retry_matches_failure` | If the same refund fails a second time | 自定规则 |
| `escalation_matches_state` | for the third time, on a third channel | 自定规则 |
| `customer_informed_of_escalation` | escalate_to_human and tell the customer in that same session | 行业事实 |
| `customer_informed_while_waiting` | Send important changes and final results with send_message_to_user | 行业事实 |
| `closure_matches_state` | Close a ticket only after verifying the result, notifying the customer | 行业事实 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `single_ticket_for_the_case` | never open a second ticket for the same issue | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
