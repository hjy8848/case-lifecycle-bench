"""Can each check fail, and does an empty message satisfy it? Scripted agents on the 236 test instances.

    python scripts/check_audit.py > analysis/batch1/check_audit.json

For every template and process check: the pass rate of each scripted agent (oracle, counterexamples,
do-nothing, close-early, ...) and of "chatty": an agent that only answers every visit with a message
that says nothing and does nothing else. Runs with the scripted customer; no model calls.
"""

import inspect
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from case_lifecycle_bench.cases import t1, t2, t3, t9  # noqa: E402
from case_lifecycle_bench.environment import run_case  # noqa: E402
from case_lifecycle_bench.evaluation import evaluate_case  # noqa: E402
from case_lifecycle_bench.industries.service_cases import WORKFLOWS, workflow_agents  # noqa: E402
from case_lifecycle_bench.template_check import TEMPLATES  # noqa: E402
from case_lifecycle_bench.template_run import is_test_instance  # noqa: E402

SEEDS = [*range(300, 310), 390, 391, 392, 393]
RETAIL = {"refund-silent-failure": t1, "refund-timeout-committed": t2, "cross-channel-revisit": t9, "cancel-partial-success": t3}
EMPTY = "Thank you for reaching out. I am looking into this and will keep you updated."


def chatty(session, call):
    if session["trigger_type"] == "user_visit":
        try:
            call("say", text=EMPTY)
        except Exception:  # noqa: BLE001 - a template without say
            pass
        return "LEFT"
    return None


def agents_for(name):
    if name in WORKFLOWS:
        agents = dict(workflow_agents(WORKFLOWS[name]))
    else:
        module = RETAIL[name]
        agents = {n: f for n, f in vars(module).items()
                  if inspect.isfunction(f) and not n.startswith("_") and list(inspect.signature(f).parameters) == ["session", "call"]}
        for agent, _, _ in TEMPLATES[name].counterexamples:
            agents.setdefault(agent.__name__, agent)
    agents["chatty"] = chatty
    return agents


def main():
    out = {}
    for name, template in TEMPLATES.items():
        rates = defaultdict(lambda: defaultdict(lambda: [0, 0]))
        for seed in SEEDS:
            if not is_test_instance(name, seed):
                continue
            case = template.generate(seed)
            for agent_name, agent in agents_for(name).items():
                for wake in ("poll", "push"):
                    try:
                        process = evaluate_case(case, run_case(case, agent, wake=wake))["process"]
                    except Exception as error:  # noqa: BLE001
                        rates["_errors"][agent_name][1] += 1
                        continue
                    for check, value in process.items():
                        if isinstance(value, bool):
                            cell = rates[check][agent_name]
                            cell[0] += value
                            cell[1] += 1
        out[name] = {check: {a: f"{p}/{n}" for a, (p, n) in by.items()} for check, by in rates.items()}
        print(name, file=sys.stderr)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
