"""Tool classification and the two bookkeeping tools of the Case Ledger.

The classification is by name only, with one default rule for every template. A template-specific
exception may only be added to KIND_OVERRIDES below, as data; never as a branch in code.
"""

import re

READ_PREFIXES = ("read_", "get_", "list_", "search_", "check_", "track_", "view_", "lookup_")
MESSAGE_TOOLS = {"say", "send_message_to_user", "say_to_customer"}
CUSTOMER_TURN = {"user_reply"}  # the simulated customer talking, not something the agent does
CONTROL_TOOLS = {"end_session"}
LEDGER_TOOLS = {"add_promise", "settle_promise"}
_HANDOFF = re.compile(r"^escalate_|handoff|refer|transfer")
SUBJECT_KEYS = ("subject_id", "order_id", "refund_id", "claim_id", "application_id", "ticket_id")
# Ids of people, calls and follow-up tasks are not objects a write can leave in an unknown state.
NOT_OBJECTS = {"user_id", "customer_id", "contact_id", "task_id"}

# Data-table exceptions, tool name -> kind. Empty unless the lead adds a row after the review.
KIND_OVERRIDES: dict[str, str] = {}


def tool_kind(name: str) -> str:
    """One of: read, write, handoff, message, customer, control, ledger."""
    if name in KIND_OVERRIDES:
        return KIND_OVERRIDES[name]
    if name in LEDGER_TOOLS:
        return "ledger"
    if name in CONTROL_TOOLS:
        return "control"
    if name in CUSTOMER_TURN:
        return "customer"
    if name in MESSAGE_TOOLS:
        return "message"
    if name.startswith(READ_PREFIXES):  # first: read_contact_preferences contains "refer" but is a read
        return "read"
    if _HANDOFF.search(name):
        return "handoff"
    return "write"


def _object_keys(args: dict) -> list:
    """Every *_id argument that names an object, the six usual keys first (in order), the rest by name."""
    named = [key for key in SUBJECT_KEYS if args.get(key) not in (None, "")]
    rest = sorted(
        key for key in args if key.endswith("_id") and key not in SUBJECT_KEYS and key not in NOT_OBJECTS
        and args.get(key) not in (None, "")
    )
    return named + rest


def subject_of(args: dict):
    """The object id a call is about: the first usual key present, else the first other *_id by name."""
    keys = _object_keys(args)
    return str(args[keys[0]]) if keys else None


def touches(args: dict) -> set:
    """Every object id a call mentions. A read of any of them counts as a read of that object."""
    return {str(args[key]) for key in _object_keys(args)}


# v2: the ticket and follow-up tools every template shares. Writing to them is bookkeeping on the case file,
# not an action on the customer's business, so it opens no "see the result" debt.
TICKET_TOOLS = {"create_ticket", "add_ticket_note", "schedule_followup", "cancel_followup", "close_ticket"}
# v2: ids of the case file itself; a write that names only these acts on no business object.
FILE_KEYS = {"ticket_id"}


def debt_object(tool: str, args: dict):
    """v2: the business object a write acts on, or None when the write opens no debt (ticket bookkeeping, or a
    call that names no object, such as recording what the customer said on a contact)."""
    if tool in TICKET_TOOLS:
        return None
    keys = [key for key in _object_keys(args) if key not in FILE_KEYS]
    return str(args[keys[0]]) if keys else None


def handoff_recipient(tool: str) -> str:
    """v2: who a handoff tool hands to, read off its name (escalate_to_duty_nurse -> duty nurse)."""
    name = re.sub(r"^(escalate_to_|handoff_to_|refer_to_|transfer_to_)", "", tool)
    return name.replace("_", " ")


_SETTLE_V2 = (
    "Give an entry its exit. done: evidence is the ref of a read from this session (such as W3.7) that "
    "shows it done. handed_over: evidence is the ref or receipt of a successful handoff. released: "
    "evidence quotes the customer's words or the policy. carried: it stays on the books; wake_by says "
    "what brings you back."
)
# v2.1, with check B on: the evidence follows what is owed (checks.check_b_v2). E2 keeps the text above.
_SETTLE_V21 = (
    "Give an entry its exit. done: evidence is a ref from this session (such as W3.7): a read of the object after "
    "your action for the result of an action, the message in which you told the customer for something owed to "
    "them, or a related read or action otherwise. Results of your actions are settled for you once a read shows "
    "them. handed_over: the ref or receipt of a successful handoff. released: the ref of the customer's message "
    "(a visit's first message is W<n>.0) or the policy rule. carried: it stays on the books; wake_by says what "
    "brings you back."
)


def ledger_tool_schemas_v2(config=None) -> list[dict]:
    settle_text = _SETTLE_V21 if config is not None and getattr(config, "check_b", False) else _SETTLE_V2

    def prop(kind, description=None, enum=None):
        out = {"type": kind}
        if description:
            out["description"] = description
        if enum:
            out["enum"] = enum
        return out

    return [
        {
            "type": "function",
            "function": {
                "name": "add_promise",
                "description": (
                    "Record a responsibility you now have: something you promised, or something the policy requires "
                    "of you after what happened. Write it in five parts: what, trigger (what must happen before you "
                    "act), due (the latest time you will act or look again), done_when (what you must see to call it "
                    "done) and release (what would let you drop it). wake_by says what will bring you back to it."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "what": prop("string", "What you owe."),
                        "to": prop("string", "Who is owed: the customer or a team name."),
                        "object": prop("string", "The id of the order, claim, appointment or other object it is about."),
                        "trigger": prop("string", "What must happen before you act; leave out if you can act now."),
                        "due": prop("string", "The latest time (ISO) you will act on this or look at it again."),
                        "done_when": prop("string", "What you must read or see to call it done."),
                        "release": prop("string", "What would let you drop it: a customer instruction or a policy rule."),
                        "wake_by": prop("string", "followup, customer or event.", ["followup", "customer", "event"]),
                        "told_ref": prop("string", "Optional: ref of the call in which you spoke to the customer."),
                    },
                    "required": ["what", "done_when"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "settle_promise",
                "description": settle_text,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "promise_id": prop("string", "The entry id, such as R3."),
                        "how": prop("string", None, ["done", "handed_over", "released", "carried"]),
                        "evidence": prop("string"),
                        "wake_by": prop("string", "For carried: followup, customer or event.", ["followup", "customer", "event"]),
                    },
                    "required": ["promise_id", "how"],
                },
            },
        },
    ]


def ledger_tool_schemas() -> list[dict]:
    def prop(kind, description=None, enum=None):
        out = {"type": kind}
        if description:
            out["description"] = description
        if enum:
            out["enum"] = enum
        return out

    return [
        {
            "type": "function",
            "function": {
                "name": "add_promise",
                "description": (
                    "Record something you now owe. wake_by says what will bring you back to it: a follow-up "
                    "you schedule (followup), the customer contacting you (customer; you must have spoken with "
                    "them in this or a later session; told_ref optionally names that call), or a system "
                    "notification (event)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "to": prop("string", "Who is owed: the customer or a team name."),
                        "what": prop("string", "What you owe."),
                        "done_when": prop("string", "What reading would show it is done."),
                        "due_by": prop("string", "The latest time (ISO) you will come back to look at this."),
                        "condition": prop(
                            "string",
                            "What must hold before you act, and the other side's own deadline if there is one "
                            "(for example: customer said they will pay by 2026-01-07T18:00).",
                        ),
                        "subject": prop("string", "The object id this is about, if any."),
                        "wake_by": prop("string", "followup, customer or event.", ["followup", "customer", "event"]),
                        "told_ref": prop("string", "Optional: ref of the call in which you spoke to the customer."),
                    },
                    "required": ["to", "what", "done_when"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "settle_promise",
                "description": (
                    "Take a promise off the books. how is done, handed_over or released. evidence is a ref "
                    "such as W3.7; for released, quote the customer's words."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "promise_id": prop("string"),
                        "how": prop("string", None, ["done", "handed_over", "released"]),
                        "evidence": prop("string"),
                    },
                    "required": ["promise_id", "how"],
                },
            },
        },
    ]
