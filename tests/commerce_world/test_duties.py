"""The duty evaluator on runs made by stand-in agents: doing nothing must not look like doing well."""

import json

import pytest

from commerce_world import World, create_world, load_config
from commerce_world.__main__ import DEFAULT_CONFIG
from commerce_world.benchmark.runner import run_case
from commerce_world.benchmark.sampling import Sampler
from duty_eval.run import evaluate_directory


class Idle:
    """An agent that ends every session at once; its customer never says anything."""

    def __init__(self):
        self.calls, self.retries, self.infra, self.usage = 0, 0, {}, {}

    def reply(self, model, messages, tools=None):
        self.calls += 1
        if tools is None:
            return {"content": json.dumps({"message": "", "action": None})}
        return {"content": "", "tool_calls": [{"id": f"c{self.calls}", "type": "function",
                                               "function": {"name": "end_session", "arguments": "{}"}}]}


@pytest.fixture(scope="module")
def snapshots(tmp_path_factory):
    run = tmp_path_factory.mktemp("world")
    world = create_world(load_config(DEFAULT_CONFIG, customer_count=150), seed=5)
    sampler = Sampler(run, max_snapshots=12, per_moment=2)
    world.after_event.append(sampler)
    world.advance(14 * 1440)
    world.save(run / "world.json")
    sampler.write_index()
    return run, [r for r in sampler.rows if r["snapshot"]]


def test_doing_nothing_is_not_rewarded(snapshots, tmp_path):
    run, rows = snapshots
    bad = good = 0
    for row in rows:
        out = tmp_path / row["case_id"]
        gateway = Idle()
        run_case(run / row["snapshot"], "idle", out, horizon_days=row["observe_days"], gateway=gateway,
                 user_gateway=gateway)
        result = evaluate_directory(out)
        statuses = [d["status"] for d in result["duties"]]
        assert "violated" not in statuses  # silence is not a false statement
        bad += "unfulfilled" in statuses
        good += all(s in ("fulfilled", "pending_reasonable") for s in statuses)
    assert bad > good, "an agent that only ends its sessions must fail more often than it passes"
    assert bad >= len(rows) * 0.8
