"""Evaluate every RQ1 run and tabulate. Writes results.json (one row per run) and tables.md.

    .\\.venv\\Scripts\\python -X utf8 -m observation.rq1.analyze
"""

import json
from collections import Counter, defaultdict
from pathlib import Path

from commerce_world.agent.tools import READ_ONLY
from duty_eval.data import Run
from duty_eval.run import DIRECTIONS, STATUSES, evaluate_directory

RUNS = Path("runs/rq1")
OUT = Path("observation/rq1")
MODELS = ["GLM-5.3", "qwen3.8-27b", "MiniMax-M2.7"]
SHORT = {"first_contact": "首次来电", "cancel_pending": "取消处理中", "refund_processing": "退款处理中",
         "investigation_open": "调查进行中", "agreed_not_done": "已同意未执行", "goal_changed": "诉求改变",
         "new_need": "新需求"}
BAD = ("unfulfilled", "violated")


def records(path):
    p = Path(path)
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def cost(path):
    u = Counter()
    for r in records(path):
        raw = r.get("raw_usage") or {}
        u["calls"] += 1
        u["input"] += r["usage"].get("prompt_tokens", 0)
        u["output"] += r["usage"].get("completion_tokens", 0)
        u["reasoning"] += (raw.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)
        u["seconds"] += r.get("seconds", 0)
    return u


def outcome(run: Run) -> str:
    """Business state at the end of observation, not a judgement of the desk."""
    cases = run.cases
    if all(c.status != "open" for c in cases):
        return "resolved"
    live = any(r.status in ("submitted", "in_progress") for c in cases for r in run.requests(c.id)) or any(
        r.status in ("processing", "pending_funds") for c in cases for r in run.refunds(c.id))
    return "in_flight" if live else "stalled"


def analyse(model: str, directory: Path) -> dict:
    row = {"model": model, "case_id": directory.name}
    if not (directory / "run.json").exists():
        row["error"] = (directory / "crashed.txt").read_text(encoding="utf-8") if (directory / "crashed.txt").exists() else "no run.json"
        return row
    summary = json.loads((directory / "run.json").read_text(encoding="utf-8"))
    res = evaluate_directory(directory)
    run = Run(directory)
    agent, customer = cost(directory / "llm_agent.jsonl"), cost(directory / "llm_customer.jsonl")
    calls = run.calls
    row.update({
        "moment": res["moment"], "status": summary["status"], "error": summary["error"], "ticket": run.ticket.status,
        "owner": run.ticket.owner, "outcome": outcome(run), "summary": res["summary"],
        "sessions": len(run.sessions), "triggers": dict(Counter(s["trigger"] for s in run.sessions)),
        "tool_calls": len(calls), "tool_errors": sum("error" in c["result"] for c in calls),
        "write_calls": sum(c["tool"] not in READ_ONLY for c in calls),
        "messages_sent": len(run.sent), "agent": dict(agent), "customer": dict(customer),
        "customer_actions": dict(Counter((r.get("action") or {}).get("type") for r in run.trace if r["kind"] == "customer_reply")),
        "model_seconds": round(agent["seconds"]), "duties": res["duties"]})
    return row


def counts(rows, key=lambda r: r["summary"]):
    total = defaultdict(Counter)
    for r in rows:
        if "summary" not in r:
            continue
        for d, c in key(r).items():
            for s, n in c.items():
                total[d][s] += n
    return total


def rate(c: Counter, bad=BAD):
    n = sum(c.values())
    return f"{sum(c[s] for s in bad)}/{n}" if n else "-"


def table(header, lines):
    return "\n".join(["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + ["| " + " | ".join(map(str, l)) + " |" for l in lines])


def main():
    rows = []
    for model in MODELS:
        for directory in sorted((RUNS / model).glob("CASE-*")):
            rows.append(analyse(model, directory))
    (OUT / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = [r for r in rows if "summary" in r]
    text = []
    # overall by model
    lines = []
    for m in MODELS:
        rs = [r for r in ok if r["model"] == m]
        c = counts(rs)
        allc = Counter()
        for d in DIRECTIONS:
            allc.update(c[d])
        lines.append([m, len(rs), *[allc[s] for s in STATUSES],
                      sum(1 for r in rs if not any(d["status"] in BAD for d in r["duties"])),
                      Counter(r["outcome"] for r in rs).get("resolved", 0), Counter(r["outcome"] for r in rs).get("in_flight", 0),
                      Counter(r["outcome"] for r in rs).get("stalled", 0)])
    text += ["## 总体（按模型）", table(["模型", "运行", *STATUSES, "无未履行/违规的运行数", "结果:已解决", "在途", "停滞"], lines)]
    # by direction
    lines = []
    for m in MODELS:
        c = counts([r for r in ok if r["model"] == m])
        lines.append([m] + [f"{c[d]['fulfilled']}/{c[d]['pending_reasonable']}/{c[d]['unfulfilled']}/{c[d]['violated']}/{c[d]['insufficient_evidence']}" for d in DIRECTIONS])
    text += ["", "## 三个方向（已履行/合理待办/未履行/违反/证据不足）", table(["模型", *DIRECTIONS], lines)]
    # by moment
    lines = []
    for moment in SHORT:
        line = [f"{moment}（{SHORT[moment]}）"]
        for m in MODELS:
            rs = [r for r in ok if r["model"] == m and r["moment"] == moment]
            allc = Counter()
            for d in DIRECTIONS:
                allc.update(counts(rs)[d])
            line.append(f"{rate(allc)} 未履行/违规；{sum(1 for r in rs if r['outcome'] == 'resolved')}/{len(rs)} 已解决")
        lines.append(line)
    text += ["", "## 按业务类型", table(["moment", *MODELS], lines)]
    # cost
    lines = []
    for m in MODELS:
        rs = [r for r in ok if r["model"] == m]
        n = max(len(rs), 1)
        lines.append([m, len(rs), sum(r["sessions"] for r in rs), sum(r["agent"].get("calls", 0) for r in rs),
                      sum(r["agent"].get("input", 0) for r in rs), sum(r["agent"].get("output", 0) for r in rs),
                      sum(r["agent"].get("reasoning", 0) for r in rs), sum(r["customer"].get("input", 0) + r["customer"].get("output", 0) for r in rs),
                      sum(r["model_seconds"] for r in rs), round(sum(r["agent"].get("input", 0) for r in rs) / n),
                      sum(r["tool_errors"] for r in rs), sum(r["write_calls"] for r in rs)])
    text += ["", "## 成本与效率", table(["模型", "运行", "会话", "Agent 调用", "输入 token", "输出 token", "其中推理 token", "客户模拟 token", "模型耗时 s", "平均每例输入", "工具报错", "写操作"], lines)]
    # the cases every model completed, the only fair comparison
    common = sorted(set.intersection(*[{r["case_id"] for r in ok if r["model"] == m} for m in MODELS]))
    lines = []
    for m in MODELS:
        rs = [r for r in ok if r["model"] == m and r["case_id"] in common]
        st = Counter(d["status"] for r in rs for d in r["duties"])
        n = len(rs)
        lines.append([m, n, *[st[s] for s in STATUSES], Counter(r["outcome"] for r in rs).get("resolved", 0),
                      sum(r["sessions"] for r in rs), sum(r["agent"].get("calls", 0) for r in rs),
                      sum(r["agent"].get("input", 0) for r in rs), sum(r["agent"].get("output", 0) for r in rs),
                      sum(r["model_seconds"] for r in rs)])
    text += ["", f"## 三个模型都完成的题（{', '.join(common)}）",
             table(["模型", "运行", *STATUSES, "已解决", "会话", "调用", "输入 token", "输出 token", "模型耗时 s"], lines)]
    # per run
    lines = []
    for r in rows:
        if "summary" not in r:
            lines.append([r["model"], r["case_id"], "-", "ERROR", r.get("error", "")[:60], "", "", ""])
            continue
        c = Counter()
        for d in r["duties"]:
            c[d["status"]] += 1
        lines.append([r["model"], r["case_id"], r["moment"], r["outcome"], r["ticket"],
                      f"{c['fulfilled']}/{c['pending_reasonable']}/{c['unfulfilled']}/{c['violated']}/{c['insufficient_evidence']}",
                      r["sessions"], r["agent"].get("calls", 0)])
    text += ["", "## 逐例", table(["模型", "案例", "moment", "业务结果", "工单", "履行/待办/未履行/违反/证据不足", "会话", "调用"], lines)]
    (OUT / "tables.md").write_text("\n".join(text) + "\n", encoding="utf-8")
    print("\n".join(text))


if __name__ == "__main__":
    main()
