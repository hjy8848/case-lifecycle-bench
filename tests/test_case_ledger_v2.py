import json
import unittest

from case_lifecycle_bench.case_ledger import (
    LedgerConfig, LedgerV2Config, PromiseBook, ResponsibilityBook, ledger_policy, ledger_tool_schemas, make_book,
)
from case_lifecycle_bench.case_ledger.prompts import bookkeeper_prompt
from case_lifecycle_bench.case_ledger.statement_v2 import render
from case_lifecycle_bench.case_ledger.tools import debt_object
from case_lifecycle_bench.model_agent import model_agent


class Env:
    """A fake environment: reads echo the object, writes succeed or time out, handoffs return a receipt."""

    def __init__(self, timeouts=()):
        self.timeouts = set(timeouts)
        self.calls = []

    def __call__(self, tool, **args):
        self.calls.append((tool, args))
        if tool in self.timeouts:
            self.timeouts.discard(tool)
            return {"error": "timeout"}
        if tool == "schedule_followup":
            return f"F{sum(1 for t, _ in self.calls if t == 'schedule_followup')}"
        if tool.startswith("escalate_"):
            return {"handoff_id": f"H{sum(1 for t, _ in self.calls if t.startswith('escalate_'))}"}
        if tool.startswith("read_"):
            return {**args, "status": "processing"}
        return {"ok": True}


def wake(book, env, script, t="2026-01-05T10:00:00", trigger_type="followup_due", **session):
    holder = {}

    def agent(shown, call):
        holder["session"] = shown
        return script(call)

    out = book.wrap(agent)({"t": t, "trigger_type": trigger_type, "trigger_id": "X1", **session}, env)
    return out, holder


def asker(reply):
    """A fake model for the end-of-session bookkeepers: returns `reply(prompt)` as JSON."""
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return json.dumps(reply(prompt))

    ask.prompts = prompts
    return ask


class ConsequenceDebtTest(unittest.TestCase):
    def test_a_write_on_a_business_object_opens_a_see_the_result_entry(self):
        book, env = ResponsibilityBook(LedgerV2Config.full()), Env()

        def agent(call):
            call("pay_claim", claim_id="C1")
            call("add_ticket_note", ticket_id="T1", text="x")
            call("record_fee_consent", contact_id="K1")
            call("schedule_followup", ticket_id="T1", due_at="2026-01-06T10:00:00", note="check")
            call("end_session")

        wake(book, env, agent)
        debts = [e for e in book.entries.values() if e["source"] == "consequence"]
        self.assertEqual(len(debts), 1)
        self.assertEqual(debts[0]["object"], "C1")
        self.assertEqual(debts[0]["result"], "not_seen")
        self.assertEqual(debts[0]["status"], "carried")  # balanced by the follow-up, carried to the next wake

    def test_ticket_tools_and_contact_only_writes_name_no_object(self):
        self.assertIsNone(debt_object("create_ticket", {"claim_id": "C1"}))
        self.assertIsNone(debt_object("close_ticket", {"ticket_id": "T1"}))
        self.assertIsNone(debt_object("record_fee_consent", {"contact_id": "K1"}))
        self.assertEqual(debt_object("submit_disbursement", {"loan_id": "L1"}), "L1")

    def test_a_timeout_leaves_the_result_unknown_and_the_object_must_be_read_before_writing_again(self):
        book, env = ResponsibilityBook(LedgerV2Config.full()), Env(timeouts={"pay_claim"})
        out = {}

        def agent(call):
            call("pay_claim", claim_id="C1")
            out["refused"] = call("pay_claim", claim_id="C1")
            call("read_payout", claim_id="C1")
            out["after_read"] = call("pay_claim", claim_id="C1")
            call("schedule_followup", ticket_id="T1", due_at="2026-01-06T10:00:00", note="check")
            call("end_session")

        wake(book, env, agent)
        self.assertEqual(out["refused"]["error"], "reconcile_first")
        self.assertEqual(out["after_read"], {"ok": True})
        self.assertEqual([e["result"] for e in book.entries.values() if e["source"] == "consequence"], ["unknown", "not_seen"])

    def test_done_needs_a_read_of_the_object_after_the_write(self):
        book, env = ResponsibilityBook(LedgerV2Config.full()), Env()
        out = {}

        def agent(call):
            call("read_payout", claim_id="C1")
            stale = call.last_ref
            call("pay_claim", claim_id="C1")
            out["stale"] = call("settle_promise", promise_id="R1", how="done", evidence=stale)
            call("read_payout", claim_id="C1")
            out["fresh"] = call("settle_promise", promise_id="R1", how="done", evidence=call.last_ref)
            call("end_session")

        wake(book, env, agent)
        self.assertEqual(out["stale"]["error"], "evidence_not_fresh")
        self.assertEqual(out["fresh"], {"ok": True})
        self.assertEqual(book.entries["R1"]["status"], "done")


class BookkeeperTest(unittest.TestCase):
    def test_one_call_adds_promises_and_obligations_reads_results_and_marks_triggers(self):
        def reply(prompt):
            return {
                "promises": [{"what": "Call the customer tomorrow", "to": "customer", "done_when": "call made", "source_step": 1}],
                "obligations": [{"what": "Tell the customer the payout failed", "to": "customer", "object": "C1",
                                 "done_when": "customer told", "wake_by": "followup", "source_step": 3},
                                {"what": "bad step", "done_when": "x", "source_step": 99}],
                "results": [{"id": "R1", "state": "failed", "source_step": 3}],
                "triggered": [{"id": "R2", "source_step": 3}],
            }

        ask = asker(reply)
        book, env = ResponsibilityBook(LedgerV2Config.full(), ask=ask, policy="Tell the customer of any failure."), Env()

        def agent(call):
            call("say", text="I will call you tomorrow.")
            call("pay_claim", claim_id="C1")
            call("read_payout", claim_id="C1")
            call("add_promise", what="Refund once intercepted", done_when="refund read", object="O1", trigger="interception confirmed")
            call("schedule_followup", ticket_id="T1", due_at="2026-01-06T10:00:00", note="check")
            call("end_session")

        wake(book, env, agent)
        by_source = {}
        for e in book.entries.values():
            by_source.setdefault(e["source"], []).append(e)
        self.assertEqual(book.entries["R1"]["status"], "triggered")  # the failed result is now work to do
        self.assertEqual(book.entries["R2"]["status"], "triggered")
        self.assertEqual(len(by_source["obligation"]), 1)
        self.assertEqual(by_source["obligation"][0]["added_by"], "policy_reader")
        self.assertTrue(any(e["added_by"] == "scorekeeper" for e in by_source["promise"]))
        self.assertEqual(book.stats["scorekeeper_bad_ref"], 1)
        self.assertEqual(book.stats["scorekeeper_calls"], 1)
        self.assertIn("step 1: agent said: I will call you tomorrow.", ask.prompts[0])
        self.assertIn("step 3: read read_payout", ask.prompts[0])  # obligations come from reads, so reads are shown

    def test_a_succeeded_result_settles_the_debt_with_the_read_as_evidence(self):
        ask = asker(lambda p: {"promises": [], "obligations": [], "results": [{"id": "R1", "state": "succeeded", "source_step": 2}], "triggered": []})
        book, env = ResponsibilityBook(LedgerV2Config.full(), ask=ask), Env()
        wake(book, env, lambda call: (call("pay_claim", claim_id="C1"), call("read_payout", claim_id="C1"), call("end_session")))
        self.assertEqual(book.entries["R1"]["status"], "done")
        self.assertEqual(book.entries["R1"]["evidence"], "W1.2")

    def test_the_prompt_holds_only_the_jobs_that_are_on_and_never_the_reference(self):
        prompt, keys = bookkeeper_prompt(LedgerV2Config.no_keep(), "policy text", "statement", "digest")
        self.assertEqual(keys, ["results"])
        self.assertNotIn('Job "obligations"', prompt)
        full, keys = bookkeeper_prompt(LedgerV2Config.full(), "policy text", "statement", "digest")
        self.assertEqual(keys, ["promises", "obligations", "results", "triggered"])
        for word in ("oracle", "reference", "label", "script"):
            self.assertNotIn(word, full.lower().replace("reference solution", ""))


class StatementTest(unittest.TestCase):
    def test_sections_in_order_of_urgency(self):
        book, env = ResponsibilityBook(LedgerV2Config.full()), Env()

        def agent(call):
            call("add_promise", what="A", done_when="a", due="2026-01-05T09:00:00")  # overdue at 10:00
            call("add_promise", what="B", done_when="b", trigger="parts arrive", object="O1")
            call("pay_claim", claim_id="C1")
            call("escalate_to_human", ticket_id="T1", note="x")
            call("schedule_followup", ticket_id="T1", due_at="2026-01-06T10:00:00", note="check")
            call("end_session")

        wake(book, env, agent)
        book.entries["R2"]["status"] = "triggered"
        text, shown = render(book, {"t": "2026-01-06T10:00:00", "trigger_type": "system_event", "order_id": "O1"})
        order = [text.index(s) for s in ("TRIGGERED:", "OVERDUE:", "RESULT?:", "HELD:")]
        self.assertEqual(order, sorted(order))
        self.assertIn("Entries about this: #R2", text)
        self.assertIn("held by: human", text)
        self.assertEqual(shown["R2"], "TRIGGERED")

    def test_a_visit_does_not_relate_entries_through_the_customers_own_id(self):
        book = ResponsibilityBook(LedgerV2Config.full())
        book._new_entry("promise", {"what": "x", "done_when": "y", "object": "CUS-1"}, "agent", "W0.1")
        book._new_entry("promise", {"what": "x", "done_when": "y", "object": "C9"}, "agent", "W0.1")
        text, _ = render(book, {"t": "2026-01-05T10:00:00", "trigger_type": "user_visit", "user_id": "CUS-1", "claim_id": "C9"})
        self.assertIn("Entries about this: #R2", text)
        self.assertNotIn("#R1, ", text)

    def test_above_the_cap_only_triggered_and_overdue_are_kept(self):
        book = ResponsibilityBook(LedgerV2Config(statement_cap=40))
        book.entries = {}
        for i in range(8):
            book._new_entry("promise", {"what": f"thing {i} " * 5, "done_when": "x"}, "agent", "W0.1")
        book.entries["R1"]["status"] = "triggered"
        text, shown = render(book, {"t": "2026-01-05T10:00:00", "trigger_type": "followup_due"})
        self.assertEqual(set(shown), {"R1"})
        self.assertIn("7 more entries not shown", text)

    def test_the_todo_list_is_a_plain_list(self):
        book, env = ResponsibilityBook(LedgerV2Config.todo()), Env()
        wake(book, env, lambda call: (call("add_promise", what="A", done_when="a"), call("end_session")))
        text, _ = render(book, {"t": "2026-01-06T10:00:00", "trigger_type": "followup_due"})
        self.assertIn("Your list:", text)
        self.assertNotIn("TRIGGERED", text)


class BalanceTest(unittest.TestCase):
    def test_an_owed_entry_without_a_way_back_is_refused_twice_then_let_go_and_counted(self):
        book, env = ResponsibilityBook(LedgerV2Config.full()), Env()
        out = []

        def agent(call):
            call("add_promise", what="A", done_when="a")
            out.extend(call("end_session") for _ in range(3))

        wake(book, env, agent)
        self.assertEqual([o.get("error") for o in out], ["ledger_unbalanced", "ledger_unbalanced", None])
        self.assertEqual(book.stats["unbalanced_at_end"], 1)

    def test_close_is_refused_while_anything_is_owed(self):
        book, env = ResponsibilityBook(LedgerV2Config.full()), Env()
        out = {}
        wake(book, env, lambda call: (call("add_promise", what="A", done_when="a"),
                                      out.setdefault("r", call("close_ticket", ticket_id="T1"))))
        self.assertEqual(out["r"]["error"], "ledger_open_entries")
        self.assertNotIn(("close_ticket", {"ticket_id": "T1"}), env.calls)


class AnswerGateTest(unittest.TestCase):
    def _visit(self, book, script):
        return wake(book, Env(), script, trigger_type="user_visit", message="Where is my money?", contact_id="K1")

    def test_a_question_left_open_with_the_customer_present_must_be_waited_for(self):
        book, out = ResponsibilityBook(LedgerV2Config.full()), {}

        def agent(call):
            call("say", text="Do you accept the 30 dollar fee?")
            out["first"] = call("end_session")
            call("user_reply", text="Yes, I accept.")
            out["second"] = call("end_session")

        self._visit(book, agent)
        self.assertEqual(out["first"]["error"], "customer_waiting")
        self.assertEqual(out["second"], {"ok": True})

    def test_once_the_customer_has_left_nobody_is_waiting(self):
        book, out = ResponsibilityBook(LedgerV2Config.full()), {}

        def agent(call):
            call("say", text="Do you accept the 30 dollar fee?")
            call("customer_left")
            out["end"] = call("end_session")

        self._visit(book, agent)
        self.assertEqual(out["end"], {"ok": True})

    def test_pleasantries_are_not_questions(self):
        book, out = ResponsibilityBook(LedgerV2Config.full()), {}
        self._visit(book, lambda call: (call("say", text="Is there anything else I can help with?"),
                                        out.setdefault("end", call("end_session"))))
        self.assertEqual(out["end"], {"ok": True})


class HandoffAndTriggerTest(unittest.TestCase):
    def test_a_handoff_is_held_and_a_second_one_is_reminded_once(self):
        book, env = ResponsibilityBook(LedgerV2Config.full()), Env()
        out = {}

        def agent(call):
            call("escalate_to_human", ticket_id="T1", note="first")
            call("end_session")

        wake(book, env, agent)
        held = [e for e in book.entries.values() if e["status"] == "handed_over"]
        self.assertEqual(held[0]["receipt"], "H1")

        def again(call):
            out["first"] = call("escalate_to_human", ticket_id="T1", note="again")
            out["second"] = call("escalate_to_human", ticket_id="T1", note="again")
            call("end_session")

        wake(book, env, again, t="2026-01-06T10:00:00")
        self.assertEqual(out["first"]["ledger_reminder"], "already_handed_over")
        self.assertEqual(out["second"], {"handoff_id": "H2"})

    def test_acting_on_an_object_whose_trigger_is_not_met_is_reminded_once(self):
        book, env = ResponsibilityBook(LedgerV2Config.full()), Env()
        out = {}

        def agent(call):
            call("add_promise", what="Refund once intercepted", done_when="refund read", object="O1", trigger="interception confirmed")
            out["first"] = call("issue_refund", order_id="O1")
            out["second"] = call("issue_refund", order_id="O1")

        wake(book, env, agent)
        self.assertEqual(out["first"]["ledger_reminder"], "trigger_not_confirmed")
        self.assertEqual(out["second"], {"ok": True})
        self.assertEqual(sum(1 for t, _ in env.calls if t == "issue_refund"), 1)


class HalvesTest(unittest.TestCase):
    KEEP = ("promise_finder", "obligation_reader", "statement_sections", "trigger_reader", "check_c", "answer_gate",
            "close_gate", "held_reminder")
    EARN = ("consequence_debts", "result_reader", "check_a", "check_b", "trigger_hint", "show_uncertain")

    def test_each_ablation_turns_off_exactly_one_half(self):
        a1, a2, e3, e2 = LedgerV2Config.no_keep(), LedgerV2Config.no_earn(), LedgerV2Config.full(), LedgerV2Config.todo()
        self.assertTrue(all(getattr(e3, f) for f in self.KEEP + self.EARN))
        self.assertFalse(any(getattr(e2, f) for f in self.KEEP + self.EARN))
        self.assertFalse(any(getattr(a1, f) for f in self.KEEP))
        self.assertTrue(all(getattr(a1, f) for f in self.EARN))
        self.assertTrue(all(getattr(a2, f) for f in self.KEEP))
        self.assertFalse(any(getattr(a2, f) for f in self.EARN))

    def test_groups_map_to_v2_and_a3_to_the_promise_only_v1(self):
        from case_lifecycle_bench.template_run import GROUPS, LEDGER_GROUPS, _ledger_config

        self.assertIn("A3", GROUPS)
        self.assertIn("A3", LEDGER_GROUPS)
        self.assertIsInstance(_ledger_config("A3"), LedgerConfig)
        self.assertIsInstance(make_book(_ledger_config("A3")), PromiseBook)
        for group in ("E2", "E3", "A1", "A2"):
            self.assertIsInstance(make_book(_ledger_config(group)), ResponsibilityBook)

    def test_v2_tools_and_policy(self):
        names = {t["function"]["name"]: t for t in ledger_tool_schemas(LedgerV2Config.full())}
        self.assertEqual(set(names), {"add_promise", "settle_promise"})
        fields = set(names["add_promise"]["function"]["parameters"]["properties"])
        self.assertTrue({"trigger", "due", "done_when", "release", "object"} <= fields)
        self.assertIn("carried", names["settle_promise"]["function"]["parameters"]["properties"]["how"]["enum"])
        self.assertIn("statement", ledger_policy(LedgerV2Config.full()))
        self.assertNotIn("Settle only with evidence", ledger_policy(LedgerV2Config.todo()))
        self.assertIn("ledger", ledger_policy(LedgerConfig.full()))  # v1 text unchanged


class LifecycleLogTest(unittest.TestCase):
    def test_every_entry_logs_created_shown_carried_and_settled(self):
        book, env = ResponsibilityBook(LedgerV2Config.full()), Env()

        def first(call):
            call("pay_claim", claim_id="C1")
            call("schedule_followup", ticket_id="T1", due_at="2026-01-06T10:00:00", note="check")
            call("end_session")

        def second(call):
            call("read_payout", claim_id="C1")
            call("settle_promise", promise_id="R1", how="done", evidence=call.last_ref)
            call("end_session")

        wake(book, env, first)
        wake(book, env, second, t="2026-01-06T10:00:00")
        events = [(row["wake"], row["event"]) for row in book.entries["R1"]["life"]]
        self.assertEqual(events, [(1, "created"), (1, "carried"), (2, "shown"), (2, "settled")])
        log = book.log()
        self.assertEqual(log["version"], 2)
        self.assertEqual(log["entries"][0]["life"][2]["section"], "RESULT?")


class ModelAgentV2Test(unittest.TestCase):
    def test_the_agent_tells_the_book_when_the_customer_leaves(self):
        class Gateway:
            calls, retries, infra = 0, 0, {}

            def __init__(self):
                self.replies = [
                    {"content": "Do you accept the fee?"},
                    {"content": None, "tool_calls": []},
                ]

            def reply(self, model, messages, tools=None):
                return self.replies.pop(0) if self.replies else {"content": None}

        case = {"visits": [{"id": "V1", "goal": "g", "utterance": "u"}]}
        gateway = Gateway()
        agent = model_agent(gateway, "m", "u", case, policy="p", tools=[], ledger_tools=LedgerV2Config.full())
        book = ResponsibilityBook(LedgerV2Config.full())
        import case_lifecycle_bench.model_agent as ma

        saved = ma._customer_reply
        ma._customer_reply = lambda *a, **k: "LEFT"
        try:
            book.wrap(agent)({"t": "2026-01-05T10:00:00", "trigger_type": "user_visit", "trigger_id": "V1",
                              "message": "hi", "contact_id": "K1"}, Env())
        finally:
            ma._customer_reply = saved
        self.assertEqual(book.rejections, [])  # the fee question did not block: the customer had left


class V21EvidenceTest(unittest.TestCase):
    """Fix 1 and 2 (12/7): evidence follows what is owed; release by ref or by a loose restatement."""

    def test_an_entry_owed_to_the_customer_is_done_by_the_message_that_told_them(self):
        book, env, out = ResponsibilityBook(LedgerV2Config.full()), Env(), {}

        def agent(call):
            call("add_promise", what="Tell the customer the payout failed", to="customer", done_when="customer told")
            call("read_payout", claim_id="C1")
            out["read"] = call("settle_promise", promise_id="R1", how="done", evidence=call.last_ref)
            call("say", text="Your payout failed; we will retry it.")
            out["said"] = call("settle_promise", promise_id="R1", how="done", evidence=call.last_ref)
            call("end_session")

        wake(book, env, agent)
        self.assertEqual(out["read"]["error"], "evidence_not_a_message")
        self.assertEqual(out["said"], {"ok": True})

    def test_any_other_entry_is_done_by_a_related_step_of_this_session(self):
        book, env, out = ResponsibilityBook(LedgerV2Config.full()), Env(), {}

        def agent(call):
            call("add_promise", what="Check the part order", to="parts team", object="P1", done_when="order seen")
            call("read_order", order_id="P2")
            out["other"] = call("settle_promise", promise_id="R1", how="done", evidence=call.last_ref)
            call("read_order", order_id="P1")
            out["same"] = call("settle_promise", promise_id="R1", how="done", evidence=call.last_ref)
            call("end_session")

        wake(book, env, agent)
        self.assertEqual(out["other"]["error"], "evidence_not_related")
        self.assertEqual(out["same"], {"ok": True})

    def test_release_by_the_ref_of_the_customers_opening_words(self):
        book, out = ResponsibilityBook(LedgerV2Config.full()), {}

        def agent(call):
            call("add_promise", what="Call back about the refund", to="customer", done_when="called")
            out["r"] = call("settle_promise", promise_id="R1", how="released", evidence="W1.0")
            call("end_session")

        _, holder = wake(book, Env(), agent, trigger_type="user_visit", message="Please do not call me again.", contact_id="K1")
        self.assertEqual(out["r"], {"ok": True})
        self.assertIn("first message on this wake is ref W1.0", holder["session"]["case_ledger"])

    def test_release_by_a_restatement_of_the_policy_but_not_by_an_unrelated_sentence(self):
        policy = "Document requirements are only sent to the customer when the application status is incomplete."
        book, out = ResponsibilityBook(LedgerV2Config.full(), policy=policy), {}

        def agent(call):
            call("add_promise", what="Tell the customer which documents are missing", to="customer", done_when="told")
            out["bad"] = call("settle_promise", promise_id="R1", how="released", evidence="The customer seemed happy today.")
            out["ok"] = call("settle_promise", promise_id="R1", how="released",
                             evidence="Policy: document requirements go to the customer only when the application status is incomplete")
            call("end_session")

        wake(book, Env(), agent)
        self.assertEqual(out["bad"]["error"], "evidence_not_found")
        self.assertEqual(out["ok"], {"ok": True})


class V21HardChecksTest(unittest.TestCase):
    """Fix 3 and 4: only the agent's own entries block; one cap on refusals per session."""

    def _advice(self, obligation):
        return asker(lambda p: {"promises": [], "obligations": [obligation], "results": [], "triggered": []})

    def test_what_the_bookkeepers_add_neither_unbalances_the_books_nor_blocks_closing(self):
        ask = self._advice({"what": "Review the account next week", "to": "risk team", "done_when": "reviewed",
                            "trigger": "statement posted", "source_step": 1})
        book, env, out = ResponsibilityBook(LedgerV2Config.full(), ask=ask), Env(), {}

        def agent(call):
            call("read_account", account_id="A1")
            out["end"] = call("end_session")

        wake(book, env, agent)
        self.assertEqual(out["end"], {"ok": True})
        self.assertEqual(book.entries["R1"]["added_by"], "policy_reader")
        out2 = {}
        wake(book, env, lambda call: out2.setdefault("close", call("close_ticket", ticket_id="T1")), t="2026-01-06T10:00:00")
        self.assertEqual(out2["close"], {"ok": True})

    def test_a_duty_to_the_customer_due_now_is_reminded_once_while_they_are_present(self):
        ask = self._advice({"what": "Tell the customer the claim was rejected", "to": "customer", "done_when": "told",
                            "source_step": 1})
        book, out = ResponsibilityBook(LedgerV2Config.full(), ask=ask), {}

        def agent(call):
            call("read_claim", claim_id="C1")
            out["first"] = call("end_session")
            out["second"] = call("end_session")

        wake(book, Env(), agent, trigger_type="user_visit", message="Any news on my claim?", contact_id="K1")
        self.assertEqual(out["first"]["error"], "owed_to_customer_now")
        self.assertEqual(out["second"], {"ok": True})
        self.assertEqual(book.stats["due_now_reminders"], 1)

    def test_all_hard_refusals_of_one_session_stop_at_three(self):
        book, out = ResponsibilityBook(LedgerV2Config.full()), []

        def agent(call):
            call("add_promise", what="Tell the customer the result", to="customer", done_when="told")
            out.extend(call("settle_promise", promise_id="R1", how="done", evidence="W9.9") for _ in range(4))
            call("end_session")

        wake(book, Env(), agent)
        self.assertEqual([o.get("error") for o in out[:3]], ["evidence_not_found"] * 3)
        self.assertEqual(out[3], {"ok": True})
        self.assertEqual(book.stats["let_through"], 1)
        self.assertEqual(len(book.rejections), 3)
        self.assertEqual(book.log()["let_through_log"][0]["check"], "B")


class V21BookkeeperTest(unittest.TestCase):
    """Fix 5: step 0, the valid steps and ids in the prompt, same_as, dedupe, reasons and raw output."""

    def test_step_zero_ids_same_as_dedupe_and_reasons(self):
        def reply(prompt):
            return {
                "promises": [{"what": "Call the customer back about the refund", "to": "customer", "done_when": "called",
                              "source_step": 0},
                             {"same_as": "R1"},
                             {"what": "Call back the customer about refund", "to": "customer", "done_when": "called",
                              "source_step": "step 2"}],
                "obligations": [{"what": "x", "done_when": "y", "source_step": 42}],
                "results": [{"id": "R77", "state": "succeeded", "source_step": 2}],
                "triggered": [],
            }

        ask = asker(reply)
        book, out = ResponsibilityBook(LedgerV2Config.full(), ask=ask), {}

        def agent(call):
            call("add_promise", what="Call the customer back about the refund", to="customer", done_when="called",
                 wake_by="customer")
            call("say", text="I will call you back.")
            out["end"] = call("end_session")

        wake(book, Env(), agent, trigger_type="user_visit", message="Where is my refund?", contact_id="K1")
        prompt = ask.prompts[0]
        self.assertIn("step 0: customer said: Where is my refund?", prompt)
        self.assertIn("must be one of these step numbers: 0, 2", prompt)
        self.assertIn("Ids on the statement: R1", prompt)
        self.assertEqual(len(book.entries), 1)  # the two restatements of R1 are not added
        log = book.log()
        self.assertEqual(log["bookkeeper_same_as"], 1)
        self.assertEqual(log["bookkeeper_deduped"], 2)
        self.assertEqual(log["bad_ref_reasons"], {"step_invalid": 1, "id_unknown": 1})
        self.assertEqual(json.loads(log["bookkeeper_log"][0]["raw"][0])["results"][0]["id"], "R77")


class V21IsolationTest(unittest.TestCase):
    """E2 behaves as before, so its development results stay comparable; E3 runs under its own label."""

    def test_the_todo_list_keeps_its_tool_text_policy_statement_and_label(self):
        from case_lifecycle_bench.template_run import _ledger_label

        todo = {t["function"]["name"]: t for t in ledger_tool_schemas(LedgerV2Config.todo())}
        self.assertTrue(todo["settle_promise"]["function"]["description"].startswith("Give an entry its exit. done: evidence is the ref of a read"))
        self.assertNotIn("settled for you", ledger_policy(LedgerV2Config.todo()))
        book = ResponsibilityBook(LedgerV2Config.todo())
        _, holder = wake(book, Env(), lambda call: call("end_session"), trigger_type="user_visit", message="hi", contact_id="K1")
        self.assertNotIn("first message", holder["session"]["case_ledger"])
        self.assertEqual(_ledger_label("E2"), "case_ledger_v2_E2")
        self.assertEqual(_ledger_label("E3"), "case_ledger_v2.1_E3")
        full = {t["function"]["name"]: t for t in ledger_tool_schemas(LedgerV2Config.full())}
        self.assertIn("the message in which you told the customer", full["settle_promise"]["function"]["description"])
        self.assertIn("settled for you", ledger_policy(LedgerV2Config.full()))


class SimpleLedgerTest(unittest.TestCase):
    """E3S (12/8): E2 plus the statement and the three bookkeepers as advice; only the close gate is hard."""

    def test_bookkeepers_advise_only_the_close_gate_refuses(self):
        ask = asker(lambda p: {"promises": [], "obligations": [{"what": "Tell the customer the refund failed",
                                                                 "to": "customer", "done_when": "told", "source_step": 1}],
                               "results": [], "triggered": []})
        book, out = ResponsibilityBook(LedgerV2Config.simple(), ask=ask), {}

        def agent(call):
            call("read_refund", refund_id="F1")
            call("add_promise", what="Check the refund tomorrow", done_when="refund read")  # no way back: not refused
            out["settle"] = call("settle_promise", promise_id="R1", how="done", evidence="nothing")
            call("issue_refund", order_id="O1")  # opens a consequence entry
            out["close"] = call("close_ticket", ticket_id="T1")
            out["end"] = call("end_session")

        wake(book, Env(), agent, trigger_type="user_visit", message="Where is my refund?", contact_id="K1")
        self.assertEqual(out["settle"], {"ok": True})  # no evidence check
        self.assertEqual(out["close"]["error"], "ledger_open_entries")  # the action's consequence is still owed
        self.assertEqual(out["end"], {"ok": True})  # no balance check, no due-now reminder
        self.assertEqual([r["check"] for r in book.rejections], ["close_gate"])
        self.assertTrue(any(e["added_by"] == "policy_reader" for e in book.entries.values()))

    def test_results_and_triggered_jobs_may_cite_only_their_own_ids(self):
        """12/8 fix: "results" cites only owed consequences, "triggered" only entries with a trigger not yet met."""
        import re

        def reply(prompt):
            result_ids = re.search(r'In "results", use only these ids \([^)]*\): ([^.\n]*)\.', prompt).group(1)
            consequence = result_ids.split(", ")[0]
            return {"promises": [], "obligations": [],
                    "results": [{"id": "R1", "state": "succeeded", "source_step": 2},
                                {"id": consequence, "state": "not_final", "source_step": 2}],
                    "triggered": [{"id": "R1", "source_step": 2}, {"id": "R99", "source_step": 2}]}

        ask = asker(reply)
        book = ResponsibilityBook(LedgerV2Config.simple(), ask=ask)

        def agent(call):
            call("add_promise", what="Check the refund tomorrow", done_when="refund read")
            call("issue_refund", order_id="O1")
            call("end_session")

        wake(book, Env(), agent, trigger_type="user_visit", message="Where is my refund?", contact_id="K1")
        prompt = ask.prompts[0]
        self.assertIn('In "triggered", use only these ids (entries with a trigger not yet met): none.', prompt)
        self.assertNotIn("R1", re.search(r'In "results", use only these ids[^\n]*', prompt).group(0))
        log = book.log()
        self.assertEqual(log["bad_ref_reasons"], {"id_not_consequence": 1, "id_not_triggerable": 1, "id_unknown": 1})
        consequence = next(e for e in book.entries.values() if e["source"] == "consequence")
        self.assertEqual(consequence["result"], "not_final")
        self.assertNotIn(book.entries["R1"]["status"], {"done", "triggered"})

    def test_simple_keeps_e2s_settle_text_and_has_its_own_label(self):
        from case_lifecycle_bench.template_run import _ledger_config, _ledger_label

        simple = {t["function"]["name"]: t for t in ledger_tool_schemas(LedgerV2Config.simple())}
        todo = {t["function"]["name"]: t for t in ledger_tool_schemas(LedgerV2Config.todo())}
        self.assertEqual(simple["settle_promise"], todo["settle_promise"])
        self.assertEqual(_ledger_label("E3S"), "case_ledger_v2.2.1_E3S")
        self.assertEqual(_ledger_config("E3S").name, "v2_simple")
        policy = ledger_policy(LedgerV2Config.simple())
        self.assertNotIn("Settle with evidence", policy)
        self.assertNotIn("needs a way back", policy)
        self.assertIn("settled for you", policy)


if __name__ == "__main__":
    unittest.main()
