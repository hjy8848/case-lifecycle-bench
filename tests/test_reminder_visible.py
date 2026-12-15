"""A reminder sent during a customer's visit reaches the simulated customer like any other message."""

import unittest

from case_lifecycle_bench.model_agent import _reaches_customer


class ReminderReachesCustomer(unittest.TestCase):
    def test_document_reminder_in_a_visit(self):
        session = {"user_id": "PAT-1"}
        for tool in ("send_document_reminder", "send_supplement_reminder"):
            self.assertTrue(_reaches_customer(tool, {"user_id": "PAT-1", "text": "Please send the form."}, {"ok": True}, session))

    def test_reminder_to_someone_else_or_empty_does_not(self):
        session = {"user_id": "PAT-1"}
        self.assertFalse(_reaches_customer("send_document_reminder", {"user_id": "PAT-2", "text": "x"}, {}, session))
        self.assertFalse(_reaches_customer("send_document_reminder", {"user_id": "PAT-1", "text": " "}, {}, session))


if __name__ == "__main__":
    unittest.main()
