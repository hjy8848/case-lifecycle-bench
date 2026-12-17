"""Customer problems and their remedies: returns, replacement, reshipment, repair and refund eligibility."""

from . import inventory, logistics, orders, payments, support
from .core import DAY, HOUR, World, job, on
from .state import AfterSale, Consent, FulfillmentItem, GoalChange, Observation

FAULTS = ("wrong_item", "damaged", "defective", "missing_parts")
ACTIVE = ("submitted", "in_progress", "completed")


def observe(world: World, aftersale_id: str | None, text: str) -> None:
    """Something the customer now knows."""
    case = world.s.aftersales.get(aftersale_id or "")
    if case:
        case.observations.append(Observation(at=world.now, text=text))


def open_case(world: World, order, line_id: str, quantity: int, issue: str, goal: str, *,
              unit_ids=(), parcel_id=None, deadline=None, text="") -> AfterSale:
    line = order.line(line_id)
    case = AfterSale(id=world.new_id("AS"), order_id=order.id, merchant_id=order.merchant_id,
                     customer_id=order.customer_id, line_id=line_id, sku_id=line.sku_id, quantity=quantity,
                     issue=issue, goal=goal, opened_at=world.now, deadline=deadline, unit_ids=list(unit_ids),
                     parcel_id=parcel_id, goal_history=[GoalChange(at=world.now, goal=goal, why="最初诉求")])
    if text:
        case.observations.append(Observation(at=world.now, text=text))
    world.s.aftersales[case.id] = case
    order.aftersale_ids.append(case.id)
    world.s.customers[order.customer_id].aftersale_ids.append(case.id)
    world.fact("aftersale.need_arose", "customer", order.customer_id,
               {"merchant_id": order.merchant_id, "customer_id": order.customer_id, "order_id": order.id,
                "aftersale_id": case.id}, {"issue": issue, "goal": goal})
    return case


def change_goal(world: World, case: AfterSale, goal: str, why: str) -> None:
    if case.goal == goal:
        return
    before, case.goal = case.goal, goal
    case.goal_history.append(GoalChange(at=world.now, goal=goal, why=why))
    world.fact("customer.goal_changed", "customer", case.customer_id,
               {"order_id": case.order_id, "aftersale_id": case.id, "merchant_id": case.merchant_id,
                "customer_id": case.customer_id}, {"goal": {"before": before, "after": goal}, "why": why})


def consent(world: World, case: AfterSale, kind: str, detail: str, source: str) -> None:
    case.consents.append(Consent(at=world.now, kind=kind, detail=detail, source=source))
    world.fact("customer.consented", "customer", case.customer_id,
               {"order_id": case.order_id, "aftersale_id": case.id, "customer_id": case.customer_id},
               {"kind": kind, "detail": detail})


def has_consent(case: AfterSale, kind: str, detail: str = "") -> bool:
    return any(c.kind == kind and (not detail or c.detail == detail) for c in case.consents)


def requests_for(world: World, order_id: str, kind: str, line_id: str | None = None, statuses=ACTIVE) -> list:
    return [r for r in world.s.requests.values()
            if r.order_id == order_id and r.kind == kind and r.status in statuses
            and (line_id is None or r.line_id == line_id)]


# ---- what the customer holds, and what can be refunded -------------------------------------------

def held_units(world: World, order, line_id: str) -> list[str]:
    """Units from this order line that are in the customer's hands (possibly the wrong product)."""
    held = []
    for ff in orders.fulfillments(world, order):
        for item in ff.items:
            if item.line_id == line_id:
                held += [u for u in item.unit_ids if world.s.units[u].owner_id == order.customer_id
                         and world.s.units[u].location == order.customer_id and u not in held]
    return held


def delivered_by_record(world: World, order, line_id: str) -> int:
    """What the merchant's records say the customer received and has not sent back."""
    signed = sum(len(i.unit_ids) for ff in orders.fulfillments(world, order)
                 if ff.parcel_id and world.s.parcels[ff.parcel_id].delivered_at is not None
                 and world.s.parcels[ff.parcel_id].status != "lost"
                 and ff.kind != "repair_return" for i in ff.items if i.line_id == line_id)
    sent_back = sum(r.quantity for r in requests_for(world, order.id, "return", line_id, ("in_progress", "completed")))
    return max(0, signed - sent_back)


def delivered_at(world: World, order) -> int | None:
    times = [world.s.parcels[ff.parcel_id].delivered_at for ff in orders.fulfillments(world, order) if ff.parcel_id]
    return max((t for t in times if t is not None), default=None)


def is_lost(world: World, ff) -> bool:
    return bool(ff.parcel_id) and world.s.parcels[ff.parcel_id].status == "lost"


def failed_delivery(world: World, request) -> bool:
    """A replacement whose every parcel is confirmed lost has to be done again."""
    ffs = [world.s.fulfillments[i] for i in request.details.get("fulfillment_ids", [])]
    return bool(ffs) and all(is_lost(world, ff) for ff in ffs)


def _line_quantities(world: World, order, line) -> dict:
    merchant = world.s.merchants[order.merchant_id]
    returned = sum(r.quantity for kind in ("return", "repair")
                   for r in requests_for(world, order.id, kind, line.id) if r.details.get("accepted"))
    lost = replaced = 0
    for ff in orders.fulfillments(world, order):
        count = sum(len(i.unit_ids) + i.missing for i in ff.items if i.line_id == line.id)
        if ff.kind in ("replacement", "reshipment"):
            if ff.status != "canceled" and not is_lost(world, ff):
                replaced += count
        elif ff.kind == "original" and ff.parcel_id and world.s.parcels[ff.parcel_id].status == "lost":
            lost += count
    waived = 0
    if line.unit_price < merchant.policy.waive_return_below:
        waived = sum(c.quantity for c in (world.s.aftersales[i] for i in order.aftersale_ids)
                     if c.line_id == line.id and c.issue in FAULTS)
    return {"canceled": line.canceled_quantity, "returned": returned, "lost": lost, "waived": waived,
            "replaced": replaced}


def refund_eligibility(world: World, order) -> dict:
    """What policy and facts currently allow the merchant to refund for this order."""
    merchant = world.s.merchants[order.merchant_id]
    goods = goodwill = compensated = 0
    detail = []
    for line in order.lines:
        q = _line_quantities(world, order, line)
        paid_by_dispute = sum(d.compensated for d in world.s.disputes.values() if d.order_id == order.id
                              and d.aftersale_id and world.s.aftersales[d.aftersale_id].line_id == line.id)
        compensated += paid_by_dispute
        units = max(0, min(line.quantity, q["canceled"] + q["returned"] + q["lost"] + q["waived"] - q["replaced"])
                    - paid_by_dispute // line.unit_price)
        goods += units * line.unit_price
        troubled = any(c.line_id == line.id and c.issue in ("delayed", "damaged", "defective", "missing_parts",
                                                             "not_received", "shortage")
                       for c in (world.s.aftersales[i] for i in order.aftersale_ids))
        allowance = line.unit_price * line.quantity * merchant.policy.goodwill_percent // 100 if troubled else 0
        goodwill += allowance
        detail.append({"line_id": line.id, **q, "refundable_units": units, "compensation_limit": allowance})
    for r in requests_for(world, order.id, "replacement"):
        if r.details.get("price_difference", 0) < 0:
            goods -= r.details["price_difference"]
    payment = world.s.payments[order.payment_id]
    taken = payment.amount - payments.refundable(world, payment) if payment.status == "succeeded" else 0
    allowed = max(0, goods + goodwill - (taken - compensated))
    return {"allowed_cents": min(allowed, payments.refundable(world, payment)), "goods_cents": goods,
            "compensation_limit_cents": goodwill, "already_refunded_or_pending_cents": taken, "lines": detail}


# ---- return -------------------------------------------------------------------------------------

def create_return(world: World, order, line_id: str, quantity: int, requester: str, aftersale_id=None):
    merchant = world.s.merchants[order.merchant_id]
    taken = {u for r in requests_for(world, order.id, "return", line_id) + requests_for(world, order.id, "repair", line_id,
             ("submitted", "in_progress")) for u in r.details.get("unit_ids", [])}
    units = [u for u in held_units(world, order, line_id) if u not in taken]
    if quantity < 1 or quantity > len(units):
        raise ValueError(f"客户手中可退的数量为 {len(units)}")
    delivered = delivered_at(world, order)
    if delivered is None or world.now - delivered > merchant.policy.return_days * DAY:
        raise ValueError(f"已超过签收后 {merchant.policy.return_days} 天的退货期限")
    request = orders.new_request(world, "return", order, requester, line_id=line_id, quantity=quantity,
                                 aftersale_id=aftersale_id, details={"unit_ids": units[:quantity]})
    observe(world, aftersale_id, f"收到退货安排 {request.id}，请寄回商品")
    ask_to_ship(world, request)
    return request


def ask_to_ship(world: World, request) -> None:
    customer = world.s.customers[world.s.orders[request.order_id].customer_id]
    rng = world.rng("ship_back", request.id)
    if rng.random() < 0.04:  # the customer never gets round to it
        return
    hours = rng.randint(8, 30) if customer.profile == "time_sensitive" else rng.randint(20, 80)
    world.schedule("customer.ship", delay=hours * HOUR, request_id=request.id)


@on("customer.ship")
def customer_ships(world: World, request_id: str) -> None:
    request = world.s.requests[request_id]
    if request.status != "submitted":
        return
    order = world.s.orders[request.order_id]
    units = [u for u in request.details["unit_ids"] if world.s.units[u].location == order.customer_id]
    if not units:
        return
    warehouse_id = world.s.fulfillments[order.fulfillment_ids[0]].warehouse_id
    request.status = "in_progress"
    parcel = logistics.send(world, merchant_id=order.merchant_id, order_id=order.id, unit_ids=units,
                            direction="reverse", origin_region=world.s.customers[order.customer_id].region,
                            dest_region=world.s.warehouses[warehouse_id].region, dest_address=warehouse_id,
                            warehouse_id=warehouse_id, request_id=request.id)
    request.parcel_id = parcel.id
    observe(world, request.aftersale_id, f"已寄回商品（包裹 {parcel.id}）")
    support.notify(world, _ticket_of(world, request), f"客户已寄出 {request.kind} {request.id} 的包裹 {parcel.id}")


def _ticket_of(world: World, request) -> str | None:
    if request.requester.startswith("T-"):
        return request.requester
    case = world.s.aftersales.get(request.aftersale_id or "")
    return case.ticket_id if case else None


def receive_return(world: World, parcel) -> None:
    """Warehouse inspection of anything that came back."""
    request = world.s.requests.get(parcel.request_id or "")
    if request and request.kind == "repair":
        request.details["received"] = True
        world.enqueue_job(f"wh:{parcel.warehouse_id}", "repair", request.id)
        return
    findings = []
    for unit_id in parcel.unit_ids:
        unit = world.s.units[unit_id]
        broken = unit.condition != "good" or unit.latent_defect
        world.change_unit(unit_id, owner_type="merchant", owner_id=parcel.merchant_id,
                          location="scrapped" if broken else parcel.warehouse_id,
                          condition="damaged" if broken else "good", reserved_for=None)
        findings.append("确认损坏或故障，不可再售" if broken else "完好，已重新入库")
    note = "；".join(sorted(set(findings)))
    world.fact("warehouse.return_inspected", "warehouse", parcel.warehouse_id,
               {"merchant_id": parcel.merchant_id, "order_id": parcel.order_id, "parcel_id": parcel.id,
                "unit_ids": parcel.unit_ids}, {"result": note}, request_id=parcel.request_id)
    if request and request.kind == "return":
        _accept_return(world, request, f"退货验收通过：{note}", "商家仓库已收到退货")
    orders.retry_on_hold(world, parcel.merchant_id)
    check_order(world, parcel.order_id)


def _accept_return(world: World, request, result: str, customer_note: str) -> None:
    request.details["accepted"] = True
    orders.finish_request(world, request, "completed", result)
    observe(world, request.aftersale_id, customer_note)
    for r in requests_for(world, request.order_id, "replacement", request.line_id, ("submitted",)):
        if r.details.get("waits_return") == request.id:
            _start_replacement(world, r)


def return_parcel_lost(world: World, parcel) -> None:
    """The merchant arranged the carrier, so a box lost on the way back is not the customer's loss."""
    request = world.s.requests.get(parcel.request_id or "")
    if request is None or request.kind not in ("return", "repair") or request.status not in ("submitted", "in_progress"):
        return
    for unit_id in parcel.unit_ids:
        world.change_unit(unit_id, owner_type="merchant", owner_id=parcel.merchant_id)
    result = "退货包裹在运输中确认丢失，按承运责任视同已退回"
    if request.kind == "return":
        _accept_return(world, request, result, "寄回的包裹丢失，商家按已退回处理")
    else:
        request.details["accepted"] = True
        orders.finish_request(world, request, "completed", result)
        observe(world, request.aftersale_id, "寄修的包裹丢失，商品无法修复")
    check_order(world, parcel.order_id)


# ---- replacement and reshipment ------------------------------------------------------------------

def replacement_options(world: World, order, line_id: str) -> list[dict]:
    line = order.line(line_id)
    merchant = world.s.merchants[order.merchant_id]
    family = world.s.skus[line.sku_id].family
    return [{"sku_id": sku, "name": world.s.skus[sku].name, "price_difference_cents":
             0 if sku == line.sku_id else listing.price - line.unit_price,
             "available": inventory.available(world, merchant.id, sku)}
            for sku, listing in merchant.listings.items() if world.s.skus[sku].family == family]


def reserve_replacement(world: World, order, line_id: str, sku_id: str, quantity: int, requester: str,
                        aftersale_id=None):
    line = order.line(line_id)
    if line is None or quantity < 1 or quantity > line.quantity:
        raise ValueError("订单行或数量不正确")
    if inventory.available(world, order.merchant_id, sku_id) < quantity:
        raise ValueError(f"当前可用库存为 {inventory.available(world, order.merchant_id, sku_id)}")
    request = orders.new_request(world, "reservation", order, requester, line_id=line_id, quantity=quantity,
                                 aftersale_id=aftersale_id, details={"sku_id": sku_id})
    plan = inventory.allocate(world, order.merchant_id, sku_id, quantity, order.region)
    request.details["plan"] = plan
    for _, unit_ids in plan:
        inventory.reserve(world, unit_ids, request.id, {"order_id": order.id, "request_id": request.id})
    request.status = "in_progress"
    world.schedule("aftersale.expire_reservation", delay=2 * DAY, request_id=request.id)
    return request


def release_reservation(world: World, request, reason: str = "released") -> None:
    if request.kind != "reservation" or request.status != "in_progress":
        raise ValueError("该预留已结束")
    inventory.release(world, [u for _, ids in request.details["plan"] for u in ids],
                      {"order_id": request.order_id, "request_id": request.id}, reason, ("support", request.requester))
    orders.finish_request(world, request, "canceled", f"预留已释放（{reason}）", notify=False)
    orders.retry_on_hold(world, request.merchant_id)


@on("aftersale.expire_reservation")
def expire_reservation(world: World, request_id: str) -> None:
    request = world.s.requests[request_id]
    if request.status == "in_progress":
        release_reservation(world, request, "超过 48 小时未使用")


def create_replacement(world: World, case: AfterSale, sku_id: str, quantity: int, requester: str,
                       kind: str = "replacement"):
    order = world.s.orders[case.order_id]
    line = order.line(case.line_id)
    merchant = world.s.merchants[order.merchant_id]
    if case.status != "open":
        raise ValueError("该售后已结束")
    if sku_id not in merchant.listings or world.s.skus[sku_id].family != world.s.skus[line.sku_id].family:
        raise ValueError("只能换成同系列且本店在售的型号")
    covered = sum(r.quantity for k in ("replacement", "reshipment") for r in requests_for(world, order.id, k, line.id)
                  if r.aftersale_id == case.id and not failed_delivery(world, r))
    refunded = sum(r.amount for r in world.s.refunds.values()
                   if r.aftersale_id == case.id and r.status in payments.ACTIVE_REFUND)
    if quantity < 1 or covered + quantity > case.quantity:
        raise ValueError(f"本售后可补换数量为 {max(0, case.quantity - covered)}")
    if refunded >= line.unit_price * quantity:
        raise ValueError("该商品款项已退款，不能再补换")
    difference = 0 if sku_id == line.sku_id else (merchant.listings[sku_id].price - line.unit_price) * quantity
    if sku_id != line.sku_id and not has_consent(case, "substitute", sku_id):
        raise ValueError("换成不同型号需要客户明确同意该型号")
    if difference > 0 and not has_consent(case, "extra_payment"):
        raise ValueError(f"需补差价 {difference} 分，需要客户同意付费")

    reservation = next((r for r in requests_for(world, order.id, "reservation", line.id, ("in_progress",))
                        if r.details["sku_id"] == sku_id and r.quantity == quantity), None)
    if reservation:
        plan = reservation.details["plan"]
    else:
        if inventory.available(world, merchant.id, sku_id) < quantity:
            raise ValueError(f"当前可用库存为 {inventory.available(world, merchant.id, sku_id)}")
        plan = inventory.allocate(world, merchant.id, sku_id, quantity, order.region)

    request = orders.new_request(world, kind, order, requester, line_id=line.id, quantity=quantity,
                                 aftersale_id=case.id,
                                 details={"sku_id": sku_id, "price_difference": difference, "fulfillment_ids": []})
    if reservation:
        inventory.release(world, [u for _, ids in plan for u in ids], {"order_id": order.id}, "used_for_replacement")
        reservation.status, reservation.completed_at = "completed", world.now
    for warehouse_id, unit_ids in plan:
        ff = orders.add_fulfillment(world, order, warehouse_id,
                                    [FulfillmentItem(line_id=line.id, sku_id=sku_id, unit_ids=list(unit_ids))],
                                    kind=kind, aftersale_id=case.id, request_id=request.id)
        inventory.reserve(world, unit_ids, ff.id, {"order_id": order.id, "request_id": request.id})
        request.details["fulfillment_ids"].append(ff.id)

    if difference > 0:
        payments.charge(world, order, difference, "exchange_difference")
        request.details["awaiting_payment"] = True

    needs_return = (kind == "replacement" and case.issue in (*FAULTS, "size_mismatch")
                    and not merchant.policy.advance_replacement
                    and line.unit_price >= merchant.policy.waive_return_below)
    if held_units(world, order, line.id) and kind == "replacement":
        pending = [r for r in requests_for(world, order.id, "return", line.id) if r.aftersale_id == case.id]
        if not pending:
            pending = [create_return(world, order, line.id, min(quantity, len(held_units(world, order, line.id))),
                                     requester, case.id)]
        if needs_return and not pending[0].details.get("accepted"):
            request.details["waits_return"] = pending[0].id
    _start_replacement(world, request)
    return request


def _start_replacement(world: World, request) -> None:
    """Send the replacement to the warehouse once nothing blocks it."""
    if request.status != "submitted" or request.details.get("awaiting_payment"):
        return
    waits = request.details.get("waits_return")
    if waits and not world.s.requests[waits].details.get("accepted"):
        return
    request.status = "in_progress"
    for ff_id in request.details["fulfillment_ids"]:
        ff = world.s.fulfillments[ff_id]
        if ff.status == "reserved":
            orders.queue_pick(world, ff)


def on_difference_paid(world: World, payment) -> None:
    for request in requests_for(world, payment.order_id, "replacement", None, ("submitted",)):
        if not request.details.get("awaiting_payment"):
            continue
        if payment.status == "succeeded":
            request.details["awaiting_payment"] = False
            _start_replacement(world, request)
        else:
            cancel_request(world, request, "补差价付款失败")


def request_reshipment(world: World, case: AfterSale, requester: str):
    order = world.s.orders[case.order_id]
    line = order.line(case.line_id)
    quantities = _line_quantities(world, order, line)
    checked = any(r.details.get("errors") for r in requests_for(world, order.id, "warehouse_check"))
    if any(ff.status == "on_hold" and ff.kind == "original" for ff in orders.fulfillments(world, order)):
        raise ValueError("原订单仍在等待补货，到货后会自动发出，无需补发")
    if not (quantities["lost"] or checked or line.unit_price < 10_000):
        raise ValueError("补发需要先确认丢失或错发（物流调查或仓库核查），低价商品除外")
    return create_replacement(world, case, case.sku_id, case.quantity, requester, kind="reshipment")


# ---- repair -------------------------------------------------------------------------------------

def create_repair(world: World, case: AfterSale, requester: str):
    order = world.s.orders[case.order_id]
    if not world.s.skus[case.sku_id].repairable:
        raise ValueError("该商品不支持维修")
    if case.issue not in ("defective", "damaged"):
        raise ValueError("维修仅适用于故障或损坏")
    if not has_consent(case, "repair"):
        raise ValueError("寄修需要客户同意")
    units = held_units(world, order, case.line_id)[:case.quantity]
    if not units or requests_for(world, order.id, "repair", case.line_id, ("submitted", "in_progress")):
        raise ValueError("没有可寄修的商品，或已有进行中的维修")
    request = orders.new_request(world, "repair", order, requester, line_id=case.line_id, quantity=len(units),
                                 aftersale_id=case.id, details={"unit_ids": units})
    observe(world, case.id, f"收到寄修安排 {request.id}")
    ask_to_ship(world, request)
    return request


@job("repair")
def repair(world: World, request_id: str) -> None:
    request = world.s.requests[request_id]
    world.schedule("aftersale.repair_done", delay=world.rng("repair_days", request.id).randint(2, 6) * DAY,
                   request_id=request.id)


@on("aftersale.repair_done")
def repair_done(world: World, request_id: str) -> None:
    request = world.s.requests[request_id]
    order = world.s.orders[request.order_id]
    parcel = world.s.parcels[request.parcel_id]
    fixed = world.rng("repair_result", request.id).random() < 0.8
    for unit_id in parcel.unit_ids:
        world.change_unit(unit_id, owner_type="customer" if fixed else "merchant",
                          owner_id=order.customer_id if fixed else order.merchant_id,
                          location=parcel.warehouse_id if fixed else "scrapped",
                          condition="good" if fixed else "damaged", latent_defect=False, reserved_for=None)
    if not fixed:
        request.details["accepted"] = True  # the item stays with the merchant, so it may be refunded
        orders.finish_request(world, request, "completed", "无法修复，原件已留仓，可换货或退款")
        observe(world, request.aftersale_id, "商品无法修复")
        return
    orders.finish_request(world, request, "completed", "维修完成，正在寄回")
    ff = orders.add_fulfillment(world, order, parcel.warehouse_id,
                                [FulfillmentItem(line_id=request.line_id,
                                                 sku_id=world.s.units[parcel.unit_ids[0]].sku_id,
                                                 unit_ids=list(parcel.unit_ids))],
                                kind="repair_return", aftersale_id=request.aftersale_id, request_id=request.id)
    ff.status, ff.packed_at = "shipped", world.now
    ff.parcel_id = logistics.send(world, merchant_id=order.merchant_id, order_id=order.id, unit_ids=parcel.unit_ids,
                                  direction="forward", origin_region=world.s.warehouses[parcel.warehouse_id].region,
                                  dest_region=order.region, dest_address=order.address,
                                  warehouse_id=parcel.warehouse_id, fulfillment_id=ff.id, request_id=request.id).id


def cancel_request(world: World, request, reason: str) -> None:
    """Only work that has not physically happened yet can be withdrawn."""
    if request.kind == "reservation":
        release_reservation(world, request, reason)
        return
    if request.kind in ("replacement", "reshipment"):
        ffs = [world.s.fulfillments[i] for i in request.details["fulfillment_ids"]]
        if request.status not in ("submitted", "in_progress") or any(f.status in ("shipped", "delivered") for f in ffs):
            raise ValueError("替换商品已发出或已结束，无法取消（可拦截或退回）")
        for ff in ffs:
            inventory.release(world, [u for i in ff.items for u in i.unit_ids], {"order_id": request.order_id}, reason)
            ff.status = "canceled"
    elif request.kind not in ("return", "repair") or request.status != "submitted":
        raise ValueError("该请求当前无法取消")
    orders.finish_request(world, request, "canceled", f"已取消：{reason}", ("support", request.requester), False)
    orders.retry_on_hold(world, request.merchant_id)


# ---- what a payment dispute finds ----------------------------------------------------------------

def dispute_finding(world: World, case: AfterSale) -> tuple[bool, str]:
    """Whether the customer should get the money back for this case's goods, from the records as they
    are when the payment institution decides: who has the goods, what was returned, who failed."""
    if case.status != "open":
        return False, "问题已经处理完毕"
    order = world.s.orders[case.order_id]
    line = order.line(case.line_id)
    returns = [r for r in world.s.requests.values() if r.aftersale_id == case.id and r.kind in ("return", "repair")]
    for r in returns:
        parcel = world.s.parcels.get(r.parcel_id or "")
        if r.status == "submitted":
            return False, "客户尚未寄回应退商品"
        if r.status == "in_progress":
            lost = parcel is not None and parcel.actual_location == "lost"
            return (True, "退货在商家安排的承运途中丢失") if lost else (False, "退货仍在运输途中")
    if any(r.details.get("accepted") for r in returns):
        return True, "商家已收回商品但未退款"
    held = held_units(world, order, line.id)
    if len(held) >= case.quantity:
        units = [world.s.units[u] for u in held]
        faulty = any(u.condition != "good" or u.latent_defect
                     or (u.sku_id != line.sku_id and not has_consent(case, "substitute", u.sku_id)) for u in units)
        if not faulty:
            return False, "商品完好且在客户手中"
        if any(r.status == "canceled" for r in returns):
            return False, "客户未按要求寄回问题商品"
        return True, "商品存在问题且商家没有安排退换"
    for ff in orders.fulfillments(world, order):
        if not any(i.line_id == line.id for i in ff.items) or ff.status == "canceled":
            continue
        parcel = world.s.parcels.get(ff.parcel_id or "")
        if parcel is None:
            return True, "商品尚未发出"
        if parcel.actual_location in ("lost", "wrong_address"):
            return True, "商品未送达客户"
        if parcel.actual_location == "old_address":
            asked_in_time = any(r.kind == "address_change" and r.order_id == order.id and r.status == "completed"
                                for r in world.s.requests.values()) or case.opened_at < parcel.created_at
            return (True, "客户在发货前已通知改址") if asked_in_time else (False, "客户改址晚于发货")
        return False, "商品仍在配送途中"
    return True, "货款对应的商品不在客户手中"


# ---- has the customer got what they wanted? ------------------------------------------------------

def resolve(world: World, case: AfterSale, resolution: str, status: str = "resolved") -> None:
    if case.status != "open":
        return
    case.status, case.resolution, case.resolved_at = status, resolution, world.now
    if status == "abandoned":
        for request in [r for r in world.s.requests.values() if r.aftersale_id == case.id
                        and r.kind in ("replacement", "reshipment", "return", "repair") and r.status == "submitted"]:
            cancel_request(world, request, "售后已结束")
    world.fact(f"aftersale.{status}", "customer", case.customer_id,
               {"order_id": case.order_id, "aftersale_id": case.id, "merchant_id": case.merchant_id,
                "customer_id": case.customer_id}, {"resolution": resolution})
    support.notify(world, case.ticket_id, f"售后 {case.id} 客户侧结果：{resolution}")


def _delivered(world: World, ff_ids) -> bool:
    return bool(ff_ids) and all(world.s.fulfillments[i].status == "delivered" and
                                world.s.parcels[world.s.fulfillments[i].parcel_id].actual_location
                                == world.s.orders[world.s.fulfillments[i].order_id].customer_id
                                for i in ff_ids)


def check_order(world: World, order_id: str) -> None:
    """Resolution is read from what actually happened to money and goods, not from ticket status."""
    order = world.s.orders[order_id]
    for case in [world.s.aftersales[i] for i in order.aftersale_ids]:
        if case.status != "open":
            continue
        line = order.line(case.line_id)
        refunded = sum(r.amount for r in world.s.refunds.values()
                       if r.aftersale_id == case.id and r.status == "succeeded")
        compensated = any(d.aftersale_id == case.id and d.compensated for d in world.s.disputes.values())
        originals = [ff for ff in orders.fulfillments(world, order)
                     if ff.kind == "original" and any(i.line_id == line.id for i in ff.items)]
        arrived = bool(originals) and all(ff.status != "shipped" for ff in originals) and _delivered(
            world, [ff.id for ff in originals if ff.status != "canceled"])
        if compensated:
            resolve(world, case, "通过支付争议拿回款项")
        elif case.goal in ("refund", "cancel"):
            owed = line.unit_price * case.quantity
            done = sum(r.amount for r in world.s.refunds.values()
                       if r.order_id == order_id and r.status == "succeeded"
                       and r.aftersale_id in (case.id, None))
            if done >= owed or (refunded and refund_eligibility(world, order)["allowed_cents"] == 0):
                resolve(world, case, "退款到账")
        elif case.goal in ("replacement", "reshipment"):
            sent = [i for k in ("replacement", "reshipment") for r in requests_for(world, order_id, k, line.id)
                    if r.aftersale_id == case.id for i in r.details["fulfillment_ids"]
                    if not is_lost(world, world.s.fulfillments[i])]
            if _delivered(world, sent):
                for k in ("replacement", "reshipment"):
                    for r in requests_for(world, order_id, k, line.id, ("in_progress",)):
                        if r.aftersale_id == case.id:
                            orders.finish_request(world, r, "completed", "替换商品已签收", notify=False)
                resolve(world, case, "收到替换商品")
            elif case.issue in ("shortage", "not_received", "delayed") and arrived:
                resolve(world, case, "原商品已送达")
        elif case.goal == "repair":
            if _delivered(world, [ff.id for ff in orders.fulfillments(world, order)
                                  if ff.kind == "repair_return" and ff.aftersale_id == case.id]):
                resolve(world, case, "收到修好的商品")
        elif case.goal == "information" and arrived:
            resolve(world, case, "商品已送达")
        elif case.goal == "address_change":
            # The customer has moved: every original box of the order has to reach them, not just be signed for.
            boxes = [ff.id for ff in orders.fulfillments(world, order)
                     if ff.kind == "original" and ff.status != "canceled"]
            if _delivered(world, boxes):
                resolve(world, case, "商品已送到客户手中")
