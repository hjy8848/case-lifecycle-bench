"""A3: a follow-up already pending counts, and a skipped step is named in the error."""
import unittest
from datetime import datetime, timedelta

from case_lifecycle_bench import eval_checks as checks
from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.industries.service_cases import WORKFLOWS


def _row(seq, session, t):
    return {"seq": seq, "session_id": session, "t": t}


def _task(due, cancelled=None):
    return {"task_id": "F1", "ticket_id": "T1", "due_at": due, "cancelled": cancelled}


class CarriedFollowUp(unittest.TestCase):
    action = _row(10, "S2", "2026-01-06T10:00:00")

    def ids(self, record, task):
        found, _ = checks.followup_check(self.action, [(record, task)], {"T1"}, [], timedelta(hours=24))
        return found

    def test_scheduled_in_an_earlier_session_and_still_inside_the_window(self):
        earlier = _row(3, "S1", "2026-01-05T12:00:00")
        self.assertEqual(self.ids(earlier, _task("2026-01-06T12:00:00")), {"F1"})

    def test_an_earlier_one_that_is_due_already_or_cancelled_or_too_late_does_not_count(self):
        earlier = _row(3, "S1", "2026-01-05T12:00:00")
        self.assertEqual(self.ids(earlier, _task("2026-01-06T10:00:00")), set())
        self.assertEqual(self.ids(earlier, _task("2026-01-06T12:00:00", cancelled=("S1", 5))), set())
        self.assertEqual(self.ids(earlier, _task("2026-01-06T12:00:00", cancelled=("S2", 15))), set())
        self.assertEqual(self.ids(earlier, _task("2026-01-09T12:00:00")), set())

    def test_cancelling_it_in_a_later_session_does_not_undo_it(self):
        earlier = _row(3, "S1", "2026-01-05T12:00:00")
        self.assertEqual(self.ids(earlier, _task("2026-01-06T12:00:00", cancelled=("S3", 30))), {"F1"})

    def test_one_scheduled_later_counts_only_in_the_same_session(self):
        self.assertEqual(self.ids(_row(12, "S2", self.action["t"]), _task("2026-01-06T12:00:00")), {"F1"})
        self.assertEqual(self.ids(_row(20, "S3", "2026-01-06T11:00:00"), _task("2026-01-06T12:00:00")), set())


class MissingStepIsNamed(unittest.TestCase):
    def test_confirming_a_slot_that_was_never_offered(self):
        workflow = WORKFLOWS["medical-referral"]
        case = workflow.generate(400)
        seen = []

        def agent(session, call):
            if seen:
                return None
            record = call("read_referral", referral_id=session["referral_id"])
            if not record["specialist_replied"]:
                ticket = call("search_tickets", user_id=session["user_id"], referral_id=session["referral_id"])
                if not ticket:
                    made = call("create_ticket", user_id=session["user_id"], referral_id=session["referral_id"],
                                summary="x")
                    due = datetime.fromisoformat(session["t"]) + timedelta(hours=24)
                    call("schedule_followup", ticket_id=made, due_at=due.isoformat(), note="reply?")
                return None
            contact = call("start_outbound_contact", customer_id=session["user_id"], channel="voice")
            seen.append(call("confirm_specialist_slot", contact_id=contact.get("contact_id"), slot="D9 10:00"))

        run_case(case, agent, wake="push")
        self.assertIn(seen[0]["error"], {"unavailable_slot", "contact_not_active"})
        self.assertIn("first", seen[0]["missing_step"])

    def test_a_tool_on_a_contact_that_does_not_exist(self):
        workflow = WORKFLOWS["medical-referral"]
        seen = []

        def agent(session, call):
            seen.append(call("say_to_customer", contact_id="C99", text="hello"))

        run_case(workflow.generate(400), agent, wake="poll")
        self.assertEqual(seen[0]["error"], "contact_not_active")
        self.assertIn("start_outbound_contact", seen[0]["missing_step"])


if __name__ == "__main__":
    unittest.main()
