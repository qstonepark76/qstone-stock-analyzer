"""Build read-only DESIGN 05 chart data without touching scores, ranks or grades."""
import argparse
import json
import math
from pathlib import Path


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def clean_series(rows, fields, asof, positive_fields=()):
    if not isinstance(rows, list):
        return []
    accepted = {}
    conflicts = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        day = str(row.get("date", ""))
        if len(day) != 8 or not day.isdigit() or day > asof:
            continue
        item = {"date": day}
        good = True
        for field in fields:
            value = row.get(field)
            if not finite(value) or (field in positive_fields and value <= 0):
                good = False
                break
            item[field] = float(value)
        if not good:
            continue
        if day in accepted and accepted[day] != item:
            conflicts.add(day)
        else:
            accepted[day] = item
    for day in conflicts:
        accepted.pop(day, None)
    return [accepted[day] for day in sorted(accepted)]


def build_chart_history(dashboard, market):
    if dashboard.get("schema") != "qstone-v33-design05-engine-1":
        raise ValueError("DESIGN 05 engine snapshot required")
    if dashboard.get("snapshot_status") != "policy_admitted_pre_release":
        raise ValueError("policy-admitted pre-release snapshot required")
    asof = str(dashboard.get("market_asof", "")).replace("-", "")
    if len(asof) != 8 or not asof.isdigit() or market.get("asof", "").replace("-", "") != asof:
        raise ValueError("chart market date must exactly match dashboard market date")
    basis = str(market.get("basis", ""))
    if "FID_ORG_ADJ_PRC=0" not in basis:
        raise ValueError("KIS adjusted-price source basis missing")
    market_records = market.get("records")
    if not isinstance(market_records, dict):
        raise ValueError("KIS market records missing")
    output = {}
    price_available = 0
    flow_available = 0
    for record in dashboard.get("records", []):
        ticker = str(record.get("ticker", ""))
        source = market_records.get(ticker, {})
        history = source.get("history", {}) if isinstance(source, dict) else {}
        prices = clean_series(history.get("price"), ("close",), asof, ("close",))
        flows = clean_series(
            history.get("flow"),
            ("foreign_net_buy_qty", "institution_net_buy_qty"),
            asof,
        )
        p_status = "available" if len(prices) >= 21 else "insufficient"
        f_status = "available" if len(flows) >= 20 else "insufficient"
        price_available += p_status == "available"
        flow_available += f_status == "available"
        output[ticker] = {
            "price": {
                "status": p_status,
                "basis": "KIS adjusted close; FID_ORG_ADJ_PRC=0",
                "sessions": len(prices),
                "required_1m": 21,
                "required_3m": 61,
                "series": prices,
            },
            "flow": {
                "status": f_status,
                "basis": "KIS daily investor net-buy quantity; cumulative shares",
                "sessions": len(flows),
                "required_1m": 20,
                "required_3m": 60,
                "series": flows,
            },
        }
    return {
        "schema": "qstone-v33-design05-chart-history-1",
        "asof": dashboard["market_asof"],
        "source_basis": basis,
        "record_count": len(output),
        "coverage": {
            "price_available": price_available,
            "flow_available": flow_available,
            "price_sessions_minimum": 21,
            "flow_sessions_minimum": 20,
        },
        "records": output,
        "note": "Chart-only observations. No score, ranking, grade, eligibility or official recommendation is recalculated. Direct-source flow history is not independently volume-reconciled.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dashboard", type=Path, required=True)
    parser.add_argument("--market", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    dashboard = json.loads(args.dashboard.read_text(encoding="utf-8"))
    market = json.loads(args.market.read_text(encoding="utf-8"))
    output = build_chart_history(dashboard, market)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print("DESIGN05 CHART DATA", json.dumps({"asof": output["asof"], "records": output["record_count"], "coverage": output["coverage"]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
