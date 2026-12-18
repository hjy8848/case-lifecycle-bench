"""One working session of the tested agent: woken by a customer, a notice or its own follow-up."""

import json

from .. import support
from ..core import DAY, HOUR, World, fmt
from . import customer_sim
from .tools import SPECS, Toolbox

TURN_LIMIT = 40

POLICY = """你是这家商家的售后客服。每次会话从新的上下文开始，先用工具查看工单、订单和相关记录。
订单、仓库、承运商、支付机构各自记录自己的事实；受理一个请求不代表它已经完成。
你对本工单负责：需要等待外部结果时安排跟进，有重要变化或结果时告诉客户，确认办完后再关闭工单。
涉及改地址、换型号、付费换货、寄修，需要客户明确同意。金额单位为分。
查询工具默认只给当前状态。工单的沟通记录和备注、包裹完整轨迹、分仓和同系列库存，需要时带相应参数查询。
客户在对话中时，不调用工具的回复会直接发给客户；系统唤醒时客户不在线，需要用 send_message 通知。
单次会话期间虚拟时间不会自行推进，仓库、承运商、支付机构的处理结果不会在本次会话内变化。需要等待这类结果时结束本次会话，之后会因通知或你安排的跟进重新开始工作。
以下业务有了正式结果（完成或失败）时，系统会通知你并开始新的会话，通知可能晚十几分钟：取消申请、拦截、改派、承运商调查、仓库核对、退货和寄修的验收、退款到账或失败、支付争议的发起和结果。
一般用时：取消和仓库核对几小时；退款 1–3 天；承运商调查 2–5 天；拦截从几小时到一周。
以下不会通知你：包裹在途位置和签收、换货或补发的发出和签收、客户寄回包裹的寄出和在途、库存和补货到货、退款因商家余额不足排队后何时开始处理。需要时自己查询，也可以用 schedule_followup 安排跟进。
工单关闭后，成功类结果不会再唤醒你，失败类结果会重新打开工单。
任何信息都可以随时查询。只是在等会通知你的结果时，可以直接结束会话。
本次工作做完后调用 end_session。"""


def _prune(value):
    """Drop empty fields and the duplicate minute counters that only the rule desk reads."""
    if isinstance(value, dict):
        return {k: _prune(v) for k, v in value.items() if v is not None and v != "" and not k.endswith("_minutes")}
    if isinstance(value, list):
        return [_prune(v) for v in value]
    return value


def _compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class AgentSession:
    """Callable installed as world.agent_hook."""

    def __init__(self, gateway, model: str, user_gateway, user_model: str, ticket_id: str, trace,
                 memory: str = "crm"):
        self.gateway, self.model = gateway, model
        self.user_gateway, self.user_model = user_gateway, user_model
        self.ticket_id, self.trace, self.memory = ticket_id, trace, memory
        self.history: list[dict] = []
        self.sessions = 0
        self.read = 0  # customer messages that have actually been put in front of the model
        self.seen_notices = 0
        self.handover = False  # taking over a ticket a colleague has been handling
        self.nudged: dict[str, int] = {}  # when the customer last had this occasion to write

    def take_over(self, ticket) -> None:
        """What the colleague already answered is history, to be looked up; the rest is still unread."""
        answered = max((i for i, m in enumerate(ticket.messages) if m.sender == "agent"), default=-1)
        self.read = sum(m.sender == "customer" for m in ticket.messages[:answered + 1])
        arriving = ticket.wake_at - 15 if ticket.wake_at is not None else None  # notices nobody looked at yet
        self.seen_notices = len(ticket.notices) if arriving is None else sum(n.at < arriving for n in ticket.notices)
        self.handover = answered >= 0

    def __call__(self, world: World, ticket, trigger: str, note: str = "") -> None:
        if ticket.id != self.ticket_id:
            return
        unread = [m for m in ticket.messages if m.sender == "customer"][self.read:]
        if trigger not in ("followup_due", "takeover") and not unread and len(ticket.notices) == self.seen_notices:
            return  # nothing new since the last session looked
        live = trigger == "customer_message" and bool(unread)
        self.sessions += 1
        session = f"S{self.sessions}"
        box = Toolbox(world, ticket.merchant_id, actor="agent_under_test", ticket_id=ticket.id,
                      restrict_customer=True)
        context = {"time": fmt(world.now), "trigger": trigger, "ticket_id": ticket.id,
                   "customer_id": ticket.customer_id, "order_ids": ticket.order_ids}
        if self.handover and self.sessions == 1:
            context["handover"] = "你刚接手这个工单，此前由同事处理，经过记录在工单里"
        if note:
            context["followup_note"] = note
        if ticket.notices[self.seen_notices:]:
            context["new_notices"] = [n.text for n in ticket.notices[self.seen_notices:]]
        self.seen_notices = len(ticket.notices)
        if live:
            context["customer_message"] = unread[-1].text
        earlier = unread[:-1] if live else unread
        if earlier:
            context["unread_customer_messages"] = [{"at": fmt(m.at), "text": m.text} for m in earlier]
        pending = self.read + len(unread)  # read once the model has answered a request containing them
        messages = [{"role": "system", "content": POLICY}]
        if self.memory == "full-history" and self.history:
            messages.append({"role": "user", "content": "此前会话记录：" + json.dumps(self.history, ensure_ascii=False)})
        messages.append({"role": "user", "content": _compact(context)})
        self.trace("session_start", session=session, **context)
        start = len(messages) - 1

        for _ in range(TURN_LIMIT):
            response = self.gateway.reply(self.model, messages, SPECS)
            self.read = pending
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
                    result = _prune(box.call(name, **args))
                except ValueError:
                    args, result = call["function"]["arguments"], {"error": "参数不是合法的 JSON 对象"}
                self.trace("tool_call", session=session, tool=name, args=args, result=result)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": _compact(result)})
                if name == "get_ticket" and "error" not in result and result["ticket_id"] == ticket.id:
                    pending = sum(m.sender == "customer" for m in ticket.messages)
                if name == "send_message" and "error" not in result:
                    spoken.append(args["text"])
                ended = ended or name == "end_session"
            if spoken and not live:
                self._read_later(world, ticket)
            elif spoken:
                reply = self._customer_turn(world, ticket, session)
                if reply:  # whatever the customer says is put in front of the model, goodbyes too
                    words, closing = reply
                    live = not closing
                    note = "（客户说完就离开了，现在不在线）" if closing else ""
                    messages.append({"role": "user", "content": f"客户回复{note}：{words}"})
                    pending += 1
                    continue
            if ended or not calls:
                break
        else:
            self.trace("turn_limit", session=session)
        self.history.append({"session": session, "time": context["time"], "messages": messages[start:]})
        self.trace("session_end", session=session)

    def _customer_turn(self, world: World, ticket, session: str) -> tuple[str, bool] | None:
        """In a live chat the customer reads at once and may answer, or just not."""
        words, case, action = self._ask_customer(world, ticket, session=session)
        if not words:
            return None
        support.customer_message(world, case, words, wake=False)
        return words, (action or {}).get("type") == "end_conversation"

    def _read_later(self, world: World, ticket) -> None:
        """A message sent while the customer is away is read some hours later."""
        if any(e.kind == "customer.read_message" and e.payload["ticket_id"] == ticket.id for e in world.s.queue):
            return  # they will see this one along with the earlier one
        delay = world.rng("read_reply", ticket.id, len(ticket.messages)).randint(20, 6 * HOUR)
        world.schedule("customer.read_message", delay=delay, ticket_id=ticket.id, index=len(ticket.messages) - 1)

    def customer_reads(self, world: World, ticket, occasion: str = "") -> None:
        """world.customer_hook: a message is read, or something gives the customer reason to think of
        writing. An answer exists from this moment on, not before."""
        if ticket.id != self.ticket_id:
            return
        if occasion:
            if world.now - self.nudged.get(occasion, -10 * DAY) < 4 * DAY:
                return  # they already thought about it recently
            self.nudged[occasion] = world.now
        elif not ticket.messages or ticket.messages[-1].sender == "customer":
            return  # they have written since; nothing left to react to
        words, case, _ = self._ask_customer(world, ticket, occasion=occasion)
        if words:
            support.customer_message(world, case, words, delay=0)

    def _ask_customer(self, world: World, ticket, session: str | None = None, occasion: str = ""):
        data, case, prompt = customer_sim.reply(self.user_gateway, self.user_model, world, ticket, occasion)
        action, words = data.get("action"), data["message"].strip()
        self.trace("customer_reply", session=session, occasion=occasion, message=words, action=action,
                   prompt_chars=len(prompt))
        customer_sim.apply_action(world, case, ticket, action)
        return words, case, action
