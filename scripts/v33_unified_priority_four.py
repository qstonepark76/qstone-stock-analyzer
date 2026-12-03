"""Approved four missing leading slots; no production promotion.
Reuse same-day KIS momentum and archived forecast values. Only collect
missing trading-value history, adjusted endpoints, sparse peers and reports.
"""
import os,re,time
from datetime import date,datetime,timedelta
from collections import Counter,defaultdict
from statistics import mean,median
from pathlib import Path
import requests
from bs4 import BeautifulSoup
from collect import get_krx_day,get_krx_kospi_day,normalize,txt,kis_access_token
from final_leading_model import finite,curve
from forecast_score_policy import forecast_fraction
from leading_market_inputs import HOST as KIS_HOST,session_rows
from leading_kis_outlook_probe import opinion_inventory
from leading_naver_ajax_contract import HOST,KST,embedded
from leading_naver_direct_ajax_probe import defaults
from leading_final_two_recovery import direction
from leading_final_eight_outlook import profit_direction
from outlook_candidate import broker_key,RATINGS
from verify_broker_reports import normalize_rating
from v33_unified_sources import read,write
OUT=Path("audit-unified-four")
KEYS=("turnover_growth","industry_relative_return","revision_price_gap","target_consensus_monthly_revision")
def day(s):
    try:return date.fromisoformat(str(s)[:10])
    except (TypeError,ValueError):return None
def ds(d):return d.strftime("%Y%m%d")
def turnover(values):
    if len(values)!=25 or not all(finite(v) and v>=0 for v in values) or mean(values[:20])<=0:return None
    return 100*(mean(values[-5:])/mean(values[:20])-1)
def matched_gap(rev,prices,cut):
    a,b=day(rev.get("prior_date")),day(rev.get("current_date"))
    v=rev.get("value")
    if not a or not b or not a<b<=cut or not finite(v):return None
    x,y=prices.get(ds(a)),prices.get(ds(b))
    if not all(finite(z) and z>0 for z in (x,y)):return None
    pr=100*(y/x-1)
    return {"value":v-pr,"revision_pct":v,"price_return_pct":pr,"prior_date":a.isoformat(),"current_date":b.isoformat(),"forecast_source":rev["source_ref"],"source_ref":rev["source_ref"]+"; KIS FHKST03010100 adjusted closes","basis":"same actual dated forecast observations and KIS adjusted closing prices, exact endpoints"}
def monthly(soup,cut):
    # Published monthly series has its own observation date, not a synthetic
    # Dec 1 daily quote. Preserve the two actual chart dates and raw values.
    for c in embedded(soup):
        raw=c["series"].get("target_price",[])
        h=defaultdict(set)
        for x in raw:
            d=day(x["date"]);v=x["value"]
            if d and d<=cut and finite(v) and v>0:h[d].add(v)
        good=sorted(d for d,vs in h.items() if len(vs)==1)
        if len(good)<2:continue
        b=good[-1]
        if (cut-b).days>7:continue
        a=good[-2]
        if not 20<=(b-a).days<=45:continue
        x,y=next(iter(h[a])),next(iter(h[b]))
        return {"value":100*(y/x-1),"prior_date":a.isoformat(),"current_date":b.isoformat(),"prior_target":x,"current_target":y,"basis":"published monthly consensus target; actual chart observation dates retained"}
    return None
def pairs_for(rows,cut):
    g=defaultdict(lambda:defaultdict(set))
    for x in rows:
        b=broker_key(x.get("broker"));d=day(x.get("report_date"));v=x.get("target_price_candidate")
        if b and d and 0<=(cut-d).days<=120 and finite(v) and v>0:g[b][d].add(v)
    for window in (30,60,90):
        pairs=[]
        for b,vals in g.items():
            latest=[d for d in vals if 0<=(cut-d).days<=14]
            old=[d for d in vals if abs((cut-timedelta(days=window)-d).days)<=14]
            if not latest or not old:continue
            z=max(latest);a=min(old,key=lambda d:(abs((cut-timedelta(days=window)-d).days),-d.toordinal()))
            gap=(z-a).days
            if not max(16,window-14)<=gap<=window+14 or len(vals[a])!=1 or len(vals[z])!=1:continue
            x,y=next(iter(vals[a])),next(iter(vals[z]))
            pairs.append({"broker":b,"prior_date":a.isoformat(),"current_date":z.isoformat(),"prior_target":x,"current_target":y,"value":100*((y/x)**(30/gap)-1)})
        if pairs:yield window,pairs
def rating_pairs(rows,cut):
    g=defaultdict(lambda:defaultdict(set))
    for x in rows:
        b=broker_key(x.get("broker"));d=day(x.get("report_date"));v=RATINGS.get(normalize_rating({"source_opinion_text":x.get("opinion")}))
        if b and d and 0<=(cut-d).days<=120 and finite(v):g[b][d].add(v)
    out=[]
    for b,vs in g.items():
        dates=sorted(vs,reverse=True)
        if len(dates)<2 or (cut-dates[0]).days>90:continue
        z,a=dates[:2]
        if len(vs[z])!=1 or len(vs[a])!=1:continue
        x,y=next(iter(vs[a])),next(iter(vs[z]))
        out.append({"broker":b,"date":z.isoformat(),"prior_date":a.isoformat(),"prior_rating":x,"current_rating":y,"direction":"상향" if y>x else "하향" if y<x else "유지"})
    return out
def main():
    stamp=read("audit-fresh-evaluation/summary.json")["asof"];cut=date.fromisoformat(stamp)
    prev=read("prior-b/records.json");assert 1<=len(prev)<=300 and len({r["ticker"] for r in prev})==len(prev) and read("prior-b/summary.json")["asof"]==stamp
    targets={r["ticker"]:r for r in prev};ids=set(targets)
    source=read("audit-unified-sources/records.json")
    kis=read("audit-fresh-kis/market.json");assert kis["asof"]==stamp
    wics={x["ticker"]:x for x in read("wics/raw_records.json")}
    records={t:{} for t in targets};counts=Counter();errors=Counter();retrieved=datetime.now(KST).isoformat()
    def put(t,k,e,fraction,alternative=None):
        if not finite(e.get("value")) or not finite(fraction) or not 0<=fraction<=1:return
        records[t][k]={"evidence":{**e,"date":stamp,"retrieved_at":datetime.now(KST).isoformat(),"source_cutoff":stamp},"fraction":fraction,"alternative_metric":alternative}
    # Reconstruct exact KRX calendar and 25-session trading value, because
    # prior market artifact intentionally omitted daily raw turnover history.
    days=[];turn={};index={};listed=set();uncertain=[]
    for off in range(160):
        d=cut-timedelta(days=off)
        if d.weekday()>=5:continue
        s=ds(d)
        try:
            raw=get_krx_day(d);counts["krx_requests"]+=1
            exact=[r for r in raw if txt(r,"BAS_DD","basDd","date").replace("-","")==s]
            h=normalize(exact)
            if len(h)<300:
                try:
                    if get_krx_kospi_day(d).get("close"):uncertain.append(s)
                except Exception:counts["non_session_unconfirmed"]+=1
                continue
            idx=get_krx_kospi_day(d)
            if idx.get("date")!=d.isoformat() or not finite(idx.get("close")) or idx["close"]<=0:uncertain.append(s);continue
            days.append(s);index[s]=idx["close"]
            if len(days)<=25:
                turn[s]={r["ticker"]:r.get("trading_value") for r in h if r["ticker"] in ids}
            if s==ds(cut):listed={r["ticker"] for r in h}
            if len(days)==61:break
        except Exception as e:errors["krx_"+type(e).__name__]+=1;uncertain.append(s)
        finally:time.sleep(.22)
    days.sort()
    calendar_ok=len(days)==61 and days[-1]==ds(cut) and not uncertain
    write(OUT/"krx_raw.json",{"asof":stamp,"days":days,"index":index,"trading_value":turn,"uncertain":uncertain,"retrieved_at":retrieved,"calendar_ok":calendar_ok})
    if calendar_ok:
        for t in ids:
            vv=[turn.get(d,{}).get(t) for d in days[-25:]];v=turnover(vv)
            if finite(v):put(t,"turnover_growth",{"value":v,"session_dates":days[-25:],"trading_values":vv,"source_ref":"KRX daily trading value ACC_TRDVAL","basis":"mean latest five vs preceding twenty trading sessions, KRW"},curve("turnover_growth",v))
    # Reuse current 20-session adjusted KIS returns for all existing targets.
    # Only sparse industry peers or exact forecast endpoints require new prices.
    prices=defaultdict(dict);models={r["ticker"]:r.get("financial_model") for r in prev}
    for t in ids:
        v=kis["records"][t].get("price",{}).get("momentum_20d")
        w=wics.get(t,{}).get("wics",{}).get("code")
        if w and finite(v):prices[w][t]=v
    peer_targets=[]
    for w in sorted(prices):
        if len(prices[w])>=5:continue
        peer_targets.extend(t for t,r in wics.items() if t not in ids and t in listed and r.get("peer_only") and r.get("wics",{}).get("code")==w)
    peer_targets=list(dict.fromkeys(peer_targets))
    key=os.getenv("KIS_APP_KEY","").strip();secret=os.getenv("KIS_APP_SECRET","").strip()
    disabled=False;headers=None
    def get(t,endpoint,tr,params):
        nonlocal disabled,headers
        if disabled:return {}
        try:
            if headers is None:
                if not key or not secret:raise RuntimeError("KIS credentials unavailable")
                token=kis_access_token(key,secret);headers={"authorization":"Bearer "+token,"appkey":key,"appsecret":secret,"custtype":"P"}
            h=requests.get(KIS_HOST+endpoint,headers=dict(headers,tr_id=tr),params=params,timeout=(5,20),allow_redirects=False)
            counts["kis_"+endpoint]+=1
            if h.status_code in (401,403,429):disabled=True;errors["kis_http_"+str(h.status_code)]+=1;return {}
            h.raise_for_status();j=h.json()
            if str(j.get("rt_cd"))!="0":
                code=str(j.get("msg_cd") or "provider_error")
                errors["kis_"+code]+=1
                if code in ("EGW00201","EGW00123"):disabled=True
                return {}
            return j
        except Exception as e:
            errors["kis_"+type(e).__name__]+=1
            if headers is None:disabled=True
            return {}
        finally:time.sleep(.7)
    cache={}
    def history(t,a,b,adjusted=True):
        sig=(t,a,b,adjusted)
        if sig in cache:return cache[sig]
        if a>b:return {}
        z=get(t,"inquire-daily-itemchartprice","FHKST03010100",{"FID_COND_MRKT_DIV_CODE":"J","FID_INPUT_ISCD":t,"FID_INPUT_DATE_1":a,"FID_INPUT_DATE_2":b,"FID_PERIOD_DIV_CODE":"D","FID_ORG_ADJ_PRC":"0" if adjusted else "1"})
        raw=z.get("output2") or []
        if isinstance(raw,dict):raw=[raw]
        allowed={str(x.get("stck_bsop_date","")) for x in raw if a<=str(x.get("stck_bsop_date",""))<=b}
        vals=session_rows(raw,("stck_clpr",),allowed)
        cache[sig]={d:v[0] for d,v in vals.items() if v[0]>0}
        return cache[sig]
    if calendar_ok:
        for t in peer_targets:
            w=wics[t]["wics"]["code"]
            if len(prices[w])>=5:continue
            p=history(t,days[-21],days[-1])
            if all(d in p for d in days[-21:]):prices[w][t]=100*(p[days[-1]]/p[days[-21]]-1);counts["peer_return_added"]+=1
        bench=100*(index[days[-1]]/index[days[-21]]-1)
        ksic=defaultdict(dict)
        for t in ids:
            v=kis["records"][t].get("price",{}).get("momentum_20d");code=targets[t].get("industry_code")
            if code and finite(v):ksic[(code,models[t])][t]=v
        for t in ids:
            w=wics.get(t,{}).get("wics",{}).get("code");pool=prices.get(w,{})
            level="exact WICS"
            if len(pool)<3:
                pool=ksic.get((targets[t].get("industry_code"),models[t]),{});level="exact KSIC/model"
                if len(pool)<5:continue
            v=median(pool.values())-bench
            put(t,"industry_relative_return",{"value":v,"peer_values":pool,"peer_count":len(pool),"peer_level":level,"benchmark_return":bench,"session_dates":days[-21:],"source_ref":"KIS adjusted 20-session stock returns + KRX KOSPI index","basis":"same industry median minus KOSPI, exact WICS min3/prefer5; exact KSIC/model fallback min5"},curve("industry_relative_return",v))
    # No independent cross-provider price reconciliation: use KIS direct
    # adjusted price observations at the exact forecast endpoints instead.
    for i,t in enumerate(sorted(ids),1):
        rev=source.get(t,{}).get("leading",{}).get("op_revision_30d",{})
        a,b=day(rev.get("prior_date")),day(rev.get("current_date"))
        if a and b and a<b<=cut and not disabled:
            if calendar_ok and ds(a) in days and ds(b) in days:
                p=history(t,ds(a),ds(b));e=matched_gap(rev,p,cut)
                if e and all(d in p for d in days if ds(a)<=d<=ds(b)):
                    e["adjusted_price_endpoints"]={ds(a):p[ds(a)],ds(b):p[ds(b)]}
                    put(t,"revision_price_gap",e,forecast_fraction("revision_price_gap",e["value"],"broker_consensus"))
        if i%25==0:
            write(OUT/"partial.json",records);print("FOUR GAP PROGRESS",i,len(ids),flush=True)
    # Preserve original dates of published reports and avoid inventing a change
    # from a current rating alone. Use actual same-broker targets and ratios
    # only when the full exact-session share-basis comparison is supported.
    reports=defaultdict(list)
    for path in ("data/analyst_reports.json","roadmap/reports-2026-11-27.json"):
        if not Path(path).exists():continue
        raw=read(path);raw=raw.get("reports",[]) if isinstance(raw,dict) else raw
        for x in raw:
            t=x.get("ticker");d=day(x.get("published_at"))
            if t in ids and d and 0<=(cut-d).days<=120 and x.get("verification_method") and x.get("verified_at") and str(x.get("source_url","")).startswith("https://stock.naver.com/research/company/"):reports[t].append(x)
    web=requests.Session();web.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/json","Referer":"https://stock.naver.com/"})
    stopped=False
    for i,t in enumerate(sorted(ids),1):
        # A: source's own dated monthly target series; do not substitute a
        # current price or fabricated target. Exact issuer page required.
        if not stopped:
            try:
                url=HOST+"/v3/company/c1010001.aspx";h=web.get(url,params={"cmp_cd":t},timeout=(5,15),allow_redirects=False);counts["naver_overview"]+=1
                if h.status_code in (401,403,429):stopped=True;errors["naver_http_"+str(h.status_code)]+=1
                elif h.status_code==200:
                    soup=BeautifulSoup(h.content,"html.parser")
                    if defaults(soup,"hidCMP_CD")==t:
                        e=monthly(soup,cut)
                        if e:
                            put(t,"target_consensus_monthly_revision",{**e,"source_ref":url+"?cmp_cd="+t},curve("target_revision_30d",e["value"]),"published_monthly_target")
                    else:errors["overview_identity"]+=1
            except requests.RequestException as ex:errors["overview_"+type(ex).__name__]+=1
            finally:time.sleep(.7)
        if "target_consensus_monthly_revision" in records[t]:continue
        # B: refreshed read-only KIS opinion history, then matched target pairs.
        j=get(t,"invest-opinion","FHKST663300C0",{"FID_COND_MRKT_DIV_CODE":"J","FID_COND_SCR_DIV_CODE":"16633","FID_INPUT_ISCD":t,"FID_INPUT_DATE_1":ds(cut-timedelta(days=120)),"FID_INPUT_DATE_2":ds(cut)})
        krows,_=opinion_inventory(j,cut-timedelta(days=120),cut)
        write(OUT/"broker_raw"/(t+".json"),{"ticker":t,"asof":stamp,"retrieved_at":datetime.now(KST).isoformat(),"rows":krows})
        for window,pairs in pairs_for(krows,cut):
            a=ds(min(day(x["prior_date"]) for x in pairs));b=ds(max(day(x["current_date"]) for x in pairs))
            if not calendar_ok or a<days[0] or b>days[-1]:continue
            expected={d for d in days if a<=d<=b}
            x,y=history(t,a,b,True),history(t,a,b,False)
            if not expected or set(x)!=expected or set(y)!=expected:continue
            ratios=[x[d]/y[d] for d in expected]
            if max(ratios)/min(ratios)>1.001:continue
            v=median(p["value"] for p in pairs)
            put(t,"target_consensus_monthly_revision",{"value":v,"pairs":pairs,"window":window,"source_ref":"KIS FHKST663300C0 dated targets + same-source adjusted/raw price basis","basis":"matched broker target revision normalized to 30 days; share basis verified"},curve("target_revision_30d",v),"matched_broker_targets")
            break
        if "target_consensus_monthly_revision" in records[t]:continue
        # C/D: explicit latest broker direction or actual opinion transitions,
        # then independent annual sales estimate direction (no profit reuse).
        ledger=defaultdict(list)
        for x in reports[t]:
            b=broker_key(x.get("broker"))
            if b:ledger[b].append(x)
        ev=defaultdict(list)
        for b,rs in ledger.items():
            d=max(day(x["published_at"]) for x in rs)
            if (cut-d).days>90:continue
            top=[x for x in rs if day(x["published_at"])==d]
            for kind in ("target","rating","sales"):
                vals=[]
                for x in top:
                    z=profit_direction(x.get("title"),cut.year) if kind=="sales" else direction(x.get("title"))
                    if kind in z:vals.append({**z[kind],"broker":b,"date":d.isoformat(),"source_ref":x["source_url"]})
                if vals and len({x["direction"] for x in vals})==1:ev[kind].append(vals[0])
        # Only use fresh KIS rating pair if it is not older than known latest
        # Naver report for that same broker.
        for e in rating_pairs(krows,cut):
            b=e["broker"];latest=max((day(x["published_at"]) for x in ledger[b]),default=date.min)
            if day(e["date"])>=latest and b not in {x["broker"] for x in ev["rating"]}:ev["rating"].append({**e,"source_ref":"KIS FHKST663300C0 actual dated broker opinion pair"})
        for kind,mp in (("target",{"상향":5,"유지":3,"하향":1}),("rating",{"상향":4.5,"유지":3,"하향":1.5}),("sales",{"상향":4.5,"유지":3,"하향":1.5})):
            if not ev[kind]:continue
            v=median(mp[x["direction"]] for x in ev[kind])
            put(t,"target_consensus_monthly_revision",{"value":v,"direction_evidence":ev[kind],"source_ref":"dated explicit "+kind+" direction or same broker opinion pairs","basis":"approved discrete direction score, not target revision percentage"},v/6,"broker_"+kind+"_direction")
            break
        if i%25==0:
            write(OUT/"partial.json",records);print("FOUR BROKER PROGRESS",i,len(ids),flush=True)
    write(OUT/"records.json",records)
    result={"asof":stamp,"universe":len(ids),"calendar_ok":calendar_ok,"counts":dict(counts),"errors":dict(errors),"kis_stopped":disabled,"naver_stopped":stopped,"slots":{k:sum(k in r for r in records.values()) for k in KEYS},"methods":dict(Counter(k+"|"+str(e.get("alternative_metric") or "direct") for row in records.values() for k,e in row.items())),"official_ranking":False,"note":"Four-slot diagnostic; source dates retained. No prior points copied. Unavailable source and unconfirmed price basis remain missing."}
    write(OUT/"summary.json",result);print("B FOUR SOURCE SUMMARY",__import__("json").dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
