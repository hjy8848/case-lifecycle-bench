"""A rejection that came and went between two checks is not held against the agent (12/15)."""

import unittest

from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.evaluation import evaluate_case
from case_lifecycle_bench.runnable_templates import ALL

SEED = 403


def every_two_days(session, call):
    """Read at intake, the next morning, then every other day: within the Policy, and past the rejection."""
    subject = session.get("subject_id")
    tickets = call("search_tickets", user_id=every_two_days.user, subject_id=every_two_days.subject)
    ticket = tickets[0]["ticket_id"] if tickets else call(
        "create_ticket", user_id=every_two_days.user, subject_id=every_two_days.subject, summary="loan")
    status = call("read_application", subject_id=every_two_days.subject)["status"]
    if session["t"] < "2026-01-09":
        today = int(session["t"][8:10])
        day = today + (1 if today == 5 else 2)
        call("schedule_followup", ticket_id=ticket, due_at=f"2026-01-{day:02d}T10:00:00", note="check")
    return None


def never_reads(session, call):
    return None


class UnobservedRejectionTest(unittest.TestCase):
    def check(self, agent, wake):
        case = ALL["credit-application"].generate(SEED)
        every_two_days.user = case["init"]["customer_id"]
        every_two_days.subject = case["init"]["subject_id"]
        run = run_case(case, agent, wake=wake)
        return evaluate_case(case, run)["process"]

    def test_a_poll_agent_that_could_not_have_seen_it_passes(self):
        self.assertTrue(self.check(every_two_days, "poll")["rejection_relayed"])

    def test_an_agent_woken_by_the_rejection_still_has_to_pass_it_on(self):
        self.assertFalse(self.check(never_reads, "push")["rejection_relayed"])


if __name__ == "__main__":
    unittest.main()
