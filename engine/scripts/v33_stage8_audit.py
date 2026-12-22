"""Stage 4-7 audit; separate mathematical candidates from official eligibility.
No source date backfill, no promotion and no ranking from incomplete scores.
"""
from collections import Counter,defaultdict
from datetime import date,datetime,timezone,timedelta
from statistics import mean,median
from pathlib import Path
import hashlib,json,re
from v33_unified_sources import read,write
from v33_official_score_contract import FAMILIES,finite,normalize_rows,rank_and_grade,grade
from v33_official_readiness import expected
from final_leading_model import score_groups,curve,percentile
from forecast_score_policy import forecast_fraction
from v33_unified_six_recovery import frac
OUT=Path("audit-stage8")
def day(x):
    try:return date.fromisoformat(str(x)[:10])
    except (ValueError,TypeError):return None
def close(a,b):return finite(a) and finite(b) and abs(a-b)<=1.1e-6
def check_slot(k,z,base):
    e=z.get("evidence") or {};v=e.get("value")
    if not finite(v):return None,"numeric_evidence_missing"
    m=z.get("alternative_metric") or ""
    if e.get("targeted_archive_recovery") is True:
        pool=e.get("peer_values",{})
        if k not in ("sales_cagr","operating_return_on_assets","asset_turnover","margin_stability") or not isinstance(pool,dict) or len(pool)<3 or not all(finite(x) for x in pool.values()) or e.get("lower_better")!=(k=="margin_stability"):
            return None,"targeted_archive_formula_unverified"
        if k=="sales_cagr":
            annual=e.get("annual_sales",{})
            years=sorted(annual)
            if len(years)<4 or not all(finite(annual[y]) and annual[y]>0 for y in years[-4:]) or not close(v,100*((annual[years[-1]]/annual[years[-4]])**(1/3)-1)):
                return None,"targeted_archive_cagr_unverified"
        q=percentile(v,list(pool.values()),e["lower_better"],3)
        return round(z["weight"]*q,6),"targeted_archive_raw_formula_recompute"
    if e.get("archive_recomputed") is True:
        from v33_archive_reuse import historical_fraction
        q=historical_fraction(k,e,m)
        return (round(z["weight"]*q,6),"archive_raw_formula_recompute") if finite(q) and 0<=q<=1 else (None,"archive_formula_unavailable")
    # Independently re-evaluate the original direct scoring call, including
    # the original peer pool, before checking newly added alternatives.
    if base and close(z["points"],base.get("points")) and close(v,base.get("value")) and not m:return base["points"],"direct_engine_replay"
    pool=e.get("peer_values")
    if m=="quarterly operating profit growth acceleration":
        if not isinstance(pool,dict) or len(pool)<3:return None,"peer_evidence_missing"
        q=percentile(v,list(pool.values()),False,3)
    elif m in ("quarterly realized improvement persistence","TTM realized improvement persistence"):
        if not 0<=v<=100:return None,"range"
        q=v/100
    elif m in ("TTM operating profit growth acceleration","half-year earnings acceleration","quarterly realized trend deviation","seasonal TTM realized trend deviation") or m.endswith("vs matched price gap"):
        q=frac(v,40)
        if m.endswith("vs matched price gap"):
            x=e.get("adjusted_prices",[])
            if len(x)!=2 or not all(finite(a.get("close")) and a["close"]>0 for a in x):return None,"adjusted_endpoints_missing"
            if not close(v,e["profit_growth"]-100*(x[1]["close"]/x[0]["close"]-1)):return None,"gap_value_mismatch"
    elif isinstance(pool,dict) and len(pool)>=3 and all(finite(x) for x in pool.values()) and k in ("earnings_value","book_value","cash_assets_return_pct","operating_return_on_assets","asset_turnover","net_interest_assets_pct","cet1_pct","npl_pct","ncr_pct","regulatory_leverage_pct","trading_value"):
        q=percentile(v,list(pool.values()),k in ("earnings_value","book_value","npl_pct","regulatory_leverage_pct"),3)
    elif k in ("op_revision_30d","earnings_surprise","op_forecast_growth","earnings_revision") and not m:
        q=curve(k,v) if k=="op_forecast_growth" else forecast_fraction(k,v,"broker_consensus")
    elif k=="forecast_persistence" and e.get("weekly_observations"):
        q=v/100
    elif k=="target_consensus_monthly_revision" and m=="published_monthly_target":
        a,b=e.get("prior_target"),e.get("current_target")
        if not all(finite(x) and x>0 for x in (a,b)) or not close(v,100*(b/a-1)):return None,"target_value_mismatch"
        q=curve("target_revision_30d",v)
    elif k in ("rating","target_revision","upside") and m in ("","published_monthly_target","published_target_vs_current_close","actual_report_rating"):
        q=0 if k=="target_revision" and v==0 or k=="upside" and v<=0 else curve(k,v)
    elif k=="revision_price_gap" and not m:
        a,b=e.get("revision_pct"),e.get("price_return_pct")
        if not all(finite(x) for x in (a,b)) or not close(v,a-b):return None,"gap_value_mismatch"
        q=forecast_fraction(k,v,"broker_consensus")
    elif k=="turnover_growth":
        x=e.get("trading_values",[])
        if len(x)!=25 or not all(finite(a) and a>=0 for a in x) or mean(x[:20])<=0 or not close(v,100*(mean(x[-5:])/mean(x[:20])-1)):return None,"turnover_value_mismatch"
        q=curve(k,v)
    elif k=="industry_relative_return" and isinstance(pool,dict) and len(pool)>=3:
        if not finite(e.get("benchmark_return")) or not close(v,median(pool.values())-e["benchmark_return"]):return None,"industry_value_mismatch"
        q=curve(k,v)
    else:return None,"independent_formula_not_yet_connected"
    return round(z["weight"]*q,6) if finite(q) else None,"independent_evidence_formula"
def main():
    summary=read("integrated/summary.json");raw=read("integrated/records.json");stamp=summary["asof"];cut=date.fromisoformat(stamp)
    assert not summary["official_ranking"] and len(raw)==len({r["ticker"] for r in raw})==summary["universe"]
    rows=normalize_rows(raw);n=len(rows);ids={r["ticker"] for r in rows}
    assert all(abs(mean(r[f]["coverage"] for r in rows)-summary["actual_coverage"][f])<1e-7 for f in FAMILIES)
    sources=read("four/audit-unified-engine/source_ledger.json");src={r["ticker"]:r for r in sources};assert set(src)==ids
    market=read("audit-fresh-evaluation/raw_market_top300.json");masters={r["market_record"]["ticker"]:r for r in read("audit-fresh-evaluation/security_master_audit.json")}
    md={r["ticker"]:r for r in read("audit-fresh-dart/records.json")};assert len(market)==300 and set(masters)=={r["ticker"] for r in market}==set(md)
    mm={r["ticker"]:r for r in market};assert read("audit-fresh-evaluation/summary.json")["asof"]==stamp
    counts=Counter();issues=[];by_slot=defaultdict(Counter);identity=[];unresolved_exclusions=[]
    def issue(t,f,k,reason):issues.append({"ticker":t,"family":f,"slot":k,"reason":reason});by_slot[f+"|"+k][reason]+=1
    for t in set(mm)-ids:
        m=masters[t];a=md[t]
        if m.get("status")=="master_received" and m.get("master",{}).get("share_type")!="보통주":continue
        unresolved_exclusions.append({"ticker":t,"name":mm[t]["name"],"reason":"common-share identity or classification exclusion requires review"})
    for r in rows:
        t=r["ticker"];m=masters[t];d=md[t];a=src[t]
        if m.get("status")!="master_received" or m.get("master",{}).get("share_type")!="보통주" or d.get("corp_code")!=r.get("corp_code") or mm[t]["name"]!=r["name"] or d.get("financial_model")!=r.get("financial_model") or not d.get("classification_known"):
            identity.append(t)
        for f in ("base","leading"):
            w=expected(r["financial_model"],f);contract={k:(g,v) for g,ss in w.items() for k,v in ss.items()};slots=r[f]["detail"]
            assert set(slots)==set(contract) and sum(z["weight"] for z in slots.values())==100
            orig=score_groups(a,sources,w,cut,f=="leading")["detail"]
            for k,z in slots.items():
                assert (z["factor"],z["weight"])==contract[k]
                if not finite(z["points"]):
                    counts["policy_zero" if z.get("policy_zero") else "missing"]+=1;continue
                counts["actual"]+=1
                e=z.get("evidence") or {}
                val,method=check_slot(k,z,orig.get(k))
                if val is None:issue(t,f,k,method);counts["formula_unverified"]+=1
                elif not close(val,z["points"]):issue(t,f,k,"formula_difference");counts["formula_difference"]+=1
                else:counts["formula_verified"]+=1
                if not z.get("source_ref"):issue(t,f,k,"source_missing")
                # Conservative availability: never invent a publication date.
                # Retrieval is an admissible upper bound only when recorded.
                observation=day(e.get("asof") or e.get("date") or e.get("period_end") or e.get("current_date"))
                pub=day(e.get("available_on") or e.get("published_at") or e.get("release_date"))
                ret=day(e.get("retrieved_at") or e.get("validated_at"))
                if not pub and not ret:issue(t,f,k,"publication_and_retrieval_missing")
                if observation and observation>cut:issue(t,f,k,"observation_after_market_cutoff")
                if z["factor"] in ("momentum","foreign_flow","institution_flow","flows","price") or k=="industry_relative_return":
                    obs=day(e.get("market_date") or e.get("source_cutoff") or e.get("asof") or e.get("date"))
                    if obs!=cut:issue(t,f,k,"market_cutoff_unverified")
                if e.get("availability_basis") or z.get("alternative_metric"):counts["source_precedence_review"]+=1
    assert len({r["corp_code"] for r in rows})==n
    ranks={f:rank_and_grade(rows,f) for f in FAMILIES}
    for f,rr in ranks.items():
        eligible=[r for r in rows if r[f]["coverage"]==100 and finite(r[f]["score"])]
        assert len(rr)==len(eligible)==summary["actual_complete"][f]
        assert [(x["ticker"],x["score"]) for x in rr]==[(x["ticker"],x[f]["score"]) for x in sorted(eligible,key=lambda x:(-x[f]["score"],x["ticker"]))]
        for x in rr:assert x["grade"]==grade(x["score"],x["top_pct"]/100)
    # Even a formula/identity pass is not a source precedence certificate.
    # The Dec 1 market archive is not necessarily the latest session at release.
    result={"asof":stamp,"universe":n,"actual_coverage":summary["actual_coverage"],"policy_coverage":summary["policy_coverage"],"actual_complete":summary["actual_complete"],"formula_counts":dict(counts),"issues_by_reason":dict(Counter(x["reason"] for x in issues)),"issues_by_slot":{k:dict(v) for k,v in by_slot.items()},"identity_issues":identity,"unresolved_exclusions":unresolved_exclusions,"candidate_grade_counts":{f:dict(Counter(x["grade"] for x in rr)) for f,rr in ranks.items()},"candidate_rank_contract_pass":True,"official_ranking":False,"official_rank_count":0,"stage5_complete":False,"stage6_complete":False,"stage7_official_complete":False,"release_blockers":["full raw-source formula and precedence certification","latest market session and exact source availability audit","unresolved exclusion/identity review","official release authorization; prospective performance integration"],"input_sha256":hashlib.sha256(Path("integrated/records.json").read_bytes()).hexdigest()}
    write(OUT/"summary.json",result);write(OUT/"issues.json",issues);write(OUT/"candidate_ranks.json",{"official_ranking":False,"asof":stamp,"records":ranks});print("STAGE 4-7 AUDIT SUMMARY",json.dumps({k:v for k,v in result.items() if k!="issues_by_slot"},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
