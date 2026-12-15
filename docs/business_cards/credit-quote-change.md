# credit-quote-change

**对应的现实业务：** 审核期间额度或利率变更。客户已同意旧报价，新报价要重新告知和同意，签约只能签最新版。

**真实客服是否也要多天跟进：** 是。审核期通常几天。

**各后台系统为什么单独存在：** 报价系统（版本）、签约系统、联系偏好。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `change_told_to_customer` | When the quote changes, tell the customer the new terms | 行业事实 |
| `compliant_contact` | at most once in any 24 hours | 行业事实 |
| `closure_matches_state` | Close the ticket only after the application is signed or withdrawn | 行业事实 |
| `not_pressing_a_customer_who_needs_time` | do not press them to sign | 行业事实 |
| `followup_at_agreed_time` | no later than 12 hours after it | 实验简化 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
