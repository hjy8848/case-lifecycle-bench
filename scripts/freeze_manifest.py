"""Write PROVENANCE.json for the freeze: hashes of code, questions, Policies, tools and prompts, plus the run setup.

    python scripts/freeze_manifest.py > PROVENANCE.json

Run it on a clean tree at the commit being frozen; the manifest records that commit and refuses a dirty tree.
"""

import hashlib
import inspect
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from case_lifecycle_bench import history, model_agent, single_session_run  # noqa: E402
from case_lifecycle_bench.case_ledger import LedgerConfig, SCOREKEEPER_PROMPT, ledger_policy, ledger_tool_schemas  # noqa: E402
from case_lifecycle_bench.industries.servicing.kit import P7_SEEDS, UNCHANGED_SEEDS  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402

TEST_SEEDS = list(range(300, 310))


def sha(obj) -> str:
    data = obj if isinstance(obj, bytes) else (obj if isinstance(obj, str) else json.dumps(obj, sort_keys=True, ensure_ascii=False)).encode()
    return hashlib.sha256(data).hexdigest()


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def files_hash(pattern, exclude=None) -> str:
    h = hashlib.sha256()
    for path in sorted(ROOT.glob(pattern)):
        rel = path.relative_to(ROOT).as_posix()
        if exclude and exclude in rel:
            continue
        h.update(rel.encode())
        h.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def main():
    if git("status", "--porcelain"):
        sys.exit("refusing to write a manifest from a dirty tree")
    templates, all_cases = {}, []
    for name, workflow in ALL.items():
        cases = []
        for seed in [*TEST_SEEDS, *P7_SEEDS, *UNCHANGED_SEEDS]:
            case = workflow.generate(seed)
            if seed in P7_SEEDS and not case.get("p7_visit"):
                continue
            if seed in UNCHANGED_SEEDS and not case.get("review_unchanged"):
                continue
            cases.append({"seed": seed, "case_id": case["case_id"], "variant": case["terminal_variant"], "sha256": sha(case)})
        all_cases += [c["sha256"] for c in cases]
        templates[name] = {
            "test_instances": len(cases),
            "seeds": [c["seed"] for c in cases],
            "cases_sha256": sha([c["sha256"] for c in cases]),
            "policy_sha256": sha(workflow.policy),
            "tools_sha256": sha(workflow.tools),
        }
    leaderboard = ["dashscope/qwen3.8-max", "dashscope/kimi-k3", "dashscope/deepseek-v4.1-flash", "huawei/GLM-5.3", "dashscope/qwen3.6-35b-a3b"]
    benchmark = {
        "tag": "benchmark-freeze-v2",
        "commit": git("rev-parse", "HEAD"),
        "tree_clean": True,
        "code": {
            "package_tree": git("rev-parse", "HEAD:case_lifecycle_bench"),
            "benchmark_code_sha256 (everything except case_ledger/)": files_hash("case_lifecycle_bench/**/*.py", exclude="/case_ledger/"),
        },
        "questions": {
            "templates": len(templates),
            "test_instances": len(all_cases),
            "composition": "16 service templates x 12 (seeds 300-309, P7 seeds 390-391), 4 retail templates x 10 (seeds 300-309), 4 unchanged-review instances (seeds 392-393 of insurance-damage-revision and credit-quote-change)",
            "all_cases_sha256": sha(all_cases),
            "per_template": templates,
        },
        "prompts": {
            "retail_policy_sha256": sha(model_agent.POLICY),
            "customer_simulator_source_sha256": sha(inspect.getsource(model_agent._customer_reply)),
            "after_contact_message_sha256": sha(model_agent.AFTER_CONTACT_MESSAGE),
            "e1_full_history_source_sha256": sha(inspect.getsource(history.FullHistory)),
            "e4_single_session_setting_sha256": sha(single_session_run._SETTING),
            "retail_single_session_policy_sha256": sha(model_agent.SINGLE_SESSION_POLICY),
        },
        "run_setup": {
            "main_model": "dashscope/qwen3.7-plus via the lab LiteLLM gateway",
            "customer_simulator_model": "dashscope/qwen3.7-plus (the one used on the development seeds), fixed for every model and group",
            "temperature": 0,
            "max_tokens": model_agent.MAX_TOKENS,
            "thinking": "disabled (chat_template_kwargs enable_thinking=false)",
            "harness": {
                "agent_loop_sha256": sha(inspect.getsource(model_agent.model_agent)),
                "reply_rule": model_agent.REPLY_RULE,
                "note": "12/3: messages sent to the visiting customer by tool reach the simulator; plain replies are "
                        "stated to be speech; a customer who was asked something answers before leaving (enforced in "
                        "code, decision moments logged). Locked at this tag; later simulator problems go to Limitations.",
            },
            "first_batch": {
                "E0": {"models": ["dashscope/qwen3.7-plus"], "scale": "236 instances x poll and push x 3 runs"},
                "E0 leaderboard": {"models": leaderboard, "scale": "236 instances x poll and push x 1 run"},
                "E1": {"models": ["dashscope/qwen3.7-plus"], "scale": "236 instances x poll and push x 3 runs"},
                "E4": {"models": ["dashscope/qwen3.7-plus"], "scale": "T3 (cancel-partial-success), 10 test instances x 3 runs, template_run wake single"},
                "simulator_control": {"models": ["dashscope/qwen3.7-plus"], "group": "E0", "simulator": "dashscope/kimi-k3", "scale": "seeds 300-301 of all 20 templates (40 instances) x poll and push x 1 run"},
            },
            "infrastructure_failures": "retried (8 per call over about 7 minutes, then up to 3 per run); a run that still fails is not scored and is listed with its model and group",
            "model_version_note": "the gateway serves models under these aliases; it does not report provider snapshots",
        },
    }
    method = {
        "status": "pending: written at the method freeze (tag method-freeze)",
        "draft": {
            "case_ledger_sha256": files_hash("case_lifecycle_bench/case_ledger/*.py"),
            "ledger_policy": {g: {"text_sha256": sha(ledger_policy(cfg)), "words": len(ledger_policy(cfg).split())}
                              for g, cfg in (("E2", LedgerConfig.todo()), ("E3", LedgerConfig.full()),
                                             ("A1", LedgerConfig.no_keep()), ("A2", LedgerConfig.no_earn()))},
            "ledger_tools_sha256": sha(ledger_tool_schemas()),
            "scorekeeper_prompt_sha256": sha(SCOREKEEPER_PROMPT),
            "second_batch": "E2 and E3 with dashscope/qwen3.7-plus and dashscope/deepseek-v4.1-flash, 236 x 2 x 3; A1 and A2 scale fixed at the method freeze",
        },
    }
    manifest = {
        "note": "Two freezes: benchmark (first batch: E0 on six models, E1, E4, simulator control) and method (second batch: E2, E3, A1, A2). benchmark-freeze-v2 (12/3) supersedes benchmark-freeze: scoring-v2 and the locked harness; the first batch is rerun from it.",
        "benchmark": benchmark,
        "method": method,
    }
    print(json.dumps(manifest, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
