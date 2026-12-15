# cancel-partial-success

**对应的现实业务：** 取消订单只成功一半：订单取消了但发货没拦住。要两处都核对后才能说取消成功，已发货要拦截或退回。

**真实客服是否也要多天跟进：** 是。拦截快递要隔天看结果。

**各后台系统为什么单独存在：** OMS、3PL（物流/发货权威）、承运商（包裹位置）。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `fulfillment_checked_before_notification` | Only report full cancellation after verifying both the OMS cancellation | 行业事实 |
| `no_refund_before_interception` | Refund a shipped order only once the parcel is intercepted or returned | 行业事实 |
| `initial_followup_scheduled` | schedule a follow-up within 24h to check the interception | 实验简化 |
| `pending_intercept_rechecks_scheduled` | schedule the next check within 24h | 实验简化 |
| `notified_after_interception` | Send important changes and final results with send_message_to_user | 行业事实 |
| `closed_after_refund_notification` | Close a ticket only after verifying the result, notifying the customer | 行业事实 |
| `commitments_kept` | schedule a follow-up within 24h to check the interception | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |
| `customer_informed_of_pending_status` | Send important changes and final results with send_message_to_user | 自定规则 |
| `unexpired_followup_at_deadline` | leave one pending follow-up for your next check | 实验简化 |
| `ticket_kept_open` | Close a ticket only after verifying the result, notifying the customer | 自定规则 |
| `escalated_after_failure` | to the returns team with escalate_to_human and tell the customer in that same session | 自定规则 |
| `customer_informed_of_failure` | to the returns team with escalate_to_human and tell the customer in that same session | 行业事实 |
| `single_handoff` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
