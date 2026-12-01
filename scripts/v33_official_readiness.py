"""Official release readiness: fail closed on missing temporal evidence.
Frozen candidates remain unchanged. A historical result needs independently
reconstructed source vintages, not a relabelled current ledger.
"""
import json,re,math
from pathlib import Path
from datetime import date
from collections import Counter,defaultdict
from final_leading_model import BASE,APPROVED_SPECIAL_V2,APPROVED_INDUSTRIAL_V3,finite
from v33_official_score_contract import normalize_rows,rank_and_grade,normalize_slot,FAMILIES
OUT=Path("audit-official-readiness")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
LEADING={"earnings":{"op_revision_30d":10,"forecast_persistence":8,"target_consensus_monthly_revision":6,"earnings_surprise":6},"flows":{"foreign_acceleration":10,"institution_acceleration":10,"joint_buy":5},"price":{"relative_acceleration":8,"turnover_growth":7,"breakout":5},"industry":{"industry_relative_return":8,"industry_earnings_revision":7},"headroom":{"revision_price_gap":6,"overheat":4}}
def expected(model,family):
    if family=="leading":return LEADING
    industry=APPROVED_SPECIAL_V2.get("bank_group" if model=="direct_bank" else model) if model not in (None,"operating_holding") else APPROVED_INDUSTRIAL_V3
    if industry is None:raise ValueError("unclassified model "+str(model))
    return {**BASE,"industry_relative":industry}
def day(v):
    try:return date.fromisoformat(str(v)[:10])
    except (ValueError,TypeError):return None
def actual(s):return finite(s.get("points")) and not s.get("policy_zero")
def dated(s,cutoff,market):
    e=s.get("evidence") or {}
    # Observation timestamp differs from disclosure availability.
    obs=day(e.get("asof") or e.get("date") or s.get("snapshot_date"))
    avail=day(e.get("available_on") or e.get("published_at") or s.get("available_on"))
    if not obs:return "observation_date_missing"
    if obs>cutoff:return "observation_after_cutoff"
    if not avail:return "availability_missing"
    if avail>cutoff or avail<obs:return "availability_ineligible"
    if market and obs!=cutoff:return "market_window_wrong_end"
    if not s.get("source_ref"):return "source_missing"
    if s.get("provisional"):return "provisional_requires_recompute"
    # No official admission from a candidate-only ledger without recompute certificate.
    return "recompute_certificate_missing"
def main():
    OUT.mkdir(exist_ok=True);rows=read("frozen/candidates.json");obs=read("observations/observations.json");cutoff=date.fromisoformat(obs["asof"]);assert len(rows)==len({r["ticker"] for r in rows})==290
    from collections import defaultdict
    by={r["ticker"]:r for r in obs["stocks"]};prices={r["ticker"]:r for r in read("data/history/"+cutoff.strftime("%Y%m%d")+".json")}
    issues=[];counts=Counter();time=defaultdict(Counter);slots=defaultdict(Counter);identity=[]
    complete=Counter();candidate_scores=defaultdict(list)
    for r in rows:
        t=r["ticker"];m=r.get("financial_model");p=prices.get(t,{});o=by.get(t,{})
        if not p or not o:identity.append({"ticker":t,"name":r.get("name"),"reason":"archive identity missing"})
        elif r.get("name")!=p.get("name") or r.get("name")!=o.get("name"):identity.append({"ticker":t,"name":r.get("name"),"market_name":p.get("name"),"observation_name":o.get("name"),"reason":"archived name mismatch"})
        if not re.fullmatch(r"[0-9A-Z]{6}",t):identity.append({"ticker":t,"reason":"invalid security code"})
        for f in ("base","leading"):
            d=r[f]["detail"];w=expected(m,f);contract={k:(g,n) for g,ks in w.items() for k,n in ks.items()}
            if set(d)!=set(contract):issues.append({"ticker":t,"family":f,"missing":sorted(set(contract)-set(d)),"extra":sorted(set(d)-set(contract))})
            for k,z in d.items():
                if (z["factor"],z["weight"])!=contract.get(k):issues.append({"ticker":t,"family":f,"slot":k,"reason":"factor_or_weight_mismatch"})
                if z.get("points") is not None and (not finite(z["points"]) or not 0<=z["points"]<=z["weight"]+1e-6):issues.append({"ticker":t,"family":f,"slot":k,"reason":"invalid_points"})
                try:normalize_slot(k,z)
                except ValueError:issues.append({"ticker":t,"family":f,"slot":k,"reason":"invalid_policy_representation"})
                if not actual(z):continue
                counts["actual_slots"]+=1
                if z.get("alternative_metric"):counts["alternative_slots"]+=1
                market=z["factor"] in ("momentum","foreign_flow","institution_flow","flows","price") or k=="industry_relative_return"
                reason=dated(z,cutoff,market);time[f][reason]+=1;slots[f+"|"+k][reason]+=1
            if sum(z["weight"] for z in d.values())!=100:issues.append({"ticker":t,"family":f,"reason":"model_weight_not_100"})
            if all(actual(z) for z in d.values()):
                complete[f]+=1;candidate_scores[f].append((sum(z["points"] for z in d.values()),t,r.get("name")))
        if all(actual(z) for f in ("base","leading") for z in r[f]["detail"].values()):
            complete["combined"]+=1
            candidate_scores["combined"].append((.6*sum(z["points"] for z in r["base"]["detail"].values())+.4*sum(z["points"] for z in r["leading"]["detail"].values()),t,r.get("name")))
    contract_breakdown=Counter((x["family"],x.get("slot") or ",".join(x.get("missing",[]))+" -> "+",".join(x.get("extra",[])),x.get("reason","slot_set_mismatch")) for x in issues)
    distributions={}
    for k,v in candidate_scores.items():
        x=sorted(a[0] for a in v);n=len(x)
        distributions[k]={"count":n,"min":x[0],"median":(x[(n-1)//2]+x[n//2])/2,"max":x[-1],"absolute_bands":{str(b):sum(z>=b for z in x) for b in (60,70,80,90)}}
    normalized=normalize_rows(rows)
    normalized_count=sum(z.get("policy_zero",False) for r in normalized for f in ("base","leading") for z in r[f]["detail"].values())
    assert normalized_count==143
    assert [sum(r[f]["coverage"]==100 for r in normalized) for f in FAMILIES]==[198,208,184]
    n=len(normalized)
    averages={f:{k:sum(r[f][k] for r in normalized)/n for k in ("coverage","policy_coverage")} for f in FAMILIES}
    for f,a,p in (("base",95.07241379310345,96.05862068965517),("leading",96.34137931034483,96.34137931034483),("combined",95.58,96.17172413793104)):
        assert abs(averages[f]["coverage"]-a)<1e-7 and abs(averages[f]["policy_coverage"]-p)<1e-7
    grades={f:rank_and_grade(normalized,f) for f in FAMILIES}
    for f in FAMILIES:
        prior=sorted(candidate_scores[f],key=lambda x:(-x[0],x[1]));assert [(x[1],x[0]) for x in prior]==[(x["ticker"],x["score"]) for x in grades[f]]
    grade_counts={f:dict(Counter(x["grade"] for x in rr)) for f,rr in grades.items()}
    write(OUT/"candidate_grade_preview.json",{"official_ranking":False,"asof":cutoff.isoformat(),"records":grades})
    result={"policy_zero_normalized":normalized_count,"coverage_after_normalization":averages,"grade_C_candidate_distribution":grade_counts,"grade_C_policy_approved":True,"frozen_run":46667454733,"asof":cutoff.isoformat(),"count":len(rows),"complete_candidate_counts":dict(complete),"contract_issues":issues,"contract_breakdown":[{"family":f,"slot":k,"reason":why,"count":n} for (f,k,why),n in contract_breakdown.most_common()],"archived_identity_issues":identity,"counts":dict(counts),"date_eligibility":{k:dict(v) for k,v in time.items()},"date_by_slot":{k:dict(v) for k,v in slots.items()},"score_distribution":distributions,"official_recommendation_ready":False,"official_rank_count":0,"historical_backtest_required_for_release":False,"fresh_evaluation_required":True,"candidate_grade_only":True,"forward_tracking_required":True,"blocking":["current security identity and listing scope confirmation","common-date raw observation and publication dates","same-date recompute of approved alternative metrics","prospective tracking integration not yet verified"],"note":"Candidate ledger is not a point-in-time score engine output. Date and slot contract audit only; no official rank promoted."}
    write(OUT/"summary.json",result)
    print("OFFICIAL READINESS SUMMARY",json.dumps({**result,"date_by_slot":"see artifact","contract_issues":len(issues),"archived_identity_issues":len(identity)},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
