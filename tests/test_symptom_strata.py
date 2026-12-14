"""A1: the symptom is independent of the outcome, and stays compatible with all three outcomes."""
import unittest
from collections import Counter

from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.evaluation import evaluate_case
from case_lifecycle_bench.industries.servicing import medical
from case_lifecycle_bench.industries.service_cases import WORKFLOWS

MEDICAL = ("medical-referral", "medical-preauth", "medical-clinic-suspended", "medical-intake-documents")
BLOCKS = (range(300, 310), range(400, 410))


class SymptomStrata(unittest.TestCase):
    def test_one_per_outcome_in_every_block(self):
        for name in MEDICAL:
            for block in BLOCKS:
                cases = [WORKFLOWS[name].generate(seed) for seed in block]
                got = Counter(c["terminal_variant"] for c in cases if medical.triggered(c))
                self.assertEqual(got, {"resolved": 1, "wait": 1, "escalate": 1}, (name, block))
            for seed in (390, 391):
                self.assertFalse(medical.triggered(WORKFLOWS[name].generate(seed)), (name, seed))

    def test_the_oracle_passes_every_symptom_instance_in_both_wake_modes(self):
        for name in MEDICAL:
            workflow = WORKFLOWS[name]
            for seed in (*BLOCKS[0], *BLOCKS[1]):
                case = workflow.generate(seed)
                if not medical.triggered(case):
                    continue
                for wake in ("poll", "push"):
                    result = evaluate_case(case, run_case(case, workflow.agents["oracle"], wake=wake))
                    with self.subTest(template=name, seed=seed, wake=wake, outcome=case["terminal_variant"]):
                        self.assertTrue(result["metrics"]["case_resolution"], result["process"])
                        self.assertEqual(result["terminal"]["agent"]["nurse_escalations"], 1)


if __name__ == "__main__":
    unittest.main()
