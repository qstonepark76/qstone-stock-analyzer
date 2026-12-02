"""B engine source adapters. Reuse raw evidence, never historical scores."""
import json,re,time
from pathlib import Path
from datetime import date,datetime
from collections import Counter
import requests
from bs4 import BeautifulSoup
from final_leading_model import finite
from leading_naver_consensus_expand import overview,annual,annual_revision,surprise
from leading_industry_consensus_cd import parse_revision
from leading_naver_ajax_contract import HOST,KST
from leading_naver_direct_ajax_probe import defaults
OUT=Path("audit-unified-sources")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(v,ensure_ascii=False,allow_nan=False),encoding="utf-8")
def collect():
    market=read("audit-fresh-evaluation/summary.json");stamp=market["asof"];cut=date.fromisoformat(stamp)
    targets=read("audit-fresh-evaluation/raw_market_top300.json")
    master={x["market_record"]["ticker"]:x for x in read("audit-fresh-evaluation/security_master_audit.json")}
    wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")}
    ts=[r["ticker"] for r in targets if master[r["ticker"]]["master"].get("share_type")=="보통주"]
    codes={wics.get(t) for t in ts}-{None}
    extras=sorted({r["ticker"] for r in read("wics/raw_records.json") if r.get("peer_only") and wics.get(r["ticker"]) in codes and r["ticker"] not in ts})
    seed=read("naver/summary.json");prior={x["ticker"]:x for x in read("naver/records.json")} if seed.get("market_date")==stamp else {}
    oldind=read("industry/fresh_summary.json");revs=read("industry/fresh_revisions.json") if oldind.get("date")==stamp else {}
    counts=Counter();errors=Counter();records={};stop=False
    s=requests.Session();s.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/json"})
    def get(path,params,ref):
        nonlocal stop
        if stop:return None
        try:
            with s.get(HOST+path,params=params,headers={"Referer":ref},timeout=(5,15),allow_redirects=False,stream=True) as h:
                counts["http_"+str(h.status_code)]+=1
                if h.status_code in (401,403,429):stop=True;return None
                if h.status_code!=200:return None
                b=bytearray()
                for x in h.iter_content(65536):
                    b.extend(x)
                    if len(b)>5*1024*1024:return None
                return bytes(b)
        except requests.RequestException as e:errors[type(e).__name__]+=1;return None
        finally:time.sleep(.7)
    def ajax(t,kind,params,ref):
        b=get("/v3/company/ajax/c1050001_data.aspx",params,ref)
        if b is None:return None
        try:x=json.loads(b)
        except (ValueError,UnicodeError):errors["not_json"]+=1;return None
        write(OUT/"raw"/(t+"-"+kind+".json"),{"params":params,"retrieved_at":datetime.now(KST).isoformat(),"payload":x})
        return x
    for i,t in enumerate(ts+extras,1):
        b={};l={};seedrow=prior.get(t,{})
        for f,dest in (("base",b),("leading",l)):
            for k,e in seedrow.get(f,{}).items():
                if e.get("date")==stamp and finite(e.get("value")) and e.get("source_ref"):
                    dest[k]={**e,"source_archive_run":46600778249}
        records[t]={"ticker":t,"base":b,"leading":l}
        if stop or not re.fullmatch(r"[0-9A-Z]{6}",t):continue
        if t in ts and not all(k in b for k in ("rating","upside","target_revision")):
            page="/v3/company/c1010001.aspx";ref=HOST+page+"?cmp_cd="+t
            raw=get(page,{"cmp_cd":t},"https://stock.naver.com/")
            if raw:
                for k,e in overview(raw,cut).items():
                    b[k]={**e,"source_ref":ref,"date":stamp,"retrieved_at":datetime.now(KST).isoformat()}
        if t in revs and (t not in ts or all(k in l for k in ("op_revision_30d","earnings_surprise")) and "op_forecast_growth" in b):continue
        page="/v3/company/c1050001.aspx";ref=HOST+page+"?cmp_cd="+t
        raw=get(page,{"cmp_cd":t},"https://stock.naver.com/")
        if not raw:continue
        soup=BeautifulSoup(raw,"html.parser");d=defaults(soup,"hidDT");scope=defaults(soup,"conGubun1");sup=defaults(soup,"conGubun3")
        if defaults(soup,"hidCMP_CD")!=t or d!=cut.strftime("%Y%m%d"):
            # Undated current annual/quarter tables must not be backdated.
            errors["provider_date_or_identity_mismatch"]+=1;continue
        p={"cmp_cd":t,"sDT":d,"finGubun":scope,"chartType":"svg","frq":0}
        if t in ts and scope:
            a=ajax(t,"annual",{**p,"flag":"2"},ref);z=annual(a,cut.year)
            if z:b["op_forecast_growth"]={**z,"source_ref":ref,"date":stamp,"retrieved_at":datetime.now(KST).isoformat()}
        opt=soup.find(id="itemSupItem")
        if sup and opt and opt.find("option",value="121500"):
            q={**p,"flag":"5","finGubun":sup,"acc_cd":"121500"}
            chart=ajax(t,"op_revision",q,ref);z=annual_revision(chart,cut)
            if z:l["op_revision_30d"]={**z,"scope":sup,"source_ref":ref,"date":stamp,"retrieved_at":datetime.now(KST).isoformat()}
            consolidated=ajax(t,"industry_annual",{**p,"finGubun":sup,"flag":"2"},ref)
            e,why=parse_revision(consolidated,chart,sup,t,cut)
            if e:revs[t]={**e,"retrieved_at":datetime.now(KST).isoformat()}
            elif why:errors["industry_"+why]+=1
            if t in ts:
                z=surprise(ajax(t,"quarter",{**q,"frq":1},ref),cut)
                if z:l["earnings_surprise"]={**z,"scope":sup,"source_ref":ref,"date":stamp,"retrieved_at":datetime.now(KST).isoformat()}
        if i%25==0:
            write(OUT/"records.partial.json",records);write(OUT/"industry.partial.json",revs)
            print("B SOURCE PROGRESS",i,len(ts+extras),flush=True)
    write(OUT/"records.json",records);write(OUT/"industry.json",revs)
    summary={"asof":stamp,"targets":len(ts),"peers":len(extras),"seed_exact_date":bool(prior),"counts":dict(counts),"errors":dict(errors),"stopped":stop,"slots":dict(Counter(f+"|"+k for t,r in records.items() if t in ts for f in ("base","leading") for k in r[f])),"industry_revision_count":len(revs)}
    write(OUT/"summary.json",summary);print("B SOURCE SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":collect()
