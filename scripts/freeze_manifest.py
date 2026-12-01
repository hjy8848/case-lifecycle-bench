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

from case_lifecycle_bench import model_agent, single_session_run  # noqa: E402
from case_lifecycle_bench.case_ledger import LedgerConfig, SCOREKEEPER_PROMPT, ledger_policy, ledger_tool_schemas  # noqa: E402
from case_lifecycle_bench.industries.servicing.kit import P7_SEEDS, UNCHANGED_SEEDS  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402

TEST_SEEDS = list(range(300, 310))


def sha(obj) -> str:
    data = obj if isinstance(obj, bytes) else (obj if isinstance(obj, str) else json.dumps(obj, sort_keys=True, ensure_ascii=False)).encode()
    return hashlib.sha256(data).hexdigest()


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def files_hash(pattern) -> str:
    h = hashlib.sha256()
    for path in sorted(ROOT.glob(pattern)):
        h.update(path.relative_to(ROOT).as_posix().encode())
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
    prompts = {
        "ledger_policy": {g: {"text_sha256": sha(ledger_policy(cfg)), "words": len(ledger_policy(cfg).split())}
                          for g, cfg in (("E2", LedgerConfig.todo()), ("E3", LedgerConfig.full()),
                                         ("A1", LedgerConfig.no_keep()), ("A2", LedgerConfig.no_earn()))},
        "ledger_tools_sha256": sha(ledger_tool_schemas()),
        "scorekeeper_prompt_sha256": sha(SCOREKEEPER_PROMPT),
        "customer_simulator_source_sha256": sha(inspect.getsource(model_agent._customer_reply)),
        "after_contact_message_sha256": sha(model_agent.AFTER_CONTACT_MESSAGE),
        "retail_policy_sha256": sha(model_agent.POLICY),
        "single_session_setting_sha256": sha(single_session_run._SETTING),
    }
    manifest = {
        "freeze": "benchmark and Case Ledger, 12/6 plan, frozen early on 12/2",
        "commit": git("rev-parse", "HEAD"),
        "tree_clean": True,
        "code": {
            "package_tree": git("rev-parse", "HEAD:case_lifecycle_bench"),
            "case_ledger_sha256": files_hash("case_lifecycle_bench/case_ledger/*.py"),
            "scoring_sha256": files_hash("case_lifecycle_bench/**/*.py"),
        },
        "questions": {
            "templates": len(templates),
            "test_instances": len(all_cases),
            "test_seeds": "300-309 per template, plus P7 seeds 390-391 where the template carries rule P7, plus unchanged-review seeds 392-393 for insurance-damage-revision and credit-quote-change",
            "all_cases_sha256": sha(all_cases),
            "per_template": templates,
        },
        "prompts": prompts,
        "run_setup": {
            "agent_model": "dashscope/qwen3.7-plus via the lab LiteLLM gateway",
            "customer_simulator_model": "dashscope/qwen3.7-plus via the lab LiteLLM gateway (the one used on the development seeds)",
            "temperature": 0,
            "max_tokens": 768,
            "thinking": "disabled (chat_template_kwargs enable_thinking=false)",
            "groups": ["E0", "E1", "E2", "E3", "A1", "A2", "E4"],
            "wake_modes": ["poll", "push"],
            "runs_per_instance": 3,
            "ablation_subset": "per template the lowest test seed of each terminal outcome (A1, A2)",
            "e4": "single session, T3 (cancel-partial-success) only",
            "second_model": "to be chosen by the lead; runs E0, E2, E3 only; recorded in a later manifest entry",
            "model_version_note": "the gateway serves the model under this alias; it does not report a provider snapshot",
        },
    }
    print(json.dumps(manifest, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
