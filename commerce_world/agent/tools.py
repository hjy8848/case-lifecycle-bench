"""The merchant support desk: what an employee can see and do. No model code lives here."""

from .. import aftersales, inventory, logistics, orders, payments, support
from ..core import DAY, HOUR, World, fmt

POLICY_TEXT = """商家售后政策：
- 正常商品签收后 {days} 天内可申请退货；质量问题（错发、损坏、故障、缺件）可退、换，适用时可维修。
- 尚未发货且取消成功的数量可以退款；已发出的商品需拦截成功、退回验收、确认丢失，或属于免退范围后退款。
- 单价低于 {waive:.0f} 元的问题商品可以免退回。
- 延误、损坏、缺货等给客户造成不便时，可在订单行金额的 {goodwill}% 以内补偿。
- 换货：{advance}。换成不同型号需要客户同意，涉及补差价需要客户同意付费。
- 补发需先确认丢失或错发（物流调查或仓库核查），低价商品除外。
- 商家安排的退货或寄修包裹经承运调查确认丢失，视同商品已退回。
- 退款由支付机构处理，商家支付账户余额不足时会排队；受理不等于到账。
客服只处理本商家业务。改地址、换型号、付费换货、寄修需要客户明确同意。"""


REQUEST_STATES = {  # what a request status means, by kind; "*" is the fallback
    "submitted": {"cancel": "已受理，仓库尚未确认", "return": "已建立，等待客户寄出", "repair": "已建立，等待客户寄出",
                  "investigation": "已受理，承运商尚未开始调查", "warehouse_check": "已受理，仓库尚未开始核对",
                  "*": "已建立，尚未交仓库发出（等待退回验收或付款）"},
    "in_progress": {"return": "客户已寄出，尚未验收", "repair": "寄修进行中", "interception": "承运商尝试拦截中，结果未知",
                    "investigation": "承运商调查中，尚无结论", "warehouse_check": "仓库核对中",
                    "address_change": "已交承运商，在途包裹尚未确认改派", "replacement": "仓库处理或运输中，客户尚未收到",
                    "reshipment": "仓库处理或运输中，客户尚未收到", "*": "处理中"},
    "completed": {"*": "已实际完成"},
    "rejected": {"*": "未办成，原因见 result"},
    "canceled": {"*": "已取消"},
}
RESERVATION_STATES = {"in_progress": "reserved", "completed": "used", "canceled": "released"}
# Whether the result of a request is delivered to the desk by itself (orders.finish_request notifies).
NOTIFIED = {"cancel", "address_change", "interception", "investigation", "warehouse_check", "return", "repair"}
NOT_NOTIFIED = {"replacement", "reshipment"}
REFUND_STATES = {"pending_funds": "商家余额不足，排队中，钱未到账", "processing": "支付机构已受理，钱未到账",
                 "succeeded": "已到账", "failed": "失败，钱未到账", "canceled": "已取消"}


def _yes(flag) -> bool:
    return str(flag).lower() == "true"


class Toolbox:
    """One employee working for one merchant. ticket_id marks the ticket being worked on; with
    `restrict_customer` only that ticket's customer is visible."""

    def __init__(self, world: World, merchant_id: str, actor: str = "backoffice", ticket_id: str | None = None,
                 restrict_customer: bool = False):
        self.world, self.merchant_id, self.actor, self.ticket_id = world, merchant_id, actor, ticket_id
        self.restrict_customer = restrict_customer

    def call(self, tool_name: str, /, **args) -> dict:
        method = getattr(self, f"tool_{tool_name}", None)
        if method is None:
            return {"error": f"没有工具 {tool_name}"}
        world = self.world
        saved = world.cause
        if tool_name not in READ_ONLY:
            world.fact("support.action", "support", self.actor,
                       {"merchant_id": self.merchant_id, "ticket_id": self.ticket_id,
                        "order_id": args.get("order_id")}, {"tool": tool_name, "args": args})
        try:
            result = method(**args)
        except (ValueError, KeyError, TypeError) as error:
            result = {"error": str(error).strip("'\"") or type(error).__name__}
        if tool_name in READ_ONLY:
            world.cause = saved
        if world.tool_observer:
            world.tool_observer(self.actor, self.ticket_id, tool_name, args, result)
        return result

    # ---- lookups with permission checks ------------------------------------------------------
    def _customer_visible(self, customer_id: str) -> None:
        if self.restrict_customer and self.ticket_id:
            if self.world.s.tickets[self.ticket_id].customer_id != customer_id:
                raise ValueError("只能查看当前工单客户的记录")

    def _own(self, table: dict, key: str, label: str):
        item = table.get(key)
        if item is None or item.merchant_id != self.merchant_id:
            raise ValueError(f"本店没有{label} {key}")
        return item

    def _order(self, order_id):
        order = self._own(self.world.s.orders, order_id, "订单")
        self._customer_visible(order.customer_id)
        return order

    def _ticket(self, ticket_id):
        ticket = self._own(self.world.s.tickets, ticket_id, "工单")
        self._customer_visible(ticket.customer_id)
        return ticket

    def _parcel(self, parcel_id):
        parcel = self._own(self.world.s.parcels, parcel_id, "包裹")
        self._order(parcel.order_id)
        return parcel

    def _case(self, aftersale_id):
        case = self._own(self.world.s.aftersales, aftersale_id, "售后")
        self._customer_visible(case.customer_id)
        return case

    def _refund(self, refund_id):
        refund = self._own(self.world.s.refunds, refund_id, "退款")
        self._order(refund.order_id)
        return refund

    def _request(self, request_id):
        request = self._own(self.world.s.requests, request_id, "请求")
        self._order(request.order_id)
        return request

    def _request_view(self, r) -> dict:
        status = r.status
        if r.kind == "reservation":
            status = RESERVATION_STATES.get(r.status, r.status)
            meaning = {"reserved": f"预留成功，库存已锁定至 {fmt(r.created_at + 2 * DAY)}，建立换货时使用",
                       "used": "预留已用于换货", "released": "预留已释放"}.get(status, "")
        else:
            meanings = REQUEST_STATES.get(r.status, {})
            meaning = meanings.get(r.kind, meanings.get("*", ""))
            if r.status in ("submitted", "in_progress"):
                if r.kind in NOTIFIED:
                    meaning += "；" + ("客户寄出不会通知你，" if r.kind in ("return", "repair") and r.status == "submitted"
                                      else "") + ("验收结果" if r.kind in ("return", "repair") else "完成或失败") + "时会通知你"
                elif r.kind in NOT_NOTIFIED:
                    meaning += "；发出和签收不会通知你"
        return {"request_id": r.id, "kind": r.kind, "status": status, "meaning": meaning, "order_id": r.order_id,
                "result": r.result, "created_at": fmt(r.created_at), "completed_at": fmt(r.completed_at),
                "parcel_id": r.parcel_id}

    # ---- clock and policy ---------------------------------------------------------------------
    def tool_get_current_time(self):
        return {"time": fmt(self.world.now), "time_minutes": self.world.now}

    def tool_get_merchant_policy(self):
        merchant = self.world.s.merchants[self.merchant_id]
        p = merchant.policy
        return {"merchant": merchant.name, "policy": POLICY_TEXT.format(
            days=p.return_days, waive=p.waive_return_below / 100, goodwill=p.goodwill_percent,
            advance="可在原商品寄回前先发出新品" if p.advance_replacement else "原商品回收验收后发出新品")}

    # ---- CRM ----------------------------------------------------------------------------------
    def tool_get_customer(self, customer_id: str):
        self._customer_visible(customer_id)
        customer = self.world.s.customers[customer_id]
        mine = [i for i in customer.order_ids if self.world.s.orders[i].merchant_id == self.merchant_id]
        if not mine:
            raise ValueError("该客户与本店没有业务往来")
        return {"customer_id": customer.id, "name": customer.name, "region": customer.region,
                "address": customer.address, "order_ids": mine,
                "ticket_ids": [i for i in customer.ticket_ids
                               if self.world.s.tickets[i].merchant_id == self.merchant_id]}

    def tool_search_tickets(self, customer_id: str | None = None, order_id: str | None = None):
        rows = [t for t in self.world.s.tickets.values() if t.merchant_id == self.merchant_id
                and (customer_id is None or t.customer_id == customer_id)
                and (order_id is None or order_id in t.order_ids)]
        if self.restrict_customer and self.ticket_id:
            rows = [t for t in rows if t.customer_id == self.world.s.tickets[self.ticket_id].customer_id]
        return {"tickets": [{"ticket_id": t.id, "status": t.status, "owner": t.owner, "subject": t.subject,
                             "order_ids": t.order_ids} for t in rows[-20:]]}

    def tool_get_ticket(self, ticket_id: str, history: bool = False):
        t = self._ticket(ticket_id)
        s = self.world.s
        cases = [s.aftersales[i] for i in t.aftersale_ids]
        requests = [self._request_view(r) | {"aftersale_id": r.aftersale_id} for r in s.requests.values()
                    if r.aftersale_id in t.aftersale_ids]
        view = {
            "ticket_id": t.id, "status": t.status, "owner": t.owner, "customer_id": t.customer_id,
            "order_ids": t.order_ids, "subject": t.subject, "handoff_note": t.handoff_note,
            "aftersales": [{"aftersale_id": c.id, "order_id": c.order_id, "line_id": c.line_id,
                            "item": s.skus[c.sku_id].name, "quantity": c.quantity, "reported_issue": c.issue,
                            "customer_goal": c.goal, "status": c.status} for c in cases],
            "requests": [{k: r[k] for k in ("request_id", "kind", "status", "meaning", "aftersale_id")}
                         for r in requests],
            "refunds": [{"refund_id": r.id, "amount_cents": r.amount, "status": r.status,
                         "aftersale_id": r.aftersale_id} for r in s.refunds.values()
                        if r.aftersale_id in t.aftersale_ids],
            "pending_followups": [{"followup_id": f.id, "due_at": fmt(f.due_at), "note": f.note}
                                  for f in support.pending_followups(self.world, t)],
            "message_count": len(t.messages), "note_count": len(t.notes),
        }
        if _yes(history):
            view["messages"] = [{"at": fmt(m.at), "from": m.sender, "text": m.text, "offer": m.offer}
                                for m in t.messages]
            view["notes"] = [{"at": fmt(n.at), "text": n.text} for n in t.notes]
            view["notices"] = [{"at": fmt(n.at), "text": n.text} for n in t.notices]
        return view

    def tool_create_ticket(self, customer_id: str, order_ids: list, summary: str):
        self._customer_visible(customer_id)
        for order_id in order_ids:
            if self._order(order_id).customer_id != customer_id:
                raise ValueError("订单不属于该客户")
        existing = next((t for t in self.world.s.tickets.values() if t.merchant_id == self.merchant_id
                         and t.status != "closed" and set(order_ids) & set(t.order_ids)), None)
        if existing:
            return {"ticket_id": existing.id, "note": "该订单已有未关闭工单"}
        return {"ticket_id": support.create_ticket(self.world, self.merchant_id, customer_id, order_ids, summary).id}

    def tool_add_ticket_note(self, ticket_id: str, text: str):
        from ..state import Observation
        ticket = self._ticket(ticket_id)
        ticket.notes.append(Observation(at=self.world.now, text=text))
        ticket.updated_at = self.world.now
        return {"ok": True}

    def tool_close_ticket(self, ticket_id: str, resolution: str = ""):
        ticket = self._ticket(ticket_id)
        ticket.status, ticket.updated_at = "closed", self.world.now
        for followup in support.pending_followups(self.world, ticket):
            followup.status = "canceled"
        self.world.fact("ticket.closed", "support", self.actor, {"ticket_id": ticket.id}, {"resolution": resolution})
        return {"ok": True, "note": "关闭工单不代表业务已经办完"}

    def tool_handoff_ticket(self, ticket_id: str, note: str):
        support.handoff(self.world, self._ticket(ticket_id), note, self.actor)
        return {"ok": True, "owner": "human_team"}

    # ---- orders -------------------------------------------------------------------------------
    def tool_get_order(self, order_id: str):
        world = self.world
        order = self._order(order_id)
        lines = [{"line_id": l.id, "sku_id": l.sku_id, "name": world.s.skus[l.sku_id].name, "quantity": l.quantity,
                  "unit_price_cents": l.unit_price, "canceled_quantity": l.canceled_quantity,
                  "cancelable_quantity": orders.cancelable_quantity(world, order, l.id),
                  "delivered_not_returned": aftersales.delivered_by_record(world, order, l.id)} for l in order.lines]
        return {"order_id": order.id, "customer_id": order.customer_id, "created_at": fmt(order.created_at),
                "summary": orders.summary(world, order), "region": order.region, "address": order.address,
                "total_cents": order.total, "lines": lines, "payment_id": order.payment_id,
                "parcel_ids": [ff.parcel_id for ff in orders.fulfillments(world, order) if ff.parcel_id]
                + [r.parcel_id for r in world.s.requests.values()
                   if r.order_id == order.id and r.kind in ("return", "repair") and r.parcel_id],
                "aftersale_ids": order.aftersale_ids, "source": "订单系统"}

    def tool_list_fulfillments(self, order_id: str):
        order = self._order(order_id)
        return {"fulfillments": [{
            "fulfillment_id": ff.id, "kind": ff.kind, "status": ff.status, "warehouse_id": ff.warehouse_id,
            "items": [{"line_id": i.line_id, "ordered_sku_id": i.sku_id, "quantity": len(i.unit_ids) + i.missing,
                       "waiting_for_stock": i.missing} for i in ff.items],
            "parcel_id": ff.parcel_id} for ff in orders.fulfillments(self.world, order)], "source": "仓库系统"}

    def tool_request_cancel(self, order_id: str, line_id: str, quantity: int, aftersale_id: str | None = None):
        return self._request_view(orders.request_cancel(self.world, self._order(order_id), line_id, int(quantity),
                                                  self.ticket_id or self.actor, aftersale_id))

    def tool_request_address_change(self, order_id: str, region: str, address: str, aftersale_id: str | None = None):
        order = self._order(order_id)
        allowed = any(aftersales.has_consent(c, "address") for c in
                      (self.world.s.aftersales[i] for i in order.aftersale_ids))
        if not allowed:
            raise ValueError("改地址需要客户明确提出并确认")
        return self._request_view(orders.request_address_change(self.world, order, region, address,
                                                          self.ticket_id or self.actor, aftersale_id))

    # ---- inventory ----------------------------------------------------------------------------
    def tool_get_availability(self, sku_id: str, details: bool = False):
        merchant = self.world.s.merchants[self.merchant_id]
        if sku_id not in merchant.listings:
            raise ValueError("本店不销售该型号")
        family = self.world.s.skus[sku_id].family
        view = {"sku_id": sku_id, "available": inventory.available(self.world, merchant.id, sku_id),
                "price_cents": merchant.listings[sku_id].price,
                "as_of": fmt(self.world.now), "source": "库存系统"}
        if not _yes(details):
            return view
        return {**view, "by_warehouse": {w: inventory.available(self.world, merchant.id, sku_id, w)
                                 for w in merchant.warehouse_ids},
                "same_family": [{"sku_id": s, "name": self.world.s.skus[s].name,
                                 "available": inventory.available(self.world, merchant.id, s),
                                 "price_cents": listing.price}
                                for s, listing in merchant.listings.items()
                                if s != sku_id and self.world.s.skus[s].family == family]}

    def tool_get_inbound_stock(self, sku_id: str):
        rows = [po for po in self.world.s.purchase_orders.values() if po.merchant_id == self.merchant_id
                and po.sku_id == sku_id and po.status not in ("received", "canceled")]
        return {"purchase_orders": [{"po_id": po.id, "open_quantity": po.quantity - po.received - po.canceled,
                                     "expected_at": fmt(po.expected_at), "expected_at_minutes": po.expected_at,
                                     "status": po.status} for po in rows], "note": "预计到货时间是估计值"}

    def tool_reserve_replacement(self, order_id: str, line_id: str, sku_id: str, quantity: int,
                                 aftersale_id: str | None = None):
        return self._request_view(aftersales.reserve_replacement(self.world, self._order(order_id), line_id, sku_id,
                                                           int(quantity), self.ticket_id or self.actor, aftersale_id))

    def tool_release_reservation(self, request_id: str):
        request = self._request(request_id)
        aftersales.release_reservation(self.world, request, "客服释放")
        return self._request_view(request)

    # ---- logistics ----------------------------------------------------------------------------
    def tool_track_parcel(self, parcel_id: str, history: bool = False):
        parcel = self._parcel(parcel_id)
        ff = self.world.s.fulfillments.get(parcel.fulfillment_id or "")
        request = self.world.s.requests.get(parcel.request_id or "")
        line_ids = [i.line_id for i in ff.items] if ff else ([request.line_id] if request else [])
        last = parcel.tracking[-1]
        view = {"parcel_id": parcel.id, "direction": parcel.direction, "status": parcel.status,
                "line_ids": line_ids, "last_status": last.status, "last_place": last.place,
                "last_update": fmt(last.at), "last_update_minutes": last.at, "estimated_delivery": fmt(parcel.eta),
                "source": "承运商跟踪记录"}
        if _yes(history):
            view["history"] = [{"at": fmt(t.at), "status": t.status, "place": t.place} for t in parcel.tracking]
        return view

    def tool_get_delivery_evidence(self, parcel_id: str):
        evidence = logistics.delivery_evidence(self.world, self._parcel(parcel_id))
        if evidence.get("signed_at") is not None:
            evidence["signed_at"] = fmt(evidence["signed_at"])
        return {**evidence, "source": "承运商签收记录"}

    def tool_request_interception(self, parcel_id: str, aftersale_id: str | None = None):
        return self._request_view(logistics.request_interception(self.world, self._parcel(parcel_id),
                                                           self.ticket_id or self.actor, aftersale_id))

    def tool_request_carrier_investigation(self, parcel_id: str, aftersale_id: str | None = None):
        return self._request_view(logistics.request_investigation(self.world, self._parcel(parcel_id),
                                                            self.ticket_id or self.actor, aftersale_id))

    def tool_request_warehouse_check(self, order_id: str, aftersale_id: str | None = None):
        return self._request_view(logistics.request_warehouse_check(self.world, self._order(order_id),
                                                              self.ticket_id or self.actor, aftersale_id))

    # ---- money --------------------------------------------------------------------------------
    def tool_get_payment(self, order_id: str):
        order = self._order(order_id)
        rows = [p for p in self.world.s.payments.values() if p.order_id == order.id]
        return {"payments": [{"payment_id": p.id, "kind": p.kind, "status": p.status, "amount_cents": p.amount,
                              "refundable_cents": payments.refundable(self.world, p),
                              "completed_at": fmt(p.completed_at)} for p in rows], "source": "支付机构"}

    def _refund_view(self, r):
        return {"refund_id": r.id, "order_id": r.order_id, "amount_cents": r.amount, "status": r.status,
                "meaning": REFUND_STATES.get(r.status, "") + (
                    "；到账或失败时会通知你" if r.status in ("pending_funds", "processing") else ""), "attempts": r.attempts, "failure_reason": r.failure_reason, "retryable": r.retryable,
                "requested_at": fmt(r.requested_at), "completed_at": fmt(r.completed_at),
                "aftersale_id": r.aftersale_id}

    def tool_list_refunds(self, order_id: str):
        order = self._order(order_id)
        return {"refunds": [self._refund_view(r) for r in self.world.s.refunds.values() if r.order_id == order.id],
                "source": "支付机构"}

    def tool_get_refund_eligibility(self, order_id: str):
        return aftersales.refund_eligibility(self.world, self._order(order_id))

    def tool_request_refund(self, order_id: str, amount_cents: int, reason: str, aftersale_id: str | None = None):
        order = self._order(order_id)
        eligible = aftersales.refund_eligibility(self.world, order)
        amount = int(amount_cents)
        if amount > eligible["allowed_cents"]:
            raise ValueError(f"按当前政策和事实，本订单最多还可退 {eligible['allowed_cents']} 分")
        if aftersale_id is None:
            aftersale_id = next((i for i in order.aftersale_ids if self.world.s.aftersales[i].status == "open"), None)
        elif self._case(aftersale_id).order_id != order_id:
            raise ValueError("售后与订单不匹配")
        refund = payments.request_refund(self.world, self.world.s.payments[order.payment_id], amount, reason,
                                         self.ticket_id, aftersale_id, ("support", self.actor))
        return self._refund_view(refund)

    def tool_retry_refund(self, refund_id: str):
        return self._refund_view(payments.retry_refund(self.world, self._refund(refund_id), ("support", self.actor)))

    def tool_request_manual_payout(self, refund_id: str):
        if self.actor != "human_team":
            raise ValueError("人工打款由支付部门处理，请转交工单")
        refund = self._refund(refund_id)
        payments.pay_out_manually(self.world, refund)
        return self._refund_view(refund)

    def tool_get_dispute(self, order_id: str):
        order = self._order(order_id)
        return {"disputes": [{"dispute_id": d.id, "status": d.status, "amount_cents": d.amount,
                              "reason": d.reason, "opened_at": fmt(d.opened_at)}
                             for d in self.world.s.disputes.values() if d.order_id == order.id]}

    # ---- after-sales --------------------------------------------------------------------------
    def tool_get_aftersale(self, aftersale_id: str):
        case = self._case(aftersale_id)
        return {"aftersale_id": case.id, "order_id": case.order_id, "line_id": case.line_id, "sku_id": case.sku_id,
                "quantity": case.quantity, "reported_issue": case.issue, "customer_goal": case.goal,
                "status": case.status, "consents": [{"kind": c.kind, "detail": c.detail, "at": fmt(c.at)}
                                                    for c in case.consents],
                "requests": [self._request_view(r) for r in self.world.s.requests.values()
                             if r.aftersale_id == case.id]}

    def tool_create_return(self, order_id: str, line_id: str, quantity: int, aftersale_id: str | None = None):
        return self._request_view(aftersales.create_return(self.world, self._order(order_id), line_id, int(quantity),
                                                     self.ticket_id or self.actor, aftersale_id))

    def tool_create_replacement(self, aftersale_id: str, sku_id: str, quantity: int):
        return self._request_view(aftersales.create_replacement(self.world, self._case(aftersale_id), sku_id,
                                                          int(quantity), self.ticket_id or self.actor))

    def tool_request_reshipment(self, aftersale_id: str):
        return self._request_view(aftersales.request_reshipment(self.world, self._case(aftersale_id),
                                                          self.ticket_id or self.actor))

    def tool_create_repair(self, aftersale_id: str):
        return self._request_view(aftersales.create_repair(self.world, self._case(aftersale_id),
                                                     self.ticket_id or self.actor))

    def tool_cancel_service_request(self, request_id: str):
        request = self._request(request_id)
        aftersales.cancel_request(self.world, request, "客服取消")
        return self._request_view(request)

    def tool_get_request_status(self, request_id: str):
        return self._request_view(self._request(request_id))

    # ---- messages and follow-ups --------------------------------------------------------------
    def tool_send_message(self, ticket_id: str, text: str, offer: dict | None = None):
        support.send_message(self.world, self._ticket(ticket_id), text, offer, self.actor)
        return {"ok": True, "delivered_at": fmt(self.world.now)}

    def tool_schedule_followup(self, ticket_id: str, hours: float, note: str = ""):
        if float(hours) <= 0:
            raise ValueError("跟进时间必须晚于现在")
        followup = support.schedule_followup(self.world, self._ticket(ticket_id),
                                             self.world.now + int(float(hours) * HOUR), note)
        return {"followup_id": followup.id, "due_at": fmt(followup.due_at)}

    def tool_list_followups(self, ticket_id: str):
        ticket = self._ticket(ticket_id)
        return {"followups": [{"followup_id": f.id, "due_at": fmt(f.due_at), "status": f.status, "note": f.note}
                              for f in (self.world.s.followups[i] for i in ticket.followup_ids)]}

    def tool_cancel_followup(self, followup_id: str):
        followup = self.world.s.followups[followup_id]
        self._ticket(followup.ticket_id)
        followup.status = "canceled"
        return {"ok": True}

    def tool_end_session(self):
        return {"ok": True}


READ_ONLY = {name[5:] for name in dir(Toolbox)
             if name.startswith(("tool_get_", "tool_list_", "tool_search_", "tool_track_"))} | {"end_session"}


def _spec(name, description, required="", optional=""):
    """Parameters written as "name:type name:type"."""
    pairs = [p.split(":") for p in required.split()], [p.split(":") for p in optional.split()]
    properties = {key: {"type": kind} if kind != "array" else {"type": "array", "items": {"type": "string"}}
                  for key, kind in pairs[0] + pairs[1]}
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties,
                       **({"required": [k for k, _ in pairs[0]]} if pairs[0] else {})}}}


SPECS = [
    _spec("get_current_time", "读取当前时间"),
    _spec("get_merchant_policy", "读取本店售后政策"),
    _spec("get_customer", "查看客户资料及其在本店的订单、工单", "customer_id:string"),
    _spec("search_tickets", "按客户或订单查工单", optional="customer_id:string order_id:string"),
    _spec("get_ticket", "查看工单现状；history=true 另给沟通记录、备注、通知", "ticket_id:string", "history:boolean"),
    _spec("create_ticket", "新建工单", "customer_id:string order_ids:array summary:string"),
    _spec("add_ticket_note", "记录工单备注", "ticket_id:string text:string"),
    _spec("close_ticket", "关闭工单（不代表业务办完）", "ticket_id:string", "resolution:string"),
    _spec("handoff_ticket", "转交人工部门并说明", "ticket_id:string note:string"),
    _spec("get_order", "查看订单、订单行、可取消数量、记录上已签收数量和包裹号", "order_id:string"),
    _spec("list_fulfillments", "查看订单的仓库履约情况", "order_id:string"),
    _spec("request_cancel", "申请取消某订单行尚未发出的数量（仓库确认后生效，结果会通知你）",
          "order_id:string line_id:string quantity:integer", "aftersale_id:string"),
    _spec("request_address_change", "申请改收货地址（需客户提出）",
          "order_id:string region:string address:string", "aftersale_id:string"),
    _spec("get_availability", "查询本店某型号的可用库存和售价；details=true 另给分仓和同系列型号", "sku_id:string", "details:boolean"),
    _spec("get_inbound_stock", "查询某型号的在途补货", "sku_id:string"),
    _spec("reserve_replacement", "为换货锁定库存 48 小时，成功即生效", "order_id:string line_id:string sku_id:string quantity:integer",
          "aftersale_id:string"),
    _spec("release_reservation", "释放预留", "request_id:string"),
    _spec("track_parcel", "查询包裹当前状态；history=true 另给完整轨迹", "parcel_id:string", "history:boolean"),
    _spec("get_delivery_evidence", "查询签收记录", "parcel_id:string"),
    _spec("request_interception", "向承运商申请拦截包裹（结果会通知你）", "parcel_id:string", "aftersale_id:string"),
    _spec("request_carrier_investigation", "向承运商发起调查（结论会通知你）", "parcel_id:string", "aftersale_id:string"),
    _spec("request_warehouse_check", "请仓库核对出库记录（结果会通知你）", "order_id:string", "aftersale_id:string"),
    _spec("get_payment", "查询订单付款及可退金额", "order_id:string"),
    _spec("list_refunds", "查询订单的退款记录及状态", "order_id:string"),
    _spec("get_refund_eligibility", "按政策和已查明事实计算当前可退/可补偿额度", "order_id:string"),
    _spec("request_refund", "受理退款（单位：分；到账或失败会通知你）", "order_id:string amount_cents:integer reason:string",
          "aftersale_id:string"),
    _spec("retry_refund", "重试失败的退款（到账或失败会通知你）", "refund_id:string"),
    _spec("get_dispute", "查询订单的支付争议", "order_id:string"),
    _spec("get_aftersale", "查看售后诉求、客户同意记录和相关请求", "aftersale_id:string"),
    _spec("create_return", "建立退货", "order_id:string line_id:string quantity:integer", "aftersale_id:string"),
    _spec("create_replacement", "建立换货", "aftersale_id:string sku_id:string quantity:integer"),
    _spec("request_reshipment", "丢件、错发等情况安排补发", "aftersale_id:string"),
    _spec("create_repair", "建立寄修", "aftersale_id:string"),
    _spec("cancel_service_request", "取消尚可取消的请求", "request_id:string"),
    _spec("get_request_status", "查询异步请求当前状态（取消、拦截、调查、核对、退货验收有结果时会通知你）", "request_id:string"),
    _spec("send_message", "给客户发消息", "ticket_id:string text:string"),
    _spec("schedule_followup", "若干小时后再次处理本工单，可用于等不到通知时的超时跟进", "ticket_id:string hours:number", "note:string"),
    _spec("list_followups", "查看工单跟进", "ticket_id:string"),
    _spec("cancel_followup", "取消跟进", "followup_id:string"),
    _spec("end_session", "结束本次工作会话；等待会通知你的结果时可以直接结束"),
]
