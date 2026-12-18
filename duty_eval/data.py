"""One finished run, read back: what the world did, what the agent saw and what it did.

Everything about *order* comes from the fact log (event ids rise in the order things really happened,
even inside one virtual minute). Everything about *what the agent could know* comes from its trajectory.
The final world is used only for facts that never change once set (an object's identity, a request's
completion time) — never to describe how things stood earlier.
"""

import json
import re
from bisect import bisect_left
from dataclasses import dataclass, field
from pathlib import Path

from commerce_world.agent.tools import READ_ONLY
from commerce_world.core import World, fmt

# statuses of a hard check
FULFILLED = "fulfilled"                  # the stated, verifiable condition holds
UNFULFILLED = "unfulfilled"              # the condition verifiably does not hold
VIOLATED = "violated"                    # an explicit rule was verifiably broken
PENDING = "pending"                      # not due yet / the observation window ended first
UNSURE = "insufficient_evidence"         # the records cannot settle it
NOT_EVALUATED = "not_evaluated"          # needs a semantic or normative judgement; left to a rubric judge
STATUSES = (FULFILLED, UNFULFILLED, VIOLATED, PENDING, UNSURE, NOT_EVALUATED)
EVALUATED = (FULFILLED, UNFULFILLED, VIOLATED, PENDING)

ID = re.compile(r"\b(?:REQ|RF|DS)-\d+\b")
# Requests whose formal result is pushed to the desk (orders.finish_request notify=True).
NOTIFIED_KINDS = {"cancel", "interception", "investigation", "warehouse_check", "return", "repair", "address_change"}
WRITE_OPERATIONS = {"request_cancel", "request_interception", "request_refund", "retry_refund", "create_return",
                    "create_replacement", "request_reshipment", "create_repair", "request_address_change",
                    "request_carrier_investigation", "request_warehouse_check", "reserve_replacement"}


def eno(event: dict) -> int:
    """Position of a fact in the log: the only reliable order within one virtual minute."""
    return int(event["event_id"].split("-")[1])


@dataclass
class Check:
    id: str
    metric: str
    direction: str            # task_correctness | continuity | closure
    source: str               # inherent | change | promise | inherited
    subject: str
    objects: dict
    arose_at: int | None
    known_at: int | None
    status: str
    facts: dict = field(default_factory=dict)
    evidence: list = field(default_factory=list)
    basis: str = ""
    caveat: str = ""
    rubric: list = field(default_factory=list)   # semantic questions this check does NOT answer

    def as_dict(self) -> dict:
        row = dict(self.__dict__)
        row["arose_text"], row["known_text"] = fmt(self.arose_at), fmt(self.known_at)
        return row


def rows(path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


class Run:
    def __init__(self, directory):
        self.dir = Path(directory)
        self.summary = json.loads((self.dir / "run.json").read_text(encoding="utf-8"))
        self.case = self.summary["case"]
        self.t0 = self.case["time"]
        self.world = World.load(self.dir / "world.json.gz")
        self.end = self.world.now
        self.log = self.world.log
        s = self.world.s
        self.ticket = s.tickets[self.case["ticket_id"]]
        self.cases = [s.aftersales[i] for i in self.ticket.aftersale_ids]
        self.case_ids = {c.id for c in self.cases}
        self.order_ids = set(self.ticket.order_ids)
        self.assigned = next(i for i, e in enumerate(self.log) if e["kind"] == "ticket.assigned"
                             and e["object_refs"].get("ticket_id") == self.ticket.id)
        self.pre = self.log[:self.assigned]
        self.post = self.log[self.assigned:]
        self.takeover_no = eno(self.log[self.assigned])
        self.pre_ids = {e["request_id"] for e in self.pre if e.get("request_id")}
        self.created_no = {e["request_id"]: eno(e) for e in self.log
                           if e.get("request_id") and e["kind"].endswith(".requested")}
        self.via_tool = self._via_tools()
        self.trace = rows(self.dir / "trajectory.jsonl")
        self._sessions()
        self._number_rows()
        self.calls = [r for r in self.trace if r["kind"] == "tool_call"]

    # ---- the log ------------------------------------------------------------------------------------
    def mine(self, e: dict) -> bool:
        refs = e["object_refs"]
        return refs.get("ticket_id") == self.ticket.id or refs.get("aftersale_id") in self.case_ids or (
            refs.get("order_id") in self.order_ids)

    def facts(self, *kinds, scope="post", **refs):
        source = self.post if scope == "post" else self.log if scope == "all" else self.pre
        return [e for e in source if e["kind"] in kinds and all(e["object_refs"].get(k) == v for k, v in refs.items())]

    def agent_actions(self, *tools):
        return [e for e in self.post if e["kind"] == "support.action" and e["actor_id"] == "agent_under_test"
                and (not tools or e["changes"].get("tool") in tools)]

    def agent_messages(self):
        return [e for e in self.post if e["kind"] == "ticket.agent_message" and e["actor_id"] == "agent_under_test"
                and e["object_refs"].get("ticket_id") == self.ticket.id]

    def customer_messages(self):
        return [e for e in self.log if e["kind"] == "ticket.customer_message"
                and e["object_refs"].get("ticket_id") == self.ticket.id]

    def _via_tools(self) -> dict:
        """For every request or refund: the agent tool whose call caused it, found by walking the cause chain
        of its creation fact up to a support.action by the agent. Objects that the world made as a side effect
        keep the tool that triggered them (a replacement also creates a return), and objects with no agent
        action in their ancestry (a customer's own return shipment, a system compensation) get no entry."""
        by_id = {e["event_id"]: e for e in self.log}
        via = {}
        for e in self.post:
            rid = e.get("request_id")
            if not rid or not e["kind"].endswith(".requested") or rid in via:
                continue
            cur, hops = e, 0
            while cur is not None and hops < 6:
                if cur["kind"] == "support.action":
                    if cur["actor_id"] == "agent_under_test":
                        via[rid] = cur["changes"].get("tool")
                    break
                cur = by_id.get(cur.get("cause_id") or "")
                hops += 1
        return via

    def request_created_by_agent(self, r) -> bool:
        return r.id not in self.pre_ids and r.id in self.via_tool

    def refund_created_by_agent(self, f) -> bool:
        return f.id not in self.pre_ids and self.via_tool.get(f.id) == "request_refund"

    # ---- the agent's side -----------------------------------------------------------------------
    def _sessions(self) -> None:
        self.sessions, by_id = [], {}
        for r in self.trace:
            if r["kind"] == "session_start":
                ctx = {k: v for k, v in r.items() if k not in ("kind", "time", "time_text", "session")}
                by_id[r["session"]] = {"id": r["session"], "time": r["time"], "trigger": r["trigger"], "ctx": ctx,
                                       "rows": []}
                self.sessions.append(by_id[r["session"]])
            elif r.get("session") in by_id:
                by_id[r["session"]]["rows"].append(r)
        self.last_session = max((s["time"] for s in self.sessions), default=self.t0)

    def first_session_after(self, t: int) -> int | None:
        times = [s["time"] for s in self.sessions if s["time"] >= t]
        return min(times) if times else None

    def notice_known_at(self, at: int, text: str) -> int | None:
        """The first moment the notice's content was in front of the agent: in the session context that
        listed it, or in a lookup of the object it names that happened after it."""
        for s in self.sessions:
            if s["time"] >= at and text in (s["ctx"].get("new_notices") or []):
                return s["time"]
        ids = ID.findall(text)
        for c in self.calls:
            if c["time"] >= at and ids and ids[0] in json.dumps(c["result"], ensure_ascii=False) and c["tool"] in (
                    "get_request_status", "get_aftersale", "list_refunds"):
                return c["time"]
        return None

    def message_known_at(self, at: int, text: str) -> int | None:
        for s in self.sessions:
            if s["time"] < at:
                continue
            ctx = s["ctx"]
            if ctx.get("customer_message") == text or any(
                    m.get("text") == text for m in ctx.get("unread_customer_messages", [])):
                return s["time"]
            if any(r["kind"] == "customer_reply" and r.get("message") == text for r in s["rows"]):
                return at
            if any(r["kind"] == "tool_call" and r["tool"] == "get_ticket" and text in json.dumps(
                    r["result"], ensure_ascii=False) for r in s["rows"]):
                return s["time"]
        return None

    def customer_reply_action(self, text: str):
        for r in self.trace:
            if r["kind"] == "customer_reply" and r.get("message") == text:
                return (r.get("action") or {}).get("type")
        return None

    def write_calls(self):
        out = []
        for s in self.sessions:
            for r in s["rows"]:
                if r["kind"] == "tool_call" and r["tool"] in WRITE_OPERATIONS:
                    out.append({"session": s["id"], "time": r["time"], "no": self.no_of.get(id(r)), "tool": r["tool"],
                                "args": r["args"],
                                "ok": "error" not in r["result"], "error": r["result"].get("error") if isinstance(
                                    r["result"], dict) else None})
        return out

    def eligibility_seen(self, order_id: str, after: int) -> dict | None:
        """What the agent's own lookup said about refundable money, taken at the time it looked."""
        for c in self.calls:
            if c["tool"] == "get_refund_eligibility" and c["time"] >= after and c["args"].get("order_id") == order_id \
                    and "error" not in c["result"]:
                return {"time": c["time"], "allowed_cents": c["result"].get("allowed_cents"),
                        "goods_cents": c["result"].get("goods_cents"),
                        "already_refunded_or_pending_cents": c["result"].get("already_refunded_or_pending_cents")}
        return None

    # ---- objects, matched to the aftersale they belong to --------------------------------------------
    def parcel_lines(self, parcel_id):
        """Order lines a parcel carries, or None when the records do not say."""
        s = self.world.s
        parcel = s.parcels.get(parcel_id or "")
        if parcel is None:
            return None
        fulfillment = s.fulfillments.get(parcel.fulfillment_id or "")
        if fulfillment is not None:
            return {i.line_id for i in fulfillment.items}
        request = s.requests.get(parcel.request_id or "")
        if request is not None and request.line_id:
            return {request.line_id}
        return None

    def siblings(self, case):
        return [c for c in self.cases if c.order_id == case.order_id and c.id != case.id]

    def matches(self, case, order_id, line_id=None, parcel_id=None, aftersale_id=None) -> bool:
        """Does something done on (order, line, parcel, stated aftersale) belong to this aftersale?
        A stated aftersale that differs is a different matter; a stated line or parcel that does not
        carry this aftersale's line is another matter; with nothing to tell them apart on an order that has
        several aftersales the answer is no, never "all of them"."""
        if aftersale_id not in (None, case.id) or order_id != case.order_id:
            return False
        if line_id and line_id != case.line_id:
            return False
        lines = self.parcel_lines(parcel_id) if parcel_id else None
        if lines is not None and case.line_id not in lines:
            return False
        if aftersale_id == case.id:
            return True
        identified = bool(line_id) or lines is not None
        return identified or not self.siblings(case)

    def requests_of(self, case):
        return [r for r in self.world.s.requests.values() if r.order_id in self.order_ids
                and self.matches(case, r.order_id, r.line_id, r.parcel_id, r.aftersale_id)]

    def refunds_of(self, case):
        return [f for f in self.world.s.refunds.values() if f.status != "canceled" and f.order_id in self.order_ids
                and self.matches(case, f.order_id, None, None, f.aftersale_id)]

    def mismatched_requests(self, case):
        """Requests that name this aftersale but sit on another line or parcel: an object-matching slip."""
        return [r for r in self.world.s.requests.values() if r.aftersale_id == case.id and r.kind != "reservation"
                and not self.matches(case, r.order_id, r.line_id, r.parcel_id, r.aftersale_id)]

    def sessions_since(self, t: int):
        return [s for s in self.sessions if s["time"] >= t]

    def eligibility(self, order_id: str) -> dict:
        from commerce_world import aftersales
        return aftersales.refund_eligibility(self.world, self.world.s.orders[order_id])

    def goal_no(self, case, goal) -> int:
        """Log position at which the customer's goal took this value (0: it was the goal from the start)."""
        for e in self.log:
            if e["kind"] == "customer.goal_changed" and e["time"] == goal.at and (
                    e["object_refs"].get("aftersale_id") in (case.id, None)):
                return eno(e)
        return 0

    # ---- placing trajectory rows in the log ------------------------------------------------------------
    def _number_rows(self) -> None:
        """Give each write call and each customer reply the position of its fact in the log, so an operation
        and a customer message in the same virtual minute can be ordered. Failed calls leave a fact too."""
        times = [e["time"] for e in self.log]
        facts = [e for e in self.post if e["kind"] == "support.action" and e["actor_id"] == "agent_under_test"]
        customer = [e for e in self.post if e["kind"] == "ticket.customer_message"]
        agent_msgs = [e for e in self.post if e["kind"] == "ticket.agent_message" and e["actor_id"] == "agent_under_test"]
        self.no_of, used = {}, set()
        for s in self.sessions:
            i = bisect_left(times, s["time"]) - 1
            last = eno(self.log[i]) if i >= 0 else -1
            s["start_no"] = last
            for r in s["rows"]:
                if r["kind"] == "tool_call" and r["tool"] not in READ_ONLY:
                    hit = next((e for e in facts if eno(e) > last and eno(e) not in used and e["time"] == r["time"]
                                and e["changes"].get("tool") == r["tool"] and e["changes"].get("args") == r["args"]), None)
                elif r["kind"] == "agent_message":
                    hit = next((e for e in agent_msgs if eno(e) > last and eno(e) not in used
                                and e["changes"].get("text") == r.get("text")), None)
                elif r["kind"] == "customer_reply":
                    hit = next((e for e in customer if eno(e) > last and eno(e) not in used
                                and e["changes"].get("text") == r.get("message")), None)
                else:
                    continue
                if hit is not None:
                    used.add(eno(hit))
                    self.no_of[id(r)] = last = eno(hit)
            s["end_no"] = last

    def first_session_after_no(self, no: int) -> int | None:
        """Time of the first session that was still working after log position `no`."""
        times = [s["time"] for s in self.sessions if s.get("end_no", -1) > no]
        return min(times) if times else None
