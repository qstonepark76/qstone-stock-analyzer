"""Independent follow-up to latest integration. Fail closed on unknown source,
formula or fallback eligibility. No production publication or weight changes."""
from collections import Counter,defaultdict
from datetime import datetime,timezone,date
from pathlib import Path
from statistics import median
import hashlib,json,re
from v33_unified_sources import read,write
from v33_official_score_contract import FAMILIES,finite,normalize_rows,rank_and_grade,grade
from v33_stage8_audit import close,day
from final_leading_model import percentile
from forecast_score_policy import forecast_fraction
from leading_industry_consensus_cd import parse_revision,evaluate_industry
from leading_fundamental_inputs import receipt_day
from v33_unified_base_recovery import annual_valid,hierarchy
from fundamental_candidate import derive
from leading_direct_source_final import ev_ebitda
OUT=Path("audit-final-eligibility")
def dt(x):
    try:
        t=datetime.fromisoformat(str(x).replace("Z","+00:00"))
        return t if t.tzinfo else None
    except (TypeError,ValueError):return None
def clip(x):return max(0,min(1,x))
def same(a,b,keys):
    return all(k in a and k in b and (close(a[k],b[k]) if finite(a[k]) else a[k]==b[k]) for k in keys)
def main():
    root=Path("integration");p=root/"audit-unified-six/records.json"
    prior=read(root/"audit-latest-gate/summary.json");stamp=prior["asof"];cut=date.fromisoformat(stamp)
    assert prior["source_sha256"]==hashlib.sha256(p.read_bytes()).hexdigest()
    rows=normalize_rows(read(p));by={r["ticker"]:r for r in rows};ids=set(by)
    assert len(rows)==len(ids)==len({r["corp_code"] for r in rows})==prior["universe"]
    src={r["ticker"]:r for r in read(root/"audit-unified-engine/source_ledger.json")}
    four={r["ticker"]:r for r in read("four/audit-unified-engine/records.json")}
    base={r["ticker"]:r for r in read("base/records.json")}
    assert ids==set(src)==set(four)==set(base)
    assert read("base/summary.json")["asof"]==read("four/audit-unified-engine/summary.json")["asof"]==stamp
    md={r["ticker"]:r for r in read(root/"audit-fresh-dart/records.json")}
    market={r["ticker"]:r for r in read("market/audit-fresh-evaluation/raw_market_top300.json")}
    master={r["market_record"]["ticker"]:r for r in read("market/audit-fresh-evaluation/security_master_audit.json")}
    kis=read("market/audit-fresh-kis/market.json");krx=read("four/audit-unified-four/krx_raw.json")
    assert kis["asof"]==krx["asof"]==stamp
    stat={r["ticker"]:r for r in read("observations/observations.json")["stocks"]}
    fs=root/"audit-unified-sources";rev=read(fs/"industry.json");wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")}
    assert read(fs/"summary.json")["asof"]==stamp
    ind=evaluate_industry(sorted(ids),rev,wics,stamp)
    meta=read("artifact-metadata.json");now=datetime.now(timezone.utc)
    for a in meta.values():assert not a["expired"] and dt(a["created_at"]) and dt(a["created_at"])<=now
    trade={t:v for t,v in krx["trading_value"][stamp.replace("-","")].items() if t in ids and finite(v) and v>=0}
    def formula(t,k,z):
        e=z.get("evidence") or {};v=e.get("value");m=z.get("alternative_metric") or "";pool=e.get("peer_values")
        if not finite(v):return None
        if k=="trading_value" and close(v,trade.get(t)) and e.get("peer_count")==len(trade):q=percentile(v,list(trade.values()),False,5)
        elif k=="industry_earnings_revision" and m=="sales_acceleration" and isinstance(pool,dict) and len(pool)>=5 and all(finite(x) for x in pool.values()) and close(v,median(pool.values())):q=clip(.5+v/80)
        elif k=="margin_stability" and m=="margin_two_year":
            vals=[]
            for peer in e.get("peer_tickers",[]):
                a=src.get(peer,{}).get("alternatives",{}).get(m,{})
                if not finite(a.get("value")) or any(a.get(x)!=e.get(x) for x in ("basis","metric_id","asof","scope")):return None
                vals.append(a["value"])
            q=percentile(v,vals,True,3);q=.5+.85*(q-.5) if finite(q) else None
        elif k in ("stability","cash","insurance_service_margin_pct","investment_yield_pct","kics_pct","adjusted_capital_pct","delinquency_pct","cet1_pct","npl_pct","ncr_pct","regulatory_leverage_pct","net_interest_assets_pct","margin_stability","sales_cagr") and isinstance(pool,dict) and len(pool)>=3 and all(finite(x) for x in pool.values()):
            lower=e.get("lower_better")
            if not isinstance(lower,bool):lower=k in ("stability","margin_stability","npl_pct","regulatory_leverage_pct","delinquency_pct") or m=="double_leverage"
            q=percentile(v,list(pool.values()),lower,5 if k in ("stability","cash") and not e.get("metric_id") else 3)
        elif k=="earnings_revision" and m=="actual_report_revision" and e.get("source_kind") in ("broker_consensus","single_broker"):q=forecast_fraction(k,v,e["source_kind"])
        else:return None
        return round(z["weight"]*q,6) if finite(q) else None
    verified_peers={}
    def peer(t):
        if t in verified_peers:return verified_peers[t]
        verified_peers[t]=False
        a=fs/"raw"/(t+"-industry_annual.json");b=fs/"raw"/(t+"-op_revision.json")
        if not a.exists() or not b.exists():return False
        x,y=read(a),read(b);pa,pb=x.get("params",{}),y.get("params",{})
        if any(j.get("cmp_cd")!=t or j.get("sDT")!=stamp.replace("-","") or str(j.get("frq"))!="0" for j in (pa,pb)):return False
        if str(pa.get("flag"))!="2" or str(pb.get("flag"))!="5" or str(pb.get("acc_cd"))!="121500" or pa.get("finGubun")!=pb.get("finGubun"):return False
        if not all(dt(j.get("retrieved_at")) and dt(j["retrieved_at"])<=now for j in (x,y)):return False
        z,why=parse_revision(x["payload"],y["payload"],pb["finGubun"],t,cut)
        verified_peers[t]=bool(not why and z and same(z,rev.get(t,{}),("value","scope","period_end","prior_date","current_date","prior","current","source_ref")))
        return verified_peers[t]
    def timing(t,k,z):
        e=z.get("evidence") or {};v=e.get("value");ref=z.get("source_ref") or ""
        if ref.startswith("KIS direct adjusted-price/flow ") and e.get("asof")==stamp and e.get("metric_id")==k and close(v,kis["records"][t].get("flow",{}).get(k,kis["records"][t].get("price",{}).get(k))):
            return {"method":"exact KIS metric archive","possession_upper_bound":meta["market"]["created_at"]}
        if k=="industry_earnings_revision" and not z.get("alternative_metric"):
            a=ind.get(t,{});pe=e.get("peer_evidence",{})
            if len(pe)>=3 and pe==a.get("peer_evidence") and same(a,e,("value","wics","scope","period_end","peer_count")) and all(peer(q) for q in pe):
                return {"method":"exact industry raw peer vintages","possession_upper_bound":meta["integration"]["created_at"]}
        if e.get("filings") and all(receipt_day(str(q.get("receipt"))) and receipt_day(str(q["receipt"]))==day(q.get("available_on")) and day(q["available_on"])<=cut for q in e["filings"]):
            return {"method":"dated filing receipt chain"}
        a=stat.get(t,{});s=a.get("metrics",{}).get(k,{})
        if a.get("name")==by[t]["name"] and a.get("financial_model")==by[t]["financial_model"] and s.get("verified") is True and s.get("source_ref")==ref and same(s,e,("value","metric_id","basis","asof")):
            return {"method":"exact verified static archive observation","possession_upper_bound":meta["observations"]["created_at"]}
        return None
    def hierarchy_proof(t,k,z):
        m=z.get("alternative_metric");r=by[t];e=z.get("evidence") or {}
        if k!="earnings_value" or m not in ("ev_ebitda","psr"):return None
        d=md[t];a=root/"audit-fresh-dart/raw"/(t+".json")
        if not a.exists():return None
        raw=read(a);scope=d.get("scope");corp=d.get("corp_code");cap=market[t].get("market_cap")
        if corp!=r["corp_code"] or not finite(cap) or not annual_valid(raw,corp,scope,cut.year-1,cut,d.get("receipt")):return None
        vals=derive(raw,cut.year-1,scope,cap,r["financial_model"])
        ev=ev_ebitda(raw,cap,scope) if r["financial_model"] in (None,"operating_holding") else None
        if ev:vals["ev_ebitda"]=ev
        if hierarchy(vals)==m and close(vals[m]["value"],e.get("value")) and e.get("scope")==scope and e.get("receipt")==d.get("receipt"):
            return {"method":"reconstructed annual PER/EV-EBITDA/PSR hierarchy from same issuer filing and market capitalization"}
        return None
    resolved=[];remaining=[];retention=[];bad_time=[];identity=[]
    for x in read(root/"audit-latest-gate/issues.json"):
        t,f,k,why=(x[a] for a in ("ticker","family","slot","reason"));z=by[t][f]["detail"][k];proof=None
        if why=="independent_formula_unverified":
            v=formula(t,k,z)
            if close(v,z["points"]):proof={"method":"independent peer or curve recomputation","points":v}
        elif why=="exact_source_time_review":proof=timing(t,k,z)
        elif why=="fallback_higher_priority_admission_review":proof=hierarchy_proof(t,k,z)
        if proof:resolved.append({**x,**proof})
        else:remaining.append(x)
    for r in rows:
        t=r["ticker"];d=md[t];a=master[t]
        if a.get("status")!="master_received" or a.get("master",{}).get("share_type")!="보통주" or market[t]["name"]!=r["name"] or d.get("corp_code")!=r["corp_code"] or d.get("financial_model")!=r["financial_model"] or not d.get("classification_known"):identity.append(t)
        for f in ("base","leading"):
            for k,z in r[f]["detail"].items():
                initial=four[t][f]["detail"][k];inter=base[t][f]["detail"][k]
                if finite(initial["points"]) and (initial!=inter or initial!=z) or finite(inter["points"]) and inter!=z:
                    retention.append({"ticker":t,"family":f,"slot":k,"reason":"higher priority existing observed slot changed"})
                if not finite(z["points"]):continue
                e=z.get("evidence") or {}
                for key in ("retrieved_at","validated_at","archive_retrieved_by"):
                    if dt(e.get(key)) and dt(e[key])>now:bad_time.append({"ticker":t,"family":f,"slot":k,"reason":"future source retrieval"});break
    remaining+=retention+bad_time
    # Missing data excludes that strategy's candidate; it does not equal a
    # calculated zero. All populated slots still need full independent checks.
    technical=[x for x in remaining if x["reason"]!="missing_actual_source"]
    blockers=defaultdict(list)
    for x in remaining:blockers[(x["ticker"],x["family"])].append(x["slot"]+":"+x["reason"])
    for t in identity:
        for f in ("base","leading"):blockers[t,f].append("issuer_identity")
    review_counts={f:sum(r[f]["coverage"]==100 and not (blockers[r["ticker"],"base"] if f=="base" else blockers[r["ticker"],"leading"] if f=="leading" else blockers[r["ticker"],"base"]+blockers[r["ticker"],"leading"]) for r in rows) for f in FAMILIES}
    latest=read("latest-confirmation/audit-fresh-evaluation/summary.json")
    freshness=latest.get("status")=="raw_market_collected" and latest.get("asof")==stamp and krx.get("calendar_ok") is True and latest.get("top300_count")==300
    # Check both dates and exact market identity; no backdated new publication.
    latest_rows=read("latest-confirmation/audit-fresh-evaluation/raw_market_top300.json") if latest.get("asof") else []
    same_market=freshness and {r["ticker"]:(r["name"],r["market_cap"],r.get("close")) for r in latest_rows}=={t:(r["name"],r["market_cap"],r.get("close")) for t,r in market.items()}
    all_candidates={f:rank_and_grade(rows,f) for f in FAMILIES}
    for f,rr in all_candidates.items():
        for x in rr:assert x["grade"]==grade(x["score"],x["top_pct"]/100)
    reasons=Counter(x["reason"] for x in remaining)
    # Stage 5 requires all populated slot formula/hierarchy issues resolved.
    # Stage 6 also requires all source timing and legal identity checks.
    stage5=not any(x["reason"] in ("independent_formula_unverified","formula_difference","fallback_higher_priority_admission_review","higher priority existing observed slot changed") for x in technical)
    stage6=stage5 and not technical and not identity and not prior["unresolved_exclusions"] and same_market
    # No certified full-source pass can be inferred simply from the older
    # diagnostic, which checks arithmetic and timing but not every raw source.
    # Explicitly report this remaining independent audit requirement.
    stage7=False
    result={"asof":stamp,"latest_confirmed_session":latest.get("asof"),"same_session_market_identity":same_market,"universe":len(rows),"actual_coverage":prior["actual_coverage"],"actual_complete":prior["actual_complete"],"candidate_count_without_listed_slot_issues":review_counts,"resolved_count":len(resolved),"remaining_by_reason":dict(reasons),"retention_issues":len(retention),"identity_issues":identity,"unresolved_exclusions":prior["unresolved_exclusions"],"candidate_rank_contract_pass":True,"stage5_diagnostic_issue_pass":stage5,"stage6_diagnostic_issue_pass":stage6,"stage5_complete":False,"stage6_complete":False,"stage7_official_complete":stage7,"official_ranking":False,"official_rank_count":0,"blockers":["full raw-source and higher-priority admission certification beyond diagnostic issue list"]+([] if same_market else ["latest market snapshot changed or unconfirmed"]),"note":"Per-slot resolutions only; no official eligibility or historical publication time inferred from matching archived raw evidence."}
    write(OUT/"resolved.json",resolved);write(OUT/"remaining.json",remaining);write(OUT/"summary.json",result)
    write(OUT/"per_ticker_blockers.json",{t:{f:blockers[t,f] for f in ("base","leading")} for t in sorted(ids)})
    print("FINAL ELIGIBILITY CERTIFICATION SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
