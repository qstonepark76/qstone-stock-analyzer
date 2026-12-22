"""Score target upside from published reports when no consensus upside was found.

Uses the engine's own broker formula: the latest target of each broker within 90 days,
weighted by recency, against the evaluated close. A value from a consensus source is
never replaced. Only the approved policy-zero slot is filled.
"""
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import mean

from final_leading_model import curve, finite
from leading_direct_outlook import broker_metrics
from v33_official_score_contract import FAMILIES, aggregate, combine, rank_and_grade
from v33_unified_sources import read, write

WINDOW_DAYS = 90
LEDGER = Path("report-ledger/analyst_reports.json")


def rows_by_ticker(reports, cut):
    out = {}
    for r in reports:
        try:
            age = (cut - date.fromisoformat(str(r.get("published_at"))[:10])).days
        except ValueError:
            continue
        if 0 <= age <= WINDOW_DAYS and finite(r.get("target_price")) and r["target_price"] > 0:
            out.setdefault(r["ticker"], []).append(r)
    return out


def recover(rows, reports, stamp):
    by, filled = rows_by_ticker(reports, date.fromisoformat(stamp)), []
    for r in rows:
        z = r["base"]["detail"]["upside"]
        if finite(z.get("points")) and not z.get("policy_zero"):
            continue
        used = by.get(r["ticker"], [])
        e = broker_metrics([{"report_date": x["published_at"][:10], "broker": x["broker"], "opinion": x.get("rating"),
                             "target_price_candidate": x["target_price"]} for x in used], date.fromisoformat(stamp), r.get("close")).get("upside")
        if not e or not finite(e["value"]):
            continue
        v = e["value"]
        ref = max(used, key=lambda x: x["published_at"])["source_url"]
        evidence = {"value": v, "asof": stamp, "date": stamp, "available_on": stamp, "source_ref": ref, "close": r["close"],
                    "broker_count": e["broker_count"], "retrieved_at": datetime.now(timezone.utc).isoformat(),
                    "basis": "latest published target per broker within 90 days, recency weighted, against the evaluated close",
                    "reports": [{k: x.get(k) for k in ("broker", "published_at", "target_price", "source_url")} for x in used]}
        z.update(points=round(z["weight"] * (0 if v <= 0 else curve("upside", v)), 6), value=v, evidence=evidence, source_ref=ref,
                 policy_zero=False, policy_points=None, status="공개 리포트 목표가 산출", alternative_metric="published_target_vs_current_close")
        r["base"] = aggregate(r["base"]["detail"])
        r["combined"] = combine(r["base"], r["leading"])
        filled.append({"ticker": r["ticker"], "name": r.get("name"), "value": round(v, 2), "points": z["points"], "brokers": e["broker_count"]})
    return filled


def main():
    root = Path("audit-unified-six")
    meta, rows = read(root / "summary.json"), read(root / "records.json")
    reports = read(LEDGER).get("reports", []) if LEDGER.exists() else []
    if not reports:
        print("::warning::report ledger unavailable; target upside stays as collected")
    filled = recover(rows, reports, meta["asof"])
    meta.update(actual_coverage={f: mean(r[f]["coverage"] for r in rows) for f in FAMILIES},
                policy_coverage={f: mean(r[f]["policy_coverage"] for r in rows) for f in FAMILIES},
                actual_complete={f: len(rank_and_grade(rows, f)) for f in FAMILIES}, report_upside=filled)
    write(root / "records.json", rows)
    write(root / "summary.json", meta)
    print("REPORT UPSIDE FILLED", len(filled), json.dumps(filled, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
