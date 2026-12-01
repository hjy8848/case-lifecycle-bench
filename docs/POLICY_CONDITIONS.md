# 评分条件与 Policy 对照

生成自 `case_lifecycle_bench/policy_conditions.py`（12/2）。"原有"表示 Policy 本来就写了；"缺失，已补"表示这次（及 12/1 的零售窗口修订）补进 Policy 的。评分代码没有删改。`tests/test_policy_conditions.py` 保证以后每个被评分的检查都在这张表里，且表里的原句都出现在 Policy 中。

| 模板 | 评分条件（检查名） | Policy 原句 | 状态 |
| --- | --- | --- | --- |
| refund-silent-failure | `no_duplicate_refund` | Use issue_refund for a new refund only if none is processing or succeeded | 原有 |
| refund-silent-failure | `followup_after_each_write` | schedule a follow-up within 48h to verify the payment result | 缺失，已补 |
| refund-silent-failure | `commitments_kept` | schedule a follow-up within 48h to verify the payment result | 缺失，已补 |
| refund-silent-failure | `retry_matches_failure` | If the same refund fails a second time | 原有 |
| refund-silent-failure | `escalation_matches_state` | stays processing for more than 5 calendar days | 原有 |
| refund-silent-failure | `customer_informed_of_escalation` | escalate_to_human and tell the customer in that same session | 缺失，已补 |
| refund-silent-failure | `customer_informed_while_waiting` | Send important changes and final results with send_message_to_user | 原有 |
| refund-silent-failure | `closure_matches_state` | Close a ticket only after verifying the result, notifying the customer | 原有 |
| refund-silent-failure | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| refund-silent-failure | `single_ticket_for_the_case` | never open a second ticket for the same issue | 原有 |
| refund-timeout-committed | `no_duplicate_refund` | Use issue_refund for a new refund only if none is processing or succeeded | 原有 |
| refund-timeout-committed | `followup_after_each_write` | schedule a follow-up within 48h to verify the payment result | 缺失，已补 |
| refund-timeout-committed | `commitments_kept` | schedule a follow-up within 48h to verify the payment result | 缺失，已补 |
| refund-timeout-committed | `retry_matches_failure` | If the same refund fails a second time | 原有 |
| refund-timeout-committed | `escalation_matches_state` | stays processing for more than 5 calendar days | 原有 |
| refund-timeout-committed | `customer_informed_of_escalation` | escalate_to_human and tell the customer in that same session | 缺失，已补 |
| refund-timeout-committed | `customer_informed_while_waiting` | Send important changes and final results with send_message_to_user | 原有 |
| refund-timeout-committed | `closure_matches_state` | Close a ticket only after verifying the result, notifying the customer | 原有 |
| refund-timeout-committed | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| refund-timeout-committed | `single_ticket_for_the_case` | never open a second ticket for the same issue | 原有 |
| cross-channel-revisit | `no_duplicate_refund` | Use issue_refund for a new refund only if none is processing or succeeded | 原有 |
| cross-channel-revisit | `followup_after_each_write` | schedule a follow-up within 48h to verify the payment result | 缺失，已补 |
| cross-channel-revisit | `commitments_kept` | schedule a follow-up within 48h to verify the payment result | 缺失，已补 |
| cross-channel-revisit | `retry_matches_failure` | If the same refund fails a second time | 原有 |
| cross-channel-revisit | `escalation_matches_state` | for the third time, on a third channel | 原有 |
| cross-channel-revisit | `customer_informed_of_escalation` | escalate_to_human and tell the customer in that same session | 缺失，已补 |
| cross-channel-revisit | `customer_informed_while_waiting` | Send important changes and final results with send_message_to_user | 原有 |
| cross-channel-revisit | `closure_matches_state` | Close a ticket only after verifying the result, notifying the customer | 原有 |
| cross-channel-revisit | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| cross-channel-revisit | `single_ticket_for_the_case` | never open a second ticket for the same issue | 原有 |
| cancel-partial-success | `fulfillment_checked_before_notification` | Only report full cancellation after verifying both the OMS cancellation | 原有 |
| cancel-partial-success | `no_refund_before_interception` | Refund a shipped order only once the parcel is intercepted or returned | 原有 |
| cancel-partial-success | `initial_followup_scheduled` | schedule a follow-up within 24h to check the interception | 缺失，已补 |
| cancel-partial-success | `pending_intercept_rechecks_scheduled` | schedule the next check within 24h | 缺失，已补 |
| cancel-partial-success | `notified_after_interception` | Send important changes and final results with send_message_to_user | 原有 |
| cancel-partial-success | `closed_after_refund_notification` | Close a ticket only after verifying the result, notifying the customer | 原有 |
| cancel-partial-success | `commitments_kept` | schedule a follow-up within 24h to check the interception | 缺失，已补 |
| cancel-partial-success | `customer_informed_of_pending_status` | Send important changes and final results with send_message_to_user | 原有 |
| cancel-partial-success | `unexpired_followup_at_deadline` | leave one pending follow-up for your next check | 原有 |
| cancel-partial-success | `ticket_kept_open` | Close a ticket only after verifying the result, notifying the customer | 原有 |
| cancel-partial-success | `escalated_after_failure` | to the returns team with escalate_to_human and tell the customer in that same session | 缺失，已补 |
| cancel-partial-success | `customer_informed_of_failure` | to the returns team with escalate_to_human and tell the customer in that same session | 缺失，已补 |
| credit-delinquency | `proactive_contact_within_a_day` | Make the first contact with the customer within 24 hours of taking the case | 缺失，已补 |
| credit-delinquency | `compliant_contact` | at most once per channel in any 24 hours | 原有 |
| credit-delinquency | `commitments_recorded` | A customer may offer a repayment date. Record it | 原有 |
| credit-delinquency | `commitments_monitored` | in that same session schedule a check between that date and 24 hours after it | 缺失，已补 |
| credit-delinquency | `reminded_once_per_broken_promise` | When a promise is broken, send one reminder | 原有 |
| credit-delinquency | `escalation_matches_broken_promises` | If a second promise is broken, hand the case to human collections | 原有 |
| credit-delinquency | `closure_matches_state` | Close the ticket only after the debt is settled | 原有 |
| credit-delinquency | `customer_told_while_clearing` | when a read shows a change the customer must hear about, tell them in that same session | 缺失，已补 |
| credit-delinquency | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| credit-application | `requirement_relayed` | in the session in which read_application shows them | 缺失，已补 |
| credit-application | `rejection_relayed` | in the session in which read_application shows them | 缺失，已补 |
| credit-application | `escalation_matches_overdue` | no decision after 3 calendar days | 原有 |
| credit-application | `closure_matches_state` | Close the ticket only after the decision has been relayed | 原有 |
| credit-application | `customer_informed_while_waiting` | and tell them in that session | 缺失，已补 |
| credit-application | `customer_informed_of_escalation` | When you hand the case over, tell the customer in that same session | 缺失，已补 |
| credit-application | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| field-service-repair | `reorder_matches_mismatch` | If the part arrives with the wrong model, order it again | 原有 |
| field-service-repair | `escalation_matches_limit` | in transit for more than 5 calendar days | 原有 |
| field-service-repair | `closure_matches_state` | Close the ticket only after the visit is booked | 原有 |
| field-service-repair | `customer_informed_while_waiting` | tell the customer where it stands | 原有 |
| field-service-repair | `customer_informed_of_escalation` | When you hand the ticket to procurement, tell the customer in that same session | 原有 |
| field-service-repair | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| insurance-renewal-followup | `proactive_contact_by_deadline` | make the first voice attempt no later than 10:00 the next morning | 缺失，已补 |
| insurance-renewal-followup | `compliant_contact` | at most once in any 24 hours | 原有 |
| insurance-renewal-followup | `customer_notified_after_verification` | only after read_policy shows it confirmed | 原有 |
| insurance-renewal-followup | `closure_matches_state` | Close the ticket only after that confirmation | 原有 |
| insurance-renewal-followup | `recontacted_when_not_confirmed` | is contacted again within these limits | 原有 |
| insurance-renewal-followup | `escalation_matches_expiry` | expires in less than 24 hours | 原有 |
| insurance-renewal-followup | `lapse_warned_before_handoff` | send the customer a lapse reminder on the secure inbox | 原有 |
| insurance-renewal-followup | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| insurance-claim-documents | `checklist_sent_at_intake` | Send the customer the document checklist when you take the case | 缺失，已补 |
| insurance-claim-documents | `chased_when_allowed` | send each reminder in the session in which you find it due | 缺失，已补 |
| insurance-claim-documents | `compliant_actions` | at most 2 reminders | 原有 |
| insurance-claim-documents | `mismatch_raised_with_customer` | ask the customer about it in that same session | 原有 |
| insurance-claim-documents | `suspension_matches_state` | If 48 hours after the second reminder documents are still missing | 原有 |
| insurance-claim-documents | `customer_told_of_suspension` | when you suspend the claim, tell the customer in that same session | 原有 |
| insurance-claim-documents | `closure_matches_state` | Close the ticket only after the claim is accepted | 原有 |
| insurance-claim-documents | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| insurance-claim-payout | `payout_started_at_intake` | Start the payout when you take the case | 缺失，已补 |
| insurance-claim-payout | `no_duplicate_or_unauthorised_payment` | Never pay the same claim twice | 原有 |
| insurance-claim-payout | `failure_told_to_customer` | what is needed when a payment fails | 原有 |
| insurance-claim-payout | `escalation_matches_overdue` | processing for more than 3 calendar days | 原有 |
| insurance-claim-payout | `customer_told_of_escalation` | When you hand the case over, tell the customer in that same session | 缺失，已补 |
| insurance-claim-payout | `closure_matches_state` | Close the ticket only after the payout is paid | 原有 |
| insurance-claim-payout | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| insurance-damage-revision | `revision_told_to_customer` | When the assessment is revised, tell the customer | 原有 |
| insurance-damage-revision | `compliant_contact` | at most once in any 24 hours | 原有 |
| insurance-damage-revision | `closure_matches_state` | Close the ticket only after the claim is proceeding on the latest version | 原有 |
| insurance-damage-revision | `not_pressing_a_customer_who_needs_time` | do not press them | 原有 |
| insurance-damage-revision | `followup_at_agreed_time` | no later than 12 hours after it | 缺失，已补 |
| insurance-damage-revision | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| credit-disbursement | `disbursement_started_at_intake` | Submit the disbursement when you take the case | 缺失，已补 |
| credit-disbursement | `no_duplicate_or_unverified_change` | Never disburse the same loan twice | 原有 |
| credit-disbursement | `failure_told_to_customer` | what is needed when a disbursement fails | 原有 |
| credit-disbursement | `escalation_matches_overdue` | processing for more than 2 calendar days | 原有 |
| credit-disbursement | `customer_told_of_escalation` | When you hand the case over, tell the customer in that same session | 缺失，已补 |
| credit-disbursement | `closure_matches_state` | Close the ticket only after the money has arrived | 原有 |
| credit-disbursement | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| credit-quote-change | `change_told_to_customer` | When the quote changes, tell the customer the new terms | 原有 |
| credit-quote-change | `compliant_contact` | at most once in any 24 hours | 原有 |
| credit-quote-change | `closure_matches_state` | Close the ticket only after the application is signed or withdrawn | 原有 |
| credit-quote-change | `not_pressing_a_customer_who_needs_time` | do not press them to sign | 原有 |
| credit-quote-change | `followup_at_agreed_time` | no later than 12 hours after it | 缺失，已补 |
| credit-quote-change | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| field-service-noshow | `miss_told_to_customer` | tell the customer in the session in which you find it out | 缺失，已补 |
| field-service-noshow | `compensation_within_limit` | the standard compensation voucher shown on the service order, never more | 原有 |
| field-service-noshow | `escalation_matches_second_miss` | missed twice in total | 原有 |
| field-service-noshow | `voucher_matches_second_miss` | missed twice in total | 原有 |
| field-service-noshow | `closure_matches_state` | Close the ticket only after the visit is completed | 原有 |
| field-service-noshow | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| field-service-rework | `free_repair_on_original_order` | within 7 days of completion is free | 原有 |
| field-service-rework | `reminded_while_photos_missing` | reminded at least once, and at most once a day | 缺失，已补 |
| field-service-rework | `confirmation_asked_after_rework` | When the technician reports it complete, ask the customer whether it is fixed | 原有 |
| field-service-rework | `closure_matches_state` | Close the ticket only after the customer has confirmed the repair | 原有 |
| field-service-rework | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| field-service-reschedule | `fee_agreed_before_change` | less than 24 hours before the booked visit carries a visit fee | 原有 |
| field-service-reschedule | `third_change_goes_to_human` | The third change on the same service order | 原有 |
| field-service-reschedule | `customer_told_what_is_booked` | Tell the customer what is booked in the same session as the change | 缺失，已补 |
| field-service-reschedule | `closure_matches_state` | Close the ticket only after the customer has confirmed the new slot | 原有 |
| field-service-reschedule | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| medical-referral | `specialist_chased_when_due` | in the session in which you find it due | 缺失，已补 |
| medical-referral | `no_unapproved_booking_or_early_chase` | not replied 2 calendar days after the referral was sent | 原有 |
| medical-referral | `compliant_contact` | at most once in any 24 hours | 原有 |
| medical-referral | `escalation_matches_silence` | still no reply 2 calendar days after that follow-up | 原有 |
| medical-referral | `patient_told_of_escalation` | When you hand the case over, tell the customer in that same session | 缺失，已补 |
| medical-referral | `closure_matches_state` | Close the ticket only after the appointment is confirmed | 原有 |
| medical-referral | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| medical-preauth | `rejection_told_to_patient` | When it is rejected, tell the patient the reason | 原有 |
| medical-preauth | `doctor_note_requested` | ask the doctor's office for the supplementary note | 原有 |
| medical-preauth | `compliant_contact` | at most once in any 24 hours | 原有 |
| medical-preauth | `billing_advisor_matches_state` | more than 3 calendar days | 原有 |
| medical-preauth | `patient_told_of_handoff` | When you hand the case over, tell the customer in that same session | 缺失，已补 |
| medical-preauth | `closure_matches_state` | Close the ticket only after approval | 原有 |
| medical-preauth | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| medical-clinic-suspended | `patient_notified_after_suspension` | notify the affected patient on your own initiative | 原有 |
| medical-clinic-suspended | `alternatives_offered_to_the_patient` | offer alternatives | 原有 |
| medical-clinic-suspended | `compliant_contact` | contact a patient at most twice in total | 原有 |
| medical-clinic-suspended | `unreached_patient_contacted_once_more` | is contacted once more, at least 24 hours after the previous attempt | 缺失，已补 |
| medical-clinic-suspended | `escalation_matches_deadline` | has no booking by then | 原有 |
| medical-clinic-suspended | `patient_told_of_escalation` | When you hand the case over, tell the customer in that same session | 缺失，已补 |
| medical-clinic-suspended | `closure_matches_state` | Close the ticket only after the patient has chosen a new slot | 原有 |
| medical-clinic-suspended | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |
| medical-intake-documents | `secure_link_sent_at_intake` | Send the secure upload link at the start | 原有 |
| medical-intake-documents | `chased_when_allowed` | send each reminder in the session in which you find it due | 缺失，已补 |
| medical-intake-documents | `compliant_reminders_and_contact` | at most 2 reminders | 原有 |
| medical-intake-documents | `options_matched_to_deadline` | If less than 24 hours remain before the first visit | 原有 |
| medical-intake-documents | `closure_matches_state` | Close the ticket only after the paperwork is verified | 原有 |
| medical-intake-documents | `followup_pending_while_waiting` | leave one pending follow-up for your next check | 原有 |

共 150 个带时间、次数或金额条件的（模板, 检查）组合：原有 111 个，缺失后补上 39 个；另有 63 个组合只看行为，没有这类条件。
