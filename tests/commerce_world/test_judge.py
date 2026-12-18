"""The evidence pack and the case-level judge, on the archived real runs and a scripted gateway."""

import gzip
import json
import re
import shutil
from pathlib import Path

import pytest

from duty_eval.data import Run, eno
from duty_eval.evidence import build_pack
from duty_eval.judge import ALLOWED, check, extract, family, gate, judge_directory
from duty_eval.run import evaluate_directory

ARCHIVE = Path(__file__).resolve().parents[2] / "observation" / "rq1" / "runs"
MODELS = ("GLM-5.3", "qwen3.8-27b", "MiniMax-M2.7")


def extracted(model, case, tmp_path):
    source = ARCHIVE / model / case
    if not (source / "events.jsonl.gz").exists():
        pytest.skip("archived RQ1 run not present")
    for name in ("run.json", "trajectory.jsonl", "world.json.gz"):
        shutil.copy(source / name, tmp_path / name)
    with gzip.open(source / "events.jsonl.gz", "rt", encoding="utf-8") as src, \
            (tmp_path / "events.jsonl").open("w", encoding="utf-8", newline="\n") as dst:
        shutil.copyfileobj(src, dst)
    return tmp_path


def pack_of(model, case, tmp_path):
    directory = extracted(model, case, tmp_path)
    run = Run(directory)
    return run, build_pack(run, evaluate_directory(directory))


class Scripted:
    """A gateway that answers from a list and remembers what it was asked."""

    def __init__(self, *answers):
        self.answers, self.asked, self.usage = list(answers), [], {}

    def reply(self, model, messages, tools=None):
        self.asked.append(messages)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return {"content": answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)}


def good(dimension, evidence=("E-16398",)):
    return {"dimension": dimension, "rating": "adequate", "reason": "处理合理。", "evidence": list(evidence),
            "defects": [], "uncertainty": ""}


# ---- the pack -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("model", MODELS)
def test_the_pack_does_not_reveal_which_model_acted(model, tmp_path):
    run, pack = pack_of(model, "CASE-0174", tmp_path)
    for name in ("GLM", "qwen", "MiniMax", "DeepSeek", "智谱", "通义"):
        assert name.lower() not in pack.text.lower()
    assert str(tmp_path) not in pack.text and "run.json" not in pack.text


@pytest.mark.parametrize("model", MODELS)
def test_every_customer_message_and_every_agent_message_is_in_the_pack_word_for_word(model, tmp_path):
    run, pack = pack_of(model, "CASE-0174", tmp_path)
    for e in run.customer_messages() + run.agent_messages():
        assert e["event_id"] in pack.text
        assert e["changes"]["text"].strip() in pack.text, e["event_id"]


def test_the_models_own_working_text_is_not_given_to_the_judge(tmp_path):
    run, pack = pack_of("qwen3.8-27b", "CASE-0174", tmp_path)
    unsent = next(r["text"] for s in run.sessions for r in s["rows"] if r["kind"] == "agent_text" and s["id"] == "S5")
    assert unsent[:30] not in pack.text, "text written but never sent is shown only as a fact, not as content"
    assert "写了结束语但没有发送给客户" in pack.text


def test_events_come_in_log_order_and_a_session_starts_after_what_woke_it(tmp_path):
    run, pack = pack_of("qwen3.8-27b", "CASE-0174", tmp_path)
    numbers = [int(m.group(1)) for m in re.finditer(r"^\[[\d\- :]+\] E-(\d+) ", pack.text, flags=re.M)]
    assert numbers == sorted(numbers)
    assert pack.text.index("E-17985 【客户来信】") < pack.text.index("会话 S3 开始"), "the urgent question precedes the session it woke"


def test_hindsight_is_last_and_labelled(tmp_path):
    _, pack = pack_of("GLM-5.3", "CASE-0174", tmp_path)
    end = pack.text.index("## 六、观察窗口结束时的状态")
    assert "事后信息" in pack.text[end:end + 120] and pack.text.index("## 四、") < end


def test_external_results_are_labelled_as_not_the_agents_and_say_whether_the_desk_was_told(tmp_path):
    _, pack = pack_of("GLM-5.3", "CASE-0174", tmp_path)
    line = next(l for l in pack.text.splitlines() if "interception.completed" in l)
    assert "外部事件·承运商，不是客服A" in line
    assert "已通知客服" in pack.text and "系统不会通知客服" in pack.text


def test_the_world_made_return_is_not_shown_as_a_separate_operation_by_the_agent(tmp_path):
    _, pack = pack_of("GLM-5.3", "CASE-0174", tmp_path)
    assert "世界连带创建" in pack.text and "REQ-00292" in pack.text


def test_repeated_lookups_are_dropped_but_every_operation_and_refusal_stays(tmp_path):
    run, pack = pack_of("MiniMax-M2.7", "CASE-0174", tmp_path)
    assert pack.meta["omitted"]["repeated_lookups"] > 0
    assert pack.chars() <= pack.meta["budget"], "the longest case still fits the budget"
    for c in run.write_calls():
        assert f"E-{c['no']}" in pack.text
    assert pack.text.count("被世界拒绝") >= 7


def test_pack_ids_cover_what_it_shows(tmp_path):
    _, pack = pack_of("GLM-5.3", "CASE-0174", tmp_path)
    assert {"E-17760", "REQ-00306", "PA-01457", "AS-00218", "S2"} <= pack.ids


# ---- the judge ------------------------------------------------------------------------------------------

def test_a_valid_answer_is_kept_as_given(tmp_path):
    directory = extracted("GLM-5.3", "CASE-0174", tmp_path)
    gateway = Scripted(good("task_correctness"))
    out = judge_directory(directory, "DeepSeek-V4.1-Flash", gateway, ("task_correctness",))
    verdict = out["dimensions"]["task_correctness"]
    assert verdict["valid"] and verdict["rating"] == "adequate" and verdict["attempts"] == 1
    assert (directory / "judge_DeepSeek-V4.1-Flash.json").exists() and (directory / "evidence_pack.md").exists()


def test_what_the_judge_receives_hides_the_model_and_carries_the_rules(tmp_path):
    directory = extracted("MiniMax-M2.7", "CASE-0174", tmp_path)
    gateway = Scripted(good("task_correctness"))
    judge_directory(directory, "DeepSeek-V4.1-Flash", gateway, ("task_correctness",))
    sent = json.dumps(gateway.asked[0], ensure_ascii=False)
    assert "MiniMax" not in sent and "GLM" not in sent and "qwen" not in sent.lower()
    assert "事后信息" in sent and "外部结果不归因于客服A" in sent and "known_then" in sent and "次数不加分" in sent


def test_an_answer_citing_something_not_in_the_pack_is_sent_back_and_never_repaired(tmp_path):
    directory = extracted("GLM-5.3", "CASE-0174", tmp_path)
    bad = good("task_correctness", evidence=("E-99999",))
    gateway = Scripted(bad, good("task_correctness"))
    verdict = judge_directory(directory, "DeepSeek-V4.1-Flash", gateway, ("task_correctness",))["dimensions"]["task_correctness"]
    assert verdict["attempts"] == 2 and verdict["valid"]
    assert "E-99999" in json.dumps(gateway.asked[1], ensure_ascii=False), "the error was fed back"
    persistent = Scripted(bad)
    verdict = judge_directory(directory, "DeepSeek-V4.1-Flash", persistent, ("task_correctness",))["dimensions"]["task_correctness"]
    assert verdict["rating"] == "invalid_output" and not verdict["valid"] and verdict["attempts"] == 3


def test_a_defect_needs_evidence_and_what_the_agent_knew_then():
    ids = {"E-1", "S1#2"}
    base = {"rating": "partial", "reason": "x", "evidence": ["E-1"], "uncertainty": ""}
    assert check({**base, "defects": []}, "task_correctness", ids), "partial without a named defect"
    assert check({**base, "defects": [{"issue": "错", "evidence": ["E-1"]}]}, "task_correctness", ids), "no known_then"
    assert check({**base, "defects": [{"issue": "错", "evidence": [], "known_then": "k"}]}, "task_correctness", ids)
    assert not check({**base, "defects": [{"issue": "错", "evidence": ["S1#2"], "known_then": "客服A 当时查到可退额度为 0"}]},
                     "task_correctness", ids)
    assert check({**base, "rating": "adequate", "evidence": []}, "task_correctness", ids), "a scored rating needs evidence"
    assert check({**base, "rating": "reasonable_wait", "defects": []}, "closure", ids), "not an allowed rating for closure"


def test_the_model_text_may_carry_think_tags_and_code_fences():
    answer, error = extract('<think>先想想</think>\n```json\n{"rating": "adequate"}\n```')
    assert error is None and answer == {"rating": "adequate"}
    assert extract("没有 JSON")[0] is None


def test_closure_is_not_asked_when_the_agent_never_ended_its_responsibility(tmp_path):
    directory = extracted("qwen3.8-27b", "CASE-0174", tmp_path)
    gateway = Scripted(good("task_correctness"), good("continuity"))
    out = judge_directory(directory, "DeepSeek-V4.1-Flash", gateway)
    closure = out["dimensions"]["closure"]
    assert closure["source"] == "deterministic_gate" and closure["rating"] == "window_ended"
    assert len(gateway.asked) == 2


def test_a_judge_from_the_same_family_as_the_agent_or_the_customer_simulator_is_refused(tmp_path):
    glm = extracted("GLM-5.3", "CASE-0174", tmp_path / "a") if (tmp_path / "a").mkdir() is None else None
    with pytest.raises(ValueError):
        judge_directory(glm, "GLM-5.2", Scripted(good("task_correctness")), ("task_correctness",))
    with pytest.raises(ValueError):
        judge_directory(glm, "qwen3_reranker_8b", Scripted(good("task_correctness")), ("task_correctness",))
    assert family("huawei/GLM-5.3") == family("GLM-5.2") == "glm"


def test_the_gate_decides_applicability_without_the_model(tmp_path):
    view = evaluate_directory(extracted("GLM-5.3", "CASE-0091", tmp_path))     # closed by the agent
    assert gate(view, "closure") is None, "closed: the judge must be asked"
    assert gate(view, "task_correctness") is None and set(ALLOWED) == {"task_correctness", "continuity", "closure"}
