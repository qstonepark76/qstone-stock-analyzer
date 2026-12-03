"""Audit 946 unresolved forecast/report slots from immutable original archives.
Distinguish observed market date, archived possession and actual publication.
No fabricated timing, no changes to points, no official ranks.
"""
from collections import Counter,defaultdict
from datetime import date,datetime,timedelta
from pathlib import Path
from statistics import median
from v33_unified_sources import read,write
from v33_stage8_audit import close
from leading_naver_consensus_expand import annual_revision,surprise
from leading_industry_consensus_cd import parse_revision,evaluate_industry
from outlook_candidate import broker_key,RATINGS
OUT=Path("audit-forecast-source")
def day(v):
    try:return date.fromisoformat(str(v)[:10])
    except (TypeError,ValueError):return None
def matches(a,b,keys):
    return all(k in a and k in b and (close(a[k],b[k]) if isinstance(a[k],(float,int)) and not isinstance(a[k],bool) else a[k]==b[k]) for k in keys)
def main():
    s=read("integrated/summary.json");stamp=s["asof"];cut=date.fromisoformat(stamp)
    rows={r["ticker"]:r for r in read("integrated/records.json")}
    pending=read("timing/remaining_source_times.json")
    assert len(pending)==946 and all(x["slot"] in ("op_revision_30d","forecast_persistence","earnings_surprise","industry_earnings_revision","rating") for x in pending)
    archive=read("artifact-metadata.json")
    nsummary=read("naver/summary.json");isummary=read("industry/fresh_summary.json")
    naver={x["ticker"]:x for x in read("naver/records.json")} if nsummary.get("market_date")==stamp else {}
    industry=read("industry/fresh_revisions.json") if isummary.get("date")==stamp else {}
    unified=read("unified/audit-unified-sources/records.json")
    ur=read("unified/audit-unified-sources/industry.json")
    assert read("unified/audit-unified-sources/summary.json")["asof"]==stamp
    wics={x["ticker"]:x.get("wics",{}).get("code") for x in read("wics/raw_records.json")}
    industry_eval=evaluate_industry(list(rows),ur,wics,stamp)
    reports=defaultdict(list)
    for p in (Path("data/analyst_reports.json"),Path("roadmap/reports-2026-11-27.json")):
        if p.exists():
            xs=read(p);xs=xs.get("reports",[]) if isinstance(xs,dict) else xs
            for x in xs:reports[x.get("ticker")].append(x)
    def proof(name,method,**extra):
        a=archive[name]
        return {"method":method,"archive_id":a["id"],"source_run":a["run_id"],"verified_possession_no_later_than":a["created_at"],**extra}
    def raw(t,k,e):
        kind="surprise_annual" if k=="op_revision_30d" else "surprise_quarterly"
        other="op_revision" if k=="op_revision_30d" else "quarter"
        for name,p in (("naver",Path("naver/raw")/(t+"-"+kind+".json")),("unified",Path("unified/audit-unified-sources/raw")/(t+"-"+other+".json"))):
            if not p.exists():continue
            a=read(p);pa=a.get("params",{});rt=a.get("observed_at") or a.get("retrieved_at")
            if pa.get("cmp_cd")!=t or pa.get("sDT")!=stamp.replace("-","") or str(pa.get("acc_cd"))!="121500" or str(pa.get("flag"))!="5" or str(pa.get("frq"))!=("0" if k=="op_revision_30d" else "1") or str(pa.get("finGubun"))!=str(e.get("scope")) or not rt:continue
            z=annual_revision(a["payload"],cut) if k=="op_revision_30d" else surprise(a["payload"],cut)
            keys=("value","period_end","prior","current","prior_date","current_date") if k=="op_revision_30d" else ("value","period_end")
            if matches(z,e,keys):
                return proof(name,"reparsed exact raw consensus response",recorded_retrieval=rt,provider_observation_date=stamp,source_file=str(p),publication_timestamp_confirmed=False)
        return None
    verified=[];unresolved=[];counts=Counter()
    for x in pending:
        t,f,k=x["ticker"],x["family"],x["slot"];z=rows[t][f]["detail"][k];e=z.get("evidence") or {};p=None
        if k in ("op_revision_30d","earnings_surprise"):
            p=raw(t,k,e)
        elif k=="industry_earnings_revision":
            actual=industry_eval.get(t,{})
            pe=e.get("peer_evidence",{});ap=actual.get("peer_evidence",{})
            if len(pe)>=3 and pe==ap and matches(actual,e,("value","period_end","wics","peer_count")):
                # Require all original peer vintages to match the dated industry source,
                # not merely the same median. Archive time is a conservative upper bound.
                if all(p in industry and all(industry[p].get(q)==v.get(q) for q in ("value","prior_date","current_date","source_ref")) and day(v.get("prior_date")) and day(v.get("current_date")) and day(v["prior_date"])<day(v["current_date"])<=cut for p,v in pe.items()):
                    p=proof("industry","exact WICS peer vintage archive",peer_count=len(pe),provider_observation_date=stamp,publication_timestamp_confirmed=False)
        elif k=="forecast_persistence":
            # Do not equate a published consensus series with independent broker
            # breadth. Require exact weekly observations in the original archive.
            for name,a in (("naver",naver.get(t,{}).get(f,{}).get(k,{})),("unified",unified.get(t,{}).get(f,{}).get(k,{}))):
                if a.get("date")==stamp and a.get("source_ref")==e.get("source_ref") and a.get("weekly_observations") and matches(a,e,("value","weekly_observations")):
                    p=proof(name,"exact archived weekly forecast observations",provider_observation_date=stamp,publication_timestamp_confirmed=False);break
        elif k=="rating":
            ev=e.get("reports",[]);rs=[]
            for item in ev:
                candidates=[a for a in reports[t] if broker_key(a.get("broker"))==item.get("broker") and str(a.get("published_at"))==str(item.get("date")) and (a.get("source_url") or a.get("detail_url"))==item.get("source_ref") and a.get("verification_method") and a.get("verified_at") and day(a["published_at"]) and 0<=(cut-day(a["published_at"])).days<=90 and close(RATINGS.get(a.get("rating")),item.get("value"))]
                if len(candidates)==1:rs.append(candidates[0])
            if ev and len(rs)==len(ev) and close(median(x["value"] for x in ev),e.get("value")):
                p=proof("roadmap","matched verified published report opinions",report_dates=[x["published_at"] for x in rs],recorded_verification=[x["verified_at"] for x in rs],publication_timestamp_confirmed=False)
        if p:
            verified.append({"ticker":t,"family":f,"slot":k,**p});counts[k]+=1
        else:
            unresolved.append({"ticker":t,"family":f,"slot":k,"reason":"original source evidence not matched with sufficient timing and definition","source":z.get("source_ref"),"alternative":z.get("alternative_metric"),"evidence_keys":sorted(e)})
    assert len(verified)+len(unresolved)==946
    write(OUT/"matched.json",verified);write(OUT/"remaining.json",unresolved)
    result={"asof":stamp,"before":946,"matched":len(verified),"remaining":len(unresolved),"matched_by_slot":dict(counts),"remaining_by_slot":dict(Counter(x["slot"] for x in unresolved)),"official_ranking":False,"stage5_complete":False,"stage6_complete":False,"stage7_official_complete":False,"note":"Matched raw/archive evidence only. Historical publication and fresh ranking eligibility not inferred."}
    write(OUT/"summary.json",result);print("FORECAST SOURCE AUDIT SUMMARY",__import__("json").dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
