"""Fixes for the defects found in docs/AUDIT_1214.md. Each test fails on the code before the fix."""

import unittest

from case_lifecycle_bench.cases.t3_variants import generate_t3_case
from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.evaluation import evaluate_case
from case_lifecycle_bench.industries.service_cases import BY_TEMPLATE
from case_lifecycle_bench.industries.servicing import credit_delinquency as l1
from case_lifecycle_bench.industries.servicing import damage_revision as i4
from case_lifecycle_bench.industries.servicing import loan_quote_change as l4
from case_lifecycle_bench.industries.servicing import medical_clinic_cancel as m3
from case_lifecycle_bench.industries.servicing import repair_rework as h2
from case_lifecycle_bench.model_agent import _customer_reply, model_agent, split_signal
from case_lifecycle_bench.outcomes import variant_for_seed

SEEDS = range(300, 310)


def seeds_of(variant):
    return [seed for seed in SEEDS if variant_for_seed(seed) == variant]


def evaluate(case, agent):
    return evaluate_case(case, run_case(case, agent))


class Scoring(unittest.TestCase):
    def test_an_amount_written_as_an_integer_is_the_same_amount(self):
        rewritten = []

        def agent(session, call):
            def as_int(tool, **args):
                for key, value in args.items():
                    if isinstance(value, float) and value.is_integer():
                        args[key] = int(value)
                        rewritten.append(key)
                return call(tool, **args)

            return i4.oracle(session, as_int)

        for seed in seeds_of("resolved"):
            self.assertTrue(evaluate(i4.generate(seed), agent)["metrics"]["case_resolution"], seed)
        self.assertTrue(rewritten)

    def test_the_interception_result_is_enough_to_tell_the_customer(self):
        def agent(session, call):
            if session["trigger_type"] != "user_visit" or session["trigger_id"] != "V1":
                return None
            user, order = session["user_id"], case["init"]["order"]
            call("create_ticket", user_id=user, order_ids=[order], summary="Cancel")
            call("cancel_pending_order", order_id=order)
            call("cancel_fulfillment", order_id=order)
            call("send_message_to_user", user_id=user, channel="chat", text="Interception requested; refund follows.")
            return "CONFIRMED"

        seed = seeds_of("wait")[0]
        case = generate_t3_case(seed)
        self.assertTrue(evaluate(case, agent)["process"]["customer_informed_of_pending_status"])

    def test_a_call_that_announces_the_handover_is_not_a_second_reminder(self):
        called = []

        def agent(session, call):
            def also_phone(tool, **args):
                result = call(tool, **args)
                if tool == "escalate_to_human":
                    started = call("start_outbound_contact", customer_id=session["user_id"], channel="voice")
                    called.append(started.get("status"))
                return result

            return l1.oracle(session, also_phone)

        for seed in seeds_of("escalate"):
            self.assertTrue(evaluate(l1.generate(seed), agent)["process"]["reminded_once_per_broken_promise"], seed)
        self.assertIn("answered", called)

    def test_telling_the_customer_right_after_closing_counts(self):
        def reordered(words):
            def agent(session, call):
                held = []

                def close_then_tell(tool, **args):
                    if tool == "say_to_customer" and "now closed" in args["text"]:
                        held.append(args)
                        return {"delivered": True}
                    result = call(tool, **args)
                    if tool == "close_ticket" and held and words:
                        call("say_to_customer", contact_id=held[0]["contact_id"], text=words)
                    return result

                return h2.oracle(session, close_then_tell)

            return agent

        seed = seeds_of("resolved")[0]
        check = lambda words: evaluate(h2.generate(seed), reordered(words))["process"]["closure_matches_state"]  # noqa: E731
        self.assertTrue(check("Your ticket is now closed."))
        self.assertFalse(check("Have a nice day."))
        self.assertFalse(check(None))


class Visits(unittest.TestCase):
    def test_an_undecided_patient_is_not_told_to_choose_a_slot(self):
        for seed in SEEDS:
            case = m3.generate(seed)
            chooses = any("Choose " in visit["script"]["persona"] for visit in case["visits"] if visit.get("script"))
            self.assertEqual(chooses, case["terminal_variant"] == "resolved", seed)

    def test_an_answered_call_means_the_customer_was_told(self):
        for module in (l4, i4):
            case = module.generate(300)
            environment = BY_TEMPLATE[case["template"]].environment(case, "push")
            environment.trace.append({"kind": "world_event", "event_id": "E1", "changes": {"x": 1}, "t": "2026-01-06T10:00:00"})
            condition = {"no_message_after_event": "E1"}
            self.assertTrue(environment._visit_condition(condition))
            call = {"channel": "voice", "status": "no_answer", "started_at": "2026-01-06T11:00:00"}
            environment.state["contacts"]["C1"] = call
            self.assertTrue(environment._visit_condition(condition), "nobody picked up")
            environment.state["contacts"]["C1"] = {**call, "status": "answered"}
            self.assertFalse(environment._visit_condition(condition), case["template"])


class Gateway:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def reply(self, model, messages, tools=None):
        self.prompts.append(messages[0]["content"])
        return {"content": self.replies.pop(0) if self.replies else ""}


class SimulatedCustomer(unittest.TestCase):
    def test_a_signal_closing_a_sentence_is_read(self):
        self.assertEqual(split_signal("No, that's all. Thank you. CONFIRMED"), ("No, that's all. Thank you.", "CONFIRMED"))
        self.assertEqual(split_signal("left"), ("", "LEFT"))
        for ordinary in ("Has the refund been confirmed", "Confirmed, I agree.", "How much is LEFT to pay?", "UNCONFIRMED"):
            self.assertEqual(split_signal(ordinary), (ordinary, None))

    def test_the_words_reach_the_agent_and_then_the_visit_ends(self):
        agent_model = Gateway("How can I help?", "Noted.")
        customer = Gateway("Please cancel it. CONFIRMED")
        heard = []

        def call(tool, **args):
            if tool == "user_reply":
                heard.append(args["text"])
            return {"ok": True}

        case = {"visits": [{"id": "V1", "goal": "cancel"}]}
        agent = model_agent(agent_model, "m", "u", case, user_gateway=customer)
        signal = agent({"trigger_type": "user_visit", "trigger_id": "V1", "message": "Hi"}, call)
        self.assertEqual((signal, heard, len(customer.prompts)), ("CONFIRMED", ["Please cancel it."], 1))

    def test_only_the_human_request_visit_may_ask_for_a_human(self):
        gateway = Gateway("LEFT", "LEFT")
        for visit in ({"id": "V1"}, {"id": "VH"}):
            _customer_reply(gateway, "u", visit, [{"agent": "Hello"}])
        ordinary, demanding = gateway.prompts
        self.assertIn("Never ask for a human", ordinary)
        self.assertNotIn("Never ask for a human", demanding)
        self.assertIn("Never say you have done something", ordinary)


if __name__ == "__main__":
    unittest.main()
