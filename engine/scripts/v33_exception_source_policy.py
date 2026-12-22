"""User-approved source policy: external data is eligible by default.

No independent provider, publication-time, cross-source, peer-pool or fallback
verification is required. Only objective data/score errors block eligibility.
"""
from v33_official_score_contract import finite
from v33_strategy_eligibility_b import digest

NON_BLOCKING_REVIEW_REASONS = {
    "independent_formula_unverified",
    "exact_source_time_review",
    "provider_or_source_metadata",
    "fallback_higher_priority_admission_review",
    "higher priority existing observed slot changed",
    "publication_and_retrieval_missing",
    "observation_after_market_day",
    "observation_after_market_cutoff",
    "market_cutoff_unverified",
    "future source retrieval",
    "source_precedence_review",
    "source_timing_unverified",
    "source_metadata_unverified",
    "peer_dependency_unverified",
    "priority_hierarchy_unverified",
}

ACTUAL_ERROR_REASONS = {
    "formula_difference",
    "score_range",
    "missing_or_nonfinite_actual",
    "invalid_numeric_value",
    "malformed_data",
    "source_collection_error",
    "source_parse_error",
    "issuer_identity",
    "excluded_security",
}

def is_actual_error(reason):
    """Return True only for an objective error, not missing proof/review."""
    r = str(reason or "").strip().lower()
    if not r or reason in NON_BLOCKING_REVIEW_REASONS:
        return False
    if reason in ACTUAL_ERROR_REASONS:
        return True
    if any(token in r for token in (
        "error", "invalid", "malformed", "mismatch", "difference",
        "nonfinite", "out_of_range", "parse_failure", "fetch_failure",
        "identity", "excluded",
    )):
        return True
    if any(token in r for token in ("unverified", "review", "pending")):
        return False
    return False

def check(t, k, z, cut, eval_at, market, wics, known_issues, identity_bad):
    """Basic data/score integrity only; external-source validity is presumed."""
    errors = [x for x in known_issues if is_actual_error(x)]
    e = z.get("evidence") or {}
    value = e.get("value", z.get("value"))
    points = z.get("points")
    weight = z.get("weight")

    if identity_bad:
        errors.append("issuer_identity")
    if not finite(points) or not finite(value):
        errors.append("missing_or_nonfinite_actual")
    if not finite(weight) or not finite(points) or weight < 0 or points < 0 or points > weight + 1e-6:
        errors.append("score_range")

    # cut/eval_at/market/wics are intentionally not used: the agreed policy
    # does not require publication-time, provider, peer or cross-source audits.
    return "external_source_default_eligible", sorted(set(errors))

def admit(rows, proofs, issues, identity, market, wics, stamp, eval_at):
    accepted = {}
    rejected = []
    for row in rows:
        ticker = row["ticker"]
        for family in ("base", "leading"):
            for slot, detail in row[family]["detail"].items():
                key = ticker, family, slot
                if key in proofs or not finite(detail.get("points")):
                    continue
                _, errors = check(
                    ticker, slot, detail, None, None, market, wics,
                    issues.get(key, ()), ticker in identity,
                )
                if errors:
                    rejected.append({
                        "ticker": ticker, "family": family, "slot": slot,
                        "reasons": errors,
                    })
                    continue
                accepted[key] = {
                    "ticker": ticker,
                    "family": family,
                    "slot": slot,
                    "slot_sha256": digest(detail),
                    "status": "accepted_external_source_by_default",
                    "policy": "reject_objective_errors_only",
                }
    return accepted, rejected
