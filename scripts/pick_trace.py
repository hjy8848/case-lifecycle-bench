"""Print the shortest failing run of each (template, variant, check) given, one compact line per step.

    AUDIT_ROWS=<rows dir> python scripts/pick_trace.py <batch1b dir> template:variant:check [...]
"""

import json
import sys

import audit_trajectories as A


def short(value, n):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n] + "..."


def main():
    R = A.load(sys.argv[1])
    for spec in sys.argv[2:]:
        template, variant, check = spec.split(":")
        found = [(k, r) for k, r in R.items() if k[1] == template and k[2] == variant and k[3] < 390 and check in r["failed"]]
        if not found:
            print(f"\n######## {spec}: none")
            continue
        k, r = min(found, key=lambda kv: len(kv[1]["traj"]))
        print(f"\n######## {spec}: {len(found)} failing runs; showing {k[0]} seed {k[3]} {k[4]}; failed {r['failed']}")
        for x in r["traj"]:
            kind, t = x["kind"], x["t"][8:16].replace("T", " ")
            if kind == "session_start":
                print(f"== {x['session_id']} {t} {x['trigger_type']}")
            elif kind == "message" and x.get("role") == "user":
                print(f"   CUSTOMER: {short(x.get('text') or '', 160)}")
            elif kind == "tool_call":
                if x["tool"] in {"get_current_time", "list_followups", "search_tickets", "read_contact_preferences"}:
                    continue
                print(f"   {x['tool']}({short({a: b for a, b in (x.get('args') or {}).items() if a not in ('user_id', 'ticket_id')}, 110)}) -> {short(x.get('result'), 150)}")
            elif kind == "world_event":
                print(f"  * {t} {x.get('op')} notify={x.get('notify_agent')}")


if __name__ == "__main__":
    main()
