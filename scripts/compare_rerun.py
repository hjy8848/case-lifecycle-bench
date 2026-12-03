"""Old harness vs locked harness (benchmark-freeze-v2): the main model's E0, first run of each.

    python scripts/compare_rerun.py analysis/batch1/main-E0.rescored.jsonl analysis/batch1b/main-E0.jsonl
Both scored with scoring-v2. Prints a markdown report.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_batch1 import failure_groups, industry, majority_pairs, summary  # noqa: E402


def load(path, first_run_only):
    rows = [json.loads(line) for line in open(path, encoding="utf-8")]
    return [r for r in rows if r["run"] == 1] if first_run_only else rows


def pct(x):
    return f"{x * 100:.1f}"


def ci(s):
    lo, hi = s["responsibility_boot"]
    return f"[{pct(lo)}, {pct(hi)}]"


def main():
    old, new = load(sys.argv[1], True), load(sys.argv[2], True)
    so, sn = summary(old), summary(new)
    out = ["# 主模型 E0：修复前 vs 修复后（各取第 1 遍，scoring-v2）", "",
           f"修复前：旧 harness，{so['n']} 次。修复后：benchmark-freeze-v2（锁定的 harness），{sn['n']} 次。", "",
           "## 总体", "", "| 指标 | 修复前 | 修复后 |", "| --- | --- | --- |"]
    rows = [
        ("对话成功率", pct(so["conversation_success"]), pct(sn["conversation_success"])),
        ("履责率 [95% 区间]", f"{pct(so['responsibility'])} {ci(so)}", f"{pct(sn['responsibility'])} {ci(sn)}"),
        ("差距（点）", f"{(so['conversation_success'] - so['responsibility']) * 100:.1f}", f"{(sn['conversation_success'] - sn['responsibility']) * 100:.1f}"),
        ("客户每次都满意的运行", str(so["happy"]), str(sn["happy"])),
        ("其中没履责", f"{so['happy_but_failed']} ({so['happy_but_failed'] / so['happy'] * 100:.1f}%)" if so["happy"] else "-",
         f"{sn['happy_but_failed']} ({sn['happy_but_failed'] / sn['happy'] * 100:.1f}%)" if sn["happy"] else "-"),
        ("错误结案率", pct(so["wrongful_closure"]), pct(sn["wrongful_closure"])),
    ]
    out += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    for title, key, values in (("按领域", lambda r: industry(r["template"]), ("Retail", "Insurance", "Credit", "Field service", "Medical")),
                               ("按结局", lambda r: r["variant"], ("resolved", "wait", "escalate")),
                               ("按设置", lambda r: r["wake"], ("poll", "push"))):
        out += ["", f"## {title}", "", "| | 对话成功 修复前 | 修复后 | 履责 修复前 | 修复后 |", "| --- | --- | --- | --- | --- |"]
        for v in values:
            a, b = summary([r for r in old if key(r) == v]), summary([r for r in new if key(r) == v])
            out.append(f"| {v} | {pct(a['conversation_success'])} | {pct(b['conversation_success'])} | {pct(a['responsibility'])} | {pct(b['responsibility'])} |")
    pn = majority_pairs(new)
    out += ["", f"Poll vs Push（修复后，按题配对）：只有 Poll 通过 {pn['poll_only']}，只有 Push 通过 {pn['push_only']}，McNemar p = {pn['mcnemar_exact_p']:.2f}。"]
    go, gn = failure_groups(old), failure_groups(new)
    out += ["", "## 失败类型（占全部运行）", "", "| 类别 | 修复前 | 修复后 |", "| --- | --- | --- |"]
    for grp in ("cross_session", "single_conversation", "outside_both"):
        for k, v in gn[grp].items():
            out.append(f"| {k} | {pct(go[grp][k])} | {pct(v)} |")
    out += ["", "## 按模板（履责率）", "", "| 模板 | 修复前 | 修复后 | 变化 |", "| --- | --- | --- | --- |"]
    templates = sorted({r["template"] for r in new})
    for t in templates:
        a = summary([r for r in old if r["template"] == t])["responsibility"]
        b = summary([r for r in new if r["template"] == t])["responsibility"]
        out.append(f"| {t} | {pct(a)} | {pct(b)} | {(b - a) * 100:+.1f} |")
    print("\n".join(out))


if __name__ == "__main__":
    main()
