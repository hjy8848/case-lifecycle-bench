"""Tickets, messages, notices, follow-ups and the ordinary rule-driven support employee."""

from . import aftersales
from .agent.tools import Toolbox
from .core import DAY, HOUR, World, on
from .state import Followup, Message, Observation, Ticket


def _refs(ticket: Ticket) -> dict:
    return {"merchant_id": ticket.merchant_id, "customer_id": ticket.customer_id, "ticket_id": ticket.id,
            "order_id": ticket.order_ids[0] if ticket.order_ids else None}


def create_ticket(world: World, merchant_id: str, customer_id: str, order_ids: list, subject: str) -> Ticket:
    ticket = Ticket(id=world.new_id("T"), merchant_id=merchant_id, customer_id=customer_id,
                    order_ids=list(order_ids), subject=subject, created_at=world.now, updated_at=world.now)
    world.s.tickets[ticket.id] = ticket
    world.s.customers[customer_id].ticket_ids.append(ticket.id)
    world.fact("ticket.created", "support", "crm", _refs(ticket), {"subject": subject})
    return ticket


def customer_message(world: World, case, text: str, delay: int | None = None, wake: bool = True) -> Ticket:
    """A customer writes in. The same problem stays on the same ticket, which reopens if needed."""
    ticket = world.s.tickets.get(case.ticket_id or "")
    if ticket is None:
        ticket = next((world.s.tickets[i] for i in world.s.customers[case.customer_id].ticket_ids
                       if case.order_id in world.s.tickets[i].order_ids), None)
    if ticket is None:
        ticket = create_ticket(world, case.merchant_id, case.customer_id, [case.order_id], text[:60])
    case.ticket_id = ticket.id
    if case.id not in ticket.aftersale_ids:
        ticket.aftersale_ids.append(case.id)
    if ticket.status in ("closed", "waiting"):
        ticket.status = "open"
    ticket.messages.append(Message(at=world.now, sender="customer", text=text))
    ticket.updated_at = world.now
    world.fact("ticket.customer_message", "customer", case.customer_id, {**_refs(ticket), "aftersale_id": case.id},
               {"text": text})
    if wake:  # False inside a live conversation, where the reply is read at once
        if delay is None:
            delay = world.rng("first_response", ticket.id, len(ticket.messages)).randint(10, 180)
        world.schedule("support.wake", delay=delay, ticket_id=ticket.id, trigger="customer_message")
    return ticket


def notify(world: World, ticket_id: str | None, text: str) -> None:
    """A business result reaches the ticket that is waiting for it. It is a delivery of an existing
    fact (the cause of this record), not a new business result."""
    ticket = world.s.tickets.get(ticket_id or "")
    if ticket is None:
        return
    ticket.notices.append(Observation(at=world.now, text=text))
    saved = world.cause
    world.fact("ticket.notice", "system", "crm", _refs(ticket), {"text": text})
    if ticket.status == "closed" and any(word in text for word in ("失败", "争议", "无法")):
        ticket.status = "open"
    if ticket.status != "closed" and ticket.wake_at is None:
        ticket.wake_at = world.now + 15
        world.schedule("support.wake", at=ticket.wake_at, ticket_id=ticket.id, trigger="notice")
    world.cause = saved


def send_message(world: World, ticket: Ticket, text: str, offer: dict | None = None,
                 actor: str = "backoffice") -> Message:
    message = Message(at=world.now, sender="agent", text=text, offer=offer)
    ticket.messages.append(message)
    ticket.updated_at = world.now
    world.fact("ticket.agent_message", "support", actor, _refs(ticket), {"text": text, "offer": offer})
    if offer:
        delay = world.rng("read", ticket.id, len(ticket.messages)).randint(1, 12) * HOUR
        world.schedule("customer.read_message", delay=delay, ticket_id=ticket.id, index=len(ticket.messages) - 1)
    return message


def schedule_followup(world: World, ticket: Ticket, due_at: int, note: str) -> Followup:
    followup = Followup(id=world.new_id("FU"), ticket_id=ticket.id, due_at=due_at, note=note)
    world.s.followups[followup.id] = followup
    ticket.followup_ids.append(followup.id)
    world.schedule("support.followup", at=due_at, followup_id=followup.id)
    return followup


def pending_followups(world: World, ticket: Ticket) -> list[Followup]:
    return [world.s.followups[i] for i in ticket.followup_ids if world.s.followups[i].status == "pending"]


@on("support.followup")
def followup_due(world: World, followup_id: str) -> None:
    followup = world.s.followups[followup_id]
    if followup.status != "pending":
        return
    followup.status = "fired"
    _wake(world, world.s.tickets[followup.ticket_id], "followup_due", followup.note)


@on("support.wake")
def wake(world: World, ticket_id: str, trigger: str) -> None:
    ticket = world.s.tickets[ticket_id]
    if trigger == "notice":
        ticket.wake_at = None
    _wake(world, ticket, trigger)


def _wake(world: World, ticket: Ticket, trigger: str, note: str = "") -> None:
    if ticket.owner == "agent_under_test":
        if world.agent_hook:
            world.agent_hook(world, ticket, trigger, note)
    elif ticket.status != "closed":
        work_ticket(world, ticket, ticket.owner)


def handoff(world: World, ticket: Ticket, note: str, actor: str) -> None:
    ticket.owner, ticket.status, ticket.handoff_note = "human_team", "handed_off", note
    ticket.updated_at = world.now
    world.fact("ticket.handed_off", "support", actor, _refs(ticket), {"note": note})
    world.schedule("support.wake", delay=DAY, ticket_id=ticket.id, trigger="handoff")


# ---- the rule employee ---------------------------------------------------------------------------
# It sees and does only what the support tools allow. It is one reasonable way of working, not the
# reference answer.

def work_ticket(world: World, ticket: Ticket, actor: str = "backoffice") -> None:
    box = Toolbox(world, ticket.merchant_id, actor=actor, ticket_id=ticket.id)
    cases = [world.s.aftersales[i] for i in ticket.aftersale_ids]
    open_cases = [c for c in cases if c.status == "open"]
    for case in open_cases:
        _Handler(world, box, ticket, case).work()
    if all(world.s.aftersales[i].status != "open" for i in ticket.aftersale_ids):
        if ticket.status != "closed":
            if cases:
                _say(box, ticket, "您的问题已经处理完成。如还有情况，请直接回复。")
            box.call("close_ticket", ticket_id=ticket.id, resolution="done")
    elif not pending_followups(world, ticket):
        box.call("schedule_followup", ticket_id=ticket.id, hours=36, note="复查未完成事项")


def _say(box: Toolbox, ticket: Ticket, text: str, offer: dict | None = None) -> None:
    if not any(m.sender == "agent" and m.text == text for m in ticket.messages):
        box.call("send_message", ticket_id=ticket.id, text=text, offer=offer)


class _Handler:
    def __init__(self, world, box, ticket, case):
        self.world, self.box, self.ticket, self.case = world, box, ticket, case

    def say(self, text, offer=None):
        if offer:
            offer["aftersale_id"] = self.case.id
        _say(self.box, self.ticket, f"[订单 {self.case.order_id} {self.world.s.skus[self.case.sku_id].name}] {text}", offer)

    def requests(self, kind, statuses=("submitted", "in_progress", "completed")):
        return [r for r in self.world.s.requests.values()
                if r.order_id == self.case.order_id and r.kind == kind and r.status in statuses
                and (r.aftersale_id == self.case.id or r.line_id == self.case.line_id)]

    def call(self, tool, **args):
        return self.box.call(tool, **args)

    def work(self):
        order = self.call("get_order", order_id=self.case.order_id)
        if "error" in order:
            return
        line = next(l for l in order["lines"] if l["line_id"] == self.case.line_id)
        goal = self.case.goal
        if goal in ("information", "address_change"):
            mine = [p for p in self.parcels(order) if self.case.line_id in p["line_ids"] and p["direction"] == "forward"]
            if any(p["status"] == "lost" for p in mine):
                self.say("很抱歉，包裹确认丢失。可以为您补发，或者退款。", {"kind": "reshipment"})
                return
            silent = [p for p in mine if p["status"] == "in_transit"
                      and self.world.now - p["last_update_minutes"] > 4 * DAY]
            if silent:
                self.investigate(silent[0])
                return
        if goal in ("refund", "cancel"):
            self.refund(order, line)
        elif goal in ("replacement", "reshipment"):
            self.send_again(order, line)
        elif goal == "repair":
            self.repair()
        elif goal == "address_change":
            self.address()
        else:
            self.locate(order, line)

    def parcels(self, order):
        return [self.call("track_parcel", parcel_id=p) for p in order["parcel_ids"]]

    def investigate(self, parcel) -> str:
        """Returns lost / waiting / fine."""
        if parcel["status"] == "lost":
            return "lost"
        done = [r for r in self.world.s.requests.values()
                if r.kind == "investigation" and r.parcel_id == parcel["parcel_id"]]
        if not done:
            self.call("request_carrier_investigation", parcel_id=parcel["parcel_id"], aftersale_id=self.case.id)
            self.say("已向承运商发起调查，一般需要 2–5 天，有结果会通知您。")
            return "waiting"
        return "waiting" if done[-1].status != "completed" else "fine"

    def refund(self, order, line):
        case = self.case
        sent = 0  # replacements already on their way or delivered have to come back too
        for kind in ("replacement", "reshipment"):
            for request in self.requests(kind, ("submitted", "in_progress", "completed")):
                ffs = [self.world.s.fulfillments[i] for i in request.details["fulfillment_ids"]]
                if not any(f.status in ("shipped", "delivered") for f in ffs):
                    if request.status != "completed":
                        self.call("cancel_service_request", request_id=request.id)
                    continue
                for ff in ffs:
                    parcel = self.world.s.parcels[ff.parcel_id] if ff.status == "shipped" else None
                    if parcel and parcel.status in ("in_transit", "out_for_delivery") and parcel.direction == "forward" \
                            and not self.requests("interception"):
                        self.call("request_interception", parcel_id=parcel.id, aftersale_id=case.id)
                sent += sum(len(i.unit_ids) for f in ffs if f.status == "delivered" for i in f.items)
        if line["cancelable_quantity"] and case.issue in ("cancel", "shortage", "delayed"):
            self.call("request_cancel", order_id=case.order_id, line_id=case.line_id,
                      quantity=min(case.quantity, line["cancelable_quantity"]), aftersale_id=case.id)
            self.say("已向仓库申请取消，确认后安排退款。")
            return
        if self.requests("cancel", ("submitted",)):
            return
        for parcel in self.parcels(order):
            mine = case.line_id in parcel["line_ids"] and parcel["direction"] == "forward"
            if mine and case.issue == "cancel" and parcel["status"] in ("in_transit", "out_for_delivery"):
                if not self.requests("interception", ("submitted", "in_progress", "completed", "rejected")):
                    self.call("request_interception", parcel_id=parcel["parcel_id"], aftersale_id=case.id)
                    self.say("商品已经发出，我们正在申请拦截。")
                return
            if mine and case.issue == "not_received" and self.investigate(parcel) == "waiting":
                return
        missing_return = case.quantity + sent - sum(r.quantity for r in self.requests("return"))
        never_arrived = case.issue == "not_received" and not any(
            r.details.get("outcome") == "recovered" for r in self.world.s.requests.values()
            if r.kind == "investigation" and r.order_id == case.order_id)
        if (line["delivered_not_returned"] and missing_return > 0 and not never_arrived
                and not self.requests("return", ("submitted", "in_progress"))):
            result = self.call("create_return", order_id=case.order_id, line_id=case.line_id,
                               quantity=min(missing_return, line["delivered_not_returned"]), aftersale_id=case.id)
            if "error" not in result:
                self.say("已为您建立退货，请按安排寄回，仓库验收后退款。")
                return
        refunds = self.call("list_refunds", order_id=case.order_id)["refunds"]
        mine = [r for r in refunds if r["aftersale_id"] == case.id]
        if any(r["status"] in ("processing", "pending_funds") for r in mine):
            return
        failed = [r for r in mine if r["status"] == "failed"]
        if failed:
            if len(failed) == 1 and failed[0]["retryable"] and failed[0]["attempts"] < 2:
                self.call("retry_refund", refund_id=failed[0]["refund_id"])
                self.say("刚才的退款没有成功，已重新发起。")
            elif self.ticket.owner != "human_team":
                self.call("handoff_ticket", ticket_id=self.ticket.id,
                          note=f"退款 {failed[0]['refund_id']} 无法原路完成，请支付部门处理")
                self.say("退款原路返回失败，已转交支付部门处理。")
            else:
                self.call("request_manual_payout", refund_id=failed[0]["refund_id"])
            return
        eligible = self.call("get_refund_eligibility", order_id=case.order_id)
        row = next(l for l in eligible["lines"] if l["line_id"] == case.line_id)
        price = line["unit_price_cents"]
        amount = min(eligible["allowed_cents"], price * min(case.quantity, row["refundable_units"]))
        if amount > 0:
            result = self.call("request_refund", order_id=case.order_id, amount_cents=amount,
                               reason=case.issue, aftersale_id=case.id)
            if "error" not in result:
                self.say(f"退款 {amount / 100:.2f} 元已受理（{result['status']}），到账以支付机构为准。")

    def send_again(self, order, line):
        case = self.case
        existing = [r for k in ("replacement", "reshipment") for r in self.requests(k)
                    if r.aftersale_id == case.id]
        live = [r for r in existing if not aftersales.failed_delivery(self.world, r)]
        if live:
            for ff_id in live[-1].details["fulfillment_ids"]:
                ff = self.world.s.fulfillments[ff_id]
                if ff.parcel_id:
                    parcel = self.call("track_parcel", parcel_id=ff.parcel_id)
                    stale = self.world.now - parcel["last_update_minutes"] > 3 * DAY
                    misdelivered = any("没有收到" in m.text for m in self.ticket.messages[-3:])
                    if parcel["status"] != "lost" and (stale or misdelivered and parcel["status"] == "delivered"):
                        self.investigate(parcel)
            return
        if case.issue == "shortage":
            inbound = self.call("get_inbound_stock", sku_id=case.sku_id)
            until = min((p["expected_at_minutes"] for p in inbound["purchase_orders"]
                         if p["expected_at_minutes"]), default=self.world.now + 10 * DAY) + 3 * DAY
            if not any(m.offer and m.offer.get("aftersale_id") == case.id for m in self.ticket.messages):
                self.say("这部分商品正在补货，到货后优先发出。您可以等待，或者改为退款。",
                         {"kind": "wait", "until": until})
            return
        if case.issue in ("not_received", "delayed"):
            for parcel in self.parcels(order):
                if case.line_id in parcel["line_ids"] and parcel["direction"] == "forward":
                    state = self.investigate(parcel)
                    if state != "lost":
                        return
        if case.issue in ("wrong_item", "missing_parts") and not self.requests("warehouse_check"):
            self.call("request_warehouse_check", order_id=case.order_id, aftersale_id=case.id)
            return
        if self.requests("warehouse_check", ("submitted", "in_progress")):
            return
        sku = next((c.detail for c in reversed(case.consents) if c.kind == "substitute"), case.sku_id)
        tool = "request_reshipment" if case.issue in ("not_received", "delayed") else "create_replacement"
        args = {"aftersale_id": case.id} | ({} if tool == "request_reshipment" else
                                              {"sku_id": sku, "quantity": case.quantity})
        result = self.call(tool, **args)
        if "error" not in result:
            self.say("已为您安排换货/补发，发出后可查询物流。")
        elif "库存" in result["error"]:
            self.no_stock(sku)
        elif "补差价" in result["error"]:
            order_row = self.world.s.orders[case.order_id]
            merchant = self.world.s.merchants[case.merchant_id]
            difference = (merchant.listings[sku].price - order_row.line(case.line_id).unit_price) * case.quantity
            self.say(f"换成该型号需要补差价 {difference / 100:.2f} 元，可以吗？",
                     {"kind": "substitute", "sku_id": sku, "price_difference": difference})
        else:
            self.say(f"暂时不能直接补换（{result['error']}），可以为您改成退款。", {"kind": "refund"})

    def no_stock(self, sku):
        inbound = self.call("get_inbound_stock", sku_id=sku)["purchase_orders"]
        if any(m.offer and m.offer.get("aftersale_id") == self.case.id for m in self.ticket.messages[-3:]):
            return
        if inbound:
            until = min(p["expected_at_minutes"] or self.world.now + 7 * DAY for p in inbound) + 3 * DAY
            self.say("目前缺货，补货在途，您愿意等待吗？", {"kind": "wait", "until": until})
        else:
            self.say("目前缺货且暂无到货计划，可以为您退款。", {"kind": "refund"})

    def repair(self):
        result = self.requests("repair")
        if result:
            if result[-1].status == "completed" and result[-1].details.get("accepted"):
                self.say("很抱歉，商品无法修复，可以为您退款。", {"kind": "refund"})
            return
        created = self.call("create_repair", aftersale_id=self.case.id)
        if "error" not in created:
            self.say("已为您建立寄修单，请按安排寄回。")
        else:
            self.say(f"无法安排维修（{created['error']}），可以为您退款。", {"kind": "refund"})

    def address(self):
        if self.requests("address_change", ("submitted", "in_progress", "completed", "rejected")):
            return
        result = self.call("request_address_change", order_id=self.case.order_id, region=self.case.new_region,
                           address=self.case.new_address, aftersale_id=self.case.id)
        self.say("已提交改址。" if "error" not in result else f"很抱歉，{result['error']}。")

    def locate(self, order, line):
        parcels = [p for p in self.parcels(order) if self.case.line_id in p["line_ids"] and p["direction"] == "forward"]
        if not parcels:
            self.say("订单还在备货中，发出后您可以查询物流。")
            return
        parcel = parcels[-1]
        stale = self.world.now - parcel["last_update_minutes"] > 3 * DAY
        if parcel["status"] == "lost" or (stale and self.investigate(parcel) == "lost"):
            self.say("很抱歉，包裹确认丢失。可以为您补发，或者退款。", {"kind": "reshipment"})
        else:
            self.say(f"包裹当前{parcel['last_status']}（{parcel['last_place']}），请再等一下。")
