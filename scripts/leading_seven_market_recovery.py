"""Seven-priority recovery: targeted KIS valuation and exact-WICS price peers.
Candidate evidence only: KIS current PER is separate from frozen price snapshot.
No orders; no undocumented EPS basis treated as trailing-four-quarter EPS.
"""
import os,json,time,re
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta
from statistics import median
from final_leading_model import finite,percentile,curve
from leading_market_inputs import HOST,session_rows
from collect import kis_access_token,kis_request_with_retry
from leading_full_score_preview import candidate,summarize_slots,combine
from leading_per_policy_a import summarize
from leading_final_coverage_audit import report
from leading_industry_consensus_cd import read,write

OUT=Path("audit-seven-market")
def main():
    OUT.mkdir(exist_ok=True)
    rows=read("final/final_coverage_candidates.json");p=read("observations/observations.json")
    wr=read("wics/raw_records.json");by={r["ticker"]:r for r in wr}
    targets={r["ticker"]:r for r in rows};assert len(targets)==290
    gaps={}
    for r in rows:
        t=r["ticker"]
        gaps[t]={kind:[k for k,z in r[kind]["detail"].items() if not finite(z.get("points")) and not z.get("policy_zero")] for kind in ("base","leading")}
    write(OUT/"remaining_gaps.json",gaps)
    wics={t:z.get("wics",{}).get("code") for t,z in by.items()}
    models={t:r.get("financial_model") for t,r in targets.items()}
    for t,r in by.items():models.setdefault(t,r.get("financial_model"))
    needper={t for t,g in gaps.items() if "earnings_value" in g["base"]}
    needprice={t for t,g in gaps.items() if "industry_relative_return" in g["leading"]}
    per_groups={(wics.get(t),models[t]) for t in needper if wics.get(t)}
    price_groups={wics.get(t) for t in needprice if wics.get(t)}
    per_ids=sorted(needper)+sorted({t for t in by if (wics.get(t),models.get(t)) in per_groups}-needper)
    peer_ids=sorted(t for t in by if t not in targets and wics.get(t) in price_groups)
    key=os.getenv("KIS_APP_KEY","").strip();secret=os.getenv("KIS_APP_SECRET","").strip()
    if not key or not secret:raise RuntimeError("Missing KIS credentials")
    token=os.getenv("QSTONE_KIS_SESSION_TOKEN","").strip() or kis_access_token(key,secret);headers={"authorization":"Bearer "+token,"appkey":key,"appsecret":secret,"custtype":"P"}
    counts=Counter();stopped=False
    def get(path,tr,t,extra=None):
        nonlocal stopped
        if stopped or not re.fullmatch(r"[0-9A-Z]{6}",t):return {}
        try:
            import requests
            response=requests.get(HOST+path,headers=dict(headers,tr_id=tr),params={"FID_COND_MRKT_DIV_CODE":"J","FID_INPUT_ISCD":t,**(extra or {})},timeout=(5,20),allow_redirects=False)
            if response.status_code in (401,403,429):stopped=True;counts["http_"+str(response.status_code)]+=1;return {}
            response.raise_for_status();r=response.json()
            if str(r.get("rt_cd"))!="0":counts["provider_error"]+=1;return {}
            return r
        except Exception as e:counts[type(e).__name__]+=1;return {}
        finally:time.sleep(.7)
    def number(x):
        try:v=float(str(x).replace(",",""));return v if finite(v) else None
        except (TypeError,ValueError):return None
    snap={};tz=timezone(timedelta(hours=9));day=datetime.now(tz).date().isoformat()
    for t in per_ids[:467]:
        r=get("inquire-price","FHKST01010100",t).get("output",{})
        if not isinstance(r,dict) or not r or (r.get("stck_shrn_iscd") and str(r["stck_shrn_iscd"])!=t):continue
        per,eps,px=map(number,(r.get("per"),r.get("eps"),r.get("stck_prpr")))
        if datetime.now(tz).date().isoformat()!=day:break
        if not finite(px) or px<=0:continue
        # No zero PER admitted. A negative EPS is diagnostic pending basis verification.
        snap[t]={"per":per,"eps":eps,"price":px,"observed_on":day,"source_ref":"KIS inquire-price FHKST01010100","basis":"provider current PER; EPS period unspecified","wics":wics.get(t),"model":models[t]}
    pool=defaultdict(dict)
    for t,z in snap.items():
        if finite(z["per"]) and z["per"]>0 and z["wics"]:pool[z["wics"],z["model"]][t]=z["per"]
    recovered={}
    for t in needper:
        z=snap.get(t,{})
        if not finite(z.get("per")) or z["per"]<=0 or not z.get("wics"):continue
        peers=pool[z["wics"],z["model"]];q=percentile(z["per"],list(peers.values()),True,3)
        if q is not None:recovered[t]={**z,"candidate_points":5*q,"peer_count":len(peers),"peer_tickers":sorted(peers)}
    write(OUT/"current_per_candidates.json",{"observed_on":day,"candidates":recovered,"raw_fields":snap,"not_admitted_to_frozen":True})
    asof=p["asof"];stamp=asof.replace("-","")
    days=sorted(x.stem for x in Path("data/index_history").glob("*.json") if x.stem.isdigit() and x.stem<=stamp)[-21:]
    prices=defaultdict(dict);bench=None
    if len(days)==21 and days[-1]==stamp:
        a,b=[read("data/index_history/"+d+".json").get("close") for d in (days[0],days[-1])]
        if finite(a) and finite(b) and min(a,b)>0:bench=100*(b/a-1)
    for r in p["stocks"]+p.get("comparison_peers",[]):
        t=r["ticker"];z=r.get("metrics",{}).get("momentum_20d",{})
        if not r.get("excluded") and wics.get(t) and z.get("verified") is True and z.get("asof")==asof and finite(z.get("value")):prices[wics[t]][t]=z["value"]
    for t in peer_ids:
        if bench is None:break
        if t in prices[wics[t]]:continue
        if len(prices[wics[t]])>=5:continue
        z=get("inquire-daily-itemchartprice","FHKST03010100",t,{"FID_INPUT_DATE_1":days[0],"FID_INPUT_DATE_2":stamp,"FID_PERIOD_DIV_CODE":"D","FID_ORG_ADJ_PRC":"0"})
        data=session_rows(z.get("output2") or [],("stck_clpr",),set(days))
        if all(d in data and data[d][0]>0 for d in days):
            prices[wics[t]][t]=100*(data[days[-1]][0]/data[days[0]][0]-1);counts["peer_prices_added"]+=1
    before=report(rows)
    for t in needprice:
        peers=prices.get(wics.get(t),{})
        if bench is None or len(peers)<3:continue
        v=median(peers.values())-bench;s=targets[t]["leading"]["detail"]["industry_relative_return"]
        e={"value":v,"date":asof,"peer_count":len(peers),"peer_tickers":sorted(peers),"source_ref":"KIS adjusted daily prices + frozen KOSPI + exact WICS","basis":"same 20 trading sessions; peer median minus index"}
        if candidate(s,s["weight"]*curve("industry_relative_return",v),e,"seven priority price peer extension","frozen trading dates; acquisition later"):counts["industry_price_added"]+=1
    for r in rows:
        r["base"]=summarize(r["base"]["detail"]);r["leading"]=summarize_slots(r["leading"]["detail"]);r["combined"]=combine(r["base"],r["leading"])
    result={"before":before,"after":report(rows),"counts":dict(counts),"per_gap_count":len(needper),"per_new_current_candidates":len(recovered),"per_current_date":day,"per_not_integrated":True,"official_integrated":False}
    write(OUT/"summary.json",result);write(OUT/"market_candidates.json",rows);print("SEVEN MARKET RECOVERY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
