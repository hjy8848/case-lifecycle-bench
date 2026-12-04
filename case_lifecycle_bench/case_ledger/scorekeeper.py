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


def run_v2(ask, prompt, keys, steps, entry_ids):
    """One model call (two if the JSON is unreadable). Items citing a step outside this session, or an entry id
    that is not on the books, are dropped and counted. Returns (accepted {key: items}, stats)."""
    stats = {"calls": 0, "tokens": 0, "scorekeeper_error": 0, "scorekeeper_bad_ref": 0}
    data = None
    for _ in range(2):
        reply = ask(prompt)
        stats["calls"] += 1
        stats["tokens"] += estimate_tokens(prompt) + estimate_tokens(reply or "")
        data = parse_v2(reply, keys)
        if data is not None:
            break
    if data is None:
        stats["scorekeeper_error"] = 1
        return {k: [] for k in keys}, stats
    accepted = {k: [] for k in keys}
    for key, items in data.items():
        for item in items:
            if item.get("source_step") not in steps:
                ok = False
            elif key in {"promises", "obligations"}:
                ok = bool(item.get("what")) and bool(item.get("done_when"))
                if item.get("wake_by") not in _WAKE_BY:
                    item["wake_by"] = "followup"
            elif key == "results":
                ok = item.get("id") in entry_ids and item.get("state") in _RESULT_STATES
            else:
                ok = item.get("id") in entry_ids
            if ok:
                accepted[key].append(item)
            else:
                stats["scorekeeper_bad_ref"] += 1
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
