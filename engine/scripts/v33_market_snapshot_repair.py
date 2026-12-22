"""Fill only missing same-session market slots, preserving all other observed points."""
from collections import Counter
from statistics import mean
from pathlib import Path
from final_leading_model import finite,curve,percentile
from v33_official_score_contract import aggregate,combine,rank_and_grade,FAMILIES
from v33_unified_sources import read,write

def recover(rows,krx,four,stamp):
    assert krx["asof"]==stamp and krx["calendar_ok"]
    ids={r["ticker"] for r in rows}
    pool={t:v for t,v in krx["trading_value"].get(stamp.replace("-",""),{}).items() if t in ids and finite(v) and v>=0}
    counts=Counter()
    def add(z,k,e,q):
        if finite(z.get("points")) or not finite(q) or not 0<=q<=1:return
        z.update(points=round(z["weight"]*q,6),value=e["value"],evidence=e,source_ref=e["source_ref"],policy_zero=False,policy_points=None,status="same-session raw observation recompute")
        counts[k]+=1
    for r in rows:
        t=r["ticker"];a=r["base"]["detail"];b=r["leading"]["detail"]
        if t in pool:
            v=pool[t]
            e={"value":v,"asof":stamp,"date":stamp,"source_cutoff":stamp,"available_on":stamp,"source_ref":"KRX daily trading value ACC_TRDVAL","peer_count":len(pool),"peer_values":pool,"retrieved_at":krx["retrieved_at"],"basis":"current KOSPI evaluation universe observed trading value, KRW"}
            add(a["trading_value"],"trading_value",e,percentile(v,list(pool.values()),False,5))
        for k in ("turnover_growth","industry_relative_return"):
            x=four.get(t,{}).get(k)
            if not x:continue
            e=x["evidence"]
            if e.get("source_cutoff")!=stamp or not finite(e.get("value")):continue
            add(b[k],k,e,curve(k,e["value"]))
        r["base"]=aggregate(a);r["leading"]=aggregate(b);r["combined"]=combine(r["base"],r["leading"])
    return dict(counts)

def main():
    root=Path("audit-unified-six");meta=read(root/"summary.json");stamp=meta["asof"]
    rows=read(root/"records.json");four=read("audit-unified-four/records.json");krx=read("audit-unified-four/krx_raw.json")
    assert len(rows)==meta["universe"] and read("audit-fresh-evaluation/summary.json")["asof"]==stamp
    before={f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES}
    counts=recover(rows,krx,four,stamp)
    after={f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES}
    assert all(after[f]>=before[f]-1e-8 for f in FAMILIES)
    slots={f+"|"+k:{"total":sum(k in r[f]["detail"] for r in rows),"actual":sum(k in r[f]["detail"] and finite(r[f]["detail"][k].get("points")) for r in rows)} for f in ("base","leading") for k in sorted({k for r in rows for k in r[f]["detail"]})}
    meta.update(actual_coverage=after,policy_coverage={f:mean(r[f]["policy_coverage"] for r in rows) for f in FAMILIES},actual_complete={f:len(rank_and_grade(rows,f)) for f in FAMILIES},market_repair={"before":before,"after":after,"filled":counts,"slots":slots},official_ranking=False)
    write(root/"records.json",rows);write(root/"summary.json",meta);write(root/"market_repair.json",meta["market_repair"])
    print("TARGETED MARKET REPAIR",__import__("json").dumps(meta["market_repair"],ensure_ascii=False),flush=True)
if __name__=="__main__":main()
