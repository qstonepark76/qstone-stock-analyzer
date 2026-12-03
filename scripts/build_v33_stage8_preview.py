"""Stage 8 preview only: preserve DESIGN04 and load new integrated diagnostic.
No official recommendation, live publishing, or fabricated performance.
"""
import json,re
from pathlib import Path
from v33_unified_sources import read,write
from build_v33_dashboard_preview import model,broker_display
from v33_official_score_contract import finite
def main():
    audit=read("audit-stage8/summary.json");summary=read("integrated/summary.json");source=read("integrated/records.json")
    stamp=summary["asof"];assert stamp==audit["asof"] and not audit["official_ranking"]
    market=read("audit-fresh-evaluation/summary.json");assert market["asof"]==stamp
    prices={r["ticker"]:r for r in read("audit-fresh-evaluation/raw_market_top300.json")}
    wics={r["ticker"]:r.get("wics",{}) for r in read("wics/raw_records.json")}
    rows=[]
    for r in source:
        t=r["ticker"];p=prices[t];w=wics.get(t,{}) or {};b=model(r["base"]);l=model(r["leading"])
        rows.append({"ticker":t,"name":r["name"],"sector":w.get("name") or w.get("label"),"industry_code":w.get("code"),"price_date":stamp,"close":p.get("close"),"market_cap":p.get("market_cap"),"change_pct":p.get("change_pct"),"broker":broker_display(r),"base":b,"leading":l,"combined":{"coverage":.6*b["coverage"]+.4*l["coverage"],"policy_coverage":.6*b["policy_coverage"]+.4*l["policy_coverage"]}})
    actual=summary["actual_coverage"];policy=summary["policy_coverage"];n=len(rows)
    for f in ("base","leading","combined"):
        assert abs(sum(r[f]["coverage"] for r in rows)/n-actual[f])<1e-7
    out={"schema":"qstone-v33-stage8-preview-1","run_id":47008377702,"snapshot_status":"integrated_diagnostic","official_ranking":False,"market_asof":stamp,"market":{"asof":stamp,"kospi":market.get("kospi"),"kospi_change_pct":market.get("kospi_change_pct")},"count":n,"actual":actual,"policy":policy,"factors":{k:{"pct":v} for k,v in summary["factors"].items()},"records":rows,"performance_status":"not_validated","validation":{"formula_counts":audit["formula_counts"],"issues_by_reason":audit["issues_by_reason"],"official_rank_count":0}}
    path=Path("stage8-preview");path.mkdir(exist_ok=True);write(path/"data/v33-dashboard.json",out)
    html=Path("v33-dashboard.html").read_text(encoding="utf-8")
    # Keep original design file immutable. Replace frozen-only intake checks
    # and hardcoded labels in this generated review copy.
    html=re.sub(r"const baseline=\{[^\n]+\};","const baseline="+json.dumps({"count":n,"actual":actual,"policy":policy},ensure_ascii=False,separators=(",",":"))+";",html,count=1)
    html=html.replace('d.schema!=="qstone-v33-dashboard-preview-1"||d.run_id!==46667454733','d.schema!=="qstone-v33-stage8-preview-1"||d.run_id!==47008377702').replace('d.snapshot_status!=="mixed_date_candidate"','d.snapshot_status!=="integrated_diagnostic"').replace('d.records.length!==290',f'd.records.length!=={n}').replace('size!==290',f'size!=={n}')
    html=html.replace('2026.11.24',stamp.replace("-",".")).replace('2026-11-24',stamp).replace('동결','통합 검증').replace('검증 원장 290개','검증 원장 '+str(n)+'개').replace(' · 승인 2026.12.02',' · 공식 추천 미승인')
    html=html.replace('policy?[210,208,null]:[198,208,184]', 'policy?[null,null,null]:'+json.dumps([summary["actual_complete"][f] for f in ("base","leading","combined")]))
    html=html.replace('</style>', '.stage8-notice{padding:12px 16px;margin:10px 0;border:1px solid var(--line);border-left:5px solid var(--accent2);background:var(--soft);border-radius:10px;font-size:13px}.stock,.scorecell,.number{font-variant-numeric:tabular-nums}.main-panel td{line-height:1.45}.main-panel th{font-size:13px}.main-panel .scorecell.selected{font-weight:800}</style>',1)
    msg='<div class="stage8-notice"><strong>v3.3 · 디자인 검토본</strong> &nbsp; 공식 추천 미승인 · 실제 충족률과 잠정 후보순위만 표시 · 계산/공개시점 검증 미완료 항목은 별도 원장 참조</div>'
    html=re.sub(r'(<main[^>]*>)',r'\1'+msg,html,count=1)
    # Explicitly load the exact integrated JSON; no embedded synthetic data.
    assert 'qstone-v33-stage8-preview-1' in html and 'd.run_id!==47008377702' in html
    (path/"v33-dashboard.html").write_text(html,encoding="utf-8")
    write(path/"validation.json",audit)
    print("STAGE 8 PREVIEW BUILT",json.dumps({"records":n,"actual":actual,"official_ranking":False,"visual_review_required":True},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
