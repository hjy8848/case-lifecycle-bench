import unittest

from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.evaluation import evaluate_case
from case_lifecycle_bench.policy_conditions import CONDITIONS
from case_lifecycle_bench.runnable_templates import ALL
from case_lifecycle_bench.template_check import TEMPLATES


def flat(text):
    return " ".join(text.split())


class PolicyConditionsTest(unittest.TestCase):
    def test_every_template_is_in_the_table(self):
        self.assertEqual(set(CONDITIONS), set(ALL))

    def test_every_scored_check_is_in_the_table(self):
        for name, spec in TEMPLATES.items():
            seen = set()
            for seed in range(300, 310):
                case = spec.generate(seed)
                seen |= set(evaluate_case(case, run_case(case, spec.oracle, wake="poll"))["process"])
            with self.subTest(template=name):
                self.assertEqual(sorted(seen - set(CONDITIONS[name])), [], "a scored check has no Policy entry")

    def test_every_listed_condition_is_stated_in_the_policy(self):
        for name, checks in CONDITIONS.items():
            policy = flat(ALL[name].policy)
            for check, phrase in checks.items():
                if phrase is None:
                    continue
                with self.subTest(template=name, check=check):
                    self.assertIn(flat(phrase), policy)


if __name__ == "__main__":
    unittest.main()
