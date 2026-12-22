"""Create an immutable official recommendation snapshot from a certified daily dashboard."""
import argparse
import json
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from v33_forward_performance import archive, validate


STRATEGIES = {
    "base_top15": "base",
    "leading_top15": "leading",
    "combined_top15": "combined",
}


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def build_snapshot(dashboard, published_at):
    if dashboard.get("schema") != "qstone-v33-design05-engine-1":
        raise ValueError("certified DESIGN 05 dashboard required")
    if dashboard.get("snapshot_status") != "official_recommendation_published" or dashboard.get("production_published") is not True:
        raise ValueError("official snapshot can only be archived during public release")
    asof = dashboard["market_asof"]
    if dashboard.get("count") != len(dashboard.get("records", [])):
        raise ValueError("complete dashboard records required")
    if any(not finite(dashboard.get("actual", {}).get(key)) or not 90 < dashboard["actual"][key] <= 100
           for key in ("base", "leading", "combined")):
        raise ValueError("each model coverage must exceed 90 percent")
    ledger_hash = (dashboard.get("validation") or {}).get("source_sha256")
    if not isinstance(ledger_hash, str) or len(ledger_hash) != 64 or any(c not in "0123456789abcdef" for c in ledger_hash):
        raise ValueError("certified source ledger hash required")

    records = {row["ticker"]: row for row in dashboard["records"]}
    strategies = {}
    for strategy, family in STRATEGIES.items():
        ranked = (dashboard.get("top") or {}).get(family, [])
        if len(ranked) != 15 or len({row.get("ticker") for row in ranked}) != 15:
            raise ValueError("each strategy must contain exactly 15 unique ranked stocks")
        items = []
        for rank, row in enumerate(ranked, 1):
            ticker = str(row.get("ticker", "")).zfill(6)
            coverage = row.get("coverage")
            score = row.get("score")
            record = records.get(ticker)
            close = record.get("close") if record else None
            if row.get("rank") != rank or ticker not in records:
                raise ValueError("ranking must be contiguous and match the certified universe")
            if not finite(coverage) or not 90 < coverage <= 100:
                raise ValueError("each recommended stock must exceed 90 percent coverage")
            if not finite(score) or not 0 <= score <= 100 or not finite(close) or close <= 0:
                raise ValueError("recommendation score and signal close are required")
            items.append({
                "ticker": ticker,
                "name": row.get("name") or record.get("name") or ticker,
                "rank": rank,
                "score": float(score),
                "coverage_pct": float(coverage),
                "signal_close": float(close),
            })
        if any(a["score"] < b["score"] for a, b in zip(items, items[1:])):
            raise ValueError("ranked scores must be descending")
        strategies[strategy] = items

    snapshot = {
        "model_version": "3.3-official-v1",
        "asof": asof,
        "published_at": published_at,
        "official_ranking": True,
        "point_in_time_verified": True,
        "source_ledger_sha256": ledger_hash,
        "strategies": strategies,
    }
    if dashboard.get("scoring_version"):
        snapshot["scoring_version"] = dashboard["scoring_version"]
    validate(snapshot)
    return snapshot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dashboard", type=Path, required=True)
    parser.add_argument("--history", type=Path, required=True)
    args = parser.parse_args()
    dashboard = json.loads(args.dashboard.read_text(encoding="utf-8"))
    history = args.history
    target = history / (dashboard["market_asof"] + ".json")
    if target.exists():
        envelope = json.loads(target.read_text(encoding="utf-8"))
        existing = validate(envelope["snapshot"])
        expected = build_snapshot(dashboard, existing["published_at"])
        if existing != expected:
            raise ValueError("same-date official recommendation conflicts with archived snapshot")
        print("OFFICIAL SNAPSHOT REUSED", target, flush=True)
        return
    stamp = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
    snapshot = build_snapshot(dashboard, stamp)
    path = archive(snapshot, history)
    print("OFFICIAL SNAPSHOT ARCHIVED", path, flush=True)


if __name__ == "__main__":
    main()
