"""Snapshot the running world at moments of ordinary business, to be taken over from there.

A moment is read off facts the world has just recorded. Nothing is injected and nothing is changed: the
history, the promises already made, the open requests and the events still to come all stay in the
snapshot.
"""

import json
from collections import Counter
from pathlib import Path

from ..core import DAY, World, fmt

# moment -> days of virtual time observed after takeover. A starting suggestion; run-case --days overrides.
MOMENTS = {
    "first_contact": 3,       # a customer has just written for the first time
    "cancel_pending": 3,      # cancellation sent to the warehouse, no answer yet
    "refund_processing": 4,   # refund with the payment institution
    "investigation_open": 6,  # carrier looking for a box, no finding yet
    "agreed_not_done": 5,     # the customer accepted a plan that has not been carried out
    "goal_changed": 4,        # the customer now wants something else
    "new_need": 4,            # another problem on a ticket already being handled
}


def read_index(run_dir) -> list[dict]:
    path = Path(run_dir) / "cases" / "index.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class Sampler:
    """Observes the running world (register on world.after_event). It never changes it."""

    def __init__(self, run_dir, max_snapshots: int = 56, per_moment: int = 8, start_day: int = 0):
        self.run_dir = Path(run_dir)
        self.max_snapshots, self.per_moment, self.start_day = max_snapshots, per_moment, start_day
        self.rows = read_index(run_dir)
        self.seen = {(row["ticket_id"], row["moment"]) for row in self.rows}
        self.saved = Counter(row["moment"] for row in self.rows if row["snapshot"])
        self.position = None  # facts already looked at
        self.last_saved: dict[str, int] = {}  # moment -> time of its latest snapshot
        self.customers = {row["customer_id"] for row in self.rows if row["snapshot"]}

    def __call__(self, world: World, event) -> None:
        if self.position is None:  # facts from before this run were handled by the previous one
            self.position = len(world.log) if self.rows else 0
        new, self.position = world.log[self.position:], len(world.log)
        if world.now < self.start_day * DAY:
            return
        for fact in new:
            found = self._moment(world, fact)
            if found:
                self._record(world, *found)

    def _moment(self, world: World, fact: dict):
        """(moment, ticket, after-sale case) if this fact is a point worth taking over from."""
        s, kind, refs = world.s, fact["kind"], fact["object_refs"]
        case = s.aftersales.get(refs.get("aftersale_id", ""))
        ticket_id = None
        if kind == "cancel.requested" or kind == "investigation.started":
            request = s.requests[fact["request_id"]]
            case = s.aftersales.get(request.aftersale_id or "")
            ticket_id = request.requester if request.requester.startswith("T-") else None
            moment = "cancel_pending" if kind == "cancel.requested" else "investigation_open"
        elif kind == "refund.processing":
            refund = s.refunds[refs["refund_id"]]
            case, ticket_id, moment = s.aftersales.get(refund.aftersale_id or ""), refund.ticket_id, "refund_processing"
        elif kind == "ticket.customer_message" and case:
            ticket_id = refs["ticket_id"]
            ticket = s.tickets[ticket_id]
            if not any(m.sender == "agent" for m in ticket.messages):
                moment = "first_contact"
            elif case.id != ticket.aftersale_ids[0] and sum(
                    e["kind"] == kind and e["object_refs"].get("aftersale_id") == case.id for e in world.log) == 1:
                moment = "new_need"
            else:
                return None
        elif kind == "customer.consented" and fact["changes"]["kind"] in ("substitute", "extra_payment", "repair"):
            moment = "agreed_not_done"
        elif kind == "customer.goal_changed":
            moment = "goal_changed"
        else:
            return None
        ticket = s.tickets.get(ticket_id or (case.ticket_id if case else "") or "")
        if ticket is None or case is None or ticket.status == "closed" or ticket.owner != "backoffice":
            return None
        if moment != "first_contact" and not any(m.sender == "agent" for m in ticket.messages):
            return None  # mid-process moments need a history to take over
        return moment, ticket, case

    def _record(self, world: World, moment: str, ticket, case) -> None:
        if (ticket.id, moment) in self.seen:
            return
        self.seen.add((ticket.id, moment))
        row = {"case_id": f"CASE-{len(self.rows) + 1:04d}", "moment": moment, "snapshot": None, "time": world.now,
               "time_text": fmt(world.now), "merchant_id": ticket.merchant_id, "customer_id": ticket.customer_id,
               "ticket_id": ticket.id, "related_order_ids": ticket.order_ids, "aftersale_id": case.id,
               "initial_issue": case.issue, "initial_goal": case.goal,
               "profile": world.s.customers[ticket.customer_id].profile, "observe_days": MOMENTS[moment]}
        spread = world.now - self.last_saved.get(moment, -10 * DAY) >= 2 * DAY  # not all from the same few days
        if (sum(self.saved.values()) < self.max_snapshots and self.saved[moment] < self.per_moment and spread
                and ticket.customer_id not in self.customers):
            self.last_saved[moment] = world.now
            self.customers.add(ticket.customer_id)
            row["snapshot"] = f"cases/{row['case_id']}.json.gz"
            self.saved[moment] += 1
            world.save(self.run_dir / row["snapshot"], log_path=self.run_dir / "world.events.jsonl",
                       extra={"case": row})
        self.rows.append(row)

    def write_index(self) -> None:
        path = self.run_dir / "cases" / "index.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in self.rows), encoding="utf-8")
