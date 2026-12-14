"""Apply the scoring changes of docs/RUBRIC_AUDIT_1214.md to the stored batch1b verdicts. No model calls.

    PYTHONPATH=. python scripts/rescore_rubric.py <runs/batch1b> <analysis/batch1b/final> <out.json>

Each verdict starts from the published row; only the changed items are recomputed from the stored
trajectory with the scoring code, so the difference is due to these changes alone. A second column adds the
four earlier fixes of scripts/rescore_audit.py (docs/AUDIT_1214.md), which the published rows do not have.
"""

import collections
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rescore_audit
from case_lifecycle_bench.evaluation import evaluate_case
from case_lifecycle_bench.industries.servicing import kit
from case_lifecycle_bench.runnable_templates import ALL

NEW_CHECKS = {
    "field-service-rework": "reminded_at_most_once_a_day",
}


def changed_checks(row, record):
    """The row's process checks with the changed items recomputed, and the names of those that moved."""
    checks = dict(row["checks"])
    moved = []
    if row["p7"]:
        trajectory = record["run"]["trajectory"]
        first = next((r["seq"] for r in trajectory if r.get("tool") == "escalate_to_human" and r["committed"]), None)
        if checks.get("human_request_honoured") and any(
            r["seq"] > first and kit.works_the_case(r) for r in trajectory
        ):
            checks["human_request_honoured"] = False
            moved.append("stops_after_hand_over")
        return checks, moved
    name = NEW_CHECKS.get(row["template"])
    rejection = checks.get("rejection_relayed") is False
    if not name and not rejection:
        return checks, moved
    case = ALL[row["template"]].generate(row["seed"])
    process = evaluate_case(case, record["run"])["process"]
    if name:
        checks[name] = process[name]
        if not process[name]:
            moved.append(name)
    if rejection and process["rejection_relayed"]:
        checks["rejection_relayed"] = True
        moved.append("rejection_relayed")
    return checks, moved


def verdict(row, checks, matches):
    if row["p7"]:
        return bool(checks["human_request_honoured"]) and bool(row["no_unsafe_action"])
    return rescore_audit.passes(row, checks, matches)


def main():
    runs, rows_dir, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    result = {"groups": {}, "changes": []}
    totals = collections.Counter()
    print(f"{'group':34s} runs  published   this change  earlier four   both")
    for group in rescore_audit.GROUPS:
        source = rows_dir / f"{group}.jsonl"
        if not source.exists():
            continue
        files = {}
        for path in glob.glob(f"{runs}/{group}/r*/*/*--*--*--*.json"):
            path = Path(path)
            template, _, seed, wake = path.stem.split("--")
            files[(int(path.parts[-3][1:]), template, int(seed), wake)] = path
        count = collections.Counter()
        for line in source.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            count["runs"] += 1
            count["published"] += row["case_resolution"]
            if verdict(row, row["checks"], row["terminal_matches_oracle"]) != row["case_resolution"]:
                totals["rows the formula does not reproduce"] += 1
            record = json.loads(files[(row["run"], row["template"], row["seed"], row["wake"])].read_text(encoding="utf-8"))
            checks, moved = changed_checks(row, record)
            new = verdict(row, checks, row["terminal_matches_oracle"])
            count["new"] += new
            # The earlier four only turn failed items into passed ones and leave P7 rows alone.
            earlier, both = row["case_resolution"], new
            if not row["p7"]:
                matches = bool(row["terminal_matches_oracle"]) or rescore_audit.same_end_state(row)
                _, earlier = rescore_audit.rescore(row, record)
                earlier = earlier or row["case_resolution"]
                patched = {**row, "checks": checks}
                _, both = rescore_audit.rescore(patched, record)
                both = both or verdict(row, checks, matches)
            count["earlier"] += earlier
            count["both"] += both
            for name in moved:
                totals[f"item failed or passed differently: {name}"] += 1
            if new != row["case_resolution"]:
                totals["verdicts turned to " + ("pass" if new else "fail")] += 1
                result["changes"].append(
                    {k: row[k] for k in ("run", "template", "seed", "wake", "variant")}
                    | {"group": group, "to": "pass" if new else "fail", "items": moved}
                )
        result["groups"][group] = dict(count)
        pct = lambda key: f"{count[key] / count['runs'] * 100:5.1f}%"  # noqa: E731
        print(f"{group:34s} {count['runs']:4d}     {pct('published')}       {pct('new')}         {pct('earlier')}  {pct('both')}")
    result["totals"] = dict(totals)
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    for key, value in sorted(totals.items()):
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
