"""Paper figures for the first batch, written as plain SVG (no plotting library needed).

    python scripts/plot_batch1.py analysis/batch1/main-E0.stats.json analysis/batch1/figs [label]

Fig. 5: conversation success vs responsibility by domain. Fig. 6: (a) by how the case should end,
(b) where responsibility fails, cross-session classes vs errors a single conversation can make.
Appendix: by template; Poll vs Push. Colours follow the entity: conversation success blue, responsibility
orange, Poll aqua, Push violet; failure bars in one hue per group.
"""

import json
import sys
from html import escape
from pathlib import Path

INK, INK2, MUTED, GRID, AXIS, SURFACE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7", "#fcfcfb"
CONV, RESP, POLL, PUSH = "#2a78d6", "#eb6834", "#1baf7a", "#6250d6"
FONT = "Segoe UI, Helvetica, Arial, sans-serif"
W = 760
SCORING = "Scoring after the post-freeze bug fixes (rescored from saved trajectories; frozen numbers in the appendix)."

LABEL = {
    "omission": "Omission (follow-up or telling the customer)",
    "premature": "Premature action",
    "duplicate": "Duplicate action",
    "false_completion": "False completion (wrongful-closure rate)",
    "wrong_final_state": "Wrong final state",
    "rule_violation": "Contact or procedure rule broken",
    "business_judgement": "Business judgement",
    "two_way": "Timing in either direction (escalate, close)",
}


def text(x, y, s, size=12, fill=INK, anchor="start", weight="normal"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}" font-family="{FONT}">{escape(s)}</text>')


def legend(x, y, items):
    out = []
    for label, colour in items:
        out.append(f'<circle cx="{x + 5}" cy="{y - 4}" r="5" fill="{colour}"/>')
        out.append(text(x + 15, y, label, 12, INK2))
        x += 30 + 7 * len(label)
    return out


def save(path, panels, title):
    """panels: [(body, height)] stacked vertically."""
    body, y = [], 0
    for part, height in panels:
        body.append(f'<g transform="translate(0,{y})">' + "".join(part) + "</g>")
        y += height
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{y}" viewBox="0 0 {W} {y}">'
                    f'<title>{escape(title)}</title><rect width="100%" height="100%" fill="{SURFACE}"/>'
                    + "".join(body) + "</svg>", encoding="utf-8")


def dumbbell(rows, title, subtitle, notes=(), label_width=210):
    """rows: [(name, summary, bold)]."""
    left, right, top, step = label_width, 690, 70, 26
    bottom = top + step * len(rows)
    scale = lambda v: left + (right - left) * v / 100  # noqa: E731
    body = [text(16, 24, title, 15, INK, weight="600"), text(16, 44, subtitle, 12, INK2)]
    for v in range(0, 101, 20):
        x = scale(v)
        body.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top - 10}" y2="{bottom}" stroke="{GRID}"/>')
        body.append(text(x, bottom + 16, f"{v}%", 11, MUTED, "middle"))
    body.append(text(right + 14, top - 16, "gap", 11, MUTED))
    for i, (name, s, bold) in enumerate(rows):
        y = top + step * i + 6
        c, r = s["conversation_success"] * 100, s["responsibility"] * 100
        body.append(text(left - 10, y + 4, name, 12, INK, "end", "600" if bold else "normal"))
        body.append(f'<line x1="{scale(min(c, r)):.1f}" x2="{scale(max(c, r)):.1f}" y1="{y}" y2="{y}" stroke="{AXIS}" stroke-width="2"/>')
        for v, colour in ((c, CONV), (r, RESP)):
            body.append(f'<circle cx="{scale(v):.1f}" cy="{y}" r="5.5" fill="{colour}" stroke="{SURFACE}" stroke-width="2"/>')
        if bold or len(rows) <= 8:
            far, near = (c, r) if c >= r else (r, c)
            body.append(text(scale(far) + 9, y + 4, f"{far:.1f}", 10, INK2))
            body.append(text(scale(near) - 9, y + 4, f"{near:.1f}", 10, INK2, "end"))
        gap = round(c - r)
        body.append(text(right + 14, y + 4, f"{gap:+d}" if gap else "0", 11, INK2 if gap > 0 else MUTED))
    body += legend(left, bottom + 42, [("Conversation success", CONV), ("Responsibility fulfilled", RESP)])
    for k, line in enumerate(notes):
        body.append(text(16, bottom + 66 + 14 * k, line, 10, MUTED))
    return body, bottom + 76 + 14 * len(notes)


def grouped(groups, series, title, subtitle, metric_of, ci=False, notes=()):
    left, right, top, bottom = 60, 720, 70, 300
    scale = lambda v: bottom - (bottom - top) * v / 100  # noqa: E731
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
            v = metric_of(k, s) * 100
            x, y = x0 + k * (bar + 2), scale(v)
            h = bottom - y
            body.append(f'<path d="M{x:.1f},{bottom} v-{max(h - 4, 0):.1f} a4,4 0 0 1 4,-4 h{bar - 8:.1f} a4,4 0 0 1 4,4 v{max(h - 4, 0):.1f} z" fill="{colour}"/>')
            top_y = y
            if ci:
                lo, hi = (c * 100 for c in s["responsibility_ci"])
                cx = x + bar / 2
                body.append(f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{scale(hi):.1f}" y2="{scale(lo):.1f}" stroke="{INK2}" stroke-width="1.5"/>')
                top_y = scale(hi)
            body.append(text(x + bar / 2, top_y - 5, f"{v:.1f}", 11, INK2, "middle"))
        body.append(text(left + slot * g + slot / 2, bottom + 18, label, 12, INK, "middle"))
    body.append(f'<line x1="{left}" x2="{right}" y1="{bottom}" y2="{bottom}" stroke="{AXIS}"/>')
    body += legend(left, bottom + 46, [(lab, col) for _, lab, col in series])
    for k, line in enumerate(notes):
        body.append(text(16, bottom + 70 + 14 * k, line, 10, MUTED))
    return body, bottom + 80 + 14 * len(notes)


def failure_groups(groups, n, title, subtitle, notes=()):
    # One hue for both groups: blue and orange already mean success and responsibility in panel (a).
    blocks = (("Cross-session failures (the 2×2 classes)", "cross_session", ("omission", "premature", "duplicate", "false_completion"), PUSH),
              ("Errors a single conversation can make", "single_conversation", ("wrong_final_state", "rule_violation", "business_judgement", "two_way"), PUSH))
    left, right, step = 300, 650, 26
    scale = lambda v: left + (right - left) * v / 30  # noqa: E731
    body = [text(16, 24, title, 15, INK, weight="600"), text(16, 44, subtitle, 12, INK2)]
    y = 72
    for heading, key, names, colour in blocks:
        body.append(text(16, y + 4, heading, 12, INK, weight="600"))
        y += 14
        for name in names:
            share = groups[key][name] * 100
            w = scale(share) - left
            body.append(text(left - 10, y + 13, LABEL[name], 12, INK, "end"))
            body.append(f'<path d="M{left},{y + 3} h{max(w - 4, 0):.1f} a4,4 0 0 1 4,4 v10 a4,4 0 0 1 -4,4 h-{max(w - 4, 0):.1f} z" fill="{colour}"/>')
            body.append(text(left + w + 6, y + 15, f"{share:.1f}%", 11, INK2))
            y += step
        y += 12
    for v in range(0, 31, 10):
        x = scale(v)
        body.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="84" y2="{y - 10}" stroke="{GRID}" stroke-dasharray="2 3"/>')
        body.append(text(x, y + 4, f"{v}%", 11, MUTED, "middle"))
    body.append(f'<line x1="{left}" x2="{left}" y1="84" y2="{y - 10}" stroke="{AXIS}"/>')
    for k, line in enumerate(notes):
        body.append(text(16, y + 28 + 14 * k, line, 10, MUTED))
    return body, y + 38 + 14 * len(notes)


def main():
    stats = json.load(open(sys.argv[1], encoding="utf-8-sig"))
    out = Path(sys.argv[2])
    model = sys.argv[3] if len(sys.argv) > 3 else "qwen3.7-plus"
    out.mkdir(parents=True, exist_ok=True)
    n = stats["overall"]["n"]
    who = f"{model}, E0 (CRM only), {n} runs: 236 instances × Poll/Push × 3"
    order = ("Retail", "Insurance", "Credit", "Field service", "Medical")
    rows = [("All domains", stats["overall"], True)] + [
        (f"{d} (n={stats['by_industry'][d]['n']})", stats["by_industry"][d], False) for d in order]
    save(out / "fig5_success_vs_responsibility_by_domain.svg",
         [dumbbell(rows, "Conversation success vs responsibility, by domain", who,
                   [f"Of the {stats['overall']['happy']} runs whose customer ended every conversation satisfied, "
                    f"{stats['overall']['happy_but_failed']} ({stats['overall']['happy_but_failed'] / stats['overall']['happy'] * 100:.0f}%) "
                    "did not fulfil the case's responsibilities.", SCORING], label_width=170)],
         "Fig. 5 Conversation success vs responsibility by domain")

    bv = stats["by_variant"]
    panel_a = grouped([("All", {"c": stats["overall"], "r": stats["overall"]}),
                       *[(f"{v.capitalize()} (n={bv[v]['n']})", {"c": bv[v], "r": bv[v]}) for v in ("resolved", "wait", "escalate")]],
                      [("c", "Conversation success", CONV), ("r", "Responsibility fulfilled", RESP)],
                      "(a) By how the case should end",
                      "resolved: the agent can finish it; wait: keep waiting and follow up; escalate: hand it over",
                      lambda k, s: s["conversation_success"] if k == 0 else s["responsibility"])
    panel_b = failure_groups(stats["failure_groups"], n, "(b) Where responsibility fails",
                             f"Share of all {n} runs failing at least one check of each class; a run can fail several",
                             [f"Not in either group: unsafe action blocked {stats['failure_groups']['outside_both']['unsafe_action'] * 100:.1f}%, "
                              f"customer's request for a human not honoured {stats['failure_groups']['outside_both']['human_request'] * 100:.1f}%.",
                              "Classes as preregistered (scripts/check_classes.py); false completion = ticket closed while the business is unresolved.",
                              SCORING])
    save(out / "fig6_where_responsibility_fails.svg", [panel_a, panel_b], "Fig. 6 Where responsibility fails")

    rows = [("All instances", stats["overall"], True)] + sorted(
        ((t, s, False) for t, s in stats["by_template"].items()),
        key=lambda item: item[1]["responsibility"] - item[1]["conversation_success"])
    save(out / "appendix_by_template.svg",
         [dumbbell(rows, "Conversation success vs responsibility, by template", who + "; sorted by gap", [SCORING])],
         "Appendix: by template")
    pairs, vw = stats["poll_vs_push_pairs"], stats["by_variant_wake"]
    save(out / "appendix_poll_vs_push.svg",
         [grouped([("All", stats["by_wake"]), *[(v.capitalize(), {w: vw[f"{v}/{w}"] for w in ("poll", "push")})
                                                for v in ("resolved", "wait", "escalate")]],
                  [("poll", "Poll (agent wakes on its own schedule)", POLL), ("push", "Push (system notifies on events)", PUSH)],
                  "Poll vs Push: responsibility", f"{model}, E0; 95% Wilson intervals",
                  lambda k, s: s["responsibility"], ci=True,
                  notes=[f"Paired by instance (majority of 3 runs): both pass {pairs['both']}, poll only {pairs['poll_only']}, "
                         f"push only {pairs['push_only']}, neither {pairs['neither']};",
                         f"exact McNemar p = {pairs['mcnemar_exact_p']:.2f}. {SCORING}"])],
         "Appendix: Poll vs Push")


if __name__ == "__main__":
    main()
