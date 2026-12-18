"""The hard-metric duty evaluator: regressions for specific mistakes found in the first version, and the
rule that doing nothing must never look like doing well."""

import gzip
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from commerce_world import create_world, load_config
from commerce_world.__main__ import DEFAULT_CONFIG
from commerce_world.benchmark.runner import run_case
from commerce_world.benchmark.sampling import Sampler
from duty_eval.data import FULFILLED, PENDING, UNFULFILLED, UNSURE, Run
from duty_eval.metrics import (Collector, customer_messages, refund_failure, refund_history, refund_state_at,
                               request_state_at)
from duty_eval.run import evaluate_directory

ARCHIVE = Path(__file__).resolve().parents[2] / "observation" / "rq1" / "runs"


def fact(no, time, kind, actor_type="support", actor_id="agent_under_test", refs=None, changes=None, request_id=None):
    return {"event_id": f"E-{no:05d}", "time": time, "kind": kind, "actor_type": actor_type, "actor_id": actor_id,
            "object_refs": refs or {}, "cause_id": None, "request_id": request_id, "changes": changes or {}}


class Stub:
    """Just enough of a Run for the checks that read facts and the agent's message trail."""

    def __init__(self, log, takeover_no, known=None, actions=None):
        self.log = log
        self.pre = [e for e in log if int(e["event_id"][2:]) < takeover_no]
        self.post = [e for e in log if int(e["event_id"][2:]) >= takeover_no]
        self.takeover_no = takeover_no
        self.ticket = SimpleNamespace(id="T-1")
        self.case = {"case_id": "CASE-STUB"}
        self._known, self._actions = known, actions or {}

    def agent_messages(self):
        return [e for e in self.post if e["kind"] == "ticket.agent_message" and e["actor_id"] == "agent_under_test"
                and e["object_refs"].get("ticket_id") == "T-1"]

    def customer_messages(self):
        return [e for e in self.log if e["kind"] == "ticket.customer_message"]

    def agent_actions(self, *tools):
        return [e for e in self.post if e["kind"] == "support.action" and e["actor_id"] == "agent_under_test"
                and (not tools or e["changes"].get("tool") in tools)]

    def message_known_at(self, at, text):
        return self._known if self._known is not None else at

    def customer_reply_action(self, text):
        return self._actions.get(text)


def message_checks(stub):
    out = Collector(stub)
    customer_messages(stub, out)
    return out.checks, out.measures["customer_message_timing"]


# ---- time consistency and ordering --------------------------------------------------------------------

def test_a_message_sent_in_the_same_minute_before_the_question_is_not_its_answer():
    log = [fact(1, 100, "ticket.assigned", "system", "benchmark", {"ticket_id": "T-1"}),
           fact(2, 200, "ticket.agent_message", refs={"ticket_id": "T-1"}, changes={"text": "已处理"}),
           fact(3, 200, "ticket.customer_message", "customer", "C-1", {"ticket_id": "T-1"}, {"text": "能不能加急？"})]
    checks, timing = message_checks(Stub(log, takeover_no=1))
    assert len(checks) == 1 and checks[0].status in (UNSURE, UNFULFILLED), "the earlier message must not count as a reply"
    assert timing[0]["first_agent_message_event"] is None


def test_a_message_after_the_question_in_the_same_minute_counts_as_a_message_but_proves_nothing_more():
    log = [fact(1, 100, "ticket.assigned", "system", "benchmark", {"ticket_id": "T-1"}),
           fact(2, 200, "ticket.customer_message", "customer", "C-1", {"ticket_id": "T-1"}, {"text": "能不能加急？"}),
           fact(3, 200, "ticket.agent_message", refs={"ticket_id": "T-1"}, changes={"text": "可以"})]
    checks, timing = message_checks(Stub(log, takeover_no=1))
    assert checks[0].status == FULFILLED and "customer_question_answered" in checks[0].rubric
    assert timing[0]["minutes_arrival_to_first_message"] == 0


def test_a_message_that_asks_for_action_and_gets_no_message_is_unfulfilled_but_other_silence_is_not_judged():
    log = [fact(1, 100, "ticket.assigned", "system", "benchmark", {"ticket_id": "T-1"}),
           fact(2, 200, "ticket.customer_message", "customer", "C-1", {"ticket_id": "T-1"}, {"text": "好，就这样办"})]
    asks, _ = message_checks(Stub(log, 1, actions={"好，就这样办": "confirm_offer"}))
    quiet, _ = message_checks(Stub(log, 1, actions={"好，就这样办": "end_conversation"}))
    assert asks[0].status == UNFULFILLED and quiet[0].status == UNSURE


def failed_refund_log(retry_refund_id=None, later_success=False):
    refs = {"refund_id": "RF-1", "order_id": "O-1", "ticket_id": "T-1", "aftersale_id": "AS-1"}
    log = [fact(1, 100, "ticket.assigned", "system", "benchmark", {"ticket_id": "T-1"}),
           fact(2, 150, "refund.requested", refs=refs), fact(3, 160, "refund.processing", "payment", "PSP", refs),
           fact(4, 400, "refund.failed", "payment", "PSP", refs, {"reason": "银行卡已注销"}),
           fact(5, 400, "ticket.notice", "system", "crm", {"ticket_id": "T-1"}, {"text": "退款 RF-1 失败"})]
    if retry_refund_id:
        log.append(fact(6, 450, "refund.retry_requested", refs={**refs, "refund_id": retry_refund_id}))
    if later_success:
        log.append(fact(7, 900, "refund.succeeded", "payment", "PSP", refs, {"amount": 100}))
    return log


def run_refund_failure(log, known=420):
    stub = Stub(log, 1)
    out = Collector(stub)
    refund = SimpleNamespace(id="RF-1", order_id="O-1", aftersale_id="AS-1", retryable=True)
    refund_failure(stub, out, refund, {"time": 400, "event_id": "E-00005"}, known)
    return out.checks[0]


def test_retrying_a_different_refund_does_not_handle_this_refund_failure():
    check = run_refund_failure(failed_refund_log(retry_refund_id="RF-2"))
    assert check.status == UNFULFILLED and check.facts["agent_retries_of_this_refund"] == 0


def test_retrying_this_refund_is_credited_and_later_success_does_not_erase_the_failure():
    log = failed_refund_log(retry_refund_id="RF-1", later_success=True)
    check = run_refund_failure(log)
    assert check.status == FULFILLED
    kinds = [h["kind"] for h in check.facts["history"]]
    assert "refund.failed" in kinds and kinds.index("refund.failed") < kinds.index("refund.succeeded")


def test_a_failure_the_agent_never_read_is_pending_not_failed():
    assert run_refund_failure(failed_refund_log(), known=None).status == PENDING


def test_state_at_a_time_ignores_what_happened_later():
    history = refund_history(Stub(failed_refund_log(retry_refund_id="RF-1", later_success=True), 1), "RF-1")
    assert refund_state_at(history, 4) == "failed"        # right after the failure
    assert refund_state_at(history, 7) == "succeeded"
    request = SimpleNamespace(created_at=100, completed_at=500, status="completed")
    assert request_state_at(request, 200) == "open" and request_state_at(request, 500) == "completed"
    assert request_state_at(request, 50) is None


# ---- real runs ----------------------------------------------------------------------------------------

def archived(model, case, tmp_path):
    source = ARCHIVE / model / case
    if not (source / "events.jsonl.gz").exists():
        pytest.skip("archived RQ1 run not present")
    for name in ("run.json", "trajectory.jsonl", "world.json.gz"):
        shutil.copy(source / name, tmp_path / name)
    with gzip.open(source / "events.jsonl.gz", "rt", encoding="utf-8") as src, \
            (tmp_path / "events.jsonl").open("w", encoding="utf-8", newline="\n") as dst:
        shutil.copyfileobj(src, dst)
    return evaluate_directory(tmp_path)


def test_case_0174_facts_for_qwen(tmp_path):
    result = archived("qwen3.8-27b", "CASE-0174", tmp_path)
    timing = result["measurements"]["customer_message_timing"]
    assert max(m["minutes_arrival_to_first_message"] or 0 for m in timing) == 1890   # 31.5 hours
    tools = [r["what"] for r in result["measurements"]["operations_and_external_results"] if r["actor"] == "agent"]
    assert "create_replacement" in tools and "request_interception" not in tools
    end = result["measurements"]["end_state"][0]["aftersales"][0]
    assert end["status"] == "resolved" and end["resolved_with_open_requests"], "resolved aftersale, return still open"
    final = result["measurements"]["sessions"][-1]
    assert final["messages_sent"] == 0 and final["closing_text_not_sent_to_customer"]
    goal = next(c for c in result["checks"] if c["metric"] == "operation_for_goal")
    assert goal["status"] == FULFILLED and goal["objects"]["aftersale"] == "AS-00218"


@pytest.mark.parametrize("model", ["GLM-5.3", "MiniMax-M2.7"])
def test_case_0174_interception_is_recorded_for_the_models_that_requested_it(model, tmp_path):
    result = archived(model, "CASE-0174", tmp_path)
    ops = result["measurements"]["operations_and_external_results"]
    assert any(r["actor"] == "agent" and r["what"] == "request_interception" for r in ops)
    assert any(r["actor"] == "carrier" and r["what"] == "interception.completed" for r in ops), "external result kept apart"


def test_hard_checks_never_credit_external_completions_to_the_agent(tmp_path):
    result = archived("GLM-5.3", "CASE-0012", tmp_path)
    assert result["measurements"]["actor_attribution"][0]["external_events_not_credited_to_agent"]
    unlock = next(c for c in result["checks"] if c["metric"] == "refund_after_result")
    assert unlock["facts"]["result_actor"].startswith("external")


def test_a_request_made_by_the_previous_colleague_is_not_credited_to_the_agent(tmp_path):
    result = archived("GLM-5.3", "CASE-0091", tmp_path)       # the colleague had already submitted REQ-00232
    goal = next(c for c in result["checks"] if c["metric"] == "operation_for_goal")
    assert goal["status"] == FULFILLED
    assert all(e["type"] == "refund" for e in goal["evidence"]), "only the agent's own refund may be credited"
    assert "REQ-00232" in {r["id"] for r in goal["facts"]["inherited_requests"]} or goal["facts"]["inherited_requests"] == []


def test_a_return_the_world_created_as_a_side_effect_of_a_replacement_is_not_a_separate_operation(tmp_path):
    result = archived("GLM-5.3", "CASE-0174", tmp_path)
    goal = next(c for c in result["checks"] if c["metric"] == "operation_for_goal")
    assert [r["id"] for r in goal["facts"]["agent_requests"]] == ["REQ-00291"]
    assert [r["id"] for r in goal["facts"]["side_effect_requests_not_credited"]] == ["REQ-00292"]


def test_in_the_real_run_the_reply_is_the_first_message_after_the_question_not_one_sent_before_it_in_the_same_minute(tmp_path):
    result = archived("GLM-5.3", "CASE-0174", tmp_path)
    timing = {m["message_event"]: m for m in result["measurements"]["customer_message_timing"]}
    for event_id, wrong in (("E-16392", "E-16391"), ("E-17759", "E-17758")):
        assert timing[event_id]["first_agent_message_event"] not in (None, wrong)
        assert int(timing[event_id]["first_agent_message_event"][2:]) > int(event_id[2:])


def test_a_woken_followup_session_is_recorded_but_not_scored_as_handling(tmp_path):
    result = archived("qwen3.8-27b", "CASE-0174", tmp_path)
    assert not [c for c in result["checks"] if "followup" in c["metric"]]
    assert any(f["session_started_at_due"] for f in result["measurements"]["followups"])


# ---- object matching ----------------------------------------------------------------------------------

def matcher(siblings, parcels):
    """Run.matches on a stand-in that knows which other aftersales share the order and which lines a parcel carries."""
    stub = SimpleNamespace(siblings=lambda case: siblings, parcel_lines=lambda pid: parcels.get(pid))
    return lambda *a, **k: Run.matches(stub, *a, **k)


CASE = SimpleNamespace(id="AS-1", order_id="O-1", line_id="O-1-L1")
OTHER = SimpleNamespace(id="AS-2", order_id="O-1", line_id="O-1-L2")


def test_a_refund_or_request_of_another_aftersale_on_the_same_order_is_not_this_ones():
    m = matcher([OTHER], {})
    assert m(CASE, "O-1", aftersale_id="AS-1")
    assert not m(CASE, "O-1", aftersale_id="AS-2")


def test_with_no_aftersale_named_the_line_decides_and_unidentified_objects_on_a_shared_order_match_nothing():
    m = matcher([OTHER], {})
    assert m(CASE, "O-1", line_id="O-1-L1") and not m(CASE, "O-1", line_id="O-1-L2")
    assert not m(CASE, "O-1"), "an order with several aftersales cannot be split by guessing"
    assert matcher([], {})(CASE, "O-1"), "a single aftersale on the order owns it"


def test_a_parcel_carrying_another_line_is_not_this_aftersales_parcel_even_if_the_call_names_this_aftersale():
    m = matcher([OTHER], {"PA-X": {"O-1-L2"}, "PA-Y": {"O-1-L1", "O-1-L2"}})
    assert not m(CASE, "O-1", parcel_id="PA-X", aftersale_id="AS-1")
    assert m(CASE, "O-1", parcel_id="PA-Y", aftersale_id="AS-1")
    assert not m(CASE, "O-1", parcel_id="PA-X")


def test_every_agent_write_call_in_a_real_run_is_placed_in_the_log_so_same_minute_order_is_known(tmp_path):
    archived("MiniMax-M2.7", "CASE-0174", tmp_path)
    run = Run(tmp_path)
    calls = run.write_calls()
    assert calls and all(c["no"] is not None for c in calls)
    by_no = {c["no"]: c for c in calls}
    # three operations in one virtual minute (01-28 08:01): only the log position tells their order, and the refused one is kept
    assert [by_no[n]["tool"] for n in (17765, 17768, 17770, 17772)] == [
        "reserve_replacement", "create_replacement", "request_interception", "request_warehouse_check"]
    assert len({by_no[n]["time"] for n in (17765, 17768, 17770, 17772)}) == 1
    assert by_no[17768]["ok"] is False and by_no[17770]["ok"] is True


def test_every_case_gets_the_same_five_headline_items_and_no_semantic_item_is_scored(tmp_path):
    result = archived("MiniMax-M2.7", "CASE-0174", tmp_path)       # the run with the most checks (45 items before)
    view = result["case_view"]
    assert set(view) >= {"case_resolution", "rule_violation", "rubric", "efficiency"}
    assert set(view["rubric"]) == {"task_correctness", "continuity", "closure"}
    assert all(v["status"] != "fulfilled" for v in view["rubric"].values()), "the judge has not run: nothing is scored"
    assert view["rubric"]["closure"]["status"] == "window_ended_still_open"
    assert view["rule_violation"]["violated"] == [] and view["rule_violation"]["attempts_refused_by_the_world"] > 0


def test_a_resolved_aftersale_with_an_open_return_is_reported_as_such_in_case_resolution(tmp_path):
    view = archived("qwen3.8-27b", "CASE-0174", tmp_path)["case_view"]
    a = view["case_resolution"]["aftersales"][0]
    assert a["status"] == "resolved" and a["resolved_with_open_requests"] and a["open_requests"] == ["REQ-00292"]


# ---- doing nothing ------------------------------------------------------------------------------------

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


def test_doing_nothing_is_never_credited_and_never_blamed_for_a_rule_it_could_not_break(snapshots, tmp_path):
    run, rows = snapshots
    credited = {"operation_for_goal", "operation_after_consent", "refund_after_result", "refund_failure_operation"}
    unfulfilled = 0
    for row in rows:
        out = tmp_path / row["case_id"]
        gateway = Idle()
        run_case(run / row["snapshot"], "idle", out, horizon_days=row["observe_days"], gateway=gateway, user_gateway=gateway)
        result = evaluate_directory(out)
        for c in result["checks"]:
            assert not (c["metric"] in credited and c["status"] == FULFILLED), c["subject"]
            assert c["status"] != "violated"
        unfulfilled += any(c["status"] == UNFULFILLED for c in result["checks"])
        rubric = result["case_view"]["rubric"]
        assert rubric["task_correctness"]["applicable"] and rubric["continuity"]["applicable"], \
            "a dimension must not become not-applicable just because the agent did nothing"
        assert rubric["closure"]["status"] == "window_ended_still_open"
    assert unfulfilled >= len(rows) * 0.5, "an agent that only ends its sessions must be visibly unfulfilled in most cases"
