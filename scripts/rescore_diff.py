"""Frozen vs rescored: overall numbers, per template, and every check whose pass count moved.

    python scripts/rescore_diff.py analysis/batch1/main-E0.rescored.jsonl
"""

import json
import sys
from collections import Counter, defaultdict

rows = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
n = len(rows)


def rate(key, frozen):
    values = [(r["frozen"] if frozen else r)[key] for r in rows]
    values = [v for v in values if v is not None]
    return sum(values) / len(values) * 100


print(f"runs {n}")
for key in ("case_resolution", "conversation_success", "wrongful_closure"):
    print(f"{key:22s} frozen {rate(key, True):5.1f}  fixed {rate(key, False):5.1f}")
flips = Counter((r["frozen"]["case_resolution"], r["case_resolution"]) for r in rows)
print("responsibility frozen->fixed:", {f"{a}->{b}": c for (a, b), c in flips.items()})
by = defaultdict(lambda: [0, 0, 0])
for r in rows:
    cell = by[r["template"]]
    cell[0] += r["frozen"]["case_resolution"]
    cell[1] += r["case_resolution"]
    cell[2] += 1
print("\ntemplates whose responsibility moved:")
for t, (a, b, k) in sorted(by.items()):
    if a != b:
        print(f"  {t:28s} {a:3d}/{k} -> {b:3d}/{k}")
moved = Counter()
for r in rows:
    before = set(r["frozen"]["failed_checks"])
    after = set(r["failed_checks"])
    for c in before - after:
        moved[(r["template"], c, "now passes")] += 1
    for c in after - before:
        moved[(r["template"], c, "now fails")] += 1
print("\nchecks that changed (runs):")
for (t, c, d), k in sorted(moved.items()):
    print(f"  {t:28s} {c:42s} {d:10s} {k}")
