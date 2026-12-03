"""User-approved exception-based origin admission.
Policy admission is NOT an independent raw-source certificate.
Only the hashed audited ledger, known provider, valid basic data, previous
formula checks and explicit recorded exceptions are used. No imputation.
"""
import re
from datetime import date,datetime
from statistics import median
from urllib.parse import urlsplit,parse_qs
from collections import Counter
from v33_official_score_contract import finite
from v33_stage8_audit import close
from v33_final_eligibility_certification import dt
from leading_fundamental_inputs import receipt_day
from v33_strategy_eligibility_b import digest
def day(x):
    try:return date.fromisoformat(str(x)[:10])
    except (TypeError,ValueError):return None
def provider(ref,t):
    # Exact observed direct-source adapters, not arbitrary URL substrings.
    if ref.startswith("https://"):
        u=urlsplit(ref.split("; ")[0])
        if u.hostname=="navercomp.wisereport.co.kr" and u.path in ("/v3/company/c1010001.aspx","/v3/company/ajax/c1050001_data.aspx") and parse_qs(u.query).get("cmp_cd")==[t]:
            return "Naver"
        return None
    if ref=="Naver published annual operating consensus + exact WICS archive":return "Naver/WICS"
    if ref=="KIS adjusted 20-session stock returns + KRX KOSPI index":return "KIS/KRX"
    if ref=="KIS direct adjusted-price/flow "+t:return "KIS"
    if ref.startswith("OpenDART receipt ") or ref.startswith("OpenDART receipts "):return "DART"
    if ref.startswith("FISIS ") and re.search(r"(?:run|source run) (45657812226|45628809838)(?:$| )",ref):return "FISIS"
    return None
def check(t,k,z,cut,eval_at,market,wics,known_issues,identity_bad):
    errors=list(known_issues);e=z.get("evidence") or {};v=e.get("value");ref=z.get("source_ref") or ""
    p=provider(ref,t)
    if identity_bad:errors.append("issuer_identity")
    if not finite(z.get("points")) or z.get("policy_zero") or not finite(v):errors.append("missing_or_nonfinite_actual")
    if not finite(z.get("weight")) or not finite(z.get("points")) or not 0<=z["points"]<=z["weight"]+1e-6:errors.append("score_range")
    if not p or not e.get("basis") or e.get("source_ref")!=ref:errors.append("provider_or_source_metadata")
    if not eval_at:errors.append("evaluation_time_missing")
    # Observation dates vs future forecast fiscal period are distinct.
    observed=[day(e[x]) for x in ("asof","date","prior_date","current_date","market_date","source_cutoff","available_on","denominator_available_on") if e.get(x)]
    if None in observed or any(x>cut for x in observed if x):errors.append("invalid_or_future_observation")
    if any(e.get(x) and day(e[x])!=cut for x in ("market_date","source_cutoff")):errors.append("market_date_mismatch")
    times=[dt(e[x]) for x in ("retrieved_at","validated_at","archive_retrieved_by") if e.get(x)]
    if any(x is None or (eval_at and x>eval_at) for x in times):errors.append("invalid_or_future_retrieval")
    receipts=re.findall(r"(?<!\d)20\d{12}(?!\d)",ref) if p=="DART" else []
    if e.get("receipt"):receipts.append(str(e["receipt"]))
    for f in e.get("filings",[]):
        rr=str(f.get("receipt",""));receipts.append(rr)
        if receipt_day(rr)!=day(f.get("available_on")) or f.get("currency")!="KRW" or f.get("scope") not in ("CFS","OFS"):errors.append("filing_metadata_mismatch")
    if any(not receipt_day(x) or receipt_day(x)>cut for x in receipts):errors.append("invalid_or_future_receipt")
    if not observed and not times and not receipts:errors.append("no_recorded_source_date")
    if p=="DART" and not receipts:errors.append("receipt_missing")
    if p=="FISIS" and e.get("source_archive_run") not in (45657812226,45628809838):errors.append("unapproved_regulatory_archive")
    if e.get("scope") and e.get("scope") not in ("CFS","OFS","IFRS연결","IFRS별도","consolidated_group","regulatory_legal_entity"):errors.append("unknown_scope")
    pool=e.get("peer_values")
    pe=e.get("peer_evidence")
    pt=e.get("peer_tickers")
    if pool is not None:
        if not isinstance(pool,dict) or len(pool)<3 or not all(finite(x) for x in pool.values()) or (e.get("peer_count") is not None and e["peer_count"]!=len(pool)):errors.append("peer_pool_invalid")
        elif k not in ("industry_relative_return",) and t in pool and not close(pool[t],v):errors.append("own_peer_value_mismatch")
    if pt is not None and (not isinstance(pt,list) or len(set(pt))!=len(pt) or len(pt)<3 or (e.get("peer_count") is not None and len(pt)!=e["peer_count"])):errors.append("peer_membership_invalid")
    if pe is not None:
        if not isinstance(pe,dict) or len(pe)<3 or (pt is not None and set(pt)!=set(pe)) or any(not finite(x.get("value")) or not day(x.get("prior_date")) or not day(x.get("current_date")) or not day(x["prior_date"])<day(x["current_date"])<=cut or not x.get("source_ref") for x in pe.values()):errors.append("peer_forecast_invalid")
        elif k=="industry_earnings_revision" and not close(v,median(x["value"] for x in pe.values())):errors.append("peer_median_mismatch")
    if e.get("peer_level")=="exact WICS" and isinstance(pool,dict):
        w=wics.get(t)
        if not w or any(wics.get(x) and wics[x]!=w for x in pool):errors.append("wics_peer_mismatch")
    if k=="industry_earnings_revision" and isinstance(pe,dict):
        w=e.get("wics")
        if not w or (wics.get(t) and wics[t]!=w) or any(wics.get(x) and wics[x]!=w for x in pe):errors.append("wics_peer_mismatch")
    if k=="industry_relative_return":
        days=e.get("session_dates",[])
        if len(days)!=21 or days!=sorted(set(days)) or days[-1]!=cut.strftime("%Y%m%d"):errors.append("peer_market_window_invalid")
        if isinstance(pool,dict) and pool and all(finite(x) for x in pool.values()) and finite(e.get("benchmark_return")) and not close(v,median(pool.values())-e["benchmark_return"]):errors.append("peer_return_mismatch")
    if e.get("alternative_metric")=="published_monthly_target" or z.get("alternative_metric") in ("published_monthly_target","published_target_vs_current_close"):
        x,y=e.get("prior_target"),e.get("current_target");a,b=day(e.get("prior_date")),day(e.get("current_date"))
        if not all(finite(j) and j>0 for j in (x,y)) or not a or not b or not 20<=(b-a).days<=45 or not 0<=(cut-b).days<=7:errors.append("target_period_or_value_invalid")
        elif k=="upside":
            c=e.get("close")
            if not finite(c) or c<=0 or not close(c,market.get(t,{}).get("close")) or not close(e.get("target"),y) or not close(v,100*(y/c-1)):errors.append("target_upside_mismatch")
        elif not close(v,100*(y/x-1)):errors.append("target_revision_mismatch")
    if k=="rating" and e.get("provider_rating") is not None:
        x=e["provider_rating"]
        if not finite(x) or not 1<=x<=5 or not close(v,.75*(x-1)):errors.append("rating_unit_mismatch")
    if k=="revision_price_gap" and e.get("adjusted_price_endpoints"):
        a,b=day(e.get("prior_date")),day(e.get("current_date"));ps=e["adjusted_price_endpoints"]
        x=ps.get(a.strftime("%Y%m%d")) if a else None;y=ps.get(b.strftime("%Y%m%d")) if b else None
        if not all(finite(j) and j>0 for j in (x,y)) or not finite(e.get("revision_pct")) or not close(e.get("price_return_pct"),100*(y/x-1)) or not close(v,e["revision_pct"]-e["price_return_pct"]):errors.append("price_gap_mismatch")
    if k in ("earnings_value","book_value") and e.get("market_cap") is not None:
        if not close(e["market_cap"],market.get(t,{}).get("market_cap")) or not finite(v) or v<=0:errors.append("valuation_market_cap_or_unit_mismatch")
    return p,sorted(set(errors))
def admit(rows,proofs,issues,identity,market,wics,stamp,eval_at):
    accepted={};rejected=[]
    cut=date.fromisoformat(stamp);ts=dt(eval_at)
    for r in rows:
        t=r["ticker"]
        for f in ("base","leading"):
            for k,z in r[f]["detail"].items():
                key=t,f,k
                if key in proofs or not finite(z["points"]):continue
                p,errors=check(t,k,z,cut,ts,market,wics,issues.get(key,()),t in identity)
                if errors:rejected.append({"ticker":t,"family":f,"slot":k,"reasons":errors});continue
                accepted[key]={"ticker":t,"family":f,"slot":k,"slot_sha256":digest(z),"provider":p,"status":"policy_accepted_basic_checks_passed_not_independent_certificate"}
    return accepted,rejected
