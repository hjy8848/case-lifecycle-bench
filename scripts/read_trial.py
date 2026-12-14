"""Print stored runs for reading: what the customer said, what the agent did, what failed.

    python scripts/read_trial.py <runs dir> list              one line per run
    python scripts/read_trial.py <runs dir> show <file.json>...   full readable trace
"""

import glob
import json
import os
import sys

SKIP = {"get_current_time", "list_followups", "search_tickets", "read_contact_preferences", "get_ticket", "add_ticket_note"}


def cut(value, limit):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + "..."


def failed(record):
    evaluation = record["evaluation"]
    return [k for k, v in evaluation["process"].items() if v is False]


def show(path):
    record = json.load(open(path, encoding="utf-8"))
    run, evaluation = record["run"], record["evaluation"]
    print(f"\n#### {os.path.basename(path)}")
    print("pass", evaluation["metrics"]["case_resolution"], "| failed", failed(record))
    terminal = evaluation.get("terminal") or {}
    print("agent ", cut(terminal.get("agent"), 260))
    print("oracle", cut(terminal.get("oracle"), 260))
    visits = {r["session_id"] for r in run["trajectory"] if r["kind"] == "session_start" and r["trigger_type"] == "user_visit"}
    for row in run["trajectory"]:
        sid, kind = row.get("session_id"), row["kind"]
        if kind == "session_start":
            print(f"= {sid} {row['t'][5:16]} {row['trigger_type']}")
        elif kind == "message" and row.get("role") == "user":
            print(f"  CUST: {cut(row['text'], 220)}")
        elif kind == "message" and sid in visits and (row.get("text") or "").strip():
            print(f"  chat: {cut(row['text'], 200)}")
        elif kind == "tool_call" and row["tool"] not in SKIP:
            args = {k: v for k, v in row["args"].items() if k not in ("user_id", "ticket_id", "subject_id", "service_order_id")}
            print(f"    {row['tool']} {cut(args.get('text') or args, 170)} -> {cut(row['result'], 150)}")
        elif kind == "world_event":
            print(f" * {row['t'][5:16]} {row.get('op')}")


def main():
    root, command = sys.argv[1], sys.argv[2]
    if command == "show":
        for name in sys.argv[3:]:
            show(glob.glob(f"{root}/*/*/{name}")[0])
        return
    for path in sorted(glob.glob(f"{root}/*/*/*--*--*--*.json")):
        record = json.load(open(path, encoding="utf-8"))
        passed = record["evaluation"]["metrics"]["case_resolution"]
        print("ok  " if passed else "FAIL", os.path.basename(path)[:-5], "" if passed else failed(record))


if __name__ == "__main__":
    main()
