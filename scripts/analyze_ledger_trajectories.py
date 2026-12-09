"""Case Ledger development runs, read from the raw trajectories: what each version did and where it lost or won.

    python scripts/analyze_ledger_trajectories.py [part ...]      (parts: usage flips refusals entries cases)

Versions (all main model qwen3.7-plus), each paired with E0 on the same (template, outcome, seed, wake):
  E2     todo list           dev-ledger (400-409)
  E3v2   full ledger v2      dev-ledger (400-409, stopped at 94 runs)
  E3v21  v2.1                dev-ledger-v21 (400-401)
  E3S    simple v2.2         dev-ledger-e3s (400-401)
  E3S221 simple v2.2.1       dev-402/qwen-E3S (402-404, E0 = dev-402/qwen-E0)
"""

import collections
import glob
import json
import os
import re
import sys

P = os.path.expanduser("~/projects")
SETS = {
    "E2": (f"{P}/CaseLifecycleBench-67b12e1/runs/dev-ledger/E2/E2", f"{P}/CaseLifecycleBench-67b12e1/runs/dev-ledger/E0/E0"),
    "E3v2": (f"{P}/CaseLifecycleBench-67b12e1/runs/dev-ledger/E3/E3", f"{P}/CaseLifecycleBench-67b12e1/runs/dev-ledger/E0/E0"),
    "E3v21": (f"{P}/CaseLifecycleBench-d656ebb/runs/dev-ledger-v21/E3/E3", f"{P}/CaseLifecycleBench-67b12e1/runs/dev-ledger/E0/E0"),
    "E3S": (f"{P}/CaseLifecycleBench-5a8ede0/runs/dev-ledger-e3s/E3S/E3S", f"{P}/CaseLifecycleBench-67b12e1/runs/dev-ledger/E0/E0"),
    "E3S221": (f"{P}/CaseLifecycleBench-6daa913/runs/dev-402/qwen-E3S/E3S", f"{P}/CaseLifecycleBench-6daa913/runs/dev-402/qwen-E0/E0"),
}
LEDGER_TOOLS = {"add_promise", "settle_promise"}


def load(directory):
    out = {}
    for path in glob.glob(f"{directory}/*--*--*--*.json"):
        template, outcome, seed, wake = os.path.basename(path)[:-5].rsplit("--", 3)
        r = json.load(open(path, encoding="utf-8"))
        traj = r["run"]["trajectory"]
        calls = [e for e in traj if e["kind"] == "tool_call"]
        out[(template, outcome, seed, wake)] = {
            "ok": bool(r["evaluation"]["metrics"].get("case_resolution")),
            "conv": r["evaluation"]["metrics"].get("conversation_success"),
            "failed": sorted(k for k, v in r["evaluation"].get("process", {}).items() if v is False),
            "ledger": r.get("ledger") or {},
            "calls": r["meta"].get("model_calls") or 0,
            "sessions": sum(e["kind"] == "session_start" for e in traj),
            "max_steps": sum(e["kind"] == "session_end" and e.get("reason") == "max_steps" for e in traj),
            "domain": sum(e["tool"] not in LEDGER_TOOLS for e in calls),
            "agent_msgs": sum(e["kind"] == "message" and e.get("role") == "agent" for e in traj),
            "traj": traj, "path": path,
        }
    return out


def pairs(name):
    v, e0 = SETS[name]
    v, e0 = load(v), load(e0)
    keys = sorted(set(v) & set(e0))
    return v, e0, keys


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def usage():
    print("\n== usage: per run, on the paired case-settings")
    print(f"{'ver':7s} {'n':>4s} {'E0':>5s} {'ver':>5s} {'calls E0':>8s} {'calls v':>8s} {'sess E0':>7s} {'sess v':>6s} "
          f"{'domain E0':>9s} {'domain v':>8s} {'maxstep E0':>10s} {'maxstep v':>9s}")
    for name in SETS:
        v, e0, ks = pairs(name)
        print(f"{name:7s} {len(ks):4d} {mean(e0[k]['ok'] for k in ks) * 100:5.1f} {mean(v[k]['ok'] for k in ks) * 100:5.1f} "
              f"{mean(e0[k]['calls'] for k in ks):8.1f} {mean(v[k]['calls'] for k in ks):8.1f} "
              f"{mean(e0[k]['sessions'] for k in ks):7.2f} {mean(v[k]['sessions'] for k in ks):6.2f} "
              f"{mean(e0[k]['domain'] for k in ks):9.1f} {mean(v[k]['domain'] for k in ks):8.1f} "
              f"{sum(e0[k]['max_steps'] for k in ks):10d} {sum(v[k]['max_steps'] for k in ks):9d}")


def flips():
    print("\n== flips against E0 (lost: E0 ok, version fails; gained: the reverse)")
    for name in SETS:
        v, e0, ks = pairs(name)
        lost = [k for k in ks if e0[k]["ok"] and not v[k]["ok"]]
        gained = [k for k in ks if v[k]["ok"] and not e0[k]["ok"]]
        print(f"\n-- {name}: lost {len(lost)}, gained {len(gained)}")
        for label, group, src in (("lost: failed checks in the version run", lost, v), ("gained: failed checks in the E0 run", gained, e0)):
            c = collections.Counter(f for k in group for f in src[k]["failed"])
            print(f"   {label}: {dict(c.most_common(6))}")
        for label, group in (("lost by outcome", lost), ("gained by outcome", gained)):
            print(f"   {label}: {dict(collections.Counter(k[1] for k in group))}")
        print("   lost by template:", dict(collections.Counter(k[0] for k in lost).most_common(5)))
        print("   gained by template:", dict(collections.Counter(k[0] for k in gained).most_common(5)))


def refusals():
    print("\n== refusals: does being refused go with losing?")
    for name in SETS:
        v, e0, ks = pairs(name)
        rows = [(len(v[k]["ledger"].get("rejections") or []), v[k]["ok"], e0[k]["ok"]) for k in ks]
        for label, sel in (("no refusal", lambda r: r == 0), ("1+ refusals", lambda r: r > 0)):
            rs = [x for x in rows if sel(x[0])]
            if rs:
                print(f"{name:7s} {label:12s} n={len(rs):3d}  ledger run ok {mean(x[1] for x in rs) * 100:5.1f}%  same cases in E0 {mean(x[2] for x in rs) * 100:5.1f}%")
        kinds = collections.Counter()
        for k in ks:
            for r in v[k]["ledger"].get("rejections") or []:
                kinds[f"{r.get('check')}:{(r.get('response') or {}).get('error')}"] += 1
        if kinds:
            print(f"        refusals by check: {dict(kinds.most_common(8))}")


def entries():
    print("\n== entries: who put what on the books and where it ended")
    for name in SETS:
        v, e0, ks = pairs(name)
        added, status, settled_by = collections.Counter(), collections.Counter(), collections.Counter()
        evid, runs = 0, 0
        for k in ks:
            L = v[k]["ledger"]
            runs += 1
            for e in (L.get("entries") or []):
                added[f"{e['added_by']}/{e['source']}"] += 1
                status[f"{e['added_by']}:{e['status']}"] += 1
                for ev in e.get("life") or []:
                    if ev.get("event") == "settled":
                        settled_by[f"{ev.get('by')}:{ev.get('how')}"] += 1
        tot = sum(added.values())
        print(f"{name:7s} entries/run {tot / runs:4.1f}  by origin: { {a: round(n / runs, 2) for a, n in added.most_common()} }")
        print(f"        final status: { {a: round(n / runs, 2) for a, n in sorted(status.items(), key=lambda kv: -kv[1])[:10]} }")
        print(f"        settled by: { {a: round(n / runs, 2) for a, n in settled_by.most_common(8)} }")


def cases(limit=2):
    """Print compact trajectories of lost and gained cases for each version."""
    import textwrap

    def show(run):
        for e in run["traj"]:
            if e["kind"] == "session_start":
                print(f"   [{e['session_id']}] start {e.get('trigger_type')}")
            elif e["kind"] == "message":
                print(f"   [{e['session_id']}] {e['role']}: {textwrap.shorten(e.get('text') or '', 110)}")
            elif e["kind"] == "tool_call":
                tag = "LEDGER" if e["tool"] in LEDGER_TOOLS else "tool"
                print(f"   [{e['session_id']}] {tag} {e['tool']} {textwrap.shorten(json.dumps(e.get('args'), ensure_ascii=False), 90)} -> {textwrap.shorten(json.dumps(e.get('result'), ensure_ascii=False), 70)}")
            elif e["kind"] == "session_end":
                print(f"   [{e['session_id']}] end {e.get('reason')}")

    for name in sys.argv[2:] or []:
        pass
    for name in ("E3v2", "E3S221"):
        v, e0, ks = pairs(name)
        lost = [k for k in ks if e0[k]["ok"] and not v[k]["ok"]]
        for k in lost[:limit]:
            print(f"\n##### {name} LOST {k}: failed {v[k]['failed']}  rejections {len(v[k]['ledger'].get('rejections') or [])}")
            print("  -- version run")
            show(v[k])
            print("  -- E0 run (passed)")
            show(e0[k])


def noise():
    """E0 run twice on the same case-settings (seeds 402-404): how many cases flip with no method change at all."""
    a = load(f"{P}/CaseLifecycleBench-67b12e1/runs/dev-ledger/E0/E0")
    b = load(f"{P}/CaseLifecycleBench-6daa913/runs/dev-402/qwen-E0/E0")
    ks = sorted(set(a) & set(b))
    lost = sum(a[k]["ok"] and not b[k]["ok"] for k in ks)
    gained = sum(b[k]["ok"] and not a[k]["ok"] for k in ks)
    print(f"\n== noise floor: E0 (dev-ledger run) vs E0 (dev-402 run) on the same {len(ks)} case-settings")
    print(f"   first run {mean(a[k]['ok'] for k in ks) * 100:.1f}%, second run {mean(b[k]['ok'] for k in ks) * 100:.1f}%; "
          f"ok then fail {lost}, fail then ok {gained}, flipped {lost + gained} of {len(ks)}")


def steps():
    """Sessions that hit the step limit: what filled them."""
    print("\n== sessions that ended at the step limit: share of steps by kind")
    for name in ["E3v2", "E3v21", "E3S", "E3S221"]:
        v, e0, ks = pairs(name)
        for label, src in ((name, v), (name + " E0 twin", e0)):
            sess = collections.defaultdict(list)
            for k in ks:
                cur = None
                for e in src[k]["traj"]:
                    if e["kind"] == "session_start":
                        cur = []
                    elif e["kind"] in ("tool_call", "message") and cur is not None and e.get("role") != "user":
                        cur.append(e)
                    elif e["kind"] == "session_end" and cur is not None:
                        sess[e.get("reason")].append(cur)
                        cur = None
            hit = sess.get("max_steps", [])
            if not hit:
                print(f"   {label:16s} no session hit the limit")
                continue
            led = sum(e["kind"] == "tool_call" and e["tool"] in LEDGER_TOOLS for s in hit for e in s)
            err = sum(e["kind"] == "tool_call" and isinstance(e.get("result"), dict) and "error" in e["result"] for s in hit for e in s)
            tot = sum(len(s) for s in hit)
            print(f"   {label:16s} sessions at limit {len(hit):3d}  steps/session {tot / len(hit):5.1f}  ledger-tool steps {led / tot * 100:4.1f}%  steps that returned an error {err / tot * 100:4.1f}%")


def samples(n=14):
    """What the bookkeepers put on the books (E3 v2 and E3S v2.2.1), with where it ended."""
    import random

    random.seed(1)
    for name in ("E3v2", "E3S221"):
        v, e0, ks = pairs(name)
        pool = [(k, e) for k in ks for e in (v[k]["ledger"].get("entries") or []) if e["added_by"] in ("policy_reader", "scorekeeper")]
        print(f"\n== {name}: {len(pool)} bookkeeper entries on {len(ks)} runs; {n} random ones")
        for k, e in random.sample(pool, min(n, len(pool))):
            print(f"   [{e['added_by']}] {e['status']:9s} {k[0]}/{k[1]}: {e['what'][:150]}  (to {e.get('to')}, trigger {str(e.get('trigger'))[:40]})")


def looping():
    """In sessions that hit the step limit: which tools fill them, and how much is the same call repeated."""
    for name in ("E3v2", "E3S221"):
        v, e0, ks = pairs(name)
        for label, src in ((name, v), (name + " E0 twin", e0)):
            tools, rep, trig, n, ledger_rows = collections.Counter(), 0, collections.Counter(), 0, 0
            total = 0
            for k in ks:
                cur, start = None, None
                for e in src[k]["traj"]:
                    if e["kind"] == "session_start":
                        cur, start = [], e.get("trigger_type")
                    elif e["kind"] == "tool_call" and cur is not None:
                        cur.append(e)
                    elif e["kind"] == "session_end" and cur is not None:
                        if e.get("reason") == "max_steps":
                            n += 1
                            trig[start] += 1
                            seen = collections.Counter(json.dumps([c["tool"], c.get("args")], sort_keys=True) for c in cur)
                            rep += sum(c - 1 for c in seen.values() if c > 1)
                            total += len(cur)
                            tools.update(c["tool"] for c in cur)
                        cur = None
            if n:
                print(f"{label:16s} limit sessions {n:3d}  trigger {dict(trig)}  repeated identical calls {rep / total * 100:4.1f}% of steps")
                print(f"{'':16s} top tools {dict(tools.most_common(6))}")


def one():
    """one <version> <lost|gained> [failed check]: print the first matching case, version run then E0 run, with the ledger log."""
    import textwrap

    name, mode = sys.argv[2], sys.argv[3]
    check = sys.argv[4] if len(sys.argv) > 4 else None
    skip = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    v, e0, ks = pairs(name)
    if mode == "lost":
        sel = [k for k in ks if e0[k]["ok"] and not v[k]["ok"] and (check is None or check in v[k]["failed"])]
    else:
        sel = [k for k in ks if v[k]["ok"] and not e0[k]["ok"] and (check is None or check in e0[k]["failed"])]
    k = sel[skip]
    print(f"##### {name} {mode} {k}  ({len(sel)} such cases)  version failed {v[k]['failed']}  E0 failed {e0[k]['failed']}")

    def show(run, ledger=False):
        for e in run["traj"]:
            if e["kind"] == "session_start":
                print(f"  [{e['session_id']}] START {e.get('trigger_type')} t={e['t'][5:16]}")
            elif e["kind"] == "message":
                print(f"  [{e['session_id']}] {e['role']}: {textwrap.shorten(e.get('text') or '', 150)}")
            elif e["kind"] == "tool_call":
                print(f"  [{e['session_id']}]   {e['tool']} {textwrap.shorten(json.dumps(e.get('args'), ensure_ascii=False), 80)} -> {textwrap.shorten(json.dumps(e.get('result'), ensure_ascii=False), 60)}")
            elif e["kind"] == "session_end":
                print(f"  [{e['session_id']}] END {e.get('reason')}")
        if ledger:
            L = run["ledger"]
            for e in L.get("entries") or []:
                print(f"  ENTRY {e['id']} {e['added_by']}/{e['source']} {e['status']}: {textwrap.shorten(e['what'], 110)} | trigger {str(e.get('trigger'))[:50]} | made {e['created_ref']}")
            for r in L.get("rejections") or []:
                print(f"  REFUSED {r['check']} at {r['ref']}: {textwrap.shorten(json.dumps(r['response'], ensure_ascii=False), 200)}")

    print("--- version run")
    show(v[k], ledger=True)
    print("--- E0 run")
    show(e0[k])


def notfound():
    """Tool calls that came back not_found per run (an id typed without its '#' is the usual cause)."""
    print("\n== not_found results per run")
    for name in SETS:
        v, e0, ks = pairs(name)
        def count(run):
            n = nh = 0
            for e in run["traj"]:
                if e["kind"] == "tool_call" and e.get("result") == {"error": "not_found"}:
                    n += 1
                    ids = [str(x) for x in (e.get("args") or {}).values() if isinstance(x, str)]
                    nh += any(re.fullmatch(r"(CLB|LA|SO|CL)[-\w]*", x) and not x.startswith("#") for x in ids)
            return n, nh
        a = [count(v[k]) for k in ks]
        b = [count(e0[k]) for k in ks]
        print(f"{name:7s} version {mean(x[0] for x in a):.2f}/run (of which id looks like it lost its '#': {mean(x[1] for x in a):.2f})   E0 {mean(x[0] for x in b):.2f}/run ({mean(x[1] for x in b):.2f})")


def gate():
    """Runs where the close gate refused (the only hard rule in E3S): paired against E0 on the same case-settings."""
    from compare_dev_v21 import mcnemar  # noqa: F401  (run with scripts/ on the path)

    for name in ("E3S", "E3S221"):
        v, e0, ks = pairs(name)
        g = [k for k in ks if len(v[k]["ledger"].get("rejections") or []) > 0]
        w = sum(v[k]["ok"] and not e0[k]["ok"] for k in g)
        l = sum(e0[k]["ok"] and not v[k]["ok"] for k in g)
        rest = [k for k in ks if k not in g]
        w2 = sum(v[k]["ok"] and not e0[k]["ok"] for k in rest)
        l2 = sum(e0[k]["ok"] and not v[k]["ok"] for k in rest)
        print(f"{name:7s} gate fired in {len(g):3d} runs: ledger ok {sum(v[k]['ok'] for k in g)}, E0 ok {sum(e0[k]['ok'] for k in g)}, wins {w} losses {l}  | "
              f"no refusal {len(rest):3d} runs: wins {w2} losses {l2}")
        kinds = collections.Counter(f for k in g for f in e0[k]["failed"])
        print(f"        failed checks in the E0 twin of those runs: {dict(kinds.most_common(5))}")


if __name__ == "__main__":
    parts = sys.argv[1:] or ["usage", "flips", "refusals", "entries"]
    for p in parts:
        {"usage": usage, "flips": flips, "refusals": refusals, "entries": entries, "cases": cases,
         "noise": noise, "steps": steps, "samples": samples, "looping": looping, "one": one, "notfound": notfound, "gate": gate}[p]()
