"""The observer sees real locations next to public records; support tools and the customer model
keep their own narrower views."""

import json
import threading
from collections import Counter
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import inventory, orders, payments
from ..benchmark.sampling import Sampler
from ..config import load_config
from ..core import DAY, World, fmt
from ..generation import create_world

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "world_explorer" / "dist"
TIME_KEYS = {"at", "created_at", "completed_at", "requested_at", "opened_at", "resolved_at", "delivered_at",
             "returned_at", "packed_at", "canceled_at", "expected_at", "due_at", "updated_at", "eta", "lost_at",
             "deadline", "needed_by", "address_changed_at", "time", "until", "wake_at"}


def readable(value, key=""):
    """Virtual minutes become dates on the way out."""
    if isinstance(value, dict):
        return {k: readable(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [readable(v, key) for v in value]
    if key in TIME_KEYS and isinstance(value, int) and not isinstance(value, bool):
        return fmt(value)
    return value


def dump(model) -> dict:
    return readable(model.model_dump(mode="json"))


class NewWorld(BaseModel):
    seed: int = 42


class Advance(BaseModel):
    days: float = 0
    hours: float = 0
    events: int = 0


class PathBody(BaseModel):
    path: str


class Holder:
    def __init__(self, run_dir: str | None):
        self.lock = threading.RLock()
        self.run_dir = Path(run_dir) if run_dir else ROOT / "runs" / "explorer"
        snapshot = self.run_dir / "world.json"
        self.attach(World.load(snapshot) if run_dir and snapshot.exists() else
                    create_world(load_config(ROOT / "configs" / "commerce_world.toml")))

    def attach(self, world: World) -> None:
        self.world = world
        self.sampler = Sampler(self.run_dir)
        world.before_event.append(self.sampler)


def page(rows: list, offset: int, limit: int) -> dict:
    return {"total": len(rows), "rows": rows[offset:offset + limit]}


def create_app(run_dir: str | None = None) -> FastAPI:
    app = FastAPI(title="World Explorer")
    holder = Holder(run_dir)

    def get(table: dict, key: str):
        if key not in table:
            raise HTTPException(404, f"没有 {key}")
        return table[key]

    def facts_about(world, limit=200, **refs):
        rows = [f for f in world.log if any(f["object_refs"].get(k) == v for k, v in refs.items())]
        return readable(rows[-limit:])

    def order_row(world, o):
        return {"id": o.id, "created_at": fmt(o.created_at), "merchant_id": o.merchant_id,
                "customer_id": o.customer_id, "total": o.total, "summary": orders.summary(world, o),
                "aftersales": len(o.aftersale_ids)}

    @app.get("/world/summary")
    def summary():
        with holder.lock:
            w, s = holder.world, holder.world.s
            units = Counter()
            for u in s.units.values():
                if u.location.startswith("WH-"):
                    units["已预留" if u.reserved_for else ("可售" if u.condition == "good" else "损坏")] += 1
                elif u.location.startswith(("PA-", "PO-")):
                    units["在途"] += 1
            return {
                "time": fmt(s.now), "seed": s.seed, "run_dir": str(holder.run_dir),
                "counts": {"商家": len(s.merchants), "客户": len(s.customers), "订单": len(s.orders),
                           "包裹": len(s.parcels), "售后": len(s.aftersales), "工单": len(s.tickets),
                           "事实": len(w.log), "待处理事件": len(s.queue)},
                "orders": Counter(orders.summary(w, o) for o in s.orders.values()),
                "fulfillments": Counter(f.status for f in s.fulfillments.values()),
                "inventory": units,
                "inbound": sum(po.quantity - po.received - po.canceled for po in s.purchase_orders.values()
                               if po.status not in ("received", "canceled")),
                "queues": {k: len(q.jobs) + bool(q.current) for k, q in s.work_queues.items()},
                "refunds": Counter(r.status for r in s.refunds.values()),
                "aftersales": Counter(f"{a.issue}/{a.status}" for a in s.aftersales.values()),
                "tickets": Counter(f"{t.status}/{t.owner}" for t in s.tickets.values()),
                "daily": s.daily[-30:], "recent": readable(w.log[-40:][::-1]),
            }

    @app.get("/merchants")
    def merchants():
        with holder.lock:
            return [{"id": m.id, "name": m.name, "categories": m.categories, "skus": len(m.listings),
                     "cash": m.cash, "pending": m.pending_settlement, "available": m.available, "held": m.held}
                    for m in holder.world.s.merchants.values()]

    @app.get("/merchants/{merchant_id}")
    def merchant(merchant_id: str):
        with holder.lock:
            w, s = holder.world, holder.world.s
            m = get(s.merchants, merchant_id)
            listings = [{"sku_id": sku, "name": s.skus[sku].name, "price": listing.price,
                         "available": inventory.available(w, m.id, sku),
                         "reserved": inventory.reserved_count(w, m.id, sku),
                         "inbound": inventory.inbound_open(w, m.id, sku)} for sku, listing in m.listings.items()]
            return {"merchant": dump(m) | {"listings": None}, "listings": listings,
                    "purchase_orders": [dump(p) | {"in_transit": None} for p in s.purchase_orders.values()
                                        if p.merchant_id == m.id][-40:][::-1],
                    "refunds": [dump(r) for r in s.refunds.values() if r.merchant_id == m.id][-40:][::-1],
                    "disputes": [dump(d) for d in s.disputes.values() if d.merchant_id == m.id],
                    "money": readable([e.model_dump() for e in s.money if e.merchant_id == m.id][-60:][::-1]),
                    "orders": [order_row(w, o) for o in s.orders.values() if o.merchant_id == m.id][-40:][::-1]}

    @app.get("/orders")
    def order_list(offset: int = 0, limit: int = 100, merchant_id: str = "", state: str = ""):
        with holder.lock:
            w = holder.world
            rows = [order_row(w, o) for o in reversed(w.s.orders.values())
                    if merchant_id in ("", o.merchant_id)]
            return page([r for r in rows if state in ("", r["summary"])], offset, limit)

    @app.get("/orders/{order_id}")
    def order(order_id: str):
        with holder.lock:
            w, s = holder.world, holder.world.s
            o = get(s.orders, order_id)
            parcel_ids = {p.id for p in s.parcels.values() if p.order_id == o.id}
            return {"order": dump(o) | {"summary": orders.summary(w, o)},
                    "payments": [dump(p) | {"refundable": payments.refundable(w, p)}
                                 for p in s.payments.values() if p.order_id == o.id],
                    "fulfillments": [dump(f) for f in orders.fulfillments(w, o)],
                    "parcels": [dump(s.parcels[i]) | {"tracking": None} for i in sorted(parcel_ids)],
                    "refunds": [dump(r) for r in s.refunds.values() if r.order_id == o.id],
                    "aftersales": [dump(s.aftersales[i]) for i in o.aftersale_ids],
                    "requests": [dump(r) for r in s.requests.values() if r.order_id == o.id],
                    "events": facts_about(w, order_id=o.id)}

    @app.get("/customers")
    def customers(offset: int = 0, limit: int = 100):
        with holder.lock:
            rows = [{"id": c.id, "name": c.name, "profile": c.profile, "region": c.region, "balance": c.balance,
                     "orders": len(c.order_ids), "aftersales": len(c.aftersale_ids)}
                    for c in holder.world.s.customers.values()]
            rows.sort(key=lambda r: (-r["aftersales"], r["id"]))
            return page(rows, offset, limit)

    @app.get("/customers/{customer_id}")
    def customer(customer_id: str):
        with holder.lock:
            w, s = holder.world, holder.world.s
            c = get(s.customers, customer_id)
            return {"customer": dump(c), "orders": [order_row(w, s.orders[i]) for i in c.order_ids[::-1]],
                    "aftersales": [dump(s.aftersales[i]) for i in c.aftersale_ids],
                    "messages": [{"ticket_id": t, "at": fmt(m.at), "sender": m.sender, "text": m.text}
                                 for t in c.ticket_ids for m in s.tickets[t].messages]}

    @app.get("/logistics")
    def logistics():
        with holder.lock:
            w, s = holder.world, holder.world.s
            queues = [{"node": k, "per_day": q.per_day, "waiting": len(q.jobs), "done": q.done,
                       "current": q.current and f"{q.current.kind} {q.current.ref}"}
                      for k, q in s.work_queues.items()]
            problems = [r for r in s.requests.values() if r.kind in ("investigation", "interception", "warehouse_check")]
            return {"queues": queues, "requests": [dump(r) for r in problems[-60:][::-1]]}

    @app.get("/parcels")
    def parcel_list(offset: int = 0, limit: int = 100, status: str = ""):
        with holder.lock:
            rows = [{"id": p.id, "order_id": p.order_id, "carrier_id": p.carrier_id, "direction": p.direction,
                     "status": p.status, "actual_location": p.actual_location, "eta": fmt(p.eta)}
                    for p in reversed(holder.world.s.parcels.values()) if status in ("", p.status)]
            return page(rows, offset, limit)

    @app.get("/parcels/{parcel_id}")
    def parcel(parcel_id: str):
        with holder.lock:
            w, s = holder.world, holder.world.s
            p = get(s.parcels, parcel_id)
            return {"parcel": dump(p) | {"tracking": None}, "tracking": readable([t.model_dump() for t in p.tracking]),
                    "units": [dump(s.units[u]) for u in p.unit_ids],
                    "requests": [dump(r) for r in s.requests.values() if r.parcel_id == p.id],
                    "events": facts_about(w, parcel_id=p.id)}

    @app.get("/tickets")
    def ticket_list(offset: int = 0, limit: int = 100, status: str = ""):
        with holder.lock:
            rows = [{"id": t.id, "merchant_id": t.merchant_id, "customer_id": t.customer_id, "status": t.status,
                     "owner": t.owner, "messages": len(t.messages), "updated_at": fmt(t.updated_at),
                     "subject": t.subject}
                    for t in reversed(holder.world.s.tickets.values()) if status in ("", t.status)]
            return page(rows, offset, limit)

    @app.get("/tickets/{ticket_id}")
    def ticket(ticket_id: str):
        with holder.lock:
            w, s = holder.world, holder.world.s
            t = get(s.tickets, ticket_id)
            order_ids = set(t.order_ids)
            timeline = [f for f in w.log if f["object_refs"].get("ticket_id") == t.id
                        or f["object_refs"].get("order_id") in order_ids]
            return {"ticket": dump(t) | {"messages": None, "notes": None, "notices": None},
                    "messages": readable([m.model_dump() for m in t.messages]),
                    "notes": readable([n.model_dump() for n in t.notes]),
                    "aftersales": [dump(s.aftersales[i]) for i in t.aftersale_ids],
                    "timeline": readable(timeline[-300:])}

    @app.get("/events")
    def events(offset: int = 0, limit: int = 100, kind: str = "", ref: str = "", day: int | None = None):
        with holder.lock:
            rows = []
            for f in reversed(holder.world.log):
                if kind and not f["kind"].startswith(kind):
                    continue
                if ref and ref not in (f["event_id"], f["cause_id"], f["request_id"], f["actor_id"],
                                       *[v for v in f["object_refs"].values() if isinstance(v, str)]):
                    continue
                if day is not None and f["time"] // DAY != day:
                    continue
                rows.append(f)
            return {"total": len(rows), "rows": readable(rows[offset:offset + limit])}

    @app.get("/events/{event_id}")
    def event(event_id: str):
        with holder.lock:
            by_id = {f["event_id"]: f for f in holder.world.log}
            fact = get(by_id, event_id)
            chain, current = [], fact
            while current and len(chain) < 40:
                chain.append(current)
                current = by_id.get(current["cause_id"] or "")
            return {"event": readable(fact), "cause_chain": readable(chain[::-1]),
                    "effects": readable([f for f in holder.world.log if f["cause_id"] == event_id])}

    @app.get("/cases")
    def cases():
        with holder.lock:
            s = holder.world.s
            rows = []
            for row in holder.sampler.rows:
                states = [s.aftersales[i].status for i in s.tickets[row["ticket_id"]].aftersale_ids] \
                    if row["ticket_id"] in s.tickets else []
                rows.append({**row, "time": row["time_text"], "now": ",".join(states)})
            return rows[::-1]

    @app.post("/world/new")
    def new(body: NewWorld):
        with holder.lock:
            holder.run_dir = ROOT / "runs" / f"explorer-{body.seed}"
            (holder.run_dir / "cases" / "index.jsonl").unlink(missing_ok=True)
            holder.attach(create_world(load_config(ROOT / "configs" / "commerce_world.toml"), body.seed))
            return {"ok": True}

    @app.post("/world/advance")
    def advance(body: Advance):
        with holder.lock:
            w = holder.world
            for _ in range(min(body.events, 10_000)):
                w.advance_next()
            minutes = int(body.days * DAY + body.hours * 60)
            if minutes > 0:
                w.advance(min(minutes, 120 * DAY))
            return {"time": fmt(w.now)}

    @app.post("/world/save")
    def save(body: PathBody | None = None):
        with holder.lock:
            path = holder.world.save(body.path if body else holder.run_dir / "world.json")
            # case snapshots refer to the log by this name
            holder.world.save(holder.run_dir / "world.json")
            holder.sampler.write_index()
            return {"path": str(path)}

    @app.post("/world/load")
    def load(body: PathBody):
        with holder.lock:
            path = Path(body.path)
            if not path.exists():
                raise HTTPException(404, "存档不存在")
            holder.run_dir = (ROOT / "runs" / f"explorer-{path.name.split('.')[0]}"
                              if path.parent.name == "cases" else path.parent)
            holder.attach(World.load(path))
            return {"time": fmt(holder.world.now)}

    if DIST.exists():
        app.mount("/", StaticFiles(directory=DIST, html=True))
    else:
        @app.get("/", response_class=HTMLResponse)
        def missing():
            return "<p>前端尚未构建：在 world_explorer 目录运行 npm install 和 npm run build。API 见 /docs。</p>"
    return app


def serve(run_dir: str | None, port: int = 8765) -> None:
    import uvicorn
    print(f"World Explorer: http://127.0.0.1:{port}")
    uvicorn.run(create_app(run_dir), host="127.0.0.1", port=port, log_level="warning")
