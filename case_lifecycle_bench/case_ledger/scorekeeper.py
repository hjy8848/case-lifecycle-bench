"""The scorekeeper: one extra model call per session that notes promises the agent forgot to record."""

import json
import re

from .prompts import SCOREKEEPER_PROMPT
from .statement import estimate_tokens

_FIELDS = ("to", "what", "done_when")


def digest(calls) -> str:
    """The session as the scorekeeper sees it: agent words and write actions, with step numbers."""
    lines = []
    for row in calls:
        if row["kind"] == "message":
            text = row["args"].get("text", "")
            lines.append(f"step {row['n']}: agent said: {text}")
        elif row["kind"] in {"write", "handoff"}:
            lines.append(f"step {row['n']}: {row['tool']} {json.dumps(row['args'], ensure_ascii=False)} -> {json.dumps(row['result'], ensure_ascii=False)}")
    return "\n".join(lines) or "(nothing yet)"


def parse(text):
    """Return the list of `missing` items, or None if the text is not the expected JSON."""
    if not isinstance(text, str):
        return None
    for candidate in (text, *re.findall(r"\{.*\}", text, flags=re.S)):
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        missing = data.get("missing") if isinstance(data, dict) else None
        if isinstance(missing, list):
            return [item for item in missing if isinstance(item, dict)]
    return None


_RESULT_STATES = {"succeeded", "failed", "not_final"}
_WAKE_BY = {"followup", "customer", "event"}


def digest_v2(calls, limit=400) -> str:
    """v2: the obligations come from what the agent read, so reads and customer words are in the digest too."""
    lines = []
    for row in calls:
        result = json.dumps(row["result"], ensure_ascii=False)
        if len(result) > limit:
            result = result[:limit] + "..."
        if row["kind"] == "message":
            lines.append(f"step {row['n']}: agent said: {row['args'].get('text', '')}")
        elif row["kind"] == "customer":
            lines.append(f"step {row['n']}: customer said: {row['args'].get('text', '')}")
        elif row["kind"] in {"read", "write", "handoff"}:
            lines.append(f"step {row['n']}: {row['kind']} {row['tool']} {json.dumps(row['args'], ensure_ascii=False)} -> {result}")
    return "\n".join(lines) or "(nothing yet)"


def parse_v2(text, keys):
    """Return {key: [items]} for the expected keys, or None if the text is not the expected JSON."""
    if not isinstance(text, str):
        return None
    for candidate in (text, *re.findall(r"\{.*\}", text, flags=re.S)):
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict) and all(isinstance(data.get(k, []), list) for k in keys):
            return {k: [item for item in data.get(k, []) if isinstance(item, dict)] for k in keys}
    return None


def _step(value):
    """source_step as an int: models often write "3" or "step 3"."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    match = re.fullmatch(r"\s*(?:step\s*)?(\d+)\s*", str(value or ""), flags=re.I)
    return int(match.group(1)) if match else None


_NOT_ALLOWED = {"results": "id_not_consequence", "triggered": "id_not_triggerable"}


def _drop_reason(key, item, steps, entry_ids, known_ids, allowed=None):
    """Why an item is dropped (None if it is kept). v2.1 counts each reason apart, so bad_ref can be read.
    v2.2.1: `allowed` maps "results" / "triggered" to the only ids that job may cite."""
    if _step(item.get("source_step")) not in steps:
        return "step_invalid"
    if key in {"promises", "obligations"}:
        return None if item.get("what") and item.get("done_when") else "fields_missing"
    if allowed is not None and key in allowed:
        if item.get("id") not in allowed[key]:
            return _NOT_ALLOWED[key] if item.get("id") in known_ids else "id_unknown"
    elif item.get("id") not in entry_ids:
        return "id_not_owed" if item.get("id") in known_ids else "id_unknown"
    if key == "results" and item.get("state") not in _RESULT_STATES:
        return "state_invalid"
    return None


def run_v2(ask, prompt, keys, steps, entry_ids, known_ids=None, allowed=None):
    """One model call (two if the JSON is unreadable). Items citing a step outside this session, or an entry id
    that is not owed, are dropped and counted by reason. A promise or obligation the model marks "same_as" an entry
    already on the books is not added and not counted as an error.
    Returns (accepted {key: items}, stats); stats["raw"] holds the model's replies, stats["dropped"] each dropped item."""
    known_ids = set(known_ids or entry_ids)
    stats = {"calls": 0, "tokens": 0, "scorekeeper_error": 0, "scorekeeper_bad_ref": 0, "reasons": {},
             "same_as": [], "dropped": [], "raw": []}
    data = None
    for _ in range(2):
        reply = ask(prompt)
        stats["calls"] += 1
        stats["tokens"] += estimate_tokens(prompt) + estimate_tokens(reply or "")
        stats["raw"].append(reply)
        data = parse_v2(reply, keys)
        if data is not None:
            break
    if data is None:
        stats["scorekeeper_error"] = 1
        return {k: [] for k in keys}, stats
    accepted = {k: [] for k in keys}
    for key, items in data.items():
        for item in items:
            if key in {"promises", "obligations"} and item.get("same_as") in known_ids:
                stats["same_as"].append({"key": key, "same_as": item["same_as"], "what": item.get("what")})
                continue
            reason = _drop_reason(key, item, steps, entry_ids, known_ids, allowed)
            if reason is None:
                item["source_step"] = _step(item.get("source_step"))
                if key in {"promises", "obligations"} and item.get("wake_by") not in _WAKE_BY:
                    item["wake_by"] = "followup"
                accepted[key].append(item)
            else:
                stats["scorekeeper_bad_ref"] += 1
                stats["reasons"][reason] = stats["reasons"].get(reason, 0) + 1
                stats["dropped"].append({"key": key, "reason": reason, "item": item})
    return accepted, stats


def run(ask, policy, statement, calls, steps):
    """Call the model once (twice if the JSON is unreadable). Returns (accepted, stats).

    `ask(prompt) -> text`. `steps` is the set of step numbers of this session; items citing any other
    step are dropped and counted as scorekeeper_bad_ref.
    """
    prompt = (
        SCOREKEEPER_PROMPT.replace("{policy}", policy)
        .replace("{ledger_statement}", statement)
        .replace("{session_digest}", digest(calls))
    )
    stats = {"calls": 0, "tokens": 0, "scorekeeper_error": 0, "scorekeeper_bad_ref": 0}
    items = None
    for _ in range(2):
        reply = ask(prompt)
        stats["calls"] += 1
        stats["tokens"] += estimate_tokens(prompt) + estimate_tokens(reply or "")
        items = parse(reply)
        if items is not None:
            break
    if items is None:
        stats["scorekeeper_error"] = 1
        return [], stats
    accepted = []
    for item in items:
        if not all(item.get(field) for field in _FIELDS) or item.get("source_step") not in steps:
            stats["scorekeeper_bad_ref"] += 1
            continue
        accepted.append(item)
    return accepted, stats
