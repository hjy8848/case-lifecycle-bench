"""Case Ledger v2 (design of 12/4): a book of responsibilities, wrapped around an agent.

Each entry is a responsibility in the sense of paper section 2: a source, what, a trigger, a due time, a
completion standard (done_when) and a release. Three bookkeepers fill the book, one per source:
  promise      the agent (add_promise); the scorekeeper adds what it spoke but did not record
  consequence  the journal: every write on a business object opens "see the result" (rule, no model)
  obligation   the policy reader: duties the policy attaches to what this session read or did (model)
The agent sees a statement on every wake and must balance the books before it leaves.

The model judges; the book keeps the books. It never reads the reference solution, a grading label or the
customer's script, and it has no template-specific branch. Hard rules hold only entries the agent recorded and
the consequences of its own actions: the books balance at session end (at most two refusals) and no closing while
any of those is owed. What the model bookkeepers add is advice: it is shown on the next statement and blocks
nothing, except one reminder at session end for a duty to the customer due now while they are present.
All hard refusals of one session together stop at three (v2.1, 12/7). Everything else is a reminder the agent
may override by repeating the call.
"""

from copy import deepcopy
from datetime import timedelta

from . import checks
from .config import LedgerV2Config
from .prompts import bookkeeper_prompt
from .scorekeeper import digest_v2, run_v2
from .statement import estimate_tokens
from .statement_v2 import OWED, render
from .tools import debt_object, handoff_recipient, subject_of, tool_kind, touches

MAX_END_REJECTIONS = 2
# v2.1: every hard refusal of one session together (checks A and B, the balance check, the close gate and the
# answer gate) stops at three; after that the call goes through and the refusal it would have been is logged.
MAX_REFUSALS_PER_SESSION = 3
# v2.1: hard checks hold only what the agent recorded itself and the consequences of its own actions. What the
# model bookkeepers add is shown on the next statement and never blocks, except one reminder at session end for
# a duty to the customer that is due now while the customer is still present.
HARD_BY = {"agent", "journal"}
ADVISED_BY = {"scorekeeper", "policy_reader"}
DEDUPE_OVERLAP = 0.6
CUSTOMER_LEFT = "customer_left"  # sent by the agent loop when the simulated customer ends the conversation
_WAKE_BY = {"followup", "customer", "event"}
_EXITS = {"done", "handed_over", "released", "carried"}
_PRESENT = {"user_visit", "outbound_contact"}


def _receipt(result):
    if isinstance(result, dict):
        for key, value in result.items():
            if key.endswith("_id") and isinstance(value, str):
                return value
        return next((v for v in result.values() if isinstance(v, str)), None)
    return result if isinstance(result, str) else None


class ResponsibilityBook:
    def __init__(self, config: LedgerV2Config | None = None, *, policy: str = "", ask=None, push: bool = False):
        self.config = config or LedgerV2Config.full()
        self.policy = policy
        self.ask = ask  # ask(prompt) -> text; None switches the model bookkeepers off
        self.push = push
        self.entries: dict = {}
        self.journal: list = []
        self.refs: dict = {}
        self.pending: list = []  # timed-out writes (check A)
        self.followups: dict = {}
        self.customer_texts: list = []
        self.rejections: list = []
        self.would_reject: list = []
        self.reminders: list = []
        self.statement_tokens: list = []
        self.statements: list = []  # the text shown on each wake (debugging and the funnel's "seen" step)
        self.stats = {
            "scorekeeper_calls": 0, "scorekeeper_tokens": 0, "scorekeeper_error": 0, "scorekeeper_bad_ref": 0,
            "unbalanced_at_end": 0, "implicit_ends": 0, "ledger_calls": 0, "ledger_arg_errors": 0,
            "left_with_question_open": 0, "let_through": 0, "bookkeeper_deduped": 0, "bookkeeper_same_as": 0,
            "due_now_reminders": 0,
        }
        self.let_through: list = []  # refusals past the per-session cap
        self.bad_ref_reasons: dict = {}
        self.bookkeeper_log: list = []  # raw replies and what was dropped, merged or added, per session
        self._wake_refusals: dict = {}
        self.wake = 0
        self.wake_label = "W0"
        self.now = None
        self._seq = 0
        self._next = 0
        self._end_rejects: dict = {}
        self._reminded: set = set()

    # -- entries and their lifecycle ----------------------------------------------------------

    def _life(self, entry, event, **extra):
        entry["life"].append({"wake": self.wake, "event": event, **extra})

    def _new_entry(self, source, fields, added_by, ref, status="open"):
        self._next += 1
        eid = f"R{self._next}"
        entry = {
            "id": eid, "source": source, "what": fields.get("what"), "to": fields.get("to"),
            "object": fields.get("object"), "trigger": fields.get("trigger"), "due": fields.get("due"),
            "done_when": fields.get("done_when"), "release": fields.get("release"),
            "wake_by": fields.get("wake_by") or "followup", "told_ref": fields.get("told_ref"),
            "status": status, "added_by": added_by, "created_ref": ref, "created_wake": self.wake,
            "evidence": None, "life": [],
        }
        for key in ("write_ref", "write_error", "result", "receipt", "recipient"):
            if key in fields:
                entry[key] = fields[key]
        self.entries[eid] = entry
        self._life(entry, "created", by=added_by, ref=ref)
        return entry

    def owed(self):
        return [e for e in self.entries.values() if e["status"] in OWED]

    # -- refusals and reminders -----------------------------------------------------------------

    def _reject(self, check, ref, payload, call=None):
        row = {"check": check, "ref": ref, "wake": self.wake_label, "response": payload}
        if call is not None:
            row["call"] = call
        if self.config.record_only:
            self.would_reject.append(row)
            return None
        used = self._wake_refusals.get(self.wake, 0)
        if used >= MAX_REFUSALS_PER_SESSION:
            self.let_through.append(row)
            self.stats["let_through"] += 1
            return None
        self._wake_refusals[self.wake] = used + 1
        self.rejections.append(row)
        return payload

    def _remind_once(self, key, check, ref, payload, call):
        """A soft check: the first time, the call is not run and the reminder is returned; repeating it runs it."""
        if key in self._reminded:
            return None
        self._reminded.add(key)
        row = {"check": check, "ref": ref, "wake": self.wake_label, "response": payload, "call": call}
        if self.config.record_only:
            self.would_reject.append(row)
            return None
        self.reminders.append(row)
        return payload

    # -- the wrapper ---------------------------------------------------------------------------

    def wrap(self, agent):
        def wrapped(session, call):
            self.wake += 1
            self.wake_label = f"W{self.wake}"
            if session.get("trigger_type") == "followup_due" and session.get("trigger_id") in self.followups:
                self.followups[session["trigger_id"]]["status"] = "fired"
            self.now = checks.parse_time(session.get("t"))
            wake_calls: list = []
            if session.get("message"):
                self.customer_texts.append(str(session["message"]))
                self._opening(str(session["message"]), wake_calls)
            state = {"n": 0, "scored": False, "ended": False, "asked": [],
                     "present": session.get("trigger_type") in _PRESENT}
            if self.config.record_only:
                shown = session
            else:
                bill, sections = render(self, session)
                self.statement_tokens.append(estimate_tokens(bill))
                self.statements.append({"wake": self.wake_label, "t": session.get("t"), "text": bill})
                for eid, section in sections.items():
                    self._life(self.entries[eid], "shown", section=section)
                shown = {**session, "case_ledger": bill}

            def ledger_call(tool, **args):
                if tool == CUSTOMER_LEFT:
                    state["present"] = False
                    return {"ok": True}
                state["n"] += 1
                ref = f"{self.wake_label}.{state['n']}"
                ledger_call.last_ref = ref
                return self._handle(tool, args, ref, state, wake_calls, call, session)

            ledger_call.numbered = True
            ledger_call.last_ref = None
            ledger_call.wants_customer_left = True
            try:
                outcome = agent(shown, ledger_call)
            finally:
                if not state["ended"]:
                    self._implicit_end(state, wake_calls, session)
            return outcome

        return wrapped

    # -- one call ------------------------------------------------------------------------------

    def _opening(self, text, wake_calls):
        """v2.1: what the customer said on contacting the agent is step 0 of the wake (ref W<n>.0), so the
        bookkeepers can cite it and a release can point at it."""
        self._seq += 1
        ref = f"{self.wake_label}.0"
        self.refs[ref] = {
            "ref": ref, "wake": self.wake, "seq": self._seq, "n": 0, "tool": "customer_message", "kind": "customer",
            "args": {"text": text}, "subject": None, "touches": set(), "result": None, "error": None, "direct": True,
        }
        wake_calls.append({"n": 0, "tool": "customer_message", "kind": "customer", "args": {"text": text}, "result": None})

    def _journal(self, ref, tool, kind, args, result, state):
        self._seq += 1
        error = result.get("error") if isinstance(result, dict) else None
        row = {
            "ref": ref, "wake": self.wake, "seq": self._seq, "n": state["n"], "tool": tool, "kind": kind,
            "args": deepcopy(args), "subject": subject_of(args), "touches": touches(args),
            "result": deepcopy(result), "error": error,
            "direct": kind == "message" or (kind != "blocked" and "contact_id" in args),
        }
        self.refs[ref] = row
        if kind in {"read", "write", "handoff", "message"}:
            self.journal.append(row)
        return row

    def _soft_checks(self, tool, kind, args, ref):
        cfg, target = self.config, touches(args)
        call = {"tool": tool, "args": deepcopy(args)}
        if kind == "handoff" and cfg.held_reminder:
            held = [e for e in self.entries.values() if e["status"] == "handed_over" and e.get("handoff_tool")
                    and (not e.get("object") or str(e["object"]) in target or not target)]
            if held:
                e = held[0]
                return self._remind_once(("held", e["id"]), "held", ref, {
                    "ledger_reminder": "already_handed_over",
                    "held": f"#{e['id']} {e['what']}, held by {e.get('recipient')} (receipt {e.get('receipt')}, handed over in W{e['created_wake']})",
                    "why": "This case is already held by another team. Call the tool again only if a new handoff is needed.",
                }, call)
        if kind in {"write", "handoff"} and cfg.trigger_hint:
            waiting = [e for e in self.owed() if e["source"] in {"promise", "obligation"} and e["status"] != "triggered"
                       and e.get("trigger") and e.get("object") and str(e["object"]) in target]
            for e in waiting:
                payload = self._remind_once(("trigger", e["id"]), "trigger", ref, {
                    "ledger_reminder": "trigger_not_confirmed",
                    "entry": f"#{e['id']} {e['what']}",
                    "only_after": e["trigger"],
                    "why": "The books do not show this trigger as met. If it has happened, call the tool again.",
                }, call)
                if payload is not None:
                    return payload
        return None

    def _handle(self, tool, args, ref, state, wake_calls, call, session):
        kind = tool_kind(tool)
        if kind == "ledger":
            result = self._ledger_tool(tool, args, ref, session)
            self._journal(ref, tool, kind, args, result, state)
            return result
        if kind == "control":
            result = self._end_session(state, wake_calls, session)
            self._journal(ref, tool, kind, args, result, state)
            return result
        if tool == "close_ticket" and self.config.close_gate:
            owed = [checks.promise_line(e) for e in self.owed() if e["added_by"] in HARD_BY]
            if owed:
                blocked = self._reject("close_gate", ref, {"error": "ledger_open_entries", "open": owed},
                                       {"tool": tool, "args": deepcopy(args)})
                if blocked is not None:
                    self._journal(ref, tool, "blocked", args, blocked, state)
                    wake_calls.append({"n": state["n"], "tool": tool, "kind": kind, "args": args, "result": blocked})
                    return blocked
        if kind in {"write", "handoff"} and self.config.check_a:
            refusal = checks.check_a(self.pending, self.journal, self.wake, touches(args))
            if refusal is not None:
                blocked = self._reject("A", ref, refusal, {"tool": tool, "args": deepcopy(args)})
                if blocked is not None:
                    self._journal(ref, tool, "blocked", args, blocked, state)
                    return blocked
        if kind in {"write", "handoff"}:
            reminder = self._soft_checks(tool, kind, args, ref)
            if reminder is not None:
                self._journal(ref, tool, "blocked", args, reminder, state)
                wake_calls.append({"n": state["n"], "tool": tool, "kind": "blocked", "args": args, "result": reminder})
                return reminder
        result = call(tool, **args)
        row = self._journal(ref, tool, kind, args, result, state)
        self._track_conversation(tool, kind, args, result, state)
        if kind in {"write", "handoff"} and row["error"] == "timeout":
            self.pending.append({**row, "reconciled": False})
        self._track_followup(tool, args, result)
        self._journal_debt(tool, kind, args, result, row, ref)
        wake_calls.append({"n": state["n"], "tool": tool, "kind": kind, "args": args, "result": result})
        return result

    def _track_conversation(self, tool, kind, args, result, state):
        from ..model_agent import _offers_choices, _questions

        if kind == "customer":
            self.customer_texts.append(str(args.get("text", "")))
            state["asked"] = []
        if isinstance(result, dict) and isinstance(result.get("customer_says"), str):
            self.customer_texts.append(result["customer_says"])
            state["asked"] = []
        if state["present"]:
            if kind == "message":
                state["asked"].extend(_questions(str(args.get("text", ""))))
            elif _offers_choices(tool, result):
                state["asked"].append(f"choices offered with {tool}")

    def _track_followup(self, tool, args, result):
        if tool == "schedule_followup":
            task_id = result if isinstance(result, str) else (result or {}).get("task_id") if isinstance(result, dict) else None
            if task_id and not (isinstance(result, dict) and result.get("error")):
                self.followups[task_id] = {"task_id": task_id, "due_at": args.get("due_at"), "status": "pending"}
        elif tool == "cancel_followup" and args.get("task_id") in self.followups:
            if not (isinstance(result, dict) and result.get("error")):
                self.followups[args["task_id"]]["status"] = "cancelled"

    def _journal_debt(self, tool, kind, args, result, row, ref):
        """The consequence bookkeeper: a rule, applied the moment a write or handoff returns."""
        cfg = self.config
        if kind == "write" and cfg.consequence_debts:
            obj = debt_object(tool, args)
            if obj and (row["error"] is None or row["error"] == "timeout"):
                self._new_entry("consequence", {
                    "what": f"{tool} on {obj} ({ref})", "to": "the case", "object": obj,
                    "done_when": f"a read of {obj} after {ref} shows the result",
                    "wake_by": "followup", "write_ref": ref, "write_error": row["error"],
                    "result": "unknown" if row["error"] == "timeout" else "not_seen",
                }, "journal", ref)
        if kind == "handoff" and row["error"] is None and (cfg.held_reminder or cfg.statement_sections):
            obj = debt_object(tool, args) or subject_of(args)
            entry = self._new_entry("consequence", {
                "what": f"{tool} on {obj or 'the case'}", "to": handoff_recipient(tool), "object": obj,
                "done_when": "handed over", "receipt": _receipt(result), "recipient": handoff_recipient(tool),
            }, "journal", ref, status="handed_over")
            entry["handoff_tool"] = tool
            entry["evidence"] = ref
            self._life(entry, "settled", how="handed_over", evidence=ref)

    # -- the two bookkeeping tools ----------------------------------------------------------------

    def _ledger_tool(self, tool, args, ref, session):
        self.stats["ledger_calls"] += 1
        result = self._add(args, ref) if tool == "add_promise" else self._settle(args, ref)
        if isinstance(result, dict) and result.get("error") in {"invalid_arguments", "unknown_entry"}:
            self.stats["ledger_arg_errors"] += 1
        return result

    def _add(self, args, ref):
        for field in ("what", "done_when"):
            if not isinstance(args.get(field), str) or not args[field].strip():
                return {"error": "invalid_arguments", "why": f"{field} is required."}
        wake_by = args.get("wake_by") or "followup"
        if wake_by not in _WAKE_BY:
            return {"error": "invalid_arguments", "why": "wake_by must be followup, customer or event."}
        entry = self._new_entry("promise", {**args, "wake_by": wake_by}, "agent", ref)
        return {"entry_id": entry["id"]}

    def _settle(self, args, ref):
        entry = self.entries.get(args.get("promise_id"))
        how = args.get("how")
        if entry is None:
            return {"error": "unknown_entry", "why": "No entry with that id."}
        if how not in _EXITS:
            return {"error": "invalid_arguments", "why": "how must be done, carried, handed_over or released."}
        if entry["status"] not in OWED:
            return {"error": "already_settled", "why": f"{entry['id']} is already {entry['status']}."}
        if how == "carried":
            wake_by = args.get("wake_by") or entry.get("wake_by") or "followup"
            if wake_by not in _WAKE_BY:
                return {"error": "invalid_arguments", "why": "wake_by must be followup, customer or event."}
            entry["wake_by"] = wake_by
            if entry["status"] == "open":
                entry["status"] = "carried"
            self._life(entry, "carried", by="agent")
            return {"ok": True}
        evidence = args.get("evidence")
        if self.config.check_b:
            failure = checks.check_b_v2(how, evidence, entry, self.refs, self.wake, self.customer_texts, self.policy)
            if failure is not None:
                blocked = self._reject("B", ref, failure, {"tool": "settle_promise", "args": deepcopy(args),
                                                           "entry": {k: entry[k] for k in ("id", "source", "object")}})
                if blocked is not None:
                    return blocked
        entry["status"] = how
        entry["evidence"] = evidence
        self._life(entry, "settled", how=how, evidence=evidence, by="agent")
        return {"ok": True}

    # -- the model bookkeepers ------------------------------------------------------------------

    def _run_bookkeepers(self, state, wake_calls, session):
        if state["scored"] or not (self.config.scorekeeper and self.ask):
            return
        state["scored"] = True
        statement, _ = render(self, session)
        steps = {row["n"] for row in wake_calls}
        owed = self.owed()
        owed_ids = [e["id"] for e in owed]
        job_ids = {"results": [e["id"] for e in owed if e["source"] == "consequence"],
                   "triggered": [e["id"] for e in owed if e.get("trigger") and e["status"] != "triggered"]}
        prompt, keys = bookkeeper_prompt(self.config, self.policy, statement, digest_v2(wake_calls), steps, owed_ids,
                                         job_ids)
        accepted, stats = run_v2(self.ask, prompt, keys, steps, set(owed_ids), set(self.entries),
                                 {k: set(v) for k, v in job_ids.items()})
        for key in ("calls", "tokens", "scorekeeper_error", "scorekeeper_bad_ref"):
            self.stats["scorekeeper_" + key if key in {"calls", "tokens"} else key] += stats[key]
        for reason, n in stats["reasons"].items():
            self.bad_ref_reasons[reason] = self.bad_ref_reasons.get(reason, 0) + n
        self.stats["bookkeeper_same_as"] += len(stats["same_as"])
        record = {"wake": self.wake_label, "raw": stats["raw"], "dropped": stats["dropped"], "same_as": stats["same_as"],
                  "deduped": [], "added": []}
        self.bookkeeper_log.append(record)
        step_ref = lambda item: f"{self.wake_label}.{item['source_step']}"  # noqa: E731
        for key, source, by in (("promises", "promise", "scorekeeper"), ("obligations", "obligation", "policy_reader")):
            for item in accepted.get(key, []):
                twin = self._twin(item)
                if twin is not None:
                    self.stats["bookkeeper_deduped"] += 1
                    record["deduped"].append({"key": key, "what": item.get("what"), "twin": twin})
                    continue
                entry = self._new_entry(source, item, by, step_ref(item))
                record["added"].append(entry["id"])
        for item in accepted.get("results", []):
            entry = self.entries[item["id"]]
            if entry["source"] != "consequence" or entry["status"] not in OWED:
                self.stats["scorekeeper_bad_ref"] += 1
                self.bad_ref_reasons["id_not_consequence"] = self.bad_ref_reasons.get("id_not_consequence", 0) + 1
                record["dropped"].append({"key": "results", "reason": "id_not_consequence", "item": item})
                continue
            entry["result"] = item["state"]
            self._life(entry, "result", state=item["state"], ref=step_ref(item))
            if item["state"] == "succeeded":
                entry["status"], entry["evidence"] = "done", step_ref(item)
                self._life(entry, "settled", how="done", evidence=step_ref(item), by="result_reader")
            elif item["state"] == "failed":
                entry["status"] = "triggered"
                entry["trigger"] = entry.get("trigger") or "the result showed it did not take effect"
                self._life(entry, "triggered", by="result_reader", ref=step_ref(item))
        for item in accepted.get("triggered", []):
            entry = self.entries[item["id"]]
            if entry["status"] in OWED and entry["status"] != "triggered":
                entry["status"] = "triggered"
                self._life(entry, "triggered", by="trigger_reader", ref=step_ref(item))

    def _twin(self, item):
        """v2.1 dedupe: an entry already on the books (any status) about the same object whose `what` shares at least
        60% of its content words with the new item. Returns its id, or None."""
        obj = str(item.get("object") or "").strip().upper() or None
        wanted = checks._words(item.get("what"))
        if not wanted:
            return None
        for e in self.entries.values():
            if e["source"] == "consequence":
                continue
            if (str(e.get("object") or "").strip().upper() or None) != obj:
                continue
            have = checks._words(e.get("what"))
            if have and len(wanted & have) / min(len(wanted), len(have)) >= DEDUPE_OVERLAP:
                return e["id"]
        return None

    # -- ending a session ------------------------------------------------------------------------

    def _unbalanced(self):
        from .statement_v2 import _as_promise

        promises = {e["id"]: _as_promise(e) for e in self.owed() if e["added_by"] in HARD_BY}
        return checks.unbalanced(promises, self.followups, self.refs, self.push, self.now)

    def _due_now_for_customer(self):
        """Entries the model bookkeepers added in this session that the customer is owed now: no trigger to wait
        for and no due time later than two hours from now."""
        soon = self.now + timedelta(hours=2) if self.now else None
        out = []
        for e in self.owed():
            if e["added_by"] not in ADVISED_BY or e["created_wake"] != self.wake or e.get("trigger"):
                continue
            if not checks.owed_to_customer(e):
                continue
            due = checks.parse_time(e.get("due"))
            if due is None or soon is None or due <= soon:
                out.append(e)
        return out

    def _refuse_end(self, payload):
        used = self._end_rejects.get(self.wake, 0)
        if self.config.record_only:
            self._reject("C", f"{self.wake_label}.end", payload)
            return None
        if used < MAX_END_REJECTIONS:
            self._end_rejects[self.wake] = used + 1
            return self._reject("C", f"{self.wake_label}.end", payload)
        return None

    def _end_session(self, state, wake_calls, session):
        if self.config.answer_gate and state["present"] and state["asked"]:
            refused = self._refuse_end({
                "error": "customer_waiting", "asked": state["asked"][-3:],
                "why": "You asked the customer this and they are still here. Wait for the answer before ending.",
            })
            if refused is not None:
                return refused
            self.stats["left_with_question_open"] += 1
        self._run_bookkeepers(state, wake_calls, session)
        if self.config.check_c and state["present"] and not state.get("nudged"):
            due = self._due_now_for_customer()
            if due:
                state["nudged"] = True
                self.stats["due_now_reminders"] += 1
                refused = self._refuse_end({
                    "error": "owed_to_customer_now",
                    "open": [checks.promise_line(e) for e in due],
                    "why": "The books show the customer is owed this now and they are still here. Tell them, or settle "
                           "the entry with its exit; this reminder is not repeated.",
                })
                if refused is not None:
                    return refused
        problems = self._unbalanced() if self.config.check_c else []
        if problems:
            refused = self._refuse_end({"error": "ledger_unbalanced", "open": problems})
            if refused is not None:
                return refused
            self.stats["unbalanced_at_end"] += 1
        self._carry()
        state["ended"] = True
        return {"ok": True}

    def _carry(self):
        for entry in self.owed():
            if entry["status"] == "open":
                entry["status"] = "carried"
            self._life(entry, "carried", by="session_end")

    def _implicit_end(self, state, wake_calls, session):
        """The agent stopped without calling end_session: score and count, but nothing can be sent back."""
        self.stats["implicit_ends"] += 1
        self._run_bookkeepers(state, wake_calls, session)
        if self.config.check_c and self._unbalanced():
            self.stats["unbalanced_at_end"] += 1
        self._carry()

    # -- the log ---------------------------------------------------------------------------------

    def log(self) -> dict:
        return {
            "config": self.config.name,
            "version": 2,
            "revision": getattr(self.config, "revision", "2"),
            "let_through_log": self.let_through,
            "bad_ref_reasons": self.bad_ref_reasons,
            "bookkeeper_log": self.bookkeeper_log,
            "entries": list(self.entries.values()),
            "rejections": self.rejections,
            "reminders": self.reminders,
            "would_reject": self.would_reject,
            "uncertain_left": [e["ref"] for e in self.pending if not e["reconciled"]],
            "statements": self.statements,
            "statement_tokens": self.statement_tokens,
            "statement_tokens_mean": (sum(self.statement_tokens) / len(self.statement_tokens)) if self.statement_tokens else 0,
            **self.stats,
        }
