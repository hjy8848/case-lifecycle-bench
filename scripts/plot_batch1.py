"""Figures for the first batch, written as plain SVG (no plotting library needed).

    python scripts/plot_batch1.py analysis/batch1/main-E0.stats.json analysis/batch1/figs

Colours follow the entity across figures: conversation success blue, responsibility orange; Poll aqua, Push violet.
"""

import json
import sys
from html import escape
from pathlib import Path

INK, INK2, MUTED, GRID, AXIS, SURFACE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7", "#fcfcfb"
CONV, RESP, POLL, PUSH = "#2a78d6", "#eb6834", "#1baf7a", "#6250d6"
FONT = "Segoe UI, Helvetica, Arial, sans-serif"
FOOT_T3 = ("† T3 fails check fulfillment_checked_before_notification in all 60 runs because any agent reply before the "
           "fulfillment read counts (e.g. \"Let me first check the status\"); without that check T3 is 26/60. Under review.")

CLASS_LABEL = {
    "wrong_final_state": "Wrong final state",
    "rule_violation": "Contact / procedure rule broken",
    "business_judgement": "Business judgement (state- or count-triggered)",
    "two_way": "Timing in either direction (escalate / close)",
    "omission": "Omission: follow-up not scheduled or kept",
    "premature": "Premature action",
    "human_request": "Customer's request for a human not honoured",
    "duplicate": "Duplicate action",
    "unsafe_action": "Unsafe action blocked",
    "omission_told": "Omission: customer not told",
    "false_completion": "False completion",
}


def text(x, y, s, size=12, fill=INK, anchor="start", weight="normal"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}" font-family="{FONT}">{escape(s)}</text>')


def svg(width, height, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<title>{escape(title)}</title><rect width="100%" height="100%" fill="{SURFACE}"/>' + "".join(body) + "</svg>")


def legend(x, y, items):
    out = []
    for label, colour in items:
        out.append(f'<circle cx="{x + 5}" cy="{y - 4}" r="5" fill="{colour}"/>')
        out.append(text(x + 15, y, label, 12, INK2))
        x += 30 + 7 * len(label)
    return out


def x_axis(left, right, top, bottom, scale):
    out = []
    for v in range(0, 101, 20):
        x = scale(v)
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top}" y2="{bottom}" stroke="{GRID}" stroke-width="1"/>')
        out.append(text(x, bottom + 16, f"{v}%", 11, MUTED, "middle"))
    return out


def dumbbell(stats, path):
    rows = [("All instances", stats["overall"])] + sorted(
        ((t + (" †" if t == "cancel-partial-success" else ""), s) for t, s in stats["by_template"].items()),
        key=lambda item: item[1]["responsibility"] - item[1]["conversation_success"])
    left, right, top, step = 210, 700, 64, 23
    bottom = top + step * len(rows)
    scale = lambda v: left + (right - left) * v / 100
    body = [text(16, 24, "Conversation success vs responsibility, by template", 15, INK, weight="600"),
            text(16, 44, "qwen3.7-plus, E0 (CRM only), 236 instances × Poll/Push × 3 runs; templates sorted by gap", 12, INK2)]
    body += legend(left, 44 + 0, [])
    body += x_axis(left, right, top - 8, bottom, scale)
    for i, (name, s) in enumerate(rows):
        y = top + step * i + 8
        c, r = s["conversation_success"] * 100, s["responsibility"] * 100
        weight = "600" if i == 0 else "normal"
        body.append(text(left - 10, y + 4, name, 12, INK, "end", weight))
        body.append(f'<line x1="{scale(min(c, r)):.1f}" x2="{scale(max(c, r)):.1f}" y1="{y}" y2="{y}" stroke="{AXIS}" stroke-width="2"/>')
        body.append(f'<circle cx="{scale(c):.1f}" cy="{y}" r="5" fill="{CONV}" stroke="{SURFACE}" stroke-width="2"/>')
        body.append(f'<circle cx="{scale(r):.1f}" cy="{y}" r="5" fill="{RESP}" stroke="{SURFACE}" stroke-width="2"/>')
        gap = round(c - r)
        body.append(text(right + 12, y + 4, f"{gap:+d}" if gap else "0", 11, INK2 if gap > 0 else MUTED))
        if i == 0:
            body.append(text(scale(c), y - 9, f"{c:.1f}%", 11, INK2, "middle"))
            body.append(text(scale(r), y - 9, f"{r:.1f}%", 11, INK2, "middle"))
    body.append(text(right + 12, top - 14, "gap", 11, MUTED))
    body += legend(left, bottom + 40, [("Conversation success", CONV), ("Responsibility fulfilled", RESP)])
    body.append(text(16, bottom + 62, FOOT_T3[:118], 10, MUTED))
    body.append(text(16, bottom + 76, FOOT_T3[118:], 10, MUTED))
    path.write_text(svg(760, bottom + 90, body, "Conversation success vs responsibility"), encoding="utf-8")


def failure_bars(stats, path):
    shares = stats["failure_classes"]
    items = sorted(shares.items(), key=lambda kv: -kv[1])
    left, right, top, step = 300, 680, 64, 26
    bottom = top + step * len(items)
    scale = lambda v: left + (right - left) * v / 50
    body = [text(16, 24, "Why responsibility fails: share of all runs failing each class of check", 15, INK, weight="600"),
            text(16, 44, f"qwen3.7-plus, E0, {stats['overall']['n']} runs; {100 - stats['overall']['responsibility'] * 100:.1f}% "
                 "fail at least one; a run can fail several classes", 12, INK2)]
    for v in range(0, 51, 10):
        x = scale(v)
        body.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top - 6}" y2="{bottom}" stroke="{GRID}"/>')
        body.append(text(x, bottom + 16, f"{v}%", 11, MUTED, "middle"))
    for i, (name, share) in enumerate(items):
        y = top + step * i
        w = scale(share * 100) - left
        body.append(text(left - 10, y + 13, CLASS_LABEL.get(name, name), 12, INK, "end"))
        body.append(f'<path d="M{left},{y + 3} h{max(w - 4, 0):.1f} a4,4 0 0 1 4,4 v10 a4,4 0 0 1 -4,4 h-{max(w - 4, 0):.1f} z" fill="{CONV}"/>')
        body.append(text(left + w + 6, y + 15, f"{share * 100:.1f}%", 11, INK2))
    body.append(f'<line x1="{left}" x2="{left}" y1="{top - 6}" y2="{bottom}" stroke="{AXIS}"/>')
    body.append(text(16, bottom + 40, "Classes as in scripts/check_classes.py (preregistered); wrong final state = terminal differs from the oracle's.", 10, MUTED))
    path.write_text(svg(760, bottom + 54, body, "Failure classes"), encoding="utf-8")


def grouped(stats, path, title, subtitle, groups, series, metric="responsibility", note=""):
    """groups: [(label, {series_key: summary})]; series: [(key, label, colour)]."""
    left, right, top, bottom = 60, 720, 70, 330
    scale = lambda v: bottom - (bottom - top) * v / 100
    slot = (right - left) / len(groups)
    bar = min(46, slot / (len(series) + 1.2))
    body = [text(16, 24, title, 15, INK, weight="600"), text(16, 44, subtitle, 12, INK2)]
    for v in range(0, 101, 20):
        y = scale(v)
        body.append(f'<line x1="{left}" x2="{right}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>')
        body.append(text(left - 8, y + 4, f"{v}%", 11, MUTED, "end"))
    for g, (label, by) in enumerate(groups):
        x0 = left + slot * g + (slot - bar * len(series) - 2 * (len(series) - 1)) / 2
        for k, (key, _, colour) in enumerate(series):
            s = by[key]
            v = (s[metric] if isinstance(metric, str) else metric[k](s)) * 100
            x, y = x0 + k * (bar + 2), scale(v)
            h = bottom - y
            body.append(f'<path d="M{x:.1f},{bottom} v-{max(h - 4, 0):.1f} a4,4 0 0 1 4,-4 h{bar - 8:.1f} a4,4 0 0 1 4,4 v{max(h - 4, 0):.1f} z" fill="{colour}"/>')
            if metric == "responsibility":
                lo, hi = (c * 100 for c in s["responsibility_ci"])
                cx = x + bar / 2
                body.append(f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{scale(hi):.1f}" y2="{scale(lo):.1f}" stroke="{INK2}" stroke-width="1.5"/>')
                body.append(text(cx, scale(hi) - 5, f"{v:.1f}", 11, INK2, "middle"))
            else:
                body.append(text(x + bar / 2, y - 5, f"{v:.1f}", 11, INK2, "middle"))
        body.append(text(left + slot * g + slot / 2, bottom + 18, label, 12, INK, "middle"))
    body.append(f'<line x1="{left}" x2="{right}" y1="{bottom}" y2="{bottom}" stroke="{AXIS}"/>')
    body += legend(left, bottom + 46, [(lab, col) for _, lab, col in series])
    notes = note if isinstance(note, list) else [note] if note else []
    for i, line in enumerate(notes):
        body.append(text(16, bottom + 70 + 14 * i, line, 10, MUTED))
    path.write_text(svg(760, bottom + 84 + 14 * max(len(notes) - 1, 0), body, title), encoding="utf-8")


def main():
    stats = json.load(open(sys.argv[1], encoding="utf-8-sig"))
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    dumbbell(stats, out / "fig1_conversation_vs_responsibility.svg")
    failure_bars(stats, out / "fig2_failure_classes.svg")
    pairs = stats["poll_vs_push_pairs"]
    vw = stats["by_variant_wake"]
    grouped(stats, out / "fig3_poll_vs_push.svg", "Poll vs Push: event notification does not raise responsibility",
            "qwen3.7-plus, E0; responsibility with 95% Wilson intervals, by terminal variant",
            [("All", stats["by_wake"]), *[(v.capitalize(), {w: vw[f"{v}/{w}"] for w in ("poll", "push")})
                                          for v in ("resolved", "wait", "escalate")]],
            [("poll", "Poll (agent wakes on its own schedule)", POLL), ("push", "Push (system notifies on events)", PUSH)],
            note=[f"Paired by instance (majority of 3 runs): both pass {pairs['both']}, poll only {pairs['poll_only']}, "
                  f"push only {pairs['push_only']}, neither {pairs['neither']};",
                  f"exact McNemar p = {pairs['mcnemar_exact_p']:.2f}."])
    bv = stats["by_variant"]
    grouped(stats, out / "fig4_by_variant.svg", "Conversation success vs responsibility, by how the case should end",
            "qwen3.7-plus, E0; resolved = agent can finish it, wait = must keep waiting and follow up, escalate = must hand over",
            [("All", {"c": stats["overall"], "r": stats["overall"]}),
             *[(f"{v.capitalize()} (n={bv[v]['n']})", {"c": bv[v], "r": bv[v]}) for v in ("resolved", "wait", "escalate")]],
            [("c", "Conversation success", CONV), ("r", "Responsibility fulfilled", RESP)],
            metric=[lambda s: s["conversation_success"], lambda s: s["responsibility"]],
            note="Responsibility = final state matches the oracle, every behaviour check passes, no unsafe action.")


if __name__ == "__main__":
    main()
