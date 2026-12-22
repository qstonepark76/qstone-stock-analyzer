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
from collect import kis_access_token
import re

def integer(value):
    return int(str(value).replace(",", ""))

def naver(session, d, master, rows):
    for page in range(1, 41):
        response = session.get("https://m.stock.naver.com/api/stocks/marketValue/KOSPI",
            params={"page": page, "pageSize": 100}, timeout=(4, 10))
        response.raise_for_status()
        data = response.json()
        for item in data["stocks"]:
            code = item["itemCode"]
            if code not in master or code in rows:
                continue
            if (item.get("marketStatus") == "OPEN" or
                item.get("localTradedAt", "")[:10] != d.isoformat()):
                continue
            try:
                cap = integer(item["marketValue"]) * 100000000
                close = integer(item["closePrice"])
                value = integer(item["accumulatedTradingValue"]) * 1000000
                if min(close, cap) > 0 and value >= 0:
                    rows[code] = dict(master[code], close=close, market_cap=cap,
                                      trading_value=value, source="NAVER")
            except (ValueError, KeyError):
                continue
        if len(rows) == len(master) or page * data["pageSize"] >= data["totalCount"]:
            break
        time.sleep(.25)

def kis(session, d, master, rows):
    key, secret = os.environ["KIS_APP_KEY"], os.environ["KIS_APP_SECRET"]
    token = kis_access_token(key, secret)
    headers = {"authorization": "Bearer " + token, "appkey": key,
               "appsecret": secret, "tr_id": "FHKST03010100", "custtype": "P"}
    stamp = d.strftime("%Y%m%d")
    for code in sorted(master.keys() - rows.keys()):
        time.sleep(.15)
        response = session.get("https://openapi.koreainvestment.com:9443/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice",
            headers=headers, timeout=(4, 10), params=dict(FID_COND_MRKT_DIV_CODE="J",
            FID_INPUT_ISCD=code, FID_INPUT_DATE_1=stamp, FID_INPUT_DATE_2=stamp,
            FID_PERIOD_DIV_CODE="D", FID_ORG_ADJ_PRC="1"))
        response.raise_for_status()
        data = response.json()
        day = next(row for row in data["output2"] if row.get("stck_bsop_date") == stamp)
        close = integer(day["stck_clpr"])
        shares = integer(data["output1"]["lstn_stcn"])
        value = integer(day["acml_tr_pbmn"])
        if min(close, shares) <= 0 or value < 0:
            raise ValueError("invalid daily quote")
        rows[code] = dict(master[code], close=close, market_cap=close*shares,
                          trading_value=value, source="KIS")

def alternate(session, d, counts):
    response = session.get("https://data-dbg.krx.co.kr/svc/apis/sto/stk_isu_base_info",
        headers={"AUTH_KEY": KRX_KEY}, params={"basDd": d.strftime("%Y%m%d")},
        timeout=(5, 20), allow_redirects=False)
    response.raise_for_status()
    master, rows = {}, {}
    for item in parse_rows(response.json()):
        code = item["ISU_SRT_CD"]
        if not re.fullmatch("[0-9A-Z]{6}", code) or code in master:
            raise ValueError("invalid master")
        master[code] = dict(ticker=code, name=item["ISU_ABBRV"], market="KOSPI",
            market_segment="KOSPI", security_type=item.get("SECUGRP_NM", ""))
    if len(master) < 300:
        raise ValueError("short master")
    for provider in (naver, kis):
        if len(rows) == len(master):
            break
        try:
            provider(session, d, master, rows)
        except Exception as exc:
            counts[provider.__name__ + "_" + type(exc).__name__] += 1
    counts.update(row["source"] for row in rows.values())
    counts["missing_quotes"] += len(master) - len(rows)
    return rows if len(rows) == len(master) else {}

def collect_once():
    OUT.mkdir(exist_ok=True);now=datetime.now(KST);end=now.date() if (now.hour,now.minute)>=(18,0) else now.date()-timedelta(days=1)
    session=requests.Session();counts=Counter();chosen=None;rows={}
    for off in range(10):
        d=end-timedelta(days=off)
        if d.weekday()>=5:continue
        minimum=os.getenv("QSTONE_MIN_SESSION","")
        if minimum and d.isoformat()<minimum:break
        parts={}
        for m in ("KOSPI",):
            url=URLS[m]
            for attempt in range(3):
                try:
                    h=session.get(url,headers={"AUTH_KEY":KRX_KEY},params={"basDd":d.strftime("%Y%m%d")},timeout=(5,15),allow_redirects=False);counts[m+"_requests"]+=1
                    if h.status_code in (401,403,429):counts[m+"_HTTP_"+str(h.status_code)]+=1;break
                    h.raise_for_status();raw=parse_rows(h.json());part=securities(raw or [],d,m)
                    if len(part)>=300:parts[m]=part;break
                    counts[m+"_insufficient"]+=1
                except (requests.RequestException,ValueError,TypeError):counts[m+"_error"]+=1
                finally:time.sleep(.5*(attempt+1))
            if m not in parts:break
        if "KOSPI" in parts:
            rows=parts["KOSPI"];chosen=d;break
        # A confirmed index on an unavailable stock day is not a holiday.
        try:
            idx=get_krx_kospi_day(d)
            if idx.get("date")==d.isoformat() and idx.get("close"):
                counts["confirmed_session_stock_data_missing"]+=1
                try:
                    rows=alternate(session,d,counts)
                    if rows:chosen=d
                except Exception as exc:
                    counts["alternate_"+type(exc).__name__]+=1
                break
        except Exception:counts["index_unavailable"]+=1;break
    result={"retrieved_at":datetime.now(KST).isoformat(),"requested_latest_date":end.isoformat(),"asof":chosen.isoformat() if chosen else None,"market_rows":len(rows),"counts":dict(counts),"official_ranking":False,"status":"raw_market_collected" if chosen else "market_missing","blocking":["current security type and exclusion rules","61-session adjusted prices and KIS flows","dated fundamental and broker observations","approved alternative and peer recompute"]}
    if chosen:
        top=sorted(rows.values(),key=lambda r:(-r["market_cap"],r["ticker"]))[:300]
        result["evaluation_scope"]="KOSPI top300 before exclusions"
        write(OUT/"raw_market_top300.json",top)
        write(OUT/"raw_market_all.json",list(rows.values()))
        result["top300_count"]=len(top);result["kosdaq_count"]=0
        result["security_type_present"]=sum(bool(r.get("security_type")) for r in top)
        try:result["kospi"]=get_krx_kospi_day(chosen)
        except Exception:result["kospi"]=None
        frozen=json.loads(Path("frozen/candidates.json").read_text(encoding="utf-8"))
        old={r["ticker"] for r in frozen};new={r["ticker"] for r in top}
        result["raw_universe_overlap_frozen"]=len(old&new)
    write(OUT/"summary.json",result);print("FRESH EVALUATION SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
    return result

def main():
    previous=json.loads(Path("prior-public/manifest.json").read_text())["market_asof"]
    date.fromisoformat(previous)
    os.environ["QSTONE_MIN_SESSION"]=previous
    for attempt in range(4):
        result=collect_once()
        stamp=result.get("asof")
        if stamp and result["market_rows"]>=300 and stamp>=previous:
            return
        if attempt<3:
            print("Market date unavailable. Retrying in 300 seconds",attempt+1,flush=True)
            time.sleep(300)
    # KRX opens the previous session after about 08:00 KST. Before noon a later
    # scheduled attempt will pick it up, so an early miss is not a failure.
    if datetime.now(KST).hour<12:
        print("KRX DATA NOT OPEN YET. A later scheduled run will retry.",flush=True)
        return
    raise SystemExit("No complete dated market after four attempts. Retaining published data.")

if __name__=="__main__":main()
