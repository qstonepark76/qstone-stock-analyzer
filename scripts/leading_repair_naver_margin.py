"""Target only missing 3-year operating margin observations using Naver annual actuals."""
from collections import defaultdict,Counter
from pathlib import Path
from statistics import pstdev
import json,time,requests
from leading_naver_growth import parse
from leading_direct_financial import URL,KST
from datetime import datetime
from final_leading_model import finite,percentile
from leading_industry_consensus_cd import read,write
OUT=Path("audit-repair-margin")
def main():
    OUT.mkdir(exist_ok=True)
    rows=read("final/final_coverage_candidates.json");p=read("observations/observations.json")
    meta=read("replay-source/report.json");year=int(meta["year"])
    scopes={r["ticker"]:r.get("scope") for r in meta["records"]}
    by={r["ticker"]:r for r in p["stocks"]};wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")}
    def groups(r,scope):
        t=r["ticker"];code=str(by[t].get("industry_code") or "");m=r.get("financial_model")
        return [(kind,k,m,scope) for kind,k in (("exact",code),("wics",wics.get(t)),("parent",code[:2] if code.isdigit() and len(code)>=2 else None)) if k]
    pool=defaultdict(dict);need=[]
    for r in rows:
        s=r["base"]["detail"].get("margin_stability")
        if not s:continue
        e=s.get("evidence",{});t=r["ticker"];scope=scopes.get(t)
        if finite(s.get("points")) and finite(e.get("value")) and scope in ("CFS","OFS") and e.get("scope")==scope and e.get("period")==f"{year}-12":
            for k in groups(r,scope):pool[k][t]=e["value"]
        elif not finite(s.get("points")):need.append(r)
    session=requests.Session();session.headers.update({"User-Agent":"Mozilla/5.0","Accept":"application/json","Referer":"https://m.stock.naver.com/"})
    counts=Counter();raw={};candidates={}
    for r in need:
        t=r["ticker"];scope=scopes.get(t)
        try:
            res=session.get(URL.format(ticker=t),timeout=(5,15),allow_redirects=False);counts["http_"+str(res.status_code)]+=1
            if res.status_code in (401,403,429):break
            if res.status_code!=200:continue
            x=res.json();f=x.get("financeInfo",{});basis=f.get("financeType") or f.get("accountingType") or x.get("financeType") or x.get("accountingType")
            if x.get("itemCode") and str(x["itemCode"])!=t:counts["identity_mismatch"]+=1;continue
            _,v=parse(x,year);a=[v["sales"].get(str(y)) for y in range(year-2,year+1)];b=[v["op"].get(str(y)) for y in range(year-2,year+1)]
            if not all(finite(i) for i in a+b) or min(a)<=0:counts["three_actual_years_missing"]+=1;continue
            scope_map={"IFRS연결":"CFS","IFRS별도":"OFS","IFRS(연결)":"CFS","IFRS(별도)":"OFS","CFS":"CFS","OFS":"OFS","연결":"CFS","별도":"OFS"}
            e={"value":pstdev(100*y/x for x,y in zip(a,b)),"scope":scope_map.get(str(basis)),"provider_basis":basis,"period":f"{year}-12","annual_sales":a,"annual_operating_profit":b,"source_ref":URL.format(ticker=t),"observed_at":datetime.now(KST).isoformat()}
            raw[t]=e
            if e["scope"]!=scope or scope not in ("CFS","OFS"):counts["unconfirmed_scope"]+=1;continue
            for k in groups(r,scope):pool[k][t]=e["value"]
        except (requests.RequestException,ValueError,TypeError,AttributeError,KeyError):counts["parse_or_request_error"]+=1
        finally:time.sleep(.5)
    for r in need:
        t=r["ticker"];e=raw.get(t,{});scope=scopes.get(t)
        if not e or e.get("scope")!=scope or scope not in ("CFS","OFS"):continue
        for k in groups(r,scope):
            q=percentile(e["value"],list(pool[k].values()),True,3)
            if q is not None:
                candidates[t]={**e,"candidate_points":2*q,"peer_count":len(pool[k]),"peer_tickers":sorted(pool[k]),"peer_level":k[0]};break
    summary={"missing_before":len(need),"raw_three_year_values":len(raw),"same_scope_peer_candidates":len(candidates),"counts":dict(counts),"official_integrated":False,"note":"Current provider actuals with explicit scope only, acquisition date retained; no backdated filing assertion."}
    write(OUT/"summary.json",summary);write(OUT/"candidates.json",candidates);write(OUT/"raw.json",raw)
    print("REPAIR NAVER MARGIN",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
