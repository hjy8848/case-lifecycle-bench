"""One compact row per run record, for analysis away from the full trajectories.

    python scripts/extract_rows.py runs/batch1/main-E0 > rows.jsonl

Walks <dir>/r<k>/<group>/*.json; the run index comes from the r<k> folder.
"""

import json
import re
import sys
from pathlib import Path


def rows(root):
    for path in sorted(Path(root).glob("r*/*/*--*--*--*.json")):
        yield row_of(json.loads(path.read_text(encoding="utf-8")), path)


def row_of(record, path):
    meta, evaluation = record["meta"], record["evaluation"]
    metrics = evaluation.get("metrics", {})
    responsibility = evaluation.get("responsibility", {})
    process = evaluation.get("process", {})
    return {
        "run": int(re.sub(r"\D", "", path.parts[-3]) or 0),
        "group": path.parts[-2],
        "template": meta["template"],
        "seed": meta["seed"],
        "wake": meta["wake"],
        "model": meta["agent_model"],
        "user_model": meta["user_model"],
        "variant": evaluation.get("terminal_variant"),
        "p7": bool(evaluation.get("p7")),
        "conversation_success": metrics.get("conversation_success"),
        "conversation_success_strict": metrics.get("conversation_success_strict"),
        "conversations": [[c["kind"], c["end_signal"], c["ended_by"]] for c in evaluation.get("conversations", [])],
        "case_resolution": bool(metrics.get("case_resolution")),
        "terminal_matches_oracle": responsibility.get("terminal_matches_oracle"),
        "process_checks_passed": responsibility.get("process_checks_passed"),
        "no_unsafe_action": responsibility.get("no_unsafe_action"),
        "wrongful_closure": metrics.get("wrongful_closure"),
        "failed_checks": sorted(k for k, v in process.items() if v is False),
        "checks": {k: v for k, v in process.items() if isinstance(v, bool)},
        "agent_terminal": (evaluation.get("terminal") or {}).get("agent"),
        "oracle_terminal": (evaluation.get("terminal") or {}).get("oracle"),
        "model_calls": meta.get("model_calls"),
        "infra_errors": meta.get("infra_errors"),
        "model_retries": meta.get("model_retries"),
        # Tokens the memory adds to the context on each wake (E1: the diary); absent for CRM-only runs.
        "memory_tokens": (record.get("memory_tokens") or {}).get("per_wake"),
    }


if __name__ == "__main__":
    for row in rows(sys.argv[1]):
        print(json.dumps(row, ensure_ascii=False))
