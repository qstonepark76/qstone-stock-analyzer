"""Build a read-only dashboard snapshot from the user-approved frozen ledger.
Never expose final ranks or historical performance from a mixed-date candidate.
"""
import json, math
from pathlib import Path
from collections import defaultdict
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def finite(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def compact(z):
    e=z.get("evidence") or {}
    return {"factor":z["factor"],"weight":z["weight"],"points":z.get("points"),"policy_zero":bool(z.get("policy_zero")),"alternative":z.get("alternative_metric"),"status":z.get("status"),"source":z.get("source_ref"),"date":e.get("date") or e.get("asof") or z.get("snapshot_date"),"value":e.get("value") if finite(e.get("value")) else None,"policy_points":z.get("policy_points"),"note":e.get("note")}
def broker_display(r):
    d=r["base"]["detail"]
    up=d["upside"];rating=d["rating"];u=up.get("evidence") or {};v=rating.get("evidence") or {}
    out={}
    # Only explicit provider observations: never derive an analyst target or
    # rating from a model score, nor compare prices of different dates.
    ud=u.get("date") or u.get("asof")
    if not up.get("policy_zero") and finite(u.get("target")) and finite(u.get("close")) and min(u["target"],u["close"])>0 and isinstance(ud,str) and finite(u.get("value")) and abs(u["value"]-100*(u["target"]/u["close"]-1))<.05:
        out["target"]={"target":u["target"],"close":u["close"],"upside_pct":u["value"],"date":ud,"source":up.get("source_ref")}
    rd=v.get("date") or v.get("asof")
    if not rating.get("policy_zero") and finite(v.get("provider_rating")) and 1<=v["provider_rating"]<=5 and isinstance(rd,str):
        out["rating"]={"value":v["provider_rating"],"scale":"published_1_5","date":rd,"source":rating.get("source_ref")}
    return out
def model(z):
    d={k:compact(v) for k,v in z["detail"].items()}
    assert sum(v["weight"] for v in d.values())==100
    for v in d.values():
        assert v["points"] is None or finite(v["points"]) and 0<=v["points"]<=v["weight"]+1e-6
    actual=sum(v["weight"] for v in d.values() if finite(v["points"]) and not v["policy_zero"])
    policy=actual+sum(v["weight"] for v in d.values() if v["policy_zero"])
    return {"coverage":actual,"policy_coverage":policy,"detail":d}
def main():
    summary=read("frozen/summary.json");source=read("frozen/candidates.json");assert len(source)==len({r["ticker"] for r in source})==290
    assert summary["official_integrated"] is False
    obs=read("observations/observations.json");stamp=obs["asof"];assert stamp=="2026-11-24"
    ob={r["ticker"]:r for r in obs["stocks"]}
    prices={r["ticker"]:r for r in read("data/history/20261124.json")}
    # Existing public sector metadata only; never reuse old v3.2 score/ranking.
    legacy=read("data/latest.json");legacy_rows={}
    if legacy.get("as_of")==stamp:
        for group in legacy.get("lists",{}).values():
            if isinstance(group,list):
                for r in group:
                    if isinstance(r,dict) and r.get("ticker"):legacy_rows[r["ticker"]]=r
        for r in legacy.get("stocks",[]) if isinstance(legacy.get("stocks"),list) else []:
            if isinstance(r,dict) and r.get("ticker"):legacy_rows[r["ticker"]]=r
    wics={r["ticker"]:r.get("wics",{}) for r in read("wics/raw_records.json")}
    rows=[]
    for r in source:
        t=r["ticker"];p=prices.get(t,{});old=legacy_rows.get(t,{});w=wics.get(t,{}) or {};b=model(r["base"]);l=model(r["leading"])
        sector=w.get("name") or w.get("label") or old.get("sector") or ob.get(t,{}).get("industry_name")
        sector=sector if isinstance(sector,str) and sector.strip() else None
        rows.append({"ticker":t,"name":r.get("name") or p.get("name") or t,"sector":sector,"industry_code":w.get("code"),"price_date":stamp,"close":p.get("close"),"market_cap":p.get("market_cap"),"change_pct":p.get("change_pct"),"broker":broker_display(r),"base":b,"leading":l,"combined":{"coverage":.6*b["coverage"]+.4*l["coverage"],"policy_coverage":.6*b["policy_coverage"]+.4*l["coverage"]}})
    n=len(rows);avg=lambda f,k:sum(r[f][k] for r in rows)/n
    actual={"base":avg("base","coverage"),"leading":avg("leading","coverage"),"combined":avg("combined","coverage")}
    policy={"base":avg("base","policy_coverage"),"leading":avg("leading","policy_coverage"),"combined":avg("combined","policy_coverage")}
    for v,e in zip((actual["base"],actual["leading"],actual["combined"],policy["base"],policy["combined"]),(95.07241379310345,96.34137931034483,95.58,96.05862068965517,96.17172413793104)):assert abs(v-e)<1e-7,(v,e)
    assert [sum(r[f]["coverage"]==100 for r in rows) for f in ("base","leading","combined")]==[198,208,184]
    market=legacy.get("market",{}) if legacy.get("as_of")==stamp else {}
    out={"market":{"kospi":market.get("kospi"),"kospi_change_pct":market.get("kospi_change_pct"),"kosdaq":market.get("kosdaq"),"kosdaq_change_pct":market.get("kosdaq_change_pct"),"asof":stamp},"schema":"qstone-v33-dashboard-preview-1","run_id":46667454733,"snapshot_status":"mixed_date_candidate","official_ranking":False,"market_asof":stamp,"count":n,"actual":actual,"policy":policy,"factors":summary["details"]["factors"],"records":rows,"performance_status":"not_validated"}
    path=Path("preview/data");path.mkdir(parents=True,exist_ok=True)
    (path/"v33-dashboard.json").write_text(json.dumps(out,ensure_ascii=False,allow_nan=False,separators=(",",":")),encoding="utf-8")
    print("DASHBOARD SNAPSHOT VALIDATED",json.dumps({"count":n,"actual":actual,"policy":policy,"sector_available":sum(bool(r["sector"]) for r in rows)},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
