"""Final eight gaps: targeted accounting windows and industry peer expansion.
Original-source Naver/KRX/DART accepted without cross-provider corroboration.
Candidate only; separate definitions and reporting periods; never invent missing inputs.
"""
import re,time,requests
from pathlib import Path
from collections import Counter,defaultdict
from datetime import date
from statistics import pstdev,median
from final_leading_model import finite,percentile
from leading_industry_consensus_cd import read,write
from leading_approved_alternatives import add,summarize_rows,slots_report
from leading_final_coverage_audit import report
from leading_fundamental_inputs import receipt_day
from fundamental_candidate import select,number
from metric_quality import account_check,source_check
from collect import DART_KEY,download_corp_map
from leading_approved_special_v2 import pick
from leading_approved_classification_v4_rules import bank_ratio
OUT=Path("audit-final-eight-accounting")
def cagr(a,b,n):
    return 100*((a/b)**(1/n)-1) if finite(a) and finite(b) and min(a,b)>0 and n in (2,3) else None
def main():
    OUT.mkdir(exist_ok=True);rows=read("previous/candidates.json");obs=read("observations/observations.json")
    cutoff=date.fromisoformat(obs["asof"]);year=cutoff.year-1
    meta=read("replay-source/report.json");assert int(meta["year"])==year
    md={r["ticker"]:r for r in meta["records"]};models={r["ticker"]:r.get("financial_model") for r in rows}
    targets={r["ticker"]:r for r in rows};assert len(targets)==290
    obsrows={r["ticker"]:r for r in obs["stocks"]}
    wr={r["ticker"]:r for r in read("wics/raw_records.json")}
    pd=Path("reuse-peers/audit-wider-peers");pm={r["ticker"]:r for r in read(pd/"peers.json")}
    peers={r["ticker"]:r for r in obs.get("comparison_peers",[]) if r["ticker"] not in targets}
    for t,r in wr.items():
        if t not in targets and t not in peers and r.get("peer_only") and "financial_model" in r:peers[t]=r
    allrows={**peers,**{t:obsrows[t] for t in targets}};before=report(rows);counts=Counter();added=Counter();gaps=Counter()
    cache={};stopped=False;corpmap={};s=requests.Session()
    def missing(t,f,k):
        z=targets[t][f]["detail"].get(k);return z is not None and (not finite(z.get("points")) or z.get("policy_zero"))
    def group(t):
        r=allrows[t];m=models[t] if t in models else r.get("financial_model")
        scope=md.get(t,{}).get("scope") if t in targets else pm.get(t,{}).get("scope") or "CFS"
        c=str(r.get("industry_code") or "");w=wr.get(t,{}).get("wics",{}).get("code")
        gs=[(k,v,m,scope) for k,v in (("WICS",w),("KSIC",c if c.isdigit() and len(c)>=3 else None)) if v and scope in ("CFS","OFS")]
        return m,scope,gs
    needs=defaultdict(set)
    for t in targets:
        m,scope,gs=group(t)
        for f,k in (("base","sales_cagr"),("base","margin_stability"),("base","net_interest_assets_pct"),("leading","industry_earnings_revision")):
            if missing(t,f,k):needs[k].update(gs)
    def load(t,y,q):
        nonlocal stopped,corpmap
        m,scope,gs=group(t);key=(t,y,q,scope)
        if key in cache:return cache[key]
        cache[key]=None
        if scope not in ("CFS","OFS"):return None
        peer=t not in targets;meta=(pm if peer else md).get(t,{})
        corp=meta.get("corp_code")
        if not corp:
            try:
                if not corpmap and DART_KEY and not stopped:corpmap=download_corp_map()
                corp=corpmap.get(t)
            except (requests.RequestException,ValueError,RuntimeError,KeyError):counts["corp_map_error"]+=1
        if not corp:return None
        code={1:"11013",2:"11012",3:"11014",4:"11011"}[q]
        p=(pd/"source-rows" if peer else Path("replay-source/source-rows"))/(t+".json")
        prior=Path("prior/recovered-prior")/(t+".json")
        raw=read(p) if q==4 and y==year and p.exists() else read(prior) if q==4 and y==year-1 and not peer and prior.exists() else None
        def valid(x):
            if not isinstance(x,list) or not x:return False
            refs={str(a.get("rcept_no") or "") for a in x}
            if len(refs)!=1:return False
            d=receipt_day(next(iter(refs)))
            return bool(d and date(y,12 if q==4 else 9,31 if q==4 else 30)<=d<=cutoff and all(str(a.get("bsns_year"))==str(y) and str(a.get("reprt_code"))==code and a.get("fs_div") in (None,"",scope) and str(a.get("corp_code") or corp)==corp for a in x))
        if not valid(raw):
            if not DART_KEY or stopped or counts["dart_requests"]>=480:return None
            try:
                h=s.get("https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",params={"crtfc_key":DART_KEY,"corp_code":corp,"bsns_year":y,"reprt_code":code,"fs_div":scope},timeout=(5,20),allow_redirects=False);counts["dart_requests"]+=1
                if h.status_code in (401,403,429):stopped=True;return None
                h.raise_for_status();j=h.json()
                if str(j.get("status")) in ("010","011","012","020"):stopped=True;return None
                raw=j.get("list") if str(j.get("status"))=="000" else None
            except (requests.RequestException,ValueError,TypeError):counts["dart_error"]+=1;return None
            finally:time.sleep(.25)
        if valid(raw):cache[key]=raw;return raw
        return None
    def val(t,y,q,field):
        raw=load(t,y,q)
        if not raw:return None
        a=select(raw,field)
        if not account_check([a]):return None
        cur=number(a,"thstrm_amount" if q in (1,4) else "thstrm_add_amount")
        prev=number(a,"frmtrm_amount" if q==4 else "frmtrm_q_amount" if q==1 else "frmtrm_add_amount")
        if not finite(cur):return None
        return {"current":cur,"previous":prev,"prior2":number(a,"bfefrmtrm_amount") if q==4 else None,"id":a["account_id"].replace("ifrs-full_","").replace("ifrs_",""),"currency":a["currency"],"receipt":str(a["rcept_no"])}
    def same(*xs):return all(xs) and len({(x["id"],x["currency"]) for x in xs})==1
    def ttm(t,y):
        a,b=val(t,y-1,4,"sales"),val(t,y,3,"sales")
        if not same(a,b) or not finite(b["previous"]):return None
        z=a["current"]+b["current"]-b["previous"]
        return (z,[a["receipt"],b["receipt"]],a["id"],a["currency"]) if z>0 else None
    values=defaultdict(dict);pools=defaultdict(dict)
    def put(t,k,v,refs,basis,extra=None):
        if not finite(v):return
        m,scope,gs=group(t)
        e={"value":v,"date":cutoff.isoformat(),"scope":scope,"basis":basis,"source_ref":"OpenDART receipts "+" ".join(sorted(set(refs))),**(extra or {})}
        values[t][k]=e
        for g in gs:pools[k,g][t]=v
    # Reuse published annual numbers first. Distinct peers use exact code and model.
    def collect(t,stage):
        m,scope,gs=group(t)
        ks={k for k,vs in needs.items() if any(g in vs for g in gs)}
        if not ks:return
        a=val(t,year,4,"sales")
        if a:
            p=[a["current"],a["previous"],a["prior2"]]
            if all(finite(x) and x>0 for x in p):
                put(t,"sales_acceleration",100*(p[0]/p[1]-p[1]/p[2]),[a["receipt"]],"annual sales growth acceleration, two comparable growth intervals",{"period":f"{year}-12"})
            if "margin_stability" in ks and m in (None,"operating_holding"):
                op=val(t,year,4,"op")
                if op and op["currency"]==a["currency"] and all(finite(x) for x in (a["current"],a["previous"],op["current"],op["previous"])) and min(a["current"],a["previous"])>0:
                    v=[100*op["current"]/a["current"],100*op["previous"]/a["previous"]]
                    put(t,"margin_two_year",pstdev(v),[a["receipt"],op["receipt"]],"two separate annual operating margins; confidence 0.85",{"period":f"{year}-12","margins":v})
        if "margin_stability" in ks and m in (None,"operating_holding") and "margin_two_year" not in values[t]:
            # Rebuild two equal fiscal windows from reported annual and YTD filings.
            # No fabricated Q4; use actual annual minus Q3 cumulative.
            margins=[];refs=[];signatures=[]
            for y in (year-1,year):
                sales=[val(t,y,q,"sales") for q in (1,2,3,4)]
                ops=[val(t,y,q,"op") for q in (1,2,3,4)]
                if not same(*sales) or not same(*ops) or sales[0]["currency"]!=ops[0]["currency"]:break
                sa=[z["current"] for z in sales];op=[z["current"] for z in ops]
                if not all(sa[i]>sa[i-1] for i in range(1,4)) or sa[0]<=0:break
                signatures.append((sales[0]["id"],ops[0]["id"],sales[0]["currency"]))
                margins.append(100*op[-1]/sa[-1]);refs.extend(z["receipt"] for z in sales+ops)
            if len(margins)==2 and len(set(signatures))==1:
                put(t,"margin_two_year",pstdev(margins),refs,"eight quarterly actual periods aggregated into two fiscal years; confidence 0.85",{"period":f"{year}-12","margins":margins})
        if "sales_cagr" in ks and stage=="ttm":
            end=ttm(t,year+1)
            if end:
                for n in (3,2):
                    start=ttm(t,year+1-n)
                    if start and start[2:]==end[2:]:
                        put(t,f"ttm_cagr_{n}",cagr(end[0],start[0],n),start[1]+end[1],f"{n} elapsed years; same September TTM endpoint",{"period":f"{year+1}-09","sales_start":start[0],"sales_end":end[0]})
        if "net_interest_assets_pct" in ks and m in ("bank_group","direct_bank"):
            raw=load(t,year,4)
            if raw:
                z=bank_ratio(raw,year,scope)
                if z:put(t,"net_interest_assets",z["value"],[str(raw[0]["rcept_no"])],"annual net interest income / average total assets")
                # Explicit NIM account only, not a fabricated proxy. Separate peer group.
                n=pick(raw,("IS","CIS","BS"),("dart_NetInterestMargin",),("순이자마진","순이자마진(NIM)"))
                v=number(n,"thstrm_amount")
                if isinstance(n,dict) and str(n.get("currency") or "").strip() in ("%","percent") and finite(v) and 0<=v<=20:
                    put(t,"nim_pct",v,[str(n["rcept_no"])],"published annual NIM percentage; different denominator")
    needed_targets=[t for t in sorted(targets) if any(missing(t,f,k) for f,k in (("base","sales_cagr"),("base","margin_stability"),("base","net_interest_assets_pct"),("leading","industry_earnings_revision")))]
    # Target missing filings first, then comparable peers. Cap calls.
    for t in needed_targets:collect(t,"ttm")
    for t in sorted(allrows):
        if t not in needed_targets:collect(t,"annual")
    sparse=set()
    for t in needed_targets:
        if missing(t,"base","sales_cagr"):sparse.update(group(t)[2])
    for t in sorted(allrows):
        if t not in needed_targets and any(g in sparse for g in group(t)[2]):collect(t,"ttm")
    for t in needed_targets:
        r=targets[t];m,scope,gs=group(t)
        for f,slot,options in (("base","sales_cagr",("ttm_cagr_3","ttm_cagr_2")),("base","margin_stability",("margin_two_year",)),("base","net_interest_assets_pct",("net_interest_assets","nim_pct")),("leading","industry_earnings_revision",("sales_acceleration",))):
            if not missing(t,f,slot):continue
            for k in options:
                for g in gs:
                    pool=pools[k,g]
                    if slot=="industry_earnings_revision":
                        if len(pool)<5:continue
                        v=median(pool.values());q=max(0,min(1,.5+v/80));ev={"value":v,"date":cutoff.isoformat(),"scope":scope,"basis":"same exact industry sales growth acceleration; not earnings forecast","source_ref":"OpenDART annual peer receipts","peer_evidence":{p:values[p][k] for p in pool}}
                    else:
                        ev=values[t].get(k)
                        if not ev:continue
                        q=percentile(ev["value"],list(pool.values()),k=="margin_two_year",3)
                        if q is None:continue
                        if k=="margin_two_year":q=.5+.85*(q-.5)
                    z=r[f]["detail"][slot]
                    if add(z,z["weight"]*q,{**ev,"peer_tickers":sorted(pool),"peer_group":g},k):added[slot]+=1;counts["admitted_"+k]+=1
                    break
                if not missing(t,f,slot):break
            if missing(t,f,slot):gaps[slot]+=1
    # Upper industry pool proposal only: a shared KSIC prefix is not an
    # economic-similarity proof. Record the candidate for explicit review.
    parent_review={}
    for t in needed_targets:
        if not missing(t,"leading","industry_earnings_revision"):continue
        m,scope,gs=group(t);c=str(allrows[t].get("industry_code") or "")
        if not c.isdigit() or len(c)<3:continue
        pool={p:v["sales_acceleration"] for p,v in values.items() if "sales_acceleration" in v and group(p)[:2]==(m,scope) and str(allrows[p].get("industry_code") or "").startswith(c[:2])}
        if len(pool)>=5:parent_review[t]={"peer_tickers":sorted(pool),"peer_wics":{p:wr.get(p,{}).get("wics") for p in pool},"reason":"business mix and cyclical exposure review required; not scored"}
    write(OUT/"parent_review.json",parent_review)
    counts["parent_review_candidates"]=len(parent_review)
    summarize_rows(rows)
    result={"before":before,"after":report(rows),"details":slots_report(rows),"added":dict(added),"counts":dict(counts),"remaining":dict(gaps),"official_integrated":False,"note":"Annual/TTM derived alternatives; exact WICS/KSIC and same model/scope. Parent industry similarity not inferred from broad code. No cross-source corroboration."}
    write(OUT/"summary.json",result);write(OUT/"candidates.json",rows);write(OUT/"evidence.json",values)
    print("FINAL EIGHT ACCOUNTING SUMMARY",__import__("json").dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
