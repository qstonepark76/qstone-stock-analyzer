"""Direct KRX source inventory for historical combined-market universes.
Not a backtest. Neither unavailable exchange nor current constituents may
silently replace the historical universe. Raw names are security labels.
"""
import json,time,calendar,re
from pathlib import Path
from datetime import date,timedelta
from collections import Counter
import requests
from collect import KRX_KEY,KRX_URL,parse_rows,txt,num
from final_leading_model import finite
from leading_historical_readiness import anchors
OUT=Path("audit-official-history")
END=date(2026,11,24)
URLS={"KOSPI":KRX_URL,"KOSDAQ":"https://data-dbg.krx.co.kr/svc/apis/sto/ksq_bydd_trd"}
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def securities(raw,d,market):
    out={};stamp=d.strftime("%Y%m%d")
    for r in raw:
        if txt(r,"BAS_DD","basDd","date").replace("-","")!=stamp:continue
        t=txt(r,"ISU_CD","isuCd","isu_cd");n=txt(r,"ISU_NM","isuNm","isu_nm")
        c=num(r,"MKTCAP","mkcap","market_cap");p=num(r,"TDD_CLSPRC","tddClsprc","close")
        if not re.fullmatch(r"[0-9A-Z]{6}",t) or not n or not finite(c) or c<=0:continue
        if t in out:raise ValueError("duplicate exchange security")
        out[t]={"ticker":t,"name":n,"market":market,"market_cap":c,"close":p if finite(p) and p>0 else None,"trading_value":num(r,"ACC_TRDVAL","accTrdVal","trading_value"),"market_segment":txt(r,"MKT_NM"),"security_type":txt(r,"SECUGRP_NM","ISU_KIND_NM","STOCK_KIND")}
    return out
def main():
    OUT.mkdir(exist_ok=True);u=OUT/"universe";u.mkdir(exist_ok=True);s=requests.Session();counts=Counter();stop=set();cache={}
    def market(d,m):
        k=(d,m)
        if k in cache:return cache[k]
        cache[k]=None
        if not KRX_KEY or m in stop:return None
        try:
            h=s.get(URLS[m],params={"basDd":d.strftime("%Y%m%d")},headers={"AUTH_KEY":KRX_KEY},timeout=(5,15),allow_redirects=False);counts[m+"_requests"]+=1
            if h.status_code in (401,403,429):counts[m+"_HTTP_"+str(h.status_code)]+=1;stop.add(m);return None
            h.raise_for_status();r=parse_rows(h.json())
            if not isinstance(r,list):counts[m+"_schema_error"]+=1;return None
            rows=securities(r,d,m)
            if len(rows)<300:counts[m+"_empty_or_short"]+=1;return None
            cache[k]=rows;return rows
        except (requests.RequestException,ValueError,TypeError,KeyError):counts[m+"_request_error"]+=1;return None
        finally:time.sleep(.3)
    def both(d):
        a,b=[market(d,m) for m in URLS]
        if not a or not b:return None
        if set(a)&set(b):counts["cross_market_duplicate"]+=1;return None
        return {**a,**b}
    current={};identity=[];rows=read("frozen/candidates.json")
    # Source identity is directly from each available exchange; no corroboration.
    for m in URLS:
        v=market(END,m)
        if v:current.update(v)
    for r in rows:
        t=r["ticker"];v=current.get(t)
        identity.append({"ticker":t,"ledger_name":r.get("name"),"krx_name":v.get("name") if v else None,"market":v.get("market") if v else None,"security_type":v.get("security_type") if v else None,"status":"not_retrieved" if not v else "name_differs" if v["name"]!=r.get("name") else "security_label_matches"})
    write(OUT/"identity.json",identity)
    # Monthly anchors first. The 3y subset is nested in the 5y range.
    monthly=[]
    for a in anchors(END,5):
        item={"anchor":a.isoformat(),"status":"missing"}
        for n in range(9):
            d=a-timedelta(days=n)
            if d.month!=a.month:break
            if d.weekday()>=5:continue
            if stop or not KRX_KEY:break
            v=both(d)
            if v:
                top=sorted(v.values(),key=lambda x:(-x["market_cap"],x["ticker"]))[:300]
                write(u/(d.isoformat()+".json"),top)
                item.update(status="raw_universe_received",session=d.isoformat(),count=len(top),kosdaq_count=sum(x["market"]=="KOSDAQ" for x in top));break
        monthly.append(item)
        if len(monthly)%12==0:print("OFFICIAL HISTORY MONTHS",len(monthly),flush=True)
    # Weekly anchors explicitly inventoried; not fabricated as received.
    weekly=[];start=END-timedelta(days=365*5+2);a=END-timedelta(days=(END.weekday()-4)%7)
    while a>=start:
        weekly.append(a.isoformat());a-=timedelta(days=7)
    summary={"end":END.isoformat(),"monthly_5y_received":sum(x["status"]=="raw_universe_received" for x in monthly),"monthly_3y_received":sum(x["status"]=="raw_universe_received" for x in monthly[-36:]),"monthly_5y_expected":60,"monthly_3y_expected":36,"weekly_anchors_planned":len(weekly),"weekly_universes_collected":0,"identity":dict(Counter(x["status"] for x in identity)),"identity_000640":next((x for x in identity if x["ticker"]=="000640"),None),"counts":dict(counts),"verified_historical_full_model_snapshots":0,"official_backtest_ready":False,"note":"Raw market-cap universe only, no retrospective security-type exclusions certified; historical financial/report vintages, adjusted prices and delisting returns required. No current ranks backfilled."}
    write(OUT/"monthly_universes.json",monthly);write(OUT/"weekly_anchors.json",weekly);write(OUT/"summary.json",summary)
    print("OFFICIAL HISTORY SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
