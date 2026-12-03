"""Leaderboard from rescored rows: all runs per model, and the cases every model has run (fair comparison).

    python scripts/leaderboard.py analysis/batch1/main-E0.rescored.jsonl analysis/batch1/leaderboard/*.jsonl
The main model has three runs; only its first run is used, as every leaderboard model has one.
"""

import glob
import json
import sys


def load(path):
    rows = [json.loads(line) for line in open(path, encoding="utf-8")]
    return [r for r in rows if r["run"] == 1]


def stats(rows):
    conv = [r["conversation_success"] for r in rows if r["conversation_success"] is not None]
    happy = [r for r in rows if r["conversation_success"] == 1]
    resp = sum(r["case_resolution"] for r in rows) / len(rows)
    c = sum(conv) / len(conv)
    return (len(rows), c * 100, resp * 100, (c - resp) * 100,
            sum(not r["case_resolution"] for r in happy) / len(happy) * 100 if happy else float("nan"),
            sum(bool(r["wrongful_closure"]) for r in rows) / len(rows) * 100)


def main():
    paths = [p for arg in sys.argv[1:] for p in glob.glob(arg)]
    models = {}
    for p in paths:
        rows = load(p)
        models[rows[0]["model"]] = rows
    key = lambda r: (r["template"], r["seed"], r["wake"])  # noqa: E731
    common = set.intersection(*({key(r) for r in rows} for rows in models.values()))
    head = f"{'model':32s} {'runs':>5} {'conv':>6} {'resp':>6} {'gap':>6} {'happy-undone':>13} {'wrongful':>9}"
    for title, pick in (("All finished runs", lambda rows: rows), (f"Same {len(common)} case-settings for every model", lambda rows: [r for r in rows if key(r) in common])):
        print(f"\n{title}\n{head}")
        table = sorted(((m, stats(pick(rows))) for m, rows in models.items()), key=lambda x: -x[1][2])
        for m, (n, c, r, g, h, w) in table:
            print(f"{m:32s} {n:5d} {c:6.1f} {r:6.1f} {g:+6.1f} {h:12.1f}% {w:8.1f}%")


if __name__ == "__main__":
    main()
