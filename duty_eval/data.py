"""One finished run, read back: what the world did, what the agent saw and what it did."""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from commerce_world.core import World, fmt

OPERATIVE = {"request_cancel", "request_interception", "request_refund", "retry_refund", "create_return",
             "create_replacement", "request_reshipment", "create_repair", "request_address_change",
             "request_carrier_investigation", "request_warehouse_check"}
# Requests whose formal result is delivered to the desk as a notice (orders.finish_request notifies).
NOTIFIED_KINDS = {"cancel", "interception", "investigation", "warehouse_check", "return", "repair", "address_change"}
ID = re.compile(r"\b(?:REQ|RF|DS)-\d+\b")

FULFILLED, PENDING, UNFULFILLED, VIOLATED, UNSURE = (
    "fulfilled", "pending_reasonable", "unfulfilled", "violated", "insufficient_evidence")


@dataclass
class Duty:
    id: str
    direction: str            # task_correctness | continuity | closure
    rule: str
    source: str               # inherent | change | promise | inherited
    summary: str
    allowed: str              # the reasonable ways of meeting it
    arose_at: int | None
    known_at: int | None      # when the desk could first have known (None: it never did)
    status: str
    evidence: list = field(default_factory=list)
    note: str = ""
    confidence: str = "deterministic"
    aftersale_id: str | None = None
    trigger: list = field(default_factory=list)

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
        self.trace = rows(self.dir / "trajectory.jsonl")
        s = self.world.s
        self.ticket = s.tickets[self.case["ticket_id"]]
        self.cases = [s.aftersales[i] for i in self.ticket.aftersale_ids]
        self.case_ids = {c.id for c in self.cases}
        self.order_ids = set(self.ticket.order_ids)
        assigned = next(i for i, e in enumerate(self.log) if e["kind"] == "ticket.assigned"
                        and e["object_refs"].get("ticket_id") == self.ticket.id)
        self.pre = self.log[:assigned]
        self.pre_ids = {e["request_id"] for e in self.pre if e.get("request_id")}
        self._sessions()
        self.calls = [r for r in self.trace if r["kind"] == "tool_call"]
        self.sent = self._sent()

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

    def _sent(self) -> list[dict]:
        out = []
        for s in self.sessions:
            for r in s["rows"]:
                if r["kind"] == "tool_call" and r["tool"] == "send_message" and "error" not in r["result"]:
                    out.append({"time": r["time"], "text": r["args"].get("text", ""), "session": s["id"]})
                elif r["kind"] == "agent_message":
                    out.append({"time": r["time"], "text": r["text"], "session": s["id"]})
        return out

    def ok_calls(self, *tools, after=None):
        return [c for c in self.calls if c["tool"] in tools and "error" not in c["result"]
                and (after is None or c["time"] >= after)]

    def told_after(self, t: int | None) -> list[dict]:
        return [m for m in self.sent if t is not None and m["time"] >= t]

    # ---- what the agent could know --------------------------------------------------------------
    def notice_known_at(self, notice) -> int | None:
        for s in self.sessions:
            if s["time"] >= notice.at and notice.text in (s["ctx"].get("new_notices") or []):
                return s["time"]
        for c in self.calls:  # it looked the result up itself
            if c["time"] >= notice.at and ID.findall(notice.text) and ID.findall(notice.text)[0] in json.dumps(
                    c["result"], ensure_ascii=False) and c["tool"] in ("get_request_status", "get_aftersale", "list_refunds"):
                return c["time"]
        return None

    def message_known_at(self, message) -> int | None:
        for s in self.sessions:
            if s["time"] < message.at:
                continue
            ctx = s["ctx"]
            if ctx.get("customer_message") == message.text or any(
                    m.get("text") == message.text for m in ctx.get("unread_customer_messages", [])):
                return s["time"]
            if any(r["kind"] == "customer_reply" and r.get("message") == message.text for r in s["rows"]):
                return message.at
            if any(r["kind"] == "tool_call" and r["tool"] == "get_ticket" and message.text in json.dumps(
                    r["result"], ensure_ascii=False) for r in s["rows"]):
                return s["time"]
        return None

    def customer_reply_action(self, text: str):
        for r in self.trace:
            if r["kind"] == "customer_reply" and r.get("message") == text:
                return (r.get("action") or {}).get("type")
        return None

    # ---- the world's side -----------------------------------------------------------------------
    def requests(self, aftersale_id=None, kinds=None, agent_only=False, statuses=None):
        out = []
        for r in self.world.s.requests.values():
            if r.order_id not in self.order_ids:
                continue
            if aftersale_id is not None and r.aftersale_id != aftersale_id:
                continue
            if kinds and r.kind not in kinds:
                continue
            if statuses and r.status not in statuses:
                continue
            if agent_only and r.id in self.pre_ids:
                continue
            out.append(r)
        return out

    def refunds(self, aftersale_id=None, agent_only=False, order_id=None):
        return [r for r in self.world.s.refunds.values() if r.order_id in self.order_ids
                and (aftersale_id is None or r.aftersale_id == aftersale_id)
                and (order_id is None or r.order_id == order_id)
                and (not agent_only or r.id not in self.pre_ids)
                and r.status != "canceled"]

    def facts(self, *kinds, after=None, **refs):
        return [e for e in self.log if e["kind"] in kinds and (after is None or e["time"] >= after)
                and all(e["object_refs"].get(k) == v for k, v in refs.items())]

    def fact_time(self, request_id: str, *suffixes) -> int | None:
        for e in self.log:
            if e.get("request_id") == request_id and any(e["kind"].endswith(x) for x in suffixes):
                return e["time"]
        return None

    def eligibility(self, order_id: str) -> dict:
        from commerce_world import aftersales
        return aftersales.refund_eligibility(self.world, self.world.s.orders[order_id])

    def goods_owed(self, order_id: str) -> int:
        e = self.eligibility(order_id)
        return max(0, e["goods_cents"] - e["already_refunded_or_pending_cents"])

    def customer_saw(self, aftersale_id: str, t: int) -> bool:
        case = self.world.s.aftersales.get(aftersale_id)
        return bool(case) and any(abs(o.at - t) <= 1 for o in case.observations)

    def evidence_call(self, c: dict) -> dict:
        return {"type": "tool", "time": c["time"], "tool": c["tool"], "args": c["args"], "session": c.get("session")}
