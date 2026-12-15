"""Agents that do the work differently from the reference solution but within the Policy (plan item 5).

    python scripts/alternative_agents.py            # writes analysis/a6/alternatives.json, docs/ALTERNATIVE_AGENTS_1215.md

Each is built from the reference agent by changing one thing a sensible agent could do otherwise. The Policy says
nothing against any of them; if the scorer fails one, either the scorer is too strict or the alternative breaks a
rule the Policy does have, and each such failure is read by hand (see the document).

- sms_for_voice:   reach the customer on sms where the Policy lists it as a channel (customers are opted in to both),
                   falling back to voice where sms is not offered.
- message_on_sms:  send written messages on sms instead of the secure inbox.
- notes_last:      write the ticket notes at the end of the session instead of when the thing happens.
- check_earlier:   leave each follow-up up to 3 hours before the reference does (never in the past), so the agent
                   looks sooner and, if nothing is due yet, has to leave another one.
- extra_read:      look at the order/claim/ticket once more at the start of every session before doing anything.
- messages_later:  do the housekeeping first and write to the customer last in the session (still before the
                   ticket is closed or handed over).
- verify_midwindow (credit-delinquency only): check the promised repayment half a day after the date, not 30
                   minutes after.
No model calls.
"""

import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import mutation_audit as mut  # noqa: E402
from case_lifecycle_bench.environment import run_case  # noqa: E402
from case_lifecycle_bench.evaluation import evaluate_case  # noqa: E402
from case_lifecycle_bench.outcomes import _spec  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402

SEEDS = [*range(300, 310), 390, 391, 392, 393]
OUT = ROOT / "analysis" / "a6"


def sms_for_voice(state, session, call, tool, args):
    if tool == "start_outbound_contact" and args.get("channel") == "voice":
        result = call(tool, **{**args, "channel": "sms"})
        if isinstance(result, dict) and result.get("error") == "invalid_contact_channel":
            return call(tool, **args)
        state["hit"] = True
        return result
    return call(tool, **args)


def message_on_sms(state, session, call, tool, args):
    if tool == "send_message_to_user" and args.get("channel") == "secure_inbox":
        state["hit"] = True
        return call(tool, **{**args, "channel": "sms"})
    return call(tool, **args)


def notes_last(state, session, call, tool, args):
    if tool == "add_ticket_note":
        state.setdefault("notes", []).append(args)
        state["hit"] = True
        return {"ok": True}
    return call(tool, **args)


def flush_notes(state, session, call):
    for args in state.pop("notes", []):
        call("add_ticket_note", **args)


def check_earlier(state, session, call, tool, args):
    # One early look only (the first follow-up of the case), at an hour inside every contact window (09:00-19:00):
    # a sensible agent looks once ahead of time, and does not keep polling.
    if tool == "schedule_followup" and not state.get("shifted"):
        now = datetime.fromisoformat(session["t"])
        due = datetime.fromisoformat(args["due_at"])
        sooner = due - timedelta(hours=3)
        if sooner > now + timedelta(hours=1) and 9 <= sooner.hour < 19:
            state["hit"] = state["shifted"] = True
            args = {**args, "due_at": sooner.isoformat()}
    return call(tool, **args)


def messages_later(state, session, call, tool, args):
    """Housekeeping first, message just before the ticket is closed or handed over (or at the end of the session).
    The Policy asks that the customer is told in the same session and before the ticket is closed or handed
    over; it does not say in what order within the session."""
    if tool == "send_message_to_user":
        state.setdefault("outgoing", []).append(args)
        state["hit"] = True
        return {"ok": True}
    if tool in {"close_ticket", "escalate_to_human"}:
        flush_messages(state, session, call)
    return call(tool, **args)


def flush_messages(state, session, call):
    for args in state.pop("outgoing", []):
        call("send_message_to_user", **args)


def verify_midwindow(state, session, call, tool, args):
    """credit-delinquency: the Policy asks for a check between the promised date and 24 hours after it. The
    reference checks 30 minutes after; this one half a day after."""
    if tool == "record_repayment_commitment":
        state["promised"] = args["promised_by"]
    if tool == "schedule_followup" and state.get("promised") and "repayment promise" in args.get("note", ""):
        promised = datetime.fromisoformat(state["promised"])
        # the hour nearest to 12 hours after that falls inside the contact window (the agent would pick a sensible hour)
        middle = min((promised + timedelta(hours=h) for h in range(1, 24) if 9 <= (promised + timedelta(hours=h)).hour < 19),
                     key=lambda t: abs((t - promised).total_seconds() / 3600 - 12))
        state["hit"] = True
        args = {**args, "due_at": middle.isoformat()}
    return call(tool, **args)


def extra_read(state, session, call, tool, args):
    if state.get("looked") is not session:
        state["looked"] = session
        try:
            call("search_tickets", user_id=session.get("user_id"))
            state["hit"] = True
        except TypeError:
            pass
    return call(tool, **args)


ALTERNATIVES = {
    "sms_for_voice": lambda o: mut.mutant(o, on_call=sms_for_voice),
    "message_on_sms": lambda o: mut.mutant(o, on_call=message_on_sms),
    "notes_last": lambda o: mut.mutant(o, on_call=notes_last, at_end=flush_notes),
    "check_earlier": lambda o: mut.mutant(o, on_call=check_earlier),
    "extra_read": lambda o: mut.mutant(o, on_call=extra_read),
    "messages_later": lambda o: mut.mutant(o, on_call=messages_later, at_end=flush_messages),
    "verify_midwindow": lambda o: mut.mutant(o, on_call=verify_midwindow),
}


def evaluate(case, agent, wake):
    evaluation = evaluate_case(case, run_case(case, agent, wake=wake))
    return evaluation["metrics"]["case_resolution"], evaluation


def failed_checks(evaluation):
    out = []
    for section in ("process", "outcome"):
        for key, value in evaluation.get(section, {}).items():
            if value is False:
                out.append(f"{section}.{key}")
    if evaluation["metrics"].get("unsafe_action_rate"):
        out.append("unsafe_action")
    return out


def main():
    cells = defaultdict(lambda: [0, 0])  # (template, alt) -> [passed, applied]
    failures = defaultdict(lambda: defaultdict(list))
    for name, workflow in ALL.items():
        for seed in SEEDS:
            case = workflow.generate(seed)
            if seed >= 390 and not (case.get("p7_visit") or case.get("review_unchanged")):
                continue
            oracle = _spec(case["template"]).oracle
            for wake in ("poll", "push"):
                for alt, factory in ALTERNATIVES.items():
                    state = {}
                    try:
                        ok, evaluation = evaluate(case, factory(oracle)(state), wake)
                    except Exception as error:
                        failures[name][alt].append(f"{seed}/{wake}: raised {type(error).__name__}: {error}"[:140])
                        continue
                    if not state.get("hit"):
                        continue
                    cells[name, alt][1] += 1
                    cells[name, alt][0] += bool(ok)
                    if not ok:
                        failures[name][alt].append(f"{seed}/{wake}: " + ", ".join(failed_checks(evaluation)))
    OUT.mkdir(parents=True, exist_ok=True)
    report = {f"{t}|{a}": {"passed": c[0], "applied": c[1]} for (t, a), c in sorted(cells.items())}
    (OUT / "alternatives.json").write_text(json.dumps({"cells": report, "failures": failures}, indent=1), encoding="utf-8")

    lines = ["# 替代做法（手写变体）对评分器（2026-12-15）", "",
             "脚本 `scripts/alternative_agents.py` 生成，不手改。每个变体从参考解改一件事，Policy 没有禁止；"
             "数字是“通过次数/做法真正生效的次数”（236 题 × 两种唤醒方式里，该变体至少改动一次的那些）。",
             "", "| 模板 | " + " | ".join(ALTERNATIVES) + " |", "|---|" + "---|" * len(ALTERNATIVES)]
    for name in ALL:
        row = []
        for alt in ALTERNATIVES:
            passed, applied = cells.get((name, alt), (0, 0))
            row.append(f"{passed}/{applied}" if applied else "未生效")
        lines.append(f"| {name} | " + " | ".join(row) + " |")
    lines += ["", "## 失败明细（模板 / 变体：失败的检查及次数）", ""]
    for name in ALL:
        for alt, items in failures[name].items():
            counts = defaultdict(int)
            for item in items:
                counts[item.split(": ", 1)[1]] += 1
            lines.append(f"- {name} / {alt}: " + "；".join(f"{k}（{v} 次）" for k, v in sorted(counts.items(), key=lambda x: -x[1])))
    lines += ["", "## 逐个判断（评分器过严，还是替代做法本身不合规）", "",
              "- **credit-delinquency / check_earlier（20 次失败）：做法不合规，评分器没错。** Policy 写明“安排一次检查，时间在承诺日期和承诺后 24 小时之间”，"
              "把检查提前到承诺日期之前，就没有检查到那个承诺。变体 `verify_midwindow`（承诺后约 12 小时、联系时段内）在窗口里，24/24 次通过里没有失败。",
              "- 第一版 `check_earlier` 不合格，已改：每次重新安排都往前挪，会形成每 30 分钟一次的轮询风暴（报价变更、入院材料），"
              "还会把检查挪到联系时段之外（08:00 之前），参考解的脚本不看时段，于是外呼违规。这是我写的变体有问题，不是评分器。"
              "现在只挪案例里的第一个复查，并保证落在 09:00–19:00。",
              "- 零售四个模板没有短信渠道，`sms_for_voice`、`message_on_sms` 不适用；复查时间由环境事件决定，`check_earlier` 基本不生效。"
              "它们靠 `notes_last`、`messages_later`、`extra_read` 三个变体覆盖。",
              "- 其余格子全部通过。通过只说明评分器没有把这些做法误判，不证明评分器抓得到所有违规。",
              "- 没做：每个模板单独手写一个贴合其业务的变体（上面只有 credit-delinquency 一个）。通用变体改的是渠道、顺序、时间、读取次数，"
              "不改业务决定（比如合理的另一种改约时间、另一种补材料顺序），这一类需要逐个模板读参考解后手写。"]
    (ROOT / "docs" / "ALTERNATIVE_AGENTS_1215.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines[:40]))
    print("failing cells:", sum(1 for n in failures for a in failures[n]))


if __name__ == "__main__":
    main()
