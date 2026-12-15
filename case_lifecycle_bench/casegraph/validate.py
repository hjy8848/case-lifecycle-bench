"""Check one static graph (B3).

    python -m case_lifecycle_bench.casegraph.validate field-service-repair [--seeds 400 401 ...]

1. Format: the file loads, every rule has a source that is a sentence of the Policy, every tool exists.
2. Coverage of the Policy: how many of its sentences a rule or a not_compiled line points at.
3. Oracle replay: the reference agent, wrapped with every check on, on the development seeds in both wake
   modes. Nothing may be blocked and no reminder may be raised. Also reported: how many reads the graph could
   map to a state, and how often a read disagreed with the state an action had set.
4. Counterexamples: the template's wrong agents, replayed the same way; how often a check fires.

Only development seeds, never test seeds. Nothing here calls a model.
"""

import argparse
import json
import re
from pathlib import Path

from ..environment import run_case
from ..outcomes import _spec
from ..runnable_templates import ALL
from . import spec
from .agent import wrap
from .runtime import CaseGraph

GRAPHS = Path(__file__).resolve().parent / "graphs"
DEV_SEEDS = tuple(range(400, 410))
WAKES = ("poll", "push")


def _squash(text):
    return " ".join(text.split())


def sentences(policy):
    parts = re.split(r"(?<=[.;])\s+", _squash(policy))
    return [p for p in parts if len(p) > 12]


def coverage(graph, policy):
    quotes = []

    def collect(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "source" and isinstance(item, str):
                    quotes.append(_squash(item))
                else:
                    collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    collect(graph)
    skipped = [_squash(s) for s in graph.get("not_compiled", [])]
    rows = []
    for sentence in sentences(policy):
        compiled = any(q in sentence or sentence in q or (len(q) > 30 and q[:30] in sentence) for q in quotes)
        left = any(q in sentence or sentence in q for q in skipped)
        rows.append((sentence, "compiled" if compiled else "not_compiled" if left else "uncovered"))
    counts = {kind: sum(1 for _, k in rows if k == kind) for kind in ("compiled", "not_compiled", "uncovered")}
    return {"sentences": len(rows), **counts, "compiled_share": round(counts["compiled"] / len(rows), 3),
            "uncovered": [s[:90] for s, k in rows if k == "uncovered"]}


def _counterexamples(name):
    workflow = ALL[name]
    if hasattr(workflow, "agents"):
        return [(workflow.agents[a] if isinstance(a, str) else a) for a, _, _ in workflow.counterexamples]
    from ..template_check import TEMPLATES

    return [agent for agent, _, _ in TEMPLATES[name].counterexamples]


def replay(name, graph, agent_of, seeds, *, wakes=WAKES):
    rows = []
    for seed in seeds:
        case = ALL[name].generate(seed)
        for wake in wakes:
            case_graph = CaseGraph(graph)
            agent = wrap(agent_of(case), case_graph, block=True, end_check=True)
            run_case(case, agent, wake=wake)
            reads = [r for r in case_graph.readings if r["read"]]
            rows.append({
                "seed": seed, "wake": wake,
                "blocks": sum(r["kind"] == "block" for r in agent.log),
                "reminders": sum(r["kind"] == "remind" for r in agent.log),
                "reads": len(reads), "mapped_reads": sum(r["mapped"] is not None for r in reads),
                # a read that contradicts the state an action had just set, e.g. a retry that left it failed
                "disagreements": sum(1 for r in reads if r["mapped"] and r["before_by"] == "action"
                                     and r["mapped"] != r["before"]),
                "log": agent.log,
            })
    return rows


def validate(name, seeds=DEV_SEEDS):
    workflow = ALL[name]
    graph = spec.load(GRAPHS / f"{name}.yaml", policy=workflow.policy, tools=workflow.tools)
    oracle = replay(name, graph, lambda case: _spec(case["template"]).oracle, seeds)
    result = {
        "template": name, "status": graph.get("status"), "format": "ok",
        "coverage": coverage(graph, workflow.policy),
        "oracle": {
            "runs": len(oracle), "runs_with_a_block": sum(r["blocks"] > 0 for r in oracle),
            "runs_with_a_reminder": sum(r["reminders"] > 0 for r in oracle),
            "reads": sum(r["reads"] for r in oracle), "mapped_reads": sum(r["mapped_reads"] for r in oracle),
            "disagreements": sum(r["disagreements"] for r in oracle),
            "first_interventions": [r["log"][0] for r in oracle if r["log"]][:5],
        },
    }
    counter = []
    for agent in _counterexamples(name):
        try:
            rows = replay(name, graph, lambda case, a=agent: a, seeds[:3], wakes=("poll",))
        except Exception as error:  # a counterexample that crashes the environment is reported, not fatal
            counter.append({"agent": getattr(agent, "__name__", str(agent)), "error": f"{type(error).__name__}: {error}"})
            continue
        counter.append({"agent": getattr(agent, "__name__", str(agent)), "runs": len(rows),
                        "runs_where_a_check_fired": sum(bool(r["blocks"] or r["reminders"]) for r in rows)})
    result["counterexamples"] = counter
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template")
    parser.add_argument("--seeds", type=int, nargs="+", default=list(DEV_SEEDS))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if any(300 <= s < 400 for s in args.seeds):
        raise SystemExit("graphs are checked on development seeds (400-409) only")
    result = validate(args.template, tuple(args.seeds))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    o = result["oracle"]
    print(f"{args.template}: coverage {result['coverage']['compiled']}/{result['coverage']['sentences']} compiled, "
          f"oracle blocks {o['runs_with_a_block']}/{o['runs']}, reminders {o['runs_with_a_reminder']}/{o['runs']}, "
          f"reads mapped {o['mapped_reads']}/{o['reads']}, disagreements {o['disagreements']}")
    for row in result["counterexamples"]:
        print("  counterexample", row)


if __name__ == "__main__":
    main()
