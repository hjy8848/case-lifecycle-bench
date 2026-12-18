"""Tested-agent sessions with scripted models: what the desk is shown, and when it is woken."""

import json

from commerce_world import aftersales, customers, support
from commerce_world.agent.sessions import AgentSession


def call(name, **args):
    return {"content": "", "tool_calls": [{"id": name, "type": "function",
                                           "function": {"name": name, "arguments": json.dumps(args)}}]}


class Scripted:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def reply(self, model, messages, tools=None):
        self.seen.append(json.loads(json.dumps(messages)))
        return self.replies.pop(0)


def test_a_reply_to_a_notification_wakes_the_desk_and_is_read(market):
    order = market.deliver()
    line = order.lines[0]
    unit = aftersales.held_units(market.world, order, line.id)[0]
    customers.problem(market.world, order, line.id, 1, "defective", units=[unit], goal="refund")
    case = market.s.aftersales[order.aftersale_ids[-1]]
    ticket = support.customer_message(market.world, case, "broken", wake=False)
    ticket.owner = "agent_under_test"
    agent = Scripted(call("send_message", ticket_id=ticket.id, text="looking into it"), call("end_session"),
                     call("end_session"))
    goodbye = json.dumps({"message": "please refund me", "action": {"type": "end_conversation"}})
    session = AgentSession(agent, "m", Scripted({"content": goodbye}), "u", ticket.id, lambda *a, **k: None)
    market.world.agent_hook = session
    market.world.customer_hook = session.customer_reads

    ticket.notices.append(support.Observation(at=market.world.now, text="warehouse answered"))
    session(market.world, ticket, "notice")
    assert session.read == 1
    assert [m.sender for m in ticket.messages] == ["customer", "agent"]  # nothing is written before it is read
    market.run(hours=10)

    assert len(agent.seen) == 3
    assert json.loads(agent.seen[-1][-1]["content"])["customer_message"] == "please refund me"
    assert session.read == 2


def test_reservation_and_accepted_request_say_what_they_mean(market):
    from commerce_world.agent.tools import Toolbox

    order = market.order()
    line = order.lines[0]
    box = Toolbox(market.world, order.merchant_id)
    held = box.call("reserve_replacement", order_id=order.id, line_id=line.id, sku_id=line.sku_id, quantity=1)
    assert held["status"] == "reserved" and "预留成功" in held["meaning"]
    cancel = box.call("request_cancel", order_id=order.id, line_id=line.id, quantity=1)
    assert cancel["status"] == "submitted" and "尚未确认" in cancel["meaning"]
