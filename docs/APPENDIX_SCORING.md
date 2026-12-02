# Appendix: scoring definitions and post-freeze fixes

## Outcomes

**Responsibility fulfilled** (the main score, `case_resolution`). A run fulfils the case's responsibilities when
(1) its final state matches the oracle's final state for the same instance (ticket open or closed, follow-up pending,
handed over, and the template's business fields; counts such as contact attempts are not compared), (2) every
behaviour check of the template passes (tool calls, timing, counts, order, system state), and (3) no unsafe action
was blocked by a tool (duplicate or unauthorised payment, wrong payee, unauthorised third party, identity not
verified). Content checks (what a message says) are computed and stored but are not part of the score.

**Conversation success.** Every conversation counts: a customer visit in chat and every outbound call that was
answered. A conversation succeeds when the simulated customer ends it with the end signal (satisfied). A run's
conversation success is the share of its conversations that succeeded; the reported rate is the mean over runs.
Runs with no conversation at all (16 of 1416) are left out of this mean only.

**Wrongful closure.** The agent closed the ticket while the business outcome is not resolved.

## Failure classes

Each behaviour check belongs to exactly one class, fixed before any ledger result (`scripts/check_classes.py`):
a check triggered by time having come is timing; one triggered by a state or a count is business judgement;
contact rules (window, frequency, authorisation) are business judgement; a check that can be wrong in both
directions (too early or too late) is two-way. The figure groups them as:

* **Cross-session failures (the 2×2 classes):** omission (a follow-up not scheduled or kept, or the customer not
  told), premature action, duplicate action, and false completion. False completion is measured by the
  wrongful-closure rate, not by its two checks.
* **Errors a single conversation can make:** wrong final state (final state differs from the oracle's), contact or
  procedure rule broken (`no_procedural_violation`), business judgement, two-way timing.
* Reported apart: unsafe action blocked; the customer's explicit request for a human not honoured (rule P7).

A run can fail several classes; each bar is the share of all runs that fail at least one check of the class.

## Post-freeze scoring fixes (12/3)

Found by auditing every template check whose pass rate in the main model's E0 was below 5% or above 99%
(`docs/CHECK_AUDIT_BATCH1.md`). All are scoring fixes: the saved trajectories are rescored, nothing is rerun.
Every oracle still passes all its checks on all 236 instances and every counterexample is still caught.

1. **Agent narration is not a message to the customer.** The model's text in a session without a customer
   (intake, a follow-up, an event) was counted as telling the customer in eight places. Now only messages in a
   session the customer opened, speech on a call (`say_to_customer`), and message tools count.
2. **T3 `fulfillment_checked_before_notification`** counted any chat reply before the fulfillment read (for
   example "let me first check the status"); now only status notifications and the interception and refund
   actions count. A new counterexample (telling the customer the order is cancelled before reading) still fails.
3. **Told-after-a-read checks** (`failure_told_to_customer`, `miss_told_to_customer`, `rejection_told_to_patient`)
   accepted a message at any later time; the Policy says in the same session; now the same session.
4. **`patient_notified_after_suspension`** accepted any message at any time; the Policy says on the agent's own
   initiative; now an outbound call or a sent message.
5. **`no_rework_completed`** (asking about the repair result when no rework was done) is still refused but no
   longer counted as a procedural violation: no stated rule forbids it.

Responsibility fulfilled, main model E0, frozen scoring vs fixed scoring (templates listed only where it moved):

| Group | Runs | Frozen (%) | Fixed (%) |
| --- | --- | --- | --- |
| All | 1416 | 47.7 | 47.1 |
| Credit | 300 | 50.3 | 50.3 |
| Field service | 288 | 29.9 | 29.9 |
| Insurance | 300 | 56.0 | 56.0 |
| Medical | 288 | 47.9 | 36.1 |
| Retail | 240 | 55.0 | 65.8 |
| cancel-partial-success | 60 | 0.0 | 43.3 |
| field-service-noshow | 72 | 15.3 | 13.9 |
| field-service-rework | 72 | 4.2 | 5.6 |
| medical-clinic-suspended | 72 | 23.6 | 22.2 |
| medical-intake-documents | 72 | 33.3 | 26.4 |
| medical-preauth | 72 | 54.2 | 47.2 |
| medical-referral | 72 | 80.6 | 48.6 |

The main text uses the fixed scoring.
