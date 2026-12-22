"""Final diagnostic gate: fail closed; report exactly which issuers/slots need
additional evidence. Candidate ranks are not official recommendations.
"""
from collections import Counter,defaultdict
from datetime import date,datetime,timezone
from pathlib import Path
from statistics import mean,median
import hashlib
from v33_unified_sources import read,write
from v33_official_score_contract import FAMILIES,finite,normalize_rows,rank_and_grade,grade
from v33_official_readiness import expected
from final_leading_model import score_groups,curve,percentile
from forecast_score_policy import forecast_fraction
from v33_stage8_audit import check_slot,close,day
from leading_fundamental_inputs import receipt_day
OUT=Path("audit-latest-gate")
def main():
    m=read("audit-unified-six/summary.json");stamp=m["asof"];cut=date.fromisoformat(stamp)
    rows=normalize_rows(read("audit-unified-six/records.json"));ledger=read("audit-unified-engine/source_ledger.json");src={r["ticker"]:r for r in ledger}
    assert len(rows)==len(src)==len({r["corp_code"] for r in rows})==m["universe"] and set(src)=={r["ticker"] for r in rows}
    master={r["market_record"]["ticker"]:r for r in read("audit-fresh-evaluation/security_master_audit.json")}
    dart={r["ticker"]:r for r in read("audit-fresh-dart/records.json")}
    krx=read("audit-unified-four/krx_raw.json");kis=read("audit-fresh-kis/market.json")
    assert krx["asof"]==kis["asof"]==stamp
    counts=Counter();issues=[];by_slot=defaultdict(Counter);identity=[]
    replayed={}
    if m.get("scoring_version"):
        from v33_scoring_update import replay
        replayed=replay()
        assert set(replayed)=={r["ticker"] for r in rows}
    def issue(t,f,k,why):
        issues.append({"ticker":t,"family":f,"slot":k,"reason":why});by_slot[f+"|"+k][why]+=1
    for r in rows:
        t=r["ticker"];a=src[t];d=dart[t]
        if master[t].get("status")!="master_received" or master[t]["master"].get("share_type")!="보통주" or r["corp_code"]!=d.get("corp_code") or not d.get("classification_known"):identity.append(t)
        for f in ("base","leading"):
            w=expected(r["financial_model"],f);orig=score_groups(a,ledger,w,cut,f=="leading")["detail"]
            contract={k:(g,v) for g,ks in w.items() for k,v in ks.items()}
            assert set(r[f]["detail"])==set(contract)
            for k,z in r[f]["detail"].items():
                assert (z["factor"],z["weight"])==contract[k]
                if not finite(z["points"]):
                    counts["policy_zero" if z.get("policy_zero") else "missing"]+=1;issue(t,f,k,"missing_actual_source");continue
                counts["actual"]+=1;e=z.get("evidence") or {};v=e.get("value")
                if e.get("scoring_update"):p=replayed[t][f]["detail"][k]["points"]
                else:p,method=check_slot(k,z,orig.get(k))
                if p is None and k=="trading_value":
                    pool=[x for x in krx["trading_value"][stamp.replace("-","")].values() if finite(x) and x>=0]
                    val=krx["trading_value"][stamp.replace("-","")].get(t)
                    if close(val,v) and len(pool)==e.get("peer_count"):
                        q=percentile(v,pool,False,5);p=round(z["weight"]*q,6) if finite(q) else None
                if p is None and k=="industry_earnings_revision" and not z.get("alternative_metric"):
                    peer=e.get("peer_evidence",{})
                    if len(peer)>=3 and all(finite(x.get("value")) and day(x.get("prior_date")) and day(x.get("current_date")) and day(x["prior_date"])<day(x["current_date"])<=cut and x.get("source_ref") for x in peer.values()) and close(v,median(x["value"] for x in peer.values())):
                        p=round(z["weight"]*forecast_fraction(k,v,"broker_consensus"),6)
                if p is None and k in ("stability","cash","kics_pct","investment_yield_pct","adjusted_capital_pct","delinquency_pct","insurance_service_margin_pct"):
                    pool=e.get("peer_values")
                    if isinstance(pool,dict) and len(pool)>=3 and all(finite(x) for x in pool.values()) and isinstance(e.get("lower_better"),bool):
                        q=percentile(v,list(pool.values()),e["lower_better"],3);p=round(z["weight"]*q,6)
                if p is None:counts["formula_unverified"]+=1;issue(t,f,k,"independent_formula_unverified")
                elif not close(p,z["points"]):counts["formula_difference"]+=1;issue(t,f,k,"formula_difference")
                else:counts["formula_verified"]+=1
                # Timing requires dated original evidence, not the assigned cutoff.
                if not z.get("source_ref"):issue(t,f,k,"source_ref_missing")
                if z.get("alternative_metric"):issue(t,f,k,"fallback_higher_priority_admission_review")
                obs=day(e.get("asof") or e.get("date") or e.get("period_end"))
                if obs and obs>cut:issue(t,f,k,"observation_after_market_day")
                receipt=e.get("receipt");pub=receipt_day(str(receipt)) if receipt else None
                rt=e.get("retrieved_at") or e.get("validated_at") or e.get("archive_retrieved_by")
                if pub and pub<=cut:counts["dated_receipt"]+=1
                elif rt and day(rt):counts["recorded_source_retrieval"]+=1
                elif str(z.get("source_ref","")).startswith("KIS direct adjusted-price/flow ") and close(v,kis["records"][t].get("flow",{}).get(k,kis["records"][t].get("price",{}).get(k))):
                    counts["matched_kis_archive"]+=1
                else:issue(t,f,k,"exact_source_time_review")
    ranks={f:rank_and_grade(rows,f) for f in FAMILIES}
    for f,rr in ranks.items():
        assert len(rr)==sum(r[f]["coverage"]==100 and finite(r[f]["score"]) for r in rows)
        for x in rr:assert x["grade"]==grade(x["score"],x["top_pct"]/100)
    uncovered=[t for t,x in master.items() if x.get("status")!="master_received" or x["master"].get("share_type")=="보통주" and t not in src]
    latest=read("latest-confirmation/audit-fresh-evaluation/summary.json") if Path("latest-confirmation/audit-fresh-evaluation/summary.json").exists() else {}
    reasons=Counter(x["reason"] for x in issues)
    result={"asof":stamp,"latest_confirmed_session":latest.get("asof"),"evaluation_timestamp":datetime.now(timezone.utc).isoformat(),"universe":len(rows),"actual_coverage":{f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES},"actual_complete":{f:len(ranks[f]) for f in FAMILIES},"formula_counts":dict(counts),"issue_counts":dict(reasons),"identity_issues":identity,"unresolved_exclusions":uncovered,"oci_included":"456040" in src,"candidate_rank_contract_pass":True,"official_ranking":False,"official_rank_count":0,"stage5_complete":False,"stage6_complete":False,"stage7_official_complete":False,"release_blockers":["independent source/formula/fallback certification","latest confirmed market session and legal issuer eligibility","official release authorization and prospective performance operation"],"source_sha256":hashlib.sha256(Path("audit-unified-six/records.json").read_bytes()).hexdigest()}
    write(OUT/"issues.json",issues);write(OUT/"issues_by_slot.json",{k:dict(v) for k,v in by_slot.items()});write(OUT/"candidate_ranks.json",{"official_ranking":False,"asof":stamp,"records":ranks});write(OUT/"summary.json",result)
    print("LATEST INTEGRATED GATE SUMMARY",__import__("json").dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
