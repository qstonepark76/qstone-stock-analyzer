"""Supplementary external-source and profile indicators for DESIGN 05.

External public reports are eligible by default after basic structural checks.
Independent cross-validation is not required. This module does not modify the
official engine scores, grades, ranks, or recommendation eligibility.
"""
import math
import re
from datetime import date
from urllib.parse import urlparse


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _positive(value):
    if value in (None, ""):
        return None
    try:
        number = float(str(value).replace(",", "").replace("원", "").strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def build_broker_report_history(reports, stock_names, asof, max_age_days=365):
    """Return per-ticker report history; one external broker is sufficient."""
    asof_day = _day(asof)
    if not asof_day:
        raise ValueError("invalid dashboard asof")
    stock_names = {str(ticker).upper().zfill(6): name for ticker, name in stock_names.items()}
    report_rows = reports if isinstance(reports, list) else []
    by_key = {}
    conflicts = set()
    rejected = {}
    duplicates = 0
    outside_universe = 0
    invalid_numeric_fields = 0

    def reject(reason):
        rejected[reason] = rejected.get(reason, 0) + 1

    for row in report_rows:
        if not isinstance(row, dict):
            reject("invalid_record")
            continue
        raw_ticker = str(row.get("ticker") or "").strip().upper()
        if not re.fullmatch(r"(?:[0-9]{1,6}|[0-9A-Z]{6})", raw_ticker):
            reject("invalid_ticker")
            continue
        ticker = raw_ticker.zfill(6)
        if ticker not in stock_names:
            outside_universe += 1
            continue

        published = _day(row.get("published_at"))
        if not published:
            reject("invalid_date")
            continue
        if published > asof_day:
            reject("future_date")
            continue
        if (asof_day - published).days > max_age_days:
            reject("stale_record")
            continue

        broker = str(row.get("broker") or "").strip()
        if not broker:
            reject("missing_broker")
            continue
        source_url = str(row.get("source_url") or "").strip()
        parsed = urlparse(source_url)
        if parsed.scheme != "https" or not parsed.hostname:
            reject("invalid_source_url")
            continue

        raw_target = row.get("target_price")
        raw_previous = row.get("previous_target_price")
        target = _positive(raw_target)
        previous = _positive(raw_previous)
        if raw_target not in (None, "") and target is None:
            invalid_numeric_fields += 1
        if raw_previous not in (None, "") and previous is None:
            invalid_numeric_fields += 1

        rating = str(row.get("rating") or "").strip() or None
        title = str(row.get("title") or "").strip() or None
        revision = (target / previous - 1) * 100 if target and previous else None
        record = {
            "ticker": ticker,
            "company": str(row.get("company") or stock_names.get(ticker) or ""),
            "broker": broker,
            "published_at": published.isoformat(),
            "rating": rating,
            "target_price": target,
            "previous_target_price": previous,
            "target_revision_pct": round(revision, 2) if revision is not None else None,
            "title": title,
            "source_url": source_url,
            "source_status": "기본 적격",
            "source_kind": "external_public_report",
        }
        key = (ticker, broker.casefold(), published.isoformat(), source_url)
        signature = (rating, target, previous, title)
        if key in conflicts:
            continue
        if key in by_key:
            if by_key[key]["_signature"] == signature:
                duplicates += 1
            else:
                conflicts.add(key)
                by_key.pop(key, None)
            continue
        record["_signature"] = signature
        by_key[key] = record

    grouped = {ticker: [] for ticker in stock_names}
    for record in by_key.values():
        record.pop("_signature", None)
        grouped[record["ticker"]].append(record)

    result = {}
    for ticker, items in grouped.items():
        items.sort(key=lambda x: (x["published_at"], x["broker"].casefold(), x["source_url"]))
        targets = [dict(item) for item in items if item["target_price"] is not None]
        brokers = sorted({item["broker"] for item in items}, key=str.casefold)
        latest = items[-1]["published_at"] if items else None
        first = items[0]["published_at"] if items else None
        result[ticker] = {
            "status": "기본 적격" if items else "미수집",
            "report_count": len(items),
            "broker_count": len(brokers),
            "brokers": brokers,
            "first_report_date": first,
            "latest_report_date": latest,
            "target_count": len(targets),
            "target_observations": targets,
            "reports": list(reversed(items[-8:])),
            "independent_crosscheck_required": False,
        }

    eligible_count = sum(len(items) for items in grouped.values())
    conflict_count = len(conflicts)
    rejected_count = sum(rejected.values()) + conflict_count * 2
    policy = {
        "name": "external_source_default_eligible",
        "asof": asof_day.isoformat(),
        "records_seen": len(report_rows),
        "eligible_records": eligible_count,
        "rejected_records": rejected_count,
        "duplicate_records": duplicates,
        "conflicting_duplicate_keys": conflict_count,
        "outside_universe_records": outside_universe,
        "invalid_numeric_fields": invalid_numeric_fields,
        "rejected_reasons": rejected,
        "covered_tickers": sum(1 for items in grouped.values() if items),
        "independent_crosscheck_required": False,
        "minimum_broker_count": 1,
        "rule": "외부 공개자료는 기본 적격; 종목 식별·발행일·출처 URL 등 명백한 오류만 제외",
    }
    return result, policy


def _component(families, selectors, outer_weight, invert=False):
    expected = 0.0
    covered = 0.0
    earned = 0.0
    for family, factors, metric_keys in selectors:
        detail = (families.get(family) or {}).get("detail") or {}
        for key, item in detail.items():
            if item.get("factor") not in factors:
                continue
            if metric_keys is not None and key not in metric_keys:
                continue
            weight = item.get("weight")
            if not _finite(weight) or weight <= 0:
                continue
            expected += weight
            points = item.get("points")
            if item.get("policy_zero") or not _finite(points) or points < 0 or points > weight + 1e-6:
                continue
            normalized = max(0.0, min(100.0, points / weight * 100.0))
            if invert:
                normalized = 100.0 - normalized
            earned += normalized * weight
            covered += weight

    score = earned / covered if covered else None
    coverage = covered / expected * 100.0 if expected else 0.0
    effective_weight = outer_weight * coverage / 100.0
    return {
        "weight": outer_weight,
        "score": round(score, 1) if score is not None else None,
        "coverage_pct": round(coverage, 1),
        "effective_weight": round(effective_weight, 2),
        "status": "산출" if coverage >= 99.99 else "부분 산출" if score is not None else "미확보",
    }


def _profile_total(components):
    available = [item for item in components if item["score"] is not None and item["effective_weight"] > 0]
    denominator = sum(item["effective_weight"] for item in available)
    score = (
        sum(item["score"] * item["effective_weight"] for item in available) / denominator
        if denominator else None
    )
    return {
        "score": round(score, 1) if score is not None else None,
        "coverage_pct": round(denominator, 1),
        "status": "완전 산출" if denominator >= 99.99 else "부분 산출" if denominator else "미확보",
        "components": components,
    }


def build_investment_profile(base, leading):
    """Build separate partial-coverage attractiveness and risk indicators."""
    families = {"base": base or {}, "leading": leading or {}}
    attractiveness_spec = [
        ("profitability", "실적 경쟁력", 25, [("base", {"financial"}, None)]),
        ("growth", "성장 전망", 20, [("base", {"growth"}, None), ("leading", {"earnings"}, None)]),
        ("valuation", "밸류에이션", 20, [("base", {"valuation"}, None)]),
        ("flows", "외국인·기관 수급", 15, [("base", {"foreign_flow", "institution_flow"}, None), ("leading", {"flows"}, None)]),
        ("price_trend", "주가 추세", 10, [("base", {"momentum"}, None), ("leading", {"price"}, None)]),
        ("broker_outlook", "증권사 전망", 10, [("base", {"outlook"}, None), ("leading", {"headroom"}, None)]),
    ]
    risk_spec = [
        ("financial", "재무 위험", 25, [("base", {"financial"}, {"stability", "cash"})]),
        ("earnings", "실적 변동성", 20, [("base", {"growth"}, None), ("leading", {"earnings"}, None)]),
        ("price", "주가 변동성", 20, [("base", {"momentum"}, {"volatility_20d"})]),
        ("valuation", "밸류에이션 부담", 15, [("base", {"valuation"}, None)]),
        ("flows", "수급 위험", 10, [("base", {"foreign_flow", "institution_flow"}, None), ("leading", {"flows"}, None)]),
        ("industry", "사업·업종 위험", 10, [("base", {"industry_relative"}, None), ("leading", {"industry"}, None)]),
    ]

    def make(spec, invert=False):
        components = []
        for key, label, weight, selectors in spec:
            item = _component(families, selectors, weight, invert=invert)
            item["key"] = key
            item["label"] = label
            components.append(item)
        return _profile_total(components)

    return {
        "version": "design05-supplemental-v1",
        "attractiveness": make(attractiveness_spec, invert=False),
        "risk": make(risk_spec, invert=True),
        "note": "기존 평가엔진의 영역별 점수를 재구성한 보조지표. 미확보 항목은 제외하고 충족률을 병기하며 공식 추천순위·등급에는 반영하지 않습니다.",
        "risk_note": "위험도는 100에 가까울수록 상대적 위험 신호가 높다는 뜻이며 손실확률이 아닙니다.",
    }
