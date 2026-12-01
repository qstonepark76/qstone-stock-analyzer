"""Collect explicit WICS classification and fresh published PER/PBR, then replay staged peers.
No cross-provider verification. Stop on access denial; no negative PER as cheap.
"""
import json,re,time
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime
import requests
from bs4 import BeautifulSoup
from leading_naver_ajax_contract import HOST,KST
from leading_direct_valuation import parse_naver,URL
from final_leading_model import finite,percentile,SIMPLIFIED_SPECIAL
from leading_full_score_preview import candidate,summarize_slots,combine
OUT=Path("audit-wics-recovery")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def classification(raw,ticker):
    soup=BeautifulSoup(raw,"html.parser")
    from leading_naver_direct_ajax_probe import defaults
    if defaults(soup,"hidCMP_CD")!=ticker:return None
    node=soup.find(id="sec_cd")
    if not node:return None
    opts=[(o.get("value"),o.get_text(" ",strip=True)) for o in node.find_all("option") if re.fullmatch(r"G\d{6}",str(o.get("value"))) and "[WICS]" in o.get_text()]
    return {"code":opts[0][0],"label":opts[0][1]} if len(opts)==1 else None
def keys(row,k,z):
    if not finite(z.get("value")) or z["value"]<=0 or not z.get("basis") or not z.get("date"):return {}
    model=row.get("financial_model");code=str(row.get("industry_code") or "");wics=row.get("wics",{}).get("code")
    tail=(model,k,z["basis"],z["date"])
    out={}
    if code:out["exact"]=(code,*tail)
    if wics:out["wics"]=(wics,*tail)
    if model in (None,"operating_holding") and code.isdigit() and len(code)>=2:out["parent"]=(code[:2],*tail)
    if model in SIMPLIFIED_SPECIAL:out["financial_model"]=(model,*tail)
    return out
def score(rows):
    groups=defaultdict(list)
    for r in rows:
        for k,z in r["ratios"].items():
            for level,key in keys(r,k,z).items():groups[(level,key)].append(z["value"])
    out={};counts=Counter()
    for r in rows:
        if r.get("peer_only"):continue
        out[r["ticker"]]={}
        for k in ("per","pbr"):
            z=r["ratios"].get(k,{})
            if not finite(z.get("value")):counts[k+"|no_published_value"]+=1;continue
            if z["value"]<=0:counts[k+"|nonpositive"]+=1;continue
            for level,key in keys(r,k,z).items():
                vals=groups[(level,key)]
                if len(vals)<3:continue
                q=percentile(z["value"],vals,True,5 if len(vals)>=5 else 3)
                out[r["ticker"]][k]={**z,"points":5*q,"peer_count":len(vals),"peer_level":level,"wics":r.get("wics")}
                counts[k+"|"+level+"|"+str(5 if len(vals)>=5 else 3)]+=1
                break
            else:counts[k+"|peer_insufficient"]+=1
    return out,counts
def main():
    OUT.mkdir(exist_ok=True)
    archived=read("direct/records.json");ledger=read("net/integrated_candidates.json")
    if len({r["ticker"] for r in archived})!=len(archived):raise ValueError("duplicate issuers")
    session=requests.Session();session.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/json"})
    counts=Counter();errors=Counter();rows=[];stop=False
    def get(url,params,ref,kind):
        nonlocal stop
        if stop:return None
        try:
            with session.get(url,params=params,headers={"Referer":ref},timeout=(5,15),allow_redirects=False,stream=True) as res:
                counts[kind+"|http_"+str(res.status_code)]+=1
                if res.status_code in (401,403,429):stop=True;return None
                if res.status_code!=200:return None
                data=bytearray()
                for chunk in res.iter_content(65536):
                    data.extend(chunk)
                    if len(data)>5*1024*1024:errors[kind+"|size_limit"]+=1;return None
                return bytes(data)
        except requests.RequestException as e:errors[kind+"|"+type(e).__name__]+=1;return None
        finally:time.sleep(.7)
    for i,old in enumerate(archived,1):
        if stop:break
        t=old["ticker"]
        if not re.fullmatch(r"[0-9A-Z]{6}",t):errors["ticker_format"]+=1;continue
        r={k:old.get(k) for k in ("ticker","name","industry_code","financial_model","peer_only")};r["ratios"]={}
        raw=get(HOST+"/v3/company/c1060001.aspx",{"cmp_cd":t},"https://stock.naver.com/","industry_page")
        w=classification(raw,t) if raw else None
        if w:r["wics"]=w;counts["wics_valid"]+=1
        else:errors["wics_missing_or_ticker_mismatch"]+=1
        raw=get(URL.format(ticker=t),None,"https://m.stock.naver.com/","valuation")
        if raw:
            try:rr,why=parse_naver(json.loads(raw),t)
            except (ValueError,UnicodeError):rr={};why="invalid_json"
            if why:errors["valuation|"+why]+=1
            stamp=datetime.now(KST)
            for k,z in rr.items():
                r["ratios"][k]={**z,"basis":"Naver totalInfos "+k+"|"+str(z.get("provider_basis") or "provider display basis unspecified"),"date":stamp.date().isoformat(),"observed_at":stamp.isoformat(),"source_ref":URL.format(ticker=t)}
        rows.append(r)
        if i%50==0:print("WICS RECOVERY PROGRESS",i,len(archived),dict(counts),flush=True)
    scores,results=score(rows)
    for r in ledger:
        for k,field in (("per","earnings_value"),("pbr","book_value")):
            z=scores.get(r["ticker"],{}).get(k)
            if z and candidate(r["base"]["detail"][field],z["points"],z,"Naver WICS staged peers","current same-source peer candidate; mixed-date ledger"):
                counts[k+"|new_slots"]+=1
        r["base"]=summarize_slots(r["base"]["detail"]);r["combined"]=combine(r["base"],r["leading"])
    n=len(ledger);counts["target_count"]=n
    cv=100*sum(z["weight"] for r in ledger for z in r["base"]["detail"].values() if z["factor"]=="valuation" and finite(z.get("points")))/(10*n)
    summary={"processed":len(rows),"total_with_peers":len(archived),"counts":dict(counts),"errors":dict(errors),"peer_results":dict(results),"stopped":stop,"valuation_candidate_coverage_pct":cv,"base_candidate_coverage_pct":sum(r["base"]["coverage_pct"] for r in ledger)/n,"official_integrated":False}
    write(OUT/"raw_records.json",rows);write(OUT/"score_records.json",scores);write(OUT/"integrated_candidates.json",ledger);write(OUT/"summary.json",summary);print("WICS RECOVERY SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
