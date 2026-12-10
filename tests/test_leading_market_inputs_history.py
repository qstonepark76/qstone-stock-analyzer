import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from leading_market_inputs import chart_history_series


class KISChartHistoryTests(unittest.TestCase):
    def test_emits_adjusted_prices_and_daily_investor_quantities_in_session_order(self):
        days = ["20261201", "20261202", "20261203"]
        prices = {
            "20261201": (100.0,),
            "20261203": (103.0,),
        }
        flows = {
            "20261201": (10.0, -3.0, 1000.0),
            "20261202": (-5.0, 2.0, 1200.0),
            "20261203": (7.0, 4.0, 1100.0),
        }
        result = chart_history_series(prices, flows, days)
        self.assertEqual(result["price"], [
            {"date": "20261201", "close": 100.0},
            {"date": "20261203", "close": 103.0},
        ])
        self.assertEqual(result["flow"], [
            {"date": "20261201", "foreign_net_buy_qty": 10.0, "institution_net_buy_qty": -3.0, "volume": 1000.0},
            {"date": "20261202", "foreign_net_buy_qty": -5.0, "institution_net_buy_qty": 2.0, "volume": 1200.0},
            {"date": "20261203", "foreign_net_buy_qty": 7.0, "institution_net_buy_qty": 4.0, "volume": 1100.0},
        ])

    def test_missing_sessions_are_not_fabricated(self):
        result = chart_history_series({}, {}, ["20261201", "20261202"])
        self.assertEqual(result, {"price": [], "flow": []})


if __name__ == "__main__":
    unittest.main()
