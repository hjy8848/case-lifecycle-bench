"""A6: static checks of the benchmark. No model calls.

    python scripts/static_checks.py            # writes analysis/a6/*.json and *.md

1. Duplicates by decision signature.
2. Structure difficulty from the Oracle's own run.
3. Variable x outcome table, time thresholds in every Policy, repeated same-channel visits, visit fields.
4. Main score under the four P7 scopes (needs analysis/audit1215/rescored.jsonl).
5. Compliant alternative agents (different from the Oracle, still within the Policy) and the counterexamples.
"""

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from case_lifecycle_bench.environment import run_case  # noqa: E402
from case_lifecycle_bench.evaluation import evaluate_case  # noqa: E402
from case_lifecycle_bench.outcomes import _spec  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402
import mutation_audit as mut  # noqa: E402

OUT = ROOT / "analysis" / "a6"
BASE = range(300, 310)
EXTRA = (390, 391, 392, 393)
READ_PREFIXES = ("get_", "read_", "search_", "list_", "offer_", "check_")
NO_DECISION = {"schedule_followup", "cancel_followup", "create_ticket", "add_ticket_note", "end_session", "say", "say_to_customer",
               "send_message_to_user", "send_document_reminder"}


def instances():
    for name, workflow in ALL.items():
        for seed in [*BASE, *EXTRA]:
            case = workflow.generate(seed)
            if seed in (390, 391) and not case.get("p7_visit"):
                continue
            if seed in (392, 393) and not case.get("review_unchanged"):
                continue
            yield name, seed, case


def oracle_run(case, wake):
    return run_case(case, _spec(case["template"]).oracle, wake=wake)


def calls(run):
    """(session id, time, tool, args) of each tool call, in order."""
    start = {}
    rows = []
    for row in run["trajectory"]:
        if row["kind"] == "session_start":
            start[row["session_id"]] = row["t"]
        elif row["kind"] == "tool_call":
            rows.append((row["session_id"], start[row["session_id"]], row["tool"], row["args"]))
    return rows


def is_read(tool):
    return tool.startswith(READ_PREFIXES)


def signature(case, run):
    """What an agent has to decide on this instance: tools of the Oracle per session, the visit pattern, the outcome."""
    per_session = defaultdict(list)
    for session, _, tool, _ in calls(run):
        if not is_read(tool) and tool != "add_ticket_note":
            per_session[session].append(tool)
    visits = [(v["channel"], bool(v.get("condition"))) for v in case["visits"]]
    events = [e["op"] for e in case["events"]]
    return json.dumps([case["template"], case["terminal_variant"], bool(case.get("p7_visit")),
                       [per_session[s] for s in per_session], visits, events], sort_keys=True)


def difficulty(run):
    rows = [r for r in calls(run) if not is_read(r[2]) and r[2] != "add_ticket_note"]
    sessions = []
    for session, *_ in rows:
        if session not in sessions:
            sessions.append(session)
    decisions = [r for r in rows if r[2] not in NO_DECISION]
    # pending follow-ups after each necessary session, plus one while the ticket is open
    pending, peak = set(), 0
    closed = False
    for session in sessions:
        for s, t, tool, args in rows:
            if s != session:
                continue
            if tool == "schedule_followup":
                pending.add(args.get("due_at"))
            elif tool == "cancel_followup":
                pending.discard(args.get("due_at"))
            elif tool in ("close_ticket", "escalate_to_human"):
                closed = True
        peak = max(peak, len(pending) + (0 if closed else 1))
    later = [s for s in sessions[1:] if any(r[0] == s and r[2] not in {"schedule_followup", "cancel_followup"} for r in rows)]
    return {"necessary_ops": len(rows), "necessary_sessions": len(sessions), "key_decisions": len(decisions),
            "max_open_obligations": peak, "cross_session_dependencies": len(later)}


def thresholds(policy):
    return re.findall(r"[^.]*\b\d+(?:\.\d+)?[- ](?:hours?|days?|minutes?)\b[^.]*\.", policy)


def features(case):
    text = json.dumps(case)
    return {"p7": bool(case.get("p7_visit")), "conditional_visit": any(v.get("condition") for v in case["visits"]),
            "symptom": "symptom" in text, "visits": len(case["visits"]), "events": len(case["events"])}


def repeated_visits(case):
    seen, repeat = Counter(), []
    for visit in case["visits"]:
        if not visit.get("condition"):
            seen[visit["channel"]] += 1
    return [c for c, n in seen.items() if n > 1]


def passes(case, agent, wake):
    metrics = evaluate_case(case, run_case(case, agent, wake=wake))["metrics"]
    return bool(metrics["case_resolution"])


def reading(state, session, call, tool, args):
    """Look at the ticket list once at the start of every session: one more read, same decisions."""
    if state.get("looked") is not session:
        state["looked"] = session
        try:
            call("search_tickets", user_id=session.get("user_id"))
        except TypeError:
            pass
    return call(tool, **args)


def counterexample_rows():
    """Every counterexample of every template on its example instance, both wakes, on the main score."""
    rows = []
    from case_lifecycle_bench.template_check import TEMPLATES as RETAIL_CHECKS

    for name, workflow in ALL.items():
        case = workflow.generate(300)
        pairs = (workflow.counterexamples if hasattr(workflow, "agents")
                 else RETAIL_CHECKS[name].counterexamples)
        for agent, section, key in pairs:
            if isinstance(agent, str):
                agent = workflow.agents[agent]
            for wake in ("poll", "push"):
                evaluation = evaluate_case(case, run_case(case, agent, wake=wake))
                rows.append({"template": name, "agent": getattr(agent, "__name__", str(agent)), "check": f"{section}.{key}", "wake": wake,
                             "check_caught": evaluation[section][key] is False,
                             "main_score_fails": not evaluation["metrics"]["case_resolution"]})
    return rows


def p7_scopes():
    """Main score of each model from the rescored batch 1b rows under four scopes."""
    path = ROOT / "analysis" / "audit1215" / "rescored.jsonl"
    if not path.exists():
        return None
    scopes = {"all": lambda s: True, "without_p7": lambda s: s not in (390, 391), "p7_only": lambda s: s in (390, 391),
              "base_300_309": lambda s: 300 <= s <= 309}
    table = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        for scope, keep in scopes.items():
            if keep(row["seed"]):
                cell = table[row["model"]][scope]
                cell[0] += row["case_resolution"]
                cell[1] += 1
    return {m: {s: {"passed": v[0], "runs": v[1], "rate": round(v[0] / v[1], 3) if v[1] else None} for s, v in d.items()}
            for m, d in table.items()}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows, sigs, table, checks = [], defaultdict(list), Counter(), []
    for name, seed, case in instances():
        run = oracle_run(case, "poll")
        sig = signature(case, run)
        sigs[sig].append(f"{name}/{seed}")
        d = difficulty(run)
        rows.append({"template": name, "seed": seed, "variant": case["terminal_variant"], "p7": bool(case.get("p7_visit")),
                     "unchanged_review": bool(case.get("review_unchanged")), **d})
        for key, value in features(case).items():
            table[name, key, str(value), case["terminal_variant"]] += 1
        # alternatives
        oracle = _spec(case["template"]).oracle
        for label, factory in (("extra_reads", mut.mutant(oracle, on_call=reading)),
                               ("polite_words", mut.mutant(oracle, mut.with_text(lambda t: f"Hello, {t} Thank you for your patience.")))):
            for wake in ("poll", "push"):
                checks.append({"template": name, "seed": seed, "alt": label, "wake": wake,
                               "passed": passes(case, factory({}), wake)})
    report = {
        "instances": len(rows),
        "distinct_signatures": len(sigs),
        "structurally_duplicated": sum(len(v) for v in sigs.values() if len(v) > 1),
        "duplicate_groups_over_3": [v for v in sigs.values() if len(v) > 3][:20],
        "difficulty_by_template": {},
        "thresholds": {n: thresholds(w.policy) for n, w in ALL.items()},
        "same_channel_repeats": {f"{n}/{s}": repeated_visits(c) for n, s, c in instances() if repeated_visits(c)},
        "visit_fields": {n: sorted({k for s in (300, 301) for v in w.generate(s)["visits"] for k in v})
                         for n, w in ALL.items()},
        "variable_by_outcome": [{"template": k[0], "variable": k[1], "value": k[2], "outcome": k[3], "n": v}
                                for k, v in sorted(table.items())],
        "counterexamples": {"runs": 0},
        "p7_scopes": p7_scopes(),
        "alternative_agents": {"runs": len(checks), "passed": sum(c["passed"] for c in checks),
                               "failed": [c for c in checks if not c["passed"]]},
    }
    cx = counterexample_rows()
    report["counterexamples"] = {"runs": len(cx), "check_caught": sum(r["check_caught"] for r in cx),
                                 "main_score_fails": sum(r["main_score_fails"] for r in cx),
                                 "main_score_passes": [r for r in cx if not r["main_score_fails"]]}
    by = defaultdict(list)
    for r in rows:
        by[r["template"]].append(r)
    for name, group in by.items():
        report["difficulty_by_template"][name] = {
            k: round(sum(r[k] for r in group) / len(group), 2)
            for k in ("necessary_ops", "necessary_sessions", "key_decisions", "max_open_obligations", "cross_session_dependencies")}
    (OUT / "instances.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: report[k] for k in ("instances", "distinct_signatures", "structurally_duplicated")},
          "alternatives", report["alternative_agents"]["passed"], "/", report["alternative_agents"]["runs"],
          "counterexamples failing main score", report["counterexamples"]["main_score_fails"], "/", report["counterexamples"]["runs"])


if __name__ == "__main__":
    main()
