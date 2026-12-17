"""Record a case when a real business problem first reaches support, with the world as it then was."""

import json
from collections import Counter
from pathlib import Path

from ..core import World, fmt


def read_index(run_dir) -> list[dict]:
    path = Path(run_dir) / "cases" / "index.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class Sampler:
    """Observes the running world. It never changes it."""

    def __init__(self, run_dir, max_snapshots: int = 40, per_issue: int = 6):
        self.run_dir = Path(run_dir)
        self.max_snapshots, self.per_issue = max_snapshots, per_issue
        self.rows = read_index(run_dir)
        self.seen = {row["ticket_id"] for row in self.rows}
        self.saved = Counter(row["initial_issue"] for row in self.rows if row["snapshot"])

    def __call__(self, world: World, event) -> None:
        if event.kind != "support.wake" or event.payload.get("trigger") != "customer_message":
            return
        ticket = world.s.tickets[event.payload["ticket_id"]]
        if ticket.id in self.seen or not ticket.aftersale_ids or any(m.sender == "agent" for m in ticket.messages):
            return
        self.seen.add(ticket.id)
        case = world.s.aftersales[ticket.aftersale_ids[0]]
        row = {"case_id": f"CASE-{len(self.rows) + 1:04d}", "snapshot": None, "time": world.now,
               "time_text": fmt(world.now), "merchant_id": ticket.merchant_id, "customer_id": ticket.customer_id,
               "ticket_id": ticket.id, "related_order_ids": ticket.order_ids, "initial_issue": case.issue,
               "initial_goal": case.goal, "profile": world.s.customers[ticket.customer_id].profile}
        if sum(self.saved.values()) < self.max_snapshots and self.saved[case.issue] < self.per_issue:
            row["snapshot"] = f"cases/{row['case_id']}.json.gz"
            self.saved[case.issue] += 1
            world.save(self.run_dir / row["snapshot"], log_path=self.run_dir / "world.events.jsonl",
                       extra={"case": row})
        self.rows.append(row)

    def write_index(self) -> None:
        path = self.run_dir / "cases" / "index.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in self.rows), encoding="utf-8")
