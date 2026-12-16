"""The case graph of one case, built while it runs (B4).

It sees only what the agent sees: the wake it was given, the tool calls it made with their results,
and what it said. It never reads the environment, the event script or anything used for scoring.
The same code serves every business process; only the static graph differs.
"""

from datetime import datetime, timedelta

_CONVERSATIONS = {"user_visit", "outbound_contact"}
_OPEN = ("pending", "due")
# Reaching the customer to say the case was handed over is part of handing it over, in that same session.
_NOTIFY = ("start_outbound_contact",)


def _time(value):
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _path(result, path):
    """result[a][0][b] for "a.0.b"; a negative number counts from the end. None when the path is not there."""
    value = result
    for part in str(path).split("."):
        try:
            value = value[int(part)] if isinstance(value, list) else value[part]
        except (KeyError, IndexError, ValueError, TypeError):
            return None
    return value


def _matches(when, result):
    return all(_path(result, key) == value for key, value in (when or {}).items())


def _ok(result):
    return not (isinstance(result, dict) and result.get("error"))


class CaseGraph:
    def __init__(self, graph: dict, *, propagate: bool = True):
        """`propagate` False is the flat list (group B3): the same states, duties and timers, but a change
        does not clear what depended on the old state."""
        self.graph = graph
        self.propagate = propagate
        self.now = None
        self.session = 0
        self.conversation = False
        self.object_id = None
        self.state = None
        self.state_since = None
        self.state_session = None  # session in which the current state was entered
        self.state_seen = None  # (time, observation) of the result that last showed the state
        self.tracked = {}  # (tool, state) -> last value of the field its state_map row tracks
        self.state_by = None  # "read" or "action": what last set the state
        self.readings = []  # per result: tool, whether it was a read, the state it mapped to, the state before
        self.duties = {}
        self.facts = {}
        self.followups = {}
        self.observations = []
        self.unmapped = []
        self.log = []

    # -- what comes in ---------------------------------------------------------

    def begin_session(self, session: dict):
        self.session += 1
        self.now = session["t"]
        self.conversation = session.get("trigger_type") in _CONVERSATIONS
        self.followups.pop(session.get("task_id"), None)
        for duty in self.duties.values():
            if duty["kind"] == "session" and duty["status"] in _OPEN:
                duty["status"] = "missed"

    def observe(self, tool: str, args: dict, result):
        number = len(self.observations) + 1
        self.observations.append({"n": number, "t": self.now, "session": self.session,
                                  "tool": tool, "args": args, "result": result})
        if not _ok(result):
            return
        id_arg = self.graph["object"]["id_arg"]
        if tool in self.graph["reads"]:
            if self.object_id is None:
                self.object_id = args.get(id_arg)
            elif args.get(id_arg) not in (None, self.object_id):
                return  # another object of the same customer
        self._followups(tool, args, result, number)
        mapped = next((row for row in self.graph["state_map"]
                       if row["tool"] == tool and _matches(row.get("when"), result)), None)
        state = mapped["state"] if mapped else None
        if state is not None or tool in self.graph["reads"]:
            self.readings.append({"n": number, "tool": tool, "read": tool in self.graph["reads"],
                                  "mapped": state, "before": self.state, "before_by": self.state_by})
        if mapped and mapped.get("track"):
            self._track(mapped, result)
        if state is not None:
            self._enter(state, tool, number)
        elif tool in self.graph["reads"]:
            self.unmapped.append({"n": number, "t": self.now, "tool": tool, "result": result})
        self._timers(tool, result, number)
        self._facts(tool, result, number)
        self._done(tool, number)

    def say(self, text: str):
        """Plain text of the agent. A customer hears it only inside a conversation."""
        if self.conversation and text.strip():
            number = len(self.observations) + 1
            self.observations.append({"n": number, "t": self.now, "session": self.session,
                                      "tool": "say", "args": {"text": text}, "result": {"ok": True}})
            self._done("say", number)

    def add_commitment(self, description: str, due_at: str, fulfilled_by: str = "message"):
        if not description.strip() or _time(due_at) is None:
            return {"error": "invalid_commitment", "need": "description and an ISO due_at"}
        key = f"commitment:{sum(k.startswith('commitment:') for k in self.duties) + 1}"
        self.duties[key] = {
            "id": key, "kind": "commitment", "duty": description.strip(), "source": "your own commitment",
            "done_by": [fulfilled_by], "since": self.now, "due_at": due_at, "status": "pending",
            "session": self.session, "from": [],
        }
        return {"ok": True, "id": key}

    # -- updates ---------------------------------------------------------------

    def _rows(self, section):
        return self.graph.get(section, [])

    def _enter(self, state, tool, number):
        changed = state != self.state
        # A handed-over case stays handed over, whatever a later read of the object shows.
        if changed and any(row["state"] == self.state for row in self._rows("ownership")):
            return
        if changed or self.state_by is None or tool in self.graph["reads"]:
            self.state_by = "read" if tool in self.graph["reads"] else "action"
        if changed:
            self.state, self.state_since, self.state_session = state, self.now, self.session
            self.log.append({"t": self.now, "kind": "state", "state": state, "from": number})
            self._invalidate(state)
        self.state_seen = (self.now, number)
        for row in self._rows("session_duties"):
            if row["state"] != state or (row["trigger"] == "enter" and not changed):
                continue
            key = f"{row['id']}@{self.session}"
            if key not in self.duties:
                self.duties[key] = {
                    "id": key, "kind": "session", "duty": row["duty"], "source": row["source"],
                    "done_by": row["done_by"], "since": self.now, "due_at": None, "status": "pending",
                    "session": self.session, "from": [number],
                }
                # "In that same session" holds in either order: what was already done counts.
                for seen in self.observations:
                    if seen["session"] == self.session and _ok(seen["result"]):
                        self._done(seen["tool"], seen["n"])
        for duty in self.duties.values():
            # Once the state a time limit runs in is left, the limit no longer applies.
            if duty["kind"] == "timer" and duty["status"] in _OPEN and duty["while_state"] != state:
                duty["status"] = "done" if tool in duty["done_by"] else "released"

    def _track(self, row, result):
        """A new value in the tracked field (say a quote version) clears what depended on the old state."""
        value = _path(result, row["track"])
        key = (row["tool"], row["state"])
        if value is not None and self.tracked.get(key) not in (None, value):
            self.log.append({"t": self.now, "kind": "changed", "field": row["track"],
                             "from": self.tracked[key], "to": value})
            self._invalidate(row["state"])
        if value is not None:
            self.tracked[key] = value

    def _timers(self, tool, result, number):
        for row in self._rows("timers"):
            if row["start_tool"] != tool or self.state != row["while_state"] or not isinstance(result, dict):
                continue
            start = _time(_path(result, row["start_field"]))
            if start is None:
                continue
            due_at = (start + timedelta(hours=row["hours"])).isoformat()
            old = self.duties.get(row["id"])
            if old and old["due_at"] == due_at and old["status"] != "released":
                continue
            self.duties[row["id"]] = {
                "id": row["id"], "kind": "timer", "duty": row["duty"], "source": row["source"],
                "done_by": row["done_by"], "since": start.isoformat(), "due_at": due_at, "status": "pending",
                "while_state": row["while_state"], "from": [number],
                "basis": f"{row['start_field']} {start.isoformat()} + {row['hours']} h",
            }

    def _facts(self, tool, result, number):
        for row in self._rows("facts"):
            if row["set_by"]["tool"] == tool and _matches(row["set_by"].get("when"), result):
                self.facts[row["id"]] = {"label": row["label"], "since": self.now, "from": [number]}
                self._invalidate(row["id"])

    def _invalidate(self, trigger):
        """Clear what depended on `trigger`, and what depended on that, and so on."""
        if not self.propagate:
            return
        queue, seen = [trigger], set()
        while queue:
            current = queue.pop()
            for row in self._rows("invalidates"):
                if row["when"] != current:
                    continue
                for fact in row["clears"]:
                    if fact not in seen:
                        seen.add(fact)
                        queue.append(fact)
                        if self.facts.pop(fact, None) is not None:
                            self.log.append({"t": self.now, "kind": "invalidated", "fact": fact, "by": current})

    def _done(self, tool, number):
        is_message = tool == "say" or tool in self.graph["messages"]
        for duty in self.duties.values():
            if duty["status"] not in (*_OPEN, "missed"):
                continue
            if not (tool in duty["done_by"] or (is_message and "message" in duty["done_by"])):
                continue
            # What a promise announces cannot also be what keeps it.
            if duty["kind"] == "commitment" and duty["session"] == self.session:
                continue
            duty["status"], duty["done_at"] = "done", self.now
            duty["from"] = [*duty["from"], number]

    def _followups(self, tool, args, result, number):
        names = self.graph.get("followups")
        if not names:
            return
        if tool == names["schedule"] and isinstance(result, str):
            self.followups[result] = {"due_at": args.get("due_at"), "from": [number]}
        elif tool == names["cancel"]:
            self.followups.pop(args.get("task_id"), None)
        elif tool == names["list"] and isinstance(result, list):
            self.followups = {row["task_id"]: {"due_at": row["due_at"], "from": [number]}
                              for row in result if row.get("status") == "pending"}

    # -- what goes out ---------------------------------------------------------

    def open_duties(self) -> list[dict]:
        rows = []
        for duty in self.duties.values():
            if duty["status"] in _OPEN:
                due = duty["due_at"] and _time(duty["due_at"]) <= _time(self.now)
                rows.append({**duty, "status": "due" if due else "pending"})
        return sorted(rows, key=lambda d: (d["due_at"] is not None, d["due_at"] or "", d["id"]))

    def blocked(self) -> list[dict]:
        """Actions the graph says are not allowed in the current state; nothing while it is unknown."""
        if self.state is None:
            return []
        label = self.graph["states"]
        owned = {tool: row for row in self._rows("ownership") if row["state"] == self.state
                 for tool in row["forbidden"]}
        out = [{"tool": tool, "why": f"the case now belongs to {row['owner']}", "source": row["source"]}
               for tool, row in owned.items()]
        allowed = {}
        for row in self._rows("actions"):
            allowed.setdefault(row["tool"], []).append(row)
        names = {row["id"]: row["label"] for row in self._rows("facts")}
        for tool, rows in allowed.items():
            if tool in owned:
                continue
            fitting = [row for row in rows if self.state in row["from"]]
            if not fitting:
                needed = " or ".join(dict.fromkeys(label[s] for row in rows for s in row["from"]))
                why = f"needs: {needed}; now: {label[self.state]}" if needed else f"not allowed while: {label[self.state]}"
                out.append({"tool": tool, "why": why, "source": rows[0]["source"]})
            elif not any(all(f in self.facts for f in row.get("requires", [])) for row in fitting):
                lacking = [names[f] for row in fitting for f in row.get("requires", []) if f not in self.facts]
                out.append({"tool": tool, "why": "needs: " + " and ".join(dict.fromkeys(lacking)),
                            "source": fitting[0]["source"]})
        if self.state_session == self.session and any(row["state"] == self.state for row in self._rows("ownership")):
            out = [row for row in out if row["tool"] not in _NOTIFY]
        return out

    def violation(self, tool: str):
        """Why `tool` must not be called now, or None. Only a clear case counts: the state is known and the graph
        says this action does not belong to it, or the case belongs to someone else."""
        return next((row for row in self.blocked() if row["tool"] == tool), None)

    def end_check(self, deadline_rule: bool = False) -> list[str]:
        """What is still open at the end of a session, as short reminders. Nothing while the state is unknown.
        `deadline_rule` adds the plan's extra rule (a follow-up must be set at or before the next deadline). It is
        off by default: the Policy does not say it and the reference agent does not keep it in the refund
        templates, so with it on the reference agent is reminded (4 of 20 runs there)."""
        if self.state is None:
            return []
        out = []
        for duty in self.duties.values():
            if duty["status"] not in _OPEN:
                continue
            if duty["kind"] == "session" and duty["session"] == self.session:
                out.append(f"{duty['duty']} (Policy: \"{duty['source']}\")")
            elif duty["kind"] == "timer" and duty["due_at"] and _time(duty["due_at"]) <= _time(self.now):
                out.append(f"{duty['duty']} It was due {duty['due_at']} ({duty['basis']}). (Policy: \"{duty['source']}\")")
        names = self.graph.get("followups")
        if names and self.state in names["while_states"] and not self.followups:
            out.append(f"You are waiting on this case but no follow-up is pending. (Policy: \"{names['source']}\")")
        elif deadline_rule and names and self.state in names["while_states"]:
            deadline = self.next_deadline()
            if deadline and not any(_time(f["due_at"]) and _time(f["due_at"]) <= _time(deadline)
                                    for f in self.followups.values()):
                out.append(f"A deadline falls at {deadline} and no follow-up is set at or before it. "
                           f"(Policy: \"{names['source']}\")")
        return out

    def next_deadline(self):
        ahead = [d["due_at"] for d in self.open_duties() if d["due_at"] and d["status"] == "pending"]
        return min(ahead, default=None)

    def snapshot(self) -> dict:
        noun = self.graph["object"]["label"]
        return {
            "object": noun,
            "id": self.object_id,
            "state": self.graph["states"].get(self.state),
            "state_since": self.state_since,
            "last_confirmed_at": self.state_seen and self.state_seen[0],
            "duties": [{k: d[k] for k in ("duty", "status", "due_at", "source")} for d in self.open_duties()],
            "not_allowed": self.blocked(),
            "next_deadline": self.next_deadline(),
            "pending_followups": [{"task_id": k, "due_at": v["due_at"]} for k, v in self.followups.items()],
            "unrecognised_results": [{"t": u["t"], "tool": u["tool"]} for u in self.unmapped],
        }

    def status_note(self) -> str:
        """The short text shown to the agent when it wakes."""
        lines = ["Case graph (kept by the program from your own tool results; the Policy is authoritative)."]
        if self.state is None and not self.duties and not self.followups:
            return lines[0] + " No tool result about this case has been seen yet."
        view = self.snapshot()
        if self.state is not None:
            lines.append(f"State of the {view['object']} {view['id'] or ''}: {view['state']} "
                         f"(since {view['state_since']}, last confirmed {view['last_confirmed_at']}; "
                         "read again before acting on it).")
        if view["duties"]:
            lines.append("Open duties:")
            for duty in self.open_duties():
                when = ""
                if duty["due_at"]:
                    word = "DUE since" if duty["status"] == "due" else "due"
                    when = f" [{word} {duty['due_at']}" + (f" = {duty['basis']}" if "basis" in duty else "") + "]"
                lines.append(f"- {duty['duty']}{when} (Policy: \"{duty['source']}\")")
        if view["not_allowed"]:
            lines.append("Not allowed now:")
            grouped = {}
            for row in view["not_allowed"]:
                grouped.setdefault(row["why"], []).append(row["tool"])
            lines += [f"- {', '.join(tools)}: {why}" for why, tools in grouped.items()]
        lines.append(f"Next deadline ahead: {view['next_deadline'] or 'none known'}.")
        pending = ", ".join(f"{f['task_id']} at {f['due_at']}" for f in view["pending_followups"])
        lines.append(f"Pending follow-ups: {pending or 'none'}.")
        if self.unmapped:
            lines.append("Results the graph did not recognise (judge these yourself): "
                         + ", ".join(f"{u['tool']} at {u['t']}" for u in self.unmapped))
        return "\n".join(lines)
