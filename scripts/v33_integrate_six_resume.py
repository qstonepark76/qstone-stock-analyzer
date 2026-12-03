"""Combine successful disjoint recovery lanes against immutable base.
Recompute new points from evidence fractions, verify original slots preserved.
No official recommendation or release.
"""
import json
from collections import Counter,defaultdict
from statistics import mean
from pathlib import Path
from v33_unified_sources import read,write
from v33_official_score_contract import aggregate,combine,finite,FAMILIES,rank_and_grade
from v33_official_readiness import expected
LANES={
 "quarterly":{"leading|op_revision_30d","leading|forecast_persistence","leading|earnings_surprise"},
 "price":{"leading|revision_price_gap"},
 "valuation":{"base|earnings_value","base|book_value"},
 "regulatory":{"base|cet1_pct","base|npl_pct","base|ncr_pct","base|regulatory_leverage_pct","base|net_interest_assets_pct"},
}
def main():
    prior=read("base/summary.json");rows=read("base/records.json");by={r["ticker"]:r for r in rows};stamp=prior["asof"]
    assert len(by)==len(rows)==288 and len({r["corp_code"] for r in rows})==288
    counts=Counter();details={};seen=set()
    for lane,allowed in LANES.items():
        s=read(lane+"/summary.json");ev=read(lane+"/new_evidence.json")
        assert s["asof"]==stamp and s["universe"]==len(rows) and s["lane"]==lane and s["base_archive_run"]==46834845468 and not s["official_ranking"]
        assert all(abs(s["before"][f]-prior["actual_coverage"][f])<1e-8 for f in FAMILIES)
        details[lane]={"counts":s["counts"],"errors":s["errors"],"dart_stopped":s["dart_stopped"],"kis_stopped":s["kis_stopped"]}
        for t,slots in ev.items():
            assert t in by
            for key,v in slots.items():
                assert key in allowed and (t,key) not in seen
                f,k=key.split("|");z=by[t][f]["detail"][k];e=v["evidence"];q=v["fraction"]
                assert not finite(z["points"]) or z.get("policy_zero")
                assert finite(q) and 0<=q<=1 and finite(e["value"]) and e.get("source_ref") and e["source_cutoff"]==stamp
                z.update(points=round(z["weight"]*q,6),policy_zero=False,policy_points=None,status="raw-source alternative diagnostic",source_ref=e["source_ref"],evidence=e,alternative_metric=v["method"])
                seen.add((t,key));counts[key]+=1
    slot_counts=defaultdict(Counter);factor_counts=defaultdict(Counter)
    for r in rows:
        for f in ("base","leading"):
            d=r[f]["detail"];weights={k:(g,w) for g,ks in expected(r["financial_model"],f).items() for k,w in ks.items()}
            assert set(d)==set(weights)
            for k,z in d.items():
                assert (z["factor"],z["weight"])==weights[k]
                c=slot_counts[f+"|"+k];c["total"]+=1;c["actual"]+=int(finite(z["points"]));c["policy_zero"]+=int(bool(z.get("policy_zero")))
                fc=factor_counts[f+"|"+z["factor"]];fc["total_weight"]+=z["weight"];fc["actual_weight"]+=z["weight"] if finite(z["points"]) else 0
            r[f]=aggregate(d)
        r["combined"]=combine(r["base"],r["leading"])
    actual={f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES}
    policy={f:mean(r[f]["policy_coverage"] for r in rows) for f in FAMILIES}
    assert all(actual[f]+1e-8>=prior["actual_coverage"][f] for f in FAMILIES)
    priority={k:{"before":prior["slots"][k],"after":dict(slot_counts[k]),"added":counts[k]} for allowed in LANES.values() for k in sorted(allowed)}
    result={"asof":stamp,"universe":len(rows),"before":prior["actual_coverage"],"actual_coverage":actual,"policy_coverage":policy,"actual_complete":{f:len(rank_and_grade(rows,f)) for f in FAMILIES},"counts":dict(counts),"priority_slots":priority,"factors":{k:100*v["actual_weight"]/v["total_weight"] for k,v in factor_counts.items()},"lanes":details,"official_ranking":False,"official_rank_count":0,"blocking":["archived score parity and exact source/fallback precedence","publication timestamp and adjusted price basis audit","remaining missing sources and prospective performance operation"],"note":"Independent lane successes only; original current B slots preserved; no frozen points copied."}
    write("audit-six-integrated/summary.json",result);write("audit-six-integrated/records.json",rows)
    print("B SIX RESUMED INTEGRATED SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
