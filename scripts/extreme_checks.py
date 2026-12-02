"""Join the model's per-template check pass rates with the scripted-agent audit and flag what needs a look.

    python scripts/extreme_checks.py analysis/batch1/main-E0.jsonl analysis/batch1/check_audit.json
"""

import json
import sys
from collections import defaultdict


def frac(s):
    p, n = map(int, s.split("/"))
    return p, n


def main():
    rows = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
    audit = json.load(open(sys.argv[2], encoding="utf-8-sig"))
    model = defaultdict(lambda: [0, 0])
    for r in rows:
        for k, v in r["checks"].items():
            model[(r["template"], k)][0] += v
            model[(r["template"], k)][1] += 1
    out = []
    for (t, k), (p, n) in sorted(model.items()):
        rate = p / n
        if 0.05 <= rate <= 0.99:
            continue
        agents = audit.get(t, {}).get(k, {})
        failing = sorted(a for a, s in agents.items() if frac(s)[0] < frac(s)[1])
        dn = agents.get("do-nothing") or agents.get("do_nothing")
        ch = agents.get("chatty")
        if rate < 0.05:
            flag = "low: read trajectories"
        elif not agents:
            flag = "not in scripted audit"
        elif not failing:
            flag = "NO scripted agent fails it on the test instances"
        elif ch and dn and frac(ch)[0] > frac(dn)[0]:
            flag = "an empty message passes it where doing nothing fails"
        elif failing == ["chatty"] or set(failing) <= {"chatty", "do-nothing", "do_nothing"}:
            flag = "only inaction fails it"
        else:
            flag = "discriminates"
        out.append({"template": t, "check": k, "model": f"{p}/{n}", "oracle": agents.get("oracle"),
                    "do_nothing": dn, "chatty": ch, "failed_by": failing, "flag": flag})
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
