# medical-clinic-suspended

**对应的现实业务：** 医生停诊，需改约。要通知患者并给可选方案，病人说症状变重要转医疗专业人员。

**真实客服是否也要多天跟进：** 多数是。改约要等患者选择。

**各后台系统为什么单独存在：** 排班系统、预约系统、患者联系偏好。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `patient_notified_after_suspension` | notify the affected patient on your own initiative | 行业事实 |
| `alternatives_offered_to_the_patient` | offer alternatives | 自定规则 |
| `compliant_contact` | contact a patient at most twice in total | 行业事实 |
| `unreached_patient_contacted_once_more` | is contacted once more, at least 24 hours after the previous attempt | 自定规则 |
| `escalation_matches_deadline` | has no booking by then | 自定规则 |
| `patient_told_of_escalation` | When you hand the case over, tell the customer in that same session | 行业事实 |
| `closure_matches_state` | Close the ticket only after the patient has chosen a new slot | 行业事实 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
