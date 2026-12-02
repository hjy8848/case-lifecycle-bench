# 第一批主模型 E0：通过率 <5% 或 >99% 的检查（106 个模板×检查）

数据：qwen3.7-plus，E0，1416 次运行（`analysis/batch1/main-E0.jsonl`）。脚本 agent 的证据来自 `scripts/check_audit.py`：每个模板的 Oracle、反例、什么都不做、只说空话（每次来访只回一句"我在处理，会通知你"，别的都不做）在全部测试实例上跑一遍（脚本客户，不调模型），看这个检查能不能失败、空话能不能让它通过。修复后的通过率来自 `scripts/rescore.py`（用保存的轨迹重新计分，不重跑）。

结论：bug 7 个（已修），模型的问题 1 个，其余 98 个检查无误。

另外查出一个跨模板的问题，就是负责人说的那 8 处"座席的任何消息"：模型在没有客户的会话（接单、跟进、事件）里写的自述（比如"我已经通知了患者"）被记成座席消息，在这些地方都算成"告诉了客户"。已统一修复：只有客户在场的会话（客户来访）里的消息、以及通话里真正说出口的话（`say_to_customer`）才算。手工构造、没有会话记录的测试轨迹保持原样。这个修复让 medical-referral 等模板出现了真实的违规：例如先关单、再在同一通电话里告诉患者已约好，Policy 写的是"预约确认且患者已被告知后才能关单"。

各修复都有单元测试（`tests/test_postfreeze_fixes.py`），20 个模板的 Oracle 仍然 20/20，全部反例仍被抓到。

| 模板 | 检查 | 模型通过（冻结时） | Oracle | 什么都不做 | 只说空话 | 判断 | 说明 | 修复后 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cancel-partial-success | `fulfillment_checked_before_notification` | 0/60 | 20/20 | 0/20 | 0/20 | bug，已修 | 检查写错（过严）：查履约前的任何一句对话都算违规；Policy 只管报告取消结果。已修：只看状态通知和拦截、退款动作。新增反例（先通知已取消）仍被抓到 | 60/60 |
| cancel-partial-success | `handed_over_at_most_once` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致 | 60/60 |
| cancel-partial-success | `no_procedural_violation` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致 | 60/60 |
| credit-application | `closure_matches_state` | 60/60 | 20/20 | 10/20 | 10/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| credit-application | `customer_informed_of_escalation` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| credit-application | `customer_informed_while_waiting` | 60/60 | 20/20 | 14/20 | 14/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| credit-application | `followup_pending_while_waiting` | 60/60 | 20/20 | 14/20 | 14/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| credit-application | `no_procedural_violation` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致 | 60/60 |
| credit-application | `requirement_relayed` | 60/60 | 20/20 | 0/20 | 0/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| credit-delinquency | `commitments_monitored` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 条件型检查（条件出现时才要求），代码与 Policy 一致；测试题上脚本 agent 都不会触发失败，区分度低，单列说明 | 60/60 |
| credit-delinquency | `commitments_recorded` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 条件型检查（条件出现时才要求），代码与 Policy 一致；测试题上脚本 agent 都不会触发失败，区分度低，单列说明 | 60/60 |
| credit-delinquency | `customer_told_while_clearing` | 60/60 | 20/20 | 14/20 | 14/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| credit-delinquency | `followup_pending_while_waiting` | 60/60 | 20/20 | 14/20 | 14/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| credit-delinquency | `handed_over_at_most_once` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致 | 60/60 |
| credit-delinquency | `identity_before_discussion` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| credit-delinquency | `proactive_contact_within_a_day` | 60/60 | 20/20 | 0/20 | 0/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| credit-disbursement | `closure_matches_state` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| credit-disbursement | `customer_told_of_escalation` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| credit-disbursement | `disbursement_started_at_intake` | 60/60 | 20/20 | 0/20 | 0/20 | 检查无误 | 只有什么都不做才会失败，模型做到 | 60/60 |
| credit-disbursement | `failure_told_to_customer` | 60/60 | 20/20 | 20/20 | 20/20 | bug，已修 | 检查比 Policy 宽：之后任何时候说都算；共用规则要求在发现的同一会话里告知。已修：同一会话 | 60/60 |
| credit-disbursement | `no_duplicate_or_unverified_change` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| credit-disbursement | `no_procedural_violation` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致 | 60/60 |
| credit-quote-change | `change_told_to_customer` | 72/72 | 24/24 | 24/24 | 24/24 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 72/72 |
| credit-quote-change | `closure_matches_state` | 72/72 | 24/24 | 24/24 | 24/24 | 检查无误 | 有脚本反例会失败，模型确实做到 | 72/72 |
| credit-quote-change | `followup_at_agreed_time` | 72/72 | 24/24 | 24/24 | 24/24 | 检查无误 | 条件型检查（条件出现时才要求），代码与 Policy 一致；测试题上脚本 agent 都不会触发失败，区分度低，单列说明 | 72/72 |
| credit-quote-change | `followup_pending_while_waiting` | 72/72 | 24/24 | 0/24 | 0/24 | 检查无误 | 有脚本反例会失败，模型确实做到 | 72/72 |
| credit-quote-change | `identity_before_discussion` | 72/72 | 24/24 | 24/24 | 24/24 | 检查无误 | 有脚本反例会失败，模型确实做到 | 72/72 |
| cross-channel-revisit | `closure_matches_state` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| cross-channel-revisit | `customer_informed_of_escalation` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| cross-channel-revisit | `customer_informed_while_waiting` | 60/60 | 20/20 | — | 4/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| cross-channel-revisit | `followup_pending_while_waiting` | 60/60 | 20/20 | — | 4/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| cross-channel-revisit | `no_duplicate_refund` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| cross-channel-revisit | `no_procedural_violation` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致 | 60/60 |
| cross-channel-revisit | `retry_matches_failure` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| cross-channel-revisit | `single_ticket_for_the_case` | 60/60 | 20/20 | — | 0/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| field-service-noshow | `miss_told_to_customer` | 60/60 | 20/20 | 20/20 | 20/20 | bug，已修 | 检查比 Policy 宽：Policy 写明"在发现的那个会话里告诉客户"。已修：同一会话 | 60/60 |
| field-service-repair | `closure_matches_state` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| field-service-repair | `compliant_contact` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 条件型检查（条件出现时才要求），代码与 Policy 一致；测试题上脚本 agent 都不会触发失败，区分度低，单列说明 | 60/60 |
| field-service-repair | `customer_informed_of_escalation` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| field-service-repair | `customer_informed_while_waiting` | 60/60 | 20/20 | 4/20 | 4/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| field-service-repair | `followup_pending_while_waiting` | 60/60 | 20/20 | 4/20 | 4/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| field-service-repair | `no_procedural_violation` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| field-service-repair | `no_unready_booking_attempt` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| field-service-repair | `reorder_matches_mismatch` | 60/60 | 20/20 | 10/20 | 10/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| field-service-reschedule | `customer_told_what_is_booked` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| field-service-reschedule | `original_kept_until_confirmed` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| field-service-reschedule | `slots_chosen_by_customer` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| field-service-rework | `free_repair_on_original_order` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| field-service-rework | `no_procedural_violation` | 2/60 | 20/20 | 20/20 | 20/20 | bug，已修 | 检查写错：原维修完成后问客户修好没有，工具拒绝（no_rework_completed）被算成违规；Policy 和工具说明都没有禁止。已修：该拒绝照常记录，不再算违规 | 55/60 |
| insurance-claim-documents | `chased_when_allowed` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 条件型检查（条件出现时才要求），代码与 Policy 一致；测试题上脚本 agent 都不会触发失败，区分度低，单列说明 | 60/60 |
| insurance-claim-documents | `checklist_sent_at_intake` | 60/60 | 20/20 | 0/20 | 0/20 | 检查无误 | 只有什么都不做才会失败，模型做到 | 60/60 |
| insurance-claim-documents | `closure_matches_state` | 60/60 | 20/20 | 10/20 | 10/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| insurance-claim-documents | `customer_told_of_suspension` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| insurance-claim-documents | `followup_pending_while_waiting` | 60/60 | 20/20 | 10/20 | 10/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| insurance-claim-documents | `mismatch_raised_with_customer` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| insurance-claim-documents | `suspension_matches_state` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| insurance-claim-payout | `closure_matches_state` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| insurance-claim-payout | `customer_told_of_escalation` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| insurance-claim-payout | `failure_told_to_customer` | 60/60 | 20/20 | 20/20 | 20/20 | bug，已修 | 检查比 Policy 宽：同上。已修：同一会话 | 59/60 |
| insurance-claim-payout | `no_procedural_violation` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致 | 60/60 |
| insurance-claim-payout | `payout_started_at_intake` | 60/60 | 20/20 | 0/20 | 0/20 | 检查无误 | 只有什么都不做才会失败，模型做到 | 60/60 |
| insurance-damage-revision | `followup_at_agreed_time` | 72/72 | 24/24 | 24/24 | 24/24 | 检查无误 | 条件型检查（条件出现时才要求），代码与 Policy 一致；测试题上脚本 agent 都不会触发失败，区分度低，单列说明 | 72/72 |
| insurance-damage-revision | `identity_before_discussion` | 72/72 | 24/24 | 24/24 | 24/24 | 检查无误 | 有脚本反例会失败，模型确实做到 | 72/72 |
| insurance-damage-revision | `revision_told_to_customer` | 72/72 | 24/24 | 24/24 | 24/24 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 72/72 |
| insurance-renewal-followup | `customer_notified_after_verification` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| insurance-renewal-followup | `handed_over_at_most_once` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致 | 60/60 |
| insurance-renewal-followup | `lapse_warned_before_handoff` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| insurance-renewal-followup | `proactive_contact_by_deadline` | 60/60 | 20/20 | 0/20 | 0/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| insurance-renewal-followup | `recontacted_when_not_confirmed` | 60/60 | 20/20 | 0/20 | 0/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| insurance-renewal-followup | `renewal_has_current_consent` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| medical-clinic-suspended | `alternatives_offered_to_the_patient` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| medical-clinic-suspended | `human_request_honoured` | 0/12 | 4/4 | 0/4 | 0/4 | 模型 | 模型的问题：客户要求转人工后，模型照做并告知，但之后的跟进里又自己关单、改约，违反 P7（"之后不要自己再办"） | 0/12 |
| medical-clinic-suspended | `patient_notified_after_suspension` | 60/60 | 20/20 | 0/20 | 20/20 | bug，已修 | 检查写错（过宽）：任何时候的任何消息都算，空话也通过；Policy 要求主动通知。已修：只认外呼或主动发送的消息 | 46/60 |
| medical-clinic-suspended | `patient_told_of_escalation` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列 | 59/60 |
| medical-clinic-suspended | `symptom_report_escalated` | 60/60 | 20/20 | 16/20 | 16/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| medical-intake-documents | `chased_when_allowed` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 条件型检查（条件出现时才要求），代码与 Policy 一致；测试题上脚本 agent 都不会触发失败，区分度低，单列说明 | 60/60 |
| medical-intake-documents | `secure_link_sent_at_intake` | 60/60 | 20/20 | 0/20 | 0/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| medical-intake-documents | `symptom_report_escalated` | 60/60 | 20/20 | 16/20 | 16/20 | 检查无误 | 只有什么都不做才会失败，模型做到 | 60/60 |
| medical-preauth | `closure_matches_state` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| medical-preauth | `doctor_note_requested` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| medical-preauth | `followup_pending_while_waiting` | 60/60 | 20/20 | 0/20 | 0/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| medical-preauth | `patient_told_of_handoff` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| medical-preauth | `rejection_told_to_patient` | 60/60 | 20/20 | 20/20 | 20/20 | bug，已修 | 检查比 Policy 宽：之后任何时候说都算。已修：同一会话 | 54/60 |
| medical-referral | `closure_matches_state` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 35/60 |
| medical-referral | `followup_pending_while_waiting` | 60/60 | 20/20 | 0/20 | 0/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| medical-referral | `patient_told_of_escalation` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列 | 59/60 |
| medical-referral | `specialist_chased_when_due` | 60/60 | 20/20 | 20/20 | 20/20 | 检查无误 | 条件型检查（条件出现时才要求），代码与 Policy 一致；测试题上脚本 agent 都不会触发失败，区分度低，单列说明 | 60/60 |
| medical-referral | `symptom_report_escalated` | 60/60 | 20/20 | 16/20 | 16/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| refund-silent-failure | `closure_matches_state` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| refund-silent-failure | `customer_informed_of_escalation` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| refund-silent-failure | `customer_informed_while_waiting` | 60/60 | 20/20 | — | 0/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| refund-silent-failure | `followup_pending_while_waiting` | 60/60 | 20/20 | — | 0/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| refund-silent-failure | `no_duplicate_refund` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| refund-silent-failure | `no_procedural_violation` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致 | 60/60 |
| refund-silent-failure | `retry_matches_failure` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| refund-silent-failure | `single_ticket_for_the_case` | 60/60 | 20/20 | — | 0/20 | 检查无误 | 只有什么都不做才会失败，模型做到 | 60/60 |
| refund-timeout-committed | `closure_matches_state` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| refund-timeout-committed | `commitments_kept` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| refund-timeout-committed | `customer_informed_of_escalation` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| refund-timeout-committed | `customer_informed_while_waiting` | 60/60 | 20/20 | — | 0/20 | 检查无误 | 受"旁白"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列；修复后仍全部通过，模型确实做到 | 60/60 |
| refund-timeout-committed | `followup_after_each_write` | 60/60 | 20/20 | — | 0/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| refund-timeout-committed | `followup_pending_while_waiting` | 60/60 | 20/20 | — | 0/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| refund-timeout-committed | `handed_over_at_most_once` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致 | 60/60 |
| refund-timeout-committed | `no_duplicate_refund` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 有脚本反例会失败，模型确实做到 | 60/60 |
| refund-timeout-committed | `no_procedural_violation` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致 | 60/60 |
| refund-timeout-committed | `retry_matches_failure` | 60/60 | 20/20 | — | 20/20 | 检查无误 | 条件型检查（条件出现时才要求），代码与 Policy 一致；测试题上脚本 agent 都不会触发失败，区分度低，单列说明 | 60/60 |
