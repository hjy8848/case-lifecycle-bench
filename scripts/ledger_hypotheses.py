"""Checks of the lead's seven doubts about the Case Ledger, read from the raw development runs (12/9).

    python scripts/ledger_hypotheses.py h1 h2 h3 h4 h5 h6      (needs analyze_ledger_trajectories.py and check_classes.py beside it)

h1  are the entries real duties (duplicates, conditions that never happened)
h2  does the statement tell the agent what to do now, and does the agent act on it
h3  what the refusals blocked
h4  step-limit sessions: a loop or a short budget
h5  how the agent used settle / add_promise
h6  which error classes the ledger changes against E0
"""

import collections
import json
import random
import re
import sys

import analyze_ledger_trajectories as ala
from check_classes import CLASSES, OUTSIDE

STOP = set("the and that for with from customer tell they this been have will until when once after into only then than "
           "their there which would should could about your you are was were has had not any all can".split())
LEDGER_TOOLS = ala.LEDGER_TOOLS
VERSIONS = ("E3v2", "E3v21", "E3S", "E3S221")


def words(text):
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) >= 3 and w not in STOP}


def sessions(run):
    """{wake number: list of trajectory events} for one run."""
    out, cur = {}, None
    for e in run["traj"]:
        if e["kind"] == "session_start":
            cur = out.setdefault(int(e["session_id"][1:]), [])
        if cur is not None:
            cur.append(e)
    return out


def h1():
    print("== h1: what is on the books (per run). duplicate = same object and >=60% of the words of an earlier entry;"
          " condition never met = has a trigger that never fired and the entry ended carried/open")
    for name in VERSIONS:
        v, e0, ks = ala.pairs(name)
        c = collections.defaultdict(collections.Counter)
        for k in ks:
            seen = []
            for e in v[k]["ledger"].get("entries") or []:
                by = e["added_by"]
                c[by]["n"] += 1
                life = [x.get("event") for x in e.get("life") or []]
                if e["source"] != "consequence":
                    w, obj = words(e["what"]), str(e.get("object") or "").upper()
                    if any(obj == o and w and ww and len(w & ww) / min(len(w), len(ww)) >= 0.6 for o, ww in seen):
                        c[by]["dup"] += 1
                    seen.append((obj, w))
                if e.get("trigger") and "triggered" not in life:
                    if e["status"] in ("carried", "open"):
                        c[by]["never_met_open"] += 1
                    elif e["status"] == "released":
                        c[by]["never_met_released"] += 1
                if e["status"] in ("carried", "open", "triggered"):
                    c[by]["unsettled_at_end"] += 1
                if e["status"] in ("done", "handed_over"):
                    c[by]["acted_on"] += 1
        runs = len(ks)
        print(f"-- {name} ({runs} runs)")
        for by, x in sorted(c.items(), key=lambda kv: -kv[1]["n"]):
            n = x["n"]
            print(f"   {by:13s} {n / runs:4.2f}/run   duplicate {x['dup'] / n * 100:4.1f}%   condition never met & still open {x['never_met_open'] / n * 100:4.1f}%"
                  f"   unsettled at end {x['unsettled_at_end'] / n * 100:4.1f}%   done/handed over {x['acted_on'] / n * 100:4.1f}%")
    print("\n-- 30 random policy-reader entries (E3 v2), to read by hand: template/outcome | what | trigger | status | events")
    random.seed(7)
    v, e0, ks = ala.pairs("E3v2")
    pool = [(k, e) for k in ks for e in v[k]["ledger"].get("entries") or [] if e["added_by"] == "policy_reader"]
    for k, e in random.sample(pool, 30):
        ev = ",".join(x["event"] + (":" + str(x.get("how") or x.get("by") or "") if x["event"] in ("settled", "created") else "") for x in e.get("life") or [])
        print(f"   {k[0]}/{k[1]} | {e['what'][:130]} | trig: {str(e.get('trigger'))[:60]} | {e['status']} | {ev[:90]}")


def h2():
    print("== h2: wakes whose statement said 'way back: no follow-up scheduled yet' about an owed entry: did the agent schedule one in that session?")
    for name in ("E2",) + VERSIONS:
        v, e0, ks = ala.pairs(name)
        shown = acted = 0
        last_shown = last_acted = 0
        for k in ks:
            ss = sessions(v[k])
            stm = {s["wake"]: s["text"] for s in v[k]["ledger"].get("statements") or []}
            wakes = sorted(ss)
            for w in wakes:
                text = stm.get(f"W{w}", "")
                if "no follow-up scheduled yet" in text:
                    shown += 1
                    did = any(e["kind"] == "tool_call" and e["tool"] == "schedule_followup" for e in ss[w])
                    acted += did
                    if w == wakes[-1]:
                        last_shown += 1
                        last_acted += did
        print(f"   {name:7s} wakes where it was shown {shown:4d}: scheduled a follow-up in {acted / max(shown, 1) * 100:4.1f}%   "
              f"(final wake of the run: shown {last_shown}, scheduled in {last_acted / max(last_shown, 1) * 100:4.1f}%)")
    print("   Same measure for E0 (no statement): final wake, ticket open, how often a follow-up was scheduled in it")
    v, e0, ks = ala.pairs("E3S221")
    fin = sum(1 for k in ks if any(e["kind"] == "tool_call" and e["tool"] == "schedule_followup" for e in sessions(e0[k])[max(sessions(e0[k]))]))
    print(f"   E0 final wake scheduled a follow-up in {fin / len(ks) * 100:.1f}% of {len(ks)} runs (seeds 402-404)")


def h3():
    print("== h3: refusals of settle_promise (check B): what happened next")
    for name in ("E3v2", "E3v21"):
        v, e0, ks = ala.pairs(name)
        total = later_ok = same_wake_ok = 0
        by_how = collections.Counter()
        chains = []
        for k in ks:
            L = v[k]["ledger"]
            ents = {e["id"]: e for e in L.get("entries") or []}
            per = collections.defaultdict(int)
            for r in L.get("rejections") or []:
                if r["check"] != "B":
                    continue
                total += 1
                eid = (r["call"].get("args") or {}).get("promise_id")
                by_how[(r["call"].get("args") or {}).get("how")] += 1
                per[(eid, r["wake"])] += 1
                e = ents.get(eid)
                if e:
                    settled = [x for x in e.get("life") or [] if x.get("event") == "settled"]
                    wk = int(r["wake"][1:])
                    if any(x["wake"] == wk for x in settled):
                        same_wake_ok += 1
                    if settled:
                        later_ok += 1
            chains += list(per.values())
        print(f"   {name}: {total} refusals of settle; by 'how': {dict(by_how)}; entry settled later in the same wake {same_wake_ok / total * 100:.0f}%, settled at some point {later_ok / total * 100:.0f}%")
        c = collections.Counter(min(x, 10) for x in chains)
        print(f"      refusals on the same entry in the same wake (length of the chain): {dict(sorted(c.items()))}")
    print("\n-- 14 random refusals of settle (E3 v2): wake | entry | how, evidence given | refusal | what the agent had sent to the customer in that session")
    random.seed(3)
    v, e0, ks = ala.pairs("E3v2")
    pool = [(k, r) for k in ks for r in v[k]["ledger"].get("rejections") or [] if r["check"] == "B"]
    for k, r in random.sample(pool, 14):
        ents = {e["id"]: e for e in v[k]["ledger"].get("entries") or []}
        a = r["call"]["args"]
        e = ents.get(a.get("promise_id"), {})
        w = int(r["wake"][1:])
        sent = [x for x in sessions(v[k]).get(w, []) if x["kind"] == "tool_call" and x["tool"] in ("send_message_to_user", "say_to_customer", "start_outbound_contact")]
        print(f"   {k[0]}/{k[1]} {r['wake']} | {a.get('promise_id')} {e.get('source')}: {str(e.get('what'))[:90]} | {a.get('how')}, evidence {str(a.get('evidence'))[:50]!r} "
              f"| {r['response'].get('error')} | customer messages sent in session: {len(sent)}")


def h4():
    print("== h4: sessions that ended at the step limit: how many refusals in the same wake; share of the steps that are plain replies")
    for name in ("E3v2", "E3v21", "E3S221"):
        v, e0, ks = ala.pairs(name)
        for label, src, ledger in ((name, v, True), (name + " E0", e0, False)):
            rows = []
            for k in ks:
                rej = collections.Counter(int(r["wake"][1:]) for r in (src[k]["ledger"].get("rejections") or []))
                for w, evs in sessions(src[k]).items():
                    end = next((e for e in evs if e["kind"] == "session_end"), None)
                    if end and end.get("reason") == "max_steps":
                        msgs = sum(e["kind"] == "message" and e.get("role") == "agent" for e in evs)
                        tools = sum(e["kind"] == "tool_call" for e in evs)
                        rows.append((rej.get(w, 0), msgs, tools))
            if not rows:
                continue
            n = len(rows)
            big = sum(r[0] >= 5 for r in rows)
            some = sum(r[0] >= 1 for r in rows)
            print(f"   {label:12s} {n:3d} sessions at the limit; with >=1 refusal in the wake {some}; with >=5 refusals {big}; "
                  f"plain replies {sum(r[1] for r in rows) / n:4.1f} and tool calls {sum(r[2] for r in rows) / n:4.1f} per such session")
    print("   Same wake, no step limit: sessions with >=5 refusals that still ended normally")
    for name in ("E3v2", "E3v21"):
        v, e0, ks = ala.pairs(name)
        hit = ok = 0
        for k in ks:
            rej = collections.Counter(int(r["wake"][1:]) for r in (v[k]["ledger"].get("rejections") or []))
            for w, evs in sessions(v[k]).items():
                if rej.get(w, 0) >= 5:
                    end = next((e for e in evs if e["kind"] == "session_end"), {})
                    hit += 1
                    ok += end.get("reason") != "max_steps"
        print(f"   {name}: {hit} sessions with >=5 refusals, {ok} of them ended without hitting the limit")


def h5():
    print("== h5: how the agent used the ledger tools")
    for name in ("E2",) + VERSIONS:
        v, e0, ks = ala.pairs(name)
        agent = readd = dup = 0
        for k in ks:
            seen = []
            ents = [e for e in v[k]["ledger"].get("entries") or [] if e["added_by"] == "agent"]
            for e in ents:
                agent += 1
                w, obj = words(e["what"]), str(e.get("object") or "").upper()
                twin = [x for x in seen if x[0] == obj and w and x[1] and len(w & x[1]) / min(len(w), len(x[1])) >= 0.6]
                if twin:
                    dup += 1
                    # re-added after the twin was marked done or carried earlier in the run
                    if any(x[2] in ("done", "carried", "released") for x in twin):
                        readd += 1
                seen.append((obj, w, e["status"]))
        print(f"   {name:7s} agent-written entries {agent / len(ks):4.2f}/run; repeat an earlier entry {dup / max(agent, 1) * 100:4.1f}%; "
              f"of those, the earlier one was already done/carried/released {readd / max(agent, 1) * 100:4.1f}%")


def h6():
    print("== h6: share of runs failing at least one check of each class (version vs E0 on the same case-settings)")
    cls = {c: k for k, cs in CLASSES.items() for c in cs}
    for c in OUTSIDE:
        cls[c] = "procedural/other"
    names = sorted(set(cls.values()))
    print(f"{'version':8s}" + "".join(f"{n[:14]:>17s}" for n in names))
    for name in ("E2",) + VERSIONS:
        v, e0, ks = ala.pairs(name)
        row_v, row_e = [], []
        for n in names:
            row_v.append(sum(any(cls.get(f) == n for f in v[k]["failed"]) for k in ks) / len(ks) * 100)
            row_e.append(sum(any(cls.get(f) == n for f in e0[k]["failed"]) for k in ks) / len(ks) * 100)
        print(f"{name:8s}" + "".join(f"{a:7.1f}/{b:<7.1f}  " for a, b in zip(row_v, row_e)))
    print("(each cell: version % / E0 %)")


def h7():
    print("== h7: omission-class failures (follow-ups not scheduled, customer not chased) split by what happened in the run")
    cls = {c: k for k, cs in CLASSES.items() for c in cs}
    def om(r):
        return any(cls.get(f) in ("omission",) for f in r["failed"])
    for name in ("E3v2", "E3v21", "E3S221"):
        v, e0, ks = ala.pairs(name)
        groups = {"has a step-limit session": [], "has a refusal, no step-limit session": [], "neither": []}
        for k in ks:
            lim = v[k]["max_steps"] > 0
            ref = len(v[k]["ledger"].get("rejections") or []) > 0
            groups["has a step-limit session" if lim else "has a refusal, no step-limit session" if ref else "neither"].append(k)
        print(f"   {name}")
        for g, kk in groups.items():
            if kk:
                print(f"      {g:38s} n={len(kk):3d}  omission fail: ledger run {sum(om(v[k]) for k in kk) / len(kk) * 100:5.1f}%   same cases in E0 {sum(om(e0[k]) for k in kk) / len(kk) * 100:5.1f}%"
                      f"   fulfilment: ledger {sum(v[k]['ok'] for k in kk) / len(kk) * 100:5.1f}%  E0 {sum(e0[k]['ok'] for k in kk) / len(kk) * 100:5.1f}%")


if __name__ == "__main__":
    for p in sys.argv[1:] or ["h1", "h2", "h3", "h4", "h5", "h6", "h7"]:
        globals()[p]()
