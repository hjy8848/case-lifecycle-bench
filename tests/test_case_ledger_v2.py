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


if __name__ == "__main__":
    unittest.main()
