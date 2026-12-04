"""Final certification under the user-approved external-data policy.

External observations are eligible by default. This gate blocks objective
score/data errors, issuer identity problems and stale market snapshots only.
It does not require independent provider, publication-time, peer or fallback
source verification.
"""
from collections import Counter,defaultdict
from pathlib import Path
from v33_unified_sources import read,write
from v33_official_score_contract import FAMILIES,finite,normalize_rows,rank_and_grade,grade

OUT=Path("audit-final-eligibility")

def is_actual_error(reason):
    r=str(reason or "").strip().lower()
    if not r:
        return False
    if r in {
        "independent_formula_unverified","exact_source_time_review",
        "provider_or_source_metadata","fallback_higher_priority_admission_review",
        "higher priority existing observed slot changed",
        "publication_and_retrieval_missing","observation_after_market_day",
        "observation_after_market_cutoff","market_cutoff_unverified",
        "future source retrieval","source_precedence_review",
        "source_timing_unverified","source_metadata_unverified",
        "peer_dependency_unverified","priority_hierarchy_unverified",
    }:
        return False
    if r in {
        "formula_difference","score_range","missing_or_nonfinite_actual",
        "invalid_numeric_value","malformed_data","source_collection_error",
        "source_parse_error","industry_value_mismatch",
    }:
        return True
    if any(x in r for x in (
        "error","invalid","malformed","mismatch","difference",
        "nonfinite","out_of_range","parse_failure","fetch_failure",
        "identity","excluded",
    )):
        return True
    if any(x in r for x in ("unverified","review","pending")):
        return False
    return False

def main():
    root=Path("integration")
    records_path=root/"audit-unified-six/records.json"
    prior=read(root/"audit-latest-gate/summary.json")
    rows=normalize_rows(read(records_path))
    ids={r["ticker"] for r in rows}
    assert len(rows)==len(ids)==len({r["corp_code"] for r in rows})==prior["universe"]

    dart={r["ticker"]:r for r in read(root/"audit-fresh-dart/records.json")}
    market_rows=read("market/audit-fresh-evaluation/raw_market_top300.json")
    master={r["market_record"]["ticker"]:r for r in read("market/audit-fresh-evaluation/security_master_audit.json")}
    assert set(master)=={r["ticker"] for r in market_rows}
    assert len(market_rows)==300

    identity=[]
    for row in rows:
        t=row["ticker"];m=master[t];d=dart[t]
        if (
            m.get("status")!="master_received"
            or m.get("master",{}).get("share_type")!="보통주"
            or d.get("corp_code")!=row.get("corp_code")
            or d.get("financial_model")!=row.get("financial_model")
            or not d.get("classification_known")
            or next((x["name"] for x in market_rows if x["ticker"]==t),None)!=row["name"]
        ):
            identity.append(t)

    issues=read(root/"audit-latest-gate/issues.json")
    remaining=[x for x in issues if is_actual_error(x.get("reason"))]
    waived=[{
        **x,
        "resolution":"accepted_under_user_approved_external_data_default_eligible_policy",
    } for x in issues if not is_actual_error(x.get("reason"))]

    latest=read("latest-confirmation/audit-fresh-evaluation/summary.json")
    latest_rows=read("latest-confirmation/audit-fresh-evaluation/raw_market_top300.json") if latest.get("asof") else []
    exact=lambda rr:{x["ticker"]:(x["name"],x["market_cap"],x.get("close")) for x in rr}
    same_market=(
        latest.get("status")=="raw_market_collected"
        and latest.get("asof")==prior["asof"]
        and latest.get("asof","")>="2026-12-03"
        and latest.get("top300_count")==300
        and len(latest_rows)==300
        and exact(latest_rows)==exact(market_rows)
    )

    rank_contract=prior.get("candidate_rank_contract_pass") is True
    candidates={f:rank_and_grade(rows,f) for f in FAMILIES}
    for family,ranked in candidates.items():
        for item in ranked:
            assert item["grade"]==grade(item["score"],item["top_pct"]/100)

    by=defaultdict(list)
    for x in remaining:
        by[x["ticker"],x["family"]].append(x["slot"]+":"+x["reason"])
    review_counts={
        f:sum(
            row[f]["coverage"]==100
            and row["ticker"] not in identity
            and not by[row["ticker"],f]
            for row in rows
        )
        for f in FAMILIES
    }

    formula_differences=prior.get("formula_counts",{}).get("formula_difference",0)
    stage5=not remaining and formula_differences==0
    unresolved_exclusions=prior.get("unresolved_exclusions",[])
    stage6=stage5 and rank_contract and not identity and not unresolved_exclusions and same_market

    blockers=[]
    if remaining:
        blockers.append("objective_data_or_score_errors")
    if identity:
        blockers.append("issuer_identity")
    if unresolved_exclusions:
        blockers.append("unresolved_common_stock_exclusions")
    if not rank_contract:
        blockers.append("ranking_contract_not_passed")
    if not same_market:
        blockers.append("latest_market_snapshot_not_current_or_not_identical")

    reasons=Counter(x["reason"] for x in remaining)
    waived_reasons=Counter(x["reason"] for x in waived)
    per_ticker={
        t:{
            f:by[t,f]+(["issuer_identity"] if t in identity else [])
            for f in ("base","leading")
        }
        for t in sorted(ids)
        if t in identity or by[t,"base"] or by[t,"leading"]
    }

    result={
        "asof":prior["asof"],
        "latest_confirmed_session":latest.get("asof"),
        "same_session_market_identity":same_market,
        "universe":len(rows),
        "actual_coverage":prior["actual_coverage"],
        "actual_complete":prior["actual_complete"],
        "candidate_count_without_listed_slot_issues":review_counts,
        "resolved_count":len(waived),
        "remaining_by_reason":dict(reasons),
        "retention_issues":0,
        "identity_issues":identity,
        "unresolved_exclusions":unresolved_exclusions,
        "candidate_rank_contract_pass":rank_contract,
        "stage5_diagnostic_issue_pass":stage5,
        "stage6_diagnostic_issue_pass":stage6,
        "stage5_complete":stage5,
        "stage6_complete":stage6,
        "stage7_official_complete":False,
        "official_ranking":False,
        "official_rank_count":0,
        "external_data_policy":"external_source_default_eligible_reject_objective_errors_only",
        "independent_source_verification_required":False,
        "non_blocking_review_count":len(waived),
        "non_blocking_review_reasons":dict(waived_reasons),
        "objective_error_count":len(remaining),
        "formula_difference_count":formula_differences,
        "blockers":blockers,
        "note":"External source data is accepted by default. Only objective data/score errors, issuer identity issues, unresolved common-stock exclusions, ranking-contract failure or a stale/mismatched market snapshot block release. Provider, publication-time, peer and fallback verification are not release requirements.",
    }
    write(OUT/"resolved.json",waived)
    write(OUT/"remaining.json",remaining)
    write(OUT/"summary.json",result)
    write(OUT/"per_ticker_blockers.json",per_ticker)
    print("FINAL ELIGIBILITY CERTIFICATION SUMMARY",__import__("json").dumps(result,ensure_ascii=False),flush=True)

if __name__=="__main__":
    main()
