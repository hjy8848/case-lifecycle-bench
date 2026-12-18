"""Run the RQ1 cases for one agent model. Resumable: a case with a run.json is skipped.

    . .\\scripts\\litellm.ps1
    .\\.venv\\Scripts\\python -u -X utf8 -m observation.rq1.run_rq1 GLM-5.3
"""

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

from commerce_world.agent import providers
from commerce_world.agent.sessions import POLICY
from commerce_world.agent.tools import SPECS
from commerce_world.benchmark.runner import run_case
from observation.run_agent_cases import Recording

SELECTION = Path("observation/rq1/selection.json")
CONFIG = Path("observation/rq1/config.json")
OUT = Path("runs/rq1")
CUSTOMER_MODEL = "qwen3.8-27b"
MAX_MODEL_CALLS = 300


def write_config(models):
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    CONFIG.write_text(json.dumps({
        "agent_models": models, "customer_model": CUSTOMER_MODEL, "memory": "crm", "max_model_calls_per_case": MAX_MODEL_CALLS,
        "temperature": 0, "max_tokens": providers.MAX_TOKENS, "enable_thinking": "gateway default (not set)",
        "gateway": "OpenAI-compatible LiteLLM gateway, reached through an SSH tunnel; key not recorded",
        "system_prompt_sha256": hashlib.sha256(POLICY.encode()).hexdigest(),
        "tool_specs_sha256": hashlib.sha256(json.dumps(SPECS, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "tool_count": len(SPECS), "code_commit": commit, "selection": str(SELECTION),
        "observation_range": "each case's own observe_days from its snapshot",
        "note": "no closed-source frontier model is reachable through this gateway; see the report"},
        ensure_ascii=False, indent=1), encoding="utf-8")


def main(model: str):
    selection = json.loads(SELECTION.read_text(encoding="utf-8"))
    write_config(["GLM-5.3", "qwen3.8-27b", "MiniMax-M2.7"])
    for case in selection["cases"]:
        output = OUT / model / case["case_id"]
        if (output / "run.json").exists():
            continue
        agent = Recording(providers.from_env(), output / "llm_agent.jsonl")
        customer = Recording(providers.from_env("CASE_LIFECYCLE_USER"), output / "llm_customer.jsonl")
        started = time.time()
        try:
            summary = run_case(case["snapshot"], model, output, CUSTOMER_MODEL, None, "crm", MAX_MODEL_CALLS,
                               agent, customer)
        except Exception as error:  # keep going; the record of what happened stays in the output folder
            output.mkdir(parents=True, exist_ok=True)
            (output / "crashed.txt").write_text(repr(error), encoding="utf-8")
            print(model, case["case_id"], "CRASHED", repr(error), flush=True)
            continue
        print(model, case["case_id"], summary["status"], summary["error"], "ticket", summary["final"]["ticket"]["status"],
              summary["still_open"], "agent_calls", agent.calls, "customer_calls", customer.calls,
              f"{time.time() - started:.0f}s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
