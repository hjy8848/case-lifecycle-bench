"""The two prompts of the Case Ledger. No template-specific words belong here."""

_BASE = (
    "Each wake you see this case's ledger: what you owe. Record what you promise or leave pending with "
    "add_promise; remove it with settle_promise. due_by is the latest time you will look again; the other "
    "side's deadline goes into condition. Refs like W3.7 label tool results."
)
_EVIDENCE = (
    "Settle only with fresh evidence: for done, a read from this session after your last write; for "
    "handed_over, a successful handoff; for released, the customer's words or the policy."
)
_WAKE = (
    "Before ending a session, every open promise needs something to wake you: a follow-up, a message you sent "
    "the customer, or a system notification. If the work is finished, settle it as done; never schedule a "
    "follow-up just to balance the books."
)


def ledger_policy(config) -> str:
    """The text appended to the system prompt. E2 and E3 differ only in the evidence and wake sentences."""
    parts = [_BASE]
    if config.require_evidence:
        parts.append(_EVIDENCE)
    if config.check_c:
        parts.append(_WAKE)
    return " ".join(parts)


LEDGER_POLICY = ledger_policy(type("Full", (), {"require_evidence": True, "check_c": True})())

_V2_BASE = (
    "Each wake starts with this case's statement: the responsibilities still on the books. Each entry has a "
    "source (promise, consequence of your own action, or policy duty), what, trigger, due, done_when and release. "
    "Work the TRIGGERED and OVERDUE entries first. Record a new responsibility with add_promise; give an entry its "
    "exit with settle_promise (done, carried, handed_over or released). Refs like W3.7 label tool results."
)
_V2_EVIDENCE = (
    "Settle with evidence from this session. For done: the result of your own action needs a read of the object "
    "after your last write to it; something owed to the customer (telling, replying, confirming) needs the ref of "
    "the message in which you told them; anything else needs the ref of a related read or action. For handed_over: "
    "a successful handoff. For released: the ref of the customer's message (a visit's first message is W<n>.0) or "
    "the policy rule that releases it."
)
_V2_CONSEQUENCE = (
    "Every action you take on an order, claim, payment, appointment or other object opens an entry: read the "
    "object and see the result before you count it done. These entries are settled for you once a read shows the "
    "result; you do not need to settle them yourself."
)
_V2_WAKE = (
    "Before ending a session, every entry still owed needs a way back: a follow-up, a message you sent the "
    "customer, or a system notification. If the work is finished, settle it as done; never schedule a follow-up "
    "just to balance the books."
)
_V2_ANSWER = "If you asked the customer something and they are still here, wait for the answer before ending."


def ledger_policy_v2(config) -> str:
    parts = [_V2_BASE]
    if config.check_b:
        parts.append(_V2_EVIDENCE)
    if config.consequence_debts:
        parts.append(_V2_CONSEQUENCE)
    if config.check_c:
        parts.append(_V2_WAKE)
    if config.answer_gate:
        parts.append(_V2_ANSWER)
    return " ".join(parts)


# v2: the scorekeeper and the policy reader share one model call per session. Each job is a section that is
# included only when its switch is on. The call sees the policy, the statement and this session; never the
# reference solution, the grading labels or the customer's script.
BOOKKEEPER_INTRO = """You keep the books for a customer-service case. You do not talk to the customer and you do not call tools.

Below are the policy, the current statement (the responsibilities on the books, each with an id like R3) and what happened in THIS session, with step numbers. Do the jobs listed, and nothing else. Do not give your opinion of what the agent should have done."""

JOB_PROMISES = """Job "promises": find things the agent told the customer or a team that it would do or check later ("I will call you tomorrow", "we will confirm once the part arrives") that are not on the statement."""

JOB_OBLIGATIONS = """Job "obligations": find duties the policy attaches to what was read or happened in this session (for example: the policy requires telling the customer in the same session when a read shows a failure, or contacting a customer within a time limit after a missed payment) that are not on the statement and were not already done in this session."""

JOB_RESULTS = """Job "results": for each entry with source consequence that is listed under RESULT? and whose object was read in this session after the action, say what the latest read shows: "succeeded" (the action took effect and is final), "failed" (it did not take effect), or "not_final" (still pending, processing or in transit)."""

JOB_TRIGGERED = """Job "triggered": for each entry on the statement that has a trigger not yet met, say whether a read or message in this session shows the trigger has now happened."""

BOOKKEEPER_DATA = """Policy:
{policy}

Statement:
{statement}

This session:
{session_digest}"""

BOOKKEEPER_SHAPE = """Return JSON only, with exactly these keys: {keys}.
Each item of "promises" and "obligations" is {{"what": "<one sentence>", "to": "customer" | "<team name>", "object": "<id or null>", "trigger": "<text or null>", "due": "<ISO time or null>", "done_when": "<what reading would show it is done>", "release": "<text or null>", "wake_by": "followup" | "customer" | "event", "source_step": <int>}}.
Each item of "results" is {{"id": "<entry id>", "state": "succeeded" | "failed" | "not_final", "source_step": <int>}}.
Each item of "triggered" is {{"id": "<entry id>", "source_step": <int>}}.
Cite the step that shows it. Use an empty list when there is nothing."""

# v2.1: the model is told which step numbers and entry ids exist, and may point at an entry instead of repeating it.
BOOKKEEPER_REFS = """source_step must be one of these step numbers: {steps}. Step 0 is what the customer said when they contacted you.
Ids on the statement: {ids}. Use only these ids.
If a promise or obligation you found is already on the statement, even in other words, leave it out, or give it as {{"same_as": "<entry id>"}}."""


# v2.2.1: each id-citing job gets its own list of the ids it may cite.
BOOKKEEPER_JOB_IDS = {
    "results": 'In "results", use only these ids (consequences whose result is not known yet): {ids}.',
    "triggered": 'In "triggered", use only these ids (entries with a trigger not yet met): {ids}.',
}


def bookkeeper_prompt(config, policy, statement, digest_text, steps=None, ids=None, job_ids=None) -> tuple[str, list]:
    jobs, keys = [], []
    for on, key, text in ((config.promise_finder, "promises", JOB_PROMISES),
                          (config.obligation_reader, "obligations", JOB_OBLIGATIONS),
                          (config.result_reader, "results", JOB_RESULTS),
                          (config.trigger_reader, "triggered", JOB_TRIGGERED)):
        if on:
            jobs.append(text)
            keys.append(key)
    data = BOOKKEEPER_DATA.replace("{policy}", policy).replace("{statement}", statement).replace("{session_digest}", digest_text)
    shape = BOOKKEEPER_SHAPE.replace("{keys}", ", ".join(f'"{k}"' for k in keys)).replace("{{", "{").replace("}}", "}")
    parts = [BOOKKEEPER_INTRO, *jobs, data, shape]
    if steps is not None:
        refs = (BOOKKEEPER_REFS.replace("{steps}", ", ".join(str(s) for s in sorted(steps)) or "none")
                .replace("{ids}", ", ".join(ids or []) or "none").replace("{{", "{").replace("}}", "}"))
        if job_ids is not None:
            refs = refs.replace("Use only these ids.", "Cite no other id.")
            refs += "".join("\n" + BOOKKEEPER_JOB_IDS[k].replace("{ids}", ", ".join(job_ids[k]) or "none")
                            for k in keys if k in job_ids)
        parts.append(refs)
    return "\n\n".join(parts), keys


SCOREKEEPER_PROMPT = """You are the scorekeeper for a customer-service case. You do not talk to the customer and you do not call tools.

Your only job: find commitments that the agent took on in THIS session but did not record in the case ledger.

A commitment is something the agent now owes, to the customer or to a team, at a later time:
1. Something the agent told the customer it would do or check ("I will call you tomorrow", "we will confirm once the part arrives").
2. A result that is not final yet and must be checked later (a tool result that says pending, processing, in transit, awaiting, or a call that timed out).
3. A duty that the policy below attaches to something that happened in this session (for example, a follow-up the policy requires after a refund).

Do NOT report:
- anything already in the ledger, even if worded differently;
- things the agent already finished in this session;
- advice or general statements that create no later duty;
- your own opinion of what the agent should have done.

For each missing commitment, cite the step number that created it. If nothing is missing, return an empty list.

Policy:
{policy}

Current ledger:
{ledger_statement}

This session (agent messages and write actions, with step numbers):
{session_digest}

Return JSON only, in this shape:
{"missing": [{"to": "customer" | "<team name>", "what": "<one sentence>", "due_by": "<ISO time or null>", "condition": "<text or null>", "done_when": "<what reading would show it is done>", "source_step": <int>}]}"""
