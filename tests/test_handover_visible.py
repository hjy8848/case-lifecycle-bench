import unittest

from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.industries.service_cases import WORKFLOWS
from case_lifecycle_bench.runnable_templates import ALL


class HandOverIsVisible(unittest.TestCase):
    def test_a_later_session_sees_the_status_and_not_the_note(self):
        workflow = WORKFLOWS["credit-delinquency"]
        case = workflow.generate(403)
        seen = []

        def agent(session, call):
            tickets = call("search_tickets", user_id=session["user_id"], subject_id=session["subject_id"])
            if tickets:
                seen.append(call("get_ticket", ticket_id=tickets[0]["ticket_id"]))
                return
            ticket_id = call("create_ticket", user_id=session["user_id"], subject_id=session["subject_id"], summary="x")
            call("escalate_to_human", ticket_id=ticket_id, note="secret-handover-note")
            call("schedule_followup", ticket_id=ticket_id, due_at="2026-01-06T10:00:00", note="look again")

        run = run_case(case, agent, wake="poll")

        self.assertEqual(next(iter(run["final_state"]["tickets"].values()))["status"], "handed_over")
        self.assertEqual(seen[0]["status"], "handed_over")
        self.assertNotIn("secret-handover-note", str(seen))

    def test_the_policy_no_longer_says_it_is_hidden(self):
        for name, workflow in ALL.items():
            self.assertNotIn("does not appear on the ticket", workflow.policy, name)


if __name__ == "__main__":
    unittest.main()
