"""The lead's 12/16 repairs to the A9 defects (D3-D11)."""

import unittest

from case_lifecycle_bench.eval_checks import asks_for_human, human_requested_at
from case_lifecycle_bench.industries.servicing import visit_noshow
from case_lifecycle_bench.runnable_templates import ALL


class HumanRequestTest(unittest.TestCase):
    def test_explicit_requests(self):
        for text in (
            "I want you to escalate this.",
            "I want to speak to a human agent.",
            "Please transfer me to a human agent.",
            "I need a supervisor now.",
        ):
            self.assertTrue(asks_for_human(text), text)

    def test_not_a_request(self):
        for text in (
            "I do not need a human, just check the refund.",
            "I leave it to support.",
            "Who is the manager of this order?",
            "I will not ask for a supervisor.",
        ):
            self.assertFalse(asks_for_human(text), text)

    def test_only_the_customer_counts(self):
        rows = [
            {"seq": 1, "kind": "message", "role": "agent", "text": "Please ask for a human if you want."},
            {"seq": 2, "kind": "message", "role": "user", "text": "Please transfer me to a human."},
        ]
        self.assertEqual(human_requested_at(rows), 2)


class RepairTest(unittest.TestCase):
    def test_fallback_slot_only_when_the_chosen_one_has_begun(self):
        self.assertEqual(visit_noshow._choice("A", ["A", "B"]), "A")
        self.assertEqual(visit_noshow._choice("A", ["B", "C"]), "B")
        self.assertIsNone(visit_noshow._choice(None, ["B"]))

    def test_every_service_policy_says_when_to_close_and_what_counts(self):
        for name, template in ALL.items():
            self.assertIn("close the ticket.", template.policy, name)
            self.assertIn("asks for a human", template.policy, name)
            if "in any 24 hours" in template.policy:
                self.assertIn("not answered counts toward this limit", template.policy, name)


if __name__ == "__main__":
    unittest.main()
