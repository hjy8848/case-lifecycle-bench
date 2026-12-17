"""Before and after the fixes, computed the same way from the recorded model requests.

    .\\.venv\\Scripts\\python -m observation.cost_compare

Reasoning tokens come from the gateway's usage details where recorded, otherwise from the counts
token_stats cached in observation/reasoning_tokens.json. Cached input is only known where recorded.
"""

import collections
import hashlib
import json
from pathlib import Path

BEFORE = {"CASE-0001": Path("observation/agent_runs/CASE-0001"), "CASE-0012": Path("observation/agent_runs/CASE-0012"),
          "CASE-0036": Path("observation/agent_runs/CASE-0036-partial")}
AFTER = {case: Path("observation/agent_runs_v3") / case for case in BEFORE}
REASONING = json.loads(Path("observation/reasoning_tokens.json").read_text(encoding="utf-8"))


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def usage(records):
    total = collections.Counter(calls=len(records))
    unknown = set()
    for r in records:
        raw = r.get("raw_usage") or {}
        total["input"] += r["usage"].get("prompt_tokens", 0)
        total["output"] += r["usage"].get("completion_tokens", 0)
        total["seconds"] += r["seconds"]
        if "prompt_tokens_details" in raw:
            total["cached"] += (raw["prompt_tokens_details"] or {}).get("cached_tokens", 0)
        else:
            unknown.add("cached")
        details = raw.get("completion_tokens_details") or {}
        text = r["response"].get("reasoning_content") or ""
        key = f"{r['model']}:{hashlib.sha1(text.encode()).hexdigest()}"
        if "reasoning_tokens" in details:
            total["reasoning"] += details["reasoning_tokens"]
        elif not text:
            total["reasoning"] += 0
        elif key in REASONING:
            total["reasoning"] += REASONING[key]
        else:
            unknown.add("reasoning")
    return total, unknown


def analyse(folder):
    agent, customer = lines(folder / "llm_agent.jsonl"), lines(folder / "llm_customer.jsonl")
    sessions = []
    for r in agent:
        if not any(m["role"] == "assistant" for m in r["messages"]):
            sessions.append([])
        sessions[-1].append(r)
    out = {"agent": usage(agent), "customer": usage(customer), "sessions": []}
    tools = collections.Counter()
    for s in sessions:
        context = json.loads(s[0]["messages"][-1]["content"])
        made = [c["function"]["name"] for r in s for c in r["response"].get("tool_calls") or []]
        tools.update(made)
        out["sessions"].append({"time": context["time"], "trigger": context["trigger"], "calls": len(s),
                                "input": sum(r["usage"].get("prompt_tokens", 0) for r in s),
                                "first_input": s[0]["usage"].get("prompt_tokens", 0),
                                "status_queries": made.count("get_request_status"), "tools": len(made)})
    out["tools"] = tools
    results = [m["content"] for s in sessions for m in s[-1]["messages"] if m["role"] == "tool"]
    out["result_chars"] = sum(map(len, results)) / max(1, len(results))
    run = folder / "run.json"
    out["run"] = json.loads(run.read_text(encoding="utf-8")) if run.exists() else None
    return out


def main():
    data = {case: (analyse(BEFORE[case]), analyse(AFTER[case]) if (AFTER[case] / "run.json").exists() else None)
            for case in BEFORE}
    for case, (before, after) in data.items():
        print(f"\n### {case}\n\n| 项目 | 修改前 | 修改后 |\n|---|---|---|")

        def row(label, pick):
            print(f"| {label} | {pick(before)} | {pick(after) if after else '-'} |")

        def token(who, key):
            def pick(d):
                total, unknown = d[who]
                return "未记录" if key in unknown else f"{round(total[key]):,}"
            return pick

        row("运行状态", lambda d: d["run"]["status"] if d["run"] else "中途停止")
        row("会话次数", lambda d: len(d["sessions"]))
        for who, name in (("agent", "客服"), ("customer", "客户")):
            row(f"{name}调用次数", token(who, "calls"))
            row(f"{name}输入", token(who, "input"))
            row(f"{name}其中缓存", token(who, "cached"))
            row(f"{name}输出", token(who, "output"))
            row(f"{name}其中推理", token(who, "reasoning"))
            row(f"{name}模型耗时（秒）", token(who, "seconds"))
        row("单会话最多调用次数", lambda d: max(s["calls"] for s in d["sessions"]))
        row("会话首次输入（中位数）", lambda d: sorted(s["first_input"] for s in d["sessions"])[len(d["sessions"]) // 2])
        row("get_request_status 次数", lambda d: d["tools"]["get_request_status"])
        row("工具调用总数", lambda d: sum(d["tools"].values()))
        row("工具返回平均字符数", lambda d: round(d["result_chars"]))
    for case, (before, after) in data.items():
        if not after:
            continue
        print(f"\n### {case} 修改后逐会话\n\n| 虚拟时间 | 唤醒原因 | 模型调用 | 工具调用 | 首次输入 | 输入合计 |\n|---|---|---|---|---|---|")
        for s in after["sessions"]:
            print(f"| {s['time']} | {s['trigger']} | {s['calls']} | {s['tools']} | {s['first_input']:,} | {s['input']:,} |")


if __name__ == "__main__":
    main()
