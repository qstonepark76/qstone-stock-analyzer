"""Chronological forecast holdout, candidate integrity and date audit.
No cross-provider checks for Naver, KRX or DART. No retrospective rank.
"""
import json,time,requests
from pathlib import Path
from collections import Counter,defaultdict
from datetime import date,timedelta
from statistics import mean
from final_leading_model import finite
from leading_industry_consensus_cd import read,write
from leading_approved_alternatives import add,summarize_rows,slots_report
from leading_final_coverage_audit import report
from fundamental_candidate import select,number,profit_change
from metric_quality import account_check
from leading_fundamental_inputs import receipt_day
from forecast_score_policy import forecast_fraction
from collect import DART_KEY
OUT=Path("audit-final-eight-forecast")
def main():
    OUT.mkdir(exist_ok=True)
    rows=read("previous/candidates.json");obs=read("observations/observations.json");cutoff=date.fromisoformat(obs["asof"]);year=cutoff.year
    md={r["ticker"]:r for r in read("replay-source/report.json")["records"]}
    before=report(rows);counts=Counter();added=Counter();s=requests.Session();stop=False;cache={}
    def filing(t,y,q):
        nonlocal stop
        key=(t,y,q)
        if key in cache:return cache[key]
        cache[key]=None;m=md.get(t,{});corp=m.get("corp_code");scope=m.get("scope")
        if not corp or scope not in ("CFS","OFS"):return None
        code={2:"11012",3:"11014",4:"11011"}[q]
        p=Path("replay-source/source-rows")/(t+".json")
        if q==4 and y==year-1 and p.exists():raw=read(p)
        else:
            if stop or not DART_KEY or counts["dart_requests"]>=720:return None
            try:
                resp=s.get("https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",params={"crtfc_key":DART_KEY,"corp_code":corp,"bsns_year":y,"reprt_code":code,"fs_div":scope},timeout=(5,20),allow_redirects=False);counts["dart_requests"]+=1
                if resp.status_code in (401,403,429):stop=True;return None
                resp.raise_for_status();j=resp.json()
                if str(j.get("status")) in ("010","011","012","020"):stop=True;return None
                if str(j.get("status"))!="000":return None
                raw=j.get("list")
            except (requests.RequestException,ValueError,TypeError):counts["dart_error"]+=1;return None
            finally:time.sleep(.3)
        if not isinstance(raw,list) or not raw:return None
        refs={str(x.get("rcept_no") or "") for x in raw}
        if len(refs)!=1 or any(str(x.get("reprt_code"))!=code or str(x.get("bsns_year"))!=str(y) or str(x.get("corp_code") or corp)!=corp or x.get("fs_div") not in (None,"",scope) for x in raw):return None
        ref=next(iter(refs));d=receipt_day(ref);end=date(y,3*q,31 if q==4 else 30)
        if not d or not end<=d<=cutoff:return None
        # Historical Q2/Q3 files corrected after the simulated date are withheld.
        out={"date":d.isoformat(),"receipt":ref,"scope":scope}
        for k,field in (("op","op"),("net","owner_net" if scope=="CFS" else "net")):
            a=select(raw,field)
            if not account_check([a]):continue
            curr=number(a,"thstrm_amount" if q==4 else "thstrm_add_amount")
            prev=number(a,"frmtrm_amount" if q==4 else "frmtrm_add_amount")
            if all(finite(x) for x in (curr,prev)):out[k]={"current":curr,"previous":prev,"account":a["account_id"].replace("ifrs-full_","").replace("ifrs_",""),"currency":a["currency"]}
        cache[key]=out;return out
    def forecast(t,y,q,k):
        a,b=filing(t,y-1,4),filing(t,y,q)
        if not a or not b or k not in a or k not in b:return None
        # Explicit, fixed simulated cutoffs after ordinary filing deadlines.
        cut=date(y,8,31) if q==2 else date(y,11,24)
        if max(date.fromisoformat(a["date"]),date.fromisoformat(b["date"]))>min(cut,cutoff) or a["scope"]!=b["scope"]:return None
        x,z=a[k],b[k]
        if (x["account"],x["currency"])!=(z["account"],z["currency"]):return None
        return {"prediction":z["current"]+x["current"]-z["previous"],"baseline":x["current"],"source_ref":"OpenDART receipts "+a["receipt"]+" "+b["receipt"],"date":cut.isoformat(),"scope":a["scope"],"account":x["account"],"currency":x["currency"]}
    def missing(r,k):
        z=r["base"]["detail"][k];return not finite(z.get("points")) or z.get("policy_zero")
    prior=read("prior-holdout/holdout.json")
    old_issuers={x["ticker"] for x in prior["trials"]}
    # Fixed deterministic independent issuer sample; no score replacement.
    independent=set(sorted(r["ticker"] for r in rows if r["ticker"] not in old_issuers)[:24])
    trials={};validation=defaultdict(list);current={};independent_validation=defaultdict(list)
    for r in rows:
        t=r["ticker"]
        for slot,k in (("op_forecast_growth","op"),("earnings_revision","net")):
            if not missing(r,slot) and t not in independent:continue
            pairs=[]
            for y in (year-2,year-1):
                a=forecast(t,y,3,k);b=filing(t,y,4)
                if not a or not b or k not in b:continue
                z=b[k]
                if (a["scope"],a["account"],a["currency"])!=(b["scope"],z["account"],z["currency"]):continue
                if date.fromisoformat(b["date"])<=date.fromisoformat(a["date"]):continue
                actual=z["current"];den=max(abs(actual)+abs(a["baseline"]),1)
                row={"ticker":t,"year":y,"model_error":abs(a["prediction"]-actual)/den,"baseline_error":abs(a["baseline"]-actual)/den,"forecast":a,"actual":actual,"actual_receipt":b["receipt"]}
                if k=="net":
                    prior=forecast(t,y,2,k)
                    if not prior or any(prior[x]!=a[x] for x in ("scope","account","currency")):continue
                    row["previous_forecast"]=prior;row["revision_improved_error"]=abs(a["prediction"]-actual)<=abs(prior["prediction"]-actual)
                pairs.append(row);validation[k].append(row)
                if t in independent:independent_validation[k].append(row)
            trials[t,slot]=pairs
            if not missing(r,slot):continue
            a=forecast(t,year,3,k)
            if a:
                if k=="op":v=profit_change(a["prediction"],a["baseline"])
                else:
                    b=forecast(t,year,2,k)
                    if not b or any(a[x]!=b[x] for x in ("scope","account","currency")):continue
                    v=profit_change(a["prediction"],b["prediction"]);a["previous_forecast"]=b
                if finite(v):current[t,slot]={**a,"value":v,"period_end":f"{year}-12-31","source_kind":"own_model"}
    # Conservative fixed candidate gate: both chronological years per issuer,
    # model no worse than prior-year baseline in both; pooled holdout >=20
    # observations across >=10 issuers and strictly lower mean normalized error.
    # Net revision additionally must reduce annual prediction error in both folds.
    metrics={}
    for k,vs in validation.items():
        n=len(vs);a=mean(x["model_error"] for x in vs);b=mean(x["baseline_error"] for x in vs)
        metrics[k]={"n":n,"issuers":len({x["ticker"] for x in vs}),"model_mae_normalized":a,"baseline_mae_normalized":b,"gate":n>=20 and len({x["ticker"] for x in vs})>=10 and a<b}
    independent_metrics={}
    for k,vs in independent_validation.items():
        n=len(vs);a=mean(x["model_error"] for x in vs);b=mean(x["baseline_error"] for x in vs)
        independent_metrics[k]={"n":n,"issuers":len({x["ticker"] for x in vs}),"model_mae_normalized":a,"baseline_mae_normalized":b,"gate":n>=20 and len({x["ticker"] for x in vs})>=10 and a<b}
    for r in rows:
        t=r["ticker"]
        for slot,k in (("op_forecast_growth","op"),("earnings_revision","net")):
            p=trials.get((t,slot),[]);e=current.get((t,slot))
            if not e or len(p)!=2 or not metrics.get(k,{}).get("gate") or not independent_metrics.get(k,{}).get("gate") or not all(x["model_error"]<=x["baseline_error"] and (k!="net" or x.get("revision_improved_error")) for x in p):continue
            # Candidate only: holdout screen, not independently validated investment alpha.
            e={**e,"validation":p,"pooled_holdout":metrics[k],"confidence":.8,"model_version":"seasonal-naive-holdout-v1","source_ref":e["source_ref"],"qualification":"two chronological annual holdouts; provisional model score"}
            if add(r["base"]["detail"][slot],2*forecast_fraction(slot,e["value"],"own_model"),e,"own forecast chronological holdout"):added[slot]+=1
    summarize_rows(rows)
    # Integrity checks and date audit, with original and alternative evidence distinguished.
    date_counts=Counter();issues=[];alternative=Counter()
    for r in rows:
        for family in ("base","leading"):
            slots=r[family]["detail"];assert sum(z["weight"] for z in slots.values())==100
            for k,z in slots.items():
                if z.get("policy_zero"):continue
                if not finite(z.get("points")):continue
                if not 0<=z["points"]<=z["weight"]+1e-6:issues.append([r["ticker"],family,k,"points_outside_weight"])
                ev=z.get("evidence") or {}
                if z.get("alternative_metric"):
                    alternative[family+"|"+k]+=1
                    if not z.get("source_ref"):issues.append([r["ticker"],family,k,"missing_alternative_source"])
                    if ev.get("peer_tickers") and len(set(ev["peer_tickers"]))<3:issues.append([r["ticker"],family,k,"peer_count"])
                stamp=ev.get("date") or ev.get("asof") or z.get("snapshot_date")
                try:d=date.fromisoformat(str(stamp)[:10])
                except (ValueError,TypeError):date_counts["unknown"]+=1;continue
                date_counts["after_frozen_cutoff" if d>cutoff else "at_cutoff" if d==cutoff else "before_cutoff"]+=1
    result={"before":before,"after":report(rows),"details":slots_report(rows),"added":dict(added),"counts":dict(counts),"forecast_holdout":metrics,"independent_holdout":independent_metrics,"date_audit":dict(date_counts),"alternative_counts":dict(alternative),"integrity_issues":issues,"official_integrated":False,"investment_predictive_validation":"not completed: common-date historical ranks and future adjusted returns required","note":"Direct published data used without corroboration. Holdout dates enforce no later filings. Annual earnings forecast diagnostic is not stock return validation; mixed archived dates and missing timestamps remain deployment blockers."}
    write(OUT/"summary.json",result);write(OUT/"candidates.json",rows);write(OUT/"holdout.json",{"trials":[{"ticker":t,"slot":k,"folds":v} for (t,k),v in trials.items()],"current":[{"ticker":t,"slot":k,**v} for (t,k),v in current.items()]})
    print("FINAL EIGHT FORECAST SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
