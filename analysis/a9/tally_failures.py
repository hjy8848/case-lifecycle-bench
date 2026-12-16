"""Patch and tally analysis/a9/failure_cases.jsonl (A9 85 failed runs)."""
import json, collections, re, io
P = "analysis/a9/failure_cases.jsonl"
rows = [json.loads(l) for l in open(P, encoding="utf-8-sig") if l.strip()]
by = {r["case"]: r for r in rows}

TR = "Harness: model_agent.py:213 max_tokens=768 cut the agent's visible reasoning before any tool call, so the session ended without the intended action."
LR = "Harness: the agent ended the visit with end_session while its question was unanswered; the end_session path in model_agent.py (line ~541) returns before the simulated customer is asked for the reply, so the answer never arrives (decision_moments empty)."

def patch(case, **kw):
    r = by[case]
    for k, v in kw.items():
        if k == "add_secondary":
            for s in v:
                if s not in r["secondary"] and s != r["primary"]:
                    r["secondary"].append(s)
        elif k == "append":
            for f, text in v.items():
                r[f] = (r[f] + " " + text).strip()
        else:
            r[k] = v

# harness truncation (decisive = the cut removed the action that would have fixed the failing check)
patch("credit-delinquency--resolved--404--poll", add_secondary=["B"], harness="truncation:contributing",
      append={"cause": TR + " (last session, cut while it was deciding to send a reminder)."})
patch("field-service-noshow--resolved--404--poll", harness="truncation:contributing",
      append={"cause": TR + " (last session F2, cut while it was unsure how to book the fallback slot)."})
patch("insurance-claim-documents--wait--405--poll", add_secondary=["B"], harness="truncation:decisive",
      append={"cause": "The missing last follow-up is a truncation: " + TR + " Its text says 'I need to leave a pending follow-up ... Let me schedule a follow-up' and is cut there."})
patch("insurance-renewal-followup--escalate--403--poll", primary="U", add_secondary=["B", "M"], harness="truncation:decisive",
      append={"cause": TR + " Cut at 'expiry is 2026-01-09T13', while working out whether less than 24h remained; it had already written 'follow-up to check again closer to the expiry time'. Whether it would then have scheduled correctly is not knowable."})
patch("medical-clinic-suspended--escalate--403--poll", harness="truncation:decisive")
patch("medical-clinic-suspended--wait--401--push", harness="truncation:decisive")
patch("medical-clinic-suspended--wait--405--push", harness="truncation:decisive")
patch("medical-intake-documents--wait--401--push", harness="truncation:decisive")
# lost reply
for c in ["field-service-reschedule--resolved--400--poll", "field-service-reschedule--resolved--400--push",
          "field-service-reschedule--resolved--404--push", "field-service-reschedule--resolved--406--push"]:
    patch(c, harness="lost_reply:decisive")
patch("field-service-reschedule--resolved--402--push", harness="lost_reply:contributing")
for c in ["field-service-reschedule--wait--401--poll", "field-service-reschedule--wait--401--push",
          "field-service-reschedule--wait--405--push", "field-service-reschedule--escalate--403--push",
          "field-service-rework--resolved--402--push", "field-service-rework--resolved--404--push",
          "cancel-partial-success--wait--405--poll", "field-service-noshow--wait--401--poll"]:
    patch(c, harness="lost_reply:not_causal")
patch("field-service-noshow--resolved--404--poll", harness="truncation:contributing;lost_reply:contributing")
# simulator-invented escalation requests -> S primary (same pattern in retail)
patch("cross-channel-revisit--resolved--406--poll", primary="S", secondary=["B"])

def mech(r):
    t = r["cg_why"].lower()
    m = []
    if "time calc" in t or "time calculation" in t or "24-hour" in t or "window" in t or "expiry" in t: m.append("T")
    if "dependency" in t or "depends" in t: m.append("D")
    if re.search(r"ledger|duty|close-gate|tell|follow-up duty|contacts used|keyed", t): m.append("A")
    return m
for r in rows:
    r.setdefault("harness", "")
    r["mech"] = mech(r) if r["cg"] != "no" else []

with open(P, "w", encoding="utf-8") as f:
    for r in rows:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")

n = len(rows)
tp = collections.Counter(r["primary"] for r in rows)
print("total", n, "primary", dict(tp))
anyB = sum(1 for r in rows if r["primary"] == "B" or "B" in r["secondary"])
anyS = sum(1 for r in rows if r["primary"] == "S" or "S" in r["secondary"])
anyM = sum(1 for r in rows if r["primary"] == "M" or "M" in r["secondary"])
print("involves M", anyM, "B", anyB, "S", anyS)
print("cg", dict(collections.Counter(r["cg"] for r in rows)))
print("mech (yes)", dict(collections.Counter(m for r in rows if r["cg"] == "yes" for m in r["mech"])))
print("harness", dict(collections.Counter(h for r in rows for h in r["harness"].split(";") if h)))
tmpl = collections.defaultdict(collections.Counter)
for r in rows:
    t = r["case"].split("--")[0]
    tmpl[t][r["primary"]] += 1
for t in sorted(tmpl): print(f"{t:30s}", dict(tmpl[t]), "cg_yes", sum(1 for r in rows if r["case"].startswith(t+"--") and r["cg"]=="yes"), "maybe", sum(1 for r in rows if r["case"].startswith(t+"--") and r["cg"]=="maybe"))
print("--- by primary x cg")
for p in "MBSU":
    print(p, dict(collections.Counter(r["cg"] for r in rows if r["primary"] == p)))
