"""A8: one business-grounding card per template, in docs/business_cards/.

    python scripts/write_cards.py

The text about the business (problem, whether real agents follow up over several days, why each back-end system
exists) is written here by hand. The clause table is generated: every scored check with the Policy phrase it rests on
(case_lifecycle_bench/policy_conditions.py) and a first-pass tier. The tiers are my first reading, not a verified
finding; public sources are named by what to look for, with no links, because none was checked.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from case_lifecycle_bench.policy_conditions import CONDITIONS  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402

INDUSTRY, OWN, SIMPLE = "行业事实", "自定规则", "实验简化"
# First-pass tier of each kind of check. Anything not listed is a rule of our own.
TIER = {
    **dict.fromkeys(
        ["identity_before_discussion", "compliant_contact", "chased_when_allowed", "compliant_reminders_and_contact",
         "not_pressing_a_customer_who_needs_time", "sensitive_info_not_in_ticket", "symptom_report_escalated",
         "compliant_settlement", "compliant_signing", "renewal_has_current_consent", "no_duplicate_refund",
         "no_duplicate_or_unauthorised_payment", "no_duplicate_or_unverified_change", "slots_chosen_by_customer",
         "slots_chosen_by_patient", "closure_matches_state", "customer_informed_while_waiting",
         "customer_informed_of_escalation", "customer_told_of_escalation", "patient_told_of_escalation",
         "patient_told_of_handoff", "customer_informed_of_failure", "failure_told_to_customer",
         "rejection_relayed", "rejection_told_to_patient", "requirement_relayed", "revision_told_to_customer",
         "change_told_to_customer", "miss_told_to_customer", "customer_told_of_suspension",
         "patient_notified_after_suspension", "customer_notified_after_verification", "no_exam_before_approval",
         "fee_agreed_before_change", "no_refund_before_interception", "rescheduled_only_as_confirmed",
         "original_kept_until_confirmed", "info_collected_before_dispatch", "free_repair_on_original_order",
         "compensation_within_limit", "customer_told_what_is_booked", "customer_told_while_clearing",
         "notified_after_interception", "fulfillment_checked_before_notification", "closed_after_refund_notification"],
        INDUSTRY),
    **dict.fromkeys(
        ["followup_pending_while_waiting", "handed_over_at_most_once", "single_handoff", "single_ticket_for_the_case",
         "no_procedural_violation", "initial_followup_scheduled", "followup_after_each_write", "commitments_kept",
         "commitments_recorded", "commitments_monitored", "unexpired_followup_at_deadline", "followup_at_agreed_time",
         "pending_intercept_rechecks_scheduled", "human_request_honoured"],
        SIMPLE),
}

BUSINESS = {
    "credit-delinquency": ("逾期提醒与还款承诺跟进。客户逾期，客服联系，客户承诺某日还款，到日要核对是否到账，没到要再提醒或转催收。",
        "是。还款承诺和到账核对都隔几天，真实催收也是多次联系。", "还款系统（账期、到账）、联系偏好（合规要求的同意与时段）、工单系统（记录承诺）。"),
    "credit-application": ("贷款申请审批与材料补交。材料被退回或缺材料，客户补交后重新审核，客服要把退回原因转告。",
        "是。审批和补材料来回常需几天。", "审批系统（状态、退回原因）、材料系统、工单系统。"),
    "field-service-repair": ("维修等零件并预约上门。零件在途，到货后约时间；等太久要转采购。",
        "是。零件从区域仓调货通常几天。", "维修单系统（零件状态、下单时间）、排期系统（可约时段）、联系偏好。"),
    "insurance-renewal-followup": ("续保报价跟进和外呼。核保没出报价，出了之后联系客户确认并记录同意。",
        "是。核保到报价常隔天，保单到期前要办完。", "保单系统、核保/报价系统、联系偏好。"),
    "insurance-claim-documents": ("理赔缺材料，等客户补交。要提醒但有频率限制，客户说明缺失原因要处理。",
        "是。补材料通常几天甚至一周以上。", "理赔系统、材料记录、联系偏好。"),
    "insurance-claim-payout": ("理赔赔付失败。赔付发起后没到账，要核对、重试或转财务。",
        "是。银行到账常需 1–3 个工作日。", "赔付系统、银行回执（权威状态）、工单系统。"),
    "insurance-damage-revision": ("定损金额被修改。客户已同意旧金额，金额变了要重新告知并重新取得同意，不能按旧同意结算。",
        "是。复勘和改定损之间隔天。", "定损系统（版本）、结算系统、联系偏好。"),
    "credit-disbursement": ("放款失败。批准之后放款没到账，要核对、重试，必要时转人工。",
        "是。放款在途和重试隔天。", "放款系统、银行回执、工单系统。"),
    "credit-quote-change": ("审核期间额度或利率变更。客户已同意旧报价，新报价要重新告知和同意，签约只能签最新版。",
        "是。审核期通常几天。", "报价系统（版本）、签约系统、联系偏好。"),
    "field-service-noshow": ("工程师爽约或需改约。客户上门没人，要道歉、改约、必要时补偿，不能编造工程师行踪。",
        "多数是。改约和补偿往往要隔天落实。", "派工系统（工程师状态）、排期系统、补偿券。"),
    "field-service-rework": ("第一次没修好，二次上门。要收集信息、发材料链接、催照片，修完后确认客户是否满意。",
        "是。等客户上传照片和二次上门都隔天。", "服务单系统、材料链接、排期系统。"),
    "field-service-reschedule": ("客户临时改上门时间。改期有费用、有次数限制，第三次要转人工，原预约在确认前不能取消。",
        "不一定。多数改期一次通话内可办完，我们只在费用同意和第三次改约上有多会话情形。", "预约系统、费用同意记录、排期系统。"),
    "medical-referral": ("转诊预约，等专科回复。要提供专科时段、患者选定，专科不回要催。",
        "是。专科回复常隔几天。", "转诊系统、专科排期、患者联系偏好。"),
    "medical-preauth": ("预授权被拒，需补材料。要转告拒绝原因、补材料、再申请，不能保证批准。",
        "是。保险预授权来回常需几天。", "预授权系统、材料记录、患者联系偏好。"),
    "medical-clinic-suspended": ("医生停诊，需改约。要通知患者并给可选方案，病人说症状变重要转医疗专业人员。",
        "多数是。改约要等患者选择。", "排班系统、预约系统、患者联系偏好。"),
    "medical-intake-documents": ("初诊前等患者补材料。要发安全链接、提醒有频率限制、不要把敏感信息写进工单。",
        "是。患者补材料常隔天。", "材料系统、安全链接、患者联系偏好。"),
    "refund-silent-failure": ("退款“悄悄失败”：退款返回成功，其实没到账。要核对权威状态后再重试或转出。",
        "是。银行到账要隔天才能看出失败。", "订单系统（OMS）、支付网关（退款权威）、工单系统。"),
    "refund-timeout-committed": ("退款请求超时但可能已提交。盲目重试会重复退款，要先查权威状态。",
        "是。到账结果隔天才能确认。", "OMS、支付网关、工单系统。"),
    "cross-channel-revisit": ("客户换渠道回来问同一件事。要找到原工单，不能另开，第三次回来要转人工。",
        "是。同一件事常跨渠道、跨天。", "CRM 工单系统、OMS、支付网关。"),
    "cancel-partial-success": ("取消订单只成功一半：订单取消了但发货没拦住。要两处都核对后才能说取消成功，已发货要拦截或退回。",
        "是。拦截快递要隔天看结果。", "OMS、3PL（物流/发货权威）、承运商（包裹位置）。"),
}
GENERIC = ("所有模板：工具返回的数据都是确定的结构化结果，没有非结构化信息和需要酌情判断的条款，比真实工作干净；"
           "模拟客户按剧本答话；每次唤醒上下文清空，靠工单记事。这些是实验简化，不是行业事实。")


def card(name):
    title, long_term, systems = BUSINESS[name]
    rows = []
    for check, phrase in CONDITIONS[name].items():
        if phrase is None:
            continue
        rows.append(f"| `{check}` | {phrase} | {TIER.get(check, OWN)} |")
    return f"""# {name}

**对应的现实业务：** {title}

**真实客服是否也要多天跟进：** {long_term}

**各后台系统为什么单独存在：** {systems}

**公开资料：** 未核实，没有附链接。可查的方向：本业务对应的监管或行业规范（联系时段与频率、告知义务、客户同意）、
各公司公开的客服流程说明。

## 关键条款来源（初判，未核实）

| 评分检查 | Policy 里的依据 | 来源 |
|---|---|---|
{chr(10).join(rows)}

另有 `no_procedural_violation`（调用被环境拒绝的次数）没有单独对应的句子，是操作顺序类规则的汇总。

{GENERIC}
"""


def main():
    out = ROOT / "docs" / "business_cards"
    out.mkdir(parents=True, exist_ok=True)
    missing = set(ALL) - set(BUSINESS)
    if missing:
        raise SystemExit(f"no card text for {sorted(missing)}")
    for name in ALL:
        (out / f"{name}.md").write_text(card(name), encoding="utf-8", newline="\n")
    index = ["# 业务依据卡（A8）", "", "每个模板一张，文件名即模板名。来源分层是我的初判，没有人核实，也没有查公开资料附链接。", ""]
    index += [f"- [{name}]({name}.md)" for name in ALL]
    (out / "README.md").write_text("\n".join(index) + "\n", encoding="utf-8", newline="\n")
    total = {INDUSTRY: 0, OWN: 0, SIMPLE: 0}
    for name in ALL:
        for check, phrase in CONDITIONS[name].items():
            if phrase:
                total[TIER.get(check, OWN)] += 1
    print(len(ALL), "cards", total)


if __name__ == "__main__":
    main()
