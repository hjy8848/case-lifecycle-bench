"""Buying, warehouse picking, cancellation, address change and fulfillment coordination."""

from . import aftersales, customers, inventory, logistics, payments, support
from .core import DAY, HOUR, World, job, on
from .state import Fulfillment, FulfillmentItem, Order, OrderLine, ServiceRequest

UNSHIPPED = ("reserved", "queued", "packed", "on_hold")


def _refs(order: Order) -> dict:
    return {"merchant_id": order.merchant_id, "customer_id": order.customer_id, "order_id": order.id}


def fulfillments(world: World, order: Order) -> list[Fulfillment]:
    return [world.s.fulfillments[i] for i in order.fulfillment_ids]


def new_request(world: World, kind: str, order: Order, requester: str, **fields) -> ServiceRequest:
    request = ServiceRequest(id=world.new_id("REQ"), kind=kind, merchant_id=order.merchant_id,
                             order_id=order.id, requester=requester, created_at=world.now, **fields)
    world.s.requests[request.id] = request
    actor = ("customer", order.customer_id) if requester == "customer" else (
        ("system", "merchant") if requester == "system" else ("support", requester))
    world.fact(f"{kind}.requested", actor[0], actor[1],
               {**_refs(order), "request_id": request.id}, request_id=request.id)
    return request


def finish_request(world: World, request: ServiceRequest, status: str, result: str,
                   actor=("warehouse", "system"), notify: bool = True) -> None:
    request.status, request.result, request.completed_at = status, result, world.now
    world.fact(f"{request.kind}.{status}", actor[0], actor[1],
               {"merchant_id": request.merchant_id, "order_id": request.order_id, "request_id": request.id},
               {"result": result}, request_id=request.id)
    ticket_id = request.requester if request.requester.startswith("T-") else None
    if ticket_id is None and request.aftersale_id:
        ticket_id = world.s.aftersales[request.aftersale_id].ticket_id
    if notify:
        support.notify(world, ticket_id, f"{request.kind} {request.id}：{result}")


# ---- purchase -----------------------------------------------------------------------------------

def place_order(world: World, customer_id: str, merchant_id: str, items: list[tuple[str, int]],
                need_id: str | None = None) -> Order | None:
    """items: (sku_id, quantity). Refused when stock or the customer's money is not enough."""
    customer = world.s.customers[customer_id]
    merchant = world.s.merchants[merchant_id]
    if any(inventory.available(world, merchant_id, sku) < quantity for sku, quantity in items):
        return None
    total = sum(merchant.listings[sku].price * quantity for sku, quantity in items)
    if total > customer.balance:
        return None
    order_id = world.new_id("O")
    lines = [OrderLine(id=f"{order_id}-L{i}", sku_id=sku, quantity=quantity, unit_price=merchant.listings[sku].price)
             for i, (sku, quantity) in enumerate(items, 1)]
    order = Order(id=order_id, merchant_id=merchant_id, customer_id=customer_id, created_at=world.now,
                  region=customer.region, address=customer.address, original_address=customer.address,
                  lines=lines, need_id=need_id)
    world.s.orders[order_id] = order
    customer.order_ids.append(order_id)
    world.fact("order.created", "customer", customer_id, _refs(order),
               {"total": order.total, "items": [[sku, quantity] for sku, quantity in items]})
    by_warehouse: dict[str, list] = {}
    for line in lines:
        for warehouse_id, unit_ids in inventory.allocate(world, merchant_id, line.sku_id, line.quantity, order.region):
            by_warehouse.setdefault(warehouse_id, []).append((line, unit_ids))
    for warehouse_id, parts in by_warehouse.items():
        ff = add_fulfillment(world, order, warehouse_id,
                             [FulfillmentItem(line_id=line.id, sku_id=line.sku_id, unit_ids=ids) for line, ids in parts])
        for item in ff.items:
            inventory.reserve(world, item.unit_ids, ff.id, _refs(order))
    order.payment_id = payments.charge(world, order, order.total).id
    world.schedule("order.expire_reservation", delay=HOUR, order_id=order.id)
    return order


def add_fulfillment(world: World, order: Order, warehouse_id: str, items, **fields) -> Fulfillment:
    ff = Fulfillment(id=world.new_id("FF"), order_id=order.id, merchant_id=order.merchant_id,
                     warehouse_id=warehouse_id, items=items, created_at=world.now, **fields)
    world.s.fulfillments[ff.id] = ff
    order.fulfillment_ids.append(ff.id)
    return ff


def _abandon(world: World, order: Order, reason: str) -> None:
    order.canceled_at, order.cancel_reason = world.now, reason
    for ff in fulfillments(world, order):
        if ff.status in UNSHIPPED:
            inventory.release(world, [u for item in ff.items for u in item.unit_ids], _refs(order), reason)
            ff.status = "canceled"
    for line in order.lines:
        line.canceled_quantity = line.quantity
    world.fact("order.canceled", "system", "merchant", _refs(order), {"reason": reason})
    customers.order_failed(world, order)


@on("order.expire_reservation")
def expire_reservation(world: World, order_id: str) -> None:
    order = world.s.orders[order_id]
    if order.canceled_at is None and world.s.payments[order.payment_id].status == "pending":
        _abandon(world, order, "payment_timeout")


def on_payment(world: World, payment) -> None:
    order = world.s.orders[payment.order_id]
    if payment.kind == "exchange_difference":
        aftersales.on_difference_paid(world, payment)
        return
    if order.canceled_at is not None:
        return
    if payment.status != "succeeded":
        _abandon(world, order, "payment_failed")
        return
    for ff in fulfillments(world, order):
        if ff.status == "reserved":
            queue_pick(world, ff)
    wait = world.cfg.operations.shipping_days_max + 2
    world.schedule("customer.check_progress", delay=wait * DAY, order_id=order.id)


def queue_pick(world: World, ff: Fulfillment) -> None:
    ff.status = "queued"
    world.enqueue_job(f"wh:{ff.warehouse_id}", "pick", ff.id)


# ---- warehouse picking --------------------------------------------------------------------------

@job("pick")
def pick(world: World, ff_id: str) -> None:
    ff = world.s.fulfillments[ff_id]
    if ff.status != "queued":  # canceled while waiting in the queue
        return
    order = world.s.orders[ff.order_id]
    anomalies = world.cfg.synthetic_anomalies
    refs = {**_refs(order), "fulfillment_id": ff.id, "warehouse_id": ff.warehouse_id}
    for item in ff.items:
        chosen, queue = [], list(item.unit_ids)
        while queue:
            unit = world.s.units[queue.pop(0)]
            if unit.condition == "good" and not world.chance(
                    anomalies.storage_damage_probability, "storage_damage", unit.id, ff.id):
                chosen.append(unit.id)
                continue
            world.change_unit(unit.id, condition="damaged", reserved_for=None)
            world.fact("inventory.damage_found", "warehouse", ff.warehouse_id,
                       {**refs, "sku_id": unit.sku_id, "unit_ids": [unit.id]})
            spare = inventory.available_ids(world, ff.merchant_id, item.sku_id, ff.warehouse_id)
            if spare:
                inventory.reserve(world, spare[:1], ff.id, refs)
                queue.append(spare[0])
            else:
                item.missing += 1
        item.unit_ids = chosen
        if chosen and world.chance(anomalies.pick_error_probability, "pick_error", ff.id, item.line_id):
            _pick_wrong(world, ff, item, refs)
    missing = [item for item in ff.items if item.missing]
    if missing:
        _hold_missing(world, order, ff, missing, refs)
    if ff.status == "on_hold":
        return
    ff.status, ff.packed_at = "packed", world.now
    world.fact("warehouse.packed", "warehouse", ff.warehouse_id,
               {**refs, "unit_ids": [u for item in ff.items for u in item.unit_ids]})
    cutoff = 17 * HOUR  # one carrier collection a day
    day = (world.now + 30 - cutoff) // DAY + 1
    world.schedule("carrier.pickup", at=day * DAY + cutoff, fulfillment_id=ff.id)


def _pick_wrong(world: World, ff: Fulfillment, item: FulfillmentItem, refs: dict) -> None:
    """A similar product of the same merchant goes into the box instead of one ordered unit."""
    family = world.s.skus[item.sku_id].family
    merchant = world.s.merchants[ff.merchant_id]
    others = sorted((sku for sku in merchant.listings if sku != item.sku_id),
                    key=lambda sku: (world.s.skus[sku].family != family, sku))
    for sku in others:
        spare = inventory.available_ids(world, ff.merchant_id, sku, ff.warehouse_id)
        if spare:
            intended = item.unit_ids[0]
            inventory.release(world, [intended], refs, "picked_other_item")
            inventory.reserve(world, spare[:1], ff.id, refs)
            item.unit_ids[0] = spare[0]
            world.fact("warehouse.picked_wrong_item", "warehouse", ff.warehouse_id,
                       {**refs, "unit_ids": [spare[0]]},
                       {"ordered_sku": item.sku_id, "picked_sku": sku})
            return


def _hold_missing(world: World, order: Order, ff: Fulfillment, missing: list, refs: dict) -> None:
    """Ship what is there; what is not waits for stock."""
    present = [item for item in ff.items if item.unit_ids]
    if present:
        held = add_fulfillment(world, order, ff.warehouse_id,
                               [FulfillmentItem(line_id=i.line_id, sku_id=i.sku_id, unit_ids=[], missing=i.missing)
                                for i in missing], kind=ff.kind, aftersale_id=ff.aftersale_id)
        for item in missing:
            item.missing = 0
        ff.items = present
    else:
        held = ff
    held.status = "on_hold"
    world.fact("fulfillment.on_hold", "warehouse", ff.warehouse_id, {**refs, "fulfillment_id": held.id},
               {"missing": {item.sku_id: item.missing for item in held.items}})
    customers.shortage(world, order, held)


def retry_on_hold(world: World, merchant_id: str | None = None) -> None:
    """Oldest waiting fulfillment first gets whatever stock has appeared."""
    waiting = sorted((ff for ff in world.s.fulfillments.values()
                      if ff.status == "on_hold" and merchant_id in (None, ff.merchant_id)),
                     key=lambda ff: (ff.created_at, ff.id))
    for ff in waiting:
        order = world.s.orders[ff.order_id]
        merchant = world.s.merchants[ff.merchant_id]
        for warehouse_id in sorted(merchant.warehouse_ids, key=lambda w: (w != ff.warehouse_id, w)):
            if all(inventory.available(world, ff.merchant_id, i.sku_id, warehouse_id) >= i.missing for i in ff.items):
                ff.warehouse_id = warehouse_id
                for item in ff.items:
                    ids = inventory.available_ids(world, ff.merchant_id, item.sku_id, warehouse_id)[:item.missing]
                    inventory.reserve(world, ids, ff.id, _refs(order))
                    item.unit_ids += ids
                    item.missing = 0
                queue_pick(world, ff)
                break


# ---- cancellation -------------------------------------------------------------------------------

def cancelable_quantity(world: World, order: Order, line_id: str) -> int:
    open_quantity = sum(len(i.unit_ids) + i.missing for ff in fulfillments(world, order)
                        if ff.status in UNSHIPPED and ff.kind == "original"
                        for i in ff.items if i.line_id == line_id)
    pending = sum(r.quantity for r in world.s.requests.values()
                  if r.kind == "cancel" and r.order_id == order.id and r.line_id == line_id
                  and r.status == "submitted")
    return max(0, open_quantity - pending)


def request_cancel(world: World, order: Order, line_id: str, quantity: int, requester: str,
                   aftersale_id: str | None = None) -> ServiceRequest:
    if order.line(line_id) is None:
        raise ValueError(f"订单 {order.id} 没有订单行 {line_id}")
    can = cancelable_quantity(world, order, line_id)
    if quantity < 1 or quantity > can:
        raise ValueError(f"该订单行当前可取消数量为 {can}（已交给承运商的商品需拦截或退货）")
    request = new_request(world, "cancel", order, requester, line_id=line_id, quantity=quantity,
                          aftersale_id=aftersale_id)
    world.schedule("warehouse.confirm_cancel", delay=world.rng("cancel_delay", request.id).randint(20, 180),
                   request_id=request.id)
    return request


@on("warehouse.confirm_cancel")
def confirm_cancel(world: World, request_id: str) -> None:
    """The warehouse answers with whatever is true by now: the parcel may already have left."""
    request = world.s.requests[request_id]
    order = world.s.orders[request.order_id]
    line = order.line(request.line_id)
    remaining = request.quantity
    rank = {"on_hold": 0, "reserved": 1, "queued": 2, "packed": 3}
    for ff in sorted(fulfillments(world, order), key=lambda f: rank.get(f.status, 9)):
        if ff.status not in rank or ff.kind != "original" or not remaining:
            continue
        for item in ff.items:
            if item.line_id != line.id or not remaining:
                continue
            owed = min(item.missing, remaining)
            item.missing -= owed
            remaining -= owed
            units = item.unit_ids[:remaining]
            if not units:
                continue
            item.unit_ids = item.unit_ids[len(units):]
            remaining -= len(units)
            if ff.status == "packed":  # someone has to unpack and put it back
                world.enqueue_job(f"wh:{ff.warehouse_id}", "restock", ",".join(units))
            else:
                inventory.release(world, units, _refs(order), "canceled")
        ff.items = [i for i in ff.items if i.unit_ids or i.missing]
        if not ff.items:
            ff.status = "canceled"
    canceled = request.quantity - remaining
    line.canceled_quantity += canceled
    if not canceled:
        finish_request(world, request, "rejected", "商品已交给承运商，无法在仓库取消，可申请拦截或签收后退货")
    else:
        note = "" if not remaining else f"，另有 {remaining} 件已出库"
        finish_request(world, request, "completed", f"仓库确认取消 {canceled} 件{note}")
        aftersales.observe(world, request.aftersale_id, f"商家确认已取消 {canceled} 件")
        aftersales.check_order(world, order.id)


@job("restock")
def restock(world: World, unit_ids: str) -> None:
    ids = unit_ids.split(",")
    inventory.release(world, ids, {"unit_ids": ids}, "unpacked_after_cancel")
    retry_on_hold(world, world.s.units[ids[0]].owner_id)


# ---- address ------------------------------------------------------------------------------------

def request_address_change(world: World, order: Order, region: str, address: str, requester: str,
                           aftersale_id: str | None = None) -> ServiceRequest:
    if region not in world.cfg.market.regions:
        raise ValueError(f"地区应为 {world.cfg.market.regions} 之一")
    unshipped = [ff for ff in fulfillments(world, order) if ff.status in UNSHIPPED]
    moving = [p for p in (world.s.parcels[ff.parcel_id] for ff in fulfillments(world, order)
                          if ff.status == "shipped" and ff.parcel_id)
              if p.status in ("in_transit", "awaiting_pickup")]
    if not unshipped and not moving:
        raise ValueError("订单的包裹已在派送或已签收，当前无法改址")
    request = new_request(world, "address_change", order, requester, aftersale_id=aftersale_id,
                          details={"region": region, "address": address})
    order.region, order.address, order.address_changed_at = region, address, world.now
    for parcel in moving:
        parcel.address_request_id = request.id
    if moving:
        request.status = "in_progress"
    else:
        finish_request(world, request, "completed", "未发货部分的收货地址已更新", notify=False)
    return request


def on_parcel_delivered(world: World, parcel) -> None:
    ff = world.s.fulfillments[parcel.fulfillment_id]
    ff.status = "delivered"
    customers.parcel_delivered(world, parcel)
    aftersales.check_order(world, parcel.order_id)


def summary(world: World, order: Order) -> str:
    """A label computed from the underlying records; nothing stores an overall order status."""
    payment = world.s.payments.get(order.payment_id)
    if order.canceled_at is not None:
        return "canceled"
    if payment is None or payment.status == "pending":
        return "awaiting_payment"
    live = [ff for ff in fulfillments(world, order) if ff.status != "canceled"]
    if not live:
        return "canceled"
    states = {ff.status for ff in live}
    if states == {"delivered"}:
        return "delivered"
    if "delivered" in states:
        return "partially_delivered"
    if "on_hold" in states:
        return "waiting_for_stock"
    if "shipped" in states:
        return "shipped"
    return "preparing"
