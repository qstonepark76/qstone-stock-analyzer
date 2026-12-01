"""Review fresh, same-cutoff forecast data with existing validated parsers.
Current candidate coverage is kept separate from the archived mixed-date full ledger.
"""
from pathlib import Path
from collections import defaultdict,Counter
from datetime import date,timedelta
from statistics import median
import json
import leading_recovery_experiment as exp
from leading_naver_consensus_expand import annual
from leading_industry_consensus_cd import read,write,evaluate_industry
from leading_full_score_preview import candidate
from final_leading_model import finite,curve
from forecast_score_policy import forecast_fraction
from outlook_candidate import broker_key
from verify_broker_reports import normalize_rating
OUT=Path("audit-repair-forecast")
def main():
    OUT.mkdir(exist_ok=True)
    rows=read("final/final_coverage_candidates.json");targets={r["ticker"]:r for r in rows}
    fresh=read("industry/fresh_summary.json");stamp=fresh["date"];exp.ASOF=date.fromisoformat(stamp)
    naver=read("naver/summary.json")
    if naver["market_date"]!=stamp:raise ValueError("forecast cutoff mismatch")
    # Reuse the more tolerant previously verified exact-date chart parser.
    def get(t,k):
        p=Path("naver/raw")/(t+"-"+k+".json")
        if not p.exists():return {}
        z=read(p)
        if not z.get("source"):return {}
        return z
    exp.get=get
    rev=read("industry/fresh_revisions.json")
    wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")}
    records={t:{"base":{},"leading":{}} for t in targets};errs=Counter()
    nrows={r["ticker"]:r for r in read("naver/records.json")}
    for t in targets:
        rec=records[t];z,why=exp.revision(t)
        if z:
            rev[t]=z;rec["leading"]["op_revision_30d"]=z
            if z.get("persistence"):rec["leading"]["forecast_persistence"]=z["persistence"]
            if z.get("price_gap_candidate"):rec["leading"]["revision_price_gap"]=z["price_gap_candidate"]
        else:errs["revision|"+str(why)]+=1
        z,why=exp.surprise(t)
        if z:rec["leading"]["earnings_surprise"]=z
        else:errs["surprise|"+str(why)]+=1
        for k,z in nrows.get(t,{}).get("base",{}).items():
            if z.get("date")==stamp and finite(z.get("value")):rec["base"][k]=z
        if "target_revision" in rec["base"]:rec["leading"]["target_consensus_monthly_revision"]=rec["base"]["target_revision"]
    ind=evaluate_industry(targets,rev,wics,stamp)
    for t,e in ind.items():records[t]["leading"]["industry_earnings_revision"]=e
    # D-only annual observations are valid at the same cutoff, even without the broader chart.
    for t,z in rev.items():
        if t in records and z.get("date")==stamp and finite(z.get("value")):
            records[t]["leading"].setdefault("op_revision_30d",z)
    kis=read("kis/raw_candidates.json");broker_rows={};cut=date.fromisoformat(stamp)
    for row in kis:
        t=row["ticker"]
        if t not in records:continue
        o=row.get("invest-opinion",{});seen=defaultdict(set)
        for x in o.get("date_checked_candidates",[]):
            b=broker_key(x.get("broker"));d=x.get("report_date")
            if not b or not d:continue
            day=date.fromisoformat(d)
            if not cut-timedelta(days=90)<=day<=cut:continue
            a=normalize_rating({"source_opinion_text":x.get("opinion")});v=x.get("target_price_candidate")
            seen[b,d].add((a,v))
        latest={}
        for (b,d),vs in sorted(seen.items(),key=lambda x:x[0][1]):
            if len(vs)==1:latest[b]=(d,*next(iter(vs)))
            else:latest.pop(b,None)
        valid=[{"broker":b,"date":d,"rating":a,"target":v} for b,(d,a,v) in latest.items()]
        broker_rows[t]=valid
        # Rating only: no implicit price adjustment or forecast-account inference.
        rating=[x for x in valid if x["rating"]]
        if rating and "rating" not in records[t]["base"]:
            records[t]["base"]["rating_report_candidate"]={"date":stamp,"observed_at":o.get("observed_at"),"rows":rating,"source_ref":"KIS dated broker opinions; candidate, no historical availability claim"}
    weights={"op_revision_30d":10,"forecast_persistence":8,"target_consensus_monthly_revision":6,"earnings_surprise":6}
    counts={kind:dict(Counter(k for rec in records.values() for k in rec[kind])) for kind in ("base","leading")}
    summary={"date":stamp,"universe":len(targets),"counts":counts,"errors":dict(errs),
             "fresh_earnings_factor_pct":100*sum(w*counts["leading"].get(k,0) for k,w in weights.items())/(30*len(targets)),
             "fresh_industry_pct":100*len(ind)/len(targets),"official_integrated":False,
             "note":"Separate current-cutoff forecast coverage. No old-date slot filling; KIS broker evidence remains candidate until rating normalization calibration and price adjustment verification."}
    write(OUT/"summary.json",summary);write(OUT/"forecast_candidates.json",records);write(OUT/"broker_candidates.json",broker_rows)
    print("REPAIR FORECAST SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
