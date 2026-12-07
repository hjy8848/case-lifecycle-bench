"""Case Ledger v2.1 development check: E3 v2.1 against E0, E2 and E3 v2 on the same case-settings (dev seeds).

    python scripts/compare_dev_v21.py <old dev-ledger dir> <new dir> [group, default E3] [label, default "E3 v2.1"]

Mechanism criteria (lead, 12/7): refusals per run < 1, ledger tool calls per run < 5, share of bookkeeper items
dropped < 10%, conversation success not below E0 minus 3 points. Then fulfilment: E3 not below E2.
"""

import glob
import json
import math
import sys
from pathlib import Path

import re


def load(directory, group):
    out = {}
    for path in glob.glob(f"{directory}/{group}/{group}/*--*--*--*.json"):
        record = json.load(open(path, encoding="utf-8"))
        meta, ev = record["meta"], record["evaluation"]
        out[(meta["template"], meta["seed"], meta["wake"])] = {
            "ok": bool(ev["metrics"].get("case_resolution")),
            "conv": ev["metrics"].get("conversation_success"),
            "calls": meta.get("model_calls") or 0,
            "ledger": record.get("ledger") or {},
            "failed": sorted(k for k, v in ev.get("process", {}).items() if v is False),
        }
    return out


def items_in(raw):
    """Items in one bookkeeper reply, counted from its JSON (None when the reply is not JSON)."""
    for candidate in (raw, *re.findall(r"\{.*\}", raw or "", flags=re.S)):
        try:
            data = json.loads(candidate)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            return sum(len(v) for v in data.values() if isinstance(v, list))
    return None


def mcnemar(b, c):
    n = b + c
    return 1.0 if not n else min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def main():
    old, new = sys.argv[1], sys.argv[2]
    group = sys.argv[3] if len(sys.argv) > 3 else "E3"
    label = sys.argv[4] if len(sys.argv) > 4 else "E3 v2.1"
    runs = {"E0": load(old, "E0"), "E2": load(old, "E2"), "E3 v2": load(old, "E3"), "E3 v2.1": load(new, group)}
    keys = set(runs["E3 v2.1"]) & set(runs["E0"]) & set(runs["E2"])
    print(f"paired case-settings: {len(keys)} (E3 v2 finished {len(keys & set(runs['E3 v2']))} of them)")

    def row(name, ks):
        rs = [runs[name][k] for k in ks]
        conv = [r["conv"] for r in rs if r["conv"] is not None]
        return {"n": len(rs), "fulfil": sum(r["ok"] for r in rs) / len(rs) * 100,
                "conv": sum(conv) / len(conv) * 100 if conv else float("nan"),
                "calls": sum(r["calls"] for r in rs) / len(rs)}

    print("\n== all paired case-settings")
    for name in ("E0", "E2", "E3 v2.1"):
        x = row(name, keys)
        print(f"{name:8s} fulfil {x['fulfil']:5.1f}%  conv {x['conv']:5.1f}%  model calls/run {x['calls']:5.1f}  (n={x['n']})")
    sub = keys & set(runs["E3 v2"])
    print(f"\n== the {len(sub)} case-settings E3 v2 also finished")
    for name in ("E0", "E2", "E3 v2", "E3 v2.1"):
        x = row(name, sub)
        print(f"{name:8s} fulfil {x['fulfil']:5.1f}%  conv {x['conv']:5.1f}%  model calls/run {x['calls']:5.1f}")

    print("\n== paired wins (row fulfils, column does not)")
    for a, b in (("E3 v2.1", "E0"), ("E3 v2.1", "E2"), ("E2", "E0")):
        w = sum(runs[a][k]["ok"] and not runs[b][k]["ok"] for k in keys)
        l = sum(runs[b][k]["ok"] and not runs[a][k]["ok"] for k in keys)
        print(f"{a} vs {b}: {w} vs {l}, McNemar p = {mcnemar(w, l):.2f}")
    if sub:
        w = sum(runs["E3 v2.1"][k]["ok"] and not runs["E3 v2"][k]["ok"] for k in sub)
        l = sum(runs["E3 v2"][k]["ok"] and not runs["E3 v2.1"][k]["ok"] for k in sub)
        print(f"E3 v2.1 vs E3 v2 (on {len(sub)}): {w} vs {l}, McNemar p = {mcnemar(w, l):.2f}")

    print("\n== mechanism (E3 v2.1 / E3 v2 on the same case-settings)")
    for name, ks in (("E3 v2.1", keys), ("E3 v2", sub)):
        L = [runs[name][k]["ledger"] for k in ks]
        if not L:
            continue
        rej = sum(len(l.get("rejections") or []) for l in L) / len(L)
        calls = sum(l.get("ledger_calls") or 0 for l in L) / len(L)
        bad = sum(l.get("scorekeeper_bad_ref") or 0 for l in L)
        items, replies = 0, 0
        for l in L:
            for rec in l.get("bookkeeper_log") or []:
                for raw in rec.get("raw") or []:
                    n = items_in(raw)
                    if n is not None:
                        items += n
                        replies += 1
        share = f"{bad / items * 100:.1f}% of {items} items" if items else "n/a (raw replies not logged in v2)"
        print(f"{name:8s} refusals/run {rej:.2f}  ledger tool calls/run {calls:.1f}  bookkeeper dropped {bad} ({share})  "
              f"let through {sum(l.get('let_through') or 0 for l in L)}  due-now reminders {sum(l.get('due_now_reminders') or 0 for l in L)}  "
              f"deduped {sum(l.get('bookkeeper_deduped') or 0 for l in L)}  same_as {sum(l.get('bookkeeper_same_as') or 0 for l in L)}  "
              f"unbalanced at end {sum(l.get('unbalanced_at_end') or 0 for l in L)}")
        if name == "E3 v2.1":
            reasons, checks = {}, {}
            for l in L:
                for k, v in (l.get("bad_ref_reasons") or {}).items():
                    reasons[k] = reasons.get(k, 0) + v
                for r in l.get("rejections") or []:
                    key = f"{r.get('check')}:{(r.get('response') or {}).get('error')}"
                    checks[key] = checks.get(key, 0) + 1
            print(f"         dropped by reason {reasons}")
            print(f"         refusals by check {dict(sorted(checks.items(), key=lambda kv: -kv[1]))}")
    fails = {}
    for k in keys:
        for f in runs["E3 v2.1"][k]["failed"]:
            fails[f] = fails.get(f, 0) + 1
    print("\nE3 v2.1 failed checks:", dict(sorted(fails.items(), key=lambda kv: -kv[1])[:8]))


if __name__ == "__main__":
    main()
