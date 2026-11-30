"""Offline A/B replay: 5 vs 3 total comparable issuers including target.
Only valuation and industry-relative slots affected, all other slots unchanged.
No live model change, no source cross-check, no rank or deployment.
"""
import json
from pathlib import Path
from collections import Counter
import final_leading_model as model
import leading_direct_valuation_hierarchy as val
from leading_full_score_preview import candidate,summarize_slots,combine
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
p=read("base/observations.json");raw=read("direct/records.json");old=read("expanded/integrated_candidates.json")
if len(old)!=290:raise ValueError("universe mismatch")
def trial(n):
    model.MIN_PEERS=n
    val.MIN_PEERS=n
    frozen=model.evaluate(p)
    a={r["ticker"]:r for r in frozen["records"] if not r["excluded"]}
    _,rows=val.evaluate_rows(raw);b={r["ticker"]:r["valuation"] for r in rows}
    return a,b
a5,b5=trial(5);a3,b3=trial(3)
out=Path("audit-peer-threshold");out.mkdir(exist_ok=True)
changes=Counter();summary={}
for n,a,b in ((5,a5,b5),(3,a3,b3)):
    data=read("expanded/integrated_candidates.json")
    for r in data:
        t=r["ticker"];slots=r["base"]["detail"]
        for k,z in a[t]["base"]["detail"].items():
            if z["factor"] not in ("valuation","industry_relative"):continue
            if candidate(slots.get(k),z.get("points"),z,"archived same-source peer replay","minimum comparable group size "+str(n)):
                changes[str(n)+"|"+k]+=1
        for k,z in b[t].items():
            if candidate(slots.get({"per":"earnings_value","pbr":"book_value"}[k]),z.get("points"),z,"archived Naver peer replay","minimum comparable group size "+str(n)):
                changes[str(n)+"|"+k]+=1
        r["base"]=summarize_slots(slots);r["combined"]=combine(r["base"],r["leading"])
    factors={}
    for factor in ("valuation","industry_relative"):
        slots=[z for r in data for z in r["base"]["detail"].values() if z["factor"]==factor]
        factors[factor]=100*sum(z["weight"] for z in slots if model.finite(z.get("points")))/sum(z["weight"] for z in slots)
    summary[str(n)]={"factor_coverage_pct":factors,"coverage_pct":{k:sum(r[k]["coverage_pct"] for r in data)/len(data) for k in ("base","leading","combined")},"complete_candidates":sum(r["base"]["candidate_all_slots_filled"] for r in data),"direct_naver_per":sum(model.finite(z["per"]["points"]) for z in b.values()),"direct_naver_pbr":sum(model.finite(z["pbr"]["points"]) for z in b.values())}
    (out/(str(n)+".json")).write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
result={"universe":290,"groups_include_target":True,"results":summary,"new_slots":dict(changes),"note":"coverage-only comparison with archived mixed-date inputs. Minimum 3 means target plus two other issuers. No changes to approved live policy, weights or existing points; no official rank."}
(out/"summary.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
print("PEER THRESHOLD COMPARISON",json.dumps(result,ensure_ascii=False),flush=True)
