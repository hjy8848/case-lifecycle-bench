"""The static SOP graph: one YAML file per business process (B1).

A graph holds only what the Policy says. Every rule carries `source`, a sentence or clause copied
from the Policy, so a person can check it line by line and the validator can check it exists.

    format: 1
    status: draft | reviewed
    object:        {label, id_arg}                 the business object the case follows
    states:        {key: label}
    reads:         [tool]                          results no rule recognises are reported as unmapped
    state_map:     [{tool, when: {path: value}, state, track?, source}]   a path is "a.0.b", -1 is the last item;
                                                                   track: a path whose new value clears what hung on the state
    actions:       [{tool, from: [state], requires?: [fact], to?, condition, source}]
    messages:      [tool]                          tools that reach the customer
    followups:     {schedule, cancel, list, while_states: [state], source}
    timers:        [{id, start_tool, start_field, hours, while_state, duty, done_by: [tool], source}]
    session_duties:[{id, state, trigger: read|enter, duty, done_by: [tool|message], source}]
    facts:         [{id, label, set_by: {tool, when}, source}]      e.g. an authorisation given
    invalidates:   [{when: state or fact, clears: [fact], source}]  followed transitively
    ownership:     [{state, owner, forbidden: [tool], source}]
    not_compiled:  [sentence]                      clauses left to the model's judgement
"""

from pathlib import Path

import yaml

_TOP = {
    "format", "status", "object", "states", "reads", "state_map", "actions", "messages", "followups",
    "timers", "session_duties", "facts", "invalidates", "ownership", "not_compiled",
}
# section -> (required keys, optional keys)
_ROWS = {
    "state_map": ({"tool", "state", "source"}, {"when", "track"}),
    "actions": ({"tool", "from", "condition", "source"}, {"to", "requires"}),
    "timers": ({"id", "start_tool", "start_field", "hours", "while_state", "duty", "done_by", "source"}, set()),
    "session_duties": ({"id", "state", "trigger", "duty", "done_by", "source"}, set()),
    "facts": ({"id", "label", "set_by", "source"}, set()),
    "invalidates": ({"when", "clears", "source"}, set()),
    "ownership": ({"state", "owner", "forbidden", "source"}, set()),
}


class GraphError(ValueError):
    pass


def load(path, *, policy: str | None = None, tools: list | None = None) -> dict:
    """Read and check one graph. With `policy`, every source must be in it; with `tools` (the public
    tool schemas), every tool named must exist."""
    graph = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    problems = check(graph, policy=policy, tools=tools)
    if problems:
        raise GraphError(f"{Path(path).name}: " + "; ".join(problems))
    return graph


def _squash(text):
    return " ".join(text.split())


def check(graph, *, policy=None, tools=None) -> list[str]:
    if not isinstance(graph, dict):
        return ["the file is not a mapping"]
    problems = [f"unknown section {key}" for key in graph.keys() - _TOP]
    problems += [f"missing section {key}" for key in ("format", "object", "states", "reads", "state_map", "messages")
                 if key not in graph]
    if problems:
        return problems
    states = set(graph["states"])
    facts = {row.get("id") for row in graph.get("facts", [])}
    tool_names = None if tools is None else {item["function"]["name"] for item in tools}
    used_tools = [*graph["reads"], *graph["messages"]]
    rows = [(section, row) for section in _ROWS for row in graph.get(section, [])]
    followups = graph.get("followups")
    if followups:
        rows.append(("followups", followups))
        used_tools += [followups.get(key) for key in ("schedule", "cancel", "list")]
        problems += [f"followups: unknown state {s}" for s in followups.get("while_states", []) if s not in states]
    for section, row in rows:
        if section != "followups":
            required, optional = _ROWS[section]
            missing, extra = required - row.keys(), row.keys() - required - optional
            if missing or extra:
                problems.append(f"{section}: missing {sorted(missing)}, unknown {sorted(extra)}")
                continue
        if not row.get("source"):
            problems.append(f"{section}: a rule has no source")
        elif policy is not None and _squash(row["source"]) not in _squash(policy):
            problems.append(f"{section}: source not in the Policy: {row['source'][:60]!r}")
        for key in ("state", "while_state", "to"):
            if key in row and row[key] not in states:
                problems.append(f"{section}: unknown state {row[key]}")
        problems += [f"{section}: unknown state {s}" for s in row.get("from", []) if s not in states]
        problems += [f"{section}: unknown fact {f}" for f in row.get("requires", []) if f not in facts]
        used_tools += [row[key] for key in ("tool", "start_tool") if key in row]
        used_tools += [t for key in ("done_by", "forbidden") for t in row.get(key, []) if t != "message"]
        if section == "facts":
            used_tools.append(row["set_by"].get("tool"))
        if section == "invalidates":
            if row["when"] not in states | facts:
                problems.append(f"invalidates: unknown trigger {row['when']}")
            problems += [f"invalidates: unknown fact {f}" for f in row["clears"] if f not in facts]
    if policy is not None:
        problems += [f"not_compiled: not in the Policy: {s[:60]!r}"
                     for s in graph.get("not_compiled", []) if _squash(s) not in _squash(policy)]
    if tool_names is not None:
        problems += [f"unknown tool {t}" for t in sorted({t for t in used_tools if t}) if t not in tool_names]
    return problems
