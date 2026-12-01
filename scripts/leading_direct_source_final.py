"""Direct-source final recovery, without cross-provider corroboration.
Candidate-only. Accounting definitions, source dates and peer comparability still matter.
"""
import json,time,requests
from pathlib import Path
from collections import defaultdict,Counter
from datetime import date
from statistics import pstdev
from final_leading_model import finite,percentile
from leading_industry_consensus_cd import read,write
from leading_approved_alternatives import add,summarize_rows,slots_report
from leading_final_coverage_audit import report
from leading_true_cagr import fetch,annual_sales
from leading_industry_margin_recovery import annual_margins,combine as merge_margins
from leading_approved_special_v2 import pick
from leading_approved_classification_v4_rules import bank_ratio
from fundamental_candidate import select,number,derive
from metric_quality import source_check,account_check
from leading_fundamental_inputs import receipt_day
from collect import DART_KEY,download_corp_map
OUT=Path("audit-direct-source-final")
ORDINARY=(None,"operating_holding")
def amounts(raw,ids,labels,section="BS"):
    return pick(raw,(section,),ids,labels)
def ev_ebitda(raw,cap,scope):
    # Explicit gross interest-bearing debt aggregate (including lease obligations)
    # and unrestricted cash. Do not sum parent debt and its components.
    if not finite(cap) or cap<=0:return None
    debt=amounts(raw,("dart_TotalBorrowingsAndLeaseLiabilities","ifrs-full_BorrowingsAndLeaseLiabilities"),("차입금및리스부채","총차입금및리스부채","차입금과리스부채"))
    cash=amounts(raw,("ifrs-full_CashAndCashEquivalents","ifrs_CashAndCashEquivalents"),("현금및현금성자산",))
    op=select(raw,"op")
    da=amounts(raw,("ifrs-full_DepreciationAndAmortisationExpense","dart_DepreciationAndAmortization"),("감가상각비및무형자산상각비","감가상각및무형자산상각비"),"CF")
    fields=[debt,cash,op,da]
    # Consolidated EV also includes non-controlling interests when reported.
    if scope=="CFS":
        nci=amounts(raw,("ifrs-full_NoncontrollingInterests","ifrs_NoncontrollingInterests"),("비지배지분",))
        fields.append(nci)
    if not account_check(fields) or str(op.get("currency")).upper()!="KRW":return None
    x=[number(z,"thstrm_amount") for z in fields]
    if not all(finite(v) for v in x) or min(x[0],x[1],x[3])<0:return None
    ev=cap+x[0]-x[1]+(x[4] if scope=="CFS" else 0);ebitda=x[2]+x[3]
    if ev<=0 or ebitda<=0:return None
    return {"value":ev/ebitda,"enterprise_value":ev,"ebitda":ebitda,"accounts":[z["account_id"] for z in fields],"basis":"annual explicit combined borrowings and leases, cash, NCI, operating income + explicit D&A"}
def main():
    OUT.mkdir(exist_ok=True)
    rows=read("previous/candidates.json");obs=read("observations/observations.json")
    cutoff=date.fromisoformat(obs["asof"]);meta=read("replay-source/report.json");year=int(meta["year"])
    md={r["ticker"]:r for r in meta["records"]};models={r["ticker"]:r.get("financial_model") for r in rows};ids=set(models);assert len(ids)==len(rows)==290
    by={r["ticker"]:r for r in obs["stocks"]};peers={r["ticker"]:r for r in obs.get("comparison_peers",[]) if r["ticker"] not in ids}
    wr={r["ticker"]:r for r in read("wics/raw_records.json")}
    w={t:r.get("wics",{}).get("code") for t,r in wr.items()}
    pd=Path("reuse-peers/audit-wider-peers");pm={r["ticker"]:r for r in read(pd/"peers.json")}
    stamp=cutoff.strftime("%Y%m%d");caprows=read("data/history/"+stamp+".json");caps={r["ticker"]:r.get("market_cap") for r in caprows}
    before=report(rows);counts=Counter();added=Counter();session=requests.Session();stop=False;corpmap={};cache={}
    def miss(s):return s is not None and (not finite(s.get("points")) or s.get("policy_zero"))
    def g(t,model,scope,r):
        c=str(r.get("industry_code") or "")
        return [(kind,v,model,scope) for kind,v in (("WICS",w.get(t)),("KSIC",c if c.isdigit() and len(c)>=3 else None)) if v and scope in ("CFS","OFS")]
    need=defaultdict(set)
    for r in rows:
        t=r["ticker"];b=r["base"]["detail"];m=models[t];scope=md.get(t,{}).get("scope")
        for k in ("earnings_value","sales_cagr","margin_stability","net_interest_assets_pct"):
            if miss(b.get(k)):need[k].update(g(t,m,scope,by[t]))
    def load(t,y,scope,peer,online=False):
        nonlocal stop,corpmap
        key=(t,y,scope)
        if key in cache and (cache[key] is not None or not online):return cache[key]
        m=(pm if peer else md).get(t,{});corp=m.get("corp_code")
        p=(pd/"source-rows" if peer else Path("replay-source/source-rows"))/(t+".json")
        raw=read(p) if y==year and p.exists() else None
        prior=Path("prior/recovered-prior")/(t+".json")
        if y==year-1 and not peer and prior.exists():raw=read(prior)
        def valid(raw):
            if not source_check(raw,y,scope):return False
            d=receipt_day(str(raw[0]["rcept_no"]))
            return bool(d and date(y,12,31)<=d<=cutoff and all(not corp or str(z.get("corp_code") or corp)==corp for z in raw))
        if valid(raw):cache[key]=raw;return raw
        if online and DART_KEY and not stop and counts["dart_requests"]<220:
            try:
                if not corp:
                    if not corpmap:corpmap=download_corp_map()
                    corp=corpmap.get(t)
                if corp:
                    counts["dart_requests"]+=1;raw,err=fetch(session,corp,y,scope);stop=err=="stop"
                    if valid(raw):cache[key]=raw;return raw
            except (requests.RequestException,ValueError,TypeError,KeyError,RuntimeError):counts["dart_error"]+=1
            finally:time.sleep(.3)
        cache[key]=None;return None
    values=defaultdict(dict);pools=defaultdict(dict);deferred={}
    allrows={**peers,**{t:by[t] for t in ids}}
    def collect(t,online=False):
        r=allrows[t];peer=t not in ids;m=r.get("financial_model") if peer else models[t];scope="CFS" if peer else md.get(t,{}).get("scope")
        gs=g(t,m,scope,r);ks={k for k in need if any(x in need[k] for x in gs)}
        if not ks:return
        raw=load(t,year,scope,peer,online)
        if not raw:return
        e={"date":cutoff.isoformat(),"period":f"{year}-12","scope":scope,"source_ref":"OpenDART receipt "+str(raw[0]["rcept_no"])+"; KRX frozen market cap where applicable"}
        vals={}
        if "earnings_value" in ks and m in ORDINARY:
            z=derive(raw,year,scope,caps.get(t),m)
            for k in ("per","psr"):
                if finite(z.get(k,{}).get("value")):vals[k]={**e,**z[k]}
            ev=ev_ebitda(raw,caps.get(t),scope)
            if ev:vals["ev_ebitda"]={**e,**ev}
            if z.get("profit_state"):deferred[t]=z["profit_state"]
        if "sales_cagr" in ks:
            a=annual_sales(raw,year,scope,cutoff)
            if a:
                v=a["values"]
                if year in v and year-2 in v:
                    vals["two_year_cagr"]={**e,"value":100*((v[year]/v[year-2])**.5-1),"sales":v,"basis":"two elapsed years"}
                b=load(t,year-1,scope,peer,online)
                bb=annual_sales(b,year-1,scope,cutoff) if b else None
                if bb and a["currency"]==bb["currency"] and a["account"].replace("ifrs-full_","").replace("ifrs_","")==bb["account"].replace("ifrs-full_","").replace("ifrs_","") and year in v and year-3 in bb["values"]:
                    vals["three_year_cagr"]={**e,"value":100*((v[year]/bb["values"][year-3])**(1/3)-1),"source_ref":e["source_ref"]+"; "+bb["receipt"],"basis":"three elapsed years"}
        if "margin_stability" in ks and m in ORDINARY:
            a=annual_margins(raw,year,scope,cutoff);parts=[a] if a else []
            z=merge_margins(parts,year)
            if a and not z:
                b=load(t,year-1,scope,peer,online)
                bb=annual_margins(b,year-1,scope,cutoff) if b else None
                if bb:z=merge_margins(parts+[bb],year)
            if z:vals["margin_stability"]={**e,**z,"source_ref":"OpenDART receipts "+" ".join(z["receipts"])}
        if "net_interest_assets_pct" in ks and m in ("bank_group","direct_bank"):
            z=bank_ratio(raw,year,scope)
            if z:vals["net_interest_assets_pct"]={**e,**z}
        for k,z in vals.items():
            if not finite(z.get("value")):continue
            values[t][k]=z
            for key in gs:pools[k,key][t]=z["value"]
    for t in sorted(allrows):collect(t)
    # Prioritize missing targets, then sparse comparable peer pools.
    for t in sorted(ids):
        r=next(x for x in rows if x["ticker"]==t)
        if any(miss(r["base"]["detail"].get(k)) for k in need):collect(t,True)
    for t in sorted(peers):
        r=peers[t];gs=g(t,r.get("financial_model"),"CFS",r)
        if any(x in need[k] for x in gs for k in need) and len(values[t])<3:collect(t,True)
    # Exact three annual windows reconstructed from 12 reported quarters.
    qpath=Path("quarterly/quarterly_margin_candidates.json")
    if qpath.exists():
        for t,z in read(qpath).items():
            if t not in ids or models[t] not in ORDINARY or z.get("scope")!=md.get(t,{}).get("scope") or z.get("period")!=f"{year}-12" or not finite(z.get("value")):continue
            if len(z.get("annual_margins",[]))!=3 or not all(finite(v) for v in z["annual_margins"]):continue
            if abs(pstdev(z["annual_margins"])-z["value"])>1e-8:continue
            if "margin_stability" not in values[t]:
                values[t]["margin_stability"]={**z,"date":cutoff.isoformat(),"basis":"three annual operating margins reconstructed from 12 actual quarters"}
                for key in g(t,models[t],z["scope"],by[t]):pools["margin_stability",key][t]=z["value"]
                counts["quarterly_margin_reconstructed"]+=1
    for r in rows:
        t=r["ticker"];b=r["base"]["detail"];m=models[t];gs=g(t,m,md.get(t,{}).get("scope"),by[t])
        for slot,order in (("earnings_value",("per","ev_ebitda","psr")),("sales_cagr",("three_year_cagr","two_year_cagr")),("margin_stability",("margin_stability",)),("net_interest_assets_pct",("net_interest_assets_pct",))):
            z=b.get(slot)
            if not miss(z):continue
            for k in order:
                e=values[t].get(k)
                if not e:continue
                # PSR only where both the higher-priority measures are unavailable,
                # not merely where a valid EV has too few peers.
                if k=="psr" and ("per" in values[t] or "ev_ebitda" in values[t]):break
                for key in gs:
                    pool=pools[k,key];q=percentile(e["value"],list(pool.values()),k in ("per","ev_ebitda","psr","margin_stability"),3)
                    if q is None:continue
                    if add(z,z["weight"]*q,{**e,"peer_tickers":sorted(pool),"peer_group":key,"direct_source_no_crosscheck":True},k):added[slot]+=1;counts["admitted_"+k]+=1
                    break
                if not miss(z):break
    summarize_rows(rows)
    result={"before":before,"after":report(rows),"details":slots_report(rows),"added":dict(added),"counts":dict(counts),"official_integrated":False,"source_policy":"direct Naver/KRX/DART; no external corroboration; preserve period, accounting definitions, availability and comparable peer groups","note":"No holding-specific regulatory proxy, independent forecast, or KRX industry mapping invented. Explicit EV debt/D&A only. Mixed-date candidate ledger."}
    write(OUT/"summary.json",result);write(OUT/"candidates.json",rows);write(OUT/"derived_evidence.json",values)
    print("DIRECT SOURCE FINAL SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
