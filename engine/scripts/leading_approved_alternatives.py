"""Approved alternatives: evidence-only audit, never modifies operating ranks."""
import json
from collections import Counter,defaultdict
from pathlib import Path
from datetime import date
from statistics import median
from copy import deepcopy
from final_leading_model import finite,percentile,curve
from leading_industry_consensus_cd import read,write
from leading_full_score_preview import candidate,summarize_slots,combine
from leading_per_policy_a import summarize
from leading_final_coverage_audit import report
from leading_true_cagr import annual_sales
from fundamental_candidate import derive
from leading_fundamental_inputs import receipt_day
from metric_quality import source_check
from leading_approved_classification_v4_rules import HOLDING_SECURITIES
OUT=Path("audit-approved-alternatives")
def summarize_rows(rows):
    for r in rows:
        r["base"]=summarize(r["base"]["detail"]);r["leading"]=summarize_slots(r["leading"]["detail"]);r["combined"]=combine(r["base"],r["leading"])
def slots_report(rows):
    c=defaultdict(Counter);f=defaultdict(Counter)
    for r in rows:
        for family in ("base","leading"):
            for k,z in r[family]["detail"].items():
                a=c[family+"|"+k];b=f[family+"|"+z["factor"]];w=z["weight"]
                a["total"]+=1;b["total_weight"]+=w
                if finite(z.get("points")) and not z.get("policy_zero"):a["scored"]+=1;b["scored_weight"]+=w
                if z.get("alternative_metric"):a["alternative"]+=1;b["alternative_weight"]+=w
                if z.get("policy_zero"):a["policy_zero"]+=1
    return {"slots":{k:{**v,"pct":100*v["scored"]/v["total"]} for k,v in c.items()},"factors":{k:{**v,"pct":100*v["scored_weight"]/v["total_weight"]} for k,v in f.items()}}
def add(s,points,e,metric):
    if finite(s.get("points")) and not s.get("policy_zero"):return False
    if not candidate(s,points,e,"approved alternative: "+metric,"alternative metric, not original observation",replace=bool(s.get("policy_zero"))):return False
    s.pop("policy_zero",None);s.pop("policy_points",None);s["alternative_metric"]=metric
    return True
def main():
    OUT.mkdir(exist_ok=True)
    rows=read("final/final_coverage_candidates.json");ids={r["ticker"] for r in rows};assert len(ids)==len(rows)==290
    for p,fam,keys in (("market/market_candidates.json","leading",["industry_relative_return"]),("specialist/specialist_candidates.json","base",["ncr_pct","regulatory_leverage_pct"])):
        x={r["ticker"]:r for r in read(p)};assert set(x)==ids
        for r in rows:
            for k in keys:
                s=r[fam]["detail"].get(k);z=x[r["ticker"]][fam]["detail"].get(k)
                if s and z and not finite(s.get("points")) and finite(z.get("points")):r[fam]["detail"][k]=deepcopy(z)
    summarize_rows(rows);before=report(rows);before_detail=slots_report(rows);counts=Counter()
    obs=read("observations/observations.json");cutoff=date.fromisoformat(obs["asof"]);stamp=obs["asof"].replace("-","")
    meta=read("replay-source/report.json");year=int(meta["year"]);md={r["ticker"]:r for r in meta["records"]}
    u=read("replay-source/universe.json");caps={r["ticker"]:r.get("market_cap") for r in u["stocks"]}
    wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")}
    by={r["ticker"]:r for r in obs["stocks"]};models={r["ticker"]:r.get("financial_model") for r in rows}
    pools=defaultdict(dict);annual={}
    def groups(t,metric,scope):
        code=str(by[t].get("industry_code") or "");m=models[t]
        return [(metric,level,k,m,scope) for level,k in (("exact",code),("wics",wics.get(t)),("parent",code[:2] if code.isdigit() and len(code)>=2 else None)) if k]
    for t in sorted(ids):
        m=md.get(t,{});scope=m.get("scope");p=Path("replay-source/source-rows")/(t+".json")
        if not p.exists():continue
        raw=read(p)
        if not source_check(raw,year,scope):continue
        receipt=str(raw[0]["rcept_no"]);d=receipt_day(receipt)
        if not d or d>cutoff or [receipt]!=m.get("receipts"):continue
        vals=derive(raw,year,scope,caps.get(t),models[t]);z={}
        sales=annual_sales(raw,year,scope,cutoff)
        if sales and year in sales["values"] and year-2 in sales["values"]:
            z["two_year_sales_cagr"]=100*((sales["values"][year]/sales["values"][year-2])**.5-1)
        if models[t] in (None,"operating_holding"):
            # Identical frozen annual denominator for each separate peer pool.
            for k in ("per","psr"):
                v=vals.get(k,{})
                if finite(v.get("value")) and v["value"]>0:z[k]=v["value"]
        annual[t]={"values":z,"scope":scope,"receipt":receipt,"profit_state":vals.get("profit_state"),"date":obs["asof"]}
        for k,v in z.items():
            for g in groups(t,k,scope):pools[g][t]=v
    for r in rows:
        t=r["ticker"];a=annual.get(t,{});v=a.get("values",{});scope=a.get("scope");b=r["base"]["detail"]
        for k,field in (("sales_cagr","two_year_sales_cagr"),("earnings_value","per" if a.get("profit_state")!="loss" else "psr")):
            s=b[k]
            if finite(s.get("points")) and not s.get("policy_zero"):continue
            if not finite(v.get(field)):continue
            # PSR is not admitted ahead of a verified EV/EBITDA check;
            # report its feasible coverage as a conditional candidate.
            for g in groups(t,field,scope):
                pool=pools[g];q=percentile(v[field],list(pool.values()),field in ("per","psr"),3)
                if q is None:continue
                e={**a,"value":v[field],"source_ref":"OpenDART receipt "+a["receipt"]+" + frozen market capitalization","peer_tickers":sorted(pool),"peer_level":g[1]}
                if field=="psr":
                    r["psr_conditional_candidate"]={**e,"points":s["weight"]*q};counts["psr_conditional_pending_ev"]+=1
                elif add(s,s["weight"]*q,e,field):counts[field]+=1
                break
    # Candidate parent price groups only with identical ordinary/specialist model and KSIC parent.
    # Economic similarity requires approval of each candidate group, not merely code match.
    prices=defaultdict(dict);days=sorted(x.stem for x in Path("data/index_history").glob("*.json") if x.stem.isdigit() and x.stem<=stamp)[-21:];bench=None
    if len(days)==21 and days[-1]==stamp:
        a,b=[read("data/index_history/"+d+".json").get("close") for d in (days[0],days[-1])]
        if finite(a) and finite(b) and min(a,b)>0:bench=100*(b/a-1)
    def parent(r):
        c=str(r.get("industry_code") or "")
        return (c[:2],models.get(r["ticker"],r.get("financial_model"))) if c.isdigit() and len(c)>=2 else None
    for r in obs["stocks"]+obs.get("comparison_peers",[]):
        z=r.get("metrics",{}).get("momentum_20d",{});g=parent(r)
        if g and not r.get("excluded") and z.get("verified") is True and z.get("asof")==obs["asof"] and finite(z.get("value")):prices[g][r["ticker"]]=z["value"]
    for r in rows:
        t=r["ticker"];s=r["leading"]["detail"]["industry_relative_return"];g=parent(by[t])
        if not finite(s.get("points")) and g and len(prices[g])>=5 and bench is not None:
            r["parent_price_conditional_candidate"]={"value":median(prices[g].values())-bench,"peer_tickers":sorted(prices[g]),"parent":g,"date":obs["asof"],"reason":"economic similarity review required"};counts["parent_price_conditional"]+=1
        if t in HOLDING_SECURITIES:
            r["approved_holding_model"]={"capital_adequacy":6,"double_leverage":4,"status":"own group definition and peer evidence required"}
    summarize_rows(rows);result={"universe":len(rows),"before":before,"after":report(rows),"before_detail":before_detail,"after_detail":slots_report(rows),"counts":dict(counts),"official_integrated":False,"note":"Separate original and alternative evidence. Archived candidate ledger has mixed original dates; no same-cutoff official claim. Conditional PSR, parent price and holding slots not counted."}
    write(OUT/"summary.json",result);write(OUT/"candidates.json",rows)
    print("APPROVED ALTERNATIVE ANNUAL SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
