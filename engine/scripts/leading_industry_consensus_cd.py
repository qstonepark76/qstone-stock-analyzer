"""Approved industry consensus C/D: exact WICS, consolidated estimates, min 5 then 3.
No individual estimate required for industry score. Fresh D snapshot never mixed with old C forecasts.
PER audit: reapply approved company model classification, keep positive published PER only.
"""
from v33_fiscal_year import annual_year,forecast_years
import json,re,time
from pathlib import Path
from datetime import date,datetime,timedelta
from statistics import median
from collections import Counter,defaultdict
from copy import deepcopy
import requests
from bs4 import BeautifulSoup
from leading_naver_ajax_contract import HOST,KST
from leading_naver_direct_ajax_probe import defaults
from leading_naver_wics_recovery import score
from leading_naver_consensus_expand import parse_day
from leading_direct_financial import number
from final_leading_model import finite
from forecast_score_policy import forecast_fraction
from leading_full_score_preview import candidate,summarize_slots,combine
from leading_recovery_experiment import stats
OUT=Path("audit-industry-consensus")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def groups(rev,wics,asof):
    g=defaultdict(dict)
    for t,e in rev.items():
        if e.get("scope")!="IFRS연결" or e.get("period_end")!=asof[:4]+"-12-31" or e.get("date")!=asof or not finite(e.get("value")) or not wics.get(t):continue
        g[wics[t]][t]=e
    return g
def evaluate_industry(targets,rev,wics,asof):
    g=groups(rev,wics,asof);out={}
    for t in targets:
        pool=g.get(wics.get(t),{})
        if len(pool)<3:continue
        out[t]={"value":median(e["value"] for e in pool.values()),"peer_count":len(pool),"peer_tickers":sorted(pool),"peer_threshold":5 if len(pool)>=5 else 3,"source_ref":"Naver published annual operating consensus + exact WICS archive","date":asof,"period_end":asof[:4]+"-12-31","scope":"IFRS연결","wics":wics[t],"own_forecast_required":False,"basis":"median symmetric forecast revision; consolidated same fiscal period and cutoff; classification archive may postdate cutoff","peer_evidence":{p:{k:e.get(k) for k in ("value","prior_date","current_date","source_ref")} for p,e in pool.items()}}
    return out
def parse_revision(a,b,scope,t,d):
    if not isinstance(a,dict) or not isinstance(b,dict):return None,"response_shape"
    c=b.get("chartData",{});h=b.get("chartHeader",[]);dy=c.get("data_yymm",[]);k="CNS_FY1"
    year=next((y for y in forecast_years(d) if len(h)==1 and h[0].get(k)==f"{y}(E)"),annual_year(d)+1);label=f"{year}(E)"
    if len(h)!=1 or h[0].get(k)!=label or len(dy)!=1 or dy[0].get(k) not in (label,f"{year}12"):return None,"annual_header"
    rr=[r for r in a.get("JsonData",[]) if isinstance(r,dict) and r.get("YYMM")==f"{year}.12(E)" and r.get("MAIN")=="IFRS연결"]
    if len(rr)!=1:return None,"annual_consolidated_period"
    ds,vs=c.get("TRD_DT"),c.get(k)
    if not isinstance(ds,list) or not isinstance(vs,list) or len(ds)!=len(vs):return None,"series_shape"
    hist=defaultdict(set)
    for x,y in zip(ds,vs):
        x=parse_day(x);y=number(y)
        if x and x<=d and finite(y):hist[x].add(y)
    cut=d-timedelta(days=30)
    def snap(x):
        days=[v for v,s in hist.items() if 0<=(x-v).days<=7 and len(s)==1]
        return max(days) if days else None
    x,y=snap(cut),snap(d)
    if not x or not y or y<=cut:return None,"dated_forecast_missing"
    u,v=next(iter(hist[x])),next(iter(hist[y]));den=abs(u)+abs(v)
    return {"value":200*(v-u)/den if den else 0,"scope":"IFRS연결","period_end":f"{year}-12-31","date":d.isoformat(),"prior":u,"current":v,"prior_date":x.isoformat(),"current_date":y.isoformat(),"prior_cutoff":cut.isoformat(),"scope_selection":scope,"source_ref":HOST+"/v3/company/ajax/c1050001_data.aspx?cmp_cd="+t+"&flag=5&acc_cd=121500","basis":"same annual provider consensus; symmetric percent; <=7d cutoff"},None
def load():
    rows=read("leading/alternative_candidates.json");base={r["ticker"]:r for r in read("base/integrated_candidates.json")};wr=read("wics/raw_records.json");wics={r["ticker"]:r.get("wics",{}).get("code") for r in wr};targets=[r["ticker"] for r in rows]
    if len(rows)!=290 or set(targets)!=set(base):raise ValueError("universe mismatch")
    for r in rows:r["base"]=base[r["ticker"]]["base"];r["financial_model"]=base[r["ticker"]].get("financial_model")
    return rows,wr,wics,targets
def archive():
    OUT.mkdir(exist_ok=True);rows,wr,wics,targets=load()
    rev={r["ticker"]:r["leading"]["detail"]["op_revision_30d"].get("evidence",{}) for r in rows}
    rev={t:e for t,e in rev.items() if finite(e.get("value"))}
    out=evaluate_industry(targets,rev,wics,"2026-11-27")
    for r in rows:
        t=r["ticker"];s=r["leading"]["detail"];s["industry_earnings_revision"]={"factor":"industry","weight":7,"points":None,"status":"데이터 부족"}
        if t in out:candidate(s["industry_earnings_revision"],7*forecast_fraction("industry_earnings_revision",out[t]["value"],"broker_consensus"),out[t],"approved industry C","same WICS consolidated median; individual forecast not required")
        r["leading"]=summarize_slots(s);r["combined"]=combine(r["base"],r["leading"])
    # Retain current positive PER observations, audit approved reclassification
    # separately; do not turn absent/nonpositive PER into an artificial score.
    models={r["ticker"]:r["financial_model"] for r in rows}
    for r in wr:
        if r["ticker"] in models:r["financial_model"]=models[r["ticker"]]
    scores,_=score(wr);by={r["ticker"]:r for r in wr};missing=[];new=[]
    for r in rows:
        t=r["ticker"];s=r["base"]["detail"]["earnings_value"]
        if finite(s.get("points")):continue
        z=scores.get(t,{}).get("per")
        if z:new.append({"ticker":t,"name":r["name"],"peer_count":z["peer_count"],"peer_level":z["peer_level"],"value":z["value"],"candidate_points":z["points"]})
        else:
            v=by.get(t,{}).get("ratios",{}).get("per",{}).get("value")
            missing.append({"ticker":t,"name":r["name"],"per":v,"reason":"no published value" if not finite(v) else "nonpositive" if v<=0 else "peer shortage","wics":wics.get(t)})
    report={"universe":290,"industry_scored":len(out),"industry_coverage_pct":100*len(out)/290,"threshold_counts":dict(Counter(e["peer_threshold"] for e in out.values())),"leading":stats(rows),"per_current_scored":sum(finite(r["base"]["detail"]["earnings_value"].get("points")) for r in rows),"per_reclassification_new_candidates":new,"per_remaining_reasons":dict(Counter(r["reason"] for r in missing)),"per_remaining":missing,"official_integrated":False}
    write(OUT/"archive_summary.json",report);write(OUT/"archive_candidates.json",rows);print("APPROVED INDUSTRY C",json.dumps(report,ensure_ascii=False),flush=True)
def fresh():
    OUT.mkdir(exist_ok=True);rows,wr,wics,targets=load();c=read(OUT/"archive_summary.json");old=read(OUT/"archive_candidates.json")
    # Target sparse industries first for peer-only expansion, but refresh all
    # target estimates so that fresh and archived dates are never mixed.
    missing_codes={wics.get(r["ticker"]) for r in old if not finite(r["leading"]["detail"]["industry_earnings_revision"].get("points"))}
    target_codes={wics.get(t) for t in targets if wics.get(t)}
    # First sparse groups, then remaining comparable peers; only exact WICS.
    extras=sorted({r["ticker"] for r in wr if r.get("peer_only") and wics.get(r["ticker"]) in target_codes and r["ticker"] not in targets},key=lambda t:(wics[t] not in missing_codes,t))
    selected=targets+extras;counts=Counter();errors=Counter();rev={};stop=False;asof=None
    s=requests.Session();s.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/json"});root=OUT/"fresh_raw";root.mkdir(exist_ok=True)
    def get(path,params,ref):
        nonlocal stop
        if stop:return None
        try:
            with s.get(HOST+path,params=params,headers={"Referer":ref},timeout=(5,15),allow_redirects=False,stream=True) as res:
                counts["http_"+str(res.status_code)]+=1
                if res.status_code in (401,403,429):stop=True;return None
                if res.status_code!=200:return None
                buf=bytearray()
                for chunk in res.iter_content(65536):
                    buf.extend(chunk)
                    if len(buf)>5*1024*1024:return None
                return bytes(buf)
        except requests.RequestException as e:errors[type(e).__name__]+=1;return None
        finally:time.sleep(.7)
    for i,t in enumerate(selected,1):
        if stop:break
        if not re.fullmatch(r"[0-9A-Z]{6}",t):errors["ticker_format"]+=1;continue
        page="/v3/company/c1050001.aspx";ref=HOST+page+"?cmp_cd="+t;raw=get(page,{"cmp_cd":t},"https://stock.naver.com/")
        if not raw:continue
        soup=BeautifulSoup(raw,"html.parser");stamp=defaults(soup,"hidDT");scope=defaults(soup,"conGubun3");opt=soup.find(id="itemSupItem")
        opt=opt.find("option",value="121500") if opt else None
        if defaults(soup,"hidCMP_CD")!=t or not stamp or not re.fullmatch(r"20\d{6}",stamp) or not scope or not opt or opt.get_text(strip=True)!="영업이익":errors["page_contract"]+=1;continue
        try:d=datetime.strptime(stamp,"%Y%m%d").date()
        except ValueError:errors["invalid_date"]+=1;continue
        if d>datetime.now(KST).date():errors["future_date"]+=1;continue
        if asof is None:asof=d
        if d!=asof:errors["market_date_changed"]+=1;continue
        params={"cmp_cd":t,"sDT":stamp,"finGubun":scope,"frq":0,"chartType":"svg"}
        def fetch(kind,p):
            raw=get("/v3/company/ajax/c1050001_data.aspx",p,ref)
            if not raw:return None
            try:x=json.loads(raw)
            except (ValueError,UnicodeError):errors["not_json"]+=1;return None
            write(root/(t+"-"+kind+".json"),{"params":p,"payload":x,"observed_at":datetime.now(KST).isoformat()});return x
        a=fetch("annual",{**params,"flag":"2"});b=fetch("op",{**params,"flag":"5","acc_cd":"121500"})
        e,why=parse_revision(a,b,scope,t,d)
        if e:rev[t]=e;counts["peer_estimate" if t in extras else "target_estimate"]+=1
        else:errors[why]+=1
        if i%25==0:print("INDUSTRY D PROGRESS",i,len(selected),dict(counts),dict(errors),flush=True)
    out=evaluate_industry(targets,rev,wics,asof.isoformat()) if asof else {};only=evaluate_industry(targets,{t:e for t,e in rev.items() if t in targets},wics,asof.isoformat()) if asof else {}
    report={"universe":290,"date":asof.isoformat() if asof else None,"planned_target_count":290,"planned_peer_count":len(extras),"counts":dict(counts),"errors":dict(errors),"stopped":stop,"fresh_target_only_scored":len(only),"fresh_with_peers_scored":len(out),"fresh_with_peers_coverage_pct":100*len(out)/290,"extra_covered_by_peers":len(set(out)-set(only)),"missing_tickers":[t for t in targets if t not in out],"official_integrated":False,"note":"Fresh same-cutoff D results separate from archived C. No old forecasts mixed in; no production ranks."}
    write(OUT/"fresh_summary.json",report);write(OUT/"fresh_industry.json",out);write(OUT/"fresh_revisions.json",rev);print("APPROVED INDUSTRY D",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":
    import sys
    if len(sys.argv)>1 and sys.argv[1]=="fresh":fresh()
    else:archive()
