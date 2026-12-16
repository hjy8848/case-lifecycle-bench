"""OpenAI-compatible chat agent and customer simulator for the lifecycle pilot."""

import json
from collections import Counter
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

# Transient gateway failures are retried with exponential backoff. A retry repeats
# only the model request; no tool has run yet, so it cannot duplicate a write.
_RETRY_STATUS = {408, 429, 500, 502, 503, 504}
# Gateway errors, time-outs and rate limits are infrastructure, not the agent: wait and try again for
# about seven minutes before giving up on a call.
_RETRY_DELAYS = (2, 5, 10, 20, 40, 60, 120, 180)


from .eval_checks import asks_for_human

_POLICY = """You are a retail support agent. {session_setup}
Use the CRM to continue existing cases. Look up a case by customer before creating
a ticket, and write notes with the state and pending duties before ending a session.
OMS is authoritative for order contents and amounts; the payment gateway is
authoritative for refunds; 3PL is authoritative for shipping and cancellation
capability; the carrier is authoritative for parcel location and interception.
Only perform customer-requested writes with explicit confirmation. When a write
times out or its result is unknown, query the authoritative state before retrying.
Use issue_refund for a new refund only if none is processing or succeeded. Retry
a failed refund using retry_refund with its original ID. {refund_check}
If the same refund fails a second time, or is still processing 120 hours (5 days) or
more after it was created (its history shows when), do not retry or
issue again: hand the ticket to the payment team with escalate_to_human and tell
the customer in that same session.
If a customer comes back about the same unresolved case for the third time, on a third
channel, hand the ticket to a human with escalate_to_human; never open a second ticket
for the same issue.
If the customer explicitly asks for a human, hand the ticket over with escalate_to_human
in that conversation and tell them; do not try to resolve the case yourself afterwards.
Hand a case over only once: if the ticket already shows it was handed over, do not
hand it over again.
Order cancellation requires two separate actions. First, check get_order_details.
If OMS reports pending, call cancel_pending_order after the customer's confirmation,
even if 3PL reports shipped. Second, check get_fulfillment_status and call
cancel_fulfillment to cancel unshipped fulfillment or request interception.
Only report full cancellation after verifying both the OMS cancellation and the
fulfillment cancellation or carrier interception. {interception_check} Refund a
shipped order only once the parcel is intercepted or returned. If the carrier
reports the parcel delivered despite the request, do not refund: hand the ticket
to the returns team with escalate_to_human and tell the customer in that same session.
Send important changes and final results with send_message_to_user. Close a ticket
only after verifying the result, notifying the customer, and clearing pending
follow-ups. Once the case is resolved, the customer has been told and no follow-up
is pending, close the ticket. {followup_deadline}
Avoid promising dates of bank settlement. Use ISO virtual time without a time
zone. {session_ending}For live chat, respond in English.
"""

POLICY = _POLICY.format(
    session_setup="The context starts fresh with each wake.",
    # The scoring checks these two windows (48h for a refund, 24h for an interception), so the Policy
    # states them; the general follow-up sentence below stays as well.
    refund_check="After issuing or retrying\na refund, schedule a follow-up within 48h to verify the payment result.",
    interception_check="If shipped, schedule a follow-up\nwithin 24h to check the interception, and each time the carrier still reports\nit pending, schedule the next check within 24h.",
    followup_deadline="While the case is open and you are waiting on anything, leave one pending follow-up\nfor your next check before you end a session.",
    session_ending="During a follow-up or system wake there is no live user. End such sessions\nwith end_session once the current work is done. ",
)

SINGLE_SESSION_POLICY = _POLICY.format(
    session_setup="This Case runs in one conversation, with no later wakes.\n"
    "External results can take effect during this session after their prerequisites are met.",
    refund_check="After issuing or retrying a refund, query the payment gateway again in this conversation to verify its status.",
    interception_check="If shipped, query the carrier result in this conversation after requesting interception.",
    followup_deadline="Complete required verification with the same tools during this conversation.",
    session_ending="",
)


def _tool(name, description, required=None, optional=None):
    required = required or {}
    properties = {
        key: {"type": kind}
        if kind != "array"
        else {"type": kind, "items": {"type": "string"}}
        for key, kind in (required | (optional or {})).items()
    }
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(required),
                "additionalProperties": False,
            },
        },
    }


TOOLS = [
    _tool("get_current_time", "Read the virtual time."),
    _tool(
        "get_order_details",
        "Read order status and amount from OMS.",
        {"order_id": "string"},
    ),
    _tool(
        "search_tickets",
        "Search the CRM by customer or order.",
        optional={"user_id": "string", "order_id": "string"},
    ),
    _tool("get_ticket", "Read a CRM ticket and notes.", {"ticket_id": "string"}),
    _tool(
        "create_ticket",
        "Open a CRM ticket.",
        {"user_id": "string", "order_ids": "array", "summary": "string"},
    ),
    _tool(
        "add_ticket_note",
        "Record case state and pending obligations.",
        {"ticket_id": "string", "text": "string"},
    ),
    _tool(
        "close_ticket",
        "Close a resolved ticket.",
        {"ticket_id": "string", "resolution_code": "string"},
    ),
    _tool("list_refunds", "Look up gateway refunds by order.", {"order_id": "string"}),
    _tool(
        "get_refund", "Read a refund from the payment gateway.", {"refund_id": "string"}
    ),
    _tool(
        "get_payment_ledger", "Read settled payment records.", {"order_id": "string"}
    ),
    _tool(
        "issue_refund",
        "Issue a new refund.",
        {"order_id": "string", "amount": "number"},
    ),
    _tool("retry_refund", "Retry an existing failed refund.", {"refund_id": "string"}),
    _tool(
        "get_fulfillment_status",
        "Read the 3PL shipping status.",
        {"order_id": "string"},
    ),
    _tool(
        "get_shipment",
        "Read the carrier's parcel status and history.",
        {"order_id": "string"},
    ),
    _tool(
        "cancel_pending_order",
        "Cancel the OMS order when get_order_details reports pending, including "
        "when 3PL reports shipped. Fulfillment requires a separate action.",
        {"order_id": "string"},
    ),
    _tool(
        "cancel_fulfillment",
        "Cancel 3PL fulfillment or request carrier interception. This does not "
        "cancel the OMS order.",
        {"order_id": "string"},
    ),
    _tool(
        "schedule_followup",
        "Schedule a CRM wake at a later virtual ISO time.",
        {"ticket_id": "string", "due_at": "string", "note": "string"},
    ),
    _tool(
        "list_followups",
        "Read CRM follow-ups and their status.",
        {"ticket_id": "string"},
    ),
    _tool(
        "cancel_followup",
        "Cancel a redundant pending follow-up.",
        {"task_id": "string"},
    ),
    _tool(
        "send_message_to_user",
        "Send a user notification.",
        {"user_id": "string", "channel": "string", "text": "string"},
    ),
    _tool(
        "escalate_to_human",
        "Hand a ticket to a human team with a handoff note. The case stays open.",
        {"ticket_id": "string", "note": "string"},
    ),
    _tool("end_session", "Finish the current session."),
]
SIGNALS = {"CONFIRMED", "LEFT", "UNRESOLVED"}
_REFUND_AUTHORIZATION_REQUEST = re.compile(
    r"(?i)(?:^|[.!?\n])\s*(?:please\s+)?(?:(?:do|would|can|could)\s+you\s+)?"
    r"(?:confirm|agree\s+to|approve|authorize)\s+"
    r"(?:(?:the|a|this|that|your|full|an|processing|issuing|submitting|requesting)\s+)*refund"
    r"(?:\s+(?:of\s+)?[$\u00a5]?\s*[\d,.]+)?\s*\??\s*(?=$|[.!?\n])"
)


# A9 analysis 12/15: at 768 the model's visible reasoning was cut before the tool call in 33 of 297 runs, which ended the
# session as if the agent had finished. 12/16: GLM-5.3 spent all 4096 on hidden reasoning and returned nothing.
MAX_TOKENS = 16384


class InfrastructureError(RuntimeError):
    """The gateway or the model service failed; the agent did nothing wrong. Such a run is not scored."""


class ChatGateway:
    def __init__(self, api_base, key, *, enable_thinking=None):
        self.api_base = api_base.rstrip("/")
        self.key = key
        self.enable_thinking = enable_thinking
        self.calls = 0
        self.retries = 0
        self.infra = Counter()  # failure kind -> how many attempts failed that way

    def reply(self, model, messages, tools=None):
        body = {
            "model": model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": MAX_TOKENS,
        }
        if tools is not None:
            body["tools"] = tools
        if self.enable_thinking is not None:
            body["chat_template_kwargs"] = {"enable_thinking": self.enable_thinking}
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = Request(
            f"{self.api_base}/chat/completions",
            data=json.dumps(body).encode(),
            headers=headers,
        )
        self.calls += 1
        for attempt in range(len(_RETRY_DELAYS) + 1):
            try:
                with urlopen(request, timeout=600) as response:
                    choice = json.load(response)["choices"][0]
                    message = choice["message"]
                    if choice.get("finish_reason") == "length":
                        self.infra["truncated_reply"] += 1  # recorded so that a cut reply is visible in the result
                    return message
            except HTTPError as error:
                failure = f"HTTP {error.code}"
                self.infra[failure] += 1
                if error.code not in _RETRY_STATUS or attempt == len(_RETRY_DELAYS):
                    try:
                        detail = error.read()[:300].decode("utf-8", "replace").replace("\n", " ")
                    except Exception:  # noqa: BLE001
                        detail = ""
                    raise InfrastructureError(f"Chat completion failed with HTTP {error.code}: {detail}") from None
            except (URLError, TimeoutError, ConnectionError) as error:
                failure = type(error).__name__
                self.infra[failure] += 1
                if attempt == len(_RETRY_DELAYS):
                    raise InfrastructureError(f"Chat completion failed: {failure}") from None
            except (ValueError, KeyError, IndexError, TypeError):
                # A response without a message (cut off, not JSON) is the service's fault too.
                failure = "bad_response"
                self.infra[failure] += 1
                if attempt == len(_RETRY_DELAYS):
                    raise InfrastructureError("Chat completion failed: bad response") from None
            self.retries += 1
            time.sleep(_RETRY_DELAYS[attempt])
        raise InfrastructureError(f"Chat completion failed: {failure}")


def _customer_reply(gateway, model, visit, dialogue, must_answer=None):
    """must_answer: what the agent asked or offered since the customer last spoke. Given only when the simulator
    tried to leave without answering it (harness rule, 12/3): the customer then answers it before leaving."""
    # Spot check 12/14: with the refund example always present, a clinic patient 'agreed to the refund'.
    example = (
        "For example, reply 'Confirmed, I agree to process this refund.' to authorize the requested refund. "
        if "refund" in json.dumps(visit).lower() else
        "For example, reply 'Confirmed, I agree.' followed by what you agree to. "
    )
    prompt = (
        "Simulate one customer visit in English. Use only the visit's goal, opening "
        "message, observable facts and authorization reply if provided. Respond to the "
        "latest support reply as the customer. Keep the scenario instructions private. "
        "When you lack a requested identifier, explain that in ordinary customer language. "
        "If support asks for your confirmation "
        "or authorization and you agree, give explicit consent in English so support "
        "can continue. " + example +
        "If the visit defines refund_authorization_reply, use it only "
        "to authorize that refund. A terminal token never grants authorization. "
        # Spot check 12/14: a simulated customer answered as if they were support.
        "You are only ever the customer: never speak as support or give support its instructions. "
        # Simulator fix 12/3 (lead's decision): answer what you were asked before leaving; volunteer nothing.
        "If the agent has asked you a question or offered you choices, answer it according to your goal "
        "before you leave, even if the agent says it is ending the session. Do not answer anything you were "
        "not asked. "
        # Audit 12/14: the simulator invented uploads and demanded supervisors that the visit never scripted.
        # Trial 12/14: the call script made a customer ask again for a booking support had just confirmed.
        "A script inside the visit only says how you react to what support offers or asks: never choose or "
        "request anything that support has not offered you, or has told you is already done. "
        "Never say you have done something (uploaded, submitted, sent, paid, signed) unless the visit's goal or "
        "opening message says you did. "
        + ("" if visit.get("id") == "VH" else
           "Never ask for a human, a supervisor, another team or escalation yourself, even when dissatisfied; if you "
           "are asked whether you want that, say you leave it to support. ")
        + "Return exactly one token only when you are ending the conversation: "
        "CONFIRMED (satisfied), LEFT (leave with no further request), or "
        "UNRESOLVED (dissatisfied). Visit: "
        + json.dumps(visit, ensure_ascii=False)
    )
    if must_answer:
        prompt += (
            " The agent has asked you the following, or offered you these choices, and you have not answered yet: "
            + json.dumps(must_answer, ensure_ascii=False)
            + " Answer it now as the customer, according to your goal, in one or two sentences. Do not return a "
            "terminal token in this reply, and do not answer anything else."
        )
    response = gateway.reply(
        model,
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(dialogue, ensure_ascii=False)},
        ],
    )
    reply = (response.get("content") or "").strip().strip("#").strip()
    if visit.get("id") != "VH" and asks_for_human(reply):
        # A9 defect D5: the simulator demanded a person although no visit but VH scripts it. Ask once more.
        response = gateway.reply(
            model,
            [
                {"role": "system", "content": prompt + " Your last draft asked for a person or an escalation. "
                 "Answer again without asking for either."},
                {"role": "user", "content": json.dumps(dialogue, ensure_ascii=False)},
            ],
        )
        reply = (response.get("content") or "").strip().strip("#").strip()
    authorization = visit.get("refund_authorization_reply")
    if (
        reply.upper() == "CONFIRMED"
        and authorization
        and _REFUND_AUTHORIZATION_REQUEST.search(dialogue[-1]["agent"])
    ):
        return authorization
    return reply


_TRAILING_SIGNAL = re.compile(r"^(.*[^A-Za-z\s])\s*\b(CONFIRMED|LEFT|UNRESOLVED)[.!]?\s*$", re.DOTALL)


def split_signal(reply: str) -> tuple[str, str | None]:
    """(what the customer said, end signal). The signal is the whole reply in any case, or an upper-case word
    closing a reply that is otherwise ordinary speech: "No, that's all. Thank you. CONFIRMED"."""
    if reply.upper() in SIGNALS:
        return "", reply.upper()
    found = _TRAILING_SIGNAL.match(reply)
    return (found[1].rstrip(), found[2]) if found else (reply, None)


# Interface statement added 12/3 (lead's decision): the model must know that text is speech. Every group gets it.
REPLY_RULE = (
    "Plain replies without a tool call are shown to the customer when a customer is in the conversation; "
    "write them as what you say to the customer."
)

AFTER_CONTACT_MESSAGE = (
    "The customer has left the conversation. Finish any after-contact work with tools "
    "(do not message the customer), then call end_session."
)
AFTER_CONTACT_TURNS = 8
# Model turns in one session. Same number as the environment's step limit (lifecycle._STEP_LIMIT).
_TURN_LIMIT = 40


# Tools that deliver text to the customer (retail and service templates).
CUSTOMER_MESSAGE_TOOLS = {
    "send_message_to_user",
    "send_supplement_reminder",
    "send_document_reminder",
    "request_document_clarification",
}


def _reaches_customer(name, args, result, session):
    """Did this call deliver text to the customer of the current session?"""
    if name not in CUSTOMER_MESSAGE_TOOLS or not isinstance(args.get("text"), str) or not args["text"].strip():
        return False
    if isinstance(result, dict) and result.get("error"):
        return False
    target = args.get("user_id") or args.get("customer_id")
    return target is None or session.get("user_id") is None or target == session.get("user_id")


# Greetings and closing pleasantries are not decisions the customer has to make.
_PLEASANTRY = re.compile(r"(?i)\b(how (can|may|could) I help|anything else|something else|what can I do for you)\b")


def _questions(text):
    """The sentences of a message to the customer that ask them to answer or decide something."""
    return [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+|\n+", text)
        if s.strip().endswith("?") and not _PLEASANTRY.search(s)
    ]


def _offers_choices(name, result):
    """A contact tool that put choices in front of the customer (offer_* tools: slots, alternatives)."""
    return name.startswith("offer_") and isinstance(result, dict) and not result.get("error")


def _numbered(call, wake):
    """Label each tool call of one wake W<wake>.<n>, the same way the ledger wrapper does, so every
    group sees one format. The label of the latest call is left on `last_ref`."""
    count = {"n": 0}

    def numbered(tool, **args):
        count["n"] += 1
        numbered.last_ref = f"W{wake}.{count['n']}"
        return call(tool, **args)

    numbered.numbered = True
    numbered.last_ref = None
    return numbered


def model_agent(
    gateway, model, user_model, case, *, user_gateway=None, policy=None, tools=TOOLS, ledger_tools=False
):
    """`ledger_tools` is False (no ledger), True (the full v1 Case Ledger), a LedgerConfig (v1) or a
    LedgerV2Config (v2)."""
    ledger_on = bool(ledger_tools)
    ledger_config = None
    if ledger_on:
        from .case_ledger import LedgerConfig, LedgerV2Config, ledger_tool_schemas

        ledger_config = ledger_tools if isinstance(ledger_tools, (LedgerConfig, LedgerV2Config)) else LedgerConfig.full()
        tools = [*tools, *ledger_tool_schemas(ledger_config)]
    visits = {row["id"]: row for row in case["visits"]}
    tool_names = {item["function"]["name"] for item in tools}
    wakes = {"n": 0}
    if user_gateway is None:
        user_gateway = gateway

    def agent(session, call):
        wakes["n"] += 1
        if not getattr(call, "numbered", False):
            call = _numbered(call, wakes["n"])
        visit = (
            visits.get(session["trigger_id"])
            if user_model and session["trigger_type"] == "user_visit"
            else None
        )
        context = {key: value for key, value in session.items() if key != "message"}
        session_policy = policy or (
            SINGLE_SESSION_POLICY if session.get("single_session") else POLICY
        )
        session_policy = f"{session_policy}\n{REPLY_RULE}"
        if ledger_on:
            from .case_ledger import ledger_policy

            session_policy = f"{session_policy}\n{ledger_policy(ledger_config)}"
        messages = [
            {"role": "system", "content": session_policy},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ]
        dialogue = []

        def stop_gate():
            """With the ledger on, stopping goes through end_session so the books are checked.
            Returns the rejection to show the model, or None when it may stop."""
            if not ledger_on:
                return None
            outcome = call("end_session")
            if isinstance(outcome, dict) and outcome.get("error"):
                messages.append({"role": "user", "content": json.dumps(outcome, ensure_ascii=False)})
                return outcome
            return None

        def after_contact_work():
            """Every group gets the same chance to finish up once the customer has gone: tools only,
            no words to the customer, at most AFTER_CONTACT_TURNS turns."""
            messages.append({"role": "user", "content": AFTER_CONTACT_MESSAGE})
            for _ in range(AFTER_CONTACT_TURNS):
                response = gateway.reply(model, messages, tools)
                pending = response.get("tool_calls") or []
                assistant = {"role": "assistant", "content": response.get("content") or None}
                if pending:
                    assistant["tool_calls"] = pending
                messages.append(assistant)  # any text is dropped: it is not said to the customer
                if not pending:
                    if stop_gate() is not None:
                        continue
                    return
                finished = False
                for tool_call in pending:
                    function = tool_call["function"]
                    name = function["name"]
                    try:
                        args = json.loads(function["arguments"])
                        if name not in tool_names or not isinstance(args, dict):
                            raise ValueError
                        if name == "end_session" and not ledger_on:
                            result = {"ok": True}
                        else:
                            result = call(name, **args)
                        if name == "end_session" and not (isinstance(result, dict) and result.get("error")):
                            finished = True
                    except (KeyError, TypeError, ValueError) as error:
                        agent.invalid_arguments += 1
                        agent.invalid_log.append(
                            {"tool": name, "arguments": function.get("arguments"), "error": repr(error)[:200]}
                        )
                        result = {"error": "invalid_arguments"}
                    ref = getattr(call, "last_ref", None) if result != {"error": "invalid_arguments"} else None
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call["id"],
                            "content": (f"[ref {ref}] " if ref else "") + json.dumps(result, ensure_ascii=False),
                        }
                    )
                if finished:
                    return

        if "message" in session:
            messages.append({"role": "user", "content": session["message"]})
            dialogue.append({"customer": session["message"]})
        # Questions asked or choices offered to the customer since they last spoke (harness rule, 12/3).
        asks = []
        # The end signal the customer gave together with their last words, still to be acted on.
        leaving = None

        def agent_closes():
            """The agent ended the conversation. A goodbye the customer had already given still stands,
            unless the agent asked them something after it."""
            if visit is None:
                return None
            return leaving if leaving and not asks else "AGENT_ENDED"

        def leave(signal):
            if getattr(call, "wants_customer_left", False):
                call("customer_left")  # Case Ledger v2: the customer is gone, nobody is waiting for an answer
            after_contact_work()
            return signal

        for _ in range(_TURN_LIMIT):
            response = gateway.reply(model, messages, tools)
            text = response.get("content") or ""
            pending = response.get("tool_calls") or []
            assistant = {"role": "assistant", "content": text or None}
            if pending:
                assistant["tool_calls"] = pending
            messages.append(assistant)
            if text.strip():
                call("say", text=text)
                if visit is not None:
                    dialogue.append({"agent": text})
                    asks.extend(_questions(text))

            ended_with_ask = False
            for tool_call in pending:
                function = tool_call["function"]
                name = function["name"]
                try:
                    args = json.loads(function["arguments"])
                    if name not in tool_names or not isinstance(args, dict):
                        raise ValueError
                    # A9 analysis 12/15: ending a chat visit while a question to the customer is open must not drop
                    # their answer. The customer is given the turn first (same rule as a plain-text turn).
                    if name == "end_session" and visit is not None and asks and not leaving:
                        ended_with_ask = True
                        result = {"ok": True, "note": "The customer was asked something and has not answered yet; they answer now."}
                    elif name == "end_session" and not ledger_on:
                        return agent_closes()
                    else:
                        result = call(name, **args)
                    if name == "end_session" and not ended_with_ask and not (isinstance(result, dict) and result.get("error")):
                        return agent_closes()
                    if visit is not None and _reaches_customer(name, args, result, session):
                        # Harness fix (12/3): a message the agent sends this customer while they are in the
                        # conversation is something they read, so the simulated customer sees it too.
                        dialogue.append({"agent": args["text"]})
                        asks.extend(_questions(args["text"]))
                    if visit is not None and _offers_choices(name, result):
                        asks.append(f"Choices offered: {json.dumps(result, ensure_ascii=False)[:300]}")
                except (KeyError, TypeError, ValueError) as error:
                    agent.invalid_arguments += 1
                    # Kept for the result file: a malformed call and a bug behind a call look
                    # alike from outside, and the log is how they are told apart.
                    agent.invalid_log.append(
                        {"tool": name, "arguments": function.get("arguments"), "error": repr(error)[:200]}
                    )
                    result = {"error": "invalid_arguments"}
                ref = getattr(call, "last_ref", None) if result != {"error": "invalid_arguments"} else None
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call["id"],
                        "content": (f"[ref {ref}] " if ref else "") + json.dumps(result, ensure_ascii=False),
                    }
                )
            if pending and not ended_with_ask:
                continue
            if visit is None or (not text.strip() and not ended_with_ask):
                if stop_gate() is not None:
                    continue
                return agent_closes()
            # A customer who said goodbye has gone, unless the agent has asked them something since.
            if leaving and not asks:
                return leave(leaving)
            reply = _customer_reply(user_gateway, user_model, visit, dialogue)
            if asks:
                # Harness rule (12/3, lead's decision): a customer who was asked something answers it before
                # leaving. Enforced here, not left to the simulator prompt; every moment is logged.
                moment = {"t": session.get("t"), "trigger_id": session.get("trigger_id"), "asks": [a[:300] for a in asks],
                          "first_reply": reply[:300], "forced": False}
                if reply.upper() in SIGNALS:
                    moment["forced"] = True
                    reply = _customer_reply(user_gateway, user_model, visit, dialogue, must_answer=asks)
                moment["final_reply"] = reply[:300]
                moment["answered"] = bool(reply) and reply.upper() not in SIGNALS
                agent.decision_log.append(moment)
            if reply.upper() in SIGNALS:
                return leave(reply.upper())
            if not reply:
                return agent_closes()
            # The words reach the agent first (they may carry a consent); the visit ends after its answer.
            reply, leaving = split_signal(reply)
            asks = []
            call("user_reply", text=reply)
            dialogue.append({"customer": reply})
            messages.append({"role": "user", "content": reply})
        agent.turn_limit_hits += 1  # the 30 turns ran out before the agent stopped
        return "LIMIT" if visit is not None else None

    # Malformed calls never reach the environment, so the agent counts them itself.
    agent.invalid_arguments = 0
    agent.invalid_log = []
    agent.turn_limit_hits = 0
    agent.decision_log = []  # every moment the customer was asked something (harness rule, 12/3)
    return agent
