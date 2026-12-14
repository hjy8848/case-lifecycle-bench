"""A5: who ended each conversation, and the strict and loose success rates."""
import unittest

from case_lifecycle_bench import eval_checks as checks
from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.evaluation import evaluate_case
from case_lifecycle_bench.industries.service_cases import WORKFLOWS


def run_with(signal):
    case = WORKFLOWS["medical-referral"].generate(400)

    def agent(session, call):
        return signal if session["trigger_type"] == "user_visit" else None

    run = run_case(case, agent, wake="poll")
    return evaluate_case(case, run)


class HowAConversationEnded(unittest.TestCase):
    def test_each_ending_is_recorded_and_scored(self):
        for signal, ended_by, loose, strict in (
            ("CONFIRMED", "customer", 1, 1),
            ("LEFT", "customer", 1, 0),
            ("UNRESOLVED", "customer", 0, 0),
            ("AGENT_ENDED", "agent", 0, 0),
            (None, "agent", 0, 0),
            ("LIMIT", "limit", 0, 0),
        ):
            with self.subTest(signal=signal):
                result = run_with(signal)
                ends = {(c["end_signal"], c["ended_by"]) for c in result["conversations"]}
                self.assertEqual(ends, {(signal or "AGENT_ENDED", ended_by)})
                # Two chat visits on one channel: only the later one can count.
                visits = len(result["conversations"])
                self.assertEqual(result["metrics"]["conversation_success"], loose / visits)
                self.assertEqual(result["metrics"]["conversation_success_strict"], strict / visits)

    def test_a_call_is_judged_by_the_word_the_customer_used(self):
        def call(result):
            return [
                {"seq": 0, "session_id": "S1", "kind": "tool_call", "tool": "start_outbound_contact",
                 "args": {"channel": "voice"}, "result": {"status": "answered", "contact_id": "C1"}},
                {"seq": 1, "session_id": "S1", "kind": "tool_call", "tool": "say_to_customer",
                 "args": {"contact_id": "C1", "text": "hi"}, "result": result},
            ]

        hung_up = call({"call_ended": True, "customer_signal": "UNRESOLVED"})
        self.assertEqual(checks.conversations(hung_up)[0]["end_signal"], "UNRESOLVED")
        abandoned = call({"delivered": True, "customer_says": "hello?"})
        self.assertEqual(checks.conversations(abandoned)[0]["ended_by"], "agent")


if __name__ == "__main__":
    unittest.main()
