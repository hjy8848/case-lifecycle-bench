"""Pick the RQ1 cases: two per take-over moment, by a seeded draw that never looks at any model's results.

    .\\.venv\\Scripts\\python -X utf8 -m observation.rq1.select_cases
"""

import hashlib
import json
import random
from pathlib import Path

from commerce_world.benchmark.sampling import MOMENTS, read_index

RUN = Path("runs/world-42-v3")
SEED = 20260601
PER_MOMENT = 2
OUT = Path("observation/rq1/selection.json")


def main():
    rows = [r for r in read_index(RUN) if r["snapshot"]]
    rng = random.Random(SEED)
    chosen = []
    for moment in MOMENTS:
        pool = sorted((r for r in rows if r["moment"] == moment), key=lambda r: r["case_id"])
        for row in rng.sample(pool, PER_MOMENT):
            data = (RUN / row["snapshot"]).read_bytes()
            chosen.append({"moment": moment, "case_id": row["case_id"], "snapshot": str(RUN / row["snapshot"]),
                           "snapshot_sha256": hashlib.sha256(data).hexdigest(), "time": row["time_text"],
                           "issue": row["initial_issue"], "goal": row["initial_goal"], "profile": row["profile"],
                           "observe_days": row["observe_days"], "pool_size": len(pool)})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "seed": SEED, "per_moment": PER_MOMENT, "source_world": str(RUN), "world_seed": 42, "world_days": 90,
        "method": "for each moment in sampling.MOMENTS: random.Random(seed).sample(sorted case ids with a snapshot, 2); "
                  "the draws run in MOMENTS order from one generator; no model output was consulted",
        "cases": chosen}, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in chosen:
        print(c["moment"], c["case_id"], c["issue"], c["goal"], c["observe_days"], c["snapshot_sha256"][:12])


if __name__ == "__main__":
    main()
