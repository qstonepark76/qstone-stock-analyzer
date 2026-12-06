"""Read-only new evaluation date and exact-session market collection.
The old frozen candidate is not a historical replay target. New raw data
is stamped at actual retrieval; price-dependent slots require recomputation.
"""
import json,time,os
from pathlib import Path
from datetime import datetime,date,timedelta,timezone
from collections import Counter
import requests
from collect import KRX_KEY,KRX_URL,parse_rows,txt,num,get_krx_kospi_day
from v33_official_historical_inventory import securities,URLS
KST=timezone(timedelta(hours=9))
OUT=Path("audit-fresh-evaluation")
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def main():
    OUT.mkdir(exist_ok=True);now=datetime.now(KST);end=now.date() if (now.hour,now.minute)>=(18,0) else now.date()-timedelta(days=1)
    session=requests.Session();counts=Counter();chosen=None;rows={}
    for off in range(10):
        d=end-timedelta(days=off)
        if d.weekday()>=5:continue
        minimum=os.getenv("QSTONE_MIN_SESSION","")
        if minimum and d.isoformat()<minimum:break
        parts={}
        for m,url in URLS.items():
            for attempt in range(3):
                try:
                    h=session.get(url,headers={"AUTH_KEY":KRX_KEY},params={"basDd":d.strftime("%Y%m%d")},timeout=(5,15),allow_redirects=False);counts[m+"_requests"]+=1
                    if h.status_code in (401,403,429):counts[m+"_HTTP_"+str(h.status_code)]+=1;break
                    h.raise_for_status();raw=parse_rows(h.json());part=securities(raw or [],d,m)
                    if len(part)>=300:parts[m]=part;break
                    counts[m+"_insufficient"]+=1
                except (requests.RequestException,ValueError,TypeError):counts[m+"_error"]+=1
                finally:time.sleep(.5*(attempt+1))
            if m=="KOSPI" and m not in parts:break
        if "KOSPI" in parts:
            other=parts.get("KOSDAQ",{})
            if set(parts["KOSPI"])&set(other):counts["diagnostic_overlap"]+=1;other={}
            rows={**parts["KOSPI"],**other};chosen=d;break
        # A confirmed index on an unavailable stock day is not a holiday.
        try:
            idx=get_krx_kospi_day(d)
            if idx.get("date")==d.isoformat() and idx.get("close"):
                counts["confirmed_session_stock_data_missing"]+=1;break
        except Exception:counts["index_unavailable"]+=1
    result={"retrieved_at":datetime.now(KST).isoformat(),"requested_latest_date":end.isoformat(),"asof":chosen.isoformat() if chosen else None,"market_rows":len(rows),"counts":dict(counts),"official_ranking":False,"status":"raw_market_collected" if chosen else "market_missing","blocking":["current security type and exclusion rules","61-session adjusted prices and KIS flows","dated fundamental and broker observations","approved alternative and peer recompute"]}
    if chosen:
        combined=sorted(rows.values(),key=lambda r:(-r["market_cap"],r["ticker"]))[:300]
        top=sorted((r for r in rows.values() if r["market"]=="KOSPI"),key=lambda r:(-r["market_cap"],r["ticker"]))[:300]
        write(OUT/"combined_market_diagnostic_top300.json",combined)
        result["combined_market_diagnostic_complete"]=bool(any(r["market"]=="KOSDAQ" for r in rows.values()))
        result["combined_market_diagnostic_kosdaq_count"]=sum(r["market"]=="KOSDAQ" for r in combined)
        result["evaluation_scope"]="existing KOSPI top300 before exclusions; combined market diagnostic only"
        write(OUT/"raw_market_top300.json",top)
        write(OUT/"raw_market_all.json",list(rows.values()))
        result["top300_count"]=len(top);result["kosdaq_count"]=sum(r["market"]=="KOSDAQ" for r in top)
        result["security_type_present"]=sum(bool(r.get("security_type")) for r in top)
        try:result["kospi"]=get_krx_kospi_day(chosen)
        except Exception:result["kospi"]=None
        frozen=json.loads(Path("frozen/candidates.json").read_text(encoding="utf-8"))
        old={r["ticker"] for r in frozen};new={r["ticker"] for r in top}
        result["raw_universe_overlap_frozen"]=len(old&new)
    write(OUT/"summary.json",result);print("FRESH EVALUATION SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
