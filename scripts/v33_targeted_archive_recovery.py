"""Targeted approved archive recovery on a COPY of the successful certification.
No new universe, weight, score curve, or existing observed point changes.
Naver actual four-year sales first; approved historical actual industry
observations use the original exact/WICS/parent peer hierarchy.
Re-admit and recompute rank/grade using the certified engine, not frozen points.
"""
import copy, hashlib, json, math, os
from pathlib import Path
from collections import Counter,defaultdict
from datetime import date
from statistics import mean
from final_leading_model import finite, percentile, observed
from v33_official_score_contract import aggregate,combine,FAMILIES
from v33_strategy_eligibility_b import decide
from v33_exception_source_policy import admit
from v33_stage7_strategy_ranks import build,FACTORS

def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(v,ensure_ascii=False,allow_nan=False),encoding="utf-8")
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def main():
    root=Path("certification");a=root/"audit-strategy-b";g=root/"audit-stage7-strategies"
    ledger=a/"sanitized_score_records.json";s=read(a/"summary.json");stamp=s["asof"];cut=date.fromisoformat(stamp)
    assert s["stage5_policy_complete"] and s["stage6_policy_complete"] and s["source_policy_exception_count"]==0
    rows=read(ledger);orig=copy.deepcopy(rows);prior_sha=sha(ledger);original_source_sha=s["source_sha256"]
    by={r["ticker"]:r for r in rows};assert len(rows)==len(by)==s["universe"] and 0<len(rows)<=300
    assert all(r["share_type"]=="보통주" for r in rows)
    old={r["ticker"]:r for r in read("frozen/candidates.json")}
    raw=read("observations/observations.json")
    peer={r["ticker"]:r for r in raw["comparison_peers"]+raw["stocks"]}
    wpath=Path("wics/raw_records.json");wrows=read(wpath);wics={r["ticker"]:r.get("wics",{}) for r in wrows}
    sector_source="https://navercomp.wisereport.co.kr/v2/company/c1090001.aspx?cmp_cd=005090&cn="
    t="005090";code="G101010"
    # Reuse only the previously approved sector repair for the same issuer.
    # A different universe or an already classified issuer needs no repair.
    if t in by and by[t].get("wics_code") is None:
        assert by[t]["name"]=="SGC에너지"
        label=read(g/"rankings.json")["sectors"][code]["name"];assert "에너지장비및서비스" in label
        wics[t]={"code":code,"label":label,"source_ref":sector_source}
        by[t]["wics_code"]=code
        wrows=[r for r in wrows if r["ticker"]!=t]
        wrows.append({"ticker":t,"name":by[t]["name"],"wics":wics[t],"source_ref":sector_source})
        write(wpath,wrows)
    # User-reviewed classification: 003030 세아제강지주 is WICS steel.
    # Keep the explicit issuer-name check so this cannot drift to another listing.
    steel_ticker="003030"
    if steel_ticker in by:
        assert by[steel_ticker]["name"]=="세아제강지주"
        steel_code="G151050"
        steel_label="[WICS] 철강"
        current=by[steel_ticker].get("wics_code")
        assert current in (None,"151050",steel_code), (steel_ticker,current)
        by[steel_ticker]["wics_code"]=steel_code
        wics[steel_ticker]={"code":steel_code,"label":steel_label,"source_ref":"https://www.wiseindex.com/About/WICS"}
        wrows=[r for r in wrows if r.get("ticker")!=steel_ticker]
        wrows.append({"ticker":steel_ticker,"name":by[steel_ticker]["name"],"wics":wics[steel_ticker],"source_ref":wics[steel_ticker]["source_ref"]})
        write(wpath,wrows)
    airline = by.get("272450")
    if airline is not None:
        assert airline["name"] == "진에어"
        assert airline.get("wics_code") in (None, "G203020")
        assert wics["272450"]["code"] == "G203020"
        airline["wics_code"] = wics["272450"]["code"]
    terminal_ticker="025540"
    if terminal_ticker in by:
        assert by[terminal_ticker]["name"]=="한국단자"
        terminal_code="G201040"
        terminal_label="[WICS] 전기장비"
        current=by[terminal_ticker].get("wics_code")
        assert current in (None,terminal_code), (terminal_ticker,current)
        by[terminal_ticker]["wics_code"]=terminal_code
        wics[terminal_ticker]={"code":terminal_code,"label":terminal_label,"source_ref":"https://kind.krx.co.kr/corpdetail/totalinfo.do?isurCd=02554&kisComCd=385972&method=searchTotalInfo&repIsuCd=KR7025540006"}
        wrows=[r for r in wrows if r.get("ticker")!=terminal_ticker]
        wrows.append({"ticker":terminal_ticker,"name":by[terminal_ticker]["name"],"wics":wics[terminal_ticker],"source_ref":wics[terminal_ticker]["source_ref"]})
        write(wpath,wrows)
    counts=Counter();filled_weight=0;additions=[]
    def add(r,k,e,pool,lower,level,minimum,source_run):
        nonlocal filled_weight
        z=r["base"]["detail"][k]
        assert z["points"] is None and not z.get("policy_zero")
        assert r["ticker"] in pool and finite(e["value"]) and pool[r["ticker"]]==e["value"]
        q=percentile(e["value"],list(pool.values()),lower,minimum)
        assert finite(q) and 0<=q<=1
        evidence={**e,"peer_values":pool,"peer_count":len(pool),"peer_level":level,"lower_better":lower,"archive_run":source_run,"targeted_archive_recovery":True}
        points=round(z["weight"]*q,6)
        z.update(points=points,value=e["value"],source_ref=e["source_ref"],evidence=evidence,policy_zero=False,policy_points=None,status="기존 원천자료 재산출",peer_count=len(pool),peer_level=level)
        filled_weight+=z["weight"];counts[k]+=1
        additions.append({"ticker":r["ticker"],"slot":k,"weight":z["weight"],"points":points,"value":e["value"],"peer_level":level,"peer_count":len(pool),"source_run":source_run,"source_ref":e["source_ref"]})
    # Naver actual four-year annual sales: recalculate CAGR from source values.
    pools=defaultdict(dict);naver={}
    for t,r in by.items():
        o=old.get(t,{})
        if o.get("name")!=r["name"] or o.get("financial_model")!=r["financial_model"]:continue
        e=o.get("base",{}).get("detail",{}).get("sales_cagr",{}).get("evidence") or {}
        annual=e.get("annual_sales") or {};v=e.get("value")
        if not str(e.get("source_ref","")).startswith("https://navercomp.") or e.get("period_end")!=f"{cut.year-1}-12-31" or not e.get("scope"):continue
        try:
            if date.fromisoformat(e["observed_at"][:10])>cut:continue
        except (KeyError,ValueError,TypeError):continue
        start,end=str(cut.year-4),str(cut.year-1)
        if not all(finite(annual.get(str(y))) and annual[str(y)]>0 for y in range(cut.year-4,cut.year)):continue
        val=100*((annual[end]/annual[start])**(1/3)-1)
        if not finite(v) or abs(v-val)>1e-5:continue
        key=(r["financial_model"],e["scope"])
        pools[key][t]=val;naver[t]=({**e,"value":val},key)
    for t,(e,key) in naver.items():
        r=by[t];z=r["base"]["detail"]["sales_cagr"]
        if z["points"] is None and not z.get("policy_zero") and len(pools[key])>=5:
            add(r,"sales_cagr",e,pools[key],False,"same_model_scope",5,46667454733)
    # Existing approved accounting observations and peer populations; no new
    # fallback for a metric already present. Preserve source period and model.
    for t,r in by.items():
        p=peer.get(t,{})
        if p.get("excluded") or p.get("name")!=r["name"] or p.get("financial_model")!=r["financial_model"] or p.get("industry_code")!=r["industry_code"] or r["financial_model"] not in (None,"operating_holding"):continue
        for k in ("operating_return_on_assets","asset_turnover","margin_stability"):
            z=r["base"]["detail"].get(k)
            e=p.get("metrics",{}).get(k,{})
            if not z or z["points"] is not None or z.get("policy_zero") or not observed(e,cut) or e.get("asof")!=f"{cut.year-1}-12-31":continue
            lower=k=="margin_stability"
            if e.get("lower_better")!=lower:continue
            for level in ("exact","wics","parent"):
                pool={}
                for u,y in peer.items():
                    x=y.get("metrics",{}).get(k,{})
                    if y.get("excluded") or y.get("financial_model")!=r["financial_model"] or not observed(x,cut) or any(x.get(key)!=e.get(key) for key in ("basis","metric_id","asof","lower_better")):continue
                    code=str(r.get("industry_code") or "");other=str(y.get("industry_code") or "")
                    if level=="exact":same=bool(code and other==code)
                    elif level=="wics":same=bool(wics.get(t,{}).get("code") and wics.get(t,{}).get("code")==wics.get(u,{}).get("code"))
                    else:same=code.isdigit() and other.isdigit() and len(code)>=2 and len(other)>=2 and code[:2]==other[:2]
                    if same:pool[u]=x["value"]
                if t in pool and len(pool)>=3:
                    add(r,k,e,pool,lower,level,5 if len(pool)>=5 else 3,46051543687);break
    # Independently check all unchanged slots and newly calculated points.
    for before,r in zip(orig,rows):
        assert before["ticker"]==r["ticker"]
        assert before["leading"]==r["leading"]
        for k,z in before["base"]["detail"].items():
            n=r["base"]["detail"][k]
            assert z["weight"]==n["weight"] and z["factor"]==n["factor"]
            if finite(z["points"]):assert z==n
            elif finite(n["points"]):
                e=n["evidence"];pool=e["peer_values"]
                assert abs(n["points"]-round(n["weight"]*percentile(e["value"],list(pool.values()),e["lower_better"],3),6))<1e-7
        r["base"]=aggregate(r["base"]["detail"]);r["combined"]=combine(r["base"],r["leading"])
    policy,exceptions=admit(rows,{},defaultdict(set),set(),{}, {},stamp,s.get("evaluation_timestamp"))
    assert not exceptions
    status,ranks=decide(rows,{},{"base":True,"leading":True},set(),[],policy)
    assert all(len(ranks[f])==len(rows) for f in FAMILIES)
    result=build(rows,status,ranks,wics)
    missing_sectors=[{"ticker":t,"name":by.get(t,{}).get("name"),"wics_code":by.get(t,{}).get("wics_code"),"industry_code":by.get(t,{}).get("industry_code"),"wics_record":wics.get(t)} for t in result["sector_unclassified"]]
    if missing_sectors:
        print("SECTOR UNCLASSIFIED DETAILS",json.dumps(missing_sectors,ensure_ascii=False),flush=True)
    assert not result["sector_unclassified"]
    before={f:s["actual_coverage"][f] for f in FAMILIES}
    actual={f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES}
    assert abs(actual["base"]-before["base"]-filled_weight/len(rows))<1e-7
    write(ledger,rows);new_sha=sha(ledger)
    count=len(policy)
    s.update(actual_coverage=actual,actual_complete={f:sum(r[f]["coverage"]==100 for r in rows) for f in FAMILIES},original_actual_slot_count=count,actual_slot_count=count,source_policy_accepted_count=count,source_policy_accepted_total=count,source_policy_accepted_pct=100,source_sha256=new_sha,eligible_partial_coverage_counts={f:sum(status[t][f]["eligible"] and status[t][f]["coverage"]<100 for t in status) for f in FAMILIES},original_certification_source_sha256=original_source_sha,targeted_archive_recovery=True)
    write(a/"summary.json",s);write(a/"per_strategy_status.json",status);write(a/"eligible_ranks.json",{"asof":stamp,"official_ranking":True,"records":ranks});write(a/"policy_accepted_sources.json",list(policy.values()))
    report=read(g/"summary.json")
    report.update(factor_rank_counts={f:len(v) for f,v in result["factor_rankings"].items()},factor_top10_counts={f:len(result["top"][f]) for f in FACTORS},core_top15_counts={f:len(result["top"][f]) for f in FAMILIES},sector_count=len(result["sectors"]),sector_classified_count=len(rows),sector_unclassified=[],sector_top5_counts={k:len(v["top5"]) for k,v in result["sectors"].items()},factor_sector_rank_validation_pass=True,sector_classification_complete=True,stage7_snapshot_complete=True,targeted_archive_recovery=True)
    write(g/"summary.json",report);write(g/"rankings.json",result)
    audit={"asof":stamp,"original_certification_run":int(os.environ["QSTONE_CERTIFICATION_RUN_ID"]) if os.environ.get("QSTONE_CERTIFICATION_RUN_ID") else None,"original_ledger_sha256":prior_sha,"original_source_sha256":original_source_sha,"derived_ledger_sha256":new_sha,"before":before,"after":actual,"filled_slots":len(additions),"filled_weight":filled_weight,"counts":dict(counts),"additions":additions,"sector_source":sector_source,"sector_classified":len(rows),"objective_errors":len(exceptions),"all_targets_met":all(v>=95 for v in actual.values()),"production_published":False,"source_order":"existing Naver CAGR first; existing approved industry peer metrics only for remaining blanks; no new provider queries"}
    write("design05-review/targeted-archive-recovery.json",audit)
    print("TARGETED ARCHIVE RECOVERY",json.dumps({k:v for k,v in audit.items() if k!="additions"},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
