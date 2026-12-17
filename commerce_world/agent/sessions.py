"""One working session of the tested agent: woken by a customer, a notice or its own follow-up."""

import json

from .. import support
from ..core import HOUR, World, fmt
from . import customer_sim
from .tools import SPECS, Toolbox

TURN_LIMIT = 40

POLICY = """你是这家商家的售后客服。每次会话从新的上下文开始，先用工具查看工单、订单和相关记录。
订单、仓库、承运商、支付机构各自记录自己的事实；受理一个请求不代表它已经完成。
你对本工单负责：需要等待外部结果时安排跟进，有重要变化或结果时告诉客户，确认办完后再关闭工单。
涉及改地址、换型号、付费换货、寄修，需要客户明确同意。金额单位为分。
客户在对话中时，不调用工具的回复会直接发给客户；系统唤醒时客户不在线，需要用 send_message 通知。
本次工作做完后调用 end_session。"""


class AgentSession:
    """Callable installed as world.agent_hook."""

    def __init__(self, gateway, model: str, user_gateway, user_model: str, ticket_id: str, trace,
                 memory: str = "crm"):
        self.gateway, self.model = gateway, model
        self.user_gateway, self.user_model = user_gateway, user_model
        self.ticket_id, self.trace, self.memory = ticket_id, trace, memory
        self.history: list[dict] = []
        self.sessions = 0
        self.seen = (0, 0)

    def __call__(self, world: World, ticket, trigger: str, note: str = "") -> None:
        if ticket.id != self.ticket_id:
            return
        customer_messages = sum(m.sender == "customer" for m in ticket.messages)
        state = (customer_messages, len(ticket.notices))
        if trigger != "followup_due" and state == self.seen:
            return  # nothing new since the last session looked
        live = trigger == "customer_message" and customer_messages > self.seen[0]
        self.sessions += 1
        session = f"S{self.sessions}"
        box = Toolbox(world, ticket.merchant_id, actor="agent_under_test", ticket_id=ticket.id,
                      restrict_customer=True)
        context = {"time": fmt(world.now), "trigger": trigger, "ticket_id": ticket.id,
                   "customer_id": ticket.customer_id, "order_ids": ticket.order_ids}
        if note:
            context["followup_note"] = note
        if ticket.notices[self.seen[1]:]:
            context["new_notices"] = [n.text for n in ticket.notices[self.seen[1]:]]
        if live:
            context["customer_message"] = next(m.text for m in reversed(ticket.messages) if m.sender == "customer")
        messages = [{"role": "system", "content": POLICY}]
        if self.memory == "full-history" and self.history:
            messages.append({"role": "user", "content": "此前会话记录：" + json.dumps(self.history, ensure_ascii=False)})
        messages.append({"role": "user", "content": json.dumps(context, ensure_ascii=False)})
        self.trace("session_start", session=session, **context)
        start = len(messages) - 1

        for _ in range(TURN_LIMIT):
            response = self.gateway.reply(self.model, messages, SPECS)
            text = (response.get("content") or "").strip()
            calls = response.get("tool_calls") or []
            assistant = {"role": "assistant", "content": text or None}
            if calls:
                assistant["tool_calls"] = calls
            messages.append(assistant)
            spoken, ended = [], False
            if text:
                to_customer = live and not calls  # words next to tool calls are working notes
                if to_customer:
                    support.send_message(world, ticket, text, actor="agent_under_test")
                    spoken.append(text)
                self.trace("agent_message" if to_customer else "agent_text", session=session, text=text)
            for call in calls:
                name = call["function"]["name"]
                try:
                    args = json.loads(call["function"]["arguments"] or "{}")
                    if not isinstance(args, dict):
                        raise ValueError
                    result = box.call(name, **args)
                except ValueError:
                    args, result = call["function"]["arguments"], {"error": "参数不是合法的 JSON 对象"}
                self.trace("tool_call", session=session, tool=name, args=args, result=result)
                messages.append({"role": "tool", "tool_call_id": call["id"],
                                 "content": json.dumps(result, ensure_ascii=False)})
                if name == "send_message" and "error" not in result:
                    spoken.append(args["text"])
                ended = ended or name == "end_session"
            if spoken:
                words = self._customer_turn(world, ticket, session, live)
                if words and live:
                    messages.append({"role": "user", "content": f"客户回复：{words}"})
                    continue
            if ended or not calls:
                break
        else:
            self.trace("turn_limit", session=session)
        self.history.append({"session": session, "time": context["time"], "messages": messages[start:]})
        self.seen = (sum(m.sender == "customer" for m in ticket.messages), len(ticket.notices))
        self.trace("session_end", session=session)

    def _customer_turn(self, world: World, ticket, session: str, live: bool) -> str | None:
        """The customer reads what was sent. In a live chat the answer comes back at once; after a
        notification it arrives as a new message a little later."""
        data, case, prompt = customer_sim.reply(self.user_gateway, self.user_model, world, ticket)
        action = data.get("action")
        words = data["message"].strip()
        self.trace("customer_reply", session=session, message=words, action=action, prompt_chars=len(prompt))
        customer_sim.apply_action(world, case, ticket, action)
        ended = (action or {}).get("type") == "end_conversation"
        if not words:
            return None
        if live:
            support.customer_message(world, case, words, wake=False)
            return None if ended else words
        if not ended:
            support.customer_message(world, case, words, delay=2 * HOUR)
        return None
