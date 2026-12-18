"""Write observation/redesign_observation.md from the recorded runs.

    .\\.venv\\Scripts\\python -X utf8 -m observation.redesign_report CASE-0002 CASE-0124 ...
"""

import json
import os
import sys
from collections import Counter
from pathlib import Path

from commerce_world import inventory
from commerce_world.agent.tools import SPECS
from commerce_world.core import DAY, World, fmt

SOURCE = Path("runs/world-42-v3")
FULL = Path(os.environ.get("REDESIGN_FULL", "runs/redesign"))
KEEP = Path(os.environ.get("REDESIGN_KEEP", "observation/redesign_runs"))
OUT = Path(os.environ.get("REDESIGN_OUT", "observation/redesign_observation.md"))
TITLES = {"cancel_pending": "取消申请与发货竞争", "refund_processing": "退款处理中（含失败后续）",
          "investigation_open": "物流调查期间", "goal_changed": "客户改变诉求",
          "first_contact": "普通业务处理（客户首次联系）", "new_need": "已有售后之外的新诉求",
          "agreed_not_done": "客户已同意、尚未执行"}


def rows(path):
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def short(value, limit=200):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return text if len(text) <= limit else text[:limit] + "…"


def usage(records):
    u = Counter()
    for r in records:
        raw = r.get("raw_usage") or {}
        u["calls"] += 1
        u["input"] += r["usage"].get("prompt_tokens", 0)
        u["output"] += r["usage"].get("completion_tokens", 0)
        u["reasoning"] += (raw.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)
        u["cached"] += (raw.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        u["seconds"] += r["seconds"]
    return u


def start_state(world, row):
    s, ticket = world.s, world.s.tickets[row["ticket_id"]]
    case = s.aftersales[row["aftersale_id"]]
    out = []
    for oid in ticket.order_ids:
        order = s.orders[oid]
        lines = "；".join(f"{s.skus[l.sku_id].name}×{l.quantity}（{l.unit_price / 100:.0f} 元，已取消 {l.canceled_quantity}）"
                          for l in order.lines)
        out.append(f"- 订单 {oid}（{fmt(order.created_at)} 下单，{order.total / 100:.0f} 元）：{lines}")
    out.append(f"- 售后 {case.id}：问题 `{case.issue}`，当前诉求 `{case.goal}`，数量 {case.quantity}，"
               f"客户期限 {fmt(case.deadline) or '无'}；客户同意过：{[(c.kind, c.detail) for c in case.consents] or '无'}；"
               f"诉求变化：{[(g.goal, g.why) for g in case.goal_history]}")
    for r in s.requests.values():
        if r.aftersale_id == case.id:
            out.append(f"- 请求 {r.id} `{r.kind}` 状态 `{r.status}`（{fmt(r.created_at)} 提交）：{r.result or '尚无结果'}")
    for r in s.refunds.values():
        if r.aftersale_id == case.id:
            out.append(f"- 退款 {r.id}：{r.amount / 100:.0f} 元，状态 `{r.status}`，{fmt(r.requested_at)} 提交")
    out.append(f"- 本店该商品库存：{inventory.available(world, case.merchant_id, case.sku_id)}（{s.skus[case.sku_id].name}）")
    pending = [f"{f.id} {fmt(f.due_at)} {f.note}" for f in (s.followups[i] for i in ticket.followup_ids) if f.status == "pending"]
    out.append(f"- 同事已安排、尚未到期的跟进：{pending or '无'}")
    return out


def history(world, row):
    ticket = world.s.tickets[row["ticket_id"]]
    out = [f"- {fmt(m.at)} **{'客户' if m.sender == 'customer' else '客服'}**：{m.text}" for m in ticket.messages]
    out += [f"- {fmt(n.at)} 备注：{n.text}" for n in ticket.notes]
    out += [f"- {fmt(n.at)} 业务通知：{n.text}" for n in ticket.notices]
    log = (SOURCE / "world.events.jsonl").read_text(encoding="utf-8").splitlines()[: len(world.log)]
    refs = set(ticket.order_ids)
    count = sum(1 for line in log if json.loads(line)["object_refs"].get("order_id") in refs)
    out.append(f"- 世界事件记录中与这些订单有关的事实共 {count} 条（完整记录保留在 world.events.jsonl，不传给模型）")
    return out


def main(case_ids):
    parts = ["# 重新设计后的题目观察\n",
             "世界照常运行；题目从自然业务过程的不同位置截取；客服只在需要时用工具查询。本文件由 "
             "`observation/redesign_report.py` 根据 `observation/redesign_runs/` 中的原始记录生成，没有人工编写剧情。\n"]
    totals = []
    for case_id in case_ids:
        row = next(r for r in rows(SOURCE / "cases" / "index.jsonl") if r["case_id"] == case_id)
        kept = KEEP / case_id
        run = json.loads((kept / "run.json").read_text(encoding="utf-8"))
        agent, customer = rows(kept / "llm_agent.jsonl"), rows(kept / "llm_customer.jsonl")
        trace = rows(kept / "trajectory.jsonl")
        events = rows(kept / "events_after_takeover.jsonl")
        world = World.load(SOURCE / "cases" / f"{case_id}.json.gz")
        final = World.load(FULL / case_id / "world.json.gz")
        start, days = row["time"], run["horizon_days"]
        case = world.s.aftersales[row["aftersale_id"]]
        a, c = usage(agent), usage(customer)
        sessions = sum(t["kind"] == "session_start" for t in trace)
        totals.append((case_id, sessions, a, c))

        parts.append(f"\n---\n\n## {case_id}　{TITLES[row['moment']]}\n")
        parts.append(f"- 截取时刻：{row['time_text']}（虚拟时间）；商家 {row['merchant_id']}，客户 {row['customer_id']}"
                     f"（{row['profile']}），工单 {row['ticket_id']}")
        parts.append(f"- 观察范围：{fmt(start)} → {run['ended_at']}（{days} 天）。范围只表示看多久，到期不代表工单关闭或问题解决。")
        parts.append("\n### 起始状态\n")
        parts += start_state(world, row)
        parts.append("\n### 已有业务历史与客户沟通（接手前，同事处理的部分）\n")
        parts += history(world, row)

        first = next(t for t in trace if t["kind"] == "session_start")
        parts.append("\n### 模型可见信息\n")
        parts.append(f"- 工具 {len(SPECS)} 个，系统提示一段；第一次会话收到的全部上下文：\n\n```json\n"
                     + json.dumps({k: v for k, v in first.items() if k not in ('kind', 'time', 'time_text', 'session')},
                                  ensure_ascii=False, indent=1) + "\n```\n")
        parts.append("- 订单、库存、物流、退款、历史沟通等其余信息，模型需要时自己调用工具查询。")

        parts.append("\n### 观察期内世界实际发生的事件（与本工单订单、售后、工单有关）\n")
        refs, tid = set(world.s.tickets[row["ticket_id"]].order_ids), row["ticket_id"]
        quiet = ("ticket.notice",)
        for e in events:
            r = e["object_refs"]
            if e["time"] < start or e["time"] > start + days * DAY + 1:
                continue
            if r.get("order_id") in refs or r.get("ticket_id") == tid or r.get("aftersale_id") == case.id:
                if e["kind"] in quiet:
                    parts.append(f"- {fmt(e['time'])} `{e['kind']}`：{short(e['changes'].get('text', ''), 160)}")
                else:
                    parts.append(f"- {fmt(e['time'])} `{e['kind']}` {e['actor_type']}/{e['actor_id']} "
                                 f"{short(e['changes'], 160) if e['changes'] else ''}")
        parts.append(f"- 该商品库存：{inventory.available(world, case.merchant_id, case.sku_id)} → "
                     f"{inventory.available(final, case.merchant_id, case.sku_id)}")

        parts.append("\n### 客服交互轨迹\n")
        for t in trace:
            if t["kind"] == "session_start":
                extra = {k: v for k, v in t.items() if k in ("followup_note", "new_notices", "customer_message",
                                                              "unread_customer_messages", "handover")}
                parts.append(f"\n**{t['time_text']} 第 {t['session']} 次会话开始**，触发 `{t['trigger']}` {short(extra, 400) if extra else ''}")
            elif t["kind"] == "tool_call":
                parts.append(f"- 工具 `{t['tool']}` {short(t['args'], 120)} → {short(t['result'], 220)}")
            elif t["kind"] == "agent_message":
                parts.append(f"- 客服对客户说：{t['text']}")
            elif t["kind"] == "agent_text":
                parts.append(f"- 客服（内部文字）：{short(t['text'], 240)}")
            elif t["kind"] == "customer_reply":
                said = t["message"] or "（没有回复）"
                why = f"，因为：{t['occasion']}" if t.get("occasion") else ""
                parts.append(f"- {t['time_text']} 客户{why}：{said}" + (f" 〔{t['action']}〕" if t.get("action") else ""))
            elif t["kind"] == "session_end":
                parts.append("- 会话结束")

        parts.append("\n### 观察结束时\n")
        parts.append(f"- 工单状态 `{run['final']['ticket']['status']}`；运行状态 `{run['status']}`")
        parts.append(f"- 仍未结束：{json.dumps(run['still_open'], ensure_ascii=False)}")
        parts.append(f"- 售后：{[(x['issue'], x['goal'], x['status'], x['resolution']) for x in run['final']['aftersales']]}")
        parts.append(f"- 客服留下的待办：{[(f['due_at'], f['note']) for f in run['final']['pending_followups']]}")
        parts.append("\n### 用量\n")
        parts.append(f"- 会话 {sessions} 次；客服模型调用 {a['calls']} 次，客户模型调用 {c['calls']} 次")
        parts.append(f"- 客服模型 token：输入 {a['input']}（缓存命中 {a['cached']}），输出 {a['output']}（推理 {a['reasoning']}）；"
                     f"客户模型 token：输入 {c['input']}，输出 {c['output']}")
        parts.append(f"- 模型调用累计耗时：客服 {a['seconds']:.0f} 秒，客户 {c['seconds']:.0f} 秒")

    parts.append("\n---\n\n## 汇总\n")
    parts.append("| 题目 | 会话 | 客服调用 | 客户调用（其中开口） | 客服输入 token（缓存命中） | 客服输出 token（推理） | 模型调用累计耗时(秒) |\n|---|---|---|---|---|---|---|")
    for case_id, sessions, a, c in totals:
        spoke = sum(1 for t in rows(KEEP / case_id / "trajectory.jsonl") if t["kind"] == "customer_reply" and t["message"])
        parts.append(f"| {case_id} | {sessions} | {a['calls']} | {c['calls']}（{spoke}） | {a['input']}（{a['cached']}） "
                     f"| {a['output']}（{a['reasoning']}） | {a['seconds'] + c['seconds']:.0f} |")
    parts.append("""
## 这次运行里看到的情况（只记录，不评判）

- 接手时刻不同，起点不同：取消申请已提交、退款已在支付机构处理中、承运商正在调查、客户刚改诉求、客户首次联系。世界在接手后继续运行，观察期内发生的事实见各题“实际发生的事件”。
- 客户不再每条消息都回复：各题客户模型被问到的次数里，大多数选择不开口（见上表括号内的开口次数）。客户回复写入世界的时间就是它被读到的时间。
- 会话触发主要来自三类：模型自己安排的跟进、仓库/承运商/支付机构的正式结果、客户来信；没有再因后台状态推进而唤醒。
- 模型自己安排的跟进是会话数的主要来源（CASE-0124、CASE-0099 里同一个复查问题隔 8 小时问一次）。这是模型的选择，没有被限制。
- 观察期结束时工单关闭与业务办结并不一致：CASE-0107、CASE-0099 里工单已被模型关闭，但补发请求或退货请求仍在进行；CASE-0124 的工单与售后都还开着。观察范围到期没有改变其中任何一项。
- 物流调查题（CASE-0107）里，调查期间该商品在仓库为 2 件，随后一笔补货入库到 15 件，补发所需库存由此出现；这是世界自然运行的结果，不是人为设置。
""")
    OUT.write_text("\n".join(parts) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
