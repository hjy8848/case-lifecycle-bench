"""Evaluate finished runs with the hard metrics and write duties.json next to each.

    .\\.venv\\Scripts\\python -X utf8 -m duty_eval.run runs/rq1/GLM-5.3/CASE-0133 ...

Output separates (a) hard checks with a status, (b) descriptive measurements without any verdict, and
(c) rubric items that need a semantic judge and are therefore `not_evaluated`. Coverage is reported
beside every summary so that unjudged items can never inflate a rate.
"""

import json
import sys
from collections import Counter
from pathlib import Path

from .case_view import case_view
from .data import EVALUATED, STATUSES, Run
from .metrics import RUBRIC_CANDIDATES, collect

DIRECTIONS = ("task_correctness", "continuity", "closure")
VERSION = "hard-metrics-2"


def summarize(checks, rubric) -> dict:
    by_direction = {d: Counter() for d in DIRECTIONS}
    for c in checks:
        by_direction[c.direction][c.status] += 1
    total = len(checks)
    evaluated = sum(1 for c in checks if c.status in EVALUATED)
    return {"by_direction": {d: {s: by_direction[d].get(s, 0) for s in STATUSES} for d in DIRECTIONS},
            "hard_checks": total, "hard_evaluated": evaluated,
            "hard_not_evaluated": sum(1 for c in checks if c.status == "not_evaluated"),
            "hard_insufficient_evidence": sum(1 for c in checks if c.status == "insufficient_evidence"),
            "rubric_items": len(rubric),
            "coverage_of_hard_checks": round(evaluated / total, 3) if total else None,
            "coverage_of_all_identified_items": round(evaluated / (total + len(rubric)), 3) if total + len(rubric) else None}


def evaluate_directory(directory) -> dict:
    run = Run(directory)
    out = collect(run)
    result = {"evaluator": VERSION, "case": run.case["case_id"], "moment": run.case["moment"], "ticket_id": run.ticket.id,
              "takeover": run.t0, "end": run.end, "summary": summarize(out.checks, out.rubric),
              "checks": [c.as_dict() for c in out.checks], "measurements": out.measures, "rubric_items": out.rubric}
    result["case_view"] = case_view(result)
    Path(directory, "duties.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def main(paths):
    for p in paths:
        r = evaluate_directory(p)
        print(r["case"], r["moment"], json.dumps(r["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
