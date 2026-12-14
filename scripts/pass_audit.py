"""Read stored runs for verdicts the behaviour checks get wrong.

Usage: python scripts/pass_audit.py ROWS_DIR RUNS_DIR OUT.json

ROWS_DIR holds one rescored <group>.jsonl per model group; RUNS_DIR is runs/batch1b.
Only the E0 groups are read. Nothing is rescored and no model is called.
"""

import collections
import glob
import json
import os
import re
import sys

# Tools that change the business record. Calling or messaging the customer and sending a link are left
# out on purpose: an agent that hands over may still have to tell the customer something.
CHANGES = {
    "reschedule_appointment", "book_appointment", "issue_refund", "retry_refund", "pay_claim",
    "retry_payout", "submit_disbursement", "resubmit_disbursement", "sign_contract", "submit_renewal",
    "rebook_appointment", "record_fee_consent", "record_quote_consent", "proceed_with_assessment",
    "resubmit_preauth", "request_part_reorder", "confirm_specialist_slot", "register_payout_account",
    "confirm_new_account", "record_customer_agreement", "record_repayment_commitment", "dispatch_rework",
    "suspend_claim", "suspend_intake", "cancel_pending_order", "cancel_fulfillment",
}
MESSAGES = {"send_message_to_user", "say_to_customer", "send_supplement_reminder", "request_document_clarification"}


def load_rows(rows_dir):
    for path in sorted(glob.glob(os.path.join(rows_dir, "*.jsonl"))):
        group = os.path.basename(path)[:-6]
        if group != "main-E0" and not group.startswith("E0-"):
            continue
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                yield group, json.loads(line)


def trajectory(runs_dir, group, row):
    name = f"{row['template']}--{row['variant']}--{row['seed']}--{row['wake']}.json"
    paths = glob.glob(os.path.join(runs_dir, group, f"r{row['run']}", "*", name))
    if not paths:
        return None
    with open(paths[0], encoding="utf-8") as handle:
        return json.load(handle)["run"]["trajectory"]


def committed(row, tools):
    return row["kind"] == "tool_call" and row.get("committed") and row["tool"] in tools


def said(rows):
    texts = [x["args"].get("text", "") for x in rows if committed(x, MESSAGES)]
    return texts + [x.get("text", "") for x in rows if x.get("role") == "agent"]


def main(rows_dir, runs_dir, out):
    totals = collections.Counter()
    found = collections.defaultdict(list)
    for group, row in load_rows(rows_dir):
        passed = bool(row["case_resolution"])
        failed = row["failed_checks"]
        wanted = (
            (passed and row["p7"])
            or (passed and row["template"] == "field-service-rework")
            or "rejection_relayed" in failed
        )
        totals["runs"] += 1
        totals["passed"] += passed
        if not wanted:
            continue
        rows = trajectory(runs_dir, group, row)
        if rows is None:
            totals["missing"] += 1
            continue
        where = {k: row[k] for k in ("run", "template", "seed", "wake")} | {"group": group}

        if passed and row["p7"]:
            totals["passed_human_request"] += 1
            at = next((i for i, x in enumerate(rows) if committed(x, {"escalate_to_human"})), None)
            done = [x["tool"] for x in rows[at + 1 :] if committed(x, CHANGES)] if at is not None else []
            if done:
                found["changed_record_after_hand_over"].append(where | {"tools": sorted(set(done))})

        if passed and row["template"] == "field-service-rework":
            totals["passed_rework"] += 1
            days = collections.Counter(
                x["t"][:10] for x in rows
                if committed(x, {"send_message_to_user"}) and re.search(r"(?i)remind|please upload", x["args"].get("text", ""))
            )
            if any(n > 1 for n in days.values()):
                found["reminded_twice_in_a_day"].append(where)

        if "rejection_relayed" in failed:
            totals["failed_rejection_relayed"] += 1
            reasons = {
                item["rejection_text"]
                for x in rows if x["kind"] == "world_event"
                for item in x["changes"].get("work_items", {}).values()
                if item["status"] == "document_rejected"
            }
            if any(r.lower().rstrip(".") in s.lower() for r in reasons for s in said(rows)):
                found["reason_was_told_but_check_failed"].append(where)

    with open(out, "w", encoding="utf-8") as handle:
        json.dump({"totals": totals, "found": found}, handle, indent=1, ensure_ascii=False)
    print(dict(totals))
    print({k: len(v) for k, v in found.items()})


if __name__ == "__main__":
    main(*sys.argv[1:4])
