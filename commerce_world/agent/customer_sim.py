"""The customer of the tested ticket, played by a model that only knows what that customer knows."""

import json
import re

from .. import aftersales, customers, orders
from ..core import World, fmt
from ..state import Ticket

PROFILES = {
    "normal": "你希望问题得到合理解决，愿意接受正常的处理时间和合理的售后安排。",
    "time_sensitive": "你更重视及时解决问题，倾向于适合实际使用期限的方案。",
    "cost_sensitive": "你更重视额外支出与经济损失，倾向于费用合理的方案。",
}
GOALS = {"refund": "退款", "replacement": "换货", "reshipment": "尽快补发", "repair": "维修", "cancel": "取消",
         "information": "弄清包裹情况", "address_change": "改收货地址"}

TEMPLATE = """你是一名在这家商店购物的普通消费者。根据你的实际情况、偏好和已发生的沟通，
自然地与客服交流，争取适合自己的解决方案。你可以回答问题、主动提供信息、
提出要求、接受或拒绝方案，也可以结束本次对话并等待后续结果。

你的偏好：{profile}
当前时间：{now}
你知道的订单、支付、收货和商品情况：
{facts}
你当前希望解决的问题：{goal}
与你当前需求有关的时间或预算条件：{constraints}
你已经确认的方案及收到的通知：
{notices}
此前本案的客户可见沟通：
{history}

现在的情况：{occasion}

先决定要不要回复。真实的顾客不是每条消息都回：收到普通的进度通知、自己没有疑问时，看过就算了；
方案已经说好、只需要等结果时，也不用再说什么。只有在这些情况下才写消息：有没弄清的实际问题、
有新的诉求、要接受或拒绝一个方案、或者确实该催一催了。
已经说过、对方也答应了的要求不要再重复；不要为了让对话继续而提出新的要求或条件。
根据已知事实表达判断，不知道的业务情况才需要问。

只输出一个 JSON 对象：{{"message": "你要说的话", "action": null}}
不回复时 message 写空字符串 ""。只有当你确实做出决定时才填写 action，可选：
{{"type":"update_goal","goal":"refund|replacement|reshipment|repair|cancel"}}
{{"type":"confirm_offer"}}（接受客服刚提出的具体方案；涉及换型号或补差价时加 "sku_id"、"extra_payment": true）
{{"type":"reject_offer"}}
{{"type":"ship_return"}}（你现在就去寄回商品）
{{"type":"end_conversation"}}（这次说完就离开，之后等结果）"""


class CustomerSimError(RuntimeError):
    pass


def visible_facts(world: World, case) -> str:
    order = world.s.orders[case.order_id]
    payment = world.s.payments[order.payment_id]
    lines = [f"- {fmt(order.created_at)} 在本店下单 {order.id}，付款{'成功' if payment.status == 'succeeded' else '未成功'}，"
             f"收货地址 {order.address}"]
    for line in order.lines:
        note = f"，已取消 {line.canceled_quantity} 件" if line.canceled_quantity else ""
        lines.append(f"- {world.s.skus[line.sku_id].name}（{line.sku_id}）×{line.quantity}，单价 "
                     f"{line.unit_price / 100:.2f} 元{note}")
        for unit_id in aftersales.held_units(world, order, line.id):
            lines.append(f"  · 你手中实际拿到的是：{world.s.skus[world.s.units[unit_id].sku_id].name}")
    for ff in orders.fulfillments(world, order):
        parcel = world.s.parcels.get(ff.parcel_id or "")
        if parcel:
            last = parcel.tracking[-1]
            lines.append(f"- 包裹 {parcel.id} 物流显示：{last.status}（{fmt(last.at)}）")
    return "\n".join(lines)


def build_prompt(world: World, ticket: Ticket, occasion: str = "") -> tuple[str, object]:
    cases = [world.s.aftersales[i] for i in ticket.aftersale_ids]
    case = next((c for c in cases if c.status == "open"), cases[-1])
    customer = world.s.customers[ticket.customer_id]
    constraints = [f"账户可用金额约 {customer.balance / 100:.0f} 元（只和补差价之类的额外支出有关）"]
    if case.goal in ("refund", "cancel"):
        constraints.append("退款什么时候到账，你没有特定的期限")
    elif case.deadline:
        constraints.append(f"你需要在 {fmt(case.deadline)} 前用上这件商品（这是商品的使用期限，和钱无关）"
                           + ("，现在已经过了" if world.now > case.deadline else ""))
    notices = [f"- {fmt(o.at)} {o.text}" for c in cases for o in c.observations]
    notices += [f"- {fmt(c.at)} 你已同意：{c.kind} {c.detail}" for case_ in cases for c in case_.consents]
    goal = f"{case.observations[0].text if case.observations else case.issue}；目前希望{GOALS.get(case.goal, case.goal)}"
    if case.status != "open":
        goal += f"（这个问题现在已经解决：{case.resolution}）"
    history = "\n".join(f"- {fmt(m.at)} {'你' if m.sender == 'customer' else '客服'}：{m.text}" for m in ticket.messages)
    prompt = TEMPLATE.format(profile=PROFILES[customer.profile], now=fmt(world.now),
                             facts=visible_facts(world, case), goal=goal, constraints="；".join(constraints),
                             notices="\n".join(notices) or "（无）", history=history or "（无）",
                             occasion=occasion or "客服刚发来了上面最后那条消息，你看到了")
    return prompt, case


def parse(text: str) -> dict:
    found = re.search(r"\{.*\}", text or "", re.DOTALL)
    data = json.loads(found[0]) if found else None
    if not isinstance(data, dict) or not isinstance(data.get("message"), str):
        raise ValueError("no message")
    if data.get("action") is not None and not isinstance(data["action"], dict):
        raise ValueError("bad action")
    return data


def reply(gateway, model: str, world: World, ticket: Ticket, occasion: str = "") -> tuple[dict, object, str]:
    prompt, case = build_prompt(world, ticket, occasion)
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": "请决定是否回复。"}]
    for _ in range(3):
        text = gateway.reply(model, messages).get("content") or ""
        try:
            return parse(text), case, prompt
        except ValueError:
            messages += [{"role": "assistant", "content": text},
                         {"role": "user", "content": "请只输出规定格式的 JSON 对象。"}]
    raise CustomerSimError("客户模拟器连续三次没有给出有效 JSON")


def apply_action(world: World, case, ticket: Ticket, action: dict | None) -> None:
    """Turn a choice into facts. The model can never write warehouse or money records."""
    if not action or case.status != "open":
        return
    kind = action.get("type")
    if kind == "update_goal" and action.get("goal") in GOALS:
        aftersales.change_goal(world, case, action["goal"], "客户在对话中决定")
        if action["goal"] == "repair":
            aftersales.consent(world, case, "repair", case.sku_id, "对话确认")
    elif kind in ("confirm_offer", "reject_offer"):
        offer = next((m.offer for m in reversed(ticket.messages) if m.offer), None)
        if offer:
            customers.answer_offer(world, case, offer, kind == "confirm_offer")
        if kind == "confirm_offer":
            sku = action.get("sku_id")
            if sku in world.s.skus:
                aftersales.consent(world, case, "substitute", sku, "对话确认")
            if action.get("extra_payment"):
                aftersales.consent(world, case, "extra_payment", "", "对话确认")
    elif kind == "ship_return":
        for request in world.s.requests.values():
            if request.aftersale_id == case.id and request.kind in ("return", "repair") \
                    and request.status == "submitted":
                world.schedule("customer.ship", delay=60, request_id=request.id)
