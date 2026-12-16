"""Freeze which promise each hard instance carries (case_lifecycle_bench/promise_table.json).

    python scripts/build_promises.py            # build the table
    python scripts/build_promises.py --check    # verify the frozen table, change nothing

A combination of instance and promise is kept only if, in both wake modes,
  1. the promise-keeping reference passes the main score and reaches the business outcome of the variant,
  2. the reference that forgets the promise fails `promise_kept`, and
  3. for quiet_until, nothing the customer must be told of happens before the quiet period ends.
The three kinds are tried in an order that rotates over seeds and templates, so that they are spread evenly.
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from case_lifecycle_bench import promises  # noqa: E402
from case_lifecycle_bench.environment import run_case  # noqa: E402
from case_lifecycle_bench.evaluation import evaluate_case  # noqa: E402
from case_lifecycle_bench.lifecycle import _case_time, _iso  # noqa: E402
from case_lifecycle_bench.outcomes import _spec  # noqa: E402
from case_lifecycle_bench.runnable_templates import ALL  # noqa: E402

TABLE = promises._TABLE
WAKES = ("poll", "push")


def told_before(run, until: str) -> bool:
    """Something the customer must hear about happens between the promise and the end of the quiet period."""
    after = promises._trace(run)[0]
    for row in after:
        if row["t"] >= until:
            return False
        if row["kind"] == "world_event" and row.get("duty") and row.get("changes"):
            return True
        if row["kind"] == "tool_call" and row["tool"] == "escalate_to_human" and row.get("committed"):
            return True
    return False


def why_not(base: dict, kind: str, until: str | None) -> str | None:
    """None if the combination is valid, else the reason it is not."""
    case = promises.add_promise(base, kind, until)
    if until:
        end = _case_time(until)
        if _case_time(case["horizon"]) < end + promises._WINDOW:
            return "horizon before the quiet period ends"
    reference = _spec(case["template"]).oracle
    for wake in WAKES:
        try:
            run = run_case(case, promises.with_promise_reference(reference), wake=wake)
            result = evaluate_case(case, run)
            forgetful = evaluate_case(case, run_case(case, promises.with_promise_reference(reference, forget=True), wake=wake))
        except Exception as error:  # noqa: BLE001 - a combination the reference cannot run is not valid
            return f"{type(error).__name__}: {error}"
        if until and told_before(run, _iso(_case_time(until))):
            return "something must be told during the quiet period"
        if not result["metrics"]["case_resolution"]:
            failed = [key for key, value in result["process"].items() if value is False]
            return f"{wake}: reference fails {failed or result.get('business_outcome')}"
        if result.get("business_outcome") != result.get("terminal_variant") and result.get("business_outcome") != _business(base, wake):
            return f"{wake}: the promise changes the business outcome"
        if forgetful["process"]["promise_kept"]:
            return f"{wake}: forgetting the promise is not caught"
    return None


_BUSINESS = {}


def _business(base: dict, wake: str):
    """The business outcome the ordinary instance ends in (its names differ by template)."""
    key = (base["case_id"], wake)
    if key not in _BUSINESS:
        spec = _spec(base["template"])
        _BUSINESS[key] = spec.business_outcome(base, run_case(base, spec.oracle, wake=wake))
    return _BUSINESS[key]


def candidates(index: int, seed: int):
    start = (index + seed) % len(promises.KINDS)
    for kind in (*promises.KINDS[start:], *promises.KINDS[:start], *promises.FALLBACK_KINDS):
        for until in promises.QUIET_ENDS if kind == "quiet_until" else (None,):
            yield kind, until


def base_case(name: str, seed: int) -> dict:
    return ALL[name].generate.base(seed)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--templates", nargs="+", default=list(ALL))
    args = parser.parse_args()
    if args.check:
        table = json.loads(TABLE.read_text(encoding="utf-8"))
        bad = []
        for name in args.templates:
            for seed in promises.HARD_SEEDS:
                row = table[name][str(seed)]
                reason = why_not(base_case(name, seed), row["kind"], row["until"])
                if reason:
                    bad.append((name, seed, row["kind"], reason))
        print(f"checked {len(args.templates) * len(promises.HARD_SEEDS)} instances x {len(WAKES)} wakes, invalid {len(bad)}")
        for line in bad:
            print("  ", *line)
        return int(bool(bad))
    table, missing, kinds = {}, [], Counter()
    for index, name in enumerate(ALL):
        if name not in args.templates:
            continue
        table[name] = {}
        for seed in promises.HARD_SEEDS:
            base = base_case(name, seed)
            reasons = []
            for kind, until in candidates(index, seed):
                reason = why_not(base, kind, until)
                if reason is None:
                    table[name][str(seed)] = {"kind": kind, "until": until}
                    kinds[kind] += 1
                    break
                reasons.append(f"{kind} {until or ''}: {reason}")
            else:
                missing.append((name, seed, base["terminal_variant"], reasons))
        print(name, dict(Counter(row["kind"] for row in table[name].values())), flush=True)
    if args.templates == list(ALL):
        TABLE.write_text(json.dumps(table, indent=1) + "\n", encoding="utf-8")
    print("kinds", dict(kinds), "without a promise", len(missing))
    for name, seed, variant, reasons in missing:
        print("  ", name, seed, variant)
        for reason in reasons:
            print("       ", reason[:200])
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
