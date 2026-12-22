"""Naver first, KIS only for missing usable fields. No cross-provider proof.
Explicit wrong ticker or invalid numeric values are errors, absent optional metadata is not.
Source dates remain distinct from the market session; never fabricate history.
"""
from v33_fiscal_year import annual_year,forecast_years
import re
from datetime import date,datetime,timedelta
from collections import Counter
from leading_direct_financial import number
from leading_direct_outlook import profit_growth
from final_leading_model import finite

def page_identity_ok(code,ticker):
    if code is None or not str(code).strip():return True
    value=str(code).strip().upper()
    if re.fullmatch(r"A?\d{1,6}",value):return value.lstrip("A").zfill(6)==ticker
    if re.fullmatch(r"[0-9A-Z]{6}",value):return value==ticker
    return True  # unknown hidden-field format is not proof of wrong issuer

def preferred_date(value,cut):
    raw=str(value or "").strip()
    for fmt in ("%Y%m%d","%Y-%m-%d","%Y.%m.%d","%Y/%m/%d"):
        try:return datetime.strptime(raw,fmt).date().strftime("%Y%m%d")
        except ValueError:pass
    return cut.strftime("%Y%m%d")

def valid_value(item):
    return isinstance(item,dict) and finite(item.get("value"))

def fill_missing(destination,candidates):
    for key,item in candidates.items():
        if valid_value(item) and not valid_value(destination.get(key)):
            destination[key]=item

def source_value(value,ref,provider,stamp,**extra):
    return {"value":value,"source_ref":ref,"provider":provider,"date":stamp,**extra}

def mobile_forecast(raw,year):
    f=raw.get("financeInfo",raw) if isinstance(raw,dict) else {}
    if not isinstance(f,dict):return {}
    cols={}
    for item in f.get("trTitleList",[]):
        if not isinstance(item,dict):continue
        key=str(item.get("key") or "")
        digits=re.sub(r"\D","",key)
        if len(digits)!=6:continue
        flag=item.get("isConsensus")
        label=str(item.get("title") or "")
        forecast=flag in (True,"Y","true","1") or bool(re.search(r"\(E\)|추정|예상",label,re.I))
        actual=flag in (False,"N","false","0") or bool(re.search(r"\(A\)|실적|확정",label,re.I))
        if digits==f"{year-1}12" and not forecast:cols["actual"]=key
        if digits==f"{year}12" and forecast and not actual:cols["forecast"]=key
    if set(cols)!={"actual","forecast"}:return {}
    vals=set()
    for row in f.get("rowList",[]):
        if not isinstance(row,dict):continue
        label=re.sub(r"\s+","",str(row.get("title") or ""))
        if label not in ("영업이익","영업이익(손실)","영업손익"):continue
        data=row.get("columns",{})
        if not isinstance(data,dict):continue
        a,b=(number(data.get(cols[k])) for k in ("actual","forecast"))
        if finite(a) and finite(b):vals.add((a,b))
    if len(vals)!=1:return {}
    a,b=next(iter(vals))
    return {"value":profit_growth(a,b),"actual":a,"forecast":b,"period_end":f"{year}-12-31","basis":"Naver published annual operating-profit actual/forecast"}

def kis_forecast(raw,year):
    # Accept explicitly labelled rows and periods without DART reconciliation.
    # A genuinely ambiguous unlabeled estimate layout is not a numeric field.
    from leading_kis_estimate_schema import period,norm
    from leading_kis_outlook_probe import rows,numeric
    dates=[period(x.get("dt")) for x in rows(raw.get("output4"))]
    income=rows(raw.get("output2"))
    actual=[i for i,p in enumerate(dates) if p and p["year"]==year-1 and p["month"]==12 and p["kind"]!="forecast"]
    predicted=[i for i,p in enumerate(dates) if p and p["year"]==year and p["month"]==12 and p["kind"]=="forecast"]
    if len(actual)!=1 or len(predicted)!=1:return {}
    vals=set()
    for row in income:
        if norm(row.get("data1")) not in ("영업이익","영업이익(손실)","영업손익"):continue
        a,b=(numeric(row.get("data"+str(i+2))) for i in (actual[0],predicted[0]))
        if finite(a) and finite(b):vals.add((a,b))
    if len(vals)!=1:return {}
    a,b=next(iter(vals))
    return {"value":profit_growth(a,b),"actual":a,"forecast":b,"period_end":f"{year}-12-31","source_kind":"single_broker","basis":"KIS labelled annual research estimate; not consensus"}

def supplement_kis(records,targets,cut,counts,errors):
    import os,time,requests
    from collect import kis_access_token
    from leading_kis_outlook_probe import HOST,opinion_inventory,KST
    from leading_direct_outlook import broker_metrics
    key=os.getenv("KIS_APP_KEY","").strip();secret=os.getenv("KIS_APP_SECRET","").strip()
    if not key or not secret:
        errors["kis_credentials_unavailable"]+=1;return
    wanted=("rating","upside","target_revision","op_forecast_growth")
    needs=[r for r in targets if r["ticker"] in records and any(not valid_value(records[r["ticker"]]["base"].get(k)) for k in wanted)]
    if not needs:return
    try:token=kis_access_token(key,secret)
    except Exception as e:errors["kis_token_"+type(e).__name__]+=1;return
    session=requests.Session();headers={"authorization":"Bearer "+token,"appkey":key,"appsecret":secret,"custtype":"P"}
    stop=False
    def call(endpoint,tr,params):
        nonlocal stop
        if stop:return {}
        try:
            r=session.get(HOST+endpoint,headers=dict(headers,tr_id=tr),params=params,timeout=(5,20),allow_redirects=False)
            if r.status_code in (401,403,429):stop=True;errors["kis_http_"+str(r.status_code)]+=1;return {}
            r.raise_for_status();j=r.json()
            if str(j.get("rt_cd"))!="0":
                code=str(j.get("msg_cd") or "provider_error");errors["kis_"+code]+=1
                if code in ("EGW00201","EGW00123"):stop=True
                return {}
            counts["kis_"+endpoint+"_success"]+=1
            return j
        except (requests.RequestException,ValueError,TypeError,AttributeError) as e:
            errors["kis_"+type(e).__name__]+=1;return {}
        finally:time.sleep(1)
    stamp=cut.isoformat()
    for row in needs:
        if stop:break
        t=row["ticker"];dest=records[t]["base"]
        if any(not valid_value(dest.get(k)) for k in wanted[:3]):
            data=call("invest-opinion","FHKST663300C0",{"FID_COND_MRKT_DIV_CODE":"J","FID_COND_SCR_DIV_CODE":"16633","FID_INPUT_ISCD":t,"FID_INPUT_DATE_1":(cut-timedelta(days=90)).strftime("%Y%m%d"),"FID_INPUT_DATE_2":cut.strftime("%Y%m%d")})
            reports,_=opinion_inventory(data,cut-timedelta(days=90),cut)
            for k,e in broker_metrics(reports,cut,row.get("close")).items():
                if not valid_value(dest.get(k)) and valid_value(e):
                    dest[k]={**e,"source_ref":HOST+"invest-opinion","provider":"KIS","source_kind":"broker_consensus","date":stamp,"retrieved_at":datetime.now(KST).isoformat()}
                    counts["kis_gap|"+k]+=1
        if not valid_value(dest.get("op_forecast_growth")):
            data=call("estimate-perform","HHKST668300C0",{"SHT_CD":t})
            e=next((z for y in forecast_years(cut) if (z:=kis_forecast(data,y))),{})
            if e:
                dest["op_forecast_growth"]={**e,"source_ref":HOST+"estimate-perform","provider":"KIS","date":stamp,"retrieved_at":datetime.now(KST).isoformat()}
                counts["kis_gap|op_forecast_growth"]+=1

def annual_forecast(raw,year):
    # Fall back to equivalent fiscal labels; optional MAIN is not a gate.
    if not isinstance(raw,dict):return {}
    rows=raw.get("JsonData",raw.get("rows",[]))
    if not isinstance(rows,list):return {}
    values={}
    for r in rows:
        if not isinstance(r,dict):continue
        label=str(r.get("YYMM") or r.get("period") or "")
        m=re.fullmatch(r"\s*(20\d{2})[./-]?12\s*(?:\(?\s*([AEae]|실적|확정|추정|예상)\s*\)?)?\s*",label)
        if not m:continue
        y,kind=int(m[1]),m[2]
        if y==year-1 and kind in ("E","e","추정","예상"):continue
        if y==year and kind not in ("E","e","추정","예상"):continue
        if y not in (year-1,year):continue
        v=number(r.get("OP",r.get("영업이익")))
        if finite(v):values.setdefault(y,set()).add(v)
    if any(len(values.get(y,()))!=1 for y in (year-1,year)):return {}
    a,b=(next(iter(values[y])) for y in (year-1,year))
    return {"value":profit_growth(a,b),"actual":a,"forecast":b,"period_end":f"{year}-12-31","basis":"Naver annual operating-profit actual and estimate"}

def chart_revision(raw,cut,net=False):
    # Keep the existing 30-day comparison formula and observation-age rule.
    # Header metadata may be absent or differently formatted, but a fiscal
    # period and real dated values must be identifiable.
    if not isinstance(raw,dict):return {}
    chart=raw.get("chartData")
    if not isinstance(chart,dict):return {}
    key="CNS_FY1"
    labels=[]
    for container in (raw.get("chartHeader",[]),chart.get("data_yymm",[])):
        if isinstance(container,dict):container=[container]
        if isinstance(container,list):
            labels.extend(str(r[key]) for r in container if isinstance(r,dict) and r.get(key) not in (None,""))
    parsed=[]
    for label in labels:
        m=re.search(r"(20\d{2})",label)
        if m:parsed.append(int(m[1]))
    if not parsed or len(set(parsed))!=1 or parsed[0] not in forecast_years(cut):return {}
    ds,vs=chart.get("TRD_DT"),chart.get(key)
    if not isinstance(ds,list) or not isinstance(vs,list) or len(ds)!=len(vs):return {}
    from leading_naver_consensus_expand import parse_day
    hist={}
    for d,v in zip(ds,vs):
        day=parse_day(d)
        if day is None:
            try:day=datetime.strptime(str(d),"%Y%m%d").date()
            except ValueError:continue
        value=number(v)
        if day<=cut and finite(value):hist.setdefault(day,set()).add(value)
    def snap(end):
        days=[d for d,values in hist.items() if 0<=(end-d).days<=7 and len(values)==1]
        if not days:return None
        d=max(days);return d,next(iter(hist[d]))
    prior=cut-timedelta(days=30);a,b=snap(prior),snap(cut)
    if not a or not b or b[0]<=prior:return {}
    x,y=a[1],b[1];den=abs(x)+abs(y)
    v=profit_growth(x,y) if net else 200*(y-x)/den if den else 0.
    return {"value":v,"prior":x,"current":y,"prior_date":a[0].isoformat(),"current_date":b[0].isoformat(),"prior_cutoff":prior.isoformat(),"period_end":f"{parsed[0]}-12-31","basis":"Naver dated net-income consensus" if net else "Naver dated operating-profit consensus","source_kind":"broker_consensus"}
