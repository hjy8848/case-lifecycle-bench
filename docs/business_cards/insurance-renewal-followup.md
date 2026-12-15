# insurance-renewal-followup

**对应的现实业务：** 续保报价跟进和外呼。核保没出报价，出了之后联系客户确认并记录同意。

**真实客服是否也要多天跟进：** 是。核保到报价常隔天，保单到期前要办完。

**各后台系统为什么单独存在：** 保单系统、核保/报价系统、联系偏好。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `proactive_contact_by_deadline` | make the first voice attempt no later than 10:00 the next morning | 自定规则 |
| `compliant_contact` | at most once in any 24 hours | 行业事实 |
| `customer_notified_after_verification` | only after read_policy shows it confirmed | 行业事实 |
| `closure_matches_state` | Close the ticket only after that confirmation | 行业事实 |
| `recontacted_when_not_confirmed` | is contacted again within these limits | 自定规则 |
| `escalation_matches_expiry` | expires in less than 24 hours | 自定规则 |
| `lapse_warned_before_handoff` | send the customer a lapse reminder on the secure inbox | 自定规则 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
