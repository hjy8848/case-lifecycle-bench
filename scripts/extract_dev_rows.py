"""Rows of the Case Ledger development run (runs/dev-ledger/<group>/<group>/*.json), with the ledger's own counts.

    python scripts/extract_dev_rows.py runs/dev-ledger E3 > analysis/dev-ledger/E3.jsonl
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_rows import row_of  # noqa: E402

LEDGER_COUNTS = ("rejections", "reminders", "scorekeeper_bad_ref", "ledger_arg_errors", "unbalanced_at_end",
                 "scorekeeper_error", "ledger_calls", "scorekeeper_calls")


def size(value):
    return len(value) if isinstance(value, (list, dict)) else (value or 0)


if __name__ == "__main__":
    root, group = Path(sys.argv[1]), sys.argv[2]
    for path in sorted((root / group / group).glob("*--*--*--*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        row = row_of(record, path)
        row["group"], row["run"] = group, 1
        ledger = record.get("ledger") or {}
        if ledger:
            row["ledger"] = {k: size(ledger.get(k)) for k in LEDGER_COUNTS}
            row["ledger"]["entries"] = size(ledger.get("entries"))
            row["ledger"]["statement_tokens_mean"] = ledger.get("statement_tokens_mean")
            row["ledger"]["rejections_by_check"] = {}
            for item in ledger.get("rejections") or []:
                key = f"{item.get('check')}:{(item.get('response') or {}).get('error')}"
                row["ledger"]["rejections_by_check"][key] = row["ledger"]["rejections_by_check"].get(key, 0) + 1
        print(json.dumps(row, ensure_ascii=False))
