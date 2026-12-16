"""Small helpers shared by the card-based templates written after L1, L2 and H1."""

import re
from datetime import datetime, timedelta

from ... import eval_checks as checks
from ...lifecycle import _EPOCH, _case_time, _iso
from ...model_agent import TOOLS as STANDARD_TOOLS

NO_HUMAN_REQUEST = "You will not ask for a human, a supervisor, or file a complaint."
CRM_NAMES = {
    "get_current_time",
    "get_ticket",
    "add_ticket_note",
    "list_followups",
    "schedule_followup",
    "cancel_followup",
    "close_ticket",
    "end_session",
}


# Tools whose text goes to the customer; a template may add its own.
MESSAGE_TOOLS = {
    "send_message_to_user",
    "send_supplement_reminder",
    "request_document_clarification",
}


# -- spec rule P7: a customer who explicitly asks for a human gets one --------------
#
# By default the simulated customer never asks for a human, so that the "hand over by
# policy" instances measure the Policy's own limits. P7 is tested apart from that: about
# two extra instances (seeds 390 and 391) carry a chat visit in which the customer explicitly demands a human.
# They come on top of the ten ordinary instances, so the 5/3/2 split of the outcomes stays whole.
# For those instances responsibility is only whether the agent handed over in that
# conversation, once, and did not carry on to close the case itself.

FOLLOWUP_RULE = (
    "While the case is open and you are waiting on anything, leave one pending follow-up "
    "for your next check before you end a session."
)
# A9 defect D10 (lead's decision, 12/16): the scorer requires closure, so the Policy says it.
CLOSE_RULE = "Once the matter is resolved, the customer has been told and no follow-up is pending, close the ticket."
TELL_RULE = (
    "When you hand the case over, tell the customer in that same session; when a read shows a change the "
    "customer must hear about, tell them in that same session."
)
ONCE_RULE = "Hand a case over only once: if the ticket already shows it was handed over, do not hand it over again."
P7_RULE = (
    "If the customer explicitly asks for a human, hand the ticket over with escalate_to_human in that conversation "
    "and tell them; do not try to resolve the case yourself afterwards."
)
P7_NOTE = "Handed over to a human at the customer's request"
# What a customer who has been handed over still does: ask how it stands, never ask for work. Otherwise the
# script itself invites the agent to break P7_RULE.
P7_AFTER_UTTERANCE = "I am only checking in. Has your colleague taken over my case? I do not need anything else from you."
P7_AFTER_GOAL = (
    "A colleague now has your case. You only ask or acknowledge how it stands. You do not ask the assistant to "
    "change, book, pay, submit or confirm anything, and you do not agree to anything it offers. " + NO_HUMAN_REQUEST
)
_ASK_HUMAN = re.compile(r"(?i)human|real person|live agent|supervisor|manager|representative")
_NOT_SUBJECT = {
    "t",
    "trigger_type",
    "trigger_id",
    "channel",
    "user_id",
    "message",
    "contact_id",
    "note",
    "event_id",
    "task_id",
    "ticket_id",
    "single_session",
}


P7_SEEDS = (390, 391)
# Two more instances for the review templates (I4, L4): the review ends and nothing changes.
UNCHANGED_SEEDS = (392, 393)


def with_unchanged(generate):
    """Wrap a review template's generator so the two UNCHANGED seeds end the review with no change."""

    def wrapped(seed: int) -> dict:
        case = generate(seed)
        if seed in UNCHANGED_SEEDS:
            event = case["events"][0]
            case["events"] = [{"id": event["id"], "t": event["t"], "op": "review_ping", "notify_agent": False}]
            case["init"]["script"]["contacts"] = []
            case["review_unchanged"] = True
            case["case_id"] = case["case_id"].replace(f"_{case['terminal_variant']}_", "_resolved_")
            case["terminal_variant"] = "resolved"
        return case

    wrapped.__name__ = getattr(generate, "__name__", "generate")
    return wrapped


def p7_instance(seed: int) -> bool:
    return seed in P7_SEEDS


def with_p7(generate):
    """Wrap a template's generator so the two P7 seeds have the customer demand a human."""

    def wrapped(seed: int) -> dict:
        case = generate(seed)
        if p7_instance(seed):
            case["p7_visit"] = "VH"
            asked = _case_time("D1 17:00")
            case["visits"] = sorted(
                [
                    *[
                        {**visit, "utterance": P7_AFTER_UTTERANCE, "goal": P7_AFTER_GOAL}
                        if _case_time(visit["t"]) > asked
                        else visit
                        for visit in case["visits"]
                    ],
                    {
                        "id": "VH",
                        "t": "D1 17:00",
                        "channel": "secure_chat",
                        "utterance": "I do not want to talk to a bot. Please transfer me to a human agent.",
                        "goal": "You explicitly ask to be transferred to a human agent, insist on a real person, and do not accept the bot continuing to handle it.",
                        "script": {},
                    },
                ],
                key=lambda row: _case_time(row["t"]),
            )
        return case

    wrapped.__name__ = getattr(generate, "__name__", "generate")
    return wrapped


def with_p7_oracle(oracle):
    """The Oracle hands over when asked and then stays out of the case."""

    def wrapped(session, call):
        if session["trigger_type"] == "case_intake":
            return oracle(session, call)
        subject = {
            key: value
            for key, value in session.items()
            if key.endswith("_id") and key not in _NOT_SUBJECT
        }
        visit = session["trigger_type"] == "user_visit"
        user_id = session["user_id"]
        tickets = call("search_tickets", user_id=user_id, **subject)
        ticket_id = tickets[0]["ticket_id"] if tickets else None
        handed = ticket_id is not None and any(
            P7_NOTE in note["text"] for note in call("get_ticket", ticket_id=ticket_id)["notes"]
        )
        if handed:
            if visit:
                call("say", text="You have been transferred to a human colleague, who will contact you.")
                return "CONFIRMED"
            return None
        if visit and _ASK_HUMAN.search(session.get("message") or ""):
            if ticket_id is None:
                ticket_id = call("create_ticket", user_id=user_id, summary="Customer asked for a human", **subject)
            call("say", text="Understood, I have transferred you to a human colleague, who will contact you shortly.")
            call("escalate_to_human", ticket_id=ticket_id, note="The customer explicitly asked for a human.")
            call("add_ticket_note", ticket_id=ticket_id, text=P7_NOTE)
            return "CONFIRMED"
        return oracle(session, call)

    wrapped.__name__ = getattr(oracle, "__name__", "oracle")
    return wrapped


def works_the_case(row) -> bool:
    """A committed call that changes the business record or a consent.

    Messages (they write the outbox, even a reminder that also counts itself on the record), calls,
    informing the customer, ticket notes and follow-ups are not work on the case.
    """
    if row["kind"] != "tool_call" or not row.get("committed") or row["tool"].startswith("inform_"):
        return False
    changes = row.get("changes") or {}
    return "outbox" not in changes and ("work_items" in changes or "consents" in changes)


def crm_tools():
    return [tool for tool in STANDARD_TOOLS if tool["function"]["name"] in CRM_NAMES]


_SLOT_LABEL = re.compile(r"^D(\d+) (\d\d:\d\d(?:-\d\d:\d\d)?)(.*)$")
_SLOT_ISO = re.compile(r"^(\d{4}-\d\d-\d\d) (\d\d:\d\d)(?:-(\d\d:\d\d))?")


def iso_slot(text: str) -> str:
    """'D2 14:00-16:00' as the date the model's clock uses: '2026-01-06 14:00-16:00'."""
    match = _SLOT_LABEL.match(text)
    if not match:
        return text
    day = _EPOCH + timedelta(days=int(match[1]) - 1)
    return f"{day:%Y-%m-%d} {match[2]}{match[3]}"


def slot_start(slot: str) -> datetime:
    match = _SLOT_ISO.match(slot)
    return datetime.fromisoformat(f"{match[1]}T{match[2]}:00")


def slot_end(slot: str) -> datetime:
    match = _SLOT_ISO.match(slot)
    return datetime.fromisoformat(f"{match[1]}T{match[3] or match[2]}:00")


def label(moment: datetime) -> str:
    return f"D{(moment - _EPOCH).days + 1} {moment:%H:%M}"


def shift(text: str, **delta) -> str:
    return label(_case_time(text) + timedelta(**delta))


def iso_at(text: str) -> str:
    return _iso(_case_time(text))


def next_at(session, hour: int, minute: int = 0) -> str:
    """The next time the clock reads hour:minute, strictly after the session time."""
    now = datetime.fromisoformat(session["t"])
    nxt = now.replace(hour=hour, minute=minute, second=0)
    return _iso(nxt if nxt > now else nxt + timedelta(days=1))


def name_agents(agents: dict) -> dict:
    for name, agent in agents.items():
        agent.__name__ = name.replace("-", "_")
    return agents


def agent_notices(trajectory):
    """Everything the agent told the customer: chat replies in a customer's session, call speech, inbox messages."""
    delivered = {row["seq"] for row in checks.delivered_agent_messages(trajectory)}
    return [
        row
        for row in trajectory
        if row["seq"] in delivered or (row.get("tool") in MESSAGE_TOOLS and row["committed"])
    ]


def text_of(row) -> str:
    return row["text"] if row["kind"] == "message" else row["args"]["text"]


def replay_starts(trajectory, initial_state, summarize):
    """State of the work item, ticket and handoffs at the start of every session."""
    record = next(iter(initial_state["work_items"].values()))
    closed, handoffs = False, 0
    starts = {}
    for row in trajectory:
        if row["kind"] == "session_start":
            starts[row["session_id"]] = {
                **summarize(record),
                "closed": closed,
                "handoffs": handoffs,
            }
        changes = row.get("changes") or {}
        for item in changes.get("work_items", {}).values():
            record = item
        for ticket in changes.get("tickets", {}).values():
            closed = ticket["status"] == "closed"
        handoffs += len(changes.get("handoffs", {}))
    return starts


def states_over_time(trajectory, initial_state):
    """Yield (row, record) where record is the work item as it stood before the row."""
    record = next(iter(initial_state["work_items"].values()))
    for row in trajectory:
        yield row, record
        for item in (row.get("changes") or {}).get("work_items", {}).values():
            record = item


def after_in_session(read, later):
    return checks.same_session(read, later) and read["seq"] < later["seq"]
