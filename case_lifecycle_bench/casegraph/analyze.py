"""Numbers from finished B-group runs (B9). Offline; no model calls.

    python -m case_lifecycle_bench.casegraph.analyze RUN_DIR [RUN_DIR ...] --out analysis/casegraph/results.json

Per group: runs, case_resolution rate, model calls and prompt size per run.
For the groups that keep a case graph: how well the graph followed the case (reads it mapped to a state, results
it did not recognise, reads that contradicted a state an action had set) and what the checks did (blocks, reminders,
releases past the cap, runs with at least one, and how many of those runs still passed, which is where a refusal
may have been wrong).
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path


def records(dirs):
    for root in dirs:
        for path in sorted(Path(root).rglob("*--*.json")):
            yield json.loads(path.read_text(encoding="utf-8"))


def analyse(dirs):
    groups = defaultdict(lambda: defaultdict(float))
    for record in records(dirs):
        meta = record["meta"]
        g = groups[meta.get("group", meta.get("memory"))]
        passed = bool(record["evaluation"]["metrics"]["case_resolution"])
        g["runs"] += 1
        g["passed"] += passed
        g["model_calls"] += meta.get("model_calls", 0)
        graph = record.get("casegraph")
        if graph is None:
            continue
        log = graph["log"]
        reads = [r for r in graph["readings"] if r["read"]]
        g["graph_runs"] += 1
        g["reads"] += len(reads)
        g["mapped_reads"] += sum(r["mapped"] is not None for r in reads)
        g["unrecognised_results"] += len(graph["unmapped"])
        g["contradicted_reads"] += sum(1 for r in reads if r["mapped"] and r["before_by"] == "action" and r["mapped"] != r["before"])
        for kind in ("block", "remind", "release"):
            count = sum(row["kind"] == kind for row in log)
            g[kind + "s"] += count
        touched = any(row["kind"] in ("block", "remind") for row in log)
        g["runs_with_a_refusal"] += touched
        g["refused_runs_that_passed"] += touched and passed
        g["open_duties_at_end"] += len(graph["open_at_end"])
    out = {}
    for name, g in groups.items():
        row = dict(g)
        row["pass_rate"] = round(g["passed"] / g["runs"], 3)
        row["model_calls_per_run"] = round(g["model_calls"] / g["runs"], 1)
        if g["reads"]:
            row["mapped_share"] = round(g["mapped_reads"] / g["reads"], 3)
        out[name] = row
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dirs", nargs="+")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = analyse(args.dirs)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    for name, row in sorted(result.items()):
        print(name, row)


if __name__ == "__main__":
    main()
