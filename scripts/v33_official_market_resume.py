"""Resume exact-session KIS metric collection from real earlier run artifacts.
Never reuse a different trading date, fill missing metrics, or promote partial data.
"""
import json,argparse
from pathlib import Path
from collections import Counter
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,allow_nan=False),encoding="utf-8")
REQUIRED_FLOW={"foreign_5d","foreign_20d","foreign_60d","institution_5d","institution_20d","institution_60d","foreign_acceleration","institution_acceleration","joint_buy"}
REQUIRED_PRICE={"momentum_5d","momentum_20d","momentum_60d","relative_acceleration","breakout","volatility_20d","overheat"}
def complete(r):return REQUIRED_FLOW<=set(r.get("flow",{})) and REQUIRED_PRICE<=set(r.get("price",{})) and r.get("flow_sessions",0)>=60 and r.get("price_sessions",0)>=61
def main():
    p=argparse.ArgumentParser();p.add_argument("phase",choices=["plan","merge"]);a=p.parse_args()
    asof=read("fresh-market-input/latest.json")["as_of"];top=read("audit-fresh-evaluation/raw_market_top300.json")
    ids={r["ticker"] for r in top};assert len(ids)==300
    found={};origin={}
    for path,run in ((Path("kis-resume-prior/audit-fresh-kis/market.json"),46687583731),(Path("kis-resume-retry/audit-fresh-kis/market.json"),46690266612)):
        if not path.exists():continue
        x=read(path)
        if x.get("asof")!=asof or "direct source" not in x.get("basis",""):continue
        for t,r in x["records"].items():
            if t in ids and complete(r):found[t]=r;origin[t]=run
    if a.phase=="plan":
        missing=sorted(ids-set(found));write(Path("fresh-market-input/kis_missing.json"),missing)
        print("KIS RESUME PLAN",json.dumps({"asof":asof,"reused_complete":len(found),"fetch_required":len(missing),"origin_counts":dict(Counter(origin.values()))}),flush=True)
        return
    new=Path("audit-fresh-kis/market.json")
    if new.exists():
        x=read(new)
        if x.get("asof")!=asof or "direct source" not in x.get("basis",""):raise ValueError("fresh KIS date or basis mismatch")
        for t,r in x["records"].items():
            if t not in ids:raise ValueError("foreign ticker")
            found[t]=r;origin[t]="current run"
    coverage={k:sum(k in z.get("flow",{}) or k in z.get("price",{}) for z in found.values()) for k in sorted(REQUIRED_FLOW|REQUIRED_PRICE)}
    payload={"asof":asof,"basis":"KIS exact trading sessions; adjusted price FID_ORG_ADJ_PRC=0; KOSPI benchmark; direct source without cross-check","records":found,"source_run_by_ticker":origin}
    summary={"asof":asof,"count":len(found),"complete_count":sum(complete(z) for z in found.values()),"coverage":coverage,"origin_counts":dict(Counter(origin.values())),"missing_tickers":sorted(ids-set(found))}
    write(new,payload);write(new.parent/"summary.json",summary);print("KIS RESUME SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
    if len(found)!=300:raise SystemExit("KIS universe incomplete; no official calculation")
if __name__=="__main__":main()
