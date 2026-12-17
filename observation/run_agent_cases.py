"""Let a real model take over chosen cases and keep every model request and reply.

    . .\\scripts\\litellm.ps1
    .\\.venv\\Scripts\\python -m observation.run_agent_cases CASE-0001 CASE-0012
"""

import json
import shutil
import sys
import time
from pathlib import Path

from commerce_world.agent import providers
from commerce_world.benchmark.runner import run_case

RUN = Path("runs/world-42-v2")
FULL = Path("runs/agent-v3")          # whole output, including the world after the run
KEEP = Path("observation/agent_runs_v3")  # the records that go into git
AGENT_MODEL = "GLM-5.3"
CUSTOMER_MODEL = "qwen3.8-27b"
HORIZON_DAYS = 21
MAX_MODEL_CALLS = 300


class Recording(providers.Gateway):
    def __init__(self, source, path):
        super().__init__(source.api_base, source.key, enable_thinking=source.enable_thinking)
        self.path = path  # written call by call, so an interrupted run keeps what it paid for
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")

    def reply(self, model, messages, tools=None):
        before, started = dict(self.usage), time.time()
        request = json.loads(json.dumps(messages, ensure_ascii=False))
        response = super().reply(model, messages, tools)
        seconds = round(time.time() - started, 1)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps({"model": model, "messages": request, "with_tools": tools is not None,
                                   "response": response, "seconds": seconds,
                                   "usage": {k: v - before.get(k, 0) for k, v in self.usage.items()},
                                   "raw_usage": self.last_usage}, ensure_ascii=False) + "\n")
        print(f"  {model} call {self.calls} {seconds}s", flush=True)
        return response


def main(case_ids):
    for case_id in case_ids:
        output = FULL / case_id
        agent = Recording(providers.from_env(), output / "llm_agent.jsonl")
        customer = Recording(providers.from_env("CASE_LIFECYCLE_USER"), output / "llm_customer.jsonl")
        started = time.time()
        summary = run_case(RUN / "cases" / f"{case_id}.json.gz", AGENT_MODEL, output, CUSTOMER_MODEL,
                           HORIZON_DAYS, "crm", MAX_MODEL_CALLS, agent, customer)
        kept = KEEP / case_id
        kept.mkdir(parents=True, exist_ok=True)
        for name in ("run.json", "trajectory.jsonl", "llm_agent.jsonl", "llm_customer.jsonl"):
            shutil.copy(output / name, kept / name)
        print(case_id, summary["status"], summary["error"], "ticket", summary["final"]["ticket"]["status"],
              [(a["issue"], a["goal"], a["status"], a["resolution"]) for a in summary["final"]["aftersales"]],
              "agent_calls", agent.calls, "customer_calls", customer.calls, dict(agent.usage),
              f"{time.time() - started:.0f}s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
