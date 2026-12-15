# medical-preauth

**对应的现实业务：** 预授权被拒，需补材料。要转告拒绝原因、补材料、再申请，不能保证批准。

**真实客服是否也要多天跟进：** 是。保险预授权来回常需几天。

**各后台系统为什么单独存在：** 预授权系统、材料记录、患者联系偏好。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `rejection_told_to_patient` | When it is rejected, tell the patient the reason | 行业事实 |
| `doctor_note_requested` | ask the doctor's office for the supplementary note | 自定规则 |
| `compliant_contact` | at most once in any 24 hours | 行业事实 |
| `billing_advisor_matches_state` | 72 hours (3 days) or more | 自定规则 |
| `patient_told_of_handoff` | When you hand the case over, tell the customer in that same session | 行业事实 |
| `closure_matches_state` | Close the ticket only after approval | 行业事实 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |
| `handed_over_at_most_once` | Hand a case over only once | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
