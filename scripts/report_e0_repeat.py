"""E0 repeated runs (12/9): how much E0 moves, and what that does to the ledger comparisons.

    python scripts/report_e0_repeat.py <runs/e0-repeat dir>      (needs analyze_ledger_trajectories.py beside it)

Runs used: r1, r2, r3 (new, seeds 400-404) plus the two earlier E0 runs on the same case-settings:
  old-a  dev-ledger E0 (12/7, seeds 400-409)    old-b  dev-402 qwen-E0 (12/8, seeds 402-404)
"""

import glob
import os
import random
import sys

import analyze_ledger_trajectories as ala

SEEDS = {"400", "401", "402", "403", "404"}


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def main():
    base = sys.argv[1]
    runs = {}
    for name in sorted(os.listdir(base)):
        d = f"{base}/{name}/E0"
        if os.path.isdir(d):
            runs[name] = {k: r for k, r in ala.load(d).items() if k[2] in SEEDS}
    old_a = {k: r for k, r in ala.load(f"{ala.P}/CaseLifecycleBench-67b12e1/runs/dev-ledger/E0/E0").items() if k[2] in SEEDS}
    old_b = {k: r for k, r in ala.load(f"{ala.P}/CaseLifecycleBench-6daa913/runs/dev-402/qwen-E0/E0").items() if k[2] in SEEDS}
    runs["old-a (12/7)"] = old_a
    runs["old-b (12/8)"] = old_b

    print("== fulfilment of each E0 run")
    for n, r in runs.items():
        seeds = sorted({k[2] for k in r})
        print(f"   {n:14s} {len(r):4d} runs  seeds {','.join(seeds):16s} fulfilment {mean(x['ok'] for x in r.values()) * 100:5.1f}%  "
              f"conversation {mean(x['conv'] for x in r.values() if x['conv'] is not None) * 100:5.1f}%")

    names = list(runs)
    print("\n== cases that differ between two E0 runs (same case-settings): flipped / compared")
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ks = set(runs[a]) & set(runs[b])
            if ks:
                f = sum(runs[a][k]["ok"] != runs[b][k]["ok"] for k in ks)
                print(f"   {a:14s} vs {b:14s} {f:3d} / {len(ks):3d} = {f / len(ks) * 100:4.1f}%")

    common = set.intersection(*[set(runs[n]) for n in names if n.startswith("r")])
    print(f"\n== per case-setting stability over r1-r3 ({len(common)} case-settings finished in all three)")
    cnt = {0: 0, 1: 0, 2: 0, 3: 0}
    for k in common:
        cnt[sum(runs[n][k]["ok"] for n in names if n.startswith("r"))] += 1
    print(f"   passes in 0/3: {cnt[0]}   1/3: {cnt[1]}   2/3: {cnt[2]}   3/3: {cnt[3]}  "
          f"(only {cnt[0] + cnt[3]} of {len(common)} always give the same result)")

    # E0 pass probability per case-setting from all runs that cover it
    keys = set().union(*[set(r) for r in runs.values()])
    p = {k: mean(r[k]["ok"] for r in runs.values() if k in r) for k in keys}
    print("\n== ledger versions against the E0 average (E0 pass rate of the same case-setting over all E0 runs)")
    print("   difference = mean over case-settings of (version ok - E0 pass rate); bootstrap 95% interval over case-settings")
    random.seed(0)
    for name in ("E2", "E3v2", "E3v21", "E3S", "E3S221"):
        v, _, _ = ala.pairs(name)
        ks = [k for k in v if k in p and k[2] in SEEDS]
        d = [v[k]["ok"] - p[k] for k in ks]
        if not d:
            continue
        boots = sorted(mean(random.choice(d) for _ in d) for _ in range(2000))
        print(f"   {name:7s} n={len(d):3d}  version {mean(v[k]['ok'] for k in ks) * 100:5.1f}%  E0 average {mean(p[k] for k in ks) * 100:5.1f}%  "
              f"difference {mean(d) * 100:+5.1f} points  [{boots[50] * 100:+5.1f}, {boots[1949] * 100:+5.1f}]")
        # the same interval resampling whole cases: seeds and notification modes of one case are not independent
        by_case = {}
        for k in ks:
            by_case.setdefault(k[0], []).append(v[k]["ok"] - p[k])
        groups = list(by_case.values())
        boots = sorted(mean(x for g in random.choices(groups, k=len(groups)) for x in g) for _ in range(2000))
        print(f"   {'':7s} resampling the {len(groups)} cases as blocks: [{boots[50] * 100:+5.1f}, {boots[1949] * 100:+5.1f}]")


if __name__ == "__main__":
    main()
