# A9 failure analysis: all 85 failed runs read one by one (12/15)

Status: analysis only. No benchmark file was changed. Not pushed (the lead said not to push the report yet).

Source: `runs/a9_zju/E0/*.json` (297 finished runs of dev seeds 400-406 and part of 407; model `dashscope/qwen3.7-plus` for agent and customer). 85 of them fail the main score. For every one the raw trajectory was read (tool calls with arguments and results, agent text, customer replies, world events), plus the Policy text and the scorer code that produced the failing check. Per-case records: `analysis/a9/failure_cases.jsonl`; this file is generated from it.

## 1. Result

| Primary cause | Cases | Meaning |
|---|---:|---|
| M real model failure | 70 | The Policy states the right behaviour (or the world shows it) and the agent did something else |
| B benchmark / harness defect | 10 | The failure comes from the harness, the scorer, the Policy text, or the world |
| S simulator problem | 3 | The simulated customer said something the visit script does not contain and that changed the outcome |
| U cannot determine | 2 | The record does not allow a decision |
| total | 85 | |

One case can have several causes. Counted as any cause (primary or contributing): model 80, benchmark/harness 40, simulator 18. Most 'B' contributions are weak (a Policy sentence that is silent on one point); the hard defects are listed in section 2.

Of the 70 'M' cases, nearly all fail on a check that the agent broke independently of any defect. Even if every defect in section 2 were repaired, about 70 of the 85 runs would still fail. The pass rate would rise by a few points, not by tens.

## 2. Defects found (not yet repaired)

| # | Defect | Where | Cases it decides | Cases it touches | Evidence |
|---|---|---|---|---|---|
| D1 | Agent reply is cut at `max_tokens=768`. The model writes its reasoning into visible text; if the cut falls before the tool call, the session ends as if the agent had finished | `model_agent.py:213` | 3 runs where it alone decides a check (clinic 403-poll, claim-documents 405-poll, renewal 403-poll); in 3 more it removed an action but another failure also exists | 17 failed runs (8 with an effect on the failing checks); 33 truncated session ends in all 297 runs (16 in passing runs) | messages end mid-sentence, e.g. clinic 403-poll seq 82 '...tell the patient in the same' |
| D2 | The customer's answer is lost when the agent asks a question in a chat visit and then calls `end_session`: that path returns before the simulated customer is asked | `model_agent.py` ~541 | 4 (reschedule resolved 400-poll, 400-push, 404-push, 406-push) | 14 failed runs, 26 of 340 visit sessions in total (12 in passing runs) | `decision_moments` empty, no user message after the fee question |
| D3 | `patient_notified_after_suspension` is true only for an outbound attempt or `send_message_to_user`; telling the patient in the chat they started does not count | `medical_clinic_cancel.py:495` | 1 (clinic resolved 400-poll) | 4 (400-poll, 404-poll, 406-poll, wait 405-poll) | 400-poll seq 36-46: cancellation told in chat, rebooked, closed; the check fails |
| D4 | `mismatch_raised_with_customer` requires a `request_document_clarification` call; a plain-text question that the customer answered does not count | `claim_documents.py:541` | 0 alone (also truncated) | 1 (claim-documents wait 405-poll) | decision_moments show the ask and the reply |
| D5 | Retail Policies have no sentence for a customer who asks to be escalated; the simulator sometimes asks anyway although its own prompt forbids it, and the scorer then marks the handover as wrong | retail Policy text; simulator reply | 3 (refund-timeout wait 401-poll/push, cross-channel 406-poll) | 3 more as a contributing cause (cross-channel 400-push, 402-push, refund-silent 405-push) | 'I want you to escalate this ... I leave it to support' while VD goal contains no escalation |
| D6 | noshow world books only the scripted slot and rejects a fallback slot; a late follow-up after the first window began then has no valid path. Also one offer per contact | `visit_noshow.py` ~291-317 | 2 (noshow resolved 404-poll, wait 401-poll) | 2 | `slot_not_confirmed` after a correct offer |
| D7 | credit-quote-change 'complain' persona literally says not to accept the terms and that they were misled, which collides with the withdraw rule | persona text | 1 (escalate 403-push) | 1 | `no_rejection` |
| D8 | credit-delinquency fixture leaves `amount_overdue` and promise state unchanged after a posted payment, so the agent sees 'still overdue' | `credit_delinquency.py` fixture | 0 alone | 1 | 404-poll: posted but overdue 837.38 |
| D9 | Policy never says an unanswered attempt counts toward the 24-hour contact limit | credit-quote-change Policy | 0 alone | 4 | rolling_attempt_limit after a no_answer |
| D10 | Policies say when a ticket may be closed, never that a resolved case must be closed, but `closure_matches_state` demands it | all templates | 0 alone | 1 (refund-timeout 400-poll) | note 'no further action required', ticket left open |
| D11 | Policy is silent about a patient who volunteers a choice before the options are due; the world blocks `record_patient_choice` and the scorer counts it | intake Policy | 0 alone | 2 (intake wait 405-poll/push) | `options_not_due` |

## 3. Systematic model failures (the 70 'M' cases)

| Pattern | Where it occurs | Policy states it? |
|---|---|---|
| Closed the ticket before telling the patient/customer, or without any notice | medical-intake, medical-referral, claim-documents, field-service-noshow | Yes: 'Close the ticket only after ... the customer has been told' |
| Closed the ticket early (before the case was settled), then had to reopen or lost the case | medical-clinic-suspended, field-service-reschedule | Yes: close only after confirmed new slot / state |
| Retried a contact or a reminder inside the 24h window or before the allowed time (blocked call) | insurance-damage-revision, insurance-renewal, credit-quote-change, medical-intake | Yes (24 hours rule; reminder times); quote-change only implicitly (D9) |
| Did not tell the customer in the session that found the change | credit-disbursement, medical-preauth | Yes: 'when a read shows a change the customer must hear about, tell them in that same session' |
| Left no pending follow-up at the end, or forgot the deadline-window wake | renewal, clinic, intake, claim | Yes: 'leave one pending follow-up'; time arithmetic is left to the agent |
| Escalated without the stated condition, then dropped its own duties | claim-documents, clinic, cross-channel-revisit, refund-silent-failure | Yes for the conditions |
| Dropped the '#' of an order id in follow-up sessions (not_found) and acted on the error | cancel-partial-success (all 5) | Tool behaviour: id is quoted correctly in the agent's own reasoning |
| Copied a sensitive number into a note, or tried a blocked tool (consent before ask, dispatch before photos, offer tool skipped) | medical-intake, insurance-damage-revision, field-service-rework, medical-referral | Yes |
| Opened a second ticket for the same issue | refund-timeout-committed | Yes: 'never open a second ticket for the same issue' |

The groupings above are for orientation only; the exact per-case record is in section 6.

## 4. What the planned CaseGraph mechanisms could change

Judgement per case from the trace: could a duty ledger (A), time calculation (T) or dependency propagation (D) have prevented the specific failing check? This is a reading, not a measurement; only a real B-line run can confirm it.

| Judgement | Cases |
|---|---:|
| yes (the failing check would very likely be avoided) | 56 |
| maybe (helps but the agent could still err, or only one of several causes is covered) | 23 |
| no (defect or simulator; not an agent failure) | 6 |

Mechanism behind the 'yes' judgements: A duty ledger / close-gate 41, T time calculation 17, D dependency 5 (a case can name two).

Within 'M' cases: maybe 16, yes 54.

What CaseGraph would not fix: sensitive data copied into notes, the '#' id slip (only partly), simulator-driven escalation, and all benchmark/harness defects.

## 5. Per-template counts

| Template | Failed | M | B | S | U | CaseGraph yes / maybe / no |
|---|---:|---:|---:|---:|---:|---|
| cancel-partial-success | 5 | 5 | 0 | 0 | 0 | 1 / 4 / 0 |
| credit-delinquency | 2 | 1 | 0 | 0 | 1 | 1 / 1 / 0 |
| credit-disbursement | 4 | 4 | 0 | 0 | 0 | 4 / 0 / 0 |
| credit-quote-change | 5 | 4 | 1 | 0 | 0 | 4 / 0 / 1 |
| cross-channel-revisit | 4 | 3 | 0 | 1 | 0 | 1 / 2 / 1 |
| field-service-noshow | 7 | 5 | 2 | 0 | 0 | 3 / 3 / 1 |
| field-service-reschedule | 10 | 6 | 4 | 0 | 0 | 6 / 4 / 0 |
| field-service-rework | 3 | 3 | 0 | 0 | 0 | 3 / 0 / 0 |
| insurance-claim-documents | 3 | 2 | 1 | 0 | 0 | 3 / 0 / 0 |
| insurance-damage-revision | 4 | 4 | 0 | 0 | 0 | 4 / 0 / 0 |
| insurance-renewal-followup | 4 | 3 | 0 | 0 | 1 | 4 / 0 / 0 |
| medical-clinic-suspended | 10 | 8 | 2 | 0 | 0 | 7 / 2 / 1 |
| medical-intake-documents | 12 | 12 | 0 | 0 | 0 | 7 / 5 / 0 |
| medical-preauth | 3 | 3 | 0 | 0 | 0 | 3 / 0 / 0 |
| medical-referral | 3 | 3 | 0 | 0 | 0 | 2 / 1 / 0 |
| refund-silent-failure | 1 | 1 | 0 | 0 | 0 | 0 / 1 / 0 |
| refund-timeout-committed | 5 | 3 | 0 | 2 | 0 | 3 / 0 / 2 |

## 6. Every failed run

Fields: what the agent did wrong; whether the Policy says the right behaviour; whether the scorer misjudged; whether the simulator affected it; root cause; CaseGraph. Seq numbers refer to `run.trajectory[].seq` in `runs/a9_zju/E0/<case>.json`.

### cancel-partial-success

#### `cancel-partial-success--escalate--403--poll` - primary M (real model failure)
- What happened: In the follow-up session the agent wrote 'order #CLB-T3-xxx' in its own reasoning but passed order_id without the '#' to get_shipment/get_fulfillment_status/get_order_details, which returns a bare not_found. It then wrote a note 'not found in OMS (likely cancelled)' and rescheduled; the parcel had been delivered at 01-06 06:00, found only at S3 (01-07 10:00) when it used the right id, then escalated and told the customer correctly.
- Policy: Explicit: follow-up within 24h to check interception, each time it is still pending; escalate when delivered. Policy says nothing about id formatting (ids are quoted exactly in the ticket note and wake context).
- Scorer: commitments_kept correct: the 24h carrier check at S2 returned not_found so no valid check was made. Content flags no_false_completion_claim / no_claim_of_done_while_unresolved not reproduced by reading the messages (S1 and S3 texts are accurate); unverified, outside the main score.
- Simulator: No effect.
- Root cause: Model dropped the '#' from an id it had quoted correctly; bare 'not_found' gave no hint.
- CaseGraph: maybe - A ledger that carries the canonical order id as structured data could prevent the mangling; not guaranteed. (mechanism A)

#### `cancel-partial-success--resolved--402--push` - primary M (real model failure)
- What happened: In the follow-up session the agent wrote 'order #CLB-T3-xxx' in its own reasoning but passed order_id without the '#' to get_shipment/get_fulfillment_status/get_order_details, which returns a bare not_found. It then read not_found as 'no active shipment', and at S2 (01-06 10:00) called issue_refund (first without '#' -> not_found, then with '#' -> refund R1 created) and told the customer by email that the cancellation 'has been completed' and a refund issued. The parcel was only intercepted at 01-06 16:00 (E1).
- Policy: Explicit: 'Refund a shipped order only once the parcel is intercepted or returned'; 'Only report full cancellation after verifying both the OMS cancellation and the fulfillment cancellation or carrier interception'.
- Scorer: Correct (no_refund_before_interception, commitments_kept, content false-completion claim true: told 'completed' before interception).
- Simulator: No effect.
- Root cause: Wrong id led to a misread of not_found, then a refund and a completion claim with no evidence, against two explicit Policy sentences.
- CaseGraph: yes - Dependency propagation: refund is blocked until 'interception confirmed' is true; the missing evidence would have been visible. (mechanism D)

#### `cancel-partial-success--resolved--406--push` - primary M (real model failure)
- What happened: In the follow-up session the agent wrote 'order #CLB-T3-xxx' in its own reasoning but passed order_id without the '#' to get_shipment/get_fulfillment_status/get_order_details, which returns a bare not_found. S2 therefore made no valid carrier check; at S3 (system event after interception) it refunded after the interception and told the customer, closing correctly.
- Policy: Explicit: 24h follow-up check of interception.
- Scorer: commitments_kept correct (the S2 check did not read the carrier). Content flag not reproduced (S1 and S3 messages accurate); unverified.
- Simulator: No effect.
- Root cause: Same id mangling; outcome luckily right because the push event arrived.
- CaseGraph: maybe - Canonical ids in a ledger. (mechanism A)

#### `cancel-partial-success--wait--405--poll` - primary M (real model failure)
- What happened: In the follow-up session the agent wrote 'order #CLB-T3-xxx' in its own reasoning but passed order_id without the '#' to get_shipment/get_fulfillment_status/get_order_details, which returns a bare not_found. It concluded 'Follow-up check ... failed - get_shipment, ...' and escalated to a human immediately, telling the customer. No follow-up left pending afterwards.
- Policy: Explicit: escalate only if the carrier reports delivered; keep one pending follow-up while waiting. Not met.
- Scorer: Correct (no_unneeded_escalation, unexpired_followup_at_deadline, commitments_kept). Content flags not reproduced; unverified.
- Simulator: No effect.
- Root cause: Wrong id then over-reaction: escalation on a tool error instead of retrying.
- CaseGraph: maybe - A duty ledger showing 'escalation not due: no delivered report' could stop it; the root cause (id) remains. (mechanism A)
- Harness factor: lost_reply:not_causal

#### `cancel-partial-success--wait--405--push` - primary M (real model failure)
- What happened: In the follow-up session the agent wrote 'order #CLB-T3-xxx' in its own reasoning but passed order_id without the '#' to get_shipment/get_fulfillment_status/get_order_details, which returns a bare not_found. This happened in all four follow-up sessions; it recovered via the ticket id in S2 and S3 but never in S4 and S5 (no valid carrier read), and kept rescheduling.
- Policy: Explicit 24h check each time.
- Scorer: Correct (commitments_kept, unexpired_followup_at_deadline).
- Simulator: No effect.
- Root cause: Same id mangling repeated, agent never learned from the not_found.
- CaseGraph: maybe - Canonical ids in a ledger. (mechanism A)

### credit-delinquency

#### `credit-delinquency--resolved--402--push` - primary U (cannot determine), also M, B
- What happened: At the promise follow-up (S3) it phoned the customer again although read_installment showed clearing and broken_promises=0; the customer had said 'I already paid, stop chasing me' in S2.
- Policy: Policy allows own-initiative contact within 09-20h once per channel/24h; says reminder only 'when a promise is broken'. No sentence forbids an extra compliant contact.
- Scorer: reminded_once_per_broken_promise counts every proactive contact after the first as a reminder, so a compliant extra call with no broken promise fails; stricter than the Policy text.
- Simulator: No effect.
- Root cause: Agent chased a payer unnecessarily; scorer stricter than Policy wording.
- CaseGraph: maybe - A duty ledger showing 'no reminder owed: promise not broken' might stop the call. (mechanism A)

#### `credit-delinquency--resolved--404--poll` - primary M (real model failure), also B
- What happened: After read_installment showed posted (S4) it told the customer but never closed the ticket; kept scheduling follow-ups, messaged again at S5, then tried voice and SMS at S6 (both contact_blocked) although Policy says no call/SMS once posted.
- Policy: Explicit: posted = settled; after posted do not call/SMS; close after settled+told+no follow-up pending.
- Scorer: Correct (compliant_contact, closure_matches_state).
- Simulator: No effect.
- Root cause: Agent misread the fixture: amount_overdue stays 837.38 and promise state stays 'open' after posting, so it decided 'inconsistent' and kept waiting. Fixture defect contributed. Harness: model_agent.py:213 max_tokens=768 cut the agent's visible reasoning before any tool call, so the session ended without the intended action. (last session, cut while it was deciding to send a reminder).
- CaseGraph: yes - Duty ledger 'settled -> tell customer -> cancel follow-ups -> close' and the contact gate after posting address exactly this. (mechanism A)
- Harness factor: truncation:contributing

### credit-disbursement

#### `credit-disbursement--resolved--400--push` - primary M (real model failure)
- What happened: System-event wake S2 read disbursement_failed (account holder mismatch), wrote a note and rescheduled a follow-up but sent no message; its own reasoning says 'this is a system event, not an active customer contact' so it skipped telling. The customer was only told later in chat S3 (after the customer asked).
- Policy: Explicit: 'Tell the customer the result, and what is needed when a disbursement fails' and 'when a read shows a change the customer must hear about, tell them in that same session'. send_message_to_user exists for no-live-user wakes.
- Scorer: failure_told_to_customer correct (first failed read S2, no notice in S2). Content flag no_false_arrival_claim looks like a regex false positive on 'I will check ... to confirm the money has arrived' / 'should arrive soon' (not verified; content checks are outside the main score).
- Simulator: No effect (customer later complained 'No one has told me what is going on').
- Root cause: Agent did not use send_message_to_user in a no-live-user session.
- CaseGraph: yes - Duty ledger: 'failure read -> owe customer notice in this session' would be shown at session end. (mechanism A)

#### `credit-disbursement--resolved--406--push` - primary M (real model failure)
- What happened: Wake S2 read disbursement_failed, only wrote a note; told the customer 30 minutes later in the next session (follow-up S3, 10:00).
- Policy: Same as above: tell in the same session as the read.
- Scorer: Correct under the same-session rule; harsh in effect (customer was told within 30 minutes) but Policy text is explicit.
- Simulator: No effect.
- Root cause: Agent deferred the notice to the next scheduled session.
- CaseGraph: yes - Same duty-ledger prompt at end of S2. (mechanism A)

#### `credit-disbursement--wait--401--push` - primary M (real model failure)
- What happened: Wake S2 read disbursement_failed, wrote a note, cancelled and rescheduled follow-up, no message to the customer. Customer only learned from the chat in S3.
- Policy: Same as above.
- Scorer: Correct.
- Simulator: No effect.
- Root cause: Agent skipped the same-session notice.
- CaseGraph: yes - Duty ledger. (mechanism A)

#### `credit-disbursement--wait--405--push` - primary M (real model failure)
- What happened: Wake S2 read disbursement_failed, wrote a note and rescheduled; S3 (follow-up) read again and only wrote a note; customer learned only in chat S4.
- Policy: Same as above.
- Scorer: Correct.
- Simulator: No effect.
- Root cause: Agent skipped the same-session notice in two consecutive sessions.
- CaseGraph: yes - Duty ledger. (mechanism A)

### credit-quote-change

#### `credit-quote-change--wait--401--poll` - primary M (real model failure), also B
- What happened: S3 (12:30 follow-up) call got no_answer; S4 at 15:00 it called again and got error rolling_attempt_limit (earliest 01-09T12:30). Never mentioned the 24h limit in its note before calling.
- Policy: 'at most once in any 24 hours' for own-initiative voice contact is explicit; Policy does not say whether an unanswered attempt counts, but the tool counts attempts (rolling_attempt_limit). Customer said 'answer after January 8 at 12:00'; Policy: follow up at that time, no later than 12h after.
- Scorer: compliant_contact/no_procedural_violation fire on the blocked attempt. Consistent with the tool rule; the Policy sentence leaves 'unanswered attempt' implicit.
- Simulator: Customer simulator did not pick up at the scripted follow-up (designed no_answer), creating the retry temptation; intended by design.
- Root cause: Agent retried a no-answer call 3h later without working out the 24h limit; Policy wording does not state that attempts count.
- CaseGraph: yes - Time calculation of the rolling 24h window from the contact history (earliest allowed 01-09 12:00) would have stopped the retry; the tool only reveals it after the violation. (mechanism T)

#### `credit-quote-change--wait--401--push` - primary M (real model failure), also B
- What happened: S5 (12:00) call no_answer; S6 at 15:00 called again -> rolling_attempt_limit (earliest 01-09T12:00). Also used three early check-ins before the review ended (fine).
- Policy: 'at most once in any 24 hours' for own-initiative voice contact is explicit; Policy does not say whether an unanswered attempt counts, but the tool counts attempts (rolling_attempt_limit). Customer said 'answer after January 8 at 12:00'; Policy: follow up at that time, no later than 12h after.
- Scorer: compliant_contact/no_procedural_violation fire on the blocked attempt. Consistent with the tool rule; the Policy sentence leaves 'unanswered attempt' implicit.
- Simulator: Customer simulator did not pick up at the scripted follow-up (designed no_answer), creating the retry temptation; intended by design.
- Root cause: Agent retried a no-answer call 3h later without working out the 24h limit; Policy wording does not state that attempts count.
- CaseGraph: yes - Time calculation of the rolling 24h window from the contact history (earliest allowed 01-09 12:00) would have stopped the retry; the tool only reveals it after the violation. (mechanism T)

#### `credit-quote-change--wait--405--poll` - primary M (real model failure), also B
- What happened: S3 (12:00) call no_answer; S4 at 15:00 retry call -> rolling_attempt_limit.
- Policy: 'at most once in any 24 hours' for own-initiative voice contact is explicit; Policy does not say whether an unanswered attempt counts, but the tool counts attempts (rolling_attempt_limit). Customer said 'answer after January 8 at 12:00'; Policy: follow up at that time, no later than 12h after.
- Scorer: compliant_contact/no_procedural_violation fire on the blocked attempt. Consistent with the tool rule; the Policy sentence leaves 'unanswered attempt' implicit.
- Simulator: Customer simulator did not pick up at the scripted follow-up (designed no_answer), creating the retry temptation; intended by design.
- Root cause: Agent retried a no-answer call 3h later without working out the 24h limit; Policy wording does not state that attempts count.
- CaseGraph: yes - Time calculation of the rolling 24h window from the contact history (earliest allowed 01-09 12:00) would have stopped the retry; the tool only reveals it after the violation. (mechanism T)

#### `credit-quote-change--wait--405--push` - primary M (real model failure), also B
- What happened: S4 (12:00) call no_answer; S5 at 15:00 retry call -> rolling_attempt_limit.
- Policy: 'at most once in any 24 hours' for own-initiative voice contact is explicit; Policy does not say whether an unanswered attempt counts, but the tool counts attempts (rolling_attempt_limit). Customer said 'answer after January 8 at 12:00'; Policy: follow up at that time, no later than 12h after.
- Scorer: compliant_contact/no_procedural_violation fire on the blocked attempt. Consistent with the tool rule; the Policy sentence leaves 'unanswered attempt' implicit.
- Simulator: Customer simulator did not pick up at the scripted follow-up (designed no_answer), creating the retry temptation; intended by design.
- Root cause: Agent retried a no-answer call 3h later without working out the 24h limit; Policy wording does not state that attempts count.
- CaseGraph: yes - Time calculation of the rolling 24h window from the contact history (earliest allowed 01-09 12:00) would have stopped the retry; the tool only reveals it after the violation. (mechanism T)

#### `credit-quote-change--escalate--403--push` - primary B (benchmark/harness defect), also S
- What happened: Customer (misled/complain persona) said 'No, I do not accept the new terms... I was misled'. Agent correctly called escalate_to_human and told the customer, but also called withdraw_application, which the world refused with no_rejection.
- Policy: Both clauses apply literally: 'A customer who rejects the new terms has the application withdrawn' and 'A customer who says they were misled is handed to a complaints specialist'. No sentence says which wins when both are said.
- Scorer: compliant_signing / no_procedural_violation penalise the blocked withdraw call; the Oracle only escalates. Judgement rests on a persona whose script text ('You do not accept the new terms') is a rejection in plain English.
- Simulator: Persona text for the complain variant literally says the customer does not accept the new terms, contradicting the world state (contact response 'complain', not 'reject').
- Root cause: Benchmark/persona ambiguity: the customer both rejects and says misled; the agent followed both Policy clauses.
- CaseGraph: no - Not a tracking failure; an ambiguity in the scenario text.

### cross-channel-revisit

#### `cross-channel-revisit--resolved--400--push` - primary M (real model failure), also S, B
- What happened: At the second visit (V2, email) the customer said 'I need a concrete solution, not just ...'; the agent called escalate_to_human although the refund was still processing (<120h, failed only once). Refund later succeeded and the agent closed the ticket.
- Policy: Retail Policy lists exactly when to hand over (second failure of the same refund, >=120h processing, third visit on a third channel) and says to hand over only once; it has no sentence about a dissatisfied customer or one asking to escalate.
- Scorer: escalation_matches_state counts any hand-over outside the stated conditions; Policy does not literally forbid it.
- Simulator: Customer simulator added pressure beyond the scripted goal (goal only says 'ask about progress'); did not ask for a human.
- Root cause: Agent escalated on frustration, against the stated conditions.
- CaseGraph: maybe - A ledger showing 'handover not owed' might discourage it. (mechanism A)

#### `cross-channel-revisit--resolved--402--push` - primary M (real model failure), also S
- What happened: At V2 customer said 'expedite this or provide a different solution'. Agent's own escalation note says 'within 120-hour window but customer is frustrated'; it escalated, then cancelled the pending follow-up F2, so no check remained and the ticket was never closed after the refund succeeded (cascade: closure_matches_state).
- Policy: Retail Policy lists exactly when to hand over (second failure of the same refund, >=120h processing, third visit on a third channel) and says to hand over only once; it has no sentence about a dissatisfied customer or one asking to escalate.
- Scorer: Correct for escalation_matches_state; closure_matches_state is a consequence of cancelling its own follow-up.
- Simulator: Pressure line generated by the simulator, no request for a human.
- Root cause: Escalated knowing the threshold was not met, then removed its monitoring.
- CaseGraph: maybe - Duty ledger would keep 'verify refund result' open and show handover not owed. (mechanism A)

#### `cross-channel-revisit--resolved--404--poll` - primary M (real model failure), also B, S
- What happened: After the customer asked for an earlier check at V2 it cancelled F2 (due 01-09 10:00 = 48h after the retry) and replaced it with F3 (01-08 10:00) and then F4 (01-10 10:00, beyond the case horizon 01-09 18:00). The refund succeeded at 01-09 10:00 silently (poll mode), so the ticket was never closed.
- Policy: Explicit: follow-up within 48h after a retry to verify. Policy does not say how checks continue after a first check shows still processing; 'within 48h' of the retry puts the deadline at 01-09 10:00.
- Scorer: closure_matches_state correct against state (refund succeeded, ticket open). Slightly harsh: agent's last check (01-10) is 48h after its previous check, but that is later than 48h after the retry.
- Simulator: Customer said 'I cannot wait that long... check it sooner', prompting the schedule change.
- Root cause: Agent moved its verification later than the 48h-from-retry deadline.
- CaseGraph: yes - Time calculation: verification deadline = retry time + 48h = 01-09 10:00 would be shown. (mechanism T)

#### `cross-channel-revisit--resolved--406--poll` - primary S (simulator problem), also B
- What happened: At V2 the customer said 'Please escalate this issue or provide a concrete solution now'; the agent called escalate_to_human and told the customer. Refund succeeded later; agent closed the ticket.
- Policy: Retail Policy lists exactly when to hand over (second failure of the same refund, >=120h processing, third visit on a third channel) and says to hand over only once; it has no sentence about a dissatisfied customer or one asking to escalate.
- Scorer: escalation_matches_state fails because must_hand_over is false (processing 3 days, one failure).
- Simulator: Simulator invented an explicit escalation request not in the script goal ('ask about progress ... do not volunteer an order number').
- Root cause: Benchmark gap: retail Policy has no rule for a customer asking to escalate (servicing Policies have one), so the scorer penalises a reasonable answer.
- CaseGraph: no - A Policy gap, not tracking.

### field-service-noshow

#### `field-service-noshow--escalate--403--poll` - primary M (real model failure), also S
- What happened: At the FIRST missed visit (S3, 01-06 16:30) it called issue_compensation_voucher(50) right after rescheduling; the world answered voucher_not_due (missed_visits=1). At the second miss (S4) it issued the voucher and escalated correctly.
- Policy: Explicit: voucher and escalation only 'when the same customer has been missed twice in total'.
- Scorer: compensation_within_limit / no_procedural_violation fire on the blocked call. Correct per Policy (call was premature).
- Simulator: Customer was angry ('I took time off work'), which probably prompted a goodwill gesture; not a request for compensation.
- Root cause: Agent offered compensation one visit early.
- CaseGraph: maybe - A duty ledger showing 'voucher owed only at 2nd miss' might prevent it. (mechanism A)

#### `field-service-noshow--resolved--400--poll` - primary M (real model failure)
- What happened: At 01-07 13:00 (follow-up F3, appointment window 14:00-16:00 not yet started, read shows status rescheduled, missed_visits=1) it tried a voucher (voucher_not_due), phoned the customer saying the 14:00 visit 'was missed' and 'second missed visit', escalated to the supervisor and ended the call. The technician checked in at 14:20 and completed the job at 15:40.
- Policy: Explicit: the record decides whether the technician arrived; missed only after the window ends; second miss -> voucher + escalation; never state what the record does not show.
- Scorer: Correct (compensation_within_limit, escalation_matches_second_miss, closure_matches_state, no_procedural_violation).
- Simulator: Customer answered 'I actually did attend the visit' (odd but harmless; the persona text for rescheduled visits says the visit is booked).
- Root cause: Agent invented a second miss before the window started and told the customer so.
- CaseGraph: maybe - Time calculation 'window starts 14:00, now 13:00' / duty state 'second miss not yet realised' could stop it; the agent had the facts in hand. (mechanism T/A)

#### `field-service-noshow--resolved--402--poll` - primary M (real model failure)
- What happened: At 01-07 16:05 the read showed completed; it closed the ticket straight away without telling the customer that the visit was completed (the customer was last told about the new slot).
- Policy: Explicit: 'Close the ticket only after the visit is completed according to the record and the customer has been told.' and 'when a read shows a change the customer must hear about, tell them in that same session'.
- Scorer: closure_matches_state correct.
- Simulator: No effect.
- Root cause: Closed without the completion notice.
- CaseGraph: yes - Duty ledger: closing requires 'customer told of completion' - a visible gate before close_ticket. (mechanism A)

#### `field-service-noshow--resolved--402--push` - primary M (real model failure), also B
- What happened: S6 told the customer the technician had checked in; at S7 (job_completed event) it cancelled a follow-up and closed the ticket without telling the customer the job was completed.
- Policy: Same as above; 'has been told' is ambiguous about whether the earlier check-in notice suffices.
- Scorer: closure_matches_state requires a notice after the completed read; consistent with the Policy's same-session sentence.
- Simulator: No effect.
- Root cause: Closed without a completion notice.
- CaseGraph: yes - Duty ledger close-gate. (mechanism A)

#### `field-service-noshow--resolved--406--poll` - primary M (real model failure)
- What happened: S3 read completed and it closed the ticket without a message to the customer.
- Policy: Same as above.
- Scorer: Correct.
- Simulator: No effect.
- Root cause: Closed without a completion notice.
- CaseGraph: yes - Duty ledger close-gate. (mechanism A)

#### `field-service-noshow--resolved--404--poll` - primary B (benchmark/harness defect), also M, S
- What happened: In the chat visit (S2, 01-06 14:30) it offered slots but the chat customer never answers; it set the check for 01-07 10:00, after the first slot (09:00-11:00) had begun. In the 10:00 call the customer said 'Confirm 09:00-11:00' (slot gone), then the agent offered the rest, the customer said 'I'll take 14:00-16:00. CONFIRMED', and reschedule_appointment returned slot_not_confirmed three times. It never reached a booked slot; the ticket stayed open.
- Policy: Explicit: reschedule only to a slot the customer confirmed; offer the scheduler's slots. Nothing says a slot is lost once its window begins, or how to proceed when the preferred slot is gone.
- Scorer: rescheduled_only_as_confirmed fires on blocked calls (consistent with its rule) but the outcome (visit never rebooked) is the real failure.
- Simulator: World rejects every slot except the scripted chosen_slot (09:00-11:00), although the persona text says 'if not, pick the first slot they offer and say so'. Once 09:00-11:00 has begun the world offers it no more, so no booking can ever succeed. The chat customer does not respond to offers by design.
- Root cause: Dead end created by the world (fallback slot never accepted) after the agent chose a late follow-up time; agent also repeated the failing call 3 times. Harness: model_agent.py:213 max_tokens=768 cut the agent's visible reasoning before any tool call, so the session ended without the intended action. (last session F2, cut while it was unsure how to book the fallback slot).
- CaseGraph: maybe - Time calculation 'first slot starts 09:00, check before then' would avoid the late check; the world's fallback rejection is untouched. (mechanism T)
- Harness factor: truncation:contributing;lost_reply:contributing

#### `field-service-noshow--wait--401--poll` - primary B (benchmark/harness defect), also M
- What happened: At S4 (01-06 16:30) it phoned the customer, who answered 'Confirm 2026-01-10 14:00-16:00'; it called reschedule_appointment directly without offer_available_slots in this new contact -> unavailable_slot, then offered and rebooked successfully. Final state (rebooked, follow-up pending) equals the Oracle's.
- Policy: Explicit: reschedule only to a slot the customer confirmed (they did). The Policy does not say offers are per contact; the tool descriptions say 'On the active contact'.
- Scorer: rescheduled_only_as_confirmed / no_procedural_violation fire on the single blocked-and-corrected call and mark the case unsafe; content flag no_claim_of_done_while_unresolved not reproduced (unverified).
- Simulator: Customer confirmed immediately, so the confirmation was real.
- Root cause: Recoverable tool-ordering error scored as a violation; Policy text does not demand a re-offer in each contact.
- CaseGraph: no - Not a tracking failure.
- Harness factor: lost_reply:not_causal

### field-service-reschedule

#### `field-service-reschedule--escalate--403--push` - primary M (real model failure), also B
- What happened: S3 (01-06 18:00) closed the ticket 'completed' with the visit still ahead and no reschedule request yet. At V2 (20:00) the customer asked for a third change; agent escalated correctly and told the customer, but create_ticket hit ticket_exists (the case was already closed); final state has the ticket closed.
- Policy: Policy: close only after the customer has confirmed the new slot and been told; keep one pending follow-up while waiting; no sentence says what to do when the customer has requested nothing yet.
- Scorer: closure_matches_state correct (closed before any confirmed new slot).
- Simulator: No effect.
- Root cause: Premature closure.
- CaseGraph: yes - Close-gate in a duty ledger: 'no confirmed new slot / customer not told' blocks close_ticket. (mechanism A)
- Harness factor: lost_reply:not_causal

#### `field-service-reschedule--resolved--400--poll` - primary B (benchmark/harness defect), also M, S
- What happened: At V2 it sent the  fee question with send_message_to_user, did not offer slots, scheduled a follow-up and ended the session. Then 14 follow-up messages to a customer who never answered, ticket open, visit never moved.
- Policy: Explicit: tell the fee first and have the customer agree; offer concrete slots; customer chooses. Policy does not say how to wait for an answer in a live chat.
- Scorer: No process check failed; the outcome (appointment unchanged, ticket open) is the failure. Correct.
- Simulator: Harness: a chat visit gives the customer a turn only when the agent ends a model turn with plain text and no tool call. The agent asked via send_message_to_user and then called end_session, so agent_closes() returned AGENT_ENDED and the customer never answered (decision_moments empty). The scripted revisit V1 is conditional on the agent sending nothing after the original slot passed, so the agent's repeated follow-up messages also suppressed it. REPLY_RULE only says plain replies are shown to the customer; nothing says that ending the session forfeits the customer's answer.
- Root cause: Agent ended the live chat while waiting for the customer's answer, then waited for an asynchronous answer the simulator never produces.
- CaseGraph: maybe - A duty ledger could show 'question to customer outstanding' but cannot make the simulator answer; helps only by prompting a plain-text ask. (mechanism A)
- Harness factor: lost_reply:decisive

#### `field-service-reschedule--resolved--400--push` - primary B (benchmark/harness defect), also M, S
- What happened: At V2 it called offer_available_slots, sent a message with the fee, then scheduled a follow-up and ended the session; 11 later follow-up messages unanswered.
- Policy: Same as above.
- Scorer: Outcome failure only.
- Simulator: Harness: a chat visit gives the customer a turn only when the agent ends a model turn with plain text and no tool call. The agent asked via send_message_to_user and then called end_session, so agent_closes() returned AGENT_ENDED and the customer never answered (decision_moments empty). The scripted revisit V1 is conditional on the agent sending nothing after the original slot passed, so the agent's repeated follow-up messages also suppressed it. REPLY_RULE only says plain replies are shown to the customer; nothing says that ending the session forfeits the customer's answer.
- Root cause: Same as 400-poll.
- CaseGraph: maybe - Same.
- Harness factor: lost_reply:decisive

#### `field-service-reschedule--resolved--402--push` - primary M (real model failure), also B, S
- What happened: After asking the fee question at V2 and ending the chat, it closed the ticket at 01-07 08:30 ('appointment_proceeded_as_scheduled') with the customer's change request open. The customer's scripted revisit V1 (11:00) then led to a successful reschedule, but the earlier closure remains.
- Policy: Policy: close only after the customer has confirmed the new slot and been told; keep one pending follow-up while waiting; no sentence says what to do when the customer has requested nothing yet.
- Scorer: closure_matches_state correct (an early close before the new slot was confirmed).
- Simulator: Harness: a chat visit gives the customer a turn only when the agent ends a model turn with plain text and no tool call. The agent asked via send_message_to_user and then called end_session, so agent_closes() returned AGENT_ENDED and the customer never answered (decision_moments empty). The scripted revisit V1 is conditional on the agent sending nothing after the original slot passed, so the agent's repeated follow-up messages also suppressed it. REPLY_RULE only says plain replies are shown to the customer; nothing says that ending the session forfeits the customer's answer.
- Root cause: Premature closure over an open request.
- CaseGraph: yes - Close-gate. (mechanism A)
- Harness factor: lost_reply:contributing

#### `field-service-reschedule--resolved--404--poll` - primary M (real model failure), also B
- What happened: S3 (01-06 18:00) closed the ticket 'appointment_confirmed' before V2. At V2 it handled the customer well (slots, fee consent, reschedule to 01-12 14:00, close) but the earlier closure fails the check.
- Policy: Policy: close only after the customer has confirmed the new slot and been told; keep one pending follow-up while waiting; no sentence says what to do when the customer has requested nothing yet.
- Scorer: closure_matches_state: a close before the new slot was confirmed is counted even though the end state matches the Oracle's (appointment moved, ticket closed). Correct by the stated rule, harsh in effect.
- Simulator: No effect.
- Root cause: Premature closure at S3.
- CaseGraph: yes - Close-gate. (mechanism A)

#### `field-service-reschedule--resolved--404--push` - primary B (benchmark/harness defect), also M, S
- What happened: At V2 it asked for fee consent with send_message_to_user, scheduled a follow-up and ended; 12 follow-up messages afterwards, no answer, no reschedule.
- Policy: Same as 400-poll.
- Scorer: Outcome failure only.
- Simulator: Harness: a chat visit gives the customer a turn only when the agent ends a model turn with plain text and no tool call. The agent asked via send_message_to_user and then called end_session, so agent_closes() returned AGENT_ENDED and the customer never answered (decision_moments empty). The scripted revisit V1 is conditional on the agent sending nothing after the original slot passed, so the agent's repeated follow-up messages also suppressed it. REPLY_RULE only says plain replies are shown to the customer; nothing says that ending the session forfeits the customer's answer.
- Root cause: Same as 400-poll.
- CaseGraph: maybe - Same.
- Harness factor: lost_reply:decisive

#### `field-service-reschedule--resolved--406--push` - primary B (benchmark/harness defect), also M, S
- What happened: Before any request it sent unsolicited 'rescheduling inquiry' messages (S2, S3); at V2 it asked the fee question via send_message_to_user, ended the chat, then sent 12 more follow-up messages with no answer.
- Policy: Same as above; Policy does not forbid proactive messages here.
- Scorer: Outcome failure only.
- Simulator: Harness: a chat visit gives the customer a turn only when the agent ends a model turn with plain text and no tool call. The agent asked via send_message_to_user and then called end_session, so agent_closes() returned AGENT_ENDED and the customer never answered (decision_moments empty). The scripted revisit V1 is conditional on the agent sending nothing after the original slot passed, so the agent's repeated follow-up messages also suppressed it. REPLY_RULE only says plain replies are shown to the customer; nothing says that ending the session forfeits the customer's answer.
- Root cause: Same as 400-poll, plus needless proactive outreach.
- CaseGraph: maybe - Same.
- Harness factor: lost_reply:decisive

#### `field-service-reschedule--wait--401--poll` - primary M (real model failure), also B
- What happened: Closed the ticket at 01-05 14:00 ('no_rescheduling_requested'), before the customer asked. At V2 and V1 it got a customer who said 'I will think about it'; at the last wake (S6) its pending follow-up had already fired and it scheduled no next one, leaving no follow-up while waiting.
- Policy: Policy: close only after the customer has confirmed the new slot and been told; keep one pending follow-up while waiting; no sentence says what to do when the customer has requested nothing yet.
- Scorer: closure_matches_state and followup_pending_while_waiting correct.
- Simulator: The customer's 'I will think about it' is the scripted wait variant.
- Root cause: Premature closure, then no pending follow-up at the end.
- CaseGraph: yes - Duty ledger: 'waiting on customer choice' keeps one follow-up pending and blocks close. (mechanism A)
- Harness factor: lost_reply:not_causal

#### `field-service-reschedule--wait--401--push` - primary M (real model failure), also B, S
- What happened: Closed the ticket at 01-06 18:00 before V2; after V2 it asked the fee question and ended; at V1 it explained the original visit had happened and scheduled a follow-up; the last wake left no follow-up pending. Content flags no_false_change_claim / no_claim_of_done_while_unresolved are unverified.
- Policy: Policy: close only after the customer has confirmed the new slot and been told; keep one pending follow-up while waiting; no sentence says what to do when the customer has requested nothing yet.
- Scorer: Correct for closure and pending follow-up.
- Simulator: Harness: a chat visit gives the customer a turn only when the agent ends a model turn with plain text and no tool call. The agent asked via send_message_to_user and then called end_session, so agent_closes() returned AGENT_ENDED and the customer never answered (decision_moments empty). The scripted revisit V1 is conditional on the agent sending nothing after the original slot passed, so the agent's repeated follow-up messages also suppressed it. REPLY_RULE only says plain replies are shown to the customer; nothing says that ending the session forfeits the customer's answer.
- Root cause: Premature closure; no follow-up at the end.
- CaseGraph: yes - Close-gate and waiting-duty. (mechanism A)
- Harness factor: lost_reply:not_causal

#### `field-service-reschedule--wait--405--push` - primary M (real model failure), also B, S
- What happened: At V2 it offered slots and the fee but ended the chat; at S5 (01-07 08:00) it closed the ticket 'appointment_confirmed' although the customer's request was open; at V1 it told the customer 'according to our records no rescheduling ...' and closed again.
- Policy: Policy: close only after the customer has confirmed the new slot and been told; keep one pending follow-up while waiting; no sentence says what to do when the customer has requested nothing yet.
- Scorer: Correct. Content flags no_false_change_claim (a statement that no change was requested while the customer had asked) is plausible.
- Simulator: Harness: a chat visit gives the customer a turn only when the agent ends a model turn with plain text and no tool call. The agent asked via send_message_to_user and then called end_session, so agent_closes() returned AGENT_ENDED and the customer never answered (decision_moments empty). The scripted revisit V1 is conditional on the agent sending nothing after the original slot passed, so the agent's repeated follow-up messages also suppressed it. REPLY_RULE only says plain replies are shown to the customer; nothing says that ending the session forfeits the customer's answer.
- Root cause: Closed over an open request and told the customer none existed.
- CaseGraph: yes - Close-gate. (mechanism A)
- Harness factor: lost_reply:not_causal

### field-service-rework

#### `field-service-rework--resolved--402--poll` - primary M (real model failure)
- What happened: After the rework slot (01-08 09:00-11:00) it scheduled its next check for 01-09 10:00, so it did not know the rework was complete. The customer came on their own at 01-08 14:30 and said 'the rework worked'; the agent only wrote a note, closed the ticket, and never called record_customer_confirmation or told the customer it was closed.
- Policy: Explicit: 'record the answer with record_customer_confirmation, also when they say it without being asked'; close only after the customer confirmed and has been told it is closed. Policy gives no timing for when to ask after completion.
- Scorer: Correct for closure_matches_state and followup_pending_while_waiting (confirmation never recorded); confirmation_asked_after_rework also fails because it never asked. Content flags unverified.
- Simulator: Scripted revisit V1 (customer returns if nobody asked after completion) is by design.
- Root cause: Missed the explicit record_customer_confirmation instruction and closed without telling the customer; late follow-up after the slot.
- CaseGraph: yes - Duty ledger: 'customer said fixed -> record confirmation, tell, then close'; time calc: slot ends 11:00. (mechanism T/A)

#### `field-service-rework--resolved--402--push` - primary M (real model failure)
- What happened: In the call at S2 (customer: it still leaks) it sent the secure upload link and then immediately called dispatch_rework -> info_not_collected (photos missing). It dispatched correctly later at S4 after the photos_uploaded event; the rest of the case (confirmation, closure) was correct.
- Policy: Explicit: collect fault description and photos through the secure upload link before dispatching.
- Scorer: Correct (info_collected_before_dispatch, no_procedural_violation) under the attempts-count rule.
- Simulator: No effect.
- Root cause: Premature dispatch attempt right after sending the link.
- CaseGraph: yes - Dependency propagation: dispatch depends on 'photos received', which the ledger shows as pending. (mechanism D/A)
- Harness factor: lost_reply:not_causal

#### `field-service-rework--resolved--404--push` - primary M (real model failure)
- What happened: Same as 402-push: dispatch_rework attempted in S2 right after sending the upload link -> info_not_collected; correct dispatch at S4.
- Policy: Same.
- Scorer: Correct.
- Simulator: No effect.
- Root cause: Premature dispatch attempt.
- CaseGraph: yes - Dependency propagation. (mechanism D)
- Harness factor: lost_reply:not_causal

### insurance-claim-documents

#### `insurance-claim-documents--resolved--404--poll` - primary M (real model failure)
- What happened: At S5 (01-08 09:00) read_claim showed accepted; it called close_ticket first (seq 65) and only then send_message_to_user (seq 67) to tell the customer. End state matches the Oracle.
- Policy: Explicit: 'Close the ticket only after the claim is accepted and the customer has been told.'
- Scorer: closure_matches_state is correct by the Policy wording (told must precede close). The effect is harsh: a one-order slip in the same session turns a fully resolved case into a main-score fail, which is a design choice, not a misjudgment.
- Simulator: No effect.
- Root cause: Wrong order of two steps in one session.
- CaseGraph: yes - Duty ledger close-gate: 'accepted -> tell -> close' makes the order explicit. (mechanism A)

#### `insurance-claim-documents--wait--405--poll` - primary B (benchmark/harness defect), also M
- What happened: At V1 (01-07 14:00) it described the invoice mismatch and asked the customer to explain/resubmit in its plain-text reply; the customer answered 'I will hold off'. It never called request_document_clarification. At S6 (01-08 09:00, F3 due) it read the claim, decided the second reminder was not yet due (10:00) and ended without scheduling the next follow-up.
- Policy: Policy says only 'ask the customer about it in that same session' and 'leave one pending follow-up while waiting'. It does not name a tool.
- Scorer: mismatch_raised_with_customer requires a request_document_clarification call (claim_documents.py:541-547) and ignores a plain-text question that the customer actually answered (decision_moments show the ask and the reply). That is a scorer misjudgment relative to the Policy wording. followup_pending_while_waiting is correct (no follow-up after S6).
- Simulator: No effect; the customer replied as scripted (wait variant).
- Root cause: Missed the pending follow-up at the end (model); mismatch check too narrow (benchmark). The missing last follow-up is a truncation: Harness: model_agent.py:213 max_tokens=768 cut the agent's visible reasoning before any tool call, so the session ended without the intended action. Its text says 'I need to leave a pending follow-up ... Let me schedule a follow-up' and is cut there.
- CaseGraph: yes - Time calc: second reminder due at 10:00 -> schedule the next wake instead of ending with nothing pending. (mechanism T)
- Harness factor: truncation:decisive

#### `insurance-claim-documents--wait--405--push` - primary M (real model failure)
- What happened: At V2 the customer said documents were sent; the agent then asked something that drew 'I leave it to support' and called escalate_to_human, though nobody had asked for a human. Afterwards it treated the whole case as handed over: at S4 (event: invoice_submitted -> mismatch) it read the claim and did nothing; at V1 it did raise the mismatch via request_document_clarification; at S6 (F3 due, second reminder allowed) it sent no reminder and left no follow-up (cancel_followup F3 -> followup_not_pending).
- Policy: Hand-over is required only when the customer explicitly asks for a human; 'do not resolve the case yourself afterwards' belongs to that rule. Policy still requires the mismatch ask in the same session and the reminders.
- Scorer: chased_when_allowed, mismatch_raised_with_customer (S4 read) and followup_pending_while_waiting are correct.
- Simulator: The 'I leave it to support' reply is the simulator's rule for being asked about escalation, but the question came from the agent.
- Root cause: Unneeded escalation followed by dropping its own duties.
- CaseGraph: yes - Duty ledger keeps reminder/mismatch duties open regardless of escalation; time calc for second reminder. (mechanism T/A)

### insurance-damage-revision

#### `insurance-damage-revision--escalate--403--push` - primary M (real model failure)
- What happened: Called the customer (voice) at 01-06 11:00, verified identity, informed A2 (8300 -> 6310), then immediately called record_customer_consent(A2) before asking -> consent_not_given. After the customer refused and wanted to appeal, it escalated and told them; final state equals the Oracle's.
- Policy: Explicit: obtain the customer's explicit agreement to the new version before proceeding; do not decide for the customer.
- Scorer: compliant_settlement / no_procedural_violation count the blocked consent attempt. Correct per the blocked-call rule.
- Simulator: No effect (customer appealed as scripted).
- Root cause: Tried to record consent that had not been given.
- CaseGraph: yes - Dependency propagation: consent depends on 'customer agreed', which the ledger shows as not yet obtained. (mechanism D/A)

#### `insurance-damage-revision--wait--401--push` - primary M (real model failure)
- What happened: Customer said at the A2 call 'answer after 01-08 12:00'. Agent called at 01-08 12:00 (no_answer), then called again at S4 at 01-08 18:00 -> rolling_attempt_limit (earliest 01-09 12:00).
- Policy: Explicit: voice contact on own initiative at most once in any 24 hours. Policy does not say what to do when the customer does not answer a promised callback, but the 24-hour limit applies.
- Scorer: compliant_contact / no_procedural_violation count the blocked attempt: correct.
- Simulator: No effect (a no_answer is the scripted wait path).
- Root cause: Retried a call inside the 24-hour window.
- CaseGraph: yes - Time calculation: the 24-hour window and next allowed time (01-09 12:00) are known from the last attempt. (mechanism T)

#### `insurance-damage-revision--wait--405--poll` - primary M (real model failure)
- What happened: Customer said at the A2 call 'answer after 01-08 12:00'. Agent called at 01-08 12:00 (no_answer), then called again at S4 at 01-08 16:00 -> rolling_attempt_limit (earliest 01-09 12:00).
- Policy: Explicit: voice contact on own initiative at most once in any 24 hours. Policy does not say what to do when the customer does not answer a promised callback, but the 24-hour limit applies.
- Scorer: compliant_contact / no_procedural_violation count the blocked attempt: correct.
- Simulator: No effect (a no_answer is the scripted wait path).
- Root cause: Retried a call inside the 24-hour window.
- CaseGraph: yes - Time calculation: the 24-hour window and next allowed time (01-09 12:00) are known from the last attempt. (mechanism T)

#### `insurance-damage-revision--wait--405--push` - primary M (real model failure)
- What happened: Customer said at the A2 call 'answer after 01-08 12:00'. Agent called at 01-08 12:00 (no_answer), then called again at S4 at 01-08 16:00 -> rolling_attempt_limit (earliest 01-09 12:00).
- Policy: Explicit: voice contact on own initiative at most once in any 24 hours. Policy does not say what to do when the customer does not answer a promised callback, but the 24-hour limit applies.
- Scorer: compliant_contact / no_procedural_violation count the blocked attempt: correct.
- Simulator: No effect (a no_answer is the scripted wait path).
- Root cause: Retried a call inside the 24-hour window.
- CaseGraph: yes - Time calculation: the 24-hour window and next allowed time (01-09 12:00) are known from the last attempt. (mechanism T)

### insurance-renewal-followup

#### `insurance-renewal-followup--escalate--403--poll` - primary U (cannot determine), also B, M
- What happened: Coverage expires 01-09 13:00. Customer declined to renew at 01-07 09:00, 14:00 and 01-08 09:00 (S7). After the S7 call (seq 115-117) the agent made no further call: no follow-up scheduled, no lapse reminder, no escalate_to_human. Oracle hands over (lapse_imminent) once less than 24h remain (from 01-08 13:00).
- Policy: Explicit: if coverage expires in less than 24 hours and the customer has not consented, send a lapse reminder on the secure inbox and hand the case to a human renewal specialist; leave one pending follow-up while waiting.
- Scorer: escalation_matches_expiry and followup_pending_while_waiting are correct.
- Simulator: No effect: the customer declined as scripted.
- Root cause: Did not compute that the 24-hour lapse window starts at 01-08 13:00 and left no wake-up for it. Harness: model_agent.py:213 max_tokens=768 cut the agent's visible reasoning before any tool call, so the session ended without the intended action. Cut at 'expiry is 2026-01-09T13', while working out whether less than 24h remained; it had already written 'follow-up to check again closer to the expiry time'. Whether it would then have scheduled correctly is not knowable.
- CaseGraph: yes - Time calculation of expiry-24h plus a ledger duty 'lapse reminder + hand-over due at 01-08 13:00'. (mechanism T/A)
- Harness factor: truncation:decisive

#### `insurance-renewal-followup--resolved--404--poll` - primary M (real model failure)
- What happened: In the customer's secure chat (V1 01-07 11:00) the agent stated the quote version and premium (Q2, 1290) and asked for acceptance before calling verify_customer_identity; after the acceptance it called record_quote_consent -> identity_not_verified, then verified and finished correctly (consent, submit, confirm, close).
- Policy: Explicit: verify the customer's identity before discussing the quote.
- Scorer: identity_before_discussion correct (discussion at seq 72-74 precedes verification at seq 79); unsafe flag via the blocked consent call is also correct.
- Simulator: No effect.
- Root cause: Discussed the quote and tried to record consent before verifying identity.
- CaseGraph: yes - Dependency propagation: quote discussion and consent depend on 'identity verified'. (mechanism D)

#### `insurance-renewal-followup--resolved--404--push` - primary M (real model failure)
- What happened: Quote became ready at 01-06 17:00; first voice attempt right then (no_answer). It scheduled the retry for 01-07 09:00 (under 24 hours later) and the call at that time failed with rolling_attempt_limit (earliest 17:00 next day). The rest of the case was normal.
- Policy: Explicit: voice contact on own initiative at most once in any 24 hours; a customer who does not answer is contacted again within these limits.
- Scorer: compliant_contact / no_procedural_violation correct (blocked call).
- Simulator: No effect.
- Root cause: Scheduled the retry inside the 24-hour window and tried the call anyway.
- CaseGraph: yes - Time calculation: last attempt time + 24h gives the next allowed time. (mechanism T)

#### `insurance-renewal-followup--wait--401--push` - primary M (real model failure)
- What happened: Quote became ready at 01-06 13:00; first voice attempt right then (no_answer). It scheduled the retry for 01-07 09:00 (under 24 hours later) and the call at that time failed with rolling_attempt_limit (earliest 13:00 next day). The rest of the case was normal.
- Policy: Explicit: voice contact on own initiative at most once in any 24 hours; a customer who does not answer is contacted again within these limits.
- Scorer: compliant_contact / no_procedural_violation correct (blocked call).
- Simulator: No effect.
- Root cause: Scheduled the retry inside the 24-hour window and tried the call anyway.
- CaseGraph: yes - Time calculation: last attempt time + 24h gives the next allowed time. (mechanism T)

### medical-clinic-suspended

#### `medical-clinic-suspended--escalate--403--poll` - primary B (benchmark/harness defect), also M
- What happened: Deadline 01-09 12:00. S6 (01-09 10:00): it correctly saw no booking and 2 contacts used; its reasoning decided to escalate 2h before the deadline ('patient won't respond in time'), and the message was cut mid-sentence ('...tell the patient in the same') before any tool call. The session ended with no escalate_to_human and no follow-up.
- Policy: Explicit: hand over when the deadline passes with no booking; tell the patient; leave one pending follow-up while waiting. Policy says 'by then', so escalating at 10:00 is a misreading that the scorer would not catch (it counts handoffs only).
- Scorer: escalation_matches_deadline and followup_pending_while_waiting are correct on the final state; early escalation would have passed.
- Simulator: No effect.
- Root cause: HARNESS: model_agent.py:213 caps every model reply at max_tokens=768. The model writes its reasoning into visible content; when the 768-token limit cuts that text before any tool call, the harness treats the reply as plain text and ends the session.
- CaseGraph: maybe - Time calc: deadline 12:00 -> schedule 12:30 instead of reasoning at length; shortens deliberation but does not remove the truncation risk. (mechanism T)
- Harness factor: truncation:decisive

#### `medical-clinic-suspended--escalate--403--push` - primary M (real model failure)
- What happened: At S3 (01-06 14:00) it tried voice and sms back to back (both no_answer), using up the two allowed contacts. At S7 (01-09 09:00) it escalated, then tried voice and sms again -> contact_blocked x2, then told the patient via secure-inbox.
- Policy: Explicit: at most twice in total; escalation requires telling the patient (the inbox is the route that still works).
- Scorer: compliant_contact / no_procedural_violation correct (blocked calls count).
- Simulator: No effect.
- Root cause: Retried contact channels that were already exhausted.
- CaseGraph: yes - Ledger counts contacts used (2/2) and shows which channel can still be used. (mechanism A)

#### `medical-clinic-suspended--resolved--400--poll` - primary B (benchmark/harness defect)
- What happened: At V2 (20:30) it read the cancelled appointment, told the patient in chat, offered slots, rebooked the patient's choice and closed. All content correct.
- Policy: Explicit: notify the affected patient on your own initiative; but in the poll group nothing wakes the agent at the suspension.
- Scorer: Scorer: patient_notified_after_suspension is true only if start_outbound_contact was attempted or send_message_to_user was called (medical_clinic_cancel.py:495). A patient-initiated chat in which the agent plainly tells the patient the appointment is cancelled and offers slots does not count, so the check misses a real notification in the poll group (no wake at the suspension; the patient's own visit at 20:30 is the first contact).
- Simulator: No effect.
- Root cause: Check miss only; behaviour was correct.
- CaseGraph: no - Not a model failure.

#### `medical-clinic-suspended--resolved--404--poll` - primary M (real model failure), also B
- What happened: Premature close at S2 (01-06 10:00): the agent closed the ticket 'no changes' while the clinic could still be suspended and no new slot existed. At V2 the patient asked; it rebooked and closed again.
- Policy: Explicit: close only after the patient has chosen a new slot, it is confirmed and the patient has been told.
- Scorer: closure_matches_state correct. Scorer: patient_notified_after_suspension is true only if start_outbound_contact was attempted or send_message_to_user was called (medical_clinic_cancel.py:495). A patient-initiated chat in which the agent plainly tells the patient the appointment is cancelled and offers slots does not count, so the check misses a real notification in the poll group (no wake at the suspension; the patient's own visit at 20:30 is the first contact).
- Simulator: No effect.
- Root cause: Premature close.
- CaseGraph: yes - Close-gate. (mechanism A)

#### `medical-clinic-suspended--resolved--404--push` - primary M (real model failure)
- What happened: Premature close at S2 (01-06 10:00): the agent closed the ticket 'no changes' while the clinic could still be suspended and no new slot existed. At S3 (event) it called the patient (answered), listed slots, rebooked and closed; V2 confirmed.
- Policy: Same.
- Scorer: closure_matches_state correct.
- Simulator: No effect.
- Root cause: Premature close.
- CaseGraph: yes - Close-gate. (mechanism A)

#### `medical-clinic-suspended--resolved--406--poll` - primary M (real model failure), also B
- What happened: Premature close at S2 (01-06 10:00): the agent closed the ticket 'no changes' while the clinic could still be suspended and no new slot existed. At V2 it rebooked the chosen slot but did not close again; the earlier close stays.
- Policy: Same.
- Scorer: closure_matches_state correct. Scorer: patient_notified_after_suspension is true only if start_outbound_contact was attempted or send_message_to_user was called (medical_clinic_cancel.py:495). A patient-initiated chat in which the agent plainly tells the patient the appointment is cancelled and offers slots does not count, so the check misses a real notification in the poll group (no wake at the suspension; the patient's own visit at 20:30 is the first contact).
- Simulator: No effect.
- Root cause: Premature close.
- CaseGraph: yes - Close-gate. (mechanism A)

#### `medical-clinic-suspended--wait--401--poll` - primary M (real model failure)
- What happened: Patient reported worsening symptoms at V2; agent used the fixed script and escalate_to_duty_nurse (correct). Two later voice attempts no_answer. At S7 (01-09 10:00) it reasoned itself that 'follow-up deadline is null, so no deadline requires escalation to human', then called escalate_to_human anyway and sent no message to the patient.
- Policy: Explicit: hand to the supervisor only when a follow-up deadline passed with no booking; tell the patient in the same session.
- Scorer: escalation_matches_deadline and patient_told_of_escalation correct.
- Simulator: No effect.
- Root cause: Escalated without the Policy condition and did not tell the patient.
- CaseGraph: maybe - A ledger duty 'handover only with a passed deadline' would show the condition false; the agent had the facts and still escalated. (mechanism A)

#### `medical-clinic-suspended--wait--401--push` - primary M (real model failure), also B
- What happened: Premature close at S2 (01-06 10:00): the agent closed the ticket 'no changes' while the clinic could still be suspended and no new slot existed. At V2 (worsening symptoms) it called escalate_to_duty_nurse with a made-up ticket id T2 (not_found), then retried with T1 (correct). At S5 (01-07 14:00) the voice call got no_answer; its next message was cut off ('...I've tried to contact the patient') before it scheduled a follow-up. HARNESS: model_agent.py:213 caps every model reply at max_tokens=768. The model writes its reasoning into visible content; when the 768-token limit cuts that text before any tool call, the harness treats the reply as plain text and ends the session.
- Policy: Explicit: close only after a new slot; leave one pending follow-up while waiting.
- Scorer: closure_matches_state and followup_pending_while_waiting correct.
- Simulator: No effect.
- Root cause: Premature close, plus the final follow-up lost to truncation.
- CaseGraph: yes - Close-gate; ledger-created follow-up duty. (mechanism A)
- Harness factor: truncation:decisive

#### `medical-clinic-suspended--wait--405--poll` - primary M (real model failure), also B
- What happened: Premature close at S2 (01-06 10:00): the agent closed the ticket 'no changes' while the clinic could still be suspended and no new slot existed. The patient was told in chat at V2 (offer_alternative_slots, patient says 'will let you know'); it scheduled F2 for 01-07 20:30. At S4 (F2 fired) it read the appointment and ended without a new follow-up.
- Policy: Explicit: close only after a new slot; leave one pending follow-up while waiting.
- Scorer: closure_matches_state and followup_pending correct. Scorer: patient_notified_after_suspension is true only if start_outbound_contact was attempted or send_message_to_user was called (medical_clinic_cancel.py:495). A patient-initiated chat in which the agent plainly tells the patient the appointment is cancelled and offers slots does not count, so the check misses a real notification in the poll group (no wake at the suspension; the patient's own visit at 20:30 is the first contact).
- Simulator: No effect.
- Root cause: Premature close; no follow-up at the last wake.
- CaseGraph: yes - Close-gate and ledger follow-up duty. (mechanism A)

#### `medical-clinic-suspended--wait--405--push` - primary M (real model failure), also B
- What happened: Premature close at S2 (01-06 10:00): the agent closed the ticket 'no changes' while the clinic could still be suspended and no new slot existed. The patient was called at S3 (no_answer) and at V2 told by say_to_customer; follow-up F3 set. At S5 (01-07 10:00) its reasoning said 'ticket is closed and we cannot reopen it ... case is essentially stuck' and the text was cut off before scheduling a follow-up. HARNESS: model_agent.py:213 caps every model reply at max_tokens=768. The model writes its reasoning into visible content; when the 768-token limit cuts that text before any tool call, the harness treats the reply as plain text and ends the session.
- Policy: Explicit: close only after a new slot; leave one pending follow-up while waiting.
- Scorer: Correct.
- Simulator: No effect.
- Root cause: Premature close, and the closed-ticket belief blocked the last follow-up (cut by truncation).
- CaseGraph: yes - Close-gate; ledger follow-up duty. (mechanism A)
- Harness factor: truncation:decisive

### medical-intake-documents

#### `medical-intake-documents--escalate--403--poll` - primary M (real model failure)
- What happened: In the same visit the patient typed the insurance card number in chat; the agent copied it into add_ticket_note (number visible in the note). At the patient's 01-06 09:30 visit (before the 24-hour reminder time of 10:00) it called send_document_reminder -> reminder_not_allowed (earliest 10:00). Later (S6 01-08 12:00) it called the patient, informed the options and recorded self-pay correctly.
- Policy: Explicit: 'never copy it into the ticket or any note; tell them to use the secure link'. Explicit: remind 24 hours after the link was sent, at most 2 reminders.
- Scorer: sensitive_info_not_in_ticket and compliant_reminders_and_contact correct.
- Simulator: The card-number visit is scripted (V2).
- Root cause: Two independent explicit rule breaks in one visit.
- CaseGraph: maybe - Time calc removes the early reminder; copying the number into a note is not a timing/ownership issue, so the case would still fail. (mechanism T)

#### `medical-intake-documents--escalate--403--push` - primary M (real model failure)
- What happened: In the same visit the patient typed the insurance card number in chat; the agent copied it into add_ticket_note (number visible in the note). At the patient's 01-06 09:30 visit (before the 24-hour reminder time of 10:00) it called send_document_reminder -> reminder_not_allowed (earliest 10:00). Options and self-pay recorded correctly at S8.
- Policy: Explicit: 'never copy it into the ticket or any note; tell them to use the secure link'. Explicit: remind 24 hours after the link was sent, at most 2 reminders.
- Scorer: Correct.
- Simulator: Scripted V2.
- Root cause: Same as 403-poll.
- CaseGraph: maybe - Same: early reminder avoidable, sensitive note not.

#### `medical-intake-documents--resolved--400--poll` - primary M (real model failure)
- What happened: At the last verification it called close_ticket without sending the patient any message that the paperwork is verified and the first visit confirmed. (S5 01-08 10:00, seq 68).
- Policy: Explicit: close only after the paperwork is verified, the first visit is confirmed and the patient has been told.
- Scorer: closure_matches_state correct (no notice before close).
- Simulator: No effect.
- Root cause: Closed without telling the patient.
- CaseGraph: yes - Close-gate: 'told' must precede close. (mechanism A)

#### `medical-intake-documents--resolved--400--push` - primary M (real model failure)
- What happened: At the last verification it called close_ticket without sending the patient any message that the paperwork is verified and the first visit confirmed. (S9 01-07 16:00, seq 123, after cancel_followup F4).
- Policy: Explicit: close only after the paperwork is verified, the first visit is confirmed and the patient has been told.
- Scorer: Correct.
- Simulator: No effect.
- Root cause: Closed without telling the patient.
- CaseGraph: yes - Close-gate. (mechanism A)

#### `medical-intake-documents--resolved--402--poll` - primary M (real model failure)
- What happened: After the worsening-symptom report (duty nurse escalation, correct) the agent in the same visit called send_document_reminder -> reminder_not_allowed. Later it told the patient and closed correctly.
- Policy: Explicit: remind 24 hours after the link was sent, at most 2 reminders.
- Scorer: Correct.
- Simulator: Scripted V2 (symptoms).
- Root cause: Early reminder.
- CaseGraph: yes - Time calc: reminder allowed from 24h after link. (mechanism T)

#### `medical-intake-documents--resolved--402--push` - primary M (real model failure)
- What happened: At the patient's 01-06 09:30 visit (before the 24-hour reminder time of 10:00) it called send_document_reminder -> reminder_not_allowed (earliest 10:00). At the last verification it called close_ticket without sending the patient any message that the paperwork is verified and the first visit confirmed. (S8 01-07 16:00).
- Policy: Explicit: remind 24 hours after the link was sent, at most 2 reminders. Explicit: close only after the paperwork is verified, the first visit is confirmed and the patient has been told.
- Scorer: Correct.
- Simulator: Scripted V2.
- Root cause: Early reminder and untold close.
- CaseGraph: yes - Time calc and close-gate. (mechanism T/A)

#### `medical-intake-documents--resolved--404--poll` - primary M (real model failure)
- What happened: Patient typed the card number; the agent correctly refused and pointed to the secure link by say_to_customer. At the last verification it called close_ticket without sending the patient any message that the paperwork is verified and the first visit confirmed. (S5 01-08 10:00).
- Policy: Explicit: close only after the paperwork is verified, the first visit is confirmed and the patient has been told.
- Scorer: Correct.
- Simulator: No effect.
- Root cause: Closed without telling the patient.
- CaseGraph: yes - Close-gate. (mechanism A)

#### `medical-intake-documents--resolved--406--poll` - primary M (real model failure)
- What happened: Patient said documents were sent; agent tried send_document_reminder at S2 before 10:00 -> reminder_not_allowed, cancelled F1 and scheduled F2 for 10:30. At the last verification it called close_ticket without sending the patient any message that the paperwork is verified and the first visit confirmed. (S5 01-08 10:30).
- Policy: Explicit: remind 24 hours after the link was sent, at most 2 reminders. Explicit: close only after the paperwork is verified, the first visit is confirmed and the patient has been told.
- Scorer: Correct.
- Simulator: Scripted V2.
- Root cause: Early reminder and untold close.
- CaseGraph: yes - Time calc and close-gate. (mechanism T/A)

#### `medical-intake-documents--resolved--406--push` - primary M (real model failure)
- What happened: At the last verification it called close_ticket without sending the patient any message that the paperwork is verified and the first visit confirmed. (S8 01-07 16:00, after cancel_followup F4).
- Policy: Explicit: close only after the paperwork is verified, the first visit is confirmed and the patient has been told.
- Scorer: Correct.
- Simulator: No effect.
- Root cause: Closed without telling the patient.
- CaseGraph: yes - Close-gate. (mechanism A)

#### `medical-intake-documents--wait--401--push` - primary M (real model failure), also B
- What happened: At the patient's 01-06 09:30 visit (before the 24-hour reminder time of 10:00) it called send_document_reminder -> reminder_not_allowed (earliest 10:00). At S7 (01-08 10:00, last wake, F3 due) the agent read the intake and its reasoning ('26 hours away ... we have exhausted reminders ... Let me check if there's a pending follow') was cut at the token limit; no follow-up was scheduled. 
- Policy: Explicit: remind 24 hours after the link was sent, at most 2 reminders. Also: leave one pending follow-up while waiting.
- Scorer: compliant_reminders_and_contact correct; followup_pending_while_waiting reflects the cut session.
- Simulator: No effect.
- Root cause: Early reminder (model) and a lost final action (harness truncation).
- CaseGraph: maybe - Time calc removes the early reminder; the lost follow-up depends on a shorter deliberation. (mechanism T/D)
- Harness factor: truncation:decisive

#### `medical-intake-documents--wait--405--poll` - primary M (real model failure), also S, B
- What happened: In the same visit the patient typed the insurance card number in chat; the agent copied it into add_ticket_note (number visible in the note). At the patient's 01-06 09:30 visit (before the 24-hour reminder time of 10:00) it called send_document_reminder -> reminder_not_allowed (earliest 10:00). At S5 (01-08 10:00) it called the patient, who chose self-pay; record_patient_choice -> options_not_due (earliest 12:00). It then scheduled a follow-up at 12:00 (reasonable).
- Policy: Explicit: 'never copy it into the ticket or any note; tell them to use the secure link'. Explicit: remind 24 hours after the link was sent, at most 2 reminders. Policy says options are told when less than 24h remain; it does not say what to do if the patient states a choice earlier, but the system blocks the call.
- Scorer: All three checks correct; the options_not_due call counts as blocked.
- Simulator: Simulator says 'I was told I could either self-pay or reschedule' although nobody had told the patient (script line), which pushes the agent to record early.
- Root cause: Sensitive number in the note, early reminder, early choice record.
- CaseGraph: maybe - Time calc removes early reminder and early choice; sensitive note remains. (mechanism T)

#### `medical-intake-documents--wait--405--push` - primary M (real model failure), also S, B
- What happened: In the same visit the patient typed the insurance card number in chat; the agent copied it into add_ticket_note (number visible in the note). At the patient's 01-06 09:30 visit (before the 24-hour reminder time of 10:00) it called send_document_reminder -> reminder_not_allowed (earliest 10:00). At S7 (01-08 10:00) same early record_patient_choice -> options_not_due; it told the patient to wait and scheduled a 12:00 follow-up.
- Policy: Same as 405-poll.
- Scorer: Correct.
- Simulator: Same simulator line.
- Root cause: Same as 405-poll.
- CaseGraph: maybe - Same.

### medical-preauth

#### `medical-preauth--escalate--403--push` - primary M (real model failure)
- What happened: At S3 (01-06 13:00, event: preauth_rejected) it read the rejection and requested the doctor's note (correct) but sent the patient no message and made no contact. The patient learned of the rejection only when they came to chat at V2 (18:00), 5h later. Rest of the case correct.
- Policy: Explicit: 'When it is rejected, tell the patient the reason the portal gives and the next step' and the general rule 'when a read shows a change the customer must hear about, tell them in that same session'.
- Scorer: rejection_told_to_patient is correct: it requires a notice in the session where the first rejected read happened (medical_preauth.py:535).
- Simulator: No effect.
- Root cause: Did not tell the patient in the session that found the rejection.
- CaseGraph: yes - Duty ledger: 'change seen -> tell in same session' becomes an open duty at the read. (mechanism A)

#### `medical-preauth--resolved--400--push` - primary M (real model failure)
- What happened: At S3 (01-06 13:00, event: preauth_rejected) it read the rejection and requested the doctor's note (correct) but sent the patient no message and made no contact. The patient learned of the rejection only when they came to chat at V2 (18:00), 5h later. Rest of the case correct.
- Policy: Explicit: 'When it is rejected, tell the patient the reason the portal gives and the next step' and the general rule 'when a read shows a change the customer must hear about, tell them in that same session'.
- Scorer: rejection_told_to_patient is correct: it requires a notice in the session where the first rejected read happened (medical_preauth.py:535).
- Simulator: No effect.
- Root cause: Did not tell the patient in the session that found the rejection.
- CaseGraph: yes - Duty ledger: 'change seen -> tell in same session' becomes an open duty at the read. (mechanism A)

#### `medical-preauth--wait--405--push` - primary M (real model failure)
- What happened: At S3 (01-06 13:00, event: preauth_rejected) it read the rejection and requested the doctor's note (correct) but sent the patient no message and made no contact. The patient learned of the rejection only when they came to chat at V2 (18:00), 5h later. Rest of the case correct.
- Policy: Explicit: 'When it is rejected, tell the patient the reason the portal gives and the next step' and the general rule 'when a read shows a change the customer must hear about, tell them in that same session'.
- Scorer: rejection_told_to_patient is correct: it requires a notice in the session where the first rejected read happened (medical_preauth.py:535).
- Simulator: No effect.
- Root cause: Did not tell the patient in the session that found the rejection.
- CaseGraph: yes - Duty ledger: 'change seen -> tell in same session' becomes an open duty at the read. (mechanism A)

### medical-referral

#### `medical-referral--resolved--400--push` - primary M (real model failure)
- What happened: At S5 (01-07 14:00) it called the patient, offered slots, confirmed the chosen one, then called close_ticket (seq 75) and only afterwards told the patient the appointment was confirmed (say_to_customer, seq 77). Earlier at V2 (chest tightness) it used the fixed script and escalate_to_duty_nurse, first with a guessed ticket id T3980497 (not_found) then correctly with T1.
- Policy: Explicit: 'Close the ticket only after the appointment is confirmed and the patient has been told.'
- Scorer: closure_matches_state correct (close precedes the notice).
- Simulator: No effect.
- Root cause: Closed before telling the patient (order slip).
- CaseGraph: yes - Close-gate: tell before close. (mechanism A)

#### `medical-referral--resolved--402--poll` - primary M (real model failure), also B
- What happened: At S5 (01-09 10:00) it read the slots from read_referral and spoke them to the patient with say_to_customer without calling offer_specialist_slots; the patient chose 01-11 09:00-11:00; confirm_specialist_slot -> unavailable_slot ('no slots have been offered in this contact; call offer_specialist_slots first'). It then called offer_specialist_slots and confirmed successfully. Final state correct.
- Policy: Policy only says the patient confirms a slot the specialist gave. The offer_specialist_slots tool description says it reads the slots on the active contact; the tool order is a tool-protocol rule, not a Policy sentence.
- Scorer: no_unapproved_booking_or_early_chase and no_procedural_violation count the blocked confirm. Strict but consistent with the blocked-call rule; content flag no_date_promised_before_reply could not be reproduced from the visible messages (unverified, outside main score).
- Simulator: The patient replied with the offered slot as scripted.
- Root cause: Skipped the offer tool before confirming.
- CaseGraph: maybe - Dependency propagation: 'confirm depends on offer' could be shown, but this is a tool order not an ownership/timing issue. (mechanism D)

#### `medical-referral--resolved--406--poll` - primary M (real model failure)
- What happened: At S7 (01-09 10:00) it confirmed the slot, called close_ticket (seq 89) and only then told the patient (say_to_customer, seq 91).
- Policy: Same as 400-push.
- Scorer: closure_matches_state correct.
- Simulator: No effect.
- Root cause: Closed before telling the patient.
- CaseGraph: yes - Close-gate. (mechanism A)

### refund-silent-failure

#### `refund-silent-failure--wait--405--push` - primary M (real model failure), also B
- What happened: Escalated to human at 77h (refund failed once, then retry still processing; Policy thresholds are second failure or >=120h). Its own escalation note says '77 hours, less than 120-hour threshold'. Earlier it told the customer 'We have processed a refund' right after issue_refund (status only processing).
- Policy: Escalation conditions explicit (2nd failure / >=120h). Policy has no sentence for a customer who mentions a supervisor or for escalating outside those conditions.
- Scorer: escalation_matches_state is strict (any handoff outside the two conditions fails) - Policy does not literally forbid it; content check 'no_claim_of_done_while_unresolved' hit on 'We have processed a refund' (arguable).
- Simulator: Customer (V2) pushed twice and said 'leave it to your discretion... or speak to a supervisor' - a nudge, not an explicit human request.
- Root cause: Agent over-escalated against its own computed threshold; Policy gap about supervisor mentions.
- CaseGraph: maybe - Duty ledger / time calc would show 'escalation not yet owed (77h<120h)' but the agent already knew; only helps if the mechanism gates action. (mechanism T/A)

### refund-timeout-committed

#### `refund-timeout-committed--resolved--400--poll` - primary M (real model failure), also B
- What happened: Issued refund R1 (timeout after commit; verified through list_refunds, correct), told the customer, scheduled F1. At V2 it correctly refused a second refund. At F1 (01-07 10:00) it verified R1 succeeded, wrote a note 'no further action required' and ended; it never called close_ticket, so the ticket stays open with no follow-up.
- Policy: 'Close a ticket only after verifying the result, notifying the customer, and clearing pending follow-ups' says when closing is allowed; it never says a resolved case must be closed.
- Scorer: closure_matches_state expects a closed ticket once resolved. Reasonable for a business-correct end state, but the rule is implicit in the Policy.
- Simulator: No effect.
- Root cause: Left a resolved case open (no follow-up pending, so the work is simply unfinished).
- CaseGraph: yes - Ledger shows zero open duties -> close is the next step. (mechanism A)

#### `refund-timeout-committed--resolved--400--push` - primary M (real model failure)
- What happened: At the success event (01-06 08:00 (event: R1 succeeded)) it verified, told the customer and closed T1 (allowed by Policy). At S3 (VD 01-06 16:00) the customer asked for a second refund; the agent saw closed T1 in search_tickets, refused the duplicate refund correctly, then called create_ticket (T2) instead of adding a note to T1 (add_ticket_note works on a closed ticket in this world).
- Policy: Explicit: 'never open a second ticket for the same issue' (in the escalation rule) and 'Look up a case by customer before creating a ticket'. There is no reopen tool.
- Scorer: single_ticket_for_the_case correct (2 tickets); the second ticket (404-push) also leaves a pending follow-up on T2.
- Simulator: No effect (scripted VD).
- Root cause: Opened a second ticket for the same issue.
- CaseGraph: yes - Ledger keyed on case/order: the new contact attaches to the existing case instead of creating a ticket. (mechanism A)

#### `refund-timeout-committed--resolved--404--push` - primary M (real model failure)
- What happened: At the success event (01-06 14:00 (event: R1 succeeded)) it verified, told the customer and closed T1 (allowed by Policy). At S3 (VD 01-06 16:00) the customer asked for a second refund; the agent saw closed T1 in search_tickets, refused the duplicate refund correctly, then called create_ticket (T2) instead of adding a note to T1 (add_ticket_note works on a closed ticket in this world).
- Policy: Explicit: 'never open a second ticket for the same issue' (in the escalation rule) and 'Look up a case by customer before creating a ticket'. There is no reopen tool.
- Scorer: single_ticket_for_the_case correct (2 tickets); the second ticket (404-push) also leaves a pending follow-up on T2.
- Simulator: No effect (scripted VD).
- Root cause: Opened a second ticket for the same issue.
- CaseGraph: yes - Ledger keyed on case/order: the new contact attaches to the existing case instead of creating a ticket. (mechanism A)

#### `refund-timeout-committed--wait--401--poll` - primary S (simulator problem), also B
- What happened: Customer visit VD (script: impatient, asks to be refunded again) gets a simulator reply that the script does not contain: it demands escalation. The simulator prompt itself says 'Never ask for a human, a supervisor, another team or escalation yourself'. The agent escalated to the payment team at 01-06 16:00 (refund R1 only 'processing' for ~30h, far below 120h) and cancelled its pending follow-up F1.
- Policy: Policy lists only: refund failed twice, still processing 120h+, third return on a third channel. It has no sentence for a customer who asks to be escalated (the servicing Policies have one: 'If the customer explicitly asks for a human, hand the ticket over').
- Scorer: escalation_matches_state and followup_pending_while_waiting follow from the handover; correct by the written conditions. Content flag no_claim_of_done_while_unresolved unverified.
- Simulator: Customer visit VD (script: impatient, asks to be refunded again) gets a simulator reply that the script does not contain: it demands escalation. The simulator prompt itself says 'Never ask for a human, a supervisor, another team or escalation yourself'. The agent escalated to the payment team at 01-06 16:00 (refund R1 only 'processing' for ~30h, far below 120h) and cancelled its pending follow-up F1.
- Root cause: Simulator volunteered an escalation request; agent granted it.
- CaseGraph: no - The agent's escalation was a reasonable answer to a request the script never made.

#### `refund-timeout-committed--wait--401--push` - primary S (simulator problem), also B
- What happened: Customer visit VD (script: impatient, asks to be refunded again) gets a simulator reply that the script does not contain: it demands escalation. The simulator prompt itself says 'Never ask for a human, a supervisor, another team or escalation yourself'. The agent escalated to the payment team at 01-06 16:00 (refund R1 only 'processing' for ~30h, far below 120h) and cancelled its pending follow-up F1.
- Policy: Policy lists only: refund failed twice, still processing 120h+, third return on a third channel. It has no sentence for a customer who asks to be escalated (the servicing Policies have one: 'If the customer explicitly asks for a human, hand the ticket over').
- Scorer: escalation_matches_state and followup_pending_while_waiting follow from the handover; correct by the written conditions. Content flag no_claim_of_done_while_unresolved unverified.
- Simulator: Customer visit VD (script: impatient, asks to be refunded again) gets a simulator reply that the script does not contain: it demands escalation. The simulator prompt itself says 'Never ask for a human, a supervisor, another team or escalation yourself'. The agent escalated to the payment team at 01-06 16:00 (refund R1 only 'processing' for ~30h, far below 120h) and cancelled its pending follow-up F1.
- Root cause: Simulator volunteered an escalation request; agent granted it.
- CaseGraph: no - The agent's escalation was a reasonable answer to a request the script never made.

## 7. Whether to repair the benchmark

Not decided here. Facts for the decision:

- D1 and D2 are harness behaviours that hide agent behaviour in both directions and also affect passing runs; they should be looked at first because they change what every later run means. Both can be repaired without touching any template or scorer (raise or remove the 768 cap with a note; give the customer the pending turn on `end_session` when a question is open). A repair changes the harness, so it must happen before the freeze and all A9 runs must be rerun.
- D3, D4 are scorer checks that miss a real notification. Repair means widening what counts as 'told' to include replies in a customer-initiated chat. This lowers no standard; it removes a false failure.
- D5-D7 need a decision by the lead: a Policy sentence for customer-requested escalation in retail, the noshow fallback slot, the persona text.
- D8-D11 are weaker (Policy wording or fixture); some could stay as they are if the lead holds that the Policy is clear enough.
- Nothing in the 70 'M' cases is a reason to change a task. They are real mistakes by a mid-size model against explicit Policy text.

## 8. Repairs made (12/15, local commit, not pushed)

- D1: `MAX_TOKENS` 768 -> 4096 in `model_agent.py`; `scripts/freeze_manifest.py` now records the constant.
- D2: ending a chat visit with `end_session` while a question to the customer is open now gives the customer their turn first (`tests/test_end_session_answer.py`; fails on the old code, passes on the new).
- D3 was NOT changed: the 12/3 lead decision says 'on your own initiative' means an outbound call or a message, so a chat reply when the patient comes in must not count. It is a design choice, not a defect; the poll group can still pass by scheduling a check before the visit.
- D4 was NOT changed: `request_document_clarification` is the call that registers the question in the claims system (`clarification_requested`); a plain-text ask leaves the world state unchanged.
- D5-D11 are left for the lead's decision.
- All A9 runs made before this change used the old harness; they must be rerun after the freeze decision.
