"""Stage KRX exact sessions for the latest market window, independent of old scores.
Combined-market top300 is a raw diagnostic universe pending share-type checks.
No publication, orders, or writes to the existing live data directory.
"""
import json,time
import requests
from pathlib import Path
from datetime import date,timedelta,datetime,timezone
from collections import Counter
from collect import get_krx_day,get_krx_kospi_day,normalize,txt
from v33_official_historical_inventory import securities
ROOT=Path("fresh-market-input")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,allow_nan=False),encoding="utf-8")
def get_krx_day_retry(day,counts):
    # Retry only transient transport, server, and truncated JSON failures.
    # Authentication and other permanent 4xx responses remain hard failures.
    for attempt in range(3):
        counts["krx_requests"]+=1
        try:
            return get_krx_day(day)
        except requests.HTTPError as exc:
            status=exc.response.status_code if exc.response is not None else None
            if status is not None and 400<=status<500 and status not in (408,429):
                raise
            if attempt==2:raise
            counts["krx_retries"]+=1
            time.sleep(.6*(attempt+1))
        except (requests.RequestException,json.JSONDecodeError):
            if attempt==2:raise
            counts["krx_retries"]+=1
            time.sleep(.6*(attempt+1))
    raise RuntimeError("KRX retry loop exhausted")
def main():
    src=Path("audit-fresh-evaluation");meta=read(src/"summary.json")
    if not meta.get("asof"):raise SystemExit("fresh market unavailable")
    end=date.fromisoformat(meta["asof"]);stamp=end.strftime("%Y%m%d")
    allrows=read(src/"raw_market_all.json");top=read(src/"raw_market_top300.json")
    wanted={r["ticker"] for r in top};assert len(wanted)==300
    days=[];counts=Counter();index_missing=[];uncertain=[]
    # Fetch both market dates and index values directly from KRX; no price cross-check.
    # KOSPI sessions provide the shared market calendar. Empty response is not
    # assumed a holiday unless the KOSPI index is also unavailable; unknown
    # dates are retained for review.
    for offset in range(110):
        d=end-timedelta(days=offset);s=d.strftime("%Y%m%d")
        if d.weekday()>=5:continue
        try:
            if s==stamp:
                hist=top
            else:
                raw=get_krx_day_retry(d,counts)
                exact=[r for r in raw if txt(r,"BAS_DD","basDd","date").replace("-","")==s]
                k=securities(exact,d,"KOSPI")
                if len(k)<300:
                    counts["empty_or_short"]+=1
                    try:
                        idx=get_krx_kospi_day(d)
                        if idx.get("close"):uncertain.append(s)
                    except Exception:counts["non_session_unconfirmed"]+=1
                    continue
                hist=normalize(exact)
            write(ROOT/"history"/(s+".json"),hist)
            days.append(s)
            try:
                idx=get_krx_kospi_day(d)
                if idx.get("date")!=d.isoformat():raise ValueError("index date")
                write(ROOT/"index_history"/(s+".json"),idx)
            except Exception:index_missing.append(s)
            if len(days)==61:break
        except Exception as e:
            counts[type(e).__name__]+=1;uncertain.append(s)
            if len(uncertain)>4:break
        finally:time.sleep(.22)
    days.sort()
    result={"asof":end.isoformat(),"sessions":len(days),"first":days[0] if days else None,"last":days[-1] if days else None,"uncertain_dates":uncertain,"index_missing":index_missing,"counts":dict(counts),"status":"market_window_staged" if len(days)==61 and not uncertain and days[-1]==stamp else "incomplete_calendar","official_ranking":False,"raw_universe_count":len(top)}
    write(ROOT/"latest.json",{"as_of":end.isoformat()})
    write(ROOT/"calendar_audit.json",result)
    print("FRESH SESSION WINDOW",json.dumps(result,ensure_ascii=False),flush=True)
    if result["status"]!="market_window_staged":raise SystemExit("calendar incomplete; no KIS calculation")
if __name__=="__main__":main()

