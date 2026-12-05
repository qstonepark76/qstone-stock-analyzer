import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from v33_design05_chart_data import build_chart_history


def fixture():
    dates = [f"202609{4 + i:02d}" for i in range(21)]
    dashboard = {
        "schema": "qstone-v33-design05-engine-1",
        "snapshot_status": "policy_admitted_pre_release",
        "market_asof": "2026-09-24",
        "records": [{"ticker": "005930", "scores": {"combined": 78.5}, "grades": {"combined": "B"}}],
    }
    market = {
        "asof": "2026-09-24",
        "basis": "KIS exact trading sessions; adjusted price FID_ORG_ADJ_PRC=0; direct source without cross-check",
        "records": {
            "005930": {
                "history": {
                    "price_basis": "KIS adjusted close",
                    "flow_basis": "KIS daily net-buy quantity",
                    "price": [{"date": d, "close": 70000 + i * 100} for i, d in enumerate(dates)],
                    "flow": [{"date": d, "foreign_net_buy_qty": i - 10, "institution_net_buy_qty": 10 - i} for i, d in enumerate(dates)],
                }
            }
        },
    }
    return dashboard, market


class Design05ChartDataTests(unittest.TestCase):
    def test_builds_price_and_flow_series_without_touching_scores(self):
        dashboard, market = fixture()
        original_score = dashboard["records"][0]["scores"]["combined"]
        result = build_chart_history(dashboard, market)
        row = result["records"]["005930"]
        self.assertEqual(result["schema"], "qstone-v33-design05-chart-history-1")
        self.assertEqual(row["price"]["status"], "available")
        self.assertEqual(row["price"]["sessions"], 21)
        self.assertEqual(row["price"]["series"][0]["close"], 70000.0)
        self.assertEqual(row["flow"]["status"], "available")
        self.assertEqual(row["flow"]["sessions"], 21)
        self.assertEqual(row["flow"]["series"][-1]["foreign_net_buy_qty"], 10.0)
        self.assertEqual(dashboard["records"][0]["scores"]["combined"], original_score)
        self.assertEqual(result["coverage"]["price_available"], 1)
        self.assertEqual(result["coverage"]["flow_available"], 1)

    def test_rejects_market_date_mismatch(self):
        dashboard, market = fixture()
        market["asof"] = "2026-09-23"
        with self.assertRaisesRegex(ValueError, "exactly match"):
            build_chart_history(dashboard, market)

    def test_rejects_non_adjusted_price_source(self):
        dashboard, market = fixture()
        market["basis"] = "KRX raw close only"
        with self.assertRaisesRegex(ValueError, "adjusted-price"):
            build_chart_history(dashboard, market)

    def test_drops_future_invalid_and_conflicting_duplicate_sessions(self):
        dashboard, market = fixture()
        rows = market["records"]["005930"]["history"]["price"]
        rows.extend([
            {"date": "20260924", "close": 99999},
            {"date": "20261231", "close": 80000},
            {"date": "20260925", "close": None},
        ])
        result = build_chart_history(dashboard, market)
        series = result["records"]["005930"]["price"]["series"]
        self.assertEqual(len(series), 20)
        self.assertNotIn("20260924", [x["date"] for x in series])
        self.assertNotIn("20261231", [x["date"] for x in series])

    def test_missing_ticker_history_is_explicitly_insufficient(self):
        dashboard, market = fixture()
        market["records"] = {}
        result = build_chart_history(dashboard, market)
        self.assertEqual(result["records"]["005930"]["price"]["status"], "insufficient")
        self.assertEqual(result["records"]["005930"]["flow"]["status"], "insufficient")
        self.assertEqual(result["coverage"]["price_available"], 0)


if __name__ == "__main__":
    unittest.main()
