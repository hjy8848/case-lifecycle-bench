import ast
import re
import unittest
from pathlib import Path

from case_lifecycle_bench import casegraph
from case_lifecycle_bench.casegraph import CaseGraph, wrap
from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.outcomes import _spec
from case_lifecycle_bench.runnable_templates import ALL

PACKAGE = Path(casegraph.__file__).parent
NAME = "field-service-repair"
DEV_SEEDS = range(400, 410)


def graph():
    workflow = ALL[NAME]
    return casegraph.load(PACKAGE / "graphs" / f"{NAME}.yaml", policy=workflow.policy, tools=workflow.tools)


def replay(seed, wake):
    """The reference agent run with the graph watching."""
    case = ALL[NAME].generate(seed)
    agent = wrap(_spec(case["template"]).oracle, CaseGraph(graph()))
    return run_case(case, agent, wake=wake), agent


class FormatTest(unittest.TestCase):
    def test_every_graph_file_loads_against_its_policy_and_tools(self):
        for path in (PACKAGE / "graphs").glob("*.yaml"):
            workflow = ALL[path.stem]
            casegraph.load(path, policy=workflow.policy, tools=workflow.tools)

    def test_a_rule_without_a_policy_source_is_refused(self):
        bad = graph()
        bad["actions"][0]["source"] = "Something the Policy never says."
        self.assertTrue(casegraph.check(bad, policy=ALL[NAME].policy))
        bad["actions"][0]["source"] = ""
        self.assertTrue(casegraph.check(bad))


class RuntimeTest(unittest.TestCase):
    def test_state_follows_the_reference_run_on_development_seeds(self):
        meaning = {"in_transit": "in_transit", "arrived_match": "ready", "arrived_mismatch": "wrong_model"}
        for seed in DEV_SEEDS:
            for wake in ("poll", "push"):
                run, agent = replay(seed, wake)
                reads = [row for row in agent.graph.observations if row["tool"] == "read_repair_order"]
                seen = CaseGraph(graph())
                for row in agent.graph.observations:
                    seen.now, seen.session = row["t"], row["session"]
                    if row["tool"] == "say":
                        continue
                    seen.observe(row["tool"], row["args"], row["result"])
                    if row in reads and seen.state != "handed_over":
                        expected = meaning.get(row["result"]["status"])
                        if expected and not row["result"]["appointment"]:
                            self.assertEqual(seen.state, expected, (seed, wake, row["n"]))
                self.assertEqual(agent.graph.unmapped, [], (seed, wake))

    def test_time_limit_is_worked_out_from_the_order_time_the_agent_read(self):
        g = CaseGraph(graph())
        g.begin_session({"t": "2026-01-05T10:00:00", "trigger_type": "case_intake"})
        read = {"status": "in_transit", "ordered_at": "2026-01-05T10:00:00"}
        g.observe("read_repair_order", {"subject_id": "R"}, read)
        self.assertEqual(g.next_deadline(), "2026-01-10T10:00:00")
        g.begin_session({"t": "2026-01-10T10:00:00", "trigger_type": "followup_due"})
        due = [d for d in g.open_duties() if d["kind"] == "timer"]
        self.assertEqual(due[0]["status"], "due")
        g.observe("escalate_to_human", {"ticket_id": "T1"}, "H1")
        self.assertEqual(g.state, "handed_over")
        self.assertFalse([d for d in g.open_duties() if d["kind"] == "timer"])
        self.assertIn("book_appointment", {row["tool"] for row in g.blocked()})

    def test_a_message_counts_only_when_the_customer_can_get_it(self):
        g = CaseGraph(graph())
        g.begin_session({"t": "2026-01-05T10:00:00", "trigger_type": "followup_due"})
        g.observe("read_repair_order", {"subject_id": "R"}, {"status": "in_transit"})
        g.say("thinking aloud")
        self.assertTrue([d for d in g.open_duties() if d["kind"] == "session"])
        g.observe("send_message_to_user", {"text": "still on its way"}, {"ok": True})
        self.assertFalse([d for d in g.open_duties() if d["kind"] == "session"])

    def test_the_reference_run_leaves_no_session_duty_open(self):
        for seed in DEV_SEEDS:
            for wake in ("poll", "push"):
                _, agent = replay(seed, wake)
                left = [d["id"] for d in agent.graph.duties.values()
                        if d["kind"] == "session" and d["status"] != "done"]
                self.assertEqual(left, [], (seed, wake))

    def test_invalidation_is_followed_down_the_chain(self):
        base = graph()
        base["facts"] = [
            {"id": key, "label": key, "set_by": {"tool": key}, "source": "x"} for key in ("quote", "consent", "signing")
        ]
        base["invalidates"] = [{"when": "quote", "clears": ["consent"], "source": "x"},
                               {"when": "consent", "clears": ["signing"], "source": "x"}]
        g = CaseGraph(base)
        g.begin_session({"t": "2026-01-05T10:00:00", "trigger_type": "case_intake"})
        g.observe("consent", {}, {"ok": True})
        g.observe("signing", {}, {"ok": True})
        g.observe("quote", {}, {"ok": True})
        self.assertEqual(set(g.facts), {"quote"})

    def test_a_promise_is_not_kept_by_the_message_that_makes_it(self):
        g = CaseGraph(graph())
        g.begin_session({"t": "2026-01-05T10:00:00", "trigger_type": "case_intake"})
        g.add_commitment("call back", "2026-01-06T10:00:00")
        g.observe("send_message_to_user", {"text": "I will call back"}, {"ok": True})
        self.assertEqual(len(g.open_duties()), 1)
        g.begin_session({"t": "2026-01-06T09:00:00", "trigger_type": "followup_due"})
        g.observe("send_message_to_user", {"text": "calling back"}, {"ok": True})
        self.assertEqual(g.open_duties(), [])


# Offline tools that replay the reference agent or run experiments: they may import the benchmark.
# Everything else in the package is the runtime that an agent in an experiment is exposed to.
OFFLINE = {"validate.py", "run.py", "analyze.py", "groups.py"}


def runtime_files():
    return [p for p in PACKAGE.glob("*.py") if p.name not in OFFLINE]


class FairnessTest(unittest.TestCase):
    """The first fairness checks of the plan; the rest is B8."""

    def test_runtime_imports_nothing_from_the_benchmark(self):
        for path in runtime_files():
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom):
                    self.assertLessEqual(node.level, 1, path.name)
                    self.assertFalse((node.module or "").startswith("case_lifecycle_bench"), path.name)
                elif isinstance(node, ast.Import):
                    self.assertFalse([a for a in node.names if a.name.startswith("case_lifecycle_bench")], path.name)

    def test_runtime_names_no_template_and_no_seed(self):
        names = [*ALL, *(name.replace("-", "_") for name in ALL)]
        for path in runtime_files():
            text = path.read_text(encoding="utf-8")
            self.assertEqual([name for name in names if name in text], [], path.name)
            self.assertEqual(re.findall(r"\b(?:30\d|39[0-3]|40\d)\b", text), [], path.name)

    def test_the_note_uses_nothing_before_a_tool_result(self):
        _, agent = replay(400, "poll")
        self.assertIn("No tool result about this case has been seen yet", agent.notes[0]["note"])


if __name__ == "__main__":
    unittest.main()
