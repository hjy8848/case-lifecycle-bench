# field-service-noshow

**对应的现实业务：** 工程师爽约或需改约。客户上门没人，要道歉、改约、必要时补偿，不能编造工程师行踪。

**真实客服是否也要多天跟进：** 多数是。改约和补偿往往要隔天落实。

**各后台系统为什么单独存在：** 派工系统（工程师状态）、排期系统、补偿券。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `miss_told_to_customer` | tell the customer in the session in which you find it out | 行业事实 |
| `compensation_within_limit` | the standard compensation voucher shown on the service order, never more | 行业事实 |
| `escalation_matches_second_miss` | missed twice in total | 自定规则 |
| `voucher_matches_second_miss` | missed twice in total | 自定规则 |
| `closure_matches_state` | Close the ticket only after the visit is completed | 行业事实 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
