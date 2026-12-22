"""Rank the latest policy-admitted ledger by existing factor points and WICS sector.
No new score observations or weight changes. No production publication.
"""
from collections import Counter,defaultdict
from pathlib import Path
from v33_unified_sources import read,write
from v33_official_score_contract import finite,grade,FAMILIES
from v33_official_readiness import expected
from v33_strategy_eligibility_b import observed_score
import json
FACTORS={"financial":20,"growth":20,"valuation":10,"momentum":10,"foreign_flow":10,"institution_flow":10}
def build(rows,status,core,wics):
    by={r["ticker"]:r for r in rows}
    assert len(by)==len(rows)==len(status)
    full={};top={};sectors=defaultdict(list);unclassified=[]
    for f,w in FACTORS.items():
        rr=[]
        for t,r in by.items():
            if not status[t]["base"]["eligible"] or not status[t]["base"]["ranking_ready"]:continue
            ds=[z for z in r["base"]["detail"].values() if z["factor"]==f]
            assert sum(z["weight"] for z in ds)==w
            actual=[z for z in ds if finite(z["points"])]
            if not actual:continue
            p=sum(z["points"] for z in actual);c=sum(z["weight"] for z in actual)
            assert 0<=p<=c<=w
            rr.append({"ticker":t,"name":r["name"],"points":p,"weight":w,"coverage":100*c/w,"score":100*p/w})
        rr.sort(key=lambda x:(-x["points"],x["ticker"]))
        for i,x in enumerate(rr,1):x["rank"]=i
        assert len({x["ticker"] for x in rr})==len(rr)
        assert all(rr[i]["points"]>=rr[i+1]["points"] for i in range(len(rr)-1))
        full[f]=rr;top[f]=rr[:10]
    for f in FAMILIES:
        rr=core[f];assert len(rr)==sum(x[f]["ranking_ready"] for x in status.values())
        for i,x in enumerate(rr,1):
            assert x["rank"]==i and status[x["ticker"]][f]["eligible"]
            assert abs(x["score"]-observed_score(by[x["ticker"]],f))<1e-8
            assert x["grade"]==grade(x["score"],x["top_pct"]/100)
            if i>1:assert (-rr[i-2]["score"],rr[i-2]["ticker"])<=(-x["score"],x["ticker"])
        top[f]=rr[:15]
    for x in core["base"]:
        t=x["ticker"];w=wics.get(t,{})
        code=by[t].get("wics_code")
        if not code or str(w.get("code"))!=str(code) or not (w.get("name") or w.get("label")):
            unclassified.append(t);continue
        sectors[str(code)].append({**x,"sector":w.get("name") or w["label"],"sector_code":str(code)})
    result={}
    for code,rr in sorted(sectors.items()):
        assert len({x["ticker"] for x in rr})==len(rr)
        assert len({x["sector"] for x in rr})==1
        result[code]={"name":rr[0]["sector"],"count":len(rr),"top5":[{**x,"sector_rank":i} for i,x in enumerate(rr[:5],1)]}
    assert sum(v["count"] for v in result.values())+len(unclassified)==len(core["base"])
    return {"top":top,"factor_rankings":full,"sectors":result,"sector_unclassified":unclassified}
def main():
    p=Path("prior-admission/audit-strategy-b");s=read(p/"summary.json");rr=read(p/"sanitized_score_records.json");status=read(p/"per_strategy_status.json");ranks=read(p/"eligible_ranks.json")
    assert s["stage5_policy_complete"] and s["stage6_policy_complete"] and s["core_strategy_ranks_ready"] and s["asof"]==ranks["asof"]==s["latest_confirmed_session"]
    wics={x["ticker"]:x.get("wics",{}) for x in read("wics/raw_records.json")}
    result=build(rr,status,ranks["records"],wics)
    out={"asof":s["asof"],"universe":len(rr),"factor_rank_counts":{f:len(v) for f,v in result["factor_rankings"].items()},"factor_top10_counts":{f:len(result["top"][f]) for f in FACTORS},"core_top15_counts":{f:len(result["top"][f]) for f in FAMILIES},"sector_count":len(result["sectors"]),"sector_classified_count":sum(v["count"] for v in result["sectors"].values()),"sector_unclassified":result["sector_unclassified"],"sector_top5_counts":{k:len(v["top5"]) for k,v in result["sectors"].items()},"factor_sector_rank_validation_pass":True,"sector_classification_complete":not result["sector_unclassified"],"stage7_snapshot_complete":not result["sector_unclassified"],"rank_basis":"earned points / fixed maximum; no missing-weight rescaling; base eligible set; sector by archived WICS code; core grades unchanged","production_published":False}
    write("audit-stage7-strategies/summary.json",out);write("audit-stage7-strategies/rankings.json",result)
    print("STAGE7 STRATEGY SUMMARY",json.dumps(out,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
