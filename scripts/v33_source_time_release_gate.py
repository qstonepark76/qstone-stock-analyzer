"""Reconcile missing source timing from actual archived evidence, never backdate.
This is a diagnostic certificate, not a current official recommendation.
"""
import json,hashlib,re
from collections import Counter,defaultdict
from datetime import date,datetime,timezone,timedelta
from pathlib import Path
from statistics import median
from v33_unified_sources import read,write
from v33_official_score_contract import finite,FAMILIES,aggregate,combine,rank_and_grade
from v33_official_readiness import expected
from v33_stage8_audit import close
from leading_fundamental_inputs import receipt_day
from financial_industry import financial_model_for
OUT=Path("audit-source-time")
def day(v):
    try:return date.fromisoformat(str(v)[:10])
    except (ValueError,TypeError):return None
def dt(v):
    try:
        x=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        return x if x.tzinfo else None
    except (ValueError,TypeError):return None
def main():
    rows=read("integrated/records.json");summary=read("integrated/summary.json");stamp=summary["asof"];cut=date.fromisoformat(stamp)
    prior=read("prior-audit/summary.json");follow=read("followup/summary.json")
    assert prior["input_sha256"]==hashlib.sha256(Path("integrated/records.json").read_bytes()).hexdigest()
    assert follow["formula_unverified"]==follow["formula_difference"]==0 and follow["formula_verified"]==12106
    missing=read("followup/timing_issues.json");assert len(missing)==follow["timing_review_count"]==5536
    rowsby={r["ticker"]:r for r in rows};assert len(rowsby)==288
    ledger={r["ticker"]:r for r in read("four/audit-unified-engine/source_ledger.json")}
    old={r["ticker"]:r for r in read("four/audit-unified-engine/records.json")}
    obs=read("observations/observations.json");obsby={r["ticker"]:r for r in obs["stocks"]}
    kis=read("audit-fresh-kis/market.json");assert kis["asof"]==stamp and "direct source" in kis["basis"]
    dart={r["ticker"]:r for r in read("audit-fresh-dart/records.json")}
    ar=read("artifact-metadata.json");now=datetime.now(timezone.utc)
    def upper(name):
        a=ar[name];assert a["run_id"] and not a["expired"] and dt(a["created_at"]) and dt(a["created_at"])<=now
        return {"verified_possession_no_later_than":a["created_at"],"source_run":a["run_id"],"artifact_id":a["id"],"exact_retrieval_time_known":False}
    records=[];unresolved=[];counts=Counter();bykey=Counter()
    for x in missing:
        t,f,k=x["ticker"],x["family"],x["slot"];z=rowsby[t][f]["detail"][k];e=z.get("evidence") or {};v=e.get("value");ref=z.get("source_ref") or "";p=None
        # Same ticker, same exact session, same metric, same numeric value in
        # the KIS source archive. Archive creation proves latest possession,
        # not publication at the historical market close.
        if ref.startswith("KIS direct adjusted-price/flow ") and e.get("asof")==stamp and e.get("metric_id")==k:
            raw=kis["records"].get(t,{})
            source=raw.get("flow",{}).get(k,raw.get("price",{}).get(k))
            if close(v,source):
                p={**upper("market"),"method":"exact KIS source metric archive","market_observation_date":stamp,"source_origin_run":kis.get("source_run_by_ticker",{}).get(t)}
        # Match direct annual evidence against the actual DART receipt in
        # the saved source record. Do not use fiscal end as disclosure date.
        elif "OpenDART receipt " in ref and k in dart[t].get("metrics",{}):
            d=dart[t];a=d["metrics"][k];pub=receipt_day(str(d.get("receipt") or ""))
            if pub and pub<=cut and a.get("source_ref")==ref and close(a.get("value"),v) and a.get("basis")==e.get("basis") and day(a.get("available_on"))==pub:
                p={"method":"matched DART annual receipt","published_on":pub.isoformat(),"receipt":d["receipt"],**upper("dart")}
        # A prior verified static source observation is admissible only if
        # exact identity/definition/value/source matches, and archive dates
        # prove it was already in possession before the evaluation.
        if p is None and t in obsby:
            a=obsby[t].get("metrics",{}).get(k,{})
            if a.get("verified") is True and a.get("source_ref")==ref and close(a.get("value"),v) and all(a.get(j)==e.get(j) for j in ("asof","basis","metric_id")) and obsby[t].get("name")==rowsby[t]["name"] and obsby[t].get("financial_model")==rowsby[t]["financial_model"]:
                p={**upper("observations"),"method":"exact archived verified static observation","original_available_on":a.get("available_on")}
        if p:
            records.append({**x,**p});counts[p["method"]]+=1
        else:
            unresolved.append({**x,"basis":e.get("basis"),"alternative_metric":z.get("alternative_metric"),"source_ref":ref,"evidence_keys":sorted(e)});bykey[f+"|"+k]+=1
    assert len(records)+len(unresolved)==len(missing)
    # Original score retention isn't proof that every higher priority
    # source failed. Certify retention separately from source eligibility.
    oldscore=read("followup/summary.json")
    assert oldscore["precedence_issues"]==0
    classification=[]
    for x in read("followup/identity_evidence.json"):
        c=x.get("company") or {};m=x.get("security_master") or {};master=m.get("master",{})
        t=x["ticker"];code=str(c.get("induty_code") or "")
        if t=="456040" and c.get("corp_code")=="01760738" and c.get("stock_code")==t and c.get("corp_cls")=="Y" and master.get("share_type")=="보통주" and code=="20129":
            classification.append({"ticker":t,"corp_code":c["corp_code"],"industry_code":code,"financial_model":financial_model_for(t,code),"classification":"ordinary manufacturing issuer (KSIC 20)","source":"DART company.json and KRX security master","score_recompute_required":True})
        else:classification.append({"ticker":t,"classification":"unresolved","score_recompute_required":True})
    # No official score admission until all origin evidence and latest
    # session have been independently audited. Keep archived candidate unchanged.
    result={"asof":stamp,"universe":len(rows),"formula_verified":follow["formula_verified"],"timing_before":len(missing),"matched_source_evidence":len(records),"unresolved_source_evidence":len(unresolved),"methods":dict(counts),"unresolved_by_slot":dict(bykey),"classification":classification,"precedence_retention_pass":True,"source_hierarchy_fully_certified":False,"actual_coverage":summary["actual_coverage"],"official_rank_count":0,"official_ranking":False,"stage5_complete":False,"stage6_complete":False,"stage7_official_complete":False,"blockers":["archive possession is an upper bound, not original publication timestamp","unmatched source evidence and complete fallback admission checks","fresh latest-session recompute including OCI and any new issuers"],"note":"Immutable original evidence and score records; archive timestamps never written as historical publication dates."}
    write(OUT/"matched_source_times.json",records);write(OUT/"remaining_source_times.json",unresolved);write(OUT/"classification.json",classification);write(OUT/"summary.json",result)
    print("SOURCE TIME RELEASE GATE SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
