"""Case Ledger v2: the statement the agent sees first on every wake. Only what is still on the books.

Sections, most urgent first: TRIGGERED (its trigger has happened: act now), OVERDUE (its due time has passed),
RESULT? (an action whose result has not been seen), OPEN (trigger not met, not due yet) and HELD (handed over;
who holds it and the receipt). Above the cap only TRIGGERED and OVERDUE are kept.
"""

from .checks import parse_time
from .statement import _wake_note, estimate_tokens

OWED = {"open", "triggered", "carried"}
SECTIONS = ("TRIGGERED", "OVERDUE", "RESULT?", "OPEN", "HELD")


def section_of(entry, now):
    if entry["status"] == "handed_over":
        return "HELD"
    if entry["status"] not in OWED:
        return None
    if entry["status"] == "triggered":
        return "TRIGGERED"
    due = parse_time(entry.get("due"))
    if due is not None and now is not None and now >= due:
        return "OVERDUE"
    if entry["source"] == "consequence":
        return "RESULT?"
    return "OPEN"


def _line(entry, book, now, full=True):
    head = f"#{entry['id']} [{entry['source']}] {entry['what']}"
    if entry["status"] == "handed_over":
        bits = [head, f"held by: {entry.get('recipient') or 'the receiving team'}"]
        if entry.get("receipt"):
            bits.append(f"receipt: {entry['receipt']}")
        return " | ".join(bits)
    bits = [head, f"done when: {entry['done_when']}"]
    if entry.get("trigger"):
        bits.append(("trigger met: " if entry["status"] == "triggered" else "only after: ") + entry["trigger"])
    if entry.get("due"):
        due = parse_time(entry["due"])
        if due is not None and now is not None and now >= due:
            hours = int((now - due).total_seconds() // 3600)
            bits.append(f"OVERDUE since {entry['due']} ({hours // 24}d {hours % 24}h)")
        else:
            bits.append(f"due: {entry['due']}")
    if full and entry.get("release"):
        bits.append(f"release: {entry['release']}")
    if entry.get("object"):
        bits.append(f"about: {entry['object']}")
    if entry.get("result") == "unknown" and book.config.show_uncertain:
        bits.append(f"result unknown ({entry.get('write_error')}): read {entry.get('object') or 'the object'} before writing to it again")
    elif entry.get("result") == "not_final":
        bits.append("last read: not final yet")
    if full:
        bits.append(f"way back: {_wake_note(_as_promise(entry), book.followups, book.push, now)}")
    return "  " + " | ".join(bits)


def _as_promise(entry):
    """The v1 shape the shared wake helpers read."""
    return {"id": entry["id"], "what": entry["what"], "status": "open", "wake_by": entry.get("wake_by") or "followup",
            "told_ref": entry.get("told_ref"), "due_by": entry.get("due"), "created_wake": entry.get("created_wake", 0)}


def woken_by(session) -> str:
    kind = session.get("trigger_type")
    objects = [str(v) for k, v in session.items() if k.endswith("_id") and k not in _NOT_OBJECTS]
    about = f" about {', '.join(objects)}" if objects else ""
    if kind == "system_event":
        return f"a system notification{about} (read it to see what changed)"
    if kind == "followup_due":
        return f"follow-up {session.get('trigger_id')}" + (f" ({session['note']})" if session.get("note") else "")
    if kind == "user_visit":
        return "the customer contacting you"
    if kind == "outbound_contact":
        return "a call with the customer"
    if kind == "case_intake":
        return "a new case"
    return str(kind)


_NOT_OBJECTS = {"trigger_id", "user_id", "contact_id", "task_id", "event_id", "customer_id"}


def related(book, session):
    """Owed entries about an object the wake names (people, calls and tasks are not objects)."""
    values = {str(v) for k, v in session.items() if k.endswith("_id") and k not in _NOT_OBJECTS}
    return [e["id"] for e in book.entries.values() if e["status"] in OWED and e.get("object") and str(e["object"]) in values]


def render(book, session):
    """Returns (text, {entry id: section shown in})."""
    cfg = book.config
    now = parse_time(session.get("t"))
    lines = [f"STATEMENT (wake {book.wake_label}, time {session.get('t', 'unknown')})"]
    shown = {}
    if cfg.check_b and session.get("message"):
        # v2.1: the customer's opening words have a ref, so they can release an entry or show it was told.
        lines.append(f"The customer's first message on this wake is ref {book.wake_label}.0.")
    if not cfg.statement_sections:
        owed = [e for e in book.entries.values() if e["status"] in OWED]
        lines.append("Your list:" if owed else "Your list: empty")
        for e in owed:
            lines.append(_line(e, book, now))
            shown[e["id"]] = "LIST"
        settled = [e for e in book.entries.values() if e["status"] not in OWED]
        if settled:
            lines.append("Settled: " + "; ".join(f"{e['id']} ({e['status']})" for e in settled))
        return "\n".join(lines), shown
    lines.append(f"Woken by: {woken_by(session)}")
    near = related(book, session)
    if near:
        lines.append("Entries about this: " + ", ".join(f"#{i}" for i in near))
    groups = {name: [] for name in SECTIONS}
    for e in book.entries.values():
        name = section_of(e, now)
        if name:
            groups[name].append(e)
    if not any(groups.values()):
        lines.append("Nothing on the books.")
        return "\n".join(lines), shown
    body = []
    for name in SECTIONS:
        if groups[name]:
            body.append(f"{name}:")
            for e in groups[name]:
                body.append(_line(e, book, now))
                shown[e["id"]] = name
    text = "\n".join(lines + body)
    if estimate_tokens(text) > cfg.statement_cap:
        body, shown, dropped = [], {}, 0
        for name in SECTIONS:
            if name in {"TRIGGERED", "OVERDUE"} and groups[name]:
                body.append(f"{name}:")
                for e in groups[name]:
                    body.append(_line(e, book, now, full=False))
                    shown[e["id"]] = name
            else:
                dropped += len(groups[name])
        if dropped:
            body.append(f"({dropped} more entries not shown: not triggered and not overdue)")
        text = "\n".join(lines + body)
    return text, shown
