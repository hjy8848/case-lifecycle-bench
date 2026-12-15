"""Static lint of a graph file: things the format check does not see.

    python -m case_lifecycle_bench.casegraph.lint [template ...]

Reports: a state_map row that an earlier row always shadows (first match wins), a state nothing can enter, a state that
no rule, timer, duty or follow-up list mentions, a timer or duty on a state nothing enters, and a read tool without any row.
Nothing here calls a model.
"""

import sys
from pathlib import Path

from . import spec
from .validate import ALL, GRAPHS



def is_prototype(path):
    """The first four graphs were drafted by a model that had seen the scoring code; their header says so."""
    return open(path, encoding="utf-8").readline().startswith("# Prototype graph")


def _covers(general, specific):
    """Every result that matches `specific` also matches `general`."""
    general, specific = general or {}, specific or {}
    return all(k in specific and specific[k] == v for k, v in general.items())


def lint(name):
    workflow = ALL[name]
    graph = spec.load(GRAPHS / f"{name}.yaml", policy=workflow.policy, tools=workflow.tools)
    out = []
    rows = graph["state_map"]
    for i, later in enumerate(rows):
        for earlier in rows[:i]:
            if earlier["tool"] == later["tool"] and _covers(earlier.get("when"), later.get("when")):
                out.append(f"row {later['tool']} -> {later['state']} is shadowed by the earlier row -> {earlier['state']}")
    entered = {r["state"] for r in rows} | {a["to"] for a in graph.get("actions", []) if a.get("to")}
    states = set(graph["states"])
    for s in sorted(states - entered):
        if any(s in a["from"] for a in graph.get("actions", [])) or s in graph.get("followups", {}).get("while_states", []):
            continue  # a state only the unknown starting point can have: fine
        out.append(f"state {s} is never entered by any row")
    used = set()
    for a in graph.get("actions", []): used |= set(a["from"])
    for t in graph.get("timers", []): used.add(t["while_state"])
    for d in graph.get("session_duties", []): used.add(d["state"])
    for o in graph.get("ownership", []): used.add(o["state"])
    used |= set(graph.get("followups", {}).get("while_states", []))
    for s in sorted(states - used - {"closed"}):
        out.append(f"state {s} is not used by any action, timer, duty, owner or follow-up list")
    for kind in ("timers",):
        for t in graph.get(kind, []):
            if t["while_state"] not in entered:
                out.append(f"timer {t['id']} runs in state {t['while_state']}, which nothing enters")
    for d in graph.get("session_duties", []):
        if d["state"] not in entered:
            out.append(f"duty {d['id']} is on state {d['state']}, which nothing enters")
    for a in graph.get("actions", []):
        if a["from"] and not (set(a["from"]) & entered):
            out.append(f"action {a['tool']} can only run while the state is still unknown (from {a['from']}); check this is meant")
    mapped_tools = {r["tool"] for r in rows}
    for t in graph["reads"]:
        if t not in mapped_tools:
            out.append(f"read tool {t} has no state_map row")
    return out


def main():
    names = sys.argv[1:] or [p.stem for p in sorted(GRAPHS.glob("*.yaml")) if not is_prototype(p)]
    total = 0
    for n in names:
        found = lint(n)
        total += len(found)
        print(f"== {n}: {len(found)} finding(s)")
        for line in found:
            print("   ", line)
    print("total", total)


if __name__ == "__main__":
    main()
