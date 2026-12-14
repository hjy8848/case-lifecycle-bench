"""Score saved runs again with the current scorer; one row per run.

    python scripts/rescore_rows.py RUN_DIR [RUN_DIR ...] > rows.jsonl

A run whose instance has changed since it was made is left out: its trajectory answers another question.
The Policy the agent saw is the one of that time; only the scoring is current.
"""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from case_lifecycle_bench.evaluation import evaluate_case  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402


def main():
    changed = scored = 0
    for root in sys.argv[1:]:
        for path in sorted(Path(root).rglob("*--*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            meta = record["meta"]
            case = ALL[meta["template"]].generate(meta["seed"])
            if meta.get("customer_mode") == "llm":
                case["customer_mode"] = "llm"
            digest = hashlib.sha256(json.dumps(case, sort_keys=True).encode()).hexdigest()
            if digest != meta["case_sha256"]:
                changed += 1
                continue
            evaluation = evaluate_case(case, record["run"])
            scored += 1
            print(json.dumps({
                "model": meta["agent_model"], "template": meta["template"], "seed": meta["seed"], "wake": meta["wake"],
                "case_resolution": bool(evaluation["metrics"]["case_resolution"]),
                "before": bool(record["evaluation"]["metrics"]["case_resolution"]),
                "failed_checks": sorted(k for k, v in evaluation["process"].items() if v is False),
            }))
    print(f"scored {scored}, left out because the instance changed {changed}", file=sys.stderr)


if __name__ == "__main__":
    main()
