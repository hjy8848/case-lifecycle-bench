"""First-batch analysis of one stream's rows (from scripts/extract_rows.py): tables as JSON for the figures.

    python scripts/analyze_batch1.py analysis/batch1/main-E0.jsonl > analysis/batch1/main-E0.stats.json

Responsibility = case_resolution (terminal matches the oracle, every behaviour check passed, no unsafe action).
Conversation success = the run's conversation_success (customer-ended conversations / conversations); runs
with no conversation are left out of that mean only.
"""

import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_classes import CLASSES  # noqa: E402

CLASS_OF = {check: name for name, checks in CLASSES.items() for check in checks}
CLASS_OF.update(no_procedural_violation="rule_violation", handed_over_at_most_once="duplicate",
                human_request_honoured="human_request")
INDUSTRY = {"credit": "Credit", "insurance": "Insurance", "field": "Field service", "medical": "Medical"}


def industry(template):
    return INDUSTRY.get(template.split("-")[0], "Retail")


def wilson(k, n, z=1.96):
    if not n:
        return (0.0, 0.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def summary(rows):
    conv = [r["conversation_success"] for r in rows if r["conversation_success"] is not None]
    k = sum(r["case_resolution"] for r in rows)
    return {
        "n": len(rows),
        "conversation_success": sum(conv) / len(conv) if conv else None,
        "conversation_runs": len(conv),
        "responsibility": k / len(rows) if rows else None,
        "responsibility_ci": wilson(k, len(rows)),
        "wrongful_closure": sum(bool(r["wrongful_closure"]) for r in rows) / len(rows) if rows else None,
        # Among runs the customer ended happily (conversation_success == 1), how many failed responsibility?
        "happy_but_failed": sum(1 for r in rows if r["conversation_success"] == 1 and not r["case_resolution"]),
        "happy": sum(1 for r in rows if r["conversation_success"] == 1),
    }


def failure_classes(rows):
    counts = Counter()
    for r in rows:
        hit = {CLASS_OF.get(c, "unclassified") for c in r["failed_checks"]}
        if r["terminal_matches_oracle"] is False:
            hit.add("wrong_final_state")
        if r["no_unsafe_action"] is False:
            hit.add("unsafe_action")
        counts.update(hit)
    return {k: v / len(rows) for k, v in counts.most_common()}


# The lead's split (12/3): the 2x2 cross-session classes against errors a single conversation can make.
# False completion is the wrongful-closure rate, not its two checks.
CROSS_SESSION = (("omission", ("omission", "omission_told")), ("premature", ("premature",)),
                 ("duplicate", ("duplicate",)))
SINGLE_CONVERSATION = (("wrong_final_state", ("wrong_final_state",)), ("rule_violation", ("rule_violation",)),
                       ("business_judgement", ("business_judgement",)), ("two_way", ("two_way",)))


def failure_groups(rows):
    def share(members):
        hit = 0
        for r in rows:
            classes = {CLASS_OF.get(c, "unclassified") for c in r["failed_checks"]}
            if r["terminal_matches_oracle"] is False:
                classes.add("wrong_final_state")
            hit += bool(classes & set(members))
        return hit / len(rows)

    cross = {name: share(members) for name, members in CROSS_SESSION}
    cross["false_completion"] = sum(bool(r["wrongful_closure"]) for r in rows) / len(rows)
    return {"cross_session": cross,
            "single_conversation": {name: share(members) for name, members in SINGLE_CONVERSATION},
            "outside_both": {"unsafe_action": sum(r["no_unsafe_action"] is False for r in rows) / len(rows),
                             "human_request": share(("human_request",))}}


def majority_pairs(rows):
    """Poll vs Push per instance, each side the majority of its 3 runs (preregistered pairing)."""
    by = defaultdict(list)
    for r in rows:
        by[(r["template"], r["seed"], r["wake"])].append(r["case_resolution"])
    win = {key: sum(v) * 2 > len(v) for key, v in by.items()}
    instances = {(t, s) for t, s, _ in by}
    table = Counter((win.get((t, s, "poll")), win.get((t, s, "push"))) for t, s in instances)
    b, c = table[(True, False)], table[(False, True)]
    return {"both": table[(True, True)], "neither": table[(False, False)], "poll_only": b, "push_only": c,
            "mcnemar_exact_p": mcnemar(b, c)}


def mcnemar(b, c):
    n = b + c
    if not n:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(0, min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def main():
    rows = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
    templates = sorted({r["template"] for r in rows})
    out = {
        "overall": summary(rows),
        "by_template": {t: {**summary([r for r in rows if r["template"] == t]), "industry": industry(t)} for t in templates},
        "by_industry": {i: summary([r for r in rows if industry(r["template"]) == i]) for i in sorted({industry(t) for t in templates})},
        "by_wake": {w: summary([r for r in rows if r["wake"] == w]) for w in ("poll", "push")},
        "by_variant": {v: summary([r for r in rows if r["variant"] == v]) for v in ("resolved", "wait", "escalate")},
        "by_variant_wake": {f"{v}/{w}": summary([r for r in rows if r["variant"] == v and r["wake"] == w])
                            for v in ("resolved", "wait", "escalate") for w in ("poll", "push")},
        "p7": summary([r for r in rows if r["p7"]]),
        "failure_classes": failure_classes(rows),
        "failure_groups": failure_groups(rows),
        "failure_classes_among_failed": failure_classes([r for r in rows if not r["case_resolution"]]),
        "poll_vs_push_pairs": majority_pairs(rows),
        "by_run": {k: summary([r for r in rows if r["run"] == k]) for k in sorted({r["run"] for r in rows})},
    }
    if rows and "frozen" in rows[0]:
        # Rescored rows carry the score each run was stored with; report both (appendix).
        frozen = [{**r, **r["frozen"]} for r in rows]
        out["frozen"] = {
            "overall": summary(frozen),
            "by_template": {t: summary([r for r in frozen if r["template"] == t]) for t in templates},
            "by_industry": {i: summary([r for r in frozen if industry(r["template"]) == i])
                            for i in sorted({industry(t) for t in templates})},
            "failure_groups": failure_groups(frozen),
        }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
