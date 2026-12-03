"""Follow-up to 47010174108. Audit evidence, never promote incomplete ranks.
The baseline remains immutable. Coverage is not a release certificate.
"""
import json,re,hashlib,os
from collections import Counter,defaultdict
from datetime import date,datetime,timezone,timedelta
from pathlib import Path
from statistics import median,mean,pstdev
import requests
import v33_stage8_audit as previous
from v33_unified_sources import read,write
from v33_official_score_contract import finite,FAMILIES,aggregate,combine,rank_and_grade
from final_leading_model import percentile,curve
from forecast_score_policy import forecast_fraction
from fundamental_candidate import derive,select,number
from leading_direct_source_final import ev_ebitda
from v33_unified_base_recovery import annual_valid,hierarchy
from leading_fundamental_inputs import receipt_day
from collect import DART_KEY
OUT=Path("audit-stage7-followup")
def clip(v):return max(0,min(1,v))
def close(a,b):return previous.close(a,b)
def day(v):return previous.day(v)
def symmetry(a,b):return 200*(b-a)/(abs(a)+abs(b)) if abs(a)+abs(b) else 0
def main():
    summary=read("integrated/summary.json");rows=read("integrated/records.json");stamp=summary["asof"];cut=date.fromisoformat(stamp)
    old=read("prior-audit/summary.json");oldissues=read("prior-audit/issues.json")
    assert old["input_sha256"]==hashlib.sha256(Path("integrated/records.json").read_bytes()).hexdigest()
    assert old["asof"]==stamp and old["universe"]==len(rows)==288
    by={r["ticker"]:r for r in rows};ids=set(by)
    base={r["ticker"]:r for r in read("base/records.json")}
    four={r["ticker"]:r for r in read("four/audit-unified-engine/records.json")}
    ledger={r["ticker"]:r for r in read("four/audit-unified-engine/source_ledger.json")}
    md={r["ticker"]:r for r in read("audit-fresh-dart/records.json")}
    market={r["ticker"]:r for r in read("audit-fresh-evaluation/raw_market_top300.json")}
    master={r["market_record"]["ticker"]:r for r in read("audit-fresh-evaluation/security_master_audit.json")}
    rawkrx=read("four/audit-unified-four/krx_raw.json");assert rawkrx["asof"]==stamp and rawkrx["calendar_ok"]
    trade={t:v for t,v in rawkrx["trading_value"][stamp.replace("-","")].items() if t in ids and finite(v) and v>=0}
    corrections={};remaining=[];formula=Counter();categories=Counter();resolved=[]
    def independent(t,f,k,z):
        e=z.get("evidence") or {};v=e.get("value");m=z.get("alternative_metric") or ""
        if not finite(v):return None,"numeric_evidence_missing"
        pool=e.get("peer_values")
        if k=="trading_value" and t in trade and close(v,trade[t]) and len(trade)==e.get("peer_count"):
            q=percentile(v,list(trade.values()),False,5)
        elif k=="industry_earnings_revision" and m=="sales_acceleration":
            if not isinstance(pool,dict) or len(pool)<5 or not all(finite(x) for x in pool.values()) or not close(v,median(pool.values())):return None,"industry_sales_peer_evidence"
            q=clip(.5+v/80)
        elif k=="industry_earnings_revision" and not m:
            p=e.get("peer_evidence",{})
            if len(p)<3 or not all(finite(x.get("value")) and x.get("source_ref") and day(x.get("prior_date")) and day(x.get("current_date")) and day(x["prior_date"])<day(x["current_date"])<=cut for x in p.values()) or not close(v,median(x["value"] for x in p.values())):return None,"industry_forecast_peer_evidence"
            q=forecast_fraction(k,v,"broker_consensus")
        elif k=="margin_stability" and m=="margin_two_year":
            peers=e.get("peer_tickers") or [];vals=[]
            for p in peers:
                a=ledger.get(p,{}).get("alternatives",{}).get("margin_two_year")
                if not a or not finite(a.get("value")) or any(a.get(x)!=e.get(x) for x in ("basis","metric_id","asof","scope")):return None,"margin_peer_basis"
                vals.append(a["value"])
            q=percentile(v,vals,True,3)
            q=.5+.85*(q-.5) if q is not None else None
        elif k in ("stability","cash","insurance_service_margin_pct","investment_yield_pct","kics_pct","adjusted_capital_pct","delinquency_pct","cet1_pct","npl_pct","ncr_pct","regulatory_leverage_pct","net_interest_assets_pct","margin_stability","sales_cagr") and isinstance(pool,dict) and len(pool)>=3 and all(finite(x) for x in pool.values()):
            lower=e.get("lower_better")
            if not isinstance(lower,bool):
                lower=k in ("stability","margin_stability","npl_pct","regulatory_leverage_pct","delinquency_pct") or m=="double_leverage"
            q=percentile(v,list(pool.values()),lower,5 if k in ("stability","cash") and not e.get("metric_id") else 3)
        elif k=="earnings_revision" and m=="actual_report_revision" and e.get("source_kind") in ("broker_consensus","single_broker"):
            q=forecast_fraction(k,v,e["source_kind"])
        else:return None,"independent_formula_not_connected"
        return round(z["weight"]*q,6) if finite(q) else None,"raw_value_peer_formula"
    for x in oldissues:
        t,f,k,why=(x[a] for a in ("ticker","family","slot","reason"))
        z=by[t][f]["detail"][k];e=z.get("evidence") or {}
        categories[f+"|"+k+"|"+why]+=1
        if why=="independent_formula_not_yet_connected":
            v,method=independent(t,f,k,z)
            if v is None:remaining.append({**x,"followup_reason":method});formula["unverified"]+=1
            elif close(v,z["points"]):resolved.append({**x,"method":method});formula["verified"]+=1
            else:remaining.append({**x,"followup_reason":"formula_difference","expected_points":v,"recorded_points":z["points"]});formula["difference"]+=1
        else:remaining.append(x)
    # Check the original-source priority against earlier current-stage ledgers.
    # Equality is retention evidence, not proof that every uncollected source failed.
    precedence=Counter();precedence_issues=[];timing=Counter();timing_issues=[]
    for r in rows:
        t=r["ticker"];d=md[t]
        for f in ("base","leading"):
            for k,z in r[f]["detail"].items():
                if not finite(z["points"]):continue
                e=z.get("evidence") or {}
                prior=base[t][f]["detail"][k];initial=four[t][f]["detail"][k]
                if finite(prior["points"]) and z!=prior:
                    precedence_issues.append({"ticker":t,"family":f,"slot":k,"reason":"changed previously observed base"})
                elif finite(initial["points"]) and z!=initial:
                    precedence_issues.append({"ticker":t,"family":f,"slot":k,"reason":"changed previously observed four-slot"})
                elif finite(initial["points"]):precedence["original_retained"]+=1
                elif finite(prior["points"]):precedence["base_recovery_after_missing"]+=1
                else:precedence["six_recovery_after_missing"]+=1
                if k=="earnings_value" and z.get("alternative_metric") in ("ev_ebitda","psr"):
                    p=Path("audit-fresh-dart/raw")/(t+".json");scope=d.get("scope");corp=d.get("corp_code")
                    if p.exists():
                        raw=read(p)
                        if annual_valid(raw,corp,scope,cut.year-1,cut):
                            v=derive(raw,cut.year-1,scope,market[t]["market_cap"],r["financial_model"])
                            ev=ev_ebitda(raw,market[t]["market_cap"],scope) if r["financial_model"] in (None,"operating_holding") else None
                            if ev:v["ev_ebitda"]=ev
                            if hierarchy(v)!=z["alternative_metric"]:precedence_issues.append({"ticker":t,"family":f,"slot":k,"reason":"valuation_hierarchy_difference"})
                            else:precedence["valuation_hierarchy_confirmed"]+=1
                        else:precedence["valuation_raw_unverified"]+=1
                    else:precedence["valuation_raw_unverified"]+=1
                # Do not count synthetic available_on = market_date as actual publication.
                obs=day(e.get("asof") or e.get("date") or e.get("period_end") or e.get("current_date"))
                pub=day(e.get("published_at") or e.get("release_date") or e.get("available_on"))
                ret=day(e.get("retrieved_at") or e.get("validated_at") or e.get("archive_retrieved_by"))
                ref=e.get("receipt")
                if ref and re.fullmatch(r"\d{14}",str(ref)):
                    p=receipt_day(str(ref))
                    if p and p<=cut:timing["dated_dart_receipt"]+=1;continue
                if e.get("filings") and all(day(x.get("available_on")) and day(x["available_on"])<=cut and receipt_day(str(x.get("receipt")))==day(x["available_on"]) for x in e["filings"]):
                    timing["dated_filing_chain"]+=1;continue
                if ret:
                    timing["recorded_retrieval_day"]+=1
                    if ret>cut:timing["retrieved_after_market_day"]+=1
                    continue
                if pub and pub<cut and not e.get("availability_basis"):timing["recorded_earlier_availability_review"]+=1;continue
                timing["unconfirmed_publication_or_retrieval"]+=1
                timing_issues.append({"ticker":t,"family":f,"slot":k,"observation":str(obs),"available":str(pub),"source":z.get("source_ref")})
    # OCI legal identity: collect issuer record, not a guessed classification.
    identity=[];identity_errors=[]
    for x in old["unresolved_exclusions"]:
        t=x["ticker"];m=master[t];d=md[t];corp=d.get("corp_code")
        e={"ticker":t,"market_record":market[t],"security_master":m,"dart_archive":{"corp_code":corp,"classification_known":d.get("classification_known"),"financial_model":d.get("financial_model"),"receipt":d.get("receipt"),"scope":d.get("scope")},"status":"review_required"}
        if corp and DART_KEY:
            try:
                h=requests.get("https://opendart.fss.or.kr/api/company.json",params={"crtfc_key":DART_KEY,"corp_code":corp},timeout=(5,20),allow_redirects=False)
                if h.status_code==200:
                    z=h.json()
                    if z.get("status")=="000" and z.get("corp_code")==corp and z.get("stock_code")==t:
                        e["company"]={k:z.get(k) for k in ("corp_code","corp_name","stock_name","stock_code","corp_cls","induty_code","est_dt","acc_mt")}
                        e["retrieved_at"]=datetime.now(timezone(timedelta(hours=9))).isoformat()
                        e["status"]="issuer_identity_confirmed_classification_recompute_pending"
                    else:identity_errors.append("issuer_contract_not_confirmed")
                else:identity_errors.append("company_http_"+str(h.status_code))
            except (requests.RequestException,ValueError,TypeError):identity_errors.append("company_request_failed")
        identity.append(e)
    # Explicit rank verification using unchanged candidate ledger. No official
    # ranks emitted while the latest-session and source precedence gates remain open.
    ranks={f:rank_and_grade(rows,f) for f in FAMILIES}
    assert all(len(ranks[f])==summary["actual_complete"][f] for f in FAMILIES)
    write(OUT/"remaining_formula_issues.json",remaining);write(OUT/"resolved_formula_issues.json",resolved)
    write(OUT/"precedence_issues.json",precedence_issues);write(OUT/"timing_issues.json",timing_issues);write(OUT/"identity_evidence.json",identity)
    result={"asof":stamp,"universe":len(rows),"actual_coverage":summary["actual_coverage"],"actual_complete":summary["actual_complete"],"previous_formula_verified":old["formula_counts"]["formula_verified"],"new_formula_verified":formula["verified"],"formula_verified":old["formula_counts"]["formula_verified"]+formula["verified"],"formula_unverified":formula["unverified"],"formula_difference":formula["difference"],"previous_issue_categories":dict(categories),"precedence":dict(precedence),"precedence_issues":len(precedence_issues),"timing":dict(timing),"timing_review_count":len(timing_issues),"identity_status":[{"ticker":x["ticker"],"status":x["status"],"company":x.get("company")} for x in identity],"identity_errors":identity_errors,"candidate_rank_contract_pass":True,"official_ranking":False,"official_rank_count":0,"stage5_complete":False,"stage6_complete":False,"stage7_official_complete":False,"release_blockers":["complete independent formula and source hierarchy certification","unverified availability and latest-session rebuild","OCI classification/re-evaluation and complete issuer review"],"note":"Previous formula checks plus independently reconstructed peer formulas; retained prior scores are not a proof of source precedence. No automatic promotion."}
    write(OUT/"summary.json",result);print("STAGE7 FOLLOWUP SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
