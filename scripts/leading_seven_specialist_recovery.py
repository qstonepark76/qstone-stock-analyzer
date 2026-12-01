"""Target missing securities regulatory ratios, never assign subsidiary data to holding company.
Only verified legal-entity matches and exact annual FISIS contracts are candidates.
"""
import os,json,time
from collections import defaultdict,Counter
from pathlib import Path
import requests
from final_leading_model import finite,percentile
from leading_specialist_expanded_replay import parse,norm,RULES
from leading_approved_classification_v4_rules import HOLDING_SECURITIES
from fisis_auto import DIRECT
from leading_industry_consensus_cd import read,write
from leading_full_score_preview import candidate,summarize_slots,combine
from leading_per_policy_a import summarize
from leading_final_coverage_audit import report
OUT=Path("audit-seven-specialist")
def legal(s):
    return norm(s).removesuffix('주') if str(s).strip().endswith(('(주)','㈜')) else norm(s)
def main():
    OUT.mkdir(exist_ok=True)
    rows=read("final/final_coverage_candidates.json");archive=read("expanded/records.json")
    securities=[r for r in rows if r.get("financial_model")=="securities"]
    metrics={"ncr_pct","regulatory_leverage_pct"}
    need={r["ticker"]:[k for k in metrics if k in r["base"]["detail"] and not finite(r["base"]["detail"][k].get("points"))] for r in securities}
    known=defaultdict(set);records=[];counts=Counter();blocked=[]
    for x in archive:
        if x.get("sector")=="F" and x.get("company") and x.get("name") and "[폐]" not in x["name"]:known[legal(x["name"])].add((x["company"],x["name"]))
        z=parse(x,"202512")
        if z and z["model"]=="securities":records.append(z)
    auth=os.getenv("FISIS_AUTH_KEY","").strip() or os.getenv("FISIS_API_KEY","").strip()
    endpoint="https://fisis.fss.or.kr/openapi/statisticsInfoSearch.json";session=requests.Session()
    for r in securities:
        t=r["ticker"]
        if not need[t]:continue
        if t in HOLDING_SECURITIES:
            blocked.append({"ticker":t,"name":r.get("name"),"missing":need[t],"reason":"holding group requires own group-level regulatory filing"});continue
        identities=known[legal(r.get("name"))]
        explicit={(cid,name) for cid,(ticker,model,name) in DIRECT.items() if ticker==t and model=="securities"}
        if explicit:identities=explicit
        if len(identities)!=1:
            identities={(x["company"],x["name"]) for x in archive if x.get("sector")=="F" and x.get("candidate_ticker")==t and x.get("company") and x.get("name") and "[폐]" not in x["name"] and legal(x["name"])==legal(r.get("name"))}
        if len(identities)!=1:
            blocked.append({"ticker":t,"name":r.get("name"),"missing":need[t],"reason":"unverified exact regulated legal identity"});continue
        cid,name=next(iter(identities))
        if not auth:
            blocked.append({"ticker":t,"name":name,"missing":need[t],"reason":"FISIS credential unavailable"});continue
        for (sector,table,account),rule in RULES.items():
            model,k,label,*_=rule
            if sector!="F" or k not in need[t]:continue
            try:
                res=session.get(endpoint,params={"lang":"kr","auth":auth,"financeCd":cid,"listNo":table,"accountCd":account,"term":"Y","startBaseMm":"202512","endBaseMm":"202512"},timeout=(5,20),allow_redirects=False)
                counts["http_"+str(res.status_code)]+=1
                if res.status_code in (401,403,429):raise RuntimeError("provider access stopped")
                if res.status_code!=200:continue
                body=res.json();payload=body.get("result",body)
                if not isinstance(payload,dict):continue
                z=parse({"sector":sector,"table":table,"account":account,"term":"Y","status":"received","company":cid,"name":name,"label":label,"candidate_ticker":t,"response":payload},"202512")
                if z:records.append({**z,"source_ref":"FISIS annual 202512 "+table+":"+account});counts["new_raw"]+=1
            except RuntimeError:break
            except (requests.RequestException,ValueError,TypeError):counts["request_error"]+=1
            finally:time.sleep(.5)
    groups=defaultdict(dict);conflicts=set()
    for z in records:
        key=(z["metric"],z["definition"]);cid=z["company"]
        if cid in groups[key] and groups[key][cid]["value"]!=z["value"]:conflicts.add((key,cid))
        groups[key][cid]=z
    for key,cid in conflicts:groups[key].pop(cid,None)
    before=report(rows)
    for r in securities:
        t=r["ticker"]
        if t in HOLDING_SECURITIES:continue
        for k in need[t]:
            for key,pool in groups.items():
                if key[0]!=k:continue
                match=[z for z in pool.values() if legal(z["name"])==legal(r.get("name")) or (z["company"] in DIRECT and DIRECT[z["company"]][:2]==(t,"securities") and legal(z["name"])==legal(DIRECT[z["company"]][2]))]
                if len(match)!=1:continue
                z=match[0];q=percentile(z["value"],[v["value"] for v in pool.values()],z["lower"],3)
                s=r["base"]["detail"][k]
                if q is not None and candidate(s,s["weight"]*q,{**z,"peer_count":len(pool)},"FISIS exact legal entity recovery","same annual regulatory definition"):counts[k+"_added"]+=1
                break
    for r in rows:
        r["base"]=summarize(r["base"]["detail"]);r["leading"]=summarize_slots(r["leading"]["detail"]);r["combined"]=combine(r["base"],r["leading"])
    after={k:sum(finite(r["base"]["detail"].get(k,{}).get("points")) for r in securities) for k in sorted(metrics)}
    result={"universe":len(securities),"before_counts":{k:sum(k not in need[r["ticker"]] for r in securities) for k in sorted(metrics)},"after_counts":after,"counts":dict(counts),"blocked":blocked,"before":before,"after":report(rows),"official_integrated":False}
    write(OUT/"summary.json",result);write(OUT/"specialist_candidates.json",rows);print("SEVEN SPECIALIST RECOVERY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
