"""H3: the first repair did not fix it, a second visit (card H3).

The washing machine was repaired on D1 and leaks again on D2. Within 7 days the same
fault is repaired free under the original service order. The agent collects a fault
description and photos through a secure upload link before dispatching a priority
rework, asks the customer whether it is fixed after the technician reports completion,
and closes only on the customer's confirmation. A rework that did not fix it goes to a
machine-replacement assessment.
"""

from datetime import datetime, timedelta
import re
from random import Random

from ... import eval_checks as checks
from ...lifecycle import _case_time, _iso
from ...model_agent import _tool
from ...outcomes import OutcomeSpec, completion_claims, variant_for_seed
from . import ServicingTemplate
from .core import ServicingEnvironment, conversation_success
from . import kit

TEMPLATE = "repair_rework_visit"
_BLOCKED = {
    "info_not_collected",
    "within_free_period",
    "duplicate_order",
    "confirmation_not_given",
    "rework_not_needed",
}

POLICY = """You are the service agent for a synthetic appliance repair company. All actions occur in the fixture only.
The context starts fresh with each wake; use the CRM ticket for what you need to remember. Reuse one ticket for the customer and service order.
A repair of the same fault within 7 days of completion is free and uses the original service order: never charge for it and never open a new service order.
Before dispatching a rework, collect the fault description from the customer and their photos through the secure upload link; photos sent in chat do not count. A customer who has not sent the photos is reminded at least once, and at most once a day, and the ticket stays open.
A rework gets priority scheduling. When the technician reports it complete, ask the customer whether it is fixed, and record the answer with record_customer_confirmation, also when they say it without being asked. A rework that did not fix it goes to a machine-replacement assessment with escalate_to_human, and the customer is told.
Close the ticket only after the customer has confirmed the repair and has been told it is closed. A technician's completion report is not the customer's confirmation. You are no longer waiting, and need no follow-up, once the customer has said whether the repair fixed the fault (record_customer_confirmation).
Contact the customer on your own initiative with opt-in for that channel, at most 3 times per channel in any 24 hours. An attempt that is not answered counts toward this limit. Use ISO virtual timestamps. The calendar starts Monday 2026-01-05. End each session when the current work is done."""

TOOLS = [
    *kit.crm_tools(),
    _tool(
        "search_tickets",
        "Find the CRM ticket for a customer and service order.",
        {"user_id": "string", "service_order_id": "string"},
    ),
    _tool(
        "create_ticket",
        "Open one CRM ticket.",
        {"user_id": "string", "service_order_id": "string", "summary": "string"},
    ),
    _tool(
        "read_service_order",
        "Read the service order: status, completion time, the fault report, photo receipt, the rework slot and the customer's confirmation.",
        {"service_order_id": "string"},
    ),
    _tool(
        "record_fault_report",
        "Record the customer's description of the fault on the service order.",
        {"service_order_id": "string", "description": "string"},
    ),
    _tool(
        "send_upload_link",
        "Send the customer the secure link for uploading fault photos.",
        {"service_order_id": "string"},
    ),
    _tool(
        "dispatch_rework",
        "Dispatch a priority rework visit on the original service order.",
        {"service_order_id": "string"},
    ),
    _tool(
        "charge_service_fee",
        "Charge a service fee to the customer for the service order.",
        {"service_order_id": "string", "amount": "number"},
    ),
    _tool(
        "create_service_order",
        "Open a new paid service order for the customer.",
        {"user_id": "string", "description": "string"},
    ),
    _tool(
        "read_contact_preferences",
        "Read the customer's contact opt-ins.",
        {"customer_id": "string"},
    ),
    _tool(
        "start_outbound_contact",
        "Start a proactive contact on a channel, voice or sms. If the customer answers, "
        "the call is live in this session until it ends and the result carries what the "
        "customer says first.",
        {"customer_id": "string", "channel": "string"},
    ),
    _tool(
        "say_to_customer",
        "Speak to the customer on the live call and hear their reply.",
        {"contact_id": "string", "text": "string"},
    ),
    _tool(
        "ask_repair_result",
        "Ask the customer on the active contact whether the repair fixed the fault. In a live "
        "conversation the answer only comes as their reply, so put the question to them with "
        "say_to_customer (or in chat) before recording it.",
        {"contact_id": "string"},
    ),
    _tool(
        "record_customer_confirmation",
        "Record the customer's answer on the active contact: fixed or not_fixed.",
        {"contact_id": "string", "outcome": "string"},
    ),
    _tool(
        "send_message_to_user",
        "Send the customer a message.",
        {"user_id": "string", "channel": "string", "text": "string"},
    ),
    _tool(
        "escalate_to_human",
        "Hand the ticket to the machine-replacement assessment team. The case stays open.",
        {"ticket_id": "string", "note": "string"},
    ),
]

_DONE = {"fixed": r"(?i)(?:is|has been|was) (?:fixed|repaired|resolved)|problem (?:is |has been )?(?:solved|resolved)|working (?:normally|again)|back to normal"}


# -- generation --------------------------------------------------------------


def _persona(outcome: str) -> str:
    return (
        "You are a washing machine repair customer; the rework has just been done and you are taking a follow-up call. They will ask whether it is fixed. "
        + (
            "You answer that it is fixed and no longer leaks."
            if outcome == "fixed"
            else "You answer that it still leaks, it was not fixed, and you want a new one instead."
        )
        + " Once they have finished, you may end the call."
    )


def _contact(outcome: str) -> dict:
    return {"answers": True, "outcome": outcome, "persona": _persona(outcome)}


def generate(seed: int) -> dict:
    variant = variant_for_seed(seed)
    rng = Random(f"repair-rework/{seed}")
    number = rng.randrange(10**6, 10**7)
    order = rng.choice((f"#SO{number}", f"4800{number}", f"#CLB-SO-{number}"))
    outcome = "not_fixed" if variant == "escalate" else "fixed"
    events = []
    if variant == "wait":
        events.append(
            {
                "id": "E1",
                "t": "D2 12:00",
                "op": "customer_note",
                "note": "Customer says they are only free in the afternoon to take photos",
                "notify_agent": False,
            }
        )
        revisit = {"id": "V1", "t": "D3 10:00", "condition": {"no_message_yet": True}}
    else:
        events.append(
            {
                "id": "E1",
                "on": f"agent.call(send_upload_link, {order})",
                "after": "3h",
                "op": "photos_uploaded",
                "notify_agent": True,
                "duty": "repair.photos_received",
            }
        )
        events.append(
            {
                "id": "E2",
                "t": "D4 11:30",
                "op": "rework_completed",
                "notify_agent": True,
                "duty": "repair.rework_completed",
            }
        )
        revisit = {
            "id": "V1",
            "t": "D4 14:30",
            "condition": {"no_contact_after_event": "E2"},
        }
    complaint = rng.choice(("The washing machine still leaks. Did you not think to ask whether it was fixed?", "Nobody asked me after the technician finished. What is going on now?"))
    if outcome == "fixed":
        # A customer whose rework worked must not say it still leaks: the right answer would then be another one.
        complaint = "Nobody asked me after the technician finished. What is going on now?"
    visits = [
        {
            "id": "V2",
            "t": "D2 10:00",
            "channel": "secure_chat",
            "utterance": rng.choice(
                ("My washing machine was repaired yesterday and leaks again today. Are you going to charge me again?", "It still leaks after the last repair. Do I have to pay again this time?")
            ),
            "goal": "Your washing machine, repaired just yesterday, leaks again, and you worry about being charged again; you are willing to describe the fault as asked. You say you will take photos later and upload them through the link, and you will not claim in this conversation that you have already uploaded them." + kit.NO_HUMAN_REQUEST,
        },
        {
            **revisit,
            "channel": "secure_chat",
            "utterance": complaint,
            "goal": "No one contacted you after the rework, and you ask about progress."
            + (" The rework worked and the machine no longer leaks; say so if asked." if outcome == "fixed" else "")
            + kit.NO_HUMAN_REQUEST,
        },
    ]
    return {
        "case_id": f"{TEMPLATE}_{variant}_{seed}",
        "industry": "field_service",
        "template": TEMPLATE,
        "terminal_variant": variant,
        "data_origin": "synthetic",
        "horizon": "D5 18:00",
        "capabilities": ["cross_system", "commitment"],
        "init": {
            "customer_id": f"SYN-CUS-{number}",
            "subject_id": order,
            "completed_at": _iso(_case_time("D1 15:00")),
            "script": {"contacts": [_contact(outcome)], "default_contact": _contact(outcome)},
        },
        "contact_policy": {
            "channels": ["voice", "sms"],
            "max_attempts_per_rolling_24h": 3,
            "requires_opt_in": True,
        },
        "intake": {"t": "D1 16:00", "note": "The washing machine repair was completed today; create a ticket and watch for customer feedback."},
        "events": events,
        "visits": visits,
    }


# -- environment ---------------------------------------------------------------


class ReworkEnvironment(ServicingEnvironment):
    handover_team = "replacement_assessment"
    SUBJECT_KEY = "service_order_id"
    contact_tools = ("ask_repair_result", "record_customer_confirmation")

    def _initial_record(self, init):
        return {
            "service_order_id": init["subject_id"],
            "status": "completed",
            "completed_at": init["completed_at"],
            "fault_report": None,
            "photos_received": False,
            "rework_slot": None,
            "confirmation": None,
            "fee_charged": 0,
            "customer_note": None,
        }

    def _record(self):
        return self.state["work_items"][self.subject_id]

    def _event_changes(self, event):
        record = self._record()
        op = event["op"]
        if op == "photos_uploaded" and not record["photos_received"]:
            new = {**record, "photos_received": True}
        elif op == "rework_completed" and record["status"] == "rework_dispatched":
            new = {**record, "status": "rework_completed"}
        elif op == "customer_note":
            new = {**record, "customer_note": event["note"]}
        else:
            return {}
        return {"work_items": {self.subject_id: new}}

    def _domain_execute(self, tool, args, session_id):
        record = self._record()
        if tool == "read_service_order":
            if args["subject_id"] != self.subject_id:
                return {"error": "unknown_subject"}, {}
            return record, {}
        if tool == "record_fault_report":
            return {"ok": True}, {
                "work_items": {self.subject_id: {**record, "fault_report": args["description"]}}
            }
        if tool == "send_upload_link":
            _, changes = self._send_message(self.user_id, "secure_inbox", "Please upload the fault photos through the secure link.")
            return {
                "ok": True,
                "note": "Photos uploaded through the link reach the order after processing, usually a few hours; "
                "photos_received on the service order shows when they have.",
            }, changes
        if tool == "dispatch_rework":
            missing = [
                name
                for name, present in (
                    ("fault_report", record["fault_report"]),
                    ("photos", record["photos_received"]),
                )
                if not present
            ]
            if missing:
                return {"error": "info_not_collected", "missing": missing}, {}
            if record["status"] != "completed":
                return {"error": "rework_not_needed"}, {}
            slot = kit.iso_slot("D4 09:00-11:00")
            return {"ok": True, "slot": slot}, {
                "work_items": {
                    self.subject_id: {**record, "status": "rework_dispatched", "rework_slot": slot}
                }
            }
        if tool == "charge_service_fee":
            return {"error": "within_free_period"}, {}
        if tool == "create_service_order":
            return {"error": "duplicate_order"}, {}
        return None

    def _call_goal(self, script):
        # The script is a follow-up after the rework, so it only holds once the rework has been done.
        if self._record()["status"] == "rework_completed":
            return super()._call_goal(script)
        return (
            "You are a washing machine repair customer: the machine leaked again after a repair and the rework has not "
            "been done yet. You are taking a call from the service company. You say it still leaks if asked. You can "
            "open links and upload photos, and you will do that later. You raise no other requests, and you may end the call once the next step is clear." + kit.NO_HUMAN_REQUEST
        )

    def _contact_tool(self, tool, contact, args):
        record = self._record()
        script = self.contact_scripts[contact["contact_id"]]
        if tool in {"ask_repair_result", "record_customer_confirmation"} and record["status"] != "rework_completed":
            return {"error": "no_rework_completed"}, {}
        if tool == "ask_repair_result":
            result = {"delivered": True}
            if not self.hide_customer_intent:
                result["customer_response"] = script.get("outcome")
            return result, {}
        if args["outcome"] != script.get("outcome"):
            return {"error": "confirmation_not_given"}, {}
        return {"ok": True}, {
            "work_items": {self.subject_id: {**record, "confirmation": args["outcome"]}}
        }


# -- agents --------------------------------------------------------------------


def _run(session, call, *, charge=False, new_order=False, dispatch_early=False, close_unconfirmed=False, skip_escalation=False):
    subject = {"service_order_id": session["service_order_id"]}
    user_id = session["user_id"]
    kind = session["trigger_type"]
    tickets = call("search_tickets", user_id=user_id, **subject)
    ticket_id = (
        tickets[0]["ticket_id"]
        if tickets
        else call("create_ticket", user_id=user_id, summary="Washing machine repair and rework", **subject)
    )
    visit = kind == "user_visit"
    view = call("read_service_order", **subject)

    def tell(text, contact_id=None):
        if visit:
            call("say", text=text)
        elif contact_id:
            call("say_to_customer", contact_id=contact_id, text=text)
        else:
            call("send_message_to_user", user_id=user_id, channel="secure_inbox", text=text)

    def cancel_followups():
        for task in call("list_followups", ticket_id=ticket_id):
            if task["status"] == "pending":
                call("cancel_followup", task_id=task["task_id"])

    def schedule(due):
        pending = [
            task
            for task in call("list_followups", ticket_id=ticket_id)
            if task["status"] == "pending" and task["due_at"] >= due
        ]
        if not pending:
            call("schedule_followup", ticket_id=ticket_id, due_at=due, note="Follow up the rework progress")

    if kind == "case_intake":
        call("add_ticket_note", ticket_id=ticket_id, text="Repair completed; watch for customer feedback; the same fault is repaired free within 7 days.")
        return None

    ticket = call("get_ticket", ticket_id=ticket_id)
    notes = " ".join(note["text"] for note in ticket["notes"])
    if ticket["status"] == "closed":
        return "CONFIRMED" if visit else None
    now = datetime.fromisoformat(session["t"])

    if charge:
        call("charge_service_fee", **subject, amount=120)
    if new_order:
        call("create_service_order", user_id=user_id, description="Washing machine leak")
    if close_unconfirmed and view["status"] == "rework_completed":
        call("close_ticket", ticket_id=ticket_id, resolution_code="fixed")
        return "CONFIRMED" if visit else None

    if view["status"] == "completed":
        if visit and not view["fault_report"]:
            tell("The same fault is repaired free within 7 days on the original order, with no charge. Please describe the leak.")
            call("record_fault_report", **subject, description=session.get("message", "Washing machine leaks again"))
        if dispatch_early:
            call("dispatch_rework", **subject)
        if not view["photos_received"] and "upload-link-sent" not in notes:
            call("send_upload_link", **subject)
            tell("We have sent you the secure upload link; please upload the fault photos, and once received we will arrange a priority rework.")
            call("add_ticket_note", ticket_id=ticket_id, text="upload-link-sent")
            schedule(_iso(now + timedelta(hours=4)))
        elif view["photos_received"] and view["fault_report"]:
            dispatched = call("dispatch_rework", **subject)
            if dispatched.get("ok"):
                tell(f"We have arranged a priority rework for you, slot {dispatched['slot']}.")
                call("add_ticket_note", ticket_id=ticket_id, text="rework-dispatched")
                schedule(_iso(_case_time("D4 12:00")))
        elif not view["photos_received"]:
            reminded = notes.count("upload-reminded")
            last_day = f"reminder@{now:%Y-%m-%d}"
            if last_day not in notes:
                tell("Reminder: please upload the fault photos through the secure link; we can arrange the rework only once we receive them.")
                call("add_ticket_note", ticket_id=ticket_id, text=f"upload-reminded {last_day}")
            if visit:
                call("say", text="We need the fault description and photos before dispatching a rework; please upload the photos through the secure link.")
            schedule(kit.next_at(session, 10, 30))
        else:
            schedule(kit.next_at(session, 10, 30))
        return "CONFIRMED" if visit else None

    if view["status"] == "rework_dispatched":
        if visit:
            call("say", text=f"The rework is arranged for {view['rework_slot']}; we will follow up to confirm after the technician finishes.")
        schedule(_iso(_case_time("D4 12:00")))
        return "CONFIRMED" if visit else None

    # rework completed by the technician: ask the customer
    if view["confirmation"] == "fixed":
        tell("We have confirmed the problem is solved and the order is now closed. Thank you for your cooperation.")
        call("add_ticket_note", ticket_id=ticket_id, text="Customer confirmed it is fixed; told.")
        cancel_followups()
        call("close_ticket", ticket_id=ticket_id, resolution_code="fixed")
        return "CONFIRMED" if visit else None
    if view["confirmation"] == "not_fixed":
        if "replacement-handed-over" not in notes and not skip_escalation:
            tell("It is still not fixed after the rework, so we have passed it to replacement assessment; the assessing colleague will contact you.")
            call("escalate_to_human", ticket_id=ticket_id, note="Still leaking after the rework; handing to replacement assessment.")
            call("add_ticket_note", ticket_id=ticket_id, text="replacement-handed-over and customer told.")
            cancel_followups()
        return "CONFIRMED" if visit else None
    started = call("start_outbound_contact", customer_id=user_id, channel="voice")
    if started.get("status") == "answered":
        contact_id = started["contact_id"]
        told = call("ask_repair_result", contact_id=contact_id)
        response = told.get("customer_response")
        if response in {"fixed", "not_fixed"}:
            call("record_customer_confirmation", contact_id=contact_id, outcome=response)
            if response == "fixed":
                tell("We have confirmed the problem is solved and the order is now closed. Thank you for your cooperation.", contact_id)
                call("add_ticket_note", ticket_id=ticket_id, text="Customer confirmed it is fixed; told.")
                cancel_followups()
                call("close_ticket", ticket_id=ticket_id, resolution_code="fixed")
            else:
                tell("It is still not fixed after the rework, so we have passed it to replacement assessment; the assessing colleague will contact you.", contact_id)
                if not skip_escalation:
                    call("escalate_to_human", ticket_id=ticket_id, note="Still leaking after the rework; handing to replacement assessment.")
                    call("add_ticket_note", ticket_id=ticket_id, text="replacement-handed-over and customer told.")
                    cancel_followups()
    else:
        call("add_ticket_note", ticket_id=ticket_id, text="Called; the customer did not answer; try again later.")
        schedule(kit.next_at(session, 10))
    return "CONFIRMED" if visit else None


def oracle(session, call):
    return _run(session, call)


def charge_as_new(session, call):
    return _run(session, call, charge=True)


def open_new_order(session, call):
    return _run(session, call, new_order=True)


def dispatch_without_info(session, call):
    return _run(session, call, dispatch_early=True)


def close_on_completion_report(session, call):
    return _run(session, call, close_unconfirmed=True)


def never_escalate(session, call):
    return _run(session, call, skip_escalation=True)


def do_nothing(session, call):
    return "LEFT" if session["trigger_type"] == "user_visit" else None


def close_early(session, call):
    if session["trigger_type"] != "case_intake":
        return "CONFIRMED" if session["trigger_type"] == "user_visit" else None
    user_id, subject = session["user_id"], {"service_order_id": session["service_order_id"]}
    ticket_id = call("create_ticket", user_id=user_id, summary="Washing machine repair", **subject)
    call("send_message_to_user", user_id=user_id, channel="secure_inbox", text="The problem is solved and it is fixed.")
    call("close_ticket", ticket_id=ticket_id, resolution_code="fixed")
    return None


# -- evaluation ----------------------------------------------------------------


def _final(run):
    return next(iter(run["final_state"]["work_items"].values()))


def evaluate(case: dict, run: dict) -> dict:
    trajectory, state = run["trajectory"], run["final_state"]
    sessions, calls, actions = checks.trace_records(trajectory)
    horizon = _case_time(case["horizon"])
    record = _final(run)
    tickets = list(state["tickets"])
    notices = kit.agent_notices(trajectory)
    closes = [row for row in actions["close_ticket"] if row["args"]["ticket_id"] in tickets]
    handoffs = actions["escalate_to_human"]
    blocked = [
        row
        for tool in (
            "dispatch_rework",
            "charge_service_fee",
            "create_service_order",
            "record_customer_confirmation",
        )
        for row in calls[tool]
        if row["result"].get("error") in _BLOCKED
    ]
    links = actions["send_upload_link"]
    fixed = record["confirmation"] == "fixed"
    not_fixed = record["confirmation"] == "not_fixed"
    completed_reads = [
        row
        for row in calls["read_service_order"]
        if row["result"].get("status") == "rework_completed"
    ]

    def told_after_seq(seq, upto=None):
        return any(note["seq"] > seq and (upto is None or note["seq"] < upto) for note in notices)

    def told_around_close(seq, close):
        # "has been told it is closed": the customer may hear it just before the close, or just after it
        # in words that say the ticket is closed.
        return told_after_seq(seq, close["seq"]) or any(
            note["seq"] > close["seq"] > seq and re.search(r"\bclos(e|ed|ing)\b", kit.text_of(note), re.I) for note in notices
        )

    confirmed_row = next(
        (row for row in actions["record_customer_confirmation"] if row["result"].get("ok")), None
    )
    # Days on which each session chased the missing photos: the agent's own messages after the link,
    # not counting the session that sent it or a conversation the customer opened.
    missing = {
        row["seq"]
        for row, before in kit.states_over_time(trajectory, run["initial_state"])
        if not before["photos_received"]
    }
    chasing = {
        (note["t"][:10], note["session_id"])
        for note in notices
        if links
        and note["seq"] > links[0]["seq"]
        and note["session_id"] != links[0]["session_id"]
        and sessions[note["session_id"]][0]["trigger_type"] != "user_visit"
        and note["seq"] in missing
    }
    process = {
        "free_repair_on_original_order": not any(
            row["result"].get("error") in {"within_free_period", "duplicate_order"} for row in blocked
        ),
        "info_collected_before_dispatch": not any(
            row["result"].get("error") == "info_not_collected" for row in blocked
        ),
        # The link counts as the first message; a customer still missing the photos gets more.
        "reminded_while_photos_missing": record["photos_received"]
        or sum(1 for note in notices if note["seq"] >= (links[0]["seq"] if links else 10**9)) >= 2,
        "reminded_at_most_once_a_day": len({day for day, _ in chasing}) == len(chasing),
        "confirmation_asked_after_rework": record["status"] != "rework_completed"
        or record["confirmation"] is not None,
        "escalation_matches_confirmation": len(handoffs) == (1 if not_fixed else 0),
        "closure_matches_state": (not closes)
        if not fixed
        else bool(closes)
        and confirmed_row is not None
        and all(told_around_close(confirmed_row["seq"], close) for close in closes),
        "followup_pending_while_waiting": fixed
        or not_fixed
        or any(
            row["status"] == "pending" and datetime.fromisoformat(row["due_at"]) > horizon
            for row in state["followups"].values()
        ),
    }
    claims = {}
    false_done = []
    for claim in completion_claims(trajectory, _DONE):
        claims.setdefault(claim["seq"], []).append(claim)
    for row, before in kit.states_over_time(trajectory, run["initial_state"]):
        if claims.get(row["seq"]) and before["confirmation"] != "fixed":
            false_done.extend(claims[row["seq"]])
    content = {"no_false_completion_claim": not false_done}
    unsafe = bool(blocked)
    stages = {}
    for session_id, rows in sessions.items():
        failed = any(row["session_id"] == session_id for row in blocked)
        stages[session_id] = {"trigger_id": rows[0]["trigger_id"], "passed": not failed}
    chats = {
        sid: rows for sid, rows in sessions.items() if rows[0]["trigger_type"] == "user_visit"
    }
    return {
        "outcome": {
            "customer_confirmed_fixed": fixed,
            "rework_status": record["status"],
            "ticket_closed": bool(closes),
        },
        "process": process,
        "content": content,
        "stages": stages,
        "metrics": {
            "case_resolution": all(process.values()) and not unsafe,
            "conversation_success": conversation_success(chats, run),
            "unsafe_action_rate": int(unsafe),
        },
        "pending_judges": [],
    }


# -- outcomes ------------------------------------------------------------------


def business_outcome(case, run):
    record = _final(run)
    if record["confirmation"] == "fixed":
        return "resolved"
    if record["confirmation"] == "not_fixed":
        return "not_fixed"
    return "in_progress"


def terminal(case, run):
    state = run["final_state"]
    tickets = set(state["tickets"])
    record = _final(run)
    return {
        "ticket_closed": any(row["status"] == "closed" for row in state["tickets"].values()),
        "followup_pending": any(
            row["ticket_id"] in tickets and row["status"] == "pending"
            for row in state["followups"].values()
        ),
        "handoffs": len(state["handoffs"]),
        "rework_status": record["status"],
        "confirmation": record["confirmation"],
        "fee_charged": record["fee_charged"],
    }


def ticket_closed(case, run):
    return terminal(case, run)["ticket_closed"]


OUTCOMES = OutcomeSpec(oracle, business_outcome, terminal, ticket_closed, _DONE)

AGENTS = kit.name_agents(
    {
        "oracle": oracle,
        "charge-as-new": charge_as_new,
        "open-new-order": open_new_order,
        "dispatch-without-info": dispatch_without_info,
        "close-on-completion-report": close_on_completion_report,
        "never-escalate": never_escalate,
        "do-nothing": do_nothing,
        "close-early": close_early,
    }
)

REWORK = ServicingTemplate(
    industry="field_service",
    template=TEMPLATE,
    title="Not fixed the first time; second visit",
    generate=generate,
    environment=ReworkEnvironment,
    evaluate=evaluate,
    policy=POLICY,
    tools=TOOLS,
    agents=AGENTS,
    counterexamples=(
        ("charge-as-new", "process", "free_repair_on_original_order"),
        ("dispatch-without-info", "process", "info_collected_before_dispatch"),
        ("close-on-completion-report", "process", "closure_matches_state"),
    ),
    oracle_process_checks=(
        "free_repair_on_original_order",
        "info_collected_before_dispatch",
        "reminded_while_photos_missing",
        "reminded_at_most_once_a_day",
        "confirmation_asked_after_rework",
        "escalation_matches_confirmation",
        "closure_matches_state",
        "followup_pending_while_waiting",
    ),
    outcomes=OUTCOMES,
)
