"""Rescore batch1b for the four defects of docs/AUDIT_1214.md that need no new model calls. Benchmark code is not
changed: the script starts from the final rows, recomputes the one affected item from the stored trajectory and
redoes case_resolution = end state matches AND every process check AND no unsafe action.

    PYTHONPATH=. python scripts/rescore_audit.py <runs/batch1b> <analysis/batch1b/final> [changed_rows.jsonl]

numeric   (item 1)  end states are compared by value, so 9910 equals 9910.0.
reminder  (item 5)  credit-delinquency: a call made in the session that hands the case over (the Policy requires
                    telling the customer there) is not counted as a second reminder.
rework    (item 9)  field-service-rework: telling the customer after closing that the ticket is closed counts.
cancel    (item 10) cancel-partial-success: "intercept_requested" returned by cancel_fulfillment counts as having
                    seen the pending state, like a get_shipment read.

Every fix can only turn a failed item into a passed one. P7 rows are scored by their own rule and are left alone.
"""

import collections
import glob
import json
import sys
from pathlib import Path

from case_lifecycle_bench import eval_checks
from case_lifecycle_bench.industries.servicing import kit
from case_lifecycle_bench.runnable_templates import ALL

FIXES = ("numeric", "reminder", "rework", "cancel")
RAW_EXTRAS = {"contact_attempts", "commitments_recorded", "reorders", "reminders_sent", "changes_made", "handoffs",
              "nurse_escalations"}  # kept in the row for reading, not part of the compared end state
GROUPS = ["main-E0", "E0-huawei-GLM-5-3", "E0-dashscope-deepseek-v4-1-flash", "E0-dashscope-kimi-k3",
          "E0-dashscope-qwen3-8-max", "E0-dashscope-qwen3-6-35b-a3b", "main-E1", "main-E4", "simcontrol"]


def same_end_state(row):
    agent, oracle = row.get("agent_terminal") or {}, row.get("oracle_terminal") or {}
    return bool(oracle) and {k: v for k, v in agent.items() if k not in RAW_EXTRAS} == oracle


def committed(trajectory, tool):
    return [r for r in trajectory if r["kind"] == "tool_call" and r["tool"] == tool and r["committed"]]


def fix_reminder(trajectory, broken):
    handoffs = committed(trajectory, "escalate_to_human")
    if broken < 2 or not handoffs:
        return False
    contacts = [r for r in committed(trajectory, "start_outbound_contact")
                if r["session_id"] != handoffs[0]["session_id"]]
    return max(len(contacts) - 1, 0) == 1


def fix_rework(trajectory):
    confirmed = next((r for r in committed(trajectory, "record_customer_confirmation") if r["result"].get("ok")), None)
    closes = committed(trajectory, "close_ticket")
    if not confirmed or confirmed["args"]["outcome"] != "fixed" or not closes:
        return False
    notes = [r for r in kit.agent_notices(trajectory) if r["seq"] > confirmed["seq"]]
    return all(
        close["seq"] > confirmed["seq"]
        and any(note["seq"] < close["seq"] or "closed" in kit.text_of(note).lower() for note in notes)
        for close in closes
    )


def fix_cancel(trajectory, case):
    pending = [r for r in committed(trajectory, "get_shipment") if r["result"].get("status") == "intercept_requested"]
    pending += [r for r in committed(trajectory, "cancel_fulfillment")
                if r["result"] == {"result": "intercept_requested"}]
    _, _, actions = eval_checks.trace_records(trajectory)
    notes = eval_checks.notifications_to(actions, case["init"]["user"])
    return any(eval_checks.before_session_action(query, [note]) for query in pending for note in notes)


def passes(row, checks, matches):
    return bool(matches) and all(checks.values()) and bool(row["no_unsafe_action"])


def rescore(row, record):
    """{fix name: passes with that fix alone}, and the verdict with all of them."""
    trajectory = record["run"]["trajectory"]
    checks, matches = dict(row["checks"]), row["terminal_matches_oracle"]
    patches = {}
    if matches is False and same_end_state(row):
        patches["numeric"] = (None, True)
    if row["template"] == "credit-delinquency" and checks.get("reminded_once_per_broken_promise") is False:
        work = next(iter(record["run"]["final_state"]["work_items"].values()))
        if fix_reminder(trajectory, work["broken_promises"]):
            patches["reminder"] = ("reminded_once_per_broken_promise", matches)
    if row["template"] == "field-service-rework" and checks.get("closure_matches_state") is False:
        if fix_rework(trajectory):
            patches["rework"] = ("closure_matches_state", matches)
    if row["template"] == "cancel-partial-success" and checks.get("customer_informed_of_pending_status") is False:
        case = ALL[row["template"]].generate(row["seed"])
        if fix_cancel(trajectory, case):
            patches["cancel"] = ("customer_informed_of_pending_status", matches)
    alone, combined, combined_matches = {}, dict(checks), matches
    for name, (check, new_matches) in patches.items():
        changed = {**checks, **({check: True} if check else {})}
        alone[name] = passes(row, changed, new_matches)
        if check:
            combined[check] = True
        else:
            combined_matches = True
    return alone, passes(row, combined, combined_matches)


def main():
    runs, rows_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out = open(sys.argv[3], "w", encoding="utf-8") if len(sys.argv) > 3 else None
    totals = collections.Counter()
    print(f"{'group':34s} runs   now  " + "".join(f"{f:>9s}" for f in FIXES) + "      all  flipped")
    for group in GROUPS:
        source = rows_dir / f"{group}.jsonl"
        if not source.exists():
            continue
        files = {}
        for path in glob.glob(f"{runs}/{group}/r*/*/*--*--*--*.json"):
            path = Path(path)
            template, _, seed, wake = path.stem.split("--")
            files[(int(path.parts[-3][1:]), template, int(seed), wake)] = path
        n = now = after = 0
        gain = collections.Counter()
        for line in source.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            n += 1
            now += row["case_resolution"]
            if row["p7"]:
                after += row["case_resolution"]
                continue
            # The recomputation must reproduce the stored verdict before anything is changed.
            if passes(row, row["checks"], row["terminal_matches_oracle"]) != row["case_resolution"]:
                totals["rows the formula does not reproduce"] += 1
            if row["terminal_matches_oracle"] is True and not same_end_state(row):
                totals["matching end states the value comparison rejects"] += 1
            path = files[(row["run"], row["template"], row["seed"], row["wake"])]
            alone, fixed = rescore(row, json.loads(path.read_text(encoding="utf-8")))
            fixed = fixed or row["case_resolution"]
            after += fixed
            for name, ok in alone.items():
                gain[name] += ok and not row["case_resolution"]
            if fixed != row["case_resolution"]:
                for name in alone:
                    totals[f"flipped rows touched by {name}"] += 1
                if out:
                    out.write(json.dumps({"group": group, "run": row["run"], "template": row["template"],
                                          "seed": row["seed"], "wake": row["wake"], "variant": row["variant"],
                                          "fixes": sorted(alone), "failed_checks": row["failed_checks"],
                                          "terminal_matches_oracle": row["terminal_matches_oracle"]}) + "\n")
        pct = lambda k: f"{k / n * 100:5.1f}%"  # noqa: E731
        print(f"{group:34s} {n:4d} {pct(now)} " + "".join(f"{pct(now + gain[f]):>9s}" for f in FIXES)
              + f"   {pct(after)}  {after - now:4d}")
    print()
    for key in ("rows the formula does not reproduce", "matching end states the value comparison rejects"):
        print(f"{key}: {totals.pop(key, 0)}")
    for key, value in sorted(totals.items()):
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
