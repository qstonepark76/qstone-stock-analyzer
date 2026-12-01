"""Approved general-company/financial-stability candidate replay.
Recompute industrial slots for all ordinary companies, including identified operating holdings.
Do not preserve former cash-conversion points under the new metric.
"""
import json,re
from pathlib import Path
from collections import Counter,defaultdict
from statistics import pstdev
from final_leading_model import APPROVED_INDUSTRIAL_V3,APPROVED_STABILITY_V3,APPROVED_SPECIAL_V2,finite,percentile
from fundamental_candidate import select,number,derive
from metric_quality import source_check,account_check
from leading_full_score_preview import candidate,summarize_slots,combine
from fisis_auto import DIRECT
from fisis_holding_auto import DIRECT as HOLDING
from leading_specialist_expanded_replay import norm
OUT=Path("audit-classification-v4")
from leading_approved_classification_v4_rules import APPROVED_13, LEGAL, HOLDING_SECURITIES, new_specialty, extend_regulatory_rules
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def industrial(rows):
    a={k:select(rows,k) for k in ("sales","op","assets","cfo","liabilities","equity")}
    out={}
    def val(k,col="thstrm_amount"):return number(a[k],col)
    x,y=val("assets"),val("assets","frmtrm_amount")
    if finite(x) and finite(y) and min(x,y)>0:
        avg=(x+y)/2
        for key,k,scale in (("operating_return_on_assets","op",100),("asset_turnover","sales",1),("cash_assets_return_pct","cfo",100)):
            v=val(k)
            if account_check([a[k],a["assets"]]) and finite(v) and (k!="sales" or v>=0):out[key]=scale*v/avg
    l,e=val("liabilities"),val("equity")
    if account_check([a["liabilities"],a["equity"]]) and finite(l) and finite(e) and l>=0 and e>0:out["stability"]=100*l/e
    c,rev=val("cfo"),val("sales")
    if account_check([a["cfo"],a["sales"]]) and finite(c) and finite(rev) and rev>0:out["cash"]=100*c/rev
    if account_check([a["sales"],a["op"]]):
        z=[]
        for col in ("thstrm_amount","frmtrm_amount","bfefrmtrm_amount"):
            rev,op=val("sales",col),val("op",col)
            if finite(rev) and rev>0 and finite(op):z.append(100*op/rev)
        if len(z)==3:out["margin_stability"]=pstdev(z)
    return out
RULES={
 ("L","SL008","C"):("bank_group","bis_total_capital_pct","BIS기준 자기자본비율","값"),
 ("H","SH112","A"):("life_insurance","impaired_asset_pct","가중부실자산비율","값"),
 ("I","SI112","A"):("nonlife_insurance","impaired_asset_pct","가중부실자산비율","값"),
 ("F","SF209","C"):("securities","liquidity_pct","유동성비율(A/B×100)","금액"),
 ("C","SC010","A"):("card_capital","krw_liquidity_pct","원화 유동성비율","값"),
}
extend_regulatory_rules(RULES)
def regulatory(raw):
    groups=defaultdict(dict);conflicts=set()
    for r in raw:
        rule=RULES.get((r.get("sector"),r.get("table"),r.get("account")))
        if not rule or r.get("term")!="Y" or r.get("status")!="received":continue
        model,k,label,col=rule;p=r.get("response",{});xs=p.get("list")
        if r.get("label")!=label or p.get("err_cd")!="000" or str(p.get("total_count"))!="1" or not isinstance(xs,list) or len(xs)!=1 or p.get("date_of_settlement")!="12/31" or str(p.get("unit","")).replace(" ","") not in ("원,%","%") or p.get("description")!=[{"column_id":"a","column_nm":col}]:continue
        x=xs[0];cid=r.get("company");name=r.get("name")
        if not cid or not name or "[폐]" in name or x.get("finance_cd")!=cid or x.get("finance_nm")!=name or x.get("base_month")!="202512" or x.get("account_cd")!=r["account"] or x.get("account_nm")!=label:continue
        try:v=float(str(x.get("a")).replace(",",""))
        except (ValueError,TypeError):continue
        if not finite(v) or v<0 or (k!="impaired_asset_pct" and v==0) or (k=="impaired_asset_pct" and v>100):continue
        key=(model,k)
        if cid in groups[key] and groups[key][cid]["value"]!=v:conflicts.add((key,cid))
        groups[key][cid]={"value":v,"metric_id":k,"name":name,"company":cid,"ticker":r.get("candidate_ticker"),"source_ref":"FISIS "+r["table"]+":"+r["account"]+" annual 202512 run 45657812226","period":"2025-12","scope":"consolidated_group" if model=="bank_group" else "regulatory_legal_entity"}
    for key,cid in conflicts:groups[key].pop(cid,None)
    return groups
def main():
    OUT.mkdir(exist_ok=True)
    ledger=read("special/integrated_candidates.json");p=read("base/observations.json");meta=read("replay-source/report.json");year=int(meta["year"])
    wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")}
    classified={r["ticker"]:r for r in read("classify/records.json")}
    source={r["ticker"]:r for r in meta["records"]}
    pd=Path("reuse-peers/audit-wider-peers");pm={r["ticker"]:r for r in read(pd/"peers.json")}
    targets={r["ticker"]:r for r in p["stocks"] if not r.get("excluded")}
    if len(ledger)!=290 or set(targets)!={r["ticker"] for r in ledger}:raise ValueError("universe mismatch")
    changes=[];gaps=Counter();counts=Counter();values={};pools=defaultdict(dict);models={}
    for t,r in targets.items():
        m=r.get("financial_model");review=classified.get(t,{});sm=source.get(t,{})
        if m=="financial_unclassified" and review.get("model")=="operating_holding" and review.get("corp_code") and review["corp_code"]==sm.get("corp_code") and sm.get("scope")=="CFS":
            m="operating_holding";changes.append({"ticker":t,"name":r.get("name"),"from":"financial_unclassified","to":"ordinary company / operating holding","identity":review["corp_code"],"classification_evidence":"prior classification review run 45656114003; matched issuer and consolidated source"})
        if m=="financial_unclassified" and t in APPROVED_13:
            corp,new_model=APPROVED_13[t]
            if sm.get("corp_code")!=corp:raise ValueError("approved issuer identity mismatch: "+t)
            changes.append({"ticker":t,"name":r.get("name"),"from":m,"to":new_model or "ordinary company","identity":corp,"classification_evidence":"user approved explicit classification"})
            m=new_model
        models[t]=m
    if any(models.get(t)!=m for t,(_,m) in APPROVED_13.items()):raise ValueError("approved classification mismatch")
    def add(r,peer=False):
        t=r["ticker"];m=r.get("financial_model") if peer else models[t]
        if m not in (None,"operating_holding"):return
        sm=(pm if peer else source).get(t,{})
        scope="CFS" if peer else sm.get("scope");path=(pd/"source-rows" if peer else Path("replay-source/source-rows"))/(t+".json")
        if not path.exists():
            if not peer:gaps["raw_missing"]+=1
            return
        raw=read(path)
        if not source_check(raw,year,scope) or sorted({str(x.get("rcept_no")) for x in raw})!=sm.get("receipts"):
            if not peer:gaps["source_invalid"]+=1
            return
        z=industrial(raw)
        old=r.get("metrics",{}).get("margin_stability",{})
        if "margin_stability" not in z and finite(old.get("value")) and "three_year_op_margin_std_pp" in old.get("basis","") and old.get("verified") is True:
            z["margin_stability"]=old["value"]
        code=str(r.get("industry_code") or "");w=wics.get(t)
        for k,v in z.items():
            evidence={"value":v,"metric_id":k,"scope":scope,"period":str(year)+"-12","source_ref":old["source_ref"] if k=="margin_stability" and "margin_stability" not in industrial(raw) else "OpenDART receipt "+str(raw[0]["rcept_no"])}
            if not peer:values[t,k]=evidence;counts["raw|"+k]+=1
            tail=(k,m,scope,year)
            levels={"all":tail}
            if code:levels["exact"]=(code,*tail)
            if w:levels["wics"]=(w,*tail)
            if code.isdigit() and len(code)>=2:levels["parent"]=(code[:2],*tail)
            for level,key in levels.items():pools[level,key][t]=v
    for r in targets.values():add(r)
    for r in p.get("comparison_peers",[]):add(r,True)
    raw_reg=read("expanded/records.json")
    regs=regulatory(raw_reg)
    specialty=new_specialty(models,targets,source,year,raw_reg,regs)
    def find_reg(t,m):
        k,lower=("bis_total_capital_pct",False) if m=="direct_bank" else APPROVED_STABILITY_V3[m];pool=regs.get((m,k),{})
        if t in HOLDING_SECURITIES:return None
        found=[]
        for cid,z in pool.items():
            known=HOLDING.get(cid) if m=="bank_group" else DIRECT.get(cid)
            if known:
                if m=="bank_group" and known[0]==t and norm(known[1])==norm(z["name"]):found.append(z);continue
                if m!="bank_group" and known[:2]==(t,m) and norm(known[2])==norm(z["name"]):found.append(z);continue
            if (z.get("ticker")==t and norm(z["name"])==norm(targets[t].get("name"))) or (t in LEGAL and norm(z["name"])==norm(LEGAL[t])):found.append(z)
        if len(found)!=1:return None
        q=percentile(found[0]["value"],[z["value"] for z in pool.values()],lower,3)
        return ({**found[0],"peer_count":len(pool),"lower_better":lower},4*q) if q is not None else None
    factors=defaultdict(Counter);slots_stats=defaultdict(Counter)
    changed={x["ticker"] for x in changes}
    for r in ledger:
        t=r["ticker"];m=models[t];old=r["base"]["detail"];slots=dict(old)
        if m in (None,"operating_holding"):
            slots={k:z for k,z in slots.items() if z["factor"]!="industry_relative"}
            for k,w in APPROVED_INDUSTRIAL_V3.items():
                slots[k]={"factor":"industry_relative","weight":w,"points":None,"status":"데이터 부족"}
            # Stability and general-company cash-flow definition must be recomputed
            # for reclassified firms. All industrial relative metrics use new peers.
            keys=list(APPROVED_INDUSTRIAL_V3)+(["stability","cash"] if t in changed else (["stability"] if not finite(old["stability"].get("points")) else []))
            for k in keys:
                if k not in APPROVED_INDUSTRIAL_V3 and t in changed:slots[k]={"factor":"financial","weight":4,"points":None,"status":"데이터 부족"}
                z=values.get((t,k));s=slots[k]
                if not z:gaps[k+"|source_missing"]+=1;continue
                tail=(k,m,z["scope"],year);code=str(targets[t].get("industry_code") or "");wicscode=wics.get(t)
                levels=[("all",tail)] if k not in APPROVED_INDUSTRIAL_V3 else ([("exact",(code,*tail))] if code else [])+([("wics",(wicscode,*tail))] if wicscode else [])+([("parent",(code[:2],*tail))] if code.isdigit() and len(code)>=2 else [])
                for level,key in levels:
                    vals=pools[level,key];q=percentile(z["value"],list(vals.values()),k in ("stability","margin_stability"),3 if k in APPROVED_INDUSTRIAL_V3 else 5)
                    if q is not None:
                        if candidate(s,s["weight"]*q,{**z,"peer_count":len(vals),"peer_level":level},"approved industrial v3","same accounting definition/model/year; candidate",replace=True):counts["scored|"+k]+=1
                        break
                else:gaps[k+"|peer_shortage"]+=1
        elif m in APPROVED_STABILITY_V3 or m=="direct_bank":
            z=find_reg(t,m)
            slots["stability"]={"factor":"financial","weight":4,"points":None,"status":"데이터 부족"}
            if z:candidate(slots["stability"],z[1],z[0],"FISIS stability v3","sector-specific metric; distinct from industry relative slots")
            else:gaps[m+"|stability_missing"]+=1
            if t in APPROVED_13:
                slots={k:z for k,z in slots.items() if z["factor"]!="industry_relative"}
                for k,w in APPROVED_SPECIAL_V2["bank_group" if m=="direct_bank" else m].items():
                    slot={"factor":"industry_relative","weight":w,"points":None,"status":"데이터 부족"}
                    z=specialty.get((t,k))
                    if z:candidate(slot,w*z["fraction"],z,"approved classification v4","same legal entity or same accounting scope; candidate only")
                    else:gaps[m+"|"+k+"|source_or_peer_missing"]+=1
                    slots[k]=slot
        r["financial_model"]=m
        if t in HOLDING_SECURITIES:r["regulatory_scope"]="financial_holding_group; no subsidiary proxy"
        r["base"]=summarize_slots(slots);pw=sum(z["weight"] for z in slots.values() if z.get("policy_zero") and not finite(z.get("points")))
        r["base"]["policy_coverage_pct"]=r["base"]["coverage_pct"]+pw;r["base"]["policy_complete"]=r["base"]["policy_coverage_pct"]==100
        r["combined"]=combine(r["base"],r["leading"])
        for k,z in slots.items():
            f=factors[z["factor"]];f["total"]+=z["weight"];slots_stats[k]["total"]+=1
            if finite(z.get("points")):f["actual"]+=z["weight"];f["policy"]+=z["weight"];slots_stats[k]["scored"]+=1
            elif z.get("policy_zero"):f["policy"]+=z["weight"]
    n=len(ledger);summary={"universe":n,"reclassified_holding_count":sum(x["ticker"] not in APPROVED_13 for x in changes),"new_approved_classification_count":sum(x["ticker"] in APPROVED_13 for x in changes),"new_classification_results":[{"ticker":r["ticker"],"name":r["name"],"model":r["financial_model"],"industry_covered_weight":sum(z["weight"] for z in r["base"]["detail"].values() if z["factor"]=="industry_relative" and finite(z.get("points"))),"missing_industry_slots":[k for k,z in r["base"]["detail"].items() if z["factor"]=="industry_relative" and not finite(z.get("points"))],"stability_scored":finite(r["base"]["detail"]["stability"].get("points"))} for r in ledger if r["ticker"] in APPROVED_13],"remaining_unclassified":sum(m=="financial_unclassified" for m in models.values()),"counts":dict(counts),"gaps":dict(gaps),"regulatory_peer_counts":{"|".join(k):len(v) for k,v in regs.items()},"slot_counts":{k:dict(v) for k,v in slots_stats.items()},"actual_factor_coverage_pct":{k:100*v["actual"]/v["total"] for k,v in factors.items()},"policy_factor_coverage_pct":{k:100*v["policy"]/v["total"] for k,v in factors.items()},"actual_base_coverage_pct":sum(r["base"]["coverage_pct"] for r in ledger)/n,"policy_base_coverage_pct":sum(r["base"]["policy_coverage_pct"] for r in ledger)/n,"all_actual_slots_filled":sum(r["base"]["candidate_all_slots_filled"] for r in ledger),"all_policy_slots_filled":sum(r["base"]["policy_complete"] for r in ledger),"official_integrated":False,"note":"All 13 explicitly approved mappings use matched issuer identity; securities holding groups require their own regulatory data. Direct banks are not compared to holding groups. Industrial cash-return ratio is a new metric, not old cash-conversion coverage. Other previous factor points retained pending full same-date recomputation. No deploy."}
    write(OUT/"reclassified.json",changes);write(OUT/"summary.json",summary);write(OUT/"integrated_candidates.json",ledger);print("APPROVED CLASSIFICATION V4",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
