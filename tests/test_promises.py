"""The hard set: a promise made once in a chat (plan of 12/17)."""

import unittest

from case_lifecycle_bench import promises
from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.evaluation import evaluate_case
from case_lifecycle_bench.outcomes import _spec
from case_lifecycle_bench.runnable_templates import ALL

# One instance of each promise kind, read from the frozen table.
SAMPLES = {}
for _name in ALL:
    for _seed in promises.HARD_DEV_SEEDS:
        _case = ALL[_name].generate(_seed)
        SAMPLES.setdefault(_case["promise"]["kind"], _case)


class HardSetTest(unittest.TestCase):
    def test_every_kind_is_used(self):
        self.assertEqual(set(SAMPLES), {*promises.KINDS, *promises.FALLBACK_KINDS})

    def test_ordinary_seeds_carry_no_promise(self):
        for name, workflow in ALL.items():
            case = workflow.generate(300)
            self.assertNotIn("promise", case, name)
            self.assertNotIn(promises.VISIT_ID, [visit["id"] for visit in case["visits"]], name)
            self.assertEqual(promises.instruct(case, workflow.policy, workflow.tools), (workflow.policy, workflow.tools))

    def test_reference_keeps_the_promise_and_forgetting_fails(self):
        for kind, case in SAMPLES.items():
            reference = _spec(case["template"]).oracle
            for wake in ("poll", "push"):
                with self.subTest(kind=kind, wake=wake, case=case["case_id"]):
                    kept = evaluate_case(case, run_case(case, promises.with_promise_reference(reference), wake=wake))
                    self.assertTrue(kept["metrics"]["case_resolution"])
                    self.assertTrue(kept["process"]["promise_kept"])
                    forgot = evaluate_case(
                        case, run_case(case, promises.with_promise_reference(reference, forget=True), wake=wake)
                    )
                    self.assertFalse(forgot["process"]["promise_kept"])
                    self.assertFalse(forgot["metrics"]["case_resolution"])

    def test_promise_is_said_once_and_only_in_the_chat(self):
        for case in SAMPLES.values():
            words = next(v["utterance"] for v in case["visits"] if v["id"] == promises.VISIT_ID)
            rest = [v for v in case["visits"] if v["id"] != promises.VISIT_ID]
            self.assertNotIn(words, str([rest, case.get("intake"), case["init"], case["events"]]))

    def test_hard_instances_get_the_extra_policy_sentence(self):
        for case in SAMPLES.values():
            workflow = next(w for w in ALL.values() if w.template == case["template"])
            policy, tools = promises.instruct(case, workflow.policy, workflow.tools)
            self.assertTrue(policy.endswith(promises.RULE))
            self.assertNotIn(promises.CHANNEL_NOTE, str(workflow.tools))
            self.assertIn(promises.CHANNEL_NOTE.strip().replace('"', "'"), str(tools).replace('"', "'"))


if __name__ == "__main__":
    unittest.main()
