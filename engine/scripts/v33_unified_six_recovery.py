"""Six remaining priority lanes on the completed Dec-1 B diagnostic.
Direct values stay intact. Published DART quarterly alternatives are NOT
broker forecasts. Market prices use exact dates or documented fiscal endpoints.
No production deployment and no old candidate points copied.
"""
from v33_fiscal_year import annual_year,forecast_years
import os,io,zipfile,time,json,calendar
from pathlib import Path
from datetime import date,datetime,timedelta
from collections import Counter,defaultdict
from statistics import mean,median
import requests
from bs4 import BeautifulSoup
from collect import DART_KEY,download_corp_map,kis_access_token
from final_leading_model import finite,percentile
from fundamental_candidate import select,number,profit_change,derive
from metric_quality import account_check
from leading_fundamental_inputs import receipt_day
from leading_direct_source_final import ev_ebitda
from leading_final_eight_regulatory import table_values
from leading_approved_classification_v4_rules import HOLDING_SECURITIES
from fisis_holding_auto import parse as holding_parse
from leading_market_inputs import HOST,session_rows
from leading_naver_ajax_contract import KST
from v33_official_score_contract import aggregate,combine,FAMILIES,rank_and_grade
from v33_unified_sources import read,write
from v33_unified_base_recovery import annual_valid,hierarchy
OUT=Path("audit-unified-six")
CODES={1:"11013",2:"11012",3:"11014",4:"11011"}
LEAD=("op_revision_30d","forecast_persistence","revision_price_gap","earnings_surprise")
def end(y,q):return date(y,q*3,calendar.monthrange(y,q*3)[1])
def frac(v,limit):return max(0,min(1,.5+v/(2*limit)))
def signature(xs):return all(xs) and len({(x["scope"],x["account"],x["currency"]) for x in xs})==1
def valid_filing(raw,corp,scope,y,q,cut):
    if not isinstance(raw,list) or not raw or not corp or scope not in ("CFS","OFS"):return False
    refs={str(x.get("rcept_no") or "") for x in raw}
    if len(refs)!=1:return False
    d=receipt_day(next(iter(refs)))
    return bool(d and end(y,q)<=d<=cut and all(str(x.get("corp_code") or "")==corp and str(x.get("bsns_year"))==str(y) and str(x.get("reprt_code"))==CODES[q] and x.get("fs_div") in (None,"",scope) for x in raw))
def op_row(raw,scope,q):
    a=select(raw,"op")
    if not account_check([a]):return None
    return {"op":number(a,"thstrm_amount"),"op_prev":number(a,"frmtrm_amount" if q==4 else "frmtrm_q_amount"),"current":number(a,"thstrm_amount" if q in (1,4) else "thstrm_add_amount"),"previous":number(a,"frmtrm_amount" if q==4 else "frmtrm_q_amount" if q==1 else "frmtrm_add_amount"),"scope":scope,"account":a["account_id"].replace("ifrs-full_","").replace("ifrs_",""),"currency":a["currency"],"receipt":str(a["rcept_no"]),"available_on":receipt_day(str(a["rcept_no"])).isoformat()}
def ttm(a,b,c):
    if not signature((a,b,c)) or not all(finite(x[k]) for x in (a,b,c) for k in ("current","previous")) or b["previous"]!=c["current"]:return None
    x=a["current"]+b["current"]-b["previous"];y=a["previous"]+c["current"]-c["previous"]
    v=profit_change(x,y)
    return {"value":v,"current":x,"previous":y,"filings":[a,b,c],"scope":a["scope"]} if finite(v) else None
def main():
    mode=os.getenv("QSTONE_SIX_LANE","all")
    assert mode in ("all","quarterly","price","valuation","regulatory")
    prior=read("base/summary.json");stamp=prior["asof"];cut=date.fromisoformat(stamp);year=annual_year(cut)+1
    rows=read("base/records.json");by={r["ticker"]:r for r in rows};ids=set(by)
    assert 1<=len(ids)==len(rows)<=300 and len({r["corp_code"] for r in rows})==len(rows)
    md={r["ticker"]:r for r in read("audit-fresh-dart/records.json")}
    obs=read("observations/observations.json");oldpeers={r["ticker"]:r for r in obs.get("comparison_peers",[])}
    wics={r["ticker"]:r for r in read("wics/raw_records.json")}
    market={r["ticker"]:r for r in read("audit-fresh-evaluation/raw_market_all.json")}
    assert read("audit-fresh-evaluation/summary.json")["asof"]==stamp
    counts=Counter();errors=Counter();new=defaultdict(dict);raw_cache={};dart_stop=False
    s=requests.Session();retrieved=datetime.now(KST).isoformat()
    def missing(t,f,k):
        z=by[t][f]["detail"].get(k)
        return z is not None and (not finite(z.get("points")) or z.get("policy_zero"))
    def add(t,f,k,e,q,method):
        if not missing(t,f,k) or not finite(e.get("value")) or not finite(q) or not 0<=q<=1 or not e.get("source_ref"):return
        z=by[t][f]["detail"][k]
        z.update(points=round(z["weight"]*q,6),policy_zero=False,policy_points=None,status="raw-source alternative diagnostic",source_ref=e["source_ref"],evidence={**e,"source_cutoff":stamp,"retrieved_at":datetime.now(KST).isoformat()},alternative_metric=method)
        counts[f+"|"+k]+=1;new[t][f+"|"+k]={"evidence":z["evidence"],"fraction":q,"method":method}
        checkpoint=OUT/"partial_evidence.json"
        tmp=checkpoint.with_suffix(".tmp");write(tmp,dict(new));tmp.replace(checkpoint)
    def evidence(v,filings,basis,**kw):
        refs=sorted({x["receipt"] for x in filings});pub=max(x["available_on"] for x in filings)
        return {"value":v,"source_ref":"OpenDART receipts "+" ".join(refs),"available_on":pub,"basis":basis,"filings":filings,**kw}
    def fetch_raw(t,corp,scope,y,q):
        nonlocal dart_stop
        key=(t,corp,scope,y,q)
        if key in raw_cache:return raw_cache[key]
        raw_cache[key]=None
        if not corp or scope not in ("CFS","OFS"):return None
        p=Path("audit-fresh-dart/raw")/(t+".json")
        if t in ids and q==4 and y==year-1 and p.exists():
            raw=read(p)
            if valid_filing(raw,corp,scope,y,q,cut):raw_cache[key]=raw;return raw
        filename=f"{t}-{y}-{q}-{scope}.json"
        for folder in (OUT/"dart_raw",Path("resume/dart_raw"),Path("quarterly/dart_raw")):
            p=folder/filename
            if p.exists():
                raw=read(p)
                if valid_filing(raw,corp,scope,y,q,cut):
                    raw_cache[key]=raw;counts["resumed_dart_raw"]+=1;return raw
        if dart_stop or not DART_KEY or counts["dart_requests"]>=650:return None
        try:
            h=s.get("https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",params={"crtfc_key":DART_KEY,"corp_code":corp,"bsns_year":y,"reprt_code":CODES[q],"fs_div":scope},timeout=(5,20),allow_redirects=False)
            counts["dart_requests"]+=1
            if h.status_code in (401,403,429):dart_stop=True;errors["dart_http_"+str(h.status_code)]+=1;return None
            h.raise_for_status();j=h.json();status=str(j.get("status"));counts["dart_status_"+status]+=1
            if status in ("010","011","012","020"):dart_stop=True;return None
            raw=j.get("list")
            if status=="000" and valid_filing(raw,corp,scope,y,q,cut):
                raw_cache[key]=raw;write(OUT/"dart_raw"/f"{t}-{y}-{q}-{scope}.json",raw);return raw
        except (requests.RequestException,ValueError,TypeError,KeyError) as e:errors["dart_"+type(e).__name__]+=1
        finally:time.sleep(.3)
        return None
    def load(t,y,q):
        d=md.get(t,{});scope=d.get("scope");corp=d.get("corp_code")
        if t not in ids or corp!=by[t]["corp_code"]:return None
        raw=fetch_raw(t,corp,scope,y,q)
        return op_row(raw,scope,q) if raw else None
    # Lanes 1,2,4: approved quarterly realized alternatives. Fill only missing
    # targets, plus comparable peers needed for the growth-acceleration pool.
    needs={t for t in ids if any(missing(t,"leading",k) for k in LEAD)}
    def group(t):
        return (wics.get(t,{}).get("wics",{}).get("code"),by[t]["financial_model"],md[t].get("scope"))
    groups={group(t) for t in needs if missing(t,"leading","op_revision_30d") and group(t)[0]}
    selected=sorted(needs)+sorted(t for t in ids-needs if group(t) in groups)
    qr={};pools=defaultdict(dict);ttms={};price_needs={}
    for i,t in enumerate(selected if mode in ("all","quarterly") else [],1):
        a,b=load(t,year,2),load(t,year,3)
        if signature((a,b)):
            g2,g3=profit_change(a["op"],a["op_prev"]),profit_change(b["op"],b["op_prev"])
            if finite(g2) and finite(g3):
                e=evidence(g3-g2,[a,b],"quarterly standalone operating-profit YoY growth acceleration",q2_growth=g2,q3_growth=g3,period_end=end(year,3).isoformat(),scope=b["scope"])
                qr[t]=e
                if group(t)[0]:pools[group(t)][t]=e["value"]
                if missing(t,"leading","revision_price_gap"):price_needs[t]=[("quarterly realized earnings",g3,end(year-1,3),end(year,3),e)]
                if missing(t,"leading","forecast_persistence") or missing(t,"leading","earnings_surprise"):
                    c=load(t,year,1)
                    if signature((c,a,b)):
                        g1=profit_change(c["op"],c["op_prev"])
                        if finite(g1):
                            v=100*sum(1 if x>0 else .5 if x==0 else 0 for x in (g2-g1,g3-g2))/2
                            add(t,"leading","forecast_persistence",evidence(v,[c,a,b],"quarterly realized improvement persistence, not broker breadth",growths=[g1,g2,g3]),v/100,"quarterly realized improvement persistence")
                            vals=[x[k] for x in (c,a,b) for k in ("op","op_prev")]
                            if all(finite(x) for x in vals):
                                exp=b["op_prev"]+((c["op"]-c["op_prev"])+(a["op"]-a["op_prev"]))/2
                                v=profit_change(b["op"],exp)
                                if finite(v):add(t,"leading","earnings_surprise",evidence(v,[c,a,b],"actual vs prior realized trend, not analyst surprise",benchmark=exp,actual=b["op"]),frac(v,40),"quarterly realized trend deviation")
        if t in needs and any(missing(t,"leading",k) for k in LEAD):
            annual=load(t,year-1,4)
            ta=ttm(annual,a,load(t,year-1,2)) if annual and a else None
            tb=ttm(annual,b,load(t,year-1,3)) if annual and b else None
            if ta and tb:ttms[t]=(ta,tb)
            if tb and missing(t,"leading","revision_price_gap"):
                price_needs.setdefault(t,[]).append(("TTM realized earnings",tb["value"],end(year-1,3),end(year,3),evidence(tb["value"],tb["filings"],"same September TTM actual growth")))
            if a and missing(t,"leading","revision_price_gap") and all(finite(a[k]) for k in ("current","previous")):
                v=profit_change(a["current"],a["previous"])
                if finite(v):price_needs.setdefault(t,[]).append(("half-year realized earnings",v,end(year-1,2),end(year,2),evidence(v,[a],"same half-year actual growth")))
        if i%25==0:print("SIX QUARTERLY PROGRESS",i,len(selected),dict(counts),flush=True)
    for t in sorted(needs if mode in ("all","quarterly") else []):
        e=qr.get(t);pool=pools[group(t)]
        if e and len(pool)>=3:
            q=percentile(e["value"],list(pool.values()),False,3)
            if q is not None:add(t,"leading","op_revision_30d",{**e,"peer_values":pool,"peer_count":len(pool)},q,"quarterly operating profit growth acceleration")
        if t in ttms:
            a,b=ttms[t];refs=a["filings"]+b["filings"];v=b["value"]-a["value"]
            add(t,"leading","op_revision_30d",evidence(v,refs,"TTM realized operating profit acceleration",ttm_q2=a,ttm_q3=b),frac(v,40),"TTM operating profit growth acceleration")
            if missing(t,"leading","forecast_persistence"):
                c=ttm(load(t,year-1,4),load(t,year,1),load(t,year-1,1))
                if c:
                    p=100*sum(1 if z>0 else .5 if z==0 else 0 for z in (a["value"]-c["value"],b["value"]-a["value"]))/2
                    add(t,"leading","forecast_persistence",evidence(p,refs+c["filings"],"TTM realized improvement persistence",ttm_q1=c,ttm_q2=a,ttm_q3=b),p/100,"TTM realized improvement persistence")
            exp=b["previous"]+a["current"]-a["previous"];v=profit_change(b["current"],exp)
            if finite(v):add(t,"leading","earnings_surprise",evidence(v,refs,"actual TTM vs prior TTM trend, not analyst surprise",benchmark=exp,actual=b["current"]),frac(v,40),"seasonal TTM realized trend deviation")
        if missing(t,"leading","op_revision_30d"):
            a,b=load(t,year,2),load(t,year-1,2)
            if signature((a,b)) and a["previous"]==b["current"]:
                x,y=profit_change(a["current"],a["previous"]),profit_change(b["current"],b["previous"])
                if finite(x) and finite(y):add(t,"leading","op_revision_30d",evidence(x-y,[a,b],"same half-year earnings growth acceleration"),frac(x-y,40),"half-year earnings acceleration")
    if mode=="quarterly":
        write(OUT/"price_needs.json",{t:[[label,g,a.isoformat(),b.isoformat(),e] for label,g,a,b,e in choices] for t,choices in price_needs.items()})
    if mode=="price":
        price_needs={t:[(label,g,date.fromisoformat(a),date.fromisoformat(b),e) for label,g,a,b,e in choices] for t,choices in read("quarterly/price_needs.json").items()}
    # Lane 3: exact fiscal year-over-year adjusted closes, no provider
    # price crosscheck. Do not substitute latest stock return for old fiscal window.
    key=os.getenv("KIS_APP_KEY","").strip();secret=os.getenv("KIS_APP_SECRET","").strip();headers=None;ks_stop=False;pcache={}
    def price_on(t,d):
        nonlocal headers,ks_stop
        sig=(t,d)
        if sig in pcache:return pcache[sig]
        pcache[sig]=None
        a=(d-timedelta(days=10)).strftime("%Y%m%d");b=d.strftime("%Y%m%d")
        for folder in (OUT/"price_raw",Path("resume/price_raw")):
            p=folder/f"{t}-{b}.json"
            if not p.exists():continue
            z=read(p)
            if z.get("request_end")!=b or z.get("adjusted") is not True:continue
            raw=z.get("rows") or [];days={str(x.get("stck_bsop_date")) for x in raw if a<=str(x.get("stck_bsop_date"))<=b}
            vals=session_rows(raw,("stck_clpr",),days)
            if vals:
                k=max(vals);v=vals[k][0];dt=date(int(k[:4]),int(k[4:6]),int(k[6:]))
                if 0<=(d-dt).days<=7 and finite(v) and v>0:
                    counts["resumed_price_raw"]+=1;pcache[sig]={"session":dt.isoformat(),"close":v,"fiscal_end":d.isoformat()};return pcache[sig]
        if ks_stop or not key or not secret:return None
        try:
            if headers is None:
                token=kis_access_token(key,secret);headers={"authorization":"Bearer "+token,"appkey":key,"appsecret":secret,"custtype":"P","tr_id":"FHKST03010100"}
            h=s.get(HOST+"inquire-daily-itemchartprice",headers=headers,params={"FID_COND_MRKT_DIV_CODE":"J","FID_INPUT_ISCD":t,"FID_INPUT_DATE_1":a,"FID_INPUT_DATE_2":b,"FID_PERIOD_DIV_CODE":"D","FID_ORG_ADJ_PRC":"0"},timeout=(5,20),allow_redirects=False);counts["kis_price_requests"]+=1
            if h.status_code in (401,403,429):ks_stop=True;return None
            h.raise_for_status();j=h.json()
            if str(j.get("rt_cd"))!="0":
                if j.get("msg_cd") in ("EGW00201","EGW00123"):ks_stop=True
                errors["kis_"+str(j.get("msg_cd") or "provider")]+=1;return None
            raw=j.get("output2") or []
            days={str(x.get("stck_bsop_date")) for x in raw if a<=str(x.get("stck_bsop_date"))<=b}
            z=session_rows(raw,("stck_clpr",),days)
            if not z:return None
            k=max(z);v=z[k][0];day=date(int(k[:4]),int(k[4:6]),int(k[6:]))
            if 0<=(d-day).days<=7 and finite(v) and v>0:
                pcache[sig]={"session":day.isoformat(),"close":v,"fiscal_end":d.isoformat()}
                write(OUT/"price_raw"/f"{t}-{b}.json",{"request_end":b,"adjusted":True,"rows":raw,"retrieved_at":datetime.now(KST).isoformat()})
                return pcache[sig]
        except (requests.RequestException,ValueError,TypeError,RuntimeError,KeyError) as e:
            errors["kis_"+type(e).__name__]+=1
            if headers is None:ks_stop=True
        finally:time.sleep(.7)
        return None
    for t,choices in (price_needs.items() if mode in ("all","price") else []):
        for label,g,a,b,e in choices:
            if not missing(t,"leading","revision_price_gap"):break
            x,y=price_on(t,a),price_on(t,b)
            if not x or not y:continue
            pr=100*(y["close"]/x["close"]-1);v=g-pr
            add(t,"leading","revision_price_gap",{**e,"value":v,"profit_growth":g,"price_return":pr,"adjusted_prices":[x,y],"source_ref":e["source_ref"]+"; KIS FHKST03010100 adjusted fiscal closes","basis":"realized profit growth minus matched fiscal-year adjusted return; not consensus gap"},frac(v,40),label+" vs matched price gap")
    if mode in ("all","valuation"):
        # Lane 5: expand same-period annual valuation peers. No Dec-2 current
        # quote inserted into Dec-1 market snapshot. Separate metric/model/scope.
        vp=defaultdict(dict);vv={};peer_groups={};need=set()
        def keys(t,model,scope,code,w):
            g=[]
            if code:g.append(("exact",str(code),model,scope))
            if w:g.append(("wics",w,model,scope))
            if model in (None,"operating_holding") and str(code).isdigit() and len(str(code))>=2:g.append(("parent",str(code)[:2],model,scope))
            if model not in (None,"operating_holding","reit","investment_holding","financial_unclassified"):g.append(("financial_model",model,scope))
            return g
        def collect_value(t,model,scope,code,w,corp,raw):
            if not raw or not annual_valid(raw,corp,scope,year-1,cut):return
            cap=market.get(t,{}).get("market_cap")
            if not finite(cap) or cap<=0 or model in ("reit","investment_holding","financial_unclassified"):return
            gs=keys(t,model,scope,code,w);z=derive(raw,year-1,scope,cap,model);val={}
            for k in ("per","pbr","psr"):
                e=z.get(k,{})
                if finite(e.get("value")) and e["value"]>0:val[k]=e
            if model in (None,"operating_holding"):
                e=ev_ebitda(raw,cap,scope)
                if e:val["ev_ebitda"]=e
            ref=str(raw[0]["rcept_no"])
            vv[t]={k:{**e,"source_ref":"OpenDART receipt "+ref+" + KRX same-session market cap","receipt":ref,"scope":scope,"market_date":stamp,"available_on":stamp,"basis":"annual "+k,"market_cap":cap} for k,e in val.items()};peer_groups[t]=gs
            for k,e in vv[t].items():
                for g in gs:vp[k,g][t]=e["value"]
        for t in sorted(ids):
            d=md[t];m=by[t]["financial_model"];code=by[t].get("industry_code");w=wics.get(t,{}).get("wics",{}).get("code");scope=d.get("scope");corp=d.get("corp_code")
            if missing(t,"base","earnings_value") or missing(t,"base","book_value"):need.update(keys(t,m,scope,code,w))
            p=Path("audit-fresh-dart/raw")/(t+".json")
            if p.exists() and corp==by[t]["corp_code"]:collect_value(t,m,scope,code,w,corp,read(p))
        # Additional listed peers with known prior model and verified current
        # ticker/name plus legal DART corporation identity. Cap online requests.
        cmap={}
        if DART_KEY and not dart_stop:
            try:cmap=download_corp_map()
            except Exception as e:errors["peer_corp_map_"+type(e).__name__]+=1
        archive=Path("reuse-peers/audit-wider-peers");pm={r["ticker"]:r for r in read(archive/"peers.json")}
        for t in sorted(set(oldpeers)|set(wics)):
            if t in ids or t not in market:continue
            r=oldpeers.get(t) or wics[t];m=r.get("financial_model");code=r.get("industry_code");w=wics.get(t,{}).get("wics",{}).get("code")
            if not r.get("peer_only") or "financial_model" not in r or r.get("excluded") or not r.get("name") or r["name"]!=market[t].get("name"):continue
            if m in ("financial_unclassified","reit","investment_holding"):continue
            corp=cmap.get(t);meta=pm.get(t,{});scope=meta.get("scope") or "CFS"
            if not corp or corp in {by[x]["corp_code"] for x in ids} or not any(g in need for g in keys(t,m,scope,code,w)):continue
            p=archive/"source-rows"/(t+".json");raw=read(p) if p.exists() else None
            if not annual_valid(raw,corp,scope,year-1,cut):
                if counts["valuation_peer_online"]>=180:continue
                counts["valuation_peer_online"]+=1;raw=fetch_raw(t,corp,scope,year-1,4)
            if raw and annual_valid(raw,corp,scope,year-1,cut):
                collect_value(t,m,scope,code,w,corp,raw);counts["valuation_peer_valid"]+=1
        for t in sorted(ids):
            val=vv.get(t,{})
            for slot,k in (("earnings_value",hierarchy(val)),("book_value","pbr")):
                if not missing(t,"base",slot) or not k or k not in val:continue
                e=val[k]
                for g in peer_groups[t]:
                    pool=vp[k,g];q=percentile(e["value"],list(pool.values()),True,3)
                    if q is not None:
                        add(t,"base",slot,{**e,"peer_group":g,"peer_values":pool,"peer_count":len(pool)},q,k+" same-basis expanded peers");break
    if mode in ("all","regulatory"):
        # Lane 6: restore bank-group FISIS source tables. Same group only, never
        # mix direct banks and holdings or borrow a subsidiary metric.
        h=read("data/fisis_holding_snapshot_202512.json");hg=defaultdict(dict);conf=set()
        if h.get("source_run")==45628809838 and h.get("period")=="2025-12":
            for r in h.get("records",[]):
                z=holding_parse(r,"2025-12")
                if not z:continue
                t,k,v=z
                if t in hg[k] and hg[k][t]!=v:conf.add((k,t))
                hg[k][t]=v
            for k,t in conf:hg[k].pop(t,None)
            for t in ids:
                if by[t]["financial_model"]!="bank_group":continue
                for slot,options in (("cet1_pct",(("SL026","C"),("SL008","C2"))),("npl_pct",(("SL009","B1"),))):
                    if not missing(t,"base",slot):continue
                    for k in options:
                        pool=hg[k]
                        if t not in pool:continue
                        q=percentile(pool[t],list(pool.values()),slot=="npl_pct",3)
                        if q is not None:
                            add(t,"base",slot,{"value":pool[t],"peer_values":pool,"period":"2025-12","source_ref":"FISIS group annual table "+":".join(k)+" source run 45628809838","basis":"consolidated bank holding group only","source_archive_run":45628809838},q,"bank group exact FISIS "+":".join(k));break
        # DART explicit annual regulatory tables. Use actual current filing IDs,
        # gather separate direct/holding pools. A two-member group stays missing.
        docs=defaultdict(dict);doc_values={};docstop=False
        specialists=[t for t in sorted(ids) if by[t]["financial_model"] in ("securities","bank_group","direct_bank")]
        for t in specialists:
            if docstop or dart_stop or not DART_KEY:break
            d=md[t];ref=d.get("receipt");pub=receipt_day(ref or "");scope=d.get("scope")
            if d.get("corp_code")!=by[t]["corp_code"] or not pub or not date(year-1,12,31)<=pub<=cut or scope not in ("CFS","OFS"):continue
            try:
                h=s.get("https://opendart.fss.or.kr/api/document.xml",params={"crtfc_key":DART_KEY,"rcept_no":ref},timeout=(8,45),allow_redirects=False);counts["dart_document_requests"]+=1
                if h.status_code in (401,403,429):docstop=True;continue
                h.raise_for_status()
                if not h.content.startswith(b"PK") or len(h.content)>35000000:continue
                with zipfile.ZipFile(io.BytesIO(h.content)) as z:
                    f=next((x for x in z.infolist() if Path(x.filename).stem==ref and x.filename.lower().endswith(".xml") and x.file_size<=80000000),None)
                    if not f:continue
                    val=table_values(BeautifulSoup(z.read(f),"html.parser"),year-1,t in HOLDING_SECURITIES)
                m=by[t]["financial_model"]
                for k,e in val.items():
                    if m=="securities" and k=="nim_pct" or m!="securities" and k!="nim_pct":continue
                    g=(k,m,"holding" if t in HOLDING_SECURITIES else "direct",scope);docs[g][t]=e["value"]
                    doc_values[t,k]=(g,{**e,"receipt":ref,"available_on":pub.isoformat(),"source_ref":"OpenDART annual main report "+ref,"scope":scope})
            except (requests.RequestException,ValueError,RuntimeError,KeyError,zipfile.BadZipFile,MemoryError) as e:errors["document_"+type(e).__name__]+=1
            finally:time.sleep(.35)
        for (t,k),(g,e) in doc_values.items():
            slot={"group_capital":"ncr_pct","double_leverage":"regulatory_leverage_pct","nim_pct":"net_interest_assets_pct"}.get(k,k)
            pool=docs[g];q=percentile(e["value"],list(pool.values()),k in ("double_leverage","regulatory_leverage_pct"),3)
            if q is not None:add(t,"base",slot,{**e,"peer_group":g,"peer_values":pool,"peer_count":len(pool)},q,k+" explicit annual DART")
    # Final integrated diagnostic and per-slot changes. Six lanes attempted,
    # remaining unavailable source values explicitly stay missing.
    for r in rows:
        r["base"]=aggregate(r["base"]["detail"]);r["leading"]=aggregate(r["leading"]["detail"]);r["combined"]=combine(r["base"],r["leading"])
    slots=defaultdict(Counter)
    for r in rows:
        for f in ("base","leading"):
            for k,z in r[f]["detail"].items():
                c=slots[f+"|"+k];c["total"]+=1;c["actual"]+=int(finite(z["points"]));c["policy_zero"]+=int(z["policy_zero"])
    actual={f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES}
    policy={f:mean(r[f]["policy_coverage"] for r in rows) for f in FAMILIES}
    assert all(actual[f]+1e-8>=prior["actual_coverage"][f] for f in FAMILIES)
    six=["leading|op_revision_30d","leading|forecast_persistence","leading|revision_price_gap","leading|earnings_surprise","base|earnings_value","base|book_value","base|cet1_pct","base|npl_pct","base|ncr_pct","base|regulatory_leverage_pct","base|net_interest_assets_pct"]
    result={"asof":stamp,"universe":len(rows),"before":prior["actual_coverage"],"actual_coverage":actual,"policy_coverage":policy,"actual_complete":{f:len(rank_and_grade(rows,f)) for f in FAMILIES},"counts":dict(counts),"errors":dict(errors),"dart_stopped":dart_stop,"kis_stopped":ks_stop,"priority_slots":{k:{"before":prior["slots"][k],"after":slots[k]} for k in six},"official_ranking":False,"official_rank_count":0,"blocking":["archived score parity, exact fallback precedence and publication timing audit","remaining base outlook/TTM and other missing source gaps","prospective performance operational integration"],"note":"No weight or score contract changes. Distinct realized proxies labeled; no frozen points copied. No official recommendation."}
    result["lane"]=mode;result["base_archive_run"]=os.getenv("GITHUB_RUN_ID") or 46834845468;result["resume_archive_run"]=46849261817
    write(OUT/"new_evidence.json",dict(new));write(OUT/"records.json",rows);write(OUT/"summary.json",result);write(OUT/"quarterly_values.json",qr)
    if mode in ("all","valuation"):write(OUT/"valuation_values.json",vv)
    print("B SIX RECOVERY SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
