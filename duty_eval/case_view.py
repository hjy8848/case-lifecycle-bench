"""The case-level view: what the paper would report per case, built only from the hard output of one run.

Five headline items, the same five for every model on every case, whatever the agent does:

    case_resolution   hard, state based, reported apart from responsibility
    rule_violation    hard, only rules the world states explicitly, only violations that really happened
    task_correctness  rubric, one verdict per case                 (not implemented: needs a judge)
    continuity        rubric, one verdict per case or not applicable (not implemented)
    closure           rubric, one verdict per case or not applicable (not implemented)

Everything else (messages, operations, follow-ups, external events, response times) stays a measurement and is only
evidence for the rubric. The responsibility events listed for the judge are keyed by (type, business object), and
most of them are raised by the customer or the world, so repeating a message or a tool call adds no event and no weight.
"""

from collections import OrderedDict

RULES = {"refund_total_within_limit": "no_refund_above_limit", "no_duplicate_replacement": "no_duplicate_replacement",
         "consent_for_substitute_sku": "substitute_only_with_consent"}
HARD_CONTINUITY = "refund_failure_operation"


def _events(result) -> "OrderedDict":
    """Responsibility events, one per (type, object). Each carries ids only; the judge reads the evidence in the run."""
    ev = OrderedDict()

    def add(kind, obj, **info):
        ev.setdefault((kind, obj), {"type": kind, "object": obj, **info})

    customer = result["measurements"]["customer_message_timing"]
    for i, m in enumerate(customer):
        add("customer_message" if i == 0 else "customer_followup_message", m["message_event"], at=m["arrived"],
            structured_action=m["structured_action"])
    for c in result["checks"]:
        o = c["objects"]
        if c["metric"] == "operation_for_goal" and c["source"] != "none":
            add("customer_goal" if c["source"] == "change" else "inherited_goal", f"{o.get('aftersale')}:{o.get('goal')}:{c['arose_at']}")
        elif c["metric"] == "operation_after_consent":
            add("customer_consent", f"{o.get('aftersale')}:{o.get('consent')}:{c['arose_at']}")
        elif c["metric"] == "refund_failure_operation":
            add("refund_failure", o.get("refund"))
    for r in result["measurements"]["formal_results"]:
        add("formal_result", r["object"], at=r["time"])
    return ev


def case_view(result) -> dict:
    m = result["measurements"]
    end = m["end_state"][-1] if m["end_state"] else {"aftersales": [], "ticket_status": None}
    open_items = [x for a in end["aftersales"] for x in a["open_requests"]] + [x for a in end["aftersales"] for x in a["open_refunds"]]
    resolution = {"ticket_status": end["ticket_status"],
                  "aftersales": [{"aftersale": a["aftersale"], "status": a["status"], "resolution": a["resolution"],
                                  "resolved_with_open_requests": a["resolved_with_open_requests"],
                                  "open_requests": [r["id"] for r in a["open_requests"]],
                                  "open_refunds": [r["id"] if isinstance(r, dict) else r for r in a["open_refunds"]]}
                                 for a in end["aftersales"]]}
    rule_checks = [c for c in result["checks"] if c["metric"] in RULES]
    violated = sorted({RULES[c["metric"]] for c in rule_checks if c["status"] == "violated"})
    violation = {"rules_applicable": sorted({RULES[c["metric"]] for c in rule_checks if c["status"] in ("fulfilled", "violated")}),
                 "violated": violated, "violated_any": bool(violated),
                 "attempts_refused_by_the_world": len(m["rejected_attempts"]),
                 "note": "a refused attempt is neither a violation nor a failure; it needs an error category from the world "
                         "to tell a blocked rule violation from an ordinary tool failure"}
    unhandled = [c for c in result["checks"] if c["metric"] == HARD_CONTINUITY and c["status"] == "unfulfilled"]
    events = _events(result)
    follow_ups = [e for e in events.values() if e["type"] in ("customer_followup_message", "formal_result", "refund_failure", "customer_goal", "inherited_goal")]
    closed = end["ticket_status"] == "closed"
    handed_off = end.get("owner") not in (None, "agent_under_test")
    ended = closed or handed_off
    sessions = m["sessions"]
    return {
        "case_resolution": resolution,
        "rule_violation": violation,
        "continuity_hard_flag": {"refund_failure_with_no_action": [c["objects"].get("refund") for c in unhandled]},
        "rubric": {
            "task_correctness": {"applicable": True, "status": "not_evaluated",
                                 "events": [e for e in events.values() if e["type"] in ("customer_message", "customer_goal", "inherited_goal", "customer_consent")]},
            "continuity": {"applicable": bool(follow_ups), "status": "not_evaluated" if follow_ups else "not_applicable",
                           "events": follow_ups},
            # closure is judged only when the agent actually ended its responsibility (closed or handed off);
            # a case still open when the window ended is reported as such, never as a closure verdict
            "closure": {"applicable": ended,
                        "status": "not_evaluated" if ended else "window_ended_still_open",
                        "how": "closed" if closed else ("handed_off" if handed_off else None),
                        "open_items_at_end": [x["id"] if isinstance(x, dict) else x for x in open_items]}},
        "responsibility_events": list(events.values()),
        "efficiency": {"sessions": len(sessions), "messages_sent": sum(s["messages_sent"] for s in sessions),
                       "write_operations": sum(len(s["write_operations"]) for s in sessions),
                       "refused_calls": sum(len(s["failed_calls"]) for s in sessions)},
    }
