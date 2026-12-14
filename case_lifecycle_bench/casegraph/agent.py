"""How an agent uses the case graph (B5): a note at every wake, and two tools.

    inner = model_agent(gateway, model, user_model, case,
                        policy=policy + "\n" + GRAPH_NOTE, tools=[*workflow.tools, *TOOLS])
    agent = wrap(inner, CaseGraph(graph))

The wrapper answers the two tools itself; they never reach the environment, so they do not use its
step budget (they do use model turns). No runtime checks here: blocking and reminders are B6.
"""

GRAPH_NOTE = (
    "A case graph is kept for you by the program. casegraph_status in the wake message is its current "
    "reading; query_graph reads it again. When you promise the customer something by a certain time, "
    "record it with add_commitment. You cannot edit or complete entries; they follow from tool results."
)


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


def wrap(inner, graph):
    """An agent like `inner`, with the graph observing its calls."""

    def agent(session, call):
        graph.begin_session(session)
        note = graph.status_note()
        agent.notes.append({"t": session["t"], "trigger": session["trigger_type"], "note": note})

        def through(tool, **args):
            if tool == "query_graph":
                subject = args.get("subject_id")
                if subject and graph.object_id and subject != graph.object_id:
                    return {"error": "unknown_subject"}
                return graph.snapshot()
            if tool == "add_commitment":
                return graph.add_commitment(**args)
            result = call(tool, **args)
            if tool == "say":
                graph.say(args["text"])
            elif tool != "user_reply":
                graph.observe(tool, args, result)
            return result

        if hasattr(call, "wants_customer_left"):
            through.wants_customer_left = call.wants_customer_left
        return inner({**session, "casegraph_status": note}, through)

    agent.notes = []
    agent.graph = graph
    agent.inner = inner
    return agent
