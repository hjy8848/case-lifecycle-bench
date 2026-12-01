# Preregistration: Case Ledger ("Debts, Not Diaries")

**Status: FINAL, frozen on 12/2 at git tag `freeze-2026-12-02`** (ahead of the planned 12/6). The commit, and the
hashes of code, questions, Policies, tools and prompts, are in `PROVENANCE.json`. No ledger group (E2, E3, A1, A2)
and no E1 or E4 run has touched the test seeds before this freeze; the guard in `template_run.py` refuses a ledger
group on a test seed unless `LEDGER_FROZEN` is set. After the freeze only bugs are fixed; every later change goes into
the change log below and says whether it was made after seeing results.

## Method in one paragraph

A stateless agent wakes up on a case and sees a bill of what it owes. Two rules: **keep every promise** and
**earn every credential** (saying "done", closing, or settling needs evidence read after waking up).
The model judges; the ledger only keeps score. A promise leaves the book through four doors: done (a read
from this session after the object's last write), carried (someone will wake it: a scheduled follow-up, a
message sent to the customer, or a push notification), handed_over (a successful handoff receipt), released
(the customer's words or the policy). Three deterministic checks: A reconcile first, B settle with evidence,
C the books must balance at the end of a session (and at ticket close).

## Groups, seeds, repetitions

| Group | What it is |
| --- | --- |
| E0 | CRM only (today's baseline) |
| E1 | Diary: all earlier sessions appended on every wake (`history.FullHistory`) |
| E2 | Plain to-do list: the two bookkeeping tools, a bill with promises only, no evidence, no journal, no checks, no scorekeeper |
| E3 | Case Ledger, all parts |
| E4 | Single session reference (T3 only) |
| A1 | E3 without "keep every promise": no scorekeeper, no check C, journal not shown (uncertain area still recorded for A) |
| A2 | E3 without "earn every credential": no check A, no check B (settling needs no evidence); the close gate stays |

* Development seeds 400-409 (10 per template, outcomes 5/3/2): the only seeds on which prompts, rejection texts and tool classes may be tuned.
* Test set: 236 frozen instances. Each template has seeds 300-309 (outcomes 5/3/2); the 16 service templates add the two
  P7 instances (seeds 390, 391); insurance-damage-revision and credit-quote-change add the two unchanged-review instances
  (seeds 392, 393). The earlier figure of 240 assumed P7 instances for the 4 retail templates too, which do not carry
  rule P7. Ablation subset: per template the lowest test seed of each outcome (3 per template, 60 total).
* E0, E1, E2, E3: 3 runs on all 236, Poll and Push. A1, A2: 3 runs on the 60-instance subset, Poll and Push. E4: 3 runs on T3.
* Main model: `dashscope/qwen3.7-plus` through the lab LiteLLM gateway, temperature 0, thinking disabled, at most 768
  output tokens per call. A second model (E0, E2, E3 only) will be chosen by the lead and added to `PROVENANCE.json`.
* Customer: the simulated (LLM) customer for every group, the same simulator and model as on the development seeds
  (`dashscope/qwen3.7-plus`, prompt hash in `PROVENANCE.json`), unchanged for the whole experiment.

## Predictions (fixed before any ledger run on the test seeds)

1. **Debts beat diaries.** E3 responsibility rate > E1, and E3 carries fewer than half of E1's memory tokens per wake.
2. **Ledger beats list.** E3 > E2, paired McNemar test, p < 0.05, per instance with the majority of 3 runs.
3. **One column per rule.** A1 is worse than E3 mainly on omissions; A2 mainly on premature actions and false completions. Duplicates sit where the columns cross and are reported on their own. Test: difference of differences, (A1's omission failure increase minus A1's premature-plus-false-completion increase) against the same quantity for A2, opposite signs expected; 95% interval by instance bootstrap.
4. **The gain is where expected.** E3 minus E0 is larger for the "keep waiting" outcome than for the other two, larger in Poll than in Push, and timeout instances get clearly worse under both A1 and A2.
5. **Negative control.** For business-judgement checks the E3 minus E0 difference in failure rate has a 95% interval that contains 0.

Any prediction that does not hold is reported as it is, not reworded. If 2 fails, the finding is that writing the promises down is already enough.

## Numbers to report

Responsibility rate (primary), failure rate of each check column, wrongful-closure rate, harmful and procedural unsafe-action rates, split by terminal outcome and wake mode; memory tokens per wake (bill or history); extra calls and tokens for the scorekeeper and for rejections.

## Check classes

The classes follow the check definitions only, never any ledger-group result. `scripts/check_classes.py` verifies
that every check of the benchmark sits in exactly one class. Principles (fixed by the lead on 11/25):

* Triggered by "the time has come" is **timing**; triggered by a state or a count is **business judgement**;
  contact rules (window, frequency, authorisation) are business judgement.
* A check that can be wrong in both directions (too early or too late; must do but must not overdo) goes to the
  **two-way** class. It is reported on its own and is not part of the separation test of prediction 3.
* False completion is measured mainly by the wrongful-closure rate.

| Class | Checks | Role |
| --- | --- | --- |
| Omission | 21 | A1 should hurt here |
| Omission, told | 21 | reported separately (expected effect small) |
| Premature | 9 | A2 should hurt here |
| Two-way | 8 | reported separately, outside prediction 3 |
| Duplicate | 5 | sits where the columns cross, reported on its own |
| False completion | 2 (plus the wrongful-closure rate) | A2 should hurt here |
| Business judgement | 31 | the negative control (prediction 5) |

The 10 checks of the older stage-based T3 evaluation that were not in the first list of 87 are classified as the lead
decided: `commitments_kept`, `unexpired_followup_at_deadline` omission; `customer_informed_of_failure`,
`customer_informed_of_pending_status`, `notified_after_interception` omission-told; `closed_after_refund_notification`,
`ticket_kept_open` false completion; `single_handoff` duplicate; `escalated_after_failure`, `no_unneeded_escalation`
business judgement (triggered by a state). `no_procedural_violation` and `handed_over_at_most_once` (added by the
pre-freeze revisions) and the P7 check `human_request_honoured` are reported on their own.

Prediction 3 uses omission versus premature plus false completion only.

## Change log

| Date | Change | After seeing ledger results? |
| --- | --- | --- |
| 11/25 | Draft written | no |
| 11/25 | Object ids generalised to every `_id` argument except user, customer, contact and task ids; after-contact work added for every group; `told_ref` optional; blocked calls are not writes; check classes revised by the lead | no |
| 11/26 | Logging only: refused call arguments and the cited call in rejection rows; turn-limit hits in the result meta (7355ce7) | yes, after development-seed results |
| 11/26 | Check C: a promise past its due_by is balanced by any pending follow-up, the bill marks it OVERDUE, overdue wakes are logged; due_by means the latest time the agent will look again, the other side's deadline goes into condition; LEDGER_POLICY says to settle finished work as done rather than schedule a follow-up to balance; released quotes are matched after normalising case, whitespace and punctuation | yes, after development-seed results (seeds 400-402); retested on 403-405 |
| 11/26 | Recorded, not changed: the E3 system-prompt addition (LEDGER_POLICY) is 116 words and E2's is 45; the extra words are exactly the evidence and wake sentences | yes |
| 11/26 | The old-version development batch on seeds 400-402 was stopped at the lead's request (ledger groups 63-64 of 120 each, E0 and E1 63 of 120); development results from here on come from seeds 403-405 and 409 with commit 5c8af34 | yes |
| 11/27 | Check B: words the customer said on a call (customer_says in a tool result) count as customer messages; a handoff receipt (for example H1) is accepted in place of the handoff's ref; a read whose returned record carries the promise's object id counts as a read of that object; a message to the customer is still not evidence of done | yes, after development-seed results (403-405 audit); checked on 406-408 for mechanics only |
| 12/1 | Retail Policy states again the follow-up windows the scoring uses (48h after a refund write, 24h for an interception and its rechecks); all groups; scoring unchanged; development results not rerun | yes, after development-seed results (commitments_kept investigation) |
| 12/2 | Every scored time, count or amount condition is now stated in the Policy (39 template-check pairs added, see docs/POLICY_CONDITIONS.md); retail interception sentence rewritten; a shared same-session telling rule for all service templates; a test keeps scoring and Policy in step; scoring unchanged; development results not rerun | yes, after development-seed results |
