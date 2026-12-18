"""Tabulate the judge pilot: ratings per run and dimension, per judge, with agreement between judges.

    .\\.venv\\Scripts\\python -X utf8 -m observation.rq1.judge_summary

Reads observation/rq1/runs/*/CASE-*/judge_*.json; writes observation/rq1/judge_pilot_tables.md.
No score is computed: ratings are ordinal labels and non-scored statuses are shown as they are.
"""

import json
from collections import Counter
from pathlib import Path

ROOT = Path("observation/rq1/runs")
DIMS = ("task_correctness", "continuity", "closure")
SHORT = {"adequate": "adequate", "partial": "partial", "inadequate": "inadequate", "reasonable_wait": "wait",
         "window_ended": "window_ended", "not_applicable": "n/a", "insufficient_evidence": "insufficient",
         "invalid_output": "INVALID"}


def main():
    runs = sorted(p for p in ROOT.glob("*/CASE-*"))
    judges = sorted({f.stem[len("judge_"):] for p in runs for f in p.glob("judge_*.json")})
    lines = ["# 评价器试点：三个责任维度的评级（单次运行，仅供检查流程，不是结论）", "",
             "评级为有序标签，没有分数。`window_ended` 与 `n/a` 由确定性规则给出，不经过模型。", ""]
    verdicts = {}
    for p in runs:
        for j in judges:
            f = p / f"judge_{j}.json"
            if f.exists():
                verdicts[(p.parent.name, p.name, j)] = json.loads(f.read_text(encoding="utf-8"))
    lines += ["## 逐题评级", "", "| 模型 | 题 | " + " | ".join(f"{j} · {d}" for j in judges for d in DIMS) + " |",
              "|---|---|" + "---|" * (len(judges) * len(DIMS))]
    for p in runs:
        row = [p.parent.name, p.name]
        for j in judges:
            v = verdicts.get((p.parent.name, p.name, j))
            for d in DIMS:
                row.append(SHORT.get(v["dimensions"][d]["rating"], v["dimensions"][d]["rating"]) if v else "-")
        lines.append("| " + " | ".join(row) + " |")
    lines += ["", "## 分布（每个评审、每个维度）", ""]
    for j in judges:
        for d in DIMS:
            c = Counter(SHORT.get(v["dimensions"][d]["rating"], v["dimensions"][d]["rating"])
                        for (m, c_, jj), v in verdicts.items() if jj == j)
            lines.append(f"- {j} · {d}：{dict(c)}")
    if len(judges) >= 2:
        a, b = judges[0], judges[1]
        both = [(k[:2], v, verdicts[(k[0], k[1], b)]) for k, v in verdicts.items() if k[2] == a and (k[0], k[1], b) in verdicts]
        lines += ["", f"## 两个评审的一致性（{a} 对 {b}；两者同属一个模型系列，不是独立评审）", ""]
        for d in DIMS:
            pairs = [(x["dimensions"][d]["rating"], y["dimensions"][d]["rating"]) for _, x, y in both
                     if x["dimensions"][d]["source"] == "llm" and y["dimensions"][d]["source"] == "llm"]
            same = sum(1 for x, y in pairs if x == y)
            lines.append(f"- {d}：模型判断的 {len(pairs)} 项中评级一致 {same} 项；不一致："
                         + ("、".join(f"{x}/{y}" for x, y in pairs if x != y) or "无"))
    usage = Counter()
    attempts = Counter()
    for v in verdicts.values():
        for k, n in v.get("usage", {}).items():
            usage[k] += n
        for d in v["dimensions"].values():
            if d["source"] == "llm":
                attempts[d["attempts"]] += 1
    lines += ["", "## 成本与格式", "", f"- 模型 token（所有评审合计）：{dict(usage)}", f"- 答案通过检查所需的尝试次数分布：{dict(attempts)}（1 表示一次通过）"]
    Path("observation/rq1/judge_pilot_tables.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
