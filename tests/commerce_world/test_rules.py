from commerce_world import DAY, HOUR, aftersales, customers, inventory, logistics, payments, support
from commerce_world.agent.tools import Toolbox


def test_address_case_stays_open_when_the_box_goes_to_the_old_address(market):
    order = market.order()
    market.run(days=1, hours=2)  # already with the carrier
    line = order.lines[0]
    customers.problem(market.world, order, line.id, 1, "address_change", text="moved")
    case = market.s.aftersales[order.aftersale_ids[-1]]
    case.new_region, case.new_address = "south", "south 区 9 号"
    market.customer.region, market.customer.address = case.new_region, case.new_address
    parcel = market.s.parcels[market.fulfillments(order)[0].parcel_id]
    market.world.run_until(lambda w: parcel.status == "delivered", market.world.now + 15 * DAY)
    assert parcel.actual_location == "old_address"
    assert not aftersales.held_units(market.world, order, line.id)
    assert case.status == "open"


def test_a_replaced_item_that_fails_again_can_be_replaced_again(market):
    order = market.deliver()
    line = order.lines[0]
    for _ in range(2):
        unit_id = aftersales.held_units(market.world, order, line.id)[0]
        customers.problem(market.world, order, line.id, 1, "defective", units=[unit_id], goal="replacement")
        case = market.s.aftersales[order.aftersale_ids[-1]]
        request = aftersales.create_replacement(market.world, case, line.sku_id, 1, "system")
        market.world.run_until(lambda w: case.status != "open", market.world.now + 30 * DAY)
        assert case.resolution == "收到替换商品" and request.status == "completed"
    assert len(order.aftersale_ids) == 2


def test_dispute_is_about_the_disputed_line_and_judged_on_who_holds_the_goods(market):
    a, b = market.skus[:2]
    order = market.deliver((a, 1), (b, 1))
    line = order.lines[0]
    payment = market.s.payments[order.payment_id]

    customers.problem(market.world, order, line.id, 1, "unwanted", goal="refund")
    case = market.s.aftersales[order.aftersale_ids[-1]]
    dispute = payments.open_dispute(market.world, payment, "test", case.id)
    assert dispute.amount == line.unit_price
    payments.resolve_dispute(market.world, dispute.id)
    assert dispute.status == "merchant_won"  # a good item still with the customer

    other = order.lines[1]
    unit_id = aftersales.held_units(market.world, order, other.id)[0]
    market.world.change_unit(unit_id, latent_defect=True)
    customers.problem(market.world, order, other.id, 1, "defective", units=[unit_id], goal="refund")
    case = market.s.aftersales[order.aftersale_ids[-1]]
    dispute = payments.open_dispute(market.world, payment, "test", case.id)
    payments.resolve_dispute(market.world, dispute.id)
    assert dispute.status == "customer_won" and dispute.compensated == other.unit_price
    assert case.status == "resolved"


def test_a_lost_return_can_be_investigated_and_then_refunded(market_factory):
    market = market_factory()
    order = market.deliver()
    line = order.lines[0]
    request = aftersales.create_return(market.world, order, line.id, 1, "customer")
    market.world.run_until(lambda w: request.parcel_id is not None, market.world.now + 10 * DAY)
    parcel = market.s.parcels[request.parcel_id]
    parcel.actual_location = "lost"
    box = Toolbox(market.world, order.merchant_id)
    assert aftersales.refund_eligibility(market.world, order)["allowed_cents"] == 0
    for attempt in range(8):  # the carrier may also find the box again
        result = box.call("request_carrier_investigation", parcel_id=parcel.id)
        assert "error" not in result
        market.run(days=8)
        if parcel.status == "lost":
            break
        market.world.run_until(lambda w: parcel.status == "returned", market.world.now + 10 * DAY)
        if parcel.status == "returned":
            break
        parcel.actual_location = "lost"
    assert box.call("get_request_status", request_id=request.id)["status"] == "completed"
    assert aftersales.refund_eligibility(market.world, order)["allowed_cents"] == line.unit_price


def test_rule_support_neither_orders_missing_stock_nor_investigates_a_moving_box(market):
    order = market.deliver()
    line = order.lines[0]
    unit_id = aftersales.held_units(market.world, order, line.id)[0]
    customers.problem(market.world, order, line.id, 1, "defective", units=[unit_id], goal="replacement")
    case = market.s.aftersales[order.aftersale_ids[-1]]
    for warehouse_id in market.merchant.warehouse_ids:
        for spare in list(inventory.available_ids(market.world, order.merchant_id, line.sku_id, warehouse_id)):
            market.world.change_unit(spare, location="scrapped")
    ticket = support.customer_message(market.world, case, "please replace", delay=0)
    market.run(days=3)
    tools = [e["changes"]["tool"] for e in market.world.log
             if e["kind"] == "support.action" and e["object_refs"].get("ticket_id") == ticket.id]
    assert "create_replacement" not in tools

    second = market.order((market.skus[1], 1))
    market.run(days=1, hours=2)
    customers.problem(market.world, second, second.lines[0].id, 1, "not_received", goal="reshipment")
    case = market.s.aftersales[second.aftersale_ids[-1]]
    ticket = support.customer_message(market.world, case, "where is it", delay=0)
    market.run(hours=1)
    assert not [r for r in market.s.requests.values() if r.kind == "investigation" and r.order_id == second.id]
    assert ticket.messages[-1].sender == "agent"  # the question is answered
