"""The payment institution: charges, settlement, refunds, disputes and the merchant accounts."""

from . import aftersales, orders, support
from .core import DAY, World, on
from .state import Dispute, MoneyEntry, Payment, Refund

ACTIVE_REFUND = ("pending_funds", "processing", "succeeded")


def entry(world: World, kind: str, amount: int, merchant_id=None, customer_id=None, ref="") -> None:
    world.s.money.append(MoneyEntry(id=world.new_id("M"), at=world.now, kind=kind, amount=amount,
                                    merchant_id=merchant_id, customer_id=customer_id, ref=ref))


def _refs(obj) -> dict:
    return {"merchant_id": obj.merchant_id, "customer_id": obj.customer_id, "order_id": obj.order_id}


# ---- charges ------------------------------------------------------------------------------------

def charge(world: World, order, amount: int, kind: str = "purchase") -> Payment:
    payment = Payment(id=world.new_id("PAY"), order_id=order.id, merchant_id=order.merchant_id,
                      customer_id=order.customer_id, amount=amount, kind=kind, created_at=world.now)
    world.s.payments[payment.id] = payment
    world.fact("payment.requested", "customer", order.customer_id,
               {**_refs(payment), "payment_id": payment.id}, {"amount": amount})
    world.schedule("payment.process", delay=world.rng("pay_delay", payment.id).randint(2, 30),
                   payment_id=payment.id)
    return payment


@on("payment.process")
def process(world: World, payment_id: str) -> None:
    payment = world.s.payments[payment_id]
    customer = world.s.customers[payment.customer_id]
    order = world.s.orders[payment.order_id]
    reason = ""
    if payment.kind == "purchase" and order.canceled_at is not None:
        reason = "order_no_longer_open"
    elif customer.balance < payment.amount:
        reason = "insufficient_funds"
    elif world.chance(world.cfg.synthetic_anomalies.payment_failure_probability, "payment_fail", payment.id):
        reason = "declined_by_issuer"
    payment.completed_at = world.now
    refs = {**_refs(payment), "payment_id": payment.id}
    if reason:
        payment.status = "failed"
        world.fact("payment.failed", "payment", "PSP", refs, {"reason": reason})
    else:
        payment.status = "succeeded"
        customer.balance -= payment.amount
        world.s.merchants[payment.merchant_id].pending_settlement += payment.amount
        entry(world, "charge", payment.amount, payment.merchant_id, payment.customer_id, payment.id)
        world.fact("payment.succeeded", "payment", "PSP", refs, {"amount": payment.amount})
        world.schedule("payment.settle", delay=world.cfg.operations.payment_settlement_days * DAY,
                       payment_id=payment.id)
    orders.on_payment(world, payment)


@on("payment.settle")
def settle(world: World, payment_id: str) -> None:
    payment = world.s.payments[payment_id]
    merchant = world.s.merchants[payment.merchant_id]
    payment.settled = True
    before = merchant.available
    merchant.pending_settlement -= payment.amount
    merchant.available += payment.amount
    entry(world, "settlement", payment.amount, merchant.id, ref=payment.id)
    world.fact("payment.settled", "payment", "PSP", {"merchant_id": merchant.id, "payment_id": payment.id},
               {"available": {"before": before, "after": merchant.available}})
    retry_waiting(world, merchant.id)


def withdraw(world: World, merchant_id: str) -> None:
    """The merchant moves spare settled funds to operating cash."""
    merchant = world.s.merchants[merchant_id]
    waiting = sum(r.amount for r in world.s.refunds.values()
                  if r.merchant_id == merchant_id and r.status == "pending_funds")
    amount = merchant.available - world.cfg.market.payment_operating_reserve_cents - waiting
    if amount <= 0:
        return
    merchant.available -= amount
    merchant.cash += amount
    entry(world, "withdrawal", amount, merchant_id)
    world.fact("payment.withdrawn", "merchant", merchant_id, {"merchant_id": merchant_id}, {"amount": amount})


# ---- refunds ------------------------------------------------------------------------------------

def refundable(world: World, payment: Payment) -> int:
    """How much of this payment can still be returned."""
    if payment.status != "succeeded":
        return 0
    used = sum(r.amount for r in world.s.refunds.values()
               if r.payment_id == payment.id and r.status in ACTIVE_REFUND)
    for dispute in world.s.disputes.values():
        if dispute.payment_id == payment.id:
            used += dispute.amount if dispute.status == "open" else dispute.compensated
    return max(0, payment.amount - used)


def request_refund(world: World, payment: Payment, amount: int, reason: str, ticket_id=None,
                   aftersale_id=None, actor=("support", "system")) -> Refund:
    if amount <= 0 or amount > refundable(world, payment):
        raise ValueError(f"可退金额为 {refundable(world, payment)} 分，申请 {amount} 分无法受理")
    refund = Refund(id=world.new_id("RF"), payment_id=payment.id, order_id=payment.order_id,
                    merchant_id=payment.merchant_id, customer_id=payment.customer_id, amount=amount,
                    reason=reason, requested_at=world.now, ticket_id=ticket_id, aftersale_id=aftersale_id)
    world.s.refunds[refund.id] = refund
    world.fact("refund.requested", actor[0], actor[1], {**_refs(refund), "refund_id": refund.id},
               {"amount": amount}, request_id=refund.id)
    _try_start(world, refund)
    return refund


def _try_start(world: World, refund: Refund) -> bool:
    merchant = world.s.merchants[refund.merchant_id]
    refs = {**_refs(refund), "refund_id": refund.id}
    if merchant.available < refund.amount:
        refund.status = "pending_funds"
        world.fact("refund.waiting_for_funds", "payment", "PSP", refs,
                   {"available": merchant.available, "needed": refund.amount}, request_id=refund.id)
        return False
    merchant.available -= refund.amount
    merchant.held += refund.amount
    refund.status = "processing"
    refund.attempts += 1
    world.fact("refund.processing", "payment", "PSP", refs,
               {"held": refund.amount, "attempt": refund.attempts}, request_id=refund.id)
    ops = world.cfg.operations
    days = world.rng("refund_days", refund.id, refund.attempts).randint(
        ops.refund_processing_days_min, ops.refund_processing_days_max)
    world.schedule("refund.complete", delay=days * DAY, refund_id=refund.id, attempt=refund.attempts)
    return True


@on("refund.complete")
def complete_refund(world: World, refund_id: str, attempt: int) -> None:
    refund = world.s.refunds[refund_id]
    if refund.status != "processing" or refund.attempts != attempt:
        return
    merchant = world.s.merchants[refund.merchant_id]
    refs = {**_refs(refund), "refund_id": refund.id}
    merchant.held -= refund.amount
    rng = world.rng("refund_result", refund.id, attempt)
    yuan = f"{refund.amount / 100:.2f} 元"
    if rng.random() < world.cfg.synthetic_anomalies.refund_failure_probability:
        merchant.available += refund.amount
        refund.status = "failed"
        refund.retryable = rng.random() > 0.2
        refund.failure_reason = "issuing_bank_temporarily_unavailable" if refund.retryable else "receiving_account_closed"
        world.fact("refund.failed", "payment", "PSP", refs, {"reason": refund.failure_reason}, request_id=refund.id)
        support.notify(world, refund.ticket_id, f"退款 {refund.id}（{yuan}）处理失败：{refund.failure_reason}")
        retry_waiting(world, merchant.id)
        return
    refund.status = "succeeded"
    refund.completed_at = world.now
    world.s.customers[refund.customer_id].balance += refund.amount
    entry(world, "refund", -refund.amount, merchant.id, refund.customer_id, refund.id)
    world.fact("refund.succeeded", "payment", "PSP", refs, {"amount": refund.amount}, request_id=refund.id)
    aftersales.observe(world, refund.aftersale_id, f"银行通知：收到退款 {yuan}")
    support.notify(world, refund.ticket_id, f"退款 {refund.id}（{yuan}）已到账")
    aftersales.check_order(world, refund.order_id)


def retry_waiting(world: World, merchant_id: str) -> None:
    """Start waiting refunds, oldest first, as far as the balance reaches."""
    merchant = world.s.merchants[merchant_id]
    waiting = sorted((r for r in world.s.refunds.values()
                      if r.merchant_id == merchant_id and r.status == "pending_funds"),
                     key=lambda r: (r.requested_at, r.id))
    for refund in waiting:
        if merchant.available >= refund.amount:
            _try_start(world, refund)


def retry_refund(world: World, refund: Refund, actor=("support", "system")) -> Refund:
    if refund.status != "failed":
        raise ValueError(f"只有失败的退款可以重试，当前状态为 {refund.status}")
    if not refund.retryable:
        raise ValueError(f"该退款不可原路重试（{refund.failure_reason}），需转交支付部门处理")
    payment = world.s.payments[refund.payment_id]
    if refund.amount > refundable(world, payment):
        raise ValueError("原交易的可退金额已不足（可能已有其它退款或争议）")
    refund.status = "pending_funds"
    world.fact("refund.retry_requested", actor[0], actor[1], {**_refs(refund), "refund_id": refund.id},
               request_id=refund.id)
    _try_start(world, refund)
    return refund


def pay_out_manually(world: World, refund: Refund) -> None:
    """The payment team settles a refund that cannot go back the original way."""
    merchant = world.s.merchants[refund.merchant_id]
    if refund.status != "failed" or merchant.available < refund.amount:
        return
    if refund.amount > refundable(world, world.s.payments[refund.payment_id]):
        return
    merchant.available -= refund.amount
    world.s.customers[refund.customer_id].balance += refund.amount
    refund.status, refund.completed_at = "succeeded", world.now
    entry(world, "manual_refund", -refund.amount, merchant.id, refund.customer_id, refund.id)
    world.fact("refund.paid_out_manually", "payment", "PSP", {**_refs(refund), "refund_id": refund.id},
               {"amount": refund.amount}, request_id=refund.id)
    aftersales.observe(world, refund.aftersale_id, f"收到人工打款 {refund.amount / 100:.2f} 元")
    support.notify(world, refund.ticket_id, f"退款 {refund.id} 已由支付部门人工打款")
    aftersales.check_order(world, refund.order_id)


# ---- disputes -----------------------------------------------------------------------------------

def open_dispute(world: World, payment: Payment, reason: str, aftersale_id=None) -> Dispute | None:
    """The customer disputes the goods of one after-sale case. Without a case, the whole payment."""
    refs = {**_refs(payment), "payment_id": payment.id}
    case = world.s.aftersales.get(aftersale_id or "")
    if any(d.payment_id == payment.id and d.aftersale_id == aftersale_id for d in world.s.disputes.values()):
        return None
    for refund in world.s.refunds.values():
        if refund.payment_id == payment.id and refund.status == "pending_funds" \
                and (case is None or refund.aftersale_id == case.id):
            refund.status = "canceled"
            world.fact("refund.canceled", "payment", "PSP", {**refs, "refund_id": refund.id},
                       {"reason": "disputed"}, request_id=refund.id)
    amount = refundable(world, payment)
    if case:
        price = world.s.orders[payment.order_id].line(case.line_id).unit_price
        already = sum(r.amount for r in world.s.refunds.values()
                      if r.aftersale_id == case.id and r.status in ACTIVE_REFUND)
        amount = min(price * case.quantity - already, amount)
    if amount <= 0:
        return None
    merchant = world.s.merchants[payment.merchant_id]
    held = min(max(merchant.available, 0), amount)
    merchant.available -= held
    merchant.held += held
    dispute = Dispute(id=world.new_id("DP"), payment_id=payment.id, order_id=payment.order_id,
                      merchant_id=payment.merchant_id, customer_id=payment.customer_id, amount=amount,
                      held=held, reason=reason, opened_at=world.now, aftersale_id=aftersale_id)
    world.s.disputes[dispute.id] = dispute
    world.fact("dispute.opened", "customer", payment.customer_id, {**refs, "dispute_id": dispute.id},
               {"amount": amount, "held": held}, request_id=dispute.id)
    days = world.rng("dispute_days", dispute.id).randint(5, 10)
    world.schedule("dispute.resolve", delay=days * DAY, dispute_id=dispute.id)
    aftersale = world.s.aftersales.get(aftersale_id or "")
    if aftersale:
        support.notify(world, aftersale.ticket_id, f"客户就订单 {payment.order_id} 向支付机构发起争议 {dispute.id}")
    return dispute


@on("dispute.resolve")
def resolve_dispute(world: World, dispute_id: str) -> None:
    dispute = world.s.disputes[dispute_id]
    merchant = world.s.merchants[dispute.merchant_id]
    aftersale = world.s.aftersales.get(dispute.aftersale_id or "")
    justified, ground = aftersales.dispute_finding(world, aftersale) if aftersale else (False, "没有对应的交易问题")
    merchant.held -= dispute.held
    dispute.resolved_at = world.now
    refs = {**_refs(dispute), "dispute_id": dispute.id}
    if justified:
        dispute.status, dispute.compensated = "customer_won", dispute.amount
        shortfall = dispute.amount - dispute.held
        merchant.available += dispute.held - dispute.amount
        if merchant.available < 0 and shortfall:  # cover the rest from operating cash
            merchant.cash += merchant.available
            merchant.available = 0
        world.s.customers[dispute.customer_id].balance += dispute.amount
        entry(world, "dispute_compensation", -dispute.amount, merchant.id, dispute.customer_id, dispute.id)
        aftersales.observe(world, dispute.aftersale_id, f"支付机构裁定退还 {dispute.amount / 100:.2f} 元")
    else:
        dispute.status = "merchant_won"
        merchant.available += dispute.held
        aftersales.observe(world, dispute.aftersale_id, f"支付机构裁定争议不成立：{ground}")
    world.fact("dispute.resolved", "payment", "PSP", refs, {"status": dispute.status, "ground": ground},
               request_id=dispute.id)
    if aftersale:
        support.notify(world, aftersale.ticket_id, f"争议 {dispute.id} 结果：{dispute.status}")
    retry_waiting(world, merchant.id)
    aftersales.check_order(world, dispute.order_id)
