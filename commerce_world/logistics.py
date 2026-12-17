"""Carriers: parcels moving through capacity-limited hubs, interception, investigation, returns."""

from . import aftersales, inventory, orders, support
from .core import DAY, HOUR, World, job, on
from .state import Parcel, Tracking

MOVING = ("awaiting_pickup", "in_transit", "out_for_delivery")


def track(world: World, parcel: Parcel, status: str, place: str) -> None:
    parcel.tracking.append(Tracking(at=world.now, status=status, place=place))


def _refs(world: World, parcel: Parcel) -> dict:
    return {"merchant_id": parcel.merchant_id, "order_id": parcel.order_id, "parcel_id": parcel.id,
            "customer_id": world.s.orders[parcel.order_id].customer_id, "carrier_id": parcel.carrier_id}


def transit_days(world: World, origin: str, destination: str, key: str) -> int:
    ops = world.cfg.operations
    steps = inventory.distance(world, origin, destination)
    days = ops.shipping_days_min + steps + world.rng("transit", key).randint(0, 1)
    return max(ops.shipping_days_min, min(days, ops.shipping_days_max))


def queue_length(world: World, carrier_id: str, region: str) -> int:
    return len(world.s.work_queues[f"cr:{carrier_id}:{region}"].jobs)


def estimate(world: World, parcel: Parcel) -> int:
    """Expected delivery from the current leg, known backlog included."""
    per_day = world.cfg.operations.carrier_jobs_per_day
    backlog = queue_length(world, parcel.carrier_id, parcel.dest_region) * DAY // per_day
    remaining = 0 if parcel.leg in ("dest_hub", "delivery") else transit_days(
        world, parcel.origin_region, parcel.dest_region, parcel.id) * DAY
    return world.now + remaining + backlog + 10 * HOUR


def send(world: World, *, merchant_id: str, order_id: str, unit_ids: list[str], direction: str,
         origin_region: str, dest_region: str, dest_address: str, warehouse_id: str,
         fulfillment_id=None, request_id=None) -> Parcel:
    """A carrier picks a box up. What will happen to it is decided now and only shows later."""
    parcel = Parcel(id=world.new_id("PA"), merchant_id=merchant_id,
                    carrier_id=world.s.merchants[merchant_id].carrier_id, order_id=order_id, direction=direction,
                    fulfillment_id=fulfillment_id, request_id=request_id, unit_ids=list(unit_ids),
                    origin_region=origin_region, dest_region=dest_region, dest_address=dest_address,
                    warehouse_id=warehouse_id, created_at=world.now, status="in_transit")
    anomalies = world.cfg.synthetic_anomalies
    rng = world.rng("parcel_fate", parcel.id)
    roll = rng.random()
    if roll < anomalies.parcel_loss_probability:
        parcel.fate = rng.choice(["lost_origin", "lost_destination"])
    elif direction == "forward" and roll < anomalies.parcel_loss_probability + anomalies.misdelivery_probability:
        parcel.fate = "misdeliver"
    parcel.will_damage = world.chance(anomalies.parcel_damage_probability, "parcel_damage", parcel.id)
    world.s.parcels[parcel.id] = parcel
    for unit_id in unit_ids:
        world.change_unit(unit_id, location=parcel.id, reserved_for=None)
    parcel.leg, parcel.actual_location = "origin_hub", f"hub:{origin_region}"
    parcel.eta = estimate(world, parcel)
    track(world, parcel, "已揽收", origin_region)
    world.fact("parcel.picked_up", "carrier", parcel.carrier_id, {**_refs(world, parcel), "unit_ids": parcel.unit_ids},
               {"direction": direction})
    world.enqueue_job(f"cr:{parcel.carrier_id}:{origin_region}", "hub", parcel.id)
    return parcel


@on("carrier.pickup")
def pickup(world: World, fulfillment_id: str) -> None:
    ff = world.s.fulfillments[fulfillment_id]
    if ff.status != "packed":  # canceled before the carrier came
        return
    order = world.s.orders[ff.order_id]
    warehouse = world.s.warehouses[ff.warehouse_id]
    ff.status = "shipped"
    parcel = send(world, merchant_id=ff.merchant_id, order_id=order.id,
                  unit_ids=[u for item in ff.items for u in item.unit_ids], direction="forward",
                  origin_region=warehouse.region, dest_region=order.region, dest_address=order.address,
                  warehouse_id=warehouse.id, fulfillment_id=ff.id, request_id=ff.request_id)
    ff.parcel_id = parcel.id


def _lose(world: World, parcel: Parcel) -> None:
    parcel.actual_location, parcel.lost_at = "lost", world.now
    world.fact("parcel.lost_in_network", "carrier", parcel.carrier_id, _refs(world, parcel))


def _intercept(world: World, parcel: Parcel) -> None:
    """Turn a box around. It goes back to the warehouse through the same network."""
    request = world.s.requests[parcel.intercept_request_id]
    parcel.intercept_request_id = None
    ff = world.s.fulfillments[parcel.fulfillment_id]
    ff.status = "canceled"
    order = world.s.orders[parcel.order_id]
    if ff.kind == "original":
        for item in ff.items:
            order.line(item.line_id).canceled_quantity += len(item.unit_ids)
    parcel.direction, parcel.status, parcel.fate = "reverse", "in_transit", "ok"
    parcel.origin_region, parcel.dest_region = parcel.dest_region, world.s.warehouses[parcel.warehouse_id].region
    parcel.dest_address = parcel.warehouse_id
    track(world, parcel, "拦截成功，退回中", parcel.origin_region)
    orders.finish_request(world, request, "completed", "拦截成功，包裹正在退回仓库", ("carrier", parcel.carrier_id))
    aftersales.observe(world, request.aftersale_id, "包裹已被拦截退回")
    parcel.leg = "linehaul"
    _linehaul(world, parcel)


def _linehaul(world: World, parcel: Parcel) -> None:
    days = transit_days(world, parcel.origin_region, parcel.dest_region, parcel.id)
    parcel.leg, parcel.actual_location = "linehaul", "linehaul"
    parcel.eta = estimate(world, parcel) if parcel.direction == "forward" else None
    world.schedule("carrier.arrive", delay=days * DAY - 8 * HOUR, parcel_id=parcel.id)


def _apply_address(world: World, parcel: Parcel) -> bool:
    request = world.s.requests[parcel.address_request_id]
    parcel.address_request_id = None
    region, changed_region = request.details["region"], request.details["region"] != parcel.dest_region
    parcel.dest_region, parcel.dest_address = region, request.details["address"]
    track(world, parcel, "收件地址已变更", region)
    orders.finish_request(world, request, "completed", "承运商已按新地址派送", ("carrier", parcel.carrier_id))
    return changed_region


@job("hub")
def process_at_hub(world: World, parcel_id: str) -> None:
    parcel = world.s.parcels[parcel_id]
    if parcel.status != "in_transit" or parcel.actual_location == "lost":
        return
    if parcel.intercept_request_id:
        _intercept(world, parcel)
        return
    moved_region = bool(parcel.address_request_id) and _apply_address(world, parcel)
    if parcel.leg == "origin_hub":
        if parcel.will_damage:
            for unit_id in parcel.unit_ids:
                world.change_unit(unit_id, condition="damaged")
            world.fact("parcel.damaged", "carrier", parcel.carrier_id, _refs(world, parcel))
        if parcel.fate == "lost_origin":
            _lose(world, parcel)
            return
        track(world, parcel, "运输中", parcel.origin_region)
        _linehaul(world, parcel)
    elif moved_region:
        parcel.origin_region = world.s.warehouses[parcel.warehouse_id].region
        _linehaul(world, parcel)
    elif parcel.fate == "lost_destination":
        _lose(world, parcel)
    else:
        parcel.status, parcel.leg, parcel.actual_location = "out_for_delivery", "delivery", f"courier:{parcel.dest_region}"
        track(world, parcel, "派送中", parcel.dest_region)
        world.schedule("carrier.deliver", delay=world.rng("courier", parcel.id).randint(3, 10) * HOUR,
                       parcel_id=parcel.id)


@on("carrier.arrive")
def arrive(world: World, parcel_id: str) -> None:
    parcel = world.s.parcels[parcel_id]
    if parcel.status != "in_transit" or parcel.actual_location == "lost" or parcel.leg != "linehaul":
        return
    parcel.leg, parcel.actual_location = "dest_hub", f"hub:{parcel.dest_region}"
    track(world, parcel, "到达目的地分拨", parcel.dest_region)
    world.enqueue_job(f"cr:{parcel.carrier_id}:{parcel.dest_region}", "hub", parcel.id)


@on("carrier.deliver")
def deliver(world: World, parcel_id: str) -> None:
    parcel = world.s.parcels[parcel_id]
    if parcel.status != "out_for_delivery":
        return
    if parcel.intercept_request_id:
        if world.chance(0.5, "late_intercept", parcel.id):
            parcel.status = "in_transit"
            _intercept(world, parcel)
            return
        request = world.s.requests[parcel.intercept_request_id]
        parcel.intercept_request_id = None
        orders.finish_request(world, request, "rejected", "包裹已在派送途中，拦截失败", ("carrier", parcel.carrier_id))
    if parcel.address_request_id:
        request = world.s.requests[parcel.address_request_id]
        parcel.address_request_id = None
        orders.finish_request(world, request, "rejected", "包裹已在派送途中，仍按原地址投递", ("carrier", parcel.carrier_id))
    parcel.leg = "done"
    if parcel.direction == "reverse":
        parcel.status, parcel.returned_at, parcel.actual_location = "returned", world.now, parcel.warehouse_id
        track(world, parcel, "退回完成", parcel.dest_region)
        world.fact("parcel.returned", "carrier", parcel.carrier_id, _refs(world, parcel))
        world.enqueue_job(f"wh:{parcel.warehouse_id}", "receive_return", parcel.id)
        return
    order = world.s.orders[parcel.order_id]
    parcel.status, parcel.delivered_at = "delivered", world.now
    track(world, parcel, "已签收", parcel.dest_region)
    moved = any(c.new_address and c.new_address != parcel.dest_address
                for c in (world.s.aftersales[i] for i in order.aftersale_ids))
    if parcel.fate == "misdeliver" or moved:
        # "old_address": delivered as labelled, but the customer no longer lives there.
        where, kind = (("wrong_address", "parcel.delivered_to_wrong_address") if parcel.fate == "misdeliver"
                       else ("old_address", "parcel.delivered_to_old_address"))
        parcel.actual_location = where
        for unit_id in parcel.unit_ids:
            world.change_unit(unit_id, location=where)
        world.fact(kind, "carrier", parcel.carrier_id, _refs(world, parcel))
    else:
        parcel.actual_location = order.customer_id
        for unit_id in parcel.unit_ids:
            world.change_unit(unit_id, owner_type="customer", owner_id=order.customer_id, location=order.customer_id)
        world.fact("parcel.delivered", "carrier", parcel.carrier_id, _refs(world, parcel))
    orders.on_parcel_delivered(world, parcel)


# ---- requests to the carrier --------------------------------------------------------------------

def request_interception(world: World, parcel: Parcel, requester: str, aftersale_id=None):
    if parcel.direction != "forward":
        raise ValueError("该包裹已在退回途中")
    if parcel.status not in MOVING:
        raise ValueError(f"该包裹状态为 {parcel.status}，当前无法拦截")
    if parcel.intercept_request_id:
        raise ValueError(f"已有进行中的拦截请求 {parcel.intercept_request_id}")
    request = orders.new_request(world, "interception", world.s.orders[parcel.order_id], requester,
                                 parcel_id=parcel.id, aftersale_id=aftersale_id)
    request.status = "in_progress"
    parcel.intercept_request_id = request.id
    return request


def request_investigation(world: World, parcel: Parcel, requester: str, aftersale_id=None):
    open_one = next((r for r in world.s.requests.values()
                     if r.kind == "investigation" and r.parcel_id == parcel.id
                     and r.status in ("submitted", "in_progress")), None)
    if open_one:
        raise ValueError(f"该包裹已有进行中的调查 {open_one.id}")
    request = orders.new_request(world, "investigation", world.s.orders[parcel.order_id], requester,
                                 parcel_id=parcel.id, aftersale_id=aftersale_id)
    world.enqueue_job(f"cr:{parcel.carrier_id}:claims", "claim", request.id)
    return request


@job("claim")
def accept_claim(world: World, request_id: str) -> None:
    request = world.s.requests[request_id]
    request.status = "in_progress"
    world.fact("investigation.started", "carrier", world.s.parcels[request.parcel_id].carrier_id,
               {"order_id": request.order_id, "request_id": request.id}, request_id=request.id)
    ops = world.cfg.operations
    days = world.rng("investigation", request.id).randint(ops.investigation_days_min, ops.investigation_days_max)
    world.schedule("carrier.investigation_result", delay=days * DAY, request_id=request.id)


@on("carrier.investigation_result")
def investigation_result(world: World, request_id: str) -> None:
    request = world.s.requests[request_id]
    parcel = world.s.parcels[request.parcel_id]
    rng = world.rng("investigation_outcome", request.id)
    carrier = ("carrier", parcel.carrier_id)
    where = parcel.actual_location
    lost = where in ("lost", "wrong_address", "old_address")
    if not lost:
        if parcel.status == "delivered":
            result, outcome = "核对签收记录：投递位置与收件地址一致", "delivery_confirmed"
        else:
            result, outcome = f"包裹仍在网络中，当前状态 {parcel.status}", "in_network"
    elif rng.random() < 0.4:
        result = {"wrong_address": "投递位置与收件地址不符，已取回原件重新派送",
                  "old_address": "按原地址投递、收件人已搬走，已取回原件改送现地址"}.get(where, "原件已找到，恢复运输")
        if where == "old_address":
            customer = world.s.customers[world.s.orders[parcel.order_id].customer_id]
            parcel.dest_region, parcel.dest_address = customer.region, customer.address
        outcome = "recovered"
        parcel.fate, parcel.lost_at, parcel.delivered_at = "ok", None, None
        parcel.status, parcel.leg, parcel.actual_location = "in_transit", "dest_hub", f"hub:{parcel.dest_region}"
        for unit_id in parcel.unit_ids:
            if parcel.direction == "forward":
                world.change_unit(unit_id, owner_type="merchant", owner_id=parcel.merchant_id, location=parcel.id)
            else:
                world.change_unit(unit_id, location=parcel.id)
        ff = world.s.fulfillments.get(parcel.fulfillment_id or "")
        if ff:
            ff.status = "shipped"
        track(world, parcel, "原件找回，重新派送", parcel.dest_region)
        world.enqueue_job(f"cr:{parcel.carrier_id}:{parcel.dest_region}", "hub", parcel.id)
    else:
        result = {"wrong_address": "投递位置与收件地址不符，原件无法取回，确认丢失",
                  "old_address": "按原地址投递、收件人已搬走，原件无法取回，按丢失处理"}.get(where, "确认包裹丢失")
        outcome = "confirmed_lost"
        parcel.status, parcel.actual_location = "lost", "lost"
        for unit_id in parcel.unit_ids:
            world.change_unit(unit_id, location="lost")
        track(world, parcel, "确认丢失", parcel.dest_region)
        for attribute in ("intercept_request_id", "address_request_id"):
            pending = getattr(parcel, attribute)
            if pending:
                setattr(parcel, attribute, None)
                orders.finish_request(world, world.s.requests[pending], "rejected", "包裹已确认丢失", carrier)
    request.details["outcome"] = outcome
    orders.finish_request(world, request, "completed", result, carrier)
    aftersales.observe(world, request.aftersale_id, f"物流调查结果：{result}")
    if outcome == "confirmed_lost" and parcel.direction == "reverse":
        aftersales.return_parcel_lost(world, parcel)
    aftersales.check_order(world, parcel.order_id)


def delivery_evidence(world: World, parcel: Parcel) -> dict:
    """What the carrier's own records show. A mismatch is only known after an investigation."""
    if parcel.delivered_at is None:
        return {"signed": False, "note": "尚无签收记录"}
    checked = next((r for r in world.s.requests.values() if r.kind == "investigation" and r.parcel_id == parcel.id
                    and r.status == "completed"), None)
    rng = world.rng("evidence", parcel.id)
    return {"signed": True, "signed_at": parcel.delivered_at, "signed_by": rng.choice(["本人", "门卫代收", "放置门口"]),
            "photo_available": rng.random() < 0.7, "delivered_to_address": parcel.dest_address,
            "location_check": checked.result if checked else "未核实（需发起调查）"}


@job("receive_return")
def receive_return(world: World, parcel_id: str) -> None:
    aftersales.receive_return(world, world.s.parcels[parcel_id])


def request_warehouse_check(world: World, order, requester: str, aftersale_id=None):
    request = orders.new_request(world, "warehouse_check", order, requester, aftersale_id=aftersale_id)
    warehouse = world.s.fulfillments[order.fulfillment_ids[0]].warehouse_id
    world.enqueue_job(f"wh:{warehouse}", "check", request.id)
    return request


@job("check")
def warehouse_check(world: World, request_id: str) -> None:
    """Compare the packing records with the order. This is how a picking error gets confirmed."""
    request = world.s.requests[request_id]
    order = world.s.orders[request.order_id]
    findings = []
    for ff in orders.fulfillments(world, order):
        if ff.packed_at is None:
            continue
        for item in ff.items:
            packed = [world.s.units[u].sku_id for u in item.unit_ids]
            wrong = [sku for sku in packed if sku != item.sku_id]
            if wrong:
                findings.append({"line_id": item.line_id, "ordered_sku": item.sku_id, "packed_sku": wrong[0],
                                 "quantity": len(wrong)})
    request.details["errors"] = findings
    result = "出库记录显示错发：" + "，".join(f"{f['ordered_sku']} 实发 {f['packed_sku']}" for f in findings) \
        if findings else "出库记录与订单一致"
    orders.finish_request(world, request, "completed", result)
