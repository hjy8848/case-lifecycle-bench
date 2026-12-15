"""A9 numbers from finished runs: step-limit share, repeated hand-overs, and a sample of the simulated customer.

    python scripts/validation_report.py RUN_DIR [RUN_DIR ...] --out analysis/a9

Reads the result files (`{template}--{variant}--{seed}--{wake}.json`) under each directory.
Writes report.json and customer_sample.json. Nothing here calls a model.

- Step limit: sessions whose end reason is max_steps, out of all sessions. The plan raises the limit from 30 to 40
  if the main model is above 3%.
- Repeated hand-overs: cases with two or more escalate_to_human calls (the first plan's baseline was 181 across the
  old batches; the old count was made before a hand-over showed on the ticket).
- Customer sample: 100 customer turns, spread over templates, each with the scripted goal and the customer's reply,
  for reading against the script.
"""

import argparse
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

SEED = 20261215


def records(dirs):
    for root in dirs:
        for path in sorted(Path(root).rglob("*--*.json")):
            yield path, json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dirs", nargs="+")
    parser.add_argument("--out", type=Path, default=Path("analysis/a9"))
    args = parser.parse_args()
    sessions, limited, runs_limited = Counter(), Counter(), Counter()
    runs, repeated, handovers = Counter(), Counter(), Counter()
    turns = defaultdict(list)
    for path, record in records(args.dirs):
        model = record["meta"]["agent_model"]
        template = record["meta"]["template"]
        trajectory = record["run"]["trajectory"]
        runs[model] += 1
        hit = False
        for row in trajectory:
            if row["kind"] == "session_end":
                sessions[model] += 1
                if row.get("reason") == "max_steps":
                    limited[model] += 1
                    hit = True
        runs_limited[model] += hit
        calls = [r for r in trajectory if r["kind"] == "tool_call" and r["tool"] == "escalate_to_human"]
        handovers[model] += len(calls)
        repeated[model] += len(calls) >= 2
        for row in trajectory:
            if row["kind"] == "message" and row.get("role") == "user":
                turns[template].append({"file": path.name, "model": model, "session": row["session_id"], "text": row["text"]})
    rng = random.Random(SEED)
    templates = sorted(turns)
    sample = []
    per = max(1, 100 // max(len(templates), 1))
    for template in templates:
        rows = turns[template]
        sample += [{"template": template, **row} for row in rng.sample(rows, min(per, len(rows)))]
    report = {
        model: {
            "runs": runs[model], "sessions": sessions[model], "sessions_at_limit": limited[model],
            "share_of_sessions": round(limited[model] / sessions[model], 4) if sessions[model] else None,
            "runs_with_a_limit_hit": runs_limited[model],
            "escalate_calls": handovers[model], "runs_with_repeated_handover": repeated[model],
        }
        for model in runs
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    (args.out / "customer_sample.json").write_text(json.dumps(sample, ensure_ascii=False, indent=1), encoding="utf-8")
    for model, row in report.items():
        print(model, row)


if __name__ == "__main__":
    main()
