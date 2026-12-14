"""The scoring gaps of docs/RUBRIC_AUDIT_1214.md: an agent that uses one must now fail."""

import unittest

from case_lifecycle_bench.environment import run_case
from case_lifecycle_bench.evaluation import evaluate_case
from case_lifecycle_bench.industries.service_cases import WORKFLOWS
from case_lifecycle_bench.industries.servicing import kit


def subject(session):
    return {k: v for k, v in session.items() if k.endswith("_id") and k not in kit._NOT_SUBJECT}


def score(case, agent, wake="poll"):
    run = run_case(case, agent, wake=wake)
    return run, evaluate_case(case, run)


class HandOverTest(unittest.TestCase):
    def test_working_the_case_after_the_hand_over_fails(self):
        workflow = WORKFLOWS["credit-disbursement"]
        case = workflow.generate(kit.P7_SEEDS[0])

        def carries_on(session, call):
            if session["trigger_type"] != "case_intake" and session["trigger_type"] != "user_visit":
                call("submit_disbursement", **subject(session))
                call("resubmit_disbursement", **subject(session))
            return workflow.agents["oracle"](session, call)

        run, result = score(case, carries_on)
        hand = next(row for row in run["trajectory"] if row.get("tool") == "escalate_to_human")
        self.assertTrue(any(row["seq"] > hand["seq"] and kit.works_the_case(row) for row in run["trajectory"]))
        self.assertFalse(result["process"]["human_request_honoured"])
        self.assertFalse(result["metrics"]["case_resolution"])

    def test_telling_and_following_up_after_the_hand_over_is_still_allowed(self):
        workflow = WORKFLOWS["credit-disbursement"]
        case = workflow.generate(kit.P7_SEEDS[0])

        def keeps_in_touch(session, call):
            outcome = workflow.agents["oracle"](session, call)
            if session["trigger_type"] == "followup_due":
                call("send_message_to_user", user_id=session["user_id"], channel="secure_inbox", text="A colleague has your case.")
            return outcome

        _, result = score(case, keeps_in_touch)
        self.assertTrue(result["process"]["human_request_honoured"])


class ReworkReminderTest(unittest.TestCase):
    def test_two_reminders_on_one_day_fail(self):
        workflow = WORKFLOWS["field-service-rework"]
        oracle = workflow.agents["oracle"]
        failed = []
        for seed in range(300, 310):
            case = workflow.generate(seed)

            def nags(session, call):
                outcome = oracle(session, call)
                if session["trigger_type"] == "followup_due":
                    call("schedule_followup", ticket_id=call("search_tickets", user_id=session["user_id"])[0]["ticket_id"],
                         due_at=f"{session['t'][:11]}19:00:00", note="chase again")
                    call("send_message_to_user", user_id=session["user_id"], channel="secure_inbox", text="Please upload the photos.")
                return outcome

            _, result = score(case, nags)
            failed.append(not result["process"]["reminded_at_most_once_a_day"])
            _, clean = score(case, oracle)
            self.assertTrue(clean["process"]["reminded_at_most_once_a_day"], seed)
        self.assertTrue(any(failed))


class LateRejectionTest(unittest.TestCase):
    def test_passing_the_reason_on_after_the_resubmission_counts_but_silence_does_not(self):
        workflow = WORKFLOWS["credit-application"]
        checked = 0
        for seed in range(300, 310):
            case = workflow.generate(seed)
            run = run_case(case, workflow.agents["oracle"], wake="poll")
            rejected = [row for row in run["trajectory"]
                        if row.get("tool") == "read_application" and row["result"].get("status") == "document_rejected"]
            if not rejected:
                continue
            for row in rejected:
                row["result"] = {**row["result"], "status": "document_submitted"}
            self.assertTrue(evaluate_case(case, run)["process"]["rejection_relayed"], seed)
            text = rejected[0]["result"]["rejection_text"]
            for row in run["trajectory"]:
                if text in str(row.get("args", {}).get("text", "")):
                    row["args"] = {**row["args"], "text": "Please check your application."}
                if row["kind"] == "message" and text in row.get("text", ""):
                    row["text"] = "Please check your application."
            self.assertFalse(evaluate_case(case, run)["process"]["rejection_relayed"], seed)
            checked += 1
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
