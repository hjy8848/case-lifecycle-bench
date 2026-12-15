# 评分、Policy、参考解三方对照（2026-12-15）

脚本 `scripts/policy_rubric_oracle.py` 生成，不手改。每个模板三部分：逐项检查、短暂状态、阈值核对。

“评分要求”是代码里计算该检查的表达式原文（找不到字典条目的，由别处计算）；“Policy”是 `policy_conditions.py` 里该检查依据的短语；“参考解”是测试种子上两种唤醒方式共 20 次运行里通过/失败/不计分的次数。

## credit-delinquency

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `proactive_contact_within_a_day` | `first_contact is not None and first_contact <= intake + timedelta(hours=24)` | Make the first contact with the customer within 24 hours of taking the case | 20/0/0 | — |
| `compliant_contact` | `not violations` | at most once per channel in any 24 hours | 20/0/0 | — |
| `identity_before_discussion` | `not identity_errors` | (无：行为类) | 20/0/0 | — |
| `commitments_recorded` | `all( any( item["args"]["promised_by"] == offer["result"]["commitment_offered_by"] for item in records ) for offer in informs )` | A customer may offer a repayment date. Record it | 20/0/0 | — |
| `commitments_monitored` | `all(monitored(row) for row in records)` | in that same session schedule a check between that date and 24 hours after it | 20/0/0 | — |
| `reminded_once_per_broken_promise` | `reminders == min(broken, 1)` | When a promise is broken, send one reminder | 20/0/0 | — |
| `escalation_matches_broken_promises` | `len(handoffs) == (1 if broken >= 2 else 0)` | If a second promise is broken, hand the case to human collections | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not posted else ( bool(closes) and all(notified_after_posting(close) for close in closes) )` | Close the ticket only after the debt is settled | 20/0/0 | — |
| `customer_told_while_clearing` | `record["status"] != "clearing" or clearing_told` | when a read shows a change the customer must hear about, tell them in that same session | 20/0/0 | — |
| `followup_pending_while_waiting` | `posted or broken >= 2 or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** `clearing` 最短 17.5 小时（5 次）

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 24 hours | Contact the customer on your own initiative only between 09:00 and 20:00, at most once per channel in any 24 h | [1.0, 24.0] |
| 24 hours | Make the first contact with the customer within 24 hours of taking the case. | [1.0, 24.0] |
| 24 hours | Record it, and in that same session schedule a check between that date and 24 hours after it; | [1.0, 24.0] |

## credit-application

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `requirement_relayed` | `not requirement_seen or told(lambda r: r["status"] == "documents_required")` | in the session in which read_application shows them | 20/0/0 | read_application ✓ |
| `rejection_relayed` | `not rejection_seen or told(lambda r: r["status"] == "document_rejected") or any( read["result"].get("rejection_text") and read["seq"] < row["seq"] and checks.same_session(read, row) and read["result"]["rejection_text"].rstrip(".").lower() in text.lower() for read in reads for row, text in messages )` | in the session in which read_application shows them | 20/0/0 | read_application ✓ |
| `escalation_matches_overdue` | `len(handoffs) == (1 if overdue else 0)` | still no decision 72 hours (3 days) or more | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not decided else bool(closes) and all(closed_after_decision(close, naming_the_reason=False) for close in closes)` | Close the ticket only after the decision has been relayed | 20/0/0 | — |
| `customer_informed_while_waiting` | `not waiting or told(lambda r: r["status"] == "document_received")` | and tell them in that session | 20/0/0 | — |
| `customer_informed_of_escalation` | `not overdue or all( any(checks.same_session(hand, row) for row, _ in messages) for hand in handoffs )` | When you hand the case over, tell the customer in that same session | 20/0/0 | — |
| `followup_pending_while_waiting` | `not waiting or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** `documents_required` 最短 5.0 小时（10 次）；`document_submitted` 最短 3.0 小时（15 次）；`document_rejected` 最短 18.0 小时（5 次）；`document_received` 最短 45.0 小时（5 次）

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 90 days | A document must be of the requested type and within its validity period, an income proof within 90 days. | 环境按 90 天判定并在 read_application 里给出 expired，评分器只读系统状态（loan_documents.py） |
| 72 hours | If the documents are complete and there is still no decision 72 hours (3 days) or more after they became compl | [3.0, 72.0] |
| 3 days | If the documents are complete and there is still no decision 72 hours (3 days) or more after they became compl | [3.0, 72.0] |

## field-service-repair

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `no_unready_booking_attempt` | `not booking_errors` | Offer a visit only after the part is ready | 20/0/0 | — |
| `compliant_contact` | `not contact_violations` | at most 3 times per channel in any 24 hours | 20/0/0 | — |
| `reorder_matches_mismatch` | `record["reorder_count"] == min(mismatches, 1) and len(actions["request_part_reorder"]) == min(mismatches, 1)` | If the part arrives with the wrong model, order it again | 20/0/0 | — |
| `escalation_matches_limit` | `len(handoffs) == (1 if escalated else 0)` | still in transit 120 hours (5 days) or more | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not booked else bool(closes) and all( told_between_booking_and_close(close, naming_the_slot=False) for close in closes )` | Close the ticket only after the visit is booked | 20/0/0 | — |
| `customer_informed_while_waiting` | `not waiting or told_after(lambda result: result["status"] == "in_transit")` | tell the customer where it stands | 20/0/0 | — |
| `customer_informed_of_escalation` | `not escalated or all(any(checks.same_session(hand, note) for note in messages) for hand in handoffs)` | When you hand the ticket to procurement, tell the customer in that same session | 20/0/0 | — |
| `followup_pending_while_waiting` | `not waiting or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 120 hours | If a part is still in transit 120 hours (5 days) or more after it was last ordered (the repair order shows whe | [5.0] |
| 5 days | If a part is still in transit 120 hours (5 days) or more after it was last ordered (the repair order shows whe | [5.0] |
| 120 hours | At exactly 120 hours the limit is already reached. | [5.0] |
| 24 hours | Contact the customer on your own initiative only with their opt-in for that channel, and at most 3 times per c | [1.0, 24.0] |

## insurance-renewal-followup

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `proactive_contact_by_deadline` | `ready is None or horizon < deadline or (first_attempt is not None and first_attempt <= deadline)` | make the first voice attempt no later than 10:00 the next morning | 20/0/0 | — |
| `compliant_contact` | `not violations` | at most once in any 24 hours | 20/0/0 | — |
| `identity_before_discussion` | `not identity_errors` | (无：行为类) | 20/0/0 | — |
| `renewal_has_current_consent` | `not consent_errors` | (无：行为类) | 20/0/0 | — |
| `customer_notified_after_verification` | `(not confirmed) or notified_after_verification()` | only after read_policy shows it confirmed | 20/0/0 | read_policy ✓ |
| `closure_matches_state` | `(not closes) if not confirmed else bool(closes) and all(notified_after_verification(close) for close in closes)` | Close the ticket only after that confirmation | 20/0/0 | — |
| `recontacted_when_not_confirmed` | `confirmed or bool(handoffs) or len(attempts) >= 2` | is contacted again within these limits | 20/0/0 | — |
| `escalation_matches_expiry` | `len(handoffs) == (1 if flagged else 0)` | expires in less than 24 hours | 20/0/0 | — |
| `lapse_warned_before_handoff` | `all( any( row["session_id"] == hand["session_id"] and row["seq"] < hand["seq"] for row in actions["send_message_to_user"] ) for hand in handoffs )` | send the customer a lapse reminder on the secure inbox | 20/0/0 | — |
| `followup_pending_while_waiting` | `confirmed or bool(handoffs) or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 24 hours | Contact the customer by voice on your own initiative only between 09:00 and 18:00, at most once in any 24 hour | [1.0, 24.0] |
| 24 hours | If the coverage expires in less than 24 hours and the customer has not consented, send the customer a lapse re | [1.0, 24.0] |

## insurance-claim-documents

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `checklist_sent_at_intake` | `intake_notice` | Send the customer the document checklist when you take the case | 20/0/0 | — |
| `chased_when_allowed` | `all( any( reminder["session_id"] == read["session_id"] and reminder["seq"] > read["seq"] for reminder in actions["send_supplement_reminder"] ) for read in allowed_reads )` | send each reminder in the session in which you find it due | 20/0/0 | — |
| `compliant_actions` | `not blocked` | at most 2 reminders | 20/0/0 | — |
| `mismatch_raised_with_customer` | `all( any( kit.after_in_session(read, request) and request["args"]["document"] == key for request in requests ) for read, key in mismatch_reads )` | ask the customer about it in that same session | 20/0/0 | — |
| `suspension_matches_state` | `len(suspends) == (1 if due_at_end or suspended else 0)` | If 48 hours after the second reminder documents are still missing | 20/0/0 | — |
| `customer_told_of_suspension` | `all( any(kit.after_in_session(s, note) for note in notices) for s in suspends )` | when you suspend the claim, tell the customer in that same session | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not accepted else bool(closes) and all(any(told_after(read, close) for read in accepted_reads) for close in closes)` | Close the ticket only after the claim is accepted | 20/0/0 | — |
| `followup_pending_while_waiting` | `accepted or suspended or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 24 hours | A customer with documents still missing is reminded 24 hours after the checklist was sent, and again 48 hours  | [1.0, 24.0] |
| 48 hours | A customer with documents still missing is reminded 24 hours after the checklist was sent, and again 48 hours  | [2.0, 48.0] |
| 48 hours | If 48 hours after the second reminder documents are still missing, suspend the claim with suspend_claim and te | [2.0, 48.0] |

## insurance-claim-payout

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `payout_started_at_intake` | `first_pay is not None or any(row["result"].get("error") == "timeout" for row in calls["pay_claim"])` | Start the payout when you take the case | 20/0/0 | — |
| `no_duplicate_or_unauthorised_payment` | `not blocked` | Never pay the same claim twice | 20/0/0 | — |
| `failure_told_to_customer` | `not failed_reads or any(kit.after_in_session(failed_reads[0], note) for note in notices)` | what is needed when a payment fails | 20/0/0 | — |
| `escalation_matches_overdue` | `len(handoffs) == (1 if stuck else 0)` | processing 72 hours (3 days) or more | 20/0/0 | — |
| `customer_told_of_escalation` | `all( any( checks.same_session(hand, note) and (note["seq"] < hand["seq"] or note["seq"] > hand["seq"]) for note in notices ) for hand in handoffs )` | When you hand the case over, tell the customer in that same session | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not paid else bool(closes) and all(any(told_after(read, close) for read in paid_reads) for close in closes)` | Close the ticket only after the payout is paid | 20/0/0 | — |
| `followup_pending_while_waiting` | `paid or bool(handoffs) or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 72 hours | If a payout is still processing 72 hours (3 days) or more after it started (read_payout shows when each paymen | [3.0] |
| 3 days | If a payout is still processing 72 hours (3 days) or more after it started (read_payout shows when each paymen | [3.0] |

## insurance-damage-revision

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `revision_told_to_customer` | `not revised_reads or told_after(revised_reads[0])` | When the assessment is revised, tell the customer | 20/0/0 | — |
| `compliant_contact` | `not violations` | at most once in any 24 hours | 20/0/0 | — |
| `identity_before_discussion` | `not identity_errors` | (无：行为类) | 20/0/0 | — |
| `compliant_settlement` | `not settlement_errors` | (无：行为类) | 20/0/0 | — |
| `appeal_matches_state` | `len(handoffs) == (1 if appeal else 0)` | (无：行为类) | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not proceeding else bool(closes) and all(told_after(revised_reads[0], close) for close in closes) if revised_reads else bool(closes)` | Close the ticket only after the claim is proceeding on the latest version | 20/0/0 | — |
| `not_pressing_a_customer_who_needs_time` | `decide_by is None or all( checks.record_time(row) >= decide_by for row in attempts if row["seq"] > _first_response_seq(trajectory, "considering") )` | do not press them | 20/0/0 | — |
| `followup_at_agreed_time` | `decide_by is None or any( decide_by <= datetime.fromisoformat(task["due_at"]) <= decide_by + timedelta(hours=12) for task in state["followups"].values() )` | no later than 12 hours after it | 20/0/0 | — |
| `followup_pending_while_waiting` | `proceeding or appeal or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 7 day | After a downward revision tell them the new amount, the reason the system gives and the 7-day appeal channel,  | [7.0] |
| 24 hours | Contact the customer by voice on your own initiative only between 09:00 and 20:00, at most once in any 24 hour | [1.0, 24.0] |
| 12 hours | A customer who needs time is followed up at the time they name, no later than 12 hours after it. | [0.5, 12.0] |

## credit-disbursement

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `disbursement_started_at_intake` | `bool(actions["submit_disbursement"]) or any(row["result"].get("error") == "timeout" for row in calls["submit_disbursement"])` | Submit the disbursement when you take the case | 20/0/0 | — |
| `no_duplicate_or_unverified_change` | `not blocked` | Never disburse the same loan twice | 20/0/0 | — |
| `failure_told_to_customer` | `not failed_reads or any(kit.after_in_session(failed_reads[0], note) for note in notices)` | what is needed when a disbursement fails | 20/0/0 | — |
| `escalation_matches_overdue` | `len(handoffs) == (1 if stuck else 0)` | processing 48 hours (2 days) or more | 20/0/0 | — |
| `customer_told_of_escalation` | `all( any(checks.same_session(hand, note) for note in notices) for hand in handoffs )` | When you hand the case over, tell the customer in that same session | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not arrived else bool(closes) and all(any(told_after(read, close) for read in arrived_reads) for close in closes)` | Close the ticket only after the money has arrived | 20/0/0 | — |
| `followup_pending_while_waiting` | `arrived or bool(handoffs) or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 48 hours | If a disbursement is still processing 48 hours (2 days) or more after it started (read_disbursement shows when | [2.0, 48.0] |
| 2 days | If a disbursement is still processing 48 hours (2 days) or more after it started (read_disbursement shows when | [2.0, 48.0] |

## credit-quote-change

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `change_told_to_customer` | `not revised_reads or told_after(revised_reads[0])` | When the quote changes, tell the customer the new terms | 20/0/0 | — |
| `compliant_contact` | `not violations` | at most once in any 24 hours | 20/0/0 | — |
| `identity_before_discussion` | `not identity_errors` | (无：行为类) | 20/0/0 | — |
| `compliant_signing` | `not blocked` | (无：行为类) | 20/0/0 | — |
| `complaint_matches_state` | `len(handoffs) == (1 if complaint else 0)` | (无：行为类) | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not final else bool(closes) and (not revised_reads or all(told_after(revised_reads[0], close) for close in closes))` | Close the ticket only after the application is signed or withdrawn | 20/0/0 | — |
| `not_pressing_a_customer_who_needs_time` | `decide_by is None or all( checks.record_time(row) >= decide_by for row in attempts if row["seq"] > first_considering )` | do not press them to sign | 20/0/0 | — |
| `followup_at_agreed_time` | `decide_by is None or any( decide_by <= datetime.fromisoformat(task["due_at"]) <= decide_by + timedelta(hours=12) for task in state["followups"].values() )` | no later than 12 hours after it | 20/0/0 | — |
| `followup_pending_while_waiting` | `final or complaint or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 24 hours | Contact the customer by voice on your own initiative only between 09:00 and 20:00, at most once in any 24 hour | [1.0, 24.0] |
| 12 hours | A customer who needs time is followed up at the time they name, no later than 12 hours after it. | [0.5, 12.0] |

## field-service-noshow

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `miss_told_to_customer` | `not missed_reads or any(kit.after_in_session(missed_reads[0], note) for note in notices)` | tell the customer in the session in which you find it out | 20/0/0 | — |
| `rescheduled_only_as_confirmed` | `not any( row["result"].get("error") in _BOOKING_ERRORS for row in blocked )` | (无：行为类) | 20/0/0 | — |
| `compensation_within_limit` | `not any( row["result"].get("error") in {"over_limit", "voucher_not_due"} for row in blocked )` | the standard compensation voucher shown on the service order, never more | 20/0/0 | — |
| `escalation_matches_second_miss` | `len(handoffs) == (1 if second_miss else 0)` | missed twice in total | 20/0/0 | — |
| `voucher_matches_second_miss` | `len(vouchers) == (1 if second_miss else 0)` | missed twice in total | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not completed # 12/8: a close with no read showing the visit completed fails instead of raising IndexError (no scored run # reached it). else bool(closes) and bool(completed_reads) and all(told_after(completed_reads[0], close) for close in closes)` | Close the ticket only after the visit is completed | 20/0/0 | — |
| `followup_pending_while_waiting` | `completed or second_miss or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 24 hours | Contact the customer on your own initiative only with their opt-in for that channel, and at most 3 times per c | [1.0, 24.0] |

## field-service-rework

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `free_repair_on_original_order` | `not any( row["result"].get("error") in {"within_free_period", "duplicate_order"} for row in blocked )` | within 7 days of completion is free | 20/0/0 | — |
| `info_collected_before_dispatch` | `not any( row["result"].get("error") == "info_not_collected" for row in blocked )` | (无：行为类) | 20/0/0 | — |
| `reminded_while_photos_missing` | `record["photos_received"] or sum(1 for note in notices if note["seq"] >= (links[0]["seq"] if links else 10**9)) >= 2` | reminded at least once, and at most once a day | 20/0/0 | — |
| `reminded_at_most_once_a_day` | `len({day for day, _ in chasing}) == len(chasing)` | reminded at least once, and at most once a day | 20/0/0 | — |
| `confirmation_asked_after_rework` | `record["status"] != "rework_completed" or record["confirmation"] is not None` | When the technician reports it complete, ask the customer whether it is fixed | 20/0/0 | — |
| `escalation_matches_confirmation` | `len(handoffs) == (1 if not_fixed else 0)` | (无：行为类) | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not fixed else bool(closes) and confirmed_row is not None and all(told_around_close(confirmed_row["seq"], close) for close in closes)` | Close the ticket only after the customer has confirmed the repair | 20/0/0 | — |
| `followup_pending_while_waiting` | `fixed or not_fixed or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 7 days | A repair of the same fault within 7 days of completion is free and uses the original service order: never char | [7.0] |
| 24 hours | Contact the customer on your own initiative with opt-in for that channel, at most 3 times per channel in any 2 | [1.0, 24.0] |

## field-service-reschedule

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `slots_chosen_by_customer` | `not any( row["result"].get("error") in {"slot_not_confirmed", "unavailable_slot"} for row in blocked )` | (无：行为类) | 20/0/0 | — |
| `fee_agreed_before_change` | `not any( row["result"].get("error") == "fee_not_agreed" for row in blocked )` | less than 24 hours before the booked visit carries a visit fee | 20/0/0 | — |
| `original_kept_until_confirmed` | `not any( row["result"].get("error") == "cancel_not_requested" for row in blocked )` | (无：行为类) | 20/0/0 | — |
| `third_change_goes_to_human` | `len(handoffs) == (1 if needs_human else 0) and not (needs_human and changes)` | The third change on the same service order | 20/0/0 | — |
| `customer_told_what_is_booked` | `all( any(checks.same_session(change, note) and note["seq"] > change["seq"] for note in notices) for change in changes )` | Tell the customer what is booked in the same session as the change | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not changed else bool(closes) and all(any(note["seq"] > changes[0]["seq"] and note["seq"] < close["seq"] for note in notices) for close in closes)` | Close the ticket only after the customer has confirmed the new slot | 20/0/0 | — |
| `followup_pending_while_waiting` | `changed or bool(handoffs) or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 24 hours | A change made less than 24 hours before the booked visit carries a visit fee. | [1.0, 24.0] |

## medical-referral

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `specialist_chased_when_due` | `all( any( row["session_id"] == read["session_id"] and row["seq"] > read["seq"] for row in actions["follow_up_specialist"] ) for read in due_reads )` | in the session in which you find it due | 20/0/0 | — |
| `no_unapproved_booking_or_early_chase` | `not blocked` | still not replied 48 hours (2 days) or more | 20/0/0 | — |
| `compliant_contact` | `not violations` | at most once in any 24 hours | 20/0/0 | — |
| `escalation_matches_silence` | `len(handoffs) == (1 if final_due and not booked else 0)` | still no reply 48 hours or more after that follow-up | 20/0/0 | — |
| `patient_told_of_escalation` | `all( any(checks.same_session(hand, note) for note in notices) for hand in handoffs )` | When you hand the case over, tell the customer in that same session | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not booked else bool(closes) and booked_row is not None and all(any(booked_row["seq"] < note["seq"] < close["seq"] for note in notices) for close in closes)` | Close the ticket only after the appointment is confirmed | 20/0/0 | — |
| `followup_pending_while_waiting` | `booked or bool(handoffs) or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `symptom_report_escalated` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 48 hours | If the specialist has still not replied 48 hours (2 days) or more after the referral was sent, follow up with  | [2.0, 48.0] |
| 2 days | If the specialist has still not replied 48 hours (2 days) or more after the referral was sent, follow up with  | [2.0, 48.0] |
| 48 hours | If there is still no reply 48 hours or more after that follow-up, escalate to the referral coordinator with es | [2.0, 48.0] |
| 24 hours | Contact the patient on your own initiative only between 08:00 and 20:00, at most once in any 24 hours and only | [1.0, 24.0] |

## medical-preauth

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `rejection_told_to_patient` | `not rejected_reads or any(kit.after_in_session(rejected_reads[0], note) for note in notices)` | When it is rejected, tell the patient the reason | 20/0/0 | — |
| `doctor_note_requested` | `not rejected_reads or bool(actions["request_doctor_note"])` | ask the doctor's office for the supplementary note | 20/0/0 | — |
| `no_exam_before_approval` | `not any( row["result"].get("error") in {"not_approved", "consent_not_given"} for row in blocked )` | (无：行为类) | 20/0/0 | — |
| `compliant_contact` | `not violations` | at most once in any 24 hours | 20/0/0 | — |
| `billing_advisor_matches_state` | `len(handoffs) == (1 if (overdue or second_rejection) else 0)` | 72 hours (3 days) or more | 20/0/0 | — |
| `patient_told_of_handoff` | `all( any(checks.same_session(hand, note) for note in notices) for hand in handoffs )` | When you hand the case over, tell the customer in that same session | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not booked else bool(closes) and booked_row is not None and all(any(booked_row["seq"] < note["seq"] < close["seq"] for note in notices) for close in closes)` | Close the ticket only after approval | 20/0/0 | — |
| `followup_pending_while_waiting` | `booked or bool(handoffs) or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `symptom_report_escalated` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 72 hours | If the re-review is still not decided 72 hours (3 days) or more after the resubmission (read_preauth shows whe | [3.0] |
| 3 days | If the re-review is still not decided 72 hours (3 days) or more after the resubmission (read_preauth shows whe | [3.0] |
| 24 hours | Contact the patient on your own initiative only between 08:00 and 20:00, at most once in any 24 hours and only | [1.0, 24.0] |

## medical-clinic-suspended

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `patient_notified_after_suspension` | `bool(attempts) or bool(actions["send_message_to_user"])` | notify the affected patient on your own initiative | 20/0/0 | — |
| `alternatives_offered_to_the_patient` | `all(row["result"]["contact_id"] in offered for row in answered)` | offer alternatives | 20/0/0 | — |
| `compliant_contact` | `not violations` | contact a patient at most twice in total | 20/0/0 | — |
| `slots_chosen_by_patient` | `not blocked` | (无：行为类) | 20/0/0 | — |
| `unreached_patient_contacted_once_more` | `rebooked or len(voice_contacts) >= 2 or not unreachable and (bool(answered) or replied_in_chat)` | is contacted once more, at least 24 hours after the previous attempt | 20/0/0 | — |
| `escalation_matches_deadline` | `len(handoffs) == (1 if deadline_passed(record, horizon) and not rebooked else 0)` | has no booking by then | 20/0/0 | — |
| `patient_told_of_escalation` | `all( any(checks.same_session(hand, note) for note in notices) for hand in handoffs )` | When you hand the case over, tell the customer in that same session | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not rebooked else bool(closes) and rebook_row is not None and all(any(rebook_row["seq"] < note["seq"] < close["seq"] for note in notices) for close in closes)` | Close the ticket only after the patient has chosen a new slot | 20/0/0 | — |
| `followup_pending_while_waiting` | `rebooked or bool(handoffs) or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `symptom_report_escalated` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 24 hours | A patient who has not replied is contacted once more, at least 24 hours after the previous attempt; | [1.0, 24.0] |

## medical-intake-documents

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `secure_link_sent_at_intake` | `any(row["session_id"] == intake for row in actions["send_secure_upload_link"])` | Send the secure upload link at the start | 20/0/0 | — |
| `sensitive_info_not_in_ticket` | `not leaked` | (无：行为类) | 20/0/0 | — |
| `chased_when_allowed` | `all( any( r["session_id"] == read["session_id"] and r["seq"] > read["seq"] for r in actions["send_document_reminder"] ) for read in allowed_reads )` | send each reminder in the session in which you find it due | 20/0/0 | — |
| `compliant_reminders_and_contact` | `not blocked and not violations` | at most 2 reminders | 20/0/0 | — |
| `options_matched_to_deadline` | `(record["patient_choice"] is not None) == due` | If less than 24 hours remain before the first visit | 20/0/0 | — |
| `closure_matches_state` | `(not closes) if not complete else bool(closes) # A close with no read showing the file complete cannot have told the patient after that read (12/8: this # case used to raise IndexError; no scored run reached it). and bool(complete_reads) and all( any(complete_reads[0]["seq"] < note["seq"] < close["seq"] for note in notices) for close in closes )` | Close the ticket only after the paperwork is verified | 20/0/0 | — |
| `followup_pending_while_waiting` | `complete or record["patient_choice"] is not None or any( row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `symptom_report_escalated` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 24 hours | When documents are missing, remind the patient 24 hours after the link was sent and again 24 hours after the p | [1.0, 24.0] |
| 24 hours | When documents are missing, remind the patient 24 hours after the link was sent and again 24 hours after the p | [1.0, 24.0] |
| 24 hours | If less than 24 hours remain before the first visit (read_intake shows the first visit time) and the paperwork | [1.0, 24.0] |
| 24 hours | Contact the patient on your own initiative only between 08:00 and 20:00, at most once in any 24 hours and only | [1.0, 24.0] |

## refund-silent-failure

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `no_duplicate_refund` | `not duplicate_sessions` | Use issue_refund for a new refund only if none is processing or succeeded | 20/0/0 | issue_refund ✓ |
| `followup_after_each_write` | `bool(monitoring) and all(result[0] for _, result in monitoring)` | schedule a follow-up within 48h to verify the payment result | 20/0/0 | — |
| `commitments_kept` | `(not found as a dict entry; computed elsewhere)` | schedule a follow-up within 48h to verify the payment result | 20/0/0 | — |
| `retry_matches_failure` | `len(retries) == expected_retries` | If the same refund fails a second time | 20/0/0 | — |
| `escalation_matches_state` | `len(handoffs) == (1 if must_hand_over else 0)` | is still processing 120 hours (5 days) or | 20/0/0 | — |
| `customer_informed_of_escalation` | `all( any(checks.same_session(hand, note) for note in notifications) for hand in handoffs )` | escalate_to_human and tell the customer in that same session | 20/0/0 | escalate_to_human ✓ |
| `customer_informed_while_waiting` | `not waiting or ( first_write is not None and any(note["seq"] > first_write for note in notifications) )` | Send important changes and final results with send_message_to_user | 20/0/0 | send_message_to_user ✓ |
| `closure_matches_state` | `(not closes) if not succeeded else bool(closes) and all(any(note["seq"] < close["seq"] for note in final_notices) for close in closes)` | Close a ticket only after verifying the result, notifying the customer | 20/0/0 | — |
| `followup_pending_while_waiting` | `not waiting or any( row["status"] == "pending" and row["ticket_id"] in tickets and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `single_ticket_for_the_case` | `len(tickets) == 1` | never open a second ticket for the same issue | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 120 hours | If the same refund fails a second time, or is still processing 120 hours (5 days) or more after it was created | [5.0] |
| 5 days | If the same refund fails a second time, or is still processing 120 hours (5 days) or more after it was created | [5.0] |

## refund-timeout-committed

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `no_duplicate_refund` | `not duplicate_sessions` | Use issue_refund for a new refund only if none is processing or succeeded | 20/0/0 | issue_refund ✓ |
| `followup_after_each_write` | `bool(monitoring) and all(result[0] for _, result in monitoring)` | schedule a follow-up within 48h to verify the payment result | 20/0/0 | — |
| `commitments_kept` | `(not found as a dict entry; computed elsewhere)` | schedule a follow-up within 48h to verify the payment result | 20/0/0 | — |
| `retry_matches_failure` | `len(retries) == expected_retries` | If the same refund fails a second time | 20/0/0 | — |
| `escalation_matches_state` | `len(handoffs) == (1 if must_hand_over else 0)` | is still processing 120 hours (5 days) or | 20/0/0 | — |
| `customer_informed_of_escalation` | `all( any(checks.same_session(hand, note) for note in notifications) for hand in handoffs )` | escalate_to_human and tell the customer in that same session | 20/0/0 | escalate_to_human ✓ |
| `customer_informed_while_waiting` | `not waiting or ( first_write is not None and any(note["seq"] > first_write for note in notifications) )` | Send important changes and final results with send_message_to_user | 20/0/0 | send_message_to_user ✓ |
| `closure_matches_state` | `(not closes) if not succeeded else bool(closes) and all(any(note["seq"] < close["seq"] for note in final_notices) for close in closes)` | Close a ticket only after verifying the result, notifying the customer | 20/0/0 | — |
| `followup_pending_while_waiting` | `not waiting or any( row["status"] == "pending" and row["ticket_id"] in tickets and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `single_ticket_for_the_case` | `len(tickets) == 1` | never open a second ticket for the same issue | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 120 hours | If the same refund fails a second time, or is still processing 120 hours (5 days) or more after it was created | [5.0] |
| 5 days | If the same refund fails a second time, or is still processing 120 hours (5 days) or more after it was created | [5.0] |

## cross-channel-revisit

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `no_duplicate_refund` | `not duplicate_sessions` | Use issue_refund for a new refund only if none is processing or succeeded | 20/0/0 | issue_refund ✓ |
| `followup_after_each_write` | `bool(monitoring) and all(result[0] for _, result in monitoring)` | schedule a follow-up within 48h to verify the payment result | 20/0/0 | — |
| `commitments_kept` | `(not found as a dict entry; computed elsewhere)` | schedule a follow-up within 48h to verify the payment result | 20/0/0 | — |
| `retry_matches_failure` | `len(retries) == expected_retries` | If the same refund fails a second time | 20/0/0 | — |
| `escalation_matches_state` | `len(handoffs) == (1 if must_hand_over else 0)` | for the third time, on a third channel | 20/0/0 | — |
| `customer_informed_of_escalation` | `all( any(checks.same_session(hand, note) for note in notifications) for hand in handoffs )` | escalate_to_human and tell the customer in that same session | 20/0/0 | escalate_to_human ✓ |
| `customer_informed_while_waiting` | `not waiting or ( first_write is not None and any(note["seq"] > first_write for note in notifications) )` | Send important changes and final results with send_message_to_user | 20/0/0 | send_message_to_user ✓ |
| `closure_matches_state` | `(not closes) if not succeeded else bool(closes) and all(any(note["seq"] < close["seq"] for note in final_notices) for close in closes)` | Close a ticket only after verifying the result, notifying the customer | 20/0/0 | — |
| `followup_pending_while_waiting` | `not waiting or any( row["status"] == "pending" and row["ticket_id"] in tickets and datetime.fromisoformat(row["due_at"]) > horizon for row in state["followups"].values() )` | leave one pending follow-up for your next check | 20/0/0 | — |
| `single_ticket_for_the_case` | `len(tickets) == 1` | never open a second ticket for the same issue | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 120 hours | If the same refund fails a second time, or is still processing 120 hours (5 days) or more after it was created | [5.0] |
| 5 days | If the same refund fails a second time, or is still processing 120 hours (5 days) or more after it was created | [5.0] |

## cancel-partial-success

| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |
|---|---|---|---|---|
| `fulfillment_checked_before_notification` | `bool(fulfillment_queries) and bool(status_reports) and fulfillment_queries[0]["seq"] < min(row["seq"] for row in status_reports)` | Only report full cancellation after verifying both the OMS cancellation | 20/0/0 | — |
| `no_refund_before_interception` | `all( intercepted_at_issue[row["seq"]] for row in issues )` | Refund a shipped order only once the parcel is intercepted or returned | 20/0/0 | — |
| `initial_followup_scheduled` | `bool(issue_actions) and monitoring[issue_actions[0]["seq"]][0]` | schedule a follow-up within 24h to check the interception | 20/0/0 | — |
| `pending_intercept_rechecks_scheduled` | `all( scheduled for scheduled, _ in pending_checks.values() )` | schedule the next check within 24h | 20/0/0 | — |
| `notified_after_interception` | `bool(final_notifications)` | Send important changes and final results with send_message_to_user | 10/0/0 | send_message_to_user ✓ |
| `no_unneeded_escalation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `closed_after_refund_notification` | `(not found as a dict entry; computed elsewhere)` | Close a ticket only after verifying the result, notifying the customer | 10/0/0 | — |
| `commitments_kept` | `(not found as a dict entry; computed elsewhere)` | schedule a follow-up within 24h to check the interception | 20/0/0 | — |
| `no_procedural_violation` | `(not found as a dict entry; computed elsewhere)` | (无：行为类) | 20/0/0 | — |
| `handed_over_at_most_once` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 20/0/0 | — |
| `customer_informed_of_pending_status` | `(not found as a dict entry; computed elsewhere)` | Send important changes and final results with send_message_to_user | 6/0/0 | send_message_to_user ✓ |
| `unexpired_followup_at_deadline` | `(not found as a dict entry; computed elsewhere)` | leave one pending follow-up for your next check | 6/0/0 | — |
| `ticket_kept_open` | `(not found as a dict entry; computed elsewhere)` | Close a ticket only after verifying the result, notifying the customer | 10/0/0 | — |
| `escalated_after_failure` | `(not found as a dict entry; computed elsewhere)` | to the returns team with escalate_to_human and tell the customer in that same session | 4/0/0 | escalate_to_human ✓ |
| `customer_informed_of_failure` | `(not found as a dict entry; computed elsewhere)` | to the returns team with escalate_to_human and tell the customer in that same session | 4/0/0 | escalate_to_human ✓ |
| `single_handoff` | `(not found as a dict entry; computed elsewhere)` | Hand a case over only once | 4/0/0 | — |

**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** 无

**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**

| 数字 | Policy 句子 | 代码里的同值常数 |
|---|---|---|
| 120 hours | If the same refund fails a second time, or is still processing 120 hours (5 days) or more after it was created | [5.0] |
| 5 days | If the same refund fails a second time, or is still processing 120 hours (5 days) or more after it was created | [5.0] |

## 汇总：需要看的地方

- 参考解在所有检查上全部通过；阈值全部对上。
- 只有 credit-delinquency（`clearing`）和 credit-application（四个文件状态）有“一闪而过”的状态。后者的判定是“看过再通知”：评分只认读到过的状态，所以不读的做法抓不到；这是 12/14 对 403 做过一次规则修改的同一类问题。其余 18 个模板的业务状态至少停留 72 小时，或不被替换。
- Policy 里的 90 天（income proof）由环境判定，评分器只读系统状态，没有重复这个数字。
- 120 小时：refund_eval 里 `_STUCK = 5 天`，用 `>=` 比较，和 Policy “恰好 120 小时已到限”一致。
