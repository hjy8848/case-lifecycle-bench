"""The whole market running by itself, snapshots, case sampling, takeover and the Explorer API."""

import json

import pytest

from commerce_world import DAY, World, create_world, load_config, orders, payments
from commerce_world.__main__ import DEFAULT_CONFIG
from commerce_world.benchmark.runner import run_case
from commerce_world.benchmark.sampling import Sampler


def config(customers=250):
    return load_config(DEFAULT_CONFIG, customer_count=customers)


def check_invariants(world: World):
    s = world.s
    holders = {}
    for ff in s.fulfillments.values():
        if ff.status in ("reserved", "queued", "packed"):
            for item in ff.items:
                for unit_id in item.unit_ids:
                    assert unit_id not in holders, "one unit reserved twice"
                    holders[unit_id] = ff.id
                    assert s.units[unit_id].reserved_for == ff.id
    for merchant in s.merchants.values():
        held = sum(r.amount for r in s.refunds.values() if r.merchant_id == merchant.id and r.status == "processing")
        held += sum(d.held for d in s.disputes.values() if d.merchant_id == merchant.id and d.status == "open")
        assert merchant.held == held and min(merchant.cash, merchant.pending_settlement, merchant.held) >= 0
    for payment in s.payments.values():
        returned = payment.amount - payments.refundable(world, payment) if payment.status == "succeeded" else 0
        assert 0 <= returned <= payment.amount
    for order in s.orders.values():
        assert all(0 <= line.canceled_quantity <= line.quantity for line in order.lines)
    for po in s.purchase_orders.values():
        assert po.received == sum(r.quantity for r in po.receipts) and po.received + po.canceled <= po.quantity


@pytest.fixture(scope="module")
def month():
    world = create_world(config(), seed=42)
    world.advance(30 * DAY)
    return world


def test_the_market_runs_and_produces_its_own_problems(month):
    check_invariants(month)
    s = month.s
    assert sum(orders.summary(month, o) == "delivered" for o in s.orders.values()) > 100
    assert len({a.issue for a in s.aftersales.values()}) >= 5
    assert sum(a.status == "resolved" for a in s.aftersales.values()) > len(s.aftersales) / 2
    assert s.purchase_orders and s.refunds and s.tickets
    ids = {f["event_id"] for f in month.log}
    assert all(f["cause_id"] is None or f["cause_id"] in ids for f in month.log)


def test_same_seed_same_history_and_save_load_continues_identically(tmp_path):
    a = create_world(config(120), seed=3)
    b = create_world(config(120), seed=3)
    a.advance(16 * DAY)
    b.advance(9 * DAY)
    b.save(tmp_path / "w.json.gz")
    resumed = World.load(tmp_path / "w.json.gz")
    resumed.advance(7 * DAY)
    assert resumed.log == a.log
    assert resumed.s.model_dump() == a.s.model_dump()


def test_fork_is_independent(month):
    fork = month.fork()
    before = month.s.model_dump()
    fork.advance(3 * DAY)
    assert month.s.model_dump() == before and fork.s.now > month.s.now


@pytest.fixture(scope="module")
def sampled(tmp_path_factory):
    run = tmp_path_factory.mktemp("run")
    world = create_world(config(150), seed=5)
    sampler = Sampler(run, max_snapshots=20, per_moment=4)
    world.after_event.append(sampler)
    world.advance(12 * DAY)
    world.save(run / "world.json")
    sampler.write_index()
    return run, sampler


def test_cases_are_captured_before_anyone_answered(sampled):
    run, sampler = sampled
    row = next(r for r in sampler.rows if r["snapshot"] and r["moment"] == "first_contact")
    world = World.load(run / row["snapshot"])
    ticket = world.s.tickets[row["ticket_id"]]
    assert not [m for m in ticket.messages if m.sender == "agent"]
    assert any(e.kind == "support.wake" and e.payload["ticket_id"] == ticket.id for e in world.s.queue)


def test_offline_takeover(sampled, tmp_path):
    run, sampler = sampled
    row = next(r for r in sampler.rows if r["snapshot"])
    summary = run_case(run / row["snapshot"], "rule", tmp_path / "out", horizon_days=10)
    assert summary["status"] == "completed"
    assert summary["final"]["ticket"]["messages"]
    assert (tmp_path / "out" / "trajectory.jsonl").read_text(encoding="utf-8")


class ScriptedGateway:
    """Stands in for a model: reads the ticket, writes to the customer, schedules a check, stops."""

    def __init__(self):
        self.calls, self.retries, self.infra, self.usage = 0, 0, {}, {}

    def reply(self, model, messages, tools=None):
        self.calls += 1
        if tools is None:  # the customer
            assert "评分" not in messages[0]["content"]
            return {"content": json.dumps({"message": "好的。", "action": {"type": "end_conversation"}})}
        context = json.loads(next(m["content"] for m in messages if m["role"] == "user"))
        done = sum(m["role"] == "tool" for m in messages)
        steps = [("get_ticket", {"ticket_id": context["ticket_id"]}),
                 ("get_order", {"order_id": context["order_ids"][0]}),
                 ("send_message", {"ticket_id": context["ticket_id"], "text": "已收到，我们核实后回复您。"}),
                 ("schedule_followup", {"ticket_id": context["ticket_id"], "hours": 24}),
                 ("end_session", {})]
        name, args = steps[min(done, 4)]
        return {"content": "", "tool_calls": [{"id": f"c{self.calls}", "type": "function",
                                               "function": {"name": name, "arguments": json.dumps(args)}}]}


def test_model_takeover_records_a_full_trajectory(sampled, tmp_path):
    run, sampler = sampled
    row = next(r for r in sampler.rows if r["snapshot"])
    gateway = ScriptedGateway()
    summary = run_case(run / row["snapshot"], "scripted", tmp_path / "out", horizon_days=3,
                       gateway=gateway, user_gateway=gateway, max_model_calls=60)
    kinds = [json.loads(line)["kind"] for line in
             (tmp_path / "out" / "trajectory.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {"session_start", "tool_call", "customer_reply", "session_end"} <= set(kinds)
    assert summary["final"]["ticket"]["owner"] == "agent_under_test"
    assert World.load(tmp_path / "out" / "world.json.gz").s.tickets[row["ticket_id"]].messages


def test_explorer_api(sampled):
    from fastapi.testclient import TestClient

    from commerce_world.explorer.api import create_app

    run, _ = sampled
    client = TestClient(create_app(str(run)))
    summary = client.get("/world/summary").json()
    order_id = client.get("/orders").json()["rows"][0]["id"]
    assert client.get(f"/orders/{order_id}").json()["events"]
    for url in ("/merchants/M-1", "/customers/C-0001", "/logistics", "/tickets", "/events?kind=order.", "/cases"):
        assert client.get(url).status_code == 200, url
    assert client.get("/orders/O-99999").status_code == 404
    assert client.post("/world/advance", json={"days": 1}).json()["time"] > summary["time"]


def test_cases_are_taken_from_different_points_of_ordinary_business(sampled, tmp_path):
    run, sampler = sampled
    saved = [r for r in sampler.rows if r["snapshot"]]
    assert len({r["moment"] for r in saved}) >= 3
    row = next(r for r in saved if r["moment"] != "first_contact")
    world = World.load(run / row["snapshot"])
    ticket = world.s.tickets[row["ticket_id"]]
    assert [m for m in ticket.messages if m.sender == "agent"]  # earlier handling stays in the snapshot
    summary = run_case(run / row["snapshot"], "rule", tmp_path / "out")
    assert summary["horizon_days"] == row["observe_days"] and "still_open" in summary
