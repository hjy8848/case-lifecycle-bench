"""Rehearsal of the B runner with a stub gateway: every group runs end to end and writes a result file.
No model is called. The stub agent ends each session at once, so this tests the plumbing, not the method."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from case_lifecycle_bench.casegraph import run
from case_lifecycle_bench.casegraph.groups import GROUPS


class StubGateway:
    def __init__(self, *args, **kwargs):
        self.calls, self.retries, self.infra = 0, 0, {}

    def reply(self, model, messages, tools=None):
        self.calls += 1
        call = {"id": f"c{self.calls}", "type": "function", "function": {"name": "end_session", "arguments": "{}"}}
        return {"content": "", "tool_calls": [call]}


class RunnerRehearsal(unittest.TestCase):
    def test_every_group_runs_and_is_reused(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(run, "ChatGateway", StubGateway), \
                mock.patch.object(run, "_customer_reply", lambda *a, **k: "LEFT"):
            out = Path(tmp)
            for group in GROUPS:
                record = run.run_one("field-service-repair", 400, "poll", "m", "m", "http://stub", out, group=group)
                self.assertEqual(record["meta"]["group"], group)
                self.assertIn("case_resolution", record["evaluation"]["metrics"])
                self.assertEqual("casegraph" in record, group in ("B3", "M1", "M2"))
                again = run.run_one("field-service-repair", 400, "poll", "m", "m", "http://stub", out, group=group)
                self.assertEqual(again["case_id"], record["case_id"])
            self.assertEqual(len(list(out.rglob("*--*.json"))), len(GROUPS))

    def test_test_seeds_are_refused_before_the_freeze(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(run, "ChatGateway", StubGateway):
            with self.assertRaises(ValueError):
                run.run_one("field-service-repair", 300, "poll", "m", "m", "http://stub", Path(tmp), group="M2")


if __name__ == "__main__":
    unittest.main()
