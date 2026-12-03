"""Actionable ticker-by-ticker remediation manifest. No fake scores or admission."""
from collections import Counter,defaultdict
from v33_unified_sources import read,write
from v33_official_score_contract import finite,FAMILIES
from pathlib import Path
OUT=Path("audit-source-time")
def route(f,k,z):
    group=z["factor"]
    if group in ("momentum","foreign_flow","institution_flow","flows","price") or k in ("industry_relative_return","overheat"):
        return "KRX/KIS exact trading sessions and adjusted prices; retry missing observations only"
    if group=="outlook" or k in ("op_revision_30d","forecast_persistence","target_consensus_monthly_revision","earnings_surprise","industry_earnings_revision","revision_price_gap"):
        return "Approved broker consensus/report hierarchy; then only approved realized fallback where applicable"
    if k in ("cet1_pct","npl_pct","ncr_pct","regulatory_leverage_pct","net_interest_assets_pct","kics_pct","investment_yield_pct","insurance_service_margin_pct","adjusted_capital_pct","delinquency_pct"):
        return "FISIS/DART explicit entity and comparable period; approved financial model only"
    if group=="valuation":
        return "DART denominators and KRX current capitalization; PER then EV/EBITDA then PSR, approved PBR and peer rules"
    return "DART actual accounts, approved period and scope, comparable peer definitions"
def main():
    rows=read("integrated/records.json");meta=read(OUT/"summary.json")
    time=defaultdict(list);matched=defaultdict(list)
    for x in read(OUT/"remaining_source_times.json"):time[x["ticker"]].append(x)
    for x in read(OUT/"matched_source_times.json"):matched[x["ticker"]].append(x)
    by=defaultdict(Counter);out=[]
    for r in rows:
        t=r["ticker"];slots=[]
        pending={(x["family"],x["slot"]):x for x in time[t]}
        for f in ("base","leading"):
            for k,z in r[f]["detail"].items():
                reason=[]
                if not finite(z["points"]):reason.append("policy_zero_not_actual" if z.get("policy_zero") else "missing_actual_source_or_comparable_peers")
                if (f,k) in pending:reason.append("source_time_unmatched")
                if z.get("alternative_metric"):reason.append("fallback_admission_review")
                if not reason:continue
                for why in reason:by[f+"|"+k][why]+=1
                slots.append({"family":f,"slot":k,"weight":z["weight"],"reasons":reason,"status":z.get("status"),"source_ref":z.get("source_ref"),"alternative_metric":z.get("alternative_metric"),"next_check":route(f,k,z)})
        if slots or any(r[f]["coverage"]<100 for f in FAMILIES):
            out.append({"ticker":t,"name":r["name"],"coverage":{f:r[f]["coverage"] for f in FAMILIES},"actual_complete":{f:r[f]["coverage"]==100 for f in FAMILIES},"matched_timing_count":len(matched[t]),"issues":slots,"official_eligible":False})
    for x in meta["classification"]:
        out.append({"ticker":x["ticker"],"name":"OCI","coverage":None,"actual_complete":None,"issues":[{"reason":"classified_from_direct_issuer_and_master_evidence_but_recompute_required","next_check":"Include in latest universe if eligible; recalculate all approved slots and comparable peer ranks"}],"official_eligible":False})
    write(OUT/"ticker_remediation.json",out)
    counts={f:sum(r[f]["coverage"]<100 for r in rows) for f in FAMILIES}
    report={"asof":meta["asof"],"universe":len(rows),"incomplete_ticker_counts":counts,"ticker_remediation_count":len(out),"by_slot":{k:dict(v) for k,v in by.items()},"official_rank_count":0,"note":"A missing metric is not a scoring error. Remedy through the approved source or existing fallback only. No forced admission. All candidates also require global latest-session/source gates."}
    write(OUT/"remediation_summary.json",report)
    print("TICKER REMEDIATION SUMMARY",__import__("json").dumps({k:v for k,v in report.items() if k!="by_slot"},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
