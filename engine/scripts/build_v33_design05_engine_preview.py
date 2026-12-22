"""Read-only DESIGN 05 preview adapter. Reuse the certified engine output.
Do not recalculate ranks, grades, or eligibility. No production publication."""
import json, math, shutil
from pathlib import Path
from build_v33_dashboard_preview import model, broker_display, finite
from v33_official_score_contract import SCORING_VERSION
from v33_design05_supplemental_data import build_broker_report_history, build_investment_profile

FAMILIES=("base","leading","combined")
FACTORS=("financial","growth","valuation","momentum","foreign_flow","institution_flow")
def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))
def check(a,b):
    assert finite(a) and finite(b) and math.isclose(a,b,rel_tol=0,abs_tol=1e-7),(a,b)
def main():
    c=Path("certification")
    a=c/"audit-strategy-b"; g=c/"audit-stage7-strategies"
    summary=read(a/"summary.json"); ledger=read(a/"sanitized_score_records.json")
    provenance=read(c/"artifact-metadata.json")
    integration_source=provenance["integration"]
    market_source=provenance["market"]
    assert integration_source["run_id"] == market_source["run_id"]
    assert market_source["expired"] is False
    eligibility=read(a/"per_strategy_status.json"); rankfile=read(a/"eligible_ranks.json")
    report=read(g/"summary.json"); rankings=read(g/"rankings.json")
    market=read("market/audit-fresh-evaluation/summary.json")
    stamp=summary["asof"]
    report_payload=read("data/analyst_reports.json") if Path("data/analyst_reports.json").exists() else {}
    report_rows=report_payload.get("reports",[]) if isinstance(report_payload,dict) else []
    stock_names={r["ticker"]:r.get("name","") for r in ledger}
    broker_history, external_data_policy=build_broker_report_history(report_rows,stock_names,stamp)
    assert stamp==report["asof"]==rankfile["asof"]==market["asof"]==summary["latest_confirmed_session"]
    assert summary["stage5_policy_complete"] and summary["stage6_policy_complete"] and summary["core_strategy_ranks_ready"]
    assert summary["fresh_market_identity"] and summary["official_ranking"] and rankfile["official_ranking"]
    assert report["factor_sector_rank_validation_pass"] and not report["production_published"]
    assert summary["eligibility_policy"]=="external_data_default_eligible_objective_errors_only"
    assert summary["ranking_score_basis"]=="observed_weighted_points_only_no_rescaling"
    assert summary["source_policy_exception_count"]==0
    prices={r["ticker"]:r for r in read("market/audit-fresh-evaluation/raw_market_top300.json")}
    wics={r["ticker"]:r.get("wics",{}) for r in read("wics/raw_records.json")}
    # Repair only the missing sector label from Naver WICS. Keep certified
    # core ranks, grades and all score points unchanged.
    sector_repair={}
    if report.get("sector_unclassified")==["005090"]:
        t="005090";code="G101010"
        source="https://navercomp.wisereport.co.kr/v2/company/c1090001.aspx?cmp_cd=005090&cn="
        target=next(r for r in ledger if r["ticker"]==t)
        assert target["name"]=="SGC에너지" and target.get("wics_code") is None
        assert code in rankings["sectors"]
        label=rankings["sectors"][code]["name"]
        assert "에너지장비및서비스" in label
        wics[t]={"code":code,"label":label,"source_ref":source}
        target["wics_code"]=code
        rr=[{**x,"sector":label,"sector_code":code} for x in rankfile["records"]["base"] if any(r["ticker"]==x["ticker"] and r.get("wics_code")==code for r in ledger)]
        rankings["sectors"][code]={"name":label,"count":len(rr),"top5":[{**x,"sector_rank":i} for i,x in enumerate(rr[:5],1)]}
        sector_repair={"ticker":t,"wics_code":code,"label":label,"source_ref":source,"score_changed":False}
    elif report.get("sector_unclassified"):
        raise ValueError("unresolved sector classification")
    assert sum(v["count"] for v in rankings["sectors"].values())==len(rankfile["records"]["base"])
    ids={r["ticker"] for r in ledger}; n=len(ledger)
    assert n==len(ids)==len(eligibility)==summary["universe"]==report["universe"]
    assert ids==set(eligibility) and ids<=set(prices)
    core={f:{x["ticker"]:x for x in rankfile["records"][f]} for f in FAMILIES}
    factor={f:{x["ticker"]:x for x in rankings["factor_rankings"][f]} for f in FACTORS}
    for f in FAMILIES:
        rr=rankfile["records"][f]
        assert len(rr)==len(core[f])==summary["official_rank_counts"][f]
        assert rankings["top"][f]==rr[:15]
        assert [x["rank"] for x in rr]==list(range(1,len(rr)+1))
        assert all(eligibility[x["ticker"]][f]["eligible"] and eligibility[x["ticker"]][f]["ranking_ready"] for x in rr)
    for f in FACTORS:
        assert rankings["top"][f]==rankings["factor_rankings"][f][:10]
        assert len(factor[f])==len(rankings["factor_rankings"][f])
    rows=[]; totals={}
    for r in ledger:
        t=r["ticker"]; p=prices[t]; w=wics.get(t,{}) or {}
        assert r.get("wics_code")==w.get("code")
        b=model(r["base"]); l=model(r["leading"])
        scores={f:core[f].get(t,{}).get("score") for f in FAMILIES}
        scores.update({f:factor[f].get(t,{}).get("score") for f in FACTORS})
        grades={f:core[f].get(t,{}).get("grade") for f in FAMILIES}
        combined={"coverage":.6*b["coverage"]+.4*l["coverage"],"policy_coverage":.6*b["policy_coverage"]+.4*l["policy_coverage"]}
        for f,m in zip(FAMILIES,(b,l,combined)):
            check(m["coverage"],eligibility[t][f]["coverage"])
            if t in core[f]:check(m["coverage"],core[f][t]["coverage"])
        for f,m in (("base",b),("leading",l)):
            for z in m["detail"].values():
                k=f+"|"+z["factor"]; v=totals.setdefault(k,[0,0])
                v[1]+=z["weight"]
                if finite(z["points"]) and not z["policy_zero"]:v[0]+=z["weight"]
        rows.append({"ticker":t,"name":r["name"],"sector":w.get("name") or w.get("label"),"industry_code":w.get("code"),"price_date":stamp,"close":p.get("close"),"market_cap":p.get("market_cap"),"change_pct":p.get("change_pct"),"broker":broker_display(r),"broker_reports":broker_history[t],"investment_profile":build_investment_profile(b,l),"base":b,"leading":l,"combined":combined,"scores":scores,"grades":grades,"admission":eligibility[t]})
    for f in FAMILIES:
        check(sum(r[f]["coverage"] for r in rows)/n,summary["actual_coverage"][f])
    for sector in rankings["sectors"].values():
        assert len(sector["top5"])==min(5,sector["count"])
        for i,x in enumerate(sector["top5"],1):
            assert x["sector_rank"]==i
            assert x["ticker"] in core["base"]
            assert x["rank"]==core["base"][x["ticker"]]["rank"]
            check(x["score"],core["base"][x["ticker"]]["score"])
    def index(k):
        v=market.get(k)
        return (v.get("close"),v.get("change_pct")) if isinstance(v,dict) else (v,market.get(k+"_change_pct"))
    k,kc=index("kospi");q,qc=index("kosdaq")
    performance_path=c/"forward-performance.json"
    performance=read(performance_path) if performance_path.exists() else {"model_version":"3.3-official-v1","status":"no_official_snapshots","snapshot_count":0,"summary":{},"cohorts":[],"note":"공식 추천 스냅샷이 아직 발행되지 않았습니다. 첫 승인된 공식 추천부터 성과를 추적."}
    if not isinstance(performance,dict) or performance.get("status") not in ("evaluated","no_mature_official_cohorts","no_official_snapshots"):raise ValueError("forward performance artifact contract invalid")
    out={"schema":"qstone-v33-design05-engine-1","snapshot_status":"policy_admitted_pre_release","production_published":False,"market_asof":stamp,"scoring_version":SCORING_VERSION,"count":n,"external_data_policy":external_data_policy,"market":{"kospi":k,"kospi_change_pct":kc,"kosdaq":q,"kosdaq_change_pct":qc},"actual":summary["actual_coverage"],"policy":{f:sum(r[f]["policy_coverage"] for r in rows)/n for f in FAMILIES},"factors":{k:{"pct":100*a/b} for k,(a,b) in totals.items()},"records":rows,"top":rankings["top"],"sectors":rankings["sectors"],"validation":{"independent":summary["positive_slot_certificates"],"policy_accepted":summary["source_policy_accepted_count"],"independent_certification_complete":summary["stage6_independent_certification_complete"],"source_run":integration_source["run_id"],"source_market_artifact_id":market_source["id"],"source_market_created_at":market_source["created_at"],"source_market_artifact_run_id":market_source["run_id"],"source_sha256":summary["source_sha256"],"sector_repair":sector_repair,"upstream_sector_classification_complete":report.get("sector_classification_complete"),"sector_classified_count":sum(v["count"] for v in rankings["sectors"].values())},"performance":performance,"performance_status":performance.get("status","not_validated")}
    dest=Path("design05-review"); (dest/"data").mkdir(parents=True,exist_ok=True)
    (dest/"data/v33-dashboard.json").write_text(json.dumps(out,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    html=Path("v33-dashboard-design05-integrated.html").read_text(encoding="utf-8")
    for prefix in ("재무","성장","저평가","모멘텀","외국인 수급","기관 수급"):
        html=html.replace(prefix+" TOP15",prefix+" TOP10")
    (dest/"v33-dashboard.html").write_text(html,encoding="utf-8")
    print("DESIGN05 ENGINE PREVIEW BUILT",json.dumps({"count":n,"asof":stamp,"top_counts":{f:len(v) for f,v in rankings["top"].items()},"sector_count":len(rankings["sectors"]),"external_report_records":external_data_policy["eligible_records"],"external_report_tickers":external_data_policy["covered_tickers"],"published":False},ensure_ascii=False),flush=True)
if __name__=="__main__":
    main()
