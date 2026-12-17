import pytest

from commerce_world import DAY, HOUR, aftersales, inventory, logistics, orders, payments, support
from commerce_world.agent.tools import Toolbox


def test_reservation_is_exclusive_and_released_on_cancel(market):
    sku = market.skus[0]
    before = market.stock(sku)
    order = market.order((sku, 2))
    assert market.stock(sku) == before - 2
    reserved = [u for f in market.fulfillments(order) for i in f.items for u in i.unit_ids]
    assert all(market.s.units[u].reserved_for for u in reserved)
    second = market.order((sku, 1))
    assert not set(reserved) & {u for f in market.fulfillments(second) for i in f.items for u in i.unit_ids}
    market.run(hours=1)
    orders.request_cancel(market.world, order, order.lines[0].id, 2, "customer")
    market.run(hours=4)
    assert order.lines[0].canceled_quantity == 2
    assert market.stock(sku) == before - 1


def test_cancel_after_pickup_needs_interception(market):
    order = market.order()
    market.run(days=1, hours=2)
    ff = market.fulfillments(order)[0]
    assert ff.status == "shipped"
    with pytest.raises(ValueError):
        orders.request_cancel(market.world, order, order.lines[0].id, 1, "customer")
    parcel = market.s.parcels[ff.parcel_id]
    request = logistics.request_interception(market.world, parcel, "customer")
    market.run(days=12)
    assert request.status in ("completed", "rejected")
    if request.status == "completed":
        assert parcel.status == "returned"
        assert market.s.units[parcel.unit_ids[0]].location.startswith("WH-")


def test_multi_item_orders_can_span_warehouses_and_parcels(market):
    merchant = market.merchant
    merchant.warehouse_ids = ["WH-1", "WH-2"]
    a, b = market.skus[:2]
    for unit_id in inventory.available_ids(market.world, merchant.id, a, "WH-2"):
        market.world.change_unit(unit_id, location="WH-1")
    for unit_id in inventory.available_ids(market.world, merchant.id, b, "WH-1"):
        market.world.change_unit(unit_id, location="WH-2")
    order = market.deliver((a, 1), (b, 2))
    assert len(order.fulfillment_ids) == 2
    assert len({f.parcel_id for f in market.fulfillments(order)}) == 2


def test_wrong_item_keeps_real_ownership_and_quantities(market_factory):
    market = market_factory(pick_error_probability=1.0)
    sku = market.skus[0]
    total, stock = market.physical(), market.stock(sku)
    order = market.deliver((sku, 1))
    packed = market.s.units[market.fulfillments(order)[0].items[0].unit_ids[0]]
    assert packed.sku_id != sku and packed.owner_id == market.customer.id
    assert market.stock(sku) == stock  # the intended item never left
    assert market.physical() >= total


def test_return_is_inspected_then_refund_is_a_separate_step(market):
    order = market.deliver()
    sku, line = order.lines[0].sku_id, order.lines[0].id
    stock = market.stock(sku)
    assert aftersales.refund_eligibility(market.world, order)["allowed_cents"] == 0
    request = aftersales.create_return(market.world, order, line, 1, "customer")
    market.world.run_until(lambda w: request.status == "completed", market.world.now + 20 * DAY)
    assert request.status == "completed" and market.stock(sku) == stock + 1
    assert not market.s.refunds
    assert aftersales.refund_eligibility(market.world, order)["allowed_cents"] == order.total


def test_refund_waits_for_funds_and_never_exceeds_payment(market):
    order = market.order()
    market.run(hours=1)
    payment = market.s.payments[order.payment_id]
    market.merchant.available = 0
    refund = payments.request_refund(market.world, payment, payment.amount, "cancel")
    assert refund.status == "pending_funds"
    with pytest.raises(ValueError):
        payments.request_refund(market.world, payment, 1, "again")
    market.run(days=8)  # settlement of the sale pays for it
    assert refund.status == "succeeded"
    assert [e.amount for e in market.s.money if e.ref == refund.id] == [-payment.amount]
    assert market.merchant.held == 0 and payments.refundable(market.world, payment) == 0


def test_failed_refund_releases_funds_and_can_be_retried(market_factory):
    market = market_factory()
    order = market.order()
    market.run(hours=1)
    market.world.cfg.synthetic_anomalies.refund_failure_probability = 1.0
    payment = market.s.payments[order.payment_id]
    refund = payments.request_refund(market.world, payment, 100, "goodwill")
    market.run(days=4)
    assert refund.status == "failed" and market.merchant.held == 0
    assert not [e for e in market.s.money if e.ref == refund.id]  # no money left the merchant
    assert payments.refundable(market.world, payment) == payment.amount
    market.world.cfg.synthetic_anomalies.refund_failure_probability = 0.0
    if refund.retryable:
        payments.retry_refund(market.world, refund)
        market.run(days=4)
        assert refund.status == "succeeded" and refund.attempts == 2


def test_dispute_holds_money_and_blocks_double_refund(market):
    order = market.order()
    market.run(hours=1)
    payment = market.s.payments[order.payment_id]
    dispute = payments.open_dispute(market.world, payment, "test")
    assert market.merchant.held == dispute.held and payments.refundable(market.world, payment) == 0
    market.run(days=12)
    assert dispute.status == "merchant_won" and market.merchant.held == 0


def test_carrier_capacity_creates_real_delay(market_factory):
    def delivery_time(per_day):
        market = market_factory()
        for key, queue in market.s.work_queues.items():
            if key.startswith("cr:"):
                queue.per_day = per_day
        first = [market.order() for _ in range(6)]
        market.run(days=20)
        return max(market.s.parcels[market.fulfillments(o)[0].parcel_id].delivered_at for o in first)

    assert delivery_time(1) > delivery_time(90) + 2 * DAY


def test_lost_parcel_is_found_or_confirmed_by_investigation(market_factory):
    market = market_factory(parcel_loss_probability=1.0)
    order = market.order()
    market.run(days=5)
    parcel = market.s.parcels[market.fulfillments(order)[0].parcel_id]
    assert parcel.actual_location == "lost" and parcel.status == "in_transit"  # the record does not know yet
    request = logistics.request_investigation(market.world, parcel, "customer")
    market.run(days=12)
    assert request.status == "completed"
    assert request.details["outcome"] in ("recovered", "confirmed_lost")


def test_misdelivery_shows_signed_until_investigated(market_factory):
    market = market_factory(misdelivery_probability=1.0)
    order = market.order()
    market.world.run_until(lambda w: any(p.delivered_at for p in w.s.parcels.values()), 10 * DAY)
    parcel = market.s.parcels[market.fulfillments(order)[0].parcel_id]
    assert parcel.status == "delivered" and parcel.actual_location == "wrong_address"
    assert logistics.delivery_evidence(market.world, parcel)["location_check"].startswith("未核实")


def test_released_stock_enables_a_replacement(market_factory):
    market = market_factory(latent_defect_probability=0.0)
    order = market.deliver()
    sku, line = order.lines[0].sku_id, order.lines[0].id
    blocker_customer = market.s.customers["C-0002"]
    blocker_customer.balance = 10_000_000
    blocker = market.order((sku, market.stock(sku)), customer=blocker_customer)
    case = aftersales.open_case(market.world, order, line, 1, "defective", "replacement")
    with pytest.raises(ValueError, match="库存"):
        aftersales.create_replacement(market.world, case, sku, 1, "customer")
    orders.request_cancel(market.world, blocker, blocker.lines[0].id, 1, "customer")
    market.run(hours=4)
    request = aftersales.create_replacement(market.world, case, sku, 1, "customer")
    market.world.run_until(lambda w: case.status == "resolved", market.world.now + 30 * DAY)
    assert case.status == "resolved" and request.status == "completed"


def test_accepting_an_offer_is_consent_not_execution(market):
    order = market.deliver()
    case = aftersales.open_case(market.world, order, order.lines[0].id, 1, "defective", "replacement")
    from commerce_world import customers
    customers.answer_offer(market.world, case, {"kind": "refund"}, True)
    assert case.goal == "refund" and not market.s.refunds


def test_results_reach_the_waiting_ticket(market):
    order = market.deliver()
    case = aftersales.open_case(market.world, order, order.lines[0].id, 1, "unwanted", "refund")
    ticket = support.customer_message(market.world, case, "想退掉")
    market.run(days=25)
    assert case.status == "resolved" and ticket.status == "closed"
    assert any("已到账" in n.text for n in ticket.notices)


def test_tools_respect_merchant_and_hide_internal_truth(market_factory):
    market = market_factory(latent_defect_probability=1.0, parcel_loss_probability=1.0)
    order = market.order()
    market.run(days=6)
    other = Toolbox(market.world, "M-2")
    assert "error" in other.call("get_order", order_id=order.id)
    mine = Toolbox(market.world, "M-1")
    parcel_id = market.fulfillments(order)[0].parcel_id
    seen = str([mine.call("track_parcel", parcel_id=parcel_id), mine.call("get_order", order_id=order.id),
                mine.call("list_fulfillments", order_id=order.id)])
    for secret in ("latent", "lost_origin", "lost_destination", "actual_location", "fate"):
        assert secret not in seen
