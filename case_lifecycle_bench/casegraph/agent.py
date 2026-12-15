"""How an agent uses the case graph (B5) and the runtime checks (B6): a note at every wake, two tools, and
optionally a block on clear violations and a reminder at the end of a session.

    inner = model_agent(gateway, model, user_model, case,
                        policy=policy + "\n" + GRAPH_NOTE, tools=[*workflow.tools, *TOOLS])
    agent = wrap(inner, CaseGraph(graph), block=True, end_check=True)

The wrapper answers the two tools itself; they never reach the environment, so they do not use its step
budget (they do use model turns). Every block, reminder and release is written to `agent.log`.

Checks (each can be switched off):
- block: a call the graph says does not belong to the known state is not sent to the environment; the agent
  gets an error with the reason and the Policy sentence. When the state is unknown nothing is blocked.
- end_check: when the agent ends a session that is not a conversation with duties open, the session is run
  again once with the reminder in its wake message. The model's own context starts fresh each time; the graph
  note carries what was done. A conversation is never re-run: the customer is gone or waiting.
- At most `cap` refusals (blocks plus reminders) per session; after that everything is let through and the
  release is logged. A refusal is never a failure of the run; what it costs is counted in the log.
"""

GRAPH_NOTE = (
    "A case graph is kept for you by the program. casegraph_status in the wake message is its current "
    "reading; query_graph reads it again. When you promise the customer something by a certain time, "
    "record it with add_commitment. You cannot edit or complete entries; they follow from tool results."
)
_CONVERSATIONS = {"user_visit", "outbound_contact"}


def _tool(name, description, properties, required):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": {k: {"type": "string", "description": v} for k, v in properties.items()},
        "required": required}}}


TOOLS = [
    _tool("query_graph", "Read the case graph: state, open duties, deadlines and what is not allowed now.",
          {"subject_id": "Business object to look at; leave out for the case's own object."}, []),
    _tool("add_commitment", "Record something you promised the customer, so that it is tracked to its due time.",
          {"description": "What you promised.", "due_at": "ISO virtual time by which it must happen.",
           "fulfilled_by": "Tool whose success keeps the promise, or 'message' (default)."},
          ["description", "due_at"]),
]


def wrap(inner, graph, *, block=False, end_check=False, cap=2, deadline_rule=False):
    """An agent like `inner`, with the graph observing its calls."""

    def agent(session, call):
        graph.begin_session(session)
        refusals = {"n": 0}
        conversation = session.get("trigger_type") in _CONVERSATIONS

        def note():
            text = graph.status_note()
            agent.notes.append({"t": session["t"], "trigger": session["trigger_type"], "note": text})
            return text

        def through(tool, **args):
            if tool == "query_graph":
                subject = args.get("subject_id")
                if subject and graph.object_id and subject != graph.object_id:
                    return {"error": "unknown_subject"}
                return graph.snapshot()
            if tool == "add_commitment":
                return graph.add_commitment(**args)
            if block and tool != "say":
                found = graph.violation(tool)
                if found:
                    if refusals["n"] < cap:
                        refusals["n"] += 1
                        agent.log.append({"t": session["t"], "session": graph.session, "kind": "block", "tool": tool,
                                          "why": found["why"], "source": found["source"], "args": args})
                        return {"error": "blocked_by_case_graph", "why": found["why"], "policy": found["source"]}
                    agent.log.append({"t": session["t"], "session": graph.session, "kind": "release", "tool": tool,
                                      "why": found["why"], "source": found["source"], "args": args})
            result = call(tool, **args)
            if tool == "say":
                graph.say(args["text"])
            elif tool != "user_reply":
                graph.observe(tool, args, result)
            return result

        if hasattr(call, "wants_customer_left"):
            through.wants_customer_left = call.wants_customer_left
        signal = inner({**session, "casegraph_status": note()}, through)
        while end_check and not conversation:
            open_items = graph.end_check(deadline_rule)
            if not open_items:
                break
            if refusals["n"] >= cap:
                agent.log.append({"t": session["t"], "session": graph.session, "kind": "release", "tool": "end_session",
                                  "why": "; ".join(open_items), "source": None})
                break
            refusals["n"] += 1
            agent.log.append({"t": session["t"], "session": graph.session, "kind": "remind", "tool": "end_session",
                              "why": "; ".join(open_items), "source": None})
            reminder = "You ended the session, but the case graph shows:\n- " + "\n- ".join(open_items)
            signal = inner({**session, "casegraph_status": note(), "casegraph_reminder": reminder}, through)
        return signal

    agent.notes = []
    agent.log = []
    agent.graph = graph
    agent.inner = inner
    return agent
