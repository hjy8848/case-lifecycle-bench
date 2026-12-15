"""The experiment groups (B7). One runner, one switch per group; each group differs from the one before it in
a single thing, so a difference in results can be traced to that thing.

    B0    the natural-language Policy (this is E0)
    B1    B0 + the static graph as text
    B1-P  B1 + one sentence telling the agent to check before it acts
    B2    B1 + the full history of earlier sessions
    B3    B1 + the program-kept case list; a change does not clear what depended on the old state
    M1    B1 + the program-kept case graph, with propagation; no checks
    M2    M1 + the runtime checks (block clear violations, remind at the end of a session)

The prompt of B3, M1 and M2 is the same text, so what separates them is what the program does, not what the
agent is told.
"""

from dataclasses import dataclass

from ..history import FullHistory
from . import agent as agent_module
from . import static
from .runtime import CaseGraph

GROUPS = ("B0", "B1", "B1-P", "B2", "B3", "M1", "M2")


@dataclass(frozen=True)
class Setup:
    policy: str
    tools: list
    wrap: object  # inner agent -> agent
    graph: object  # the CaseGraph of this case, or None


def configure(group: str, policy: str, tools: list, graph_spec: dict | None) -> Setup:
    if group not in GROUPS:
        raise ValueError(f"unknown group {group}")
    if group != "B0" and graph_spec is None:
        raise ValueError(f"group {group} needs a static graph")
    if group == "B0":
        return Setup(policy, tools, lambda inner: inner, None)
    text = f"{policy}\n\n{static.render(graph_spec)}"
    if group == "B1":
        return Setup(text, tools, lambda inner: inner, None)
    if group == "B1-P":
        return Setup(f"{text}\n{static.HINT}", tools, lambda inner: inner, None)
    if group == "B2":
        return Setup(text, tools, FullHistory().wrap, None)
    graph = CaseGraph(graph_spec, propagate=group != "B3")
    checks = group == "M2"
    return Setup(f"{text}\n{agent_module.GRAPH_NOTE}", [*tools, *agent_module.TOOLS],
                 lambda inner: agent_module.wrap(inner, graph, block=checks, end_check=checks), graph)
