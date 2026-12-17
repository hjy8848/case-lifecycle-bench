"""Per-case consumption from the recorded runs: calls, tokens, context growth, time and repeats.

    . .\\scripts\\litellm.ps1        (only needed for counting reasoning tokens)
    .\\.venv\\Scripts\\python -m observation.token_stats

Writes observation/token_stats.json and observation/token_stats.md. Reasoning tokens are not in the
records, so each recorded reasoning text is sent back to the same model and its prompt tokens counted;
the counts are cached in observation/reasoning_tokens.json.
"""

import collections
import hashlib
import json
import os
import time
from pathlib import Path
from urllib.request import Request, urlopen

from commerce_world.agent.sessions import POLICY
from commerce_world.agent.tools import SPECS

KEEP = Path("observation/agent_runs")
CACHE = Path("observation/reasoning_tokens.json")
READ_PREFIXES = ("get_", "list_", "search_", "track_")
# Measured with a one-word conversation: (bare request, system prompt, the 40 tool definitions).
OVERHEAD = {"GLM-5.3": (13, 143, 2680), "qwen3.8-27b": (53, 140, 3164)}


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def reasoning_counter():
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    bare = {}

    def prompt_tokens(model, text):
        body = {"model": model, "messages": [{"role": "user", "content": text}], "max_tokens": 1}
        request = Request(os.environ["CASE_LIFECYCLE_API_BASE"] + "/chat/completions", data=json.dumps(body).encode(),
                          headers={"Content-Type": "application/json",
                                   "Authorization": "Bearer " + os.environ["CASE_LIFECYCLE_API_KEY"]})
        for wait in (3, 10, 30, 60, None):
            try:
                with urlopen(request, timeout=60) as response:
                    return json.load(response)["usage"]["prompt_tokens"]
            except (OSError, ValueError, KeyError):
                if wait is None:
                    raise
                time.sleep(wait)

    def count(model, record):
        details = (record.get("raw_usage") or {}).get("completion_tokens_details") or {}
        if "reasoning_tokens" in details:
            return details["reasoning_tokens"]
        text = record["response"].get("reasoning_content") or ""
        if not text:
            return 0
        key = f"{model}:{hashlib.sha1(text.encode()).hexdigest()}"
        if key not in cache:
            if model not in bare:
                bare[model] = prompt_tokens(model, "a") - 1
            cache[key] = max(0, prompt_tokens(model, text) - bare[model])
            CACHE.write_text(json.dumps(cache), encoding="utf-8")
        return cache[key]

    return count


def signature(tool, args):
    return tool, json.dumps(args, ensure_ascii=False, sort_keys=True)


def analyse(case_dir, count):
    run = json.loads((case_dir / "run.json").read_text(encoding="utf-8"))
    trace = lines(case_dir / "trajectory.jsonl")
    agent, customer = lines(case_dir / "llm_agent.jsonl"), lines(case_dir / "llm_customer.jsonl")
    out = {"case": case_dir.name, "status": run["status"]}

    for who, records in (("agent", agent), ("customer", customer)):
        t = collections.Counter()
        for r in records:
            t["calls"] += 1
            t["input"] += r["usage"].get("prompt_tokens", 0)
            t["output"] += r["usage"].get("completion_tokens", 0)
            t["reasoning"] += count(r["model"], r)
            t["seconds"] += r["seconds"]
        out[who] = dict(t)
    out["retries"] = sum(run["usage"][w].get("retries", 0) for w in ("agent", "customer"))
    out["infra"] = {w: run["usage"][w].get("infra") for w in ("agent", "customer") if run["usage"][w].get("infra")}
    model = agent[0]["model"]
    _, system_tokens, tool_tokens = OVERHEAD[model]
    out["tool_definition_tokens"] = tool_tokens * len(agent)
    out["system_prompt_tokens"] = system_tokens * len(agent)

    # Sessions, as the trace has them; model calls belong to the session whose tool call ids they made.
    sessions, current = [], None
    for row in trace:
        if row["kind"] == "session_start":
            current = {"id": row["session"], "trigger": row["trigger"], "time": row["time_text"],
                       "tools": [], "sent": 0, "calls": 0, "input": [], "output": 0, "seconds": 0.0}
            sessions.append(current)
        elif current and row["kind"] == "tool_call":
            current["tools"].append((row["tool"], row["args"], row["result"]))
        elif current and row["kind"] == "agent_message":
            current["sent"] += 1
    # A new session starts with a request holding only the system prompt and the wake-up context.
    index = -1
    for r in agent:
        if not any(m["role"] == "assistant" for m in r["messages"]):
            index += 1
        s = sessions[index]
        s["calls"] += 1
        s["input"].append(r["usage"].get("prompt_tokens", 0))
        s["output"] += r["usage"].get("completion_tokens", 0)
        s["seconds"] += r["seconds"]
    out["sessions_matched"] = index + 1 == len(sessions)
    out["resent_input"] = sum(sum(s["input"][:-1]) for s in sessions)  # what had already been sent once

    seen: dict = {}
    reads = collections.Counter()
    by_tool = collections.Counter()
    result_chars = collections.Counter()
    for s in sessions:
        here = set()
        for tool, args, result in s["tools"]:
            by_tool[tool] += 1
            text = json.dumps(result, ensure_ascii=False)
            result_chars[tool] += len(text)
            if not tool.startswith(READ_PREFIXES):
                continue
            key = signature(tool, args)
            reads["total"] += 1
            if key in here and seen[key] == text:
                reads["same_session_unchanged"] += 1
            elif key in seen and seen[key] == text:
                reads["later_session_unchanged"] += 1
                reads["later_session_unchanged_chars"] += len(text)
            elif key in seen:
                reads["repeated_but_changed"] += 1
            here.add(key)
            seen[key] = text
        writes = [t for t, _, r in s["tools"]
                  if not t.startswith(READ_PREFIXES) and t not in ("send_message", "end_session")
                  and not (isinstance(r, dict) and "error" in r)]
        told = s["sent"] + sum(t == "send_message" for t, _, _ in s["tools"])
        business = [t for t in writes if t not in ("add_ticket_note", "schedule_followup", "cancel_followup")]
        s["class"] = "有业务操作" if business else "只回复或通知" if told else "只记录或排跟进" if writes else "什么都没做"
    out["reads"] = dict(reads)
    out["tool_calls"] = dict(by_tool.most_common())
    out["result_chars"] = dict(result_chars.most_common(6))
    out["sessions"] = [{"id": s["id"], "time": s["time"], "trigger": s["trigger"], "class": s["class"],
                        "calls": s["calls"], "tool_calls": len(s["tools"]),
                        "input_first": s["input"][0] if s["input"] else 0,
                        "input_last": s["input"][-1] if s["input"] else 0,
                        "input_total": sum(s["input"]), "output": s["output"],
                        "seconds": round(s["seconds"], 1)} for s in sessions]
    return out


def markdown(cases):
    def table(head, rows):
        return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
                         + ["| " + " | ".join(str(v) for v in row) + " |" for row in rows]) + "\n"

    pct = lambda a, b: f"{100 * a / b:.0f}%" if b else "-"
    total = lambda f: sum(f(c) for c in cases)
    out = ["### 每题总量\n", table(
        ["案例", "会话", "客服调用", "客户调用", "客服输入", "客服输出", "其中推理", "客户输入", "客户输出", "其中推理",
         "模型耗时秒", "重试"],
        [[c["case"], len(c["sessions"]), c["agent"]["calls"], c["customer"].get("calls", 0), c["agent"]["input"],
          c["agent"]["output"], c["agent"]["reasoning"], c["customer"].get("input", 0), c["customer"].get("output", 0),
          c["customer"].get("reasoning", 0), round(c["agent"]["seconds"] + c["customer"].get("seconds", 0)),
          c["retries"]] for c in cases])]
    out += ["\n### 客服输入 Token 的构成\n", table(
        ["案例", "输入合计", "工具定义", "系统提示", "其余（唤醒信息、对话、工具结果）", "会话内重复发送"],
        [[c["case"], c["agent"]["input"],
          f"{c['tool_definition_tokens']}（{pct(c['tool_definition_tokens'], c['agent']['input'])}）",
          c["system_prompt_tokens"],
          c["agent"]["input"] - c["tool_definition_tokens"] - c["system_prompt_tokens"],
          f"{c['resent_input']}（{pct(c['resent_input'], c['agent']['input'])}）"] for c in cases])]
    out += ["\n“会话内重复发送”指同一会话里前一次调用已经发过的内容在下一次调用里再发一遍，它包含工具定义那一列，两列不能相加。\n"]
    out += ["\n### 重复查询\n", table(
        ["案例", "只读查询次数", "同一会话内重复且结果未变", "后续会话重查且结果未变", "重查但结果已变"],
        [[c["case"], c["reads"].get("total", 0), c["reads"].get("same_session_unchanged", 0),
          c["reads"].get("later_session_unchanged", 0), c["reads"].get("repeated_but_changed", 0)] for c in cases])]
    kinds = ["有业务操作", "只回复或通知", "只记录或排跟进", "什么都没做"]
    out += ["\n### 会话做了什么\n", table(
        ["案例"] + [f"{k}（次 / 输入）" for k in kinds],
        [[c["case"]] + [f"{sum(s['class'] == k for s in c['sessions'])} / "
                        f"{sum(s['input_total'] for s in c['sessions'] if s['class'] == k)}" for k in kinds]
         for c in cases])]
    out += ["\n### 逐会话的上下文长度\n"]
    for c in cases:
        out += [f"\n#### {c['case']}\n", table(
            ["会话", "虚拟时间", "唤醒原因", "结果", "模型调用", "工具调用", "首次输入", "末次输入", "输入合计", "输出", "秒"],
            [[s["id"], s["time"], s["trigger"], s["class"], s["calls"], s["tool_calls"], s["input_first"],
              s["input_last"], s["input_total"], s["output"], s["seconds"]] for s in c["sessions"]])]
    tools, chars = collections.Counter(), collections.Counter()
    for c in cases:
        tools.update(c["tool_calls"])
        chars.update(c["result_chars"])
    out += ["\n### 工具使用\n", table(["工具", "次数", "返回字符合计"],
                                  [[t, n, chars.get(t, "")] for t, n in tools.most_common()])]
    unused = [s["function"]["name"] for s in SPECS if s["function"]["name"] not in tools]
    out += [f"\n40 个工具里这批案例没用到 {len(unused)} 个：{', '.join(unused)}。\n"]
    return "\n".join(out)


def main():
    count = reasoning_counter()
    cases = [analyse(d, count) for d in sorted(KEEP.iterdir()) if (d / "run.json").exists()]
    Path("observation/token_stats.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8")
    Path("observation/token_stats.md").write_text(markdown(cases), encoding="utf-8")
    print(markdown(cases))
    print("sessions matched:", [c["sessions_matched"] for c in cases], len(POLICY))


if __name__ == "__main__":
    main()
