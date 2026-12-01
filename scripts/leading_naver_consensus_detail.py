"""Naver linked company overview and consensus direct-source pilot.
Keep provider dates and actual scale; no cross-provider comparison.
"""
import json,re,time,os
from pathlib import Path
from datetime import date,datetime,timedelta,timezone
from collections import Counter,defaultdict
from statistics import mean
import requests
from bs4 import BeautifulSoup
from final_leading_model import finite,curve
from leading_direct_financial import number
from leading_direct_outlook import profit_growth
KST=timezone(timedelta(hours=9))
HOST="https://navercomp.wisereport.co.kr/v3/company/"
PATHS=("c1010001.aspx","c1050001.aspx")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def norm(s):return re.sub(r"\s+","",str(s))
def dt(s):
    s=norm(s)
    for fmt in ("%Y-%m-%d","%Y.%m.%d","%Y/%m/%d","%y/%m/%d"):
        try:return datetime.strptime(s,fmt).date()
        except ValueError:pass
    return None
def tables(html):
    soup=BeautifulSoup(html,"html.parser")
    return soup,[[[c.get_text(" ",strip=True) for c in tr.find_all(["th","td"],recursive=False)] for tr in tb.find_all("tr") if tr.find_parent("table") is tb] for tb in soup.find_all("table")]
def parse(html,ticker,asof,source):
    soup,ts=tables(html);out={};conflicts=set()
    def add(k,v,**meta):
        if not finite(v):return
        z={"value":v,"source_ref":source,"ticker":ticker,**meta}
        if k in out and out[k]["value"]!=v:conflicts.add(k)
        elif k not in out:out[k]=z
    for tb in ts:
        for i,r in enumerate(tb):
            h=[norm(x) for x in r]
            if all(x in h for x in ("투자의견","목표주가(원)","추정기관수")) and i+1<len(tb):
                z=tb[i+1]
                if len(z)!=len(h):continue
                rating,target,n=[number(z[h.index(k)]) for k in ("투자의견","목표주가(원)","추정기관수")]
                # Provider's published 1=sell .. 5=buy maps linearly to model 0..3.
                if finite(n) and n>=1:
                    if finite(rating) and 1<=rating<=5:add("rating",.75*(rating-1),provider_rating=rating,broker_count=n,basis="published 1–5 scale")
                    if finite(target) and target>0:add("target_price",target,broker_count=n,basis="published consensus target KRW")
            if all(x in h for x in ("제공처","최종일자","목표가","직전목표가")):
                pairs=defaultdict(set)
                for z in tb[i+1:]:
                    if len(z)!=len(h):continue
                    d=dt(z[h.index("최종일자")]);b=norm(z[h.index("제공처")])
                    x,y=[number(z[h.index(k)]) for k in ("직전목표가","목표가")]
                    if b and d and 0<=(asof-d).days<=90 and all(finite(v) and v>0 for v in (x,y)):pairs[b].add((d.isoformat(),x,y))
                good=[{"broker":b,"date":next(iter(v))[0],"prior":next(iter(v))[1],"current":next(iter(v))[2]} for b,v in pairs.items() if len(v)==1]
                if good:add("target_revision",mean(100*(z["current"]/z["prior"]-1) for z in good),broker_count=len(good),pairs=good,basis="provider current/previous targets; not exact 30 days")
            # Consensus trend header with named one-month column and explicit dated current column.
            if "1개월전" in h:
                dates=[(j,dt(x)) for j,x in enumerate(h) if dt(x)]
                if len(dates)!=1:continue
                j,d=dates[0];m=h.index("1개월전")
                if not 0<=(asof-d).days<=3:continue
                for z in tb[i+1:]:
                    if len(z)!=len(h) or norm(z[1])!=str(d.year)+"/12":continue
                    k={"영업이익(억원)":"op_revision_1m","순이익(억원)":"net_revision_1m","지배주주순이익(억원)":"owner_net_revision_1m"}.get(norm(z[0]))
                    if not k:continue
                    a,b=number(z[m]),number(z[j])
                    if finite(a) and finite(b):
                        v=200*(b-a)/(abs(a)+abs(b)) if abs(a)+abs(b)>0 else 0
                        add(k,v,prior=a,current=b,table_date=d.isoformat(),period_end=str(d.year)+"-12-31",basis="published 1 month consensus, not exact 30 days")
    # Only a dated consensus heading establishes the snapshot; otherwise raw candidate.
    text=soup.get_text(" ",strip=True)
    stamps={dt(s) for s in re.findall(r"기준\s*:\s*(20\d{2}[./-]\d{2}[./-]\d{2})",text)}
    stamps={d for d in stamps if d and 0<=(asof-d).days<=3}
    for k in ("rating","target_price"):
        if k in out:out[k]["table_date"]=next(iter(stamps)).isoformat() if len(stamps)==1 else None
    return {k:v for k,v in out.items() if k not in conflicts},[{"rows":len(tb),"sample":tb[:6]} for tb in ts]
def main():
    out=Path("audit-leading-naver-consensus-detail");out.mkdir(exist_ok=True);raw=out/"tables";raw.mkdir(exist_ok=True)
    previous=read("outlook/records.json");by={r["ticker"]:r for r in previous};n=len(by)
    p=read("base/observations.json");targets=[r for r in p["stocks"] if not r.get("excluded")]
    if {r["ticker"] for r in targets}!=set(by):raise ValueError("universe mismatch")
    # Prioritize currently missing outlook slots, deterministic ticker tie break.
    fields=("rating","upside","target_revision","op_forecast_growth","earnings_revision")
    targets.sort(key=lambda r:(sum(k in by[r["ticker"]]["slots"] for k in fields),r["ticker"]))
    limit=min(n,max(1,int(os.getenv("CONSENSUS_DETAIL_LIMIT","40"))))
    session=requests.Session();session.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/xhtml+xml","Referer":"https://stock.naver.com/"})
    errors=Counter();counts=Counter();records=[];stop=False
    for i,r in enumerate(targets[:limit],1):
        t=r["ticker"];slots={};diagnostics={}
        if not re.fullmatch(r"\d{6}",t):errors["invalid_ticker"]+=1;continue
        for path in PATHS:
            if stop:break
            try:
                url=HOST+path+"?cmp_cd="+t
                with session.get(url,timeout=(5,15),allow_redirects=False,stream=True) as res:
                    if res.status_code in (401,403,429):errors["http_"+str(res.status_code)]+=1;stop=True;continue
                    if 300<=res.status_code<400:errors["redirect"]+=1;continue
                    res.raise_for_status();buf=bytearray()
                    for part in res.iter_content(65536):
                        buf.extend(part)
                        if len(buf)>5*1024*1024:break
                    if len(buf)>5*1024*1024:errors["size_limit"]+=1;continue
                stamp=datetime.now(KST);v,diag=parse(bytes(buf),t,stamp.date(),url)
                diagnostics[path]={"observed_at":stamp.isoformat(),"tables":diag}
                counts[path+"|received"]+=1
                if not v:errors[path+"|no_usable_values"]+=1
                for k,z in v.items():
                    if k not in slots:slots[k]={**z,"observed_at":stamp.isoformat()}
            except (requests.RequestException,ValueError,TypeError) as e:errors[path+"|"+type(e).__name__]+=1
            finally:time.sleep(.7)
        for k,z in slots.items():
            counts["raw|"+k]+=1
            if k in ("rating","target_revision") and k not in by[t]["slots"]:counts["missing_slot_candidate|"+k]+=1
            if k=="target_price" and "upside" not in by[t]["slots"]:counts["missing_slot_candidate|upside"]+=1
            if k=="owner_net_revision_1m" and "earnings_revision" not in by[t]["slots"]:counts["missing_slot_candidate|earnings_revision"]+=1
        records.append({"ticker":t,"slots":slots});write(raw/(t+".json"),diagnostics)
        if i%10==0:print("NAVER CONSENSUS DETAIL PROGRESS",i,"/",limit,flush=True)
        if stop:break
    summary={"universe":n,"pilot_limit":limit,"processed":len(records),"counts":dict(counts),"errors":dict(errors),"official_integrated":False,
        "note":"Direct source only, no cross-provider verification. Published consensus rating scale normalized, target and previous target retained. 1-month change not exact 30-day leading signal. Current-date close needed for upside. Raw availability not full-universe coverage; no ranks."}
    write(out/"summary.json",summary);write(out/"records.json",records);print("NAVER CONSENSUS DETAIL SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
