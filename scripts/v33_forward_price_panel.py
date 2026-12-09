"""Build a source-admitted adjusted-close panel for prospective recommendation tracking.

KIS adjusted closes are accepted under the approved public-source policy; this is
structural/date validation, not independent cross-validation. KRX KOSPI closes
are retained only for exact dates with an actual provider observation.
"""
import argparse
import json
import math
import re
from datetime import date
from pathlib import Path


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def positive(value):
    return finite(value) and value > 0


def iso_day(value):
    value = str(value or "").strip()
    if len(value) == 8 and value.isdigit():
        value = value[:4] + "-" + value[4:6] + "-" + value[6:]
    return date.fromisoformat(value).isoformat()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def build_panel(market, market_history_dir, index_history_dir):
    basis = str(market.get("basis") or "")
    if "FID_ORG_ADJ_PRC=0" not in basis:
        raise ValueError("KIS corporate-action adjusted-price source required")
    asof = iso_day(market.get("asof"))
    market_history_dir = Path(market_history_dir)
    index_history_dir = Path(index_history_dir)

    sessions = []
    for path in market_history_dir.glob("*.json"):
        if len(path.stem) != 8 or not path.stem.isdigit():
            continue
        day = iso_day(path.stem)
        if day > asof:
            raise ValueError("future KRX market session")
        rows = read_json(path)
        if isinstance(rows, list) and rows:
            sessions.append(day)
    sessions = sorted(set(sessions))
    if not sessions or sessions[-1] != asof:
        raise ValueError("latest exact KRX market session missing from panel calendar")

    benchmark = {}
    for path in index_history_dir.glob("*.json"):
        if len(path.stem) != 8 or not path.stem.isdigit():
            continue
        day = iso_day(path.stem)
        if day > asof:
            raise ValueError("future KOSPI benchmark observation")
        item = read_json(path)
        if item.get("date") and iso_day(item["date"]) != day:
            raise ValueError("KOSPI benchmark date does not match its archive key")
        close = item.get("close")
        if positive(close) and day in sessions:
            benchmark[day] = float(close)

    records = market.get("records")
    if not isinstance(records, dict):
        raise ValueError("KIS market records missing")
    prices = {}
    allowed = set(sessions)
    for raw_ticker, record in records.items():
        ticker = str(raw_ticker).strip().upper()
        if ticker.isdigit():
            ticker = ticker.zfill(6)
        if not re.fullmatch(r"[0-9A-Z]{6}", ticker):
            raise ValueError("invalid KIS ticker identity")
        series = {}
        history = record.get("history") if isinstance(record, dict) else {}
        rows = history.get("price", []) if isinstance(history, dict) else []
        if not isinstance(rows, list):
            raise ValueError("KIS adjusted-price history must be a list")
        for row in rows:
            day = iso_day(row.get("date"))
            if day > asof:
                raise ValueError("future KIS adjusted-price observation")
            if day not in allowed:
                continue
            close = row.get("close")
            if not positive(close):
                continue
            value = float(close)
            if day in series and series[day] != value:
                raise ValueError("conflicting KIS adjusted-price observations")
            series[day] = value
        if ticker in prices:
            raise ValueError("duplicate normalized KIS ticker")
        prices[ticker] = series

    return {
        "verified": True,
        "basis": "corporate_action_adjusted_close",
        "source_ref": "KIS FID_ORG_ADJ_PRC=0 adjusted close + KRX KOSPI daily close",
        "asof": asof,
        "sessions": sessions,
        "benchmark": benchmark,
        "prices": prices,
        "provenance": {
            "price_source": basis,
            "benchmark_source": "KRX KOSPI index history",
            "admission": "public_source_policy_admitted_after_identity_date_and_value_checks",
            "independent_cross_validation": False,
            "missing_observations": "preserved as missing; no interpolation or zero filling",
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--market", type=Path, required=True)
    parser.add_argument("--market-history", type=Path, required=True)
    parser.add_argument("--index-history", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    panel = build_panel(
        read_json(args.market),
        args.market_history,
        args.index_history,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(panel, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    print(
        "FORWARD PERFORMANCE PANEL",
        json.dumps(
            {
                "asof": panel["asof"],
                "sessions": len(panel["sessions"]),
                "tickers": len(panel["prices"]),
                "benchmark_sessions": len(panel["benchmark"]),
                "independent_cross_validation": False,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
