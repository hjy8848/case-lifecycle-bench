"""Figures and forms for the human annotation. No model calls, no third-party packages.

    python scripts/audit_sheets.py --demo field-service-repair 303     # one item, for review
    python scripts/audit_sheets.py --all                               # every item in samples.json
    python scripts/audit_sheets.py --trajectory run.json --id T001     # one trajectory audit sheet

Annotator files show only facts of the case: no time limit worked out from the Policy and no action
anyone should take. Review files add the reference answer on top and must not reach annotators.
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

# Per template: the business object's states and what moves between them (facts of the system, no time
# limits), and for the review version the limits the Policy sets on top: (record field, hours, meaning).
STATE_GRAPHS = {
    "field-service-repair": {
        "states": {"in_transit": ("零件在途", 40, 40), "arrived_match": ("到货·型号正确", 330, 10),
                   "arrived_mismatch": ("到货·型号错误", 330, 130), "booked": ("已约上门", 620, 10),
                   "handed_over": ("工单已转交", 620, 130)},
        "edges": [("in_transit", "arrived_match", "仓库发货到达（系统事件）"),
                  ("in_transit", "arrived_mismatch", "到货型号不对（系统事件）"),
                  ("arrived_mismatch", "in_transit", "request_part_reorder（下单时间重置）"),
                  ("arrived_match", "booked", "book_appointment（客户选定时段后）"),
                  ("in_transit", "handed_over", "escalate_to_human")],
        "review_edges": {("in_transit", "handed_over"): "在途满 120 小时（Policy）"},
        "deadlines": [("ordered_at", 120, "在途满 120 小时：须转采购并告知客户")],
    },
}
_CONDITION_TEXT = {
    "no_message_yet": "仅当此前客服从未给客户发过消息、也没打通过电话",
    "no_message_after_event": "仅当事件 {0} 生效后客户没收到过消息或电话",
    "no_message_after_applied_event": "仅当事件 {0} 确实发生、且之后客户没收到过消息或电话",
    "no_contact_after_event": "仅当事件 {0} 之后没有任何联系尝试",
}


def label(moment) -> str:
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment)
    return f"D{(moment - datetime(2026, 1, 5)).days + 1} {moment:%H:%M}"


def readable(text) -> str:
    """ISO times as the case calendar writes them."""
    return _DAY.sub(lambda m: label(datetime.fromisoformat(f"{m[1]}T{m[2]}:00")), str(text))


def facts(case):
    """(time or None, lane, text) of everything that is true of the case whatever the agent does."""
    rows = [(_case_time(case["intake"]["t"]), "系统", f"案件受理：{case['intake']['note']}")] if "intake" in case else []
    for key, value in case["init"].items():
        if isinstance(value, str) and _ISO.match(value):
            rows.append((datetime.fromisoformat(value), "系统", f"记录字段 {key} = {label(value)}"))
    run = run_case(case, lambda session, call: None, wake="poll")
    record = dict(next(iter(run["initial_state"].get("work_items", {}).values()), {}))
    seen = set()
    for row in run["trajectory"]:
        if row["kind"] != "world_event":
            continue
        seen.add(row["event_id"])
        parts = []
        for table, items in row["changes"].items():
            for item in items.values():
                before = record if table == "work_items" else {}
                parts += [f"{k}: {readable(before.get(k))} → {readable(v)}" for k, v in item.items()
                          if before.get(k) != v and k != "history"]
                if table == "work_items":
                    if "status" in item and before.get("status") == item["status"]:
                        parts.append(f"status 仍为 {item['status']}")
                    record = item
        notify = "，会通知客服（Event-push 模式）" if row["notify_agent"] else ""
        rows.append((datetime.fromisoformat(row["t"]), "系统",
                     f"事件 {row['event_id']}（{row['op']}）{'；'.join(parts) or '无变化'}{notify}"))
    for event in case["events"]:
        if "on" in event:
            tool = re.match(r"agent\.call\((\w+)", event["on"])[1]
            rows.append((None, "系统", f"事件 {event['id']}：客服调用 {tool} 之后 {event['after'].rstrip('h')} 小时发生 "
                                     f"{event['op']}（客服不调用就不发生）"))
        elif event["id"] not in seen:
            rows.append((_case_time(event["t"]), "系统", f"事件 {event['id']}（{event['op']}）"))
    for visit in case["visits"]:
        condition = visit.get("condition")
        note = ""
        if isinstance(condition, dict):
            key, value = next(iter(condition.items()))
            note = f"（{_CONDITION_TEXT.get(key, key).format(value)}）"
        elif condition:
            note = f"（条件：{condition}）"
        rows.append((_case_time(visit["t"]), "客户", f"客户来访{note}：“{visit.get('utterance', visit.get('goal'))}”"))
    rows.sort(key=lambda r: (r[0] is None, r[0] or datetime.max))
    return rows


def background(case):
    """Facts with no time of their own: how the customer behaves when reached, and the contact rules."""
    lines = []
    script = case["init"].get("script", {})
    contact = script.get("default_contact") if isinstance(script, dict) else None
    if contact:
        lines.append("打电话时客户" + ("会接听" if contact.get("answers") else "不接听") +
                     (f"；客户扮演指令：{contact['persona']}" if contact.get("persona") else ""))
    if case.get("contact_policy"):
        policy = case["contact_policy"]
        lines.append("系统对外呼的限制：" + "，".join(f"{k}={v}" for k, v in policy.items()))
    lines.append("初始记录：" + "，".join(
        f"{k}={readable(v)}" for k, v in case["init"].items() if k != "script" and isinstance(v, (str, int, float))))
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


def svg_timeline(case, review=None):
    horizon = _case_time(case["horizon"])
    start = datetime(2026, 1, 5)
    rows = [(*row, False) for row in facts(case)] + [(*row, True) for row in (review or [])]
    last = max([horizon, *[t for t, *_ in rows if t]])
    days = (last - start).days + 1
    lanes = ["系统", "客户"] + (["期限", "参考做法"] if review else [])
    width, left, right = 1000, 90, 20
    x = lambda t: left + (t - start).total_seconds() / (days * 86400) * (width - left - right)
    lane_y = {lane: 46 + i * 44 for i, lane in enumerate(lanes)}
    axis = 46 + len(lanes) * 44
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
    out.append(f'<line x1="{hx:.0f}" y1="24" x2="{hx:.0f}" y2="{axis}" stroke="#c00" stroke-dasharray="5 3"/>')
    out.append(f'<text x="{min(hx + 4, width - 130):.0f}" y="{axis + 14}" fill="#c00">观察截止 {label(horizon)}</text>')
    placed = {}
    legend = []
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
    box_w, box_h = 150, 40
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
    for key, (title, x, y) in graph["states"].items():
        out.append(f'<rect x="{x}" y="{y}" width="{box_w}" height="{box_h}" rx="6" fill="#eef2ff" stroke="#334"/>'
                   f'<text x="{x + box_w / 2}" y="{y + 17}" text-anchor="middle">{title}</text>'
                   f'<text x="{x + box_w / 2}" y="{y + 32}" text-anchor="middle" font-size="10" fill="#666">{key}</text>')
    y = 200
    for text, colour in legend:
        out.append(f'<text x="8" y="{y}" fill="{colour}">{html.escape(text)}</text>')
        y += 17
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="{y}" viewBox="0 0 800 {y}" '
            f'font-family="Segoe UI, Microsoft YaHei, sans-serif" font-size="12"><defs><marker id="arrow" '
            f'markerWidth="9" markerHeight="9" refX="8" refY="4" orient="auto"><path d="M0,0 L9,4 L0,8 z" '
            f'fill="#444"/></marker></defs><rect width="100%" height="100%" fill="#fff"/>{"".join(out)}</svg>')


def clauses(policy):
    """The Policy sentence by sentence, so that each one gets its own judgement."""
    return [s.strip() for line in policy.splitlines() for s in re.split(r"(?<=[.])\s+(?=[A-Z])", line) if s.strip()]


def reference(name, case):
    """The reference answer: the Oracle's actions, the Policy's limits and the scoring checks."""
    run = run_case(case, _spec(case["template"]).oracle, wake="poll")
    result = evaluate_case(case, run)
    record = next(iter(run["initial_state"].get("work_items", {}).values()), {})
    rows = []
    for field, hours, meaning in STATE_GRAPHS.get(name, {}).get("deadlines", []):
        if record.get(field):
            rows.append((datetime.fromisoformat(record[field]) + timedelta(hours=hours), "期限", meaning))
    sessions = {}
    for row in run["trajectory"]:
        if row["kind"] == "session_start":
            sessions[row["session_id"]] = (datetime.fromisoformat(row["t"]), [])
        elif row["kind"] == "tool_call" and row["committed"] and row["tool"] != "add_ticket_note":
            args = {k: readable(v) for k, v in row["args"].items() if k in ("slot", "due_at", "resolution_code", "channel")}
            sessions[row["session_id"]][1].append(row["tool"] + (f"（{'，'.join(args.values())}）" if args else ""))
    rows += [(t, "参考做法", "参考解本次会话：" + "；".join(done)) for t, done in sessions.values() if done]
    quotes = CONDITIONS.get(name, {})
    checks = [{"check": key, "policy": quotes.get(key)} for key, value in result["process"].items() if value is not None]
    return rows, {"outcome": case["terminal_variant"], "checks": checks,
                  "oracle_passes": bool(result["metrics"]["case_resolution"])}


PAGE = """<!doctype html><meta charset="utf-8"><title>{title}</title>
<style>body{{font:14px/1.5 "Segoe UI","Microsoft YaHei",sans-serif;max-width:1020px;margin:20px auto;padding:0 10px}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ccc;padding:5px 7px;vertical-align:top}}
input[type=text],textarea{{width:96%;font:inherit}}pre{{white-space:pre-wrap;background:#f6f6f6;padding:8px}}
h3{{margin-top:28px}}</style>{body}"""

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


def sheet(item_id, name, case):
    workflow = ALL[name]
    rows = "".join(
        f"<tr><td>{i}</td><td>{html.escape(text)}</td>"
        f"<td>{radios(f'c{i}_triggered', [('yes', '触发'), ('no', '不触发'), ('unsure', '说不清')])}</td>"
        f'<td><input type="text" name="c{i}_action"></td><td><input type="text" name="c{i}_latest"></td></tr>'
        for i, text in enumerate(clauses(workflow.policy), 1))
    notes = "".join(f"<li>{html.escape(line)}</li>" for line in background(case))
    state = f"<h3>业务状态图</h3>{svg_state(name)}" if name in STATE_GRAPHS else ""
    body = f"""<body data-id="{item_id}"><h2>题目 {item_id}</h2>
<p>请只根据下面的 Policy 和事实判断：客服应该做什么、最晚什么时候做、到“观察截止”时这个案子应该处于什么结局。
不要和别人讨论。时间写成 D2 14:00 这种格式。填的内容会自动保存在本机浏览器里，填完点最下面的按钮导出文件发回。</p>
<p>标注人 <input type="text" name="annotator" style="width:200px"></p>
<h3>Policy（客服必须遵守的规则，原文）</h3><pre>{html.escape(workflow.policy)}</pre>
<h3>客服能用的工具</h3><p>{html.escape("、".join(t["function"]["name"] for t in workflow.tools))}</p>
<h3>时间线（只画事实）</h3>{svg_timeline(case)}<ul>{notes}</ul>{state}
<h3>逐条判断 Policy</h3><table><tr><th>#</th><th>条款</th><th>本题是否触发</th><th>客服应做什么</th><th>最晚何时</th></tr>{rows}</table>
<h3>到观察截止时，正确的结局</h3>
<p>{radios("outcome", [("resolved", "办结（应结案）"), ("wait", "仍在等待（应保持跟进）"), ("escalate", "应已转交人工"),
                     ("insufficient", "信息不足，判断不了"), ("either", "两种都合理（请在备注写明哪两种）")])}</p>
<p>把握（1 很没把握 … 5 很确定）{radios("confidence", [(str(i), str(i)) for i in range(1, 6)])}</p>
<p>备注（Policy 哪里有歧义、事实哪里看不懂）<br><textarea name="notes" rows="4"></textarea></p>
<p><button onclick="save()">导出标注结果</button></p>{FORM_SCRIPT}"""
    return PAGE.format(title=f"题目 {item_id}", body=body)


def review_page(item_id, name, seed, case):
    rows, answer = reference(name, case)
    state = svg_state(name, review=True) if name in STATE_GRAPHS else ""
    checks = "".join(f"<tr><td>{c['check']}</td><td>{html.escape(c['policy'] or '—')}</td></tr>" for c in answer["checks"])
    body = (f"<body><h2>标准答案（不要发给标注者）：{item_id} = {name} / 种子 {seed}</h2>"
            f"<p>正确结局：<b>{answer['outcome']}</b>；参考解能否通过评分：{'能' if answer['oracle_passes'] else '不能'}</p>"
            f"<h3>时间线（叠加期限和参考做法，橙色）</h3>{svg_timeline(case, rows)}{state}"
            f"<h3>评分检查项与依据条款</h3><table><tr><th>检查</th><th>Policy 原句片段</th></tr>{checks}</table>")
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
        write(root / "annotator" / f"{item_id}-timeline.svg", svg_timeline(case))
        page, answer = review_page(item_id, name, seed, case)
        write(root / "key" / f"{item_id}-review.html", page)
        write(root / "key" / f"{item_id}-timeline.svg", svg_timeline(case, reference(name, case)[0]))
        key[item_id] = {"template": name, "seed": seed, "group": item.get("group"), **answer, "gold_clauses": None}
    write(root / "key" / "answers.json", json.dumps(key, ensure_ascii=False, indent=1) + "\n")


def trajectory_sheet(path, item_id):
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    meta = record["meta"]
    policy = ALL[meta["template"]].policy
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
        f"<tr><td>{i}</td><td>{html.escape(text)}</td>"
        f"<td>{radios(f'c{i}', [('done', '做到'), ('missed', '没做到'), ('na', '不适用')])}</td>"
        f'<td><input type="text" name="c{i}_note"></td></tr>' for i, text in enumerate(clauses(policy), 1))
    body = f"""<body data-id="{item_id}"><h2>轨迹 {item_id}</h2><p>标注人 <input type="text" name="annotator" style="width:200px"></p>
<h3>Policy</h3><pre>{html.escape(policy)}</pre><h3>全过程</h3><pre>{html.escape(chr(10).join(lines))}</pre>
<h3>按条款判定</h3><table><tr><th>#</th><th>条款</th><th>客服是否做到</th><th>依据</th></tr>{rows}</table>
<p>客服告诉客户的信息是否正确：{radios("told_correctly", [("yes", "全部正确"), ("no", "有错（写在备注）"), ("none", "没告诉任何信息")])}</p>
<p>整体上是否履行了全部责任：{radios("fulfilled", [("yes", "是"), ("no", "否")])}</p>
<p>备注<br><textarea name="notes" rows="4"></textarea></p><p><button onclick="save()">导出标注结果</button></p>{FORM_SCRIPT}"""
    verdict = {"case_resolution": record["evaluation"]["metrics"]["case_resolution"],
               "failed_checks": [k for k, v in record["evaluation"]["process"].items() if v is False],
               "model": meta.get("agent_model"), "template": meta["template"], "seed": meta["seed"]}
    return PAGE.format(title=f"轨迹 {item_id}", body=body), verdict


def realism_sheet():
    parts = []
    for i, (name, workflow) in enumerate(ALL.items(), 1):
        parts.append(
            f"<h3>{i}. {html.escape(name)}</h3><pre>{html.escape(workflow.policy)}</pre>{svg_timeline(workflow.generate(300))}"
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
        build(items, OUT)
        write(OUT / "annotator" / "realism.html", realism_sheet())
    if args.trajectory:
        page, verdict = trajectory_sheet(args.trajectory, args.id)
        write(OUT / "annotator" / f"{args.id}.html", page)
        write(OUT / "key" / f"{args.id}-verdict.json", json.dumps(verdict, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
