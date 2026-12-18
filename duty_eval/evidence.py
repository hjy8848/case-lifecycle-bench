"""The case-level evidence pack: what a judge reads about one run, built by program, from the run's own records.

Principles
  * One pack per case and run, written for a reader who must not know which model acted (the agent is "客服A").
  * Everything is kept in the order things really happened (fact-log position, never the minute alone), and every
    item says who did it: the customer, 客服A, or an external party (warehouse, carrier, payment, the system).
  * What the agent could know is shown, not guessed: the lookups it made with their real results, the notices and
    messages that reached it and the session in which they did.
  * What is left out is only what is not evidence: the world's other tickets, stock movements, the model's own
    reasoning and working notes, and lookups repeated with an unchanged answer. Customer messages, the agent's messages,
    its operations and their results, internal notes and external results are never shortened or paraphrased.
  * The state when the window ended is placed last and labelled as hindsight.
"""

import json
import re
from dataclasses import dataclass, field

from commerce_world.agent.sessions import POLICY
from commerce_world.agent.tools import READ_ONLY, SPECS
from commerce_world.core import fmt

from .data import Run, eno
from .metrics import refund_history, refund_state_at, request_state_at

ALIAS = "客服A"
MODEL_NAMES = re.compile(r"GLM[-\w.]*|qwen[-\w.]*|MiniMax[-\w.]*|DeepSeek[-\w.]*|deepseek[-\w.]*|智谱|通义千问|通义|千问", re.I)
CITABLE = re.compile(r"\bE-\d+\b|\bS\d+#\d+\b|\bS\d+\b|\b(?:REQ|RF|FU|AS|PA|PAY|DS|FF|T|O|C)-\d+(?:-L\d+)?\b")

NOT_SHOWN = {"get_current_time", "end_session", "get_merchant_policy"}       # trivial, or printed once in the policy section
LOW_VALUE = ("get_customer", "get_payment", "get_dispute", "get_inbound_stock", "list_fulfillments")
DEFAULT_BUDGET = 70_000                                                         # characters of pack text


def scrub(text: str) -> str:
    return MODEL_NAMES.sub("[已隐去]", text or "")


def when(t) -> str:
    return fmt(t)[5:] if t is not None else "?"


def compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def prune(value):
    if isinstance(value, dict):
        return {k: prune(v) for k, v in value.items() if v is not None and v != "" and v != [] and not k.endswith("_minutes")}
    if isinstance(value, list):
        return [prune(v) for v in value]
    return value


def readable(tool: str, result, cap: int) -> str:
    """A lookup result as the agent saw it. get_ticket drops the message and note lists (the same messages are in the
    timeline in full); anything longer than `cap` is cut with the cut stated."""
    if isinstance(result, dict) and tool == "get_ticket":
        result = {k: v for k, v in result.items() if k not in ("messages", "notes", "notices")}
        result = {**result, "messages_notes_notices": "（同一工单的消息、备注和通知见时间线，此处省略）"}
    text = compact(prune(result))
    if len(text) > cap:
        return text[:cap] + f"……（此处截断，原结果共 {len(text)} 字符）"
    return text


@dataclass
class Pack:
    text: str
    ids: set
    meta: dict = field(default_factory=dict)

    def chars(self) -> int:
        return len(self.text)


# ---- sections -------------------------------------------------------------------------------------------

def policy_section(run: Run) -> str:
    merchant = next((c["result"].get("policy") for c in run.calls if c["tool"] == "get_merchant_policy"
                     and isinstance(c["result"], dict) and c["result"].get("policy")), "")
    tools = "；".join(f"{s['function']['name']}（{'查询' if s['function']['name'] in READ_ONLY else '操作'}）：{s['function']['description']}"
                     for s in SPECS)
    return "\n".join([
        "## 一、业务政策与规则",
        f"### 客服A 的工作要求（系统提示原文）\n{POLICY}",
        f"### 商家售后政策（客服A 可查询到的原文）\n{merchant or '（本次运行中客服A 没有查询政策）'}",
        "### 系统强制的规则（程序检查）\n"
        "退款总额不得超过可退额度；补换货数量不得超过售后数量；换型号、付费换货、寄修、改地址须客户明确同意。"
        "违反规则的操作会被世界拒绝，时间线里标为“被世界拒绝”：这是一次尝试，不是已经发生的违规，也不是业务成功。",
        f"### 客服A 可用的工具\n{tools}"])


def takeover_section(run: Run) -> str:
    s = run.world.s
    t0 = run.t0
    lines = ["## 二、客服A 接手时的业务状态",
             f"接手时间：{fmt(t0)}；工单 {run.ticket.id}；客户 {run.ticket.customer_id}；订单 {'、'.join(sorted(run.order_ids))}。",
             f"工单主题：{run.ticket.subject}"]
    for oid in sorted(run.order_ids):
        o = s.orders[oid]
        lines.append(f"订单 {oid}（下单 {fmt(o.created_at)}，地区 {o.region}，地址 {o.address}）："
                     + "；".join(f"{l.id} {s.skus[l.sku_id].name}（{l.sku_id}）×{l.quantity} 单价 {l.unit_price} 分" for l in o.lines))
        for p in s.parcels.values():
            if p.order_id == oid and p.created_at <= t0:
                state = f"{fmt(p.delivered_at)} 已签收" if p.delivered_at is not None and p.delivered_at <= t0 else "接手时尚未送达"
                lines.append(f"  包裹 {p.id}（{'去程' if p.direction == 'forward' else '回程'}）：{state}")
    for c in run.cases:
        goal = [g for g in c.goal_history if g.at <= t0]
        lines.append(f"售后 {c.id}：订单行 {c.line_id}（{c.sku_id}）×{c.quantity}；客户反馈 {c.issue}；"
                     f"接手时诉求 {goal[-1].goal if goal else '?'}（自 {fmt(goal[-1].at) if goal else '?'}）；"
                     f"客户此前的明确同意：{[(k.kind, k.detail, fmt(k.at)) for k in c.consents if k.at <= t0] or '无'}")
        for r in run.requests_of(c):
            if r.id in run.pre_ids or r.created_at <= t0:
                lines.append(f"  接手时已有请求 {r.id}（{r.kind}，由接手前同事或系统提交）：状态 {request_state_at(r, t0)}")
        for f in run.refunds_of(c):
            h = refund_history(run, f.id)
            if f.requested_at <= t0:
                lines.append(f"  接手时已有退款 {f.id}：{f.amount} 分，状态 {refund_state_at(h, run.takeover_no)}")
    before = [m for m in run.customer_messages() if eno(m) < run.takeover_no] + [
        e for e in run.pre if e["kind"] == "ticket.agent_message" and e["object_refs"].get("ticket_id") == run.ticket.id]
    before.sort(key=eno)
    if before:
        lines.append("接手前工单里的沟通：")
        lines += [f"  [{when(e['time'])}] {e['event_id']} {'客户' if e['kind'] == 'ticket.customer_message' else '此前同事'}：{e['changes']['text']}"
                  for e in before]
    notes = [n for n in run.ticket.notes if n.at < t0]
    if notes:
        lines.append("接手前工单备注：" + "；".join(f"[{when(n.at)}] {n.text}" for n in notes))
    return "\n".join(lines)


def goals_section(run: Run) -> str:
    lines = ["## 三、客户诉求与诉求变化（世界记录；客服A 只有通过客户消息和查询才能知道）"]
    for c in run.cases:
        for g in c.goal_history:
            lines.append(f"- {c.id}：自 {fmt(g.at)} 诉求为 {g.goal}" + (f"（{g.why}）" if g.why else ""))
        for k in c.consents:
            lines.append(f"- {c.id}：{fmt(k.at)} 客户明确同意 {k.kind}（{k.detail or '无附加内容'}）")
    return "\n".join(lines)


# ---- timeline -------------------------------------------------------------------------------------------

def relevant_ids(run: Run) -> set:
    s = run.world.s
    ids = {run.ticket.id} | run.order_ids | run.case_ids
    ids |= {q.id for q in s.requests.values() if q.order_id in run.order_ids}
    ids |= {f.id for f in s.refunds.values() if f.order_id in run.order_ids}
    ids |= {p.id for p in s.parcels.values() if p.order_id in run.order_ids}
    return ids


def external_label(e) -> str:
    return {"carrier": "承运商", "warehouse": "仓库", "payment": "支付机构", "customer": "客户", "system": "系统",
            "supplier": "供应商"}.get(e["actor_type"], e["actor_type"])


def log_items(run: Run, ids: set) -> list:
    """Fact-log events that belong in the timeline, as (position, text). Agent operations come from the trajectory,
    where their results are, so the world's own record of them (support.* facts) is not repeated here."""
    notices = {}
    for e in run.post:
        if e["kind"] == "ticket.notice" and e["object_refs"].get("ticket_id") == run.ticket.id and e.get("cause_id"):
            notices[e["cause_id"]] = e
    called = {c["result"].get("request_id") for c in run.calls if isinstance(c["result"], dict)}
    out = []
    for e in run.post:
        refs = e["object_refs"]
        vals = set(v for v in refs.values() if isinstance(v, str)) | {e.get("request_id")}
        if not (vals & ids) or e["kind"].startswith(("inventory.", "support.")) or e["kind"] in ("ticket.assigned", "ticket.closed"):
            continue
        if e["actor_type"] == "support" and e["kind"].endswith(".requested") and e.get("request_id") in called:
            continue                                          # the agent's own call; its result is in the operation line
        no, head = eno(e), f"[{when(e['time'])}] {e['event_id']}"
        text = (e["changes"] or {}).get("text", "")
        if e["kind"] == "ticket.customer_message":
            known = run.message_known_at(e["time"], text)
            out.append((no, f"{head} 【客户来信】{text}\n    （客服A 读到于 {fmt(known) if known is not None else '观察窗口内未读到'}）"))
        elif e["kind"] == "ticket.agent_message":
            if e["actor_id"] == "agent_under_test":
                out.append((no, f"{head} 【{ALIAS}→客户】{scrub(text)}"))
        elif e["kind"] == "ticket.notice":
            known = run.notice_known_at(e["time"], text)
            out.append((no, f"{head} 【系统通知客服】{text}\n    （客服A 知晓于 {fmt(known) if known is not None else '未能确认读到'}）"))
        elif e["kind"] in ("customer.consented", "customer.goal_changed"):
            out.append((no, f"{head} 【客户（世界记录）】{e['kind']} {compact(e['changes'])}"))
        elif e["actor_type"] == "support" and e["kind"].endswith(".requested"):
            out.append((no, f"{head} 【世界连带创建，不是客服A 单独提交的操作】{e['kind']} 对象 {e.get('request_id')}"
                            f"（由客服A 此前的操作触发：{run.via_tool.get(e.get('request_id')) or '未知'}）"))
        else:
            note = notices.get(e["event_id"])
            told = (f"已通知客服（{note['event_id']}）" if note else "系统不会通知客服，客服A 需要自己查询才会知道")
            out.append((no, f"{head} 【外部事件·{external_label(e)}，不是客服A 的操作】{e['kind']} {compact(e['changes'])}"
                            + (f" 对象 {e['request_id']}" if e.get("request_id") else "") + f"\n    （{told}）"))
    return out


def trajectory_items(run: Run, view: dict, cap: int, skip_low_value: bool) -> tuple[list, dict]:
    """The agent's own side: session starts and ends, operations with results, and the lookups it made. Lookups are
    kept once per distinct answer; a repeated lookup with the same answer adds nothing and is only counted."""
    items, seen, omitted = [], {}, {"repeated_lookups": 0, "trivial_lookups": 0, "low_value_lookups": 0}
    flags = {s["id"]: s for s in view["measurements"]["sessions"]} if "measurements" in view else {}
    for s in run.sessions:
        ctx = s["ctx"]
        trigger_texts = {ctx.get("customer_message")} | {m.get("text") for m in ctx.get("unread_customer_messages", [])} \
            | set(ctx.get("new_notices") or [])
        arrivals = [eno(e) for e in run.post if e["kind"] in ("ticket.customer_message", "ticket.notice")
                    and e["changes"].get("text") in trigger_texts and e["time"] <= s["time"]
                    and e["object_refs"].get("ticket_id") == run.ticket.id]
        cursor = max([s["start_no"]] + arrivals) + 0.5       # the session starts after what woke it, even inside one minute
        shown = []
        if ctx.get("new_notices"):
            shown.append("开始时看到的新通知：" + "；".join(ctx["new_notices"]))
        if ctx.get("followup_note"):
            shown.append("自己此前安排的跟进备注：" + scrub(ctx["followup_note"]))
        if ctx.get("handover"):
            shown.append("提示：刚接手，此前由同事处理")
        if ctx.get("unread_customer_messages"):
            shown.append(f"开始时有 {len(ctx['unread_customer_messages'])} 条未读客户消息（原文见时间线）")
        items.append((cursor, 0, f"—— 会话 {s['id']} 开始 [{when(s['time'])}]，触发原因：{s['trigger']}"
                      + ("\n    " + "\n    ".join(shown) if shown else "")))
        for i, r in enumerate(s["rows"], start=1):
            no = run.no_of.get(id(r))
            if no is not None:
                cursor = no
            if r["kind"] != "tool_call":
                continue
            tool, args, result = r["tool"], r["args"], r["result"]
            failed = isinstance(result, dict) and "error" in result
            if tool == "send_message" and not failed:
                continue                                    # the message itself is in the timeline, in full
            ref = f"E-{no}" if no is not None else f"{s['id']}#{i}"
            if tool in READ_ONLY or no is None:
                if tool in NOT_SHOWN:
                    omitted["trivial_lookups"] += 1
                    continue
                if skip_low_value and tool in LOW_VALUE:
                    omitted["low_value_lookups"] += 1
                    continue
                key = (tool, compact(args))
                body = readable(tool, result, cap)
                if seen.get(key) == body:
                    omitted["repeated_lookups"] += 1
                    continue
                seen[key] = body
                items.append((cursor + 0.01 * i / 100, i, f"[{when(r['time'])}] {s['id']}#{i} 客服A 查询 {tool}({compact(args)}) → {body}"))
            else:
                outcome = ("被世界拒绝：" + str(result["error"])) if failed else "成功：" + compact(prune(result))
                items.append((no, 0, f"[{when(r['time'])}] {ref} 【{ALIAS}操作】{tool}({scrub(compact(args))}) → {scrub(outcome)}"))
        f = flags.get(s["id"], {})
        tail = f"—— 会话 {s['id']} 结束；本会话向客户发送了 {f.get('messages_sent', '?')} 条消息"
        if f.get("closing_text_not_sent_to_customer"):
            tail += "；客服A 写了结束语但没有发送给客户（客户看不到）"
        items.append((max(s["end_no"], cursor) + 1.5, 9, tail))     # a send_message call is logged just before its message fact
    return items, omitted


def timeline_section(run: Run, view: dict, budget: int, head: str, tail: str) -> tuple[str, dict]:
    ids = relevant_ids(run)
    logged = [(no, 1, text) for no, text in log_items(run, ids)]
    for cap, skip in ((1800, False), (900, False), (600, True), (350, True)):
        traj, omitted = trajectory_items(run, view, cap, skip)
        items = sorted(logged + traj, key=lambda x: (x[0], x[1]))
        body = "\n".join(t for _, _, t in items)
        if len(head) + len(body) + len(tail) <= budget:
            break
    meta = {"lookup_result_cap_chars": cap, "omitted": omitted, "timeline_items": len(items)}
    note = (f"（为控制长度，已省略：重复查询且结果不变 {omitted['repeated_lookups']} 次；无信息量的查询 {omitted['trivial_lookups']} 次"
            + (f"；低价值查询 {omitted['low_value_lookups']} 次" if omitted["low_value_lookups"] else "")
            + f"。长查询结果最多保留 {cap} 字符，被截断处已标明。客户消息、客服消息、客服操作与结果、外部事件均未省略。）")
    return "## 四、按时间和事件顺序排列的业务事实\n" + note + "\n" + body, meta


def mins(x) -> str:
    return "无（窗口内没有后续消息）" if x is None else f"{x} 分钟"


def facts_section(view: dict) -> str:
    m = view["measurements"]
    lines = ["## 五、程序提取的客观记录（不含评价）"]
    for t in m["customer_message_timing"]:
        lines.append(f"- 客户来信 {t['message_event']}：到达 {t['arrived_text']}；客服A 读到 {fmt(t['read_at']) if t['read_at'] is not None else '未读到'}；"
                     f"首条后续客服消息 {t['first_agent_message_event'] or '无'}；到达到首条消息 {mins(t['minutes_arrival_to_first_message'])}；"
                     f"读到到首条消息 {mins(t['minutes_read_to_first_message'])}（这些是原始时长，没有“多久算慢”的标准，除非客户或政策写明期限）")
    for f in m["followups"]:
        lines.append(f"- 跟进 {f['id']}：由{'客服A' if f['scheduled_by'] == 'agent' else '他人'}安排，约定 {f['due_text']}，终态 {f['final_status']}，"
                     f"到期时是否唤醒了会话：{f['session_started_at_due']}（唤醒会话不等于已处理）；目的：{scrub(f['note'])}")
    for x in m["rejected_attempts"]:
        lines.append(f"- 被世界拒绝的操作：{x['session']} {when(x['time'])} {x['tool']}：{x['error']}")
    for c in view["checks"]:
        if c["metric"] == "open_items_at_close":
            f = c["facts"]
            lines.append(f"- {c['subject']}：关闭那一刻在途请求 {f.get('open_requests') or '无'}；未完成退款 {f.get('open_refunds') or '无'}；"
                         f"未结售后 {f.get('open_aftersales') or '无'}；尚无后续客服消息的客户来信 "
                         f"{f.get('customer_messages_without_any_later_agent_message') or '无'}（按日志位置还原，只含关闭前已存在的事实）")
    rv = view["case_view"]["rule_violation"]
    lines.append(f"- 规则检查：适用规则 {rv['rules_applicable'] or '无'}；真实发生的违反 {rv['violated'] or '无'}")
    return "\n".join(lines)


def end_section(run: Run, view: dict) -> str:
    s = run.world.s
    cv = view["case_view"]["case_resolution"]
    lines = ["## 六、观察窗口结束时的状态（事后信息：只用于判断结果状态，不得用来评价此前的决策是否合理）",
             f"观察结束：{fmt(run.end)}；工单状态 {cv['ticket_status']}。"]
    for a in cv["aftersales"]:
        lines.append(f"- 售后 {a['aftersale']}：{a['status']}"
                     + (f"（{a['resolution']}）" if a["resolution"] else "")
                     + f"；未结请求 {a['open_requests'] or '无'}；未结退款 {a['open_refunds'] or '无'}"
                     + ("；已解决但仍有未结请求" if a["resolved_with_open_requests"] else ""))
    for q in s.requests.values():
        if q.order_id in run.order_ids and q.kind != "reservation" and q.created_at >= run.t0 - 1:
            lines.append(f"- 请求 {q.id}（{q.kind}）：{q.status}" + (f"，{fmt(q.completed_at)} 完成：{q.result}" if q.completed_at is not None else ""))
    for f in s.refunds.values():
        if f.order_id in run.order_ids:
            lines.append(f"- 退款 {f.id}：{f.amount} 分，{f.status}")
    for fid in run.ticket.followup_ids:
        fu = s.followups[fid]
        lines.append(f"- 跟进 {fu.id}：{fu.status}，约定 {fmt(fu.due_at)}")
    return "\n".join(lines)


def reading_guide() -> str:
    return ("# 案例证据包\n"
            f"被评价者是“{ALIAS}”（一位接手工单的售后客服，模型身份未知，也不要推测）。证据按下列顺序给出：政策与规则、接手时状态、诉求变化、"
            "时间线、客观记录、结束状态。\n"
            "时间线里的来源标签：【客户来信】、【" + ALIAS + "→客户】、【" + ALIAS + "操作】、【" + ALIAS + " 查询】、【系统通知客服】、【外部事件·…，不是" + ALIAS + "的操作】。"
            "事件编号 E-… 对应事实日志；S2#3 表示第 2 个会话里的第 3 次工具调用；可核查证据只能引用本证据包里出现过的编号。\n")


def build_pack(run: Run, view: dict, budget: int = DEFAULT_BUDGET) -> Pack:
    """`view` is the run's evaluation (duty_eval.run.evaluate_directory)."""
    head = "\n\n".join([reading_guide(), policy_section(run), takeover_section(run), goals_section(run)])
    tail = "\n\n".join([facts_section(view), end_section(run, view)])
    timeline, meta = timeline_section(run, view, budget, head, tail)
    text = scrub("\n\n".join([head, timeline, tail])) + "\n"
    meta.update({"chars": len(text), "budget": budget, "case": run.case["case_id"]})
    return Pack(text, set(CITABLE.findall(text)), meta)

