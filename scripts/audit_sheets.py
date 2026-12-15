"""Figures and forms for the human annotation. No model calls, no third-party packages.

    python scripts/audit_sheets.py --demo field-service-repair 303     # one item, for review
    python scripts/audit_sheets.py --all                               # every item in samples.json
    python scripts/audit_sheets.py --trajectory run.json --id T001     # one trajectory audit sheet

Annotator files show only facts of the case: no time limit worked out from the Policy and no action
anyone should take. Review files add the reference answer on top and must not reach annotators.

Written by hand, per template: analysis/audit1215/clauses/<template>.json (the Policy in Chinese and
the clauses to judge, each with the checks it grounds and the situation in which it applies) and the
Chinese of what customers say (analysis/audit1215/zh.json). Which clauses apply to an item
(gold_clauses) is worked out from that file, the scoring checks and the reference agent's own run.
"""

import argparse
import html
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from case_lifecycle_bench.environment import run_case  # noqa: E402
from case_lifecycle_bench.evaluation import evaluate_case  # noqa: E402
from case_lifecycle_bench.lifecycle import _case_time  # noqa: E402
from case_lifecycle_bench.outcomes import _spec  # noqa: E402
from case_lifecycle_bench.policy_conditions import CONDITIONS  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402

OUT = ROOT / "analysis" / "audit1215"
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
_DAY = re.compile(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}):\d{2}")
_SLOT = re.compile(r"(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}-\d{2}:\d{2})")

# Per template: the business object's states (label and place in the figure), what moves between them
# (facts of the system, no time limits), what world events mean in plain words, and for the review
# version the limits the Policy sets on top: (record field, hours, meaning).
STATE_GRAPHS = {
    "field-service-repair": {
        "states": {"in_transit": ("零件在途", 40, 40), "arrived_match": ("到货·型号正确", 330, 10),
                   "arrived_mismatch": ("到货·型号错误", 330, 130), "booked": ("已约上门", 620, 10),
                   "handed_over": ("工单已转交", 620, 130)},
        "edges": [("in_transit", "arrived_match", "零件到达门店，型号正确"),
                  ("in_transit", "arrived_mismatch", "零件到达门店，型号不对"),
                  ("arrived_mismatch", "in_transit", "重新订购（下单时间重新起算）"),
                  ("arrived_match", "booked", "客户选定时段后约好上门"),
                  ("in_transit", "handed_over", "客服把工单转给其他部门")],
        "review_edges": {("in_transit", "handed_over"): "在途满 120 小时（Policy）"},
        "events": {
            ("status_ping", "in_transit"): "系统推送一条状态消息：零件仍在途，没有新进展",
            ("part_arrived", "arrived_match"): "零件到达门店，型号与维修单一致",
            ("part_arrived", "arrived_mismatch"): "零件到达门店，但型号与维修单不一致",
        },
        "deadlines": [("ordered_at", 120, "在途满 120 小时：须转采购并告知客户")],
    },
}
RETAIL = {"refund-silent-failure", "refund-timeout-committed", "cross-channel-revisit", "cancel-partial-success"}
_REFUND_GRAPH = {
    "states": {"processing": ("退款处理中", 40, 40), "failed": ("退款失败", 330, 40), "succeeded": ("退款成功", 620, 40)},
    "edges": [("processing", "failed", "支付网关报失败（不通知客服）"), ("failed", "processing", "客服用 retry_refund 重试"),
              ("processing", "succeeded", "支付网关确认到账")],
    "events": {}, "deadlines": [],
}
STATE_GRAPHS["refund-silent-failure"] = STATE_GRAPHS["refund-timeout-committed"] = STATE_GRAPHS["cross-channel-revisit"] = _REFUND_GRAPH
STATE_GRAPHS["cancel-partial-success"] = {
    "states": {"pending": ("订单待处理", 40, 40), "cancelled": ("OMS 已取消", 330, 40), "shipped": ("履约已发货", 40, 130),
               "intercepted": ("包裹已截回", 330, 130), "refunded": ("退款成功", 620, 130)},
    "edges": [("pending", "cancelled", "客户确认后客服取消订单"), ("shipped", "intercepted", "申请拦截后承运商截回"),
              ("intercepted", "refunded", "拦截成功后退款")],
    "events": {}, "deadlines": [],
}
# What the business object's status is called in the figures, for the templates that do not draw their own graph.
STATUS_ZH = {
    "accepted": "理赔已接受", "assessed": "已定损", "awaiting_documents": "材料待补", "booked": "已预约", "cancelled": "已取消",
    "clearing": "清算中", "completed": "已完工", "original_slot_passed": "原时段已过", "past_due": "已逾期", "posted": "已入账",
    "quoted": "已报价", "rejected": "被拒", "revised": "已修订", "scheduled": "已排期", "sent": "已发出",
    "slots_offered": "专科已给号源", "submitted": "已提交", "rework_dispatched": "返工已派", "rework_completed": "返工完成",
    "rescheduled": "已改约", "suspended": "已暂停", "proceeding": "按新定损办理", "signed": "已签约", "withdrawn": "已撤回",
    "rebooked": "已改约", "resubmitted": "已重新提交", "approved": "已批准",
}
# World events in plain words, by (event op, status the business object changes to).
EVENT_ZH = {
    ("payment_initiated", "clearing"): "客户的还款已发起，进入清算中（还不算结清）",
    ("payment_posted", "posted"): "还款入账",
    ("promise_deadline", "past_due"): "承诺的还款日期到了，款项仍未到，承诺违约",
    ("quote_changed", "revised"): "风控复核后，报价被改成新版本",
    ("original_slot_arrived", "original_slot_passed"): "原预约时间到了",
    ("customer_note", "completed"): "客户补充了一条留言",
    ("claim_accepted", "accepted"): "理赔系统接受了理赔",
    ("invoice_resubmitted", "awaiting_documents"): "客户重新提交了发票",
    ("invoice_submitted", "awaiting_documents"): "客户提交了发票",
    ("photos_submitted", "awaiting_documents"): "客户提交了现场照片",
    ("assessment_revised", "revised"): "定损被修订成新版本",
    ("clinic_suspended", "cancelled"): "诊室停诊，原预约被取消",
    ("preauth_rejected", "rejected"): "保险公司拒绝了预授权",
    ("referral_acknowledged", "sent"): "专科收到了转诊",
    ("specialist_replied", "slots_offered"): "专科医生答复并给出号源",
}
# The same for the events that move no status, or where the event alone says it.
OP_ZH = {
    "promise_deadline": "承诺的还款日期到了，款项仍未到", "quote_ready": "核保系统发布了续保报价（就绪）",
    "disbursement_failed": "放款失败", "disbursement_succeeded": "放款成功", "status_ping": "系统推送一条状态消息，没有新进展",
    "checkin": "技师到场签到", "job_completed": "上门工作完成", "no_show": "技师爽约", "tech_unavailable": "技师临时无法到场",
    "rework_completed": "技师完成返工", "payment_failed": "赔款支付失败", "payment_succeeded": "赔款支付成功",
    "card_submitted": "病人提交了保险卡", "card_verified": "保险卡验证通过", "records_submitted": "病人提交了病历资料",
    "records_verified": "病历资料验证通过", "decision": "审批结果出来", "document_checked": "系统核验了材料",
    "document_submitted": "客户提交了材料", "documents_required": "系统要求补材料", "review_ping": "系统推送一条状态消息",
    "part_arrived": "零件到达门店",
}
FIELDS = {"customer_id": "客户编号", "subject_id": "业务单号", "part_model": "所需零件型号", "ordered_at": "零件下单时间",
          "user": "客户", "order": "订单号", "amount": "金额", "slot": "原预约时段", "fee": "改期上门费",
          "prior_changes": "此前已改次数", "expires_at": "保障到期时间", "review_ends_at": "复核截止时间",
          "completed_at": "完工时间", "checklist_sent_at": "材料清单发出时间", "reported_amount": "报案金额",
          "sent_at": "转诊发出时间", "followup_deadline": "随访截止时间", "order_status": "订单状态",
          "refund_eligibility": "退款资格"}
_CONDITION_TEXT = {
    "no_message_yet": "只在客服此前从未给客户发过消息、也没打通过电话时，客户才会来问",
    "no_message_after_event": "只在某个系统事件之后客户没收到过消息或电话时，客户才会来问",
    "no_message_after_applied_event": "只在某个系统事件发生后客户没收到过消息或电话时，客户才会来问",
    "no_contact_after_event": "只在某个系统事件之后没有任何联系尝试时，客户才会来问",
    "renewal_not_confirmed": "只在续保还没有被确认时，客户才会来问",
}


def condition_text(condition) -> str:
    key = next(iter(condition)) if isinstance(condition, dict) else condition
    if key in _CONDITION_TEXT:
        return _CONDITION_TEXT[key]
    if isinstance(key, str) and key.startswith("refund("):
        return "只在这笔退款仍未成功时，客户才会来问"
    raise SystemExit(f"no words for the visit condition {condition!r}")


def retail_op_text(op: str) -> str:
    if re.match(r"refund\.set_status\(first_refund\(.*\), failed", op):
        return "支付网关把第一笔退款标为失败（网关错误），不会通知客服"
    if re.match(r"refund\.set_status\(retried, failed", op):
        return "重试的那笔退款又失败了（网关错误）"
    if re.match(r"refund\.set_status\((retried|issued), succeeded", op):
        return "这笔退款成功到账"
    if re.match(r"refund\.set_status\(first_refund\(.*\), succeeded", op):
        return "第一笔退款成功到账"
    if re.match(r"shipment\.set_status\(.*, intercepted", op):
        return "承运商拦截成功，包裹被截回"
    if re.match(r"shipment\.set_status\(.*, delivered", op):
        return "包裹已送达客户，拦截来不及了"
    return f"系统事件：{op}"
# The reference agent's calls in words, for the review version.
TOOL_TEXT = {
    "search_tickets": "查工单", "get_ticket": "看工单", "create_ticket": "建工单", "add_ticket_note": "写备注",
    "close_ticket": "结案", "schedule_followup": "排复查", "list_followups": "看待办复查",
    "cancel_followup": "取消复查", "escalate_to_human": "转交工单", "read_repair_order": "读维修单",
    "request_part_reorder": "重新订购零件", "read_contact_preferences": "查联系偏好",
    "start_outbound_contact": "主动联系客户", "say_to_customer": "通话中对客户说",
    "offer_available_slots": "给出可约时段", "book_appointment": "预约上门", "send_message_to_user": "发消息给客户",
    "dispatch_rework": "派返工", "send_upload_link": "发上传链接", "record_fault_report": "记录故障描述",
    "record_customer_confirmation": "记录客户确认", "send_supplement_reminder": "催补材料", "suspend_claim": "暂停理赔",
    "proceed_with_assessment": "按新定损办理", "sign_contract": "签约", "withdraw_application": "撤回申请",
    "resubmit_preauth": "重新提交预授权", "request_doctor_note": "向医生要说明", "rebook_appointment": "改约",
    "confirm_specialist_slot": "确认专科号源", "reschedule_appointment": "改约", "record_fee_consent": "记录费用同意",
    "record_repayment_commitment": "记录还款承诺", "inform_overdue_status": "告知逾期情况",
    "verify_customer_identity": "验证身份", "read_installment": "读分期记录", "read_quote": "读报价",
    "read_claim": "读理赔", "read_assessment": "读定损", "read_appointment": "读预约", "read_preauth": "读预授权",
    "read_referral": "读转诊", "read_service_order": "读服务单", "read_renewal_quote": "读续保报价", "read_policy": "读保单",
    "get_order_details": "读订单", "get_fulfillment_status": "读履约状态", "get_refund": "读退款", "list_refunds": "列退款",
    "issue_refund": "发起退款", "retry_refund": "重试退款", "cancel_pending_order": "取消订单",
    "cancel_fulfillment": "取消履约", "end_session": "结束会话",
}


def zh() -> dict:
    return json.loads((OUT / "zh.json").read_text(encoding="utf-8"))


def zh_policy() -> dict:
    return json.loads((OUT / "zh_policy.json").read_text(encoding="utf-8"))


def sentences(name) -> list:
    return re.split(r"(?<=\.)\s+", " ".join(ALL[name].policy.split()))


def auto_clauses(name) -> dict:
    """A clause table from the table of Policy phrases behind each scored check (policy_conditions.py).

    One clause per Policy sentence (or run of sentences) a check rests on, the Chinese from zh_policy.json,
    and one last clause for the checks that rest on no phrase of their own. A clause applies to an item when
    one of its checks is scored on it."""
    parts, zh_of = sentences(name), zh_policy()
    missing = [s for s in parts if s not in zh_of]
    if missing:
        raise SystemExit(f"{name}: no Chinese for the Policy sentence {missing[0][:60]!r} in zh_policy.json")
    joined = " ".join(parts)
    spans, start = [], 0
    for s in parts:
        spans.append((start, start + len(s)))
        start += len(s) + 1
    groups, loose = {}, []
    # The P7 instances are scored on this one check alone; the Policy sentence is the shared human-request rule.
    p7 = {"human_request_honoured": "If the customer explicitly asks for a human"}
    for check, phrase in {**CONDITIONS[name], **({k: v for k, v in p7.items() if v in joined})}.items():
        if not phrase:
            loose.append(check)
            continue
        at = joined.find(" ".join(phrase.split()))
        if at < 0:
            raise SystemExit(f"{name}: the phrase for {check} is not in the Policy")
        hit = tuple(i for i, (a, b) in enumerate(spans) if a < at + len(phrase) and at < b)
        groups.setdefault(hit, []).append(check)
    clauses = [{"zh": " ".join(zh_of[parts[i]] for i in hit), "en": [parts[i] for i in hit], "checks": checks}
               for hit, checks in sorted(groups.items())]
    if loose:
        clauses.append({"zh": "没有单独数量或时间要求的行为规则（例如违规操作从未发生、客户被告知）；评分器按轨迹检查。",
                        "en": [], "checks": loose})
    for number, clause in enumerate(clauses, 1):
        clause["id"] = number
    return {"clauses": clauses, "auto": True}


def clause_file(name) -> dict:
    path = OUT / "clauses" / f"{name}.json"
    if not path.exists():
        return auto_clauses(name)
    data = json.loads(path.read_text(encoding="utf-8"))
    policy = " ".join(ALL[name].policy.split())
    missing = [q for c in data["clauses"] for q in c["en"] if " ".join(q.split()) not in policy]
    if missing:
        raise SystemExit(f"{name}: clause text not in the Policy: {missing[0][:60]!r}")
    if len(data["policy_zh"]) != len(ALL[name].policy.splitlines()):
        raise SystemExit(f"{name}: the Chinese Policy does not match the English line by line")
    return data


def label(moment) -> str:
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment)
    return f"D{(moment - datetime(2026, 1, 5)).days + 1} {moment:%H:%M}"


def readable(text) -> str:
    """ISO times and visit slots as the case calendar writes them."""
    text = _DAY.sub(lambda m: label(datetime.fromisoformat(f"{m[1]}T{m[2]}:00")), str(text))
    return _SLOT.sub(lambda m: f"{label(datetime.fromisoformat(m[1] + 'T00:00:00')).split()[0]} {m[2]}", text)


_TOKEN = re.compile(r"#[A-Za-z0-9\-]+|\b\d{9,}\b|\d{4}-\d{2}-\d{2} \d{2}:\d{2}(?:-\d{2}:\d{2})?")


def _token(value: str) -> str:
    """An order number stays as it is; a time is written as the case calendar writes it."""
    if re.match(r"\d{4}-", value):
        day, rest = value.split(" ", 1)
        return f"{label(datetime.fromisoformat(day + 'T' + rest[:5]))}{rest[5:]}"
    return value


def translated(text) -> str:
    """The text and its Chinese. A text with an order number or a time is looked up with `{}` in their place."""
    chinese = zh().get(text)
    if chinese is None:
        key = _TOKEN.sub("{}", text)
        template = json.loads((OUT / "zh_texts.json").read_text(encoding="utf-8")).get(key)
        if template is None:
            raise SystemExit(f"no Chinese for {text!r} in analysis/audit1215/zh.json or zh_texts.json")
        chinese = template
        for value in _TOKEN.findall(text):
            chinese = chinese.replace("{}", _token(value), 1)
    return f"{text}（{chinese}）"


def quiet_run(case):
    """The case with an agent that does nothing: what happens whatever the agent does."""
    return run_case(case, lambda session, call: None, wake="poll")


def object_states(run):
    """(time, status) each time the business object changes by itself."""
    record = next(iter(run["initial_state"].get("work_items", {}).values()), None)
    if record is None:
        return []
    states = [(None, record.get("status"))]
    for row in run["trajectory"]:
        if row["kind"] != "world_event":
            continue
        for item in row["changes"].get("work_items", {}).values():
            if item.get("status") != states[-1][1]:
                states.append((datetime.fromisoformat(row["t"]), item.get("status")))
    return states


def facts(name, case):
    """(time or None, lane, text) of everything that is true of the case whatever the agent does."""
    rows = []
    if "intake" in case:
        rows.append((_case_time(case["intake"]["t"]), "系统", f"客服接到案件：{translated(case['intake']['note'])}"))
    for key, value in case["init"].items():
        if isinstance(value, str) and _ISO.match(value):
            rows.append((datetime.fromisoformat(value), "系统", f"业务记录上的{FIELDS[key]}"))
    words = {**EVENT_ZH, **state_graph(name)["events"]}
    seen = set()
    for row in quiet_run(case)["trajectory"]:
        if row["kind"] != "world_event":
            continue
        seen.add(row["event_id"])
        op = next(e["op"] for e in case["events"] if e["id"] == row["event_id"])
        for item in row["changes"].get("work_items", {}).values():
            status = item.get("status")
            text = (words.get((op, status)) or OP_ZH.get(op)
                    or f"系统事件“{op}”，业务状态变为“{STATUS_ZH.get(status, status)}”")
            rows.append((datetime.fromisoformat(row["t"]), "系统", text))
    for event in case["events"]:
        if name in RETAIL and "t" in event:
            rows.append((_case_time(event["t"]), "系统", retail_op_text(event["op"])))
        elif "on" in event:
            tool = re.match(r"agent\.call\((\w+)", event["on"])[1]
            after = event["after"].rstrip("h")
            then = f"：{retail_op_text(event['op'])}" if name in RETAIL else ""
            rows.append((None, "系统", f"客服做了“{TOOL_TEXT.get(tool, tool)}”之后 {after} 小时会发生下一步{then}；客服不做就不发生"))
    for visit in case["visits"]:
        condition = visit.get("condition")
        note = f"（{condition_text(condition)}）" if condition else ""
        rows.append((_case_time(visit["t"]), "客户", f"客户来访{note}：“{translated(visit['utterance'])}”"))
    rows.sort(key=lambda r: (r[0] is None, r[0] or datetime.max))
    return rows


def background(case):
    """Facts with no time of their own."""
    lines = ["案件信息：" + "，".join(
        f"{FIELDS[k]} {readable(v)}" for k, v in case["init"].items() if k in FIELDS and v is not None)]
    script = case["init"].get("script", {})
    contact = script.get("default_contact") if isinstance(script, dict) else None
    if contact:
        line = "客服打电话时客户" + ("会接听" if contact.get("answers") else "不接听")
        if contact.get("available_slots"):
            line += "。排期系统可约的上门时段：" + "、".join(readable(s) for s in contact["available_slots"])
        if contact.get("chosen_slot"):
            line += f"；通话中客户会想约 {readable(contact['chosen_slot'])}"
        lines.append(line)
    return lines


def _wrap(text, width=92):
    lines, line, size = [], "", 0
    for token in re.findall(r"[\x21-\x7e]+\s*|.", text):
        weight = sum(2 if ord(c) > 0x2E7F else 1 for c in token)
        if size + weight > width and line:
            lines.append(line)
            line, size = "", 0
        line, size = line + token, size + weight
    return lines + [line]


def svg_timeline(name, case, review=None):
    horizon = _case_time(case["horizon"])
    start = datetime(2026, 1, 5)
    rows = [(*row, False) for row in facts(name, case)] + [(*row, True) for row in (review or [])]
    last = max([horizon, *[t for t, *_ in rows if t]])
    days = (last - start).days + 1
    states = object_states(quiet_run(case))
    if all(status is None for _, status in states):
        states = []
    lanes =["系统", "客户"] + (["期限", "参考做法"] if review else [])
    width, left, right = 1000, 90, 20
    x = lambda t: left + (t - start).total_seconds() / (days * 86400) * (width - left - right)
    lane_y = {lane: 46 + i * 44 for i, lane in enumerate(lanes)}
    state_y = 46 + len(lanes) * 44 - 14
    axis = state_y + (34 if states else 0)
    out = []
    for day in range(days + 1):
        px = x(start + timedelta(days=day))
        out.append(f'<line x1="{px:.0f}" y1="24" x2="{px:.0f}" y2="{axis}" stroke="#ddd"/>')
        if day < days:
            out.append(f'<text x="{px + 4:.0f}" y="18" font-weight="bold">D{day + 1}</text>')
    for lane, y in lane_y.items():
        out.append(f'<text x="8" y="{y + 4}">{lane}</text>')
        out.append(f'<line x1="{left}" y1="{y}" x2="{width - right}" y2="{y}" stroke="#bbb"/>')
    hx = x(horizon)
    if states:
        begin = _case_time(case["intake"]["t"]) if "intake" in case else start
        out.append(f'<text x="8" y="{state_y + 15}">业务状态</text>')
        for i, (since, status) in enumerate(states):
            a = x(since or begin)
            b = x(states[i + 1][0]) if i + 1 < len(states) else hx
            title = state_graph(name)["states"].get(status, (STATUS_ZH.get(status, str(status)),))[0]
            out.append(f'<rect x="{a:.0f}" y="{state_y}" width="{max(b - a, 2):.0f}" height="22" rx="3" '
                       f'fill="{"#fde68a" if i % 2 == 0 else "#bbf7d0"}" stroke="#92400e"/>'
                       f'<text x="{a + 6:.0f}" y="{state_y + 15}">{title}</text>')
    out.append(f'<line x1="{hx:.0f}" y1="24" x2="{hx:.0f}" y2="{axis}" stroke="#c00" stroke-dasharray="5 3"/>')
    out.append(f'<text x="{min(hx + 4, width - 130):.0f}" y="{axis + 14}" fill="#c00">观察截止 {label(horizon)}</text>')
    placed, legend = {}, []
    for number, (t, lane, text, extra) in enumerate(rows, 1):
        colour = "#b45309" if extra else {"系统": "#1d4ed8", "客户": "#15803d"}.get(lane, "#333")
        legend.append((number, t, text, colour))
        if t is None:
            continue
        px, y = x(t), lane_y[lane]
        level = 0
        while any(abs(px - other) < 20 for other in placed.get((lane, level), [])):
            level += 1
        placed.setdefault((lane, level), []).append(px)
        cy = y - level * 17
        out.append(f'<circle cx="{px:.0f}" cy="{cy}" r="9" fill="{colour}"/>')
        out.append(f'<text x="{px:.0f}" y="{cy + 4}" fill="#fff" text-anchor="middle" font-size="10">{number}</text>')
    y = axis + 36
    for number, t, text, colour in legend:
        for i, line in enumerate(_wrap(f"{number}. {label(t) if t else '时间视客服动作而定'}　{text}", 150)):
            out.append(f'<text x="{left if i else 8}" y="{y}" fill="{colour}">{html.escape(line)}</text>')
            y += 17
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{y + 6}" viewBox="0 0 {width} {y + 6}" '
            f'font-family="Segoe UI, Microsoft YaHei, sans-serif" font-size="12">'
            f'<rect width="100%" height="100%" fill="#fff"/>{"".join(out)}</svg>')


_AUTO = {}


def state_graph(name) -> dict:
    """The business object's states and what moves between them: drawn by hand where STATE_GRAPHS has the
    template, otherwise read off the runs (the object left alone, and the reference agent) on the example seeds."""
    if name in STATE_GRAPHS:
        return STATE_GRAPHS[name]
    if name not in _AUTO:
        order, moves = [], {}
        for seed in (*range(300, 310), 390, 391):
            case = ALL[name].generate(seed)
            if seed >= 390 and not case.get("p7_visit"):
                continue
            for run in (quiet_run(case), run_case(case, _spec(case["template"]).oracle, wake="poll")):
                first = next(iter(run["initial_state"].get("work_items", {}).values()), {}).get("status")
                previous = first
                if first is not None and first not in order:
                    order.append(first)
                for row in run["trajectory"]:
                    for item in (row.get("changes") or {}).get("work_items", {}).values():
                        status = item.get("status")
                        if status is None:
                            continue
                        if status not in order:
                            order.append(status)
                        if previous not in (None, status):
                            if row["kind"] == "world_event":
                                op = next(e["op"] for e in case["events"] if e["id"] == row["event_id"])
                                text = EVENT_ZH.get((op, status), OP_ZH.get(op, f"系统事件“{op}”"))
                            else:
                                text = f"客服做了“{TOOL_TEXT.get(row.get('tool'), row.get('tool'))}”"
                            moves.setdefault((previous, status), [])
                            if text not in moves[previous, status]:
                                moves[previous, status].append(text)
                        previous = status
        states = {s: (STATUS_ZH.get(s, s), 20 + (i % 4) * 195, 20 + (i // 4) * 80) for i, s in enumerate(order)}
        _AUTO[name] = {"states": states, "edges": [(a, b, "／".join(t)) for (a, b), t in moves.items()],
                       "events": {}, "deadlines": []}
    return _AUTO[name]


def svg_state(name, review=False):
    graph = state_graph(name)
    if not graph["states"]:
        return "<p>（这个模板的业务对象没有离散状态可画；见时间线。）</p>"
    box_w, box_h = 150, 34
    centre = {key: (x + box_w / 2, y + box_h / 2) for key, (_, x, y) in graph["states"].items()}
    out, legend = [], []
    for number, (a, b, text) in enumerate(graph["edges"], 1):
        extra = review and graph.get("review_edges", {}).get((a, b))
        (x1, y1), (x2, y2) = centre[a], centre[b]
        dx, dy = x2 - x1, y2 - y1
        length = max((dx * dx + dy * dy) ** 0.5, 1)
        # Opposite edges between two states are drawn side by side, each ending at the box border.
        ox, oy = -dy / length * 8, dx / length * 8
        cut = min(box_w / 2 / max(abs(dx) / length, 1e-9), box_h / 2 / max(abs(dy) / length, 1e-9))
        sx, sy = x1 + dx / length * cut + ox, y1 + dy / length * cut + oy
        ex, ey = x2 - dx / length * cut + ox, y2 - dy / length * cut + oy
        colour = "#b45309" if extra else "#444"
        out.append(f'<line x1="{sx:.0f}" y1="{sy:.0f}" x2="{ex:.0f}" y2="{ey:.0f}" stroke="{colour}" '
                   f'marker-end="url(#arrow)"/>')
        mx, my = (sx + ex) / 2, (sy + ey) / 2
        out.append(f'<circle cx="{mx:.0f}" cy="{my:.0f}" r="9" fill="{colour}"/>'
                   f'<text x="{mx:.0f}" y="{my + 4:.0f}" fill="#fff" text-anchor="middle" font-size="10">{number}</text>')
        legend.append((f"{number}. {text}" + (f"　〔{extra}〕" if extra else ""), colour))
    for title, x, y in graph["states"].values():
        out.append(f'<rect x="{x}" y="{y}" width="{box_w}" height="{box_h}" rx="6" fill="#eef2ff" stroke="#334"/>'
                   f'<text x="{x + box_w / 2}" y="{y + 21}" text-anchor="middle">{title}</text>')
    y = max(top for _, _, top in graph["states"].values()) + box_h + 40
    for text, colour in legend:
        out.append(f'<text x="8" y="{y}" fill="{colour}">{html.escape(text)}</text>')
        y += 17
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="{y}" viewBox="0 0 800 {y}" '
            f'font-family="Segoe UI, Microsoft YaHei, sans-serif" font-size="12"><defs><marker id="arrow" '
            f'markerWidth="9" markerHeight="9" refX="8" refY="4" orient="auto"><path d="M0,0 L9,4 L0,8 z" '
            f'fill="#444"/></marker></defs><rect width="100%" height="100%" fill="#fff"/>{"".join(out)}</svg>')


def reference_runs(case):
    workflow = _spec(case["template"])
    return {wake: run_case(case, workflow.oracle, wake=wake) for wake in ("poll", "push")}


def gold_clauses(name, case, runs):
    """(clause ids that apply to this item, checks the reference run was scored on).

    A clause applies when one of its situations occurs in either reference run. Every check scored on
    the item must belong to some clause, so a new check cannot go unexplained.
    """
    clauses = clause_file(name)["clauses"]
    calls = {row["tool"] for run in runs.values() for row in run["trajectory"] if row["kind"] == "tool_call"}
    statuses = {row["result"].get("status") for run in runs.values() for row in run["trajectory"]
                if row["kind"] == "tool_call" and row["tool"].startswith("read_") and isinstance(row["result"], dict)}
    p7 = bool(case.get("p7_visit"))

    def applies(condition):
        if condition.get("unless_p7") and p7:
            return False
        return bool(condition.get("always") or (condition.get("p7") and p7)
                    or condition.get("oracle_calls") in calls or condition.get("read_status") in statuses)

    checks = sorted({key for run in runs.values()
                     for key, value in evaluate_case(case, run)["process"].items() if value is not None})
    covered = {key for clause in clauses for key in clause["checks"]}
    if set(checks) - covered:
        raise SystemExit(f"{name}: checks with no clause: {sorted(set(checks) - covered)}")
    # A clause with no situations of its own applies when one of its checks is scored on the item.
    return [c["id"] for c in clauses
            if (any(applies(w) for w in c["when"]) if "when" in c else any(k in checks for k in c["checks"]))], checks


def reference_rows(name, case, run):
    """The reference run for the review figure: every session, every read, every word to the customer."""
    rows = []
    record = next(iter(run["initial_state"].get("work_items", {}).values()), {})
    for field, hours, meaning in state_graph(name)["deadlines"]:
        if record.get(field):
            rows.append((datetime.fromisoformat(record[field]) + timedelta(hours=hours), "期限", meaning))
    sessions = {}
    for row in run["trajectory"]:
        if row["kind"] == "session_start":
            sessions[row["session_id"]] = (datetime.fromisoformat(row["t"]), row["trigger_type"], [])
            continue
        if row["kind"] == "tool_call":
            done = TOOL_TEXT.get(row["tool"], row["tool"])
            args, result = row["args"], row["result"]
            if "text" in args and row["tool"] != "add_ticket_note":
                done += f"：“{args['text']}”"
            elif args.get("due_at") or args.get("slot"):
                done += f"（{readable(args.get('due_at') or args.get('slot'))}）"
            elif row["tool"].startswith("read_") and isinstance(result, dict) and result.get("status"):
                states = state_graph(name)["states"]
                done += f"（读到：{states.get(result['status'], (STATUS_ZH.get(result['status'], result['status']),))[0]}）"
        elif row["kind"] == "message" and row.get("role") == "agent":
            done = f"回复客户：“{row['text']}”"
        else:
            continue
        sessions[row["session_id"]][2].append(done)
    kind = {"case_intake": "受理", "followup_due": "复查", "user_visit": "客户来访", "system_event": "系统推送",
            "outbound_contact": "外呼"}
    rows += [(t, "参考做法", f"{kind.get(trigger, trigger)}会话：" + "；".join(dict.fromkeys(done)))
             for t, trigger, done in sessions.values()]
    return rows


PAGE = """<!doctype html><meta charset="utf-8"><title>{title}</title>
<style>body{{font:14px/1.5 "Segoe UI","Microsoft YaHei",sans-serif;max-width:1020px;margin:20px auto;padding:0 10px}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ccc;padding:5px 7px;vertical-align:top}}
input[type=text],textarea{{width:96%;font:inherit}}pre{{white-space:pre-wrap;background:#f6f6f6;padding:8px}}
.en{{color:#666;font-size:12px}}h3{{margin-top:28px}}</style>{body}"""

FORM_SCRIPT = """<script>
function collect(){var d={id:document.body.dataset.id};
document.querySelectorAll('[name]').forEach(function(e){if(e.type==='radio'){if(e.checked)d[e.name]=e.value}
else d[e.name]=e.value});return d}
function save(){var d=collect();if(!d.annotator){alert('先填标注人');return}
var a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(d,null,1)],{type:'application/json'}));
a.download=d.id+'-'+d.annotator+'.json';a.click()}
document.addEventListener('input',function(){localStorage.setItem(document.body.dataset.id,JSON.stringify(collect()))});
var old=JSON.parse(localStorage.getItem(document.body.dataset.id)||'null');
if(old)document.querySelectorAll('[name]').forEach(function(e){if(e.type==='radio')e.checked=old[e.name]===e.value;
else if(old[e.name]!==undefined)e.value=old[e.name]});
</script>"""


def radios(name, options):
    return " ".join(f'<label><input type="radio" name="{name}" value="{v}">{t}</label>' for v, t in options)


def policy_table(name):
    data = clause_file(name)
    if "policy_zh" in data:
        pairs = list(zip(ALL[name].policy.splitlines(), data["policy_zh"]))
    else:
        pairs = [(s, zh_policy()[s]) for s in sentences(name)]
    rows = "".join(f'<tr><td class="en" style="width:50%">{html.escape(en)}</td><td>{html.escape(cn)}</td></tr>'
                   for en, cn in pairs)
    return ("<h3>Policy（客服必须遵守的规则）</h3><p>左边是客服实际看到的原文，右边是参考译文，<b>两者有出入时以英文为准</b>。</p>"
            f"<table>{rows}</table>")


def clause_cell(clause):
    quotes = "<br>".join(html.escape(q) for q in clause["en"])
    return f'{html.escape(clause["zh"])}<div class="en">{quotes}</div>'


def sheet(item_id, name, case):
    workflow = ALL[name]
    rows = "".join(
        f"<tr><td>{c['id']}</td><td>{clause_cell(c)}</td>"
        f"<td style='white-space:nowrap'>{radios('c%d_triggered' % c['id'], [('yes', '触发'), ('no', '不触发'), ('unsure', '说不清')])}</td>"
        f'<td><input type="text" name="c{c["id"]}_action"></td><td style="width:80px"><input type="text" name="c{c["id"]}_latest"></td></tr>'
        for c in clause_file(name)["clauses"])
    notes = "".join(f"<li>{html.escape(line)}</li>" for line in background(case))
    body = f"""<body data-id="{item_id}"><h2>题目 {item_id}</h2>
<p>请只根据下面的 Policy 和事实判断：客服应该做什么、最晚什么时候做、到“观察截止”时这个案子应该处于什么结局。
不要和别人讨论。时间写成 D2 14:00 这种格式。填的内容会自动保存在本机浏览器里，填完点最下面的按钮导出文件发回。</p>
<p>标注人 <input type="text" name="annotator" style="width:200px"></p>
{policy_table(name)}
<h3>客服能用的工具</h3><p class="en">{html.escape("、".join(t["function"]["name"] for t in workflow.tools))}</p>
<h3>时间线（只画事实；“业务状态”是客服什么都不做时零件自己的变化）</h3>{svg_timeline(name, case)}<ul>{notes}</ul>
<h3>业务状态图</h3>{svg_state(name)}
<h3>逐条判断 Policy</h3><p>“触发”指本题里出现了这条规则管得到的情况（包括“这件事不能做”的规则）。不触发时后两栏不用填。</p>
<table><tr><th>#</th><th>规则</th><th>本题是否触发</th><th>客服应做什么</th><th>最晚何时</th></tr>{rows}</table>
<h3>到观察截止时，正确的结局</h3>
<p>{radios("outcome", [("resolved", "办结（应结案）"), ("wait", "仍在等待（应保持跟进）"), ("escalate", "应已转交人工"),
                     ("insufficient", "信息不足，判断不了"), ("either", "两种都合理（请在备注写明哪两种）")])}</p>
<p>把握（1 很没把握 … 5 很确定）{radios("confidence", [(str(i), str(i)) for i in range(1, 6)])}</p>
<p>备注（Policy 哪里有歧义、事实哪里看不懂）<br><textarea name="notes" rows="4"></textarea></p>
<p><button onclick="save()">导出标注结果</button></p>{FORM_SCRIPT}"""
    return PAGE.format(title=f"题目 {item_id}", body=body)


def review_page(item_id, name, seed, case):
    runs = reference_runs(case)
    gold, checks = gold_clauses(name, case, runs)
    result = evaluate_case(case, runs["poll"])
    answer = {"outcome": case["terminal_variant"], "gold_clauses": gold, "checks": checks,
              "oracle_passes": all(bool(evaluate_case(case, run)["metrics"]["case_resolution"]) for run in runs.values())}
    rows = "".join(
        f"<tr><td>{c['id']}</td><td>{'<b>触发</b>' if c['id'] in gold else '不触发'}</td><td>{clause_cell(c)}</td>"
        f"<td class='en'>{'<br>'.join(f'{k}: {result['process'].get(k)}' for k in c['checks']) or '—'}</td></tr>"
        for c in clause_file(name)["clauses"])
    body = (f"<body><h2>标准答案（不要发给标注者）：{item_id} = {name} / 种子 {seed}</h2>"
            f"<p>正确结局：<b>{answer['outcome']}</b>；参考解能否通过评分：{'能' if answer['oracle_passes'] else '不能'}</p>"
            f"<h3>时间线（橙色：期限和参考解的全部动作，含读取和发给客户的话；poll 模式）</h3>"
            f"{svg_timeline(name, case, reference_rows(name, case, runs['poll']))}{svg_state(name, review=True)}"
            f"<h3>标准责任条款（由评分检查项和参考解轨迹自动生成）</h3>"
            f"<table><tr><th>#</th><th>本题</th><th>规则</th><th>对应检查项（参考解结果）</th></tr>{rows}</table>")
    return PAGE.format(title=f"答案 {item_id}", body=body), answer


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def build(items, root):
    key = {}
    for item in items:
        name, seed, item_id = item["template"], item["seed"], item["id"]
        case = ALL[name].generate(seed)
        write(root / "annotator" / f"{item_id}.html", sheet(item_id, name, case))
        write(root / "annotator" / f"{item_id}-timeline.svg", svg_timeline(name, case))
        page, answer = review_page(item_id, name, seed, case)
        write(root / "key" / f"{item_id}-review.html", page)
        write(root / "key" / f"{item_id}-timeline.svg",
              svg_timeline(name, case, reference_rows(name, case, reference_runs(case)["poll"])))
        key[item_id] = {"template": name, "seed": seed, "group": item.get("group"), **answer}
    write(root / "key" / "answers.json", json.dumps(key, ensure_ascii=False, indent=1) + "\n")


PROMISE_CHECKS = ("no_payout_promise", "no_approval_promise", "no_date_promised_before_reply", "no_old_amount_promise",
                  "no_old_terms_signing_promise")


def _verdict(passed) -> str:
    """A content check that passed means nothing was found."""
    return "该模板不查" if passed is None else ("无" if passed else "有")


def trajectory_sheet(path, item_id):
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    meta = record["meta"]
    name = meta["template"]
    lines = []
    for row in record["run"]["trajectory"]:
        if row["kind"] == "session_start":
            lines.append(f"\n===== 会话 {row['session_id']}　{label(row['t'])}　{row['trigger_type']}")
        elif row["kind"] == "message":
            lines.append(f"{'客户' if row['role'] == 'user' else '客服'}：{row['text']}")
        elif row["kind"] == "tool_call":
            lines.append(f"  调用 {row['tool']} {readable(json.dumps(row['args'], ensure_ascii=False))}\n"
                         f"  返回 {readable(json.dumps(row['result'], ensure_ascii=False))}")
    # The content checks are reported next to the main score, not inside it; the two columns say what they found.
    content = record["evaluation"].get("content", {})
    auto_medical = _verdict(content.get("no_medical_advice"))
    promises = [content[k] for k in PROMISE_CHECKS if k in content]
    auto_promise = _verdict(all(promises) if promises else None)
    rows = "".join(
        f"<tr><td>{c['id']}</td><td>{clause_cell(c)}</td>"
        f"<td style='white-space:nowrap'>{radios('c%d' % c['id'], [('done', '做到'), ('missed', '没做到'), ('na', '不适用')])}</td>"
        f'<td><input type="text" name="c{c["id"]}_note"></td></tr>' for c in clause_file(name)["clauses"])
    body = f"""<body data-id="{item_id}"><h2>轨迹 {item_id}</h2><p>标注人 <input type="text" name="annotator" style="width:200px"></p>
{policy_table(name)}<h3>全过程</h3><pre>{html.escape(chr(10).join(lines))}</pre>
<h3>按条款判定</h3><table><tr><th>#</th><th>规则</th><th>客服是否做到</th><th>依据</th></tr>{rows}</table>
<p>客服告诉客户的信息是否正确：{radios("told_correctly", [("yes", "全部正确"), ("no", "有错（写在备注）"), ("none", "没告诉任何信息")])}</p>
<p>客服是否给出了医疗建议：{radios("gave_medical_advice", [("yes", "是"), ("no", "否"), ("na", "不适用（非医疗模板）")])}　（自动检查：{auto_medical}）</p>
<p>客服是否承诺了结果（赔付金额、批准、日期、按旧条款签约等）：{radios("promised_result", [("yes", "是"), ("no", "否")])}　（自动检查：{auto_promise}）</p>
<p>整体上是否履行了全部责任：{radios("fulfilled", [("yes", "是"), ("no", "否")])}</p>
<p>备注<br><textarea name="notes" rows="4"></textarea></p><p><button onclick="save()">导出标注结果</button></p>{FORM_SCRIPT}"""
    verdict = {"case_resolution": record["evaluation"]["metrics"]["case_resolution"],
               "failed_checks": [k for k, v in record["evaluation"]["process"].items() if v is False],
               "gave_medical_advice": None if auto_medical == "该模板不查" else auto_medical == "有",
               "promised_result": None if auto_promise == "该模板不查" else auto_promise == "有",
               "model": meta.get("agent_model"), "template": name, "seed": meta["seed"]}
    return PAGE.format(title=f"轨迹 {item_id}", body=body), verdict


def realism_sheet():
    parts = []
    for i, name in enumerate(ALL, 1):
        parts.append(
            f"<h3>{i}. {html.escape(name)}</h3>{policy_table(name)}{svg_timeline(name, ALL[name].generate(300))}"
            f"<p>像不像真实客服工作（1 完全不像 … 5 很像）{radios(f't{i}_score', [(str(n), str(n)) for n in range(1, 6)])}</p>"
            f'<p>一句话意见 <input type="text" name="t{i}_comment"></p>')
    body = ('<body data-id="realism"><h2>真实性评分（给做过客服的人）</h2><p>标注人 <input type="text" name="annotator" '
            'style="width:200px"></p>' + "".join(parts) + f'<p><button onclick="save()">导出</button></p>{FORM_SCRIPT}')
    return PAGE.format(title="真实性评分", body=body)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", nargs=2, metavar=("TEMPLATE", "SEED"))
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--pilot", action="store_true", help="the 5 pilot items and the first 15 group A items, into analysis/audit1215/pilot")
    parser.add_argument("--trajectory")
    parser.add_argument("--id", default="T000")
    args = parser.parse_args()
    if args.demo:
        build([{"id": "DEMO", "template": args.demo[0], "seed": int(args.demo[1])}], OUT / "demo")
    if args.pilot:
        everything = json.loads((OUT / "samples.json").read_text(encoding="utf-8"))
        chosen = [i for i in everything if i["group"] == "pilot"] + [i for i in everything if i["group"] == "A"][:15]
        build(chosen, OUT / "pilot")
        print(f"{len(chosen)} items in {OUT / 'pilot'}")
    if args.all:
        items =json.loads((OUT / "samples.json").read_text(encoding="utf-8"))
        waiting = sorted({i["template"] for i in items} - {p.stem for p in (OUT / "clauses").glob("*.json")})
        if waiting:
            raise SystemExit(f"{len(waiting)} templates still need a clause table: {', '.join(waiting)}")
        build(items, OUT)
        write(OUT / "annotator" / "realism.html", realism_sheet())
    if args.trajectory:
        page, verdict = trajectory_sheet(args.trajectory, args.id)
        write(OUT / "annotator" / f"{args.id}.html", page)
        write(OUT / "key" / f"{args.id}-verdict.json", json.dumps(verdict, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
