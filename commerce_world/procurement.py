"""Merchants restocking and running their business; suppliers producing and delivering."""

from . import inventory, orders, payments
from .core import DAY, HOUR, World, job, on
from .state import PurchaseOrder, Receipt


def stock(world: World, merchant_id: str, sku_id: str) -> int:
    return inventory.available(world, merchant_id, sku_id)


# ---- merchant -----------------------------------------------------------------------------------

@on("merchant.daily")
def merchant_day(world: World, merchant_id: str) -> None:
    merchant = world.s.merchants[merchant_id]
    market = world.cfg.market
    world.schedule("merchant.daily", delay=market.reorder_check_hours * HOUR, merchant_id=merchant_id)
    today = world.now // DAY
    promotion = world.now < world.s.promotion_until
    for sku_id, listing in merchant.listings.items():
        position = stock(world, merchant_id, sku_id) + inventory.inbound_open(world, merchant_id, sku_id)
        if position < market.reorder_point:
            _reorder(world, merchant, sku_id, market.target_stock - position)
        if promotion:
            price = int(listing.base_price * (1 - world.cfg.operations.promotion_discount))
        elif position > market.target_stock * 1.8:
            price = listing.base_price * 9 // 10
        else:
            price = listing.base_price
        if price != listing.price:
            world.fact("merchant.price_changed", "merchant", merchant_id,
                       {"merchant_id": merchant_id, "sku_id": sku_id},
                       {"price": {"before": listing.price, "after": price}})
            listing.price = price
    if today % market.withdraw_interval_days == int(merchant_id[-1]) % market.withdraw_interval_days:
        payments.withdraw(world, merchant_id)
    payments.retry_waiting(world, merchant_id)


def _reorder(world: World, merchant, sku_id: str, quantity: int) -> None:
    sku = world.s.skus[sku_id]
    supplier_id = sku.supplier_ids[world.rng("supplier_choice", merchant.id, sku_id, world.now // DAY)
                                   .randrange(len(sku.supplier_ids))]
    quantity = min(quantity, merchant.cash // sku.cost)
    if quantity <= 0:
        return
    warehouse_id = min(merchant.warehouse_ids,
                       key=lambda w: (inventory.available(world, merchant.id, sku_id, w), w))
    po = PurchaseOrder(id=world.new_id("PO"), merchant_id=merchant.id, supplier_id=supplier_id,
                       warehouse_id=warehouse_id, sku_id=sku_id, quantity=quantity, unit_cost=sku.cost,
                       created_at=world.now)
    world.s.purchase_orders[po.id] = po
    world.s.suppliers[supplier_id].open_po_ids.append(po.id)
    world.fact("purchase.ordered", "merchant", merchant.id, _refs(po), {"quantity": quantity})
    world.schedule("supplier.confirm", delay=world.rng("po_confirm", po.id).randint(2, 12) * HOUR, po_id=po.id)


def _refs(po) -> dict:
    return {"merchant_id": po.merchant_id, "supplier_id": po.supplier_id, "sku_id": po.sku_id, "po_id": po.id}


# ---- supplier -----------------------------------------------------------------------------------

@on("supplier.confirm")
def confirm(world: World, po_id: str) -> None:
    po = world.s.purchase_orders[po_id]
    merchant = world.s.merchants[po.merchant_id]
    po.confirmed = min(po.quantity, merchant.cash // po.unit_cost)
    po.canceled = po.quantity - po.confirmed
    if not po.confirmed:
        _close(world, po)
        return
    merchant.cash -= po.confirmed * po.unit_cost
    payments.entry(world, "purchase", -po.confirmed * po.unit_cost, merchant.id, ref=po.id)
    ops = world.cfg.operations
    rng = world.rng("po_lead", po.id)
    lead = rng.randint(ops.supplier_lead_days_min, ops.supplier_lead_days_max)
    po.status, po.expected_at = "confirmed", world.now + lead * DAY
    world.fact("purchase.confirmed", "supplier", po.supplier_id, _refs(po),
               {"quantity": po.confirmed, "expected_at": po.expected_at})
    if rng.random() < world.cfg.synthetic_anomalies.supplier_delay_probability:
        lead += rng.randint(2, 5)
        po.expected_at = world.now + lead * DAY
        world.fact("purchase.delayed", "supplier", po.supplier_id, _refs(po), {"expected_at": po.expected_at})
    world.schedule("supplier.ship", delay=(lead - 1) * DAY, po_id=po.id)


@on("supplier.ship")
def ship(world: World, po_id: str) -> None:
    po = world.s.purchase_orders[po_id]
    if po.status in ("received", "canceled"):
        return
    remaining = po.confirmed - po.shipped
    if remaining <= 0:
        return
    on_hand = sorted(world.supplier_index.get((po.supplier_id, po.sku_id), ()))
    count = min(remaining, len(on_hand))
    rng = world.rng("po_ship", po.id, po.shipped, world.now // DAY)
    if count > 3 and rng.random() < 0.15:
        count = count * 2 // 3  # a partial first batch
    if count:
        batch = on_hand[:count]
        for unit_id in batch:
            world.change_unit(unit_id, location=po.id)
        po.in_transit.append(batch)
        po.shipped += count
        world.fact("purchase.shipped", "supplier", po.supplier_id, _refs(po), {"quantity": count})
        world.schedule("purchase.arrive", delay=DAY, po_id=po.id)
    if po.shipped < po.confirmed:
        if world.now - po.created_at > 20 * DAY:
            _cancel_rest(world, po)
        else:
            world.schedule("supplier.ship", delay=2 * DAY, po_id=po.id)


def _cancel_rest(world: World, po) -> None:
    short = po.confirmed - po.shipped
    merchant = world.s.merchants[po.merchant_id]
    merchant.cash += short * po.unit_cost
    payments.entry(world, "purchase_refund", short * po.unit_cost, merchant.id, ref=po.id)
    po.confirmed, po.canceled = po.shipped, po.canceled + short
    world.fact("purchase.shortage", "supplier", po.supplier_id, _refs(po), {"canceled_quantity": short})
    _close(world, po)


def _close(world: World, po) -> None:
    if po.received + po.canceled < po.quantity:
        return
    po.status = "received" if po.received else "canceled"
    open_ids = world.s.suppliers[po.supplier_id].open_po_ids
    if po.id in open_ids:
        open_ids.remove(po.id)


@on("purchase.arrive")
def arrive(world: World, po_id: str) -> None:
    po = world.s.purchase_orders[po_id]
    world.enqueue_job(f"wh:{po.warehouse_id}", "receive", po.id)


@job("receive")
def receive(world: World, po_id: str) -> None:
    po = world.s.purchase_orders[po_id]
    if not po.in_transit:
        return
    batch = po.in_transit.pop(0)
    before = stock(world, po.merchant_id, po.sku_id)
    for unit_id in batch:
        world.change_unit(unit_id, owner_type="merchant", owner_id=po.merchant_id, location=po.warehouse_id)
    po.received += len(batch)
    po.status = "partially_received"
    po.receipts.append(Receipt(at=world.now, quantity=len(batch)))
    world.fact("purchase.received", "warehouse", po.warehouse_id, {**_refs(po), "unit_ids": batch},
               {"available_quantity": {"before": before, "after": stock(world, po.merchant_id, po.sku_id)}})
    _close(world, po)
    orders.retry_on_hold(world, po.merchant_id)


@on("supplier.daily")
def supplier_day(world: World, supplier_id: str) -> None:
    supplier = world.s.suppliers[supplier_id]
    world.schedule("supplier.daily", delay=DAY, supplier_id=supplier_id)
    capacity = world.cfg.operations.supplier_units_per_day
    target = world.cfg.market.initial_supplier_stock_per_sku
    needs = sorted(((target - len(world.supplier_index.get((supplier_id, sku), ())), sku) for sku in supplier.sku_ids),
                   key=lambda pair: (-pair[0], pair[1]))
    made = {}
    for missing, sku_id in needs:
        count = min(missing, capacity)
        if count <= 0:
            continue
        for _ in range(count):
            inventory.create_unit(world, sku_id, "supplier", supplier_id, supplier_id)
        capacity -= count
        made[sku_id] = count
    if made:
        world.fact("supplier.produced", "supplier", supplier_id, {"supplier_id": supplier_id}, {"units": made})


# ---- promotions ---------------------------------------------------------------------------------

@on("market.promotion")
def promotion(world: World) -> None:
    ops = world.cfg.operations
    world.schedule("market.promotion", delay=ops.promotion_interval_days * DAY)
    world.s.promotion_until = world.now + ops.promotion_duration_days * DAY
    world.fact("market.promotion_started", "merchant", "market", {}, {"until": world.s.promotion_until})
