"""Offline rehearsal of the ledger groups on the real run path, with a fake model in place of the gateway.

    python scripts/rehearse_ledger.py --output <dir> [--groups E0 E2 E3 A1 A2 A3] [--seeds 400 ... 409]

template_run.run_one runs unchanged (environment, harness, ledger, evaluation, result files); only ChatGateway is
replaced. The fake model plays the agent (random but well-formed tool calls, plus some malformed ones), the
customer simulator and the end-of-session bookkeeper (valid items, items citing bad steps or ids, and now and
then prose instead of JSON). It checks that every run finishes, that the books keep their invariants, and
reports what the ledger did per group. No numbers from it say anything about a real model.
"""

import argparse
import hashlib
import json
import random
import re
import sys
import time
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from case_lifecycle_bench import template_run  # noqa: E402
from case_lifecycle_bench.case_ledger.statement_v2 import OWED  # noqa: E402
from case_lifecycle_bench.case_ledger.tools import debt_object, tool_kind  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402

STATUSES = OWED | {"done", "handed_over", "released"}
QUESTIONS = ("Do you accept the fee?", "Which slot works for you?", "Could you confirm the account number?")


class FakeGateway:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.calls = 0
        self.retries = 0
        self.infra = Counter()
        self.ids = {}

    # -- dispatch ---------------------------------------------------------------------------

    def reply(self, model, messages, tools=None):
        self.calls += 1
        first = messages[0]["content"] if messages else ""
        if tools is None and first.startswith("Simulate one customer"):
            return {"content": self._customer(first)}
        if tools is None:
            return {"content": self._bookkeeper(first)}
        return self._agent(messages, tools)

    # -- customer ----------------------------------------------------------------------------

    def _customer(self, prompt):
        if "Answer it now" in prompt:
            return "Yes, that works for me."
        return self.rng.choice(["LEFT", "CONFIRMED", "UNRESOLVED", "Yes please.", "Tomorrow morning is fine.", "Why?"])

    # -- bookkeeper ----------------------------------------------------------------------------

    def _bookkeeper(self, prompt):
        if self.rng.random() < 0.08:
            return "I could not find anything."  # unreadable: the book retries once, then logs an error
        if "exactly these keys" not in prompt:  # the v1 scorekeeper (A3)
            steps = [int(s) for s in re.findall(r"^step (\d+):", prompt, flags=re.M)] or [1]
            return json.dumps({"missing": [{"to": "customer", "what": "Call back", "done_when": "called",
                                            "source_step": self.rng.choice(steps + [999])}
                                           for _ in range(self.rng.choice([0, 0, 1]))]})
        ids = re.findall(r"#(R\d+)", prompt)
        steps = [int(s) for s in re.findall(r"^step (\d+):", prompt, flags=re.M)] or [1]
        keys = re.search(r"exactly these keys: (.*)\.", prompt)
        keys = re.findall(r'"(\w+)"', keys.group(1)) if keys else []
        item = lambda: {"what": "Tell the customer what changed", "to": "customer", "object": None,  # noqa: E731
                        "trigger": None, "due": None, "done_when": "customer told", "release": None,
                        "wake_by": self.rng.choice(["followup", "customer", "event", "bogus"]),
                        "source_step": self.rng.choice(steps + [999])}
        out = {}
        for key in keys:
            if key in {"promises", "obligations"}:
                out[key] = [item() for _ in range(self.rng.choice([0, 0, 1, 2]))]
            elif key == "results":
                out[key] = [{"id": i, "state": self.rng.choice(["succeeded", "failed", "not_final", "maybe"]),
                             "source_step": self.rng.choice(steps)} for i in ids if self.rng.random() < .4]
            else:
                out[key] = [{"id": self.rng.choice(ids + ["R999"]), "source_step": self.rng.choice(steps)}
                            for _ in range(self.rng.choice([0, 1])) if ids]
        return json.dumps(out)

    # -- agent --------------------------------------------------------------------------------

    def _context(self, messages):
        try:
            return json.loads(messages[1]["content"])
        except (ValueError, IndexError, KeyError):
            return {}

    def _remember_ids(self, value):
        if isinstance(value, dict):
            for k, v in value.items():
                if k.endswith("_id") and isinstance(v, str):
                    self.ids.setdefault(k, set()).add(v)
                self._remember_ids(v)
        elif isinstance(value, list):
            for v in value:
                self._remember_ids(v)

    def _args(self, schema, context):
        params = schema["function"].get("parameters", {})
        props, required = params.get("properties", {}), params.get("required", [])
        names = list(required) + [n for n in props if n not in required and self.rng.random() < .3]
        t = datetime.fromisoformat(str(context.get("t", "2026-01-05T10:00:00")).replace(" ", "T"))
        args = {}
        for name in names:
            spec = props.get(name, {})
            if spec.get("enum"):
                args[name] = self.rng.choice(spec["enum"])
            elif name in {"object", "subject"}:
                known = sorted(v for k, vs in self.ids.items() if k not in {"user_id", "contact_id", "task_id"} for v in vs)
                args[name] = self.rng.choice(known) if known else "X1"
            elif name == "trigger":
                args[name] = "the other side confirms"
            elif name.endswith("_id"):
                known = [context[name]] if context.get(name) else sorted(self.ids.get(name, []))
                args[name] = self.rng.choice(known) if known else "X1"
            elif name in {"due_at", "due", "due_by"} or "time" in name:
                args[name] = (t + timedelta(hours=self.rng.choice([-2, 6, 24, 72]))).isoformat()
            elif spec.get("type") in {"integer", "number"}:
                args[name] = self.rng.choice([1, 30, 100])
            elif spec.get("type") == "boolean":
                args[name] = self.rng.random() < .5
            else:
                args[name] = "ok"
        return args

    def _call(self, name, args):
        return {"content": None, "tool_calls": [{"id": f"c{self.calls}", "type": "function",
                                                 "function": {"name": name, "arguments": json.dumps(args)}}]}

    def _agent(self, messages, tools):
        context = self._context(messages)
        self._remember_ids(context)
        for m in messages[2:]:
            if m.get("role") == "tool":
                try:
                    self._remember_ids(json.loads(re.sub(r"^\[ref [^\]]+\] ", "", m["content"])))
                except ValueError:
                    pass
        by_name = {t["function"]["name"]: t for t in tools}
        last = messages[-1]
        last_text = last.get("content") or ""
        turns = sum(1 for m in messages if m["role"] == "assistant")
        if "customer_waiting" in last_text:
            return {"content": "Please tell me when you are ready."}
        if "ledger_unbalanced" in last_text and "schedule_followup" in by_name and self.rng.random() < .7:
            return self._call("schedule_followup", self._args(by_name["schedule_followup"], context))
        if "ledger_reminder" in last_text and self.rng.random() < .5:
            previous = next((m for m in reversed(messages) if m.get("tool_calls")), None)
            if previous:
                f = previous["tool_calls"][-1]["function"]
                return self._call(f["name"], json.loads(f["arguments"]))
        if turns >= self.rng.choice([4, 6, 9, 14]):
            if "end_session" in by_name and self.rng.random() < .8:
                return self._call("end_session", {})
            return {"content": None}
        roll = self.rng.random()
        if roll < .07:
            return {"content": self.rng.choice(QUESTIONS)}
        if roll < .10:
            return {"content": None, "tool_calls": [{"id": f"c{self.calls}", "type": "function",
                                                     "function": {"name": "issue_refund", "arguments": "{not json"}}]}
        if roll < .22 and "add_promise" in by_name:
            return self._call("add_promise", self._args(by_name["add_promise"], context))
        if roll < .32 and "settle_promise" in by_name:
            ids = re.findall(r"#?((?:R|P)\d+)", json.dumps(context.get("case_ledger", "")))
            args = self._args(by_name["settle_promise"], context)
            args["promise_id"] = self.rng.choice(ids) if ids else "R1"
            refs = re.findall(r"\[ref (W\d+\.\d+)\]", "".join(m.get("content") or "" for m in messages if m.get("role") == "tool"))
            args["evidence"] = self.rng.choice(refs) if refs else "W1.1"
            return self._call("settle_promise", args)
        name = self.rng.choice([n for n in by_name if n not in {"add_promise", "settle_promise"}])
        return self._call(name, self._args(by_name[name], context))


def check_record(record, group):
    """Invariants of one result file. Returns a list of problems."""
    problems = []
    led = record.get("ledger")
    if group in {"E0", "E1"}:
        return ["ledger log present"] if led else []
    if led is None:
        return ["no ledger log"]
    if group == "A3":
        return [] if "promises" in led else ["A3 log is not v1"]
    if led.get("version") != 2:
        problems.append("not a v2 log")
    for e in led["entries"]:
        if not e["life"] or e["life"][0]["event"] != "created":
            problems.append(f"{e['id']} life does not start with created")
        if e["status"] not in STATUSES:
            problems.append(f"{e['id']} bad status {e['status']}")
        if e["source"] == "consequence" and e["status"] != "handed_over" and e.get("write_ref") is None:
            problems.append(f"{e['id']} consequence without a write")
        if e["source"] not in {"promise", "consequence", "obligation"}:
            problems.append(f"{e['id']} bad source")
        settled = [x for x in e["life"] if x["event"] == "settled"]
        if len(settled) > 1:
            problems.append(f"{e['id']} settled twice")
    trajectory = record["run"]["trajectory"]
    writes = [s for s in trajectory if s.get("kind") == "tool_call" and tool_kind(s["tool"]) == "write"
              and debt_object(s["tool"], s.get("args") or {})
              and not (isinstance(s.get("result"), dict) and s["result"].get("error") not in (None, "timeout"))]
    debts = [e for e in led["entries"] if e["source"] == "consequence" and e.get("write_ref")]
    if group in {"E3", "A1"} and len(debts) != len(writes):
        problems.append(f"{len(writes)} object writes but {len(debts)} consequence entries")
    if group in {"E2", "A2"} and debts:
        problems.append("consequence entries with consequence_debts off")
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--groups", nargs="+", default=["E0", "E2", "E3", "A1", "A2", "A3"])
    parser.add_argument("--seeds", nargs="+", type=int, default=list(range(400, 410)))
    parser.add_argument("--wakes", nargs="+", default=["poll", "push"])
    args = parser.parse_args()

    def fake(base, key, enable_thinking=None):
        return FakeGateway(fake.seed)

    template_run.ChatGateway = fake
    failures, stats = [], defaultdict(Counter)
    tokens = defaultdict(list)
    started = time.time()
    for group in args.groups:
        out = args.output / group
        out.mkdir(parents=True, exist_ok=True)
        for name in sorted(ALL):
            for seed in args.seeds:
                for wake in args.wakes:
                    fake.seed = int(hashlib.sha256(f"{group}{name}{seed}{wake}".encode()).hexdigest()[:8], 16)
                    try:
                        record = template_run.run_one(name, seed, wake, "fake-agent", "fake-user", "http://fake",
                                                      out, enable_thinking=False, llm_customer=False, group=group)
                    except Exception as error:  # noqa: BLE001
                        failures.append({"group": group, "template": name, "seed": seed, "wake": wake,
                                         "error": f"{type(error).__name__}: {error}", "trace": traceback.format_exc()[-1500:]})
                        continue
                    s = stats[group]
                    s["runs"] += 1
                    for p in check_record(record, group):
                        failures.append({"group": group, "template": name, "seed": seed, "wake": wake, "error": p})
                    s["turn_limit_hits"] += record["meta"].get("turn_limit_hits", 0)
                    s["sessions"] += sum(1 for x in record["run"]["trajectory"] if x.get("kind") == "session_start")
                    led = record.get("ledger") or {}
                    for k in ("unbalanced_at_end", "implicit_ends", "scorekeeper_calls", "scorekeeper_error",
                              "scorekeeper_bad_ref", "ledger_calls", "ledger_arg_errors", "left_with_question_open"):
                        s[k] += led.get(k, 0)
                    for r in led.get("rejections", []):
                        s[f"refused:{r['check']}"] += 1
                    for r in led.get("reminders", []):
                        s[f"reminded:{r['check']}"] += 1
                    for e in led.get("entries", []):
                        s[f"entries:{e['source']}"] += 1
                        s[f"status:{e['status']}"] += 1
                    tokens[group] += led.get("statement_tokens", [])
    report = {"seconds": round(time.time() - started), "failures": len(failures), "by_group": {}}
    for group, s in stats.items():
        t = tokens[group]
        report["by_group"][group] = {**dict(sorted(s.items())), "statement_tokens_mean": round(sum(t) / len(t)) if t else 0,
                                     "statement_tokens_max": max(t) if t else 0}
    (args.output / "failures.json").write_text(json.dumps(failures, indent=1), encoding="utf-8")
    (args.output / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))
    for f in failures[:8]:
        print(f["group"], f["template"], f["seed"], f["wake"], f["error"])
        if "trace" in f:
            print(f["trace"])


if __name__ == "__main__":
    main()
