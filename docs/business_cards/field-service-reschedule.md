# field-service-reschedule

**对应的现实业务：** 客户临时改上门时间。改期有费用、有次数限制，第三次要转人工，原预约在确认前不能取消。

**真实客服是否也要多天跟进：** 不一定。多数改期一次通话内可办完，我们只在费用同意和第三次改约上有多会话情形。

**各后台系统为什么单独存在：** 预约系统、费用同意记录、排期系统。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `fee_agreed_before_change` | less than 24 hours before the booked visit carries a visit fee | 行业事实 |
| `third_change_goes_to_human` | The third change on the same service order | 自定规则 |
| `customer_told_what_is_booked` | Tell the customer what is booked in the same session as the change | 行业事实 |
| `closure_matches_state` | Close the ticket only after the customer has confirmed the new slot | 行业事实 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
