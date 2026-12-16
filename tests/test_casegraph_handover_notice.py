"""The customer may be called to hear of a handover in the session that makes it, not later."""

import unittest

from case_lifecycle_bench.casegraph.runtime import CaseGraph

GRAPH = {
    "object": {"label": "debt", "id_arg": "subject_id"},
    "states": {"open": "open", "handed_over": "handed over"},
    "reads": [], "messages": [],
    "state_map": [{"tool": "escalate_to_human", "state": "handed_over"}],
    "actions": [{"tool": "start_outbound_contact", "from": ["open"], "source": "s"}],
    "ownership": [{"state": "handed_over", "owner": "a person", "forbidden": ["start_outbound_contact"], "source": "s"}],
}


class HandoverNoticeTest(unittest.TestCase):
    def test_call_allowed_only_in_the_handover_session(self):
        graph = CaseGraph(GRAPH)
        graph.begin_session({"t": "2026-01-05T10:00:00", "trigger_type": "followup_due"})
        graph.observe("escalate_to_human", {}, "H1")
        self.assertIsNone(graph.violation("start_outbound_contact"))
        graph.begin_session({"t": "2026-01-06T10:00:00", "trigger_type": "followup_due"})
        self.assertIsNotNone(graph.violation("start_outbound_contact"))


if __name__ == "__main__":
    unittest.main()
