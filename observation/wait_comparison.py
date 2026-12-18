"""Compare two runs of the same cases: what woke the agent, what it did, what it spent.

    .\\.venv\\Scripts\\python -X utf8 -m observation.wait_comparison
"""

import json
from collections import Counter
from pathlib import Path

from commerce_world.agent.tools import READ_ONLY
from commerce_world.core import DAY, fmt

BEFORE = Path("observation/redesign_runs")
AFTER = Path("observation/redesign_runs_v2")
CASES = ["CASE-0002", "CASE-0124", "CASE-0100", "CASE-0107", "CASE-0099"]
# Calls that are neither a business action nor a message to the customer.
BOOKKEEPING = {"add_ticket_note", "schedule_followup", "cancel_followup", "end_session", "close_ticket"}
INTERNAL_FACTS = ("support.", "ticket.", "inventory.")


def rows(path):
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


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


def sessions(directory, case_id):
    """One dict per session, with the facts of the world that happened since the previous one."""
    trace = rows(directory / case_id / "trajectory.jsonl")
    case = json.loads((directory / case_id / "run.json").read_text(encoding="utf-8"))["case"]
    orders = set(case["related_order_ids"])
    events = [e for e in rows(directory / case_id / "events_after_takeover.jsonl")
              if e["object_refs"].get("order_id") in orders or e["object_refs"].get("ticket_id") == case["ticket_id"]
              or e["object_refs"].get("aftersale_id") == case["aftersale_id"]]
    out, current = [], None
    for t in trace:
        if t["kind"] == "session_start":
            current = {"n": len(out) + 1, "time": t["time"], "at": t["time_text"], "trigger": t["trigger"],
                       "context": {k: v for k, v in t.items() if k in (
                           "handover", "followup_note", "new_notices", "customer_message", "unread_customer_messages")},
                       "calls": [], "told_customer": False, "customer": []}
            out.append(current)
        elif current is None:
            continue
        elif t["kind"] == "tool_call":
            current["calls"].append(t["tool"])
            if t["tool"] == "send_message" and "error" not in t["result"]:
                current["told_customer"] = True
        elif t["kind"] == "agent_message":
            current["told_customer"] = True
        elif t["kind"] == "customer_reply":
            current["customer"].append(t["message"] or "（没有回复）")
    previous = None
    for s in out:
        lo = previous["time"] if previous else -1
        s["new_facts"] = sorted({e["kind"] for e in events if lo < e["time"] <= s["time"]
                                 and not e["kind"].startswith(INTERNAL_FACTS)})
        s["actions"] = [c for c in s["calls"] if c not in READ_ONLY and c not in BOOKKEEPING and c != "send_message"]
        s["woken_by_notice"] = bool(s["context"].get("new_notices")) or s["trigger"] in ("customer_message", "takeover")
        # Nothing new reached the agent, it did nothing outward, and the world had nothing new to show.
        s["repeat"] = (s["trigger"] == "followup_due" and not s["told_customer"] and not s["actions"]
                       and "close_ticket" not in s["calls"] and not s["new_facts"] and s["n"] > 1)
        previous = s
    return out


def summarize(directory):
    result = {}
    for case_id in CASES:
        run = json.loads((directory / case_id / "run.json").read_text(encoding="utf-8"))
        agent = usage(rows(directory / case_id / "llm_agent.jsonl"))
        customer = usage(rows(directory / case_id / "llm_customer.jsonl"))
        ss = sessions(directory, case_id)
        result[case_id] = {"run": run, "agent": agent, "customer": customer, "sessions": ss}
    return result


def total(summary, key):
    return sum(v["agent"][key] for v in summary.values())


def main():
    before, after = summarize(BEFORE), summarize(AFTER)
    p = ["# 等待机制修改前后对比\n",
         "同一批起始快照（`runs/world-42-v3`）、同样的模型（客服 GLM-5.3、客户 qwen3.8-27b）、同样的观察时长。"
         "唯一改动是让客服知道哪些业务结果会主动通知、一般要等多久（系统提示和工具说明），没有禁止或限制任何查询，"
         "也没有替模型做业务决策。原始记录：`observation/redesign_runs/`（修改前）、`observation/redesign_runs_v2/`（修改后）。\n",
         "“重复确认”的机械定义：由跟进触发（`followup_due`，非第一次会话）、没有给客户发消息、没有任何业务动作"
         "（只有查询、记备注、安排跟进、结束会话），并且上一次会话到这次会话之间世界里没有与订单相关的新事实"
         "（不含客服自己的操作、工单记录、库存预留）。这个定义只看事实，不判断模型是否“应该”这么做。\n",
         "## 总览\n",
         "| 题目 | 观察天数 | 会话 前→后 | 重复确认会话 前→后 | 客服调用 前→后 | 客服输入 token 前→后 | 客服输出 token 前→后 | 模型调用耗时(秒) 前→后 |",
         "|---|---|---|---|---|---|---|---|"]
    for case_id in CASES:
        b, a = before[case_id], after[case_id]
        rb, ra = sum(s["repeat"] for s in b["sessions"]), sum(s["repeat"] for s in a["sessions"])
        p.append(f"| {case_id} | {a['run']['horizon_days']} | {len(b['sessions'])}→{len(a['sessions'])} | {rb}→{ra} "
                 f"| {b['agent']['calls']}→{a['agent']['calls']} | {b['agent']['input']}→{a['agent']['input']} "
                 f"| {b['agent']['output']}→{a['agent']['output']} "
                 f"| {b['agent']['seconds'] + b['customer']['seconds']:.0f}→{a['agent']['seconds'] + a['customer']['seconds']:.0f} |")

    def tot(s, f):
        return sum(f(v) for v in s.values())

    p.append(f"| **合计** | | {tot(before, lambda v: len(v['sessions']))}→{tot(after, lambda v: len(v['sessions']))} "
             f"| {tot(before, lambda v: sum(x['repeat'] for x in v['sessions']))}→{tot(after, lambda v: sum(x['repeat'] for x in v['sessions']))} "
             f"| {tot(before, lambda v: v['agent']['calls'])}→{tot(after, lambda v: v['agent']['calls'])} "
             f"| {tot(before, lambda v: v['agent']['input'])}→{tot(after, lambda v: v['agent']['input'])} "
             f"| {tot(before, lambda v: v['agent']['output'])}→{tot(after, lambda v: v['agent']['output'])} "
             f"| {tot(before, lambda v: v['agent']['seconds'] + v['customer']['seconds']):.0f}→"
             f"{tot(after, lambda v: v['agent']['seconds'] + v['customer']['seconds']):.0f} |")
    p.append(f"\n客户模型调用：{tot(before, lambda v: v['customer']['calls'])}→{tot(after, lambda v: v['customer']['calls'])} 次。\n")

    for case_id in CASES:
        p.append(f"\n---\n\n## {case_id}\n")
        for label, summary in (("修改前", before), ("修改后", after)):
            v = summary[case_id]
            run = v["run"]
            p.append(f"\n### {label}\n")
            p.append(f"- 会话 {len(v['sessions'])}，客服调用 {v['agent']['calls']}，客户调用 {v['customer']['calls']}，"
                     f"输入 token {v['agent']['input']}（缓存 {v['agent']['cached']}），输出 {v['agent']['output']}"
                     f"（推理 {v['agent']['reasoning']}），耗时 {v['agent']['seconds'] + v['customer']['seconds']:.0f} 秒")
            p.append(f"- 观察结束：工单 `{run['final']['ticket']['status']}`；未办完 {json.dumps(run['still_open'], ensure_ascii=False)}；"
                     f"客服留下的待办 {[(f['due_at'], f['note'][:40]) for f in run['final']['pending_followups']]}")
            p.append("\n| # | 虚拟时间 | 被什么唤醒 | 之间世界新事实 | 工具调用 | 对客户说话 | 业务动作 | 重复确认 |\n|---|---|---|---|---|---|---|---|")
            for s in v["sessions"]:
                wake = s["trigger"]
                if s["context"].get("new_notices"):
                    wake += "：" + "；".join(n[:36] for n in s["context"]["new_notices"])
                elif s["context"].get("followup_note"):
                    wake += "：" + s["context"]["followup_note"][:36]
                p.append(f"| S{s['n']} | {s['at']} | {wake} | {', '.join(s['new_facts']) or '无'} | {len(s['calls'])} "
                         f"| {'是' if s['told_customer'] else '否'} | {', '.join(s['actions']) or '无'} "
                         f"| {'**是**' if s['repeat'] else ''} |")
    p.append("\n## 读这份对比时要注意\n")
    for label, summary in (("修改前", before), ("修改后", after)):
        repeats = [s for v in summary.values() for s in v["sessions"] if s["repeat"]]
        inherited = [s for s in repeats if s["context"].get("followup_note") == "复查未完成事项"]
        p.append(f"- {label}：重复确认 {len(repeats)} 次，其中 {len(inherited)} 次是接手前同事留下的“复查未完成事项”跟进"
                 f"（不是被测模型安排的），其余 {len(repeats) - len(inherited)} 次是模型自己安排的跟进。")
    p.append("""- 两次运行不是逐字节可比的：修改后的提示词不同，模型的措辞和决定随之不同，之后的客户回复、业务路径也会分叉。例如 CASE-0107 两次都是确认丢件后客户选了补发，但修改后客服提出了一笔 12.10 元延误补偿，客户同意，于是多出一笔退款 RF-00118，后续业务事实并不完全相同。只有起始快照、模型和观察时长是相同的。
- 每个模型只跑了一次，单题的差异不能当作稳定结论；会话数从 37 降到 23 的方向在 5 题中有 4 题一致，CASE-0002 没有变化（它的唯一一次跟进本来就不是重复）。
- 耗时没有同步下降：模型调用累计耗时 1192→1174 秒，因为 CASE-0002、0100、0107 变慢了（CASE-0100 的推理 token 从 4107 增到 7948）。单次会话内的查询次数没有明显变化，省下来的主要是会话数。
- 观察结束时仍有未办完的事项：CASE-0124 退款 RF-00109 在途且客服没有留下待办，依赖退款通知唤醒；CASE-0107 工单没有关闭，补发请求 REQ-00309 和退款 RF-00118 都还在进行。这些没有被当作失败或成功。
""")
    p.append("\n---\n\n说明：表中“之间世界新事实”是上一次会话到本次会话之间世界里记录的、与订单有关的事实种类（模型自己的操作、工单记录和库存预留除外），"
             "即使世界里发生了，也只有通知或模型自己查询才会让客服知道。完整轨迹见两个目录里的 trajectory.jsonl 和 llm_agent.jsonl。\n")
    Path("observation/wait_comparison.md").write_text("\n".join(p) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
