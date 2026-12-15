"""The static graph as text in the prompt (groups B1 and up), and the prompt-only hint of group B1-P.

Only what the graph file says, which is only what the Policy says. No computed deadline, no case data.
"""

HINT = (
    "Before every call that changes the state of the case, read the case again, write down the Policy sentence "
    "you rely on and check that its condition holds now. If it does not hold, do not make the call."
)


def render(graph: dict) -> str:
    states = graph["states"]
    lines = ["Process graph for this kind of case (a summary of the Policy above; the Policy decides):",
             "States: " + "; ".join(f"{label}" for label in states.values()) + "."]
    for row in graph["state_map"]:
        when = ", ".join(f"{k} = {v}" for k, v in (row.get("when") or {}).items())
        lines.append(f"- {row['tool']}" + (f" showing {when}" if when else " succeeding") + f" means: {states[row['state']]}.")
    for row in graph.get("actions", []):
        needs = f" and {', '.join(row['requires'])}" if row.get("requires") else ""
        origin = " or ".join(states[s] for s in row["from"]) or "no known state"
        lines.append(f"- {row['tool']} is for: {origin}{needs} ({row['condition']}).")
    for row in graph.get("timers", []):
        lines.append(f"- Time limit: {row['hours']} hours after {row['start_field']} while the state is "
                     f"{states[row['while_state']]}. {row['duty']}")
    for row in graph.get("session_duties", []):
        lines.append(f"- In the same session, when the state is {states[row['state']]}: {row['duty']}")
    for row in graph.get("invalidates", []):
        label = states.get(row["when"], row["when"])
        lines.append(f"- When {label}, these stop holding: {', '.join(row['clears'])}.")
    for row in graph.get("ownership", []):
        lines.append(f"- Once {states[row['state']]}: do not call {', '.join(row['forbidden'])}.")
    return "\n".join(lines)
