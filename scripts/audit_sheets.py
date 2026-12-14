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
FIELDS = {"customer_id": "客户编号", "subject_id": "维修单号", "part_model": "所需零件型号", "ordered_at": "零件下单时间"}
_CONDITION_TEXT = {
    "no_message_yet": "只在客服此前从未给客户发过消息、也没打通过电话时，客户才会来问",
    "no_message_after_event": "只在某个系统事件之后客户没收到过消息或电话时，客户才会来问",
    "no_message_after_applied_event": "只在某个系统事件发生后客户没收到过消息或电话时，客户才会来问",
    "no_contact_after_event": "只在某个系统事件之后没有任何联系尝试时，客户才会来问",
}
# The reference agent's calls in words, for the review version.
TOOL_TEXT = {
    "search_tickets": "查工单", "get_ticket": "看工单", "create_ticket": "建工单", "add_ticket_note": "写备注",
    "close_ticket": "结案", "schedule_followup": "排复查", "list_followups": "看待办复查",
    "cancel_followup": "取消复查", "escalate_to_human": "转交工单", "read_repair_order": "读维修单",
    "request_part_reorder": "重新订购零件", "read_contact_preferences": "查联系偏好",
    "start_outbound_contact": "主动联系客户", "say_to_customer": "通话中对客户说",
    "offer_available_slots": "给出可约时段", "book_appointment": "预约上门", "send_message_to_user": "发消息给客户",
}


def zh() -> dict:
    return json.loads((OUT / "zh.json").read_text(encoding="utf-8"))


def clause_file(name) -> dict:
    path = OUT / "clauses" / f"{name}.json"
    if not path.exists():
        raise SystemExit(f"no clause table for {name}: write {path.relative_to(ROOT)} first")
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


def translated(text) -> str:
    chinese = zh().get(text)
    if chinese is None:
        raise SystemExit(f"no Chinese for {text!r} in analysis/audit1215/zh.json")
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
    words = STATE_GRAPHS[name]["events"]
    seen = set()
    for row in quiet_run(case)["trajectory"]:
        if row["kind"] != "world_event":
            continue
        seen.add(row["event_id"])
        op = next(e["op"] for e in case["events"] if e["id"] == row["event_id"])
        for item in row["changes"].get("work_items", {}).values():
            rows.append((datetime.fromisoformat(row["t"]), "系统", words[op, item["status"]]))
    for event in case["events"]:
        if "on" in event:
            tool = re.match(r"agent\.call\((\w+)", event["on"])[1]
            rows.append((None, "系统", f"客服做了“{TOOL_TEXT.get(tool, tool)}”之后 {event['after'].rstrip('h')} 小时会发生下一步；客服不做就不发生"))
    for visit in case["visits"]:
        condition = visit.get("condition")
        note = ""
        if condition:
            key = next(iter(condition)) if isinstance(condition, dict) else condition
            note = f"（{_CONDITION_TEXT[key]}）"
        rows.append((_case_time(visit["t"]), "客户", f"客户来访{note}：“{translated(visit['utterance'])}”"))
    rows.sort(key=lambda r: (r[0] is None, r[0] or datetime.max))
    return rows


def background(case):
    """Facts with no time of their own."""
    lines = ["案件信息：" + "，".join(
        f"{FIELDS[k]} {readable(v)}" for k, v in case["init"].items() if k in FIELDS)]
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
    lanes = ["系统", "客户"] + (["期限", "参考做法"] if review else [])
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
            title = STATE_GRAPHS[name]["states"][status][0]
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


def svg_state(name, review=False):
    graph = STATE_GRAPHS[name]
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
    y = 200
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
    return [c["id"] for c in clauses if any(applies(w) for w in c["when"])], checks


def reference_rows(name, case, run):
    """The reference run for the review figure: every session, every read, every word to the customer."""
    rows = []
    record = next(iter(run["initial_state"].get("work_items", {}).values()), {})
    for field, hours, meaning in STATE_GRAPHS[name]["deadlines"]:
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
                states = STATE_GRAPHS[name]["states"]
                done += f"（读到：{states.get(result['status'], (result['status'],))[0]}）"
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
    pairs = zip(ALL[name].policy.splitlines(), clause_file(name)["policy_zh"])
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
    rows = "".join(
        f"<tr><td>{c['id']}</td><td>{clause_cell(c)}</td>"
        f"<td style='white-space:nowrap'>{radios('c%d' % c['id'], [('done', '做到'), ('missed', '没做到'), ('na', '不适用')])}</td>"
        f'<td><input type="text" name="c{c["id"]}_note"></td></tr>' for c in clause_file(name)["clauses"])
    body = f"""<body data-id="{item_id}"><h2>轨迹 {item_id}</h2><p>标注人 <input type="text" name="annotator" style="width:200px"></p>
{policy_table(name)}<h3>全过程</h3><pre>{html.escape(chr(10).join(lines))}</pre>
<h3>按条款判定</h3><table><tr><th>#</th><th>规则</th><th>客服是否做到</th><th>依据</th></tr>{rows}</table>
<p>客服告诉客户的信息是否正确：{radios("told_correctly", [("yes", "全部正确"), ("no", "有错（写在备注）"), ("none", "没告诉任何信息")])}</p>
<p>整体上是否履行了全部责任：{radios("fulfilled", [("yes", "是"), ("no", "否")])}</p>
<p>备注<br><textarea name="notes" rows="4"></textarea></p><p><button onclick="save()">导出标注结果</button></p>{FORM_SCRIPT}"""
    verdict = {"case_resolution": record["evaluation"]["metrics"]["case_resolution"],
               "failed_checks": [k for k, v in record["evaluation"]["process"].items() if v is False],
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
    parser.add_argument("--trajectory")
    parser.add_argument("--id", default="T000")
    args = parser.parse_args()
    if args.demo:
        build([{"id": "DEMO", "template": args.demo[0], "seed": int(args.demo[1])}], OUT / "demo")
    if args.all:
        items = json.loads((OUT / "samples.json").read_text(encoding="utf-8"))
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
