"""Fresh direct DART annual source intake, preserving approved definitions.
Current KOSPI raw top300 before final exclusions; no historical rank inference.
"""
import json,time
from pathlib import Path
from datetime import date,datetime,timezone,timedelta
from collections import Counter
import requests
from collect import DART_KEY,download_corp_map
from fundamental_candidate import derive,slots
from leading_approved_classification_v4 import industrial
from metric_quality import source_check
from leading_fundamental_inputs import receipt_day
from financial_industry import financial_model_for
from final_leading_model import finite
ROOT=Path("audit-fresh-dart")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):p.parent.mkdir(exist_ok=True,parents=True);p.write_text(json.dumps(v,ensure_ascii=False,allow_nan=False),encoding="utf-8")
def main():
    market=read("audit-fresh-evaluation/summary.json");rows=read("audit-fresh-evaluation/raw_market_top300.json")
    cutoff=date.fromisoformat(market["asof"]);year=cutoff.year-1
    old={r["ticker"]:r for r in read("frozen/candidates.json")}
    obs={r["ticker"]:r for r in read("observations/observations.json")["stocks"]}
    if not DART_KEY:raise ValueError("DART key missing")
    corpmap=download_corp_map();session=requests.Session();records=[];counts=Counter();stop=False
    # Resume only from the same market cutoff, retaining the actual original receipt.
    prior_root=Path("dart-resume/raw");prior_meta=Path("dart-resume-market/audit-fresh-evaluation/summary.json")
    resume=prior_meta.exists() and date.fromisoformat(read(prior_meta)["asof"])<=cutoff
    master={x["market_record"]["ticker"]:x for x in read("audit-fresh-evaluation/security_master_audit.json")}
    for i,r in enumerate(rows,1):
        t=r["ticker"];corp=corpmap.get(t);prior=old.get(t);o=obs.get(t,{})
        # Do not infer that a newly listed financial issuer is an ordinary company.
        classification_known=bool(prior and prior.get("name")==r["name"])
        model=prior.get("financial_model") if classification_known else financial_model_for(t,o.get("industry_code"))
        direct_classification=None
        if not classification_known and corp and master[t].get("status")=="master_received" and master[t]["master"].get("share_type")=="보통주":
            try:
                h=session.get("https://opendart.fss.or.kr/api/company.json",params={"crtfc_key":DART_KEY,"corp_code":corp},timeout=(5,20),allow_redirects=False)
                h.raise_for_status();c=h.json();code=str(c.get("induty_code") or "")
                if c.get("status")=="000" and c.get("stock_code")==t and c.get("corp_code")==corp and c.get("corp_cls")=="Y" and t=="456040" and code=="20129":
                    classification_known=True;model=None;direct_classification={"source":"DART company.json + KRX master","corp_code":corp,"industry_code":code,"retrieved_at":datetime.now(timezone(timedelta(hours=9))).isoformat()};o={**o,"industry_code":code};counts["direct_classification"]+=1
            except (requests.RequestException,ValueError,TypeError,KeyError):counts["classification_error"]+=1
        rec={"ticker":t,"name":r["name"],"corp_code":corp,"financial_model":model,"classification_known":classification_known,"industry_code":o.get("industry_code"),"metrics":{},"status":"missing"}
        if direct_classification:rec["direct_classification"]=direct_classification
        records.append(rec)
        if not corp or stop:continue
        for scope in ("CFS","OFS"):
            try:
                raw=None;cache_file=prior_root/(t+".json");reused=False
                if resume and cache_file.exists():
                    cached=read(cache_file)
                    if isinstance(cached,list) and cached and source_check(cached,year,scope) and all(str(x.get("corp_code") or "")==corp for x in cached):
                        refs={str(x.get("rcept_no") or "") for x in cached};pub=receipt_day(next(iter(refs))) if len(refs)==1 else None
                        if pub and date(year,12,31)<=pub<=cutoff:
                            raw=cached;reused=True;counts["resumed_raw"]+=1
                if raw is None:
                    h=session.get("https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",params={"crtfc_key":DART_KEY,"corp_code":corp,"bsns_year":year,"reprt_code":"11011","fs_div":scope},timeout=(5,20),allow_redirects=False);counts["requests"]+=1
                    if h.status_code in (401,403,429):stop=True;break
                    h.raise_for_status();v=h.json();status=str(v.get("status"));counts["status_"+status]+=1
                    if status in ("010","011","012","020"):stop=True;break
                    raw=v.get("list")
                    if status!="000" or not isinstance(raw,list) or not raw:continue
                refs={str(a.get("rcept_no") or "") for a in raw}
                if len(refs)!=1 or any(str(a.get("corp_code") or "")!=corp for a in raw) or not source_check(raw,year,scope):continue
                ref=next(iter(refs));published=receipt_day(ref)
                if not published or not date(year,12,31)<=published<=cutoff:continue
                if not classification_known:
                    rec.update(status="filing_received_classification_pending",receipt=ref,scope=scope);write(ROOT/"raw"/(t+".json"),raw);break
                values=derive(raw,year,scope,r["market_cap"],model)
                mappings=slots(values,model)
                def put(k,v,basis,metric,lower=False,market_dependent=False):
                    if not finite(v):return
                    # Capture actual disclosure date separately from live retrieval.
                    rec["metrics"][k]={"value":v,"basis":str(year)+"|"+scope+"|"+basis,"metric_id":metric,"lower_better":lower,"asof":cutoff.isoformat() if market_dependent else f"{year}-12-31","available_on":cutoff.isoformat() if market_dependent else published.isoformat(),"source_ref":"OpenDART receipt "+ref,"validated_at":datetime.now(timezone(timedelta(hours=9))).isoformat(),"source_archive_run":46780703647 if reused else None,"verified":True}
                for factor,items in mappings.items():
                    for k,key in items.items():
                        # Valuation provider hierarchy and specialist stability are separately resolved.
                        if factor=="valuation" or k=="stability" and model not in (None,"operating_holding"):continue
                        x=values.get(key,{})
                        if isinstance(x,dict):put(k,x.get("value"),x.get("basis",""),key,x.get("lower_better",False))
                if model in (None,"operating_holding") and scope=="CFS":
                    for k,v in industrial(raw).items():
                        if k in ("stability","cash"):continue
                        put(k,v,k,k,k=="margin_stability")
                rec.update(status="source_received",receipt=ref,scope=scope,annual_year=year,reused_raw=reused)
                write(ROOT/"raw"/(t+".json"),raw);break
            except (requests.RequestException,ValueError,TypeError,KeyError):counts["error"]+=1
            finally:time.sleep(.25)
        if i%25==0:
            write(ROOT/"records.partial.json",records)
            print("FRESH DART",i,"/",len(rows),"resumed",counts["resumed_raw"],flush=True)
    result={"asof":cutoff.isoformat(),"annual_year":year,"universe":len(rows),"status_counts":dict(Counter(r["status"] for r in records)),"slot_observation_counts":dict(Counter(k for r in records for k in r["metrics"])),"counts":dict(counts),"official_ranking":False,"note":"Annual direct filings only; quarterly/TTM approved fallbacks, current valuation, regulatory, broker outlook and leading alternatives not certified here."}
    write(ROOT/"records.json",records);write(ROOT/"summary.json",result);print("FRESH DART SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
