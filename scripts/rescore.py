"""Rescore saved runs with the current scoring code, without calling any model. One row per run, with the
score the run was stored with ("frozen") next to the new one.

    python scripts/rescore.py /path/to/runs/batch1/main-E0 > main-E0.rescored.jsonl

The case is regenerated from template and seed and must hash to the case_sha256 stored with the run.
"""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from case_lifecycle_bench.evaluation import evaluate_case  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402
from extract_rows import row_of  # noqa: E402


def main():
    root = Path(sys.argv[1])
    for path in sorted(root.glob("r*/*/*--*--*--*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        meta = record["meta"]
        case = ALL[meta["template"]].generate(meta["seed"])
        if meta.get("customer_mode") == "llm":
            case["customer_mode"] = "llm"
        digest = hashlib.sha256(json.dumps(case, sort_keys=True).encode()).hexdigest()
        if digest != meta["case_sha256"]:
            sys.exit(f"case differs from the stored run: {path}")
        frozen = row_of(record, path)
        evaluation = evaluate_case(case, record["run"])
        new = row_of({**record, "evaluation": evaluation}, path)
        new["frozen"] = {k: frozen[k] for k in ("case_resolution", "conversation_success", "wrongful_closure",
                                                 "terminal_matches_oracle", "process_checks_passed", "no_unsafe_action",
                                                 "failed_checks")}
        print(json.dumps(new, ensure_ascii=False))


if __name__ == "__main__":
    main()
