"""Whole-universe direct Naver-linked consensus evidence and candidate score integration.
No cross-provider verification. Preserve dates, period, metric and source. No official ranks.
"""
from v33_fiscal_year import annual_year,forecast_years
import json,re,time,os
from pathlib import Path
from datetime import date,datetime,timedelta
from collections import Counter,defaultdict
from statistics import median
import requests
from bs4 import BeautifulSoup
from leading_naver_ajax_contract import embedded,HOST,KST
from leading_direct_financial import number
from leading_direct_outlook import profit_growth
from final_leading_model import finite,curve
from forecast_score_policy import forecast_fraction
from leading_full_score_preview import candidate,summarize_slots,combine
from leading_naver_direct_ajax_probe import defaults
OUT=Path("audit-naver-consensus-expanded")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def parse_day(v):
    try:return date.fromisoformat(str(v).replace("/","-").replace(".","-")[:10])
    except ValueError:return None
def overview(html,asof):
    for c in embedded(BeautifulSoup(html,"html.parser")):
        s=c["series"]
        if not {"target_price","close_price","deg"}<=set(s):continue
        v={k:{r["date"]:r["value"] for r in s[k]} for k in ("target_price","close_price","deg")}
        d=asof.isoformat()
        if any(d not in a for a in v.values()):continue
        t,p,r=[v[k][d] for k in ("target_price","close_price","deg")]
        if not all(finite(x) for x in (t,p,r)) or t<=0 or p<=0 or not 1<=r<=5:continue
        z={"rating":{"value":.75*(r-1),"provider_rating":r,"basis":"published 1–5; provisional linear mapping"},
           "upside":{"value":100*(t/p-1),"target":t,"close":p}}
        prior=sorted(x for x,y in v["target_price"].items() if x<d and finite(y) and y>0)
        if prior and 20<=(asof-date.fromisoformat(prior[-1])).days<=45:
            z["target_revision"]={"value":100*(t/v["target_price"][prior[-1]]-1),"prior_date":prior[-1],"basis":"published monthly consensus target, not 30-day matched brokers"}
        return z
    return {}
def annual(raw,year):
    rows=raw.get("JsonData",[]) if isinstance(raw,dict) else []
    if not isinstance(rows,list):return {}
    a=[r for r in rows if isinstance(r,dict) and r.get("YYMM")==f"{year-1}.12(A)"]
    b=[r for r in rows if isinstance(r,dict) and r.get("YYMM")==f"{year}.12(E)"]
    if len(a)!=1 or len(b)!=1 or not a[0].get("MAIN") or a[0]["MAIN"]!=b[0].get("MAIN"):return {}
    x,y=[number(r.get("OP")) for r in (a[0],b[0])]
    v=profit_growth(x,y)
    return {"value":v,"actual":x,"forecast":y,"scope":a[0]["MAIN"],"period_end":f"{year}-12-31"} if finite(v) else {}
def annual_revision(raw,asof):
    # Page's operating-profit surprise chart explicitly identifies dated
    # consensus estimates and the accounting period. Use observations at
    # current and prior 30-calendar-day cutoffs, not a one-month label.
    if not isinstance(raw,dict):return {}
    header=raw.get("chartHeader",[]);chart=raw.get("chartData",{})
    if not isinstance(header,list) or len(header)!=1 or not isinstance(chart,dict):return {}
    k="CNS_FY1"
    year=next((y for y in forecast_years(asof) if header[0].get(k)==f"{y}(E)"),None)
    if year is None:return {}
    period=chart.get("data_yymm",[])
    if not isinstance(period,list) or len(period)!=1 or str(period[0].get(k))!=f"{year}12":return {}
    dates=chart.get("TRD_DT",[]);values=chart.get(k,[])
    if not isinstance(dates,list) or not isinstance(values,list) or len(dates)!=len(values):return {}
    hist=defaultdict(set)
    for d,v in zip(dates,values):
        d=parse_day(d);v=number(v)
        if d and d<=asof and finite(v):hist[d].add(v)
    def snap(cut):
        days=[d for d,vs in hist.items() if 0<=(cut-d).days<=7 and len(vs)==1]
        if not days:return None
        d=max(days);return d,next(iter(hist[d]))
    cut=asof-timedelta(days=30);a,b=snap(cut),snap(asof)
    if not a or not b or b[0]<=cut:return {}
    den=abs(a[1])+abs(b[1]);v=200*(b[1]-a[1])/den if den else 0.
    return {"value":v,"prior_cutoff":cut.isoformat(),"prior_date":a[0].isoformat(),"current_date":b[0].isoformat(),"prior":a[1],"current":b[1],"period_end":f"{year}-12-31","basis":"published operating profit consensus, dated chart vintages; <=7d cutoff age"}
def surprise(raw,asof):
    # Explicitly published surprise percent from table; no inference from
    # unidentified FY fields. Latest actual quarter only.
    if not isinstance(raw,dict):return {}
    h=raw.get("chartHeader",[]);table=raw.get("tableData",{}).get("tableData",[])
    if not isinstance(h,list) or len(h)!=1:return {}
    m=re.fullmatch(r"(20\d{2})/(03|06|09|12)\(A\)",str(h[0].get("ACT_FY0","")))
    if not m:return {}
    y,mo=map(int,m.groups())
    end=date(y+(mo==12),1 if mo==12 else mo+1,1)-timedelta(days=1)
    if end>=asof or (asof-end).days>180:return {}
    rows=[r for r in table if isinstance(r,dict) and re.sub(r"\s+","",str(r.get("QTR",""))).lower() in ("surprise","surprise(%)","서프라이즈","어닝서프라이즈","서프라이즈(%)")]
    if len(rows)!=1:return {}
    v=number(rows[0].get("FY0"))
    if not finite(v):return {}
    return {"value":v,"period_end":end.isoformat(),"basis":"provider published quarterly operating profit surprise percent"}
def main():
    OUT.mkdir(exist_ok=True);rawdir=OUT/"raw";rawdir.mkdir(exist_ok=True)
    frozen=read("base/observations.json");old=read("preview/records.json")
    targets=[r for r in frozen["stocks"] if not r.get("excluded")]
    by={r["ticker"]:r for r in old}
    if len(targets)!=290 or set(by)!={r["ticker"] for r in targets}:raise ValueError("universe mismatch")
    asof=date.fromisoformat(os.getenv("NAVER_MARKET_ASOF","2026-11-27"))
    s=requests.Session();s.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/json","Referer":"https://stock.naver.com/"})
    counts=Counter();errors=Counter();records=[];stopped=False
    def get(path,params,ref,kind):
        nonlocal stopped
        if stopped:return None
        try:
            with s.get(HOST+path,params=params,headers={"Referer":ref},timeout=(5,15),allow_redirects=False,stream=True) as res:
                counts[kind+"|HTTP_"+str(res.status_code)]+=1
                if res.status_code in (401,403,429):stopped=True;return None
                if res.status_code!=200:return None
                b=bytearray()
                for x in res.iter_content(65536):
                    b.extend(x)
                    if len(b)>5*1024*1024:errors[kind+"|size_limit"]+=1;return None
                return bytes(b)
        except requests.RequestException as e:errors[kind+"|"+type(e).__name__]+=1;return None
        finally:time.sleep(.7)
    def fetch(t,kind,path,params,ref):
        b=get(path,params,ref,kind)
        if b is None:return None
        try:r=json.loads(b)
        except (ValueError,UnicodeError):errors[kind+"|not_json"]+=1;return None
        write(rawdir/(t+"-"+kind+".json"),{"source":HOST+path,"params":params,"observed_at":datetime.now(KST).isoformat(),"payload":r})
        counts[kind+"|json"]+=1
        return r
    for i,row in enumerate(targets,1):
        if stopped:break
        t=row["ticker"];b={};l={}
        if not re.fullmatch(r"[0-9]{6}",t):errors["non_numeric_code"]+=1;continue
        page="/v3/company/c1010001.aspx";ref=HOST+page+"?cmp_cd="+t
        raw=get(page,{"cmp_cd":t},"https://stock.naver.com/","overview")
        if raw:
            for k,z in overview(raw,asof).items():b[k]={**z,"source_ref":ref,"date":asof.isoformat()}
        page="/v3/company/c1050001.aspx";ref=HOST+page+"?cmp_cd="+t
        raw=get(page,{"cmp_cd":t},"https://stock.naver.com/","consensus_page")
        if raw:
            soup=BeautifulSoup(raw,"html.parser");d=defaults(soup,"hidDT");scope=defaults(soup,"conGubun1");sup=defaults(soup,"conGubun3")
            if d==asof.strftime("%Y%m%d") and scope:
                ep="/v3/company/ajax/c1050001_data.aspx"
                params={"cmp_cd":t,"sDT":d,"finGubun":scope,"chartType":"svg","frq":0}
                z=annual(fetch(t,"annual",ep,{**params,"flag":"2"},ref),asof.year)
                if z:b["op_forecast_growth"]={**z,"source_ref":HOST+ep+"?cmp_cd="+t+"&flag=2","date":asof.isoformat()}
                opts=soup.find(id="itemSupItem")
                if sup and opts and opts.find("option",value="121500"):
                    q={**params,"flag":"5","finGubun":sup,"acc_cd":"121500"}
                    a=fetch(t,"surprise_annual",ep,q,ref);z=annual_revision(a,asof)
                    if z:l["op_revision_30d"]={**z,"source_ref":HOST+ep+"?cmp_cd="+t+"&flag=5&acc_cd=121500","scope":sup,"date":asof.isoformat()}
                    q={**q,"frq":1}
                    z=surprise(fetch(t,"surprise_quarterly",ep,q,ref),asof)
                    if z:l["earnings_surprise"]={**z,"source_ref":HOST+ep+"?cmp_cd="+t+"&flag=5&acc_cd=121500&frq=1","scope":sup,"date":asof.isoformat()}
            else:errors["consensus_page_date_or_scope"]+=1
        for k in b:counts["base|"+k]+=1
        for k in l:counts["leading|"+k]+=1
        records.append({"ticker":t,"industry_code":row.get("industry_code"),"base":b,"leading":l})
        if i%25==0:print("NAVER CONSENSUS EXPAND PROGRESS",i,len(targets),dict(counts),flush=True)
    groups=defaultdict(list)
    for r in records:
        z=r["leading"].get("op_revision_30d")
        if z and r["industry_code"]:groups[(r["industry_code"],z["scope"],z["period_end"])].append(r)
    for group,rs in groups.items():
        if len(rs)<5:continue
        val=median(r["leading"]["op_revision_30d"]["value"] for r in rs)
        for r in rs:r["leading"]["industry_earnings_revision"]={"value":val,"source_ref":"Naver same-period peer operating-profit consensus","peer_tickers":[x["ticker"] for x in rs],"date":asof.isoformat(),"basis":"same exact industry median, >=5 firms"}
    for r in records:
        x=by[r["ticker"]]
        for kind in ("base","leading"):
            for k,z in r[kind].items():
                slot=x[kind]["detail"].get(k)
                if not slot:continue
                if k in ("op_revision_30d","industry_earnings_revision","earnings_surprise"):
                    q=forecast_fraction(k,z["value"],"broker_consensus")
                else:q=curve(k,z["value"])
                if candidate(slot,slot["weight"]*q,z,"Naver direct consensus expanded","dated source candidate, mixed-date score ledger; not final ranking"):
                    counts["added|"+kind+"|"+k]+=1
    fs=defaultdict(Counter)
    for r in old:
        for k in ("base","leading"):
            r[k]=summarize_slots(r[k]["detail"])
            for z in r[k]["detail"].values():
                f=fs[k+"|"+z["factor"]];f["weight"]+=z["weight"];f["scored"]+=z["weight"] if finite(z.get("points")) else 0
        r["combined"]=combine(r["base"],r["leading"])
    summary={"universe":len(old),"processed":len(records),"market_date":asof.isoformat(),"counts":dict(counts),"errors":dict(errors),"stopped":stopped,
             "candidate_coverage_pct":{k:sum(r[k]["coverage_pct"] for r in old)/len(old) for k in ("base","leading","combined")},
             "factor_coverage_pct":{k:100*v["scored"]/v["weight"] for k,v in fs.items()},
             "candidate_all_slots_filled":{k:sum(r[k]["candidate_all_slots_filled"] for r in old) for k in ("base","leading","combined")},
             "official_integrated":False,"note":"No cross-provider verification. Direct consensus candidate scores; prior source dates differ. Provider aggregate not broker breadth or matched broker target revision. No final ranks."}
    write(OUT/"records.json",records);write(OUT/"integrated_candidates.json",old);write(OUT/"summary.json",summary);print("NAVER CONSENSUS EXPANDED SCORE",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
