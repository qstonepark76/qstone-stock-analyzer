"""Unified B orchestration: current observations -> approved slots -> audit.
Do not import historical candidate points. Do not publish until all source,
identity, formula, peer and performance integration gates are verified.
"""
from v33_fiscal_year import annual_year,forecast_years
import json,re
from pathlib import Path
from datetime import date
from collections import Counter,defaultdict
from statistics import mean,median,pstdev
from final_leading_model import finite,observed,score_groups,curve,percentile,LOWER,CURVES
from v33_official_score_contract import aggregate,combine,rank_and_grade,FAMILIES
from v33_official_readiness import expected
from fundamental_candidate import derive,select,number
from metric_quality import source_check,account_check
from leading_fundamental_inputs import receipt_day
from leading_approved_classification_v4_rules import bank_ratio,HOLDING_SECURITIES
from forecast_score_policy import forecast_fraction
from leading_industry_consensus_cd import evaluate_industry
from v33_unified_sources import read,write
from v33_unified_regulatory import build as regulatory_inputs
from leading_approved_special_v2 import ratio as insurance_ratio
OUT=Path("audit-unified-engine")
# Only period-based observations are eligible to carry forward; market-dependent
# metrics must have an identical market cutoff. Do not infer publication date
# from a snapshot date or re-label a provider's old price-dependent ratios.
STATIC={"roe","roa","margin","stability","cash","sales_growth","op_growth","net_growth","sales_cagr","operating_return_on_assets","asset_turnover","cash_assets_return_pct","margin_stability","net_interest_assets_pct","cet1_pct","npl_pct","kics_pct","insurance_service_margin_pct","investment_yield_pct","ncr_pct","regulatory_leverage_pct","adjusted_capital_pct","delinquency_pct"}
MARKET={"momentum_5d","momentum_20d","momentum_60d","volatility_20d","trading_value","foreign_5d","foreign_20d","foreign_60d","institution_5d","institution_20d","institution_60d","foreign_acceleration","institution_acceleration","joint_buy","relative_acceleration","breakout","turnover_growth","overheat"}
def day(s):
    try:return date.fromisoformat(str(s)[:10])
    except (ValueError,TypeError):return None
def universe_policy_audit(top,rows,exclusions):
    """Keep the approved KOSPI top-300 source universe fixed; never pad it."""
    raw={str(x["ticker"]) for x in top}
    evaluated={str(x["ticker"]) for x in rows}
    excluded={str(x["ticker"]) for x in exclusions}
    if len(top)!=300 or len(raw)!=300:
        raise ValueError("approved source universe must remain exactly 300 unique candidates")
    if evaluated & excluded or evaluated | excluded != raw:
        raise ValueError("evaluated and excluded issuers must exactly partition the original 300")
    if any(r.get("share_type")!="보통주" for r in rows):
        raise ValueError("non-common security entered the evaluation universe")
    reasons=Counter(x["reason"] for x in exclusions)
    non_common=reasons.get("non_common",0)
    return {
        "policy":"fixed_kospi_top300_no_expansion",
        "source_candidate_count":len(top),
        "evaluated_common_stock_count":len(rows),
        "excluded_count":len(exclusions),
        "non_common_excluded_count":non_common,
        "other_excluded_count":len(exclusions)-non_common,
        "exclusions_by_reason":dict(reasons),
        "force_fill_to_300_common_stocks":False,
    }
def put(row,k,e,cut,counts,replace=False):
    if not observed(e,cut):
        counts["invalid_observation|"+k]+=1;return False
    if k in MARKET and e["asof"]!=cut.isoformat():
        counts["wrong_market_date|"+k]+=1;return False
    old=row["metrics"].get(k)
    if old and not replace:
        return False
    row["metrics"][k]=e;return True
def static_archive(e,cut):
    return isinstance(e,dict) and observed(e,cut) and bool(e.get("metric_id") or e.get("basis")) and not e.get("provisional")
def source_observation(v,basis,ref,obs,available,**extra):
    return {"value":v,"basis":basis,"source_ref":ref,"asof":obs,"available_on":available,"verified":True,**extra}
def annual_evidence(raw,rec,cut):
    year=annual_year(cut);scope=rec.get("scope");ref=rec.get("receipt");pub=receipt_day(ref or "")
    if not pub or not date(year,12,31)<=pub<=cut or not source_check(raw,year,scope):return None
    if {str(a.get("rcept_no")) for a in raw}!={ref} or {str(a.get("corp_code")) for a in raw}!={str(rec.get("corp_code"))}:return None
    return year,scope,ref,pub
def fresh_annual(row,market,rec,cut,counts):
    path=Path("audit-fresh-dart/raw")/(row["ticker"]+".json")
    if not path.exists():return
    raw=read(path);meta=annual_evidence(raw,rec,cut)
    if not meta:return
    year,scope,ref,pub=meta;m=row["financial_model"]
    vals=derive(raw,year,scope,market["market_cap"],m)
    # Latest market cap / documented positive annual denominators. The older
    # PER/PBR points are never reused. Distinct metric IDs and annual scope
    # keep valuation peer buckets separate. EV/EBITDA and PSR are not filled
    # without independently supported approved hierarchy/denominators.
    if m not in ("reit","investment_holding"):
        for k,field in (("earnings_value","per"),("book_value","pbr")):
            e=vals.get(field,{})
            if finite(e.get("value")) and e["value"]>0:
                z=source_observation(e["value"],f"annual {year}|{scope}|{field}","OpenDART receipt "+ref+" + KRX same-session market capitalization",cut.isoformat(),cut.isoformat(),metric_id=field,lower_better=True,receipt=ref,denominator_published_on=pub.isoformat(),scope=scope,account_ids=e.get("account_ids"),valuation_basis="annual not TTM")
                if put(row,k,z,cut,counts):counts["fresh_valuation|"+k]+=1
    if m in ("bank_group","direct_bank"):
        e=bank_ratio(raw,year,scope)
        if e and finite(e.get("value")):
            z=source_observation(e["value"],f"{year}|{scope}|net_interest_assets_pct",e["source_ref"],f"{year}-12-31",pub.isoformat(),metric_id="net_interest_assets_pct",lower_better=False,receipt=ref,scope=scope)
            if put(row,"net_interest_assets_pct",z,cut,counts):counts["fresh_bank_ratio"]+=1
    if m in ("life_insurance","nonlife_insurance"):
        e,_=insurance_ratio(raw,year,scope,m)
        if e:
            z=source_observation(e["value"],e["basis"],e["source_ref"],f"{year}-12-31",pub.isoformat(),metric_id=e["metric"],lower_better=False,scope=scope,receipt=ref)
            if put(row,e["metric"],z,cut,counts):counts["fresh_insurance_ratio"]+=1
    s=select(raw,"sales")
    if account_check([s]):
        p=[number(s,k) for k in ("thstrm_amount","frmtrm_amount","bfefrmtrm_amount")]
        if all(finite(x) and x>0 for x in p):
            row["alternatives"]["sales_acceleration"]=source_observation(100*(p[0]/p[1]-p[1]/p[2]),f"{year}|{scope}|annual sales growth acceleration","OpenDART receipt "+ref,f"{year}-12-31",pub.isoformat(),metric_id="sales_acceleration",scope=scope,receipt=ref)
    if m in (None,"operating_holding"):
        s,o=select(raw,"sales"),select(raw,"op")
        if account_check([s,o]):
            a,b=[number(s,k) for k in ("thstrm_amount","frmtrm_amount")]
            x,y=[number(o,k) for k in ("thstrm_amount","frmtrm_amount")]
            if all(finite(v) for v in (a,b,x,y)) and min(a,b)>0:
                row["alternatives"]["margin_two_year"]=source_observation(pstdev([100*x/a,100*y/b]),f"{year}|{scope}|two separate annual margins","OpenDART receipt "+ref,f"{year}-12-31",pub.isoformat(),metric_id="margin_two_year",lower_better=True,scope=scope,receipt=ref)
def peer_key(row,level):
    if level=="exact":return row.get("industry_code")
    return row.get("wics_code")
def comparable_pool(r,rows,k,level,alternative=False):
    host="alternatives" if alternative else "metrics"
    e=r[host].get(k);g=peer_key(r,level)
    if not e or not g:return {}
    return {p["ticker"]:p[host][k]["value"] for p in rows if p["financial_model"]==r["financial_model"] and peer_key(p,level)==g and k in p[host] and all(p[host][k].get(x)==e.get(x) for x in ("basis","metric_id","asof","lower_better"))}
def apply_margin(r,rows,slot,counts):
    e=r["alternatives"].get("margin_two_year")
    if finite(slot.get("points")) or not e:return
    for level in ("exact","wics"):
        pool=comparable_pool(r,rows,"margin_two_year",level,True)
        q=percentile(e["value"],list(pool.values()),True,3)
        if q is None:continue
        # Same approved 0.85 neutral-centered confidence. Separate peer bucket.
        slot.update(points=round(slot["weight"]*(.5+.85*(q-.5)),6),status="approved two-year margin fallback",policy_zero=False,source_ref=e["source_ref"],evidence={**e,"peer_tickers":sorted(pool),"peer_level":level},alternative_metric="margin_two_year")
        counts["alternative|margin_stability"]+=1;break
def admit_curve(slot,e,k,q,counts):
    if not finite(q) or not 0<=q<=1:return
    slot.update(points=round(slot["weight"]*q,6),status="raw observation recompute",policy_zero=False,source_ref=e["source_ref"],evidence=e)
    counts["recomputed|"+k]+=1
def main():
    meta=read("audit-fresh-evaluation/summary.json");stamp=meta["asof"];cut=date.fromisoformat(stamp)
    top=read("audit-fresh-evaluation/raw_market_top300.json")
    master={x["market_record"]["ticker"]:x for x in read("audit-fresh-evaluation/security_master_audit.json")}
    kis=read("audit-fresh-kis/market.json");dart=read("audit-fresh-dart/records.json")
    if any(x!=stamp for x in (kis["asof"],read("audit-fresh-dart/summary.json")["asof"],read("audit-unified-sources/summary.json")["asof"])):raise ValueError("cutoff mismatch")
    ids={r["ticker"] for r in top};assert len(ids)==len(top)==300 and ids==set(master)==set(kis["records"])=={r["ticker"] for r in dart}
    old={r["ticker"]:r for r in read("frozen/candidates.json")};obs=read("observations/observations.json")
    by={r["ticker"]:r for r in obs["stocks"]};da={r["ticker"]:r for r in dart}
    wr={r["ticker"]:r for r in read("wics/raw_records.json")}
    src=read("audit-unified-sources/records.json");rev=read("audit-unified-sources/industry.json")
    counts=Counter();rows=[];exclusions=[];seen_corp=set()
    four_path=Path("audit-unified-four/records.json")
    priority={}
    if four_path.exists():
        four_summary=read("audit-unified-four/summary.json")
        if four_summary["asof"]!=stamp:raise ValueError("priority four cutoff mismatch")
        priority=read(four_path)
    for m in top:
        t=m["ticker"];a=da[t];p=old.get(t);o=by.get(t,{})
        reason=None
        if master[t].get("status")!="master_received":reason="security_master_pending"
        elif master[t]["master"].get("share_type")!="보통주":reason="non_common"
        elif not a.get("classification_known") or not ((p and p.get("name")==m["name"]) or (a.get("direct_classification",{}).get("corp_code")==a.get("corp_code") and a.get("name")==m["name"])):reason="classification_pending"
        elif not a.get("corp_code"):reason="legal_issuer_pending"
        elif a["corp_code"] in seen_corp:reason="duplicate_issuer"
        if reason:
            counts[reason]+=1;exclusions.append({"ticker":t,"name":m["name"],"reason":reason});continue
        seen_corp.add(a["corp_code"])
        row={"ticker":t,"name":m["name"],"share_type":master[t]["master"]["share_type"],"market_cap":m["market_cap"],"close":m.get("close"),"corp_code":a["corp_code"],"financial_model":a["financial_model"],"industry_code":a.get("industry_code"),"wics_code":wr.get(t,{}).get("wics",{}).get("code"),"approved_industrial_v3":True,"approved_special_v2":True,"staged_peer_policy":True,"outlook_zero_policy":True,"metrics":{},"alternatives":{}}
        for k,e in a["metrics"].items():put(row,k,e,cut,counts)
        for k,e in o.get("metrics",{}).items():
            # No frozen scores; only explicitly timed verified static source observations.
            if k in STATIC and o.get("name")==m["name"] and o.get("financial_model")==row["financial_model"] and static_archive(e,cut):
                if put(row,k,{**e,"source_archive_run":46051543687},cut,counts):counts["static_reused|"+k]+=1
        for family in ("flow","price"):
            for k,v in kis["records"][t].get(family,{}).items():
                if k in MARKET and finite(v):
                    put(row,k,source_observation(v,"KIS exact session "+k,"KIS direct adjusted-price/flow "+t,stamp,stamp,metric_id=k,source_run=kis.get("source_run_by_ticker",{}).get(t),availability_basis="session-close observation; retrieval on subsequent day"),cut,counts)
        fresh_annual(row,m,a,cut,counts)
        rows.append(row)
    wics={t:z.get("wics",{}).get("code") for t,z in wr.items()}
    industry=evaluate_industry([r["ticker"] for r in rows],rev,wics,stamp)
    regs=regulatory_inputs(rows,cut)
    results=[]
    for r in rows:
        t=r["ticker"];detail={}
        for f in ("base","leading"):
            w=expected(r["financial_model"],f);z=score_groups(r,rows,w,cut,f=="leading")["detail"]
            for k,s in z.items():
                if finite(s.get("points")) and not s.get("policy_zero"):
                    s["evidence"]=r["metrics"].get(k)
            if f=="base":
                if "margin_stability" in z:apply_margin(r,rows,z["margin_stability"],counts)
                for k,s in z.items():
                    e=regs.get((t,k))
                    if e and (not finite(s.get("points")) or s.get("policy_zero")):
                        admit_curve(s,e,k,e["fraction"],counts)
                        if e.get("alternative_metric"):s["alternative_metric"]=e["alternative_metric"]
            # The existing approved source parsers return values, not scores.
            for k,e in src.get(t,{}).get(f,{}).items():
                if k not in z or not finite(e.get("value")) or e.get("date")!=stamp or not e.get("source_ref"):continue
                if k in ("rating","upside","target_revision","op_forecast_growth"):
                    if k=="rating" and not 0<=e["value"]<=3:continue
                    q=forecast_fraction(k,e["value"],"single_broker") if k=="op_forecast_growth" and e.get("source_kind")=="single_broker" else curve(k,e["value"])
                    if k=="upside" and e["value"]<=0 or k=="target_revision" and e["value"]==0:q=0
                elif k in ("op_revision_30d","earnings_surprise"):
                    q=forecast_fraction(k,e["value"],"broker_consensus")
                elif k=="forecast_persistence":
                    if not 0<=e["value"]<=100 or not e.get("weekly_observations"):continue
                    q=e["value"]/100
                else:continue
                admit_curve(z[k],{**e,"asof":stamp,"available_on":stamp,"availability_basis":"provider dated source; publication timing still audited"},k,q,counts)
            if f=="leading":
                e=src.get(t,{}).get("base",{}).get("target_revision")
                if e and e.get("provider")!="KIS" and e.get("date")==stamp and finite(e.get("value")) and e.get("source_ref"):
                    admit_curve(z["target_consensus_monthly_revision"],{**e,"asof":stamp,"available_on":stamp},"target_consensus_monthly_revision",curve("target_revision_30d",e["value"]),counts)
                e=industry.get(t)
                if e:admit_curve(z["industry_earnings_revision"],{**e,"asof":stamp,"available_on":stamp},"industry_earnings_revision",forecast_fraction("industry_earnings_revision",e["value"],"broker_consensus"),counts)
                elif not finite(z["industry_earnings_revision"].get("points")):
                    e=r["alternatives"].get("sales_acceleration")
                    if e:
                        for level in ("wics","exact"):
                            pool=comparable_pool(r,rows,"sales_acceleration",level,True)
                            if len(pool)<5:continue
                            v=median(pool.values());e2={**e,"value":v,"basis":"approved same exact industry annual sales acceleration; not earnings forecast","peer_values":pool,"peer_level":level,"source_ref":"OpenDART annual peer receipts","peer_evidence":{p["ticker"]:p["alternatives"]["sales_acceleration"] for p in rows if p["ticker"] in pool}}
                            admit_curve(z["industry_earnings_revision"],e2,"industry_earnings_revision",max(0,min(1,.5+v/80)),counts)
                            z["industry_earnings_revision"]["alternative_metric"]="sales_acceleration";break
            if f=="leading":
                for k,e in priority.get(t,{}).items():
                    if k not in ("turnover_growth","industry_relative_return","revision_price_gap","target_consensus_monthly_revision"):raise ValueError("unexpected priority metric")
                    if not finite(z[k].get("points")) and e["evidence"].get("source_cutoff")==stamp:
                        admit_curve(z[k],e["evidence"],k,e["fraction"],counts)
                        if e.get("alternative_metric"):z[k]["alternative_metric"]=e["alternative_metric"]
            detail[f]=aggregate(z)
        results.append({"ticker":t,"name":r["name"],"share_type":r["share_type"],"corp_code":r["corp_code"],"financial_model":r["financial_model"],"industry_code":r["industry_code"],"wics_code":r["wics_code"],"close":r["close"],**detail,"combined":combine(detail["base"],detail["leading"])})
    assert len({r["corp_code"] for r in results})==len(results)
    slot=defaultdict(Counter);factor=defaultdict(Counter)
    for r in results:
        for f in ("base","leading"):
            for k,z in r[f]["detail"].items():
                s=slot[f+"|"+k];g=factor[f+"|"+z["factor"]]
                s["total"]+=1;g["weight_total"]+=z["weight"]
                if finite(z["points"]):s["actual"]+=1;g["weight_actual"]+=z["weight"]
                elif z["policy_zero"]:s["policy_zero"]+=1;g["weight_policy"]+=z["weight"]
    before=read("prior-integration/summary.json")
    actual={f:mean(r[f]["coverage"] for r in results) for f in FAMILIES}
    policy={f:mean(r[f]["policy_coverage"] for r in results) for f in FAMILIES}
    eligible={f:len(rank_and_grade(results,f)) for f in FAMILIES}
    summary={"model":"v3.3 B unified engine diagnostic","asof":stamp,"universe":len(results),"raw_universe":len(top),"universe_policy":universe_policy_audit(top,results,exclusions),"excluded":exclusions,"actual_coverage":actual,"policy_coverage":policy,"previous_partial_coverage":before.get("coverage_on_known_classification_only"),"previous_partial_universe":before.get("known_classification_count"),"actual_complete":eligible,"counts":dict(counts),"slots":dict(slot),"factors":dict(factor),"official_ranking":False,"official_rank_count":0,"blocking":["final legal identity/exclusion review","complete approved source adapters including EV/EBITDA/PSR hierarchy, financial regulatory, earnings revision/persistence/price gap, turnover and industry price","publication timing and exact fallback/peer precedence validation","forward performance operational integration"],"note":"Raw-source recomputation only; partial integration never promoted. No frozen points copied."}
    write(OUT/"source_ledger.json",rows);write(OUT/"records.json",results);write(OUT/"summary.json",summary)
    print("B UNIFIED SUMMARY",json.dumps({k:v for k,v in summary.items() if k not in ("slots","factors","excluded")},ensure_ascii=False),flush=True)
    print("B FOUR INTEGRATED SLOTS",json.dumps({k:v for k,v in slot.items() if k in ("leading|turnover_growth","leading|industry_relative_return","leading|revision_price_gap","leading|target_consensus_monthly_revision")},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
