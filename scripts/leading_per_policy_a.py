"""Approved PER A: negative published PER -> policy zero, never actual coverage.
Replay missing positive PER under approved classification; retain existing observed slots.
Candidate only; archived source dates are not asserted to be a common trading cutoff.
"""
from collections import Counter
from copy import deepcopy
from final_leading_model import finite
from leading_industry_consensus_cd import archive, read, write, OUT
from leading_naver_wics_recovery import score
from leading_full_score_preview import candidate, summarize_slots, combine

def valid_ratio(z):
    return finite(z.get("value")) and all(z.get(k) for k in ("basis","date","source_ref"))

def recover(slot, ratio, scored):
    if finite(slot.get("points")) or slot.get("policy_zero"):
        return "retained"
    if not valid_ratio(ratio):
        return "missing_evidence"
    if ratio["value"] < 0:
        slot.update(policy_zero=True, policy_points=0, status="적자 확인: 정책 0점",
                    origin="approved PER A", source_ref=ratio["source_ref"],
                    evidence=ratio, qualification="published negative PER; not a relative valuation observation")
        return "loss_policy_zero"
    if ratio["value"] == 0:
        return "zero_ratio_unconfirmed"
    if not scored:
        return "peer_shortage"
    if candidate(slot,scored["points"],scored,"approved PER A positive peer recovery",
                 "approved company classification; provider-date peer comparison; archived candidate"):
        return "positive_peer_recovered"
    return "not_admitted"

def summarize(slots):
    actual={k:{**v,"points":None} if v.get("policy_zero") else v for k,v in slots.items()}
    out=summarize_slots(actual)
    pw=sum(z["weight"] for z in slots.values() if z.get("policy_zero"))
    out.update(detail=slots, policy_zero_weight=pw, policy_coverage_pct=out["coverage_pct"]+pw,
               policy_complete=out["coverage_pct"]+pw==100)
    return out

def main():
    archive()
    rows=read(OUT/"archive_candidates.json")
    wr=read("wics/raw_records.json")
    models={r["ticker"]:r["financial_model"] for r in rows}
    if len(rows)!=290 or len(models)!=290 or len({r["ticker"] for r in wr})!=len(wr):
        raise ValueError("universe mismatch")
    for r in wr:
        if r["ticker"] in models:r["financial_model"]=models[r["ticker"]]
    by={r["ticker"]:r for r in wr}
    scores,_=score(wr)
    before=deepcopy(rows)
    counts=Counter(); details=[]
    for r in rows:
        t=r["ticker"];slots=r["base"]["detail"];s=slots["earnings_value"]
        if s["weight"]!=5:raise ValueError("PER weight must be 5")
        z=by.get(t,{}).get("ratios",{}).get("per",{})
        why=recover(s,z,scores.get(t,{}).get("per"))
        counts[why]+=1
        details.append({"ticker":t,"name":r.get("name"),"result":why,"per":z.get("value"),
                        "source_ref":z.get("source_ref"),"peer_count":s.get("evidence",{}).get("peer_count")})
        r["base"]=summarize(slots)
        r["combined"]=combine(r["base"],r["leading"])
        r["combined"]["policy_coverage_pct"]=round(.6*r["base"]["policy_coverage_pct"]+.4*r["leading"]["coverage_pct"],6)
    def totals(rs):
        bases=[summarize(r["base"]["detail"]) for r in rs]
        per=[b["detail"]["earnings_value"] for b in bases]
        n=len(per);a=sum(finite(z.get("points")) and not z.get("policy_zero") for z in per)
        p=sum(bool(z.get("policy_zero")) for z in per)
        return {"actual_per_count":a,"policy_zero_per_count":p,"actual_per_pct":100*a/n,
                "policy_per_pct":100*(a+p)/n,
                "actual_base_pct":sum(b["coverage_pct"] for b in bases)/n,
                "policy_base_pct":sum(b["policy_coverage_pct"] for b in bases)/n,
                "actual_base_complete":sum(b["candidate_all_slots_filled"] for b in bases),
                "policy_base_complete":sum(b["policy_complete"] for b in bases)}
    report={"universe":len(rows),"per_weight":5,"before":totals(before),"after":totals(rows),
            "counts":dict(counts),"details":details,"official_integrated":False,
            "note":"Negative published PER only; zero or unavailable ratio remains missing. Existing observations retained; no production rank, no deploy."}
    write(OUT/"per_a_summary.json",report)
    write(OUT/"per_a_candidates.json",rows)
    print("APPROVED PER A", {k:v for k,v in report.items() if k!="details"},flush=True)

def selftest():
    z={"value":-2,"basis":"published PER","date":"2026-11-27","source_ref":"test"}
    def slot():return {"weight":5,"points":None,"factor":"valuation"}
    s=slot();assert recover(s,z,None)=="loss_policy_zero" and s["points"] is None and s["policy_points"]==0
    assert recover(slot(),{**z,"value":0},None)=="zero_ratio_unconfirmed"
    assert recover(slot(),{},None)=="missing_evidence"
    assert recover(slot(),{**z,"value":3},None)=="peer_shortage"
    s=slot();assert recover(s,{**z,"value":3},{**z,"value":3,"points":2,"peer_count":3})=="positive_peer_recovered"
    a=summarize({"earnings_value":{"weight":5,"points":None,"policy_zero":True},"other":{"weight":95,"points":70}})
    assert a["coverage_pct"]==95 and a["policy_coverage_pct"]==100 and not a["candidate_all_slots_filled"]
    print("PER A selftest passed")

if __name__=="__main__":
    import sys
    if "--selftest" in sys.argv:selftest()
    else:main()
