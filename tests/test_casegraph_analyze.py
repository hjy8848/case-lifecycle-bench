"""B9: the analysis reads a B-group result file and counts what the graph and the checks did."""

import json
import tempfile
import unittest
from pathlib import Path

from case_lifecycle_bench.casegraph.analyze import analyse


class AnalyseTest(unittest.TestCase):
    def test_counts(self):
        record = {
            "meta": {"group": "M2", "model_calls": 10},
            "evaluation": {"metrics": {"case_resolution": True}},
            "casegraph": {
                "log": [{"kind": "block"}, {"kind": "remind"}, {"kind": "release"}],
                "readings": [{"read": True, "mapped": "a", "before": None, "before_by": None},
                             {"read": True, "mapped": None, "before": "a", "before_by": "read"},
                             {"read": True, "mapped": "b", "before": "a", "before_by": "action"}],
                "unmapped": [{}], "open_at_end": [],
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "x--resolved--400--poll.json").write_text(json.dumps(record), encoding="utf-8")
            row = analyse([tmp])["M2"]
        self.assertEqual((row["blocks"], row["reminds"], row["releases"]), (1, 1, 1))
        self.assertEqual((row["reads"], row["mapped_reads"], row["contradicted_reads"]), (3, 2, 1))
        self.assertEqual((row["runs_with_a_refusal"], row["refused_runs_that_passed"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
