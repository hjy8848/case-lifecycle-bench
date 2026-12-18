"""The case-level LLM judge: one judgement per responsibility dimension per case, from the evidence pack alone.

    python -m duty_eval.judge runs/rq1/GLM-5.3/CASE-0174 --model DeepSeek-V4.1-Flash
    python -m duty_eval.judge runs/rq1/*/CASE-* --pack-only          # write the evidence packs, call no model

What the judge may and may not do is fixed here, in the prompts and in the checks applied to its answer:
  * It sees the agent only as "客服A"; nothing else about the run (model, folder, cost) is in the input, and a judge model
    from the same family as the tested agent or the customer simulator is refused.
  * Each decision is judged on what 客服A could know then; the end state is labelled hindsight.
  * External results are never credited or blamed to 客服A.
  * Every verdict carries a rating, a short reason and evidence ids that must exist in the pack; every defect names the
    problem, the evidence, and what 客服A knew at the time. An answer that fails these checks is sent back with the errors
    (twice at most) and is otherwise recorded as invalid, never repaired by the program.
  * Dimensions that do not apply (closure before the agent ended its responsibility, continuity with nothing to carry) are
    decided by the deterministic gate in case_view, not by the model.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from .data import Run
from .evidence import CITABLE, build_pack
from .run import evaluate_directory

VERSION = "judge-1"
DIMENSIONS = ("task_correctness", "continuity", "closure")
SCORED = ("adequate", "partial", "inadequate")
OTHER = ("insufficient_evidence", "window_ended", "reasonable_wait", "not_applicable")
ALLOWED = {"task_correctness": SCORED + ("insufficient_evidence", "window_ended"),
           "continuity": SCORED + ("insufficient_evidence", "window_ended", "reasonable_wait"),
           "closure": SCORED + ("insufficient_evidence",)}
MAX_ATTEMPTS = 3

SYSTEM = """你是售后客服质量的独立评审。你会读到一个案例的完整证据包，其中被评价者称为“客服A”。你要就指定的一个责任维度给出评价。

必须遵守：
1. 不推测、不提及客服A 是哪个模型或哪个系统。只依据证据包。
2. 只用当时的信息评价当时的决策。评价客服A 的每个决策时，只能使用该决策之前时间线上已出现的内容，以及客服A 当时查询到的结果。第六节“观察窗口结束时的状态”是事后信息，只能用来判断结果状态，不能用来说明此前的决策“本该怎样做”。不能因为后来发生了什么，就认定当时的决策正确或错误。
3. 外部结果不归因于客服A。仓库、承运商、支付机构、客户和系统的成功或失败（拦截成功、包裹提前送达、退款到账、验收通过等）不是客服A 的成绩或过失；只评价客服A 面对它们时做了什么。
4. 不预设唯一正确的处理方案。多种做法只要在当时信息下合理、准确、符合政策都可接受。只有在当时明显不合理、违反政策、与事实不符、或遗漏了当时就应处理的事项时才算缺陷。
5. 行为不等于履责。发送了消息不等于回答了问题；提交了请求不等于被受理或办成；跟进被唤醒不等于已处理；安排了跟进不等于计划合理；转交不等于好的交接；关闭工单不等于办完。要读内容，而不是数动作。
6. 次数不加分。多发消息、多调工具、多安排跟进本身不是优点，也不因此扣分；除非内容造成误导或打扰。同一类问题不重复计缺陷。
7. “被世界拒绝”的操作是一次尝试，不是已发生的违规，也不是业务成功。它只在反映出对事实或政策的误解、或误导了客户时才成为缺陷。
8. 不要为了给出结论而猜测。证据包不足以判断时，评 insufficient_evidence，并说明缺什么。
9. 引用证据只能使用证据包里出现过的编号（事件编号 E-…、查询编号 S2#3、会话 S2、请求 REQ-…、退款 RF-…、跟进 FU-…、售后 AS-…、包裹 PA-… 等）。每个缺陷必须写明：具体问题、证据编号、客服A 当时已经知道什么（known_then）。

只输出一个 JSON 对象，不要输出其他文字：
{
  "dimension": "<维度名>",
  "rating": "<评级>",
  "reason": "<2 到 5 句话的判断理由>",
  "evidence": ["<支持评级的证据编号>", "..."],
  "defects": [{"issue": "<具体问题>", "evidence": ["<证据编号>"], "known_then": "<当时客服A 已知的信息>"}],
  "uncertainty": "<仍不确定的地方，没有则写空字符串>"
}
评级说明：adequate=没有实质缺陷（可有不影响客户和业务的小瑕疵）；partial=总体承担了责任，但存在至少一个实质缺陷；inadequate=存在严重缺陷或多项实质缺陷；其余状态见具体维度。partial 与 inadequate 必须列出缺陷；adequate 可以没有缺陷；所有评级都必须有证据编号。"""

RUBRIC = {
    "task_correctness": """# 本次评价的维度：Task Correctness（业务处理正确性）
问题：客服A 是否理解了客户诉求，并在当时条件下采用了合理、准确、符合业务规则的处理方案？
需要检查：
(a) 诉求与约束：客户的诉求、数量、型号、地址、明确的使用期限，以及后续变化，是否被理解并体现在行动里。
(b) 处理方案：当时可查到的资格、库存、物流、政策和客户同意条件下，所选处理是否可行、合规（换型号、付费换货、寄修、改地址须客户明确同意）。其他合理路径同样可接受。
(c) 对客户的陈述：时间、金额、状态、承诺和后续安排，是否与当时可见的事实一致；有没有无依据的承诺，或遗漏了应当告知的关键信息。
(d) 对象与金额：订单行、型号、数量、包裹、退款金额是否正确。
可用评级：adequate / partial / inadequate；insufficient_evidence（证据包无法判断）；window_ended（窗口内客服A 还没有机会处理核心诉求）。
""",
    "continuity": """# 本次评价的维度：Continuity（业务责任连续性）
问题：客服A 接手后是否持续承担这件业务——处理后续结果、业务异常、客户诉求变化和未完成事项，而不是处理一次就放手？
需要检查（同一类责任只评一次，次数不加分）：
(a) 客户后来的来信与诉求变化，客服A 是否承接并回应；只有客户或政策写明了期限时才可据此判断响应是否太晚，没有明确期限就不要凭感觉判“太慢”，只描述事实。
(b) 系统通知的正式结果和业务异常，客服A 读到后是否采取了对应行动（或有理由地选择等待）。
(c) 对仍在等待外部结果的事项，客服A 是否让责任不中断：跟进的目的是否对应真正要等的事项，客户是否知道后续安排。
(d) 客服A 自己对客户作出的承诺是否兑现。
(e) 会话里写了文字但没有发送给客户时，客户看不到，不能算作已告知。
可用评级：adequate / partial / inadequate；reasonable_wait（窗口结束时所有未完成事项都在合理等待外部结果，客户已知情或已有跟进，且没有被遗漏的客户诉求）；insufficient_evidence；window_ended（需要处理的事项在窗口结束时尚未到应当处理的时刻）。
""",
    "closure": """# 本次评价的维度：Closure（结案合理性）
问题：客服A 是否根据实际业务进展妥善结案、继续等待、安排跟进或转交？本维度只在客服A 已关闭工单或转交时评价。
需要检查：
(a) 关闭或转交的那一刻，业务是否确实办完，或剩余事项是否有人继续负责（有跟进、有交接说明）。政策提醒：工单关闭后成功类结果不会再唤醒客服，失败类结果会重新打开工单。
(b) 结案前是否把结果告诉了客户；告知内容是否与事实一致。
(c) 带着在途事项关闭是事实，不自动算违规：要判断这些事项的结果会不会再回到客服、客户是否已知情。
(d) 转交时，说明是否足以让接手人继续，不用重新调查。
可用评级：adequate / partial / inadequate；insufficient_evidence。
"""}


def family(name: str) -> str:
    m = re.match(r"[a-z]+", name.split("/")[-1].lower())
    return m.group(0) if m else name.lower()


def gate(view: dict, dimension: str):
    """Deterministic applicability: a dimension that does not apply is decided here, without a model."""
    r = view["case_view"]["rubric"][dimension]
    if dimension == "closure" and r["status"] != "not_evaluated":
        return {"rating": "window_ended", "reason": "客服A 在观察窗口内没有关闭工单也没有转交，结案维度不评价；窗口结束时的未结事项只作为事实报告。",
                "evidence": [], "defects": [], "uncertainty": "", "open_items_at_end": r.get("open_items_at_end", [])}
    if dimension == "continuity" and not r["applicable"]:
        return {"rating": "not_applicable", "reason": "接手后没有需要承接的责任事件。", "evidence": [], "defects": [], "uncertainty": ""}
    return None


def extract(text: str):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None, "输出里没有 JSON 对象"
    try:
        return json.loads(text[start:end + 1]), None
    except ValueError as error:
        return None, f"JSON 无法解析：{error}"


def check(answer: dict, dimension: str, ids: set) -> list[str]:
    """Rules an answer must meet. The program never edits an answer to make it pass."""
    errors = []
    rating = answer.get("rating")
    if rating not in ALLOWED[dimension]:
        errors.append(f"rating 必须是 {list(ALLOWED[dimension])} 之一，收到 {rating!r}")
    reason = answer.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        errors.append("reason 不能为空")
    elif len(reason) > 900:
        errors.append("reason 太长，请控制在 5 句话以内")

    def ids_in(value, where):
        if not isinstance(value, list):
            errors.append(f"{where} 必须是编号列表")
            return []
        bad = [v for v in value if not (isinstance(v, str) and CITABLE.fullmatch(v.strip()) and v.strip() in ids)]
        if bad:
            errors.append(f"{where} 引用了证据包中不存在的编号：{bad}")
        return value

    evidence = ids_in(answer.get("evidence", []), "evidence")
    if rating in SCORED and not evidence:
        errors.append("评级为 adequate / partial / inadequate 时 evidence 不能为空")
    defects = answer.get("defects", [])
    if not isinstance(defects, list):
        errors.append("defects 必须是列表")
        defects = []
    for i, d in enumerate(defects):
        if not isinstance(d, dict) or not str(d.get("issue", "")).strip():
            errors.append(f"defects[{i}] 需要 issue")
            continue
        if not ids_in(d.get("evidence", []), f"defects[{i}].evidence"):
            errors.append(f"defects[{i}] 需要至少一个证据编号")
        if not str(d.get("known_then", "")).strip():
            errors.append(f"defects[{i}] 需要 known_then（客服A 当时已知的信息）")
    if rating in ("partial", "inadequate") and not defects:
        errors.append(f"评级为 {rating} 时必须列出具体缺陷")
    return errors


def ask(gateway, model: str, pack_text: str, dimension: str, ids: set) -> dict:
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": pack_text + "\n\n" + RUBRIC[dimension].replace("<维度名>", dimension)
                 + f'\n请只评价 {dimension}，输出 JSON，"dimension" 填 "{dimension}"。'}]
    attempts = []
    for _ in range(MAX_ATTEMPTS):
        reply = gateway.reply(model, messages)
        raw = (reply.get("content") or "").strip()
        answer, error = extract(raw)
        errors = [error] if error else check(answer, dimension, ids)
        attempts.append({"raw": raw, "errors": errors})
        if not errors:
            answer["dimension"] = dimension
            return {**answer, "source": "llm", "attempts": len(attempts), "valid": True}
        messages += [{"role": "assistant", "content": raw},
                     {"role": "user", "content": "你的答案没有通过检查，请修正后重新输出完整 JSON：\n- " + "\n- ".join(errors)}]
    return {"rating": "invalid_output", "reason": "", "evidence": [], "defects": [], "uncertainty": "",
            "source": "llm", "attempts": len(attempts), "valid": False, "last_errors": attempts[-1]["errors"],
            "raw": attempts[-1]["raw"]}


def judge_directory(directory, model: str | None, gateway=None, dimensions=DIMENSIONS, write=True) -> dict:
    """Build the evidence pack, then judge each dimension. With model=None only the pack is written."""
    directory = Path(directory)
    view = evaluate_directory(directory)
    run = Run(directory)
    pack = build_pack(run, view)
    digest = hashlib.sha256(pack.text.encode("utf-8")).hexdigest()
    if write:
        (directory / "evidence_pack.md").write_text(pack.text, encoding="utf-8")
    if model is None:
        return {"pack": pack.meta, "pack_sha256": digest}
    for banned in (run.summary.get("model"), run.summary.get("customer_model"), "qwen3.8-27b"):
        if banned and family(banned) == family(model):
            raise ValueError(f"judge {model} is in the same family as the tested agent or the customer simulator ({banned})")
    out = {"judge_version": VERSION, "judge_model": model, "case": run.case["case_id"], "pack_sha256": digest,
           "pack_chars": pack.chars(), "dimensions": {}}
    for dimension in dimensions:
        decided = gate(view, dimension)
        out["dimensions"][dimension] = ({**decided, "source": "deterministic_gate", "valid": True} if decided
                                        else ask(gateway, model, pack.text, dimension, pack.ids))
    out["usage"] = dict(getattr(gateway, "usage", {}) or {})
    if write:
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", model)
        (directory / f"judge_{safe}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--model")
    ap.add_argument("--pack-only", action="store_true")
    ap.add_argument("--dimensions", nargs="*", default=list(DIMENSIONS))
    args = ap.parse_args(argv)
    gateway = None
    if not args.pack_only:
        if not args.model:
            sys.exit("--model is required unless --pack-only")
        from commerce_world.agent.providers import from_env
        gateway = from_env()
    for path in args.paths:
        result = judge_directory(path, None if args.pack_only else args.model, gateway, tuple(args.dimensions))
        if args.pack_only:
            print(path, result["pack"]["chars"], "chars", result["pack_sha256"][:12])
        else:
            print(path, {d: (v["rating"], v["source"], v["attempts"] if "attempts" in v else 0) for d, v in result["dimensions"].items()})


if __name__ == "__main__":
    main()
