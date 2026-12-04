"""Exception-based issuer admission; missing data is not an error.
Actual scored slots still require independent or policy admission.
Market freshness remains a separate ranking gate.
"""
import hashlib,json
from collections import Counter,defaultdict
from datetime import date,datetime,timezone
from pathlib import Path
from v33_unified_sources import read,write
from v33_official_score_contract import FAMILIES,finite,normalize_rows,grade
from v33_official_readiness import expected
from v33_stage8_audit import close,check_slot
from final_leading_model import score_groups,CURVES
from v33_final_eligibility_certification import dt
OUT=Path("audit-strategy-b")
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()).hexdigest()
def observed_score(r,f):
    if f=="combined":
        a,b=(observed_score(r,k) for k in ("base","leading"))
        return .6*a+.4*b if finite(a) and finite(b) else None
    return r[f]["observed_points"]

def rank_admitted(rows,f):
    """Keep original weights; missing slots contribute no earned points.
    No imputation, no rescaling. Record coverage and partial-score basis."""
    scored=[(observed_score(r,f),r) for r in rows if not r.get("excluded") and finite(observed_score(r,f))]
    scored.sort(key=lambda x:(-x[0],x[1]["ticker"]))
    n=len(scored);out=[];better=0;last=None
    for i,(v,r) in enumerate(scored,1):
        if last is None or v!=last:better=i;last=v
        share=better/n
        out.append({"ticker":r["ticker"],"name":r.get("name"),"rank":i,"score":v,"top_pct":100*share,"grade":grade(v,share),"coverage":r[f]["coverage"],"score_basis":"full_actual" if r[f]["coverage"]==100 else "observed_weighted_points_only","missing_data":r[f]["coverage"]<100})
    return out

def decide(rows,proofs,shared,identity,issues,policy=None):
    policy=policy or {}
    """All positive certificates are bound to the exact slot bytes.
    Shared flags are per family; combined needs both. No zero filling."""
    from v33_exception_source_policy import is_actual_error
    by=defaultdict(list);status={};allowed={f:[] for f in FAMILIES}
    for x in issues:
        if is_actual_error(x["reason"]):
            by[x["ticker"],x["family"]].append(x["slot"]+":"+x["reason"])
    for r in rows:
        t=r["ticker"];out={}
        for f in ("base","leading"):
            reasons=list(by[t,f]);missing=[]
            if t in identity:reasons.append("issuer_identity")
            if r.get("excluded"):reasons.append("excluded_security")
            absent=[k for k,z in r[f]["detail"].items() if not finite(z["points"])]
            for k,z in r[f]["detail"].items():
                p=proofs.get((t,f,k),{})
                if not finite(z["points"]):continue
                q=policy.get((t,f,k),{})
                policy_ok=q.get("slot_sha256")==digest(z) and q.get("status")=="accepted_external_source_by_default"
                if not (p.get("slot_sha256")==digest(z) and all(p.get(x) is True for x in ("formula","origin","timing","hierarchy","peer_dependencies"))) and not policy_ok:
                    missing.append(k)
            if missing:reasons.append("positive_slot_certificate_missing")
            local=not reasons
            out[f]={"coverage":r[f]["coverage"],"local_pass":local,"eligible":local,"ranking_ready":local and shared.get(f) is True and finite(observed_score(r,f)),"reasons":sorted(set(reasons)),"missing_certificates":missing,"missing_data_slots":absent,"score_basis":"full_actual" if r[f]["coverage"]==100 else "observed_weighted_points_only"}
            if local and shared.get(f) is True:allowed[f].append(r)
        a,b=out["base"],out["leading"]
        out["combined"]={"coverage":r["combined"]["coverage"],"local_pass":a["local_pass"] and b["local_pass"],"eligible":a["eligible"] and b["eligible"],"reasons":sorted(set(a["reasons"]+b["reasons"])),"missing_certificates":[{"family":f,"slot":k} for f in ("base","leading") for k in out[f]["missing_certificates"]]}
        out["combined"]["ranking_ready"]=out["combined"]["eligible"] and all(shared.get(f) is True for f in ("base","leading")) and finite(observed_score(r,"combined"))
        out["combined"]["missing_data_slots"]=[{"family":f,"slot":k} for f in ("base","leading") for k in out[f]["missing_data_slots"]]
        out["combined"]["score_basis"]="full_actual" if r["combined"]["coverage"]==100 else "observed_weighted_points_only"
        if out["combined"]["ranking_ready"]:allowed["combined"].append(r)
        status[t]=out
    return status,{f:rank_admitted(allowed[f],f) for f in FAMILIES}
def exception_policy(rows,remaining):
    """Waive source-proof/review-only flags; retain objective data errors."""
    from v33_exception_source_policy import is_actual_error
    by={r["ticker"]:r for r in rows};accepted=[];keep=[]
    for x in remaining:
        if is_actual_error(x["reason"]):
            keep.append(x)
            continue
        z=by.get(x["ticker"],{}).get(x["family"],{}).get("detail",{}).get(x["slot"],{})
        accepted.append({
            **x,
            "alternative_metric":z.get("alternative_metric"),
            "status":"waived_by_user_external_data_policy",
            "resolution":"external_data_accepted_without_independent_source_verification",
        })
    return keep,accepted

def quarantine_ratings(rows,remaining,exceptions,proofs,policy):
    """No source is quarantined merely for lacking independent verification."""
    return normalize_rows(rows),remaining,exceptions,[],set()

def main():
    root=Path("integration");p=root/"audit-unified-six/records.json";a=read(root/"audit-latest-gate/summary.json");c=read("certification/summary.json")
    assert hashlib.sha256(p.read_bytes()).hexdigest()==a["source_sha256"]
    stamp=a["asof"];cut=date.fromisoformat(stamp);rows=normalize_rows(read(p));src=read(root/"audit-unified-engine/source_ledger.json");sb={r["ticker"]:r for r in src}
    ids={r["ticker"] for r in rows};assert ids==set(sb) and len(ids)==len(rows)==len({r["corp_code"] for r in rows})==a["universe"]==c["universe"] and c["asof"]==stamp
    remaining,accepted=exception_policy(rows,read("certification/remaining.json"));issues=defaultdict(set)
    for x in remaining:issues[x["ticker"],x["family"],x["slot"]].add(x["reason"])
    # External-source proof chains are intentionally not required. Preserve
    # the unchanged metric/weight contract and objective formula errors only.
    proofs={};todo=[];stats=Counter()
    for r in rows:
        t=r["ticker"]
        for f in ("base","leading"):
            w=expected(r["financial_model"],f)
            contract={k:(g,v) for g,ks in w.items() for k,v in ks.items()}
            assert set(r[f]["detail"])==set(contract)
            for k,z in r[f]["detail"].items():
                assert (z["factor"],z["weight"])==contract[k]
                if finite(z["points"]):
                    todo.append({
                        "ticker":t,"family":f,"slot":k,
                        "actual_complete":r[f]["coverage"]==100,
                        "combined_complete":r["combined"]["coverage"]==100,
                        "alternative":z.get("alternative_metric"),
                    })
    write(OUT/"policy_accepted_alternatives.json",accepted)
    latest=read("latest-confirmation/audit-fresh-evaluation/summary.json")
    current=read("latest-confirmation/audit-fresh-evaluation/raw_market_top300.json") if latest.get("asof") else []
    original=read("market/audit-fresh-evaluation/raw_market_top300.json")
    exact=lambda rr:{r["ticker"]:(r["name"],r["market_cap"],r.get("close")) for r in rr}
    fresh=latest.get("asof")==stamp and latest.get("status")=="raw_market_collected" and len(current)==len(original)==300 and exact(current)==exact(original)
    # Shared population and peer consistency still require positive certification.
    # Do not treat the prior diagnostic as a shared dependency certificate.
    rank_contract=c.get("candidate_rank_contract_pass") is True
    # Shared market and rank contract gate; individual proof must cover every
    # actual peer dependency, including population membership. An unresolved
    # issuer cannot enter a certified peer pool; no peer proofs are inferred.
    shared={f:bool(fresh and rank_contract) for f in ("base","leading")}
    shared_blockers={f:([] if fresh else ["newest_confirmed_session_changed_or_unavailable"])+([] if rank_contract else ["rank_contract_not_verified"]) for f in shared}
    from v33_exception_source_policy import admit
    wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")}
    market={r["ticker"]:r for r in original}
    assert sum(finite(z["points"]) for r in rows for f in ("base","leading") for z in r[f]["detail"].values())==a["formula_counts"]["actual"]
    assert a["formula_counts"].get("formula_difference",0)==0
    assert not any(x["reason"]=="formula_difference" for x in remaining)
    policy,exceptions=admit(rows,proofs,issues,set(c["identity_issues"]),market,wics,stamp,a["evaluation_timestamp"])
    original_actual=a["formula_counts"]["actual"]
    quarantine=[];removed_keys=set()
    actual_count=sum(finite(z["points"]) for r in rows for f in ("base","leading") for z in r[f]["detail"].values())
    assert actual_count==original_actual-len(quarantine)
    assert len(proofs)+len(policy)+len(exceptions)==actual_count
    assert all(digest(r[f]["detail"][k])==q["slot_sha256"] for r in rows for f in ("base","leading") for k in r[f]["detail"] for q in [proofs.get((r["ticker"],f,k)) or policy.get((r["ticker"],f,k))] if q)
    write(OUT/"quarantined_rating_observations.json",quarantine)
    write(OUT/"sanitized_score_records.json",rows)
    status,ranks=decide(rows,proofs,shared,set(c["identity_issues"]),remaining,policy)
    write(OUT/"policy_accepted_sources.json",list(policy.values()))
    write(OUT/"source_policy_exceptions.json",exceptions)
    todo=[x for x in todo if (x["ticker"],x["family"],x["slot"]) not in policy and (x["ticker"],x["family"],x["slot"]) not in removed_keys]
    # Prioritize fully populated strategies, then the remaining missing stocks.
    todo.sort(key=lambda x:(not x["combined_complete"],not x["actual_complete"],x["ticker"],x["family"],x["slot"]))
    counts={f:sum(status[t][f]["local_pass"] for t in ids) for f in FAMILIES}
    result={"approved_mode":"B","asof":stamp,"latest_confirmed_session":latest.get("asof"),"fresh_market_identity":fresh,"universe":len(rows),"actual_coverage":{f:sum(r[f]["coverage"] for r in rows)/len(rows) for f in FAMILIES},"actual_complete":{f:sum(r[f]["coverage"]==100 for r in rows) for f in FAMILIES},"original_actual_slot_count":original_actual,"actual_slot_count":actual_count,"quarantined_rating_count":len(quarantine),"quarantined_ratings":[{"ticker":x["ticker"],"name":x["name"],"points_removed":x["points_removed"]} for x in quarantine],"source_policy_accepted_pct":100*(len(proofs)+len(policy))/actual_count,"positive_slot_certificates":len(proofs),"source_policy_accepted_count":len(policy),"source_policy_accepted_total":len(proofs)+len(policy),"source_policy_exception_count":len(exceptions),"source_policy_exception_reasons":dict(Counter(reason for x in exceptions for reason in x["reasons"])),"source_policy_exception_slots":dict(Counter(x["family"]+"|"+x["slot"] for x in exceptions)),"source_policy":"external_source_default_eligible_reject_objective_errors_only","stage6_policy_complete":not exceptions and all(shared.values()) and not c["identity_issues"] and not c["unresolved_exclusions"],"stage6_independent_certification_complete":False,
        "stage6_independent_certification_required":False,"certificate_methods":dict(stats),"fallback_checks":fallback_checks,"priority_review_policy":"external_data_default_eligible_without_priority_source_verification","priority_policy_accepted_count":len(accepted),"stage5_policy_complete":not any(x["reason"]=="formula_difference" for x in remaining),
        "stage5_independent_priority_certification_required":False,"stage5_independent_priority_certification_complete":False,"local_pass_counts":counts,"shared_pass":shared,"shared_blockers":shared_blockers,"eligibility_policy":"eligible_by_default_except_recorded_validation_exceptions","eligible_counts":{f:sum(status[t][f]["eligible"] for t in ids) for f in FAMILIES},"ineligible_counts":{f:sum(not status[t][f]["eligible"] for t in ids) for f in FAMILIES},"eligible_partial_coverage_counts":{f:sum(status[t][f]["eligible"] and status[t][f]["coverage"]<100 for t in ids) for f in FAMILIES},"eligible_unranked_counts":{f:sum(status[t][f]["eligible"] for t in ids)-len(ranks[f]) for f in FAMILIES},"ranking_score_basis":"observed_weighted_points_only_no_rescaling","official_rank_count":len(ranks["base"]),"official_rank_counts":{f:len(ranks[f]) for f in FAMILIES},"official_ranking":any(ranks.values()),"core_strategy_ranks_ready":all(bool(ranks[f]) for f in FAMILIES),"stage7_official_complete":False,"stage7_remaining":["objective data/formula errors, if any","sector and factor strategy eligibility validation"],"source_sha256":a["source_sha256"],"note":"External data is eligible by default. Only objective data/score errors and issuer identity problems block eligibility; source timing, provider metadata, peer and fallback proof reviews are non-blocking. Missing data is shown as missing, not zero. Rank by earned observed points with unchanged weights; coverage shown separately. No production publication."}
    write(OUT/"summary.json",result);write(OUT/"positive_slot_certificates.json",list(proofs.values()));write(OUT/"remediation_queue.json",todo);write(OUT/"per_strategy_status.json",status);write(OUT/"eligible_ranks.json",{"asof":stamp,"official_ranking":result["official_ranking"],"records":ranks})
    print("B STRATEGY ADMISSION SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
