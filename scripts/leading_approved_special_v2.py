"""Apply approved 10-point financial models to actual archived candidate ledger.
Retain historical evidence; no source cross-check, no mixed definition peer groups.
Missing data remain missing. Separate raw/policy coverage; no final ranks.
"""
import json,re
from pathlib import Path
from collections import Counter,defaultdict
from final_leading_model import APPROVED_SPECIAL_V2,finite,percentile
from leading_full_score_preview import candidate,summarize_slots,combine
from metric_quality import source_check,account_check
from fundamental_candidate import number
from fisis_auto import DIRECT
OUT=Path("audit-special-v2")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def norm(v):return re.sub(r"\s+","",str(v or ""))
def pick(rows,sections,ids,labels=()):
    pool=[r for r in rows if r.get("sj_div") in sections and str(r.get("account_detail") or "").strip() in ("","-")]
    matches=[r for r in pool if r.get("account_id") in ids]
    if not matches:matches=[r for r in pool if norm(r.get("account_nm")) in labels and str(r.get("account_id") or "").startswith(("ifrs","dart_"))]
    if len(matches)!=1:return None
    return matches[0]
def ratio(rows,year,scope,model):
    if not source_check(rows,year,scope):return None,"source_period_scope"
    inc=("IS","CIS")
    if model=="bank_group":
        if scope!="CFS":return None,"bank_group_requires_CFS"
        n=pick(rows,inc,("ifrs-full_InterestRevenueExpense","dart_NetInterestIncome","ifrs-full_NetInterestIncome"),("순이자이익","순이자손익","이자손익"))
        d=pick(rows,("BS",),("ifrs-full_Assets","ifrs_Assets"))
        if not account_check([n,d]):return None,"net_interest_or_assets_missing"
        x,y,z=number(n,"thstrm_amount"),number(d,"thstrm_amount"),number(d,"frmtrm_amount")
        if not all(finite(v) for v in (x,y,z)) or min(y,z)<=0:return None,"invalid_amount"
        value=100*x/((y+z)/2);k="net_interest_assets_pct"
    else:
        n=pick(rows,inc,("ifrs-full_InsuranceServiceResult","dart_InsuranceServiceResult"),("보험서비스손익","보험서비스결과"))
        d=pick(rows,inc,("ifrs-full_InsuranceRevenue","dart_InsuranceRevenue"),("보험수익","보험서비스수익"))
        if not account_check([n,d]):return None,"insurance_result_or_revenue_missing"
        x,y=number(n,"thstrm_amount"),number(d,"thstrm_amount")
        if not all(finite(v) for v in (x,y)) or y<=0:return None,"invalid_amount"
        value=100*x/y;k="insurance_service_margin_pct"
    return {"metric":k,"value":value,"scope":scope,"period":str(year)+"-12","source_ref":"OpenDART receipt "+str(n["rcept_no"]),"account_ids":[n["account_id"],d["account_id"]],"account_labels":[n.get("account_nm"),d.get("account_nm")],"basis":k+"|"+scope+"|"+str(year)},None
def yield_rows(raw):
    out={}
    for r in raw:
        if (r.get("sector"),r.get("table"),r.get("account"),r.get("term"),r.get("status"),r.get("label"))!=("I","SI114","D","Y","received","운용자산이익률"):continue
        p=r.get("response",{});xs=p.get("list")
        if p.get("err_cd")!="000" or str(p.get("total_count"))!="1" or not isinstance(xs,list) or len(xs)!=1 or p.get("date_of_settlement")!="12/31" or str(p.get("unit","")).replace(" ","") not in ("%","원,%") or p.get("description")!=[{"column_id":"a","column_nm":"경영지표"}]:continue
        x=xs[0];cid=r["company"]
        if x.get("finance_cd")!=cid or x.get("finance_nm")!=r.get("name") or x.get("base_month")!="202512" or x.get("account_cd")!="D" or x.get("account_nm")!="운용자산이익률" or "[폐]" in r.get("name",""):continue
        try:v=float(str(x.get("a")).replace(",",""))
        except (ValueError,TypeError):continue
        if not finite(v):continue
        out[cid]={"value":v,"name":r["name"],"company":cid,"metric":"investment_yield_pct","source_ref":"FISIS SI114:D annual 202512 run 45657812226","scope":"regulatory_legal_entity","period":"2025-12"}
    return out
def main():
    OUT.mkdir(exist_ok=True)
    ledger=read("approved/integrated_candidates.json");wics={r["ticker"]:r for r in read("wics/integrated_candidates.json")}
    p=read("base/observations.json");meta=read("replay-source/report.json");src={r["ticker"]:r for r in meta["records"]};year=int(meta["year"])
    models={r["ticker"]:r.get("financial_model") for r in p["stocks"] if not r.get("excluded")}
    targets={t:m for t,m in models.items() if m in APPROVED_SPECIAL_V2}
    if len(ledger)!=290 or set(models)!={r["ticker"] for r in ledger}:raise ValueError("universe mismatch")
    groups=defaultdict(list);new={};gaps=Counter();counts=Counter()
    for t,m in targets.items():
        if m not in ("bank_group","life_insurance","nonlife_insurance"):continue
        path=Path("replay-source/source-rows")/(t+".json");a=src.get(t,{})
        if not path.exists():gaps[m+"|missing_archive"]+=1;continue
        rows=read(path)
        if sorted({str(r.get("rcept_no")) for r in rows})!=a.get("receipts"):gaps[m+"|receipt_mismatch"]+=1;continue
        z,why=ratio(rows,year,a.get("scope"),m)
        if not z:gaps[m+"|"+why]+=1;continue
        sig=(m,z["basis"]);groups[sig].append(z["value"]);new[t,z["metric"]]=(sig,z);counts[m+"|raw_"+z["metric"]]+=1
    yields=yield_rows(read("expanded/records.json"))
    for cid,z in yields.items():
        match=DIRECT.get(cid)
        if not match or match[1]!="nonlife_insurance" or match[0] not in targets or norm(match[2])!=norm(z["name"]):continue
        sig=("nonlife_insurance","FISIS SI114:D annual legal entity");new[match[0],"investment_yield_pct"]=(sig,z);counts["nonlife_insurance|raw_investment_yield_pct"]+=1
    groups[("nonlife_insurance","FISIS SI114:D annual legal entity")]=[z["value"] for z in yields.values()]
    stats=defaultdict(Counter);factors=defaultdict(Counter)
    for r in ledger:
        t=r["ticker"];m=models[t];slots=r["base"]["detail"]
        # Merge independent completed valuation gains without replacing policy or CAGR.
        for k in ("earnings_value","book_value"):
            z=wics[t]["base"]["detail"][k]
            if not finite(slots[k].get("points")) and finite(z.get("points")):slots[k]=z
        if m in APPROVED_SPECIAL_V2:
            old={k:z for k,z in slots.items() if z["factor"]=="industry_relative"}
            slots={k:z for k,z in slots.items() if z["factor"]!="industry_relative"}
            for k,w in APPROVED_SPECIAL_V2[m].items():
                s={"factor":"industry_relative","weight":w,"points":None,"status":"데이터 부족"}
                o=old.get(k,{})
                if finite(o.get("points")) and o.get("weight",0)>0:
                    s={**o,"weight":w,"points":round(w*o["points"]/o["weight"],6)}
                elif (t,k) in new:
                    sig,z=new[t,k];vs=groups[sig];q=percentile(z["value"],vs,False,3)
                    if q is not None:candidate(s,w*q,{**z,"peer_count":len(vs)},"archived approved specialist v2","same definition/period, candidate only")
                    else:gaps[m+"|"+k+"|peer_shortage"]+=1
                slots[k]=s
                stats[m]["total_weight"]+=w
                if finite(s.get("points")):stats[m]["scored_weight"]+=w;stats[m][k+"|scored"]+=1
                else:stats[m][k+"|missing"]+=1
        r["base"]=summarize_slots(slots)
        pw=sum(z["weight"] for z in slots.values() if z.get("policy_zero") and not finite(z.get("points")))
        r["base"]["policy_coverage_pct"]=r["base"]["coverage_pct"]+pw;r["base"]["policy_complete"]=r["base"]["policy_coverage_pct"]==100
        r["combined"]=combine(r["base"],r["leading"])
        for z in slots.values():
            f=factors[z["factor"]];f["total"]+=z["weight"]
            if finite(z.get("points")):f["actual"]+=z["weight"];f["policy"]+=z["weight"]
            elif z.get("policy_zero"):f["policy"]+=z["weight"]
    n=len(ledger);total=sum(s["total_weight"] for s in stats.values());got=sum(s["scored_weight"] for s in stats.values())
    report={"universe":n,"specialist_targets":len(targets),"specialist_weighted_coverage_pct":100*got/total,"by_model":{m:{**v,"coverage_pct":100*v["scored_weight"]/v["total_weight"]} for m,v in stats.items()},"new_raw":dict(counts),"gaps":dict(gaps),"investment_yield_peer_count":len(yields),"actual_factor_coverage_pct":{k:100*v["actual"]/v["total"] for k,v in factors.items()},"policy_factor_coverage_pct":{k:100*v["policy"]/v["total"] for k,v in factors.items()},"actual_base_coverage_pct":sum(r["base"]["coverage_pct"] for r in ledger)/n,"policy_base_coverage_pct":sum(r["base"]["policy_coverage_pct"] for r in ledger)/n,"all_actual_slots_filled":sum(r["base"]["candidate_all_slots_filled"] for r in ledger),"all_policy_slots_filled":sum(r["base"]["policy_complete"] for r in ledger),"official_integrated":False,"note":"40 unclassified financial issuers retained unchanged; not assumed industrial. Approved v2 only, no fallback metric substitution. Mixed-date ledger, no rank/deploy."}
    write(OUT/"summary.json",report);write(OUT/"integrated_candidates.json",ledger);print("APPROVED SPECIAL V2",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
