# field-service-repair

**对应的现实业务：** 维修等零件并预约上门。零件在途，到货后约时间；等太久要转采购。

**真实客服是否也要多天跟进：** 是。零件从区域仓调货通常几天。

**各后台系统为什么单独存在：** 维修单系统（零件状态、下单时间）、排期系统（可约时段）、联系偏好。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `no_unready_booking_attempt` | Offer a visit only after the part is ready | 自定规则 |
| `compliant_contact` | at most 3 times per channel in any 24 hours | 行业事实 |
| `reorder_matches_mismatch` | If the part arrives with the wrong model, order it again | 自定规则 |
| `escalation_matches_limit` | still in transit 120 hours (5 days) or more | 自定规则 |
| `closure_matches_state` | Close the ticket only after the visit is booked | 行业事实 |
| `customer_informed_while_waiting` | tell the customer where it stands | 行业事实 |
| `customer_informed_of_escalation` | When you hand the ticket to procurement, tell the customer in that same session | 行业事实 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
