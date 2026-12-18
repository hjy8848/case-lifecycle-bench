"""Evaluate every RQ1 run with the hard metrics and tabulate. Writes results.json and tables.md.

    .\\.venv\\Scripts\\python -X utf8 -m observation.rq1.analyze

Coverage is printed beside every count: items needing a semantic or normative judgement are shown as
not_evaluated and are never folded into a success or failure rate.
"""

import json
from collections import Counter
from pathlib import Path

from commerce_world.agent.tools import READ_ONLY
from duty_eval.data import EVALUATED, STATUSES, Run
from duty_eval.metrics import RUBRIC_CANDIDATES
from duty_eval.run import DIRECTIONS, evaluate_directory

RUNS = Path("runs/rq1")
OUT = Path("observation/rq1")
MODELS = ["GLM-5.3", "qwen3.8-27b", "MiniMax-M2.7"]
BEFORE = OUT / "results_v1_before_hard_metrics.json"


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


def analyse(model: str, directory: Path) -> dict:
    row = {"model": model, "case_id": directory.name}
    res = evaluate_directory(directory)
    run = Run(directory)
    agent, customer = cost(directory / "llm_agent.jsonl"), cost(directory / "llm_customer.jsonl")
    calls = run.calls
    end = res["measurements"]["end_state"][0]
    row.update({
        "moment": res["moment"], "ticket": end["ticket_status"], "owner": end["owner"],
        "aftersales": [{k: a[k] for k in ("aftersale", "status", "resolved_with_open_requests")} | {
            "open_requests": [r["id"] for r in a["open_requests"]], "open_refunds": a["open_refunds"]} for a in end["aftersales"]],
        "summary": res["summary"], "sessions": len(run.sessions), "triggers": dict(Counter(s["trigger"] for s in run.sessions)),
        "tool_calls": len(calls), "tool_errors": sum("error" in c["result"] for c in calls),
        "write_calls": sum(c["tool"] not in READ_ONLY for c in calls), "messages_sent": len(run.agent_messages()),
        "agent": dict(agent), "customer": dict(customer), "model_seconds": round(agent["seconds"]),
        "checks": res["checks"], "rubric_items": res["rubric_items"]})
    return row


def table(header, lines):
    return "\n".join(["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + ["| " + " | ".join(map(str, l)) + " |" for l in lines])


def pct(a, b):
    return f"{a}/{b} ({a / b:.0%})" if b else "-"


def main():
    rows = [analyse(m, d) for m in MODELS for d in sorted((RUNS / m).glob("CASE-*")) if (d / "run.json").exists()]
    (OUT / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    text = []
    # 1. per model: statuses and coverage
    lines = []
    for m in MODELS:
        rs = [r for r in rows if r["model"] == m]
        st = Counter(c["status"] for r in rs for c in r["checks"])
        n, ev = sum(st.values()), sum(st[s] for s in EVALUATED)
        rub = sum(len(r["rubric_items"]) for r in rs)
        lines.append([m, len(rs), n, *[st[s] for s in STATUSES], pct(ev, n), pct(ev, n + rub), rub])
    text += ["## 一、按模型（硬指标状态与覆盖率）",
             table(["模型", "运行", "硬检查", *STATUSES, "硬检查覆盖率", "含语义项的总覆盖率", "待评语义项"], lines)]
    # 2. by metric
    metrics = sorted({c["metric"] for r in rows for c in r["checks"]})
    lines = []
    for metric in metrics:
        cs = [c for r in rows for c in r["checks"] if c["metric"] == metric]
        st = Counter(c["status"] for c in cs)
        lines.append([metric, len(cs), *[st[s] for s in STATUSES]])
    text += ["", "## 二、按指标", table(["指标", "条数", *STATUSES], lines)]
    # 3. by direction per model
    lines = []
    for m in MODELS:
        rs = [r for r in rows if r["model"] == m]
        line = [m]
        for d in DIRECTIONS:
            st = Counter(c["status"] for r in rs for c in r["checks"] if c["direction"] == d)
            line.append("/".join(str(st[s]) for s in STATUSES))
        lines.append(line)
    text += ["", f"## 三、三个方向（{'/'.join(STATUSES)}）", table(["模型", *DIRECTIONS], lines)]
    # 4. common cases
    common = sorted(set.intersection(*[{r["case_id"] for r in rows if r["model"] == m} for m in MODELS]))
    lines = []
    for m in MODELS:
        rs = [r for r in rows if r["model"] == m and r["case_id"] in common]
        st = Counter(c["status"] for r in rs for c in r["checks"])
        lines.append([m, len(rs), *[st[s] for s in STATUSES], sum(r["sessions"] for r in rs),
                      sum(r["agent"].get("calls", 0) for r in rs), sum(r["agent"].get("input", 0) for r in rs),
                      sum(r["agent"].get("output", 0) for r in rs), sum(r["model_seconds"] for r in rs)])
    text += ["", f"## 四、三个模型都完成的题（{', '.join(common)}）",
             table(["模型", "运行", *STATUSES, "会话", "调用", "输入 token", "输出 token", "模型耗时 s"], lines)]
    # 5. cost
    lines = []
    for m in MODELS:
        rs = [r for r in rows if r["model"] == m]
        lines.append([m, len(rs), sum(r["sessions"] for r in rs), sum(r["agent"].get("calls", 0) for r in rs),
                      sum(r["agent"].get("input", 0) for r in rs), sum(r["agent"].get("output", 0) for r in rs),
                      sum(r["agent"].get("reasoning", 0) for r in rs),
                      sum(r["customer"].get("input", 0) + r["customer"].get("output", 0) for r in rs),
                      sum(r["model_seconds"] for r in rs), sum(r["tool_errors"] for r in rs), sum(r["write_calls"] for r in rs)])
    text += ["", "## 五、成本与效率", table(["模型", "运行", "会话", "Agent 调用", "输入 token", "输出 token", "推理 token", "客户模拟 token", "模型耗时 s", "工具报错", "写操作"], lines)]
    # 6. per run
    lines = []
    for r in rows:
        st = Counter(c["status"] for c in r["checks"])
        s = r["summary"]
        end = "; ".join(f"{a['aftersale']}:{a['status']}" + ("+未结请求" if a["resolved_with_open_requests"] else "")
                        + (f"[{','.join(a['open_requests'] + a['open_refunds'])}]" if a["open_requests"] or a["open_refunds"] else "")
                        for a in r["aftersales"])
        lines.append([r["model"], r["case_id"], r["moment"], r["ticket"], end,
                      "/".join(str(st[x]) for x in STATUSES), s["coverage_of_hard_checks"], s["rubric_items"], r["sessions"],
                      r["agent"].get("calls", 0)])
    text += ["", f"## 六、逐例（状态顺序：{'/'.join(STATUSES)}）",
             table(["模型", "案例", "moment", "工单", "售后终态[未结请求/退款]", "硬检查状态", "硬检查覆盖率", "待评语义项", "会话", "调用"], lines)]
    # 7. before / after
    if BEFORE.exists():
        old = {(r["model"], r["case_id"]): r for r in json.loads(BEFORE.read_text(encoding="utf-8")) if "summary" in r}
        lines = []
        for r in rows:
            o = old.get((r["model"], r["case_id"]))
            if not o:
                continue
            ostat = Counter(d["status"] for d in o["duties"])
            nstat = Counter(c["status"] for c in r["checks"])
            lines.append([r["model"], r["case_id"], "/".join(str(ostat[s]) for s in ("fulfilled", "pending_reasonable", "unfulfilled", "violated", "insufficient_evidence")),
                          len(o["duties"]), "/".join(str(nstat[s]) for s in STATUSES), len(r["checks"]),
                          o["outcome"], "+".join(a["status"] for a in r["aftersales"])])
        text += ["", "## 七、修改前后（旧：履行/合理待办/未履行/违反/证据不足；新：" + "/".join(STATUSES) + "）",
                 table(["模型", "案例", "旧状态", "旧条数", "新状态", "新条数", "旧“业务结果”", "新：售后终态"], lines)]
    (OUT / "tables.md").write_text("\n".join(text) + "\n", encoding="utf-8")
    print("\n".join(text))


if __name__ == "__main__":
    main()
