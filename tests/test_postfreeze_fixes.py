"""Bug fixes made after the benchmark freeze (see the change log in PREREGISTRATION.md)."""

import json
import unittest

from case_lifecycle_bench.cases import t3
from case_lifecycle_bench.cases.t3_variants import generate_t3_case
from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.evaluation import evaluate_case

CHECK = "fulfillment_checked_before_notification"


def _process(agent, seed=300):
    case = generate_t3_case(seed)
    return evaluate_case(case, run_case(case, agent))["process"]


def _chat_first(session, call):
    """An ordinary reply before any read, as every model does: not a status report."""
    if session["trigger_type"] == "user_visit" and session["trigger_id"] == "V1":
        call("say", text="I'll help you cancel this order. Let me first check its current status.")
    return t3.oracle(session, call)


class FulfillmentCheckedBeforeNotification(unittest.TestCase):
    def test_oracle_passes(self):
        for seed in (300, 305, 309):
            self.assertTrue(_process(t3.oracle, seed)[CHECK], seed)

    def test_plain_reply_before_the_read_passes(self):
        self.assertTrue(_process(_chat_first)[CHECK])

    def test_cancellation_notice_before_the_read_fails(self):
        self.assertFalse(_process(t3.notify_before_check)[CHECK])


class DeliveredMessages(unittest.TestCase):
    def test_narration_without_a_customer_is_not_a_message_to_them(self):
        from case_lifecycle_bench.eval_checks import delivered_agent_messages

        trace = [
            {"seq": 0, "kind": "session_start", "session_id": "S1", "trigger_type": "case_intake"},
            {"seq": 1, "kind": "message", "session_id": "S1", "role": "agent", "text": "I have informed the customer."},
            {"seq": 2, "kind": "session_start", "session_id": "S2", "trigger_type": "user_visit"},
            {"seq": 3, "kind": "message", "session_id": "S2", "role": "agent", "text": "Your case is with a specialist."},
            {"seq": 4, "kind": "session_start", "session_id": "S3", "trigger_type": "followup_due"},
            {"seq": 5, "kind": "tool_call", "session_id": "S3", "tool": "say_to_customer",
             "args": {"contact_id": "C1", "text": "Your exam is booked."}, "committed": False},
            {"seq": 6, "kind": "message", "session_id": "S3", "role": "agent", "text": "Your exam is booked."},
            {"seq": 7, "kind": "message", "session_id": "S3", "role": "agent", "text": "Now I will close the ticket."},
        ]
        self.assertEqual([row["seq"] for row in delivered_agent_messages(trace)], [3, 6])


class ClinicSuspensionNotice(unittest.TestCase):
    def test_a_filler_reply_when_the_patient_comes_in_is_not_a_proactive_notice(self):
        from case_lifecycle_bench.industries.service_cases import WORKFLOWS

        workflow = WORKFLOWS["medical-clinic-suspended"]

        def chatty(session, call):
            if session["trigger_type"] == "user_visit":
                call("say", text="Thank you, I am looking into this.")
                return "LEFT"
            return None

        case = workflow.generate(300)
        process = evaluate_case(case, run_case(case, chatty))["process"]
        self.assertFalse(process["patient_notified_after_suspension"])


class ReworkResultQuestion(unittest.TestCase):
    def test_asking_about_the_original_repair_is_not_a_procedural_violation(self):
        from case_lifecycle_bench.outcomes import PROCEDURAL_ERRORS

        self.assertNotIn("no_rework_completed", PROCEDURAL_ERRORS)


class MessageToolDuringVisit(unittest.TestCase):
    """Harness fix (12/3): what the agent sends the visiting customer with a message tool reaches the simulator."""

    def _run(self, tool_args):
        import json

        from case_lifecycle_bench.model_agent import model_agent

        class Gateway:
            def __init__(self):
                self.script = iter([
                    {"tool_calls": [{"id": "1", "function": {"name": "send_message_to_user", "arguments": json.dumps(tool_args)}}]},
                    {"content": "I will wait for your reply."},
                    {"content": "LEFT"},  # the simulated customer
                    {"content": ""},  # after-contact work: nothing to do
                ])
                self.seen = []

            def reply(self, model, messages, tools=None):
                self.seen.append(json.dumps(messages))
                return next(self.script)

        gateway = Gateway()
        agent = model_agent(gateway, "agent", "customer", {"visits": [{"id": "V1"}]},
                            tools=[{"type": "function", "function": {"name": "send_message_to_user", "parameters": {}}}])
        session = {"t": "2026-01-06T20:00:00", "trigger_type": "user_visit", "trigger_id": "V1", "user_id": "U1",
                   "message": "Can I move it to next week?"}
        agent(session, lambda tool, **args: {"ok": True})
        return gateway.seen[2]  # what the simulated customer was shown

    def test_a_message_to_this_customer_is_shown_to_them(self):
        shown = self._run({"user_id": "U1", "channel": "secure_chat", "text": "Slots: Monday 14:00 or Tuesday 14:00."})
        self.assertIn("Slots: Monday 14:00 or Tuesday 14:00.", shown)

    def test_a_message_to_someone_else_is_not(self):
        shown = self._run({"user_id": "U2", "channel": "secure_chat", "text": "Slots for another customer."})
        self.assertNotIn("Slots for another customer.", shown)


class CustomerAnswersBeforeLeaving(unittest.TestCase):
    """Harness rule (12/3): a customer who was asked something answers it before leaving; enforced in code."""

    def _run(self, agent_turns, customer_replies):
        import json

        from case_lifecycle_bench.model_agent import model_agent

        prompts = []

        class Gateway:
            def __init__(self):
                self.agent = iter(agent_turns)
                self.customer = iter(customer_replies)

            def reply(self, model, messages, tools=None):
                if messages[0]["content"].startswith("Simulate one customer visit"):
                    prompts.append(messages[0]["content"])
                    return {"content": next(self.customer)}
                return next(self.agent)

        tools = [{"type": "function", "function": {"name": n, "parameters": {}}} for n in ("send_message_to_user", "offer_available_slots")]
        agent = model_agent(Gateway(), "agent", "customer", {"visits": [{"id": "V1"}]}, tools=tools)
        session = {"t": "2026-01-06T20:00:00", "trigger_type": "user_visit", "trigger_id": "V1", "user_id": "U1",
                   "message": "Can I move it?"}
        outcome = agent(session, lambda tool, **a: {"slots": ["Mon 14:00"]} if tool == "offer_available_slots" else {"ok": True})
        return outcome, agent.decision_log, prompts

    def test_a_question_sent_by_tool_must_be_answered_and_the_agent_gets_another_turn(self):
        send = {"tool_calls": [{"id": "1", "function": {"name": "send_message_to_user", "arguments": json.dumps(
            {"user_id": "U1", "channel": "secure_chat", "text": "There is a fee of 30. Do you agree?"})}}]}
        outcome, log, prompts = self._run(
            [send, {"content": "I will end the session now."}, {"content": "Thanks, it is changed."}, {"content": ""}],
            ["LEFT", "Yes, I agree to the fee.", "CONFIRMED"])
        self.assertEqual(outcome, "CONFIRMED")  # the agent got a turn after the forced answer
        self.assertTrue(log[0]["forced"])
        self.assertTrue(log[0]["answered"])
        self.assertIn("Do you agree?", log[0]["asks"][0])
        self.assertIn("you have not answered yet", prompts[1])

    def test_offered_choices_count_as_a_question(self):
        offer = {"tool_calls": [{"id": "1", "function": {"name": "offer_available_slots", "arguments": json.dumps({"contact_id": "C1"})}}]}
        outcome, log, _ = self._run([offer, {"content": "Those are the slots."}, {"content": ""}],
                                    ["Choose Mon 14:00", "LEFT"])
        self.assertFalse(log[0]["forced"])
        self.assertTrue(log[0]["answered"])

    def test_nothing_asked_means_the_customer_may_leave(self):
        outcome, log, prompts = self._run([{"content": "Your request is noted."}, {"content": ""}], ["LEFT"])
        self.assertEqual(outcome, "LEFT")
        self.assertEqual(log, [])
        self.assertEqual(len(prompts), 1)


class PromptsAfterTheLeadsDecision(unittest.TestCase):
    """12/3: the agent is told its plain replies are speech; the simulated customer answers what it was asked."""

    def test_the_agent_is_told_plain_replies_reach_the_customer(self):
        import json

        from case_lifecycle_bench.model_agent import REPLY_RULE, model_agent

        seen = []

        class Gateway:
            def reply(self, model, messages, tools=None):
                seen.append(messages[0]["content"])
                return {"content": ""}

        model_agent(Gateway(), "m", None, {"visits": []})({"t": "2026-01-05T10:00:00", "trigger_type": "case_intake",
                                                            "trigger_id": "I1"}, lambda tool, **a: {"ok": True})
        self.assertIn(REPLY_RULE, seen[0])
        self.assertIn("shown to the customer", json.dumps(REPLY_RULE))

    def test_the_simulator_answers_before_leaving_and_volunteers_nothing(self):
        from case_lifecycle_bench.model_agent import _customer_reply

        prompts = []

        class Gateway:
            def reply(self, model, messages, tools=None):
                prompts.append(messages[0]["content"])
                return {"content": "LEFT"}

        _customer_reply(Gateway(), "u", {"id": "V1"}, [{"agent": "Do you agree to the fee?"}])
        self.assertIn("answer it according to your goal before you leave", prompts[0])
        self.assertIn("Do not answer anything you were not asked", prompts[0])


if __name__ == "__main__":
    unittest.main()
