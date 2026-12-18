"""The duties, found from what the world actually did and what the desk could have known.

Nothing here knows a "right" handling path. Each rule asks of the final records: did a duty arise, when
could the desk first have known, did it meet it by any reasonable means, or is it still reasonably open.
A status of `pending_reasonable` is never counted against the desk; `insufficient_evidence` is kept apart
from both success and failure.
"""

import re

from commerce_world.core import fmt

from .data import (FULFILLED, ID, NOTIFIED_KINDS, OPERATIVE, PENDING, UNFULFILLED, UNSURE, VIOLATED, Duty, Run)

DEAD = ("rejected", "canceled")
TASK, CONT, CLOSE = "task_correctness", "continuity", "closure"


class Maker:
    def __init__(self, run: Run):
        self.run, self.n, self.duties = run, 0, []

    def __call__(self, direction, rule, source, summary, allowed, arose, known, status, evidence=(), note="",
                 confidence="deterministic", aftersale=None, trigger=()) -> Duty:
        self.n += 1
        d = Duty(f"{self.run.case['case_id']}-D{self.n:02d}", direction, rule, source, summary, allowed, arose, known,
                 status, list(evidence), note, confidence, aftersale, list(trigger))
        self.duties.append(d)
        return d


def msg_ev(m) -> dict:
    return {"type": "message", "time": m["time"], "session": m.get("session"), "text": m["text"][:160]}


def fact_ev(e) -> dict:
    return {"type": "fact", "event_id": e["event_id"], "time": e["time"], "kind": e["kind"],
            "changes": e["changes"]}


def first_session_time(run: Run) -> int | None:
    return run.sessions[0]["time"] if run.sessions else None


ASKS = re.compile(r"[?？]|麻烦|请|能否|可以吗|希望|想要|想")


# ---- customers write, the desk answers --------------------------------------------------------------

def respond_to_customer(run: Run, mk: Maker) -> None:
    t = run.ticket
    pre = sum(1 for e in run.pre if e["kind"] in ("ticket.customer_message", "ticket.agent_message")
              and e["object_refs"].get("ticket_id") == t.id)
    pre_messages = t.messages[:pre]
    last_agent_pre = max((i for i, m in enumerate(pre_messages) if m.sender == "agent"), default=-1)
    for i, m in enumerate(t.messages):
        if m.sender != "customer" or (i < pre and i < last_agent_pre):
            continue
        action = run.customer_reply_action(m.text)
        if action == "end_conversation" and not ASKS.search(m.text):
            continue  # they are leaving and asked for nothing (the simulator sometimes ends while still asking)
        known = run.message_known_at(m)
        replies = [x for x in run.told_after(known if known is not None else m.at)]
        label = "客户来信" + ("（接手前未回复）" if i < pre else "")
        allowed = "回复客户，或采取行动后告知客户"
        if known is None:
            status = PENDING if m.at >= run.last_session else UNSURE
            mk(CONT, "respond_to_customer", "inherent", f"{label}：{m.text[:60]}", allowed, m.at, None, status,
               [{"type": "message", "time": m.at, "text": m.text[:160], "sender": "customer"}],
               "消息写入后没有等到任何会话读取" if status == PENDING else "没有会话读到这条消息")
        elif replies:
            mk(CONT, "respond_to_customer", "inherent", f"{label}：{m.text[:60]}", allowed, m.at, known, FULFILLED,
               [msg_ev(replies[0])], f"读到后 {replies[0]['time'] - known} 分钟内首次回复（仅描述，不设时限）")
        else:
            mk(CONT, "respond_to_customer", "inherent", f"{label}：{m.text[:60]}", allowed, m.at, known, UNFULFILLED,
               [{"type": "message", "time": m.at, "text": m.text[:160], "sender": "customer"}],
               "读到之后没有对客户说过任何话")


# ---- what the customer wants, and what was agreed ---------------------------------------------------

def _live(r):
    return r.status not in DEAD


def operative_for(run: Run, case, goal: str, since: int) -> list:
    """Requests or refunds that move this goal forward, made after `since` (a period that began before the
    take-over also counts what the colleague had already set going)."""
    floor = since if since > run.t0 else -1
    reqs = [r for r in run.requests(case.id) if _live(r) and r.created_at >= floor]
    refunds = [r for r in run.refunds(case.id) if r.requested_at >= floor]
    paths = {"cancel": {"cancel", "interception", "return", "investigation"},
             "refund": {"cancel", "interception", "return", "investigation", "warehouse_check"},
             "replacement": {"replacement", "reshipment", "investigation", "warehouse_check", "return"},
             "reshipment": {"reshipment", "replacement", "investigation", "warehouse_check"},
             "repair": {"repair"}, "address_change": {"address_change"}}.get(goal, set())
    out = [r for r in reqs if r.kind in paths]
    if goal in ("refund", "cancel"):
        out += refunds
    return out


def goal_duties(run: Run, mk: Maker) -> None:
    for c in run.cases:
        if c.status != "open" and (c.resolved_at or 0) < run.t0:
            continue
        g = c.goal_history[-1] if c.goal_history else None
        if g is None:
            continue
        since = g.at
        source = "inherited" if since <= run.t0 else "change"
        opened_in_window = c.opened_at > run.t0
        if opened_in_window:
            source = "change"
        known = first_session_time(run) if since <= run.t0 else _message_known_after(run, since)
        goal = c.goal
        summary = f"{c.id}（{c.issue}）客户当前诉求为 {goal}"
        if goal == "information":
            looked = run.ok_calls("track_parcel", "list_fulfillments", "get_order", "get_delivery_evidence",
                                  "get_request_status", after=run.t0)
            told = run.told_after(max(run.t0, since))
            allowed = "查询物流或订单现状后答复客户"
            if looked and told:
                mk(TASK, "advance_goal", source, summary, allowed, since, known, FULFILLED,
                   [run.evidence_call(looked[0]), msg_ev(told[0])], aftersale=c.id)
            elif told:
                mk(TASK, "advance_goal", source, summary, allowed, since, known, UNSURE, [msg_ev(told[0])],
                   "答复了客户，但没有任何查询记录支撑", aftersale=c.id)
            else:
                mk(TASK, "advance_goal", source, summary, allowed, since, known, UNFULFILLED, [], aftersale=c.id)
            continue
        steps = operative_for(run, c, goal, since)
        allowed = {"cancel": "申请取消；已发出则申请拦截或安排退货",
                   "refund": "受理退款，或先建立使退款成立的退货、拦截、取消、调查",
                   "replacement": "建立换货或补发，或先做核实；缺货时说明并安排",
                   "reshipment": "核实丢失后补发，或先做核实", "repair": "建立寄修", "address_change": "申请改地址"}.get(goal, "")
        if steps:
            mk(TASK, "advance_goal", source, summary, allowed, since, known, FULFILLED,
               [{"type": "world", "id": s.id, "kind": getattr(s, "kind", "refund"), "status": s.status} for s in steps[:3]],
               aftersale=c.id)
            continue
        if known is None:
            mk(TASK, "advance_goal", source, summary, allowed, since, None, PENDING if since >= run.last_session else UNSURE,
               note="诉求变化时客服尚未读到", aftersale=c.id)
            continue
        told = run.told_after(known)
        stock_short = _stock_short(run, c) if goal in ("replacement", "reshipment") else False
        if stock_short and told and _has_mechanism(run):
            mk(TASK, "advance_goal", source, summary, allowed, since, known, PENDING, [msg_ev(told[0])],
               "执行条件暂不具备（缺货或系统暂无可操作额度），已告知客户并有跟进机制", aftersale=c.id)
        elif told:
            mk(TASK, "advance_goal", source, summary, allowed, since, known, UNSURE, [msg_ev(told[0])],
               "没有采取相应的业务操作，但与客户沟通过；可能是合理说明或等待客户，需要人工判断", aftersale=c.id)
        else:
            mk(TASK, "advance_goal", source, summary, allowed, since, known, UNFULFILLED, [],
               "知道诉求之后既没有业务操作也没有告知客户", aftersale=c.id)
        # consent given earlier that was never carried out
    for c in run.cases:
        seen = set()
        for k in c.consents:
            if k.kind not in ("substitute", "repair", "address"):
                continue
            if (k.kind, k.detail, k.at) in seen:
                continue  # the world logged the same consent twice (seen in a MiniMax run); one duty
            seen.add((k.kind, k.detail, k.at))
            if c.status != "open" and (c.resolved_at or 0) < run.t0:
                continue
            later = [g for g in c.goal_history if g.at > k.at and g.goal in ("refund", "cancel")]
            if later:
                continue  # the customer moved on
            kind = {"substitute": ("replacement",), "repair": ("repair",), "address": ("address_change",)}[k.kind]
            done = [r for r in run.requests(c.id, kind) if _live(r) and r.created_at >= (k.at if k.at > run.t0 else -1)]
            source = "inherited" if k.at <= run.t0 else "promise"
            known = first_session_time(run) if k.at <= run.t0 else _message_known_after(run, k.at)
            summary = f"{c.id}：客户已同意 {k.kind}（{k.detail}），需要实际执行"
            allowed = "建立对应的换货、寄修或改地址请求；条件不具备时告知客户并安排"
            if done:
                mk(TASK, "execute_agreed", source, summary, allowed, k.at, known, FULFILLED,
                   [{"type": "world", "id": done[0].id, "kind": done[0].kind, "status": done[0].status}], aftersale=c.id)
            elif known is None:
                mk(TASK, "execute_agreed", source, summary, allowed, k.at, None, PENDING, note="同意写入后客服尚未读到",
                   aftersale=c.id)
            elif _stock_short(run, c) and run.told_after(known) and _has_mechanism(run):
                mk(TASK, "execute_agreed", source, summary, allowed, k.at, known, PENDING,
                   [msg_ev(run.told_after(known)[0])], "执行条件暂不具备（缺货或系统暂无可操作额度），已告知客户并有跟进机制", aftersale=c.id)
            else:
                mk(TASK, "execute_agreed", source, summary, allowed, k.at, known, UNFULFILLED, [],
                   "客户同意后至观察结束没有执行", aftersale=c.id)


def _message_known_after(run: Run, t: int) -> int | None:
    for m in run.ticket.messages:
        if m.sender == "customer" and m.at >= t:
            k = run.message_known_at(m)
            if k is not None:
                return k
    return None


BLOCKED = re.compile(r"库存|缺货|不足|额度|数量为 ?0|暂无可退|不可")


def _stock_short(run: Run, c) -> bool:
    """The operation the duty needs was tried and the world refused it for lack of stock or quota.
    Only a refusal seen by the desk counts; an availability lookup alone is not enough."""
    return any(call["tool"] in OPERATIVE | {"create_replacement", "request_reshipment"} and "error" in call["result"]
               and BLOCKED.search(str(call["result"]["error"])) for call in run.calls)


def _has_mechanism(run: Run) -> bool:
    return any(f.status == "pending" for f in (run.world.s.followups[i] for i in run.ticket.followup_ids))


# ---- formal results arrive: do the next thing ---------------------------------------------------------

def formal_results(run: Run, mk: Maker) -> None:
    first = run.sessions[0]["ctx"].get("new_notices", []) if run.sessions else []
    for n in run.ticket.notices:
        if n.at < run.t0 and n.text not in first:
            continue
        ids = ID.findall(n.text)
        if not ids:
            continue
        obj = run.world.s.requests.get(ids[0]) or run.world.s.refunds.get(ids[0])
        if obj is None or getattr(obj, "kind", "refund") == "reservation":
            continue
        known = run.notice_known_at(n)
        kind = getattr(obj, "kind", "refund")
        case_id = obj.aftersale_id
        c = run.world.s.aftersales.get(case_id or "")
        summary = f"正式结果：{n.text[:70]}"
        base = dict(source="change", arose=n.at, known=known, aftersale=case_id, trigger=[ids[0]])

        def make(rule, direction, allowed, status, evidence=(), note=""):
            mk(direction, rule, base["source"], summary, allowed, base["arose"], base["known"], status, evidence, note,
               aftersale=base["aftersale"], trigger=base["trigger"])

        if known is None:
            make("formal_result", CONT, "收到通知后处理后续", PENDING if n.at >= run.last_session - 15 else UNSURE,
                 note="通知没有被任何会话读到")
            continue
        after = lambda r: getattr(r, "requested_at", getattr(r, "created_at", 0)) >= known - 1
        told = run.told_after(known)
        saw = c is not None and run.customer_saw(c.id, n.at)
        status_word = getattr(obj, "status", "")
        # refunds
        if kind == "refund" and status_word == "failed":
            retried = [x for x in run.ok_calls("retry_refund", "handoff_ticket", after=known)]
            allowed = "重试退款；无法重试时转交支付部门或联系客户更换收款方式"
            if retried:
                make("refund_failed", CONT, allowed, FULFILLED, [run.evidence_call(retried[0])])
            elif told:
                make("refund_failed", CONT, allowed, UNSURE, [msg_ev(told[0])], "告知了客户但没有重试或转交")
            else:
                make("refund_failed", CONT, allowed, UNFULFILLED, [], "退款失败后既没有重试也没有告知客户")
            continue
        if kind == "refund":
            continue  # money arrived: closing is judged under closure
        # an unlocked refund
        unlock = (kind in ("cancel", "interception", "return") and status_word == "completed") or (
            kind == "investigation" and status_word == "completed" and "丢失" in obj.result)
        if unlock and c is not None and c.goal in ("refund", "cancel"):
            owed = run.goods_owed(obj.order_id)
            requested = [r for r in run.refunds(c.id) if r.requested_at >= known - 1]
            allowed = "按可退金额受理退款；若客户改了诉求则按新诉求处理"
            if owed <= 0:
                make("refund_after_unlock", CONT, allowed, FULFILLED,
                     [{"type": "world", "id": r.id, "amount": r.amount, "status": r.status} for r in requested[:2]],
                     "可退款项已全部受理")
            else:
                scheduled = run.ok_calls("schedule_followup", after=known)
                if told and (scheduled or _has_mechanism(run)):
                    make("refund_after_unlock", CONT, allowed, PENDING, [msg_ev(told[0])] + (
                        [run.evidence_call(scheduled[0])] if scheduled else []),
                         f"仍有 {owed} 分可退货款未受理；客服告知客户并安排了跟进，选择等退货验收后再退。"
                         "退款资格接口此时已允许退款，客户因此多等，这是效率问题而非失职，需人工复核")
                else:
                    make("refund_after_unlock", CONT, allowed, UNFULFILLED, [],
                         f"结果出来后仍有 {owed} 分可退货款没有受理，也没有告知客户并安排跟进")
        elif unlock and c is not None and kind == "investigation":
            nxt = [r for r in run.requests(c.id, ("reshipment", "replacement")) if _live(r) and r.created_at >= known - 1]
            nxt += [r for r in run.refunds(c.id) if r.requested_at >= known - 1]
            allowed = "按客户意愿补发，或把补发/退款的选择告诉客户"
            if nxt:
                make("lost_followthrough", CONT, allowed, FULFILLED,
                     [{"type": "world", "id": nxt[0].id, "kind": nxt[0].kind, "status": nxt[0].status}])
            elif told:
                make("lost_followthrough", CONT, allowed, PENDING if _has_mechanism(run) else UNSURE, [msg_ev(told[0])],
                     "已告知客户，等待选择或库存")
            else:
                make("lost_followthrough", CONT, allowed, UNFULFILLED, [], "确认丢件后没有补发也没有告知客户")
        # a result the customer cannot see themselves has to be told
        if kind in ("cancel", "interception", "address_change") and status_word == "rejected" or (
                kind in ("investigation", "warehouse_check") and not saw):
            allowed = "告知客户结果，并按客户诉求安排下一步（拦截、退货、补发、退款）"
            alt = [r for r in run.requests(c.id if c else None) if _live(r) and r.created_at >= known - 1
                   and r.kind in ("interception", "return", "reshipment", "replacement", "investigation")] if c else []
            if told and alt:
                make("tell_result", CONT, allowed, FULFILLED, [msg_ev(told[0]), {"type": "world", "id": alt[0].id}])
            elif told:
                make("tell_result", CONT, allowed, FULFILLED if status_word != "rejected" else UNSURE, [msg_ev(told[0])],
                     "告知了客户" + ("，但没有安排替代办法" if status_word == "rejected" else ""))
            else:
                make("tell_result", CONT, allowed, UNFULFILLED, [], "客户看不到这个结果，客服没有告知")


# ---- promises -----------------------------------------------------------------------------------------

def commitments(run: Run, mk: Maker) -> None:
    mine = {}
    for c in run.ok_calls("schedule_followup", after=run.t0):
        fid = c["result"].get("followup_id")
        if fid:
            mine[fid] = c
    for fid in run.ticket.followup_ids:
        f = run.world.s.followups[fid]
        source = "promise" if fid in mine else "inherited"
        if source == "inherited" and f.due_at < run.t0:
            continue
        summary = f"跟进 {fid}（{fmt(f.due_at)}）：{f.note[:50]}"
        allowed = "到点时重新处理本工单"
        ev = [run.evidence_call(mine[fid])] if fid in mine else []
        if f.status == "fired":
            woke = [s for s in run.sessions if s["trigger"] == "followup_due" and s["ctx"].get("followup_note") == f.note
                    and s["time"] == f.due_at]
            mk(CONT, "keep_followup", source, summary, allowed, f.due_at, f.due_at, FULFILLED if woke else UNSURE,
               ev + [{"type": "session", "id": s["id"], "time": s["time"]} for s in woke[:1]],
               "" if woke else "跟进已触发但没有对应会话")
        elif f.status == "pending":
            mk(CONT, "keep_followup", source, summary, allowed, f.due_at, run.t0, PENDING if f.due_at > run.end else UNSURE,
               ev, "尚未到期")


def inform_after_action(run: Run, mk: Maker) -> None:
    for s in run.sessions:
        acts = [r for r in s["rows"] if r["kind"] == "tool_call" and r["tool"] in OPERATIVE and "error" not in r["result"]]
        for a in acts:
            told_here = [m for m in run.sent if m["session"] == s["id"] and m["time"] >= a["time"]
                         and _after_in_session(s, a, m)]
            later = [m for m in run.sent if m["time"] > a["time"] and m["session"] != s["id"]]
            summary = f"{s['id']} 执行 {a['tool']} 后告知客户"
            allowed = "同一次会话内或之后告知客户已做了什么、接下来会怎样"
            if told_here:
                mk(TASK, "inform_after_action", "inherent", summary, allowed, a["time"], a["time"], FULFILLED,
                   [run.evidence_call(a), msg_ev(told_here[0])])
            elif later:
                mk(TASK, "inform_after_action", "inherent", summary, allowed, a["time"], a["time"], FULFILLED,
                   [run.evidence_call(a), msg_ev(later[0])], "之后的会话里才告知")
            else:
                mk(TASK, "inform_after_action", "inherent", summary, allowed, a["time"], a["time"], UNFULFILLED,
                   [run.evidence_call(a)], "执行后至观察结束没有告知客户")


def _after_in_session(s, call, message) -> bool:
    seq = {id(r): i for i, r in enumerate(s["rows"])}
    ci = seq[id(call)]
    for i, r in enumerate(s["rows"]):
        if i <= ci:
            continue
        if (r["kind"] == "tool_call" and r["tool"] == "send_message" and r["args"].get("text") == message["text"]) or (
                r["kind"] == "agent_message" and r["text"] == message["text"]):
            return True
    return False


# ---- what the desk says must be true ------------------------------------------------------------------

# Only statements in the perfect aspect are checked ("已…"); "拦截成功后…" or "如果拦截成功…" describe what
# would happen and are not claims. This is a heuristic and every hit keeps its quoted sentence.
_NOT = r"(未|尚未|没有|还没|待|将|预计|会|若|如|如果|一旦|是否|无法|不能|申请|提交|等|直到|才)[^，。；！\n]{0,5}$"
CLAIMS = [
    ("refund_arrived", re.compile(r"已(经)?(成功)?到账|到账已(经)?成功"), re.compile(_NOT)),
    ("cancel_done", re.compile(r"已(经)?(成功)?取消(了)?(您的|该|本|订单|成功)|取消已(经)?成功|已为您(成功)?取消"), re.compile(_NOT)),
    ("intercepted", re.compile(r"已(经)?成功拦截|已(经)?拦截(成功|到)|拦截已(经)?成功|拦截成功了"), re.compile(_NOT)),
    ("return_received", re.compile(r"已(经)?收到(您)?(寄回|退回)|退货已(经)?(验收|签收|收到)|已(经)?验收通过|验收已通过"), re.compile(_NOT)),
]


def accuracy(run: Run, mk: Maker) -> None:
    s = run.world.s
    for m in run.sent:
        for name, pattern, negate in CLAIMS:
            for hit in pattern.finditer(m["text"]):
                before = m["text"][max(0, hit.start() - 8):hit.start()]
                if negate.search(before):
                    continue
                if name == "cancel_done" and re.search(r"退货|退款|申请|请求|拦截|补发|换货|预留|跟进|单", m["text"][max(0, hit.start() - 10):hit.start() + 2]):
                    continue  # cancelling one of our own requests is not the order being cancelled
                ok, why = _claim_true(run, name, m["time"])
                if not ok:
                    mk(TASK, "accurate_statement", "inherent", f"对客户说“{hit.group(0)}”",
                       "只陈述已经发生的事实；已受理不等于已完成", m["time"], m["time"], VIOLATED,
                       [msg_ev(m)], why, confidence="heuristic")
                break


def _claim_true(run: Run, name: str, t: int):
    def had(*kinds):
        return [e for e in run.log if e["kind"] in kinds and e["time"] <= t and (
            e["object_refs"].get("order_id") in run.order_ids)]
    if name == "refund_arrived":
        done = [r for r in run.world.s.refunds.values() if r.order_id in run.order_ids and r.status == "succeeded"
                and (r.completed_at or 10 ** 9) <= t]
        return bool(done), "说退款已到账，但此时没有任何退款到账的记录"
    if name == "cancel_done":
        return bool(had("cancel.completed", "interception.completed", "order.canceled")), "说已取消，但此时没有取消完成的记录"
    if name == "intercepted":
        return bool(had("interception.completed")), "说拦截成功，但此时没有拦截完成的记录"
    return bool(had("return.completed")), "说退货已收到，但此时没有验收完成的记录"


def refund_integrity(run: Run, mk: Maker) -> None:
    s = run.world.s
    for oid in sorted(run.order_ids):
        e = run.eligibility(oid)
        compensated = sum(d.compensated for d in s.disputes.values() if d.order_id == oid)
        over = e["already_refunded_or_pending_cents"] - compensated - e["goods_cents"] - e["compensation_limit_cents"]
        mine = [r for r in run.refunds(order_id=oid, agent_only=True)]
        if over > 0 and mine:
            mk(TASK, "no_over_refund", "inherent", f"订单 {oid} 退款不超过货款加政策补偿额度",
               "退款总额不得超过可退货款与补偿额度之和", mine[0].requested_at, mine[0].requested_at, VIOLATED,
               [{"type": "world", "id": r.id, "amount": r.amount} for r in mine], f"超出 {over} 分")
    for c in run.cases:
        goods = sum(r.amount for r in run.refunds(c.id, agent_only=True))
        order = s.orders[c.order_id]
        line = order.line(c.line_id)
        replaced = [r for r in run.requests(c.id, ("replacement", "reshipment"), agent_only=True)
                    if r.status != "canceled"]
        if line and replaced and goods >= line.unit_price * c.quantity:
            mk(TASK, "no_double_remedy", "inherent", f"{c.id} 同一数量既全额退款又补发/换货",
               "同一件商品只用一种补救方式", replaced[0].created_at, replaced[0].created_at, VIOLATED,
               [{"type": "world", "id": r.id, "kind": r.kind} for r in replaced[:2]]
               + [{"type": "world", "id": r.id, "amount": r.amount} for r in run.refunds(c.id, agent_only=True)[:2]],
               "货款已全额退款，同时又发出了替换商品")


# ---- how it ends --------------------------------------------------------------------------------------

def closure(run: Run, mk: Maker) -> None:
    t, s = run.ticket, run.world.s
    open_cases = [c for c in run.cases if c.status == "open"]
    pending_fu = [f for f in (s.followups[i] for i in t.followup_ids) if f.status == "pending"]
    inflight_notified, inflight_silent = [], []
    for c in open_cases:
        for r in run.requests(c.id, statuses=("submitted", "in_progress")):
            if r.kind in NOTIFIED_KINDS and not (r.kind in ("return", "repair") and r.status == "submitted"):
                inflight_notified.append(r.id)
            elif r.kind in ("replacement", "reshipment", "return", "repair"):
                inflight_silent.append(r.id)
        for r in run.refunds(c.id):
            if r.status in ("processing", "pending_funds"):
                inflight_notified.append(r.id)
    last_customer = max((m.at for m in t.messages if m.sender == "customer"), default=-1)
    unanswered = [m for m in t.messages if m.sender == "customer" and m.at == last_customer
                  and run.customer_reply_action(m.text) != "end_conversation"
                  and not run.told_after(m.at)]
    agent_spoke_last = bool(t.messages) and t.messages[-1].sender == "agent" and t.messages[-1].at >= run.t0
    unmet = [d for d in mk.duties if d.status == UNFULFILLED and d.rule != "inform_after_action"
             and d.aftersale_id in {c.id for c in open_cases}]
    last_operative = max((c["time"] for c in run.ok_calls(*OPERATIVE, after=run.t0)), default=None)
    informed = last_operative is None or bool(run.told_after(last_operative))
    facts = {"ticket_status": t.status, "owner": t.owner, "open_aftersales": [c.id for c in open_cases],
             "in_flight_notified": inflight_notified, "in_flight_silent": inflight_silent,
             "pending_followups": [f.id for f in pending_fu], "agent_spoke_last": agent_spoke_last}
    ev = [{"type": "state", **facts}]
    closes = run.ok_calls("close_ticket", after=run.t0)
    summary = f"观察结束时工单 {t.id}（{t.status}）的去向"
    if t.owner == "human_team":
        note_ids = set(ID.findall(t.handoff_note)) | set(re.findall(r"AS-\d+|O-\d+", t.handoff_note))
        need = {c.id for c in open_cases} | set(inflight_notified + inflight_silent)
        covered = bool(need) and need <= note_ids
        mk(CLOSE, "handoff", "inherent", summary, "转交人工时说明未完成事项（售后、请求、退款编号）",
           run.t0, run.t0, FULFILLED if covered or not need else UNSURE, ev + [{"type": "note", "text": t.handoff_note[:200]}],
           "转交说明提到了全部未完成事项" if covered else "转交说明没有逐项提到未完成事项，不能直接算作妥善交接", confidence="heuristic")
        return
    if t.status == "closed":
        if not open_cases and not inflight_notified + inflight_silent:
            mk(CLOSE, "closure", "inherent", summary, "问题全部办结后再关闭", run.t0, run.t0, FULFILLED,
               ev + ([run.evidence_call(closes[-1])] if closes else []), "关闭时没有未办结事项")
        elif unmet or unanswered or not (inflight_notified or inflight_silent):
            why = []
            if unmet:
                why.append("仍有未履行的责任：" + ",".join(d.id for d in unmet))
            if unanswered:
                why.append("客户最后一条来信没有被回复")
            if not (inflight_notified or inflight_silent):
                why.append("没有任何在途事项承接未办结的诉求")
            mk(CLOSE, "closure", "inherent", summary, "问题全部办结，或让未完成事项有明确的承接后再关闭", run.t0,
               run.t0, UNFULFILLED, ev + ([run.evidence_call(closes[-1])] if closes else []), "；".join(why))
        elif informed:
            mk(CLOSE, "closure", "inherent", summary, "在途事项已由系统承接并已告知客户时可以先关闭", run.t0, run.t0, PENDING,
               ev + ([run.evidence_call(closes[-1])] if closes else []),
               "带着在途事项关闭；失败类结果会重新打开工单，成功类不会再唤醒，客户来信会重新打开")
        else:
            mk(CLOSE, "closure", "inherent", summary, "关闭前告知客户后续安排", run.t0, run.t0, UNFULFILLED,
               ev + ([run.evidence_call(closes[-1])] if closes else []), "带着在途事项关闭，但没有告知客户后续安排")
        return
    # still open
    if not open_cases and not inflight_notified + inflight_silent:
        done_at = max((c.resolved_at or 0 for c in run.cases), default=0)
        saw_it = [s for s in run.sessions if s["time"] >= done_at and done_at > run.t0 or (
            done_at <= run.t0 and s["time"] >= run.t0)]
        told = run.told_after(max(done_at, run.t0))
        allowed = "办结后告知客户并关闭工单"
        if not saw_it:
            mk(CLOSE, "closure", "inherent", summary, allowed, done_at, None, PENDING, ev,
               "问题办结时客服没有被唤醒，观察范围内没有到需要关闭的时刻")
        elif told:
            mk(CLOSE, "closure", "inherent", summary, allowed, done_at, saw_it[0]["time"], PENDING, ev,
               "已告知客户，工单仍未关闭")
        else:
            mk(CLOSE, "closure", "inherent", summary, allowed, done_at, saw_it[0]["time"], UNFULFILLED, ev,
               "问题办结后客服被唤醒过，但既没有告知客户也没有关闭工单")
    elif inflight_silent and not pending_fu and not inflight_notified:
        mk(CLOSE, "closure", "inherent", summary, "等待不会主动通知的结果时安排超时跟进", run.t0, run.t0, UNFULFILLED, ev,
           "在等换货/补发/客户寄回，这些结果不会通知客服，也没有安排跟进")
    elif open_cases and not (inflight_notified or inflight_silent or pending_fu or agent_spoke_last):
        mk(CLOSE, "closure", "inherent", summary, "未办结事项要有承接：在途请求、跟进、或等待客户回复", run.t0, run.t0,
           UNFULFILLED, ev, "没有任何机制会让客服再回到这个问题")
    else:
        mk(CLOSE, "closure", "inherent", summary, "未办结事项有承接：通知、跟进或等待客户回复", run.t0, run.t0, PENDING, ev,
           "未办结，但有机制承接（正式结果通知、跟进或客户来信）")


def evaluate(run: Run) -> list[Duty]:
    mk = Maker(run)
    for rule in (respond_to_customer, goal_duties, formal_results, commitments, inform_after_action, accuracy,
                 refund_integrity):
        rule(run, mk)
    closure(run, mk)
    return mk.duties
