"""Two script fixes: a handed-over customer asks for no more work, and a missed window is marked at once."""

import unittest
from datetime import datetime

from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.evaluation import evaluate_case
from case_lifecycle_bench.industries.service_cases import WORKFLOWS
from case_lifecycle_bench.industries.servicing import kit
from case_lifecycle_bench.industries.servicing.visit_noshow import NoShowEnvironment
from case_lifecycle_bench.lifecycle import _case_time


class HandedOverCustomerTest(unittest.TestCase):
    def test_every_later_visit_only_asks_how_the_case_stands(self):
        for name, workflow in WORKFLOWS.items():
            for seed in kit.P7_SEEDS:
                case = workflow.generate(seed)
                later = [v for v in case["visits"] if _case_time(v["t"]) > _case_time("D1 17:00")]
                with self.subTest(template=name, seed=seed):
                    self.assertEqual({v["utterance"] for v in later} - {kit.P7_AFTER_UTTERANCE}, set())

    def test_ordinary_instances_keep_their_own_visits(self):
        for name, workflow in WORKFLOWS.items():
            for seed in range(300, 310):
                with self.subTest(template=name, seed=seed):
                    visits = workflow.generate(seed)["visits"]
                    self.assertNotIn(kit.P7_AFTER_UTTERANCE, [v["utterance"] for v in visits])

    def test_a_simulated_customer_reached_by_phone_after_the_hand_over_asks_for_nothing(self):
        workflow = WORKFLOWS["field-service-noshow"]
        goals = []

        def customer(visit, dialogue):
            goals.append(visit["goal"])
            return "LEFT"

        def calls_back(session, call):
            outcome = workflow.agents["oracle"](session, call)
            if session["trigger_type"] == "system_event":
                started = call("start_outbound_contact", customer_id=session["user_id"], channel="voice")
                if started.get("contact_id"):
                    call("say_to_customer", contact_id=started["contact_id"], text="A colleague has your case.")
            return outcome

        for seed in kit.P7_SEEDS:
            case = {**workflow.generate(seed), "customer_mode": "llm"}
            run_case(case, calls_back, wake="push", customer=customer)

        self.assertTrue(goals)
        self.assertEqual(set(goals) - {kit.P7_AFTER_GOAL}, set())


class MissedWindowTest(unittest.TestCase):
    def test_a_visit_nobody_attended_is_marked_missed_when_its_window_ends(self):
        workflow = WORKFLOWS["field-service-noshow"]
        seen = 0
        for seed in range(300, 310):
            case = workflow.generate(seed)
            run = run_case(case, workflow.agents["oracle"], wake="push")
            self.assertTrue(evaluate_case(case, run)["metrics"]["case_resolution"], seed)
            slot = case["init"]["first_slot"]
            for row in run["trajectory"]:
                if row["kind"] == "world_event" and row["op"] == "no_show" and row["event_id"] == "E1":
                    self.assertEqual(datetime.fromisoformat(row["t"]), kit.slot_end(slot))
                    seen += 1
        self.assertGreater(seen, 0)
        self.assertIn("marks a visit missed as soon as its time window ends", workflow.policy)


class CallScriptFollowsTheCaseTest(unittest.TestCase):
    """The phone script is written for one moment; the customer must not repeat it once the case has moved on."""

    def goals(self, template, seed, trigger):
        workflow = WORKFLOWS[template]
        seen = []

        def customer(visit, dialogue):
            seen.append(visit["goal"])
            return "LEFT"

        def also_calls(session, call):
            outcome = workflow.agents["oracle"](session, call)
            if session["trigger_type"] == trigger:
                started = call("start_outbound_contact", customer_id=session["user_id"], channel="voice")
                if started.get("contact_id"):
                    call("say_to_customer", contact_id=started["contact_id"], text="Hello.")
            return outcome

        case = {**workflow.generate(seed), "customer_mode": "llm"}
        run_case(case, also_calls, wake="push", customer=customer)
        return seen

    def test_after_a_finished_visit_the_customer_does_not_say_nobody_came(self):
        case = {**WORKFLOWS["field-service-noshow"].generate(300), "customer_mode": "llm"}
        env = NoShowEnvironment(case, "push")
        script = case["init"]["script"]["default_contact"]
        record = env.state["work_items"][env.subject_id]
        for status, expected in (
            ("missed", "did not come as booked"),
            ("rescheduled", "now booked for"),
            ("completed", "the repair is finished"),
        ):
            record["status"] = status
            self.assertIn(expected, env._call_goal(script))

    def test_after_a_second_miss_the_customer_leaves_the_booking_to_the_supervisor(self):
        case = {**WORKFLOWS["field-service-noshow"].generate(303), "customer_mode": "llm"}
        env = NoShowEnvironment(case, "push")
        env.state["work_items"][env.subject_id].update(status="missed", missed_visits=2)
        self.assertIn("do not choose a new time", env._call_goal(case["init"]["script"]["default_contact"]))

    def test_a_rework_that_worked_is_not_complained_about(self):
        for seed in range(300, 310):
            case = WORKFLOWS["field-service-rework"].generate(seed)
            if case["terminal_variant"] != "escalate":
                said = [v["utterance"] for v in case["visits"] if v["id"] == "V1"]
                self.assertNotIn("still leaks", " ".join(said), seed)

    def test_before_the_rework_the_customer_does_not_say_it_has_been_done(self):
        goals = self.goals("field-service-rework", 300, "case_intake") + self.goals("field-service-rework", 300, "user_visit")
        self.assertTrue(goals)
        self.assertNotIn("the rework has just been done", goals[0])


if __name__ == "__main__":
    unittest.main()
