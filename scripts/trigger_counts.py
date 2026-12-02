"""How often did the conditions behind conditional checks arise? Per template: runs that used each tool, and
runs in which a read returned each status.

    python scripts/trigger_counts.py runs/batch1/main-E0 > trigger_counts.json
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def main():
    tools, statuses, runs = defaultdict(Counter), defaultdict(Counter), Counter()
    for path in sorted(Path(sys.argv[1]).glob("r*/*/*--*--*--*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        template = record["meta"]["template"]
        runs[template] += 1
        used, seen = set(), set()
        for row in record["run"]["trajectory"]:
            if row.get("kind") == "tool_call" and row.get("committed", True):
                used.add(row["tool"])
                result = row.get("result")
                if isinstance(result, dict) and isinstance(result.get("status"), str):
                    seen.add(f"{row['tool']}:{result['status']}")
        tools[template].update(used)
        statuses[template].update(seen)
    print(json.dumps({t: {"runs": runs[t], "tools": dict(tools[t]), "read_statuses": dict(statuses[t])} for t in sorted(runs)}, indent=1))


if __name__ == "__main__":
    main()
