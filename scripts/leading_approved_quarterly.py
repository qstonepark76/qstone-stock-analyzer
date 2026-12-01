"""Quarterly realized alternatives. DART filing date and exact 3-month IS values required.
Independent forecasts and original forecast metrics are not fabricated."""
from collections import defaultdict,Counter
from datetime import date
from pathlib import Path
from statistics import median,pstdev
import requests,time,json
from collect import DART_KEY
from fundamental_candidate import select,number,profit_change
from metric_quality import account_check,source_check
from leading_fundamental_inputs import receipt_day
from final_leading_model import finite,percentile
from leading_industry_consensus_cd import read,write
from leading_approved_alternatives import add,summarize_rows,slots_report
from leading_final_coverage_audit import report
OUT=Path("audit-approved-quarterly")
CODES={1:"11013",2:"11012",3:"11014",4:"11011"}
def main():
    OUT.mkdir(exist_ok=True)
    rows=read("annual/candidates.json");obs=read("observations/observations.json");cutoff=date.fromisoformat(obs["asof"])
    meta=read("replay-source/report.json");md={r["ticker"]:r for r in meta["records"]};year=cutoff.year
    by={r["ticker"]:r for r in obs["stocks"]};models={r["ticker"]:r.get("financial_model") for r in rows}
    wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")}
    cache={};counts=Counter();stop=False;s=requests.Session()
    def load(t,y,q):
        nonlocal stop
        key=(t,y,q)
        if key in cache:return cache[key]
        m=md.get(t,{});scope=m.get("scope");corp=m.get("corp_code")
        cache[key]=None
        if not DART_KEY or stop or not corp or scope not in ("CFS","OFS"):return None
        code=CODES[q];p=Path("replay-source/source-rows")/(t+".json")
        raw=None
        if q==4 and y==int(meta["year"]) and p.exists():raw=read(p)
        else:
            try:
                resp=s.get("https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",params={"crtfc_key":DART_KEY,"corp_code":corp,"bsns_year":y,"reprt_code":code,"fs_div":scope},timeout=(5,20),allow_redirects=False)
                counts["requests"]+=1
                if resp.status_code in (401,403,429):stop=True;return None
                if resp.status_code!=200:return None
                j=resp.json();status=str(j.get("status"))
                if status in ("010","011","012","020"):stop=True;counts["provider_stop"]+=1;return None
                if status!="000":counts["status_"+status]+=1;return None
                raw=j.get("list")
            except (requests.RequestException,ValueError,TypeError):counts["request_error"]+=1;return None
            finally:time.sleep(.35)
        if not isinstance(raw,list) or not raw:return None
        refs={str(x.get("rcept_no") or "") for x in raw}
        if len(refs)!=1 or any(str(x.get("reprt_code"))!=code or str(x.get("bsns_year"))!=str(y) or x.get("fs_div") not in (None,"",scope) or str(x.get("corp_code") or corp)!=corp for x in raw):return None
        ref=next(iter(refs));d=receipt_day(ref);end=date(y,3*q,31 if q in (1,4) else 30)
        if not d or not end<=d<=cutoff:return None
        op=select(raw,"op");sales=select(raw,"sales")
        if not account_check([op]):return None
        e={"op":number(op,"thstrm_amount"),"op_prev":number(op,"frmtrm_q_amount"),"op_ytd":number(op,"thstrm_add_amount"),"op_prev_ytd":number(op,"frmtrm_add_amount"),"scope":scope,"currency":op["currency"],"account":op["account_id"].replace("ifrs-full_","").replace("ifrs_",""),"receipt":ref,"available":d.isoformat()}
        if account_check([op,sales]):
            e.update(sales=number(sales,"thstrm_amount"),sales_ytd=number(sales,"thstrm_add_amount"),sales_account=sales["account_id"].replace("ifrs-full_","").replace("ifrs_",""))
        if q==4:e["op_prev"]=number(op,"frmtrm_amount")
        cache[key]=e;return e
    def same(*xs):return all(xs) and len({(x["scope"],x["currency"],x["account"]) for x in xs})==1
    values={};pools=defaultdict(dict);margin_pools=defaultdict(dict);margin={}
    # Full target universe for uniform separate quarterly proxy comparisons.
    for i,r in enumerate(rows,1):
        t=r["ticker"];q2=load(t,year,2);q3=load(t,year,3)
        if same(q2,q3):
            g2=profit_change(q2["op"],q2["op_prev"]);g3=profit_change(q3["op"],q3["op_prev"])
            if finite(g2) and finite(g3):
                e={"value":g3-g2,"q2_growth":g2,"q3_growth":g3,"scope":q3["scope"],"source_ref":"OpenDART receipts "+q2["receipt"]+" "+q3["receipt"],"date":cutoff.isoformat(),"period_end":f"{year}-09-30"}
                values[t]={"acceleration":e};g=(wics.get(t),models[t],q3["scope"])
                if g[0]:pools[g][t]=e["value"]
                if any(not finite(r["leading"]["detail"][k].get("points")) for k in ("forecast_persistence","earnings_surprise")):
                    q1=load(t,year,1)
                    if same(q1,q2,q3):
                        g1=profit_change(q1["op"],q1["op_prev"])
                        if finite(g1):
                            values[t]["persistence"]={**e,"value":100*sum(1 if x>0 else .5 if x==0 else 0 for x in (g2-g1,g3-g2))/2,"q1_growth":g1,"source_ref":e["source_ref"]+" "+q1["receipt"]}
                            # Actual vs prior realized trend, not an analyst surprise.
                            if all(finite(x) for x in (q1["op"],q1["op_prev"],q2["op"],q2["op_prev"],q3["op"],q3["op_prev"])):
                                expected=q3["op_prev"]+((q1["op"]-q1["op_prev"])+(q2["op"]-q2["op_prev"]))/2
                                z=profit_change(q3["op"],expected)
                                if finite(z):values[t]["trend_surprise"]={**e,"value":z,"benchmark":expected,"actual":q3["op"],"source_ref":e["source_ref"]+" "+q1["receipt"]}
        if i%25==0:print("QUARTERLY ALTERNATIVES PROGRESS",i,len(rows),dict(counts),flush=True)
    before=report(rows);added=Counter();forecast_candidates={}
    for r in rows:
        t=r["ticker"];l=r["leading"]["detail"];v=values.get(t,{});e=v.get("acceleration");scope=md.get(t,{}).get("scope")
        pool=pools.get((wics.get(t),models[t],scope),{})
        if e and len(pool)>=3:
            q=percentile(e["value"],list(pool.values()),False,3)
            if q is not None and add(l["op_revision_30d"],10*q,{**e,"peer_tickers":sorted(pool)},"quarterly operating profit growth acceleration"):added["op_revision_30d"]+=1
        if len(pool)>=3:
            # Peer median actual acceleration, fixed provisional scale; not forecast.
            a=median(pool.values());q=max(0,min(1,(a+40)/80))
            if add(l["industry_earnings_revision"],7*q,{"value":a,"peer_tickers":sorted(pool),"date":cutoff.isoformat(),"source_ref":"DART quarterly exact WICS operating profit acceleration","scope":scope},"industry actual earnings acceleration"):added["industry_earnings_revision"]+=1
        if v.get("persistence") and add(l["forecast_persistence"],8*v["persistence"]["value"]/100,v["persistence"],"quarterly realized improvement persistence"):added["forecast_persistence"]+=1
        if v.get("trend_surprise"):
            z=v["trend_surprise"];q=max(0,min(1,(z["value"]+40)/80))
            if add(l["earnings_surprise"],6*q,z,"actual vs prior operating profit trend"):added["earnings_surprise"]+=1
        # Seasonal naive annual model: preserve as unvalidated, never admit to base.
        if any(not finite(r["base"]["detail"][k].get("points")) for k in ("op_forecast_growth","earnings_revision")):
            q3=load(t,year,3);prior=load(t,year-1,4)
            if same(q3,prior) and all(finite(x) for x in (q3["op_ytd"],q3["op_prev_ytd"],prior["op"])):
                pred=q3["op_ytd"]+prior["op"]-q3["op_prev_ytd"]
                forecast_candidates[t]={"forecast":pred,"growth":profit_change(pred,prior["op"]),"source_ref":"OpenDART receipts "+q3["receipt"]+" "+prior["receipt"],"validation":"holdout required, not scored"}
        # 12 actual quarters: three nonoverlapping calendar-year windows.
        ms=r["base"]["detail"].get("margin_stability")
        if ms and not finite(ms.get("points")):
            es=[];annual_m=[]
            for y in range(year-3,year):
                qs=[load(t,y,q) for q in (1,2,3,4)]
                if not same(*qs) or len({x.get("sales_account") for x in qs})!=1 or not qs[0].get("sales_account"):break
                a,b,c,d=qs
                sa=[a.get("sales"),b.get("sales"),c.get("sales"),d.get("sales")];op=[a["op"],b["op"],c["op"],d["op"]]
                if not all(finite(x) for x in sa+op+[c.get("sales_ytd"),c.get("op_ytd")]):break
                # Check first three quarter sum against reported YTD; annual less YTD gives Q4.
                if abs(sum(sa[:3])-c["sales_ytd"])>max(1,abs(c["sales_ytd"])*1e-6) or abs(sum(op[:3])-c["op_ytd"])>max(1,abs(c["op_ytd"])*1e-6):break
                if min(*sa[:3],sa[3]-c["sales_ytd"],sa[3])<=0:break
                annual_m.append(100*op[3]/sa[3]);es.extend(qs)
            if len(annual_m)==3 and same(*es):
                margin[t]={"value":pstdev(annual_m),"scope":es[0]["scope"],"annual_margins":annual_m,"period":f"{year-1}-12","source_ref":"OpenDART receipts "+" ".join(x["receipt"] for x in es)}
    summarize_rows(rows);result={"universe":len(rows),"cutoff":cutoff.isoformat(),"before":before,"after":report(rows),"details":slots_report(rows),"added":dict(added),"collection_counts":dict(counts),"quarterly_acceleration_raw":len(values),"own_forecast_unvalidated":len(forecast_candidates),"twelve_quarter_margin_raw":len(margin),"official_integrated":False,"note":"Quarterly alternatives separate from original forecast values, provisional calibration. Own forecasts and twelve-quarter margin candidates pending validation/peer scoring; no official rank."}
    write(OUT/"summary.json",result);write(OUT/"candidates.json",rows);write(OUT/"quarterly_values.json",values);write(OUT/"own_forecast_candidates.json",forecast_candidates);write(OUT/"quarterly_margin_candidates.json",margin)
    print("APPROVED QUARTERLY SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
