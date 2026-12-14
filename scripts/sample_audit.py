"""Draw the instances people will annotate. Fixed seed; commit this file before running it.

    python scripts/sample_audit.py            # analysis/audit1215/samples.json

A: one instance from every template x outcome cell of the test set (P7 instances are in the pool).
B: 10 instances that every model failed on every run (batch 1b trajectories under the current scorer),
   and 10 where a Policy time limit falls closest to a moment that matters (the horizon, a customer
   visit or a world event), at most one per template.
P: 5 instances in neither, for a trial annotation.
C (trajectories) is drawn later from the frozen runs:  --trajectories rows.jsonl [...]
"""

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from case_lifecycle_bench.environment import run_case  # noqa: E402
from case_lifecycle_bench.lifecycle import _case_time  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402

SEED = 20261214
TEST_SEEDS = (*range(300, 310), 390, 391, 392, 393)
OUT = ROOT / "analysis" / "audit1215"
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")


def population():
    """Every test instance that exists: (template, seed) -> case."""
    cases = {}
    for name, workflow in ALL.items():
        for seed in TEST_SEEDS:
            case = workflow.generate(seed)
            # A template without the added instances returns an ordinary one for those seeds.
            if seed >= 390 and not (case.get("p7_visit") or case.get("review_unchanged")):
                continue
            cases[name, seed] = case
    return cases


def all_models_failed(cases):
    """Instances every model failed on every run, with batch 1b's trajectories scored again by the current
    scorer (scripts/rescore_rows.py, which leaves out instances that have changed since)."""
    results = defaultdict(list)
    for line in (OUT / "rescored.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        results[row["template"], row["seed"]].append((row["model"], row["case_resolution"]))
    models = {model for rows in results.values() for model, _ in rows}
    return sorted(
        key for key, rows in results.items()
        if key in cases and {model for model, _ in rows} == models and not any(ok for _, ok in rows)
    )


def edge_distance(name, case):
    """Hours between the closest Policy time limit and a moment that matters, or None."""
    workflow = ALL[name]
    limits = {int(h) for h in re.findall(r"(\d+)\s*(?:hours|h\b)", workflow.policy)}
    run = run_case(case, lambda session, call: None, wake="poll")
    anchors = set(_ISO.findall(json.dumps({k: v for k, v in case["init"].items() if k != "script"})))
    for row in run["trajectory"]:
        anchors |= set(_ISO.findall(json.dumps(row.get("changes", {}))))
    moments = [_case_time(case["horizon"])]
    moments += [_case_time(row["t"]) for row in (*case["visits"], *case["events"]) if "t" in row]
    gaps = [
        abs((moment - datetime.fromisoformat(anchor)).total_seconds() / 3600 - hours)
        for anchor in anchors for hours in limits for moment in moments
        if moment > datetime.fromisoformat(anchor)
    ]
    return min(gaps) if gaps else None


def draw():
    rng = Random(SEED)
    cases = population()
    cells = defaultdict(list)
    for (name, seed), case in sorted(cases.items()):
        cells[name, case["terminal_variant"]].append((name, seed))
    group_a = [rng.choice(cells[cell]) for cell in sorted(cells)]

    taken = set(group_a)
    failed = [key for key in all_models_failed(cases) if key not in taken]
    group_b1 = sorted(rng.sample(failed, min(10, len(failed))))
    taken |= set(group_b1)

    near = []
    for key in sorted(cases):
        gap = None if key in taken else edge_distance(key[0], cases[key])
        if gap is not None:
            near.append((gap, rng.random(), key))
    group_b2, used = [], set()
    for gap, _, key in sorted(near):
        if key[0] not in used and len(group_b2) < 10:
            group_b2.append(key)
            used.add(key[0])
    taken |= set(group_b2)

    rest = sorted(set(cases) - taken)
    rng.shuffle(rest)
    pilot, used = [], set()
    for key in rest:
        if key[0] not in used and len(pilot) < 5:
            pilot.append(key)
            used.add(key[0])

    items = [(key, group) for group, keys in (("A", group_a), ("B-all-failed", group_b1), ("B-near-limit", group_b2))
             for key in keys]
    rng.shuffle(items)
    rows = [{"id": f"Q{i:02d}", "template": key[0], "seed": key[1], "group": group}
            for i, (key, group) in enumerate(items, 1)]
    rows += [{"id": f"P{i:02d}", "template": key[0], "seed": key[1], "group": "pilot"}
             for i, key in enumerate(sorted(pilot), 1)]
    return rows


def draw_trajectories(paths):
    """C: 100 trajectories spread over model x scored result, plus 30 where the customer was satisfied
    and the responsibility was not fulfilled."""
    rng = Random(SEED)
    rows = [json.loads(line) for path in paths for line in Path(path).read_text(encoding="utf-8").splitlines()]
    rows.sort(key=lambda r: (r["model"], r["template"], r["seed"], r["wake"], r["run"]))
    strata = defaultdict(list)
    for row in rows:
        strata[row["model"], row["case_resolution"]].append(row)
    for group in strata.values():
        rng.shuffle(group)
    picked, depth = [], 0
    while len(picked) < 100 and any(depth < len(g) for g in strata.values()):
        picked += [strata[key][depth] for key in sorted(strata) if depth < len(strata[key])]
        depth += 1
    picked = picked[:100]
    chosen = {id(row) for row in picked}
    satisfied = [r for r in rows if id(r) not in chosen and r["conversation_success"] == 1 and not r["case_resolution"]]
    picked += rng.sample(satisfied, min(30, len(satisfied)))
    rng.shuffle(picked)
    return [{"id": f"T{i:03d}", **{k: row[k] for k in ("model", "group", "template", "seed", "wake", "run")}}
            for i, row in enumerate(picked, 1)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trajectories", nargs="*")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.trajectories:
        path, rows = OUT / "trajectories.json", draw_trajectories(args.trajectories)
    else:
        path, rows = OUT / "samples.json", draw()
    path.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(path, len(rows))


if __name__ == "__main__":
    main()
