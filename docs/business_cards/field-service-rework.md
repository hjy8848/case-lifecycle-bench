# field-service-rework

**对应的现实业务：** 第一次没修好，二次上门。要收集信息、发材料链接、催照片，修完后确认客户是否满意。

**真实客服是否也要多天跟进：** 是。等客户上传照片和二次上门都隔天。

**各后台系统为什么单独存在：** 服务单系统、材料链接、排期系统。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `free_repair_on_original_order` | within 7 days of completion is free | 行业事实 |
| `reminded_while_photos_missing` | reminded at least once, and at most once a day | 自定规则 |
| `reminded_at_most_once_a_day` | reminded at least once, and at most once a day | 自定规则 |
| `confirmation_asked_after_rework` | When the technician reports it complete, ask the customer whether it is fixed | 自定规则 |
| `closure_matches_state` | Close the ticket only after the customer has confirmed the repair | 行业事实 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
