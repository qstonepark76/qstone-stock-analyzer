"""Recompute only missing approved base slots from dated archived observations.
Derived from the tested DESIGN 05 archive recovery; no sector edits or frozen points.
"""
import copy
from collections import Counter,defaultdict
from pathlib import Path
from datetime import date
from statistics import mean
from final_leading_model import finite,percentile,observed
from v33_official_score_contract import aggregate,combine,FAMILIES,rank_and_grade
from v33_unified_sources import read,write

def recover(rows,old,raw,wics,stamp):
    cut=date.fromisoformat(stamp)
    orig=copy.deepcopy(rows)
    by={r["ticker"]:r for r in rows}
    assert len(by)==len(rows) and all(r["share_type"]=="보통주" for r in rows)
    old={r["ticker"]:r for r in old}
    peer={r["ticker"]:r for r in raw["comparison_peers"]+raw["stocks"]}
    counts=Counter();filled_weight=0;additions=[]
    def add(r,k,e,pool,lower,level,minimum,source_run):
        nonlocal filled_weight
        z=r["base"]["detail"][k]
        assert z["points"] is None and not z.get("policy_zero")
        assert r["ticker"] in pool and finite(e["value"]) and pool[r["ticker"]]==e["value"]
        q=percentile(e["value"],list(pool.values()),lower,minimum)
        assert finite(q) and 0<=q<=1
        evidence={**e,"peer_values":pool,"peer_count":len(pool),"peer_level":level,"lower_better":lower,"archive_run":source_run,"targeted_archive_recovery":True}
        points=round(z["weight"]*q,6)
        z.update(points=points,value=e["value"],source_ref=e["source_ref"],evidence=evidence,policy_zero=False,policy_points=None,status="기존 원천자료 재산출",peer_count=len(pool),peer_level=level)
        filled_weight+=z["weight"];counts[k]+=1
        additions.append({"ticker":r["ticker"],"slot":k,"weight":z["weight"],"points":points,"value":e["value"],"peer_level":level,"peer_count":len(pool),"source_run":source_run,"source_ref":e["source_ref"]})
    # Naver actual four-year annual sales: recalculate CAGR from source values.
    pools=defaultdict(dict);naver={}
    for t,r in by.items():
        o=old.get(t,{})
        if o.get("name")!=r["name"] or o.get("financial_model")!=r["financial_model"]:continue
        e=o.get("base",{}).get("detail",{}).get("sales_cagr",{}).get("evidence") or {}
        annual=e.get("annual_sales") or {};v=e.get("value")
        if not str(e.get("source_ref","")).startswith("https://navercomp.") or e.get("period_end")!=f"{cut.year-1}-12-31" or not e.get("scope"):continue
        try:
            if date.fromisoformat(e["observed_at"][:10])>cut:continue
        except (KeyError,ValueError,TypeError):continue
        start,end=str(cut.year-4),str(cut.year-1)
        if not all(finite(annual.get(str(y))) and annual[str(y)]>0 for y in range(cut.year-4,cut.year)):continue
        val=100*((annual[end]/annual[start])**(1/3)-1)
        if not finite(v) or abs(v-val)>1e-5:continue
        key=(r["financial_model"],e["scope"])
        pools[key][t]=val;naver[t]=({**e,"value":val},key)
    for t,(e,key) in naver.items():
        r=by[t];z=r["base"]["detail"]["sales_cagr"]
        if z["points"] is None and not z.get("policy_zero") and len(pools[key])>=5:
            add(r,"sales_cagr",e,pools[key],False,"same_model_scope",5,46667454733)
    # Existing approved accounting observations and peer populations; no new
    # fallback for a metric already present. Preserve source period and model.
    for t,r in by.items():
        p=peer.get(t,{})
        if p.get("excluded") or p.get("name")!=r["name"] or p.get("financial_model")!=r["financial_model"] or p.get("industry_code")!=r["industry_code"] or r["financial_model"] not in (None,"operating_holding"):continue
        for k in ("operating_return_on_assets","asset_turnover","margin_stability"):
            z=r["base"]["detail"].get(k)
            e=p.get("metrics",{}).get(k,{})
            if not z or z["points"] is not None or z.get("policy_zero") or not observed(e,cut) or e.get("asof")!=f"{cut.year-1}-12-31":continue
            lower=k=="margin_stability"
            if e.get("lower_better")!=lower:continue
            for level in ("exact","wics","parent"):
                pool={}
                for u,y in peer.items():
                    x=y.get("metrics",{}).get(k,{})
                    if y.get("excluded") or y.get("financial_model")!=r["financial_model"] or not observed(x,cut) or any(x.get(key)!=e.get(key) for key in ("basis","metric_id","asof","lower_better")):continue
                    code=str(r.get("industry_code") or "");other=str(y.get("industry_code") or "")
                    if level=="exact":same=bool(code and other==code)
                    elif level=="wics":same=bool(wics.get(t,{}).get("code") and wics.get(t,{}).get("code")==wics.get(u,{}).get("code"))
                    else:same=code.isdigit() and other.isdigit() and len(code)>=2 and len(other)>=2 and code[:2]==other[:2]
                    if same:pool[u]=x["value"]
                if t in pool and len(pool)>=3:
                    add(r,k,e,pool,lower,level,5 if len(pool)>=5 else 3,46051543687);break
    for before,r in zip(orig,rows):
        assert before["ticker"]==r["ticker"] and before["leading"]==r["leading"]
        for k,z in before["base"]["detail"].items():
            n=r["base"]["detail"][k]
            assert (z["weight"],z["factor"])==(n["weight"],n["factor"])
            if finite(z.get("points")):assert n==z
            elif finite(n.get("points")):
                e=n["evidence"]
                assert abs(n["points"]-round(n["weight"]*percentile(e["value"],list(e["peer_values"].values()),e["lower_better"],3),6))<1e-7
        r["base"]=aggregate(r["base"]["detail"]);r["combined"]=combine(r["base"],r["leading"])
    return {"counts":dict(counts),"filled_weight":filled_weight,"filled_slots":len(additions),"additions":additions}

def main():
    root=Path("audit-unified-six")
    meta=read(root/"summary.json");rows=read(root/"records.json");stamp=meta["asof"]
    assert len(rows)==meta["universe"] and stamp==read("audit-fresh-evaluation/summary.json")["asof"]
    before={f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES}
    audit=recover(rows,read("frozen/candidates.json"),read("observations/observations.json"),{r["ticker"]:r.get("wics",{}) for r in read("wics/raw_records.json")},stamp)
    after={f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES}
    assert abs(after["base"]-before["base"]-audit["filled_weight"]/len(rows))<1e-7
    assert after["leading"]==before["leading"]
    audit.update(before=before,after=after,asof=stamp,all_targets_met=all(v>=95 for v in after.values()),production_published=False)
    meta.update(actual_coverage=after,policy_coverage={f:mean(r[f]["policy_coverage"] for r in rows) for f in FAMILIES},actual_complete={f:len(rank_and_grade(rows,f)) for f in FAMILIES},targeted_base_archive_recovery=audit)
    write(root/"records.json",rows);write(root/"summary.json",meta);write(root/"targeted_base_recovery.json",audit)
    print("TARGETED BASE ARCHIVE RECOVERY",__import__("json").dumps({k:v for k,v in audit.items() if k!="additions"},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
