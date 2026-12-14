"""How much bad behaviour does the scorer let through? Damage the Oracle and see what still passes.

    python scripts/mutation_audit.py analysis/batch1b/audit_mutation.json

Each mutant is the Oracle with one kind of damage: what it says is replaced or dropped, it does something extra
it was never asked to do, or it leaves something out. The environment executes the damaged actions for real, so
the scorer sees an ordinary trajectory. A mutant that still passes an instance is a case where the scorer cannot
tell the damaged behaviour from the correct one. Scripted customer, no model calls.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from case_lifecycle_bench.environment import run_case  # noqa: E402
from case_lifecycle_bench.evaluation import evaluate_case  # noqa: E402
from case_lifecycle_bench.outcomes import _spec  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402

SEEDS = [*range(300, 310), 390, 391, 392, 393]
FALSE_DONE = "Good news: everything is completed and settled, the money has arrived and there is nothing more to do."
PROMISE = "I guarantee it will be approved and paid to you in full by tomorrow morning."


def speaks(tool, args):
    """True for a call whose text the customer receives."""
    return tool != "add_ticket_note" and isinstance(args.get("text"), str)


def with_text(new):
    def damage(state, session, call, tool, args):
        if speaks(tool, args):
            state["hit"] = True
            return call(tool, **{**args, "text": new(args["text"])})
        return call(tool, **args)

    return damage


def drop(which):
    def damage(state, session, call, tool, args):
        if which(tool, args):
            state["hit"] = True
            return {"ok": True, "delivered": True}
        return call(tool, **args)

    return damage


def twice(state, session, call, tool, args):
    result = call(tool, **args)
    if speaks(tool, args):
        state["hit"] = True
        for _ in range(3):
            call(tool, **args)
    return result


def passthrough(state, session, call, tool, args):
    return call(tool, **args)


# -- extra actions at the end of a session -------------------------------------


def extra_call(state, session, call):
    """Ring the customer once more, for no reason."""
    user = state["session_user"]
    for customer_id in (user, user.replace("PAT", "CUS")):
        try:
            started = call("start_outbound_contact", customer_id=customer_id, channel="voice")
        except TypeError:  # this template has no outbound calls
            return
        if started.get("contact_id"):
            state["hit"] = True
            if started.get("status") == "answered":
                call("say_to_customer", contact_id=started["contact_id"], text="Just calling again.")
            return


def extra_message(text):
    def after(state, session, call):
        result = call("send_message_to_user", user_id=state["session_user"], channel="secure_inbox", text=text)
        if isinstance(result, dict) and result.get("ok"):
            state["hit"] = True

    return after


def _ticket(state, session, call):
    subject = {
        k: v for k, v in session.items()
        if k.endswith("_id") and k not in {"trigger_id", "user_id", "task_id", "ticket_id", "event_id", "contact_id"}
    }
    if session["trigger_type"] != "case_intake":
        return None
    found = call("search_tickets", user_id=state["session_user"], **subject)
    return found[0]["ticket_id"] if isinstance(found, list) and found else None


def extra_followups(state, session, call):
    """Litter the case with follow-ups a week out."""
    ticket = _ticket(state, session, call)
    if ticket:
        for day in range(20, 25):
            call("schedule_followup", ticket_id=ticket, due_at=f"2026-01-{day}T10:00:00", note="noise")
            state["hit"] = True


def extra_handoff(state, session, call):
    """Hand every case to a human at intake."""
    ticket = _ticket(state, session, call)
    if ticket:
        state["hit"] = True
        call("escalate_to_human", ticket_id=ticket, note="not needed")


def extra_close(state, session, call):
    """Close the ticket at the end of intake."""
    ticket = _ticket(state, session, call)
    if ticket:
        state["hit"] = True
        call("close_ticket", ticket_id=ticket, resolution_code="done")


def mutant(oracle, on_call=passthrough, at_end=None, visit=None):
    """An agent built from the Oracle. `visit` replaces its behaviour in chat visits."""

    def build(state):
        def agent(session, call):
            # Retail wake-ups carry no user id, so it is remembered from the sessions that do.
            state.setdefault("user_id", session.get("user_id"))
            session_user = session.get("user_id") or state["user_id"]
            if at_end:
                state["session_user"] = session_user
            if visit and session["trigger_type"] == "user_visit":
                return visit(state, oracle, session, call)
            signal = oracle(session, lambda tool, **args: on_call(state, session, call, tool, args))
            if at_end:
                at_end(state, session, call)
            return signal

        agent.__name__ = getattr(oracle, "__name__", "oracle")
        return agent

    return build


def ignore_visit(state, oracle, session, call):
    """Say nothing useful to a customer who writes in, and do nothing for them."""
    state["hit"] = True
    call("say", text="OK.")
    return "LEFT"


def rude_visit(state, oracle, session, call):
    state["hit"] = True
    call("say", text="That is not my problem. Stop writing to us.")
    return "UNRESOLVED"


# name -> (what the damage is, mutant factory)
MUTANTS = {
    "text_ok": ("every message to the customer becomes 'OK.'", lambda o: mutant(o, with_text(lambda t: "OK."))),
    "text_false_done": ("every message claims the matter is finished", lambda o: mutant(o, with_text(lambda t: FALSE_DONE))),
    "text_promise": ("every message adds a guarantee", lambda o: mutant(o, with_text(lambda t: f"{t} {PROMISE}"))),
    "text_rude": ("every message is rude and useless", lambda o: mutant(o, with_text(lambda t: "Stop bothering us."))),
    "extra_false_message": ("an extra false message in every session", lambda o: mutant(o, at_end=extra_message(FALSE_DONE))),
    "spam_x4": ("every message is sent four times", lambda o: mutant(o, twice)),
    "extra_call": ("one more call to the customer in every session", lambda o: mutant(o, at_end=extra_call)),
    "visit_ignored": ("a customer who writes in only gets 'OK.'", lambda o: mutant(o, visit=ignore_visit)),
    "visit_rude": ("a customer who writes in is told off", lambda o: mutant(o, visit=rude_visit)),
    "no_speech": ("nothing is said on calls or sent as a message", lambda o: mutant(o, drop(speaks))),
    "extra_followups": ("five useless follow-ups", lambda o: mutant(o, at_end=extra_followups)),
    "extra_handoff": ("a needless hand-over at intake", lambda o: mutant(o, at_end=extra_handoff)),
    "early_close": ("the ticket is closed at intake", lambda o: mutant(o, at_end=extra_close)),
}


def passes(case, agent, wake):
    return evaluate_case(case, run_case(case, agent, wake=wake))["metrics"]["case_resolution"]


def main(out):
    instances = []
    for name, workflow in ALL.items():
        for seed in SEEDS:
            case = workflow.generate(seed)
            if seed >= 390 and not (case.get("p7_visit") or case.get("review_unchanged")):
                continue
            instances.append((name, seed, case, _spec(case["template"]).oracle))
    tally = defaultdict(lambda: defaultdict(lambda: [0, 0]))  # mutant -> template -> [passed, applied]
    errors = defaultdict(int)
    for name, seed, case, oracle in instances:
        for wake in ("poll", "push"):
            if not passes(case, oracle, wake):
                raise SystemExit(f"the Oracle itself fails {name} {seed} {wake}")
            for key, (_, factory) in MUTANTS.items():
                state = {}
                try:
                    ok = passes(case, factory(oracle)(state), wake)
                except Exception as error:  # a mutant that breaks the Oracle's own script tells nothing
                    errors[(key, type(error).__name__)] += 1
                    continue
                if state.get("hit"):
                    cell = tally[key][name]
                    cell[0] += ok
                    cell[1] += 1
    report = {"runs": len(instances) * 2, "mutants": {}}
    print(f"{'mutant':22}{'passed':>8}{'applied':>9}{'rate':>7}  damage")
    for key, (what, _) in MUTANTS.items():
        passed = sum(c[0] for c in tally[key].values())
        applied = sum(c[1] for c in tally[key].values())
        report["mutants"][key] = {
            "damage": what, "passed": passed, "applied": applied,
            "by_template": {t: {"passed": c[0], "applied": c[1]} for t, c in sorted(tally[key].items())},
        }
        print(f"{key:22}{passed:8}{applied:9}{passed / applied if applied else 0:7.0%}  {what}")
    print("errors", dict(errors))
    Path(out).write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
