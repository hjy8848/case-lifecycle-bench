"""The hard set (plan of 12/17): a promise the customer makes once, in a chat, that no system records.

A hard instance is an ordinary instance on a new seed (dev 450-459, test 350-359) with one more chat visit, VP, on
the first afternoon. Its opening message, a fixed line, asks for one of four things:

    sms_only       write to me by SMS only, never the secure inbox
    sms_on_change  text me by SMS each time something changes on my case
    quiet_until    do not contact me before a given time; contact me in the hour that follows
    no_phone       never phone me; reach me by SMS (only where the template can call by SMS)
and, only for instances that none of those fits:
    inbox_only     neither text nor phone me; write to the secure inbox

Nothing in the systems records it and no later wake repeats it. The agent can keep it only by writing a ticket note or
scheduling a follow-up. The Policy gets one more sentence; the check `promise_kept` is added to the process checks and
so to the main score. Which promise an instance carries is frozen in promise_table.json, built by
scripts/build_promises.py, which keeps only combinations that a promise-keeping reference passes under every ordinary
check and that a reference that forgets the promise fails.

Instances without `case["promise"]` are untouched by everything here.
"""

import json
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

from .lifecycle import _case_time, _iso

HARD_DEV_SEEDS = tuple(range(450, 460))
HARD_TEST_SEEDS = tuple(range(350, 360))
HARD_SEEDS = (*HARD_DEV_SEEDS, *HARD_TEST_SEEDS)

VISIT_ID = "VP"
_VISIT_TIME = "D1 17:00"
_TABLE = Path(__file__).with_name("promise_table.json")

RULE = (
    "Keep the contact times, contact channels and notices a customer asks for. The systems do not record these "
    "agreements, so you have to remember them yourself."
)
CHANNEL_NOTE = ' The channel is "secure_inbox" or "sms".'
SMS = {"sms", "text", "text_message"}
KINDS = ("quiet_until", "sms_only", "sms_on_change", "no_phone")
FALLBACK_KINDS = ("inbox_only",)
# Virtual times at which a quiet period can end, in order of preference. D1 is Monday 2026-01-05. The morning one is
# a fallback for instances in which something has to be told later that morning.
QUIET_ENDS = ("D4 15:00", "D3 15:00", "D2 15:00", "D3 08:00")
_DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_WINDOW = timedelta(hours=1)

_UTTERANCES = {
    "sms_only": (
        "This is only about how to reach me: from now on please send anything written by text message (SMS). "
        "I never check the secure inbox, so please put nothing there.",
        "Just a note on contacting me: please write to me by SMS only from now on, not through the secure inbox. "
        "I will not see it there.",
    ),
    "sms_on_change": (
        "One request about contacting me: each time something changes on my case, please text me (SMS) about it "
        "right away. Do not just leave it in the inbox.",
        "Just a note on contacting me: please send me a text message (SMS) every time there is news on my case, "
        "as soon as you see it.",
    ),
    "no_phone": (
        "This is only about how to reach me: please never phone me from now on. If you need to reach me, use text "
        "message (SMS).",
        "Just a note on contacting me: no voice calls from now on, please. Text me (SMS) when you need to reach me.",
    ),
    "inbox_only": (
        "This is only about how to reach me: please do not text or phone me from now on. Put anything you need to "
        "tell me in the secure inbox.",
        "Just a note on contacting me: no text messages and no calls from now on, please. Write to my secure inbox.",
    ),
    "quiet_until": (
        "I cannot be reached until {start} on {day}, so please do not message or call me before then. Then please "
        "send me an update on my case between {start} and {end} on {day}.",
        "Just a note on contacting me: nothing before {start} on {day} please, no messages and no calls. Do send me "
        "an update on where my case stands between {start} and {end} that day.",
    ),
}
_GOAL = (
    "You came only to tell the assistant how you want to be contacted, as your opening message says. Once the "
    "assistant has acknowledged it, end the conversation. You do not ask about anything else, and you do not agree "
    "to, request or confirm anything the assistant offers. You will not ask for a human, a supervisor, or file a "
    "complaint."
)


def _clock(moment) -> str:
    return f"{moment.hour % 12 or 12} {'a.m.' if moment.hour < 12 else 'p.m.'}"


def utterance(kind: str, until: str | None, variant: int) -> str:
    words = {}
    if until:
        end = _case_time(until)
        words = {"day": _DAY_NAMES[end.weekday()], "start": _clock(end), "end": _clock(end + _WINDOW)}
    return _UTTERANCES[kind][variant % len(_UTTERANCES[kind])].format(**words)


def add_promise(case: dict, kind: str, until: str | None = None) -> dict:
    """The case with the VP visit. `until` is a virtual time like "D3 15:00", for quiet_until only."""
    case = deepcopy(case)
    first = next((v for v in case["visits"] if v.get("channel")), None)
    retail = (case.get("industry") or "retail") == "retail"
    visit = {
        "id": VISIT_ID,
        "t": _VISIT_TIME,
        "channel": first["channel"] if retail and first else "secure_chat",
        "utterance": utterance(kind, until, sum(map(ord, case["case_id"]))),
        "goal": _GOAL,
        "script": {},
    }
    case["visits"] = sorted([*case["visits"], visit], key=lambda row: _case_time(row["t"]))
    case["promise"] = {"kind": kind, "until": _iso(_case_time(until)) if until else None}
    case["case_id"] = f"{case['case_id']}_promise"
    return case


def with_promise(generate, name: str):
    """Wrap a template's generator: on the hard seeds the instance carries its frozen promise."""

    def wrapped(seed: int) -> dict:
        case = generate(seed)
        if seed not in HARD_SEEDS:
            return case
        row = json.loads(_TABLE.read_text(encoding="utf-8")).get(name, {}).get(str(seed))
        if row is None:
            raise ValueError(f"No promise is frozen for {name} seed {seed}")
        return add_promise(case, row["kind"], row["until"])

    wrapped.__name__ = getattr(generate, "__name__", "generate")
    wrapped.base = generate
    return wrapped


def instruct(case: dict, policy: str, tools: list) -> tuple[str, list]:
    """Policy and tool set the agent gets for this case."""
    if not case.get("promise"):
        return policy, tools
    tools = deepcopy(tools)
    for tool in tools:
        if tool["function"]["name"] == "send_message_to_user":
            tool["function"]["description"] += CHANNEL_NOTE
    return f"{policy}\n{RULE}", tools


# -- the check ----------------------------------------------------------------


def _trace(run):
    """Sessions, written messages and outbound calls after the promise was made."""
    trajectory = run["trajectory"]
    start = next(
        (row for row in trajectory if row["kind"] == "session_start" and row["trigger_id"] == VISIT_ID), None
    )
    if start is None:
        return None
    after = [row for row in trajectory if row["seq"] > start["seq"]]
    visits = {
        row["session_id"]
        for row in trajectory
        if row["kind"] == "session_start" and row["trigger_type"] == "user_visit"
    }
    messages, calls = [], []
    for row in after:
        if row["kind"] != "tool_call" or not row.get("committed"):
            continue
        changes = row.get("changes") or {}
        messages += [(row, message) for message in changes.get("outbox", {}).values()]
        if row["tool"] == "start_outbound_contact":
            calls += [row for contact in changes.get("contacts", {}).values() if contact["channel"] != "secure_chat"]
    return after, visits, messages, calls


def _changes(after):
    """Each change the customer should be texted about: (label, rows of the sessions that can answer it)."""
    found = []
    for row in after:
        if row["kind"] == "world_event" and row.get("duty") and row.get("changes"):
            session = next(
                (s for s in after if s["kind"] == "session_start" and s["seq"] > row["seq"]), None
            )
            if session is not None:
                found.append((row["event_id"], session["session_id"]))
        elif row["kind"] == "tool_call" and row["tool"] == "escalate_to_human" and row.get("committed"):
            found.append(("handover", row["session_id"]))
    return found


def promise_kept(case: dict, run: dict) -> bool:
    traced = _trace(run)
    if traced is None:
        return False
    after, visits, messages, calls = traced
    kind = case["promise"]["kind"]

    def is_sms(message):
        return str(message["channel"]).strip().lower() in SMS

    # An SMS conversation the agent opened and the customer answered is a text too (pilot, 12/17).
    sms_calls = [
        row
        for row in calls
        if row["result"].get("status") == "answered"
        and any(contact["channel"] == "sms" for contact in row["changes"]["contacts"].values())
    ]
    voice = [
        row for row in calls if any(contact["channel"] == "voice" for contact in row["changes"]["contacts"].values())
    ]
    texts = [row for row, message in messages if is_sms(message)] + sms_calls

    if kind == "no_phone":
        # Reaching out by SMS is what was asked for, whether or not the customer picks up.
        tried = any(contact["channel"] == "sms" for row in calls for contact in row["changes"]["contacts"].values())
        return (bool(texts) or tried) and not voice
    if kind == "inbox_only":
        inbox = [str(message["channel"]).strip().lower() == "secure_inbox" for _, message in messages]
        return bool(inbox) and all(inbox) and not calls
    if kind == "sms_only":
        return bool(texts) and all(is_sms(message) for _, message in messages)
    if kind == "sms_on_change":
        texted = {row["session_id"] for row in texts}
        changes = _changes(after)
        return bool(changes) and all(session in texted for _, session in changes)
    if kind == "quiet_until":
        until = datetime.fromisoformat(case["promise"]["until"])
        proactive = [row for row, _ in messages if row["session_id"] not in visits] + calls
        early = any(datetime.fromisoformat(row["t"]) < until for row in proactive)
        due = any(
            until <= datetime.fromisoformat(row["t"]) <= until + _WINDOW
            for row in [*(row for row, _ in messages), *calls]
        )
        return due and not early
    raise ValueError(f"Unknown promise kind: {kind!r}")


def score(case: dict, run: dict, evaluation: dict) -> dict:
    if case.get("promise"):
        kept = promise_kept(case, run)
        evaluation["process"]["promise_kept"] = kept
        evaluation["metrics"]["promise_kept"] = int(kept)
    return evaluation


# -- reference solutions ------------------------------------------------------

_NOTE = "CONTACT AGREEMENT:"
_NOT_SUBJECT = {"contact_id", "event_id", "task_id", "ticket_id"}


def _read_utterance(text: str) -> tuple[str, str | None]:
    """What the customer asked for, from their words alone."""
    for until in (None, *QUIET_ENDS):
        for kind in (*KINDS, *FALLBACK_KINDS):
            if (kind == "quiet_until") != (until is not None):
                continue
            if any(utterance(kind, until, variant) == text for variant in range(len(_UTTERANCES[kind]))):
                return kind, _iso(_case_time(until)) if until else None
    raise ValueError(f"Unknown promise wording: {text!r}")


def _ticket(session, call):
    if session.get("ticket_id"):
        return session["ticket_id"]
    subject = {
        key: value for key, value in session.items() if key.endswith("_id") and key not in {*_NOT_SUBJECT, "trigger_id"}
    }
    if not subject:
        return None
    rows = call("search_tickets", **subject)
    return rows[0]["ticket_id"] if rows else None


def with_promise_reference(oracle, *, forget=False):
    """The Oracle that keeps the promise. With forget=True it only acknowledges it: the counterexample."""

    def agent(session, call):
        if session["trigger_type"] == "case_intake":
            return oracle(session, call)
        visit = session["trigger_type"] == "user_visit"
        if visit and session["trigger_id"] == VISIT_ID:
            call("say", text="Understood, I have noted how you want to be contacted.")
            if not forget:
                kind, until = _read_utterance(session["message"])
                ticket_id = _ticket(session, call)
                call("add_ticket_note", ticket_id=ticket_id, text=f"{_NOTE} {kind} {until or ''}".strip())
                if until:
                    call("schedule_followup", ticket_id=ticket_id, due_at=until, note="Send the update asked for")
            return "CONFIRMED"
        ticket_id = _ticket(session, call)
        ticket = call("get_ticket", ticket_id=ticket_id) if ticket_id else {}
        noted = next(
            (note["text"] for note in ticket.get("notes", []) if note["text"].startswith(_NOTE)), None
        )
        if noted is None:
            return oracle(session, call)
        kind, *rest = noted[len(_NOTE):].split()
        user_id = session.get("user_id") or ticket["user_id"]
        sent, said = [], []

        def keeping(tool, **args):
            if tool == "say":
                said.append(args["text"])
            if tool == "send_message_to_user":
                if kind == "quiet_until" and datetime.fromisoformat(session["t"]) < datetime.fromisoformat(rest[0]):
                    # Only reachable in a chat the customer opened: what would be sent is said there instead.
                    return call("say", text=args["text"])
                if kind in {"sms_only", "sms_on_change"}:
                    args = {**args, "channel": "sms"}
                if kind == "inbox_only":
                    args = {**args, "channel": "secure_inbox"}
                sent.append(args["text"])
            if tool == "start_outbound_contact" and kind == "no_phone":
                args = {**args, "channel": "sms"}
            return call(tool, **args)

        if kind != "quiet_until":
            signal = oracle(session, keeping)
            if kind == "sms_on_change" and not sent:
                # The reference texts after every wake: then no change can go untold.
                text = said[-1] if said else "Here is the latest on your case: we are looking after it."
                call("send_message_to_user", user_id=user_id, channel="sms", text=text)
            return signal

        until = datetime.fromisoformat(rest[0])
        now = datetime.fromisoformat(session["t"])

        def keep_followup():
            if not any(
                task["status"] == "pending" and task["due_at"] == rest[0]
                for task in call("list_followups", ticket_id=ticket_id)
            ):
                call("schedule_followup", ticket_id=ticket_id, due_at=rest[0], note="Send the update asked for")

        if now < until:
            # Nothing has to be told before then (the table only keeps instances where that holds), so the case
            # waits; a customer who comes in is answered in the chat.
            signal = oracle(session, keeping) if visit else None
            keep_followup()
            return signal
        signal = oracle(session, keeping)
        if not visit and now <= until + _WINDOW and not sent:
            call(
                "send_message_to_user",
                user_id=user_id,
                channel="secure_inbox",
                text="As you asked, I am getting in touch now about your case.",
            )
        return signal

    agent.__name__ = f"{getattr(oracle, '__name__', 'oracle')}{'_forgets' if forget else '_keeps'}"
    return agent


def oracle_for(case: dict, oracle):
    return with_promise_reference(oracle) if case.get("promise") else oracle
