"""Load a case snapshot, hand the ticket to the model under test, record what happens for a stretch of
virtual time. The end of that stretch closes nothing and judges nothing."""

import gzip
import hashlib
import json
from pathlib import Path

from .. import support
from ..agent import providers
from ..agent.customer_sim import CustomerSimError
from ..agent.sessions import AgentSession
from ..core import DAY, World, fmt

RULE_MODEL = "rule"  # the ordinary rule employee and rule customer: runs offline


class _BudgetExhausted(RuntimeError):
    pass


def _case_of(path: Path) -> dict:
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)["extra"]["case"]


def run_case(case_path, model: str, output, user_model: str | None = None, horizon_days: float | None = None,
             memory: str = "crm", max_model_calls: int = 300, gateway=None, user_gateway=None) -> dict:
    case_path, output = Path(case_path), Path(output)
    case = _case_of(case_path)
    world = World.load(case_path)
    if horizon_days is None:
        horizon_days = case.get("observe_days", 7)
    output.mkdir(parents=True, exist_ok=True)
    ticket = world.s.tickets[case["ticket_id"]]
    trajectory = []

    def trace(kind, **fields):
        trajectory.append({**fields, "time": world.now, "time_text": fmt(world.now), "kind": kind})

    ticket.owner = "agent_under_test"
    world.fact("ticket.assigned", "system", "benchmark", {"ticket_id": ticket.id, "merchant_id": ticket.merchant_id},
               {"owner": "agent_under_test"})
    facts_before = len(world.log)

    if model == RULE_MODEL:
        world.scripted_customer = True
        world.tool_observer = lambda actor, ticket_id, tool, args, result: ticket_id == ticket.id and trace(
            "tool_call", tool=tool, args=args, result=result)

        def hook(w, t, trigger, note=""):
            if t.id == ticket.id and t.status != "closed":
                trace("session_start", trigger=trigger)
                support.work_ticket(w, t, "agent_under_test")

        world.agent_hook = hook
    else:
        gateway = gateway or providers.from_env()
        user_gateway = user_gateway or providers.from_env("CASE_LIFECYCLE_USER")
        user_model = user_model or model
        session = AgentSession(gateway, model, user_gateway, user_model, ticket.id, trace, memory)
        session.take_over(ticket)
        world.customer_hook = session.customer_reads

        def hook(w, t, trigger, note=""):
            if gateway.calls >= max_model_calls:
                raise _BudgetExhausted
            session(w, t, trigger, note)

        world.agent_hook = hook

    # The new owner starts now, unless the customer's own message is already on its way to waking them.
    unanswered = bool(ticket.messages) and ticket.messages[-1].sender == "customer"
    if not (unanswered and any(e.kind == "support.wake" and e.payload["ticket_id"] == ticket.id
                               and e.payload["trigger"] == "customer_message" for e in world.s.queue)):
        world.schedule("support.wake", ticket_id=ticket.id, trigger="takeover")

    start = world.now
    end = world.now + int(horizon_days * DAY)
    status, error = "completed", ""
    try:
        world.advance_to(end)
    except providers.InfrastructureError as problem:
        status, error = "infrastructure_error", str(problem)
    except CustomerSimError as problem:
        status, error = "customer_sim_error", str(problem)
    except _BudgetExhausted:
        status = "budget_exhausted"

    world.save(output / "world.json.gz", log_path=output / "events.jsonl", extra={"case": case})
    _write(output / "events.jsonl", world.log)
    _write(output / "trajectory.jsonl", trajectory)
    cases = [world.s.aftersales[i] for i in ticket.aftersale_ids]
    order_ids = set(ticket.order_ids)
    summary = {
        "case": case, "snapshot": str(case_path),
        "snapshot_sha256": hashlib.sha256(case_path.read_bytes()).hexdigest(),
        "model": model, "customer_model": None if model == RULE_MODEL else user_model, "memory": memory,
        "horizon_days": horizon_days, "status": status, "error": error,
        "started_at": fmt(start), "ended_at": fmt(world.now),
        "usage": {name: {"calls": g.calls, "retries": g.retries, "infra": dict(g.infra), **g.usage}
                  for name, g in (("agent", gateway), ("customer", user_gateway)) if g is not None},
        # Plain records for later scoring; an unfinished item is not by itself a failure.
        "final": {
            "ticket": {"status": ticket.status, "owner": ticket.owner,
                       "messages": [m.model_dump() for m in ticket.messages]},
            "aftersales": [c.model_dump() for c in cases],
            "refunds": [r.model_dump() for r in world.s.refunds.values() if r.order_id in order_ids],
            "requests": [r.model_dump() for r in world.s.requests.values() if r.order_id in order_ids],
            "pending_followups": [f.model_dump() for f in support.pending_followups(world, ticket)],
        },
        # What is still going on when observation stops. Stopping is not solving.
        "still_open": {
            "aftersales": [c.id for c in cases if c.status == "open"],
            "requests": [r.id for r in world.s.requests.values()
                         if r.order_id in order_ids and r.status in ("submitted", "in_progress")],
            "refunds": [r.id for r in world.s.refunds.values()
                        if r.order_id in order_ids and r.status in ("processing", "pending_funds", "failed")],
        },
        # Facts after takeover that touch this case's orders or ticket.
        "related_fact_ids": [row["event_id"] for row in world.log[facts_before:]
                             if row["object_refs"].get("order_id") in order_ids
                             or row["object_refs"].get("ticket_id") == ticket.id],
    }
    (output / "run.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary


def _write(path: Path, rows) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
