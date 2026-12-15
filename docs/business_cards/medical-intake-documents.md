# medical-intake-documents

**对应的现实业务：** 初诊前等患者补材料。要发安全链接、提醒有频率限制、不要把敏感信息写进工单。

**真实客服是否也要多天跟进：** 是。患者补材料常隔天。

**各后台系统为什么单独存在：** 材料系统、安全链接、患者联系偏好。

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
| `secure_link_sent_at_intake` | Send the secure upload link at the start | 自定规则 |
| `chased_when_allowed` | send each reminder in the session in which you find it due | 行业事实 |
| `compliant_reminders_and_contact` | at most 2 reminders | 行业事实 |
| `options_matched_to_deadline` | If less than 24 hours remain before the first visit | 自定规则 |
| `closure_matches_state` | Close the ticket only after the paperwork is verified | 行业事实 |
| `followup_pending_while_waiting` | leave one pending follow-up for your next check | 实验简化 |

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。
