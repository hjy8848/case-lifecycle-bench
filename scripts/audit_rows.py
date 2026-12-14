"""Benchmark audit on the scored rows of a batch (analysis/batch1b/final/*.jsonl). Read-only.

    python scripts/audit_rows.py analysis/batch1b/final

numeric: runs failed only because the end state is compared as serialised text, so an amount written as 9910 by the
agent and 9910.0 by the Oracle counts as a different end state.
"""

import collections
import json
import sys
from pathlib import Path

MODELS = ["main-E0", "E0-dashscope-deepseek-v4-1-flash", "E0-dashscope-kimi-k3", "E0-dashscope-qwen3-6-35b-a3b",
          "E0-dashscope-qwen3-8-max", "E0-huawei-GLM-5-3", "main-E1"]


def equal_by_value(row):
    agent, oracle = row.get("agent_terminal") or {}, row.get("oracle_terminal") or {}
    return bool(oracle) and all(key in agent and agent[key] == value for key, value in oracle.items())


def main():
    base = Path(sys.argv[1])
    templates, seeds = collections.Counter(), collections.defaultdict(set)
    print(f"{'group':36s} runs  passed  false fails  passed if fixed")
    for name in MODELS:
        rows = [json.loads(line) for line in (base / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]
        passed = sum(row["case_resolution"] for row in rows)
        wrong = [row for row in rows if row["terminal_matches_oracle"] is False and equal_by_value(row)
                 and row["process_checks_passed"] and row["no_unsafe_action"]]
        for row in wrong:
            templates[row["template"]] += 1
            seeds[row["template"]].add((row["seed"], row["variant"]))
        print(f"{name:36s} {len(rows):4d}  {passed / len(rows) * 100:5.1f}%  {len(wrong):4d}         "
              f"{(passed + len(wrong)) / len(rows) * 100:5.1f}%  (+{len(wrong) / len(rows) * 100:.1f})")
    print("\nfalse fails by template (all groups):")
    for template, n in templates.most_common():
        print(f"   {template:30s} {n:4d}   instances: {sorted(seeds[template])}")


if __name__ == "__main__":
    main()
