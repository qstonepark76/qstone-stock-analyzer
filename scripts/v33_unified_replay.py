"""Two-stage B engine replay. Frozen candidate scores are comparison-only.
No new API calls. Stage 1 rebuilds supported archived slots from raw inputs;
stage 2 adapts the already collected latest source payloads with the original
approved parsers. A partial replay is never a parity certificate.
"""
import json
from pathlib import Path
from collections import Counter,defaultdict
from datetime import date
from statistics import mean
from copy import deepcopy
from final_leading_model import score_groups,finite,curve
from v33_official_readiness import expected
from v33_official_score_contract import aggregate,combine,FAMILIES,normalize_rows
from v33_unified_engine import admit_curve
from forecast_score_policy import forecast_fraction
from leading_naver_wics_recovery import score as valuation_score
import leading_recovery_experiment as prior_parser
from v33_unified_sources import read,write
from leading_naver_ajax_contract import HOST
OUT=Path("audit-unified-replay")
def recovery(t,stamp,root,latest=False):
    # Existing tested parser accepts the alternate annual header and original
    # pre-release quarterly table. Use the source's actual date, not new labels.
    cut=date.fromisoformat(stamp);root=Path(root)
    def get(t,kind):
        names={"annual":"industry_annual","surprise_annual":"op_revision","surprise_quarterly":"quarter"}
        path=root/(t+"-"+(names.get(kind,kind) if latest else kind)+".json")
        if not path.exists():return {}
        x=read(path)
        if latest:x={**x,"source":HOST+"/v3/company/ajax/c1050001_data.aspx"}
        return x
    old_asof,old_get=prior_parser.ASOF,prior_parser.get
    try:
        prior_parser.ASOF=cut;prior_parser.get=get
        rev,a=prior_parser.revision(t);sur,b=prior_parser.surprise(t)
        return rev,sur,a,b
    finally:prior_parser.ASOF=old_asof;prior_parser.get=old_get
def apply_recovered(z,rev,sur,counts):
    # Direct, separately dated source inputs. Existing score functions are
    # reused rather than inferring points from reference records.
    for k,e in (("op_revision_30d",rev),("earnings_surprise",sur)):
        if e and not finite(z[k].get("points")):
            admit_curve(z[k],e,k,forecast_fraction(k,e["value"],"broker_consensus"),counts)
    if rev:
        e=rev.get("persistence")
        if e and not finite(z["forecast_persistence"].get("points")):
            admit_curve(z["forecast_persistence"],e,"forecast_persistence",e["value"]/100,counts)
        # Price-gap source basis needs explicit certification. Save as
        # separate diagnostic; do not award official credit automatically.
        if rev.get("price_gap_candidate"):
            counts["price_gap_raw_candidate"]+=1
def summarize(rows):
    return {f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES}
def stage1():
    original=read("frozen/candidates.json");reference=normalize_rows(original)
    p=read("observations/observations.json");cut=date.fromisoformat(p["asof"])
    assert len(original)==290
    by={r["ticker"]:r for r in p["stocks"]}
    w=read("wics/raw_records.json");wmap={r["ticker"]:r for r in w}
    models={r["ticker"]:r["financial_model"] for r in original}
    rows=[]
    for r in original:
        t=r["ticker"];o=by[t]
        if r["name"]!=o["name"]:raise ValueError("archive identity mismatch: "+t)
        rows.append({**o,"financial_model":models[t],"wics_code":wmap.get(t,{}).get("wics",{}).get("code"),"approved_industrial_v3":True,"approved_special_v2":True,"staged_peer_policy":True,"outlook_zero_policy":True})
    peers=[{**r,"wics_code":wmap.get(r["ticker"],{}).get("wics",{}).get("code")} for r in p.get("comparison_peers",[]) if r["ticker"] not in models]
    wr=[{**r,"financial_model":models.get(r["ticker"],r.get("financial_model"))} for r in w]
    valuations,_=valuation_score(wr)
    archived={r["ticker"]:r for r in read("expanded/records.json")}
    results=[];counts=Counter();errors=Counter();diff=defaultdict(Counter)
    for r in rows:
        t=r["ticker"];d={}
        for f in ("base","leading"):
            z=score_groups(r,rows+peers if f=="base" else rows,expected(r["financial_model"],f),cut,f=="leading")["detail"]
            if f=="base":
                for k,metric in (("earnings_value","per"),("book_value","pbr")):
                    e=valuations.get(t,{}).get(metric)
                    if e and not finite(z[k].get("points")):
                        # valuation_score computes from raw archived ratio
                        # values and approved peer pools; no reference points.
                        admit_curve(z[k],{a:b for a,b in e.items() if a!="points"},k,e["points"]/5,counts)
                for k,e in archived.get(t,{}).get("base",{}).items():
                    if k in ("rating","upside","target_revision","op_forecast_growth") and finite(e.get("value")) and e.get("source_ref") and (not finite(z[k].get("points")) or z[k].get("policy_zero")):
                        q=curve(k,e["value"])
                        if k=="upside" and e["value"]<=0 or k=="target_revision" and e["value"]==0:q=0
                        admit_curve(z[k],e,k,q,counts)
            else:
                rev,sur,a,b=recovery(t,"2026-11-27","expanded/raw")
                if a:errors["revision|"+a]+=1
                if b:errors["surprise|"+b]+=1
                apply_recovered(z,rev,sur,counts)
                e=archived.get(t,{}).get("base",{}).get("target_revision")
                if e and finite(e.get("value")) and e.get("source_ref"):
                    admit_curve(z["target_consensus_monthly_revision"],e,"target_consensus_monthly_revision",curve("target_revision_30d",e["value"]),counts)
            d[f]=aggregate(z)
        results.append({"ticker":t,"name":r["name"],**d,"combined":combine(d["base"],d["leading"])})
    ref={r["ticker"]:r for r in reference};gaps=[]
    for r in results:
        for f in ("base","leading"):
            for k,z in r[f]["detail"].items():
                old=ref[r["ticker"]][f]["detail"][k];a,b=old["points"],z["points"];g=diff[f+"|"+k];g["total"]+=1
                g["reference_actual"]+=int(finite(a));g["replay_actual"]+=int(finite(b))
                if finite(a) and finite(b):
                    g["points_match" if abs(a-b)<=1e-5 else "points_differ"]+=1
                elif finite(a):g["missing_replay"]+=1
                elif finite(b):g["new_replay"]+=1
                else:g["both_missing"]+=1
                if (finite(a)!=finite(b)) or finite(a) and finite(b) and abs(a-b)>1e-5:
                    gaps.append({"ticker":r["ticker"],"family":f,"slot":k,"reference_points":a,"recomputed_points":b,"reference_origin":old.get("origin"),"reference_source":old.get("source_ref"),"reference_evidence_keys":sorted((old.get("evidence") or {}).keys()),"reference_alternative":old.get("alternative_metric")})
    summary={"stage":"archived raw-source parity diagnostic","frozen_run":46667454733,"universe":290,"market_cutoff":p["asof"],"forecast_archive_cutoff":"2026-11-27","mixed_date_reference":True,"reference":summarize(reference),"replayed":summarize(results),"parity":not gaps,"mismatch_slots":len(gaps),"counts":dict(counts),"parser_gaps":dict(errors),"by_slot":dict(diff),"official_ranking":False}
    write(OUT/"archived_summary.json",summary);write(OUT/"archived_differences.json",gaps);write(OUT/"archived_recomputed.json",results)
    print("B ARCHIVE REPLAY SUMMARY",json.dumps({k:v for k,v in summary.items() if k!="by_slot"},ensure_ascii=False),flush=True)
    print("B ARCHIVE SLOT DIFFERENCES",json.dumps(dict(diff),ensure_ascii=False),flush=True)
def stage2():
    meta=read("audit-unified-sources/summary.json");stamp=meta["asof"]
    records=read("audit-unified-sources/records.json");errs=Counter();counts=Counter()
    for t,r in records.items():
        rev,sur,a,b=recovery(t,stamp,"audit-unified-sources/raw",True)
        if a:errs["revision|"+a]+=1
        if b:errs["surprise|"+b]+=1
        for k,e in (("op_revision_30d",rev),("earnings_surprise",sur),("forecast_persistence",rev.get("persistence") if rev else None)):
            if e:r["leading"][k]=e;counts[k]+=1
        if rev and rev.get("price_gap_candidate"):
            r["price_gap_diagnostic"]=rev["price_gap_candidate"];counts["price_gap_raw_candidate"]+=1
    write("audit-unified-sources/records.json",records)
    summary={"stage":"latest archive parser recovery","asof":stamp,"counts":dict(counts),"parser_gaps":dict(errs),"official_ranking":False}
    write(OUT/"latest_parser_summary.json",summary);print("B LATEST PARSER SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":
    import sys
    OUT.mkdir(exist_ok=True)
    if sys.argv[1]=="archive":stage1()
    elif sys.argv[1]=="latest":stage2()
    else:raise ValueError("unknown stage")
