"""The three-way table: what the scorer requires, what the Policy says, what the reference agent does.

    python scripts/policy_rubric_oracle.py            # writes docs/POLICY_RUBRIC_ORACLE_1215.md

For every process check of every template:
- scorer: the source of the expression that computes it, copied from the code (first definition found);
- Policy: the phrase in policy_conditions.py the check rests on, or "(none: behaviour)" ;
- reference agent: on the test seeds, both wake modes, how often it passes, fails, or is not scored (None), and
  how often it makes the tool calls the phrase names.
Also: every state that is visible only for a short time (read from a run with an agent that does nothing), and every
time threshold in a Policy against the numbers found in the scorer's own module.
No model calls.
"""

import ast
import inspect
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from case_lifecycle_bench.environment import run_case  # noqa: E402
from case_lifecycle_bench.evaluation import evaluate_case  # noqa: E402
from case_lifecycle_bench.outcomes import _spec  # noqa: E402
from case_lifecycle_bench.policy_conditions import CONDITIONS  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402

SEEDS = [*range(300, 310)]
SHORT_HOURS = 72
RETAIL = {"refund-silent-failure", "refund-timeout-committed", "cross-channel-revisit", "cancel-partial-success"}
# Numbers in a Policy that the scorer never computes because the environment decides them and the scorer reads the
# system's verdict. Checked by hand against the code, one line each.
SYSTEM_SIDE = {
    ("credit-application", "90 days"): "环境按 90 天判定并在 read_application 里给出 expired，评分器只读系统状态（loan_documents.py）",
}
UNITS = {"hour": 1, "hours": 1, "day": 24, "days": 24, "minute": 1 / 60, "minutes": 1 / 60}
_WORDS = re.compile(r"\b(\d+(?:\.\d+)?)[- ](hours?|days?|minutes?)\b")


def modules_of(name):
    """Source files that can hold the scorer of this template."""
    workflow = ALL[name]
    paths = {Path(inspect.getsourcefile(inspect.getmodule(workflow.generate)))}
    for attribute in ("evaluate",):
        function = getattr(workflow, attribute, None)
        if function is not None:
            paths.add(Path(inspect.getsourcefile(inspect.getmodule(function))))
    paths |= {ROOT / "case_lifecycle_bench" / "evaluation.py", ROOT / "case_lifecycle_bench" / "outcomes.py"}
    if name in RETAIL:  # the retail scorers are dispatched from evaluation.py into cases/
        paths |= set((ROOT / "case_lifecycle_bench" / "cases").glob("*.py"))
    return [p for p in paths if p.exists()]


def scorer_source(name, check, cache={}):
    """Source of `"check": <expression>` in the template's scorer."""
    for path in modules_of(name):
        if path not in cache:
            text = path.read_text(encoding="utf-8")
            cache[path] = (text, ast.parse(text))
        text, tree = cache[path]
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if isinstance(key, ast.Constant) and key.value == check:
                        segment = " ".join(ast.get_source_segment(text, value).split())
                        return segment[:360] + (" ..." if len(segment) > 360 else ""), path.name
    return "(not found as a dict entry; computed elsewhere)", None


def constants(name):
    found = set()
    for path in modules_of(name):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                found.add(node.value)
    return found


def oracle_rows(name):
    results, tools = defaultdict(Counter), Counter()
    runs = 0
    for seed in SEEDS:
        case = ALL[name].generate(seed)
        for wake in ("poll", "push"):
            run = run_case(case, _spec(case["template"]).oracle, wake=wake)
            evaluation = evaluate_case(case, run)
            runs += 1
            for key, value in evaluation["process"].items():
                results[key]["none" if value is None else "pass" if value else "fail"] += 1
            tools.update({row["tool"] for row in run["trajectory"] if row["kind"] == "tool_call"})
    return runs, results, tools


def transient_states(name, hours=SHORT_HOURS):
    """Statuses of the business object that last less than `hours` before something else replaces them, when the
    agent does nothing. A check that needs the agent to see such a state needs a read inside that window."""
    out = {}
    for seed in SEEDS:
        case = ALL[name].generate(seed)
        run = run_case(case, lambda session, call: None, wake="poll")
        record = next(iter(run["initial_state"].get("work_items", {}).values()), None)
        if record is None:
            continue
        from datetime import datetime

        current = (record.get("status"), None)
        stretches = []
        for row in run["trajectory"]:
            if row["kind"] != "world_event":
                continue
            for item in row["changes"].get("work_items", {}).values():
                if item.get("status") != current[0]:
                    t = datetime.fromisoformat(row["t"])
                    if current[1] is not None:
                        stretches.append((current[0], (t - current[1]).total_seconds() / 3600))
                    current = (item.get("status"), t)
        for status, length in stretches:
            if length < hours:
                out.setdefault(status, []).append(round(length, 1))
    return {k: (min(v), len(v)) for k, v in out.items()}


def threshold_rows(name):
    known = constants(name)
    rows = []
    for sentence in re.split(r"(?<=[.;])\s+", " ".join(ALL[name].policy.split())):
        for number, unit in _WORDS.findall(sentence):
            value = float(number)
            options = {value, value * UNITS[unit]} | ({value * 3600, value * 60} if unit.startswith("hour") else set())
            options |= {value / 24} if unit.startswith("hour") else set()
            hit = sorted(o for o in options if o in known)
            rows.append((f"{number} {unit}", sentence[:110], hit))
    return rows


def main():
    lines = ["# 评分、Policy、参考解三方对照（2026-12-15）", "",
             "脚本 `scripts/policy_rubric_oracle.py` 生成，不手改。每个模板三部分：逐项检查、短暂状态、阈值核对。", "",
             "“评分要求”是代码里计算该检查的表达式原文（找不到字典条目的，由别处计算）；“Policy”是 `policy_conditions.py` 里该检查依据的短语；"
             "“参考解”是测试种子上两种唤醒方式共 20 次运行里通过/失败/不计分的次数。", ""]
    problems = []
    for name in ALL:
        runs, results, tools = oracle_rows(name)
        lines += [f"## {name}", "", "| 检查项 | 评分要求（代码原文） | Policy 原文 | 参考解（通过/失败/不计分） | 参考解相关调用 |", "|---|---|---|---|---|"]
        for check, phrase in CONDITIONS[name].items():
            source, _ = scorer_source(name, check)
            counts = results.get(check, Counter())
            named = sorted(t for t in tools if phrase and t in phrase)
            made = ", ".join(f"{t} ✓" for t in named) or "—"
            lines.append("| `{}` | `{}` | {} | {}/{}/{} | {} |".format(
                check, source.replace("|", "\\|"), (phrase or "(无：行为类)").replace("|", "\\|"),
                counts["pass"], counts["fail"], counts["none"], made))
            if counts["fail"]:
                problems.append(f"{name}.{check}: 参考解失败 {counts['fail']}/{runs}")
        transient = transient_states(name)
        lines += ["", "**状态一闪而过（客服什么都不做时，业务状态不到 72 小时就被替换）：** "
                  + ("；".join(f"`{s}` 最短 {h} 小时（{n} 次）" for s, (h, n) in transient.items()) or "无"), ""]
        lines += ["**阈值核对（Policy 里的数字，在评分代码所在模块里有没有同值常数）：**", ""]
        rows = threshold_rows(name)
        if rows:
            lines += ["| 数字 | Policy 句子 | 代码里的同值常数 |", "|---|---|---|"]
            for number, sentence, hit in rows:
                system = SYSTEM_SIDE.get((name, number))
                lines.append(f"| {number} | {sentence.replace('|', '/')} | "
                             f"{hit if hit else system if system else '**没找到**'} |")
                if not hit and not system:
                    problems.append(f"{name}: 阈值 {number} 在评分模块里没有同值常数")
        else:
            lines.append("Policy 里没有带单位的数字。")
        lines.append("")
    lines += ["## 汇总：需要看的地方", ""] + [f"- {p}" for p in problems or ["参考解在所有检查上全部通过；阈值全部对上。"]]
    lines += ["- 只有 credit-delinquency（`clearing`）和 credit-application（四个文件状态）有“一闪而过”的状态。"
              "后者的判定是“看过再通知”：评分只认读到过的状态，所以不读的做法抓不到；这是 12/14 对 403 做过一次规则修改的同一类问题。"
              "其余 18 个模板的业务状态至少停留 72 小时，或不被替换。",
              "- Policy 里的 90 天（income proof）由环境判定，评分器只读系统状态，没有重复这个数字。",
              "- 120 小时：refund_eval 里 `_STUCK = 5 天`，用 `>=` 比较，和 Policy “恰好 120 小时已到限”一致。"]
    out = ROOT / "docs" / "POLICY_RUBRIC_ORACLE_1215.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(len(problems), "things to look at")
    for p in problems:
        print(" ", p)


if __name__ == "__main__":
    main()
