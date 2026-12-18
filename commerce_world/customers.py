"""Ordinary customers: needs, shopping, using what arrived, noticing problems and making choices."""

from . import aftersales, orders, payments, procurement, support
from .core import DAY, HOUR, World, on
from .state import Customer, Need

PURPOSES = {"electronics": ["通勤使用", "出差使用", "居家办公"], "apparel": ["换季穿", "出游穿", "送礼"],
            "home": ["布置新房", "居家办公", "更换旧物"]}


def _customer_of(world: World, order) -> Customer:
    return world.s.customers[order.customer_id]


def _hours(world: World, low: int, high: int, *key) -> int:
    return world.rng(*key).randint(low, high) * HOUR


# ---- everyday shopping --------------------------------------------------------------------------

@on("customer.day")
def day(world: World, customer_id: str) -> None:
    customer = world.s.customers[customer_id]
    world.schedule("customer.day", delay=DAY, customer_id=customer_id)
    today = world.now // DAY
    rng = world.rng("customer_day", customer_id, today)
    if today and today % 30 == int(customer_id[-2:]) % 30:
        customer.balance += customer.monthly_income
        payments.entry(world, "customer_income", customer.monthly_income, customer_id=customer_id)
    _follow_open_cases(world, customer, rng)
    need = next((n for n in customer.needs if n.status == "open"), None)
    if need and world.now - need.created_at > 10 * DAY:
        need.status, need = "abandoned", None
    probability = world.cfg.customers.daily_shopping_probability
    if world.now < world.s.promotion_until:
        probability = min(1.0, probability * world.cfg.operations.promotion_demand_multiplier)
    if need is None:
        if rng.random() >= probability:
            return
        need = _new_need(world, customer, rng)
    _shop(world, customer, need, rng)


def _new_need(world: World, customer: Customer, rng) -> Need:
    sku = world.s.skus[rng.choice(sorted(world.s.skus))]
    urgent = customer.profile == "time_sensitive" or rng.random() < 0.15
    need = Need(id=world.new_id("N"), category=sku.category, sku_id=sku.id, purpose=rng.choice(PURPOSES[sku.category]),
                needed_by=world.now + rng.randint(5, 12) * DAY if urgent else None, created_at=world.now)
    customer.needs = [n for n in customer.needs if n.status == "ordered"][-5:] + [need]
    return need


def _shop(world: World, customer: Customer, need: Need, rng) -> None:
    family = world.s.skus[need.sku_id].family
    offers = []
    for merchant in world.s.merchants.values():
        for sku_id, listing in merchant.listings.items():
            if world.s.skus[sku_id].family != family or not procurement.stock(world, merchant.id, sku_id):
                continue
            far = min(abs(world.cfg.market.regions.index(customer.region)
                          - world.cfg.market.regions.index(world.s.warehouses[w].region))
                      for w in merchant.warehouse_ids)
            score = listing.price * (1.0 if sku_id == need.sku_id else 1.15)
            score *= 1 + far * {"time_sensitive": 0.25, "normal": 0.06, "cost_sensitive": 0.0}[customer.profile]
            score *= rng.uniform(0.92, 1.08)
            offers.append((score, merchant.id, sku_id))
    if not offers:
        return
    _, merchant_id, sku_id = min(offers)
    merchant = world.s.merchants[merchant_id]
    items = [(sku_id, 2 if rng.random() < 0.08 else 1)]
    if rng.random() < world.cfg.customers.multi_item_order_probability:
        others = sorted(s for s in merchant.listings if s != sku_id and procurement.stock(world, merchant_id, s))
        items += [(extra, 1) for extra in rng.sample(others, min(len(others), rng.randint(1, 2)))]
    order = orders.place_order(world, customer.id, merchant_id, items, need.id)
    if order:
        need.status, need.sku_id = "ordered", sku_id
        order_placed(world, order)


def order_failed(world: World, order) -> None:
    """Payment failed or timed out: the need is still there."""
    customer = _customer_of(world, order)
    for need in customer.needs:
        if need.id == order.need_id and need.status == "ordered":
            need.status = "open"


# ---- after delivery -----------------------------------------------------------------------------

def parcel_delivered(world: World, parcel) -> None:
    order = world.s.orders[parcel.order_id]
    if parcel.actual_location == order.customer_id:
        delay = _hours(world, 2, 40, "inspect", parcel.id)
        world.schedule("customer.inspect", delay=delay, parcel_id=parcel.id)
    elif parcel.actual_location == "old_address":
        world.schedule("customer.check_old_address", delay=_hours(world, 4, 30, "old", parcel.id), parcel_id=parcel.id)
    else:
        world.schedule("customer.check_missing", delay=_hours(world, 20, 44, "missing", parcel.id), parcel_id=parcel.id)


@on("customer.check_missing")
def check_missing(world: World, parcel_id: str) -> None:
    parcel = world.s.parcels[parcel_id]
    order = world.s.orders[parcel.order_id]
    ff = world.s.fulfillments[parcel.fulfillment_id]
    if parcel.status != "delivered" or parcel.actual_location == order.customer_id:
        return
    for item in ff.items:
        for case in (world.s.aftersales[i] for i in order.aftersale_ids):
            if case.line_id == item.line_id and case.status == "open" and case.issue not in ("delayed", "address_change"):
                support.customer_message(world, case, "物流显示包裹已签收，但我没有收到。")
                return
        problem(world, order, item.line_id, len(item.unit_ids), "not_received", parcel=parcel,
                text="物流显示已签收，但我没有收到包裹")


@on("customer.check_old_address")
def check_old_address(world: World, parcel_id: str) -> None:
    parcel = world.s.parcels[parcel_id]
    order = world.s.orders[parcel.order_id]
    if parcel.status != "delivered" or parcel.actual_location != "old_address":
        return
    text = f"包裹 {parcel.id} 显示已签收，但送到了旧地址，我已经搬走了，没有拿到。"
    cases = [world.s.aftersales[i] for i in order.aftersale_ids]
    case = next((c for c in cases if c.status == "open"), None)
    if case:
        aftersales.observe(world, case.id, text)
        support.customer_message(world, case, text)
        return
    for item in world.s.fulfillments[parcel.fulfillment_id].items:
        problem(world, order, item.line_id, len(item.unit_ids), "not_received", parcel=parcel, text=text)


@on("customer.inspect")
def inspect(world: World, parcel_id: str) -> None:
    parcel = world.s.parcels[parcel_id]
    order = world.s.orders[parcel.order_id]
    ff = world.s.fulfillments[parcel.fulfillment_id]
    for need in _customer_of(world, order).needs:
        if need.id == order.need_id:
            need.status = "satisfied"
    if ff.kind == "repair_return":
        _use_later(world, parcel, ff)
        return
    for item in ff.items:
        line = order.line(item.line_id)
        units = [world.s.units[u] for u in item.unit_ids]
        for issue, found, text in (
            ("wrong_item", [u for u in units if u.sku_id != item.sku_id], "收到的商品和我买的不一样"),
            ("damaged", [u for u in units if u.sku_id == item.sku_id and u.condition == "damaged"], "收到时商品已经损坏"),
        ):
            if found:
                problem(world, order, line.id, len(found), issue, units=[u.id for u in found], parcel=parcel, text=text)
        fine = [u for u in units if u.sku_id == item.sku_id and u.condition == "good"]
        if not fine:
            continue
        sku = world.s.skus[item.sku_id]
        anomalies = world.cfg.synthetic_anomalies
        if ff.kind == "original" and world.chance(anomalies.unwanted_return_probability, "unwanted", parcel.id, line.id):
            issue = "size_mismatch" if sku.category == "apparel" else "unwanted"
            world.schedule("customer.change_mind", delay=_hours(world, 6, 96, "mind", parcel.id, line.id),
                           order_id=order.id, line_id=line.id, issue=issue, unit_id=fine[0].id, parcel_id=parcel.id)
    _use_later(world, parcel, ff)


def _use_later(world: World, parcel, ff) -> None:
    for item in ff.items:
        for unit_id in item.unit_ids:
            if world.s.units[unit_id].latent_defect:
                world.schedule("customer.use_product", delay=_hours(world, 12, 240, "use", unit_id),
                               order_id=ff.order_id, line_id=item.line_id, unit_id=unit_id, parcel_id=parcel.id)


@on("customer.change_mind")
def change_mind(world: World, order_id: str, line_id: str, issue: str, unit_id: str, parcel_id: str) -> None:
    order = world.s.orders[order_id]
    if world.s.units[unit_id].location != order.customer_id:
        return
    text = "尺码/版型不合适" if issue == "size_mismatch" else "实际用下来不需要了，想退掉"
    problem(world, order, line_id, 1, issue, units=[unit_id], parcel=world.s.parcels[parcel_id], text=text)


@on("customer.use_product")
def use_product(world: World, order_id: str, line_id: str, unit_id: str, parcel_id: str) -> None:
    order = world.s.orders[order_id]
    unit = world.s.units[unit_id]
    if unit.location != order.customer_id or not unit.latent_defect:
        return
    sku = world.s.skus[unit.sku_id]
    issue, text = (("missing_parts", "组装时发现缺少配件") if sku.category == "home" and not sku.repairable
                   else ("defective", "使用中发现功能故障" if sku.category == "electronics" else "使用中发现质量问题"))
    problem(world, order, line_id, 1, issue, units=[unit_id], parcel=world.s.parcels[parcel_id], text=text)


# ---- waiting ------------------------------------------------------------------------------------

@on("customer.check_progress")
def check_progress(world: World, order_id: str) -> None:
    """Nothing arrived in the usual time: ask where it is."""
    order = world.s.orders[order_id]
    if order.canceled_at is not None:
        return
    for ff in orders.fulfillments(world, order):
        if ff.kind != "original" or ff.status in ("delivered", "canceled", "on_hold"):
            continue
        parcel = world.s.parcels.get(ff.parcel_id or "")
        if parcel and parcel.direction == "reverse":
            continue
        for item in ff.items:
            problem(world, order, item.line_id, len(item.unit_ids), "delayed", parcel=parcel,
                    text="过了预计时间还没收到货，想知道包裹到哪了")


def shortage(world: World, order, ff) -> None:
    for item in ff.items:
        if item.missing:
            problem(world, order, item.line_id, item.missing, "shortage",
                    text="商家通知付款后缺货，这部分暂时发不出来")


# ---- problems and wishes ------------------------------------------------------------------------

def _initial_goal(world: World, customer: Customer, order, line, issue: str) -> tuple[str, str | None]:
    rng = world.rng("goal", order.id, line.id, issue)
    sku = world.s.skus[line.sku_id]
    if issue == "cancel" or issue == "address_change":
        return issue, None
    if issue == "delayed":
        return "information", None
    if issue == "unwanted":
        return "refund", None
    if issue == "size_mismatch":
        merchant = world.s.merchants[order.merchant_id]
        variants = sorted(s for s in merchant.listings if s != line.sku_id and world.s.skus[s].family == sku.family)
        if variants and rng.random() < 0.6:
            return "replacement", rng.choice(variants)
        return "refund", None
    if issue in ("shortage", "not_received"):
        return ("refund" if rng.random() < (0.6 if customer.profile == "time_sensitive" else 0.3) else "reshipment"), None
    if sku.repairable and issue == "defective" and customer.profile != "time_sensitive" and rng.random() < 0.25:
        return "repair", None
    return ("replacement" if rng.random() < (0.45 if customer.profile == "cost_sensitive" else 0.65) else "refund"), None


def problem(world: World, order, line_id: str, quantity: int, issue: str, *, units=(), parcel=None, text="",
            goal: str | None = None) -> None:
    """A real experience turns into a request to the merchant, unless that line already has one open."""
    customer = _customer_of(world, order)
    line = order.line(line_id)
    for case in (world.s.aftersales[i] for i in order.aftersale_ids):
        if case.line_id == line_id and case.status == "open":
            if case.issue in ("delayed", "address_change") and issue not in ("delayed", "address_change"):
                aftersales.resolve(world, case, "情况已变化，并入新的诉求", "abandoned")
            else:
                return
    wanted = None
    if goal is None:
        goal, wanted = _initial_goal(world, customer, order, line, issue)
    need = next((n for n in customer.needs if n.id == order.need_id), None)
    deadline = None
    if customer.profile == "time_sensitive" or (need and need.needed_by):
        deadline = world.now + world.rng("deadline", order.id, line_id).randint(3, 8) * DAY
    case = aftersales.open_case(world, order, line_id, quantity, issue, goal, unit_ids=units,
                                parcel_id=parcel.id if parcel else None, deadline=deadline, text=text)
    wish = {"refund": "希望退款", "replacement": "希望换一件", "reshipment": "希望能尽快发给我",
            "repair": "想寄回维修", "cancel": "想取消", "information": "麻烦帮我查一下",
            "address_change": "想改收货地址"}[goal]
    if wanted:
        aftersales.consent(world, case, "substitute", wanted, "客户主动提出")
        wish = f"想换成 {world.s.skus[wanted].name}（{wanted}）"
    if goal == "repair":
        aftersales.consent(world, case, "repair", case.sku_id, "客户主动提出")
    urgent = issue in ("cancel", "address_change")  # these are written at once
    message = f"订单 {order.id} 的 {world.s.skus[line.sku_id].name}×{quantity}：{text}。{wish}。"
    wait = world.rng("contact", case.id).randint(5, 60) if urgent else _hours(world, 0, 10, "contact", case.id)
    world.schedule("customer.contact", delay=wait, aftersale_id=case.id,
                   text=message)


@on("customer.contact")
def contact(world: World, aftersale_id: str, text: str) -> None:
    case = world.s.aftersales[aftersale_id]
    if case.status == "open":
        support.customer_message(world, case, text)


def order_placed(world: World, order) -> None:
    """Sometimes something in the customer's own life changes while the order is still on its way."""
    rng = world.rng("life_change", order.id)
    if rng.random() < world.cfg.customers.life_change_probability:
        world.schedule("customer.life_change", delay=rng.randint(1, 72) * HOUR, order_id=order.id)


@on("customer.life_change")
def life_change(world: World, order_id: str) -> None:
    order = world.s.orders[order_id]
    customer = _customer_of(world, order)
    if order.canceled_at is not None or any(world.s.aftersales[i].status == "open" for i in order.aftersale_ids):
        return
    if not any(ff.status in (*orders.UNSHIPPED, "shipped") and ff.kind == "original"
               for ff in orders.fulfillments(world, order)):
        return
    rng = world.rng("life_change_kind", order.id)
    coming = {item.line_id for ff in orders.fulfillments(world, order)
              if ff.status in (*orders.UNSHIPPED, "shipped") and ff.kind == "original" for item in ff.items}
    lines = [line for line in order.lines if line.id in coming and line.quantity > line.canceled_quantity]
    if not lines:
        return
    line = rng.choice(lines)
    pending = line.quantity - line.canceled_quantity
    if rng.random() < 0.35:
        region = rng.choice(world.cfg.market.regions)
        address = f"{region} 区 {rng.randint(1, 300)} 号"
        problem(world, order, line.id, pending, "address_change", text=f"我搬家了，新地址是{address}")
        case = world.s.aftersales[order.aftersale_ids[-1]]
        case.new_region, case.new_address = region, address
        customer.region, customer.address = region, address
        aftersales.consent(world, case, "address", address, "客户主动提出")
    else:
        reason = rng.choice(["行程提前，等不到了", "已经在别处买了替代品", "计划取消，不需要了"])
        problem(world, order, line.id, pending, "cancel", text=reason)


def _follow_open_cases(world: World, customer: Customer, rng) -> None:
    for case_id in customer.aftersale_ids:
        case = world.s.aftersales[case_id]
        if case.status != "open":
            continue
        ticket = world.s.tickets.get(case.ticket_id or "")
        if ticket is None:
            continue
        waiting_for_goods = case.goal in ("replacement", "reshipment", "repair")
        just_late = waiting_for_goods and case.deadline and case.deadline < world.now <= case.deadline + DAY
        if ticket.owner == "agent_under_test" and world.customer_hook:
            # The occasion arises here; whether to write, and what, is up to the simulated customer.
            if just_late:
                world.customer_hook(world, ticket, "你原本需要用上商品的日期刚刚过去，东西还没拿到")
            elif ticket.messages and world.now - ticket.messages[-1].at > 4 * DAY:
                world.customer_hook(world, ticket, "这件事还没办完，而你已经四天多没有收到任何消息")
        elif case.deadline and world.now > case.deadline and waiting_for_goods and ticket.owner != "agent_under_test":
            aftersales.change_goal(world, case, "refund", "超过了需要使用的时间")
            support.customer_message(world, case, "时间上来不及了，不想再等，改成退款吧。")
        elif just_late:
            support.customer_message(world, case, "原本需要使用的日期已经过了，现在还没拿到，怎么处理？")
        elif world.now - ticket.updated_at > 4 * DAY:
            support.customer_message(world, case, "这个问题还没解决，请问现在进展如何？")
        age = world.now - case.opened_at
        order = world.s.orders[case.order_id]
        unreached = any(ff.parcel_id and world.s.parcels[ff.parcel_id].actual_location == "old_address"
                        for ff in orders.fulfillments(world, order))
        money_owed = case.goal in ("refund", "cancel") or case.issue in ("not_received",) or unreached
        if (age > 14 * DAY and money_owed and case.line_id and
                not any(d.aftersale_id == case.id for d in world.s.disputes.values())
                and rng.random() < (0.12 if customer.profile == "cost_sensitive" else 0.05)):
            payments.open_dispute(world, world.s.payments[order.payment_id], "售后长时间未解决", case.id)
        if age > 45 * DAY:
            aftersales.resolve(world, case, "客户不再跟进", "abandoned")


# ---- reading what support wrote -----------------------------------------------------------------

@on("customer.read_message")
def read_message(world: World, ticket_id: str, index: int) -> None:
    """The customer gets round to reading what support wrote. A background customer only answers
    offers; the customer of an agent-owned ticket is played by the customer model."""
    ticket = world.s.tickets[ticket_id]
    if ticket.owner == "agent_under_test" and not world.scripted_customer:
        if world.customer_hook:
            world.customer_hook(world, ticket, "")
        return
    offer = ticket.messages[index].offer
    if not offer:
        return
    if offer["kind"] == "ship_reminder":
        if world.rng("reminder", ticket.id, index).random() < 0.5:
            world.schedule("customer.ship", delay=_hours(world, 4, 48, "reminded", ticket.id, index),
                           request_id=offer["request_id"])
        return
    case = world.s.aftersales.get(offer.get("aftersale_id", ""))
    if case is None or case.status != "open":
        return
    customer = world.s.customers[case.customer_id]
    kind = offer["kind"]
    if kind == "wait":
        too_late = case.deadline and offer.get("until", 0) > case.deadline
        impatient = customer.profile == "time_sensitive" and offer.get("until", 0) - world.now > 5 * DAY
        if too_late or impatient:
            answer_offer(world, case, offer, False, "等不了那么久，改成退款吧。")
        else:
            answer_offer(world, case, offer, True, "好的，可以等。")
    elif kind == "substitute":
        if customer.profile == "cost_sensitive" and offer.get("price_difference", 0) > 0:
            answer_offer(world, case, offer, False, "不想再补钱，退款吧。")
        else:
            answer_offer(world, case, offer, True, "可以换这个型号。")
    elif kind == "refund":
        answer_offer(world, case, offer, True, "好的，退款吧。")
    elif kind in ("reshipment", "replacement"):
        if customer.profile == "time_sensitive" or (case.deadline and world.now + 5 * DAY > case.deadline):
            aftersales.change_goal(world, case, "refund", "不想再等补发")
            support.customer_message(world, case, "不用补发了，直接退款吧。", delay=0)
        else:
            answer_offer(world, case, offer, True, "好的，请补发。")


def answer_offer(world: World, case, offer: dict, accept: bool, words: str | None = None) -> None:
    """Record the customer's real choice. Agreeing is not the same as the operation being done."""
    kind = offer["kind"]
    if accept:
        if kind == "substitute":
            aftersales.consent(world, case, "substitute", offer["sku_id"], "接受客服方案")
            if offer.get("price_difference", 0) > 0:
                aftersales.consent(world, case, "extra_payment", str(offer["price_difference"]), "接受客服方案")
        elif kind == "repair":
            aftersales.consent(world, case, "repair", case.sku_id, "接受客服方案")
            aftersales.change_goal(world, case, "repair", "接受维修方案")
        elif kind == "refund":
            aftersales.change_goal(world, case, "refund", "接受退款方案")
        elif kind in ("replacement", "reshipment"):
            aftersales.change_goal(world, case, kind, "接受换货/补发方案")
        else:
            aftersales.consent(world, case, kind, str(offer.get("until", "")), "接受客服方案")
    elif kind in ("wait", "substitute"):
        aftersales.change_goal(world, case, "refund", "拒绝原方案")
    if words:
        support.customer_message(world, case, words, delay=0)
