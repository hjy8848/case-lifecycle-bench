"""A visit that is on the script whatever the agent does does not undo the success of the earlier conversation;
a visit that came only because the agent left something undone does."""

import unittest

from case_lifecycle_bench import eval_checks as checks


def chat(session, signal, *, conditional=False):
    return [{"trigger_type": "user_visit", "channel": "chat", "conditional": conditional, "session": session},
            {"user_signal": signal}]


class RevisitScoring(unittest.TestCase):
    def test_a_scripted_second_visit_leaves_the_first_success_alone(self):
        sessions = {"S1": chat("S1", "CONFIRMED"), "S2": chat("S2", "CONFIRMED")}
        self.assertEqual(checks.conversation_success(sessions), 1.0)

    def test_a_visit_caused_by_an_omission_undoes_the_first(self):
        sessions = {"S1": chat("S1", "CONFIRMED"), "S2": chat("S2", "CONFIRMED", conditional=True)}
        self.assertEqual(checks.conversation_success(sessions), 0.5)

    def test_the_second_conversation_still_has_to_end_well_by_itself(self):
        sessions = {"S1": chat("S1", "CONFIRMED"), "S2": chat("S2", "UNRESOLVED")}
        self.assertEqual(checks.conversation_success(sessions), 0.5)


if __name__ == "__main__":
    unittest.main()
