"""Recover missing BASE earnings revision slots using public net-income consensus.
Use the page's declared flag=5, annual, net income selection; no cross-provider check.
Candidate coverage only; never substitute operating profit or claim same-date total score.
"""
import json,re,time
from pathlib import Path
from datetime import date,datetime,timedelta
from collections import Counter,defaultdict
import requests
from bs4 import BeautifulSoup
from leading_naver_ajax_contract import HOST,KST
from leading_naver_direct_ajax_probe import defaults
from leading_direct_financial import number
from final_leading_model import finite
from forecast_score_policy import forecast_fraction
from leading_full_score_preview import candidate,summarize_slots,combine
OUT=Path("audit-net-revision-recovery")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def day(v):
    try:return date.fromisoformat(str(v).replace("/","-"))
    except ValueError:return None
def parse(raw,annual,asof):
    if not isinstance(raw,dict) or not isinstance(annual,dict):return None,"response_shape"
    k="CNS_FY1";label=f"{asof.year}(E)"
    h=raw.get("chartHeader",[]);c=raw.get("chartData",{})
    if not isinstance(h,list) or len(h)!=1 or h[0].get(k)!=label or not isinstance(c,dict):return None,"annual_forecast_header"
    dy=c.get("data_yymm",[])
    if not isinstance(dy,list) or len(dy)!=1 or dy[0].get(k) not in (label,f"{asof.year}12"):return None,"period_label"
    rows=annual.get("JsonData",[])
    match=[r for r in rows if isinstance(r,dict) and r.get("YYMM")==f"{asof.year}.12(E)"] if isinstance(rows,list) else []
    if len(match)!=1 or not match[0].get("MAIN"):return None,"annual_scope_or_december_period"
    ds,vs=c.get("TRD_DT"),c.get(k)
    if not isinstance(ds,list) or not isinstance(vs,list) or len(ds)!=len(vs):return None,"series_shape"
    hist=defaultdict(set)
    for d,v in zip(ds,vs):
        d=day(d);v=number(v)
        if d and d<=asof and finite(v):hist[d].add(v)
    def snap(cut):
        dates=[d for d,v in hist.items() if 0<=(cut-d).days<=7 and len(v)==1]
        if not dates:return None
        d=max(dates);return d,next(iter(hist[d]))
    cutoff=asof-timedelta(days=30)
    a,b=snap(cutoff),snap(asof)
    if not a or not b or b[0]<=cutoff:return None,"missing_dated_forecast"
    x,y=a[1],b[1];den=abs(x)+abs(y)
    v=100*(y/x-1) if x>0 and y>=0 else 200*(y-x)/den if den else 0.
    return {"value":v,"prior":x,"current":y,"prior_cutoff":cutoff.isoformat(),"prior_date":a[0].isoformat(),"current_date":b[0].isoformat(),"period_end":f"{asof.year}-12-31","provider_scope":match[0]["MAIN"],"metric":"provider-labelled annual net income","basis":"published dated net income consensus; latest observation within 7 calendar days of each cutoff","source_kind":"broker_consensus"},None
def main():
    OUT.mkdir(exist_ok=True);rawdir=OUT/"raw";rawdir.mkdir(exist_ok=True)
    records=read("peer/3.json")
    if len(records)!=290 or len({r["ticker"] for r in records})!=290:raise ValueError("universe mismatch")
    s=requests.Session();s.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/json","Referer":"https://stock.naver.com/"})
    counts=Counter();errors=Counter();stop=False;asof=None;new=[]
    def get(path,params,ref,kind):
        nonlocal stop
        if stop:return None
        try:
            with s.get(HOST+path,params=params,headers={"Referer":ref},timeout=(5,15),allow_redirects=False,stream=True) as r:
                counts[kind+"|http_"+str(r.status_code)]+=1
                if r.status_code in (401,403,429):stop=True;return None
                if r.status_code!=200:return None
                data=bytearray()
                for chunk in r.iter_content(65536):
                    data.extend(chunk)
                    if len(data)>5*1024*1024:errors[kind+"|size_limit"]+=1;return None
                return bytes(data)
        except requests.RequestException as e:errors[kind+"|"+type(e).__name__]+=1;return None
        finally:time.sleep(.7)
    def fetch(t,kind,params,ref):
        ep="/v3/company/ajax/c1050001_data.aspx"
        raw=get(ep,params,ref,kind)
        if raw is None:return None
        try:r=json.loads(raw)
        except (ValueError,UnicodeError):errors[kind+"|invalid_json"]+=1;return None
        write(rawdir/(t+"-"+kind+".json"),{"source":HOST+ep,"params":params,"observed_at":datetime.now(KST).isoformat(),"payload":r})
        counts[kind+"|json"]+=1
        return r
    for i,r in enumerate(records,1):
        if stop:break
        t=r["ticker"];slot=r["base"]["detail"].get("earnings_revision")
        if not slot or finite(slot.get("points")):continue
        if not re.fullmatch(r"[0-9A-Z]{6}",t):errors["ticker_format"]+=1;continue
        page="/v3/company/c1050001.aspx";ref=HOST+page+"?cmp_cd="+t
        raw=get(page,{"cmp_cd":t},"https://stock.naver.com/","page")
        if raw is None:continue
        soup=BeautifulSoup(raw,"html.parser")
        if defaults(soup,"hidCMP_CD")!=t:errors["ticker_mismatch"]+=1;continue
        stamp=defaults(soup,"hidDT");scope=defaults(soup,"conGubun3")
        opts=soup.find(id="itemSupItem");opt=opts.find("option",value="122700") if opts else None
        if not stamp or not re.fullmatch(r"20\d{6}",stamp) or not scope or not opt or opt.get_text(strip=True)!="당기순이익":errors["page_contract"]+=1;continue
        try:d=datetime.strptime(stamp,"%Y%m%d").date()
        except ValueError:errors["invalid_date"]+=1;continue
        if d>datetime.now(KST).date():errors["future_date"]+=1;continue
        if asof is None:asof=d
        if d!=asof:errors["market_date_changed"]+=1;continue
        params={"cmp_cd":t,"sDT":stamp,"finGubun":scope,"frq":0,"chartType":"svg"}
        a=fetch(t,"annual",{**params,"flag":"2"},ref)
        b=fetch(t,"net_income",{**params,"flag":"5","acc_cd":"122700"},ref)
        z,why=parse(b,a,d)
        if why:errors[why]+=1;continue
        z.update(source_ref=HOST+"/v3/company/ajax/c1050001_data.aspx?cmp_cd="+t+"&flag=5&acc_cd=122700",date=d.isoformat(),source_scope_selection=scope)
        if candidate(slot,2*forecast_fraction("earnings_revision",z["value"],"broker_consensus"),z,"Naver direct net income consensus","current provider dated net-income candidate; mixed-date ledger"):
            counts["added_earnings_revision"]+=1;new.append({"ticker":t,**z})
        if i%50==0:print("NET REVISION PROGRESS",i,dict(counts),flush=True)
    factors=defaultdict(Counter)
    for r in records:
        r["base"]=summarize_slots(r["base"]["detail"]);r["combined"]=combine(r["base"],r["leading"])
        for z in r["base"]["detail"].values():
            f=factors[z["factor"]];f["total"]+=z["weight"];f["scored"]+=z["weight"] if finite(z.get("points")) else 0
    summary={"universe":len(records),"market_date":asof.isoformat() if asof else None,"counts":dict(counts),"errors":dict(errors),"stopped":stop,"base_coverage_pct":sum(r["base"]["coverage_pct"] for r in records)/len(records),"base_factor_coverage_pct":{k:100*v["scored"]/v["total"] for k,v in factors.items()},"earnings_revision_scored":sum(finite(r["base"]["detail"]["earnings_revision"].get("points")) for r in records),"base_all_slots_filled":sum(r["base"]["candidate_all_slots_filled"] for r in records),"official_integrated":False,"note":"Mixed-date candidate coverage with 3-peer test baseline, not official scores. No WICS staged policy implementation here."}
    write(OUT/"summary.json",summary);write(OUT/"new_records.json",new);write(OUT/"integrated_candidates.json",records);print("NET REVISION RECOVERY SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
