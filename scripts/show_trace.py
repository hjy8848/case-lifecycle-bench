"""Print one stored run compactly: what woke each session, what the agent did, what was said.

    python scripts/show_trace.py <run.json> [--full]
"""

import json
import sys


def short(value, n):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n] + "..."


def main():
    d = json.load(open(sys.argv[1], encoding="utf-8"))
    full = "--full" in sys.argv
    meta = d["meta"]
    print(f"### {meta['template']} seed {meta['seed']} {meta['wake']}  pass={d['observed']['case_resolution']}")
    print("outcome:", json.dumps(d["evaluation"]["outcome"]))
    print("failed process checks:", [k for k, v in d["evaluation"]["process"].items() if v is False])
    for r in d["run"]["trajectory"]:
        kind, t = r["kind"], r["t"][5:16].replace("T", " ")
        if kind == "session_start":
            print(f"\n== {r['session_id']} {t} {r['trigger_type']} {r.get('channel', '')}")
        elif kind == "session_end":
            print(f"   -- end: {r.get('reason')} signal={r.get('user_signal')}")
        elif kind == "message":
            if r.get("role") == "user" or full:
                print(f"   {r.get('role')}: {short(r.get('text') or '', 260)}")
        elif kind == "tool_call":
            print(f"   {r['tool']}({short(r.get('args'), 200)}) -> {short(r.get('result'), 200 if not full else 500)}")
        elif kind == "world_event":
            print(f"  * world {t} {r.get('event_id')} {r.get('op')} notify={r.get('notify_agent')} {short(r.get('changes'), 220)}")


if __name__ == "__main__":
    main()
