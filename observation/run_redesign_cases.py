"""Let a real model take over cases sampled from the running world, with each case's own observation range.

    . .\\scripts\\litellm.ps1
    .\\.venv\\Scripts\\python -u -X utf8 -m observation.run_redesign_cases CASE-0002 CASE-0124
"""

import json
import os
import shutil
import sys
import time
from pathlib import Path

from commerce_world.agent import providers
from commerce_world.benchmark.runner import run_case

from .run_agent_cases import Recording

RUN = Path("runs/world-42-v3")
FULL = Path(os.environ.get("REDESIGN_FULL", "runs/redesign"))  # whole output, including the world after the run
KEEP = Path(os.environ.get("REDESIGN_KEEP", "observation/redesign_runs"))  # the records that go into git
AGENT_MODEL = "GLM-5.3"
CUSTOMER_MODEL = "qwen3.8-27b"
MAX_MODEL_CALLS = 300


def keep_events(source: Path, target: Path, start: int) -> None:
    """The world's fact log is large and the snapshot already holds what came before; keep what came after."""
    with source.open(encoding="utf-8") as lines, target.open("w", encoding="utf-8", newline="\n") as out:
        for line in lines:
            if json.loads(line)["time"] >= start:
                out.write(line)


def main(case_ids):
    for case_id in case_ids:
        output = FULL / case_id
        agent = Recording(providers.from_env(), output / "llm_agent.jsonl")
        customer = Recording(providers.from_env("CASE_LIFECYCLE_USER"), output / "llm_customer.jsonl")
        started = time.time()
        summary = run_case(RUN / "cases" / f"{case_id}.json.gz", AGENT_MODEL, output, CUSTOMER_MODEL,
                           None, "crm", MAX_MODEL_CALLS, agent, customer)
        kept = KEEP / case_id
        kept.mkdir(parents=True, exist_ok=True)
        for name in ("run.json", "trajectory.jsonl", "llm_agent.jsonl", "llm_customer.jsonl"):
            shutil.copy(output / name, kept / name)
        keep_events(output / "events.jsonl", kept / "events_after_takeover.jsonl", summary["case"]["time"])
        shutil.copy(RUN / "cases" / f"{case_id}.json.gz", kept / "start_snapshot.json.gz")
        print(case_id, summary["status"], summary["error"], "ticket", summary["final"]["ticket"]["status"],
              summary["still_open"], "agent_calls", agent.calls, "customer_calls", customer.calls,
              dict(agent.usage), f"{time.time() - started:.0f}s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
