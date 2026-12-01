"""Approved leading follow-up. Missing slots only; retain direct measures and evidence.
Archived candidate ledger is not a single-cutoff production rank.
"""
import os,json,time,requests
from pathlib import Path
from collections import defaultdict,Counter
from statistics import median
from datetime import date,timedelta
from final_leading_model import finite,percentile,curve
from leading_industry_consensus_cd import read,write
from leading_approved_alternatives import add,summarize_rows,slots_report
from leading_final_coverage_audit import report
from fundamental_candidate import select,number,profit_change
from metric_quality import account_check
from leading_fundamental_inputs import receipt_day
from leading_market_inputs import HOST,session_rows
from collect import DART_KEY,kis_access_token
from outlook_candidate import broker_key
OUT=Path("audit-leading-followup")
def sym(a,b):return profit_change(a,b)
def d(s):
    try:return date.fromisoformat(str(s)[:10])
    except (ValueError,TypeError):return None
def score(v,limit):return max(0,min(1,.5+v/(2*limit)))
def main():
    OUT.mkdir(exist_ok=True)
    rows=read("quarterly/candidates.json");obs=read("observations/observations.json")
    cutoff=d(obs["asof"]);year=cutoff.year;assert len(rows)==290
    meta=read("replay-source/report.json");md={r["ticker"]:r for r in meta["records"]}
    by={r["ticker"]:r for r in obs["stocks"]};models={r["ticker"]:r.get("financial_model") for r in rows}
    qv=read("quarterly/quarterly_values.json");wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")}
    before=report(rows);counts=Counter();added=Counter();conditional=defaultdict(dict)
    def missing(r,k):return not finite(r["leading"]["detail"][k].get("points"))
    session=requests.Session();cache={};stop=False
    def filing(t,y,q):
        nonlocal stop
        key=(t,y,q)
        if key in cache:return cache[key]
        cache[key]=None;m=md.get(t,{});scope=m.get("scope");corp=m.get("corp_code")
        if not corp or scope not in ("CFS","OFS"):return None
        code={1:"11013",2:"11012",3:"11014",4:"11011"}[q]
        p=Path("replay-source/source-rows")/(t+".json")
        if q==4 and y==int(meta["year"]) and p.exists():raw=read(p)
        else:
            if not DART_KEY or stop:return None
            try:
                res=session.get("https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",params={"crtfc_key":DART_KEY,"corp_code":corp,"bsns_year":y,"reprt_code":code,"fs_div":scope},timeout=(5,20),allow_redirects=False)
                counts["dart_requests"]+=1
                if res.status_code in (401,403,429):stop=True;return None
                res.raise_for_status();j=res.json()
                if str(j.get("status")) in ("010","011","012","020"):stop=True;return None
                if str(j.get("status"))!="000":return None
                raw=j.get("list")
            except (requests.RequestException,ValueError,TypeError):counts["dart_error"]+=1;return None
            finally:time.sleep(.35)
        if not isinstance(raw,list) or not raw:return None
        refs={str(x.get("rcept_no") or "") for x in raw}
        if len(refs)!=1 or any(str(x.get("reprt_code"))!=code or str(x.get("bsns_year"))!=str(y) or x.get("fs_div") not in (None,"",scope) or str(x.get("corp_code") or corp)!=corp for x in raw):return None
        ref=next(iter(refs));day=receipt_day(ref);end=date(y,3*q,31 if q in (1,4) else 30)
        if not day or not end<=day<=cutoff:return None
        op=select(raw,"op")
        if not account_check([op]):return None
        field="thstrm_amount" if q in (1,4) else "thstrm_add_amount"
        prev="frmtrm_amount" if q==4 else "frmtrm_q_amount" if q==1 else "frmtrm_add_amount"
        a,b=number(op,field),number(op,prev)
        if not all(finite(v) for v in (a,b)):return None
        e={"current":a,"previous":b,"scope":scope,"currency":op["currency"],"account":op["account_id"].replace("ifrs-full_","").replace("ifrs_",""),"receipt":ref,"available":day.isoformat()}
        cache[key]=e;return e
    def consistent(*a):return all(a) and len({(x["scope"],x["currency"],x["account"]) for x in a})==1
    # TTM at Q2 and Q3: annual prior year + current YTD - previous YTD;
    # compare each to the same TTM one year earlier.
    def ttm(t,q):
        a=filing(t,year-1,4);b=filing(t,year,q);c=filing(t,year-1,q)
        if not consistent(a,b,c) or b["previous"]!=c["current"]:return None
        current=a["current"]+b["current"]-b["previous"]
        previous=a["previous"]+c["current"]-c["previous"]
        g=sym(current,previous)
        return {"value":g,"current":current,"previous":previous,"source_ref":"OpenDART receipts "+" ".join(x["receipt"] for x in (a,b,c)),"scope":a["scope"]} if finite(g) else None
    # Existing quarterly data have original filing receipt evidence.
    for r in rows:
        t=r["ticker"];l=r["leading"]["detail"]
        if not any(missing(r,k) for k in ("op_revision_30d","forecast_persistence","earnings_surprise")):continue
        a,b=ttm(t,2),ttm(t,3)
        if a and b:
            e={"value":b["value"]-a["value"],"ttm_q2":a,"ttm_q3":b,"date":cutoff.isoformat(),"source_ref":a["source_ref"]+"; "+b["source_ref"]}
            if add(l["op_revision_30d"],10*score(e["value"],40),e,"TTM operating profit growth acceleration"):added["op_revision_30d"]+=1
            if missing(r,"forecast_persistence"):
                c=ttm(t,1)
                if c:
                    diffs=[a["value"]-c["value"],b["value"]-a["value"]]
                    z={**e,"value":100*sum(1 if v>0 else .5 if v==0 else 0 for v in diffs)/2,"ttm_q1":c,"source_ref":e["source_ref"]+"; "+c["source_ref"]}
                    if add(l["forecast_persistence"],8*z["value"]/100,z,"TTM realized improvement persistence"):added["forecast_persistence"]+=1
            if missing(r,"earnings_surprise"):
                expected=b["previous"]+a["current"]-a["previous"]
                v=sym(b["current"],expected)
                if finite(v):
                    z={**e,"value":v,"benchmark":expected,"actual":b["current"],"basis":"TTM year-over-year improvement carried forward from prior quarter; not analyst surprise"}
                    if add(l["earnings_surprise"],6*score(v,40),z,"seasonal TTM realized trend deviation"):added["earnings_surprise"]+=1
    # Narrow same official industry code is stronger than a parent prefix.
    # Parent group evidence remains conditional until economic similarity reviewed.
    def code(t):
        z=str(by.get(t,{}).get("industry_code") or "")
        return z if z.isdigit() and len(z)>=3 else None
    industry=defaultdict(dict);parent=defaultdict(dict)
    for t,z in qv.items():
        a=z.get("acceleration",{});c=code(t)
        if c and finite(a.get("value")) and a.get("date")==cutoff.isoformat() and a.get("scope") in ("CFS","OFS"):
            g=(c,models.get(t),a["scope"]);industry[g][t]=a["value"];parent[(c[:2],*g[1:])][t]=a["value"]
    price_pools=defaultdict(dict);stamp=cutoff.strftime("%Y%m%d")
    days=sorted(p.stem for p in Path("data/index_history").glob("*.json") if p.stem.isdigit() and p.stem<=stamp)[-21:];bench=None
    if len(days)==21 and days[-1]==stamp:
        a,b=[read("data/index_history/"+x+".json").get("close") for x in (days[0],days[-1])]
        if finite(a) and finite(b) and min(a,b)>0:bench=100*(b/a-1)
    for x in obs["stocks"]+obs.get("comparison_peers",[]):
        t=x["ticker"];c=str(x.get("industry_code") or "");z=x.get("metrics",{}).get("momentum_20d",{})
        if c.isdigit() and len(c)>=3 and not x.get("excluded") and z.get("verified") is True and z.get("asof")==cutoff.isoformat() and finite(z.get("value")):
            price_pools[(c,models.get(t,x.get("financial_model")))][t]=z["value"]
    for r in rows:
        t=r["ticker"];l=r["leading"]["detail"];c=code(t);scope=md.get(t,{}).get("scope")
        if c and missing(r,"industry_earnings_revision"):
            pool=industry[(c,models[t],scope)]
            if len(pool)>=5:
                v=median(pool.values());e={"value":v,"peer_tickers":sorted(pool),"date":cutoff.isoformat(),"scope":scope,"source_ref":"DART quarterly growth acceleration; identical approved KSIC code and financial model"}
                if add(l["industry_earnings_revision"],7*score(v,40),e,"same KSIC industry actual earnings acceleration"):added["industry_earnings_revision"]+=1
            elif len(parent[(c[:2],models[t],scope)])>=5:conditional[t]["parent_earnings"]="economic similarity review required"
        if missing(r,"industry_relative_return") and c and bench is not None:
            pool=price_pools[(c,models[t])]
            if len(pool)>=5:
                v=median(pool.values())-bench;e={"value":v,"date":cutoff.isoformat(),"peer_tickers":sorted(pool),"source_ref":"same approved KSIC code, verified 20-session adjusted returns and frozen KOSPI"}
                if add(l["industry_relative_return"],8*curve("industry_relative_return",v),e,"same KSIC industry relative price"):added["industry_relative_return"]+=1
        if missing(r,"industry_relative_return") and r.get("parent_price_conditional_candidate"):
            conditional[t]["parent_price"]=r["parent_price_conditional_candidate"]
    # Target prices: same broker, date window and corporate action adjustment.
    # KIS raw/adjusted daily close ratio must be constant throughout the interval;
    # absent evidence is not a verified pair.
    kis={r["ticker"]:r for r in read("kis/raw_candidates.json")}
    price_cache={};disabled=False;headers=None
    key=os.getenv("KIS_APP_KEY","").strip();secret=os.getenv("KIS_APP_SECRET","").strip()
    def call(t,start,end,adjusted):
        nonlocal disabled,headers
        k=(t,start,end,adjusted)
        if k in price_cache:return price_cache[k]
        price_cache[k]={}
        if disabled or not key or not secret:return {}
        try:
            if headers is None:
                tok=kis_access_token(key,secret);headers={"authorization":"Bearer "+tok,"appkey":key,"appsecret":secret,"custtype":"P","tr_id":"FHKST03010100"}
            res=session.get(HOST+"inquire-daily-itemchartprice",headers=headers,params={"FID_COND_MRKT_DIV_CODE":"J","FID_INPUT_ISCD":t,"FID_INPUT_DATE_1":start.strftime("%Y%m%d"),"FID_INPUT_DATE_2":end.strftime("%Y%m%d"),"FID_PERIOD_DIV_CODE":"D","FID_ORG_ADJ_PRC":"0" if adjusted else "1"},timeout=(5,20),allow_redirects=False)
            counts["kis_price_requests"]+=1
            if res.status_code in (401,403,429):disabled=True;return {}
            res.raise_for_status();j=res.json()
            if str(j.get("rt_cd"))!="0":return {}
            ds={str(x.get("stck_bsop_date")) for x in j.get("output2",[]) if start.strftime("%Y%m%d")<=str(x.get("stck_bsop_date"))<=end.strftime("%Y%m%d")}
            z=session_rows(j.get("output2",[]),("stck_clpr",),ds)
            z={k:v[0] for k,v in z.items() if v[0]>0};price_cache[k]=z;return z
        except (requests.RequestException,ValueError,TypeError,RuntimeError):counts["kis_error"]+=1;disabled=headers is None;return {}
        finally:time.sleep(.7)
    def no_action(t,a,b):
        x,y=call(t,a,b,True),call(t,a,b,False)
        if not x or set(x)!=set(y):return False
        ds=sorted(x);expected={p.stem for p in Path("data/index_history").glob("*.json") if a.strftime("%Y%m%d")<=p.stem<=b.strftime("%Y%m%d")}
        if not expected or set(ds)!=expected:return False
        ratios=[x[k]/y[k] for k in ds]
        return max(ratios)/min(ratios)<=1.001
    for r in rows:
        t=r["ticker"];l=r["leading"]["detail"]
        if missing(r,"target_consensus_monthly_revision"):
            groups=defaultdict(lambda:defaultdict(set))
            for x in kis.get(t,{}).get("invest-opinion",{}).get("date_checked_candidates",[]):
                day=d(x.get("report_date"));b=broker_key(x.get("broker"));v=x.get("target_price_candidate")
                if b and day and cutoff-timedelta(days=90)<=day<=cutoff and finite(v) and v>0:groups[b][day].add(v)
            for window in (30,60):
                pairs=[]
                for b,ds in groups.items():
                    latest=[day for day in ds if 0<=(cutoff-day).days<=14];old=[day for day in ds if 0<=(cutoff-timedelta(days=window)-day).days<=14]
                    if not latest or not old:continue
                    a,z=max(old),max(latest)
                    if a>=z or len(ds[a])!=1 or len(ds[z])!=1:continue
                    if not window-14<=(z-a).days<=window+14:continue
                    x,y=next(iter(ds[a])),next(iter(ds[z]))
                    pairs.append({"broker":b,"prior_date":a.isoformat(),"current_date":z.isoformat(),"prior_target":x,"current_target":y,"value":100*((y/x)**(30/(z-a).days)-1)})
                if pairs:
                    start=min(d(x["prior_date"]) for x in pairs);end=max(d(x["current_date"]) for x in pairs)
                    if no_action(t,start,end):
                        v=median(x["value"] for x in pairs);e={"value":v,"pairs":pairs,"window":window,"date":cutoff.isoformat(),"source_ref":"KIS dated broker target reports + raw/adjusted historical close ratio check"}
                        if add(l["target_consensus_monthly_revision"],6*curve("target_revision_30d",v),e,"matched broker target revision "+str(window)+"d"):added["target_consensus_monthly_revision"]+=1
                        break
                    conditional[t]["target_pairs"]=pairs
        if missing(r,"revision_price_gap"):
            a=qv.get(t,{}).get("acceleration",{})
            if not finite(a.get("q3_growth")):continue
            # Same fiscal quarter-end year-over-year: adjusted closes, no future release data.
            end=date(year,9,30);start=date(year-1,9,30)
            x=call(t,start-timedelta(days=10),start,True);y=call(t,end-timedelta(days=10),end,True)
            if x and y:
                ds=max(x);de=max(y)
                if (start-date.fromisoformat(ds[:4]+"-"+ds[4:6]+"-"+ds[6:])).days>7 or (end-date.fromisoformat(de[:4]+"-"+de[4:6]+"-"+de[6:])).days>7:continue
                pr=100*(y[de]/x[ds]-1);v=a["q3_growth"]-pr
                e={**a,"value":v,"profit_growth":a["q3_growth"],"price_return":pr,"price_dates":[ds,de],"source_ref":a["source_ref"]+"; KIS adjusted quarter-end close","basis":"retrospective matched fiscal quarter-end year-over-year; available after filing"}
                if add(l["revision_price_gap"],6*score(v,40),e,"realized earnings vs matched price gap"):added["revision_price_gap"]+=1
    summarize_rows(rows)
    result={"universe":len(rows),"cutoff":cutoff.isoformat(),"before":before,"after":report(rows),"details":slots_report(rows),"added":dict(added),"counts":dict(counts),"conditional_counts":dict(Counter(k for v in conditional.values() for k in v)),"official_integrated":False,"note":"Provisional alternative calibration; original coverage retained separately. Parent economic similarity and unresolved seasonal surprise remain pending; mixed archived source dates, no production ranks."}
    write(OUT/"summary.json",result);write(OUT/"candidates.json",rows);write(OUT/"conditional.json",conditional)
    print("LEADING FOLLOWUP SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
