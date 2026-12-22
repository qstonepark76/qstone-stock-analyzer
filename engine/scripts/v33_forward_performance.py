"""Prospective performance only. Never use candidate or retroactive recommendation lists.
Price-return tracking from signal-day adjusted close, not executable trade return.
Inputs: approved published snapshot(s), provider-certified adjusted-close panel.
No write to production; immutable snapshot intake is separate.
"""
import argparse,json,hashlib,math
from pathlib import Path
from datetime import date,datetime
from statistics import mean
HORIZONS={"1w":5,"1m":20,"3m":60,"6m":120}
STRATEGIES=("base_top15","leading_top15","combined_top15")
VERSION="3.3-official-v1"
def finite(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def positive(x):return finite(x) and x>0
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def validate(s):
    if s.get("model_version")!=VERSION or s.get("official_ranking") is not True or s.get("point_in_time_verified") is not True:raise ValueError("official point-in-time snapshot required")
    asof=date.fromisoformat(s["asof"]);pub=datetime.fromisoformat(s["published_at"])
    if pub.utcoffset() is None or pub.date()<asof:raise ValueError("publication before market date")
    if pub.date()==asof and (pub.hour,pub.minute)<(15,30):raise ValueError("same-session market close unavailable before publication")
    if pub.utcoffset().total_seconds()!=32400:raise ValueError("KST publication required")
    if not isinstance(s.get("source_ledger_sha256"),str) or len(s["source_ledger_sha256"])!=64 or any(c not in "0123456789abcdef" for c in s["source_ledger_sha256"]):raise ValueError("ledger hash required")
    for k in STRATEGIES:
        items=s["strategies"][k]
        if len(items)!=15 or len({r["ticker"] for r in items})!=15:raise ValueError("exact top15 required")
        for i,r in enumerate(items,1):
            if r["rank"]!=i or not finite(r["coverage_pct"]) or not 90<r["coverage_pct"]<=100 or not finite(r["score"]) or not 0<=r["score"]<=100 or not positive(r["signal_close"]):raise ValueError("invalid recommendation")
        if any(a["score"]<b["score"] for a,b in zip(items,items[1:])):raise ValueError("unsorted recommendations")
    return s
def archive(s,root):
    validate(s);root=Path(root);root.mkdir(parents=True,exist_ok=True)
    p=root/(s["asof"]+".json");payload={"sha256":digest(s),"snapshot":s}
    if p.exists():
        if json.loads(p.read_text(encoding="utf-8"))!=payload:raise ValueError("immutable recommendation conflict")
        return p
    with p.open("x",encoding="utf-8") as f:json.dump(payload,f,ensure_ascii=False,indent=2,allow_nan=False)
    return p
def performance(envelopes,panel):
    if panel.get("verified") is not True or panel.get("basis")!="corporate_action_adjusted_close" or not panel.get("source_ref"):raise ValueError("verified adjusted price panel required")
    days=panel["sessions"]
    if days!=sorted(set(days)):raise ValueError("session calendar invalid")
    for d in days:date.fromisoformat(d)
    if days and date.fromisoformat(panel["asof"])<date.fromisoformat(days[-1]):raise ValueError("future sessions")
    results=[];seen=set()
    for env in envelopes:
        s=validate(env["snapshot"]);d=s["asof"]
        if env["sha256"]!=digest(s) or d in seen:raise ValueError("invalid snapshot hash or duplicate")
        seen.add(d)
        if d not in days:raise ValueError("market session missing")
        pub=datetime.fromisoformat(s["published_at"]);pubday=pub.date().isoformat()
        # For a morning release, the first closing price after publication is
        # the performance baseline. Never pretend the previous close was tradable.
        start=next((x for x in days if x>pubday or x==pubday and (pub.hour,pub.minute)<(15,30)),None)
        # Retain same-day after-close signal-close metric for legacy evening releases.
        if pubday==d:start=d
        i=days.index(start) if start is not None else len(days)
        for strategy in STRATEGIES:
            for label,h in HORIZONS.items():
                row={"asof":d,"strategy":strategy,"horizon":label,"status":"not_mature" if start is not None else "awaiting_start_close","published_at":s["published_at"],"scoring_version":s.get("scoring_version"),"performance_start":start,"selected":15,"evaluated":0,"sessions_elapsed":0,"sessions_remaining":h}
                results.append(row)
                if start is None:continue
                elapsed=min(h,max(0,len(days)-1-i))
                row["sessions_elapsed"]=elapsed;row["sessions_remaining"]=max(0,h-elapsed)
                if i+h>=len(days):continue
                end=days[i+h];row["end"]=end
                b0,b1=[panel["benchmark"].get(x) for x in (start,end)]
                if not positive(b0) or not positive(b1):row["status"]="missing_benchmark";continue
                bench=100*(b1/b0-1);items=[]
                for rec in s["strategies"][strategy]:
                    t=rec["ticker"];prices=panel["prices"].get(t,{})
                    a,b=prices.get(start),prices.get(end)
                    if not positive(a) or not positive(b):continue
                    ret=100*(b/a-1)
                    items.append({"ticker":t,"rank":rec["rank"],"score":rec["score"],"signal_close":rec["signal_close"],"return_pct":ret,"excess_pct":ret-bench})
                row["evaluated"]=len(items);row["items"]=items
                if len(items)!=15:row["status"]="missing_constituent_or_delisting";continue
                row.update(status="evaluated",return_pct=mean(x["return_pct"] for x in items),benchmark_pct=bench,excess_pct=mean(x["excess_pct"] for x in items),win_rate_pct=100*sum(x["return_pct"]>0 for x in items)/15,market_win_rate_pct=100*sum(x["excess_pct"]>0 for x in items)/15)
    # Never average recommendations made under different scoring rules. The table
    # moves to the current rules once they have a finished period of that length.
    current=max((r["scoring_version"] or "" for r in results),default="")
    summary={}
    for k in STRATEGIES:
        summary[k]={}
        for label in HORIZONS:
            rs=[r for r in results if r["strategy"]==k and r["horizon"]==label]
            new=[r for r in rs if (r["scoring_version"] or "")==current];old=[r for r in rs if (r["scoring_version"] or "")!=current]
            rules="previous" if old and not any(r["status"]=="evaluated" for r in new) and any(r["status"]=="evaluated" for r in old) else "current"
            rs=old if rules=="previous" else new;ok=[r for r in rs if r["status"]=="evaluated"]
            pending=sorted((r for r in rs if r["status"] in ("not_mature","awaiting_start_close")),key=lambda r:r["asof"])
            latest=pending[-1] if pending else None
            summary[k][label]={"scoring_rules":rules,"evaluated_cohorts":len(ok),"total_cohorts":len(rs),"tracking_cohorts":len(pending),"latest_sessions_remaining":latest["sessions_remaining"] if latest else None,**{key:mean(r[key] for r in ok) if ok else None for key in ("return_pct","benchmark_pct","excess_pct","win_rate_pct","market_win_rate_pct")}}
    return {"model_version":VERSION,"status":"evaluated" if any(r["status"]=="evaluated" for r in results) else "no_mature_official_cohorts" if envelopes else "no_official_snapshots","snapshot_count":len(envelopes),"summary":summary,"cohorts":results,"note":"Morning publication: first post-publication close to horizon close; same-day evening legacy cohort: signal-date close reference. Price returns only; no trading costs or dividends included, not actual execution. Missing outcomes withheld."}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--history",type=Path,required=True);p.add_argument("--panel",type=Path);p.add_argument("--out",type=Path)
    p.add_argument("--snapshot",type=Path,help="Persist an actual officially released, verified snapshot; never accept candidates")
    a=p.parse_args();read=lambda x:json.loads(x.read_text(encoding="utf-8"))
    if a.snapshot:
        if a.panel or a.out:p.error("archive and performance are separate operations")
        path=archive(read(a.snapshot),a.history);print("OFFICIAL SNAPSHOT ARCHIVED",path,flush=True);return
    if not a.panel or not a.out:p.error("performance requires --panel and --out")
    history=[read(x) for x in sorted(a.history.glob("*.json"))]
    out=performance(history,read(a.panel));a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
if __name__=="__main__":main()
