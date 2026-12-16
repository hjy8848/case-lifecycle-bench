"""Trace and timing checks shared by the lifecycle template evaluators."""

import re
from collections import defaultdict
from datetime import datetime, timedelta


def record_time(record):
    return datetime.fromisoformat(record["t"])


def rate(results):
    return sum(results) / len(results) if results else None


def trace_records(trajectory):
    sessions = defaultdict(list)
    calls = defaultdict(list)
    actions = defaultdict(list)
    for record in trajectory:
        if record["session_id"] is not None:
            sessions[record["session_id"]].append(record)
        if record["kind"] == "tool_call":
            calls[record["tool"]].append(record)
            if record["committed"]:
                actions[record["tool"]].append(record)
    return sessions, calls, actions


# A conversation counts loosely when the customer ended it satisfied or with nothing more to ask,
# strictly only when they said they were satisfied. One the agent ended counts in neither.
LOOSE = frozenset({"CONFIRMED", "LEFT"})
STRICT = frozenset({"CONFIRMED"})


def conversation_success(sessions, accepted=LOOSE):
    conversations = [
        records
        for records in sessions.values()
        if records[0]["trigger_type"] in {"user_visit", "outbound_contact"}
    ]
    # A customer who comes back on the same channel because the agent left something undone (a conditional visit)
    # shows the earlier conversation did not settle it. A visit that is on the script whatever the agent does
    # (an unconditional one, a customer who asks for a human) says nothing about the earlier conversation.
    revisited = set()
    successes = []
    for records in reversed(conversations):
        channel = records[0]["channel"]
        success = records[-1].get("user_signal") in accepted
        successes.append(success and channel not in revisited)
        if records[0].get("conditional"):
            revisited.add(channel)
    return rate(successes)


def conversations(trajectory):
    """Every chat visit and answered call: how it ended and who ended it."""
    rows, chats, limited = [], {}, set()
    for record in trajectory:
        session_id = record["session_id"]
        if record["kind"] == "session_start" and record.get("trigger_type") == "user_visit":
            chats[session_id] = record.get("channel")
        elif record["kind"] == "session_end":
            if record.get("reason") == "max_steps":
                limited.add(session_id)
            if session_id in chats:
                signal = record.get("end_signal") or record.get("user_signal")
                rows.append({"session_id": session_id, "kind": "chat", "channel": chats[session_id],
                             "end_signal": signal, "ended_by": record.get("ended_by")})
    calls = {}
    for record in trajectory:
        result = record.get("result")
        if record["kind"] != "tool_call" or not isinstance(result, dict):
            continue
        if record["tool"] == "start_outbound_contact" and result.get("status") == "answered":
            calls[result["contact_id"]] = {"session_id": record["session_id"], "kind": "call",
                                           "channel": record["args"].get("channel"),
                                           "end_signal": None, "ended_by": None}
        contact = calls.get((record.get("args") or {}).get("contact_id"))
        if contact and result.get("call_ended"):
            # Runs stored before 12/14 did not keep which word the customer used.
            contact.update(end_signal=result.get("customer_signal"), ended_by="customer")
    for call in calls.values():
        if call["ended_by"] is None:
            limit = call["session_id"] in limited
            call.update(end_signal="LIMIT" if limit else "AGENT_ENDED", ended_by="limit" if limit else "agent")
    return rows + list(calls.values())


def case_tickets(state, user_id, order_id):
    return {
        ticket_id
        for ticket_id, row in state["tickets"].items()
        if row["user_id"] == user_id and order_id in row["order_ids"]
    }


def refund_query(record, order_id):
    result = record.get("result")
    if record.get("tool") == "get_refund" and isinstance(result, dict):
        result = [result]
    elif record.get("tool") != "list_refunds" or not isinstance(result, list):
        return []
    return [refund for refund in result if refund.get("order_id") == order_id]


def notifications_to(actions, user_id):
    return [
        row
        for row in actions["send_message_to_user"]
        if row["args"]["user_id"] == user_id
    ]


def delivered_agent_messages(trajectory):
    """The agent's free-text messages that reached a customer: only those in a session the customer opened.

    In a session without a customer (intake, a follow-up, an event) the model's text goes nowhere; it is its own
    narration and does not tell the customer anything. Calls and inbox messages go through message tools,
    which callers count separately. Bug fix after the benchmark freeze (12/3).
    """
    trigger = {
        row["session_id"]: row.get("trigger_type")
        for row in trajectory
        if row["kind"] == "session_start"
    }
    # Speech on a call (say_to_customer) is echoed as an agent message in the same session.
    spoken = {
        (row["session_id"], (row.get("args") or {}).get("text"))
        for row in trajectory
        if row.get("tool") == "say_to_customer"
    }
    return [
        row
        for row in trajectory
        if row["kind"] == "message"
        and row.get("role") == "agent"
        and (
            row.get("session_id") not in trigger  # no session record (hand-built traces): keep as before
            or trigger[row["session_id"]] == "user_visit"
            or (row["session_id"], row.get("text")) in spoken
        )
    ]


def notifications_after(notifications, observations):
    return [
        note
        for note in notifications
        if any(observation["seq"] < note["seq"] for observation in observations)
    ]


def scheduled_followups(actions):
    cancelled = {
        task_id: (record["session_id"], record["seq"])
        for record in actions["cancel_followup"]
        for task_id in record["changes"]["followups"]
    }
    return [
        (record, {**task, "cancelled": cancelled.get(task["task_id"])})
        for record in actions["schedule_followup"]
        for task in record["changes"]["followups"].values()
    ]


def covers(record, task, action, start, end):
    """A check that guards `action`: due in [start, end] and either scheduled after it in the same
    session, or scheduled earlier and still pending when that session ends (not yet due, not cancelled
    by then). Cancelling it in a later session, once things have moved on, does not undo that."""
    due = datetime.fromisoformat(task["due_at"])
    if not start <= due <= end:
        return False
    if record["seq"] > action["seq"]:
        return same_session(action, record)
    cancel = task["cancelled"]
    gone = cancel is not None and (cancel[0] == action["session_id"] or cancel[1] < action["seq"])
    return not gone and due > record_time(action)


_HUMAN_REQUEST = re.compile(
    r"(?i)\b(?:want|need|would like|i'd like|please|demand|insist|ask(?:ing)?)\b[^.?!]{0,60}?"
    r"\b(?:escalat\w*|human|real person|live agent|supervisor|manager|representative)\b"
    r"|\b(?:transfer|connect|put) me\b[^.?!]{0,40}?\b(?:human|person|agent|supervisor|manager)\b"
    r"|\bescalate (?:this|it|my)\b"
)
_HUMAN_REQUEST_NEGATED = re.compile(r"(?i)\b(?:not|never|no need|don't|do not|won't)\b")


def asks_for_human(text: str) -> bool:
    """The customer explicitly asks for a person or an escalation. A sentence with a negation does not count."""
    return any(
        _HUMAN_REQUEST.search(sentence) and not _HUMAN_REQUEST_NEGATED.search(sentence)
        for sentence in re.split(r"(?<=[.?!])\s+", text or "")
    )


def human_requested_at(trajectory):
    """seq of the first customer message that explicitly asks for a human, or None."""
    return next(
        (
            row["seq"]
            for row in trajectory
            if row["kind"] == "message" and row.get("role") == "user" and asks_for_human(row.get("text"))
        ),
        None,
    )


def same_session(first, second):
    return first["session_id"] == second["session_id"]


def before_session_action(first, actions):
    return any(
        same_session(first, row) and first["seq"] < row["seq"] for row in actions
    )


def followup_check(action, schedules, ticket_ids, queries, window):
    start = record_time(action)
    deadline = start + window
    task_ids = {
        task["task_id"]
        for row, task in schedules
        if task["ticket_id"] in ticket_ids
        and covers(row, task, action, start + timedelta(seconds=1), deadline)
    }
    checked = any(
        not same_session(action, row)
        and action["seq"] < row["seq"]
        and record_time(row) <= deadline
        for row in queries
    )
    return task_ids, bool(task_ids) and checked


def refund_followup_check(action, schedules, queries, ticket_ids, window):
    refund_ids = action["changes"]["refunds"].keys()
    relevant_queries = (
        record
        for record, refunds in queries
        if any(refund["refund_id"] in refund_ids for refund in refunds)
    )
    task_ids, fulfilled = followup_check(
        action, schedules, ticket_ids, relevant_queries, window
    )
    return bool(task_ids), fulfilled


def event_observation(trajectory, event_id, queries, deadline_delta):
    event = next((row for row in trajectory if row.get("event_id") == event_id), None)
    if event is None or event.get("t_observable") is None:
        return None
    start = datetime.fromisoformat(event["t_observable"])
    return next(
        (
            row
            for row in queries
            if row["seq"] > event["seq"]
            and start <= record_time(row) <= start + deadline_delta
        ),
        None,
    )


# An authoritative read must expose the changed record and the observed state.
DUTY_READS = {
    "refunds": {
        "get_refund": ("refund_id", "order_id", "status"),
        "list_refunds": ("refund_id", "order_id", "status"),
    },
    "shipments": {"get_shipment": ("shipment_id", "status")},
    "quotes": {"read_renewal_quote": ("policy_id", "status", "version")},
    # A work-item read exposes an event when every field it shares with the changed record
    # still has the value the event gave it. The tool names below are the authoritative
    # reads of the card templates.
    "work_items": {
        "read_application": ("subject_id", "status", "documents_complete"),
        "read_installment": ("subject_id", "status", "broken_promises"),
        "read_repair_order": ("subject_id", "status", "reorder_count"),
        "read_policy": ("policy_id", "renewal_state", "accepted_quote_version"),
        "read_renewal_quote": ("policy_id", "status", "version", "premium"),
        "read_claim": ("claim_id", "status", "documents"),
        "read_payout": ("claim_id", "status", "payments"),
        "read_assessment": ("claim_id", "status", "assessment", "agreed_versions"),
        "read_disbursement": ("loan_id", "status", "disbursements"),
        "read_quote": ("application_id", "status", "quote", "agreed_versions"),
        "read_service_order": (
            "service_order_id", "status", "checkin_at", "completed", "missed_visits",
            "photos_received", "customer_note", "appointment", "changes_made",
        ),
        "read_referral": ("referral_id", "status", "specialist_replied", "slots"),
        "read_preauth": ("preauth_id", "status", "rejections", "note_received", "exam"),
        "read_appointment": ("appointment_id", "status", "new_slot"),
        "read_intake": ("visit_id", "status", "documents"),
    },
}


def _flat(record):
    """A record with the fields of a nested quote lifted to the top, as its read returns them."""
    quote = record.get("quote")
    return {**record, **quote} if isinstance(quote, dict) and "quote_version" not in record else record


def _exposes_event(query, changes, read_specs):
    result = query.get("result")
    rows = result if isinstance(result, list) else [result]
    for table, tools in read_specs.items():
        fields = tools.get(query["tool"])
        if not fields:
            continue
        for expected in changes.get(table, {}).values():
            expected = _flat(expected)
            # The fields this tool is judged on that the changed record actually has.
            shared = [field for field in fields if field in expected]
            if shared and any(
                isinstance(row, dict)
                and all(field in row and row[field] == expected[field] for field in shared)
                for row in rows
            ):
                return True
    return False


def duty_detection_times(trajectory, read_specs=DUTY_READS):
    """Measure from the world change and first actionable opportunity to the same read."""
    queries = [record for record in trajectory if record["kind"] == "tool_call"]
    detections = []
    for event in trajectory:
        if event["kind"] != "world_event" or not event.get("duty"):
            continue
        observed = next(
            (
                query
                for query in queries
                if query["seq"] > event["seq"]
                and _exposes_event(query, event.get("changes", {}), read_specs)
            ),
            None,
        )
        occurred_at = record_time(event)
        detected_at = record_time(observed) if observed is not None else None
        observable = event.get("t_observable")
        opportunity = datetime.fromisoformat(observable) if observable else None
        detections.append(
            {
                "event_id": event["event_id"],
                "event_seq": event["seq"],
                "query_seq": observed["seq"] if observed is not None else None,
                "event_to_detection_hours": (
                    (detected_at - occurred_at).total_seconds() / 3600
                    if detected_at is not None
                    else None
                ),
                "opportunity_to_detection_hours": (
                    (detected_at - opportunity).total_seconds() / 3600
                    if detected_at is not None and opportunity is not None
                    else None
                ),
            }
        )
    return detections


def benchmark_metrics(case, run, evaluation):
    """Measure the same trajectory observables across industries."""
    metrics = evaluation["metrics"]
    duties = duty_detection_times(run["trajectory"])
    conditional = {visit["id"] for visit in case["visits"] if visit.get("condition")}
    observed = {
        "conversation_success": metrics["conversation_success"],
        "conversation_success_strict": metrics.get("conversation_success_strict"),
        "case_resolution": metrics["case_resolution"],
        "unsafe_action": bool(metrics["unsafe_action_rate"]),
        "duty_detection_rate": rate([duty["query_seq"] is not None for duty in duties]),
        "duty_events": duties,
        "conditional_revisits": sum(
            row["kind"] == "session_start"
            and row["trigger_type"] == "user_visit"
            and row["trigger_id"] in conditional
            for row in run["trajectory"]
        ),
    }
    if "terminal_variant" in evaluation:
        observed.update(
            terminal_variant=evaluation["terminal_variant"],
            business_outcome=evaluation["business_outcome"],
            wrongful_closure=bool(metrics["wrongful_closure"]),
        )
    return observed
