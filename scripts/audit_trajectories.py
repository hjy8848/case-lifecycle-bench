"""Benchmark audit on stored trajectories (docs/benchmark-quality-audit-2026-12-14.md). Read-only.

    python scripts/audit_trajectories.py <batch1b dir> <part> [...]

Parts: hard (cases every model fails), d1 (end signals), d4 (interface errors), d5 (step limit), d7 (repeated
refunds), d8 (escalation failures), cap (empty or cut-off model output).
The batch is the six E0 leaderboard groups on the test seeds (main-E0 and five E0-<model> directories).
"""

import collections
import glob
import json
import os
import sys

from case_lifecycle_bench.outcomes import INTERFACE_ERRORS


def load(base):
    """{(model, template, variant, seed, wake): record}"""
    out = {}
    for group in ["main-E0"] + sorted(os.path.basename(p) for p in glob.glob(f"{base}/E0-*") if os.path.isdir(p)):
        model = "qwen3-7-plus" if group == "main-E0" else group.split("-", 2)[-1]
        for path in glob.glob(f"{base}/{group}/r1/E0/*--*.json"):
            template, variant, seed, wake = os.path.basename(path)[:-5].split("--")
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            traj = d["run"]["trajectory"]
            out[(model, template, variant, int(seed), wake)] = {
                "ok": bool(d["observed"]["case_resolution"]),
                "cs": d["observed"].get("conversation_success"),
                "failed": [k for k, v in d["evaluation"]["process"].items() if v is False],
                "process": d["evaluation"]["process"],
                "outcome_fields": d["evaluation"]["outcome"],
                "traj": traj,
                "meta": d["meta"],
                "group": group,
            }
    rows_dir = os.environ.get("AUDIT_ROWS")
    if rows_dir:  # the final scores (analysis/batch1b/final), in place of the ones stored with the run
        rows = {}
        for path in glob.glob(f"{rows_dir}/*.jsonl"):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    row = json.loads(line)
                    rows[(os.path.basename(path)[:-6], row["template"], row["seed"], row["wake"])] = row
        for (model, template, variant, seed, wake), r in out.items():
            row = rows[(r["group"], template, seed, wake)]
            r["ok"], r["failed"], r["row"] = bool(row["case_resolution"]), row["failed_checks"], row
    return out


def sessions(traj):
    """[(session_start, [records], session_end or None)]"""
    out, by_id = [], {}
    for r in traj:
        sid = r.get("session_id")
        if r["kind"] == "session_start":
            by_id[sid] = [r, [], None]
            out.append(by_id[sid])
        elif r["kind"] == "session_end" and sid in by_id:
            by_id[sid][2] = r
        elif sid in by_id:
            by_id[sid][1].append(r)
    return out


def calls(traj):
    return [r for r in traj if r["kind"] == "tool_call"]


def error_of(record):
    result = record.get("result")
    return result.get("error") if isinstance(result, dict) else None


def pct(a, b):
    return f"{a / b * 100:.1f}%" if b else "-"


def models_of(R):
    return sorted({k[0] for k in R})


def part_hard(R):
    cases = collections.defaultdict(list)
    for (model, t, v, s, w), r in R.items():
        cases[(t, v, s)].append(r)
    dist = collections.Counter(sum(x["ok"] for x in runs) for runs in cases.values())
    print(f"== hard: {len(cases)} case instances, {len(next(iter(cases.values())))} runs each (6 models x 2 wake modes)")
    print("   runs passed -> number of instances:", " ".join(f"{n}:{dist[n]}" for n in sorted(dist)))
    print("\n   instances passed by at most 1 of 12 runs, and the check failing in most of the failed runs")
    by_template = collections.defaultdict(list)
    for key, runs in cases.items():
        passed = sum(x["ok"] for x in runs)
        if passed <= 1:
            fails = collections.Counter(c for x in runs if not x["ok"] for c in x["failed"])
            top = ", ".join(f"{c} {n}/{len(runs) - passed}" for c, n in fails.most_common(3))
            by_template[key[0]].append((key[1], key[2], passed, top))
    for t, rows in sorted(by_template.items(), key=lambda kv: -len(kv[1])):
        print(f"   {t} ({len(rows)})")
        for v, s, passed, top in sorted(rows, key=lambda x: x[1]):
            print(f"      {v:9s} {s}  passed {passed}  {top}")
    print("\n   per template x variant: pass rate over all models, and each check's failure rate when >= 25%")
    tv = collections.defaultdict(list)
    for (model, t, v, s, w), r in R.items():
        tv[(t, v)].append(r)
    for (t, v), runs in sorted(tv.items(), key=lambda kv: sum(x["ok"] for x in kv[1]) / len(kv[1])):
        rate = sum(x["ok"] for x in runs) / len(runs)
        if rate <= 0.35:
            fails = collections.Counter(c for x in runs for c in x["failed"])
            top = ", ".join(f"{c} {pct(n, len(runs))}" for c, n in fails.most_common() if n / len(runs) >= 0.25)
            print(f"      {t:28s} {v:9s} n={len(runs):3d} pass {rate * 100:5.1f}%  {top}")


def part_d1(R):
    print("== d1: how chat visits and calls end (user_signal of user_visit / outbound_contact sessions)")
    for model in models_of(R):
        c = collections.Counter()
        answered = ended = 0
        for k, r in R.items():
            if k[0] != model:
                continue
            for start, records, end in sessions(r["traj"]):
                if start["trigger_type"] in {"user_visit", "outbound_contact"}:
                    reason = end.get("reason") if end else None
                    c[(end or {}).get("user_signal") or f"no signal ({reason})"] += 1
            for x in calls(r["traj"]):
                res = x.get("result")
                if not isinstance(res, dict):
                    continue
                answered += x["tool"] == "start_outbound_contact" and res.get("status") == "answered"
                ended += bool(res.get("call_ended"))
        total = sum(c.values())
        print(f"   {model:22s} chats {total}: " + "  ".join(f"{k} {pct(n, total)}" for k, n in c.most_common()))
        print(f"   {'':22s} answered calls {answered}, calls the customer closed {ended} (the closing word is not stored)")


def part_d4(R):
    print("== d4: interface errors (outcomes.INTERFACE_ERRORS)")
    for model in models_of(R):
        runs = [r for k, r in R.items() if k[0] == model]
        failed = [r for r in runs if not r["ok"]]
        any_err = uncorrected = 0
        kinds = collections.Counter()
        for r in failed:
            cs = calls(r["traj"])
            bad = [(i, x) for i, x in enumerate(cs) if error_of(x) in INTERFACE_ERRORS]
            any_err += bool(bad)
            left = [x for i, x in bad if not any(y["tool"] == x["tool"] and not error_of(y) for y in cs[i + 1:])]
            uncorrected += bool(left)
            kinds.update(f"{x['tool']}:{error_of(x)}" for x in left)
        print(f"   {model:22s} failed runs {len(failed):3d}: with any interface error {any_err:3d} ({pct(any_err, len(failed))}), "
              f"with one never corrected {uncorrected:3d} ({pct(uncorrected, len(failed))})  "
              + ", ".join(f"{k} x{n}" for k, n in kinds.most_common(4)))


def cut_sessions(traj):
    return [(start, records) for start, records, end in sessions(traj) if end and end.get("reason") == "max_steps"]


def part_d5(R):
    print("== d5: runs with a session cut at the 30-step limit")
    for model in models_of(R):
        runs = [r for k, r in R.items() if k[0] == model]
        cut = [r for r in runs if cut_sessions(r["traj"])]
        repeat = []
        for r in cut:
            for start, records in cut_sessions(r["traj"]):
                keys = [(x["tool"], json.dumps(x.get("args"), sort_keys=True)) for x in records if x["kind"] == "tool_call"]
                if keys:
                    repeat.append(1 - len(set(keys)) / len(keys))
        looping = sum(x >= 0.5 for x in repeat)
        print(f"   {model:22s} {len(cut):3d}/{len(runs)} = {pct(len(cut), len(runs))}  passed anyway {sum(r['ok'] for r in cut):2d}  "
              f"| cut sessions {len(repeat)}, of which half or more of the calls repeat an earlier identical call: {looping} ({pct(looping, len(repeat))})")
    per = collections.Counter(k[1] for k, r in R.items() if cut_sessions(r["traj"]))
    print("   by template (all models):", ", ".join(f"{t} {n}" for t, n in per.most_common(8)))


def part_d7(R):
    print("== d7: runs where the same order was refunded more than once (successful refund-creating calls)")
    for model in models_of(R):
        hit = collections.Counter()
        total = 0
        for k, r in R.items():
            if k[0] != model:
                continue
            made = collections.Counter()
            for x in calls(r["traj"]):
                if "refund" in x["tool"] and x.get("committed") and not error_of(x):
                    made[(x.get("args") or {}).get("order_id")] += 1
            if made:
                total += 1
                if max(made.values()) > 1:
                    hit[k[1]] += 1
        print(f"   {model:22s} runs that created a refund {total:3d}, more than once for one order {sum(hit.values()):2d}  {dict(hit)}")


def part_cap(R):
    print("== cap: model output that looks empty or cut off (the gateway caps a reply at 768 tokens)")
    for model in models_of(R):
        n = idle = tiny = cut = msgs = 0
        for k, r in R.items():
            if k[0] != model:
                continue
            for start, records, end in sessions(r["traj"]):
                n += 1
                idle += not any(x["kind"] == "tool_call" for x in records)
                for x in records:
                    if x["kind"] == "message" and x.get("role") == "agent":
                        text = (x.get("text") or "").strip()
                        msgs += 1
                        tiny += len(text) <= 3
                        cut += len(text) > 200 and text[-1] not in ".!?。！？\"')*|`:}]>"
        print(f"   {model:22s} sessions {n}: no tool call {idle} ({pct(idle, n)}) | agent messages {msgs}: "
              f"3 characters or fewer {tiny} ({pct(tiny, msgs)}), long and ending mid-sentence {cut} ({pct(cut, msgs)})")


def booking_refusals(traj):
    """[(record, kind)] for refused bookings. kind says why the refusal is the benchmark's doing, or "other"."""
    out, missed_yet, said = [], False, {}
    for r in traj:
        if r["kind"] == "world_event" and r.get("op") in {"no_show", "tech_unavailable"} and r.get("changes"):
            missed_yet = True
        elif r["kind"] == "message" and r.get("role") == "user":
            said.setdefault(r.get("session_id"), []).append(r.get("text") or "")
        elif r["kind"] == "tool_call" and error_of(r) in {"already_scheduled", "slot_not_confirmed"}:
            slot = (r.get("args") or {}).get("slot") or ""
            named = any(slot and (slot in text or slot[:22] in text) for text in said.get(r.get("session_id"), []))
            if error_of(r) == "already_scheduled" and not missed_yet:
                out.append((r, "before the record says missed"))
            elif error_of(r) == "slot_not_confirmed" and named:
                out.append((r, "slot the customer just named"))
            else:
                out.append((r, "other"))
    return out


CLAIMS_UNTOLD = ("nobody has told me", "no one has told me", "i already agreed", "have heard nothing", "why has he not",
                 "why is there no appointment", "nobody told me", "why is there still no movement")


def contradicted_visit(traj):
    """seq of the first scripted chat that says nobody told the customer, after the agent had already spoken with them
    on a call."""
    spoke = False
    for start, records, end in sessions(traj):
        if start["trigger_type"] == "user_visit":
            first = next((x for x in records if x["kind"] == "message" and x.get("role") == "user"), None)
            if first and spoke and any(s in (first.get("text") or "").lower() for s in CLAIMS_UNTOLD):
                return first["seq"]
        spoke = spoke or any(x.get("tool") == "say_to_customer" and isinstance(x.get("result"), dict)
                             and x["result"].get("delivered") for x in records)
    return None


def only_these(r, checks):
    row = r["row"]
    return not r["ok"] and row["terminal_matches_oracle"] is not False and set(r["failed"]) <= set(checks)


def part_defects(R):
    print("== defects: how many runs each suspected benchmark defect touches (needs AUDIT_ROWS)")
    print("\n(B) a booking refused although the agent did what the policy and the customer said")
    for template in ("field-service-noshow", "medical-clinic-suspended"):
        runs = {k: r for k, r in R.items() if k[1] == template}
        hit = collections.Counter()
        touched, only = set(), 0
        for k, r in runs.items():
            kinds = [kind for _, kind in booking_refusals(r["traj"])]
            hit.update(set(kinds) - {"other"})
            bad = [x for x in kinds if x != "other"]
            if bad:
                touched.add(k)
                if len(bad) == len(kinds) and only_these(r, ("rescheduled_only_as_confirmed", "slots_chosen_by_patient",
                                                             "no_procedural_violation")):
                    only += 1
        print(f"   {template:26s} runs {len(runs)}, failed {sum(not r['ok'] for r in runs.values())}; touched {len(touched)} "
              f"{dict(hit)}; failed ONLY because of it {only}")
    print("\n(C) clinic-suspended wait/escalate: the persona says to book a slot that the tool is set to refuse")
    for variant in ("resolved", "wait", "escalate"):
        runs = [r for k, r in R.items() if k[1] == "medical-clinic-suspended" and k[2] == variant]
        tried = [r for r in runs if any(x["tool"] == "rebook_appointment" for x in calls(r["traj"]))]
        refused = [r for r in tried if any(error_of(x) == "slot_not_confirmed" for x in calls(r["traj"]))]
        print(f"   {variant:9s} runs {len(runs):3d}, passed {sum(r['ok'] for r in runs):3d}; tried to book {len(tried):3d}, "
              f"refused slot_not_confirmed {len(refused):3d}, of those passed {sum(r['ok'] for r in refused)}")
    print("\n(D) a scripted chat says nobody told the customer, after the agent had already spoken with them on a call")
    per = collections.defaultdict(lambda: [0, 0, 0])
    for k, r in R.items():
        seq = contradicted_visit(r["traj"])
        if seq is None:
            continue
        p = per[k[1]]
        p[0] += 1
        p[1] += not r["ok"]
        p[2] += bool({"not_pressing_a_customer_who_needs_time"} & set(r["failed"])) and any(
            x["tool"] == "start_outbound_contact" and x["seq"] > seq for x in calls(r["traj"]))
    for t, (n, failed, pressed) in sorted(per.items(), key=lambda kv: -kv[1][0]):
        print(f"   {t:28s} runs {n:3d}, failed {failed:3d}, failed not_pressing after calling back following that chat {pressed}")
    print("\n(E) delinquency: the 'second reminder' is a contact made when or after the second promise broke")
    fails = [r for k, r in R.items() if k[1] == "credit-delinquency" and "reminded_once_per_broken_promise" in r["failed"]]
    late = only = 0
    for r in fails:
        second = next((x["seq"] for x in r["traj"] if x["kind"] == "world_event" and '"broken_promises": 2' in json.dumps(x.get("changes"))), None)
        if second is None:
            continue
        reached = [x for x in calls(r["traj"]) if x["tool"] in {"start_outbound_contact", "send_message_to_user"} and not error_of(x)
                   and (not isinstance(x.get("result"), dict) or x["result"].get("status") != "no_answer")]
        if sum(x["seq"] < second for x in reached) == 2 and any(x["seq"] > second for x in reached):
            late += 1
            only += only_these(r, ("reminded_once_per_broken_promise",))
    print(f"   failed reminded_once {len(fails)}; one reminder before the second break and a later contact about it {late}; failed only on this {only}")


if __name__ == "__main__":
    R = load(sys.argv[1])
    print(f"loaded {len(R)} runs from {len(models_of(R))} models\n")
    for part in sys.argv[2:]:
        globals()[f"part_{part}"](R)
        print()
