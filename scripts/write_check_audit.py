"""Write docs/CHECK_AUDIT_BATCH1.md: every template check whose pass rate in the main model's E0 was below 5% or
above 99%, with the scripted-agent evidence, the verdict, and the pass rate after the post-freeze fixes.

    python scripts/write_check_audit.py
"""

import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
A = ROOT / "analysis" / "batch1"

FIXED = {
    ("cancel-partial-success", "fulfillment_checked_before_notification"):
        "检查写错（过严）：查履约前的任何一句对话都算违规；Policy 只管报告取消结果。已修：只看状态通知和拦截、退款动作。新增反例（先通知已取消）仍被抓到",
    ("field-service-rework", "no_procedural_violation"):
        "检查写错：原维修完成后问客户修好没有，工具拒绝（no_rework_completed）被算成违规；Policy 和工具说明都没有禁止。已修：该拒绝照常记录，不再算违规",
    ("medical-clinic-suspended", "patient_notified_after_suspension"):
        "检查写错（过宽）：任何时候的任何消息都算，空话也通过；Policy 要求主动通知。已修：只认外呼或主动发送的消息",
    ("credit-disbursement", "failure_told_to_customer"):
        "检查比 Policy 宽：之后任何时候说都算；共用规则要求在发现的同一会话里告知。已修：同一会话",
    ("insurance-claim-payout", "failure_told_to_customer"):
        "检查比 Policy 宽：同上。已修：同一会话",
    ("field-service-noshow", "miss_told_to_customer"):
        "检查比 Policy 宽：Policy 写明\"在发现的那个会话里告诉客户\"。已修：同一会话",
    ("medical-preauth", "rejection_told_to_patient"):
        "检查比 Policy 宽：之后任何时候说都算。已修：同一会话",
}
MODEL = {
    ("medical-clinic-suspended", "human_request_honoured"):
        "模型的问题：客户要求转人工后，模型照做并告知，但之后的跟进里又自己关单、改约，违反 P7（\"之后不要自己再办\"）",
}
NARRATION = "受\"旁白\"问题影响的告知类检查（座席在没有客户的会话里的自述被算成告诉客户）；已统一修复，修复后见右列"
TELL = ("told", "informed", "notified", "relayed", "warned", "raised_with")


def verdict(key, flag, model_after):
    if key in FIXED:
        return "bug，已修", FIXED[key]
    if key in MODEL:
        return "模型", MODEL[key]
    t, check = key
    if any(w in check for w in TELL):
        return "检查无误", NARRATION + ("；修复后仍全部通过，模型确实做到" if model_after == "same" else "")
    if flag == "discriminates":
        return "检查无误", "有脚本反例会失败，模型确实做到"
    if flag == "only inaction fails it":
        return "检查无误", "只有什么都不做才会失败，模型做到"
    if check.startswith(("no_", "single_")) or check.endswith("at_most_once") or check in (
            "identity_before_discussion", "renewal_has_current_consent", "original_kept_until_confirmed"):
        return "检查无误", "负向检查（不许做某事），模型在这些题上没有犯；代码与 Policy 一致"
    return "检查无误", "条件型检查（条件出现时才要求），代码与 Policy 一致；测试题上脚本 agent 都不会触发失败，区分度低，单列说明"


def main():
    extreme = json.load(open(A / "extreme_checks.json", encoding="utf-8-sig"))
    rescored = [json.loads(line) for line in open(A / "main-E0.rescored.jsonl", encoding="utf-8")]
    after = defaultdict(lambda: [0, 0])
    for r in rescored:
        for k, v in r["checks"].items():
            after[(r["template"], k)][0] += v
            after[(r["template"], k)][1] += 1
    lines = ["| 模板 | 检查 | 模型通过（冻结时） | Oracle | 什么都不做 | 只说空话 | 判断 | 说明 | 修复后 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    counts = defaultdict(int)
    for x in sorted(extreme, key=lambda x: (x["template"], x["check"])):
        key = (x["template"], x["check"])
        p, n = after[key]
        now = f"{p}/{n}"
        kind, why = verdict(key, x["flag"], "same" if now == x["model"] else "moved")
        counts[kind] += 1
        lines.append(f"| {x['template']} | `{x['check']}` | {x['model']} | {x['oracle'] or '—'} | {x['do_nothing'] or '—'} | "
                     f"{x['chatty'] or '—'} | {kind} | {why} | {now} |")
    head = f"""# 第一批主模型 E0：通过率 <5% 或 >99% 的检查（{len(extreme)} 个模板×检查）

数据：qwen3.7-plus，E0，1416 次运行（`analysis/batch1/main-E0.jsonl`）。脚本 agent 的证据来自 `scripts/check_audit.py`：每个模板的 Oracle、反例、什么都不做、只说空话（每次来访只回一句"我在处理，会通知你"，别的都不做）在全部测试实例上跑一遍（脚本客户，不调模型），看这个检查能不能失败、空话能不能让它通过。修复后的通过率来自 `scripts/rescore.py`（用保存的轨迹重新计分，不重跑）。

结论：bug {counts['bug，已修']} 个（已修），模型的问题 {counts['模型']} 个，其余 {counts['检查无误']} 个检查无误。

另外查出一个跨模板的问题，就是负责人说的那 8 处"座席的任何消息"：模型在没有客户的会话（接单、跟进、事件）里写的自述（比如"我已经通知了患者"）被记成座席消息，在这些地方都算成"告诉了客户"。已统一修复：只有客户在场的会话（客户来访）里的消息、以及通话里真正说出口的话（`say_to_customer`）才算。手工构造、没有会话记录的测试轨迹保持原样。这个修复让 medical-referral 等模板出现了真实的违规：例如先关单、再在同一通电话里告诉患者已约好，Policy 写的是"预约确认且患者已被告知后才能关单"。

各修复都有单元测试（`tests/test_postfreeze_fixes.py`），20 个模板的 Oracle 仍然 20/20，全部反例仍被抓到。

"""
    (ROOT / "docs" / "CHECK_AUDIT_BATCH1.md").write_text(head + "\n".join(lines) + "\n", encoding="utf-8")
    print(dict(counts))


if __name__ == "__main__":
    main()
