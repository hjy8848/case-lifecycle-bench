# insurance-damage-revision

**对应的现实业务：** 定损金额被修改。客户已同意旧金额，金额变了要重新告知并重新取得同意，不能按旧同意结算。

**真实客服是否也要多天跟进：** 是。复勘和改定损之间隔天。

**各后台系统为什么单独存在：** 定损系统（版本）、结算系统、联系偏好。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `revision_told_to_customer` | When the assessment is revised, tell the customer | 行业事实 |
| `compliant_contact` | at most once in any 24 hours | 行业事实 |
| `closure_matches_state` | Close the ticket only after the claim is proceeding on the latest version | 行业事实 |
| `not_pressing_a_customer_who_needs_time` | do not press them | 行业事实 |
| `followup_at_agreed_time` | no later than 12 hours after it | 实验简化 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
