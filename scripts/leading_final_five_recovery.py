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
OUT=Path("audit-leading-final-five")
def sym(a,b):return profit_change(a,b)
def d(s):
    try:return date.fromisoformat(str(s)[:10])
    except (ValueError,TypeError):return None
def score(v,limit):return max(0,min(1,.5+v/(2*limit)))
def main():
    OUT.mkdir(exist_ok=True)
    rows=read("followup/candidates.json");obs=read("observations/observations.json")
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
        sales=select(raw,"sales")
        if account_check([op,sales]):
            e["sales"]=number(sales,field);e["sales_previous"]=number(sales,prev);e["sales_account"]=sales["account_id"].replace("ifrs-full_","").replace("ifrs_","")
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
    def record(t,q):
        z=filing(t,year,q)
        return z if z else None
    def half_accel(t):
        a,b=filing(t,year,2),filing(t,year-1,2)
        if not consistent(a,b) or a["previous"]!=b["current"]:return None
        x,y=sym(a["current"],a["previous"]),sym(b["current"],b["previous"])
        if not all(finite(v) for v in (x,y)):return None
        return {"value":x-y,"current_growth":x,"prior_growth":y,"date":cutoff.isoformat(),"scope":a["scope"],"source_ref":"OpenDART receipts "+a["receipt"]+" "+b["receipt"],"basis":"same half-year year-over-year growth acceleration"}
    def margin_accel(t):
        a,b,c=[record(t,q) for q in (1,2,3)]
        if not consistent(a,b,c) or len({x.get("sales_account") for x in (a,b,c)})!=1 or not a.get("sales_account"):return None
        op=[a["current"],b["current"]-a["current"],c["current"]-b["current"]]
        sales=[a.get("sales"),b.get("sales"),c.get("sales")]
        if not all(finite(v) for v in sales):return None
        sales=[sales[0],sales[1]-sales[0],sales[2]-sales[1]]
        if min(sales)<=0:return None
        m=[100*x/y for x,y in zip(op,sales)]
        return {"value":m[2]-2*m[1]+m[0],"margins":m,"date":cutoff.isoformat(),"scope":a["scope"],"source_ref":"OpenDART receipts "+" ".join(x["receipt"] for x in (a,b,c)),"basis":"three standalone quarterly operating margin acceleration derived from YTD"}
    def code(t):
        c=str(by.get(t,{}).get("industry_code") or "")
        return c if c.isdigit() and len(c)>=3 else None
    def group(t,kind,scope):
        return ((wics.get(t) if kind=="wics" else code(t)),models.get(t),scope)
    missing_ind={r["ticker"] for r in rows if missing(r,"industry_earnings_revision")}
    need_groups={(kind,group(t,kind,md.get(t,{}).get("scope"))) for t in missing_ind for kind in ("wics","ksic") if group(t,kind,md.get(t,{}).get("scope"))[0]}
    pools=defaultdict(dict);ttm_data={}
    for r in rows:
        t=r["ticker"];l=r["leading"]["detail"];scope=md.get(t,{}).get("scope")
        if t in missing_ind or any((k,group(t,k,scope)) in need_groups for k in ("wics","ksic")) or missing(r,"revision_price_gap"):
            a,b=ttm(t,2),ttm(t,3)
            if a and b:
                z={"value":b["value"]-a["value"],"q2":a,"q3":b,"date":cutoff.isoformat(),"source_ref":a["source_ref"]+"; "+b["source_ref"],"scope":scope}
                ttm_data[t]=z
                for k in ("wics","ksic"):
                    g=group(t,k,scope)
                    if g[0]:pools[k,g][t]=z
        if missing(r,"op_revision_30d"):
            for label,fn,limit in (("half-year earnings acceleration",half_accel,40),("quarterly operating margin acceleration",margin_accel,5)):
                e=fn(t)
                if e and add(l["op_revision_30d"],10*score(e["value"],limit),e,label):
                    added["op_revision_30d"]+=1;counts[label]+=1;break
    for r in rows:
        t=r["ticker"];l=r["leading"]["detail"];scope=md.get(t,{}).get("scope")
        if missing(r,"industry_earnings_revision"):
            for kind in ("wics","ksic"):
                g=group(t,kind,scope);pool=pools[kind,g]
                if g[0] and len(pool)>=5:
                    v=median(x["value"] for x in pool.values())
                    e={"value":v,"date":cutoff.isoformat(),"scope":scope,"peer_tickers":sorted(pool),"peer_sources":{k:x["source_ref"] for k,x in pool.items()},"source_ref":"same industry TTM operating profit growth acceleration","basis":kind+" exact group"}
                    if add(l["industry_earnings_revision"],7*score(v,40),e,"industry TTM earnings acceleration"):added["industry_earnings_revision"]+=1
                    break
    # No parent-code proxy is admitted solely by classification; preserve unresolved evidence.
    prior_cond=read("followup/conditional.json")
    for t,z in prior_cond.items():
        for k in ("parent_price","parent_earnings"):
            if k in z:conditional[t][k]=z[k]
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
    # Use archived explicitly verified report metadata and dated KIS broker observations.
    reports=read("data/analyst_reports.json").get("reports",[])
    report_groups=defaultdict(list)
    for x in reports:
        if x.get("verification_method") and x.get("verified_at") and str(x.get("source_url","")).startswith("https://stock.naver.com/research/company/"):
            report_groups[x.get("ticker")].append(x)
    def price_on(t,day):
        z=call(t,day-timedelta(days=10),day,True)
        if not z:return None
        k=max(z);dd=d(k[:4]+"-"+k[4:6]+"-"+k[6:])
        return (k,z[k]) if dd and 0<=(day-dd).days<=7 else None
    for r in rows:
        t=r["ticker"];l=r["leading"]["detail"]
        if missing(r,"target_consensus_monthly_revision"):
            groups=defaultdict(lambda:defaultdict(set));sources=defaultdict(list)
            def put(b,day,v,src):
                if b and day and cutoff-timedelta(days=120)<=day<=cutoff and finite(v) and v>0:
                    groups[b][day].add(v);sources[b,day].append(src)
            for x in kis.get(t,{}).get("invest-opinion",{}).get("date_checked_candidates",[]):
                put(broker_key(x.get("broker")),d(x.get("report_date")),x.get("target_price_candidate"),"KIS dated report")
            for x in report_groups[t]:
                b=broker_key(x.get("broker"));day=d(x.get("published_at"));src=x["source_url"]
                put(b,day,x.get("target_price"),src)
                pd=d(x.get("previous_target_date") or x.get("previous_target_published_at"))
                if pd and day and pd<day:put(b,pd,x.get("previous_target_price"),src+" explicit previous dated target")
                elif finite(x.get("previous_target_price")) and day and day<=cutoff:counts["explicit_previous_date_unconfirmed"]+=1
            for window in (30,60,90):
                pairs=[]
                for b,ds in groups.items():
                    latest=[day for day in ds if 0<=(cutoff-day).days<=14]
                    old=[day for day in ds if abs((cutoff-timedelta(days=window)-day).days)<=14 and day<=cutoff]
                    if not latest or not old:continue
                    z=max(latest);a=min(old,key=lambda day:(abs((cutoff-timedelta(days=window)-day).days),-day.toordinal()))
                    gap=(z-a).days
                    if gap<max(16,window-14) or gap>window+14 or len(ds[a])!=1 or len(ds[z])!=1:continue
                    x,y=next(iter(ds[a])),next(iter(ds[z]))
                    pairs.append({"broker":b,"prior_date":a.isoformat(),"current_date":z.isoformat(),"prior_target":x,"current_target":y,"value":100*((y/x)**(30/gap)-1),"sources":sources[b,a]+sources[b,z]})
                if not pairs:continue
                start=min(d(x["prior_date"]) for x in pairs);end=max(d(x["current_date"]) for x in pairs)
                if no_action(t,start,end):
                    v=median(x["value"] for x in pairs);e={"value":v,"pairs":pairs,"window":window,"date":cutoff.isoformat(),"source_ref":"KIS/Naver dated same-broker targets; KIS share basis price check"}
                    if add(l["target_consensus_monthly_revision"],6*curve("target_revision_30d",v),e,"same broker target history "+str(window)+"d"):added["target_consensus_monthly_revision"]+=1;counts["target_window_"+str(window)]+=1
                    break
                conditional[t]["target_pairs"]=pairs
        if missing(r,"revision_price_gap"):
            z=ttm_data.get(t,{}).get("q3")
            h=filing(t,year,2)
            choices=[]
            if z:choices.append(("TTM",z["value"],date(year-1,9,30),date(year,9,30),z["source_ref"]))
            if h:
                v=sym(h["current"],h["previous"])
                if finite(v):choices.append(("half-year",v,date(year-1,6,30),date(year,6,30),"OpenDART receipt "+h["receipt"]))
            for label,g,a,b,src in choices:
                x,y=price_on(t,a),price_on(t,b)
                if not x or not y:continue
                pr=100*(y[1]/x[1]-1);v=g-pr
                e={"value":v,"profit_growth":g,"price_return":pr,"price_dates":[x[0],y[0]],"date":cutoff.isoformat(),"source_ref":src+"; KIS adjusted historical close","basis":"matched year-over-year fiscal endpoints, after public filing"}
                if add(l["revision_price_gap"],6*score(v,40),e,label+" realized profit vs price gap"):added["revision_price_gap"]+=1;counts["gap_"+label]+=1;break
        if missing(r,"industry_relative_return"):
            conditional[t]["official_index"]="requires verified issuer-to-KRX index mapping and 20-session index series; no broad market replacement"
    summarize_rows(rows);result={"universe":len(rows),"cutoff":cutoff.isoformat(),"before":before,"after":report(rows),"details":slots_report(rows),"added":dict(added),"counts":dict(counts),"conditional_counts":dict(Counter(k for v in conditional.values() for k in v)),"official_integrated":False,"note":"Approved final five candidate replay. Actual report dates and comparable periods required. Parent economic similarity and official index mapping unresolved; no prediction validation or production ranking."}
    write(OUT/"summary.json",result);write(OUT/"candidates.json",rows);write(OUT/"conditional.json",conditional)
    print("LEADING FINAL FIVE SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
