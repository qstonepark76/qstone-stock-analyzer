"""Offline leading score recovery and alternative persistence experiment.
Preserve original broker breadth. Alternatives are candidate-only, not deployed.
"""
import json,re
from pathlib import Path
from datetime import date,timedelta
from statistics import median
from collections import defaultdict,Counter
from copy import deepcopy
from final_leading_model import finite,curve
from forecast_score_policy import forecast_fraction
from leading_direct_financial import number
from leading_full_score_preview import candidate,summarize_slots,combine
from leading_naver_consensus_expand import parse_day
OUT=Path("audit-leading-recovery")
ASOF=date(2026,11,27)
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def get(t,kind):
    p=Path("expanded/raw")/(t+"-"+kind+".json")
    return read(p) if p.exists() else {}
def declared(z,t,flag,frq,account=None):
    p=z.get("params",{})
    return str(p.get("cmp_cd"))==t and str(p.get("flag"))==str(flag) and str(p.get("frq"))==str(frq) and p.get("sDT")==ASOF.strftime("%Y%m%d") and bool(p.get("finGubun")) and (account is None or str(p.get("acc_cd"))==account)
def series(c,k):
    dates,vs=c.get("TRD_DT"),c.get(k)
    out=defaultdict(set)
    if not isinstance(dates,list) or not isinstance(vs,list) or len(dates)!=len(vs):return {}
    for d,v in zip(dates,vs):
        d=parse_day(d);v=number(v)
        if d and d<=ASOF and finite(v):out[d].add(v)
    return {d:next(iter(v)) for d,v in out.items() if len(v)==1}
def revision(t):
    a,b=get(t,"annual"),get(t,"surprise_annual")
    if not declared(a,t,2,0) or not declared(b,t,5,0,"121500"):return None,"source_or_contract"
    if a["params"]["finGubun"]!=b["params"]["finGubun"]:return None,"scope_selection"
    raw=b.get("payload",{});ann=a.get("payload",{});c=raw.get("chartData",{});h=raw.get("chartHeader",[]);dy=c.get("data_yymm",[])
    k="CNS_FY1";label=f"{ASOF.year}(E)"
    if len(h)!=1 or h[0].get(k)!=label or len(dy)!=1 or dy[0].get(k) not in (label,f"{ASOF.year}12"):return None,"annual_header"
    rr=[r for r in ann.get("JsonData",[]) if isinstance(r,dict) and r.get("YYMM")==f"{ASOF.year}.12(E)" and r.get("MAIN")]
    if len(rr)!=1:return None,"annual_scope_or_period"
    hist=series(c,k);cut=ASOF-timedelta(days=30)
    def snap(d):
        ds=[x for x in hist if 0<=(d-x).days<=7]
        return max(ds) if ds else None
    d0,d1=snap(cut),snap(ASOF)
    if not d0 or not d1 or d1<=cut:return None,"dated_forecast_missing"
    x,y=hist[d0],hist[d1];den=abs(x)+abs(y)
    v=200*(y-x)/den if den else 0.
    z={"value":v,"prior":x,"current":y,"prior_date":d0.isoformat(),"current_date":d1.isoformat(),"prior_cutoff":cut.isoformat(),"date":ASOF.isoformat(),"scope":str(rr[0]["MAIN"]),"scope_selection":b["params"]["finGubun"],"period_end":f"{ASOF.year}-12-31","source_ref":b["source"]+"?cmp_cd="+t+"&flag=5&acc_cd=121500","basis":"same annual provider consensus; symmetric percent; dated <=7-day cutoff"}
    # Weekly direction persistence measures temporal consistency, NOT number of brokers.
    ds=sorted(d for d in hist if d0<=d<=d1)
    if len(ds)>=4 and all(5<=(v-u).days<=10 for u,v in zip(ds,ds[1:])):
        diffs=[hist[v]-hist[u] for u,v in zip(ds,ds[1:])]
        z["persistence"]={**{k:z[k] for k in ("scope","period_end","source_ref","date","prior_date","current_date")},"value":100*sum(1 if d>0 else .5 if d==0 else 0 for d in diffs)/len(diffs),"intervals":len(diffs),"weekly_observations":[[d.isoformat(),hist[d]] for d in ds],"basis":"weekly consensus direction persistence; unchanged neutral; not broker breadth"}
    prices=series(c,"ADJ_PRC")
    if prices.get(d0,0)>0 and prices.get(d1,0)>0:
        pr=100*(prices[d1]/prices[d0]-1)
        z["price_gap_candidate"]={"value":v-pr,"price_return_pct":pr,"revision_pct":v,"prior_date":d0.isoformat(),"current_date":d1.isoformat(),"date":ASOF.isoformat(),"source_ref":z["source_ref"],"basis":"chart ADJ_PRC fields at identical forecast observation dates; provider adjusted-price basis needs confirmation"}
    return z,None
def surprise(t):
    b=get(t,"surprise_quarterly")
    if not declared(b,t,5,1,"121500"):return None,"source_or_contract"
    raw=b.get("payload",{});h=raw.get("chartHeader",[]);tab=raw.get("tableData",{})
    if len(h)!=1:return None,"header"
    m=re.fullmatch(r"(20\d{2})/(03|06|09|12)\(A\)",str(h[0].get("ACT_FY0","")))
    if not m:return None,"actual_period"
    y,mo=map(int,m.groups());end=date(y+(mo==12),1 if mo==12 else mo+1,1)-timedelta(days=1)
    th=tab.get("tableHeaderData",[])
    if len(th)!=1 or th[0].get("CNS_FY0")!=f"{y}/{mo:02d}" or end>=ASOF or (ASOF-end).days>180:return None,"period_mismatch"
    rows=tab.get("tableData",[])
    a=[r for r in rows if r.get("QTR")=="분기실적(A)"];e=[r for r in rows if r.get("QTR")=="발표직전(E)"]
    if len(a)!=1 or len(e)!=1:return None,"row_missing"
    x,y,v=number(a[0].get("FY0")),number(e[0].get("FY0")),number(e[0].get("FY0_S"));d=parse_day(a[0].get("FY0_S"))
    if not all(finite(z) for z in (x,y,v)) or not d or not end<=d<=ASOF:return None,"actual_forecast_or_release"
    return {"value":v,"actual":x,"forecast_before_release":y,"release_date":d.isoformat(),"period_end":end.isoformat(),"scope":b["params"]["finGubun"],"date":ASOF.isoformat(),"source_ref":b["source"]+"?cmp_cd="+t+"&flag=5&acc_cd=121500&frq=1","basis":"provider published surprise percent, latest quarterly actual vs pre-release consensus"},None
def stats(rows):
    f=defaultdict(Counter);s=defaultdict(Counter)
    for r in rows:
        for k,z in r["leading"]["detail"].items():
            f[z["factor"]]["total"]+=z["weight"];s[k]["total"]+=1
            if finite(z.get("points")):f[z["factor"]]["scored"]+=z["weight"];s[k]["scored"]+=1
    return {"leading_coverage_pct":sum(r["leading"]["coverage_pct"] for r in rows)/len(rows),"factors":{k:100*v["scored"]/v["total"] for k,v in f.items()},"slots":{k:{**v,"coverage_pct":100*v["scored"]/v["total"]} for k,v in s.items()},"all_leading_slots":sum(r["leading"]["candidate_all_slots_filled"] for r in rows),"all_combined_slots":sum(r["combined"]["candidate_all_slots_filled"] for r in rows)}
def main():
    OUT.mkdir(exist_ok=True);rows=read("base/integrated_candidates.json");obs=read("observations/observations.json");wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")};targets={r["ticker"]:r for r in obs["stocks"] if not r.get("excluded")}
    if len(rows)!=290 or set(targets)!={r["ticker"] for r in rows}:raise ValueError("universe mismatch")
    rev={};surp={};gaps=Counter();counts=Counter();groups=defaultdict(dict)
    for t in targets:
        z,e=revision(t)
        if z:
            rev[t]=z
            if wics.get(t):groups[wics[t],z["scope"],z["period_end"]][t]=z["value"]
        else:gaps["op|"+e]+=1
        z,e=surprise(t)
        if z:surp[t]=z
        else:gaps["surprise|"+e]+=1
    direct=deepcopy(rows)
    for r in direct:
        t=r["ticker"];slots=r["leading"]["detail"]
        for k,z in (("op_revision_30d",rev.get(t)),("earnings_surprise",surp.get(t))):
            if z and candidate(slots[k],slots[k]["weight"]*forecast_fraction(k,z["value"],"broker_consensus"),z,"Naver archive parser recovery","actual source candidate; not final same-date verified"):counts[k]+=1
        r["leading"]=summarize_slots(slots);r["combined"]=combine(r["base"],r["leading"])
    alt=deepcopy(direct);expanded={r["ticker"]:r for r in read("expanded/records.json")}
    # Price proxy uses a single frozen date and benchmark, not mixed-date per-stock data.
    asof=obs["asof"];stamp=asof.replace("-","");days=sorted(p.stem for p in Path("data/index_history").glob("*.json") if p.stem.isdigit() and p.stem<=stamp)[-21:]
    bench=None
    if len(days)==21 and days[-1]==stamp:
        a,b=[read("data/index_history/"+d+".json").get("close") for d in (days[0],days[-1])]
        if finite(a) and finite(b) and min(a,b)>0:bench=100*(b/a-1)
    prices=defaultdict(dict)
    for t,r in targets.items():
        z=r.get("metrics",{}).get("momentum_20d",{})
        if wics.get(t) and z.get("asof")==asof and z.get("verified") is True and finite(z.get("value")):prices[wics[t]][t]=z["value"]
    for r in alt:
        t=r["ticker"];slots=r["leading"]["detail"];z=rev.get(t,{})
        def add(k,e,q,replace=False):
            if candidate(slots[k],slots[k]["weight"]*q,e,"leading alternative test","experimental definition; not approved production metric",replace=replace):counts["alternative|"+k]+=1
        if z.get("persistence"):
            # New key; no claim that temporal trend is broker breadth.
            slots.pop("upward_broker_share")
            slots["forecast_persistence"]={"factor":"earnings","weight":8,"points":None,"status":"데이터 부족"}
            e=z["persistence"];add("forecast_persistence",e,e["value"]/100)
        else:
            slots.pop("upward_broker_share")
            slots["forecast_persistence"]={"factor":"earnings","weight":8,"points":None,"status":"데이터 부족"}
        if z.get("price_gap_candidate"):
            e=z["price_gap_candidate"];add("revision_price_gap",e,forecast_fraction("revision_price_gap",e["value"],"broker_consensus"))
        if z and wics.get(t):
            pool=groups[wics[t],z["scope"],z["period_end"]]
            if len(pool)>=5:
                e={"value":median(pool.values()),"source_ref":"Naver annual operating consensus + WICS archive","peer_tickers":list(pool),"date":ASOF.isoformat(),"basis":"same scope and fiscal year median; min five; classification acquired later"}
                add("industry_earnings_revision",e,forecast_fraction("industry_earnings_revision",e["value"],"broker_consensus"))
        pool=prices.get(wics.get(t),{})
        if bench is not None and len(pool)>=5:
            e={"value":median(pool.values())-bench,"source_ref":"frozen adjusted stock returns and KOSPI close archive + WICS","date":asof,"peer_tickers":list(pool),"basis":"median WICS adjusted price return minus KOSPI price return; not official total return index; classification acquired later"}
            add("industry_relative_return",e,curve("industry_relative_return",e["value"]))
        e=expanded.get(t,{}).get("base",{}).get("target_revision")
        # Monthly aggregate is a different definition; test uniformly, do not mix broker-pair scores.
        slots.pop("target_revision_30d")
        slots["target_consensus_monthly_revision"]={"factor":"earnings","weight":6,"points":None,"status":"데이터 부족"}
        if e and finite(e.get("value")):add("target_consensus_monthly_revision",e,curve("target_revision_30d",e["value"]))
        r["leading"]=summarize_slots(slots);r["combined"]=combine(r["base"],r["leading"])
    summary={"universe":len(rows),"baseline":stats(rows),"recovered_existing":stats(direct),"alternative_test":stats(alt),"counts":dict(counts),"gaps":dict(gaps),"official_integrated":False,"note":"Alternative 8-point weekly direction persistence is NOT broker breadth. Monthly target aggregate is NOT exact 30-day matched broker revision. WICS price proxy not official index. Mixed source dates, no production ranks, no merge/deploy."}
    write(OUT/"summary.json",summary);write(OUT/"direct_candidates.json",direct);write(OUT/"alternative_candidates.json",alt);print("LEADING RECOVERY SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
