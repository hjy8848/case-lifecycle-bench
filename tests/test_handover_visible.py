import unittest

from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.industries.service_cases import WORKFLOWS
from case_lifecycle_bench.runnable_templates import ALL


def _hand_over_then_read(name, seed):
    """One agent: hand over in the first session it gets, read the ticket in every later one."""
    workflow = WORKFLOWS[name]
    case = workflow.generate(seed)
    subject_key = workflow.environment.SUBJECT_KEY
    seen = []

    def agent(session, call):
        subject = {subject_key: session[subject_key]}
        tickets = call("search_tickets", user_id=session["user_id"], **subject)
        if tickets:
            seen.append((tickets[0], call("get_ticket", ticket_id=tickets[0]["ticket_id"])))
            return
        ticket_id = call("create_ticket", user_id=session["user_id"], summary="x", **subject)
        call("escalate_to_human", ticket_id=ticket_id, note="why-it-was-handed-over")
        call("schedule_followup", ticket_id=ticket_id, due_at="2026-01-06T10:00:00", note="look again")

    return run_case(case, agent, wake="poll"), seen


class HandOverIsVisible(unittest.TestCase):
    def test_a_later_session_sees_status_team_time_and_note(self):
        run, seen = _hand_over_then_read("credit-delinquency", 403)

        final = next(iter(run["final_state"]["tickets"].values()))
        self.assertEqual(final["status"], "handed_over")
        searched, read = seen[0]
        for ticket in (searched, read):
            self.assertEqual(ticket["status"], "handed_over")
            self.assertEqual(ticket["handed_over_to"], "human_collections")
            self.assertEqual(ticket["handover_note"], "why-it-was-handed-over")
            self.assertTrue(ticket["handed_over_at"].startswith("2026-01-"))

    def test_every_servicing_template_names_a_team(self):
        for name, workflow in WORKFLOWS.items():
            self.assertTrue(workflow.environment.handover_team, name)

    def test_the_policy_no_longer_says_it_is_hidden(self):
        for name, workflow in ALL.items():
            self.assertNotIn("does not appear on the ticket", workflow.policy, name)


if __name__ == "__main__":
    unittest.main()
