"""B7 and B8: the groups differ only in what they should, and the method's fairness checks of the plan."""

import json
import re
import unittest
from pathlib import Path

from case_lifecycle_bench.casegraph import spec, static
from case_lifecycle_bench.casegraph.agent import GRAPH_NOTE, TOOLS, wrap
from case_lifecycle_bench.casegraph.groups import GROUPS, configure
from case_lifecycle_bench.casegraph.runtime import CaseGraph
from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.outcomes import _spec
from case_lifecycle_bench.runnable_templates import ALL

PACKAGE = Path(__file__).resolve().parent.parent / "case_lifecycle_bench" / "casegraph"
PROTOTYPES = ("field-service-repair", "refund-timeout-committed", "credit-quote-change", "insurance-claim-payout")
SEEDS = (400, 401, 402)


def load(name):
    workflow = ALL[name]
    return spec.load(PACKAGE / "graphs" / f"{name}.yaml", policy=workflow.policy, tools=workflow.tools)


def oracle_run(name, seed, wake, *, group=None):
    case = ALL[name].generate(seed)
    oracle = _spec(case["template"]).oracle
    graph = None
    if group:
        setup = configure(group, ALL[name].policy, ALL[name].tools, load(name))
        agent, graph = setup.wrap(oracle), setup.graph
    else:
        agent = oracle
    return run_case(case, agent, wake=wake), agent, graph


class GroupPromptTest(unittest.TestCase):
    def setUp(self):
        self.name = "field-service-repair"
        self.setups = {g: configure(g, ALL[self.name].policy, ALL[self.name].tools, load(self.name)) for g in GROUPS}

    def test_each_prompt_adds_to_the_one_before(self):
        base = ALL[self.name].policy
        s = self.setups
        self.assertEqual(s["B0"].policy, base)
        self.assertTrue(s["B1"].policy.startswith(base))
        self.assertEqual(s["B1-P"].policy, s["B1"].policy + "\n" + static.HINT)
        self.assertEqual(s["B2"].policy, s["B1"].policy)
        self.assertEqual(s["B3"].policy, s["B1"].policy + "\n" + GRAPH_NOTE)

    def test_b3_m1_m2_see_the_same_prompt_and_tools(self):
        s = self.setups
        self.assertEqual({s[g].policy for g in ("B3", "M1", "M2")}, {s["B3"].policy})
        self.assertEqual([t["function"]["name"] for t in s["B3"].tools], [t["function"]["name"] for t in s["M2"].tools])
        self.assertEqual([t["function"]["name"] for t in s["M1"].tools][-2:], [t["function"]["name"] for t in TOOLS])
        for g in ("B0", "B1", "B1-P", "B2"):
            self.assertEqual(s[g].tools, ALL[self.name].tools)

    def test_only_b3_lacks_propagation(self):
        s = self.setups
        self.assertFalse(s["B3"].graph.propagate)
        self.assertTrue(s["M1"].graph.propagate and s["M2"].graph.propagate)


class FairnessTest(unittest.TestCase):
    def test_the_graph_files_are_checked_against_the_policy(self):
        for name in PROTOTYPES:
            load(name)  # raises if a source is not in the Policy or a tool does not exist

    def test_no_forbidden_name_in_the_runtime(self):
        """The runtime and the prompt text know nothing about scoring, the reference agent or the event script."""
        banned = re.compile(r"oracle|rubric|evaluat|scor(e|ing)|gold|terminal_variant|\bevents?\b", re.I)
        for path in PACKAGE.glob("*.py"):
            if path.name in {"validate.py", "run.py", "groups.py", "analyze.py"}:
                continue
            text = re.sub(r'""".*?"""', "", path.read_text(encoding="utf-8"), flags=re.S)
            text = re.sub(r"#.*", "", text)
            self.assertIsNone(banned.search(text), path.name)

    def test_the_method_adds_no_wake_and_moves_none(self):
        for name in PROTOTYPES:
            for wake in ("poll", "push"):
                plain, _, _ = oracle_run(name, 400, wake)
                for group in ("B3", "M1", "M2"):
                    method, _, _ = oracle_run(name, 400, wake, group=group)
                    starts = lambda run: [(r["t"], r["trigger_type"]) for r in run["trajectory"] if r["kind"] == "session_start"]
                    self.assertEqual(starts(plain), starts(method), (name, wake, group))

    def test_the_reference_agent_is_never_stopped_or_reminded(self):
        for name in PROTOTYPES:
            for seed in SEEDS:
                for wake in ("poll", "push"):
                    _, agent, _ = oracle_run(name, seed, wake, group="M2")
                    self.assertEqual(agent.log, [], (name, seed, wake))

    def test_everything_shown_traces_to_a_tool_result_the_agent_received(self):
        """Each state change, duty and timer cites observations; the timer's start time is inside the cited result."""
        for name in PROTOTYPES:
            for seed in SEEDS:
                _, agent, graph = oracle_run(name, seed, "push", group="M2")
                seen = {o["n"]: o for o in graph.observations}
                for entry in graph.log:
                    if entry["kind"] == "state":
                        self.assertIn(entry["from"], seen, (name, seed))
                for duty in [*graph.duties.values()]:
                    self.assertTrue(duty["from"], duty["id"])
                    for number in duty["from"]:
                        self.assertIn(number, seen, (name, seed, duty["id"]))
                    if duty["kind"] == "timer":
                        cited = json.dumps(seen[duty["from"][0]]["result"])
                        self.assertIn(duty["since"], cited, (name, seed))
                for note in agent.inner.notes if hasattr(agent.inner, "notes") else []:
                    self.assertIsInstance(note, dict)

    def test_the_status_note_cannot_mention_data_not_yet_read(self):
        name = "field-service-repair"
        case = ALL[name].generate(400)
        graph = CaseGraph(load(name))
        graph.begin_session({"t": "2026-01-05T10:00:00", "trigger_type": "case_intake"})
        note = graph.status_note()
        for field in ("ordered_at", case["init"]["ordered_at"], case["init"]["subject_id"]):
            self.assertNotIn(str(field), note)


if __name__ == "__main__":
    unittest.main()
