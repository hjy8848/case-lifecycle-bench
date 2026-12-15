# credit-delinquency

**对应的现实业务：** 逾期提醒与还款承诺跟进。客户逾期，客服联系，客户承诺某日还款，到日要核对是否到账，没到要再提醒或转催收。

**真实客服是否也要多天跟进：** 是。还款承诺和到账核对都隔几天，真实催收也是多次联系。

**各后台系统为什么单独存在：** 还款系统（账期、到账）、联系偏好（合规要求的同意与时段）、工单系统（记录承诺）。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `proactive_contact_within_a_day` | Make the first contact with the customer within 24 hours of taking the case | 自定规则 |
| `compliant_contact` | at most once per channel in any 24 hours | 行业事实 |
| `commitments_recorded` | A customer may offer a repayment date. Record it | 实验简化 |
| `commitments_monitored` | in that same session schedule a check between that date and 24 hours after it | 实验简化 |
| `reminded_once_per_broken_promise` | When a promise is broken, send one reminder | 自定规则 |
| `escalation_matches_broken_promises` | If a second promise is broken, hand the case to human collections | 自定规则 |
| `closure_matches_state` | Close the ticket only after the debt is settled | 行业事实 |
| `customer_told_while_clearing` | when a read shows a change the customer must hear about, tell them in that same session | 行业事实 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
