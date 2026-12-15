"""Run the experiment groups B0-M2 on generated instances (B7). The same runner for every group.

    python -m case_lifecycle_bench.casegraph.run --template field-service-repair --group M2 \
        --model dashscope/qwen3.7-plus --api-base http://127.0.0.1:18101/v1 --seeds 400 401 --output runs/cg-dev

Needs CASE_LIFECYCLE_API_KEY for a gateway that is not on this machine. Result files are kept per group and
reused. Test seeds are refused unless CASEGRAPH_FROZEN is set: the method is developed on 400-409 only.
Graphs are read from casegraph/graphs/<template>.yaml. NOT RUN YET: no model call has been made with this file.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path

from ..environment import run_case
from ..evaluation import evaluate_case
from ..eval_checks import benchmark_metrics
from ..model_agent import ChatGateway, _customer_reply, model_agent
from ..runnable_templates import ALL
from ..template_run import TEST_SEEDS
from . import spec
from .groups import GROUPS, configure

GRAPHS = Path(__file__).resolve().parent / "graphs"


def run_one(name, seed, wake, model, user_model, base, output, *, group, enable_thinking=False, llm_customer=True):
    if seed in TEST_SEEDS and not os.environ.get("CASEGRAPH_FROZEN"):
        raise ValueError(f"The method may not run on test seed {seed} before the freeze")
    workflow = ALL[name]
    graph_spec = None
    if group != "B0":
        graph_spec = spec.load(GRAPHS / f"{name}.yaml", policy=workflow.policy, tools=workflow.tools)
    setup = configure(group, workflow.policy, workflow.tools, graph_spec)
    case = workflow.generate(seed)
    if llm_customer:
        case["customer_mode"] = "llm"
    path = output / group / f"{name}--{case['terminal_variant']}--{seed}--{wake}.json"
    meta = {
        "template": name, "seed": seed, "wake": wake, "group": group, "memory": f"casegraph_{group}",
        "agent_model": model, "user_model": user_model, "temperature": 0, "enable_thinking": enable_thinking,
        "customer_mode": "llm" if llm_customer else "script",
        "tools_sha256": hashlib.sha256(json.dumps(setup.tools, sort_keys=True).encode()).hexdigest(),
        "policy_sha256": hashlib.sha256(workflow.policy.encode()).hexdigest(),
        "prompt_sha256": hashlib.sha256(setup.policy.encode()).hexdigest(),
        "graph_sha256": hashlib.sha256(json.dumps(graph_spec, sort_keys=True).encode()).hexdigest(),
        "case_sha256": hashlib.sha256(json.dumps(case, sort_keys=True).encode()).hexdigest(),
    }
    if path.exists():
        record = json.loads(path.read_text(encoding="utf-8"))
        if any(record["meta"].get(key) != value for key, value in meta.items()):
            raise ValueError(f"Existing result uses another configuration: {path.name}")
        return record
    gateway = ChatGateway(base, os.environ.get("CASE_LIFECYCLE_API_KEY"), enable_thinking=enable_thinking)
    inner = model_agent(gateway, model, user_model, case, policy=setup.policy, tools=setup.tools)
    agent = setup.wrap(inner)
    customer = None
    if llm_customer:
        def customer(visit, dialogue):
            return _customer_reply(gateway, user_model, visit, dialogue)

    run = run_case(case, agent, wake=wake, customer=customer)
    evaluation = evaluate_case(case, run)
    meta.update(model_calls=gateway.calls, model_retries=gateway.retries, infra_errors=dict(gateway.infra),
                api_base=base, invalid_arguments=inner.invalid_arguments, invalid_calls=inner.invalid_log)
    record = {"case_id": case["case_id"], "meta": meta, "observed": benchmark_metrics(case, run, evaluation),
              "evaluation": evaluation, "run": run}
    if setup.graph is not None:
        record["casegraph"] = {
            "log": getattr(agent, "log", []), "graph_events": setup.graph.log, "unmapped": setup.graph.unmapped,
            "notes": getattr(agent, "notes", []), "readings": setup.graph.readings,
            "open_at_end": setup.graph.open_duties(),
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--template", choices=ALL, required=True)
    parser.add_argument("--group", choices=GROUPS, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[400])
    parser.add_argument("--wakes", nargs="+", default=["poll"])
    parser.add_argument("--model", required=True)
    parser.add_argument("--user-model")
    parser.add_argument("--api-base", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    for seed in args.seeds:
        for wake in args.wakes:
            record = run_one(args.template, seed, wake, args.model, args.user_model or args.model, args.api_base,
                             args.output, group=args.group)
            print(args.template, args.group, seed, wake, record["evaluation"]["metrics"]["case_resolution"])


if __name__ == "__main__":
    main()
