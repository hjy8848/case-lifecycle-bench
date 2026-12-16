import json, collections
rows = [json.loads(l) for l in open("analysis/a9/failure_cases.jsonl", encoding="utf-8") if l.strip()]
name = {"M": "real model failure", "B": "benchmark/harness defect", "S": "simulator problem", "U": "cannot determine"}
tp = collections.Counter(r["primary"] for r in rows)
cg = collections.Counter(r["cg"] for r in rows)
mech = collections.Counter(m for r in rows if r["cg"] == "yes" for m in r["mech"])
out = []
w = out.append
w("# A9 failure analysis: all 85 failed runs read one by one (12/15)\n")
w("Status: analysis only. No benchmark file was changed. Not pushed (the lead said not to push the report yet).\n")
w("Source: `runs/a9_zju/E0/*.json` (297 finished runs of dev seeds 400-406 and part of 407; model `dashscope/qwen3.7-plus` for agent and customer). "
  "85 of them fail the main score. For every one the raw trajectory was read (tool calls with arguments and results, agent text, customer replies, world events), "
  "plus the Policy text and the scorer code that produced the failing check. Per-case records: `analysis/a9/failure_cases.jsonl`; this file is generated from it.\n")
w("## 1. Result\n")
w("| Primary cause | Cases | Meaning |\n|---|---:|---|")
w(f"| M real model failure | {tp['M']} | The Policy states the right behaviour (or the world shows it) and the agent did something else |")
w(f"| B benchmark / harness defect | {tp['B']} | The failure comes from the harness, the scorer, the Policy text, or the world |")
w(f"| S simulator problem | {tp['S']} | The simulated customer said something the visit script does not contain and that changed the outcome |")
w(f"| U cannot determine | {tp['U']} | The record does not allow a decision |")
w(f"| total | {len(rows)} | |\n")
anyB = sum(1 for r in rows if r["primary"] == "B" or "B" in r["secondary"])
anyS = sum(1 for r in rows if r["primary"] == "S" or "S" in r["secondary"])
w(f"One case can have several causes. Counted as any cause (primary or contributing): model {sum(1 for r in rows if r['primary']=='M' or 'M' in r['secondary'])}, benchmark/harness {anyB}, simulator {anyS}. "
  "Most 'B' contributions are weak (a Policy sentence that is silent on one point); the hard defects are listed in section 2.\n")
w("Of the 70 'M' cases, nearly all fail on a check that the agent broke independently of any defect. "
  "Even if every defect in section 2 were repaired, about 70 of the 85 runs would still fail. The pass rate would rise by a few points, not by tens.\n")
w("## 2. Defects found (not yet repaired)\n")
w("| # | Defect | Where | Cases it decides | Cases it touches | Evidence |\n|---|---|---|---|---|---|")
w("| D1 | Agent reply is cut at `max_tokens=768`. The model writes its reasoning into visible text; if the cut falls before the tool call, the session ends as if the agent had finished | `model_agent.py:213` | 3 runs where it alone decides a check (clinic 403-poll, claim-documents 405-poll, renewal 403-poll); in 3 more it removed an action but another failure also exists | 17 failed runs (8 with an effect on the failing checks); 33 truncated session ends in all 297 runs (16 in passing runs) | messages end mid-sentence, e.g. clinic 403-poll seq 82 '...tell the patient in the same' |")
w("| D2 | The customer's answer is lost when the agent asks a question in a chat visit and then calls `end_session`: that path returns before the simulated customer is asked | `model_agent.py` ~541 | 4 (reschedule resolved 400-poll, 400-push, 404-push, 406-push) | 14 failed runs, 26 of 340 visit sessions in total (12 in passing runs) | `decision_moments` empty, no user message after the fee question |")
w("| D3 | `patient_notified_after_suspension` is true only for an outbound attempt or `send_message_to_user`; telling the patient in the chat they started does not count | `medical_clinic_cancel.py:495` | 1 (clinic resolved 400-poll) | 4 (400-poll, 404-poll, 406-poll, wait 405-poll) | 400-poll seq 36-46: cancellation told in chat, rebooked, closed; the check fails |")
w("| D4 | `mismatch_raised_with_customer` requires a `request_document_clarification` call; a plain-text question that the customer answered does not count | `claim_documents.py:541` | 0 alone (also truncated) | 1 (claim-documents wait 405-poll) | decision_moments show the ask and the reply |")
w("| D5 | Retail Policies have no sentence for a customer who asks to be escalated; the simulator sometimes asks anyway although its own prompt forbids it, and the scorer then marks the handover as wrong | retail Policy text; simulator reply | 3 (refund-timeout wait 401-poll/push, cross-channel 406-poll) | 3 more as a contributing cause (cross-channel 400-push, 402-push, refund-silent 405-push) | 'I want you to escalate this ... I leave it to support' while VD goal contains no escalation |")
w("| D6 | noshow world books only the scripted slot and rejects a fallback slot; a late follow-up after the first window began then has no valid path. Also one offer per contact | `visit_noshow.py` ~291-317 | 2 (noshow resolved 404-poll, wait 401-poll) | 2 | `slot_not_confirmed` after a correct offer |")
w("| D7 | credit-quote-change 'complain' persona literally says not to accept the terms and that they were misled, which collides with the withdraw rule | persona text | 1 (escalate 403-push) | 1 | `no_rejection` |")
w("| D8 | credit-delinquency fixture leaves `amount_overdue` and promise state unchanged after a posted payment, so the agent sees 'still overdue' | `credit_delinquency.py` fixture | 0 alone | 1 | 404-poll: posted but overdue 837.38 |")
w("| D9 | Policy never says an unanswered attempt counts toward the 24-hour contact limit | credit-quote-change Policy | 0 alone | 4 | rolling_attempt_limit after a no_answer |")
w("| D10 | Policies say when a ticket may be closed, never that a resolved case must be closed, but `closure_matches_state` demands it | all templates | 0 alone | 1 (refund-timeout 400-poll) | note 'no further action required', ticket left open |")
w("| D11 | Policy is silent about a patient who volunteers a choice before the options are due; the world blocks `record_patient_choice` and the scorer counts it | intake Policy | 0 alone | 2 (intake wait 405-poll/push) | `options_not_due` |\n")
w("## 3. Systematic model failures (the 70 'M' cases)\n")
w("| Pattern | Where it occurs | Policy states it? |\n|---|---|---|")
pats = [
 ("Closed the ticket before telling the patient/customer, or without any notice", "medical-intake, medical-referral, claim-documents, field-service-noshow", "Yes: 'Close the ticket only after ... the customer has been told'"),
 ("Closed the ticket early (before the case was settled), then had to reopen or lost the case", "medical-clinic-suspended, field-service-reschedule", "Yes: close only after confirmed new slot / state"),
 ("Retried a contact or a reminder inside the 24h window or before the allowed time (blocked call)", "insurance-damage-revision, insurance-renewal, credit-quote-change, medical-intake", "Yes (24 hours rule; reminder times); quote-change only implicitly (D9)"),
 ("Did not tell the customer in the session that found the change", "credit-disbursement, medical-preauth", "Yes: 'when a read shows a change the customer must hear about, tell them in that same session'"),
 ("Left no pending follow-up at the end, or forgot the deadline-window wake", "renewal, clinic, intake, claim", "Yes: 'leave one pending follow-up'; time arithmetic is left to the agent"),
 ("Escalated without the stated condition, then dropped its own duties", "claim-documents, clinic, cross-channel-revisit, refund-silent-failure", "Yes for the conditions"),
 ("Dropped the '#' of an order id in follow-up sessions (not_found) and acted on the error", "cancel-partial-success (all 5)", "Tool behaviour: id is quoted correctly in the agent's own reasoning"),
 ("Copied a sensitive number into a note, or tried a blocked tool (consent before ask, dispatch before photos, offer tool skipped)", "medical-intake, insurance-damage-revision, field-service-rework, medical-referral", "Yes"),
 ("Opened a second ticket for the same issue", "refund-timeout-committed", "Yes: 'never open a second ticket for the same issue'"),
]
for p in pats:
    w(f"| {p[0]} | {p[1]} | {p[2]} |")
w("\nThe groupings above are for orientation only; the exact per-case record is in section 6.\n")
w("## 4. What the planned CaseGraph mechanisms could change\n")
w("Judgement per case from the trace: could a duty ledger (A), time calculation (T) or dependency propagation (D) have prevented the specific failing check? This is a reading, not a measurement; only a real B-line run can confirm it.\n")
w("| Judgement | Cases |\n|---|---:|")
w(f"| yes (the failing check would very likely be avoided) | {cg['yes']} |")
w(f"| maybe (helps but the agent could still err, or only one of several causes is covered) | {cg['maybe']} |")
w(f"| no (defect or simulator; not an agent failure) | {cg['no']} |")
w(f"\nMechanism behind the 'yes' judgements: A duty ledger / close-gate {mech['A']}, T time calculation {mech['T']}, D dependency {mech['D']} (a case can name two).\n")
w("Within 'M' cases: " + ", ".join(f"{k} {v}" for k, v in collections.Counter(r['cg'] for r in rows if r['primary'] == 'M').items()) + ".\n")
w("What CaseGraph would not fix: sensitive data copied into notes, the '#' id slip (only partly), simulator-driven escalation, and all benchmark/harness defects.\n")
w("## 5. Per-template counts\n")
tm = collections.defaultdict(list)
for r in rows: tm[r["case"].split("--")[0]].append(r)
w("| Template | Failed | M | B | S | U | CaseGraph yes / maybe / no |\n|---|---:|---:|---:|---:|---:|---|")
for t in sorted(tm):
    c = collections.Counter(r["primary"] for r in tm[t]); g = collections.Counter(r["cg"] for r in tm[t])
    w(f"| {t} | {len(tm[t])} | {c['M']} | {c['B']} | {c['S']} | {c['U']} | {g['yes']} / {g['maybe']} / {g['no']} |")
w("\n## 6. Every failed run\n")
w("Fields: what the agent did wrong; whether the Policy says the right behaviour; whether the scorer misjudged; whether the simulator affected it; root cause; CaseGraph. "
  "Seq numbers refer to `run.trajectory[].seq` in `runs/a9_zju/E0/<case>.json`.\n")
for t in sorted(tm):
    w(f"### {t}\n")
    for r in tm[t]:
        w(f"#### `{r['case']}` - primary {r['primary']} ({name[r['primary']]})" + (f", also {', '.join(r['secondary'])}" if r["secondary"] else ""))
        w(f"- What happened: {r['did']}")
        w(f"- Policy: {r['policy']}")
        w(f"- Scorer: {r['scorer']}")
        w(f"- Simulator: {r['sim']}")
        w(f"- Root cause: {r['cause']}")
        w(f"- CaseGraph: {r['cg']} - {r['cg_why']}" + (f" (mechanism {'/'.join(r['mech'])})" if r["mech"] else ""))
        if r.get("harness"): w(f"- Harness factor: {r['harness']}")
        w("")
w("## 7. Whether to repair the benchmark\n")
w("Not decided here. Facts for the decision:\n")
w("- D1 and D2 are harness behaviours that hide agent behaviour in both directions and also affect passing runs; they should be looked at first because they change what every later run means. Both can be repaired without touching any template or scorer (raise or remove the 768 cap with a note; give the customer the pending turn on `end_session` when a question is open). A repair changes the harness, so it must happen before the freeze and all A9 runs must be rerun.")
w("- D3, D4 are scorer checks that miss a real notification. Repair means widening what counts as 'told' to include replies in a customer-initiated chat. This lowers no standard; it removes a false failure.")
w("- D5-D7 need a decision by the lead: a Policy sentence for customer-requested escalation in retail, the noshow fallback slot, the persona text.")
w("- D8-D11 are weaker (Policy wording or fixture); some could stay as they are if the lead holds that the Policy is clear enough.")
w("- Nothing in the 70 'M' cases is a reason to change a task. They are real mistakes by a mid-size model against explicit Policy text.")
open("docs/A9_FAILURE_ANALYSIS_1215.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print(len(out), "lines")


