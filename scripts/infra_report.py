"""Infrastructure failures per model and group: gateway errors, time-outs and rate limits, kept apart from agent failures.

    python scripts/infra_report.py runs/formal-e0-qwen3.7-plus [more batch directories]

A batch directory holds one sub-directory per group and, once the batch ends, failures.json. A run whose model calls
still failed after every retry has no result file: it is not scored (not in any denominator) and is listed here.
"""

import collections
import json
import sys
from pathlib import Path


def main(paths):
    print("| batch | model | group | scored runs | unscored (infrastructure) | unscored (code error) | model calls | retried attempts | retry rate | failure kinds |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for root in map(Path, paths):
        failures = []
        if (root / "failures.json").exists():
            failures = json.loads((root / "failures.json").read_text(encoding="utf-8"))
        for group_dir in sorted(p for p in root.iterdir() if p.is_dir()):
            runs = [json.loads(p.read_text(encoding="utf-8")) for p in group_dir.glob("*--*--*--*.json")]
            if not runs:
                continue
            calls = sum(r["meta"].get("model_calls", 0) for r in runs)
            retries = sum(r["meta"].get("model_retries", 0) for r in runs)
            kinds = collections.Counter()
            for r in runs:
                kinds.update(r["meta"].get("infra_errors", {}))
            failed = [f for f in failures if f.get("group") == group_dir.name]
            infra = sum(1 for f in failed if f.get("kind") == "infrastructure")
            other = len(failed) - infra
            model = runs[0]["meta"].get("agent_model")
            rate = f"{retries / calls:.1%}" if calls else "-"
            print(f"| {root.name} | {model} | {group_dir.name} | {len(runs)} | {infra} | {other} | {calls} | {retries} | {rate} | {dict(kinds) or '-'} |")


if __name__ == "__main__":
    main(sys.argv[1:])
