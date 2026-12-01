"""Candidate-only final coverage audit: PER A, industry C, margin and industry price recovery.
Preserve three annual margins, same issuer/scope/currency/accounts and frozen price cutoff.
No zero imputation, no production score or rank.
"""
from collections import defaultdict,Counter
from datetime import date
from pathlib import Path
from statistics import median
import time, requests
from final_leading_model import finite,percentile,curve
from leading_industry_margin_recovery import annual_margins,combine as merge_margins
from leading_true_cagr import fetch,DART_KEY
from leading_per_policy_a import main as per_main,summarize
from leading_industry_consensus_cd import OUT,read,write
from leading_full_score_preview import candidate,summarize_slots,combine
from leading_recovery_experiment import stats

def industry_price(targets,observations,wics,asof,benchmark,min_count=3):
    pools=defaultdict(dict)
    for r in observations:
        t=r["ticker"];z=r.get("metrics",{}).get("momentum_20d",{})
        if not r.get("excluded") and wics.get(t) and z.get("asof")==asof and z.get("verified") is True and finite(z.get("value")):
            pools[wics[t]][t]=z["value"]
    return {t:{"value":median(pools[wics[t]].values())-benchmark,"date":asof,
               "peer_count":len(pools[wics[t]]),"peer_tickers":sorted(pools[wics[t]]),
               "source_ref":"frozen adjusted stock returns + KOSPI close archive + exact WICS",
               "basis":"20 trading-day median WICS price return minus KOSPI return; min 3, preferred 5; not official total-return index"}
            for t in targets if finite(benchmark) and wics.get(t) and len(pools[wics[t]])>=min_count}

def margin_recovery(rows,p,wics):
    meta=read("replay-source/report.json");year=int(meta["year"]);cutoff=date.fromisoformat(p["asof"])
    tm={r["ticker"]:r for r in meta["records"]}
    pd=Path("reuse-peers/audit-wider-peers");pm={r["ticker"]:r for r in read(pd/"peers.json")}
    models={r["ticker"]:r["financial_model"] for r in rows}
    targets={r["ticker"]:r for r in p["stocks"] if r["ticker"] in models}
    obs=list(targets.values())+[r for r in p.get("comparison_peers",[]) if r["ticker"] not in targets]
    need={r["ticker"] for r in rows if "margin_stability" in r["base"]["detail"] and not finite(r["base"]["detail"]["margin_stability"].get("points"))}
    values={};pools=defaultdict(dict);counts=Counter();session=requests.Session();stop=False
    def levels(r,m,scope):
        code=str(r.get("industry_code") or "");w=wics.get(r["ticker"])
        return [(kind,key,m,scope,year) for kind,key in (("exact",code),("wics",w),("parent",code[:2] if code.isdigit() and len(code)>=2 else None)) if key]
    def load(r,online=False):
        nonlocal stop
        t=r["ticker"];peer=t not in targets;m=models.get(t) if not peer else r.get("financial_model")
        if m not in (None,"operating_holding"):return
        md=(pm if peer else tm).get(t,{});scope="CFS" if peer else md.get("scope")
        if scope not in ("CFS","OFS"):return
        path=(pd/"source-rows" if peer else Path("replay-source/source-rows"))/(t+".json")
        parts=[]
        if path.exists():
            a=annual_margins(read(path),year,scope,cutoff)
            if a and [a["receipt"]]==md.get("receipts"):parts.append(a)
        # Preserve exact three-year definition. A missing newest filing must
        # be recovered before using older comparative numbers.
        if not parts and online and DART_KEY and md.get("corp_code") and not stop and counts["requests"]<160:
            try:
                counts["requests"]+=1;raw,err=fetch(session,md["corp_code"],year,scope)
                stop=err=="stop"
                if raw:
                    a=annual_margins(raw,year,scope,cutoff)
                    if a:parts.append(a)
            except (requests.RequestException,ValueError,TypeError):counts["request_error"]+=1
            finally:time.sleep(.3)
        if not parts:return
        for y in (year-1,year-2):
            path=Path("prior/recovered-prior")/(t+".json")
            if y==year-1 and path.exists():
                a=annual_margins(read(path),y,scope,cutoff)
                if a:parts.append(a)
            if merge_margins(parts,year):break
            if online and DART_KEY and md.get("corp_code") and not stop and counts["requests"]<160:
                try:
                    counts["requests"]+=1;raw,err=fetch(session,md["corp_code"],y,scope)
                    stop=err=="stop"
                    if raw:
                        a=annual_margins(raw,y,scope,cutoff)
                        if a:parts.append(a)
                except (requests.RequestException,ValueError,TypeError):counts["request_error"]+=1
                finally:time.sleep(.3)
        z=merge_margins(parts,year)
        if not z:
            old=r.get("metrics",{}).get("margin_stability",{})
            if old.get("verified") is True and finite(old.get("value")) and old.get("basis")==f"{year}|{scope}|three_year_op_margin_std_pp" and old.get("source_ref"):
                z={"value":old["value"],"source_ref":old["source_ref"]}
            else:return
        evidence={**z,"scope":scope,"period":f"{year}-12","source_ref":z.get("source_ref") or "OpenDART receipts "+" ".join(z["receipts"])}
        values[t]=evidence
        for k in levels(r,m,scope):pools[k][t]=z["value"]
    for r in obs:load(r)
    for t in sorted(need):
        if t not in values:load(targets[t],True)
    # Target same-industry comparison-only peers where samples are too small.
    sparse=set()
    for t in need & values.keys():
        z=values[t];ks=levels(targets[t],models[t],z["scope"])
        if not any(len(pools[k])>=3 for k in ks):sparse.update(ks)
    for r in obs:
        t=r["ticker"]
        if t not in targets and t not in values and any(k in sparse for k in levels(r,r.get("financial_model"),"CFS")):load(r,True)
    for r in rows:
        t=r["ticker"];slot=r["base"]["detail"].get("margin_stability");z=values.get(t)
        if slot is None or not z:continue
        for k in levels(targets[t],models[t],z["scope"]):
            pool=pools[k];q=percentile(z["value"],list(pool.values()),True,3)
            if q is None:continue
            missing=not finite(slot.get("points"))
            if candidate(slot,slot["weight"]*q,{**z,"peer_count":len(pool),"peer_level":k[0],"peer_tickers":sorted(pool)},
                         "three-year margin recovery","same model, annual period, accounting scope and industry; no two-year proxy",replace=True):
                counts["new_margin" if missing else "recomputed_margin"]+=1
            break
    return dict(counts)

def report(rows):
    bases=[summarize(r["base"]["detail"]) for r in rows];n=len(rows)
    def slot(key,model):
        a=[r[model]["detail"][key] for r in rows if key in r[model]["detail"]]
        count=sum(finite(z.get("points")) and not z.get("policy_zero") for z in a)
        pol=sum(bool(z.get("policy_zero")) for z in a)
        return {"scored":count,"total":len(a),"actual_pct":100*count/len(a),"policy_pct":100*(count+pol)/len(a)}
    b=sum(z["coverage_pct"] for z in bases)/n;bp=sum(z["policy_coverage_pct"] for z in bases)/n
    l=stats(rows)
    return {"base_actual_pct":b,"base_policy_pct":bp,"leading":l,
            "combined_actual_pct":.6*b+.4*l["leading_coverage_pct"],"combined_policy_pct":.6*bp+.4*l["leading_coverage_pct"],
            "margin":slot("margin_stability","base"),"per":slot("earnings_value","base"),
            "industry_price":slot("industry_relative_return","leading"),"industry_earnings":slot("industry_earnings_revision","leading"),
            "base_actual_complete":sum(z["candidate_all_slots_filled"] for z in bases),"base_policy_complete":sum(z["policy_complete"] for z in bases)}

def main():
    per_main();rows=read(OUT/"per_a_candidates.json")
    p=read("observations/observations.json");wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")}
    before=report(rows);asof=p["asof"];stamp=asof.replace("-","")
    days=sorted(x.stem for x in Path("data/index_history").glob("*.json") if x.stem.isdigit() and x.stem<=stamp)[-21:]
    bench=None
    if len(days)==21 and days[-1]==stamp:
        a,b=[read("data/index_history/"+d+".json").get("close") for d in (days[0],days[-1])]
        if finite(a) and finite(b) and min(a,b)>0:bench=100*(b/a-1)
    target_ids={r["ticker"] for r in rows};obs=[r for r in p["stocks"] if r["ticker"] in target_ids]
    obs += [r for r in p.get("comparison_peers",[]) if r["ticker"] not in target_ids]
    price=industry_price(target_ids,obs,wics,asof,bench)
    for r in rows:
        e=price.get(r["ticker"]);s=r["leading"]["detail"]["industry_relative_return"]
        if e:candidate(s,s["weight"]*curve("industry_relative_return",e["value"]),e,"approved industry price expansion","exact WICS, same cutoff; min 3",replace=True)
    counts=margin_recovery(rows,p,wics)
    for r in rows:
        r["base"]=summarize(r["base"]["detail"]);r["leading"]=summarize_slots(r["leading"]["detail"])
        r["combined"]=combine(r["base"],r["leading"])
        r["combined"]["policy_coverage_pct"]=.6*r["base"]["policy_coverage_pct"]+.4*r["leading"]["coverage_pct"]
    result={"universe":len(rows),"before":before,"after":report(rows),"margin_recovery":counts,"official_integrated":False,
            "note":"Archived C and PER A candidate plus exact-WICS price min3 and same-three-year margin recovery. Fresh D forecast date not mixed. No production ranking."}
    write(OUT/"final_coverage_summary.json",result);write(OUT/"final_coverage_candidates.json",rows)
    import json
    print("FINAL COVERAGE AUDIT",json.dumps(result,ensure_ascii=False),flush=True)

if __name__=="__main__":main()
