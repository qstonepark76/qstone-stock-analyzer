"""Replay direct annual revenue and approved outlook zero policy on actual ledger.
Observed-data and policy-calculable coverage are deliberately separate.
"""
import json
from pathlib import Path
from collections import Counter,defaultdict
from final_leading_model import finite,percentile
from leading_direct_financial import number
from leading_full_score_preview import candidate,summarize_slots,combine
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def annual_sales(raw,year=2025):
    rows=raw.get("JsonData",[]) if isinstance(raw,dict) else []
    if not isinstance(rows,list):return None
    values={};scopes=set()
    for y in range(year-3,year+1):
        rs=[r for r in rows if isinstance(r,dict) and r.get("YYMM")==f"{y}.12(A)"]
        if len(rs)!=1:return None
        v=number(rs[0].get("SALES"));scope=rs[0].get("MAIN")
        if not finite(v) or v<=0 or not scope:return None
        values[y]=v;scopes.add(scope)
    if len(scopes)!=1:return None
    return {"value":100*((values[year]/values[year-3])**(1/3)-1),"annual_sales":values,"scope":next(iter(scopes)),"period_end":f"{year}-12-31","basis":"provider actual annual revenue, four years, same displayed accounting scope"}
def main():
    out=Path("audit-approved-base");out.mkdir(exist_ok=True)
    ledger=read("net/integrated_candidates.json");p=read("base/observations.json")
    models={r["ticker"]:r.get("financial_model") for r in p["stocks"] if not r.get("excluded")}
    if len(ledger)!=290 or set(models)!={r["ticker"] for r in ledger}:raise ValueError("universe mismatch")
    groups=defaultdict(list);sales={};counts=Counter();unknown=Counter()
    for r in ledger:
        t=r["ticker"];file=Path("expanded/raw")/(t+"-annual.json")
        if file.exists():
            src=read(file);z=annual_sales(src.get("payload"))
            if z:
                z.update(source_ref=src["source"]+"?cmp_cd="+t+"&flag=2",observed_at=src["observed_at"])
                key=(models[t],z["scope"]);groups[key].append(z["value"]);sales[t]=(z,key);counts["cagr_raw"]+=1
        if "roic" in r["base"]["detail"]:unknown[str(models[t])]+=1
    factors=defaultdict(Counter);policy_counts=Counter()
    for r in ledger:
        t=r["ticker"];slots=r["base"]["detail"]
        if t in sales:
            z,key=sales[t];q=percentile(z["value"],groups[key],False)
            if q is not None:
                counts["cagr_peer_scored"]+=1
                if candidate(slots["sales_cagr"],3*q,{**z,"peer_count":len(groups[key])},"Naver annual actual sales archive","four annual actual periods; same source scope/model, not official snapshot"):
                    counts["cagr_added"]+=1
        for k in ("rating","upside","target_revision"):
            s=slots[k];actual=s.get("evidence",{}).get("value",s.get("value"))
            if not finite(s.get("points")):
                s.update(policy_points=0,policy_zero=True,policy_reason="자료 미확보: 사용자 승인 0점")
                policy_counts[k+"|missing_zero"]+=1
            elif finite(actual) and ((k=="upside" and actual<=0) or (k=="target_revision" and actual==0)):
                s.update(points=0,policy_points=0,policy_zero=False,policy_reason="실제 상승여력 없음 또는 목표주가 변경 없음")
                policy_counts[k+"|observed_zero"]+=1
            elif finite(s.get("points")) and not finite(actual):
                policy_counts[k+"|raw_value_not_in_ledger"]+=1
        r["base"]=summarize_slots(slots)
        policy_weight=sum(s["weight"] for s in slots.values() if s.get("policy_zero") and not finite(s.get("points")))
        r["base"]["policy_coverage_pct"]=r["base"]["coverage_pct"]+policy_weight
        r["base"]["policy_complete"]=r["base"]["policy_coverage_pct"]==100
        r["combined"]=combine(r["base"],r["leading"])
        for z in slots.values():
            f=factors[z["factor"]];f["total"]+=z["weight"]
            if finite(z.get("points")):f["observed"]+=z["weight"];f["policy"]+=z["weight"]
            elif z.get("policy_zero"):f["policy"]+=z["weight"]
    n=len(ledger)
    summary={"universe":n,"counts":dict(counts),"policy_counts":dict(policy_counts),"roic_remaining_by_model":dict(unknown),
      "actual_base_coverage_pct":sum(r["base"]["coverage_pct"] for r in ledger)/n,"policy_base_coverage_pct":sum(r["base"]["policy_coverage_pct"] for r in ledger)/n,
      "actual_factor_coverage_pct":{k:100*v["observed"]/v["total"] for k,v in factors.items()},"policy_factor_coverage_pct":{k:100*v["policy"]/v["total"] for k,v in factors.items()},
      "all_actual_slots_filled":sum(r["base"]["candidate_all_slots_filled"] for r in ledger),"all_policy_slots_filled":sum(r["base"]["policy_complete"] for r in ledger),"official_integrated":False,
      "note":"CAGR recovered from archived Naver detailed consensus annual actual table as fallback, not detailed statement endpoint. Policy zeros do not count as acquired data. Other factors unchanged. Mixed-date candidate ledger."}
    write(out/"summary.json",summary);write(out/"integrated_candidates.json",ledger);print("APPROVED BASE RECOVERY",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
