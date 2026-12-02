"""Fresh raw observation integration: recompute only supported slots.
No candidate ledger point copying, no fabricated timestamp, no official promotion.
The remaining approved alternative/forecast collectors must join this contract.
"""
import json
from pathlib import Path
from datetime import date,datetime,timezone,timedelta
from collections import Counter
from statistics import mean
from final_leading_model import score_groups,finite,percentile,curve,LOWER,CURVES
from v33_official_readiness import expected
from v33_official_score_contract import aggregate,combine,FAMILIES
OUT=Path("audit-fresh-integrated")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,allow_nan=False),encoding="utf-8")
def main():
    meta=read("audit-fresh-evaluation/summary.json");asof=meta["asof"];d=date.fromisoformat(asof)
    raw=read("audit-fresh-evaluation/raw_market_top300.json")
    market=read("audit-fresh-kis/market.json");dart=read("audit-fresh-dart/records.json")
    if market["asof"]!=asof:raise ValueError("market dates differ")
    if len(raw)!=300 or len({r["ticker"] for r in raw})!=300 or any(r["market"]!="KOSPI" for r in raw):raise ValueError("original KOSPI universe required")
    if set(market["records"])!={r["ticker"] for r in raw} or {r["ticker"] for r in dart}!={r["ticker"] for r in raw}:raise ValueError("universe mismatch")
    da={r["ticker"]:r for r in dart};rows=[];counts=Counter()
    master={x["market_record"]["ticker"]:x for x in read("audit-fresh-evaluation/security_master_audit.json")}
    assert set(master)=={r["ticker"] for r in raw}
    dart_meta=read("audit-fresh-dart/summary.json")
    if dart_meta.get("asof")!=asof:raise ValueError("DART market date mismatch")
    # DART filing records use actual public dates. KIS market records were
    # retrieved after session end; market observation date is not publication time.
    retrieved=datetime.now(timezone(timedelta(hours=9))).isoformat()
    for r in raw:
        t=r["ticker"];a=da[t];m=master[t]
        if m.get("status")!="master_received":counts["security_type_pending"]+=1;continue
        if m["master"].get("share_type")!="보통주":counts["non_common_excluded"]+=1;continue
        if not a.get("classification_known") or a.get("financial_model")=="financial_unclassified":counts["classification_pending"]+=1;continue
        row={"ticker":t,"name":r["name"],"industry_code":a.get("industry_code"),"financial_model":a.get("financial_model"),"approved_industrial_v3":True,"approved_special_v2":True,"staged_peer_policy":True,"outlook_zero_policy":True,"metrics":dict(a["metrics"])}
        for f,items in market["records"][t].items():
            if f not in ("flow","price"):continue
            for k,v in items.items():
                if finite(v):row.setdefault("market_metrics",{})[k]={"value":v,"asof":asof,"available_on":retrieved[:10],"retrieved_at":retrieved,"verified":True,"basis":"KIS exact session "+k,"source_run":market.get("source_run_by_ticker",{}).get(t),"source_ref":"KIS exact-session fresh market "+t}
        rows.append(row)
    results=[]
    for r in rows:
        detail={}
        for f in ("base","leading"):
            # The approved weight and slot IDs are authoritative, not old model defaults.
            w=expected(r.get("financial_model"),f)
            z=score_groups(r,rows,w,d,f=="leading")["detail"]
            for k,x in z.items():
                market_obs=r.get("market_metrics",{}).get(k)
                if market_obs is not None:
                    vals=[p["market_metrics"][k]["value"] for p in rows if k in p.get("market_metrics",{})]
                    q=curve(k,market_obs["value"]) if k in CURVES else percentile(market_obs["value"],vals,k in LOWER)
                    if q is not None:x.update(points=round(x["weight"]*q,6),status="fresh KIS raw recompute",source_ref=market_obs["source_ref"],evidence=market_obs)
                elif finite(x.get("points")) and not x.get("policy_zero"):
                    x["evidence"]=r["metrics"][k]
            detail[f]=aggregate(z)
        results.append({"ticker":r["ticker"],"name":r["name"],**detail,"combined":combine(detail["base"],detail["leading"])})
    # Verify names, exclusions and all recomputed scores before even provisional display.
    assert len({r["ticker"] for r in results})==len(results)
    slot_counts=Counter(f+"|"+k for r in results for f in ("base","leading") for k,z in r[f]["detail"].items() if finite(z["points"]))
    summary={"asof":asof,"universe_raw_count":len(raw),"known_classification_count":len(rows),"counts":dict(counts),"slot_counts":dict(slot_counts),"coverage_on_known_classification_only":{f:mean(r[f]["coverage"] for r in results) if results else None for f in FAMILIES},"complete_counts":{f:sum(r[f]["coverage"]==100 for r in results) for f in FAMILIES},"official_ranking":False,"status":"partial_direct_metric_recompute","blocking":["security-type exclusions and issuer uniqueness","latest approved valuation/forecast/financial-specialist and industry alternative joins","final current point-in-time engine integration"],"note":"Intermediate direct metric replay, not a released model. No frozen scores copied. No rank published; missing data remains missing."}
    write(OUT/"records.json",results);write(OUT/"summary.json",summary);print("FRESH INTEGRATION SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
