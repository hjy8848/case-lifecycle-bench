"""Dev check on seeds 402-404 (lead, 12/8): two models x E0, E3S. Prints a markdown table.

    python scripts/report_dev402.py <runs/dev-402 dir> [--partial]

Streams are <model>-<group> (qwen-E0, qwen-E3S, glm-E0, glm-E3S). Per model: fulfilment, conversation success,
fulfilment by outcome (resolve / wait / escalate), paired wins/losses of E3S over E0 with McNemar p, and for E3S
the bookkeeper drop rate and ledger tool calls per run. With --partial, only case-settings both groups finished.
"""

import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from compare_dev_v21 import items_in, mcnemar  # noqa: E402

MODELS = (("qwen", "Qwen3.7-Plus"), ("glm", "GLM-5.3"))
OUTCOMES = ("resolve", "wait", "escalate")


def load(directory, stream, group):
    out = {}
    for path in glob.glob(f"{directory}/{stream}/{group}/*--*--*--*.json"):
        template, outcome, seed, wake = os.path.basename(path)[:-5].rsplit("--", 3)
        record = json.load(open(path, encoding="utf-8"))
        ev = record["evaluation"]
        out[(template, outcome, seed, wake)] = {
            "ok": bool(ev["metrics"].get("case_resolution")),
            "conv": ev["metrics"].get("conversation_success"),
            "ledger": record.get("ledger") or {},
        }
    return out


def pct(rs, field="ok"):
    vals = [r[field] for r in rs if r[field] is not None]
    return f"{sum(vals) / len(vals) * 100:.1f}" if vals else "-"


def main():
    directory = sys.argv[1]
    lines = ["| Model | Group | n | Fulfilment | Conversation | Resolve | Wait | Escalate | E3S vs E0 (W-L, p) "
             "| Bookkeeper dropped | Ledger calls/run |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    notes = []
    for short, name in MODELS:
        e0, e3s = load(directory, f"{short}-E0", "E0"), load(directory, f"{short}-E3S", "E3S")
        keys = sorted(set(e0) & set(e3s))
        if not keys:
            notes.append(f"{name}: no paired runs yet (E0 {len(e0)}, E3S {len(e3s)})")
            continue
        if len(keys) < 120:
            notes.append(f"{name}: {len(keys)} of 120 paired (E0 {len(e0)}, E3S {len(e3s)} done)")
        w = sum(e3s[k]["ok"] and not e0[k]["ok"] for k in keys)
        l = sum(e0[k]["ok"] and not e3s[k]["ok"] for k in keys)
        for group, runs in (("E0", e0), ("E3S", e3s)):
            rs = [runs[k] for k in keys]
            by = [pct([runs[k] for k in keys if k[1].startswith(o)]) for o in OUTCOMES]
            paired = f"{w}-{l}, p {mcnemar(w, l):.2f}" if group == "E3S" else ""
            drop = calls = ""
            if group == "E3S":
                L = [r["ledger"] for r in rs]
                bad = sum(x.get("scorekeeper_bad_ref") or 0 for x in L)
                items = sum(n for x in L for rec in x.get("bookkeeper_log") or [] for raw in rec.get("raw") or []
                            if (n := items_in(raw)) is not None)
                drop = f"{bad / items * 100:.1f}% ({bad}/{items})" if items else "-"
                calls = f"{sum(x.get('ledger_calls') or 0 for x in L) / len(L):.1f}"
                reasons = {}
                for x in L:
                    for k2, v in (x.get("bad_ref_reasons") or {}).items():
                        reasons[k2] = reasons.get(k2, 0) + v
                notes.append(f"{name} E3S dropped by reason: {reasons}")
            lines.append(f"| {name} | {group} | {len(rs)} | {pct(rs)} | {pct(rs, 'conv')} | {by[0]} | {by[1]} | {by[2]} "
                         f"| {paired} | {drop} | {calls} |")
    outcomes = sorted({k[1] for s, _ in MODELS for k in load(directory, f"{s}-E0", "E0")})
    print("\n".join(lines))
    print("\nOutcomes seen:", outcomes)
    for n in notes:
        print("-", n)


if __name__ == "__main__":
    main()
