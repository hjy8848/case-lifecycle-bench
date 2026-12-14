# Preregistration: Case Ledger ("Debts, Not Diaries")

**Status: two freezes.** Benchmark freeze (Part A) before the first batch; method freeze (Part B, planned around
12/13) before the second. The tag `freeze-2026-12-02` froze both at once; it is superseded by this two-step plan
(see the change log) and kept only as a record. After each freeze only bugs are fixed; every later change goes into
the change log below, says whether it was made after seeing results, and names the finished results it affects and
whether they must be rerun.

## Part A: benchmark freeze (tag `benchmark-freeze`)

Frozen at Part A: the questions, the scoring, the Policies and tools, the customer simulator, the prompts of E0, E1
and E4, the model list and the scale below. Hashes are in `PROVENANCE.json` under `benchmark`.

* **Test set: 236 instances.** 16 service templates x 12 (seeds 300-309 plus the P7 seeds 390, 391), 4 retail
  templates x 10 (seeds 300-309; they do not carry rule P7), plus 4 unchanged-review instances (seeds 392, 393 of
  insurance-damage-revision and credit-quote-change). An earlier figure of 240 assumed P7 instances for the retail
  templates; the paper uses 236.
* **Main model:** `dashscope/qwen3.7-plus` through the lab LiteLLM gateway, temperature 0, thinking disabled, at most 768
  output tokens per call.
* **Customer simulator:** the one used on the development seeds, `dashscope/qwen3.7-plus` with the frozen simulator
  prompt, for every model and group, unchanged for the whole experiment.
* **First batch (after Part A):**
  * E0 with the main model: all 236 instances x Poll and Push x 3 runs (1,416 runs). E0 with the five leaderboard
    models `dashscope/qwen3.8-max`, `dashscope/kimi-k3`, `dashscope/deepseek-v4.1-flash`, `huawei/GLM-5.3`,
    `dashscope/qwen3.6-35b-a3b`: all 236 instances x Poll and Push x 1 run (472 runs per model; changed 12/3, see the
    change log).
  * E1 (full history) with the main model, same scale. E4 (single session) with the main model on T3 (cancel-partial-success), its 10 test
    instances x 3 runs.
  * Simulator control: the main model's E0 on 40 instances (seeds 300 and 301 of every template) x Poll and Push x 1
    run with `dashscope/kimi-k3` as the customer simulator, to show how much the results depend on the simulator.
* **Infrastructure failures are not agent failures.** Gateway errors, time-outs, rate limits and malformed responses are
  retried automatically (8 times over about 7 minutes per call, then up to 3 more times per run). A run that still fails
  is not scored, is left out of every denominator, and is listed with its model and group; the infrastructure failure
  rate of every model is reported in the appendix.

## Part B: method freeze (tag `method-freeze`, planned around 12/13)

Frozen at Part B: the Case Ledger code and prompts, the scale of A1 and A2, and the predictions about the method below.
Until then the method is changed only on the development seeds 400-409.

* **Second batch (after Part B):** E2 and E3 with the main model and with `dashscope/deepseek-v4.1-flash` (a different
  model family; fastest in the 12/3 speed check, no rate limiting), all 236 instances x Poll and Push x 3 runs. A1 and A2 with the main
  model; their scale is fixed at Part B (the lead leans towards all 236 instances).

## Method in one paragraph

A stateless agent wakes up on a case and sees a bill of what it owes. Two rules: **keep every promise** and
**earn every credential** (saying "done", closing, or settling needs evidence read after waking up).
The model judges; the ledger only keeps score. A promise leaves the book through four doors: done (a read
from this session after the object's last write), carried (someone will wake it: a scheduled follow-up, a
message sent to the customer, or a push notification), handed_over (a successful handoff receipt), released
(the customer's words or the policy). Three deterministic checks: A reconcile first, B settle with evidence,
C the books must balance at the end of a session (and at ticket close).

## Groups, seeds, repetitions (details; the batch plan above governs)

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
| 12/2 | Two freezes instead of one: Part A (benchmark: questions, scoring, Policies, simulator, E0/E1/E4 prompts, models, scale) and Part B (method: ledger code and prompts, A1/A2 scale, method predictions); first batch E0 on six models plus E1, E4 and a simulator control; second batch E2/E3 on the main model and deepseek-v4-pro plus A1/A2; test set stated as 236; infrastructure failures retried and not scored | no ledger-group results on test seeds exist; decided by the lead |
| 12/3 | Leaderboard: `dashscope/qwen4-max` replaced by `dashscope/qwen3.8-max` (qwen4-max was rate-limited at 8 parallel runs in the smoke test and at 16 parallel requests in a speed check) and `dashscope/deepseek-v4-pro` by `dashscope/deepseek-v4.1-flash` (also the second model of the second batch); simulator control uses `dashscope/kimi-k3` on seeds 300-301; E4 runs through template_run (wake `single`); the test-seed guard now blocks only the ledger groups and covers seeds 392-393; the batch runner keeps to the 236 test instances; gateway errors now carry the response body | before any test-seed result of the first batch; smoke runs on development seed 406 only |
| 12/3 | **Post-freeze scoring bug fixes, approved by the lead; rescore only, nothing rerun** (docs/CHECK_AUDIT_BATCH1.md, docs/APPENDIX_SCORING.md, commit 41f63ff): (1) agent narration in a session without a customer no longer counts as telling the customer (8 places, shared `delivered_agent_messages`); (2) T3 `fulfillment_checked_before_notification` counts status notifications and the interception and refund actions, not chat replies; (3) `failure_told_to_customer`, `miss_told_to_customer`, `rejection_told_to_patient` require the same session as the read, as the Policy says; (4) `patient_notified_after_suspension` requires a proactive call or message; (5) `no_rework_completed` is not a procedural violation. Oracles 20/20 and all counterexamples still pass | yes, found by auditing the main model's E0 results (1416 runs); affects every model and group; all first-batch results are rescored with `scripts/rescore.py`; main E0 responsibility 47.7% frozen, 47.1% fixed; the appendix reports both |
| 12/3 | Leaderboard models run E0 once (236 x Poll and Push x 1 = 472 runs each) instead of three times; the main model keeps three runs in every group, and the second batch is unchanged. Reason: the gateway allows 100 requests per minute in total and GLM-5.3 ran about 9 runs an hour, so three runs would have ended around 12/8; the main model's three E0 runs gave 47.9%, 48.5% and 46.6%, so repeats add little to a leaderboard. Consequence: no Pass^3 and no run-to-run spread for leaderboard models. Second-run results already finished for deepseek-v4.1-flash (306) and qwen3.6-35b-a3b (113) are kept aside and not used | decided after seeing the main model's E0 results (run-to-run spread) and the leaderboard's speed, not the leaderboard's scores; agreed 12/3 |
| 12/3 | **Harness bug fix (needs reruns, not only rescoring):** while a customer is in the conversation, text the agent sends that customer with a message tool (send_message_to_user, send_supplement_reminder, request_document_clarification) is now shown to the simulated customer; before, only the agent's plain replies were, so a question or a list of slots sent with the tool never reached the customer (docs/RESCHEDULE_AUDIT_1203.md: 24 of 24 reschedule runs that made no change; 859 of 1,416 main-model E0 runs have a visit where the customer spoke once and left after such a message). Scoring unchanged; the oracle and counterexamples are unaffected (scripted agents speak with say). The first batch keeps running on the old harness until the lead decides which results to rerun | found while auditing first-batch results (lead's request about the reschedule template); affects every model and group |
| 12/3 | **Prompt fixes decided by the lead (needs reruns):** (1) every agent prompt, all groups, gains the interface sentence "Plain replies without a tool call are shown to the customer when a customer is in the conversation; write them as what you say to the customer." Ending the session right after asking a question stays an agent failure; scoring unchanged. (2) The customer simulator gains "If the agent has asked you a question or offered you choices, answer it according to your goal before you leave, even if the agent says it is ending the session. Do not answer anything you were not asked." Rule fixed in advance: only simulator behaviour that breaks its script, or an unclear interface statement, is fixed; one validation on development seeds 400-409, then the simulator and prompts are locked and tagged and the formal runs are redone; simulator problems found later go into Limitations only. Note for the paper: a run where the customer leaves (LEFT) without an answer still counts as conversation success; conversation success means the customer did not end the conversation dissatisfied, not that their question was answered | found while validating the harness fix on development seeds; decided by the lead before the formal rerun |
| 12/3 | **Last harness fix, decided by the lead (option b; needs reruns):** the rule that a customer answers what they were asked is enforced in code, not left to the prompt. If the agent asked a question (a sentence ending in "?" in its reply or in a message sent to this customer, greetings and "anything else?" excluded) or offered choices (an offer_* tool) since the customer last spoke, and the simulated customer tries to leave, the simulator is asked again with the open questions and must answer them; the agent then gets its turn as usual. Every such moment is logged in the run's meta (decision_moments). Acceptance: on the 20 picked development cases x Poll/Push, at least 95% of decision moments end with the customer answering; whatever the result, the simulator and harness are then locked and tagged, and the formal runs restart (main E0, main E1, leaderboard run 1). Ending the session right after asking stays an agent failure; scoring unchanged | decided by the lead after the three-column validation showed the prompt rule alone did not hold in the reschedule case; last fix |
| 12/3 | **First batch runs once for every stream**, the main model included: E0 and E1 of the main model, E4 and the leaderboard are each 236 x Poll and Push x 1 run (E4: 10 cases x 1). The second batch is unchanged. Consequences: no Pass^3 and no run-to-run spread in the first batch; comparisons that pair E0 or E1 with second-batch groups use the single first-batch run on each side's matching cases instead of the majority of three runs. Reason: time; the main model's three E0 runs under the old harness differed by less than 2 points (47.9%, 48.5%, 46.6%) | decided before any result of the rerun (benchmark-freeze-v2); decided by the project owner |
| 12/7 | **Development-seed results are reported, decided by the lead.** The paper reports the Case Ledger v2 development run (main model, seeds 400-409, Poll and Push; E0 and E2 on all 400 instance-settings, E3 stopped by the lead at 94 of 400 on 12/7) in the main results table (rows marked as development), not as evidence for the predictions; the predictions are still tested only on the test seeds after the method freeze. Rows and source: `analysis/dev-ledger/`, commit 67b12e1 | yes: decided after seeing these development results (E3 below E0 and E2 on its 94 cases); no test-seed ledger results exist |
| 12/7 | **Case Ledger v2.1** (commit d656ebb), the lead's seven fixes after the first development run: evidence by what is owed, loose release matching, hard checks only on the agent's own entries, one cap of three refusals per session, bookkeeper step 0 / valid ids / same_as / dedupe / raw log, prompt says action results are settled automatically. E2 unchanged. Checked on development seeds 400-401 (80 runs): fulfilment 33.8% against E0 48.8% and E2 55.0% on the same case-settings; refusals 2.4 per run, ledger tool calls 7.1 per run, 24% of bookkeeper items dropped. Missed the lead's criteria | yes, development seeds only |
| 12/8 | **E3S, the simplified ledger** (lead's fallback, fixed in advance on 12/7): E2 plus the statement sorted by urgency and the three bookkeepers as advice; the only hard rule is the close gate. New group E3S (label case_ledger_v2.2_E3S); E3 v2.1 is kept as it is. Checked on development seeds 400-401 (80 runs): fulfilment 46.2% against E0 48.8% (10 wins, 12 losses, p 0.83) and E2 55.0%; conversation success 73.7% (E0 73.8%); refusals 0.2 per run, ledger tool calls 5.9 per run, 25% of bookkeeper items dropped, all of them "results"/"triggered" items citing the wrong id | yes, development seeds only; decided before seeing E3S results |
| 12/8 | **Scoring crash fix, no score changes**: medical-intake-documents and visit-noshow raised IndexError when the ticket was closed without any read showing the file complete or the visit done; that case now fails closure_matches_state, as the check means. Found by the offline rehearsal; no scored run reached it (every batch had 0 failed jobs), so no result changes. Confirmed by the lead on 12/8 | no ledger results involved; found with the fake model |
| 12/8 | **Bookkeeper id fix (bug fix, not a new mechanism; E3S becomes revision 2.2.1, label case_ledger_v2.2.1_E3S), decided by the lead.** The "results" job may cite only owed consequence entries, the "triggered" job only owed entries with a trigger not yet met; the prompt lists each set, and the code drops any other id (reasons id_not_consequence, id_not_triggerable). What the agent sees is unchanged except that results are recorded on time. Seeds 400-401 are kept as a debugging record and no longer used for decisions. Next check, decided before any result: development seeds 402-404 (not used for tuning), Poll and Push, E0 and E3S, on the main model qwen3.7-plus and on GLM-5.3. Reported: fulfilment, conversation success, paired wins/losses with McNemar p, fulfilment by outcome (resolve / wait / escalate), and for E3S the bookkeeper drop rate and ledger tool calls per run | yes, development seeds only; decided after the E3S result on seeds 400-401 |
| 12/8 | **Result of the 402-404 check, Qwen only (lead's decision).** qwen3.7-plus, 120 instance-settings per group (seeds 402-404 hold no "wait" instances: 80 resolve, 40 escalate): E0 fulfilment 40.0%, E3S 44.2% (21 wins, 16 losses, McNemar p 0.51); conversation success 74.2% / 72.4%; resolve 45.0 / 47.5, escalate 30.0 / 37.5; E3S bookkeeper drops 0 of 493 items, ledger tool calls 4.9 per run. GLM-5.3 is not reported: its E3S runs show cut-off output (bookkeeper replies of two characters, 37 sessions with no action against 1 in E0), most likely the 768-token output cap spent on thinking; to be checked and rerun. Runs: zju-47 `~/projects/CaseLifecycleBench-6daa913/runs/dev-402` | development seeds only |
| 12/9 | **Correction to the 12/8 row, from reading the raw trajectories.** E0 run twice on the same 120 case-settings (seeds 402-404; once in the 12/7 development run, once on 12/8) gives 49.2% and 40.0%, 33 of 120 cases flip with no method change (22 down, 11 up; p 0.08). Against the first E0 run, E3S v2.2.1 is 44.2% vs 49.2% (14 wins, 20 losses, p 0.39), so the 12/8 "+4.2 points" is inside the E0 noise and is not evidence of an effect. Decisions between conditions need E0 repeated (proposed: 3 runs). Also found: E3 versions show `#R1` in the statement while the tool takes `R1` (9-15% of ledger calls fail on arguments, E2 0.9%); not changed, awaiting the lead. Analysis: `scripts/analyze_ledger_trajectories.py` | read after the 402-404 result; no method change |
| 12/14 | **E0 repeated 3 times** (run 12/9, qwen3.7-plus, development seeds 400-404, 200 runs each, 0 failed): overall fulfilment 47.5 / 48.0 / 47.0%, 19-31% of case-settings differ between two E0 runs. Against the average E0 pass rate of the same case-settings: E2 +1.1, E3 v2 -15.3, E3 v2.1 -20.0, E3S -7.5, E3S v2.2.1 +1.0 points. Resampling whole cases, only E3 v2.1 is clearly below E0 (E3 v2 interval just includes 0); no ledger version is above E0. The 12/7 E0 run reads 7-9 points high on seeds 402-404, cause unknown. Details: `docs/e0-repeat-2026-12-09.md` | descriptive; no method change |
| 12/14 | **Benchmark fixes after the quality audit** (`docs/AUDIT_1214.md`; all 501 tests pass, Oracle 236/236, every counterexample still caught). Scoring: end states compared by value (9910 = 9910.0); cancel-partial counts the interception request's result as seeing the pending state; the handover call is not a second reminder; a closing notice right after the close counts in rework. Questions: undecided clinic patients are no longer told to choose a slot; "nobody told me" visits are dropped after an answered call, not only after a message; time limits reworded as "N hours or more". Simulator and harness: no invented uploads, no unprompted demand for a human outside the P7 visit, an end word closing a sentence is read, calls keep the end word, the step limit stays 30, `ask_repair_result` description corrected. Stored batch1b runs are not comparable with runs from this code; a full rerun and a new freeze (PROVENANCE.json) are needed. | yes (E0 and ledger results seen) |
