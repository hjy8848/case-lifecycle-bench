"""Evaluate finished runs and write duties.json next to each.

    .\\.venv\\Scripts\\python -X utf8 -m duty_eval.run runs/rq1/GLM-5.3/CASE-0133 ...
"""

import json
import sys
from collections import Counter
from pathlib import Path

from .data import Run
from .rules import evaluate

DIRECTIONS = ("task_correctness", "continuity", "closure")
STATUSES = ("fulfilled", "pending_reasonable", "unfulfilled", "violated", "insufficient_evidence")


def summarize(duties) -> dict:
    table = {d: Counter() for d in DIRECTIONS}
    for duty in duties:
        table[duty.direction][duty.status] += 1
    return {d: {s: table[d].get(s, 0) for s in STATUSES} for d in DIRECTIONS}


def evaluate_directory(directory) -> dict:
    run = Run(directory)
    duties = evaluate(run)
    result = {"case": run.case["case_id"], "moment": run.case["moment"], "ticket_id": run.ticket.id,
              "takeover": run.t0, "end": run.end, "summary": summarize(duties),
              "duties": [d.as_dict() for d in duties]}
    Path(directory, "duties.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def main(paths):
    for p in paths:
        r = evaluate_directory(p)
        print(r["case"], r["moment"], json.dumps(r["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
