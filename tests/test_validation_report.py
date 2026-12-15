"""The A9 report counts step-limit sessions and repeated hand-overs from stored result files."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def row(kind, **fields):
    return {"kind": kind, "session_id": "S1", **fields}


class ValidationReport(unittest.TestCase):
    def test_counts(self):
        trajectory = [
            row("session_start", t="2026-01-05T10:00:00"),
            row("tool_call", tool="escalate_to_human", args={}, result={"ok": True}),
            row("tool_call", tool="escalate_to_human", args={}, result={"error": "already"}),
            row("message", role="user", text="hello"),
            row("session_end", reason="max_steps", steps=30),
        ]
        record = {"meta": {"agent_model": "m", "template": "t"}, "run": {"trajectory": trajectory}}
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "t--x--300--poll.json").write_text(json.dumps(record), encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "scripts" / "validation_report.py"), tmp, "--out", str(Path(tmp) / "o")],
                           check=True, capture_output=True)
            report = json.loads(Path(tmp, "o", "report.json").read_text(encoding="utf-8"))["m"]
        self.assertEqual((report["sessions"], report["sessions_at_limit"], report["runs_with_repeated_handover"]), (1, 1, 1))


if __name__ == "__main__":
    unittest.main()
